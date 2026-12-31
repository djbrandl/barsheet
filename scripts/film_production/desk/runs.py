"""The desk's paid take: the only code on the desk that may start a paid video generation.

A quote (prepare) runs the take log's cap check, the runner's dry run, and the cap check again at the runner's price,
and stores the price with the hashes of every input file the job names. A start spends only on that quote, once, after
the director's confirmed click re-states the price to the cent, the job and its files are unchanged and the cap check
still passes. The runner writes to a log file in the project (never a pipe) and is never killed: closing the desk
mid-run must not lose a paid result.

A run is durable: `<project>/takes/runs/going.json` is created exclusively before the runner starts and removed only
after the finish step (ledger check, registration, take-log entry). Every entry point first reconciles the markers of
every project under the root: a live runner this manager is not reading is adopted, a dead one is finished from the
evidence on disk. So a relaunched desk, or a second one, sees the run, never starts a second, and never loses its take.

Two more kinds of run sit beside it. A local H3 render (`h3_run.py`, which registers its own take) shares the render
slot and its marker with the paid take: one render at a time on this PC. A Gemini review (`review_run.py`) has its own
slot per project, `<project>/takes/runs/review.json`, and is the one run the director may end while it goes. A local still
(`still_run.py`, one wanted picture on ComfyUI) is a third kind and shares the render slot too: one GPU; its own job can be
stopped. All are quoted by the tool's dry run, started only by the
director's confirm, write their whole output to a run log in takes/runs/, and end in one sentence per exit meaning.

Every refusal is a RunError with a line the director can read; anything unexpected is logged here and answered
generically. Stdlib only; reads may use fp and takes, every ledger or take-log write is fp.py or takes.py run as a
subprocess.
"""
from __future__ import annotations

import hmac
import ipaddress
import json
import logging
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
FP_DIR = HERE.parent
ROOT = FP_DIR.parents[1]
if str(FP_DIR) not in sys.path:
    sys.path.insert(0, str(FP_DIR))
import fp  # noqa: E402  (read only, and its FileLock; it puts scripts/ on the path)
import takes  # noqa: E402  (read only)
import targets  # noqa: E402  (read only: a target's kind, paid or local)
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import arrival_runs  # noqa: E402
import comfy_canvas  # noqa: E402  (reads ComfyUI, sends it nothing)
import run_times  # noqa: E402
from film_production.core import cut, files as files_, paid, requests_store as store, sends as sends_, stills  # noqa: E402
from film_production.core.base import Unreadable  # noqa: E402

log = logging.getLogger("film-desk.runs")

ROUTES = ("replicate", "wavespeed", *(r for m in paid.PAID.values() for r in m.ways))
finite_num = takes.real_num
LOG_ROUTE = takes.LOG_ROUTE  # the take log's route; wavespeed has no rates on file
LABELS = ("performance", "action", "test")
MEDIA_KINDS = ("image", "video", "audio")  # job.json inputs.reference_<kind>s, as the runners read them
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
REQUEST_RE = re.compile(r"[A-Za-z0-9._:-]{6,120}")
LOG_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,200}\.log")
DESK_FOLDER = ".film_desk_turns"  # in the projects folder: what the desk keeps that is of no world
VOICES_LIST = "the voices list"
FETCHED = "one result"  # a fetch waits for the provider, whatever the take: every fetch is like every other
DOLLARS = re.compile(r"\$(\d+(?:\.\d+)?)")
MAX_LINES, MAX_LINE = 400, 500
DRY_TIMEOUT_S, TOOL_TIMEOUT_S = 300, 120
MARKER, FINISH_LOCK = "going.json", "going.lock"
RESERVE_STALE_S = 60  # a marker with no pid and no log file this old: a start that died before its runner began
# The live runner polls for up to TIMEOUT_S = 3600 s and then downloads (600 s socket timeout): a pid-less marker whose
# log file was written within this long may still have its runner going.
RUNNER_MAX_S = 3600 + 900
PANEL = "FILM_DESK_PANEL"
FAKE = ROOT / "tests" / "fake_seedance_runner.py"
TOOL_FAILED = "the tool failed; see the desk's log"
START_FAILED = "the run could not be started"
UNFETCHED = "this take has a request whose result was never fetched: fetch it first (no new charge)"
NOT_MADE = "If it was not made, say so on the take: it runs again then."
NOT_OPEN = "that request is not open any more"
SUBMITTED = re.compile(rb"request (\S+) submitted -> take_(\d+)\.json")  # the runner's line, in a run's log
# the number a run's record has: as it was asked, and after a step that found its file held (the runner's moved())
NUMBER = re.compile(rb"^  (?:request \S+ submitted -> take_(\d+)\.json \(resume|the record of this request is take_(\d+)\.json from here on\r?$)", re.M)
ON_DISK = "this take has a version on disk that the ledger does not hold: register it first (no new charge)"
NO_TAKE = "desk: the runner finished but no video arrived"
IN_PANEL = "a paid video cannot be generated from a conversation: the director generates it on the desk"
# The local H3 render (h3_run.py, the render slot) and the Gemini review (review_run.py, a slot per project).
REVIEW_MARKER, REVIEW_LOCK = "review.json", "review.lock"
LOCAL_QUOTE_S = 600  # contract 9.5: a local render's quote lives 10 minutes
REVIEW_QUOTE_S = 600
# A pid-less marker (the pid write failed after the start) stays busy while its log was written this recently: a long
# take can go for hours; a review is the tool's 600 s plus a proxy's 900 s and the registration.
LOCAL_MAX_S, REVIEW_MAX_S = 6 * 3600, 3600
KEY_RE = re.compile(r"(take|rung|shot|library|cast|location|prop|film):[^\x00-\x1f\x7f]{1,150}")  # review_run resolves it
FILE_LINE = re.compile(r"^  (.+) \((\d+(?:\.\d+)?) MB\) as (.+?), (.+)$")  # review_run's "would send:" lines
UNDER_TENTH = "under 0.1 MB"  # what "0.0 MB" says of a file that is there
ONE_FILE = re.compile(r"  one file: (\S+), at most (\S+ MB)")  # a whole cut's parts are joined into this
NOT_SENT = "  not sent: "  # ... and what it leaves out, under them
SENT_TOO = "  sent too: "  # ... and the Gemini tool's own rules and skills, which go with every request
REVIEW_BUSY = "Gemini is at another item of this world now. One goes at a time."
LINT_PRESS = "the director pressed Generate Video with the prompt check's findings on the page"  # the runner's typed reason
BRIEF_KINDS = ("review", "arc", "describe", "style", "layout", "shots")  # review_run.py --brief
NO_ITEM = "there is no such item in this project: "
# review_run.py's bad-input lines for an item the ledger does not hold (its resolve() and fp's find_* sentences)
UNKNOWN_ITEM = re.compile(r"(no (job|take|shot|cast|location|prop|library entry) |There is no film |unknown scene |(?:job|take) \S+ has no (?:take|version) |"
                          r"bad (?:take|version) number |bad item key |Gemini reviews .* is not one of those)")
FILE_ARG_MAX = 300
LOCAL_IN_PANEL = "a local render cannot be started from a conversation: the director starts it on the desk"
REVIEW_IN_PANEL = "a review is started by the director, from the item's Review with Gemini button"
LOCAL_END = {  # h3_run.py's exit meanings, one sentence each
    "done": "The render finished. The version is ready to review on Shoot.",
    "refused": "Not started: something stands in its way.",
    "failed": "The render ended without a video. No version was made.",
    "unregistered": "The video was made but did not become a version. It is in the take's folder: Use My Own Video brings it in.",
    "error": "Not started: the take could not be read.",
    "stopped": "You stopped the render; no version was made.",
    "unknown": "The render ended without saying how. Look at the take's versions: one may be there.",
}
# what a blocker of review_run.py says to someone at a command line, left out on the desk
RUN_HINT = re.compile(r" \(or give --[\w-]+\)|:? (?:shorten the prompt or )?name one (?:file )?with --file$")


def sentence(text: str) -> str:
    text = text.strip().rstrip(".")
    return f"{text[:1].upper()}{text[1:]}."


# why a render did not go, as its tool says it, in the director's words with what to do about it
REASONS = ((re.compile(r"ComfyUI (?:is not reachable|does not answer)", re.I), "ComfyUI is not running on this PC. Start ComfyUI, then start this again."),
           (re.compile(r"queue is not empty", re.I), "ComfyUI is working on something else now. Start this again when that is done."),
           (re.compile(r"could not be started", re.I), "the program that renders could not be opened on this PC. Tools and keys, under Settings, says what is missing."))


def reason(state: str, said: str | None, end: dict) -> str:
    """How a render on this PC ended, with its cause when the tool gave one."""
    if state not in ("refused", "failed") or not said:
        return end[state]
    lead = "Not started" if state == "refused" else "No version was made"
    known = next((words for rx, words in REASONS if rx.search(said)), None)
    if known:
        return f"{lead}: {known}"
    if state == "failed":
        return end[state]
    why = re.sub(r" \(and [0-9]+ more above\)$", "", re.sub(r"^refused: ", "", said)).split("; ")[0].strip().rstrip(".")
    return f"{lead}: {why}."


REVIEW_END = {  # review_run.py's exit meanings, one sentence each
    "done": "Gemini's report is in.",
    "refused": "Nothing was sent.",
    "failed": "Gemini gave no report.",
    "signin": "Gemini's tool is not signed in on this PC. Run agy once and sign in, then send it again.",
    "quota": "Gemini says the plan's allowance is used up for now. Send it again later.",
    "turned": "Gemini turned it away for the moment. That does not mean the plan is used up: send it again in a few minutes.",
    "unregistered": "The report was written but could not be kept with the item. Send it again.",
    "credits": "The reviewer tool reports that it used AI credits, which cost money past the plan. Turn off Use AI Credits "
               "in its settings (run agy, then /settings) before the next review.",
    "error": "Nothing was sent: the item could not be read.",
    "stopped": "You stopped the review; no report was kept. What Gemini's tool had by then may have been uploaded.",
    "unknown": "The review ended without saying how. Send it again when you want its facts.",
}
# The local still (still_run.py: one wanted picture on ComfyUI): the render slot, as the local H3 render.
STILL_IN_PANEL = "a picture cannot be made from a conversation: the director starts it on the desk"
LIST_END = "end of list: "  # wanted_run.py's
ALL = "all"  # in place of a library entry: every picture that is wanted
ROUGH = "rough"  # the same: a rough still of every shot of a film that has no picture (rough_stills.py)
LISTS = (ALL, ROUGH)
ONE_PRESS_S = 300  # what is known to take longer, all its pictures together, is quoted first (one_press)
STILL_END = {  # still_run.py's exit meanings, one sentence each
    "done": "The picture is made and in the library.",
    "refused": "The picture was refused; nothing was started.",
    "failed": "ComfyUI made no picture; nothing changed.",
    "stopped": "The picture was stopped; nothing changed.",
    "unregistered": "The picture was made but the library did not take it; it is in the references folder, and Assets lists "
                    "it under Loose files.",
    "error": "Not started: the picture's entry could not be read.",
    "unknown": "It ended without saying how. Look in the library: the picture may be there.",
}
LOCAL_EXIT = STILL_EXIT = {0: "done", 1: "error", 2: "error", 3: "refused", 4: "failed", 5: "unregistered", 6: "stopped"}
REVIEW_EXIT = {0: "done", 1: "error", 2: "error", 3: "refused", 4: "failed", 5: "signin", 6: "quota", 7: "unregistered",
               8: "credits", 9: "turned"}
# The voice run (voice_run.py: ElevenLabs, paid per character): its own slot per project, never the render slot.
VOICE_MARKER, VOICE_LOCK = "voice.json", "voice.lock"
VOICE_QUOTE_S = 600
VOICE_MAX_S = 3600  # a pid-less voice marker: requests of 120 s each, one per line
VOICE_IN_PANEL = "a voice run cannot be started from a conversation: the director starts it on the desk"
VOICE_BUSY = "a voice run is going for this project"
LINE_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,15}")
# voice_run.py's dry-run line for one line to speak
SPEAK_LINE = re.compile(r"^  (\S+) (.+?): (?:voice (.+) \((\S+)\)|no voice), (\d+) characters(?: at (\S+) s)? -> (\S+)$")
VOICE_END = {  # voice_run.py's exit meanings, one sentence each
    "done": "Every line was spoken and placed on the scene.",
    "refused": "The voice run was refused; nothing was sent.",
    "failed": "A request failed; the lines made before it stay placed.",
    "unregistered": "A sound was made but not placed on the scene. It is in the scene's audio folder.",
    "error": "Nothing was sent: the scene could not be read.",
    "unknown": "It ended without saying how. Look at the scene's sounds: some may be there.",
}
VOICE_EXIT = {0: "done", 1: "error", 2: "error", 3: "refused", 4: "failed", 5: "unregistered"}
VOICES_TIMEOUT_S = 600  # voices --go: the voices list page by page and the subscription, 120 s a request at most
Thread = threading.Thread  # the reader threads (a name of its own, so a test can make them fail to start)


class RunError(Exception):
    """A refusal: `code` is the HTTP status, `message` is safe to show, `lines` the tool's own words if any."""

    def __init__(self, code: int, message: str, lines: list[str] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.lines = list(lines or [])


def one_press(shown: bool, warns: list, took: float | None) -> bool:
    """Whether the press that asks for a picture on this PC also starts it, with no quote first: what it would make is what
    the page showed (pictures.mark), nothing stands against it (ComfyUI answers, its queue is empty, its canvas loses nothing) and
    no run on record says it takes longer than ONE_PRESS_S (took: seconds of the longest one like it, times how many are
    made; None: none yet)."""
    return shown and not warns and (took is None or took <= ONE_PRESS_S)


def job_folder(pdir: Path, L: fp.Ledger, jb: dict) -> Path:
    """jobs/<id>. It may not be there yet: it is made when the job's package is written. RunError(409): no prompt to run on, or a folder that leads out of the world."""
    jobs_dir = (pdir / "jobs").resolve()
    jdir = (jobs_dir / jb["id"]).resolve()
    if jdir.parent != jobs_dir or (jdir.exists() and not jdir.is_dir()):
        raise RunError(409, f"the folder of take {jb['id']} is not a folder of this world")
    if not jdir.exists():
        cur = fp.current(fp.slot("job", jb, "prompt"))
        if not cur:
            raise RunError(409, f"take {jb['id']} has no prompt yet: write it first")
        if not fp.abs_path(L, cur["path"]).is_file():
            raise RunError(409, f"the prompt of take {jb['id']} is gone: {cur['path']} is not there any more. Write a new version")
    return jdir


def utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha1(path: Path | None) -> str | None:
    try:
        return fp.file_sha1(path) if path is not None and path.is_file() else None
    except OSError:
        return None


digest = fp.digest


def cents(x) -> int | None:
    """A dollar figure as whole cents, or None unless it is a finite number with at most two decimals."""
    f = finite_num(x)
    if f is None or abs(f) > 1e7:
        return None
    c = f * 100
    return int(round(c)) if abs(c - round(c)) < 1e-6 else None


def gnum(x: float) -> str:
    return f"{x:g}"


def in_panel() -> bool:
    return any(k.upper() == PANEL for k in os.environ)


# argparse's own refusal (exit 2, like a runner's ledger error): "usage: ..." then "<prog>: error: ...". The desk built
# the command line, so this is the desk's bug, never the director's: it is logged and shown as a generic sentence.
USAGE_LINE = re.compile(r"(?m)^usage: ")
ARGPARSE_ERROR = re.compile(r"(?m)^\S+\.py(?: \S+)?: error: ")
TOOL_FAULT = "The desk could not start the tool; nothing was sent or started. The desk's log says why."


def writes_line(pdir: Path, text: str, limit: int = MAX_LINE) -> str | None:
    """A tool's "writes:" sentence whole: the tools end it on the next indented line when it names a command
    ("... registers each with" / "  fp audio ..."), so those lines are joined; a sentence too long for the page is cut
    at its last sentence end ("; " or ". ") before `limit`, never mid-sentence."""
    lines = Cleaner(pdir, limit=None).text(text)
    i = next((n for n, x in enumerate(lines) if x.startswith("writes: ")), None)
    if i is None:
        return None
    parts = [lines[i][len("writes: "):].strip()]
    for x in lines[i + 1:]:
        if not x.startswith("  ") or x.strip().startswith(("blocked: ", "expect: ")):
            break
        parts.append(x.strip())
    return shorten(" ".join(p for p in parts if p), limit)


def size_text(n) -> str | None:
    """A size for the director that never rounds to zero: bytes under 1 KB, whole KB under 1 MB, MB with one decimal
    above (decimal units, as the tools count them)."""
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        return None
    if n < 1000:
        return f"{n} byte{'' if n == 1 else 's'}"
    if n < 1_000_000:
        return f"{max(1, round(n / 1000))} KB" if n < 999_500 else "1.0 MB"
    return f"{n / 1e6:.1f} MB"


def shorten(out: str, limit: int = MAX_LINE) -> str:
    """At most `limit` characters, cut at a sentence end ("; " or ". "); a word cut only when there is none."""
    if len(out) <= limit:
        return out
    cut = max(out.rfind("; ", 0, limit), out.rfind(". ", 0, limit))
    return out[:cut + 1].rstrip(";").rstrip() if cut > 0 else out[:out.rfind(" ", 0, limit)].rstrip(",;") + " (cut for the page)"


DANGLING = re.compile(r"[;,]?\s*registers (it|each) with$")  # the tools' line before the command they name


def writes_fields(pdir: Path, text: str, kind: str) -> dict:
    """{writes, writes_detail}: `writes` is a plain sentence with no command in it (what is written, where, and that
    it is registered in the project as a `kind`); `writes_detail` is the whole joined text, the command included."""
    detail = writes_line(pdir, text)
    if detail is None:
        return {"writes": None, "writes_detail": None}
    lines = Cleaner(pdir, limit=None).text(text)
    first = next(x for x in lines if x.startswith("writes: "))[len("writes: "):].strip()
    hit = DANGLING.search(first)
    if hit:  # "..., registers each with" + "  fp audio ...": the sentence before the command, finished in words
        plain = f"{first[:hit.start()]} and registers {hit.group(1)} in the project as a {kind}"
    elif first == detail:  # one line and no command: it is the plain sentence already
        plain = detail
    else:  # a shape not known here: the detail's first sentence
        end = min((i for i in (detail.find(". "), detail.find("; ")) if i > 0), default=len(detail))
        plain = detail[:end].rstrip(".;")
    return {"writes": shorten(plain), "writes_detail": detail}


def usage_error(code: int | None, text: str) -> bool:
    return code in (2, None) and bool(USAGE_LINE.search(text)) and bool(ARGPARSE_ERROR.search(text))


# --------------------------------------------------------------------------- is a process alive
if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _k32.GetExitCodeProcess.restype = wintypes.BOOL
    _k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    _k32.GetProcessTimes.restype = wintypes.BOOL
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.CloseHandle.restype = wintypes.BOOL


def _probe(pid: int) -> tuple[str, int | None]:
    """("alive" | "dead" | "unknown", creation time or None). Never signals the process: on Windows os.kill with any
    signal but the two console events terminates it."""
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return "dead", None
        except PermissionError:
            return "alive", None
        except OSError:
            return "unknown", None
        return "alive", None
    h = _k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ("unknown" if ctypes.get_last_error() == 5 else "dead"), None
    try:
        code = wintypes.DWORD()
        times = [wintypes.FILETIME() for _ in range(4)]
        ok = _k32.GetExitCodeProcess(h, ctypes.byref(code))
        created = None
        if _k32.GetProcessTimes(h, *(ctypes.byref(t) for t in times)):
            created = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
        return ("alive" if ok and code.value == 259 else "dead"), created  # 259 = STILL_ACTIVE
    finally:
        _k32.CloseHandle(h)


def proc_created(pid: int) -> int | None:
    return _probe(pid)[1]


END_S = 30.0  # how long the system's own ending of a process is waited for


def end_tree(pid: int) -> None:
    """End a tool process and what it started."""
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=END_S)
        except subprocess.TimeoutExpired:
            print(f"desk: taskkill did not end process {pid} within {END_S:g} s", file=sys.stderr)
    else:
        try:
            if os.getpgid(pid) == pid:  # every tool is started as the head of its own group: any other process is not one of ours
                os.killpg(pid, 9)
        except OSError:
            pass


def proc_alive(pid, created) -> bool:
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    state, now_created = _probe(pid)
    if state == "dead":
        return False
    if isinstance(created, int) and now_created is not None and now_created != created:
        return False  # the pid was reused by another process
    return True  # alive, or not ours to query: count it as going rather than risk a second spend


# --------------------------------------------------------------------------- output lines
# A tool line that carries a provider's own reply: the runner prints up to 300 characters of the body after "HTTP <code>"
# on a failed upload or request (the voice tool prints "(HTTP 500)" and no body: that stays). The page gets one plain
# sentence; the line goes to the desk's log in full.
PROVIDER_REPLY = re.compile(r"HTTP \d{3}[ :]+[^\s);,]|returned no voice_id: |node error: |exception_message")
# After such a line every further line is the body's continuation unless it has one of these known shapes.
AFTER_REPLY_OK = re.compile(r"^\s*(ledger: |desk: |refused: |resum(e|ing) |done in )")
UPLOAD_REFUSED = "the provider refused the upload; the desk's log has its reply"
REQUEST_REFUSED = "the provider refused the request; the desk's log has its reply"
# the runner's own words before the reply say when that is not what is known
REQUEST_UNSURE = ("the provider gave no clear answer: the request may still be queued and charged. Look at its own page before "
                  "running this again; the desk's log has its reply")
FETCH_REFUSED = "the provider did not say how the video is going: it may still be running, and it can be fetched later"


CANVAS_MARK = "what ComfyUI holds"
NOTICES_MARK = "the list of what is missing"  # in a local render's mark: a new notice is seen before the start
LOOKED_AT = (CANVAS_MARK, NOTICES_MARK)  # of a local mark: what a render meets, not what it is made from
SINCE_CHECK = "the take changed after the check: prepare again"
MOVED = "This changed while you looked at it: nothing was queued. Look, then queue it again"
# a command line in a tool's words: in brackets, or from where it begins to the end of the line or the bracket. It names
# the world after its verb (or `<p>`), which the director's own "fp take notes for music" does not
COMMAND = r"(?:fp init\b|fp (?:art|adopt|affected|audio|background|bible|cast|continuity|cost|film|flag|gate|job|learn|line|location|lock|" \
          r"next|note|package|plan|project|ready|ref|revert|review|scene|sends|shot|shots|status|take) " \
          r"(?:<p>|\.\.\.|\"[^\"\n]*\"|WORLD)(?![\w.-])|pipelines/\S+\.py|seedance_http)"


def without_commands(text: str, world: str | None = None) -> str:
    """A tool's words as a page shows them: what is missing or refused, without the command that a terminal would take.
    `world`: the one the words are about (None: any name counts as one)."""
    command = COMMAND.replace("WORLD", rf"(?:[^\s()]*[\\/])?{re.escape(world)}" if world else r"[^\s()]+")
    if not re.search(command, text):
        return text
    text = re.sub(rf"\s*\((?:{command})(?:[^()]|\([^()]*\))*\)", "", text)
    return re.sub(rf"\s*(?:->|[:;,.])?\s*(?:\b(?:then|or|run|with|use|by hand:)\s+)*`?{command}[^()\n]*(?=\)|$)", "",
                  text, flags=re.M).strip()


class Cleaner:
    """Feeds output lines through: a Python traceback block becomes one plain line; a line carrying a provider's reply
    (and what follows it, until a known line) becomes one plain sentence, logged in full; paths inside the project
    become project-relative; each line is cut to MAX_LINE characters."""

    def __init__(self, pdir: Path, limit: int | None = MAX_LINE):
        self.limit = limit  # None: whole lines, for a field the desk shortens itself at a sentence end
        self.in_tb = False
        self.in_reply = False
        self.subs: list[tuple[re.Pattern, str]] = []
        for base, bare in ((pdir, pdir.name), (ROOT, "")):
            forms = set()
            for p in (base, base.resolve()):
                forms |= {str(p), fp.posix(p)}
            for form in sorted(forms, key=len, reverse=True):
                self.subs.append((re.compile(re.escape(form) + r"[\\/]", re.I), ""))
                self.subs.append((re.compile(re.escape(form), re.I), bare))

    def feed(self, line: str) -> list[str]:
        line = line.rstrip("\r\n")
        if "\r" in line:  # a progress line rewritten in place: keep what the terminal would show last
            line = line.rsplit("\r", 1)[-1] or line.replace("\r", "")
        if self.in_tb:
            if line[:1] in (" ", "\t") or not line.strip():
                return []
            self.in_tb = False  # the exception's own line closes the block
            return []
        if line.lstrip().startswith("Traceback (most recent call last)"):
            self.in_tb = True
            return [TOOL_FAILED]
        billed = ["nothing billed"] if line.rstrip().endswith("(nothing billed)") else []
        if PROVIDER_REPLY.search(line):
            log.warning("a provider's reply, kept off the page: %s", line)
            self.in_reply = True
            head = PROVIDER_REPLY.split(line, 1)[0].lower()
            return [UPLOAD_REFUSED if "upload" in head else REQUEST_UNSURE if "outcome unknown" in head else
                    FETCH_REFUSED if head.startswith("poll stopped") else REQUEST_REFUSED, *billed]
        if self.in_reply:
            if not AFTER_REPLY_OK.match(line):
                if line.strip():
                    log.warning("a provider's reply, kept off the page: %s", line)
                return billed
            self.in_reply = False
        for pat, rep in self.subs:
            line = pat.sub(rep, line)
        return [line[:self.limit] if self.limit else line]

    def text(self, text: str) -> list[str]:
        out: list[str] = []
        for line in (text or "").splitlines():
            out.extend(self.feed(line))
        return out[-MAX_LINES:]


# --------------------------------------------------------------------------- the marker
def marker_path(pdir: Path) -> Path:
    """The render slot's marker: a paid take or a local render (one at a time across every project)."""
    return pdir / "takes" / "runs" / MARKER


def review_marker_path(pdir: Path) -> Path:
    """The review slot's marker: one Gemini review at a time in this project."""
    return pdir / "takes" / "runs" / REVIEW_MARKER


def stop_path(pdir: Path, m: dict) -> Path:
    """The file whose appearance stops a still or a local render: beside its log, named as it."""
    return pdir / "takes" / "runs" / f"{m['log'].removesuffix('.log')}.stop"


def slot_path(pdir: Path, kind: str) -> Path:
    """The marker of a tool run's slot: local -> going.json (the render slot), review.json, voice.json."""
    return pdir / "takes" / "runs" / KINDS[kind]["marker"]


def _int(x, lo: int = 0) -> bool:
    return isinstance(x, int) and not isinstance(x, bool) and x >= lo


def marker_problem(m) -> str | None:
    """Why a marker that was read cannot be used, or None. Every field the desk reads is checked here."""
    if not isinstance(m, dict):
        return "it is not a JSON object"
    if m.get("phase") in KINDS:  # a local render (the render slot), a Gemini review or a voice run (their own slots)
        ph = m["phase"]
        checks = [
            ("run_id", isinstance(m.get("run_id"), str) and NAME_RE.fullmatch(m["run_id"])),
            ("project", isinstance(m.get("project"), str)),
            ("job", isinstance(m.get("job"), str) and NAME_RE.fullmatch(m["job"]) if ph == "local"
             else m.get("job") is None),
            ("key", isinstance(m.get("key"), str) and KEY_RE.fullmatch(m["key"]) if ph in ("review", "still")
             else m.get("key") is None),
            ("brief", m.get("brief") in (None, *BRIEF_KINDS)),
            ("scene", isinstance(m.get("scene"), str) and NAME_RE.fullmatch(m["scene"]) if ph == "voice"
             else m.get("scene") is None),
            ("runner", isinstance(m.get("runner"), str)),
            ("pid", m.get("pid") is None or _int(m.get("pid"), 1)),
            ("created", m.get("created") is None or _int(m.get("created"))),
            ("log", isinstance(m.get("log"), str) and LOG_NAME.fullmatch(m["log"])),
            ("started", isinstance(m.get("started"), str) and len(m["started"]) <= 40),
            ("n", m.get("n") is None or _int(m["n"], 1)),
            ("queued", m.get("queued") in (None, True)),
        ]
        bad = [name for name, ok in checks if not ok]
        return f"its field {bad[0]} is not valid" if bad else None
    checks = [
        ("run_id", isinstance(m.get("run_id"), str) and NAME_RE.fullmatch(m["run_id"])),
        ("project", isinstance(m.get("project"), str)),
        ("job", isinstance(m.get("job"), str) and NAME_RE.fullmatch(m["job"])),
        ("phase", m.get("phase") in ("paid", "resume")),
        ("take", m.get("take") is None or _int(m.get("take"), 1)),
        ("file_n", _int(m.get("file_n"), 1)),
        ("usd", m.get("usd") is None or (finite_num(m.get("usd")) is not None and m["usd"] >= 0)),
        ("label", m.get("label") is None or m.get("label") in LABELS),
        ("changed", m.get("changed") is None or (isinstance(m.get("changed"), str) and len(m["changed"]) <= 300
                                                  and not re.search(r"[\x00-\x1f\x7f]", m["changed"]))),
        ("runner", isinstance(m.get("runner"), str)),
        ("route", m.get("route") is None or isinstance(m.get("route"), str)),
        ("seconds", finite_num(m.get("seconds")) is not None and m["seconds"] > 0),
        ("res", isinstance(m.get("res"), str) and NAME_RE.fullmatch(m["res"])),
        ("guide", finite_num(m.get("guide")) is not None and m["guide"] >= 0),
        ("before", isinstance(m.get("before"), list) and all(_int(x) for x in m["before"])),
        ("pid", m.get("pid") is None or _int(m.get("pid"), 1)),
        ("created", m.get("created") is None or _int(m.get("created"))),
        ("log", isinstance(m.get("log"), str) and LOG_NAME.fullmatch(m["log"])),
        ("started", isinstance(m.get("started"), str) and len(m["started"]) <= 40),
        ("queued", m.get("queued") in (None, True)),
    ]
    bad = [name for name, ok in checks if not ok]
    return f"its field {bad[0]} is not valid" if bad else None


def read_marker(path: Path) -> dict | None:
    """The marker; None when there is none; {"_unreadable": True} when it is there but cannot be read now (a scanner
    holding it open: a run is going for as long as that lasts); {"_bad": why, "_raw": the parsed object or None} when
    it was read and is not JSON or not a valid marker."""
    try:
        st = path.stat()
    except FileNotFoundError:
        return None
    except OSError:
        return {"_unreadable": True, "_age": 0.0}
    age = time.time() - st.st_mtime
    try:
        raw = fp._retry(lambda: path.read_bytes(), 0.5)
    except FileNotFoundError:
        return None
    except OSError:
        return {"_unreadable": True, "_age": age}
    try:
        m = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {"_bad": "it is not JSON", "_raw": None, "_age": age}
    why = marker_problem(m)
    if why:
        return {"_bad": why, "_raw": m if isinstance(m, dict) else None, "_age": age}
    m["_age"] = age
    return m


def usable(m: dict | None) -> bool:
    return bool(m) and not m.get("_bad") and not m.get("_unreadable")


def tool_end_local(lines: list[str]) -> tuple[str, str | None]:
    """h3_run.py's end state and its own final line, read from its output (for a run whose exit code is unknown)."""
    for i in range(len(lines) - 1, -1, -1):  # from the end: the first decisive line wins
        x = lines[i]
        if x.startswith(("version: ", "take: ")):
            reg = next((y for y in lines[i + 1:] if "registered (pending)" in y), None)
            return ("done", reg) if reg else ("unregistered", x)
        for prefix, state in (("refused:", "refused"), ("rendered but not registered", "unregistered"),
                              ("stopped:", "stopped"), ("failed:", "failed"), ("error:", "error")):
            if x.startswith(prefix):
                return state, x
    return "unknown", None


def tool_end_list(lines: list[str]) -> tuple[str, str | None]:
    """The same of wanted_run.py: only the list's own end line ends it, never that of one of its pictures."""
    x = next((x for x in reversed(lines) if x.startswith(LIST_END)), None)
    if x:
        return "failed" if x.startswith(f"{LIST_END}no ") else "stopped" if "you stopped the rest" in x else "done", None
    return ("unknown", None) if any(x.startswith("making: ") for x in lines) else tool_end_still(lines)


def tool_end_still(lines: list[str]) -> tuple[str, str | None]:
    """still_run.py's end state and its own final line, read from its output."""
    for i in range(len(lines) - 1, -1, -1):
        x = lines[i]
        if x.startswith("end: "):  # pictures to choose from: how many there are
            return ("failed" if re.match(r"end: (?:0 of|no) ", x) else "done"), x
        if x.startswith("picture: "):
            said = next((y for y in lines[i + 1:] if y.startswith("ledger: ")), None)
            return ("done" if said and "registered (draft)" in said else "unregistered"), said or x
        for prefix, state in (("refused:", "refused"), ("stopped:", "stopped"), ("failed:", "failed"), ("error:", "error")):
            if x.startswith(prefix):
                return state, x
    return "unknown", None


def tool_end_review(lines: list[str]) -> tuple[str, str | None]:
    """review_run.py's end state and its own final line, read from its output."""
    for x in reversed(lines):  # from the end: the first decisive line wins
        if x.startswith("credits: "):
            return "credits", x
        if x.startswith("report: "):
            return "done", lines[-1]
        if x.startswith("refused:"):
            return "refused", x
        if x.startswith("failed:"):
            for state, start in (("signin", "the agy tool has no sign-in"), ("quota", "the plan's quota is used up"),
                                 ("turned", "Gemini turned the review away")):  # its start: the tool's own words come after it
                if x.startswith(f"failed: {start}"):
                    return state, x
            return "failed", x
        if x.startswith("not registered:"):
            return "unregistered", x
        if x.startswith("error:"):
            return "error", x
    return "unknown", None


def tool_end_voice(lines: list[str]) -> tuple[str, str | None]:
    """voice_run.py's end state and its own final line, read from its output."""
    for x in reversed(lines):
        for prefix, state in (("done:", "done"), ("nothing to speak", "done"), ("made but not registered", "unregistered"),
                              ("failed:", "failed"), ("refused:", "refused"), ("error:", "error")):
            if x.startswith(prefix):
                return state, x
    return "unknown", None


# Per kind of tool run: its slot's marker and finish lock, its exit meanings, how its output ends, how long a pid-less
# marker with a recent log stays busy.
KINDS = {
    "local": {"marker": MARKER, "lock": FINISH_LOCK, "end": LOCAL_END, "exits": LOCAL_EXIT, "parse": tool_end_local,
              "max_s": LOCAL_MAX_S},
    "still": {"marker": MARKER, "lock": FINISH_LOCK, "end": STILL_END, "exits": STILL_EXIT, "parse": tool_end_still,
              "max_s": LOCAL_MAX_S},
    "review": {"marker": REVIEW_MARKER, "lock": REVIEW_LOCK, "end": REVIEW_END, "exits": REVIEW_EXIT,
               "parse": tool_end_review, "max_s": REVIEW_MAX_S},
    "voice": {"marker": VOICE_MARKER, "lock": VOICE_LOCK, "end": VOICE_END, "exits": VOICE_EXIT,
              "parse": tool_end_voice, "max_s": VOICE_MAX_S},
}


def part_size(pixels: str, frames, steps) -> str:
    """One part of a chained take in words, the size its time is kept under."""
    return f"one part of a chain, {pixels}, {frames} frames, {steps} steps"


def write_marker(path: Path, data: dict, exclusive: bool) -> None:
    body = json.dumps({k: v for k, v in data.items() if not k.startswith("_")}, indent=2).encode("utf-8")
    if exclusive:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666)  # FileExistsError: a run is going
        try:
            os.write(fd, body)
        finally:
            os.close(fd)
        return
    files_.swap_in(path, body)


def remove_marker(path: Path) -> None:
    try:
        fp._retry(lambda: path.unlink(), 5.0)
    except FileNotFoundError:
        pass


# --------------------------------------------------------------------------- what the director typed, kept
# A paid run that ends without its take keeps the take-log values here until the take is fetched or registered. It is
# only ever read by its own name; it never marks a run going or a job unfinished.
KEPT_KIND = "film-desk-kept-take"
NOT_KEPT = "desk: no take log entry: the label and change of this version were not kept"


def kept_path(pdir: Path, job: str, file_n: int) -> Path:
    return pdir / "takes" / "runs" / f"kept_{job}_take{file_n}.json"


def write_kept(pdir: Path, m: dict, request_id: str | None) -> None:
    rec = {"kind": KEPT_KIND, "job": m["job"], "file_n": m["file_n"], "request_id": request_id,
           "label": m.get("label"), "changed": m.get("changed"), "seconds": m["seconds"], "res": m["res"],
           "guide": m["guide"], "route": m.get("route"), "kept": utc()}
    files_.swap_in(kept_path(pdir, m["job"], m["file_n"]), json.dumps(rec, indent=2).encode("utf-8"))


def read_kept(pdir: Path, job: str, file_n: int, request_id: str | None) -> dict | None:
    """The kept values of this take, or None when there are none or they cannot be trusted."""
    try:
        rec = json.loads(kept_path(pdir, job, file_n).read_bytes().decode("utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        log.exception("the kept take values of %s %s take %s do not read", pdir.name, job, file_n)
        return None
    ok = (isinstance(rec, dict) and rec.get("kind") == KEPT_KIND and rec.get("job") == job
          and rec.get("file_n") == file_n and not isinstance(rec.get("file_n"), bool)
          and (rec.get("request_id") is None or rec.get("request_id") == request_id)
          and rec.get("label") in LABELS
          and (rec.get("changed") is None or (isinstance(rec.get("changed"), str) and len(rec["changed"]) <= 300
                                               and not re.search(r"[\x00-\x1f\x7f]", rec["changed"])))
          and rec.get("route") in ROUTES
          and finite_num(rec.get("seconds")) is not None and rec["seconds"] > 0
          and finite_num(rec.get("guide")) is not None and rec["guide"] >= 0
          and isinstance(rec.get("res"), str) and NAME_RE.fullmatch(rec["res"]))
    if not ok:
        log.error("the kept take values of %s %s take %s are not valid; not used", pdir.name, job, file_n)
        return None
    return rec


class RunManager:
    def __init__(self, projects_root: Path, runner_cmd: list[str] | None, tools_dir: Path, python: str = sys.executable,
                 lock_for=None, quote_ttl_s: int = 300, h3_render: str | None = None,
                 comfy: str | None = None, comfy_output: str | None = None, reviewer_tool: str | None = None, voice_api: str | None = None,
                 voice_key_file: str | None = None, voices_file: str | None = None,
                 picture_runner: str | None = None):
        self.root = Path(projects_root).resolve()
        # Passed through to h3_run.py / review_run.py / voice_run.py when given; otherwise their own defaults and env.
        self.h3_render, self.comfy, self.reviewer_tool = h3_render, comfy, reviewer_tool
        self.picture_runner = picture_runner  # a stand-in for picture_send.py, which sends a wanted picture to a provider
        self.comfy_output = comfy_output  # where ComfyUI saves; None: the output of its own folder (comfy_hand.py)
        self.voice_api, self.voice_key_file, self.voices_file = voice_api, voice_key_file, voices_file
        self._local_quotes: dict[str, dict] = {}
        self._review_quotes: dict[str, dict] = {}
        self._voice_quotes: dict[str, dict] = {}
        self._still_quotes: dict[str, dict] = {}
        self._voices_lock = threading.Lock()  # one voices refresh at a time
        self._tool_runs: dict[str, dict[str, dict]] = {k: {} for k in KINDS}  # kind -> project -> current or last run
        self._local_runs, self._review_runs = self._tool_runs["local"], self._tool_runs["review"]
        self.runner_cmd = [str(x) for x in runner_cmd] if runner_cmd else None
        self.tools_dir = Path(tools_dir).resolve()
        self.python = python
        self.quote_ttl_s = quote_ttl_s
        self._own_locks: dict[str, threading.Lock] = {}
        self._lock_for = lock_for or self._own_lock
        self._guard = threading.Lock()  # short: the dicts below and a run's fields
        self._op = threading.RLock()  # serializes reconciling, reserving and spawning in this process
        self._quotes: dict[str, dict] = {}
        self._runs: dict[str, dict] = {}  # project -> its current or last RUN seen by this manager
        self._watching: set[str] = set()  # run ids this manager is reading (or reserving) now
        self._threads: list[threading.Thread] = []
        self._stop = threading.Event()
        self.on_start = self.on_end = None  # told of every run that starts and ends (the desk's run queue)
        self.on_free = None  # told once the place of a run that ended is free: on_end comes before that
        self.runner = self._runner_kind()
        self.arrivals = arrival_runs.Arrivals(self, sys.modules[__name__])  # looks and sends nothing until its watch() is started

    def _runner_kind(self) -> str:
        if not self.runner_cmd:
            return "none"
        scripts = [x for x in self.runner_cmd if x.lower().endswith(".py")]
        try:
            if scripts and os.path.samefile(scripts[-1], FAKE):
                return "test"
        except OSError:
            pass
        return "live"  # anything that is not this workspace's own fake is treated as spending

    def _own_lock(self, project: str) -> threading.Lock:
        with self._guard:
            return self._own_locks.setdefault(project, threading.Lock())

    # ------------------------------------------------------------------ public
    def busy(self, project: str | None = None) -> bool:
        try:
            self._reconcile()
        except Exception:
            log.exception("reconciling the runs failed")
        return any(project is None or pdir.name == project for pdir, _ in self._present())

    def making_still(self, project: str) -> bool:
        """Whether what is going in this project is a picture for its library, not a take."""
        return any(pdir.name == project and usable(m) and m.get("phase") == "still" for pdir, m in self._present())

    def shutdown(self) -> None:
        """Stops the reader threads. Never touches a runner process: it finishes on its own, and the next desk to look
        finishes its take."""
        self._stop.set()
        for t in list(self._threads):
            t.join(timeout=2)
        self.arrivals.close()

    def status(self, project: str) -> dict:
        pdir = self._pdir(project)
        try:
            self._reconcile()
        except Exception:
            log.exception("reconciling the runs failed")
        try:
            unfinished, open_ = self._unfinished(pdir), self._unanswered(pdir)
        except RunError:
            unfinished = open_ = []
        except Exception:
            log.exception("unfinished requests of %s could not be read", pdir.name)
            unfinished = open_ = []
        open_ = [{**u, "request_id": self._seen_id(pdir, u)} for u in open_]
        present = self._present()
        busy = None
        if present:
            other, m = present[0]
            busy = {"project": other.name, "job": self._going(m) or "?"}
        slot = dict(busy, kind=m["phase"] if m.get("phase") in ("local", "still") else "paid") if busy else None
        rm = read_marker(review_marker_path(pdir))
        review_busy = None
        if rm is not None:
            review_busy = {"key": rm.get("key") if usable(rm) else "?"}
        vm = read_marker(slot_path(pdir, "voice"))
        voice_busy = None
        if vm is not None:
            voice_busy = {"scene": vm.get("scene") if usable(vm) else "?"}
        with self._guard:
            run = self._snapshot(self._runs.get(pdir.name))
            local = self._snapshot(self._local_runs.get(pdir.name))
            review = self._snapshot(self._review_runs.get(pdir.name))
            voice = self._snapshot(self._tool_runs["voice"].get(pdir.name))
            still = self._snapshot(self._tool_runs["still"].get(pdir.name))
            going = self._tool_runs["still"].get(pdir.name)
        if still and going["_m"].get("n"):
            still.update(n=going["_m"]["n"], made=self._made(going["_log"]))
        if still and going["_m"].get("paid"):
            still["paid"] = True
        if still and going["_m"].get("away"):
            still["away"] = True
        fetch = {"fetch_time": self.time_said("fetch", FETCHED)} if unfinished else {}
        return {"runner": self.runner, "run": run, "busy": busy, "unfinished": unfinished, "unanswered": open_, **fetch,
                "local": {"run": local, "busy": slot},
                "review": {"run": review, "busy": review_busy, "arrivals": self.arrivals.said(pdir.name)},
                "voice": {"run": voice, "busy": voice_busy}, "still": {"run": still, "busy": slot}}

    @staticmethod
    def _made(path: Path) -> int:
        try:
            return sum(x.startswith(b"took: ") for x in path.read_bytes().splitlines())
        except OSError:
            return 0

    def health(self) -> dict:
        """{local: live|test, reviewer: live|test|none, voice: live|test|none} for GET /api/health."""
        return {"local": self.local_kind(), "reviewer": self.reviewer_kind(), "voice": self.voice_kind()}

    def _voice_key_path(self) -> Path:
        return Path(self.voice_key_file or os.environ.get("FILM_ELEVENLABS_KEY_FILE")
                    or ROOT / "pipelines" / "film" / "tools" / "elevenlabs_key.txt")

    def _voices_path(self) -> Path:
        return Path(self.voices_file or os.environ.get("FILM_ELEVENLABS_VOICES")
                    or ROOT / "pipelines" / "film" / "tools" / "elevenlabs_voices.json")

    def voice_kind(self) -> str:
        """none: the key file is not there (an existence check: the file is never opened here); test: a voice_api
        override on a loopback address; live: anything else (the provider itself)."""
        if not self._voice_key_path().is_file():
            return "none"
        if self.voice_api:
            host = urllib.parse.urlsplit(self.voice_api).hostname or ""
            try:
                loop = host == "localhost" or ipaddress.ip_address(host).is_loopback
            except ValueError:
                loop = False
            if loop:
                return "test"
        return "live"

    def local_kind(self) -> str:
        """test only when a renderer is given that is not the platform's own, and the ComfyUI address is given and not port 8000;
        anything else may render on the real ComfyUI: live."""
        if not (self.h3_render and self.comfy):
            return "live"
        p = Path(self.h3_render) if Path(self.h3_render).is_absolute() else ROOT / self.h3_render
        try:
            if not p.is_file() or os.path.samefile(p, ROOT / "scripts/film_production/h3_render.py"):
                return "live"
        except OSError:
            pass
        return self.still_kind()

    def still_kind(self) -> str:
        """test only when a ComfyUI address is given and it is not port 8000; anything else may be the real one: live."""
        port = re.search(r":(\d+)(?:/|$)", (self.comfy or "").split("//", 1)[-1])
        return "live" if port is None or port.group(1) == "8000" else "test"

    def sent_kind(self) -> str:
        """Of a picture that a provider makes for money. test: a stand-in was given; none: this desk makes no paid takes either."""
        return "test" if self.picture_runner else self.runner if self.runner == "live" else "none"

    def reviewer_kind(self) -> str:
        """none: review_run.py finds no tool (its own find_tool, the same rule its --go uses); test: the tool is a .py
        stand-in (the real agy is an executable); live: anything else."""
        try:
            import importlib
            found = importlib.import_module("review_run").find_tool(self.reviewer_tool or os.environ.get(
                "FILM_REVIEW_TOOL"))
        except Exception:
            log.exception("the reviewer tool could not be looked up")
            return "none"
        if not found:
            return "none"
        return "test" if str(found).lower().endswith(".py") else "live"

    def prepare(self, project: str, job: str, mark=None, queued: bool = False) -> dict:
        """queued: the desk's queue asks (start). mark, on every prepare: what the page shows of the run (shown_mark). When it is not that any more, a paid take's
        check does not begin (it would upload), and the others' answers name it in `changed`."""
        try:
            return self._prepare(project, job, mark, queued)
        except RunError:
            raise
        except Exception:
            log.exception("prepare %s %s failed", project, job)
            raise RunError(500, "the video could not be prepared")

    def start(self, project: str, quote: str, confirm_usd, label: str, changed: str | None, queued: bool = False) -> dict:
        """queued: the desk's queue presses, for the director who queued it (run_queue.Runner); it is on record so."""
        try:
            return self._start(project, quote, confirm_usd, label, changed, queued)
        except RunError:
            raise
        except Exception:
            log.exception("start %s failed", project)
            raise RunError(500, START_FAILED)

    def resume(self, project: str, job: str, request_id: str, take: int | None = None) -> dict:
        """take: the request of this take got no answer, and the director found `request_id` on the provider's page."""
        try:
            return self._resume(project, job, request_id, take)
        except RunError:
            raise
        except Exception:
            log.exception("resume %s %s failed", project, job)
            raise RunError(500, START_FAILED)

    def not_made(self, project: str, job: str, take: int) -> dict:
        try:
            return self._not_made(project, job, take)
        except RunError:
            raise
        except Exception:
            log.exception("closing the request of %s %s take %s failed", project, job, take)
            raise RunError(500, "that could not be saved")

    def local_prepare(self, project: str, job, mark=None, part=None, seed=None, queued: bool = False) -> dict:
        """part: only this part of a chained take is made again, with `seed`, or a random one."""
        try:
            return self._local_prepare(project, job, mark, part, seed, queued)
        except RunError:
            raise
        except Exception:
            log.exception("local prepare %s %s failed", project, job)
            raise RunError(500, "the render could not be prepared")

    def local_start(self, project: str, quote, confirm, queued: bool = False) -> dict:
        try:
            return self._local_start(project, quote, confirm, queued)
        except RunError:
            raise
        except Exception:
            log.exception("local start %s failed", project)
            raise RunError(500, START_FAILED)

    def still_prepare(self, project: str, entry, mark=None, n=None, like=None, film=None) -> dict:
        try:
            return self._still_prepare(project, entry, mark, n, like, film)
        except RunError:
            raise
        except Exception:
            log.exception("still prepare %s %s failed", project, entry)
            raise RunError(500, "the picture could not be prepared")

    def still_start(self, project: str, quote, confirm, shot=None) -> dict:
        try:
            return self._still_start(project, quote, confirm, shot)
        except RunError:
            raise
        except Exception:
            log.exception("still start %s failed", project)
            raise RunError(500, START_FAILED)

    def review_prepare(self, project: str, key, file=None, brief="review") -> dict:
        try:
            return self._review_prepare(project, key, file, brief)
        except RunError:
            raise
        except Exception:
            log.exception("review prepare %s %s failed", project, key)
            raise RunError(500, "the review could not be prepared")

    def review_cancel(self, project: str, quote) -> dict:
        """The director closed a list without sending it: its place is free, so reviews on arrival go on."""
        with self._guard:
            q = self._review_quotes.get(project)
            if q is not None and q["id"] == quote:
                del self._review_quotes[project]
        return {"ok": True}

    def review_stop(self, project: str) -> dict:
        try:
            return self._review_stop(project)
        except RunError:
            raise
        except Exception:
            log.exception("review stop %s failed", project)
            raise RunError(500, "the review could not be stopped")

    def voice_prepare(self, project: str, scene, lines=None, mark=None) -> dict:
        try:
            return self._voice_prepare(project, scene, lines, mark)
        except RunError:
            raise
        except Exception:
            log.exception("voice prepare %s %s failed", project, scene)
            raise RunError(500, "the voice run could not be prepared")

    def voice_start(self, project: str, quote, confirm_chars) -> dict:
        try:
            return self._voice_start(project, quote, confirm_chars)
        except RunError:
            raise
        except Exception:
            log.exception("voice start %s failed", project)
            raise RunError(500, START_FAILED)

    def voices_refresh(self) -> dict:
        try:
            return self._voices_refresh()
        except RunError:
            raise
        except Exception:
            log.exception("the voices refresh failed")
            raise RunError(500, "the voices could not be fetched")

    def review_start(self, project: str, quote) -> dict:
        try:
            return self._review_start(project, quote)
        except RunError:
            raise
        except Exception:
            log.exception("review start %s failed", project)
            raise RunError(500, START_FAILED)

    # ------------------------------------------------------------------ the run queue: what it reads, what it is told
    def estimate(self, project: str, job: str, L: fp.Ledger) -> dict:
        """What a run of this job is, costs and took before, read offline: {kind, route, grade, usd, usd_source, time,
        cannot}. No quote and no send facts: the job's check says those. cannot: why it cannot run at all, or None."""
        pdir = self._pdir(project)
        jb = next((j for s in L.data["scenes"] for j in s.get("jobs", []) if j.get("id") == job), None)
        if jb is None:
            raise RunError(409, f"there is no take {job} in this project")
        v = self.run_view(pdir, L, jb)
        out = {"kind": v["kind"], "route": v["route"], "grade": fp.job_grade(jb), "usd": None, "usd_source": None,
               "time": None, "cannot": v["why_not"]}
        if v["why_not"]:
            return out
        if v["kind"] == "local":
            size = self._package_facts(self._local_dir(pdir, job, L))["size"]
            return {**out, "time": self.time_said("local", size, self.local_kind())}
        try:
            j = self._job(pdir, job, L)
            usd, source = takes.price_on_file(j["spec"])
            out.update(usd=usd, usd_source=source, time=self.time_said("paid", self._paid_size(j)))
            self._no_unfinished(j)
        except RunError as exc:
            out["cannot"] = exc.message
        return out

    def to_queue(self, project: str, job: str, shown: dict, ahead: float = 0) -> dict:
        """The director's go for a take that waits in the queue, read offline, nothing sent. shown: what his page said when he pressed: mark
        (what is sent), and of a paid take confirm_usd, notices and over (dollars past its film's budget with what is queued before it: ahead).
        It is refused when that does not hold any more. The answer is what the queue keeps: {mark, usd, shown (the notices), over, had (records)};
        usd None: a render here. RunError: why it cannot be queued."""
        try:
            return self._to_queue(project, job, shown, ahead)
        except RunError:
            raise
        except Exception:
            log.exception("queueing %s %s failed", project, job)
            raise RunError(500, "the take could not be queued")

    def _to_queue(self, project: str, job: str, shown: dict, ahead: float) -> dict:
        pdir = self._gate_tool(project, IN_PANEL)
        L = self._ledger(pdir)
        mark = shown.get("mark")
        if self.run_view(pdir, L, self._job_folder(pdir, job, L)["jb"])["kind"] != "paid":
            jdir = self._local_dir(pdir, job, L)
            if stuck := self._write_package(pdir, job):  # what is queued is the take as it stands, not as its files were written before
                raise RunError(409, stuck[0], stuck)
            g = self._job_gate(pdir, jdir)
            if not g["gate"]["ok"]:
                raise RunError(409, g["gate"]["line"])
            now = self._local_mark(pdir, jdir, g["sends"])
            if self.not_as_shown({k: v for k, v in mark.items() if k not in LOOKED_AT} if isinstance(mark, dict) else mark, now):
                raise RunError(409, MOVED)
            return {"usd": None, "mark": now, "shown": None, "over": None, "had": self.records(project, job)}
        self._gate(project)
        c, notices, over = cents(shown.get("confirm_usd")), shown.get("notices"), finite_num(shown.get("over"))
        if c is None or not isinstance(mark, dict) or not isinstance(notices, list) or len(notices) > 300 or over is None or over < 0 \
                or not all(isinstance(x, str) and len(x) <= 4000 for x in notices):
            raise RunError(400, "a paid take is queued with its amount confirmed: open it on Shoot")
        now = self.queue_facts(project, job)
        if not now["gate"]["ok"]:
            raise RunError(409, now["gate"]["line"])
        j = self._job(pdir, job)
        self._no_unfinished(j)
        if missing := self._no_key(j):
            raise RunError(409, missing[0])
        with self._guard:
            q = self._quotes.get(pdir.name)
            q = q if q and q["job"] == job and time.monotonic() < q["expires"] else {}
        usd = next((x for x in (q.get("usd"), now["usd"]) if x is not None and cents(x) == c), None)
        found = [*now["notices"], *now["lock_notices"], *(q["notices"] if q and q["usd"] == usd else [])]
        b = fp.film_budget(j["L"], job, (usd or 0) + ahead)
        if usd is None or self.not_as_shown(mark, now["mark"]) or any(x not in notices for x in found) \
                or cents(round((b and b["over"]) or 0, 2)) > cents(round(over, 2)):
            raise RunError(409, MOVED)
        code, lines = self._check(j, usd)
        if code != 0:
            raise RunError(409, "it does not fit in the budget of this take", lines)
        return {"usd": usd, "mark": now["mark"], "shown": notices, "over": round(over, 2), "had": self.records(project, job)}

    def queue_facts(self, project: str, job: str) -> dict:
        """check_facts of a paid take, its generated files written first where they are out of date."""
        f = self.check_facts(project, job)
        if f.get("write"):
            if stuck := self._write_package(self._pdir(project), job):
                raise RunError(409, stuck[0], stuck)
            f = self.check_facts(project, job)
        if "mark" not in f:
            raise RunError(409, f["gate"]["line"] or "the take's files could not be checked")
        return f

    # ---- what became of a take, by the records that a closed desk does not lose
    def _asked_of(self, project: str, job: str) -> tuple[list[int], list[store.PaidRequest]]:
        at = self._job_folder(self._pdir(project), job)
        return sorted(at["ledger_ns"]), [r for r in store.of_job(at["dir"], store.ledgered(at["L"].data, at["pdir"]))
                                         if r.state not in (store.NOTHING, store.OTHER)]

    @staticmethod
    def _word_of(r: store.PaidRequest) -> str:
        return str(r.asked.get("id") or r.id or "")

    def records(self, project: str, job: str) -> dict:
        """The versions the ledger holds of a take and the paid requests on file, to be compared later (since)."""
        ns, asked = self._asked_of(project, job)
        return {"versions": ns, "requests": {str(r.take): self._word_of(r) for r in asked}}

    def since(self, project: str, job: str, had: dict) -> str | None:
        """What the ledger and the paid requests hold of a take that they did not at `had`: "unread" (a record cannot be opened now),
        "no answer", "to fetch", "not made" or "video"; None: nothing. The runs that are going are told by their markers (going)."""
        ns, asked = self._asked_of(project, job)
        new = {r.state for r in asked if had["requests"].get(str(r.take)) != self._word_of(r)}
        if store.HELD in new:
            return "unread"
        if new & set(store.OPEN):
            return "no answer"
        if new & {store.ANSWERED, store.FAILED, store.FETCHED}:
            return "to fetch"
        if store.REGISTERED in new or any(n not in had["versions"] for n in ns):
            return "video"
        return "not made" if new else None

    def going(self) -> list[dict]:
        """Every run that is going, in every world: {kind, world, what, run, started, time, usd, take and file_n (a paid
        take's)}; kind None: its marker does not read now."""
        out = []
        for d in self._projects():
            for path in (marker_path(d), slot_path(d, "review"), slot_path(d, "voice")):
                m = read_marker(path)
                if m is None:
                    continue
                if not usable(m):
                    out.append({"kind": None if path.name == MARKER else path.stem, "world": d.name, "what": None,
                                "run": None, "started": None, "time": None, "usd": None, "take": None, "file_n": None})
                    continue
                size = {"paid": self._paid_size(m) if m["phase"] == "paid" else None, "resume": FETCHED}.get(
                    m["phase"], m.get("size"))
                kind = "fetch" if m["phase"] == "resume" else m["phase"]
                out.append({"kind": kind, "world": d.name, "what": m.get("job") or m.get("key") or m.get("scene"),
                            "run": m["run_id"], "started": m["started"],
                            "usd": finite_num(m.get("usd")) if m["phase"] == "paid" else None, "take": m.get("take"),
                            "file_n": m.get("file_n"),
                            "time": self.time_said(kind, size if isinstance(size, str) else None, m["runner"])})
        return out

    @staticmethod
    def _tell(hook, run: dict) -> None:
        """What a hook cannot do is logged: it never touches the run."""
        if hook is None:
            return
        try:
            hook(run)
        except Exception:
            log.exception("the run queue was not told of %s", run["id"])

    # ------------------------------------------------------------------ how long runs took
    def times(self) -> list[dict]:
        """Every kept time: every world's, and those of no world."""
        return run_times.read([*self._projects(), self.root / DESK_FOLDER])

    def time_said(self, kind: str, size: str | None, runner: str | None = None) -> str:
        """What past runs of this kind took, in every world of this desk (run_times.said), for the press ahead."""
        return run_times.said(self.times(), kind, runner or self.runner, size)

    @staticmethod
    def _paid_size(v: dict) -> str:
        """A paid take in words, from the job's facts or a run's marker: runs with the same words are compared."""
        guide = f", {gnum(float(v['guide']))} s of guide clip" if v.get("guide") else ""
        return f"{gnum(float(v['seconds']))} s at {v['res']}{guide}, {v.get('route')}"

    @staticmethod
    def _list_times(rows: list[str], kinds: dict) -> list[tuple]:
        """[(seconds, size, runner, item)] of a list's pictures: each `took` belongs to the `making` before it."""
        out, now = [], None
        for x in rows:
            if x.startswith("making: {"):
                now = json.loads(x[len("making: "):])
            elif now and (t := re.fullmatch(r"took: (\d{1,6}(?:\.\d+)?) s", x)):
                out.append((float(t[1]), now["size"], kinds[now["how"]], f"library:{now['id']}"))
                now = None
        return out

    def _keep_each(self, run: dict, took: list) -> None:
        """The time of each picture of a run that made several: the next press is told what one takes."""
        m = run["_m"]
        for i, s in enumerate(took, 1):
            if isinstance(s, tuple):
                run_times.add(run["_pdir"], "still", s[2], f"{m['run_id']}/{i}", s[1], s[0], s[3])
            elif isinstance(m.get("size"), str):
                run_times.add(run["_pdir"], "still", m["runner"], f"{m['run_id']}/{i}", m["size"], s, m.get("key"))

    def _keep_time(self, run: dict) -> None:
        """Keep how long a run took, when it gave its result and this desk watched it end: a run finished later from
        the files on disk has no end time to trust."""
        m, end = run["_m"], run.get("_ended_at")
        if end is None or run["state"] != "done":
            return
        try:
            began = datetime.fromisoformat(m["started"].replace("Z", "+00:00")).timestamp()
            size = {"paid": lambda: self._paid_size(m), "resume": lambda: FETCHED}.get(m["phase"], lambda: m.get("size"))()
            run_times.add(run["_pdir"], "fetch" if m["phase"] == "resume" else m["phase"], m["runner"], m["run_id"], size if isinstance(size, str) else None,
                          end - began, m.get("job") or m.get("key") or m.get("scene"))
        except Exception:
            log.exception("the time of run %s could not be kept", m["run_id"])

    # ------------------------------------------------------------------ lookups
    def _pdir(self, project) -> Path:
        if not isinstance(project, str) or not NAME_RE.fullmatch(project):
            raise RunError(404, "no such world")
        try:
            d = (self.root / project).resolve(strict=True)
        except OSError:
            raise RunError(404, "no such world")
        if d.parent != self.root or not d.is_dir() or not (d / fp.LEDGER).is_file():
            raise RunError(404, "no such world")
        return d

    def _projects(self) -> list[Path]:
        out = []
        try:
            for d in self.root.iterdir():
                if NAME_RE.fullmatch(d.name) and not d.is_symlink() and d.is_dir():
                    out.append(d)
        except OSError:
            log.exception("the projects folder could not be listed")
        return out

    def _present(self) -> list[tuple[Path, dict]]:
        """Every project's marker that is there now (a run going, being started or being finished)."""
        out = []
        for d in self._projects():
            m = read_marker(marker_path(d))
            if m is not None:
                out.append((d, m))
        return out

    def _ledger(self, pdir: Path) -> fp.Ledger:
        try:
            return fp.Ledger(str(pdir)).load()
        except (fp.LedgerError, fp.UserError, OSError):
            log.exception("ledger of %s could not be read", pdir.name)
            raise RunError(409, "the project's ledger could not be read")

    def run_view(self, pdir: Path, L: fp.Ledger, jb: dict) -> dict:
        """How a job runs, read offline with the checks the prepares refuse with (409), so the two never disagree:
        {kind: paid | local | own | None, route, why_not}. kind is the job's target's (targets.TARGETS), own: its takes are
        the director's files and nothing starts; route is the one
        job.json names for a paid run, the ledger's route for a local one; why_not is the prepare's refusal sentence.
        The send facts are not read here (they hash the sent files): check-facts and the prepare say them."""
        jid = jb.get("id")
        if targets.job_target(jb) == fp.OWN:
            return {"kind": "own", "route": None, "why_not": fp.ARCHIVED if jb.get("archived") else None}
        kind = targets.TARGETS.get(targets.job_target(jb) or "", {}).get("kind")
        if kind not in ("paid", "local"):
            return {"kind": None, "route": None, "why_not": f"take {jid} names no target the desk runs"}
        if jb.get("archived"):
            return {"kind": kind, "route": None, "why_not": fp.ARCHIVED}
        try:
            written = targets.read_job_json(L, jb) if kind == "paid" else None
            if kind == "paid" and (written is None or not targets.by_hand(written)  # none yet, or that of the model it had before
                                   and written.get("route") not in targets.RUN_ROUTES[targets.job_target(jb)]):
                if outside := fp.outside_prompt(L, jb):
                    raise RunError(409, outside)
                route = jb.get("route")  # the desk writes it when the job is opened (check_facts)
            elif kind == "paid":
                route = self._job(pdir, jid, L)["route"]
            else:
                self._local_dir(pdir, jid, L)
                route = jb.get("route") or fp.default_route("h3")
        except RunError as exc:
            return {"kind": kind, "route": None, "why_not": exc.message}
        except Exception:  # one unreadable job must not break the read that lists every job
            log.exception("how job %s/%s runs could not be read", pdir.name, jid)
            return {"kind": kind, "route": None, "why_not": "the desk could not read how this take runs"}
        return {"kind": kind, "route": route, "why_not": None}

    def _job_folder(self, pdir: Path, job, L: fp.Ledger | None = None) -> dict:
        """A job of the ledger and its folder, whatever is in it, or RunError(409). Never trusts a client path."""
        if not isinstance(job, str) or not NAME_RE.fullmatch(job):
            raise RunError(409, "that is not a take of this project")
        L = L or self._ledger(pdir)
        jb = sc = None
        for s in fp.scenes_in_order(L.data):
            hit = next((j for j in s.get("jobs", []) if j.get("id") == job), None)
            if hit is not None:
                jb, sc = hit, s
                break
        if jb is None:
            raise RunError(409, f"there is no take {job} in this project")
        jdir = job_folder(pdir, L, jb)
        return {"pdir": pdir, "L": L, "scene": sc, "jb": jb, "dir": jdir, "ledger_max": cut.last_n(jb), "ledger_ns": cut.numbers(jb)}

    def _job(self, pdir: Path, job, L: fp.Ledger | None = None) -> dict:
        """The job's facts, or RunError(409) with the reason. L: the ledger as read."""
        at = self._job_folder(pdir, job, L)
        if at["jb"].get("archived"):
            raise RunError(409, fp.ARCHIVED)
        target = targets.job_target(at["jb"]) or ""
        aimed = targets.TARGETS.get(target, {})
        if aimed.get("kind") != "paid":  # its job.json is of before it was aimed elsewhere: never run, never charged
            raise RunError(409, f"take {job} is aimed at {aimed['label']}, not at a paid model: aim it at {paid.names()} first" if aimed
                           else f"take {job} names no target the desk runs")
        if outside := fp.outside_prompt(at["L"], at["jb"]):
            raise RunError(409, outside)
        jdir = at["dir"]
        jf = jdir / "job.json"
        try:
            spec = json.loads(jf.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise RunError(409, f"the files take {job} runs on are not written yet: open it on Shoot")
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            raise RunError(409, f"take {job} has no job.json that reads")
        if not isinstance(spec, dict):
            raise RunError(409, f"take {job} has no job.json that reads")
        route = spec.get("route")
        if route in targets.KLING_ROUTES:  # its runner still fetches what was made there; nothing new is started, nor priced as Seedance
            raise RunError(409, f"take {job}'s job.json names the route {route}, which makes the video with Kling 4.0. "
                                f"The desk runs {paid.names('and')} only: put {targets.RUN_ROUTES[target][0]} there")
        if route not in targets.RUN_ROUTES[target]:  # another model's file: its price and its files are not this job's
            raise RunError(409, f"take {job} names no route the desk runs ({targets.RUN_ROUTES[target][0]})")
        inp = spec.get("inputs") if isinstance(spec.get("inputs"), dict) else {}
        secs = finite_num(inp.get("duration"))
        if secs is None or secs <= 0:
            raise RunError(409, f"take {job}'s job.json has no duration")
        res = inp.get("resolution") or "480p"
        if not isinstance(res, str) or not NAME_RE.fullmatch(res):
            raise RunError(409, f"take {job}'s job.json has a resolution the desk cannot read")
        refs = inp.get("reference_videos")
        guide = secs if isinstance(refs, list) and refs and paid.PAID[target].guide_is_length else 0.0  # what is charged of it
        try:
            named = files_.job_files(pdir, jdir, inp)  # every file the runner sends: the quote covers them all
        except files_.NotAPath:
            raise RunError(409, f"take {job}'s job.json names a file the desk cannot read")
        if not isinstance(named["prompt"], files_.WorldPath):
            raise RunError(409, f"take {job}'s prompt file is outside the project")
        files = {"job.json": jf, **{name: x.file for name, x in named.items()}}
        return {**at, "spec": spec, "route": route, "seconds": secs, "res": res, "guide": guide, "prompt": files["prompt"],
                "files": files, "file_max": max(store.numbers(jdir), default=0), "runner_max": store.next_take(jdir) - 1}

    # ------------------------------------------------------------------ the job's send facts
    @staticmethod
    def _package_state(pdir: Path, job) -> tuple[list[str], bool]:
        """(why the job's generated job.json cannot be written, whether its generated files are to be written: they no
        longer match the job, or were never written). A job.json written by hand is never one of them."""
        try:
            L = fp.Ledger(str(pdir)).load()
            sc, jb = next(((sc, jb) for sc in L.data["scenes"] for jb in sc["jobs"] if jb["id"] == job), (None, None))
            if jb is None or targets.job_target(jb) not in targets.TARGETS:
                return [], False
            pkg, problems = targets.compile(L, sc, jb)
            drift = fp.package_drift(L, sc, jb, pkg)
        except Exception:  # it does not compile: the checks after this one say so
            log.info("the package of %s/%s was not looked at", pdir.name, job, exc_info=True)
            return [], False
        paid = targets.job_target(jb) in targets.RUN_ROUTES
        if paid and (pkg.get("job_json") or {}).get("by") == "hand":
            return [], bool(drift)
        if paid and problems:  # a job.json still in the folder is an older one: nothing runs on it
            return Cleaner(pdir).text("\n".join(problems)), False
        return [], drift != [] or (paid and not (pdir / "jobs" / jb["id"] / "job.json").is_file())

    def _write_package(self, pdir: Path, job) -> list[str]:
        """The job's generated files written again when they are out of date (fp package --write). The answer: why
        nothing can run, or nothing."""
        stuck, write = self._package_state(pdir, job)
        if write and self._tool("fp.py", ["package", str(pdir), job, "--write"])[0] != 0:
            return ["The take's generated files could not be written again. The desk's log says why."]
        return stuck

    def _job_gate(self, pdir: Path, jdir: Path) -> dict:
        """fp.send_facts and fp.run_gate for the job in `jdir`, offline: {sends, gate: {ok, line}, notices}. A run that
        cannot be made (gate not ok) is refused by the caller with `line`. notices stop nothing: first what the prompt
        check of a paid take finds, then what is missing or changed."""
        sends, found = None, []
        try:
            L, jb, sc = fp.job_ledger(jdir)
            if L is not None and jb is not None:
                sends = fp.send_facts(L, sc, jb)
                film = next((f for f in L.data.get("films") or [] if f["id"] == sc.get("film")), None)
                sends["arrival"] = bool(film and fp.reviews_arrivals(L, film))  # the take goes on to Google by itself
                check = targets.prompt_check(L, jb, targets.compile(L, sc, jb)[0]) or {"rows": []}
                found = targets.prompt_notices({**check, "rows": [r for r in check["rows"] if r["gate"]]}) \
                    if not check.get("gone") else []
        except Exception:
            log.exception("the send facts of %s/%s could not be read", pdir.name, jdir.name)
        ok, line = fp.run_gate(jdir)
        line = " ".join(Cleaner(pdir).text(line)).removeprefix("ledger: ") or "the take's files could not be checked"
        notices = [*found, *(sends["notices"] if sends else [])]
        return {"sends": sends, "gate": {"ok": bool(ok), "line": line}, "notices": notices}

    @staticmethod
    def _asks(j: dict) -> dict:
        """What the job.json that is sent asks for, whatever the job's own fields say: {target: the model that makes it, seconds, res,
        by_hand: that file was written by hand}."""
        return {"target": targets.job_target(j["jb"]), "seconds": j["seconds"], "res": j["res"], "by_hand": targets.by_hand(j["spec"])}

    @staticmethod
    def _uploads(j: dict) -> list[dict]:
        """The media files the paid runner's check and start send (job.json's reference_* lists), with their sizes. One from
        outside the world has its whole path: the director sees where it comes from before it is sent."""
        out = []
        for name, f in j["files"].items():
            kind = name.split(" ")[0]
            if kind not in MEDIA_KINDS:
                continue
            try:
                size = f.stat().st_size if f.is_file() else None
            except OSError:
                size = None
            out.append({"kind": kind, "path": files_.named(j["pdir"], f).stored, "bytes": size, "size": size_text(size), "exists": size is not None})
        return out

    @staticmethod
    def _lock_notices(j: dict) -> list[str]:
        """fp.lock_notices: a locked lock whose words the job's prompt lacks. A notice, never a gate."""
        try:
            return fp.lock_notices(j["L"], j["jb"])
        except Exception:
            log.exception("the lock notices of %s could not be read", j["jb"].get("id"))
            return []

    @staticmethod
    def _check_size(ups: list[dict]) -> str:
        return f"{size_text(sum(u['bytes'] or 0 for u in ups))} uploaded" if ups else "nothing uploaded"

    def check_facts(self, project: str, job) -> dict:
        """What the paid check (the runner's dry run) of this job would upload, and the job's send facts and gate, read
        offline: nothing runs. {job, route, uploads: [{kind, path, bytes, exists}], upload_count, upload_bytes,
        sends, gate: {ok, line}, notices; mark (shown_mark: the press sends it back); usd, usd_source (the price on file, null with none), budget (fp.film_budget at
        that price), time and check_time (what past takes and past checks took), and _asks: target, seconds, res, by_hand}. {job, write, gate} alone when the
        job's generated files are out of date (write: true) or cannot be written (gate.line says why)."""
        try:
            pdir = self._pdir(project)
            stuck, write = self._package_state(pdir, job)
            if stuck or write:  # the page writes them (package.write) and asks again
                return {"job": job, "write": write, "gate": {"ok": not stuck, "line": "; ".join(stuck)}}
            j = self._job(pdir, job)
            ups = self._uploads(j) if sends_.ROUTES[j["route"]].dry_quote else []  # else the check only looks at them
            g = self._job_gate(pdir, j["dir"])
            usd, source = takes.price_on_file(j["spec"])
            g["notices"] = [*self._no_key(j), *(g.get("notices") or [])]
            return {"usd": usd, "usd_source": source, "budget": fp.film_budget(j["L"], j["jb"]["id"], usd),
                    "time": self.time_said("paid", self._paid_size(j)),
                    "check_time": self.time_said("check", self._check_size(ups)),
                    "job": j["jb"]["id"], "route": j["route"], **self._asks(j), "grade": fp.job_grade(j["jb"]), "uploads": ups,
                    "upload_count": len(ups), "upload_bytes": sum(u["bytes"] or 0 for u in ups),
                    "upload_size": size_text(sum(u["bytes"] or 0 for u in ups)),
                    "mark": self.shown_mark(j), "lock_notices": self._lock_notices(j), **g}
        except RunError:
            raise
        except Exception:
            log.exception("check facts %s %s failed", project, job)
            raise RunError(500, "the take's send facts could not be read")

    def _no_key(self, j: dict) -> list[str]:
        """The line that says the provider's key is not on this PC (only whether it is there is looked at), or nothing."""
        provider = sends_.ROUTES[j["route"]].provider
        if self.runner != "live" or os.environ.get(provider.key_env, "").strip() or provider.key_file.is_file():
            return []
        return [f"{provider.name}'s key is missing, and nothing starts without it: add it under Settings, Tools and keys"]

    @staticmethod
    def _hashes(j: dict) -> dict:
        return {k: sha1(p) for k, p in j["files"].items()}

    # ------------------------------------------------------------------ what a press was shown
    @classmethod
    def shown_mark(cls, j: dict) -> dict:
        """Everything a paid take of the job sends (fp.run_mark). The page gets it with what it shows, and the press sends
        it back: not_as_shown names what is not as shown."""
        return fp.run_mark(j["dir"], j["route"], j["spec"], {n: (j["files"][n], sha) for n, sha in cls._hashes(j).items()
                                                             if n != "job.json"})

    @staticmethod
    def not_as_shown(mark, now: dict) -> list[str]:
        """What is not as the page showed it (mark: the one it got), in words; mark None: the page has shown nothing yet."""
        if mark is None:
            return []
        if not isinstance(mark, dict) or len(mark) > 300 or not all(
                isinstance(k, str) and len(k) <= 400 and isinstance(v, str) for k, v in mark.items()):
            raise RunError(400, "what this page shows could not be read: reload the page")
        return [f"{k} {'changed' if k in mark else 'was added'}" for k, v in now.items() if mark.get(k) != v] + [
            f"{k} is no longer sent" for k in mark if k not in now]

    def _has_take(self, j: dict) -> bool:
        if j["jb"]["takes"]:
            return True
        try:
            entries = takes.logged(takes.merged(takes.read_log(j["pdir"])))
        except takes.UserError:
            return True  # a log that does not read: ask for the change rather than guess a first take
        return bool(takes.job_entries(entries, j["jb"]["id"]))

    def _requests(self, pdir: Path, L: fp.Ledger | None, include_live: bool) -> list[tuple[str, store.PaidRequest]]:
        """(job, request) of every paid request of the world's jobs. The one a run of this desk is making is left out."""
        L = L or self._ledger(pdir)
        m = None if include_live else read_marker(marker_path(pdir))
        live = (m.get("job"), m.get("file_n")) if usable(m) else None
        jobs_dir, out = (pdir / "jobs").resolve(), []
        try:
            known = store.ledgered(L.data, pdir)
            for sc in fp.scenes_in_order(L.data):
                for jb in sc.get("jobs", []):
                    jid = jb.get("id")
                    if not isinstance(jid, str) or not NAME_RE.fullmatch(jid):
                        continue
                    jdir = pdir / "jobs" / jid
                    if jdir.is_symlink() or not jdir.is_dir() or jdir.resolve().parent != jobs_dir:
                        continue
                    out += [(jid, r) for r in store.of_job(jdir, known) if live != (jid, r.take)]
        except OSError:
            log.exception("the paid requests of %s could not be told", pdir.name)
            raise RunError(409, "which paid requests are open here could not be read")
        return out

    def _unfinished(self, pdir: Path, L: fp.Ledger | None = None, include_live: bool = False) -> list[dict]:
        """Requests whose result the ledger does not hold: `on_disk` false when only take_N.json is there (fetch it
        with the runner), true when take_N.mp4 is there too (register it). The take a live run is making is left out.
        `original`: the world that sent it, when this one was opened from that one's archive; it is fetched there only."""
        return [{"job": jid, "take": r.take, "request_id": r.id, "on_disk": r.state == store.FETCHED,
                 **({"original": r.away} if r.away else {})}
                for jid, r in self._requests(pdir, L, include_live)
                if r.state in (store.ANSWERED, store.FAILED, store.FETCHED) and REQUEST_RE.fullmatch(r.id)]

    def _unanswered(self, pdir: Path, L: fp.Ledger | None = None, include_live: bool = False) -> list[dict]:
        """The paid requests of a world that are open (fp.open_request, and their job). The one a run of this desk is asking for
        now is left out."""
        return [{"job": jid, **fp.open_request(r)} for jid, r in self._requests(pdir, L, include_live) if r.open]

    @staticmethod
    def _seen_id(pdir: Path, u: dict) -> str | None:
        """The provider's id of an open request, when its record or the log of its run holds it."""
        rid, jdir = u["request_id"], pdir / "jobs" / u["job"]
        if u["unread"]:
            return None
        try:
            asked = store.one(jdir, u["take"]).file.stat().st_mtime
            for f in (pdir / "takes" / "runs").glob(f"{u['job']}_take*.log") if not rid else ():
                # an older log is of a run before it: a number is used again when its record was set aside
                hit = [m[1] for m in SUBMITTED.finditer(f.read_bytes()) if int(m[2]) == u["take"]] if f.stat().st_mtime > asked - 1 else []
                rid = hit[-1].decode("ascii", "replace") if hit else rid
            return rid if rid and REQUEST_RE.fullmatch(rid) and not fp.request_held(jdir, rid) else None
        except Exception:  # it only fills in a field
            log.exception("the id of an open request of %s could not be looked up", pdir.name)
            return None

    def _not_made(self, project: str, job, take) -> dict:
        """The director looked at the provider's page: this request was not made. It is closed (a damaged record is set aside),
        and the job runs again."""
        if in_panel():
            raise RunError(403, IN_PANEL)
        pdir = self._pdir(project)
        with self._op:
            self._reconcile()
            with self._lock_for(pdir.name):
                j = self._job_folder(pdir, job)
                try:
                    if not any((u["job"], u["take"]) == (job, take) for u in self._unanswered(pdir, j["L"])) \
                            or not fp.clear_unanswered(j["dir"], take):
                        raise RunError(409, NOT_OPEN)
                except fp.UserError as e:  # its run still waits, or its record cannot be opened now
                    raise RunError(409, str(e))
        return {"ok": True}

    def _no_unfinished(self, j: dict) -> None:
        """Refuses a new take of the job while an earlier request of it is not settled."""
        for u in self._unanswered(j["pdir"], j["L"]):
            if u["job"] == j["jb"]["id"]:
                raise RunError(409, u["said"] if u["running"] or u["unread"] == "held" else f"{u['said']} {NOT_MADE}")
        hits = [u for u in self._unfinished(j["pdir"], j["L"]) if u["job"] == j["jb"]["id"] and not u.get("original")]
        if hits:
            raise RunError(409, ON_DISK if any(u["on_disk"] for u in hits) else UNFETCHED)

    @staticmethod
    def _going(m: dict) -> str | None:
        """What a render slot's marker is making: its job, or the library entry of a still."""
        return m["job"] if isinstance(m.get("job"), str) else m["key"].replace(":", " ") if isinstance(
            m.get("key"), str) else None

    def _refuse_if_busy(self) -> None:
        present = self._present()
        if present:
            raise RunError(409, f"a run is going for {self._going(present[0][1]) or 'another take'}")

    # ------------------------------------------------------------------ tools
    def _env(self, m: dict | None = None) -> dict:
        """m: the marker of the run a tool is started for."""
        env = {k: v for k, v in os.environ.items() if k.upper() not in (PANEL, "FILM_DESK_REVIEW", fp.QUEUE_MARK)}
        if m and m.get("queued"):
            env[fp.QUEUE_MARK] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        env[fp.PRESS_MARK] = "1"  # what a run registers in the ledger is the director's: he pressed it
        return env

    @staticmethod
    def _quiet() -> int:
        return getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0

    def _tool(self, script: str, args: list[str], timeout: int = TOOL_TIMEOUT_S, m: dict | None = None) -> tuple[int, str]:
        cmd = [self.python, str(self.tools_dir / script), *args]
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, cwd=str(ROOT), stdin=subprocess.DEVNULL,
                           env=self._env(m), creationflags=self._quiet())
        text = r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
        if r.returncode not in (0, 1) or "Traceback (most recent call last)" in text:
            log.error("%s %s exited %s: %s", script, args[:2], r.returncode, text.strip()[-2000:])
        return r.returncode, text

    def _check(self, j: dict, usd: float | None = None) -> tuple[int, list[str]]:
        args = ["check", str(j["pdir"]), "--job", j["jb"]["id"], "--seconds", gnum(j["seconds"]), "--res", j["res"],
                "--guide", gnum(j["guide"])]
        if usd is not None:
            args.append(f"--price-usd={usd:.2f}")
        else:  # stage one, before the dry run: the cap, the spend and the take count; the take is priced later
            args.append("--cap-and-spend-only")
        if j["route"] in LOG_ROUTE:
            args += ["--route", LOG_ROUTE[j["route"]]]
        if j["prompt"].is_file():
            args += ["--prompt", str(j["prompt"])]
        try:
            code, text = self._tool("takes.py", args)
        except subprocess.TimeoutExpired:
            return 1, ["the cap check did not finish"]
        return code, Cleaner(j["pdir"]).text(text)

    def _gate(self, project) -> Path:
        if in_panel():
            raise RunError(403, IN_PANEL)
        if self.runner_cmd is None:
            raise RunError(503, "no runner is set up on this desk")
        return self._pdir(project)

    # ------------------------------------------------------------------ prepare
    @staticmethod
    def _quote_key(pdir: Path, queued: bool) -> str:
        """Where a world's live quote is kept: what the queue checks never ends the one the director holds (no folder has a : in it)."""
        return f"{pdir.name}:queue" if queued else pdir.name

    def _prepare(self, project: str, job: str, mark=None, queued: bool = False) -> dict:
        pdir = self._gate(project)
        with self._op:
            with self._guard:
                self._quotes.pop(self._quote_key(pdir, queued), None)  # a new prepare ends the old quote, whatever it finds
            self._reconcile()
            self._refuse_if_busy()
        stuck = self._write_package(pdir, job)
        if stuck:
            return {"ok": False, "stage": "gate", "lines": stuck}
        j = self._job(pdir, job)
        self._no_unfinished(j)
        hashes, sent = self._hashes(j), self.shown_mark(j)
        if changed := self.not_as_shown(mark, sent):  # not what the page showed: nothing is uploaded
            return {"ok": False, "stage": "changed", "lines": changed}
        g = self._job_gate(pdir, j["dir"])  # before the dry run: a refused run uploads nothing
        if not g["gate"]["ok"]:
            return {"ok": False, "stage": "gate", "lines": [g["gate"]["line"]], "sends": g["sends"]}

        if missing := self._no_key(j):
            return {"ok": False, "stage": "dry", "lines": missing}

        code, check_lines = self._check(j)  # early: no cap, the take cap, spend already at the cap
        if code != 0:
            return {"ok": False, "stage": "cap", "lines": check_lines}

        cmd = [*self.runner_cmd, str(j["dir"])]
        ups = self._uploads(j)
        began = time.monotonic()
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=DRY_TIMEOUT_S, cwd=str(ROOT),
                               stdin=subprocess.DEVNULL, env=self._env(), creationflags=self._quiet())
            dry_text = r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
            dry_code = r.returncode
        except subprocess.TimeoutExpired:  # a dry run spends nothing; stopping it is safe
            return {"ok": False, "stage": "dry", "lines": [f"the runner's check did not finish in {DRY_TIMEOUT_S} s"]}
        if "Traceback (most recent call last)" in dry_text:
            log.error("dry run of %s/%s: %s", pdir.name, job, dry_text.strip()[-2000:])
        dry_lines = Cleaner(pdir).text(dry_text)
        if dry_code != 0:
            return {"ok": False, "stage": "dry", "lines": dry_lines}
        lint = "prompt lint FAILED" in dry_text  # said first beside Start; the press goes on past it (LINT_PRESS)
        said = [re.sub(r" \(line \d+\)$", "", x.strip()[len("[FAIL] "):]) for x in dry_lines if x.strip().startswith("[FAIL] ")]
        extra = [x for x in said if not any(x in n for n in g["notices"])] if lint else []
        notices = [*extra, *g["notices"]] or (["The prompt check found something to mend in this prompt."] if lint else [])
        run_times.add(pdir, "check", self.runner, secrets.token_hex(8), self._check_size(ups), time.monotonic() - began,
                      j["jb"]["id"])

        usd, source = None, None
        billed = [ln for ln in dry_text.splitlines() if ln.strip().startswith("Billed")]
        if billed:
            found = DOLLARS.findall(billed[-1])
            if found:
                usd, source = float(found[-1]), "runner"
        if usd is None:
            usd, source = takes.price_on_file(j["spec"])
        usd = takes.a_price(usd)
        if usd is None:
            return {"ok": False, "stage": "price", "lines": [*dry_lines[-5:], "no price for this video: not the "
                                                             "runner's, not the job file's, not the rates on file"]}
        code, check_lines = self._check(j, usd)  # the cap against the price the director will be asked to spend
        if code != 0:
            return {"ok": False, "stage": "cap", "lines": check_lines}

        first = not self._has_take(j)
        q = {"id": secrets.token_urlsafe(24), "project": pdir.name, "job": j["jb"]["id"], "usd": usd,
             "usd_source": source, "take": max(j["ledger_max"], j["file_max"]) + 1, "seconds": j["seconds"],
             "res": j["res"], "guide": j["guide"], "first_take": first, "hashes": hashes, "mark": sent,
             "ledger_max": j["ledger_max"], "file_max": j["file_max"], "lint": lint, "notices": notices,
             "expires": time.monotonic() + self.quote_ttl_s}
        with self._op:
            self._reconcile()
            self._refuse_if_busy()  # a run began while this one was checking
            with self._guard:
                self._quotes[self._quote_key(pdir, queued)] = q  # one live quote per project, and one of the queue's
        pr = (g["sends"] or {}).get("prompt")
        return {"ok": True, "quote": {"id": q["id"], "job": q["job"], "usd": usd, "usd_source": source,
                                      "budget": fp.film_budget(j["L"], q["job"], usd),
                                      "time": self.time_said("paid", self._paid_size(j)),
                                      "take": q["take"], **self._asks(j),
                                      "expires_s": self.quote_ttl_s, "first_take": first,
                                      "check_lines": check_lines, "dry_lines": dry_lines, "route": j["route"],
                                      "prompt": {"v": pr["v"]} if pr else None,
                                      "files": len(ups), "bytes": sum(u["bytes"] or 0 for u in ups),
                                      "size": size_text(sum(u["bytes"] or 0 for u in ups)),
                                      "uploads": ups, "sends": g["sends"], "gate_line": g["gate"]["line"],
                                      "notices": notices, "lock_notices": self._lock_notices(j)}}

    # ------------------------------------------------------------------ start
    def _live_quote(self, key: str, quote) -> dict:
        """The project's live quote named by `quote` (not consumed), or RunError 410."""
        with self._guard:
            q = self._quotes.get(key)
            if (not isinstance(quote, str) or q is None
                    or not hmac.compare_digest(q["id"].encode(), quote.encode("utf-8", "replace"))):
                raise RunError(410, "that price is not a live quote: prepare the video again")
            if time.monotonic() >= q["expires"]:
                del self._quotes[key]
                raise RunError(410, "the quote expired: prepare the video again")
            return q

    @staticmethod
    def _changed_words(sends: dict | None) -> str:
        """What changed since the job's last take, for the take log, when the director typed nothing: the desk's own facts."""
        if not sends:
            return "not known"
        since = (sends.get("since") or {}).get("what") or ""
        said = [since.removesuffix(" was written")] if since.startswith("prompt ") else []
        said += [x for x in sends["notices"] if " since " in x]
        return re.sub(r"[\x00-\x1f\x7f]", " ", "; ".join(said))[:300] or "nothing: the same take again"

    def _start(self, project: str, quote, confirm_usd, label, changed, queued: bool = False) -> dict:
        pdir = self._gate(project)
        key, slot = pdir.name, self._quote_key(pdir, queued)
        q = self._live_quote(slot, quote)
        # the director's inputs first: a mistake here leaves the quote live
        c = cents(confirm_usd)
        if c is None or c != round(q["usd"] * 100):
            raise RunError(400, "the price shown is no longer the quote")
        label = label or "performance"  # what the take is for, and what changed, are asked of nobody
        if not isinstance(label, str) or label not in LABELS:
            raise RunError(400, f"a video is for one of: {', '.join(LABELS)}")
        if changed is not None and not isinstance(changed, str):
            raise RunError(400, "the change since the last version must be text")
        changed = (changed or "").strip()
        if q["first_take"] and changed:
            raise RunError(400, "this is the take's first version: there is no change since a last version")
        if len(changed) > 300:
            raise RunError(400, "what changed since the last version is 300 characters at most")
        if re.search(r"[\x00-\x1f\x7f]", changed):
            raise RunError(400, "the change since the last version holds a character that cannot be saved")

        with self._op:
            self._reconcile()
            self._refuse_if_busy()
            with self._guard:
                if self._quotes.get(slot) is not q:
                    raise RunError(410, "that price is not a live quote: prepare the video again")
                del self._quotes[slot]  # single use: consumed here, before anything can spend
            with self._lock_for(key):
                j = self._job(pdir, q["job"])
                if (self._hashes(j) != q["hashes"] or self.shown_mark(j) != q["mark"]
                        or j["ledger_max"] != q["ledger_max"] or j["file_max"] != q["file_max"]
                        or j["seconds"] != q["seconds"] or j["res"] != q["res"] or j["guide"] != q["guide"]):
                    raise RunError(409, SINCE_CHECK, self.not_as_shown(q["mark"], self.shown_mark(j)))
                self._no_unfinished(j)
                g = self._job_gate(pdir, j["dir"])
                if (g["sends"] or {}).get("package_drift"):
                    raise RunError(409, SINCE_CHECK)
                if not g["gate"]["ok"]:
                    raise RunError(409, g["gate"]["line"])
                code, lines = self._check(j, q["usd"])
                if code != 0:
                    raise RunError(409, "the cap check refuses this video now", lines)
                changed = changed or ("" if q["first_take"] else self._changed_words(g["sends"]))
                m = {**self._new_marker(j, "paid", j["runner_max"] + 1, q["take"], q["usd"], label, changed), **self._from_queue(queued)}
                # the runner reads the files itself, a moment from now: it sends what is marked, at this price, or nothing
                run = self._launch(pdir, m, ["--go", "--confirmed=" + json.dumps({"usd": q["usd"], "mark": q["mark"]}),
                                             *([f"--lint-override={LINT_PRESS}"] if q["lint"] else [])])
        return {"ok": True, "run": self._locked_snapshot(run)}

    # ------------------------------------------------------------------ resume
    def _resume(self, project: str, job, request_id, take: int | None = None) -> dict:
        pdir = self._gate(project)
        key = pdir.name
        if not isinstance(request_id, str) or not REQUEST_RE.fullmatch(request_id):
            raise RunError(409, "that is not a request of this take" if take is None else "that is not a request id: copy it "
                           "from the provider's own page")
        with self._op:
            self._reconcile()
            self._refuse_if_busy()
            with self._lock_for(key):
                j = self._job_folder(pdir, job)  # the job itself may not run any more: the request is on its own record
                if take is not None:
                    return {"ok": True, "run": self._locked_snapshot(self._fetch_open(pdir, j, request_id, take))}
                hit = next((u for u in self._unfinished(pdir, j["L"])
                            if u["job"] == j["jb"]["id"] and u["request_id"] == request_id), None)
                if hit is None:
                    whose = next((r for jid, r in self._requests(pdir, j["L"], False)
                                  if (jid, r.id, r.state) == (j["jb"]["id"], request_id, store.WHOSE)), None)
                    raise RunError(409, whose.said if whose else "that is not an unfinished request of this take")
                if hit.get("original"):
                    raise RunError(409, f"this request was sent from the world {hit['original']}: fetch it there")
                if not hit["on_disk"]:
                    self._by_comfy(j["dir"], hit["take"])
                m = self._new_marker({**j, **self._sent_as(j["dir"], hit["take"])}, "resume", hit["take"], hit["take"],
                                     None, None, None)
                if not hit["on_disk"]:
                    run = self._launch(pdir, m, [f"--resume={request_id}"])
                    return {"ok": True, "run": self._locked_snapshot(run)}
                self._reserve(pdir, m)  # the file is here: register it, no runner and no charge
            run = self._run_from(pdir, m)
            run["lines"].append(f"desk: take_{m['file_n']}.mp4 is on disk; registering it (no runner, no charge)")
            with self._guard:
                self._runs[key] = run
            self._complete(run, 0)
        return {"ok": True, "run": self._locked_snapshot(run)}

    def _fetch_open(self, pdir: Path, j: dict, request_id: str, take: int) -> dict:
        """The runner fetches the request into the record of the take that asked for it, which closes it (_resume's locks)."""
        u = next((u for u in self._unanswered(pdir, j["L"]) if (u["job"], u["take"]) == (j["jb"]["id"], take)), None)
        if u is None:
            raise RunError(409, NOT_OPEN)
        if u["running"] or u["unread"]:
            raise RunError(409, u["said"])
        self._by_comfy(j["dir"], take)
        try:
            held = fp.request_held(j["dir"], request_id)
        except Unreadable as e:
            raise RunError(409, str(e))
        if held:
            raise RunError(409, held)
        m = self._new_marker({**j, **self._sent_as(j["dir"], take)}, "resume", take, take, None, None, None)
        return self._launch(pdir, m, [f"--resume={request_id}", f"--take={take}"])

    @staticmethod
    def _by_comfy(jdir: Path, n: int) -> None:
        """A request that went out through ComfyUI is not the runner's to fetch."""
        if said := store.one(jdir, n).comfy:
            raise RunError(409, said)

    # ------------------------------------------------------------------ the process
    def _sent_as(self, jdir: Path, n: int) -> dict:
        """{route, seconds, res, guide} of a request that is fetched, from its record; what it does not hold is only for
        a take log entry, which a fetch takes from the values its run kept."""
        r = store.one(jdir, n)
        inp = r.record["inputs"] if isinstance(r.record.get("inputs"), dict) else {}
        try:
            secs = finite_num(float(inp.get("duration")))  # fal is sent it as a string
        except (TypeError, ValueError):
            secs = None
        res = inp.get("resolution")
        return {"route": r.route,
                "seconds": secs if secs and secs > 0 else 1, "guide": 0,
                "res": res if isinstance(res, str) and NAME_RE.fullmatch(res) else "720p"}

    def _new_marker(self, j: dict, phase: str, file_n: int, take: int, usd, label, changed) -> dict:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        run_id = secrets.token_hex(8)
        stamp += "_" + run_id[:4]  # two runs of one take in the same second (a fetch right after a failed run) must not share a log
        return {"run_id": run_id, "project": j["pdir"].name, "job": j["jb"]["id"], "phase": phase,
                "take": take, "file_n": file_n, "usd": usd, "label": label, "changed": changed or None,
                "runner": self.runner, "route": j["route"], "seconds": j["seconds"], "res": j["res"],
                "guide": j["guide"], "before": j["ledger_ns"], "pid": None, "created": None,
                "log": f"{j['jb']['id']}_take{take}_{stamp}.log", "started": utc()}

    @staticmethod
    def _from_queue(queued: bool) -> dict:
        """What a marker keeps of a run the queue started: whoever registers its take says so in the ledger."""
        return {"queued": True} if queued else {}

    def _reserve(self, pdir: Path, m: dict) -> None:
        """The marker, created exclusively before anything runs. Another project's marker seen after it (a second desk
        starting at the same moment) withdraws it: both may refuse, neither spends twice."""
        runs_dir = pdir / "takes" / "runs"
        runs_dir.mkdir(parents=True, exist_ok=True)
        if not files_.inside(pdir, runs_dir):
            raise RunError(409, "the project's takes/runs folder is outside the project")
        path = marker_path(pdir)
        with self._guard:
            self._watching.add(m["run_id"])
        try:
            write_marker(path, m, exclusive=True)
        except FileExistsError:
            with self._guard:
                self._watching.discard(m["run_id"])
            raise RunError(409, "a run is going for this project")
        self._not_while_archiving(pdir, m, path)
        if any(d != pdir for d, _ in self._present()):
            remove_marker(path)
            with self._guard:
                self._watching.discard(m["run_id"])
            raise RunError(409, "a run is going on another project")

    def _launch(self, pdir: Path, m: dict, extra: list[str]) -> dict:
        """Exactly one runner process. Called under self._op and the project lock."""
        self._reserve(pdir, m)
        path = marker_path(pdir)
        log_file = pdir / "takes" / "runs" / m["log"]
        cmd = [*self.runner_cmd, str(pdir / "jobs" / m["job"]), *extra]
        try:
            with open(log_file, "xb") as fh:
                proc = self._popen(cmd, fh, self._env(m))
        except BaseException:
            remove_marker(path)  # nothing started: no process, no spend
            with self._guard:
                self._watching.discard(m["run_id"])
            raise
        m["pid"], m["created"] = proc.pid, proc_created(proc.pid)
        run = self._run_from(pdir, m, proc)
        run["_pid_pending"] = not self._write_pid(run)  # else the reader keeps trying for the life of the run
        with self._guard:
            self._runs[pdir.name] = run
        log.info("runner started: %s %s take %s (%s), log %s", pdir.name, m["job"], m["take"], m["phase"], m["log"])
        self._tell(self.on_start, run)
        self._watch(run)
        return run

    def _write_pid(self, run: dict, tries: int = 5) -> bool:
        """Record the runner's pid in the marker. Until it is there, other desks keep the run busy from its log file."""
        for attempt in range(tries):
            try:
                write_marker(run.get("_marker") or marker_path(run["_pdir"]), run["_m"], exclusive=False)
                return True
            except OSError:
                log.exception("the run marker could not record pid %s (try %s)", run["_m"].get("pid"), attempt + 1)
                time.sleep(0.2)
        return False

    def _popen(self, cmd: list[str], fh, env: dict) -> subprocess.Popen:
        common = dict(cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT,
                      close_fds=True)
        if os.name != "nt":
            return subprocess.Popen(cmd, **common, start_new_session=True)
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        # Break away from a job object the desk may sit in, so closing the desk cannot end the runner. A job that
        # forbids breakaway refuses CreateProcess (no process exists); then start it plainly.
        try:
            return subprocess.Popen(cmd, **common, creationflags=flags | 0x01000000)
        except PermissionError:
            pass
        except OSError as e:
            if getattr(e, "winerror", None) != 5:
                raise
        return subprocess.Popen(cmd, **common, creationflags=flags)

    def _run_from(self, pdir: Path, m: dict, proc: subprocess.Popen | None = None) -> dict:
        return {"id": m["run_id"], "project": pdir.name, "job": m["job"], "phase": m["phase"], "state": "running",
                "started": m.get("started") or utc(), "ended": None, "exit": None, "take": m.get("take"),
                "usd": finite_num(m.get("usd")), "lines": [], "resume_id": None, "logged": False, "log_refused": None,
                "_proc": proc, "_m": m, "_pdir": pdir, "_log": pdir / "takes" / "runs" / m["log"]}

    def _watch(self, run: dict) -> None:
        """A reader thread for the run. If none can start, the run is left to reconciling: the marker keeps the desk
        busy only while the process lives, and the next look after it ends finishes the take."""
        try:
            t = Thread(target=self._follow, args=(run,), name=f"run-{run['job']}", daemon=True)
            t.start()
            self._threads.append(t)
        except Exception:
            log.exception("reader thread for %s could not start", run["job"])
            with self._guard:
                self._watching.discard(run["id"])

    def _ended(self, run: dict) -> tuple[bool, int | None]:
        proc = run["_proc"]
        if proc is not None:
            code = proc.poll()
            ended = code is not None
        else:
            code, ended = None, not proc_alive(run["_m"].get("pid"), run["_m"].get("created"))
        if ended:
            run.setdefault("_ended_at", time.time())
        return ended, code

    def _follow(self, run: dict) -> None:
        cleaner = Cleaner(run["_pdir"])
        buf, ended, code = b"", False, None
        try:
            try:
                fh = open(run["_log"], "rb")
            except OSError:
                fh = None
            while True:
                if run.get("_pid_pending") and self._write_pid(run, tries=1):
                    run["_pid_pending"] = False
                chunk = fh.read(1 << 16) if fh else b""
                if chunk:
                    buf += chunk
                    *done, buf = buf.split(b"\n")
                    self._add(run, cleaner, [d.decode("utf-8", "replace") for d in done])
                    if any(NUMBER.match(d) for d in done) and self._follow_number(run):
                        self._mark_number(run)
                    continue
                if ended:
                    break
                if self._stop.is_set():
                    with self._guard:
                        self._watching.discard(run["id"])  # the desk is closing; the runner goes on
                    return
                ended, code = self._ended(run)
                if not ended:
                    time.sleep(0.2)
            if buf:
                self._add(run, cleaner, [buf.decode("utf-8", "replace")])
            if fh:
                fh.close()
        except Exception:
            log.exception("following %s failed", run["_log"].name)
            while not ended and not self._stop.is_set():
                ended, code = self._ended(run)
                time.sleep(0.5)
            if not ended:
                with self._guard:
                    self._watching.discard(run["id"])
                return
        self._complete(run, code)

    @staticmethod
    def _follow_number(run: dict) -> bool:
        """The run's record can be under another number than the one it was started for, and its video with it: the run's own log
        says so, and from here on the desk goes by it. Whether it changed."""
        m, pdir = run["_m"], run["_pdir"]
        try:
            said = [int(x[1] or x[2]) for x in NUMBER.finditer(run["_log"].read_bytes())]
        except OSError:
            return False
        if not said or said[-1] == m.get("file_n") or store.one(pdir / "jobs" / m["job"], said[-1]).state == store.NOTHING:
            return False
        m["file_n"] = said[-1]
        return True

    def _mark_number(self, run: dict) -> None:
        """For everyone who asks the marker which take is being made."""
        path = marker_path(run["_pdir"])
        try:
            now = read_marker(path)
            if usable(now) and now["run_id"] == run["id"]:
                write_marker(path, run["_m"], exclusive=False)
        except OSError:
            log.exception("the run marker of %s could not record take %s", run["project"], run["_m"]["file_n"])

    def _add(self, run: dict, cleaner: Cleaner | None, lines: list[str]) -> None:
        out: list[str] = []
        for ln in lines:
            out.extend(cleaner.feed(ln) if cleaner else [ln[:MAX_LINE]])
        if out:
            with self._guard:
                run["lines"].extend(out)
                del run["lines"][:-MAX_LINES]

    # ------------------------------------------------------------------ reconciling
    def _reconcile(self) -> None:
        """Every project's marker: adopt a live runner this manager is not reading, finish a dead one now."""
        with self._op:
            for pdir in self._projects():
                try:  # one project's marker never breaks another's
                    self._reconcile_one(pdir)
                except Exception:
                    log.exception("the run marker of %s could not be reconciled", pdir.name)
                for kind in ("review", "voice"):
                    try:
                        self._reconcile_slot(pdir, kind)
                    except Exception:
                        log.exception("the %s marker of %s could not be reconciled", kind, pdir.name)

    def _reconcile_one(self, pdir: Path) -> None:
        path = marker_path(pdir)
        m = read_marker(path)
        if m is None or m.get("_unreadable"):
            return  # none, or there but unreadable for now: a run is going for as long as it cannot be read
        if m.get("_bad") or m.get("phase") in ("review", "voice"):
            raw = m.get("_raw") or m
            pid, created = raw.get("pid"), raw.get("created")
            if _int(pid, 1) and (os.name != "nt" or _int(created)) and proc_alive(pid, created):
                return  # a live process is tied to it: still going
            self._clear(pdir, f"desk: the run marker could not be used ({m.get('_bad') or 'it is not a render marker'}); "
                              f"it was removed")
            return
        with self._guard:
            if m["run_id"] in self._watching:
                return
        if m["phase"] in ("local", "still"):
            self._reconcile_tool(pdir, m, marker_path(pdir), LOCAL_MAX_S)
            return
        if m["pid"] is None:
            lf = pdir / "takes" / "runs" / m["log"]
            if lf.exists():  # a start reached Popen: its runner may be going, pid or not
                if time.time() - lf.stat().st_mtime < RUNNER_MAX_S:
                    return
                self._finish_dead(pdir, m)
            elif m["_age"] >= RESERVE_STALE_S:  # no log file: nothing was started
                self._clear(pdir, "desk: a start that never began was cleared")
            return  # else: another desk is starting this run now
        if proc_alive(m["pid"], m.get("created")):
            self._adopt(pdir, m)
        else:
            self._finish_dead(pdir, m)

    def _clear(self, pdir: Path, line: str) -> None:
        """Remove a marker no run can be tied to, and say so on the project's run."""
        path = marker_path(pdir)
        lock = fp.FileLock(path.with_name(FINISH_LOCK))
        if not lock.acquire(0):
            return
        try:
            log.error("%s: %s", pdir.name, line)
            remove_marker(path)
        finally:
            lock.release()
        with self._guard:
            run = self._runs.get(pdir.name)
            if run is None:
                run = {"id": secrets.token_hex(8), "project": pdir.name, "job": None, "phase": "paid",
                       "state": "failed", "started": None, "ended": utc(), "exit": None, "take": None, "usd": None,
                       "lines": [], "resume_id": None, "logged": False, "log_refused": None}
                self._runs[pdir.name] = run
            run["lines"].append(line)

    def _adopt(self, pdir: Path, m: dict) -> None:
        run = self._run_from(pdir, m)
        with self._guard:
            self._runs[pdir.name] = run
            self._watching.add(m["run_id"])
        log.info("adopted the run of %s %s (pid %s)", pdir.name, m["job"], m["pid"])
        self._watch(run)

    def _finish_dead(self, pdir: Path, m: dict) -> None:
        lock = fp.FileLock(marker_path(pdir).with_name(FINISH_LOCK))
        if not lock.acquire(0):
            return  # another desk is finishing it right now
        try:
            now = read_marker(marker_path(pdir))
            if not usable(now) or now["run_id"] != m["run_id"]:
                return
            run = self._run_from(pdir, m)
            try:
                text = run["_log"].read_bytes().decode("utf-8", "replace")
            except OSError:
                text = ""
            self._add(run, None, Cleaner(pdir).text(text))
            with self._guard:
                self._runs[pdir.name] = run
            log.info("finishing the run of %s %s from the files on disk", pdir.name, m["job"])
            self._finish_locked(run, None)
        finally:
            lock.release()

    def _complete(self, run: dict, code: int | None) -> None:
        """After the process: the finish step, once across every desk (the finish lock and the marker decide who)."""
        pdir = run["_pdir"]
        lock = fp.FileLock(marker_path(pdir).with_name(FINISH_LOCK), busy="the run is being finished elsewhere")
        try:
            if not lock.acquire(120):
                log.error("the finish lock of %s stayed held; leaving the run to reconciling", pdir.name)
                return
            try:
                now = read_marker(marker_path(pdir))
                if now and now.get("_unreadable"):  # cannot tell who finishes it yet: leave it to reconciling
                    log.error("the run marker of %s cannot be read; finishing later", pdir.name)
                    return
                if usable(now) and now["run_id"] == run["id"]:
                    self._finish_locked(run, code)
                else:  # finished by another desk (its finish ended before this lock was ours): read its outcome
                    take, notes = self._take_of(run), []
                    logged = take is not None and self._in_take_log(pdir, run["job"], take.get("n"), notes)
                    self._settle(run, code, take, notes, logged)
            finally:
                lock.release()
        except Exception:
            log.exception("after the run of %s", run["job"])
            self._add(run, None, ["desk: the ledger check after the run failed; see the desk's log"])
            with self._guard:
                if run["state"] == "running":
                    run["state"], run["ended"] = "failed", utc()
        finally:
            with self._guard:
                self._watching.discard(run["id"])

    def _take_of(self, run: dict) -> dict | None:
        self._follow_number(run)
        m, pdir = run["_m"], run["_pdir"]
        jdir = pdir / "jobs" / m["job"]
        return self._new_take(pdir, m["job"], set(m.get("before") or []), jdir / f"take_{m['file_n']}.mp4",
                              self._request(jdir, m["file_n"])[1])

    @staticmethod
    def _in_take_log(pdir: Path, jid: str, n, notes: list) -> bool:
        """Whether the take log holds the entry of take `n` on `jid`: what the desk that finished the run recorded."""
        try:
            entries = takes.logged(takes.merged(takes.read_log(pdir)))
        except takes.UserError:
            log.exception("the take log of %s could not be read", pdir.name)
            notes.append(f"desk: the take log could not be read; whether version {n} was logged is not known")
            return False
        return any(e.get("take") == n for e in takes.job_entries(entries, jid))

    @staticmethod
    def _request(jdir: Path, n: int) -> tuple[store.PaidRequest, str | None]:
        """(take n's request, its id when it can go on a command line)."""
        r = store.one(jdir, n)
        return r, r.id if r.id and REQUEST_RE.fullmatch(r.id) else None

    def _finish_locked(self, run: dict, code: int | None) -> None:
        """Ledger check and registration, the take-log entry of a paid run, then the marker goes, last. Runs once per
        run, with the finish lock held. `code` None: the exit code is unknown (a run another desk started)."""
        self._follow_number(run)
        m, pdir = run["_m"], run["_pdir"]
        jid, n = m["job"], m["file_n"]
        jdir = pdir / "jobs" / jid
        mp4 = jdir / f"take_{n}.mp4"
        r, pid = self._request(jdir, n)
        notes: list[str] = []
        log_refused = None
        logged = False
        with self._lock_for(pdir.name):
            take = self._new_take(pdir, jid, set(m.get("before") or []), mp4, pid)
            if take is None and mp4.is_file():  # a paid result the ledger does not hold
                args = ["take", str(pdir), jid, "add", str(mp4)]
                if r.usd is not None:
                    args.append(f"--usd={r.usd:g}")
                if pid:
                    args.append(f"--request-id={pid}")
                c, text = self._tool("fp.py", args, **({"m": m} if m.get("queued") else {}))
                said = Cleaner(pdir).text(text)
                take = self._new_take(pdir, jid, set(m.get("before") or []), mp4, pid)
                if c == 0:
                    notes.append(f"desk: take_{n}.mp4 was not in the ledger; the desk registered it: "
                                 + (said[-1] if said else ""))
                elif take is not None or (pid and any(f"request {pid} is already {x}" in text for x in ("version", "take"))):
                    notes.append(f"desk: take_{n}.mp4 was registered meanwhile; nothing added")  # not twice
                    take = take or self._take_by_request(pdir, jid, pid)
                else:
                    notes.append(f"desk: take_{n}.mp4 is not in the ledger and could not be registered: "
                                 + (said[-1] if said else TOOL_FAILED))
            arrived = take is not None and mp4.is_file()
            if arrived and code in (0, None) and m["phase"] == "paid":
                logged, log_refused = self._log_take(pdir, jid, take, m, notes)
            elif arrived and code in (0, None):  # fetched or registered later: the values its paid run kept
                was = m.get("take") or n  # kept under the number it was fetched for, which can have moved since
                kept = read_kept(pdir, jid, was, pid)
                if kept is None:
                    notes.append(NOT_KEPT)
                else:
                    logged, log_refused = self._log_take(pdir, jid, take, kept, notes)
                kp = kept_path(pdir, jid, was)
                if kp.exists():
                    remove_marker(kp)  # used once, or not to be trusted: either way it goes
            elif not arrived and m["phase"] == "paid" and (pid or mp4.is_file() or r.open):
                try:  # a request is, or may be, out there: keep what the director typed until the take is fetched
                    write_kept(pdir, m, pid)
                except OSError:
                    log.exception("the take values of %s %s take %s could not be kept", pdir.name, jid, n)
        if not arrived and code in (0, None):
            notes.append(NO_TAKE)
        self._settle(run, code, take if arrived else None, notes, logged, log_refused, free=marker_path(pdir))

    def _log_take(self, pdir: Path, jid: str, take: dict, v: dict, notes: list) -> tuple[bool, str | None]:
        """One take-log entry from the director's values `v` (a marker or a kept record) at the ledger's price."""
        route = LOG_ROUTE.get(v.get("route"))
        if route is None:
            notes.append(f"desk: no take log entry: the take log has no rates for {v.get('route')}")
            return False, None
        args = ["log", str(pdir), "add", "--job", jid, "--label", v.get("label") or "test",
                "--take", str(take["n"]), "--seconds", gnum(float(v["seconds"])), "--res", str(v["res"]),
                "--guide", gnum(float(v["guide"])), "--route", route]
        if v.get("changed"):
            args.append(f"--changed={v['changed']}")
        usd = finite_num(take.get("usd"))
        if usd is not None and usd >= 0:
            args.append(f"--usd={usd:g}")
        c, text = self._tool("takes.py", args)
        if c == 0:
            return True, None
        said = Cleaner(pdir).text(text)
        refused_line = (said[-1] if said else TOOL_FAILED).removeprefix("error: ")
        notes.append("desk: the take log entry was refused: " + refused_line)
        return False, refused_line

    def _settle(self, run: dict, code, take, notes, logged=False, log_refused=None, free: Path | None = None) -> None:
        m, pdir = run["_m"], run["_pdir"]
        jdir = pdir / "jobs" / m["job"]
        arrived = take is not None and (jdir / f"take_{m['file_n']}.mp4").is_file()
        resume_id, unanswered = None, False
        if not arrived:
            _, pid = self._request(jdir, m["file_n"])
            try:
                if pid and any(u["request_id"] == pid and not u["on_disk"]
                               for u in self._unfinished(pdir, include_live=True)):
                    resume_id = pid
                unanswered = any((u["job"], u["take"]) == (m["job"], m["file_n"])
                                 for u in self._unanswered(pdir, include_live=True))
            except Exception:
                log.exception("unfinished requests of %s", pdir.name)
        self._add(run, None, notes)
        self._end(run, {"exit": code, "ended": run["ended"] or utc(),
                        "state": "done" if arrived and code in (0, None) else "failed",
                        "take": take.get("n") if arrived else None, "usd": finite_num(take.get("usd")) if arrived else None,
                        "logged": logged, "log_refused": log_refused, "resume_id": resume_id, "unanswered": unanswered}, free)

    def _end(self, run: dict, ended: dict, free: Path | None, took: list[float] | None = None) -> None:
        """A run is over: its time is kept, the queue is told and its place (the marker `free`) goes, and only then does it
        read as ended. Until the marker goes every desk sees the run as going; a press on an ended run finds the place free."""
        over = {**run, **ended}
        self._keep_time(over) if took is None else self._keep_each(over, took)
        self._tell(self.on_end, over)
        if free:
            remove_marker(free)
        with self._guard:
            run.update(ended)
        self._tell(self.on_free, over)

    def _take_by_request(self, pdir: Path, jid: str, pid: str | None) -> dict | None:
        if not pid:
            return None
        jb = cut.job_of(self._ledger(pdir).data, jid)[1]
        return cut.take_of_request(jb, pid) if jb else None

    def _new_take(self, pdir: Path, jid: str, before: set, mp4: Path, pid: str | None) -> dict | None:
        L = self._ledger(pdir)
        jb = cut.job_of(L.data, jid)[1]
        if jb is None:
            return None
        new = [t for t in jb["takes"] if isinstance(t.get("n"), int) and t["n"] not in before]
        target = os.path.normcase(str(mp4.resolve()))
        for t in new:
            if (pid and t.get("request_id") == pid) or (
                    isinstance(t.get("path"), str)
                    and os.path.normcase(str(fp.abs_path(L, t["path"]).resolve())) == target):
                return t
        return None

    # ------------------------------------------------------------------ the local render and the review: quotes
    def _gate_tool(self, project, refusal: str) -> Path:
        if in_panel():
            raise RunError(403, refusal)
        return self._pdir(project)

    def _dry(self, script: str, args: list[str]) -> tuple[int, str]:
        """A tool's dry run (sends nothing, writes nothing): its exit code and its whole output."""
        cmd = [self.python, str(self.tools_dir / script), *args]
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=DRY_TIMEOUT_S, cwd=str(ROOT),
                               stdin=subprocess.DEVNULL, env=self._env(), creationflags=self._quiet())
        except subprocess.TimeoutExpired:
            raise RunError(409, f"the dry run did not finish in {DRY_TIMEOUT_S} s")
        text = r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
        if usage_error(r.returncode, text):
            log.error("%s refused the desk's arguments %s: %s", script, args, text.strip()[-2000:])
            raise RunError(500, TOOL_FAILED)
        if r.returncode != 0 or "Traceback (most recent call last)" in text:
            log.info("%s dry run exited %s: %s", script, r.returncode, text.strip()[-2000:])
        return r.returncode, text

    @staticmethod
    def _refusal(clean: list[str]) -> str:
        said = next((x.strip() for x in reversed(clean) if x.strip()), "")
        return said.removeprefix("error: ") or TOOL_FAILED

    def _tool_quote(self, store: dict, key: str, quote, message: str) -> dict:
        """The project's live quote in `store` named by `quote` (not consumed), or RunError 410."""
        with self._guard:
            q = store.get(key)
            if (not isinstance(quote, str) or q is None
                    or not hmac.compare_digest(q["id"].encode(), quote.encode("utf-8", "replace"))):
                raise RunError(410, message)
            if time.monotonic() >= q["expires"]:
                del store[key]
                raise RunError(410, message)
            return q

    def _use_quote(self, store: dict, key: str, q: dict, message: str) -> None:
        with self._guard:
            if store.get(key) is not q:
                raise RunError(410, message)
            del store[key]

    def _local_args(self) -> list[str]:
        return [f"{flag}={v}" for flag, v in (("--h3-render", self.h3_render), ("--comfy", self.comfy)) if v]

    def _local_dir(self, pdir: Path, job, L: fp.Ledger | None = None) -> Path:
        if not isinstance(job, str) or not NAME_RE.fullmatch(job):
            raise RunError(409, "that is not a take of this project")
        L = L or self._ledger(pdir)
        jb = next((j for s in L.data.get("scenes", []) for j in s.get("jobs", []) if j.get("id") == job), None)
        if jb is None:
            raise RunError(409, f"there is no take {job} in this project")
        if jb.get("archived"):
            raise RunError(409, fp.ARCHIVED)
        if outside := fp.outside_prompt(L, jb):
            raise RunError(409, outside)
        return job_folder(pdir, L, jb)

    @staticmethod
    def _package_facts(jdir: Path) -> dict:
        try:
            pkg = json.loads((jdir / "package.json").read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            pkg = None
        pkg = pkg if isinstance(pkg, dict) else {}
        h3 = pkg.get("h3") if isinstance(pkg.get("h3"), dict) else {}
        cont = pkg.get("continuity") if isinstance(pkg.get("continuity"), dict) else {}
        chain = cont.get("mode") == "chain"
        text = lambda x: x if isinstance(x, str) else None  # noqa: E731
        return {"target": text(pkg.get("target")), "grade": text(pkg.get("grade")),
                "mode": "chain" if chain else text(h3.get("mode")), "chain": chain,
                "pixels": f"{h3.get('width')}x{h3.get('height')}", "frames": h3.get("frames"), "steps": h3.get("steps"),
                "size": ", ".join(str(x) for x in (
                    f"{h3['duration_s']} s" if h3.get("duration_s") else None, "chain" if chain else h3.get("mode"),
                    f"{h3['width']}x{h3['height']}" if h3.get("width") and h3.get("height") else None,
                    f"{h3['frames']} frames a segment" if chain and h3.get("frames") else None,
                    f"{len(cont['segments'])} segments" if chain and isinstance(cont.get("segments"), list) else None,
                    f"{h3['steps']} steps" if h3.get("steps") else None) if x) or "a render"}

    @staticmethod
    def _package_settings(jdir: Path) -> str:
        """A hash of what package.json sets beside its files and the words that change with every compile."""
        try:
            pkg = json.loads((jdir / "package.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return "none"
        return digest({k: pkg.get(k) for k in ("target", "duration_s", "h3", "continuity")}) if isinstance(pkg, dict) else "none"

    def _local_mark(self, pdir: Path, jdir: Path, sends: dict | None) -> dict:
        """Everything a render of the job is made from, as shown_mark has it of a paid take."""
        s = sends or {"prompt": None, "files": []}
        pr = s["prompt"] or {}
        called = fp.named_in(pdir, fp.files_.named(pdir, pr["path"]).file) if pr.get("path") and pr.get("exists") else {}
        return {"the prompt": str(pr.get("sha1_now")), **({"the names and lines in the prompt": digest(called)} if called else {}),
                "the render's settings": self._package_settings(jdir),
                **{f"{x['role']} {i}, {x['path']}": str(x["sha1_now"]) for i, x in enumerate(s["files"], 1)}}

    def part_view(self, L: fp.Ledger, sc: dict, jb: dict) -> dict:
        """What can be made again of a chained take: {time, parts: [{k, from: the version whose other parts are kept, or null, why_not}]}. The kept
        files are only looked for here; the press reads them."""
        s, rows = targets.settings_now(L, jb), []
        for k in range(1, len((jb.get("h3") or {}).get("segments") or []) + 1):
            try:
                rows.append({"k": k, "from": fp.part_again(L, sc, jb, k, whole=False)["n"], "why_not": None})
            except fp.UserError as e:
                rows.append({"k": k, "from": None, "why_not": f"{str(e)[:1].upper()}{str(e)[1:]}."})
        return {"time": self._part_time(part_size(s["h3_size"], s["frames_per_segment"], s["steps"])), "parts": rows}

    def _part_time(self, size: str) -> str:
        """What one part took before: a whole take's time says nothing about it."""
        return run_times.said([r for r in self.times() if r["size"] == size], "local", self.local_kind(), size)

    def _local_prepare(self, project: str, job, mark, part=None, seed=None, queued: bool = False) -> dict:
        if part is not None and (not _int(part) or part < 1) or seed is not None and (part is None or not _int(seed) or not 0 <= seed < 2 ** 48):
            raise RunError(400, "that is not a part of the take, or not a seed")
        pdir = self._gate_tool(project, LOCAL_IN_PANEL)
        with self._op:
            with self._guard:
                self._local_quotes.pop(self._quote_key(pdir, queued), None)  # a new prepare ends the old quote
            self._reconcile()
            self._refuse_if_busy()
        jdir = self._local_dir(pdir, job)
        stuck = self._write_package(pdir, job)
        if stuck:
            raise RunError(409, stuck[0], stuck)
        g = self._job_gate(pdir, jdir)  # h3_run's own gate reads the same: fp.run_gate(job_dir)
        if not g["gate"]["ok"]:
            raise RunError(409, g["gate"]["line"])
        rev, pkg_sha = sha1(pdir / fp.LEDGER), sha1(jdir / "package.json")
        facts, again = self._package_facts(jdir), []
        if part is not None:
            facts["size"] = part_size(facts["pixels"], facts["frames"], facts["steps"])
            again = [f"--part={part}", f"--from={self._part_from(pdir, job, part)}"]
        code, text = self._dry("h3_run.py", [str(jdir), *self._local_args(), *again])
        clean = Cleaner(pdir).text(text)
        if code != 0:
            raise RunError(409, self._refusal(clean))
        problems = [x.strip()[len("blocked: "):] for x in clean if x.strip().startswith("blocked: ")]
        if problems:
            raise RunError(409, f"{len(problems)} problem(s) block this render", problems)
        canvas = comfy_canvas.read(comfy_canvas.address(self))
        out = {"job": job, "target": facts["target"], "grade": facts["grade"], "mode": facts["mode"], "lines": clean,
               "problems": canvas["lines"], **writes_fields(pdir, text, "version"), "sends": g["sends"], "gate_line": g["gate"]["line"],
               "notices": g["notices"], "time": self._part_time(facts["size"]) if again else self.time_said("local", facts["size"], self.local_kind())}
        sent = {**self._local_mark(pdir, jdir, g["sends"]), CANVAS_MARK: digest([canvas["id"], canvas["holds"], canvas["lines"]]),
                NOTICES_MARK: digest(g["notices"])}
        changed = self.not_as_shown(mark, sent)
        changed = [x for x in changed if not x.startswith(NOTICES_MARK)] or changed  # said only when nothing else says it
        out |= {"mark": sent, "changed": changed}
        q = {"id": secrets.token_urlsafe(24), "job": job, "dir": jdir, "rev": rev, "pkg": pkg_sha,
             "size": facts["size"], "canvas": canvas["id"], "unread": canvas["holds"] is None, "again": again, "part": part, "seed": seed,
             "expires": time.monotonic() + LOCAL_QUOTE_S}
        with self._op:
            self._reconcile()
            self._refuse_if_busy()  # a render began while this one was checking
            with self._guard:
                self._local_quotes[self._quote_key(pdir, queued)] = q
        return {"quote": q["id"], "expires_s": LOCAL_QUOTE_S, **out}

    def _local_start(self, project: str, quote, confirm, queued: bool = False) -> dict:
        pdir = self._gate_tool(project, LOCAL_IN_PANEL)
        key, slot, gone = pdir.name, self._quote_key(pdir, queued), "that is not a live render quote: prepare the render again"
        canvas = comfy_canvas.read(comfy_canvas.address(self))  # asked again: a quote holds for ten minutes
        with self._op:
            q = self._tool_quote(self._local_quotes, slot, quote, gone)
            if not isinstance(confirm, str) or confirm != q["job"]:
                raise RunError(400, f"confirm with the take id, {q['job']}")
            if sha1(pdir / fp.LEDGER) != q["rev"] or sha1(q["dir"] / "package.json") != q["pkg"]:
                with self._guard:
                    self._local_quotes.pop(slot, None)
                raise RunError(409, "the ledger or the package changed since the dry run: prepare the render again")
            lost = comfy_canvas.lost(canvas, q["canvas"], q["unread"], "render")
            if q["again"] and not canvas["reachable"]:  # the run would refuse too, but after the seed was changed
                lost = "ComfyUI does not answer. Start it, then make the part."
            if lost:
                with self._guard:
                    self._local_quotes.pop(slot, None)
                raise RunError(409, lost)
            g = self._job_gate(pdir, q["dir"])
            if not g["gate"]["ok"]:
                raise RunError(409, g["gate"]["line"])
            self._reconcile()
            self._refuse_if_busy()
            self._use_quote(self._local_quotes, slot, q, gone)
            with self._lock_for(key):
                m = {**self._tool_marker(pdir, "local", job=q["job"], size=q["size"]), **self._from_queue(queued)}
                self._reserve(pdir, m)  # the render slot, shared with the paid take
                change = self._new_seed(pdir, m, q) if q["again"] else None
                run = self._launch_tool(pdir, m, "h3_run.py", [
                    str(q["dir"]), *self._local_args(), *q["again"], f"--stop-file={stop_path(pdir, m)}", "--go"])
        return {"ok": True, "run": self._locked_snapshot(run), **({"change": change} if change else {})}

    def _part_from(self, pdir: Path, job: str, part: int) -> int:
        """The version whose other parts are kept, its files read; RunError: none, and why."""
        L = self._ledger(pdir)
        sc, jb = cut.job_of(L.data, job)
        try:
            return fp.part_again(L, sc, jb, part)["n"]
        except fp.UserError as e:
            raise RunError(409, f"{str(e)[:1].upper()}{str(e)[1:]}.")

    def _new_seed(self, pdir: Path, m: dict, q: dict) -> dict | None:
        """Part q["part"] gets its new seed, one change of the ledger, and the package is written with it: {"n": the change}. The run's place is
        taken already, so a second press changes nothing; it is given back when this fails."""
        try:
            L = self._ledger(pdir)
            sc, _ = cut.job_of(L.data, q["job"])
            before = fp.history(L.data)[0]["n"]
            code, text = self._tool("fp.py", ["job", str(pdir), sc["id"], "segment", q["job"], "again", str(q["part"]), q["again"][1],
                                              *([f"--seed={q['seed']}"] if q["seed"] is not None else [])])
            if code != 0:
                raise RunError(409, self._refusal(Cleaner(pdir).text(text)))
            n = fp.history(self._ledger(pdir).data)[0]["n"]
            if stuck := self._write_package(pdir, q["job"]):
                raise RunError(409, stuck[0], stuck)
            return {"n": n} if n != before else None  # the seed was a new one already
        except BaseException:
            remove_marker(marker_path(pdir))
            with self._guard:
                self._watching.discard(m["run_id"])
            raise

    def _still_prepare(self, project: str, entry, mark, many=None, like=None, film=None) -> dict:
        """mark: what the page showed (pictures.mark). One press is enough only for that; anything else is shown first. entry ALL: every
        picture that is wanted (of `film`), as one run; ROUGH: a rough still of every shot of `film` without a picture."""
        pdir = self._gate_tool(project, STILL_IN_PANEL)
        if entry in LISTS and (film or entry == ALL) and many is None and like is None and (film is None or isinstance(film, str) and re.fullmatch(r"f\d{1,6}", film)):
            pass
        elif not isinstance(entry, str) or not re.fullmatch(r"r\d{1,9}", entry):
            raise RunError(409, "that is not a library entry")
        if many is not None and (not _int(many) or not 1 <= many <= fp.pictures.MOST):
            raise RunError(400, f"one press makes 1 to {fp.pictures.MOST} pictures")
        if like is not None and (not _int(like) or like < 1):
            raise RunError(400, "that is not a version to choose from")
        with self._op:
            with self._guard:
                self._still_quotes.pop(pdir.name, None)
            self._reconcile()
            self._refuse_if_busy()
        rev = sha1(pdir / fp.LEDGER)
        if entry in LISTS:
            return self._all_prepare(pdir, mark, film, rev, entry)
        x = next((x for x in fp.library_of(self._ledger(pdir).data) if x.get("id") == entry), None)
        if x and stills.away(x.get("route")):
            return self._sent_prepare(pdir, entry, x["route"], mark, many, like, rev)
        args = [str(pdir), entry, *([f"--comfy={self.comfy}"] if self.comfy else []),
                *([f"--n={many}"] if many else []), *([f"--like={like}"] if like else [])]
        code, text = self._dry("still_run.py", args)
        clean = Cleaner(pdir).text(text)
        if code != 0:
            raise RunError(409, self._refusal(clean))
        problems = [x.strip()[len("blocked: "):] for x in clean if x.startswith("  blocked: ")]
        if problems:
            raise RunError(409, problems[0], problems[1:])
        facts = json.loads(next(x for x in text.split("\n") if x.startswith("facts: "))[len("facts: "):])
        size = fp.looks.sized(facts["settings"], bool(facts["edit"]), bool(facts["start"]))
        canvas = comfy_canvas.read(comfy_canvas.address(self))
        warns = canvas["lines"] if canvas["reachable"] else ["ComfyUI does not answer. Start it, then make the picture."]
        took = run_times.longest(self.times(), "still", self.still_kind(), size)
        q = {"id": secrets.token_urlsafe(24), "entry": entry, "rev": rev, "size": size, "canvas": canvas["id"],
             "unread": canvas["holds"] is None, "n": facts["n"] if facts["choose"] else None,
             "args": [*args, f"--seed={facts['seed']}"], "expires": time.monotonic() + LOCAL_QUOTE_S}
        with self._guard:
            self._still_quotes[pdir.name] = q
        return {"quote": q["id"], "expires_s": LOCAL_QUOTE_S, "entry": entry, **facts,
                "comfy": next((x[len("comfyui: "):] for x in clean if x.startswith("comfyui: ")), None),
                **writes_fields(pdir, text, "picture"), "problems": warns, "changed": mark is not None and mark != facts["mark"],
                "one_press": one_press(mark == facts["mark"], warns, took and took * facts["n"]),
                "time": self.time_said("still", size, self.still_kind()) + (
                    f"; {facts['n']} of them at most {run_times.words(took * facts['n'])}" if took and facts["n"] > 1 else "")}

    def _sent_prepare(self, pdir: Path, entry: str, route: str, mark, many, like, rev) -> dict:
        """The same for a picture that is made elsewhere (picture_send.py). One that costs money is never started by one press: its price
        and what is sent are shown first, and Start is the go for them. One on a plan is, as one on this PC."""
        if like is not None:
            raise RunError(409, "A variation of a picture is made on this PC only.")
        model = stills.away(route)
        plan = model.how == stills.PLAN
        script = "picture_send.py" if plan else self.picture_runner or "picture_send.py"
        kind = self.reviewer_kind() if plan else self.sent_kind()  # a plan's program is the reviewer's
        args = [str(pdir), entry, *([f"--n={many}"] if many else []), *([f"--tool={self.reviewer_tool}"] if plan and self.reviewer_tool else [])]
        code, text = self._dry(script, args)
        clean = Cleaner(pdir).text(text)
        if code != 0:
            raise RunError(409, self._refusal(clean))
        problems = [x.strip()[len("blocked: "):] for x in clean if x.startswith("  blocked: ")]
        if problems:
            raise RunError(409, problems[0], problems[1:])
        if not plan and kind == "none":
            raise RunError(409, "This desk is set up to make nothing that costs money.")
        facts = json.loads(next(x for x in text.split("\n") if x.startswith("facts: "))[len("facts: "):])
        size = model.sized(facts["size"], len(facts["references"]))
        q = {"id": secrets.token_urlsafe(24), "entry": entry, "rev": rev, "size": size, "script": script, "kind": kind, "paid": facts["paid"], "n": facts["n"] if facts["choose"] else None,
             "args": [*args, f"--sends={facts['sends']}"], "expires": time.monotonic() + LOCAL_QUOTE_S}
        if not facts["open"] or facts["bring"]:
            with self._guard:
                self._still_quotes[pdir.name] = q
        took = run_times.longest(self.times(), "still", kind, size)
        return {"quote": q["id"], "expires_s": LOCAL_QUOTE_S, "entry": entry, **facts, **writes_fields(pdir, text, "picture"), "problems": [],
                "changed": mark is not None and mark != facts["mark"], "one_press": plan and one_press(mark == facts["mark"], [], took and took * facts["n"]),
                "time": self.time_said("still", size, kind)}

    def _all_prepare(self, pdir: Path, mark, film, rev, entry: str = ALL) -> dict:
        """The same for one of LISTS (wanted_run.py): everything that is wanted and costs nothing, or the rough stills."""
        args = [str(pdir), *(["--rough"] if entry == ROUGH else []), *([f"--film={film}"] if film else []), *([f"--comfy={self.comfy}"] if self.comfy else []),
                *([f"--tool={self.reviewer_tool}"] if self.reviewer_tool else [])]
        code, text = self._dry("wanted_run.py", args)
        clean = Cleaner(pdir).text(text)
        if code != 0:
            raise RunError(409, self._refusal(clean))
        problems = [x.strip()[len("blocked: "):] for x in clean if x.startswith("  blocked: ")]
        if problems:
            raise RunError(409, problems[0])
        facts = json.loads(next(x for x in text.split("\n") if x.startswith("facts: "))[len("facts: "):])
        kinds, canvas, warns = {stills.LOCAL: self.still_kind(), stills.PLAN: self.reviewer_kind()}, None, []
        here = sum(x["how"] == stills.LOCAL for x in facts["make"])
        if here:
            canvas = comfy_canvas.read(comfy_canvas.address(self))
            warns = canvas["lines"] if canvas["reachable"] else [
                f"ComfyUI does not answer. Start it first, or {'the picture' if here == 1 else f'the {here} pictures'} of this PC will be left out."]
        q = {"id": secrets.token_urlsafe(24), "entry": entry, "rev": rev, "size": None, "script": "wanted_run.py", "kind": self.still_kind(), "paid": False,
             "n": facts["n"], "kinds": kinds, "args": [*args, f"--mark={facts['mark']}"], "expires": time.monotonic() + LOCAL_QUOTE_S,
             **({"canvas": canvas["id"], "unread": canvas["holds"] is None} if canvas and canvas["reachable"] else {})}
        with self._guard:
            self._still_quotes[pdir.name] = q
        took, said = self.list_time(facts["make"])
        return {"quote": q["id"], "expires_s": LOCAL_QUOTE_S, "entry": entry, "list": facts["make"], "left": facts["left"], "n": facts["n"], "mark": facts["mark"],
                "paid": False, **writes_fields(pdir, text, "pictures"), "problems": warns, "changed": mark is not None and mark != facts["mark"],
                "one_press": took is not None and one_press(mark == facts["mark"], warns, took), "time": said}

    def list_time(self, make: list[dict]) -> tuple[float | None, str]:
        """(seconds of a whole list, by the longest past run like each; None when one of them has none), and that in words."""
        rows, kinds = self.times(), {stills.LOCAL: self.still_kind(), stills.PLAN: self.reviewer_kind()}
        took = [run_times.longest(rows, "still", kinds[x["how"]], x["size"]) for x in make]
        known = [t for t in took if t is not None]
        if not known:
            return None, run_times.NONE
        words = f"at most {run_times.words(sum(known))}, by past runs"
        return (sum(known), words) if len(known) == len(took) else (None, f"{words}, for {len(known)} of them; none like the other {len(took) - len(known)} yet")

    def still_not_made(self, project: str, entry, take) -> dict:
        """The director looked at the provider's page: this picture was not made. Its request is closed, and another can be asked for."""
        pdir = self._gate_tool(project, STILL_IN_PANEL)
        if not isinstance(entry, str) or not re.fullmatch(r"r\d{1,9}", entry) or not _int(take, 1):
            raise RunError(400, "that is not a picture that was asked for")
        with self._op:
            self._reconcile()
            with self._lock_for(pdir.name):
                try:
                    if not store.clear(store.of_picture(pdir, entry), take):
                        raise RunError(409, NOT_OPEN)
                except fp.UserError as e:  # its run still waits, or its record cannot be opened now
                    raise RunError(409, str(e))
        return {"ok": True}

    def _still_start(self, project: str, quote, confirm, shot=None) -> dict:
        """shot: the one whose own press this is: the picture goes onto it, also over a real one. It is said to this one run and kept nowhere."""
        pdir = self._gate_tool(project, STILL_IN_PANEL)
        key, gone = pdir.name, "that is not a live quote for a picture: prepare it again"
        first = self._tool_quote(self._still_quotes, key, quote, gone)
        sent, here = "script" in first, "canvas" in first
        canvas = None if not here else comfy_canvas.read(comfy_canvas.address(self))  # asked again: a quote holds for ten minutes
        with self._op:
            q = self._tool_quote(self._still_quotes, key, quote, gone)
            if not isinstance(confirm, str) or confirm != q["entry"]:
                raise RunError(400, f"confirm with what was prepared, {q['entry']}")
            if shot is not None and (not isinstance(shot, str) or not fp.ID_RE.fullmatch(shot) or q["entry"] in LISTS or q["n"]):
                raise RunError(400, "only one picture for one shot goes onto that shot")
            if sha1(pdir / fp.LEDGER) != q["rev"]:
                with self._guard:
                    self._still_quotes.pop(key, None)
                raise RunError(409, "the project changed since this was prepared: prepare the picture again")
            lost = None if not here else comfy_canvas.lost(canvas, q["canvas"], q["unread"], "picture")
            if lost:
                with self._guard:
                    self._still_quotes.pop(key, None)
                raise RunError(409, lost)
            self._reconcile()
            self._refuse_if_busy()
            self._use_quote(self._still_quotes, key, q, gone)
            with self._lock_for(key):
                m = self._tool_marker(pdir, "still", key=f"library:{q['entry']}", size=q["size"], n=q["n"],
                                      runner=q["kind"] if sent else None)
                if sent:
                    m["away"], m["paid"] = q["entry"] not in LISTS, q["paid"]
                    if q["entry"] in LISTS:
                        m["kinds"] = q["kinds"]
                self._reserve(pdir, m)  # the render slot: one GPU, and one thing that is paid for at a time
                run = self._launch_tool(pdir, m, q["script"] if sent else "still_run.py", [
                    *q["args"], *([f"--onto={shot}"] if shot else []), f"--rev={q['rev']}", f"--stop-file={stop_path(pdir, m)}", "--go"])
        return {"ok": True, "run": self._locked_snapshot(run)}

    def still_stop(self, project: str, entry) -> dict:
        """Ask the picture that is being made for this entry to stop: its tool sees the file, takes its own job out of
        ComfyUI and ends. The process itself is never killed."""
        pdir = self._gate_tool(project, STILL_IN_PANEL)
        return self._ask_stop(pdir, "still", "key", f"library:{entry}", "no picture is being made for this entry")

    def local_stop(self, project: str, job) -> dict:
        """Ask the local render of this job to stop, the same way."""
        return self._ask_stop(self._gate_tool(project, LOCAL_IN_PANEL), "local", "job", job, "no render of this take is going")

    # ------------------------------------------------------------------ an H3 run made by hand in ComfyUI (comfy_hand.py)
    def _by_hand(self, pdir: Path, job, *act: str, jdir: Path | None = None) -> dict:
        """One act of comfy_hand.py on a job; its facts. A refusal is the tool's own sentence."""
        try:
            code, text = self._tool("comfy_hand.py", [str(jdir or self._local_dir(pdir, job)), *act, *self._hand_args()], timeout=600)
        except subprocess.TimeoutExpired:
            raise RunError(409, "ComfyUI did not answer in time")
        rows = text.splitlines()
        if code == 0 and (facts := next((x[len("facts: "):] for x in reversed(rows) if x.startswith("facts: ")), None)):
            return json.loads(facts)
        said = next((x[len("error: "):] for x in reversed(rows) if x.startswith("error: ")), None)
        if code != 1 or not said:
            raise ValueError(f"comfy_hand.py {act[0]} ended with {code}")
        log.info("%s %s %s: %s", pdir.name, job, act[0], text.strip()[-3000:])
        raise RunError(409, sentence(" ".join(Cleaner(pdir).text(said))))

    def _hand_args(self) -> list[str]:
        return [f"{flag}={v}" for flag, v in (("--comfy", self.comfy), ("--output", self.comfy_output)) if v]

    def comfy_export(self, project: str, job) -> dict:
        """The run's own graph and pictures put into ComfyUI: {folder, name, pictures}. Nothing is queued there."""
        pdir = self._gate_tool(project, LOCAL_IN_PANEL)
        return self._caught("the workflow could not be made", self._export, pdir, job)

    def _export(self, pdir: Path, job) -> dict:
        self._local_dir(pdir, job)
        if stuck := self._write_package(pdir, job):
            raise RunError(409, stuck[0], stuck[1:])
        return {"ok": True, **self._by_hand(pdir, job, "export")}

    def comfy_workflow(self, project: str, job) -> tuple[str, bytes]:
        """(file name, bytes) of the workflow comfy_export would put into ComfyUI. Nothing is put there, and nothing is queued."""
        pdir = self._gate_tool(project, LOCAL_IN_PANEL)
        return self._caught("the workflow could not be made", self._workflow, pdir, job)

    def _workflow(self, pdir: Path, job) -> tuple[str, bytes]:
        jobs = (pdir / "jobs").resolve()  # the folder itself may not be there yet, and an archived take has its workflow too
        if not isinstance(job, str) or not NAME_RE.fullmatch(job) or cut.job_of(self._ledger(pdir).data, job)[1] is None \
                or (jdir := (jobs / job).resolve()).parent != jobs:
            raise RunError(404, "that is not a take of this world")
        with tempfile.TemporaryDirectory(prefix="barsheet_workflow_") as tmp:
            to = Path(tmp) / "workflow.json"
            self._by_hand(pdir, job, "workflow", str(to), jdir=jdir)
            return f"{pdir.name}_{job}_h3_workflow.json", to.read_bytes()

    def comfy_found(self, project: str, job) -> dict:
        """The videos the run's workflow made in ComfyUI that are no takes yet: {videos: [{name, bytes, at}]}."""
        pdir = self._gate_tool(project, LOCAL_IN_PANEL)
        return {"videos": self._caught("ComfyUI's videos could not be read", self._by_hand, pdir, job, "found")["videos"]}

    def comfy_bring(self, project: str, job, name=None, file: str | None = None, move: bool = False) -> dict:
        """A video as the run's next take: one of comfy_found by its name, or `file`; with move it leaves its place once it
        is the take. -> {take, prompt: the words it was made with when they are not the run's, known}."""
        pdir = self._gate_tool(project, LOCAL_IN_PANEL)
        return self._caught("the video could not be brought in", self._bring, pdir, job, name, file, move)

    def _bring(self, pdir: Path, job, name, file: str | None, move: bool) -> dict:
        with self._op, self._lock_for(pdir.name):  # no render of this run starts meanwhile
            if any(p.name == pdir.name and m.get("job") == job for p, m in self._present()):  # it has the next take's number
                raise RunError(409, "A render of this take is going. Bring the video in when it has ended.")
            return {"ok": True, **self._by_hand(pdir, job, "bring", file or f"--made={name}", *(["--move"] if move else []))}

    def own_bring(self, project: str, job, file: str, usd: float | None = None, move: bool = False) -> dict:
        """The director's own video as the next take of a run of any model; usd: what they say it cost. -> {take}."""
        pdir = self._gate_tool(project, LOCAL_IN_PANEL)
        return self._caught("the video could not be brought in", self._bring_own, pdir, job, file, usd, move)

    def _bring_own(self, pdir: Path, job, file: str, usd: float | None, move: bool) -> dict:
        L, jobs = self._ledger(pdir), (pdir / "jobs").resolve()
        if not any(jb["id"] == job for sc in L.data["scenes"] for jb in sc["jobs"]) or (jdir := (jobs / job).resolve()).parent != jobs:
            raise RunError(409, "that is not a take of this world")
        with self._op, self._lock_for(pdir.name):  # no run of it starts meanwhile
            if any(p.name == pdir.name and m.get("job") == job for p, m in self._present()):  # it has the next take's number
                raise RunError(409, "This take is being made now. Bring your video in when that has ended.")
            facts = self._by_hand(pdir, job, "bring", file, "--own", *([f"--usd={usd}"] if usd else []), *(["--move"] if move else []), jdir=jdir)
        return {"ok": True, "take": facts["take"]}

    @staticmethod
    def _caught(generic: str, fn, *args) -> dict:
        try:
            return fn(*args)
        except RunError:
            raise
        except Exception:
            log.exception(generic)
            raise RunError(500, generic)

    def _ask_stop(self, pdir: Path, phase: str, field: str, value, none: str) -> dict:
        m = next((m for p, m in self._present() if p.name == pdir.name and usable(m) and m.get("phase") == phase
                  and m.get(field) == value), None)
        if m is None:
            raise RunError(409, none)
        try:
            stop_path(pdir, m).touch()
        except OSError:
            log.exception("the stop of %s could not be written", m["log"])
            raise RunError(500, "the stop could not be passed on; stop the job in ComfyUI")
        return {"ok": True}

    def _review_prepare(self, project: str, key, file, brief, quotes: dict | None = None, more: list[str] | None = None) -> dict:
        """quotes: where the quote is kept, the director's by default; a review on arrival has its own, and more: what it
        adds to the command."""
        quotes = self._review_quotes if quotes is None else quotes
        pdir = self._gate_tool(project, REVIEW_IN_PANEL)
        if not isinstance(key, str) or len(key) > 160 or re.search(r"[\x00-\x1f\x7f]", key):
            raise RunError(409, "that is not an item the desk can send for review")
        if not KEY_RE.fullmatch(key):
            raise RunError(409, NO_ITEM + key)
        if file is not None and (not isinstance(file, str) or not file.strip() or len(file) > FILE_ARG_MAX
                                 or re.search(r"[\x00-\x1f\x7f]", file)):
            raise RunError(400, "that is not a file of the item")
        if brief not in BRIEF_KINDS:
            raise RunError(400, f"the brief is one of {', '.join(BRIEF_KINDS)}")
        with self._op:
            with self._guard:
                quotes.pop(pdir.name, None)
            self._reconcile()
            if read_marker(review_marker_path(pdir)) is not None:
                raise RunError(409, REVIEW_BUSY)
        args = [str(pdir), key, f"--brief={brief}", *([f"--file={file}"] if file else []),
                *([f"--reviewer-tool={self.reviewer_tool}"] if self.reviewer_tool else []), *(more or [])]
        code, text = self._dry("review_run.py", args)
        clean = Cleaner(pdir).text(text)
        if code != 0:
            said = self._refusal(clean)
            if code == 1 and UNKNOWN_ITEM.match(said):  # the tool's own line stays in the desk's log
                log.info("review prepare %s %s: %s", pdir.name, key, said)
                raise RunError(409, NO_ITEM + key)
            raise RunError(409, said)
        raw = text.splitlines()
        w = max(i for i, x in enumerate(raw) if x == "would send:")  # the tool's own: a prompt in the brief may say it too
        told = "\n".join(raw[w + 1:])  # what the tool says after the brief, every line whole
        problems = [x[len("  blocked: "):] for x in Cleaner(pdir).text(told) if x.startswith("  blocked: ")]
        if problems:
            raise RunError(409, "This cannot go to Gemini yet:", [sentence(RUN_HINT.sub("", x)) for x in problems])
        b = next(i for i, x in enumerate(raw) if re.fullmatch(r"brief(?: \([a-z]+\))?:", x))  # "brief (review):"
        brief_text = "\n".join(raw[b + 1:w])
        expect = next((x[len("expect: "):] for x in reversed(raw) if x.startswith("expect: ")), "")
        if not re.fullmatch(r"[0-9a-f]{12}", expect):
            raise ValueError("review_run.py's dry run did not print its expect line")
        files = []
        tail = Cleaner(pdir, limit=None).text(told)
        for x in tail:
            hit = FILE_LINE.match(x)
            if not hit:
                break
            try:  # the tool prints MB to one decimal: the bytes come from the file
                src = files_.named(pdir, hit.group(1))
                n = src.file.stat().st_size if isinstance(src, files_.WorldPath) and src.file.is_file() else None
            except (OSError, files_.NotAPath):
                n = None
            size = size_text(n)
            if n is None:  # a file the desk does not look at (outside the project): the tool's own figure
                n = round(float(hit.group(2)) * 1e6)
                size = size_text(n) if n else UNDER_TENTH
            how, _, shows = hit.group(4).partition("; ")
            files.append({"name": hit.group(1), "bytes": n, "size": size, "mb": n / 1e6,
                          "proxy": "proxy" in how, "shows": shows or None}
                         | ({"says": how[len("joined: "):]} if how.startswith("joined: ") else {}))
        cut = ONE_FILE.fullmatch("".join(tail[len(files):][:1]))
        if cut:
            del tail[len(files)]
        if not "".join(tail[len(files):][:1]).startswith((NOT_SENT, SENT_TOO, "command ")):  # never a list with a file missing
            raise ValueError("review_run.py's dry run listed a file the desk could not read")
        not_sent, sent_too = ([x[len(k):] for x in tail[len(files):] if x.startswith(k)] for k in (NOT_SENT, SENT_TOO))
        total = size_text(sum(f["bytes"] for f in files) or None) or (files[0]["size"] if files else None)
        if cut:
            total = f"at most {cut.group(2)}"
        size = f"a whole cut of {cut.group(1)}" if cut else {"arc": "read as a story, ", "describe": "put into words, ", "style": "its art style put into words, ", "layout": "read as a 3D set, ", "shots": "read as scenes and shots, "}.get(brief, "") + (total if files else "no file sent")
        q = {"id": secrets.token_urlsafe(24), "key": key, "brief": brief, "args": [*args, f"--expect={expect}"], "size": size,
             "expires": time.monotonic() + REVIEW_QUOTE_S}
        with self._guard:
            quotes[pdir.name] = q
        return {"quote": q["id"], "expires_s": REVIEW_QUOTE_S, "key": key, "brief": brief_text, "brief_kind": brief,
                "files": files, "cut": cut and {"length": cut.group(1), "most": cut.group(2)}, "not_sent": not_sent, "sent_too": sent_too, "total_bytes": sum(f["bytes"] for f in files),
                "total_size": total, "time": self.time_said("review", size, self.reviewer_kind()),
                **writes_fields(pdir, told, "report")}

    def _review_start(self, project: str, quote, quotes: dict | None = None) -> dict:
        quotes = self._review_quotes if quotes is None else quotes
        pdir = self._gate_tool(project, REVIEW_IN_PANEL)
        key, gone = pdir.name, "that is not a live review quote: prepare the review again"
        with self._op:
            q = self._tool_quote(quotes, key, quote, gone)
            self._reconcile()
            if read_marker(review_marker_path(pdir)) is not None:
                raise RunError(409, REVIEW_BUSY)
            self._use_quote(quotes, key, q, gone)
            m = self._tool_marker(pdir, "review", key=q["key"], size=q["size"], brief=q["brief"])
            self._reserve_slot(pdir, m, REVIEW_BUSY)
            run = self._launch_tool(pdir, m, "review_run.py", [*q["args"], "--go"])
        return {"ok": True, "run": self._locked_snapshot(run)}

    def _review_stop(self, project: str) -> dict:
        """The director's press: end the review that is going here, whichever desk started it. Its marker says it was stopped
        before the process is ended, so the desk that settles it says so too."""
        pdir = self._gate_tool(project, REVIEW_IN_PANEL)
        path = review_marker_path(pdir)
        if read_marker(path) is None:
            raise RunError(409, "no review is going for this project")
        lock = fp.FileLock(path.with_name(REVIEW_LOCK))  # so that no desk settles it, and clears its marker, meanwhile
        if not lock.acquire(5):
            raise RunError(409, "the review is ending already")
        try:
            m = read_marker(path)
            if not usable(m) or m.get("pid") is None or not proc_alive(m["pid"], m.get("created")):
                raise RunError(409, "no review is going for this project")
            write_marker(path, {**m, "stopped": True}, exclusive=False)
            end_tree(m["pid"])
        finally:
            lock.release()
        return {"ok": True}

    # ------------------------------------------------------------------ the voice run
    def _voice_args(self) -> list[str]:
        return [f"{flag}={v}" for flag, v in (("--api", self.voice_api), ("--key-file", self.voice_key_file),
                                              ("--voices-file", self.voices_file)) if v]

    def _voice_prepare(self, project: str, scene, lines, mark) -> dict:
        pdir = self._gate_tool(project, VOICE_IN_PANEL)
        if not isinstance(scene, str) or not NAME_RE.fullmatch(scene):
            raise RunError(409, "that is not a scene of this project")
        if lines is not None and (not isinstance(lines, list) or len(lines) > 200
                                  or not all(isinstance(x, str) and LINE_ID_RE.fullmatch(x) for x in lines)):
            raise RunError(400, "the lines are given by their ids (l01, l02, ...)")
        with self._op:
            with self._guard:
                self._voice_quotes.pop(pdir.name, None)
            self._reconcile()
            if read_marker(slot_path(pdir, "voice")) is not None:
                raise RunError(409, VOICE_BUSY)
        args = [str(pdir), scene, *(["--line", *lines] if lines else []), *self._voice_args()]
        code, text = self._dry("voice_run.py", args)
        clean = Cleaner(pdir).text(text)
        if code != 0:
            raise RunError(409, self._refusal(clean))
        problems = [x.strip()[len("blocked: "):] for x in clean if x.strip().startswith("blocked: ")]
        if problems:
            raise RunError(409, f"{len(problems)} problem(s) block this voice run", problems)
        head = re.search(r"; model (\S+?),", clean[0]) if clean else None
        expect = next((x[len("expect: "):].strip() for x in clean if x.startswith("expect: ")), None)
        total = next((int(h.group(1)) for x in clean if (h := re.match(r"total: (\d+) characters", x))), None)
        if head is None or expect is None or total is None or not re.fullmatch(r"[0-9a-f]{12}", expect):
            raise ValueError("voice_run.py's dry run did not print its header, total or expect line")
        speak = []
        for x in clean:
            hit = SPEAK_LINE.match(x)
            if hit:
                name = hit.group(3)
                speak.append({"id": hit.group(1), "who": hit.group(2),
                              "voice_name": None if name in (None, "name not known") else name,
                              "voice_id": hit.group(4), "chars": int(hit.group(5)),
                              "at_s": float(hit.group(6)) if hit.group(6) else None, "file": hit.group(7)})
        data = self._ledger(pdir).data
        words = {ln["id"]: ln for sc in data["scenes"] if sc["id"] == scene for ln in sc.get("lines") or []}
        sent = {f"line {x['id']} ({x['who']})": digest([words.get(x["id"], {}).get("text"), x["voice_id"], x["at_s"]]) for x in speak}
        for x in speak:
            x["text"] = words.get(x["id"], {}).get("text")
        changed = self.not_as_shown(mark, {**sent, "the voice model": head.group(1), "what is spoken": expect})
        changed = [x for x in changed if not x.startswith("what is spoken")] or changed  # said only when nothing else says it
        skipped = sum(1 for x in clean if re.match(r"  \S+ .+: skipped, current sound ", x))
        left = next((x[len("characters left: "):] for x in clean if x.startswith("characters left: ")), None)
        q = {"id": secrets.token_urlsafe(24), "scene": scene, "lines": list(lines or []), "expect": expect,
             "chars": total, "size": f"{total} characters" if total else None,
             "expires": time.monotonic() + VOICE_QUOTE_S}
        with self._guard:
            self._voice_quotes[pdir.name] = q
        return {"quote": q["id"], "expires_s": VOICE_QUOTE_S, "scene": scene, "lines": speak, "skipped": skipped,
                "chars": total, "time": self.time_said("voice", q["size"], self.voice_kind()) if total else None,
                "left": None if left is None or left.startswith("not known") else left,
                "mark": {**sent, "the voice model": head.group(1), "what is spoken": expect}, "changed": changed,
                "model": head.group(1), "problems": [], **writes_fields(pdir, text, "sound"),
                "sends": None}  # a scene's lines name no job: no job gate, no send facts

    def _voice_start(self, project: str, quote, confirm_chars) -> dict:
        pdir = self._gate_tool(project, VOICE_IN_PANEL)
        key, gone = pdir.name, "that is not a live voice quote: prepare the voice run again"
        with self._op:
            q = self._tool_quote(self._voice_quotes, key, quote, gone)
            if isinstance(confirm_chars, bool) or not isinstance(confirm_chars, int) or confirm_chars != q["chars"]:
                raise RunError(400, f"confirm with the number of characters, {q['chars']}")
            self._reconcile()
            if read_marker(slot_path(pdir, "voice")) is not None:
                raise RunError(409, VOICE_BUSY)
            self._use_quote(self._voice_quotes, key, q, gone)
            m = self._tool_marker(pdir, "voice", scene=q["scene"], size=q["size"])
            self._reserve_slot(pdir, m, VOICE_BUSY)
            args = [str(pdir), q["scene"], *(["--line", *q["lines"]] if q["lines"] else []), *self._voice_args(),
                    "--go", f"--expect={q['expect']}"]
            run = self._launch_tool(pdir, m, "voice_run.py", args)
        return {"ok": True, "run": self._locked_snapshot(run)}

    def _voices_refresh(self) -> dict:
        if in_panel():
            raise RunError(403, VOICE_IN_PANEL)
        if not self._voices_lock.acquire(blocking=False):
            raise RunError(409, "the voices are being fetched already")
        try:
            cmd = [self.python, str(self.tools_dir / "voice_run.py"), "voices", "--go", *self._voice_args()]
            began = time.monotonic()
            try:
                r = subprocess.run(cmd, capture_output=True, timeout=VOICES_TIMEOUT_S, cwd=str(ROOT),
                                   stdin=subprocess.DEVNULL, env=self._env(), creationflags=self._quiet())
            except subprocess.TimeoutExpired:
                raise RunError(504, f"the voices did not come back in {VOICES_TIMEOUT_S} s")
            text = r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
            if usage_error(r.returncode, text):
                log.error("voice_run.py voices refused the desk's arguments: %s", text.strip()[-2000:])
                raise RunError(500, TOOL_FAILED)
            if r.returncode != 0:
                log.info("voice_run.py voices exited %s: %s", r.returncode, text.strip()[-2000:])
                said = self._refusal(Cleaner(ROOT).text(text))
                raise RunError(502 if r.returncode == 4 else 409, said)
            run_times.add(self.root / DESK_FOLDER, "voices", self.voice_kind(), secrets.token_hex(8), VOICES_LIST,
                          time.monotonic() - began)
        finally:
            self._voices_lock.release()
        v = self.voices()
        return {"ok": True, "voices": len(v["voices"]), "left": v["left"]}

    def voices(self) -> dict:
        """The voices file `voice_run.py voices --go` writes ({fetched, voices: [{voice_id, name}], characters: {left,
        ...}}), as {voices: [{id, name}], left, fetched}; empty when there is none or it does not read. time: what
        past fetches of it took."""
        said = self.time_said("voices", VOICES_LIST, self.voice_kind())
        try:
            obj = json.loads(self._voices_path().read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            obj = None
        if not isinstance(obj, dict):
            return {"voices": [], "left": None, "fetched": None, "time": said}
        voices = [{"id": v["voice_id"], "name": v.get("name") if isinstance(v.get("name"), str) else ""}
                  for v in obj.get("voices") or [] if isinstance(v, dict) and isinstance(v.get("voice_id"), str)]
        ch = obj.get("characters") if isinstance(obj.get("characters"), dict) else {}
        left = ch.get("left") if _int(ch.get("left")) else None
        fetched = obj.get("fetched") if isinstance(obj.get("fetched"), str) else None
        return {"voices": voices, "left": left, "fetched": fetched, "time": said}

    # ------------------------------------------------------------------ the local render and the review: runs
    def _tool_marker(self, pdir: Path, phase: str, job: str | None = None, key: str | None = None,
                     scene: str | None = None, size: str | None = None, brief: str | None = None,
                     n: int | None = None, runner: str | None = None) -> dict:
        run_id = secrets.token_hex(8)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "_" + run_id[:4]
        name = {"local": f"{job}_local_{stamp}.log", "review": f"review_{stamp}.log",
                "still": f"{str(key).partition(':')[2]}_still_{stamp}.log",
                "voice": f"{scene}_desk_voice_{stamp}.log"}[phase]
        runner = runner or {"local": self.local_kind, "review": self.reviewer_kind, "voice": self.voice_kind,
                  "still": self.still_kind}[phase]()
        return {"run_id": run_id, "project": pdir.name, "job": job, "key": key, "brief": brief, "scene": scene, "phase": phase,
                "runner": runner, "size": size, "pid": None, "created": None, "log": name, "started": utc(),
                **({"n": n} if n else {})}

    def _reserve_slot(self, pdir: Path, m: dict, busy: str) -> None:
        """A review's or a voice run's marker, created exclusively in this project (not the render slot)."""
        runs_dir = pdir / "takes" / "runs"
        runs_dir.mkdir(parents=True, exist_ok=True)
        if not files_.inside(pdir, runs_dir):
            raise RunError(409, "the project's takes/runs folder is outside the project")
        with self._guard:
            self._watching.add(m["run_id"])
        try:
            write_marker(slot_path(pdir, m["phase"]), m, exclusive=True)
        except FileExistsError:
            with self._guard:
                self._watching.discard(m["run_id"])
            raise RunError(409, busy)
        self._not_while_archiving(pdir, m, slot_path(pdir, m["phase"]))

    def _not_while_archiving(self, pdir: Path, m: dict, path: Path) -> None:
        """Withdraw a marker just written when the world is being archived (fp.archive_lock): nothing has started."""
        if fp.archiving(pdir):
            remove_marker(path)
            with self._guard:
                self._watching.discard(m["run_id"])
            raise RunError(409, fp.ARCHIVING)

    def _tool_run(self, pdir: Path, m: dict, proc: subprocess.Popen | None = None, found: bool = False) -> dict:
        return {"id": m["run_id"], "kind": m["phase"], "project": pdir.name, "job": m.get("job"), "key": m.get("key"), "brief": m.get("brief"),
                "scene": m.get("scene"), "state": "running", "started": m["started"], "ended": None, "exit": None,
                "outcome": None, "said": None, "report": None, "log": f"takes/runs/{m['log']}", "found": found,
                "_proc": proc, "_m": m, "_pdir": pdir, "_log": pdir / "takes" / "runs" / m["log"],
                "_marker": slot_path(pdir, m["phase"]), "_store": self._tool_runs[m["phase"]]}

    def _launch_tool(self, pdir: Path, m: dict, script: str, args: list[str]) -> dict:
        """Exactly one tool process, its whole output in the run log. Called with the marker reserved, under _op."""
        run = self._tool_run(pdir, m)
        cmd = [self.python, str(self.tools_dir / script), *args]
        try:
            with open(run["_log"], "xb") as fh:
                proc = self._popen(cmd, fh, self._env(m))
        except BaseException:
            remove_marker(run["_marker"])  # nothing started
            with self._guard:
                self._watching.discard(m["run_id"])
            raise
        m["pid"], m["created"] = proc.pid, proc_created(proc.pid)
        run["_proc"] = proc
        run["_pid_pending"] = not self._write_pid(run)
        with self._guard:
            run["_store"][pdir.name] = run
        log.info("%s started: %s %s, log %s", script, pdir.name, m.get("job") or m.get("key"), m["log"])
        self._tell(self.on_start, run)
        self._watch_tool(run)
        return run

    def _watch_tool(self, run: dict) -> None:
        try:
            t = Thread(target=self._follow_tool, args=(run,), name=f"{run['kind']}-{run['project']}", daemon=True)
            t.start()
            self._threads.append(t)
        except Exception:
            log.exception("watcher thread for %s could not start", run["log"])
            with self._guard:
                self._watching.discard(run["id"])

    def _follow_tool(self, run: dict) -> None:
        try:
            while True:
                if run.get("_pid_pending") and self._write_pid(run, tries=1):
                    run["_pid_pending"] = False
                ended, code = self._ended(run)
                if ended:
                    break
                if self._stop.is_set():
                    with self._guard:
                        self._watching.discard(run["id"])  # the desk is closing; the tool goes on
                    return
                time.sleep(0.3)
        except Exception:
            log.exception("watching %s failed; leaving it to reconciling", run["log"])
            with self._guard:
                self._watching.discard(run["id"])
            return
        self._finish_tool(run, code)

    def _reconcile_slot(self, pdir: Path, kind: str) -> None:
        """A review's or a voice run's marker in this project."""
        path = slot_path(pdir, kind)
        m = read_marker(path)
        if m is None or m.get("_unreadable"):
            return
        if m.get("_bad") or m.get("phase") != kind:
            raw = m.get("_raw") or m
            pid, created = raw.get("pid"), raw.get("created")
            if _int(pid, 1) and (os.name != "nt" or _int(created)) and proc_alive(pid, created):
                return
            self._clear_tool(pdir, path, kind, f"desk: the {kind} marker could not be used "
                                               f"({m.get('_bad') or f'it is not a {kind} marker'}); it was removed")
            return
        with self._guard:
            if m["run_id"] in self._watching:
                return
        self._reconcile_tool(pdir, m, path, KINDS[kind]["max_s"])

    def _reconcile_tool(self, pdir: Path, m: dict, path: Path, max_s: int) -> None:
        """A local render or a review this manager is not watching: adopt it while its process lives, finish it from
        its run log once it is gone. A dead owner is detected (pid and creation time), never assumed."""
        if m["pid"] is None:
            lf = pdir / "takes" / "runs" / m["log"]
            if lf.exists():  # the process was started; its pid was not recorded
                if time.time() - lf.stat().st_mtime < max_s:
                    return
                self._finish_tool(self._found(pdir, m), None, wait=0)
            elif m["_age"] >= RESERVE_STALE_S:
                self._clear_tool(pdir, path, m["phase"], "desk: a start that never began was cleared")
            return
        if proc_alive(m["pid"], m.get("created")):
            run = self._found(pdir, m)
            with self._guard:
                self._watching.add(m["run_id"])
            log.info("adopted the %s of %s (pid %s)", m["phase"], pdir.name, m["pid"])
            self._watch_tool(run)
        else:
            self._finish_tool(self._found(pdir, m), None, wait=0)

    def _found(self, pdir: Path, m: dict) -> dict:
        run = self._tool_run(pdir, m, found=True)
        with self._guard:
            run["_store"][pdir.name] = run
        return run

    def _clear_tool(self, pdir: Path, path: Path, kind: str, line: str) -> None:
        lock = fp.FileLock(path.with_name(KINDS[kind]["lock"]))
        if not lock.acquire(0):
            return
        try:
            log.error("%s: %s", pdir.name, line)
            remove_marker(path)
        finally:
            lock.release()
        with self._guard:
            self._tool_runs[kind][pdir.name] = {
                "id": secrets.token_hex(8), "kind": kind, "project": pdir.name, "job": None, "key": None,
                "scene": None, "state": "unknown", "started": None, "ended": utc(), "exit": None, "outcome": line,
                "said": None, "report": None, "log": None, "found": True}

    def _finish_tool(self, run: dict, code: int | None, wait: float = 120) -> None:
        """The end state from the exit code (or, for a run found after a restart, the run log's last lines); the
        marker goes last. Under the slot's finish lock, once across every desk."""
        path = run["_marker"]
        lock = fp.FileLock(path.with_name(KINDS[run["kind"]]["lock"]), busy="the run is being finished elsewhere")
        try:
            if not lock.acquire(wait):
                if wait:
                    log.error("the finish lock of %s stayed held; leaving the run to reconciling", run["project"])
                return
            try:
                now = read_marker(path)
                if now and now.get("_unreadable"):
                    log.error("the %s marker of %s cannot be read; finishing later", run["kind"], run["project"])
                    return
                mine = usable(now) and now["run_id"] == run["id"]
                ended = mine and now.get("stopped") is True
                if ended and run["kind"] == "review":
                    arrival_runs.review_run.clear_folders()  # it was ended from outside: its copies are still in the temp folder
                self._settle_tool(run, code, path if mine else None, stopped=ended)
            finally:
                lock.release()
        except Exception:
            log.exception("after the %s of %s", run["kind"], run["project"])
            with self._guard:
                if run["state"] == "running":
                    run["state"], run["ended"] = "unknown", utc()
                    run["outcome"] = KINDS[run["kind"]]["end"]["unknown"]
        finally:
            with self._guard:
                self._watching.discard(run["id"])

    def _settle_tool(self, run: dict, code: int | None, free: Path | None, stopped: bool = False) -> None:
        k = KINDS[run["kind"]]
        try:
            text = run["_log"].read_bytes().decode("utf-8", "replace")
        except OSError:
            text = ""
        clean = [x.strip() for x in Cleaner(run["_pdir"]).text(text) if x.strip()]
        state, said = (tool_end_list if run["_m"].get("kinds") else k["parse"])(clean)
        if code is not None:
            state = k["exits"].get(code, "unknown")
        report = next((x[len("report: "):] for x in reversed(clean) if x.startswith("report: ")), None)
        if stopped and report is None:  # with a report written it had ended by itself
            state, said, code = "stopped", None, None
        fault = usage_error(code, text)
        if fault:
            log.error("%s: the %s tool refused the desk's arguments (%s): %s", run["project"], run["kind"], run["log"],
                      text.strip()[-2000:])
            state, said, report = "error", None, None
        ended = {"state": state, "exit": code, "ended": utc(), "outcome": TOOL_FAULT if fault else reason(state, said, k["end"]) if run["kind"] in ("local", "still") else k["end"][state],
                 "said": said.removeprefix("error: ") if said else None,
                 "report": report if run["kind"] == "review" else None}
        last = LIST_END if run["_m"].get("kinds") else "end: "  # each picture of a list has an end line of its own
        end = next((x[len(last):] for x in reversed(clean) if x.startswith(last)), None)
        if run["kind"] == "still" and end and not fault:
            ended["outcome"] = f"{end[0].upper()}{end[1:]}."
        took = None
        if run["kind"] == "still" and run["_m"].get("kinds"):
            rows = [x.strip() for x in Cleaner(run["_pdir"], limit=None).text(text)]
            took = self._list_times(rows, run["_m"]["kinds"])
            ended["left"] = [json.loads(x[len("left: "):]) for x in rows if x.startswith("left: {")]
        elif run["kind"] == "still" and run["_m"].get("n"):
            took = [float(t[1]) for x in clean if (t := re.fullmatch(r"took: (\d{1,6}(?:\.\d+)?) s", x))]
        self._end(run, ended, free, took)

    # ------------------------------------------------------------------ snapshots
    @staticmethod
    def _snapshot(run: dict | None) -> dict | None:
        if run is None:
            return None
        out = {k: v for k, v in run.items() if not k.startswith("_")}
        if "lines" in run:
            out["lines"] = list(run["lines"])
        return out

    def _locked_snapshot(self, run: dict) -> dict:
        with self._guard:
            return self._snapshot(run)
