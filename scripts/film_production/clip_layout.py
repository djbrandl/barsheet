"""A clip as a 3D blockout: its shots, what a reader is asked about them, and what the answer puts into a scene of the 3D Blockout page.

    prepared()  the clip's cuts, and the first and the last picture of each shot with a grid over it, in <world>/blockout3d/_clips/<rNNN>/
    asks()      the request: Gemini gets it with the clip and the stills (review_run.py --brief layout), a Claude turn with the stills alone
    reading()   the answer, checked: the set, the people as blocks, and points of the set as each still shows them
    laid()      the changes that put it into the scene (scripts/blockout/core/reply.js), with each camera worked out from those points (core/camera_solve.py)

A clip is read for where things stand and where the camera is. It is never sent to a video model, and how anybody acts is not asked for. The shots
of the scene keep their lengths: a move is stretched over the shot it goes to. The set laid out before the things in it, and points read off a gridded
still, are the ways of cpppppp7/video2threejs (MIT)."""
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
from pathlib import Path

from film_production import fp
from film_production.core import camera_solve, files as files_

log = logging.getLogger("film-desk")
FOLDER, KEPT = "blockout3d/_clips", "clip.json"  # no scene is called _clips: an id begins with a letter or a digit
CUT, SURELY, ROUND, TIMES = 0.08, 0.4, 6, 4  # how much of the picture changes at a cut (ffmpeg's scene score): so much, or at least CUT and TIMES as much as in the ROUND frames before and after
SHORTEST = 0.2  # seconds: a shot shorter than that is a flash
MOST_SHOTS = 8  # read at once: two stills of each go along
STILL = 1280  # the long side of a still
SHAPES = ("box", "plane", "cylinder", "cone", "sphere", "ramp", "stairs", "arch", "pyramid")
MOST = {"places": 4, "set": 40, "figures": 10, "points": 24, "path": 8}
FAR = 500.0  # metres: no reading goes past it
APART, CLEAR = 200.0, 50.0  # sets that share a scene stand a multiple of the one apart, with at least the other between them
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


def _run(args: list, cwd: Path | None = None) -> str:
    try:
        done = subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
                              stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        log.error("a clip could not be read", exc_info=True)
        raise No("The clip could not be read. The server log has the reason.") from None
    if done.returncode:
        log.error("a clip could not be read: %s", done.stderr.strip()[-800:])
        raise No("The clip could not be read. The server log has the reason.")
    return done.stdout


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


def bounds_of(given, length: float) -> list[float]:
    """Where the shots begin and the last one ends, as the director wrote them, or No."""
    try:
        out = [round(min(_number(x, -math.inf, math.inf), length), 3) for x in (given if isinstance(given, list) else [None])]
    except ValueError:
        raise No("Write the times in seconds, one after the other: 0, 2.4, 5.1.") from None
    if len(out) < 2 or any(b - a < SHORTEST for a, b in zip(out, out[1:])) or out[0] < 0:
        raise No(f"The times go up, from the start of the first shot to the end of the last, and a shot is at least {SHORTEST} s long. The clip is {length:.2f} s long.")
    if len(out) > MOST_SHOTS + 1:
        raise No(f"At most {MOST_SHOTS} shots are read at once: give {MOST_SHOTS + 1} times or fewer.")
    return out


def kept(base: Path, rid: str, sha1: str | None = None) -> dict | None:
    """What prepared() left of a clip: {sha1, frames: [the second of each], length, aspect, found, bounds, stills: [[first, last]]}, the stills as names in its folder. None: nothing, or of another file."""
    folder = base / FOLDER / rid
    try:
        it = json.loads((folder / KEPT).read_text(encoding="utf-8"))
        if (sha1 and it["sha1"] != sha1) or not it["frames"] or len(it["stills"]) != len(it["bounds"]) - 1 or not all((folder / x).is_file() for pair in it["stills"] for x in pair):
            return None
        return it
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError):
        log.warning("what was kept of the clip %s could not be read", rid, exc_info=True)
        return None


def _grid() -> str:
    """Ten by ten lines over the picture, numbered along the top and the left side."""
    lines = "drawgrid=w=iw/10:h=ih/10:t=1:c=yellow@0.55"
    if not (FONTS / FONT).is_file():
        return lines
    look = f"fontfile={FONT}:fontsize=20:fontcolor=yellow:box=1:boxcolor=black@0.6:boxborderw=3"
    return ",".join([lines, *(f"drawtext={look}:text='.{k}':x=w*{k}/10-tw/2:y=4,drawtext={look}:text='.{k}':x=4:y=h*{k}/10-th/2" for k in range(1, 10))])


def prepared(base: Path, rid: str, clip: Path, sha1: str, bounds: list | None = None) -> dict:
    """kept(), made where it is not there yet or where the director gives other times (bounds)."""
    with _turn:
        was = kept(base, rid, sha1)
        if was and (bounds is None or bounds == was["bounds"]):
            return was
        if was:
            frames, length, found = was["frames"], was["length"], was["found"]
        else:
            rows = frames_in(clip)
            frames, found = [t for t, _ in rows], cuts_in(rows)
            length = round(frames[-1] + (sorted(b - a for a, b in zip(frames, frames[1:]))[(len(frames) - 1) // 2] if len(frames) > 1 else 0), 3)
        if length < SHORTEST:
            raise No(f"The clip is a single picture or a flash: it is shorter than {SHORTEST} s.")
        if bounds is None:
            bounds = [0.0]
            for t in [*found, length]:
                if t - bounds[-1] >= SHORTEST:
                    bounds.append(round(t, 3))
            if length - bounds[-1] > 0:  # a last flash belongs to the shot before it
                bounds[-1] = round(length, 3)
            bounds = bounds[:MOST_SHOTS + 1] if len(bounds) > 1 else [0.0, round(length, 3)]
        else:
            bounds = bounds_of(bounds, length)
        folder = base / FOLDER / rid
        new = folder.with_name(f"_{rid}-{uuid.uuid4().hex[:8]}")
        new.mkdir(parents=True)
        try:
            stamp = uuid.uuid4().hex[:6]
            size = f"scale='if(gt(iw*sar,ih),{STILL},-2)':'if(gt(iw*sar,ih),-2,{STILL})',setsar=1"
            jobs, stills = [], []
            for i, (a, b) in enumerate(zip(bounds, bounds[1:]), 1):
                edge = min(0.1, (b - a) / 6)  # clear of the cut itself
                pair = [f"{rid}_{stamp}_shot{i}_first.jpg", f"{rid}_{stamp}_shot{i}_last.jpg"]
                stills.append(pair)
                own = [t for t in frames if a - 1e-3 <= t < b - 1e-3] or [max((t for t in frames if t < b), default=frames[0])]
                jobs += [(min(own, key=lambda t: abs(t - at)), name) for at, name in ((a + edge, pair[0]), (b - edge, pair[1]))]  # noqa: B023
            tool = _tool("ffmpeg")
            with ThreadPoolExecutor(4) as pool:
                list(pool.map(lambda x: _run([tool, "-v", "error", "-y", "-ss", f"{max(0.0, x[0] - 0.004):.3f}", "-i", clip.resolve(), "-frames:v", "1", "-vf", f"scale=iw*sar:ih,{size},{_grid()}", "-q:v", "3",
                                              (new / x[1]).resolve()], cwd=FONTS if FONTS.is_dir() else None), jobs))
            if gone := [name for _, name in jobs if not (new / name).is_file()]:
                log.error("no still of the clip %s: %s", rid, gone)
                raise No("The clip has no picture at one of these times. Give times inside it.")
            it = {"sha1": sha1, "frames": [round(t, 3) for t in frames], "length": length, "aspect": round(_aspect(new / stills[0][0]), 4), "found": found, "bounds": bounds, "stills": stills}
            files_.swap_in(new / KEPT, files_.as_json(it))
            old = folder.with_name(f"{new.name}-old")
            if folder.exists():
                files_.move_new(folder, old)  # Windows moves no folder while one of its pictures is being read: it is tried for a while
            files_.move_new(new, folder)
            shutil.rmtree(old, ignore_errors=True)
            return it
        except OSError:
            log.error("the stills of the clip %s could not be written", rid, exc_info=True)
            raise No("The stills of the clip could not be written. The server log has the reason.") from None
        finally:
            shutil.rmtree(new, ignore_errors=True)


# ----------------------------------------------------------------------------- what is asked
SHOT_LINE = "- shot {n}: {a:.2f} to {b:.2f} s of the video. Its first picture is {first}, its last {last}"
SHOT_READ = re.compile(r"^- shot (\d+): ([\d.]+) to ([\d.]+) s of the video\.", re.M)

FORM = """{
 "places": [{"id": "hall", "set": [{"name": "Back wall", "shape": "box", "position": [0, 0, -5], "size": [8, 3, 0.2], "turn": 0}]}],
 "figures": [{"id": "a", "name": "Woman in a red coat", "height": 1.7}],
 "shots": [{"n": 1, "place": "hall", "flat": false,
   "camera": {"does": "travels", "words": "slow push in", "from_s": 0.4, "to_s": 2.4, "even": true, "position": [0, 1.6, 6], "target": [0, 1.2, 0], "end_position": [0, 1.6, 4], "end_target": [0, 1.2, 0], "lens": 35, "end_lens": 35, "tilted": 0},
   "points": [{"of": "back wall, bottom left corner", "world": [-4, 0, -4.9], "first": [0.21, 0.62], "last": [0.14, 0.66]}],
   "figures": [{"id": "a", "path": [{"s": 0.0, "position": [1, 0, 0], "turn": 180}, {"s": 2.4, "position": [0, 0, 1], "turn": 180}]}]}]
}"""


def asks(it: dict, names: dict[str, str] | None = None, cast: list[str] = (), video: str | None = None) -> list[str]:
    """The request. names: what each still is called where the reader finds it. video: the clip's own name there; None for a reader that has the stills alone."""
    n = len(it["stills"])
    call = lambda x: (names or {}).get(x, x)  # noqa: E731
    lines = [f"Read {'this video' if video else 'a video, of which you have the first and the last picture of each shot,'} as a rough 3D set with cameras: where things stand, where people are and "
             "go, and where the camera is. People are plain blocks there: leave out how they act, what they wear and what they say.", "",
             f"The {'shot' if n == 1 else f'{n} shots'} to read, and nothing outside {'it' if n == 1 else 'them'}:"]
    lines += [SHOT_LINE.format(n=i, a=a, b=b, first=call(pair[0]), last=call(pair[1])) for i, (a, b, pair) in enumerate(zip(it["bounds"], it["bounds"][1:], it["stills"]), 1)]
    lines += ["", f"Each still has a grid over it of ten by ten, numbered in tenths. A point in a picture is [across, down]: across from 0 at the left edge to 1 at the right, down from 0 at the top edge to 1 at the "
              f"bottom. Read it off the grid to a hundredth. The picture is {it['aspect']:.2f} times as wide as it is high.", "",
              "The set, first:",
              "- Metres. x goes to the right, y up, z towards the viewer of the first shot; the ground is y 0. Put the middle of what is seen near [0, 0, 0].",
              "- A position is the middle of a thing's underside. size is [width along x, height, depth along z] before it is turned, height 0 for a plane; turn is in degrees round y, and +90 turns its front from +z to +x.",
              f"- Shapes: {', '.join(SHAPES)}. Give the ground, walls and large things first, then what somebody stands at, sits on or walks round. Leave out ceilings, which would hide the set from above, and what is small. At most {MOST['set']} in a place.",
              "- Take sizes from what is known: a grown person 1.7 m, a door 2.0 by 0.9 m, a table 0.75 m high, a storey 3 m, a car 4.5 m long.",
              "- Shots in the same place share one place and one set, seen from different sides. Another place is another entry of places, with its own middle.", "",
              "The points of each shot, which the camera is worked out from:",
              "- 6 to 12 points that you can see sharply and whose world place follows from your set: corners of walls, floors, tables, doors, the feet and the top of the head of somebody standing. "
              "world must agree with the positions and sizes of your set. Leave out a point whose place you could only work out from where you think the camera is: it measures nothing. A few true ones are better.",
              "- Some near and some far, some low and some high, spread over the picture. Not all on one wall.",
              "- first and last: where the same point is in the shot's first and last still; null where it cannot be seen. The same place twice where the camera is still. What moves by itself is a point in one of the two only.", "",
              "The camera of each shot:",
              "- does: still (it does not move), turns (it stays in one place and pans or tilts), zooms (only the lens changes), travels (it moves through the place), all (it travels and zooms).",
              "- position, target, lens: your estimate at the start; end_... at the end, where it differs. lens is in mm on a frame 36 mm wide: 24 is wide, 35 to 50 is usual, 85 is long. tilted: degrees the horizon is tilted, usually 0.",
              "- from_s and to_s: the seconds of the video between which it moves. even: false when it starts and stops softly inside the shot.",
              "- flat: true when the picture has no depth to measure, such as a drawing, a text or a collage.", "",
              "The figures of each shot: everybody who is seen in it, with the same id in every shot. path: where they stand on the ground, by seconds of the video, one entry for somebody who stays, two or more for somebody who "
              "goes. turn: the way they face, 0 is towards +z, 90 towards +x, 180 towards -z; the way they go, where it cannot be told."]
    if not video:
        lines += ["", "You do not see the movement: work out what the camera and the people do from the difference between the two stills of a shot."]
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


def reading(answer, bounds: list[float]) -> dict:
    """What a reader said, with only what holds: {bounds, places: {id: [thing]}, figures: {id: {name, height, cast}}, shots: [{n, place, flat, does, words, guesses, points, even, span, figures}], left}.
    left: what could not be used, in words. No: there is nothing in it to lay out."""
    raw, left = _json_in(answer), []
    places, figures, shots = {}, {}, []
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
    seen = set()
    for s in raw["shots"] if isinstance(raw.get("shots"), list) else []:
        n = s.get("n") if isinstance(s, dict) else None
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n < len(bounds) or n in seen:
            continue
        seen.add(n)
        a, b = bounds[n - 1], bounds[n]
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
                spots = [None if p.get(k) is None else (_number(p[k][0], -0.05, 1.05), _number(p[k][1], -0.05, 1.05)) for k in ("first", "last")]
                points.append({"of": _words(p.get("of")) or "a point", "world": _triple(p.get("world")), "seen": spots})
            except (ValueError, TypeError, IndexError, KeyError):
                left.append(f"a point of shot {n} could not be read")
        walks = []
        for f in _rows(s.get("figures"), "figures"):
            path = []
            for k in _rows(f.get("path"), "path"):
                try:
                    path.append({"s": min(max(_number(k.get("s", a), 0, 1e6), a), b) - a, "position": _triple(k.get("position")), "turn": _number(k.get("turn") or 0, -3600, 3600)})
                except ValueError:
                    left.append(f"a step of {figures.get(_words(f.get('id'), 30), {}).get('name', 'somebody')} in shot {n} could not be read")
            fid = _words(f.get("id"), 30)
            if fid in figures and path and all(w["id"] != fid for w in walks):
                path.sort(key=lambda k: k["s"])
                walks.append({"id": fid, "path": [k for i, k in enumerate(path) if not i or k["s"] - path[i - 1]["s"] > 0.02]})
        try:
            span = (min(max(_number(cam.get("from_s"), 0, 1e6), a), b) - a, min(max(_number(cam.get("to_s"), 0, 1e6), a), b) - a)
        except ValueError:
            span = (0.0, b - a)
        does = cam.get("does") if isinstance(cam.get("does"), str) and cam["does"] in camera_solve.MODES else "still"
        shots.append({"n": n, "place": place, "flat": s.get("flat") is True, "does": does, "words": _words(cam.get("words"), 80), "guesses": [first, last], "points": points, "even": cam.get("even") is not False,
                      "span": span if span[1] - span[0] > 0.1 else (0.0, b - a), "figures": walks})
    if not shots:
        raise No("The answer holds no shot of the clip. Have it read again.")
    return {"bounds": bounds, "places": places, "figures": figures, "shots": sorted(shots, key=lambda x: x["n"]), "left": list(dict.fromkeys(left))}


def read_report(text: str) -> dict:
    """The reading of a report that Gemini gave (review_run.py), with the shots its request named."""
    brief, _, answer = text.replace("\r\n", "\n").partition("\n## Gemini's report\n")
    rows = SHOT_READ.findall(brief)
    if not rows:
        raise No("The report does not say which shots were read. Have the clip read again.")
    return reading(answer, [float(rows[0][1]), *(float(b) for _, _, b in rows)])


# ----------------------------------------------------------------------------- the cameras
def cameras(read: dict, aspect: float) -> list[dict]:
    """The camera of each shot that was read: {n, does, words, cameras, within, off, sure, odd: [what the point is of]}. sure is "flat" for a picture without depth."""
    out = []
    for s in read["shots"]:
        row = {"n": s["n"], "does": s["does"], "words": s["words"]}
        if s["flat"]:
            out.append({**row, "does": "still", "cameras": [FLAT], "within": [None], "off": None, "sure": "flat", "odd": []})
            continue
        got = camera_solve.solve(s["points"], s["guesses"], aspect, s["does"])
        if s["does"] == "still":
            got["cameras"], got["within"] = got["cameras"][:1], got["within"][:1]
        for c in got["cameras"]:
            c["roll"] = c["roll"] if abs(c["roll"]) >= 1 else 0.0  # nobody tilts a camera by less; a reading does
            c["position"][1] = max(0.05, c["position"][1])
        out.append({**row, **{k: got[k] for k in ("cameras", "within", "off", "sure")}, "odd": [s["points"][i]["of"] for i in got["odd"]]})
    return out


def said(row: dict) -> str:
    """How sure a camera is, in words."""
    if row["sure"] == "flat":
        return "The picture has no depth to measure: a 35 mm camera at eye height."
    if row["within"][0] is None:
        return "A guess: too few points of the set could be read in it."
    text = {"sure": "Measured", "rough": "Roughly measured", "guess": "Hardly more than a guess"}[row["sure"]] + f": within about {max(row['within']):.1f} m"
    return f"{text}. Does not fit: {', '.join(row['odd'][:3])}." if row["odd"] else f"{text}."


# ----------------------------------------------------------------------------- into the scene
NOTE = "From clip {}"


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
    rows = {r["n"]: r for r in cameras(read, aspect)}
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
            w, h, d = (round(v, 3) for v in x["size"])
            size = {"plane": {"w": w, "d": d}, "sphere": {"r": round(max(w, h, d) / 2, 3)}, "cylinder": {"r": round(max(w, d) / 2, 3), "h": h}, "cone": {"r": round(max(w, d) / 2, 3), "h": h}}.get(x["shape"], {"w": w, "h": h, "d": d})
            ops.append({"op": "add", "id": fresh(x["name"]), "type": x["shape"], "name": x["name"], "position": put(p, x["position"]), "rotation": [0, round(x["turn"], 1), 0], "note": note, **size})
    walks = {(n, f["id"]): f["path"] for n, _ in pairs for f in shots[n]["figures"]}
    people, played, own, set_ids, stood = {}, set(), [], [o["id"] for o in ops if o["op"] == "add"], {}
    for i, (fid, f) in enumerate(read["figures"].items()):
        here = next(((n, walks[n, fid]) for n, _ in pairs if (n, fid) in walks), None)
        if here is None:
            continue
        name = cast.get((who.get(fid) if fid in who else f["cast"] or f["name"] or "").lower()) if fid not in who or who[fid] else None
        stand = {"position": put(shots[here[0]]["place"], here[1][0]["position"]), "rotation": [0, round(here[1][0]["turn"], 1), 0]}
        if name and name not in played:
            played.add(name)
            there = next((o for o in rest if o.get("note") == f"cast:{name}"), None)
            people[fid] = there["id"] if there else fresh(name)
            if not there or there["id"] in cast_ids:
                own.append(people[fid])
            if there:
                stood[people[fid]] = there
            else:
                ops.append({"op": "add", "id": people[fid], "cast": name, **stand})
        else:
            people[fid] = fresh(f["name"])
            set_ids.append(people[fid])
            ops.append({"op": "add", "id": people[fid], "type": "person", "name": f["name"], "h": round(f["height"], 2), "color": COLOURS[i % len(COLOURS)], "note": note, **stand})

    def when(sid: str, clip_s: float, n: int, snap: bool = True) -> float:
        """A moment of the clip's shot in the scene's: as far through it, on the beat of the film's song where one is near."""
        whole = read["bounds"][n] - read["bounds"][n - 1]
        s = clip_s / whole * ids[sid]
        if snap and beat and 0.02 < clip_s < whole - 0.02:
            near = round((starts[sid] + s) / beat) * beat - starts[sid]
            s = near if abs(near - s) < beat * 0.3 and 0 < near < ids[sid] else s
        return round(min(max(s, 0.0), ids[sid]), 3)

    for n, sid in pairs:
        s, row = shots[n], rows[n]
        cams = row["cameras"]
        for fid, ident in people.items():
            path = walks.get((n, fid))
            if not path:  # not in this shot: behind its camera
                c = cams[0]
                back = [a - b for a, b in zip(c["position"], c["target"])]
                far = math.hypot(back[0], back[2])
                back = [back[0] / far, back[2] / far] if far > 0.01 else [1.0, 0.0]  # it looks straight down: to the side of it
                off = 30 + 3 * abs(c["position"][1])
                ops.append({"op": "anim.place", "id": ident, "shot": sid, "position": put(s["place"], [c["position"][0] + back[0] * off, 0, c["position"][2] + back[1] * off])})
                continue
            turn = path[0]["turn"]
            ops.append({"op": "anim.place", "id": ident, "shot": sid, "position": put(s["place"], path[0]["position"]), "rotation": [0, round(turn, 1), 0]})
            t0 = when(sid, path[0]["s"], n)
            for k in path[1:]:
                t1 = when(sid, k["s"], n)
                turn += (k["turn"] - turn + 180) % 360 - 180  # the short way round
                if t1 - t0 < 0.1:  # two moments on one beat: it still goes there
                    t1 = round(min(max(when(sid, k["s"], n, False), t0 + 0.1), ids[sid]), 3)
                if t1 - t0 > 0.03:
                    ops.append({"op": "anim.move", "id": ident, "shot": sid, "at": t0, "over": round(t1 - t0, 3), "to": put(s["place"], k["position"]), "rotation": [0, round(turn, 1), 0], "ease": "linear"})
                    t0 = t1
        ops.append({"op": "key.clear", "shot": sid})
        wide = lambda c: round(max(4.0, min(800.0, 18 / max(18 / c["lens"], 18 / c["lens"] / aspect * now["width"] / now["height"]))), 1)  # noqa: E731 what the clip shows is all in it
        ease = "linear" if s["even"] else "easeInOut"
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
