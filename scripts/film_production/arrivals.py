#!/usr/bin/env python3
"""Review on arrival: which takes and pictures of a film go to Gemini by themselves, read from a ledger's data.

A film's switch (fp film set FID --review-arrivals on) is the director's standing go to upload what they add to that film
from then on. It holds only when the film's history says the director turned it on, and only in the very folder it was
turned on in: that go is a file outside the world's folder (GOES), so an opened archive, a copied folder and a ledger put
back from a copy start with it off. What counts as arriving is a take, or a picture of a
scene, a shot or the library, that a save of the director's first brought into the ledger after that, in this film (arrived):
nothing Claude added, nothing that was there before, nothing that came in by a move, a link or a revert. The desk sends them
(desk/arrival_runs.py). A rough still (rough_stills.py) never does: it only holds the place of a picture.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import sys
from collections import Counter
from pathlib import Path

if (_scripts := str(Path(__file__).resolve().parents[1])) not in sys.path:
    sys.path.insert(0, _scripts)
from film_production import changes as fp_changes, looks  # noqa: E402
from film_production.core import cut, files, guises, shelf  # noqa: E402

FIELD = "review_arrivals"  # on the film: {"on_since", "go"}
GOES = ".film_desk_turns/arrivals"  # in the projects folder: <go>.json per switch that is on, {"world", "folder"}
SINCE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")  # what the pages say it is on since; without it the switch is off
RUNGS = ("stills", "refs")  # a scene's pictures; its guide and animatic are not pictures
BOARDS = ("board", "paint")


def _place(world: Path) -> dict:
    """The folder itself, not its name: one that was deleted and made again, or copied, has another number."""
    world = Path(world).resolve()
    return {"world": os.path.normcase(str(world)), "folder": os.stat(world).st_ino}


def _go_file(world: Path, go) -> Path | None:
    return Path(world).resolve().parent / GOES / f"{go}.json" if isinstance(go, str) and re.fullmatch(r"[0-9a-f]{32}", go) else None


def give(world: Path) -> str:
    """A new go for a switch that is turned on in this folder."""
    go = secrets.token_hex(16)
    f = _go_file(world, go)
    f.parent.mkdir(parents=True, exist_ok=True)
    files.swap_in(f, files.as_json(_place(world)))
    return go


def take_back(world: Path, go) -> None:
    if holds(world, go):  # a copied folder's ledger names the go of the folder it came from
        _go_file(world, go).unlink(missing_ok=True)


def holds(world: Path, go) -> bool:
    """Whether this go was given in this very folder and not taken back."""
    f = _go_file(world, go)
    try:
        return f is not None and json.loads(f.read_text(encoding="utf-8")) == _place(world)
    except (OSError, ValueError):
        return False


def _saves(data):
    """The ledger's saves with their changes, oldest first; an entry edited by hand into another shape is no save."""
    saves = [(e, [c for c in e["changes"] if isinstance(c, dict) and isinstance(c.get("path"), list) and c["path"]])
             for e in data.get("log") or [] if isinstance(e, dict) and isinstance(e.get("n"), int) and isinstance(e.get("changes"), list)]
    yield from shelf.told_flat(data, saves)


def since(data, film: dict, world: Path) -> int | None:
    """The number of the save that turned the film's switch on, or None: it is off."""
    sw = film.get(FIELD)
    if not isinstance(sw, dict) or not isinstance(sw.get("on_since"), str) or not SINCE.fullmatch(sw["on_since"]) or not holds(world, sw.get("go")):
        return None
    n = None
    for e, changes in _saves(data):
        if any(c["path"][:3] == ["films", film["id"], FIELD] or c["path"] == ["films", film["id"]] for c in changes):
            n = e["n"] if e.get("by") == "director" and "reverts" not in e else None  # a revert does not say what is sent
    return n


def _added(path: list, after) -> tuple[str, str] | None:
    """(the review's item key, the file) of a change that adds a take or a picture, or None."""
    match path:
        case ["scenes", _, "jobs", jid, "takes", n]:
            key = f"take:{jid}/{n}"
        case ["scenes", sid, "artifacts", rung, "versions", _] if rung in RUNGS:
            key = f"rung:{sid}/{rung}"
        case ["scenes", _, "shots", shot, "artifacts", kind, "versions", _] if kind in BOARDS:
            key = f"shot:{shot}"
        case ["library", rid]:
            key = f"library:{rid}"
        case ["library", rid, "path"]:
            return (f"library:{rid}", after) if isinstance(after, str) and after else None
        case _:
            return None
    if not isinstance(after, dict) or not isinstance(after.get("path"), str) or not after["path"]:
        return None
    return None if key.startswith("library:") and after.get("kind") != "image" else (key, after["path"])


def _marks(path: list, x):
    """The path and the contents (sha1) of every take, picture and version at this place of the ledger or below it."""
    if isinstance(x, dict):
        for k, v in x.items():
            yield from _marks([*path, k], v)
    elif isinstance(x, list):
        for v in x:
            yield from _marks([*path, ""], v)
    elif isinstance(x, str) and x and (path[-1] in ("sheet", "plate", "sheet_sha1", "plate_sha1") or (
            path[-1] in ("path", "sha1") and path[-3:-2] and path[-3] in ("takes", "versions", "library"))):
        yield x


def _in_film(key: str, holder: str, fid: str, films: dict, scenes: dict) -> bool:
    """Whether the item lay in the film. holder: the scene it is of, or the library entry; films: scene -> its film;
    scenes: library entry -> its scenes."""
    of = scenes.get(holder) if key.startswith("library:") else [holder]
    return any(isinstance(s, str) and films.get(s) == fid for s in (of if isinstance(of, list) else []))


def _holder_now(data, key: str) -> str | None:
    kind, _, ident = key.partition(":")
    head = ident.partition("/")[0]
    if kind == "library":
        return next((x["id"] for x in data.get("library") or [] if x["id"] == ident and x.get("kind") == "image"), None)
    if kind == "rung":
        return head
    return next((sc["id"] for sc in data["scenes"] for x in sc["jobs" if kind == "take" else "shots"] if x["id"] == head), None)


def arrived(data, film: dict, world: Path) -> list[dict]:
    """[{id, key, path, date}]: what arrived in the film since its switch went on, oldest first; [] when it is off.

    One rule: a picture or take arrives once, in the save that first brings it into the ledger, and in the film it lay in
    then. That save must be the director's, and the film this one. Whatever comes later to something that is there already (its
    scene goes to another film, its entry gets a scene, a file is registered a second time) is no arrival."""
    n0 = since(data, film, world)
    if n0 is None:
        return []
    saves = [(e, changes) for e, changes in _saves(data) if e["n"] > n0]
    # back from now to the switch: where each item lay when its save was done, and what the ledger held before all of them
    films = {sc["id"]: sc.get("film") for sc in data["scenes"]}
    scenes = {x["id"]: x.get("scenes") for x in data.get("library") or []}
    now = dict(films), dict(scenes)
    held = Counter(m for k, x in data.items() if k != "log" for m in _marks([k], [shelf.flat(y) for y in x] if k == "library" else x))
    adds = []
    for e, changes in reversed(saves):
        hits = [(hit, c["path"][1]) for c in changes if _directors(e) and (hit := _added(c["path"], c.get("after")))]
        adds.append([hit for hit, holder in hits if _in_film(hit[0], holder, film["id"], films, scenes)])
        for c in changes:
            path, was = c["path"], c.get("before")
            held.subtract(_marks(path, c.get("after")))
            held.update(_marks(path, was))
            for top, field, lay in (("scenes", "film", films), ("library", "scenes", scenes)):
                if path[0] == top and (len(path) == 2 or path[2:] == [field]):
                    lay[path[1]] = was.get(field) if len(path) == 2 and isinstance(was, dict) else was if len(path) == 3 else None
    known, out = {m for m, n in held.items() if n > 0}, {}
    quick = {t["path"] for x in data.get("library") or [] for t in shelf.takes(x) if looks.made_rough(t)} | {
        v["path"] for sc in data["scenes"] for sh in sc["shots"] for v in _boards(sh) if v.get("rough")}
    for (e, changes), hits in zip(saves, reversed(adds)):
        own = {path for key, path in hits if key.startswith("shot:")}
        for key, path in hits:
            if path in quick:
                continue
            if key.startswith("library:") and path in own:
                continue  # one file that came in as a shot's own picture and as the library's goes once, as the shot's
            place = next(c["path"] for c in changes if _added(c["path"], c.get("after")) == (key, path))
            its = {path, *(m for c in changes if c["path"][:len(place)] == place or c["path"] == [*place[:-1], "sha1"]
                           for m in _marks(c["path"], c.get("after")))}
            holder = _holder_now(data, key)
            if not its & known and holder is not None and _in_film(key, holder, film["id"], *now):
                out[key, path] = {"id": f"{e['n']}:{key}", "key": key, "path": path, "date": e.get("date") or ""}
        known.update(m for c in changes for m in _marks(c["path"], c.get("after")))
    return list(out.values())


def stands(data, fid: str, world: Path, key: str, path: str) -> bool:
    """Whether this still goes by itself: the film is there with its switch on, and the take or picture waits in it. Asked
    again right before the tool is started."""
    film = next((f for f in data.get("films") or [] if f["id"] == fid), None)
    return film is not None and any(a["key"] == key and a["path"] == path and waits(data, a) for a in arrived(data, film, world))


def _boards(sh: dict) -> list[dict]:
    return [v for v in ((sh.get("artifacts") or {}).get("board") or {}).get("versions") or [] if isinstance(v, dict) and v.get("path")]


def _directors(e: dict) -> bool:
    return e.get("by") == "director" and "reverts" not in e


def vouched(data, film: dict, world: Path, place: list, values: dict) -> bool:
    """Whether the picture held at a place of the ledger ({field: value}: its path and its contents) is the director's: a
    save of theirs put exactly it there, or it was there when the switch went on."""
    return _put(data, film, world, {tuple(place): values})


def _put(data, film: dict, world: Path, held: dict) -> bool:
    """vouched() for what stands at several places at once: {place: {field: value}}."""
    n0 = since(data, film, world)
    values = {(*place, f): v for place, its in held.items() for f, v in its.items()}
    if n0 is None or not all(values.values()):
        return False
    at, crossed = dict(values), False  # at: what the places held after the save that is looked at
    for e, changes in reversed(list(_saves(data))):
        if e["n"] <= n0 and not crossed:
            crossed = True
            if at == values:
                return True
        was = dict(at)
        for c in changes:
            path = tuple(c["path"])
            for spot in was:
                if spot[:len(path)] == path:
                    old = fp_changes.at(c.get("before"), spot[len(path):])
                    was[spot] = None if old is fp_changes.MISSING else old
        if was != at and at == values and _directors(e):
            return True
        at = was
    return False


def look_vouched(data, film: dict, world: Path, kind: str, name: str, gid: str, entry: dict) -> bool:
    """Whether the picture in use of a look is the director's: they made this library entry its picture with the file it has, or gave it
    this file, or both were so when the switch went on. Until 2026-12-27 the picture stood as a path on the character or the place:
    what was saved then is judged by that."""
    book, word, _ = guises.KINDS[kind]
    place, file = ("bible", book, name, "guises", gid), {k: shelf.file(entry).get(k) for k in ("path", "sha1")}
    n0, held = since(data, film, world), {("library", entry["id"]): file, place: {"picture": entry["id"]}}
    since_ = [c for e, changes in _saves(data) if n0 is not None and e["n"] > n0 for c in changes]
    at = lambda c, spot, side: fp_changes.at(c.get(side), spot[len(c["path"]):]) if spot[:len(c["path"])] == tuple(c["path"]) else fp_changes.MISSING  # noqa: E731
    if gid != guises.FIRST or any(at(c, (*place, "picture"), side) is not fp_changes.MISSING for c in since_ for side in ("before", "after")):
        return _put(data, film, world, held)
    old = {("bible", book, name): {word: file["path"], f"{word}_sha1": file["sha1"]}}
    if any(at(c, ("bible", book, name, word), side) is not fp_changes.MISSING for c in since_ for side in ("before", "after")):
        return _put(data, film, world, old)
    return _put(data, film, world, held)


def _linked(data, film: dict, world: Path, holder: list, field: str, names) -> bool:
    """Whether the director made this shot or job name something, or it did when the switch went on. holder: ["jobs", id] or
    ["shots", id], in whatever scene; names: whether a value of the field names it."""
    n0 = since(data, film, world)
    for e, changes in reversed(list(_saves(data))):
        if n0 is None or e["n"] <= n0:
            break
        held = {"before": False, "after": False}
        for c in changes:
            if c["path"][:1] != ["scenes"] or c["path"][2:4] != holder:
                continue
            for side in held:
                value = c.get(side)
                if len(c["path"]) == 4:
                    value = value.get(field) if isinstance(value, dict) else None
                elif c["path"][4:] != [field]:
                    continue
                held[side] |= names(value)
        if held["after"] and not held["before"]:
            return _directors(e)
    return n0 is not None


def job_ref_vouched(data, film: dict, world: Path, job: str, ref: str) -> bool:
    """Whether the director put this library picture on the job, or it was there when the switch went on."""
    return _linked(data, film, world, ["jobs", job], "refs",
                   lambda refs: isinstance(refs, list) and any(isinstance(r, dict) and r.get("ref") == ref for r in refs))


def _scene_said(data, film: dict, world: Path, sid: str, spot: tuple, value) -> bool | None:
    """Whether the director had the scene say this; None when it said so already as the switch went on, or was brought into this shape."""
    n0, spot = since(data, film, world), ("scenes", sid, *spot)
    for e, changes in reversed(list(_saves(data))):
        if n0 is None or e["n"] <= n0:
            break
        for c in changes:
            path = tuple(c["path"])
            if spot[:len(path)] == path and [fp_changes.at(c.get(k), spot[len(path):]) == value for k in ("before", "after")] == [False, True]:
                return _directors(e)
    return None


def shown_vouched(data, film: dict, world: Path, sc: dict, shot: dict, kind: str, name: str) -> bool:
    """Whether the director put this cast member or place in the shot (or this place in its scene) with the look it has there, or it was
    so when the switch went on."""
    gid = guises.worn(data, sc, kind, name)
    if gid != guises.FIRST and _scene_said(data, film, world, sc["id"], ("guises", guises.KINDS[kind][0], name), gid) is False:
        return False
    if kind == "location" and shot.get("location") != name and (said := _scene_said(data, film, world, sc["id"], ("location",), name)) is not None:
        return said
    return _linked(data, film, world, ["shots", shot["id"]], kind, lambda x: x == name or isinstance(x, list) and name in x)


def covers(path: str, of) -> bool:
    """Whether this file is the version at path, or one inside it when that is a folder."""
    return isinstance(of, str) and (of == path or of.startswith(f"{path}/"))


def reported(data, a: dict) -> bool:
    """Whether Gemini's facts on this arrival are there, whoever asked for them: a description or a story read is not that."""
    return any(r.get("item") == a["key"] and r.get("by") == "gemini" and not r.get("brief") and covers(a["path"], r.get("of"))
               and str(r.get("date") or "") >= a["date"] for r in data.get("reports") or [])


def waits(data, a: dict) -> bool:
    """Whether it still waits for the facts: it is there, it is the version in use, nobody ruled it, nothing is on file."""
    kind, _, ident = a["key"].partition(":")
    if kind == "library":
        return any(x["id"] == ident and shelf.path(x) == a["path"] for x in data.get("library") or []) and not reported(data, a)
    entry = None
    if kind == "take":
        entry = cut.take_ref(data, ident)
        entry = entry if entry and entry.get("path") == a["path"] and not cut.job_of(data, ident.partition("/")[0])[1].get("archived") else None
    for sc in data["scenes"] if kind != "take" else []:
        holders = [(sc, (ident.partition("/")[2],))] if kind == "rung" and sc["id"] == ident.partition("/")[0] else \
            [(sh, BOARDS) for sh in sc["shots"] if sh["id"] == ident] if kind == "shot" else []
        for holder, kinds in holders:
            for k in kinds:
                sl = (holder.get("artifacts") or {}).get(k) or {}
                entry = entry or next((v for v in sl.get("versions") or [] if v.get("path") == a["path"]
                                       and v.get("v") == sl.get("current")), None)
    return entry is not None and entry.get("verdict") == "pending" and not reported(data, a)
