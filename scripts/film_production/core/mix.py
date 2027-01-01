"""How a sound of the cut is heard, whichever it is: one laid on a scene, the film's song, or a shot's own. What the director set of it is
kept beside it and only where it differs from the file as it is: `gain_db`, `mute`, `trim_end_s` (seconds left out at its end), `fade_in_s` and
`fade_out_s`. A fade runs over the start, or the end, of what is heard: of a sound that its scene cuts off, up to there. Pure functions."""
from __future__ import annotations

import math

FADES = ("fade_in_s", "fade_out_s")
OWN = ("gain_db", "mute", *FADES)  # of a shot's own sound: where it starts and ends is its trim's
KEYS = ("gain_db", "mute", "trim_end_s", *FADES)


def _num(x, least: float) -> float:
    """A number of the ledger; 0 for a hand edit that is none."""
    return max(least, x) if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else 0


def of(x: dict | None) -> dict:
    """Every one of KEYS, as the file is where nothing was set."""
    x = x or {}
    return {"gain_db": _num(x.get("gain_db"), -math.inf), "mute": x.get("mute") is True, **{k: _num(x.get(k), 0) for k in KEYS[2:]}}


def differs(x: dict | None, keys=KEYS) -> dict:
    """What of it is not as the file is."""
    return {k: v for k, v in of(x).items() if k in keys and v}


def put(x: dict, **values) -> None:
    """Set some of KEYS on a sound; None leaves one as it is, and one that is as the file is goes."""
    for k, v in values.items():
        if v:
            x[k] = v
        elif v is not None:
            x.pop(k, None)


def num_db(x: dict | None) -> float:
    return of(x)["gain_db"]


def fades(x: dict, start: float, end: float) -> list[float] | None:
    """[start, seconds it comes in over, end, seconds it goes out over] of what is heard from start to end; None: it does neither."""
    m, long = of(x), max(0.0, end - start)
    return [start, min(m["fade_in_s"], long), end, min(m["fade_out_s"], long)] if long and (m["fade_in_s"] or m["fade_out_s"]) else None


def said(x: dict) -> str:
    """The same in words, each with a comma before it."""
    m = of(x)
    return "".join(f", {word.format(m[k])}" for k, word in (
        ("trim_end_s", "{:g} s off its end"), ("fade_in_s", "fades in over {:g} s"), ("fade_out_s", "fades out over {:g} s"), ("mute", "muted")) if m[k])
