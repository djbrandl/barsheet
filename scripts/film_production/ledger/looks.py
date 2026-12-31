"""Learnings, locks, styles and looks."""
from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path

from film_production.core import cuts, film_format, rehearsals, requests_store, shelf
from film_production.ledger.find import job_grade, replacing
from film_production.ledger.flags import next_id
from film_production.ledger.ready import looks
from film_production.ledger.refs import set_state, text_or_file
from film_production.ledger.scenes import free_text
from film_production.ledger.shotlist import sibling
from film_production.ledger.store import Ledger, check_unlocked, empty_slot, films_in_order, find_film, find_ref, ladder_jobs, library_of, state_of, styles
from film_production.ledger.words import (
    ABOUT_MAX, ASSET_STATES, FILM_KINDS, LEARNING_MAX, LOCK_KINDS, LOCK_OWNER, LOCK_TEXT_MAX, PROMPT_MAX, UserError, actor, comfy_home, now, num, refusal)
from film_production.ledger.world import check_real_lock


def cmd_learn(a):
    """Things learned on this project. --platform also files the learning in the platform's inbox
    (scripts/film_production/learnings.py, pipelines/film-platform/learnings.jsonl)."""
    L = Ledger(a.project).load()
    items = L.data.setdefault("learnings", [])
    if a.op == "list":
        if not items:
            print("no learnings")
        for x in items:
            print(f"{x['id']} [{x.get('state')}] by {x.get('by')}: {x.get('text')}"
                  + (f" (source {x['source']})" if x.get("source") else "")
                  + (f" | platform {x['platform']}" if x.get("platform") else "")
                  + (f" | note {x['note']}" if x.get("note") else ""))
        return 0
    if a.op == "add":
        if a.target or a.state or a.note is not None:
            raise refusal("Adding a learning takes no learning id.", f"fp learn {L.cli} add --text T [--source S] [--platform]")
        text = free_text(a.text or "", "the learning", LEARNING_MAX)
        if not text:
            raise refusal("The learning is empty.")
        source = free_text(a.source or "", "the source", ABOUT_MAX)
        issued = [int(m.group(1)) for x in items if (m := re.fullmatch(r"L(\d+)", x["id"]))]
        n = max([L.data.get("learnings_seq") or 0, *issued]) + 1
        entry = {"id": f"L{n:03d}", "text": text, "source": source, "by": a.by, "state": "open", "date": now(),
                 "note": "", "platform": None}
        if a.platform:
            if not (Path(__file__).parents[1] / "learnings.py").is_file():
                raise UserError("scripts/film_production/learnings.py is missing; nothing recorded")
            pl = sibling("learnings")
            try:
                entry["platform"] = pl.add(text, project=L.data.get("project"), source=source or f"{entry['id']}",
                                           by=a.by)["id"]
            except (pl.UserError, pl.CorruptError) as e:
                raise UserError(f"platform inbox: {e}; nothing recorded")
        items.append(entry)
        L.data["learnings_seq"] = n
        tail = f"; filed in the platform inbox as {entry['platform']}" if entry["platform"] else ""
        L.save(f"learning {entry['id']} added by {a.by}: {text}{tail}")
        print(f"learning {entry['id']} added (open){tail}")
        return 0
    if not a.target or not a.state:
        raise refusal("Name the learning to change.", f"fp learn {L.cli} set LNNN --state kept|dropped [--note T]")
    if a.text is not None or a.source is not None or a.platform:
        raise refusal("A learning's state and note are all that change.")
    entry = next((x for x in items if x["id"] == a.target), None)
    if entry is None:
        raise UserError(f"no learning {a.target} (have: {', '.join(x['id'] for x in items) or 'none'})")
    entry["state"] = a.state
    if a.note is not None:
        entry["note"] = free_text(a.note, "the note", ABOUT_MAX)
    L.save(f"learning {entry['id']} {a.state}" + (f": {entry['note']}" if entry["note"] else ""))
    print(f"learning {entry['id']} {a.state}")
    return 0


def lock_owner(data, kind: str, owner: str | None) -> str | None:
    """The owner a lock of this kind takes: lens none (the world's), light a place, voice and behaviour a cast name,
    other optional (a cast name or a place). A wrong or missing owner is refused."""
    owner = (owner or "").strip() or None
    cast, places, things_ = (data["bible"].get(x) or {} for x in ("cast", "locations", "props"))
    need = LOCK_OWNER[kind]
    if need is None and owner:
        raise refusal(f"A {kind} lock is the world's; it has no owner.")
    if need == "place" and owner not in places:
        raise refusal(f"A {kind} lock belongs to a place (places: {', '.join(places) or 'none'}).", "--owner PLACE")
    if need == "cast" and owner not in cast:
        raise refusal(f"A {kind} lock belongs to a cast member (cast: {', '.join(cast) or 'none'}).", "--owner NAME")
    if need == "any" and owner and all(owner not in x for x in (cast, places, things_)):
        raise refusal(f"{owner} is no cast member, place or prop of this world.")
    return owner


def find_lock(data, kid: str) -> dict:
    hit = next((k for k in data.get("locks") or [] if k["id"] == kid), None)
    if hit is None:
        raise UserError(f"no lock {kid} (have: {', '.join(k['id'] for k in data.get('locks') or []) or 'none'})")
    return hit


def lock_cell(k: dict) -> str:
    text = " ".join((k.get("text") or "").split())
    return (f"{k['id']} {k.get('kind')}" + (f" of {k['owner']}" if k.get("owner") else "") + f" [{state_of(k)}]"
            + (f" \"{k['title']}\"" if k.get("title") else "") + f": {text[:80]}" + ("..." if len(text) > 80 else ""))


def cmd_lock(a):
    """Locks: the exact words that hold a character's behaviour or voice, a place's light, the world's lens, as an
    asset with a state. A changed text keeps the old one in its history; a locked lock is unlocked before it changes."""
    L = Ledger(a.project).load()
    data = L.data
    locks = data.setdefault("locks", [])
    by = actor()
    if a.op == "list":
        if a.target or a.value:
            raise UserError(f"unexpected argument '{a.target or a.value}'")
        hits = [k for k in locks if (not a.kind or k.get("kind") == a.kind) and (not a.owner or k.get("owner") == a.owner)]
        if a.json:
            print(json.dumps(hits, indent=2, ensure_ascii=False))
            return 0
        if not hits:
            print("no locks")
        for k in hits:
            print(lock_cell(k))
        return 0
    if a.json:
        raise refusal("The JSON form is for the list only.")
    if a.op != "state" and (a.evidence is not None or a.note is not None or a.value is not None):
        raise refusal("A state, evidence and note go with a state change.",
                      f"fp lock {L.cli} state KNNN {'|'.join(ASSET_STATES)} [--evidence E] [--note T]")
    text = text_or_file(L, a.text, a.file, "the lock's text", LOCK_TEXT_MAX)
    if a.op == "add":
        if a.target:
            raise UserError(f"unexpected argument '{a.target}': add numbers the lock itself")
        if a.kind not in LOCK_KINDS:
            raise refusal(f"Say what the lock holds: {', '.join(LOCK_KINDS)}.", f"fp lock {L.cli} add --kind K ...")
        if not text:
            raise refusal("A lock is its exact words; they are missing.", "--text T | --file F")
        owner = lock_owner(data, a.kind, a.owner)
        check_real_lock(data, owner)
        kid, n = next_id(locks, "K", data, "locks_seq")
        k = {"id": kid, "kind": a.kind, "owner": owner, "title": free_text(a.title or "", "the title", 120),
             "text": text, "state": "draft", "state_log": [], "history": [], "by": by, "date": now()}
        locks.append(k)
        data["locks_seq"] = n
        L.save(f"lock {kid} added: {a.kind}" + (f" of {owner}" if owner else "") + f" by {by}")
        print(f"lock {kid} added: {lock_cell(k)}")
        return 0
    if not a.target:
        raise refusal("Name the lock.", f"fp lock {L.cli} {a.op} KNNN")
    k = find_lock(data, a.target)
    if a.op == "state":
        if any(x is not None for x in (a.kind, a.owner, a.title, text)):
            raise refusal("A state change takes only the state, the evidence and a note.")
        event = set_state(k, f"lock {k['id']}", a.value, a.evidence, a.note)
        L.save(event)
        print(event)
        return 0
    check_unlocked("lock", k["id"], k)
    if a.op == "remove":
        if any(x is not None for x in (a.kind, a.owner, a.title, text)):
            raise refusal("Removing a lock takes no field.", f"fp lock {L.cli} remove {k['id']}")
        check_real_lock(data, k.get("owner"))
        data["locks"] = [x for x in locks if x is not k]
        L.save(f"lock {k['id']} removed: {k.get('kind')}" + (f" of {k['owner']}" if k.get("owner") else ""))
        print(f"lock {k['id']} removed")
        return 0
    changed, held_by = [], k.get("owner")
    if a.kind is not None or a.owner is not None:
        kind = a.kind or k.get("kind")
        if kind not in LOCK_KINDS:
            raise refusal(f"Say what the lock holds: {', '.join(LOCK_KINDS)}.")
        owner = lock_owner(data, kind, a.owner if a.owner is not None else k.get("owner"))
        if kind != k.get("kind"):
            changed.append(f"kind {kind}")
        if owner != k.get("owner"):
            changed.append(f"owner {owner or '-'}")
        k["kind"], k["owner"] = kind, owner
    if a.title is not None:
        k["title"] = free_text(a.title, "the title", 120)
        changed.append("title")
    if text is not None:
        if not text:
            raise refusal("A lock is its exact words; the new text is empty.")
        if text != k.get("text"):
            k.setdefault("history", []).append({"text": k.get("text"), "by": k.get("by"), "date": k.get("date")})
            k["text"], k["by"], k["date"] = text, by, now()
            changed.append("text (the old one kept in its history)")
    if not changed:
        raise refusal(f"Nothing to change: give lock {k['id']} at least one new value.",
                      "fields: --kind, --owner, --title, --text, --file")
    if changed != ["title"]:
        check_real_lock(data, held_by, k.get("owner"))
    L.save(f"lock {k['id']} set by {by}: {', '.join(changed)}")
    print(f"lock {k['id']} set: {', '.join(changed)}")
    return 0


def new_film(data, title: str, about: str, order: int | None = None) -> dict:
    """A film of the world, added to the ledger: last in order unless order says, in the world's format."""
    films = data.setdefault("films", [])
    fid, data["films_seq"] = next_id(films, "f", data, "films_seq", 2)
    films.append({"id": fid, "title": title, "about": about,
                  "order": order if order is not None else max((f.get("order", 0) for f in films), default=0) + 1,
                  **film_format.started(data), "artifacts": {k: empty_slot() for k in FILM_KINDS}, "created": now()})
    cuts.start(films[-1])
    return films[-1]


LOOK_ID = "LK"


def find_look(data, lid: str) -> dict:
    hit = next((k for k in data.get("looks") or [] if k["id"] == lid), None)
    if hit is None:
        raise UserError(f"no recipe {lid} (have: {', '.join(k['id'] for k in data.get('looks') or []) or 'none'})")
    return hit


def look_uses(data, lid: str) -> list[str]:
    """Where a look is chosen: the world, a film, a picture still wanted."""
    return ((["the world"] if data.get("look") == lid else [])
            + [f"film {f['id']}" for f in films_in_order(data) if f.get("look") == lid]
            + [f"library {x['id']}" for x in library_of(data) if x.get("look") == lid])


def find_style(data, sid: str) -> dict:
    hit = styles.held(data).get(sid)
    if hit is None:
        raise UserError(f"no style {sid} (have: {', '.join(styles.held(data)) or 'none'})")
    return hit


def style_uses(data, sid: str) -> list[str]:
    """Where a style is chosen: the world, a film, a picture still wanted."""
    return ((["the world"] if data.get("style") == sid else [])
            + [f"film {f['id']}" for f in films_in_order(data) if f.get("style") == sid]
            + [f"library {x['id']}" for x in library_of(data) if x.get("style") == sid])


def style_cell(data, k: dict) -> str:
    where = style_uses(data, k["id"])
    return (f"{k['id']} \"{k.get('title')}\"" + (f", from: {k['note']}" if k.get("note") else "")
            + (f", example pictures {', '.join(styles.refs(k))}" if styles.refs(k) else "")
            + (f"; in use for {', '.join(where)}" if where else "; not in use") + f"\n  {k.get('words') or '(no words yet)'}")


def cmd_style(a):
    """Styles: the art style of the world's pictures and films in words, with example pictures. The first one is in use at
    once, for the whole world; a film or a wanted picture may have its own, or none. The words are added to a picture's
    prompt when it is sent; a video prompt carries them itself."""
    L = Ledger(a.project).load()
    data = L.data
    have = data.setdefault("styles", [])
    given = {k: getattr(a, k) for k in ("title", "note", "words", "file", "refs") if getattr(a, k) is not None}
    if a.op != "use" and a.picture is not None:
        raise refusal("A picture goes with choosing a style.", f"fp style {L.cli} use ST001 --for rNNN")
    if a.op == "list":
        if a.target or given:
            raise refusal("The list takes only a film, for the style in use there.", f"fp style {L.cli} list [--film F]")
        if a.film:
            k = styles.chosen(data, find_film(data, a.film))[0]
            print(style_cell(data, k) if k else "no style is in use")
            return 0
        print(json.dumps(have, indent=2, ensure_ascii=False) if a.json else "\n".join(style_cell(data, k) for k in have) or "no styles")
        return 0
    if a.json:
        raise refusal("The JSON form is for the list only.")
    if a.op != "use" and a.film:
        raise refusal("A film goes with choosing a style.", f"fp style {L.cli} use ST001 --film F")
    if a.op in ("use", "remove") and given:
        raise refusal("What a style says is changed on the style itself.", f"fp style {L.cli} set ST001 ...")
    if a.op in ("add", "set"):
        words = text_or_file(L, a.words, a.file, "the style's words", styles.WORDS_MAX)
        shown = None if a.refs is None else list(dict.fromkeys(x.strip() for x in a.refs.split(",") if x.strip()))
        for rid in shown or []:
            x = find_ref(data, rid)
            if x.get("kind") != "image" or shelf.to_make(x):
                raise refusal(f"Library {rid} is not a picture that is there, so it cannot be an example of a style.")
        new = {"title": None if a.title is None else free_text(a.title, "the title", 120),
               "note": None if a.note is None else free_text(a.note, "the note", ABOUT_MAX), "words": words, "refs": shown}
    if a.op == "add":
        if a.target:
            raise UserError(f"unexpected argument '{a.target}': add numbers the style itself")
        if not new["title"]:
            raise refusal("A new style needs a name.", "--title T")
        sid, n = next_id(have, styles.STYLE_ID, data, "styles_seq")
        k = {"id": sid, "title": new["title"], "note": new["note"] or "", "words": new["words"] or "", "refs": new["refs"] or [],
             "by": actor(), "date": now()}
        have.append(k)
        data["styles_seq"] = n
        first = not data.get("style")
        if first:
            data["style"] = sid
        said = f"style {sid} added: {k['title']}" + (", in use for the world" if first else "")
        L.save(said)
        print(said)
        return 0
    if not a.target:
        raise refusal("Name the style.", f"fp style {L.cli} {a.op} ST001")
    if a.op == "use":
        if a.film and a.picture:
            raise refusal("Choose the style for a film or for a picture, not both.")
        own = bool(a.film or a.picture)
        if a.target == "same" and not own:
            raise refusal("The world has nothing above it to take a style from.", f"fp style {L.cli} use none")
        sid = a.target if a.target in ("same", styles.OFF) else find_style(data, a.target)["id"]
        holder, who = data, "the world"
        if a.film:
            holder = find_film(data, a.film)
            who = f"film {holder['id']}"
        elif a.picture:
            holder = find_ref(data, a.picture)
            who = f"library {holder['id']}"
            if not shelf.to_make(holder) or holder.get("kind") != "image":
                raise refusal(f"Library {holder['id']} is not a picture still to be made, so no style can be chosen for it.")
        to = None if sid == "same" or (sid == styles.OFF and not own) else sid
        if to == holder.get("style"):
            raise refusal("Nothing to change: that is what is chosen now.")
        if to:
            holder["style"] = to
        else:
            holder.pop("style")
        event = f"style of {who}: " + ("none" if sid == styles.OFF else "the one of its film or the world" if sid == "same" else
                                       f"{sid} {find_style(data, sid).get('title')}")
        L.save(event)
        print(event)
        return 0
    k = find_style(data, a.target)
    if a.op == "set":
        if new["title"] == "":
            raise refusal("The style's name is empty.")
        changed = [x for x, v in new.items() if v is not None and v != (k.get(x) or type(v)())]
        if not changed:
            raise refusal(f"Nothing to change: give style {k['id']} at least one new value.", "fields: --title, --note, --words, --file, --refs")
        k.update({x: new[x] for x in changed})
        L.save(f"style {k['id']} set: {', '.join(changed)}")
        print(f"style {k['id']} set: {', '.join(changed)}")
        return 0
    for holder in (data, *(data.get("films") or []), *library_of(data)):  # nothing keeps a style that is gone
        if holder.get("style") == k["id"]:
            holder.pop("style")
    data["styles"] = [x for x in have if x is not k]
    L.save(f"style {k['id']} removed: {k.get('title')}")
    print(f"style {k['id']} removed; pictures already made stay as they are")
    return 0


def look_changes(a, k: dict) -> list[str]:
    """Apply the setting flags of `fp look` to a look's recipe; the names of what changed. "" clears the shift."""
    recipe = k["recipe"] = looks.look_of(looks.as_dict(k.get("recipe")))
    for part in ("model", "size"):
        recipe[part] = dict(looks.as_dict(recipe.get(part)))
    changed = []
    if a.build is not None and a.build != recipe["model"].get("unet"):
        if a.build not in [x["path"] for x in looks.builds(comfy_home())["builds"]]:
            raise refusal(f"The model build '{a.build}' is not among the Krea builds on this PC.")
        recipe["model"]["unet"] = a.build
        changed.append("model build")

    def put(part, key, value, word):
        if recipe[part].get(key) != value:
            recipe[part][key] = value
            changed.append(word)

    for flag, part, key, word in (("clip", "model", "clip", "text encoder"), ("vae", "model", "vae", "VAE"),
                                  ("sampler", "sampler", "sampler_name", "sampler"),
                                  ("scheduler", "sampler", "scheduler", "scheduler")):
        if getattr(a, flag) is not None:
            put(part, key, getattr(a, flag).strip(), word)
    for flag, part in (("steps", "sampler"), ("cfg", "sampler"), ("shift", "model")):
        text = getattr(a, flag)
        if text is None:
            continue
        try:
            value = num(float(text)) if text.strip() or flag != "shift" else None
        except ValueError:
            raise refusal(f"The {flag if flag != 'cfg' else 'CFG'} '{text}' is not a number.")
        put(part, flag, value, flag)
    if a.size is not None:
        m = re.fullmatch(r"(\d{1,5})x(\d{1,5})", a.size.strip())
        if not m:
            raise refusal("The size is width by height, like 1344x768.")
        put("size", "width", int(m[1]), "size")
        put("size", "height", int(m[2]), "size")
    if a.loras is not None:
        rows = lora_rows(a.loras, looks.loras_of(recipe))
        if rows != recipe.get("loras"):
            recipe["loras"] = rows
            changed.append("LoRAs")
    if a.negative is not None:
        put("prompts", "negative", free_text(a.negative, "the negative prompt", PROMPT_MAX), "negative prompt")
    return list(dict.fromkeys(changed))


def lora_rows(text: str, held: list[dict]) -> list[dict]:
    """The whole LoRA stack as --loras gives it, a JSON list of {path, strength, on, trigger}: each file one of the Krea
    LoRAs on this PC, or one the look already holds."""
    try:
        given = json.loads(text)
    except ValueError:
        given = None
    if not isinstance(given, list) or not all(isinstance(x, dict) and isinstance(x.get("path"), str) for x in given):
        raise refusal("The LoRAs are a list, each with its file, strength, on or off, and trigger words.")
    if len(given) > looks.LORAS_MAX:
        raise refusal(f"A recipe holds at most {looks.LORAS_MAX} LoRAs.")
    before = {x["path"]: x for x in held}
    here = {x["path"] for x in looks.find_loras(comfy_home(), limit=sys.maxsize)["loras"]} if any(
        x["path"] not in before for x in given) else set()
    out = []
    for x in given:
        path, strength, on = x["path"], x.get("strength", 1), x.get("on", True)
        name = looks.file_name(path)
        if path not in before and path not in here:
            raise refusal(f"The LoRA '{path}' is not among the Krea LoRAs on this PC.")
        if any(y["path"] == path for y in out):
            raise refusal(f"The LoRA {name} is in the list twice.")
        if not isinstance(strength, (int, float)) or isinstance(strength, bool) or not -100 <= strength <= 100:
            raise refusal(f"The strength of the LoRA {name} is a number from -100 to 100.")
        if not isinstance(on, bool) or not isinstance(x.get("trigger", ""), str):
            raise refusal(f"The LoRA {name} is on or off, and its trigger words are text.")
        row = dict(before.get(path) or {"path": path})
        if row.get("strength") != num(strength):
            row.update(strength=num(strength), strength_clip=num(strength))
        row["on"] = on
        trigger = free_text(x.get("trigger", ""), f"the trigger words of {name}", looks.TRIGGER_MAX)
        if trigger or "trigger" in row or "trigger" in x:
            row["trigger"] = trigger
        out.append(row)
    return out


LOOK_SETTINGS = ("build", "loras", "clip", "vae", "shift", "steps", "cfg", "sampler", "scheduler", "size", "negative")


def check_look(k: dict) -> None:
    """A look is a recipe that can be rendered as it stands; whether its files are on this PC is asked by the run."""
    wrong = looks.problems(k.get("recipe"))
    if wrong:
        raise refusal(wrong[0], "\n".join(wrong[1:]))


def look_cell(k: dict) -> str:
    f = looks.facts(looks.as_dict(k.get("recipe")))
    return (f"{k['id']} \"{k.get('title')}\" {f['build']}, {f['size']}, {f['steps']} steps, CFG {f['cfg']}, {f['sampler']} "
            f"{f['scheduler']}, {''.join(x + ', ' for x in f['also'])}{len(f['loras'])} LoRA on - from {k.get('source')}")


def cmd_look(a):
    """Looks: saved recipes (model build, LoRA stack, sampler, size, negative prompt) in the format of ComfyUI's recipe
    loader. A look starts from the Krea guide's settings, a recipe kept in ComfyUI's folder, a picture made here or another look.
    One is the world's default; a film or a wanted picture may choose its own."""
    L = Ledger(a.project).load()
    data = L.data
    held = data.setdefault("looks", [])
    if a.op == "list" and a.target:
        find = {"builds": looks.builds, "recipes": looks.find_recipes, "loras": looks.find_loras}.get(a.target)
        if find is None:
            raise refusal("The list is of the world's recipes, or of what is on this PC: builds, loras, recipes (ComfyUI's).")
        got = find(comfy_home(), a.words or "")
        print(json.dumps(got, indent=2, ensure_ascii=False) if a.json else
              "\n".join(x.get("path") or x["name"] for x in got[a.target]) or "none found")
        return 0
    if a.words is not None:
        raise refusal("Words narrow down a list of builds, LoRAs or recipes.", f"fp look {L.cli} list builds --words W")
    if a.op == "list":
        if a.json:
            print(json.dumps(held, indent=2, ensure_ascii=False))
            return 0
        for k in held:
            print(look_cell(k) + (f"; used by {', '.join(look_uses(data, k['id']))}" if look_uses(data, k["id"]) else ""))
        if not held:
            print("no recipes")
        return 0
    if a.json:
        raise refusal("The JSON form is for the list only.")
    if a.op != "use" and (a.film is not None or a.picture is not None):
        raise refusal("A film or a picture goes with choosing a recipe.", f"fp look {L.cli} use LK001 [--film F | --for rNNN]")
    if a.op != "add" and (a.recipe or a.of):
        raise refusal("A recipe or a picture to start from goes with a new recipe.", f"fp look {L.cli} add ...")
    if a.op in ("use", "remove") and any(getattr(a, x) is not None for x in ("title", *LOOK_SETTINGS)):
        raise refusal("A recipe's settings are changed on the recipe itself.", f"fp look {L.cli} set LK001 ...")
    if a.op == "add":
        if a.target:
            raise UserError(f"unexpected argument '{a.target}': add numbers the look itself")
        if a.recipe and a.of:
            raise refusal("A recipe starts from one thing: one of ComfyUI's or a picture, not both.")
        title, source, notes = "", looks.GUIDE_TITLE, []
        recipe = looks.look_of(looks.GUIDE)
        if a.recipe:
            try:
                recipe, notes = looks.from_recipe(looks.read_recipe(comfy_home(), a.recipe))
                notes += looks.with_triggers(recipe, comfy_home())
            except ValueError as e:
                raise refusal(str(e))
            name = a.recipe.strip().replace("\\", "/").removesuffix(".json")
            title, source = name.rsplit("/", 1)[-1], f"recipe {name}"
        elif a.of and a.of.startswith(LOOK_ID):
            src = find_look(data, a.of)
            recipe, title, source = copy.deepcopy(src["recipe"]), f"{src.get('title')}, a copy"[:120], f"look {src['id']}"
        elif a.of:
            src = find_ref(data, a.of)
            made = looks.made_with(src)
            if not made:
                raise refusal(f"The recipe of library {src['id']} was not recorded, so no recipe can be saved from it.")
            if made.get("edit"):
                raise refusal(f"Library {src['id']} was made from another picture, so it has no recipe of its own to save.")
            try:
                recipe, notes = looks.from_recipe(made["recipe"])
            except ValueError as e:
                raise refusal(str(e))
            title, source = f"as {src['id']}", f"picture {src['id']}"
        title = free_text(a.title or title, "the title", 120)
        if not title:
            raise refusal("A new recipe needs a name.", "--title T")
        lid, n = next_id(held, LOOK_ID, data, "looks_seq")
        k = {"id": lid, "title": title, "recipe": recipe, "source": source, "by": actor(), "date": now()}
        look_changes(a, k)
        check_look(k)
        held.append(k)
        data["looks_seq"] = n
        L.save(f"look {lid} added: {title}, from {source}")
        print(f"look {lid} added: {look_cell(k)}")
        for x in notes:
            print(f"  {x}")
        return 0
    if not a.target:
        raise refusal("Name the recipe.", f"fp look {L.cli} {a.op} LK001")
    if a.op == "use":
        if a.film and a.picture:
            raise refusal("Choose the recipe for a film or for a picture, not both.")
        k = None if a.target == "none" else find_look(data, a.target)
        holder, who = data, "the world"
        if a.film:
            holder = find_film(data, a.film)
            who = f"film {holder['id']}"
        elif a.picture:
            holder = find_ref(data, a.picture)
            who = f"library {holder['id']}"
            if not shelf.to_make(holder) or holder.get("kind") != "image":
                raise refusal(f"Library {holder['id']} is not a picture still to be made, so no recipe can be chosen for it.")
        if (k and k["id"]) == holder.get("look"):
            raise refusal("Nothing to change: that recipe is the one chosen now.")
        if k:
            holder["look"] = k["id"]
        else:
            holder.pop("look")
        event = f"look of {who}: " + (f"{k['id']} {k.get('title')}" if k else "none of its own")
        L.save(event)
        print(event)
        return 0
    k = find_look(data, a.target)
    if a.op == "set":
        changed = look_changes(a, k)
        if a.title is not None and free_text(a.title, "the title", 120) != k.get("title"):
            k["title"] = free_text(a.title, "the title", 120)
            changed.append("title")
            if not k["title"]:
                raise refusal("The recipe's name is empty.")
        if not changed:
            raise refusal(f"Nothing to change: give recipe {k['id']} at least one new value.")
        check_look(k)
        L.save(f"look {k['id']} set: {', '.join(changed)}")
        print(f"look {k['id']} set: {', '.join(changed)}")
        return 0
    uses = look_uses(data, k["id"])
    if uses:
        raise refusal(f"Look {k['id']} is chosen for {', '.join(uses)}. Choose another there first.")
    data["looks"] = [x for x in held if x is not k]
    L.save(f"look {k['id']} removed: {k.get('title')}")
    print(f"look {k['id']} removed; pictures made with it keep their own copy")
    return 0


def _current_jobs(data, sc: dict) -> list[dict]:
    """The scene's current jobs: those on the ladder, the open replacements and the drafts. Any other final job is history."""
    on = [jb["id"] for jb in ladder_jobs(data, sc)]
    keep = {jb["id"] for jb in rehearsals.runs(sc) if jb["id"] in on or job_grade(jb) == "draft" or replacing(data, sc, jb)}
    return [jb for jb in sc["jobs"] if (jb.get("rehearses") or jb["id"]) in keep]  # a rehearsal goes with its run


def _taken_ids(L: Ledger) -> set[str]:
    """Every id a scene, shot or job of the world has, or had and left versions under."""
    return {key.split("/")[0] for key in L.data.get("removed_max") or {}} | {
        x for gone in requests_store.removed(L.data) for x in gone["ids"]} | {
        x["id"] for sc in L.data["scenes"] for x in (sc, *sc["shots"], *sc["jobs"])}
