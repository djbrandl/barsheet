"""Files: where a path that somebody wrote down leads, what may be read there, and a file written whole or not at all."""
from __future__ import annotations

import contextlib
import errno
import functools
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import threading
import time
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from . import base, idents


# --------------------------------------------------------------------------- a path that is written down
class NotAPath(base.UserError):
    """What is written there cannot be a path."""


class Outside(base.UserError):
    """The words of a file outside the world are asked for."""


@dataclass(frozen=True)
class WorldPath:
    """A file or folder of the world."""
    file: Path  # where it is, its links followed
    stored: str  # as the ledger names it: from the world's folder, with forward slashes


@dataclass(frozen=True)
class OutsidePath:
    """One elsewhere on this PC. The director may have chosen it, and then it is listed with its whole path and sent as a picture,
    a video or a sound; a world that came as an archive can name any file of this PC, so its words are never read (words())."""
    file: Path
    stored: str  # its whole path, with forward slashes


def place_of(world: Path, stored: str) -> Path:
    """Where a path of the ledger leads, as it is written: whole, or from the world's folder."""
    return Path(world) / stored


def there(world: Path, stored) -> bool:
    """Whether a path of the ledger names a file that is there. One of the network is not asked for: it would hold up every page."""
    if not isinstance(stored, str) or not stored or stored.startswith(("\\\\", "//")):
        return False
    try:
        return place_of(world, stored).is_file()
    except (OSError, ValueError):
        return False


def real(path: Path) -> Path:
    """The path with its links followed. Within one read for a page (for_show) a path is followed once."""
    seen = _shown.get()
    return Path(path).resolve() if seen is None else seen.real(path)


def named(world: Path, stored: str | Path, folder: Path | None = None) -> WorldPath | OutsidePath:
    """The file that a ledger, a job.json (folder: the job's, from which its paths are read) or an archive names. The one place
    that says whether a file belongs to the world."""
    try:
        root, file = real(Path(world)), real(Path(folder or world) / stored)
    except (OSError, ValueError, RuntimeError, TypeError):
        raise NotAPath("a path in this world's files cannot be one of this system") from None
    if file.is_relative_to(root):
        return WorldPath(file, file.relative_to(root).as_posix())
    return OutsidePath(file, str(file).replace("\\", "/"))


def inside(world: Path, file: str | Path) -> bool:
    return isinstance(named(world, file), WorldPath)


def stored(at: WorldPath | OutsidePath) -> bytes:
    """The bytes of a text as its file has them: a character or a place in it is its id (idents). What a sha1 is taken of."""
    if not isinstance(at, WorldPath):
        raise Outside("The file lies outside this world: its words are not read.")
    return at.file.read_bytes()


def words(at: WorldPath | OutsidePath, data: dict | None = None) -> bytes:
    """The bytes of a text that is read, shown or sent as words: with the names in it. data: the ledger as it is held now, when
    its names may be newer than the file's."""
    raw = stored(at)
    return idents.spelled(raw, data if data is not None else base.world_of(at.file.parent)) if b"{{" in raw else raw


def text(at: WorldPath | OutsidePath, errors: str = "strict", data: dict | None = None) -> str:
    """The same as words, with one kind of line end."""
    return words(at, data).decode("utf-8", errors).replace("\r\n", "\n").replace("\r", "\n")


SENT_LISTS = {"reference_images": "image", "reference_videos": "video", "reference_audios": "audio"}  # job.json's


def job_files(world: Path, job_dir: Path, inputs: dict) -> dict[str, WorldPath | OutsidePath]:
    """Every file a job.json sends, by the names a confirmed price is held to: "prompt", "image 1", "video 1", ..."""
    said = inputs.get("prompt_file")
    out = {"prompt": named(world, said if isinstance(said, str) and said else "prompt.txt", job_dir)}
    for key, kind in SENT_LISTS.items():
        rows = inputs.get(key)
        out |= {f"{kind} {i}": named(world, x, job_dir) for i, x in enumerate(rows if isinstance(rows, list) else [], 1)
                if isinstance(x, str) and x.strip()}
    return out


# --------------------------------------------------------------------------- a path that a page sends
def plain_relative(rel) -> bool:
    """A client path that is relative in every reading: no drive (a UNC share would make the server open the network),
    no root, no colon (a drive or an alternate data stream), no control character."""
    if not isinstance(rel, str) or "\x00" in rel or ":" in rel or rel.startswith(("/", "\\")):
        return False
    pure = PureWindowsPath(rel)
    return not pure.drive and not pure.root


def resolve_inside(world: Path, rel: str) -> Path | None:
    """`world / rel` resolved, or None when it leaves `world` or cannot be resolved. A path that is not plainly relative is
    refused before the file system is touched."""
    if not plain_relative(rel):
        return None
    try:
        at = named(world, rel)
    except NotAPath:
        return None
    return at.file if isinstance(at, WorldPath) else None


def _is_link(path: Path) -> bool:
    """A link or a junction (os.path.isjunction is not there on Python 3.11)."""
    try:
        at = os.lstat(path)
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(at.st_mode) or getattr(at, "st_reparse_tag", 0) == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", -1)


def stays_inside(path: Path, world: Path) -> bool:
    """Not a link or junction, and resolving to somewhere in `world`."""
    try:
        return not _is_link(path) and inside(world, path)
    except (OSError, ValueError):
        return False


def _far_drive(anchor: str) -> bool:
    """Whether a drive is a network one, asked of Windows without going there."""
    if os.name != "nt":
        return False
    import ctypes
    return ctypes.windll.kernel32.GetDriveTypeW(anchor.replace("/", "\\")) == 4  # DRIVE_REMOTE


def near_path(p: Path) -> Path | None:
    """The path with its links followed one by one, or None when it leads to the network: no step touches the place a link
    points at before it is known to be on this PC."""
    todo, at = list(p.parts[1:]), Path(p.anchor)
    for _ in range(64):  # links followed, so a ring of them ends
        if str(at).startswith(("\\\\", "//")) or _far_drive(at.anchor):
            return None
        while todo:
            step = todo.pop(0)
            if step == "..":
                at = at.parent
                continue
            try:
                to = os.readlink(at / step)
            except (OSError, ValueError):  # no link, or not there
                at = at / step
                continue
            to = to.removeprefix("\\\\?\\")
            if to.lower().startswith("volume{"):  # a disk of this PC that is reached by a folder
                at = at / step
                continue
            if to.upper().startswith("UNC\\"):
                return None
            whole = at / to  # a link that names a whole path stands for all before it
            todo = [*whole.parts[1:], *todo]
            at = Path(whole.anchor)
            break
        else:
            return at
    return None


# --------------------------------------------------------------------------- what a file holds
IGNORED_FILES = {"thumbs.db", "desktop.ini", ".ds_store"}  # OS clutter that appears in folders on its own
KEPT_S = 30 * 86400
FRESH_S = 2.0  # a file changed so short a time before it was read can change again within the same tick of its clock


def _read_sha1(f: Path) -> str:
    h = hashlib.sha1()
    with open(f, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


LEADS_S = 600  # how long a process remembers where a path leads, for what it shows: only a link that is laid anew changes it
_leads: dict[Path, tuple[dict[str, Path], float]] = {}


class _Shown:
    """What one read for a page found out of files: where each path leads, and its sha1. The sha1 of files read before are kept
    from one read to the next, each with the size and the time of change it had then."""

    def __init__(self, f: Path):
        self.f, self.new = f, False
        was, at = _leads.get(f, ({}, -LEADS_S))
        if time.monotonic() - at >= LEADS_S:
            was = {}
            _leads[f] = was, time.monotonic()
        self.leads: dict[str, Path] = was
        self.sums: dict[str, str] = {}

    @functools.cached_property
    def known(self) -> dict:
        with contextlib.suppress(OSError, ValueError, AttributeError, TypeError, RecursionError):  # none, damaged or held: the files are read
            mark, _, rows = self.f.read_bytes().partition(b"\n")
            if hashlib.sha1(rows).hexdigest().encode() == mark:
                return {k: v for k, v in json.loads(rows).items() if self._is_row(v)}
        return {}

    def real(self, path: Path) -> Path:
        key = os.fspath(path)
        if key not in self.leads:
            self.leads[key] = Path(path).resolve()
        return self.leads[key]

    @staticmethod
    def _is_row(v) -> bool:
        return isinstance(v, list) and [type(x) for x in v] == [int, int, str] and bool(re.fullmatch(r"[0-9a-f]{40}", v[2]))

    def sha1(self, f: Path) -> str:
        key = os.fspath(f)
        if key not in self.sums:
            self.sums[key] = self._sha1(os.fspath(self.real(f)))
        return self.sums[key]

    def _sha1(self, at: str) -> str:
        was = os.stat(at)
        row = self.known.get(at)
        if row and row[:2] == [was.st_size, was.st_mtime_ns]:
            return row[2]
        began = time.time()
        sha, now = _read_sha1(at), os.stat(at)
        if began - was.st_mtime >= FRESH_S and (was.st_size, was.st_mtime_ns) == (now.st_size, now.st_mtime_ns):
            self.known[at], self.new = [was.st_size, was.st_mtime_ns, sha], True
        return sha

    def keep(self) -> None:
        if not self.new:
            return
        rows = json.dumps({k: v for k, v in self.known.items() if os.path.exists(k)}).encode()
        with contextlib.suppress(OSError):  # held by another reader: the next one keeps it
            self.f.parent.mkdir(parents=True, exist_ok=True)
            swap_in(self.f, hashlib.sha1(rows).hexdigest().encode() + b"\n" + rows, wait_s=0, sync=False)
            self._sweep()

    def _sweep(self) -> None:
        """Those of worlds that are gone, or not looked at for long, go: only files of this kind, and only in a folder of its own."""
        if _is_link(self.f.parent):
            return
        with os.scandir(self.f.parent) as rows:  # what it says of each comes with the listing: there can be thousands
            old = [e for e in rows if re.fullmatch(r"[0-9a-f]{16}\.json", e.name) and time.time() - e.stat(follow_symlinks=False).st_mtime > KEPT_S]
        for f in (Path(e.path) for e in old):
            with contextlib.suppress(OSError):  # one that is held goes another time
                if stat.S_ISREG(os.lstat(f).st_mode) and not _is_link(f):
                    f.unlink()


_shown: ContextVar[_Shown | None] = ContextVar("shown", default=None)


def shown_file(world: Path) -> Path:
    """Where the sha1 of a world's files are remembered: this PC's folder for temporary files, never the world's own."""
    name = hashlib.sha1(os.path.normcase(os.path.realpath(world)).encode("utf-8", "replace")).hexdigest()[:16]
    return Path(tempfile.gettempdir()) / "barsheet_seen" / f"{name}.json"


@contextlib.contextmanager
def for_show(world: Path):
    """One read for a page: within it a file is looked at once, and sha1() does not read one again whose size and time of change are
    those it was read with. Only around what is shown, and never around a write: what is registered, confirmed or sent is always read."""
    if _shown.get() is not None:
        yield
        return
    try:
        seen = _Shown(shown_file(world))
    except OSError:  # this PC has no folder for temporary files
        yield
        return
    token = _shown.set(seen)
    try:
        yield
    finally:
        _shown.reset(token)
        seen.keep()


def sha1(f: Path) -> str:
    seen = _shown.get()
    return _read_sha1(f) if seen is None else seen.sha1(f)


def facts(path: Path) -> tuple[str, int, int | None]:
    """(sha1, bytes, files). A directory hashes its sorted relative names + sizes + content hashes (no mtimes)."""
    if not path.is_dir():
        return sha1(path), path.stat().st_size, None
    rows = sorted((p.relative_to(path).as_posix(), p) for p in path.rglob("*")
                  if p.is_file() and p.name.lower() not in IGNORED_FILES)
    h, total = hashlib.sha1(), 0
    for rel, p in rows:
        size = p.stat().st_size
        h.update(f"{rel}\0{size}\0{sha1(p)}\n".encode("utf-8"))
        total += size
    return h.hexdigest(), total, len(rows)


# --------------------------------------------------------------------------- a file written whole or not at all
def as_text(s: str) -> bytes:
    """Words as a file of this system holds them, with its line ends."""
    return s.replace("\n", os.linesep).encode("utf-8")


def as_json(x) -> bytes:
    """`x` as the files beside the ledger hold it."""
    return as_text(json.dumps(x, indent=2))


def beside(f: Path) -> Path:
    """The name under which `f` is written before it is `f`: no other process or thread writes there."""
    return f.with_name(f"{f.name}.{os.getpid()}-{threading.get_ident()}.tmp")


def pour(f: Path, chunks, sync: bool = True, private: bool = False) -> None:
    """The chunks, one after the other, as `f`; sync: they are on the disk when this returns; private: no other user of the computer reads it."""
    with (os.fdopen(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600), "wb") if private else f.open("wb")) as fh:
        for x in chunks:
            fh.write(x)
        if sync:
            fh.flush()
            os.fsync(fh.fileno())


@contextlib.contextmanager
def _part(f: Path):
    tmp = beside(f)
    try:
        yield tmp
    finally:
        with contextlib.suppress(OSError):  # a file left over is no failure of the write
            tmp.unlink(missing_ok=True)


def swap_in(f: Path, data: bytes, was: bytes | None | bool = False, wait_s: float = 10.0, sync: bool = True, private: bool = False) -> bool:
    """`data` as the file `f`: written beside it, then swapped, so whatever is killed, the power included, leaves the old file or the new one.
    was: write only while `f` still holds these bytes (None: while it is not there); False is the answer when it does not.
    private: the file is its owner's alone to read (a key)."""
    with _part(f) as tmp:
        def swap() -> bool:
            if was is not False:
                try:
                    if f.read_bytes() != was:
                        return False
                except FileNotFoundError:
                    if was is not None:
                        return False
            os.replace(tmp, f)
            return True
        pour(tmp, [data], sync, private)
        return base.retry(swap, wait_s)


def new(f: Path, data: bytes) -> None:
    """`data` as the new file `f`, never over one that is there: FileExistsError."""
    with _part(f) as tmp:
        pour(tmp, [data])
        try:
            os.link(tmp, f)
            return
        except OSError as e:  # any other: a disk without hard links (exFAT)
            if isinstance(e, FileExistsError) or e.errno == errno.ENOSPC:
                raise
    fh = f.open("xb")  # its name is taken in one step all the same
    try:
        with fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
    except BaseException:
        f.unlink(missing_ok=True)
        raise


def new_named(folder: Path, stem: str, ext: str, data: bytes, nth: int = 1) -> Path:
    """The same under the first free name of <stem><ext>, <stem>_<nth><ext>, <stem>_<nth + 1><ext>, ..."""
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / f"{stem}{ext}"
    while True:
        try:
            new(f, data)
            return f
        except FileExistsError:
            f, nth = folder / f"{stem}_{nth}{ext}", nth + 1


class RunLog:
    """A run's own log: a new name in `folder`, <stem>.log or <stem>_1.log and so on, written again whole on every line.
    but: a file ending that no other file of that name may have either (the run's report)."""

    def __init__(self, folder: Path, stem: str, but: str | None = None):
        folder.mkdir(parents=True, exist_ok=True)
        name, k = stem, 0
        while True:
            self.path = folder / f"{name}.log"
            if but is None or not self.path.with_suffix(but).exists():
                with contextlib.suppress(FileExistsError):
                    os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                    break
            k += 1
            name = f"{stem}_{k}"
        self.lines: list[str] = []

    def add(self, text: str) -> None:
        self.lines += str(text).rstrip("\n").splitlines() or [""]
        swap_in(self.path, as_text("\n".join(self.lines) + "\n"), sync=False)


def copy_new(src: Path, to: Path) -> None:
    """A copy of `src` as `to`, whole or not there, never over a file."""
    with _part(to) as tmp:
        if to.exists():
            raise FileExistsError(str(to))
        shutil.copyfile(src, tmp)
        move_new(tmp, to)


def move_new(src: Path, to: Path) -> None:
    """`src` under the name `to`, never over a file that is there: the name is taken in one step, so two that move to it at once
    cannot both land."""
    src, to = Path(src), Path(to)
    if to.exists():
        raise FileExistsError(str(to))
    if os.name == "nt":  # a rename refuses a name that is taken
        base.retry(lambda: os.rename(src, to), 10.0)
    elif src.is_dir():  # no one step for a folder there: a rename only lands on an empty one
        os.rename(src, to)
    else:
        try:
            os.link(src, to)
        except FileExistsError:
            raise
        except OSError:  # a disk without hard links
            if to.exists():
                raise FileExistsError(str(to))
            os.replace(src, to)
        else:
            os.unlink(src)


def place(part: Path, to: Path) -> None:
    """The finished file `part` as `to`, over one that is there."""
    base.retry(lambda: os.replace(part, to), 10.0)


def set_aside(f: Path) -> Path:
    """`f` under another name, which nothing reads: <name>.set-aside, or the next of these that is free."""
    to, i = f.with_name(f.name + ".set-aside"), 1
    while to.exists():
        i += 1
        to = f.with_name(f"{f.name}.set-aside-{i}")
    base.retry(lambda: f.rename(to), 10.0)
    return to


# --------------------------------------------------------------------------- a file outside the world, written in place
class HalfWritten(Exception):
    """The file holds neither what it held before nor the whole new text, or that cannot be told."""


def check_writable(f: Path) -> None:
    """OSError when `f` cannot be written now. Nothing is changed."""
    with open(f, "r+b"):
        pass


def write_over(f: Path, was: bytes, data: bytes) -> bool:
    """`data` in the file `f` itself, so it stays the same file to whatever else holds it, over what this very handle reads:
    False when that is not `was`. OSError: `f` is as it was. HalfWritten: it is not."""
    with open(f, "r+b", buffering=0) as h:
        if h.readall() != was:
            return False
        try:
            _fill(h, data)
        except OSError:
            with contextlib.suppress(OSError):
                h.seek(0)
                if _of_this_write(h.readall(), was, data):  # never over what another program saved since
                    _fill(h, was)
            now = None
            with contextlib.suppress(OSError):
                h.seek(0)
                now = h.readall()
            if now != was:
                raise HalfWritten(str(f)) from None
            raise
    return True


def _fill(h, raw: bytes) -> None:
    h.seek(0)
    rest = memoryview(raw)
    while rest:
        rest = rest[h.write(rest):]
    h.truncate(len(raw))
    os.fsync(h.fileno())


def _of_this_write(now: bytes, was: bytes, new: bytes) -> bool:
    """Whether the file holds what this write can have left: the new text up to some place and the old one from there."""
    same = next((i for i, (a, b) in enumerate(zip(now, new)) if a != b), min(len(now), len(new)))
    return now == new or now[same:] == was[same:]
