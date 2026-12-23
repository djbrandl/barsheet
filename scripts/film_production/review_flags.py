#!/usr/bin/env python3
"""Gemini's answer as fields: the one-line facts of a review, and the flags they become on the shots.

review_run.py asks for them (`request`) and reads them (`read`); fp report add --flags files them (`check`, `close`).
A line is `FLAG | <shot id or whole> | <mm:ss.s or mm:ss.s-mm:ss.s> | <kind> | <what is seen or heard>`, or `FLAG | none`.
Facts, never quality words: a line that does not fit (an unknown shot, no time or one past the end, a kind not in KINDS,
no words or too many, a judgement) is not filed and is counted; it stays in the report's text. An answer with no line that
fits is kept as text and says so. Pure: no ledger, no files.
"""
from __future__ import annotations

import re
import unicodedata

KINDS = ("departure", "cast", "place", "sound", "defect")
WHOLE = "whole"  # in place of a shot id: what is of the whole file, filed on the reviewed item itself
ANSWERS = ("flags", "none", "text")  # facts filed; it said there were none; kept as text
MAX_FLAGS, TEXT_MAX = 60, 600
END_TOL_S = 0.5
LINE = re.compile(r"^[\s>*•`|-]*(?:\d+[.)]\s*)?[*`]*FLAG[*`]*\s*[|:]\s*(.*)$", re.I)
SHOT = re.compile(r"^[\s>*•`|-]*(?:\d+[.)]\s*)?[*`]*SHOT[*`]*\s*\|([^|]+)\|([^|]+)\|?\s*$", re.I)  # a whole cut's: when it is seen
DESCRIBED = re.compile(r"^[\s>*•`|-]*[*`]*DESCRIPTION[*`]*\s*[|:][*`]*\s*(.*)$", re.I)
TIME = r"(?:(\d{1,3}):([0-5]?\d(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*s)"
SPAN = re.compile(TIME + r"(?:\s*(?:-|–|—|to)\s*" + TIME + ")?", re.I)
# what is quoted (a sign, a line of speech) and a name of several capitalised words ("Best Western") hold no judgement
QUOTED = re.compile(r"""\"[^\"]*\"|“[^”]*”|‘.+?’(?!\w)|(?<!\w)'.+?'(?!\w)""")
NAME = re.compile(r"\b[A-Z][\w'’-]*(?: (?:(?:of|the|and|&) )?[A-Z][\w'’-]*)+")
MARKED = re.compile(r"[-*•>#|`]|SHOT\s*\||\d+[.)]\s|FILE CHECK\b", re.I)  # a line that starts something of its own
UNFINISHED = re.compile(r"(?:[,;:–—-]|\b(?:an?|the|of|to|from|in|on|at|by|with|and|or|is|are|has|than|as|for|its|her|his))$", re.I)
LEANS_ON = {"cast": "cast", "place": "locations"}  # a fact's kind -> the references it is judged against
# praise and ranking only: a word that says what is wrong ("unnatural", "poorly formed") is a defect report and stays
JUDGED = re.compile(r"\b(good|great|excellent|beautiful(?:ly)?|perfect|flawless(?:ly)?|impressive|stunning|nice(?:ly)?|"
                    r"convincing(?:ly)?|lovely|terribl[ey]|awful(?:ly)?|awkward(?:ly)?|professional(?:ly)?|better|worse|best|worst|effective|successful(?:ly)?|"
                    r"well[- ](?:done|made|executed|lit)|high[- ]quality)\b", re.I)


def request(shots: list[str], timed: bool) -> list[str]:
    """The lines of a brief that ask for the facts as fields."""
    at = "<mm:ss.s or mm:ss.s-mm:ss.s>" if timed else "-"
    return ["Right after the FILE CHECK lines, before the sections, list what departs, differs or is defective as separate "
            "lines, one fact a line, exactly in this form:",
            f"FLAG | <shot id> | {at} | <{', '.join(KINDS[:-1])} or {KINDS[-1]}> | <what is seen or heard, and what it "
            f"departs from>",
            f"The shot ids are: {', '.join(shots) or 'none'}. Write {WHOLE} in place of the id where no one shot fits. "
            + ("The time is the file's own clock. " if timed else "")
            + "Leave out what matches. When there is nothing to list, write this one line: FLAG | none"]


def request_times(shots: list[str]) -> list[str]:
    """The lines of a whole cut's brief that ask when each shot was seen."""
    return ["Right after the FILE CHECK lines, write one line for each of these shots, in this order, with the time it is on "
            "screen from cut to cut as you see it in the file, not as the plan has it, exactly in this form:",
            "SHOT | <shot id> | <mm:ss.s-mm:ss.s>",
            f"The shots are: {', '.join(shots)}. For one you do not find, write: SHOT | <shot id> | not seen"]


def request_words(most: int = 500) -> list[str]:
    """The lines of a brief that ask for a description to put on a card, as one line."""
    return [f"Right after the FILE CHECK lines, write the description as one line of at most {most} characters, exactly in this form:",
            "DESCRIPTION | <the description>"]


def UNSEEN(c: str) -> bool:
    """A mark that shows nothing or turns the writing round: no part of a description."""
    return unicodedata.category(c) in ("Cf", "Co", "Cn", "Cs") or "\ufe00" <= c <= "\ufe0f" or "\U000e0100" <= c <= "\U000e01ef"


def words(answer: str) -> str:
    """The description an answer gives, on one line ("" when it gives none)."""
    out = None
    seen = "".join(" " if unicodedata.category(c) == "Cc" and c != "\n" else c for c in answer if not UNSEEN(c))
    for raw in seen.split("\n"):
        text = raw.strip()
        if out is None:
            m = DESCRIBED.match(text)
            out = [m.group(1)] if m and "<the description>" not in text else None
        elif not text or MARKED.match(text) or LINE.match(text):  # wrapped onto the next lines, it ends at a gap or at what comes next
            break
        else:
            out.append(text)
    return " ".join(" ".join(out or []).split()).strip("*`| ")


def times(answer: str, shots: list[str], end: float | None, verified: bool) -> dict:
    """{shot id: [start, end] or None} from a reply's SHOT lines, None for one it says it did not see. A line that does not
    fit is left out, and so is a shot's second line; a reply not verified as having read the file gives none."""
    ids, out = {s.lower(): s for s in shots}, {}
    for raw in answer.splitlines() if verified else []:
        m = SHOT.match(raw)
        sid = m and ids.get(m.group(1).strip(" *`").lower())
        if not sid or sid in out:
            continue
        said = m.group(2).strip(" *`.")
        at = span(said, end)
        if re.fullmatch(r"not seen", said, re.I):
            out[sid] = None
        elif at and at[1] is not None:
            out[sid] = [at[0], at[1]]
    return out


def seconds(m: re.Match, first: int) -> float | None:
    mins, secs, plain = m.group(first), m.group(first + 1), m.group(first + 2)
    if plain is not None:
        return float(plain)
    return None if secs is None else int(mins) * 60 + float(secs)


def span(text: str, end: float | None) -> tuple[float, float | None] | None:
    """(start, end or None) in seconds; None for what is not a time of this file."""
    m = SPAN.fullmatch(text.strip())
    if not m:
        return None
    a, b = seconds(m, 1), seconds(m, 4)
    if (b is not None and b < a) or (end is not None and max(a, b or 0) > end + END_TOL_S):
        return None
    return round(a, 2), None if b is None or b == a else round(b, 2)


def row(fields: list[str], item: str, shots: dict[str, str], timed: bool, end: float | None) -> dict | None:
    """One line's fields as a flag, or None when they do not fit."""
    if len(fields) != 4:
        return None
    where, at, kind, text = fields
    where = re.sub(r"^shot\s+", "", where, flags=re.I).lower()
    kind, text = kind.lower(), " ".join(text.split())
    times = span(at, end) if timed else (None, None)
    if (where != WHOLE and where not in shots) or times is None or kind not in KINDS or not 0 < len(text) <= TEXT_MAX \
            or JUDGED.search(NAME.sub(" ", QUOTED.sub(" ", text))):
        return None
    return {"item": item if where == WHOLE else f"shot:{shots[where]}", "t": times[0], "t_end": times[1], "kind": kind,
            "text": text}


def lines(answer: str) -> list[str]:
    """The answer's lines without control characters, a fact that was wrapped onto the next line put together again."""
    out = []
    for raw in "".join(" " if unicodedata.category(c) == "Cc" and c != "\n" else c for c in answer).split("\n"):
        text, last = raw.strip(), out[-1].rstrip() if out else ""
        m = LINE.match(last)
        if (m and text and not re.match(r"none\b", m.group(1), re.I) and last[-1] not in ".!?|`"
                and not LINE.match(raw) and not MARKED.match(text) and (not text[0].isupper() or UNFINISHED.search(last))):
            out[-1] = f"{last} {text}"
        else:
            out.append(raw)
    return out


def read(answer: str, item: str, shots: list[str], timed: bool, end: float | None, verified: bool) -> dict:
    """{answer, left, flags}: what a reply's FLAG lines hold. left: the lines that did not fit. A reply that is not
    verified as having read the file files nothing."""
    ids, flags, left, none = {s.lower(): s for s in shots}, [], 0, False
    for raw in lines(answer):
        m = LINE.match(raw)
        if not m or "<shot id>" in raw:  # the form itself, repeated
            continue
        fields = [x.strip(" *`\t") for x in m.group(1).strip().rstrip("|").split("|", 3)]
        if len(fields) == 1 and re.fullmatch(r"none\W*", fields[0], re.I):
            none = True
            continue
        flag = row(fields, item, ids, timed, end) if len(flags) < MAX_FLAGS else None
        if flag is None:
            left += 1
        elif flag not in flags:
            flags.append(flag)
    if not verified or not (flags or (none and not left)):
        return {"answer": "text", "left": left, "flags": []}
    return {"answer": "flags" if flags else "none", "left": left, "flags": flags}


def lean(facts: dict, unopened: list[tuple], shots: dict[str, dict]) -> None:
    """Say on the answer (unread) and on each fact that leans on it (without) which sheet or plate the reviewer did not
    confirm opening. unopened: [("cast" or "locations", name, words)]; shots: {id: {"cast": names, "locations": names}}.
    A fact leans on those of its shot, or only on those it names; one of the whole file on those of every shot."""
    if not unopened:
        return
    facts["unread"] = list(dict.fromkeys(words for _, _, words in unopened))
    for f in facts["flags"]:
        book = LEANS_ON.get(f["kind"])
        there = shots.get(f["item"].removeprefix("shot:"))
        who = {n for sh in ([there] if there else shots.values()) for n in sh.get(book, ())}
        who = {n for n in who if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", f["text"], re.I)} or who
        without = [words for b, n, words in unopened if b == book and n in who]
        if without:
            f["without"] = without


def without_words(names) -> str:
    """"judged without the sheet of Ana", or empty."""
    return f"judged without {', '.join(names)}" if _names(names) and names else ""


def _names(x) -> bool:
    return isinstance(x, list) and all(isinstance(n, str) and n.strip() for n in x)


def stamp(flag: dict) -> str:
    """A flag's time as it is read out: 00:02.1 or 00:02.1-00:03.0; empty for a picture's."""
    def clock(s):
        tenths = round(s * 10)
        return f"{tenths // 600:02d}:{tenths % 600 // 10:02d}.{tenths % 10}"
    at = [flag[k] for k in ("t", "t_end") if isinstance(flag.get(k), (int, float))]
    return "-".join(clock(x) for x in at)


def check(given) -> dict:
    """A flags file's content as fp files it; ValueError with one sentence for anything else."""
    def number(x):
        return isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x < 1e6

    if not isinstance(given, dict) or given.get("answer") not in ANSWERS or not isinstance(given.get("flags"), list):
        raise ValueError(f"it needs answer ({', '.join(ANSWERS)}) and flags (a list)")
    left, flags = given.get("left", 0), given["flags"]
    if not isinstance(left, int) or isinstance(left, bool) or left < 0:
        raise ValueError("left is a count")
    if not _names(given.get("unread", [])) or not all(_names(f.get("without", [])) for f in flags if isinstance(f, dict)):
        raise ValueError("unread and without are lists of names")
    if bool(flags) != (given["answer"] == "flags") or len(flags) > MAX_FLAGS:
        raise ValueError(f"flags go with the answer flags, at most {MAX_FLAGS}")
    for f in flags:
        if not isinstance(f, dict) or f.get("kind") not in KINDS or not isinstance(f.get("item"), str) \
                or not isinstance(f.get("text"), str) or not f["text"].strip():
            raise ValueError(f"each flag needs item, text and kind ({', '.join(KINDS)})")
        t, t_end = f.get("t"), f.get("t_end")
        if not (t is None or number(t)) or not (t_end is None or (number(t_end) and number(t) and t_end >= t)):
            raise ValueError("t and t_end are seconds, t_end not before t")
    return {"answer": given["answer"], "left": left, "flags": flags, "unread": given.get("unread", [])}


def close(data: dict, item: str, note: str, of: list[str]) -> list[str]:
    """Mark the open flags of the item's reviews addressed, with why they close; a flag made a task stays. of: only those of
    reviews of these files, or of a file inside one that is a folder. Returns their ids."""
    ids = [r["id"] for r in data.get("reports") or [] if r.get("item") == item
           and any(r.get("of") == x or str(r.get("of")).startswith(f"{x}/") for x in of)]
    out = []
    for f in data.get("flags") or []:
        if f.get("report") in ids and f.get("state") == "open":
            f.update(state="addressed", note=note)
            out.append(f["id"])
    return out
