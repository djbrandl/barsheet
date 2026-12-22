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
# what a design looks like, by kind: a conversation turn replaces none of it once the design is marked real
LOOKS = {"cast": ("about", "height", "sheet", "lora"), "location": ("about", "plate"), "library": ("about", "prompt")}
WORDS = {"about": "description", "height": "height", "sheet": "sheet", "plate": "plate", "lora": "LoRA",
         "prompt": "prompt"}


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
    listed = lambda keys: " and ".join(x for x in (", ".join(WORDS[k] for k in keys[:-1]), WORDS[keys[-1]]) if x)
    empty = [k for k in LOOKS[kind] if not entry.get(k)]
    return [f"a real design, from {json.dumps(source(entry), ensure_ascii=False)}: only the director changes its "
            f"{listed(LOOKS[kind])}; never write an invented one"
            + (f"; it has no {listed(empty)} yet: write what its source pictures show, nothing else"
               if empty and pictured(data, entry) else ""),
            "its source pictures: " + (", ".join(shown) or "none yet, ask for them")]


def pictured(data, entry) -> bool:
    """Whether at least one of its source pictures is in the library with its file named."""
    ids = refs(entry)
    return any(x.get("id") in ids and x.get("path") for x in data.get("library") or [])


def missing(data, cast=(), places=(), library=()) -> list[str]:
    """A notice for each design of these names and library ids that is from a real source and has no source picture."""
    named = {"cast": cast, "location": places, "library": library}
    return [f"{called(kind, name)} is from {source(e)} and has no source picture yet: nothing here shows the real design."
            for kind, name, e in entries(data) if name in named[kind] and source(e) and not pictured(data, e)]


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


def turn_problem(data, kind: str, name: str, was: dict | None, now: dict | None) -> str | None:
    """What a conversation turn may not do to a design that is marked real, or to a source picture's own words; was,
    now: the entry before and after (None: gone). It may add source pictures, fill what is empty and mark a design once
    a source picture is there, and mark one that holds no look of its own without."""
    src, who, was = source(was), called(kind, name), was or {}
    real = f"{who} is a real design, from {src}."
    if src:
        if now is None:
            return f"{real} Only the director removes it."
        if source(now) != src:
            return f"{real} Only the director changes where it is from."
        gone = [x for x in refs(was) if x not in refs(now)]
        if gone:
            return f"{real} Only the director takes a source picture off it ({', '.join(gone)})."
    if now is None:
        return None
    shows = source_of(data, name) if kind == "library" else []
    shown = f"{who} is a source picture of {', '.join(shows)}."
    if src or shows:
        said = _its([k for k in LOOKS[kind] if was.get(k) and was.get(k) != now.get(k)])
        if said:
            return (f"{real if src else shown} {said} not changed from a "
                    f"conversation: an invented design would stand in for the real one.")
    if source(now) and not pictured(data, now):
        # a wanted picture's description says what to look for, not what the design is
        said = _its([k for k in LOOKS[kind] if now.get(k) and not (src and was.get(k)) and not (
            k == "about" and now.get("wanted"))])
        if said:
            return (f"{who} is from {source(now)} and has no source picture yet. {said} not taken from a conversation "
                    f"without one: name a source picture from the library, or leave it to the director.")
    return None


def _its(keys) -> str:
    said = [WORDS[k] for k in keys]
    return f"Its {' and its '.join(said)} {'is' if len(said) == 1 else 'are'}" if said else ""


def lock_problem(data, *owners) -> str | None:
    """A lock's words go into every prompt with its owner: a conversation turn writes none for a real design."""
    for kind, name, e in entries(data):
        if kind != "library" and name in owners and source(e):
            return (f"{name} is a real design, from {source(e)}. A conversation writes and changes no lock of it, and "
                    f"removes none: its words stand beside the real design in every prompt.")
    return None


def wardrobe_problem(data, name: str, was: str) -> str | None:
    """What a scene says a real design wears goes into the prompt as its description does, so a conversation turn is held
    to the same: it fills what is empty once a source picture is there, and replaces nothing. was: the scene's words."""
    e = next((e for kind, who, e in entries(data) if (kind, who) == ("cast", name)), {})
    if source(e) and was:
        return (f"{name} is a real design, from {source(e)}. Its wardrobe in a scene is not changed from a conversation: an "
                f"invented one would stand in for the real one.")
    if source(e) and not pictured(data, e):
        return (f"{name} is from {source(e)} and has no source picture yet. Its wardrobe is not taken from a conversation "
                f"without one: name a source picture from the library, or leave it to the director.")
    return None


def held(data, kind: str, name, given: dict) -> bool:
    """Whether an edit that gives these fields may be one a turn may not make (the page asks while a turn runs)."""
    entry = next((e for k, n, e in entries(data) if (k, n) == (kind, name)), {})
    looks = set(given) & set(LOOKS[kind])
    if source(entry):
        return bool(looks or set(given) & set(FIELDS))
    if kind == "library" and looks and source_of(data, name):
        return True
    return bool(given.get("real")) and not given.get("real_refs") and bool(looks or any(entry.get(k) for k in LOOKS[kind]))
