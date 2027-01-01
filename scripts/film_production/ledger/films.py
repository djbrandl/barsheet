"""Films: added, copied, changed, removed; the background; what is ready."""
from __future__ import annotations

import copy
import json
import math
import os
import re
from pathlib import Path

from film_production.core import cut, cuts, files as files_, film_format, guises, mix
from film_production.core import said as said_
from film_production.ledger.flags import next_id
from film_production.ledger.history import item_path, ledger_problems, no_film_run
from film_production.ledger.looks import _current_jobs, _taken_ids, new_film
from film_production.ledger.ready import readiness
from film_production.ledger.refs import text_or_file
from film_production.ledger.scenes import free_text
from film_production.ledger.shots import audio_range, film_song, song_stays, song_stays_said
from film_production.ledger.state import arrivals, background_of, film_facts, film_line, forks, off_ledger, reviews_arrivals
from film_production.ledger.store import Ledger, abs_path, film_scenes, films_in_order, find_film, library_of, links, picture_there, store_path
from film_production.ledger.takes import load_targets
from film_production.ledger.texts import in_world
from film_production.ledger.words import ABOUT_MAX, AUDIO_FADE, AUDIO_GAIN, AUDIO_IN, BACKGROUND_MAX, UserError, actor, facts, file_sha1, holds_a_key, money, now, num, posix, refusal


def free_id(L: Ledger, ids: list[str], first: str, taken: set[str]) -> str:
    """The id a form fills in for one more of `ids` (in their order): the newest numbered one's pattern counted on, by tens
    where the numbers go by tens; `first` when none has a number. Never one that is taken or left files behind."""
    last = next((m for x in reversed(ids) if (m := re.fullmatch(r"(.*?)([0-9]{1,6})", x))), None)
    stem, digits = last.groups() if last else re.fullmatch(r"(.*?)([0-9]+)", first).groups()
    used = [int(m[1]) for x in ids if (m := re.fullmatch(re.escape(stem) + r"([0-9]{1,6})", x))]
    start = used[0] if used else int(digits)
    step = 10 if len(digits) > 1 and start and start % 10 == 0 else 1
    n = (max(used) // step + 1) * step if used else start
    while (new := f"{stem}{n:0{len(digits)}d}") in taken or any(
            (L.dir / folder / new).exists() for folder in ("jobs", "scenes", "stills", "previs", "blockout", "refs")):
        n += step
    return new


def _fresh_scene_id(L: Ledger, sc: dict, taken: set[str]) -> str:
    """The next sNN for a copy of sc that nothing has, had or left files under, nor any of the shot ids it brings."""
    n = max([int(m.group(1)) for x in taken if (m := re.fullmatch(r"s([0-9]{1,6})", x))], default=0) + 1
    while not taken.isdisjoint([sid := f"s{n:02d}", *forks.shot_names(sc, sid).values()]) or any(
            (L.dir / folder / sid).exists() for folder in ("scenes", "stills", "previs", "blockout", "refs")):
        n += 1
    taken |= {sid, *forks.shot_names(sc, sid).values()}
    return sid


def _fresh_job_id(L: Ledger, fid: str, jid: str, taken: set[str]) -> str:
    base = new = forks.job_name(fid, jid)
    n = 1
    while new in taken or (L.dir / "jobs" / new).exists():
        n += 1
        new = f"{base}_{n}"
    taken.add(new)
    return new


def _copy_job_json(L: Ledger, old: str, new: str, copied: dict[Path, Path], made: list[Path], marks: tuple | None = None) -> None:
    """A job.json written by hand goes along, its files named from the new folder and its prompt copied; one written from
    the ledger is written again (fp package --write)."""
    was, now_ = L.dir / "jobs" / old, L.dir / "jobs" / new
    try:
        text = (was / "job.json").read_bytes()
    except FileNotFoundError:
        return
    try:
        spec = json.loads(text)
    except ValueError:
        spec = None
    if not isinstance(spec, dict):  # it does not read: the copy is refused for what its parent is refused for
        now_.mkdir(parents=True, exist_ok=True)
        made.append(now_ / "job.json")
        files_.new(made[-1], text)
        return
    if spec.get("written_by") == load_targets().WRITTEN_BY:
        return

    def moved(rel):
        if not isinstance(rel, str) or not rel.strip():
            return rel
        f = files_.named(L.dir, rel, was).file
        try:
            return posix(os.path.relpath(copied.get(f, f), now_.resolve()))
        except ValueError:  # another drive
            return posix(copied.get(f, f))

    inputs = spec.get("inputs")
    if isinstance(inputs, dict):
        words = inputs.get("prompt_file") or "prompt.txt"
        if isinstance(words, str):
            _copy_text(L, {"path": posix(was / words)}, f"jobs/{new}", copied, made, marks)
        inputs["prompt_file"] = moved(words)
        for key in ("reference_images", "reference_videos", "reference_audios"):
            if isinstance(inputs.get(key), list):
                inputs[key] = [moved(x) for x in inputs[key]]
    now_.mkdir(parents=True, exist_ok=True)
    made.append(now_ / "job.json")
    files_.new(made[-1], files_.as_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n"))


def _copy_text(L: Ledger, entry: dict, folder: str, copied: dict[Path, Path], made: list[Path], marks: tuple | None = None) -> None:
    """The variant's own copy of a text version's file; the entry then names it. A file that is gone, one that holds a key, or a
    prompt outside the world (outside_prompt), is not copied and the entry keeps naming the parent's. copied: what this folder
    has already; made: every file written; marks: whose lines it has said now (said.renamed)."""
    f = abs_path(L, entry.get("path") or "").resolve()
    if not entry.get("path") or not f.is_file() or holds_a_key(f) or (
            folder.startswith("jobs/") and not in_world(L, entry["path"])):
        return
    if f not in copied:
        target = L.dir / folder / f.name
        n = 1
        while target.exists():
            n += 1
            target = L.dir / folder / f"{f.stem}_{n}{f.suffix}"
        target.parent.mkdir(parents=True, exist_ok=True)
        made.append(target)
        raw = f.read_bytes() if marks else b""
        new = said_.renamed(raw, *marks) if marks else raw
        if new != raw:
            files_.new(target, new)
        else:
            files_.copy_new(f, target)
        copied[f] = target.resolve()
    if marks and entry.get("sha1") == file_sha1(f):
        entry["sha1"], entry["bytes"] = facts(copied[f])[:2]
    entry["path"] = store_path(L, copied[f])


def drop_made(L: Ledger, made: list[Path]) -> None:
    """Take away the files of a copy that could not be saved, and the folders that were made for them."""
    for f in made:
        f.unlink(missing_ok=True)
        for d in (f.parent, f.parent.parent):
            if d != L.dir and d.is_dir() and not any(d.iterdir()):
                d.rmdir()


def _fork_film(L: Ledger, a, film: dict) -> int:
    """fp film fork: the film again as a variant (forks.py says what goes along). The files first, then one save; a fork that
    cannot be saved leaves no file behind."""
    if any(x is not None for x in (a.about, *(getattr(a, k) for k in FILM_FORMAT), a.budget, a.order, a.background, a.background_file)):
        raise refusal("A variant starts as its parent is; only its title is given. Change the rest on the variant.",
                      f"fp film {L.cli} fork {film['id']} --title T")
    data, films = L.data, L.data["films"]
    title = free_text(a.title if a.title is not None else f"{str(film.get('title'))[:180]} (variant)", "the title", 200)
    if not title:
        raise refusal("The variant needs a title.", f"fp film {L.cli} fork {film['id']} --title T")
    fid, seq = next_id(films, "f", data, "films_seq", 2)
    new = copy.deepcopy({k: v for k, v in film.items() if k not in ("budget_usd", "cuts", "cut", "cuts_seq", "created", "forked_from",
                                                                            arrivals.FIELD)})  # a standing upload is given per film
    new.update(id=fid, title=title, order=max((f.get("order", 0) for f in films), default=0) + 1,
               created=now(), forked_from={"film": film["id"], "title": film.get("title"), "films": [film["id"], *forks.line_of(film)]})
    order = max((sc.get("order", 0) for sc in data["scenes"]), default=0)
    scenes, sids, jids, history_jobs, taken = [], {}, {}, 0, _taken_ids(L)
    for i, sc in enumerate(film_scenes(data, film, parked=True), 1):
        sids[sc["id"]] = _fresh_scene_id(L, sc, taken)
        jobs = _current_jobs(data, sc)
        history_jobs += len(sc["jobs"]) - len(jobs)
        for jb in jobs:
            jids[jb["id"]] = _fresh_job_id(L, fid, jb["id"], taken)
        scenes.append({**forks.copy_scene(sc, sids[sc["id"]], fid, jobs, jids), "order": order + i})
    cuts.fork(film, new, [(sc["id"], sids[sc["id"]], forks.shot_names(sc, sids[sc["id"]])) for sc in film_scenes(data, film, parked=True)])
    forks.carry_on([jb for sc in scenes for jb in sc["jobs"]], jids)
    made: list[Path] = []
    marks = ((film["id"], fid), sids)
    said_.copied(new, sids)
    try:
        copied: dict[str, dict[Path, Path]] = {}  # by folder: a file two owners name is copied for each
        for entry, folder in forks.texts(new, fid, scenes):
            _copy_text(L, entry, folder, copied.setdefault(folder, {}), made, marks)
        for old, jid in jids.items():
            _copy_job_json(L, old, jid, copied.setdefault(f"jobs/{jid}", {}), made, marks)
        for x in library_of(data):  # a picture kept for a scene is kept for its copy too
            named = [sids[s] for s in links(x, "scenes") if s in sids]
            if named:
                x["scenes"] = [*x["scenes"], *named]
        films.append(new)
        data["scenes"] += scenes
        data["films_seq"] = seq
        L.save(f"film {fid} added as a variant of {film['id']}: {title} (" + (", ".join(
            f"{x} from {was}" for was, x in [*sids.items(), *jids.items()]) or "no scenes yet") + ")")
    except BaseException as e:
        drop_made(L, made)
        if isinstance(e, OSError):
            raise refusal("The variant's files could not be written, so no variant was made. The disk may be full, or a "
                          "file may be open in another program.")
        raise
    print(f"film {fid} added (order {new['order']}): {title}, a variant of {film['id']}")
    print(f"copied: {len(scenes)} scene(s), {len(jids)} take(s) as drafts, {len(made)} file(s)")
    if history_jobs:
        print(f"note: {history_jobs} take(s) that are history stay with {film['id']}")
    return 0


def _remove_film(L: Ledger, film: dict) -> int:
    """fp film remove: the film goes whole, with its scenes and all they hold, the flags and reports on them. No file is
    deleted and what its takes cost stays in the spend (removed_films), so fp revert brings all of it back."""
    fid, scenes = film["id"], film_scenes(L.data, film, parked=True)
    sids, jobs = {sc["id"] for sc in scenes}, [(sc, jb) for sc in scenes for jb in sc["jobs"]]
    held = no_film_run(L, film)
    its = lambda x: (item_path(L.data, x.get("item")) or [None, None])[:2] in held
    data = copy.deepcopy(L.data)
    data["films"] = [f for f in data["films"] if f["id"] != fid]
    data["scenes"] = [sc for sc in data["scenes"] if sc["id"] not in sids]
    data["films_seq"] = max(next_id(L.data["films"], "f", L.data, "films_seq", 2)[1] - 1, 0)
    n = {}
    for key in ("flags", "reports"):
        gone = {x["id"] for x in data.get(key) or [] if its(x)}
        n[key] = len(gone)
        if gone:
            data[key] = [x for x in data[key] if x["id"] not in gone]
    for x in library_of(data):
        if sids & set(links(x, "scenes")):
            x["scenes"] = [s for s in x["scenes"] if s not in sids]
    data.setdefault("removed_films", []).append({
        "id": fid, "title": film.get("title"), "date": now(),
        "ids": [x["id"] for sc in scenes for x in (sc, *sc["shots"], *sc["jobs"])],
        "jobs": cut.costs_of([jb for _, jb in jobs])})
    cuts.keep(data, L.data)
    there = ledger_problems(L, L.data)
    new = [said for key, said in ledger_problems(L, data).items() if key not in there]
    if new:
        raise refusal(f"Film {fid} cannot be removed as things stand: {new[0]}", " | ".join(new[1:6]) or None)
    waits = [r for r in off_ledger(L) if r["film"] == fid and r["state"] in ("asked", "sent", "here")]
    takes = sum(len(jb["takes"]) for _, jb in jobs)
    parts = [f"{k} {what}{'' if k == 1 else 's'}" for k, what in (
        (len(scenes), "scene"), (takes, "take"), (n["flags"], "flag"), (n["reports"], "report")) if k]
    L.data = data
    said = f"film {fid} removed" + (" with " + ", ".join(parts) if parts else "")
    shown = said.replace(" take", " version")  # the log keeps its word
    L.save(f"{said}: {film.get('title')}")
    print(shown)
    if parts:
        print("its files stay in their folders")
    if waits:
        print(f"notice: {len(waits)} paid {'request' if len(waits) == 1 else 'requests'} of it did not arrive in the ledger. "
              "To fetch what was paid for, undo the removal first.")
    return 0


FILM_FORMAT = {"aspect": "aspect", "fps": "fps", "length": "target_length_s", "bpm": "bpm", "meter": "meter"}  # flag: field
FORMAT_WORDS = {"aspect": "aspect ratio", "fps": "frames per second", "target_length_s": "target length", "bpm": "tempo", "meter": "metre"}


def cmd_film(a):
    """The world's films: each one script with its own idea, scenes, shots, takes and cut. An id is never reused."""
    L = Ledger(a.project).load()
    data = L.data
    films = data.setdefault("films", [])
    if a.op == "list":
        if a.fid:
            raise UserError(f"unexpected argument '{a.fid}'")
        facts_ = [film_facts(L, f["id"]) for f in films_in_order(data)]
        if a.json:
            print(json.dumps(facts_, indent=2, ensure_ascii=False))
            return 0
        if not facts_:
            print("no films")
        for f in facts_:
            print(film_line(L, find_film(data, f["id"])) + (f" - {f['about']}" if f["about"] else ""))
        return 0
    if a.json:
        raise refusal("The JSON form is for the list only.")
    background = text_or_file(L, a.background, a.background_file, "the background", BACKGROUND_MAX)

    form = {k: film_format.typed(k, x) for flag, k in FILM_FORMAT.items() if (x := getattr(a, flag)) is not None}

    def budget(text):
        if text.strip() == "":
            return None
        try:
            x = float(text)
        except ValueError:
            raise refusal(f"The budget '{text}' is not a dollar amount.")
        if not math.isfinite(x) or not 0.01 <= x <= 1e5:
            raise refusal("The budget is a dollar amount from 0.01 to 100000.")
        return num(round(x, 2))

    if a.review_arrivals is not None and (a.op != "set" or actor() != "director"):
        raise refusal("Review on arrival uploads what is added to a film to Google without asking again: only the director "
                      "turns it on or off, in the film's settings. A new film starts with it off.")
    if a.op == "add":
        if a.fid:
            raise UserError(f"unexpected argument '{a.fid}': add numbers the film itself")
        title = free_text(a.title or "", "the title", 200)
        if not title:
            raise refusal("A new film needs a title.", f"fp film {L.cli} add --title T")
        film = new_film(data, title, free_text(a.about or "", "the description", ABOUT_MAX), a.order)
        film_format.put(film, **form)
        fid = film["id"]
        if a.song is not None:
            raise refusal("Add the film first, then its song.", f"fp film {L.cli} set FID --song FILE")
        if background:
            film["background"] = background
        if a.budget is not None and budget(a.budget) is not None:
            film["budget_usd"] = budget(a.budget)
        L.save(f"film {fid} added: {title}")
        print(f"film {fid} added (order {film['order']}): {title}")
        return 0
    if not a.fid:
        raise refusal("Name the film.", f"fp film {L.cli} {a.op} FID")
    film = find_film(data, a.fid)
    if a.op == "fork":
        return _fork_film(L, a, film)
    if a.song is not None and a.op != "set":
        raise refusal("A film's song is set on the film.", f"fp film {L.cli} set {film['id']} --song FILE")
    if a.op == "remove":
        if any(x is not None for x in (a.title, a.about, *form, a.budget, a.order, background)):
            raise refusal("Removing a film takes no field.", f"fp film {L.cli} remove {film['id']}")
        return _remove_film(L, film)
    changed = []
    if a.title is not None:
        title = free_text(a.title, "the title", 200)
        if not title:
            raise refusal("The film's title is empty.")
        film["title"] = title
        changed.append(f"title \"{title}\"")
    if a.about is not None:
        film["about"] = free_text(a.about, "the description", ABOUT_MAX)
        changed.append("about")
    if background is not None:
        film["background"] = background
        changed.append(f"background ({len(background)} characters)")
    film_format.put(film, **form)
    changed += [f"{FORMAT_WORDS[k]} {x if x is not None else '-'}" for k, x in form.items()]
    if a.budget is not None:
        film["budget_usd"] = budget(a.budget)
        changed.append(f"budget {money(film['budget_usd']) if film['budget_usd'] is not None else '-'}")
    stays: list[str] = []
    if a.song is not None:
        if a.song.strip():
            was = film_format.song_file(film)
            film["song"] = film_format.with_song(film, film_song(L, film, a.song))
            changed.append(f"song \"{film['song']['label']}\"")
            stays = song_stays_said(*song_stays(L, film, was))
        elif film_format.song_file(film):
            film["song"] = film_format.with_song(film, None)
            changed.append("song - (the file stays)")
        else:
            raise refusal(f"Film {film['id']} has no song.")
    if a.song_gain is not None:
        if not film_format.song_file(film):
            raise refusal(f"Film {film['id']} has no song.")
        film["song"]["gain_db"] = num(audio_range("The volume", a.song_gain, *AUDIO_GAIN, "dB"))
        changed.append(f"song volume {film['song']['gain_db']:g} dB")
    sound = {"mute": None if a.song_mute is None else a.song_mute == "on", **{k: None if x is None else num(audio_range(what, x, *span, "s")) for k, what, x, span in (
        ("trim_end_s", "What is left out at its end", a.song_trim_end, AUDIO_IN), ("fade_in_s", "The fade in", a.song_fade_in, AUDIO_FADE),
        ("fade_out_s", "The fade out", a.song_fade_out, AUDIO_FADE))}}
    if any(x is not None for x in sound.values()):
        if not film_format.song_file(film):
            raise refusal(f"Film {film['id']} has no song.")
        mix.put(film["song"], **sound)
        changed.append(f"song{mix.said(film['song']).removeprefix(',') or ' heard whole'}")
    if a.order is not None:
        film["order"] = a.order
        changed.append(f"order {a.order}")
    was_go = film[arrivals.FIELD].get("go") if isinstance(film.get(arrivals.FIELD), dict) else None
    if a.review_arrivals == "off":
        film.pop(arrivals.FIELD, None)
        changed.append("review on arrival off")
    elif a.review_arrivals == "on":
        if reviews_arrivals(L, film) is None:  # on already: what waits since then still counts
            film[arrivals.FIELD] = {"on_since": now(), "go": arrivals.give(L.dir)}
            for e in [guises.picture(data, one, g["id"]) for _, _, one, g in guises.every(data)]:  # they go with a take: as they are now
                if e and not e.get("sha1") and picture_there(L, e.get("path")):
                    e["sha1"], e["bytes"], _ = facts(abs_path(L, e["path"]))
        else:
            was_go = None
        changed.append("review on arrival on: what the director adds from now on is uploaded to Google for Gemini's facts")
    if not changed:
        raise refusal(f"Nothing to change: give film {film['id']} at least one new value.",
                      "fields: --title, --about, --aspect, --fps, --length, --bpm, --meter, --budget, --song, --song-gain, --song-mute, --song-trim-end, --song-fade-in, --song-fade-out, --order, --background, --background-file, "
                      "--review-arrivals")
    L.save(f"film {film['id']} set: {', '.join(changed)}")
    if a.review_arrivals is not None:
        arrivals.take_back(L.dir, was_go)
    print(f"film {film['id']} set: {', '.join(changed)}")
    for line in stays:
        print(f"notice: {line}")
    return 0


def cmd_background(a):
    """The backstory and context kept on the world or, with --film, on that film: a read of one text a call."""
    L = Ledger(a.project).load()
    data = L.data
    if a.film:
        film = find_film(data, a.film)
        text = background_of(film)
        if a.json:
            print(json.dumps({"film": film["id"], "title": film.get("title"), "background": text}, indent=2,
                             ensure_ascii=False))
            return 0
        print(f'Background of film {film["id"]} "{film.get("title")}"')
        print(text or f"Film {film['id']} has no background.")
        return 0
    world = background_of(data)
    films = [{"id": f["id"], "title": f.get("title"), "characters": len(background_of(f))}
             for f in films_in_order(data) if background_of(f)]
    if a.json:
        print(json.dumps({"world": world, "films": films}, indent=2, ensure_ascii=False))
        return 0
    print("World background")
    print(world or "The world has no background.")
    for f in films:
        print(f'film {f["id"]} "{f["title"]}": {f["characters"]} characters -> fp background {L.cli} --film {f["id"]}')
    return 0


def cmd_film_check(a):
    """A film in short, and the readings its check takes; --scene: one of them, those scenes in full with their prompts, and what their reader
    is asked; --gaps: only what the desk tells by itself. A read: who reads it is another than who wrote the prompts."""
    import film_read  # it reads through fp, which is whole only now
    L = Ledger(a.project).load()
    film = film_read.film_of(L.data, a.film)
    with files_.for_show(L.dir):
        if a.gaps:
            rows = film_read.gaps(L, film)
            print("\n".join(f"{g['label']} [{g['item']}]: {g['says']}" for g in rows) or "every prompt says what its scene holds, and no two scenes clash")
        else:
            print(film_read.sheet(L, film, [x.strip() for x in (a.scene or "").split(",") if x.strip()]), end="")
    return 0


def cmd_ready(a):
    """What each shot still needs, and whether it can run: a read, it writes and blocks nothing."""
    L = Ledger(a.project).load()
    with files_.for_show(L.dir):
        r = readiness(L, a.film, a.scene, a.job)
    if a.json:
        print(json.dumps(r, indent=2, ensure_ascii=False))
        return 0

    def counts(c):
        return (f"{c['shots']} shot(s), {c['ready']} can run, "
                f"{c['missing']} missing, {c['cautions']} not locked")

    for f in r["films"]:
        print(f"film {f['id'] or '-'} \"{f['title']}\": {counts(f['counts'])}")
        for sc in f["scenes"]:
            print(f"  {sc['id']} {sc['name'] or ''} (track {sc['track']}): {counts(sc['counts'])}")
            for x in sc["needs"]:
                print(f"    scene needs {'have' if x['exists'] else 'MISSING'} {x['label']}: {x['note']}")
            for sh in sc["shots"]:
                e = sh["earliest"]
                print(f"    {sh['shot']} [take {sh['job'] or '-'}] {'can run' if sh['run']['ready'] else 'cannot run'}"
                      + (f" | earliest missing: {e['label']}" + (f" ({e['own_job']})" if e["own_job"] else "") if e else ""))
                for u in sh["run"]["unmet"]:
                    print(f"      stops   {u}")
                for u in sh["run"]["notices"]:
                    print(f"      notice  {u}")
                for x in sh["needs"]:
                    if x["optional"] and not x["exists"]:
                        print(f"      none    {x['label']} (optional)")
                        continue
                    print(f"      {'have   ' if x['exists'] else 'MISSING'} {x['label']}"
                          + (f" [{x['state']}]" if x["state"] else "") + (f": {x['note']}" if x["note"] else ""))
                    for n_ in x.get("notices") or []:
                        print(f"      notice: {n_}")
    return 0
