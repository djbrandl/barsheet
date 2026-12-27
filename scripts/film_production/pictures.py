"""Making the pictures a world still wants: the entry for a sheet or plate that is missing, the candidates of a wanted
picture and which one is kept, and a new look made from a picture that is there. fp.py holds the ledger, its rules and the
command's arguments (fp picture ...); every function that writes takes that module as `fp`.

On a library entry:
  fills       "cast:Ada" or "location:Hall": what fills the entry also becomes that sheet or plate, if it has none
  candidates  [{id: c01, path, date, made_with, label?, removed?}]: pictures made to choose from; none is a library entry, and
              the one in use is the one whose file the entry has
  parent      {of: "library:r005", path, change, sheet_of?: "Ada"}: the picture this one is a change of, and whose sheet it was
Stdlib only, but for the size of a parent picture."""
from __future__ import annotations

import hashlib
import json
import re

from film_production.core import stills

BOOKS = {"cast": ("cast", "sheet"), "location": ("locations", "plate")}  # kind: its book in the bible, its picture
ROLES = {"cast": "character", "location": "location"}  # what its picture is for a job: the tag that "Add to library" gives it
FOLDER = "refs/candidates"
SHOT_TAG = "shot-"  # names.shot_mark: the tag of a picture made for one shot
SET, FACE = "reference-set", "face"  # tags: a picture of the set planned for one member or place, and the face of the set
MANY = 4  # how many are made to choose from
MOST = 12  # at most, in one press
CHANGE_MAX = 1500
KEEP_REST = "Keep everything that is not named here as it is in the picture."
# The Krea 2 Identity Edit: its LoRA, by how the file's name starts, the first that is on this PC; and the one to name when none is. The
# rest of its graph is krea_edit.py's.
EDIT_LORAS, EDIT_LORA = ("krea2_identity_edit_v1_2", "krea2_identity_edit"), "krea2_identity_edit_v2.safetensors"
EDIT_SAMPLER = {"steps": 10, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple"}
EDIT_SIDE = 1280  # its longest side
EDIT_READS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
EDIT_TITLE = "the settings for changing a picture"
REPAINT = 0.6  # the share of a picture that one like it repaints


# ----------------------------------------------------------------------------- reading an entry
def listed(entry) -> list[dict]:
    """An entry's candidates that name a file, whatever else is written there."""
    rows = entry.get("candidates") if isinstance(entry, dict) else None
    return [x for x in rows if isinstance(x, dict) and isinstance(x.get("id"), str) and isinstance(x.get("path"), str)
            and x["path"].strip()] if isinstance(rows, list) else []


def of_id(entry, cid):
    return next((x for x in listed(entry) if x["id"] == cid), None)


def removed(fp, L) -> set:
    """The files of pictures that were removed from the ones to choose from, where nothing else in the world is that file:
    they stay on this PC."""
    data = L.data
    used = [x.get("path") for x in fp.library_of(data) if not x.get("wanted")] + [
        x.get(key) for book, key in BOOKS.values() for x in (data["bible"].get(book) or {}).values() if isinstance(x, dict)]
    gone = {c["path"] for x in fp.library_of(data) for c in listed(x) if c.get("removed") is True}
    return {fp.abs_path(L, p).resolve() for p in gone - {x for x in used if isinstance(x, str)}}


def in_use(entry) -> str | None:
    """The candidate that is the entry's picture."""
    return None if entry.get("wanted") else next((x["id"] for x in listed(entry) if x["path"] == entry.get("path")), None)


def fills(entry) -> tuple[str, str] | None:
    """(cast | location, its name) of what an entry's picture becomes; None when it is for the library alone."""
    kind, _, name = str((entry or {}).get("fills") or "").partition(":")
    return (kind, name) if kind in BOOKS and name else None


def parent(entry) -> dict | None:
    p = (entry or {}).get("parent")
    return p if isinstance(p, dict) and isinstance(p.get("path"), str) and p["path"].strip() else None


def wanted_for(data, kind: str, name: str) -> dict | None:
    """The wanted entry that already stands for a sheet or plate."""
    return next((x for x in data.get("library") or [] if x.get("wanted") and fills(x) == (kind, name)), None)


def of(fp, L, kind: str, name: str) -> tuple[list[dict], dict | None]:
    """(the pictures of a cast member or place, the one in use): the library's pictures that show them, the one in use first, then
    those that are there, then those still to be made. One made for a shot is the shot's, and is not among them."""
    book, key = BOOKS[kind]
    path = ((L.data["bible"].get(book) or {}).get(name) or {}).get(key)
    its = [x for x in fp.library_of(L.data) if x.get("kind") == "image" and name in fp.links(x, book)
           and not any(str(t).startswith(SHOT_TAG) for t in x.get("tags") or [])]
    used = next((x for x in fp.library_of(L.data) if path and x.get("path") == path and not x.get("wanted")), None)
    return [*([used] if used else []), *(x for x in its if x is not used and not x.get("wanted")), *(x for x in its if x.get("wanted"))], used


def has_set(fp, data, kind: str, name: str) -> bool:
    """Whether the library holds pictures planned as the reference set of a cast member or place, made or not."""
    return any(SET in (x.get("tags") or []) and name in fp.links(x, BOOKS[kind][0]) for x in fp.library_of(data))


def faces(data, name: str) -> list[dict]:
    """The pictures of a cast member's face alone, made: what every other picture of them is matched to."""
    return [x for x in data.get("library") or [] if FACE in (x.get("tags") or []) and x.get("cast") == [name]
            and x.get("kind") == "image" and not x.get("wanted")]


def edits(fp, entry) -> bool:
    """Whether an entry is made on this PC from its parent picture, not from words alone."""
    return parent(entry) is not None and entry.get("route") == fp.looks.ROUTE


def edit_size(file) -> dict:
    """The size of an edit: the shape of the picture it starts from, at most EDIT_SIDE long and no side under 256 where the
    shape allows it, each a multiple of 32."""
    from PIL import Image
    with Image.open(file) as im:
        w, h = im.size
    k = min(max(1.0, 256 / min(w, h)), EDIT_SIDE / max(w, h))
    return {x: max(64, round(n * k / 32) * 32) for x, n in (("width", w), ("height", h))}


def edit_recipe(fp, file) -> dict:
    """The recipe of an edit, as a look is written: the guide's build, the edit LoRA, its sampler."""
    g = fp.looks.GUIDE
    return {**g, "prompts": {"positive": "", "negative": ""}, "sampler": dict(EDIT_SAMPLER), "size": edit_size(file),
            "loras": [{"path": fp.looks.lora_named(fp.comfy_home(), EDIT_LORAS) or EDIT_LORA, "strength": 1.0, "on": True}]}


def look_for(fp, L, entry) -> dict:
    """The look an entry is made with, as looks.resolve gives it: an edit has the edit route's own."""
    if not edits(fp, entry):
        return fp.looks.resolve(L.data, entry)
    file = fp.abs_path(L, parent(entry)["path"])
    try:
        recipe = edit_recipe(fp, file)
    except (OSError, ValueError):
        recipe = {**fp.looks.GUIDE, "size": {}}  # its picture does not read: blocked() says so
    return {"recipe": recipe, "id": None, "title": EDIT_TITLE, "source": "edit", "of": parent(entry).get("of")}


def blocked(fp, L, entry) -> list[str]:
    """Why an edit cannot start from its parent picture."""
    if not edits(fp, entry):
        return []
    p = parent(entry)["path"]
    file = fp.abs_path(L, p)
    if not file.is_file():
        return [f"The picture it starts from, {p}, is not there any more."]
    if file.suffix.lower() not in EDIT_READS:
        return [f"The picture it starts from is a {file.suffix.lstrip('.') or 'file without an ending'}, which the edit on "
                "this PC does not read. Make it by hand, or save the picture as PNG."]
    try:
        edit_size(file)
    except (OSError, ValueError):
        return [f"The picture it starts from, {p}, does not read as a picture."]
    return []


def words_alone(fp, data, entry) -> str | None:
    """Why this picture is not made by a model that takes words only, as the one on this PC: its design belongs to a real game or
    world. The edit of its own real picture is no such case."""
    if parent(entry):
        return None
    for name, x in real_ones(fp, data, entry):
        return (f"{name} is from {fp.real_designs.source(x)}, and a picture made on this PC takes words only, which would make up another "
                "design. " + ("Make it by hand, with its source pictures." if fp.real_designs.pictured(data, x) else
                              "It has no source picture yet: add one, then make it by hand."))
    return None


def real_ones(fp, data, entry) -> list[tuple[str, dict]]:
    """(name, what holds the mark) of the real designs a picture shows, that words alone would make up."""
    rd, what = fp.real_designs, fills(entry)
    named = [(what[1], (data["bible"].get(BOOKS[what[0]][0]) or {}).get(what[1]))] if what else []
    own = [(n, x) for n, x in [(f"Library {entry.get('id')}", entry), *named] if rd.source(x)]
    others = [(n, x) for book, _ in BOOKS.values() for n in fp.links(entry, book)
              if rd.source(x := (data["bible"].get(book) or {}).get(n)) and not rd.pictured(data, x)]
    return [*own, *others]


# ----------------------------------------------------------------------------- the style (styles.py)
def style_of(fp, data, entry) -> tuple[dict | None, str, str | None]:
    """styles.chosen for a picture. One that is a change of another picture keeps the style it starts from, unless it has a
    style of its own."""
    if parent(entry) and not entry.get("style"):
        return None, "picture", None
    return fp.styles.chosen(data, fp.looks.film_of(data, entry), entry)


def sent_words(fp, L, entry) -> str:
    """An entry's prompt as it goes out: with the style in use, and its example pictures named when they go along. A model that it is
    sent to is told what each picture is too: nobody is there to attach them."""
    style, m = style_of(fp, L.data, entry)[0], stills.away(entry.get("route"))
    refs = [what for what, _ in fp.hand_references(L, entry)] if m or (
        fp.styles.refs(style) and stills.takes_pictures(entry.get("route"))) else []
    said = fp.styles.applied(fp.krea_prompt.words_of(entry).strip(), style, sum(x.startswith(fp.STYLE_ONLY) for x in refs))
    return m.words(said, [told(fp, x) for x in refs]) if m else said


def told(fp, what: str) -> str:
    """What a reference picture (fp.hand_references) is, as a model is told it: no name of a file or an entry."""
    for start, said in ((fp.STYLE_ONLY, "an example of the art style only"), ("source picture", "how the real design looks")):
        if what.startswith(start):
            return said
    return re.sub(r"'s (sheet|plate)$", lambda m: f", {'the whole figure' if m[1] == 'sheet' else 'the place'}", what)


def style_mark(fp, data, entry) -> dict:
    """{style: {id, title, plain}} for what made a picture, plain: its prompt before the style; {} with none."""
    style = style_of(fp, data, entry)[0]
    return {"style": {"id": style["id"], "title": style.get("title"), "plain": fp.krea_prompt.words_of(entry).strip()}} if style else {}


def plain_of(made: dict) -> str:
    """The prompt a picture was made with, before a style or the names of its reference pictures were added."""
    style = made.get("style") if isinstance(made.get("style"), dict) else {}
    text = made.get("plain") or style.get("plain") or made.get("prompt")
    return text if isinstance(text, str) else ""


def same_style(fp, data, src: dict, entry: dict) -> None:
    """Another like `src` has the style that one was made with: its own choice, where the one in use is another by now."""
    made = src["made_with"] if isinstance(src.get("made_with"), dict) else {}
    was = (made.get("style") or {}).get("id") if isinstance(made.get("style"), dict) else None
    now_ = (style_of(fp, data, entry)[0] or {}).get("id")
    if was != now_:
        entry["style"] = was if was in fp.styles.held(data) else fp.styles.OFF


# ----------------------------------------------------------------------------- what a picture is made from, and its mark
def plan(fp, L, entry, like: str | None = None) -> tuple[dict, str, dict | None, dict | None]:
    """(the look, the prompt, edit, start) of an entry's picture; like: one of its candidates to start from, whose own words,
    look and settings it takes."""
    looks = fp.looks
    look, prompt = {**look_for(fp, L, entry), **style_mark(fp, L.data, entry)}, sent_words(fp, L, entry)
    edit = {"of": parent(entry).get("of"), "path": parent(entry)["path"]} if edits(fp, entry) else None
    if not like:
        return look, prompt, edit, None
    c = of_id(entry, like)
    if c is None:
        raise fp.refusal(f"Library {entry['id']} has no picture {like}.")
    made = looks.made_with(c)
    if not made:
        raise fp.refusal(f"How {like} was made is not on record, so none like it can be made.")
    recipe, was = looks.look_of(made["recipe"]), looks.as_dict(made.get("start"))
    steps = was.get("steps") or looks.as_dict(recipe.get("sampler")).get("steps") or 1
    start = {"of": like, "path": c["path"], "denoise": REPAINT, "steps": steps}
    recipe["sampler"] = {**recipe["sampler"], "steps": min(100, round(steps / REPAINT)), "denoise": REPAINT}
    edit = looks.as_dict(made.get("edit")) or None
    return {**{k: looks.as_dict(made.get("look")).get(k) for k in ("id", "title", "source", "of")}, "recipe": recipe,
            **({"style": made["style"]} if made.get("style") else {})}, \
        str(made.get("prompt") or prompt), edit, start


def mark(fp, planned: tuple) -> str:
    """What a page shows of a picture to be made (looks.mark), with the pictures it starts from. Every press that makes one
    sends the mark back; a press whose mark is another one now starts nothing."""
    look, prompt, *starts = planned
    said, paths = fp.looks.mark(look, prompt), [x["path"] for x in starts if x]
    return hashlib.sha1(json.dumps([said, *paths]).encode()).hexdigest()[:16] if paths else said


def page_mark(fp, L, entry) -> str:
    """mark() of a wanted picture as its press would make it, whichever model that is."""
    entry = ready(fp, L.data, entry)
    return sending_mark(sending(fp, L, entry)) if stills.away(entry["route"]) else mark(fp, plan(fp, L, entry))


# ----------------------------------------------------------------------------- one that is sent away (picture_send.py)
def shape_of(text) -> float | None:
    """16:9 as width over height."""
    m = re.fullmatch(r"([1-9]\d*):([1-9]\d*)", str(text or ""))
    return int(m[1]) / int(m[2]) if m else None


def sending(fp, L, entry) -> dict:
    """What would be sent for a picture that is made elsewhere: {route, prompt, references: [{what, path}], size, aspect, width,
    height, usd}. Its shape is its own choice, else that of the picture it changes, else the world's."""
    m, own = stills.away(entry["route"]), entry.get("sent_as") or {}
    refs = fp.hand_references(L, entry)
    size, aspect = own.get("size") if own.get("size") in m.sizes else m.size, own.get("aspect") if own.get("aspect") in m.aspects else None
    shape = shape_of(aspect)
    if shape is None and parent(entry):
        aspect = "as the picture it changes"
        try:
            now = edit_size(fp.abs_path(L, parent(entry)["path"]))
            shape = now["width"] / now["height"]
        except (OSError, ValueError):
            shape = 1.0  # sending_blocked() says that it does not read
    if shape is None:
        aspect = (L.data.get("format") or {}).get("aspect") or "16:9"
        shape = shape_of(aspect) or 16 / 9
    aspect, shape = m.shape(aspect, shape)
    w, h = m.frame(size, shape)
    return {"route": m.route, "prompt": sent_words(fp, L, entry), "references": [{"what": what, "path": fp.store_path(L, f)} for what, f in refs],
            "size": size, "aspect": aspect, "width": w, "height": h, "usd": m.price(size, len(refs))}


def sending_mark(x: dict) -> str:
    return hashlib.sha1(json.dumps(x, sort_keys=True).encode()).hexdigest()[:16]


def sending_blocked(fp, L, entry, x: dict) -> list[str]:
    """Why a picture that is sent away cannot be asked for as it stands."""
    m, out = stills.away(entry["route"]), []
    if not x["prompt"].strip():
        out.append(f"Library {entry['id']} has no prompt yet. Write one first.")
    if m.prompt_max and len(x["prompt"]) > m.prompt_max:
        out.append(f"The prompt is {len(x['prompt'])} characters, and {m.name} takes at most {m.prompt_max}.")
    out += [f"{name} is from {fp.real_designs.source(one)}, and it has no source picture yet: add one first, or another design would be made up."
            for name, one in real_ones(fp, L.data, entry) if not parent(entry) and not fp.real_designs.pictured(L.data, one)]
    if parent(entry) and [y["what"] for y in x["references"]][:1] != ["the picture to change"]:
        out.append(f"The picture it starts from, {parent(entry)['path']}, is not there any more, or is no picture.")
    if len(x["references"]) > m.most_pictures:
        out.append(f"{len(x['references'])} reference pictures go along, and {m.name} takes at most {m.most_pictures}. Take a cast member or a place off it, or make it another way.")
    out += [f"{m.name} does not take {y['path']}: it reads {', '.join(e[1:] for e in m.picture_exts)}." for y in x["references"]
            if not y["path"].lower().endswith(m.picture_exts)]
    return out


def on_plan(fp, L, entry) -> dict | None:
    """For a picture that would be made by hand: the press that has a model make it on the director's plan instead, {route, name, where, mark,
    blocked: why not}; None when no model does."""
    m = stills.on_plan()
    if m is None:
        return None
    to = ready(fp, L.data, {**entry, "route": m.route})
    x = sending(fp, L, to)
    return {"route": m.route, "name": m.name, "where": m.where, "mark": sending_mark(x), "blocked": sending_blocked(fp, L, to, x)}


def maker_said(made: dict) -> str:
    """Who made a picture, in the change's line."""
    seed = ((made.get("recipe") or {}).get("sampler") or {}).get("seed")
    m = stills.of(made.get("route"))
    return f"a local render, seed {seed}" if seed is not None else m.name if m else "a run"


def spent(L, cost: dict | None) -> str:
    """Put what a picture cost with the world's costs; what to add to the change's line. It stays there, whatever becomes of the
    picture, and its `request_id` says that the request is accounted for."""
    if not cost:
        return ""
    if all(c.get("request_id") != cost["request_id"] for c in L.data["costs"]):
        L.data["costs"].append(cost)
    return f", ${cost['usd']:.4f}"


# ----------------------------------------------------------------------------- the entry for a missing sheet or plate
def entry_for(fp, data, kind: str, name: str, rid: str = "r000", route: str | None = None, shows: str | None = None) -> dict:
    """The wanted entry for a picture of a cast member or place, its prompt written from their own words: the sheet or plate,
    or what `shows` says it shows of them. It is made by `route`, else the way the world's pictures are; a real design by a model
    that takes its source pictures along."""
    book, key = BOOKS[kind]
    one = (data["bible"].get(book) or {}).get(name) or {}
    if not route:
        route = (data.get("route") or {}).get("stills")
        route = route if stills.of(route) else fp.looks.ROUTE
        route = stills.with_pictures(route) if fp.real_designs.source(one) else route
    entry = {"id": rid, "kind": "image", "wanted": True, "tags": [ROLES[kind]], "about": f"{name}'s {key}",
             "cast": [], "locations": [], "scenes": [], "state": "draft", "date": fp.now(),
             "route": route, "fills": f"{kind}:{name}"}
    entry[book] = [name]
    if shows:
        entry.update(about=shows, name=shows[:80])
        del entry["fills"]  # its prompt opens with what it shows, not as a sheet or plate does
        fields = words(fp, data, entry)
        if kind == "cast":
            fields = {**{k: v for k, v in fp.krea_prompt.OPENS[kind].items() if k != "camera"}, **fields}
        say(fp, entry, fields)
    else:
        write(fp, data, entry)
    return entry


def added(fp, L, kind: str, name: str, one: dict, rid: str, shows: str, route: str | None) -> dict:
    """One more picture of a cast member or place. A sheet or plate, or the first picture they have, becomes the one in use
    when none is by then."""
    entry = entry_for(fp, L.data, kind, name, rid, route, shows)
    entry.pop("fills", None)
    if fp.state_of(one) != "locked" and (not shows or not fp.picture_there(L, one.get(BOOKS[kind][1])) and not wanted_for(L.data, kind, name)):
        entry["fills"] = f"{kind}:{name}"
    return entry


def let_go(fp, L, entry) -> str:
    """Before a picture leaves the library: whoever has it in use has none then. What to add to the change's line."""
    out = ""
    for kind, (book, key) in BOOKS.items():
        for name, one in (L.data["bible"].get(book) or {}).items():
            if entry.get("path") and isinstance(one, dict) and one.get(key) == entry["path"]:
                fp.check_unlocked(kind, name, one, [key])
                was = dict(one)
                del one[key]
                fp.mark_picture(L, one, key)
                fp.check_real_kept(L.data, kind, name, was, one)
                out += f"; {name} has no {key} now"
    return out


def words(fp, data, entry) -> dict:
    """The nine fields an entry without a prompt would be sent with, from what the world says of it."""
    return fp.krea_prompt.text_of(fp.krea_fields(data, entry)[0])


def write(fp, data, entry) -> bool:
    """Give an entry without a prompt the one its words make; whether it did."""
    if fp.krea_prompt.words_of(entry).strip():
        return False
    fields = words(fp, data, entry)
    if not fields:
        return False
    say(fp, entry, fields)
    return True


def say(fp, entry, fields: dict) -> None:
    """Make these fields an entry's prompt."""
    entry["prompt"] = fp.krea_prompt.join(fields)
    if entry.get("route") == fp.looks.ROUTE:
        entry["prompt_fields"] = fields


def ready(fp, data, entry) -> dict:
    """A copy of a wanted entry as the press that makes it does: on this PC, or by the provider's model it is on; with a prompt from
    its words if it has none."""
    out = {**entry, "route": entry["route"] if stills.away(entry.get("route")) else fp.looks.ROUTE}
    write(fp, data, out)
    return out


def said_of(fp, data, kind: str, name: str) -> bool:
    """Whether the world says anything of a cast member or place that a picture could be made from."""
    one = (data["bible"].get(BOOKS[kind][0]) or {}).get(name)
    about = one.get("about") if isinstance(one, dict) else None
    return isinstance(about, str) and bool(about.strip())


def fill(fp, L, entry, before: str | None = None) -> str:
    """Make an entry's new picture the sheet or plate it stands for; what to add to the change's line. One that is there is
    never replaced, except the one that came from this entry (`before`: the entry's file until now)."""
    what = fills(entry)
    if not what:
        return ""
    kind, name = what
    book, key = BOOKS[kind]
    one = (L.data["bible"].get(book) or {}).get(name)
    if not isinstance(one, dict):
        return f"; {name} is not in the world any more, so it is in the library only"
    if fp.state_of(one) == "locked":
        return f"; {name} is locked, so the {key} is not changed"
    if fp.picture_there(L, one.get(key)) and not (before and one[key] == before):
        return f"; {name} has another {key}, which stays"
    was, old = {k: v for k, v in one.items() if before or k != key}, one.get(key)
    one[key] = entry["path"]
    fp.mark_picture(L, one, key)
    fp.check_real_kept(L.data, kind, name, was, one)
    return f"; it is {name}'s {key}" + fp.casting.arrived(fp, L, kind, name, old)


# ----------------------------------------------------------------------------- candidates
def record(fp, proj, rid: str, file, made: dict, label: str | None = None, cost: dict | None = None) -> str:
    """Runner hook: a picture made to choose from joins its entry, whatever happened to the entry meanwhile. cost: as fp.record_still's.
    Never raises."""
    try:
        with fp.ledger_lock(proj):
            L = fp.Ledger(str(proj)).load()
            entry = fp.find_ref(L.data, rid)
            stored = fp.store_path(L, file)
            sha1, size, _ = fp.facts(file)
            cid = add(entry, {"path": stored, "sha1": sha1, "bytes": size, "date": fp.now(), "made_with": made, **({"label": label} if label else {})})
            L.save(f"library {rid} candidate {cid} made by {maker_said(made)}: {stored}{spent(L, cost)}")
            return f"ledger: library {rid} candidate {cid} registered (draft): {stored}"
    except (fp.UserError, fp.LedgerError, OSError) as e:
        return f"ledger: {str(e).splitlines()[0]}; the picture is not registered"


def add(entry: dict, row: dict) -> str:
    rows = entry["candidates"] = entry["candidates"] if isinstance(entry.get("candidates"), list) else []
    used = [int(m[1]) for x in listed(entry) if (m := re.fullmatch(r"c(\d{1,6})", x["id"]))]
    seq = entry.get("candidates_seq")
    entry["candidates_seq"] = n = max([seq if isinstance(seq, int) else 0, *used]) + 1
    rows.append({"id": f"c{n:02d}", **row})
    return f"c{n:02d}"


def _candidate(fp, entry, cid) -> dict:
    hit = of_id(entry, cid)
    if hit is None:
        raise fp.refusal(f"Library {entry['id']} has no picture {cid} to choose from.")
    return hit


def keep(fp, L, entry, cid) -> str:
    """Make a candidate the entry's file, in place of the one it has. The others stay to choose from; a file that was no
    candidate becomes one, so nothing is lost."""
    rid, c = entry["id"], _candidate(fp, entry, cid)
    fp.check_unlocked("library", rid, entry)
    before = None if entry.get("wanted") else entry.get("path")
    if before == c["path"]:
        raise fp.refusal(f"Library {rid} is {cid} already.")
    if before:
        job = fp.run_used(L).get(("library", rid))
        if job:
            raise fp.refusal(f"Library {rid} was used by a run of job {job}, so its picture stays. Ask for another like it.")
        if all(x["path"] != before for x in listed(entry)):
            add(entry, {**{k: entry[k] for k in ("path", "sha1", "bytes") if k in entry}, "date": fp.now(), "made_with": entry.get("made_with")})
        if fp.state_of(entry) != "draft":
            entry["state"] = "draft"  # what was tested was the other picture
    f = fp.need_file(L, c["path"])
    fp.library_file(L, L.data["library"], entry, f)
    entry.pop("wanted", None)
    entry.pop("look", None)
    entry.pop("style", None)
    c.pop("removed", None)
    if isinstance(c.get("made_with"), dict):
        entry["made_with"] = c["made_with"]
    else:
        entry.pop("made_with", None)
    return f"library {rid} is {cid} now: {entry['path']}" + fill(fp, L, entry, before)


def remove(fp, entry, cid, off: bool) -> str:
    c = _candidate(fp, entry, cid)
    if off and in_use(entry) == cid:
        raise fp.refusal(f"Library {entry['id']} is {cid} now. Use another one instead first.")
    if off:
        c["removed"] = True
    else:
        c.pop("removed", None)
    return f"library {entry['id']} candidate {cid} " + ("removed; its file stays" if off else "is back")


# ----------------------------------------------------------------------------- a new version of a picture that is there
def new_look(fp, L, of: str, change: str, route: str, seen: str | None = None) -> dict:
    """A wanted picture that is a change of one of the library's; a cast member's sheet that is not in the library yet is put
    there first. The parent stays as it is, locked or not. seen: the parent picture the page showed."""
    kind, _, name = of.partition(":")
    change = fp.free_text(change or "", "the change", CHANGE_MAX)
    if not change:
        raise fp.refusal("Say what is different in the new picture.")
    if not stills.of(route) and route != stills.BY_HAND:
        raise fp.refusal(f"A new version is made with one of: {', '.join([*stills.STILLS, stills.BY_HAND])}.")
    people = L.data["bible"].get("cast") or {}
    if kind == "cast":
        src, whose = None, name
        if name not in people:
            raise fp.refusal(f"There is no cast member {name} in this world.")
        path = (people[name] or {}).get("sheet")
    elif kind == "library":
        src = fp.find_ref(L.data, name)
        if src.get("kind") != "image" or src.get("wanted"):
            raise fp.refusal(f"Library {name} is not a picture that is there.")
        path = src.get("path")
        whose = next((n for n, x in people.items() if isinstance(x, dict) and path and x.get("sheet") == path), None)
    else:
        raise fp.refusal("A new version starts from a cast member's sheet or a library picture.")
    called = whose or src.get("about") or f"library {name}"
    if not fp.picture_there(L, path):
        raise fp.refusal(f"There is no picture of {called} to start from.")
    if seen is not None and seen != path:
        raise fp.refusal(f"{called} has another picture now than the one you started from. Open New version again to change that one.")
    if fp.ref_kind(fp.abs_path(L, path)) != "image":
        raise fp.refusal(f"The sheet of {called} is not a picture.")
    src = src or next((x for x in L.data["library"] if x.get("path") == path and not x.get("wanted")), None)
    if src is None:  # a sheet from before sheets got their entry by themselves
        src, _ = fp.owned_entry(L, "cast", whose)
    one = (people[whose] or {}) if whose else {}
    said = change if change[-1] in ".!?" else change + "."
    prompt = f"{said} {KEEP_REST}"
    if stills.takes_pictures(route):
        prompt = f"The first attached picture is the one to change. {prompt}"
    rid, n = fp.next_id(L.data["library"], "r", L.data, "library_seq")
    entry = {"id": rid, "kind": "image", "wanted": True, "tags": list(src.get("tags") or []),
             "about": f"{called}: {change}"[:fp.ABOUT_MAX], "cast": list(dict.fromkeys([*([whose] if whose else []), *fp.links(src, "cast")])),
             "locations": fp.links(src, "locations"), "scenes": [], "state": "draft", "date": fp.now(), "route": route,
             "prompt": prompt, "parent": {"of": f"library:{src['id']}", "path": path, "change": change, **({"sheet_of": whose} if whose else {})},
             **{k: src.get(k) or one.get(k) for k in fp.real_designs.FIELDS if src.get(k) or one.get(k)}}
    L.data["library"].append(entry)
    L.data["library_seq"] = n
    return entry


# ----------------------------------------------------------------------------- what a page shows
def view(fp, L, entry, file_of) -> dict:
    """What the desk shows of all this for one library entry; file_of(path): a file as the desk hands it over."""
    data, out = L.data, {"fills": entry.get("fills") if fills(entry) else None, "parent": parent(entry)}
    if parent(entry):
        one = (data["bible"].get("cast") or {}).get(parent(entry).get("sheet_of"))
        out["parent"] = {**{k: parent(entry).get(k) for k in ("of", "change", "sheet_of")}, "file": file_of(parent(entry)["path"]),
                         "in_use": bool(one) and one.get("sheet") == entry.get("path"),
                         "locked": bool(one) and fp.state_of(one) == "locked", "gone": one is None}
    rows = []
    for c in listed(entry):
        made = c["made_with"] if isinstance(c.get("made_with"), dict) else {}
        recipe = fp.looks.as_dict(made.get("recipe"))
        start = fp.looks.as_dict(made.get("start"))
        rows.append({"id": c["id"], "file": file_of(c["path"]), "label": c.get("label") if isinstance(c.get("label"), str) else None,
                     "from": start.get("of"), "removed": c.get("removed") is True, "like": bool(recipe),
                     "seed": fp.looks.as_dict(recipe.get("sampler")).get("seed"),
                     "in_use": in_use(entry) == c["id"],
                     "mark": mark(fp, plan(fp, L, entry, c["id"])) if recipe and entry.get("wanted") else None})
    out["candidates"] = rows
    if rows and not entry.get("wanted"):
        out["stays"] = fp.run_used(L).get(("library", entry["id"]))  # the job whose take ran with it
    if entry.get("kind") == "image":
        out["how"] = stills.how(entry.get("route"))
        out["by_hand_only"] = None if stills.away(entry.get("route")) else words_alone(fp, data, entry)
    made = fp.looks.made_with(entry)
    if made and parent(entry) and not entry.get("wanted"):  # another like it starts from the same picture
        again = {**entry, "route": fp.looks.ROUTE, "prompt": made.get("prompt") or entry.get("prompt")}
        out["made"] = {**fp.looks.made_view(entry), "mark": mark(fp, plan(fp, L, again))}
    if entry.get("wanted") and entry.get("kind") == "image":
        if edits(fp, entry):
            look = look_for(fp, L, entry)
            out.update(write=None, look_now={**{k: look[k] for k in ("id", "title", "source", "of")},
                                             "settings": fp.looks.facts(look["recipe"]), "negative": ""})
        out["mark"] = page_mark(fp, L, entry)
        if stills.away(entry.get("route")):
            x = sending(fp, L, ready(fp, data, entry))
            out["sending"] = {"about": stills.of(entry["route"]).how == stills.PLAN,
                              **{k: x[k] for k in ("size", "aspect", "width", "height", "usd")}, "own": entry.get("sent_as") or {},
                              "references": [y["what"] for y in x["references"]], "blocked": sending_blocked(fp, L, entry, x) if x["prompt"] else []}
        if out["by_hand_only"] or out["how"] == stills.HAND:
            out["on_plan"] = on_plan(fp, L, entry)
        goes = {**entry, "route": fp.HAND_ROUTES[0]} if out["by_hand_only"] and entry.get("route") not in fp.HAND_ROUTES else entry
        what = fills(entry)
        one = (data["bible"].get(BOOKS[what[0]][0]) or {}).get(what[1]) if what else None
        out["taken"] = bool(what) and fp.picture_there(L, (one or {}).get(BOOKS[what[0]][1]))
        if not fp.krea_prompt.words_of(entry).strip():
            own = fp.krea_prompt.join(words(fp, data, entry))
            out["own_words"] = sent_words(fp, L, {**goes, "prompt": own}) if own else None
        else:
            out["sent"] = sent_words(fp, L, goes)
        style, source, of = style_of(fp, data, entry)
        out["style"] = {"own": entry.get("style"), "now": style and {"id": style["id"], "title": style.get("title"), "words": bool(style.get("words")), "refs": fp.styles.refs(style)}, "source": source, "of": of}
    return out


# ----------------------------------------------------------------------------- the command
OPS = ("want", "add", "make", "new", "keep", "remove", "restore")
DIRECTORS = ("keep", "remove", "restore")  # a choice between pictures is the director's


def check_route(fp, data, entry) -> None:
    """Refuse a model that takes words only for a real design that words alone would make up."""
    m = stills.of(entry.get("route"))
    said = words_alone(fp, data, entry) if entry.get("wanted") and m and not m.takes_pictures else None
    if said:
        raise fp.refusal(said)


def command(fp, a) -> int:
    """fp picture <project> want cast:Ada|location:Hall | add cast:Ada|location:Hall [--about T] | make rNNN | new cast:Ada|library:rNNN --change T --route R |
    keep|remove|restore rNNN cNN."""
    L = fp.Ledger(a.project).load()
    lib = L.data.setdefault("library", [])
    if a.op not in DIRECTORS and a.value is not None:
        raise fp.UserError(f"unexpected argument '{a.value}'")
    if a.op != "new" and (a.change is not None or a.seen is not None):
        raise fp.refusal("A change is what a new version says.", f"fp picture {L.cli} new cast:NAME --change T --route R")
    if a.op != "add" and a.about is not None:
        raise fp.refusal("What a picture shows is said when it is added.", f"fp picture {L.cli} add cast:NAME --about T")
    if a.route is not None and a.route not in fp.LIB_ROUTES:
        raise fp.refusal(f"The route '{a.route}' is not one of: {', '.join(fp.LIB_ROUTES)}.")
    if a.op in ("want", "add"):
        kind, _, name = a.target.partition(":")
        if kind not in BOOKS or not name:
            raise fp.refusal("Name the cast member or place whose picture is wanted.", "cast:NAME or location:NAME")
        book, key = BOOKS[kind]
        one = (L.data["bible"].get(book) or {}).get(name)
        if one is None:
            raise fp.refusal(f"There is no {'cast member' if kind == 'cast' else 'place'} {name} in this world.")
        if a.op == "want":
            if fp.picture_there(L, (one or {}).get(key)):
                raise fp.refusal(f"The {key} of {name} is there already: {one[key]}.", f"fp picture {L.cli} add {kind}:{name} [--about T]")
            fp.check_unlocked(kind, name, one, [key])
            at = wanted_for(L.data, kind, name)
            if at:
                print(f"library {at['id']} is wanted for it already: {fp.ref_cell(at)}")
                return 0
        if not said_of(fp, L.data, kind, name):
            raise fp.refusal(f"Nothing is written about {name} yet. Say what a camera sees of "
                             f"{'them' if kind == 'cast' else 'it'}, then make the picture.")
        rid, n = fp.next_id(lib, "r", L.data, "library_seq")
        shows = fp.free_text(a.about or "", "the description", fp.ABOUT_MAX)
        entry = added(fp, L, kind, name, one or {}, rid, shows, a.route) if a.op == "add" else entry_for(fp, L.data, kind, name, rid, a.route)
        check_route(fp, L.data, entry)
        lib.append(entry)
        L.data["library_seq"] = n
        L.save(f"library {rid} wanted: " + (f"{name}, \"{shows}\"" if shows else f"{name}'s {key}") + f", route {entry['route']}")
        print(f"library {rid} wanted: {fp.ref_cell(entry)}")
        return 0
    if a.op == "new":
        entry = new_look(fp, L, a.target, a.change, a.route or fp.looks.ROUTE, a.seen)
        p = parent(entry)
        L.save(f"library {entry['id']} wanted: a new version of " + (f"{p['sheet_of']}'s sheet, " if p.get("sheet_of") else "") + p["of"].replace(":", " "))
        print(f"library {entry['id']} wanted: {fp.ref_cell(entry)}")
        return 0
    entry = fp.find_ref(L.data, a.target)
    if a.op == "make":
        rid = entry["id"]
        if entry.get("kind") != "image" or not entry.get("wanted"):
            raise fp.refusal(f"Library {rid} is not a wanted picture.")
        fp.check_unlocked("library", rid, entry)
        done = []
        route = a.route or entry.get("route") or fp.looks.ROUTE
        if route != entry.get("route"):
            entry["route"] = route
            check_route(fp, L.data, entry)
            done.append(f"route {route}")
        if write(fp, L.data, entry):
            done.append("its prompt, from its own words")
        elif not fp.krea_prompt.words_of(entry).strip():
            raise fp.refusal(f"Nothing is written about {rid} yet. Say what it shows, then make it.")
        if done:
            L.save(f"library {rid} set: {', '.join(done)}")
        print(f"library {rid} is ready to be made" + (f"; set: {', '.join(done)}" if done else ""))
        return 0
    if not a.value:
        raise fp.refusal("Name the picture, cNN.", f"fp picture {L.cli} {a.op} {entry['id']} c01")
    said = keep(fp, L, entry, a.value) if a.op == "keep" else remove(fp, entry, a.value, a.op == "remove")
    L.save(said)
    print(said)
    return 0
