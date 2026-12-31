"""The world's own fields: its bible, cast, places and their pictures."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

from film_production.core import assistants, cuts, files as files_, film_format, guises, idents, kinds, shelf
from film_production.ledger.ready import guise
from film_production.ledger.refs import WHO, check_real_kept, kind_said, picture_id, ref_kind, set_real, set_state, text_or_file
from film_production.ledger.scenes import OWNED, check_hand, continuity, free_text, things
from film_production.ledger.shotlist import PROJECT_FORMAT, PROJECT_ROUTE
from film_production.ledger.shots import voice_id
from film_production.ledger.state import background_of, next_step
from film_production.ledger.store import (
    BIN_MOST, Ledger, bin_days, casting, check_unlocked, empty_slot, library_of, links, media_or_ref, naming, need_file, path_or_ref, picture_there, real_designs,
    sessions, state_of, store_path)
from film_production.ledger.words import (
    ASSET_STATES, BACKGROUND_MAX, BIBLE_KEYS, FILM_KINDS, LOCK_OWNER, LOOK_MAX, PANEL_MARK, ROOT, SCHEMA, STEP_NAMES, STILLS_ROUTES, UserError, actor, holds_a_key,
    now, posix, reads_as_secret, refusal, the_tool)


def project_fields(title, aspect, fps, length, bpm, meter, video, platform, stills, previs) -> dict:
    """The project's own fields, checked: init and `project set` share it. Returns {"title", "format", "route"};
    bar_s follows from bpm and metre. Refusals are plain sentences."""
    title = free_text(str(title or ""), "the title", 200)
    if not title:
        raise UserError("The project needs a title.")
    given = {"meter": meter, "aspect": aspect, "fps": fps, "target_length_s": length, "bpm": bpm}
    form = {k: film_format.checked(k, x) for k, x in given.items()}
    route = {}
    for key, x in (("video", video), ("platform", platform), ("stills", stills), ("previs", previs)):
        x = free_text(str(x or ""), f"the {key} route", 80)
        if not x:
            raise UserError(f"The {key} route needs a name.")
        route[key] = x
    return {"title": title, "route": route,
            "format": {**{k: form[k] for k in PROJECT_FORMAT}, "bar_s": film_format.bar_seconds(form["bpm"], form["meter"])}}


def cmd_init(a):
    L = Ledger(a.project)
    if L.path.exists():
        raise UserError(f"a ledger already exists at {posix(L.path)}")
    pf = project_fields(a.title, a.aspect, a.fps, a.length, a.bpm, a.meter, a.video, a.platform, a.stills, a.previs)
    stills_route(pf["route"]["stills"])
    stamp = now()
    film = {"id": "f01", "title": pf["title"], "about": "", "order": 1, **film_format.started(pf),
            "artifacts": {k: empty_slot() for k in FILM_KINDS}, "created": stamp}
    cuts.start(film)
    L.data = {"schema": SCHEMA, "names": {}, "guises_from": 0, "said_from": 0, "pictures_from": 0, "project": L.dir.name, "title": pf["title"], "created": stamp, "updated": stamp,
              "format": pf["format"], "route": pf["route"],
              "bible": {"story": None, "canon": None, "style_recipe": None, "lessons": [], "cast": {}, "locations": {}, "props": {}},
              "artifacts": {"song": empty_slot()}, "films": [film], "films_seq": 1, "locks": [], "locks_seq": 0,
              "library": [], "learnings": [], "flags": [], "reports": [],
              "scenes": [], "costs": [], "gates": {}, "log": []}
    L.save(f"init '{a.title}'")
    print(f"ledger started: {posix(L.path)}")
    print(next_step(L))


def stills_route(value: str) -> str:
    if value not in STILLS_ROUTES:
        raise refusal(f"The stills route '{value}' is not one of {' or '.join(STILLS_ROUTES)}.")
    return value


def campaign_file(data) -> str:
    """The director's campaign file, outside the world ("" when they have not set one)."""
    v = data.get("campaign_file")
    return v.strip() if isinstance(v, str) else ""


def check_campaign_file(L: Ledger, value: str) -> Path:
    """The campaign file a value names, or a refusal: a whole path to a text file that is there, outside the platform."""
    p = Path(value)
    if not p.is_absolute() or value.startswith(("//", "\\\\")):
        raise refusal("Give the campaign file's full path, starting with the drive letter, such as C:\\Notes\\campaign.md.")
    near = files_.near_path(p)  # a network place is never touched: it can hang the desk
    if near is None:
        raise refusal("The campaign file must be on this PC. This path leads to a network drive.")
    try:
        f = near.resolve()
        there, size = f.is_file(), f.stat().st_size if f.is_file() else 0
    except (OSError, ValueError):
        there, size, f = False, 0, p
    if not there:
        raise refusal("There is no file at the path set as Campaign file.")
    if {p.suffix.lower(), f.suffix.lower()} - set(sessions.CAMPAIGN_EXT) or reads_as_secret(p.name) or reads_as_secret(f.name) \
            or holds_a_key(f):
        raise refusal("The campaign file must be a text file, .md or .txt, and not one that reads as a key.")
    if files_.inside(L.dir, f) or files_.inside(ROOT, f):
        raise refusal("The campaign file must be one outside this platform's folder and this world's.")
    if size > sessions.CAMPAIGN_BYTES:
        raise refusal("The campaign file is longer than 1 MB, which is the most that can be read here.")
    return f


TURN_MODELS = f"{', '.join((*assistants.CLAUDE_MODELS, *assistants.ASSISTANTS))}, an assistant's own as openai:MODEL, each with #EFFORT after it when it should think more or less"


def check_step_model(step: str, model: str) -> None:
    if step not in STEP_NAMES:
        raise refusal(f"There is no step {step!r} (steps: {', '.join(STEP_NAMES)}).")
    if assistants.named(model) is None:
        raise refusal(f"There is no model {model!r} to answer the {step} step (models: {TURN_MODELS}).")


def step_models(data: dict) -> dict[str, str]:
    """Who answers a conversation about each step first, {step: model}: the entries the command would take. A step that
    is not named is answered by whoever this PC's setting names (core/assistants.py)."""
    m = data.get("models")
    m = {**{now: m[was] for was, now in kinds.WAS_STEP.items() if was in m}, **m} if isinstance(m, dict) else {}
    return {s: m[s] for s in STEP_NAMES if assistants.named(m.get(s))}


def project_view(data: dict) -> dict:
    f, r = data.get("format") or {}, data.get("route") or {}
    return {"title": data.get("title"), "format": {k: f.get(k) for k in (*PROJECT_FORMAT, "bar_s")},
            "route": {k: r.get(k) for k in PROJECT_ROUTE}}


def cmd_project(a):
    """The project's own fields after init: title, format and route; an ordinary edit (allowed on the desk panel)."""
    L = Ledger(a.project).load()
    before = project_view(L.data)
    f, r = before["format"], before["route"]
    models = step_models(L.data)
    for pair in a.model or []:
        step, sep, model = pair.partition("=")
        if not sep:
            raise refusal(f"'{pair}' does not name a step and a model.", "fp project <p> set --model STEP=MODEL")
        if model:
            check_step_model(step, model)
            models[step] = model
        else:
            check_step_model(step, assistants.CLAUDE)  # the step still has to be one
            models.pop(step, None)

    def opt(text, key, cur):
        if text is None:
            return cur
        if text.strip() == "":
            return None  # "" clears the target length or the tempo
        try:
            x = float(text)
        except ValueError:
            raise UserError(f"The {key} '{text}' is not a number.")
        return x

    fps = f.get("fps")
    if a.fps is not None:
        try:
            fps = float(a.fps)
        except ValueError:
            raise UserError(f"The frame rate '{a.fps}' is not a number.")
    pf = project_fields(a.title if a.title is not None else before["title"],
                        a.aspect if a.aspect is not None else f.get("aspect"), fps,
                        opt(a.length, "target length", f.get("target_length_s")),
                        opt(a.bpm, "tempo (bpm)", f.get("bpm")), a.meter if a.meter is not None else f.get("meter"),
                        *(getattr(a, k) if getattr(a, k) is not None else r.get(k) for k in PROJECT_ROUTE))
    if a.stills is not None:
        stills_route(pf["route"]["stills"])
    if a.bin_days is not None and not 0 <= a.bin_days <= BIN_MOST:
        raise UserError(f"Removed things are kept 1 to {BIN_MOST} days, or 0 for good.")
    campaign = campaign_file(L.data)
    if a.campaign_file is not None:
        campaign = a.campaign_file.strip().strip('"').strip()  # Windows copies a path in quotes
        if campaign:
            campaign = posix(check_campaign_file(L, campaign))
            sessions.read_file(the_tool(), Path(campaign))
    background = text_or_file(L, a.background, a.background_file, "the background", BACKGROUND_MAX)
    after = {"title": pf["title"], "format": pf["format"], "route": pf["route"]}
    bg0 = background_of(L.data)
    bg1 = bg0 if background is None else background
    changed = ([("title", before["title"], after["title"])] if after["title"] != before["title"] else []) + [
        (k, before[g][k], after[g][k]) for g, keys in (("format", (*PROJECT_FORMAT, "bar_s")), ("route", PROJECT_ROUTE))
        for k in keys if after[g][k] != before[g][k]]
    if bg1 != bg0:
        changed.append(("background", bg0, bg1))
    models0 = step_models(L.data)
    changed += [(f"model of {s}", models0.get(s), models.get(s)) for s in STEP_NAMES if models0.get(s) != models.get(s)]
    if a.bin_days is not None and a.bin_days != bin_days(L.data):
        changed.append(("days removed things are kept", bin_days(L.data), a.bin_days))
    if campaign != campaign_file(L.data):
        changed.append(("campaign file", campaign_file(L.data) or "none", campaign or "none"))
    given = [k for k in ("title", "aspect", "fps", "length", "bpm", "meter", *PROJECT_ROUTE, "background", "background_file",
                         "bin_days", "campaign_file", "model")
             if getattr(a, k) is not None]
    if not given:
        raise UserError("Nothing to change: name at least one field of the project.\n"
                        "fp project <p> set [--title T] [--aspect W:H] [--fps N] [--length S] [--bpm N] [--meter B/U] "
                        "[--video V] [--platform P] [--stills S] [--previs P] [--background T | --background-file F] "
                        "[--bin-days N] [--campaign-file F] [--model STEP=MODEL]")
    by = actor()
    # the background is counted, never quoted, in the log and the printed line
    said = ", ".join(f"background ({len(v1)} characters)" if k == "background" else f"{k} {v0} -> {v1}" for k, v0, v1 in changed)
    if changed:
        L.data["title"] = after["title"]
        L.data.setdefault("format", {}).update(after["format"])
        L.data.setdefault("route", {}).update(after["route"])
        if bg1 != bg0:
            L.data["background"] = bg1
        if models != models0:
            L.data["models"] = models
        if a.bin_days is not None:
            L.data["bin_days"] = a.bin_days
        if campaign != campaign_file(L.data):
            L.data["campaign_file"] = campaign
        L.save(f"project set by {by}: " + said)
    if a.json:
        # the background is reported by its length: the text is read with `fp background`
        print(json.dumps({"before": before, "after": after, "changed": [k for k, _, _ in changed], "by": by,
                          "background_characters": {"before": len(bg0), "after": len(bg1)}},
                         indent=2, ensure_ascii=False))
    else:
        print(f"project set: {said}" if changed else "project set: nothing changed")
        if after["format"] != before["format"] and L.data.get("films"):
            print("note: a new film starts with this; the films there are keep their own: "
                  f"fp film {L.cli} set FID [--aspect W:H] [--fps N] [--length S] [--bpm N] [--meter B/U]")
    return 0


def cmd_bible(a):
    L = Ledger(a.project).load()
    key = BIBLE_KEYS[a.key]
    value = path_or_ref(L, a.value)
    bible = L.data["bible"]
    if key == "lessons":
        lessons = bible.setdefault("lessons", [])
        if value in lessons:
            print(f"lessons already lists {value}")
            return 0
        lessons.append(value)
    else:
        bible[key] = value
    L.save(f"bible {a.key} = {value}")
    print(f"bible {a.key}: {value}")


def _list_entries(data: dict, what: str, entries: dict, empty: str) -> None:
    if not entries:
        print(empty)
    for name, e in entries.items():
        print(f"{name} [{state_of(e)}]: " + entry_fields(data, what, e))


def entry_fields(data: dict, what: str, e: dict) -> str:
    """A cast or place entry's fields as words, its picture by the file it has; its state is shown on its own and its state log never."""
    return ", ".join(f"{k} {', '.join(map(str, v)) if isinstance(v, list) else v}" for k, v in guises.plain(data, what, e).items()
                     if v not in (None, "") and k not in ("state", "state_log", "made_by", "guises_seq"))


def why_not(check, *args) -> str | None:
    """The sentence a check refuses with, None when it does not: what a page says at a press that cannot act now."""
    try:
        check(*args)
    except UserError as exc:
        return str(exc).split("\n")[0]
    return None


def check_real_lock(data, *owners) -> None:
    said = real_designs.lock_problem(data, *owners) if PANEL_MARK in os.environ else None
    if said:
        raise refusal(said, "The director can write it by hand, under Fixed words on Assets.")


def bible_users(data, field: str, name: str) -> list[str]:
    """Where a cast member, a place or a prop (field cast | location | prop) is named: shots and library entries."""
    hits = []
    for sc in data["scenes"]:
        if field == "location" and sc.get("location") == name:
            hits.append(f"scene {sc['id']}")
        for sh in sc["shots"]:
            if name in ((sh.get("cast") or []) if field == "cast" else guises.props_of(sh) if field == "prop" else [sh.get("location")]):
                hits.append(f"shot {sh['id']}")
        if field == "cast":
            hits += [f"line {sc['id']}/{ln['id']}" for ln in sc.get("lines") or [] if ln.get("who") == name]
            hits += [f"the continuity of {sc['id']}"] if name in continuity.view(sc)["cast"] else []
    key = OWNED[field][3]
    hits += [f"library {x['id']}" for x in library_of(data) if name in links(x, key)]
    hits += [f"lock {k['id']}" for k in data.get("locks") or []
             if k.get("owner") == name and LOCK_OWNER.get(k.get("kind")) in ("any", "place" if field == "location" else field)]
    return hits


def frees(data, what: str, name: str) -> list[dict]:
    """The library entries that stop naming a cast member, a place or a prop when it goes: a wanted or a locked one stands in the way."""
    return [x for x in library_of(data) if name in links(x, OWNED[what][3]) and not shelf.to_make(x) and state_of(x) != "locked"]


def named_by(data, what: str, name: str) -> list[str]:
    """What stands in the way of removing one: bible_users without the pictures that let go of it by themselves."""
    free = {f"library {x['id']}" for x in frees(data, what, name)}
    return [x for x in bible_users(data, what, name) if x not in free]


def check_unnamed(data, what: str, name: str) -> None:
    """A cast member (what: cast), a place (what: location) or a prop goes only when nothing names it."""
    users = bible_users(data, what, name)
    if users:
        raise UserError(f"{what} {name} is named by {', '.join(users)}; change those first")


def check_plate(L: Ledger, name: str, entry: dict, was: dict | None, how: str | None = None) -> None:
    """A place is its plate picture, or words until it has one; without the plate it stays draft. was: the place as it
    is now. One that is past draft already keeps its state when its plate's file goes missing: the file is asked for
    when the state or the plate is given, so a ledger with a lost file can still be changed and reverted."""
    rid, plate, state = guises.pid(entry), guises.file(L.data, entry), state_of(entry)
    if state != "draft":
        if not plate:
            raise refusal(f"The place {name} cannot be {state} without its plate picture.", how)
        given = was is not None and (state_of(was) == "draft" or guises.pid(was) != rid)
        if given and not picture_there(L, plate):
            raise refusal(f"The place {name} cannot be {state}: its plate file {plate} is not there.", how)
    elif not plate and not entry.get("about"):
        raise refusal(f"The place {name} needs words that describe it, or its plate picture.", how)


def _fill_picture(L: Ledger, a, entries: dict, what: str, key: str) -> int:
    """fill NAME FILE: the picture a cast member (key sheet) or place (plate) still wants. Unlike set it never replaces
    one that is there and never makes the entry, whatever changed since the caller looked."""
    if not a.value:
        raise refusal(f"Name the picture file that becomes {a.name}'s {key}.", f"fp {what} {L.cli} fill {a.name} FILE")
    entry = entries.get(a.name)
    if entry is None:
        raise refusal(f"There is no {WHO[what]} {a.name} in this world.")
    check_unlocked(what, a.name, entry, [key])
    if picture_there(L, there := guises.file(L.data, entry)):
        raise refusal(f"The {key} of {a.name} is there already: {there}.", f"fp {what} {L.cli} set {a.name} --{key} P")
    f = need_file(L, a.value)
    if ref_kind(f) != "image":
        raise refusal(f"The {key} of {a.name} is a picture; {f.name} is {kind_said(ref_kind(f))}.")
    was, before = copy.deepcopy(entry), guises.pid(entry)
    guises.put(was, None)  # one that is named here is not there
    rid, more = picture_id(L, what, a.name, entry, store_path(L, f))
    guises.put(entry, rid)
    check_real_kept(L.data, what, a.name, was, entry)
    more += casting.arrived(the_tool(), L, what, a.name, before)
    L.save(f"{what} {a.name} {key} filled: {guises.file(L.data, entry)}{more}")
    print(f"{what} {a.name} [{state_of(entry)}]: " + entry_fields(L.data, what, entry) + more)
    return 0


def _bible_entry(L: Ledger, a, book: str, what: str, path_keys: tuple, text_keys: tuple):
    """add | set | copy | fill | remove of one cast or location entry. add upserts; set changes an existing entry only; fill
    gives it the picture (the first of path_keys) it has none of; a flag given as "" clears that field; remove refuses while a shot or a library entry names the entry."""
    entries = L.data["bible"].setdefault(book, {})
    if not a.name:
        raise refusal(f"Name the {what} entry.", f"fp {what} {L.cli} {a.op} NAME ...")
    if a.op in ("set", "copy", "remove", "state", "rename", "mentions", "settle") and a.name not in entries:
        raise UserError(f"no {what} {a.name} (have: {', '.join(entries) or 'none'})")
    if a.op in ("rename", "mentions", "settle"):
        if any(getattr(a, k) is not None for k in (*path_keys, *text_keys, "about", *real_designs.FIELDS, "evidence", "note")):
            raise refusal("Another name is given by itself.", f"fp {what} {L.cli} rename {a.name} NEW")
        if a.op == "rename":
            return naming.name_anew(the_tool(), L, what, a.name, a.value)
        if a.op == "settle":
            each = [x for x in (a.value or "").split(",") if x]
            for i, one in enumerate(each or [""]):  # several are several changes, each with its own Undo
                try:
                    naming.settle(the_tool(), L if i == 0 else Ledger(str(L.dir)).load(), what, a.name, one)
                except UserError as e:
                    if i == 0:
                        raise
                    print(f"notice: {one} is not settled: {e}")
            return 0
        rows = naming.mentions(the_tool(), L, what, a.name)
        print("\n".join(f"{x['id']}  {x['item']} {x['what']}: {x['line']}" for x in rows) or "none")
        return 0
    if a.op == "state":
        if any(getattr(a, k) is not None for k in (*path_keys, *text_keys, "about", *real_designs.FIELDS)):
            raise refusal("A state change takes only the state, the evidence and a note.")
        was = dict(entries[a.name])
        event = set_state(entries[a.name], f"{what} {a.name}", a.value, a.evidence, a.note)
        if what == "location":
            check_plate(L, a.name, entries[a.name], was, f"fp location {L.cli} set {a.name} --plate P")
        L.save(event)
        print(event)
        return 0
    if a.op == "fill":
        if any(getattr(a, k) is not None for k in (*path_keys, *text_keys, "about", *real_designs.FIELDS, "evidence",
                                                   "note")):
            raise refusal("Filling takes only the picture file.", f"fp {what} {L.cli} fill {a.name} FILE")
        return _fill_picture(L, a, entries, what, path_keys[0])
    if a.value is not None or a.evidence is not None or a.note is not None:
        raise refusal("A state, evidence and note go with a state change.",
                      f"fp {what} {L.cli} state {a.name} {'|'.join(ASSET_STATES)} [--evidence E] [--note T]")
    if a.op == "copy":
        if any(getattr(a, k) is not None for k in (*path_keys, *text_keys, "about", *real_designs.FIELDS)):
            raise refusal("A copy takes no field: change it once it is there.", f"fp {what} {L.cli} copy {a.name}")
        return things.copy_named(the_tool(), L, what, entries, a.name)
    check_unlocked(what, a.name, entries.get(a.name),
                   None if a.op == "remove" else [k for k in path_keys if getattr(a, k) is not None])
    if a.op == "remove":
        field = OWNED[what][3]
        # its pictures stay in the library and stop naming it; a wanted or locked one still stands in the way
        own = frees(L.data, what, a.name)
        for x in own:
            x[field] = [y for y in x[field] if y != a.name]
        check_unnamed(L.data, what, a.name)
        check_real_kept(L.data, what, a.name, entries[a.name], None)
        del entries[a.name]
        guises.forget(L.data, what, a.name)
        L.save(f"{what} {a.name} removed" + (f"; library {', '.join(x['id'] for x in own)} no longer names it" if own else ""))
        print(f"{what} {a.name} removed")
        return 0
    existed = a.name in entries
    entry = copy.deepcopy(entries.get(a.name, {}))
    changed, more = False, ""
    for key in (*path_keys, *text_keys, "about"):
        value = getattr(a, key)
        if value is None:
            continue
        changed = True
        if key == "about":
            value = free_text(value, "the description", LOOK_MAX)
        if key == path_keys[0]:
            picked = value
            continue
        if value == "":
            entry.pop(key, None)
        elif key == "about":
            entry[key] = value
        elif key == "voice_id":
            entry[key] = voice_id(value)
        elif key == "voice_name":
            entry[key] = free_text(value, "the voice name", 120)
        else:
            entry[key] = media_or_ref(L, value) if key in path_keys else value
    if getattr(a, path_keys[0]) is not None:  # after the words, which its library entry takes
        rid, more = picture_id(L, what, a.name, entry, path_or_ref(L, picked)) if picked else (None, "")
        guises.put(entry, rid)
    changed = bool(set_real(L, a, what, a.name, entry)) or changed
    if a.op == "set" and not changed:
        raise refusal(f"Nothing to change: give {what} {a.name} at least one new value.",
                      "fields: " + ", ".join(f"--{k.replace('_', '-')}"
                                             for k in (*path_keys, *text_keys, "about", *real_designs.FIELDS)))
    check_real_kept(L.data, what, a.name, entries.get(a.name), entry)
    check_hand(L, a, entries.get(a.name), f"{what} {a.name}", [k for k in (*text_keys, "about") if getattr(a, k) is not None])
    if what == "location":
        check_plate(L, a.name, entry, entries.get(a.name), f"fp location {L.cli} {a.op} {a.name} --about T | --plate P")
    before = guises.pid(entries.get(a.name))
    entries[a.name] = entry
    if getattr(a, path_keys[0]):
        more += casting.arrived(the_tool(), L, what, a.name, before)
    L.save(f"{what} {a.name} " + ("updated" if existed else "added") + more)
    print(f"{what} {a.name} [{state_of(entry)}]: " + (entry_fields(L.data, what, entry) or "(no fields)") + more)
    return 0


def cmd_cast(a):
    L = Ledger(a.project).load()
    if a.op == "list":
        return _list_entries(L.data, "cast", L.data["bible"].setdefault("cast", {}), "no cast")
    return _bible_entry(L, a, "cast", "cast", ("sheet", "voice"), ("height", "colour", "lora", "voice_id", "voice_name"))


def cmd_location(a):
    L = Ledger(a.project).load()
    if a.op == "list":
        return _list_entries(L.data, "location", L.data["bible"].setdefault("locations", {}), "no locations")
    return _bible_entry(L, a, "locations", "location", ("plate",), ())


def cmd_prop(a):
    L = Ledger(a.project).load()
    if a.op == "list":
        return _list_entries(L.data, "prop", L.data["bible"].setdefault("props", {}), "no props")
    return _bible_entry(L, a, "props", "prop", ("picture",), ())


def cmd_guise(a):
    return guise.command(the_tool(), a)


def cmd_names(a):
    """The characters and places of a world with their ids."""
    L = Ledger(a.project).load()
    if a.convert:
        return naming.convert(the_tool(), L)
    if not idents.held(L.data):
        print(f"held as plain words (fp names {L.cli} --convert holds them by id)")
    in_use = idents.live(L.data)
    for i, x in idents.names_of(L.data).items():
        print(f"{i} {x['name']}" + (f" (was {', '.join(x['was'])})" if x.get("was") else "") + ("" if i in in_use else "  [removed]"))
    return 0
