"""A film's whole cut in one piece, for a review: its approved takes in scene order with their own sound and the laid sounds
under them, on one clock that starts at 0 (cut_reel.layout), the ffmpeg commands that join it into one file
(cut_reel.commands), and each shot's time in the plan against the time it was seen at (cut_reel.table).

What stands where is the Cut page's and the edit list's rule (edit_list.py): the scenes follow one another, an approved take
starts where its job starts, an earlier job wins an overlap, a take shorter than its span ends where it ends, and a span
with no approved take stays black. Sounds are cut at their scene's ends. Reads the ledger and asks for a file's facts through
`probe`; writes and runs nothing. The file it describes lives in a review's own temp folder and goes with it.
"""
from __future__ import annotations

import hashlib
import json
import math
import subprocess
from pathlib import Path

from film_production import fp

LIST_SUFFIX = ".cut.json"  # beside a report: what the cut held, the plan's times and the times seen (note)
SOUND_BPS = 128_000
LEAST_BPS = 150_000  # under this a picture of 480 lines says little: the film is too long for one review
MOST_BPS = 4_000_000
FULL_BPS = 900_000  # under this, 480 lines in place of 720
ROOM = 0.9  # of the cap: what the container and the encoder's drift may take
EDGE_S = 0.05  # a time this close is the same
LINE_MAX = 30_000  # characters of one command: Windows takes 32767
AT_ONCE = (24, 8, 2)  # inputs of one command, when a cut has too many for one


def _num(x, other: float = 0.0) -> float:
    """A number of the ledger, or `other` for a hand edit that is none."""
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else other


def span_of(sh: dict) -> tuple[float, float] | None:
    r = sh.get("range_s")
    ok = isinstance(r, list) and len(r) == 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in r)
    return (float(r[0]), float(r[1])) if ok and 0 <= r[0] < r[1] else None


def _file(L, stored, kind: str) -> Path | None:
    p = fp.abs_path(L, stored) if isinstance(stored, str) and stored else None
    return p if p and p.is_file() and p.suffix.lower() in fp.REF_KINDS[kind] else None


def fps_of(data) -> float:
    fps = (data.get("format") or {}).get("fps")
    return float(fps) if isinstance(fps, (int, float)) and not isinstance(fps, bool) and 0 < fps <= 240 else 24.0


def layout(L, film: dict, probe=None) -> dict:
    """{fps, length_s, shots, takes, sounds, gaps, left_out}, every time on the film's clock. shots: {id, scene, plan (start,
    end) or None, takes [{job, n}], covered_s}; takes: {scene, job, n, path, file, src_s, at_s, end_s, sound}; sounds: {scene,
    id, label, words, path, file, src_s, at_s, end_s, gain_db}; gaps: [start, end, scene, why it is black]; scene_s: each scene's length; held: what the ledger lays on
    the cut, whatever the files hold. probe(file) -> {duration, sound} or
    None; without it a take is taken to fill its span and the sounds are not laid."""
    data, fps = L.data, fps_of(L.data)
    snap = lambda s: int(s * fps + 0.5) / fps  # noqa: E731
    out = {"fps": fps, "length_s": 0.0, "shots": [], "takes": [], "sounds": [], "gaps": [], "left_out": [], "held": [],
           "scene_s": {}}
    off = 0.0
    for sc in fp.film_scenes(data, film):
        sid, spans = sc["id"], {sh["id"]: span_of(sh) for sh in sc["shots"]}
        length = snap(max((b for s in spans.values() if s for b in s[1:]), default=0.0))
        out["scene_s"][sid] = length
        if not length:
            out["left_out"].append(f"{sid}: no shot of it has a time yet")
        jobs, whys = [], []  # whys: [start, end, why nothing of a job's approved take is there]
        for jb in fp.ladder_jobs(sc):
            mine = [spans[x] for x in jb.get("shots") or [] if spans.get(x)]
            approved = [t for t in sorted(jb["takes"], key=lambda t: t.get("n") or 0, reverse=True) if t.get("verdict") == "approved"]
            made = [(t, f) for t in approved if (f := _file(L, t.get("path"), "video"))]
            if mine and approved and not made:
                whys.append((min(a for a, _ in mine), max(b for _, b in mine),
                             f"the file of take {approved[0]['n']} of {jb['id']}, which is approved, is not on this PC"))
            if mine and made:
                jobs.append((min(a for a, _ in mine), jb["id"], max(b for _, b in mine), *made[0]))
        out["held"].append([sid, [[jid, t["n"], t["path"], t.get("sha1"), start] for start, jid, _, t, _ in sorted(jobs, key=lambda j: j[:2])],
                            [[x.get(k) for k in ("id", "path", "sha1", "at_s", "in_s", "gain_db", "mute")]
                             for x in sc.get("audio") or []]])
        cur, laid = 0.0, []

        def black(a: float, b: float) -> None:
            said = list(dict.fromkeys(w for x, y, w in whys if min(b, y) - max(a, x) > EDGE_S))
            out["gaps"].append([off + a, off + b, sid, "; ".join(said) or "no approved take"])

        for start, jid, end, t, f in sorted(jobs, key=lambda j: j[:2]):
            facts = (probe(f) if probe else None) or {}
            a, b = max(snap(start), cur), min(snap(end), length)
            if probe and facts.get("duration") is None:
                whys.append((start, end, f"take {t['n']} of {jid}, which is approved, cannot be read as a video"))
                out["left_out"].append(f"{sid}: take {t['n']} of {jid} cannot be read as a video")
                continue
            if facts.get("duration") is not None:
                ends = snap(start) + int(facts["duration"] * fps + 0.5) / fps
                if ends < b:
                    whys.append((ends, b, f"take {t['n']} of {jid} is shorter than its shots and has ended"))
                    b = ends
            if b - a < 0.5 / fps:
                out["left_out"].append(f"{sid}: take {t['n']} of {jid} has nothing to show in its span")
                continue
            if a - cur > 1.5 / fps:  # a single frame is rounding
                black(cur, a)
            else:
                a = cur
            laid.append({"scene": sid, "job": jid, "n": t["n"], "path": t["path"], "sha1": t.get("sha1"), "file": f,
                         "src_s": max(0.0, a - snap(start)), "at_s": off + a, "end_s": off + b,
                         "sound": bool(facts.get("sound"))})
            cur = b
        if length - cur > 1.5 / fps:
            black(cur, length)
        elif laid:
            laid[-1]["end_s"] = off + length
        for sh in sc["shots"]:
            s = spans[sh["id"]]
            on = [(t, min(t["end_s"], off + s[1]) - max(t["at_s"], off + s[0])) for t in laid] if s else []
            on = [(t, n) for t, n in on if n > EDGE_S]
            out["shots"].append({"id": sh["id"], "scene": sid, "plan": [round(off + x, 3) for x in s] if s else None,
                                 "takes": [{"job": t["job"], "n": t["n"]} for t, _ in on],
                                 "covered_s": round(sum(n for _, n in on), 3)})
        for x in sc.get("audio") or [] if probe and length else []:
            name = f"{sid}: sound {x.get('id')}"
            f = _file(L, x.get("path"), "audio")
            facts = probe(f) if f else None
            if x.get("mute") or not f or not facts or facts.get("duration") is None:
                out["left_out"].append(f"{name} " + ("is muted" if x.get("mute") else "has no file on this PC" if not f
                                                     else "could not be read"))
                continue
            at, skip = _num(x.get("at_s")), max(0.0, _num(x.get("in_s")))
            a, src = max(0.0, at), skip + max(0.0, -at)
            b = min(length, a + facts["duration"] - src)
            if b - a < 0.5 / fps:
                out["left_out"].append(f"{name} plays outside its scene")
                continue
            made_from = x.get("made_from") if isinstance(x.get("made_from"), dict) else {}
            line = next((ln for ln in sc.get("lines") or [] if ln.get("id") == made_from.get("line")), None)
            out["sounds"].append({"scene": sid, "id": x.get("id"), "label": x.get("label") or x.get("kind") or "",
                                  "words": f"{line.get('who') or 'someone'}: {line.get('text') or ''}" if line else "", "path": x["path"],
                                  "sha1": x.get("sha1"), "file": f, "src_s": src, "at_s": off + a, "end_s": off + b,
                                  "gain_db": _num(x.get("gain_db"))})
        out["takes"] += laid
        off += length
    out["length_s"] = round(off, 3)
    return out


def mark(cut: dict) -> str:
    """What the ledger lays on the cut and the plan's times: a review of another mark is of an earlier cut."""
    return hashlib.sha1(json.dumps([cut["held"], [[s["id"], s["plan"]] for s in cut["shots"]]]).encode("utf-8")).hexdigest()[:12]


def bitrate(length_s: float, cap: int) -> int:
    """The picture's bits a second that keep the file inside the cap."""
    return int(cap * ROOM * 8 / length_s) - SOUND_BPS


def at_most(length_s: float, cap: int) -> int:
    """The bytes the joined file stays under: its rates, with the second of picture the encoder may run ahead."""
    return min(cap, int(1.02 * (picture_bits(length_s, cap) * (length_s + 1) + SOUND_BPS * length_s) / 8))


def picture_bits(length_s: float, cap: int) -> int:
    return min(bitrate(length_s, cap), MOST_BPS)


def too_long(length_s: float, cap: int) -> bool:
    return bitrate(length_s, cap) < LEAST_BPS


def longest_s(cap: int) -> int:
    return int(cap * ROOM * 8 / (LEAST_BPS + SOUND_BPS))


def frame_size(aspect, bits: int) -> tuple[int, int]:
    """Width and height: 720 on the short side, 480 when there are few bits for it; 16:9 for an aspect that is not two numbers."""
    try:
        w, h = (float(x) for x in str(aspect).lower().replace("x", ":").replace("/", ":").split(":"))
        ratio = w / h if w > 0 and h > 0 and 0.2 <= w / h <= 5 else 16 / 9
    except (ValueError, ZeroDivisionError):
        ratio = 16 / 9
    side = 720 if bits >= FULL_BPS else 480
    even = lambda x: 2 * round(x / 2)  # noqa: E731
    return (even(side * ratio), side) if ratio >= 1 else (side, even(side / ratio))


def commands(ffmpeg: list[str], cut: dict, aspect, cap: int, out: Path) -> tuple[list[list[str]], dict[str, str]]:
    """The ffmpeg runs that join the cut into `out`, in order, and the text files they read, by name. One run, or for a cut
    with too many files for one command: its pictures and its sounds in parts, then the parts together. The parts and the text
    files are named without a folder: they are run in a folder of their own."""
    whole = _join(ffmpeg, cut, aspect, cap, _pieces(cut), cut["takes"], cut["sounds"], out)
    if len(subprocess.list2cmdline(whole)) <= LINE_MAX:
        return [whole], {}
    pieces, heard = _pieces(cut), [*(t for t in cut["takes"] if t["sound"]), *cut["sounds"]]
    for n in AT_ONCE:
        some = lambda xs: [xs[i:i + n] for i in range(0, len(xs), n)]  # noqa: B023, E731
        pictures = [_join(ffmpeg, cut, aspect, cap, p, [], [], Path(f"part_{i:03d}.mov")) for i, p in enumerate(some(pieces))]
        sounds = [_join(ffmpeg, cut, aspect, cap, [], [x for x in p if "job" in x], [x for x in p if "job" not in x], Path(f"sound_{i:03d}.wav"))
                  for i, p in enumerate(some(heard))]
        if max(len(subprocess.list2cmdline(c)) for c in [*pictures, *sounds]) <= LINE_MAX:
            break
    names = [c[-1] for c in sounds]
    mix = "".join(f"[{i}:a:0]" for i in range(1, len(names) + 1)) + f"amix=inputs={len(names)}:duration=first:normalize=0[a]"
    last = [*ffmpeg, *QUIET, "-f", "concat", "-safe", "0", "-i", "parts.txt", *(x for f in names for x in ("-i", f)),
            *(["-filter_complex", mix] if names else []), "-map", "0:v:0", *(["-map", "[a]"] if names else []),
            *_encode(cut, cap, bool(names)), str(out)]
    return [*pictures, *sounds, last], {"parts.txt": "".join(f"file '{c[-1]}'\n" for c in pictures)}


QUIET = ("-hide_banner", "-loglevel", "error", "-y")


def _pieces(cut: dict) -> list[tuple]:
    """(start, end, take or None for black), in order."""
    return sorted([(t["at_s"], t["end_s"], t) for t in cut["takes"]] + [(g[0], g[1], None) for g in cut["gaps"]], key=lambda p: p[0])


def _encode(cut: dict, cap: int, sound: bool) -> list[str]:
    bits = str(picture_bits(cut["length_s"], cap))
    return [*(["-c:a", "aac", "-b:a", str(SOUND_BPS)] if sound else []), "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-maxrate", bits, "-bufsize", bits, "-movflags", "+faststart"]


def _join(ffmpeg: list[str], cut: dict, aspect, cap: int, pieces: list[tuple], heard: list[dict], sounds: list[dict], out: Path) -> list[str]:
    """One run: the pieces' pictures one after another, and under them, on the cut's whole clock, the own sound of the takes in
    `heard` and the laid `sounds`. Into a .mov or a .wav it makes a part, whose picture or sound loses next to nothing."""
    fps = cut["fps"]
    w, h = frame_size(aspect, picture_bits(cut["length_s"], cap))
    frames = lambda s: int(s * fps + 0.5)  # noqa: E731
    args, chains, video, audio = [], [], [], []
    laid = {id(t) for t in heard if t["sound"]}

    def add(x: dict) -> int:
        args.extend(["-ss", f"{x['src_s']:.3f}", "-t", f"{x['end_s'] - x['at_s']:.3f}", "-i", str(x["file"])])
        return args.count("-i") - 1

    def lay(i: int, x: dict, gain: str) -> None:
        chains.append(f"[{i}:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS{gain},"
                      f"adelay={round(x['at_s'] * 1000)}:all=1[a{len(audio)}]")
        audio.append(f"[a{len(audio)}]")

    for k, (a, b, t) in enumerate(pieces):
        n = frames(b) - frames(a)
        if t is None:
            chains.append(f"color=c=black:s={w}x{h}:r={fps:g},trim=end_frame={n},setsar=1,format=yuv420p[v{k}]")
        else:
            i = add(t)
            chains.append(f"[{i}:v:0]setpts=PTS-STARTPTS,scale={w}:{h}:force_original_aspect_ratio=decrease,"
                          f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps:g},tpad=stop=-1:stop_mode=clone,"
                          f"trim=end_frame={n},setpts=PTS-STARTPTS,format=yuv420p[v{k}]")
            if id(t) in laid:
                laid.discard(id(t))
                lay(i, t, "")
        video.append(f"[v{k}]")
    for t in heard:  # its picture is in another part
        if id(t) in laid:
            lay(add(t), t, "")
    for x in sounds:
        lay(add(x), x, f",volume={x['gain_db']:g}dB")
    if video:
        chains.append(f"{''.join(video)}concat=n={len(video)}:v=1:a=0[v]")
    if audio:
        chains.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={cut['length_s']:.3f}[base]")
        chains.append(f"[base]{''.join(audio)}amix=inputs={len(audio) + 1}:duration=first:normalize=0[a]")
    encode = (["-c:v", "libx264", "-preset", "ultrafast", "-crf", "10", "-bf", "0"] if out.suffix == ".mov"
              else ["-c:a", "pcm_f32le"] if out.suffix == ".wav" else _encode(cut, cap, bool(audio)))
    return [*ffmpeg, *QUIET, *args, "-filter_complex", ";".join(chains), *(["-map", "[v]"] if video else []),
            *(["-map", "[a]"] if audio else []), *encode, str(out)]


def note(cut: dict, film: dict, seen: dict) -> dict:
    """The list kept beside a report. seen: {shot id: [start, end], or None for a shot said not to be seen}."""
    return {"film": film["id"], "mark": mark(cut), "length_s": cut["length_s"],
            "takes": [{k: t[k] for k in ("scene", "job", "n", "path", "at_s", "end_s")} for t in cut["takes"]],
            "sounds": [{k: x[k] for k in ("scene", "id", "path", "at_s", "end_s")} for x in cut["sounds"]],
            "shots": [{"id": s["id"], "plan": s["plan"], **({"seen": seen[s["id"]]} if s["id"] in seen else {})}
                      for s in cut["shots"]]}


def _pair(x) -> list | None:
    ok = isinstance(x, list) and len(x) == 2 and all(isinstance(y, (int, float)) and not isinstance(y, bool) for y in x)
    return x if ok and x[0] <= x[1] else None


def table(cut: dict, kept: dict | None) -> list[dict]:
    """The film's shots in order, the plan's time against the time seen: the layout's shots, each with `watched` ("seen", "not
    seen", or None: no time was read for it), `seen` and, where the plan's time is still the one it was watched against,
    `starts_s` and `runs_s`: how much later it starts and how much longer it runs than planned."""
    was = {s["id"]: s for s in (kept or {}).get("shots") or [] if isinstance(s, dict) and isinstance(s.get("id"), str)}
    rows = []
    for s in cut["shots"]:
        w = was.get(s["id"]) or {}
        seen, row = _pair(w.get("seen")), {**s, "watched": None, "seen": None, "starts_s": None, "runs_s": None}
        if seen or ("seen" in w and w["seen"] is None):
            row.update(watched="seen" if seen else "not seen", seen=seen)
        if seen and s["plan"] and w.get("plan") == s["plan"]:
            a, b = s["plan"]
            row.update(starts_s=round(seen[0] - a, 2), runs_s=round(seen[1] - seen[0] - (b - a), 2))
        rows.append(row)
    return rows
