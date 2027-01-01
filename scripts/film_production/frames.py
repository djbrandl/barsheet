"""A frame of the clip a shot came from: a picture of the library that gives the shot's framing and poses to a take whose model takes one (casting.py, role `framing`).

The entry's `frame` is {clip: the video's rNNN, t: the second of the clip, shot: the shot's id}. It is the clip's own picture at the clip's own size, with nothing drawn on it,
in <world>/refs/frames/. Which stretch of which clip a shot came from is core/clip_origin.py's to say. `fp` is the ledger module, handed in by the caller. Stdlib only."""
from __future__ import annotations

import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from film_production.core import clip_origin, clock, cut, files as files_, names, shelf

FOLDER = "refs/frames"


# ----------------------------------------------------------------------------- the frames that are there
def of_shots(data: dict, shots: list[str]) -> list[dict]:
    """The library's frames of these shots, in the shots' order, then by their seconds."""
    at = {s: i for i, s in enumerate(shots)}
    mine = [e for e in data.get("library") or [] if e.get("kind") == "image" and (e.get("frame") or {}).get("shot") in at]
    return sorted(mine, key=lambda e: (at[e["frame"]["shot"]], e["frame"]["t"]))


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
        self.entry = next((e for e in of_shots(L.data, [sid]) if e["frame"] == self.frame), None)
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


def cmd_one(fp, L, sc: dict, shot: dict, at: float | None) -> int:
    """fp shot P SCENE frame SHOT [--at S]: the frame at a second of the scene's clock, or of the shot's middle."""
    x = _Pull(fp, L, sc, shot, clip_origin.of_scene(Path(L.dir), sc)[1].get(shot["id"]), at, {})
    if x.there:
        print(f"library {x.entry['id']} is the frame of {shot['id']} at {x.t} s already: {shelf.path(x.entry)}")
        return 0
    png = _drawn(fp, [x])[0]
    if isinstance(png, str):
        raise fp.refusal(png)
    entry = x.keep(fp, L, sc, png)
    L.save(said := f"library {entry['id']} pulled: the frame of {shot['id']} at {x.t} s of {x.frame['clip']}")
    print(f"{said}: {shelf.path(entry)}")
    _can_send(fp, L, sc, [entry])
    return 0


def cmd_all(fp, L, sc: dict) -> int:
    """fp shots P SCENE frames: the middle frame of every shot that came from a clip and has none yet, as one save."""
    came, clips, pulls, said, made = clip_origin.of_scene(Path(L.dir), sc)[1], {}, {}, {}, []
    for sh in sc["shots"]:
        if has := next((e for e in of_shots(L.data, [sh["id"]]) if fp.picture_there(L, shelf.path(e))), None):
            said[sh["id"]] = f"not pulled: library {has['id']} is a frame of it already"
            continue
        try:
            pulls[sh["id"]] = _Pull(fp, L, sc, sh, came.get(sh["id"]), None, clips)
        except fp.UserError as exc:
            said[sh["id"]] = f"not pulled: {str(exc).splitlines()[0]}"
    for (sid, x), png in zip(pulls.items(), _drawn(fp, list(pulls.values()))):
        if isinstance(png, str):
            said[sid] = f"not pulled: {png}"
            continue
        made.append(entry := x.keep(fp, L, sc, png))
        said[sid] = f"pulled, library {entry['id']}, at {x.t} s of {x.frame['clip']}"
    if made:
        L.save(f"frames of {sc['id']} pulled: " + ", ".join(f"{e['id']} of {e['frame']['shot']}" for e in made))
    for sh in sc["shots"]:
        print(f"{sh['id']}: {said[sh['id']]}")
    if not sc["shots"]:
        print(f"{sc['id']} has no shots")
    if made:
        _can_send(fp, L, sc, made)
    return 0
