"""One thing found by its id or name: a film, a scene, a shot, a take, a library entry."""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime
from pathlib import Path

from film_production.core import cut, idents, requests_store
from film_production.ledger.store import (
    Ledger, MARK_WORDS, _to_film, current, film_scenes, films_in_order, find_film, id_owners, next_vnum, slot, slots_of, store_path, vnum)
from film_production.ledger.words import FILM_KINDS, FILM_SCOPE, ID_RE, KINDS, KIND_SAID, PANEL_MARK, PROJECT, UserError, facts, now, num, posix, refusal


def resolve_scope(data, scope: str) -> tuple[str, dict, dict | None]:
    """(kind type, owner, scene) for a scope: a scene, shot or job id, `film:<fid>`, or the word `project` (owner = the
    ledger)."""
    if scope == PROJECT:
        return PROJECT, data, None
    if scope.startswith(FILM_SCOPE):
        return "film", find_film(data, scope[len(FILM_SCOPE):]), None
    hits = list(id_owners(data, scope))
    if not hits:
        raise UserError(f"unknown scope {scope}: not a scene, shot or take id")
    if len(hits) > 1:
        raise UserError(f"scope {scope} is ambiguous: " + ", ".join(f"{KIND_SAID.get(c, c)} in {sc['id']}" for c, _, sc in hits))
    return hits[0]


def check_id(data, ident: str, cat: str, scene: dict | None = None) -> None:
    """New ids are unique across scenes, shots and jobs (scopes are looked up by id alone)."""
    if not ID_RE.fullmatch(ident):
        raise UserError(f"bad id '{ident}': use letters, digits, _ . or -")
    if ident == PROJECT:
        raise UserError(f"'{PROJECT}' is the project's own scope word; pick another id")
    for c, _, sc in id_owners(data, ident):
        if c != cat or (scene is not None and sc is not scene):
            raise UserError(f"id {ident} is already a {KIND_SAID.get(c, c)} in scene {sc['id']}")
    alike = next((sc["id"] for sc in data["scenes"] if cat == "scene" and sc["id"] != ident and sc["id"].casefold() == ident.casefold()), None)
    if alike and not any(sc["id"] == ident for sc in data["scenes"]):  # each has folders by its id, and Windows holds the two for one
        raise UserError(f"id {ident} is the scene {alike} in other letters; pick another id")
    gone = next((x for x in requests_store.removed(data) if ident in x["ids"]), None)
    if gone:
        kind = gone.get("kind") or "film"
        raise refusal(f"The id {ident} is of the removed {KIND_SAID.get(kind, kind)} {gone['id']}, which can be put back. Pick another id.")


def scope_owner(data, a, kind_type: str, obj: dict, kind: str | None) -> tuple[str, dict]:
    """`project story|script` with --film: that film's slot. --film anywhere else is refused."""
    film = getattr(a, "film", None)
    if film is None:
        return kind_type, obj
    if kind_type == PROJECT and kind in FILM_KINDS:
        return "film", find_film(data, film)
    raise refusal("A film is named only for the project's story or script.", f"fp ... project story|script ... --film FID")


def norm_v(text: str) -> str:
    m = re.fullmatch(r"[vV]?(\d+)", str(text).strip())
    if not m or int(m.group(1)) < 1:
        raise UserError(f"bad version '{text}': use vN")
    return f"v{int(m.group(1))}"


def words_mark(world: Path, entry: dict) -> str:
    """What names the words of a version as they are now: the sha1 of its text as it reads (a turn can write over the file
    itself, and a name in it can become another), of anything else what it was registered with. An edit in place names the words it was made from by it."""
    f = Path(world) / str(entry.get("path") or "")
    if f.suffix.lower() in (".md", ".txt"):
        try:
            return hashlib.sha1(idents.spelled(f.read_bytes(), Path(world))).hexdigest()
        except OSError:
            pass  # not there: what was registered
    return entry.get("sha1") or hashlib.sha1(  # a folder has no sha1 of its own
        f"{entry.get('path')}|{entry.get('bytes')}|{entry.get('date')}".encode("utf-8", "replace")).hexdigest()


def chosen(sl: dict) -> tuple[dict | None, str]:
    """(the version in use, what an older ledger's rejection says about it, or ''). Everything that shows or sends a
    version asks here: a newer one that was rejected was passed over, or the one in use was rejected and none is left."""
    cur = current(sl)
    if cur is None:
        return None, ""
    newer = [x["v"] for x in sl["versions"] if isinstance(x, dict) and x.get("verdict") == "rejected"
             and vnum(x.get("v")) > vnum(cur.get("v"))]
    if newer:
        return cur, (f"{', '.join(newer)} {'is' if len(newer) == 1 else 'are'} newer and {'was' if len(newer) == 1 else 'were'} "
                     f"rejected earlier, so {cur['v']} is the one in use")
    return cur, (f"{cur['v']} is the one in use, though it was rejected earlier: no other version is left"
                 if cur.get("verdict") == "rejected" else "")


def kept_versions(data) -> list[dict]:
    """Every version the director marked "Keep this one", of every text and picture of the world."""
    return [x for _, sl in slots_of(data) if isinstance(sl, dict) and isinstance(sl.get("versions"), list)
            for x in sl["versions"] if isinstance(x, dict) and x.get("verdict") in KEEP_MARKS]


def rejected_words(L: "Ledger", film: dict | None = None) -> list[str]:
    """chosen's words for every idea, script, step and prompt of the film (or of every film): fp next and the page."""
    out = []
    for f in [film] if film else films_in_order(L.data):
        rows = [("the idea" if k == "story" else "the script", slot("film", f, k)) for k in FILM_KINDS]
        for sc in film_scenes(L.data, f):
            rows += [(f"the {RUNG_WORDS[k]} of {sc['id']}", slot("scene", sc, k)) for k in KINDS["scene"]]
            rows += [(f"the prompt of {jb['id']}", slot("job", jb, "prompt")) for jb in sc["jobs"]]
        out += [f"{what}: {said}" for what, sl in rows if (said := chosen(sl)[1])]
    return out


KEEP_MARKS = ("approved", "superseded")  # how a kept version is stored: superseded is an older ledger's earlier approval


def mark_of(x: dict, used: bool = False) -> str:
    """A version's mark in words: '', 'kept', 'kept earlier', 'retired', or an older ledger's 'rejected', which the one in
    use (used) is never marked with: chosen says it."""
    verdict = x.get("verdict") or ""
    if used and verdict == "rejected":
        return ""
    return MARK_WORDS.get(verdict, verdict) if isinstance(verdict, str) else ""


def version_note(x: dict) -> str:
    """A version's note, without the words an older ledger added about working ahead of the order."""
    return re.sub(r"(?:^|; )ahead of: .*$", "", str(x.get("note") or ""))


def version_words(cur: dict) -> str:
    """'v2', 'v2 kept': the version in use and its mark."""
    return f"{cur.get('v')} {mark_of(cur, True)}".strip()


def get_version(sl: dict, v: str) -> dict:
    for x in sl["versions"]:
        if x.get("v") == v:
            return x
    raise UserError(f"no version {v} (have: {', '.join(x['v'] for x in sl['versions']) or 'none'})")


def words_hint(name: str) -> str:
    """What a hint names in place of a text version's file: in a desk turn the words go with the call (called_words)."""
    return WORDS_FROM_CALL if PANEL_MARK in os.environ else f"<{name}>"


def new_version(L: Ledger, sl: dict, f: Path, note=None, parent=None, v=None, date=None, raw: bytes | None = None) -> dict:
    """Register a file as the next version (or an explicit one); the highest version is the one in use. Its verdict
    `pending` means no mark: nobody waits on it. raw: what the file will hold, when the save itself writes it."""
    v = v or f"v{next_vnum(sl)}"
    if any(x.get("v") == v for x in sl["versions"]):
        raise UserError(f"{v} is already registered")
    if vnum(v) <= sl.get("removed_max", 0):
        raise refusal(f"{v} is not given again: versions up to v{sl['removed_max']} were removed here. "
                      f"The next version is v{next_vnum(sl)}.")
    if parent:
        parent = norm_v(parent)
        get_version(sl, parent)
    sha, size, nfiles = facts(f) if raw is None else (hashlib.sha1(raw).hexdigest(), len(raw), None)
    if nfiles == 0:
        raise UserError(f"directory has no files: {posix(f)}")
    entry = {"v": v, "path": store_path(L, f), "note": note or "", "date": date or now(), "verdict": "pending",
             "sha1": sha, "bytes": size}
    if nfiles is not None:
        entry["files"] = nfiles
    if parent:
        entry["parent"] = parent
    sl["versions"].append(entry)
    if vnum(v) == max(vnum(x["v"]) for x in sl["versions"]):
        sl["current"] = v
    return entry


LOOKED_UP_MAX = 6  # questions one version keeps


def looked_up(a, entry: dict) -> None:
    """What was looked up online for this text and where (--looked-up, a file of desk/lookup.py): each question with the pages it was
    answered from, and not the answers, which stand in the conversation. A version edited in place keeps those it had."""
    if getattr(a, "looked_up", None) is None:
        return
    try:
        rows = json.loads(Path(a.looked_up).read_text(encoding="utf-8"))
        new = [{"question": str(x["question"])[:300], "by": str(x["by"])[:40], "sources": [{"title": str(s["title"])[:160], "url": s["url"]} for s in x["sources"]
                if re.fullmatch(r"https?://[^\s<>\"']{1,500}", s["url"])]} for x in rows if "why" not in x]
    except (OSError, ValueError, KeyError, TypeError):
        raise refusal("What was looked up could not be read.")
    had = entry.get("looked_up") or []
    if rows := [*had, *(x for x in new if x not in had)][-LOOKED_UP_MAX:]:
        entry["looked_up"] = rows


def add_note(target: dict, text: str, t=None, by: str = "director", date: str | None = None, **more) -> None:
    note = {**more, **({"t": num(t)} if t is not None else {})}
    note.update({"text": text, "by": by, "date": date or now()})
    target.setdefault("notes", []).append(note)


def check_date(text: str | None) -> None:
    if text:
        try:
            datetime.fromisoformat(text)
        except ValueError:
            raise refusal(f"The date '{text}' is not a calendar date such as 2026-10-30 or 2026-10-30T18:00:00Z.")


def find_take(job: dict, n: str) -> dict:
    if not str(n).isdigit():
        raise UserError(f"bad version number '{n}'")
    if t := cut.take_of(job, int(n)):
        return t
    raise UserError(f"take {job['id']} has no version {n}")


def motion(sc: dict) -> dict:
    """The scene's motion: {"mode": none|context|chain, "note"}; none when unset."""
    m = sc.get("motion") or {}
    return {"mode": m.get("mode") or "none", "note": m.get("note") or ""}


def job_grade(jb: dict) -> str:
    """draft | final: a label, what the job's takes are meant for. No check, refusal or price reads it. A job with no grade predates v4 (migrated as final)."""
    return jb.get("grade") or "final"


short_id, holds, replacing = cut.short_id, cut.holds, cut.replacing


def replaces_words(shots: list[str]) -> str:
    return f"replaces {', '.join(shots)} once a version of it is final"


def shots_in(L: Ledger, sc: dict, jb: dict, take: dict) -> cut.Filmed:
    """The shots a take's file holds: as kept with it, else as its job's shots stand."""
    return cut.filmed(take) or _to_film(L, sc, jb)


def filmed_now(L: Ledger, sc: dict, jb: dict) -> list[dict]:
    return _to_film(L, sc, jb).stored()


def shots_made(L: Ledger, job: dict) -> list[dict]:
    """What a take of the job made now keeps of its shots (made_with's shots): their order and lengths."""
    sc, _ = cut.job_of(L.data, job["id"])
    known = _to_film(L, sc, job)
    ids = known.starts(sc)
    return known.stored() + [{"id": s, "length_s": None} for s in job.get("shots") or [] if short_id(sc, s) not in ids]


RUNG_WORDS = {"beats": "beats list", "plan": "plan", "stills": "stills", "previs": "pre-vis", "blockout": "blockout",
              "refs": "reference pictures"}
WORDS_FROM_CALL = "-"  # in place of a file: the words come with the command (standard input)
