"""The film as one video file: every scene's cut, joined with its sound (cut_reel.py), on the director's press.

It is made with ffmpeg on this PC, from the files as they are now, and stands at <world>/cut/<film>.mp4, the last one made
in place of the one before; what it was made from is beside it (<film>.json), so the page can say when the cut has changed
since. One is made at a time for each world. Nothing is uploaded and the ledger is not written.
"""
from __future__ import annotations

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


def mark(L, film: dict, cut: dict) -> str:
    """What a film file is made of: the cut, and the shape and speed of its picture."""
    fmt = film_format.of(L.data, film)
    return f"{cut_reel.mark(cut)} {fmt.get('aspect')} {fmt.get('fps')}"


class FilmFiles:
    def __init__(self) -> None:
        self._over = False
        self._running: set[subprocess.Popen] = set()
        self._lock = threading.Lock()
        self._going: dict[str, str] = {}  # world folder -> the film being made
        self._failed: dict[tuple[str, str], str] = {}

    def view(self, L, film: dict) -> dict:
        """{state: none | making | failed | ready, said, path, made, length_s, changed, left_out}."""
        out, key = L.dir / FOLDER / f"{film['id']}.mp4", (str(L.dir), film["id"])
        with self._lock:
            making, failed = self._going.get(str(L.dir)) == film["id"], self._failed.get(key)
        try:
            kept = json.loads(out.with_suffix(".json").read_text("utf-8")) if out.is_file() else None
        except (OSError, ValueError):
            kept = None
        base = {"path": None, "made": None, "length_s": None, "changed": False, "left_out": []}
        if isinstance(kept, dict):
            base.update(path=f"{FOLDER}/{out.name}", made=kept.get("made"), length_s=kept.get("length_s"), left_out=kept.get("left_out") or [],
                        changed=kept.get("mark") != mark(L, film, cut_reel.layout(L, film)))
        return {"state": "making" if making else "failed" if failed else "ready" if base["path"] else "none", "said": failed, **base}

    def make(self, L, film: dict) -> None:
        """Starts it; NoFilm when there is nothing to make it from, or one is being made."""
        ffmpeg, ffprobe = tools()
        world = str(L.dir)
        with self._lock:
            if world in self._going:
                raise NoFilm("A film of this world is being made now. Wait for it.")
            self._going[world] = film["id"]
            self._failed.pop((world, film["id"]), None)
        try:
            sizes: list[tuple[int, int]] = []

            def probe(f: Path) -> dict | None:
                got = review_run.probe(ffprobe, f)
                if got and got["size"]:
                    sizes.append(got["size"])
                return got
            cut = cut_reel.layout(L, film, probe)
            if not cut["laid"]:
                raise NoFilm("No version is in the cut yet. Pick one, then save the film.")
            size = size_of(sizes, film_format.of(L.data, film)["aspect"])
            threading.Thread(target=self._run, args=(world, film["id"], ffmpeg, cut, size, L.dir / FOLDER, mark(L, film, cut)), daemon=True).start()
        except BaseException:
            with self._lock:
                self._going.pop(world, None)
            raise

    def _encode(self, cmd: list[str], folder: str) -> tuple[int, str]:
        with self._lock:
            if self._over:
                return 1, "the desk was closed"
            p = subprocess.Popen(cmd, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                 errors="replace", creationflags=review_run.NO_WINDOW)
            self._running.add(p)
        try:
            err = p.communicate(timeout=MOST_S)[1] or ""
            return p.returncode, err
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            with self._lock:
                self._running.discard(p)

    def stop(self) -> None:
        """The desk closes: what is being made is given up, and the film saved before stays."""
        with self._lock:
            self._over = True
            going = list(self._running)
        for p in going:
            p.kill()

    def _run(self, world: str, fid: str, ffmpeg: list[str], cut: dict, size: tuple[int, int], folder: Path, marked: str) -> None:
        said = "The film could not be made. The files of its versions may have moved: play the cut through, then press again."
        try:
            with tempfile.TemporaryDirectory(prefix="barsheet-film-", ignore_cleanup_errors=True) as tmp:
                made = Path(tmp) / "film.mp4"
                runs, texts = cut_reel.commands(ffmpeg, cut, None, 0, made, full=size)
                for name, text in texts.items():
                    files_.new(Path(tmp) / name, text.encode("utf-8"))
                for cmd in runs:
                    code, err = self._encode(cmd, tmp)
                    if code:
                        log.error("the film %s of %s was not made: %s", fid, world, err[-2000:])
                        return
                folder.mkdir(exist_ok=True)
                out = folder / f"{fid}.mp4"
                part = files_.beside(out)
                files_.copy_new(made, part)
                try:
                    base_.retry(lambda: files_.place(part, out), HELD_S)
                except PermissionError:
                    part.unlink(missing_ok=True)
                    said = "The film saved before is open somewhere. Close it, then press again."
                    return
                left = [f"{review_run.clock(a)} to {review_run.clock(b)} is black: {why}" for a, b, _, why in cut["gaps"]] + cut["left_out"]
                files_.swap_in(folder / f"{fid}.json", files_.as_json({"mark": marked, "made": fp.now(), "length_s": cut["length_s"], "left_out": left}))
                said = ""
        except (OSError, subprocess.SubprocessError, ValueError):
            log.exception("the film %s of %s was not made", fid, world)
        finally:
            with self._lock:
                self._going.pop(world, None)
                if said:
                    self._failed[(world, fid)] = said
