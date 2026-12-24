"""What a script has its people say: the lines under `Dialogue:` in each scene's part, as they are written there."""
from __future__ import annotations

import re

HEAD = re.compile(r"#{1,4}\s+(s\d+[A-Za-z]?)\b", re.I)
FIELD = re.compile(r"\**[A-Z][A-Za-z ]{2,30}:\**.*")  # Purpose:, Action:, Dialogue: ... each opens its own list
CAST = re.compile(r"\**Cast:\**\s*(.+)", re.I)
SAYS = re.compile(r"\**([^:*]{1,60}?)\**\s*(?:\(([^)]*)\))?\s*:\**\s*(.+)")  # NAME: words, on a line of its own
LINE = re.compile(r"[-*]\s+\**([^:*]{1,60}?)\**\s*(?:\(([^)]*)\))?\s*:\**\s*(.+)")
MARK = re.compile(r"\s*`?\[(?:added|assumed)[^\]]*\]`?", re.I)  # what a draft says it made up


def lines_of(text: str, cast=(), narrator: str = "narrator") -> dict[str, list[dict]]:
    """{scene id: [{"who", "text"}]} of a script: what its Dialogue lists hold, and each line of its own that begins with the
    name of someone in the world's cast or in the scene's (Cast:), or a narrator. who: the cast member of that name, in whatever case the script writes it; a
    narrator; else the name as it stands there."""
    names, out, sid, on, here = {str(n).casefold(): n for n in cast}, {}, None, False, set()
    told = ("narrator", "voice-over", "voiceover", "vo", "v.o.")
    for raw in text.splitlines():
        row = raw.strip()
        if raw.startswith("#"):
            m = HEAD.match(raw)
            sid, on, here = (m[1].lower() if m else None), False, set()
            continue
        if m := CAST.fullmatch(row):
            here = {" ".join(x.split()).casefold() for x in re.split(r"[,;]", MARK.sub("", m[1])) if x.strip(" .")}
        by = SAYS.fullmatch(row)
        if by and " ".join(by[1].split()).casefold() not in {*names, *here, *told}:
            by = None
        if by is None and FIELD.fullmatch(row):
            on = row.strip("*").lower().startswith("dialogue")
        elif sid and (m := by or (LINE.fullmatch(row) if on else None)):
            said = " ".join(MARK.sub("", m[3]).split())
            if len(said) > 1 and said[0] in "\"\u201c" and said[-1] in "\"\u201d":
                said = said[1:-1]
            who = " ".join(m[1].split())
            who = narrator if who.casefold() in told else names.get(who.casefold(), who)
            if said:
                out.setdefault(sid, []).append({"who": who, "text": said})
    return out


def waiting(said: list[dict], lines: list[dict]) -> list[dict]:
    """The script's lines of a scene that are not among its spoken lines yet."""
    had = {(str(x.get("who")).casefold(), " ".join(str(x.get("text")).split())) for x in lines}
    return [x for x in said if (x["who"].casefold(), x["text"]) not in had]
