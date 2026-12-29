"""The pictures a shot has, found in one place for the desk's pages and for the tools: its own (its board), and those its scene has of it: a
still, a plate of its run and frames of the pre-vis, which are told by their file names. "A shot with no picture" is one that has none of them.
fp.py holds the ledger; its module is handed in as `fp`. Stdlib only."""
from __future__ import annotations

import os
from pathlib import Path

from film_production import forks
from film_production.core import cut, files as files_, rows as rows_

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif")
MAX_FILES = 500  # of one folder


def hidden(part: str) -> bool:
    """A path part that is never served or listed: _archive, a dot-led name, or one holding a colon."""
    return part.lower() == "_archive" or part.startswith(".") or ":" in part


def walk(folder: Path, base: Path, recursive: bool = True) -> list[Path]:
    """The files under `folder` (a folder inside `base`), never through a link or junction and never one that
    resolves outside `base`."""
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = sorted((d for d in dirnames if not hidden(d) and files_.stays_inside(Path(dirpath) / d, base)), key=str.lower)
        for f in sorted(filenames, key=str.lower):
            if hidden(f) or f.lower() in files_.IGNORED_FILES or not files_.stays_inside(Path(dirpath) / f, base):
                continue
            found.append(Path(dirpath) / f)
            if len(found) >= MAX_FILES:
                return found
        if not recursive:
            break
    return found


def images(folder: Path | None, base: Path, recursive: bool = False) -> list[Path]:
    return [f for f in walk(folder, base, recursive) if f.suffix.lower() in IMAGE_EXT] if folder else []


def version_folder(base: Path, entry: dict | None) -> Path | None:
    """The folder a version names, when it is a real folder inside the project."""
    res = files_.resolve_inside(base, str(entry.get("path") or "")) if entry else None
    if res is None or res == base or not res.is_dir() or not files_.stays_inside(res, base) or any(hidden(s) for s in res.relative_to(base).parts):
        return None
    return res


def there(base: Path, stored) -> bool:
    """Whether a file the ledger names is there; a network path is never touched."""
    if not isinstance(stored, str) or not stored.strip() or stored.strip().startswith(("\\\\", "//")):
        return False
    try:
        return files_.named(base, stored.strip()).file.exists()
    except (OSError, ValueError, files_.NotAPath):
        return False


def job_of(data: dict, sc: dict, its: dict, sh: dict) -> dict | None:
    """The run of the scene `its` that has a shot of `sc`; a variant's parent scene has the shot under its own id."""
    return cut.shot_job(data, its, f"{its['id']}_{rows_.short(sc, sh)}") or cut.shot_job(data, its, sh["id"])


class Scene:
    """The pictures one scene has of its shots. base: the project folder, resolved. A folder is read once, and only when it is asked for."""

    def __init__(self, fp, base: Path, data: dict, sc: dict):
        self.fp, self.base, self.data, self.sc = fp, base, data, sc
        self.came = forks.line(sc)  # a variant's scene shares the pictures made for its parents', the nearest first
        self._read: dict = {}

    def _once(self, key, read) -> list:
        if key not in self._read:
            self._read[key] = read()
        return self._read[key]

    def _folder(self, kind: str) -> Path | None:
        return version_folder(self.base, self.fp.current(self.fp.slot("scene", self.sc, kind)))

    def _frames(self) -> list[Path]:
        folder = self._folder("previs")
        subs = [folder / sub for sub in ("stills", "thumbs")] if folder else []
        return [f for sub in subs if sub.is_dir() and files_.stays_inside(sub, self.base) for f in images(sub, self.base) if f.suffix.lower() == ".png"]

    def _refs(self, jid: str) -> list[Path]:
        folder = files_.resolve_inside(self.base, f"jobs/{jid}/refs")
        return images(folder, self.base) if folder is not None and folder.is_dir() and files_.stays_inside(folder, self.base) else []

    def still(self, sh: dict) -> Path | None:
        short = rows_.short(self.sc, sh).lower()
        stills = self._once(("stills",), lambda: images(self._folder("stills"), self.base))
        return next((p for starts in ((short + "_", sh["id"].lower() + "_"), *(f"{x}_{short}_".lower() for x in self.came))
                     for p in stills if p.name.lower().startswith(starts)), None)

    def plate(self, sh: dict) -> Path | None:
        short, by_id = rows_.short(self.sc, sh).lower(), {x["id"]: x for x in self.data["scenes"]}
        for its in (self.sc, *(by_id[x] for x in self.came if x in by_id)):
            jb = job_of(self.data, self.sc, its, sh)
            hit = jb and next((p for p in self._once(("refs", jb["id"]), lambda: self._refs(jb["id"])) if f"_{short}_" in p.name.lower() or f"_{short}." in p.name.lower()), None)
            if hit:
                return hit
        return None

    def previs(self, sh: dict) -> list[Path]:
        """At most three frames: start, mid, end, then anything else."""
        short = rows_.short(self.sc, sh).lower()

        def rank(p: Path) -> int:
            return next((i for i, tag in enumerate(("v", "mid_", "end_")) if p.name.lower().startswith(f"{short}_{tag}")), 3)

        by_name: dict[str, Path] = {}  # a frame kept in both folders counts once: the full-size one wins
        for p in self._once(("previs",), self._frames):
            if p.name.lower().startswith(short + "_"):
                by_name.setdefault(p.name.lower(), p)
        return sorted(by_name.values(), key=lambda p: (rank(p), p.name.lower()))[:3]

    def board(self, sh: dict) -> dict | None:
        """The version in use of the shot's own picture, when its file is there. `rough` on it: it is a quick one (rough_stills.py)."""
        v = self.fp.current(self.fp.slot("shot", sh, "board"))
        return v if v and there(self.base, v.get("path")) else None

    def bare(self, sh: dict) -> bool:
        """Whether the shot has no picture of any kind."""
        return not (self.board(sh) or self.still(sh) or self.plate(sh) or self.previs(sh))
