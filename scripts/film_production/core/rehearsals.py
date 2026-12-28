"""A run rehearsed on this PC before it is paid for: H3 runs beside it (`rehearses`: its id) that film the same shots with the
same pictures, small and quick. A rehearsal never carries a shot, waits for no pick and is on no cut; the take of one that is
used in the film after all makes it a run like any other."""
from __future__ import annotations

SIZE = (832, 480)  # about a third of the pixels of H3's usual size, so a take is quick
SNAP = 32
PICTURES = ("character", "location", "look", "prop")  # sent as references
ENDS = ("first", "last")  # H3 takes these or references, never both


def of(sc: dict, jid: str) -> list[dict]:
    """The rehearsals of a run, in the order of the parts they film."""
    return [jb for jb in sc["jobs"] if jb.get("rehearses") == jid]


def runs(sc: dict) -> list[dict]:
    """The scene's runs without its rehearsals and those that are archived: what the film can be made of."""
    return [jb for jb in sc["jobs"] if not jb.get("rehearses") and not jb.get("archived")]


def size(aspect: str | None) -> tuple[int, int]:
    """The film's shape at about SIZE's pixels, in H3's steps."""
    try:
        w, h = (float(x) for x in str(aspect or "16:9").replace("/", ":").split(":"))
        ratio = w / h
    except (ValueError, ZeroDivisionError):
        return SIZE
    if abs(ratio - 16 / 9) < 0.01:
        return SIZE
    high = (SIZE[0] * SIZE[1] / ratio) ** 0.5
    return tuple(max(256, round(x / SNAP) * SNAP) for x in (high * ratio, high))


def parts(lengths: list[tuple[str, float]], whole_s: float, most: float) -> list[tuple[list[str], float]]:
    """[(shot ids, seconds)]: the run in as few pieces of at most `most` seconds as whole shots allow. lengths: [(shot id, seconds)], in
    order; a run whose shots have no times is one piece of its own length, or the longest there is."""
    if not lengths or whole_s <= most:
        return [([i for i, _ in lengths], min(whole_s, most))]
    out: list[tuple[list[str], float]] = []
    for i, s in lengths:
        if out and out[-1][1] + s <= most + 1e-6:
            out[-1] = ([*out[-1][0], i], out[-1][1] + s)
        else:
            out.append(([i], min(s, most)))
    return out


def sent(refs: list[dict]) -> list[dict]:
    """What a rehearsal sends of the run's pictures: its reference pictures, or its first and last when it has only those. The
    recordings of its own lines are put beside them after (casting.hear)."""
    of_role = lambda roles: [dict(r) for r in refs if r.get("role") in roles]  # noqa: E731
    return of_role(PICTURES) or of_role(ENDS)
