"""The 3D Blockout page's canvas (scripts/blockout), run beside the desk: one Node process for each scene that is open, on a port of its own.

The canvas holds the set, the blocks and the cameras, in <world>/blockout3d/<scene>/scene.json. Which shots there are, their lengths, the frame and
the song are the ledger's: facts() reads them, and open() hands them over each time the page looks. A scene becomes a video on the director's
press only: the page that has it open draws it, export() writes it beside the blockouts Blender makes, in the same files, and clip() cuts
from it, or from one of Blender's, what a take is about.
"""
from __future__ import annotations

import http.client
import importlib.util
import json
import logging
import os
import queue
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from functools import lru_cache
from pathlib import Path

from film_production import clip_layout, cut_reel, fp, review_run
from film_production.clip_layout import FONT, FONTS
from film_production.core import cut as cut_, files as files_, film_format, names, shelf

log = logging.getLogger("film-desk")
ROOT = Path(__file__).resolve().parents[3]
LAUNCHER = ROOT / "scripts/blockout/server/barsheet.mjs"
FOLDER = "blockout3d"
LAID = "clip.json"  # beside scene.json: which clip was laid out there last
MOST = 4  # canvases that run at once: the one looked at longest ago makes room
START_S = 20.0
EXPORT_S = 16 * 60.0  # a little more than the canvas gives its page (server/barsheet.mjs)
NODE_AT_LEAST = 20
SOUNDS = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".flac", ".webm")  # what the canvas plays (core/doc.js AUDIO_FILE)
PASSED_ON = ("PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "HOME", "USERPROFILE")  # and no key of any service
NOT_STARTED = "The 3D canvas did not start. The server log has the reason."
NOT_MADE = "The video could not be made. The server log has the reason."


class No(ValueError):
    """Why not, in a sentence for the director."""


# ----------------------------------------------------------------------------- Node
_FIT: set[str] = set()  # the Node that answered and is new enough; any other is asked again, so that a mended one is seen


def node() -> str | None:
    return os.environ.get("FILM_NODE") or shutil.which("node")


def _version(path: str) -> int | None:
    try:
        said = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=20, creationflags=review_run.NO_WINDOW).stdout
    except (OSError, subprocess.SubprocessError):
        log.warning("Node did not say its version", exc_info=True)
        return None
    m = re.match(r"v(\d+)\.", said)
    return int(m[1]) if m else None


def why_no_node() -> str | None:
    path = node()
    if not path:
        return "Node is not on this PC. Install it from nodejs.org, then start barsheet again."
    if path in _FIT:
        return None
    v = _version(path)
    if v is None:
        return "Node is on this PC but does not answer. Install it again from nodejs.org."
    if v < NODE_AT_LEAST:
        return f"Node {v} is on this PC, and the 3D canvas needs {NODE_AT_LEAST} or newer."
    _FIT.add(path)
    return None


# ----------------------------------------------------------------------------- what the ledger holds of a scene
def _song(L, sc: dict, starts: float) -> dict | None:
    for x in fp.scene_sounds(L, sc):
        if x.get("kind") != "song" or not x.get("path"):
            continue
        try:
            at = files_.named(L.dir.resolve(), x["path"]).file
        except (OSError, ValueError, files_.NotAPath):
            continue
        ext = at.suffix.lower()
        if ext not in SOUNDS or not at.is_file():
            continue
        key = re.sub(r"[^a-z0-9]", "", str(x.get("sha1") or x.get("id") or "").lower())[:12]
        return {"file": f"song-{key or 'file'}{ext}", "name": x.get("label") or at.name, "path": str(at), "muted": bool(x.get("mute")),
                "offset": round((x.get("at_s") or 0) - (x.get("in_s") or 0) - starts, 3), "in": round(x.get("in_s") or 0, 3),
                "volume": round(min(2.0, 10 ** ((x.get("gain_db") or 0) / 20)), 3)}
    return None


def _models(L) -> list[dict]:
    """The world's 3D models whose file is there, in the library's order. `v` follows the file itself, which may be written over outside the desk."""
    out, called = [], names.book(L.data)
    with files_.for_show(L.dir):
        for e in fp.library_of(L.data):
            path = fp.abs_path(L, shelf.path(e)) if e.get("kind") == "model" and shelf.path(e) else None
            if path is None:
                continue
            try:
                v = files_.sha1(path)[:8]
            except OSError:
                continue
            out.append({"id": e["id"], "file": f"{e['id'].lower()}.glb", "name": called[f"library:{e['id']}"]["name"], "v": v, "path": str(path.absolute())})
    return out


def facts(L, sc: dict, shots: list[dict]) -> tuple[dict | None, list[str]]:
    """(what the canvas lays its scene over: core/barsheet.js fit, the shots left out because they have no time). shots: the scene's, as the desk lists
    them. None: no shot has a time. Frames are counted on the scene's clock, so that every cut falls where the film has it."""
    data = L.data
    film = next((f for f in data.get("films") or [] if f["id"] == sc.get("film")), None)
    fps = cut_reel.fps_of(data, film)
    fps = int(fps) if fps == int(fps) else fps
    frame = lambda s: int(s * fps + 0.5)  # noqa: E731
    laid, left = [], []
    for s in shots:
        n = frame(s["range_s"][1]) - frame(s["range_s"][0]) if s["range_s"] else 0
        if n < 1:
            left.append(s["id"])
        else:
            laid.append({"id": s["id"], "name": s["short"], "frames": n, "lens": s["lens"] if isinstance(s["lens"], (int, float)) and 4 <= s["lens"] <= 400 else None})
    if not laid:
        return None, left
    form = film_format.of_scene(data, sc)
    width, height = cut_reel.frame_size(form.get("aspect"), cut_reel.MOST_BPS)
    grid = {"bpm": form["bpm"], "beats": int(film_format.METRE.fullmatch(str(form["meter"]))[1])} if film_format.bar_seconds(form.get("bpm"), form.get("meter")) else None
    book = (data.get("bible") or {}).get("cast") or {}
    named = list(dict.fromkeys(n for s in shots for n in s["cast"]))
    cast = [{"name": n, "height": (book.get(n) or {}).get("height"), "colour": (book.get(n) or {}).get("colour")} for n in named or book]
    starts = next(s["range_s"][0] for s in shots if s["id"] == laid[0]["id"])
    return {"width": width, "height": height, "fps": fps, "shots": laid, "song": _song(L, sc, starts), "grid": grid, "cast": cast, "models": _models(L)}, left


# ----------------------------------------------------------------------------- the canvases
class Canvas:
    """One scene's canvas, running."""

    def __init__(self, scene: Path, desks: set[str]) -> None:
        self.key, self.used, self.told = secrets.token_hex(24), time.monotonic(), None
        self.guard, self.making = threading.Lock(), threading.Lock()  # what it is told goes one at a time; so does its video
        self.out = Path(tempfile.mkdtemp(prefix="barsheet-3d-")).resolve()
        env = {k: v for k, v in os.environ.items() if k.upper() in PASSED_ON}
        env.update(BARSHEET_KEY=self.key, BARSHEET_DESK=",".join(sorted(desks)), CANVAS_EXPORTS=str(self.out))
        scene.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.proc = subprocess.Popen([node(), str(LAUNCHER), str(scene)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                                         text=True, encoding="utf-8", errors="replace", creationflags=review_run.NO_WINDOW)
        except OSError:
            log.error("the 3D canvas could not be started", exc_info=True)
            shutil.rmtree(self.out, ignore_errors=True)
            raise No(NOT_STARTED)
        first: queue.Queue = queue.Queue()
        threading.Thread(target=self._read, args=(first,), daemon=True).start()
        threading.Thread(target=self._warn, daemon=True).start()
        try:
            said = json.loads(first.get(timeout=START_S))
        except (queue.Empty, ValueError):
            said = None
        if not isinstance(said, dict) or not isinstance(said.get("port"), int):
            log.error("the 3D canvas did not say its port")
            self.stop()
            raise No(f"The 3D file of this scene cannot be read, and it was left as it is: {FOLDER}/{scene.parent.name}/{scene.name} in the world's folder. "
                     "Put a good copy in its place, or delete it to start the scene over." if isinstance(said, dict) and said.get("unreadable") else NOT_STARTED)
        self.port = said["port"]

    def _read(self, first: queue.Queue) -> None:
        first.put(self.proc.stdout.readline())
        for _ in self.proc.stdout:
            pass

    def _warn(self) -> None:
        for line in self.proc.stderr:
            log.warning("3D canvas: %s", line.rstrip()[:500])

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    def runs(self) -> bool:
        return self.proc.poll() is None

    def ask(self, path: str, body: dict, wait: float) -> dict:
        """What the canvas answers the desk: a dict with `ok`. No: it did not answer."""
        link = http.client.HTTPConnection("127.0.0.1", self.port, timeout=wait)  # never through a proxy
        try:
            link.request("POST", path, json.dumps(body), {"Content-Type": "application/json", "X-Barsheet-Key": self.key})
            got = json.loads(link.getresponse().read())
            return got if isinstance(got, dict) else {}
        except (OSError, ValueError, http.client.HTTPException):
            log.error("the 3D canvas did not answer %s", path, exc_info=True)
            raise No("The 3D canvas did not answer. The server log has the reason.")
        finally:
            link.close()

    def tell(self, now: dict) -> None:
        """The ledger's shots, song and cast, where they are not what it was told last."""
        with self.guard:
            if now != self.told:
                if not self.ask("/api/barsheet", now, 30).get("ok"):
                    raise No("The 3D scene could not follow the shots. The server log has the reason.")
                self.told = now

    def stop(self) -> None:
        try:
            self.proc.stdin.close()  # it ends by itself when nobody holds it
            self.proc.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()
        shutil.rmtree(self.out, ignore_errors=True)


class Canvases:
    def __init__(self) -> None:
        self._open: dict[tuple[str, str], Canvas] = {}
        self._guard = threading.Lock()  # of the list, never held while one starts
        self._turn: dict[tuple[str, str], threading.Lock] = {}  # one scene is started once
        self._closed = False

    def open(self, base: Path, sid: str, now: dict, desks: set[str]) -> Canvas:
        """The scene's canvas, started where it does not run, with the ledger's shots as they are."""
        if why := why_no_node():
            raise No(why)
        key = (os.path.normcase(str(base)), sid)
        gone = []
        with self._guard:
            turn = self._turn.setdefault(key, threading.Lock())
        with turn:
            with self._guard:
                if self._closed:
                    raise No(NOT_STARTED)
                it = self._open.get(key)
                if it and not it.runs():
                    gone.append(self._open.pop(key))
                    it = None
                if it:
                    it.used = time.monotonic()
            for x in gone:
                x.stop()
            if it is None:
                it, gone = Canvas(base / FOLDER / sid / "scene.json", desks), []
                with self._guard:
                    if self._closed:  # the desk ended meanwhile
                        gone.append(it)
                    else:
                        spare = sorted((k for k, x in self._open.items() if not x.making.locked()), key=lambda k: self._open[k].used)
                        while len(self._open) >= MOST and spare:
                            gone.append(self._open.pop(spare.pop(0)))
                        self._open[key] = it
                for x in gone:
                    x.stop()
                if it in gone:
                    raise No(NOT_STARTED)
        it.tell(now)
        return it

    def stop(self) -> None:
        with self._guard:
            self._closed, rows = True, list(self._open.values())
            self._open.clear()
        for x in rows:
            x.stop()


# ----------------------------------------------------------------------------- what a reply of a conversation changed in a scene
def replied(base: Path, sid: str, reply: str) -> dict | None:
    """What a reply changed (core/reply.js recorded): {scene, reply, rows, undone}. undone: the scene is as it was before it, however that came.
    None: it changed nothing, or the scene's folder is gone."""
    folder = base / FOLDER / sid
    try:
        it = json.loads((folder / "replies" / f"{reply}.json").read_text(encoding="utf-8"))
        if not it["rows"]:
            return None
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError):
        log.warning("what a reply changed in the 3D scene %s could not be read", sid, exc_info=True)
        return None
    try:
        now = json.loads((folder / "scene.json").read_text(encoding="utf-8"))
        def off(k):  # as it was, as it was left when the reply was taken back, or taken away by hand since
            at = _thing(now, k)
            return at == _thing(it["was"], k) or ("back" in it and at == _thing(it["back"], k)) or (at is None and _thing(it["now"], k) is not None)
        undone = all(map(off, it["touched"]))
    except (OSError, ValueError, KeyError, TypeError):  # it is being written, or it is no scene: Undo says the rest
        undone = False
    return {"scene": sid, "reply": reply, "rows": it["rows"], "undone": undone}


def lay(it: Canvas, base: Path, sid: str, clip: str, read: dict, aspect: float, onto: dict[int, str], who: dict[str, str], reply: str | None = None) -> dict:
    """What a clip was read as (clip_layout.reading) put into the scene, kept as one change (replied): {reply, same: nothing had to change, beside, cameras, text}. reply: the reply of a conversation
    that does it; None: the director's own press."""
    try:
        with it.guard:
            now = it.told
        doc = json.loads((base / FOLDER / sid / "scene.json").read_text(encoding="utf-8"))
        added = _added(base, sid)
        got = clip_layout.laid(doc, now, clip, read, aspect, onto, who, added.get(clip, []))
    except clip_layout.No as exc:
        raise No(str(exc)) from None
    except (OSError, ValueError, KeyError):
        log.error("the 3D scene %s could not be read", sid, exc_info=True)
        raise No("The 3D scene could not be read. The server log has the reason.") from None
    reply = reply or uuid.uuid4().hex
    said = it.ask("/api/barsheet/reply", {"id": reply, "ops": got["ops"], "clip": clip}, 120)
    if not said.get("ok"):
        log.error("the layout of clip %s was refused by the scene %s: %s", clip, sid, said.get("why"))
        raise No("The scene could not take this layout, and nothing was changed. The server log has the reason.")
    same = replied(base, sid, reply) is None
    if not same:
        files_.swap_in(base / FOLDER / sid / LAID, files_.as_json({"clip": clip, "reply": reply, "date": fp.now(), "added": {**added, clip: got["added"]}, "before": added}))
    return {"reply": reply, "same": same, "beside": got["beside"], "cameras": got["cameras"], "text": said["text"]}


def stretches(base: Path, sid: str) -> tuple[str | None, dict[str, list[float]]]:
    """(the clip that was laid out here last, None: there is none; {a shot: its stretch of that clip, in seconds})."""
    clip = (laid(base, sid) or {}).get("clip")
    rows = _added(base, sid).get(clip) or []
    return (clip if rows else None), {k: v for row in rows for k, v in row["at"].items()}


_copying = threading.Lock()


def copy_of(base: Path, sid: str, clip: Path, sha1: str, a: float, b: float, fps: float) -> Path:
    """Seconds a to b of a clip as a small video in the scene's folder, made once: every frame at its time and a whole picture every few, so that a page goes to any of them
    at once. Many a clip (a screen recording, a .webm) has neither."""
    f = base / FOLDER / sid / f"clip_{sha1[:8]}_{round(a * 1000)}_{round(b * 1000)}_{round(fps * 1000)}.mp4"
    with _copying:
        if not f.is_file():
            with tempfile.TemporaryDirectory(prefix="barsheet-3d-") as tmp:
                made = Path(tmp).resolve() / f.name
                _ffmpeg(["-ss", f"{a:.3f}", "-i", clip.resolve(), "-t", f"{b - a:.3f}", "-map", "0:v:0", "-map", "0:a?", "-vf", f"fps={fps:g},scale='min(1280,iw)':-2,setsar=1", "-c:v", "libx264",
                         "-preset", "veryfast", "-crf", "20", "-g", "6", "-bf", "0", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", made])
                files_.copy_new(made, f)
            for old in f.parent.glob("clip_*.mp4"):
                if old != f:
                    try:
                        old.unlink()
                    except OSError:  # a page still reads it: it goes the next time
                        log.info("an earlier copy of a clip is still open: %s", old.name)
    return f


def _added(base: Path, sid: str) -> dict[str, list[dict]]:
    """The layouts that are in the scene, by the clip, as clip_layout.laid gives them: which things came with which stretch of it."""
    try:
        was = json.loads((base / FOLDER / sid / LAID).read_text(encoding="utf-8"))
        back = (replied(base, sid, was["reply"]) or {}).get("undone")
        return {k: [{**{x: float(row[x]) for x in ("from", "to")}, **{x: [str(i) for i in row[x]] for x in ("shots", "set", "cast")},
                      "at": {str(s): [float(a), float(b)] for s, (a, b) in row["at"].items()}} for row in v] for k, v in was["before" if back else "added"].items()}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        log.warning("which clip was laid out in the 3D scene %s could not be read", sid, exc_info=True)
        return {}


def laid(base: Path, sid: str) -> dict | None:
    """The clip that was laid out here last: {clip, date, scene3d: replied()}. None: none was, or nothing of it is known."""
    try:
        was = json.loads((base / FOLDER / sid / LAID).read_text(encoding="utf-8"))
        return {"clip": was["clip"], "date": was["date"], "scene3d": replied(base, sid, was["reply"])}
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError):
        log.warning("which clip was laid out in the 3D scene %s could not be read", sid, exc_info=True)
        return None


def _thing(doc: dict, key: str):
    """An object of a scene, or what a shot's camera does (core/reply.js thing)."""
    kind, _, ident = key.partition(":")
    if kind == "object":
        return next((o for o in doc["objects"] if o["id"] == ident), None)
    shot = next((s for s in doc["shots"] if s["id"] == ident), None)
    line = shot and (doc["timeline"] if ident == doc["shot"] else shot["timeline"])
    return line and [line["keys"], line.get("interp"), line.get("speed")]


# ----------------------------------------------------------------------------- a scene as a blockout version
@lru_cache(maxsize=1)
def slicer():
    """scripts/blender/slice_jobs.py: plain Python, no Blender."""
    spec = importlib.util.spec_from_file_location("slice_jobs", ROOT / "scripts/blender/slice_jobs.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _ffmpeg(args: list, cwd: Path | None = None) -> None:
    tool = shutil.which("ffmpeg")
    if not tool:
        raise No("ffmpeg is not on this PC, so no video can be made. Install it, then press again.")
    done = subprocess.run([tool, "-v", "error", "-y", *map(str, args)], cwd=cwd, capture_output=True, text=True, errors="replace", timeout=900, stdin=subprocess.DEVNULL,
                          creationflags=review_run.NO_WINDOW)
    if done.returncode:
        log.error("ffmpeg: %s", done.stderr.strip()[-800:])
        raise No(NOT_MADE)


def _measured(path: Path) -> dict:
    try:
        return slicer().ffprobe(path)
    except (OSError, ValueError, StopIteration, subprocess.SubprocessError):
        log.error("ffprobe could not read %s", path.name, exc_info=True)
        raise No(NOT_MADE)


def _labels(cut: dict) -> str:
    """The drawtext of the copy to look at: the shot and its span at the left, the time and the frame at the right."""
    look = "fontsize=26:fontcolor=white:box=1:boxcolor=black@0.55:boxborderw=8"
    plain = lambda s: re.sub(r"[^\w .-]", " ", s)  # noqa: E731
    out = [f"drawtext=fontfile={FONT}:text='{plain(s['id'])}  {s['start_s']:.3f}-{s['end_s']:.3f}s':{look}:x=20:y=16:"
           f"enable='gte(n,{s['frames'][0] - 1})*lt(n,{s['frames'][1]})'" for s in cut["shots"]]
    return ",".join([*out, f"drawtext=fontfile={FONT}:text='%{{pts\\:hms}}  f%{{eif\\:n+1\\:d}}':{look}:x=w-tw-20:y=16"])


def next_number(folder: Path, least: int) -> int:
    """The number of the next version: past every one the ledger gave (least) and every file that stands there."""
    there = [int(m[1]) for f in (folder.iterdir() if folder.is_dir() else ()) if (m := re.search(r"_v(\d+)(?:\.|$)", f.name))]
    return max([least, *(n + 1 for n in there)])


def export(it: Canvas, folder: Path, least: int) -> tuple[Path, list[str]]:
    """The scene as a video in `folder` (<world>/blockout/<scene>), with its cut list, its hand-off sheet and a copy with the song and the shots' names
    to look at. Returns the guide, the picture alone, which is what a take is sent, and the names of the 3D models that were drawn as plain boxes
    because their files could not be read."""
    if not it.making.acquire(blocking=False):
        raise No("Its video is being made already.")
    try:
        number = next_number(folder, least)
        ver = f"v{number:03d}"
        got = it.ask("/api/barsheet/export", {"version": ver}, EXPORT_S)
        if not got.get("ok"):
            raise No(got.get("why") or NOT_MADE)
        made, cut = Path(got["path"]).resolve(), got["cutlist"]
        if not files_.inside(it.out, made) or not made.is_file():
            log.error("the 3D canvas named a file that is not its own")
            raise No(NOT_MADE)
        with tempfile.TemporaryDirectory(prefix="barsheet-3d-") as tmp:
            here = Path(tmp).resolve()
            guide, shown = here / f"guide_{ver}.mp4", here / f"guide_labeled_{ver}.mp4"
            _ffmpeg(["-i", made, "-map", "0:v:0", "-an", "-c", "copy", "-movflags", "+faststart", guide])
            is_, wants = _measured(guide), cut["frames"][1]
            if is_["nb_read_frames"] != wants or abs(is_["fps"] - cut["fps"]) > 1e-3 or [is_["width"], is_["height"]] != cut["resolution"]:
                log.error("the 3D canvas made %s, its cut list says %s frames at %s fps, %s", is_, wants, cut["fps"], cut["resolution"])
                raise No("The video does not have the frames of its shots, so it was not kept. Press again.")
            lettered = (FONTS / FONT).is_file()
            _ffmpeg(["-i", made, *(["-vf", _labels(cut)] if lettered else []), "-map", "0:v:0", "-map", "0:a?", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16",
                     "-movflags", "+faststart", "-c:a", "copy", shown], cwd=FONTS if lettered else None)
            files_.new(here / f"cutlist_{ver}.json", files_.as_json(cut))
            files_.new(here / f"handoff_{ver}.md", files_.as_text(got["sheet"]))
            folder.mkdir(parents=True, exist_ok=True)
            if next_number(folder, least) != number:
                raise No("Another blockout of this scene was made meanwhile, so this one was not kept. Press again.")
            for f in sorted(here.iterdir(), key=lambda f: f == guide):  # the guide last: where it stands, the rest does
                files_.copy_new(f, folder / f.name)
        made.unlink(missing_ok=True)
        return folder / guide.name, got.get("boxes") or []
    finally:
        it.making.release()


def drop(guide: Path) -> None:
    """The files of an export the ledger did not take."""
    ver = guide.stem.removeprefix("guide_")
    for name in (guide.name, f"guide_labeled_{ver}.mp4", f"cutlist_{ver}.json", f"handoff_{ver}.md"):
        (guide.parent / name).unlink(missing_ok=True)


def beside(guide: Path, kind: str) -> Path | None:
    """A guide's cut list, its hand-off sheet or its copy with the song, by the names both ways of making one give them."""
    ver = guide.stem.removeprefix("guide_")
    f = guide.with_name({"cutlist": f"cutlist_{ver}.json", "handoff": f"handoff_{ver}.md", "labeled": f"guide_labeled_{ver}.mp4"}[kind])
    return f if guide.stem.startswith("guide_") and f.is_file() else None


# ----------------------------------------------------------------------------- a take's stretch of it
def begun(job: dict) -> bool:
    """Whether a take has a prompt or versions, so that it keeps the clip they were made for."""
    return bool(cut_.numbers(job) or (job.get("prompt") or {}).get("versions"))


def why_not_on(job: dict, listed: list[str]) -> str | None:
    """Why a take cannot have its stretch of the guide; listed: the shots of the guide's cut list, in order."""
    return why_not_in(job, listed) or ("It has a prompt or versions already, and a new guide is a new take." if begun(job) else None)


def why_not_in(job: dict, listed: list[str]) -> str | None:
    """Why the shots of a take are no stretch of the guide."""
    if not listed:
        return "The blockout has no cut list beside it."
    shots = job.get("shots") or []
    if not shots:
        return "It names no shots."
    if [x for x in shots if x not in listed]:
        return "The blockout does not have all of its shots."
    at = sorted(listed.index(x) for x in shots)
    if at != list(range(at[0], at[0] + len(at))):
        return "Its shots do not follow one another."
    return None


def cut_of(guide: Path) -> tuple[float, list[tuple[str, float, float]]] | None:
    """(its frames a second, [(a shot, where it starts and ends in the guide, in seconds)], in order); None: it has no cut list that can be read."""
    f = beside(guide, "cutlist")
    try:
        cut = json.loads(f.read_text(encoding="utf-8")) if f else {"fps": 0, "shots": []}
        fps, rows = cut["fps"], cut["shots"]  # the rate as it is: slice_jobs rounds it to a whole one
        first = rows[0]["frames"][0] if rows else 0
        return (fps, [(s["id"], round((s["frames"][0] - first) / fps, 4), round((s["frames"][1] - first + 1) / fps, 4)) for s in rows]) if rows else None
    except (OSError, ValueError, KeyError, TypeError):
        log.warning("the cut list of %s cannot be read", guide.name)
        return None


def previs_cut(folder: Path) -> tuple[float, list[tuple[str, float, float]]] | None:
    """cut_of, for the video of a pre-vis version: from the shots its own run wrote down beside it."""
    try:
        said = json.loads((folder / "shots.json").read_text(encoding="utf-8"))
        return (float(said["fps"]), [(str(s["id"]), float(s["start_s"]), float(s["end_s"])) for s in said["shots"]]) if said["shots"] and said["fps"] else None
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError):
        log.warning("the shots of the pre-vis in %s cannot be read", folder.name)
        return None


def listed(guide: Path) -> list[str]:
    """The shots of a guide's cut list, in order; none where it has no cut list that can be read."""
    return [s for s, *_ in (cut_of(guide) or (0, []))[1]]


def stretch(guide: Path, job: dict, out: Path) -> Path:
    """The stretch of the guide that a take's shots are, cut into the folder `out`, whatever the take has already."""
    cut = beside(guide, "cutlist")
    if cut is None:
        raise No("The blockout has no cut list beside it, so the shots cannot be found in it.")
    if why := why_not_in(job, listed(guide)):
        raise No(why)
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise No("ffmpeg is not on this PC, so the clip cannot be cut. Install it, then press again.")
    try:
        got = slicer().slice_guide(guide, cut, 24 * 3600, out, min_seconds=0, select=list(job["shots"]))
    except (slicer().Refused, OSError, ValueError, KeyError, subprocess.SubprocessError):
        log.error("the clip of %s could not be cut", job["id"], exc_info=True)
        raise No("The clip could not be cut from the blockout. The server log has the reason.")
    return out / got["clips"][0]["clip"]


def clip(guide: Path, job: dict, home: Path) -> Path:
    """The stretch of the guide that a take's shots are, in the take's own folder. One that stands there already is used again."""
    if why := why_not_on(job, listed(guide)):
        raise No(why)
    with tempfile.TemporaryDirectory(prefix="barsheet-3d-") as tmp:
        name, n = stretch(guide, job, Path(tmp) / "clip").name, 1
        while (there := home / (guide.stem + (f"_{n}" if n > 1 else ""))).exists():
            if (there / name).is_file() and (there / name).read_bytes() == (Path(tmp) / "clip" / name).read_bytes():
                return there / name
            n += 1
        there.mkdir(parents=True)
        for f in sorted((Path(tmp) / "clip").iterdir(), key=lambda f: f.name == name):  # the clip last: where it stands, the rest does
            files_.copy_new(f, there / f.name)
    return there / name
