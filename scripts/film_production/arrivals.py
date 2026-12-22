#!/usr/bin/env python3
"""Review on arrival: which takes and pictures of a film go to Gemini by themselves, read from a ledger's data.

A film's switch (fp film set FID --review-arrivals on) is the director's standing go to upload what they add to that film
from then on. It holds only when the film's history says the director turned it on, and only in the very folder it was
turned on in: that go is a file outside the world's folder (GOES), so an opened archive, a copied folder and a ledger put
back from a copy start with it off. What counts as arriving is a take, or a picture of a
scene, a shot or the library, that a save of the director's added after that: nothing Claude added, nothing that was there
before, nothing a revert put back. The desk sends them (desk/arrival_runs.py).
"""
from __future__ import annotations

import json
import os
import re
import secrets
import sys
from pathlib import Path

if (_scripts := str(Path(__file__).resolve().parents[1])) not in sys.path:
    sys.path.insert(0, _scripts)
from film_production.core import cut, files  # noqa: E402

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
    for e in data.get("log") or []:
        if isinstance(e, dict) and isinstance(e.get("n"), int) and isinstance(e.get("changes"), list):
            changes = [c for c in e["changes"] if isinstance(c, dict) and isinstance(c.get("path"), list) and c["path"]]
            yield e, changes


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


def arrived(data, film: dict, world: Path) -> list[dict]:
    """[{id, key, path, date}]: what arrived in the film since its switch went on, oldest first; [] when it is off."""
    n0 = since(data, film, world)
    if n0 is None:
        return []
    scenes = {sc["id"] for sc in data["scenes"] if sc.get("film") == film["id"]}
    library = {x["id"]: x for x in data.get("library") or [] if x.get("kind") == "image" and scenes & set(x.get("scenes") or [])}
    out = {}
    for e, changes in _saves(data):
        if e["n"] <= n0:
            continue
        for c in changes:
            path = c["path"]
            was = c.get("before") if path[2:] == ["scenes"] and isinstance(c.get("before"), list) else []
            if path[2:] in (["film"], ["scenes"]) and not scenes & {x for x in was if isinstance(x, str)}:
                # moved into the film: what it held was there before; one that was in the film already stays in the row
                out = {k: a for k, a in out.items() if a["owner"] != path[1]}
            hit = _added(path, c.get("after"))
            if hit and e.get("by") == "director" and "reverts" not in e and (path[1] in scenes or path[1] in library):
                out[hit] = {"id": f"{e['n']}:{hit[0]}", "key": hit[0], "path": hit[1], "date": e.get("date") or "",
                            "owner": path[1]}
    return [{k: a[k] for k in ("id", "key", "path", "date")} for a in out.values()]


def _directors(e: dict) -> bool:
    return e.get("by") == "director" and "reverts" not in e


def vouched(data, film: dict, world: Path, place: list, values: dict) -> bool:
    """Whether the picture held at a place of the ledger ({field: value}: its path and its contents) is the director's: a
    save of theirs put exactly it there, or it was there when the switch went on."""
    n0 = since(data, film, world)
    if n0 is None or not all(values.values()):
        return False
    at, crossed, depth = dict(values), False, len(place)  # at: what the place held after the save that is looked at
    for e, changes in reversed(list(_saves(data))):
        if e["n"] <= n0 and not crossed:
            crossed = True
            if at == values:
                return True
        was = dict(at)
        for c in changes:
            if c["path"] == place:
                old = c.get("before") if isinstance(c.get("before"), dict) else {}
                was = {f: old.get(f) for f in at}
            elif c["path"][:depth] == place and len(c["path"]) == depth + 1 and c["path"][depth] in at:
                was[c["path"][depth]] = c.get("before")
        if was != at and at == values and _directors(e):
            return True
        at = was
    return False


def job_ref_vouched(data, film: dict, world: Path, job: str, ref: str) -> bool:
    """Whether the director put this library picture on the job, or it was there when the switch went on."""
    n0 = since(data, film, world)
    for e, changes in reversed(list(_saves(data))):
        if n0 is None or e["n"] <= n0:
            break
        held = {"before": False, "after": False}
        for c in changes:
            if c["path"][:1] != ["scenes"] or c["path"][2:4] != ["jobs", job]:
                continue
            for side in held:
                refs = c.get(side)
                if len(c["path"]) == 4:
                    refs = refs.get("refs") if isinstance(refs, dict) else None
                elif c["path"][4:] != ["refs"]:
                    continue
                held[side] |= any(isinstance(r, dict) and r.get("ref") == ref for r in (refs if isinstance(refs, list) else []))
        if held["after"] and not held["before"]:
            return _directors(e)
    return n0 is not None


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
        return any(x["id"] == ident and x.get("path") == a["path"] for x in data.get("library") or []) and not reported(data, a)
    entry = None
    if kind == "take":
        entry = cut.take_ref(data, ident)
        entry = entry if entry and entry.get("path") == a["path"] else None
    for sc in data["scenes"] if kind != "take" else []:
        holders = [(sc, (ident.partition("/")[2],))] if kind == "rung" and sc["id"] == ident.partition("/")[0] else \
            [(sh, BOARDS) for sh in sc["shots"] if sh["id"] == ident] if kind == "shot" else []
        for holder, kinds in holders:
            for k in kinds:
                sl = (holder.get("artifacts") or {}).get(k) or {}
                entry = entry or next((v for v in sl.get("versions") or [] if v.get("path") == a["path"]
                                       and v.get("v") == sl.get("current")), None)
    return entry is not None and entry.get("verdict") == "pending" and not reported(data, a)
