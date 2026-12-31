"""What is spent in a world, from its three sources, each read once: the ledger (takes and cost entries), the paid requests
beside it (requests_store), and the take log (takes/log.jsonl). Every take counts once, the ledger first.

What cannot be read is a line of its own, with no figure: it is counted as not priced and named, never as nothing.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from . import base
from . import requests_store as store

HAND = -1e6  # a ledger's figure may be below 0: money that came back, written by hand
THE_LOG, WHOSE = "the take log", "the list of requests that belong to another world"


@dataclass(frozen=True)
class Log:
    entries: tuple[dict, ...] = ()  # the lines that read, in file order
    bad: str | None = None  # the first line that does not, in words

    @property
    def takes(self) -> list[dict]:
        """The generations it holds: a line with a "kind" is something else."""
        return [e for e in self.entries if e.get("kind") is None]


def log_path(world: Path) -> Path:
    return Path(world) / "takes" / "log.jsonl"


def read_log(world: Path) -> Log:
    path = log_path(world)
    if not path.exists():
        return Log()
    try:
        lines = base.retry(path.read_bytes, 0.5).split(b"\n")
    except OSError:
        return Log(bad=f"{path}: it cannot be opened at this moment")
    entries, bad = [], None
    for i, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            e = json.loads(line.decode("utf-8"))
            why = "not an entry" if not isinstance(e, dict) else \
                "of no job or take" if any(isinstance(e.get(k), (list, dict)) for k in ("job", "take")) else None
        except json.JSONDecodeError as x:
            why = f"not JSON ({x.msg})"
        except UnicodeDecodeError:
            why = "not text"
        except RecursionError:
            why = "not an entry"
        if why:
            bad = bad or f"{path}: line {i} is {why}"
        else:
            entries.append(e)
    return Log(tuple(entries), bad)


@dataclass(frozen=True)
class Beside:
    """What is paid for and may not be in the ledger, as the disk held it at one moment."""
    log: Log
    requests: tuple[store.PaidRequest, ...]
    whose: bool  # whether it could be told which requests are another world's


def read(data, world: Path) -> Beside:
    known = store.ledgered(data, world)
    try:
        away, whose = store.elsewhere(world), True
    except base.Unreadable:  # they count as this world's
        away, whose = {}, False
    return Beside(read_log(world), tuple(store.of_world(world, known, away)), whose)


# What a request the ledger does not hold is to the page. An unread one has no figure.
ROW = {store.ASKED: "asked", store.UNCLEAR: "asked", store.ANSWERED: "sent", store.FAILED: "sent", store.FETCHED: "here",
       store.HELD: "unread", store.DAMAGED: "unread"}


def outside(data, at: Beside) -> list[dict]:
    """What is paid for and the ledger does not hold: [{job (library:rNNN for a picture), take, film (None: not known), state, usd (None: not known),
    estimated}]. state: asked (no answer: it may have been charged), sent (its result was not fetched), here (its video
    arrived, not registered), log (only the take log has it), unread (it cannot be read: take None is no take but the file
    that job names)."""
    film, held = {}, set()
    for sc, jb, t in _takes(data):
        film[jb["id"]] = sc.get("film")
        if t:
            held.add((jb["id"], t.get("n")))
    rows = {(r.of, r.take): {"state": ROW[r.state], "usd": None if r.unread else r.usd, "estimated": True}
            for r in at.requests if r.state in ROW and r.away is None}
    unnumbered = []
    for e in at.log.takes:
        key = (e.get("job"), e.get("take"))
        if key[1] is None:  # each of these is a take of its own
            unnumbered.append((key, {"state": "log", "usd": base.dollars(e.get("usd")), "estimated": bool(e.get("usd_est"))}))
        elif key not in held and rows.get(key, {}).get("state") not in ("asked", "sent"):  # one take, one line
            rows[key] = {"state": "log", "usd": base.dollars(e.get("usd")), "estimated": bool(e.get("usd_est"))}
    for what, bad in ((THE_LOG, at.log.bad), (WHOSE, not at.whose)):
        if bad:
            rows[(what, None)] = {"state": "unread", "usd": None, "estimated": True}
    return [{"job": job, "take": n, "film": film.get(job), **r} for (job, n), r in [*rows.items(), *unnumbered]]


def _takes(data):
    """(scene, job, take) of the ledger; (scene, job, None) for a job without one. What was removed is of no scene, and of the
    film it was in while that is there."""
    films = {f["id"] for f in data.get("films") or []}
    for x in store.removed(data):
        for jb in x["jobs"]:
            for t in jb["takes"]:
                yield ({"film": x["film"]} if x.get("film") in films else {}), jb, t
    for sc in data["scenes"]:
        for jb in sc.get("jobs") or []:
            for t in jb.get("takes") or [None]:
                yield sc, jb, t


def paid(entries) -> tuple[float, int]:
    """(dollars, how many hold no figure) of ledger takes or cost entries."""
    figures = [base.dollars(x.get("usd"), HAND) for x in entries]
    return sum(x for x in figures if x is not None), figures.count(None)


def add_up(takes, costs, rows: list[dict]) -> dict:
    """{takes, costs, outside, total, unpriced} to the cent, of ledger takes, cost entries and outside()'s rows."""
    (t_usd, t_un), (c_usd, c_un), (o_usd, o_un) = paid(takes), paid(costs), paid(rows)
    return {"takes": round(t_usd, 2), "costs": round(c_usd, 2), "outside": round(o_usd, 2),
            "total": round(t_usd + c_usd + o_usd, 2), "unpriced": t_un + c_un + o_un}


def of_world(data, rows: list[dict]) -> dict:
    out = add_up([t for _, _, t in _takes(data) if t], data["costs"], rows)
    return {**out, "takes": float(out["takes"]), "total": float(out["total"])}


def unread(rows: list[dict]) -> list[str]:
    """What could not be read, in words."""
    return [r["job"] if r["take"] is None else f"version {r['take']} of {r['job']}" for r in rows if r["state"] == "unread"]


def against_cap(data, at: Beside, job: str) -> list[dict]:
    """All that a job's cap counts, each once: [{take, where: log | ledger | asked | sent | here | unread | cost, usd}]. The take of a
    request is the number of its file, so it can be that of another take of the ledger: both count. For a take in both the higher
    charge stands. A cost entry of the job is a row with no take."""
    logged = {e["take"]: base.dollars(e.get("usd")) for e in at.log.takes if e.get("job") == job and e.get("take") is not None}
    held = [{"take": t.get("n"), "where": "ledger", "usd": base.dollars(t.get("usd"), HAND)}
            for _, jb, t in _takes(data) if jb["id"] == job and t]
    beside = [{"take": r["take"], "where": r["state"], "usd": r["usd"]} for r in outside(data, at) if r["job"] == job]
    of_ledger = {r["take"] for r in held}  # the log goes by these numbers
    for r in [*held, *(r for r in beside if r["take"] not in of_ledger)]:
        if r["take"] in logged:
            r |= {"where": "log", "usd": max((x for x in (logged[r["take"]], r["usd"]) if x is not None), default=None)}
    return held + beside + [{"take": None, "where": "cost", "usd": base.dollars(c.get("usd"), HAND)} for c in data.get("costs") or [] if c.get("job") == job]


def cap_total(rows: list[dict]) -> float:
    """The dollars of against_cap's rows, as far as they are known."""
    return paid(rows)[0]
