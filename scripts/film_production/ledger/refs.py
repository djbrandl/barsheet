"""The library: its entries, the pictures wanted for it, and what a picture sends."""
from __future__ import annotations

import copy
import json
import os
import re
import unicodedata
from pathlib import Path

from film_production.core import files as files_, glb, guises, idents, shelf, stills
from film_production.ledger.flags import next_id
from film_production.ledger.ready import bare_media, guise, krea_prompt, looks, pictures
from film_production.ledger.scenes import OWNED, check_named, continuity, free_text
from film_production.ledger.shots import name_list
from film_production.ledger.store import (
    Ledger, abs_path, casting, check_ref_free, check_unlocked, find_ref, find_scene, library_of, links, need_file, no_model, picture_there, real_designs, state_of,
    store_path, styles)
from film_production.ledger.words import (
    ABOUT_MAX, ASSET_STATES, KIND_WORDS, LIB_ROUTES, LedgerError, PANEL_MARK, PROMPT_MAX, REF_KINDS, TAGS_MAX, TAG_RE, UserError, actor, facts, ledger_lock, now,
    posix, refusal, the_tool)


def check_source_name(kind: str, name: str, entry: dict) -> None:
    said = real_designs.unnamed_problem(kind, name, entry)
    if said:
        raise refusal(said)


def check_source_ref(data, kind: str, name: str, rid: str) -> None:
    said = real_designs.ref_problem(data, kind, name, rid)
    if said:
        raise refusal(said)


def check_real_kept(data, kind: str, name: str, was: dict | None, now_: dict | None) -> None:
    """A conversation turn does not replace a design that belongs to a real game or world; the director may."""
    said = real_designs.turn_problem(data, kind, name, was, now_) if PANEL_MARK in os.environ else None
    if said:
        raise refusal(said, "The director can change it by hand, on its page on Assets.")


def set_real(L: Ledger, a, kind: str, name: str, entry: dict) -> list[str]:
    """--real, --real-refs: the real game or world a design belongs to and its source pictures in the library. Clearing
    the name clears the pictures with it. Returns the fields changed."""
    changed = []
    if a.real is not None:
        said = free_text(a.real, "the real game or world", real_designs.NAME_MAX)
        entry["real"] = said
        if not said:
            entry.pop("real")
            if a.real_refs is None:
                entry.pop("real_refs", None)
        changed.append("real")
    if a.real_refs is not None:
        ids = list(dict.fromkeys(name_list(a.real_refs)))
        if len(ids) > real_designs.REFS_MAX:
            raise refusal(f"{len(ids)} source pictures: keep it to {real_designs.REFS_MAX}.")
        for rid in ids:
            if rid not in real_designs.refs(entry):  # one that is named already may be left as it is
                check_source_ref(L.data, kind, name, rid)
        entry["real_refs"] = ids
        if not ids:
            entry.pop("real_refs")
        changed.append("real_refs")
    if changed:
        check_source_name(kind, name, entry)
    return changed


def set_state(entry: dict, what: str, value: str | None, evidence: str | None, note: str | None) -> str:
    """An asset's or a lock's state, with its log entry; tested can say what was run (the evidence). Locking and
    leaving locked are the director's acts (panel_refusal). Returns the log event."""
    if value not in ASSET_STATES:
        raise refusal(f"Give {what} a state: {', '.join(ASSET_STATES)}.")
    evidence = free_text(evidence or "", "the evidence", ABOUT_MAX)
    was = state_of(entry)
    entry["state"] = value
    entry.setdefault("state_log", []).append({"state": value, "by": actor(),
                                              "date": now(), "evidence": evidence,
                                              "note": free_text(note or "", "the note", ABOUT_MAX)})
    return f"{what} state {value} (was {was})" + (f": {evidence}" if evidence else "")


def ref_kind(f: Path) -> str:
    for kind, exts in REF_KINDS.items():
        if f.suffix.lower() in exts:
            return kind
    raise UserError(f"{f.name} is not a reference file the library takes: "
                    + "; ".join(f"{KIND_WORDS.get(k, k)} {' '.join(v)}" for k, v in REF_KINDS.items()))


def kind_said(kind: str | None) -> str:
    """A kind of file with "a" where a sentence has it: "a 3D model"; the others as they are."""
    return f"a {KIND_WORDS[kind]}" if kind in KIND_WORDS else str(kind)


def long_text(text: str, what: str, limit: int) -> str:
    """Words kept as written (line breaks kept, only the outer whitespace trimmed): a lock's text, a picture's prompt.
    No control characters but line breaks and tabs, within `limit`."""
    if any(unicodedata.category(ch) == "Cc" and ch not in "\n\t\r" for ch in text):
        raise UserError(f"{what} holds a control character")
    text = text.replace("\r\n", "\n").strip()
    if len(text) > limit:
        raise UserError(f"{what} is too long: keep it under {limit} characters")
    return text


def text_or_file(L: Ledger, text: str | None, file: str | None, what: str, limit: int) -> str | None:
    """--text T | --file F (or --prompt / --prompt-file): the words, or None when neither is given."""
    if text is not None and file is not None:
        raise refusal(f"Give {what} as words or as a file, not both.")
    if file is not None:
        f = need_file(L, file)
        try:
            text = idents.read(f)
        except (OSError, UnicodeDecodeError):
            raise refusal(f"{f.name} is not a text file that can be read.")
    return None if text is None else long_text(text, what, limit)


def ref_fields(L: Ledger, a, entry: dict) -> list[str]:
    """Apply --name, --tags, --about, --cast, --location, --scene, --route, --surface, --prompt|--prompt-file, --uses to a
    library entry (each replaces; "" clears), and --real, --real-refs; returns the names of the fields changed. Cast,
    locations and scenes must exist in the ledger."""
    was, changed = dict(entry), []
    if a.name is not None:
        entry.pop("name", None)
        if a.name.strip():
            entry["name"] = a.name.strip()[:80]
        changed.append("name")
    if a.tags is not None:
        tags = []
        for t in name_list(a.tags.lower()):
            if not TAG_RE.fullmatch(t):
                raise UserError(f"bad tag '{t}': lowercase letters, digits and -, at most 32 characters")
            if t not in tags:
                tags.append(t)
        if len(tags) > TAGS_MAX:
            raise UserError(f"{len(tags)} tags: keep it to {TAGS_MAX}")
        entry["tags"] = tags
        changed.append("tags")
    if a.about is not None:
        entry["about"] = free_text(a.about, "the description", ABOUT_MAX)
        changed.append("about")
    for flag, key in (("cast", "cast"), ("location", "locations"), ("prop", "props"), ("scene", "scenes")):
        value = getattr(a, flag)
        if value is None:
            continue
        names = list(dict.fromkeys(name_list(value)))
        check_named(L.data, flag, names)
        entry[key] = names
        for n in [x for x in guises.said(entry, key) if x not in names] if flag in guises.KINDS else []:
            guises.choose(entry, flag, n, None)
        changed.append(key)
    if a.guise is not None:
        kind, name, _, gid = guise.whose(the_tool(), L.data, a.guise)
        if name not in links(entry, OWNED[kind][3]):
            raise refusal(f"This picture does not show {name}, so it shows no look of theirs.")
        guises.choose(entry, kind, name, gid)
        changed.append("look")
    if a.route is not None:
        if a.route and a.route not in LIB_ROUTES:
            raise refusal(f"The route '{a.route}' is not one of: {', '.join(LIB_ROUTES)}.")
        entry["route"] = a.route or None
        changed.append("route")
    if a.surface is not None:
        entry["surface"] = free_text(a.surface, "the surface", 120) or None
        changed.append("surface")
    prompt = text_or_file(L, a.prompt, a.prompt_file, "the prompt", PROMPT_MAX)
    if prompt is not None:
        entry["prompt"] = prompt or None
        changed.append("prompt")
    if a.fields_of is not None and a.fields is None:
        raise refusal("The mark of a prompt goes with its nine fields.", "--fields JSON --fields-of MARK")
    if a.fields is not None:
        if prompt is not None:
            raise refusal("Give the prompt as one text or as its nine fields, not both.")
        if a.fields_of is not None and a.fields_of != krea_prompt.text_mark(krea_prompt.words_of(entry)):
            raise refusal(f"The prompt of {entry['id']} was changed after it was split into these fields, so they were not saved. "
                          "Open the prompt again to work from the new one.")
        fields = prompt_fields(L.data, entry, a.fields)
        if not krea_prompt.words_of(entry).strip() or fields != krea_prompt.text_of(krea_prompt.fields_of(entry)[0]):
            entry["prompt"] = krea_prompt.join(fields) or None  # fields as they were split change no word of the prompt
        entry.pop("prompt_fields", None)
        if entry["prompt"] and krea_prompt.join(fields) == entry["prompt"]:
            entry["prompt_fields"] = fields
        if len(entry["prompt"] or "") > PROMPT_MAX:
            raise refusal(f"The nine fields together are too long: keep the prompt under {PROMPT_MAX} characters.")
        changed.append("prompt")
    elif prompt is not None:
        entry.pop("prompt_fields", None)  # they were the words before
    if a.uses is not None:
        if a.uses.strip() and not a.uses.strip().isdigit():
            raise refusal(f"The number of generations '{a.uses}' is not a whole number from 0 up.")
        entry["uses"] = int(a.uses) if a.uses.strip() else None
        changed.append("uses")
    for key, what in (("size", "sizes"), ("aspect", "aspects")):
        value = getattr(a, key)
        if value is None:
            continue
        m = stills.away(entry.get("route"))
        if value and (m is None or value not in getattr(m, what)):
            raise refusal(f"The {key} '{value}' is not one of {m.name}'s: {', '.join(getattr(m, what))}." if m else
                          f"A {key} is chosen for a picture that is sent to a model. Set its route first.")
        chosen = {k: v for k, v in {**(entry.get("sent_as") or {}), key: value}.items() if v}
        entry.pop("sent_as", None)
        if chosen:
            entry["sent_as"] = chosen
        changed.append(key)
    changed += set_real(L, a, "library", entry["id"], entry)
    check_real_kept(L.data, "library", entry["id"], was, entry)
    return changed


REF_FIELD_FLAGS = ("tags", "about", "cast", "location", "prop", "scene", "route", "surface", "prompt", "prompt_file", "fields", "uses", "size", "aspect",
                   *real_designs.FIELDS)


def krea_fields(data, entry: dict) -> tuple[dict, bool]:
    """(the nine fields of a wanted Krea picture, whether they are on record): its own, its prompt split into them, or with
    no prompt what the world has written about what it shows."""
    if krea_prompt.words_of(entry).strip():
        return krea_prompt.fields_of(entry)
    bible, named = data["bible"], links(entry, "scenes")

    def book(kind):  # each in the words of the look it has in this picture
        return {n: {**one, "about": guises.words(one, gid)} if (gid := guises.worn(data, entry, kind, n)) != guises.FIRST else one
                for n, one in (bible.get(guises.KINDS[kind][0]) or {}).items()}
    return krea_prompt.prefill(entry, book("cast"), book("location"), data.get("locks") or [],
                               [{**continuity.view(sc), "places": continuity.places(sc)} for sc in data["scenes"] if sc["id"] in named], book("prop")), False


HAND_ROUTES = tuple(r for r in LIB_ROUTES if stills.by_hand(r))  # made by the director outside barsheet, which sends nothing
HAND_DIR = "by_hand"  # <project>/by_hand/<rNNN>/: the prompt and copies of the references, to work from
HAND_LIST = "prepared.json"
STYLE_ONLY = "style only"  # what an example picture of the style in use is called among the references


def may_go_along(L: Ledger, f: Path) -> bool:
    """A picture by its name and, outside the world, by its first bytes too."""
    if f.suffix.lower() not in REF_KINDS["image"]:
        return False
    if files_.inside(L.dir, f):
        return True
    with open(f, "rb") as fh:
        head = fh.read(12)
    return PANEL_MARK not in os.environ and (head.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")) or head[:4] + head[8:] == b"RIFFWEBP")


def hand_references(L: Ledger, entry: dict) -> list[tuple[str, Path]]:
    """What goes along with a picture made by hand or by a provider, [(what it is, the file)]: the face and the sheet of its cast and
    the plates of its places, each with the source pictures of one that is a real design, in the order the prompt names them, then the
    others, then the picture's own source pictures; one that is not there is left out, and so is a file that is no picture:
    a world that came as an archive can name any file of this PC. A desk turn gets the world's own alone."""
    out, bible, words = [], L.data["bible"], krea_prompt.words_of(entry).lower()
    lib, me = {x["id"]: x for x in library_of(L.data)}, the_tool()

    def put(what, stored, at):
        f = abs_path(L, stored) if isinstance(stored, str) and stored.strip() else None
        if f and f.is_file() and all(f != g for _, g, _ in out) and may_go_along(L, f):
            out.append((what, f, at))

    if pictures.parent(entry):  # the picture a new look starts from: its prompt says it is the first
        put("the picture to change", pictures.parent(entry)["path"], -1)
    for word, (kind, what, _, key) in OWNED.items():
        for name in links(entry, key):
            one, at = (bible.get(kind) or {}).get(name) or {}, words.find(str(name).lower())
            at = at if at >= 0 else len(words)
            for x in pictures.faces(L.data, name) if kind == "cast" else ():
                put(f"{name}'s face", shelf.path(x), at)
            own_ = pictures.fills(entry) == (word, name)
            if not own_ or guises.worn(L.data, entry, word, name) != guises.FIRST:  # a new sheet is made from the words, not from the old one; one of a further look, from the first
                put(f"{name}'s {what}", guises.file(L.data, one, guises.FIRST if own_ else casting.look_sent(me, L, entry, word, name)), at)
            for rid in real_designs.refs(one):
                put(f"source picture {rid}", shelf.path(lib.get(rid)), at)
    for rid in real_designs.refs(entry):
        put(f"source picture {rid}", shelf.path(lib.get(rid)), len(words) + 1)
    for rid in styles.refs(pictures.style_of(the_tool(), L.data, entry)[0]):  # last: the prompt says so
        put(f"{STYLE_ONLY} {rid}", shelf.path(lib.get(rid)), len(words) + 2)
    return [(what, f) for what, f, at in sorted(out, key=lambda x: x[2])]


def prepare_by_hand(L: Ledger, entry: dict) -> tuple[Path, dict]:
    """The folder the director works from: prompt.txt and numbered copies of the references, with a list of both. What an
    earlier press put there goes first; any other file in it stays."""
    rid = entry["id"]
    if not shelf.to_make(entry):
        raise refusal(f"Library {rid} already has its file. Ask for another like it.")
    if entry.get("route") not in HAND_ROUTES:
        raise refusal(f"Library {rid} is not made by hand. Set its route first.")
    prompt = krea_prompt.words_of(entry).strip()
    if not prompt:
        raise refusal(f"Library {rid} has no prompt yet. Write one first.")
    prompt = pictures.sent_words(the_tool(), L, entry)
    folder = L.dir / HAND_DIR / rid
    try:
        return folder, lay_out(L, entry, folder, prompt)
    except OSError:
        raise refusal(f"The folder {HAND_DIR}/{rid} could not be written: a file in it may be open in another program. "
                      "Close it and press again.")


def lay_out(L: Ledger, entry: dict, folder: Path, prompt: str) -> dict:
    """The list goes first, marked unfinished, and again when all is there: a copy that fails halfway is on it, so the next
    press takes it away."""
    if os.path.normcase(files_.named(L.dir, folder).stored) != os.path.normcase(f"{HAND_DIR}/{entry['id']}"):
        raise refusal(f"The folder {HAND_DIR}/{entry['id']} leads to another place on this PC, so nothing was put there. "
                      "Take that link away and press again.")
    folder.mkdir(parents=True, exist_ok=True)
    for x in hand_list(L, entry["id"], unfinished=True).get("references", []):
        if re.match(r"\d\d_", Path(x["copy"]).name):  # only a copy this made
            (folder / Path(x["copy"]).name).unlink(missing_ok=True)
    refs, files = [], []
    for n, (what, f) in enumerate(hand_references(L, entry), 1):
        copy_name = f"{n:02d}_{re.sub(r'[^A-Za-z0-9-]+', '_', what.replace(chr(39) + 's', '')).strip('_')}{f.suffix.lower()}"
        refs.append({"what": what, "path": store_path(L, f), "copy": copy_name})
        files.append(f)
    done = {"date": now(), "route": entry["route"], "prompt": prompt, "references": refs, **pictures.style_mark(the_tool(), L.data, entry)}
    write = lambda x: files_.swap_in(folder / HAND_LIST, files_.as_json(x))  # noqa: E731
    write({**done, "unfinished": True})
    for f, x in zip(files, refs):
        files_.swap_in(folder / x["copy"], bare_media.without_words(f.read_bytes()))
    files_.swap_in(folder / "prompt.txt", files_.as_text(prompt + "\n"))
    write(done)
    return done


def hand_list(L: Ledger, rid: str, unfinished: bool = False) -> dict:
    """What was last prepared for a picture made by hand; {} when nothing was, or it does not read. One that was not
    finished counts only when asked for."""
    try:
        x = json.loads(files_.text(files_.named(L.dir, f"{HAND_DIR}/{rid}/{HAND_LIST}")))
    except (OSError, ValueError, UserError):
        return {}
    if not isinstance(x, dict) or not isinstance(x.get("prompt"), str) or not isinstance(x.get("references"), list):
        return {}
    if x.get("unfinished") and not unfinished:
        return {}
    x["references"] = [y for y in x["references"] if isinstance(y, dict) and all(isinstance(y.get(k), str) for k in ("what", "path", "copy"))]
    return x


def krea_check(data, entry: dict) -> list[dict]:
    """The Krea guide's rows for a picture's prompt as it stands (krea_prompt.check)."""
    fields = krea_prompt.fields_of(entry)[0]
    return krea_prompt.check(fields, bool(entry.get("cast")), looks.resolve(data, entry)["recipe"])


def say_check(L: Ledger, entry: dict) -> None:
    """Print those rows, and whether the prompt passes."""
    rows = krea_check(L.data, entry)
    for x in rows:
        print(f"{'look at' if x['note'] else 'fails'} {x['field']} ({x['label']}): {x['says']}")
    print(f"library {entry['id']}: the prompt " + ("passes" if krea_prompt.passes(rows) else "does not pass")
          + f" the Krea guide ({krea_prompt.GUIDE})")


def prompt_fields(data, entry: dict, text: str) -> dict:
    """The nine fields after `--fields`, a JSON object of field names and words: the ones it names, over the others as they
    stand."""
    try:
        given = json.loads(text)
    except ValueError:
        given = None
    if not isinstance(given, dict) or not given or not all(isinstance(v, str) for v in given.values()):
        raise refusal("The prompt's fields are names, each with its words.", "names: " + ", ".join(krea_prompt.FIELDS))
    strange = [k for k in given if k not in krea_prompt.FIELDS]
    if strange:
        raise refusal(f"'{strange[0]}' is not one of the nine fields.", "names: " + ", ".join(krea_prompt.FIELDS))
    if entry.get("kind") != "image" or entry.get("route") != looks.ROUTE:
        raise refusal(f"Library {entry['id']} is not a picture on the Krea 2 route, so its prompt has no nine fields.")
    out = krea_fields(data, entry)[0]
    for k, v in given.items():
        out[k] = free_text(v, f"the field {krea_prompt.LABELS[k].lower()}", krea_prompt.FIELD_MAX)
    return krea_prompt.text_of(out)


def ref_cell(x: dict) -> str:
    bits = [f"{x['id']} {x.get('kind')} " + (str(shelf.path(x)) if not shelf.to_make(x) else "(wanted)")]
    if x.get("state"):  # absent reads as draft and is not shown
        bits.append(f"[{x['state']}]")
    if x.get("tags"):
        bits.append(f"[{', '.join(x['tags'])}]")
    for key in ("cast", "locations", "props", "scenes"):
        if x.get(key):
            bits.append(f"{key} {', '.join(x[key])}")
    for key in ("route", "surface", "uses"):
        if x.get(key) is not None:
            bits.append(f"{key} {x[key]}")
    if real_designs.source(x):
        bits.append(f"real, from {real_designs.source(x)}" + (f" (source pictures {', '.join(real_designs.refs(x))})"
                                                              if real_designs.refs(x) else ""))
    if x.get("about"):
        bits.append(f"- {x['about']}")
    return " ".join(bits)


def check_one_entry(lib: list[dict], stored: str, entry: dict, how: str | None = None) -> None:
    """One file is one library entry."""
    dup = next((x for x in lib if shelf.path(x) == stored and x is not entry), None)
    if dup:
        raise refusal(f"{stored} is already library entry {dup['id']}; change that entry instead.",
                      how and how.replace("rNNN", dup["id"]))


def check_filled(entry: dict, state: str, how: str | None = None) -> None:
    """A wanted entry stays draft until it is filled."""
    if shelf.to_make(entry) and state in ("tested", "locked"):
        raise refusal(f"{entry['id']} has no file yet. Fill it first.", how)


def library_file(L: Ledger, lib: list[dict], entry: dict, f: Path, take: dict | None = None) -> str:
    """Put a file into a library entry, as the director's own or as one of its takes; one file is one entry."""
    stored = store_path(L, f)
    check_one_entry(lib, stored, entry, f"fp ref {L.cli} set rNNN ...")
    if ref_kind(f) == "model" and (why := glb.why_not(f)):
        raise refusal(why)
    sha, size, _ = facts(f)
    (entry if take is None else take).update({"path": stored, "sha1": sha, "bytes": size})
    return stored


def library_add(L: Ledger, f: Path) -> dict:
    """A new library entry for a file that is there. An id is never reused."""
    lib = L.data["library"]
    rid, n = next_id(lib, "r", L.data, "library_seq")
    entry = {"id": rid, "path": None, "kind": ref_kind(f), "tags": [], "about": "", "cast": [], "locations": [], "scenes": [],
             "sha1": None, "bytes": None, "date": now()}
    library_file(L, lib, entry, f)
    lib.append(entry)
    L.data["library_seq"] = n
    return entry


def owned_entry(L: Ledger, what: str, name: str, gid: str = guises.FIRST) -> dict | None:
    """The library entry of the picture in use of a look; None when there is no picture file."""
    entry = guises.picture(L.data, L.data["bible"][OWNED[what][0]][name], gid)
    there = entry and picture_there(L, shelf.path(entry)) and abs_path(L, shelf.path(entry)).suffix.lower() in REF_KINDS["image"]
    return entry if there else None


def picture_id(L: Ledger, what: str, name: str, entry: dict, stored: str, gid: str = guises.FIRST) -> tuple[str, str]:
    """(the library id of a file that becomes the picture of somebody's look, what the save says of it): one file is one library entry, and one
    that has none gets it, also a file that is not there yet. stored: the file as the ledger names it, or a library id."""
    lib = L.data.setdefault("library", [])
    by_id = next((x for x in lib if x["id"] == stored), None)
    if by_id and (shelf.to_make(by_id) or by_id.get("kind") != "image"):
        raise refusal(f"Library {stored} is not a picture that is there.", f"fp ref {L.cli} list")
    f = no_model(abs_path(L, stored))
    if hit := by_id or next((x for x in lib if shelf.path(x) == stored), None):
        if by_id and name not in links(hit, OWNED[what][3]):
            hit[OWNED[what][3]] = [*links(hit, OWNED[what][3]), name]
        if not any((k, n) == (what, name) and g != gid for k, n, g in guises.holders(L.data, hit["id"])):  # it shows the look it is the picture of
            guises.choose(hit, what, name, gid)
        return hit["id"], ""
    if f.is_file() and f.suffix.lower() in REF_KINDS["image"]:
        made = library_add(L, f)
    else:
        made = guises.entry_of(L.data, stored)
        if f.exists():
            made["sha1"], made["bytes"], _ = facts(f)
    made.update({"tags": [OWNED[what][2]], OWNED[what][3]: [name], "about": guises.words(entry, gid)[:ABOUT_MAX]})
    guises.choose(made, what, name, gid)
    return made["id"], f"; library {made['id']} added"


WHO = {"cast": "cast member", "location": "place", "prop": "prop"}  # what a refusal calls one of them


def want_after(L: Ledger, a, src: dict) -> dict:
    """A wanted picture asked for after one that is there. `another`: the same words, look and references, for a new seed;
    `same-look`: its look only, for a subject the director names. The look goes along as it was made with."""
    if src.get("kind") != "image" or shelf.to_make(src):
        raise refusal(f"Library {src['id']} is not a picture that is there, so nothing can be made like it.")
    lib, made = L.data["library"], looks.made_with(src)
    rid, n = next_id(lib, "r", L.data, "library_seq")
    same = a.op == "same-look"  # of the picture its look alone: not the shot it was for, nor that it was a rough still of it
    off = lambda t: made and looks.made_rough(src) and t == looks.ROUGH or same and str(t).startswith(pictures.SHOT_TAG)  # noqa: E731
    entry = {"id": rid, "kind": "image", "tags": [t for t in src.get("tags") or [] if not off(t)], "about": "", "cast": [],
             "locations": [], "scenes": [], "state": "draft", "date": now(),
             "route": looks.ROUTE if made else src.get("route"), "like": looks.like_of(src, whole=same)}
    if a.op == "another":
        hand = looks.as_dict(shelf.file(src).get("made_with"))  # what was laid out for one made by hand
        entry.update({"about": src.get("about") or f"another like {src['id']}",
                      "prompt": pictures.plain_of(made) or (hand.get("by") in ("hand", "sent") and pictures.plain_of(hand)) or src.get("prompt"),
                      **{k: list(src.get(k) or []) for k in ("cast", "locations", "props", "scenes") if k != "props" or src.get(k)},
                      **{k: copy.deepcopy(src[k]) for k in (*real_designs.FIELDS, "parent", "sent_as", "guises") if src.get(k)}})
        if entry["prompt"] and krea_prompt.fields_of({**src, "prompt": entry["prompt"]})[1]:
            entry["prompt_fields"] = dict(src["prompt_fields"])
        pictures.same_style(the_tool(), L.data, src, entry)
    else:
        if not made or made.get("edit"):
            raise refusal(f"Library {src['id']} was made from another picture, so it has no recipe of its own." if made else
                          f"The recipe of library {src['id']} was not recorded, so it cannot be used for another subject.")
        if not free_text(a.about or "", "the description", ABOUT_MAX):
            raise refusal("Say what the new picture shows.", "--about T")
    ref_fields(L, a, entry)
    lib.append(entry)
    L.data["library_seq"] = n
    return entry


def changed_since(entry: dict, made: dict) -> dict:
    """{"changed": True} for made_with when the entry's prompt is no longer the one its picture was made from (with a style:
    the one before the style was added)."""
    return {} if krea_prompt.words_of(entry).strip() == pictures.plain_of(made).strip() else {"changed": True}


def record_still(proj: Path, rid: str, file: Path, made: dict, cost: dict | None = None, onto: str | None = None) -> str:
    """Runner hook: the picture a run made fills its wanted entry, with what made it. cost: what it cost (pictures.spent), in the
    same save. onto: the shot whose own press made it (rough_stills.arrived); no turn of an assistant can say so. Never raises: the
    picture is on disk; the returned line says what happened."""
    try:
        with ledger_lock(proj):
            L = Ledger(str(proj)).load()
            entry = find_ref(L.data, rid)
            if not shelf.to_make(entry):
                return f"ledger: library {rid} already has its file; the new picture is not registered"
            check_unlocked("library", rid, entry)
            take = {}
            stored = library_file(L, L.data["library"], entry, Path(file), take)
            entry.pop("look", None)  # chosen for the making; made_with says which it was
            entry.pop("style", None)
            take.update({"date": now(), "made_with": {**made, **changed_since(entry, made)}})
            shelf.use(entry, shelf.add(entry, take), now())
            also = pictures.fill(the_tool(), L, entry, onto=None if PANEL_MARK in os.environ else onto)
            L.save(f"library {rid} filled by {pictures.maker_said(made)}: {stored}{pictures.spent(L, cost)}{also}")
            return f"ledger: library {rid} registered (draft): {stored}{also}" + (
                "; its prompt was changed while it was made, and what made it names the one that was sent"
                if take["made_with"].get("changed") else "")
    except (UserError, LedgerError, OSError) as e:
        return f"ledger: {str(e).splitlines()[0]}; the picture is not registered"


def cmd_ref(a):
    """The reference library: one entry per file the project uses as a reference, or wanted before its file exists.
    The file is never copied or moved; an id is never reused."""
    L = Ledger(a.project).load()
    lib = L.data.setdefault("library", [])
    if a.op == "list":
        if a.target or a.value:
            raise UserError(f"unexpected argument '{a.target or a.value}'")
        if any(getattr(a, k) is not None for k in REF_FIELD_FLAGS):
            raise refusal("A tag filter is for the list; the fields belong to adding and changing an entry.")
        hits = [x for x in lib if not a.tag or a.tag.lower() in (x.get("tags") or [])]
        if not hits:
            print("no library entries" + (f" tagged {a.tag}" if a.tag else ""))
        for x in hits:
            print(ref_cell(x))
        return 0
    if a.tag is not None:
        raise refusal("A tag filter is for the list; give the tags themselves to add or change an entry.")
    if a.op != "state" and (a.evidence is not None or a.note is not None):
        raise refusal("Evidence and a note go with a state change.",
                      f"fp ref {L.cli} state rNNN {'|'.join(ASSET_STATES)} [--evidence E] [--note T]")
    if a.op != "want" and a.kind is not None:
        raise refusal("A kind is given when a picture or sound is wanted; a file's kind comes from the file.")
    if a.op == "want":
        if a.target or a.value:
            raise UserError(f"unexpected argument '{a.target or a.value}': want numbers the entry itself")
        if a.kind not in REF_KINDS:
            raise refusal(f"Say what kind of file is wanted: {', '.join(REF_KINDS)}.",
                          f"fp ref {L.cli} want --kind image --about T [--route R] [--prompt T]")
        if not free_text(a.about or "", "the description", ABOUT_MAX):
            raise refusal("Say what the wanted file shows or holds.", "--about T")
        if a.surface is not None or a.uses is not None:
            raise refusal("Where it was made and how many generations it took are given when the file comes back.",
                          f"fp ref {L.cli} fill rNNN FILE --surface T --uses N")
        rid, n = next_id(lib, "r", L.data, "library_seq")
        entry = {"id": rid, "kind": a.kind, "tags": [], "about": "", "cast": [], "locations": [],
                 "scenes": [], "state": "draft", "date": now()}
        ref_fields(L, a, entry)
        if a.guise is None and len(links(entry, "scenes")) == 1:  # a picture of one scene shows them as they are in it
            sc = find_scene(L.data, entry["scenes"][0])
            for kind in guises.KINDS:
                for name in links(entry, OWNED[kind][3]):
                    guises.choose(entry, kind, name, guises.worn(L.data, sc, kind, name))
        lib.append(entry)
        L.data["library_seq"] = n
        L.save(f"library {rid} wanted: {a.kind} \"{entry['about']}\"" + (f", route {entry['route']}"
                                                                         if entry.get("route") else ""))
        print(f"library {rid} wanted: {ref_cell(entry)}")
        return 0
    if not a.target:
        raise refusal("Name the file to add." if a.op == "add" else "Name the library entry.",
                      f"fp ref {L.cli} {a.op} " + ("PATH [...]" if a.op == "add" else "rNNN"))
    if a.op not in ("state", "fill") and a.value is not None:
        raise UserError(f"unexpected argument '{a.value}'")

    if a.op == "add":
        f = need_file(L, a.target)
        entry = library_add(L, f)
        ref_fields(L, a, entry)
        L.save(f"library {entry['id']} added: {entry['kind']} {entry['path']}")
        print(f"library {entry['id']} added: {ref_cell(entry)}")
        return 0
    entry = find_ref(L.data, a.target)
    if a.op in ("another", "same-look"):
        new = want_after(L, a, entry)
        L.save(f"library {new['id']} wanted: " + (f"another like {entry['id']}" if a.op == "another"
                                                  else f"the look of {entry['id']}, \"{new['about']}\""))
        print(f"library {new['id']} wanted: {ref_cell(new)}")
        return 0
    if a.op == "state":
        if any(getattr(a, k) is not None for k in REF_FIELD_FLAGS):
            raise refusal("A state change takes only the state, the evidence and a note.")
        check_filled(entry, a.value, f"fp ref {L.cli} fill {entry['id']} FILE")
        event = set_state(entry, f"library {entry['id']}", a.value, a.evidence, a.note)
        L.save(event)
        print(event)
        return 0
    if a.op == "fill":
        if not a.value:
            raise refusal("Name the file that fills the wanted entry.", f"fp ref {L.cli} fill {entry['id']} FILE")
        if not shelf.to_make(entry):
            raise refusal(f"Library {entry['id']} already has its file; add the new file as its own entry.",
                          f"fp ref {L.cli} add FILE")
        check_unlocked("library", entry["id"], entry)
        f = need_file(L, a.value)
        if ref_kind(f) != entry.get("kind"):
            raise refusal(f"Library {entry['id']} wants a {KIND_WORDS.get(entry.get('kind'), entry.get('kind'))} file; {f.name} is {kind_said(ref_kind(f))}.")
        entry.pop("look", None)
        entry.pop("style", None)
        used = hand_list(L, entry["id"]) if entry.get("route") in HAND_ROUTES else {}
        came, made = next((t for t in shelf.takes(entry) if t["path"] == store_path(L, f)), None), {}
        if came or used:  # one of its takes, or what came back from what was laid out; else a file of the director's
            take = came or {"date": now()}
            stored = library_file(L, lib, entry, f, take)
        else:
            stored = library_file(L, lib, entry, f)
            entry["date"] = now()  # there from now on, not since it was wished for
        if used and not came:  # the desk knows what it laid out, not what was sent
            made = take["made_with"] = {"by": "hand", "date": now(), "route": used.get("route"), "prompt": used["prompt"],
                                  "references": [x["path"] for x in used["references"]], "prepared": used.get("date"),
                                  **{k: used[k] for k in ("style",) if used.get(k)}, **changed_since(entry, used)}
        if came or used:
            shelf.use(entry, came["n"] if came else shelf.add(entry, take), now())
        changed = ref_fields(L, a, entry)
        also = pictures.fill(the_tool(), L, entry)
        L.save(f"library {entry['id']} filled: {entry['kind']} {stored}" + (f"; {', '.join(changed)}" if changed else "") + also)
        print(f"library {entry['id']} filled: {ref_cell(entry)}{also}")
        if made.get("changed"):
            print("The prompt was changed after it was laid out; what made it names the one that was laid out.")
        return 0
    if a.op in ("check", "prepare") and any(getattr(a, k) is not None for k in REF_FIELD_FLAGS):
        raise refusal(f"To {a.op} a picture takes only its id; change its fields first.", f"fp ref {L.cli} set {entry['id']} ...")
    if a.op == "prepare":
        folder, done = prepare_by_hand(L, entry)
        print(f"library {entry['id']} prepared: the prompt and {len(done['references'])} reference(s) in {posix(folder)}")
        return 0
    if a.op == "check":
        if entry.get("route") != looks.ROUTE or not krea_prompt.words_of(entry).strip():
            raise refusal(f"Library {entry['id']} has no Krea 2 prompt to check.")
        say_check(L, entry)
        return 0
    if a.op == "remove":
        check_ref_free(L, entry)
        check_real_kept(L.data, "library", entry["id"], entry, None)
        also = pictures.let_go(the_tool(), L, entry)
        L.data["library"] = [x for x in lib if x is not entry]
        L.save(f"library {entry['id']} removed: {shelf.path(entry) or 'wanted'} (the file stays){also}")
        print(f"library {entry['id']} removed (the file stays): {shelf.path(entry) or 'wanted'}")
        return 0
    changed = ref_fields(L, a, entry)
    if not changed:
        raise refusal(f"Nothing to change: give library {entry['id']} at least one new value.",
                      "fields: --tags, --about, --cast, --location, --scene, --route, --surface, --prompt, "
                      "--prompt-file, --fields, --uses, --real, --real-refs")
    check_unlocked("library", entry["id"], entry, changed)
    L.save(f"library {entry['id']} set: {', '.join(changed)}")
    print(f"library {entry['id']} set: {ref_cell(entry)}")
    if a.fields is not None and entry["prompt"]:
        say_check(L, entry)
    return 0
