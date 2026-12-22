"""Designs that belong to a real, named game, product or world (house rules, creative-limits.md): the mark on a cast
member, a place or a library entry, its source pictures, and what may not happen to such a design.

An entry holds `real` (the source's name, as the director says it) and `real_refs` (the library ids of its source
pictures). Every rule here answers with the sentence of its refusal, or None; fp raises it. Nothing here writes.
"""
from __future__ import annotations

import json

NAME_MAX = 120
REFS_MAX = 40
FIELDS = ("real", "real_refs")
BOOKS = (("cast", "cast"), ("location", "locations"))  # kind of entry, its book in the bible
# what a design looks like, by kind: a conversation turn changes none of it once the design is marked real
LOOKS = {"cast": ("about", "height", "sheet"), "location": ("about", "plate"), "library": ("about",)}
WORDS = {"about": "description", "height": "height", "sheet": "sheet", "plate": "plate"}


def source(entry) -> str:
    """The real source an entry is marked as from ("" when it is not)."""
    said = entry.get("real") if isinstance(entry, dict) else None
    return said.strip() if isinstance(said, str) else ""


def refs(entry) -> list[str]:
    """The library ids of its source pictures (a hand-edited value of another shape reads as none)."""
    ids = entry.get("real_refs") if isinstance(entry, dict) else None
    return [x for x in ids if isinstance(x, str)] if isinstance(ids, list) else []


def view(entry) -> dict:
    return {"real": source(entry), "real_refs": refs(entry)}


def facts(kind: str, name: str, entry, data, path_of) -> list[str]:
    """What a conversation turn is told of a real design, a line each ([] for one that is not); path_of: a picture's
    path as the caller quotes it."""
    if not source(entry):
        return []
    lib = {x.get("id"): x for x in data.get("library") or []}
    shown = [f"{rid} {path_of((lib.get(rid) or {}).get('path'))}" for rid in refs(entry)]
    kept = [WORDS[k] for k in LOOKS[kind]]
    said = f"{', '.join(kept[:-1])} and {kept[-1]}" if len(kept) > 1 else kept[0]
    return [f"a real design, from {json.dumps(source(entry), ensure_ascii=False)}: only the director changes its "
            f"{said}; never write an invented one", "its source pictures: " + (", ".join(shown) or "none yet, ask for them")]


def entries(data) -> list[tuple[str, str, dict]]:
    """Every cast member, place and library entry: (kind, its name or id, the entry)."""
    bible = data.get("bible") or {}
    return [(kind, name, e or {}) for kind, book in BOOKS for name, e in (bible.get(book) or {}).items()] + [
        ("library", x.get("id"), x) for x in data.get("library") or []]


def called(kind: str, name: str) -> str:
    return f"Library {name}" if kind == "library" else name


def unnamed_problem(kind: str, name: str, entry: dict) -> str | None:
    """Source pictures belong to a named source."""
    if refs(entry) and not source(entry):
        return f"{called(kind, name)} has source pictures and no source: name the real game or world it belongs to."
    return None


def ref_problem(data, kind: str, name: str, rid: str) -> str | None:
    """A source picture is a picture in the library, and not the design itself."""
    x = next((x for x in data.get("library") or [] if x.get("id") == rid), None)
    if x is None:
        return f"The source picture {rid} of {called(kind, name)} is not in the library."
    if x.get("wanted"):
        return f"Library {rid} has no file yet, so it cannot be a source picture of {called(kind, name)}."
    if x.get("kind") != "image":
        return f"Library {rid} is not a picture, so it cannot be a source picture of {called(kind, name)}."
    if kind == "library" and rid == name:
        return f"Library {rid} cannot be its own source picture."
    return None


def source_of(data, rid: str) -> list[str]:
    """The designs a library entry is a source picture of."""
    return [called(kind, name) for kind, name, e in entries(data) if rid in refs(e)]


def free_problem(data, rid: str) -> str | None:
    """A library entry goes only when it is no design's source picture."""
    named = source_of(data, rid)
    return f"Library {rid} is a source picture of {', '.join(named)}; take it off there first." if named else None


def turn_problem(kind: str, name: str, was: dict | None, now: dict | None) -> str | None:
    """What a conversation turn may not do to a design marked real; was, now: the entry before and after (None: gone).
    It may mark a design, add source pictures, and give a missing sheet or plate its file (fp's fill)."""
    src, who = source(was), called(kind, name)
    if not src:
        return None
    real = f"{who} is a real design, from {src}."
    if now is None:
        return f"{real} Only the director removes it."
    if source(now) != src:
        return f"{real} Only the director changes where it is from."
    gone = [x for x in refs(was) if x not in refs(now)]
    if gone:
        return f"{real} Only the director takes a source picture off it ({', '.join(gone)})."
    changed = [WORDS[k] for k in LOOKS[kind] if (was.get(k) or "") != (now.get(k) or "")]
    if changed:
        return (f"{real} Its {' and its '.join(changed)} {'is' if len(changed) == 1 else 'are'} not changed from a "
                f"conversation: an invented design would stand in for the real one.")
    return None


def touches(kind: str, entry, given) -> bool:
    """Whether an edit that gives these fields is one a turn may not make on this entry."""
    return bool(source(entry)) and bool(set(given) & {*LOOKS[kind], *FIELDS})
