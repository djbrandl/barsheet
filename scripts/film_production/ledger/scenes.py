"""Scenes, their continuity and the shots a plan gives them."""
from __future__ import annotations

import contextlib
import copy
import json
import os
import sys
import unicodedata
from pathlib import Path

from film_production.core import cut, files as files_, guises, idents, model, names as names_
from film_production.core import plan as plan_, rows as rows_, said as said_
from film_production.core.spoken import NARRATOR
from film_production.desk import assumed  # pure: how a text's beats are told apart
from film_production.ledger.find import check_id, get_version, kept_versions, motion
from film_production.ledger.shotlist import parse_plan_shots, sibling
from film_production.ledger.store import (
    Ledger, _script_bytes, abs_path, as_held, beats_check, casting, current, empty_slot, film_scenes, films_in_order, find_film, find_scene, new_shot, pick_film,
    real_designs, scenes_in_order, slot, store_path)
from film_production.ledger.words import ABOUT_MAX, KINDS, PANEL_MARK, TRACKS, UserError, actor, posix, refusal, the_tool

continuity = sibling("continuity")
things = sibling("things")
cutting = sibling("cutting")


def check_real_wardrobe(data, name: str, was: str, now_: str) -> None:
    """The wardrobe a turn writes for a scene, held to the rule for a real design's own words."""
    said = (real_designs.wardrobe_problem(data, name, was)
            if PANEL_MARK in os.environ and not continuity.same(was, now_) else None)
    if said:
        raise refusal(said, "The director can write it by hand, under Continuity on the Storyboard.")


def free_text(text: str, what: str, limit: int) -> str:
    """One line of the director's or Claude's words: no control characters, whitespace collapsed, within `limit`."""
    if any(unicodedata.category(ch) == "Cc" and ch not in "\n\t" for ch in text):
        raise UserError(f"{what} holds a control character")
    text = " ".join(text.split())
    if len(text) > limit:
        raise UserError(f"{what} is too long: keep it under {limit} characters")
    return text


def new_scene(data, sid: str, name: str, purpose: str, film: str, order: int | None = None) -> dict:
    """A scene of a film, added to the ledger: last in order unless order says."""
    if order is None:
        order = max((sc.get("order", 0) for sc in data["scenes"]), default=0) + 1
    data["scenes"].append({"id": sid, "name": name, "order": order, "purpose": purpose, "film": film, "location": None,
                           "track": None, "motion": {"mode": "none", "note": ""}, "plan": empty_slot(),
                           "artifacts": {k: empty_slot() for k in KINDS["scene"] if k != "plan"},
                           "shots": [], "jobs": [], "status": "setup"})
    return data["scenes"][-1]


def cmd_scene(a):
    L = Ledger(a.project).load()
    data = L.data
    if a.op == "list":
        if not data["scenes"]:
            print("no scenes")
        for sc in scenes_in_order(data):
            print(f"{sc['id']} (order {sc.get('order')}) {sc.get('name')}  [film {sc.get('film') or '-'} | {'parked | ' if sc.get('parked') else ''}"
                  f"status {sc.get('status')}]")
        return 0
    if a.op == "track":
        if not a.sid or a.value_ not in TRACKS:
            raise refusal(f"Name the scene and a track: {', '.join(TRACKS)}.", f"fp scene {L.cli} track SID {'|'.join(TRACKS)}")
        sc = find_scene(data, a.sid)
        event = set_track(L, sc, a.value_)
        L.save(event)
        print(f"scene {a.sid} track {a.value_}")
        return 0
    if a.op == "cut":
        return cutting.arrange(the_tool(), L, a)
    if a.shot is not None or a.piece is not None or a.take is not None:
        raise UserError("--shot, --piece and --take go with `fp scene P cut SID ...`")
    if a.value_ is not None:
        raise UserError(f"unexpected argument '{a.value_}'")
    if not a.sid:
        raise refusal("Name the scene.", f"fp scene {L.cli} {a.op} SID ...")
    if a.op == "remove":
        return things.remove_scene(the_tool(), L, find_scene(data, a.sid))
    if a.op in ("park", "unpark"):
        return _park_scene(L, find_scene(data, a.sid), a.op == "park")
    if a.op == "copy":
        return things.copy_scene(the_tool(), L, find_scene(data, a.sid))
    if a.op == "set":
        return _set_scene(L, a, find_scene(data, a.sid))
    if a.location is not None:
        raise refusal("The place is given to an existing scene, not when it is added.", f"fp scene {L.cli} set {a.sid} --location NAME")
    if a.track is not None or a.motion is not None or a.motion_note is not None:
        raise refusal("The track and the motion are changed on an existing scene, not when it is added.",
                      f"fp scene {L.cli} set {a.sid} --track T --motion M")
    check_id(data, a.sid, "scene")
    existing = next((sc for sc in data["scenes"] if sc["id"] == a.sid), None)
    if existing is None:
        if not a.name:
            raise refusal(f"A new scene needs a name.", f"fp scene {L.cli} add {a.sid} --name N")
        film = pick_film(data, a.film)["id"]
        added = new_scene(data, a.sid, a.name, a.purpose or "", film, a.order)
        order, writes = added["order"], script_has(L, added)
        L.save(f"scene {a.sid} added to film {film}: {a.name}", writes=writes)
        print(f"scene {a.sid} added (order {order}, film {film})")
        return 0
    for key in ("name", "purpose", "order"):
        if getattr(a, key) is not None:
            existing[key] = getattr(a, key)
    if a.film is not None:
        existing["film"] = find_film(data, a.film)["id"]
    L.save(f"scene {a.sid} updated")
    print(f"scene {a.sid} updated")


def _park_scene(L: Ledger, sc: dict, on: bool) -> int:
    """fp scene park | unpark: a parked scene keeps its place, its shots, takes and pieces of the cut, and is no part of the film:
    it has no number, is not played, checked or asked for anything."""
    sid, verb = sc["id"], "parked" if on else "put back in the film"
    if bool(sc.get("parked")) == on:
        print(f"scene {sid} is {'parked' if on else 'in the film'} already")
        return 0
    if on:
        sc["parked"] = True
    else:
        del sc["parked"]
    L.save(f"scene {sid} {verb}")
    print(f"scene {sid} {verb}")
    return 0


def cmd_cut(a):
    return cutting.cmd_cut(the_tool(), a)


def cmd_continuity(a):
    """What each scene says of its time of day, wardrobe, props and injuries, and where two scenes clash
    (continuity.py). A clash is a notice, never a gate."""
    L = Ledger(a.project).load()
    data = L.data
    given = {k: v for f in (*continuity.KEYS, *continuity.FIELDS) for k in (f, f"{f}_why")
             if (v := getattr(a, k)) is not None}
    if a.op == "list":
        if a.sid or a.cast is not None or given or a.new_day is not None:
            raise refusal("The list takes only a film.", f"fp continuity {L.cli} list [--film FID]")
        out = []
        for f in [find_film(data, a.film)] if a.film else films_in_order(data):
            scenes = film_scenes(data, f)
            found = continuity.follow(scenes)
            out += [{"scene": sc["id"], "name": sc.get("name"), "film": f["id"], **continuity.view(sc),
                     "contradictions": [continuity.sentence(sc, x) for x in found[sc["id"]]["clashes"]]} for sc in scenes]
        if a.json:
            print(json.dumps(out, indent=2, ensure_ascii=False))
            return 0
        for x in out:
            why = lambda text: f" (changes here: {text})" if text else ""
            print(f"{x['scene']} {x['name']}: {x['time'] or 'no time of day'}{', a new day' if x['new_day'] else ''}"
                  f"{why(x['time_why'])}")
            if x["scene_props"]:
                print(f"  props nobody carries: {x['scene_props']}{why(x['scene_props_why'])}")
            for who, e in x["cast"].items():
                print(f"  {who}: " + "; ".join(f"{k} {e[k] or '-'}{why(e[k + '_why'])}" for k in continuity.FIELDS)
                      )
            for text in x["contradictions"]:
                print(f"  clash: {text}")
        print(f"clashes: {sum(len(x['contradictions']) for x in out)}")
        return 0
    if not a.sid:
        raise refusal("Name the scene.", f"fp continuity {L.cli} set SID --time T | --cast NAME --wardrobe W --props P --injuries I")
    if a.film or a.json:
        raise refusal("A film and the JSON form are for the list only.")
    sc = find_scene(data, a.sid)
    its = [k for k in given if k.removesuffix("_why") in continuity.FIELDS]
    if a.cast is not None and not its:
        raise refusal(f"Say what {a.cast} wears, carries or suffers in this scene.", "--wardrobe, --props, --injuries")
    if not given and a.new_day is None:
        raise refusal(f"Nothing to change: give scene {sc['id']} at least one value.",
                      "fields: --time, --new-day, --scene-props; with --cast NAME: --wardrobe, --props, --injuries; each but "
                      "--new-day with its -why")
    if its and a.cast is None:
        raise refusal("Wardrobe, props and injuries are a cast member's; name who. A prop nobody carries is the scene's.",
                      "--cast NAME | --scene-props P")
    given = {k: free_text(v, f"the {k.replace('_why', ' reason').replace('_', ' ')}", continuity.TEXT_MAX) for k, v in given.items()}
    if given.get("time") and given["time"] not in continuity.TIMES:
        raise refusal(f"The time of day is one of {', '.join(continuity.TIMES)}.", "--time")
    was = continuity.view(sc)
    now_ = copy.deepcopy(was)
    if a.new_day is not None:
        now_["new_day"] = a.new_day == "on"
    if "wardrobe" in given:
        check_real_wardrobe(data, a.cast, was["cast"].get(a.cast, {}).get("wardrobe", ""), given["wardrobe"])
    for entry, keys in ((now_, continuity.KEYS), (now_["cast"].setdefault(a.cast, {}) if its else {}, continuity.FIELDS)):
        for k in keys:
            if k in given and given[k] != entry.get(k, ""):
                if not continuity.same(given[k], entry.get(k, "")):
                    entry[f"{k}_why"] = ""  # the reason was for the old value
                entry[k] = given[k]
            if f"{k}_why" in given:
                entry[f"{k}_why"] = given[f"{k}_why"]
                if given[f"{k}_why"] and not entry.get(k):
                    raise refusal(f"Scene {sc['id']} says nothing of the {k.replace('_', ' ')} yet; say what "
                                  f"it is before why it changes.")
            if not entry.get(k):
                entry[f"{k}_why"] = ""
    cast = {who: kept for who, e in now_["cast"].items() if (kept := {k: v for k, v in e.items() if v})}
    if its and any(cast.get(a.cast, {}).get(k) for k in continuity.FIELDS):
        check_named(data, "cast", [a.cast])
    new = {**{k: v for k, v in now_.items() if k != "cast" and v}, **({"cast": cast} if cast else {})}
    if new:
        sc["continuity"] = new
    else:
        sc.pop("continuity", None)
    said = ", ".join([f"{k.replace('_', ' ')} {v or '(cleared)'}" for k, v in given.items()]
                     + ([f"a new day {a.new_day}"] if a.new_day is not None else []))
    L.save(f"continuity of {sc['id']} set" + (f" for {a.cast}" if its else "") + f": {said}")
    print(f"continuity of {sc['id']} set" + (f" for {a.cast}" if its else "") + f": {said}")
    film = next((f for f in data["films"] if f["id"] == sc.get("film")), None)
    if film:
        for x in (continuity.follow(film_scenes(data, film)).get(sc["id"]) or {"clashes": []})["clashes"]:
            print(f"notice: {continuity.sentence(sc, x)}")
    return 0


def set_track(L: Ledger, sc: dict, value: str) -> str:
    """The director's track switch. Returns the log event; what does not fit the quick limits is said, not refused."""
    was, plan = sc.get("track"), current(slot("scene", sc, "plan"))
    sc["track"], sc["track_by"] = value, "director"
    if value == "quick" and plan:
        for x in quick_problems(L, plan):
            print(f"notice: plan {plan['v']} is past the quick track's limits: {x}")
    return f"scene {sc['id']} track {value}" + (f" (was {was})" if was and was != value else "")


def use_plan(L: Ledger, sc: dict, entry: dict, was: str | None, raw: bytes | None = None, who: str | None = None, beats: str | None = None) -> list[str]:
    """A plan that comes into use (registered, or gone back to; was: the version it takes over from) sets the scene's track, unless the
    director set it, and is checked: every problem is a `notice:` line, none stops it. raw: what its file will hold, when the save itself
    writes it. The rows in use are kept on the version that goes. One that was in use before puts its own back; a new one is read into them,
    but for what the director made by hand (who: whose words the plan is). beats: the version of the beats list it counts by (None: the one
    in use). Returns the log events."""
    rows_.leave(sc, was)
    made = _rows_back(L, sc, held, was) if (held := entry.pop("rows", None)) else []
    tr, was = entry.get("track"), sc.get("track")
    if was in TRACKS and sc.get("track_by") == "director" and tr in TRACKS:
        if tr != was:
            print(f"notice: plan {entry['v']} of {sc['id']} names the track {tr}; the scene stays on {was}, the track you chose")
        tr = None
    problems = plan_check(L, entry, raw)[2]
    if (tr or was) == "quick":
        problems = list(dict.fromkeys(problems + quick_problems(L, entry, raw)))
    for x in problems:
        print(f"notice: plan {entry['v']} of {sc['id']}: {x}")
    try:
        text = idents.spelled(raw, L.data).decode("utf-8-sig") if raw is not None else files_.text(files_.named(L.dir, entry["path"]), "replace", L.data)
    except (OSError, UnicodeDecodeError, files_.Outside):
        text = ""
    if not held:
        made = shots_from_plan(L, sc, text, who or model.AI, beats, was) if text else []
        entry["read"] = bool(made)
    if tr not in TRACKS:
        return made
    sc["track"], sc["track_by"] = tr, "plan"
    return ([f"scene {sc['id']} track {tr} (from plan {entry['v']})"] if was != tr else []) + made


def _set_scene(L: Ledger, a, sc: dict):
    """fp scene <p> set <sid>: name, purpose, order, track, motion mode and note; only the flags given change."""
    events = []
    check_hand(L, a, sc, f"scene {sc['id']}", [k for k in model.Scene.keys() if k != "name" and getattr(a, k) is not None])
    for key in model.Scene.keys():
        value = getattr(a, key)
        if value is not None:
            value = free_text(value, f"the {key}", ABOUT_MAX)
            if key == "location":
                check_named(L.data, "location", [value] if value else [])
                was_there, value = casting.shown(the_tool(), L, sc), value or None
                if not sc.get("location") and {sh.get("location") for sh in sc["shots"]} == {value}:  # the place they all named by themselves is the scene's now
                    for sh in sc["shots"]:
                        sh["location"] = None
            if key == "name" and not value:
                raise refusal("The scene's name is empty.")
            sc[key] = value
            own(L, sc, [key])
            events.append(f"{key} \"{value}\"" if key != "location" else f"place {value or '(cleared)'}")
            if key == "location":
                events[-1] += casting.follow(the_tool(), L, sc, was_there)
    if a.order is not None:
        sc["order"] = a.order
        events.append(f"order {a.order}")
    if a.film is not None:  # a scene moves with its shots, jobs and takes: they are held inside it
        was, sc["film"] = sc.get("film"), find_film(L.data, a.film)["id"]
        events.append(f"film {sc['film']}" + (f" (was {was})" if was and was != sc["film"] else ""))
    if a.track is not None:
        events.append(set_track(L, sc, a.track).split(" ", 2)[2])
    if a.motion is not None or a.motion_note is not None:
        mo = motion(sc)
        if a.motion is not None:
            mo["mode"] = a.motion
        if a.motion_note is not None:
            mo["note"] = free_text(a.motion_note, "the motion note", ABOUT_MAX)
        sc["motion"] = mo
        events.append(f"motion {mo['mode']}" + (f" ({mo['note']})" if mo["note"] else ""))
    if not events:
        raise refusal(f"Nothing to change: give scene {sc['id']} at least one new value.",
                      "fields: --name, --purpose, --value, --driver, --tone, --blocking, --light, --sound, --details, --location, --order, --film, --track, --motion, --motion-note")
    L.save(f"scene {sc['id']} set: " + ", ".join(events))
    print(f"scene {sc['id']} set: " + ", ".join(events))
    return 0


def plan_track(f: Path, raw: bytes | None = None) -> str | None:
    """The `Track:` line of a plan file (quick | full | direct), read with beats_check's own pattern; None when absent,
    a warning when unreadable as a track. raw: what the file will hold, when the save itself writes it."""
    if raw is None and not f.is_file():
        return None
    m = sibling("beats_check").TRACK_LINE.search((raw or f.read_bytes()).decode("utf-8-sig", errors="replace"))
    if m and m.group(1).lower() in TRACKS:
        return m.group(1).lower()
    if m:
        print(f"warning: Track: {m.group(1)} in {f.name} is not {', '.join(TRACKS)}; track unchanged", file=sys.stderr)
    return None


def plan_check(L: Ledger, entry: dict, raw: bytes | None = None):
    """(beats_check module, parsed plan, problems) for a registered plan version, as it reads now (plan_words)."""
    f = abs_path(L, entry["path"])
    if raw is None and not f.is_file():
        return None, None, [f"plan file missing: {entry['path']}"]
    bc, sc = sibling("beats_check"), next((x for x in L.data["scenes"] if any(v is entry for v in slot("scene", x, "plan")["versions"])), None)
    text = plan_words(L, sc, entry) if raw is None and sc and entry.get("read") else idents.spelled(raw or f.read_bytes(), L.data).decode("utf-8-sig", errors="replace")
    plan = bc.load_plan(text.replace("\r\n", "\n"))
    return bc, plan, bc.check(plan)[0]


def quick_problems(L: Ledger, entry: dict, raw: bytes | None = None) -> list[str]:
    """Why a plan version cannot run on the quick track: over 15 s, over 4 shots, or more than one location named on
    its `Location:` header line (beats_check's own pattern and comma-separated parse, beats_check.location_names)."""
    bc, plan, problems = plan_check(L, entry, raw)
    if plan is None or plan.parse_problems or not plan.shots:
        return problems or ["the plan has no shot table to check"]
    if not all(bc.seconds(s["dur"]) for s in plan.shots):
        return [f"plan fails beats_check: {problems[0]}" if problems else "a dur cell is not a number of seconds"]
    total, shots, reasons = sum(bc.seconds(s["dur"]) for s in plan.shots), len(plan.shots), []
    if total > bc.QUICK_MAX_SECONDS:
        reasons.append(f"it runs {total} s (quick allows {bc.QUICK_MAX_SECONDS} s)")
    if shots > bc.QUICK_MAX_SHOTS:
        reasons.append(f"it has {shots} shots (quick allows {bc.QUICK_MAX_SHOTS})")
    places = bc.location_names("\n".join(plan.head))
    if len(places) > 1:
        reasons.append(f"it names {len(places)} locations ({', '.join(places)}; quick allows one)")
    return reasons


def previs_inputs(L: Ledger, kind: str, f: Path) -> dict | None:
    """A pre-vis version folder whose set was built from a location still holds match_frame.json (blender-previs) ->
    the version's inputs {"reference_image": <its `image_resolved`, stored like every ledger path: relative to the
    project folder when inside it, absolute otherwise>}; None for anything else."""
    mf = f / "match_frame.json"
    if kind != "previs" or not mf.is_file():
        return None
    try:
        data = json.loads(mf.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise UserError(f"{posix(mf)} is unparseable ({exc}); re-run blender-previs into a new version folder") from None
    image = data.get("image_resolved") if isinstance(data, dict) else None
    if not isinstance(image, str) or not image.strip():
        raise UserError(f"{posix(mf)} names no reference image ('image_resolved'); re-run blender-previs into a new "
                        "version folder")
    return {"reference_image": store_path(L, Path(image))}


def ref_line(entry: dict | None) -> str | None:
    """'ref: <still>' for a version built from a reference still (status, board)."""
    ref = ((entry or {}).get("inputs") or {}).get("reference_image")
    return f"ref: {ref}" if ref else None


def not_over_kept(L: Ledger, f: Path) -> None:
    """Refuse a turn's file that is a kept version's own: the words it wrote over that version are not registered."""
    if PANEL_MARK in os.environ and f.is_file():
        for x in kept_versions(L.data):
            if x.get("path") and abs_path(L, str(x["path"])).resolve() == f.resolve():
                raise refusal(f"The director kept the version in {x['path']}: a turn does not write over it. Write the new "
                              "words into a new file and register that one.")


def _prompt_held(L: Ledger, job: dict, raw: bytes, was: bytes | None) -> bytes:
    """A prompt as this world stores it: a line of its scene that it has somebody say is the line's mark (said.in_prompt)."""
    try:
        text = said_.in_prompt(raw.decode("utf-8"), cut.job_of(L.data, job["id"])[0])
    except UnicodeDecodeError:
        return raw
    return as_held(L, text.encode("utf-8"), was)


def script_raw(L: Ledger, film: dict, entry: dict | None) -> bytes | None:
    """The same, with the marks it gets at the next save."""
    if entry is None:
        return None
    found = next((m["now"] for m in L.unmarked if (m["film"], m["v"], m["path"]) == (film["id"], entry["v"], entry.get("path"))), None)
    return found if found is not None and not entry.get("said") else _script_bytes(L, entry)


def _speaks(L: Ledger):
    return lambda who: who == NARRATOR or who in (L.data["bible"].get("cast") or {})


def _left(L: Ledger, left: list[tuple]) -> None:
    for sid, lid in left:
        ln = find_line(find_scene(L.data, sid), lid, gone=True)
        print(f"notice: {ln['who']}: \"{names_.short(ln['text'])}\" is not in the script any more, so it is out of scene {sid}. It is kept with "
              "its recording and time, and is back with a script that has it")


def _script_read(L: Ledger, film: dict, entry: dict, raw: bytes, was: bytes | None) -> bytes:
    """A script's words are read into rows. Returns what its file is to hold."""
    new, left = said_.read_in(L.data, film, entry, raw, was, _speaks(L))
    _left(L, left)
    if was is not None:  # the lines of the text that stay keep what was settled in them
        was = idents.SAID.sub(lambda m: m[0].replace(f"/{m[3]}/", f"/{entry['v']}/", 1) if m[3] else m[0], was.decode("utf-8", "replace")).encode("utf-8")
    return as_held(L, new, was)


def _script_new(L: Ledger, film: dict, entry: dict, raw: bytes) -> bytes:
    """The words of a new version of the script, before it is registered: as its file is to hold them. entry: its number; what is noted on it is added."""
    cur = said_.in_use(film)
    was = script_raw(L, film, cur)
    if was is not None:
        said_.keep(L.data, film, cur, was)
    return _script_read(L, film, entry, raw, was)


def _script_wrote(entry: dict, raw: bytes, new: bytes) -> list[tuple[str, bytes]]:
    """Its file holds the same words in another way now."""
    if new == raw:
        return []
    said_.took(entry, new)
    entry["said"] = True
    return [(entry["path"], new)]


def script_has(L: Ledger, sc: dict) -> list[tuple[str, bytes]]:
    """A scene came into the ledger: what the script in use has said in it are its rows. Returns the files to write."""
    film = next((f for f in L.data.get("films") or [] if f["id"] == sc.get("film")), None)
    cur = film and said_.in_use(film)
    raw = script_raw(L, film, cur) if cur else None
    if raw is None:
        return []
    new = said_.scene_comes(L.data, film, sc, raw, _speaks(L))
    return _script_wrote(cur, raw, as_held(L, new, raw)) if new != raw else []


def keep(L: Ledger, row: dict, fields: dict, who: str) -> list[str]:
    """Give an entry these properties as made by `who` (model.HAND | model.AI). What the director made by hand stays as it is
    when it is a model's turn: its keys are returned."""
    path = next((x.path for x in model.every(the_tool(), L) if x.row is row), ())
    stays = []
    for k, v in fields.items():
        if row.get(k) == v:
            continue
        if who == model.AI and (model.maker(row, k) or model.told_by(L).get((*path, k))) == model.HAND:
            stays.append(k)
            continue
        row[k] = v
        model.mark(row, [k], who)
        L.made.add((id(row), k))
    return stays


def plan_words(L: Ledger, sc: dict, entry: dict) -> str:
    """A version of the shot plan as text: its file, saying what its rows say. Those of the version in use are the shots themselves, so it never
    says something else than they do. One whose text was not read into rows is its file."""
    text, mine = files_.text(files_.named(L.dir, entry["path"]), "replace", L.data), entry is current(slot("scene", sc, "plan"))
    held = rows_.kept(sc) if mine else entry.get("rows")
    if not entry.get("read") or not held:
        return text
    bc, beats, structure = beats_check(), rows_.of(sc, held["beats"]), None
    if beats and (new := rows_.printed(text, beats, assumed.beat_lines(text, bc))) != text:
        text, of = new, get_version(slot("scene", sc, "beats"), held["beats"])
        with contextlib.suppress(OSError, files_.Outside, files_.NotAPath):
            structure = files_.text(files_.named(L.dir, of["path"]), "replace", L.data)
    shots, more = list(held["shots"].items()), {}
    if mine:
        at = {rows_.short(sc, sh): sh for sh in sc["shots"]}
        known, noted = list(L.data["bible"].get("cast") or {}), model.of_plan(text)[1]
        said = casting.finder(known, text)
        more = {"track": sc["track"] if sc.get("track") in TRACKS else None,
                "places": list(dict.fromkeys(p for nn, _ in shots if (p := guises.place_of(sc, at[nn])))),
                "names": {nn: f["cast"] for nn, f in shots if model.maker(at[nn], "cast") == model.HAND and f.get("cast")
                          and set(said((noted.get(nn) or {}).get("names", ""))) != set(f["cast"])}}
    return plan_.printed(text, held["scene"], shots, {nn: bc._spans(rows_.numbers(sc, f.get("beats"), held["beats"])) for nn, f in shots}, structure, **more)


def _rows_back(L: Ledger, sc: dict, held: dict, was: str | None) -> list[str]:
    """A version of the plan that was in use before has its rows back on the shots and the scene, whoever made them. Returns the log events."""
    created = len(sc["shots"])
    L.made |= {(id(row), k) for row, keys in rows_.put_in(sc, held, was, new_shot) for k in keys}
    if not all("cast" in f for f in held["shots"].values()):  # read from its file, which names them in its words only
        casting.write_down(the_tool(), L, sc)
    return [f"{sc['id']}: its {len(held['shots'])} shots are the plan's ({len(sc['shots']) - created} new)", *_sent_too(L, sc)]


def _sent_too(L: Ledger, sc: dict) -> list[str]:
    return [f"{jb['id']} sends {', '.join(came)} too" for jb in sc["jobs"]
            if not cut.all_picked(L.data, sc, jb) and (came := casting.attach(the_tool(), L, sc, jb))]


def shots_from_plan(L: Ledger, sc: dict, text: str, who: str, beats: str | None = None, was: str | None = None) -> list[str]:
    """A new plan's text, read into the shots and the scene once. Returns the log events. A plan that does not pass its check changes nothing
    (use_plan has said why)."""
    try:
        rows, _ = parse_plan_shots(text)
    except UserError:
        return []
    created, stays = 0, []
    for r in rows:
        sid = f"{sc['id']}_{r['nn']}"
        shot = next((x for x in sc["shots"] if x["id"] == sid), None)
        if shot is None:
            if any(x["id"] == sid for s in L.data["scenes"] for x in s["shots"]):
                return []
            shot = new_shot(sid)
            sc["shots"].append(shot)
            created += 1
        shot.pop("beside_plan", None)
        r["fields"]["beats"] = rows_.named(r["fields"]["beats"], rows_.of(sc, beats))
        if model.maker(sc, "location") == model.HAND and not shot.get("location"):
            r["fields"].pop("location", None)  # the director's place for the scene stands
        stays += [f"{r['nn']} {k.replace('_', ' ')}" for k in keep(L, shot, r["fields"], who)]
    rows_.leave_out(sc, {r["nn"] for r in rows}, was)
    mine = {k: v for k, v in model.of_plan(text)[0].items() if k != "purpose" or not sc.get("purpose") or who == model.HAND}
    stays += [f"the scene's {k}" for k in keep(L, sc, mine, who)]
    casting.write_down(the_tool(), L, sc, text)
    sent = _sent_too(L, sc)
    if stays:
        print(f"yours, so left as they are: {', '.join(stays)}")
    return [f"{sc['id']}: its {len(rows)} shots are the plan's ({created} new)", *sent]


def own(L: Ledger, row: dict, keys) -> None:
    """These properties were just written by this command's actor: the director's are made by hand, and stay so when a model
    writes them on the director's word."""
    for k in keys:
        if actor() == "director" or model.maker(row, k) != model.HAND:
            model.mark(row, [k], model.HAND if actor() == "director" else model.AI)
        L.made.add((id(row), k))


def check_hand(L: Ledger, a, row: dict | None, what: str, keys) -> None:
    """A model changes what the director made by hand only on their word (--asked)."""
    if actor() == "director" or getattr(a, "asked", False) or row is None:
        return
    path = next((x.path for x in model.every(the_tool(), L) if x.row is row), ())
    keys = [k for k in keys if getattr(a, k, None) is None or str(getattr(a, k)) != str(row.get(k))]  # the same words change nothing
    mine = [k for k in keys if (model.maker(row, k) or model.told_by(L).get((*path, k))) == model.HAND]
    if mine:
        raise refusal(f"The {', '.join(k.replace('_', ' ') for k in mine)} of {what} {'were' if len(mine) > 1 else 'was'} set by the "
                      "director. Say what you would change and why; change it only when they ask for it in this conversation.",
                      "with their word: the same command and --asked")


def find_line(sc: dict, lid: str, gone: bool = False) -> dict:
    """gone: also one that left the scene (said.py)."""
    line = next((x for x in (*(sc.get("lines") or []), *(sc.get("lines_gone") or [] if gone else [])) if x["id"] == lid), None)
    if line is None:
        have = ", ".join(x["id"] for x in sc.get("lines") or []) or "none"
        raise UserError(f"scene {sc['id']} has no line {lid} (have: {have})")
    return line


def check_named(data, what: str, names: list[str]) -> None:
    """The cast, locations (what: location) and scenes a library entry names are in the project."""
    known = {sc["id"] for sc in data["scenes"]} if what == "scene" else \
        data["bible"].get(OWNED[what][0]) or {}
    unknown = [n for n in names if n not in known]
    if unknown:
        raise refusal(f"The {what} named {', '.join(unknown)} is not in the project (have: "
                      f"{', '.join(sorted(known)) or 'none'}).")


# cast, places and props: (the book, its picture's field, the role a job sends it as and its tag, the library's field for its name)
OWNED = {"cast": ("cast", "sheet", "character", "cast"), "location": ("locations", "plate", "location", "locations"),
         "prop": ("props", "picture", "prop", "props")}
