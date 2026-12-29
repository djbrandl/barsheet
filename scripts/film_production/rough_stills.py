"""A shot's own picture, made from the shot's words: the one home of what its prompt says, of the library entry it is made through, and of the
list that "Generate Rough Stills" makes, one quick picture on this PC for every shot of a film that has none (wanted_run.py --rough).

The entry carries the shot's tag (names.shot_mark) and, when it is made on this PC, looks.ROUGH: half the size of its look, and called a rough
still where it is shown. Its `fills` is "shot:<id>": the save that brings the picture in (fp.record_still, fp ref fill) makes it the shot's
own, so no page has to be open for it. `over` is the version that was in use when it was asked for: another one put in meanwhile stays.
Nothing that a take sends is ever chosen from here: casting.py sends the pictures in use of the cast, the places and the props.
fp.py holds the ledger; every function takes that module as `fp`. Stdlib only."""
from __future__ import annotations

import copy
import re

from film_production import wanted_list
from film_production.core import guises, model, names, rows as rows_, shelf, stills

SHOT = "shot:"
STORYBOARD = "storyboard"
SIZES = {"ews": "Extreme wide", "wide": "Wide", "full": "Full figure", "mws": "Medium wide", "medium": "Medium", "mcu": "Medium close-up",
         "cu": "Close-up", "ecu": "Extreme close-up"}  # as the page's words.js says them
NOTHING = "nothing is written about it yet"
BOOKS = {"cast": "cast", "location": "locations", "prop": "props"}  # kind: the field of a library entry, and its book in the bible


# ----------------------------------------------------------------------------- what a shot's picture shows
def _said(sh: dict, key: str) -> str:
    return model.ADDED.sub("", " ".join(str(sh.get(key) or "").split()))


def who(data: dict, sc: dict, sh: dict) -> dict[str, list[str]]:
    """{cast, locations, props: the names the shot shows that are in the world}."""
    at = guises.place_of(sc, sh)
    shown = {"cast": sh.get("cast") or [], "locations": [at] if at else [], "props": guises.props_of(sh)}
    return {book: [n for n in dict.fromkeys(ns) if isinstance(n, str) and n in (data["bible"].get(book) or {})] for book, ns in shown.items()}


def about(sh: dict) -> str:
    """What the picture shows, from the shot's own properties: its size, lens and camera height, its action, where the camera stands."""
    size, lens = _said(sh, "size"), sh.get("lens")
    frame = [SIZES.get(size.lower(), size), f"{lens:g} mm" if isinstance(lens, (int, float)) and lens else "",
             f"camera {_said(sh, 'height')}" if _said(sh, "height") else ""]
    return ". ".join(x for x in (", ".join(x for x in frame if x), _said(sh, "action"), _said(sh, "staging")) if x).replace("..", ".")


def described(data: dict, sc: dict, sh: dict) -> list[str]:
    """Who and what is in the shot and where it is, in the world's words for the look they have in this scene."""
    its = who(data, sc, sh)
    return [f"{n}: {words}" for kind, book in BOOKS.items() for n in its[book]
            if (words := guises.words(guises.member(data, kind, n), guises.worn(data, sc, kind, n)))]


def first_words(data: dict, sc: dict, sh: dict) -> str:
    """The prompt a shot's picture starts from."""
    return "\n".join(re.sub(r"([^.!?])$", r"\1.", x.strip()) for x in (about(sh), *described(data, sc, sh)) if x.strip())


def told(data: dict, sc: dict, sh: dict) -> bool:
    """Whether anything is written that a picture could show: a size and a lens alone are not."""
    return bool(_said(sh, "action") or _said(sh, "staging") or described(data, sc, sh))


# ----------------------------------------------------------------------------- its entry
def begun(data: dict, sh: dict, local: bool = False) -> dict | None:
    """The picture that was asked for this shot and is not made yet; local: only one that this PC makes."""
    tag = names.shot_mark(sh["id"])
    return next((x for x in data.get("library") or [] if shelf.to_make(x) and x.get("kind") == "image" and tag in (x.get("tags") or [])
                 and (not local or stills.how(x.get("route")) == stills.LOCAL)), None)


def prompt_for(fp, data: dict, sc: dict, sh: dict, entry: dict | None) -> str:
    """The begun entry's own prompt while the shot is what it was written for; else from the start."""
    own = fp.krea_prompt.words_of(entry).strip() if entry and entry.get("about") == _about(fp, data, sc, sh) else ""
    return own or first_words(data, sc, sh)[:fp.PROMPT_MAX]


def _about(fp, data: dict, sc: dict, sh: dict) -> str:
    return (about(sh) or first_words(data, sc, sh).partition("\n")[0])[:fp.ABOUT_MAX].strip()


def route_of(fp, data: dict) -> str:
    """The world's picture model; this PC's where that one is used by hand."""
    route = (data.get("route") or {}).get("stills")
    return fp.looks.ROUTE if stills.how(route) in (None, stills.HAND) else route


def in_use(fp, sh: dict) -> str | None:
    return (fp.current(fp.slot("shot", sh, "board")) or {}).get("v")


def filled_in(fp, L, sc: dict, sh: dict, entry: dict, prompt: str) -> dict:
    """The entry as the shot is now, with this prompt."""
    data = L.data
    if prompt != entry.get("prompt"):
        entry.pop("prompt_fields", None)  # they were the words before
    entry.update({"about": _about(fp, data, sc, sh) or prompt.partition("\n")[0][:fp.ABOUT_MAX], "prompt": prompt, "scenes": [sc["id"]],
                  "fills": SHOT + sh["id"], "over": in_use(fp, sh), **who(data, sc, sh)})
    entry.pop("guises", None)
    for kind, book in BOOKS.items():  # as they are in the scene
        for n in entry[book]:
            guises.choose(entry, kind, n, guises.worn(data, sc, kind, n))
    marks = [STORYBOARD, names.shot_mark(sh["id"]), *([fp.looks.ROUGH] if stills.how(entry["route"]) == stills.LOCAL else [])]
    entry["tags"] = list(dict.fromkeys([*(entry.get("tags") or []), *marks]))
    return entry


def fresh(fp, route: str, rid: str = "") -> dict:
    return {"id": rid, "kind": "image", "tags": [], "about": "", "state": "draft", "date": fp.now(), "route": route}


def want(fp, L, sc: dict, sh: dict, prompt: str, entry: dict | None, route: str) -> dict:
    """The shot's wanted entry with this prompt: the one that was begun, else a new one in the library. The caller saves."""
    if entry is None:
        lib = L.data.setdefault("library", [])
        rid, n = fp.next_id(lib, "r", L.data, "library_seq")
        entry = fresh(fp, route, rid)
        lib.append(entry)
        L.data["library_seq"] = n
    return filled_in(fp, L, sc, sh, entry, prompt)


def cmd_want(fp, L, sc: dict, sh: dict, prompt: str | None) -> int:
    """fp shot P SCENE picture-want SHOT [--prompt T]: the shot's picture as a wanted entry. Nothing is made by it."""
    entry = begun(L.data, sh)
    prompt = prompt_for(fp, L.data, sc, sh, entry) if prompt is None else fp.free_text(prompt, "the prompt", fp.PROMPT_MAX)
    if not prompt:
        raise fp.refusal("Say what the picture shows.", "--prompt T")
    if entry:
        fp.check_unlocked("library", entry["id"], entry)
    was = copy.deepcopy(entry)
    entry = want(fp, L, sc, sh, prompt, entry, route_of(fp, L.data))
    if entry == was:
        print(f"library {entry['id']} is the picture of {sh['id']} already")
        return 0
    L.save(said := f"library {entry['id']} wanted: the picture of {sh['id']}, route {entry['route']}")
    print(said)
    return 0


def view(fp, L, sid: str) -> dict:
    """What the page's dialog opens with: {prompt, rough}. rough: it would be made on this PC."""
    sc, sh = next(((sc, sh) for sc in L.data["scenes"] for sh in sc["shots"] if sh["id"] == sid), (None, None))
    if sh is None:
        raise fp.UserError(f"there is no shot {sid}")
    entry = begun(L.data, sh)
    return {"prompt": prompt_for(fp, L.data, sc, sh, entry), "rough": stills.how(entry["route"] if entry else route_of(fp, L.data)) == stills.LOCAL}


def arrived(fp, L, entry: dict) -> str | None:
    """The picture of an entry that stands for a shot is there: it becomes the shot's own. What to add to the change's line; None: it stands
    for no shot."""
    if not str(entry.get("fills") or "").startswith(SHOT):
        return None
    sid, over = entry.pop("fills")[len(SHOT):], entry.pop("over", None)
    sh = next((sh for sc in L.data["scenes"] for sh in sc["shots"] if sh["id"] == sid), None)
    if sh is None:
        return "; its shot is not there any more, so it is in the library only"
    if (now := in_use(fp, sh)) and now != over:
        return "; its shot got another picture meanwhile, which stays"
    sl = fp.slot("shot", sh, "board")
    fp.new_version(L, sl, fp.abs_path(L, shelf.path(entry)), "a rough still" if fp.looks.is_rough(entry) else None)
    return "; it is its shot's picture now"


def files(fp, data: dict) -> set[str]:
    """The library's rough stills, by their paths."""
    return {shelf.path(x) for x in data.get("library") or [] if fp.looks.is_rough(x) and shelf.path(x)}


# ----------------------------------------------------------------------------- the list of one press
def shots_of(sc: dict) -> list[dict]:
    """The shots a scene has now, those added by hand beside its plan too; not the earlier ones."""
    mine, v = rows_.planned(sc), rows_.plan_in_use(sc).get("v")
    return [*mine, *(x for x in sc["shots"] if not any(x is y for y in mine) and x.get("beside_plan") == v)]


def without(fp, data: dict, film: str) -> list[tuple[dict, dict]]:
    """(scene, shot) of every shot of the film that has no picture of its own."""
    return [(sc, sh) for sc in fp.film_scenes(data, fp.find_film(data, film)) for sh in shots_of(sc) if in_use(fp, sh) is None]


def count(fp, data: dict, film: str) -> dict:
    """{shots: how many have no picture of their own, make: how many of them say what a picture could show}."""
    its = without(fp, data, film)
    return {"shots": len(its), "make": sum(told(data, sc, sh) for sc, sh in its)}


def _planned(fp, L, sc: dict, sh: dict) -> tuple[dict, str | None]:
    """(its entry as the press would write it, why it cannot be made)."""
    data, entry = L.data, begun(L.data, sh, local=True)
    draft = filled_in(fp, L, sc, sh, {**(entry or fresh(fp, fp.looks.ROUTE))}, prompt_for(fp, data, sc, sh, entry))
    if not told(data, sc, sh) and not (entry and fp.krea_prompt.words_of(entry).strip()):
        return draft, NOTHING
    why = wanted_list.why_not(fp, L, draft)
    return draft, why and why[1]


def rows(fp, L, film: str | None, tool: str | None = None) -> dict:
    """wanted_list.rows' shape, for the shots of a film."""
    if film is None:
        raise fp.refusal("Rough stills are made for one film.", "--film F")
    book, make, left = names.book(L.data), [], []
    for sc, sh in without(fp, L.data, film):
        row = {"item": SHOT + sh["id"], "label": names.in_words(book, SHOT + sh["id"], scene=True)}
        draft, why = _planned(fp, L, sc, sh)
        if why:
            left.append({**row, "kind": wanted_list.NEEDS, "why": why})
            continue
        mark, own, size = wanted_list.shown(fp, L, draft)
        make.append({**row, "how": stills.LOCAL, "maker": stills.of(draft["route"]).name, "mark": mark, "own": own, "size": size})
    return {"make": make, "left": left}


def take_up(fp, proj, row: dict, tool: str | None = None) -> tuple[str | None, str | None]:
    """wanted_list.take_up for a shot: its entry is written when its turn comes, so a list that is stopped leaves nothing behind."""
    with fp.ledger_lock(proj):
        L = fp.Ledger(str(proj)).load()
        sid = row["item"][len(SHOT):]
        sc, sh = next(((sc, sh) for sc in L.data["scenes"] for sh in sc["shots"] if sh["id"] == sid), (None, None))
        if sh is None:
            return None, "the shot was removed"
        if in_use(fp, sh) is not None:
            return None, wanted_list.FILLED
        draft, why = _planned(fp, L, sc, sh)
        if why:
            return None, why
        if wanted_list.shown(fp, L, draft)[1] != row["own"]:
            return None, wanted_list.CHANGED
        entry = want(fp, L, sc, sh, draft["prompt"], begun(L.data, sh, local=True), fp.looks.ROUTE)
        L.save(f"library {entry['id']} wanted: a rough still of {sid}")
        return entry["id"], None
