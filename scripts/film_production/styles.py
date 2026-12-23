"""Styles: what the world's pictures and films look like as art (medium, line, shading, palette), in words, with example
pictures. Pure functions over the ledger's data; fp.py holds the commands and the refusals.

A style is {id: ST001, title, note (where it comes from), words, refs: [rNNN], by, date}. The world has one in use, a film or
a wanted picture may have its own, or "none". A picture's prompt never holds the style: it is added when the prompt is sent or
copied (applied), so another style, or none, takes one choice and no rewriting. Not to be confused with a look (looks.py): the
settings of a render on this PC. Stdlib only."""
from __future__ import annotations

import re

STYLE_ID = "ST"
OFF = "none"  # a film's or a picture's own choice to have no style
WORDS_MAX = 900  # characters: it stands in every prompt
LEAD = "Art style of the whole picture, figures and background alike:"
SHOWN = ("The last attached picture{s} show{v} this art style and nothing else: take the medium, the linework, the brushwork, the "
         "shading and the palette from {it}; take none of the people, clothes, objects, place, pose or framing.")
# what a prompt says of a photograph's surface (craft/reference-set.md, the order of a prompt, 6): a style stands in its place
_SURFACE = re.compile(r"(?:(?<=[.!?] )|^)(?:(?:Skin with visible pores|Real hair with|Real skin|Real cloth)[^.\n]*\.|"
                      r"(?:It is |This is )?(?:An? )?(?:real )?photograph, not [^.\n]*\.)[ \t]*", re.I | re.M)
_WORDS = ((re.compile(r"\bA real photograph\b"), "A picture"), (re.compile(r"\ba real photograph\b"), "a picture"),
          (re.compile(r"\bPhoto-?realistic (\w)"), lambda m: m[1].upper()), (re.compile(r"\bphoto-?realistic ", re.I), ""),
          (re.compile(r"\bphotograph\b"), "picture"), (re.compile(r"\bPhotograph\b"), "Picture"))


def as_dict(x) -> dict:
    return x if isinstance(x, dict) else {}


def refs(style) -> list[str]:
    ids = as_dict(style).get("refs")
    return [x for x in ids if isinstance(x, str)] if isinstance(ids, list) else []


def held(data: dict) -> dict:
    return {k["id"]: k for k in data.get("styles") or []}


def chosen(data: dict, film: dict | None, entry: dict | None = None) -> tuple[dict | None, str, str | None]:
    """(the style, where it was chosen: picture | film | world, `of` the film's id): the first of the picture's own, its
    film's and the world's. "none" chosen on the way means no style; an id that is gone is passed over."""
    have = held(data)
    for source, holder in (("picture", entry), ("film", film), ("world", data)):
        sid = as_dict(holder).get("style")
        if source != "world" and sid == OFF:
            return None, source, film["id"] if source == "film" else None
        if isinstance(sid, str) and sid in have:
            return have[sid], source, film["id"] if source == "film" else None
    return None, "world", None


def without_photograph(prompt: str) -> str:
    """A prompt without the words that ask for a photograph."""
    out = _SURFACE.sub("", prompt)
    for find, put in _WORDS:
        out = find.sub(put, out)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def applied(prompt: str, style: dict | None, attached: int = 0) -> str:
    """The prompt as it goes out with a style: what asks for a photograph is taken out, the style's words come last, and the
    example pictures that go along (attached, last of all) are named as such."""
    words = str(as_dict(style).get("words") or "").strip()
    if not prompt.strip() or not (words or attached):
        return prompt
    many = attached > 1
    said = [f"{LEAD} {words}"] if words else []
    if attached:
        shown = SHOWN.format(s="s" if many else "", v="" if many else "s", it="them" if many else "it")
        said.append(shown.replace("The last attached pictures", f"The last {attached} attached pictures"))
    base = without_photograph(prompt)
    return ("\n\n" if "\n\n" in base else " " if base[-1:] in ".!?" else ". ").join([base, *said])
