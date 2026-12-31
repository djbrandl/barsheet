"""A stretch of a clip made ready for a take to follow: the stretch itself, and its depth, skeleton or motion track (track_make.py, run with ComfyUI's own Python on this
PC). Each is a video in <world>/tracks/, made once and watched on the page before a take gets it. One is made at a time: they share the graphics card. The ledger is not
written, and nothing is uploaded."""
from __future__ import annotations

import functools
import logging
import os
import shutil
import subprocess
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path

from film_production import review_run
from film_production.core import files as files_, kinds, settings

log = logging.getLogger("film_desk")
FOLDER = "tracks"
TOOL = Path(__file__).resolve().parents[1] / "track_make.py"
FPS, HEIGHT = 24, 720  # what every paid model takes, and no more than it looks at
MOST_S = 1800  # one track
STOP_S = 15.0
NEEDS = {  # what of ComfyUI's folder each is made with, and what it is called there
    "depth": ("custom_nodes/comfyui_controlnet_aux/ckpts/depth-anything/Depth-Anything-V2-Large/depth_anything_v2_vitl.pth", "the node pack comfyui_controlnet_aux with its model Depth Anything V2 Large"),
    "skeleton": ("models/ultralytics/pose/yolo11m-pose.pt", "the model yolo11m-pose.pt in models/ultralytics/pose"),
}
FAILED = "The track could not be made. Try again, or use the clip itself."


class No(ValueError):
    """Why there is none, in a sentence for the director."""


def why_not(kind: str) -> str | None:
    """Why this kind cannot be made on this PC now; None: it can."""
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        return "ffmpeg is not on this PC. Install it first."
    if kind == "raw":
        return None
    home = settings.comfy_home()
    if home is None:
        return "It is made with ComfyUI's tools. Set ComfyUI's folder under Tools and keys."
    if settings.comfy_python() is None:
        return "ComfyUI's own Python was not found in its folder or beside it."
    path, words = NEEDS.get(kind, (None, None))
    return f"ComfyUI lacks {words}." if path and not (home / path).is_file() else None


@functools.lru_cache(maxsize=64)
def length_of(clip: Path, sha1: str) -> float:
    """Seconds of a clip's picture, whose sound may go on; 0: it does not say."""
    times = _pictures(clip)
    return max(times) - min(times) + (max(times) - min(times)) / (len(times) - 1) if len(times) > 1 else 0.0


def _pictures(clip: Path) -> list[float]:
    """The moment of each picture of a video."""
    tool = shutil.which("ffprobe")
    if not tool:
        return []
    got = subprocess.run([tool, "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time", "-of", "csv=p=0", str(clip)], stdin=subprocess.DEVNULL,
                         capture_output=True, text=True, timeout=60, creationflags=review_run.NO_WINDOW)
    return [float(x) for line in got.stdout.splitlines() if (x := line.strip(" ,\r")) not in ("", "N/A")]


@dataclass
class Stretch:
    """What is asked for: seconds of a clip, as one kind. caption: where a burned-in caption stands, as parts of the height."""
    rid: str
    clip: Path
    sha1: str
    start: float
    seconds: float
    kind: str
    caption: tuple | None = None

    def named(self, kind: str) -> str:
        cap = "_c" + "-".join(f"{round(x * 100)}" for x in self.caption) if self.caption and kind in ("depth", "motion") else ""
        return f"{self.rid}_{self.sha1[:8]}_{round(self.start * 1000)}_{round(self.seconds * 1000)}_{kind}{cap}.mp4"


@dataclass
class Making:
    file: Path
    share: float = 0.0
    stopped: bool = False
    proc: subprocess.Popen | None = None
    done: threading.Event = field(default_factory=threading.Event)


class Tracks:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._now: Making | None = None
        self._failed: dict[str, str] = {}
        self._over = False

    def view(self, base: Path, s: Stretch) -> dict:
        """{state: none | making | failed | ready, share, why, path, raw: the stretch itself where it is there, busy: another one is being made}."""
        f, raw = (base / FOLDER / s.named(k) for k in (s.kind, "raw"))
        with self._lock:
            now, failed = self._now, self._failed.get(str(f))
        mine = now if now and now.file == f else None
        state = "making" if mine else "ready" if f.is_file() else "failed" if failed else "none"
        return {"state": state, "share": round(mine.share, 3) if mine else None, "why": failed if state == "failed" else None,
                "path": f"{FOLDER}/{f.name}" if state == "ready" else None, "raw": f"{FOLDER}/{raw.name}" if raw.is_file() else None, "busy": bool(now and not mine)}

    def make(self, base: Path, s: Stretch) -> None:
        if why := why_not(s.kind):
            raise No(why)
        f = base / FOLDER / s.named(s.kind)
        with self._lock:
            if f.is_file() or self._now and self._now.file == f:
                return
            if self._now or self._over:
                raise No("Another track is being made now. Wait for it, then press again.")
            it = self._now = Making(f)
            self._failed.pop(str(f), None)
        threading.Thread(target=self._run, args=(it, base, s), daemon=True).start()

    def stop(self, over: bool = False) -> None:
        """What is being made ends and leaves nothing. over: the desk closes, and nothing more is made."""
        with self._lock:
            self._over = self._over or over
            it = self._now
            if it is None:
                return
            it.stopped, p = True, it.proc
        if p:
            review_run.kill_tree(p)
        it.done.wait(STOP_S)

    def _call(self, it: Making, cmd: list) -> tuple[int, str]:
        """(its exit code, the last it said)."""
        env = {**os.environ, "YOLO_AUTOINSTALL": "false", "YOLO_OFFLINE": "true", "PYTHONIOENCODING": "utf-8"}
        with self._lock:
            if it.stopped:
                return 1, ""
            it.proc = p = subprocess.Popen([str(x) for x in cmd], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                           env=env, creationflags=review_run.NO_WINDOW)
        clock = threading.Timer(MOST_S, review_run.kill_tree, (p,))
        clock.start()
        said: list[str] = []
        try:
            for line in p.stdout:
                if line.startswith("progress "):
                    it.share = float(line.split()[1])
                elif line.strip():
                    said = [*said[-30:], line.strip()]
            return p.wait(), "\n".join(said)
        finally:
            clock.cancel()
            if p.poll() is None:
                review_run.kill_tree(p)

    def _run(self, it: Making, base: Path, s: Stretch) -> None:
        why = ""
        try:
            raw = base / FOLDER / s.named("raw")
            raw.parent.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="barsheet-track-", ignore_cleanup_errors=True) as tmp:
                if not raw.is_file():
                    n, made = round(s.seconds * FPS), Path(tmp).resolve() / raw.name
                    code, said = self._call(it, [shutil.which("ffmpeg"), "-v", "error", "-y", "-ss", f"{s.start:.3f}", "-i", s.clip.resolve(), "-map", "0:v:0", "-an", "-vf",
                                                 f"fps={FPS},scale='if(gt(iw,ih),-2,min(iw,{HEIGHT}))':'if(gt(iw,ih),min(ih,{HEIGHT}),-2)',setsar=1,crop=trunc(iw/2)*2:trunc(ih/2)*2,tpad=stop_mode=clone:stop=3",
                                                 "-frames:v", n, "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-g", "6", "-bf", "0", "-pix_fmt", "yuv420p", "-movflags", "+faststart", made])
                    if code or not made.is_file():
                        raise RuntimeError(f"ffmpeg: {said[-800:]}")
                    if len(_pictures(made)) != n:
                        raise No("The clip's picture ends before this stretch does. Choose a shorter one.")
                    files_.copy_new(made, raw)
                if s.kind != "raw":
                    made = Path(tmp).resolve() / it.file.name
                    code, said = self._call(it, [settings.comfy_python(), "-I", "-B", TOOL, raw, made, "--kind", s.kind, "--home", settings.comfy_home(), *(["--caption", *s.caption] if s.caption else [])])
                    if code == 3 and "NO: " in said:
                        why = said.rpartition("NO: ")[2]
                    elif code or not made.is_file():
                        raise RuntimeError(f"track_make.py exited {code}: {said[-1500:]}")
                    else:
                        files_.copy_new(made, it.file)
        except No as exc:
            why = str(exc)
        except Exception:
            if not it.stopped:
                log.exception("no %s track of %s was made", s.kind, s.rid)
            why = FAILED
        with self._lock:
            self._now = None
            if why and not it.stopped:
                self._failed[str(it.file)] = why
        it.done.set()


KINDS = tuple(kinds.TRACKS)
