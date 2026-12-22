"""How long the desk's runs took, and what that says about the next one.

A run that ended with its result adds one line to <world>/takes/runs/times.jsonl: {run, kind, runner, item, size,
seconds, at}. `size` is the run in words ("5 s at 480p, fal-seedance"), so runs of one size compare. The sentence the
desk shows before a press (`said`) is read from those lines, every world's together, since one PC runs them all. It
never guesses: with no line of the kind it says so. A stand-in's runs are kept apart from a real tool's (`runner`).
A run of no
world (a turn of the platform's conversation, the voices list) is kept the same way in the desk's own folder. Nothing here
decides anything: a line that cannot be written or read is left out. Stdlib only.
"""
from __future__ import annotations

import json
import logging
import math
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger("film-desk.run-times")

FILE = "times.jsonl"
NONE = "no run yet"


def add(world: Path, kind: str, runner: str, run: str, size: str | None, seconds: float, item: str | None = None) -> None:
    """One finished run. `size` None: nothing was sent or made, so its time says nothing about the next."""
    if size is None:
        return
    row = {"run": run, "kind": kind, "runner": runner, "item": item, "size": size, "seconds": round(max(0.0, seconds), 1),
           "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    path = Path(world) / "takes" / "runs" / FILE
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "ab") as fh:
            fh.write((json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))
    except OSError:
        log.exception("the time of a %s could not be kept", kind)


def read(worlds) -> list[dict]:
    """Every kept run of these worlds, oldest first, each once: an opened archive holds its first world's lines too, and
    two desks may both have seen a run end."""
    out: dict[str, dict] = {}
    for world in worlds:
        try:
            text = (Path(world) / "takes" / "runs" / FILE).read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:
            continue
        except OSError:
            log.exception("the run times of %s could not be read", Path(world).name)
            continue
        for line in text.splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict) and all(isinstance(r.get(k), str) for k in ("run", "kind", "runner", "size", "at")) \
                    and isinstance(r.get("seconds"), (int, float)) and math.isfinite(r["seconds"]) and r["seconds"] >= 0:
                out.setdefault(r["run"], r)
    return sorted(out.values(), key=lambda r: r["at"])


def words(seconds: float) -> str:
    s = int(round(seconds))
    if s < 1:
        return "under 1 s"
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min" + (f" {s % 60} s" if s % 60 else "")
    m = int(round(s / 60))
    return f"{m // 60} h" + (f" {m % 60} min" if m % 60 else "")


def _span(rows: list[dict]) -> str:
    lo, hi = words(min(r["seconds"] for r in rows)), words(max(r["seconds"] for r in rows))
    return lo if lo == hi else f"{lo} to {hi}"


def said(rows: list[dict], kind: str, runner: str, size: str | None) -> str:
    """What past runs of this kind took, those of the same size first."""
    mine = [r for r in rows if (r["kind"], r["runner"]) == (kind, runner)]
    same = [r for r in mine if r["size"] == size]
    if len(same) == 1:
        return f"the last run like this took {_span(same)}"
    if same:
        return f"{len(same)} past runs like this took {_span(same)}"
    if not mine:
        return NONE
    last = mine[-1]
    if len(mine) == 1:
        return f"{NONE} like this; the one other ({last['size']}) took {words(last['seconds'])}"
    return f"{NONE} like this; {len(mine)} others took {_span(mine)}, the last ({last['size']}) {words(last['seconds'])}"


def longest(rows: list[dict], kind: str, runner: str, size: str) -> float | None:
    """The most seconds a run of exactly this kind and size took; None when there was none."""
    return max((r["seconds"] for r in rows if (r["kind"], r["runner"], r["size"]) == (kind, runner, size)), default=None)


def last_said(rows: list[dict], kind: str, runner: str, size: str, noun: str, keep: int = 5) -> str:
    """What the last few runs of exactly this kind and size took, in a few words ("the last 5 turns took ...")."""
    last = [r for r in rows if (r["kind"], r["runner"], r["size"]) == (kind, runner, size)][-keep:]
    if not last:
        return NONE
    return f"the last {f'{len(last)} {noun}s' if len(last) > 1 else noun} took {_span(last)}"


def totals(world: Path) -> dict:
    """{"real" | "stand_in": {kind: {n, seconds, took}}} of one world's kept runs, for its spend page."""
    out: dict[str, dict] = {"real": {}, "stand_in": {}}
    for r in read([world]):
        t = out["stand_in" if r["runner"] == "test" else "real"].setdefault(r["kind"], {"n": 0, "seconds": 0.0})
        t["n"] += 1
        t["seconds"] += r["seconds"]
    return {who: {k: {**t, "took": words(t["seconds"])} for k, t in kinds.items()} for who, kinds in out.items()}
