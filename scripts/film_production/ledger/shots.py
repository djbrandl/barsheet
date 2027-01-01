"""Shots and their notes, the director's reviews, and a scene's sounds."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import re
import sys
import unicodedata
from pathlib import Path

from film_production.core import clock, cut, cuts, film_format, guises, idents, kinds, mix, model, shelf
from film_production.core import rows as rows_, said as said_
from film_production.ledger.find import KEEP_MARKS, add_note, check_id, find_take, get_version, new_version, norm_v, resolve_scope, scope_owner
from film_production.ledger.scenes import NARRATOR, check_hand, check_named, find_line, free_text, keep, own, plan_check, script_raw, things, use_plan
from film_production.ledger.shotlist import parse_cutlist, parse_plan_shots, parse_shotlist, sibling
from film_production.ledger.store import (
    Ledger, abs_path, casting, check_unlocked, current, film_scenes, find_film, find_scene, keep_numbers, ladder_jobs, library_of, locate, need_file, new_shot, oid,
    rough_stills, shots_without_job, slot, store_path)
from film_production.ledger.texts import _script_use, positive
from film_production.ledger.words import (
    ABOUT_MAX, AUDIO_AT, AUDIO_EXT, AUDIO_FADE, AUDIO_GAIN, AUDIO_IN, AUDIO_KINDS, AUDIO_LABEL_MAX, PANEL_MARK, UserError, actor, facts, now, num, posix, refusal, the_tool)

frames, recordings = sibling("frames"), sibling("recordings")
PLAN_HEADER = re.compile(r"^\s*\|\s*id\s*\|\s*beats\s*\|\s*size\s*\|", re.I | re.M)


def name_list(value: str) -> list[str]:
    return [x.strip() for x in value.split(",") if x.strip()]


def cmd_from_clip(a):
    """fp from-clip <p> <film> FILE: the scenes and shots of a video of the library, as the director corrected them on the desk (clip_shots.py), in one save."""
    from film_production import clip_shots  # it loads ffmpeg's side, which no other command needs
    L = Ledger(a.project).load()
    film = find_film(L.data, a.fid)
    try:
        plan = json.loads(Path(a.file).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        raise UserError("the list of scenes and shots could not be read") from None
    try:
        clip_shots.build(the_tool(), L, film, plan)
    except clip_shots.No as exc:
        raise UserError(str(exc)) from None


def cmd_shots(a):
    L = Ledger(a.project).load()
    sc = find_scene(L.data, a.sid)
    if a.op == "frames":
        if a.shotlist or a.boards_dir:
            raise refusal("Pulling the frames of a scene's shots takes nothing more than the scene.", f"fp shots {L.cli} {sc['id']} frames")
        return frames.cmd_all(the_tool(), L, sc, a.take)
    if a.take is not None:
        raise refusal("A take is named when the frames of its shots are pulled.", f"fp shots {L.cli} {sc['id']} frames --take JID")
    if not a.shotlist:
        raise refusal("Name the shot list to import.", f"fp shots {L.cli} {sc['id']} import FILE")
    src = need_file(L, a.shotlist)
    text = src.read_text(encoding="utf-8-sig")
    parse = parse_cutlist if src.suffix.lower() == ".json" else (
        parse_plan_shots if PLAN_HEADER.search(text) else parse_shotlist)
    rows, warnings = parse(text)
    if not rows:
        raise UserError(f"no shot rows in {posix(src)}")
    boards = {}
    if a.boards_dir:
        d = locate(L, a.boards_dir, "dir")
        if d is None:
            raise UserError(f"boards dir not found: {a.boards_dir}")
        for r in rows:
            hits = sorted(d.glob(f"{r['nn']}_*.png"))
            if len(hits) > 1:
                raise UserError(f"more than one board for shot {r['nn']}: {', '.join(h.name for h in hits)}")
            if hits:
                boards[r["nn"]] = hits[0]
            else:
                warnings.append(f"shot {r['nn']}: no {r['nn']}_*.png in {posix(d)}")
    for r in rows:
        check_id(L.data, f"{sc['id']}_{r['nn']}", "shot", sc)
    created = updated = registered = 0
    stays = []
    for r in rows:
        sid = f"{sc['id']}_{r['nn']}"
        shot = next((x for x in sc["shots"] if x["id"] == sid), None)
        if shot is None:
            shot = new_shot(sid)
            sc["shots"].append(shot)
            keep_numbers(L.data)  # its board is registered in this same save
            created += 1
        else:
            updated += 1
        if model.maker(sc, "location") == model.HAND and not shot.get("location"):
            r["fields"].pop("location", None)  # the director's place for the scene stands
        if "beats" in r["fields"]:
            r["fields"]["beats"] = rows_.named(r["fields"]["beats"], rows_.of(sc))
        stays += [f"{r['nn']} {k.replace('_', ' ')}" for k in keep(L, shot, r["fields"], model.AI)]
        if r["nn"] in boards:
            sl = slot("shot", shot, "board")
            sha = facts(boards[r["nn"]])[0]
            if any(x.get("sha1") == sha for x in sl["versions"]):
                continue
            note = f"shotlist import: {store_path(L, src)}" if not sl["versions"] else "re-import: board file changed"
            new_version(L, sl, boards[r["nn"]], note=note)
            registered += 1
    me = the_tool()
    casting.write_down(me, L, sc)
    sent = [f"{jb['id']} sends {', '.join(came)} too" for jb in sc["jobs"]
            if not cut.all_picked(L.data, sc, jb) and (came := casting.attach(me, L, sc, jb))]
    L.save("; ".join([f"shots import {sc['id']}: {created} new, {updated} updated, {registered} boards registered "
                      f"from {store_path(L, src)}", *sent]))
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    if stays:
        print(f"yours, so left as they are: {', '.join(stays)}")
    print(f"{sc['id']}: {created} shots new, {updated} updated, {registered} boards registered")


def cmd_made(a):
    """fp made <item>: who made each property. fp made <item> <property,...> hand|ai: the director keeps it, or gives it to the
    model. item: scene:, shot:, job:, cast:, location:."""
    L = Ledger(a.project).load()
    x = model.World(the_tool(), L).item(a.item)
    if x is None:
        raise UserError(f"nothing in this world is called {a.item}")
    if a.keys is None:
        if a.json:
            print(json.dumps({"item": a.item, "made": x.makers()}, ensure_ascii=False))
        for k, label, _ in () if a.json else x.PROPS:
            print(f"{label}: {x.words(k) or '-'}  [{x.by(k) or 'nobody yet'}]")
        return 0
    keys = name_list(a.keys)
    can = (*x.keys(), *getattr(x, "SETTINGS", ()))
    if a.by is None or not keys or any(k not in can for k in keys):
        raise refusal(f"Name the property and who makes it: {', '.join(can)}; hand or ai.", f"fp made {L.cli} {a.item} size hand")
    if actor() != "director" and a.by == model.AI and not a.asked:
        raise refusal("Only the director gives a property of theirs to the model.", "with their word: the same command and --asked")
    for k in keys:  # one that was read from the plan until now is kept on the object from here
        if x.row.get(k) in (None, "", []) and k != "range_s" and x.value(k) not in (None, "", []):
            x.row[k] = x.value(k)
    model.mark(x.row, keys, a.by)
    L.made |= {(id(x.row), k) for k in keys}
    said = f"{a.item}: {', '.join(keys)} {'is kept as the director set it' if a.by == model.HAND else 'may be reworked by the model'}"
    L.save(said)
    print(said)
    return 0


def cmd_brief(a):
    """fp brief <item>: what is known of a scene, a shot, a job, a cast member or a place and of everything it points to; of a
    job, also what its prompt must hold."""
    L = Ledger(a.project).load()
    w = model.World(the_tool(), L)
    x = w.item(a.item) or w.shot(a.item) or w.job(a.item) or w.item(f"scene:{a.item}")
    if x is None:
        raise UserError(f"nothing in this world is called {a.item}")
    if a.json:
        print(json.dumps({**x.to_brief().as_json(), "unsaid": x.gaps()["unsaid"] if isinstance(x, model.Job) else []}, indent=2, ensure_ascii=False))
    else:
        print(x.to_prompt() if isinstance(x, model.Job) else x.to_brief().text(), end="")
    return 0


def _picture_off(L: Ledger, shot: dict) -> int:
    """fp shot picture-remove: no picture of its own is in use any more. Its versions, their files and the library stay."""
    sl = slot("shot", shot, "board")
    entry = current(sl)
    if entry is None:
        raise refusal("This shot has no picture of its own.")
    if PANEL_MARK in os.environ and entry.get("verdict") in KEEP_MARKS:
        raise refusal(f"The director kept {entry['v']}, the picture of this shot: a turn does not take it off.")
    at = abs_path(L, entry["path"]).resolve()
    for e in library_of(L.data):
        if shelf.path(e) and abs_path(L, shelf.path(e)).resolve() == at:
            check_unlocked("library", e["id"], e)
    sl["current"] = None
    L.save(f"{shot['id']} board {entry['v']} out of use")
    print(f"{shot['id']} board {entry['v']} out of use: the shot has no picture of its own")
    return 0


def cmd_shot(a):
    L = Ledger(a.project).load()
    sc = find_scene(L.data, a.sid)
    shot = next((x for x in sc["shots"] if x["id"] == a.shot_id), None)
    if a.op != "add" and shot is None:
        raise UserError(f"scene {sc['id']} has no shot {a.shot_id}")
    if a.prompt is not None and a.op != "picture-want":
        raise refusal("A prompt is given when a shot's picture is wanted.", f"fp shot {L.cli} {sc['id']} picture-want {a.shot_id} --prompt T")
    if a.at is not None and a.op != "frame":
        raise refusal("A moment is given when a frame of the shot is pulled.", f"fp shot {L.cli} {sc['id']} frame {a.shot_id} --at S")
    if a.take is not None and a.op != "frame":
        raise refusal("A take is named when a frame of the shot is pulled for it.", f"fp shot {L.cli} {sc['id']} frame {a.shot_id} --take JID")
    if a.op == "frame":
        return frames.cmd_one(the_tool(), L, sc, shot, a.at, a.take)
    if a.op == "remove":
        return things.remove_shot(the_tool(), L, sc, shot)
    if a.op == "picture-remove":
        return _picture_off(L, shot)
    if a.op == "picture-want":
        return rough_stills.cmd_want(the_tool(), L, sc, shot, a.prompt)
    if a.op == "copy":
        return things.copy_shot(the_tool(), L, sc, shot)
    if a.op == "add":
        check_id(L.data, a.shot_id, "shot", sc)
        if a.after is not None:
            prev = next((x for x in clock.timed(sc) if x["id"] == a.after), None)
            if prev is None:
                raise refusal("The shot it would come after is not in this scene, or has no time.")
            end, span = prev["range_s"][1], positive(a.length if a.length is not None else clock.NEW_S)
            clock.place(sc, clock.later(sc, end, span, a.after), cuts.sounds(L.data, sc))
            a.range = [end, end + span]
        if a.range is None:
            raise UserError(f"Shot {a.shot_id} needs a time range (where it starts and ends in seconds) to be added.\n"
                            f"fp shot {L.cli} {sc['id']} add {a.shot_id} --range A B")
    if a.beats:
        a.beats = rows_.named(a.beats, rows_.of(sc))
    changed = []
    if a.op == "set" and (a.length is not None or a.step is not None):
        if shot not in clock.timed(sc):
            raise refusal("This shot has no time yet: give it its start and end first.")
        new = clock.grow(sc, shot["id"], positive(a.length)) if a.length is not None else clock.swap(sc, shot["id"], -1 if a.step == "earlier" else 1)
        if new is None:
            raise refusal(f"This is the {'first' if a.step == 'earlier' else 'last'} shot of the scene already.")
        ids = clock.place(sc, new, cuts.sounds(L.data, sc))
        for x in sc["shots"]:
            if x["id"] in ids:
                own(L, x, ["range_s"])
        changed.append("length" if a.length is not None else f"place, {a.step}")
    if a.range is not None:
        lo, hi = a.range
        if lo < 0 or hi < lo:
            raise refusal("The time range must start at 0 s or later and end no earlier than it starts.")
    created = shot is None
    if created:
        shot = new_shot(a.shot_id)
        plan = current(slot("scene", sc, "plan"))
        if plan:  # added by hand beside this plan: it stands with the plan's own shots until another plan is in use
            shot["beside_plan"] = plan["v"]
        sc["shots"].append(shot)
    if a.range is not None:
        shot["range_s"] = [num(lo), num(hi)]
        changed.append("range")
    check_hand(L, a, shot, "shot " + a.shot_id, [k for k in model.Shot.keys() if getattr(a, "range" if k == "range_s" else k, None) is not None])
    for key in ("name", "beat", "beats", "size", "angle", "height", "move", "location", "action", "intent", "why", "staging", "cut_out", *model.ACTING):
        if getattr(a, key) is not None:
            shot[key] = getattr(a, key) or None  # "" clears the field
            if key == "location":
                casting.in_scene(sc, [shot])
            changed.append(key)
    if a.lens is not None:
        if a.lens <= 0:
            raise refusal("The lens is a focal length in millimetres, above 0.")
        shot["lens"] = num(a.lens)
        changed.append("lens")
    if a.cast is not None:
        shot["cast"] = name_list(a.cast)
        changed.append("cast")
    if a.props is not None:
        named = list(dict.fromkeys(name_list(a.props)))
        check_named(L.data, "prop", [x for x in named if x not in guises.props_of(shot)])
        shot["props"] = named
        changed.append("props")
    if set_ := [k for k in model.Shot.keys() if getattr(a, "range" if k == "range_s" else k, None) is not None]:
        own(L, shot, set_)  # also one that is cleared: it is meant to be empty
    if a.keyframe is not None:
        shot["keyframe_candidate"] = a.keyframe == "on"
        changed.append("keyframe")
    if a.op == "set" and not changed:
        raise refusal(f"Nothing to change: give shot {a.shot_id} at least one new value.",
                      f"fp shot {L.cli} {sc['id']} set {a.shot_id} --size ...")
    what = "added" if created else ("set: " + ", ".join(changed) if a.op == "set" else "updated")
    L.save(f"shot {a.shot_id} {what}")
    print(f"shot {a.shot_id} {what}")


def cmd_review(a):
    """The director's three acts on a text or picture: `keep` (a mark that says they like this version), `unkeep`, and
    `use` (go back to an earlier version, or forward again). None of them is needed for anything to go on."""
    L = Ledger(a.project).load()
    kind_type, obj, _ = resolve_scope(L.data, a.scope)
    kind_type, obj = scope_owner(L.data, a, kind_type, obj, a.kind)
    sl = slot(kind_type, obj, a.kind)
    entry = get_version(sl, norm_v(a.v))
    if a.t is not None and not a.note:
        raise UserError("--t anchors a --note; give the note too")
    v, was, said, events = entry["v"], sl.get("current"), {"keep": "kept", "unkeep": "no longer kept", "use": "in use", "unuse": "out of use"}[a.act], []
    writes: list = []
    if a.act == "unuse":
        if kind_type != "job":
            raise refusal("Only a take's prompt is taken out of use with nothing in its place; go back to another version instead.")
        if v != was:
            raise UserError(f"{oid(obj)} {a.kind} {v} is not the version in use")
        sl["current"] = None
        L.save(f"{oid(obj)} {a.kind} {v} {said}")
        print(f"{oid(obj)} {a.kind} {v} {said}: the take has no prompt until one is written")
        return
    if a.act == "use":
        if v == was:
            raise UserError(f"{oid(obj)} {a.kind} {v} is the version in use already")
        verdict = entry.get("verdict")
        if verdict == "retired":
            verdict = entry.get("retired_from")
        entry["verdict"] = "approved" if verdict in KEEP_MARKS else "pending"  # it is work again, not history
        sl["current"] = v
        said += f" (was {was or 'none'})"
        if a.kind == "plan":
            of = [x["v"] for x in slot("scene", obj, "beats")["versions"] if str(x.get("date") or "") <= str(entry.get("date") or "")]
            events = use_plan(L, obj, entry, was, beats=of[-1] if of else None)  # its numbers are those of the list it was written from
        elif a.kind == "beats":
            rows_.take_numbers(obj)
        elif a.kind == "script" and kind_type == "film":
            writes = _script_use(L, obj, entry, was)
    else:
        if a.act == "keep" and entry.get("verdict") == "approved":
            raise UserError(f"{oid(obj)} {a.kind} {v} is kept already")
        if a.act == "unkeep" and entry.get("verdict") not in KEEP_MARKS:
            raise UserError(f"{oid(obj)} {a.kind} {v} is not kept")
        entry["verdict"] = "approved" if a.act == "keep" else "pending"
    entry.pop("retired_from", None)
    if a.note:
        add_note(entry, a.note, a.t, "director")
    L.save(f"{oid(obj)} {a.kind} {v} {said}" + (f": {a.note}" if a.note else ""), *events, writes=writes)
    print(f"{oid(obj)} {a.kind} {v} {said}")


def shot_note(a, L: Ledger, kind_type: str, obj: dict) -> None:
    """A note at a moment of a shot, t seconds into it, that says what it is for (kinds.NOTE_FOR): add, change nN, remove nN. on: the blockout version it was
    written over."""
    if kind_type != "shot":
        raise refusal("A note for the blockout, the prompt or the story stands on a shot.", f"fp note {L.cli} SHOT --for {'|'.join(kinds.NOTE_FOR)} --t SEC --text ...")
    notes, (op, nid) = obj.setdefault("notes", []), a.target or ("add", None)
    note = next((n for n in notes if nid and n.get("id") == nid), None)
    if op != "add" and note is None:
        raise refusal("That note is not there any more.", f"fp note {L.cli} {obj['id']} list")
    text = None if a.text is None else free_text(a.text, "the note", ABOUT_MAX)
    if text == "" or op == "add" and text is None:
        raise refusal("The note is empty.")
    if op == "remove":
        notes.remove(note)
        said = f"removed: {note['text']}"
    elif op == "add":
        n = obj["notes_seq"] = obj.get("notes_seq", 0) + 1
        add_note(obj, text, a.t, a.by, id=f"n{n}", **{"for": a.about}, **({"on": norm_v(a.on)} if a.on else {}))
        nid, said = f"n{n}", f"by {a.by}: {text}"
    else:
        note.update({k: v for k, v in (("text", text), ("t", None if a.t is None else num(a.t)), ("for", a.about)) if v is not None})
        if a.done is not None:
            note.update(done=True) if a.done else note.pop("done", None)
        said = f"changed: {note['text']}" + ("" if a.done is None else ", done" if a.done else ", open again")
    L.save(f"note {nid} on {oid(obj)} {said}")
    print(f"note {nid} on {oid(obj)} {said}")


def list_notes(a, L: Ledger, kind_type: str, obj: dict) -> None:
    """The open notes of a scene's shots, or of one shot, in their order."""
    shots = obj["shots"] if kind_type == "scene" else [obj] if kind_type == "shot" else None
    if shots is None:
        raise refusal("Name a scene or a shot to list its notes.")
    rows = [(s, n) for s in shots for n in timed_notes(s) if a.about in (None, n["for"])]
    for s, n in rows:
        print(f"{s['id']} {n['id']}" + (f" at {num(n['t'])} s into it" if "t" in n else "") + f" [{n['for']}]: {n['text']}")
    if not rows:
        print(f"no open notes on {oid(obj)}")


def timed_notes(shot: dict, about: str | None = None) -> list[dict]:
    """A shot's open notes that say what they are for, in the order of their moments."""
    return sorted((n for n in shot.get("notes") or [] if n.get("for") and not n.get("done") and about in (None, n["for"])), key=lambda n: n.get("t") or 0)


def cmd_note(a):
    """fp note <p> SCOPE [KIND vN | take N] --text ... | SHOT --for blockout|prompt|story [--t SEC] [--on vN] --text ... | SHOT change nN [...] [--done | --open] |
    SHOT remove nN | SCENE|SHOT list [--for ...]"""
    L = Ledger(a.project).load()
    kind_type, obj, _ = resolve_scope(L.data, a.scope)
    rest = a.target
    if rest == ["list"]:
        return list_notes(a, L, kind_type, obj)
    if len(rest) == 2 and rest[0] in ("change", "remove") or a.about and not rest:
        return shot_note(a, L, kind_type, obj)
    if a.about or a.on or a.done is not None:
        raise refusal("What a note is for goes with a note on a shot.")
    if a.text is None:
        raise refusal("The note is empty.")
    kind_type, obj = scope_owner(L.data, a, kind_type, obj, rest[0] if len(rest) == 2 else None)
    if not rest:
        target, what, said = obj, oid(obj), oid(obj)
    elif len(rest) == 2 and rest[0] == "take":
        if kind_type != "job":
            raise UserError(f"{a.scope} is a {kind_type}; versions belong to takes")
        target = find_take(obj, rest[1])
        what, said = f"{oid(obj)} take {target['n']}", f"version {target['n']} of {oid(obj)}"
    elif len(rest) == 2:
        target = get_version(slot(kind_type, obj, rest[0]), norm_v(rest[1]))
        what = said = f"{oid(obj)} {rest[0]} {target['v']}"
    else:
        raise refusal("Say what the note is on: a text (its kind and version) or a video of a take (its number).",
                      f"fp note {L.cli} SCOPE [KIND vN | take N] --text ...")
    add_note(target, a.text, a.t, a.by)
    at = f" at {num(a.t)} s" if a.t is not None else ""
    L.save(f"note on {what}{at} by {a.by}: {a.text}")
    print(f"note added to {said}{at}")


def audio_range(name: str, value: float, lo: float, hi: float, unit: str) -> float:
    if not lo <= value <= hi:
        raise UserError(f"{name} must be from {num(lo)} to {num(hi)} {unit}: {num(value)}")
    return value


def audio_label(text: str) -> str:
    if any(unicodedata.category(ch) == "Cc" for ch in text):
        raise UserError("label holds a control character")
    label = " ".join(text.split())
    if not label:
        raise UserError("label is empty")
    if len(label) > AUDIO_LABEL_MAX:
        raise UserError(f"label is too long: keep it under {AUDIO_LABEL_MAX} characters")
    return label


def film_song(L: Ledger, film: dict, path: str) -> dict:
    """A film's finished song as the film holds it: one file, under every scene in step (scene_sounds)."""
    f = need_file(L, path)
    if f.suffix.lower() not in AUDIO_EXT:
        raise UserError(f"{f.name} is not a sound file ({', '.join(AUDIO_EXT)})")
    from film_production import review_run  # it imports this module
    tool = os.environ.get("FILM_FFPROBE") or shutil.which("ffprobe")
    seconds = (review_run.probe(review_run.tool_cmd(tool), f) or {}).get("duration") if tool else None
    sha, size, _ = facts(f)
    return {"path": store_path(L, f), "label": audio_label(f.stem[:AUDIO_LABEL_MAX]), "sha1": sha, "bytes": size,
            "seconds": num(round(seconds, 3)) if seconds else None, "date": now()}


def song_stays(L: Ledger, film: dict, was: dict | None) -> tuple[list[str], list[str]]:
    """What another song on the film leaves as it was: the scenes that have a song of their own, and the takes that send the file
    the song was. Nothing is listed as out of date for it: a video is held against what it was sent."""
    if not was or was.get("sha1") == (film_format.song_file(film) or {}).get("sha1"):
        return [], []
    own = [sc["id"] for sc in film_scenes(L.data, film) if any(x.get("kind") == "song" for x in cuts.sounds(L.data, sc))]
    old = {x["id"] for x in library_of(L.data) if was.get("sha1") and x.get("sha1") == was["sha1"]}
    sends = [jb["id"] for sc in film_scenes(L.data, film) for jb in sc["jobs"]
             if not jb.get("archived") and any(r.get("ref") in old for r in jb.get("refs") or [])]
    return own, sends


def song_stays_said(own: list[str], sends: list[str]) -> list[str]:
    """The same, a sentence each."""
    return ([f"{', '.join(own)} {'has a song' if len(own) == 1 else 'have songs'} of {'its' if len(own) == 1 else 'their'} own and "
             f"keep{'s' if len(own) == 1 else ''} {'it' if len(own) == 1 else 'them'}"] if own else []) + (
            [f"take{'' if len(sends) == 1 else 's'} {', '.join(sends)} still send{'s' if len(sends) == 1 else ''} the song it was"] if sends else [])


def laid_sounds(L: Ledger, sc: dict) -> list[dict]:
    """The sounds laid on a scene in the cut in use, with their times on its clock."""
    return cut.sounds(L.data, sc, sibling("cut_reel").shots_of(L, sc)[0]) if cuts.sounds(L.data, sc) else []


def scene_sounds(L: Ledger, sc: dict) -> list[dict]:
    """The sounds under a scene: those laid on it and, unless it has a song of its own, the film's song from where the
    scenes before it have brought it. That one is `film_song`: it is in the ledger once, on the film. run_s: from where to where the film's scenes have
    it, on this scene's clock, for what comes in or goes out over more than one of them."""
    laid = laid_sounds(L, sc)
    film = next((f for f in L.data.get("films") or [] if f["id"] == sc.get("film")), None)
    song = film_format.song_file(film)
    if not song or sc.get("parked") or any(x.get("kind") == "song" for x in laid):
        return laid
    at, before, under = 0.0, 0.0, []
    for x in film_scenes(L.data, film):
        if x["id"] == sc["id"]:
            before = at
        end = at + scene_played_s(L, x)
        if not any(y.get("kind") == "song" for y in cuts.sounds(L.data, x)):
            under += [at, end]
        at = end
    heard = mix.of(song)
    if song.get("seconds") and before >= song["seconds"] - heard["trim_end_s"]:
        return laid  # it has ended before this scene
    return [{"id": "song", "kind": "song", "path": song["path"], "sha1": song["sha1"], "label": song["label"], "at_s": 0,
             "in_s": num(round(before, 3)), **heard, "film_song": True,
             "run_s": [num(round(x - before, 3)) for x in (under[0], under[-1])]}, *laid]


def cmd_audio(a):
    L = Ledger(a.project).load()
    sc = find_scene(L.data, a.sid)
    entries, stored = laid_sounds(L, sc), cuts.sounds(L.data, sc)
    hang = lambda x, at: cut.hang(L.data, sc, sibling("cut_reel").shots_of(L, sc)[0], x, at)  # noqa: E731
    if a.op == "list":
        if not entries:
            print(f"no audio on {sc['id']}")
        for x in entries:
            print(f"{x['id']} {x.get('kind')} \"{x.get('label')}\" at {num(x.get('at_s') or 0)} s, "
                  f"skip {num(x.get('in_s') or 0)} s, gain {num(x.get('gain_db') or 0)} dB"
                  f"{mix.said(x)}: {x.get('path')}")
        return 0
    if a.op == "add":
        if not a.target:
            raise refusal("Name the sound file to add.",
                          f"fp audio {L.cli} {sc['id']} add PATH --kind song|voice|sfx [--label T] [--at SEC]")
        if a.kind not in AUDIO_KINDS:
            raise refusal(f"Say what kind of sound it is: {', '.join(AUDIO_KINDS)}.")
        if any(x is not None for x in (a.mute, a.trim_end_s, a.fade_in_s, a.fade_out_s)):
            raise refusal("A sound is cut off at its end, faded and muted after it is added, not while adding it.")
        made_from = None
        if a.line is not None:
            if a.kind != "voice":
                raise refusal("Only a voice sound is made from a spoken line.")
            ln = find_line(sc, a.line)
            made_from = {"line": ln["id"], "text_sha1": text_sha1(ln["text"]),
                         "voice_id": voice_id(a.voice_id) if a.voice_id else line_voice(L.data, ln),
                         "model": free_text(a.model, "the voice model", 120) or None if a.model else None}
        elif a.voice_id is not None or a.model is not None:
            raise refusal("A voice and a voice model are recorded only for a sound made from a spoken line.")
        f = need_file(L, a.target)
        if f.suffix.lower() not in AUDIO_EXT:
            raise UserError(f"{f.name} is not a sound file ({', '.join(AUDIO_EXT)})")
        at = audio_range("The start", a.at_s or 0.0, *AUDIO_AT, "s")
        skip = audio_range("The skip into the file", a.in_s or 0.0, *AUDIO_IN, "s")
        gain = audio_range("The gain", a.gain_db or 0.0, *AUDIO_GAIN, "dB")
        label = audio_label(a.label if a.label is not None else f.stem[:AUDIO_LABEL_MAX])
        issued = [int(m.group(1)) for x in entries if (m := re.fullmatch(r"a(\d+)", x["id"]))]
        n = max([sc.get("audio_seq") or 0, *issued]) + 1  # the highest number ever issued: a removed id is not reused
        sha, size, _ = facts(f)
        entry = {"id": f"a{n:02d}", "kind": a.kind, "path": store_path(L, f), "label": label, "at_s": num(at),
                 "in_s": num(skip), "gain_db": num(gain), "mute": False, "sha1": sha, "bytes": size, "date": now()}
        if made_from:
            entry["made_from"] = made_from
        laid = {**entry, "id": f"{sc['id']}/{entry['id']}"}
        cuts.to_change(L.data, sc)["sounds"].append(laid)
        hang(laid, entry["at_s"])
        sc["audio_seq"] = n
        done = (f"audio {entry['id']} added to {sc['id']}: {a.kind} \"{label}\" at {num(at)} s"
                + (f", from line {made_from['line']}" if made_from else ""))
        L.save(done)
        print(done)
        return 0
    if not a.target:
        raise refusal("Name the sound.", f"fp audio {L.cli} {sc['id']} {a.op} aNN" + (" [--label T] [--at SEC] [--in SEC] "
                                                                                "[--trim-end SEC] [--fade-in SEC] [--fade-out SEC] [--gain DB] [--mute on|off]" if a.op == "set" else ""))
    entry = next((x for x in entries if x["id"] == a.target), None)
    if entry is None:
        raise UserError(f"scene {sc['id']} has no audio {a.target} (have: {', '.join(x['id'] for x in entries) or 'none'})")
    of = stored[entries.index(entry)]
    if a.op == "remove":
        cuts.take_off(L.data, sc, [of])
        done = f"audio {entry['id']} removed from {sc['id']}: {entry.get('kind')} \"{entry.get('label')}\" (the file stays)"
        L.save(done)
        print(done)
        return 0
    if a.kind is not None:
        raise refusal("A sound's kind is fixed when it is added.")
    if a.line is not None or a.voice_id is not None or a.model is not None:
        raise refusal("The spoken line, voice and voice model are recorded when the sound is added.")
    if all(v is None for v in (a.label, a.at_s, a.in_s, a.gain_db, a.mute, a.trim_end_s, a.fade_in_s, a.fade_out_s)):
        raise refusal(f"Nothing to change: give sound {entry['id']} at least one new value.",
                      "fields: --label, --at, --in, --trim-end, --fade-in, --fade-out, --gain, --mute")
    if a.label is not None:
        entry["label"] = audio_label(a.label)
    if a.at_s is not None:
        entry["at_s"] = num(audio_range("The start", a.at_s, *AUDIO_AT, "s"))
    if a.in_s is not None:
        entry["in_s"] = num(audio_range("The skip into the file", a.in_s, *AUDIO_IN, "s"))
    if a.gain_db is not None:
        entry["gain_db"] = num(audio_range("The gain", a.gain_db, *AUDIO_GAIN, "dB"))
    if a.mute is not None:
        entry["mute"] = a.mute == "on"
    of.update({k: entry[k] for k in ("label", "in_s", "gain_db", "mute")})
    ends = {k: None if x is None else num(audio_range(what, x, *span, "s")) for k, what, x, span in (
        ("trim_end_s", "What is left out at its end", a.trim_end_s, AUDIO_IN), ("fade_in_s", "The fade in", a.fade_in_s, AUDIO_FADE),
        ("fade_out_s", "The fade out", a.fade_out_s, AUDIO_FADE))}
    for x in (of, entry):
        mix.put(x, **ends)
    if a.at_s is not None:
        hang(of, entry["at_s"])
    done = (f"audio {entry['id']} set on {sc['id']}: {entry['kind']} \"{entry['label']}\" at {num(entry['at_s'])} s, "
            f"skip {num(entry['in_s'])} s, gain {num(entry['gain_db'])} dB" + mix.said(entry))
    L.save(done)
    print(done)
    return 0


LINE_TEXT_MAX = 2000
VOICE_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")


def voice_id(value: str) -> str:
    v = value.strip()
    if not VOICE_ID_RE.fullmatch(v):
        raise UserError(f"bad voice id '{value}': letters, digits, - and _ (the provider's voice id)")
    return v


def check_speaker(data, name: str, how: str | None = None) -> None:
    if name != NARRATOR and name not in (data["bible"].get("cast") or {}):
        raise refusal(f"The speaker {name or '(nothing)'} is neither a cast member nor the {NARRATOR}; add them to the "
                      f"cast first.", how)


def line_voice(data, line: dict) -> str | None:
    """The voice a line is spoken with: its own override, else its speaker's cast voice (the narrator has none)."""
    if line.get("voice_id"):
        return line["voice_id"]
    return ((data["bible"].get("cast") or {}).get(line.get("who")) or {}).get("voice_id")


def text_sha1(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def line_sounds(data, sc: dict, lid: str) -> list[dict]:
    return [x for x in cuts.named(data, sc) if (x.get("made_from") or {}).get("line") == lid]


def sound_is_current(data, line: dict, sound: dict) -> bool:
    mf = sound.get("made_from") or {}
    return mf.get("text_sha1") == text_sha1(line["text"]) and mf.get("voice_id") == line_voice(data, line)


def line_heard(data, sc: dict, line: dict) -> bool:
    """Whether a line has its sound: its own recording, or one placed on the cut that was made from its text and voice as they are now."""
    return recordings.of(data, line) is not None or any(sound_is_current(data, line, x) for x in line_sounds(data, sc, line["id"]))


def line_counts(data, sc: dict) -> tuple[int, int]:
    """(lines, lines with a sound as they are now)."""
    lines = sc.get("lines") or []
    return len(lines), sum(1 for ln in lines if line_heard(data, sc, ln))


def next_line(sc: dict) -> int:
    """The number of the scene's next spoken line: a removed one's is never given again."""
    issued = [int(m.group(1)) for x in (*(sc.get("lines") or []), *(sc.get("lines_gone") or [])) if (m := re.fullmatch(r"l(\d+)", x["id"]))]
    return max([sc.get("lines_seq") or 0, *issued]) + 1


def _said_already(L: Ledger, sc: dict, new: dict) -> dict | None:
    """The line with these words that the script in use says and that was removed from the scene: back in it, for the words are taken in again."""
    film = next((f for f in L.data.get("films") or [] if f["id"] == sc.get("film")), None)
    says = idents.said_in((script_raw(L, film, said_.in_use(film)) if film and said_.in_use(film) else None) or b"")
    ln = next((x for x in sc.get("lines_gone") or [] if f"{sc['id']}/{x['id']}" in says and (x["who"], x["text"]) == (new["who"], new["text"])), None)
    return said_.back(sc, ln["id"]) if ln else None


def scene_length(sc: dict) -> float | None:
    ends = [float(sh["range_s"][1]) for sh in sc["shots"]
            if isinstance(sh.get("range_s"), list) and len(sh["range_s"]) == 2]
    return max(ends) if ends else None


def scene_planned_s(L: Ledger, sc: dict) -> float | None:
    """A scene's planned seconds, the one rule for every reader: the end of its shots' ranges, else the sum of its
    ladder jobs' lengths, else its current plan's runtime; None when it has none of them."""
    own = scene_length(sc)
    if own:
        return own
    lengths = [float(d) for jb in ladder_jobs(L.data, sc)
               if isinstance(d := jb.get("duration_s"), (int, float)) and not isinstance(d, bool) and d > 0]
    if lengths and not shots_without_job(L.data, sc):
        return num(round(sum(lengths), 3))
    return plan_runtime(L, sc)


def scene_played_s(L: Ledger, sc: dict) -> float:
    """A scene's seconds on the cut, where a filmed shot is as long as its take has it."""
    ends = [r[1] for x in cut.arranged(L.data, sc, sc["shots"]) if (r := cut.range_of(x))]
    return max(ends) if ends else scene_planned_s(L, sc) or 0.0


def plan_runtime(L: Ledger, sc: dict) -> float | None:
    cur = current(slot("scene", sc, "plan"))
    if not cur:
        return None
    try:
        _, plan, _ = plan_check(L, cur)
        if plan is None or not plan.shots or not all(str(s["dur"]).replace(".", "", 1).isdigit() for s in plan.shots):
            return None
        return sum(float(s["dur"]) for s in plan.shots)
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return None
