"""Continuity: what each scene says of its time of day, of the props in it that nobody carries, and of each cast member's
wardrobe, props and injuries, and where two scenes of a film contradict each other. Pure functions over the ledger's data;
fp.py checks and writes (fp continuity).

A scene's `continuity`: {"time", "time_why", "new_day", "scene_props", "scene_props_why", "cast": {name: {"wardrobe",
"wardrobe_why", "props", "props_why", "injuries", "injuries_why"}}}, every key optional. Which look somebody has in the scene stands
beside it, in the scene's `guises` (core/guises.py). Each value is held against the last
earlier scene of the same film that says something of the same thing; props nobody carries, against the last earlier one
in the same place. Another value is a contradiction unless the scene says why it changes there (*_why). A time of day
runs forward within a day; new_day (true) says that the scene starts another one. What a scene does not say is not held
against anything; injuries alone stay on by themselves (hurt) until a later scene says others, or "none"."""
from __future__ import annotations

import re

from film_production.core import guises

FIELDS = ("wardrobe", "props", "injuries")  # a cast member's
KEYS = ("time", "scene_props")  # the scene's own
TIMES = ("dawn", "morning", "noon", "afternoon", "dusk", "evening", "night")  # in the order of one day
AFTER_NIGHT = ("dawn", "morning")  # what follows a night with no word is the next day
TEXT_MAX = 200
HEALED = ("none", "no", "no injuries", "no injury", "nothing", "healed", "unhurt")
SMALL = {"the", "and", "his", "her", "its", "their", "with", "from", "over", "both", "one", "has", "was", "are", "all", "still"}


def _text(x) -> str:
    return x.strip() if isinstance(x, str) else ""


def view(sc: dict) -> dict:
    """The scene's continuity with a value for every key, whatever a hand edit left there."""
    c = sc.get("continuity")
    c = c if isinstance(c, dict) else {}
    cast = c.get("cast")
    return {**{k: _text(c.get(k)) for f in KEYS for k in (f, f"{f}_why")}, "new_day": c.get("new_day") is True,
            "cast": {str(name): {k: _text(e.get(k)) for f in FIELDS for k in (f, f"{f}_why")}
                     for name, e in (cast if isinstance(cast, dict) else {}).items() if isinstance(e, dict)}}


def same(a: str, b: str) -> bool:
    """Whether two values say the same: their parts between commas, in any order, without case, spacing or a full stop."""
    def parts(x):
        return {y for p in re.split(r"[,;]", x) if (y := " ".join(p.casefold().split()).strip(" ."))}
    return parts(a) == parts(b)


def time_agrees(was: str, now: str) -> bool:
    """Whether now may follow was with no word: later in the day or the same, or the morning after a night. A word that is
    not one of TIMES only agrees with itself."""
    if was in TIMES and now in TIMES:
        return TIMES.index(now) >= TIMES.index(was) or (was == "night" and now in AFTER_NIGHT)
    return same(was, now)


def places(sc: dict) -> set[str]:
    """The places the scene's shots are in."""
    return {where for sh in sc.get("shots") or [] if (where := guises.place_of(sc, sh))}


def follow(scenes: list[dict]) -> dict[str, dict]:
    """A film's scenes in order -> {scene id: {"before": {key: {"scene", "name", "value"}}, "clashes": [...]}}. A key is
    "time", "scene_props" or "<name>/<field>"; before: the last earlier scene that says something of it; a clash: {"key",
    "who", "field", "value", "was", "scene", "name"} (scene, name: the earlier one)."""
    last: dict[str, dict] = {}
    left: list[tuple[set[str], dict]] = []  # props nobody carries: a scene's places, what it says
    out = {}
    for sc in scenes:
        v, here, clashes = view(sc), places(sc), []
        before = dict(last)
        if there := next((x for where, x in reversed(left) if where & here), None):
            before["scene_props"] = there
        if v["new_day"]:
            last.pop("time", None)  # a scene after it is held against this day, also when this one names no time
        said = [("time", None, "time", v["time"], v["time_why"] or v["new_day"]),
                ("scene_props", None, "scene_props", v["scene_props"], v["scene_props_why"])] + [
            (f"{who}/{f}", who, f, e[f], e[f"{f}_why"]) for who, e in v["cast"].items() for f in FIELDS]
        for key, who, field, value, why in said:
            if not value:
                continue
            was = before.get(key)
            if was and not why and not (time_agrees if key == "time" else same)(was["value"], value):
                clashes.append({"key": key, "who": who, "field": field, "value": value, "was": was["value"],
                                "scene": was["scene"], "name": was["name"]})
            entry = {"scene": sc["id"], "name": str(sc.get("name") or sc["id"]), "value": value}
            if key == "scene_props":
                left.append((here, entry))
            else:
                last[key] = entry
        out[sc["id"]] = {"before": before, "clashes": clashes}
    return out


def hurt(scenes: list[dict]) -> dict[str, dict[str, dict]]:
    """A film's scenes in order -> {scene id: {name: {"value", "scene", "name"}}}: the injuries each one has in that scene, its
    own words or those of the last earlier scene that says any (scene, name: the one that says them). "none" ends them."""
    now, out = {}, {}
    for sc in scenes:
        for who, e in view(sc)["cast"].items():
            if e["injuries"]:
                now[who] = {"value": e["injuries"], "scene": sc["id"], "name": str(sc.get("name") or sc["id"])}
        out[sc["id"]] = {who: x for who, x in now.items() if x["value"].casefold().strip(" .") not in HEALED}
    return out


def unsaid(value: str, text: str) -> list[str]:
    """The injuries of a value, between its commas, that a prompt does not speak of: not more than half of their words are in
    it. A word counts by its beginning: bloody is there as blood."""
    return [part for part in (x.strip(" .") for x in re.split(r"[,;]", value)) if not told(part, text)]


def told(part: str, text: str, share: float = 0.5) -> bool:
    """Whether a text speaks of something: more than this share of its words are in it, each by its beginning. One with no words counts as told."""
    words, text = [w for w in re.findall(r"[^\W\d_]{3,}", part.casefold()) if w not in SMALL], text.casefold()
    return not words or sum(bool(re.search(rf"\b{re.escape(w[:5])}", text)) for w in words) > share * len(words)


def sentence(sc: dict, x: dict) -> str:
    """A clash in words, both scenes named."""
    here = f"{sc['id']} ({sc.get('name') or sc['id']})"
    if x["key"] == "time":
        return (f"{here} is at {x['value']}, and {x['scene']} ({x['name']}) before it is at {x['was']}: the day runs back, "
                f"with no new day and no word why")
    what = "The props nobody carries" if x["who"] is None else f"{x['who']}'s {x['field']}"
    are = "are" if x["field"] != "wardrobe" else "is"
    return (f"{what} {are} \"{x['value']}\" in {here} and \"{x['was']}\" in {x['scene']} ({x['name']}) "
            f"before it{', in the same place' if x['who'] is None else ''}, with no word why")


def lines(v: dict, clashes: list[dict] = ()) -> list[dict]:
    """What a scene says, a line each for who reads it beside a prompt: {"who" (None: the scene), "text", "clash"}. v: its
    view."""
    found = {x["key"] for x in clashes}
    out = []
    if v["time"] or v["new_day"]:
        out.append({"who": None, "text": ", ".join(x for x in (v["time"], "a new day" if v["new_day"] else "") if x),
                    "clash": "time" in found})
    if v["scene_props"]:
        out.append({"who": None, "text": f"carried by nobody: {v['scene_props']}", "clash": "scene_props" in found})
    return out + [{"who": who, "text": "; ".join(f"{f}: {e[f]}" for f in FIELDS if e[f]),
                   "clash": any(f"{who}/{f}" in found for f in FIELDS)}
                  for who, e in v["cast"].items() if any(e[f] for f in FIELDS)]
