"""The cuts of a film as the ledger stores them. A film holds `cuts` and the id of the one in use (`cut`); a cut holds its pieces in
order and its sounds. What plays of them, and when, is core/cut.py's answer: nothing here reads a time.

A piece is one shot and what plays for it: {id, scene, shot, takes, trims, take, mix}. `takes` are those the director used for it ("<run>/<n>"), the one
used last at the end; `take` is the last of them that is still there and was not set aside, or None: it follows from the rest (play). `trims`
holds, by take, the part of it that plays (in_s, out_s, lead_s, tail_s) once the director trimmed it: a trim belongs to its take, so another take has
its own. `mix`, once it is set, is how the shot's own sound is heard (core/mix.py), whichever take plays. `scene` is the stretch of the film the piece lies in. A shot that was left out has no piece: what it had is kept in `left_out`, which
also holds the pick of a run that names no shots (shot None: nothing of it can play). `arranged` names the scenes whose order is the director's;
the others have their plan's. `loose`: nobody said where this piece of an arranged scene stands, so it follows the plan.
What is gone and may come back (Undo, a scene moved back) is kept too, so that it plays what it played: `gone`, the pieces of removed shots, and
`away`, a scene's whole part. A piece in left_out or gone says which one it stands behind (`after`); line() is the one order of them all.
A sound's id is "<scene>/<aNN>". With `piece` its at_s is from that piece's start and it goes where the piece goes; without, from the start of its
scene's stretch. `held`: the piece it lay under when that one left the cut. `step`: the place under a piece that it finds when the cut is next
changed by hand (in a world from before, one that was in step with a take the shot does not play now).

A scene in no film (a hand edit) has a cut of its own, in itself."""
from __future__ import annotations

import copy
import re

from . import base, mix, rehearsals

ORDER = "(order)"  # how a change names the order of a list (changes.py)
USED = "used"  # a take's verdict once the director used it in a cut; whether it plays now is what the pieces say
WAS = ("approved", "superseded")  # how a ledger of before this said that a take plays, or did
TRIM = ("in_s", "out_s", "lead_s", "tail_s")
MIX_WORDS = {"gain_db": "volume", "mute": "muted", "fade_in_s": "fade in", "fade_out_s": "fade out"}
HOMES = ("cut_order", "cut_off", "audio")  # where a scene held its part of the cut before


# --------------------------------------------------------------------------- the cut a scene plays in
def new_cut(n: int = 1, **more) -> dict:
    return {"id": f"cut{n}", "name": "", "note": "", "date": None, "by": None, "finished": None, "pieces": [], "left_out": [], "arranged": [],
            "sounds": [], "gone": [], "away": [], "pieces_seq": 0, **more}


def start(film: dict) -> dict:
    """A film's first cut, once it has none."""
    if not film.get("cuts"):
        film["cuts"], film["cuts_seq"] = [new_cut(date=film.get("created"))], 1
    if not any(c["id"] == film.get("cut") for c in film["cuts"]):
        film["cut"] = film["cuts"][0]["id"]
    return film


def in_use(film: dict) -> dict:
    """The film's cut that plays: what the Cut page shows and Save the film saves."""
    return next((c for c in film.get("cuts") or [] if c["id"] == film.get("cut")), None) or new_cut()


def finished(film: dict) -> dict | None:
    return in_use(film).get("finished")


def film_of(data: dict, sc: dict) -> dict | None:
    return next((f for f in data.get("films") or [] if f["id"] == sc.get("film")), None)


def of(data: dict, sc: dict) -> dict:
    """The cut in use of the scene's film, to read."""
    film = film_of(data, sc)
    return in_use(film) if film else sc.get("cut") or new_cut()


def to_change(data: dict, sc: dict) -> dict:
    """The same, to write in."""
    film = film_of(data, sc)
    return in_use(start(film)) if film else sc.setdefault("cut", new_cut())


def seen_as(data: dict, c: dict) -> dict:
    """The ledger as it is while another of a film's cuts is in use, to read."""
    return {**data, "films": [{**f, "cut": c["id"]} if any(x is c for x in f.get("cuts") or []) else f for f in data.get("films") or []]}


def every(data: dict):
    """(cut, its scenes) of all there are, the ones not in use too."""
    for film in data.get("films") or []:
        scenes = sorted((sc for sc in data["scenes"] if sc.get("film") == film["id"]), key=lambda s: (s.get("order") or 0, s["id"]))
        for c in film.get("cuts") or []:
            yield c, scenes
    for sc in data["scenes"]:
        if sc.get("cut") and film_of(data, sc) is None:
            yield sc["cut"], [sc]


def called(c: dict) -> str:
    return c.get("name") or f"Cut {c['id'].removeprefix('cut')}"


# --------------------------------------------------------------------------- its pieces
def short(sid: str, shot) -> str:
    return str(shot).removeprefix(f"{sid}_")


def pieces(c: dict, sid: str, shot: str | None = None) -> list[dict]:
    """The pieces of a scene, or of one shot of it, in order."""
    return [p for p in c["pieces"] if p["scene"] == sid and (shot is None or short(sid, p["shot"]) == short(sid, shot))]


def left(c: dict, sid: str, shot: str | None = None) -> list[dict]:
    """What is kept of the shots of a scene that were left out."""
    return [p for p in c["left_out"] if p["scene"] == sid and p["shot"] and (shot is None or short(sid, p["shot"]) == short(sid, shot))]


def is_one(p: dict, xs) -> bool:
    return any(p is x for x in xs)


def line(c: dict, sid: str) -> list[dict]:
    """Every piece of a scene in one order: those that play, and between them those that were left out or are gone, behind the one they stood
    behind. Its first ones, and one whose neighbour is not there any more, at the start and the end."""
    out, wait = pieces(c, sid), [p for p in (*left(c, sid), *c["gone"]) if p["scene"] == sid]
    while wait:
        ids = [p["id"] for p in out]
        p = next((p for p in wait if p.get("after") is None or p["after"] in ids), None)
        if p is None:
            return out + wait
        wait = [x for x in wait if x is not p]
        out.insert(ids.index(p["after"]) + 1 if p.get("after") else 0, p)
    return out


def store(c: dict, sid: str, row: list[dict]) -> None:
    """This is the scene's order from now on (row: as line). A piece of a removed shot stays behind the one it stood behind, wherever that goes: an
    Undo of the move finds both where they were."""
    aside, ids = [*c["left_out"], *c["gone"]], {None, *(p["id"] for p in row)}
    for i, p in enumerate(row):
        if is_one(p, c["gone"]) and p.get("after", p["id"]) in ids - {p["id"]}:
            continue
        if is_one(p, aside):
            _stands_behind(c, p, row[i - 1]["id"] if i else None)
        else:
            p.pop("after", None)
            p.pop("stood", None)
    i = next((i for i, p in enumerate(c["pieces"]) if p["scene"] == sid), len(c["pieces"]))
    c["pieces"] = [*c["pieces"][:i], *(p for p in row if not is_one(p, aside)), *(p for p in c["pieces"][i:] if p["scene"] != sid)]


def _stands_behind(c: dict, p: dict, to: str | None) -> None:
    """A piece aside stands behind another one now. One of a removed shot keeps which it stood behind that went (`stood`): with that one it is back there
    (keep). For one that was left out the change says it."""
    if p.get("after") and is_one(p, c["gone"]):
        p["stood"] = [p["after"], *p.get("stood", [])]
    p["after"] = to


def placed(c: dict, sid: str, plan: list[str]) -> list[dict]:
    """line, as the shots of the plan (in its order) stand in it: a scene the director did not arrange has the plan's order; in one they did, a
    shot nobody placed stands behind the one before it in the plan. A shot of the plan with no piece is in it as one with no id. What the plan does
    not name stays behind what it follows."""
    at = {short(sid, x): i for i, x in enumerate(plan)}
    me = lambda p: short(sid, p["shot"])  # noqa: E731
    row, loose = line(c, sid), []
    if sid in c["arranged"]:
        loose = [p for p in row if p.get("loose") and me(p) in at]
        row = [p for p in row if not is_one(p, loose)]
    else:
        groups = [(-1, [])]
        for p in row:
            if me(p) in at:
                groups.append((at[me(p)], []))
            groups[-1][1].append(p)
        row = [p for _, ps in sorted(groups, key=lambda g: g[0]) for p in ps]
    for x, i in at.items():
        its = [k for k, p in enumerate(row) if me(p) == x]
        if any(not is_one(row[k], c["gone"]) for k in its):
            continue
        new = [p for p in loose if me(p) == x] or [{"id": None, "scene": sid, "shot": plan[i], "take": None, "takes": [], "trims": {}}]
        k = its[-1] + 1 if its else 0 if not i else max(k for k, p in enumerate(row) if me(p) == short(sid, plan[i - 1])) + 1
        row[k:k] = new
    return row


def settle(c: dict, sid: str, plan: list[str], sure: bool = True) -> None:
    """Every shot of the plan has its piece, where placed has it. sure: this is the whole plan, and where its pieces stand now is where the director
    has them; else they go on following it."""
    names, row = {short(sid, x) for x in plan}, placed(c, sid, plan)
    for p in row:
        fresh = p["id"] is None
        if fresh:
            p["id"] = _next_id(c)
        if (sure or fresh and sid in c["arranged"]) and not is_one(p, c["gone"]):
            p.pop("loose", None)
            if not sure or short(sid, p["shot"]) not in names:
                p["loose"] = True
    store(c, sid, row)


def _next_id(c: dict) -> str:
    c["pieces_seq"] = (c.get("pieces_seq") or 0) + 1
    return f"pc{c['pieces_seq']}"


def add(c: dict, sid: str, shot: str | None, takes: list[str] = (), after: dict | None = None) -> dict:
    """A new piece behind `after`; without it, where the plan has the shot. With no shot, the kept pick of a run that names none."""
    p = {"id": _next_id(c), "scene": sid, "shot": shot, "take": takes[-1] if takes else None, "takes": list(takes), "trims": {}}
    if not shot:
        c["left_out"].append(p)
        return p
    row = line(c, sid)
    if after is None and sid in c["arranged"]:
        p["loose"] = True
    row.insert(len(row) if after is None else next(i for i, x in enumerate(row) if x is after) + 1, p)
    store(c, sid, row)
    return p


def take_out(c: dict, p: dict) -> None:
    """The piece is no more."""
    row = [x for x in line(c, p["scene"]) if x is not p]
    c["left_out"] = [x for x in c["left_out"] if x is not p]
    c["pieces"] = [x for x in c["pieces"] if x is not p]
    store(c, p["scene"], row)


def leave_out(c: dict, p: dict) -> None:
    """Out of what plays. A shot's only piece is kept aside with its takes, its trims and its place; one of several just goes."""
    if len(pieces(c, p["scene"], p["shot"])) > 1:
        return take_out(c, p)
    row = line(c, p["scene"])
    c["left_out"].append(p)
    store(c, p["scene"], row)


def put_back(c: dict, p: dict) -> None:
    """A shot that was left out, where it stood."""
    row = line(c, p["scene"])
    c["left_out"] = [x for x in c["left_out"] if x is not p]
    store(c, p["scene"], row)
    take_back(c, p)


def take_back(c: dict, p: dict) -> None:
    """The sounds that lay under a piece are under it again, unless they were moved since."""
    for x in c["sounds"]:
        if (x.get("held") or {}).get("piece") == p["id"]:
            x.update(x.pop("held"))


def _sound(tr) -> bool:
    """Whether a trim says what plays: an Undo or an edit by hand could leave one that does not."""
    n = lambda k, d=None: x if isinstance(x := tr.get(k, d), (int, float)) and not isinstance(x, bool) else None  # noqa: E731
    return isinstance(tr, dict) and None not in (n("in_s"), n("out_s"), n("lead_s", 0), n("tail_s", 0)) and 0 <= n("in_s") < n("out_s")


def trim(p: dict) -> dict:
    """What the director set for the take the piece plays: {in_s, out_s, lead_s, tail_s}; {}: it plays as planned."""
    tr = (p.get("trims") or {}).get(p.get("take"))
    return {k: tr[k] for k in TRIM if k in tr} if _sound(tr) else {}


def made_for(x: dict) -> str | None:
    """The line a laid sound was made for."""
    return of.get("line") if isinstance(of := x.get("made_from"), dict) else None


def heard_as(p: dict) -> dict:
    """What the director set of the piece's own sound (mix.OWN); {}: it is heard as its take has it."""
    return mix.differs(p.get("mix") if isinstance(p.get("mix"), dict) else None, mix.OWN)


def set_mix(p: dict, **values) -> bool:
    was, new = heard_as(p), heard_as(p)
    mix.put(new, **values)
    p.pop("mix", None)
    if new:
        p["mix"] = new
    return was != new


def set_trim(p: dict, new: dict | None) -> bool:
    was = trim(p)
    p["trims"] = {**{k: v for k, v in (p.get("trims") or {}).items() if k != p["take"]}, **({p["take"]: dict(new)} if new else {})}
    return was != trim(p)


def point(p: dict, ref: str) -> None:
    """The piece plays this take from now on."""
    p["takes"] = [*(x for x in p["takes"] if x != ref), ref]
    p["take"] = ref


def everything(c: dict) -> list[dict]:
    """All pieces a cut knows: those that play, are left out, are gone or are away with their scene."""
    return [p for box in (c, *c["away"]) for k in ("pieces", "left_out", "gone") for p in box[k]]


def play(data: dict) -> None:
    """What each piece plays: the take used last that is there and was not set aside. A take that some cut plays was used, whatever an Undo
    in another cut left it as. Nothing of an archived job plays. What a cut keeps aside says the same, and makes no take a used one."""
    said = {ref(jb, t): t for sc in data["scenes"] for jb in sc["jobs"] if not jb.get("archived") for t in jb["takes"]}
    for c, _ in every(data):
        for p in everything(c):
            p["take"] = next((x for x in reversed(p["takes"]) if x in said and said[x].get("verdict") != "rejected"), None)
        for p in (*c["pieces"], *c["left_out"]):
            if p["take"]:
                said[p["take"]]["verdict"] = USED


def put_away(data: dict, jobs: set[str]) -> None:
    """No piece of any cut has a take of these jobs to fall back to, also of what a cut keeps aside: an archived job comes back into none by itself."""
    for c, _ in every(data):
        for p in everything(c):
            if any(x.rpartition("/")[0] in jobs for x in p["takes"]):
                p["takes"] = [x for x in p["takes"] if x.rpartition("/")[0] not in jobs]


def archived_final(was: dict, data: dict) -> bool:
    """Whether an Undo (was: the ledger before it) makes a take of a job that is archived, and stays so, the director's choice again: by its verdict,
    or as what a piece would play."""
    away = [{jb["id"] for sc in d["scenes"] for jb in sc["jobs"] if jb.get("archived")} for d in (was, data)]
    jobs = away[0] & away[1]

    def chosen(d: dict) -> set[tuple]:
        said = {ref(jb, t): t.get("verdict") for sc in d["scenes"] for jb in sc["jobs"] for t in jb["takes"]}
        plays = {next((x for x in reversed(p["takes"]) if x in said and said[x] != "rejected"), "") for c, _ in every(d) for p in everything(c)}
        return {(k, x) for k, xs in (("said", [x for x, v in said.items() if v == USED]), ("plays", plays)) for x in xs if x.rpartition("/")[0] in jobs}
    return bool(jobs) and bool(chosen(data) - chosen(was))


def set_aside(data: dict, ref_: str, everywhere: bool = False) -> None:
    """The take plays in no cut any more; a piece that played it plays the one it played before. What a cut keeps aside of a shot or a scene that is
    gone is left as it is: play passes a take over while it is set aside, and an Undo finds it there. everywhere: there too, for a take that is a draft again: play passes over only
    what is set aside, and it would be final again when they come back."""
    for c, _ in every(data):
        for p in everything(c) if everywhere else (*c["pieces"], *c["left_out"]):
            if ref_ in p["takes"]:
                p["takes"] = [x for x in p["takes"] if x != ref_]
    play(data)


def ref(jb: dict, t: dict) -> str:
    return f"{jb['id']}/{t.get('n')}"


def takes(data: dict, sc: dict) -> set[str]:
    """The takes the director picked for the scene: those of its pieces, and what is kept of those that were left out."""
    c = of(data, sc)
    return {p["take"] for p in (*c["pieces"], *c["left_out"]) if p["scene"] == sc["id"] and p["take"]}


# --------------------------------------------------------------------------- its sounds
def sounds(data: dict, sc: dict) -> list[dict]:
    """The sounds laid on a scene, as they are stored."""
    return [x for x in of(data, sc)["sounds"] if x["id"].split("/")[0] == sc["id"]]


def named(data: dict, sc: dict) -> list[dict]:
    """The same, called as the commands and the pages call them, to be told and not to be changed. When they start: cut.sounds."""
    return [{**x, "id": sound_name(x)} for x in sounds(data, sc)]


def sound_name(x: dict) -> str:
    """a01 of s01/a01: what a scene's sound is called by the commands and the pages."""
    return x["id"].partition("/")[2]


def take_off(data: dict, sc: dict, gone: list[dict]) -> None:
    c = to_change(data, sc)
    c["sounds"] = [x for x in c["sounds"] if not any(x is y for y in gone)]


# --------------------------------------------------------------------------- several cuts of a film
def another(film: dict, name: str, by: str, date: str) -> dict:
    """A copy of the cut in use, which is the one in use from now on."""
    start(film)
    film["cuts_seq"] = n = max([film.get("cuts_seq") or 0, *(int(m[0]) for c in film["cuts"] if (m := re.findall(r"\d+$", c["id"])))]) + 1
    new = {**copy.deepcopy(in_use(film)), "id": f"cut{n}", "name": name, "note": "", "date": date, "by": by, "finished": None}
    film["cuts"].append(new)
    film["cut"] = new["id"]
    return new


def drop(film: dict, c: dict) -> None:
    """Out of the film; when it was the one in use, the one before it is."""
    i = film["cuts"].index(c)
    film["cuts"] = [x for x in film["cuts"] if x is not c]
    if film["cut"] == c["id"]:
        film["cut"] = film["cuts"][max(0, i - 1)]["id"]


def _bring(c: dict, to: dict, sid: str, new: str, shots: dict[str, str] | None = None, back: dict | None = None) -> None:
    """A scene's part of a cut into another cut, or beside it: the order, what is left out and the sounds. shots: {id: the copy's id} for a copy
    of the scene, whose runs have no takes yet. back: the part `to` kept when the scene went away: a piece that comes back has its id again."""
    row = [p for p in line(c, sid) if shots is None or not is_one(p, c["gone"])]
    known, ids, copies = [p for k in ("pieces", "left_out", "gone") for p in (back or {}).get(k) or []], {}, []
    for p in [*row, *(p for p in c["left_out"] if p["scene"] == sid and not p["shot"] and shots is None)]:
        y = {k: v for k, v in copy.deepcopy(p).items() if k not in ("after", "stood")}  # store says it, with the ids of there
        was = next((x["id"] for x in known if x["id"] == p.get("from") or x.get("from") == p["id"]), None)
        ids[p["id"]] = i = was if was and was not in ids.values() else _next_id(to)
        origin = None if shots is not None or i == p.get("from") else p["id"]
        y.update(id=i, scene=new, **({"from": origin} if origin else {}))
        if not origin:
            y.pop("from", None)
        if shots is not None:
            y.update(shot=shots.get(p["shot"], f"{new}_{short(sid, p['shot'])}"), take=None, takes=[], trims={})
            y.pop("mix", None)
        to[next(k for k in ("pieces", "left_out", "gone") if is_one(p, c[k]))].append(y)
        copies.append(y)
    store(to, new, [y for y in copies if y["shot"]])
    if sid in c["arranged"]:
        to["arranged"].append(new)
    for x in [x for x in c["sounds"] if x["id"].split("/")[0] == sid]:
        y = {**copy.deepcopy(x), "id": f"{new}/{sound_name(x)}"}
        if y.get("piece"):
            y["piece"] = ids[y["piece"]]
        for k in ("held", "step"):
            if (y.get(k) or {}).get("piece") in ids:
                y[k]["piece"] = ids[y[k]["piece"]]
            else:
                y.pop(k, None)
        to["sounds"].append(y)


def _has(c: dict, sid: str) -> bool:
    return any(p["scene"] == sid for p in (*c["pieces"], *c["left_out"])) or any(x["id"].split("/")[0] == sid for x in c["sounds"])


def copy_scene(data: dict, sc: dict, new: dict, shots: dict[str, str]) -> None:
    """The copy of a scene beside it, in every cut of the film."""
    own = new.pop("cut", None)  # of a scene in no film
    for c in [own] if own else (film_of(data, sc) or {}).get("cuts") or []:
        _bring(c, c if not own else new.setdefault("cut", new_cut()), sc["id"], new["id"], shots)


def fork(film: dict, new: dict, scenes: list[tuple[str, str, dict[str, str]]]) -> None:
    """The cuts of a film's variant: those of its parent, the same one in use, with no takes yet. scenes: (id, the copy's id, {shot: its copy's id})."""
    new["cuts"] = [new_cut(**{k: c.get(k) for k in ("id", "name", "note", "date", "by")}) for c in film.get("cuts") or []]
    new["cut"] = film.get("cut")
    for c, to in zip(film.get("cuts") or [], new["cuts"]):
        for sid, copy_, shots in scenes:
            _bring(c, to, sid, copy_, shots)
    start(new)


# --------------------------------------------------------------------------- kept right by every save
def _planned(sc: dict) -> list[str]:
    """The scene's shots in the plan's order, those with no time last."""
    at = lambda s: s["range_s"][0] if isinstance(s.get("range_s"), list) and len(s["range_s"]) == 2 and isinstance(s["range_s"][0], (int, float)) else float("inf")  # noqa: E731
    return [s["id"] for s in sorted(sc["shots"], key=at)]


def fill(c: dict, sc: dict) -> None:
    """A piece for every shot of the scene: one that comes back has the piece it had. The plan's text may have more shots than the scene: where
    one stands among those is cut.lined's to say."""
    sid, plan = sc["id"], _planned(sc)
    for shot in plan:
        if back := [p for p in c["gone"] if p["scene"] == sid and short(sid, p["shot"]) == short(sid, shot)]:
            _return(c, sid, shot, back)
    have = {short(sid, p["shot"]) for p in (*pieces(c, sid), *left(c, sid))}
    if sid not in c["arranged"] or any(short(sid, x) not in have for x in plan):
        settle(c, sid, plan, sure=False)


def _return(c: dict, sid: str, shot: str, back: list[dict]) -> None:
    """The pieces of a shot that was removed are in the cut again. What the plan's text had for it meanwhile, with no take, gives way to them; a
    piece the director gave a take stays, and they do not come back."""
    row, there = line(c, sid), [*pieces(c, sid, shot), *left(c, sid, shot)]
    c["gone"] = [p for p in c["gone"] if not is_one(p, back)]
    if any(p["takes"] for p in there):
        return store(c, sid, [p for p in row if not is_one(p, back)])
    if there:
        row = [p for p in row if not is_one(p, back)]
        k = next(i for i, p in enumerate(row) if is_one(p, there))
        if is_one(row[k], c["left_out"]):
            c["left_out"] = [back[0] if p is row[k] else p for p in c["left_out"]]
        for x in c["sounds"]:
            if x.get("piece") in {p["id"] for p in there}:
                x["piece"] = back[0]["id"]
        row[k:k + 1] = back
        row = [p for p in row if not is_one(p, there)]
        c["left_out"], c["pieces"] = ([p for p in c[key] if not is_one(p, there)] for key in ("left_out", "pieces"))
    store(c, sid, row)
    for p in back:
        take_back(c, p)


def _settle(data: dict, sc: dict) -> None:
    """A scene that came to another film, or to none, takes its part of the cut it was in along. A cut that had it before has its own part
    again; the one that was in use when it went has it as it is now."""
    film, own = film_of(data, sc), None
    homes = start(film)["cuts"] if film else [sc.setdefault("cut", new_cut())]
    if film and "cut" in sc:
        own = sc.pop("cut")
    source = own or next((in_use(f) for f in data.get("films") or [] if f is not film and _has(in_use(f), sc["id"])), None)
    for c in homes:
        if _has(c, sc["id"]):
            continue
        back = next((x for x in c["away"] if x["id"] == sc["id"]), None)
        c["away"] = [x for x in c["away"] if x is not back]
        if source and (not back or back["went"]):
            _bring(source, c, sc["id"], sc["id"], back=back)
        elif back:
            for key in ("pieces", "left_out", "gone", "sounds"):
                c[key] = [*c[key], *back[key]]
            c["arranged"] += [sc["id"]] * back["arranged"]


def _park(c: dict, sid: str, went: bool) -> None:
    """A scene that is not of the cut's film any more: its part is kept aside. went: it is in another film now, as this cut had it."""
    mine = {k: lambda x: x["scene"] == sid for k in ("pieces", "left_out", "gone")} | {"sounds": lambda x: x["id"].split("/")[0] == sid}
    c["away"].append({"id": sid, "arranged": sid in c["arranged"], "went": went, **{k: [x for x in c[k] if of_it(x)] for k, of_it in mine.items()}})
    for k, of_it in mine.items():
        c[k] = [x for x in c[k] if not of_it(x)]
    c["arranged"] = [x for x in c["arranged"] if x != sid]


def keep(data: dict, was: dict | None = None) -> None:
    """What a save makes sure of, in every cut: each shot has its piece, what is gone (a scene, a shot) is out of it and is back as it was
    once it is there again, and each piece plays what it should. was: the ledger before the save."""
    from . import cut  # it reads what is stored here
    for film in data.get("films") or []:
        start(film)
    before = {sc["id"]: sc for sc in (was or {}).get("scenes") or []}
    for sc in data["scenes"]:
        _settle(data, sc)
    put_away(data, {jb["id"] for sc in data["scenes"] for jb in sc["jobs"] if jb.get("archived")})
    there, used = {sc["id"] for sc in data["scenes"]}, [in_use(f) for f in data.get("films") or []]
    for c, scenes in every(data):
        ids = {sc["id"] for sc in scenes}
        for sid in dict.fromkeys([*(p["scene"] for k in ("pieces", "left_out", "gone") for p in c[k]), *(x["id"].split("/")[0] for x in c["sounds"]), *c["arranged"]]):
            if sid not in ids:
                _park(c, sid, sid in there and is_one(c, used))
        c["left_out"] = [p for p in c["left_out"] if p["shot"] or p["takes"]]
        ids = {p["id"] for k in ("pieces", "left_out", "gone") for p in c[k]}
        for p in (*c["left_out"], *c["gone"]) if was else ():  # the one it stood behind went: behind the one that one stood behind
            if p.get("after") and p["after"] not in ids:
                stood = next((x for x, _ in every(was) if x["id"] == c["id"] and _has(x, p["scene"])), None)
                row = [x["id"] for x in line(stood, p["scene"])] if stood else []
                row = row[:row.index(p["after"])] if p["after"] in row else []
                _stands_behind(c, p, next((x for x in reversed(row) if x in ids and x != p["id"]), None))
            elif at := next((x for x in p.get("stood", []) if x in ids), None):
                p["after"], p["stood"] = at, p["stood"][p["stood"].index(at) + 1:]
                if not p["stood"]:
                    del p["stood"]
        for sc in scenes:
            old, sid = before.get(sc["id"]), sc["id"]
            if lost := {s["id"] for s in (old or {}).get("shots") or []} - {s["id"] for s in sc["shots"]}:
                at = cut.sound_times(seen_as(was, stood), old, old["shots"]) if (
                    stood := next((x for x, _ in every(was) if x["id"] == c["id"] and _has(x, sid)), None)) else {}
                off, row = [p for p in c["pieces"] if p["shot"] in lost], line(c, sid)
                cut.let_go(c, off, at)
                c["gone"] += off
                store(c, sid, row)
            fill(c, sc)
        order = {sc["id"]: i for i, sc in enumerate(scenes)}
        c["pieces"].sort(key=lambda p: order[p["scene"]])
        _tidy(c)
    play(data)


def _tidy(c: dict) -> None:
    """What a cut lists by scene stands in one order, whatever went and came back in between: a scene's own keep theirs."""
    c["arranged"] = sorted(set(c["arranged"]))
    c["sounds"].sort(key=lambda x: x["id"].split("/")[0])
    c["left_out"].sort(key=lambda p: (p["scene"], len(p["id"]), p["id"]))  # where one stands is `after`


# --------------------------------------------------------------------------- a ledger from before
def _old(sc: dict) -> bool:
    return any(k in sc for k in HOMES) or any("trim" in t or t.get("verdict") in WAS for jb in sc["jobs"] for t in jb["takes"])


def _take_in(c: dict, sc: dict) -> None:
    """The part of a cut that a scene, its runs and their takes held themselves, put into the cut."""
    from . import cut
    sid, known = sc["id"], {short(sc["id"], s["id"]): s["id"] for s in sc["shots"]}
    order, off = ([x for x in sc.get(k) or [] if isinstance(x, str)] for k in ("cut_order", "cut_off"))
    fill(c, sc)

    def named(x: str) -> str:
        return known.get(short(sid, x), f"{sid}_{short(sid, x)}")

    picked = {}  # {shot: the takes it was given, one a run, the newest run's last}
    for jb in rehearsals.runs(sc):
        t = max((x for x in jb["takes"] if x.get("verdict") == WAS[0]), key=lambda x: x.get("n") or 0, default=None)
        if t and not jb.get("shots"):
            c["left_out"] = [p for p in c["left_out"] if p["shot"] or str(p["take"]).rpartition("/")[0] != jb["id"]]
            add(c, sid, None, [ref(jb, t)])
        for s in (jb.get("shots") or []) if t else ():
            if cut.shows(sc, t, s):
                picked.setdefault(named(s), []).append(ref(jb, t))
    if order:
        c["arranged"] = [*(x for x in c["arranged"] if x != sid), sid]
        for p in line(c, sid):
            p["loose"] = True
    cut_to = [x for jb in sc["jobs"] for t in jb["takes"] if isinstance(t.get("trim"), dict) for x in t["trim"]]
    for shot in dict.fromkeys([named(x) for x in (*order, *off)] + list(picked) + [named(x) for x in cut_to]):  # some are in the plan's text alone, or removed
        if not pieces(c, sid, shot) and not left(c, sid, shot):
            add(c, sid, shot)
    age = {ref(jb, t): (i, t.get("n") or 0) for i, jb in enumerate(sc["jobs"]) for t in jb["takes"]}
    for shot, takes_ in picked.items():
        for p in (*pieces(c, sid, shot), *left(c, sid, shot)):
            for x in takes_:  # what comes back stands where it stood among those the piece was given: of a newer run, then of the run's newer take
                at = next((i for i, y in enumerate(p["takes"]) if age.get(y, (-1,)) > age[x]), len(p["takes"]))
                p["takes"].insert(at, x)
    for jb in sc["jobs"]:
        for t in jb["takes"]:
            trims = t.pop("trim", None)
            for shot, value in (trims.items() if isinstance(trims, dict) else ()):
                for p in (*pieces(c, sid, shot), *left(c, sid, shot)):
                    p["trims"][ref(jb, t)] = copy.deepcopy(value)
    if order:
        want = {named(x): i for i, x in reversed([*enumerate(order)])}
        row = sorted(line(c, sid), key=lambda p: want.get(p["shot"], len(order)))
        for p in row:
            if p["shot"] in want:
                p.pop("loose", None)
        store(c, sid, row)
        settle(c, sid, _planned(sc), sure=False)
    for p in [p for x in off for p in pieces(c, sid, x)]:
        leave_out(c, p)


def _lay_sounds(data: dict, c: dict, sc: dict, old: list[dict]) -> None:
    """A scene's sounds as the cut's, each starting when it did. One that was in step with a shot is under its piece again at the next change of the
    cut (cut.settle). Any other goes with the piece it plays under, or, where a plan's text may have shots the scene has not, stays at its time until
    then."""
    from . import cut
    sid, sure = sc["id"], not base.current(sc.get("plan"))
    have = {x["id"] for x in c["sounds"]}
    for x in old:
        held = x.pop("under", None)
        new = {**x, "id": f"{sid}/{x['id']}"}
        if new["id"] in have:
            continue
        c["sounds"].append(new)
        shot = held.get("shot") if isinstance(held, dict) and held.get("t") == x.get("at_s") else None
        p = next(iter([*pieces(c, sid, shot), *left(c, sid, shot)]), None) if isinstance(shot, str) else None
        if p:
            on = cut.playing(data, sc, p)
            starts = (cut.filmed(on[1]) or cut.to_film(sc, on[0], sc["shots"])).starts(sc) if on else {}
            at = {"piece": p["id"], "at_s": base.num(round(held["src_s"] - trim(p).get("in_s", starts.get(short(sid, shot)) or 0), 6))}
            new["held" if is_one(p, c["left_out"]) else "step"] = at
        elif sure:
            cut.hang(data, sc, sc["shots"], new, cut.at_s(x))


def readable(cuts_) -> bool:
    """Whether what a ledger holds as cuts can be read: hand-edited values that are not what they are called stop the ledger."""
    named = lambda xs: isinstance(xs, list) and all(isinstance(x, dict) and isinstance(x.get("id"), str) for x in xs)  # noqa: E731
    return named(cuts_) and len({c["id"] for c in cuts_}) == len(cuts_) and all(
        named(c.get(k, [])) for c in cuts_ for k in ("pieces", "left_out", "sounds")) and all(
        isinstance(c.get("arranged", []), list) and all(
            (p.get("take") is None or isinstance(p["take"], str)) and isinstance(p.get("trims", {}), dict)
            and isinstance(p.get("takes", []), list) and all(isinstance(x, str) for x in p.get("takes", [])) for k in ("pieces", "left_out") for p in c.get(k, []))
        for c in cuts_)


def _whole(c: dict) -> None:
    """Every key a reader counts on, in a cut that was edited by hand."""
    for k, v in new_cut().items():
        c.setdefault(k, v)
    for p in everything(c):
        p.setdefault("take", None)
        p.setdefault("takes", [p["take"]] if p["take"] else [])
        p.setdefault("trims", {})
        p.setdefault("scene", str(p.get("shot") or "").rpartition("_")[0])
        p.setdefault("shot", None)
    c["pieces_seq"] = max([c["pieces_seq"] or 0, *(int(m[1]) for p in everything(c) if (m := re.fullmatch(r"pc(\d+)", str(p["id"]))))])


def migrate(data: dict) -> list[str]:
    """The cut of a film was spread over its scenes (cut_order, cut_off, audio), the takes (verdict approved, trim) and the film (finish): from here
    on it is the film's first cut, which plays what played. A scene or a take that comes back from before (an undone removal) is taken in
    the same way. In memory, as every migration; twice is once. Returns the log lines."""
    said = []
    for film in data.get("films") or []:
        if not film.get("cuts"):
            said.append(film)
        for c in start(film)["cuts"]:
            _whole(c)
        if "finish" in film:
            in_use(film)["finished"] = film.pop("finish") or in_use(film)["finished"]
    for sc in data["scenes"]:
        if "cut" in sc:
            _whole(sc["cut"])
        _settle(data, sc)
        mine, film, audio = to_change(data, sc), film_of(data, sc), sc.get("audio") or []
        for c in film["cuts"] if film else [mine]:
            if c is mine and _old(sc):
                _take_in(c, sc)
            fill(c, sc)
        if not _old(sc):
            continue
        for jb in sc["jobs"]:
            for t in jb["takes"]:
                if t.get("verdict") in WAS:
                    t["verdict"] = USED
        if audio:
            sc["audio_seq"] = max([sc.get("audio_seq") or 0, *(int(m[1]) for x in audio if (m := re.fullmatch(r"a(\d+)", x["id"])))])
        for k in HOMES:
            sc.pop(k, None)
        play(data)  # how long each piece is
        _lay_sounds(data, mine, sc, audio)
    play(data)
    order = {sc["id"]: i for i, sc in enumerate(sorted(data["scenes"], key=lambda s: (s.get("order") or 0, s["id"])))}
    for c, _ in every(data):
        c["pieces"].sort(key=lambda p: order.get(p["scene"], len(order)))
        _tidy(c)
    return [f"migrate: the cut of film {f['id']} is a thing of its own: {len(in_use(f)['pieces'])} pieces, {len(in_use(f)['sounds'])} sounds"
            for f in said if any(sc.get("film") == f["id"] for sc in data["scenes"])]


# --------------------------------------------------------------------------- the history
BEFORE = "This is from before a film kept its cut as one thing, so it cannot be undone here. "


def before_cuts(change: dict) -> str | None:
    """Why a change of an old home of the cut, where nothing is any more, cannot be undone, and what to do instead; None: it can. When a sound
    starts can be put back (cut.undone)."""
    p = change["path"]
    if p[0] == "films":
        return BEFORE + "Finish the film again on Cut, or take that back there." if len(p) == 3 and p[2] == "finish" else None
    if p[0] != "scenes" or len(p) < 3 or _old_start(change):
        return None
    if p[2] in HOMES:
        return BEFORE + ("Change, add or remove the sound on Cut instead." if p[2] == "audio" else "Move the shot, leave it out or put it back on Cut instead.")
    if len(p) > 6 and p[4] == "takes" and p[6] == "trim":
        return BEFORE + "Trim the shot on Cut instead."
    if len(p) > 6 and p[4] == "takes" and p[6] == "verdict" and {change.get("before"), change.get("after")} & set(WAS):
        return BEFORE + "Use the version you want, or set this one aside, on Shoot instead."
    return None


def _old_start(change: dict) -> bool:
    """A change of when a sound starts, from before."""
    p = change["path"]
    return p[0] == "scenes" and p[2:3] == ["audio"] and p[4:] == ["at_s"]


def old_starts(changes: list[dict]) -> dict[str, float]:
    """{sound: when it started before} of what a save from before a film held its cut says."""
    return {f"{c['path'][1]}/{c['path'][3]}": c.get("before") for c in changes if _old_start(c)}


def born(log: list[dict], migrated: list[str]) -> float:
    """The number of the last change made before the world's films held their cuts; 0 when they always did. migrated: the lines of the migration
    this command did, which are not in the log yet."""
    said = "migrate: the cut of film "
    if any(x.startswith(said) for x in migrated):
        return float("inf")
    return next((i for i, e in enumerate(log) if str(e.get("event")).startswith(said)), 0)


def inside(path: list) -> list:
    """What of a change's path is inside a cut; [] when it is of something else."""
    return path[4:] if path[0] == "films" and path[2:3] == ["cuts"] else path[3:] if path[0] == "scenes" and path[2:3] == ["cut"] else []


def _comes_or_goes(c: dict) -> bool:
    """A scene, a shot, a run or a take that is new or removed, or a scene that went to another film."""
    p = c["path"]
    return p[0] == "scenes" and ((len(p) == 2 or len(p) == 4 and p[2] in ("shots", "jobs") or len(p) == 6 and p[4] == "takes") and ("before" in c) != ("after" in c)
                                 or p[2:] == ["film"])


def in_step(changes: list[dict]) -> bool:
    """Whether a save trimmed: the sounds under what it trimmed moved with it, and move back in the same way (cut.undone)."""
    return any(inside(c["path"])[2:3] == ["trims"] for c in changes)


def let_go_or_back(changes: list[dict]) -> set[str]:
    """The sounds whose piece left the cut, or came back, in a save, those that went from under one, and those that found theirs again (`step`)."""
    return {at[1] for c in changes if (at := inside(c["path"]))[:1] == ["sounds"] and (at[2:] in (["held"], ["step"]) or at[2:] == ["piece"] and "after" not in c)}


def free_then(data: dict, changes: list[dict], later: list[dict]) -> dict[tuple, float]:
    """{(the path of a sound): when it started} for those a save moved while they lay under no piece, and that lie under one now. later: the
    changes since, the oldest first."""
    out, under = {}, {tuple(c["path"][:-1]) for c in changes if inside(c["path"])[2:] in (["piece"], ["held"])}
    for c in changes:
        p, at = c["path"], inside(c["path"])
        if at[:1] == ["sounds"] and at[2:] == ["at_s"] and tuple(p[:-1]) not in under and "before" in c:
            row = next((x for x in (_at(data, p[:-3]) or {}).get("sounds") or [] if x["id"] == at[1]), {})
            hung = next((x for x in later if x["path"] == [*p[:-1], "piece"]), None)
            if row.get("piece") and hung and "before" not in hung:
                out[tuple(p[:-1])] = c["before"]
    return out


def aside(a: dict, b: dict, path: tuple) -> list[dict]:
    """Of what a cut keeps of what is not there, the one change that does not follow from what goes and comes: a take that left a piece kept there
    before and after, because it is a draft again or its job was archived. a, b: the cut before and after; path: its own."""
    def held(c: dict) -> dict[tuple, list]:
        boxes = [(("gone",), c.get("gone") or []), *((("away", x["id"], k), x[k]) for x in c.get("away") or [] for k in ("pieces", "left_out", "gone"))]
        return {(*at, p["id"]): p["takes"] for at, ps in boxes for p in ps}
    was, now = held(a), held(b)
    return [{"path": [*path, *at, "takes"], "before": xs, "after": now[at]} for at, xs in was.items() if at in now and now[at] != xs]


def to_undo(data: dict, changes: list[dict], saves: list[list[dict]] = ()) -> list[dict]:
    """The changes of a save that are put back as they are. What a cut does by itself is not among them, for keep does it again: what a piece plays
    follows from its takes, and its pieces and sounds from the scenes and shots that are there. A piece that was left out, or put back, is as it is
    now but for that. Where the pieces stand is worked out (_stand); when they cannot stand as they did, one entry says so ("changed", as
    added_before says it). saves: the changes of each save since, the oldest first."""
    follows, out, later = any(_comes_or_goes(c) for c in changes), [], [c for s in saves for c in s]
    free, step, moved = free_then(data, changes, later), in_step(changes), let_go_or_back(changes)
    kept, stand = ([], {}) if follows else (still_arranged(data, changes, later), _stand(data, changes, saves))
    if no := next((x for x in stand.values() if "changed" in x), None):
        return [no]
    for c in changes:
        p, at = c["path"], inside(c["path"])
        if _old_start(c) or follows and p[0] == "scenes" and p[2:] == ["cut"]:
            continue
        if at:
            path = p[:len(p) - len(at)]
            home = _at(data, path)
            if at[0] in ("gone", "away"):  # the takes of a piece kept aside: it is back since, or still there
                if box := None if follows or not home else _box(home, at[-2]):
                    out.append({**c, "path": [*path, *box, *at[-2:]]})
                continue
            row = next((x for x in (home or {}).get(at[0]) or [] if isinstance(x, dict) and x["id"] == at[1]), None) if len(at) > 2 else None
            if at[0] in ("pieces", "left_out"):
                if follows or at[2:] == ["take"] or tuple(path) in stand and (at[1:] == [ORDER] or at[2:] == ["after"]):
                    continue
                other = "left_out" if at[0] == "pieces" else "pieces"
                if len(at) > 2 and row is None and any(x["id"] == at[1] for x in (home or {}).get(other) or []):
                    c = {**c, "path": [*path, other, *at[1:]]}
                elif len(at) == 2 and home:
                    c = _moved_between(home, changes, c, other)
                    if at[0] == "left_out" and "before" in c and at[1] in (then := stand.get(tuple(path), {}).get("after", {})):
                        c = {**c, "before": {**c["before"], "after": then[at[1]]}}
            elif at == ["arranged"] and not follows:
                c = {**c, "before": [*(c.get("before") or []), *(sid for path_, sid in kept if path_ == path)]}
            elif tuple(p[:-1]) in free or step and at[0] == "sounds" and at[1] not in moved:
                continue
            elif follows and (at[0] != "sounds" or len(at) == 2 or row is None or any(
                    x["path"][:-1] == p[:-1] and row.get(x["path"][-1]) != x.get("after") for x in changes)):
                continue  # a sound that is no longer as the save left it stays
        out.append(c)
    for path, x in stand.items():
        aside = {p["id"]: p for p in _at(data, list(path))["left_out"]}
        out += [{"path": [*path, "left_out", i, "after"], "before": to, "after": aside[i].get("after")} for i, to in x["after"].items()
                if i in aside and aside[i].get("after") != to and not any(c["path"] == [*path, "left_out", i] for c in changes)]
        out.append({"path": [*path, "pieces", ORDER], "before": x["order"], "after": []})
    return out


def _box(c: dict, ident: str) -> list | None:
    """Where in a cut a piece is now, as a change's path says it."""
    boxes = [([k], c[k]) for k in ("pieces", "left_out", "gone")] + [(["away", x["id"], k], x[k]) for x in c["away"] for k in ("pieces", "left_out", "gone")]
    return next((at for at, ps in boxes if any(p["id"] == ident for p in ps)), None)


def _moved_between(home: dict, changes: list[dict], c: dict, other: str) -> dict:
    """A change that took a piece out of what plays, or put it back there: the piece is what it is now, and only that is undone."""
    pair = next((x for x in changes if x["path"] == [*c["path"][:-2], other, c["path"][-1]]), None)
    if not pair or ("before" in c) == ("before" in pair) or ("after" in c) == ("after" in pair):
        return c
    bare = lambda p: {k: v for k, v in p.items() if k not in ("after", "take")}  # noqa: E731
    gone, came = (c, pair) if "before" in c else (pair, c)
    row = next((p for k in ("pieces", "left_out") for p in home[k] if p["id"] == c["path"][-1]), None)
    if row is None or bare(gone["before"]) != bare(came["after"]):
        return c
    return {**c, "before": {k: v for k, v in row.items() if k != "after"}} if c is gone else {**c, "after": row}


def _before(c: dict | None, path: list, changes: list[dict]) -> dict | None:
    """The cut at path as it was before a save, of what it was after it: its pieces and those left out. None: there was none."""
    for x in changes:
        if x["path"] == path[:len(x["path"])]:  # the cut, or what it is in, came or went whole
            then = x.get("before")
            for k in path[len(x["path"]):]:
                then = then.get(k) if isinstance(then, dict) else next((e for e in then or [] if e.get("id") == k), None)
            return {**new_cut(), **then} if then else None
    if c is None:
        return None
    out = {**new_cut(), "pieces": [*c["pieces"]], "left_out": [*c["left_out"]]}
    mine = [(x, at) for x in changes if (at := inside(x["path"]))[:1] in (["pieces"], ["left_out"]) and x["path"][:len(path)] == path]
    for x, at in mine:
        if len(at) == 2 and at[1] != ORDER and "before" not in x:
            out[at[0]] = [p for p in out[at[0]] if p["id"] != at[1]]
    for x, at in mine:  # as changes.diff tells them: by their old places, the first ones first, and the order at the end
        box = out[at[0]]
        if at[1:] == [ORDER]:
            box.sort(key=lambda p: x["before"].index(p["id"]) if p["id"] in x["before"] else len(box))
        elif len(at) == 2 and "after" not in x and not any(p["id"] == at[1] for p in box):
            box.insert(x.get("at", len(box)), x["before"])
        elif at[2:] == ["after"]:
            out[at[0]] = [{**p, "after": x.get("before")} if p["id"] == at[1] else p for p in box]
    there = {p["id"] for k in ("pieces", "left_out") for p in out[k]}
    out["gone"] = [p for p in c["gone"] if p["id"] not in there]  # one that was left out may stand behind one of these
    for sid in dict.fromkeys(p["scene"] for k in ("pieces", "left_out") for p in c[k] if p["id"] not in there):  # or behind one that came with the save
        row = line(c, sid)
        out["gone"] += [{**p, "after": row[i - 1]["id"] if i else None, "came": True} for i, p in enumerate(row)
                        if p["id"] not in there and not is_one(p, c["gone"])]
    return out


def _stand(data: dict, changes: list[dict], saves: list[list[dict]]) -> dict[tuple, dict]:
    """{the path of a cut: {"order": its pieces, "after": {a piece left out: the one it stands behind}}} for each cut a save changed the pieces of, as
    they stand once it is undone. Every piece stands where it stood before the save, one that came since behind the one it follows, and one that was
    left out or put back where it is now. {"changed": path, "by": which changes did it} where that would be an order nobody gave: the save moved pieces of
    a scene, or took one out for good, and they were moved again since. An order that followed the plan is keep's to make."""
    planned, out = {c["path"][1] for c in changes if c["path"][0] == "scenes" and c["path"][2:3] == ["shots"]}, {}
    for path in {tuple(c["path"][:len(c["path"]) - len(at)]) for c in changes if (at := inside(c["path"]))[:1] in (["pieces"], ["left_out"])}:
        home, path = _at(data, list(path)), list(path)
        then, states = home and {**home}, []
        for s in reversed(saves):
            now, then = then, _before(then, path, s)
            states.append((now, s, then))
        if then and (own := next((c["after"] for c in changes if c["path"] == [*path, "pieces", ORDER]), None)):  # also when an edit by hand moved them since
            then["pieces"] = sorted(then["pieces"], key=lambda p: own.index(p["id"]) if p["id"] in own else len(own))
        was = then and _before(then, path, changes)
        if not home or not then or not was:
            continue
        order, after, gone = [], {}, {p["id"] for p in home["gone"]}
        aside = {p["id"] for k in ("left_out", "gone") for p in home[k]} | {p["id"] for p in was["left_out"]}
        aside -= {p["id"] for p in was["pieces"]} & {p["id"] for p in then["left_out"]}
        for sid in dict.fromkeys(p["scene"] for x in (home, was) for k in ("pieces", "left_out", "gone") for p in x[k]):
            w, t, n = ([p["id"] for p in line(x, sid) if not p.get("came")] for x in (was, then, home))
            both = lambda a, b: [x for x in a if x in b and x not in gone]  # noqa: E731
            turned, new = both(w, t) != both(t, w), [x for x in w if x not in t and x not in n]
            row = [x for x in n if x in w or x not in t]
            if sid not in planned:
                if (turned or new) and (turned and not both(t, n) or both(t, n) != both(n, t)):
                    out[tuple(path)] = {"changed": [*path, "pieces", ORDER], "by": _moves(states, sid, {*w, *t})}
                    break
                if turned or new:
                    now, row = row, [x for x in w if x in n or x in new]
                    for i, x in enumerate(now):
                        if x not in row:
                            row.insert(row.index(now[i - 1]) + 1 if i else 0, x)
            order += [x for x in row if x not in aside]
            after |= {x: row[i - 1] if i else None for i, x in enumerate(row) if x in aside}
            if sid not in planned and both(t, n) == both(n, t):  # as it was told then, also behind the piece of a removed shot
                after |= {p["id"]: p["after"] for p in left(was, sid) if p["id"] in after and p.get("after") in {None, *row}}
        else:
            out[tuple(path)] = {"order": order, "after": after}
    return out


def _moves(states: list[tuple], sid: str, ids: set[str]):
    """Which later changes moved these pieces of a scene, or took all of it out: those of the saves that did. Where the plan's order moved them, a save
    that made that order the director's own stands in the way first. states: [(the cut after a save, the save's changes, the cut before it)], the newest first."""
    its = lambda c: [p["id"] for p in line(c, sid) if p["id"] in ids and not is_one(p, c["gone"])]  # noqa: E731
    did, own = [], []
    for now, s, was in states:
        a, b = (its(c) if c else [] for c in (was, now))
        if now and was and (bool(a) != bool(b) or [x for x in a if x in b] != [x for x in b if x in a]):
            did += [*s, *(own if not did and any(c["path"][:3] == ["scenes", sid, "shots"] for c in s) else [])]
        elif any(inside(c["path"]) == ["arranged"] and (sid in (c.get("before") or [])) != (sid in (c.get("after") or [])) for c in s):
            own += s
    return lambda c: is_one(c, did)


def _reorders(change: dict, ids: set[str]) -> bool:
    """Whether a change of a list's order is one of these in it."""
    a, b = ([i for i in change.get(k) or [] if i in ids and i in (change.get(o) or [])] for k, o in (("before", "after"), ("after", "before")))
    return change["path"][-1] == ORDER and a != b


def still_arranged(data: dict, changes: list[dict], later: list[dict]) -> list[tuple[list, str]]:
    """[(the path of a cut, scene)] of the scenes a save was the first to arrange, and that were changed since: their order stays the director's
    when that save is undone (cut.undone looks whether it is the plan's again)."""
    out = []
    for c in changes:
        at, path = inside(c["path"]), c["path"][:-1]
        home = _at(data, path) if at == ["arranged"] else None
        for sid in set(c.get("after") or []) - set(c.get("before") or []) if home else ():
            mine = {p["id"] for p in everything(home) if p["scene"] == sid}
            if any((i := inside(x["path"])) and x["path"][:len(path)] == path and len(i) == 2 and (
                    i[0] == "pieces" and _reorders(x, mine) or i[0] in ("pieces", "left_out") and i[1] in mine) for x in later):
                out.append((path, sid))
    return out


def instead(path: list) -> str:
    """What to do on the page when no Undo leads back to what stood at a path."""
    at = inside(path)
    if len(path) == 2:
        return "Remove it, or change it, on its page instead."
    if not at:
        return "Choose, name or remove the cut on Cut instead." if path[0] == "films" and path[2:3] in (["cuts"], ["cut"]) else "Change it on its page instead."
    if at[0] == "sounds":
        return "Change, add or remove the sound on Cut instead."
    if at[2:3] == ["trims"]:
        return "Trim the shot on Cut instead."
    return "Put the shot back on Cut instead." if at[0] == "left_out" and len(at) == 2 else "Move the shot, leave it out or put it back on Cut instead."


def part(data: dict, sc: dict) -> tuple:
    """What a scene plays and sounds in the cut in use, to compare: without the ids of its pieces."""
    from . import cut
    c, sid = of(data, sc), sc["id"]
    at = cut.sound_times(data, sc, sc["shots"])
    return ([(short(sid, p["shot"]) if p["shot"] else None, p["takes"], p["trims"], heard_as(p), is_one(p, c["left_out"])) for p in (*line(c, sid), *(
        p for p in c["left_out"] if p["scene"] == sid and not p["shot"])) if not is_one(p, c["gone"])],
        sid in c["arranged"], [({k: v for k, v in x.items() if k not in ("piece", "held", "step", "at_s")}, round(at[x["id"]], 3)) for x in sounds(data, sc)])


def added_before(data: dict, changes: list[dict], later: list[dict], migrate_) -> list[dict]:
    """A save from before that added a scene or a film, told as those are held now, so that it can be seen whether they are still as it left them.
    One whose cut was changed since stays as it was told, or says by which change (its path). migrate_: the world's whole migration."""
    new = [c for c in changes if c["path"][0] in ("films", "scenes") and len(c["path"]) == 2 and "before" not in c]
    if not new:
        return changes
    then, out = copy.deepcopy(data), []
    for c in new:
        kind, ident = c["path"]
        then[kind] = [copy.deepcopy(c["after"]) if x["id"] == ident else x for x in then[kind]]
        for home, _ in every(then):
            if kind == "scenes":
                _park(home, ident, False)
                home["away"] = [x for x in home["away"] if x["id"] != ident]
    migrate_(then)
    find = lambda d, path: next((x for x in d[path[0]] if x["id"] == path[1]), None)  # noqa: E731
    for c in changes:
        if any(c is x for x in new) and (now := find(data, c["path"])):
            was, film = find(then, c["path"]), c["path"][0] == "films"
            own = [sc["id"] for sc in then["scenes"] if sc.get("film") == was["id"]] if film else [was["id"]]
            same = all((x := find(data, ["scenes", i])) and part(data, x) == part(then, find(then, ["scenes", i])) for i in own)
            if film and same and len(now["cuts"]) == 1 and all(now["cuts"][0][k] == was["cuts"][0][k] for k in ("name", "note", "finished")):
                c = {**c, "after": {**was, "cuts": now["cuts"], "cut": now["cut"]}}
            elif not film and same:
                c = {**c, "after": was}
            elif not film:
                ids = {p["id"] for x, _ in every(data) for p in everything(x) if p["scene"] == was["id"]}
                path = next((x["path"] for x in later if (at := inside(x["path"])) and (
                    at[1:] and (at[1] in ids or at[1].split("/")[0] == was["id"]) or at[0] == "pieces" and _reorders(x, ids))), None)
                if path:
                    c = {**c, "changed": path}
        out.append(c)
    return out


def forget(data: dict, changes: list[dict]) -> None:
    """A scene or a shot that an Undo takes away again leaves nothing behind in the cuts when nothing was done to its pieces there."""
    new = {c["path"][-1] for c in changes if _comes_or_goes(c) and "before" not in c}
    bare = lambda ps: not any(p["takes"] or p["trims"] or p.get("mix") for p in ps)  # noqa: E731
    for c, _ in every(data):
        held = {(x.get("held") or {}).get("piece") for x in c["sounds"]}
        c["gone"] = [p for p in c["gone"] if p["shot"] not in new or not bare([p]) or p["id"] in held or p["scene"] in c["arranged"]]
        c["away"] = [x for x in c["away"] if x["id"] not in new or x["arranged"] or x["sounds"] or x["left_out"] or not bare(x["pieces"])]


def _at(data: dict, path: list) -> dict | None:
    """The cut a path names."""
    if path[0] == "films":
        film = next((f for f in data.get("films") or [] if f["id"] == path[1]), {})
        return next((c for c in film.get("cuts") or [] if c["id"] == path[3]), None)
    return next((sc.get("cut") for sc in data["scenes"] if sc["id"] == path[1]), None)


def half(data: dict, changes: list[dict]) -> list | None:
    """The path of a trim that these changes, put back beside later ones, left saying nothing that can play."""
    for c in changes:
        at = inside(c["path"])
        if at[2:3] == ["trims"] and len(at) > 3 and (home := _at(data, c["path"][:len(c["path"]) - len(at)])):
            tr = next((p["trims"].get(at[3]) for p in everything(home) if p["id"] == at[1]), None)
            if tr is not None and not _sound(tr):
                return c["path"][:len(c["path"]) - len(at) + 4]
    return None


def items_changed(data: dict, c: dict) -> dict[str, int]:
    """The thread keys a change of a piece or a sound shows on, {key: how much of the change's path names it}: the film, its cut, the scene
    and its cut, the sound, and the takes a piece played and plays now."""
    p = c["path"]
    fid, cid, what, ident = p[1], p[3], p[4], p[5]
    out = {"project": 0, f"film:{fid}": 2, f"cut:{fid}/{cid}": 4}
    here = next((x for f in data.get("films") or [] if f["id"] == fid for x in f["cuts"] if x["id"] == cid), new_cut())
    if what == "sounds" and "/" in ident:
        sid, _, name = ident.partition("/")
        return {**out, f"scene:{sid}": 0, f"timeline:{sid}": 0, f"audio:{sid}/{name}": 6}
    row = next((x for x in (c.get("after"), c.get("before"), *here["pieces"], *here["left_out"]) if isinstance(x, dict) and x.get("id") == ident), None)
    if row and (len(p) > 6 or what == "left_out" or row.get("take")):  # a piece that came with its shot, or went with it, is the shot's change
        out |= {f"scene:{row['scene']}": 0, f"timeline:{row['scene']}": 0}
        if row.get("shot"):
            out[f"shot:{row['shot']}"] = 0
    for x in (c.get("before"), c.get("after")) if p[6:] == ["take"] else ():
        if x:
            out |= {f"job:{x.rpartition('/')[0]}": 0, f"take:{x}": 0}
    return out


def change_row(data: dict, c: dict) -> dict | None:
    """A change of a cut's own values or of its pieces as {field, before, after} in the page's words; None: it says nothing the others do not."""
    p, was, now = c["path"], c.get("before"), c.get("after")
    side = lambda word: tuple(word(x) for x in (was, now))  # noqa: E731
    here = next((x for f in data.get("films") or [] if f["id"] == p[1] for x in f["cuts"] if x["id"] == p[3]), None)
    name = called(here or (was if isinstance(was, dict) else now if isinstance(now, dict) else None) or {"id": p[3]})
    if len(p) == 4:
        field, sides = "Cut", side(lambda x: called(x) if isinstance(x, dict) else "")
    elif len(p) == 5 and p[4] in ("name", "note", "finished"):
        field, sides = f"{name}, {p[4]}", side(lambda x: str((x or {}).get("state") or "") if p[4] == "finished" else str(x or ""))
    elif p[4] in ("pieces", "left_out") and len(p) > 5:
        rows = {x["id"]: x for x in (*(here or new_cut())["pieces"], *(here or new_cut())["left_out"])}
        row = next((x for x in (was, now) if isinstance(x, dict) and "shot" in x), None) or rows.get(p[5]) or {}
        shot = short(row.get("scene") or "", row.get("shot")) if row.get("shot") else "a take that names no shots"
        field = f"{shot} in {name}"
        if p[5] == "(order)":
            order = side(lambda ids: ", ".join(short(rows[i]["scene"], rows[i]["shot"]) for i in ids or [] if i in rows and rows[i]["shot"]))
            field, sides = f"{name}, order", order
        elif len(p) == 6:
            sides = side(lambda x: "" if not x else "left out" if p[4] == "left_out" and x.get("shot") else x.get("take") or "")
        elif p[6] == "take":
            sides = side(lambda x: x or "")
        elif p[6] == "trims" and len(p) == 8:
            field, sides = f"{field}, plays of {p[7]}", side(lambda x: f"{x.get('in_s')} s to {x.get('out_s')} s" if isinstance(x, dict) else "its planned part")
        elif p[6] == "trims" and p[8] in TRIM:
            field = f"{field}, {dict(zip(TRIM, ('starts at', 'ends at', 'sound before', 'sound after')))[p[8]]}"
            sides = side(lambda x: "" if x is None else f"{x} s")
        elif p[6] == "mix":
            field += ", its own sound" if len(p) == 7 else f", its own sound, {MIX_WORDS.get(p[7], p[7])}"
            sides = side(lambda x: (mix.said(x) + (f", {x['gain_db']:g} dB" if x.get("gain_db") else "")).removeprefix(", ") if isinstance(x, dict)
                         else "as its version has it" if x is None else "yes" if x is True else f"{x} {'dB' if p[7:] == ['gain_db'] else 's'}")
        else:
            return None
    else:
        return None
    return None if sides[0] == sides[1] else {"field": field, "before": sides[0], "after": sides[1]}
