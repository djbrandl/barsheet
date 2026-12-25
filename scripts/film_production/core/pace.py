"""How long things take on the scene's clock: the length a text gives, how long a line takes to say, and how long a shot is meant to
hold still. Read by the prompt check, the briefs and the rehearsal, so that a pause is one length everywhere."""
from __future__ import annotations

import re

WORDS_A_S = 2.0  # about two words a second (performance-direction.md, Timing)
PAUSE_S = 1.0  # a pause that says no length
REACTION_S = 1.0  # about how long a face takes to read
SLACK_S = 0.25  # what a prompt may round a pause up by
_WORDS = {"a": 1.0, "an": 1.0, "one": 1.0, "two": 2.0, "three": 3.0, "four": 4.0, "five": 5.0, "six": 6.0}
_N = r"\d+(?:[.,]\d+)?|\.\d+"
_LENGTH = re.compile(rf"\b(?:(?P<half>half(?: of)?(?: an?)?|(?:a|one) half(?: of)?(?: an?)?)|(?P<w>{'|'.join(_WORDS)})(?P<and> and a half)?(?: (?:full|whole|long))?"
                     rf")(?:-| )seconds?\b|(?<![\w.:])(?P<n>{_N})(?:\s*-\s*|\s*)(?:s|secs?|seconds?)\b", re.I)
_WHERE = re.compile(r"\b(?:at|after|before|from|until|by)(?: the| about| around| roughly)?\s*$", re.I)
_NONE = re.compile(r"\W*(?:none|no|no pause|n/a|without)\W*", re.I)
# words by which a prompt shows that nothing moves on
STILL = re.compile(r"\b(?:hold(?:s|ing)?|still(?:ness)?|paus(?:e|es|ing)|beats?|silen(?:t|ce)|quiet|waits?|waiting|breaths?|breathes?|motionless|fr(?:eezes?|ozen)|"
                   r"stops?|(?:nothing|no one|nobody|neither) moves|lingers?|unmoving|for (?:about |almost )?[\w.,-]+(?: (?:and a|a) half| of an?)? ?s(?:ec(?:ond)?s?)?)\b", re.I)


def seconds(text: str | None) -> float | None:
    """The first length a text gives, in seconds: "1.5 s", "two seconds", "half a second", "one and a half seconds"."""
    return _value(m) if (m := _LENGTH.search(text or "")) else None


def _value(m: re.Match) -> float:
    if m["n"]:
        return float(m["n"].replace(",", "."))
    return 0.5 if m["half"] else _WORDS[m["w"].lower()] + (0.5 if m["and"] else 0)


def pause_s(text: str | None) -> float:
    """How long a shot holds still by its pause; 0 for none. "At 3 s" and "after 2 seconds" say where it falls, not how long it is."""
    text = (text or "").strip()
    if not text or _NONE.fullmatch(text):
        return 0.0
    return next((_value(m) for m in _LENGTH.finditer(text) if not _WHERE.search(text[:m.start()])), PAUSE_S)


def line_s(text: str | None) -> float:
    """About how long a line takes to say."""
    return round(len(re.findall(r"[\w’'-]+", text or "")) / WORDS_A_S, 2)


def reading(shots: list[dict], lines: list[dict], length: float) -> list[dict]:
    """What the clock says of a scene's timing: [{shot, line, at_s, words}], facts and no verdict. shots: [{id, start_s, end_s, action,
    reaction, pause, ...}] in order; lines: [{id, at_s, len_s, text}], len_s about how long it takes to say."""
    out = []
    say = lambda x: f"{round(x, 1):g} s"  # noqa: E731
    short = lambda t: t if len(t) <= 40 else t[:38].rstrip() + "..."  # noqa: E731
    end = lambda x: x["at_s"] + x["len_s"]  # noqa: E731
    lines = sorted(lines, key=lambda x: x["at_s"])
    in_ = lambda s: [x for x in lines if s["start_s"] - 1e-6 <= x["at_s"] < s["end_s"] - 1e-6]  # noqa: E731
    for i, x in enumerate(lines):
        note = lambda words, x=x: out.append({"shot": None, "line": x["id"], "at_s": x["at_s"], "words": words})  # noqa: E731
        if end(x) > length + 0.1:
            note(f"\u201c{short(x['text'])}\u201d needs about {say(x['len_s'])}, and {say(max(0, length - x['at_s']))} of the scene are left.")
        if i + 1 < len(lines) and end(x) > lines[i + 1]["at_s"] + 0.2:
            note(f"\u201c{short(x['text'])}\u201d is still being said when the next line starts, by about {say(end(x) - lines[i + 1]['at_s'])}.")
    for s in shots:
        has, mine = s["end_s"] - s["start_s"], in_(s)
        note = lambda words, s=s: out.append({"shot": s["id"], "line": None, "at_s": s["start_s"], "words": words})  # noqa: E731
        still, says = pause_s(s.get("pause")), sum(x["len_s"] for x in mine)
        if still and still + says > has + 0.05:
            note(f"It lasts {say(has)}. Its pause{' and its words need' if says else ' needs'} about {say(still + says)}.")
        elif says and says > has + 0.1 and end(mine[-1]) <= length + 0.1:
            note(f"It lasts {say(has)}. Its words need about {say(says)}, so they go on over the next shot.")
        if (s.get("reaction") or "").strip() and has < REACTION_S - 1e-6:
            note(f"Its reaction has {say(has)} on the screen; a face takes about {say(REACTION_S)} to read.")
    if lines and shots and 0 <= length - end(lines[-1]) < REACTION_S - 0.05:
        out.append({"shot": shots[-1]["id"], "line": lines[-1]["id"], "at_s": lines[-1]["at_s"],
                    "words": f"The scene ends {say(length - end(lines[-1]))} after its last word: there is no time for how it lands."})
    spans = [s["end_s"] - s["start_s"] for s in shots]
    if len(spans) >= 4 and max(spans) - min(spans) < 0.15 * max(spans):
        out.append({"shot": None, "line": None, "at_s": 0, "words": f"All {len(spans)} shots last about as long, {say(sum(spans) / len(spans))} each: nothing speeds up or slows down."})
    return sorted(out, key=lambda x: x["at_s"])
