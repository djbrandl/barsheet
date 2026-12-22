"""The run queue: the jobs the director has lined up for a paid take or a local render, in their order, of every world.

It starts nothing. A row leads to the job's own check, price, cap and press (runs.py); the order is what the director
means to do next, not a rule. It is one file of the desk's own (<projects>/.film_desk_turns/takes/runs/queue.json) and
keeps only {id, world, job, at, run, ended}: what a job costs, how long such runs took and whether it can run are read
from the ledger and the job's files each time it is shown, so a price never goes stale here.

runs.py says when a run starts and ends (RunManager.on_start, on_end). A row leaves when its run gave its take, and stays
with the reason when it did not. Stdlib only.
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
from pathlib import Path

import fp
import runs as film_runs

log = logging.getLogger("film-desk.queue")

FILE = "queue.json"
MAX = 100
BUSY = "the run queue is being changed elsewhere: try again"
GONE = "that is no longer in the run queue"
ID_RE = re.compile(r"[0-9a-f]{16}")
QUEUED = ("paid", "local")  # the runs that share the one render slot
NOT_SEEN = "The run ended and no desk saw how. The job's takes say what came of it."
NO_TAKE = "The run ended without its take. The job's Run section on Shots has its lines."
TO_FETCH = "The take did not arrive. Its request was sent: fetch it on Shots, no new charge."


def valid(x) -> bool:
    if not isinstance(x, dict):
        return False
    text = lambda v, limit: isinstance(v, str) and 0 < len(v) <= limit  # noqa: E731
    e = x.get("ended")
    return (text(x.get("id"), 16) and bool(ID_RE.fullmatch(x["id"]))
            and all(text(x.get(k), 128) and bool(film_runs.NAME_RE.fullmatch(x[k])) for k in ("world", "job"))
            and text(x.get("at"), 40) and (x.get("run") is None or text(x["run"], 128))
            and (e is None or isinstance(e, dict) and text(e.get("said"), 1000) and text(e.get("at"), 40)))


class RunQueue:
    def __init__(self, folder: Path):
        self.path = Path(folder) / "takes" / "runs" / FILE

    def read(self) -> tuple[list[dict], int, bool]:
        """(the rows in order, how many lines of the file are no row, whether the file is there and does not read)."""
        try:
            raw = json.loads(fp._retry(lambda: self.path.read_bytes(), 0.5).decode("utf-8"))["entries"]
            if not isinstance(raw, list):
                raise ValueError("its entries are not a list")
        except FileNotFoundError:
            return [], 0, False
        except (OSError, ValueError, LookupError, TypeError):
            log.exception("the run queue could not be read")
            return [], 0, True
        rows, seen = [], set()
        for x in raw:
            if valid(x) and x["id"] not in seen and (x["world"], x["job"]) not in seen:
                seen |= {x["id"], (x["world"], x["job"])}
                rows.append({k: x.get(k) for k in ("id", "world", "job", "at", "run", "ended")})
        return rows, len(raw) - len(rows), False

    def _change(self, fn):
        """fn(rows) -> (the new rows, its answer), read and written under the queue's own lock."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock = fp.FileLock(self.path.with_name("queue.lock"), busy=BUSY)
        if not lock.acquire(10):
            raise film_runs.RunError(409, BUSY)
        try:
            rows, _, broken = self.read()
            if broken:  # kept aside, never written over
                fp._retry(lambda: os.replace(self.path, self.path.with_name("queue.unreadable.json")), 5.0)
            new, answer = fn(rows)
            if new != rows or broken:
                tmp = self.path.with_name(f"queue.{secrets.token_hex(4)}.tmp")
                tmp.write_text(json.dumps({"entries": new}, indent=1), encoding="utf-8")
                fp._retry(lambda: os.replace(tmp, self.path), 10.0)
            return answer
        finally:
            lock.release()

    # ---- the director's changes
    def add(self, world: str, job: str) -> dict:
        """The job at the end of the queue. One that is there after a run that gave no take waits again, in its place."""
        def fn(rows):
            hit = next((x for x in rows if (x["world"], x["job"]) == (world, job)), None)
            if hit is None:
                if len(rows) >= MAX:
                    raise film_runs.RunError(409, f"the run queue holds {MAX} jobs at most")
                hit = {"id": secrets.token_hex(8), "world": world, "job": job, "at": film_runs.utc(), "run": None,
                       "ended": None}
                return [*rows, hit], hit
            if not hit["ended"]:
                raise film_runs.RunError(409, f"job {job} is in the run queue already")
            again = {**hit, "run": None, "ended": None}
            return [again if x is hit else x for x in rows], again
        return self._change(fn)

    def order(self, ids: list[str]) -> None:
        """The rows named, in that order; one the page did not know of yet keeps its place after them."""
        def fn(rows):
            at = {i: n for n, i in enumerate(ids)}
            return sorted(rows, key=lambda x: at.get(x["id"], len(ids))), None
        self._change(fn)

    def remove(self, ident: str, going: set[str]) -> None:
        """going: the ids of the runs that are going now; the row of one stays until it ends."""
        def fn(rows):
            hit = next((x for x in rows if x["id"] == ident), None)
            if hit is None:
                raise film_runs.RunError(409, GONE)
            if hit["run"] in going and not hit["ended"]:
                raise film_runs.RunError(409, f"the run of {hit['job']} is going: its row leaves when it ends")
            return [x for x in rows if x is not hit], None
        self._change(fn)

    # ---- what runs.py says
    def started(self, run: dict) -> None:
        if (run.get("kind") or run.get("phase")) not in QUEUED:
            return
        self._mark(lambda x: {**x, "run": run["id"], "ended": None}
                   if (x["world"], x["job"]) == (run["project"], run["job"]) else x)

    def ended(self, run: dict) -> None:
        kind = run.get("kind") or run.get("phase")
        if kind == "resume" and run["state"] == "done":  # the take that did not arrive has been fetched
            self._mark(lambda x: None if x["ended"] and (x["world"], x["job"]) == (run["project"], run["job"]) else x)
        elif kind in QUEUED:
            said = run.get("outcome") or (TO_FETCH if run.get("resume_id") else NO_TAKE)
            self._mark(lambda x: x if x["run"] != run["id"] else None if run["state"] == "done"
                       else {**x, "ended": {"said": said, "at": film_runs.utc()}})

    def _mark(self, fn) -> None:
        if self.path.exists():  # most runs are of no row
            self._change(lambda rows: ([y for x in rows if (y := fn(x)) is not None], None))


# --------------------------------------------------------------------------- the page
def going_now(app) -> list[dict]:
    """What is going on this PC: the runs, the worlds being archived, the conversations Claude is working in."""
    now = app.paid.going()
    with app.guard:
        turns, saving = [n for n in app.runs], set(app.archiving)
    now += [{"kind": "archive", "world": d.name} for d in app.paid._projects() if d.name in saving or fp.archiving(d)]
    now += [{"kind": "turn", "world": n if film_runs.NAME_RE.fullmatch(n) else None} for n in turns]
    return now


def view(app) -> dict:
    """{going: [{kind, world, title, what, started, time}], rows: [row], unread, broken, total: {usd, priced, unpriced}}.
    A row: {id, world, title, film, film_title, scene, job, state: waits | going | ended, said, kind, route, grade, usd,
    usd_source, time, budget, cannot, blocked}. cannot: why this job cannot run at all; blocked: why nothing of it can be
    checked at this moment. budget counts the priced takes that stand before it."""
    app.paid.busy()  # a run that ended while no desk was open is finished first
    for _ in range(2):  # a run that starts or ends between the two reads is read again, not called lost
        going = going_now(app)
        live = {g["run"] for g in going if g.get("run")}
        entries, unread, broken = app.queue.read()
        if all(x["ended"] or x["run"] is None or x["run"] in live for x in entries):
            break
    slot = next((g for g in going if g["kind"] in ("paid", "local", "fetch", None)), None)
    turn = any(g["kind"] == "turn" for g in going)
    saving = {g["world"] for g in going if g["kind"] == "archive"}
    ledgers, titles, queued, rows = {}, {}, {}, []

    def world(name):
        if name not in ledgers:
            try:
                ledgers[name] = app.load(name)[0]
                title = ledgers[name].data.get("title")
                titles[name] = title if isinstance(title, str) and title else name
            except Exception as exc:
                ledgers[name] = None
                titles[name] = name
                log.info("the world %s of the run queue could not be read: %s", name, exc)
        return ledgers[name]

    for x in entries:
        L = world(x["world"])
        state = "ended" if x["ended"] else "waits" if x["run"] is None else "going" if x["run"] in live else "ended"
        said = (x["ended"]["said"] if x["ended"] else NOT_SEEN) if state == "ended" else None
        row = {**{k: x[k] for k in ("id", "world", "job")}, "title": titles[x["world"]], "state": state, "said": said,
               "film": None, "film_title": None, "scene": None, "budget": None,
               "kind": None, "route": None, "grade": None, "usd": None, "usd_source": None, "time": None, "cannot": None,
               "blocked": None}
        if L is None:
            row["cannot"] = "its world cannot be read, or is gone"
        else:
            sc = next((s for s in L.data["scenes"] if any(j.get("id") == x["job"] for j in s["jobs"])), None)
            if sc:
                f = next((f for f in L.data.get("films") or [] if f["id"] == sc.get("film")), {})
                row.update(film=f.get("id"), film_title=f.get("title"), scene=sc.get("name") or sc["id"])
            try:
                row.update(app.paid.estimate(x["world"], x["job"], L))
            except film_runs.RunError as exc:
                row["cannot"] = exc.message
            except Exception:
                log.exception("the job %s of %s could not be read for the run queue", x["job"], x["world"])
                row["cannot"] = "the desk could not read this job"
        if row["usd"] is not None and state != "going":
            film = (row["world"], row["film"])
            queued[film] = round(queued.get(film, 0) + row["usd"], 2)
            row["budget"] = fp.film_budget(L, row["job"], queued[film])
        row["blocked"] = ("Claude is working in a conversation: a check waits until that ends." if turn else
                          f"A run is going for {slot.get('what') or 'another job'}: one paid take or render at a time."
                          if slot else fp.ARCHIVING if row["world"] in saving else None)
        rows.append(row)
    for g in going:
        if g["world"] is not None:
            world(g["world"])
        g["title"] = titles.get(g["world"])
    waits = [r for r in rows if r["state"] != "going" and r["kind"] == "paid" and not r["cannot"]]
    priced = [r["usd"] for r in waits if r["usd"] is not None]
    return {"going": going, "rows": rows, "unread": unread, "broken": broken,
            "total": {"usd": round(sum(priced), 2), "priced": len(priced), "unpriced": len(waits) - len(priced)}}
