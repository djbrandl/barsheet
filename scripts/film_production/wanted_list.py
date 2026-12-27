"""Everything a film still wants a picture for, as one list: what one press makes, one after another, and what it leaves out, each with
its reason. wanted_run.py makes the list; the desk shows it with the pictures that are not made yet. Nothing here is a second
record: the list is read from the ledger each time.

In it are the pictures that cost nothing: those of this PC first, then those that are made on a plan (core/picture_model.py PLAN). A paid
one waits for its own press, which shows its price; one that is made by hand keeps its own press too.

A row stands for a library entry (library:r005) or for a picture that nobody asked for yet: a sheet or plate (cast:Ada, location:Hall), or
that of a further look which a scene has (cast:Ada/g02). A look that no scene has is not wanted by itself. The entry
of the second is written when its picture's turn comes (take_up), so a list that is stopped leaves nothing behind that was not
reached. A picture that sends reference pictures and shows a cast member or a place without its picture waits for that one: it comes
after it in the list, and is left out when that one is not made. Stdlib only."""
from __future__ import annotations

import hashlib
import json

from film_production.core import guises, stills
from film_production.pictures import FACE

OWN, NEEDS, FILM = "own", "needs", "film"  # it keeps its own press | something is missing first | it is wanted for another film
FILLED = "it has its picture by now"
CHANGED = "its words or look changed after the press"
ELSEWHERE = {"blender": "it is made in Blender", "elevenlabs": "it is made with ElevenLabs"}


def names_used(data) -> dict[str, dict[str, set]]:
    """{film id: {cast, locations, props, scenes: the names its shots use, and its scenes}}."""
    out: dict[str, dict[str, set]] = {}
    for sc in data["scenes"]:
        at = out.setdefault(sc.get("film"), {"cast": set(), "locations": set(), "props": set(), "scenes": set()})
        at["scenes"].add(sc["id"])
        for sh in sc.get("shots") or []:
            at["cast"].update(x for x in sh.get("cast") or [] if isinstance(x, str))
            if where := guises.place_of(sc, sh):
                at["locations"].add(where)
            at["props"].update(guises.props_of(sh))
    return out


def elsewhere(used: dict, film: str | None, **named) -> bool:
    """Whether a picture is wanted for another film only: what it names is used there and not here. One that names nothing, or what no
    shot uses yet, is wanted here too."""
    if film is None:
        return False
    here, others = used.get(film) or {}, [v for k, v in used.items() if k != film]
    scenes = [x for x in named.get("scenes") or [] if isinstance(x, str)]
    if scenes:
        return not any(x in here.get("scenes", ()) for x in scenes) and any(x in o["scenes"] for x in scenes for o in others)
    all_ = [(k, x) for k in ("cast", "locations", "props") for x in named.get(k) or [] if isinstance(x, str)]
    return bool(all_) and not any(x in here.get(k, ()) for k, x in all_) and any(x in o[k] for k, x in all_ for o in others)


def looks_worn(data, kind: str, name: str) -> dict[str, list[dict]]:
    """{look: the scenes that have it} of a cast member, a place or a prop, for the further looks."""
    out: dict[str, list[dict]] = {}
    for sc in data["scenes"]:
        if (gid := guises.worn(data, sc, kind, name)) != guises.FIRST:
            out.setdefault(gid, []).append(sc)
    return out


def whose(data, kind: str, name: str, gid: str) -> str:
    """What a picture of a look is called where one waits for it."""
    return name if gid == guises.FIRST else f"{name} in the look {guises.called(guises.row(guises.member(data, kind, name), gid))}"


def label(fp, entry: dict) -> str:
    what = fp.pictures.fills(entry)
    if what:
        return f"{what[1]}'s {fp.pictures.BOOKS[what[0]][1]}" if guises.said(entry, fp.pictures.BOOKS[what[0]][0]).get(what[1]) is None else str(entry.get("about") or what[1])
    about = " ".join(str(entry.get("about") or "").split())
    about = about[:1].upper() + about[1:]
    return about if about and len(about) <= 90 else about[:87].rstrip() + "..." if about else f"library {entry.get('id')}"


def first(fp, L, entry: dict) -> list[str]:
    """The cast and places a picture shows that have no picture to send along yet, when its model takes pictures."""
    if not stills.away(entry.get("route")) or fp.pictures.parent(entry):
        return []
    if gives(fp, L.data, entry)[:1] == [face_of(entry)]:
        return []
    own, wanted = fp.pictures.fills(entry), {face_of(x) for x in fp.library_of(L.data) if x.get("wanted")} - {None}
    faces = [f"{name}'s face" for name in fp.links(entry, "cast") if f"{name}'s face" in wanted]
    return faces + [whose(L.data, kind, name, gid) for kind, (book, key) in fp.pictures.BOOKS.items() for name in fp.links(entry, book)
                    if own != (kind, name) and f"{name}'s face" not in faces and isinstance(one := (L.data["bible"].get(book) or {}).get(name), dict)
                    and not fp.picture_there(L, guises.file(L.data, one, gid := fp.casting.look_sent(fp, L, entry, kind, name)))
                    and not (kind == "cast" and any(fp.picture_there(L, x.get("path")) for x in fp.pictures.faces(L.data, name)))]


def face_of(entry: dict) -> str | None:
    """ "Ada's face" for the picture of one cast member's face, which every other picture of them is matched to."""
    cast = entry.get("cast")
    return f"{cast[0]}'s face" if FACE in (entry.get("tags") or []) and isinstance(cast, list) and len(cast) == 1 else None


def gives(fp, data, entry: dict) -> list[str]:
    """What a picture is for the ones after it, in first()'s words."""
    face, what = face_of(entry), fp.pictures.fills(entry)
    if face:
        return [face, *(whose(data, "cast", entry["cast"][0], gid) for gid in [guises.FIRST, *looks_worn(data, "cast", entry["cast"][0])])]
    return [whose(data, *what, guises.worn(data, entry, *what))] if what else []


def why_not(fp, L, entry: dict, tool: str | None = None) -> tuple[str, str] | None:
    """(which kind of reason, the reason) an entry is not in the press; None when it is. tool: the program that makes one on a plan, in
    place of this PC's own."""
    pictures, looks, route = fp.pictures, fp.looks, entry.get("route")
    if entry.get("kind") != "image":
        return OWN, f"it is a {entry.get('kind')} file, not a picture"
    how, m = stills.how(route), stills.away(route)
    if how is None:
        return OWN, ELSEWHERE.get(route, "it is made elsewhere")
    if how == stills.HAND:
        return OWN, "it is made by hand, or with its own press"
    if how == stills.SENT:
        return OWN, f"it is paid, and its own press shows what {m.name} costs"
    if fp.state_of(entry) == "locked":
        return NEEDS, "it is locked"
    there = sum(1 for c in pictures.listed(entry) if not c.get("removed"))
    if there:
        return NEEDS, f"it has {there} {'picture' if there == 1 else 'pictures'} to choose from"
    made = pictures.ready(fp, L.data, entry)
    if not fp.krea_prompt.words_of(made).strip():
        return NEEDS, "nothing is written about it yet"
    if m:
        said = m.not_now(tool) or pictures.sending_blocked(fp, L, made, pictures.sending(fp, L, made))
    else:
        said = pictures.blocked(fp, L, made) or looks.problems(pictures.look_for(fp, L, made)["recipe"])
    return (NEEDS, said[0].rstrip(".")) if said else None


def shown(fp, L, entry: dict) -> tuple[str, str, str]:
    """(the mark of all it would be made with, the mark of its own words and look, its size as the times of past runs have it)."""
    pictures, made = fp.pictures, fp.pictures.ready(fp, L.data, entry)
    m = stills.away(made["route"])
    if m is None:
        planned = pictures.plan(fp, L, made)
        mark = pictures.mark(fp, planned)
        return mark, mark, fp.looks.sized(fp.looks.facts(planned[0]["recipe"]), bool(planned[2]))
    x = pictures.sending(fp, L, made)
    # the pictures that go along are the newest there are at its turn: the list itself makes some of them
    own = [m.route, fp.krea_prompt.words_of(made), x["size"], x["aspect"], pictures.style_mark(fp, L.data, made)]
    return pictures.sending_mark(x), hashlib.sha1(json.dumps(own, sort_keys=True).encode()).hexdigest()[:16], m.sized(x["size"], len(x["references"]))


def rows(fp, L, film: str | None = None, tool: str | None = None) -> dict:
    """{make: [{item, label, how, maker, mark, own, size}], left: [{item, label, kind, why}]}. item: the thread key of what the row
    stands for; mark, own, size: shown()."""
    data, pictures = L.data, fp.pictures
    used, make, left, taken = names_used(data), [], [], set()

    def put(item, entry, why):
        row = {"item": item, "label": label(fp, entry)}
        if why:
            left.append({**row, "kind": why[0], "why": why[1]})
            return
        mark, own, size = shown(fp, L, entry)
        route = pictures.ready(fp, data, entry)["route"]
        make.append({**row, "how": stills.how(route), "maker": stills.of(route).name, "mark": mark, "own": own, "size": size,
                     "_first": first(fp, L, entry), "_gives": gives(fp, data, entry)})

    def for_entry(x):
        taken.add(x["id"])
        away = elsewhere(used, film, **{k: x.get(k) if isinstance(x.get(k), list) else [] for k in ("cast", "locations", "props", "scenes")})
        put(f"library:{x['id']}", x, (FILM, "it is for another film") if away else why_not(fp, L, x, tool))

    for kind, (book, key) in pictures.BOOKS.items():
        for name, one in (data["bible"].get(book) or {}).items():
            one = one or {}
            for gid, scenes in {guises.FIRST: None, **looks_worn(data, kind, name)}.items():
                if fp.picture_there(L, guises.file(data, one, gid)):
                    continue
                at = pictures.wanted_for(data, kind, name, gid)
                if at:
                    for_entry(at)
                    continue
                entry = pictures.entry_for(fp, data, kind, name, gid=gid)
                away = elsewhere(used, film, **{book: [name]}) if scenes is None else film is not None and all(sc.get("film") != film for sc in scenes)
                put(f"{kind}:{name}" + ("" if scenes is None else f"/{gid}"), entry, (FILM, "it is for another film") if away else
                    (NEEDS, "it is locked") if pictures.held(fp, one, gid) else
                    (NEEDS, "nothing is written about it yet") if not pictures.said_of(fp, data, kind, name, gid) else why_not(fp, L, entry, tool))
    for x in fp.library_of(data):
        if x.get("wanted") and x["id"] not in taken:
            for_entry(x)
    return {"make": order(make, left), "left": left}


def order(make: list[dict], left: list[dict]) -> list[dict]:
    """This PC's first, then the plan's, each picture after the ones it sends along. One whose cast or place gets no picture from
    this list goes to `left`."""
    out, waits, there = [], sorted(make, key=lambda x: x["how"] != stills.LOCAL), set()
    while turn := next((x for x in waits if set(x["_first"]) <= there), None):
        waits.remove(turn)
        out.append(turn)
        there.update(turn["_gives"])
    left += [{"item": x["item"], "label": x["label"], "kind": NEEDS, "why": needs(next(n for n in x["_first"] if n not in there))} for x in waits]
    return [{k: v for k, v in x.items() if not k.startswith("_")} for x in out]


def needs(name: str) -> str:
    return f"{name} has no picture yet, and it goes along with this one"


def mark(listed: dict) -> str:
    """The mark of all that one press makes, in order: another picture on the list, or another one of them, is another mark."""
    return hashlib.sha1("\n".join(f"{x['item']} {x['mark']}" for x in listed["make"]).encode()).hexdigest()[:16] if listed["make"] else ""


def take_up(fp, proj, row: dict, tool: str | None = None) -> tuple[str | None, str | None]:
    """One row's turn, with the world read anew: (its entry's id, None), or (None, why it is left out). What the press adds (the entry of
    a missing sheet or plate, a route, a prompt) is saved here."""
    pictures = fp.pictures
    with fp.ledger_lock(proj):
        L = fp.Ledger(str(proj)).load()
        kind, name, gid = guises.split(row["item"])
        gid = gid or guises.FIRST
        said = None
        if kind == "library":
            entry = next((x for x in fp.library_of(L.data) if x.get("id") == name), None)
            if entry is None:
                return None, "it was taken out of the library"
            if not entry.get("wanted"):
                return None, FILLED
        else:
            book, key = pictures.BOOKS[kind]
            one = (L.data["bible"].get(book) or {}).get(name)
            if one is None:
                return None, f"{name} is not in the world any more"
            if guises.row(one, gid) is None:
                return None, f"{name} does not have this look any more"
            if fp.picture_there(L, guises.file(L.data, one, gid)):
                return None, FILLED
            entry = pictures.wanted_for(L.data, kind, name, gid)
            if entry is None:
                lib = L.data.setdefault("library", [])
                rid, n = fp.next_id(lib, "r", L.data, "library_seq")
                entry = pictures.entry_for(fp, L.data, kind, name, rid, gid=gid)
                lib.append(entry)
                L.data["library_seq"] = n
                said = f"library {rid} wanted: {name}'s {key}{pictures.in_words(one, gid)}, route {entry['route']}"
        why = why_not(fp, L, entry, tool)
        if why:
            return None, why[1]
        if gone := first(fp, L, entry):
            return None, needs(gone[0])
        if shown(fp, L, entry)[1] != row["own"]:
            return None, CHANGED
        was = entry.get("route"), entry.get("prompt")
        entry.update(pictures.ready(fp, L.data, entry))
        if said is None and (entry.get("route"), entry.get("prompt")) != was:
            said = f"library {entry['id']} set: its route and prompt, from its own words"
        if said:
            L.save(said)
        return entry["id"], None
