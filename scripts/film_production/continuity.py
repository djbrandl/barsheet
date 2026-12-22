"""Continuity: what each scene says of its time of day and of each cast member's wardrobe, props and injuries, and where two
scenes of a film contradict each other. Pure functions over the ledger's data; fp.py checks and writes (fp continuity).

A scene's `continuity`: {"time", "time_why", "cast": {name: {"wardrobe", "wardrobe_why", "props", "props_why", "injuries",
"injuries_why"}}}, every key optional. Each value is held against the last earlier scene of the same film that says
something of the same thing. Another value is a contradiction unless the scene says why it changes there (*_why). What
a scene does not say is not held against anything."""
from __future__ import annotations

import re

FIELDS = ("wardrobe", "props", "injuries")
TIMES = ("dawn", "morning", "noon", "afternoon", "dusk", "evening", "night")  # in the order of one day
TEXT_MAX = 200


def _text(x) -> str:
    return x.strip() if isinstance(x, str) else ""


def view(sc: dict) -> dict:
    """The scene's continuity with a text for every key, whatever a hand edit left there."""
    c = sc.get("continuity")
    c = c if isinstance(c, dict) else {}
    cast = c.get("cast")
    return {"time": _text(c.get("time")), "time_why": _text(c.get("time_why")),
            "cast": {str(name): {k: _text(e.get(k)) for f in FIELDS for k in (f, f"{f}_why")}
                     for name, e in (cast if isinstance(cast, dict) else {}).items() if isinstance(e, dict)}}


def same(a: str, b: str) -> bool:
    """Whether two values say the same: their parts between commas, in any order, without case, spacing or a full stop."""
    def parts(x):
        return {y for p in re.split(r"[,;]", x) if (y := " ".join(p.casefold().split()).strip(" ."))}
    return parts(a) == parts(b)


def time_agrees(was: str, now: str) -> bool:
    """Whether now may follow was in one day: later or the same. A word that is not one of TIMES only agrees with itself."""
    if was in TIMES and now in TIMES:
        return TIMES.index(now) >= TIMES.index(was)
    return same(was, now)


def follow(scenes: list[dict]) -> dict[str, dict]:
    """A film's scenes in order -> {scene id: {"before": {key: {"scene", "name", "value"}}, "clashes": [...]}}. A key is
    "time" or "<name>/<field>"; before: the last earlier scene that says something of it; a clash: {"key", "who", "field",
    "value", "was", "scene", "name"} (scene, name: the earlier one)."""
    last: dict[str, dict] = {}
    out = {}
    for sc in scenes:
        v, before, clashes = view(sc), dict(last), []
        said = [("time", None, "time", v["time"], v["time_why"])] + [
            (f"{who}/{f}", who, f, e[f], e[f"{f}_why"]) for who, e in v["cast"].items() for f in FIELDS]
        for key, who, field, value, why in said:
            if not value:
                continue
            was = before.get(key)
            if was and not why and not (time_agrees if who is None else same)(was["value"], value):
                clashes.append({"key": key, "who": who, "field": field, "value": value, "was": was["value"],
                                "scene": was["scene"], "name": was["name"]})
            last[key] = {"scene": sc["id"], "name": str(sc.get("name") or sc["id"]), "value": value}
        out[sc["id"]] = {"before": before, "clashes": clashes}
    return out


def sentence(sc: dict, x: dict) -> str:
    """A clash in words, both scenes named."""
    here = f"{sc['id']} ({sc.get('name') or sc['id']})"
    if x["who"] is None:
        return (f"{here} is at {x['value']}, and {x['scene']} ({x['name']}) before it is at {x['was']}: the day runs back, "
                f"with no word why")
    are = "are" if x["field"] != "wardrobe" else "is"
    return (f"{x['who']}'s {x['field']} {are} \"{x['value']}\" in {here} and \"{x['was']}\" in {x['scene']} ({x['name']}) "
            f"before it, with no word why")
