"""A shot's own picture, made from the shot's words: the one home of what its prompt says, of the library entry it is made through, and of the
list that "Generate Rough Stills" makes, one quick picture on this PC for every shot of a film that has none (wanted_run.py --rough).

The entry's `fills` is "shot:<id>": the save that brings the picture in (fp.record_still, fp ref fill) makes it the shot's own, so no page has
to be open for it, but only when the shot has no picture of its own then, or a rough still. A real one is replaced by the
director's press on that one shot alone: that consent goes with the start of its run (`onto`) and is kept nowhere. The entry never outlives its shot (keep), so a later shot of the same id gets none of it. `words` is the mark of the prompt when this file
wrote it (first_words): only that one is written anew when the shot changes, any other prompt stays.
Made on this PC the picture is a rough still: half the size of its look (looks.resolve). That is on record from the moment it is made: with
what made it (looks.made_rough), as the tag looks.ROUGH in the library, and as `rough` on the shot's version, which is what the pages read.
Nothing that a take sends is ever chosen from here: casting.py sends the pictures in use of the cast, the places and the props.
fp.py holds the ledger; every function takes that module as `fp`. Stdlib only."""
from __future__ import annotations

import copy
import hashlib
import re

from film_production import looks, shot_pictures, wanted_list
from film_production.core import base, guises, model, names, rows as rows_, shelf, stills

SHOT = "shot:"
STORYBOARD = "storyboard"
SIZES = {"ews": "Extreme wide", "wide": "Wide", "full": "Full figure", "mws": "Medium wide", "medium": "Medium", "mcu": "Medium close-up",
         "cu": "Close-up", "ecu": "Extreme close-up"}  # as the page's words.js says them
NOTHING = "nothing is written about it yet"
LIBRARY_ONLY = "it is in the library only"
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
def begun(data: dict, sid: str, local: bool = False) -> dict | None:
    """The picture that was asked for this shot and is not made yet; local: only one that this PC makes."""
    return next((x for x in data.get("library") or [] if x.get("fills") == SHOT + sid and shelf.to_make(x)
                 and (not local or stills.how(x.get("route")) == stills.LOCAL)), None)


def _mark(prompt: str) -> str:
    return hashlib.sha1(prompt.strip().encode()).hexdigest()[:16]


def typed(fp, entry: dict | None) -> str:
    """The prompt somebody wrote for the entry; "" when it has none, or the one this file wrote."""
    own = fp.krea_prompt.words_of(entry).strip() if entry else ""
    return "" if not own or entry.get("words") == _mark(own) else own


def rule_words(fp, data: dict, sc: dict, sh: dict) -> str:
    return first_words(data, sc, sh)[:fp.PROMPT_MAX].strip()


def prompt_for(fp, data: dict, sc: dict, sh: dict, entry: dict | None) -> str:
    """The begun entry's prompt when somebody wrote it; else the shot's own words as they are now."""
    return typed(fp, entry) or rule_words(fp, data, sc, sh)


def _about(fp, data: dict, sc: dict, sh: dict) -> str:
    return (about(sh) or first_words(data, sc, sh).partition("\n")[0])[:fp.ABOUT_MAX].strip()


def route_of(fp, data: dict) -> str:
    """The world's picture model; this PC's where that one is used by hand."""
    route = (data.get("route") or {}).get("stills")
    return fp.looks.ROUTE if stills.how(route) in (None, stills.HAND) else route


def its_own(fp, L, sc: dict, sh: dict) -> bool:
    """Whether the shot has a picture of its own that is no rough still: one that only the press on the shot itself replaces."""
    v = shot_pictures.Scene(fp, L.dir.resolve(), L.data, sc).board(sh)
    return bool(v) and not v.get("rough")


def filled_in(fp, L, sc: dict, sh: dict, entry: dict, prompt: str) -> dict:
    """The entry as the shot is now, with this prompt."""
    data = L.data
    if prompt != entry.get("prompt"):
        entry.pop("prompt_fields", None)  # they were the words before
    entry.pop("words", None)
    if prompt.strip() == rule_words(fp, data, sc, sh):
        entry["words"] = _mark(prompt)
    entry.update({"about": _about(fp, data, sc, sh) or prompt.partition("\n")[0][:fp.ABOUT_MAX], "prompt": prompt, "scenes": [sc["id"]],
                  "fills": SHOT + sh["id"], **who(data, sc, sh)})
    entry.pop("guises", None)
    for kind, book in BOOKS.items():  # as they are in the scene
        for n in entry[book]:
            guises.choose(entry, kind, n, guises.worn(data, sc, kind, n))
    entry["tags"] = list(dict.fromkeys([*(entry.get("tags") or []), STORYBOARD, names.shot_mark(sh["id"])]))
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
    entry = begun(L.data, sh["id"])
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
    """What the page's dialog opens with: {prompt, rough, replaces}. rough: it would be made on this PC. replaces: the shot has a real
    picture of its own, which the dialog's press puts this one in place of."""
    sc, sh = next(((sc, sh) for sc in L.data["scenes"] for sh in sc["shots"] if sh["id"] == sid), (None, None))
    if sh is None:
        raise fp.UserError(f"there is no shot {sid}")
    entry = begun(L.data, sid)
    return {"prompt": prompt_for(fp, L.data, sc, sh, entry), "rough": stills.how(entry["route"] if entry else route_of(fp, L.data)) == stills.LOCAL,
            "replaces": its_own(fp, L, sc, sh)}


def arrived(fp, L, entry: dict, onto: str | None = None) -> str | None:
    """The picture of an entry that stands for a shot is there: it becomes the shot's own, unless that has a real one now. onto: the shot whose
    own press made it, where it takes the place of a real one too; that stays among the shot's versions. What to add to the change's line; None:
    it stands for no shot."""
    if looks.made_rough(entry) and looks.ROUGH not in (tags := entry.setdefault("tags", [])):
        tags.append(looks.ROUGH)
    if not str(entry.get("fills") or "").startswith(SHOT):
        return None
    sid = entry.pop("fills")[len(SHOT):]
    entry.pop("words", None)
    sc, sh = next(((sc, sh) for sc in L.data["scenes"] for sh in sc["shots"] if sh["id"] == sid), (None, None))
    if sh is None:
        return f"; its shot is not there any more, so {LIBRARY_ONLY}"
    if onto != sid and its_own(fp, L, sc, sh):
        return f"; its shot has a picture of its own, which stays, so {LIBRARY_ONLY}"
    version = fp.new_version(L, fp.slot("shot", sh, "board"), fp.abs_path(L, shelf.path(entry)), "a rough still" if looks.made_rough(entry) else None)
    told_of(L.data, version)
    return "; it is its shot's picture now"


def told_of(data: dict, version: dict) -> None:
    """Mark a new version of a shot's own picture when its file is a rough still of the library, whoever put it there."""
    if version["path"] in quick(data):
        version["rough"] = True


def quick(data: dict) -> set[str]:
    """The files of the library that were made as rough stills."""
    return {t["path"] for x in data.get("library") or [] for t in shelf.takes(x) if looks.made_rough(t)}


def keep(L, free) -> None:
    """Before a save: what is wanted for a shot that is not there any more goes with it, when this PC would make it, and is a wanted picture of
    the library like any other when not. free(L, entry): refuses when something holds the entry."""
    shots = {SHOT + sh["id"] for sc in L.data["scenes"] for sh in sc["shots"]}
    for x in [x for x in L.data.get("library") or [] if str(x.get("fills") or "").startswith(SHOT) and shelf.to_make(x) and x["fills"] not in shots]:
        if stills.how(x.get("route")) == stills.LOCAL and _free(L, x, free):
            L.data["library"] = [y for y in L.data["library"] if y is not x]
            continue
        mark = names.shot_mark(x.pop("fills")[len(SHOT):])
        x.pop("words", None)
        x["tags"] = [t for t in x.get("tags") or [] if t != mark]


def _free(L, entry: dict, free) -> bool:
    at = f"library:{entry['id']}"
    if any(isinstance(x, dict) and x.get("item") == at for k in ("flags", "reports") for x in L.data.get(k) or []):
        return False
    try:
        free(L, entry)
    except base.UserError:
        return False
    return True


def let_go(fp, proj, rid: str) -> None:
    """The rough still of an entry was not made: the entry goes, and its shot just has no picture still. One whose prompt somebody wrote stays:
    it was wanted before the press. Never raises."""
    try:
        with fp.ledger_lock(proj):
            L = fp.Ledger(str(proj)).load()
            x = next((x for x in fp.library_of(L.data) if x.get("id") == rid), None)
            if x is None or not shelf.to_make(x) or typed(fp, x) or not _free(L, x, fp.check_ref_free):
                return
            L.data["library"] = [y for y in L.data["library"] if y is not x]
            L.save(f"library {rid} removed: its rough still was not made")
    except (fp.UserError, fp.LedgerError, OSError) as e:
        print(f"library {rid} stays wanted: {str(e).splitlines()[0]}")


# ----------------------------------------------------------------------------- the list of one press
def shots_of(sc: dict) -> list[dict]:
    """The shots a scene has now, those added by hand beside its plan too; not the earlier ones."""
    mine, v = rows_.planned(sc), rows_.plan_in_use(sc).get("v")
    return [*mine, *(x for x in sc["shots"] if not any(x is y for y in mine) and x.get("beside_plan") == v)]


def without(fp, L, film: str) -> list[tuple[dict, dict]]:
    """(scene, shot) of every shot of the film that has no picture of any kind (shot_pictures.py), as the film's page counts them."""
    home, out = L.dir.resolve(), []
    for sc in fp.film_scenes(L.data, fp.find_film(L.data, film)):
        seen = shot_pictures.Scene(fp, home, L.data, sc)
        out += [(sc, sh) for sh in shots_of(sc) if seen.bare(sh)]
    return out


def count(fp, L, film: str) -> dict:
    """{shots: how many have no picture, make: how many of them can be made: something is written that it could show}."""
    its = without(fp, L, film)
    return {"shots": len(its), "make": sum(told(L.data, sc, sh) or bool(typed(fp, begun(L.data, sh["id"], local=True))) for sc, sh in its)}


def _planned(fp, L, sc: dict, sh: dict) -> tuple[dict, str | None]:
    """(its entry as the press would write it, why it cannot be made)."""
    data, entry = L.data, begun(L.data, sh["id"], local=True)
    draft = filled_in(fp, L, sc, sh, {**(entry or fresh(fp, fp.looks.ROUTE))}, prompt_for(fp, data, sc, sh, entry))
    if not told(data, sc, sh) and not typed(fp, entry):
        return draft, NOTHING
    why = wanted_list.why_not(fp, L, draft)
    return draft, why and why[1]


def rows(fp, L, film: str | None, tool: str | None = None) -> dict:
    """wanted_list.rows' shape, for the shots of a film; typed: its prompt was written for it, and is not the shot's own words."""
    if film is None:
        raise fp.refusal("Rough stills are made for one film.", "--film F")
    book, make, left = names.book(L.data), [], []
    for sc, sh in without(fp, L, film):
        row = {"item": SHOT + sh["id"], "label": names.in_words(book, SHOT + sh["id"], scene=True)}
        draft, why = _planned(fp, L, sc, sh)
        if why:
            left.append({**row, "kind": wanted_list.NEEDS, "why": why})
            continue
        mark, own, size = wanted_list.shown(fp, L, draft)
        make.append({**row, "how": stills.LOCAL, "maker": stills.of(draft["route"]).name, "mark": mark, "own": own, "size": size, "typed": bool(typed(fp, draft))})
    return {"make": make, "left": left}


def take_up(fp, proj, row: dict, tool: str | None = None) -> tuple[str | None, str | None]:
    """wanted_list.take_up for a shot: its entry is written when its turn comes, and let_go takes it out again when the picture is not
    made, so a list that is stopped or fails leaves nothing behind for "Generate All Pictures"."""
    with fp.ledger_lock(proj):
        L = fp.Ledger(str(proj)).load()
        sid = row["item"][len(SHOT):]
        sc, sh = next(((sc, sh) for sc in L.data["scenes"] for sh in sc["shots"] if sh["id"] == sid), (None, None))
        if sh is None:
            return None, "the shot was removed"
        if not shot_pictures.Scene(fp, L.dir.resolve(), L.data, sc).bare(sh):
            return None, wanted_list.FILLED
        draft, why = _planned(fp, L, sc, sh)
        if why:
            return None, why
        if wanted_list.shown(fp, L, draft)[1] != row["own"]:
            return None, wanted_list.CHANGED
        entry = want(fp, L, sc, sh, draft["prompt"], begun(L.data, sid, local=True), fp.looks.ROUTE)
        L.save(f"library {entry['id']} wanted: a rough still of {sid}")
        return entry["id"], None
