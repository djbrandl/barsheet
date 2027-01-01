"""The run queue: the takes the director has lined up, of every world, in their order; and, while the director has it on, what
starts them, as many at once as the director lets go together (width, one unless they say more; Runner).

Putting a take in it is the director's go for that take as it stands then. Its row keeps what was shown (runs.to_queue): the mark of what
is sent or rendered and, of a paid take, the amount, the notices and how far it goes past its film's budget. It is started only for that:
whatever became different, by anyone, holds it. The Runner presses what the director would press (server.run_prepare and run_start,
local_prepare and local_start): every check, record and hook is theirs, and this file adds only reasons not to press.

It is one file of the desk's own (<projects>/.film_desk_turns/takes/runs/queue.json): {queue: line, entries: rows}, changed
only under its lock (RunQueue._change). A row: {id, world, job, at, usd, mark, shown, over, had, run, ended}. run None and
ended None: it waits. run "start-...": the Runner is pressing for it; run an id: that run is going. ended {said, at, held}: it
starts no more until the director queues it again; held: nothing of it was started. The line: {on, desk (the one that has it
on: a queue is on only for as long as that desk is open), why (it paused by itself), fails (the reasons of the last starts that gave nothing, in a
row), canvas (what the director lets a render replace), width (how many runs of this desk go together, pressed or queued; of those
on this PC never two: runs_facts._in_the_way)}. What a take costs now and whether it can run are read from the ledger and the take's
files each time.

What ComfyUI is or holds concerns the renders only, and they wait for it (Runner.look); a paid take behind them goes.

runs.py says when a run starts and ends (RunManager.on_start, on_end), which can be missed: a closed desk, a file that is held. What
became of a take is therefore asked of the records before its row is started (runs.since) and when a row's run is gone (Runner.settle).
A row leaves when its run gave its take, and stays with the reason when it did not; a run that failed without having been queued gets its
row then, so that no failure is lost (failed(), what waits on the director). Stdlib only.
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import threading
import time
from pathlib import Path

import comfy_canvas
import fp
import runs as film_runs
import runs_base  # noqa: E402
import runs_facts  # noqa: E402
import runs_paid  # noqa: E402
from film_production.core import cut, files, names

log = logging.getLogger("film-desk.queue")

FILE = "queue.json"
MAX = 100
WIDEST = 10  # how many runs may go together at most
TICK_S = 5  # how often a queue that is on looks by itself: at a ComfyUI that was busy, a conversation that ended, another desk's run
TRIES = 3  # how often a render is checked again when something of its world was saved between its check and its start
BUSY = "the run queue is being changed elsewhere: try again"
GONE = "that is no longer in the run queue"
KEEPS = "that take is going now: it keeps its place"
ID_RE = re.compile(r"[0-9a-f]{16}")
CLAIM = "start-"  # a row's run while its start is being pressed
QUEUED = ("paid", "local")  # the runs that make a take
NOT_SEEN = "The run ended and no desk saw how. The take's versions say what came of it."
NOT_KNOWN = "The desk closed while this take was being started. Look at its versions, then queue it again if none came."
NO_TAKE = "The run ended without its video. Its page on Shoot has its lines."
NO_ANSWER = "The request got no answer: it may have been charged. Its page on Shoot says where to look."
TO_FETCH = "The video did not arrive. Its request was sent: fetch it on Shoot, no new charge."
RESTARTED = "The desk was closed since. Nothing starts because it was opened again."
# why a row is held
CHANGED = "The take changed after you queued it. Queue it again."
UNKNOWN = "What it was when you queued it is not known. Queue it again."
WORLD_GONE = "its world cannot be read, or is gone"
NOT_SENT = {"cap": "It does not fit in the budget of this take.", "dry": "It cannot be sent as it is. Its page on Shoot says why.",
            "price": "No price could be found for this take."}
NOT_STARTED = "It could not be started. The desk's log says why."
# why the queue pauses itself
STOPPED = "You stopped a take. Start Queue goes on with the next one."
MAYBE_CHARGED = "A paid take got no answer, so it may have been charged. Start Queue when you have looked."
# what became of a take whose run nobody told of (runs.since)
BECAME = {"no answer": NO_ANSWER, "to fetch": TO_FETCH, "not made": "It was sent since you queued it, and no video was made. Queue it again."}
# why the renders wait
AWAY = "ComfyUI does not answer."
WORKING = "ComfyUI is working on another job."


def text_of(v, limit: int) -> bool:
    return isinstance(v, str) and 0 < len(v) <= limit


def valid(x) -> bool:
    if not isinstance(x, dict):
        return False
    e, mark, shown, usd, over, had = (x.get(k) for k in ("ended", "mark", "shown", "usd", "over", "had"))
    return (text_of(x.get("id"), 16) and bool(ID_RE.fullmatch(x["id"]))
            and all(text_of(x.get(k), 128) and bool(runs_base.NAME_RE.fullmatch(x[k])) for k in ("world", "job"))
            and text_of(x.get("at"), 40) and (x.get("run") is None or text_of(x["run"], 128))
            and (usd is None or (runs_base.finite_num(usd) is not None and usd >= 0))
            and (mark is None or isinstance(mark, dict) and all(isinstance(v, str) for v in mark.values()))
            and (shown is None or isinstance(shown, list) and all(isinstance(v, str) for v in shown))
            and (over is None or runs_base.finite_num(over) is not None)
            and (had is None or isinstance(had, dict) and isinstance(had.get("versions"), list) and isinstance(had.get("requests"), dict))
            and (e is None or isinstance(e, dict) and text_of(e.get("said"), 1000) and text_of(e.get("at"), 40)))


FIELDS = ("id", "world", "job", "at", "usd", "mark", "shown", "over", "had", "run", "ended")
OFF = {"on": False, "desk": None, "why": None, "fails": [], "canvas": None, "width": 1}


def valid_line(x) -> dict:
    """The queue's own state; one that does not read is off."""
    n = x.get("width") if isinstance(x, dict) else None
    width = n if runs_base._int(n, 1) and n <= WIDEST else 1
    d = x.get("desk") if isinstance(x, dict) else None
    if (not isinstance(d, dict) or not isinstance(d.get("pid"), int) or not text_of(d.get("key"), 40)
            or not (x.get("why") is None or text_of(x["why"], 1000)) or not isinstance(x.get("canvas"), (dict, type(None)))):
        return {**OFF, "fails": [], "width": width}
    fails = [f for f in x["fails"] if isinstance(f, str)] if isinstance(x.get("fails"), list) else []
    return {**{k: x.get(k) for k in OFF}, "on": x.get("on") is True, "fails": fails, "width": width}


def ended(said: str, **more) -> dict:
    return {"said": said[:1000], "at": runs_base.utc(), **more}


def sentence(x: str) -> str:
    x = runs_base.without_commands(x).strip()
    return f"{x[:1].upper()}{x[1:]}" + ("" if x.endswith((".", "!", "?")) else ".")


class RunQueue:
    def __init__(self, folder: Path):
        self.path = Path(folder) / "takes" / "runs" / FILE
        self.desk = {"pid": os.getpid(), "created": runs_base.proc_created(os.getpid()), "key": secrets.token_hex(8)}
        self._last: tuple | None = None  # what the file held when it was last read
        self.claimed: str | None = None  # the claim of the row this desk is pressing for now

    def _load(self) -> tuple[list[dict], int, bool, dict]:
        """(the rows in order, how many lines of the file are no row, whether the file was read and is none of ours, the line). RunError
        BUSY: it could not be read now, which says nothing of what is in it."""
        try:
            data = fp._retry(lambda: self.path.read_bytes(), 0.5)
        except FileNotFoundError:
            return [], 0, False, valid_line(None)
        except OSError:
            log.warning("the run queue could not be opened now", exc_info=True)
            raise film_runs.RunError(409, BUSY)
        try:
            whole = json.loads(data.decode("utf-8"))
            raw = whole["entries"]
            if not isinstance(raw, list):
                raise ValueError("its entries are not a list")
        except (ValueError, LookupError, TypeError):
            log.exception("the run queue does not read")
            return [], 0, True, valid_line(None)
        rows, seen = [], set()
        for x in raw:
            if valid(x) and x["id"] not in seen and (x["world"], x["job"]) not in seen:
                seen |= {x["id"], (x["world"], x["job"])}
                rows.append({k: x.get(k) for k in FIELDS})
        self._last = (rows, len(raw) - len(rows), False)
        return *self._last, valid_line(whole.get("queue"))

    def read(self) -> tuple[list[dict], int, bool]:
        """The rows, the lines that are none, and whether the file does not read (_load), for a page that lists more than the queue:
        while the file cannot be opened, as it was."""
        try:
            return self._load()[:3]
        except film_runs.RunError:
            return self._last or ([], 0, False)

    def _change(self, fn):
        """fn(rows, line) -> (the new rows, its answer), read and written under the queue's own lock; it may change `line`."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock = fp.FileLock(self.path.with_name("queue.lock"), busy=BUSY)
        if not lock.acquire(10):
            raise film_runs.RunError(409, BUSY)
        try:
            rows, _, broken, line = self._load()
            if broken:  # kept aside, never written over
                files.place(self.path, self.path.with_name("queue.unreadable.json"))
            was = json.dumps(line)
            new, answer = fn(rows, line)
            if new != rows or json.dumps(line) != was or broken:
                files.swap_in(self.path, files.as_text(json.dumps({"queue": line, "entries": new}, indent=1)))
            return answer
        finally:
            lock.release()

    # ---- on or paused
    def _mine(self, line: dict) -> bool:
        return line["on"] and line["desk"]["key"] == self.desk["key"]

    def _open(self, line: dict) -> bool:
        """Whether the desk that wrote the line is open."""
        d = line["desk"]
        return bool(d) and (d["key"] == self.desk["key"] or d["pid"] != os.getpid() and runs_base.proc_alive(d["pid"], d.get("created")))

    def mine(self) -> list[dict] | None:
        """The rows in order while this desk has the queue on, else None."""
        rows, _, _, line = self._load()
        return rows if self._mine(line) else None

    def state(self) -> dict:
        """{on, why: why it is paused when the director did not pause it, width}."""
        line = self._load()[3]
        on = line["on"] and self._open(line)
        return {"on": on, "why": None if on else RESTARTED if line["on"] else line["why"], "width": line["width"]}

    def width(self) -> int:
        """How many runs may go together. While the file cannot be read now: one."""
        try:
            return self._load()[3]["width"]
        except film_runs.RunError:
            return 1

    def set_width(self, n: int) -> None:
        """Those that are going go on, also when it is fewer."""
        def fn(rows, line):
            line["width"] = n
            return rows, None
        self._change(fn)

    def turn_on(self) -> None:
        def fn(rows, line):
            if not (line["on"] and self._open(line)):
                line.update(on=True, desk=self.desk, why=None, fails=[])
            return rows, None
        self._change(fn)

    def allow(self, canvas: dict) -> None:
        """What the director lets a render replace: {id: the canvas job, unread: whatever is there, since it cannot be read; for one render}."""
        def fn(rows, line):
            line["canvas"] = canvas
            return rows, None
        self._change(fn)

    def pause(self, why: str | None = None) -> None:
        """Those that are going end as they do. why: it pauses by itself, which is said."""
        def fn(rows, line):
            if self._mine(line) if why else line["on"]:
                line.update(on=False, why=why)
            return rows, None
        if self.path.exists():
            self._change(fn)

    def _count(self, line: dict, said: str | None, unanswered: bool = False) -> None:
        """A take of the queue gave its video (said None), or did not: two in a row pause it, and one that may have been charged for nothing
        does at once."""
        line["fails"] = [] if said is None else [*line["fails"], said[:300]][-2:]
        if self._mine(line) and unanswered:
            line.update(on=False, why=MAYBE_CHARGED)
        elif self._mine(line) and len(line["fails"]) == 2:
            line.update(on=False, why=f"Two takes in a row failed: {' '.join(line['fails'])} Start Queue when you have looked.")

    def told(self) -> dict:
        """What the director lets a render replace (allow)."""
        return self._load()[3]["canvas"] or {}

    # ---- the director's changes
    def _starting(self, x: dict, line: dict) -> bool:
        """Whether a desk that is open is pressing for the row now."""
        run = x["run"] or ""
        if not run.startswith(CLAIM) or x["ended"]:
            return False
        return run == self.claimed if (line["desk"] or {}).get("key") == self.desk["key"] else self._open(line)

    def add(self, world: str, job: str, going, go: dict | None = None) -> dict:
        """The job at the end of the queue. One that is there after a run that gave no take waits again, in its place.
        going(): the (world, job) of the runs and fetches that are going, asked under the lock, where a row whose run is not among them
        has lost it for good; a job is queued before its run or after it, and a take that is being fetched is not asked for again until
        it is here. go: what the director confirmed (runs.to_queue)."""
        def fn(rows, line):
            hit = next((x for x in rows if (x["world"], x["job"]) == (world, job)), None)
            if (world, job) in going() or hit and self._starting(hit, line):
                raise film_runs.RunError(409, f"a run or a fetch of take {job} is going now: queue it when that has ended")
            new = {**{k: (go or {}).get(k) for k in ("usd", "mark", "shown", "over", "had")}, "run": None, "ended": None}
            if hit is None:
                if len(rows) >= MAX:
                    raise film_runs.RunError(409, f"the run queue holds {MAX} takes at most")
                hit = {"id": secrets.token_hex(8), "world": world, "job": job, "at": runs_base.utc(), **new}
                return [*rows, hit], hit
            if not hit["ended"] and not hit["run"]:
                raise film_runs.RunError(409, f"take {job} is in the run queue already")
            again = {**hit, "at": runs_base.utc(), **new}
            return [again if x is hit else x for x in rows], again
        return self._change(fn)

    def move(self, ident: str, past: str, after: bool) -> None:
        """The row to just before, or after, the row `past`; every other row keeps its place, seen by that page or not."""
        def fn(rows, line):
            by = {x["id"]: x for x in rows}
            if ident not in by or past not in by or ident == past:
                raise film_runs.RunError(409, GONE)
            if any(by[k]["run"] and not by[k]["ended"] for k in (ident, past)):
                raise film_runs.RunError(409, KEEPS)
            rest = [x for x in rows if x["id"] != ident]
            at = rest.index(by[past]) + after
            return [*rest[:at], by[ident], *rest[at:]], None
        self._change(fn)

    def remove(self, ident: str, going) -> None:
        """going(): the ids of the runs that are going, asked under the lock; the row of one stays until it ends."""
        def fn(rows, line):
            hit = next((x for x in rows if x["id"] == ident), None)
            if hit is None:
                raise film_runs.RunError(409, GONE)
            if not hit["ended"] and (hit["run"] in going() or self._starting(hit, line)):
                raise film_runs.RunError(409, f"the run of {hit['job']} is going: its row leaves when it ends")
            return [x for x in rows if x is not hit], None
        self._change(fn)

    # ---- what the Runner does with a row, as it read it: one that changed meanwhile is left as it is
    def claim(self, row: dict) -> str | None:
        """The row is about to be started, and nobody else may take it. None: it was removed, queued again or started by the
        director meanwhile, or the queue was paused."""
        word = CLAIM + secrets.token_hex(8)

        def fn(rows, line):
            if not self._mine(line) or row not in rows:
                return rows, None
            self.claimed = word
            return [{**x, "run": word} if x == row else x for x in rows], word
        return self._change(fn)

    def give_back(self, word: str) -> None:
        """Nothing was started: the row waits again. One whose run has been told of keeps that run."""
        self._mark(lambda x: {**x, "run": None} if x["run"] == word else x)

    def bind(self, word: str, run: str) -> None:
        self._mark(lambda x: {**x, "run": run} if x["run"] == word else x)

    def hold(self, row: dict, said: str, found: list[str] | None = None) -> None:
        """found: notices the check had and the page had not: the dialog shows them when it is queued again."""
        self._mark(lambda x: {**x, "ended": ended(said, held=True, **({"found": found} if found else {}))} if x == row else x)

    def fail(self, row: dict, said: str) -> None:
        """Its start broke, or the provider's check did."""
        def fn(rows, line):
            if row in rows:
                self._count(line, said)
            return [{**x, "ended": ended(said)} if x == row else x for x in rows], None
        self._change(fn)

    def close(self, row: dict, became: str | None, said: str) -> None:
        """What became of a row by the records (runs.since), when no hook said it: it leaves with its video, else it failed. said: when they
        hold nothing."""
        def fn(rows, line):
            if row not in rows:
                return rows, None
            why = None if became == "video" else BECAME.get(became, said)
            self._count(line, why, became == "no answer")
            return [y for x in rows if (y := x if x != row else why and {**x, "ended": ended(why)})], None
        self._change(fn)

    # ---- what runs.py says; what it could not say, settle() finds
    def started(self, run: dict) -> None:
        kind = run.get("kind") or run.get("phase")
        if kind not in QUEUED or not self.path.exists():
            return

        def fn(rows, line):
            if kind == "local" and (line["canvas"] or {}).get("unread"):  # it was let replace what could not be read, once
                line["canvas"] = {**line["canvas"], "unread": False}
            return [{**x, "run": run["id"], "ended": None} if (x["world"], x["job"]) == (run["project"], run["job"]) else x for x in rows], None
        self._change(fn)

    @staticmethod
    def _of(x: dict, run: dict) -> bool:
        """Whether the row is this run's: by its id, or it waits or was being started and the start was not told of. No take has two
        runs at once: a run of its job that ends is the one it stood for."""
        return x["run"] == run["id"] or (not x["ended"] and (not x["run"] or x["run"].startswith(CLAIM))
                                         and (x["world"], x["job"]) == (run["project"], run["job"]))

    def ended(self, run: dict) -> None:
        kind, state = run.get("kind") or run.get("phase"), run["state"]
        if kind == "resume" and state == "done":  # the take that did not arrive has been fetched
            self._mark(lambda x: None if x["ended"] and (x["world"], x["job"]) == (run["project"], run["job"]) else x)
        elif kind in QUEUED and (self.path.exists() or state not in ("done", "stopped")):  # most runs are of no row
            self._change(lambda rows, line: self._end(rows, line, run))

    def _end(self, rows: list[dict], line: dict, run: dict):
        mine = any(self._of(x, run) for x in rows)
        if run["state"] == "done":
            if mine:
                self._count(line, None)
            return [x for x in rows if not self._of(x, run)], None
        if run["state"] == "stopped":  # the director's own press: its row stays, no row is made for it, and nothing else starts
            if self._mine(line):
                line.update(on=False, why=STOPPED)
            return [{**x, "run": run["id"], "ended": ended(run["outcome"])} if self._of(x, run) else x for x in rows], None
        said = run.get("outcome") or (TO_FETCH if run.get("resume_id") else NO_ANSWER if run.get("unanswered") else NO_TAKE)
        if mine or run.get("unanswered"):
            self._count(line, said, bool(run.get("unanswered")))
        if any((x["world"], x["job"]) == (run["project"], run["job"]) for x in rows):
            return [{**x, "run": run["id"], "ended": ended(said)} if self._of(x, run) else x for x in rows], None
        row = {**dict.fromkeys(FIELDS), "id": secrets.token_hex(8), "world": run["project"], "job": run["job"], "at": run["started"],
               "run": run["id"], "ended": ended(said)}
        return [*rows, row], None  # past MAX too: that is how many jobs may be queued, and no failure is lost

    def failed(self, world: str) -> list[dict]:
        """The runs of a world that gave no take, until the director clears the row or the job runs again. A row that is held had no
        run."""
        return [x for x in self.read()[0] if x["world"] == world and x["ended"] and not x["ended"].get("held")]

    def clear_failed(self, world: str, job: str) -> None:
        """The row of a job's failed run goes: the director answered it elsewhere."""
        self._mark(lambda x: None if x["ended"] and (x["world"], x["job"]) == (world, job) else x)

    def _mark(self, fn) -> None:
        if self.path.exists():
            self._change(lambda rows, line: ([y for x in rows if (y := fn(x)) is not None], None))


# --------------------------------------------------------------------------- what starts them
class Runner:
    """Presses for the first rows that can go, while this desk has the queue on and has room for one more. One thread, begun by Start Queue; it looks when it is told
    (a run ended, a take was queued) and every TICK_S, reading only the queue's file unless something waits in it. step() is one look."""

    def __init__(self, app):
        self.app, self.queue = app, app.queue
        self._wake, self._stop = threading.Event(), threading.Event()
        self._one = threading.Lock()  # one look at a time
        self._guard = threading.Lock()
        self._thread: threading.Thread | None = None
        self._tries: dict[str, int] = {}  # row id -> how often a render was refused after its check
        self._checked: dict[str, tuple] = {}  # row id -> (the row, the provider's check of it, when that ends): a check can upload, so one is used up
        self.local: dict | None = None  # why the renders wait: {said, ask: what the director can let them replace, {id, unread, lines}, or None}

    def begin(self) -> None:
        with self._guard:
            if self._thread is None and not self._stop.is_set():
                self._thread = threading.Thread(target=self._go, name="run-queue", daemon=True)
                self._thread.start()
        self.nudge()

    def nudge(self) -> None:
        self._wake.set()

    def close(self) -> None:
        self._stop.set()
        self.nudge()
        with self._guard:
            thread = self._thread
        if thread:
            thread.join(timeout=5)  # one that is still checking starts nothing any more (_try)

    def _go(self) -> None:
        while not self._stop.is_set():
            again = on = False
            try:
                again = self.step()
                on = self.queue.mine() is not None
            except Exception:
                log.exception("the run queue could not go on; it looks again")
                on = True
            if again:
                continue
            self._wake.wait(TICK_S if on else None)
            self._wake.clear()

    def step(self) -> bool:
        """Start the rows that can go now, in their order, while there is room. True: a row or the queue changed instead, so there is something to look at again."""
        with self._one:
            if self.queue.mine() is None:
                self.local = None
                return False
            if self.app.paid.full():
                return False
            self.settle()
            waits = [x for x in self.queue.mine() or [] if not x["run"] and not x["ended"]]
            looked = False
            for row in waits:
                if self._stop.is_set():
                    return False
                if row["usd"] is None:
                    if self.app.paid.on_this_pc():
                        continue
                    if not looked:
                        looked, _ = True, self.look()
                    if self.local:
                        continue
                if self._try(row):
                    return True
                if self.app.paid.full():
                    return False
            return False

    def settle(self) -> None:
        """The rows no hook spoke for: one whose run is going gets that run, and one whose run is gone gets what the records say became of it."""
        rows = [x for x in self.queue._load()[0] if not x["ended"]]
        if not rows:
            return
        going = self.app.paid.going()  # read after the rows: a run leaves its row before it leaves here
        ids = {g["run"] for g in going}
        runs = {(g["world"], g["what"]): g["run"] for g in going if g["kind"] in QUEUED and g["run"]}
        for row in rows:
            run = runs.get((row["world"], row["job"]))
            if run and run != row["run"]:
                self.queue._mark(lambda x, row=row, run=run: {**x, "run": run} if x == row else x)
            elif row["run"] and row["run"] not in ids and not self.queue._starting(row, self.queue._load()[3]):
                try:
                    became = self.app.paid.since(row["world"], row["job"], row["had"]) if row["had"] else None
                except Exception:  # its world does not read now
                    log.info("what became of the queued take %s of %s could not be read", row["job"], row["world"], exc_info=True)
                    continue
                if became != "unread":
                    self.queue.close(row, became, NOT_KNOWN if row["run"].startswith(CLAIM) else NOT_SEEN)

    # ---- what ComfyUI is and holds: the renders wait for it, together
    def look(self) -> bool:
        """Whether a render can go now; self.local says why not. Nothing is asked while a render of the desk goes: it is what ComfyUI works on."""
        if self.app.paid.on_this_pc():
            return self.local is None
        c, told = comfy_canvas.read(comfy_canvas.address(self.app.paid)), self.queue.told()
        ask = None
        if not c["reachable"]:
            why = AWAY
        elif c["running"] + c["pending"]:
            why = WORKING
        elif c["holds"] and c["id"] != told.get("id"):
            why, ask = f"ComfyUI's canvas holds results since {c['since']}.", {"id": c["id"], "unread": False, "lines": c["lines"]}
        elif c["holds"] is None and not told.get("unread"):
            why, ask = "whether ComfyUI holds results of your canvas could not be read.", {"id": None, "unread": True, "lines": c["lines"]}
        else:
            why = None
        self.local = {"said": f"Local takes wait: {why}", "ask": ask} if why else None
        return why is None

    # ---- one row
    def _try(self, row: dict) -> bool:
        """One row: it is started, or waits (False), or it leaves, failed or is held (True)."""
        app, world, job = self.app, row["world"], row["job"]
        if not app.run_may_start(world):
            return False
        word = None
        local = row["usd"] is None
        try:
            try:
                L = app.load(world)[0]
            except Exception:
                log.info("the world %s of a queued take could not be read", world, exc_info=True)
                return self._hold(row, WORLD_GONE)
            if row["mark"] is None or row["had"] is None:
                return self._hold(row, UNKNOWN)
            if (gone := self._gone(row)) is not None:
                return gone
            now = app.paid.estimate(world, job, L)
            if now["cannot"]:
                return self._hold(row, now["cannot"])
            if local != (now["kind"] == "local"):  # it was aimed at another model since
                return self._hold(row, CHANGED)
            if local:
                p = app.local_prepare(world, {"job": job}, queued=True)
                if app.paid.not_as_shown(row["mark"], {k: v for k, v in p["mark"].items() if k not in runs_facts.LOOKED_AT}):
                    return self._hold(row, CHANGED)
                if not self.look():  # again: what it holds now is what the quote was made over, or older
                    return False
                press = lambda: app.local_start(world, {"quote": p["quote"], "confirm": job}, queued=True)  # noqa: E731
            else:
                f = app.paid.queue_facts(world, job)
                if app.paid.not_as_shown(row["mark"], f["mark"]):
                    return self._hold(row, CHANGED)
                if not f["gate"]["ok"]:
                    return self._hold(row, f["gate"]["line"])
                if said := self._against(row, f["usd"], self._with_going(row, f["budget"], L), [*f["notices"], *f["lock_notices"]]):  # before anything is uploaded
                    return self._hold(row, *said)
                p = self._check(row)
                if not p["ok"]:
                    if p["stage"] == "dry":  # the runner or the provider said no
                        self.queue.fail(row, NOT_SENT["dry"])
                        return True
                    return self._hold(row, CHANGED if p["stage"] == "changed" else NOT_SENT.get(p["stage"]) or next(iter(p["lines"]), NOT_STARTED))
                q = p["quote"]
                if said := self._against(row, q["usd"], self._with_going(row, q["budget"]), [*q["notices"], *q["lock_notices"]]):
                    return self._hold(row, *said)
                press = lambda: app.run_start(world, {"quote": q["id"], "confirm_usd": q["usd"]}, queued=True)  # noqa: E731
            if self._stop.is_set() or not app.run_may_start(world):
                return False
            if (gone := self._gone(row)) is not None:  # the check took a while
                return gone
            word = self.queue.claim(row)
            if word is None:
                return True
            run = press()["run"]
            self._forget(row)
            self.queue.bind(word, run["id"])
            return False
        except Exception as exc:
            return self._refused(row, word, local, exc)
        finally:
            if word:
                self.queue.claimed = None

    def _gone(self, row: dict) -> bool | None:
        """What the records hold of the take since it was queued: a run that no hook told of is never paid for twice. None: nothing."""
        became = self.app.paid.since(row["world"], row["job"], row["had"])
        if became is None:
            return None
        if became == "unread":
            return False
        self._forget(row)
        self.queue.close(row, became, NOT_SEEN)
        return True

    def _check(self, row: dict) -> dict:
        """The provider's check of a paid row (run_prepare), once: a start that had to wait uses the one it has while its price holds."""
        was = self._checked.get(row["id"])
        if was and was[0] == row and time.monotonic() < was[2]:
            return was[1]
        p = self.app.run_prepare(row["world"], {"job": row["job"], "mark": row["mark"]}, queued=True)
        self._checked = {row["id"]: (row, p, time.monotonic() + p["quote"]["expires_s"] - 5)} if p["ok"] else {}
        return p

    def _forget(self, row: dict) -> None:
        self._checked.pop(row["id"], None)
        self._tries.pop(row["id"], None)

    def _refused(self, row: dict, word: str | None, local: bool, exc: Exception) -> bool:
        """A check or a start that was refused, by its reason: somebody else's run came first, so the row waits; the world of a render was saved
        meanwhile, so it is checked again; else the row is held, or failed when it broke."""
        refusal = isinstance(exc, film_runs.RunError) and exc.code < 500
        if not refusal:
            log.error("the queued take %s of %s could not be started", row["job"], row["world"], exc_info=exc)
        going = {(g["world"], g["what"]): g["run"] for g in self.app.paid.going() if g["kind"] in QUEUED and g["run"]}
        if word and (run := going.get((row["world"], row["job"]))):  # it goes: by the director's own press, or this one
            self.queue.bind(word, run)
            return False
        if refusal and exc.message == BUSY:  # nothing is known of the row
            return False
        if word:
            self.queue.give_back(word)
        if (self.app.paid.on_this_pc() if local else self.app.paid.full()) or not self.app.run_may_start(row["world"]):
            return False
        if local and not self.look():
            return False
        if refusal and (exc.code == 410 or local and word):
            n = self._tries[row["id"]] = self._tries.get(row["id"], 0) + 1
            if n < TRIES:
                self._checked.pop(row["id"], None)
                return True
        self._forget(row)
        if not refusal:
            self.queue.fail(row, NOT_STARTED)
            return True
        return self._hold(row, CHANGED if exc.message == runs_paid.SINCE_CHECK else next(iter(exc.lines if local else ()), exc.message))

    def _hold(self, row: dict, said: str, found: list[str] | None = None) -> bool:
        self._forget(row)
        self.queue.hold(row, sentence(said), found)
        return True

    def _with_going(self, row: dict, budget: dict | None, L: fp.Ledger | None = None) -> dict | None:
        """The film's budget with the paid takes of it that are going and whose money is not on record yet."""
        if not budget or budget["usd"] is None:
            return budget
        goes = unrecorded(self.app, L or self.app.load(row["world"])[0], row["world"], budget["film"])
        return {**budget, "over": max(0, round(budget["after"] + goes - budget["usd"], 2))} if goes else budget

    @staticmethod
    def _against(row: dict, price: float | None, budget: dict | None, notices: list) -> tuple | None:
        """Why a paid take is not what the director confirmed: (the sentence, the notices that are new); None: it is, as far as this says.
        price None: none on file, the provider's check says it."""
        usd = lambda x: f"${x:,.2f}"  # noqa: E731
        if price is not None and round(price * 100) > round(row["usd"] * 100):
            return (f"The price is now {usd(price)}; you confirmed {usd(row['usd'])}. Queue it again.",)
        over = (budget and budget["over"]) or 0
        if price is not None and round(over * 100) > round((row["over"] or 0) * 100):
            return (f"It goes {usd(over)} over the budget of {budget['title'] or budget['film']} now; "
                    + (f"you confirmed {usd(row['over'])} over." if row["over"] else "it was within it when you queued it.") + " Queue it again to generate it all the same.",)
        found = [str(x) for x in notices if str(x) not in (row["shown"] or [])]
        if found:
            return (f"The check found something that was not there when you queued it: {'; '.join(found)[:600].rstrip('.')}. "
                    "Queue it again to generate it all the same.", found)
        return None


# --------------------------------------------------------------------------- the page
def going_now(app) -> list[dict]:
    """What is going on this PC: the runs, the worlds being archived, the conversations Claude is working in."""
    now = app.paid.going()
    with app.guard:
        turns, saving = [n for n in app.runs], set(app.archiving)
    now += [{"kind": "archive", "world": d.name} for d in app.paid._projects() if d.name in saving or fp.archiving(d)]
    now += [{"kind": "turn", "world": n if runs_base.NAME_RE.fullmatch(n) else None} for n in turns]
    return now


def in_flight(L: fp.Ledger, run: dict) -> tuple[str | None, bool]:
    """(the film of a paid run that is going, whether its take or its request is on record, so in what is spent)."""
    sc, jb = cut.job_of(L.data, run["what"])
    sent = (bool(jb and cut.take_of(jb, run["take"]))
            or any(r["job"] == run["what"] and r["take"] in (run["take"], run["file_n"]) for r in fp.off_ledger(L)))
    return (sc or {}).get("film"), sent


def unrecorded(app, L: fp.Ledger, world: str, film: str | None) -> float:
    """The dollars of a film's paid takes that are going and not in what is spent yet."""
    return sum(g["usd"] for g in app.paid.going() if g["kind"] == "paid" and g["usd"] and g["world"] == world and in_flight(L, g) == (film, False))


def ahead(app, world: str, job: str) -> float:
    """The dollars that will be spent on a take's film before it: what is confirmed for the takes of the film that wait, and those that are
    going whose money is not on record yet."""
    L = app.load(world)[0]
    film = {j["id"]: sc.get("film") for sc in L.data["scenes"] for j in sc["jobs"]}
    waits = sum(x["usd"] or 0 for x in app.queue.read()[0] if x["world"] == world and x["job"] != job and not x["run"] and not x["ended"]
                and x["job"] in film and film[x["job"]] == film.get(job))
    return round(waits + unrecorded(app, L, world, film.get(job)), 2)


def view(app) -> dict:
    """{going: [{kind, world, title, what, started, time}], rows: [row], unread, broken, total: {usd, priced, unpriced}}.
    A row: {id, world, title, name (what the page calls the run), film, film_title, scene, job, state: waits | going | held | failed, said,
    kind, route, grade, usd (its price now), found (the notices it was held for), confirmed (the most it may cost, by the director's word), usd_source, time, budget, cannot, blocked}. cannot: why this
    job cannot run at all; blocked: why nothing of it can be checked at this moment. budget, of a row that waits, counts the paid takes that are
    going and those that wait before it, each once at what was confirmed. Also {queue: {on, why, width, widest, local: why the renders wait (Runner.look)}, count: {state: rows}, films: [{world, title, film,
    film_title, waiting, confirmed, budget}] of the paid takes that wait}; total is of those too."""
    app.paid.busy()  # a run that ended while no desk was open is finished first
    app.runner.settle()
    for _ in range(2):  # a run that starts or ends between the two reads is read again, not called lost
        going = going_now(app)
        live = {g["run"] for g in going if g.get("run")}
        entries, unread, broken, line = app.queue._load()
        if all(x["ended"] or x["run"] is None or x["run"] in live or app.queue._starting(x, line) for x in entries):
            break
    slots = [g for g in going if g["kind"] in ("paid", "local", "still", "fetch", None)]
    here = next((g for g in slots if g["kind"] in (*runs_base.ON_THIS_PC, None)), None)
    full = len(slots) >= line["width"] or any(g["kind"] is None for g in slots)
    turns = {g["world"] for g in going if g["kind"] == "turn"}
    saving = {g["world"] for g in going if g["kind"] == "archive"}
    films: dict[tuple, dict] = {}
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
        state = (("held" if x["ended"].get("held") else "failed") if x["ended"] else "waits" if x["run"] is None
                 else "going" if x["run"] in live or app.queue._starting(x, line) else "failed")
        said = x["ended"]["said"] if x["ended"] else None if state != "failed" else NOT_KNOWN if x["run"].startswith(CLAIM) else NOT_SEEN
        row = {**{k: x[k] for k in ("id", "world", "job")}, "title": titles[x["world"]],
               "name": names.call(books.get(x["world"], {}), f"job:{x['job']}"), "state": state, "said": said, "found": (x["ended"] or {}).get("found") or [], "confirmed": x["usd"],
               "film": None, "film_title": None, "scene": None, "budget": None,
               "kind": None, "route": None, "grade": None, "usd": None, "usd_source": None, "time": None, "cannot": None,
               "blocked": None}
        try:
            if L is None:
                row["cannot"] = WORLD_GONE
            else:
                sc = next((s for s in L.data["scenes"] if any(j.get("id") == x["job"] for j in s["jobs"])), None)
                if sc:
                    f = next((f for f in L.data.get("films") or [] if f["id"] == sc.get("film")), {})
                    row.update(film=f.get("id"), film_title=f.get("title"), scene=names.call(books[x["world"]], f"scene:{sc['id']}"))
                row.update(app.paid.estimate(x["world"], x["job"], L))
                most = row["usd"] if x["usd"] is None else x["usd"]
                if row["kind"] == "paid" and most is not None and state == "waits" and not row["cannot"]:
                    film = (row["world"], row["film"])
                    after = round(ahead.get(film, 0) + most, 2)
                    row["budget"] = fp.film_budget(L, row["job"], after)
                    ahead[film] = after
                    f = films.setdefault(film, {"world": row["world"], "title": row["title"], "film": row["film"], "film_title": row["film_title"],
                                                "waiting": 0, "confirmed": 0})
                    f.update(waiting=f["waiting"] + 1, confirmed=round(f["confirmed"] + most, 2), budget=row["budget"])
        except film_runs.RunError as exc:
            row["cannot"] = exc.message
        except Exception:  # one odd value of a ledger stays with its row
            log.exception("the job %s of %s could not be read for the run queue", x["job"], x["world"])
            row["cannot"] = "the desk could not read this take, or its film's money"
        row["blocked"] = (None if state == "going" else  # nothing of it is waited for
                          "A conversation is running in this world: a check waits until that ends." if row["world"] in turns else
                          f"{called(slots[0])} is going: one at a time, as you set it." if full and len(slots) == 1 else
                          f"{len(slots)} are going: no more at once, as you set it." if full else
                          f"{called(here)} is going: one at a time on this PC, whatever you set." if here and row["kind"] == "local"
                          else fp.ARCHIVING if row["world"] in saving else None)
        rows.append(row)
    for g in going:
        name = called(g)
        g.update(name=None if name == "Another run" else name, title=titles.get(g["world"]))
    waits = [r for r in rows if r["state"] == "waits" and r["kind"] == "paid" and not r["cannot"]]
    priced = [r["usd"] if r["confirmed"] is None else r["confirmed"] for r in waits if r["usd"] is not None or r["confirmed"] is not None]
    return {"going": going, "rows": rows, "unread": unread, "broken": broken, "queue": {**app.queue.state(), "widest": WIDEST, "local": app.runner.local if line["on"] and any(r["state"] == "waits" and r["kind"] == "local" for r in rows) else None},
            "films": list(films.values()),
            "count": {k: sum(r["state"] == k for r in rows) for k in ("waits", "going", "held", "failed")},
            "total": {"usd": round(sum(priced), 2), "priced": len(priced), "unpriced": len(waits) - len(priced)}}
