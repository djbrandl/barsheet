"""What each thing of a world is called on the page: its place in the order and its name, never its code. A shot, a run and a
take have a name of their own (`name`), written first by a model and changed by the director; without one they are called
after what they hold: a shot after what happens in it, a run after the shots it makes, a take after the shots that are in it.
What the director wrote about a take is a note, never its name."""
from __future__ import annotations

import re

from . import cuts, shelf
from .kinds import KINDS

WORDS = 7
LOOSE = set("a an the and or but as at by for from in into of on onto over to up with his her their its he she it they that which while so".split())  # no word to end on
AS = {"audio": "recording", "model": "model"}  # library entries that are no pictures: the kind they are shown as
ORDERED = ("scene", "beat", "shot", "job", "take", "line")  # the kinds that stand in an order


def short(text, words: int = WORDS) -> str:
    """The first few words of a text: up to its first full stop, comma or the like, without a direction set before a colon."""
    s = re.sub(r"\[[^\]]*\]", "", " ".join(str(text or "").split())).strip().strip("\"\u201c\u201d'")
    s = re.sub(r"^[^:.,;\"\u201c]{1,30}:\s+", "", s)
    s = re.sub(r"^(?:in )?slow motion[,.:]?\s+", "", s, flags=re.I)
    s = re.sub(r", screen[ -](?:left|right),|,?(?: (?:to|from|at|on|in))?(?: the)? screen[ -](?:left|right)\b", "", s, flags=re.I)  # where in the frame is no name either
    s = re.sub(r"^((?:the|a|an) \S+), (?=\S+ \S)", r"\1 ", s, flags=re.I)  # "The man, on the floor": who alone is no name
    s = re.split(r"[.,;:!?](?:\s|[\"\u201d]|$)|[\"\u201c\u201d]|\s[-\u2013\u2014]\s|\s\(", s, maxsplit=1)[0].strip()
    said = s.split()
    if len(said) > words:
        said = said[:words]
        while len(said) > 2 and said[-1].lower() in LOOSE:
            said.pop()
    s = " ".join(said)
    return s[:1].upper() + s[1:] if s else ""


def in_order(sc: dict) -> list[dict]:
    """A scene's shots as they come: by their times when each has one."""
    shots = [x for x in sc.get("shots") or [] if isinstance(x, dict) and x.get("id")]
    if all(isinstance(x.get("range_s"), list) and len(x["range_s"]) == 2 for x in shots):
        return sorted(shots, key=lambda x: x["range_s"][0])
    return shots


def shot_name(sh: dict) -> str:
    return next((x for x in (short(sh.get(k)) for k in ("action", "beat", "intent", "why")) if x), "No action yet")


def _spans(ns: list[int]) -> str:
    out = []
    for n in sorted(ns):
        if out and out[-1][1] == n - 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    said = [str(a) if a == b else f"{a} to {b}" if b > a + 1 else f"{a} and {b}" for a, b in out]
    return ("Shot " if len(ns) == 1 else "Shots ") + ", ".join(said)


def run_name(jb: dict, order: dict, said: dict) -> str:
    """order: {shot id: its number in the scene}; said: {shot id: its name}."""
    if jb.get("rehearses"):
        of = run_name({"shots": jb.get("shots")}, order, said)
        return "Rehearsal of " + (of if of in said.values() else of[0].lower() + of[1:])
    mine = [x for x in jb.get("shots") or [] if x in order]
    if not mine:
        return "No shots yet"
    if len(mine) == len(order) and len(order) > 1:
        return "The whole scene"
    return said[mine[0]] if len(mine) == 1 else _spans([order[x] for x in mine])


def take_name(t: dict, order: dict, said: dict) -> str:
    """The shots that are in it."""
    held = [x["id"] for x in (t.get("made_with") or {}).get("shots") or [] if isinstance(x, dict) and x.get("id") in order]
    return run_name({"shots": held}, order, said) if held else ""


def book(data: dict) -> dict:
    """{thread key: {"n": its number or null, "name", "own": whether the name is its own, "scene": id or null}} of every
    thing a page or a sentence can name."""
    out: dict = {}

    def put(key, n, row, spare, scene=None):
        own = str((row or {}).get("name") or "").strip()
        out[key] = {"n": n, "name": own or spare, "own": bool(own), "scene": scene}

    for f in data.get("films") or []:
        out[f"film:{f['id']}"] = {"n": None, "name": f.get("title") or "The film", "own": True, "scene": None}
        for c in f.get("cuts") or []:
            out[f"cut:{f['id']}/{c['id']}"] = {"n": None, "name": cuts.called(c), "own": bool(c.get("name")), "scene": None}
    seen: dict = {}
    for sc in sorted((x for x in data.get("scenes") or [] if x.get("id")), key=lambda x: (str(x.get("film")), x.get("order") or 0)):
        sid = sc["id"]
        n_scene = None if sc.get("parked") else seen.get(sc.get("film"), 0) + 1  # a parked one is no part of the film: the others count on
        seen[sc.get("film")] = n_scene or seen.get(sc.get("film"), 0)
        put(f"scene:{sid}", n_scene, sc, "No name yet")
        shots = in_order(sc)
        for i, sh in enumerate(shots, 1):
            put(f"shot:{sh['id']}", i, sh, shot_name(sh), sid)
        order = {sh["id"]: i for i, sh in enumerate(shots, 1)}
        said = {k: out[f"shot:{k}"]["name"] for k in order}
        for i, jb in enumerate(sc.get("jobs") or [], 1):
            put(f"job:{jb['id']}", i, jb, run_name(jb, order, said), sid)
            for t in jb.get("takes") or []:
                put(f"take:{jb['id']}/{t.get('n')}", t.get("n"), t, take_name(t, order, said) or run_name(jb, order, said), sid)
        for i, ln in enumerate(sc.get("lines") or [], 1):
            out[f"line:{sid}/{ln['id']}"] = {"n": i, "name": short(ln.get("text")), "own": True, "scene": sid}
        spoken = {ln["id"]: short(ln.get("text")) for ln in sc.get("lines") or []}
        for x in cuts.named(data, sc):
            of = spoken.get((x.get("made_from") or {}).get("line"))
            file = re.sub(r"\.\w+$", "", str(x.get("path") or "").replace("\\", "/").rpartition("/")[2])
            out[f"audio:{sid}/{x['id']}"] = {"n": None, "name": f"Voice: {of}" if of else str(x.get("label") or x.get("title") or file or x.get("kind") or "Sound"),
                                             "own": True, "scene": sid}
    used: dict = {}
    heard = {ln["clip"]: short(ln.get("text")) for sc in data.get("scenes") or [] for ln in sc.get("lines") or [] if ln.get("clip")}
    shots = {shot_mark(k[5:]): x["name"] for k, x in out.items() if k.startswith("shot:")}
    for e in data.get("library") or []:
        who = [x for k in ("cast", "locations", "props") for x in (e.get(k) if isinstance(e.get(k), list) else []) if isinstance(x, str)]
        change = (e.get("parent") or {}).get("change") if isinstance(e.get("parent"), dict) else None
        of = next((shots[t] for t in e.get("tags") or [] if t in shots), None)  # made for one shot: called after it
        own = str(e.get("name") or "").strip()
        if e.get("kind") == "audio" and not own:  # a line's recording after the line, another after its file
            own = f"Recording: {heard[e['id']]}" if e["id"] in heard else file_name(e)
        model = short(e.get("about")) or file_name(e) or KINDS["model"][0] if e.get("kind") == "model" else ""  # what it is, else after its file
        name = own or model or short(change) or (f"Picture of {of}" if of else "") or (", ".join(who) + "'s picture" if who and isinstance(e.get("cast"), list) and e["cast"] else ", ".join(who)) or short(e.get("about")) or "Picture"
        if not own:
            used.setdefault(name, []).append(f"library:{e['id']}")
        out[f"library:{e['id']}"] = {"n": None, "name": name, "own": bool(own), "scene": None, **({"as": AS[e["kind"]]} if e.get("kind") in AS else {})}
    for name, keys in used.items():  # several of one name are numbered, the first too
        for n, key in enumerate(keys, 1):
            out[key]["name"] = name if len(keys) == 1 else f"{name} {n}"
    for k in data.get("locks") or []:
        out[f"lock:{k['id']}"] = {"n": None, "name": str(k.get("title") or f"{k.get('owner') or ''} {k.get('kind') or 'words'}".strip()), "own": True, "scene": None}
    return out


def file_name(entry: dict) -> str:
    """A library entry's file without its folders and its ending."""
    return re.sub(r"\.\w+$", "", str(shelf.path(entry) or "").replace("\\", "/").rpartition("/")[2])


def shot_mark(sid: str) -> str:
    """The tag of a picture that is made for a shot (rough_stills.py writes it)."""
    return "shot-" + re.sub(r"[^a-z0-9]+", "-", sid.lower())


def listed(words: list[str], last: str = "and") -> str:
    """"a", "a and b", "a, b and c"; last: the word before the last one."""
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} {last} {words[-1]}" if words else ""


def number(names: dict, key: str) -> str:
    """"Run 1"; the name of a thing that stands in no order."""
    x, kind = names[key], key.partition(":")[0]
    return f"{KINDS[kind][0]} {x['n']}" if kind in ORDERED and x["n"] is not None else x["name"]


def run_of(key: str) -> str:
    """The run a take is of: "take:j1/2" -> "job:j1"."""
    return "job:" + key.partition(":")[2].rpartition("/")[0]


def call(names: dict, key: str) -> str:
    """As a heading says it: "Shot 3. Her gaze climbs", "Take 7 of Run 1. The whole scene"; the key itself when nothing is
    known of it."""
    x = names.get(key)
    if x is None:
        return key.partition(":")[2] or key
    head = number(names, key)
    if key.startswith("take:") and run_of(key) in names:
        head += f" of {number(names, run_of(key))}"
    return head if head == x["name"] else ". ".join(p for p in (head, x["name"]) if p)


def in_words(names: dict, key: str, scene: bool = False) -> str:
    """As a sentence says it: "Shot 3 (Her gaze climbs)"; scene: with the scene it is in before it."""
    x = names.get(key)
    if x is None:
        return key.partition(":")[2] or key
    if key.startswith("take:") and run_of(key) in names:
        return f"{number(names, key)} of {in_words(names, run_of(key), scene)}"
    head = number(names, key)
    at = f"{number(names, 'scene:' + x['scene'])}, " if scene and x.get("scene") and f"scene:{x['scene']}" in names else ""
    return head if head == x["name"] else f"{at}{head}{' (' + x['name'] + ')' if x['name'] else ''}"
