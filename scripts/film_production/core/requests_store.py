"""A paid request: jobs/<job>/take_N.json, one file a take. The only reader and the only writer of these files, for the
runner, fp and the desk alike.

What a request is, is told by its file, by the ledger (whether it holds the take) and by the send lock (whether the run that
asked still waits). STEPS says what may follow what, and a step that is not there raises. A record that cannot be read is
its own answer, never "nothing there". Nothing here needs the ledger to read: without it, no take counts as registered.

    asked -> answered -> its video here -> in the ledger
    asked -> no answer -> found (answered) | not made

The runner writes `asked` before it asks, and the provider's id (`prediction_id`) the moment it is answered. `asked`: {id,
at, what, usd, request_id: the provider's id, when an unclear answer held one, cleared: when it was found not made}.

A request can go out through the ComfyUI of this PC, whose node asks the provider and keeps the provider's id to itself. Then
`asked` holds `comfy_prompt_id`, the id the job was given there before it was queued, and the record `comfy_prompt_id`, the one
it has. It is fetched from ComfyUI, while that knows it, and by nothing else.

A picture that a provider makes for the library is asked for the same way: sent/<rNNN>/take_N.json, one file a picture. The ledger
holds it once its cost entry has the request's id; the picture itself goes to refs/.
"""
from __future__ import annotations

import copy
import json
import os
import re
import secrets
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path

from . import base, files

NOTHING = "nothing there"
ASKED = "its run waits for the answer"
UNCLEAR = "it got no answer"
ANSWERED = "it was answered"
FETCHED = "its video is here"
FAILED = "the provider made no video"
REGISTERED = "its take is in the ledger"
NOT_MADE = "it was not made"
HELD = "its record cannot be opened now"
DAMAGED = "its record is damaged"
WHOSE = "it cannot be told which world's it is"  # opened_from.json does not read, and the request is not settled
OTHER = "no paid request"  # a take_N.json without one: a note of another tool

# state -> {step: the state after it}. What is not here cannot be done.
STEPS: dict[str, dict[str, str]] = {
    NOTHING: {"ask": ASKED, "adopt": ANSWERED},  # adopt: an id from the provider's page that no record here has
    ASKED: {"answer": ANSWERED, "refuse": NOTHING, "lose": UNCLEAR},
    UNCLEAR: {"find": ANSWERED, "clear": NOT_MADE, "register": REGISTERED},
    # forget: the ComfyUI that had it does not know it any more, so nobody can tell what became of it
    ANSWERED: {"keep": ANSWERED, "done": ANSWERED, "fail": FAILED, "fetch": FETCHED, "forget": UNCLEAR, "register": REGISTERED},
    FAILED: {"keep": FAILED, "done": ANSWERED, "fail": FAILED, "fetch": FETCHED, "register": REGISTERED},
    FETCHED: {"keep": FETCHED, "done": FETCHED, "fail": FETCHED, "fetch": FETCHED, "register": REGISTERED},
    REGISTERED: {"keep": REGISTERED, "done": REGISTERED, "fail": REGISTERED, "fetch": REGISTERED},
    NOT_MADE: {"register": REGISTERED},  # a video by that number is here after all
    HELD: {},
    # no new request, and nothing the director closes; a run that has it in hand goes on, and its take is registered
    WHOSE: {"keep": WHOSE, "done": WHOSE, "fail": WHOSE, "forget": WHOSE, "fetch": FETCHED, "register": REGISTERED},
    DAMAGED: {"set aside": NOTHING, "register": REGISTERED},
    OTHER: {"register": OTHER},  # the ledger may hold its take; there is no request to settle
}
OPEN = (ASKED, UNCLEAR, HELD, WHOSE, DAMAGED)  # it may have been charged, and nobody knows: no new request of the job goes out

PICTURES = "sent"  # <world>/sent/<rNNN>/: the paid requests of a library picture
RECORD = re.compile(r"take_(\d+)\.json")
TAKE_FILE = re.compile(r"(take_(\d+))\..+")
ELSEWHERE = "opened_from.json"  # takes/runs/: {request id: the world that sent it}, the requests that are fetched there


class StepRefused(base.UserError):
    """A step the state does not allow."""


def step(state: str, name: str) -> str:
    """The state after `name`. Raises StepRefused when it cannot follow."""
    if name not in STEPS[state]:
        raise StepRefused(f"a request cannot take the step '{name}' now: {state}")
    return STEPS[state][name]


def _when(text) -> datetime | None:
    """A moment as a record or the ledger holds it; a day alone is its last moment. None: it is none."""
    try:
        at = datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone()
        return at + timedelta(days=1) if len(text) == 10 else at
    except (ValueError, TypeError, AttributeError, OSError, OverflowError):
        return None


def _word(x) -> str | None:
    return x if isinstance(x, str) and x else None


def id_of(record: dict) -> str | None:
    """The id a record is known and fetched by: the provider's, or ComfyUI's, of a request that went out through it."""
    asked = record.get("asked")
    through = isinstance(asked, dict) and _word(asked.get("comfy_prompt_id"))
    return _word(record.get("prediction_id")) or (_word(record.get("comfy_prompt_id")) if through else None)


@dataclass(frozen=True)
class PaidRequest:
    folder: Path  # the job's
    take: int
    state: str
    record: dict = field(default_factory=dict, repr=False)  # as the file holds it; {}: nothing there, or not readable
    unread: str | None = None  # "held" | "damaged"
    away: str | None = None  # the world that sent it and fetches it, when that is not this one
    raw: bytes | None = field(default=None, repr=False)

    @property
    def file(self) -> Path:
        return self.folder / f"take_{self.take}.json"

    @property
    def video(self) -> Path:
        return self.folder / f"take_{self.take}.mp4"

    @property
    def of(self) -> str:
        """What it was asked for: a job's id, or library:rNNN."""
        return f"library:{self.folder.name}" if self.folder.parent.name == PICTURES else self.folder.name

    @property
    def asked(self) -> dict:
        return self.record["asked"] if isinstance(self.record.get("asked"), dict) else {}

    @property
    def id(self) -> str | None:
        """The provider's, or ComfyUI's (id_of)."""
        return id_of(self.record)

    @property
    def seen_id(self) -> str | None:
        """The id an answer held that did not say whether the request was made, or the one ComfyUI was asked to use."""
        return _word(self.asked.get("request_id")) or _word(self.asked.get("comfy_prompt_id"))

    @property
    def comfy(self) -> str | None:
        """How it is fetched, in words, when it went out through ComfyUI: None for any other."""
        if not _word(self.asked.get("comfy_prompt_id")):
            return None
        return (f"This request went out through ComfyUI: only that can give its video. In a terminal: seedance_comfy.py <job folder> "
                f"--resume {self.id or self.seen_id}, no new charge.")

    @property
    def keys(self) -> set[str]:
        """What it is known by, whatever it is asked under."""
        return {x for x in (self.id, _word(self.asked.get("id"))) if x}

    @property
    def usd(self) -> float | None:
        return base.dollars(self.record.get("price_estimate_usd"))

    @property
    def route(self) -> str | None:
        return _word(self.record.get("route"))

    @property
    def open(self) -> bool:
        return self.state in OPEN and self.away is None

    @property
    def said(self) -> str:
        """An open request, in words for the director."""
        n, one = self.take, "Picture" if self.of != self.folder.name else "Version"
        if self.state in (HELD, DAMAGED):
            return (f"The record of {one.lower()} {n} cannot be " + ("opened at this moment. " if self.state == HELD else "read: it is damaged. ")
                    + "Its request may have been charged: look at the provider's own page.")
        if self.state == WHOSE:
            return (f"{one} {n} was paid for, and it cannot be told whether another world sent it: takes/runs/{ELSEWHERE} does not "
                    "read. No paid run of this take starts until it does.")
        a, usd = self.asked, base.dollars(self.asked.get("usd"))
        at = _when(a.get("at"))
        told = ", ".join(x for x in (str(a["what"]) if a.get("what") else "", "" if usd is None else base.money(usd),
                                     f"asked for on {at:%Y-%m-%d %H:%M}" if at else "") if x)
        told = f"{one} {n} ({told})" if told else f"{one} {n}"
        if self.state == ASKED:
            return f"{told} is still running: its run waits for the provider's answer."
        where = (self.route or "").split("-")[0]
        sent = self.record.get("sent")
        where = _word(sent.get("over") if isinstance(sent, dict) else None) or (where if re.fullmatch(r"[a-z]{2,20}", where) else "the provider")
        if self.comfy:
            return f"{told} went out through ComfyUI, and what became of it is not known. This may have been charged: look at {where}'s own page."
        return f"{told} got no answer. This may have been charged: look at {where}'s own page."


# --------------------------------------------------------------------------- what the ledger holds
@dataclass(frozen=True)
class Ledgered:
    ids: frozenset = frozenset()  # the provider's request ids of its takes
    files: dict[str, list[dict]] = field(default_factory=dict)  # its takes by their file
    last: dict[str, int] = field(default_factory=dict)  # job folder -> the highest number of a take of that job, or of a take_N in it

    def holds(self, r: PaidRequest) -> bool:
        """Whether a take of it is this request's: it has the request's id, or, where no id says so, it is of the request's own
        file. A number is used again when its files are gone, so the file alone is not enough: the take has no other id, its file
        is there as it was registered, and it was not added before the request was asked for."""
        if r.id in self.ids:
            return True
        asked = _when(r.asked.get("at"))
        for f in (r.file, r.video) if self.files else ():
            for t in self.files.get(_norm(f), ()):
                rid, added = _word(t.get("request_id")), _when(t.get("date"))
                if (rid is None or r.unread or rid in (r.id, r.seen_id)) and _is_there(f, t.get("bytes") if f == r.video else None) \
                        and not (asked and added and asked > added):
                    return True
        return False


def _is_there(f: Path, size) -> bool:
    try:
        return f.is_file() and (not isinstance(size, int) or f.stat().st_size == size)
    except OSError:
        return False


def _norm(p: Path) -> str:
    return os.path.normcase(str(files.real(Path(p))))


def removed(data) -> list[dict]:
    """What was removed and can be put back: films (fp's _remove_film), and scenes, shots, runs and takes (things.py), each with
    the ids it held and its jobs with what each of their takes cost."""
    return [*(data.get("removed_films") or []), *(data.get("removed") or [])]


def removed_jobs(data) -> list[dict]:
    return [jb for x in removed(data) for jb in x["jobs"]]


def ledgered(data, world: Path) -> Ledgered:
    """The takes of the ledger `data`, of any schema, those of a removed film too."""
    ids, by_file, last = {c["request_id"] for c in data.get("costs") or [] if _word(c.get("request_id"))}, {}, {}  # pictures' first
    for jb in (jb for jobs in (*(sc.get("jobs") or [] for sc in data["scenes"]), removed_jobs(data)) for jb in jobs if jb.get("takes")):
        folder = _norm(Path(world) / "jobs" / str(jb.get("id")))
        for t in jb["takes"]:
            if _word(t.get("request_id")):
                ids.add(t["request_id"])
            if isinstance(t.get("n"), int):
                last[folder] = max(last.get(folder, 0), t["n"])
            if _word(t.get("path")):
                file = _norm(Path(world) / t["path"])
                by_file.setdefault(file, []).append(t)
                parent, name = os.path.split(file)
                if m := TAKE_FILE.fullmatch(name):
                    last[parent] = max(last.get(parent, 0), int(m[2]))
    return Ledgered(frozenset(ids), by_file, last)


def _look_up(world: Path | None) -> Ledgered:
    """What the ledger on disk holds; nothing, while it does not read."""
    try:
        return ledgered(json.loads(base.retry((world / base.LEDGER).read_bytes, 0.5)), world) if world else Ledgered()
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return Ledgered()


# --------------------------------------------------------------------------- another world's
def elsewhere(world: Path) -> dict[str, str]:
    """{request id: the world that sent it and fetches it}. Raises Unreadable when that cannot be told."""
    f = Path(world) / "takes" / "runs" / ELSEWHERE
    try:
        data = json.loads(base.retry(f.read_bytes, 0.5)) if f.exists() else {}
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict) or not all(isinstance(x, str) for x in data.values()):
        raise base.Unreadable("which paid requests belong to another world could not be read")
    return data


def leave_behind(world: Path, name: str, came_from: str) -> None:
    """The world in `world` was unpacked from the archive of `came_from` and will be called `name`: a request that was sent
    and never fetched stays the world's that sent it, unless this is that world again. One whose record is damaged has no
    id to leave behind: it stays here and is shown as damaged."""
    away = {}
    for r in of_world(world, away={}):
        if r.state == HELD:
            raise base.Unreadable(f"the record of version {r.take} of {r.folder.name} cannot be opened at this moment")
        rid = r.id or _word(r.asked.get("id"))
        if rid and r.state in (ASKED, UNCLEAR, ANSWERED, FAILED):
            away[rid] = came_from
    away = {rid: w for rid, w in {**away, **elsewhere(world)}.items() if w.casefold() != name.casefold()}
    out = Path(world) / "takes" / "runs" / ELSEWHERE
    if away or out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        files.swap_in(out, files.as_json(away) + os.linesep.encode())


# --------------------------------------------------------------------------- locks
def send_lock(folder: Path) -> base.FileLock:
    """Held by a runner from before a paid request goes out until its answer is written, and by whatever closes a request.
    The system lets go of it when the runner dies, so a held one is a run that still waits."""
    return base.FileLock(Path(folder) / "send.lock")


def got(lock: base.FileLock, wait_s: float) -> bool:
    """Whether the lock is this process's now. One that cannot be opened may be held."""
    try:
        return lock.acquire(wait_s)
    except OSError:
        return False


def sending(folder: Path) -> bool:
    lock = send_lock(folder)
    if not lock.path.is_file():
        return False
    if not got(lock, 0.2):
        return True
    lock.release()
    return False


def _write_lock(folder: Path) -> base.FileLock:
    """Held for the moment of one read, check and write. Not the send lock, which a run holds for minutes."""
    return base.FileLock(Path(folder) / "requests.lock", busy="the paid requests of this take are in use; try again")


# --------------------------------------------------------------------------- reading
def _load(f: Path, wait_s: float) -> tuple[bytes | None, dict, str | None]:
    """(its bytes, its record, why it does not read). (None, {}, None): it is not there."""
    try:
        raw = base.retry(f.read_bytes, wait_s)
    except FileNotFoundError:
        return None, {}, None
    except OSError:
        return None, {}, "held"
    try:
        rec = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        rec = None
    return (raw, rec, None) if isinstance(rec, dict) else (raw, {}, "damaged")


def _state(r: PaidRequest, there: bool, known: Ledgered, waits: bool) -> str:
    if not there:
        return NOTHING
    if (r.unread or r.id or r.asked) and known.holds(r):
        return REGISTERED
    if r.unread:
        return HELD if r.unread == "held" else DAMAGED
    if r.id:
        return FETCHED if r.video.is_file() else FAILED if r.record.get("error") and not r.record.get("output_url") else ANSWERED
    if not isinstance(r.record.get("asked"), dict):
        return OTHER
    return NOT_MADE if r.asked.get("cleared") else ASKED if waits else UNCLEAR


def _read(folder: Path, n: int, known: Ledgered, away: dict | None, waits: bool = False, wait_s: float = 0.5) -> PaidRequest:
    r = PaidRequest(Path(folder), n, NOTHING)
    raw, rec, unread = _load(r.file, wait_s)
    r = replace(r, record=rec, raw=raw, unread=unread)
    r = replace(r, state=_state(r, raw is not None or unread is not None, known, waits))
    if away is None:
        return replace(r, state=WHOSE) if r.state in (ASKED, UNCLEAR, ANSWERED, FAILED) else r
    rid = r.id or _word(r.asked.get("id"))
    return replace(r, away=away.get(rid) if rid and r.state != FETCHED else None)


def _elsewhere(world: Path | None) -> dict | None:
    """elsewhere(), or None when it cannot be told."""
    try:
        return elsewhere(world) if world else {}
    except base.Unreadable:
        return None


def _once(rows: list[PaidRequest]) -> list[PaidRequest]:
    """`rows` without a record that another one of the same request replaced: a step that found its file held went under the
    next number (_go_on), and the file it left still says what was known before."""
    key = lambda r: _word(r.asked.get("id")) or r.id
    best: dict[str, PaidRequest] = {}
    for r in rows:
        if k := key(r):
            best[k] = max(best.get(k, r), r, key=lambda x: (bool(x.id), bool(x.seen_id), x.take))
    return [r for r in rows if best.get(key(r) or "", r) is r]


def of_job(folder: Path, known: Ledgered | None = None, away: dict | None = None, waits: bool | None = None) -> list[PaidRequest]:
    """The records of a job's folder, by number. known, away: when the caller has them (ledgered, elsewhere). waits: whether
    a run of the job waits for an answer, when the caller knows it: it holds the send lock."""
    folder = Path(folder)
    ns = sorted(int(m[1]) for f in folder.glob("take_*.json") if (m := RECORD.fullmatch(f.name))) if folder.is_dir() else []
    if not ns:
        return []
    world = base.world_of(folder)
    known = _look_up(world) if known is None else known
    away = _elsewhere(world) if away is None else away
    out = _once([_read(folder, n, known, away) for n in ns])
    last = next((i for i in range(len(out) - 1, -1, -1) if out[i].open), None)  # a run numbers its take after every other
    if last is not None and (sending(folder) if waits is None else waits):
        out[last] = replace(out[last], state=ASKED)
    return out


def of_world(world: Path, known: Ledgered | None = None, away: dict | None = None) -> list[PaidRequest]:
    world = Path(world)
    known = _look_up(world) if known is None else known
    away = _elsewhere(world) if away is None else away
    return [r for root in (world / "jobs", world / PICTURES) if root.is_dir() for d in sorted(root.iterdir()) if d.is_dir()
            for r in of_job(d, known, away)]


def of_picture(world: Path, rid: str) -> Path:
    """The folder of a library picture's requests; of_job() and the steps take it as a job's."""
    return Path(world) / PICTURES / rid


def open_of(folder: Path, waits: bool | None = None) -> list[PaidRequest]:
    """The requests of a job that may have been charged and that nobody knows about."""
    return [r for r in of_job(folder, waits=waits) if r.open]


def one(folder: Path, n: int) -> PaidRequest:
    """Take n's request, whosever it is; its state is NOTHING when there is no record."""
    return next((r for r in of_job(folder, away={}) if r.take == n), PaidRequest(Path(folder), n, NOTHING))


def numbers(folder: Path) -> set[int]:
    """The takes that left a file in a job's folder, of whatever kind."""
    folder = Path(folder)
    return {int(m[2]) for f in folder.iterdir() if (m := TAKE_FILE.fullmatch(f.name))} if folder.is_dir() else set()


def next_take(folder: Path, known: Ledgered | None = None) -> int:
    """The number of the next request: after every record and video of the job, and after its takes in the ledger, whose files may
    be gone. While the ledger does not read, only the files tell."""
    folder = Path(folder)
    known = _look_up(base.world_of(folder)) if known is None else known
    here = [int(m[1]) for f in (folder.iterdir() if folder.is_dir() else ()) if (m := re.fullmatch(r"take_(\d+)\.(mp4|json)", f.name))]
    return max([known.last.get(_norm(folder), 0), *here]) + 1


def by_id(requests: Iterable[PaidRequest], rid: str) -> PaidRequest | None:
    """The one the provider calls `rid`. Raises Unreadable when it is in none, and one of them cannot be opened now."""
    held = None
    for r in requests:
        if r.id == rid:
            return r
        held = held or (r if r.unread == "held" else None)
    if held:
        raise base.Unreadable(f"the record of version {held.take} of {held.folder.name} cannot be opened at this moment; try again")
    return None


def of_take(folder: Path, file: Path, rid: str | None) -> PaidRequest | None:
    """The request a take came from: the one with the provider's id, else, without one, the one its file is named after.
    Raises Unreadable when it cannot be told now."""
    rows = of_job(folder, away={})
    if rid:
        return by_id(rows, rid) or next((r for r in rows if r.unread and Path(file).stem == r.file.stem), None)
    r = next((r for r in rows if _norm(file) == _norm(r.file.with_suffix(Path(file).suffix))), None)
    if r and r.unread == "held":
        raise base.Unreadable(f"the record of version {r.take} cannot be opened at this moment; try again")
    return r


# --------------------------------------------------------------------------- steps of the run that asks (it holds the send lock)
def ask(folder: Path, route: str, what: str, usd: float | None, sent: dict | None, comfy: str | None = None) -> PaidRequest:
    """Written before the paid request goes out: whatever happens now, it is known. sent: what fp keeps of what is sent. comfy: the
    id it gets in ComfyUI, when it goes out through that. Raises when the caller does not hold the send lock, or a request of this job is open."""
    folder = Path(folder)
    if not base.is_held(send_lock(folder).path):
        raise StepRefused("a paid request is asked for only while its job's send lock is held")
    if still := open_of(folder, waits=False):
        raise StepRefused(still[0].said)
    with _write_lock(folder):
        r = PaidRequest(folder, next_take(folder), NOTHING)
        to = step(r.state, "ask")
        rec = {"route": route, "asked": {"id": secrets.token_hex(8), "at": base.now(), "what": what, "usd": usd,
                                          **({"comfy_prompt_id": comfy} if comfy else {})},
               "price_estimate_usd": usd, "sent": sent}
        if not files.swap_in(r.file, files.as_json(rec), None):
            raise StepRefused(f"version {r.take} was asked for by another run")
        return replace(r, state=to, record=rec, raw=files.as_json(rec))


def _go_on(r: PaidRequest, name: str, change: Callable[[dict], object]) -> PaidRequest:
    """A step of the run that holds `r`. The run paid for it, so it is never dropped: where its file is gone or damaged it is
    written again, and where the file holds another request by now, or cannot be opened or written over, under the next free number. What the
    ledger holds stops nothing here: it only says, in the answer, whether the take is in it."""
    with _write_lock(r.folder):
        waits, known = base.is_held(send_lock(r.folder).path), _look_up(base.world_of(r.folder))
        now_ = _read(r.folder, r.take, Ledgered(), {}, waits, wait_s=10.0)
        if now_.keys & r.keys:
            r = replace(now_, state=ASKED) if name == "answer" and waits and now_.state == NOT_MADE else now_
        elif now_.state == NOTHING or now_.unread == "damaged":
            r = replace(r, raw=now_.raw)
        else:
            r = replace(r, take=next_take(r.folder, known), raw=None)
        to, rec = step(r.state, name), copy.deepcopy(r.record)
        change(rec)
        try:
            written = files.swap_in(r.file, files.as_json(rec), r.raw)
        except PermissionError:  # another program lets it be read, and not written over
            r = replace(r, take=next_take(r.folder, known), raw=None)
            written = files.swap_in(r.file, files.as_json(rec), None)
        if not written:
            raise base.Unreadable(f"the record of version {r.take} was changed by another program at this moment")
        r = replace(r, state=to, record=rec, raw=files.as_json(rec), unread=None)
        return replace(r, state=REGISTERED) if known.holds(r) else r


def answer(r: PaidRequest, rid: str, more: dict) -> PaidRequest:
    """The provider took the request, or ComfyUI did: its id, before anything else."""
    return _go_on(r, "answer", lambda rec: rec.update({**more, "comfy_prompt_id" if r.comfy else "prediction_id": rid}))


def refuse(r: PaidRequest) -> None:
    """The provider said that it made nothing: the record goes, and its number is free."""
    with _write_lock(r.folder):
        now_ = _read(r.folder, r.take, Ledgered(), {}, base.is_held(send_lock(r.folder).path), wait_s=10.0)
        step(now_.state, "refuse")
        if now_.keys & r.keys:
            base.retry(lambda: r.file.unlink(missing_ok=True), 10.0)


def lose(r: PaidRequest, seen_id: str | None = None) -> PaidRequest:
    """No answer, or one that does not say whether it was made. seen_id: an id that it held."""
    if not seen_id:
        return replace(r, state=step(r.state, "lose"))
    return _go_on(r, "lose", lambda rec: rec["asked"].update(request_id=seen_id))


def adopt(folder: Path, rec: dict) -> PaidRequest:
    """An id from the provider's page that no record here has: a record of its own, once the provider knew it."""
    with _write_lock(folder):
        r = PaidRequest(Path(folder), next_take(folder), NOTHING)
        to = step(r.state, "adopt")
        if not files.swap_in(r.file, files.as_json(rec), None):
            raise StepRefused(f"version {r.take} was asked for by another run")
        return replace(r, state=to, record=rec, raw=files.as_json(rec))


def keep(r: PaidRequest, more: dict) -> PaidRequest:
    """More of what is known of it."""
    return _go_on(r, "keep", lambda rec: rec.update(more))


def done(r: PaidRequest, url: str, final) -> PaidRequest:
    """The provider has the video. A download that fails can be tried again."""
    return _go_on(r, "done", lambda rec: rec.update(status="completed", final=final, output_url=url))


def forget(r: PaidRequest) -> PaidRequest:
    """ComfyUI does not know it any more (it restarted, or the job was taken out of its queue): open, until the director looked."""
    if not r.comfy:
        raise StepRefused("only a request that went out through ComfyUI can be forgotten there")
    return _go_on(r, "forget", lambda rec: rec["asked"].update(comfy_prompt_id=rec.pop("comfy_prompt_id", None) or r.seen_id))


def fail(r: PaidRequest, status: str, error, final) -> PaidRequest:
    """The provider made no video of it."""
    return _go_on(r, "fail", lambda rec: rec.update(status=status, error=error, final=final))


def fetch(r: PaidRequest, part: Path) -> PaidRequest:
    """The video is here whole: `part` becomes take_N.mp4."""
    to = step(r.state, "fetch")
    files.place(part, r.video)
    return replace(r, state=to)


# --------------------------------------------------------------------------- steps of the director
def _close(folder: Path, n: int, name: str, change: Callable[[dict], object]) -> PaidRequest | None:
    """`name` on the open request of take n. None: it is not open any more, or its record changed while it was looked at.
    Raises when its run still waits, or its record cannot be opened now."""
    folder = Path(folder)
    was = next((r for r in open_of(folder) if r.take == n), None)
    if was is None:
        return None
    if was.state in (ASKED, HELD, WHOSE):
        raise StepRefused(was.said)
    lock = send_lock(folder)
    if not got(lock, 1):
        raise StepRefused("A run of this take still waits for the provider's answer. Look again when it has ended.")
    try:
        with _write_lock(folder):
            r = next((r for r in open_of(folder, waits=False) if r.take == n), None)
            if r is None or r.raw != was.raw:
                return None
            if r.state == DAMAGED and name == "clear":
                to = step(r.state, "set aside")
                files.set_aside(r.file)
                return replace(r, state=to)
            to, rec = step(r.state, name), copy.deepcopy(r.record)
            change(rec)
            return replace(r, state=to, record=rec, raw=files.as_json(rec)) if files.swap_in(r.file, files.as_json(rec), r.raw) else None
    finally:
        lock.release()


def clear(folder: Path, n: int) -> PaidRequest | None:
    """The director looked: the request of take n was not made. Its record stays: closed, or, when it is damaged, set aside.
    None: none is open any more."""
    return _close(folder, n, "clear", lambda rec: rec["asked"].update(cleared=base.now()))


def find(folder: Path, n: int, rid: str, comfy: bool = False) -> PaidRequest | None:
    """The director found the request of take n at the provider, or in ComfyUI (comfy): its id goes into its own record, which
    closes it. None: it is not open any more."""
    return _close(folder, n, "find", lambda rec: rec.update({"comfy_prompt_id" if comfy else "prediction_id": rid}))


def which_open(folder: Path, n: int | None = None) -> int | None:
    """The take whose open request an id from the provider's page belongs to: `n`, else the only one that is open; None:
    none is. Raises when several are and which one was not said, when `n` is not one, when its run still waits."""
    rows = [r for r in open_of(folder) if not r.unread and n in (None, r.take)]
    if not rows and n is not None:
        raise base.UserError(f"version {n} has no open request")
    if len(rows) > 1:
        raise base.UserError(f"versions {', '.join(str(r.take) for r in rows)} got no answer: say which of them this is, --asked N")
    if rows and rows[0].state in (ASKED, WHOSE):
        raise base.UserError(rows[0].said)
    return rows[0].take if rows else None
