"""Refusals, the clock and the cross-process lock."""
from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

LEDGER = "production.json"


class UserError(Exception):
    """Bad input: exit 1, message only."""


class Unreadable(UserError):
    """Something is there and cannot be read: never to be taken for nothing there."""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def money(x) -> str:
    return "$?" if x is None else f"${float(x):.2f}"


def num(x):
    """3 for 3.0: a figure as the ledger holds it."""
    x = float(x)
    return int(x) if x.is_integer() else x


def current(sl) -> dict | None:
    """The version in use of a slot ({current, versions})."""
    versions = sl.get("versions") if isinstance(sl, dict) else None
    return next((x for x in versions if isinstance(x, dict) and x.get("v") == sl.get("current")), None) \
        if isinstance(versions, list) else None


def dollars(x, least: float = 0.0) -> float | None:
    """A figure of money as a file holds it. None: there is none, or it cannot be one, which is not known and never nothing."""
    ok = isinstance(x, (int, float)) and not isinstance(x, bool) and least <= x <= 1e6
    return float(x) if ok else None


def world_of(folder: Path) -> Path | None:
    """The world a job's folder lies in: the first folder at or above it that holds a ledger."""
    return next((d for d in (folder, *folder.parents) if (d / LEDGER).is_file()), None)


# --------------------------------------------------------------------------- the cross-process lock
LOCK_WAIT_S = 30.0
LEDGER_BUSY = "the ledger is in use by another command; try again"


HELD: dict[str, int] = {}  # the lock files this process holds, normcased absolute paths, each with the thread that took it


class FileLock:
    """An exclusive lock held on a kept lock file (msvcrt.locking on Windows, flock elsewhere): the OS drops it when
    the holder exits or dies, so a crashed writer never leaves the ledger locked. `with FileLock(p):` waits up to
    LOCK_WAIT_S and then raises UserError(LEDGER_BUSY)."""

    def __init__(self, path: Path, busy: str = LEDGER_BUSY):
        self.path = Path(path)
        self.busy = busy
        self.fd: int | None = None

    def acquire(self, wait_s: float | None = None) -> bool:
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o666)
        deadline = time.monotonic() + (LOCK_WAIT_S if wait_s is None else wait_s)
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.fd = fd
                HELD[os.path.normcase(str(self.path.resolve()))] = threading.get_ident()
                return True
            except OSError:
                if time.monotonic() >= deadline:
                    os.close(fd)
                    return False
                time.sleep(0.05)

    def release(self) -> None:
        fd, self.fd = self.fd, None
        if fd is None:
            return
        HELD.pop(os.path.normcase(str(self.path.resolve())), None)
        try:
            if os.name == "nt":
                import msvcrt
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

    def __enter__(self) -> "FileLock":
        if not self.acquire():
            raise UserError(self.busy)
        return self

    def __exit__(self, *exc) -> None:
        self.release()


def retry(fn, wait_s: float):
    """fn(), retried on PermissionError: on Windows a replace fails while a reader has the file open, and an open can
    fail for the instant a replace takes."""
    deadline = time.monotonic() + wait_s
    while True:
        try:
            return fn()
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.05)


def is_held(path: Path, mine: bool = False) -> bool:
    """Whether this process holds the lock file; mine: whether this thread took it."""
    by = HELD.get(os.path.normcase(str(Path(path).resolve())))
    return by is not None and (not mine or by == threading.get_ident())
