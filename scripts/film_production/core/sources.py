"""What each thing was made from, kept on it: the one place that says whether what it was made from has changed since.

A version of a text or a guide keeps `sources`: {"script": {"v": "v2", "sha1": ...}}, the version of each thing above it that
was in use when it was written, or last edited. A picture of a shot keeps {"shot": mark} and the look of a character or a place `drawn_from`: a
mark of the words that describe what it shows. A prompt keeps the marks of its brief (model.Job), a take what it was made
with (fp.made_with). Kept by every save (keep); compared by fp.affected; `fp still-right` keeps them again as they are now.

`fp` is the ledger module, handed in by the caller."""
from __future__ import annotations

import hashlib
import json

from . import base, guises, idents, model
from . import rows as beat_rows

ABOVE = {"script": "story", "beats": "script", "plan": "beats", "previs": "plan", "blockout": "plan", "stills": "plan"}
GUIDES = ("previs", "blockout")
SHOWN = ("size", "lens", "height", "angle", "move", "staging", "location", "cast", "action")  # what a picture of a shot shows


def slot(owner: dict | None, kind: str) -> dict:
    """An owner's versions of a kind, as stored; {} when it has none."""
    sl = (owner or {}).get("plan") if kind == "plan" else ((owner or {}).get("artifacts") or {}).get(kind)
    return sl if isinstance(sl, dict) and isinstance(sl.get("versions"), list) else {}


def _hash(data: dict, x) -> str:
    """Told in first names: who is called otherwise now is not who has changed."""
    return hashlib.sha1(idents.in_first(data)(json.dumps(x, ensure_ascii=False, sort_keys=True)).encode("utf-8")).hexdigest()[:12]


def of_shot(data: dict, sc: dict, shot: dict) -> str:
    return _hash(data, [(guises.place_of(sc, shot) if k == "location" else shot.get(k)) or None for k in SHOWN] + ([its] if (its := guises.props_of(shot)) else []))  # one with no prop is marked as before there were any


def of_words(data: dict, one: dict, look: dict | None = None) -> str:
    """The mark of the words that describe a character or a place; look: with what this look of them says beside those."""
    more = (look or {}).get("about") if (look or {}).get("id") != guises.FIRST else None
    return _hash(data, " ".join(" ".join(str(x) for x in (one.get("about"), more) if x).split()))


def film_of(data: dict, sc: dict) -> dict | None:
    return next((f for f in data.get("films") or [] if f.get("id") == sc.get("film")), None)


def above(data: dict, kind: str, owner: dict) -> dict:
    """The slot a film's or a scene's text or guide is made from."""
    up = ABOVE[kind]
    return slot(film_of(data, owner) if up == "script" else owner, up)


def rows(data: dict) -> dict:
    """(whose, kind) -> (its slot, what its version in use would be made from now) for everything that keeps `sources`."""
    out = {}

    def put(key, owner, kind):
        cur = base.current(above(data, kind, owner)) if (sl := slot(owner, kind)) else None
        if sl:
            out[key, kind] = sl, {ABOVE[kind]: {"v": cur["v"], "sha1": cur.get("sha1")}} if cur else {}
    for f in data.get("films") or []:
        put(f["id"], f, "script")
    for sc in data.get("scenes") or []:
        for kind in ("beats", "plan", "stills", *GUIDES):
            put(sc["id"], sc, kind)
        for sh in sc.get("shots") or []:
            for kind in ("board", "paint"):
                if sl := slot(sh, kind):
                    out[sh["id"], kind] = sl, {"shot": of_shot(data, sc, sh)}
    return out


def keep(data: dict, was: dict | None) -> None:
    """Called by every save but an undo: a version made or edited since the last one keeps what it is made from now; so does a
    new picture of a look. One brought in with an older date of its own says nothing: its date is all that is known."""
    if was is None:
        return
    before, since = rows(was), str(was.get("updated") or "")
    for key, (sl, now_) in rows(data).items():
        old = {x.get("v"): x for x in before[key][0]["versions"] if isinstance(x, dict)} if key in before else {}
        for x in sl["versions"]:
            if not isinstance(x, dict):
                continue
            o = old.get(x.get("v"))
            fresh = "sources" not in x and str(x.get("date") or "") >= since if o is None else o.get("sha1") != x.get("sha1")
            if fresh and now_:
                x["sources"] = {**now_}
    seen = lambda d, one, g: (e.get("path"), e.get("sha1")) if (e := guises.picture(d, one, g["id"])) else None
    old = {(kind, name, g["id"]): seen(was, one, g) for kind, name, one, g in guises.every(was)}
    for kind, name, one, g in guises.every(data):
        if (now_ := seen(data, one, g)) and old.get((kind, name, g["id"])) != now_:
            g.pop("drawn_from", None)
            if one.get("about") or g.get("about"):  # drawn from no words: words that come later say nothing about it
                g["drawn_from"] = of_words(data, one, g)


def agreed(data: dict) -> set[tuple]:
    """(whose, kind, what it is made from) of every version in use that was made from the very words in use now."""
    return {(*key, up) for key, (sl, now_) in rows(data).items() for up, x in now_.items() if isinstance(x, dict) and x.get("sha1")
            and (((base.current(sl) or {}).get("sources") or {}).get(up) or {}).get("sha1") == x["sha1"]}


def still_agree(data: dict, those: set[tuple]) -> None:
    """The same ones (agreed) after a save that told those words in another way: they are made from what is in use still."""
    for key, (sl, now_) in rows(data).items():
        for up, x in now_.items():
            if (*key, up) in those:
                base.current(sl)["sources"][up]["sha1"] = x["sha1"]


def changed(sl: dict, up: str, up_slot: dict) -> tuple[dict | None, dict] | None:
    """(what the version in use was made from, what is in use now) when that is another version or other words; None when
    they agree. The first is None for one that says nothing: it was registered, and last edited, before the other."""
    cur, now_ = base.current(sl), base.current(up_slot)
    if not cur or not now_:
        return None
    then = (cur.get("sources") or {}).get(up)
    if then:
        return None if then.get("sha1") == now_.get("sha1") else (then, now_)
    when = lambda x: max(x.get("date") or "", x.get("edited") or "")
    return (None, now_) if when(cur) and when(cur) < when(now_) else None


def back(then: dict | None, now_: dict) -> bool:
    """The one in use now is an earlier version than the one it was made from: the director went back."""
    num = lambda x: int(str(x.get("v") or "v0")[1:] or 0) if str(x.get("v") or "")[1:].isdigit() else 0
    return then is not None and num(now_) < num(then)


def pictures_behind(data: dict) -> list[dict]:
    """Each picture made before what it shows was changed, as fp.affected words one. Kept apart from that list: most changes
    of words leave a picture as good as it was."""
    out = []

    def add(item, text, cause):
        out.append({"item": item, "kind": "older-picture", "text": text, "cause": cause})
    for kind, name, one, g in guises.every(data):
        if guises.pid(one, g["id"]) and g.get("drawn_from") and g["drawn_from"] != of_words(data, one, g):
            of = "" if g["id"] == guises.FIRST else f" of {guises.called(g)}"
            add(f"{kind}:{name}", f"{name}'s picture{of} is from before the description changed", "about")
    for sc in data.get("scenes") or []:
        for sh in sc.get("shots") or []:
            for kind in ("board", "paint"):
                c = base.current(slot(sh, kind)) or {}
                then = (c.get("sources") or {}).get("shot")
                if then and then != of_shot(data, sc, sh):
                    add(f"shot:{sh['id']}", f"{sh['id']}'s picture {c['v']} is from before the shot changed", "shot")
        if gone := changed(slot(sc, "stills"), "plan", slot(sc, "plan")):
            if gone[0]:
                add(f"rung:{sc['id']}/stills", f"{sc['id']}'s stills were made from plan {gone[0]['v']}; the plan in use is {gone[1]['v']}", "plan")
    return out


# ----------------------------------------------------------------------------- what the director changed under the plan
def apart(fp, L, sc: dict, plan: bytes | None = None) -> list[dict]:
    """What the director set by hand on a scene and its shots that the plan in use says otherwise:
    [{"id", "key", "label", "mine", "plan", "mark"}]. What they said to leave so (fp still-right scene:SID) is not in it.
    plan: what the plan in use is about to hold."""
    cur = base.current(slot(sc, "plan"))
    if not cur:
        return []
    try:
        text = fp.files_.text(fp.files_.named(L.dir, cur["path"]), "replace", L.data) if plan is None else \
            idents.spelled(plan, L.data).decode("utf-8-sig", "replace").replace("\r\n", "\n")
        planned, _ = fp.parse_plan_shots(text)
    except (OSError, fp.files_.Outside, fp.UserError):
        return []
    left, out = sc.get("left_apart") or {}, []
    told = model.told_by(L)

    def look(kind, row, path, ident, says):
        labels = {k: label for k, label, _ in kind.PROPS}
        for k, v in says.items():
            mine = row.get(k)
            if k == "beats" and kind is model.Shot:  # the shot names its beats by id, the plan by number: both as numbers
                if (nums := beat_rows.numbers(sc, mine)) and nums == beat_rows.numbers(sc, v):
                    continue
                mine = beat_rows.shown(sc, mine)
            if k not in labels or mine == v or (model.maker(row, k) or told.get((*path, k))) != model.HAND:
                continue
            mark = _hash(L.data, [mine, v])
            if left.get(f"{ident}.{k}") != mark:
                out.append({"id": ident, "key": k, "label": labels[k].partition(" (")[0].lower(), "mine": _words(mine),
                            "plan": _words(v), "mark": mark})
    look(model.Scene, sc, ("scenes", sc["id"]), sc["id"], {k: v for k, v in model.of_plan(text)[0].items() if k != "purpose"})
    shots = {sh["id"]: sh for sh in sc.get("shots") or []}
    for r in planned:
        if sh := shots.get(f"{sc['id']}_{r['nn']}"):
            look(model.Shot, sh, ("scenes", sc["id"], "shots", sh["id"]), sh["id"], r["fields"])
    return out


def _words(v) -> str:
    if isinstance(v, list):
        return " to ".join(f"{x:g}" if isinstance(x, (int, float)) else str(x) for x in v) or "nothing"
    return " ".join(str(v).split()) if v not in (None, "") else "nothing"


def apart_words(sc: dict, row: dict) -> str:
    """One of them as a sentence."""
    who = "the scene" if row["id"] == sc["id"] else row["id"].removeprefix(f"{sc['id']}_")
    if max(len(row["mine"]), len(row["plan"])) > 40:
        return f"{who}, {row['label']}: your words, not the plan's"
    return f"{who}, {row['label']}: {row['mine']} by your hand, {row['plan']} in the plan"


# ----------------------------------------------------------------------------- still right as it is
def still_right(fp, L, item: str) -> str | None:
    """Keep what an item is made from as it stands now, on the director's word that it still fits. What was kept, in words;
    None when the item has nothing of the kind."""
    data = L.data
    kind, _, ident = item.partition(":")
    found = rows(data)
    if kind == "rung":
        ident, _, rung = ident.partition("/")
        key = (ident, rung)
    elif kind == "film" or item == "script":
        films = data.get("films") or []
        key = (ident.removesuffix("/script") or (films[0]["id"] if len(films) == 1 else ""), "script")
    elif kind == "job":
        job = model.World(fp, L).job(ident)
        cur = base.current(job.row.get("prompt") or {}) if job else None
        if not cur:
            return None
        cur["brief"] = job.to_brief().marks()
        return f"the prompt of {ident}"
    elif kind in guises.KINDS:
        book, word, _ = guises.KINDS[kind]
        x = (data["bible"].get(book) or {}).get(ident)
        drawn = [g for g in guises.rows(x) if g.get("picture")]
        for g in drawn:
            g["drawn_from"] = of_words(data, x, g)
        return f"{ident}'s {word}" if drawn else None
    elif kind == "scene":
        sc = next((s for s in data["scenes"] if s["id"] == ident), None)
        now_ = apart(fp, L, sc) if sc else []
        if not now_:
            return None
        sc["left_apart"] = {**(sc.get("left_apart") or {}), **{f"{r['id']}.{r['key']}": r["mark"] for r in now_}}
        return f"what you set in {ident} beside its plan"
    elif kind == "shot":
        hit = [(sl, now_) for (who, _), (sl, now_) in found.items() if who == ident]
        for sl, now_ in hit:
            if cur := base.current(sl):
                cur["sources"] = now_
        return f"the pictures of {ident}" if hit else None
    else:
        return None
    if key not in found or not (cur := base.current(found[key][0])):
        return None
    cur["sources"] = found[key][1]
    return f"the {key[1]} of {key[0]}"
