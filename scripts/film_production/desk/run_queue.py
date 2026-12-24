"""The run queue: the jobs the director has lined up for a paid take or a local render, in their order, of every world.

It starts nothing. A row leads to the job's own check, price, cap and press (runs.py); the order is what the director
means to do next, not a rule. It is one file of the desk's own (<projects>/.film_desk_turns/takes/runs/queue.json) and
keeps only {id, world, job, at, run, ended}: what a job costs, how long such runs took and whether it can run are read
from the ledger and the job's files each time it is shown, so a price never goes stale here.

runs.py says when a run starts and ends (RunManager.on_start, on_end). A row leaves when its run gave its take, and stays
with the reason when it did not; a run that failed without having been queued gets its row then, so that no failure is
lost (failed(), what waits on the director). Stdlib only.
"""
from __future__ import annotations

import json
import logging
import re
import secrets
from pathlib import Path

import fp
import runs as film_runs
from film_production.core import cut, files, names

log = logging.getLogger("film-desk.queue")

FILE = "queue.json"
MAX = 100
BUSY = "the run queue is being changed elsewhere: try again"
GONE = "that is no longer in the run queue"
ID_RE = re.compile(r"[0-9a-f]{16}")
QUEUED = ("paid", "local")  # the runs that share the one render slot
NOT_SEEN = "The run ended and no desk saw how. The job's takes say what came of it."
NO_TAKE = "The run ended without its take. The job's Run section on Runs has its lines."
NO_ANSWER = "The request got no answer: it may have been charged. The job's Run section on Runs says where to look."
TO_FETCH = "The take did not arrive. Its request was sent: fetch it on Runs, no new charge."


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
                files.place(self.path, self.path.with_name("queue.unreadable.json"))
            new, answer = fn(rows)
            if new != rows or broken:
                files.swap_in(self.path, files.as_text(json.dumps({"entries": new}, indent=1)))
            return answer
        finally:
            lock.release()

    # ---- the director's changes
    def add(self, world: str, job: str, going: set[tuple]) -> dict:
        """The job at the end of the queue. One that is there after a run that gave no take waits again, in its place.
        going: the (world, job) of the runs and fetches that are going now; a job is queued before its run or after it, and
        a take that is being fetched is not asked for again until it is here."""
        def fn(rows):
            hit = next((x for x in rows if (x["world"], x["job"]) == (world, job)), None)
            if (world, job) in going:
                raise film_runs.RunError(409, f"a run or a fetch of job {job} is going now: queue it when that has ended")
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

    def move(self, ident: str, past: str, after: bool) -> None:
        """The row to just before, or after, the row `past`; every other row keeps its place, seen by that page or not."""
        def fn(rows):
            by = {x["id"]: x for x in rows}
            if ident not in by or past not in by or ident == past:
                raise film_runs.RunError(409, GONE)
            rest = [x for x in rows if x["id"] != ident]
            at = rest.index(by[past]) + after
            return [*rest[:at], by[ident], *rest[at:]], None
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
        elif kind in QUEUED and run["state"] == "done":
            self._mark(lambda x: None if x["run"] == run["id"] else x)
        elif kind in QUEUED and run["state"] == "stopped":  # the director's own press: its row stays, and no row is made for it
            self._mark(lambda x: {**x, "ended": {"said": run["outcome"], "at": film_runs.utc()}} if x["run"] == run["id"] else x)
        elif kind in QUEUED:
            self._change(lambda rows: self._failed(rows, run))

    @staticmethod
    def _failed(rows: list[dict], run: dict):
        said = {"said": run.get("outcome") or (TO_FETCH if run.get("resume_id") else
                                            NO_ANSWER if run.get("unanswered") else NO_TAKE), "at": film_runs.utc()}
        if any((x["world"], x["job"]) == (run["project"], run["job"]) for x in rows):
            return [{**x, "ended": said} if x["run"] == run["id"] else x for x in rows], None
        row = {"id": secrets.token_hex(8), "world": run["project"], "job": run["job"], "at": run["started"], "run": run["id"],
               "ended": said}
        return [*rows, row], None  # past MAX too: that is how many jobs may be queued, and no failure is lost

    def failed(self, world: str) -> list[dict]:
        """The runs of a world that gave no take, until the director clears the row or the job runs again."""
        return [x for x in self.read()[0] if x["world"] == world and x["ended"]]

    def clear_failed(self, world: str, job: str) -> None:
        """The row of a job's failed run goes: the director answered it elsewhere."""
        self._mark(lambda x: None if x["ended"] and (x["world"], x["job"]) == (world, job) else x)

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


def in_flight(L: fp.Ledger, run: dict) -> tuple[str | None, bool]:
    """(the film of a paid run that is going, whether its take or its request is on record, so in what is spent)."""
    sc, jb = cut.job_of(L.data, run["what"])
    sent = (bool(jb and cut.take_of(jb, run["take"]))
            or any(r["job"] == run["what"] and r["take"] in (run["take"], run["file_n"]) for r in fp.off_ledger(L)))
    return (sc or {}).get("film"), sent


def view(app) -> dict:
    """{going: [{kind, world, title, what, started, time}], rows: [row], unread, broken, total: {usd, priced, unpriced}}.
    A row: {id, world, title, name (what the page calls the run), film, film_title, scene, job, state: waits | going | ended, said, kind, route, grade, usd,
    usd_source, time, budget, cannot, blocked}. cannot: why this job cannot run at all; blocked: why nothing of it can be
    checked at this moment. budget counts a paid take that is going and the priced takes that stand before it, each once."""
    app.paid.busy()  # a run that ended while no desk was open is finished first
    for _ in range(2):  # a run that starts or ends between the two reads is read again, not called lost
        going = going_now(app)
        live = {g["run"] for g in going if g.get("run")}
        entries, unread, broken = app.queue.read()
        if all(x["ended"] or x["run"] is None or x["run"] in live for x in entries):
            break
    slot = next((g for g in going if g["kind"] in ("paid", "local", "still", "fetch", None)), None)
    turns = {g["world"] for g in going if g["kind"] == "turn"}
    saving = {g["world"] for g in going if g["kind"] == "archive"}
    ledgers, titles, books, ahead, rows = {}, {}, {}, {}, []  # ahead: {(world, film): dollars that will be spent before a row}

    def world(name):
        if name not in ledgers:
            try:
                ledgers[name] = app.load(name)[0]
                title = ledgers[name].data.get("title")
                titles[name] = title if isinstance(title, str) and title else name
                books[name] = names.book(ledgers[name].data)
            except Exception as exc:
                ledgers[name] = None
                titles[name] = name
                log.info("the world %s of the run queue could not be read: %s", name, exc)
        return ledgers[name]

    def called(g):
        """What a run that goes is of, by the names of its world; "Another run" when that is not known."""
        if g["world"] is not None:
            world(g["world"])
        book, key = books.get(g["world"], {}), str(g.get("what") or "")
        return next((names.call(book, k) for k in (key, f"job:{key}", f"scene:{key}") if k in book), "Another run")

    for g in going:  # a paid take that is going: on record once its request is sent, counted here until then
        if g["kind"] == "paid" and g["usd"] and (L := world(g["world"])):
            try:
                film, sent = in_flight(L, g)
                if film and not sent:
                    ahead[g["world"], film] = ahead.get((g["world"], film), 0) + g["usd"]
            except Exception:
                log.exception("the money of the run %s could not be read", g["run"])

    for x in entries:
        L = world(x["world"])
        state = "ended" if x["ended"] else "waits" if x["run"] is None else "going" if x["run"] in live else "ended"
        said = (x["ended"]["said"] if x["ended"] else NOT_SEEN) if state == "ended" else None
        row = {**{k: x[k] for k in ("id", "world", "job")}, "title": titles[x["world"]],
               "name": names.call(books.get(x["world"], {}), f"job:{x['job']}"), "state": state, "said": said,
               "film": None, "film_title": None, "scene": None, "budget": None,
               "kind": None, "route": None, "grade": None, "usd": None, "usd_source": None, "time": None, "cannot": None,
               "blocked": None}
        try:
            if L is None:
                row["cannot"] = "its world cannot be read, or is gone"
            else:
                sc = next((s for s in L.data["scenes"] if any(j.get("id") == x["job"] for j in s["jobs"])), None)
                if sc:
                    f = next((f for f in L.data.get("films") or [] if f["id"] == sc.get("film")), {})
                    row.update(film=f.get("id"), film_title=f.get("title"), scene=names.call(books[x["world"]], f"scene:{sc['id']}"))
                row.update(app.paid.estimate(x["world"], x["job"], L))
                if row["usd"] is not None and state != "going" and not row["cannot"]:
                    film = (row["world"], row["film"])
                    after = round(ahead.get(film, 0) + row["usd"], 2)
                    row["budget"] = fp.film_budget(L, row["job"], after)
                    ahead[film] = after
        except film_runs.RunError as exc:
            row["cannot"] = exc.message
        except Exception:  # one odd value of a ledger stays with its row
            log.exception("the job %s of %s could not be read for the run queue", x["job"], x["world"])
            row["cannot"] = "the desk could not read this run, or its film's money"
        row["blocked"] = ("Claude is working in this world: a check waits until that ends." if row["world"] in turns else
                          f"{called(slot)} is going: one paid take or render at a time."
                          if slot else fp.ARCHIVING if row["world"] in saving else None)
        rows.append(row)
    for g in going:
        name = called(g)
        g.update(name=None if name == "Another run" else name, title=titles.get(g["world"]))
    waits = [r for r in rows if r["state"] != "going" and r["kind"] == "paid" and not r["cannot"]]
    priced = [r["usd"] for r in waits if r["usd"] is not None]
    return {"going": going, "rows": rows, "unread": unread, "broken": broken,
            "total": {"usd": round(sum(priced), 2), "priced": len(priced), "unpriced": len(waits) - len(priced)}}
