"""What a script has its people say: the lines under `Dialogue:` in each scene's part, as they are written there."""
from __future__ import annotations

import re

HEAD = re.compile(r"#{1,4}\s+(s\d+[A-Za-z]?)\b", re.I)
LINE = re.compile(r"[-*]\s+\**([^:*]{1,60}?)\**\s*(?:\(([^)]*)\))?\s*:\**\s*(.+)")
MARK = re.compile(r"\s*\[(?:added|assumed)[^\]]*\]", re.I)  # what a draft says it made up


def lines_of(text: str, cast=(), narrator: str = "narrator") -> dict[str, list[dict]]:
    """{scene id: [{"who", "text"}]} of a script. who: the cast member of that name, in whatever case the script writes it; a
    narrator; else the name as it stands there."""
    names, out, sid, on = {str(n).casefold(): n for n in cast}, {}, None, False
    for raw in text.splitlines():
        row = raw.strip()
        if raw.startswith("#"):
            m = HEAD.match(raw)
            sid, on = (m[1].lower() if m else None), False
        elif re.fullmatch(r"\**[A-Z][A-Za-z ]{2,30}:\**.*", row):  # Purpose:, Action:, Dialogue: ... each opens its own list
            on = row.strip("*").lower().startswith("dialogue")
        elif on and sid and (m := LINE.fullmatch(row)):
            said = " ".join(MARK.sub("", m[3]).split())
            if len(said) > 1 and said[0] in "\"\u201c" and said[-1] in "\"\u201d":
                said = said[1:-1]
            who = " ".join(m[1].split())
            who = narrator if who.casefold() in ("narrator", "voice-over", "voiceover", "vo", "v.o.") else names.get(who.casefold(), who)
            if said:
                out.setdefault(sid, []).append({"who": who, "text": said})
    return out


def waiting(said: list[dict], lines: list[dict]) -> list[dict]:
    """The script's lines of a scene that are not among its spoken lines yet."""
    had = {(str(x.get("who")).casefold(), " ".join(str(x.get("text")).split())) for x in lines}
    return [x for x in said if (x["who"].casefold(), x["text"]) not in had]
