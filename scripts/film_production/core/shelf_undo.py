"""Undo of a change of the library's pictures (core/shelf.py): the later change that stands on what it did, so that an undo puts back exactly
what was there, or names the change that goes first. Pure functions over a ledger's data."""
from __future__ import annotations

import json
import re

from . import guises, shelf

LINKS = ("cast", "locations", "props", "scenes")  # an undo takes back its own names alone (changes.LINKS)
NAME_IT = ("library", "bible", "scenes", "styles")  # what cannot do without an entry that it names


def in_the_way(data: dict, save: list[dict], later: list[tuple]) -> dict | None:
    """The newest later change that stands on what this save did to a picture: it wrote the same, or it went by what this wrote. later: (its
    changes, whether they still stand, whether it was an Undo) of every save after it, newest first. An Undo counts only where it wrote the same."""
    mine = set().union(*(_wrote(data, c) for c in save))
    if not mine:
        return None
    for changes, stands, undo in later:
        if not stands:
            continue
        for c in changes:
            its = _wrote(data, c) | (set() if undo else _went_by(data, c))
            if any(_same(a, b) for a in mine for b in its):
                return c
    back = json.dumps([c["before"] for c in save if "before" in c and c["path"][0] == "bible"], ensure_ascii=False)
    here = {x.get("id") for x in shelf.rows(data)}
    for changes, stands, _ in later:  # somebody would have a picture again that was removed since
        gone = next((c for c in changes if c["path"][0] == "library" and len(c["path"]) == 2 and "after" not in c and f'"{c["path"][1]}"' in back), None) if stands else None
        if gone and gone["path"][1] not in here:
            return gone
    came = {a[1] for a in mine if a[0] == "entry"} & {c["path"][1] for c in save if "before" not in c and len(c["path"]) == 2}
    held = json.dumps({k: v for k, v in data.items() if k in NAME_IT}, ensure_ascii=False) if came else ""
    for rid in came:  # a run, a line or another picture names it now
        if re.search(rf'(?<!"id": )"(?:library:)?{re.escape(rid)}"', held):
            for changes, stands, undo in later:
                hit = next((c for c in changes if c["path"][0] in NAME_IT and re.search(rf'"(?:library:)?{re.escape(rid)}"', json.dumps(c.get("after"), ensure_ascii=False))), None) if stands else None
                if hit:
                    return hit
    return None


def _same(a: tuple, b: tuple) -> bool:
    return a == b or "entry" in (a[0], b[0]) and a[0] in OF_ENTRY and b[0] in OF_ENTRY and a[1] == b[1]


OF_ENTRY = ("entry", "use", "take", "field")  # facts of one library entry: (which, its id, ...)
ONE = {"prompt_fields": "prompt", "state_log": "state", "state_note": "state"}  # written together


def _entries(c: dict) -> list[dict]:
    return [c[k] for k in ("before", "after") if isinstance(c.get(k), dict)]


def _slots(data: dict, x: dict) -> set[tuple]:
    """Whose picture an entry is to become: (slot, kind, name, look)."""
    kind, _, name = str(x.get("fills") or "").partition(":")
    return {("slot", kind, name, guises.worn(data, x, kind, name))} if kind in guises.KINDS and name else set()


def _wrote(data: dict, c: dict) -> set[tuple]:
    """The facts a change wrote, in either shape."""
    p = c["path"]
    if p[0] == "bible" and len(p) > 2 and p[1] in guises.WORD:
        return _pictures(p, c)
    if p[0] != "library" or len(p) < 2 or p[1] == "(order)":
        return set()
    rid = p[1]
    if len(p) == 2:
        its = _entries(c)
        return {("entry", rid), *(("file", f) for x in its if (f := shelf.path(x))), *(s for x in its for s in _slots(data, x))}
    if p[2] in LINKS:
        return set()
    if p[2] in ("takes", "candidates") and len(p) > 3:
        n = shelf.number(p[3]) if p[2] == "candidates" else p[3]
        files = {("file", x["path"]) for x in _entries(c) if x.get("path")} if p[2] == "candidates" and len(p) == 4 else set()  # it was chosen by its file then
        return {("take", rid, str(n)), *files}
    if p[2] == "take":
        entry = next((x for x in shelf.rows(data) if x.get("id") == rid), {})
        held = [c[k] for k in ("before", "after") if c.get(k) is not None]
        return {("use", rid), *(("take", rid, str(n)) for n in held), *(("file", t["path"]) for n in held if (t := shelf.take(entry, n)))}
    if p[2] in shelf.WAS:
        return {("use", rid), *(("file", c[k]) for k in ("before", "after") if p[2] == "path" and c.get(k))}
    return {("field", rid, ONE.get(k := p[3] if p[2] == "made_by" and len(p) > 3 else p[2], k))}


def _pictures(p: list, c: dict) -> set[tuple]:
    """The looks whose picture in use a change of a character, a place or a prop wrote."""
    kind = next(k for k, (book, *_) in guises.KINDS.items() if book == p[1])
    word, slot = guises.KINDS[kind][1], lambda g: ("slot", kind, p[2], g)
    if len(p) > 3 and p[3] == word:
        return {slot(guises.FIRST)}
    if len(p) > 5 and p[3] == "guises":
        return {slot(p[4])} if p[5] == "picture" else set()
    if len(p) == 5 and p[3] == "guises":
        return {slot(p[4])} if any(x.get("picture") for x in _entries(c)) else set()
    if len(p) == 3:
        return {slot(g["id"]) for x in _entries(c) for g in guises.rows(x) if g.get("picture") or g["id"] == guises.FIRST and x.get(word)}
    return set()


def _went_by(data: dict, c: dict) -> set[tuple]:
    """What a change found there and went by: whether somebody had a picture as one of theirs was chosen or wanted, and that
    the entry which became a picture in use, or was tested or locked, had one, and which picture a new version was ordered from."""
    p = c["path"]
    if p[0] == "bible":
        held = json.dumps(_entries(c) if len(p) < 6 else [c.get("before"), c.get("after")], ensure_ascii=False)
        return {("use", rid) for rid in re.findall(r'"(r\d+)"', held)}
    if p[0] != "library" or len(p) < 2:
        return set()
    if len(p) == 2:
        x = c.get("after")
        of = x["parent"].get("of") if isinstance(x, dict) and isinstance(x.get("parent"), dict) else None  # a new version starts from the picture in use
        made_from = {("use", of[8:])} if str(of).startswith("library:") else set()
        return made_from | {("slot", kind, name, guises.worn(data, x, kind, name)) for kind, (book, *_) in guises.KINDS.items()
                for name in (x.get(book) if isinstance(x.get(book), list) else []) if isinstance(name, str)} if isinstance(x, dict) and shelf.to_make(x) else set()
    if p[2] == "state" and c.get("after") in ("tested", "locked"):
        return {("use", p[1])}
    if p[2] in ("take", "path", "wanted"):
        return _slots(data, next((x for x in shelf.rows(data) if x.get("id") == p[1]), {}))
    return set()
