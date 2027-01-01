"""Takes and the cut: which job carries a shot, which take is picked, what stands, what a take's file holds, what plays and when.
Each is answered here and nowhere else, for the cut in use (core/cuts.py holds what is stored of it). A take is an entry of its job in the ledger
({n, path, verdict, usd, ...}) and is read as it is; `data`, `sc` and `jb` are the ledger, its scene and its job. decide(), choose(), arrange(),
follow(), hang() and keep_filmed() change something, for the save that follows.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from . import base, cuts, mix, rehearsals

PICKED, WAS_PICKED = "approved", "superseded"  # what is said of a take a cut plays, and of one it played before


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


def is_picked(data: dict, sc: dict, jb: dict, t: dict) -> bool:
    """Whether the cut in use holds the take: it plays there, or would were its shot not left out."""
    return cuts.ref(jb, t) in cuts.takes(data, sc)


def verdict(data: dict, sc: dict, jb: dict, t: dict) -> str | None:
    """What is said of a take: approved while the cut in use holds it, superseded when it was used before, else what is stored."""
    return PICKED if is_picked(data, sc, jb, t) else WAS_PICKED if t.get("verdict") == cuts.USED else t.get("verdict")


def all_picked(data: dict, sc: dict, jb: dict) -> list[dict]:
    """The job's takes the cut in use holds: more than one when its shots play different ones."""
    held = cuts.takes(data, sc)
    return [t for t in jb["takes"] if cuts.ref(jb, t) in held]


def picked_take(data: dict, sc: dict, jb: dict) -> dict | None:
    """The newest of them."""
    return max(all_picked(data, sc, jb), key=lambda t: t.get("n") or 0, default=None)


def shown_take(data: dict, scenes: list[dict]) -> dict | None:
    """The take a film is shown by: the first scene's pick that is there, else the newest take with a video."""
    jobs = [(sc, jb) for sc in scenes for jb in rehearsals.runs(sc)]
    return next((t for sc, jb in jobs if (t := picked_take(data, sc, jb))), None) \
        or next((t for _, jb in reversed(jobs) for t in reversed(jb["takes"]) if t.get("path") and not no_video(t)), None)


def no_video(t: dict) -> bool:
    """A take that is only the record of a paid request that failed: there is nothing to pick."""
    return str(t.get("path") or "").lower().endswith(".json")


def videos(jb: dict) -> list[dict]:
    """The job's takes that hold a video."""
    return [t for t in jb["takes"] if not no_video(t)]


def to_pick(data: dict, sc: dict, jb: dict) -> list[dict]:
    """The take that waits for the director, as a list of one or none: the job's newest video, while nothing was said about it, but for one whose
    every shot a later take, of another job, already shows on the cut. A change of the job does not end the wait. An earlier one can still be
    picked, and does not wait. A rehearsal is watched, and nothing of it waits, nor of a job that is archived."""
    if jb.get("rehearses") or jb.get("archived"):
        return []
    return [t for t in videos(jb)[-1:] if t.get("verdict") in (None, "pending") and not _passed_over(data, sc, jb, t)]


def _passed_over(data: dict, sc: dict, jb: dict, t: dict) -> bool:
    on = [on_the_cut(data, sc, s) for s in jb.get("shots") or [] if shows(sc, t, s)]
    return bool(on) and all(x and x[0] is not jb and str(x[1].get("date") or "") > str(t.get("date") or "~") for x in on)


def since_picked(jb: dict) -> list[dict]:
    """The takes after the last one that was ever picked."""
    last = max((i for i, t in enumerate(jb["takes"]) if t.get("verdict") == cuts.USED), default=-1)
    return jb["takes"][last + 1:]


def tally(data: dict, jobs) -> dict:
    """jobs: (scene, job) pairs."""
    n = Counter(verdict(data, sc, jb, t) for sc, jb in jobs for t in jb["takes"])
    return {"total": n.total(), **{k: n[k] for k in ("pending", "approved", "rejected")}}


def decide(data: dict, sc: dict, jb: dict, take: dict, said: str) -> list[dict]:
    """The director's word on a take. approved: every piece of a shot it shows plays it from now on, in the cut in use; no piece is made
    but for a shot that never had one. Anything else (rejected; pending, a draft again) takes it out of every cut: a piece that played it plays what it played before. Returns the job's
    other takes that left the cut in use."""
    before, me = all_picked(data, sc, jb), cuts.ref(jb, take)
    c, sid = cuts.to_change(data, sc), sc["id"]
    take["verdict"] = cuts.USED if said == PICKED else said
    if said == PICKED:
        cuts.fill(c, sc)
        if not jb.get("shots"):
            its = [p for p in c["left_out"] if not p["shot"] and p["scene"] == sid and any(x.rpartition("/")[0] == jb["id"] for x in p["takes"])]
            for p in its or [cuts.add(c, sid, None)]:
                cuts.point(p, me)
        for x in (s for s in jb.get("shots") or [] if shows(sc, take, s)):
            for p in [*cuts.pieces(c, sid, x), *cuts.left(c, sid, x)] or [cuts.add(c, sid, f"{sid}_{short_id(sc, x)}")]:  # the plan's text alone has it
                cuts.point(p, me)
    else:
        cuts.set_aside(data, me, everywhere=said == "pending")
        c["left_out"] = [p for p in c["left_out"] if p["shot"] or p["takes"]]
    held = all_picked(data, sc, jb)
    return [t for t in before if t is not take and not any(t is x for x in held)]


def takes_of(sc: dict, shot_id: str) -> list[tuple[dict, dict]]:
    """(job, take) of every take of the scene whose file shows the shot, the newest job and take first; none of an archived job."""
    return [(jb, t) for jb in reversed(sc["jobs"]) if not jb.get("archived") for t in reversed(videos(jb)) if shows(sc, t, shot_id) and (filmed(t) or holds(sc, jb, shot_id))]


def choose(p: dict, jb: dict, take: dict) -> None:
    """This piece alone plays the take."""
    cuts.point(p, cuts.ref(jb, take))
    take["verdict"] = cuts.USED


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


def playing(data: dict, sc: dict, p: dict | None) -> tuple[dict, dict] | None:
    """(job, take) of what a piece plays; None: nothing yet, or a take whose file does not show its shot."""
    jid, _, n = str((p or {}).get("take") or "").rpartition("/")
    jb = next((x for x in sc["jobs"] if x["id"] == jid), None) if jid else None
    t = take_of(jb, n) if jb else None
    return (jb, t) if t and shows(sc, t, p["shot"]) else None


def on_the_cut(data: dict, sc: dict, shot_id: str) -> tuple[dict, dict] | None:
    """(job, take) of the take the film shows for a shot: its first piece's; of one left out, what would play were it put back. None: no
    take of it is picked."""
    c = cuts.of(data, sc)
    return next((on for p in (*cuts.pieces(c, sc["id"], shot_id), *cuts.left(c, sc["id"], shot_id)) if (on := playing(data, sc, p))), None)


def shot_job(data: dict, sc: dict, shot_id: str) -> dict | None:
    """The job that carries a shot: that of the take the cut shows for it, else the newest that holds it."""
    if on := on_the_cut(data, sc, shot_id):
        return on[0]
    return next((jb for jb in reversed(rehearsals.runs(sc)) if holds(sc, jb, shot_id)), None)


def carried(data: dict, sc: dict, row: dict) -> tuple[dict, dict | None] | None:
    """A carrier for lay: (job, its picked take or None) of the job that carries a shot, whether or not a take shows it yet."""
    if on := playing(data, sc, row.get("piece")):
        return on
    jb = shot_job(data, sc, row["id"])
    return (jb, picked_take(data, sc, jb)) if jb else None


def plays_it(data: dict, sc: dict, row: dict) -> tuple[dict, dict] | None:
    """The carrier of the cut itself: what the row's piece plays."""
    return playing(data, sc, row.get("piece"))


def newest(sc: dict, shot_id: str, newest_of) -> tuple[dict, dict] | None:
    """(job, take) of the newest take of a shot, picked or not. newest_of(job) -> the take of it that counts, or None."""
    return next(((jb, t) for jb in reversed(rehearsals.runs(sc)) if holds(sc, jb, shot_id) and shows(sc, t := newest_of(jb), shot_id)), None)


def in_use(data: dict, sc: dict, shot_id: str) -> tuple[dict, dict] | None:
    """(job, take) of the version in use for a shot: what the cut shows of it, else its newest video. None: it has none."""
    return on_the_cut(data, sc, shot_id) or newest(sc, shot_id, lambda jb: next(reversed(videos(jb)), None))


def off_the_cut(data: dict, sc: dict, jb: dict, t: dict, laid: set[str]) -> str | None:
    """Why a picked take whose file plays is not on the cut; None: its job (laid: the jobs with a piece there) has another
    piece on it."""
    if not jb.get("shots"):
        return "its take names no shots"
    if not any(p["take"] == cuts.ref(jb, t) for p in cuts.pieces(cuts.of(data, sc), sc["id"])):
        return "its shots are left out of the cut"
    return None if jb["id"] in laid else "its shots have no times, or other shots lie over them"


def _timed(shots: list[dict]) -> list[str]:
    """The ids of the shots with a time, in the plan's order."""
    return [s for _, s in sorted((range_of(s), s["id"]) for s in shots if range_of(s))]


def lined(data: dict, sc: dict, shots: list[dict]) -> list[dict]:
    """The pieces of the shots with a time in the order the cut plays them (cuts.placed). A shot only the plan's text has is there too, as a piece
    with no id (settle gives it one)."""
    c, plan = cuts.of(data, sc), _timed(shots)
    names, aside = {short_id(sc, s) for s in plan}, [*c["left_out"], *c["gone"]]
    return [p for p in cuts.placed(c, sc["id"], plan) if short_id(sc, p["shot"]) in names and not cuts.is_one(p, aside)]


def settle(data: dict, sc: dict, shots: list[dict]) -> None:
    """Before a piece is changed by hand: every shot with a time has its piece, in the order the cut plays, and every voice and sound goes with the one
    it plays under."""
    cuts.settle(cuts.to_change(data, sc), sc["id"], _timed(shots))
    c = cuts.of(data, sc)
    ids = {p["id"] for k in ("pieces", "left_out", "gone") for p in c[k]}
    for x in cuts.sounds(data, sc):
        if not x.get("piece") and not x.get("held") and (x.get("step") or {}).get("piece") not in ids:  # follow finds those for theirs
            hang(data, sc, shots, x, at_s(x))


def left_off(data: dict, sc: dict, shots: list[dict]) -> set[str]:
    """The ids of the shots the director left out of the cut."""
    off = {short_id(sc, p["shot"]) for p in cuts.left(cuts.of(data, sc), sc["id"])}
    return {s["id"] for s in shots if short_id(sc, s["id"]) in off}


def by_hand(data: dict, sc: dict) -> bool:
    """Whether the director moved a shot on the cut, left one out or used one twice."""
    c = cuts.of(data, sc)
    return sc["id"] in c["arranged"] or bool(cuts.left(c, sc["id"]))


# --------------------------------------------------------------------------- which part of its take a piece plays
MOMENT_S = 0.05  # a time this close is the same


def begins(data: dict, sc: dict, shots: list[dict], p: dict) -> float:
    """Where in its take's file a piece starts; 0 when no take plays for it or its place in the file is not known."""
    return (source_of(data, sc, shots, p) or (0.0,))[0]


def starts_at(sc: dict, jb: dict, t: dict, shots: list[dict], shot_id: str) -> float | None:
    """Where in a take's file a shot starts, before any trim; None: not known."""
    return (filmed(t) or to_film(sc, jb, shots)).starts(sc).get(short_id(sc, shot_id))


def in_part(at: float, start: float, end: float) -> bool:
    """Whether a moment of a file lies in the part of it from start to end that plays; one that begins within MOMENT_S of the end is cut off."""
    return start - MOMENT_S <= at < end - MOMENT_S


def source_of(data: dict, sc: dict, shots: list[dict], p: dict) -> tuple[float, float] | None:
    """(start, end) in its take's file of what a piece plays; None: no take plays for it, or its place in the file is not known."""
    if not (on := playing(data, sc, p)):
        return None
    if tr := cuts.trim(p):
        return tr["in_s"], tr["out_s"]
    row = next((r for s in shots if short_id(sc, s["id"]) == short_id(sc, p["shot"]) and (r := range_of(s))), None)
    at = starts_at(sc, *on, shots, p["shot"])
    return (at, base.num(round(at + played_s(data, sc, p, row[1] - row[0]), 6))) if row and at is not None else None


def moments(data: dict, sc: dict, shots: list[dict]) -> list[tuple[str, str, float, float, float]]:
    """(piece, shot, start, end, where in its file it starts) as the cut plays them."""
    return [(s["piece"]["id"], s["id"], *r, begins(data, sc, shots, s["piece"])) for s in arranged(data, sc, shots) if (r := range_of(s))]


def played_s(data: dict, sc: dict, p: dict, planned: float) -> float:
    """How long a piece is on the cut: as it was trimmed, else as planned and never longer than its take has the shot."""
    if not (on := playing(data, sc, p)):
        return planned
    if tr := cuts.trim(p):
        return base.num(round(tr["out_s"] - tr["in_s"], 6))
    return min(planned, dict(filmed(on[1]).short(sc)).get(short_id(sc, p["shot"])) or planned)


def arranged(data: dict, sc: dict, shots: list[dict]) -> list[dict]:
    """The shots as the cut plays them, each with its `piece`: one after the other, each as long as it is planned and filmed (played_s),
    without those left out; a shot that is used twice is there twice. The plan and the runs keep their own times: a shot planned longer after its take
    was picked plays as it was filmed until another take is picked, one planned shorter ends sooner. Those with no time are in it only while
    nothing differs from the plan."""
    line, timed = lined(data, sc, shots), {short_id(sc, s["id"]): range_of(s) for s in shots if range_of(s)}
    by = {short_id(sc, s["id"]): s for s in shots}
    long = [played_s(data, sc, p, b - a) for p in line for a, b in [timed[short_id(sc, p["shot"])]]]
    as_planned = [short_id(sc, p["shot"]) for p in line] == [x for _, x in sorted((r, k) for k, r in timed.items())]
    if as_planned and all(abs(n - (b - a)) < 1e-6 for p, n in zip(line, long) for a, b in [timed[short_id(sc, p["shot"])]]):
        its = {short_id(sc, p["shot"]): p for p in line}
        c = cuts.of(data, sc)
        return [{**s, "piece": its.get(short_id(sc, s["id"])) or next(iter(cuts.pieces(c, sc["id"], s["id"])), None)} for s in shots]
    out, at, planned = [], min(r[0] for r in timed.values()), None
    for p, n in zip(line, long):
        a, b = timed[short_id(sc, p["shot"])]
        if as_planned:  # what the plan leaves empty between two shots, or lays over each other, stays so
            at += a - (a if planned is None else planned)
        out.append({**by[short_id(sc, p["shot"])], "range_s": [base.num(round(x, 6)) for x in (at, at + n)], "piece": p})
        at, planned = at + n, b
    return out


def left_over(data: dict, sc: dict, shots: list[dict], older: list[dict]) -> list[dict]:
    """The shots the plan no longer names, at their times on the cut: they move along with what stands before them, as the plan's do.
    None once the director moved or left out a shot."""
    if by_hand(data, sc):
        return []
    ends = sorted((p[1], r[1]) for s, x in zip(sorted((s for s in shots if range_of(s)), key=lambda s: range_of(s)[0]),
                                               sorted((s for s in arranged(data, sc, shots) if range_of(s)), key=lambda s: range_of(s)[0]))
                  if (p := range_of(s)) and (r := range_of(x)))
    out, c = [], cuts.of(data, sc)
    for s in older:
        if r := range_of(s):
            by = next((played - planned for planned, played in reversed(ends) if planned <= r[0] + 1e-6), 0)
            out.append({**s, "range_s": [base.num(round(x + by, 6)) for x in r], "piece": next(iter(cuts.pieces(c, sc["id"], s["id"])), None)})
    return out


# --------------------------------------------------------------------------- the laid sounds
def at_s(x: dict) -> float:
    """The stored start of a sound; 0 for one that was edited by hand into no number."""
    t = x.get("at_s")
    return t if isinstance(t, (int, float)) and not isinstance(t, bool) else 0


def _heard_from(data: dict, sc: dict, shots: list[dict]) -> list[tuple[dict, float]]:
    """(a sound laid on the scene, when it starts on the scene's clock)."""
    laid = cuts.sounds(data, sc)
    start = {s["piece"]["id"]: r[0] for s in arranged(data, sc, shots) if (r := range_of(s))} if any(x.get("piece") for x in laid) else {}
    return [(x, base.num(round(max(0.0, start.get(x["piece"], 0) + at_s(x)), 6)) if x.get("piece") else at_s(x)) for x in laid]


def sound_times(data: dict, sc: dict, shots: list[dict]) -> dict[str, float]:
    """{the id of a sound laid on the scene: when it starts, on the scene's clock}."""
    return {x["id"]: t for x, t in _heard_from(data, sc, shots)}


def sounds(data: dict, sc: dict, shots: list[dict]) -> list[dict]:
    """The sounds laid on a scene as it has them: called a01, at_s on its clock."""
    return [{**{k: v for k, v in x.items() if k not in ("piece", "held", "step")}, "id": cuts.sound_name(x), "at_s": t}
            for x, t in _heard_from(data, sc, shots)]


def hang(data: dict, sc: dict, shots: list[dict], x: dict, t: float) -> None:
    """The sound starts at t of the scene, and goes with the piece that plays there; a song goes with none."""
    for k in ("piece", "held", "step"):
        x.pop(k, None)
    x["at_s"] = base.num(t)
    row = next((s for s in arranged(data, sc, shots) if (r := range_of(s)) and r[0] - 1e-6 <= t < r[1] - 1e-6), None) if x.get("kind") != "song" else None
    if row and row["piece"]["id"]:
        x["piece"], x["at_s"] = row["piece"]["id"], base.num(round(t - row["range_s"][0], 6))


def let_go(c: dict, off: list[dict], at: dict[str, float]) -> None:
    """Pieces leave the cut: a sound under one stays where it is, and is under it again when it comes back, unless it was moved since."""
    ids = {p["id"] for p in off}
    for x in c["sounds"]:
        if x.get("piece") in ids:
            x["held"] = {"piece": x.pop("piece"), "at_s": x["at_s"]}
            x["at_s"] = at.get(x["id"], x["at_s"])


def _shift(c: dict, p: dict, by: float, but=()) -> None:
    """The start of a piece in its file moved: the sounds that lie under it, or did when it was left out, keep their moment in the picture. but: the ids
    of those that do not move."""
    for x in [x for x in c["sounds"] if x["id"] not in but] if by else ():
        for at in (x, x.get("held") or {}, x.get("step") or {}):
            if at.get("piece") == p["id"]:
                at["at_s"] = base.num(round(at_s(at) + by, 6))


def follow(data: dict, sc: dict, before: list[tuple], after: list[tuple]) -> None:
    """When what the cut plays changes (before, after: moments): a sound under a piece whose start in its file moved keeps its moment in the
    picture, one that was in step with a piece (`step`) goes under it again when it plays, and stays where it is when it is left out. So do the scene's notes. A note under a shot that is gone from the cut stays where it is; one whose moment is trimmed off
    stays in step with the shot. Both keep whose they were ("under"), so they find their moment again with it, unless moved by hand since."""
    was, first = {x[0]: x for x in before if x[0]}, {}
    for x in after:
        first.setdefault(x[1], x)
        if x[0] in was:
            _shift(cuts.of(data, sc), {"id": x[0]}, was[x[0]][4] - x[4])
    c = cuts.of(data, sc)
    for x in cuts.sounds(data, sc):
        for key in ("pieces", "left_out") if x.get("step") else ():
            if any(p["id"] == x["step"]["piece"] for p in c[key]):
                x.update(x.pop("step") if key == "pieces" else {"held": x.pop("step")})
                break
    now = {x[0]: x for x in after if x[0]}
    for thing in sc.get("notes") or []:
        t = thing.get("t") if isinstance(thing, dict) else None
        if not isinstance(t, (int, float)) or isinstance(t, bool):
            continue
        held = thing.pop("under", None)
        if held and held["t"] == t:
            piece, shot, src = held.get("piece"), held["shot"], held["src_s"]
        elif x := next((x for x in before if x[2] - 1e-6 <= t < x[3] - 1e-6), None):
            piece, shot, src = x[0], x[1], x[4] + t - x[2]
        else:
            continue
        y = now.get(piece) or first.get(shot)
        if y:
            thing["t"] = base.num(round(max(0.0, y[2] + src - y[4]), 3))
        if not y or not y[2] - 1e-3 <= y[2] + src - y[4] < y[3] - 1e-3:
            thing["under"] = {"shot": shot, **({"piece": piece} if piece else {}), "src_s": base.num(round(src, 6)), "t": thing["t"]}


# --------------------------------------------------------------------------- changed by hand
STEPS = ("earlier", "later", "off", "on", "again", "take", "planned", "trim", "whole", "sound")
TRIM_LEAST_S = 0.1  # a shot plays at least this long


def _own_order(c: dict, sc: dict, shots: list[dict]) -> None:
    """Whether the scene's order, with what is left out where it stood, is the director's, or its plan's again."""
    plan = [short_id(sc, s) for s in _timed(shots)]
    row = cuts.placed(c, sc["id"], _timed(shots)) if sc["id"] in c["arranged"] else cuts.line(c, sc["id"])
    c["arranged"] = [x for x in c["arranged"] if x != sc["id"]]
    if [x for p in row if (x := short_id(sc, p["shot"])) in plan and not cuts.is_one(p, c["gone"])] != plan:
        c["arranged"].append(sc["id"])


def arrange(data: dict, sc: dict, shots: list[dict], step: str, p: dict | None) -> bool:
    """One change of the cut by hand, of one piece (on: one of left_out), once settle was called; whether it changed anything. planned: as the plan has
    it again, the trims of its pieces too."""
    c, sid, at = cuts.to_change(data, sc), sc["id"], sound_times(data, sc, shots)
    shown = lined(data, sc, shots)
    if step == "planned":
        extra = [x for i, x in enumerate(shown) if any(short_id(sc, y["shot"]) == short_id(sc, x["shot"]) for y in shown[:i])]
        back = cuts.left(c, sid)
        trimmed = [x for x in (*shown, *back) if cuts.trim(x)]
        if not trimmed and not extra and not back and sid not in c["arranged"]:
            return False
        let_go(c, extra, at)
        for x in extra:
            cuts.take_out(c, x)
        start = {x["id"]: begins(data, sc, shots, x) for x in back}  # of those that play, follow moves the sounds
        for x in trimmed:
            cuts.set_trim(x, None)
        for x in back:
            _shift(c, x, start[x["id"]] - begins(data, sc, shots, x))
            cuts.put_back(c, x)
        c["arranged"] = [x for x in c["arranged"] if x != sid]
        cuts.settle(c, sid, _timed(shots))
        return True
    if step == "on":
        cuts.put_back(c, p)
    elif step == "off":
        let_go(c, [p], at)
        cuts.leave_out(c, p)
    elif step == "again":
        new = cuts.add(c, sid, p["shot"], [p["take"]] if p["take"] else [], p)
        cuts.set_trim(new, cuts.trim(p))
        cuts.set_mix(new, **cuts.heard_as(p))
    else:
        i = next(k for k, x in enumerate(shown) if x is p) + (1 if step == "later" else -1)
        if not 0 <= i < len(shown):
            return False
        row = [shown[i] if x is p else p if x is shown[i] else x for x in cuts.line(c, sid)]
        cuts.store(c, sid, row)
    _own_order(c, sc, shots)
    return True


def _given(data: dict, sc: dict, jb: dict) -> dict | None:
    """The run's take that the cut plays, or, where a newer run plays in its place, the one its shots were given last."""
    own = {cuts.ref(jb, t): t for t in jb["takes"] if t.get("verdict") != "rejected"}
    last = [own[x[-1]] for p in cuts.line(cuts.of(data, sc), sc["id"]) if (x := [y for y in p["takes"] if y in own])]
    return picked_take(data, sc, jb) or max(last, key=lambda t: t.get("n") or 0, default=None)


def undone(was: dict, data: dict, changes: list[dict], later: list[dict], old: bool, shots_of) -> None:
    """What an Undo leaves to do on the cut once the changes are put back (data; was: the ledger before) and every piece plays what it should: a sound
    keeps its moment in the picture when a trim went back, and one whose piece went starts when it did. So does every sound when the save is from before
    a film held its cut (old): then only what the save said of a sound moved it.
    later: as for cuts.free_then; shots_of(ledger data, scene) -> its shots, as arranged takes them."""
    scenes = {sc["id"]: sc for sc in was["scenes"]}
    trims = {tuple(c["path"][:len(c["path"]) - len(at)]) + (at[1],) for c in changes if (at := cuts.inside(c["path"]))[2:3] == ["trims"]}
    starts, free, judge = cuts.old_starts(changes), cuts.free_then(was, changes, later), cuts.still_arranged(was, changes, later)
    back = {c["path"][3] for c in changes if c["path"][0] == "scenes" and c["path"][2:3] == ["shots"] and len(c["path"]) == 4 and "after" not in c} if old else set()
    for c, own in cuts.every(data):
        for sc in own:
            then = scenes.get(sc["id"])
            c0 = next((x for x, xs in cuts.every(was) if x["id"] == c["id"] and any(y is then for y in xs)), None) if then else None
            at = ("films", sc.get("film"), "cuts", c["id"]) if cuts.film_of(data, sc) else ("scenes", sc["id"], "cut")
            if c0 is None:
                continue
            now, before = cuts.seen_as(data, c), cuts.seen_as(was, c0)
            its = [(p, q) for p in cuts.line(c, sc["id"]) if (*at, p["id"]) in trims for q in cuts.line(c0, sc["id"]) if p["id"] == q["id"] and p["take"] == q["take"]]
            if its:
                shots, shots0 = shots_of(data, sc), shots_of(was, then)
                for p, q in its:
                    _shift(c, p, begins(before, then, shots0, q) - begins(now, sc, shots, p), cuts.let_go_or_back(changes))
            for x in [x for x in c["sounds"] if x["id"].split("/")[0] == sc["id"] and (*at, "sounds", x["id"]) in free]:
                hang(now, sc, shots_of(data, sc), x, free[(*at, "sounds", x["id"])])
            if (list(at), sc["id"]) in judge:
                _own_order(c, sc, shots_of(data, sc))
            told = {tuple(k["path"][-2:]): k for k in changes if tuple(k["path"][:-2]) == (*at, "sounds")}
            hung = {x["id"]: told.get((x["id"], "at_s"), {}).get("before", x["at_s"]) for x in c0["sounds"] if "before" not in told.get((x["id"], "piece"), {"before": 0})}
            for x, t in _heard_from(now, sc, shots_of(data, sc)) if hung else ():  # the save only put it under the piece it played under anyway
                if x["id"] in hung and x.get("piece") and abs(hung[x["id"]] - t) < 1e-6:
                    x["at_s"] = hung[x["id"]]
                    del x["piece"]
            its = {p["id"] for p in c["pieces"]}
            if not old and all(x.get("piece") in (None, *its) for x in cuts.sounds(now, sc)):
                continue
            for p in cuts.line(c, sc["id"]):  # a shot that is back plays what its runs play for the others of theirs
                if p["shot"] in back and not p["takes"]:
                    runs = [cuts.ref(jb, t) for jb in rehearsals.runs(sc) if holds(sc, jb, p["shot"]) and shows(sc, t := _given(now, sc, jb), p["shot"])]
                    if runs:
                        p["takes"], p["take"] = runs, runs[-1]
            names = {jb["id"] for jb in sc["jobs"] if jb.get("shots")}
            c["left_out"] = [p for p in c["left_out"] if p["shot"] or p["scene"] != sc["id"] or str(p["take"]).rpartition("/")[0] not in names]
            shots, heard_ = shots_of(data, sc), sound_times(before, then, shots_of(was, then))
            for x, t in _heard_from(now, sc, shots):
                to = starts.get(x["id"], heard_.get(x["id"]))
                if isinstance(to, (int, float)) and (abs(to - t) > 1e-6 if old else x.get("piece") not in (None, *its)):
                    hang(now, sc, shots, x, to)


def lay(data: dict, sc: dict, shots: list[dict], older: list[dict] = (), carrier=plays_it) -> list[dict]:
    """The scene's picture, laid piece by piece: [{job, take, start_s, end_s, in_s, lead_s, tail_s, mix, shots}] in order, on the scene's clock, none
    over another. The one answer to which take is where: Cut, the edit list, the timeline and the strip read it.
    shots: {id, range_s} of the plan (else the ledger's own); older: shots the plan no longer names, laid only where
    no shot of the plan is carried. carrier(data, sc, a row of arranged) -> (job, take) | None. A take's file holds its shots one after
    the other, so a shot starts in it (in_s) after those before it: as kept with the take, else as the job's shots stand; one
    that was trimmed starts where the director set it.
    Neighbouring shots that also follow each other in the file are one. Where two shots share a time, the one that
    starts first has it. Shots moved or left out on the cut are laid as arranged() has them, and then alone."""
    laid, played = [], arranged(data, sc, shots)
    for group in (played, left_over(data, sc, shots, list(older))):
        for (a, b), sid, row in sorted(((r, s["id"], s) for s in group if (r := range_of(s))), key=lambda x: x[:2]):
            if not (got := carrier(data, sc, row)):
                continue
            starts = (filmed(got[1]) or to_film(sc, got[0], [*shots, *older])).starts(sc)
            tr = cuts.trim(row["piece"]) if row.get("piece") and got[1] and row["piece"]["take"] == cuts.ref(*got) else {}
            mixed = cuts.heard_as(row["piece"]) if row.get("piece") and got[1] and row["piece"]["take"] == cuts.ref(*got) else {}
            begins_ = tr["in_s"] if tr else starts.get(short_id(sc, sid))
            if begins_ is None:
                continue
            free = [(a, b)]
            for x in laid:
                free = [(s, e) for lo, hi in free for s, e in ((lo, min(hi, x["start_s"])), (max(lo, x["end_s"]), hi))
                        if e - s > 1e-6]
            laid += [{"job": got[0], "take": got[1], "start_s": s, "end_s": e, "in_s": begins_ + s - a, "shots": [sid],
                      "lead_s": tr.get("lead_s") or 0 if s == a else 0, "tail_s": tr.get("tail_s") or 0 if e == b else 0,
                      "mix": {k: v for k, v in mixed.items() if not (k == "fade_in_s" and s != a or k == "fade_out_s" and e != b)}} for s, e in free]
    out = []
    for x in sorted(laid, key=lambda x: x["start_s"]):
        last = out[-1] if out else None
        if last and last["job"] is x["job"] and last["take"] is x["take"] and abs(last["end_s"] - x["start_s"]) < 1e-3 \
                and abs(last["in_s"] + x["start_s"] - last["start_s"] - x["in_s"]) < 1e-3 and not last["tail_s"] and not x["lead_s"] and _as_one(last["mix"], x["mix"]):
            last["end_s"], last["tail_s"] = x["end_s"], x["tail_s"]
            last["shots"] += [s for s in x["shots"] if s not in last["shots"]]
        else:
            out.append(x)
    return [{**x, **{k: base.num(round(x[k], 6)) for k in ("start_s", "end_s", "in_s")}} for x in out]


def _as_one(a: dict, b: dict) -> bool:
    """Whether two stretches of one file are heard as one: as loud, and neither comes or goes."""
    return a == b and not any(k in a for k in mix.FADES)


def heard(pieces: list[dict], length: float, swells: list[dict] = ()) -> list[dict]:
    """The takes' own sound where it is not simply heard with its picture as its file has it: [{job, take, start_s, end_s, in_s, of: the pieces it
    is the sound of, how it is heard (mix.KEYS), swells: [[start, end, dB, line]]}], on the scene's clock and inside it. swells: where a version is louder or
    quieter for a line it says (spoken.swells), on its file's clock. One file that would lie over itself in step is heard
    once; where its two stretches are not heard alike, the later one has the time they share."""
    def within(x: dict, start: float, in_s: float, end: float) -> list[list]:
        ref, by = cuts.ref(x["job"], x["take"]) if x["take"] else None, start - in_s
        its = [(max(start, s["from_s"] + by), min(end, s["to_s"] + by), s) for s in swells if s["take"] == ref]
        return [[base.num(round(a, 6)), base.num(round(b, 6)), s["gain_db"], s["line"]] for a, b, s in its if b > a]
    out = []
    for i, x in enumerate(pieces):
        lead, tail = min(x["lead_s"], x["in_s"], x["start_s"]), x["tail_s"]
        a, b = x["start_s"] - lead, min(length, x["end_s"] + tail)
        row = {"job": x["job"], "take": x["take"], "start_s": a, "end_s": b, "in_s": x["in_s"] - lead, "of": [i], "own": not lead and not tail and not x["mix"] and not within(x, a, x["in_s"] - lead, b), "mix": x["mix"]}
        near = [y for y in out if y["take"] is x["take"] and y["take"] and abs((y["in_s"] - y["start_s"]) - (row["in_s"] - a)) < 1e-3
                and a <= y["end_s"] + 1e-6 and b >= y["start_s"] - 1e-6 and not (y["own"] and row["own"])]
        same = next((y for y in near if _as_one(y["mix"], row["mix"])), None)
        for y in near if not same and not row["mix"].get("mute") else ():
            if y["end_s"] > a + 1e-6 and not y["mix"].get("mute"):
                y.update(end_s=max(y["start_s"], a), own=False)
        if same:
            if a < same["start_s"]:
                same["start_s"], same["in_s"] = a, row["in_s"]
            same.update(end_s=max(same["end_s"], b), own=False, of=[*same["of"], i])
        elif b > a:
            out.append(row)
        else:  # nothing of it is heard
            out.append({**row, "end_s": a, "own": False})
    return [{**{k: base.num(round(v, 6)) if k.endswith("_s") else v for k, v in x.items() if k not in ("own", "mix")}, **mix.of(x["mix"]),
             "swells": within(x, x["start_s"], x["in_s"], x["end_s"])}
            for x in out if not x["own"]]


# --------------------------------------------------------------------------- standing
def replacing(data: dict, sc: dict, jb: dict) -> list[str]:
    """The shots (short ids) an open replacement would take over: it is newer than the job that carries them, and no take
    of it is picked yet."""
    if jb.get("archived") or jb.get("rehearses") or picked_take(data, sc, jb):
        return []
    older = {x["id"] for x in sc["jobs"][:next(i for i, x in enumerate(sc["jobs"]) if x is jb)]}
    return [short_id(sc, s) for s in jb.get("shots") or [] if (on := on_the_cut(data, sc, s)) and on[0]["id"] in older]


def stands_on(data: dict, sc: dict) -> list[dict]:
    """The jobs the scene stands on, in their order: the one that carries each shot (shot_job). The others are history
    or tries. A scene whose jobs name no shot stands on those cut from the blockout in use, else on them all."""
    ids = dict.fromkeys([sh["id"] for sh in sc["shots"]] + [s for jb in sc["jobs"] for s in jb.get("shots") or []])
    live = {jb["id"] for s in ids if (jb := shot_job(data, sc, s))}
    arts = sc.get("artifacts")
    bo = base.current(arts.get("blockout")) if isinstance(arts, dict) else None
    unnamed = [jb for jb in sc["jobs"] if not jb.get("shots") and not jb.get("archived")]
    cut = [jb for jb in unnamed if bo and (jb.get("clip") or {}).get("blockout") == bo["v"]]
    return [jb for jb in sc["jobs"] if jb["id"] in live] or cut or unnamed


def standing(data: dict, sc: dict) -> list[dict]:
    """What is out of date is asked of these, none of them history: the jobs the scene stands on, the open replacements,
    those that name no shot, and the rehearsals of one the scene stands on. None is archived."""
    live = {jb["id"] for jb in stands_on(data, sc)}
    live |= {jb["id"] for jb in sc["jobs"] if not jb.get("shots") or replacing(data, sc, jb)}
    return [jb for jb in sc["jobs"] if not jb.get("archived") and (jb["id"] in live or jb.get("rehearses") in live)]
