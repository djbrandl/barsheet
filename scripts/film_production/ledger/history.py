"""The history of changes, what one changed, and reverting it."""
from __future__ import annotations

import copy
import json
import os
import re
from collections import Counter
from pathlib import Path

from film_production.core import cut, cuts, files as files_, film_format, guises, idents, requests_store, shelf, shelf_undo
from film_production.core import rows as rows_, said as said_
from film_production.ledger.find import check_id, get_version
from film_production.ledger.flags import ITEM_RE, check_item, item_scene
from film_production.ledger.looks import check_look, find_look, find_style, lock_owner
from film_production.ledger.refs import check_filled, check_one_entry, check_source_name, check_source_ref
from film_production.ledger.scenes import OWNED, check_named, continuity, find_line
from film_production.ledger.shotlist import sibling
from film_production.ledger.shots import check_speaker
from film_production.ledger.state import off_ledger
from film_production.ledger.store import (
    LOCK_HOLDS, Ledger, _beats_file, _files_of, _plans_in, _registered, _to_plain, _typed_files, abs_path, backups, changes, check_shape, check_unlocked,
    film_scenes, find_film, find_ref, id_owners, library_of, links, named_files, naming, number_gone, pick_film, plain_event, real_designs, sessions, slot, slots_of,
    state_of, styles, vnum)
from film_production.ledger.takes import ARCHIVED_FIRST, check_symptoms
from film_production.ledger.texts import check_amend
from film_production.ledger.words import (
    FILM_KINDS, FILM_SCOPE, FileLock, KINDS, LedgerError, PROJECT, UserError, facts, file_sha1, num, reads_as_secret, refusal, the_tool)
from film_production.ledger.world import campaign_file, check_campaign_file, check_plate, check_step_model, check_unnamed


def check_job_shots(sc: dict, jid: str, shots: list[str]) -> None:
    """A job names shots of its scene."""
    known = {sh["id"] for sh in sc["shots"]}
    unknown = [s for s in shots if s not in known]
    if unknown:
        raise UserError(f"Scene {sc['id']} has no shot {', '.join(unknown)}.")


def check_clip_change(job: dict, how: str | None = None) -> None:
    """What was written or made for one guide clip never goes with another: a new clip is a new job."""
    if (job.get("prompt") or {}).get("versions") or job["takes"]:
        raise refusal(f"Take {job['id']} already has a prompt or versions made for "
                      f"{(job.get('clip') or {}).get('path') or 'its old guide video'}; a new clip is a new take, and "
                      f"the old take stays as history.", how)


def check_h3(job: dict, how: str | None = None) -> None:
    if job.get("target") != "h3":
        raise refusal(f"Take {job['id']} targets {job.get('target') or 'nothing'}; the H3 settings apply only to a "
                      f"take that targets H3.", how)


def being_made(L: Ledger, sc: dict, job: dict) -> str | None:
    """Why a job cannot be put away now: something of it is being made, is paid for and not here, or stands in the desk's queue."""
    jid = job["id"]
    asked = requests_store.open_of(L.dir / "jobs" / jid)
    if run_going(L, [["scenes", sc["id"], "jobs", jid]], {jid}) or any(r.state == requests_store.ASKED for r in asked):
        return "This take is being generated. Archive it when that has ended."
    if asked:
        return "A request of this take got no answer and may have been charged. Settle that first, then archive the take."
    if any(r["job"] == jid and r["state"] == "sent" for r in off_ledger(L)):
        return "A version of this take is paid for and not here yet. Fetch it first, then archive the take."
    try:  # the desk's own queue, beside the worlds (desk/run_queue.py)
        rows = json.loads((L.dir.resolve().parent / ".film_desk_turns/takes/runs/queue.json").read_text(encoding="utf-8"))["entries"]
        queued = any(x.get("world") == L.dir.resolve().name and x.get("job") == jid and not x.get("ended") for x in rows)
    except (OSError, ValueError, LookupError, TypeError, AttributeError):  # none, or it does not read: an archived take does not start
        queued = False
    return "This take is in the queue. Take it out of the queue first, then archive it." if queued else None


def _may_archive(L: Ledger, sc: dict, job: dict) -> None:
    """Refuses to put away what is being made, or plays in a cut."""
    if why := being_made(L, sc, job):
        raise refusal(why)
    for c, _ in cuts.every(L.data):
        if ref := next((p["take"] for p in (*c["pieces"], *c["left_out"]) if str(p.get("take")).rpartition("/")[0] == job["id"]), None):
            f = cuts.film_of(L.data, sc)
            where = "" if f is None or cuts.in_use(f) is c else f" in {cuts.called(c)}"
            raise refusal(f"Version {ref.rpartition('/')[2]} of this take is final{where}. Take it back to draft first.")


def context_job(data, jid: str) -> dict:
    src = next((o for c, o, _ in id_owners(data, jid) if c == "job"), None)
    if src is None:
        raise refusal(f"The version to carry on from names take {jid}, which is not in this project.")
    return src


def check_role(job: dict, role: str, at_s) -> None:
    if (at_s is not None) != (role == "anchor"):
        raise refusal("A time goes with an anchor reference, and an anchor needs one.")
    if at_s is not None and job.get("duration_s") and at_s > float(job["duration_s"]):
        raise refusal(f"The anchor at {num(at_s)} s is past the take's {num(job['duration_s'])} s.")


def check_sent_once(jid: str, refs: list[dict], rid: str, role: str) -> None:
    """refs: the other references of the job."""
    if any(r.get("ref") == rid and r.get("role") == role for r in refs):
        raise UserError(f"take {jid} already sends {rid} as {role}")


def filled_ref(data, rid: str, how: str | None = None) -> dict:
    """The library entry a job sends: it exists and has its file."""
    entry = find_ref(data, rid)
    if shelf.to_make(entry):
        raise refusal(f"Library {rid} is wanted: it has no file yet. Fill it first.", how)
    if entry.get("kind") == "model":
        raise refusal(f"Library {rid} is a 3D model. It is used on the 3D Blockout page, and no take is sent one.")
    return entry


CHAIN_MAX = 6  # parts of a long take; that it has 2 is targets.py's check


def check_chain(segments: list) -> None:
    if len(segments) > CHAIN_MAX:
        raise UserError(f"a chain holds at most {CHAIN_MAX} segments")


def panel_ref(L: Ledger, rid: str) -> str:
    entry = filled_ref(L.data, rid, f"fp ref {L.cli} fill {rid} FILE")
    if entry.get("kind") != "image":
        raise UserError(f"a segment's panel is a picture: {rid} is {entry.get('kind')}")
    return rid


def run_going(L: Ledger, held: list, jids: set) -> str | None:
    """What is going for the things at these places of the ledger, by the desk's run markers: its job, its scene or the item that is reviewed; None when nothing is."""
    for name in backups.RUN_MARKS:
        f = L.dir / "takes" / "runs" / name
        if not f.exists():
            continue
        m = _run_mark(f)
        if not m:
            return "a run whose marker cannot be read now"
        if m.get("job") in jids:
            return f"take {m['job']}"
        at = ["scenes", m["scene"]] if m.get("scene") else item_path(L.data, m.get("key")) or []
        if any(at[:len(x)] == x for x in held):
            return m.get("key") or f"scene {m['scene']}"
    return None


def film_places(L: Ledger, film: dict) -> list:
    """The places of a film and its scenes in the ledger."""
    return [["films", film["id"]], *(["scenes", sc["id"]] for sc in film_scenes(L.data, film))]


def film_going(L: Ledger, film: dict) -> str | None:
    """What of a film is going now, as run_going says it."""
    return run_going(L, film_places(L, film), {jb["id"] for sc in film_scenes(L.data, film) for jb in sc["jobs"]})


def no_film_run(L: Ledger, film: dict) -> list:
    """film_places; refused while a run of it is going."""
    held, going = film_places(L, film), film_going(L, film)
    if going:
        raise refusal(f"A run of film {film['id']} is going ({going}). Remove the film when it has ended.")
    return held


def history(data, item: str | None = None) -> list[dict]:
    """The world's changes, newest first, or those of one item and of what is inside it (item: a thread key):
    [{"n", "date", "by", "events", "changes", "reverts", "reverted_by", "depth"}]. depth: how much of each change's
    path names the item, None for a change of the same save elsewhere. An entry logged before changes were kept has n
    None and is the world's alone."""
    if item in FILM_KINDS:
        item = f"{FILM_SCOPE}{pick_film(data)['id']}/{item}"
    saves: dict[int, dict] = {}
    old = []
    for e in data["log"]:
        n = e.get("n")
        if n is None:
            old.append({"n": None, "date": e.get("date"), "by": None, "events": [str(e.get("event"))], "changes": [],
                        "reverts": None, "reverted_by": None, "depth": []})
        elif n in saves:
            saves[n]["events"].append(str(e.get("event")))
        else:
            saves[n] = {"n": n, "date": e.get("date"), "by": e.get("by"), "events": [str(e.get("event"))],
                        "changes": e.get("changes") or [], "reverts": e.get("reverts"), "reverted_by": None, "depth": []}
            if e.get("reverts") in saves:
                saves[e["reverts"]]["reverted_by"] = n
    for s in reversed(saves.values()):  # a revert that was itself reverted lets its change stand again
        if s["reverted_by"] and saves[s["reverted_by"]]["reverted_by"]:
            s["reverted_by"] = None
    films = {sc["id"]: sc.get("film") for sc in data["scenes"]}
    out = []
    for s in reversed(saves.values()):
        for c in s["changes"]:
            s["depth"].append(items_changed(data, c, films).get(item or PROJECT))
        if not item or item == PROJECT or any(d is not None for d in s["depth"]):
            out.append(s)
    return out + (old[::-1] if not item or item == PROJECT else [])


def items_changed(data, c: dict, films: dict) -> dict[str, int]:
    """The items a change shows on: {thread key: how much of the change's path names it}. A scene's move is both films';
    a flag or a report is also of the item it is about, and of what that item is in. films: {scene id: its film}."""
    names = idents.names_of(data)
    p, whole = c["path"], next((x for x in (c.get("after"), c.get("before")) if isinstance(x, dict)), {})
    if p[0] in ("flags", "reports") and len(p) > 1 and p[1] != changes.ORDER:
        entry = whole if "item" in whole else changes.at(data, p[:2])
        about = item_path(data, entry.get("item") if isinstance(entry, dict) else None)
        inside = changes.items_of(about, films.get(about[1])) if about else []
        return {**{key: 0 for key, _ in inside}, **dict(changes.items_of(p, names=names))}
    if p[0] == "films" and p[2:3] == ["cuts"] and len(p) > 5:
        return cuts.items_changed(data, c)
    if p[0] == "scenes" and len(p) > 1:
        its = (c.get("before"), c.get("after")) if p[2:] == ["film"] else (films.get(p[1], whole.get("film")),)
        return {key: depth for film in its for key, depth in changes.items_of(p, film)}
    return dict(changes.items_of(p, names=names))


def item_path(data, key) -> list[str] | None:
    """Where the item of a thread key is in the ledger; None for the project, a file, or what is not there."""
    m = ITEM_RE.fullmatch(str(key or "").strip())
    if not m:
        return None
    if m.group(1) in FILM_KINDS:
        films = data.get("films") or []
        return ["films", films[0]["id"], "artifacts", m.group(1)] if len(films) == 1 else None
    if m.group(1):
        return ["artifacts", m.group(1)] if m.group(1) != PROJECT else None
    if m.group(12):
        book = {"cast": ["bible", "cast"], "location": ["bible", "locations"], "prop": ["bible", "props"], "library": ["library"]}.get(m.group(12))
        return book and [*book, m.group(13)]
    if m.group(6) or m.group(8):
        cat, ident = m.group(6) or "job", m.group(7) or m.group(8)
        sid = next((sc["id"] for c, _, sc in id_owners(data, ident) if c == cat), None)
        return sid and ["scenes", sid, f"{cat}s", ident, *(["takes", m.group(9)] if m.group(8) else [])]
    if m.group(16):
        return ["films", m.group(16)]
    sid = item_scene(key)
    if m.group(17):
        return ["films", m.group(17), "cuts", m.group(18)]
    if m.group(2):
        return ["scenes", sid]
    if m.group(4):
        return ["scenes", sid, *(["plan"] if m.group(5) == "plan" else ["artifacts", m.group(5)])]
    if m.group(10):  # in the cut that plays
        film = next((cuts.film_of(data, sc) for sc in data["scenes"] if sc["id"] == sid), None)
        return film and ["films", film["id"], "cuts", film["cut"], "sounds", f"{sid}/{m.group(11)}"]
    return ["scenes", sid, "lines", m.group(15)]


def on_record(L: Ledger, save: dict, used: dict | None = None) -> str | None:
    """Why a change is never reverted whatever happened since (None: it may be): what a run, a spend or a sent request
    brought in or was made with stays. One sentence. used: run_used(L), for a caller that asks about many changes."""
    if save["n"] is None:
        return "This was logged before changes were kept, so there is nothing to put back."
    if not save["changes"]:
        return "There is nothing here to put back."
    for c in save["changes"]:
        p = c["path"]
        if p[-2:-1] == ["versions"] and "after" not in c:  # fp art remove, which deletes the file
            path = c["before"].get("path")
            if path and not abs_path(L, path).exists() and L.kept_copy(save, path) is None:
                return f"The file of {p[-1]} is not kept any more, so it cannot be put back."
        if p[0] == "scenes" and len(p) == 6 and p[4] == "takes" and "after" in c:
            return "A version stays on record: a run, its cost and a sent request cannot be undone. Reject the version instead."
        if why := cuts.before_cuts(c):
            return why
        if p[0] == "costs" or (len(p) == 7 and p[4] == "takes" and p[6] == "usd"):
            return "What was spent stays on record. Enter the right amount instead."
        if p[0] == "reports" and "after" in c:  # one that went with its film comes back
            return "A review report stays on record: the request it answers was sent."
        if p[0] == "learnings" and len(p) == 2 and (c.get("after") or {}).get("platform"):
            return "This learning is also in the platform's inbox, where an undo does not reach."
        if p[0] == "scenes" and len(p) == 4 and p[2] == "jobs" and "before" not in c and job_was_run(L, p[3]):
            return f"Take {p[3]} was run or is running, so it stays."
        if "after" in c and "versions" in p[:-1]:  # an entry of a version that was taken out since
            i = p.index("versions") + 2
            if changes.at(L.data, p[:i]) is changes.MISSING:
                gone = next((s["n"] for s in history(L.data) if s["n"] and s["n"] > save["n"] and any(
                    x["path"] == p[:i] and "after" not in x for x in s["changes"])), None)
                return f"{p[i - 1]} was removed since" + (f", by change {gone}. Undo that one first." if gone else ".")
        if p[-3:-2] == ["versions"] and p[-1] == "sha1" and L.kept_copy(  # fp art amend
                save, changes.at(L.data, p[:-1]).get("path")) is None:
            return ("The words this edit replaced are not kept: the edit is from before copies were made, or its copy was "
                    "emptied after its time.")
        if p[0] == "scenes" and len(p) == 2 and "before" not in c and (c.get("after") or {}).get("forked_from"):
            ran = next((jb["id"] for jb in c["after"].get("jobs") or [] if job_was_run(L, jb["id"])), None)
            if ran:
                return f"Take {ran} was run or is running, so it stays."
            continue  # its files are the parent's: what the parent's runs used stays on record there
        what, keys = "", []
        if p[0] == "library" and len(p) > 1 and ("before" not in c if len(p) == 2 else p[2] in shelf.USED):
            what, keys = f"Library {p[1]}", [("library", p[1])]
        elif "before" not in c and p[4:6] == ["prompt", "versions"]:
            what, keys = f"Prompt {p[-1]}", [("prompt", p[3], p[-1])]
        elif "before" not in c:
            files = list(_files_of(c.get("after")))
            what, keys = f"The file {files[0]['path']}" if files else "", [("sha1", x["sha1"]) for x in files]
        if keys and used is None:
            used = run_used(L)
        job = next((used[k] for k in keys if k in used), None)
        if job:
            return f"{what} was used by a run of take {job}, so it stays on record."
    return None


def last_change(data, item: str | None = None) -> dict | None:
    """The change an undo takes back: the newest one that stands, of the world or of an item. An undo is not one itself
    (undoing twice goes one change further back; an undo is undone from the list)."""
    return next((s for s in history(data, item) if s["n"] is not None and s["reverts"] is None and not s["reverted_by"]), None)


def next_undo(L: Ledger, item: str | None, below: int) -> tuple[dict, tuple] | None:
    """(the newest change before change `below`, of the world or of an item, that an undo would take back as things stand,
    its revert_plan); None when none of the UNDO_TRIES before it would."""
    used, tried = run_used(L), 0
    for s in history(L.data, item):
        if s["n"] is None or s["n"] >= below or s["reverts"] is not None or s["reverted_by"] or on_record(L, s, used):
            continue
        try:
            return s, revert_plan(L, s["n"])
        except (UserError, LedgerError):
            tried += 1
            if tried == UNDO_TRIES:
                break
    return None


UNDO_TRIES = 25


def run_used(L: Ledger) -> dict[tuple, str]:
    """What runs were made with, each with a job that used it: ("prompt", job, version), ("library", id), ("sha1", s).
    A take says it itself (made_with). A run with no such take (running, sent and not fetched, or registered without
    its package) may have used any prompt version of its job and any library entry the job sends or ever sent."""
    used: dict[tuple, str] = {}
    marks: dict[str, set] = {}  # job -> the takes its runs were to write
    for f in (L.dir / "takes" / "runs").glob("*.json"):
        m = _run_mark(f)
        if m.get("job"):
            marks.setdefault(m["job"], set()).add(f"take_{m.get('file_n')}")
    for sc in L.data["scenes"]:
        for jb in sc["jobs"]:
            jid = jb["id"]
            for t in jb["takes"]:
                mw = t.get("made_with") or {}
                used[("prompt", jid, (mw.get("prompt") or {}).get("v"))] = jid
                used[("sha1", mw.get("guide_sha1"))] = jid
                for rid, sha in [(r.get("id"), r.get("sha1")) for r in mw.get("refs") or []] + [
                        (x.get("panel"), x.get("sha1")) for x in mw.get("segments") or []]:
                    used[("library", rid)] = used[("sha1", sha)] = jid
            told = {Path(t["path"]).name.split(".")[0] for t in jb["takes"] if t.get("made_with") and t.get("path")}
            runs = {f"take_{n}" for n in requests_store.numbers(L.dir / "jobs" / jid)} | marks.get(jid, set())
            if runs - told or any(not t.get("made_with") for t in jb["takes"]):
                for x in (jb.get("prompt") or {}).get("versions") or []:
                    used[("prompt", jid, x.get("v"))] = jid
                sent = [jb.get("refs"), (jb.get("h3") or {}).get("segments")] + [
                    c for e in L.data["log"] for c in e.get("changes") or [] if c["path"][2:4] == ["jobs", jid]]
                for rid in re.findall(r'"(?:ref|panel)": "([^"]+)"', json.dumps(sent, ensure_ascii=False)):
                    used[("library", rid)] = jid
    return {k: jid for k, jid in used.items() if k[-1]}


def _run_mark(f: Path) -> dict:
    """A run marker of the desk; {} when it cannot be read."""
    try:
        m = json.loads(f.read_text(encoding="utf-8"))
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def job_was_run(L: Ledger, jid: str) -> bool:
    """Whether a run of this job left a trace: a take's record or file in its folder, or the desk's run marker."""
    if requests_store.numbers(L.dir / "jobs" / jid):
        return True
    return any(_run_mark(f).get("job") == jid for f in (L.dir / "takes" / "runs").glob("*.json"))


def ledger_problems(L: Ledger, data: dict) -> dict[tuple, str]:
    """What the commands would refuse in the ledger `data`, {what is wrong: one sentence}. Every rule is the function the
    command itself calls (check_*, and those they share), so a revert is held to it without a second copy. A revert may
    add no problem to those of the ledger L holds now. Rules a command judges only at the moment of a change (a
    clip that is replaced, an H3 setting) are asked only where data differs from L's."""
    out: dict[tuple, str] = {}
    then = copy.copy(L)
    then.data = data

    def rule(key: tuple, who: str, check, *args) -> None:
        try:
            check(*args)
        except UserError as e:
            said = str(e).splitlines()[0]
            out[key] = f"{who}: {said}" if who else said

    named = Counter(x["id"] for sc in data["scenes"] for x in (sc, *sc["shots"], *sc["jobs"]))
    for sc in data["scenes"]:
        for cat, x in (("scene", sc), *(("shot", x) for x in sc["shots"]), *(("job", x) for x in sc["jobs"])):
            if named[x["id"]] > 1:
                rule(("id", x["id"]), "", check_id, data, x["id"], cat, None if cat == "scene" else sc)
    was_slots = dict(slots_of(L.data))
    for key, sl in slots_of(data):
        who, vs, cur = key.replace("/", " "), sl.get("versions") or [], sl.get("current")
        full = {"versions": vs}
        for v in filter(None, [cur, *(x.get("parent") for x in vs)]):
            rule(("version", key, v), who, get_version, full, v)
        if cur and any(x.get("v") == cur and x.get("verdict") == "retired" for x in vs):  # as _retire leaves it
            out[("retired", key, cur)] = f"{who} would stand on {cur}, which is retired"
        sha = {x.get("v"): x.get("sha1") for x in was_slots.get(key, {}).get("versions") or []}
        for v in [x["v"] for x in vs if x.get("sha1") != sha.get(x["v"], x.get("sha1")) and key.split("/")[-1] in KINDS[PROJECT]]:  # other
            # words in the same version; in any other text only a word that was settled as a name (naming.settle)
            rule(("amend", key, v), who, check_amend, L, key.split("/")[-1], was_slots[key], v)
    for what, (book, *_) in OWNED.items():
        now_, was = (d["bible"].get(book) or {} for d in (data, L.data))
        for name in was:
            if name not in now_:
                rule((what, name), "", check_unnamed, data, what, name)
    for name, entry in (data["bible"].get("locations") or {}).items():
        rule(("plate", name), "", check_plate, then, name, entry, (L.data["bible"].get("locations") or {}).get(name))
    for kind, name, _, g in guises.every(data):
        if g.get("picture"):
            rule(("picture", kind, name, g["id"], g["picture"]), f"the picture of {name}", find_ref, data, g["picture"])
    jobs = {jb["id"]: jb for sc in L.data["scenes"] for jb in sc["jobs"]}
    for sc in data["scenes"]:
        sid = sc["id"]
        rule(("film", sid, sc.get("film")), f"scene {sid}", find_film, data, sc.get("film"))
        for who in continuity.view(sc)["cast"]:
            rule(("continuity", sid, who), f"the continuity of scene {sid}", check_named, data, "cast", [who])
        for ln in sc.get("lines") or []:
            rule(("speaker", sid, ln["id"], ln.get("who")), f"line {sid}/{ln['id']}", check_speaker, data, ln.get("who"))
            if ln.get("clip"):
                rule(("clip", sid, ln["id"], ln["clip"]), f"line {sid}/{ln['id']}", find_ref, data, ln["clip"])
        for au in cuts.named(data, sc):
            if (au.get("made_from") or {}).get("line"):
                rule(("line", sid, au["id"]), f"sound {sid}/{au['id']}", find_line, sc, au["made_from"]["line"], True)
        for jb in sc["jobs"]:
            _job_problems(then, sc, jb, jobs.get(jb["id"]), rule)
    for c, _ in cuts.every(data):
        for p in c["pieces"]:
            rule(("piece", c["id"], p["id"], p["take"]), f"{cuts.called(c)}, a piece of {p['shot']}", check_plays, data, p)
    lib = library_of(data)
    for x in lib:
        who = f"library {x['id']}"
        for what, field in (("cast", "cast"), ("location", "locations"), ("prop", "props"), ("scene", "scenes")):
            for name in links(x, field):
                rule((who, what, name), who, check_named, data, what, [name])
        if at := shelf.path(x):
            rule((who, "path", at), who, check_one_entry, lib, at, x)
        rule((who, "state"), "", check_filled, x, state_of(x))
    for step, model in (data["models"].items() if isinstance(data.get("models"), dict) else ()):
        rule(("model", step, str(model)), "", check_step_model, step, model)
    for who, holder in (("the world", data), *((f"film {f['id']}", f) for f in data.get("films") or []),
                        *((f"library {x['id']}", x) for x in lib)):
        if holder.get("look"):
            rule(("look", who, str(holder["look"])), who, find_look, data, holder["look"])
        if holder.get("style") and holder["style"] != styles.OFF:
            rule(("style", who, str(holder["style"])), who, find_style, data, holder["style"])
    for kind, name, x in real_designs.entries(data):
        rule(("source", kind, name), "", check_source_name, kind, name, x)
        for rid in real_designs.refs(x):
            rule(("source", kind, name, rid), "", check_source_ref, data, kind, name, rid)
    for k in data.get("locks") or []:
        rule(("lock", k["id"], k.get("owner")), f"lock {k['id']}", lock_owner, data, k.get("kind"), k.get("owner"))
    if campaign_file(data) and campaign_file(data) != campaign_file(L.data):
        rule(("campaign_file",), "", check_campaign_file, L, campaign_file(data))
    for k in data.get("looks") or []:
        rule(("look", k["id"]), f"look {k['id']}", check_look, k)
    for k in data.get("styles") or []:
        for rid in styles.refs(k):
            rule(("style", k["id"], rid), f"style {k['id']}", find_ref, data, rid)
    scenes = {sc["id"] for sc in data["scenes"]}
    for x in [*(data.get("flags") or []), *(data.get("reports") or [])]:
        sid = item_scene(x.get("item"))
        if x.get("state") not in ("addressed", "ignored") or (sid and sid not in scenes):  # _remove_scene: any flag
            rule(("item", x["id"], x.get("item")), f"{'flag' if 'state' in x else 'report'} {x['id']}", check_item, then,
                 x.get("item"))
    return out


def check_plays(data, p: dict) -> None:
    """A piece of a cut plays a take that is there and shows its shot."""
    if not p["take"]:
        return
    jid, _, n = p["take"].rpartition("/")
    sc, jb = cut.job_of(data, jid)
    t = cut.take_of(jb, n) if jb else None
    if t is None:
        raise refusal(f"{p['take']} is not there.")
    if not cut.shows(sc, t, p["shot"]):
        raise refusal(f"{p['take']} does not show {p['shot']}.")


def _job_problems(L: Ledger, sc: dict, jb: dict, was: dict | None, rule) -> None:
    """ledger_problems for one job; was: the job as it is now (None: it would come back)."""
    jid, who, refs, h3 = jb["id"], f"take {jb['id']}", jb.get("refs") or [], jb.get("h3") or {}
    segments = h3.get("segments") or []
    for sh in jb.get("shots") or []:
        rule((jid, "shot", sh), who, check_job_shots, sc, jid, [sh])
    if jb.get("clip"):
        v = jb["clip"].get("blockout")
        rule((jid, "blockout", v), f"{who} blockout", get_version, slot("scene", sc, "blockout"), v)
    for i, r in enumerate(refs):
        rid, role = r.get("ref"), r.get("role")
        rule((jid, "sends", rid), who, filled_ref, L.data, rid)
        rule((jid, "role", rid, role, r.get("at_s")), who, check_role, jb, role, r.get("at_s"))
        rule((jid, "once", rid, role), "", check_sent_once, jid, refs[:i], rid, role)
    for x in segments:
        rule((jid, "panel", x.get("panel")), who, panel_ref, L, x.get("panel"))
    rule((jid, "chain"), who, check_chain, segments)
    if h3.get("context_from"):
        rule((jid, "context", h3["context_from"]), who, context_job, L.data, h3["context_from"].split("/")[0])
    for t in jb["takes"]:
        rule((jid, "symptoms", t.get("n")), f"version {t.get('n')} of {jid}", check_symptoms, t.get("symptoms"), t.get("verdict"))
    if was and (was.get("clip") or {}).get("sha1") != (jb.get("clip") or {}).get("sha1"):
        rule((jid, "clip"), "", check_clip_change, was)
    if was and h3 and was.get("h3") and was["h3"] != h3:
        rule((jid, "h3"), "", check_h3, jb)


SAID_JOB = re.compile(r"(^|; |\b(?:as|of|on) )job[ :](?=[\w-])")
SAID_TAKE = re.compile(r"\btake[ :]([\w-]+)/(\d+)")
SAID_OVER = re.compile(r"; superseded take (?=[\d, ]+(?:; symptoms [\w, -]+)?$)")
SAID_WITH = re.compile(r"^((?:film|scene|job) [\w-]+ removed with )(.+)$")  # what went along, as things.remove and a film's removal count it
SAID_TRY = re.compile(r"^(library [\w-]+ (?:is )?)take (?=\d)")  # a picture's tries are its versions
SAID_SENT = re.compile(r"(; (?:not )?sent by )job(s?) (?=[\w., -]+(?:; not sent by jobs? [\w., -]+)?$)")


def _went_along(m) -> str:
    """The counts of a removal in the desk's words. A scene's are the log's while they count jobs; a film's and a job's count no jobs, and
    say version once they are reworded, so nothing is reworded twice."""
    said = m[2]
    if m[1].startswith("scene ") and not re.search(r"\d+ jobs?\b", said) or re.search(r"\d+ versions?\b", said):
        return m[0]
    said = re.sub(r"(\d+ )take(s?)\b", r"\1version\2", said)
    return m[1] + re.sub(r"(\d+ )job(s?)\b", r"\1take\2", said)


def desk_event(event: str) -> str:
    """plain_event as the desk's pages are given it: a job is a take there, and one of its videos a version. The log keeps the ledger's words, which
    other code finds entries by. Only what the ledger wrote is reworded: what stands behind a colon is mostly the director's, or a file."""
    undid, body = re.match(r"((?:Undid change \d+: )*)(.*)", plain_event(event), re.S).groups()
    words = lambda x: SAID_JOB.sub(r"\1take ", SAID_TAKE.sub(r"version \2 of \1", x))  # noqa: E731
    head, colon, rest = body.partition(": ")
    if head.startswith(("job ", "cut of ", "emptied after ")):  # the last names what was kept of, each by its own event
        rest = words(rest)
    elif head.startswith("take "):
        head, rest = (head, SAID_OVER.sub("; superseded version ", rest)) if colon else (SAID_OVER.sub("; superseded version ", head), rest)
    head = re.sub(r"^note on ([\w-]+) take (\d+)", r"note on version \2 of \1", head)
    head = SAID_TRY.sub(r"\1version ", SAID_WITH.sub(_went_along, head))
    said = f"{words(head)}{colon}{rest}"
    return undid + SAID_SENT.sub(r"\1take\2 ", said)


def revert_notices(L: Ledger, save: dict) -> list[str]:
    """What a revert that goes through cannot do, or leaves for the director to see to: plain sentences."""
    out = []
    for c in save["changes"]:
        p, was, now_ = c["path"], c.get("before"), c.get("after")
        if p[0] in ("bible", "scenes"):
            out += [f"The file {f} is not there any more. Its name goes back, the picture or sound does not."
                    for f in (*_typed_files(p[-1], was), *(guises.files_in(L.data, was, p[-1]) if p[0] == "bible" else ())) if not abs_path(L, f).exists()]
        if p[4:5] == ["sounds"] and len(p) == 6 and "before" not in c and (now_ or {}).get("made_from"):
            out.append(f"Sound {p[5].partition('/')[2]} was made by a voice run. The run, its cost and the file stay on record; only the "
                       f"sound leaves the scene.")
    return list(dict.fromkeys(out))


def _beside_current(L: Ledger, save: dict) -> tuple[list[dict], list[str]]:
    """The changes to put back, and what to say of them: versions that were removed with the current one, whose slot
    holds a new one in use by now, come back as earlier versions beside it."""
    found, said = list(save["changes"]), []
    for c in save["changes"]:
        sl = changes.at(L.data, c["path"][:-1]) if c["path"][-1] == "current" else None
        gone = [x for x in found if x["path"][:-1] == [*c["path"][:-1], "versions"] and "after" not in x]
        if not gone or not isinstance(sl, dict) or sl.get("current") in (None, c.get("after")):
            continue
        found.remove(c)
        said.append(f"{sl['current']} stays the version in use; what comes back stands before it.")
    return found, said


def _stands(s: dict, n: int) -> bool:
    """Whether a save (of history) came after change n and stands in the way of its Undo. One that was undone since, and that Undo, do not:
    undoing either would bring it back, and lead here again."""
    return bool(s["n"]) and s["n"] > n and not s["reverted_by"] and (s["reverts"] or 0) <= n


def revert_plan(L: Ledger, n: int) -> tuple[dict, dict, list[str], list[tuple[str, bytes]], "sessions.Outside | None"]:
    """(the ledger's data with change n put back, the change, its notices, the files to write with it and the write of
    the campaign file, as Ledger.save takes them), or a UserError saying why it cannot be. Nothing is written here. A version comes back only with the
    file it registered: still there, or kept when an edit in place or a removal took it."""
    save = next((s for s in history(L.data) if s["n"] == n), None)
    if save is None:
        raise refusal(f"There is no change {n} in this world.")
    if save["reverted_by"]:
        raise refusal(f"This change was already undone, by change {save['reverted_by']}.")
    why = on_record(L, save)
    if why:
        raise refusal(why)
    for c in save["changes"]:
        for key, depth in changes.items_of(c["path"])[-1:]:
            (kind, _, name), entry = key.partition(":"), changes.at(L.data, c["path"][:depth])
            if kind in LOCK_HOLDS and isinstance(entry, dict) and c["path"][depth:depth + 1] not in (["state"], ["state_log"]):
                check_unlocked(kind, name, entry, c["path"][depth:depth + 1] or None)
    found, said = _beside_current(L, save)
    then = film_format.from_before(L.data, n, L.migrated)
    found, said = film_format.as_now(L.data, found, then), said + film_format.notice(found, then)
    data, writes, outside = copy.deepcopy(L.data), [], None
    whole = any("after" not in c and (c["path"][0] == "films" and len(c["path"]) == 2 or c["path"][0] == "scenes" and (
        len(c["path"]) == 2 or c["path"][2] in ("shots", "jobs") and (len(c["path"]) == 4 or len(c["path"]) == 6 and c["path"][4] == "takes")))
        for c in found)  # a film, or what things.py takes out
    here = the_tool()
    if any(c["path"][0] == "sessions" for c in found):
        sessions.check_whole(here, L)
    for c in found:  # a removal done again: the list it is noted in went with its undo
        if c["path"][0] in ("removed_films", "removed"):
            data.setdefault(c["path"][0], [])
    saves = [s["changes"] for s in reversed(history(L.data)) if s["n"] and s["n"] > n]
    since = [c for s in saves for c in s]
    beats = lambda entry: _beats_file(L, data, entry)  # noqa: E731
    try:
        found, way = rows_.to_undo(L.data, save["changes"], found, [(s["changes"], _stands(s, n), s["reverts"] is not None) for s in history(L.data) if s["n"] and s["n"] > n], beats,
                                  lambda d: _plans_in(L, d))
    except rows_.Settled:
        raise refusal("What you set by hand is what the shot plan says now, so nothing of this change is left to undo.")
    except rows_.NoList:
        raise refusal("This was made over a beats list that is not there any more, so it cannot be put back. Set which beats the shot shows on Storyboard instead.")
    old = n <= cuts.born(L.data["log"], L.migrated)
    found = said_.told_now(L.data, found)
    way = way or said_.in_the_way(L.data, save["changes"], [(s["n"], s["changes"], _stands(s, n), s["reverts"] is not None) for s in history(L.data) if s["n"] and s["n"] > n])
    pictured = shelf_undo.in_the_way(L.data, save["changes"], [(s["changes"], _stands(s, n), s["reverts"] is not None) for s in history(L.data) if s["n"] and s["n"] > n])
    for sc in data["scenes"]:  # a list it is noted in went with its undo
        if any(c["path"][:3] == ["scenes", sc["id"], "lines_gone"] for c in found):
            sc.setdefault("lines_gone", [])
    try:
        if way:
            raise changes.ChangedSince(way["path"], lambda c: c is way)
        guises.unfold(data, found, n)
        shelf.unfold(data, found, n)
        if old:  # told as the cuts hold it now; its looks stay as they were then, where unfold has put the world's
            found = cuts.added_before(L.data, found, since, lambda d: [*_to_plain(d), *film_format.migrate(d), *cuts.migrate(d)])
        todo = found if any("changed" in c for c in found) else cuts.to_undo(L.data, found, saves)
        if no := next((c for c in todo if "changed" in c), None):
            raise changes.ChangedSince(no["changed"], no.get("by"))
        changes.put_back(data, todo)
        if cuts.archived_final(L.data, data):
            raise refusal(ARCHIVED_FIRST)
        for sc, jb in ((sc, jb) for sc in L.data["scenes"] for jb in sc["jobs"] if not jb.get("archived")):  # an unarchiving undone archives
            if (cut.job_of(data, jb["id"])[1] or {}).get("archived"):
                _may_archive(L, sc, jb)
        if pictured:
            raise changes.ChangedSince(pictured["path"], lambda c: c is pictured)
        if path := cuts.half(data, found):
            raise changes.ChangedSince(path)
        cuts.migrate(data)  # what comes back from before a film held its cut
        shelf.migrate(data)
        guises.migrate(data)
        for sc in data["scenes"]:
            said_.tidy(sc)
        rows_.migrate(data, beats)
        _plans_in(L, data)
        guises.fold(data, found, n)
        guises.strays(data)
        cuts.keep(data, L.data)
        if save["reverts"] is None:  # else what goes was there before the save that is undone now
            cuts.forget(data, found)
        cut.undone(L.data, data, found, since, old, lambda d, sc: sibling("cut_reel").shots_of(L, sc)[0])
        if data.get("names") != L.data.get("names"):  # a name goes back: everything is told in it again
            if name := idents.twice(L.data, data["names"]):
                raise refusal(f"There is another {name} in this world now, so this name cannot go back. Give that one another name first.")
            for i in idents.live(L.data):
                idents.make_way(data["names"], i)
            data = idents.renamed({**data, "names": L.data["names"]}, data["names"], L.text, L._as_read())
    except changes.ChangedSince as e:
        its = [changes.ChangedSince(c["path"]).by for c in found if "before" not in c and len(c["path"]) == 2]  # a film or a scene, with all it came with
        if any(c["path"] == e.path and "before" not in c for c in found) and len(e.path) == 2:
            e.by = lambda c: any(by(c) for by in its)
        standing = lambda by: next((s for s in history(L.data) if _stands(s, n) and any(map(by, s["changes"]))), None)  # noqa: E731
        later = standing(e.by)
        if not later and n <= data.get("guises_from", 0) and e.path[0] == "scenes" and e.path[2:3] == ["shots"]:  # the place was on the shot then
            places = lambda x: [sh.get("location") or None for sh in (x if isinstance(x, list) else [x]) if isinstance(sh, dict)]  # noqa: E731
            if places(changes.at(data, e.path)) != places(next((c.get("after") for c in found if c["path"] == e.path), None)):
                later = standing(lambda c: c["path"] == [*e.path[:2], "location"])
        if pictured:  # the newest of what stands on it goes first
            later = max(filter(None, (later, standing(lambda c: c is pictured))), key=lambda s: s["n"])
        raise refusal("What this changed was changed again since" + (
            f", by change {later['n']} ({desk_event(later['events'][0])}). {on_record(L, later) or 'Undo that one first.'}"
            if later else f", and no Undo leads back to it. {cuts.instead(e.path)}"))
    for at in {tuple(c["path"][:c["path"].index("made_by")]) for c in found if "made_by" in c["path"]}:
        row = changes.at(data, list(at))
        if isinstance(row, dict) and row.get("made_by") == {}:  # it said nothing of who made it before
            del row["made_by"]
    for c in found:
        p = c["path"]
        outside = outside or sessions.undo_write(here, L, save, c)
        edit = p[-3:-2] == ["versions"] and p[-1] == "sha1"
        if edit and changes.at(L.data, [*p[:-3], "current"]) != p[-2]:
            later = next((s for s in history(L.data) if s["n"] and s["n"] > n and s["reverts"] is None and not s["reverted_by"]
                          and any(x["path"] == [*p[:-3], "current"] for x in s["changes"])), None)
            raise refusal(f"{p[-2]} is not the version in use any more, so its edit cannot be undone" + (
                f": change {later['n']} came after it ({desk_event(later['events'][0])}). "
                f"{on_record(L, later) or 'Undo that one first.'}" if later else "."))
        if p[-2:-1] == ["versions"] and "before" not in c:  # its number is not given again: its file is still there
            number_gone(changes.at(data, p[:-2]), vnum(p[-1]))
        back = changes.at(data, p if p[-1] not in ("path", "sha1") else p[:-1])
        if p[0] == "library" and p[2:] == ["take"]:
            back = shelf.in_use(changes.at(data, p[:2]))
        for x in _files_of(back if back is not changes.MISSING else None):
            f, kept = abs_path(L, x["path"]), L.kept_copy(save, x["path"])
            if edit and (not f.is_file() or file_sha1(f) != c.get("after")):
                raise refusal(f"The file {x['path']} was written over since, outside the ledger, so this edit cannot be "
                              "undone. What it holds now is on the page: edit it there.")
            if edit or (kept is not None and not f.exists() and files_.inside(L.dir, f)):
                writes.append((x["path"], kept.read_bytes()))
            elif whole and (not f.exists() or facts(f)[0] != x["sha1"]):  # one lost file never keeps the rest away
                said.append(f"The file {x['path']} is gone or has changed since. All the rest is back.")
            elif not f.exists() or facts(f)[0] != x["sha1"]:
                raise refusal(f"The file {x['path']} is gone or has changed since, so this cannot be put back.")
    writes += naming.packages_back(here, L, data, found)
    for jb in (jb for sc in data["scenes"] for jb in sc["jobs"]):  # a take that is back from before its prompt's names were held by id
        if jb.get("seats") == []:  # an undo took the last one out
            del jb["seats"]
        for t in jb["takes"]:
            if isinstance((t.get("made_with") or {}).get("prompt"), dict):
                t["made_with"] = naming.sent_then(L, jb, t["made_with"])
    writes += sessions.files_back(here, L, data, save, {p for p, _ in writes})
    if any(c["path"][0] == "format" for c in save["changes"]):
        data["format"]["bar_s"] = film_format.bar_seconds(data["format"].get("bpm"), data["format"].get("meter"))
    there = ledger_problems(L, L.data)
    new = [said for key, said in ledger_problems(L, data).items() if key not in there]
    was, ids = ([x["id"] for sc in d["scenes"] for x in (sc, *sc["shots"], *sc["jobs"])] for d in (L.data, data))
    if twice := next((x for x in ids if ids.count(x) > max(1, was.count(x))), None):
        raise refusal(f"This cannot be put back: the id {twice} was given to something else since.")
    if new and whole:  # what was loose in it when it went, or came loose since: said, and never keeps it away
        said += [f"Back, with this still open: {x}" for x in new[:6]]
    elif new:
        raise refusal(f"This cannot be put back as things stand: {new[0]}", " | ".join(new[1:6]) or None)
    for key in ("removed_films", "removed"):
        if not data.get(key):
            data.pop(key, None)
    check_shape(data, L.path)
    return data, save, [*said, *revert_notices(L, save)], writes, outside


def cmd_history(a):
    """Who changed what, newest first: the world's, or one item's with --item (a thread key)."""
    L = Ledger(a.project).load()
    rows = history(L.data, a.item)
    if a.json:
        print(json.dumps(rows[:a.limit], indent=2, ensure_ascii=False))
        return 0
    for s in rows[:a.limit]:
        print(f"{s['n'] or '-'} {s['date']} {s['by'] or '?'}: {'; '.join(map(desk_event, s['events']))}"
              + (f" [reverted by {s['reverted_by']}]" if s["reverted_by"] else ""))
    print(f"changes: {min(len(rows), a.limit)} of {len(rows)}")
    return 0


def cmd_revert(a):
    """Put back what one change changed, as a new change: the director's act."""
    L = Ledger(a.project).load()
    if a.seen is not None and a.seen != len(L.data["log"]):
        raise refusal("The world changed since this was shown. Look again.")
    here = the_tool()
    sessions.mend(here, L)
    data, save, notices, writes, outside = revert_plan(L, a.n)
    for film in L.data.get("films") or []:  # undoing an Undo takes a film away as Remove does
        if all(f["id"] != film["id"] for f in data.get("films") or []):
            no_film_run(L, film)
    was, L.data = L.data, data
    away = sessions.files_gone(here, L, was)
    said, what = f"reverted change {a.n}: ", f"the revert of change {save['reverts']}" if save["reverts"] else save["events"][0]
    L.save(said + what, reverts=a.n, writes=writes, deletes=sessions.may_go(here, L, away), outside=outside)
    sessions.take_away(here, L, away)
    print(said + desk_event(what))
    for x in notices:
        print(f"notice: {x}")
    return 0


def outside_files(L: Ledger) -> list[str]:
    """The files the ledger names that are not in the world's folder: an archive of the folder does not hold them."""
    return [p for p in _registered(L) if not files_.inside(L.dir, p)]


def name_refused(L: Ledger | None, *paths: Path) -> bool:
    """One of the paths has a key's name and leads to a file the ledger does not name."""
    odd = [p for p in paths if reads_as_secret(p.name)]
    return bool(odd) and (L is None or any(os.path.normcase(str(p.resolve())) not in named_files(L) for p in odd))


def stays_here(L: Ledger, at, path: Path) -> str | None:
    """Why no word of this text file goes to Google, in a turn or a review, in words that follow its name; None when only what
    it says is left to be looked at (holds_key). at: the file as files.named has it; path: as the ledger names it."""
    if not isinstance(at, files_.WorldPath):
        return "lies outside this world"
    if name_refused(L, at.file, path):
        return "has a key file's name"
    return "is a file of another folder too (a hard link)" if at.file.stat().st_nlink > 1 else None


ARCHIVING = "An archive of this world is being saved. Wait until it is done."


def archive_lock(world: Path) -> FileLock:
    """Held while a world is archived. A run writes its marker and then looks here; an archive takes this and then looks
    for markers: whichever comes second gives way."""
    return FileLock(backups.home(world) / "archive.lock", busy=ARCHIVING)


def archiving(world: Path) -> bool:
    lock = archive_lock(world)
    if not lock.path.exists():
        return False
    if not lock.acquire(0.3):  # two that look at the same moment do not take each other for an archive
        return True
    lock.release()
    return False
