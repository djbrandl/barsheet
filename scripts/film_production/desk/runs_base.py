"""What the parts of the runs share (runs.py): names, limits, the marker on disk, the sentences a run can end in. It starts nothing."""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
FP_DIR = HERE.parent
ROOT = FP_DIR.parents[1]
for _p in (FP_DIR, HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import fp  # read only, and its FileLock; it puts scripts/ on the path
import takes  # read only
from film_production.core import files as files_  # noqa: E402

log = logging.getLogger("film-desk.runs")
finite_num = takes.real_num
LABELS = ("performance", "action", "test")
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
REQUEST_RE = re.compile(r"[A-Za-z0-9._:-]{6,120}")
LOG_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,200}\.log")
DESK_FOLDER = ".film_desk_turns"  # in the projects folder: what the desk keeps that is of no world
FETCHED = "one result"  # a fetch waits for the provider, whatever the take: every fetch is like every other
MAX_LINES, MAX_LINE = 400, 500
DRY_TIMEOUT_S, TOOL_TIMEOUT_S = 300, 120
MARKER, FINISH_LOCK = "going.json", "going.lock"
ON_THIS_PC = ("local", "still")  # the runs that are never two at once, whatever the director lets go together: one GPU
RESERVE_STALE_S = 60  # a marker with no pid and no log file this old: a start that died before its runner began
PANEL = "FILM_DESK_PANEL"
TOOL_FAILED = "the tool failed; see the desk's log"
NOT_OPEN = "that request is not open any more"
IN_PANEL = "a paid video cannot be generated from a conversation: the director generates it on the desk"
# The local H3 render (h3_run.py, the render slot) and the Gemini review (review_run.py, a slot per project).
REVIEW_MARKER, REVIEW_LOCK = "review.json", "review.lock"
# A pid-less marker (the pid write failed after the start) stays busy while its log was written this recently: a long
# take can go for hours; a review is the tool's 600 s plus a proxy's 900 s and the registration.
LOCAL_MAX_S, REVIEW_MAX_S = 6 * 3600, 3600
KEY_RE = re.compile(r"(take|rung|shot|library|cast|location|prop|film):[^\x00-\x1f\x7f]{1,150}")  # review_run resolves it
BRIEF_KINDS = ("review", "arc", "describe", "style", "layout", "shots")  # review_run.py --brief
LOCAL_END = {  # h3_run.py's exit meanings, one sentence each
    "done": "The render finished. The version is ready to review on Shoot.",
    "refused": "Not started: something stands in its way.",
    "failed": "The render ended without a video. No version was made.",
    "unregistered": "The video was made but did not become a version. It is in the take's folder: Use My Own Video brings it in.",
    "error": "Not started: the take could not be read.",
    "stopped": "You stopped the render; no version was made.",
    "unknown": "The render ended without saying how. Look at the take's versions: one may be there.",
}


def sentence(text: str) -> str:
    text = text.strip().rstrip(".")
    return f"{text[:1].upper()}{text[1:]}."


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
VOICE_MAX_S = 3600  # a pid-less voice marker: requests of 120 s each, one per line
VOICE_END = {  # voice_run.py's exit meanings, one sentence each
    "done": "Every line was spoken and placed on the scene.",
    "refused": "The voice run was refused; nothing was sent.",
    "failed": "A request failed; the lines made before it stay placed.",
    "unregistered": "A sound was made but not placed on the scene. It is in the scene's audio folder.",
    "error": "Nothing was sent: the scene could not be read.",
    "unknown": "It ended without saying how. Look at the scene's sounds: some may be there.",
}
VOICE_EXIT = {0: "done", 1: "error", 2: "error", 3: "refused", 4: "failed", 5: "unregistered"}
Thread = threading.Thread  # the reader threads (a name of its own, so a test can make them fail to start)


class RunError(Exception):
    """A refusal: `code` is the HTTP status, `message` is safe to show, `lines` the tool's own words if any."""

    def __init__(self, code: int, message: str, lines: list[str] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.lines = list(lines or [])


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


def proc_alive(pid, created) -> bool:
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    state, now_created = _probe(pid)
    if state == "dead":
        return False
    if isinstance(created, int) and now_created is not None and now_created != created:
        return False  # the pid was reused by another process
    return True  # alive, or not ours to query: count it as going rather than risk a second spend


# A tool line that carries a provider's own reply: the runner prints up to 300 characters of the body after "HTTP <code>"
# on a failed upload or request (the voice tool prints "(HTTP 500)" and no body: that stays). The page gets one plain
# sentence; the line goes to the desk's log in full.
PROVIDER_REPLY = re.compile(r"HTTP \d{3}[ :]+[^\s);,]|returned no voice_id: |node error: |exception_message")
# After such a line every further line is the body's continuation unless it has one of these known shapes.
AFTER_REPLY_OK = re.compile(r"^\s*(ledger: |desk: |refused: |resum(e|ing) |done in )")
REVIEW_BUSY = "Gemini is at another item of this world now. One goes at a time."
UPLOAD_REFUSED = "the provider refused the upload; the desk's log has its reply"
REQUEST_REFUSED = "the provider refused the request; the desk's log has its reply"
# the runner's own words before the reply say when that is not what is known
REQUEST_UNSURE = ("the provider gave no clear answer: the request may still be queued and charged. Look at its own page before "
                  "running this again; the desk's log has its reply")
FETCH_REFUSED = "the provider did not say how the video is going: it may still be running, and it can be fetched later"
CANVAS_MARK = "what ComfyUI holds"
NOTICES_MARK = "the list of what is missing"  # in a local render's mark: a new notice is seen before the start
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


def marker_path(pdir: Path) -> Path:
    """The first marker of the runs that make a take or a picture in this project. One that goes beside it has its own (marker_beside)."""
    return pdir / "takes" / "runs" / MARKER


def marker_beside(pdir: Path, run_id: str) -> Path:
    return pdir / "takes" / "runs" / f"going_{run_id}.json"


def marker_paths(pdir: Path) -> list[Path]:
    """The markers of this project's takes and pictures that are going, as they lie there now."""
    return [marker_path(pdir), *sorted((pdir / "takes" / "runs").glob("going_*.json"))]


def review_marker_path(pdir: Path) -> Path:
    """The review slot's marker: one Gemini review at a time in this project."""
    return pdir / "takes" / "runs" / REVIEW_MARKER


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
        return {"_unreadable": True, "_age": 0.0, "_path": path}
    age = time.time() - st.st_mtime
    try:
        raw = fp._retry(lambda: path.read_bytes(), 0.5)
    except FileNotFoundError:
        return None
    except OSError:
        return {"_unreadable": True, "_age": age, "_path": path}
    try:
        m = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {"_bad": "it is not JSON", "_raw": None, "_age": age, "_path": path}
    why = marker_problem(m)
    if why:
        return {"_bad": why, "_raw": m if isinstance(m, dict) else None, "_age": age, "_path": path}
    m["_age"], m["_path"] = age, path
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
