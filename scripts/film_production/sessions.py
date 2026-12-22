"""A game session's notes in a world: the films and scenes drafted from them, and the change to the campaign file drafted
from the same text. fp.py hands its functions in (fp session); nothing here is a verdict.

In the ledger: "sessions": [{"id": "n001", "title", "path" (the notes as pasted), "sha1", "bytes", "date", "by",
  "candidates": [{"id": "c01", "is": "film", "title", "about", "said", "state": waiting | accepted | struck, "made": "f02"},
                 {"id": "c02", "is": "scene", "of": "c01" or "film": "f01", "title", "about", "said", "state", "made": "s03"}],
  "campaign": [{"id": "001", "from" (the campaign file), "was": {path, sha1, bytes} (it as it was, byte for byte), "new":
                {path, and sha1 and bytes once it is handed in}, "date", "struck", "written": {"at", "sha1"}}]}]
The campaign file is outside the world and is the director's: it is read to make "was", and written by _write alone (and
by fp revert of that write), from Ledger.save, which keeps a copy of it first."""
from __future__ import annotations

import hashlib
import json
import os
import re
from difflib import SequenceMatcher
from pathlib import Path

FOLDER = "sessions"
DRAFT = "candidates.md"
ROUTINES = ("films-from-notes", "campaign-from-notes")
NOTES_MAX = 200_000  # characters
SAID_MAX = 4000  # what the notes say of one candidate
MOST = 40  # candidates in one draft
CAMPAIGN_BYTES = 1_000_000
CAMPAIGN_EXT = (".md", ".txt")
FORM = ("## Film: <title>, then About: <one or two sentences>; ## In film <id> for a film that is there; under either, "
        "### Scene: <name>, then Purpose: <one sentence>; other lines are what the notes say")

CHANGED = "The campaign file changed since this change was drafted, so it is not written over. Draft it again."
DIRECTORS = {"settle": "accepting and striking films and scenes from session notes", "write": "writing the campaign file",
             "strike": "striking a change to the campaign file", "remove": "removing session notes"}  # refused to a turn

FILM = re.compile(r"^##\s+Film:\s*(.*?)\s*$", re.I)
INTO = re.compile(r"^##\s+In film\s+(f\d+)\b.*$", re.I)
SCENE = re.compile(r"^###\s+Scene:\s*(.*?)\s*$", re.I)
HEADING = re.compile(r"^#{2,}\s")
ABOUT = {"film": re.compile(r"^About:\s*(.*)$", re.I), "scene": re.compile(r"^Purpose:\s*(.*)$", re.I)}


# --------------------------------------------------------------------------- reading what the ledger holds
def _dicts(x) -> list[dict]:
    return [e for e in x if isinstance(e, dict) and isinstance(e.get("id"), str)] if isinstance(x, list) else []


def candidates(s: dict) -> list[dict]:
    return [c for c in _dicts(s.get("candidates")) if c.get("is") in ("film", "scene")
            and all(isinstance(c.get(k), str) for k in ("title", "about", "state"))]


def waiting(s: dict) -> list[dict]:
    return [c for c in candidates(s) if c.get("state") == "waiting"]


def last_campaign(s: dict) -> dict | None:
    """The newest change drafted for the campaign file."""
    return next((c for c in reversed(_dicts(s.get("campaign"))) if all(
        isinstance(c.get(k), dict) and isinstance(c[k].get("path"), str) for k in ("was", "new"))), None)


def is_open(c: dict | None) -> bool:
    return c is not None and not c.get("written") and not c.get("struck")


def mark(c: dict) -> str:
    """What names a drafted change with the text it was made from: what the director's press carries."""
    return _sha(f"{c['id']} {c['was'].get('sha1')} {c['new'].get('sha1')}".encode("utf-8"))


def _sha(raw: bytes) -> str:
    return hashlib.sha1(raw).hexdigest()


# --------------------------------------------------------------------------- the form of a draft, and the text of a file
def parse(text: str) -> list[dict]:
    """The films and scenes of a draft (FORM), in its order: [{"is", "title", "about", "said", "of": the place of its film
    in the list, or "film": an id}]. Raises ValueError with one sentence."""
    out: list[dict] = []
    film: dict | None = None  # what a scene heading belongs to: {"of": place} or {"film": id}
    here: dict | None = None
    for n, line in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
        new = FILM.match(line)
        into, scene = INTO.match(line), SCENE.match(line)
        if new or scene:
            if scene and film is None:
                raise ValueError(f"Line {n}: a scene stands under no film.")
            here = {"is": "film" if new else "scene", "title": (new or scene)[1], "about": "", "said": [],
                    **({} if new else film)}
            if not here["title"]:
                raise ValueError(f"Line {n}: the {here['is']} has no name.")
            if new:
                film = {"of": len(out)}
            out.append(here)
        elif into:
            film, here = {"film": into[1].lower()}, None
        elif HEADING.match(line):
            raise ValueError(f"Line {n} is a heading of another form.")
        elif here is not None:
            about = None if here["about"] else ABOUT[here["is"]].match(line)
            if about:
                here["about"] = about[1].strip()
            else:
                here["said"].append(line)
    for x in out:
        x["said"] = re.sub(r"\n{3,}", "\n\n", "\n".join(x["said"]).strip())
        if not x["about"]:
            raise ValueError(f"The {x['is']} {x['title']} has no {'About' if x['is'] == 'film' else 'Purpose'} line.")
    if not out:
        raise ValueError("There is no film and no scene in this draft.")
    return out


def _lines(text: str) -> list[tuple[str, str]]:
    """[(a line, how it ends)]; the last one ends with nothing."""
    parts = re.split(r"(\r\n|\n)", text)
    return list(zip(parts[::2], [*parts[1::2], ""]))


def words(raw: bytes) -> str:
    """A text file's words with one kind of line end and no byte order mark; UnicodeDecodeError when it is not UTF-8."""
    return raw.decode("utf-8-sig").replace("\r\n", "\n")


def same(a: str, b: str) -> bool:
    return a.rstrip("\n") == b.rstrip("\n")


def as_it_was_kept(raw: bytes, new: str) -> bytes:
    """The new words as the file raw keeps its own: its byte order mark, the line end of every line that stays (the most
    used one for the others) and its blank lines at the end."""
    old = _lines(raw.decode("utf-8-sig"))
    ends = [e for _, e in old if e]
    usual = "\r\n" if ends.count("\r\n") > len(ends) / 2 else "\n"
    was = [x for x, _ in old]
    tail = len(old) - len("\n".join(was).rstrip("\n").split("\n"))
    fresh = new.replace("\r\n", "\n").rstrip("\n").split("\n") + [""] * tail
    out = [[x, usual] for x in fresh]
    if len(set(ends)) > 1:  # only then does it matter which line is which; what is alike at both ends needs no search
        most = min(len(was), len(fresh))
        top = next((i for i in range(most) if was[i] != fresh[i]), most)
        end = next((i for i in range(most - top) if was[-1 - i] != fresh[-1 - i]), most - top)
        middle = SequenceMatcher(None, was[top:len(was) - end], fresh[top:len(fresh) - end]).get_matching_blocks()
        for a, b, n in ((0, 0, top), *((top + a, top + b, n) for a, b, n in middle), (len(was) - end, len(fresh) - end, end)):
            for i in range(n):
                out[b + i][1] = old[a + i][1] or usual
    out[-1][1] = ""
    return (b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b"") + "".join(x + e for x, e in out).encode("utf-8")


# --------------------------------------------------------------------------- the campaign file
def read_file(fp, path: Path) -> bytes:
    try:
        raw = path.read_bytes()
        words(raw)
    except UnicodeDecodeError:
        raise fp.refusal("The campaign file is not UTF-8 text, so it is left alone. Save it as UTF-8 first.")
    except OSError:
        raise fp.refusal("The campaign file cannot be read. It may be open in another program.")
    return raw


def read_campaign(fp, L) -> tuple[Path, bytes]:
    """The world's campaign file as it is now, or a refusal."""
    value = fp.campaign_file(L.data)
    if not value:
        raise fp.refusal("This world has no campaign file yet. Its place is set in the world's settings.")
    path = fp.check_campaign_file(L, value)
    return path, read_file(fp, path)


def check_write(fp, L, s: dict) -> tuple[Path, bytes, str]:
    """The change that may be written to the campaign file now: (the file, what it holds, the new words), or a refusal.
    The page asks the same before it offers the press."""
    c = last_campaign(s)
    if not is_open(c) or not c["new"].get("sha1"):
        raise fp.refusal("No change to the campaign file is waiting here.")
    path, raw = read_campaign(fp, L)
    if fp.posix(path) != c.get("from"):
        raise fp.refusal("This change was drafted for another campaign file than the one set now. Draft it again.")
    if _sha(raw) != c["was"].get("sha1"):
        raise fp.refusal(CHANGED)
    try:
        new = fp.abs_path(L, c["new"]["path"]).read_bytes()
    except OSError:
        raise fp.refusal("The drafted text is not there any more. Draft it again.")
    if _sha(new) != c["new"]["sha1"]:
        raise fp.refusal("The drafted text was changed after it was handed in. Draft it again.")
    return path, raw, words(new)


def undo_write(fp, L, save: dict, change: dict) -> tuple[str, bytes] | None:
    """For fp revert, of a change of the ledger that was a write of the campaign file (or the undo of one): the file and
    the words that go back into it. None for any other change; a refusal when they cannot go back."""
    p = change["path"]
    if p[:1] != ["sessions"] or p[2:3] != ["campaign"] or p[4:] != ["written"]:
        return None
    c = next((c for s in _dicts(L.data.get("sessions")) if s["id"] == p[1] for c in _dicts(s.get("campaign"))
              if c["id"] == p[3]), None)
    if c is None:
        raise fp.refusal("The session notes this was written from were removed since.")
    kept = L.kept_copy(save, c.get("from"))
    if kept is None:
        raise fp.refusal("The copy of the campaign file from before is not kept any more, so this cannot be undone here.")
    path, raw = read_campaign(fp, L)
    if fp.posix(path) != c.get("from"):
        raise fp.refusal("The world's campaign file is another one now, so the earlier one is left alone.")
    then = change["after"].get("sha1") if isinstance(change.get("after"), dict) else c["was"].get("sha1")
    if _sha(raw) != then:
        raise fp.refusal("The campaign file was changed since, so it is left as it is.")
    return c["from"], kept.read_bytes()


def facts(fp, L, s: dict) -> dict:
    """A session as the page and fp session list say it. campaign: None, or {"id", "state": drafting | ready | blocked |
    written | struck, "why", "at", "mark", "texts": (before, after) while it is ready or blocked}."""
    data, out = L.data, []
    films = {f["id"] for f in data.get("films") or []}
    scenes = {sc["id"] for sc in data["scenes"]}
    for c in candidates(s):
        kind = "film" if c.get("is") == "film" else "scene"
        made = c.get("made") if isinstance(c.get("made"), str) else None
        film = made if kind == "film" else next((sc.get("film") for sc in data["scenes"] if sc["id"] == made), None)
        out.append({"id": c["id"], "is": kind, "state": c.get("state"), "of": c.get("of"), "film": c.get("film"),
                    **{k: str(c.get(k) or "") for k in ("title", "about", "said")}, "made": made, "made_film": film,
                    "gone": bool(made) and made not in (films if kind == "film" else scenes)})
    c, said = last_campaign(s), None
    if c is not None:
        written = c.get("written") if isinstance(c.get("written"), dict) else None
        said = {"id": c["id"], "why": None, "at": (written or {}).get("at") or c.get("struck") or c.get("date"),
                "state": "written" if c.get("written") else "struck" if c.get("struck") else "drafting"}
        if is_open(c) and c["new"].get("sha1"):
            said.update(state="ready", mark=mark(c))
            try:
                check_write(fp, L, s)
            except fp.UserError as e:
                said.update(state="blocked", why=str(e).splitlines()[0])
            try:
                said["texts"] = tuple(words(fp.abs_path(L, c[k]["path"]).read_bytes()) for k in ("was", "new"))
            except (OSError, UnicodeDecodeError):
                pass
    return {"id": s["id"], "title": str(s.get("title") or s["id"]), "date": s.get("date"), "path": s.get("path"),
            "candidates": out, "campaign": said}


def in_short(s: dict) -> dict:
    """A session as a change is told by, from the ledger alone."""
    kinds, c = [x["is"] for x in waiting(s)], last_campaign(s)
    return {"title": str(s.get("title") or ""),
            "waiting": ", ".join(_count(kinds.count(k), k) for k in ("film", "scene") if k in kinds),
            "campaign file change": "" if c is None else "written" if c.get("written") else "struck" if c.get("struck")
            else "waiting" if c["new"].get("sha1") else "being drafted"}


def not_now(fp, L, s: dict, routine: str) -> str | None:
    """Why a first draft with this routine is not started from these notes, one sentence, or None when it may be."""
    if routine == "films-from-notes":
        return "Films and scenes from these notes are drafted already. To have them drafted anew, ask Claude." if waiting(s) else None
    c = facts(fp, L, s)["campaign"]
    if c and c["state"] == "ready":
        return "A change to the campaign file is drafted already. To have it drafted anew, ask Claude."
    try:
        read_campaign(fp, L)
    except fp.UserError as e:
        return str(e).splitlines()[0]
    return None


# --------------------------------------------------------------------------- fp session
def command(fp, a) -> int:
    L = fp.Ledger(a.project).load()
    if a.op == "list":
        return _list(fp, L, a)
    if a.op == "add":
        return _add(fp, L, a)
    s = next((x for x in L.data.get("sessions") or [] if x["id"] == a.nid), None)
    if s is None:
        raise fp.UserError(f"There are no session notes {a.nid or ''}".rstrip() + ".")
    return {"candidates": _candidates, "settle": _settle, "campaign": _campaign, "propose": _propose, "strike": _strike,
            "write": _write, "remove": _remove}[a.op](fp, L, s, a) or 0


def _list(fp, L, a) -> int:
    rows = [facts(fp, L, s) for s in L.data.get("sessions") or []]
    for r in rows:
        if r["campaign"]:
            r["campaign"].pop("texts", None)
    if a.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return 0
    for r in rows:
        print(f"{r['id']} \"{r['title']}\": {r['path']}")
        for c in r["candidates"]:
            print(f"  {c['id']} {c['is']} \"{c['title']}\" {c['state']}" + (f" as {c['made']}" if c["made"] else "")
                  + (f", in {c['of'] or c['film']}" if c["is"] == "scene" else ""))
        c = r["campaign"]
        if c:
            print(f"  campaign change {c['id']} {c['state']}" + (f": {c['why']}" if c["why"] else ""))
    print(f"session notes: {len(rows)}; campaign file {'set' if fp.campaign_file(L.data) else 'not set'}")
    return 0


def _add(fp, L, a) -> int:
    title = fp.free_text(a.title or "", "the title", 200)
    if not title or a.file is None:
        raise fp.refusal("Session notes need a title and their text.", f"fp session {L.cli} add --title T --file F")
    text = fp._utf8(fp.need_file(L, a.file).read_bytes(), "the notes")
    text = "".join(ch for ch in text.replace("\r", "\n") if ch in "\n\t" or ch >= " ").strip()
    if not text:
        raise fp.refusal("The notes are empty.")
    if len(text) > NOTES_MAX:
        raise fp.refusal(f"The notes are too long: {len(text)} characters, and {NOTES_MAX} is the most. Add them in two parts.")
    sessions = L.data.setdefault("sessions", [])
    nid, n = fp.next_id(sessions, "n", L.data, "sessions_seq")
    path, raw = f"{FOLDER}/{nid}/notes.md", (text + "\n").encode("utf-8")
    if fp.abs_path(L, path).exists():
        raise fp.UserError(f"{path} is there already and is not written over: move it away first")
    sessions.append({"id": nid, "title": title, "path": path, "sha1": _sha(raw), "bytes": len(raw), "date": fp.now(),
                     "by": fp.actor(), "candidates": [], "campaign": []})
    L.data["sessions_seq"] = n
    L.save(f"session notes {nid} added: {title}", writes=[(path, raw)])
    print(f"session notes {nid} added: {title}")
    return 0


def _candidates(fp, L, s, a) -> int:
    """Take a draft of films and scenes in (FORM); those that still wait are replaced, settled ones stay."""
    if not a.path:
        raise fp.refusal("Name the file that holds the draft.", f"fp session {L.cli} candidates {s['id']} FILE")
    f = fp.need_file(L, a.path)
    if not f.is_relative_to(L.dir.resolve()):
        raise fp.UserError("the draft must be a file of this world")
    try:
        found = parse(fp._utf8(f.read_bytes(), "the draft"))
    except ValueError as e:
        raise fp.refusal(str(e), FORM)
    if len(found) > MOST:
        raise fp.refusal(f"This draft holds {len(found)} films and scenes; {MOST} is the most.")
    kept, ids = [c for c in candidates(s) if c.get("state") != "waiting"], []
    s["candidates"], fresh = candidates(s), []
    for x in found:
        cid, n = fp.next_id(s["candidates"] + fresh, "c", s, "candidates_seq", 2)
        s["candidates_seq"] = n
        ids.append(cid)
        if x.get("film"):
            fp.find_film(L.data, x["film"])
        fresh.append({"id": cid, "is": x["is"], **({"of": ids[x["of"]]} if "of" in x else {}),
                      **({"film": x["film"]} if "film" in x else {}),
                      "title": fp.free_text(x["title"], f"the name of {x['title'][:40]}", 200),
                      "about": fp.free_text(x["about"], f"the line under {x['title'][:40]}", fp.ABOUT_MAX),
                      "said": fp.long_text(x["said"], f"what the notes say of {x['title'][:40]}", SAID_MAX),
                      "state": "waiting"})
    s["candidates"] = kept + fresh
    films = sum(c["is"] == "film" for c in fresh)
    said = (f"session notes {s['id']}: {_count(films, 'film')} and {_count(len(fresh) - films, 'scene')} drafted, waiting "
            "for the director")
    L.save(said)
    print(said)
    if f.parent == (L.dir / FOLDER / s["id"]).resolve() and f.name == DRAFT:
        f.unlink(missing_ok=True)  # its words are in the ledger now
    return 0


def _count(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _ids(fp, text: str | None) -> list[str]:
    return list(dict.fromkeys(fp.name_list(text or "")))


def _settle(fp, L, s, a) -> int:
    """Make films and scenes of candidates and leave others out, in one save. A scene takes its film along."""
    accept, strike = _ids(fp, a.accept), _ids(fp, a.strike)
    by, open_ = {c["id"]: c for c in candidates(s)}, {c["id"] for c in waiting(s)}
    if not accept and not strike:
        raise fp.refusal("Pick at least one to accept or to strike.")
    if set(accept) & set(strike) or not {*accept, *strike} <= open_:
        raise fp.refusal("What waits here changed since it was shown. Look again.")
    for c in waiting(s):  # a struck film takes its scenes along
        if c.get("of") in strike and c["id"] not in strike:
            if c["id"] in accept:
                raise fp.refusal(f"The scene {c['title']} belongs to a film that is left out.")
            strike.append(c["id"])
    accept += [f for f in dict.fromkeys(by[x].get("of") for x in accept) if f in open_ and f not in accept]
    events = []
    for c in sorted((by[x] for x in accept), key=lambda c: c["is"] != "film"):  # films first: a scene goes into one
        if c["is"] == "film":
            film = fp.new_film(L.data, c["title"], c["about"])
            if c.get("said"):
                film["background"] = c["said"]
            c["made"] = film["id"]
        else:
            of = by.get(c.get("of"))
            if of is not None and not (of["state"] == "accepted" and of.get("made")) and of["id"] not in accept:
                raise fp.refusal(f"The film of the scene {c['title']} was left out, so there is none to put it in.")
            film = fp.find_film(L.data, of["made"] if of else c.get("film") or "")
            sc = fp.new_scene(L.data, _free_scene(fp, L), c["title"], c["about"], film["id"])
            if c.get("said"):
                fp.add_note(sc, c["said"], by="claude")
            c["made"] = sc["id"]
        c["state"] = "accepted"
        events.append(f"{c['is']} {c['made']} \"{c['title']}\"" + ("" if c["is"] == "film" else f" in film {film['id']}"))
    for x in strike:
        by[x]["state"] = "struck"
    said = f"session notes {s['id']}: " + "; ".join(x for x in (
        f"made {', '.join(events)}" if events else "",
        "left out " + ", ".join(f"\"{by[x]['title']}\"" for x in strike) if strike else "") if x)
    L.save(said)
    print(said)
    return 0


def _free_scene(fp, L) -> str:
    """The next scene id no scene, shot, job or folder of this world goes by."""
    n = max((int(m[1]) for sc in L.data["scenes"] if (m := re.fullmatch(r"s(\d{1,6})", sc["id"]))), default=0) + 1
    while next(fp.id_owners(L.data, f"s{n:02d}"), None) or (L.dir / "scenes" / f"s{n:02d}").exists():
        n += 1
    return f"s{n:02d}"


def _campaign(fp, L, s, a) -> int:
    """Copy the campaign file into the world for a turn to edit. A change that is open, on the file as it is now, is
    carried on."""
    path, raw = read_campaign(fp, L)
    c = last_campaign(s)
    if not (is_open(c) and c.get("from") == fp.posix(path) and c["was"].get("sha1") == _sha(raw)
            and all(fp.abs_path(L, c[k]["path"]).is_file() for k in ("was", "new"))):
        s["campaign"] = _dicts(s.get("campaign"))
        cid, n = fp.next_id(s["campaign"], "", s, "campaign_seq")
        s["campaign_seq"] = n
        was, new = (f"{FOLDER}/{s['id']}/{k}_{cid}.md" for k in ("was", "campaign"))
        c = {"id": cid, "from": fp.posix(path), "was": {"path": was, "sha1": _sha(raw), "bytes": len(raw)},
             "new": {"path": new}, "date": fp.now()}
        s["campaign"].append(c)
        L.save(f"session notes {s['id']}: the campaign file copied, for a change to be drafted",
               writes=[(was, raw), (new, words(raw).encode("utf-8"))])
    print(f"edit {c['new']['path']} ({len(raw)} bytes), then: fp session {L.cli} propose {s['id']}")
    return 0


def _propose(fp, L, s, a) -> int:
    """Hand the edited copy in: from here the director sees it."""
    c = last_campaign(s)
    if not is_open(c):
        raise fp.refusal("There is no copy of the campaign file to hand in.", f"fp session {L.cli} campaign {s['id']}")
    try:
        was, new = (fp.abs_path(L, c[k]["path"]).read_bytes() for k in ("was", "new"))
    except OSError:
        raise fp.refusal("The copy of the campaign file is not there any more.", f"fp session {L.cli} campaign {s['id']}")
    text = fp._utf8(new, "the drafted text")
    if len(new) > CAMPAIGN_BYTES or not text.strip():
        raise fp.refusal("The drafted text is empty." if not text.strip() else "The drafted text is longer than 1 MB.")
    if same(text, words(was)):
        raise fp.refusal("The drafted text is the campaign file as it is: there is no change to hand in.")
    if c["new"].get("sha1") == _sha(new):
        raise fp.refusal("This change is handed in already.")
    c["new"].update(sha1=_sha(new), bytes=len(new))
    said = f"session notes {s['id']}: a change to the campaign file drafted, waiting for the director"
    L.save(said)
    print(said)
    return 0


def _shown(fp, s: dict, a) -> dict:
    """The change the press is about: the one that was on screen."""
    c = last_campaign(s)
    if not is_open(c) or not c["new"].get("sha1"):
        raise fp.refusal("No change to the campaign file is waiting here.")
    if a.seen != mark(c):
        raise fp.refusal("The drafted change is not the one that was shown. Look again.")
    return c


def _strike(fp, L, s, a) -> int:
    c = _shown(fp, s, a)
    c["struck"] = fp.now()
    said = f"session notes {s['id']}: the change to the campaign file struck"
    L.save(said)
    print(said)
    return 0


def _write(fp, L, s, a) -> int:
    """The one write to the campaign file: the change on screen, over the file it was drafted from."""
    c = _shown(fp, s, a)
    path, raw, text = check_write(fp, L, s)
    new = as_it_was_kept(raw, text)
    try:
        with open(path, "r+b") as h:  # before anything is touched: may it be written, and is it still what was read
            if h.read() != raw:
                raise fp.refusal(CHANGED)
    except OSError:
        raise fp.refusal(fp.NOT_WRITTEN)
    c["written"] = {"at": fp.now(), "sha1": _sha(new)}
    with fp.outside_write(L, path, raw):
        L.save(f"session notes {s['id']}: the change written to the campaign file", writes=[(c["from"], new)])
    print(f"session notes {s['id']}: the change is written to the campaign file")
    return 0


def _remove(fp, L, s, a) -> int:
    """Take a session's notes and drafts out, files included; the films and scenes made from them stay."""
    paths = [s.get("path"), *(c[k].get("path") for c in _dicts(s.get("campaign")) for k in ("was", "new")
                              if isinstance(c.get(k), dict)), f"{FOLDER}/{s['id']}/{DRAFT}"]
    home = (L.dir / FOLDER / s["id"]).resolve()
    paths = [p for p in paths if isinstance(p, str) and (f := fp.abs_path(L, p).resolve()).is_relative_to(home) and f.is_file()]
    L.data["sessions"] = [x for x in L.data["sessions"] if x is not s]
    named = fp._named_paths(L)
    L.save(f"session notes {s['id']} removed: {s.get('title')}", deletes=paths)
    print(f"session notes {s['id']} removed")
    for p in paths:
        why = fp._delete_file(L, fp.abs_path(L, p).resolve(), named)
        if why:
            print(f"notice: the file {p} stays ({why})")
    try:
        os.rmdir(home)
    except OSError:
        pass  # something of the director's is in it, or it is gone
    return 0
