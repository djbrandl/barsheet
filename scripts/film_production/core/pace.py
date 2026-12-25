"""How long things take on the scene's clock: the length a text gives, how long a line takes to say, and how long a shot is meant to
hold still. Read by the prompt check, the briefs and the rehearsal, so that a pause is one length everywhere."""
from __future__ import annotations

import re

WORDS_A_S = 2.0  # about two words a second (performance-direction.md, Timing)
PAUSE_S = 1.0  # a pause that says no length
SLACK_S = 0.25  # what a prompt may round a pause up by
_WORDS = {"a": 1.0, "an": 1.0, "one": 1.0, "two": 2.0, "three": 3.0, "four": 4.0, "five": 5.0, "six": 6.0}
_N = r"\d+(?:[.,]\d+)?|\.\d+"
_LENGTH = re.compile(rf"\b(?:(?P<half>half(?: of)?(?: an?)?|(?:a|one) half(?: of)?(?: an?)?)|(?P<w>{'|'.join(_WORDS)})(?P<and> and a half)?(?: (?:full|whole|long))?"
                     rf")(?:-| )seconds?\b|(?<![\w.:])(?P<n>{_N})(?:\s*-\s*|\s*)(?:s|secs?|seconds?)\b", re.I)
# words by which a prompt shows that nothing moves on
STILL = re.compile(r"\b(?:hold(?:s|ing)?|still(?:ness)?|paus(?:e|es|ing)|beats?|silen(?:t|ce)|quiet|waits?|waiting|breaths?|breathes?|motionless|fr(?:eezes?|ozen)|"
                   r"stops?|(?:nothing|no one|nobody|neither) moves|lingers?|unmoving|for (?:about |almost )?[\w.,-]+(?: (?:and a|a) half| of an?)? ?s(?:ec(?:ond)?s?)?)\b", re.I)


def seconds(text: str | None) -> float | None:
    """The first length a text gives, in seconds: "1.5 s", "two seconds", "half a second", "one and a half seconds"."""
    if not (m := _LENGTH.search(text or "")):
        return None
    if m["n"]:
        return float(m["n"].replace(",", "."))
    return 0.5 if m["half"] else _WORDS[m["w"].lower()] + (0.5 if m["and"] else 0)


def pause_s(text: str | None) -> float:
    """How long a shot holds still by its pause; 0 for none."""
    if not (text or "").strip():
        return 0.0
    n = seconds(text)
    return PAUSE_S if n is None else n


def line_s(text: str | None) -> float:
    """About how long a line takes to say."""
    return round(len(re.findall(r"[\w’'-]+", text or "")) / WORDS_A_S, 2)
