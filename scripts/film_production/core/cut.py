"""Takes and the cut: which job carries a shot, which take is picked, what stands, what a take's file holds and where it lies.
Each is answered here and nowhere else. A take is an entry of its job in the ledger ({n, path, verdict, usd, ...}) and is read
as it is; `sc` and `jb` are the ledger's scene and job. Only decide() and keep_filmed() change one, for the save that follows.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from . import base, rehearsals

PICKED, WAS_PICKED = "approved", "superseded"  # how the ledger stores the take in use and one picked before it


# --------------------------------------------------------------------------- jobs, takes and shots by their names
def job_of(data: dict, jid) -> tuple[dict, dict] | tuple[None, None]:
    """(scene, job) of an id."""
    return next(((sc, jb) for sc in data["scenes"] for jb in sc["jobs"] if jb["id"] == jid), (None, None))


def take_of(jb: dict, n) -> dict | None:
    """The job's take of a number (or of that number as text)."""
    return next((t for t in jb["takes"] if str(t.get("n")) == str(n)), None)


def take_ref(data: dict, ref: str) -> dict | None:
    """The take a `<job>/<number>` names."""
    jid, _, n = str(ref).partition("/")
    jb = job_of(data, jid)[1]
    return take_of(jb, int(n)) if jb and n.isdecimal() else None


def take_of_request(jb: dict, rid) -> dict | None:
    """The job's take of a paid request; one request is one take."""
    return next((t for t in jb["takes"] if t.get("request_id") == rid), None) if rid else None


def take_of_file(jb: dict, sha1: str) -> dict | None:
    """The job's take that is this very file."""
    return next((t for t in jb["takes"] if t.get("sha1") == sha1), None) if sha1 else None


def files_held(jb: dict) -> set[tuple]:
    """(size, sha1) of every file that is a take of the job."""
    return {(t.get("bytes"), t.get("sha1")) for t in jb["takes"]}


def numbers(jb: dict) -> list[int]:
    return sorted({t["n"] for t in jb["takes"] if isinstance(t.get("n"), int)})


def last_n(jb: dict) -> int:
    """The highest number a take of the job has, or had before it was removed."""
    return max([jb.get("takes_seq") or 0, *numbers(jb)])


def was_sent(jb: dict, rid: str) -> bool:
    """Whether a take of the job was made with this file of the library."""
    return any(r.get("id") == rid for t in jb["takes"] for r in (t.get("made_with") or {}).get("refs") or [])


def only(jb: dict, take: dict) -> dict:
    """The job with that take alone: what goes when a take is removed."""
    return {"id": jb["id"], "takes": [take]}


def without(jb: dict, take: dict) -> None:
    """Take a take out of the job. Its number is not given again: its file is still there."""
    jb["takes_seq"] = last_n(jb)
    jb["takes"] = [t for t in jb["takes"] if t["n"] != take["n"]]


def costs_of(jobs: list[dict]) -> list[dict]:
    """What stays on record of jobs that go: of each one with takes, what those are and cost."""
    return [{"id": jb["id"], "takes": [{k: t[k] for k in ("n", "usd", "path", "request_id") if k in t} for t in jb["takes"]]}
            for jb in jobs if jb["takes"]]


def short_id(sc: dict, shot_id: str) -> str:
    """sh010 for s01_sh010: a job may name a shot either way."""
    return str(shot_id).removeprefix(f"{sc['id']}_")


def holds(sc: dict, jb: dict, shot_id: str) -> bool:
    return any(short_id(sc, x) == short_id(sc, shot_id) for x in jb.get("shots") or [])


# --------------------------------------------------------------------------- picked
def notes_of(jb: dict, v: str, path: str, sha1: str) -> list[dict]:
    """What the takes of a run that were sent this version of its prompt note that they were made with."""
    return [m for t in jb["takes"] if (m := t.get("made_with")) and (p := m.get("prompt") or {}).get("sha1") == sha1
            and p.get("v") in (None, v, path)]


def note_of(data: dict, take: str) -> dict:
    """What the take "<run>/<n>" notes that it was made with."""
    jid, _, n = take.partition("/")
    row = next((t for sc in data["scenes"] for jb in sc["jobs"] if jb["id"] == jid for t in [take_of(jb, n)] if t), {})
    return row.get("made_with") or {}


def is_picked(t: dict) -> bool:
    return t.get("verdict") == PICKED


def all_picked(jb: dict) -> list[dict]:
    """More than one only in an older ledger: decide() leaves one."""
    return [t for t in jb["takes"] if is_picked(t)]


def picked_take(jb: dict) -> dict | None:
    """The job's picked take; an older ledger can hold several, and the newest counts."""
    return max(all_picked(jb), key=lambda t: t.get("n") or 0, default=None)


def shown_take(scenes: list[dict]) -> dict | None:
    """The take a film is shown by: the first scene's pick that is there, else the newest take with a video."""
    jobs = [jb for sc in scenes for jb in rehearsals.runs(sc)]
    return next((t for jb in jobs if (t := picked_take(jb))), None) \
        or next((t for jb in reversed(jobs) for t in reversed(jb["takes"]) if t.get("path") and not no_video(t)), None)


def no_video(t: dict) -> bool:
    """A take that is only the record of a paid request that failed: there is nothing to pick."""
    return str(t.get("path") or "").lower().endswith(".json")


def videos(jb: dict) -> list[dict]:
    """The job's takes that hold a video."""
    return [t for t in jb["takes"] if not no_video(t)]


def to_pick(sc: dict, jb: dict) -> list[dict]:
    """The takes that wait for the director: those nothing was said about that came after the job's last pick, but for those
    whose every shot a later take, of another job, already shows on the cut. One that was passed over can still be picked,
    and waits no more. A rehearsal is watched, and nothing of it waits."""
    return [] if jb.get("rehearses") else [t for t in since_picked(jb) if t.get("verdict") in (None, "pending") and not no_video(t) and not _passed_over(sc, jb, t)]


def _passed_over(sc: dict, jb: dict, t: dict) -> bool:
    on = [on_the_cut(sc, s) for s in jb.get("shots") or [] if shows(sc, t, s)]
    return bool(on) and all(x and x[0] is not jb and str(x[1].get("date") or "") > str(t.get("date") or "~") for x in on)


def since_picked(jb: dict) -> list[dict]:
    """The takes after the last one that was ever picked."""
    last = max((i for i, t in enumerate(jb["takes"]) if t.get("verdict") in (PICKED, WAS_PICKED)), default=-1)
    return jb["takes"][last + 1:]


def tally(takes) -> dict:
    n = Counter(t.get("verdict") for t in takes)
    return {"total": n.total(), **{k: n[k] for k in ("pending", "approved", "rejected")}}


def decide(takes: list[dict], take: dict, verdict: str) -> list[dict]:
    """Set a take's verdict; a picked take supersedes the job's take picked before it."""
    take["verdict"] = verdict
    before = [x for x in takes if x is not take and is_picked(x)] if verdict == PICKED else []
    for x in before:
        x["verdict"] = WAS_PICKED
    return before


# --------------------------------------------------------------------------- filmed: what a take's file holds
@dataclass(frozen=True)
class Filmed:
    """The shots a file holds, one after the other: (shot id, length in s; None: not known). Fixed when the take is made."""
    shots: tuple[tuple[str, float | None], ...] = ()

    def __bool__(self) -> bool:
        return bool(self.shots)

    def short(self, sc: dict) -> list[tuple[str, float | None]]:
        return [(short_id(sc, sid), s) for sid, s in self.shots]

    def starts(self, sc: dict) -> dict[str, float]:
        """Where in the file each shot begins, by its short id."""
        out, at = {}, 0.0
        for sid, s in self.short(sc):
            out[sid] = at
            at += s or 0
        return out

    def timed(self) -> dict[str, float]:
        """starts, by the shots' own ids; empty when the length of one is not known."""
        known = all(s for _, s in self.shots)
        return {sid: sum(s for _, s in self.shots[:i]) for i, (sid, _) in enumerate(self.shots)} if known else {}

    def stored(self) -> list[dict]:
        """As the ledger keeps it."""
        return [{"id": sid, "length_s": s} for sid, s in self.shots]


def filmed(t: dict | None) -> Filmed:
    """What a take's file holds, as it was kept when it was made, else before its job's shots first changed (keep_filmed);
    empty when it was not."""
    rows = ((t or {}).get("made_with") or {}).get("shots") or (t or {}).get("filmed")
    return Filmed(tuple((x["id"], x.get("length_s")) for x in rows if isinstance(x, dict) and x.get("id"))
                  if isinstance(rows, list) else ())


def range_of(shot: dict) -> tuple[float, float] | None:
    """A shot's (start, end) on the scene's clock; None without a time or with no length."""
    r = shot.get("range_s")
    ok = isinstance(r, list) and len(r) == 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in r)
    return (float(r[0]), float(r[1])) if ok and r[1] > r[0] else None


def to_film(sc: dict, jb: dict, shots: list[dict]) -> Filmed:
    """The job's shots as a take of it made now holds them, in the clock's order. A shot with no time comes last, its length
    not known."""
    rows = sorted(((s["id"], range_of(s)) for s in shots if holds(sc, jb, s["id"])), key=lambda x: x[1] or (float("inf"),))
    return Filmed(tuple((sid, base.num(round(r[1] - r[0], 6)) if r else None) for sid, r in rows))


def keep_filmed(data: dict, was: dict | None, now) -> None:
    """Called by every save: a take that does not say which shots its file holds (made before that was kept, or with no
    package) gets them as they stood before the save that changes them. Kept once, a revert does not take them away.
    now(scene, job) -> Filmed: to_film with the times the plan gives."""
    before = {jb["id"]: (sc, jb) for sc in (was or {}).get("scenes", []) for jb in sc["jobs"]}
    for sc in data["scenes"]:
        for jb in sc["jobs"]:
            if jb["id"] not in before or all(filmed(t) for t in jb["takes"]):
                continue
            sc0, jb0 = before[jb["id"]]
            old, stood = {t.get("n"): t for t in jb0["takes"]}, now(sc0, jb0)
            moved = stood != now(sc, jb)
            for t in jb["takes"]:
                if t.get("n") in old and not filmed(t) and (kept := filmed(old[t["n"]]) or (moved and stood)):
                    t["filmed"] = kept.stored()


# --------------------------------------------------------------------------- on the cut
def shows(sc: dict, t: dict | None, shot_id: str) -> bool:
    """Whether a take shows a shot of its job: one added to the job after the take was made is not in its file."""
    return bool(t) and (not (f := filmed(t)) or short_id(sc, shot_id) in f.starts(sc))


def shot_job(sc: dict, shot_id: str) -> dict | None:
    """The job that carries a shot: the newest whose picked take shows it, else the newest that holds it."""
    holding = [jb for jb in reversed(rehearsals.runs(sc)) if holds(sc, jb, shot_id)]
    return next((jb for jb in holding if shows(sc, picked_take(jb), shot_id)), holding[0] if holding else None)


def carried(sc: dict, shot_id: str) -> tuple[dict, dict | None] | None:
    """(job, its picked take or None) of the job that carries a shot, whether or not a take shows it yet."""
    jb = shot_job(sc, shot_id)
    return (jb, picked_take(jb)) if jb else None


def on_the_cut(sc: dict, shot_id: str) -> tuple[dict, dict] | None:
    """(job, take) of the take the film shows for a shot: its job's picked take. None: no take of it is picked."""
    at = carried(sc, shot_id)
    return at if at and shows(sc, at[1], shot_id) else None


def newest(sc: dict, shot_id: str, newest_of) -> tuple[dict, dict] | None:
    """(job, take) of the newest take of a shot, picked or not. newest_of(job) -> the take of it that counts, or None."""
    return next(((jb, t) for jb in reversed(rehearsals.runs(sc)) if holds(sc, jb, shot_id) and shows(sc, t := newest_of(jb), shot_id)), None)


def also_picked(sc: dict, shot_id: str, jid: str) -> list[tuple[dict, dict]]:
    """(job, take) of the picked takes that show a shot too, beside the one of the job jid; the newest job first."""
    return [(jb, t) for jb in reversed(rehearsals.runs(sc))
            if jb["id"] != jid and holds(sc, jb, shot_id) and shows(sc, t := picked_take(jb), shot_id)]


def off_the_cut(sc: dict, jb: dict, t: dict, laid: set[str]) -> str | None:
    """Why a picked take whose file plays is not on the cut; None: its job (laid: the jobs with a piece there) has another
    piece on it."""
    if t is not (used := picked_take(jb)):
        return f"take {used['n']} of the same job is newer and approved"
    if not jb.get("shots"):
        return "its job names no shots"
    if all(shot_job(sc, s) is not jb for s in jb["shots"]):
        return "a newer job carries its shots"
    if {short_id(sc, s) for s in jb["shots"]} <= set(sc.get("cut_off") or []):
        return "its shots are left out of the cut"
    return None if jb["id"] in laid else "its shots have no times, or other shots lie over them"


def cut_order(sc: dict, shots: list[dict]) -> list[str]:
    """The ids of the shots with a time in the order the cut plays them, those left out included: the plan's, but for what
    the director moved on the cut (sc["cut_order"], short ids: a variant's scene has another id). A shot the plan gained since then follows the one before it."""
    timed = sorted((range_of(s), s["id"]) for s in shots if range_of(s))
    plan = [sid for _, sid in timed]
    by = {short_id(sc, sid): sid for sid in plan} if sc.get("cut_order") else {}
    out = [by[x] for x in dict.fromkeys(sc.get("cut_order") or []) if x in by]
    if out:
        for i, sid in enumerate(plan):
            if sid not in out:
                out.insert(out.index(plan[i - 1]) + 1 if i else 0, sid)
    return out or plan


def left_off(sc: dict, shots: list[dict]) -> set[str]:
    """The ids of the shots the director left out of the cut (sc["cut_off"])."""
    off = set(sc.get("cut_off") or [])
    return {s["id"] for s in shots if short_id(sc, s["id"]) in off}


def by_hand(sc: dict) -> bool:
    """Whether the director moved a shot on the cut or left one out."""
    return bool(sc.get("cut_order") or sc.get("cut_off"))


# --------------------------------------------------------------------------- trimmed: which part of its take a shot plays
def trim_of(sc: dict, t: dict | None, shot_id: str) -> dict:
    """What the director set by eye for a shot of a take (take["trim"], by the shot's short id): in_s and out_s, where its picture
    starts and ends in the file; lead_s and tail_s, how long its own sound is heard before the picture and after it (minus:
    it starts later, ends sooner). {}: it plays as planned."""
    return ((t or {}).get("trim") or {}).get(short_id(sc, shot_id)) or {}


def set_trim(sc: dict, t: dict, shot_id: str, new: dict | None) -> bool:
    """Set a shot's trim on its take, or take it off; whether anything changed."""
    was, rows = trim_of(sc, t, shot_id), dict(t.get("trim") or {})
    if new:
        rows[short_id(sc, shot_id)] = new
    else:
        rows.pop(short_id(sc, shot_id), None)
    if rows:
        t["trim"] = rows
    else:
        t.pop("trim", None)
    return was != (new or {})


def source_of(sc: dict, shots: list[dict], shot_id: str) -> tuple[float, float] | None:
    """(start, end) in its take's file of what the cut plays of a shot; None: no take of it is on the cut, or its place in the
    file is not known."""
    if not (on := on_the_cut(sc, shot_id)):
        return None
    if tr := trim_of(sc, on[1], shot_id):
        return tr["in_s"], tr["out_s"]
    row = next((r for s in shots if s["id"] == shot_id and (r := range_of(s))), None)
    at = (filmed(on[1]) or to_film(sc, on[0], shots)).starts(sc).get(short_id(sc, shot_id))
    return (at, base.num(round(at + played_s(sc, shot_id, row[1] - row[0]), 6))) if row and at is not None else None


def moments(sc: dict, shots: list[dict]) -> list[tuple[str, float, float, float]]:
    """(shot, start, end, where in its file it starts) as the cut plays them."""
    return [(s["id"], *r, (source_of(sc, shots, s["id"]) or (0.0,))[0]) for s in arranged(sc, shots) if (r := range_of(s))]


def follow(sc: dict, before: list[tuple[str, float, float, float]], after: list[tuple[str, float, float, float]]) -> int:
    """The laid voices and sounds keep their moment in the picture when the cut changes, and so do the notes; a song stays where it
    is. Under a shot that is gone from the cut a thing stays where it is; one whose moment is trimmed off stays in step with the
    shot. Both keep whose they were ("under"), so they find their moment again with it, unless moved by hand since. How many
    sounds moved."""
    now = {x[0]: x for x in after}

    def move(thing: dict, key: str) -> bool:
        t = thing.get(key)
        if not isinstance(t, (int, float)) or isinstance(t, bool):
            return False
        held = thing.pop("under", None)
        if held and held["t"] == t:
            shot, src = held["shot"], held["src_s"]
        elif x := next((x for x in before if x[1] - 1e-6 <= t < x[2] - 1e-6), None):
            shot, src = x[0], x[3] + t - x[1]
        else:
            return False
        y = now.get(shot)
        if y:
            thing[key] = base.num(round(max(0.0, y[1] + src - y[3]), 3))
        if not y or not y[1] - 1e-3 <= y[1] + src - y[3] < y[2] - 1e-3:
            thing["under"] = {"shot": shot, "src_s": base.num(round(src, 6)), "t": thing[key]}
        return thing[key] != t

    moved = sum(move(x, "at_s") for x in sc.get("audio") or [] if x.get("kind") != "song")
    for n in sc.get("notes") or []:
        if isinstance(n, dict):
            move(n, "t")
    return moved


def arranged(sc: dict, shots: list[dict]) -> list[dict]:
    """The shots as the cut plays them: one after the other in cut_order, each as long as it is planned and filmed (played_s),
    without those left out. The plan and the runs keep their own times: a shot planned longer after its take was picked plays
    as it was filmed until another take is picked, one planned shorter ends sooner. The same list when nothing differs from the plan."""
    order, off = cut_order(sc, shots), left_off(sc, shots)
    timed = {s["id"]: range_of(s) for s in shots if range_of(s)}
    long = {sid: played_s(sc, sid, b - a) for sid, (a, b) in timed.items()}
    as_planned = not off & set(timed) and order == cut_order({}, shots)
    if as_planned and all(abs(long[sid] - (b - a)) < 1e-6 for sid, (a, b) in timed.items()):
        return shots
    by, out = {s["id"]: s for s in shots}, []
    at, planned = min(r[0] for r in timed.values()), None
    for sid in order:
        if sid in off:
            continue
        a, b = timed[sid]
        if as_planned:  # what the plan leaves empty between two shots, or lays over each other, stays so
            at += a - (a if planned is None else planned)
        out.append({**by[sid], "range_s": [base.num(round(x, 6)) for x in (at, at + long[sid])]})
        at, planned = at + long[sid], b
    return out


def left_over(sc: dict, shots: list[dict], older: list[dict]) -> list[dict]:
    """The shots the plan no longer names, at their times on the cut: they move along with what stands before them, as the plan's do.
    None once the director moved or left out a shot."""
    if by_hand(sc):
        return []
    ends = sorted((p[1], r[1]) for s, x in zip(sorted((s for s in shots if range_of(s)), key=lambda s: range_of(s)[0]),
                                               sorted((s for s in arranged(sc, shots) if range_of(s)), key=lambda s: range_of(s)[0]))
                  if (p := range_of(s)) and (r := range_of(x)))
    out = []
    for s in older:
        if r := range_of(s):
            by = next((played - planned for planned, played in reversed(ends) if planned <= r[0] + 1e-6), 0)
            out.append({**s, "range_s": [base.num(round(x + by, 6)) for x in r]})
    return out


def played_s(sc: dict, shot_id: str, planned: float) -> float:
    """How long a shot is on the cut: as it was trimmed, else as planned and never longer than the take on the cut has it."""
    on = on_the_cut(sc, shot_id)
    if on and (tr := trim_of(sc, on[1], shot_id)):
        return base.num(round(tr["out_s"] - tr["in_s"], 6))
    return min(planned, dict(filmed(on[1]).short(sc)).get(short_id(sc, shot_id)) or planned) if on else planned


STEPS = ("earlier", "later", "off", "on", "planned", "trim", "whole")  # trim and whole: set_trim, on the take
TRIM_LEAST_S = 0.1  # a shot plays at least this long


def arrange(sc: dict, shots: list[dict], step: str, shot_id: str | None) -> bool:
    """One change of the cut by hand; whether it changed anything. planned: as the plan has it again, the trims of its shots too."""
    was = (cut_order(sc, shots), left_off(sc, shots))
    order, off, untrimmed = list(was[0]), set(was[1]), False
    if step == "planned":
        order, off = cut_order({}, shots), set()
        for s in shots:
            if (on := on_the_cut(sc, s["id"])) and trim_of(sc, on[1], s["id"]):
                untrimmed |= set_trim(sc, on[1], s["id"], None)
    elif step in ("off", "on"):
        (off.add if step == "off" else off.discard)(shot_id)
    else:
        shown = [x for x in order if x not in off]
        i = shown.index(shot_id) + (1 if step == "later" else -1) if shot_id in shown else -1
        if 0 <= i < len(shown):
            a, b = order.index(shot_id), order.index(shown[i])
            order[a], order[b] = order[b], order[a]
    for key, value in (("cut_order", order if order != cut_order({}, shots) else None), ("cut_off", [x for x in order if x in off])):
        if value:
            sc[key] = [short_id(sc, x) for x in value]
        else:
            sc.pop(key, None)
    return untrimmed or was != (cut_order(sc, shots), left_off(sc, shots))


def lay(sc: dict, shots: list[dict], older: list[dict] = (), carrier=on_the_cut) -> list[dict]:
    """The scene's picture, laid per shot: [{job, take, start_s, end_s, in_s, lead_s, tail_s, shots}] in order, on the scene's clock, none
    over another. The one answer to which take is where: Cut, the edit list, the timeline and the strip read it.
    shots: {id, range_s} of the plan (else the ledger's own); older: shots the plan no longer names, laid only where
    no shot of the plan is carried. carrier(sc, shot id) -> (job, take) | None. A take's file holds its shots one after
    the other, so a shot starts in it (in_s) after those before it: as kept with the take, else as the job's shots stand; one
    that was trimmed starts where the director set it.
    Neighbouring shots that also follow each other in the file are one piece. Where two shots share a time, the one that
    starts first has it. Shots moved or left out on the cut are laid as arranged() has them, and then alone."""
    laid, played = [], arranged(sc, shots)
    for group in (played, left_over(sc, shots, list(older))):
        for (a, b), sid in sorted((r, s["id"]) for s in group if (r := range_of(s))):
            if not (got := carrier(sc, sid)):
                continue
            starts = (filmed(got[1]) or to_film(sc, got[0], [*shots, *older])).starts(sc)
            tr = trim_of(sc, got[1], sid)
            begins = tr["in_s"] if tr else starts.get(short_id(sc, sid))
            if begins is None:
                continue
            free = [(a, b)]
            for x in laid:
                free = [(s, e) for lo, hi in free for s, e in ((lo, min(hi, x["start_s"])), (max(lo, x["end_s"]), hi))
                        if e - s > 1e-6]
            laid += [{"job": got[0], "take": got[1], "start_s": s, "end_s": e, "in_s": begins + s - a, "shots": [sid],
                      "lead_s": tr.get("lead_s") or 0 if s == a else 0, "tail_s": tr.get("tail_s") or 0 if e == b else 0} for s, e in free]
    out = []
    for x in sorted(laid, key=lambda x: x["start_s"]):
        last = out[-1] if out else None
        if last and last["job"] is x["job"] and last["take"] is x["take"] and abs(last["end_s"] - x["start_s"]) < 1e-3 \
                and abs(last["in_s"] + x["start_s"] - last["start_s"] - x["in_s"]) < 1e-3 and not last["tail_s"] and not x["lead_s"]:
            last["end_s"], last["tail_s"] = x["end_s"], x["tail_s"]
            last["shots"] += [s for s in x["shots"] if s not in last["shots"]]
        else:
            out.append(x)
    return [{**x, **{k: base.num(round(x[k], 6)) for k in ("start_s", "end_s", "in_s")}} for x in out]


def heard(pieces: list[dict], length: float) -> list[dict]:
    """The takes' own sound where it is not simply heard with its picture: [{job, take, start_s, end_s, in_s, of: the pieces it is the
    sound of}], on the scene's clock and inside it. One file that would lie over itself in step is heard once."""
    out = []
    for i, x in enumerate(pieces):
        lead, tail = min(x["lead_s"], x["in_s"], x["start_s"]), x["tail_s"]
        a, b = x["start_s"] - lead, min(length, x["end_s"] + tail)
        row = {"job": x["job"], "take": x["take"], "start_s": a, "end_s": b, "in_s": x["in_s"] - lead, "of": [i], "own": not lead and not tail}
        same = next((y for y in out if y["take"] is x["take"] and y["take"] and abs((y["in_s"] - y["start_s"]) - (row["in_s"] - a)) < 1e-3
                     and a <= y["end_s"] + 1e-6 and b >= y["start_s"] - 1e-6 and not (y["own"] and row["own"])), None)
        if same:
            if a < same["start_s"]:
                same["start_s"], same["in_s"] = a, row["in_s"]
            same.update(end_s=max(same["end_s"], b), own=False, of=[*same["of"], i])
        elif b > a:
            out.append(row)
        else:  # nothing of it is heard
            out.append({**row, "end_s": a, "own": False})
    return [{k: base.num(round(v, 6)) if k.endswith("_s") else v for k, v in x.items() if k != "own"} for x in out if not x["own"]]


# --------------------------------------------------------------------------- standing
def replacing(sc: dict, jb: dict) -> list[str]:
    """The shots (short ids) an open replacement would take over: it is newer than the job that carries them, and no take
    of it is picked yet."""
    if picked_take(jb) or jb.get("rehearses"):
        return []
    older = {x["id"] for x in sc["jobs"][:next(i for i, x in enumerate(sc["jobs"]) if x is jb)]}
    return [short_id(sc, s) for s in jb.get("shots") or [] if (on := on_the_cut(sc, s)) and on[0]["id"] in older]


def stands_on(sc: dict) -> list[dict]:
    """The jobs the scene stands on, in their order: the one that carries each shot (shot_job). The others are history
    or tries. A scene whose jobs name no shot stands on those cut from the blockout in use, else on them all."""
    ids = dict.fromkeys([sh["id"] for sh in sc["shots"]] + [s for jb in sc["jobs"] for s in jb.get("shots") or []])
    live = {jb["id"] for s in ids if (jb := shot_job(sc, s))}
    arts = sc.get("artifacts")
    bo = base.current(arts.get("blockout")) if isinstance(arts, dict) else None
    unnamed = [jb for jb in sc["jobs"] if not jb.get("shots")]
    cut = [jb for jb in unnamed if bo and (jb.get("clip") or {}).get("blockout") == bo["v"]]
    return [jb for jb in sc["jobs"] if jb["id"] in live] or cut or unnamed


def standing(sc: dict) -> list[dict]:
    """What is out of date is asked of these, none of them history: the jobs the scene stands on, the open replacements,
    those that name no shot, and the rehearsals of one the scene stands on."""
    live = {jb["id"] for jb in stands_on(sc)}
    live |= {jb["id"] for jb in sc["jobs"] if not jb.get("shots") or replacing(sc, jb)}
    return [jb for jb in sc["jobs"] if jb["id"] in live or jb.get("rehearses") in live]
