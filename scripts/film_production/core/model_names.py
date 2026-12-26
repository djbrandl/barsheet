"""What the name of a model says: its kind and its number ("claude-opus-5-6": claude-opus, 5.6), so that the newest of a kind can be
told from the older ones, and followed when a newer one comes out. The makers' lists say neither."""
from __future__ import annotations

import re
from dataclasses import replace

from .assistant import EFFORTS, Assistant, Model

DAY = re.compile(r"-(\d{4}-\d{2}-\d{2}|\d{6,8}|\d{4})$")  # a dated copy of a model: gpt-5-2026-01-15, claude-haiku-4-5-20251001, gpt-4-0613


def kind_of(name: str) -> tuple[str, tuple[int, ...]]:
    """(the kind, its number): the parts of the name that are numbers, and the rest. A name with no number is a kind of its own."""
    kind, number = [], []
    for part in DAY.sub("", name).split("-"):
        letter = re.fullmatch(r"(o)(\d+)", part)  # o3, o4-mini
        if re.fullmatch(r"\d+(\.\d+)*", part) and kind:
            number += map(int, part.split("."))
        elif letter and not kind:
            kind.append(letter[1])
            number.append(int(letter[2]))
        else:
            kind.append(part)
    return "-".join(kind), tuple(number)


def marked(a: Assistant, models: list[Model]) -> list[Model]:
    """The models of one assistant in the order it lists them, each told whether a newer one of its kind is there; the newest has the
    name to follow the kind by. Those of a server of one's own are what was put there: none is older."""
    if a.moves:
        return models
    newest: dict[str, tuple] = {}
    for m in models:
        kind, number = kind_of(m.id)
        rank = (number, not DAY.search(m.id))
        if kind not in newest or rank > newest[kind][0]:
            newest[kind] = (rank, m.id)
    out = []
    for m in models:
        kind, number = kind_of(m.id)
        first = newest[kind][1] == m.id
        out.append(replace(m, older=not first, newest_as=f"~{kind}" if first and number and a.kinds else ""))
    return out


def apart(name: str) -> tuple[str, str]:
    """(the model, its effort) of a name that holds both, as Google's program writes them: gemini-4-neon-high."""
    base, _, last = name.rpartition("-")
    return (base, last) if base and last in EFFORTS else (name, "")


def together(name: str, effort: str) -> str:
    return f"{name}-{effort}" if effort else name


def nearest(effort: str, takes) -> str:
    """The effort of `takes` that is closest to the one asked for, the lesser of two; "" when it takes none."""
    at = EFFORTS.index(effort) if effort in EFFORTS else None
    return "" if at is None or not takes else min(takes, key=lambda e: (abs(EFFORTS.index(e) - at), EFFORTS.index(e)))
