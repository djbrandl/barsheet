"""Takes as they are planned: their shots, model, references, clip and prompt segments."""
from __future__ import annotations

import argparse
import copy
import json
import random
import re
import sys
from pathlib import Path

from film_production.core import cut, cuts, film_format, h3 as h3_, idents, kinds, model, paid, rehearsals, shelf, tracks, versions
from film_production.ledger.films import free_id
from film_production.ledger.find import check_id, find_take, get_version, job_grade, motion, new_version, norm_v
from film_production.ledger.history import (
    _may_archive, check_chain, check_clip_change, check_h3, check_job_shots, check_role, check_sent_once, context_job, desk_event, filled_ref, panel_ref)
from film_production.ledger.lines import GUIDE_JOB
from film_production.ledger.looks import _taken_ids
from film_production.ledger.ready import prompt_text
from film_production.ledger.refs import library_add, ref_kind
from film_production.ledger.scenes import _prompt_held, check_hand, check_named, own, things
from film_production.ledger.shots import name_list
from film_production.ledger.state import _sha_now
from film_production.ledger.store import (
    Ledger, abs_path, casting, current, empty_slot, find_ref, find_scene, has_words, media_or_ref, need_file, next_vnum, no_model, route_target, slot, store_path,
    vnum)
from film_production.ledger.takes import ARCHIVED_FIRST, load_targets
from film_production.ledger.texts import _before, words_path
from film_production.ledger.words import GRADES, OWN, REF_ROLES, UserError, facts, num, posix, refusal, seconds, the_tool


def clip_blockout(L: Ledger, sc: dict, clip: Path) -> str:
    """The blockout version a job clip was cut from: its guide (jobs.json beside it, else the clip's name) matched
    against the scene's blockout versions (the guide file itself, or a registered folder that holds it)."""
    sl = slot("scene", sc, "blockout")
    if not sl["versions"]:
        raise refusal(f"Scene {sc['id']} has no blockout version; register the blockout first.",
                      f"fp art {L.cli} {sc['id']} blockout add GUIDE.mp4")
    guide = None
    try:
        jobs = json.loads((clip.parent / "jobs.json").read_text(encoding="utf-8"))
        if any(c.get("clip") == clip.name for c in jobs.get("clips", [])):
            guide = jobs.get("guide")
    except (OSError, ValueError, AttributeError):
        pass
    m = GUIDE_JOB.match(clip.name)
    guide = guide or (f"{m.group(1)}.mp4" if m else None)
    if guide:
        hits = []
        for x in sl["versions"]:
            p = abs_path(L, x["path"])
            if (p.is_file() and p.name.lower() == guide.lower()) or (p.is_dir() and (p / guide).is_file()):
                hits.append(x)
        if hits:
            return max(hits, key=lambda x: vnum(x["v"]))["v"]
        raise refusal(f"{clip.name} was cut from {guide}, which is not a registered blockout version of {sc['id']}; "
                      f"register it, or name the blockout version.", "--blockout vN")
    c = current(sl)
    if c:
        return c["v"]
    raise refusal(f"Which blockout {clip.name} came from is not recorded beside it; name the blockout version.",
                      "--blockout vN")


def clip_given(L: Ledger, sc: dict, a) -> tuple[Path, dict] | None:
    """The guide clip that --clip and --blockout name: (its file, what the ledger says of it); None: no --clip."""
    if not a.clip:
        if a.blockout:
            raise refusal("A blockout version names where a guide clip was cut from; give the clip too.")
        return None
    f = no_model(need_file(L, a.clip))
    v = norm_v(a.blockout) if a.blockout else clip_blockout(L, sc, f)
    get_version(slot("scene", sc, "blockout"), v)
    sha, size, _ = facts(f)
    return f, {"path": store_path(L, f), "blockout": v, "sha1": sha, "bytes": size}


JOB_USAGE = ("fp job <p> <sid> add <jid> ... | set <jid> ... | ref <jid> add <rNNN> --role R [--at SEC] [--pos k] | "
             "ref <jid> set <rNNN> [--role R] [--new-role R2] [--at SEC|\"\"] [--pos k] [--by rNNN] | "
             "ref <jid> remove <rNNN> [--role R] | ref <jid> clear | ref <jid> fill | grade <jid> draft|final | "
             "segment <jid> add --panel rNNN [--seed N] [--pos k] | segment <jid> set <k> [--panel rNNN] [--seed N] | "
             "segment <jid> again <k> [--from N] [--seed N] | segment <jid> remove <k> | segment <jid> clear | rehearse <jid> | archive <jid> | unarchive <jid>")
H3_SET_FLAGS = ("h3_mode", "h3_size", "h3_final", "continuity", "context_from", "frames_per_segment", "steps", "h3_seed", "h3_loras")
JOB_SET_FLAGS = ("name", "shots", "duration", "target", "route", "quality", "aspect", "sound", "video", "images", "audio", *H3_SET_FLAGS)


def job_shots(sc: dict, jid: str, value: str) -> list[str]:
    """--shots as typed."""
    shots = name_list(value)
    check_job_shots(sc, jid, shots)
    return shots


def no_h3(continuity: str) -> dict:
    """H3 settings with nothing set yet: the runner's defaults stand."""
    return {"mode": None, "width": None, "height": None, "final": False, "continuity": continuity, "context_from": None,
            "segments": None, "frames_per_segment": None, "steps": None}


def default_route(target: str) -> str:
    m = paid.PAID.get(target)
    return m.route if m else {"h3": "h3-local", OWN: OWN}.get(target, "fal-seedance")


def aimed_route(job: dict, target: str) -> str | None:
    """The route of a job aimed at another target: it follows the target when it was the old target's or there is none."""
    route = job.get("route")
    old = job.get("target") or route_target(route)
    return default_route(target) if not route or (old and old != target and route_target(route) == old) else route


SENT_WITH = ("quality", "aspect", "sound")  # a paid job's settings: each model keeps its own, as it keeps its prompt


def aim_at(job: dict, target: str) -> list[str]:
    """Aim a job at another model. The prompt in use and the settings of the one it leaves are kept under that model's name in
    `kept`, and what it had for this one comes back: a prompt is written for one model. What to log of it."""
    was = job.get("target") or route_target(job.get("route"))
    if was == target:
        return []
    sl, kept, made = slot("job", job, "prompt"), job.setdefault("kept", {}), job.get("made_by") or {}
    if was and (sl["current"] or any(k in job for k in SENT_WITH)):
        kept[was] = {"prompt": sl["current"], **{k: job[k] for k in SENT_WITH if k in job}, "made": {k: made[k] for k in SENT_WITH if k in made}}
    back = kept.pop(target, None) or {}
    model.mark(job, SENT_WITH, None)
    for k, who in (back.get("made") or {}).items():
        model.mark(job, [k], who)
    for k in SENT_WITH:
        job.pop(k, None)
        if k in back:
            job[k] = back[k]
    using = next((x for x in sl["versions"] if x.get("v") == sl["current"]), None)
    if was and using:
        using.setdefault("for", was)  # one from before a version said which model it was written for
    there = next((x for x in sl["versions"] if x.get("v") == back.get("prompt") and x.get("verdict") != "retired"), None)
    before, sl["current"] = sl["current"], there and there["v"]
    if not kept:
        del job["kept"]
    job["target"] = target
    own_run = target != "h3" and job.pop("rehearses", None)  # for a model that costs money it is a run like any other
    return ([OWN_RUN] if own_run else []) + (
        [f"prompt {sl['current'] or 'none yet'} (was {before})"] if before != sl["current"] else [])


OWN_RUN = "a run of its own, no rehearsal"  # as the log says it


def set_sent(L: Ledger, a, job: dict, how: str) -> list[str]:
    """--quality, --aspect, --sound of a paid job. What to log of them."""
    given = [k for k in SENT_WITH if getattr(a, k) is not None]
    if not given:
        return []
    can = load_targets().SETTINGS.get(job.get("target"))
    if can is None:
        raise refusal(f"The {given[0]} is a setting of a paid model only: {paid.names('and', lambda m: m.name)}.", how)
    for k in given:
        if k != "sound" and (v := getattr(a, k)) not in can[k]:
            raise refusal(f"The {k} of a {job['target']} take is one of {', '.join(can[k])}: {v}.")
        job[k] = a.sound == "on" if k == "sound" else getattr(a, k)
    own(L, job, given)
    return [f"{k} {getattr(a, k)}" for k in given]


H3_LORA = re.compile(r"[^\x00-\x1f:*?\"<>|]{1,300}\.safetensors", re.I)


def h3_lora_rows(text: str) -> list[dict]:
    """--h3-loras: [{"lora": its file under ComfyUI's models/loras, "strength": 1}] as JSON, in the order they are applied."""
    how = """--h3-loras '[{"lora": "h3/style/NAME.safetensors", "strength": 0.8}]'"""
    try:
        rows = [(x["lora"].replace("\\", "/"), x.get("strength", 1)) for x in json.loads(text)]
    except (ValueError, TypeError, KeyError, AttributeError):
        raise refusal("The LoRAs are a list of files, each with its strength.", how)
    for name, s in rows:
        if not H3_LORA.fullmatch(name) or ".." in name.split("/") or name.startswith("/"):
            raise refusal(f"{name} is not a LoRA file under ComfyUI's models/loras.", how)
        if isinstance(s, bool) or not isinstance(s, (int, float)) or not -10 <= s <= 10:
            raise refusal(f"The strength of {name} must be a number from -10 to 10.", how)
    if len({name.lower() for name, _ in rows}) < len(rows):
        raise refusal("A LoRA is in the list twice.", how)
    return [{"lora": name, "strength": num(s)} for name, s in rows]


def cmd_job(a):
    L = Ledger(a.project).load()
    sc = find_scene(L.data, a.sid)
    if a.from_version is not None and (a.op != "segment" or a.rest[:1] != ["again"]):
        raise refusal("--from names the version whose other parts are kept, and only a part that is made again has one.")
    if (a.panel is not None or a.seed is not None) and a.op != "segment":
        raise refusal("A panel and a seed belong to a chain segment, not to this change.",
                      f"fp job {L.cli} SID segment JID ...")
    if a.op == "add":
        if a.rest:
            raise UserError(f"unexpected argument '{a.rest[0]}'")
        return _add_job(L, a, sc)
    job = next((jb for jb in sc["jobs"] if jb["id"] == a.jid), None)
    if job is None:
        raise UserError(f"scene {sc['id']} has no take {a.jid}")
    if a.op in ("set", "copy", "remove", "rehearse", "archive", "unarchive"):
        if a.rest:
            raise UserError(f"unexpected argument '{a.rest[0]}'")
        if a.op in ("archive", "unarchive"):
            return _archive_job(L, sc, job, a.op == "archive")
        if a.op == "rehearse":
            return _rehearse_job(L, sc, job)
        if a.op == "set":
            return _set_job(L, a, sc, job)
        if a.op == "copy":
            return things.copy_job(the_tool(), L, sc, job, clip_given(L, sc, a))
        return things.remove_job(the_tool(), L, sc, job)
    if a.op == "ref":
        return _job_ref(L, a, sc, job)
    if a.op == "track":
        return _job_track(L, a, sc, job)
    if a.op == "segment":
        return _job_segment(L, a, sc, job)
    return _grade_job(L, a, sc, job)


def _archive_job(L: Ledger, sc: dict, job: dict, on: bool) -> int:
    """fp job archive | unarchive: put away, a job is asked for nothing, carries no shot and is not started; all of it stays."""
    jid, verb = job["id"], "archived" if on else "taken out of the archive"
    if bool(job.get("archived")) == on:
        print(f"take {jid} is {'archived' if on else 'not archived'} already")
        return 0
    if on:
        _may_archive(L, sc, job)
        job["archived"] = True
    else:
        del job["archived"]
    cuts.put_away(L.data, {jid})
    L.save(f"job {jid} {verb}")
    print(f"take {jid} {verb}")
    return 0


def _rehearse_job(L: Ledger, sc: dict, job: dict) -> int:
    """fp job rehearse: the local H3 runs that rehearse this one, made or brought up to its shots, length and pictures. Their prompt is
    written after, from their own brief. Nothing of the run changes, and nothing is started."""
    how = f"fp job {L.cli} {sc['id']} rehearse JID"
    if job.get("archived"):
        raise refusal(ARCHIVED_FIRST)
    if job.get("rehearses"):
        raise refusal(f"Take {job['id']} is a rehearsal itself.", how)
    if job.get("target") in ("h3", OWN):
        raise refusal(f"Take {job['id']} costs nothing as it is: start it, or add your video.")
    if not job.get("duration_s") or not job.get("shots"):
        raise refusal(f"Take {job['id']} has no {'length' if job.get('shots') else 'shots'} yet, so there is nothing to rehearse.")
    times = {s["id"]: cut.range_of(s) for s in sc["shots"]}
    timed = sorted((r[0], s, r[1] - r[0]) for s in job["shots"] if (r := times.get(s)))
    pieces = rehearsals.parts([(s, n) for _, s, n in timed] if len(timed) == len(job["shots"]) else [], float(job["duration_s"]), load_targets().H3_MAX_SINGLE_S)
    there, w_h = rehearsals.of(sc, job["id"]), rehearsals.size(film_format.of_scene(L.data, sc)["aspect"])
    ids, said = [jb["id"] for x in L.data["scenes"] for jb in x["jobs"]], []
    pieces = [(shots or list(job["shots"]), secs) for shots, secs in pieces]
    left, found = list(there), {}
    for close in (lambda jb, shots: set(jb["shots"]) == set(shots), lambda jb, shots: set(jb["shots"]) & set(shots)):
        for i, (shots, _) in enumerate(pieces):  # the part that films the same shots, else one that films some of them
            if i not in found and (jb := next((x for x in left if close(x, shots)), None)):
                found[i] = jb
                left.remove(jb)
    row, over, most = casting.seated(job), [], h3_.MODEL.most["image"]
    for i, (shots, secs) in enumerate(pieces):
        jb = found.get(i)
        refs, left_ = casting.rehearsed(the_tool(), L, sc, job, {**(jb or {}), "rehearses": job["id"], "target": "h3", "shots": shots}, most)
        over += [x for x in left_ if x not in over]
        new = {"shots": shots, "duration_s": num(round(secs, 3)), "refs": refs}
        casting.hear(the_tool(), L, sc, {**new, "target": "h3", "without": [*(job.get("without") or []), *((jb or {}).get("without") or [])]})
        if jb:
            if moved := [k for k, v in new.items() if jb.get(k) != v]:
                jb.update(copy.deepcopy(new))
                casting.reseat(jb, row)
                said.append(f"job {jb['id']} set: {', '.join({'duration_s': 'duration', 'refs': 'pictures and sounds'}.get(k, k) for k in moved)} as job {job['id']}")
            continue
        jid = free_id(L, ids, "j1", _taken_ids(L))
        ids.append(jid)
        sc["jobs"].append({"id": jid, "rehearses": job["id"], "route": default_route("h3"), "target": "h3", "grade": "draft", **new,
                           **({"without": list(job["without"])} if job.get("without") else {}),
                           "h3": {**no_h3("none"), "width": w_h[0], "height": w_h[1]}, "prompt": empty_slot(),
                           "inputs": {"video": None, "images": 0, "audio": 0}, "takes": []})
        casting.reseat(sc["jobs"][-1], row)
        said.append(f"job {jid} added, a rehearsal of {job['id']}")
    for extra in left:  # the run is shorter now: a part with a prompt or a take of its own stays to be looked at
        if not extra["takes"] and not has_words(extra) and not any(set(extra["shots"]) == set(shots) for shots, _ in pieces):
            sc["jobs"].remove(extra)
            said.append(f"job {extra['id']} taken out: {job['id']} has no such part now")
    if said:
        L.save("; ".join(said))
    print("; ".join(map(desk_event, said)) or f"the rehearsal of {job['id']} films what it films already")
    if over:
        print(f"notice: H3 takes {most} reference pictures, so the rehearsal does not send: {', '.join(over)}.")
    return 0


def _add_job(L: Ledger, a, sc: dict):
    """fp job add: an upsert. A new job is a draft unless --grade final."""
    check_id(L.data, a.jid, "job", sc)
    job = next((jb for jb in sc["jobs"] if jb["id"] == a.jid), None)
    if job is not None and a.grade and a.grade != job_grade(job):
        raise refusal(f"Take {a.jid} is {job_grade(job)}; its grade is changed on its own.",
                      f"fp job {L.cli} {sc['id']} grade {a.jid} {a.grade}")
    grade = a.grade or (job_grade(job) if job else "draft")
    target = a.target or (job or {}).get("target") or route_target(a.route) or "seedance"
    shots = job_shots(sc, a.jid, a.shots) if a.shots is not None else (job or {}).get("shots") or []
    if a.duration is None and job is None:
        raise refusal(f"A new take needs its length in seconds.", f"fp job {L.cli} {sc['id']} add {a.jid} --duration S")
    if a.duration is not None and a.duration <= 0:
        raise refusal("The take's length must be above 0 s.")
    duration = num(a.duration) if a.duration is not None else job["duration_s"]
    route = a.route or (job or {}).get("route") or default_route(target)
    for name in ("images", "audio"):
        if getattr(a, name) is not None and getattr(a, name) < 0:
            raise refusal(f"The number of {name} inputs cannot be below 0.")
    if a.role or a.new_role or a.at is not None or a.pos is not None or a.panel or a.seed is not None:
        raise refusal("A role, time or position belongs to a reference, and a panel or seed to a chain segment; none "
                      "of them to adding a take.")
    if any(getattr(a, k) is not None for k in H3_SET_FLAGS):
        raise refusal("The H3 settings are changed on an existing take, not when it is added.",
                      f"fp job {L.cli} {sc['id']} set {a.jid} --h3-mode M ...")
    _, clip = clip_given(L, sc, a) or (None, None)
    if clip and job is not None and (job.get("clip") or {}).get("sha1") != clip["sha1"]:
        check_clip_change(job, f"fp job {L.cli} {sc['id']} add NEW_JID --clip ...")
    created = job is None
    if a.pictures is not None and not created:
        raise refusal(f"Take {a.jid} is there already; its references are changed one at a time.",
                      f"fp job {L.cli} {sc['id']} ref {a.jid} add rNNN --role R")
    notices = []
    if created:
        job = {"id": a.jid, "shots": [], "route": None, "duration_s": None, "target": target, "grade": grade,
               "refs": [], "h3": None, "prompt": empty_slot(),
               "inputs": {"video": None, "images": 0, "audio": 0}, "takes": []}
        sc["jobs"].append(job)
        job["shots"] = shots
        job["refs"], notices = first_refs(L, sc, job, a.pictures)
        if a.pictures is not None:  # what was left unticked is not put back
            job["without"] = [casting.key(*x) for x in casting.unsent(the_tool(), L, sc, job)]
            if not job["without"]:
                del job["without"]
    # an upsert's changed target or length is logged as a set, so the send facts can say it changed
    moved = [] if created else ([f"target {target}"] if target != job.get("target") else []) + \
        ([f"duration {num(duration)} s"] if duration != job.get("duration_s") else [])
    if not created:
        moved += aim_at(job, target)
    job.update({"shots": shots, "route": route, "duration_s": duration, "target": target})
    if not created:
        casting.aimed(the_tool(), L, sc, job)
    if a.name is not None:
        job["name"] = a.name.strip() or None
        own(L, job, ["name"])
    set_sent(L, a, job, f"fp job {L.cli} {sc['id']} set {a.jid} --target {'|'.join(paid.PAID)}")
    inputs = job.setdefault("inputs", {})
    if clip:
        things.follow_no_more(the_tool(), L, job)  # a take has one guide
        job["clip"] = clip
        inputs["video"] = clip["path"]  # the job clip is the guide video the runner sends; --video overrides
    if a.video:
        inputs["video"] = media_or_ref(L, a.video)
    for name in ("images", "audio"):
        if getattr(a, name) is not None:
            inputs[name] = getattr(a, name)
    tail = f", clip {clip['path']} from blockout {clip['blockout']}" if clip else ""
    L.save(f"job {a.jid} " + ("added" if created else "updated") + f" ({grade}, {target}): {','.join(shots)} "
           f"{route} {num(duration)} s{tail}" + (f"; set: {'; '.join(moved)}" if moved else ""))
    print(f"take {a.jid} " + ("added" if created else "updated") + f" ({grade}, {target})" + tail
          + (f", sends {', '.join(r['ref'] for r in job['refs'])}" if created and job["refs"] else ""))
    for x in notices:
        print(f"notice: {x}")
    return 0


def picture_limit(sc: dict, target: str, reg=None) -> int | None:
    """How many reference pictures a new job of the scene can send; None: it is no model of ours. reg: targets.py, loaded."""
    if target == "h3":  # a chained take sends its segments' panels and nothing else
        return 0 if motion(sc)["mode"] == "chain" else h3_.MODEL.most["image"]
    return (reg or load_targets()).PICTURES_MAX.get(target)


def first_refs(L: Ledger, sc: dict, job: dict, given: str | None) -> tuple[list[dict], list[str]]:
    """What a new job sends: (its refs, notices). The sheets, then the plates, of its shots' cast and places, then the
    example pictures of the style in use and, where its model takes them, the frames of its shots; or, of the cast and places, those that are given ([{"cast": NAME}, {"location": NAME}] as JSON), as many as its model takes."""
    me, target = the_tool(), job["target"]
    there = [*casting.subjects(me, L, sc, job["shots"], job), *casting.heard(me, L, sc, job)]
    if given is not None:
        try:
            want = [next(iter(x.items())) for x in json.loads(given)]
        except (ValueError, TypeError, AttributeError, StopIteration):
            raise refusal("The pictures are a list of cast members and places.", """--pictures '[{"cast": "NAME"}]'""")
        odd = [x for x in want if x not in there]
        if odd:
            raise refusal(f"{odd[0][1]} has no picture in the shots of this take. Look again.")
        there = [x for x in there if x in want or x[0] in ("style", "frame", "line")]
    limit, refs = picture_limit(sc, target), []
    _, left = casting.add(me, L, sc, target, refs, there)
    return refs, [f"The model takes {limit or 'no'} reference picture{'' if limit == 1 else 's'} for this take, so these are "
                  f"not sent: {', '.join(left)}."] if left else []


def _set_job(L: Ledger, a, sc: dict, job: dict):
    """fp job set: only the flags given change; h3 settings need target h3 and start the job's h3 block."""
    if a.clip or a.blockout or a.grade or a.role or a.new_role or a.at is not None or a.pos is not None:
        raise refusal("That is not a take's setting: a new clip is a new take, and the grade is changed on its own.",
                      "fields: " + ", ".join("--" + k.replace("_", "-") for k in JOB_SET_FLAGS))
    if all(getattr(a, k) is None for k in JOB_SET_FLAGS):
        raise refusal(f"Nothing to change: give take {job['id']} at least one new value.",
                      "fields: " + ", ".join("--" + k.replace("_", "-") for k in JOB_SET_FLAGS))
    check_hand(L, a, job, f"take {job['id']}", [k for k, given in (("name", a.name), ("target", a.target), ("duration_s", a.duration)) if given is not None]
               + [k for k in (*SENT_WITH, *H3_SET_FLAGS) if getattr(a, k) is not None])
    changed = []
    if a.name is not None:
        job["name"] = a.name.strip() or None
        own(L, job, ["name"])
        changed.append(f"name {job['name'] or '-'}")
    if a.shots is not None:
        job["shots"] = job_shots(sc, job["id"], a.shots)
        changed.append(f"shots {','.join(job['shots']) or '-'}")
        if came := casting.attach(the_tool(), L, sc, job):
            changed.append(f"it sends {', '.join(came)} too")
    if a.duration is not None:
        if a.duration <= 0:
            raise refusal("The take's length must be above 0 s.")
        job["duration_s"] = num(a.duration)
        changed.append(f"duration {num(a.duration)} s")
    if a.target is not None:
        new = aimed_route(job, a.target)
        changed += [f"target {a.target}", *aim_at(job, a.target)]
        if came := casting.aimed(the_tool(), L, sc, job):
            changed.append(f"it sends {', '.join(came)} too")
        # the route follows the target when it was the old target's; an h3 block stays (kept for a switch back,
        # ignored by the seedance compile, which reads no h3 settings)
        if a.route is None and job.get("route") != new:
            changed.append(f"route {new} (was {job.get('route') or 'not set'}: the {a.target} default)")
            job["route"] = new
    if a.route is not None:
        if not a.route.strip():
            raise refusal("The route is empty.")
        job["route"] = a.route.strip()
        changed.append(f"route {job['route']}")
    changed += set_sent(L, a, job, f"fp job {L.cli} SID set {job['id']} --target {'|'.join(paid.PAID)}")
    inputs = job.setdefault("inputs", {})
    if a.video is not None:
        inputs["video"] = media_or_ref(L, a.video) if a.video else None
        changed.append(f"video {inputs['video'] or '-'}")
    for name in ("images", "audio"):
        if getattr(a, name) is not None:
            if getattr(a, name) < 0:
                raise refusal(f"The number of {name} inputs cannot be below 0.")
            inputs[name] = getattr(a, name)
            changed.append(f"{name} {inputs[name]}")
    h3_flags = [k for k in H3_SET_FLAGS if getattr(a, k) is not None]
    if h3_flags:
        check_h3(job, f"fp job {L.cli} SID set {job['id']} --target h3")
        h3 = job.get("h3")
        if h3 is None:
            h3 = no_h3(motion(sc)["mode"])
        if a.h3_mode is not None:
            h3["mode"] = a.h3_mode or None  # "" clears it: the mode is told from the job's pictures
        if a.h3_size is not None:
            m = re.fullmatch(r"(\d+)[xX](\d+)", a.h3_size.strip())
            if not m or not all(0 < int(x) <= 8192 for x in m.groups()):
                raise refusal(f"The H3 size '{a.h3_size}' is not width x height in pixels, such as 1280x720.")
            h3["width"], h3["height"] = int(m.group(1)), int(m.group(2))
        if a.h3_final is not None:
            h3["final"] = a.h3_final == "on"
        if a.continuity is not None:
            h3["continuity"] = a.continuity
        if a.context_from is not None:
            h3["context_from"] = context_ref(L, a.context_from)
            if a.continuity is None and h3.get("continuity") != "chain":  # to choose a version is to continue from it, and nothing is not to
                h3["continuity"] = "context" if h3["context_from"] else "none"
        for key in ("frames_per_segment", "steps"):
            value = getattr(a, key)
            if value is not None:
                if value != "" and value < 1:
                    raise refusal(f"The {key.replace('_', ' ')} must be 1 or more.")
                h3[key] = None if value == "" else value
        if a.h3_seed is not None:
            if a.h3_seed == "":
                h3.pop("seed", None)
            elif not a.h3_seed.isascii() or not a.h3_seed.isdigit() or int(a.h3_seed) >= 2 ** 48:
                raise refusal(f"The seed '{a.h3_seed}' is not a whole number from 0 up.")
            else:
                h3["seed"] = int(a.h3_seed)
        if a.h3_loras is not None:
            h3["loras"] = h3_lora_rows(a.h3_loras)
            if not h3["loras"]:
                del h3["loras"]
        job["h3"] = h3
        own(L, job, h3_flags)
        changed.append("h3 " + ", ".join(f"{k} {h3.get(k)}" for k in ("mode", "width", "height", "final", "continuity",
                                                                        "context_from", "frames_per_segment", "steps"))
                       + (f", seed {h3['seed']}" if "seed" in h3 else "")
                       + (f", LoRAs {', '.join(x['lora'] for x in h3['loras'])}" if h3.get("loras") else ""))
    L.save(f"job {job['id']} set: " + "; ".join(changed))
    print(f"take {job['id']} set: " + "; ".join("a take of its own, no rehearsal" if x == OWN_RUN else x for x in changed))
    return 0


def context_ref(L: Ledger, value: str) -> str | None:
    """--context-from <jid>/<take n> (or none): the job must exist; a take not yet made is warned about."""
    if value.strip().lower() == "none":
        return None
    m = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9_.-]*)/(\d+)", value.strip())
    if not m:
        raise refusal(f"'{value}' is not a take and version number to carry on from, such as j1/2, or none.")
    src = context_job(L.data, m.group(1))
    if not cut.take_of(src, int(m.group(2))):
        print(f"warning: take {m.group(1)} has no version {m.group(2)} yet", file=sys.stderr)
    return f"{m.group(1)}/{int(m.group(2))}"


def ref_at(text: str | None) -> float | None:
    """--at as typed: None when not given, "" for clear (set only), else seconds >= 0."""
    if text is None or text.strip() == "":
        return text if text is None else ""
    try:
        return seconds(text)
    except argparse.ArgumentTypeError as e:
        raise refusal(f"The anchor time '{text}' is not a number of seconds from 0 up.")


def _job_track(L: Ledger, a, sc: dict, job: dict) -> int:
    """fp job track <jid> FILE --track KIND --of rNNN --start S --duration N [--who NAME]: the take follows a stretch of a clip, sent as it is or as a track of it (core/tracks.py).
    The file is a library video that knows its clip, and the one guide the take has; its prompt says what it is. A take with a prompt or versions made for a
    blockout stays as it is, and a copy of it follows the clip."""
    how = f"fp job {L.cli} {sc['id']} track {job['id']} FILE --track {'|'.join(kinds.TRACKS)} --of rNNN --start S --duration N [--who NAME]"
    if len(a.rest) != 1 or a.track is None or a.of is None or a.start is None or a.duration is None or a.start < 0 or a.duration <= 0:
        raise refusal("Name the video, what it is, the clip it is made of, and where its stretch begins and how long it is.", how)
    m = paid.PAID.get(job.get("target"))
    if m is None or not m.most.get("video"):
        raise refusal(f"The model of take {job['id']} follows no video. Choose {' or '.join(x.name for x in paid.PAID.values() if x.most.get('video'))} for it first.")
    lo, hi = m.limits.clip_s
    if not lo <= a.duration <= hi:
        raise refusal(f"{m.name} follows a video of {num(lo)} to {num(hi)} seconds.")
    if m.guide_is_length and not (float(a.duration).is_integer() and int(a.duration) in m.durations):
        raise refusal(f"{m.name} makes a take as long as the video it follows, in whole seconds from {m.durations[0]} to {m.durations[-1]}.")
    if find_ref(L.data, a.of).get("kind") != "video":
        raise refusal(f"Library {a.of} is not a video.")
    if a.who:
        check_named(L.data, "cast", [a.who])
    f = need_file(L, a.rest[0])
    if ref_kind(f) != "video":
        raise refusal(f"{f.name} is not a video.")
    text, _ = prompt_text(L, job)
    old, track = _before(L, job, "prompt"), {"kind": a.track, "of": a.of, "start": num(a.start), "seconds": num(a.duration)}

    def follow(jb: dict) -> tuple[str, list]:
        me, lib = the_tool(), L.data["library"]
        entry = next((e for e in lib if shelf.path(e) == store_path(L, f)), None)
        if entry is None:
            entry = library_add(L, f)
            entry["about"] = (said := tracks.said(track))[0].upper() + said[1:]
        entry["track"] = track
        blocks = jb.pop("clip", None) or (jb.get("inputs") or {}).get("video")
        jb["inputs"] = {**(jb.get("inputs") or {}), "video": None}
        at = things.follow_no_more(me, L, jb)
        if at is None and blocks:  # the blockout went before the other videos
            at = next((i for i, r in enumerate(jb.get("refs") or []) if r.get("role") == "guide"), None)
        item = {"ref": entry["id"], "role": "guide", "at_s": None, **({"who": a.who} if a.who else {})}
        casting.put_in(me, L, sc, jb, item)
        if at is not None:  # in the place of the one before it, so that every other video keeps the number its prompt says
            row, jb["refs"] = casting.seated(jb), [r for r in jb["refs"] if r is not item]
            jb["refs"].insert(at, item)
            casting.reseat(jb, row)
        did = [f"job {jb['id']} follows the {tracks.said(track)} ({entry['id']})" + (f", as {a.who}" if a.who else "")]
        if m.guide_is_length and jb.get("duration_s") != track["seconds"]:
            jb["duration_s"] = track["seconds"]
            own(L, jb, ["duration_s"])
            did.append(f"{track['seconds']} s long")
        if text is None:
            return ", ".join(did), []
        words = model.World(me, L).job(jb["id"]).follows(entry)
        new, too = tracks.put(text, words["said"], m, words["n"])
        if too:
            print(f"notice: the prompt says something of {m.file_name('video', words['n'])} in another place too. Read it once more.")
        if not m.follows_clip:
            print(f"notice: no clip or track was tried with {m.name} yet, and the other sections of its prompt still speak of what was sent before. {m.name}'s prompt is best built again.")
        if new == text:
            return ", ".join(did), []
        raw, sl = _prompt_held(L, jb, new.encode("utf-8"), old), slot("job", jb, "prompt")
        n = next_vnum(sl)
        while (at := L.dir.resolve() / words_path("prompt", n, jb["id"])).exists():
            n += 1
        v = new_version(L, sl, at, raw=raw)
        v["brief"] = model.World(me, L).job(jb["id"]).to_brief(idents.said_in(raw)).marks()
        v["for"] = jb.get("target")
        return ", ".join([*did, f"prompt {v['v']} says so"]), [(v["path"], raw)]

    if ((job.get("clip") or {}).get("path") or (job.get("inputs") or {}).get("video")) and (job["takes"] or (job.get("prompt") or {}).get("versions")):
        return things.copy_job(the_tool(), L, sc, job, change=follow)
    did, writes = follow(job)
    L.save(did, writes=writes)
    print(desk_event(did))
    return 0


def _job_ref(L: Ledger, a, sc: dict, job: dict):
    """fp job ref <jid> add <rNNN> --role R [--at SEC] [--pos k] | set <rNNN> [--role R] [--new-role R2] [--at SEC|""]
    [--pos k] [--by rMMM: that one in its place] | remove <rNNN> [--role R] | clear | fill: the library entries the job sends, in order (fill: those of its
    shots' cast, places and style, and their frames where its model takes them, that it does not send yet). An entry is one
    reference in one role; a reference may be sent in several roles."""
    jid = job["id"]
    refs = job.setdefault("refs", [])
    sub, row = a.rest[0] if a.rest else None, casting.seated(job)
    me = the_tool()
    if sub == "fill" and len(a.rest) == 1:
        casting.write_down(me, L, sc)
        came = casting.attach(me, L, sc, job)
        if not came:
            print(f"take {jid} sends every picture and recording of its shots already"
                  + (f", but for those left out by hand: {', '.join(job['without'])}" if job.get("without") else ""))
            return 0
        L.save(f"job {jid} sends {', '.join(came)} too")
        print(f"take {jid} sends {', '.join(came)} too: name each in the prompt")
        return 0
    if sub == "clear" and len(a.rest) == 1:
        n, was = len(refs), list(refs)
        job["refs"] = []
        job.pop("seats", None)
        casting.left_out(me, L, sc, job, was)
        L.save(f"job {jid} refs cleared ({n})")
        print(f"take {jid} refs cleared ({n})")
        return 0
    if sub not in ("add", "set", "remove") or len(a.rest) != 2:
        raise refusal("Say which change to the take this is.", JOB_USAGE)
    rid = a.rest[1]
    at = ref_at(a.at)
    if a.role is not None and a.role not in REF_ROLES:
        raise refusal(f"The role is one of {', '.join(REF_ROLES)}.")
    if a.new_role is not None and (sub != "set" or a.new_role not in REF_ROLES):
        raise refusal("A new role applies when a reference is changed." if sub != "set" else
                      f"The new role is one of {', '.join(REF_ROLES)}.")

    def the_entry():
        mine = [r for r in refs if r.get("ref") == rid]
        if not mine:
            raise UserError(f"take {jid} does not send {rid}")
        if a.role is not None:
            hit = next((r for r in mine if r.get("role") == a.role), None)
            if hit is None:
                raise UserError(f"take {jid} sends {rid} as {', '.join(r['role'] for r in mine)}, not as {a.role}")
            return hit
        if len(mine) > 1:
            raise refusal(f"Take {jid} sends {rid} as {', '.join(r['role'] for r in mine)}: say which role.")
        return mine[0]

    if sub == "remove":
        if at is not None or a.pos is not None:
            raise refusal("Removing a reference takes no time or position.", f"fp job {L.cli} {sc['id']} ref {jid} remove rNNN [--role R]")
        if a.role is None:
            if not any(r.get("ref") == rid for r in refs):
                raise UserError(f"take {jid} does not send {rid}")
            off = [r for r in refs if r.get("ref") == rid]
            done = f"job {jid} ref {rid} removed"
        else:
            off = [the_entry()]
            done = f"job {jid} ref {rid} as {a.role} removed"
        job["refs"] = [r for r in refs if all(r is not x for x in off)]
        casting.reseat(job, row)
        casting.left_out(me, L, sc, job, off)
        L.save(done)
        print(desk_event(done))
        return 0
    if sub == "set":
        if a.new_role is None and at is None and a.pos is None and a.by is None:
            raise refusal(f"Nothing to change: give reference {rid} a new role, time or position, or another entry in its place.")
        hit = the_entry()
        if a.by is not None:  # another file in the same place: its number in the prompt stays
            if a.new_role is not None or at is not None or a.pos is not None:
                raise refusal("Another entry takes the place, the role and the time of the one before it: change those by themselves.")
            entry = filled_ref(L.data, a.by, f"fp ref {L.cli} fill {a.by} FILE")
            if entry.get("kind") != find_ref(L.data, rid).get("kind"):
                raise refusal(f"Library {a.by} is not the same kind of file as {rid}.")
            check_sent_once(jid, [r for r in refs if r is not hit], a.by, hit["role"])
            was = dict(hit)
            hit["ref"] = a.by
            casting.left_out(me, L, sc, job, [was])
            done = f"job {jid} ref {rid} replaced by {a.by}, position {refs.index(hit) + 1} of {len(refs)}"
            L.save(done)
            print(desk_event(done))
            return 0
        role = a.new_role or hit["role"]
        at_s = hit.get("at_s") if at is None else (None if at == "" else at)
        cleared = role != "anchor" and at is None and at_s is not None  # leaving anchor drops its time
        if cleared:
            at_s = None
        check_role(job, role, at_s)
        check_sent_once(jid, [r for r in refs if r is not hit], rid, role)
        pos = refs.index(hit) + 1 if a.pos is None else a.pos
        if not 1 <= pos <= len(refs):
            raise refusal(f"The position is 1 to {len(refs)}.")
        was = hit["role"]
        hit.update({"role": role, "at_s": num(at_s) if at_s is not None else None})
        refs.remove(hit)
        refs.insert(pos - 1, hit)
        casting.reseat(job, row)
        casting.left_out(me, L, sc, job)  # in another role it can show what was left out
        done = (f"job {jid} ref {rid} set: {role}" + (f" (was {was})" if role != was else "")
                + (f" at {num(at_s)} s" if at_s is not None else "") + (", time cleared" if cleared else "")
                + f", position {pos} of {len(refs)}")
        L.save(done)
        print(desk_event(done))
        return 0
    entry = filled_ref(L.data, rid, f"fp ref {L.cli} fill {rid} FILE")
    if a.role not in REF_ROLES:
        raise refusal(f"The role is one of {', '.join(REF_ROLES)}.")
    if at == "":
        raise refusal("An anchor reference needs its time in seconds.")
    check_role(job, a.role, at)
    check_sent_once(jid, refs, rid, a.role)
    item = {"ref": rid, "role": a.role, "at_s": num(at) if at is not None else None}
    pos = len(refs) + 1 if a.pos is None else a.pos
    if not 1 <= pos <= len(refs) + 1:
        raise refusal(f"The position is 1 to {len(refs) + 1}.")
    if a.pos is None:
        pos = casting.put_in(me, L, sc, job, item)
        refs = job["refs"]
    else:
        refs.insert(pos - 1, item)
        casting.reseat(job, row)
    casting.left_out(me, L, sc, job)
    done = (f"job {jid} ref {rid} ({entry.get('kind')}) added as {a.role}"
            + (f" at {num(at)} s" if at is not None else "") + f", position {pos} of {len(refs)}")
    L.save(done)
    print(desk_event(done))
    return 0


CHAIN_FRAMES = 209  # frames per segment
CHAIN_STEPS = 20


def _job_segment(L: Ledger, a, sc: dict, job: dict):
    """fp job segment <jid> add --panel rNNN [--seed N] [--pos k] | set <k> [--panel] [--seed] | remove <k> | clear:
    the panels of a chained H3 job (one continuous take), in order. The first segment
    sets frames_per_segment and steps to the runner's defaults when they are unset.
    again <k> [--from N] [--seed N]: part k gets a new seed, to be made again from version N's other parts (part_again)."""
    jid = job["id"]
    if job.get("target") != "h3":
        raise refusal(f"Take {jid} is not an H3 take, and a chain is one.",
                      f"fp job {L.cli} {sc['id']} set {jid} --target h3 --continuity chain")
    h3 = job.get("h3") or no_h3("chain")  # a segment is a part of a chain
    segs = list(h3.get("segments") or [])
    sub = a.rest[0] if a.rest else None
    if sub == "clear" and len(a.rest) == 1:
        h3["segments"] = None
        L.save(f"job {jid} segments cleared ({len(segs)})")
        print(f"take {jid} segments cleared ({len(segs)})")
        return 0
    if sub == "add" and len(a.rest) == 1:
        if not a.panel:
            raise refusal("A new segment needs its panel picture from the library.")
        check_chain([*segs, None])
        pos = len(segs) + 1 if a.pos is None else a.pos
        if not 1 <= pos <= len(segs) + 1:
            raise refusal(f"The position is 1 to {len(segs) + 1}.")
        seg = {"panel": panel_ref(L, a.panel), "seed": a.seed}
        segs.insert(pos - 1, seg)
        what = f"added at {pos}"
    elif sub == "again" and len(a.rest) == 2:
        if a.panel is not None:
            raise refusal("A part is made again on the panel it has.")
        k = int(a.rest[1]) if a.rest[1].isdigit() else 0
        t = part_again(L, sc, job, k, a.from_version)
        was = segs[k - 1]["seed"]
        used = {s[k - 1].get("seed") for v in cut.videos(job) if len(s := (v.get("made_with") or {}).get("segments") or []) >= k}  # by any version
        if a.seed is not None and a.seed in used:
            raise refusal(f"Part {k} was made with the seed {a.seed}: type another, or none for a random one.")
        if a.seed is None:  # one that was set since and that no version was made with is the new one already
            a.seed = was if was is not None and was not in used else next(x for x in iter(lambda: random.randrange(2 ** 48), None) if x not in used)
        segs[k - 1] = {**segs[k - 1], "seed": a.seed}
        what = f"{k} to be made again from version {t['n']}"
        print(f"run it: python scripts/film_production/h3_run.py {posix(L.dir / 'jobs' / jid)} --part {k} --from {t['n']} --go "
              f"(the package first: fp package {L.cli} {jid} --write)")
        if a.seed == was:
            print(f"take {jid} segment {what}: its seed {was} is new already")
            return 0
    elif sub in ("set", "remove") and len(a.rest) == 2:
        k = a.rest[1]
        if not k.isdigit() or not 1 <= int(k) <= len(segs):
            raise UserError(f"no segment {k} (take {jid} has {len(segs)})")
        k = int(k)
        if sub == "remove":
            segs.pop(k - 1)
            what = f"{k} removed"
        else:
            if a.panel is None and a.seed is None:
                raise refusal(f"Nothing to change: give segment {k} a new panel or seed.")
            if a.panel is not None:
                segs[k - 1]["panel"] = panel_ref(L, a.panel)
            if a.seed is not None:
                segs[k - 1]["seed"] = a.seed
            what = f"{k} set"
    else:
        raise refusal("Say which change to the take this is.", JOB_USAGE)
    if a.seed is not None and a.seed < 0:
        raise refusal("The seed cannot be below 0.")
    h3["segments"] = segs or None
    job["h3"] = h3
    if segs:
        h3["frames_per_segment"] = h3.get("frames_per_segment") or CHAIN_FRAMES
        h3["steps"] = h3.get("steps") or CHAIN_STEPS
    if h3.get("continuity") != "chain":
        print(f"warning: take {jid} continuity is {h3.get('continuity')}; segments are run as a chain "
              f"(fp job {L.cli} {sc['id']} set {jid} --continuity chain)", file=sys.stderr)
    done = (f"job {jid} segment {what}: " + ", ".join(f"{i}. {s['panel']}" + (f" seed {s['seed']}" if s.get("seed")
                                                                            is not None else "")
                                                       for i, s in enumerate(segs, 1)) if segs else
            f"job {jid} segment {what}: none left")
    L.save(done)
    print(desk_event(done))
    return 0


def part_changes(L: Ledger, sc: dict, job: dict, t: dict, k: int) -> list[str]:
    """What of a chained job, but for part k's seed, is not what version t was made with, in words."""
    mw, segs = t.get("made_with") or {}, (job.get("h3") or {}).get("segments") or []
    then = mw.get("segments") or []
    if not then:
        return ["what it was made with is not known"]
    if len(then) != len(segs):
        return ["how many parts it has"]
    out = [f"the {what} of part {i}" for i, (x, y) in enumerate(zip(then, segs), 1) for what in ("panel", "seed")
           if x.get(what) != y.get(what) and (what, i) != ("seed", k)]
    lib = {e.get("id"): shelf.flat(e) for e in L.data.get("library") or []}
    out += [f"the picture of part {i}'s panel" for i, x in enumerate(then, 1)
            if (p := (lib.get(x.get("panel")) or {}).get("path")) and x.get("sha1") and _sha_now(abs_path(L, p))[0] != x["sha1"]]
    return [*out, *(x for x in versions.changed(the_tool(), L, sc, job, t) if x != versions.PARTS)]  # those are named above


def part_again(L: Ledger, sc: dict, job: dict, k: int, n: int | None = None, whole: bool = True) -> dict:
    """The version whose other parts are kept when part k of a chained job is made again: version n, else the newest that has kept parts and
    was made with the job as it is now, else as it is but for part k's seed. UserError: it cannot be made again, and why.
    whole: the parts' files are read too."""
    render, h3 = load_targets().h3_render, job.get("h3") or {}
    segs = h3.get("segments") or []
    if job.get("target") != "h3" or (h3.get("continuity") or motion(sc)["mode"]) != "chain":
        raise UserError(f"take {job['id']} is not made in parts")
    if not 1 <= k <= len(segs):
        raise UserError(f"no part {k} (take {job['id']} has {len(segs)})")
    if n is not None and find_take(job, str(n)) and cut.no_video(find_take(job, str(n))):
        raise UserError(f"version {n} has no video")
    if not cut.videos(job):
        raise UserError(f"take {job['id']} has no video yet: generate it first, whole")
    fits, why = [], None
    for t in reversed(cut.videos(job)):
        if n not in (None, t["n"]) or not t.get("path"):
            continue
        try:
            got = render.read_parts(render.parts_folder(abs_path(L, t["path"])), whole)
            if got["take_sha1"] != t.get("sha1"):
                raise render.Refused("the parts beside it are another video's")
        except render.Refused as e:
            why = why or (None if str(e) == render.NOT_KEPT else f"version {t['n']}: {e}. Generate the take once more, whole")
            continue
        if moved := list(dict.fromkeys(part_changes(L, sc, job, t, k))):
            other = re.fullmatch(r"the seed of part (\d+)", moved[0]) if len(moved) == 1 else None  # a seed no version was made with yet
            why = why or f"changed since version {t['n']}: {', '.join(moved)}. " + (
                f"Make part {other[1]} again first, or put its seed back; or generate the take whole" if other else "Generate the take whole")
            continue
        if t["made_with"]["segments"][k - 1].get("seed") == segs[k - 1].get("seed"):
            return t
        fits.append(t)
    if fits:
        return fits[0]
    raise UserError(why or (f"version {n} has no kept parts" if n is not None else "no version of this take has kept parts")
                    + ": it was made before parts were kept. Generate the take once more, whole")


def _grade_job(L: Ledger, a, sc: dict, job: dict):
    """fp job grade <jid> draft|final: the label only."""
    if len(a.rest) != 1 or a.rest[0] not in GRADES:
        raise refusal("Say which change to the take this is.", JOB_USAGE)
    grade, was = a.rest[0], job_grade(job)
    job["grade"] = grade
    L.save(f"job {job['id']} grade {grade} (was {was})")
    print(f"take {job['id']} grade {grade} (was {was})")
    return 0
