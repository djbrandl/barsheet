"""fp guise: the looks of a character or a place, and which one each has in a scene (core/guises.py holds how they are kept). fp.py
hands itself in, as to things.py. The first look is there without being added and is never removed."""
from __future__ import annotations

import copy
import re

from film_production.core import guises

OPS = ("list", "add", "set", "remove", "wear")
FIELDS = ("name", "about", "picture")
NAME_MAX = 80


def flags(fp, s) -> None:
    s.add_argument("op", choices=OPS)
    s.add_argument("target", nargs="?", help="add: KIND:NAME | set, remove: KIND:NAME/gNN | wear: the scene; KIND is " + " or ".join(guises.KINDS))
    s.add_argument("value", nargs="?", help="wear: KIND:NAME/gNN, or KIND:NAME for the first look")
    s.add_argument("--name", help="what the look is called")
    s.add_argument("--about", help="what differs in it from how they are described; \"\" clears")
    s.add_argument("--picture", metavar="rNNN|FILE", help="set: its picture in use; \"\" clears")
    fp.asked_flag(s)


def whose(fp, data, key: str) -> tuple[str, str, dict, str | None]:
    """(kind, name, the character or place, the look) of KIND:NAME[/gNN]."""
    kind, name, gid = guises.split(key)
    if kind not in guises.KINDS or not name:
        raise fp.refusal("Name who or what the look is of.", " or ".join(f"{k}:NAME" for k in guises.KINDS))
    one = guises.member(data, kind, name)
    if not isinstance(one, dict):
        raise fp.refusal(f"There is no {name} in this world.")
    if gid and guises.row(one, gid) is None:
        raise fp.refusal(f"{name} has no look {gid}.", f"fp guise list: {', '.join(g['id'] for g in guises.rows(one))}")
    return kind, name, one, gid


def show(fp, L, a) -> int:
    if a.target:
        kind, name, one, _ = whose(fp, L.data, a.target)
        its = [(kind, name, one)]
    else:
        its = [(kind, name, one) for kind, (book, *_) in guises.KINDS.items() for name, one in (L.data["bible"].get(book) or {}).items()]
    for kind, name, one in its:
        for g in guises.rows(one):
            worn = [sc["id"] for sc in L.data["scenes"] if g["id"] != guises.FIRST and guises.worn(L.data, sc, kind, name) == g["id"]]
            print(f"{kind}:{name}/{g['id']} {guises.called(g)}" + (f": {g['about']}" if g.get("about") else "")
                  + f" [picture {g.get('picture') or 'none'}]" + (f" in {', '.join(worn)}" if worn else ""))
    if not its:
        print("nobody and no place yet")
    return 0


def wear(fp, L, a) -> int:
    sc = fp.find_scene(L.data, a.target or "")
    kind, name, one, gid = whose(fp, L.data, a.value or "")
    gid = gid or guises.FIRST
    if guises.worn(L.data, sc, kind, name) == gid:
        print("nothing changed")
        return 0
    was = fp.casting.shown(fp, L, sc)
    guises.choose(sc, kind, name, gid)
    said = f"scene {sc['id']}: {name} has the look \"{guises.called(guises.row(one, gid))}\"" + fp.casting.follow(fp, L, sc, was)
    L.save(said)
    print(said)
    return 0


def command(fp, a) -> int:
    L = fp.Ledger(a.project).load()
    given = [k for k in FIELDS if getattr(a, k) is not None]
    if a.op != "wear" and a.value is not None:
        raise fp.UserError(f"unexpected argument '{a.value}'")
    if a.op not in ("add", "set") and given:
        raise fp.refusal(f"--{given[0]} goes with add or set.")
    if a.op == "list":
        return show(fp, L, a)
    if a.op == "wear":
        return wear(fp, L, a)
    kind, name, one, gid = whose(fp, L.data, a.target or "")
    word, was = guises.KINDS[kind][1], copy.deepcopy(one)
    if (a.op == "add") == bool(gid):
        raise fp.refusal("A new look has no id yet." if gid else "Name the look.", f"fp guise {L.cli} {a.op} {kind}:{name}{'' if gid else '/gNN'}")
    if a.op == "remove":
        if gid == guises.FIRST:
            raise fp.refusal(f"{name} always has this look: it is how they are described.")
        g = guises.row(one, gid)
        fp.check_hand(L, a, g, f"the look {guises.called(g)}", [k for k in ("name", "about") if g.get(k)])
        if g.get("picture"):
            fp.check_unlocked(kind, name, one, [word])
        before = {sc["id"]: fp.casting.shown(fp, L, sc) for sc in L.data["scenes"] if guises.worn(L.data, sc, kind, name) == gid}
        one["guises"] = [x for x in one["guises"] if x is not g]
        if not one["guises"]:
            del one["guises"]
        guises.forget(L.data, kind, name, gid)
        fp.check_real_kept(L.data, kind, name, was, one)
        sent = "".join(fp.casting.follow(fp, L, sc, before[sc["id"]]) for sc in L.data["scenes"] if sc["id"] in before)
        said = f"{kind} {name}: the look \"{guises.called(g)}\" removed" + (f"; {', '.join(before)} {'has' if len(before) == 1 else 'have'} the first one" if before else "") + sent
        L.save(said)
        print(said)
        return 0
    words = {k: fp.free_text(getattr(a, k), "the name of a look" if k == "name" else "what differs", NAME_MAX if k == "name" else fp.LOOK_MAX)
             for k in ("name", "about") if getattr(a, k) is not None}
    if a.op == "add":
        if not words.get("name"):
            raise fp.refusal("Say what the look is called.", "--name N")
        if a.picture is not None:
            raise fp.refusal("Add the look first, then give it its picture.", f"fp guise {L.cli} set {kind}:{name}/gNN --picture P")
        g = guises.new(one, words["name"], words.get("about", ""))
        fp.own(L, g, words)
        said = f"{kind} {name}: the look \"{words['name']}\" added as {g['id']}"
        L.save(said)
        print(said)
        return 0
    g = next((x for x in guises.rows(one) if x["id"] == gid))
    if not words and a.picture is None:
        raise fp.refusal("Nothing to change: give the look at least one new value.", "--name N | --about T | --picture P")
    if gid == guises.FIRST and "about" in words:
        raise fp.refusal(f"The first look is {name} as described: change their own description.", f"fp {kind} {L.cli} set {name} --about T")
    if gid != guises.FIRST and words.get("name") == "":
        raise fp.refusal("Say what the look is called.", "--name N")
    fp.check_hand(L, a, g, f"the look {guises.called(g)}", list(words))
    if words and all(g is not x for x in one.get("guises") or []):  # the first one is stored once it says something
        one["guises"] = [g, *(one.get("guises") or [])]
    for k, v in words.items():
        g[k] = v
        if not v:
            del g[k]
    if words:
        fp.own(L, g, words)
    more = [f"{k} \"{v}\"" for k, v in words.items()]
    if a.picture is not None:
        if fp.pictures.held(fp, one, gid):
            fp.check_unlocked(kind, name, one, [word])
        before, rid, added = guises.pid(one, gid), None, ""
        if a.picture:
            stored = a.picture if re.fullmatch(r"r\d+", a.picture) else fp.path_or_ref(L, a.picture)
            rid, added = fp.picture_id(L, kind, name, one, stored, gid)
        guises.put(one, rid, gid)
        if kind == "location":
            fp.check_plate(L, name, one, was)
        more.append((f"picture {rid}" if rid else "no picture") + added + fp.casting.arrived(fp, L, kind, name, before, gid))
    fp.check_real_kept(L.data, kind, name, was, one)
    said = f"{kind} {name}: the look \"{guises.called(guises.row(one, gid))}\" set: {', '.join(more)}"
    L.save(said)
    print(said)
    return 0
