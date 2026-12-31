"""The two acts every thing of a film has in common: out of it whole, and once more. fp.py hands itself in, as to casting.py.

Out: a scene, a shot, a run or a take goes with all it holds and the flags and reports on it. No file is deleted, and what its
takes cost stays in the film's spend (`removed` in the ledger), so fp revert brings all of it back.
Once more: a scene, a shot or a run under a new id, with its settings and its texts as files of its own, never its takes; a
spoken line behind its first one, without its sounds; somebody or a place under a new name, with the same picture."""
from __future__ import annotations

import copy
import re

from film_production.core import clock, cut, cuts, model, rehearsals


def held_by(L, fp, at: list) -> dict[str, list]:
    """The flags and reports on the thing at `at` in the ledger, or on what is inside it."""
    on = lambda x: (fp.item_path(L.data, x.get("item")) or [])[:len(at)] == at
    return {key: [x["id"] for x in L.data.get(key) or [] if on(x)] for key in ("flags", "reports")}


def remove(fp, L, what: str, ident: str, sc: dict, at: list, jobs: list[dict], ids: list[str], take_out, also: list[list] = ()) -> int:
    """take_out(data, scene): takes it out of a copy of the ledger. jobs: the runs it holds, with the takes that go. ids: what
    is not given again, since an undo brings it back. also: where else in the ledger something goes with it."""
    if going := fp.run_going(L, [at], {jb["id"] for jb in jobs if what != "take"}):
        raise fp.refusal(f"A run is going ({going}). Remove this when it has ended.")
    held, data = {k: [x for p in (at, *also) for x in held_by(L, fp, p)[k]] for k in ("flags", "reports")}, copy.deepcopy(L.data)
    take_out(data, next(x for x in data["scenes"] if x["id"] == sc["id"]))
    for key, gone in held.items():
        if gone:
            data[key] = [x for x in data[key] if x["id"] not in gone]
    costs = cut.costs_of(jobs)
    takes = sum(len(cut.numbers(jb)) for jb in jobs)
    if any(sl["versions"] for key, sl in fp.slots_of(L.data) if key.split("/")[0] in ids) or takes or (
            what == "scene" and (any(sc.get(k) for k in ("shots", "jobs", "lines")) or cuts.sounds(L.data, sc))):  # an empty one leaves its id free
        data.setdefault("removed", []).append({
            "id": ident, "kind": what, "date": fp.now(), "film": sc.get("film"), "ids": ids, "jobs": costs})
    cuts.keep(data, L.data)
    there = fp.ledger_problems(L, L.data)
    if new := [said for key, said in fp.ledger_problems(L, data).items() if key not in there]:
        raise fp.refusal(f"This cannot be removed as things stand: {new[0]}", " | ".join(new[1:6]) or None)
    L.data = data
    n = [(len(jobs) if what == "scene" else 0, "job"), (len(jobs) - 1 if what == "job" else 0, "rehearsal"), (takes if what != "take" else 0, "take"), (len(held["flags"]), "flag"),
         (len(held["reports"]), "report")]
    with_ = [f"{k} {w}{'' if k == 1 else 's'}" for k, w in n if k]
    L.save(f"{what} {ident} removed" + (f" with {', '.join(with_)}" if with_ else ""))
    named = [f"{k} {fp.KIND_SAID.get(w, w)}{'' if k == 1 else 's'}" for k, w in n if k]
    print(f"{fp.KIND_SAID.get(what, what)} {ident} removed" + (f" with {', '.join(named)}" if named else ""))
    return 0


def remove_scene(fp, L, sc: dict) -> int:
    def out(data, scene):
        fp.said_.scene_goes(data, scene, lambda film, x: fp.script_raw(L, film, x))
        data["scenes"] = [x for x in data["scenes"] if x["id"] != sc["id"]]
        for x in fp.library_of(data):
            if sc["id"] in fp.links(x, "scenes"):
                x["scenes"] = [s for s in x["scenes"] if s != sc["id"]]
    return remove(fp, L, "scene", sc["id"], sc, ["scenes", sc["id"]], sc["jobs"], [x["id"] for x in (sc, *sc["shots"], *sc["jobs"])], out)


def remove_shot(fp, L, sc: dict, shot: dict) -> int:
    def out(data, scene):
        for jb in scene["jobs"]:
            jb["shots"] = [x for x in jb.get("shots") or [] if x != shot["id"]]
        if any(x["id"] == shot["id"] for x in clock.timed(scene)):  # those after it close up
            start, end = shot["range_s"]
            clock.place(scene, clock.later(scene, end, start - end, shot["id"]), cuts.sounds(data, scene))
        scene["shots"] = [x for x in scene["shots"] if x["id"] != shot["id"]]
    return remove(fp, L, "shot", shot["id"], sc, ["scenes", sc["id"], "shots", shot["id"]], [], [shot["id"]], out)


def remove_job(fp, L, sc: dict, job: dict) -> int:
    """With its rehearsals: without the run there is nothing they are of."""
    jobs = [job, *rehearsals.of(sc, job["id"])]
    ids, at = [x["id"] for x in jobs], ["scenes", sc["id"], "jobs"]

    def out(data, scene):
        scene["jobs"] = [x for x in scene["jobs"] if x["id"] not in ids]
    return remove(fp, L, "job", job["id"], sc, [*at, job["id"]], jobs, ids, out, [[*at, x] for x in ids[1:]])


def remove_take(fp, L, sc: dict, job: dict, take: dict) -> int:
    def out(data, scene):
        jb = next(x for x in scene["jobs"] if x["id"] == job["id"])
        cut.without(jb, take)
    n = str(take["n"])
    return remove(fp, L, "take", f"{job['id']}/{n}", sc, ["scenes", sc["id"], "jobs", job["id"], "takes", n],
                  [cut.only(job, take)], [], out)


# --------------------------------------------------------------------------- once more
def again(name: str | None) -> str | None:
    return f"{name[:70]} (copy)" if name else None


def _saved(fp, L, texts, jobs: list[tuple[str, str]], put, said: str, marks: tuple | None = None, brought=(), copied: dict | None = None) -> int:
    """The files first, then one save; a copy that cannot be saved leaves no file behind. brought: files from elsewhere that go along,
    [(from, to)]; copied: {a folder of the copy: {a file: the one that stands for it there}}, beside the texts."""
    made, copied = [], copied or {}
    try:
        for src, to in brought:
            to.parent.mkdir(parents=True, exist_ok=True)
            made.append(to)
            fp.files_.copy_new(src, to)
        for entry, folder in texts:
            fp._copy_text(L, entry, folder, copied.setdefault(folder, {}), made, marks)
        for old, new in jobs:
            fp._copy_job_json(L, old, new, copied.setdefault(f"jobs/{new}", {}), made, marks)
        writes = put()
        L.save(said() if callable(said) else said, writes=writes or [])
    except BaseException as e:
        fp.drop_made(L, made)
        if isinstance(e, OSError):
            raise fp.refusal("The copy's files could not be written, so nothing was copied. The disk may be full, or a file may "
                             "be open in another program.")
        raise
    print(fp.desk_event(said() if callable(said) else said))
    return 0


def follow_no_more(fp, L, jb: dict) -> int | None:
    """The clip or track a take follows (core/tracks.py) goes: another one or a blockout comes. Where it stood among the references; None: it followed none."""
    made = {e["id"] for e in fp.library_of(L.data) if e.get("track")}
    refs, row = jb.get("refs") or [], fp.casting.seated(jb)
    mine = [i for i, r in enumerate(refs) if r.get("role") == "guide" and r.get("ref") in made]
    if not mine:
        return None
    jb["refs"] = [r for i, r in enumerate(refs) if i not in mine]
    fp.casting.reseat(jb, row)
    return mine[0]


def _job_texts(jobs: list[dict]):
    return [(v, f"jobs/{jb['id']}") for jb in jobs for v in (jb.get("prompt") or {}).get("versions") or []]


def copy_job(fp, L, sc: dict, job: dict, clip: tuple | None = None, change=None) -> int:
    """clip: (its file, what the ledger says of it): the copy gets this guide clip, in its own folder, in place of the job's, and its
    prompts say which clip they were written for. change(the copy) -> (what it did, the files to write): it is made in the same save."""
    ids = [jb["id"] for x in L.data["scenes"] for jb in x["jobs"]]
    new = fp.forks.copy_job(job, fp.free_id(L, ids, "j1", fp._taken_ids(L)), {})
    if job.get("name"):
        new["name"] = again(job["name"])
    said, brought, copied = f"job {new['id']} added as a copy of {job['id']}", [], {}
    if clip:
        f, facts = clip
        home = L.dir / "jobs" / new["id"] / f.parent.name
        brought = [(x, home / x.name) for x in (f.with_name("jobs.json"), f) if x.is_file()]
        if was := (job.get("clip") or {}).get("path"):  # a job.json written by hand names it
            copied = {f"jobs/{new['id']}": {fp.abs_path(L, was).resolve(): (home / f.name).resolve()}}
        followed = follow_no_more(fp, L, new) is not None
        for v in (new.get("prompt") or {}).get("versions") or []:
            v.setdefault("written_for", {**model.guide_of(job), **({"follows": True} if followed else {})})
        new["clip"] = {**facts, "path": fp.store_path(L, home / f.name)}
        new["inputs"] = {**(new.get("inputs") or {}), "video": new["clip"]["path"]}
        said += f", clip {new['clip']['path']} from blockout {facts['blockout']}"
    saying = [said]

    def put():
        sc["jobs"].append(new)
        if change:
            did, writes = change(new)
            saying.append(did)
            return writes
    done = _saved(fp, L, _job_texts([new]), [(job["id"], new["id"])], put, lambda: "; ".join(saying), brought=brought, copied=copied)
    if other := clip and model.other_guide(new):
        print(f"notice: {other}")
    return done


def copy_shot(fp, L, sc: dict, shot: dict) -> int:
    """After the shot, as long as it; the ones behind it move along. Its pictures stay the first one's."""
    new = copy.deepcopy(shot)
    new.update(id=fp.free_id(L, [x["id"] for x in sc["shots"]], f"{sc['id']}_sh010", fp._taken_ids(L)), status="new", artifacts=fp.new_shot("")["artifacts"])
    new.pop("from_clip", None)  # the video's stretch is the first one's
    if shot.get("name"):
        new["name"] = again(shot["name"])
    plan = fp.current(fp.slot("scene", sc, "plan"))
    if plan:  # added by hand beside this plan, as any other
        new["beside_plan"] = plan["v"]
    if shot in clock.timed(sc):
        start, end = shot["range_s"]
        clock.place(sc, clock.later(sc, end, end - start, shot["id"]), cuts.sounds(L.data, sc))
        new["range_s"] = [clock.num(end), clock.num(end + end - start)]
    sc["shots"].insert(sc["shots"].index(shot) + 1, new)
    said = f"shot {new['id']} added as a copy of {shot['id']}"
    L.save(said)
    print(said)
    return 0


def copy_line(fp, L, sc: dict, line: dict) -> int:
    """Behind the line. Its sounds stay the first one's, and it starts when nothing says."""
    n = fp.next_line(sc)
    new = {**copy.deepcopy(line), "id": f"l{n:02d}", "at_s": None}
    sc["lines"].insert(sc["lines"].index(line) + 1, new)
    sc["lines_seq"] = n
    said = f"line {new['id']} added to {sc['id']} as a copy of {line['id']}"
    L.save(said)
    print(said)
    return 0


def copy_named(fp, L, what: str, book: dict, name: str) -> int:
    """Somebody or a place under the next free name, unlocked. The words that are fixed for the first one stay the first one's."""
    m = re.fullmatch(r"(.*\S) (\d+)", name)
    of, n = (m.group(1), int(m.group(2)) + 1) if m else (name, 2)
    while f"{of} {n}" in book:
        n += 1
    new = f"{of} {n}"
    book[new] = {k: copy.deepcopy(v) for k, v in book[name].items() if k not in ("state", "state_log")}
    said = f"{what} {new} added as a copy of {name}"
    L.save(said)
    print(said)
    return 0


def copy_scene(fp, L, sc: dict) -> int:
    """Behind the scene, in its film. It shares the pictures made for the first one, as a variant's scene does."""
    taken = fp._taken_ids(L)
    sid, jobs = fp._fresh_scene_id(L, sc, taken), fp._current_jobs(L.data, sc)
    names, ids = {}, [jb["id"] for x in L.data["scenes"] for jb in x["jobs"]]
    for jb in jobs:
        names[jb["id"]] = fp.free_id(L, [*ids, *names.values()], "j1", taken | set(names.values()))
    new = fp.forks.copy_scene(sc, sid, sc.get("film"), jobs, names)
    fp.forks.carry_on(new["jobs"], names)
    new["name"] = again(sc.get("name") or sc["id"])

    def put():
        order = sc.get("order") or 0
        for x in L.data["scenes"]:
            if (x.get("order") or 0) > order:
                x["order"] = x["order"] + 1
        new["order"] = order + 1
        L.data["scenes"].append(new)
        cuts.copy_scene(L.data, sc, new, fp.forks.shot_names(sc, sid))
        for x in fp.library_of(L.data):
            if sc["id"] in fp.links(x, "scenes"):
                x["scenes"] = [*x["scenes"], sid]
    texts = [(v, f"scenes/{sid}") for sl in (new.get("plan") or {}, *((new.get("artifacts") or {}).get(k) or {} for k in fp.forks.TEXT_KINDS))
             for v in sl.get("versions") or []]
    return _saved(fp, L, [*texts, *_job_texts(new["jobs"])], list(names.items()), put, f"scene {sid} added as a copy of {sc['id']}", (None, {sc["id"]: sid}))
