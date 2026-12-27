"""A scene's shots on its clock when one of them comes, goes, grows or changes places: the ones after it move along, and what
is said during a shot moves with it."""
from __future__ import annotations

NEW_S = 2.0  # how long a shot is that is added without a length


def num(x: float):
    x = round(float(x), 3)
    return int(x) if x == int(x) else x


def timed(sc: dict) -> list[dict]:
    """The scene's shots that have their times, as they come."""
    return sorted((x for x in sc.get("shots") or [] if isinstance(x.get("range_s"), list) and len(x["range_s"]) == 2), key=lambda x: x["range_s"][0])


def place(sc: dict, new: dict, sounds: list[dict] = ()) -> list[str]:
    """Give shots their new times ({shot id: [start, end]}); the spoken lines in a shot, and the voices made from them, keep
    their place in it; sounds: those laid on the scene (cuts.sounds). Returns the ids of the shots that moved."""
    old = {x["id"]: list(x["range_s"]) for x in timed(sc)}

    def moved(t):
        at = next((i for i, (a, b) in old.items() if a <= t < b), None)
        return t if at is None or at not in new else num(new[at][0] + min(t - old[at][0], max(0.0, new[at][1] - new[at][0])))

    said = set()
    for ln in sc.get("lines") or []:
        if isinstance(ln.get("at_s"), (int, float)):
            ln["at_s"] = moved(ln["at_s"])
            said.add(ln["id"])
    for x in sounds:
        if not x.get("piece") and (x.get("made_from") or {}).get("line") in said and isinstance(x.get("at_s"), (int, float)):
            x["at_s"] = moved(x["at_s"])
    out = []
    for sh in sc.get("shots") or []:
        want = new.get(sh["id"])
        if want is not None and [num(v) for v in want] != sh.get("range_s"):
            sh["range_s"] = [num(v) for v in want]
            out.append(sh["id"])
    return out


def later(sc: dict, from_s: float, by: float, but: str = "") -> dict:
    """The new times of every shot that starts at `from_s` or later, moved by `by` seconds."""
    return {x["id"]: [x["range_s"][0] + by, x["range_s"][1] + by] for x in timed(sc) if x["id"] != but and x["range_s"][0] >= from_s - 1e-6}


def grow(sc: dict, shot_id: str, length: float) -> dict:
    a, b = next(x["range_s"] for x in timed(sc) if x["id"] == shot_id)
    return {**later(sc, b, a + length - b, shot_id), shot_id: [a, a + length]}


def swap(sc: dict, shot_id: str, step: int) -> dict | None:
    """The shot and its neighbour (step -1: the one before it) in each other's place; None at the scene's edge."""
    row = timed(sc)
    i = next(i for i, x in enumerate(row) if x["id"] == shot_id)
    j = i + step
    if not 0 <= j < len(row):
        return None
    first, second = sorted((row[i], row[j]), key=lambda x: x["range_s"][0])
    (a, b), (c, d) = first["range_s"], second["range_s"]
    return {second["id"]: [a, a + d - c], first["id"]: [a + d - c + max(0, c - b), a + d - c + max(0, c - b) + b - a]}
