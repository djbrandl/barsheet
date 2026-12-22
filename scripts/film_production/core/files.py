"""A file written whole or not at all."""
from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path

from . import base


def as_json(x) -> bytes:
    """`x` as the files beside the ledger hold it, with this system's line ends."""
    return json.dumps(x, indent=2).replace("\n", os.linesep).encode("utf-8")


def swap_in(f: Path, data: bytes, was: bytes | None | bool = False, wait_s: float = 10.0) -> bool:
    """`data` as the file `f`: written beside it, then swapped, so whatever is killed, the power included, leaves the old file or the new one.
    was: write only while `f` still holds these bytes (None: while it is not there); False is the answer when it does not."""
    tmp = f.with_name(f"{f.name}.{os.getpid()}.tmp")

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
    try:
        with tmp.open("wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        return base.retry(swap, wait_s)
    finally:
        with contextlib.suppress(OSError):  # a file left over is no failure of the write
            tmp.unlink(missing_ok=True)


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
