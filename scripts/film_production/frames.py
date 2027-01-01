"""A frame of the clip a shot came from: a picture of the library that gives the shot's framing and poses to a take whose model takes one (casting.py, role `framing`).

The entry's `frame` is {clip: the video's rNNN, t: the second of the clip, shot: the shot's id}. It is the clip's own picture at the clip's own size, with nothing drawn on it,
in <world>/refs/frames/. Which stretch of which clip a shot came from is core/clip_origin.py's to say. `fp` is the ledger module, handed in by the caller. Stdlib only."""
from __future__ import annotations

import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from film_production.core import clip_origin, clock, cut, files as files_, names, shelf
from film_production.core.paid import PAID
from film_production.core.paid_model import FRAMING

FOLDER = "refs/frames"
ROUND = 0.001  # a frame holds its second to three decimals, a stretch may have more


# ----------------------------------------------------------------------------- the frames that are there
def _holds(came: dict, e: dict) -> bool:
    """Whether a library entry is a frame its shot has: a picture out of the stretch of the clip that the shot comes from now (came: clip_origin.of_scene of the shot's scene).
    One pulled before the shot was laid out anew, or of a shot that is gone, is a picture of the library like any other."""
    f = e.get("frame") or {}
    clip, a, b = came.get(f.get("shot")) or (None, 0, 0)
    return e.get("kind") == "image" and clip is not None and f["clip"] == clip and a - ROUND <= f["t"] <= b + ROUND


def of_shots(L, sc: dict, shots: list[str], came: dict | None = None) -> list[dict]:
    """The frames these shots of a scene have, in the shots' order, then by their seconds. came: which clip each shot comes from, where the caller has read it."""
    at = {s: i for i, s in enumerate(shots)}
    mine = [e for e in L.data.get("library") or [] if (e.get("frame") or {}).get("shot") in at]
    if mine and came is None:
        came = clip_origin.of(L, sc)[1]
    return sorted((e for e in mine if _holds(came, e)), key=lambda e: (at[e["frame"]["shot"]], e["frame"]["t"]))


def standing(L, entries: list[dict]) -> set[str]:
    """Which of these library entries are still a frame of the shot they were pulled for, by their ids."""
    out = set()
    for sc in L.data["scenes"] if any(e.get("frame") for e in entries) else []:
        if shots := {e["frame"]["shot"] for e in entries if e.get("frame")} & {sh["id"] for sh in sc["shots"]}:
            out |= {e["id"] for e in of_shots(L, sc, list(shots))}
    return out & {e["id"] for e in entries}


def short(data: dict, shot: str) -> str:
    """A shot's id without its scene's."""
    return next((shot.removeprefix(f"{sc['id']}_") for sc in data["scenes"] if any(sh["id"] == shot for sh in sc["shots"])), shot)


# ----------------------------------------------------------------------------- a new one
class _Pull:
    """One frame as it is worked out, before anything is written: its `frame`, the clip's file, and the entry that holds it already."""

    def __init__(self, fp, L, sc: dict, shot: dict, came: list | None, at: float | None, clips: dict):
        from film_production import clip_layout as cl  # it loads ffmpeg's side, which no other command needs
        sid, span = shot["id"], cut.range_of(shot)
        if came is None:
            raise fp.refusal(f"Shot {sid} came from no clip, so there is no frame of it. Lay its scene out from a clip in 3D Blockout first.")
        if not all(map(shutil.which, ("ffmpeg", "ffprobe"))):
            raise fp.refusal("ffmpeg is not on this PC, so no frame can be pulled. Install it, then pull again.")
        rid, a, b = came
        part = 0.5
        if at is not None:
            if span is None:
                raise fp.refusal("This shot has no time yet: give it its start and end first.", f"fp shot {L.cli} {sc['id']} set {sid} --range A B")
            if not span[0] <= at <= span[1]:
                raise fp.refusal(f"{clock.num(at)} s is outside shot {sid}, which is from {clock.num(span[0])} to {clock.num(span[1])} s of its scene.")
            part = (at - span[0]) / (span[1] - span[0])
        try:
            if rid not in clips:
                file = cl.clip_of(L, rid)[0]
                clips[rid] = file, cl.frame_s(file)
            self.file, one = clips[rid]
        except cl.No as exc:
            raise fp.refusal(str(exc)) from None
        self.t = clock.num(max(a, min(a + part * (b - a), b - one)))  # a stretch ends where the next shot's first frame is
        self.frame = {"clip": rid, "t": self.t, "shot": sid}
        self.entry = next((e for e in of_shots(L, sc, [sid], {sid: came}) if e["frame"] == self.frame), None)
        self.there = self.entry is not None and fp.picture_there(L, shelf.path(self.entry))

    def draw(self) -> bytes:
        from film_production import clip_layout as cl
        with tempfile.TemporaryDirectory(prefix="barsheet-frame-") as tmp:
            f = Path(tmp).resolve() / "frame.png"
            cl.still_of(self.file, self.t, f, "scale=iw*sar:ih,setsar=1")
            if not f.is_file():
                raise cl.No(f"The clip {self.frame['clip']} has no picture at {self.t} s.")
            return f.read_bytes()

    def keep(self, fp, L, sc: dict, png: bytes) -> dict:
        """The frame as a file and as its library entry: a new one, or the one whose file was gone."""
        clip, sid, lib = self.frame["clip"], self.frame["shot"], L.data["library"]
        f = Path(L.dir) / FOLDER / f"{sid}_{round(self.t * 1000):06d}.png"
        if any(e is not self.entry and shelf.path(e) == fp.store_path(L, f) for e in lib):  # the same second of another clip
            f = f.with_name(f"{f.stem}_{clip}.png")
        f.parent.mkdir(parents=True, exist_ok=True)
        files_.swap_in(f, png)
        if self.entry is not None:
            fp.library_file(L, lib, self.entry, f)
            return self.entry
        entry, which = fp.library_add(L, f), short(L.data, sid)
        entry.update(name=f"Frame of {which} at {self.t} s", tags=[names.shot_mark(sid)], scenes=[sc["id"]], frame=self.frame,
                     about=f"A frame of {fp.find_ref(L.data, clip).get('name') or clip} at {self.t} s: the framing and poses of shot {which}.")
        return entry


def _drawn(fp, pulls: list[_Pull]) -> list:
    """The picture of each, or the sentence that says why there is none."""
    from film_production import clip_layout as cl

    def one(x: _Pull):
        try:
            return x.draw()
        except cl.No as exc:
            return str(exc)
    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(one, pulls))


def _can_send(fp, L, sc: dict, entries: list[dict]) -> None:
    """Say which takes could send them now. None gets one by itself: a prompt that is written does not name it."""
    new = {("frame", e["id"]) for e in entries}
    for jb in sc["jobs"]:
        if not jb.get("archived") and new & set(fp.casting.unsent(fp, L, sc, jb)):
            print(f"take {jb['id']} can send {'it' if len(entries) == 1 else 'them'}: fp job {L.cli} {sc['id']} ref {jb['id']} fill")


def _taker(fp, sc: dict, jid: str, came: dict) -> dict:
    """The take a pull is to attach to: its model takes such a picture, and a shot of it came from a clip."""
    job = next((jb for jb in sc["jobs"] if jb["id"] == jid), None)
    if job is None:
        raise fp.UserError(f"scene {sc['id']} has no take {jid}")
    if not (job.get("target") in PAID and PAID[job["target"]].takes_framing):
        raise fp.refusal(f"The model of take {jid} takes no picture for a shot's framing and poses. Choose {' or '.join(m.name for m in PAID.values() if m.takes_framing)} for it first.")
    if not set(job.get("shots") or []) & set(came):
        raise fp.refusal(f"No shot of take {jid} came from a clip, so there is no frame of it. Lay its scene out from a clip in 3D Blockout first.")
    return job


def _send(fp, L, sc: dict, job: dict, entries: list[dict]) -> tuple[str, str]:
    """Have the take send these frames for their framing: one it does not send is attached, also one that was left out by hand, and one it sends in another role gets this one.
    (what to add to the save's line, a notice), "" where there is none."""
    sent, wanted, turned = {}, [], []
    for r in job.get("refs") or []:
        sent.setdefault(r.get("ref"), []).append(r)
    for e in entries:
        refs = sent.get(e["id"]) or []
        if not refs:
            wanted.append(("frame", e["id"]))
        elif all(r["role"] != FRAMING for r in refs):
            turned.append(f"job {job['id']} ref {e['id']} set: {FRAMING} (was {refs[0]['role']})")
            refs[0].update(role=FRAMING, at_s=None)
    done = fp.casting.hand_on(fp, L, sc, job, wanted) if wanted or turned else []
    return "; ".join([*turned, *([f"job {job['id']} sends {', '.join(done)}"] if done else [])]), (
        f"Take {job['id']} sends as many pictures as its model takes, so not every frame is attached." if len(done) < len(wanted) else "")


def cmd_one(fp, L, sc: dict, shot: dict, at: float | None, jid: str | None = None) -> int:
    """fp shot P SCENE frame SHOT [--at S] [--take JID]: the frame at a second of the scene's clock, or of the shot's middle, and with --take attached to that take."""
    came = clip_origin.of(L, sc)[1]
    job = jid and _taker(fp, sc, jid, came)
    if job and shot["id"] not in (job.get("shots") or []):
        raise fp.refusal(f"Shot {shot['id']} is not one of take {jid}'s.")
    x = _Pull(fp, L, sc, shot, came.get(shot["id"]), at, {})
    entry, pulled = x.entry, ""
    if not x.there:
        png = _drawn(fp, [x])[0]
        if isinstance(png, str):
            raise fp.refusal(png)
        entry = x.keep(fp, L, sc, png)
        pulled = f"library {entry['id']} pulled: the frame of {shot['id']} at {x.t} s of {x.frame['clip']}"
    sends, full = _send(fp, L, sc, job, [entry]) if job else ("", "")
    if said := "; ".join(filter(None, (pulled, sends))):
        L.save(said)
    if pulled:
        print(f"{pulled}: {shelf.path(entry)}")
    else:
        print(f"library {entry['id']} is the frame of {shot['id']} at {x.t} s already: {shelf.path(entry)}")
    if sends:
        print(fp.desk_event(sends))
    if full:
        print(f"notice: {full}")
    if pulled:
        _can_send(fp, L, sc, [entry])
    return 0


def cmd_all(fp, L, sc: dict, jid: str | None = None) -> int:
    """fp shots P SCENE frames [--take JID]: the middle frame of every shot that came from a clip and has none yet, as one save. With --take: of that take's shots,
    and every frame of them that it does not send is attached to it."""
    came, clips, pulls, said, made, failed = clip_origin.of(L, sc)[1], {}, {}, {}, [], []
    job = jid and _taker(fp, sc, jid, came)
    shots = [sh for sh in sc["shots"] if not job or sh["id"] in (job.get("shots") or []) and sh["id"] in came]
    for sh in shots:
        if has := next((e for e in of_shots(L, sc, [sh["id"]], came) if fp.picture_there(L, shelf.path(e))), None):
            said[sh["id"]] = f"not pulled: library {has['id']} is a frame of it already"
            continue
        try:
            pulls[sh["id"]] = _Pull(fp, L, sc, sh, came.get(sh["id"]), None, clips)
        except fp.UserError as exc:
            why = str(exc).splitlines()[0]
            if sh["id"] in came:
                failed.append(f"No frame of shot {sh['id']} was pulled: {why}")
            else:
                said[sh["id"]] = f"not pulled: {why}"
    for (sid, x), png in zip(pulls.items(), _drawn(fp, list(pulls.values()))):
        if isinstance(png, str):
            failed.append(f"No frame of shot {sid} was pulled: {png}")
            continue
        made.append(entry := x.keep(fp, L, sc, png))
        said[sid] = f"pulled, library {entry['id']}, at {x.t} s of {x.frame['clip']}"
    sends, full = _send(fp, L, sc, job, [e for e in of_shots(L, sc, [sh["id"] for sh in shots], came) if fp.picture_there(L, shelf.path(e))]) if job else ("", "")
    if job and failed and not made and not sends:
        raise fp.refusal(" ".join(failed))
    pulled = f"frames of {sc['id']} pulled: " + ", ".join(f"{e['id']} of {e['frame']['shot']}" for e in made) if made else ""
    if saved := "; ".join(filter(None, (pulled, sends))):
        L.save(saved)
    for sh in shots:
        if sh["id"] in said:
            print(f"{sh['id']}: {said[sh['id']]}")
    if sends:
        print(fp.desk_event(sends))
    if failed or full:  # one line: the desk's bar shows one
        print(f"notice: {' '.join(filter(None, (*failed, full)))}")
    if not sc["shots"]:
        print(f"{sc['id']} has no shots")
    if made:
        _can_send(fp, L, sc, made)
    return 0
