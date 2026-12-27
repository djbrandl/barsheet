"""The cuts of a film as the ledger stores them. A film holds `cuts` and the id of the one in use (`cut`); a cut holds its pieces in
order and its sounds. What plays of them, and when, is core/cut.py's answer: nothing here reads a time.

A piece is one shot and the take that plays for it: {id, scene, shot, take: "<run>/<n>" or None}, with in_s and out_s, lead_s and tail_s once
the director trimmed it, and `trims`: what it had with other takes, for when one of them plays again. `scene` is the stretch of the film it
lies in. A shot that was left out has no piece: what it had is kept in `left_out`, which also holds the pick of a run that names no shots
(shot None: nothing of it can play). `arranged` names the scenes whose order is the director's; the others have their plan's.
A sound's id is "<scene>/<aNN>". With `piece` its at_s is from that piece's start and it goes where the piece goes; without, from the start of its
scene's stretch. `held`: the piece it lay under when that one left the cut.

A scene in no film (a hand edit) has a cut of its own, in itself."""
from __future__ import annotations

import copy
import re

from . import base, rehearsals

USED = "used"  # a take's verdict once the director used it in a cut; whether it plays now is what the pieces say
WAS = ("approved", "superseded")  # how a ledger of before this said that a take plays, or did
TRIM = ("in_s", "out_s", "lead_s", "tail_s")
HOMES = ("cut_order", "cut_off", "audio")  # where a scene held its part of the cut before


# --------------------------------------------------------------------------- the cut a scene plays in
def new_cut(n: int = 1, **more) -> dict:
    return {"id": f"cut{n}", "name": "", "note": "", "date": None, "by": None, "finished": None, "pieces": [], "left_out": [], "arranged": [],
            "sounds": [], "pieces_seq": 0, **more}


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


def add(c: dict, sid: str, shot: str | None, after: dict | None = None, take: str | None = None) -> dict:
    """A new piece behind `after`, else before the scene's first; with no shot, the kept pick of a run that names none."""
    c["pieces_seq"] = (c.get("pieces_seq") or 0) + 1
    p = {"id": f"pc{c['pieces_seq']}", "scene": sid, "shot": shot, "take": take}
    if not shot:
        c["left_out"].append(p)
        return p
    first = next((i for i, x in enumerate(c["pieces"]) if x["scene"] == sid), len(c["pieces"]))
    c["pieces"].insert(first if after is None else next(i for i, x in enumerate(c["pieces"]) if x is after) + 1, p)
    return p


def leave_out(c: dict, p: dict) -> None:
    """Out of what plays. A shot's only piece is kept aside with its take, its trim and its place; one of several just goes."""
    mine = pieces(c, p["scene"])
    i = next(k for k, x in enumerate(mine) if x is p)
    c["pieces"] = [x for x in c["pieces"] if x is not p]
    if not pieces(c, p["scene"], p["shot"]):
        p["after"] = mine[i - 1]["id"] if i else None
        c["left_out"].append(p)


def put_back(c: dict, p: dict, plan: list[str] = ()) -> None:
    """A shot that was left out, behind the piece it followed; behind the shot before it in the plan when that one is gone."""
    after, at = p.pop("after", None), None
    c["left_out"] = [x for x in c["left_out"] if x is not p]
    aside = {x["id"]: x for x in c["left_out"]}
    while after in aside:  # that one is left out too: what it followed
        after = aside[after].get("after")
    if after:
        at = next((x for x in c["pieces"] if x["id"] == after), None)
    if at is None and after:
        names = [short(p["scene"], x) for x in plan]
        me = short(p["scene"], p["shot"])
        for x in names[:names.index(me)] if me in names else ():
            at = next(iter(pieces(c, p["scene"], x)[::-1]), at)
    i = next((k for k, x in enumerate(c["pieces"]) if x["scene"] == p["scene"]), len(c["pieces"])) if at is None else c["pieces"].index(at) + 1
    c["pieces"].insert(i, p)


def trim(p: dict) -> dict:
    return {k: p[k] for k in TRIM if k in p}


def set_trim(p: dict, new: dict | None) -> bool:
    was = trim(p)
    for k in TRIM:
        p.pop(k, None)
    p.update(new or {})
    return was != trim(p)


def point(p: dict, ref: str | None) -> None:
    """The piece plays this take from now on. The trim it had with the one before is kept for when that one plays again."""
    if p.get("take") == ref:
        return
    kept = dict(p.pop("trims", None) or {})
    if p.get("take") and trim(p):
        kept[p["take"]] = trim(p)
    p["take"] = ref
    set_trim(p, kept.pop(ref, None))
    if kept:
        p["trims"] = kept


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


def _bring(c: dict, to: dict, sid: str, new: str, shots: dict[str, str] | None = None) -> None:
    """A scene's part of a cut into another cut, or beside it: the order, what is left out and the sounds. shots: {id: the copy's id} for a copy
    of the scene, whose runs have no takes yet."""
    ids = {p["id"]: None for key in ("pieces", "left_out") for p in c[key] if p["scene"] == sid and (p["shot"] or shots is None)}
    for i in ids:
        to["pieces_seq"] = (to.get("pieces_seq") or 0) + 1
        ids[i] = f"pc{to['pieces_seq']}"
    for key in ("pieces", "left_out"):
        for p in [x for x in c[key] if x["id"] in ids]:
            y = {**copy.deepcopy(p), "id": ids[p["id"]], "scene": new}
            if "after" in y:
                y["after"] = ids.get(y["after"])
            if shots is not None:
                y = {k: v for k, v in y.items() if k not in (*TRIM, "trims")}
                y.update(shot=shots.get(p["shot"], f"{new}_{short(sid, p['shot'])}"), take=None)
            to[key].append(y)
    if sid in c["arranged"]:
        to["arranged"].append(new)
    for x in [x for x in c["sounds"] if x["id"].split("/")[0] == sid]:
        y = {**copy.deepcopy(x), "id": f"{new}/{sound_name(x)}"}
        if y.get("piece"):
            y["piece"] = ids[y["piece"]]
        if (y.get("held") or {}).get("piece") in ids:
            y["held"]["piece"] = ids[y["held"]["piece"]]
        else:
            y.pop("held", None)
        to["sounds"].append(y)


def _has(c: dict, sid: str) -> bool:
    return any(p["scene"] == sid for p in (*c["pieces"], *c["left_out"])) or any(x["id"].split("/")[0] == sid for x in c["sounds"])


def copy_scene(data: dict, sc: dict, new: dict, shots: dict[str, str]) -> None:
    """The copy of a scene beside it, in every cut of the film."""
    own = new.pop("cut", None)  # of a scene in no film
    for c in [own] if own else (film_of(data, sc) or {}).get("cuts") or []:
        _bring(c, c if not own else new.setdefault("cut", new_cut()), sc["id"], new["id"], shots)


def fork(film: dict, new: dict, scenes: list[tuple[str, str, dict[str, str]]]) -> None:
    """The cuts of a film's variant: those of its parent, with no takes yet. scenes: (id, the copy's id, {shot: its copy's id})."""
    new["cuts"] = [new_cut(**{k: c.get(k) for k in ("id", "name", "note", "date", "by")}) for c in film.get("cuts") or []]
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
    """A piece for every shot of the scene that has none and was not left out, behind the piece of the shot before it; and the pieces of a
    scene the director did not arrange in their plan's order."""
    sid, plan, before = sc["id"], _planned(sc), None
    have = {short(sid, p["shot"]) for p in (*pieces(c, sid), *left(c, sid))}
    for shot in plan:
        if short(sid, shot) not in have:
            add(c, sid, shot, before)
        before = next(iter(pieces(c, sid, shot)[::-1]), before)
    if sid not in c["arranged"]:
        place = {short(sid, x): i for i, x in enumerate(plan)}
        mine = iter(sorted(pieces(c, sid), key=lambda p: place.get(short(sid, p["shot"]), len(place))))
        c["pieces"] = [next(mine) if p["scene"] == sid else p for p in c["pieces"]]


def _settle(data: dict, sc: dict) -> None:
    """A scene that came to another film, or to none, takes its part of the cut it was in along."""
    film = film_of(data, sc)
    homes = start(film)["cuts"] if film else [sc.setdefault("cut", new_cut())]
    if film and "cut" in sc:
        source = sc.pop("cut")
    elif any(_has(c, sc["id"]) for c in homes):
        return
    else:
        source = next((in_use(f) for f in data.get("films") or [] if f is not film and _has(in_use(f), sc["id"])), None)
    for c in homes if source else ():
        if not _has(c, sc["id"]):
            _bring(source, c, sc["id"], sc["id"])


def keep(data: dict, was: dict | None = None) -> None:
    """What a save makes sure of, in every cut: each shot has its piece, and what is gone (a scene, a shot, a take) takes its pieces and
    its sounds along or leaves them without a take. was: the ledger before the save."""
    from . import cut  # it reads what is stored here
    for film in data.get("films") or []:
        start(film)
    before = {sc["id"]: sc for sc in (was or {}).get("scenes") or []}
    for sc in data["scenes"]:
        _settle(data, sc)
    there = {ref(jb, t) for sc in data["scenes"] for jb in sc["jobs"] for t in jb["takes"]}
    for c, scenes in every(data):
        ids = {sc["id"] for sc in scenes}
        for key in ("pieces", "left_out"):
            if any(p["scene"] not in ids for p in c[key]):
                c[key] = [p for p in c[key] if p["scene"] in ids]
        c["arranged"] = [x for x in c["arranged"] if x in ids]
        if any(x["id"].split("/")[0] not in ids for x in c["sounds"]):
            c["sounds"] = [x for x in c["sounds"] if x["id"].split("/")[0] in ids]
        for p in (*c["pieces"], *c["left_out"]):
            if p["take"] and p["take"] not in there:
                p["take"] = None
                set_trim(p, None)
            if gone := [k for k in p.get("trims") or {} if k not in there]:
                p["trims"] = {k: v for k, v in p["trims"].items() if k not in gone}
                if not p["trims"]:
                    del p["trims"]
        c["left_out"] = [p for p in c["left_out"] if p["shot"] or p["take"]]
        for sc in scenes:
            old = before.get(sc["id"])
            if lost := {s["id"] for s in (old or {}).get("shots") or []} - {s["id"] for s in sc["shots"]}:
                at = cut.sound_times(seen_as(was, stood), old, old["shots"]) if (
                    stood := next((x for x, _ in every(was) if x["id"] == c["id"] and _has(x, sc["id"])), None)) else {}
                off = [p for p in c["pieces"] if p["shot"] in lost]
                cut.let_go(c, off, at)
                c["pieces"] = [p for p in c["pieces"] if p["shot"] not in lost]
                c["left_out"] = [p for p in c["left_out"] if p["shot"] not in lost]
            fill(c, sc)
        order = {sc["id"]: i for i, sc in enumerate(scenes)}
        c["pieces"].sort(key=lambda p: order[p["scene"]])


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

    picked = {}  # {shot: the take that plays}; the newest run that has one that shows it
    for jb in rehearsals.runs(sc):
        t = max((x for x in jb["takes"] if x.get("verdict") == WAS[0]), key=lambda x: x.get("n") or 0, default=None)
        if t and not jb.get("shots"):
            c["left_out"] = [p for p in c["left_out"] if p["shot"] or str(p["take"]).rpartition("/")[0] != jb["id"]]
            add(c, sid, None, take=ref(jb, t))
        for s in (jb.get("shots") or []) if t else ():
            if cut.shows(sc, t, s):
                picked[named(s)] = ref(jb, t)
    for shot in dict.fromkeys([named(x) for x in (*order, *off)] + list(picked)):  # some are in the plan's text alone
        if not pieces(c, sid, shot) and not left(c, sid, shot):
            add(c, sid, shot, next(iter(pieces(c, sid)[::-1]), None))
    for shot, take in picked.items():
        for p in (*pieces(c, sid, shot), *left(c, sid, shot)):
            if not p["take"]:
                p["take"] = take
    for jb in sc["jobs"]:
        for t in jb["takes"]:
            trims = t.pop("trim", None)
            for shot, value in (trims.items() if isinstance(trims, dict) else ()):
                for p in (*pieces(c, sid, shot), *left(c, sid, shot)):
                    if p["take"] == ref(jb, t):
                        set_trim(p, value)
                    else:
                        p.setdefault("trims", {})[ref(jb, t)] = value
    if order:
        plan = _planned(sc)
        want = [named(x) for x in dict.fromkeys(order)]
        for i, shot in enumerate(plan):
            if shot not in want:
                want.insert(want.index(plan[i - 1]) + 1 if i else 0, shot)
        place = {x: i for i, x in enumerate(want)}
        mine = iter(sorted(pieces(c, sid), key=lambda p: place.get(p["shot"], len(place))))
        c["pieces"] = [next(mine) if p["scene"] == sid else p for p in c["pieces"]]
        c["arranged"] = [*(x for x in c["arranged"] if x != sid), sid]
    for p in [p for x in off for p in pieces(c, sid, x)]:
        leave_out(c, p)


def _lay_sounds(data: dict, c: dict, sc: dict, old: list[dict]) -> None:
    """A scene's sounds as the cut's. One under a piece whose place is sure is that piece's from now on; the time of one whose place the plan's
    text may still move stays its scene's, which is the same moment."""
    from . import cut
    rows = [r for r in cut.arranged(data, sc, sc["shots"]) if cut.range_of(r)]
    ends = sorted(r for s in sc["shots"] if (r := cut.range_of(s)))
    sure = len(ends) == len(sc["shots"]) == len({short(sc["id"], p["shot"]) for p in (*pieces(c, sc["id"]), *left(c, sc["id"]))}) \
        and all(abs(a[1] - b[0]) < 1e-6 for a, b in zip(ends, ends[1:]))  # no shot of the plan's text stands between them
    have = {x["id"] for x in c["sounds"]}
    for x in old:
        held = x.pop("under", None)
        new = {**x, "id": f"{sc['id']}/{x['id']}"}
        if new["id"] in have:
            continue
        c["sounds"].append(new)
        if not sure:
            continue
        t = cut.at_s(x)
        shot = held.get("shot") if isinstance(held, dict) and held.get("t") == x.get("at_s") else None
        if row := next((r for r in rows if r["id"] == shot), None):  # its moment is trimmed off: it is in step with the shot
            new["piece"], new["at_s"] = row["piece"]["id"], base.num(round(t - row["range_s"][0], 6))
        elif shot and (p := next(iter(left(c, sc["id"], shot)), None)):
            new["held"] = {"piece": p["id"], "at_s": base.num(round(held["src_s"] - cut.begins(data, sc, sc["shots"], p), 6))}
        else:
            cut.hang(data, sc, sc["shots"], new, t)


def readable(cuts_) -> bool:
    """Whether what a ledger holds as cuts can be read: hand-edited values that are not what they are called stop the ledger."""
    named = lambda xs: isinstance(xs, list) and all(isinstance(x, dict) and isinstance(x.get("id"), str) for x in xs)  # noqa: E731
    return named(cuts_) and len({c["id"] for c in cuts_}) == len(cuts_) and all(
        named(c.get(k, [])) for c in cuts_ for k in ("pieces", "left_out", "sounds")) and all(
        isinstance(c.get("arranged", []), list) and all(p.get("take") is None or isinstance(p["take"], str) for k in ("pieces", "left_out") for p in c.get(k, []))
        for c in cuts_)


def _whole(c: dict) -> None:
    """Every key a reader counts on, in a cut that was edited by hand."""
    for k, v in new_cut().items():
        c.setdefault(k, v)
    for p in (*c["pieces"], *c["left_out"]):
        p.setdefault("take", None)
        p.setdefault("scene", str(p.get("shot") or "").rpartition("_")[0])
        p.setdefault("shot", None)
    c["pieces_seq"] = max([c["pieces_seq"] or 0, *(int(m[1]) for p in (*c["pieces"], *c["left_out"]) if (m := re.fullmatch(r"pc(\d+)", str(p["id"]))))])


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
        _lay_sounds(data, mine, sc, audio)
    order = {sc["id"]: i for i, sc in enumerate(sorted(data["scenes"], key=lambda s: (s.get("order") or 0, s["id"])))}
    for c, _ in every(data):
        c["pieces"].sort(key=lambda p: order.get(p["scene"], len(order)))
    return [f"migrate: the cut of film {f['id']} is a thing of its own: {len(in_use(f)['pieces'])} pieces, {len(in_use(f)['sounds'])} sounds"
            for f in said if any(sc.get("film") == f["id"] for sc in data["scenes"])]


def before_cuts(change: dict) -> bool:
    """Whether a change in the history is of an old home of the cut, where nothing is any more."""
    p = change["path"]
    if p[0] == "films":
        return len(p) == 3 and p[2] == "finish"
    if p[0] != "scenes" or len(p) < 3:
        return False
    return p[2] in HOMES or len(p) > 6 and p[4] == "takes" and (
        p[6] == "trim" or p[6] == "verdict" and bool({change.get("before"), change.get("after")} & set(WAS)))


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
        shot = short(row.get("scene") or "", row.get("shot")) if row.get("shot") else "a run that names no shots"
        field = f"{shot} in {name}"
        if p[5] == "(order)":
            order = side(lambda ids: ", ".join(short(rows[i]["scene"], rows[i]["shot"]) for i in ids or [] if i in rows and rows[i]["shot"]))
            field, sides = f"{name}, order", order
        elif len(p) == 6:
            sides = side(lambda x: "" if not x else "left out" if p[4] == "left_out" and x.get("shot") else x.get("take") or "")
        elif p[6] in ("take", *TRIM):
            field = field if p[6] == "take" else f"{field}, {dict(zip(TRIM, ('starts at', 'ends at', 'sound before', 'sound after')))[p[6]]}"
            sides = side(lambda x: "" if x is None else f"{x} s" if p[6] in TRIM else str(x))
        else:
            return None
    else:
        return None
    return None if sides[0] == sides[1] else {"field": field, "before": sides[0], "after": sides[1]}
