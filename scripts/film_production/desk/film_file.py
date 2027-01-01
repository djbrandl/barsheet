"""The film as one video file: every scene's cut, joined with its sound (cut_reel.py), on the director's press.

It is made with ffmpeg on this PC, from the files as they are now, and stands at <world>/cut/<film>.mp4, the last one made
in place of the one before; what it was made from is beside it (<film>.json), so the page can say when the cut has changed
since. One is made at a time for each world. Nothing is uploaded and the ledger is not written.

Beside it stands the quick preview, <film>_preview.mp4: the same cut, small and fast to make, with the picture of each shot that has no
video yet. It never takes the saved film's place, and it can be made before any version is in the cut.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from film_production import cut_reel, fp, review_run
from film_production.core import base as base_, files as files_, film_format

log = logging.getLogger("film_desk")
FOLDER = "cut"
MOST_S = 3600  # one ffmpeg run
HELD_S = 60.0  # how long a film that is open in a player is waited for
STOP_S = 15.0  # how long a Stop waits for what it ends


class NoFilm(ValueError):
    """Why there is no film to make, in a sentence for the director."""


def tools() -> tuple[list[str], list[str]]:
    found = {n: os.environ.get(f"FILM_{n.upper()}") or shutil.which(n) for n in ("ffmpeg", "ffprobe")}
    if lost := [n for n, p in found.items() if not p]:
        raise NoFilm(f"{' and '.join(lost)} {'is' if len(lost) == 1 else 'are'} not on this PC, so no film can be made. Install ffmpeg, then press again.")
    return review_run.tool_cmd(found["ffmpeg"]), review_run.tool_cmd(found["ffprobe"])


def size_of(sizes: list[tuple[int, int]], aspect) -> tuple[int, int]:
    """The frame of the film: as tall as its tallest take, in the film's shape. No take is made larger than that."""
    w, h = cut_reel.frame_size(aspect, cut_reel.MOST_BPS)
    side = max((min(s) for s in sizes), default=min(w, h))
    even = lambda x: 2 * round(x / 2)  # noqa: E731
    return even(w * side / min(w, h)), even(h * side / min(w, h))


def name_of(fid: str, preview: bool) -> str:
    return f"{fid}_preview" if preview else fid


class Making:
    """What is being made for a world."""
    def __init__(self, film: dict, preview: bool, captions: bool = False) -> None:
        self.fid, self.preview, self.captions = film["id"], preview, captions
        self.words = f"The {'quick preview' if preview else 'saved film'} of {film.get('title') or film['id']}"
        self.folder = None  # where ffmpeg runs, once it does
        self.stopped = False
        self.done = threading.Event()


class Stopped(Exception):
    """The director ended it."""


JOINED = "s2"  # how the sound is joined (cut_reel.commands): a file made another way is behind, and is offered to be made again


def mark(L, film: dict, cut: dict, captions: bool = False) -> str:
    """What a film file is made of: the cut, the shape and speed of its picture, the way its sound is joined, and the captions in it."""
    fmt = film_format.of(L.data, film)
    words = hashlib.sha1(json.dumps(cut["captions"]).encode("utf-8")).hexdigest()[:12] if captions else ""
    return f"{cut_reel.mark(cut)} {fmt.get('aspect')} {fmt.get('fps')} {JOINED} {words}".strip()


def _kept(file: Path) -> dict | None:
    """What was noted of a film file when it was made; None: there is none."""
    try:
        got = json.loads(file.with_suffix(".json").read_text("utf-8")) if file.is_file() else None
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) else None


class FilmFiles:
    def __init__(self) -> None:
        self._over = False
        self._running: dict[str, subprocess.Popen] = {}  # by the folder it runs in
        self._lock = threading.Lock()
        self._going: dict[str, Making] = {}  # by the world's folder
        self._failed: dict[tuple[str, str], str] = {}  # (the world's folder, name_of) -> why

    def view(self, L, film: dict, also=None) -> dict:
        """{state: none | making | failed | ready, making, said, path, made, length_s, changed, left_out, captions}. also: as cut_reel.layout takes it:
        then of the quick preview. making: which of the two of this film is being made now, "film" or "preview", else None. captions:
        whether the film saved last has them, also in the answer for the quick preview, which never does."""
        name = name_of(film["id"], bool(also))
        out, key = L.dir / FOLDER / f"{name}.mp4", (str(L.dir), name)
        with self._lock:
            now, failed = self._going.get(str(L.dir)), self._failed.get(key)
        now = now if now and now.fid == film["id"] else None
        making = bool(now) and now.preview == bool(also)
        kept, last = _kept(out), _kept(L.dir / FOLDER / f"{film['id']}.mp4")
        base = {"captions": bool(last and last.get("captions")), "path": None, "made": None, "length_s": None, "changed": False, "left_out": []}
        if kept:
            base.update(path=f"{FOLDER}/{out.name}", made=kept.get("made"), length_s=kept.get("length_s"), left_out=kept.get("left_out") or [],
                        changed=not (also and making) and kept.get("mark") != mark(L, film, cut_reel.layout(L, film, also=also), bool(kept.get("captions"))))
        return {"state": "making" if making else "failed" if failed else "ready" if base["path"] else "none", "said": failed,
                "making": now and ("preview" if now.preview else "film"), **base}

    def make(self, L, film: dict, also=None, captions: bool = False) -> None:
        """Starts it (also: the quick preview, as in view; captions: the lines written in the picture, of a saved film); NoFilm when there is nothing to make it from, or one is being made."""
        ffmpeg, ffprobe = tools()
        world, it = str(L.dir), Making(film, bool(also), captions and not also)
        with self._lock:
            if now := self._going.get(world):
                raise NoFilm(f"{now.words} is being made now. Wait for it, or stop it on that film's Cut page.")
            self._going[world] = it
            self._failed.pop((world, name_of(it.fid, it.preview)), None)
        try:
            sizes: list[tuple[int, int]] = []

            def probe(f: Path) -> dict | None:
                got = review_run.probe(ffprobe, f)
                if got and got["size"]:
                    sizes.append(got["size"])
                return got
            cut, aspect = cut_reel.layout(L, film, probe, also), film_format.of(L.data, film)["aspect"]
            if also and not cut["length_s"]:
                raise NoFilm("No shot of this film has a time yet, so there is nothing to show. Give the shots their lengths, then press again.")
            if not also and not cut["laid"]:
                raise NoFilm("No version is in the cut yet. Pick one, then save the film.")
            size = aspect if also else size_of(sizes, aspect)
            threading.Thread(target=self._run, args=(world, it, ffmpeg, cut, size, L.dir / FOLDER, mark(L, film, cut, it.captions)), daemon=True).start()
        except BaseException:
            self._over_with(world, it)
            raise

    def _over_with(self, world: str, it: Making, said: str = "") -> None:
        with self._lock:
            self._going.pop(world, None)
            if said and not it.stopped:
                self._failed[(world, name_of(it.fid, it.preview))] = said
        it.done.set()

    def give_up(self, L, film: dict, preview: bool) -> None:
        """The director's Stop: what is being made of this film ends and leaves nothing; the file made before stays. Nothing when it is over."""
        with self._lock:
            it = self._going.get(str(L.dir))
            if not it or (it.fid, it.preview) != (film["id"], preview):
                return
            it.stopped = True
            p = self._running.get(it.folder)
        if p:
            p.kill()
        it.done.wait(STOP_S)

    def _encode(self, cmd: list[str], folder: str) -> tuple[int, str]:
        with self._lock:
            if self._over or any(x.stopped and x.folder == folder for x in self._going.values()):
                return 1, "it was stopped"
            p = subprocess.Popen(cmd, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                 errors="replace", creationflags=review_run.NO_WINDOW)
            self._running[folder] = p
        try:
            err = p.communicate(timeout=MOST_S)[1] or ""
            return p.returncode, err
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            with self._lock:
                self._running.pop(folder, None)

    def stop(self) -> None:
        """The desk closes: what is being made is given up, and the film saved before stays."""
        with self._lock:
            self._over = True
            going = list(self._running.values())
        for p in going:
            p.kill()

    def _run(self, world: str, it: Making, ffmpeg: list[str], cut: dict, size, folder: Path, marked: str) -> None:
        """size: the frame of a saved film; the aspect of a quick preview."""
        fid, part = name_of(it.fid, it.preview), None
        said = f"The {'quick preview' if it.preview else 'film'} could not be made. The files of its versions may have moved: play the cut through, then press again."
        try:
            with tempfile.TemporaryDirectory(prefix="barsheet-film-", ignore_cleanup_errors=True) as tmp:
                made = Path(tmp) / "film.mp4"
                it.folder = tmp
                runs, texts = (cut_reel.commands(ffmpeg, cut, size, cut_reel.cap_of(cut["length_s"], cut_reel.PREVIEW_BPS), made) if it.preview
                               else cut_reel.commands(ffmpeg, cut, None, 0, made, full=size, captions=it.captions))
                for name, text in texts.items():
                    files_.new(Path(tmp) / name, text.encode("utf-8"))
                for cmd in runs:
                    code, err = self._encode(cmd, tmp)
                    if it.stopped:
                        return
                    if code:
                        log.error("the film %s of %s was not made: %s", fid, world, err[-2000:])
                        return
                folder.mkdir(exist_ok=True)
                out = folder / f"{fid}.mp4"
                part = files_.beside(out)
                files_.copy_new(made, part)

                def put() -> None:
                    if it.stopped:
                        raise Stopped
                    files_.place(part, out)
                try:
                    base_.retry(put, HELD_S)
                except PermissionError:
                    said = f"The {'quick preview made' if it.preview else 'film saved'} before is open somewhere. Close it, then press again."
                    return
                left = [f"{review_run.clock(a)} to {review_run.clock(b)} is black: {'no version in the cut and no picture' if it.preview and why in ('no final version', 'no approved take') else why}"
                        for a, b, _, why in cut["gaps"]] + cut["left_out"]
                files_.swap_in(folder / f"{fid}.json", files_.as_json({"mark": marked, "made": fp.now(), "length_s": cut["length_s"], "left_out": left, **({"captions": True} if it.captions else {})}))
                said = ""
        except Stopped:
            pass
        except (OSError, subprocess.SubprocessError, ValueError):
            log.exception("the film %s of %s was not made", fid, world)
        finally:
            try:
                if part:
                    part.unlink(missing_ok=True)
            except OSError:
                log.exception("a part of the film %s of %s is left in its folder", fid, world)
            finally:
                self._over_with(world, it, said)
