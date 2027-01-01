"""A clip as a 3D blockout: its shots, what a reader is asked about them, and what the answer puts into a scene of the 3D Blockout page.

    prepared()  the clip's cuts, and each distinct picture of a shot with a grid over it, in <world>/blockout3d/_clips/<rNNN>/
    asks()      the request: Gemini gets it with the clip and the pictures (review_run.py --brief layout), a Claude turn with the pictures alone
    reading()   the answer, checked: the set, points of it, and where each picture shows each person
    laid()      the changes that put it into the scene (scripts/blockout/core/reply.js). A shot with people gets its camera and its blocks from where its
                pictures show them (core/match_solve.py), one without from the points of the set (core/camera_solve.py)

A clip is read for where things stand and where the camera is. It is never sent to a video model. A person is one rigid block that stands, is lower,
leans or lies: how anybody acts is not asked for. The shots of the scene keep their lengths: a move is stretched over the shot it goes to. The set laid
out before the things in it, and points read off a gridded still, are the ways of cpppppp7/video2threejs (MIT)."""
from __future__ import annotations

import json
import logging
import math
import os
import re
import shutil
import subprocess
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from functools import lru_cache
from operator import sub
from pathlib import Path
from statistics import median

from film_production import fp
from film_production.core import camera_solve, files as files_, match_solve

log = logging.getLogger("film-desk")
FOLDER, KEPT = "blockout3d/_clips", "clip.json"  # no scene is called _clips: an id begins with a letter or a digit
CUT, SURELY, ROUND, TIMES = 0.08, 0.4, 6, 4  # how much of the picture changes at a cut (ffmpeg's scene score): so much, or at least CUT and TIMES as much as in the ROUND frames before and after
SHORTEST = 0.2  # seconds: a shot shorter than that is a flash
MOST_SHOTS = 8  # read at once
NEAR = 0.05  # s, a little over a frame at 24 a second
MOST_PICTURES = 6  # of a shot
SMALL = (64, 36)  # a frame as it is compared with another, in greys. Its lowest quarter is left out: a new caption is no new picture
FRESH, STEP = 5.0, 2.5  # of 255: a picture unlike the one before it, and two frames between which something moves
FLASH, BLINK = 50.0, 0.3  # so much lighter or darker than the shot, for less than so many seconds, is a flash and no picture of it
STILL = 1280  # the long side of a still
SHAPES = ("box", "plane", "cylinder", "cone", "sphere", "ramp", "stairs", "arch", "pyramid")
MOST = {"places": 4, "set": 40, "figures": 10, "points": 24, "things": 6}
FAR = 500.0  # metres: no reading goes past it
APART, CLEAR = 200.0, 50.0  # sets that share a scene stand a multiple of the one apart, with at least the other between them
HEIGHT = 1.8  # of one of the cast without a height (core/doc.js PERSON_HEIGHT)
FLAT = {"position": [0.0, 1.6, 6.0], "target": [0.0, 1.2, 0.0], "lens": 35.0, "roll": 0.0}  # for a picture without depth
COLOURS = ("#4a7fb5", "#c2703d", "#5b8f5a", "#8d6bb0", "#b8a13c", "#4d9a9a", "#b0566f", "#7a6a58", "#6c7a89", "#94a34e")  # of those who are not of the cast
FONTS, FONT = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "Fonts", "arial.ttf"  # ffmpeg runs there: no drive colon to escape
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_turn = threading.Lock()  # one clip is made ready at a time


class No(ValueError):
    """Why not, in a sentence for the director."""


# ----------------------------------------------------------------------------- the clip: its cuts and its stills
def _tool(name: str) -> str:
    if not (at := shutil.which(name)):
        raise No(f"{name} is not on this PC, so no clip can be read. Install ffmpeg, then press again.")
    return at


def _run(args: list, cwd: Path | None = None, raw: bool = False) -> str | bytes:
    try:
        done = subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, timeout=600,
                              stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        log.error("a clip could not be read", exc_info=True)
        raise No("The clip could not be read. The server log has the reason.") from None
    if done.returncode:
        log.error("a clip could not be read: %s", done.stderr.decode("utf-8", "replace").strip()[-800:])
        raise No("The clip could not be read. The server log has the reason.")
    return done.stdout if raw else done.stdout.decode("utf-8", "replace")


def _aspect(f: Path) -> float:
    """A picture's width by its height."""
    try:
        got = json.loads(_run([_tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "json", f]))
        return got["streams"][0]["width"] / got["streams"][0]["height"]
    except (ValueError, KeyError, IndexError, TypeError, ZeroDivisionError):
        raise No("The clip has no picture that can be read.") from None


def frames_in(clip: Path) -> list[tuple[float, float]]:
    """Every frame of its picture: (its second, how much of the picture is new in it). Its sound and what the file says of its length may run on past the last."""
    said = _run([_tool("ffmpeg"), "-v", "error", "-i", clip, "-an", "-vf", "scale=320:-2,select='gte(scene,0)',metadata=print:file=-", "-f", "null", "-"])
    rows = [(float(t), float(s)) for t, s in re.findall(r"pts_time:([\d.]+)\s+lavfi\.scene_score=([\d.]+)", said)]
    if not rows:
        raise No("The clip has no picture that can be read.")
    return rows


def cuts_in(rows: list[tuple[float, float]]) -> list[float]:
    """The seconds at which the picture changes at once, of frames_in(). A fade is not found: the director puts it in."""
    out = []
    for i, (t, s) in enumerate(rows):
        near = [x for _, x in rows[max(0, i - ROUND):i] + rows[i + 1:i + 1 + ROUND]]
        if i and s >= CUT and (s >= SURELY or s >= TIMES * max(near, default=0)):
            out.append(t)
    return out


def cut_up(clip: Path) -> tuple[list[float], list[float], float]:
    """(the second of every frame, where it is cut, how long its picture lasts)."""
    rows = frames_in(clip)
    frames = [t for t, _ in rows]
    length = round(frames[-1] + (sorted(b - a for a, b in zip(frames, frames[1:]))[(len(frames) - 1) // 2] if len(frames) > 1 else 0), 3)
    if length < SHORTEST:
        raise No(f"The clip is a single picture or a flash: it is shorter than {SHORTEST} s.")
    return frames, cuts_in(rows), length


def shots_at(found: list[float], length: float) -> list[float]:
    """Where the shots between these cuts begin, and where the last one ends. A flash belongs to the shot before it."""
    out = [0.0]
    for t in [*found, length]:
        if t - out[-1] >= SHORTEST:
            out.append(round(t, 3))
    if length - out[-1] > 0:
        out[-1] = round(length, 3)
    return out if len(out) > 1 else [0.0, round(length, 3)]


def looks_in(clip: Path) -> list[bytes]:
    """Every frame of its picture, SMALL and without its lowest quarter, in the order of frames_in()."""
    w, h = SMALL
    raw = _run([_tool("ffmpeg"), "-v", "error", "-i", clip, "-an", "-vf", f"scale={w}:{h}:flags=area,format=gray", "-fps_mode", "passthrough", "-f", "rawvideo", "-"], raw=True)
    return [raw[i:i + w * (h * 3 // 4)] for i in range(0, len(raw) - w * h + 1, w * h)]


def _apart(a: bytes, b: bytes) -> float:
    return sum(map(abs, map(sub, a, b))) / len(a)


def moments_in(frames: list[float], looks: list[bytes], a: float, b: float) -> list[list[float]]:
    """The distinct pictures of the shot from second a to b: [the second of its frame, and from when to when the picture changes into it]. In a drawn clip these are its
    drawings, each held for a while; in a filmed one, the stages of what moves."""
    n = min(len(frames), len(looks))
    own = [i for i in range(n) if a - 1e-3 <= frames[i] < b - 1e-3] or [max((i for i in range(n) if frames[i] < b), default=0)]
    if len(own) > 4:
        own = own[1:-1]  # clear of the cuts
    light = {i: sum(looks[i]) / len(looks[i]) for i in own}
    usual, odd, run = median(light.values()), set(), []
    for i in [*own, None]:
        if i is not None and abs(light[i] - usual) > FLASH:
            run.append(i)
            continue
        if run and (frames[i] if i is not None else b) - frames[run[0]] < BLINK:
            odd |= set(run)
        run = []
    own = [i for i in own if i not in odd] or own
    keys, moves = [own[0]], {j for i, j in zip(own, own[1:]) if _apart(looks[i], looks[j]) > STEP}
    for k, i in enumerate(own[1:], 1):
        rests = k + 1 == len(own) or own[k + 1] not in moves
        if (rests or frames[i] - frames[keys[-1]] >= 0.16) and _apart(looks[i], looks[keys[-1]]) > FRESH:
            keys.append(i)
    if _apart(looks[own[-1]], looks[keys[-1]]) > STEP:
        keys.append(own[-1])
    fresh = [0.0, *(_apart(looks[i], looks[j]) for i, j in zip(keys, keys[1:]))]  # each against the one before it
    while len(keys) > MOST_PICTURES:  # out goes the one that is seen for the shortest, or most like the one before it, but not the last
        k = min(range(1, len(keys) - 1), key=lambda k: fresh[k] * min(0.5, frames[keys[k + 1]] - frames[keys[k]]))
        keys.pop(k)
        fresh.pop(k)
        fresh[k] = _apart(looks[keys[k]], looks[keys[k - 1]])
    out = [[frames[keys[0]]] * 3]
    for i, j in zip(keys, keys[1:]):
        between = own[own.index(i):own.index(j) + 1]
        turns = [k for k in range(1, len(between)) if between[k] in moves] or [1, len(between) - 1]
        out.append([frames[j], frames[between[turns[0] - 1]], frames[between[turns[-1]]]])
    return [[round(t, 3) for t in row] for row in out]


def bounds_of(given, length: float, most: int = MOST_SHOTS) -> list[float]:
    """Where the shots begin and the last one ends, as the director wrote them, or No."""
    try:
        out = [round(min(_number(x, -math.inf, math.inf), length), 3) for x in (given if isinstance(given, list) else [None])]
    except ValueError:
        raise No("Write the times in seconds, one after the other: 0, 2.4, 5.1.") from None
    if len(out) < 2 or any(b - a < SHORTEST for a, b in zip(out, out[1:])) or out[0] < 0:
        raise No(f"The times go up, from the start of the first shot to the end of the last, and a shot is at least {SHORTEST} s long. The clip is {length:.2f} s long.")
    if len(out) > most + 1:
        raise No(f"At most {most} shots are read at once: give {most + 1} times or fewer.")
    return out


def _onto_cuts(bounds: list[float], found: list[float]) -> list[float]:
    """A time written a frame beside a cut is that cut: else a shot begins or ends with a picture of its neighbour."""
    return [min((t for t in found if abs(t - x) <= NEAR), key=lambda t: abs(t - x), default=x) for x in bounds]


def kept(base: Path, rid: str, sha1: str | None = None) -> dict | None:
    """What prepared() left of a clip: {sha1, frames: [the second of each], length, aspect, found, bounds, moments: [moments_in() of each shot], stills: [a picture for each of them]}, the stills as names in its folder. None: nothing, or of another file."""
    folder = base / FOLDER / rid
    try:
        it = json.loads((folder / KEPT).read_text(encoding="utf-8"))
        if (sha1 and it["sha1"] != sha1) or not it["frames"] or list(map(len, it["stills"])) != list(map(len, it.get("moments", ()))) or not all((folder / x).is_file() for row in it["stills"] for x in row):
            return None
        return it
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError):
        log.warning("what was kept of the clip %s could not be read", rid, exc_info=True)
        return None


def _typed(base: Path, rid: str, sha1: str) -> list | None:
    """The times the director gave a clip whose stills have to be made anew: they are lost, or were made before a shot had more than two."""
    try:
        it = json.loads((base / FOLDER / rid / KEPT).read_text(encoding="utf-8"))
        return bounds_of(it["bounds"], it["length"]) if it["sha1"] == sha1 else None
    except (OSError, ValueError, KeyError, TypeError, No):
        return None


def _grid() -> str:
    """Ten by ten lines over the picture, numbered along the top and the left side."""
    lines = "drawgrid=w=iw/20:h=ih/20:t=1:c=0xff7800@0.25,drawgrid=w=iw/10:h=ih/10:t=1:c=0xff7800@0.6"
    if not (FONTS / FONT).is_file():
        return lines
    look = f"fontfile={FONT}:fontsize=20:fontcolor=0xffa040:box=1:boxcolor=black@0.7:boxborderw=3"
    return ",".join([lines, *(f"drawtext={look}:text='.{k}':x=w*{k}/10-tw/2:y=4,drawtext={look}:text='.{k}':x=4:y=h*{k}/10-th/2" for k in range(1, 10))])


@contextmanager
def made_anew(folder: Path):
    """A new folder that takes the place of this one, whole, when what is written into it is done."""
    new = folder.with_name(f"_{folder.name}-{uuid.uuid4().hex[:8]}")
    try:
        new.mkdir(parents=True)
        yield new
        old = folder.with_name(f"{new.name}-old")
        if folder.exists():
            files_.move_new(folder, old)  # Windows moves no folder while one of its pictures is being read: it is tried for a while
        files_.move_new(new, folder)
        shutil.rmtree(old, ignore_errors=True)
    except OSError:
        log.error("the stills in %s could not be written", folder, exc_info=True)
        raise No("The stills of the clip could not be written. The server log has the reason.") from None
    finally:
        shutil.rmtree(new, ignore_errors=True)


def frame_s(clip: Path) -> float:
    """How long a frame of its picture lasts, in seconds."""
    said = _run([_tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate", "-of", "csv=p=0", clip])
    n, _, d = said.strip().rstrip(",").partition("/")
    return float(d or 1) / float(n) if n.isdigit() and float(n) else 1 / 24


def still_of(clip: Path, t: float, to: Path, look: str) -> None:
    """The clip's frame at second t, as a picture."""
    _run([_tool("ffmpeg"), "-v", "error", "-y", "-ss", f"{max(0.0, t - 0.004):.3f}", "-i", clip.resolve(), "-frames:v", "1", "-vf", look, "-q:v", "3", to.resolve()],
         cwd=FONTS if FONTS.is_dir() else None)


def prepared(base: Path, rid: str, clip: Path, sha1: str, bounds: list | None = None) -> dict:
    """kept(), made where it is not there yet or where the director gives other times (bounds)."""
    with _turn:
        was = kept(base, rid, sha1)
        if was and bounds is not None:
            bounds = _onto_cuts(bounds_of(bounds, was["length"]), was["found"])
        if was and (bounds is None or bounds == was["bounds"]):
            return was
        if was:
            frames, length, found = was["frames"], was["length"], was["found"]
        else:
            bounds = _typed(base, rid, sha1) if bounds is None else bounds
            frames, found, length = cut_up(clip)
        if bounds is None:
            bounds = shots_at(found, length)[:MOST_SHOTS + 1]
        else:
            bounds = _onto_cuts(bounds_of(bounds, length), found)
        with made_anew(base / FOLDER / rid) as new:
            stamp = uuid.uuid4().hex[:6]
            size = f"scale='if(gt(iw*sar,ih),{STILL},-2)':'if(gt(iw*sar,ih),-2,{STILL})',setsar=1"
            looks = looks_in(clip)
            moments = [moments_in(frames, looks, a, b) for a, b in zip(bounds, bounds[1:])]
            stills = [[f"{rid}_{stamp}_shot{i}_{k}.jpg" for k in range(1, len(row) + 1)] for i, row in enumerate(moments, 1)]
            jobs = [(t, name) for row, names in zip(moments, stills) for (t, _, _), name in zip(row, names)]
            with ThreadPoolExecutor(4) as pool:
                list(pool.map(lambda x: still_of(clip, x[0], new / x[1], f"scale=iw*sar:ih,{size},{_grid()}"), jobs))
            if gone := [name for _, name in jobs if not (new / name).is_file()]:
                log.error("no still of the clip %s: %s", rid, gone)
                raise No("The clip has no picture at one of these times. Give times inside it.")
            it = {"sha1": sha1, "frames": [round(t, 3) for t in frames], "length": length, "aspect": round(_aspect(new / stills[0][0]), 4), "found": found, "bounds": bounds, "moments": moments, "stills": stills}
            files_.swap_in(new / KEPT, files_.as_json(it))
        return it


# ----------------------------------------------------------------------------- what is asked
SHOT_LINE = "- shot {n}: {a:.2f} to {b:.2f} s of the video. Its pictures: {pictures}"
SHOT_READ = re.compile(r"^- shot (\d+): ([\d.]+) to ([\d.]+) s of the video\. Its pictures: (.*)$", re.M)
PICTURE_READ = re.compile(r"(?:^|; )\d+ at ([\d.]+) s(?: \(it changes into it from ([\d.]+) to ([\d.]+) s\))?, ")

FORM = """{
 "places": [{"id": "hall", "set": [{"name": "Back wall", "shape": "box", "position": [0, 0, -5], "size": [8, 3, 0.2], "turn": 0}]}],
 "figures": [{"id": "a", "name": "Woman in a red coat", "height": 1.7}],
 "things": [{"id": "ball", "name": "Ball", "shape": "sphere", "size": [0.25, 0.25, 0.25]}],
 "shots": [{"n": 1, "place": "hall", "flat": false, "beat": "she turns from the wall and goes for the ball",
   "camera": {"does": "travels", "words": "slow push in", "from_s": 0.4, "to_s": 2.4, "even": true, "position": [0, 1.6, 6], "target": [0, 1.2, 0], "end_position": [0, 1.6, 4], "end_target": [0, 1.2, 0], "lens": 35, "end_lens": 35, "tilted": 0},
   "points": [{"of": "back wall, bottom left corner", "world": [-4, 0, -4.9], "seen": {"1": [0.21, 0.62], "3": [0.14, 0.66]}}],
   "pictures": [{"p": 1, "horizon": 0.46,
     "figures": [{"id": "a", "head": [0.52, 0.31, 0.11], "head_seen": true, "hips": [0.51, 0.62], "feet": [0.5, 0.97], "posture": "standing", "lean": 5, "lean_to": "right", "faces": "towards the camera and left", "position": [1, 0, 0]}],
     "things": [{"id": "ball", "at": [0.7, 0.9], "long": 0.06, "tilt": 0}]}]}]
}"""


def picture_words(row: list[list[float]], names: list[str]) -> str:
    """The pictures of a shot as the request names them, and as read_report() finds their times again."""
    return "; ".join(f"{k} at {t:.3f} s{f' (it changes into it from {a:.3f} to {b:.3f} s)' if k > 1 else ''}, {name}" for k, ((t, a, b), name) in enumerate(zip(row, names), 1))


def asks(it: dict, names: dict[str, str] | None = None, cast: list[str] = (), video: str | None = None) -> list[str]:
    """The request. names: what each still is called where the reader finds it. video: the clip's own name there; None for a reader that has the stills alone."""
    n = len(it["stills"])
    call = lambda x: (names or {}).get(x, x)  # noqa: E731
    lines = [f"Read {'this video' if video else 'a video, of which you have the distinct pictures of each shot,'} as a rough 3D blockout: where things stand, where people are in each picture, and "
             "where the camera is. A person becomes one plain rigid block with a square head: it stands, is lower, leans or lies, and has no arms or legs. Leave out how they act, what they wear and what they say.", "",
             f"The {'shot' if n == 1 else f'{n} shots'} to read, and nothing outside {'it' if n == 1 else 'them'}:"]
    lines += [SHOT_LINE.format(n=i, a=a, b=b, pictures=picture_words(row, [call(x) for x in names_])) for i, (a, b, row, names_) in enumerate(zip(it["bounds"], it["bounds"][1:], it["moments"], it["stills"]), 1)]
    lines += ["", "Open every picture before you answer, and read each shot with the one before it and the one after: who is who, and the beat, in one sentence. A new caption is no new beat, and no part of the scene.", "",
              f"Each picture has a grid over it, numbered in tenths. A place in a picture is [across, down]: across from 0 at the left edge to 1 at the right, down from 0 at the top edge to 1 at the "
              f"bottom. Read it off the grid to a hundredth. A picture is {it['aspect']:.2f} times as wide as it is high.", "",
              "The set, first:",
              "- Metres. x goes to the right, y up, z towards the viewer of the first shot; the ground is y 0. Put the middle of what is seen near [0, 0, 0].",
              "- A position is the middle of a thing's underside. size is [width along x, height, depth along z] before it is turned, height 0 for a plane; turn is in degrees round y, and +90 turns its front from +z to +x.",
              f"- Shapes: {', '.join(SHAPES)}. Give the ground, walls and large things first, then what somebody stands at, sits on or walks round, and what stands far off, such as mountains or a tower, at its own distance. "
              f"Leave out ceilings, which would hide the set from above, and what is small. At most {MOST['set']} in a place.",
              "- Take sizes from what is known: a grown person 1.7 m, a door 2.0 by 0.9 m, a table 0.75 m high, a storey 3 m, a car 4.5 m long.",
              "- Shots in the same place share one place and one set, seen from different sides. Another place is another entry of places, with its own middle.", "",
              "The points of each shot:",
              "- Up to 12 points that you can see sharply and whose world place follows from your set: corners of walls, floors, tables, doors, the foot of something far off. "
              "world must agree with the positions and sizes of your set. Leave out a point whose place you could only work out from where you think the camera is: it measures nothing. A few true ones are better, and none is an answer too. A shot without people needs 6.",
              "- Some near and some far, some low and some high, spread over the picture. Not all on one wall.",
              "- seen: where the same point is, by the number of the picture, for the shot's first picture, its last, and any other it can be read in.", "",
              "The camera of each shot:",
              "- does: still (it does not move), turns (it stays in one place and pans or tilts), zooms (only the lens changes), travels (it moves through the place, or the framing jumps within the shot), all (it travels and zooms). "
              "Tell it by what stands still: the horizon, the set, the size of somebody who stays where they are.",
              "- position, target, lens: your estimate at the start; end_... at the end, where it differs. lens is in mm on a frame 36 mm wide: 24 is wide, 35 to 50 is usual, 85 is long. tilted: degrees the horizon is tilted, clockwise +, usually 0. "
              "Take care which side the camera looks from: two people keep their places in the world from shot to shot, and the one on the left is on the right from the other side.",
              "- from_s and to_s: the seconds of the video between which it moves. even: false when it starts and stops softly inside the shot.",
              "- flat: true only when the picture shows no place at all, such as a card with words or a collage. A drawing of a place is not flat.", "",
              "The pictures of each shot, an entry for every one of them, by its number:",
              "- horizon: where the horizon is, or would be behind what hides it, down from the top. It is as high in the picture as the camera is over the ground: it cuts everybody at the camera's own height. It can lie outside, such as 1.4 when the camera looks "
              "up, or -0.3 when it looks down. null where it cannot be told.",
              "- figures: everybody who is in the picture, with the same id everywhere. Leave out who is wholly out of it.",
              "  head: [the middle across, the middle down, its height from chin to crown], the height in parts of the picture's height. Be exact: it says how far off somebody is. "
              "head_seen: false when the head is outside the picture or hidden, and you worked out from the body where it is and how high it would be.",
              "  hips, feet: [across, down]; feet is the lowest point of the body that touches the ground, or hangs. A place outside the picture goes below 0 or above 1: a body that the edge cuts off still has its feet somewhere, work out where from its size.",
              f"  posture: {', '.join(match_solve.POSTURES)}. lean: degrees from upright of the line from the hips to the head, and lean_to: {', '.join(match_solve.LEANS)}, as the picture has it.",
              f"  faces: {', '.join(match_solve.FACES)}.",
              "  position: where they are on the ground of your place, [x, 0, z].",
              "- things: what is no part of the set and moves, flies or is held, and the beat depends on: a ball, a sword, a cut-off arm. name, shape and size go into the list of things, once. at: the middle of it; long: how long its longest side is in the "
              "picture, in parts of the picture's width; tilt: degrees that side is turned from level, anticlockwise +. No arm or leg that somebody has on them, unless it is all that the picture shows of them: then it is a thing and they are no figure of it. An empty list is usual."]
    if not video:
        lines += ["", "You do not see the movement: work out what the camera and the people do from the differences between the pictures of a shot."]
    if cast:
        lines += ["", f"The film's own people: {', '.join(json.dumps(c, ensure_ascii=False) for c in cast)}. Give a figure \"cast\": the name, only when you were told who plays whom."]
    return [*lines, "", "Answer in this form, as one JSON object with nothing left out and no comments in it:", FORM]


# ----------------------------------------------------------------------------- the answer, checked
def _number(v, least: float = -FAR, most: float = FAR) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError
    try:
        v = float(v)
    except OverflowError:
        raise ValueError from None
    if not math.isfinite(v) or not least <= v <= most:
        raise ValueError
    return v


def _triple(v, least: float = -FAR) -> list[float]:
    if not isinstance(v, list) or len(v) != 3:
        raise ValueError
    return [_number(x, least) for x in v]


def _spot(v, least: float = -3, most: float = 4) -> tuple[float, float]:
    if not isinstance(v, list) or len(v) < 2:
        raise ValueError
    return _number(v[0], least, most), _number(v[1], least, most)


def _perhaps(check, *args):
    try:
        return check(*args)
    except ValueError:
        return None


def _words(v, most: int = 60) -> str:
    return " ".join(re.sub(r"[\x00-\x1f\x7f<>]", " ", str(v or "")).split())[:most]


def _rows(v, what: str) -> list[dict]:
    return [x for x in v if isinstance(x, dict)][:MOST[what]] if isinstance(v, list) else []


def _json_in(answer) -> dict:
    """The JSON object of an answer: a fenced one, else from the first brace to the last."""
    if isinstance(answer, dict):
        return answer
    text = str(answer)
    for raw in [*re.findall(r"```(?:json)?\s*\n(.*?)```", text, re.S), text[text.find("{"):text.rfind("}") + 1]]:
        try:
            got = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        if isinstance(got, dict) and "shots" in got:
            return got
    raise No("The answer holds no layout that can be read. Have the clip read again.")


def reading(answer, bounds: list[float], moments: list[list[list[float]]]) -> dict:
    """What a reader said, with only what holds: {bounds, places: {id: [thing]}, figures: {id: {name, height, cast}}, things: {id: {name, shape, size}},
    shots: [{n, place, flat, does, words, guesses, points, even, span, moments, horizons, figures: {id: [one a picture, or None]}, things: the same}], left}.
    bounds, moments: of the shots that were asked for (kept). left: what could not be used, in words. No: there is nothing in it to lay out."""
    raw, left = _json_in(answer), []
    places, figures, loose, shots = {}, {}, {}, []
    for p in _rows(raw.get("places"), "places"):
        things = places.setdefault(_words(p.get("id"), 30) or "place", [])
        for t in _rows(p.get("set"), "set"):
            try:
                size = _triple(t.get("size"), 0)
                shape = t.get("shape") if t.get("shape") in SHAPES else "box"
                if max(size) <= 0:
                    raise ValueError
                things.append({"name": _words(t.get("name"), 40) or shape.capitalize(), "shape": shape, "position": _triple(t.get("position")), "size": [max(0.02, v) for v in size],
                               "turn": _number(t.get("turn") or 0, -3600, 3600)})
            except ValueError:
                left.append(f"{_words(t.get('name'), 40) or 'a thing'} of the set has no size or place")
    for f in _rows(raw.get("figures"), "figures"):
        try:
            tall = _number(f.get("height") or 1.7, 0.2, 5)
        except ValueError:
            tall = 1.7
        if fid := _words(f.get("id"), 30):
            figures[fid] = {"name": _words(f.get("name"), 40) or "Figure", "height": tall, "cast": _words(f.get("cast"), 80) or None}
    for t in _rows(raw.get("things"), "things"):
        size = _perhaps(_triple, t.get("size"), 0)
        if (tid := _words(t.get("id"), 30)) and size and max(size) > 0:
            loose[tid] = {"name": _words(t.get("name"), 40) or "Thing", "shape": t["shape"] if t.get("shape") in SHAPES else "box", "size": [max(0.02, v) for v in size]}
    seen = set()
    for s in raw["shots"] if isinstance(raw.get("shots"), list) else []:
        n = s.get("n") if isinstance(s, dict) else None
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n < len(bounds) or n in seen:
            continue
        seen.add(n)
        a, b, row = bounds[n - 1], bounds[n], moments[n - 1]
        cam, place = s.get("camera") if isinstance(s.get("camera"), dict) else {}, _words(s.get("place"), 30)
        if place not in places:
            place = next(iter(places), "place")
            places.setdefault(place, [])
        first = {}
        for k, plain, check in (("position", FLAT["position"], _triple), ("target", FLAT["target"], _triple), ("lens", 35.0, lambda v: _number(v, 8, 400)), ("roll", 0.0, lambda v: _number(v, -90, 90))):
            try:
                first[k] = check(cam.get("tilted" if k == "roll" else k))
            except ValueError:
                first[k] = plain
        if math.dist(first["position"], first["target"]) < 0.05:
            first["target"] = [first["position"][0], first["position"][1], first["position"][2] - 3]
        last = dict(first)
        for k, check in (("position", _triple), ("target", _triple), ("lens", lambda v: _number(v, 8, 400))):
            try:
                last[k] = check(cam.get(f"end_{k}"))
            except ValueError:
                pass
        if math.dist(last["position"], last["target"]) < 0.05:
            last["target"] = first["target"] if math.dist(last["position"], first["target"]) > 0.05 else [v + d for v, d in zip(last["position"], (0, 0, -3))]
        points = []
        for p in _rows(s.get("points"), "points"):
            try:
                at = p["seen"]
                spots = [None if at.get(str(k)) is None else _spot(at[str(k)], -0.05, 1.05) for k in range(1, len(row) + 1)]
                points.append({"of": _words(p.get("of")) or "a point", "world": _triple(p.get("world")), "seen": spots})
            except (ValueError, TypeError, KeyError, AttributeError):
                left.append(f"a point of shot {n} could not be read")
        horizons, people, held, told = [None] * len(row), {}, {}, set()
        for x in s["pictures"] if isinstance(s.get("pictures"), list) else []:
            k = x.get("p") if isinstance(x, dict) else None
            if isinstance(k, bool) or not isinstance(k, int) or not 1 <= k <= len(row):
                continue
            told.add(k - 1)
            horizons[k - 1] = _perhaps(_number, x.get("horizon"), -20, 20)
            for f in _rows(x.get("figures"), "figures"):
                fid = _words(f.get("id"), 30)
                try:
                    if fid not in figures:
                        raise ValueError
                    word = lambda key, known: f[key] if isinstance(f.get(key), str) and f[key] in known else None  # noqa: B023, E731
                    people.setdefault(fid, [None] * len(row))[k - 1] = {
                        "head": (*_spot(f.get("head")), _number(f["head"][2], 0.002, 8)), "sure": f.get("head_seen") is not False, "hips": _perhaps(_spot, f.get("hips")), "feet": _perhaps(_spot, f.get("feet")),
                        "posture": word("posture", match_solve.POSTURES) or "standing", "lean": _perhaps(_number, f.get("lean"), 0, 180) or 0.0, "lean_to": word("lean_to", match_solve.LEANS) or "none",
                        "faces": word("faces", match_solve.FACES) or "towards the camera", "at": (lambda v: v and [v[0], v[2]])(_perhaps(_triple, f.get("position")))}
                except (ValueError, IndexError):
                    left.append(f"{figures.get(fid, {}).get('name', 'somebody')} in picture {k} of shot {n} could not be read")
            for t in _rows(x.get("things"), "things"):
                try:
                    tid = _words(t.get("id"), 30)
                    if tid not in loose:
                        raise ValueError
                    held.setdefault(tid, [None] * len(row))[k - 1] = {"at": _spot(t.get("at")), "long": _number(t.get("long"), 0.002, 8), "tilt": _number(t.get("tilt") or 0, -360, 360)}
                except ValueError:
                    left.append(f"a thing in picture {k} of shot {n} could not be read")
        if told and len(told) < len(row):  # a picture that nothing is said of is not one that everybody has left
            left.append(f"nothing was said of {len(row) - len(told)} of the {len(row)} pictures of shot {n}")
            only = lambda x: [v for i, v in enumerate(x) if i in told]  # noqa: B023, E731
            row, horizons, people, held = only(row), only(horizons), {k: only(v) for k, v in people.items()}, {k: only(v) for k, v in held.items()}
            for p in points:
                p["seen"] = only(p["seen"])
        try:
            span = (min(max(_number(cam.get("from_s"), 0, 1e6), a), b) - a, min(max(_number(cam.get("to_s"), 0, 1e6), a), b) - a)
        except ValueError:
            span = (0.0, b - a)
        does = cam.get("does") if isinstance(cam.get("does"), str) and cam["does"] in camera_solve.MODES else "still"
        shots.append({"n": n, "place": place, "flat": s.get("flat") is True, "does": does, "words": _words(cam.get("words"), 80), "guesses": [first, last], "points": points, "even": cam.get("even") is not False,
                      "span": span if span[1] - span[0] > 0.1 else (0.0, b - a), "moments": [[min(max(t, a), b) - a for t in m] for m in row], "horizons": horizons, "figures": people, "things": held})
    if not shots:
        raise No("The answer holds no shot of the clip. Have it read again.")
    return {"bounds": bounds, "places": places, "figures": figures, "things": loose, "shots": sorted(shots, key=lambda x: x["n"]), "left": list(dict.fromkeys(left))}


def read_report(text: str) -> dict:
    """The reading of a report that Gemini gave (review_run.py), with the shots its request named."""
    brief, _, answer = text.replace("\r\n", "\n").partition("\n## Gemini's report\n")
    rows = SHOT_READ.findall(brief)
    moments = [[[float(t), float(a or t), float(b or t)] for t, a, b in PICTURE_READ.findall(line)] for *_, line in rows]
    if not rows or not all(moments):
        raise No("The report does not say which pictures of the shots were read. Have the clip read again.")
    return reading(answer, [float(rows[0][1]), *(float(b) for _, _, b, _ in rows)], moments)


# ----------------------------------------------------------------------------- the cameras and the blocks
def _between(s: dict, t: float) -> dict:
    """The reader's own camera at a second of the shot."""
    a, b = s["guesses"]
    (t0, t1), mix = s["span"], lambda x, y, k: [p + (q - p) * k for p, q in zip(x, y)]  # noqa: E731
    k = min(max((t - t0) / (t1 - t0), 0.0), 1.0) if s["does"] != "still" else 0.0
    return {"position": mix(a["position"], b["position"], k), "target": mix(a["target"], b["target"], k), "lens": a["lens"] + (b["lens"] - a["lens"]) * k, "roll": a["roll"]}


_solving = threading.Lock()


@lru_cache(maxsize=64)
def _once(asked: str) -> str:
    return json.dumps(match_solve.match(**json.loads(asked)))


def _matched(asked: str) -> str:
    """match_solve.match of these words, worked out once: it takes seconds, and the page asks for it again and again. Who asks meanwhile waits for it."""
    with _solving:
        return _once(asked)


def _held(camera: dict, aspect: float, size: list[float], shape: str, spot: dict) -> dict:
    """Where a loose thing is, {position, rotation}, from the middle of it in the picture and how long its longest side is there."""
    ahead = [b - a for a, b in zip(camera["position"], camera["target"])]
    far, tan = math.hypot(*ahead), 18 / camera["lens"]
    f = [v / far for v in ahead]
    yaw, flat = math.atan2(f[0], -f[2]), math.hypot(f[0], f[2])
    right, up = (math.cos(yaw), 0.0, math.sin(yaw)), (-f[1] * math.sin(yaw), flat, f[1] * math.cos(yaw))
    c, s = math.cos(math.radians(camera["roll"])), math.sin(math.radians(camera["roll"]))
    right, up = [a * c + b * s for a, b in zip(right, up)], [b * c - a * s for a, b in zip(right, up)]
    deep, (u, v) = max(size) / (spot["long"] * 2 * tan), spot["at"]
    middle = [p + deep * (a + b * (2 * u - 1) * tan + e * (1 - 2 * v) * tan / aspect) for p, a, b, e in zip(camera["position"], f, right, up)]
    tilt = math.radians(spot["tilt"] - (0 if size[0] >= size[1] else 90)) if shape != "sphere" else 0.0  # one that is higher than wide stands on end
    half = (max(size) if shape == "sphere" else size[1]) / 2  # a position is the middle of the underside
    down = (-math.sin(tilt) * math.cos(yaw), math.cos(tilt), -math.sin(tilt) * math.sin(yaw))
    return {"position": [round(m - half * d, 3) for m, d in zip(middle, down)], "rotation": [0.0, round(-math.degrees(yaw), 2), round(math.degrees(tilt), 2)]}


def cameras(read: dict, aspect: float, heights: dict[str, float] | None = None) -> list[dict]:
    """The camera of each shot that was read: {n, does, words, cameras, within, off, sure, odd: [what the point is of]}. sure is "flat" for a picture without depth.
    A shot with people has one camera for each of its pictures, and people and things besides: {id: [{position, rotation, low} for each picture, or None]}; off is then how far
    the heads are off, of the picture's height. heights: of those whose block is not as high as the reader says."""
    out = []
    for s in read["shots"]:
        row = {"n": s["n"], "does": s["does"], "words": s["words"], "people": {}, "things": {}}
        if s["figures"]:
            ids = sorted(s["figures"])
            got = json.loads(_matched(json.dumps({
                "figures": [{"h": (heights or {}).get(k) or read["figures"][k]["height"], "seen": s["figures"][k], "at": [x and x["at"] for x in s["figures"][k]]} for k in ids],
                "guesses": [_between(s, m[0]) for m in s["moments"]], "aspect": aspect, "does": s["does"], "horizons": s["horizons"], "points": s["points"]})))
            got["cameras"] = _plain(got["cameras"])
            row |= {"cameras": got["cameras"], "within": [None], "off": got["miss"], "sure": "guess" if got["miss"] is None or got["miss"] > 0.1 else "rough" if got["miss"] > 0.04 else "sure", "odd": [],
                    "people": dict(zip(ids, got["people"])), "pictures": len(s["moments"])}
        elif s["flat"]:
            row |= {"does": "still", "cameras": [FLAT], "within": [None], "off": None, "sure": "flat", "odd": []}
        else:
            ends = [{**p, "seen": [p["seen"][0], p["seen"][-1]]} for p in s["points"]]
            got = camera_solve.solve(ends, s["guesses"], aspect, s["does"])
            if s["does"] == "still":
                got["cameras"], got["within"] = got["cameras"][:1], got["within"][:1]
            row |= {**{k: got[k] for k in ("within", "off", "sure")}, "cameras": _plain(got["cameras"]), "odd": [s["points"][i]["of"] for i in got["odd"]]}
        for k, seen in s["things"].items():
            t, cams = read["things"][k], row["cameras"] if row["people"] else [_between({**s, "guesses": [row["cameras"][0], row["cameras"][-1]]}, m[0]) for m in s["moments"]]
            row["things"][k] = [x and _held(c, aspect, t["size"], t["shape"], x) for x, c in zip(seen, cams)]
        out.append(row)
    return out


def _plain(cams: list[dict]) -> list[dict]:
    """Nobody tilts a camera by less than a degree; a reading does. And none is under the ground."""
    up = [max(0.0, 0.05 - c["position"][1]) for c in cams]
    return [{**c, "roll": c["roll"] if abs(c["roll"]) >= 1 else 0.0, **({k: [c[k][0], round(c[k][1] + y, 3), c[k][2]] for k in ("position", "target")} if y else {})} for c, y in zip(cams, up)]


def said(row: dict) -> str:
    """How sure a camera is, in words."""
    if row["sure"] == "flat":
        return "The picture has no depth to measure: a 35 mm camera at eye height."
    if row["people"]:
        if row["off"] is None:
            return "A guess: no head could be seen in it."
        text = {"sure": "Matched", "rough": "Roughly matched", "guess": "Hardly more than a guess"}[row["sure"]]
        return f"{text}: heads within {max(1, round(100 * row['off']))}% of the picture's height of where they were read, in {row['pictures']} {'picture' if row['pictures'] == 1 else 'pictures'}."
    if row["within"][0] is None:
        return "A guess: too few points of the set could be read in it."
    text = {"sure": "Measured", "rough": "Roughly measured", "guess": "Hardly more than a guess"}[row["sure"]] + f": within about {max(row['within']):.1f} m"
    return f"{text}. Does not fit: {', '.join(row['odd'][:3])}." if row["odd"] else f"{text}."


# ----------------------------------------------------------------------------- into the scene
NOTE = "From clip {}"
QUICK = 0.034  # seconds: a change at once. It is over before the next frame


def _nearest(turn: list[float], last: list[float] | None) -> list[float]:
    """The same turn, written so that it is the short way from the one before."""
    if last is None:
        return turn
    ways = [[v + 360 * round((w - v) / 360) for v, w in zip(x, last)] for x in (turn, [turn[0] + 180, 180 - turn[1], turn[2] + 180])]
    return [round(v, 2) for v in min(ways, key=lambda x: sum(abs(v - w) for v, w in zip(x, last)))]


def _sides(x: dict) -> dict:
    w, h, d = (round(v, 3) for v in x["size"])
    r = round(max(w, d) / 2, 3)
    return {"plane": {"w": w, "d": d}, "sphere": {"r": round(max(w, h, d) / 2, 3)}, "cylinder": {"r": r, "h": h}, "cone": {"r": r, "h": h}}.get(x["shape"], {"w": w, "h": h, "d": d})


def _span(o: dict) -> float:
    """How far to the right a thing reaches, roughly."""
    p = o.get("params") or {}
    half = max([abs(v) for v in (p.get("w"), p.get("d"), 2 * (p.get("r") or 0)) if isinstance(v, (int, float))] or [1])
    return max([o["position"][0], *(k["position"][0] for k in o.get("anim") or [])]) + half


def _stands(o: dict, a: float, b: float) -> tuple[list, list] | None:
    """Where a thing stands from second a to second b of the scene, and how it is turned. None: it moves."""
    line = o.get("anim") or []
    if not line:
        return o["position"], o["rotation"]
    before = [k for k in line if k["t"] <= a + 1e-3] or line[:1]
    poses = [(k["position"], k["rotation"]) for k in [before[-1], *(k for k in line if a + 1e-3 < k["t"] < b - 1e-2)]]
    if before[-1]["t"] < b - 1e-2 and (after := next((k for k in line if k["t"] >= b - 1e-2), None)) and before[-1].get("ease") != "hold" and after["t"] < b + 1e-2:
        poses.append((after["position"], after["rotation"]))
    return poses[0] if all(p == poses[0] for p in poses) else None


def _another(was: dict, bounds: list[float], shots: set[str]) -> bool:
    """Whether what an earlier layout of the same clip put there stays: it was read from another stretch of the clip, and a shot it went to gets nothing now."""
    both = min(was["to"], bounds[-1]) - max(was["from"], bounds[0])
    return both <= min(was["to"] - was["from"], bounds[-1] - bounds[0]) / 2 and not set(was["shots"]) <= shots


def laid(doc: dict, now: dict, clip: str, read: dict, aspect: float, onto: dict[int, str], who: dict[str, str], before: list[dict] = ()) -> dict:
    """{ops, beside: whether it stands beside what was there, added: what this clip has there then, by layout, cameras}: what puts a reading into the scene `doc`. now: the ledger's side of it (desk/blockout3d.py facts). onto: which shot of the scene gets which shot of the clip, by its number.
    who: a figure's id and the cast member it stands for. before: the layouts of this clip that are there: [{from, to: its stretch of the clip, shots, at: {a shot: its own stretch}, set, cast: ids it added}]. They go out, but for those of another stretch,
    by which a scene of many shots is laid out in parts; anything else stays, and then the clip's set stands beside it."""
    fps, ids, starts, t = now["fps"], {}, {}, 0.0
    for s in now["shots"]:
        ids[s["id"]], starts[s["id"]] = s["frames"] / fps, t
        t += s["frames"] / fps
    beat = 60 / now["grid"]["bpm"] if now.get("grid") else None
    cast = {c["name"].lower(): c["name"] for c in now["cast"]}
    shots = {s["n"]: s for s in read["shots"]}
    pairs = [(n, sid) for n, sid in sorted(onto.items()) if n in shots and sid in ids]
    if not pairs:
        raise No("Choose at least one shot of the scene that a shot of the clip goes to.")
    note = NOTE.format(clip)
    parts = [x for x in before if _another(x, read["bounds"], {sid for _, sid in pairs})]
    stays, cast_ids = {i for x in parts for i in x["set"]}, {i for x in parts for i in x["cast"]}
    goes = {i for x in before for i in x["cast"]} - cast_ids
    mine = [o for o in doc["objects"] if (o.get("note") == note and o["id"] not in stays) or o["id"] in goes]
    rest = [o for o in doc["objects"] if o not in mine]
    ops = [{"op": "remove", "ids": [o["id"] for o in mine]}] if mine else []
    used, at = list(dict.fromkeys(shots[n]["place"] for n, _ in pairs)), {}
    right = max((_span(o) for o in rest if o["type"] != "person"), default=None)
    beside = right is not None
    for p in used:
        sides = [(x["position"][0], max(x["size"][0], x["size"][2]) / 2) for x in read["places"][p]] or [(0.0, 0.0)]
        at[p] = 0.0 if right is None else max(1, math.ceil((right + CLEAR - min(x - half for x, half in sides)) / APART)) * APART
        right = at[p] + max(x + half for x, half in sides)
    put = lambda p, xyz: [round(xyz[0] + at[p], 3), round(xyz[1], 3), round(xyz[2], 3)]  # noqa: E731
    taken = {o["id"] for o in rest}

    def fresh(name: str) -> str:
        stem = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30] or "thing"
        ident, k = stem, 2
        while ident in taken:
            ident, k = f"{stem}-{k}", k + 1
        taken.add(ident)
        return ident

    for p in used:
        for x in read["places"][p]:
            ops.append({"op": "add", "id": fresh(x["name"]), "type": x["shape"], "name": x["name"], "position": put(p, x["position"]), "rotation": [0, round(x["turn"], 1), 0], "note": note, **_sides(x)})
    names = {fid: cast.get((who.get(fid) if fid in who else f["cast"] or f["name"] or "").lower()) if fid not in who or who[fid] else None for fid, f in read["figures"].items()}
    names = {fid: name for i, (fid, name) in enumerate(names.items()) if name not in list(names.values())[:i]}  # one of the cast is one figure
    there = {o["note"][5:]: o for o in rest if (o.get("note") or "").startswith("cast:")}
    tall = {c["name"]: c.get("height") for c in ((doc.get("controls") or {}).get("barsheet") or {}).get("cast") or []}  # in metres, as the scene reads the ledger's words (core/barsheet.js metresOf)
    heights = {fid: ((there.get(name) or {}).get("params") or {}).get("h") or tall.get(name) or HEIGHT for fid, name in names.items() if name}
    rows = {r["n"]: r for r in cameras(read, aspect, heights)}
    people, own, set_ids, stood, things = {}, [], [o["id"] for o in ops if o["op"] == "add"], {}, {}
    for i, (fid, f) in enumerate(read["figures"].items()):
        here = next(((n, p) for n, _ in pairs for p in rows[n]["people"].get(fid, ()) if p), None)
        if here is None:
            continue
        name, stand = names.get(fid), {"position": put(shots[here[0]]["place"], here[1]["position"]), "rotation": here[1]["rotation"]}
        if name:
            was = there.get(name)
            people[fid] = was["id"] if was else fresh(name)
            if not was or was["id"] in cast_ids:
                own.append(people[fid])
            if was:
                stood[people[fid]] = was
            else:
                ops.append({"op": "add", "id": people[fid], "cast": name, **stand})
        else:
            people[fid] = fresh(f["name"])
            set_ids.append(people[fid])
            ops.append({"op": "add", "id": people[fid], "type": "person", "name": f["name"], "h": round(f["height"], 2), "color": COLOURS[i % len(COLOURS)], "note": note, **stand})
    for tid, x in read["things"].items():
        here = next(((n, p) for n, _ in pairs for p in rows[n]["things"].get(tid, ()) if p), None)
        if here:
            things[tid] = fresh(x["name"])
            set_ids.append(things[tid])
            ops.append({"op": "add", "id": things[tid], "type": x["shape"], "name": x["name"], "note": note, "position": put(shots[here[0]]["place"], here[1]["position"]), "rotation": here[1]["rotation"], **_sides(x)})

    def when(sid: str, clip_s: float, n: int, snap: bool = True) -> float:
        """A moment of the clip's shot in the scene's: as far through it, and where the shots are not equally long, so that the clip's own times are gone, on the beat of the film's song where one is near."""
        whole = read["bounds"][n] - read["bounds"][n - 1]
        s = clip_s / whole * ids[sid]
        if snap and beat and abs(whole - ids[sid]) > 0.05 * whole and 0.02 < clip_s < whole - 0.02:
            near = round((starts[sid] + s) / beat) * beat - starts[sid]
            s = near if abs(near - s) < beat * 0.3 and 0 < near < ids[sid] else s
        return round(min(max(s, 0.0), ids[sid]), 3)

    for n, sid in pairs:
        s, row = shots[n], rows[n]
        cams = row["cameras"]
        whole, times, last = ids[sid], [(0.0, 0.0)], 0.0
        for (*_, was_b), (_, a, b) in zip(s["moments"], s["moments"][1:]):  # from when to when each picture comes about, one after the other
            t1 = max(when(sid, b, n), last + QUICK)
            t0 = last if a <= was_b else max(last, min(when(sid, a, n, False), t1 - QUICK))
            times.append((t0, t1))
            last = t1
        if last > whole:
            times = [(a * whole / last, b * whole / last) for a, b in times]

        def away(c: dict) -> dict:  # behind the camera; behind one that looks straight down, to the side of it
            back = [a - b for a, b in zip(c["position"], c["target"])]
            far = math.hypot(back[0], back[2])
            back, off = [back[0] / far, back[2] / far] if far > 0.01 else [1.0, 0.0], 30 + 3 * abs(c["position"][1])
            return {"position": [c["position"][0] + back[0] * off, 0, c["position"][2] + back[1] * off], "rotation": [0, 0, 0], "low": 1}

        for ident, poses in [*((x, row["people"].get(k)) for k, x in people.items()), *((x, row["things"].get(k)) for k, x in things.items())]:
            is_person, turn, was, gone = ident in people.values(), None, None, None
            for j, pose in enumerate(poses or [None]):
                hidden = pose is None
                if hidden and gone:  # still out of the picture
                    continue
                pose = pose or away(cams[min(j, len(cams) - 1)])
                turn = _nearest(pose["rotation"], turn)
                stand = {"position": put(s["place"], pose["position"]), "rotation": turn, **({"low": min(max(pose["low"], 0.3), 1)} if is_person else {})}
                if was is None:
                    ops.append({"op": "anim.place", "id": ident, "shot": sid, **stand})
                elif stand != was:
                    t0, t1 = times[j]
                    t0 = max(times[j - 1][1], t1 - QUICK) if hidden or gone else t0  # nobody is seen on the way out of the picture
                    t1 = min(round(t1, 3), math.floor(whole * 1000) / 1000)
                    t0 = max(0.0, min(round(t0, 3), t1 - 0.001))
                    ops.append({"op": "anim.move", "id": ident, "shot": sid, "at": round(t0, 3), "over": round(t1 - t0, 3), "to": stand.pop("position"), **stand, "ease": "linear"})
                    stand = {"position": ops[-1]["to"], **stand}
                was, gone = stand, hidden
        ops.append({"op": "key.clear", "shot": sid})
        wide = lambda c: round(max(4.0, min(800.0, 18 / max(18 / c["lens"], 18 / c["lens"] / aspect * now["width"] / now["height"]))), 1)  # noqa: E731 what the clip shows is all in it
        ease = "linear" if s["even"] else "easeInOut"
        if row["people"]:
            keys = [(0.0, cams[0])]
            for (t0, t1), c, prev in zip(times[1:], cams[1:], cams):
                if c != prev:
                    keys += [*([(t0, prev)] if t0 - keys[-1][0] > 0.01 else []), (t1, c)]
            for t, c in keys:
                ops.append({"op": "key.add", "shot": sid, "t": round(t, 3), "position": put(s["place"], c["position"]), "target": put(s["place"], c["target"]), "lens": wide(c), "roll": c["roll"], "ease": "linear"})
            continue
        times = [0.0] if len(cams) == 1 else [when(sid, x, n) for x in s["span"]]
        if len(times) == 2 and times[1] - times[0] < 0.1:
            times = [when(sid, x, n, False) for x in s["span"]]
            times = times if times[1] - times[0] >= 0.05 else [0.0, ids[sid]]
        for t, c in zip(times, cams):
            ops.append({"op": "key.add", "shot": sid, "t": t, "position": put(s["place"], c["position"]), "target": put(s["place"], c["target"]), "lens": wide(c), "roll": c["roll"], "ease": ease})
    # somebody who was there before stays where they stood in the shots that get none of the clip's: what stands still would follow the shot before it
    got = {sid for _, sid in pairs}
    for ident, o in stood.items():
        for i, sid in enumerate(ids):
            if sid not in got and any(x in got for x in list(ids)[:i]) and (pose := _stands(o, starts[sid], starts[sid] + ids[sid])):
                ops.append({"op": "anim.place", "id": ident, "shot": sid, "position": pose[0], "rotation": pose[1]})
    added = [*parts, {"from": read["bounds"][0], "to": read["bounds"][-1], "shots": sorted(got), "set": set_ids, "cast": own,
                         "at": {sid: [read["bounds"][n - 1], read["bounds"][n]] for n, sid in pairs}}]
    return {"ops": ops, "beside": beside, "added": added, "cameras": [{**rows[n], "shot": sid, "said": said(rows[n])} for n, sid in pairs]}


def by_order(read: dict, now: dict) -> dict[int, str]:
    """Which shot of the scene gets which of the clip where nobody said: one after the other."""
    return {s["n"]: x["id"] for s, x in zip(read["shots"], now["shots"])}


def clip_of(L, rid: str) -> tuple[Path, str]:
    """(the file of a video of the library, its sha1)."""
    entry = next((e for e in fp.library_of(L.data) if e.get("id") == rid), None)
    stored = entry and fp.shelf.path(entry)
    f = fp.abs_path(L, stored) if stored else None
    if f is None or not f.is_file() or f.suffix.lower() not in fp.REF_KINDS["video"]:
        raise No(f"{rid} is not a video of the library that is on this PC.")
    return f, fp.facts(f)[0]
