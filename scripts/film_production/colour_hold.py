"""Holds the colours of an H3 take steady. H3 drifts within a clip: brighter, harder and more saturated, frame by frame.

Each frame's brightness, contrast and colour (mean and spread of luma and of both colour channels) is brought back to a
reference: the first picture the take was made from, else the take's own first half second. The curves are smoothed over a
second, so it follows the slow drift and leaves a passing hand or a lamp alone. One colour transform for a whole frame, so no
detail changes. At a hard cut it starts afresh: a later shot is held to its own first half second.

hold(clip, to, still): needs numpy and ffmpeg; without either the clip stays as ComfyUI made it."""
from __future__ import annotations

import itertools
import json
import shutil
import subprocess
from pathlib import Path

ANALYSIS_W = 256
THUMB = (48, 32)  # width and height of the grey pictures cuts are found on
CUT_SCORE, CUT_JUMP = 8.0, 0.25  # a cut changes the picture this much, and this much more than the motion beside it
HEAD_S, SMOOTH_S = 0.5, 1.0
CRF = "14"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class NotHeld(Exception):
    """Why a clip stays as it is, in a few words."""


def tool(name: str) -> str:
    at = shutil.which(name)
    if not at:
        raise NotHeld(f"{name} is not on this computer")
    return at


def facts(clip: Path) -> dict:
    """{width, height, fps, frames or None, audio, audio_s: how long its sound is, or None} of a video."""
    try:
        out = subprocess.run([tool("ffprobe"), "-v", "error", "-show_streams", "-of", "json", str(clip)], capture_output=True, creationflags=NO_WINDOW,
                             timeout=120).stdout
    except subprocess.TimeoutExpired:
        out = b""  # read below as a file that is no video
    try:
        streams = json.loads(out)["streams"]
        v = next(s for s in streams if s["codec_type"] == "video")
        num, _, den = v["avg_frame_rate"].partition("/")
        return {"width": int(v["width"]), "height": int(v["height"]), "fps": int(num) / int(den or 1),
                "frames": int(v["nb_frames"]) if str(v.get("nb_frames", "")).isdigit() else None,
                "audio": any(s["codec_type"] == "audio" for s in streams),
                "audio_s": next((float(s["duration"]) for s in streams if s["codec_type"] == "audio" and s.get("duration")), None), "space": v.get("color_space")}
    except (ValueError, KeyError, StopIteration, ZeroDivisionError):
        raise NotHeld("the clip does not read as a video") from None


def _frames(np, clip: Path, w: int, h: int, scale: bool):
    """The frames of a video or a picture, one after the other, as [h, w, 3] of 0 to 1."""
    cmd = [tool("ffmpeg"), "-v", "error", "-i", str(clip), "-an", *(["-vf", f"scale={w}:{h}:flags=area"] if scale else []), "-fps_mode", "passthrough",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    try:
        while len(raw := p.stdout.read(w * h * 3)) == w * h * 3:
            yield np.frombuffer(raw, np.uint8).reshape(h, w, 3).astype(np.float32) / 255
    finally:
        p.stdout.close()
        p.kill()
        p.wait()


def apart(one: Path, start: int, two: Path, n: int) -> float:
    """The mean difference in grey levels, 0 to 255, between n frames of `one` from `start` and the first n of `two`, both scaled small."""
    try:
        import numpy as np
    except ImportError:
        raise NotHeld("numpy is not installed (py -m pip install numpy)") from None
    grey = [[x.mean(2) for x in itertools.islice(_frames(np, clip, *THUMB, True), at, at + n)] for clip, at in ((one, start), (two, 0))]
    if not all(grey):
        raise NotHeld("their frames do not read")
    return float(np.mean([np.abs(a - b).mean() for a, b in zip(*grey)]) * 255)


def _matrices(np):
    to = np.array([[0.299, 0.587, 0.114], [-0.168736, -0.331264, 0.5], [0.5, -0.418688, -0.081312]])
    return to, np.linalg.inv(to)


def read(np, clip: Path, w: int, h: int):
    """(what each frame's colours are, [n, 6]; its small grey picture, [n, 1536], for the cuts)."""
    small = (min(ANALYSIS_W, w), max(1, round(h * min(ANALYSIS_W, w) / w)))
    to, stats, thumbs = _matrices(np)[0], [], []
    tw, th = THUMB[1], THUMB[0]
    for x in _frames(np, clip, *small, True):
        y = x.astype(np.float64) @ to.T
        stats.append(np.concatenate([y.mean((0, 1)), y.std((0, 1))]))
        rows = np.linspace(0, small[1], th + 1).astype(int)
        cols = np.linspace(0, small[0], tw + 1).astype(int)
        grey = np.add.reduceat(np.add.reduceat(y[..., 0], rows[:-1], 0), cols[:-1], 1) / (
            np.maximum(np.diff(rows), 1)[:, None] * np.maximum(np.diff(cols), 1)[None])
        t = grey.ravel() - grey.mean()
        thumbs.append(t / (np.linalg.norm(t) + 1e-9))
    if not stats:
        raise NotHeld("the clip has no frames")
    return np.stack(stats), np.stack(thumbs)


def cuts(thumbs, fps: float) -> list[int]:
    """Where a new shot starts: a change across a frame that is far larger than the motion on either side of it."""
    n, s, hits = len(thumbs), max(1, round(fps / 24)), []
    for i in range(s, n - s):
        jump = 1 - float(thumbs[i - s] @ thumbs[i + s])
        sides = [1 - float(thumbs[j] @ thumbs[j + s]) for j in (i - 2 * s, i + s) if 0 <= j and j + s < n]
        score = jump / (max(sides) + 0.02) if sides else 0.0
        if score > CUT_SCORE and jump > CUT_JUMP:
            hits.append((i, score))
    out: list[tuple[int, float]] = []
    for i, score in hits:
        if out and i - out[-1][0] <= 3 * s:
            if score > out[-1][1]:
                out[-1] = (i, score)
        else:
            out.append((i, score))
    return [i for i, _ in out]


def smooth(np, curve, sigma: float):
    if sigma <= 0 or len(curve) < 2:
        return curve
    r = max(1, int(3 * sigma))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    wide = np.pad(curve, ((r, r), (0, 0)), mode="edge")
    return np.stack([np.convolve(wide[:, c], k, "valid") for c in range(curve.shape[1])], 1)


def plan(np, stats, thumbs, fps: float, still=None):
    """(a colour transform for each frame, [n, 3, 3] and [n, 3]; where each shot starts). still: the first picture's colours."""
    to, back = _matrices(np)
    starts, mats, offs = [0, *cuts(thumbs, fps)], [], []
    for k, (a, b) in enumerate(zip(starts, [*starts[1:], len(stats)])):
        seg = stats[a:b]
        target = still if k == 0 and still is not None else seg[:max(1, round(HEAD_S * fps))].mean(0)
        now = smooth(np, seg, SMOOTH_S * fps)
        gain = target[3:] / np.maximum(now[:, 3:], 1e-6)
        mats.append(np.einsum("ij,nj,jk->nik", back, gain, to))
        offs.append((target[:3] - gain * now[:, :3]) @ back.T)
    return np.concatenate(mats), np.concatenate(offs), starts


def hold(clip: Path, to: Path, still: Path | None = None) -> str:
    """`clip` with its colours held, as `to`; the sentence says to what. NotHeld: nothing was written, and why."""
    try:
        import numpy as np
    except ImportError:
        raise NotHeld("numpy is not installed (py -m pip install numpy)") from None
    f = facts(clip)
    w, h, fps = f["width"], f["height"], f["fps"]
    stats, thumbs = read(np, clip, w, h)
    ref = read(np, still, w, h)[0][0] if still else None
    mats, offs, starts = plan(np, stats, thumbs, fps, ref)
    space = [] if f["space"] != "bt709" else ["-vf", "scale=out_color_matrix=bt709:out_range=tv", "-colorspace", "bt709",
                                              "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]  # as the clip has it
    cmd = [tool("ffmpeg"), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", f"{fps:g}", "-i", "-", "-i", str(clip),
           "-map", "0:v", "-map", "1:a?", "-map_metadata", "1", *space, "-c:v", "libx264", "-crf", CRF, "-pix_fmt", "yuv420p", "-c:a", "copy",
           "-movflags", "+faststart+use_metadata_tags", str(to)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    n = 0
    try:
        for x, m, o in zip(_frames(np, clip, w, h, False), mats.astype(np.float32), offs.astype(np.float32)):
            p.stdin.write((np.clip(x @ m.T + o, 0, 1) * 255 + 0.5).astype(np.uint8).tobytes())
            n += 1
        p.stdin.close()
    except OSError:
        pass
    if p.wait() != 0 or n != len(stats):
        to.unlink(missing_ok=True)
        raise NotHeld("ffmpeg did not write the held clip")
    return ("to the first picture" if still else "to its own first half second") + (
        f"; {len(starts) - 1} cut{'s' if len(starts) > 2 else ''}, each shot after one to its own start" if len(starts) > 1 else "")
