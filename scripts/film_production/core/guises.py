"""The looks of a character, a place or a prop, and where a scene is. A look is stored as `guise`; `look` is the stored word of a recipe (looks.py).

  bible.cast.Vera.guises  [{id: g01, name?, about?, picture: r005, drawn_from?}], and `guises_seq`
  scenes[].guises         {cast: {Vera: g02}, locations: {...}}: the look each one in the scene has, where it is not the first
  library[].guises        the same: which look of each one it names a picture shows, where it is not the first
  scenes[].location       the place it happens in; a shot's own `location` stands only where it is another

The first look, g01, is the thing as it is described. It is there without being stored, and it cannot be removed. `picture` is
the id of the library entry whose file is the picture in use: the one pointer there is, and no path stands beside it. What the
library says (which picture shows whom) is the other relation, and has no word on which of them is in use.

Pure functions over a ledger's data; `migrate` brings a ledger from before (a path in `sheet` or `plate`) into this shape."""
from __future__ import annotations

import re

FIRST = "g01"
# a kind of thing that has looks -> its book in the bible, the word for its picture in the commands, what that picture is for a run
KINDS = {"cast": ("cast", "sheet", "character"), "location": ("locations", "plate", "location"),
         "prop": ("props", "picture", "prop")}
FILES = {"video": (".mp4", ".mov", ".webm", ".mkv"), "audio": (".wav", ".mp3", ".flac", ".ogg", ".m4a"), "text": (".md", ".txt", ".json")}  # else a picture


WORD = {book: word for book, word, _ in KINDS.values()}


# ----------------------------------------------------------------------------- reading
def rows(one) -> list[dict]:
    """The looks of a character or a place as they are stored, the first one always among them and in front."""
    held = one.get("guises") if isinstance(one, dict) else None
    held = [x for x in held if isinstance(x, dict) and isinstance(x.get("id"), str)] if isinstance(held, list) else []
    return [next((x for x in held if x["id"] == FIRST), {"id": FIRST}), *(x for x in held if x["id"] != FIRST)]


def row(one, gid: str | None = None) -> dict | None:
    return next((x for x in rows(one) if x["id"] == (gid or FIRST)), None)


def split(key: str) -> tuple[str, str, str | None]:
    """cast:Vera/g02 -> (cast, Vera, g02); without a look, (cast, Vera, None)."""
    kind, _, name = str(key or "").partition(":")
    m = re.fullmatch(r"(.+)/(g\d{2,})", name, re.S)
    return (kind, m[1], m[2]) if m else (kind, name, None)


def called(g: dict) -> str:
    """What a look is called: the first one until it has a name, by what it is."""
    return g.get("name") or ("As described" if g["id"] == FIRST else g["id"])


def member(data: dict, kind: str, name: str) -> dict | None:
    return ((data.get("bible") or {}).get(KINDS[kind][0]) or {}).get(name)


def said(holder: dict | None, book: str) -> dict:
    """{name: look} as a scene or a library entry has it for a book of the bible."""
    x = holder.get("guises") if isinstance(holder, dict) else None
    x = x.get(book) if isinstance(x, dict) else None
    return x if isinstance(x, dict) else {}


def worn(data: dict, holder: dict | None, kind: str, name: str) -> str:
    """The look somebody or something has in a scene, or that a library entry shows: the first one where nothing is said, and where the
    one that is said is not there any more."""
    gid = said(holder, KINDS[kind][0]).get(name)
    return gid if gid and row(member(data, kind, name), gid) else FIRST


def choose(holder: dict, kind: str, name: str, gid: str | None) -> None:
    """Say which look it is, in a scene or of a library entry. The first one is not stored."""
    book = KINDS[kind][0]
    mine = {k: v for k, v in said(holder, book).items() if k != name}
    if gid and gid != FIRST:
        mine[name] = gid
    all_ = {**(holder["guises"] if isinstance(holder.get("guises"), dict) else {}), book: mine}
    holder["guises"] = {k: v for k, v in all_.items() if v}
    if not holder["guises"]:
        del holder["guises"]


def forget(data: dict, kind: str, name: str, gid: str | None = None) -> list[str]:
    """A look (or, without one, a thing with all of its looks) is gone: no scene and no library entry says it any more. The scenes that did."""
    out = []
    for rows_ in (data.get("scenes") or [], data.get("library") or []):
        for x in rows_:
            if (now_ := said(x, KINDS[kind][0]).get(name)) and gid in (None, now_):
                _drop(x, kind, name)
                out += [x["id"]] if rows_ is data.get("scenes") else []
    return out


def _drop(x: dict, kind: str, name: str) -> None:
    """A scene or a library entry says nothing more of a look that is gone. A picture that was wanted for that look is nobody's to be: it
    does not become the picture of the look that stays."""
    choose(x, kind, name, None)
    if x.get("wanted") and x.get("fills") == f"{kind}:{name}":
        del x["fills"]


def strays(data: dict) -> None:
    """forget() for every look that is said somewhere and is not there: after an undo took its adding back."""
    for x in [*(data.get("scenes") or []), *(data.get("library") or [])]:
        for kind, (book, *_) in KINDS.items():
            for name, gid in list(said(x, book).items()):
                if (one := member(data, kind, name)) is not None and row(one, gid) is None:
                    _drop(x, kind, name)


def new(one: dict, name: str, about: str = "") -> dict:
    """One more look of somebody or something. An id is never given again."""
    held = [x for x in one["guises"] if isinstance(x, dict)] if isinstance(one.get("guises"), list) else []
    seq = one.get("guises_seq")
    n = max([1, seq if type(seq) is int else 0, *(int(m[1]) for x in held if (m := re.fullmatch(r"g(\d+)", str(x.get("id")))))]) + 1
    held.append(g := {"id": f"g{n:02d}", "name": name, **({"about": about} if about else {})})
    one["guises"], one["guises_seq"] = held, n
    return g


def words(one: dict | None, gid: str | None = None) -> str:
    """What describes a look: the thing's own words and, for a further look, what differs in it."""
    own = str((one or {}).get("about") or "").strip()
    more = str((row(one, gid) or {}).get("about") or "").strip() if gid not in (None, FIRST) else ""
    return f"{own}{'' if not own or own[-1] in '.!?' else '.'} {more}".strip() if more else own


def props_of(sh: dict) -> list[str]:
    """The props a shot shows."""
    x = sh.get("props")
    return [n for n in x if isinstance(n, str) and n] if isinstance(x, list) else []


def place_of(sc: dict, sh: dict) -> str | None:
    """Where a shot is: a place of its own, else the scene's."""
    return next((x for x in (sh.get("location"), sc.get("location")) if isinstance(x, str) and x), None)


def pid(one, gid: str | None = None) -> str | None:
    """The library id of a look's picture in use."""
    rid = (row(one, gid) or {}).get("picture")
    return rid if isinstance(rid, str) and rid else None


def picture(data: dict, one, gid: str | None = None) -> dict | None:
    """The library entry of a look's picture in use."""
    rid = pid(one, gid)
    return next((x for x in data.get("library") or [] if x.get("id") == rid and not x.get("wanted")), None) if rid else None


def file(data: dict, one, gid: str | None = None) -> str | None:
    """The file of a look's picture in use, as the ledger names it."""
    path = (picture(data, one, gid) or {}).get("path")
    return path if isinstance(path, str) and path else None


def every(data: dict):
    """(kind, name, the thing, the look) of every look in a world."""
    for kind, (book, *_) in KINDS.items():
        for name, one in ((data.get("bible") or {}).get(book) or {}).items():
            if isinstance(one, dict):
                yield from ((kind, name, one, g) for g in rows(one))


def holders(data: dict, rid: str) -> list[tuple[str, str, str]]:
    """(kind, name, look) of every look whose picture in use this library entry is."""
    return [(kind, name, g["id"]) for kind, name, _, g in every(data) if rid and g.get("picture") == rid]


def _named(data: dict, rid) -> str | None:
    """A library id as its file, for who reads it; the id itself when the entry is gone."""
    return next((x.get("path") for x in data.get("library") or [] if x.get("id") == rid), None) or rid


def files_in(data: dict, x, key: str = "") -> list[str]:
    """The files of the pictures in use that a value from inside a character or a place names, by its library ids."""
    if isinstance(x, dict):
        return [f for k, v in x.items() if k in ("guises", "picture") for f in files_in(data, v, k)]
    if isinstance(x, list):
        return [f for v in x for f in files_in(data, v)]
    path = _named(data, x) if key == "picture" and isinstance(x, str) else None
    return [path] if path and path != x else []


def plain(data: dict, kind: str, one: dict) -> dict:
    """A character or a place with its looks told as fields: its picture under the word the commands have for it, each further look by
    its name."""
    out = {}
    for k, v in (one or {}).items():
        if k != "guises":
            out[k] = v
            continue
        for g in rows(one):
            pic = _named(data, g.get("picture"))
            if g["id"] == FIRST:
                out[KINDS[kind][1]] = pic
            else:
                out[f"look {g.get('name') or g['id']}"] = "; ".join(str(x) for x in (g.get("about"), pic) if x)
    return out


def told(data: dict, path: list, x):
    """(the place of a change, a side of it) as they are read by people: a picture by its file, not by its id."""
    if path[:1] != ["bible"] or len(path) < 3 or path[1] not in WORD:
        return path, x
    kind = next(k for k, (book, *_) in KINDS.items() if book == path[1])
    if len(path) == 3:
        return path, plain(data, kind, x) if isinstance(x, dict) else x
    if path[3] != "guises" or len(path) < 5:
        return path, x
    if len(path) == 5:
        x = {**x, "picture": _named(data, x.get("picture"))} if isinstance(x, dict) else x
        return (path, x) if path[4] != FIRST else ([*path[:3], KINDS[kind][1]], x.get("picture") if isinstance(x, dict) else x)
    head = path[:3] if path[4] == FIRST else [*path[:3], f"look {path[4]}"]
    return ([*head, KINDS[kind][1] if path[4] == FIRST else "picture"], _named(data, x)) if path[5] == "picture" else ([*head, *path[5:]], x)


# ----------------------------------------------------------------------------- writing
def put(one: dict, rid: str | None, gid: str | None = None) -> None:
    """Make a library entry the picture in use of a look, or leave it with none."""
    held = [x for x in one.get("guises") if isinstance(x, dict)] if isinstance(one.get("guises"), list) else []
    hit = next((x for x in held if x.get("id") == (gid or FIRST)), None)
    if hit is None:
        if gid not in (None, FIRST):
            return
        held.insert(0, hit := {"id": FIRST})
    if rid:
        hit["picture"] = rid
    else:
        hit.pop("picture", None)
        hit.pop("drawn_from", None)
    one["guises"] = held
    tidy(one)


def tidy(one: dict) -> None:
    """A first look that says nothing is not stored, nor is a list that holds none."""
    one["guises"] = [x for x in one.get("guises") or [] if x != {"id": FIRST}]
    if not one["guises"]:
        del one["guises"]


# ----------------------------------------------------------------------------- a ledger from before
def _same(a, b) -> bool:
    flat = lambda x: re.sub(r"^(?:\./)+", "", x.replace("\\", "/")).casefold() if isinstance(x, str) else None  # noqa: E731
    return flat(a) is not None and flat(a) == flat(b)


def _entry(data: dict, kind: str, name: str, one: dict, path: str, sha1: str | None) -> tuple[dict, bool]:
    """(the library entry with this file, whether it was made here)."""
    lib = data["library"] if isinstance(data.get("library"), list) else data.setdefault("library", [])
    if hit := next((x for x in lib if x.get("path") == path and not x.get("wanted")), None) or next(
            (x for x in lib if _same(x.get("path"), path) and not x.get("wanted")), None):
        return hit, False
    row_ = entry_of(data, path)
    row_.update({"tags": [KINDS[kind][2]], KINDS[kind][0]: [name], "about": str(one.get("about") or "")[:600], "sha1": sha1, "date": data.get("updated")})
    return row_, True


def entry_of(data: dict, path: str) -> dict:
    """A new library entry for a file that may not be there, or not read: what is known of it is its name."""
    lib, given = data["library"], data.get("library_seq")
    n = max([given if type(given) is int else 0, *(int(m[1]) for x in lib if (m := re.fullmatch(r"r(\d+)", str(x.get("id")))))]) + 1
    end = "." + path.rpartition(".")[2].lower()
    row_ = {"id": f"r{n:03d}", "path": path, "kind": next((k for k, ends in FILES.items() if end in ends), "image"),
            "tags": [], "about": "", "cast": [], "locations": [], "scenes": [], "sha1": None, "bytes": None, "date": data.get("updated")}
    lib.append(row_)
    data["library_seq"] = n
    return row_


def _last(data: dict) -> int:
    return max((e["n"] for e in data.get("log") or [] if isinstance(e, dict) and type(e.get("n")) is int), default=0)


def migrate(data: dict) -> list[str]:
    """A ledger from before 2026-12-27 in today's shape; `guises_from`: the last change that was made in the old one."""
    if type(data.get("guises_from")) is not int:
        data["guises_from"] = _last(data)
    done = _pictures(data)
    looks, placed = [_wear(data, sc) for sc in data.get("scenes") or []], [_place(sc) for sc in data.get("scenes") or []]
    if n := sum(looks):
        done.append(f"{n} {'picture' if n == 1 else 'pictures'} chosen for one scene {'is a look' if n == 1 else 'are looks'} of who they show")
    if n := sum(placed):
        done.append(f"{n} {'scene has' if n == 1 else 'scenes have'} the place that all of its shots named")
    return done


def _wear(data: dict, sc: dict) -> int:
    """A picture that a scene's continuity named for somebody becomes a look of theirs, which that scene names."""
    cont = sc.get("continuity")
    cast, n = cont.get("cast") if isinstance(cont, dict) else None, 0
    for name, e in list(cast.items()) if isinstance(cast, dict) else []:
        if not isinstance(e, dict) or "picture" not in e:
            continue
        rid, one = e.pop("picture"), member(data, "cast", name)
        pic = next((x for x in data.get("library") or [] if x.get("id") == rid and x.get("kind") == "image" and not x.get("wanted")
                    and name in (x.get("cast") if isinstance(x.get("cast"), list) else [])), None)
        if pic and isinstance(one, dict):
            g = next((x for x in rows(one) if x.get("picture") == rid), None)
            if g is None:
                g = new(one, str(pic.get("name") or f"As in {sc.get('name') or sc.get('id')}")[:80])
                g["picture"] = rid
                choose(pic, "cast", name, g["id"])
            choose(sc, "cast", name, g["id"])
            n += 1
        if not e:
            del cast[name]
    if isinstance(cast, dict) and not cast:
        del cont["cast"]
    if isinstance(cont, dict) and not cont:
        del sc["continuity"]
    return n


def _place(sc: dict) -> int:
    """The place that every shot of a scene names is the scene's, and its shots say nothing of it any more. A scene that was asked once
    has the key, with or without a place."""
    if "location" in sc:
        return 0
    shots = [x for x in sc.get("shots") or [] if isinstance(x, dict)]
    there = {x.get("location") if isinstance(x.get("location"), str) else None for x in shots}
    sc["location"] = there.pop() or None if len(there) == 1 else None
    if not sc["location"]:
        return 0
    if any((x.get("made_by") if isinstance(x.get("made_by"), dict) else x.get("who_by") or {}).get("location") in ("hand", "director") for x in shots):
        made = sc["made_by"] = sc["made_by"] if isinstance(sc.get("made_by"), dict) else {}
        made["location"] = "hand"
    for x in shots:
        x["location"] = None
    return 1


def _pictures(data: dict) -> list[str]:
    """A picture that stood as a path on a character or a place becomes its first look's picture, by its library id; a file the library
    does not have yet gets its entry. Asks nothing of the ledger's schema word: what is there says whether there is anything to do."""
    moved, made = 0, []
    for kind, (book, word, _) in KINDS.items():
        for name, one in ((data.get("bible") or {}).get(book) or {}).items():
            old = (word, f"{word}_sha1", "drawn_from")
            if isinstance(one, dict) and one.get("guises") == []:  # an undo took the last one out
                del one["guises"]
            if not isinstance(one, dict) or not any(k in one for k in old):
                continue
            path, sha1, drawn = (one.get(k) for k in old)
            has = isinstance(path, str) and path.strip()
            place = next((i for i, k in enumerate(one) if k in old), 0)
            kept = [(k, v) for k, v in one.items() if k not in old]
            one.clear()
            one.update(kept)
            if not has:
                continue
            entry, new = _entry(data, kind, name, one, path, sha1 if isinstance(sha1, str) else None)
            put(one, entry["id"])
            if isinstance(drawn, str):
                row(one)["drawn_from"] = drawn
            g = one.pop("guises")  # it stands where the path stood
            kept = [(k, v) for k, v in one.items()]
            one.clear()
            one.update([*kept[:place], ("guises", g), *kept[place:]])
            moved += 1
            made += [entry["id"]] if new else []
    if not moved:
        return []
    return [f"the pictures of {moved} characters and places are held by their library id" + (f"; library {', '.join(made)} added" if made else "")]


def _by_scene(changes: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for c in changes:
        if c["path"][0] == "scenes" and len(c["path"]) > 1:
            out.setdefault(c["path"][1], []).append(c)
    return out


def _holds_place(c: dict, sid: str | None = None) -> bool:
    """Whether a change from before holds the place of a shot (sid; None: of any): with the scene, with the shot, or by itself."""
    p = c["path"]
    if len(p) < 3 or p[2] != "shots":
        return len(p) == 2
    return len(p) == 3 or (sid is None or p[3] == sid) and p[3] != "(order)" and (len(p) == 4 or p[4] == "location")


def _placed(sc: dict, mine: list[dict]) -> list[dict]:
    """The shots of a scene whose place these changes from before hold."""
    return [sh for sh in sc.get("shots") or [] if any(_holds_place(c, sh["id"]) for c in mine)]


def _set_since(data: dict, sc: dict) -> bool:
    """Whether a scene was given another place after its shots' place became its own."""
    first = next((c for e in data.get("log") or [] if isinstance(e, dict) and type(e.get("n")) is int and e["n"] > data.get("guises_from", 0)
                  for c in e.get("changes") or [] if c["path"] == ["scenes", sc["id"], "location"]), None)
    return first is not None and first.get("before") != sc.get("location")


def _pictured(c: dict, name: str) -> bool:
    """Whether a change from before holds the picture that a scene's continuity named for somebody."""
    at, where = tuple(c["path"][2:]), ("continuity", "cast", name, "picture")
    if at != where[:len(at)]:
        return False
    sides = [c[k] for k in ("before", "after") if k in c]
    for key in where[len(at):]:
        sides = [x[key] for x in sides if isinstance(x, dict) and key in x]
    return bool(sides)


def fold(data: dict, changes: list[dict], n: int) -> None:
    """After change n from before was undone: a shot it put back says its place only where it is not the scene's. The scene's place came from
    its shots, as migrate() has it: it is the one that all of them have then, and none when the last that was there is gone or somewhere
    else. One that the scene was given since stays."""
    if n > data.get("guises_from", 0):
        return
    for sid, mine in _by_scene(changes).items():
        sc = next((x for x in data["scenes"] if x["id"] == sid), None)
        if not sc or not any(_holds_place(c) for c in mine):
            continue
        put_back = _placed(sc, mine)
        if sc.get("location") and not _set_since(data, sc):
            leans = [sh for sh in sc["shots"] if not sh.get("location") and all(sh is not x for x in put_back)]
            if not leans or any(not sh.get("location") for sh in put_back):  # one that was nowhere is not where the others are
                for sh in leans:
                    sh["location"] = sc["location"]
                there = {sh.get("location") or None for sh in sc["shots"]}
                sc["location"], put_back = there.pop() if len(there) == 1 else None, sc["shots"]
        if not sc.get("location"):
            if len(there := {sh.get("location") or None for sh in sc["shots"]}) == 1 and not _set_since(data, sc):
                sc["location"], put_back = there.pop(), sc["shots"]
            if not sc.get("location") and isinstance(sc.get("made_by"), dict) and sc["made_by"].pop("location", None) and not sc["made_by"]:
                del sc["made_by"]
        for sh in put_back:
            if sh.get("location") == sc.get("location"):
                sh["location"] = None


def picture_then(data: dict, saves: list[dict], kind: str, name: str, gid: str, ask) -> str | None:
    """The library id of a look's picture before the first of these saves (ask: changes.then of a path). One from before migrate() names
    the first look's picture by its file."""
    book, word, _ = KINDS[kind]
    for c in (c for e in saves if e["n"] <= data.get("guises_from", 0) for c in e["changes"]) if gid == FIRST else ():
        rest = ["bible", book, name, word][len(c["path"]):]
        if c["path"] == ["bible", book, name, word][:len(c["path"])] and len(c["path"]) > 2:
            path = c.get("before")
            for k in rest:
                path = path.get(k) if isinstance(path, dict) else None
            return next((x["id"] for x in data.get("library") or [] if _same(x.get("path"), path) and not x.get("wanted")), None)
    return ask("bible", book, name, "guises", gid, "picture")


def unfold(data: dict, changes: list[dict], n: int) -> None:
    """Before change n is undone: when it is from before `migrate`, what it changed stands again where it stood then, so that the undo finds
    it and tells whether it was changed since. migrate() after it brings the outcome back into today's shape."""
    if n > data.get("guises_from", 0):
        return
    for sid, mine in _by_scene(changes).items():
        sc = next((x for x in data["scenes"] if x["id"] == sid), None)
        if sc is None:
            continue
        for sh in _placed(sc, mine):
            sh["location"] = place_of(sc, sh)
        if any(len(c["path"]) == 2 for c in mine):  # the whole scene, as it was then
            sc.pop("location", None)
            if isinstance(sc.get("made_by"), dict) and sc["made_by"].pop("location", None) and not sc["made_by"]:
                del sc["made_by"]
        if any(len(c["path"]) == 2 or c["path"][2] == "continuity" for c in mine):
            for name in list(said(sc, "cast")):
                if any(_pictured(c, name) for c in mine) and (rid := pid(member(data, "cast", name), worn(data, sc, "cast", name))):
                    cont = sc["continuity"] = sc["continuity"] if isinstance(sc.get("continuity"), dict) else {}
                    cont.setdefault("cast", {}).setdefault(name, {})["picture"] = rid
                    choose(sc, "cast", name, None)
    then: dict[tuple, set] = {}  # what each of them had of the old shape after those changes
    for c in changes:
        p, after = c["path"], c.get("after")
        if p[:1] != ["bible"] or len(p) < 3 or p[1] not in WORD:
            continue
        old = (WORD[p[1]], f"{WORD[p[1]]}_sha1", "drawn_from")
        if len(p) == 4 and p[3] in old:
            then.setdefault((p[1], p[2]), set()).update([p[3]] if "after" in c else [])
        elif len(p) == 3 and isinstance(after, dict) and any(k in after for k in old):
            then.setdefault((p[1], p[2]), set()).update(k for k in old if k in after)
    for (book, name), had in then.items():
        one, word = ((data.get("bible") or {}).get(book) or {}).get(name), WORD[book]
        if not isinstance(one, dict) or word in one or not pid(one):
            continue
        entry, drawn = picture(data, one) or {}, row(one).get("drawn_from")
        put(one, None)
        one[word] = entry.get("path")
        if f"{word}_sha1" in had:
            one[f"{word}_sha1"] = entry.get("sha1")
        if drawn:
            one["drawn_from"] = drawn
