"""What is kept of a world outside its folder: a copy before each removal, and the world as one archive. Files only: no
ledger is read or written here, and nothing here decides what may be removed (fp.py asks; Ledger.save is the one place).

The place is `backups/<world>/` beside the `projects` folder (for a world kept anywhere else, beside the world), never
inside the world (pipelines/film/rules.md):

  removed/<when>_<change>/    one per save that took something out: removed.json (when, who, what, its files),
                              production.json as it was before, files/ with the files the removal deletes; for an edit in
                              place ("edit": true) only the file as it was. Emptied after a time the world sets (take)
  archives/<world>_<when>.zip the world's whole folder under its name, and MANIFEST beside it

keep, kept, due, take, give_back and drop are the store of removed things; an archive is never emptied. A removal that leaves its files on disk copies the ledger and names
the files; one that deletes files says so (Ledger.save(deletes=...)) and they are copied first."""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import time
import uuid
import zipfile
import zlib
from datetime import datetime, timedelta
from fnmatch import fnmatchcase
from functools import lru_cache
from pathlib import Path

from film_production.core import files as files_

PLACE = "backups"
MANIFEST = "barsheet_archive.json"
FACTS = "removed.json"
OURS = re.compile(r"\d{4}-\d\d-\d\d_\d{6}_\d{5,}(-\d+)?")  # the folder of one save's copies, as keep() names it
LEDGER = "production.json"
PART = ".part-"  # a copy being written; it gets its name when it is whole
OPENING = ".opening-"  # the same for an archive being unpacked beside the worlds
TEXT = {".json", ".jsonl", ".md", ".txt", ".log", ".csv", ".html", ".svg"}  # packed smaller; media does not shrink
CLUTTER = {"thumbs.db", "desktop.ini", ".ds_store"}
RUN_MARKS = ("going*.json", "review.json", "voice.json")  # takes/runs/: a run in progress (desk/runs.py); several takes can go at once
KEY_WHY = "it reads as a key"
OUTSIDE_WHY = "the world uses it from outside its own folder"
JUNCTION = 0xA0000003  # Windows' tag of a folder that stands for another one
ROOM = 64 * 1024 * 1024  # left free on the disk


def run_marks(world: Path) -> list[Path]:
    """The marks of the runs of a world that are in progress."""
    return [f for m in RUN_MARKS for f in sorted((Path(world) / "takes" / "runs").glob(m))]


class Problem(Exception):
    """Why it was not done: one plain sentence."""


def place(projects: Path) -> Path:
    """Where the backups of the worlds in a folder are."""
    projects = Path(os.path.abspath(projects))
    return (projects.parent if projects.name.lower() == "projects" else projects) / PLACE


def home(world: Path) -> Path:
    world = Path(os.path.abspath(world))
    return place(world.parent) / world.name


def _when() -> str:
    return datetime.now().strftime("%Y-%m-%d_%H%M%S")


def _free_name(folder: Path, stem: str, ext: str = "") -> Path:
    n, out = 1, folder / f"{stem}{ext}"
    while out.exists():
        n += 1
        out = folder / f"{stem}-{n}{ext}"
    return out


def _sweep(folder: Path, prefix: str) -> None:
    """Remove the half-written copies of a program that was ended a day ago or more."""
    for p in folder.glob(prefix + "*"):
        try:
            if time.time() - p.stat().st_mtime > 86400:
                drop(p) if p.is_dir() else p.unlink()
        except OSError:
            continue


def _is_link(p: Path) -> bool:
    st = os.lstat(p)
    return stat.S_ISLNK(st.st_mode) or getattr(st, "st_reparse_tag", 0) == JUNCTION


def _raise(e: OSError):
    raise e


def _tree(folder: Path, is_key, onerror=_raise):
    """(files, left out) of a folder: [(relative name, path)], [(relative name, why)]. A link is never followed: what it
    points at is not in the folder. A folder that cannot be listed raises its OSError (filename: which one)."""
    files, left = [], []
    for at, dirs, names in os.walk(folder, onerror=onerror):
        for d in sorted(dirs):
            if _is_link(Path(at) / d):
                dirs.remove(d)
                left.append(((Path(at) / d).relative_to(folder).as_posix(), "it is a link to another folder"))
        dirs.sort()
        for name in sorted(names):
            p = Path(at) / name
            rel = p.relative_to(folder).as_posix()
            if name.lower() in CLUTTER or name.lower().endswith((".lock", ".tmp")):
                continue
            if _is_link(p):
                left.append((rel, "it is a link to another file"))
            elif is_key(p):
                left.append((rel, KEY_WHY))
            else:
                files.append((rel, p))
    return files, left


# --------------------------------------------------------------------------- what was removed
def keep(world: Path, files: list[tuple[str, Path, bool]], facts: dict, is_key) -> Path:
    """Before a removal: copy the ledger as it is on disk, name the files of what goes ((path as the ledger has it, where
    it is, whether the removal deletes it)) and copy those it deletes; the folder they are in. An edit in place (facts
    say edit) writes over its files and takes nothing out, so the ledger is not copied. Raises OSError when a copy
    cannot be made: then nothing may be removed or written over."""
    folder = home(world) / "removed"
    folder.mkdir(parents=True, exist_ok=True)
    _sweep(folder, PART)
    tmp = folder / f"{PART}{uuid.uuid4().hex}"
    tmp.mkdir()
    try:
        if not facts.get("edit"):
            shutil.copy2(Path(world) / LEDGER, tmp / LEDGER)
        rows = []
        for i, (stored, f, deleted) in enumerate(files, 1):
            why = "it was not there any more" if not f.exists() else KEY_WHY if deleted and is_key(f) else None
            if why or not deleted:
                rows.append({"path": stored, "kept": None, **({"why": why} if why else {"stays": True})})
                continue
            left = []
            to = tmp / "files" / f"{i:03d}_{f.stem[:60]}{f.suffix}"
            to.parent.mkdir(exist_ok=True)
            if f.is_dir():
                to.mkdir()
                inside, left = _tree(f, is_key)
                for rel, p in inside:
                    (to / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, to / rel)
            else:
                shutil.copy2(f, to)
            rows.append({"path": stored, "kept": to.relative_to(tmp).as_posix(),
                         **({"left_out": [{"path": rel, "why": why} for rel, why in left]} if left else {})})
        size = sum(p.stat().st_size for p in tmp.rglob("*") if p.is_file())
        (tmp / FACTS).write_text(json.dumps({**facts, "files": rows, "bytes": size}, indent=2, ensure_ascii=False) + "\n",
                                 encoding="utf-8")
        out = _free_name(folder, f"{_when()}_{facts['n']:05d}")
        files_.move_new(tmp, out)
        return out
    except BaseException:
        drop(tmp)
        raise


def kept(world: Path) -> list[dict]:
    """What was kept before each removal, newest first: removed.json's facts and `id`, the folder's name."""
    out = []
    folder = home(world) / "removed"
    for d in sorted(folder.iterdir(), key=lambda x: x.name, reverse=True) if folder.is_dir() else ():
        if d.name.startswith(PART) or not d.is_dir():
            continue
        try:
            facts = json.loads((d / FACTS).read_text(encoding="utf-8"))
            out.append({"at": facts["at"], "by": facts["by"], "n": facts["n"], "said": list(facts["said"]),
                        "files": list(facts["files"]), "bytes": int(facts["bytes"]), "id": d.name,
                        "edit": facts.get("edit") is True})
        except (OSError, ValueError, KeyError, TypeError):
            out.append({"at": None, "by": None, "n": None, "said": ["What was kept here cannot be read."], "files": [],
                        "bytes": 0, "id": d.name, "edit": False})
    return out


def goes(name: str, days: int, since: str | None = None) -> datetime | None:
    """When a kept folder is emptied: `days` after the date in its name, or after `since` (UTC, when the world last changed
    its keep time) when that is later, so a shorter time takes nothing at once. None for a name keep() did not give."""
    if not OURS.fullmatch(name):
        return None
    try:
        made = datetime.strptime(name[:17], "%Y-%m-%d_%H%M%S")
        if since:
            made = max(made, datetime.fromisoformat(since.replace("Z", "+00:00")).astimezone().replace(tzinfo=None))
        return made + timedelta(days=days)
    except (ValueError, TypeError, AttributeError, OverflowError):
        return None


def due(world: Path, days: int, since: str | None = None, spare: str | None = None) -> list[dict]:
    """The rows of kept() whose copy was made more than `days` days ago (goes), oldest first; never `spare`, the one a write
    that was cut short still needs. Never an archive."""
    now = datetime.now()
    return [r for r in reversed(kept(world)) if r["id"] != spare and (when := goes(r["id"], days, since)) and when < now]


def _put_in(folder: Path, row: dict) -> list[str]:
    """The files in a kept folder that keep() did not put there: they go with it, so they are named."""
    ours = [FACTS, LEDGER, *(f["kept"] for f in row["files"] if f.get("kept"))]
    try:
        found = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
    except OSError:
        return []
    return [x for x in found if not any(x == o or x.startswith(o + "/") for o in ours)]


def take(world: Path, days: int, since: str | None = None, spare: str | None = None) -> list[tuple[dict, Path, Path]]:
    """Set aside what is due, so it is listed no more: [(its row, where it was, where it is)], for the caller to drop or
    to give back. What cannot be moved now is left for the next time."""
    folder, out = home(world) / "removed", []
    for r in due(world, days, since, spare):
        d, gone = folder / r["id"], folder / f"{PART}{uuid.uuid4().hex}"
        try:
            os.rename(d, gone)
        except OSError:
            continue
        out.append(({**r, "put_in": _put_in(gone, r)}, d, gone))
    return out


def give_back(taken: list[tuple[dict, Path, Path]]) -> None:
    for _, d, gone in taken:
        try:
            files_.move_new(gone, d)
        except OSError:
            continue


def drop(folder: Path) -> None:
    shutil.rmtree(folder, ignore_errors=True)


# --------------------------------------------------------------------------- a world as one archive
def measure(world: Path, is_key) -> dict:
    """What an archive of the world would hold now: {"files", "bytes"}. It walks the whole folder."""
    size = n = 0
    for _, p in _tree(Path(world), is_key, onerror=None)[0]:
        try:
            size += p.stat().st_size
            n += 1
        except OSError:
            continue  # gone since it was listed
    return {"files": n, "bytes": size}


def save_archive(world: Path, title: str, is_key, outside=()) -> tuple[Path, dict]:
    """Write the world's folder as one zip, read it back whole, then give it its name: (the file, its manifest). The
    ledger goes in first and the folder is listed after it, so a file it names is in the list also when something is saved
    meanwhile. A file or folder that cannot be read stops it: an archive with a hole is not kept. What stays out by rule
    is named in the manifest, with `outside`, the files the world uses that are not in its folder. The caller holds the
    world's archive lock (fp.archive_lock), which keeps a run from starting."""
    world = Path(os.path.abspath(world))
    if run_marks(world):
        raise Problem("A run of this world is going. Save the archive when it has ended.")
    folder = home(world) / "archives"
    folder.mkdir(parents=True, exist_ok=True)
    _sweep(folder, PART)
    if measure(world, is_key)["bytes"] + ROOM > shutil.disk_usage(folder).free:
        raise Problem("There is not enough room on the disk for this archive.")
    tmp = folder / f"{PART}{uuid.uuid4().hex}.zip"
    size = n = 0
    left = [(p, OUTSIDE_WHY) for p in outside]

    def rows():
        yield LEDGER, world / LEDGER
        try:
            files, out = _tree(world, is_key)
        except OSError as e:
            where = Path(e.filename or world)
            where = where.relative_to(world).as_posix() if where.is_relative_to(world) and where != world else "the world"
            raise Problem(f"The folder or file {where} could not be read. No archive was saved.")
        left[:0] = out
        yield from ((rel, p) for rel, p in files if rel != LEDGER and not any(fnmatchcase(rel, f"takes/runs/{m}") for m in RUN_MARKS))

    try:
        with zipfile.ZipFile(tmp, "w", strict_timestamps=False) as z:
            for rel, p in rows():
                try:
                    z.write(p, f"{world.name}/{rel}",
                            zipfile.ZIP_DEFLATED if p.suffix.lower() in TEXT else zipfile.ZIP_STORED)
                except FileNotFoundError:
                    raise Problem(f"The file {rel} went away while the archive was saved. Try again. No archive was saved.")
                except OSError:
                    raise Problem(f"The file {rel} could not be read or the disk could not be written. Close the program "
                                  f"that has it open, then try again. No archive was saved.")
                size += z.getinfo(f"{world.name}/{rel}").file_size
                n += 1
            facts = {"barsheet_archive": 1, "world": world.name, "title": title,
                     "saved": datetime.now().astimezone().isoformat(timespec="seconds"), "files": n, "bytes": size,
                     "left_out": [{"path": rel, "why": why} for rel, why in left]}
            z.writestr(MANIFEST, json.dumps(facts, indent=2, ensure_ascii=False))
        with zipfile.ZipFile(tmp) as z:
            if z.testzip() is not None:
                raise Problem("The archive did not read back as it was written, so it was not kept. Try again.")
        out = _free_name(folder, f"{world.name}_{_when()}", ".zip")
        os.rename(tmp, out)
        return out, facts
    finally:
        tmp.unlink(missing_ok=True)


def _manifest(z: zipfile.ZipFile) -> dict:
    try:
        facts = json.loads(z.read(MANIFEST).decode("utf-8"))
    except KeyError:
        raise Problem("This file is not a world saved from here.")
    if not isinstance(facts, dict) or facts.get("barsheet_archive") != 1 or not isinstance(facts.get("world"), str):
        raise Problem("This file is not a world saved from here.")
    return facts


@lru_cache(maxsize=512)
def _read_archive(path: str, size: int, mtime_ns: int) -> tuple[dict, str | None]:
    """(manifest, why it cannot be opened) of a zip: read once for as long as the file is the same."""
    try:
        with zipfile.ZipFile(path) as z:
            return _manifest(z), None
    except Problem as e:
        return {}, str(e)
    except (OSError, ValueError, zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError):
        return {}, "This archive cannot be read."


def archives(folder: Path, world: str | None = None) -> list[dict]:
    """The archives under a folder of backups, newest first: [{"file" (relative to it), "world", "title", "saved",
    "files", "bytes" (the zip's), "left_out", "error"}]; `world`: only those in that world's own folder. A zip put there
    by hand is listed like the others."""
    folder, out = Path(folder), []
    found = ((folder / world / "archives").glob("*.zip") if world else
             [p for g in ("*.zip", "*/archives/*.zip") for p in folder.glob(g)])
    for p in found:
        if p.name.startswith(PART):
            continue
        try:
            st = p.stat()
        except FileNotFoundError:
            continue
        facts, error = _read_archive(str(p), st.st_size, st.st_mtime_ns)
        out.append({"file": p.relative_to(folder).as_posix(), "bytes": st.st_size, "error": error,
                    **{k: facts.get(k) for k in ("world", "title", "saved", "files")},
                    "left_out": [x for x in facts.get("left_out") or [] if isinstance(x, dict)]})
    return sorted(out, key=lambda r: (str(r["saved"] or ""), r["file"]), reverse=True)


PLAIN_PART = re.compile(r'[^\\/:*?"<>|\x00-\x1f]+')


def _inside(name: str, world: str) -> str:
    """An entry's name below the world's folder; a Problem for one that would land anywhere else."""
    top, _, rel = name.partition("/")
    parts = rel.split("/")
    if top != world or not all(PLAIN_PART.fullmatch(x) and x.strip(". ") for x in parts):
        raise Problem("This archive holds a file that does not belong in a world's folder. Nothing was opened.")
    return rel


def open_archive(file: Path, world: Path, check) -> dict:
    """Unpack an archive as the new folder `world` and return its manifest. It is unpacked beside it, handed to `check`
    (the folder, the manifest; raises Problem), and only then given the name, so a damaged archive leaves nothing. Never over a folder."""
    file, world = Path(file), Path(world)
    _sweep(world.parent, OPENING)
    tmp = world.parent / f"{OPENING}{uuid.uuid4().hex}"
    try:
        with zipfile.ZipFile(file) as z:
            facts = _manifest(z)
            rows = [(i, _inside(i.filename, facts["world"])) for i in z.infolist()
                    if i.filename != MANIFEST and not i.is_dir()]
            if len(rows) != facts.get("files"):
                raise Problem("This archive does not hold all it says it holds. Nothing was opened.")
            if sum(i.file_size for i, _ in rows) + ROOM > shutil.disk_usage(world.parent).free:
                raise Problem("There is not enough room on the disk to open this archive.")
            tmp.mkdir()
            for info, rel in rows:
                to = tmp / rel
                to.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, open(to, "xb") as dst:  # the zip's own checksum is asked at each file's end
                    shutil.copyfileobj(src, dst, 1 << 20)
        check(tmp, facts)
        try:
            os.rename(tmp, world)
        except OSError:
            raise Problem(f"The folder {world.name} could not be made. If it is there already, choose another name.")
        return facts
    except (ValueError, EOFError, FileExistsError, zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError):
        raise Problem("This archive is damaged and cannot be opened. Nothing was opened.")
    finally:
        if tmp.exists():
            drop(tmp)
