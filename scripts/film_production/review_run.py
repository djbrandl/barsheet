"""Have Gemini review one item's pictures, video or sound, and keep its report (contract 4, Part 7).

    python scripts/film_production/review_run.py <project> <item key>        # dry run: the brief and what would go
    python scripts/film_production/review_run.py <project> <item key> --go   # sends it through Google's `agy` CLI
    options: --file F (one file of the item), --brief review|arc|layout|shots (arc: a library video read as the start of a
             story: events in order, the turn, shots and their lengths, story-carrying words, the ending; layout: a library
             video read as a 3D set with cameras, with the stills the 3D Blockout page made of it: clip_layout.py;
             shots: a library video read as scenes and shots, with sheets of a picture of each: clip_shots.py),
             --reviewer-tool PATH (env FILM_REVIEW_TOOL; default `agy` on PATH, else %LOCALAPPDATA%/agy/bin/agy.exe),
             --model M, --max-mb 20, --timeout S (600; 1500 for layout), --ffmpeg PATH (env FILM_FFMPEG),
             --ffprobe PATH (env FILM_FFPROBE), --fp PATH (env FILM_FP: the fp used to register), --expect MARK

The reviewer is recorded as `gemini` in the ledger; the tool that reaches it is the Antigravity CLI `agy`, run
headless on the owner's cached sign-in. The brief asks the report to open with one FILE CHECK line per file. A video's or
sound's (its duration, whether it has sound) is compared with ffprobe; a picture counts as read only when the tool's own
record of its steps shows that it opened that very file. What fails marks the report "not verified as having read the
file", without discarding it.

A take goes with what it is compared with: the shot list, in the brief, and the picture of each cast member and place of
its shots (the sheet, the plate, else one the job sends of them). A picture never blocks a review: what has none, and what
does not fit the cap or MAX_PICTURES, is named as not sent. A take, a guide, an animatic, stills and a board are asked
for their facts as fields too (review_flags.py): they are filed as flags on the shots with the report. The dry run ends with `expect: <mark>`, a mark of the brief and
the files' contents; with --expect MARK, --go refuses when they are no longer those.

Items (the desk's thread keys): take:<jid>/<n>; rung:<sid>/blockout (the guide), rung:<sid>/previs (the animatic),
rung:<sid>/stills and rung:<sid>/refs (the version's pictures, at most MAX_PICTURES); shot:<id> (its current board,
else its painted frame); library:<rNNN>; cast:<name> (the sheet); location:<name> (the plate); film:<fid> (its whole
cut, cut_reel.py: the approved takes and the laid sound joined into one file in the run's temp folder, never kept; the answer
also gives the time each shot is seen, kept beside the report as <same stem>.cut.json). The brief is compiled from the ledger; it asks for timed facts and forbids a verdict, a score, a ranking and advice on keeping the item.

--go copies the file(s), or a 720p proxy with the sound kept when over the cap, into a fresh temp folder that holds
nothing else, runs the tool there one-shot (never with an auto-approve flag) with a timeout, writes
reviews/<item slug>_<UTC stamp>.md in the project (header of facts, the brief, Gemini's text with its paths into the
temp folder cut down to the file's name) and its run log beside it (<same stem>.log: the tool's raw output lives only
there, the temp folder written as <run folder>), registers the report with
`fp report <p> add --item KEY --by gemini --file <report> --of <reviewed file> [--model M]` and removes the temp
folder. A dry run sends and writes nothing. Inside a desk Claude turn (FILM_DESK_PANEL present in the
environment, even empty) --go is always refused: a review starts only from the director's button.

Exit codes: 0 done (dry run printed, or report written and registered); 1 bad input; 2 ledger missing or corrupt;
3 refused (nothing was sent); 4 the review failed (no report, or the reviewer could not open the file); 5 the tool
has no sign-in (`agy login`); 6 the plan's quota is used up; 7 the report was written but not registered (the line
says how to register it by hand); 8 the tool reported that it used AI credits, which cost money past the plan (a report
it gave is kept and registered).

The tool never spends past the plan: gemini_tool.py pins its settings and the variables that reach it, and nothing is sent
while any settings file of its own has paid credits on or cannot be read, or it has a hooks file (gemini_tool.not_now: asked at the
dry run and again before the start). Its own rules and skills are named in the list. No text goes that a Gemini turn would not be given:
one that holds a key, has a key file's name, is a hard link or lies outside the world refuses the review and is named (withheld).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from film_production import arrivals, clip_layout, clip_shots, cut_reel, fp, gemini_tool, review_flags, targets  # noqa: E402
from film_production.core import cut as cut_, files as files_, film_format, guises, idents, shelf  # noqa: E402
from film_production.core.paid_model import FRAMING  # noqa: E402

EXIT_OK, EXIT_INPUT, EXIT_LEDGER, EXIT_REFUSED, EXIT_FAILED, EXIT_SIGNIN, EXIT_QUOTA, EXIT_UNREGISTERED, EXIT_CREDITS, EXIT_TURNED = range(10)
DEFAULT_MAX_MB = 20.0
DEFAULT_TIMEOUT_S = 600
LAYOUT_TIMEOUT_S = 1500  # a clip read as a 3D set: every person in every picture. 25 pictures took nine minutes
PROXY_TIMEOUT_S = 900
FP_TIMEOUT_S = 120
MAX_PICTURES = 12  # a folder of pictures goes as one request of at most this many; more needs --file
PROXY_HEIGHT = 720
PICTURE_ROOM = 400_000  # bytes kept free for each picture that goes with a take as a proxy
PROMPT_MAX = 12000  # characters of a prompt quoted in a brief (the brief travels in -p, on the command line)
CMDLINE_MAX = 30000  # Windows CreateProcess takes 32767 characters
DURATION_TOL_S = 0.5
UNSHRUNK, CHANGED, UNREADABLE = ("a smaller copy of it could not be made", "it changed while it was being prepared",
                                 "it cannot be read")  # why a file did not get into the run's folder
UNREAD = "not confirmed as opened: "  # in a report's read check, before the pictures to compare with that were not
CHECK = re.compile(r"^\W*FILE CHECK:\s*(?P<name>[^:\s]+)\s*:\s*(?P<rest>.*)$", re.I | re.M)
REVIEWS = "reviews"
NOT_AS_KEPT = "what is in its place now is not what was added to the world, so it does not go without a press"
OUTSIDE = "its file is not in the world's folder, so it does not go without a press"
NOT_YOURS = "Claude added it after the switch went on, so it does not go without a press"
OVER = ("it no longer goes by itself: review on arrival was switched off, or the version or picture was ruled, replaced, reviewed or "
        "moved out of the film meanwhile")
AGAIN = "then send the review again"
HANDED = "handed to Gemini's tool: "  # the output's line from which on the files may have left this PC
IMAGE_EXT = fp.REF_KINDS["image"]
VIDEO_EXT = fp.REF_KINDS["video"]
AUDIO_EXT = fp.REF_KINDS["audio"]
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}")
ANIMATIC = re.compile(r"animatic_v\d+\.mp4", re.I)
RUNG_KINDS = {"blockout": "guide", "previs": "animatic", "stills": "stills", "refs": "refs"}
KEY_USAGE = ("take:<jid>/<n>, rung:<sid>/blockout|previs|stills|refs, shot:<id>, library:<rNNN>, cast:<name>, "
             "location:<name>, prop:<name> or film:<fid>")
READERS = ("view_file", "read_file")  # the tool's own names for opening one file
PATH_KEY = re.compile(r"(?:absolute|file)?_?path|(?:file|target)_?(?:uri|file)?", re.I)  # and for which one
# a run's folder with the way to it: from a drive's letter (its names may hold spaces), else one word
_INTO = (r"(?:file:/+)?(?:[A-Za-z]:[\\/][^\n\"'`()<>\[\]|:*?]{0,300}?|[^\s\"'`()<>\[\]|]{0,300}?)"
         r"film_review_[0-9a-f]{32}(?![0-9a-z])")
INTO = re.compile(rf"{_INTO}(?P<sep>[\\/]+(?=\w))?", re.I)
LINK = re.compile(rf"\[(?P<words>[^\]\n]*)\]\(<?{_INTO}[\\/]*(?P<name>[^()\s>]*)>?\)", re.I)
# a console tool started by one without a console opens a window of its own
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
# the plan is used up, as far as the tool says; and a limit of the moment, which says nothing of the plan
_SPAN = r"(?:daily|weekly|monthly|plan|per[ -](?:day|week|month))"
PLAN_OUT = re.compile(rf"credits? balance|out of credits|\b{_SPAN}\b.{{0,40}}\b(?:quota|limit)|\b(?:quota|limit)\b.{{0,40}}\b{_SPAN}\b", re.I)
TURNED = re.compile(r"\b429\b|rate[ -]?limit|too many requests|per[ -](?:minute|second)|overloaded", re.I)
QUOTA = re.compile(r"\bquota", re.I)
EXHAUSTED = re.compile(r"resource[_ ]exhausted", re.I)
SIGNIN = re.compile(r"authentication required|not (?:signed|logged) in|sign[ -]?in|log[ -]?in|unauthenticated|"
                    r"credential|\b401\b", re.I)
CREDITS = "the agy tool reports that it used AI credits, which cost money past the plan"
DENIED = re.compile(r"den(?:y|ied)|not approved|approval|permission", re.I)
READING = re.compile(r"read|view|open|file|media|video|image", re.I)
PANEL_REFUSAL = "a review is started by the director, from the item's Review with Gemini button"
RULES = ("Rules: describe only what is seen and heard, with timestamps (mm:ss.s) wherever the file has time. Do not give "
         "a quality judgment, a score, a rating or a ranking. Do not advise whether to keep, reject, redo or change the "
         "item. Where something cannot be told from the file, say so.")


class Refused(Exception):
    """Nothing was sent: exit 3, message only."""


def media_kind(p: Path) -> str | None:
    ext = p.suffix.lower()
    return "image" if ext in IMAGE_EXT else "video" if ext in VIDEO_EXT else "audio" if ext in AUDIO_EXT else None


def mb(n: int) -> str:
    return f"{n / 1e6:.1f} MB"


def clock(s) -> str:
    s = max(0.0, float(s))
    return f"{int(s // 60):02d}:{s % 60:04.1f}"


def q(text) -> str:
    return '"' + str(text).replace("\n", " ").strip() + '"'


def tool_cmd(path: str) -> list[str]:
    """A stand-in written in Python runs with this interpreter; anything else is run as it is."""
    return [sys.executable, path] if path.lower().endswith(".py") else [path]


def find_tool(explicit: str | None) -> str | None:
    if explicit:
        return explicit if Path(explicit).is_file() or shutil.which(explicit) else None
    hit = shutil.which("agy")
    if hit:
        return hit
    local = Path(os.environ.get("LOCALAPPDATA") or "") / "agy" / "bin" / "agy.exe"
    return str(local) if os.environ.get("LOCALAPPDATA") and local.is_file() else None


# --------------------------------------------------------------------------- the agy command line (one place)
def file_line(names: list[str], beside: list[str] = ()) -> str:
    """How the file is handed over: by its plain name in the run's folder. agy has no file flag and its docs do
    not say how a local media file reaches a -p prompt; this line is the assumption, unverified until agy is run.
    beside: the pictures that go with it to be compared with."""
    many = len(names) > 1
    with_ = f", with the pictures to compare it with: {', '.join(beside)}" if beside else ""
    return (f"The file{'s' if many else ''} to review {'are' if many else 'is'} in the current folder: "
            f"{', '.join(names)}{with_}. Open {'each one' if many or beside else 'it'} and look at it (watch and listen to "
            f"a video or sound file) before you answer.")


def reviewer_command(tool: list[str], prompt: str, model: str | None, timeout_s: float) -> list[str]:
    """Google's Antigravity CLI, headless, from its docs (antigravity.google/docs/cli/reference and /headless):
    `agy -p "<prompt>" --output-format stream-json --print-timeout <N>m <gemini_tool.arguments> [--model <slug>]`, started in the run's folder
    (there is no --cwd flag). Never --dangerously-skip-permissions: every action but reading a file is denied by name, and in
    this permission mode, whatever the owner's own is, one without a rule has to be asked for, which a headless run cannot."""
    minutes = max(1, int(-(-timeout_s // 60)))
    held = gemini_tool.settings(toolPermission="request-review", permissions=gemini_tool.denied(("read_file",), tool[-1]))
    cmd = [*tool, "-p", prompt, "--output-format", "stream-json", "--print-timeout", f"{minutes}m", *gemini_tool.arguments(held)]
    if model:
        cmd += ["--model", model]
    return cmd


def environment(env, stand_in: bool = False) -> dict:
    """What agy is started with: gemini_tool's list; a test's stand-in, a .py file, gets the STUB_ variables it reads too."""
    return gemini_tool.environment(env) | ({k: v for k, v in env.items() if k.upper().startswith("STUB_")} if stand_in else {})


def events(out: str) -> list[dict]:
    """agy's own record of the run, one JSON object a line: init, step_update and the closing result."""
    found = []
    for line in (out or "").split("\n"):
        try:
            obj = json.loads(line[max(line.find("{"), 0):])
        except (ValueError, RecursionError):
            continue
        if isinstance(obj, dict):
            found.append(obj)
    return found


def envelope(out: str) -> dict | None:
    """The closing result {conversation_id, status, response, error, ...}: in its event or, when the tool prints it so, by
    itself; or None."""
    for obj in reversed(events(out)):
        obj = obj.get("result") if obj.get("event") == "result" else obj
        if isinstance(obj, dict) and "status" in obj:
            return obj
    return None


def call_of(obj: dict) -> tuple[dict, dict]:
    """(step, its call) of a step_update that is a tool's; empty ones for any other line."""
    step = obj.get("step_update") if obj.get("event") == "step_update" else None
    if not isinstance(step, dict) or step.get("step_type") != "tool":
        return {}, {}
    info = step.get("tool_info")
    return step, info if isinstance(info, dict) else {}


def opened(out: str, folder: Path, names: list[str]) -> set[str]:
    """The files of the run's folder that the tool's record shows as opened: a finished call of a tool that reads one file,
    without an error, on that very path. A folder listed, a search and any other call prove nothing."""
    want, calls, found = {(folder / n).resolve(): n for n in names}, {}, set()
    for obj in events(out):
        step, info = call_of(obj)
        if not step:
            continue
        call = calls.setdefault(str(step.get("step_index")), {})  # what it was given can stand on an earlier line of it
        call.update({k: v for k, v in info.items() if v not in (None, "", {})})
        given = call.get("parameters")
        if (step.get("state") != "DONE" or (call.get("name") or step.get("tool_name")) not in READERS
                or call.get("error") or step.get("error") or not isinstance(given, dict)):
            continue
        for k, v in given.items():
            if not PATH_KEY.fullmatch(str(k)) or not isinstance(v, str):
                continue
            if v.lower().startswith("file:"):
                v = unquote(re.sub(r"^file:(?:/+(?=[A-Za-z]:)|//)?", "", v, flags=re.I))
            try:
                hit = want.get((folder / v).resolve())
            except (OSError, ValueError):
                continue
            if hit:
                found.add(hit)
    return found


def plain(text: str, folder: str = "") -> str:
    """The text with each path into a run's folder cut down to the file's name, a link to one to its words. folder: what
    stands for the folder where that must still be seen (the log)."""
    if not folder:
        text = LINK.sub(lambda m: m["words"] or m["name"], text)
    return INTO.sub(lambda m: f"{folder}/" if folder and m["sep"] else folder or ("" if m["sep"] else "the run's folder"), text)


def credits_used(out: str, err: str) -> bool:
    """Whether agy says it spent credits or has them on, in its record or its notices; never read from the answer's words or
    from what a file it opened says."""
    said = events(out)
    for obj in said:
        call_of(obj)[1].pop("output", None)
    return gemini_tool.names_credits(said) or gemini_tool.says_credits_used(err, notices=True)


def parse_answer(out: str) -> tuple[str, str | None, str | None]:
    """(report text, status, error text) from agy's envelope. Only status SUCCESS with a non-empty response is a report;
    output that is not the envelope is no report."""
    obj = envelope(out)
    if obj is None:
        return "", None, None
    text = obj.get("response")
    err = obj.get("error")
    err_text = None if err in (None, "", {}) else (err if isinstance(err, str) else json.dumps(err))
    if isinstance(text, str):
        text = text.encode("utf-8", "replace").decode("utf-8")  # half a character pair cannot be written to a file
    return (text if isinstance(text, str) else ""), str(obj.get("status") or "").upper(), err_text


def denied_reads(stderr: str, sends: list[dict]) -> list[tuple[str, list[dict]]]:
    """The soft-denied tool notices (the run goes on and exits 0) about opening a file: each with the files it names."""
    out = []
    for line in (stderr or "").splitlines():
        named = [s for s in sends if re.search(rf"(?<![\w.-]){re.escape(s['name'])}(?![\w-])", line)]
        if DENIED.search(line) and (named or READING.search(line)):
            out.append((line.strip(), named))
    return out


# --------------------------------------------------------------------------- did it read the file
def probe(ffprobe: list[str] | None, f: Path) -> dict | None:
    """{"duration", "sound", "size"} from ffprobe, or None when it cannot tell."""
    if not ffprobe:
        return None
    try:
        r = subprocess.run([*ffprobe, "-v", "error", "-show_entries",
                            "format=duration:stream=codec_type,width,height", "-of", "json", str(f)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                           creationflags=NO_WINDOW)
        obj = json.loads(r.stdout or "{}")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    streams = obj.get("streams") or []
    vid = next((s for s in streams if s.get("codec_type") == "video" and s.get("width")), None)
    try:
        dur = float((obj.get("format") or {}).get("duration"))
    except (TypeError, ValueError):
        dur = _packets_end(ffprobe, f) if vid else None
    return {"duration": dur, "sound": any(s.get("codec_type") == "audio" for s in streams),
            "size": (int(vid["width"]), int(vid["height"])) if vid else None}


def _packets_end(ffprobe: list[str], f: Path) -> float | None:
    """The second at which the last packet of a file ends: a screen recording (a .webm) may not say how long it is."""
    try:
        r = subprocess.run([*ffprobe, "-v", "error", "-show_entries", "packet=pts_time,duration_time", "-of", "json", str(f)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, creationflags=NO_WINDOW)
        return max(float(p["pts_time"]) + float(p.get("duration_time") or 0) for p in json.loads(r.stdout or "{}")["packets"] if p.get("pts_time"))
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        return None


def misread(s: dict, rest: str | None) -> str | None:
    """What speaks against its having been read: for a picture, that the tool's record does not show it as opened; for a video
    or sound, a FILE CHECK line that does not agree with ffprobe's facts. None when nothing does."""
    facts = s.get("probe")
    if s["kind"] == "image":  # it is not shown a picture's size, and what it says of itself proves nothing
        if not s.get("opened"):
            return "the tool's own record does not show that it was opened"
        return "the reviewer says it did not open it" if rest and re.match(r"\W*(?:opened\W+)?no\b", rest, re.I) else None
    if rest is None:
        return "no FILE CHECK line"
    if facts is None:
        return "ffprobe could not read the sent file"
    m = re.search(r"([\d.]+)\s*s", rest)
    snd = re.search(r"sound\s*[:=]?\s*(yes|no)", rest, re.I)
    dur = float(m.group(1)) if m and m.group(1).replace(".", "", 1).isdigit() else None
    if (dur is None or facts["duration"] is None or abs(dur - facts["duration"]) > DURATION_TOL_S
            or snd is None or (snd.group(1).lower() == "yes") != facts["sound"]):
        return (f"stated {rest.strip()!r}; ffprobe {facts['duration']} s, "
                f"sound {'yes' if facts['sound'] else 'no'}")
    return None


def misreads(text: str, sends: list[dict]) -> list[tuple[dict, str]]:
    """The files not shown to have been read, each with why."""
    stated = {m.group("name").strip("`*'\"").lower(): m.group("rest") for m in CHECK.finditer(text)}
    return [(s, why) for s in sends if (why := "the reviewer was not allowed to open it" if s.get("denied")
                                        else misread(s, stated.get(s["name"].lower())))]


def unopened(text: str, sends: list[dict], lost: list[dict] = ()) -> list[tuple]:
    """The sheets and plates the answer does not confirm as opened, as to_compare names them, those that could not be
    sent (lost) with them; where only some of its pictures are missing, the words say part."""
    wrong = [s["name"] for s, _ in misreads(text, sends)] + [s["name"] for s in lost]
    beside = [s for s in [*sends, *lost] if s.get("shows")]
    out = []
    for ref in dict.fromkeys(r for s in beside for r in s["refs"]):
        missed = [s["name"] in wrong for s in beside if ref in s["refs"]]
        if any(missed):
            out.append(ref if all(missed) else (*ref[:2], f"part of {ref[2]}"))
    return out


def read_check(text: str, sends: list[dict]) -> tuple[bool, str]:
    """(verified, words for the report header): each file against ffprobe's facts or the tool's own record. Verified is
    about the files under review; a picture sent to compare with that was not confirmed as opened is named beside it."""
    wrong = misreads(text, sends)
    notes = [f"{s['name']}: {why}" for s, why in wrong if not s.get("shows")]
    unread = [s["shows"] for s, _ in wrong if s.get("shows")]
    tail = f"; {UNREAD}{', '.join(unread)}" if unread else ""
    if not notes:
        pictures = [s["kind"] == "image" for s in sends if not (unread and s.get("shows"))]
        by = ["ffprobe"] * (not all(pictures)) + ["the tool's own record of what it opened"] * any(pictures)
        return True, f"matches {' and '.join(by)} for {'the reviewed file' if unread else 'every file'}{tail}"
    return False, "not verified as having read the file (" + "; ".join(notes) + ")" + tail


def check_request(sends: list[dict]) -> str:
    lines = ["Start the report with one line per file, before anything else, exactly in this form:"]
    for s in sends:
        lines.append(f"FILE CHECK: {s['name']}: " + ("opened <yes|no>" if s["kind"] == "image"
                                                     else "duration <seconds> s, sound <yes|no>"))
    return "\n".join(lines)


def trouble(text: str) -> str:
    """quota | turned | signin | failed, from the tool's raw output. quota: the plan is used up; turned: too much at once, or it
    does not say which."""
    if PLAN_OUT.search(text):
        return "quota"
    if TURNED.search(text):
        return "turned"
    if QUOTA.search(text):
        return "quota"
    if EXHAUSTED.search(text):
        return "turned"
    if SIGNIN.search(text):
        return "signin"
    return "failed"


def turned_words(text: str) -> str:
    """The tool's own phrase for a limit of the moment ("too many requests"): only one known here, never the rest of its output."""
    return max((m[0] for p in (TURNED, EXHAUSTED) for m in p.finditer(text)), key=len, default="").replace("_", " ").lower()


def sent_size(n: int) -> str:
    return mb(n) if n >= 1e6 else f"{max(1, round(n / 1000))} KB"


# --------------------------------------------------------------------------- the item
class Item:
    def __init__(self, key: str, kind: str, label: str, root: Path, files: list[Path], **ctx):
        self.key, self.kind, self.label, self.root, self.files = key, kind, label, root, files
        self.ctx = ctx


def need_media(p: Path, what: str) -> Path:
    if not p.exists():
        raise fp.UserError(f"{what} is missing on disk: {fp.posix(p)}")
    if p.is_file() and media_kind(p) is None:
        raise fp.UserError(f"{what} is not a picture, video or sound file: {fp.posix(p)}")
    return p


def folder_media(d: Path, kinds=("image", "video", "audio")) -> list[Path]:
    return sorted((p for p in d.rglob("*") if p.is_file() and p.name.lower() not in fp.IGNORED_FILES
                   and media_kind(p) in kinds), key=lambda p: p.relative_to(d).as_posix())


def pictures_of(root: Path) -> list[Path]:
    if root.is_file():
        return [root]
    pics = folder_media(root, ("image",))
    panels = [p for p in pics if not p.name.upper().startswith("CONTACT_")]
    return panels or pics  # a contact sheet repeats the panels; it goes only when it is all there is


def find_job(L, jid: str):
    hit = next(((o, sc) for c, o, sc in fp.id_owners(L.data, jid) if c == "job"), None)
    if hit is None:
        raise fp.UserError(f"no take {jid}")
    return hit


def find_shot(L, shot_id: str):
    hit = next(((o, sc) for c, o, sc in fp.id_owners(L.data, shot_id) if c == "shot"), None)
    if hit is None:
        raise fp.UserError(f"no shot {shot_id}")
    return hit


def resolve(L, key: str) -> Item:
    kind, sep, ident = key.partition(":")
    if not sep or not ident:
        raise fp.UserError(f"bad item key {key!r}: use {KEY_USAGE}")
    if kind == "take":
        jid, sep, n = ident.partition("/")
        if not sep:
            raise fp.UserError(f"bad item key {key!r}: use take:<jid>/<n>")
        job, sc = find_job(L, jid)
        take = fp.find_take(job, n)
        f = need_media(fp.abs_path(L, take["path"]), f"version {n} of {jid}")
        return Item(key, "take", f"version {take['n']} of take {jid} (scene {sc['id']})", f, [f], sc=sc, job=job, take=take)
    if kind == "rung":
        sid, sep, rung = ident.partition("/")
        sc = fp.find_scene(L.data, sid)
        if not sep or rung not in fp.KINDS["scene"]:
            raise fp.UserError(f"bad item key {key!r}: use rung:<sid>/blockout|previs|stills|refs")
        if rung not in RUNG_KINDS:
            raise fp.UserError(f"the {rung} of {sid} is text; Gemini reviews pictures, video and sound "
                               f"(rungs: {', '.join(RUNG_KINDS)})")
        cur = fp.current(fp.slot("scene", sc, rung))
        if cur is None:
            raise fp.UserError(f"{sid} {rung} has no current version")
        root = need_media(fp.abs_path(L, cur["path"]), f"{sid} {rung} {cur['v']}")
        what = RUNG_KINDS[rung]
        if root.is_file():
            files = [root]
        elif what in ("guide", "animatic"):
            vids = folder_media(root, ("video",))
            pick = [p for p in vids if ANIMATIC.fullmatch(p.name)] if what == "animatic" else vids
            files = pick[:1] if len(pick) == 1 else []
            if not files:
                raise fp.UserError(f"{fp.posix(root)} holds {len(vids)} videos and no single "
                                   f"{'animatic_vNNN.mp4' if what == 'animatic' else 'guide'}: name one with --file")
        else:
            files = pictures_of(root)
        return Item(key, what, f"{sid} {rung} {fp.version_words(cur)}", root, files, sc=sc, version=cur)
    if kind == "shot":
        shot, sc = find_shot(L, ident)
        for art in ("board", "paint"):
            cur = fp.current(fp.slot("shot", shot, art))
            if cur:
                root = need_media(fp.abs_path(L, cur["path"]), f"shot {ident} {art} {cur['v']}")
                return Item(key, "board", f"shot {ident} {art} {fp.version_words(cur)}", root,
                            pictures_of(root), sc=sc, shot=shot, version=cur)
        raise fp.UserError(f"shot {ident} has no board or paint version")
    if kind == "library":
        entry = fp.find_ref(L.data, ident)
        if shelf.to_make(entry) and (some := choices(L, entry)):  # none is kept yet: one of those to choose from is named
            return Item(key, "library", f"a picture made for library entry {ident}", L.dir / fp.pictures.FOLDER,
                        some if len(some) == 1 else [], entry=entry)
        if shelf.to_make(entry):
            raise fp.UserError(f"library {ident} has no file yet, so there is nothing to look at")
        f = need_media(fp.abs_path(L, shelf.path(entry)), f"library {ident}")
        files = [f] if f.is_file() else folder_media(f)
        return Item(key, "library", f"library entry {ident}", f, files, entry=entry)
    if kind in guises.KINDS:
        book, field, _ = guises.KINDS[kind]
        entry = (L.data["bible"].get(book) or {}).get(ident)
        if entry is None:
            raise fp.UserError(f"no {kind} {ident}")
        if not (stored := guises.file(L.data, entry)):
            raise fp.UserError(f"{kind} {ident} has no {field}")
        root = need_media(fp.abs_path(L, stored), f"the {field} of {ident}")
        return Item(key, kind, f"the {field} of {kind} {ident}", root, pictures_of(root), name=ident, entry=entry)
    if kind == "film":
        film = fp.find_film(L.data, ident)
        shots = [sh for sc in fp.film_scenes(L.data, film) for sh in sc["shots"]]
        return Item(key, "cut", f"the whole cut of {film.get('title') or ident}", L.dir, [], film=film, sc={"shots": shots})
    raise fp.UserError(f"Gemini reviews {KEY_USAGE}; {key!r} is not one of those")


def choices(L, entry: dict) -> list[Path]:
    """The pictures made for a library entry to choose from, but for those that were removed."""
    files = [fp.abs_path(L, t["path"]) for t in shelf.takes(entry) if t.get("verdict") != shelf.ASIDE]
    return [f for f in files if f.is_file()]


def keep_back(L, item: Item) -> list[str]:
    """Take the pictures that were removed from those to choose from out of what goes: a sentence, or none."""
    gone = fp.pictures.removed(fp, L)
    left = [p for p in item.files if p.resolve() not in gone]
    n, item.files = len(item.files) - len(left), left
    if n and not left:
        raise fp.UserError(f"{'this picture was' if n == 1 else 'these pictures were'} removed from the ones to choose from, so "
                           f"{'it stays' if n == 1 else 'they stay'} on this PC")
    return [f"{'a picture' if n == 1 else f'{n} pictures'} removed from the ones to choose from"] if n else []


def pick_file(L, item: Item, value: str) -> None:
    if item.kind == "cut":
        raise fp.UserError("a whole cut goes as one file: --file does not go with it")
    f = fp.locate(L, value, "file")
    if item.kind == "library" and f is not None and f in [x.resolve() for x in choices(L, item.ctx["entry"])]:
        item.root, item.files, item.label = f, [f], f"a picture made for library entry {item.ctx['entry']['id']}"
        return
    root = item.root.resolve()
    if f is None or not (f == root or (root.is_dir() and root in f.parents)):
        raise fp.UserError(f"{value} is not a file of {item.key} ({fp.posix(item.root)})")
    if media_kind(f) is None:
        raise fp.UserError(f"{value} is not a picture, video or sound file")
    item.files = [f]


# --------------------------------------------------------------------------- what is sent
def send_name(p: Path, kind: str, proxy: bool, i: int, used: set) -> str:
    """The name a file has in the temp folder: its own where that is safe and free."""
    ext = (".mp4" if kind == "video" else ".jpg") if proxy else p.suffix.lower()
    name = p.stem + ext
    if not SAFE_NAME.fullmatch(name) or name.lower() in used:
        name = f"file_{i:02d}{ext}"
    used.add(name.lower())
    return name


def plan_send(item: Item, cap: int) -> tuple[list[dict], list[str]]:
    """One entry per file: its source, the name it has in the temp folder, whether a proxy is made. And blockers."""
    blockers: list[str] = []
    if not item.files:
        raise fp.UserError(f"{item.key} has no picture, video or sound file in {fp.posix(item.root)}")
    if len(item.files) > MAX_PICTURES:
        blockers.append(f"{item.key} has {len(item.files)} pictures; one review takes at most {MAX_PICTURES}: name one "
                        f"with --file")
    total = sum(p.stat().st_size for p in item.files)
    sends, used = [], set()
    for i, p in enumerate(item.files, 1):
        size, kind = p.stat().st_size, media_kind(p)
        proxy = size > cap or (kind == "image" and total > cap)
        if proxy and kind == "audio":
            blockers.append(f"{p.name} is {mb(size)}, over the {mb(cap)} cap, and a sound file gets no proxy")
            proxy = False
        sends.append({"src": p, "name": send_name(p, kind, proxy, i, used), "bytes": size, "kind": kind, "proxy": proxy})
    plain = sum(s["bytes"] for s in sends if not s["proxy"])
    if plain > cap:
        blockers.append(f"the files come to {mb(plain)}, over the {mb(cap)} cap: name one with --file")
    return sends, blockers


def plan_cut(L, item: Item, cap: int, ffprobe, ffmpeg) -> tuple[list[dict], list[str], list[str]]:
    """The whole cut as the one file to send, with its parts; blockers; and what is not in it."""
    if ffprobe is None:
        return [], ["ffprobe is not on this PC (or give --ffprobe): the lengths of the versions cannot be read"], []
    cut = item.ctx["cut"] = cut_reel.layout(L, item.ctx["film"], lambda f: probe(ffprobe, f))
    if not cut["laid"]:
        raise fp.UserError("no final version of this film is on its cut, so there is nothing to watch: put versions in the cut on Shoot first")
    if cut_reel.too_long(cut["length_s"], cap):
        return [], [f"the cut runs {clock(cut['length_s'])}, and one review takes at most {clock(cut_reel.longest_s(cap))}"], []
    parts = [{"src": x["file"], "bytes": x["file"].stat().st_size, "sha1": fp.facts(x["file"])[0],
              "says": f"{part_name(x)}, {clock(x['at_s'])}-{clock(x['end_s'])}"} for x in (*cut["laid"], *cut["sounds"], *cut["lines"])]
    left = [f"{clock(a)}-{clock(b)} ({sid}) is black: {why}" for a, b, sid, why in cut["gaps"]] + cut["left_out"]

    def join(out: Path) -> tuple[list[list[str]], dict[str, str]]:
        return cut_reel.commands(tool_cmd(ffmpeg or "ffmpeg"), cut, film_format.of(L.data, item.ctx["film"])["aspect"], cap, out)

    made = [join(Path("cut.mp4")), *(p["sha1"] for p in parts)]
    return [{"src": L.dir / "cut.mp4", "name": "cut.mp4", "bytes": cut_reel.at_most(cut["length_s"], cap), "kind": "video",
             "proxy": True, "parts": parts, "join": join, "sha1": hashlib.sha1(json.dumps(made).encode("utf-8")).hexdigest()}], [], left


def part_name(x: dict) -> str:
    return f"version {x['n']} of {x['job']}" if "job" in x else f"sound {x['id']} of {x['scene']}" if "id" in x else f"the recording of {q(x['label'])} in {x['scene']}"


def to_compare(L, item: Item) -> tuple[list[tuple[Path, list[tuple]]], list[str]]:
    """What a take is compared with: each picture with what it shows, [("cast", "locations" or "props", name, words)], and one
    sentence for each cast member or place that has none. The picture of everyone, every place and every prop in the take's
    shots, else what the job sends of them."""
    if item.kind != "take":
        return [], []

    film = next((f for f in L.data["films"] if f["id"] == item.ctx.get("arrival")), None)
    gone = fp.pictures.removed(fp, L)

    def pictures(e: dict, theirs) -> list[Path]:
        """The pictures of a library entry; none when they may not go with a review no press started. theirs(): whether the director put
        it where it stands."""
        stored, sha1 = shelf.path(e), shelf.file(e).get("sha1")
        p = fp.abs_path(L, stored) if stored else None
        if p is None or not p.exists() or (p.is_file() and media_kind(p) != "image"):
            return []
        pics = [x for x in map(Path.resolve, pictures_of(p)) if x not in gone]
        if item.ctx.get("arrival"):
            why = (OUTSIDE if not all(inside(L, x) for x in pics) else NOT_AS_KEPT if not sha1 or fp.facts(p)[0] != sha1
                   else None if film and theirs() else NOT_YOURS)
            if why:
                kept.setdefault(stored, why)
                return []
        return pics

    job, lib = item.ctx["job"], {e["id"]: e for e in fp.library_of(L.data)}
    sent = [lib[r["ref"]] for r in job.get("refs") or [] if r.get("ref") in lib and r.get("role") != FRAMING]  # whoever is in one sent for its framing, it is no likeness
    found, none, kept = {}, [], {}
    mine = [sh for _, sh, _ in in_file(L, item.ctx["sc"], job, item.ctx["take"]) if sh]
    names = list(dict.fromkeys(n for sh in mine for n in sh.get("cast") or []))
    places = list(dict.fromkeys(x for sh in mine if (x := guises.place_of(item.ctx["sc"], sh))))
    sent_by = lambda e: arrivals.vouched(L.data, film, L.dir, ["library", e["id"]], {k: shelf.file(e).get(k) for k in ("path", "sha1")}) \
        and arrivals.job_ref_vouched(L.data, film, L.dir, job["id"], e["id"])  # noqa: E731
    for kind, who in (("cast", names), ("location", places), ("prop", list(dict.fromkeys(n for sh in mine for n in guises.props_of(sh))))):
        book, field, _ = guises.KINDS[kind]
        for n in who:
            if item.ctx.get("arrival") and not (film and any(
                    arrivals.shown_vouched(L.data, film, L.dir, item.ctx["sc"], sh, kind, n) for sh in mine
                    if n in (sh.get("cast") or []) or n == guises.place_of(item.ctx["sc"], sh) or n in guises.props_of(sh))):
                none.append(f"the {field} of {n}: {NOT_YOURS}")
                continue
            gid = guises.worn(L.data, item.ctx["sc"], kind, n)
            entry = guises.picture(L.data, (L.data["bible"].get(book) or {}).get(n), gid) or {}
            stored = shelf.path(entry)
            pics, what = pictures(entry, lambda: arrivals.look_vouched(L.data, film, L.dir, kind, n, gid, entry)), f"the {field} of {n}"
            if not pics:
                pics = [p for e in sent if n in (e.get(book) or []) for p in pictures(e, lambda: sent_by(e))]
                what = f"a picture of {n} the take sends"
            if not pics:
                none.append(f"the {field} of {n}: {kept[stored]}" if stored in kept else
                            f"the {field} of {n} is not a picture on this PC" if stored else f"{n} has no {field} yet")
            for p in pics:
                found.setdefault(p, {})[(book, n, what)] = None
    first, seen = [], set()  # one picture for each person and place before a second of anyone
    for p, refs in found.items():
        if new := {r[:2] for r in refs} - seen:
            seen |= new
            first.append(p)
    order = [*first, *(p for p in found if p not in first)]
    return [(p, list(found[p])) for p in order], none


def inside(L, p: Path) -> bool:
    return files_.inside(L.dir, p)


def not_registered(L, item: Item) -> str | None:
    """For a review no press started: why the item's own file may not go. Only what is still what the director added goes."""
    if not all(inside(L, x) for x in (item.root, *item.files)):
        return f"{item.label}: {OUTSIDE}"
    held = shelf.file(item.ctx.get("take") or item.ctx.get("version") or item.ctx.get("entry"))
    if held.get("sha1") and fp.facts(item.root)[0] == held["sha1"]:
        return None
    return f"{item.label}: {NOT_AS_KEPT}"


def shown(refs: list[tuple]) -> str:
    return ", ".join(dict.fromkeys(words for _, _, words in refs))


def left_out(p: Path, refs: list[tuple], why: str) -> str:
    return f"{p.name}, {shown(refs)}: {why}"


def stills_of(L, item: Item) -> list[tuple[Path, list[tuple]]]:
    """What goes with a clip that is read as a 3D set: the distinct pictures of each shot, as the 3D Blockout page made them."""
    rid, f = item.ctx["entry"]["id"], item.files[0]
    it = item.ctx["clip"] = clip_layout.kept(L.dir, rid, fp.facts(f)[0])
    if it is None:
        raise fp.UserError(f"the shots of {item.key} are not laid out yet, or its file changed since: choose it on the 3D Blockout page first")
    return [(L.dir / clip_layout.FOLDER / rid / name, [("stills", name, f"picture {k} of shot {n}")])
            for n, row in enumerate(it["stills"], 1) for k, name in enumerate(row, 1)]


def sheets_of(L, item: Item) -> list[tuple[Path, list[tuple]]]:
    """What goes with a video that is read as scenes and shots: the sheets with a picture of each shot, as the desk made them."""
    rid = item.ctx["entry"]["id"]
    it = item.ctx["clip"] = clip_shots.kept(L.dir, rid, fp.facts(item.files[0])[0])
    if it is None:
        raise fp.UserError(f"{item.key} is not cut into its shots yet, or its file changed since: choose it under Start from a Video first")
    return [(clip_shots.folder_of(L.dir, rid) / name, [("stills", name, f"the shots, sheet {k}")]) for k, name in enumerate(it["sheets"], 1)]


def add_pictures(sends: list[dict], pictures: list[tuple[Path, list[tuple]]], cap: int, can_proxy: bool, most: int = MAX_PICTURES) -> list[str]:
    """Put the pictures to compare with beside the take in `sends`, as proxies when all of it is over the cap. A picture
    never blocks the review: one that does not fit is left out, named in the sentences returned."""
    out = [left_out(p, refs, f"one review takes at most {most} pictures") for p, refs in pictures[most:]]
    pictures, take = pictures[:most], sends[0]
    used = {s["name"].lower() for s in sends}
    room = cap - (0 if take["proxy"] else take["bytes"])
    small = can_proxy and (take["proxy"] or sum(p.stat().st_size for p, _ in pictures) > room)
    if small and take["kind"] == "video" and not take["proxy"] and room < PICTURE_ROOM * len(pictures):
        used.discard(take["name"].lower())
        take.update(proxy=True, name=send_name(take["src"], "video", True, 1, used))
    for i, (p, refs) in enumerate(pictures, 2):
        size = p.stat().st_size
        if not small and size > room:
            out.append(left_out(p, refs, f"it does not fit in the {mb(cap)} cap, and ffmpeg is not here to make it smaller"))
            continue
        room -= 0 if small else size
        sends.append({"src": p, "name": send_name(p, "image", small, i, used), "bytes": size, "kind": "image",
                      "proxy": small, "shows": shown(refs), "refs": refs})
    return out


def send_mark(brief: str, sends: list[dict], own: list[str] = ()) -> str:
    """What would be sent, as twelve characters: the brief, each file's name, contents and form, and what the tool adds of
    its own."""
    parts = [brief, *([s["name"], s["sha1"], s["proxy"]] for s in sends), *own]
    return hashlib.sha1(json.dumps(parts).encode("utf-8")).hexdigest()[:12]


def proxy_words(s: dict, cap: int) -> str:
    return f"over the {mb(cap)} cap" if s["bytes"] > cap else f"to fit the {mb(cap)} cap with the rest"


def proxy_cmd(ffmpeg: list[str], src: Path, out: Path, kind: str) -> list[str]:
    scale = f"scale=-2:'min({PROXY_HEIGHT},ih)'"
    base = [*ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vf", scale]
    if kind == "video":  # the sound is kept
        return base + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                       "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(out)]
    return base + ["-frames:v", "1", "-q:v", "3", str(out)]


# --------------------------------------------------------------------------- the brief
CUT_WORDS = (160, 80, 40, 0)  # characters of a shot's action and of a line, in the request on a whole cut: as many as fit


def num(x) -> str:
    return str(fp.num(x))


def in_file(L, sc: dict, job: dict, take: dict) -> list[tuple[str, dict | None, tuple[float, float] | None]]:
    """The shots a take's file holds, in its order: (id, the scene's entry or None when it is gone, its start and end in the
    file), no times when one of the lengths is not known."""
    held = fp.shots_in(L, sc, job, take)
    known, at = {cut_.short_id(sc, sh["id"]): sh for sh in sc["shots"]}, held.timed()
    return [(sid, known.get(cut_.short_id(sc, sid)), (at[sid], at[sid] + s) if at else None) for sid, s in held.shots]


def shot_line(sh: dict, here: tuple[float, float] | None = None) -> str:
    rng = sh.get("range_s")
    t = f"{num(rng[0])}-{num(rng[1])} s on the scene clock" if rng else "no time range"
    parts = [t + (f" ({clock(here[0])}-{clock(here[1])} in this file)" if here else "")]
    for k, label in (("size", "size"), ("lens", "lens mm"), ("angle", "angle"), ("height", "camera height"),
                     ("move", "camera"), ("location", "location")):
        if sh.get(k) not in (None, ""):
            parts.append(f"{label} {sh[k]}")
    if sh.get("cast"):
        parts.append("cast " + ", ".join(sh["cast"]))
    if its := guises.props_of(sh):
        parts.append("props " + ", ".join(its))
    for k in ("action", *fp.model.ACTING, "intent"):
        if sh.get(k):
            parts.append(f"{fp.kinds.label('shot', k).lower() if k in fp.model.ACTING else k} {q(sh[k])}")
    return f"- {sh['id']}: " + "; ".join(parts)


def described(L, names, book: str) -> list[str]:
    entries = L.data["bible"].get(book) or {}
    out = []
    for n in names:
        e = entries.get(n) or {}
        facts = [f"{k} {e[k]}" for k in (("height", "colour") if book == "cast" else ()) if e.get(k)]
        if e.get("about"):
            facts.append(f"description {q(e['about'])}")
        out.append(f"- {n}: " + ("; ".join(facts) if facts else "no description in the ledger"))
    return out


def scene_head(sc: dict, most: int | None = None) -> list[str]:
    name = f" ({sc['name']})" if sc.get("name") else ""
    return [f"Scene {sc['id']}{name}. Purpose: {q(str(sc.get('purpose') or 'not written')[:most])}."]


def files_line(sends: list[dict]) -> str:
    return "Attached: " + ", ".join(s["name"] for s in sends if not s.get("shows")) + "."


def prompt_text(L, job: dict, take: dict | None, as_kept: bool = False) -> tuple[str, str, str | None]:
    """(label, text, why none of it may go to Google or None) of the prompt the take was made with when the take remembers
    it, else the current one. as_kept: no text when the file is no longer the one that was registered."""
    sl = job.get("prompt") or {}
    versions = sl.get("versions") or []
    want = ((take or {}).get("made_with") or {}).get("prompt", {}).get("v") if isinstance(
        (take or {}).get("made_with"), dict) else None
    v = next((x for x in versions if x.get("v") == want), None) if want else None
    v = v or (fp.current(sl) if versions else None)
    if v is None:
        return "no prompt version", "", None
    at = files_.named(L.dir, v["path"])
    try:  # a world from an archive can name any file of this PC
        why = fp.stays_here(L, at, fp.abs_path(L, v["path"]))
        text = "" if why else idents.as_sent((take or {}).get("made_with"), files_.stored(at), L.data).decode("utf-8", "replace").replace("\r\n", "\n")
    except OSError:
        return f"prompt {v['v']} (missing on disk: {v['path']})", "", None
    if not why and as_kept and fp.facts(at.file)[0] != v.get("sha1"):
        return f"prompt {v['v']} (its file was changed since it was registered, so its text is left out)", "", None
    if not why and fp.holds_key(text):
        why = "holds what reads as a key"
    if why:
        return f"prompt {v['v']} (it {why}, not sent)", "", why
    if len(text) > PROMPT_MAX:
        text = text[:PROMPT_MAX] + f"\n[cut at {PROMPT_MAX} characters]"
    return f"prompt {fp.version_words(v)}", text, None


KINDS = {"scenes": "scene", "shots": "shot", "jobs": "take", "takes": "version", "library": "library entry", "films": "film",
         "cast": "cast member", "locations": "place", "props": "prop", "lines": "line", "audio": "sound", "locks": "lock"}


def keys_in(L, request: str) -> list[str]:
    """What of the ledger's own words stands in the request and reads as a key, each named by where it is written."""
    flat, found = " ".join(request.split()), {}

    def goes(text: str) -> bool:
        key = fp.key_in(text) if len(text) >= 20 else ""
        return bool(key) and " ".join(key.split())[:12] in flat

    def look(x, field: str, of: str) -> None:
        if isinstance(x, str) and goes(x):
            found[f"the {'description' if field == 'about' else field}{of}"] = None
        elif isinstance(x, list):
            for v in x:
                ident = str(v.get("id") or v.get("n") or "") if isinstance(v, dict) else ""
                look(v, field, f" of {KINDS[field]} {ident}" if ident and field in KINDS and not goes(ident) else of)
        elif isinstance(x, dict):
            for k, v in x.items():
                named = field in ("cast", "locations", "props") and isinstance(v, dict)
                if goes(str(k)):
                    found[f"the name of a {KINDS[field]}" if named else f"a name{of}"] = None
                    look(v, str(k) if not named else field, f" of a {KINDS[field]}" if named else of)
                else:
                    look(v, field if named else str(k), f" of {KINDS[field]} {k}" if named else of)
    look({k: v for k, v in L.data.items() if k != "log"}, "", "")
    return list(found)


def withheld(L, item, brief_name: str, request: str) -> list[str]:
    """Why this request may not go to Google, one sentence for each text that holds it back: what a Gemini turn is held to."""
    out = []
    if item.kind == "take" and brief_name == "review":
        why = prompt_text(L, item.ctx["job"], item.ctx["take"], bool(item.ctx.get("arrival")))[2]
        if why:
            out.append(f"the prompt of take {item.ctx['job']['id']} {why}, so it does not go to Google: "
                       + ("take that out" if "reads as a key" in why else "write a new version of it") + f", {AGAIN}")
    out += [f"{x} holds what reads as a key, so it does not go to Google: take that out, {AGAIN}" for x in keys_in(L, request)]
    if not out and fp.holds_key(request):
        out.append(f"the request, a file's name perhaps, holds what reads as a key, so it does not go to Google: take that out, {AGAIN}")
    return out


def unspoken(scenes: list[dict]) -> str:
    """For a brief's section on sound where the plan has no spoken line: Gemini has heard words in a plain tone."""
    return "" if any(sc.get("lines") for sc in scenes) else (
        " The plan has no spoken line here: unless words are clearly heard, write \"a sound\" and what kind, not words.")


def brief_take(L, item: Item, sends) -> list[str]:
    sc, job, take = item.ctx["sc"], item.ctx["job"], item.ctx["take"]
    held = in_file(L, sc, job, take)
    held = [(s, sh and {**sh, "location": guises.place_of(sc, sh)}, at) for s, sh, at in held]
    mine = [sh for _, sh, _ in held if sh]
    have = {sh["id"] for sh in sc["shots"]}
    d = job.get("duration_s")
    lines = [f"Item: a generated video, version {take['n']} of take {job['id']}, target "
             f"{job.get('target') or 'not set'}, planned length {num(d) + ' s' if d is not None else 'not set'}.",
             *scene_head(sc), files_line(sends), "",
             "Shots this version covers" + (" (the file's clock starts at the first shot's start):" if any(at for *_, at in held)
                                         else ":")]
    lines += [shot_line(sh, at) for _, sh, at in held if sh] or ["- no shots listed for this take"]
    missing = [s for s, sh, _ in held if not sh] or ([] if cut_.filmed(take) else [s for s in job.get("shots") or [] if s not in have])
    if missing:
        lines.append(f"- not in the scene any more: {', '.join(missing)}")
    label, text, _ = prompt_text(L, job, take, bool(item.ctx.get("arrival")))
    lines += ["", f"The prompt the version was made from ({label}):", "<<<", text.strip() or "(none)", ">>>", ""]
    refs = targets.ref_entries(L, job, [])
    lines.append("References sent with the take:")
    lines += [f"- {e['id']}, role {e['role']}, {e.get('kind') or 'file'}: {q(e['about'] or 'no description')}"
              for e in refs] or ["- none listed"]
    beside = [s for s in sends if s.get("shows")]
    if beside:
        lines += ["Pictures attached to compare the version with (they are not under review):",
                  *(f"- {s['name']}: {s['shows']}" for s in beside)]
    names = sorted({c for sh in mine for c in sh.get("cast") or []})
    places = sorted({sh["location"] for sh in mine if sh.get("location")})
    if names:
        lines += ["Cast descriptions:", *described(L, names, "cast")]
    if places:
        lines += ["Place descriptions:", *described(L, places, "locations")]
    if things := sorted({n for sh in mine for n in guises.props_of(sh)}):
        lines += ["Prop descriptions:", *described(L, things, "props")]
    lines += ["", "Write a timed report of facts in these sections:",
              "1. On screen, shot by shot: for each shot's range above, what is on screen (people, framing, camera "
              "movement, setting, light), with timestamps.",
              "2. Departures: each place where picture or sound departs from the shot list or the prompt, with its "
              "timestamp and the line of the plan or prompt it departs from.",
              "3. Sound: speech (the words as heard and who says them), lip-sync (where mouth movement and speech line "
              "up and where they do not), music and sound events, each with timestamps." + unspoken([sc]),
              "4. Cast and places against their references: for each person and place on screen, how it compares with "
              + ("its attached picture, and with " if beside else "")
              + "its reference's description above (what matches, what differs), with timestamps.",
              "5. Visible defects, each with timestamps: warping, flicker, extra or missing fingers or limbs, garbled "
              "text, a face, costume or prop that changes between frames, frozen or repeated frames."]
    return lines


def brief_guide(L, item: Item, sends) -> list[str]:
    sc = item.ctx["sc"]
    word = "blockout guide video" if item.kind == "guide" else "pre-vis animatic"
    shots = sorted((sh for sh in sc["shots"] if sh.get("range_s")), key=lambda sh: sh["range_s"][0])
    lines = [f"Item: a {word} ({item.label}). It is a motion reference: plain untextured blocks stand in for the "
             f"people and move along their paths while the camera makes its planned moves.",
             *scene_head(sc), files_line(sends), "", "The plan's shots (the file's clock is the scene clock):"]
    lines += [shot_line(sh) for sh in shots] or ["- the scene has no shots with a time range"]
    lines += ["", "Write a timed report of facts in these sections:",
              "1. On screen, shot by shot: for each shot's range, which blocks are in frame and where, the framing, "
              "and what the camera does, with timestamps.",
              "2. Cuts and timing: the timestamp of every cut, set against the shot ranges above.",
              "3. Departures: each place where size, angle, camera move or block movement departs from the shot list, "
              "with its timestamp.",
              "4. Sound: music or other sound, and where its changes fall against the cuts, with timestamps.",
              "5. Visible defects, each with timestamps: camera jumps, blocks that vanish or pop, frozen or repeated "
              "frames, black or empty frames.",
              "The figures are blocks on purpose: do not report missing limbs, faces, acting or performance, and do not "
              "report blocks passing through each other."]
    return lines


def brief_pictures(L, item: Item, sends) -> list[str]:
    """Stills, a refs version, or a shot's board: each picture with the facts of the shot it belongs to."""
    sc = item.ctx["sc"]
    shots = [{**sh, "location": guises.place_of(sc, sh)} for sh in sc["shots"]]

    def shot_for(p: Path):
        if item.ctx.get("shot"):
            return next(sh for sh in shots if sh["id"] == item.ctx["shot"]["id"])
        stem = p.stem.lower()
        for sh in sorted(shots, key=lambda s: -len(s["id"])):
            sid = sh["id"].lower()
            nn = sid[len(sc["id"]) + 1:] if sid.startswith(sc["id"].lower() + "_") else None
            if stem.startswith(sid + "_") or (nn and (stem.startswith(nn + "_") or stem == f"plate_{nn}"
                                                       or stem == f"plate_{sid}")):
                return sh
        return None

    word = {"stills": "shot stills", "refs": "look references", "board": "a shot board"}[item.kind]
    lines = [f"Item: {word} ({item.label}).", *scene_head(sc), files_line(sends), "", "Each picture and its shot:"]
    names, places = set(), set()
    for s in sends:
        sh = shot_for(s["src"])
        if sh:
            lines.append(f"{s['name']}:")
            lines.append(shot_line(sh))
            names.update(sh.get("cast") or [])
            if sh.get("location"):
                places.add(sh["location"])
        else:
            lines.append(f"{s['name']}: not named after a shot")
    if item.kind == "refs" or not names:
        for sh in shots:
            names.update(sh.get("cast") or [])
            if sh.get("location"):
                places.add(sh["location"])
    if names:
        lines += ["Cast descriptions:", *described(L, sorted(names), "cast")]
    if places:
        lines += ["Place descriptions:", *described(L, sorted(places), "locations")]
    lines += ["", "Write a report of facts, picture by picture, in these sections:",
              "1. In the picture: the people, the framing and shot size, the camera angle, the setting and the light.",
              "2. Departures: where the picture departs from its shot's facts above (size, angle, lens, place, cast, "
              "action).",
              "3. Cast and places: how each person and place compares with its description above (what matches, what "
              "differs).",
              "4. Visible defects: hands, faces, anatomy, garbled text, objects that merge or break off."]
    return lines


def brief_library(L, item: Item, sends) -> list[str]:
    e = item.ctx["entry"]
    timed = any(s["kind"] in ("video", "audio") for s in sends)
    lines = [f"Item: a reference file from the project's library ({e['id']}, {e.get('kind') or 'file'}).",
             files_line(sends), f"Its description: {q(e.get('about') or 'none written')}.",
             f"Its tags: {', '.join(e.get('tags') or []) or 'none'}."]
    if e.get("cast"):
        lines += ["It is used for these cast members:", *described(L, e["cast"], "cast")]
    if e.get("locations"):
        lines += ["It is used for these places:", *described(L, e["locations"], "locations")]
    if e.get("props"):
        lines += ["It is used for these props:", *described(L, e["props"], "props")]
    lines += ["", "Write a report of facts in these sections" + (", with timestamps:" if timed else ":"),
              "1. What the file shows" + (" and sounds like" if timed else "") + ": people, objects, setting, light"
              + (", speech and sound" if timed else "") + ".",
              "2. Against the description: what in the file matches the description above, what differs, and what "
              "the description names that the file does not show.",
              "3. Tags: for each tag above, whether the file shows it.",
              "4. Visible defects: hands, faces, anatomy, garbled text, objects that merge or break off"
              + (", and in time: flicker, warping, frozen frames, sound dropouts" if timed else "") + "."]
    return lines


def brief_bible(L, item: Item, sends) -> list[str]:
    name, e = item.ctx["name"], item.ctx["entry"]
    if item.kind == "cast":
        lines = [f"Item: the character sheet of {name}, a cast member.", files_line(sends),
                 "The ledger's description:", *described(L, [name], "cast")]
        users = [sh["id"] for sc in L.data["scenes"] for sh in sc["shots"] if name in (sh.get("cast") or [])]
        tail = ["1. What the sheet shows: each view or panel, the face, hair, build, costume, props and colours.",
                "2. Against the description: what matches the description above and what differs.",
                "3. Across the views: where face, hair, costume, proportions or colours differ from one view to "
                "another.",
                "4. Visible defects: hands, faces, anatomy, garbled text, objects that merge or break off."]
    elif item.kind == "prop":
        lines = [f"Item: the picture of the prop {name}.", files_line(sends),
                 "The ledger's description:", *described(L, [name], "props")]
        users = [sh["id"] for sc in L.data["scenes"] for sh in sc["shots"] if name in guises.props_of(sh)]
        tail = ["1. What the picture shows: the object, its shape, parts, materials, colours and marks.",
                "2. Against the description: what matches the description above and what differs.",
                "3. Visible defects: warped lines, parts that merge or break off, garbled text."]
    else:
        lines = [f"Item: the plate of the location {name}.", files_line(sends),
                 "The ledger's description:", *described(L, [name], "locations")]
        users = [sh["id"] for sc in L.data["scenes"] for sh in sc["shots"] if guises.place_of(sc, sh) == name]
        tail = ["1. What the plate shows: the place, its layout, objects, materials, light and time of day.",
                "2. Against the description: what matches the description above and what differs.",
                "3. Visible defects: warped lines, objects that merge or break off, garbled text, repeated patterns."]
    lines.append(f"Shots that use it: {', '.join(users) or 'none'}.")
    return lines + ["", "Write a report of facts in these sections:", *tail]


def brief_arc(L, item: Item, sends) -> list[str]:
    """--brief arc: a library video as the start of a story (contract 4, 10.4); read by the routine "story from a
    reference clip"."""
    e = item.ctx["entry"]
    return [f"Item: a reference video from the project's library ({e['id']}), to be read as a story: what happens in "
            f"it, in order.", files_line(sends), f"Its description: {q(e.get('about') or 'none written')}.",
            f"Its tags: {', '.join(e.get('tags') or []) or 'none'}.", "",
            "Write a timed report of facts in these sections, with timestamps (mm:ss.s):",
            "1. What happens, in order: each event with its timestamp.",
            "2. The turn: the timestamp where the situation changes direction, and what changes there.",
            "3. Shots: the number of shots, and for each shot its start time, end time and length in seconds.",
            "4. Words that carry the story: on-screen text and speech, quoted exactly, each with its timestamp and who "
            "says or shows it.",
            "5. The ending: what is seen and heard in the last shot, and how the video ends.",
            "6. Total length in seconds."]


def brief_layout(L, item: Item, sends) -> list[str]:
    """--brief layout: a library video as a rough 3D set with the camera of each shot (clip_layout.py)."""
    names = {name: "a picture that was not sent" for pair in item.ctx["clip"]["stills"] for name in pair} | {s["src"].name: s["name"] for s in sends if s.get("shows")}
    return clip_layout.asks(item.ctx["clip"], names, video=sends[0]["name"])


def brief_shots(L, item: Item, sends) -> list[str]:
    """--brief shots: a library video as the scenes and shots of a film (clip_shots.py)."""
    return clip_shots.asks(item.ctx["clip"], sends[0]["name"], {s["src"].name: s["name"] for s in sends if s.get("shows")})


def describable(item: Item) -> bool:
    return item.kind in (*guises.KINDS, "library") and len(item.files) == 1 and media_kind(item.files[0]) == "image"


def brief_describe(L, item: Item, sends) -> list[str]:
    """--brief describe: what a cast member's sheet, a place's plate or a library picture shows, as words for its card. The
    words it has now are left out: the answer is what the picture shows, not what was written."""
    what, ask = {
        "cast": ("a character sheet", "Describe the one character it shows, whatever the number of views: age as it looks, face, "
                 "hair, skin, build, clothing, what is worn or carried, each with its colours. Leave out the pose, the "
                 "expression, the background and the layout of the sheet."),
        "location": ("a picture of a place", "Describe the place: its layout, what stands where, materials and colours, the light, "
                     "where it comes from, and the time of day it shows. Leave out any people."),
        "prop": ("a picture of an object", "Describe the one object: what it is, its shape, size, parts, materials, colours and marks. Leave out "
                 "the background and any people."),
        "library": ("a reference picture", "Describe what it shows: people, objects, setting, materials and colours, light, and "
                    "how it is framed."),
    }[item.kind]
    return [f"Item: {what}.", files_line(sends), "", ask,
            "Give no name of a person, a character, a brand, a game or a film, no story and no guess at what is not seen."]


def brief_style(L, item: Item, sends) -> list[str]:
    """--brief style: the art style of a library picture, as words another picture can be made with. What it shows is left out."""
    return ["Item: a picture whose art style another picture is to be made in.", files_line(sends), "",
            "Describe only its art style, so that somebody who never saw it could make a picture of something else in the same style: "
            "the medium and technique (photograph, oil paint, ink, 3D with painted textures); the line and the edges; the brush "
            "strokes or surface; how faces and bodies are built and how far proportions leave the real; how light and shadow are "
            "drawn; the colours, with which ones lead; contrast; the amount of detail in figures against backgrounds.",
            "Leave out everything it shows: no person, clothes, object, place, action, pose, framing or story.",
            "Give no name of an artist, a studio, a brand, a game, a show or a film. Say what is seen, not whether it is good."]


def brief_cut(L, item: Item, sends) -> list[str]:
    cut, film, most = item.ctx["cut"], item.ctx["film"], item.ctx.get("words", CUT_WORDS[0])
    shots = {sh["id"]: sh for sh in item.ctx["sc"]["shots"]}
    lines = [f"Item: the whole cut of a film, {q(film.get('title') or film['id'])}: its final versions joined in order, with "
             f"the sound laid under them, {clock(cut['length_s'])} long.", files_line(sends)]
    scene = None
    for s in cut["shots"]:
        if s["scene"] != scene:
            scene = s["scene"]
            lines += ["", *scene_head(fp.find_scene(L.data, scene), max(most, 40)), "Its shots as planned, on this file's clock:"]
        sh = shots[s["id"]]
        at = f"{clock(s['plan'][0])}-{clock(s['plan'][1])}" if s["plan"] else "no time in the plan"
        said = [str(sh[k])[:most] for k in ("size", "move") if sh.get(k) and most] + ([q(str(sh["action"])[:most])] if sh.get("action") and most else [])
        lines.append(f"- {s['id']}: {'; '.join([at, *said])}" + ("" if s["covered_s"] or not s["plan"] else "; black in this file"))
    if cut["gaps"]:
        lines += ["", "Where this file is black, and why:", *(f"- {clock(a)}-{clock(b)}: {why}" for a, b, _, why in cut["gaps"])]
    if cut["sounds"]:
        lines += ["", "The sounds laid under the versions:"]
        lines += [f"- {clock(x['at_s'])}-{clock(x['end_s'])}: {str(x['label'])[:80]}" + (f", the line {q(x['words'][:most])}" if x["words"] and most else "")
                  for x in cut["sounds"]]
    if cut["lines"]:
        lines += ["", "The recorded lines laid over them:", *(f"- {clock(x['at_s'])}-{clock(x['end_s'])}: {q(x['label'][:max(most, 20)])}" for x in cut["lines"])]
    return lines + ["", "Write a timed report of facts in these sections:",
                    "1. The cut, shot by shot: what is on screen in each, with timestamps.",
                    "2. Timing: the timestamp of every cut you see, set against the planned times above.",
                    "3. From one shot to the next: what changes across a cut that the plan does not name (clothing, props, who is "
                    "where, the place, the light, the direction of a movement), with timestamps.",
                    "4. Sound: speech (the words as heard), music and sound events, where they start and stop against the cuts, "
                    "and where there is none, with timestamps." + unspoken(fp.film_scenes(L.data, film)),
                    "5. Visible defects, each with timestamps: frozen or repeated frames, warping, flicker, garbled text. Black "
                    "at the times listed above comes from the joining and is not a defect."]


def shots_on(item: Item) -> list[str]:
    """The shots an approved take shows, in the whole cut."""
    return [s["id"] for s in item.ctx["cut"]["shots"] if s["covered_s"]]


def fields_of(L, item: Item, brief: str) -> tuple[list[str], bool] | None:
    """(the shot ids a review's facts are filed on, whether they have a time); None where the answer stays text."""
    if brief != "review" or item.kind not in ("take", "guide", "animatic", "stills", "board", "cut"):
        return None
    if item.kind == "cut":
        return shots_on(item), True
    ids = ([sh["id"] for _, sh, _ in in_file(L, *(item.ctx[k] for k in ("sc", "job", "take"))) if sh] if item.kind == "take"
           else [item.ctx["shot"]["id"]] if item.kind == "board" else [sh["id"] for sh in item.ctx["sc"]["shots"]])
    return ids, item.kind in ("take", "guide", "animatic") and media_kind(item.files[0]) != "image"


BRIEFS = ("review", "arc", "describe", "style", "layout", "shots")
WHOLE = {"layout": brief_layout, "shots": brief_shots}  # the whole answer is one object, so what it holds is all that is asked for


def compile_brief(L, item: Item, sends: list[dict], brief: str = "review") -> str:
    if brief in WHOLE:
        return "\n".join([*WHOLE[brief](L, item, sends), "", "Where something cannot be told from the pictures, leave it out. Judge nothing.", "",
                          check_request([s for s in sends if not s.get("shows")]), "Then the object, and nothing after it.", "", file_line([s["name"] for s in sends])]) + "\n"
    build = {"arc": brief_arc, "describe": brief_describe, "style": brief_style}.get(brief) or {
        "take": brief_take, "guide": brief_guide, "animatic": brief_guide, "stills": brief_pictures,
        "refs": brief_pictures, "board": brief_pictures, "library": brief_library, "cast": brief_bible,
        "location": brief_bible, "prop": brief_bible, "cut": brief_cut}[item.kind]
    head = ["This is a review request from a film production ledger. Report facts only, in the sections asked for.", ""]
    fields = fields_of(L, item, brief)
    body = [*head, *build(L, item, sends), "", RULES, "", check_request(sends),
            *(["", *review_flags.request_times(fields[0]), ""] if item.kind == "cut" else []),
            *(review_flags.request(*fields) if fields else review_flags.request_words() if brief == "describe" else review_flags.request_words(700) if brief == "style" else []), "",
            file_line([s["name"] for s in sends if not s.get("shows")], [s["name"] for s in sends if s.get("shows")])]
    return "\n".join(body) + "\n"


# --------------------------------------------------------------------------- files written by --go
def slug(key: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", key).strip("-")[:80] or "item"


def kill_tree(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW, timeout=30)
        except subprocess.TimeoutExpired:
            pass  # proc.kill() below ends the process itself
    else:
        try:
            os.killpg(proc.pid, 9)
        except OSError:
            pass
    try:
        proc.kill()
    except OSError:
        pass


def run_tool(cmd: list[str], cwd: Path, stdin: str | None, timeout: float, env: dict | None = None) -> tuple[int | None, str, str]:
    """(exit code or None on timeout, stdout, stderr)."""
    kw = {"start_new_session": True} if os.name != "nt" else {}
    proc = subprocess.Popen(cmd, cwd=str(cwd), env=env, stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                            errors="replace", creationflags=NO_WINDOW, **kw)
    try:
        out, err = proc.communicate(stdin, timeout=timeout)
        return proc.returncode, out or "", err or ""
    except subprocess.TimeoutExpired:
        kill_tree(proc)
        try:
            out, err = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            out, err = "", ""
        return None, out or "", err or ""


def remove_folder(d: Path) -> bool:
    for _ in range(20):
        shutil.rmtree(d, ignore_errors=True)
        if not d.exists():
            return True
        time.sleep(0.25)
    return False


def report_text(L, item: Item, sends, of: Path, model, brief: str, answer: str, log: files_.RunLog, cap: int,
                check: str, brief_name: str = "review", not_sent: list[str] = (), arrival: str | None = None,
                own: list[str] = ()) -> str:
    rel = lambda p: fp.store_path(L, Path(p))  # noqa: E731
    head = [f"# Gemini review: {item.key}", "", f"- item: {item.key} ({item.label})", f"- brief: {brief_name}",
            *([f"- sent by: the review on arrival of film {arrival}, not a press"] if arrival else []),
            f"- reviewed: {rel(of)}", f"- reviewed sha1: {fp.facts(of)[0]}"]
    head += [f"- part of {s['name']}: {rel(p['src'])}, sha1 {p['sha1']}, {p['says']}" for s in sends for p in s.get("parts", ())]
    for s in sends:
        if s.get("parts"):
            head.append(f"- file {s['name']}: those parts joined for this review and deleted after it, {sent_size(s['sent_bytes'])}")
            continue
        sent = (f"a {PROXY_HEIGHT}p proxy ({sent_size(s['sent_bytes'])}"
                + (", sound kept" if s["kind"] == "video" else "")
                + f"; the file is {sent_size(s['bytes'])}, {proxy_words(s, cap)})" if s["proxy"]
                else f"the file as it is ({sent_size(s['bytes'])})")
        what = f"compared with {s['shows']}, {s['name']}" if s.get("shows") else f"file {s['name']}"
        head.append(f"- {what}: {rel(s['src'])}, sha1 {s['sha1']}, sent {sent}")
    head += [f"- sent too: {x}" for x in own]
    head += [f"- not sent: {x}" for x in not_sent]
    head += [f"- model: {model or 'the tool default (not named on the command line)'}",
             "- by: gemini, through the agy command-line tool", f"- read check: {check}", f"- date: {fp.now()}",
             f"- run log: {rel(log.path)}", "", "## Brief", "", brief.rstrip("\n"), "", "## Gemini's report", ""]
    return "\n".join(head) + "\n" + answer + ("" if answer.endswith("\n") else "\n")


# --------------------------------------------------------------------------- the run
def run(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="review_run.py", description="Have Gemini review one item's pictures or video.",
                                 allow_abbrev=False)  # --g is not --go
    ap.add_argument("project")
    ap.add_argument("item", help=KEY_USAGE)
    ap.add_argument("--go", action="store_true", help="send it (without it, a dry run that sends nothing)")
    ap.add_argument("--file", help="one file of the item")
    ap.add_argument("--brief", choices=BRIEFS, default="review",
                    help="review (default); arc: a library video read as the start of a story; describe: a sheet, a plate or a "
                         "library picture put into words; layout: a library video read as a 3D set with cameras; shots: one read as scenes and shots")
    ap.add_argument("--reviewer-tool", default=os.environ.get("FILM_REVIEW_TOOL"), help="the agy executable")
    ap.add_argument("--model")
    ap.add_argument("--max-mb", type=float, default=DEFAULT_MAX_MB)
    ap.add_argument("--timeout", type=float, help=f"seconds the tool may take (default {DEFAULT_TIMEOUT_S}, {LAYOUT_TIMEOUT_S} for the layout and shots briefs, more for a long cut)")
    ap.add_argument("--ffmpeg", default=os.environ.get("FILM_FFMPEG"))
    ap.add_argument("--ffprobe", default=os.environ.get("FILM_FFPROBE"))
    ap.add_argument("--fp", default=os.environ.get("FILM_FP") or str(Path(fp.__file__).resolve()))
    ap.add_argument("--arrival", metavar="FID", help="the film whose review on arrival sends this, not a press; the report says so")
    ap.add_argument("--expect", help="the dry run's mark: refuse when what would be sent is no longer that")
    a = ap.parse_args(argv)
    if a.go and "FILM_DESK_PANEL" in os.environ:  # present at all, even empty: the same mark as the other runners
        raise Refused(PANEL_REFUSAL)  # before anything is read or copied: no desk Claude turn ever uploads
    if a.arrival and not SAFE_NAME.fullmatch(a.arrival):
        raise fp.UserError("--arrival is a film's id")
    if a.arrival and a.file:
        raise fp.UserError("--arrival sends the whole item: --file does not go with it")
    if a.max_mb <= 0 or (a.timeout is not None and a.timeout <= 0):
        raise fp.UserError("--max-mb and --timeout must be > 0")
    cap = int(a.max_mb * 1e6)

    L = fp.Ledger(a.project).load()
    item = resolve(L, a.item)
    item.ctx["arrival"] = a.arrival
    if a.file:
        pick_file(L, item, a.file)
    elif not item.files and item.kind == "library" and item.root == L.dir / fp.pictures.FOLDER:
        raise fp.UserError(f"{item.key} has several pictures to choose from: name one with --file")
    held = keep_back(L, item)
    if a.brief in ("arc", *WHOLE) and (item.kind != "library" or len(item.files) != 1
                                         or media_kind(item.files[0]) != "video"):
        raise fp.UserError(f"--brief {a.brief} reads one video from the library (library:<rNNN>); {item.key} is not one")
    if a.brief == "style" and not (item.kind == "library" and describable(item)):
        raise fp.UserError(f"--brief style reads one picture of the library (library:<rNNN>); {item.key} is not one")
    if a.brief == "describe" and not describable(item):
        raise fp.UserError(f"--brief describe reads one picture: a cast member's sheet, a place's plate or a library picture; "
                           f"{item.key} is not one")
    ffprobe, ffmpeg = a.ffprobe or shutil.which("ffprobe"), a.ffmpeg or shutil.which("ffmpeg")
    ffprobe = tool_cmd(ffprobe) if ffprobe else None
    if item.kind == "cut":
        sends, blockers, not_sent = plan_cut(L, item, cap, ffprobe, ffmpeg)
        if blockers:  # there is no file, so no request to show
            raise Refused(blockers[0])
    else:
        sends, blockers = plan_send(item, cap)
        not_sent = held
    if a.timeout is None:  # a clip of nearly nine minutes took the tool eight
        a.timeout = max(DEFAULT_TIMEOUT_S, 300 + 2 * item.ctx["cut"]["length_s"]) if item.kind == "cut" else DEFAULT_TIMEOUT_S if a.brief not in WHOLE else LAYOUT_TIMEOUT_S
    of = item.files[0] if len(item.files) == 1 else item.root
    tool = find_tool(a.reviewer_tool)
    pictures, none = (stills_of(L, item), []) if a.brief == "layout" else (sheets_of(L, item), []) if a.brief == "shots" else to_compare(L, item)
    not_sent += none + add_pictures(sends, pictures, cap, bool(ffmpeg), {"layout": clip_layout.MOST_SHOTS * clip_layout.MOST_PICTURES, "shots": clip_shots.MOST_SHEETS}.get(a.brief, MAX_PICTURES))
    for s in (x for x in list(sends) if "sha1" not in x):
        try:
            s["sha1"] = fp.facts(s["src"])[0]
        except OSError:
            if not s.get("shows"):
                raise
            sends.remove(s)
            not_sent.append(left_out(s["src"], s["refs"], UNREADABLE))
    other = not_registered(L, item) if a.arrival else None  # after the files' own marks, which the copies are held to
    if other:
        blockers.insert(0, other)
    if tool is None:
        blockers.append("the agy command-line tool is not installed on this PC (or give --reviewer-tool)")
    elif tool.lower().endswith((".cmd", ".bat")):  # cmd.exe reads the settings' quotes again: credits might stay on
        blockers.append("the agy tool here is a batch file, which cannot be given its settings safely: install agy itself")
    held_now = gemini_tool.not_now()
    if held_now:
        blockers.append(held_now)
    own = own_ways()
    if any(s["proxy"] for s in sends) and not ffmpeg:
        blockers.append("a proxy is needed and ffmpeg is not on this PC's PATH (or give --ffmpeg)")
    for item.ctx["words"] in CUT_WORDS:
        brief = compile_brief(L, item, sends, a.brief)
        cmd = reviewer_command(tool_cmd(tool or "agy"), brief, a.model, a.timeout)
        long = len(subprocess.list2cmdline(cmd)) > CMDLINE_MAX
        if not long or item.kind != "cut":
            break
    mark = send_mark(brief, sends, own)
    kept = withheld(L, item, a.brief, brief)
    blockers += kept
    if long:
        blockers.append(f"the film has {len(shots_on(item))} shots, more than one request can name: review its versions one at a time"
                        if item.kind == "cut" else f"the brief makes the command line longer than {CMDLINE_MAX} characters: "
                                                   f"shorten the prompt or name one file with --file")
    fp_cmd = [*tool_cmd(a.fp), "report", str(L.dir), "add", "--item", item.key, "--by", "gemini", "--file",
              f"{REVIEWS}/<item slug>_<stamp>.md", "--of",
              f"{REVIEWS}/<item slug>_<stamp>{cut_reel.LIST_SUFFIX}" if item.kind == "cut" else fp.store_path(L, of)] + (["--model", a.model] if a.model
                                                                                   else [])
    fp_cmd += ["--brief", a.brief] if a.brief != "review" else []
    fields = fields_of(L, item, a.brief)
    if fields:
        fp_cmd += ["--flags", f"{REVIEWS}/<item slug>_<stamp>.flags.json"]

    print(f"item: {item.key}: {item.label}")
    print(f"brief ({a.brief}):")
    print("(not shown: it holds what reads as a key)" if fp.holds_key(brief) or keys_in(L, brief) else brief)
    print("would send:" if not a.go else "sends:")
    for s in sends:
        for p in s.get("parts", ()):
            print(f"  {fp.store_path(L, p['src'])} ({mb(p['bytes'])}) as {s['name']}, joined: {p['says']}")
        if s.get("parts"):
            print(f"  one file: {clock(item.ctx['cut']['length_s'])}, at most {mb(s['bytes'])}")
            continue
        how = (f"a {PROXY_HEIGHT}p proxy" + (" with the sound kept" if s["kind"] == "video" else "")
               + f" ({proxy_words(s, cap)})") if s["proxy"] else "as it is"
        print(f"  {fp.store_path(L, s['src'])} ({mb(s['bytes'])}) as {s['name']}, {how}"
              + (f"; {s['shows']}" if s.get("shows") else ""))
    for x in not_sent:
        print(f"  not sent: {x}")
    for x in own:
        print(f"  sent too: {x}")
    print("command (run in a fresh temp folder holding only those files; -p is the brief above):")
    print("  " + subprocess.list2cmdline([*cmd[:cmd.index("-p") + 1], "<brief>", *cmd[cmd.index("-p") + 2:]]))
    print(f"writes: {REVIEWS}/{slug(item.key)}_<stamp>.md" + (" (each fact it lists becomes a flag on its shot)" if fields else "")
          + (", a list of what the cut held and the times seen (.cut.json)" if item.kind == "cut" else "") + f" and its .log in {fp.posix(L.dir)}; registers it with")
    print("  " + subprocess.list2cmdline(fp_cmd))
    for b in blockers:
        print(f"  blocked: {b}")
    if not a.go:
        print(f"expect: {mark}")
        print("dry run: nothing sent, nothing written" + (" (--go would be refused)" if blockers else ""))
        return EXIT_OK
    if blockers:
        raise Refused(blockers[0] + (f" (and {len(blockers) - 1} more above)" if len(blockers) > 1 else ""))
    if a.expect and a.expect != mark:
        raise Refused("what would be sent changed since it was shown: prepare the review again")
    return go(L, a, item, sends, of, brief, cmd, cap, ffmpeg, ffprobe, not_sent, own)


def own_ways() -> list[str]:
    """What the tool adds to every request of its own, in words."""
    try:
        return gemini_tool.own_ways()[1]
    except (OSError, RuntimeError):  # not_now refuses the start then
        return []


FOLDER, JOIN = "film_review_", "_join"  # a run's folders in this PC's temp folder; beside them <name>.lock, held while it goes


def clear_folders() -> None:
    """Remove what a review that was ended from outside left in the temp folder: a folder whose lock nobody holds."""
    at = Path(tempfile.gettempdir())
    for d in list(at.glob(FOLDER + "*")):
        own = re.fullmatch(rf"({FOLDER}[0-9a-f]{{32}})(?:{JOIN}|\.lock)?", d.name)
        if not own:
            continue
        lock = fp.FileLock(at / (own[1] + ".lock"))
        try:
            if lock.acquire(0):
                lock_free = not d.is_dir() or remove_folder(d)
                lock.release()
                if lock_free:
                    lock.path.unlink(missing_ok=True)
        except OSError:  # another run took it up meanwhile, or it is not ours to remove
            lock.release()


def run_folder() -> tuple[Path, fp.FileLock]:
    clear_folders()
    tmp = Path(tempfile.gettempdir()) / f"{FOLDER}{uuid.uuid4().hex}"
    lock = fp.FileLock(tmp.with_name(tmp.name + ".lock"))
    if not lock.acquire(0):
        raise OSError("the run's own folder is taken")
    tmp.mkdir(mode=0o700)
    return tmp, lock


def put(s: dict, tmp: Path, ffmpeg, log: files_.RunLog) -> str | None:
    """Put one file into the run's folder, as it is or as a smaller copy: None, or UNSHRUNK, CHANGED or UNREADABLE with
    nothing of it left there."""
    out, why = tmp / s["name"], None
    try:
        if s["proxy"]:
            runs, texts, work = [proxy_cmd(tool_cmd(ffmpeg), s["src"], out, s["kind"])], {}, tmp
            if s.get("parts"):  # what the joining makes on its way stays out of the folder that is handed over
                (runs, texts), work = s["join"](out), tmp.with_name(tmp.name + JOIN)
                work.mkdir()
            try:
                for name, text in texts.items():
                    files_.pour(work / name, [files_.as_text(text)], sync=False)
                for pc in runs:
                    log.add(f"proxy: {subprocess.list2cmdline(pc)}")
                    code, so, se = run_tool(pc, work, None, PROXY_TIMEOUT_S)
                    log.add(f"ffmpeg exit {code}\n{so}{se}")
                    if code != 0:
                        break
            finally:
                if work != tmp:
                    remove_folder(work)
            why = UNSHRUNK if code != 0 or not out.is_file() else None
        else:
            files_.copy_new(s["src"], out)
        # what goes is what was shown: the copy itself, or what a smaller copy or a cut was made from
        if why is None and any(fp.facts(p["src"] if s["proxy"] else out)[0] != p["sha1"] for p in s.get("parts") or [s]):
            why = CHANGED
        if why is None:
            raw = out.read_bytes()
            if (bare := fp.bare_media.without_words(raw)) != raw:  # ComfyUI writes its graph, the prompt and paths into its files
                files_.swap_in(out, bare, sync=False)
                log.add(f"{s['name']}: the words inside the file were left out of the copy")
            s["sent_bytes"] = out.stat().st_size
    except OSError as exc:
        why = UNSHRUNK if s["proxy"] else UNREADABLE
        log.add(f"{s['name']}: {type(exc).__name__}")
    if why:
        try:
            out.unlink(missing_ok=True)
        except OSError:  # still held: the check of the folder's files refuses the run
            pass
    return why


def refused_now(L, a, item: Item, brief: str) -> str | None:
    """Why it may not go after all, asked right before the tool is started: joining a cut or shrinking a file takes minutes."""
    if why := gemini_tool.not_now():
        return why
    if why := withheld(L, item, a.brief, brief):
        return why[0]
    if a.arrival:
        held = shelf.file(item.ctx.get("take") or item.ctx.get("version") or item.ctx.get("entry"))
        if not arrivals.stands(fp.Ledger(str(L.dir)).load().data, a.arrival, L.dir, item.key, held.get("path")):
            return OVER
    return None


def go(L, a, item: Item, sends, of: Path, brief: str, cmd: list[str], cap: int, ffmpeg, ffprobe, not_sent, own=()) -> int:
    log = files_.RunLog(L.dir / REVIEWS, f"{slug(item.key)}_{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}", but=".md")
    report = log.path.with_suffix(".md")  # its stem is the report's
    tmp, lock = run_folder()
    log.add(f"{fp.now()} review {item.key}; temp folder {fp.posix(tmp)}")
    lost = []  # the pictures to compare with that could not go: the review runs without them

    def leave(s: dict, why: str) -> None:
        sends.remove(s)
        lost.append(s)
        not_sent.append(left_out(s["src"], s["refs"], why))
        log.add(f"not sent: {not_sent[-1]}")
        print(f"  not sent: {not_sent[-1]}")

    try:
        for s in list(sends):
            why = put(s, tmp, ffmpeg, log)
            if why == UNSHRUNK and not s.get("shows") and not s.get("parts") and s["bytes"] <= cap:  # made smaller only to make room for pictures
                s.update(proxy=False, name=send_name(s["src"], s["kind"], False, 1, {x["name"].lower() for x in sends if x is not s}))
                why = put(s, tmp, ffmpeg, log)
            if why and s.get("shows"):
                leave(s, why)
                continue
            if why == UNSHRUNK:
                what = "the cut could not be joined" if s.get("parts") else f"the {PROXY_HEIGHT}p proxy of {s['src'].name} could not be made"
                print(f"failed: {what}; log "
                      f"{fp.posix(log.path)}")
                return EXIT_FAILED
            if why:
                log.add(f"refused: {fp.posix(s['src'])}: {why}")
                print(f"refused: {s['src'].name}: {why}; nothing was sent; log {fp.posix(log.path)}")
                return EXIT_REFUSED
            s["probe"] = probe(ffprobe, tmp / s["name"])
            log.add(f"file {s['name']}: {fp.posix(s['src'])} sha1 {s['sha1']} {s['bytes']} bytes; sent "
                    f"{s['sent_bytes']} bytes{' (proxy)' if s['proxy'] else ''}; ffprobe {s['probe']}")
        while sum(s["sent_bytes"] for s in sends) > cap and sends[-1].get("shows"):
            (tmp / sends[-1]["name"]).unlink()
            leave(sends[-1], f"it does not fit in the {mb(cap)} cap")
        if any(s["name"] not in brief for s in sends) or lost:  # the request names the files that are there
            brief = compile_brief(L, item, sends, a.brief)
            cmd[cmd.index("-p") + 1] = brief
        sent = sum(s["sent_bytes"] for s in sends)
        if sent > cap:
            log.add(f"refused: {sent} bytes to send, over the cap of {cap}")
            print(f"refused: what would be sent comes to {mb(sent)}, over the {mb(cap)} cap, even with proxies; "
                  f"nothing was sent; log {fp.posix(log.path)}")
            return EXIT_REFUSED
        extra = sorted(p.name for p in tmp.iterdir() if p.name not in {s["name"] for s in sends})
        if extra:  # ffmpeg or a copy left something else in the folder: it must hold only what is reviewed
            log.add(f"refused: the temp folder holds more than the files: {', '.join(extra)}")
            print(f"refused: the temp folder held files other than the reviewed ones; nothing was sent; log "
                  f"{fp.posix(log.path)}")
            return EXIT_REFUSED
        ran = gemini_tool.build(cmd[1] if cmd[0] == sys.executable else cmd[0])
        if ran:
            log.add(f"tool: {gemini_tool.CHECKED.get(ran[0]) or 'a version the desk was not checked with'}, sha1 {ran[0]}")
        why = refused_now(L, a, item, brief)
        if why:
            log.add(f"refused: {why}")
            print(f"refused: {why}; nothing was sent; log {fp.posix(log.path)}")
            return EXIT_REFUSED
        log.add(f"{fp.now()} start: {subprocess.list2cmdline(cmd)}")
        print(f"{HANDED}{len(sends)} {'file' if len(sends) == 1 else 'files'}, {sent_size(sent)}", flush=True)
        try:
            code, out, err = run_tool(cmd, tmp, None, a.timeout, environment(os.environ, cmd[0] == sys.executable))
        except OSError:
            log.add("failed: the agy tool could not be started")
            print(f"failed: the agy tool could not be started; log {fp.posix(log.path)}")
            return EXIT_FAILED
        log.add(f"{fp.now()} exit {code if code is not None else 'none (timed out)'}")
        log.add("stdout:\n" + plain(out, "<run folder>"))
        log.add("stderr:\n" + plain(err, "<run folder>"))
        if code is None:
            print(f"failed: the agy tool did not answer within {fp.num(a.timeout)} s; log {fp.posix(log.path)}")
            return EXIT_FAILED
        paid = credits_used(out, err)
        if paid:
            log.add(CREDITS)
        text, status, err_text = parse_answer(out)
        text = plain(text)
        if paid and (code != 0 or status != "SUCCESS" or not text.strip()):
            print(f"credits: {CREDITS}; it gave no report; log {fp.posix(log.path)}")
            return EXIT_CREDITS
        if code != 0 or status != "SUCCESS" or not text.strip():
            # what the tool says itself, never the answer: words read off a picture are not a refusal
            raw = "\n".join(x for x in (err_text, err, status, None if status or text or err_text or '"response"' in out or '"event"' in out else out) if x)
            why = trouble(raw)
            if why == "signin":
                print(f"failed: the agy tool has no sign-in on this PC; the owner runs agy login once; log "
                      f"{fp.posix(log.path)}")
                return EXIT_SIGNIN
            if why == "quota":
                print(f"failed: the plan's quota is used up for now; try again later; log {fp.posix(log.path)}")
                return EXIT_QUOTA
            if why == "turned":
                print(f"failed: Gemini turned the review away for now (\"{turned_words(raw)}\"); try again in a few minutes; log {fp.posix(log.path)}")
                return EXIT_TURNED
            print(f"failed: the agy tool gave no report (exit {code}, status {status or 'none'}); log "
                  f"{fp.posix(log.path)}")
            return EXIT_FAILED
        denied = denied_reads(err, sends)
        for s in (s for _, named in denied for s in named):
            s["denied"] = True
        shown_open = opened(out, tmp, [s["name"] for s in sends])
        for s in sends:
            s["opened"] = s["name"] in shown_open
        verified, check = read_check(text, sends)
        # soft-denied: the run went on without the file, so its answer is not a review of it. A picture beside it is only
        # named as not opened; so is one behind a notice that names no file, when the answer confirms the reviewed file
        for line, named in denied:
            if any(not s.get("shows") for s in named) or not (named or (verified and unopened(text, sends))):
                log.add(f"failed: a tool action was denied: {line}")
                if paid:
                    print(f"credits: {CREDITS}; the reviewer was not allowed to open the file, so its answer is not kept; log "
                          f"{fp.posix(log.path)}")
                    return EXIT_CREDITS
                print(f"failed: the reviewer was not allowed to open the file, so its answer is not kept; log "
                      f"{fp.posix(log.path)}")
                return EXIT_FAILED
        log.add(f"read check: {check}")
        model = a.model
        if item.kind == "cut":  # what is kept of the cut: a list of what it held, never the file
            seen = review_flags.times(text, shots_on(item), (sends[0]["probe"] or {}).get("duration"), verified)
            of = report.with_name(report.stem + cut_reel.LIST_SUFFIX)
            files_.swap_in(of, files_.as_json(cut_reel.note(item.ctx["cut"], item.ctx["film"], seen)))
        files_.swap_in(report, files_.as_text(report_text(L, item, sends, of, model, brief, text, log, cap, check, a.brief,
                                                          not_sent, a.arrival, own)))
        log.add(f"{fp.now()} report {fp.posix(report)}")
        reg = [*tool_cmd(a.fp), "report", str(L.dir), "add", "--item", item.key, "--by", "gemini", "--file",
               str(report), "--of", str(of)] + (["--model", model] if model else [])
        reg += ["--brief", a.brief] if a.brief != "review" else []
        fields = fields_of(L, item, a.brief)
        if fields:
            facts = review_flags.read(text, item.key, *fields, (sends[0]["probe"] or {}).get("duration"), verified)
            review_flags.lean(facts, unopened(text, sends, lost), {
                sh["id"]: {"cast": sh.get("cast") or [], "locations": [x for x in [guises.place_of(item.ctx["sc"], sh)] if x]}
                for sh in item.ctx["sc"]["shots"] if sh["id"] in fields[0]})
            listed = report.with_suffix(".flags.json")
            files_.swap_in(listed, files_.as_json(facts))
            reg += ["--flags", str(listed)]
        log.add(f"register: {subprocess.list2cmdline(reg)}")
        try:
            r = subprocess.run(reg, cwd=str(fp.ROOT), capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=FP_TIMEOUT_S, creationflags=NO_WINDOW)
            rcode, rout = r.returncode, (r.stdout or "") + (r.stderr or "")
        except (OSError, subprocess.TimeoutExpired):
            rcode, rout = None, "fp could not be run or did not finish"
        log.add(f"fp exit {rcode}\n{rout}")
        print(f"report: {fp.posix(report)}")
        if not verified:
            print("note: the report is marked not verified as having read the file")
        print(f"log: {fp.posix(log.path)}")
        if rcode != 0:
            print("not registered: the report is written; register it with " + subprocess.list2cmdline(reg))
            return EXIT_UNREGISTERED
        print(rout.strip().splitlines()[-1] if rout.strip() else f"registered on {item.key}")
        if paid:
            print(f"credits: {CREDITS}; the report is kept")
            return EXIT_CREDITS
        return EXIT_OK
    finally:
        removed = remove_folder(tmp)
        lock.release()
        if removed:
            lock.path.unlink(missing_ok=True)
        log.add(f"{fp.now()} temp folder {'removed' if removed else 'NOT removed: ' + fp.posix(tmp)}")
        if not removed:
            print(f"note: the temp folder {fp.posix(tmp)} could not be removed")


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    try:
        return run(argv)
    except Refused as e:
        print(f"refused: {e}; nothing was sent")
        return EXIT_REFUSED
    except fp.UserError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_INPUT
    except fp.LedgerError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_LEDGER
    except OSError:
        print("error: a file of the item or the reviews folder could not be read or written", file=sys.stderr)
        return EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
