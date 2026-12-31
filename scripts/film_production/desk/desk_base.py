"""What the parts of the desk's server share: its limits, words, kinds of files, errors and small helpers. It starts nothing."""
from __future__ import annotations

import json
import logging
import math
import re
import sys
import time
import unicodedata
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
from types import SimpleNamespace
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
FP_DIR = HERE.parent
ROOT = FP_DIR.parents[1]
for _p in (FP_DIR, HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import fp  # read only: writes go through fp.py run as a subprocess
import runs as film_runs  # the only code that may start a paid run
import reply_form  # what every assistant is told of its reply, and its WHY lines
import consistency  # the world consistency read: its text, its answer
import fp_mcp  # whether a turn may look things up: the tools are its own process's
import compare  # pure
from film_production import shot_pictures  # noqa: E402
from film_production.core import assistants, files as files_  # noqa: E402

log = logging.getLogger("film-desk")
IMAGE_EXT = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
             ".gif": "image/gif"}
VIDEO_EXT = {".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime", ".m4v": "video/x-m4v"}
AUDIO_EXT = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".flac": "audio/flac", ".ogg": "audio/ogg",
             ".m4a": "audio/mp4"}
MEDIA_TYPES = {**IMAGE_EXT, **VIDEO_EXT, **AUDIO_EXT}
MODEL_EXT = fp.REF_KINDS["model"]  # looked at on the 3D Blockout page alone: never served as a file, nor sent to a model
CLAUDE = assistants.CLAUDE
MAX_TEXT = 400_000
CHUNK = 256 * 1024
GENERIC = "The desk could not do that. The server log has the reason."
RESERVED = {"con", "prn", "aux", "nul", "conin$", "conout$", *(f"com{i}" for i in range(10)),
            *(f"lpt{i}" for i in range(10))}
MAX_FREE_TEXT = 4000
BAD_TEXT = "that text holds a character that cannot be saved"
TOOL_SERVER = "desk"
LOOK_UP_TOOL = f"mcp__{TOOL_SERVER}__look_up"  # beside them, in a turn that looks things up online
SCENE_TOOL = f"mcp__{TOOL_SERVER}__{fp_mcp.SCENE_3D}"  # and in one that is asked from the 3D Blockout page
TURN_MARKS = film_runs.DESK_FOLDER  # in the projects folder: one file per desk naming its live turn children
UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
VERSION_RE = re.compile(r"[vV]?\d{1,6}")
OPINION = "opinion"  # a second opinion on one reply: no director line, kept as its own line under that reply
CHECK = consistency.MODE  # the world consistency read, started from the world page: Gemini's, in the general conversation
MODES = ("do", "ask", "review", "revise", "apply", "decline", "ramify", "polish")
STAGED = ("ramify", "polish")  # asked by a press: the server writes the director line, and the turn only reads
LEARNING_LINE = "PROPOSED LEARNING"
LEARNING_ACTIONS = ("keep", "platform", "drop")
PLATFORM = ":platform"  # the platform conversation's slot and lock name (a colon is never in a project name)
PLATFORM_KEY = "platform"
PLATFORM_CONTRACT = "pipelines/film-platform/CONTEXT.md"
READY_RE = re.compile(r"READY (review|local|paid|voice) (\S.{0,398})")
QUESTION_LINE = "QUESTION"
MAX_ANSWERS = 4
SETTINGS_FOLDER, SETTINGS_FILE = "desk_turn_", "settings.json"  # a Claude turn's rules, in a temp folder of its own
REDRAFTS_A_LIMIT = 6  # a turn that redrafts many texts gets the time limit once for every so many (turn_limits)
SIGNED_OUT = "signed_out"  # why a turn of Claude's ended: its sign-in on this PC is over
REPLY_ID = re.compile(r"[0-9a-f]{32}")


def _rows(*keys):
    """Whether a kept value is a list of objects whose `keys` are words."""
    return lambda v: isinstance(v, list) and all(isinstance(x, dict) and all(isinstance(x.get(k), str) for k in keys) for x in v)


_words = lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v)  # noqa: E731
# what a turn's line keeps beside its text -> whether it is of its shape (turn_view, the one place a kept line is read for the page). The rows of
# "Changes" are not kept: span (between which numbers of the ledger's log the turn worked), reasons ([{item, why}]) and said_only (the keys of
# the reasons no change goes with) are what reply_form.changes_of makes them from
TURN_EXTRAS = {"why": lambda x: x == SIGNED_OUT, "problem": lambda x: isinstance(x, str), "changed": lambda v: isinstance(v, bool),
               "flags": _words, "affected": lambda v: v is None or type(v) is int,
               "question": lambda v: isinstance(v, dict) and isinstance(v.get("text"), str) and _words(v.get("answers")),
               "ready": _rows("kind", "key", "label"), "actions": _rows("key", "label", "text"),
               "edits": lambda v: isinstance(v, dict) and isinstance(v.get("job"), str) and _rows("why", "old", "new")(v.get("rows")),
               "looked_up": _rows(), "span": lambda v: isinstance(v, list) and len(v) == 2 and all(type(x) is int for x in v) and 0 <= v[0] <= v[1],
               "reasons": _rows("item", "why"), "said_only": _words,
               # the 3D scene the turn was asked from, and the id its changes there are kept under (blockout3d.replied)
               "scene3d": lambda v: isinstance(v, dict) and isinstance(v.get("scene"), str) and bool(REPLY_ID.fullmatch(str(v.get("reply"))))}
TURN_RUNNING = "A conversation is still at work in this world. Wait until it ends, or press Stop, then do this again."
PROPOSAL_LINE = "PROPOSED CHANGE"
MAX_STORED = 200_000
MAX_KEY = 400
MAX_TOOL_NAMES = 500
MAX_LABEL = 120
MAX_SHOWN = 200  # turns a thread answers at most (the newest after the last reset)
PROPOSAL_MODES = ("revise", "do")
LOADED_MODES = ("do", "ask", "revise", "apply")  # the turns that are given what Ask AI read (film_snapshot.py)
REPLIERS = tuple(assistants.ASSISTANTS)  # who answers in a thread; its other author is the director
CAPABILITIES = "capabilities.md"
# thread keys with no id: the general conversation and the project's own text kinds (contract: the premise stage)
BARE_KEYS = ("project", "story", "script", "song")


@dataclass
class Item:
    """The thing a discussion is about: its thread key, label, context block and stage contracts."""
    key: str
    kind: str
    id: str
    label: str
    context: str = ""
    contracts: list = field(default_factory=list)
    guides: tuple = ()  # what its words are written by (core/guides.py)


class Turn:
    """What one turn of a thread streamed, recorded as its model's line when it ends."""

    def __init__(self, item: Item, mode: str, model: str = "", reply: dict | None = None):
        self.item, self.mode = item, mode
        self.choice = assistants.named(model) or assistants.Choice(assistants.ASSISTANTS[CLAUDE])
        self.who = self.choice.id
        self.model = "" if model == CLAUDE else model  # as asked for, then as the tool names it
        self.reply = reply  # the reply a second opinion is about (App.find_reply)
        self.sent: list[str] = []  # an assistant with no tools: what the desk gave it, by name
        self.told = False  # its model has no tools: all it knows is the text it is given
        self.facts = None  # its model, as far as it is known (App.look_up); not Claude Code's
        self.check: tuple | None = None  # a consistency read: what it is given, and what is not there to read
        self.began = time.monotonic()
        self.limits = 1  # how many times the turn's time limit it may run
        self.parts: list[str] = []
        self.broke = False  # a tool ran since the last words
        self.size = 0
        self.session: str | None = None
        self.tools: list[str] = []
        self.denied: list[str] = []
        self.ended: str | None = None
        self.opened = False  # the director line is on disk
        self.gone = False    # the browser closed the stream
        self.watch = None    # the ledger as the turn found it (App.watch_start), a project's turns only
        self.prompt: tuple[str, str] | None = None  # a prompt review: the job, and the words it reads
        self.online = False  # the director switched on looking things up online for this message
        self.lookup: Path | None = None  # the folder of what is looked up (lookup.py), gone with the turn
        self.scene: SimpleNamespace | None = None  # the 3D scene it was asked from (App.scene_given)
        self.extras: dict = {}  # what the done event added (changed, flags, affected, ready), kept on the line
        self.kept: dict = {}  # what its changes are made from again (App.turn_end), kept on the line too
        self.screen = reply_form.Screen(reply_form.without_keys)  # begin_turn gives it the world's paths too
        self.shown = reply_form.Shown()

    def hear(self, events: list[dict]) -> list[dict]:
        """What the assistant streamed, screened and recorded, as the page is to get it. Every word of a reply passes here, once."""
        out = []
        for ev in events:
            if ev.get("type") == "text":
                out += self._say(self.screen.feed(ev.get("delta") or ""))
                continue
            out += self._say(self.screen.rest())
            if ev.get("type") == "done":
                out += self.close()
            self.see(ev)
            out.append(ev)
        return out

    def _say(self, piece: str) -> list[dict]:
        if not piece:
            return []
        n, after_tool = len(self.parts), self.broke
        self.see({"type": "text", "delta": piece})
        if self.explains and len(self.parts) > n:
            piece = self.shown.feed(self.parts[-1])
            piece = piece.lstrip("\n") if after_tool else piece
        return [{"type": "text", "delta": piece}] if piece else []

    def close(self) -> list[dict]:
        """However it ended: the words that were still held back, without the WHY lines."""
        out = self._say(self.screen.rest())
        rest = self.shown.rest(self.text) if self.explains else ""
        return [*out, {"type": "text", "delta": rest}] if rest else out

    def see(self, ev: dict) -> None:
        kind = ev.get("type")
        if kind == "text" and self.size < MAX_STORED:
            piece = ev.get("delta") or ""
            if self.broke and piece:  # what is said after a tool is a paragraph of its own, as the page shows it live
                piece = "\n\n" + piece
            self.broke = self.broke and not piece
            self.parts.append(piece[:MAX_STORED - self.size])
            self.size += len(piece)
        elif kind == "session":
            self.session = ev.get("id")
            self.model = ev.get("model") or self.model
        elif kind in ("tool", "denied"):
            self.broke = bool(self.parts)
            names = self.tools if kind == "tool" else self.denied
            if len(names) < MAX_TOOL_NAMES:
                names.append(str(ev.get("name") or "tool")[:200])
        elif kind == "done":
            self.ended = "done" if ev.get("ok") else "error"
            self.extras |= {k: ev[k] for k in ("why", "problem") if ev.get(k)}

    @property
    def hands_over(self) -> bool:
        """Whether the reply may open anything: a run button. One from an assistant with no tools and a second opinion never do."""
        return not self.told and self.reply is None

    @property
    def timed(self) -> str:
        """What its time is compared with: the mode, apart for each assistant and for a second opinion."""
        return f"{self.mode}-{self.who}" if self.who != CLAUDE or self.reply else self.mode

    @property
    def explains(self) -> bool:
        """Whether it was told to write WHY lines (App.rules_line) and there is a ledger to hold them against. In any other turn they are text."""
        return self.watch is not None and self.mode in reply_form.WHY_MODES

    @property
    def text(self) -> str:
        """What it said, without the WHY lines (reply_form.split)."""
        said = "".join(self.parts)[:MAX_STORED]
        return reply_form.split(said)[0] if self.explains else said

    @property
    def whys(self) -> list[tuple[str, str]]:
        return reply_form.split("".join(self.parts)[:MAX_STORED])[1] if self.explains else []


def stamp() -> str:
    """Now in UTC to the millisecond (thread lines sort by it)."""
    t = datetime.now(timezone.utc)
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def thread_state(lines, keep: int = MAX_SHOWN) -> SimpleNamespace:
    """One pass over a thread's lines: head (line 1); turns: the last `keep` turns after the last reset; count: all
    turns after it; earlier: every turn line before the ones returned; session to resume; whether a proposal waits.
    A proposal opens only from a turn of an assistant that acts, in revise or do mode (a reply to apply, ask or review never opens one)."""
    head, first = None, True
    after: deque = deque(maxlen=keep)
    total = count = 0
    session = last = last_turn = learning = None
    since: list[dict] = []  # what was said that Claude's session does not hold
    asked = None  # the director's newest line
    loaded = owed = None  # the page Ask AI was pressed on ({film, fields}); owed: while Claude's session has not read it
    opinions: dict[str, list] = {}  # a reply's time -> the second opinions on it
    for x in lines:
        if first:
            first = False
            if x.get("type") == "thread":
                head = x
                continue
        if x.get("type") == "reset":
            after.clear()
            count, session, last, last_turn, learning = 0, None, None, None, None
            since, opinions, loaded, owed = [], {}, None, None
            continue
        if x.get("type") == "opened":  # the world was opened from an archive (fp.settle_opened): the text is kept,
            session, last_turn, owed = None, None, loaded  # the Claude session and what it waited for are not here
            continue
        if x.get("type") == OPINION and x.get("role") in REPLIERS and isinstance(x.get("of"), str):
            opinions.setdefault(x["of"], []).append(x)  # beside the turns: a waiting proposal or learning stays waiting
            since.append(x)
            continue
        if x.get("type") != "turn" or x.get("role") not in ("director", *REPLIERS):
            continue
        total += 1
        count += 1
        after.append(x)
        last = x
        if x["role"] == "director" and x.get("learning") in LEARNING_ACTIONS:
            learning = None  # the director's answer to a proposed learning; a waiting proposal stays waiting
            continue
        if x.get("mode") == CHECK:  # pressed on the world page, not said here: what waits goes on waiting
            since.append(x)
            continue
        last_turn = x
        if x["role"] == "director" and isinstance(x.get("loaded"), dict):
            loaded = owed = x["loaded"]
        if x["role"] == CLAUDE and x.get("session") and x.get("mode") in LOADED_MODES:
            owed = None
        if assistants.is_one(x["role"]):
            learning = proposed_learning(x)
        if x["role"] == CLAUDE:
            # a turn that never got a session read nothing; an apply turn read its own line and is told of nothing else
            # (begin_turn), so the rest still waits
            if x.get("session"):
                since = [y for y in since if y is not asked] if x.get("mode") == "apply" else []
        else:
            since.append(x)
            asked = x if x["role"] == "director" else asked
        s = x.get("session")
        if x["role"] == CLAUDE and isinstance(s, str) and UUID_RE.fullmatch(s):
            session = s
    turns = list(after)
    lt = last_turn
    proposal = bool(lt and assistants.is_one(lt["role"]) and lt.get("ended") == "done"
                    and (lt.get("mode") or "do") in PROPOSAL_MODES and isinstance(lt.get("text"), str)
                    and any(ln.strip() == PROPOSAL_LINE for ln in lt["text"].splitlines()))
    return SimpleNamespace(head=head, turns=turns, count=count, earlier=total - len(turns), session=session,
                           proposal=proposal, last=last, learning=learning, last_turn=last_turn, opinions=opinions, loaded=loaded, owed=owed,
                           since=since if any(x["role"] != "director" for x in since) else [])


def question_of(text) -> dict | None:
    """What a reply asks the director at its end, {text, answers}: the line after one that is exactly QUESTION, and the short
    answers under it, each behind a dash. None when it asks nothing, or in another form (it is then only in the reply)."""
    if not isinstance(text, str):
        return None
    rows = [ln.strip() for ln in text.splitlines()]
    at = max((i for i, ln in enumerate(rows) if ln.strip("*:# ") == QUESTION_LINE), default=None)
    rest = [ln for ln in rows[at + 1:] if ln] if at is not None else []
    if not rest or rest[0].startswith("- ") or rest[0] == LEARNING_LINE or READY_RE.fullmatch(rest[0]):
        return None
    answers = []
    for ln in rest[1:]:
        if not ln.startswith("- "):
            break
        answers.append(ln[2:].strip().strip("*").strip()[:200])
    return {"text": rest[0].strip("*").strip()[:600], "answers": [a for a in answers if a][:MAX_ANSWERS]}


def proposed_learning(x: dict) -> str | None:
    """The sentence after a line that is exactly PROPOSED LEARNING in a finished claude turn (never a turn a press staged), or
    None. The last such line counts; the sentence is the text after it, up to a READY or QUESTION line, on one line, at most fp.LEARNING_MAX."""
    text = x.get("text")
    if x.get("ended") != "done" or x.get("mode") in STAGED or not isinstance(text, str):
        return None
    rows = text.splitlines()
    at = max((i for i, ln in enumerate(rows) if ln.strip() == LEARNING_LINE), default=None)
    if at is None:
        return None
    other = next((i for i, ln in enumerate(rows[at + 1:], at + 1) if ln.strip("*:# ") == QUESTION_LINE or READY_RE.fullmatch(ln.strip())), None)
    words = " ".join(" ".join(rows[at + 1:other]).split())
    words = "".join(c for c in words if unicodedata.category(c) not in ("Cc", "Cf"))
    return words[:fp.LEARNING_MAX].strip() or None


def q(value, limit: int = 200) -> str:
    """A ledger value as project data in the panel prompt: in single quotes, with its own quote characters removed so
    it can never close the quote, and at most `limit` characters."""
    text = " ".join(str(value).split())
    for ch in "'\"`\u2018\u2019\u201c\u201d":
        text = text.replace(ch, " ")
    return f"'{text[:limit].strip()}'"


def plural(n: int, word: str, many: str | None = None) -> str:
    return f"{n} {word if n == 1 else (many or word + 's')}"


class HttpError(Exception):
    """A request the API refuses; the message is ours and safe to return."""

    def __init__(self, code: int, message: str, lines: list[str] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.lines = lines or []  # a refusal's further lines, answered as {error, lines}


def bad(message: str) -> HttpError:
    return HttpError(400, message)


def posix(p) -> str:
    return str(p).replace("\\", "/")


beats_check = fp.beats_check


def positive_number(v):
    """The value when it is a real number above zero, else None (a ledger can hold anything)."""
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0 else None


plain_relative, resolve_inside = files_.plain_relative, files_.resolve_inside
is_hidden_part = shot_pictures.hidden  # never served or listed


def clean_filename(name) -> str:
    """A file or folder name Windows keeps as written: NFC, no control or bidi characters, no trailing dot or space
    in the name or its stem, and no reserved device name (CON, COM¹, CONIN$ ...). Returns the NFC form."""
    if not isinstance(name, str) or not name:
        raise bad("name must be a plain file name")
    n = unicodedata.normalize("NFC", name)
    if any(unicodedata.category(c) in ("Cc", "Cf") for c in n) or n[-1] in ". ":
        raise bad("name must be a plain file name")
    for stem in {n.split(".")[0], Path(n).stem}:
        if stem.endswith((" ", ".")) or unicodedata.normalize("NFKC", stem).strip(" .").casefold() in RESERVED:
            raise bad("name must be a plain file name")
    return n


def url_path(*segments: str) -> str:
    return "/".join(quote(s, safe="") for s in segments)


ASIDE = ("notice:", "note:", "problem:")  # a tool's added lines after its own line: never the line a write reports


def last_line(text: str) -> str:
    """The tool's own last line: its notice, note and problem lines are skipped (they travel apart, see asides)."""
    rows = [r.strip() for r in text.splitlines() if r.strip() and not r.strip().startswith(ASIDE)]
    return rows[-1] if rows else ""


def asides(text: str, prefix: str) -> list[str]:
    """The tool's lines that start with `prefix` ("notice:"), without it."""
    return [r.strip()[len(prefix):].strip() for r in text.splitlines() if r.strip().startswith(prefix)]


CRASH = re.compile(r'Traceback \(most recent call last\)|^\s*File ".*", line \d+', re.M)


def refusal(err: str, out: str) -> str | None:
    """The tool's own refusal (the text after its `error: ` line), or None when the output is anything else: a crash,
    a traceback, a message in no known shape. The caller then logs it and answers generically."""
    if CRASH.search(err or "") or CRASH.search(out or ""):
        return None
    lines = (err or "").splitlines()
    for i, line in enumerate(lines):
        if line.startswith("error: "):
            return "\n".join(lines[i:]).strip()[len("error: "):] or None
    return None


def need_text(body: dict, key: str, limit: int, required: bool = True) -> str | None:
    v = body.get(key)
    if v is None or (isinstance(v, str) and not v.strip()):
        if required:
            raise bad(f"{key} is required")
        return None
    if not isinstance(v, str):
        raise bad(f"{key} must be text")
    if len(v) > limit:
        raise bad(f"{key} is too long: keep it under {limit} characters")
    return v


def need_id(body: dict, key: str) -> str:
    v = body.get(key)
    if not isinstance(v, str) or len(v) > 120 or not fp.ID_RE.fullmatch(v):
        raise bad(f"{key} must be an id (letters, digits, _ . or -)")
    return v


def as_number(v, what: str, lo: float = 0.0, hi: float = 1e6, above: bool = False) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        raise bad(f"{what} must be a number")
    try:
        x = float(v)
    except ValueError:
        raise bad(f"{what} must be a number")
    if not math.isfinite(x) or x > hi or x < lo or (above and x <= lo):
        raise bad(f"{what} must be a number {'above' if above else 'from'} {lo:g} and at most {hi:g}")
    return x


def opt_t(body: dict) -> str | None:
    if body.get("t") is None:
        return None
    return f"--t={as_number(body['t'], 't'):.3f}"


def clean_name(value, what: str) -> str:
    """A cast or place name: printable, no leading dash (it would read as an option)."""
    if not isinstance(value, str):
        raise bad(f"{what} is required")
    v = value.strip()
    if (not v or len(v) > 80 or v.startswith("-")
            or any(unicodedata.category(c) in ("Cc", "Cf") for c in v)):
        raise bad(f"{what} must be 1 to 80 characters and not start with a dash")
    return v


def label_text(value, limit: int = 120) -> str:
    """Words for the panel prompt: letters, digits and plain punctuation only (the text is a command argument)."""
    if not isinstance(value, str):
        return ""
    return re.sub(r"[^A-Za-z0-9 _.,:;/#()'+-]", "", value)[:limit].strip()


PROVIDER_REFUSED = "the provider did not make this video"


def hide_provider_reply(rec):
    """A take record (or take-log entry) with the provider's reply the runner kept in `error` replaced: `failed` true
    and one plain sentence. The reply itself is never answered to a client."""
    if isinstance(rec, dict) and rec.get("error") not in (None, "", False):
        rec["error"] = PROVIDER_REFUSED
        rec["failed"] = True
    return rec


def hide_replies(x):
    """A copy of any value of the ledger with every provider reply inside it hidden (hide_provider_reply)."""
    if isinstance(x, dict):
        return hide_provider_reply({k: hide_replies(v) for k, v in x.items()})
    return [hide_replies(v) for v in x] if isinstance(x, list) else x


def safe_words(value, limit: int = 1000) -> str:
    """label_text over text whose line breaks and runs of space become one space."""
    return label_text(" ".join(value.split()), limit) if isinstance(value, str) else ""


MAX_VALUE = 300          # a before or after value in a change, as short text
MAX_LIST = 100
MAX_VERSIONS = 1000  # versions named in one removal
TEXT_KINDS = ("story", "script", "song", "beats", "plan", "prompt")
PROJECT_TEXT = ("story", "script", "song")
SIZE_RE = re.compile(r"\d{1,5}[xX]\d{1,5}")
CONTEXT_RE = re.compile(r"none|[A-Za-z0-9][A-Za-z0-9_.-]{0,119}/\d{1,5}")


def parser_choices(cmd: str, dest: str) -> tuple:
    """The choices fp's own parser gives an option (for a vocabulary fp keeps nowhere else)."""
    import argparse as _ap
    sub = next(a for a in fp.build_parser()._actions if isinstance(a, _ap._SubParsersAction))
    return tuple(next(a.choices for a in sub.choices[cmd]._actions if a.dest == dest))


LEARN_STATES = parser_choices("learn", "state")


def num_arg(x: float) -> str:
    """A number as a command argument, to the microsecond, without a float's tail."""
    return format(x, ".6f").rstrip("0").rstrip(".") if not float(x).is_integer() else str(int(x))


def targets_package_name() -> str:
    """The compiled package's file name in a job folder (targets.PACKAGE), read once targets.py is there."""
    try:
        return fp.load_targets().PACKAGE
    except fp.UserError:
        return "package.json"


@lru_cache(maxsize=16)
def compare_rows(a: str, b: str) -> list[dict]:
    """compare.rows, kept for a page that asks again after every change."""
    return compare.rows(a, b)


def settings_in_file(argv: list[str], folder: Path) -> tuple[list[str], str]:
    """(claude_command's line with its settings named as a file in `folder`, what that file holds)."""
    at = argv.index("--settings") + 1
    return [*argv[:at], str(folder / SETTINGS_FILE), *argv[at + 1:]], argv[at]


def turn_limits(texts: int) -> int:
    """How many times the turn's time limit a turn that redrafts so many texts gets."""
    return max(1, math.ceil(texts / REDRAFTS_A_LIMIT))


def cap_value(s: str) -> str:
    return s if len(s) <= MAX_VALUE else s[:MAX_VALUE - 3] + "..."


FOUND_WORDS = {"waiting": "found", "accepted": "made", "struck": "left out"}  # a film or scene from session notes


def session_row(c: dict, titles: dict) -> dict | None:
    """A change inside session notes as {field, before, after} in plain words; None for what another row says already.
    titles: {(session, candidate): "Film \"T\""}, of the notes as they are."""
    p, was, now = c["path"], c.get("before"), c.get("after")
    side = lambda word: tuple(word(x) for x in (was, now))
    if len(p) == 2:
        field, sides = "Session notes", side(lambda x: x.get("title", "") if isinstance(x, dict) else "")
    elif p[2] == "candidates" and len(p) in (4, 5) and p[3] != fp.changes.ORDER:
        whole = next((x for x in (was, now) if isinstance(x, dict)), None)
        if len(p) == 5 and p[4] != "state":
            return None
        field = (f"{str(whole.get('is')).capitalize()} \"{whole.get('title')}\"" if whole
                 else titles.get((p[1], p[3]), "A film or scene drafted before"))
        sides = side(lambda x: FOUND_WORDS.get(x.get("state") if isinstance(x, dict) else x, ""))
    elif p[2] == "campaign" and len(p) >= 4 and p[3] != fp.changes.ORDER:
        field, tail = "Change to the campaign file", p[4:]
        if not tail:
            sides = side(lambda x: "" if not isinstance(x, dict) else "written" if x.get("written") else "struck" if x.get("struck")
                         else "drafted" if (x.get("new") or {}).get("sha1") else "started")
        elif tail in (["written"], ["struck"]):
            sides = side(lambda x: tail[0] if x else "drafted")
        elif tail == ["new", "sha1"]:
            sides = side(lambda x: "drafted" if x else "started")
            sides = ("drafted", "drafted again") if sides[0] == sides[1] else sides
        else:
            return None
    else:
        return None
    return {"field": field, "before": cap_value(sides[0]), "after": cap_value(sides[1])}


def check_arg(a, raw):
    """One argument as the fp command takes it (str, list of str or bool), or a 400 naming the field."""
    k, what = a.kind, a.key
    if k == "id":
        if not isinstance(raw, str) or len(raw) > 120 or not fp.ID_RE.fullmatch(raw):
            raise bad(f"{what} must be an id (letters, digits, _ . or -)")
        return raw
    if k == "name":
        return clean_name(raw, what)
    if k in ("text", "words", "body", "key"):
        if not isinstance(raw, str):
            raise bad(f"{what} must be text")
        if len(raw) > a.limit:
            raise bad(f"{what} is too long: keep it under {a.limit} characters")
        if any(unicodedata.category(c) in ("Cc", "Cf") and c not in "\n\t\r" for c in raw):
            raise bad(BAD_TEXT)
        if k in ("words", "body", "key") and not raw.strip():
            raise bad(f"{what} needs the director's words" if k == "words" else f"{what} is required")
        if k == "key" and any(c in raw for c in "\n\t\r"):
            raise bad(f"{what} must be an item key")
        return raw
    if k == "num":
        if a.clear and raw == "":
            return ""
        return num_arg(as_number(raw, what, a.lo, a.hi, a.above))
    if k in ("int", "choice") and a.clear and raw == "":
        return ""
    if k == "int":
        if isinstance(raw, bool) or not isinstance(raw, int) or not a.lo <= raw <= a.hi:
            raise bad(f"{what} must be a whole number from {a.lo:g} to {a.hi:g}")
        return str(raw)
    if k in ("bool", "switch"):
        if not isinstance(raw, bool):
            raise bad(f"{what} must be true or false")
        return raw if k == "switch" else ("on" if raw else "off")
    if k == "assistant":
        if raw == "" and a.clear:
            return ""
        if assistants.named(raw) is None:
            raise bad(f"{what} must be an assistant: {fp.TURN_MODELS}")
        return raw
    if k == "choice":
        if raw not in a.choices:
            raise bad(f"{what} must be one of: {', '.join(a.choices)}")
        return raw
    if k in ("ids", "names", "tags"):
        if not isinstance(raw, list) or len(raw) > MAX_LIST:
            raise bad(f"{what} must be a list of at most {MAX_LIST}")
        out = []
        for x in raw:
            if k == "ids":
                if not isinstance(x, str) or len(x) > 120 or not fp.ID_RE.fullmatch(x):
                    raise bad(f"{what} must list ids (letters, digits, _ . or -)")
            elif k == "names":
                x = clean_name(x, what)
                if "," in x:
                    raise bad(f"{what} must list names without commas")
            elif not isinstance(x, str) or not fp.TAG_RE.fullmatch(x.lower()):
                raise bad(f"{what} must list tags: lowercase letters, digits and -, at most 32 characters")
            out.append(x)
        return ",".join(out)
    if k == "range":
        if not isinstance(raw, list) or len(raw) != 2:
            raise bad(f"{what} must be [start, end] in seconds")
        lo, hi = (as_number(x, what, 0, 36000) for x in raw)
        if hi < lo:
            raise bad(f"{what} must end at or after its start")
        return [num_arg(lo), num_arg(hi)]
    if k == "object":  # fp checks what it holds
        if not isinstance(raw, dict):
            raise bad(f"{what} must be an object")
        return raw
    if k == "words_by_name":
        if not isinstance(raw, dict) or not raw or not all(isinstance(x, str) for x in raw.values()):
            raise bad(f"{what} must be names, each with its words")
        text = json.dumps(raw, ensure_ascii=False)
        if len(text) > a.limit:
            raise bad(f"{what} is too long: keep it under {a.limit} characters")
        return text
    if k == "rows":
        if not isinstance(raw, list) or len(raw) > MAX_LIST or not all(isinstance(x, dict) for x in raw):
            raise bad(f"{what} must be a list of at most {MAX_LIST} rows")
        text = json.dumps(raw, ensure_ascii=False)
        if len(text) > a.limit:
            raise bad(f"{what} is too long: keep it under {a.limit} characters")
        return text
    if k == "size":
        if not isinstance(raw, str) or not SIZE_RE.fullmatch(raw):
            raise bad(f"{what} must be WxH in pixels, like 1280x720")
        return raw
    if k == "context":
        if not isinstance(raw, str) or not CONTEXT_RE.fullmatch(raw):
            raise bad(f"{what} must be <take id>/<version number> or none")
        return raw
    if k == "lines":
        if not isinstance(raw, list) or len(raw) > MAX_VERSIONS or not all(type(x) is int and 0 < x < 10 ** 7 for x in raw):
            raise bad(f"{what} must be a list of line numbers")
        return raw
    if k == "version":
        if isinstance(raw, int) and not isinstance(raw, bool):
            raw = str(raw)
        if not isinstance(raw, str) or not VERSION_RE.fullmatch(raw):
            raise bad(f"{what} must be a version like v2")
        return "v" + str(int(raw.lstrip("vV")))
    if k == "versions":
        if not isinstance(raw, list) or not raw or len(raw) > MAX_VERSIONS:
            raise bad(f"{what} must be a list of versions like v2")
        return ",".join(check_arg(Arg(what, "version"), x) for x in raw)
    if k == "file":
        if not isinstance(raw, str) or (not raw.strip() and not a.clear):
            raise bad(f"{what} must be a file of this project")
        return raw.strip()
    raise ValueError(f"unknown argument kind {k}")


@dataclass(frozen=True)
class Arg:
    """One argument of a field op: its body key, kind (check_arg), fp flag (None: a positional placeholder of the
    command), whether it is required, its limits, and for a file the extensions and the folder an inbox file moves to."""
    key: str
    kind: str
    flag: str | None = None
    required: bool = False
    limit: int = fp.ABOUT_MAX
    lo: float = 0.0
    hi: float = 36000.0
    above: bool = False
    choices: tuple = ()
    exts: tuple = ()
    to: str | None = "refs"
    clear: bool = False
