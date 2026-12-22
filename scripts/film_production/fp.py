"""Film production ledger CLI: one JSON file is the truth for a project.

    python scripts/film_production/fp.py <command> <project> ...

Contract (schema, versioning rules, commands, exit codes):
    pipelines/film/references/ledger.md
<project> is a bare name (projects/<name>/) or a path to the project folder; the ledger is <project>/production.json.
Exit codes: 0 ok, 1 user error, 2 ledger missing or corrupt. Stdlib only; no GPU, no network, no money.
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import fnmatch
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import sys
import time
import unicodedata
import uuid
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCAL_CONFIG = "barsheet.local.json"  # at the root, never in the repository: this machine's own settings


def comfy_home() -> Path:
    """The ComfyUI workspace this platform renders through and reads model notes from (scripts/h3_studio.py, the
    long-take runner, scripts/digital_double, _shared/models): BARSHEET_COMFY_HOME, else "comfy_home" in
    barsheet.local.json, else this folder, where none of those exist and each tool says so itself."""
    given = os.environ.get("BARSHEET_COMFY_HOME")
    if not given:
        try:
            given = json.loads((ROOT / LOCAL_CONFIG).read_text(encoding="utf-8")).get("comfy_home")
        except (OSError, ValueError, AttributeError):
            given = None
    return Path(given).resolve() if given else ROOT


COMFY_HOME = comfy_home()
SCHEMA = "film_production/v5"
OLD_SCHEMAS = ("film_production/v1", "film_production/v2", "film_production/v3", "film_production/v4")  # migrated on
# load, saved as SCHEMA
LEDGER = "production.json"
# The rungs `draft` and `final` (a take exists / an approved take exists) keep their names: the desk reads them. They
# are not the job grade `draft | final` (exploration / where the gate applies).
LADDER = ("beats", "plan", "stills", "previs", "blockout", "refs", "prompt", "draft", "final", "finish")
KINDS = {"scene": ("beats", "plan", "stills", "previs", "blockout", "refs"), "shot": ("board", "paint"),
         "job": ("prompt",), "project": ("story", "script", "song"), "film": ("story", "script")}
PROJECT = "project"  # the scope word for the world's own kinds; never a scene, shot or job id
FILM_KINDS = KINDS["film"]  # held by a film; `project story|script` means the film named by --film, or the only film
FILM_SCOPE = "film:"  # `film:<fid>` is a film's scope as it is typed
LEGACY = {"scene": ("legacy_boards",)}  # retired rungs: kept as history, never on the ladder, never an open verdict
RUNG = {"beats": "beats", "plan": "plan", "stills": "stills", "previs": "previs", "blockout": "blockout",
        "refs": "refs", "prompt": "prompt", "board": "board", "paint": "refs",  # shot paint = painted blockout frames
        "story": "story", "script": "script", "song": "song"}  # project kinds: not rungs, never held
# quick: plan -> stills -> blockout; full: plan -> stills -> previs -> blockout; direct: no guide video, plan -> refs
TRACKS = ("quick", "full", "direct")
GUIDE_RUNGS = ("stills", "previs", "blockout")  # optional on the direct track, never required there
MOTIONS = ("none", "context", "chain")  # what a local H3 run of the scene needs to hold continuity
TARGETS = ("seedance", "h3")  # the keys of the target registry (targets.py)
GRADES = ("draft", "final")
REF_ROLES = ("character", "location", "look", "prop", "first", "last", "anchor", "panel", "guide", "voice", "music",
             "sound")
H3_MODES = ("t2v", "i2v", "fl2v", "ref2v")
FILE_KINDS = ("beats", "plan", "blockout", "story", "script", "song")  # one file per version (story, script: markdown)
DIR_KINDS = ("stills",)  # one folder per version: the approved shot stills, stills/<sid>/vNNN
# The seven steps (2026-12-21) over the ladder's rungs: a recommended path, never a wall. Idea and script are the
# film's story and script (not rungs); a shot board is storyboard work, a shot paint asset work, a take a pick.
STEP_NAMES = ("idea", "script", "storyboard", "assets", "shots", "pick", "cut")
STEPS = {"story": "1/7 idea", "song": "1/7 idea", "script": "2/7 script",
         "beats": "3/7 storyboard", "plan": "3/7 storyboard", "stills": "3/7 storyboard", "board": "3/7 storyboard",
         "previs": "4/7 assets", "blockout": "4/7 assets", "refs": "4/7 assets", "paint": "4/7 assets",
         "prompt": "5/7 shots", "draft": "5/7 shots", "final": "6/7 pick", "take": "6/7 pick", "finish": "7/7 cut"}
ASSET_STATES = ("draft", "tested", "locked")  # a cast member's, a place's, a library entry's and a lock's; absent: draft
LOCK_KINDS = ("lens", "light", "voice", "behaviour", "other")  # craft/reference-scoping.md, Locks
LOCK_OWNER = {"lens": None, "light": "place", "voice": "cast", "behaviour": "cast", "other": "any"}
LOCK_TEXT_MAX = 4000
LIB_ROUTES = ("krea2", "nano-banana-3", "blender", "elevenlabs", "by-hand", "other")  # how a library file is made
STILLS_ROUTES = ("krea2", "nano-banana-3")  # route.stills; Nano Banana 3 is made by hand in Google's own app
PROMPT_MAX = 8000  # a library entry's prompt
# Sending a failed take back to its cause: key -> label, the step it points at, the first place to look.
SYMPTOMS = {  # agrees with the Fix ladder in pipelines/film/rules.md
    "identity": {"label": "Face or costume drifts from the sheet", "step": "assets",
                 "first": "The character's sheet, then the stills, then the prompt; set the sheet back to draft"},
    "place": {"label": "The place is wrong or changes between shots", "step": "assets",
              "first": "The place's plate and lock"},
    "look": {"label": "Light, lens or colour is off the look", "step": "assets",
             "first": "The place's light lock and the lens lock, then the plates"},
    "voice": {"label": "The voice changes, the accent slips or speech is rushed", "step": "assets",
              "first": "The voice lock, then the line against the shot's seconds"},
    "acting": {"label": "Acting reads false: cartoon emotion, a frozen listener, a repeated tic, a figure that slides "
                        "or floats", "step": "shots", "first": "The performance lines of the prompt"},
    "staging": {"label": "A figure is in the wrong spot, at the wrong size or facing the wrong way, or two swap places",
                "step": "assets", "first": "The blockout: position, scale and facing are keyed there. With no guide, "
                                           "the measured positions in the prompt"},
    "camera": {"label": "The camera path, the framing or the cut frame is not the plan's", "step": "assets",
               "first": "The blockout's camera; the shot's plate owns its framing"},
    "missing": {"label": "An event never appears, or one was invented", "step": "assets",
                "first": "The blockout: every event the audience must see is keyed there. With no guide, the beat "
                         "line in the prompt"},
    "pacing": {"label": "Shot order, a hold too long, a beat that lands wrong", "step": "storyboard",
               "first": "The plan or the beats, then the pre-vis"},
    "artefact": {"label": "A sound setup that rendered badly: a glitch, burned-in text, extra limbs or people",
                 "step": "shots", "first": "A new take with the same inputs, once; then name it in the prompt's "
                                           "exclusions"},
    "sound": {"label": "Music or sound is wrong", "step": "cut",
              "first": "The sound laid under the cut, or the sound reference"},
    "other": {"label": "Something else", "step": "shots", "first": "Say what in the note"},
}
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
BIBLE_KEYS = {"story": "story", "canon": "canon", "style": "style_recipe", "lessons": "lessons"}
AUDIO_KINDS = ("song", "voice", "sfx")  # a scene's sound on its own clock (`fp audio`); the file is never copied
AUDIO_EXT = (".wav", ".mp3", ".flac", ".ogg", ".m4a")
AUDIO_AT = (-600.0, 36000.0)  # seconds on the scene's clock where the file starts
AUDIO_IN = (0.0, 3600.0)  # seconds skipped at the head of the file
AUDIO_GAIN = (-60.0, 12.0)  # dB
AUDIO_LABEL_MAX = 120
REF_KINDS = {"image": (".png", ".jpg", ".jpeg", ".webp"), "video": (".mp4", ".mov", ".webm", ".mkv"),
             "audio": AUDIO_EXT, "text": (".md", ".txt", ".json")}
TAG_RE = re.compile(r"[a-z0-9-]{1,32}")
TAGS_MAX = 12
ABOUT_MAX = 600  # a library entry's, a cast member's and a location's `about`
LEARNING_MAX = 1000
BACKGROUND_MAX = 12000  # the world's and a film's background: backstory and context, the director's words
# file names that read as a key or a secret: a conversation turn may not read one, by its own tools or through fp
KEY_NAMES = ("*token*", "*credential*", "*secret*", "*apikey*", "*api_key*", "*api-key*", "*key.txt", "*.key", "*.pem", ".env",
             ".env.*")


# pictures, video, sound and documents: no key is kept in one, so a world's token_sheet.pdf or secret_door.png is none
NO_KEY_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".mov", ".webm", ".mkv", ".m4v", ".wav", ".mp3", ".flac",
              ".ogg", ".m4a", ".pdf", ".md", ".docx"}


def reads_as_key(name: str) -> bool:
    """A file that stays out of a backup (backups.py): KEY_NAMES, sparing media and documents."""
    return any(fnmatch.fnmatchcase(name.lower(), n) for n in KEY_NAMES) and Path(name).suffix.lower() not in NO_KEY_EXT


class UserError(Exception):
    """Bad input: exit 1, message only."""


def refusal(sentence: str, hint: str | None = None) -> UserError:
    """A refusal the desk's forms show: line one a plain sentence in the director's terms (no flag, command or
    placeholder), the command hint, if any, on line two."""
    return UserError(sentence + (f"\n{hint}" if hint else ""))


class LedgerError(Exception):
    """Ledger missing or corrupt: exit 2."""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def num(x):
    x = float(x)
    return int(x) if x.is_integer() else x


def posix(p) -> str:
    return str(p).replace("\\", "/")


def money(x) -> str:
    return "$?" if x is None else f"${float(x):.2f}"


def finite(text: str) -> float:
    try:
        x = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text}")
    if not math.isfinite(x):
        raise argparse.ArgumentTypeError(f"not a finite number: {text}")
    return x


def seconds(text: str) -> float:
    x = finite(text)
    if x < 0:
        raise argparse.ArgumentTypeError(f"time must be >= 0: {text}")
    return x


IGNORED_FILES = {"thumbs.db", "desktop.ini", ".ds_store"}  # OS clutter that appears in folders on its own


def file_sha1(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def facts(path: Path) -> tuple[str, int, int | None]:
    """(sha1, bytes, files). A directory hashes its sorted relative names + sizes + content hashes (no mtimes)."""
    if not path.is_dir():
        return file_sha1(path), path.stat().st_size, None
    files = sorted((p.relative_to(path).as_posix(), p) for p in path.rglob("*")
                   if p.is_file() and p.name.lower() not in IGNORED_FILES)
    h, total = hashlib.sha1(), 0
    for rel, p in files:
        size = p.stat().st_size
        h.update(f"{rel}\0{size}\0{file_sha1(p)}\n".encode("utf-8"))
        total += size
    return h.hexdigest(), total, len(files)


PANEL_MARK = "FILM_DESK_PANEL"  # set by the desk on its Claude turns; the desk's own routes call fp without it
PRESS_MARK = "FILM_DESK_PRESS"  # set by the desk on what the director presses, his runs included


def actor() -> str:
    """Who this command is for, claude or director: a desk turn is Claude's, a press on the desk the director's. At a
    terminal, a command a Claude Code session types is Claude's (it marks its shells with CLAUDECODE)."""
    if PANEL_MARK in os.environ:
        return "claude"
    return "claude" if "CLAUDECODE" in os.environ and PRESS_MARK not in os.environ else "director"


# --------------------------------------------------------------------------- the cross-process lock
LOCK_WAIT_S = 30.0
LEDGER_BUSY = "the ledger is in use by another command; try again"


HELD: set[str] = set()  # the lock files this process holds, normcased absolute paths


class FileLock:
    """An exclusive lock held on a kept lock file (msvcrt.locking on Windows, flock elsewhere): the OS drops it when
    the holder exits or dies, so a crashed writer never leaves the ledger locked. `with FileLock(p):` waits up to
    LOCK_WAIT_S and then raises UserError(LEDGER_BUSY)."""

    def __init__(self, path: Path, busy: str = LEDGER_BUSY):
        self.path = Path(path)
        self.busy = busy
        self.fd: int | None = None

    def acquire(self, wait_s: float | None = None) -> bool:
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o666)
        deadline = time.monotonic() + (LOCK_WAIT_S if wait_s is None else wait_s)
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.fd = fd
                HELD.add(os.path.normcase(str(self.path.resolve())))
                return True
            except OSError:
                if time.monotonic() >= deadline:
                    os.close(fd)
                    return False
                time.sleep(0.05)

    def release(self) -> None:
        fd, self.fd = self.fd, None
        if fd is None:
            return
        HELD.discard(os.path.normcase(str(self.path.resolve())))
        try:
            if os.name == "nt":
                import msvcrt
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

    def __enter__(self) -> "FileLock":
        if not self.acquire():
            raise UserError(self.busy)
        return self

    def __exit__(self, *exc) -> None:
        self.release()


def ledger_lock(proj: Path) -> FileLock:
    """Held by every write of a ledger, from before it is read until after it is saved (the CLI in main(), the runners
    through record_take)."""
    return FileLock(Path(proj) / (LEDGER + ".lock"))


def _retry(fn, wait_s: float):
    """fn(), retried on PermissionError: on Windows a replace fails while a reader has the file open, and an open can
    fail for the instant a replace takes."""
    deadline = time.monotonic() + wait_s
    while True:
        try:
            return fn()
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.05)


# --------------------------------------------------------------------------- ledger
def project_dir(ref: str) -> Path:
    if os.path.isabs(ref) or "/" in ref or "\\" in ref or ref.startswith("."):
        return Path(ref).resolve()
    return ROOT / "projects" / ref


class Ledger:
    def __init__(self, ref: str):
        if not ref.strip():
            raise UserError("empty project name")
        self.ref = ref
        self.dir = project_dir(ref)
        self.path = self.dir / LEDGER
        self.data: dict = {}
        self.migrated: list[str] = []
        self.text: str | None = None  # the file as it was read: what a save is compared with
        self.outside: tuple | None = None  # what off_ledger read beside the ledger, once per load
        self.copies: dict | None = None  # what kept_copy read of the backups, once per load

    @property
    def cli(self) -> str:
        """The project as it should be typed in a suggested command."""
        return f'"{self.ref}"' if " " in self.ref else self.ref

    def load(self) -> "Ledger":
        if not self.path.is_file():
            raise LedgerError(f"no ledger at {posix(self.path)}; run fp init")
        try:
            self.text = _retry(lambda: self.path.read_text(encoding="utf-8"), 3.0)
            data = json.loads(self.text)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            raise LedgerError(f"ledger corrupt: {posix(self.path)}: {e}")
        check_shape(data, self.path)
        self.migrated = migrate(data)  # read-only commands never write; the first save writes v3 and logs this
        if self.migrated:  # the ladder changed under the stored status; re-derive it in memory too
            derive_status(data)
        self.data = data
        self.outside = self.copies = None
        return self

    def kept_copy(self, save: dict, path: str) -> Path | None:
        """The copy of a file that a save (an entry of history) deleted or wrote over; None when it is not kept."""
        if self.copies is None:
            self.copies = {(r["n"], r["at"], f.get("path")): backups.home(self.dir) / "removed" / r["id"] / f["kept"]
                           for r in backups.kept(self.dir) for f in r["files"] if f.get("kept")}
        copy_ = self.copies.get((save["n"], save["date"], path))
        return copy_ if copy_ is not None and copy_.is_file() else None

    def save(self, *events: str, reverts: int | None = None, deletes: list[str] = (),
             writes: list[tuple[str, bytes]] = ()) -> None:
        """Write the ledger with its events. The events of one save share its number n and who made it; the first one
        holds what the save changed (changes.py), which is what fp history shows and fp revert undoes. deletes: the files
        the caller deletes once this is saved; they are copied to the backups first. writes: files of the world written
        with it, (path as the ledger has it, what it holds): one that is there is copied to the backups first too, and
        put back as it was when the ledger cannot be saved."""
        if os.path.normcase(str((self.dir / (LEDGER + ".lock")).resolve())) not in HELD:
            # a read runs without the lock (main: READS), so a write that reached here unlocked is a bug in fp itself
            raise UserError(f"internal: a save of {posix(self.path)} without the ledger lock; nothing written")
        stamp = now()
        self.data["updated"] = stamp
        log = self.data["log"]
        log += [{"date": stamp, "event": e} for e in self.migrated]
        self.migrated = []
        derive_status(self.data)
        entries = [{"date": stamp, "event": e, "n": len(log) + 1, "by": actor()} for e in events]
        was = self._as_read() if self.text is not None else None
        keep_numbers(self.data, was)
        if was is not None and bin_days(was) != bin_days(self.data):
            self.data["bin_since"] = stamp  # what is kept already gets the whole new time from here on (backups.goes)
        changed = changes.diff(was, self.data) if entries and was is not None else []
        if changed:
            entries[0]["changes"] = copy.deepcopy(changed)  # what was there then, never the entries as they live on
        if entries and reverts is not None:
            entries[0]["reverts"] = reverts
        log += entries
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(LEDGER + ".tmp")
        gone = changes.removed(was, self.data) if entries and was is not None else []
        written = [(p, abs_path(self, p).resolve(), raw) for p, raw in writes]
        was_there = {f: f.read_bytes() if f.is_file() else None for _, f, _ in written}
        over = [p for p, f, _ in written if was_there[f] is not None]
        kept = self._keep_removed(gone, deletes, over, entries) if gone or deletes or over else None
        days, emptied, done = bin_days(self.data), [], []
        try:
            if entries and days:  # what is past its time goes with this save, which says so
                emptied = backups.take(self.dir, days, self.data.get("bin_since"))
            if emptied:
                log.append({"date": stamp, "event": f"emptied after {days} {'day' if days == 1 else 'days'}: "
                            + _kept_names([r for r, *_ in emptied]), "n": entries[0]["n"], "by": entries[0]["by"]})
            text = json.dumps(self.data, indent=2, ensure_ascii=False) + "\n"
            for _, f, raw in written:
                f.parent.mkdir(parents=True, exist_ok=True)
                _swap(f, raw, new=was_there[f] is None)
                done.append(f)
            tmp.write_text(text, encoding="utf-8")
            _retry(lambda: os.replace(tmp, self.path), 10.0)  # written beside, then swapped whole
        except BaseException as exc:
            left = self._take_back(tmp, {f: was_there[f] for f in done}, emptied)
            if kept and not left:
                backups.drop(kept)  # nothing was removed
            if left:
                raise refusal(f"This could not be saved, and the words before could not be put back into {', '.join(left)}, "
                              "which holds the new ones now. The disk may be full. The words before are kept in "
                              f"{backups.PLACE}/{self.dir.resolve().name}/removed/{kept.name}.") from exc
            raise
        self.text = text
        for _, _, d in emptied:
            backups.drop(d)

    def _take_back(self, tmp: Path, wrote: dict, emptied: list) -> list[str]:
        """After a save that failed: the files are what the ledger on disk says again. The half-written ledger goes first:
        on a full disk its room is what the words before need. The files that still hold the new words."""
        left = []
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        backups.give_back(emptied)
        for f, raw in wrote.items():
            try:
                f.unlink(missing_ok=True) if raw is None else _swap(f, raw)
            except OSError:
                if raw is not None:
                    left.append(store_path(self, f))
        return left

    def _keep_removed(self, gone: list[tuple], deletes: list[str], over: list[str], entries: list[dict]) -> Path:
        """Before a save that takes entries out or writes over a file: the ledger as it is, the names of the entries'
        files, and a copy of the files the caller deletes or the save writes over (backups.py). Every removal and every
        edit in place passes here, a revert's too. No copy, no removal and no edit."""
        edit = not gone and not deletes
        paths = [x["path"] for _, entry in gone for x in _files_of(entry)]
        paths += [p for name, entry in gone for p in _typed_files(name, entry)]
        going = {abs_path(self, p).resolve(): str(p) for p in (*deletes, *over)}
        files = {abs_path(self, p).resolve(): p for p in paths}
        try:
            return backups.keep(self.dir, [(p, f, f in going) for f, p in {**going, **files}.items()], {
                "at": entries[0]["date"], "by": entries[0]["by"], "n": entries[0]["n"],
                "said": [e["event"] for e in entries], **({"edit": True} if edit else {})}, reads_as_key)
        except OSError:
            if edit:
                raise refusal("The copy of the words this replaces could not be written, so nothing was changed. The disk "
                              "may be full, or a file may be open in another program.")
            raise refusal("The copy that is made before a removal could not be written, so nothing was removed. The disk "
                          "may be full, or a file may be open in another program.")

    def _as_read(self) -> dict:
        """The ledger as this command read it, in today's schema: a migration is not one of the save's changes."""
        data = json.loads(self.text)
        check_shape(data, self.path)
        migrate(data)
        return data


BIN_DAYS = 30  # how long what a removal or an edit in place took away is kept when the world does not say
BIN_MOST = 3650
BIN_NAMED = 20  # kept things a line names before it counts the rest


def bin_days(data) -> int | None:
    """The days a world keeps what was removed: 0 for good, None for a value that cannot be read (nothing is emptied)."""
    x = data.get("bin_days", BIN_DAYS)
    return x if type(x) is int and 0 <= x <= BIN_MOST else None


def kept_words(L: "Ledger", entry: dict) -> str | None:
    """Where a copy of the words a version was registered with is kept, for one whose file holds others: an edit in place
    that was cut off between the file and the ledger leaves it so, with no change to undo."""
    for r in backups.kept(L.dir):
        for f in r["files"]:
            if r["edit"] and f.get("kept") and f.get("path") == entry.get("path"):
                copy_ = backups.home(L.dir) / "removed" / r["id"] / f["kept"]
                if copy_.is_file() and file_sha1(copy_) == entry.get("sha1"):
                    return f"{backups.PLACE}/{L.dir.resolve().name}/removed/{r['id']}/{f['kept']}"
    return None


def _kept_names(rows: list[dict]) -> str:
    """What copies were kept of (rows of backups.kept), as the log line names them."""
    said = [plain_event(r["said"][0]) + (f" and {len(r['said']) - 1} more" if len(r["said"]) > 1 else "")
            + f" (change {r['n']})" + (f", with what was put in its folder since: {', '.join(r['put_in'][:3])}"
                                       + (f" and {len(r['put_in']) - 3} more" if len(r["put_in"]) > 3 else "")
                                       if r.get("put_in") else "")
            if r["n"] else f"a copy that cannot be read ({r['id']})" for r in rows]
    return "; ".join(said[:BIN_NAMED]) + (f"; and {len(said) - BIN_NAMED} more" if len(said) > BIN_NAMED else "")


def check_shape(data, path: Path) -> None:
    def bad(msg):
        raise LedgerError(f"ledger corrupt: {posix(path)}: {msg}")

    if not isinstance(data, dict) or data.get("schema") not in (SCHEMA, *OLD_SCHEMAS):
        bad(f"schema is not {SCHEMA}")
    for key, typ in (("scenes", list), ("costs", list), ("gates", dict), ("log", list), ("bible", dict)):
        data.setdefault(key, typ())
        if not isinstance(data[key], typ):
            bad(f"'{key}' is not a {typ.__name__}")
    for key, typ in (("artifacts", dict), ("library", list), ("learnings", list), ("flags", list), ("reports", list),
                     ("films", list), ("locks", list), ("looks", list)):  # v4 and v5; absent on older schemas
        if key in data and not isinstance(data[key], typ):
            bad(f"'{key}' is not a {typ.__name__}")
    for key in ("library", "learnings", "flags", "reports", "films", "locks", "looks"):
        if not all(isinstance(x, dict) and isinstance(x.get("id"), str) for x in data.get(key) or []):
            bad(f"'{key}' entries need an id")
    film_ids = {f["id"] for f in data.get("films") or []}
    for f in data.get("films") or []:  # v5: a film's title and its story and script slots
        arts = f.get("artifacts")
        if not isinstance(f.get("title"), str):
            bad(f"film {f['id']} has no title")
        if not isinstance(arts, dict) or not all(
                isinstance(arts.get(k), dict) and isinstance(arts[k].get("versions"), list) for k in FILM_KINDS):
            bad(f"film {f['id']}: 'artifacts' needs its {' and '.join(FILM_KINDS)} slots")
    for sc in data["scenes"]:
        if not isinstance(sc, dict) or not isinstance(sc.get("id"), str):
            bad("a scene has no id")
        if data.get("schema") == SCHEMA and sc.get("film") is not None and sc.get("film") not in film_ids:
            bad(f"scene {sc['id']} names film {sc.get('film')}, which is not one of the films")
        for key in ("shots", "jobs"):
            items = sc.setdefault(key, [])
            if not isinstance(items, list) or not all(isinstance(x, dict) and isinstance(x.get("id"), str) for x in items):
                bad(f"scene {sc['id']}: '{key}' entries need an id")
        for jb in sc["jobs"]:
            if not isinstance(jb.setdefault("takes", []), list):
                bad(f"job {jb['id']}: 'takes' is not a list")
        audio = sc.get("audio")  # optional: absent means no sound, so it is never added on load
        if audio is not None and not (isinstance(audio, list) and all(
                isinstance(x, dict) and isinstance(x.get("id"), str) for x in audio)):
            bad(f"scene {sc['id']}: 'audio' entries need an id")
        lines = sc.get("lines")  # optional (2026-12-20, no schema bump): absent means no spoken lines
        if lines is not None and not (isinstance(lines, list) and all(
                isinstance(x, dict) and isinstance(x.get("id"), str) and isinstance(x.get("text"), str) for x in lines)):
            bad(f"scene {sc['id']}: 'lines' entries need an id and a text")


def migrate(data) -> list[str]:
    """Older schemas -> SCHEMA in place, one step at a time. v1 -> v2: the retired scene rung `boards` becomes
    `legacy_boards` (history, off the ladder). v2 -> v3: an empty `stills` slot per scene (the rung between plan and
    previs). v3 -> v4: project story/script slots, library, learnings, scene motion, job target/grade/waiver/refs/h3,
    take grade/target. v4 -> v5: one film f01 titled as the project holds every scene, the project's story and script
    slots and a world finish gate; its target length is the format's; an empty lock list. Every version, verdict,
    note, take and cost is kept as it was. Returns the log events (none for v5)."""
    if data["schema"] == SCHEMA:
        return []
    for sc in data["scenes"]:
        if not isinstance(sc.setdefault("artifacts", {}), dict):
            raise LedgerError(f"ledger corrupt: scene {sc['id']}: 'artifacts' is not a dict")
    events = []
    if data["schema"] == "film_production/v1":
        events.append("migrate film_production/v1 -> film_production/v2: "
                      "ladder beats, plan, previs, blockout, refs, prompt, draft, final, finish")
        for sc in data["scenes"]:
            art = sc["artifacts"]
            if "boards" in art:
                old = art.pop("boards")
                if isinstance(old, dict) and old.get("versions"):
                    art["legacy_boards"] = old
                    events.append(f"migrate: {sc['id']} boards ({len(old['versions'])} versions) "
                                  f"kept as legacy_boards history")
            for kind in ("beats", "previs", "blockout", "refs"):  # the v2 shape: a slot per kind, the track key
                art.setdefault(kind, empty_slot())
            sc.setdefault("track", None)
        data["schema"] = "film_production/v2"
    if data["schema"] == "film_production/v2":
        events.append(f"migrate film_production/v2 -> film_production/v3: ladder {', '.join(LADDER)}; "
                      f"empty stills slot added to {len(data['scenes'])} scene(s)")
        for sc in data["scenes"]:
            sc["artifacts"].setdefault("stills", empty_slot())
        data["schema"] = "film_production/v3"
    if data["schema"] == "film_production/v3":
        arts = data.setdefault("artifacts", {})
        for kind in KINDS["project"]:
            arts.setdefault(kind, empty_slot())
        data.setdefault("library", [])
        data.setdefault("learnings", [])
        data.setdefault("flags", [])
        data.setdefault("reports", [])
        jobs = 0
        for sc in data["scenes"]:
            sc.setdefault("motion", {"mode": "none", "note": ""})
            for jb in sc["jobs"]:
                jobs += 1
                jb.setdefault("target", route_target(jb.get("route")))
                for key, value in (("grade", "final"), ("waiver", None), ("refs", []), ("h3", None)):
                    jb.setdefault(key, value)
                for t in jb["takes"]:
                    t.setdefault("grade", jb["grade"])
                    t.setdefault("target", jb["target"])
        events.append(f"migrate film_production/v3 -> film_production/v4: project story, script and song slots, library, "
                      f"learnings, flags, reports; motion none on {len(data['scenes'])} scene(s); {jobs} job(s) graded "
                      f"final, target from the route")
        data["schema"] = "film_production/v4"
    arts = data.setdefault("artifacts", {})
    title = data.get("title") or data.get("project") or "Film"
    finish = data["gates"].pop("finish", None)
    film = {"id": "f01", "title": title, "about": "", "order": 1,
            "target_length_s": (data.get("format") or {}).get("target_length_s"),
            "artifacts": {k: arts.pop(k, None) or empty_slot() for k in FILM_KINDS}, "finish": finish,
            "created": data.get("created") or now()}
    arts.setdefault("song", empty_slot())
    data["films"], data["films_seq"] = [film], 1
    for sc in data["scenes"]:
        sc["film"] = "f01"
    data.setdefault("locks", [])
    events.append(f"migrate film_production/v4 -> {SCHEMA}: one film f01 \"{title}\" holding {len(data['scenes'])} "
                  f"scene(s), the story and script" + (" and the finish gate" if finish else "") + "; locks")
    data["schema"] = SCHEMA
    return events


def route_target(route) -> str | None:
    """A v3 job's target from its provider route: h3 or seedance when the route names one, else None."""
    r = str(route or "").lower()
    return next((t for t in ("h3", "seedance") if t in r), None)


def store_path(L: Ledger, p: Path) -> str:
    """Relative to the project folder when inside it, absolute otherwise; forward slashes."""
    p = p.resolve()
    try:
        return p.relative_to(L.dir.resolve()).as_posix()
    except ValueError:
        return posix(p)


def abs_path(L: Ledger, stored: str) -> Path:
    q = Path(stored)
    return q if q.is_absolute() else L.dir / q


def picture_there(L: Ledger, stored: str | None) -> bool:
    """Whether a sheet or plate the ledger names is a file that is there: a path whose file is gone is no picture."""
    return bool(stored) and abs_path(L, stored).is_file()


def locate(L: Ledger, value: str, want: str = "file") -> Path | None:
    """A path as typed: relative to the working directory first, then to the project folder."""
    if not value.strip():
        raise UserError("empty path")
    for cand in (Path(value), L.dir / value):
        if (want == "file" and cand.is_file()) or (want == "dir" and cand.is_dir()) or (want == "any" and cand.exists()):
            return cand.resolve()
    return None


def need_file(L: Ledger, value: str) -> Path:
    p = locate(L, value, "file")
    if p is None:
        raise UserError(f"file not found: {value}")
    return p


def need_version(L: Ledger, kind: str, value: str) -> Path:
    """A version's path: a file for FILE_KINDS (a registered folder would change when files land beside the guide or
    plan), a folder that keeps its contract for DIR_KINDS, a file or a directory for the rest."""
    if kind in FILE_KINDS:
        return need_file(L, value)
    return need_stills(L, value) if kind in DIR_KINDS else need_artifact(L, value)


STILLS_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]*_.+\.png|CONTACT_.+\.jpe?g|SHOTLIST\.md", re.I)


def need_stills(L: Ledger, value: str) -> Path:
    """A stills version folder, flat: the approved panels/boards `<shot id>_*.png`, an optional `CONTACT_*.jpg` and an
    optional `SHOTLIST.md`. Anything else is refused, so the version holds only what the director approved."""
    d = locate(L, value, "dir")
    if d is None:
        raise UserError(f"a stills version is a folder (stills/<sid>/vNNN); directory not found: {value}")
    files = [p for p in d.rglob("*") if p.is_file() and p.name.lower() not in IGNORED_FILES]
    stray = sorted(p.relative_to(d).as_posix() for p in files if p.parent != d or not STILLS_FILE.fullmatch(p.name))
    if stray:
        raise UserError(f"{posix(d)} holds files outside the stills contract (<shot id>_*.png, CONTACT_*.jpg, "
                        f"SHOTLIST.md): {', '.join(stray[:5])}" + (" ..." if len(stray) > 5 else ""))
    if not any(p.suffix.lower() == ".png" for p in files):
        raise UserError(f"{posix(d)} has no <shot id>_*.png still")
    return d


def need_artifact(L: Ledger, value: str) -> Path:
    """A version is a file or a directory (a boards folder, a pre-vis render folder)."""
    p = locate(L, value, "any")
    if p is None or not (p.is_file() or p.is_dir()):
        raise UserError(f"file or directory not found: {value}")
    return p


def path_or_ref(L: Ledger, value: str) -> str:
    """Store an existing file as a ledger path; anything else (memory:..., a future file) as typed."""
    p = locate(L, value, "any")
    if p is not None:
        return store_path(L, p)
    print(f"warning: {value} does not exist here; stored as typed", file=sys.stderr)
    return value.replace("\\", "/")


# --------------------------------------------------------------------------- lookups
def scenes_in_order(data) -> list[dict]:
    return sorted(data["scenes"], key=lambda s: (s.get("order", 0), s["id"]))


def library_of(data) -> list[dict]:
    return data.get("library") or []


def links(entry: dict, key: str) -> list[str]:
    """The cast, locations or scenes a library entry names; none for a value written by hand that is no list of names."""
    return [x for x in entry[key] if isinstance(x, str)] if isinstance(entry.get(key), list) else []


def find_ref(data, rid: str) -> dict:
    hit = next((x for x in library_of(data) if x["id"] == rid), None)
    if hit is None:
        raise UserError(f"no library entry {rid} (have: {', '.join(x['id'] for x in library_of(data)) or 'none'})")
    return hit


def films_in_order(data) -> list[dict]:
    return sorted(data.get("films") or [], key=lambda f: (f.get("order", 0), f["id"]))


def film_list(data) -> str:
    return ", ".join(f"{f['id']} {f.get('title')}" for f in films_in_order(data)) or "none"


def find_film(data, fid: str) -> dict:
    hit = next((f for f in data.get("films") or [] if f["id"] == fid), None)
    if hit is None:
        raise refusal(f"There is no film {fid} in this world (films: {film_list(data)}).")
    return hit


def pick_film(data, fid: str | None = None) -> dict:
    """The film named, else the world's only film; refused with the list when there are several, or none."""
    if fid:
        return find_film(data, fid)
    films = films_in_order(data)
    if len(films) == 1:
        return films[0]
    if not films:
        raise refusal("This world has no film yet; add one first.", "fp film <p> add --title T")
    raise refusal(f"This world holds {len(films)} films; say which one ({film_list(data)}).", "--film FID")


def is_film(obj) -> bool:
    return isinstance(obj, dict) and "finish" in obj and "title" in obj and "shots" not in obj


def film_scenes(data, film: dict) -> list[dict]:
    return [sc for sc in scenes_in_order(data) if sc.get("film") == film["id"]]


def orphan_scenes(data) -> list[dict]:
    """Scenes naming no film of the world (a hand edit): shown with the world, never lost."""
    ids = {f["id"] for f in data.get("films") or []}
    return [sc for sc in scenes_in_order(data) if sc.get("film") not in ids]


def film_scope(data, film: dict) -> str:
    """How the film's own kinds are typed: `project` while it is the only film, else `film:<fid>`."""
    return PROJECT if len(data.get("films") or []) == 1 else FILM_SCOPE + film["id"]


def film_flag(data, film: dict) -> str:
    """' --film <fid>' in a suggested command when the world holds several films."""
    return "" if len(data.get("films") or []) <= 1 else f" --film {film['id']}"


def oid(obj: dict) -> str:
    """A scope's id as it is typed: a scene, shot or job id, `film:<fid>`, or `project` for the ledger itself."""
    if is_film(obj):
        return FILM_SCOPE + obj["id"]
    return obj.get("id", PROJECT)


def find_scene(data, sid: str) -> dict:
    for sc in data["scenes"]:
        if sc["id"] == sid:
            return sc
    raise UserError(f"unknown scene {sid}")


def id_owners(data, ident: str):
    for sc in data["scenes"]:
        if sc["id"] == ident:
            yield "scene", sc, sc
        for sh in sc["shots"]:
            if sh["id"] == ident:
                yield "shot", sh, sc
        for jb in sc["jobs"]:
            if jb["id"] == ident:
                yield "job", jb, sc


def resolve_scope(data, scope: str) -> tuple[str, dict, dict | None]:
    """(kind type, owner, scene) for a scope: a scene, shot or job id, `film:<fid>`, or the word `project` (owner = the
    ledger)."""
    if scope == PROJECT:
        return PROJECT, data, None
    if scope.startswith(FILM_SCOPE):
        return "film", find_film(data, scope[len(FILM_SCOPE):]), None
    hits = list(id_owners(data, scope))
    if not hits:
        raise UserError(f"unknown scope {scope}: not a scene, shot or job id")
    if len(hits) > 1:
        raise UserError(f"scope {scope} is ambiguous: " + ", ".join(f"{c} in {sc['id']}" for c, _, sc in hits))
    return hits[0]


def check_id(data, ident: str, cat: str, scene: dict | None = None) -> None:
    """New ids are unique across scenes, shots and jobs (scopes are looked up by id alone)."""
    if not ID_RE.fullmatch(ident):
        raise UserError(f"bad id '{ident}': use letters, digits, _ . or -")
    if ident == PROJECT:
        raise UserError(f"'{PROJECT}' is the project's own scope word; pick another id")
    for c, _, sc in id_owners(data, ident):
        if c != cat or (scene is not None and sc is not scene):
            raise UserError(f"id {ident} is already a {c} in scene {sc['id']}")


def empty_slot() -> dict:
    return {"current": None, "versions": []}


def scope_owner(data, a, kind_type: str, obj: dict, kind: str | None) -> tuple[str, dict]:
    """`project story|script` with --film: that film's slot. --film anywhere else is refused."""
    film = getattr(a, "film", None)
    if film is None:
        return kind_type, obj
    if kind_type == PROJECT and kind in FILM_KINDS:
        return "film", find_film(data, film)
    raise refusal("A film is named only for the project's story or script.", f"fp ... project story|script ... --film FID")


def slot(kind_type: str, obj: dict, kind: str) -> dict:
    if kind not in KINDS[kind_type]:
        raise UserError(f"'{kind}' is not a {kind_type} kind; {kind_type} kinds: {' '.join(KINDS[kind_type])}")
    if kind_type == PROJECT and kind in FILM_KINDS:  # the project's story and script: the world's only film's
        obj, kind_type = pick_film(obj), "film"
    if kind_type == "scene" and kind == "plan":
        holder, key = obj, "plan"
    elif kind_type == "job":
        holder, key = obj, "prompt"
    else:
        holder, key = obj.setdefault("artifacts", {}), kind
    sl = holder.setdefault(key, empty_slot())
    sl.setdefault("current", None)
    sl.setdefault("versions", [])
    return sl


def vnum(v: str) -> int:
    m = re.fullmatch(r"v(\d+)", str(v))
    return int(m.group(1)) if m else 0


def norm_v(text: str) -> str:
    m = re.fullmatch(r"[vV]?(\d+)", str(text).strip())
    if not m or int(m.group(1)) < 1:
        raise UserError(f"bad version '{text}': use vN")
    return f"v{int(m.group(1))}"


def current(sl: dict) -> dict | None:
    return next((x for x in sl["versions"] if x.get("v") == sl.get("current")), None)


def words_mark(world: Path, entry: dict) -> str:
    """What names the words of a version as they are now: the sha1 of its text file (a turn can write over the file
    itself), of anything else what it was registered with. A verdict names the words that were read by it."""
    f = Path(world) / str(entry.get("path") or "")
    if f.suffix.lower() in (".md", ".txt"):
        try:
            return file_sha1(f)
        except OSError:
            pass  # not there: what was registered
    return entry.get("sha1") or hashlib.sha1(  # a folder has no sha1 of its own
        f"{entry.get('path')}|{entry.get('bytes')}|{entry.get('date')}".encode("utf-8", "replace")).hexdigest()


def approved_current(sl: dict) -> bool:
    c = current(sl)
    return c is not None and c.get("verdict") == "approved"


def get_version(sl: dict, v: str) -> dict:
    for x in sl["versions"]:
        if x.get("v") == v:
            return x
    raise UserError(f"no version {v} (have: {', '.join(x['v'] for x in sl['versions']) or 'none'})")


def words_hint(name: str) -> str:
    """What a hint names in place of a text version's file: in a desk turn the words go with the call (called_words)."""
    return WORDS_FROM_CALL if PANEL_MARK in os.environ else f"<{name}>"


def next_vnum(sl: dict) -> int:
    """The next version's number: the highest ever used + 1, so a removed version's number is never given again."""
    return max([vnum(x.get("v", "")) for x in sl["versions"]] + [sl.get("removed_max", 0)]) + 1


def number_gone(sl: dict, n: int) -> None:
    """Version n of a slot was taken out: its number, and every one below it, is not given to another."""
    sl["removed_max"] = max(sl.get("removed_max", 0), n)


def slots_of(data):
    """(key, slot) of every slot of versions in a ledger: song, film:f01/story, s01/plan, sh010/board, j1/prompt."""
    for kind, sl in (data.get("artifacts") or {}).items():
        yield kind, sl
    for f in data.get("films") or []:
        for kind, sl in (f.get("artifacts") or {}).items():
            yield f"{FILM_SCOPE}{f['id']}/{kind}", sl
    for sc in data["scenes"]:
        if sc.get("plan"):
            yield f"{sc['id']}/plan", sc["plan"]
        for x in (sc, *sc["shots"]):
            for kind, sl in (x.get("artifacts") or {}).items():
                yield f"{x['id']}/{kind}", sl
        for jb in sc["jobs"]:
            if jb.get("prompt"):
                yield f"{jb['id']}/prompt", jb["prompt"]


def keep_numbers(data, was=None) -> None:
    """A number is never given again, also once the scene, shot or job that held it is gone and its id is used again:
    the highest number of what is gone since `was` is kept in the ledger's own removed_max, and a slot, a scene's
    sounds and its lines start after what is kept there."""
    kept = dict(data.get("removed_max") or {})
    if was is not None:
        have = {key for key, _ in slots_of(data)}
        gone = [(key, next_vnum({"versions": [], **sl}) - 1) for key, sl in slots_of(was) if key not in have]
        scenes = {sc["id"] for sc in data["scenes"]}
        gone += [(f"{sc['id']}/{seq}", sc.get(seq) or 0) for sc in was["scenes"] if sc["id"] not in scenes
                 for seq in ("audio_seq", "lines_seq")]
        for key, n in gone:
            if n > kept.get(key, 0):
                kept[key] = n
    if not kept:
        return
    data["removed_max"] = kept
    for key, sl in slots_of(data):
        if key in kept:
            number_gone(sl, kept[key])
    for sc in data["scenes"]:
        for seq in ("audio_seq", "lines_seq"):
            if kept.get(f"{sc['id']}/{seq}", 0) > (sc.get(seq) or 0):
                sc[seq] = kept[f"{sc['id']}/{seq}"]


def new_version(L: Ledger, sl: dict, f: Path, note=None, parent=None, v=None, date=None, raw: bytes | None = None) -> dict:
    """Register a file as the next version (or an explicit one); the highest version becomes current. raw: what the file
    will hold, when the save itself writes it."""
    v = v or f"v{next_vnum(sl)}"
    if any(x.get("v") == v for x in sl["versions"]):
        raise UserError(f"{v} is already registered")
    if vnum(v) <= sl.get("removed_max", 0):
        raise refusal(f"{v} is not given again: versions up to v{sl['removed_max']} were removed here. "
                      f"The next version is v{next_vnum(sl)}.")
    if parent:
        parent = norm_v(parent)
        get_version(sl, parent)
    sha, size, nfiles = facts(f) if raw is None else (hashlib.sha1(raw).hexdigest(), len(raw), None)
    if nfiles == 0:
        raise UserError(f"directory has no files: {posix(f)}")
    entry = {"v": v, "path": store_path(L, f), "note": note or "", "date": date or now(), "verdict": "pending",
             "sha1": sha, "bytes": size}
    if nfiles is not None:
        entry["files"] = nfiles
    if parent:
        entry["parent"] = parent
    sl["versions"].append(entry)
    if vnum(v) == max(vnum(x["v"]) for x in sl["versions"]):
        sl["current"] = v
    return entry


def decide(items: list[dict], entry: dict, verdict: str) -> list[dict]:
    """Set a verdict; approving supersedes the previously approved item of the same kind. A verdict on a retired
    version brings it back from history."""
    entry["verdict"] = verdict
    entry.pop("retired_from", None)
    superseded = []
    if verdict == "approved":
        for x in items:
            if x is not entry and x.get("verdict") == "approved":
                x["verdict"] = "superseded"
                superseded.append(x)
    return superseded


def add_note(target: dict, text: str, t=None, by: str = "director", date: str | None = None) -> None:
    note = {"t": num(t)} if t is not None else {}
    note.update({"text": text, "by": by, "date": date or now()})
    target.setdefault("notes", []).append(note)


def check_date(text: str | None) -> None:
    if text:
        try:
            datetime.fromisoformat(text)
        except ValueError:
            raise refusal(f"The date '{text}' is not a calendar date such as 2026-10-30 or 2026-10-30T18:00:00Z.")


def find_take(job: dict, n: str) -> dict:
    if not str(n).isdigit():
        raise UserError(f"bad take number '{n}'")
    for t in job["takes"]:
        if t.get("n") == int(n):
            return t
    raise UserError(f"job {job['id']} has no take {n}")


# --------------------------------------------------------------------------- derived state
def track(sc: dict) -> str:
    """The scene's track; unset means full (cinematic-director's default)."""
    return sc.get("track") or "full"


def ladder(sc: dict) -> tuple[str, ...]:
    """The scene's rungs before the project-level finish; the quick track has no previs rung, the direct track no
    stills, previs or blockout rung (no guide video)."""
    tr = track(sc)
    return tuple(r for r in LADDER[:-1]
                 if not ((r == "previs" and tr == "quick") or (r in GUIDE_RUNGS and tr == "direct")))


def motion(sc: dict) -> dict:
    """The scene's motion: {"mode": none|context|chain, "note"}; none when unset."""
    m = sc.get("motion") or {}
    return {"mode": m.get("mode") or "none", "note": m.get("note") or ""}


def job_grade(jb: dict) -> str:
    """draft | final. A job with no grade predates v4 (the migration grades those final)."""
    return jb.get("grade") or "final"


def blockout_verdict(sc: dict, jb: dict) -> str | None:
    """The verdict of the blockout version the job's clip was cut from (None: no clip)."""
    v = (jb.get("clip") or {}).get("blockout")
    if v is None:
        return None
    versions = slot("scene", sc, "blockout")["versions"]
    return next((x.get("verdict") for x in versions if x.get("v") == v), "unregistered")


def ladder_jobs(sc: dict) -> list[dict]:
    """Final-grade jobs only (a draft is never on the ladder). On the full and quick tracks, those cut from the
    approved blockout (`fp job add --clip`): a job with no clip predates the blockout stage and a job cut from a
    blockout that was later superseded or rejected is stale, both history. On the direct track every final job."""
    finals = [jb for jb in sc["jobs"] if job_grade(jb) == "final"]
    if track(sc) == "direct":
        return finals
    return [jb for jb in finals if blockout_verdict(sc, jb) == "approved"]


def take_counts(t: dict) -> bool:
    """A take counts toward a rung only when its own grade is final (a take with no grade is from before grades:
    final). A draft take of a job later made final counts once `fp job grade final` promotes it."""
    return (t.get("grade") or "final") == "final"


def rung_met(sc: dict, rung: str) -> bool:
    jobs = ladder_jobs(sc)
    if rung in KINDS["scene"]:
        return approved_current(slot("scene", sc, rung))
    if rung == "prompt":
        return bool(jobs) and all(approved_current(slot("job", jb, "prompt")) for jb in jobs)
    if rung == "draft":
        return bool(jobs) and all(any(take_counts(t) for t in jb["takes"]) for jb in jobs)
    if rung == "final":
        return bool(jobs) and all(any(take_counts(t) and t.get("verdict") == "approved" for t in jb["takes"])
                                  for jb in jobs)
    raise ValueError(rung)


def derive_status(data) -> None:
    for sc in data["scenes"]:
        for sh in sc["shots"]:
            sh["status"] = next((k for k in ("paint", "board") if approved_current(slot("shot", sh, k))), "new")
        run = []  # the unbroken run of met rungs from beats, never the furthest rung touched
        for rung in ladder(sc):
            if not rung_met(sc, rung):
                break
            run.append(rung)
        sc["status"] = run[-1] if run else "setup"


def step(rung: str) -> str:
    """The director's name for a rung: 'step 3/7 storyboard'."""
    return f"step {STEPS[rung]}"


def step_key(text: str) -> str:
    """'step 3/7 storyboard' -> 'storyboard'."""
    return text.rsplit(" ", 1)[-1]


def scene_step(sc: dict) -> str:
    """The step the scene is on: its first unmet rung's (step 7/7 cut once every rung is met)."""
    return step(next((r for r in ladder(sc) if not rung_met(sc, r)), "finish"))


VERSION_HINT = {"stills": "stills/{sid}/vNNN", "previs": "previs/{sid}/vNNN",
                "blockout": "blockout/{sid}/guide_vNNN.mp4", "refs": "<refs folder>"}


def meet_cmd(L: Ledger, sc: dict, rung: str) -> str:
    """The command that meets an unmet scene rung: the review of its pending current version, else the add."""
    c = current(slot("scene", sc, rung))
    if c and c.get("verdict") == "pending":
        return f'fp review {L.cli} {sc["id"]} {rung} {c["v"]} approve --note "..."'
    if rung == "plan":
        return f"fp plan {L.cli} {sc['id']} add {words_hint('plan.md')}"
    if rung == "beats":
        return f"fp art {L.cli} {sc['id']} beats add {words_hint('beats.md')}"
    return f"fp art {L.cli} {sc['id']} {rung} add {VERSION_HINT[rung].format(sid=sc['id'])}"


def order_guard(L: Ledger, sc: dict | None, rung: str, what: str, words: str | None) -> str | None:
    """The order is a recommended path, not a rail (the director, 2026-12-20): registering work never refuses for
    order. When earlier rungs of the scene's ladder are unmet it prints one `note:` line naming each with the command
    that meets it, and returns `ahead of: <rungs> unmet` (with the director's --out-of-order words when given) to
    record in the version note (or the job note) and the log. None when nothing is ahead of the path."""
    if words is not None and not words.strip():
        raise refusal("Working ahead needs the words saying why; the reason is empty.")
    if sc is None or rung not in LADDER:  # shot boards and the project's story and script are not rungs
        return None
    unmet = [r for r in ladder(sc) if LADDER.index(r) < LADDER.index(rung) and not rung_met(sc, r)]
    if not unmet:
        if words is not None:
            print(f"warning: nothing before {rung} is unmet; --out-of-order not recorded", file=sys.stderr)
        return None
    print(f"note: {what} is ahead of the recommended path: "
          + "; ".join(f"{r} ({step(r)}) -> {meet_cmd(L, sc, r)}" for r in unmet), file=sys.stderr)
    if not words:
        return f"ahead of: {', '.join(unmet)} unmet"
    who = f"Claude worked ahead: \"{words.strip()}\"" if PANEL_MARK in os.environ else \
        f"the director: \"{words.strip()}\""  # a turn's words never read as the director's
    return f"ahead of: {', '.join(unmet)} unmet, {who}"


def gate_rungs(sc: dict) -> list[str]:
    """The rungs the final gate needs met: every rung of the scene's ladder before prompt, except blockout, which the
    clip checks own on the guided tracks (a newer pending blockout does not block a job cut from the approved one,
    2026-11-08)."""
    return [r for r in ladder(sc) if LADDER.index(r) < LADDER.index("prompt") and r != "blockout"]


def clip_problem(L: Ledger, sc: dict, job: dict, videos=None) -> str | None:
    """Why a final job on the full or quick track may not run on its guide clip (None: it may): the clip's own
    blockout version is approved and no newer version is, the clip is unchanged, and the runner sends it. `videos`:
    the video files a Seedance runner's job.json sends (an empty list sends none, so not the clip); None when the
    caller is not a run (final_unmet). An H3 job sends its guide through its package (send_facts), not this list."""
    bo = current(slot("scene", sc, "blockout"))
    clip = job.get("clip")
    if not clip:
        return (f"job {job['id']} has no blockout clip (history); cut a new job from blockout "
                f"{bo['v'] if bo else '<vN>'}: fp job {L.cli} {sc['id']} add <jid> --clip ...")
    if blockout_verdict(sc, job) != "approved":
        state = f"{bo['v']} {bo.get('verdict')}" if bo else "none"
        return (f"job {job['id']} was cut from blockout {clip.get('blockout')} ({blockout_verdict(sc, job)}); the "
                f"scene's current blockout is {state}; the take waits for an approved version")
    if bo and bo.get("verdict") == "approved" and clip.get("blockout") != bo["v"]:
        return (f"job {job['id']} was cut from blockout {clip.get('blockout')}, not the approved {bo['v']}; slice "
                f"{bo['v']} into a new job")
    f = abs_path(L, clip["path"])
    if not f.is_file() or facts(f)[0] != clip.get("sha1"):
        return f"the clip {clip['path']} is missing or changed since fp job add"
    if videos is None or job.get("target") == "h3":
        return None
    if not videos:
        return (f"job.json sends no video, so not the ledger's clip {clip['path']}; a final on the {track(sc)} track "
                f"runs on its clip: add it to job.json's reference_videos, or make the job a draft: "
                f"fp job {L.cli} {sc['id']} grade {job['id']} draft")
    if os.path.normcase(str(f.resolve())) not in {os.path.normcase(str(Path(v).resolve())) for v in videos}:
        return f"job.json does not send the ledger's clip {clip['path']}"
    return None


def final_unmet(L: Ledger, sc: dict, job: dict) -> list[tuple[str, str]]:
    """(rung, what meets it) for every rung check the final gate would fail on this job with no waiver: what a waiver
    must name (fp job grade final --as-is); [] when none would fail. The prompt and the files sent are not here: a
    waiver never covers them (final_judgement)."""
    out = [(r, f"{step(r)} -> {meet_cmd(L, sc, r)}") for r in gate_rungs(sc) if not rung_met(sc, r)]
    if track(sc) != "direct":
        why = clip_problem(L, sc, job)
        if why:
            out.append(("blockout", why))
    return out


def final_judgement(L: Ledger, sc: dict, job: dict, videos=None) -> dict:
    """The final gate's judgement of this job run as a final: one function behind run_gate and readiness, so the two
    cannot drift. A waiver covers only the rungs it names (`blockout` covers the clip checks). `videos`: the files a
    Seedance runner's job.json sends (None: not a run, the clip's send check is left to the runner).
    {"waiver": the job's waiver or None, "waived": the rungs it names, "rungs": [(rung, meet command)] unmet and not
    waived, "clip": why the guide clip stops the run or None, "problems": send_facts problems (never waived)}."""
    w = job.get("waiver") or None
    waived = list(w.get("unmet") or []) if w else []
    rungs = [(r, meet_cmd(L, sc, r)) for r in gate_rungs(sc) if not rung_met(sc, r) and r not in waived]
    clip = None if track(sc) == "direct" or "blockout" in waived else clip_problem(L, sc, job, videos)
    return {"waiver": w, "waived": waived, "rungs": rungs, "clip": clip,
            "problems": send_facts(L, sc, job)["problems"]}


def open_items(L: Ledger | None, sc: dict):
    """Pending verdicts in ladder order: (rung, what, command). L None: a count without the project's name."""
    p = L.cli if L is not None else "<p>"

    def pending(kind_type, obj, kind):
        c = current(slot(kind_type, obj, kind))
        if c and c.get("verdict") == "pending":
            yield (RUNG[kind], f"{oid(obj)} {kind} {c['v']}",
                   f'fp review {p} {oid(obj)} {kind} {c["v"]} approve|reject --note "..." [--t SEC]')

    for kind in ("beats", "plan", "stills", "previs", "blockout"):
        yield from pending("scene", sc, kind)
    for kind in ("board", "paint"):
        for sh in sc["shots"]:
            yield from pending("shot", sh, kind)
    yield from pending("scene", sc, "refs")
    for jb in sc["jobs"]:
        yield from pending("job", jb, "prompt")
    for jb in sc["jobs"]:
        for t in jb["takes"]:
            if t.get("verdict") == "pending":
                yield ("take", f"{jb['id']} take {t['n']}",
                       f'fp take {p} {jb["id"]} {t["n"]} approve|reject --note "..." [--t SEC]')


WORLD_SONG = "the world's song"  # what an open verdict on it is called: it belongs to no film


def project_open(L: Ledger, films: list[dict] | None = None):
    """Pending verdicts on the films' story and script, then the world's song: (kind, scope, what, command). films:
    those to cover (default every film; the song is the world's and always covered)."""
    data = L.data
    owners = [(f, film_scope(data, f)) for f in (films_in_order(data) if films is None else films)]
    for owner, scope in [*owners, (data, PROJECT)]:
        for kind in (FILM_KINDS if owner is not data else ("song",)):
            c = current(slot("film" if owner is not data else PROJECT, owner, kind))
            if c and c.get("verdict") == "pending":
                yield (kind, scope, f"{f'{scope} {kind}' if owner is not data else WORLD_SONG} {c['v']}",
                       f'fp review {L.cli} {scope} {kind} {c["v"]} approve|reject --note "..."')


def next_step(L: Ledger, film: dict | None = None) -> str:
    """next_work as a line: 'NEXT: step N/7 <the step> | <scene> <rung>: <what to do>'."""
    rung, what = next_work(L, film)
    return f"NEXT: {step(rung)} | {what}" if rung else f"NEXT: {what}"


def film_step(L: Ledger, film: dict) -> str:
    """The film's step: the step of its next work, so the film line and the next line cannot differ (cut once the film
    is done)."""
    return step(next_work(L, film)[0] or "finish")


def next_work(L: Ledger, film: dict | None = None) -> tuple[str | None, str]:
    """(rung, '<scene> <rung>: <what to do>') for the world (film None: films in order, pending verdicts first
    everywhere) or one film, where the world's song is left out (it is no film's work); the rung is None once
    everything is done."""
    p, data = L.cli, L.data
    films = [film] if film else films_in_order(data)
    strays = [] if film else orphan_scenes(data)
    scenes = [sc for f in films for sc in film_scenes(data, f)] + strays
    for kind, _scope, what, cmd in project_open(L, films):  # pending verdicts come before new work, the films' first
        if film is None or kind != "song":
            return kind, f"{what.rsplit(' ', 1)[0]}: director review of {what} -> {cmd}"
    for sc in scenes:
        for rung, what, cmd in open_items(L, sc):
            return rung, f"{sc['id']} {rung}: director review of {what} -> {cmd}"
    if not films and not strays:
        return "story", f"(no film): fp film {p} add --title T"
    for f in films:
        said = _film_next(L, f)
        if said:
            return said
    for sc in strays:
        said = _scene_next(L, sc)
        if said:
            return said
    return None, "done: every scene is final and the finish gate passed"


def _film_next(L: Ledger, film: dict) -> tuple[str, str] | None:
    """The film's next new work: its story and script while no scene has approved beats, a first scene, the scenes'
    rungs, then its finish gate. None: the film is done."""
    p, data = L.cli, L.data
    scope, flag = film_scope(data, film), film_flag(data, film)
    scenes = film_scenes(data, film)
    if not any(rung_met(sc, "beats") for sc in scenes):  # a film starts from its story and script
        for kind, what in (("story", "the story in prose"), ("script", "the script, scene by scene")):
            if not slot("film", film, kind)["versions"]:
                return (kind, f"{scope} {kind}: write {what} (markdown), then "
                              f"fp art {p} {scope} {kind} add {words_hint(kind + '.md')}")
    if not scenes:
        return ("beats", f'(no scenes) beats: fp scene {p} add s01 --name "..."{flag} then '
                         f"/cinematic-director stage 1 and fp art {p} s01 beats add {words_hint('beats.md')}")
    for sc in scenes:
        said = _scene_next(L, sc)
        if said:
            return said
    if (film.get("finish") or {}).get("state") != "passed":
        where = "(all scenes)" if not flag else f"(film {film['id']}, all scenes)"
        return ("finish", f"{where} finish: assemble and polish the approved takes, then "
                          f"fp gate {p} finish pass{flag} --evidence <path>")
    return None


def _scene_next(L: Ledger, sc: dict) -> tuple[str, str] | None:
    """The scene's first unmet rung and what meets it; None once every rung is met."""
    p = L.cli
    sid = sc["id"]
    jobs = ladder_jobs(sc)

    def say(rung, rest):
        return rung, f"{sid} {rung}{rest}"

    if not rung_met(sc, "beats"):
        return say("beats", f": /cinematic-director stage 1 (purpose card + beats), beats_check.py --beats-only, "
                            f"then fp art {p} {sid} beats add {words_hint('beats.md')}")
    if not rung_met(sc, "plan"):
        return say("plan", f": /cinematic-director stage 2 (shot table, floor plan, runtime, Track), "
                           f"beats_check.py, then fp plan {p} {sid} add {words_hint('plan.md')}")
    if "stills" in ladder(sc) and not rung_met(sc, "stills"):
        return say("stills", f": shot stills and the location look rendered with Krea 2 from the plan "
                              f"(render_recipes.py --out stills/{sid}/vNNN), one note at a time with the director, "
                              f"then fp art {p} {sid} stills add stills/{sid}/vNNN")
    if "previs" in ladder(sc) and not rung_met(sc, "previs"):
        return say("previs", f" (track full): /blender-previs from the approved stills then fp art {p} {sid} "
                              f"previs add <previs/{sid}/vNNN>; the director judges the contact sheet and "
                              f"animatic, notes with --t")
    if "blockout" in ladder(sc) and not rung_met(sc, "blockout"):
        return say("blockout", f" (track {track(sc)}): /blender-blockout then fp art {p} {sid} blockout add "
                                f"<blockout/{sid}/guide_vNNN.mp4>; the director watches the labelled copy with "
                                f"the hand-off sheet")
    if not rung_met(sc, "refs"):
        return say("refs", f": character figures (one per image, white background, cast shadow) and one "
                           f"location plate per shot camera (krea/krea2_blockout_plate.json), voices, then "
                           f"fp art {p} {sid} refs add <refs folder>")
    if not rung_met(sc, "prompt"):
        drafts = [jb["id"] for jb in sc["jobs"] if job_grade(jb) == "draft"]
        tail = (f"; drafts off the ladder: {', '.join(drafts)} (one becomes final with fp job {p} {sid} grade "
                f"<jid> final)" if drafts else "")
        if not jobs and track(sc) == "direct":
            return say("prompt", f" (track direct): fp job {p} {sid} add <jid> --shots ... --duration S "
                                 f"--target seedance|h3 --grade final, then the target's prompt skill and "
                                 f"fp art {p} <jid> prompt add {words_hint('prompt.txt')}{tail}")
        if not jobs:
            cur = current(slot("scene", sc, "blockout"))["v"]
            stale = [f"{jb['id']} (blockout {jb['clip'].get('blockout')} {blockout_verdict(sc, jb)})"
                     for jb in sc["jobs"] if jb.get("clip") and job_grade(jb) == "final"]
            return say("prompt", f": slice blockout {cur} (slice_jobs.py, 10-15 s clips; --out jobs/<jid> for "
                                 f"one clip, jobs/_slices_{sid}_vNNN for several, each then its own jobs/<jid>/) "
                                 f"then fp job {p} {sid} add <jid> --clip <clip.mp4> --shots ... --route ... "
                                 f"--duration S --grade final" + (
                                     f"; jobs cut from older blockouts are history: {', '.join(stale)}"
                                     if stale else "") + tail)
        missing = [jb["id"] for jb in jobs if not approved_current(slot("job", jb, "prompt"))]
        return say("prompt", f": /seedance-prompt-writing from the hand-off sheet, prompt_lint.py, then "
                              f"fp art {p} {missing[0]} prompt add {words_hint('prompt.txt')}")
    if not rung_met(sc, "draft"):
        jid = next(jb["id"] for jb in jobs if not any(take_counts(t) for t in jb["takes"]))
        return say("draft", f": dry-run {jid} for the price line, run it on the user's go-word; the runner "
                            f"registers the take (by hand: fp take {p} {jid} add <take.mp4> --usd X "
                            f"--request-id ID)")
    if not rung_met(sc, "final"):
        jid = next(jb["id"] for jb in jobs
                   if not any(take_counts(t) and t.get("verdict") == "approved" for t in jb["takes"]))
        return say("final", f": every take of {jid} is rejected; apply the fix-ladder rung from the last "
                            f"rejection, then run it again on the user's go-word (the runner registers the take)")
    return None


# --------------------------------------------------------------------------- status text
def spend(data) -> tuple[float, float, int]:
    takes_usd, unpriced = 0.0, 0
    for sc in data["scenes"]:
        for jb in sc["jobs"]:
            for t in jb["takes"]:
                if t.get("usd") is None:
                    unpriced += 1
                else:
                    takes_usd += float(t["usd"])
    return takes_usd, sum(float(c.get("usd") or 0) for c in data["costs"]), unpriced


def over_by(spent: float, limit: float | None) -> float | None:
    """Dollars past a budget or a cap, or None: within it, on it, or none set. The one comparison behind every "over" that
    is shown: both sides to the cent first, so a sum of floats never puts a film a hair past its budget."""
    past = 0 if limit is None else round(round(spent, 2) - round(limit, 2), 2)
    return past if past > 0 else None


@lru_cache(maxsize=1)
def take_log():
    """takes.py, loaded at need: it imports this file."""
    return sibling("takes")


def off_ledger(L: "Ledger") -> list[dict]:
    """Takes paid for that the ledger does not hold: [{job, take, film (None: not known), state, usd (None: no price on
    record), estimated}]. state: log (an entry of takes/log.jsonl whose job and number no ledger take has, as the cap
    check counts it), sent (a paid request whose result was not fetched), here (its video arrived, not registered). A
    request another world sent is that world's money. A file that does not read is left out."""
    if L.outside is None:
        takes = take_log()
        try:
            entries = takes.logged(takes.merged(takes.read_log(L.dir)))
        except (takes.UserError, OSError, ValueError, AttributeError, TypeError):
            entries = []
        try:
            away = requests_elsewhere(L.dir)
        except (OSError, ValueError):
            away = {}
        asked = []
        for f in sorted(L.dir.glob("jobs/*/take_*.json")):
            n = re.fullmatch(r"take_(\d+)", f.stem)
            try:
                rec = json.loads(f.read_text(encoding="utf-8")) if n else None
            except (OSError, ValueError):
                continue
            rid = rec.get("prediction_id") if isinstance(rec, dict) else None
            if not isinstance(rid, str) or not rid:
                continue
            mp4 = f.with_suffix(".mp4")
            here = mp4.is_file()
            if here or rid not in away:
                asked.append((f.parent.name, int(n[1]), rid, here, rec.get("price_estimate_usd"),
                              {os.path.normcase(str(p.resolve())) for p in (f, mp4)}))
        L.outside = (entries, asked)
    entries, asked = L.outside

    def dollars(x) -> float | None:
        return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x <= 1e6 else None

    film, held, rids, paths = {}, set(), set(), set()
    for sc in L.data["scenes"]:
        for jb in sc["jobs"]:
            film[jb["id"]] = sc.get("film")
            for t in jb["takes"]:
                held.add((jb["id"], t.get("n")))
                rids.add(t.get("request_id"))
                if isinstance(t.get("path"), str):
                    paths.add(os.path.normcase(str(abs_path(L, t["path"]).resolve())))
    rows = {(job, n): {"state": "here" if here else "sent", "usd": dollars(usd), "estimated": True}
            for job, n, rid, here, usd, files in asked if rid not in rids and not files & paths}
    for e in entries:
        key = (e.get("job"), e.get("take"))
        if key not in held and rows.get(key, {}).get("state") != "sent":  # one take, one line
            rows[key] = {"state": "log", "usd": dollars(e.get("usd")), "estimated": bool(e.get("usd_est"))}
    return [{"job": job, "take": n, "film": film.get(job), **r} for (job, n), r in rows.items()]


def world_spend(L: "Ledger") -> dict:
    """The world's money to the cent: {takes, costs (spend()), outside (off_ledger), total, unpriced}."""
    t_usd, c_usd, unpriced = spend(L.data)
    return money_sum(t_usd, c_usd, unpriced, off_ledger(L))


def money_sum(t_usd: float, c_usd: float, unpriced: int, outside: list[dict]) -> dict:
    o_usd = sum(r["usd"] or 0 for r in outside)
    return {"takes": round(t_usd, 2), "costs": round(c_usd, 2), "outside": round(o_usd, 2),
            "total": round(t_usd + c_usd + o_usd, 2), "unpriced": unpriced + sum(1 for r in outside if r["usd"] is None)}


def spend_parts(s: dict) -> str:
    return (f"takes {money(s['takes'])} + other costs {money(s['costs'])}"
            + (f" + takes not in the ledger {money(s['outside'])}" if s["outside"] else ""))


def format_line(data) -> str:
    f, r = data.get("format") or {}, data.get("route") or {}
    bits = [f.get("aspect"), f.get("fps") and f"{f['fps']} fps",
            f.get("target_length_s") and f"{num(f['target_length_s'])} s",
            f.get("bpm") and f"{num(f['bpm'])} bpm", f.get("meter"), f.get("bar_s") and f"bar {num(f['bar_s'])} s"]
    return (f"format {', '.join(str(b) for b in bits if b)} | route video {r.get('video')} via {r.get('platform')}, "
            f"stills {r.get('stills')}, previs {r.get('previs')}")


def vcell(sl: dict) -> str:
    c = current(sl)
    return f"{c['v']} {c.get('verdict')}" if c else "-"


def vnext(sl: dict) -> str:
    """The next version's number where the list alone would mislead, since a removed number is not given again."""
    return f" (next is v{next_vnum(sl)})" if next_vnum(sl) != next_vnum({"versions": sl["versions"]}) else ""


def vline(sl: dict) -> str:
    return vcell(sl) + vnext(sl)


def take_summary(jb: dict) -> str:
    return ", ".join(f"#{t['n']} {t.get('verdict')} {money(t.get('usd'))}" for t in jb["takes"])


def slot_counts(sl: dict) -> str:
    n = Counter(x.get("verdict") for x in sl["versions"])
    rest = "".join(f", {k} {n[k]}" for k in ("rejected", "superseded", "retired") if n[k])
    return (f"current {vcell(sl):<12} versions {len(sl['versions'])}: "
            f"approved {n['approved']}, pending {n['pending']}{rest}")


def clip_cell(sc: dict, jb: dict) -> str:
    c, verdict = jb.get("clip"), blockout_verdict(sc, jb)
    if not c:
        return "history: no blockout clip"
    where = f"clip {Path(c['path']).name} (blockout {c.get('blockout')})"
    return where if verdict in ("approved", "pending") else f"history: {where} is {verdict}"


def project_line(data) -> str:
    """'project: story v1 approved | script - | song - | library 3 | learnings 1 open, 2 kept, 0 dropped'; the story
    and script are the only film's (with several films each film's line carries its own)."""
    n = Counter(x.get("state") for x in data.get("learnings") or [])
    films = data.get("films") or []
    own = (f"story {vline(slot('film', films[0], 'story'))} | script {vline(slot('film', films[0], 'script'))} | "
           if len(films) == 1 else "")
    return (f"project: {own}song {vline(slot(PROJECT, data, 'song'))} | "
            f"library {len(data.get('library') or [])} | learnings {n['open']} open, {n['kept']} kept, "
            f"{n['dropped']} dropped")


def film_line(L: Ledger, film: dict) -> str:
    """'film f01 "Title"  [step 3/7 storyboard | 2 scene(s), 12 s planned of 36 s | story v1 approved | script - |
    finish -]'."""
    f = film_facts(L, film["id"])
    target = f" of {num(f['target_length_s'])} s" if f["target_length_s"] else ""
    return (f"film {film['id']} \"{film.get('title')}\"  [{f['step']} | {len(f['scenes'])} scene(s), "
            f"{num(round(f['planned_s'], 3))} s planned{target} | story {vline(slot('film', film, 'story'))} | "
            f"script {vline(slot('film', film, 'script'))} | finish {(film.get('finish') or {}).get('state') or '-'}"
            f" | spend {money(f['spend']['total'])}"
            + (f" of {money(f['budget_usd'])} budget" if f["budget_usd"] is not None else "")
            + f" | waiting {f['waiting']}]")


def status_lines(L: Ledger, with_next: bool = True, film: dict | None = None) -> list[str]:
    """The world's status grouped by film (film None), or one film's."""
    data = L.data
    spent = world_spend(L)
    unpriced = spent["unpriced"]
    out = [f"{data.get('title')} [{data.get('project')}]  updated {data.get('updated')}",
           format_line(data),
           f"spend {money(spent['total'])} to date = {spend_parts(spent)} "
           f"(take usd is spend; cost entries are extra items, summed once)"
           + (f"; {unpriced} take(s) unpriced" if unpriced else "")]
    bible = data["bible"]
    out.append(f"bible: cast {', '.join(bible.get('cast') or {}) or '-'} | "
               f"locations {', '.join(bible.get('locations') or {}) or '-'}")
    states = asset_counts(data)
    out.append("assets: " + " | ".join(f"{what} " + (", ".join(f"{n[s]} {s}" for s in ASSET_STATES if n[s]) or "0")
                                       for what, n in states.items()))
    out.append(project_line(data))
    gates = [f"{k} {g.get('state')}" for k, g in data["gates"].items()]
    gates += [f"finish{'' if len(data.get('films') or []) == 1 else ' ' + f['id']} {f['finish'].get('state')}"
              for f in films_in_order(data) if isinstance(f.get("finish"), dict)]
    if gates:
        out.append("gates: " + ", ".join(gates))
    noted = [f"{who} {len(text)} characters" for who, text in
             [("world", background_of(data))] + [(f["id"], background_of(f)) for f in ([film] if film else films_in_order(data))]
             if text]
    if noted:
        out.append(f"background: {', '.join(noted)} -> fp background {L.cli} [--film F]")
    groups = [(f, film_scenes(data, f)) for f in ([film] if film else films_in_order(data))]
    if not film and orphan_scenes(data):
        groups.append((None, orphan_scenes(data)))
    for owner, scenes in groups:
        out.append(film_line(L, owner) if owner else "(scenes in no film)")
        out += _scene_status(L, scenes)
    if with_next:
        out.append(next_step(L, film))
    return out


def _scene_status(L: Ledger, scenes: list[dict]) -> list[str]:
    data, out = L.data, []
    for sc in scenes:
        tr = sc.get("track") or "unset (full by default)"
        out.append(f"{sc['id']} {sc.get('name', '')}  [{scene_step(sc)} | status {sc.get('status', 'setup')} | "
                   f"track {tr}]")
        for kind in KINDS["scene"]:
            sl = slot("scene", sc, kind)
            if not sl["versions"]:
                out.append(f"  {kind:<8} -{vnext(sl)}" + ("" if kind in ladder(sc) else "  (skipped: quick track)"
                                                 if track(sc) == "quick" else "  (optional on the direct track)"))
                continue
            out.append(f"  {kind:<8} {slot_counts(sl)}{vnext(sl)}")
            if ref_line(current(sl)):
                out.append(f"  {'':<8} {sl['current']} {ref_line(current(sl))}")
        for kind in LEGACY["scene"]:
            sl = (sc.get("artifacts") or {}).get(kind)
            if sl and sl.get("versions"):
                out.append(f"  History: {kind} (retired rung, off the ladder) {slot_counts(sl)}")
        shots = sc["shots"]
        parts = []
        for kind, label in (("board", "boards"), ("paint", "paint")):
            sls = [slot("shot", sh, kind) for sh in shots]
            parts.append(f"{label} {sum(1 for s in sls if s['versions'])}/{len(shots)} "
                         f"approved {sum(1 for s in sls if approved_current(s))} "
                         f"pending {sum(1 for s in sls if (current(s) or {}).get('verdict') == 'pending')}")
        out.append(f"  shots    {len(shots)}: " + " | ".join(parts) if shots else "  shots    0")
        sound = Counter(x.get("kind") for x in sc.get("audio") or [])
        if sound:
            out.append("  audio: " + ", ".join(f"{sound[k]} {k}" for k in AUDIO_KINDS if sound[k]))
        mo = motion(sc)
        out.append(f"  motion   {mo['mode']}" + (f": {mo['note']}" if mo["note"] else ""))
        n_lines, n_cur = line_counts(data, sc)
        if n_lines:
            out.append(f"  lines    {n_lines} ({n_cur} with a current sound)")
        for jb in sc["jobs"]:
            if job_grade(jb) == "draft":
                continue
            w = jb.get("waiver")
            out.append(f"  job {jb['id']} [{','.join(jb.get('shots', []))}] {jb.get('route')} "
                       f"{num(jb.get('duration_s') or 0)} s  "
                       + ("direct (no guide clip)" if track(sc) == "direct" else clip_cell(sc, jb))
                       + f"  prompt {vline(slot('job', jb, 'prompt'))}  "
                       f"takes {len(jb['takes'])}" + (f": {take_summary(jb)}" if jb["takes"] else "")
                       + (f"  waiver {w.get('date')} (unmet: {', '.join(w.get('unmet') or []) or 'none'})"
                          if w else ""))
        for jb in sc["jobs"]:
            if job_grade(jb) == "draft":
                out.append(f"  draft {jb['id']} [{','.join(jb.get('shots', []))}] target {jb.get('target') or '-'} "
                           f"{jb.get('route')} {num(jb.get('duration_s') or 0)} s  refs {len(jb.get('refs') or [])}  "
                           f"prompt {vline(slot('job', jb, 'prompt'))}  takes {len(jb['takes'])}"
                           + (f": {take_summary(jb)}" if jb["takes"] else "") + "  (off the ladder)")
        for jb in sc["jobs"]:
            out += [f"  notice: {x}" for x in same_failure_notices_job(jb)]
        if not sc["jobs"]:
            out.append("  jobs     -")
    return out


# --------------------------------------------------------------------------- films, assets, locks, readiness (v5)
def film_facts(L: Ledger, fid: str) -> dict:
    """What a film adds up to: its scenes in order, planned seconds (the sum of scene_planned_s), spend (takes of its
    jobs + costs naming its jobs + its jobs' takes the ledger does not hold), over (dollars past its budget), verdicts waiting on the director, its step."""
    data = L.data
    film = find_film(data, fid)
    scenes = film_scenes(data, film)
    jids = {jb["id"] for sc in scenes for jb in sc["jobs"]}
    takes = [t for sc in scenes for jb in sc["jobs"] for t in jb["takes"]]
    t_usd = sum(float(t["usd"]) for t in takes if t.get("usd") is not None)
    c_usd = sum(float(c.get("usd") or 0) for c in data["costs"] if c.get("job") in jids)
    spent = money_sum(t_usd, c_usd, sum(1 for t in takes if t.get("usd") is None),
                      [r for r in off_ledger(L) if r["film"] == film["id"]])
    waiting = sum(1 for k in FILM_KINDS if (current(slot("film", film, k)) or {}).get("verdict") == "pending")
    waiting += sum(1 for sc in scenes for _ in open_items(None, sc))
    st = film_step(L, film)
    return {"id": film["id"], "title": film.get("title"), "about": film.get("about") or "", "order": film.get("order"),
            "background_characters": len(background_of(film)), "forked_from": forks.parent(data, film),
            "target_length_s": film_target(data, film), "budget_usd": film.get("budget_usd"),
            "over": over_by(spent["total"], film.get("budget_usd")), "scenes": [sc["id"] for sc in scenes],
            "planned_s": num(round(sum(scene_planned_s(L, sc) or 0 for sc in scenes), 3)),
            "spend": spent,
            "waiting": waiting, "step": st, "step_key": step_key(st), "finish": film.get("finish")}


def film_budget(L: Ledger, jid: str, adding: float | None) -> dict | None:
    """A job's film against its budget with `adding` dollars more: {film, title, usd (None: no budget set), spent, after,
    over: dollars past the budget or None, unpriced}. None: the job's scene is in no film. It informs, it never refuses:
    the job's cap in the take log is what stops a take."""
    fid = next((sc.get("film") for sc in L.data["scenes"] for jb in sc["jobs"] if jb["id"] == jid), None)
    if not fid:
        return None
    f = film_facts(L, fid)
    usd, spent = f["budget_usd"], f["spend"]["total"]
    after = round(spent + (adding or 0), 2)
    return {"film": fid, "title": f["title"], "usd": usd, "spent": spent, "after": after, "over": over_by(after, usd),
            "unpriced": f["spend"]["unpriced"]}


def spend_facts(L: Ledger) -> dict:
    """The world's money, every dollar in one place: {total, takes, costs, outside_usd, unpriced, films: [film_facts' id,
    title, budget_usd, over, spend + jobs + outside], loose: [jobs of scenes in no film], other: [cost entries that name no
    film's job], outside: [off_ledger's of no known film]}. A job: {id, scene, takes, unpriced, usd, logged_usd (its takes
    only the take log holds), costs: [its cost entries]}. total is the films' totals + loose + other + outside."""
    data = L.data
    whole, off = world_spend(L), off_ledger(L)

    def jobs(scenes: list[dict]) -> list[dict]:
        return [{"id": jb["id"], "scene": sc["id"], "takes": len(jb["takes"]),
                 "unpriced": sum(1 for t in jb["takes"] if t.get("usd") is None),
                 "usd": round(sum(float(t["usd"]) for t in jb["takes"] if t.get("usd") is not None), 2),
                 "logged_usd": round(sum(r["usd"] or 0 for r in off if r["job"] == jb["id"] and r["state"] == "log"), 2),
                 "costs": [c for c in data["costs"] if c.get("job") == jb["id"]]}
                for sc in scenes for jb in sc["jobs"]]

    films = [{**{k: f[k] for k in ("id", "title", "budget_usd", "over", "spend")},
              "jobs": jobs(film_scenes(data, find_film(data, f["id"]))), "outside": [r for r in off if r["film"] == f["id"]]}
             for f in (film_facts(L, x["id"]) for x in films_in_order(data))]
    loose = jobs(orphan_scenes(data))
    named = {jb["id"] for group in (*(f["jobs"] for f in films), loose) for jb in group}
    known = {f["id"] for f in films}
    return {"total": whole["total"], "takes": whole["takes"], "costs": whole["costs"], "outside_usd": whole["outside"],
            "unpriced": whole["unpriced"], "films": films, "loose": loose,
            "outside": [r for r in off if r["film"] not in known], "other": [c for c in data["costs"] if c.get("job") not in named]}


def film_target(data, film: dict) -> float | None:
    """The film's target length: its own, else the format's."""
    return film.get("target_length_s") or (data.get("format") or {}).get("target_length_s")


def state_of(entry: dict | None) -> str | None:
    """An asset's state (absent reads as draft); None when there is no entry."""
    return None if entry is None else (entry.get("state") or "draft")


def asset_counts(data) -> dict:
    """{"cast"|"places"|"locks"|"library": Counter of states}."""
    bible = data["bible"]
    return {what: Counter(state_of(x) for x in items) for what, items in (
        ("cast", (bible.get("cast") or {}).values()), ("places", (bible.get("locations") or {}).values()),
        ("locks", data.get("locks") or []), ("library", library_of(data)))}


def same_failures(job: dict) -> list[str]:
    """The symptoms two or more rejected takes of the job share since its most recent approved take (an approval,
    later superseded or not, clears the count), in table order."""
    takes = job["takes"]
    last = max((i for i, t in enumerate(takes) if t.get("verdict") in ("approved", "superseded")), default=-1)
    n = Counter(k for t in takes[last + 1:] if t.get("verdict") == "rejected"
                for k in dict.fromkeys(t.get("symptoms") or []))
    return [k for k in SYMPTOMS if n[k] >= 2]


def same_failure_notices_job(job: dict) -> list[str]:
    return [f"Same failure twice on {job['id']} ({SYMPTOMS[k]['label']}): change one thing before another take, or "
            f"step up one rung." for k in same_failures(job)]


def same_failure_notices(data, film: dict | None = None) -> list[str]:
    scenes = film_scenes(data, film) if film else scenes_in_order(data)
    return [x for sc in scenes for jb in sc["jobs"] for x in same_failure_notices_job(jb)]


def job_scene(data, job: dict) -> dict:
    return next(sc for c, o, sc in id_owners(data, job["id"]) if c == "job" and o is job)


def job_cast_places(data, job: dict) -> tuple[list[str], list[str]]:
    """The cast names and places of the job's shots, in shot order, each once."""
    sc = job_scene(data, job)
    shots = [sh for sh in sc["shots"] if sh["id"] in (job.get("shots") or [])]
    return (list(dict.fromkeys(n for sh in shots for n in sh.get("cast") or [])),
            list(dict.fromkeys(sh["location"] for sh in shots if sh.get("location"))))


def prompt_text(L: Ledger, job: dict) -> tuple[str | None, str | None]:
    """(the job's current prompt text, its version); (None, v or None) when there is none or it cannot be read."""
    cur = current(slot("job", job, "prompt"))
    if cur is None:
        return None, None
    try:
        return abs_path(L, cur["path"]).read_text(encoding="utf-8", errors="replace"), cur["v"]
    except OSError:
        return None, cur["v"]


def locks_for_job(L: Ledger, job: dict) -> list[dict]:
    """The locks that apply to a job: those owned by a cast member or place of its shots, plus the world's ownerless
    lens locks; `present`: whether the current prompt holds the lock's words (whitespace collapsed, case kept), None
    with no readable prompt."""
    cast, places = job_cast_places(L.data, job)
    text, _ = prompt_text(L, job)
    flat = " ".join(text.split()) if text is not None else None
    out = []
    for k in L.data.get("locks") or []:
        owner = k.get("owner")
        if (owner and (owner in cast or owner in places)) or (not owner and k.get("kind") == "lens"):
            out.append({"id": k["id"], "kind": k.get("kind"), "owner": owner, "title": k.get("title") or "",
                        "state": state_of(k),
                        "present": None if flat is None else " ".join((k.get("text") or "").split()) in flat})
    return out


def lock_notices(L: Ledger, job: dict) -> list[str]:
    """A locked lock whose words are not in the job's prompt: a notice, never a gate."""
    _, v = prompt_text(L, job)
    return [f"Lock {x['id']} ({x['kind']}" + (f" of {x['owner']}" if x["owner"] else "") + f") is locked and its words "
            f"are not in job {job['id']}'s prompt {v}." for x in locks_for_job(L, job)
            if x["state"] == "locked" and x["present"] is False]


def real_notices(data, job: dict) -> list[str]:
    """A design of the job's shots or references that is from a real game or world and has no source picture: a notice,
    never a gate."""
    return real_designs.missing(data, *job_cast_places(data, job), [r.get("ref") for r in job.get("refs") or []])


def take_route(data, job: dict, take: dict) -> list[dict]:
    """For each symptom of a take: its step and where it points: the cast member, place or lock of the job's shots
    when one can be named, else the table's words."""
    cast, places = job_cast_places(data, job)
    sc = job_scene(data, job)
    locks = data.get("locks") or []

    def lk(kind, owners=None):
        return [k["id"] for k in locks if k.get("kind") == kind
                and (k.get("owner") in owners if owners is not None else not k.get("owner"))]

    cur = current(slot("job", job, "prompt"))
    prompt = f"job {job['id']}'s prompt" + (f" {cur['v']}" if cur else "")
    shots = ", ".join(job.get("shots") or [])
    bo = current(slot("scene", sc, "blockout")) if sc and track(sc) != "direct" else None
    blockout = (f"{sc['id']}'s blockout " + (bo["v"] if bo else "(no version yet)")) if sc and track(sc) != "direct" \
        else None
    out = []
    for key in take.get("symptoms") or []:
        s = SYMPTOMS.get(key) or SYMPTOMS["other"]
        items, where = [], None
        if key == "identity" and cast:
            items = [f"cast:{n}" for n in cast] + lk("behaviour", cast)
            where = f"the sheet of {', '.join(cast)}" + (f"; behaviour lock {', '.join(lk('behaviour', cast))}"
                                                        if lk("behaviour", cast) else "")
        elif key == "place" and places:
            items = [f"location:{n}" for n in places] + lk("light", places)
            where = f"the plate of {', '.join(places)}" + (f"; light lock {', '.join(lk('light', places))}"
                                                          if lk("light", places) else "")
        elif key == "look" and (lk("light", places) or lk("lens")):
            items = lk("light", places) + lk("lens")
            where = "light lock " + ", ".join(lk("light", places)) if lk("light", places) else ""
            where = "; ".join(x for x in (where, "lens lock " + ", ".join(lk("lens")) if lk("lens") else "") if x)
        elif key == "voice" and lk("voice", cast):
            items = lk("voice", cast)
            where = f"voice lock {', '.join(items)}, then the lines against the seconds of {shots}"
        elif key in ("staging", "camera", "missing"):
            what = {"staging": "position, scale and facing", "camera": "its camera",
                    "missing": "every event the audience must see"}[key]
            if blockout:
                items, where = [f"rung:{sc['id']}/blockout"], f"{blockout}: {what}"
            else:
                items = [f"job:{job['id']}"]
                where = f"{prompt}: " + {"staging": "the measured positions", "camera": "the camera line",
                                          "missing": "the beat line"}[key]
        elif key == "pacing" and sc:
            items, where = [f"rung:{sc['id']}/plan", f"rung:{sc['id']}/beats"], \
                f"{sc['id']}'s plan or beats, then the pre-vis"
        elif key in ("acting", "artefact"):
            items, where = [f"job:{job['id']}"], f"{prompt}: {s['first'][0].lower()}{s['first'][1:]}"
        elif key == "sound" and sc.get("audio"):
            items, where = [f"timeline:{sc['id']}"], f"the sound laid under {sc['id']}"
        out.append({"key": key, "label": s["label"], "step": s["step"], "first": s["first"],
                    "where": where or s["first"], "points_at": items})
    return out


NEED_STEP = {"stills": 2, "cast": 3, "place": 3, "look": 3, "voice": 3, "line": 3, "guide": 3, "wanted": 3,
             "motion": 4, "prompt": 4}  # the need's step (index in STEP_NAMES), for `earliest`


def _need(key, kind, label, exists, state=None, own_job=None, note="", optional=False) -> dict:
    """One need of a shot. `optional`: a lock (the method's optional part): never missing, never the earliest."""
    return {"key": key, "kind": kind, "label": label, "exists": bool(exists), "state": state, "own_job": own_job,
            "note": note, "optional": optional}


def shot_job(sc: dict, shot_id: str) -> dict | None:
    """The job holding a shot: one on the ladder, else the latest final, else the latest draft."""
    holding = [jb for jb in sc["jobs"] if shot_id in (jb.get("shots") or [])]
    if not holding:
        return None
    live = {jb["id"] for jb in ladder_jobs(sc)}
    return (next((jb for jb in holding if jb["id"] in live), None)
            or next((jb for jb in reversed(holding) if job_grade(jb) == "final"), None) or holding[-1])


def line_shot(sc: dict, ln: dict) -> str | None:
    """The shot whose seconds hold a spoken line's time (the first on a shared edge); None with no time or no shot."""
    t = ln.get("at_s")
    if t is None:
        return None
    return next((sh["id"] for sh in sc["shots"] if isinstance(sh.get("range_s"), list) and len(sh["range_s"]) == 2
                 and float(sh["range_s"][0]) <= float(t) <= float(sh["range_s"][1])), None)


def readiness(L: Ledger, film: str | None = None, scene: str | None = None, job: str | None = None) -> dict:
    """What each shot needs, what exists, its state, what is its own job (a read: writes nothing, blocks nothing).
    {"films": [{"id", "title", "counts", "scenes": [{"id", "name", "track", "counts", "needs", "shots": [...]}]}]};
    per shot its needs in story order, its job, draft and final readiness, the earliest missing need, cautions.
    A lock need is optional: one that does not exist is listed last as none yet and never counts as missing."""
    data = L.data
    only = None
    if film is not None:  # an unknown film is refused first, with the films listed
        find_film(data, film)
    if job is not None:
        kind_type, jb0, sc0 = resolve_scope(data, job)
        if kind_type != "job":
            raise refusal(f"{job} is a {kind_type}, not a job.")
        scene, only = sc0["id"], set(jb0.get("shots") or [])
    if scene is not None:
        sc0 = find_scene(data, scene)
        groups = [(next((f for f in data.get("films") or [] if f["id"] == sc0.get("film")), None), [sc0])]
        if film is not None and (groups[0][0] or {}).get("id") != film:
            raise refusal(f"Scene {scene} is not in film {film}.")
    else:
        groups = [(f, film_scenes(data, f)) for f in ([find_film(data, film)] if film else films_in_order(data))]
        if film is None and orphan_scenes(data):
            groups.append((None, orphan_scenes(data)))
    cast_book, places = data["bible"].get("cast") or {}, data["bible"].get("locations") or {}
    locks = data.get("locks") or []
    rank = {"locked": 0, "tested": 1, "draft": 2}

    def lock_need(key, kind, label, lkind, owner, own_job=None):
        hits = sorted((k for k in locks if k.get("kind") == lkind and (k.get("owner") or None) == owner),
                      key=lambda k: rank.get(state_of(k), 3))
        k = hits[0] if hits else None
        return _need(key, kind, label, k, state_of(k), own_job, f"lock {k['id']}" if k else "none yet", optional=True)

    def voice_needs(sc, ln):
        v, who = line_voice(data, ln), ln.get("who")
        sound = any(sound_is_current(data, ln, x) for x in line_sounds(sc, ln["id"]))
        return [_need(f"voice:{who}", "voice", f"{who}'s voice", v, None, None, v or "no voice"),
                _need(f"line:{sc['id']}/{ln['id']}", "line", f"{who}: {ln['text'][:50]}", sound, None, None,
                      "a current sound" if sound else "no sound made from this text and voice")]

    out_films = []
    for f, scenes in groups:
        f_counts = Counter()
        out_scenes = []
        for sc in scenes:
            tr, sid = track(sc), sc["id"]
            lines = sc.get("lines") or []
            by_shot: dict[str, list[dict]] = {}
            scene_needs = []
            for ln in lines:
                hit = line_shot(sc, ln)
                if hit is None:
                    scene_needs += voice_needs(sc, ln)
                else:
                    by_shot.setdefault(hit, []).append(ln)
            shots_out = []
            for sh in sc["shots"]:
                if only is not None and sh["id"] not in only:
                    continue
                needs = []
                speakers = {ln.get("who") for ln in by_shot.get(sh["id"], [])}
                for n in sh.get("cast") or []:
                    e = cast_book.get(n)
                    note = ("not in the cast" if e is None else "no sheet" if not e.get("sheet") else
                            e["sheet"] if picture_there(L, e.get("sheet")) else f"sheet file missing: {e['sheet']}")
                    needs.append(_need(f"cast:{n}", "cast", f"{n}'s sheet", e and picture_there(L, e.get("sheet")),
                                       state_of(e), "cast sheet", note))
                    needs.append(lock_need(f"cast:{n}:behaviour", "cast", f"{n}'s behaviour lock", "behaviour", n))
                    if n in speakers:
                        needs.append(lock_need(f"cast:{n}:voice", "cast", f"{n}'s voice lock", "voice", n, "voice lock"))
                loc = sh.get("location")
                if loc:
                    e = places.get(loc)
                    note = ("not a place of this world" if e is None else "no plate" if not e.get("plate") else
                            e["plate"] if picture_there(L, e.get("plate")) else f"plate file missing: {e['plate']}")
                    needs.append(_need(f"place:{loc}", "place", f"{loc}'s plate", e and picture_there(L, e.get("plate")),
                                       state_of(e), "plate", note))
                    needs.append(lock_need(f"place:{loc}:light", "place", f"{loc}'s light lock", "light", loc))
                needs.append(lock_need("look:lens", "look", "the lens lock", "lens", None))
                seen = set()
                for ln in by_shot.get(sh["id"], []):
                    for x in voice_needs(sc, ln):
                        if x["key"] not in seen:
                            seen.add(x["key"])
                            needs.append(x)
                for rung, own in ((("previs", "pre-vis"), ("blockout", "blockout")) if tr == "full" else
                                  (("blockout", "blockout"),) if tr == "quick" else ()):
                    c = current(slot("scene", sc, rung))
                    needs.append(_need(f"guide:{sid}/{rung}", "guide", f"{sid}'s {own}", c, None, own,
                                       f"{c['v']} {c.get('verdict')}" if c else "no version"))
                if tr in ("quick", "full"):
                    c = current(slot("scene", sc, "stills"))
                    needs.append(_need(f"stills:{sid}", "stills", f"{sid}'s stills", c, None, "stills",
                                       f"{c['v']} {c.get('verdict')}" if c else "no version"))
                jb = shot_job(sc, sh["id"])
                mode = motion(sc)["mode"]
                if mode in ("context", "chain") and jb and jb.get("target") == "h3":
                    h3 = jb.get("h3") or {}
                    if mode == "context":
                        cf = h3.get("context_from")
                        m = re.fullmatch(r"(.+)/(\d+)", cf or "")
                        src = next((o for c_, o, _ in id_owners(data, m.group(1)) if c_ == "job"), None) if m else None
                        there = bool(src and any(t.get("n") == int(m.group(2)) for t in src["takes"]))
                        needs.append(_need(f"motion:{jb['id']}", "motion", "the take it carries on from", there, None,
                                           None, (cf if there else f"{cf} is not a take yet") if cf else "none named"))
                    else:
                        segs = h3.get("segments") or []
                        needs.append(_need(f"motion:{jb['id']}", "motion", "the chain's panels", segs, None, None,
                                           f"{len(segs)} panel(s)"))
                for x in library_of(data):
                    if x.get("wanted") and (sid in links(x, "scenes")
                                            or set(links(x, "cast")) & set(sh.get("cast") or [])
                                            or (loc and loc in links(x, "locations"))):
                        needs.append(_need(f"wanted:{x['id']}", "wanted", x.get("about") or x["id"], False,
                                           state_of(x), "picture" if x.get("kind") == "image" else None,
                                           f"wanted {x.get('kind')}" + (f", route {x['route']}" if x.get("route") else "")))
                cur = current(slot("job", jb, "prompt")) if jb else None
                notices = (lock_notices(L, jb) + same_failure_notices_job(jb)) if jb else []
                notices += real_designs.missing(data, sh.get("cast") or [], [loc] if loc else [],
                                                [r.get("ref") for r in (jb or {}).get("refs") or []])
                p_need = _need(f"prompt:{jb['id'] if jb else sh['id']}", "prompt", "the prompt", cur, None, None,
                               "no job holds this shot" if jb is None else
                               f"job {jb['id']} prompt {cur['v']} {cur.get('verdict')}" if cur else
                               f"job {jb['id']} has no prompt")
                p_need["notices"] = notices
                needs.append(p_need)
                needs = [x for x in needs if x["exists"] or not x["optional"]] + \
                    [x for x in needs if not x["exists"] and x["optional"]]  # absent locks: last
                if jb:  # what would stop this job's final run: the gate's own judgement, less what only a runner knows
                    j = final_judgement(L, sc, jb)
                    unmet = ([{"rung": r, "why": f"{step(r)} -> {cmd}"} for r, cmd in j["rungs"]]
                             + ([{"rung": "blockout", "why": j["clip"]}] if j["clip"] else [])
                             + [{"rung": "prompt", "why": p} for p in j["problems"]])
                    final = {"ready": not unmet, "unmet": unmet, "waived": bool(j["waiver"]), "waived_unmet": j["waived"]}
                else:
                    final = {"ready": False, "unmet": [{"rung": "job", "why": "no job holds this shot"}], "waived": False,
                             "waived_unmet": []}
                missing = sorted((x for x in needs if not x["exists"] and not x["optional"]),
                                 key=lambda x: NEED_STEP[x["kind"]])
                shots_out.append({
                    "shot": sh["id"], "range_s": sh.get("range_s"), "job": jb["id"] if jb else None, "needs": needs,
                    "draft": {"ready": bool(cur), "why": "" if cur else (
                        "no job holds this shot" if jb is None else f"job {jb['id']} has no prompt yet")},
                    "final": final,
                    "earliest": dict(missing[0]) if missing else None,
                    "cautions": [{"key": x["key"], "label": x["label"], "state": x["state"]} for x in needs
                                 if x["exists"] and x["state"] in ("draft", "tested")]})
            every = [x for s in shots_out for x in s["needs"]] + scene_needs
            counts = Counter({"shots": len(shots_out), "draft_ready": sum(s["draft"]["ready"] for s in shots_out),
                              "final_ready": sum(s["final"]["ready"] for s in shots_out),
                              "missing": len({x["key"] for x in every if not x["exists"] and not x["optional"]}),
                              "cautions": len({x["key"] for x in every
                                               if x["exists"] and x["state"] in ("draft", "tested")})})
            f_counts.update(counts)
            out_scenes.append({"id": sid, "name": sc.get("name"), "track": tr,
                               "counts": {k: counts[k] for k in ("shots", "draft_ready", "final_ready", "missing",
                                                                 "cautions")},
                               "needs": scene_needs, "shots": shots_out})
        out_films.append({"id": f["id"] if f else None, "title": f.get("title") if f else "(scenes in no film)",
                          "counts": {k: f_counts[k] for k in ("shots", "draft_ready", "final_ready", "missing",
                                                              "cautions")}, "scenes": out_scenes})
    return {"films": out_films}


# --------------------------------------------------------------------------- shotlist import
def split_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", s)]


def parse_time(cell: str):
    m = re.match(r"^\s*([^()]*?)\s*(?:\((.*)\))?\s*$", cell)
    span, beat = (m.group(1), m.group(2)) if m else (cell, None)
    nums = re.findall(r"\d+(?:\.\d+)?", span)
    rng = [num(nums[0]), num(nums[-1])] if nums and len(nums) <= 2 else None
    return rng, (beat.strip() or None) if beat else None


def sibling(name: str):
    """A module beside this file (beats_check), by path: works as a script, a package import and a runner import."""
    spec = importlib.util.spec_from_file_location(f"fp_{name}", Path(__file__).with_name(f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


changes = sibling("changes")
backups = sibling("backups")
looks = sibling("looks")
krea_prompt = sibling("krea_prompt")
real_designs = sibling("real_designs")
forks = sibling("forks")
continuity = sibling("continuity")

PLAN_HEADER = re.compile(r"^\s*\|\s*id\s*\|\s*beats\s*\|\s*size\s*\|", re.I | re.M)


def parse_plan_shots(text: str) -> tuple[list[dict], list[str]]:
    """The Director's Plan `## Shots` table (cinematic-director plan-format.md), via beats_check; the plan must pass
    the check. Ranges are cumulative seconds from `dur`, as the check's cut list prints them."""
    bc = sibling("beats_check")
    plan = bc.load_plan(text)
    problems, warnings, _ = bc.check(plan)
    if problems:
        raise UserError(f"plan fails beats_check ({len(problems)}): " + "; ".join(problems[:3])
                        + (" ..." if len(problems) > 3 else ""))
    rows = []
    for row, (_, a, b, _) in zip(plan.shots, bc.cut_list(plan)):
        lens = re.match(r"\d+", row["lens"])
        rows.append({"nn": row["id"], "fields": {
            "range_s": [a, b], "beats": row["beats"], "size": row["size"], "lens": int(lens.group(0)),
            "height": row["height"], "move": row["move"], "intent": row["intent"], "cut_out": row["cut"]}})
    return rows, warnings


def parse_cutlist(text: str) -> tuple[list[dict], list[str]]:
    """A blockout cutlist_vNNN.json: {"fps", "shots": [{"id", "start_s", "end_s", "lens_mm": [a, b]}]}."""
    try:
        data = json.loads(text)
        shots = data["shots"]
        rows = []
        for s in shots:
            lens = sorted({num(x) for x in s.get("lens_mm") or []})
            fields = {"range_s": [num(s["start_s"]), num(s["end_s"])]}
            if lens:
                fields["lens"] = lens[0] if len(lens) == 1 else lens
            rows.append({"nn": str(s["id"]), "fields": fields})
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
        raise UserError(f"not a blockout cut list (expected {{\"fps\", \"shots\": [{{\"id\", \"start_s\", "
                        f"\"end_s\"}}]}}): {e}")
    return rows, []


def parse_shotlist(text: str) -> tuple[list[dict], list[str]]:
    """The legacy house shotlist.md table (| # | time | size / angle / move | ...), kept for old projects."""
    lines = text.splitlines()
    for i, line in enumerate(lines[:-1]):
        if line.lstrip().startswith("|") and re.fullmatch(r"\s*\|?[\s:|-]*-[\s:|-]*\|?\s*", lines[i + 1]):
            header = [h.lower() for h in split_row(line)]
            if "#" in header or any(h.startswith("time") for h in header):
                break
    else:
        raise UserError("no shot table found (expected the plan table | id | beats | size | lens | height | move | dur "
                        "| intent | cut |, a blockout cutlist .json, or the legacy | # | time | ... | table)")

    def col(*keys):
        return next((j for j, h in enumerate(header) if any(h == k or h.startswith(k) for k in keys)), None)

    cols = {"nn": col("#", "shot"), "time": col("time"), "sam": col("size"), "location": col("location"),
            "who": col("who", "cast"), "action": col("action"), "cut_out": col("cut")}
    if cols["nn"] is None:
        raise UserError("shot table has no # column")
    rows, warnings = [], []
    for line in lines[i + 2:]:
        if not line.lstrip().startswith("|"):
            break
        cells = split_row(line)
        if len(cells) > len(header):  # a stray pipe inside the last column
            cells = cells[:len(header) - 1] + ["|".join(cells[len(header) - 1:])]
        cells += [""] * (len(header) - len(cells))
        get = {k: (cells[j] if j is not None else None) for k, j in cols.items()}
        nn = get["nn"].strip()
        if not nn:
            continue
        nn = f"{int(nn):02d}" if nn.isdigit() else nn
        row = {"nn": nn, "fields": {}}
        fl = row["fields"]
        if get["time"] is not None:
            rng, beat = parse_time(get["time"])
            if rng is None:
                warnings.append(f"shot {nn}: no time range in '{get['time']}'")
            else:
                fl["range_s"] = rng
            fl["beat"] = beat
        if get["sam"] is not None:
            parts = [x.strip() or None for x in get["sam"].split("/", 2)] + [None, None]
            fl["size"], fl["angle"], fl["move"] = parts[:3]
        if get["location"] is not None:
            fl["location"] = get["location"] or None
        if get["who"] is not None:
            who = re.sub(r"\[[^\]]*\]", "", get["who"])
            fl["cast"] = [w.strip() for w in who.split(",") if w.strip()]
        for k in ("action", "cut_out"):
            if get[k] is not None:
                fl[k] = get[k] or None
        rows.append(row)
    return rows, warnings


# --------------------------------------------------------------------------- commands
PROJECT_FORMAT = ("aspect", "fps", "target_length_s", "bpm", "meter")
PROJECT_ROUTE = ("video", "platform", "stills", "previs")


def project_fields(title, aspect, fps, length, bpm, meter, video, platform, stills, previs) -> dict:
    """The project's own fields, checked: init and `project set` share it. Returns {"title", "format", "route"};
    bar_s follows from bpm and metre. Refusals are plain sentences."""
    title = free_text(str(title or ""), "the title", 200)
    if not title:
        raise UserError("The project needs a title.")
    m = re.fullmatch(r"(\d+)/(\d+)", str(meter or ""))
    if not m or int(m.group(1)) < 1 or int(m.group(2)) < 1:
        raise UserError(f"The metre '{meter}' is not beats over a note value, such as 3/4.")
    if not re.fullmatch(r"[1-9]\d*:[1-9]\d*", str(aspect or "")):
        raise UserError(f"The aspect '{aspect}' is not width:height, such as 16:9.")
    if not isinstance(fps, (int, float)) or isinstance(fps, bool) or fps <= 0 or fps != int(fps):
        raise UserError("The frame rate must be a whole number above 0.")
    for what, x in (("target length", length), ("tempo (bpm)", bpm)):
        if x is not None and (not math.isfinite(x) or x <= 0):
            raise UserError(f"The {what} must be a number above 0.")
    route = {}
    for key, x in (("video", video), ("platform", platform), ("stills", stills), ("previs", previs)):
        x = free_text(str(x or ""), f"the {key} route", 80)
        if not x:
            raise UserError(f"The {key} route needs a name.")
        route[key] = x
    return {"title": title, "route": route,
            "format": {"aspect": aspect, "fps": num(fps), "target_length_s": num(length) if length is not None else None,
                       "bpm": num(bpm) if bpm is not None else None, "meter": meter,
                       "bar_s": bar_seconds(bpm, meter)}}


def bar_seconds(bpm, meter) -> float | None:
    """The length of a bar: the metre's beats at the tempo; None without a tempo."""
    return num(round(int(str(meter).split("/")[0]) * 60 / bpm, 4)) if bpm else None


def cmd_init(a):
    L = Ledger(a.project)
    if L.path.exists():
        raise UserError(f"a ledger already exists at {posix(L.path)}")
    pf = project_fields(a.title, a.aspect, a.fps, a.length, a.bpm, a.meter, a.video, a.platform, a.stills, a.previs)
    stills_route(pf["route"]["stills"])
    stamp = now()
    film = {"id": "f01", "title": pf["title"], "about": "", "order": 1, "target_length_s": None,  # None: the format's
            "artifacts": {k: empty_slot() for k in FILM_KINDS}, "finish": None, "created": stamp}
    L.data = {"schema": SCHEMA, "project": L.dir.name, "title": pf["title"], "created": stamp, "updated": stamp,
              "format": pf["format"], "route": pf["route"],
              "bible": {"story": None, "canon": None, "style_recipe": None, "lessons": [], "cast": {}, "locations": {}},
              "artifacts": {"song": empty_slot()}, "films": [film], "films_seq": 1, "locks": [], "locks_seq": 0,
              "library": [], "learnings": [], "flags": [], "reports": [],
              "scenes": [], "costs": [], "gates": {}, "log": []}
    L.save(f"init '{a.title}'")
    print(f"ledger started: {posix(L.path)}")
    print(next_step(L))


def stills_route(value: str) -> str:
    if value not in STILLS_ROUTES:
        raise refusal(f"The stills route '{value}' is not one of {' or '.join(STILLS_ROUTES)}.")
    return value


def background_of(owner: dict) -> str:
    """The world's or a film's background: backstory and context in the director's words ("" when absent). Apart from
    `notes`, which everywhere is a list of dated notes."""
    v = owner.get("background")
    return v if isinstance(v, str) else ""


def project_view(data: dict) -> dict:
    f, r = data.get("format") or {}, data.get("route") or {}
    return {"title": data.get("title"), "format": {k: f.get(k) for k in (*PROJECT_FORMAT, "bar_s")},
            "route": {k: r.get(k) for k in PROJECT_ROUTE}}


def cmd_project(a):
    """The project's own fields after init: title, format and route; an ordinary edit (allowed on the desk panel)."""
    L = Ledger(a.project).load()
    before = project_view(L.data)
    f, r = before["format"], before["route"]

    def opt(text, key, cur):
        if text is None:
            return cur
        if text.strip() == "":
            return None  # "" clears the target length or the tempo
        try:
            x = float(text)
        except ValueError:
            raise UserError(f"The {key} '{text}' is not a number.")
        return x

    fps = f.get("fps")
    if a.fps is not None:
        try:
            fps = float(a.fps)
        except ValueError:
            raise UserError(f"The frame rate '{a.fps}' is not a number.")
    pf = project_fields(a.title if a.title is not None else before["title"],
                        a.aspect if a.aspect is not None else f.get("aspect"), fps,
                        opt(a.length, "target length", f.get("target_length_s")),
                        opt(a.bpm, "tempo (bpm)", f.get("bpm")), a.meter if a.meter is not None else f.get("meter"),
                        *(getattr(a, k) if getattr(a, k) is not None else r.get(k) for k in PROJECT_ROUTE))
    if a.stills is not None:
        stills_route(pf["route"]["stills"])
    if a.bin_days is not None and not 0 <= a.bin_days <= BIN_MOST:
        raise UserError(f"Removed things are kept 1 to {BIN_MOST} days, or 0 for good.")
    background = text_or_file(L, a.background, a.background_file, "the background", BACKGROUND_MAX)
    after = {"title": pf["title"], "format": pf["format"], "route": pf["route"]}
    bg0 = background_of(L.data)
    bg1 = bg0 if background is None else background
    changed = ([("title", before["title"], after["title"])] if after["title"] != before["title"] else []) + [
        (k, before[g][k], after[g][k]) for g, keys in (("format", (*PROJECT_FORMAT, "bar_s")), ("route", PROJECT_ROUTE))
        for k in keys if after[g][k] != before[g][k]]
    if bg1 != bg0:
        changed.append(("background", bg0, bg1))
    if a.bin_days is not None and a.bin_days != bin_days(L.data):
        changed.append(("days removed things are kept", bin_days(L.data), a.bin_days))
    given = [k for k in ("title", "aspect", "fps", "length", "bpm", "meter", *PROJECT_ROUTE, "background", "background_file",
                         "bin_days")
             if getattr(a, k) is not None]
    if not given:
        raise UserError("Nothing to change: name at least one field of the project.\n"
                        "fp project <p> set [--title T] [--aspect W:H] [--fps N] [--length S] [--bpm N] [--meter B/U] "
                        "[--video V] [--platform P] [--stills S] [--previs P] [--background T | --background-file F] [--bin-days N]")
    by = actor()
    # the background is counted, never quoted, in the log and the printed line
    said = ", ".join(f"background ({len(v1)} characters)" if k == "background" else f"{k} {v0} -> {v1}" for k, v0, v1 in changed)
    if changed:
        L.data["title"] = after["title"]
        L.data.setdefault("format", {}).update(after["format"])
        L.data.setdefault("route", {}).update(after["route"])
        if bg1 != bg0:
            L.data["background"] = bg1
        if a.bin_days is not None:
            L.data["bin_days"] = a.bin_days
        films = L.data.get("films") or []
        if len(films) == 1 and films[0].get("target_length_s") == f.get("target_length_s"):
            films[0]["target_length_s"] = after["format"]["target_length_s"]  # one film keeps the project's length
        L.save(f"project set by {by}: " + said)
    if a.json:
        # the background is reported by its length: the text is read with `fp background`
        print(json.dumps({"before": before, "after": after, "changed": [k for k, _, _ in changed], "by": by,
                          "background_characters": {"before": len(bg0), "after": len(bg1)}},
                         indent=2, ensure_ascii=False))
    else:
        print(f"project set: {said}" if changed else "project set: nothing changed")
    return 0


def cmd_bible(a):
    L = Ledger(a.project).load()
    key = BIBLE_KEYS[a.key]
    value = path_or_ref(L, a.value)
    bible = L.data["bible"]
    if key == "lessons":
        lessons = bible.setdefault("lessons", [])
        if value in lessons:
            print(f"lessons already lists {value}")
            return 0
        lessons.append(value)
    else:
        bible[key] = value
    L.save(f"bible {a.key} = {value}")
    print(f"bible {a.key}: {value}")


def _list_entries(entries: dict, empty: str) -> None:
    if not entries:
        print(empty)
    for name, e in entries.items():
        print(f"{name} [{state_of(e)}]: " + entry_fields(e))


def entry_fields(e: dict) -> str:
    """A cast or place entry's fields as words; its state is shown on its own and its state log never."""
    return ", ".join(f"{k} {', '.join(map(str, v)) if isinstance(v, list) else v}" for k, v in e.items()
                     if v not in (None, "") and k not in ("state", "state_log"))


# what being locked holds: these fields of the entry and its removal (None: every field)
LOCK_HOLDS = {"cast": ("sheet", "voice"), "location": ("plate",), "library": ("path", "sha1", "bytes", "wanted"),
              "lock": None}


def check_unlocked(kind: str, name: str, entry: dict | None, fields=None) -> None:
    """A locked thing is unlocked before what it holds changes, or before it goes (fields None)."""
    if state_of(entry) != "locked":
        return
    if fields is None or LOCK_HOLDS[kind] is None or set(fields) & set(LOCK_HOLDS[kind]):
        name = {"library": f"Library {name}", "lock": f"Lock {name}"}.get(kind, name)
        raise refusal(f"{name} is locked. Unlock it first.")


def check_source_name(kind: str, name: str, entry: dict) -> None:
    said = real_designs.unnamed_problem(kind, name, entry)
    if said:
        raise refusal(said)


def check_source_ref(data, kind: str, name: str, rid: str) -> None:
    said = real_designs.ref_problem(data, kind, name, rid)
    if said:
        raise refusal(said)


def check_source_free(data, rid: str) -> None:
    said = real_designs.free_problem(data, rid)
    if said:
        raise refusal(said)


def check_real_kept(data, kind: str, name: str, was: dict | None, now_: dict | None) -> None:
    """A conversation turn does not replace a design that belongs to a real game or world; the director may."""
    said = real_designs.turn_problem(data, kind, name, was, now_) if PANEL_MARK in os.environ else None
    if said:
        raise refusal(said, "The director can change it by hand, in its Edit on Assets.")


def check_real_lock(data, *owners) -> None:
    said = real_designs.lock_problem(data, *owners) if PANEL_MARK in os.environ else None
    if said:
        raise refusal(said, "The director can write it by hand, under Locks on Assets.")


def check_real_wardrobe(data, name: str, was: str, now_: str) -> None:
    """The wardrobe a turn writes for a scene, held to the rule for a real design's own words."""
    said = (real_designs.wardrobe_problem(data, name, was)
            if PANEL_MARK in os.environ and not continuity.same(was, now_) else None)
    if said:
        raise refusal(said, "The director can write it by hand, under Continuity on the Storyboard.")


def set_real(L: Ledger, a, kind: str, name: str, entry: dict) -> list[str]:
    """--real, --real-refs: the real game or world a design belongs to and its source pictures in the library. Clearing
    the name clears the pictures with it. Returns the fields changed."""
    changed = []
    if a.real is not None:
        said = free_text(a.real, "the real game or world", real_designs.NAME_MAX)
        entry["real"] = said
        if not said:
            entry.pop("real")
            if a.real_refs is None:
                entry.pop("real_refs", None)
        changed.append("real")
    if a.real_refs is not None:
        ids = list(dict.fromkeys(name_list(a.real_refs)))
        if len(ids) > real_designs.REFS_MAX:
            raise refusal(f"{len(ids)} source pictures: keep it to {real_designs.REFS_MAX}.")
        for rid in ids:
            if rid not in real_designs.refs(entry):  # one that is named already may be left as it is
                check_source_ref(L.data, kind, name, rid)
        entry["real_refs"] = ids
        if not ids:
            entry.pop("real_refs")
        changed.append("real_refs")
    if changed:
        check_source_name(kind, name, entry)
    return changed


def set_state(entry: dict, what: str, value: str | None, evidence: str | None, note: str | None) -> str:
    """An asset's or a lock's state, with its log entry; tested needs the evidence of what was run. Locking and
    leaving locked are the director's acts (panel_refusal). Returns the log event."""
    if value not in ASSET_STATES:
        raise refusal(f"Give {what} a state: {', '.join(ASSET_STATES)}.")
    evidence = free_text(evidence or "", "the evidence", ABOUT_MAX)
    if value == "tested" and not evidence:
        raise refusal(f"Marking {what} tested needs the evidence: what was run (a take such as j1/2, or words).",
                      "--evidence E")
    was = state_of(entry)
    entry["state"] = value
    entry.setdefault("state_log", []).append({"state": value, "by": actor(),
                                              "date": now(), "evidence": evidence,
                                              "note": free_text(note or "", "the note", ABOUT_MAX)})
    return f"{what} state {value} (was {was})" + (f": {evidence}" if evidence else "")


def free_text(text: str, what: str, limit: int) -> str:
    """One line of the director's or Claude's words: no control characters, whitespace collapsed, within `limit`."""
    if any(unicodedata.category(ch) == "Cc" and ch not in "\n\t" for ch in text):
        raise UserError(f"{what} holds a control character")
    text = " ".join(text.split())
    if len(text) > limit:
        raise UserError(f"{what} is too long: keep it under {limit} characters")
    return text


def name_list(value: str) -> list[str]:
    return [x.strip() for x in value.split(",") if x.strip()]


def bible_users(data, field: str, name: str) -> list[str]:
    """Where a cast member (field cast) or a location (field location) is named: shots and library entries."""
    hits = []
    for sc in data["scenes"]:
        for sh in sc["shots"]:
            if (name in (sh.get("cast") or [])) if field == "cast" else sh.get("location") == name:
                hits.append(f"shot {sh['id']}")
        if field == "cast":
            hits += [f"line {sc['id']}/{ln['id']}" for ln in sc.get("lines") or [] if ln.get("who") == name]
            hits += [f"the continuity of {sc['id']}"] if name in continuity.view(sc)["cast"] else []
    key = "cast" if field == "cast" else "locations"
    hits += [f"library {x['id']}" for x in library_of(data) if name in links(x, key)]
    hits += [f"lock {k['id']}" for k in data.get("locks") or []
             if k.get("owner") == name and LOCK_OWNER.get(k.get("kind")) in (("cast", "any") if field == "cast"
                                                                             else ("place", "any"))]
    return hits


def check_unnamed(data, what: str, name: str) -> None:
    """A cast member (what: cast) or a place (what: location) goes only when nothing names it."""
    users = bible_users(data, what, name)
    if users:
        raise UserError(f"{what} {name} is named by {', '.join(users)}; change those first")


def check_plate(L: Ledger, name: str, entry: dict, was: dict | None, how: str | None = None) -> None:
    """A place is its plate picture, or words until it has one; without the plate it stays draft. was: the place as it
    is now. One that is past draft already keeps its state when its plate's file goes missing: the file is asked for
    when the state or the plate is given, so a ledger with a lost file can still be changed and reverted."""
    plate, state = entry.get("plate"), state_of(entry)
    if state != "draft":
        if not plate:
            raise refusal(f"The place {name} cannot be {state} without its plate picture.", how)
        given = was is not None and (state_of(was) == "draft" or was.get("plate") != plate)
        if given and not picture_there(L, plate):
            raise refusal(f"The place {name} cannot be {state}: its plate file {plate} is not there.", how)
    elif not plate and not entry.get("about"):
        raise refusal(f"The place {name} needs words that describe it, or its plate picture.", how)


def _fill_picture(L: Ledger, a, entries: dict, what: str, key: str) -> int:
    """fill NAME FILE: the picture a cast member (key sheet) or place (plate) still wants. Unlike set it never replaces
    one that is there and never makes the entry, whatever changed since the caller looked."""
    if not a.value:
        raise refusal(f"Name the picture file that becomes {a.name}'s {key}.", f"fp {what} {L.cli} fill {a.name} FILE")
    entry = entries.get(a.name)
    if entry is None:
        raise refusal(f"There is no {'cast member' if what == 'cast' else 'place'} {a.name} in this world.")
    check_unlocked(what, a.name, entry, [key])
    if picture_there(L, entry.get(key)):
        raise refusal(f"The {key} of {a.name} is there already: {entry[key]}.", f"fp {what} {L.cli} set {a.name} --{key} P")
    f = need_file(L, a.value)
    if ref_kind(f) != "image":
        raise refusal(f"The {key} of {a.name} is a picture; {f.name} is {ref_kind(f)}.")
    was = {k: v for k, v in entry.items() if k != key}  # one that is named here is not there
    entry[key] = store_path(L, f)
    check_real_kept(L.data, what, a.name, was, entry)
    L.save(f"{what} {a.name} {key} filled: {entry[key]}")
    print(f"{what} {a.name} [{state_of(entry)}]: " + entry_fields(entry))
    return 0


def _bible_entry(L: Ledger, a, book: str, what: str, path_keys: tuple, text_keys: tuple):
    """add | set | fill | remove of one cast or location entry. add upserts; set changes an existing entry only; fill
    gives it the picture (the first of path_keys) it has none of; a flag given as "" clears that field; remove refuses while a shot or a library entry names the entry."""
    entries = L.data["bible"].setdefault(book, {})
    if not a.name:
        raise refusal(f"Name the {what} entry.", f"fp {what} {L.cli} {a.op} NAME ...")
    if a.op in ("set", "remove", "state") and a.name not in entries:
        raise UserError(f"no {what} {a.name} (have: {', '.join(entries) or 'none'})")
    if a.op == "state":
        if any(getattr(a, k) is not None for k in (*path_keys, *text_keys, "about", *real_designs.FIELDS)):
            raise refusal("A state change takes only the state, the evidence and a note.")
        was = dict(entries[a.name])
        event = set_state(entries[a.name], f"{what} {a.name}", a.value, a.evidence, a.note)
        if what == "location":
            check_plate(L, a.name, entries[a.name], was, f"fp location {L.cli} set {a.name} --plate P")
        L.save(event)
        print(event)
        return 0
    if a.op == "fill":
        if any(getattr(a, k) is not None for k in (*path_keys, *text_keys, "about", *real_designs.FIELDS, "evidence",
                                                   "note")):
            raise refusal("Filling takes only the picture file.", f"fp {what} {L.cli} fill {a.name} FILE")
        return _fill_picture(L, a, entries, what, path_keys[0])
    if a.value is not None or a.evidence is not None or a.note is not None:
        raise refusal("A state, evidence and note go with a state change.",
                      f"fp {what} {L.cli} state {a.name} {'|'.join(ASSET_STATES)} [--evidence E] [--note T]")
    check_unlocked(what, a.name, entries.get(a.name),
                   None if a.op == "remove" else [k for k in path_keys if getattr(a, k) is not None])
    if a.op == "remove":
        check_unnamed(L.data, what, a.name)
        check_real_kept(L.data, what, a.name, entries[a.name], None)
        del entries[a.name]
        L.save(f"{what} {a.name} removed")
        print(f"{what} {a.name} removed")
        return 0
    existed = a.name in entries
    entry = dict(entries.get(a.name, {}))
    changed = False
    for key in (*path_keys, *text_keys, "about"):
        value = getattr(a, key)
        if value is None:
            continue
        changed = True
        if value == "":
            entry.pop(key, None)
        elif key == "about":
            entry[key] = free_text(value, "the description", ABOUT_MAX)
        elif key == "voice_id":
            entry[key] = voice_id(value)
        elif key == "voice_name":
            entry[key] = free_text(value, "the voice name", 120)
        else:
            entry[key] = path_or_ref(L, value) if key in path_keys else value
    changed = bool(set_real(L, a, what, a.name, entry)) or changed
    if a.op == "set" and not changed:
        raise refusal(f"Nothing to change: give {what} {a.name} at least one new value.",
                      "fields: " + ", ".join(f"--{k.replace('_', '-')}"
                                             for k in (*path_keys, *text_keys, "about", *real_designs.FIELDS)))
    check_real_kept(L.data, what, a.name, entries.get(a.name), entry)
    if what == "location":
        check_plate(L, a.name, entry, entries.get(a.name), f"fp location {L.cli} {a.op} {a.name} --about T | --plate P")
    entries[a.name] = entry
    L.save(f"{what} {a.name} " + ("updated" if existed else "added"))
    print(f"{what} {a.name} [{state_of(entry)}]: " + (entry_fields(entry) or "(no fields)"))
    return 0


def cmd_cast(a):
    L = Ledger(a.project).load()
    if a.op == "list":
        return _list_entries(L.data["bible"].setdefault("cast", {}), "no cast")
    return _bible_entry(L, a, "cast", "cast", ("sheet", "voice"), ("height", "colour", "lora", "voice_id", "voice_name"))


def cmd_location(a):
    L = Ledger(a.project).load()
    if a.op == "list":
        return _list_entries(L.data["bible"].setdefault("locations", {}), "no locations")
    return _bible_entry(L, a, "locations", "location", ("plate",), ())


def cmd_scene(a):
    L = Ledger(a.project).load()
    data = L.data
    if a.op == "list":
        if not data["scenes"]:
            print("no scenes")
        for sc in scenes_in_order(data):
            print(f"{sc['id']} (order {sc.get('order')}) {sc.get('name')}  [film {sc.get('film') or '-'} | "
                  f"status {sc.get('status')}]")
        return 0
    if a.op == "track":
        if not a.sid or a.value not in TRACKS:
            raise refusal(f"Name the scene and a track: {', '.join(TRACKS)}.", f"fp scene {L.cli} track SID {'|'.join(TRACKS)}")
        sc = find_scene(data, a.sid)
        event = set_track(L, sc, a.value)
        L.save(event)
        print(f"scene {a.sid} track {a.value}")
        return 0
    if a.value is not None:
        raise UserError(f"unexpected argument '{a.value}'")
    if not a.sid:
        raise refusal("Name the scene.", f"fp scene {L.cli} {a.op} SID ...")
    if a.op == "remove":
        return _remove_scene(L, find_scene(data, a.sid))
    if a.op == "set":
        return _set_scene(L, a, find_scene(data, a.sid))
    if a.track is not None or a.motion is not None or a.motion_note is not None:
        raise refusal("The track and the motion are changed on an existing scene, not when it is added.",
                      f"fp scene {L.cli} set {a.sid} --track T --motion M")
    check_id(data, a.sid, "scene")
    existing = next((sc for sc in data["scenes"] if sc["id"] == a.sid), None)
    if existing is None:
        if not a.name:
            raise refusal(f"A new scene needs a name.", f"fp scene {L.cli} add {a.sid} --name N")
        film = pick_film(data, a.film)["id"]
        order = a.order if a.order is not None else max((sc.get("order", 0) for sc in data["scenes"]), default=0) + 1
        data["scenes"].append({"id": a.sid, "name": a.name, "order": order, "purpose": a.purpose or "", "film": film,
                               "track": None, "motion": {"mode": "none", "note": ""}, "plan": empty_slot(),
                               "artifacts": {k: empty_slot() for k in KINDS["scene"] if k != "plan"},
                               "shots": [], "jobs": [], "status": "setup"})
        L.save(f"scene {a.sid} added to film {film}: {a.name}")
        print(f"scene {a.sid} added (order {order}, film {film})")
        return 0
    for key in ("name", "purpose", "order"):
        if getattr(a, key) is not None:
            existing[key] = getattr(a, key)
    if a.film is not None:
        existing["film"] = find_film(data, a.film)["id"]
    L.save(f"scene {a.sid} updated")
    print(f"scene {a.sid} updated")


def cmd_continuity(a):
    """What each scene says of its time of day, wardrobe, props and injuries, and where two scenes contradict each other
    (continuity.py). A contradiction is a notice, never a gate."""
    L = Ledger(a.project).load()
    data = L.data
    given = {k: v for f in (*continuity.KEYS, *continuity.FIELDS) for k in (f, f"{f}_why")
             if (v := getattr(a, k)) is not None}
    if a.op == "list":
        if a.sid or a.cast is not None or given or a.new_day is not None:
            raise refusal("The list takes only a film.", f"fp continuity {L.cli} list [--film FID]")
        out = []
        for f in [find_film(data, a.film)] if a.film else films_in_order(data):
            scenes = film_scenes(data, f)
            found = continuity.follow(scenes)
            out += [{"scene": sc["id"], "name": sc.get("name"), "film": f["id"], **continuity.view(sc),
                     "contradictions": [continuity.sentence(sc, x) for x in found[sc["id"]]["clashes"]]} for sc in scenes]
        if a.json:
            print(json.dumps(out, indent=2, ensure_ascii=False))
            return 0
        for x in out:
            why = lambda text: f" (changes here: {text})" if text else ""
            print(f"{x['scene']} {x['name']}: {x['time'] or 'no time of day'}{', a new day' if x['new_day'] else ''}"
                  f"{why(x['time_why'])}")
            if x["scene_props"]:
                print(f"  props nobody carries: {x['scene_props']}{why(x['scene_props_why'])}")
            for who, e in x["cast"].items():
                print(f"  {who}: " + "; ".join(f"{k} {e[k] or '-'}{why(e[k + '_why'])}" for k in continuity.FIELDS))
            for text in x["contradictions"]:
                print(f"  contradiction: {text}")
        print(f"contradictions: {sum(len(x['contradictions']) for x in out)}")
        return 0
    if not a.sid:
        raise refusal("Name the scene.", f"fp continuity {L.cli} set SID --time T | --cast NAME --wardrobe W --props P --injuries I")
    if a.film or a.json:
        raise refusal("A film and the JSON form are for the list only.")
    sc = find_scene(data, a.sid)
    its = [k for k in given if k.removesuffix("_why") in continuity.FIELDS]
    if a.cast is not None and not its:
        raise refusal(f"Say what {a.cast} wears, carries or suffers in this scene.", "--wardrobe, --props, --injuries")
    if not given and a.new_day is None:
        raise refusal(f"Nothing to change: give scene {sc['id']} at least one value.",
                      "fields: --time, --new-day, --scene-props; with --cast NAME: --wardrobe, --props, --injuries; each but "
                      "--new-day with its -why")
    if its and a.cast is None:
        raise refusal("Wardrobe, props and injuries are a cast member's; name who. A prop nobody carries is the scene's.",
                      "--cast NAME | --scene-props P")
    given = {k: free_text(v, f"the {k.replace('_why', ' reason').replace('_', ' ')}", continuity.TEXT_MAX) for k, v in given.items()}
    if given.get("time") and given["time"] not in continuity.TIMES:
        raise refusal(f"The time of day is one of {', '.join(continuity.TIMES)}.", "--time")
    was = continuity.view(sc)
    now_ = copy.deepcopy(was)
    if a.new_day is not None:
        now_["new_day"] = a.new_day == "on"
    if "wardrobe" in given:
        check_real_wardrobe(data, a.cast, was["cast"].get(a.cast, {}).get("wardrobe", ""), given["wardrobe"])
    for entry, keys in ((now_, continuity.KEYS), (now_["cast"].setdefault(a.cast, {}) if its else {}, continuity.FIELDS)):
        for k in keys:
            if k in given and given[k] != entry.get(k, ""):
                if not continuity.same(given[k], entry.get(k, "")):
                    entry[f"{k}_why"] = ""  # the reason was for the old value
                entry[k] = given[k]
            if f"{k}_why" in given:
                entry[f"{k}_why"] = given[f"{k}_why"]
                if given[f"{k}_why"] and not entry.get(k):
                    raise refusal(f"Scene {sc['id']} says nothing of the {k.replace('_', ' ')} yet; say what "
                                  f"it is before why it changes.")
            if not entry.get(k):
                entry[f"{k}_why"] = ""
    cast = {who: kept for who, e in now_["cast"].items() if (kept := {k: v for k, v in e.items() if v})}
    if its and any(cast.get(a.cast, {}).get(k) for k in continuity.FIELDS):
        check_named(data, "cast", [a.cast])
    new = {**{k: v for k, v in now_.items() if k != "cast" and v}, **({"cast": cast} if cast else {})}
    if new:
        sc["continuity"] = new
    else:
        sc.pop("continuity", None)
    said = ", ".join([f"{k.replace('_', ' ')} {v or '(cleared)'}" for k, v in given.items()]
                     + ([f"a new day {a.new_day}"] if a.new_day is not None else []))
    L.save(f"continuity of {sc['id']} set" + (f" for {a.cast}" if its else "") + f": {said}")
    print(f"continuity of {sc['id']} set" + (f" for {a.cast}" if its else "") + f": {said}")
    film = next((f for f in data["films"] if f["id"] == sc.get("film")), None)
    if film:
        for x in continuity.follow(film_scenes(data, film))[sc["id"]]["clashes"]:
            print(f"notice: {continuity.sentence(sc, x)}")
    return 0


def check_quick(L: Ledger, sc: dict) -> None:
    """The quick track holds only a scene whose current plan fits its limits."""
    plan = current(slot("scene", sc, "plan"))
    reasons = quick_problems(L, plan) if plan else []
    if reasons:
        raise UserError(f"scene {sc['id']} cannot go quick on plan {plan['v']}: " + "; ".join(reasons))


def set_track(L: Ledger, sc: dict, value: str) -> str:
    """The director's track switch; quick is held to the current plan's limits. Returns the log event."""
    if value == "quick":
        check_quick(L, sc)
    was = sc.get("track")
    sc["track"] = value
    sc["track_by"] = "director"  # approving a plan keeps it unless the plan contradicts it (track_on_approval)
    return f"scene {sc['id']} track {value}" + (f" (was {was})" if was and was != value else "")


def track_on_approval(L: Ledger, sc: dict, entry: dict) -> str | None:
    """An approved plan restores its own track, unless the director switched the track himself (`fp scene track`,
    `fp scene set --track`) to one this plan does not contradict. The only contradiction is quick on a plan over the
    quick limits. Returns a note when the director's track is kept or overruled."""
    tr = entry.get("track")
    if tr not in TRACKS or sc.get("track") == tr:
        return None
    mine = sc.get("track")
    if sc.get("track_by") == "director" and mine in TRACKS:
        reasons = quick_problems(L, entry) if mine == "quick" else []
        if not reasons:
            return f"note: track {mine} kept (the director's); plan {entry['v']} says Track: {tr}"
        sc["track"], sc["track_by"] = tr, "plan"
        return f"note: track {tr} from plan {entry['v']}: quick does not fit it ({'; '.join(reasons)})"
    sc["track"], sc["track_by"] = tr, "plan"
    return None


def _set_scene(L: Ledger, a, sc: dict):
    """fp scene <p> set <sid>: name, purpose, order, track, motion mode and note; only the flags given change."""
    events = []
    for key in ("name", "purpose"):
        value = getattr(a, key)
        if value is not None:
            value = free_text(value, f"the {key}", ABOUT_MAX)
            if key == "name" and not value:
                raise refusal("The scene's name is empty.")
            sc[key] = value
            events.append(f"{key} \"{value}\"")
    if a.order is not None:
        sc["order"] = a.order
        events.append(f"order {a.order}")
    if a.film is not None:  # a scene moves with its shots, jobs and takes: they are held inside it
        was, sc["film"] = sc.get("film"), find_film(L.data, a.film)["id"]
        events.append(f"film {sc['film']}" + (f" (was {was})" if was and was != sc["film"] else ""))
    if a.track is not None:
        events.append(set_track(L, sc, a.track).split(" ", 2)[2])
    if a.motion is not None or a.motion_note is not None:
        mo = motion(sc)
        if a.motion is not None:
            mo["mode"] = a.motion
        if a.motion_note is not None:
            mo["note"] = free_text(a.motion_note, "the motion note", ABOUT_MAX)
        sc["motion"] = mo
        events.append(f"motion {mo['mode']}" + (f" ({mo['note']})" if mo["note"] else ""))
    if not events:
        raise refusal(f"Nothing to change: give scene {sc['id']} at least one new value.",
                      "fields: --name, --purpose, --order, --film, --track, --motion, --motion-note")
    L.save(f"scene {sc['id']} set: " + ", ".join(events))
    print(f"scene {sc['id']} set: " + ", ".join(events))
    return 0


def _remove_scene(L: Ledger, sc: dict):
    """Only a scene that holds nothing: no version of any kind, no shot, no job, no sound, no spoken line, no flag."""
    held = [k for k, sl in [("plan", sc.get("plan") or {}), *(sc.get("artifacts") or {}).items()]
            if isinstance(sl, dict) and sl.get("versions")]
    held += [f"{len(sc[k])} {k}" for k in ("shots", "jobs") if sc[k]]
    held += ["sound"] if sc.get("audio") else []
    held += [f"{len(sc['lines'])} spoken line(s)"] if sc.get("lines") else []
    flagged = [x["id"] for x in L.data.get("flags") or [] if item_scene(x.get("item")) == sc["id"]]
    held += [f"flag(s) {', '.join(flagged)}"] if flagged else []
    if PANEL_MARK in os.environ and sc.get("continuity"):  # a turn may not rewrite it by removing the scene (E14)
        held.append("continuity")
    users = [f"library {x['id']}" for x in library_of(L.data) if sc["id"] in links(x, "scenes")]
    if held or users:
        raise refusal(f"Scene {sc['id']} holds {', '.join(held + users)}; only an empty scene is removed (retire its "
                      f"versions instead).", f"fp art {L.cli} {sc['id']} KIND retire vN --note ...")
    L.data["scenes"] = [x for x in L.data["scenes"] if x is not sc]
    L.save(f"scene {sc['id']} removed")
    print(f"scene {sc['id']} removed")
    return 0


def plan_track(f: Path, raw: bytes | None = None) -> str | None:
    """The `Track:` line of a plan file (quick | full | direct), read with beats_check's own pattern; None when absent,
    a warning when unreadable as a track. raw: what the file will hold, when the save itself writes it."""
    if raw is None and not f.is_file():
        return None
    m = sibling("beats_check").TRACK_LINE.search((raw or f.read_bytes()).decode("utf-8-sig", errors="replace"))
    if m and m.group(1).lower() in TRACKS:
        return m.group(1).lower()
    if m:
        print(f"warning: Track: {m.group(1)} in {f.name} is not {', '.join(TRACKS)}; track unchanged", file=sys.stderr)
    return None


def plan_check(L: Ledger, entry: dict):
    """(beats_check module, parsed plan, problems) for a registered plan version's file."""
    f = abs_path(L, entry["path"])
    if not f.is_file():
        return None, None, [f"plan file missing: {entry['path']}"]
    bc = sibling("beats_check")
    plan = bc.load_plan(f.read_text(encoding="utf-8-sig", errors="replace"))
    return bc, plan, bc.check(plan)[0]


def quick_problems(L: Ledger, entry: dict) -> list[str]:
    """Why a plan version cannot run on the quick track: over 15 s, over 4 shots, or more than one location named on
    its `Location:` header line (beats_check's own pattern and comma-separated parse, beats_check.location_names)."""
    bc, plan, problems = plan_check(L, entry)
    if plan is None or plan.parse_problems or not plan.shots:
        return problems or ["the plan has no shot table to check"]
    if not all(str(s["dur"]).isdigit() for s in plan.shots):
        return [f"plan fails beats_check: {problems[0]}" if problems else "a dur cell is not whole seconds"]
    total, shots, reasons = sum(int(s["dur"]) for s in plan.shots), len(plan.shots), []
    if total > bc.QUICK_MAX_SECONDS:
        reasons.append(f"it runs {total} s (quick allows {bc.QUICK_MAX_SECONDS} s)")
    if shots > bc.QUICK_MAX_SHOTS:
        reasons.append(f"it has {shots} shots (quick allows {bc.QUICK_MAX_SHOTS})")
    places = bc.location_names("\n".join(plan.head))
    if len(places) > 1:
        reasons.append(f"it names {len(places)} locations ({', '.join(places)}; quick allows one)")
    return reasons


def check_plan_approval(L: Ledger, sid: str, entry: dict) -> None:
    """The plan gate's audit: an approved plan passes beats_check, and one that says quick fits the quick limits."""
    _, _, problems = plan_check(L, entry)
    if problems:
        raise UserError(f"{sid} plan {entry['v']} fails beats_check; not approved\n"
                        + "\n".join(f"FAIL {x}" for x in problems))
    reasons = quick_problems(L, entry) if entry.get("track") == "quick" else []
    if reasons:
        raise UserError(f"{sid} plan {entry['v']} says Track: quick but " + "; ".join(reasons))


def previs_inputs(L: Ledger, kind: str, f: Path) -> dict | None:
    """A pre-vis version folder whose set was built from a location still holds match_frame.json (blender-previs) ->
    the version's inputs {"reference_image": <its `image_resolved`, stored like every ledger path: relative to the
    project folder when inside it, absolute otherwise>}; None for anything else."""
    mf = f / "match_frame.json"
    if kind != "previs" or not mf.is_file():
        return None
    try:
        data = json.loads(mf.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise UserError(f"{posix(mf)} is unparseable ({exc}); re-run blender-previs into a new version folder") from None
    image = data.get("image_resolved") if isinstance(data, dict) else None
    if not isinstance(image, str) or not image.strip():
        raise UserError(f"{posix(mf)} names no reference image ('image_resolved'); re-run blender-previs into a new "
                        "version folder")
    return {"reference_image": store_path(L, Path(image))}


def ref_line(entry: dict | None) -> str | None:
    """'ref: <still>' for a version built from a reference still (status, board)."""
    ref = ((entry or {}).get("inputs") or {}).get("reference_image")
    return f"ref: {ref}" if ref else None


def _register(L: Ledger, a, kind_type: str, obj: dict, kind: str, sc: dict):
    sl, raw = slot(kind_type, obj, kind), None
    if a.path == WORDS_FROM_CALL:
        if kind not in TEXT_KINDS:
            raise refusal(f"Only the words of a text are given with the call ({', '.join(TEXT_KINDS)}); any other version is a file.")
        raw, n = called_words().encode("utf-8"), next_vnum(sl)
        while (f := L.dir.resolve() / words_path(kind, n, obj["id"] if kind_type != PROJECT else None)).exists():
            n += 1  # a file that is there is never written over, registered or not
    else:
        f = need_version(L, kind, a.path)
        check_turn_file(L, kind, f)
    if kind_type in (PROJECT, "film") and kind in FILM_KINDS + ("song",) and f.suffix.lower() != ".md":
        raise UserError(f"a {kind} version is one markdown file (.md): {f.name}")
    inputs = previs_inputs(L, kind, f)
    if kind_type == "job" and job_grade(obj) == "draft":  # a draft is never on the ladder: nothing to be ahead of
        reason = None
        if a.out_of_order is not None:
            print(f"warning: job {oid(obj)} is a draft, off the ladder; --out-of-order not recorded", file=sys.stderr)
    else:
        reason = order_guard(L, sc, RUNG[kind], f"{oid(obj)} {kind}", a.out_of_order)
    note = "; ".join(x for x in (a.note, reason) if x)
    entry = new_version(L, sl, f, note=note, parent=getattr(a, "parent", None), raw=raw)
    if note and PANEL_MARK in os.environ:  # a desk turn wrote this note: never shown as the director's
        entry["note_by"] = "claude"
    if inputs:
        entry["inputs"] = inputs
    events = [f"{oid(obj)} {kind} {entry['v']} registered: {entry['path']}" + (f" ({note})" if note else "")
              + (f"; {ref_line(entry)}" if inputs else "")]
    tr = plan_track(f, raw) if kind == "plan" else None
    if tr:  # the latest plan sets the scene's track; approving a plan version restores that version's track
        entry["track"] = tr
        if obj.get("track") != tr:
            events.append(f"scene {oid(obj)} track {tr} (from plan {entry['v']})")
        obj["track"] = tr
        obj["track_by"] = "plan"
    L.save(*events, writes=[(entry["path"], raw)] if raw is not None else [])
    print(f"{oid(obj)} {kind} {entry['v']} registered (pending): {entry['path']}" + (f"; track {tr}" if tr else "")
          + (f"; {ref_line(entry)}" if inputs else "") + (f"; {reason}" if reason else ""))


def cmd_plan(a):
    L = Ledger(a.project).load()
    sc = find_scene(L.data, a.sid)
    _register(L, a, "scene", sc, "plan", sc)


def cmd_art(a):
    L = Ledger(a.project).load()
    kind_type, obj, sc = resolve_scope(L.data, a.scope)
    kind_type, obj = scope_owner(L.data, a, kind_type, obj, a.kind)
    if a.file is not None and a.op != "amend":
        raise refusal("A text file is named only when a version is edited in place.")
    if a.base is not None and a.op != "amend":
        raise refusal("The text a version held before is named only when it is edited in place.")
    if a.expect is not None and a.op != "remove":
        raise refusal("The versions expected are named only when versions are removed.")
    if a.rest is not None and a.op != "show":
        raise refusal("The rest of a text is asked for only when it is shown.")
    if a.op == "retire":
        return _retire(L, a, kind_type, obj, a.kind)
    if a.op in ("amend", "remove"):
        return (_amend if a.op == "amend" else _remove)(L, a, kind_type, obj, a.kind)
    if a.op == "show":
        return _show(L, slot(kind_type, obj, a.kind), a.kind, a.path, a.rest)
    _register(L, a, kind_type, obj, a.kind, sc)


def _retire(L: Ledger, a, kind_type: str, obj: dict, kind: str):
    """Take a version off the ladder as history without a verdict: verdict `retired` (the old one kept in
    `retired_from`), a note saying why. A retired current version hands `current` to the approved version, if any."""
    if not a.note:
        raise refusal("Retiring a version needs a note saying why it is history.")
    if a.parent or a.out_of_order is not None:
        raise refusal("A parent version and working ahead apply when a version is added, not when it is retired.")
    sl = slot(kind_type, obj, kind)
    entry = get_version(sl, norm_v(a.path))
    if entry.get("verdict") == "retired":
        raise UserError(f"{oid(obj)} {kind} {entry['v']} is already retired")
    entry["retired_from"] = entry.get("verdict")
    entry["verdict"] = "retired"
    add_note(entry, a.note, None, "claude")
    if sl.get("current") == entry["v"]:
        live = [x for x in sl["versions"] if x.get("verdict") == "approved"]
        sl["current"] = max(live, key=lambda x: vnum(x["v"]))["v"] if live else None
    L.save(f"{oid(obj)} {kind} {entry['v']} retired (was {entry['retired_from']}): {a.note}")
    print(f"{oid(obj)} {kind} {entry['v']} retired (was {entry['retired_from']}); current {sl['current'] or '-'}")


CHANGED_SINCE = "This version changed since you opened it; reopen it."


SHOW_PART = 20_000  # characters of a text a desk turn is shown at once: under fp_mcp.MAX_OUT, so nothing is cut


def _show(L: Ledger, sl: dict, kind: str, v: str, rest: str | None = None):
    """A text version's words under the mark that names them: what an edit in place gives back as its --base. A desk turn
    gets a long text in parts, each ending with the mark that asks for the next, and the base only with the last: it
    rewrites a text it has read whole, and one that changed between two parts is read again."""
    entry = get_version(sl, norm_v(v))
    f = abs_path(L, entry["path"])
    if f.suffix.lower() not in (".md", ".txt"):
        raise UserError(f"{kind} {entry['v']} is not a text")
    if not f.is_file():
        raise UserError(f"the file of {kind} {entry['v']} is missing: {entry['path']}")
    raw = f.read_bytes()
    sha, words = hashlib.sha1(raw).hexdigest(), _utf8(raw, f"the file of {kind} {entry['v']}")
    parts, about = [], f"{kind} {entry['v']} {entry.get('verdict')}: {entry['path']}"
    while PANEL_MARK in os.environ and len(words) > SHOW_PART:
        cut = words.rfind("\n", 0, SHOW_PART) + 1 or words.rfind(" ", 0, SHOW_PART) + 1 or SHOW_PART
        parts.append(words[:cut])
        words = words[cut:]
    parts.append(words)
    marks = [hashlib.sha1(f"{sha} {i}".encode()).hexdigest()[:12] for i in range(len(parts))]
    if rest is not None and rest not in marks[1:]:
        raise refusal("This text changed since its last part was shown; read it again from the start.",
                      f"fp art {L.cli} SCOPE {kind} show {entry['v']}")
    i = marks.index(rest) if rest is not None else 0
    print((f"base {sha}  ({about})" if i == len(parts) - 1 else f"part {i + 1} of {len(parts)}  ({about})") + "\n")
    print(parts[i])
    if i < len(parts) - 1:
        print(f"(part {i + 1} of {len(parts)} ends here{'' if parts[i].endswith(chr(10)) else ', in the middle of a line'}. "
              f"The base comes with the last part. The next one: show {entry['v']} --rest {marks[i + 1]})")


def check_text_kind(kind: str) -> None:
    """The versions that may be edited in place or removed: the idea's (story), the script's, the song brief's."""
    if kind not in KINDS[PROJECT]:
        raise refusal("Only the idea, the script and the song brief are edited in place or removed; any other version "
                      "has gates that run on its approval, so register a new one or retire it.")


def check_amend(L: Ledger, kind: str, sl: dict, v: str) -> None:
    """A version whose words may be written over in its own file: the current one, not history, its file there, inside
    the project and named by nothing else."""
    check_text_kind(kind)
    entry, root = get_version(sl, v), L.dir.resolve()
    if entry.get("verdict") == "retired":
        raise UserError(f"{kind} {v} is retired: history is not edited")
    if v != sl.get("current"):
        raise UserError(f"only the current version is edited in place (current {sl.get('current') or '-'}): "
                        f"save {v} as a new version instead")
    target = abs_path(L, entry["path"]).resolve()
    if not target.is_relative_to(root):
        raise UserError(f"the file of {kind} {v} is not inside the project")
    if not target.is_file():
        raise UserError(f"the file of {kind} {v} is missing: {entry['path']}")
    if reads_as_key(target.name):
        raise UserError(f"the name of {entry['path']} reads as a key, so its words would not be kept: save a new version "
                        "instead")
    if _in_use(L, target, _named_paths(L, but=entry)):
        raise UserError(f"another registered entry or a setting of this world names {entry['path']}, or a folder that "
                        "holds it: save a new version instead")


def check_remove(kind: str, sl: dict, gone: list[dict], every: bool) -> None:
    """The versions that may be removed with their files: any but the current one, or every one there is. A revert only
    takes a version off the list and leaves its file, so ledger_problems has nothing to ask here."""
    check_text_kind(kind)
    if not gone:
        raise UserError("nothing to remove")
    if not every and any(x["v"] == sl.get("current") for x in gone):
        raise UserError(f"{kind} {sl['current']} is the current version: it is not removed")


def _text_versions(a, kind_type: str, obj: dict, kind: str) -> dict:
    """The slot an edit in place or a removal is about."""
    check_text_kind(kind)
    if a.parent or a.out_of_order is not None:
        raise refusal("A parent version and working ahead apply when a version is added.")
    return slot(kind_type, obj, kind)


# keys of the ledger that hold words, names or ids: a lone word under one of them (a flag on the item `story`, a film
# titled Story) is not the folder of that name. Under any other key it is taken for a folder, so a file is kept rather
# than deleted. A string with a slash, or one that is the file itself, is a path under every key.
WORD_KEYS = {"about", "action", "angle", "background", "beat", "beats", "by", "cast", "cause", "colour", "cut_out",
             "film", "grade", "height", "id", "injuries", "injuries_why", "intent", "item", "kind", "label", "location",
             "locations", "mode", "model", "move", "name", "note", "owner", "project", "prompt", "props", "props_why",
             "purpose", "role", "route", "scene_props",
             "scene_props_why", "scenes", "shots", "size", "source", "state", "status", "surface", "tags", "target", "text", "time", "time_why", "title",
             "track", "verdict", "wardrobe", "wardrobe_why", "what", "who", "words"}


def _named_paths(L: Ledger, but: dict | None = None) -> tuple[set[str], set[str]]:
    """Every path the ledger names, resolved: (as a file, as a folder). Every string counts, whatever its key, so a new
    field that holds a path needs no change here; only the entry `but` and the log (what happened, not what is used)
    are left out. A path as typed may start at the project or at the workspace."""
    texts: dict[str, bool] = {}  # text -> whether it is only ever a lone word under a key of WORD_KEYS

    def walk(x, key: str = "") -> None:
        if isinstance(x, str):
            if x.strip() and "\n" not in x:
                texts[x] = texts.get(x, True) and key in WORD_KEYS and "/" not in x and "\\" not in x
        elif isinstance(x, dict):
            if x is not but:
                for k, y in x.items():
                    walk(y, k)
        elif isinstance(x, list):
            for y in x:
                walk(y, key)

    for k, x in L.data.items():
        if k != "log":
            walk(x, k)
    files, folders = set(), set()
    for text, word in texts.items():
        for base in (L.dir.resolve(), ROOT):
            p = base / text
            try:
                # a text that starts with two slashes reads as a network share: taken as written, never looked up
                p = os.path.normcase(os.path.normpath(p) if text.startswith(("//", "\\\\")) else str(p.resolve()))
            except (OSError, ValueError, RuntimeError):
                continue  # not a path this system can have
            files.add(p)
            if not word:
                folders.add(p)
    return files, folders


def _in_use(L: Ledger, f: Path, named: tuple[set[str], set[str]]) -> bool:
    """Whether the file `f` is among the paths of _named_paths, itself or by a folder of the project that holds it."""
    root = L.dir.resolve()
    return os.path.normcase(str(f)) in named[0] or any(
        os.path.normcase(str(p)) in named[1] for p in f.parents if p != root and p.is_relative_to(root))


def _utf8(raw: bytes, what: str) -> str:
    """A text file's words, without a byte order mark and with one kind of line end."""
    try:
        return raw.decode("utf-8-sig").replace("\r\n", "\n")
    except UnicodeDecodeError:
        raise UserError(f"{what} is not UTF-8 text")


def _swap(target: Path, raw: bytes, new: bool = False) -> None:
    """Write a file whole: beside it, then swapped in. new: only where there is none, never over one that came since."""
    tmp = target.with_name(f".amend-{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_bytes(raw)
        if not new:
            _retry(lambda: os.replace(tmp, target), 10.0)
        elif os.name == "nt":
            os.rename(tmp, target)  # refuses a name that is taken
        else:
            os.link(tmp, target)
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)


WORDS_FROM_CALL = "-"  # in place of a file: the words come with the command (standard input)
WORDS_MAX = 200_000


TEXT_KINDS = ("story", "script", "song", "beats", "plan", "prompt")  # the versions that are words
TURN_FILES = ("notes.md", "notes/**/*.md")  # all a desk turn's own file tools write in a world; never a version (check_turn_file)


def words_path(kind: str, n: int, owner: str | None = None) -> str:
    """Where version n of a text is written (pipelines/film/references/folder-layout.md). owner: the film of an idea or a
    script (None: the world's own), the scene of beats or a plan, the job of a prompt."""
    if kind == "prompt":
        return f"jobs/{owner}/prompt.txt" if n == 1 else f"jobs/{owner}/prompt_v{n}.txt"
    if kind in ("beats", "plan"):
        return f"scenes/{owner}/{kind}_v{n:03d}.md"
    return f"story/{owner + '/' if owner else ''}{kind}_v{n:03d}.md"


def called_words() -> str:
    """The words given with the command itself: how a desk turn gives every text version, so it writes no file that the
    director may be saving to."""
    if sys.stdin is None or sys.stdin.isatty():
        raise refusal("The words are missing: give them with the command.", "fp art ... - < FILE")
    words = _utf8(sys.stdin.buffer.read(), "the text")
    if not words.strip():
        raise UserError("the new text is empty")
    if len(words) > WORDS_MAX:
        raise UserError(f"the new text is longer than {WORDS_MAX} characters")
    return words


def check_turn_file(L: Ledger, kind: str, f: Path) -> None:
    """A desk turn registers no file that a turn can write to (TURN_FILES) as a text version, so none writes over one."""
    if PANEL_MARK in os.environ and kind in TEXT_KINDS and (
            f == (L.dir / "notes.md").resolve() or f.is_relative_to((L.dir / "notes").resolve())):
        raise refusal("A turn gives the words of a new version with the call itself, not as one of its notes.",
                      f"fp art {L.cli} SCOPE {kind} add {WORDS_FROM_CALL}   (the words in `text`)")


def _amend(L: Ledger, a, kind_type: str, obj: dict, kind: str):
    """Write new words over the current version's own file (Ledger.save keeps the old ones). A file they come from is read
    and left, whoever wrote it. A desk turn edits only a version that waits on a verdict (panel_refusal says the same
    before the lock)."""
    sl = _text_versions(a, kind_type, obj, kind)
    if a.file is None:
        raise refusal("Editing in place needs the version and the file that holds the new text.",
                      f"fp art {L.cli} SCOPE {kind} amend vN FILE   ({WORDS_FROM_CALL}: the words come with the command)")
    entry = get_version(sl, norm_v(a.path))
    v, who, was = entry["v"], actor(), entry.get("verdict")
    check_amend(L, kind, sl, v)
    if PANEL_MARK in os.environ and was != "pending":
        raise refusal(f"{v} is {was}: a turn edits in place only a version that waits on a verdict. Write a new version.")
    if PANEL_MARK in os.environ and a.base is None:
        raise refusal("A turn's edit in place names the words it read (--base): the director may have edited them since.",
                      f"fp art {L.cli} SCOPE {kind} show {v}   (it gives the base with the words)")
    target = abs_path(L, entry["path"]).resolve()
    old = target.read_bytes()
    if a.file == WORDS_FROM_CALL:
        new = called_words()
        new = (new.replace("\n", "\r\n") if b"\r\n" in old else new).encode("utf-8")
    else:
        source = need_file(L, a.file)
        if not source.is_relative_to(L.dir.resolve()):
            raise UserError("the file with the new text must be inside the project")
        new = source.read_bytes()
    old_sha, new_sha = (hashlib.sha1(x).hexdigest() for x in (old, new))
    if a.base is not None and a.base.strip().lower() != old_sha:  # the file's own, not the one registered: a file can
        raise refusal(CHANGED_SINCE)                              # be written over without the ledger knowing
    words = _utf8(new, "the new text")
    if not words.strip():
        raise UserError("the new text is empty")
    if words == _utf8(old, f"the file of {kind} {v}"):
        raise UserError("nothing changed")
    entry["sha1"], entry["bytes"] = new_sha, len(new)
    entry["edited"], entry["edited_by"] = now(), who
    if was == "rejected":
        entry["verdict"] = "pending"
    if a.note:
        add_note(entry, a.note, None, who)
    L.save(f"{oid(obj)} {kind} {v} amended by {who} (was {was}; sha1 {old_sha[:8]} -> {new_sha[:8]}, "
           f"{len(old)} -> {len(new)} bytes): {entry['path']}", writes=[(entry["path"], new)])
    print(f"{oid(obj)} {kind} {v} amended ({entry['verdict']}): {entry['path']}")


KEPT = ("still used elsewhere", "outside the project", "it could not be deleted",  # why a removed version's file stays
        "its name reads as a key, so no copy of it is made")
KEPT_LINE = re.compile(rf"kept (v\d+) \(({'|'.join(KEPT)})\): (.+)")  # one stdout line per file kept; the desk reads it


def _remove(L: Ledger, a, kind_type: str, obj: dict, kind: str):
    """Take versions out of the ledger and delete their files, which the save copies to the backups first: with no copy
    nothing goes. The current version stays, unless all of them go. A file that stays is said, with why (KEPT_LINE)."""
    sl = _text_versions(a, kind_type, obj, kind)
    if a.note:
        raise refusal("A removed version takes no note.")
    cur = sl.get("current")
    expect = None if a.expect is None else {norm_v(x) for x in a.expect.split(",") if x.strip()}
    if a.path in ("older", "all"):
        gone = [x for x in sl["versions"] if a.path == "all" or (cur and vnum(x["v"]) < vnum(cur))]
    else:
        gone = [get_version(sl, norm_v(a.path))]
    check_remove(kind, sl, gone, a.path == "all")
    if expect is not None and expect != {x["v"] for x in gone}:
        raise refusal("The versions changed since this was shown; look again.")
    sl["versions"] = [x for x in sl["versions"] if x not in gone]
    if a.path == "all":
        sl["current"] = None
    number_gone(sl, max(vnum(x["v"]) for x in gone))
    named = _named_paths(L)
    L.save(*(f"{oid(obj)} {kind} {x['v']} removed by {actor()} (was {x.get('verdict')}): {x.get('path')}" for x in gone),
           deletes=[x["path"] for x in gone if x.get("path") and not _stays(L, abs_path(L, x["path"]).resolve(), named)])
    for x in gone:
        print(f"{oid(obj)} {kind} {x['v']} removed")
        why = _delete_file(L, abs_path(L, x["path"]).resolve(), named) if x.get("path") else None
        if why:
            print(f"kept {x['v']} ({why}): {x['path']}")


def _stays(L: Ledger, f: Path, named: tuple[set[str], set[str]]) -> str | None:
    """Why a removed version's file is not deleted (one of KEPT), None when it is."""
    if not f.is_relative_to(L.dir.resolve()):
        return KEPT[1]
    if f == L.path.resolve() or _in_use(L, f, named):
        return KEPT[0]
    return KEPT[3] if reads_as_key(f.name) else None


def _delete_file(L: Ledger, f: Path, named: tuple[set[str], set[str]]) -> str | None:
    """Delete a removed version's file; why it stays (one of KEPT) when it does. A file already gone is no news."""
    if not f.exists():
        return None
    why = _stays(L, f, named)
    if why:
        return why
    try:
        _retry(lambda: f.unlink(missing_ok=True), 3.0)
    except OSError:
        return KEPT[2]
    return None


def new_shot(shot_id: str) -> dict:
    return {"id": shot_id, "range_s": None, "beat": None, "size": None, "angle": None, "move": None,
            "location": None, "cast": [], "action": None, "cut_out": None, "keyframe_candidate": False,
            "artifacts": {"board": empty_slot(), "paint": empty_slot()}, "status": "new"}


def cmd_shots(a):
    L = Ledger(a.project).load()
    sc = find_scene(L.data, a.sid)
    src = need_file(L, a.shotlist)
    text = src.read_text(encoding="utf-8-sig")
    parse = parse_cutlist if src.suffix.lower() == ".json" else (
        parse_plan_shots if PLAN_HEADER.search(text) else parse_shotlist)
    rows, warnings = parse(text)
    if not rows:
        raise UserError(f"no shot rows in {posix(src)}")
    boards = {}
    if a.boards_dir:
        d = locate(L, a.boards_dir, "dir")
        if d is None:
            raise UserError(f"boards dir not found: {a.boards_dir}")
        for r in rows:
            hits = sorted(d.glob(f"{r['nn']}_*.png"))
            if len(hits) > 1:
                raise UserError(f"more than one board for shot {r['nn']}: {', '.join(h.name for h in hits)}")
            if hits:
                boards[r["nn"]] = hits[0]
            else:
                warnings.append(f"shot {r['nn']}: no {r['nn']}_*.png in {posix(d)}")
    for r in rows:
        check_id(L.data, f"{sc['id']}_{r['nn']}", "shot", sc)
    created = updated = registered = 0
    for r in rows:
        sid = f"{sc['id']}_{r['nn']}"
        shot = next((x for x in sc["shots"] if x["id"] == sid), None)
        if shot is None:
            shot = new_shot(sid)
            sc["shots"].append(shot)
            keep_numbers(L.data)  # its board is registered in this same save
            created += 1
        else:
            updated += 1
        shot.update(r["fields"])
        if r["nn"] in boards:
            sl = slot("shot", shot, "board")
            sha = facts(boards[r["nn"]])[0]
            if any(x.get("sha1") == sha for x in sl["versions"]):
                continue
            note = f"shotlist import: {store_path(L, src)}" if not sl["versions"] else "re-import: board file changed"
            new_version(L, sl, boards[r["nn"]], note=note)
            registered += 1
    L.save(f"shots import {sc['id']}: {created} new, {updated} updated, {registered} boards registered "
           f"from {store_path(L, src)}")
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    print(f"{sc['id']}: {created} shots new, {updated} updated, {registered} boards registered")


def cmd_shot(a):
    L = Ledger(a.project).load()
    sc = find_scene(L.data, a.sid)
    shot = next((x for x in sc["shots"] if x["id"] == a.shot_id), None)
    if a.op in ("set", "remove") and shot is None:
        raise UserError(f"scene {sc['id']} has no shot {a.shot_id}")
    if a.op == "remove":
        held = [k for k in KINDS["shot"] if slot("shot", shot, k)["versions"]]
        jobs = [jb["id"] for jb in sc["jobs"] if a.shot_id in (jb.get("shots") or [])]
        if held or jobs:
            raise UserError(f"shot {a.shot_id} has " + "; ".join(
                ([f"{', '.join(held)} versions"] if held else []) + ([f"jobs {', '.join(jobs)}"] if jobs else []))
                + "; only a shot with no versions, in no job, is removed")
        sc["shots"] = [x for x in sc["shots"] if x is not shot]
        L.save(f"shot {a.shot_id} removed from {sc['id']}")
        print(f"shot {a.shot_id} removed from {sc['id']}")
        return 0
    if a.op == "add":
        check_id(L.data, a.shot_id, "shot", sc)
        if a.range is None:
            raise UserError(f"Shot {a.shot_id} needs a time range (where it starts and ends in seconds) to be added.\n"
                            f"fp shot {L.cli} {sc['id']} add {a.shot_id} --range A B")
    changed = []
    if a.range is not None:
        lo, hi = a.range
        if lo < 0 or hi < lo:
            raise refusal("The time range must start at 0 s or later and end no earlier than it starts.")
    created = shot is None
    if created:
        shot = new_shot(a.shot_id)
        sc["shots"].append(shot)
    if a.range is not None:
        shot["range_s"] = [num(lo), num(hi)]
        changed.append("range")
    for key in ("beat", "beats", "size", "angle", "height", "move", "location", "action", "intent", "cut_out"):
        if getattr(a, key) is not None:
            shot[key] = getattr(a, key) or None  # "" clears the field
            changed.append(key)
    if a.lens is not None:
        if a.lens <= 0:
            raise refusal("The lens is a focal length in millimetres, above 0.")
        shot["lens"] = num(a.lens)
        changed.append("lens")
    if a.cast is not None:
        shot["cast"] = name_list(a.cast)
        changed.append("cast")
    if a.keyframe is not None:
        shot["keyframe_candidate"] = a.keyframe == "on"
        changed.append("keyframe")
    if a.op == "set" and not changed:
        raise refusal(f"Nothing to change: give shot {a.shot_id} at least one new value.",
                      f"fp shot {L.cli} {sc['id']} set {a.shot_id} --size ...")
    what = "added" if created else ("set: " + ", ".join(changed) if a.op == "set" else "updated")
    L.save(f"shot {a.shot_id} {what}")
    print(f"shot {a.shot_id} {what}")


def cmd_review(a):
    L = Ledger(a.project).load()
    kind_type, obj, _ = resolve_scope(L.data, a.scope)
    kind_type, obj = scope_owner(L.data, a, kind_type, obj, a.kind)
    sl = slot(kind_type, obj, a.kind)
    entry = get_version(sl, norm_v(a.v))
    if a.t is not None and not a.note:
        raise UserError("--t anchors a --note; give the note too")
    if a.seen is not None and a.seen.strip().lower() != words_mark(L.dir, entry):
        raise refusal(CHANGED_SINCE)
    verdict = "approved" if a.verdict == "approve" else "rejected"
    if verdict == "approved" and kind_type == "scene" and a.kind == "plan":
        check_plan_approval(L, oid(obj), entry)
    sup = decide(sl["versions"], entry, verdict)
    if verdict == "approved":
        sl["current"] = entry["v"]
        if a.kind == "plan":
            kept = track_on_approval(L, obj, entry)
            if kept:
                print(kept, file=sys.stderr)
    if a.note:
        add_note(entry, a.note, a.t, "director")
    tail = f"; superseded {', '.join(x['v'] for x in sup)}" if sup else ""
    L.save(f"{oid(obj)} {a.kind} {entry['v']} {verdict}" + (f": {a.note}" if a.note else "") + tail)
    print(f"{oid(obj)} {a.kind} {entry['v']} {verdict}{tail}; current {sl['current']}")


def cmd_note(a):
    L = Ledger(a.project).load()
    kind_type, obj, _ = resolve_scope(L.data, a.scope)
    rest = a.target
    kind_type, obj = scope_owner(L.data, a, kind_type, obj, rest[0] if len(rest) == 2 else None)
    if not rest:
        target, what = obj, oid(obj)
    elif len(rest) == 2 and rest[0] == "take":
        if kind_type != "job":
            raise UserError(f"{a.scope} is a {kind_type}; takes belong to jobs")
        target = find_take(obj, rest[1])
        what = f"{oid(obj)} take {target['n']}"
    elif len(rest) == 2:
        target = get_version(slot(kind_type, obj, rest[0]), norm_v(rest[1]))
        what = f"{oid(obj)} {rest[0]} {target['v']}"
    else:
        raise refusal("Say what the note is on: a version (its kind and number) or a take (its number).",
                      f"fp note {L.cli} SCOPE [KIND vN | take N] --text ...")
    add_note(target, a.text, a.t, a.by)
    at = f" at {num(a.t)} s" if a.t is not None else ""
    L.save(f"note on {what}{at} by {a.by}: {a.text}")
    print(f"note added to {what}{at}")


def audio_range(name: str, value: float, lo: float, hi: float, unit: str) -> float:
    if not lo <= value <= hi:
        raise UserError(f"{name} must be from {num(lo)} to {num(hi)} {unit}: {num(value)}")
    return value


def audio_label(text: str) -> str:
    if any(unicodedata.category(ch) == "Cc" for ch in text):
        raise UserError("label holds a control character")
    label = " ".join(text.split())
    if not label:
        raise UserError("label is empty")
    if len(label) > AUDIO_LABEL_MAX:
        raise UserError(f"label is too long: keep it under {AUDIO_LABEL_MAX} characters")
    return label


def cmd_audio(a):
    L = Ledger(a.project).load()
    sc = find_scene(L.data, a.sid)
    entries = sc.get("audio") or []
    if a.op == "list":
        if not entries:
            print(f"no audio on {sc['id']}")
        for x in entries:
            print(f"{x['id']} {x.get('kind')} \"{x.get('label')}\" at {num(x.get('at_s') or 0)} s, "
                  f"skip {num(x.get('in_s') or 0)} s, gain {num(x.get('gain_db') or 0)} dB"
                  f"{', muted' if x.get('mute') else ''}: {x.get('path')}")
        return 0
    if a.op == "add":
        if not a.target:
            raise refusal("Name the sound file to add.",
                          f"fp audio {L.cli} {sc['id']} add PATH --kind song|voice|sfx [--label T] [--at SEC]")
        if a.kind not in AUDIO_KINDS:
            raise refusal(f"Say what kind of sound it is: {', '.join(AUDIO_KINDS)}.")
        if a.mute is not None:
            raise refusal("A sound is muted after it is added, not while adding it.")
        made_from = None
        if a.line is not None:
            if a.kind != "voice":
                raise refusal("Only a voice sound is made from a spoken line.")
            ln = find_line(sc, a.line)
            made_from = {"line": ln["id"], "text_sha1": text_sha1(ln["text"]),
                         "voice_id": voice_id(a.voice_id) if a.voice_id else line_voice(L.data, ln),
                         "model": free_text(a.model, "the voice model", 120) or None if a.model else None}
        elif a.voice_id is not None or a.model is not None:
            raise refusal("A voice and a voice model are recorded only for a sound made from a spoken line.")
        f = need_file(L, a.target)
        if f.suffix.lower() not in AUDIO_EXT:
            raise UserError(f"{f.name} is not a sound file ({', '.join(AUDIO_EXT)})")
        at = audio_range("The start", a.at_s or 0.0, *AUDIO_AT, "s")
        skip = audio_range("The skip into the file", a.in_s or 0.0, *AUDIO_IN, "s")
        gain = audio_range("The gain", a.gain_db or 0.0, *AUDIO_GAIN, "dB")
        label = audio_label(a.label if a.label is not None else f.stem[:AUDIO_LABEL_MAX])
        issued = [int(m.group(1)) for x in entries if (m := re.fullmatch(r"a(\d+)", x["id"]))]
        n = max([sc.get("audio_seq") or 0, *issued]) + 1  # the highest number ever issued: a removed id is not reused
        sha, size, _ = facts(f)
        entry = {"id": f"a{n:02d}", "kind": a.kind, "path": store_path(L, f), "label": label, "at_s": num(at),
                 "in_s": num(skip), "gain_db": num(gain), "mute": False, "sha1": sha, "bytes": size, "date": now()}
        if made_from:
            entry["made_from"] = made_from
        sc["audio"] = [*entries, entry]
        sc["audio_seq"] = n
        done = (f"audio {entry['id']} added to {sc['id']}: {a.kind} \"{label}\" at {num(at)} s"
                + (f", from line {made_from['line']}" if made_from else ""))
        L.save(done)
        print(done)
        return 0
    if not a.target:
        raise refusal("Name the sound.", f"fp audio {L.cli} {sc['id']} {a.op} aNN" + (" [--label T] [--at SEC] [--in SEC] "
                                                                                "[--gain DB] [--mute on|off]" if a.op == "set" else ""))
    entry = next((x for x in entries if x["id"] == a.target), None)
    if entry is None:
        raise UserError(f"scene {sc['id']} has no audio {a.target} (have: {', '.join(x['id'] for x in entries) or 'none'})")
    if a.op == "remove":
        sc["audio"] = [x for x in entries if x is not entry]
        done = f"audio {entry['id']} removed from {sc['id']}: {entry.get('kind')} \"{entry.get('label')}\" (the file stays)"
        L.save(done)
        print(done)
        return 0
    if a.kind is not None:
        raise refusal("A sound's kind is fixed when it is added.")
    if a.line is not None or a.voice_id is not None or a.model is not None:
        raise refusal("The spoken line, voice and voice model are recorded when the sound is added.")
    if all(v is None for v in (a.label, a.at_s, a.in_s, a.gain_db, a.mute)):
        raise refusal(f"Nothing to change: give sound {entry['id']} at least one new value.",
                      "fields: --label, --at, --in, --gain, --mute")
    if a.label is not None:
        entry["label"] = audio_label(a.label)
    if a.at_s is not None:
        entry["at_s"] = num(audio_range("The start", a.at_s, *AUDIO_AT, "s"))
    if a.in_s is not None:
        entry["in_s"] = num(audio_range("The skip into the file", a.in_s, *AUDIO_IN, "s"))
    if a.gain_db is not None:
        entry["gain_db"] = num(audio_range("The gain", a.gain_db, *AUDIO_GAIN, "dB"))
    if a.mute is not None:
        entry["mute"] = a.mute == "on"
    done = (f"audio {entry['id']} set on {sc['id']}: {entry['kind']} \"{entry['label']}\" at {num(entry['at_s'])} s, "
            f"skip {num(entry['in_s'])} s, gain {num(entry['gain_db'])} dB" + (", muted" if entry["mute"] else ""))
    L.save(done)
    print(done)
    return 0


# --------------------------------------------------------------------------- spoken lines (Part 11.1)
LINE_TEXT_MAX = 2000
NARRATOR = "narrator"
VOICE_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")


def voice_id(value: str) -> str:
    v = value.strip()
    if not VOICE_ID_RE.fullmatch(v):
        raise UserError(f"bad voice id '{value}': letters, digits, - and _ (the provider's voice id)")
    return v


def find_line(sc: dict, lid: str) -> dict:
    line = next((x for x in sc.get("lines") or [] if x["id"] == lid), None)
    if line is None:
        have = ", ".join(x["id"] for x in sc.get("lines") or []) or "none"
        raise UserError(f"scene {sc['id']} has no line {lid} (have: {have})")
    return line


def check_speaker(data, name: str, how: str | None = None) -> None:
    if name != NARRATOR and name not in (data["bible"].get("cast") or {}):
        raise refusal(f"The speaker {name or '(nothing)'} is neither a cast member nor the {NARRATOR}; add them to the "
                      f"cast first.", how)


def line_voice(data, line: dict) -> str | None:
    """The voice a line is spoken with: its own override, else its speaker's cast voice (the narrator has none)."""
    if line.get("voice_id"):
        return line["voice_id"]
    return ((data["bible"].get("cast") or {}).get(line.get("who")) or {}).get("voice_id")


def text_sha1(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def line_sounds(sc: dict, lid: str) -> list[dict]:
    return [x for x in sc.get("audio") or [] if (x.get("made_from") or {}).get("line") == lid]


def sound_is_current(data, line: dict, sound: dict) -> bool:
    mf = sound.get("made_from") or {}
    return mf.get("text_sha1") == text_sha1(line["text"]) and mf.get("voice_id") == line_voice(data, line)


def line_counts(data, sc: dict) -> tuple[int, int]:
    """(lines, lines with a current sound: one placed sound made from the line's text and voice as they are now)."""
    lines = sc.get("lines") or []
    return len(lines), sum(1 for ln in lines if any(sound_is_current(data, ln, x) for x in line_sounds(sc, ln["id"])))


def cmd_line(a):
    """fp line <p> <sid> add --who N --text T [--voice-id ID] [--at SEC] [--note T] [--pos k] | set <lNN> [...] |
    remove <lNN> [--keep-audio] | list [--json]: the scene's spoken lines, in order."""
    L = Ledger(a.project).load()
    data, sc = L.data, find_scene(L.data, a.sid)
    lines = list(sc.get("lines") or [])
    fields = ("who", "text", "voice_id", "at_s", "note")
    if a.op == "list":
        if a.lid or any(getattr(a, k) is not None for k in fields) or a.pos is not None or a.keep_audio:
            raise refusal("Listing lines takes no line or field.", f"fp line {L.cli} {sc['id']} list [--json]")
        if a.json:
            print(json.dumps(lines, indent=2, ensure_ascii=False))
            return 0
        if not lines:
            print(f"no lines on {sc['id']}")
        for ln in lines:
            v = line_voice(data, ln)
            cur = any(sound_is_current(data, ln, x) for x in line_sounds(sc, ln["id"]))
            print(f"{ln['id']} {ln['who']}" + (f" at {num(ln['at_s'])} s" if ln.get("at_s") is not None else "")
                  + f" [voice {v or 'none'}{', sound current' if cur else ''}]: {ln['text']}"
                  + (f" | note {ln['note']}" if ln.get("note") else ""))
        return 0
    if a.json:
        raise refusal("The JSON form is for the list only.")
    if a.op != "remove" and a.keep_audio:
        raise refusal("Keeping the placed sound applies when a line is removed.")

    def who(value):
        name = value.strip()
        check_speaker(data, name, f"fp cast {L.cli} add NAME")
        return name

    def apply(ln):
        if a.who is not None:
            ln["who"] = who(a.who)
        if a.text is not None:
            text = free_text(a.text, "the line", LINE_TEXT_MAX)
            if not text:
                raise refusal("The line is empty: a line is the words spoken.")
            ln["text"] = text
        if a.voice_id is not None:
            ln["voice_id"] = voice_id(a.voice_id) if a.voice_id.strip() else None
        if a.at_s is not None:
            try:
                at = None if a.at_s.strip() == "" else finite(a.at_s)
            except argparse.ArgumentTypeError as e:
                raise refusal(f"The line's time '{a.at_s}' is not a number.")
            ln["at_s"] = None if at is None else num(audio_range("The line's time", at, *AUDIO_AT, "s"))
        if a.note is not None:
            ln["note"] = free_text(a.note, "the note", ABOUT_MAX)

    if a.op == "add":
        if a.lid:
            raise UserError(f"unexpected argument '{a.lid}': add numbers the line itself")
        if a.who is None or a.text is None:
            raise refusal("A new line needs its speaker and its words.",
                          f"fp line {L.cli} {sc['id']} add --who N --text T [--voice-id ID] [--at SEC] [--pos k]")
        issued = [int(m.group(1)) for x in lines if (m := re.fullmatch(r"l(\d+)", x["id"]))]
        n = max([sc.get("lines_seq") or 0, *issued]) + 1  # a removed id is never reused
        ln = {"id": f"l{n:02d}", "who": "", "text": "", "voice_id": None, "at_s": None, "note": ""}
        apply(ln)
        pos = len(lines) + 1 if a.pos is None else a.pos
        if not 1 <= pos <= len(lines) + 1:
            raise refusal(f"The position is 1 to {len(lines) + 1}.")
        lines.insert(pos - 1, ln)
        sc["lines"], sc["lines_seq"] = lines, n
        done = f"line {ln['id']} added to {sc['id']} at {pos} of {len(lines)}: {ln['who']}: {ln['text'][:60]}"
        if not line_voice(data, ln):
            print(f"warning: {ln['who']} has no voice yet (fp cast {L.cli} set {ln['who']} --voice-id ID, or "
                  f"--voice-id on the line)", file=sys.stderr)
    else:
        if not a.lid:
            raise refusal("Name the line.", f"fp line {L.cli} {sc['id']} {a.op} lNN")
        ln = find_line(sc, a.lid)
        if a.op == "remove":
            if any(getattr(a, k) is not None for k in fields) or a.pos is not None:
                raise refusal("Removing a line takes no field.", f"fp line {L.cli} {sc['id']} remove lNN [--keep-audio]")
            made = line_sounds(sc, ln["id"])
            if made and not a.keep_audio:
                raise refusal(f"Line {ln['id']} has placed sound made from it ({', '.join(x['id'] for x in made)}); remove "
                                  f"that sound first, or keep it.", f"fp audio {L.cli} {sc['id']} remove aNN | "
                                  f"fp line {L.cli} {sc['id']} remove {ln['id']} --keep-audio")
            sc["lines"] = [x for x in lines if x is not ln]
            done = f"line {ln['id']} removed from {sc['id']}" + (
                f" (sound {', '.join(x['id'] for x in made)} kept)" if made else "")
        else:
            if all(getattr(a, k) is None for k in fields) and a.pos is None:
                raise refusal(f"Nothing to change: give line {ln['id']} at least one new value.",
                          "fields: --who, --text, --voice-id, --at, --note, --pos")
            apply(ln)
            if a.pos is not None:
                if not 1 <= a.pos <= len(lines):
                    raise refusal(f"The position is 1 to {len(lines)}.")
                lines.remove(ln)
                lines.insert(a.pos - 1, ln)
                sc["lines"] = lines
            done = f"line {ln['id']} set on {sc['id']}: {ln['who']}: {ln['text'][:60]}"
    L.save(done)
    print(done)
    return 0


GUIDE_JOB = re.compile(r"^(.+)_job\d+\.mp4$", re.I)  # slice_jobs names clips <guide stem>_jobNN.mp4


def clip_blockout(L: Ledger, sc: dict, clip: Path) -> str:
    """The blockout version a job clip was cut from: its guide (jobs.json beside it, else the clip's name) matched
    against the scene's blockout versions (the guide file itself, or a registered folder that holds it)."""
    sl = slot("scene", sc, "blockout")
    if not sl["versions"]:
        raise refusal(f"Scene {sc['id']} has no blockout version; register the blockout first.",
                      f"fp art {L.cli} {sc['id']} blockout add GUIDE.mp4")
    guide = None
    try:
        jobs = json.loads((clip.parent / "jobs.json").read_text(encoding="utf-8"))
        if any(c.get("clip") == clip.name for c in jobs.get("clips", [])):
            guide = jobs.get("guide")
    except (OSError, ValueError, AttributeError):
        pass
    m = GUIDE_JOB.match(clip.name)
    guide = guide or (f"{m.group(1)}.mp4" if m else None)
    if guide:
        hits = []
        for x in sl["versions"]:
            p = abs_path(L, x["path"])
            if (p.is_file() and p.name.lower() == guide.lower()) or (p.is_dir() and (p / guide).is_file()):
                hits.append(x)
        if hits:
            return max(hits, key=lambda x: vnum(x["v"]))["v"]
        raise refusal(f"{clip.name} was cut from {guide}, which is not a registered blockout version of {sc['id']}; "
                      f"register it, or name the blockout version.", "--blockout vN")
    c = current(sl)
    if c and c.get("verdict") == "approved":
        return c["v"]
    raise refusal(f"Which blockout {clip.name} came from is not recorded beside it; name the blockout version.",
                      "--blockout vN")


JOB_USAGE = ("fp job <p> <sid> add <jid> ... | set <jid> ... | ref <jid> add <rNNN> --role R [--at SEC] [--pos k] | "
             "ref <jid> set <rNNN> [--role R] [--new-role R2] [--at SEC|\"\"] [--pos k] | "
             "ref <jid> remove <rNNN> [--role R] | ref <jid> clear | grade <jid> draft|final [--as-is \"<the director's words>\"] | "
             "segment <jid> add --panel rNNN [--seed N] [--pos k] | segment <jid> set <k> [--panel rNNN] [--seed N] | "
             "segment <jid> remove <k> | segment <jid> clear")
JOB_SET_FLAGS = ("shots", "duration", "target", "route", "video", "images", "audio", "h3_mode", "h3_size", "h3_final",
                 "continuity", "context_from", "frames_per_segment", "steps")


def check_covers(jid: str, shots: list[str], grade: str, how: str | None = None) -> None:
    if not shots and grade == "final":
        raise refusal(f"Job {jid} names no shots; a final job must name the shots it covers.", how)


def check_job_shots(sc: dict, jid: str, shots: list[str], grade: str) -> None:
    """A job names shots of its scene."""
    known = {sh["id"] for sh in sc["shots"]}
    unknown = [s for s in shots if s not in known]
    if unknown:
        raise UserError(f"Scene {sc['id']} has no shot {', '.join(unknown)}.")
    check_covers(jid, shots, grade, "only a draft may have none")


def job_shots(sc: dict, jid: str, value: str, grade: str) -> list[str]:
    """--shots as typed."""
    shots = name_list(value)
    check_job_shots(sc, jid, shots, grade)
    return shots


def check_clip_change(job: dict, how: str | None = None) -> None:
    """What was written or made for one guide clip never goes with another: a new clip is a new job."""
    if (job.get("prompt") or {}).get("versions") or job["takes"]:
        raise refusal(f"Job {job['id']} already has a prompt or takes made for "
                      f"{(job.get('clip') or {}).get('path') or 'its old guide video'}; a new clip is a new job, and "
                      f"the old job stays as history.", how)


def check_h3(job: dict, how: str | None = None) -> None:
    if job.get("target") != "h3":
        raise refusal(f"Job {job['id']} targets {job.get('target') or 'nothing'}; the H3 settings apply only to a "
                      f"job that targets H3.", how)


def default_route(target: str) -> str:
    return "h3-local" if target == "h3" else "fal-seedance"


def cmd_job(a):
    L = Ledger(a.project).load()
    sc = find_scene(L.data, a.sid)
    if (a.panel is not None or a.seed is not None) and a.op != "segment":
        raise refusal("A panel and a seed belong to a chain segment, not to this change.",
                      f"fp job {L.cli} SID segment JID ...")
    if a.op == "add":
        if a.rest:
            raise UserError(f"unexpected argument '{a.rest[0]}'")
        return _add_job(L, a, sc)
    job = next((jb for jb in sc["jobs"] if jb["id"] == a.jid), None)
    if job is None:
        raise UserError(f"scene {sc['id']} has no job {a.jid}")
    if a.op == "set":
        if a.rest:
            raise UserError(f"unexpected argument '{a.rest[0]}'")
        return _set_job(L, a, sc, job)
    if a.op == "ref":
        return _job_ref(L, a, sc, job)
    if a.op == "segment":
        return _job_segment(L, a, sc, job)
    return _grade_job(L, a, sc, job)


def _add_job(L: Ledger, a, sc: dict):
    """fp job add: an upsert. A new job is a draft unless --grade final, which must pass the final gate."""
    check_id(L.data, a.jid, "job", sc)
    job = next((jb for jb in sc["jobs"] if jb["id"] == a.jid), None)
    if job is not None and a.grade and a.grade != job_grade(job):
        raise refusal(f"Job {a.jid} is {job_grade(job)}; its grade is changed on its own.",
                      f"fp job {L.cli} {sc['id']} grade {a.jid} {a.grade}")
    grade = a.grade or (job_grade(job) if job else "draft")
    target = a.target or (job or {}).get("target") or route_target(a.route) or "seedance"
    shots = job_shots(sc, a.jid, a.shots, grade) if a.shots is not None else (job or {}).get("shots") or []
    if job is None:
        check_covers(a.jid, shots, grade, f"fp job {L.cli} {sc['id']} add {a.jid} --shots a,b ... (only a draft may have none)")
    if a.duration is None and job is None:
        raise refusal(f"A new job needs its length in seconds.", f"fp job {L.cli} {sc['id']} add {a.jid} --duration S")
    if a.duration is not None and a.duration <= 0:
        raise refusal("The job's length must be above 0 s.")
    duration = num(a.duration) if a.duration is not None else job["duration_s"]
    route = a.route or (job or {}).get("route") or default_route(target)
    for name in ("images", "audio"):
        if getattr(a, name) is not None and getattr(a, name) < 0:
            raise refusal(f"The number of {name} inputs cannot be below 0.")
    if a.as_is is not None or a.role or a.new_role or a.at is not None or a.pos is not None or a.panel \
            or a.seed is not None:
        raise refusal("A waiver belongs to the grade, a role, time or position to a reference, and a panel or seed to "
                      "a chain segment; none of them to adding a job.")
    if any(getattr(a, k) is not None for k in JOB_SET_FLAGS[7:]):
        raise refusal("The H3 settings are changed on an existing job, not when it is added.",
                      f"fp job {L.cli} {sc['id']} set {a.jid} --h3-mode M ...")
    clip = None
    if a.clip:
        f = need_file(L, a.clip)
        v = norm_v(a.blockout) if a.blockout else clip_blockout(L, sc, f)
        bv = get_version(slot("scene", sc, "blockout"), v)
        sha, size, _ = facts(f)
        clip = {"path": store_path(L, f), "blockout": v, "sha1": sha, "bytes": size}
        if bv.get("verdict") != "approved":
            print(f"warning: blockout {v} is {bv.get('verdict')}; the prompt waits for an approved blockout",
                  file=sys.stderr)
    elif a.blockout:
        raise refusal("A blockout version names where a guide clip was cut from; give the clip too.")
    if clip and job is not None and (job.get("clip") or {}).get("sha1") != clip["sha1"]:
        check_clip_change(job, f"fp job {L.cli} {sc['id']} add NEW_JID --clip ...")
    created = job is None
    if created:
        job = {"id": a.jid, "shots": [], "route": None, "duration_s": None, "target": target, "grade": grade,
               "waiver": None, "refs": [], "h3": None, "prompt": empty_slot(),
               "inputs": {"video": None, "images": 0, "audio": 0}, "takes": []}
        sc["jobs"].append(job)
    # an upsert's changed target or length is logged as a set, so the send facts hold it against the prompt's approval
    moved = [] if created else ([f"target {target}"] if target != job.get("target") else []) + \
        ([f"duration {num(duration)} s"] if duration != job.get("duration_s") else [])
    job.update({"shots": shots, "route": route, "duration_s": duration, "target": target})
    inputs = job.setdefault("inputs", {})
    if clip:
        job["clip"] = clip
        inputs["video"] = clip["path"]  # the job clip is the guide video the runner sends; --video overrides
    if a.video:
        inputs["video"] = path_or_ref(L, a.video)
    for name in ("images", "audio"):
        if getattr(a, name) is not None:
            inputs[name] = getattr(a, name)
    reason = None
    if grade == "final" and created:  # an upsert never re-judges: the gate is judged at creation and by fp job grade
        unmet = final_unmet(L, sc, job)
        if unmet:  # nothing is saved: the ledger in memory is dropped with the refusal
            raise refusal(f"Job {a.jid} cannot be added final: earlier steps are unmet "
                          f"({', '.join(r for r, _ in unmet)}). Add it as a draft; the director may waive the steps.",
                          "; ".join(f"{r}: {why}" for r, why in unmet)
                          + f" | then fp job {L.cli} {sc['id']} grade {a.jid} final --as-is \"WORDS\"")
        reason = order_guard(L, sc, "prompt", f"job {a.jid}", a.out_of_order)
    elif a.out_of_order is not None:
        print(f"warning: job {a.jid} is " + ("a draft, off the ladder" if grade == "draft" else "already final")
              + "; --out-of-order not recorded", file=sys.stderr)
    if reason:  # a job has no version note; the reason is a note on the job
        add_note(job, reason, None, "director" if a.out_of_order and PANEL_MARK not in os.environ else "claude")
    tail = f", clip {clip['path']} from blockout {clip['blockout']}" if clip else ""
    tail += f"; {reason}" if reason else ""
    L.save(f"job {a.jid} " + ("added" if created else "updated") + f" ({grade}, {target}): {','.join(shots)} "
           f"{route} {num(duration)} s{tail}" + (f"; set: {'; '.join(moved)}" if moved else ""))
    print(f"job {a.jid} " + ("added" if created else "updated") + f" ({grade}, {target})" + tail)
    if grade == "draft":
        print(f"note: job {a.jid} is a draft: it stays off the ladder until fp job {L.cli} {sc['id']} grade {a.jid} "
              f"final", file=sys.stderr)
    return 0


def _set_job(L: Ledger, a, sc: dict, job: dict):
    """fp job set: only the flags given change; h3 settings need target h3 and start the job's h3 block."""
    if a.clip or a.blockout or a.grade or a.as_is is not None or a.role or a.new_role or a.at is not None \
            or a.pos is not None \
            or a.out_of_order is not None:
        raise refusal("That is not a job setting: a new clip is a new job, and the grade is changed on its own.",
                      "fields: " + ", ".join("--" + k.replace("_", "-") for k in JOB_SET_FLAGS))
    if all(getattr(a, k) is None for k in JOB_SET_FLAGS):
        raise refusal(f"Nothing to change: give job {job['id']} at least one new value.",
                      "fields: " + ", ".join("--" + k.replace("_", "-") for k in JOB_SET_FLAGS))
    changed = []
    if a.shots is not None:
        job["shots"] = job_shots(sc, job["id"], a.shots, job_grade(job))
        changed.append(f"shots {','.join(job['shots']) or '-'}")
    if a.duration is not None:
        if a.duration <= 0:
            raise refusal("The job's length must be above 0 s.")
        job["duration_s"] = num(a.duration)
        changed.append(f"duration {num(a.duration)} s")
    if a.target is not None:
        old = job.get("target")
        job["target"] = a.target
        changed.append(f"target {a.target}")
        # the route follows the target when it was the old target's; an h3 block stays (kept for a switch back,
        # ignored by the seedance compile, which reads no h3 settings)
        if a.route is None and old and old != a.target and route_target(job.get("route")) == old:
            new = default_route(a.target)
            if job.get("route") != new:
                changed.append(f"route {new} (was {job.get('route')}: the {a.target} default)")
                job["route"] = new
    if a.route is not None:
        if not a.route.strip():
            raise refusal("The route is empty.")
        job["route"] = a.route.strip()
        changed.append(f"route {job['route']}")
    inputs = job.setdefault("inputs", {})
    if a.video is not None:
        inputs["video"] = path_or_ref(L, a.video) if a.video else None
        changed.append(f"video {inputs['video'] or '-'}")
    for name in ("images", "audio"):
        if getattr(a, name) is not None:
            if getattr(a, name) < 0:
                raise refusal(f"The number of {name} inputs cannot be below 0.")
            inputs[name] = getattr(a, name)
            changed.append(f"{name} {inputs[name]}")
    h3_flags = [k for k in JOB_SET_FLAGS[7:] if getattr(a, k) is not None]
    if h3_flags:
        check_h3(job, f"fp job {L.cli} SID set {job['id']} --target h3")
        h3 = job.get("h3")
        if h3 is None:
            if a.h3_mode is None:
                raise refusal(f"The job's first H3 setting needs its mode: {', '.join(H3_MODES)}.", "--h3-mode " + "|".join(H3_MODES))
            h3 = {"mode": a.h3_mode, "width": None, "height": None, "final": False,
                  "continuity": motion(sc)["mode"], "context_from": None, "segments": None,
                  "frames_per_segment": None, "steps": None}
        if a.h3_mode is not None:
            h3["mode"] = a.h3_mode
        if a.h3_size is not None:
            m = re.fullmatch(r"(\d+)[xX](\d+)", a.h3_size.strip())
            if not m or not all(0 < int(x) <= 8192 for x in m.groups()):
                raise refusal(f"The H3 size '{a.h3_size}' is not width x height in pixels, such as 1280x720.")
            h3["width"], h3["height"] = int(m.group(1)), int(m.group(2))
        if a.h3_final is not None:
            h3["final"] = a.h3_final == "on"
        if a.continuity is not None:
            h3["continuity"] = a.continuity
        if a.context_from is not None:
            h3["context_from"] = context_ref(L, a.context_from)
        for key in ("frames_per_segment", "steps"):
            value = getattr(a, key)
            if value is not None:
                if value < 1:
                    raise refusal(f"The {key.replace('_', ' ')} must be 1 or more.")
                h3[key] = value
        job["h3"] = h3
        changed.append("h3 " + ", ".join(f"{k} {h3.get(k)}" for k in ("mode", "width", "height", "final", "continuity",
                                                                        "context_from", "frames_per_segment", "steps")))
    L.save(f"job {job['id']} set: " + "; ".join(changed))
    print(f"job {job['id']} set: " + "; ".join(changed))
    return 0


def context_job(data, jid: str) -> dict:
    src = next((o for c, o, _ in id_owners(data, jid) if c == "job"), None)
    if src is None:
        raise refusal(f"The context take names job {jid}, which is not in this project.")
    return src


def context_ref(L: Ledger, value: str) -> str | None:
    """--context-from <jid>/<take n> (or none): the job must exist; a take not yet made is warned about."""
    if value.strip().lower() == "none":
        return None
    m = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9_.-]*)/(\d+)", value.strip())
    if not m:
        raise refusal(f"The context take '{value}' is not a job and take number such as j1/2, or none.")
    src = context_job(L.data, m.group(1))
    if not any(t.get("n") == int(m.group(2)) for t in src["takes"]):
        print(f"warning: job {m.group(1)} has no take {m.group(2)} yet", file=sys.stderr)
    return f"{m.group(1)}/{int(m.group(2))}"


def ref_at(text: str | None) -> float | None:
    """--at as typed: None when not given, "" for clear (set only), else seconds >= 0."""
    if text is None or text.strip() == "":
        return text if text is None else ""
    try:
        return seconds(text)
    except argparse.ArgumentTypeError as e:
        raise refusal(f"The anchor time '{text}' is not a number of seconds from 0 up.")


def check_role(job: dict, role: str, at_s) -> None:
    if (at_s is not None) != (role == "anchor"):
        raise refusal("A time goes with an anchor reference, and an anchor needs one.")
    if at_s is not None and job.get("duration_s") and at_s > float(job["duration_s"]):
        raise refusal(f"The anchor at {num(at_s)} s is past the job's {num(job['duration_s'])} s.")


def check_sent_once(jid: str, refs: list[dict], rid: str, role: str) -> None:
    """refs: the other references of the job."""
    if any(r.get("ref") == rid and r.get("role") == role for r in refs):
        raise UserError(f"job {jid} already sends {rid} as {role}")


def filled_ref(data, rid: str, how: str | None = None) -> dict:
    """The library entry a job sends: it exists and has its file."""
    entry = find_ref(data, rid)
    if entry.get("wanted"):
        raise refusal(f"Library {rid} is wanted: it has no file yet. Fill it first.", how)
    return entry


def _job_ref(L: Ledger, a, sc: dict, job: dict):
    """fp job ref <jid> add <rNNN> --role R [--at SEC] [--pos k] | set <rNNN> [--role R] [--new-role R2] [--at SEC|""]
    [--pos k] | remove <rNNN> [--role R] | clear: the library entries the job sends, in order. An entry is one
    reference in one role; a reference may be sent in several roles."""
    jid = job["id"]
    refs = job.setdefault("refs", [])
    sub = a.rest[0] if a.rest else None
    if sub == "clear" and len(a.rest) == 1:
        n = len(refs)
        job["refs"] = []
        L.save(f"job {jid} refs cleared ({n})")
        print(f"job {jid} refs cleared ({n})")
        return 0
    if sub not in ("add", "set", "remove") or len(a.rest) != 2:
        raise refusal("Say which job change this is.", JOB_USAGE)
    rid = a.rest[1]
    at = ref_at(a.at)
    if a.role is not None and a.role not in REF_ROLES:
        raise refusal(f"The role is one of {', '.join(REF_ROLES)}.")
    if a.new_role is not None and (sub != "set" or a.new_role not in REF_ROLES):
        raise refusal("A new role applies when a reference is changed." if sub != "set" else
                      f"The new role is one of {', '.join(REF_ROLES)}.")

    def the_entry():
        mine = [r for r in refs if r.get("ref") == rid]
        if not mine:
            raise UserError(f"job {jid} does not send {rid}")
        if a.role is not None:
            hit = next((r for r in mine if r.get("role") == a.role), None)
            if hit is None:
                raise UserError(f"job {jid} sends {rid} as {', '.join(r['role'] for r in mine)}, not as {a.role}")
            return hit
        if len(mine) > 1:
            raise refusal(f"Job {jid} sends {rid} as {', '.join(r['role'] for r in mine)}: say which role.")
        return mine[0]

    if sub == "remove":
        if at is not None or a.pos is not None:
            raise refusal("Removing a reference takes no time or position.", f"fp job {L.cli} {sc['id']} ref {jid} remove rNNN [--role R]")
        if a.role is None:
            if not any(r.get("ref") == rid for r in refs):
                raise UserError(f"job {jid} does not send {rid}")
            job["refs"] = [r for r in refs if r.get("ref") != rid]
            done = f"job {jid} ref {rid} removed"
        else:
            hit = the_entry()
            job["refs"] = [r for r in refs if r is not hit]
            done = f"job {jid} ref {rid} as {a.role} removed"
        L.save(done)
        print(done)
        return 0
    if sub == "set":
        if a.new_role is None and at is None and a.pos is None:
            raise refusal(f"Nothing to change: give reference {rid} a new role, time or position.")
        hit = the_entry()
        role = a.new_role or hit["role"]
        at_s = hit.get("at_s") if at is None else (None if at == "" else at)
        cleared = role != "anchor" and at is None and at_s is not None  # leaving anchor drops its time
        if cleared:
            at_s = None
        check_role(job, role, at_s)
        check_sent_once(jid, [r for r in refs if r is not hit], rid, role)
        pos = refs.index(hit) + 1 if a.pos is None else a.pos
        if not 1 <= pos <= len(refs):
            raise refusal(f"The position is 1 to {len(refs)}.")
        was = hit["role"]
        hit.update({"role": role, "at_s": num(at_s) if at_s is not None else None})
        refs.remove(hit)
        refs.insert(pos - 1, hit)
        done = (f"job {jid} ref {rid} set: {role}" + (f" (was {was})" if role != was else "")
                + (f" at {num(at_s)} s" if at_s is not None else "") + (", time cleared" if cleared else "")
                + f", position {pos} of {len(refs)}")
        L.save(done)
        print(done)
        return 0
    entry = filled_ref(L.data, rid, f"fp ref {L.cli} fill {rid} FILE")
    if a.role not in REF_ROLES:
        raise refusal(f"The role is one of {', '.join(REF_ROLES)}.")
    if at == "":
        raise refusal("An anchor reference needs its time in seconds.")
    check_role(job, a.role, at)
    check_sent_once(jid, refs, rid, a.role)
    item = {"ref": rid, "role": a.role, "at_s": num(at) if at is not None else None}
    pos = len(refs) + 1 if a.pos is None else a.pos
    if not 1 <= pos <= len(refs) + 1:
        raise refusal(f"The position is 1 to {len(refs) + 1}.")
    refs.insert(pos - 1, item)
    done = (f"job {jid} ref {rid} ({entry.get('kind')}) added as {a.role}"
            + (f" at {num(at)} s" if at is not None else "") + f", position {pos} of {len(refs)}")
    L.save(done)
    print(done)
    return 0


CHAIN_MAX = 6  # the long-take runner takes 2 to 6 panels (pipelines/long-take/procedure.md); 2 is targets.py's check
CHAIN_FRAMES = 209  # the long-take runner's frames per segment
CHAIN_STEPS = 20


def check_chain(segments: list) -> None:
    if len(segments) > CHAIN_MAX:
        raise UserError(f"a chain holds at most {CHAIN_MAX} segments")


def _job_segment(L: Ledger, a, sc: dict, job: dict):
    """fp job segment <jid> add --panel rNNN [--seed N] [--pos k] | set <k> [--panel] [--seed] | remove <k> | clear:
    the panels of a chained H3 job (one continuous run through the long-take runner), in order. The first segment
    sets frames_per_segment and steps to the runner's defaults when they are unset."""
    jid = job["id"]
    if job.get("target") != "h3" or not job.get("h3"):
        raise refusal(f"Job {jid} has no H3 settings; a chain is an H3 job.",
                      f"fp job {L.cli} {sc['id']} set {jid} --target h3 --h3-mode M --continuity chain")
    h3 = job["h3"]
    segs = list(h3.get("segments") or [])
    sub = a.rest[0] if a.rest else None
    if sub == "clear" and len(a.rest) == 1:
        h3["segments"] = None
        L.save(f"job {jid} segments cleared ({len(segs)})")
        print(f"job {jid} segments cleared ({len(segs)})")
        return 0
    if sub == "add" and len(a.rest) == 1:
        if not a.panel:
            raise refusal("A new segment needs its panel picture from the library.")
        check_chain([*segs, None])
        pos = len(segs) + 1 if a.pos is None else a.pos
        if not 1 <= pos <= len(segs) + 1:
            raise refusal(f"The position is 1 to {len(segs) + 1}.")
        seg = {"panel": panel_ref(L, a.panel), "seed": a.seed}
        segs.insert(pos - 1, seg)
        what = f"added at {pos}"
    elif sub in ("set", "remove") and len(a.rest) == 2:
        k = a.rest[1]
        if not k.isdigit() or not 1 <= int(k) <= len(segs):
            raise UserError(f"no segment {k} (job {jid} has {len(segs)})")
        k = int(k)
        if sub == "remove":
            segs.pop(k - 1)
            what = f"{k} removed"
        else:
            if a.panel is None and a.seed is None:
                raise refusal(f"Nothing to change: give segment {k} a new panel or seed.")
            if a.panel is not None:
                segs[k - 1]["panel"] = panel_ref(L, a.panel)
            if a.seed is not None:
                segs[k - 1]["seed"] = a.seed
            what = f"{k} set"
    else:
        raise refusal("Say which job change this is.", JOB_USAGE)
    if a.seed is not None and a.seed < 0:
        raise refusal("The seed cannot be below 0.")
    h3["segments"] = segs or None
    if segs:
        h3["frames_per_segment"] = h3.get("frames_per_segment") or CHAIN_FRAMES
        h3["steps"] = h3.get("steps") or CHAIN_STEPS
    if h3.get("continuity") != "chain":
        print(f"warning: job {jid} continuity is {h3.get('continuity')}; segments are run as a chain "
              f"(fp job {L.cli} {sc['id']} set {jid} --continuity chain)", file=sys.stderr)
    done = (f"job {jid} segment {what}: " + ", ".join(f"{i}. {s['panel']}" + (f" seed {s['seed']}" if s.get("seed")
                                                                            is not None else "")
                                                       for i, s in enumerate(segs, 1)) if segs else
            f"job {jid} segment {what}: none left")
    L.save(done)
    print(done)
    return 0


def panel_ref(L: Ledger, rid: str) -> str:
    entry = filled_ref(L.data, rid, f"fp ref {L.cli} fill {rid} FILE")
    if entry.get("kind") != "image":
        raise UserError(f"a segment's panel is a picture: {rid} is {entry.get('kind')}")
    return rid


def check_final(jid: str, unmet: list[tuple[str, str]], waived: list[str]) -> None:
    """A job becomes final when each step before it is met (unmet: final_unmet) or named by the director's waiver."""
    left = [(r, why) for r, why in unmet if r not in waived]
    if left:
        raise refusal(f"Job {jid} cannot be final: earlier steps are unmet ({', '.join(r for r, _ in left)}). Only the "
                      f"director's words can waive them.", "; ".join(f"{r}: {why}" for r, why in left)
                      + " | or --as-is \"WORDS\"")


def _grade_job(L: Ledger, a, sc: dict, job: dict):
    """fp job grade <jid> draft|final [--as-is WORDS]. final refuses while the final gate would fail, listing each
    unmet rung and the command that meets it, unless the director's words come with --as-is (the waiver)."""
    if len(a.rest) != 1 or a.rest[0] not in GRADES:
        raise refusal("Say which job change this is.", JOB_USAGE)
    grade, jid = a.rest[0], job["id"]
    if a.as_is is not None and not a.as_is.strip():
        raise refusal("A waiver needs the director's words; they are empty.")
    if grade == "draft":
        if a.as_is is not None:
            raise refusal("A waiver is for a final job; a draft has no gate to waive.")
        was = job_grade(job)
        job["grade"], job["waiver"] = "draft", None
        L.save(f"job {jid} grade draft (was {was})")
        print(f"job {jid} grade draft (was {was}); off the ladder")
        return 0
    check_covers(jid, job.get("shots") or [], grade, f"fp job {L.cli} {sc['id']} set {jid} --shots a,b")
    unmet = final_unmet(L, sc, job)
    if a.as_is is None:
        check_final(jid, unmet, [])
    if not unmet and a.as_is is not None:
        print(f"warning: the final gate passes for {jid}; --as-is not recorded", file=sys.stderr)
    was = job_grade(job)
    job["grade"] = "final"
    job["waiver"] = ({"words": free_text(a.as_is, "the director's words", ABOUT_MAX), "unmet": [r for r, _ in unmet],
                      "date": now()} if unmet else None)
    tail = (f"; waiver: unmet {', '.join(job['waiver']['unmet'])}, the director: \"{job['waiver']['words']}\""
            if unmet else "")
    # promoted with the job (a later draft grade keeps them), but only a take made with what the job sends now as a
    # final: its made_with snapshot against the compile, the comparison fp affected makes
    try:
        now_ = package_facts(load_targets().compile(L, sc, job)[0])
    except Exception:  # targets.py missing or its compile failed: nothing to compare with, so nothing is promoted
        now_ = None
    drafts, kept = [], []
    for t in (t for t in job["takes"] if not take_counts(t)):
        mw = t.get("made_with")
        why = ("it has no record of what it was made with" if not mw else
               "the job's package could not be compiled to compare it with" if now_ is None else
               next((text for text, _ in facts_drift(mw, now_, "it")), None))
        (kept if why else drafts).append((t, why))
    drafts = [t for t, _ in drafts]
    stamp = now()
    for t in drafts:
        t["grade"] = "final"
        t["promoted"] = {"from": "draft", "date": stamp, "by": "director",
                         "waiver": job["waiver"]["words"] if job["waiver"] else None}
    if drafts:
        tail += f"; {len(drafts)} draft take(s) promoted to final: {', '.join(str(t['n']) for t in drafts)}"
    stays = [f"take {t['n']} stays a draft: {why}" for t, why in kept]
    L.save(f"job {jid} grade final (was {was}){tail}" + "".join(f"; {x}" for x in stays))
    print(f"job {jid} grade final (was {was}){tail}")
    for x in stays:
        print(x)
    return 0


def add_take(job: dict, f: Path, L: Ledger, usd=None, request_id=None, date=None, verdict="pending",
             note=None, t=None) -> tuple[dict, list[dict]]:
    """Append take N+1 with its file facts; a decided verdict supersedes as in decide().
    Returns (take, superseded)."""
    sha, size, _ = facts(f)
    n = max((x.get("n", 0) for x in job["takes"]), default=0) + 1
    take = {"n": n, "path": store_path(L, f), "usd": usd, "date": date or now(), "request_id": request_id,
            "verdict": "pending", "notes": [], "sha1": sha, "bytes": size, "grade": job_grade(job),
            "target": job.get("target"), "made_with": made_with(L, job)}
    job["takes"].append(take)
    sup = decide(job["takes"], take, verdict) if verdict != "pending" else []
    if note:  # a decided take's note is the director's verdict note; a pending take's is the registrar's
        add_note(take, note, t, "director" if verdict != "pending" else "claude", date)
    return take, sup


def lint_fact(lint) -> str:
    if not lint:
        return "prompt lint: not run on this route"
    if lint.get("ok"):
        return "prompt lint: pass"
    return (f"prompt lint: FAILED ({len(lint.get('failures') or [])} failures), "
            f"--lint-override \"{lint.get('override')}\"")


def job_ledger(job_dir: Path) -> tuple[Ledger | None, dict | None, dict | None]:
    """(ledger, job, scene) for a runner's job folder: the ledger is the first production.json above it, the job id is
    the folder's name. (None, None, None) without a ledger; (L, None, None) when the ledger has no such job."""
    proj = next((d for d in (job_dir, *job_dir.parents) if (d / LEDGER).is_file()), None)
    if proj is None:
        return None, None, None
    bare = proj.parent.resolve() == (ROOT / "projects").resolve()  # typed as a bare name in suggested commands
    L = Ledger(proj.name if bare else str(proj)).load()
    hit = next(((o, sc) for c, o, sc in id_owners(L.data, job_dir.name) if c == "job"), (None, None))
    return L, hit[0], hit[1]


SEND_CANNOT_KNOW = [
    "whether the director looked at each reference file itself: a job's references have no approval of their own, so "
    "the prompt's approval stands for the job's (the latest approval of the current prompt version, read from the log)",
    "a change made by editing production.json or its log by hand",
    "the bytes the director saw of a file job.json sends that is not in the project library (it has no registered "
    "sha1; `registered_sha1` is null and `changed` is null)",
    "files a runner sends beyond job.json's inputs, the job's clip and its library references",
    "a file changed and changed back to the same bytes (only the sha1 is compared)",
]


def _sha_now(f: Path) -> tuple[str | None, int | None, bool]:
    try:
        if f.is_file():
            return file_sha1(f), f.stat().st_size, True
    except OSError:
        pass
    return None, None, False


def send_facts(L: Ledger, sc: dict, job: dict) -> dict:
    """What a start of this job would send and whether it is what the director approved, as facts; read-only.
    The shape: ledger-commands.md (`fp sends`). problems: plain sentences, each one a
    reason a final job may not run; a draft shows them as notices."""
    jid, sid, data = job["id"], sc["id"], L.data
    log = data.get("log") or []
    sl = slot("job", job, "prompt")
    cur = current(sl)
    problems: list[str] = []
    prompt = None
    approval = {"date": None, "basis": None}
    at = None  # index in the log of the approval the job's files are held to
    if cur is None:
        problems.append(f"job {jid} has no prompt version: write the prompt, register it (fp art {L.cli} {jid} prompt "
                        f"add {words_hint('prompt.txt')}) and approve it on the desk")
    else:
        sha, size, exists = _sha_now(abs_path(L, cur["path"]))
        approved = cur.get("verdict") == "approved"
        marks = (f"{jid} prompt {cur['v']} approved", f"adopt {jid} prompt {cur['v']} (approved)")
        at = next((i for i in range(len(log) - 1, -1, -1) if str(log[i].get("event", "")).startswith(marks)), None)
        if not approved:
            at = None
        elif at is not None:
            approval = {"date": log[at].get("date"), "basis": f"the approval of prompt {cur['v']} (log)"}
        else:
            approval = {"date": cur.get("date"), "basis": f"prompt {cur['v']} is approved but no approval is in "
                                                          f"the log; later changes cannot be dated"}
        prompt = {"path": cur["path"], "v": cur["v"], "verdict": cur.get("verdict"), "approved": approved,
                  "approved_date": approval["date"], "registered_sha1": cur.get("sha1"), "sha1_now": sha,
                  "bytes": size, "exists": exists,
                  "matches_registered": (sha == cur.get("sha1")) if exists and cur.get("sha1") else None}
        if not approved:
            problems.append(f"prompt {cur['v']} of job {jid} is {cur.get('verdict')}, not approved: approve the "
                            f"prompt version on the desk")
        if not exists:
            problems.append(f"prompt {cur['v']} of job {jid} is missing on disk: {cur['path']}")
        elif cur.get("sha1") and sha != cur["sha1"]:
            problems.append(f"the prompt file {cur['path']} differs from prompt {cur['v']} as registered"
                            + (" and approved" if approved else "") + f": register the file as a new version (fp art "
                            f"{L.cli} {jid} prompt add {cur['path']}) and approve it on the desk")
    since = approval["date"]

    def later(prefixes) -> list[dict]:
        """Log entries after the approval, in order (the log is append-only; same-second entries keep their order)."""
        return [] if at is None else [e for e in log[at + 1:] if str(e.get("event", "")).startswith(prefixes)]

    files = []
    lib = {x["id"]: x for x in library_of(data)}
    clip = job.get("clip") or {}
    guide = clip.get("path") or (job.get("inputs") or {}).get("video")
    if guide:
        sha, size, exists = _sha_now(abs_path(L, guide))
        reg = clip.get("sha1") if clip.get("path") == guide else None
        files.append({"role": "guide", "ref": None, "path": guide, "bytes": size, "exists": exists,
                      "registered_sha1": reg, "sha1_now": sha,
                      "changed": (sha != reg) if exists and reg else (None if exists else True),
                      # a job with a prompt version refuses a new clip (it must be a new job)
                      "after_approval": False if at is not None else None})
    entries = [(r.get("ref"), r.get("role")) for r in job.get("refs") or []]
    if job.get("target") == "h3":
        entries += [(x.get("panel"), "panel") for x in (job.get("h3") or {}).get("segments") or []]
    for rid, role in entries:
        e = lib.get(rid)
        if e is None:
            files.append({"role": role, "ref": rid, "path": None, "bytes": None, "exists": False,
                          "registered_sha1": None, "sha1_now": None, "changed": True, "after_approval": None})
            problems.append(f"{role} {rid} is not in the project library: remove it from job {jid} or add the file")
            continue
        sha, size, exists = _sha_now(abs_path(L, e.get("path") or ""))
        hit = later((f"job {jid} ref {rid} ", f"job {jid} segment"))
        hit = [x for x in hit if f" {rid} " in f" {x.get('event')} ".replace(":", " ").replace(",", " ")
               .replace(".", " ")]
        when = hit[-1].get("date") if hit else None
        item = {"role": role, "ref": rid, "path": e.get("path"), "bytes": size, "exists": exists,
                "registered_sha1": e.get("sha1"), "sha1_now": sha,
                "changed": (sha != e.get("sha1")) if exists else True,
                "after_approval": bool(hit) if at is not None else None}
        files.append(item)
        if not exists:
            problems.append(f"{role} {rid} is missing on disk: {e.get('path')}")
        elif item["changed"]:
            problems.append(f"{role} {rid} ({e.get('path')}) differs from its registered file: register it again "
                            f"(fp ref {L.cli} add) or restore it, then approve the prompt on the desk")
        elif when:
            problems.append(f"{role} {rid} was added or changed on {when}, after the director approved prompt "
                            f"{cur['v']} on {since}: approve the prompt again on the desk after looking at it")
    jf = L.dir / "jobs" / jid / "job.json"  # a Seedance job's hand-written inputs: what seedance_* uploads
    try:
        ji = json.loads(jf.read_text(encoding="utf-8")).get("inputs") if jf.is_file() else None
    except (OSError, UnicodeDecodeError, ValueError, AttributeError):
        ji = None
        problems.append(f"jobs/{jid}/job.json does not parse: what the run sends cannot be read")
    by_path = {}
    for x in lib.values():
        try:
            by_path[abs_path(L, x.get("path") or "").resolve()] = x
        except OSError:
            pass
    sent = {abs_path(L, x["path"]).resolve() for x in files if x.get("path")}
    for key, role in (("reference_images", "image"), ("reference_videos", "video"), ("reference_audios", "audio")):
        for rel in (ji or {}).get(key) or [] if isinstance(ji, dict) else []:
            if not isinstance(rel, str):
                continue
            fpath = (jf.parent / rel).resolve()
            if fpath in sent:
                continue
            sent.add(fpath)
            e = by_path.get(fpath)
            sha, size, exists = _sha_now(fpath)
            reg = e.get("sha1") if e else None
            item = {"role": role, "ref": e["id"] if e else None, "path": posix(fpath.relative_to(L.dir))
                    if fpath.is_relative_to(L.dir) else posix(fpath), "bytes": size, "exists": exists,
                    "registered_sha1": reg, "sha1_now": sha,
                    "changed": (sha != reg) if exists and reg else (None if exists else True),
                    "after_approval": None}
            files.append(item)
            if not exists:
                problems.append(f"job.json sends {item['path']}, which is missing on disk")
            elif item["changed"]:
                problems.append(f"{role} {item['path']} differs from library {e['id']} as registered: register it "
                                f"again (fp ref {L.cli} add) or restore it, then approve the prompt on the desk")
    for f in files:
        if f["role"] == "guide" and f["exists"] is False:
            problems.append(f"the guide video {f['path']} is missing on disk")
        elif f["role"] == "guide" and f["changed"]:
            problems.append(f"the guide video {f['path']} differs from the clip as registered: cut the job again")
    gone = [e for e in later((f"job {jid} ref ", f"job {jid} refs cleared", f"job {jid} segments cleared"))
            if "removed" in str(e.get("event")) or "cleared" in str(e.get("event"))]
    if gone:
        problems.append(f"a reference was removed from job {jid} after the director approved prompt {cur['v']}: "
                        f"approve the prompt again on the desk")
    moved = []  # the approval also covers the job's target, length and H3 settings (its h3 block, segments included)
    for e in later((f"job {jid} set: ", f"job {jid} updated ", f"job {jid} segment ")):
        text = str(e.get("event"))
        parts = text.split("set: ", 1)[1].split("; ") if "set: " in text else []
        what = [name for name, pre in (("target", "target "), ("length", "duration "), ("H3 settings", "h3 "))
                if any(p.startswith(pre) for p in parts)]
        if text.startswith(f"job {jid} segment "):
            what.append("H3 settings")
        if what:
            moved.append((what, e.get("date")))
    if moved:
        names = list(dict.fromkeys(n for what, _ in moved for n in what))
        problems.append(f"job {jid}'s {' and '.join(names)} changed on {moved[-1][1]}, after the director approved "
                        f"prompt {cur['v']} on {since}: approve the prompt again on the desk after looking at it")
    sent_by = {"refs": "references", "target": "target", "duration_s": "length", "route": "route", "h3": "H3 settings",
               "shots": "shots", "clip": "clip", "inputs": "inputs"}  # a revert is known by what it changed, not its words
    back = [(sent_by[c["path"][4]], e.get("date")) for e in ([] if at is None else log[at + 1:]) if e.get("reverts")
            for c in e.get("changes") or [] if c["path"][:4] == ["scenes", sid, "jobs", jid] and c["path"][4:5]
            and c["path"][4] in sent_by]
    if back:
        problems.append(f"job {jid}'s {' and '.join(dict.fromkeys(name for name, _ in back))} went back to an earlier "
                        f"state on {back[-1][1]}, after the director approved prompt {cur['v']} on {since}: approve the "
                        f"prompt again on the desk after looking at it")
    try:
        drift = package_drift(L, sc, job)
    except UserError as e:
        drift = None
        problems.append(f"the package of job {jid} could not be compiled ({e})")
    if drift:
        problems.append(f"jobs/{jid}/package.json differs from what the job compiles to now "
                        f"({', '.join(drift[:6])}): write the package again (fp package {L.cli} {jid} --write)")
    return {"job": jid, "scene": sid, "target": job.get("target"), "route": job.get("route"),
            "grade": job_grade(job), "duration_s": job.get("duration_s"), "prompt": prompt, "approval": approval,
            "files": files, "package_drift": drift, "problems": problems, "cannot_know": SEND_CANNOT_KNOW}


def cmd_sends(a):
    L = Ledger(a.project).load()
    kind_type, job, sc = resolve_scope(L.data, a.jid)
    if kind_type != "job":
        raise UserError(f"{a.jid} is a {kind_type}, not a job")
    f = send_facts(L, sc, job)
    if a.json:
        print(json.dumps(f, indent=2, ensure_ascii=False))
        return 0
    pr = f["prompt"]
    print(f"job {f['job']} ({f['scene']}): {f['grade']}, target {f['target']}, route {f['route']}, "
          f"{num(f['duration_s'] or 0)} s")
    print("prompt: " + ("none" if pr is None else
                        f"{pr['v']} {pr['verdict']} {pr['path']}, file "
                        + {True: "matches", False: "DIFFERS", None: "not checked"}[pr["matches_registered"]]
                        + (f", approved {pr['approved_date']}" if pr["approved"] else "")))
    for x in f["files"]:
        print(f"  {x['role']:<9} {x['ref'] or '-':<5} {x['path']}  {x['bytes'] if x['bytes'] is not None else '?'} "
              f"bytes" + ("  CHANGED" if x["changed"] else "") + ("  after approval" if x["after_approval"] else ""))
    if f["package_drift"] is not None:
        print("package: " + ("matches the compile" if not f["package_drift"] else
                             "differs: " + ", ".join(f["package_drift"][:6])))
    for p_ in f["problems"]:
        print(f"problem: {p_}")
    print(f"sends: {len(f['files'])} file(s), {len(f['problems'])} problem(s)")
    return 0


def run_gate(job_dir, videos=(), strict: bool = False) -> tuple[bool, str]:
    """Runner preflight for --go; the gate sits on the final run only. A draft job passes (its take is marked draft);
    the director's waiver covers only the rungs it names (blockout: the clip checks), and a waived pass names it. The
    judgement is final_judgement's, shared with readiness. A final job runs when every rung of the scene's ladder
    before prompt is met and, on the full and quick tracks, its scene's current blockout is approved, the job's clip
    was cut from that version, the clip is unchanged and the runner sends it (no clip on the direct track), and
    send_facts finds no problem: an approved prompt whose file is unchanged, every sent file as registered, the
    written package what the job compiles to, no reference added, changed or removed since that approval (a waiver
    does not cover these). A draft passes with those facts as notices. strict=True now only makes a folder with no
    ledger, or a job the ledger does not list, fail closed; the prompt rule holds for every final. Never raises."""
    try:
        job_dir = Path(job_dir).resolve()
        L, job, sc = job_ledger(job_dir)
        if L is None:
            return (False, f"ledger: no {LEDGER} above {posix(job_dir)}; strict gate refused") if strict else (
                True, f"ledger: no {LEDGER} above {posix(job_dir)}; no stage gate"
            )
        if job is None:
            if strict:
                return False, f"ledger: {L.data.get('project')} has no registered job {job_dir.name}; strict gate refused"
            return True, (f"ledger: {L.data.get('project')} has no job {job_dir.name}; no stage gate, and a take will "
                          f"not be registered")
        jid = job["id"]
        if job_grade(job) == "draft":
            notes = send_facts(L, sc, job)["problems"]
            return True, (f"ledger: job {jid} is a draft: no stage gate; the take is marked draft"
                          + (f"; notices: {' | '.join(notes)}" if notes else ""))

        def refused(problems):
            more = f" ({len(problems) - 1} more: fp sends {L.cli} {jid})" if len(problems) > 1 else ""
            return False, f"ledger: job {jid} is final and may not run: {problems[0]}{more}"

        # One judgement with readiness (final_judgement). A waiver covers only the rungs it names; the clip is held
        # unless it names blockout. The clip's own version must be approved: a newer version still pending does not
        # block a job cut from the approved one (2026-11-08), a newer APPROVED version does (re-cut the job).
        j = final_judgement(L, sc, job, list(videos or ()))
        w = j["waiver"]
        if j["rungs"]:
            return False, (f"ledger: job {jid} is final but earlier rung(s) are unmet: "
                           + "; ".join(f"{r} -> {cmd}" for r, cmd in j["rungs"])
                           + f"; or make it a draft: fp job {L.cli} {sc['id']} grade {jid} draft")
        if j["clip"]:
            return False, f"ledger: {j['clip']}"
        if j["problems"]:  # a final always needs its approved prompt and unchanged files (strict, waived or not)
            return refused(j["problems"])
        if w:
            return True, (f"ledger: job {jid} is final as it stands by the director's waiver of {w.get('date')} "
                          f"(unmet: {', '.join(j['waived']) or 'none'}); no stage gate")
        if track(sc) == "direct":
            return True, f"ledger: job {jid} is final on the direct track; every rung before prompt is met"
        bo, clip = current(slot("scene", sc, "blockout")), job["clip"]
        return True, (f"ledger: job {jid} is cut from the approved blockout {clip.get('blockout')}; clip unchanged"
                      + (f" (the scene's current blockout {bo['v']} is {bo.get('verdict')})" if bo and bo["v"] != clip.get("blockout") else ""))
    except (UserError, LedgerError, OSError) as e:
        return False, f"ledger: {e}; --go waits until the ledger reads"


def record_take(job_dir, take_path, *, usd, request_id, route, lint=None, error=None) -> str:
    """Runner hook: register a downloaded take, or a failed paid request's record, as a pending take of the job named
    by its folder, in the ledger found above that folder. Never raises: a ledger problem must not lose a paid take;
    the returned line says what happened. A request id already in the job's takes is not added twice."""
    try:
        job_dir = Path(job_dir).resolve()
        proj = next((d for d in (job_dir, *job_dir.parents) if (d / LEDGER).is_file()), None)
        if proj is None:
            return f"ledger: no {LEDGER} above {posix(job_dir)}; take not registered"
        with ledger_lock(proj):
            return _record_take(job_dir, Path(take_path).resolve(), usd, request_id, route, lint, error)
    except (UserError, LedgerError, OSError) as e:
        return f"ledger: {e}; take not registered"


def _record_take(job_dir: Path, f: Path, usd, request_id, route, lint, error) -> str:
    """record_take's body, under the ledger lock."""
    L, job, _ = job_ledger(job_dir)
    if L is None:
        return f"ledger: no {LEDGER} above {posix(job_dir)}; take not registered"
    if job is None:
        return (f"ledger: {L.data.get('project')} has no job {job_dir.name}; take not registered (register it: "
                f"fp job {L.cli} <sid> add {job_dir.name} ..., then fp take {L.cli} {job_dir.name} add {posix(f)})")
    dup = next((x for x in job["takes"] if request_id and x.get("request_id") == request_id), None)
    if dup:
        return f"ledger: request {request_id} is already take {dup['n']} of {job['id']}; nothing added"
    take, _ = add_take(job, f, L, usd=usd, request_id=request_id)
    note = f"runner {route}, request {request_id}"
    if usd is not None:
        note += f"; usd {money(usd)} is the runner's price estimate"
    note += f"; {lint_fact(lint)}"
    if error:
        note += (f"; FAILED at the provider: {error}; no video; billing not confirmed: check the dashboard, then "
                 f"fp take {L.cli} {job['id']} {take['n']} price --usd X")
    add_note(take, note, None, "claude")
    L.save(f"take {job['id']}/{take['n']} added by the {route} runner (pending): {take['path']} {money(usd)}"
           + (" FAILED" if error else ""))
    return f"ledger: take {job['id']}/{take['n']} registered (pending) {money(usd)} in {L.data.get('project')}"


def cmd_take(a):
    L = Ledger(a.project).load()
    kind_type, job, _ = resolve_scope(L.data, a.jid)
    if kind_type != "job":
        raise UserError(f"{a.jid} is a {kind_type}, not a job")
    args = a.args
    if a.t is not None and not a.note:
        raise UserError("--t anchors a --note; give the note too")
    symptoms = take_symptoms(a.symptom)
    rejecting = (args[0] == "add" and a.verdict == "rejected") or (len(args) == 2 and args[1] == "reject")
    check_symptoms(symptoms, "rejected" if rejecting else None, f"fp take {L.cli} {job['id']} N reject --symptom K")
    if args[0] == "add":
        if len(args) != 2:
            raise UserError("fp take <p> <jid> add <path> [--usd X] [--request-id ID] [--note ... [--t SEC]] "
                            "[--date ISO] [--verdict approved|rejected|pending]")
        if a.usd is not None and a.usd < 0:
            raise UserError("--usd must be >= 0")
        check_date(a.date)
        dup = next((x for x in job["takes"] if a.request_id and x.get("request_id") == a.request_id), None)
        if dup:  # as record_take: one request is one take
            raise UserError(f"request {a.request_id} is already take {dup['n']} of {job['id']}")
        verdict = a.verdict or "pending"
        take, sup = add_take(job, need_file(L, args[1]), L, a.usd, a.request_id, a.date, verdict, a.note, a.t)
        if symptoms:
            take["symptoms"] = symptoms
        n = take["n"]
        tail = f"; superseded take {', '.join(str(x['n']) for x in sup)}" if sup else ""
        tail += f"; symptoms {', '.join(symptoms)}" if symptoms else ""
        L.save(f"take {job['id']}/{n} added ({verdict}): {take['path']} {money(a.usd)}"
               + (f" ({a.note})" if a.note else "") + tail)
        print(f"take {job['id']}/{n} registered ({verdict}{tail}) {money(a.usd)}: {take['path']}")
        return 0
    if len(args) == 2 and args[1] == "price":  # a failed run's billing confirmed later, from the dashboard
        if a.usd is None or a.usd < 0:
            raise UserError("fp take <p> <jid> <N> price --usd X (X >= 0) [--note ...]")
        if a.request_id is not None or a.date or a.verdict or a.t is not None:
            raise UserError("take price takes --usd and --note only")
        take = find_take(job, args[0])
        was = take.get("usd")
        take["usd"] = a.usd
        if a.note:
            add_note(take, a.note, None, "claude")
        L.save(f"take {job['id']}/{take['n']} price {money(a.usd)} (was {money(was)})"
               + (f": {a.note}" if a.note else ""))
        print(f"take {job['id']}/{take['n']} price {money(a.usd)} (was {money(was)})")
        return 0
    if len(args) != 2 or args[1] not in ("approve", "reject"):
        raise UserError("fp take <p> <jid> <N> approve|reject [--note ...] [--t SEC]   |   <N> price --usd X")
    if a.usd is not None or a.request_id is not None or a.date or a.verdict:
        raise UserError("--usd, --request-id, --date and --verdict apply to take add")
    take = find_take(job, args[0])
    verdict = "approved" if args[1] == "approve" else "rejected"
    sup = decide(job["takes"], take, verdict)
    if symptoms:  # symptoms belong to the take's current rejection: a new verdict replaces or clears them
        take["symptoms"] = symptoms
    else:
        take.pop("symptoms", None)
    if a.note:
        add_note(take, a.note, a.t, "director")
    tail = f"; superseded take {', '.join(str(x['n']) for x in sup)}" if sup else ""
    tail += f"; symptoms {', '.join(symptoms)}" if symptoms else ""
    L.save(f"take {job['id']}/{take['n']} {verdict}" + (f": {a.note}" if a.note else "") + tail)
    print(f"take {job['id']}/{take['n']} {verdict}{tail}")
    for x in same_failure_notices_job(job) if verdict == "rejected" else ():
        print(f"notice: {x}")


def check_symptoms(symptoms, verdict: str | None, how: str | None = None) -> None:
    if symptoms and verdict != "rejected":
        raise refusal("Symptoms go with a rejection: they say why the take failed.", how)


def take_symptoms(given) -> list[str]:
    """--symptom as given (repeatable), each once, in the order given; unknown keys refused with the list."""
    keys = list(dict.fromkeys(given or []))
    unknown = [k for k in keys if k not in SYMPTOMS]
    if unknown:
        raise refusal(f"The symptom {', '.join(unknown)} is not one of: {', '.join(SYMPTOMS)}.")
    return keys


def cmd_cost(a):
    L = Ledger(a.project).load()
    if a.usd < 0:
        raise UserError("--usd must be >= 0")
    entry = {"date": now(), "usd": a.usd, "what": a.what}
    if a.route:
        entry["route"] = a.route
    if a.job:
        entry["job"] = a.job
    L.data["costs"].append(entry)
    L.save(f"cost {money(a.usd)}: {a.what}")
    print(f"cost {money(a.usd)} recorded: {a.what}")


def cmd_gate(a):
    """A world gate (method_proof, ...), or a film's finish gate: the film named by --film, else the only film."""
    L = Ledger(a.project).load()
    state = {"pass": "passed", "fail": "failed", "pending": "pending"}[a.state]
    gate = {"state": state, "date": now()}
    if a.evidence:
        gate["evidence"] = a.evidence
    if a.name == "finish":
        film = pick_film(L.data, a.film)
        film["finish"] = gate
        where = f" for film {film['id']}" if len(L.data.get("films") or []) > 1 else ""
    elif a.film is not None:
        raise refusal("Only the finish gate belongs to a film; the other gates are the world's.")
    else:
        L.data["gates"][a.name] = gate
        where = ""
    L.save(f"gate {a.name} {state}{where}" + (f": {a.evidence}" if a.evidence else ""))
    print(f"gate {a.name} {state}{where}")


def cmd_adopt(a):
    L = Ledger(a.project).load()
    kind_type, obj, _ = resolve_scope(L.data, a.scope)
    kind_type, obj = scope_owner(L.data, a, kind_type, obj, a.kind)
    sl = slot(kind_type, obj, a.kind)
    check_date(a.date)
    f = need_version(L, a.kind, a.path)
    check_turn_file(L, a.kind, f)
    inputs = previs_inputs(L, a.kind, f)
    entry = new_version(L, sl, f, note=a.note, v=norm_v(a.v) if a.v else None, date=a.date)
    if inputs:
        entry["inputs"] = inputs
    tail = ""
    if a.verdict != "pending":
        sup = decide(sl["versions"], entry, a.verdict)
        if a.verdict == "approved":
            sl["current"] = entry["v"]
        tail = f"; superseded {', '.join(x['v'] for x in sup)}" if sup else ""
    L.save(f"adopt {oid(obj)} {a.kind} {entry['v']} ({a.verdict}): {entry['path']}{tail}")
    print(f"{oid(obj)} {a.kind} {entry['v']} adopted ({a.verdict}{tail}); current {sl['current']}: {entry['path']}")


# --------------------------------------------------------------------------- what a change touches (Part 6)
FLAG_BY = ("claude", "director", "gemini", "platform")
FLAG_STATES = ("open", "addressed", "task", "ignored")
REPORT_BY = ("gemini", "claude")
LENGTH_TOL_S = 0.5


PACKAGE_VOLATILE = ("compiled", "written_by", "generated_by")  # stamps and markers: never a difference in the job
PACKAGE_UNREADABLE = "(package.json does not parse)"


def _diff_paths(a, b, path: str = "") -> list[str]:
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b), key=str):
            if k in PACKAGE_VOLATILE:
                continue
            out += _diff_paths(a.get(k), b.get(k), f"{path}.{k}" if path else str(k))
        return out
    return [] if a == b else [path or "(whole)"]


def package_drift(L: Ledger, sc: dict, job: dict, compiled: dict | None = None) -> list[str] | None:
    """Whether jobs/<jid>/package.json is what the job compiles to now (targets.compile), field by field, ignoring
    only PACKAGE_VOLATILE. None: no package written; []: it matches; else the differing fields as dotted paths
    ("h3.steps", "prompt.sha1", "continuity.segments"), or [PACKAGE_UNREADABLE]. The one check behind
    `fp affected` stale-package, the desk's written.stale and h3_run's ledger-changed check. Raises UserError when
    targets.py is missing or its compile fails."""
    f = L.dir / "jobs" / job["id"] / "package.json"
    if not f.is_file():
        return None
    try:
        written = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return [PACKAGE_UNREADABLE]
    if not isinstance(written, dict):
        return [PACKAGE_UNREADABLE]
    if compiled is None:
        try:
            compiled, _ = load_targets().compile(L, sc, job)
        except UserError:
            raise
        except Exception:  # the executor's failure: one sentence, never its text
            raise UserError(f"the compile of job {job['id']} failed inside targets.py")
    now_ = json.loads(json.dumps(compiled, default=str))  # the form it would be written in
    return _diff_paths(written, now_)


def package_facts(pkg: dict) -> dict:
    """The fields of a compiled package a take remembers and `fp affected` compares: prompt version and sha1, each
    ref's id, sha1 and role, the guide's sha1, the duration, and a chain's segments (panel id, its sha1, seed)."""
    prompt = pkg.get("prompt") if isinstance(pkg.get("prompt"), dict) else None
    guide = pkg.get("guide") if isinstance(pkg.get("guide"), dict) else None
    cont = pkg.get("continuity") if isinstance(pkg.get("continuity"), dict) else {}
    segs = cont.get("segments") if cont.get("mode") == "chain" and isinstance(cont.get("segments"), list) else []
    return {"prompt": {"v": prompt.get("v"), "sha1": prompt.get("sha1")} if prompt else None,
            "refs": [{"id": r.get("id"), "sha1": r.get("sha1"), "role": r.get("role")}
                     for r in pkg.get("refs") or [] if isinstance(r, dict)],
            "guide_sha1": guide.get("sha1") if guide else None, "duration_s": pkg.get("duration_s"),
            "segments": [{"panel": x.get("panel"), "sha1": x.get("sha1"), "seed": x.get("seed")}
                         for x in segs if isinstance(x, dict)]}


def made_with(L: Ledger, job: dict) -> dict | None:
    """A take's snapshot of jobs/<jid>/package.json at registration; None when there is none or it does not parse.
    Never raises (record_take must not lose a paid take)."""
    try:
        f = L.dir / "jobs" / job["id"] / "package.json"
        if not f.is_file():
            return None
        pkg = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(pkg, dict):
            return None
        return {"package_sha1": file_sha1(f), **package_facts(pkg), "compiled": pkg.get("compiled")}
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def facts_drift(then: dict, now_: dict, what: str) -> list[tuple[str, str]]:
    """(text, cause) for each remembered fact that differs from the current compile."""
    out = []
    p0, p1 = then.get("prompt"), now_.get("prompt")
    if (p0 or {}).get("v") != (p1 or {}).get("v"):
        out.append((f"{what} was made with prompt {(p0 or {}).get('v') or 'none'}; the current prompt is "
                    f"{(p1 or {}).get('v') or 'none'}", "prompt"))
    elif (p0 or {}).get("sha1") != (p1 or {}).get("sha1"):
        out.append((f"{what} was made with prompt {(p0 or {}).get('v')} before its file changed", "prompt file"))
    r0 = {r["id"]: r for r in then.get("refs") or []}
    r1 = {r["id"]: r for r in now_.get("refs") or []}
    for rid, r in r0.items():
        if rid not in r1:
            out.append((f"{what} was made with {rid}, which the job no longer sends", f"ref {rid}"))
        elif r.get("sha1") != r1[rid].get("sha1"):
            out.append((f"{what} was made with {rid} before it changed", f"ref {rid}"))
        elif r.get("role") != r1[rid].get("role"):
            out.append((f"{what} was made with {rid} as {r.get('role')}; it is {r1[rid].get('role')} now", f"ref {rid}"))
    for rid in r1:
        if rid not in r0:
            out.append((f"{what} was made without {rid}, which the job sends now", f"ref {rid}"))
    if then.get("guide_sha1") != now_.get("guide_sha1"):
        out.append((f"{what} was made with another guide video than the job's now", "guide"))
    s0, s1 = then.get("segments") or [], now_.get("segments") or []
    for k, (x0, x1) in enumerate(zip(s0, s1), 1):
        if x0.get("panel") != x1.get("panel"):
            out.append((f"{what} was made with {x0.get('panel')} as segment {k}'s panel; it is {x1.get('panel')} now",
                        f"segment {k}"))
        elif x0.get("sha1") != x1.get("sha1"):
            out.append((f"{what} was made with {x0.get('panel')} before it changed", f"ref {x0.get('panel')}"))
        if x0.get("seed") != x1.get("seed"):
            out.append((f"{what} was made with seed {x0.get('seed')} for segment {k}; it is {x1.get('seed')} now",
                        f"segment {k}"))
    if len(s0) != len(s1):
        out.append((f"{what} was made with {len(s0)} segment(s); the job has {len(s1)} now", "segments"))
    if then.get("duration_s") != now_.get("duration_s"):
        out.append((f"{what} was made at {then.get('duration_s')} s; the job is {now_.get('duration_s')} s now",
                    "duration"))
    return out


def scene_length(sc: dict) -> float | None:
    ends = [float(sh["range_s"][1]) for sh in sc["shots"]
            if isinstance(sh.get("range_s"), list) and len(sh["range_s"]) == 2]
    return max(ends) if ends else None


def scene_planned_s(L: Ledger, sc: dict) -> float | None:
    """A scene's planned seconds, the one rule for every reader: the end of its shots' ranges, else the sum of its
    ladder jobs' lengths, else its current plan's runtime; None when it has none of them."""
    own = scene_length(sc)
    if own:
        return own
    lengths = [float(d) for jb in ladder_jobs(sc)
               if isinstance(d := jb.get("duration_s"), (int, float)) and not isinstance(d, bool) and d > 0]
    if lengths:
        return num(round(sum(lengths), 3))
    return plan_runtime(L, sc)


def plan_runtime(L: Ledger, sc: dict) -> float | None:
    cur = current(slot("scene", sc, "plan"))
    if not cur:
        return None
    try:
        _, plan, _ = plan_check(L, cur)
        if plan is None or not plan.shots or not all(str(s["dur"]).replace(".", "", 1).isdigit() for s in plan.shots):
            return None
        return sum(float(s["dur"]) for s in plan.shots)
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return None


def _world_versions(data):
    """(kind, scope, entry) for each version of the films' story and script, then the world's song."""
    for f in films_in_order(data):
        for kind in FILM_KINDS:
            for x in ((f.get("artifacts") or {}).get(kind) or {}).get("versions", []):
                yield kind, film_scope(data, f), x
    for x in ((data.get("artifacts") or {}).get("song") or {}).get("versions", []):
        yield "song", PROJECT, x


def _entries(data):
    """(item key, where, entry) for every registered file: the desk's thread key of what owns it."""
    for kind, scope, x in _world_versions(data):
        yield kind, f"{scope} {kind} {x.get('v')}", x
    for sc in data["scenes"]:
        sid = sc["id"]
        for kind in KINDS["scene"]:
            for x in slot("scene", sc, kind)["versions"]:
                yield f"rung:{sid}/{kind}", f"{sid} {kind} {x.get('v')}", x
        for sh in sc["shots"]:
            for kind in KINDS["shot"]:
                for x in slot("shot", sh, kind)["versions"]:
                    yield f"shot:{sh['id']}", f"{sh['id']} {kind} {x.get('v')}", x
        for jb in sc["jobs"]:
            for x in slot("job", jb, "prompt")["versions"]:
                yield f"job:{jb['id']}", f"{jb['id']} prompt {x.get('v')}", x
        for kind in LEGACY["scene"]:
            for x in ((sc.get("artifacts") or {}).get(kind) or {}).get("versions", []):
                yield f"rung:{sid}/{kind}", f"{sid} {kind} {x.get('v')}", x
        for jb in sc["jobs"]:
            if jb.get("clip"):
                yield f"job:{jb['id']}", f"{jb['id']} clip", jb["clip"]
            for t in jb["takes"]:
                yield f"take:{jb['id']}/{t.get('n')}", f"{jb['id']} take {t.get('n')}", t
        for x in sc.get("audio") or []:
            yield f"audio:{sid}/{x.get('id')}", f"{sid} audio {x.get('id')}", x
    for x in library_of(data):
        yield f"library:{x.get('id')}", f"library {x.get('id')}", x


def file_problems(L: Ledger) -> list[tuple[str, str, dict, str]]:
    """(item, where, entry, MISSING|CHANGED) for each registered file that is gone or differs from its latest
    registration (what fp verify finds)."""
    latest = {}
    for item, where, x in _entries(L.data):
        if x.get("path"):
            latest[os.path.normcase(str(abs_path(L, x["path"]).resolve()))] = (item, where, x)
    out = []
    for item, where, x in latest.values():
        f = abs_path(L, x["path"])
        if not (f.is_file() or f.is_dir()):
            out.append((item, where, x, "MISSING"))
        elif x.get("sha1") and facts(f)[0] != x["sha1"]:
            out.append((item, where, x, "CHANGED"))
    return out


def affected(L: Ledger, film: dict | None = None) -> list[dict]:
    """Everything that no longer agrees, as facts: [{"item", "kind", "text", "cause"}], in a fixed order. Read-only.
    film: only what belongs to that film (its story, script, scenes and what they hold, its length)."""
    data, out = L.data, []

    def add(item, kind, text, cause):
        out.append({"item": item, "kind": kind, "text": text, "cause": cause})

    jobs = [(sc, jb) for sc in scenes_in_order(data) for jb in sc["jobs"]]
    lib = {x["id"]: x for x in library_of(data)}
    try:
        targets = load_targets()
    except UserError:
        targets = None
    for sc, jb in jobs:  # stale takes and packages, against what the model compiles to now
        jid, jdir = jb["id"], L.dir / "jobs" / jb["id"]
        if targets is None:
            break
        try:
            pkg, _ = targets.compile(L, sc, jb)
            now_ = package_facts(pkg)
        except Exception:  # the executor's own failure: the job is not compared, never a traceback
            continue
        for t in jb["takes"]:
            if t.get("made_with"):
                for text, cause in facts_drift(t["made_with"], now_, f"take {t['n']} of {jid}"):
                    add(f"take:{jid}/{t['n']}", "stale-take", text, cause)
        drift = package_drift(L, sc, jb, pkg)
        if drift == [PACKAGE_UNREADABLE]:
            add(f"job:{jid}", "stale-package", f"jobs/{jid}/package.json does not parse", "package")
        elif drift:
            add(f"job:{jid}", "stale-package", f"jobs/{jid}/package.json differs from what job {jid} compiles to "
                f"now: {', '.join(drift[:8])}" + (f" and {len(drift) - 8} more" if len(drift) > 8 else ""), "package")
        elif drift is None and any("made_with" in t for t in jb["takes"]):  # takes registered since v4; a v3 take predates packages
            add(f"job:{jid}", "stale-package", f"job {jid} has takes and no jobs/{jid}/package.json", "package")
    users: dict[str, list[str]] = {}  # file item -> the jobs and takes made with it
    for sc, jb in jobs:
        for r in jb.get("refs") or []:
            users.setdefault(f"library:{r.get('ref')}", []).append(f"job {jb['id']}")
        for s_ in (jb.get("h3") or {}).get("segments") or []:
            users.setdefault(f"library:{s_.get('panel')}", []).append(f"job {jb['id']}")
        for t in jb["takes"]:
            mw = t.get("made_with") or {}
            for rid in [r.get("id") for r in mw.get("refs") or []] + [x.get("panel") for x in mw.get("segments") or []]:
                users.setdefault(f"library:{rid}", []).append(f"take {jb['id']}/{t['n']}")
            users.setdefault(f"job:{jb['id']}", []).append(f"take {jb['id']}/{t['n']}")
    for item, where, x, state in file_problems(L):
        used = [] if item.startswith("take:") else sorted(set(users.get(item, [])))
        was = kept_words(L, x) if state != "MISSING" else None
        add(item, "changed-file", f"{where}: {x['path']} " + ("is missing" if state == "MISSING" else
                                                              "differs from the registered file")
            + (f"; the words it was registered with are kept in {was}" if was else "")
            + (f"; used by {', '.join(used)}" if used else ""), "missing" if state == "MISSING" else "sha1")
    for sc in scenes_in_order(data):  # lengths
        sid, length = sc["id"], scene_length(sc)
        ranges = {sh["id"]: sh["range_s"] for sh in sc["shots"] if isinstance(sh.get("range_s"), list)}
        for jb in sc["jobs"]:
            span = [ranges[s] for s in jb.get("shots") or [] if s in ranges]
            if span and jb.get("duration_s") is not None:
                total = sum(float(b) - float(a) for a, b in span)
                if abs(total - float(jb["duration_s"])) > LENGTH_TOL_S:
                    add(f"job:{jb['id']}", "length", f"job {jb['id']} runs {num(jb['duration_s'])} s; its shots "
                        f"span {num(round(total, 3))} s", "duration")
        runtime = plan_runtime(L, sc)
        finals = ladder_jobs(sc)
        if runtime is not None and finals:
            total = sum(float(jb.get("duration_s") or 0) for jb in finals)
            if abs(total - runtime) > LENGTH_TOL_S:
                add(f"scene:{sid}", "length", f"{sid}'s final jobs run {num(round(total, 3))} s; the plan runs "
                    f"{num(runtime)} s", "duration")
        length = runtime if runtime is not None else length
        if length is None:
            continue
        for x in sc.get("audio") or []:
            if float(x.get("at_s") or 0) >= length:
                add(f"audio:{sid}/{x['id']}", "length", f"sound {x['id']} starts at {num(x.get('at_s') or 0)} s, "
                    f"past {sid}'s {num(length)} s", "at")
        for kind, notes in [("scene", sc.get("notes") or [])] + [
                (k, (current(slot("scene", sc, k)) or {}).get("notes") or []) for k in ("previs", "blockout")]:
            for n in notes:
                if n.get("t") is not None and float(n["t"]) > length:
                    add(f"timeline:{sid}", "length", f"a {kind} note at {num(n['t'])} s is past {sid}'s "
                        f"{num(length)} s: {n.get('text')}", "note")
    for f in films_in_order(data):  # what two scenes of one film say of the same thing
        scenes = film_scenes(data, f)
        clashes = continuity.follow(scenes)
        for sc in scenes:
            for x in clashes[sc["id"]]["clashes"]:
                add(f"scene:{sc['id']}", "continuity", continuity.sentence(sc, x), x["field"])
    single = len(data.get("films") or []) == 1
    for f in films_in_order(data):  # each film's scenes against its target length (else the format's)
        scenes = film_scenes(data, f)
        target = film_target(data, f)
        lengths = [x for sc in scenes if (x := plan_runtime(L, sc) or scene_length(sc)) is not None]
        planned = bool(scenes) and all(plan_runtime(L, sc) is not None for sc in scenes)
        whose = "the project's" if single else f"film {f['id']}'s"
        if target and lengths and sum(lengths) > float(target) + LENGTH_TOL_S:
            add(PROJECT, "length", f"the scenes run {num(round(sum(lengths), 3))} s; {whose} target is "
                f"{num(target)} s", "target length")
        elif target and planned and sum(lengths) < float(target) - LENGTH_TOL_S:  # short once every scene is planned
            add(PROJECT, "length", f"every scene is planned and they run {num(round(sum(lengths), 3))} s; "
                f"{whose} target is {num(target)} s", "target length")

    def date_of(sl):  # when the current version's words are from: registered, or edited in place later
        c = current(sl)
        return (max(c.get("date") or "", c.get("edited") or "") or None) if c else None

    def edited_last(sl):  # the date date_of gives is an edit's
        c = current(sl) or {}
        return (c.get("edited") or "") > (c.get("date") or "")

    scripts, script_edited = {}, {}
    for f in films_in_order(data):
        story_edited, script_edited[f["id"]] = (edited_last(slot("film", f, k)) for k in FILM_KINDS)
        story, script = date_of(slot("film", f, "story")), date_of(slot("film", f, "script"))
        scripts[f["id"]] = script
        if story and script and script < story:  # older-than: built before what it is built from
            add("script", "older-than", ("the current script was written before the current story was last edited"
                                         if story_edited else
                                         "the current script was registered before the current story")
                + ("" if single else f" (film {f['id']})"), "story")
    for sc in scenes_in_order(data):
        sid = sc["id"]
        script = scripts.get(sc.get("film"))
        beats, plan = date_of(slot("scene", sc, "beats")), date_of(slot("scene", sc, "plan"))
        if script and beats and beats < script:
            add(f"rung:{sid}/beats", "older-than",
                f"{sid}'s current beats were written before the current script was last edited"
                if script_edited.get(sc.get("film")) else
                f"{sid}'s current beats were registered before the current script", "script")
        if beats and plan and plan < beats:
            add(f"rung:{sid}/plan", "older-than", f"{sid}'s current plan was registered before its current beats",
                "beats")
        live = {jb["id"] for jb in ladder_jobs(sc)}  # history jobs (off the ladder, not drafts) are not current work
        for jb in sc["jobs"]:
            if jb["id"] not in live and job_grade(jb) != "draft":
                continue
            prompt = date_of(slot("job", jb, "prompt"))
            if plan and prompt and prompt < plan:
                add(f"job:{jb['id']}", "older-than", f"job {jb['id']}'s current prompt was registered before "
                    f"{sid}'s current plan", "plan")
    for sc, jb in jobs:  # missing: a shot or a library entry the job names, a role with no file
        known = {sh["id"] for sh in sc["shots"]}
        for s in jb.get("shots") or []:
            if s not in known:
                add(f"job:{jb['id']}", "missing", f"job {jb['id']} names shot {s}, which {sc['id']} no longer has",
                    f"shot {s}")
        for r in jb.get("refs") or []:
            e = lib.get(r.get("ref"))
            if e is None:
                add(f"job:{jb['id']}", "missing", f"job {jb['id']} sends {r.get('ref')}, which is not in the library",
                    f"ref {r.get('ref')}")
            elif not abs_path(L, e.get("path") or "").is_file():
                add(f"job:{jb['id']}", "missing", f"job {jb['id']}'s {r.get('role')} {r.get('ref')} has no file: "
                    f"{e.get('path')}", f"ref {r.get('ref')}")
        for s in ((jb.get("h3") or {}).get("segments") or []):
            if s.get("panel") not in lib:
                add(f"job:{jb['id']}", "missing", f"job {jb['id']}'s chain panel {s.get('panel')} is not in the "
                    f"library", f"ref {s.get('panel')}")
    cast = data["bible"].get("cast") or {}
    for sc in scenes_in_order(data):  # spoken lines: a sound made from an older text or voice; a speaker with no voice
        sid, lines = sc["id"], {ln["id"]: ln for ln in sc.get("lines") or []}
        for x in sc.get("audio") or []:
            mf = x.get("made_from")
            if not mf:
                continue
            ln = lines.get(mf.get("line"))
            if ln is None:
                add(f"audio:{sid}/{x['id']}", "missing", f"sound {x['id']} was made from line {mf.get('line')}, which "
                    f"{sid} no longer has", f"line {mf.get('line')}")
                continue
            if mf.get("text_sha1") != text_sha1(ln["text"]):
                add(f"line:{sid}/{ln['id']}", "stale-voice", f"sound {x['id']} was made from an earlier text of line "
                    f"{ln['id']}", "text")
            now_voice = line_voice(data, ln)
            if mf.get("voice_id") != now_voice:
                add(f"line:{sid}/{ln['id']}", "stale-voice", f"sound {x['id']} of line {ln['id']} was spoken with "
                    f"voice {mf.get('voice_id') or 'none'}; the line's voice is {now_voice or 'none'} now", "voice")
        for ln in lines.values():
            if not line_voice(data, ln):
                who = ln.get("who")
                add(f"line:{sid}/{ln['id']}", "missing", f"line {ln['id']}'s speaker {who} has no voice"
                    + ("" if who == NARRATOR or who in cast else f" ({who} is not in the cast)"), f"voice {who}")
    for r in data.get("reports") or []:
        of = abs_path(L, r.get("of") or "")
        if not r.get("of") or not (of.is_file() or of.is_dir()):
            add(r["item"], "stale-report", f"report {r['id']} ({r.get('by')}): the reviewed file {r.get('of')} is "
                "gone", "missing")
        elif facts(of)[0] != r.get("of_sha1"):
            add(r["item"], "stale-report", f"report {r['id']} ({r.get('by')}) reviewed {r.get('of')} before it "
                "changed", "sha1")
    if film is not None:
        out = [x for x in out if item_in_film(data, x["item"], x["text"], film)]
    return out


def item_in_film(data, item: str, text: str, film: dict) -> bool:
    """Whether an item key belongs to the film: its story and script, its scenes and what they hold, its length."""
    scenes = film_scenes(data, film)
    sids = {sc["id"] for sc in scenes}
    ids = sids | {x["id"] for sc in scenes for x in (*sc["shots"], *sc["jobs"])}
    if item in ("story", "script"):
        return len(data.get("films") or []) == 1 or f"(film {film['id']})" in text
    if item == PROJECT:
        return len(data.get("films") or []) == 1 or f"film {film['id']}'s" in text
    m = re.fullmatch(r"(?:scene|timeline|shot|job):(.+)|(?:rung|take|audio|line):([^/]+)/.+", item)
    return bool(m) and (m.group(1) or m.group(2)) in ids


def cmd_affected(a):
    L = Ledger(a.project).load()
    found = affected(L, find_film(L.data, a.film) if a.film else None)
    if a.json:
        print(json.dumps(found, indent=2, ensure_ascii=False))
        return 0
    for x in found:
        print(f"{x['kind']:<13} {x['item']}: {x['text']}")
    print(f"affected: {len(found)}")
    return 0


ITEM_RE = re.compile(r"(project|story|script|song)|(scene|timeline):(.+)|rung:([^/]+)/(.+)|(shot|job):(.+)|"
                     r"take:([^/]+)/(\d+)|audio:([^/]+)/(.+)|(cast|location|ref|library):(.+)|line:([^/]+)/(.+)")


def item_scene(key) -> str | None:
    """The scene a thread key names in itself: the scene, its timeline, a rung, a sound or a line of it."""
    m = ITEM_RE.fullmatch(str(key or "").strip())
    return m and ((m.group(3) if m.group(2) else None) or m.group(4) or m.group(10) or m.group(14))


def check_item(L: Ledger, key: str) -> str:
    """A desk thread key, shape checked; its scene, job, shot or entry must exist."""
    data = L.data
    m = ITEM_RE.fullmatch((key or "").strip())
    if not m:
        raise refusal(f"'{key}' does not name a part of the project (the project, story, script, song, a scene, "
                      f"step, shot, job, take, timeline, sound, cast member, location, reference, library entry or "
                      f"line).", "project, story, script, scene:<sid>, rung:<sid>/<kind>, shot:<id>, job:<jid>, "
                      "take:<jid>/<n>, timeline:<sid>, audio:<sid>/<aNN>, cast:<name>, location:<name>, ref:<path>, "
                      "library:<rNNN>, line:<sid>/<lNN>, song")
    key = m.group(0)
    if m.group(2):
        find_scene(data, m.group(3))
    elif m.group(4):
        sc = find_scene(data, m.group(4))
        if m.group(5) not in KINDS["scene"] + LEGACY["scene"]:
            raise UserError(f"'{m.group(5)}' is not a scene kind")
    elif m.group(6):
        cat = m.group(6)
        if not any(c == cat for c, _, _ in id_owners(data, m.group(7))):
            raise UserError(f"no {cat} {m.group(7)}")
    elif m.group(8):
        job = next((o for c, o, _ in id_owners(data, m.group(8)) if c == "job"), None)
        if job is None:
            raise UserError(f"no job {m.group(8)}")
        find_take(job, m.group(9))
    elif m.group(10):
        sc = find_scene(data, m.group(10))
        if not any(x["id"] == m.group(11) for x in sc.get("audio") or []):
            raise UserError(f"scene {sc['id']} has no audio {m.group(11)}")
    elif m.group(12):
        cat, name = m.group(12), m.group(13)
        if cat == "library":
            find_ref(data, name)
        elif cat == "ref":
            if locate(L, name, "any") is None:
                raise UserError(f"file not found: {name}")
        elif name not in (data["bible"].get("cast" if cat == "cast" else "locations") or {}):
            raise UserError(f"no {cat} {name}")
    elif m.group(14):
        find_line(find_scene(data, m.group(14)), m.group(15))
    return key


def next_id(items: list[dict], prefix: str, data: dict, seq_key: str, width: int = 3) -> tuple[str, int]:
    issued = [int(m.group(1)) for x in items if (m := re.fullmatch(prefix + r"(\d+)", x["id"]))]
    n = max([data.get(seq_key) or 0, *issued]) + 1  # a removed id is never reused
    return f"{prefix}{n:0{width}d}", n


def cmd_flag(a):
    """Judged problems on an item (Claude, the director, Gemini, the platform). Nothing is blocked by a flag."""
    L = Ledger(a.project).load()
    flags = L.data.setdefault("flags", [])
    if a.op == "list":
        hits = [x for x in flags if (not a.state or x.get("state") == a.state) and (not a.item or x["item"] == a.item)]
        if a.json:
            print(json.dumps(hits, indent=2, ensure_ascii=False))
        elif not hits:
            print("no flags")
        for x in hits if not a.json else ():
            print(f"{x['id']} [{x['state']}] {x['item']} by {x['by']}: {x['text']}"
                  + (f" (cause: {x['cause']})" if x.get("cause") else "") + (f" | note {x['note']}" if x.get("note") else ""))
        return 0
    if a.op == "add":
        if a.target or a.state or a.note is not None:
            raise refusal("Adding a flag takes no flag id.", f"fp flag {L.cli} add --item KEY --text T [--cause C] [--by B]")
        if not a.item or a.text is None:
            raise refusal("A new flag needs what it is about and what it says.", f"fp flag {L.cli} add --item KEY --text T")
        item = check_item(L, a.item)
        text = free_text(a.text, "the flag's text", ABOUT_MAX)
        if not text:
            raise refusal("The flag's text is empty.")
        fid, n = next_id(flags, "F", L.data, "flags_seq")
        entry = {"id": fid, "item": item, "text": text, "cause": free_text(a.cause or "", "the cause", ABOUT_MAX),
                 "by": a.by, "state": "open", "date": now(), "note": ""}
        flags.append(entry)
        L.data["flags_seq"] = n
        L.save(f"flag {fid} on {item} by {a.by}: {text}")
        print(f"flag {fid} added on {item} (open)")
        return 0
    if not a.target or not a.state:
        raise refusal("Name the flag to change.", f"fp flag {L.cli} set FNNN --state open|addressed|task|ignored [--note T]")
    if a.item or a.text is not None or a.cause is not None:
        raise refusal("A flag's state and note are all that change.")
    entry = next((x for x in flags if x["id"] == a.target), None)
    if entry is None:
        raise UserError(f"no flag {a.target} (have: {', '.join(x['id'] for x in flags) or 'none'})")
    was = entry["state"]
    entry["state"] = a.state
    if a.note is not None:
        entry["note"] = free_text(a.note, "the note", ABOUT_MAX)
    L.save(f"flag {entry['id']} {a.state} (was {was})" + (f": {entry['note']}" if entry["note"] else ""))
    print(f"flag {entry['id']} {a.state} (was {was})")
    return 0


def cmd_report(a):
    """A reviewer's written report, kept as a file and registered on the item it reviews."""
    L = Ledger(a.project).load()
    reports = L.data.setdefault("reports", [])
    if a.op == "list":
        hits = [x for x in reports if not a.item or x["item"] == a.item]
        if a.json:
            print(json.dumps(hits, indent=2, ensure_ascii=False))
        elif not hits:
            print("no reports")
        for x in hits if not a.json else ():
            print(f"{x['id']} {x['item']} by {x['by']}" + (f" ({x['model']})" if x.get("model") else "")
                  + f" {x['date']}: {x['path']} (of {x.get('of')})")
        return 0
    if not a.item or not a.file or not a.of or not a.by:
        raise UserError("fp report <p> add --item KEY --by gemini|claude --file <report.md> --of <reviewed file> "
                        "[--model M]")
    item = check_item(L, a.item)
    rep, of = need_file(L, a.file), locate(L, a.of, "any")
    if of is None:
        raise UserError(f"file or directory not found: {a.of}")
    rid, n = next_id(reports, "R", L.data, "reports_seq")
    entry = {"id": rid, "item": item, "by": a.by, "model": free_text(a.model or "", "--model", 120) or None,
             "path": store_path(L, rep), "sha1": facts(rep)[0], "of": store_path(L, of), "of_sha1": facts(of)[0],
             "date": now()}
    reports.append(entry)
    L.data["reports_seq"] = n
    L.save(f"report {rid} on {item} by {a.by}: {entry['path']} of {entry['of']}")
    print(f"report {rid} registered on {item}: {entry['path']}")
    return 0


def ref_kind(f: Path) -> str:
    for kind, exts in REF_KINDS.items():
        if f.suffix.lower() in exts:
            return kind
    raise UserError(f"{f.name} is not a reference file the library takes: "
                    + "; ".join(f"{k} {' '.join(v)}" for k, v in REF_KINDS.items()))


def long_text(text: str, what: str, limit: int) -> str:
    """Words kept as written (line breaks kept, only the outer whitespace trimmed): a lock's text, a picture's prompt.
    No control characters but line breaks and tabs, within `limit`."""
    if any(unicodedata.category(ch) == "Cc" and ch not in "\n\t\r" for ch in text):
        raise UserError(f"{what} holds a control character")
    text = text.replace("\r\n", "\n").strip()
    if len(text) > limit:
        raise UserError(f"{what} is too long: keep it under {limit} characters")
    return text


def text_or_file(L: Ledger, text: str | None, file: str | None, what: str, limit: int) -> str | None:
    """--text T | --file F (or --prompt / --prompt-file): the words, or None when neither is given."""
    if text is not None and file is not None:
        raise refusal(f"Give {what} as words or as a file, not both.")
    if file is not None:
        f = need_file(L, file)
        try:
            text = f.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            raise refusal(f"{f.name} is not a text file that can be read.")
    return None if text is None else long_text(text, what, limit)


def check_named(data, what: str, names: list[str]) -> None:
    """The cast, locations (what: location) and scenes a library entry names are in the project."""
    known = {sc["id"] for sc in data["scenes"]} if what == "scene" else \
        data["bible"].get("cast" if what == "cast" else "locations") or {}
    unknown = [n for n in names if n not in known]
    if unknown:
        raise refusal(f"The {what} named {', '.join(unknown)} is not in the project (have: "
                      f"{', '.join(sorted(known)) or 'none'}).")


def ref_fields(L: Ledger, a, entry: dict) -> list[str]:
    """Apply --tags, --about, --cast, --location, --scene, --route, --surface, --prompt|--prompt-file, --uses to a
    library entry (each replaces; "" clears), and --real, --real-refs; returns the names of the fields changed. Cast,
    locations and scenes must exist in the ledger."""
    was, changed = dict(entry), []
    if a.tags is not None:
        tags = []
        for t in name_list(a.tags.lower()):
            if not TAG_RE.fullmatch(t):
                raise UserError(f"bad tag '{t}': lowercase letters, digits and -, at most 32 characters")
            if t not in tags:
                tags.append(t)
        if len(tags) > TAGS_MAX:
            raise UserError(f"{len(tags)} tags: keep it to {TAGS_MAX}")
        entry["tags"] = tags
        changed.append("tags")
    if a.about is not None:
        entry["about"] = free_text(a.about, "the description", ABOUT_MAX)
        changed.append("about")
    for flag, key in (("cast", "cast"), ("location", "locations"), ("scene", "scenes")):
        value = getattr(a, flag)
        if value is None:
            continue
        names = list(dict.fromkeys(name_list(value)))
        check_named(L.data, flag, names)
        entry[key] = names
        changed.append(key)
    if a.route is not None:
        if a.route and a.route not in LIB_ROUTES:
            raise refusal(f"The route '{a.route}' is not one of: {', '.join(LIB_ROUTES)}.")
        entry["route"] = a.route or None
        changed.append("route")
    if a.surface is not None:
        entry["surface"] = free_text(a.surface, "the surface", 120) or None
        changed.append("surface")
    prompt = text_or_file(L, a.prompt, a.prompt_file, "the prompt", PROMPT_MAX)
    if prompt is not None:
        entry["prompt"] = prompt or None
        changed.append("prompt")
    if a.fields_of is not None and a.fields is None:
        raise refusal("The mark of a prompt goes with its nine fields.", "--fields JSON --fields-of MARK")
    if a.fields is not None:
        if prompt is not None:
            raise refusal("Give the prompt as one text or as its nine fields, not both.")
        if a.fields_of is not None and a.fields_of != krea_prompt.text_mark(krea_prompt.words_of(entry)):
            raise refusal(f"The prompt of {entry['id']} was changed after it was split into these fields, so they were not saved. "
                          "Open the prompt again to work from the new one.")
        fields = prompt_fields(L.data, entry, a.fields)
        if not krea_prompt.words_of(entry).strip() or fields != krea_prompt.text_of(krea_prompt.fields_of(entry)[0]):
            entry["prompt"] = krea_prompt.join(fields) or None  # fields as they were split change no word of the prompt
        entry.pop("prompt_fields", None)
        if entry["prompt"] and krea_prompt.join(fields) == entry["prompt"]:
            entry["prompt_fields"] = fields
        if len(entry["prompt"] or "") > PROMPT_MAX:
            raise refusal(f"The nine fields together are too long: keep the prompt under {PROMPT_MAX} characters.")
        changed.append("prompt")
    elif prompt is not None:
        entry.pop("prompt_fields", None)  # they were the words before
    if a.uses is not None:
        if a.uses.strip() and not a.uses.strip().isdigit():
            raise refusal(f"The number of generations '{a.uses}' is not a whole number from 0 up.")
        entry["uses"] = int(a.uses) if a.uses.strip() else None
        changed.append("uses")
    changed += set_real(L, a, "library", entry["id"], entry)
    check_real_kept(L.data, "library", entry["id"], was, entry)
    return changed


REF_FIELD_FLAGS = ("tags", "about", "cast", "location", "scene", "route", "surface", "prompt", "prompt_file", "fields", "uses",
                   *real_designs.FIELDS)


def krea_fields(data, entry: dict) -> tuple[dict, bool]:
    """(the nine fields of a wanted Krea picture, whether they are on record): its own, its prompt split into them, or with
    no prompt what the world has written about what it shows."""
    if krea_prompt.words_of(entry).strip():
        return krea_prompt.fields_of(entry)
    bible, named = data["bible"], links(entry, "scenes")
    return krea_prompt.prefill(entry, bible.get("cast") or {}, bible.get("locations") or {}, data.get("locks") or [],
                               [{**continuity.view(sc), "places": continuity.places(sc)} for sc in data["scenes"] if sc["id"] in named]), False


HAND_ROUTES = ("nano-banana-3", "by-hand")  # made by the director outside barsheet, which sends nothing
HAND_DIR = "by_hand"  # <project>/by_hand/<rNNN>/: the prompt and copies of the references, to work from
HAND_LIST = "prepared.json"


def hand_references(L: Ledger, entry: dict) -> list[tuple[str, Path]]:
    """What goes along with a picture made by hand, [(what it is, the file)]: the sheets of its cast and the plates of its
    places, each with the source pictures of one that is a real design, in the order the prompt names them, then the
    others, then the picture's own source pictures; one that is not there is left out."""
    out, bible, words = [], L.data["bible"], krea_prompt.words_of(entry).lower()
    lib = {x["id"]: x for x in library_of(L.data)}

    def put(what, stored, at):
        f = L.dir / stored if isinstance(stored, str) and stored.strip() else None  # an absolute path stays itself
        if f and f.is_file() and all(f != g for _, g, _ in out):
            out.append((what, f, at))

    for kind, key, what in (("cast", "cast", "sheet"), ("locations", "locations", "plate")):
        for name in links(entry, key):
            one, at = (bible.get(kind) or {}).get(name) or {}, words.find(str(name).lower())
            at = at if at >= 0 else len(words)
            put(f"{name}'s {what}", one.get(what), at)
            for rid in real_designs.refs(one):
                put(f"source picture {rid}", (lib.get(rid) or {}).get("path"), at)
    for rid in real_designs.refs(entry):
        put(f"source picture {rid}", (lib.get(rid) or {}).get("path"), len(words) + 1)
    return [(what, f) for what, f, at in sorted(out, key=lambda x: x[2])]


def prepare_by_hand(L: Ledger, entry: dict) -> tuple[Path, dict]:
    """The folder the director works from: prompt.txt and numbered copies of the references, with a list of both. What an
    earlier press put there goes first; any other file in it stays."""
    rid = entry["id"]
    if not entry.get("wanted"):
        raise refusal(f"Library {rid} already has its file. Ask for another like it.")
    if entry.get("route") not in HAND_ROUTES:
        raise refusal(f"Library {rid} is not made by hand. Set its route first.")
    prompt = krea_prompt.words_of(entry).strip()
    if not prompt:
        raise refusal(f"Library {rid} has no prompt yet. Write one first.")
    folder = L.dir / HAND_DIR / rid
    try:
        return folder, lay_out(L, entry, folder, prompt)
    except OSError:
        raise refusal(f"The folder {HAND_DIR}/{rid} could not be written: a file in it may be open in another program. "
                      "Close it and press again.")


def lay_out(L: Ledger, entry: dict, folder: Path, prompt: str) -> dict:
    """The list goes first, marked unfinished, and again when all is there: a copy that fails halfway is on it, so the next
    press takes it away."""
    if os.path.normcase(folder.resolve()) != os.path.normcase(L.dir.resolve() / HAND_DIR / entry["id"]):
        raise refusal(f"The folder {HAND_DIR}/{entry['id']} leads to another place on this PC, so nothing was put there. "
                      "Take that link away and press again.")
    folder.mkdir(parents=True, exist_ok=True)
    for x in hand_list(L, entry["id"], unfinished=True).get("references", []):
        if re.match(r"\d\d_", Path(x["copy"]).name):  # only a copy this made
            (folder / Path(x["copy"]).name).unlink(missing_ok=True)
    refs, files = [], []
    for n, (what, f) in enumerate(hand_references(L, entry), 1):
        copy_name = f"{n:02d}_{re.sub(r'[^A-Za-z0-9-]+', '_', what.replace(chr(39) + 's', '')).strip('_')}{f.suffix.lower()}"
        refs.append({"what": what, "path": store_path(L, f), "copy": copy_name})
        files.append(f)
    done = {"date": now(), "route": entry["route"], "prompt": prompt, "references": refs}
    write = lambda x: (folder / HAND_LIST).write_text(json.dumps(x, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")  # noqa: E731
    write({**done, "unfinished": True})
    for f, x in zip(files, refs):
        shutil.copyfile(f, folder / x["copy"])
    (folder / "prompt.txt").write_text(prompt + "\n", encoding="utf-8")
    write(done)
    return done


def hand_list(L: Ledger, rid: str, unfinished: bool = False) -> dict:
    """What was last prepared for a picture made by hand; {} when nothing was, or it does not read. One that was not
    finished counts only when asked for."""
    try:
        x = json.loads((L.dir / HAND_DIR / rid / HAND_LIST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(x, dict) or not isinstance(x.get("prompt"), str) or not isinstance(x.get("references"), list):
        return {}
    if x.get("unfinished") and not unfinished:
        return {}
    x["references"] = [y for y in x["references"] if isinstance(y, dict) and all(isinstance(y.get(k), str) for k in ("what", "path", "copy"))]
    return x


def krea_check(data, entry: dict) -> list[dict]:
    """The Krea guide's rows for a picture's prompt as it stands (krea_prompt.check)."""
    fields = krea_prompt.fields_of(entry)[0]
    return krea_prompt.check(fields, bool(entry.get("cast")), looks.resolve(data, entry)["recipe"])


def say_check(L: Ledger, entry: dict) -> None:
    """Print those rows, and whether the prompt passes."""
    rows = krea_check(L.data, entry)
    for x in rows:
        print(f"{'look at' if x['note'] else 'fails'} {x['field']} ({x['label']}): {x['says']}")
    print(f"library {entry['id']}: the prompt " + ("passes" if krea_prompt.passes(rows) else "does not pass")
          + f" the Krea guide ({krea_prompt.GUIDE})")


def prompt_fields(data, entry: dict, text: str) -> dict:
    """The nine fields after `--fields`, a JSON object of field names and words: the ones it names, over the others as they
    stand."""
    try:
        given = json.loads(text)
    except ValueError:
        given = None
    if not isinstance(given, dict) or not given or not all(isinstance(v, str) for v in given.values()):
        raise refusal("The prompt's fields are names, each with its words.", "names: " + ", ".join(krea_prompt.FIELDS))
    strange = [k for k in given if k not in krea_prompt.FIELDS]
    if strange:
        raise refusal(f"'{strange[0]}' is not one of the nine fields.", "names: " + ", ".join(krea_prompt.FIELDS))
    if entry.get("kind") != "image" or entry.get("route") != looks.ROUTE:
        raise refusal(f"Library {entry['id']} is not a picture on the Krea 2 route, so its prompt has no nine fields.")
    out = krea_fields(data, entry)[0]
    for k, v in given.items():
        out[k] = free_text(v, f"the field {krea_prompt.LABELS[k].lower()}", krea_prompt.FIELD_MAX)
    return krea_prompt.text_of(out)


def ref_cell(x: dict) -> str:
    bits = [f"{x['id']} {x.get('kind')} " + ("(wanted)" if x.get("wanted") else str(x.get("path")))]
    if x.get("state"):  # absent reads as draft and is not shown
        bits.append(f"[{x['state']}]")
    if x.get("tags"):
        bits.append(f"[{', '.join(x['tags'])}]")
    for key in ("cast", "locations", "scenes"):
        if x.get(key):
            bits.append(f"{key} {', '.join(x[key])}")
    for key in ("route", "surface", "uses"):
        if x.get(key) is not None:
            bits.append(f"{key} {x[key]}")
    if real_designs.source(x):
        bits.append(f"real, from {real_designs.source(x)}" + (f" (source pictures {', '.join(real_designs.refs(x))})"
                                                              if real_designs.refs(x) else ""))
    if x.get("about"):
        bits.append(f"- {x['about']}")
    return " ".join(bits)


def check_one_entry(lib: list[dict], stored: str, entry: dict, how: str | None = None) -> None:
    """One file is one library entry."""
    dup = next((x for x in lib if x.get("path") == stored and x is not entry), None)
    if dup:
        raise refusal(f"{stored} is already library entry {dup['id']}; change that entry instead.",
                      how and how.replace("rNNN", dup["id"]))


def check_filled(entry: dict, state: str, how: str | None = None) -> None:
    """A wanted entry stays draft until it is filled."""
    if entry.get("wanted") and state in ("tested", "locked"):
        raise refusal(f"{entry['id']} has no file yet. Fill it first.", how)


def library_file(L: Ledger, lib: list[dict], entry: dict, f: Path) -> str:
    """Put a file into a library entry; one file is one entry."""
    stored = store_path(L, f)
    check_one_entry(lib, stored, entry, f"fp ref {L.cli} set rNNN ...")
    sha, size, _ = facts(f)
    entry.update({"path": stored, "sha1": sha, "bytes": size})
    return stored


def want_after(L: Ledger, a, src: dict) -> dict:
    """A wanted picture asked for after one that is there. `another`: the same words, look and references, for a new seed;
    `same-look`: its look only, for a subject the director names. The look goes along as it was made with."""
    if src.get("kind") != "image" or src.get("wanted"):
        raise refusal(f"Library {src['id']} is not a picture that is there, so nothing can be made like it.")
    lib, made = L.data["library"], looks.made_with(src)
    rid, n = next_id(lib, "r", L.data, "library_seq")
    entry = {"id": rid, "kind": "image", "wanted": True, "tags": list(src.get("tags") or []), "about": "", "cast": [],
             "locations": [], "scenes": [], "state": "draft", "date": now(),
             "route": looks.ROUTE if made else src.get("route"), "like": looks.like_of(src)}
    if a.op == "another":
        hand = looks.as_dict(src.get("made_with"))  # what was laid out for one made by hand
        entry.update({"about": src.get("about") or f"another like {src['id']}",
                      "prompt": made.get("prompt") or (hand.get("by") == "hand" and hand.get("prompt")) or src.get("prompt"),
                      **{k: list(src.get(k) or []) for k in ("cast", "locations", "scenes")},
                      **{k: copy.deepcopy(src[k]) for k in real_designs.FIELDS if src.get(k)}})
        if entry["prompt"] and krea_prompt.fields_of({**src, "prompt": entry["prompt"]})[1]:
            entry["prompt_fields"] = dict(src["prompt_fields"])
    else:
        if not made:
            raise refusal(f"The look of library {src['id']} was not recorded, so it cannot be used for another subject.")
        if not free_text(a.about or "", "the description", ABOUT_MAX):
            raise refusal("Say what the new picture shows.", "--about T")
    ref_fields(L, a, entry)
    lib.append(entry)
    L.data["library_seq"] = n
    return entry


def changed_since(entry: dict, prompt: str) -> dict:
    """{"changed": True} for made_with when the entry's prompt is no longer the one its picture was made from."""
    return {} if krea_prompt.words_of(entry).strip() == prompt.strip() else {"changed": True}


def record_still(proj: Path, rid: str, file: Path, made: dict) -> str:
    """Runner hook: the picture a local render made fills its wanted entry, with what made it. Never raises: the picture
    is on disk; the returned line says what happened."""
    try:
        with ledger_lock(proj):
            L = Ledger(str(proj)).load()
            entry = find_ref(L.data, rid)
            if not entry.get("wanted"):
                return f"ledger: library {rid} already has its file; the new picture is not registered"
            check_unlocked("library", rid, entry)
            stored = library_file(L, L.data["library"], entry, Path(file))
            entry.pop("wanted")
            entry.pop("look", None)  # chosen for the making; made_with says which it was
            entry["made_with"] = {**made, **changed_since(entry, made["prompt"])}
            L.save(f"library {rid} filled by a local render: {stored}, seed {made['recipe']['sampler']['seed']}")
            return f"ledger: library {rid} registered (draft): {stored}" + (
                "; its prompt was changed while it was made, and what made it names the one that was sent"
                if entry["made_with"].get("changed") else "")
    except (UserError, LedgerError, OSError) as e:
        return f"ledger: {str(e).splitlines()[0]}; the picture is not registered"


def cmd_ref(a):
    """The reference library: one entry per file the project uses as a reference, or wanted before its file exists.
    The file is never copied or moved; an id is never reused."""
    L = Ledger(a.project).load()
    lib = L.data.setdefault("library", [])
    if a.op == "list":
        if a.target or a.value:
            raise UserError(f"unexpected argument '{a.target or a.value}'")
        if any(getattr(a, k) is not None for k in REF_FIELD_FLAGS):
            raise refusal("A tag filter is for the list; the fields belong to adding and changing an entry.")
        hits = [x for x in lib if not a.tag or a.tag.lower() in (x.get("tags") or [])]
        if not hits:
            print("no library entries" + (f" tagged {a.tag}" if a.tag else ""))
        for x in hits:
            print(ref_cell(x))
        return 0
    if a.tag is not None:
        raise refusal("A tag filter is for the list; give the tags themselves to add or change an entry.")
    if a.op != "state" and (a.evidence is not None or a.note is not None):
        raise refusal("Evidence and a note go with a state change.",
                      f"fp ref {L.cli} state rNNN {'|'.join(ASSET_STATES)} [--evidence E] [--note T]")
    if a.op != "want" and a.kind is not None:
        raise refusal("A kind is given when a picture or sound is wanted; a file's kind comes from the file.")
    if a.op == "want":
        if a.target or a.value:
            raise UserError(f"unexpected argument '{a.target or a.value}': want numbers the entry itself")
        if a.kind not in REF_KINDS:
            raise refusal(f"Say what kind of file is wanted: {', '.join(REF_KINDS)}.",
                          f"fp ref {L.cli} want --kind image --about T [--route R] [--prompt T]")
        if not free_text(a.about or "", "the description", ABOUT_MAX):
            raise refusal("Say what the wanted file shows or holds.", "--about T")
        if a.surface is not None or a.uses is not None:
            raise refusal("Where it was made and how many generations it took are given when the file comes back.",
                          f"fp ref {L.cli} fill rNNN FILE --surface T --uses N")
        rid, n = next_id(lib, "r", L.data, "library_seq")
        entry = {"id": rid, "kind": a.kind, "wanted": True, "tags": [], "about": "", "cast": [], "locations": [],
                 "scenes": [], "state": "draft", "date": now()}
        ref_fields(L, a, entry)
        lib.append(entry)
        L.data["library_seq"] = n
        L.save(f"library {rid} wanted: {a.kind} \"{entry['about']}\"" + (f", route {entry['route']}"
                                                                         if entry.get("route") else ""))
        print(f"library {rid} wanted: {ref_cell(entry)}")
        return 0
    if not a.target:
        raise refusal("Name the file to add." if a.op == "add" else "Name the library entry.",
                      f"fp ref {L.cli} {a.op} " + ("PATH [...]" if a.op == "add" else "rNNN"))
    if a.op not in ("state", "fill") and a.value is not None:
        raise UserError(f"unexpected argument '{a.value}'")

    if a.op == "add":
        f = need_file(L, a.target)
        kind = ref_kind(f)
        issued = [int(m.group(1)) for x in lib if (m := re.fullmatch(r"r(\d+)", x["id"]))]
        n = max([L.data.get("library_seq") or 0, *issued]) + 1  # a removed id is never reused
        entry = {"id": f"r{n:03d}", "path": None, "kind": kind, "tags": [], "about": "", "cast": [],
                 "locations": [], "scenes": [], "sha1": None, "bytes": None, "date": now()}
        stored = library_file(L, lib, entry, f)
        ref_fields(L, a, entry)
        lib.append(entry)
        L.data["library_seq"] = n
        L.save(f"library {entry['id']} added: {kind} {stored}")
        print(f"library {entry['id']} added: {ref_cell(entry)}")
        return 0
    entry = find_ref(L.data, a.target)
    if a.op in ("another", "same-look"):
        new = want_after(L, a, entry)
        L.save(f"library {new['id']} wanted: " + (f"another like {entry['id']}" if a.op == "another"
                                                  else f"the look of {entry['id']}, \"{new['about']}\""))
        print(f"library {new['id']} wanted: {ref_cell(new)}")
        return 0
    if a.op == "state":
        if any(getattr(a, k) is not None for k in REF_FIELD_FLAGS):
            raise refusal("A state change takes only the state, the evidence and a note.")
        check_filled(entry, a.value, f"fp ref {L.cli} fill {entry['id']} FILE")
        event = set_state(entry, f"library {entry['id']}", a.value, a.evidence, a.note)
        L.save(event)
        print(event)
        return 0
    if a.op == "fill":
        if not a.value:
            raise refusal("Name the file that fills the wanted entry.", f"fp ref {L.cli} fill {entry['id']} FILE")
        if not entry.get("wanted"):
            raise refusal(f"Library {entry['id']} already has its file; add the new file as its own entry.",
                          f"fp ref {L.cli} add FILE")
        check_unlocked("library", entry["id"], entry)
        f = need_file(L, a.value)
        if ref_kind(f) != entry.get("kind"):
            raise refusal(f"Library {entry['id']} wants a {entry.get('kind')} file; {f.name} is {ref_kind(f)}.")
        stored = library_file(L, lib, entry, f)
        entry.pop("wanted", None)
        entry.pop("look", None)
        used = hand_list(L, entry["id"]) if entry.get("route") in HAND_ROUTES else {}
        if used:  # the desk knows what it laid out, not what was sent
            entry["made_with"] = {"by": "hand", "date": now(), "route": used.get("route"), "prompt": used["prompt"],
                                  "references": [x["path"] for x in used["references"]], "prepared": used.get("date"), **changed_since(entry, used["prompt"])}
        changed = ref_fields(L, a, entry)
        L.save(f"library {entry['id']} filled: {entry['kind']} {stored}" + (f"; {', '.join(changed)}" if changed else ""))
        print(f"library {entry['id']} filled: {ref_cell(entry)}")
        if used and entry["made_with"].get("changed"):
            print("The prompt was changed after it was laid out; what made it names the one that was laid out.")
        return 0
    if a.op in ("check", "prepare") and any(getattr(a, k) is not None for k in REF_FIELD_FLAGS):
        raise refusal(f"To {a.op} a picture takes only its id; change its fields first.", f"fp ref {L.cli} set {entry['id']} ...")
    if a.op == "prepare":
        folder, done = prepare_by_hand(L, entry)
        print(f"library {entry['id']} prepared: the prompt and {len(done['references'])} reference(s) in {posix(folder)}")
        return 0
    if a.op == "check":
        if entry.get("route") != looks.ROUTE or not krea_prompt.words_of(entry).strip():
            raise refusal(f"Library {entry['id']} has no Krea 2 prompt to check.")
        say_check(L, entry)
        return 0
    if a.op == "remove":
        check_unlocked("library", entry["id"], entry)
        users = [jb["id"] for sc in L.data["scenes"] for jb in sc["jobs"]
                 if any(r.get("ref") == entry["id"] for r in jb.get("refs") or [])]
        if users:
            raise refusal(f"Library {entry['id']} is sent by job(s) {', '.join(users)}; remove it from those jobs "
                          f"first.", f"fp job {L.cli} SID ref JID remove {entry['id']}")
        check_source_free(L.data, entry["id"])
        check_real_kept(L.data, "library", entry["id"], entry, None)
        L.data["library"] = [x for x in lib if x is not entry]
        L.save(f"library {entry['id']} removed: {entry.get('path') or 'wanted'} (the file stays)")
        print(f"library {entry['id']} removed (the file stays): {entry.get('path') or 'wanted'}")
        return 0
    changed = ref_fields(L, a, entry)
    if not changed:
        raise refusal(f"Nothing to change: give library {entry['id']} at least one new value.",
                      "fields: --tags, --about, --cast, --location, --scene, --route, --surface, --prompt, "
                      "--prompt-file, --fields, --uses, --real, --real-refs")
    L.save(f"library {entry['id']} set: {', '.join(changed)}")
    print(f"library {entry['id']} set: {ref_cell(entry)}")
    if a.fields is not None and entry["prompt"]:
        say_check(L, entry)
    return 0


def cmd_learn(a):
    """Things learned on this project. --platform also files the learning in the platform's inbox
    (scripts/film_production/learnings.py, pipelines/film-platform/learnings.jsonl)."""
    L = Ledger(a.project).load()
    items = L.data.setdefault("learnings", [])
    if a.op == "list":
        if not items:
            print("no learnings")
        for x in items:
            print(f"{x['id']} [{x.get('state')}] by {x.get('by')}: {x.get('text')}"
                  + (f" (source {x['source']})" if x.get("source") else "")
                  + (f" | platform {x['platform']}" if x.get("platform") else "")
                  + (f" | note {x['note']}" if x.get("note") else ""))
        return 0
    if a.op == "add":
        if a.target or a.state or a.note is not None:
            raise refusal("Adding a learning takes no learning id.", f"fp learn {L.cli} add --text T [--source S] [--platform]")
        text = free_text(a.text or "", "the learning", LEARNING_MAX)
        if not text:
            raise refusal("The learning is empty.")
        source = free_text(a.source or "", "the source", ABOUT_MAX)
        issued = [int(m.group(1)) for x in items if (m := re.fullmatch(r"L(\d+)", x["id"]))]
        n = max([L.data.get("learnings_seq") or 0, *issued]) + 1
        entry = {"id": f"L{n:03d}", "text": text, "source": source, "by": a.by, "state": "open", "date": now(),
                 "note": "", "platform": None}
        if a.platform:
            if not Path(__file__).with_name("learnings.py").is_file():
                raise UserError("scripts/film_production/learnings.py is missing; nothing recorded")
            pl = sibling("learnings")
            try:
                entry["platform"] = pl.add(text, project=L.data.get("project"), source=source or f"{entry['id']}",
                                           by=a.by)["id"]
            except (pl.UserError, pl.CorruptError) as e:
                raise UserError(f"platform inbox: {e}; nothing recorded")
        items.append(entry)
        L.data["learnings_seq"] = n
        tail = f"; filed in the platform inbox as {entry['platform']}" if entry["platform"] else ""
        L.save(f"learning {entry['id']} added by {a.by}: {text}{tail}")
        print(f"learning {entry['id']} added (open){tail}")
        return 0
    if not a.target or not a.state:
        raise refusal("Name the learning to change.", f"fp learn {L.cli} set LNNN --state kept|dropped [--note T]")
    if a.text is not None or a.source is not None or a.platform:
        raise refusal("A learning's state and note are all that change.")
    entry = next((x for x in items if x["id"] == a.target), None)
    if entry is None:
        raise UserError(f"no learning {a.target} (have: {', '.join(x['id'] for x in items) or 'none'})")
    entry["state"] = a.state
    if a.note is not None:
        entry["note"] = free_text(a.note, "the note", ABOUT_MAX)
    L.save(f"learning {entry['id']} {a.state}" + (f": {entry['note']}" if entry["note"] else ""))
    print(f"learning {entry['id']} {a.state}")
    return 0


def lock_owner(data, kind: str, owner: str | None) -> str | None:
    """The owner a lock of this kind takes: lens none (the world's), light a place, voice and behaviour a cast name,
    other optional (a cast name or a place). A wrong or missing owner is refused."""
    owner = (owner or "").strip() or None
    cast, places = data["bible"].get("cast") or {}, data["bible"].get("locations") or {}
    need = LOCK_OWNER[kind]
    if need is None and owner:
        raise refusal(f"A {kind} lock is the world's; it has no owner.")
    if need == "place" and owner not in places:
        raise refusal(f"A {kind} lock belongs to a place (places: {', '.join(places) or 'none'}).", "--owner PLACE")
    if need == "cast" and owner not in cast:
        raise refusal(f"A {kind} lock belongs to a cast member (cast: {', '.join(cast) or 'none'}).", "--owner NAME")
    if need == "any" and owner and owner not in cast and owner not in places:
        raise refusal(f"{owner} is neither a cast member nor a place of this world.")
    return owner


def find_lock(data, kid: str) -> dict:
    hit = next((k for k in data.get("locks") or [] if k["id"] == kid), None)
    if hit is None:
        raise UserError(f"no lock {kid} (have: {', '.join(k['id'] for k in data.get('locks') or []) or 'none'})")
    return hit


def lock_cell(k: dict) -> str:
    text = " ".join((k.get("text") or "").split())
    return (f"{k['id']} {k.get('kind')}" + (f" of {k['owner']}" if k.get("owner") else "") + f" [{state_of(k)}]"
            + (f" \"{k['title']}\"" if k.get("title") else "") + f": {text[:80]}" + ("..." if len(text) > 80 else ""))


def cmd_lock(a):
    """Locks: the exact words that hold a character's behaviour or voice, a place's light, the world's lens, as an
    asset with a state. A changed text keeps the old one in its history; a locked lock is unlocked before it changes."""
    L = Ledger(a.project).load()
    data = L.data
    locks = data.setdefault("locks", [])
    by = actor()
    if a.op == "list":
        if a.target or a.value:
            raise UserError(f"unexpected argument '{a.target or a.value}'")
        hits = [k for k in locks if (not a.kind or k.get("kind") == a.kind) and (not a.owner or k.get("owner") == a.owner)]
        if a.json:
            print(json.dumps(hits, indent=2, ensure_ascii=False))
            return 0
        if not hits:
            print("no locks")
        for k in hits:
            print(lock_cell(k))
        return 0
    if a.json:
        raise refusal("The JSON form is for the list only.")
    if a.op != "state" and (a.evidence is not None or a.note is not None or a.value is not None):
        raise refusal("A state, evidence and note go with a state change.",
                      f"fp lock {L.cli} state KNNN {'|'.join(ASSET_STATES)} [--evidence E] [--note T]")
    text = text_or_file(L, a.text, a.file, "the lock's text", LOCK_TEXT_MAX)
    if a.op == "add":
        if a.target:
            raise UserError(f"unexpected argument '{a.target}': add numbers the lock itself")
        if a.kind not in LOCK_KINDS:
            raise refusal(f"Say what the lock holds: {', '.join(LOCK_KINDS)}.", f"fp lock {L.cli} add --kind K ...")
        if not text:
            raise refusal("A lock is its exact words; they are missing.", "--text T | --file F")
        owner = lock_owner(data, a.kind, a.owner)
        check_real_lock(data, owner)
        kid, n = next_id(locks, "K", data, "locks_seq")
        k = {"id": kid, "kind": a.kind, "owner": owner, "title": free_text(a.title or "", "the title", 120),
             "text": text, "state": "draft", "state_log": [], "history": [], "by": by, "date": now()}
        locks.append(k)
        data["locks_seq"] = n
        L.save(f"lock {kid} added: {a.kind}" + (f" of {owner}" if owner else "") + f" by {by}")
        print(f"lock {kid} added: {lock_cell(k)}")
        return 0
    if not a.target:
        raise refusal("Name the lock.", f"fp lock {L.cli} {a.op} KNNN")
    k = find_lock(data, a.target)
    if a.op == "state":
        if any(x is not None for x in (a.kind, a.owner, a.title, text)):
            raise refusal("A state change takes only the state, the evidence and a note.")
        event = set_state(k, f"lock {k['id']}", a.value, a.evidence, a.note)
        L.save(event)
        print(event)
        return 0
    check_unlocked("lock", k["id"], k)
    if a.op == "remove":
        if any(x is not None for x in (a.kind, a.owner, a.title, text)):
            raise refusal("Removing a lock takes no field.", f"fp lock {L.cli} remove {k['id']}")
        check_real_lock(data, k.get("owner"))
        data["locks"] = [x for x in locks if x is not k]
        L.save(f"lock {k['id']} removed: {k.get('kind')}" + (f" of {k['owner']}" if k.get("owner") else ""))
        print(f"lock {k['id']} removed")
        return 0
    changed, held_by = [], k.get("owner")
    if a.kind is not None or a.owner is not None:
        kind = a.kind or k.get("kind")
        if kind not in LOCK_KINDS:
            raise refusal(f"Say what the lock holds: {', '.join(LOCK_KINDS)}.")
        owner = lock_owner(data, kind, a.owner if a.owner is not None else k.get("owner"))
        if kind != k.get("kind"):
            changed.append(f"kind {kind}")
        if owner != k.get("owner"):
            changed.append(f"owner {owner or '-'}")
        k["kind"], k["owner"] = kind, owner
    if a.title is not None:
        k["title"] = free_text(a.title, "the title", 120)
        changed.append("title")
    if text is not None:
        if not text:
            raise refusal("A lock is its exact words; the new text is empty.")
        if text != k.get("text"):
            k.setdefault("history", []).append({"text": k.get("text"), "by": k.get("by"), "date": k.get("date")})
            k["text"], k["by"], k["date"] = text, by, now()
            changed.append("text (the old one kept in its history)")
    if not changed:
        raise refusal(f"Nothing to change: give lock {k['id']} at least one new value.",
                      "fields: --kind, --owner, --title, --text, --file")
    if changed != ["title"]:
        check_real_lock(data, held_by, k.get("owner"))
    L.save(f"lock {k['id']} set by {by}: {', '.join(changed)}")
    print(f"lock {k['id']} set: {', '.join(changed)}")
    return 0


LOOK_ID = "LK"


def find_look(data, lid: str) -> dict:
    hit = next((k for k in data.get("looks") or [] if k["id"] == lid), None)
    if hit is None:
        raise UserError(f"no look {lid} (have: {', '.join(k['id'] for k in data.get('looks') or []) or 'none'})")
    return hit


def look_uses(data, lid: str) -> list[str]:
    """Where a look is chosen: the world, a film, a picture still wanted."""
    return ((["the world"] if data.get("look") == lid else [])
            + [f"film {f['id']}" for f in films_in_order(data) if f.get("look") == lid]
            + [f"library {x['id']}" for x in library_of(data) if x.get("look") == lid])


def look_changes(a, k: dict) -> list[str]:
    """Apply the setting flags of `fp look` to a look's recipe; the names of what changed. "" clears the shift."""
    recipe = k["recipe"] = looks.look_of(looks.as_dict(k.get("recipe")))
    for part in ("model", "size"):
        recipe[part] = dict(looks.as_dict(recipe.get(part)))
    changed = []
    if a.build is not None and a.build != recipe["model"].get("unet"):
        if a.build not in [x["path"] for x in looks.builds(COMFY_HOME)["builds"]]:
            raise refusal(f"The model build '{a.build}' is not among the Krea builds on this PC.")
        recipe["model"]["unet"] = a.build
        changed.append("model build")

    def put(part, key, value, word):
        if recipe[part].get(key) != value:
            recipe[part][key] = value
            changed.append(word)

    for flag, part, key, word in (("clip", "model", "clip", "text encoder"), ("vae", "model", "vae", "VAE"),
                                  ("sampler", "sampler", "sampler_name", "sampler"),
                                  ("scheduler", "sampler", "scheduler", "scheduler")):
        if getattr(a, flag) is not None:
            put(part, key, getattr(a, flag).strip(), word)
    for flag, part in (("steps", "sampler"), ("cfg", "sampler"), ("shift", "model")):
        text = getattr(a, flag)
        if text is None:
            continue
        try:
            value = num(float(text)) if text.strip() or flag != "shift" else None
        except ValueError:
            raise refusal(f"The {flag if flag != 'cfg' else 'CFG'} '{text}' is not a number.")
        put(part, flag, value, flag)
    if a.size is not None:
        m = re.fullmatch(r"(\d{1,5})x(\d{1,5})", a.size.strip())
        if not m:
            raise refusal("The size is width by height, like 1344x768.")
        put("size", "width", int(m[1]), "size")
        put("size", "height", int(m[2]), "size")
    if a.loras is not None:
        rows = lora_rows(a.loras, looks.loras_of(recipe))
        if rows != recipe.get("loras"):
            recipe["loras"] = rows
            changed.append("LoRAs")
    if a.negative is not None:
        put("prompts", "negative", free_text(a.negative, "the negative prompt", PROMPT_MAX), "negative prompt")
    return list(dict.fromkeys(changed))


def lora_rows(text: str, held: list[dict]) -> list[dict]:
    """The whole LoRA stack as --loras gives it, a JSON list of {path, strength, on, trigger}: each file one of the Krea
    LoRAs on this PC, or one the look already holds."""
    try:
        given = json.loads(text)
    except ValueError:
        given = None
    if not isinstance(given, list) or not all(isinstance(x, dict) and isinstance(x.get("path"), str) for x in given):
        raise refusal("The LoRAs are a list, each with its file, strength, on or off, and trigger words.")
    if len(given) > looks.LORAS_MAX:
        raise refusal(f"A look holds at most {looks.LORAS_MAX} LoRAs.")
    before = {x["path"]: x for x in held}
    here = {x["path"] for x in looks.find_loras(COMFY_HOME, limit=sys.maxsize)["loras"]} if any(
        x["path"] not in before for x in given) else set()
    out = []
    for x in given:
        path, strength, on = x["path"], x.get("strength", 1), x.get("on", True)
        name = looks.file_name(path)
        if path not in before and path not in here:
            raise refusal(f"The LoRA '{path}' is not among the Krea LoRAs on this PC.")
        if any(y["path"] == path for y in out):
            raise refusal(f"The LoRA {name} is in the list twice.")
        if not isinstance(strength, (int, float)) or isinstance(strength, bool) or not -100 <= strength <= 100:
            raise refusal(f"The strength of the LoRA {name} is a number from -100 to 100.")
        if not isinstance(on, bool) or not isinstance(x.get("trigger", ""), str):
            raise refusal(f"The LoRA {name} is on or off, and its trigger words are text.")
        row = dict(before.get(path) or {"path": path})
        if row.get("strength") != num(strength):
            row.update(strength=num(strength), strength_clip=num(strength))
        row["on"] = on
        trigger = free_text(x.get("trigger", ""), f"the trigger words of {name}", looks.TRIGGER_MAX)
        if trigger or "trigger" in row or "trigger" in x:
            row["trigger"] = trigger
        out.append(row)
    return out


LOOK_SETTINGS = ("build", "loras", "clip", "vae", "shift", "steps", "cfg", "sampler", "scheduler", "size", "negative")


def check_look(k: dict) -> None:
    """A look is a recipe that can be rendered as it stands; whether its files are on this PC is asked by the run."""
    wrong = looks.problems(k.get("recipe"))
    if wrong:
        raise refusal(wrong[0], "\n".join(wrong[1:]))


def look_cell(k: dict) -> str:
    f = looks.facts(looks.as_dict(k.get("recipe")))
    return (f"{k['id']} \"{k.get('title')}\" {f['build']}, {f['size']}, {f['steps']} steps, CFG {f['cfg']}, {f['sampler']} "
            f"{f['scheduler']}, {''.join(x + ', ' for x in f['also'])}{len(f['loras'])} LoRA on - from {k.get('source')}")


def cmd_look(a):
    """Looks: saved recipes (model build, LoRA stack, sampler, size, negative prompt) in the format of ComfyUI's recipe
    loader. A look starts from the Krea guide's settings, a recipe of the ComfyUI workspace, a picture made here or another look.
    One is the world's default; a film or a wanted picture may choose its own."""
    L = Ledger(a.project).load()
    data = L.data
    held = data.setdefault("looks", [])
    if a.op == "list" and a.target:
        find = {"builds": looks.builds, "recipes": looks.find_recipes, "loras": looks.find_loras}.get(a.target)
        if find is None:
            raise refusal("The list is of the world's looks, or of what is on this PC: builds, loras, recipes.")
        got = find(COMFY_HOME, a.words or "")
        print(json.dumps(got, indent=2, ensure_ascii=False) if a.json else
              "\n".join(x.get("path") or x["name"] for x in got[a.target]) or "none found")
        return 0
    if a.words is not None:
        raise refusal("Words narrow down a list of builds, LoRAs or recipes.", f"fp look {L.cli} list builds --words W")
    if a.op == "list":
        if a.json:
            print(json.dumps(held, indent=2, ensure_ascii=False))
            return 0
        for k in held:
            print(look_cell(k) + (f"; used by {', '.join(look_uses(data, k['id']))}" if look_uses(data, k["id"]) else ""))
        if not held:
            print("no looks")
        return 0
    if a.json:
        raise refusal("The JSON form is for the list only.")
    if a.op != "use" and (a.film is not None or a.picture is not None):
        raise refusal("A film or a picture goes with choosing a look.", f"fp look {L.cli} use LK001 [--film F | --for rNNN]")
    if a.op != "add" and (a.recipe or a.of):
        raise refusal("A recipe or a picture to start from goes with a new look.", f"fp look {L.cli} add ...")
    if a.op in ("use", "remove") and any(getattr(a, x) is not None for x in ("title", *LOOK_SETTINGS)):
        raise refusal("A look's settings are changed on the look itself.", f"fp look {L.cli} set LK001 ...")
    if a.op == "add":
        if a.target:
            raise UserError(f"unexpected argument '{a.target}': add numbers the look itself")
        if a.recipe and a.of:
            raise refusal("A look starts from one thing: a recipe or a picture, not both.")
        title, source, notes = "", looks.GUIDE_TITLE, []
        recipe = looks.look_of(looks.GUIDE)
        if a.recipe:
            try:
                recipe, notes = looks.from_recipe(looks.read_recipe(COMFY_HOME, a.recipe))
                notes += looks.with_triggers(recipe, COMFY_HOME)
            except ValueError as e:
                raise refusal(str(e))
            name = a.recipe.strip().replace("\\", "/").removesuffix(".json")
            title, source = name.rsplit("/", 1)[-1], f"recipe {name}"
        elif a.of and a.of.startswith(LOOK_ID):
            src = find_look(data, a.of)
            recipe, title, source = copy.deepcopy(src["recipe"]), f"{src.get('title')}, a copy"[:120], f"look {src['id']}"
        elif a.of:
            src = find_ref(data, a.of)
            made = looks.made_with(src)
            if not made:
                raise refusal(f"The look of library {src['id']} was not recorded, so no look can be saved from it.")
            try:
                recipe, notes = looks.from_recipe(made["recipe"])
            except ValueError as e:
                raise refusal(str(e))
            title, source = f"as {src['id']}", f"picture {src['id']}"
        title = free_text(a.title or title, "the title", 120)
        if not title:
            raise refusal("A new look needs a name.", "--title T")
        lid, n = next_id(held, LOOK_ID, data, "looks_seq")
        k = {"id": lid, "title": title, "recipe": recipe, "source": source, "by": actor(), "date": now()}
        look_changes(a, k)
        check_look(k)
        held.append(k)
        data["looks_seq"] = n
        L.save(f"look {lid} added: {title}, from {source}")
        print(f"look {lid} added: {look_cell(k)}")
        for x in notes:
            print(f"  {x}")
        return 0
    if not a.target:
        raise refusal("Name the look.", f"fp look {L.cli} {a.op} LK001")
    if a.op == "use":
        if a.film and a.picture:
            raise refusal("Choose the look for a film or for a picture, not both.")
        k = None if a.target == "none" else find_look(data, a.target)
        holder, who = data, "the world"
        if a.film:
            holder = find_film(data, a.film)
            who = f"film {holder['id']}"
        elif a.picture:
            holder = find_ref(data, a.picture)
            who = f"library {holder['id']}"
            if not holder.get("wanted") or holder.get("kind") != "image":
                raise refusal(f"Library {holder['id']} is not a picture still to be made, so no look can be chosen for it.")
        if (k and k["id"]) == holder.get("look"):
            raise refusal("Nothing to change: that look is the one chosen now.")
        if k:
            holder["look"] = k["id"]
        else:
            holder.pop("look")
        event = f"look of {who}: " + (f"{k['id']} {k.get('title')}" if k else "none of its own")
        L.save(event)
        print(event)
        return 0
    k = find_look(data, a.target)
    if a.op == "set":
        changed = look_changes(a, k)
        if a.title is not None and free_text(a.title, "the title", 120) != k.get("title"):
            k["title"] = free_text(a.title, "the title", 120)
            changed.append("title")
            if not k["title"]:
                raise refusal("The look's name is empty.")
        if not changed:
            raise refusal(f"Nothing to change: give look {k['id']} at least one new value.")
        check_look(k)
        L.save(f"look {k['id']} set: {', '.join(changed)}")
        print(f"look {k['id']} set: {', '.join(changed)}")
        return 0
    uses = look_uses(data, k["id"])
    if uses:
        raise refusal(f"Look {k['id']} is chosen for {', '.join(uses)}. Choose another there first.")
    data["looks"] = [x for x in held if x is not k]
    L.save(f"look {k['id']} removed: {k.get('title')}")
    print(f"look {k['id']} removed; pictures made with it keep their own copy")
    return 0


def _current_jobs(sc: dict) -> list[dict]:
    """The scene's current jobs: those on the ladder and the drafts. Any other final job is history."""
    on = [jb["id"] for jb in ladder_jobs(sc)]
    return [jb for jb in sc["jobs"] if jb["id"] in on or job_grade(jb) == "draft"]


def _taken_ids(L: Ledger) -> set[str]:
    """Every id a scene, shot or job of the world has, or had and left versions under."""
    return {key.split("/")[0] for key in L.data.get("removed_max") or {}} | {
        x["id"] for sc in L.data["scenes"] for x in (sc, *sc["shots"], *sc["jobs"])}


def _fresh_scene_id(L: Ledger, sc: dict, taken: set[str]) -> str:
    """The next sNN for a copy of sc that nothing has, had or left files under, nor any of the shot ids it brings."""
    n = max([int(m.group(1)) for x in taken if (m := re.fullmatch(r"s([0-9]{1,6})", x))], default=0) + 1
    while not taken.isdisjoint([sid := f"s{n:02d}", *forks.shot_names(sc, sid).values()]) or any(
            (L.dir / folder / sid).exists() for folder in ("scenes", "stills", "previs", "blockout", "refs")):
        n += 1
    taken |= {sid, *forks.shot_names(sc, sid).values()}
    return sid


def _fresh_job_id(L: Ledger, fid: str, jid: str, taken: set[str]) -> str:
    base = new = forks.job_name(fid, jid)
    n = 1
    while new in taken or (L.dir / "jobs" / new).exists():
        n += 1
        new = f"{base}_{n}"
    taken.add(new)
    return new


def _copy_job_json(L: Ledger, old: str, new: str, copied: dict[Path, Path], made: list[Path]) -> None:
    """A job.json written by hand goes along, its files named from the new folder and its prompt copied; one written from
    the ledger is written again (fp package --write)."""
    was, now_ = L.dir / "jobs" / old, L.dir / "jobs" / new
    try:
        text = (was / "job.json").read_bytes()
    except FileNotFoundError:
        return
    try:
        spec = json.loads(text)
    except ValueError:
        spec = None
    if not isinstance(spec, dict):  # it does not read: the copy is refused for what its parent is refused for
        now_.mkdir(parents=True, exist_ok=True)
        made.append(now_ / "job.json")
        made[-1].write_bytes(text)
        return
    if spec.get("written_by") == load_targets().WRITTEN_BY:
        return

    def moved(rel):
        if not isinstance(rel, str) or not rel.strip():
            return rel
        f = (was / rel).resolve()
        try:
            return posix(os.path.relpath(copied.get(f, f), now_.resolve()))
        except ValueError:  # another drive
            return posix(copied.get(f, f))

    inputs = spec.get("inputs")
    if isinstance(inputs, dict):
        words = inputs.get("prompt_file") or "prompt.txt"
        if isinstance(words, str):
            _copy_text(L, {"path": posix(was / words)}, f"jobs/{new}", copied, made)
        inputs["prompt_file"] = moved(words)
        for key in ("reference_images", "reference_videos", "reference_audios"):
            if isinstance(inputs.get(key), list):
                inputs[key] = [moved(x) for x in inputs[key]]
    now_.mkdir(parents=True, exist_ok=True)
    made.append(now_ / "job.json")
    made[-1].write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _copy_text(L: Ledger, entry: dict, folder: str, copied: dict[Path, Path], made: list[Path]) -> None:
    """The variant's own copy of a text version's file; the entry then names it. A file that is gone, or whose name reads
    as a key, is not copied and the entry keeps naming the parent's. copied: what this folder has already; made: every
    file written."""
    f = abs_path(L, entry.get("path") or "").resolve()
    if not entry.get("path") or not f.is_file() or reads_as_key(f.name):
        return
    if f not in copied:
        target = L.dir / folder / f.name
        n = 1
        while target.exists():
            n += 1
            target = L.dir / folder / f"{f.stem}_{n}{f.suffix}"
        target.parent.mkdir(parents=True, exist_ok=True)
        made.append(target)
        shutil.copyfile(f, target)
        copied[f] = target.resolve()
    entry["path"] = store_path(L, copied[f])


def _fork_film(L: Ledger, a, film: dict) -> int:
    """fp film fork: the film again as a variant (forks.py says what goes along). The files first, then one save; a fork that
    cannot be saved leaves no file behind."""
    if any(x is not None for x in (a.about, a.length, a.budget, a.order, a.background, a.background_file)):
        raise refusal("A variant starts as its parent is; only its title is given. Change the rest on the variant.",
                      f"fp film {L.cli} fork {film['id']} --title T")
    data, films = L.data, L.data["films"]
    title = free_text(a.title if a.title is not None else f"{str(film.get('title'))[:180]} (variant)", "the title", 200)
    if not title:
        raise refusal("The variant needs a title.", f"fp film {L.cli} fork {film['id']} --title T")
    fid, seq = next_id(films, "f", data, "films_seq", 2)
    new = copy.deepcopy({k: v for k, v in film.items() if k not in ("budget_usd", "finish", "created", "forked_from")})
    new.update(id=fid, title=title, order=max((f.get("order", 0) for f in films), default=0) + 1, finish=None,
               created=now(), forked_from={"film": film["id"], "title": film.get("title")})
    order = max((sc.get("order", 0) for sc in data["scenes"]), default=0)
    scenes, sids, jids, history_jobs, taken = [], {}, {}, 0, _taken_ids(L)
    for i, sc in enumerate(film_scenes(data, film), 1):
        sids[sc["id"]] = _fresh_scene_id(L, sc, taken)
        jobs = _current_jobs(sc)
        history_jobs += len(sc["jobs"]) - len(jobs)
        for jb in jobs:
            jids[jb["id"]] = _fresh_job_id(L, fid, jb["id"], taken)
        scenes.append({**forks.copy_scene(sc, sids[sc["id"]], fid, jobs, jids), "order": order + i})
    forks.carry_on([jb for sc in scenes for jb in sc["jobs"]], jids)
    made: list[Path] = []
    try:
        copied: dict[str, dict[Path, Path]] = {}  # by folder: a file two owners name is copied for each
        for entry, folder in forks.texts(new, fid, scenes):
            _copy_text(L, entry, folder, copied.setdefault(folder, {}), made)
        for old, jid in jids.items():
            _copy_job_json(L, old, jid, copied.setdefault(f"jobs/{jid}", {}), made)
        for x in library_of(data):  # a picture kept for a scene is kept for its copy too
            named = [sids[s] for s in links(x, "scenes") if s in sids]
            if named:
                x["scenes"] = [*x["scenes"], *named]
        films.append(new)
        data["scenes"] += scenes
        data["films_seq"] = seq
        L.save(f"film {fid} added as a variant of {film['id']}: {title} (" + (", ".join(
            f"{x} from {was}" for was, x in [*sids.items(), *jids.items()]) or "no scenes yet") + ")")
    except BaseException as e:
        for f in made:
            f.unlink(missing_ok=True)
            for d in (f.parent, f.parent.parent):
                if d != L.dir and d.is_dir() and not any(d.iterdir()):
                    d.rmdir()
        if isinstance(e, OSError):
            raise refusal("The variant's files could not be written, so no variant was made. The disk may be full, or a "
                          "file may be open in another program.")
        raise
    print(f"film {fid} added (order {new['order']}): {title}, a variant of {film['id']}")
    print(f"copied: {len(scenes)} scene(s), {len(jids)} job(s) as drafts, {len(made)} file(s)")
    if history_jobs:
        print(f"note: {history_jobs} job(s) that are history stay with {film['id']}")
    return 0


def _remove_variant(L: Ledger, film: dict) -> int:
    """fp film remove on a variant: it goes whole, with the scenes it was made with and all they hold, unless
    one of its jobs was run. No file is deleted (the pictures are the parent's too), so fp revert brings it back."""
    fid, scenes = film["id"], film_scenes(L.data, film)
    moved = [sc["id"] for sc in scenes if not forks.made_with(sc, fid)]
    if moved:
        raise refusal(f"Film {fid} holds scene(s) {', '.join(moved)} that were not copied when it was made. Move them to "
                      f"another film first; the rest goes with it.", f"fp scene {L.cli} set {moved[0]} --film FID")
    costs = {c.get("job") for c in L.data["costs"]}
    ran = next((jb["id"] for sc in scenes for jb in sc["jobs"]
                if jb["takes"] or jb["id"] in costs or job_was_run(L, jb["id"])), None)
    if ran:
        raise refusal(f"Job {ran} was run or is running, so film {fid} stays: a run and its cost are kept on record.")
    sids = {sc["id"] for sc in scenes}
    its = lambda x: (item_path(L.data, x.get("item")) or [None, None])[:2] in [["scenes", s] for s in sids]
    if any(its(x) for x in L.data.get("reports") or []):
        raise refusal(f"A review report is about film {fid}, and a report stays on record, so the film stays.")
    flags = [x["id"] for x in L.data.get("flags") or [] if its(x)]
    data = copy.deepcopy(L.data)
    data["films"] = [f for f in data["films"] if f["id"] != fid]
    data["scenes"] = [sc for sc in data["scenes"] if sc["id"] not in sids]
    if flags:
        data["flags"] = [x for x in data["flags"] if x["id"] not in flags]
    for x in library_of(data):
        if sids & set(links(x, "scenes")):
            x["scenes"] = [s for s in x["scenes"] if s not in sids]
    there = ledger_problems(L, L.data)
    new = [said for key, said in ledger_problems(L, data).items() if key not in there]
    if new:
        raise refusal(f"Film {fid} cannot be removed as things stand: {new[0]}", " | ".join(new[1:6]) or None)
    L.data = data
    L.save(f"film {fid} removed, a variant, with {len(scenes)} scene(s)"
           + (f" and flag(s) {', '.join(flags)}" if flags else "") + f": {film.get('title')}")
    print(f"film {fid} removed with {len(scenes)} scene(s)" + (f" and flag(s) {', '.join(flags)}" if flags else ""))
    print("its files stay in their folders")
    return 0


def cmd_film(a):
    """The world's films: each one script with its own idea, scenes, shots, takes and cut. An id is never reused."""
    L = Ledger(a.project).load()
    data = L.data
    films = data.setdefault("films", [])
    if a.op == "list":
        if a.fid:
            raise UserError(f"unexpected argument '{a.fid}'")
        facts_ = [film_facts(L, f["id"]) for f in films_in_order(data)]
        if a.json:
            print(json.dumps(facts_, indent=2, ensure_ascii=False))
            return 0
        if not facts_:
            print("no films")
        for f in facts_:
            print(film_line(L, find_film(data, f["id"])) + (f" - {f['about']}" if f["about"] else ""))
        return 0
    if a.json:
        raise refusal("The JSON form is for the list only.")
    background = text_or_file(L, a.background, a.background_file, "the background", BACKGROUND_MAX)

    def length(text):
        if text.strip() == "":
            return None
        try:
            x = float(text)
        except ValueError:
            raise refusal(f"The target length '{text}' is not a number of seconds.")
        if not math.isfinite(x) or x <= 0:
            raise refusal("The target length must be a number above 0.")
        return num(x)

    def budget(text):
        if text.strip() == "":
            return None
        try:
            x = float(text)
        except ValueError:
            raise refusal(f"The budget '{text}' is not a dollar amount.")
        if not math.isfinite(x) or not 0.01 <= x <= 1e5:
            raise refusal("The budget is a dollar amount from 0.01 to 100000.")
        return num(round(x, 2))

    if a.op == "add":
        if a.fid:
            raise UserError(f"unexpected argument '{a.fid}': add numbers the film itself")
        title = free_text(a.title or "", "the title", 200)
        if not title:
            raise refusal("A new film needs a title.", f"fp film {L.cli} add --title T")
        fid, n = next_id(films, "f", data, "films_seq", 2)
        film = {"id": fid, "title": title, "about": free_text(a.about or "", "the description", ABOUT_MAX),
                "order": a.order if a.order is not None else max((f.get("order", 0) for f in films), default=0) + 1,
                "target_length_s": length(a.length) if a.length is not None else None,
                "artifacts": {k: empty_slot() for k in FILM_KINDS}, "finish": None, "created": now()}
        if background:
            film["background"] = background
        if a.budget is not None and budget(a.budget) is not None:
            film["budget_usd"] = budget(a.budget)
        films.append(film)
        data["films_seq"] = n
        L.save(f"film {fid} added: {title}")
        print(f"film {fid} added (order {film['order']}): {title}")
        return 0
    if not a.fid:
        raise refusal("Name the film.", f"fp film {L.cli} {a.op} FID")
    film = find_film(data, a.fid)
    if a.op == "fork":
        return _fork_film(L, a, film)
    if a.op == "remove":
        if any(x is not None for x in (a.title, a.about, a.length, a.budget, a.order, background)):
            raise refusal("Removing a film takes no field.", f"fp film {L.cli} remove {film['id']}")
        if forks.parent(data, film):
            return _remove_variant(L, film)
        held = [sc["id"] for sc in film_scenes(data, film)]
        if held:
            raise refusal(f"Film {film['id']} holds scene(s) {', '.join(held)}; only an empty film is removed (move its "
                          f"scenes to another film first).", f"fp scene {L.cli} set SID --film FID")
        # a version still live would be dropped with the film; one retired is history the director let go
        kept = [k for k in FILM_KINDS if any(x.get("verdict") != "retired" for x in slot("film", film, k)["versions"])]
        if kept:
            words = {"story": "an idea", "script": "a script"}
            raise refusal(f"Film {film['id']} still has {' and '.join(words.get(k, k) for k in kept)} with versions; "
                          f"removing the film would drop them. Retire them first.",
                          " | ".join(f"fp art {L.cli} film:{film['id']} {k} retire vN --note \"...\"" for k in kept))
        data["films"] = [f for f in films if f is not film]
        L.save(f"film {film['id']} removed: {film.get('title')}")
        print(f"film {film['id']} removed")
        return 0
    changed = []
    if a.title is not None:
        title = free_text(a.title, "the title", 200)
        if not title:
            raise refusal("The film's title is empty.")
        film["title"] = title
        changed.append(f"title \"{title}\"")
    if a.about is not None:
        film["about"] = free_text(a.about, "the description", ABOUT_MAX)
        changed.append("about")
    if background is not None:
        film["background"] = background
        changed.append(f"background ({len(background)} characters)")
    if a.length is not None:
        film["target_length_s"] = length(a.length)
        changed.append(f"target length {film['target_length_s'] if film['target_length_s'] is not None else '-'}")
    if a.budget is not None:
        film["budget_usd"] = budget(a.budget)
        changed.append(f"budget {money(film['budget_usd']) if film['budget_usd'] is not None else '-'}")
    if a.order is not None:
        film["order"] = a.order
        changed.append(f"order {a.order}")
    if not changed:
        raise refusal(f"Nothing to change: give film {film['id']} at least one new value.",
                      "fields: --title, --about, --length, --budget, --order, --background, --background-file")
    L.save(f"film {film['id']} set: {', '.join(changed)}")
    print(f"film {film['id']} set: {', '.join(changed)}")
    return 0


def cmd_background(a):
    """The backstory and context kept on the world or, with --film, on that film: a read of one text a call."""
    L = Ledger(a.project).load()
    data = L.data
    if a.film:
        film = find_film(data, a.film)
        text = background_of(film)
        if a.json:
            print(json.dumps({"film": film["id"], "title": film.get("title"), "background": text}, indent=2,
                             ensure_ascii=False))
            return 0
        print(f'Background of film {film["id"]} "{film.get("title")}"')
        print(text or f"Film {film['id']} has no background.")
        return 0
    world = background_of(data)
    films = [{"id": f["id"], "title": f.get("title"), "characters": len(background_of(f))}
             for f in films_in_order(data) if background_of(f)]
    if a.json:
        print(json.dumps({"world": world, "films": films}, indent=2, ensure_ascii=False))
        return 0
    print("World background")
    print(world or "The world has no background.")
    for f in films:
        print(f'film {f["id"]} "{f["title"]}": {f["characters"]} characters -> fp background {L.cli} --film {f["id"]}')
    return 0


def cmd_ready(a):
    """What each shot needs before a draft and before a final: a read, it writes and blocks nothing."""
    L = Ledger(a.project).load()
    r = readiness(L, a.film, a.scene, a.job)
    if a.json:
        print(json.dumps(r, indent=2, ensure_ascii=False))
        return 0

    def counts(c):
        return (f"{c['shots']} shot(s), {c['draft_ready']} ready for a draft, {c['final_ready']} for a final, "
                f"{c['missing']} missing, {c['cautions']} not locked")

    for f in r["films"]:
        print(f"film {f['id'] or '-'} \"{f['title']}\": {counts(f['counts'])}")
        for sc in f["scenes"]:
            print(f"  {sc['id']} {sc['name'] or ''} (track {sc['track']}): {counts(sc['counts'])}")
            for x in sc["needs"]:
                print(f"    scene needs {'have' if x['exists'] else 'MISSING'} {x['label']}: {x['note']}")
            for sh in sc["shots"]:
                e = sh["earliest"]
                print(f"    {sh['shot']} [job {sh['job'] or '-'}] draft {'ready' if sh['draft']['ready'] else 'not ready: ' + sh['draft']['why']}"
                      f" | final {'ready' if sh['final']['ready'] else 'unmet ' + ', '.join(dict.fromkeys(u['rung'] for u in sh['final']['unmet']))}"
                      + (f" (waived: {', '.join(sh['final']['waived_unmet']) or 'none'})" if sh["final"]["waived"] else "")
                      + (f" | earliest missing: {e['label']}" + (f" ({e['own_job']})" if e["own_job"] else "") if e else ""))
                for u in sh["final"]["unmet"]:
                    print(f"      final   {u['rung']}: {u.get('why') or 'unmet'}")
                for x in sh["needs"]:
                    if x["optional"] and not x["exists"]:
                        print(f"      none    {x['label']} (optional)")
                        continue
                    print(f"      {'have   ' if x['exists'] else 'MISSING'} {x['label']}"
                          + (f" [{x['state']}]" if x["state"] else "") + (f": {x['note']}" if x["note"] else ""))
                    for n_ in x.get("notices") or []:
                        print(f"      notice: {n_}")
    return 0


# --------------------------------------------------------------------------- the history of changes, and reverting one
def history(data, item: str | None = None) -> list[dict]:
    """The world's changes, newest first, or those of one item and of what is inside it (item: a thread key):
    [{"n", "date", "by", "events", "changes", "reverts", "reverted_by", "depth"}]. depth: how much of each change's
    path names the item, None for a change of the same save elsewhere. An entry logged before changes were kept has n
    None and is the world's alone."""
    if item in FILM_KINDS:
        item = f"{FILM_SCOPE}{pick_film(data)['id']}/{item}"
    saves: dict[int, dict] = {}
    old = []
    for e in data["log"]:
        n = e.get("n")
        if n is None:
            old.append({"n": None, "date": e.get("date"), "by": None, "events": [str(e.get("event"))], "changes": [],
                        "reverts": None, "reverted_by": None, "depth": []})
        elif n in saves:
            saves[n]["events"].append(str(e.get("event")))
        else:
            saves[n] = {"n": n, "date": e.get("date"), "by": e.get("by"), "events": [str(e.get("event"))],
                        "changes": e.get("changes") or [], "reverts": e.get("reverts"), "reverted_by": None, "depth": []}
            if e.get("reverts") in saves:
                saves[e["reverts"]]["reverted_by"] = n
    for s in reversed(saves.values()):  # a revert that was itself reverted lets its change stand again
        if s["reverted_by"] and saves[s["reverted_by"]]["reverted_by"]:
            s["reverted_by"] = None
    films = {sc["id"]: sc.get("film") for sc in data["scenes"]}
    out = []
    for s in reversed(saves.values()):
        for c in s["changes"]:
            s["depth"].append(items_changed(data, c, films).get(item or PROJECT))
        if not item or item == PROJECT or any(d is not None for d in s["depth"]):
            out.append(s)
    return out + (old[::-1] if not item or item == PROJECT else [])


def items_changed(data, c: dict, films: dict) -> dict[str, int]:
    """The items a change shows on: {thread key: how much of the change's path names it}. A scene's move is both films';
    a flag or a report is also of the item it is about, and of what that item is in. films: {scene id: its film}."""
    p, whole = c["path"], next((x for x in (c.get("after"), c.get("before")) if isinstance(x, dict)), {})
    if p[0] in ("flags", "reports") and len(p) > 1 and p[1] != changes.ORDER:
        entry = whole if "item" in whole else changes.at(data, p[:2])
        about = item_path(data, entry.get("item") if isinstance(entry, dict) else None)
        inside = changes.items_of(about, films.get(about[1])) if about else []
        return {**{key: 0 for key, _ in inside}, **dict(changes.items_of(p))}
    if p[0] == "scenes" and len(p) > 1:
        its = (c.get("before"), c.get("after")) if p[2:] == ["film"] else (films.get(p[1], whole.get("film")),)
        return {key: depth for film in its for key, depth in changes.items_of(p, film)}
    return dict(changes.items_of(p))


def item_path(data, key) -> list[str] | None:
    """Where the item of a thread key is in the ledger; None for the project, a file, or what is not there."""
    m = ITEM_RE.fullmatch(str(key or "").strip())
    if not m:
        return None
    if m.group(1) in FILM_KINDS:
        films = data.get("films") or []
        return ["films", films[0]["id"], "artifacts", m.group(1)] if len(films) == 1 else None
    if m.group(1):
        return ["artifacts", m.group(1)] if m.group(1) != PROJECT else None
    if m.group(12):
        book = {"cast": ["bible", "cast"], "location": ["bible", "locations"], "library": ["library"]}.get(m.group(12))
        return book and [*book, m.group(13)]
    if m.group(6) or m.group(8):
        cat, ident = m.group(6) or "job", m.group(7) or m.group(8)
        sid = next((sc["id"] for c, _, sc in id_owners(data, ident) if c == cat), None)
        return sid and ["scenes", sid, f"{cat}s", ident, *(["takes", m.group(9)] if m.group(8) else [])]
    sid = item_scene(key)
    if m.group(2):
        return ["scenes", sid, *(["audio"] if m.group(2) == "timeline" else [])]
    if m.group(4):
        return ["scenes", sid, *(["plan"] if m.group(5) == "plan" else ["artifacts", m.group(5)])]
    return ["scenes", sid, "audio" if m.group(10) else "lines", m.group(11) or m.group(15)]


def on_record(L: Ledger, save: dict, used: dict | None = None) -> str | None:
    """Why a change is never reverted whatever happened since (None: it may be): what a run, a spend or a sent request
    brought in or was made with stays. One sentence. used: run_used(L), for a caller that asks about many changes."""
    if save["n"] is None:
        return "This was logged before changes were kept, so there is nothing to put back."
    if not save["changes"]:
        return "There is nothing here to put back."
    for c in save["changes"]:
        p = c["path"]
        if p[-2:-1] == ["versions"] and "after" not in c:  # fp art remove, which deletes the file
            path = c["before"].get("path")
            if path and not abs_path(L, path).exists() and L.kept_copy(save, path) is None:
                return f"The file of {p[-1]} is not kept any more, so it cannot be put back."
        if p[0] == "scenes" and len(p) == 6 and p[4] == "takes":
            return "A take stays on record: a run, its cost and a sent request cannot be undone. Reject the take instead."
        if p[0] == "costs" or (len(p) == 7 and p[4] == "takes" and p[6] == "usd"):
            return "What was spent stays on record. Enter the right amount instead."
        if p[0] == "reports":
            return "A review report stays on record: the request it answers was sent."
        if p[0] == "learnings" and len(p) == 2 and (c.get("after") or {}).get("platform"):
            return "This learning is also in the platform's inbox, where a revert does not reach."
        if p[0] == "scenes" and len(p) == 4 and p[2] == "jobs" and "before" not in c and job_was_run(L, p[3]):
            return f"Job {p[3]} was run or is running, so it stays."
        if "after" in c and "versions" in p[:-1]:  # an entry of a version that was taken out since
            i = p.index("versions") + 2
            if changes.at(L.data, p[:i]) is changes.MISSING:
                gone = next((s["n"] for s in history(L.data) if s["n"] and s["n"] > save["n"] and any(
                    x["path"] == p[:i] and "after" not in x for x in s["changes"])), None)
                return f"{p[i - 1]} was removed since" + (f", by change {gone}. Undo that one first." if gone else ".")
        if p[-3:-2] == ["versions"] and p[-1] == "sha1" and L.kept_copy(  # fp art amend
                save, changes.at(L.data, p[:-1]).get("path")) is None:
            return ("The words this edit replaced are not kept: the edit is from before copies were made, or its copy was "
                    "emptied after its time.")
        if p[0] == "scenes" and len(p) == 2 and "before" not in c and (c.get("after") or {}).get("forked_from"):
            ran = next((jb["id"] for jb in c["after"].get("jobs") or [] if job_was_run(L, jb["id"])), None)
            if ran:
                return f"Job {ran} was run or is running, so it stays."
            continue  # its files are the parent's: what the parent's runs used stays on record there
        what, keys = "", []
        if p[0] == "library" and len(p) > 1 and ("before" not in c if len(p) == 2 else p[2] in ("path", "sha1", "wanted")):
            what, keys = f"Library {p[1]}", [("library", p[1])]
        elif "before" not in c and p[4:6] == ["prompt", "versions"]:
            what, keys = f"Prompt {p[-1]}", [("prompt", p[3], p[-1])]
        elif "before" not in c:
            files = list(_files_of(c.get("after")))
            what, keys = f"The file {files[0]['path']}" if files else "", [("sha1", x["sha1"]) for x in files]
        if keys and used is None:
            used = run_used(L)
        job = next((used[k] for k in keys if k in used), None)
        if job:
            return f"{what} was used by a run of job {job}, so it stays on record."
    return None


def last_change(data, item: str | None = None) -> dict | None:
    """The change an undo takes back: the newest one that stands, of the world or of an item. An undo is not one itself
    (undoing twice goes one change further back; an undo is undone from the list)."""
    return next((s for s in history(data, item) if s["n"] is not None and s["reverts"] is None and not s["reverted_by"]), None)


def next_undo(L: Ledger, item: str | None, below: int) -> tuple[dict, tuple] | None:
    """(the newest change before change `below`, of the world or of an item, that an undo would take back as things stand,
    its revert_plan); None when none of the UNDO_TRIES before it would."""
    used, tried = run_used(L), 0
    for s in history(L.data, item):
        if s["n"] is None or s["n"] >= below or s["reverts"] is not None or s["reverted_by"] or on_record(L, s, used):
            continue
        try:
            return s, revert_plan(L, s["n"])
        except (UserError, LedgerError):
            tried += 1
            if tried == UNDO_TRIES:
                break
    return None


UNDO_TRIES = 25


def run_used(L: Ledger) -> dict[tuple, str]:
    """What runs were made with, each with a job that used it: ("prompt", job, version), ("library", id), ("sha1", s).
    A take says it itself (made_with). A run with no such take (running, sent and not fetched, or registered without
    its package) may have used any prompt version of its job and any library entry the job sends or ever sent."""
    used: dict[tuple, str] = {}
    marks: dict[str, set] = {}  # job -> the takes its runs were to write
    for f in (L.dir / "takes" / "runs").glob("*.json"):
        m = _run_mark(f)
        if m.get("job"):
            marks.setdefault(m["job"], set()).add(f"take_{m.get('file_n')}")
    for sc in L.data["scenes"]:
        for jb in sc["jobs"]:
            jid = jb["id"]
            for t in jb["takes"]:
                mw = t.get("made_with") or {}
                used[("prompt", jid, (mw.get("prompt") or {}).get("v"))] = jid
                used[("sha1", mw.get("guide_sha1"))] = jid
                for rid, sha in [(r.get("id"), r.get("sha1")) for r in mw.get("refs") or []] + [
                        (x.get("panel"), x.get("sha1")) for x in mw.get("segments") or []]:
                    used[("library", rid)] = used[("sha1", sha)] = jid
            told = {Path(t["path"]).name.split(".")[0] for t in jb["takes"] if t.get("made_with") and t.get("path")}
            runs = {f.name.split(".")[0] for f in (L.dir / "jobs" / jid).glob("take_*")} | marks.get(jid, set())
            if runs - told or any(not t.get("made_with") for t in jb["takes"]):
                for x in (jb.get("prompt") or {}).get("versions") or []:
                    used[("prompt", jid, x.get("v"))] = jid
                sent = [jb.get("refs"), (jb.get("h3") or {}).get("segments")] + [
                    c for e in L.data["log"] for c in e.get("changes") or [] if c["path"][2:4] == ["jobs", jid]]
                for rid in re.findall(r'"(?:ref|panel)": "([^"]+)"', json.dumps(sent, ensure_ascii=False)):
                    used[("library", rid)] = jid
    return {k: jid for k, jid in used.items() if k[-1]}


def _run_mark(f: Path) -> dict:
    """A run marker of the desk; {} when it cannot be read."""
    try:
        m = json.loads(f.read_text(encoding="utf-8"))
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def job_was_run(L: Ledger, jid: str) -> bool:
    """Whether a run of this job left a trace: a take's record or file in its folder, or the desk's run marker."""
    if any((L.dir / "jobs" / jid).glob("take_*")):
        return True
    return any(_run_mark(f).get("job") == jid for f in (L.dir / "takes" / "runs").glob("*.json"))


def ledger_problems(L: Ledger, data: dict) -> dict[tuple, str]:
    """What the commands would refuse in the ledger `data`, {what is wrong: one sentence}. Every rule is the function the
    command itself calls (check_*, and those they share), so a revert is held to it without a second copy. A revert may
    add no problem to those of the ledger L holds now. Rules a command judges only at the moment of a change (the final
    gate, a clip that is replaced, an H3 setting) are asked only where data differs from L's."""
    out: dict[tuple, str] = {}
    then = copy.copy(L)
    then.data = data

    def rule(key: tuple, who: str, check, *args) -> None:
        try:
            check(*args)
        except UserError as e:
            said = str(e).splitlines()[0]
            out[key] = f"{who}: {said}" if who else said

    def one_approved(who: str, names: list) -> None:
        if len(names) > 1:  # decide() never leaves two
            out[("approved", who, *names)] = f"{who} has two approved, {' and '.join(str(x) for x in names)}"

    named = Counter(x["id"] for sc in data["scenes"] for x in (sc, *sc["shots"], *sc["jobs"]))
    for sc in data["scenes"]:
        for cat, x in (("scene", sc), *(("shot", x) for x in sc["shots"]), *(("job", x) for x in sc["jobs"])):
            if named[x["id"]] > 1:
                rule(("id", x["id"]), "", check_id, data, x["id"], cat, None if cat == "scene" else sc)
    was_slots = dict(slots_of(L.data))
    for key, sl in slots_of(data):
        who, vs, cur = key.replace("/", " "), sl.get("versions") or [], sl.get("current")
        full = {"versions": vs}
        for v in filter(None, [cur, *(x.get("parent") for x in vs)]):
            rule(("version", key, v), who, get_version, full, v)
        if cur and any(x.get("v") == cur and x.get("verdict") == "retired" for x in vs):  # as _retire leaves it
            out[("retired", key, cur)] = f"{who} would stand on {cur}, which is retired"
        one_approved(who, [x.get("v") for x in vs if x.get("verdict") == "approved"])
        sha = {x.get("v"): x.get("sha1") for x in was_slots.get(key, {}).get("versions") or []}
        for v in [x["v"] for x in vs if x.get("sha1") != sha.get(x["v"], x.get("sha1"))]:  # other words in the same version
            rule(("amend", key, v), who, check_amend, L, key.split("/")[-1], was_slots[key], v)
    for what, book in (("cast", "cast"), ("location", "locations")):
        now_, was = (d["bible"].get(book) or {} for d in (data, L.data))
        for name in was:
            if name not in now_:
                rule((what, name), "", check_unnamed, data, what, name)
    for name, entry in (data["bible"].get("locations") or {}).items():
        rule(("plate", name), "", check_plate, L, name, entry, (L.data["bible"].get("locations") or {}).get(name))
    jobs = {jb["id"]: jb for sc in L.data["scenes"] for jb in sc["jobs"]}
    for sc in data["scenes"]:
        sid, plan = sc["id"], current(slot("scene", sc, "plan"))
        rule(("film", sid, sc.get("film")), f"scene {sid}", find_film, data, sc.get("film"))
        if plan and track(sc) == "quick" and not (sc.get("track_by") == "plan" and plan.get("track") == "quick"):
            rule(("quick", sid, plan["v"]), "", check_quick, then, sc)  # a plan that says so itself: its approval asks
        for x in sc["plan"]["versions"]:
            if x.get("verdict") == "approved":
                rule(("plan", sid, x["v"]), "", check_plan_approval, then, sid, x)
        for who in continuity.view(sc)["cast"]:
            rule(("continuity", sid, who), f"the continuity of scene {sid}", check_named, data, "cast", [who])
        for ln in sc.get("lines") or []:
            rule(("speaker", sid, ln["id"], ln.get("who")), f"line {sid}/{ln['id']}", check_speaker, data, ln.get("who"))
        for au in sc.get("audio") or []:
            if (au.get("made_from") or {}).get("line"):
                rule(("line", sid, au["id"]), f"sound {sid}/{au['id']}", find_line, sc, au["made_from"]["line"])
        for jb in sc["jobs"]:
            _job_problems(then, sc, jb, jobs.get(jb["id"]), rule, one_approved)
    lib = library_of(data)
    for x in lib:
        who = f"library {x['id']}"
        for what, field in (("cast", "cast"), ("location", "locations"), ("scene", "scenes")):
            for name in x.get(field) or []:
                rule((who, what, name), who, check_named, data, what, [name])
        if x.get("path"):
            rule((who, "path", x["path"]), who, check_one_entry, lib, x["path"], x)
        rule((who, "state"), "", check_filled, x, state_of(x))
    for who, holder in (("the world", data), *((f"film {f['id']}", f) for f in data.get("films") or []),
                        *((f"library {x['id']}", x) for x in lib)):
        if holder.get("look"):
            rule(("look", who, str(holder["look"])), who, find_look, data, holder["look"])
    for kind, name, x in real_designs.entries(data):
        rule(("source", kind, name), "", check_source_name, kind, name, x)
        for rid in real_designs.refs(x):
            rule(("source", kind, name, rid), "", check_source_ref, data, kind, name, rid)
    for k in data.get("locks") or []:
        rule(("lock", k["id"], k.get("owner")), f"lock {k['id']}", lock_owner, data, k.get("kind"), k.get("owner"))
    for k in data.get("looks") or []:
        rule(("look", k["id"]), f"look {k['id']}", check_look, k)
    scenes = {sc["id"] for sc in data["scenes"]}
    for x in [*(data.get("flags") or []), *(data.get("reports") or [])]:
        sid = item_scene(x.get("item"))
        if x.get("state") not in ("addressed", "ignored") or (sid and sid not in scenes):  # _remove_scene: any flag
            rule(("item", x["id"], x.get("item")), f"{'flag' if 'state' in x else 'report'} {x['id']}", check_item, then,
                 x.get("item"))
    return out


def _job_problems(L: Ledger, sc: dict, jb: dict, was: dict | None, rule, one_approved) -> None:
    """ledger_problems for one job; was: the job as it is now (None: it would come back)."""
    jid, who, refs, h3 = jb["id"], f"job {jb['id']}", jb.get("refs") or [], jb.get("h3") or {}
    grade, segments = job_grade(jb), h3.get("segments") or []
    for sh in jb.get("shots") or []:
        rule((jid, "shot", sh), who, check_job_shots, sc, jid, [sh], grade)
    rule((jid, "covers"), "", check_covers, jid, jb.get("shots") or [], grade)
    if jb.get("clip"):
        v = jb["clip"].get("blockout")
        rule((jid, "blockout", v), f"{who} blockout", get_version, slot("scene", sc, "blockout"), v)
    for i, r in enumerate(refs):
        rid, role = r.get("ref"), r.get("role")
        rule((jid, "sends", rid), who, filled_ref, L.data, rid)
        rule((jid, "role", rid, role, r.get("at_s")), who, check_role, jb, role, r.get("at_s"))
        rule((jid, "once", rid, role), "", check_sent_once, jid, refs[:i], rid, role)
    for x in segments:
        rule((jid, "panel", x.get("panel")), who, panel_ref, L, x.get("panel"))
    rule((jid, "chain"), who, check_chain, segments)
    if h3.get("context_from"):
        rule((jid, "context", h3["context_from"]), who, context_job, L.data, h3["context_from"].split("/")[0])
    one_approved(f"{who} takes", [t.get("n") for t in jb["takes"] if t.get("verdict") == "approved"])
    for t in jb["takes"]:
        rule((jid, "symptoms", t.get("n")), f"take {jid}/{t.get('n')}", check_symptoms, t.get("symptoms"), t.get("verdict"))
    if grade == "final" and (was is None or job_grade(was) != "final" or was.get("waiver") != jb.get("waiver")):
        rule((jid, "final"), "", check_final, jid, final_unmet(L, sc, jb), (jb.get("waiver") or {}).get("unmet") or [])
    if was and (was.get("clip") or {}).get("sha1") != (jb.get("clip") or {}).get("sha1"):
        rule((jid, "clip"), "", check_clip_change, was)
    if was and h3 and was.get("h3") and was["h3"] != h3:
        rule((jid, "h3"), "", check_h3, jb)


def _files_of(x):
    """Every registered file (a path with its sha1) in a value of the ledger."""
    if isinstance(x, dict):
        if x.get("path") and x.get("sha1"):
            yield x
        x = list(x.values())
    for y in x if isinstance(x, list) else ():
        yield from _files_of(y)


FILE_FIELDS = ("sheet", "voice", "plate", "video")  # a path kept as typed, with no sha1: a command warns, never refuses


def _typed_files(key, x):
    if isinstance(x, dict):
        for k, y in x.items():
            yield from _typed_files(k, y)
    elif key in FILE_FIELDS and isinstance(x, str) and x and not re.match(r"[A-Za-z]{2,}:", x):  # not memory:...
        yield x


EDITED = re.compile(r"(?:project|film:(\S+)) (story|script|song) (v\d+) (amended|removed) by \w+ \(was (\w+).*", re.S)
UNDONE = re.compile(r"reverted change (\d+): (?:the revert of change (\d+)|(.*))", re.S)
TEXT_WORDS = {"story": "Idea", "script": "Script", "song": "Song brief"}


def plain_event(event: str) -> str:
    """A logged event as the desk says it: an edit in place, a removal and an undo without file marks and paths."""
    m = UNDONE.fullmatch(event)
    if m:
        return f"Undid change {m[1]}: " + (f"the undo of change {m[2]}" if m[2] else plain_event(m[3]))
    m = EDITED.fullmatch(event)
    if not m:
        return event
    return (f"{TEXT_WORDS[m[2]]} {m[3]} {'edited in place' if m[4] == 'amended' else 'removed'}"
            + (f", film {m[1]}" if m[1] else "") + (f" (it was {m[5]})" if m[5] != "pending" else ""))


def revert_notices(L: Ledger, save: dict) -> list[str]:
    """What a revert that goes through cannot do, or leaves for the director to see to: plain sentences."""
    out = []
    for c in save["changes"]:
        p, was, now_ = c["path"], c.get("before"), c.get("after")
        if p[0] in ("bible", "scenes"):
            out += [f"The file {f} is not there any more. Its name goes back, the picture or sound does not."
                    for f in _typed_files(p[-1], was) if not abs_path(L, f).exists()]
        if p[2:3] == ["audio"] and len(p) == 4 and "before" not in c and (now_ or {}).get("made_from"):
            out.append(f"Sound {p[3]} was made by a voice run. The run, its cost and the file stay on record; only the "
                       f"sound leaves the scene.")
    return list(dict.fromkeys(out))


def _beside_current(L: Ledger, save: dict) -> tuple[list[dict], list[str]]:
    """The changes to put back, and what to say of them: versions that were removed with the current one, whose slot
    holds a new current version by now, come back as earlier versions beside it."""
    found, said = list(save["changes"]), []
    for c in save["changes"]:
        sl = changes.at(L.data, c["path"][:-1]) if c["path"][-1] == "current" else None
        gone = [x for x in found if x["path"][:-1] == [*c["path"][:-1], "versions"] and "after" not in x]
        if not gone or not isinstance(sl, dict) or sl.get("current") in (None, c.get("after")):
            continue
        found.remove(c)
        said.append(f"{sl['current']} stays the current version; what comes back stands before it.")
        if any(x.get("verdict") == "approved" for x in sl["versions"]):
            for x in [x for x in gone if x["before"].get("verdict") == "approved"]:
                found[found.index(x)] = {**x, "before": {**x["before"], "verdict": "superseded"}}
                said.append(f"{x['path'][-1]} was approved. Another version is approved now, so it comes back as superseded.")
    return found, said


def _unruled(L: Ledger, found: list[dict], said: list[str]) -> list[dict]:
    """The changes to put back of an edit in place: a verdict on the edited words is not one on the words that come back,
    so those come back waiting for one. A verdict the edit itself changed goes back as it was."""
    out = list(found)
    for c in found:
        v = c["path"][:-1]
        entry = changes.at(L.data, v)
        if v[-2:-1] != ["versions"] or c["path"][-1] != "sha1" or not isinstance(entry, dict):
            continue
        now_, own = entry.get("verdict"), next((x for x in found if x["path"] == [*v, "verdict"]), None)
        if now_ == (own.get("after") if own else "pending"):
            continue
        out = [x for x in out if x is not own] + [{"path": [*v, "verdict"], "before": "pending", "after": now_}]
        said.append(f"{v[-1]} was {now_}, on the words it has now. It comes back waiting for your verdict.")
    return out


def revert_plan(L: Ledger, n: int) -> tuple[dict, dict, list[str], list[tuple[str, bytes]]]:
    """(the ledger's data with change n put back, the change, its notices, the files to write with it as Ledger.save
    takes them), or a UserError saying why it cannot be. Nothing is written here. A version comes back only with the
    file it registered: still there, or kept when an edit in place or a removal took it."""
    save = next((s for s in history(L.data) if s["n"] == n), None)
    if save is None:
        raise refusal(f"There is no change {n} in this world.")
    if save["reverted_by"]:
        raise refusal(f"This change was already undone, by change {save['reverted_by']}.")
    why = on_record(L, save)
    if why:
        raise refusal(why)
    for c in save["changes"]:
        for key, depth in changes.items_of(c["path"])[-1:]:
            (kind, _, name), entry = key.partition(":"), changes.at(L.data, c["path"][:depth])
            if kind in LOCK_HOLDS and isinstance(entry, dict) and c["path"][depth:depth + 1] not in (["state"], ["state_log"]):
                check_unlocked(kind, name, entry, c["path"][depth:depth + 1] or None)
    found, said = _beside_current(L, save)
    found = _unruled(L, found, said)
    data, writes = copy.deepcopy(L.data), []
    try:
        changes.put_back(data, found)
    except changes.ChangedSince as e:
        later = next((s for s in history(L.data) if s["n"] and s["n"] > n and any(
            c["path"][:len(e.path)] == e.path or e.path[:len(c["path"])] == c["path"] for c in s["changes"])), None)
        raise refusal("What this changed was changed again since" + (
            f", by change {later['n']} ({plain_event(later['events'][0])}). {on_record(L, later) or 'Undo that one first.'}"
            if later else "."))
    for c in found:
        p = c["path"]
        edit = p[-3:-2] == ["versions"] and p[-1] == "sha1"
        if edit and changes.at(L.data, [*p[:-3], "current"]) != p[-2]:
            later = next((s for s in history(L.data) if s["n"] and s["n"] > n and s["reverts"] is None and not s["reverted_by"]
                          and any(x["path"] == [*p[:-3], "current"] for x in s["changes"])), None)
            raise refusal(f"{p[-2]} is not the current version any more, so its edit cannot be undone" + (
                f": change {later['n']} came after it ({plain_event(later['events'][0])}). "
                f"{on_record(L, later) or 'Undo that one first.'}" if later else "."))
        if p[-2:-1] == ["versions"] and "before" not in c:  # its number is not given again: its file is still there
            number_gone(changes.at(data, p[:-2]), vnum(p[-1]))
        back = changes.at(data, p if p[-1] not in ("path", "sha1") else p[:-1])
        for x in _files_of(back if back is not changes.MISSING else None):
            f, kept = abs_path(L, x["path"]), L.kept_copy(save, x["path"])
            if edit and (not f.is_file() or file_sha1(f) != c.get("after")):
                raise refusal(f"The file {x['path']} was written over since, outside the ledger, so this edit cannot be "
                              "undone. What it holds now is on the page: edit it there.")
            if edit or (kept is not None and not f.exists() and f.resolve().is_relative_to(L.dir.resolve())):
                writes.append((x["path"], kept.read_bytes()))
            elif not f.exists() or facts(f)[0] != x["sha1"]:
                raise refusal(f"The file {x['path']} is gone or has changed since, so this cannot be put back.")
    if any(c["path"][0] == "format" for c in save["changes"]):
        data["format"]["bar_s"] = bar_seconds(data["format"].get("bpm"), data["format"].get("meter"))
    there = ledger_problems(L, L.data)
    new = [said for key, said in ledger_problems(L, data).items() if key not in there]
    if new:
        raise refusal(f"This cannot be put back as things stand: {new[0]}", " | ".join(new[1:6]) or None)
    check_shape(data, L.path)
    return data, save, [*said, *revert_notices(L, save)], writes


def cmd_history(a):
    """Who changed what, newest first: the world's, or one item's with --item (a thread key)."""
    L = Ledger(a.project).load()
    rows = history(L.data, a.item)
    if a.json:
        print(json.dumps(rows[:a.limit], indent=2, ensure_ascii=False))
        return 0
    for s in rows[:a.limit]:
        print(f"{s['n'] or '-'} {s['date']} {s['by'] or '?'}: {'; '.join(s['events'])}"
              + (f" [reverted by {s['reverted_by']}]" if s["reverted_by"] else ""))
    print(f"changes: {min(len(rows), a.limit)} of {len(rows)}")
    return 0


def cmd_revert(a):
    """Put back what one change changed, as a new change: the director's act."""
    L = Ledger(a.project).load()
    if a.seen is not None and a.seen != len(L.data["log"]):
        raise refusal("The world changed since this was shown. Look again.")
    L.data, save, notices, writes = revert_plan(L, a.n)
    said = f"reverted change {a.n}: " + (f"the revert of change {save['reverts']}" if save["reverts"] else save["events"][0])
    L.save(said, reverts=a.n, writes=writes)
    print(said)
    for x in notices:
        print(f"notice: {x}")
    return 0


def outside_files(L: Ledger) -> list[str]:
    """The files the ledger names that are not in the world's folder: an archive of the folder does not hold them."""
    data = {k: v for k, v in L.data.items() if k != "log"}
    root = L.dir.resolve()
    named = dict.fromkeys([*(x["path"] for x in _files_of(data)), *_typed_files("", data)])
    return [p for p in named if not abs_path(L, p).resolve().is_relative_to(root)]


ARCHIVING = "An archive of this world is being saved. Wait until it is done."


def archive_lock(world: Path) -> FileLock:
    """Held while a world is archived. A run writes its marker and then looks here; an archive takes this and then looks
    for markers: whichever comes second gives way."""
    return FileLock(backups.home(world) / "archive.lock", busy=ARCHIVING)


def archiving(world: Path) -> bool:
    lock = archive_lock(world)
    if not lock.path.exists():
        return False
    if not lock.acquire(0.3):  # two that look at the same moment do not take each other for an archive
        return True
    lock.release()
    return False


def cmd_archive(a):
    """The world's folder as one zip, outside projects/ (backups.py). It does not take the ledger's lock: a long copy must
    not hold up the world's other saves."""
    L = Ledger(a.project).load()
    try:
        backups.home(L.dir).mkdir(parents=True, exist_ok=True)
        with archive_lock(L.dir):
            file, facts = backups.save_archive(L.dir, str(L.data.get("title") or L.dir.name), reads_as_key,
                                               outside_files(L))
    except backups.Problem as e:
        raise refusal(str(e))
    except OSError:
        raise refusal("The archive could not be written. The disk may be full or read only.")
    print(f"archive saved: {posix(file)}")
    print(f"{facts['files']} files, {facts['bytes'] / 1e6:.1f} MB")
    for x in facts["left_out"]:
        print(f"notice: not in it: {x['path']} ({x['why']})")


OPENED = "opened_from.json"  # takes/runs/: {request id: the world that sent it}, the requests that are fetched there


def requests_elsewhere(world: Path) -> dict:
    """The paid requests this world's folder names that another world sent and fetches. Raises OSError or ValueError when
    that cannot be told."""
    f = Path(world) / "takes" / "runs" / OPENED
    data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    if not isinstance(data, dict) or not all(isinstance(x, str) for x in data.values()):
        raise ValueError(f"{OPENED} is not a list of requests")
    return data


def settle_opened(L: Ledger, name: str, came_from: str) -> None:
    """What an opened world may not take over from the one that was archived. Its conversations keep their text, and the
    next turn starts a new Claude session (the old ones are not in the archive). A paid request that was sent and never
    fetched stays the world's that sent it, unless this is that world again, under its own name."""
    for f in sorted((L.dir / "discussions").glob("*.jsonl")):
        text = f.read_bytes()
        with open(f, "ab") as fh:
            fh.write((b"" if not text or text.endswith(b"\n") else b"\n")
                     + (json.dumps({"type": "opened", "at": now(), "from": came_from}, ensure_ascii=False) + "\n").encode("utf-8"))
    held = {t.get("request_id") for sc in L.data["scenes"] for jb in sc["jobs"] for t in jb["takes"]}
    away = {}
    for f in L.dir.glob("jobs/*/take_*.json"):
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        rid = rec.get("prediction_id") if isinstance(rec, dict) else None
        if isinstance(rid, str) and rid not in held and not f.with_suffix(".mp4").exists():
            away[rid] = came_from
    away = {rid: w for rid, w in {**away, **requests_elsewhere(L.dir)}.items() if w.casefold() != name.casefold()}
    out = L.dir / "takes" / "runs" / OPENED
    if away or out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(away, indent=2) + "\n", encoding="utf-8")


def cmd_open_archive(a):
    """An archive as a new world; never over a folder that is there."""
    world = project_dir(a.project)
    if not ID_RE.fullmatch(world.name):
        raise refusal("The folder name needs a letter or digit to start, then only letters, digits, dot, dash and underscore.")
    if world.exists():
        raise refusal(f"There is a folder named {world.name} already. Choose another name.")
    if not Path(a.file).is_file():
        raise refusal("There is no such archive.")

    def check(folder: Path, facts: dict) -> None:
        try:
            L = Ledger(str(folder)).load()
        except LedgerError:
            raise backups.Problem("The ledger in this archive cannot be read here. Nothing was opened.")
        settle_opened(L, world.name, facts["world"])

    try:
        facts = backups.open_archive(Path(a.file), world, check)
    except backups.Problem as e:
        raise refusal(str(e))
    except OSError:
        raise refusal("The archive could not be opened. The disk may be full or read only.")
    print(f"opened as {world.name}: {facts['files']} files, saved {facts.get('saved')}")


def cmd_symptoms(a):
    if a.json:
        print(json.dumps(SYMPTOMS, indent=2, ensure_ascii=False))
        return 0
    for k, s in SYMPTOMS.items():
        print(f"{k:<9} {s['step']:<10} {s['label']} -> {s['first']}")
    return 0


def load_targets():
    """The target registry and compile (targets.py, beside this file), loaded when a package is asked for."""
    if not Path(__file__).with_name("targets.py").is_file():
        raise UserError("scripts/film_production/targets.py is not there yet; no package compiled")
    return sibling("targets")


def cmd_package(a):
    """Compile a job's package for its target (scripts/film_production/targets.py); --write puts the files in the job
    folder. The ledger is only read."""
    L = Ledger(a.project).load()
    kind_type, job, sc = resolve_scope(L.data, a.jid)
    if kind_type != "job":
        raise UserError(f"{a.jid} is a {kind_type}, not a job")
    try:
        targets = load_targets()
        if a.write:
            paths, problems = targets.write_package(L, sc, job)
            package = None
        else:
            package, problems = targets.compile(L, sc, job)
    except (UserError, LedgerError):
        raise
    except Exception:  # the executor's own failure: never a traceback to the director
        raise UserError(f"the {job.get('target') or 'target'} compile failed inside targets.py; nothing written")
    if package is not None:
        print(json.dumps(package, indent=2, ensure_ascii=False))
    for p in problems:
        print(f"problem: {p}")
    try:
        checked = [] if a.write else targets.prompt_notices(targets.prompt_check(L, job, package))
    except Exception:  # the check is a notice: its own failure never takes the package down
        checked = ["The prompt could not be checked against the prompt laws."]
    for x in lock_notices(L, job) + same_failure_notices_job(job) + real_notices(L.data, job) + checked:
        print(f"notice: {x}")
    if a.write:
        for p in paths:
            print(f"wrote {posix(p)}")
    print(f"package {job['id']} ({job.get('target') or '-'}, {job_grade(job)}): "
          + (f"{len(problems)} problem(s)" if problems else "no problems"))
    return 0


def registered_entries(data):
    """(where, entry) for every registered file, in registration order; the reference library last."""
    for kind, scope, x in _world_versions(data):
        yield f"{scope} {kind} {x.get('v')}", x
    yield from _scene_entries(data)
    for x in library_of(data):
        yield f"library {x.get('id')}", x


def _scene_entries(data):
    for sc in data["scenes"]:
        owners = [("scene", sc)] + [("shot", sh) for sh in sc["shots"]] + [("job", jb) for jb in sc["jobs"]]
        for kind_type, obj in owners:
            for kind in KINDS[kind_type]:
                for x in slot(kind_type, obj, kind)["versions"]:
                    yield f"{oid(obj)} {kind} {x.get('v')}", x
        for kind in LEGACY["scene"]:
            for x in ((sc.get("artifacts") or {}).get(kind) or {}).get("versions", []):
                yield f"{sc['id']} {kind} {x.get('v')}", x
        for jb in sc["jobs"]:
            if jb.get("clip"):
                yield f"{jb['id']} clip", jb["clip"]
            for t in jb["takes"]:
                yield f"{jb['id']} take {t.get('n')}", t
        for x in sc.get("audio") or []:
            yield f"{sc['id']} audio {x.get('id')}", x


def cmd_verify(a):
    L = Ledger(a.project).load()
    latest = {}
    for where, x in registered_entries(L.data):
        if x.get("path"):
            # a script-rebuilt file overwritten in place is re-registered; only its latest registration must match
            latest[os.path.normcase(str(abs_path(L, x["path"]).resolve()))] = (where, x)
    problems = []
    for where, x in latest.values():
        f = abs_path(L, x["path"])
        if not (f.is_file() or f.is_dir()):
            problems.append(f"MISSING  {where}: {x['path']}")
        elif x.get("sha1") and facts(f)[0] != x["sha1"]:
            problems.append(f"CHANGED  {where}: {x['path']} (sha1 differs from the registered file)")
    for line in problems:
        print(line)
    if problems:
        print(f"verify: {len(problems)} of {len(latest)} registered files missing or changed")
        return 1
    print(f"verify: all {len(latest)} registered files present and unchanged")
    return 0


def cmd_status(a):
    L = Ledger(a.project).load()
    film = find_film(L.data, a.film) if a.film else None
    if a.json:  # with --film: that film and its scenes, as the text shows; the world's parts stay whole
        data = dict(L.data, films=[film], scenes=film_scenes(L.data, film)) if film else L.data
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return 0
    print("\n".join(status_lines(L, film=film)))


def cmd_next(a):
    L = Ledger(a.project).load()
    film = find_film(L.data, a.film) if a.film else None
    print(next_step(L, film))
    for x in same_failure_notices(L.data, film):
        print(f"notice: {x}")


def md_table(headers: list[str], rows: list[list]) -> list[str]:
    def cell(x):
        return "" if x is None else str(x).replace("|", "\\|").replace("\n", " ")
    return (["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
            + ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows])


def cmd_board(a):
    L = Ledger(a.project).load()
    data = L.data
    film = find_film(data, a.film) if a.film else None
    spent = world_spend(L)
    unpriced = spent["unpriced"]
    out = [f"# {data.get('title')}" + (f" - {film.get('title')}" if film else "") + " - production board", "",
           f"Project `{data.get('project')}`, ledger updated {data.get('updated')}. "
           f"Generated by `fp board` from {LEDGER}; edit the ledger, not this file.", "",
           format_line(data), "",
           f"Spend to date {money(spent['total'])} = {spend_parts(spent)}"
           + (f" ({unpriced} take(s) unpriced)" if unpriced else "") + ".", "",
           project_line(data), "",
           *[x for f in ([film] if film else films_in_order(data)) for x in (film_line(L, f), "")],
           "## Scenes", ""]
    scenes = film_scenes(data, film) if film else scenes_in_order(data)
    out += md_table(["id", "name", "order", "step", "status", "track", *KINDS["scene"], "shots", "jobs"],
                    [[sc["id"], sc.get("name"), sc.get("order"), scene_step(sc), sc.get("status"), track(sc),
                      *(vcell(slot("scene", sc, k)) for k in KINDS["scene"]), len(sc["shots"]), len(sc["jobs"])]
                     for sc in scenes]) if scenes else ["(no scenes)"]
    for sc in scenes:
        out += ["", f"## {sc['id']} {sc.get('name', '')}", ""]
        if sc.get("purpose"):
            out += [sc["purpose"], ""]
        history = [f"{k} {slot_counts(sl)}" for k in LEGACY["scene"]
                   if (sl := (sc.get("artifacts") or {}).get(k)) and sl.get("versions")]
        if history:
            out += ["History (retired rungs, off the ladder): " + "; ".join(history), ""]
        refs = [f"{k} {c['v']} {ref_line(c)}" for k in KINDS["scene"]
                if ref_line(c := current(slot("scene", sc, k)))]
        if refs:
            out += ["; ".join(refs), ""]
        out += ["### Shots", ""]
        out += md_table(["id", "range", "beat", "size / angle / move", "location", "cast", "board", "paint"],
                        [[sh["id"],
                          f"{sh['range_s'][0]}-{sh['range_s'][1]} s" if sh.get("range_s") else "",
                          sh.get("beat") or (f"beats {sh['beats']}" if sh.get("beats") else None),
                          " / ".join(str(sh.get(k) or (sh.get("height") if k == "angle" else None) or "-")
                                     for k in ("size", "angle", "move")),
                          sh.get("location"), ", ".join(sh.get("cast") or []),
                          vcell(slot("shot", sh, "board")), vcell(slot("shot", sh, "paint"))]
                         for sh in sc["shots"]]) if sc["shots"] else ["(no shots)"]
        out += ["", "### Jobs", ""]
        rows = []
        for jb in sc["jobs"]:
            usd = sum(float(t["usd"]) for t in jb["takes"] if t.get("usd") is not None)
            verdicts = ", ".join(f"{t['n']} {t.get('verdict')}" for t in jb["takes"]) or "-"
            w = jb.get("waiver")
            rows.append([jb["id"], ", ".join(jb.get("shots", [])), jb.get("route"),
                         f"{num(jb.get('duration_s') or 0)} s", vcell(slot("job", jb, "prompt")),
                         f"{len(jb['takes'])} / {money(usd)} / {verdicts}",
                         "direct" if track(sc) == "direct" else clip_cell(sc, jb),
                         job_grade(jb) + (f" (waiver {w.get('date')})" if w else ""), jb.get("target"),
                         len(jb.get("refs") or [])])
        out += md_table(["id", "shots", "route", "duration", "prompt", "takes: n / usd / verdict", "clip", "grade",
                         "target", "refs"], rows) if rows else ["(no jobs)"]
    out += ["", "## Library", ""]
    out += md_table(["id", "kind", "path", "tags", "about", "cast", "locations", "scenes"],
                    [[x["id"], x.get("kind"), x.get("path"), ", ".join(x.get("tags") or []), x.get("about"),
                      ", ".join(links(x, "cast")), ", ".join(links(x, "locations")),
                      ", ".join(links(x, "scenes"))] for x in library_of(data)]) \
        if library_of(data) else ["(no library entries)"]
    learned = data.get("learnings") or []
    out += ["", "## Learnings", ""]
    out += md_table(["id", "state", "by", "text", "source", "platform", "note"],
                    [[x["id"], x.get("state"), x.get("by"), x.get("text"), x.get("source"), x.get("platform"),
                      x.get("note")] for x in learned]) if learned else ["(no learnings)"]
    out += ["", "## Costs", ""]
    out += md_table(["date", "usd", "what", "route", "job"],
                    [[c.get("date"), money(c.get("usd")), c.get("what"), c.get("route"), c.get("job")]
                     for c in data["costs"]]) if data["costs"] else ["(no extra costs; take spend is in the jobs tables)"]
    out += ["", "## Log (last 15)", ""] + [f"- {e.get('date')} {e.get('event')}" for e in data["log"][-15:]]
    out += ["", "## Next", "", next_step(L, film), ""]
    dest = L.dir / ("production.md" if film is None else f"production_{film['id']}.md")
    dest.write_text("\n".join(out), encoding="utf-8")
    print(f"wrote {posix(dest)}")


def cmd_handoff(a):
    L = Ledger(a.project).load()
    data = L.data
    stamp = datetime.now().astimezone()
    dest = L.dir / f"HANDOFF_{stamp:%Y-%m-%d}.md"
    film = find_film(data, a.film) if a.film else None
    opened = [f"- {scope} {kind}: {what} -> {cmd}" for kind, scope, what, cmd in project_open(L, [film] if film else None)]
    opened += [f"- {sc['id']} {rung}: {what} -> {cmd}" for sc in (film_scenes(data, film) if film else scenes_in_order(data))
               for rung, what, cmd in open_items(L, sc)]
    section = [f"## {stamp:%H:%M}", ""] + ([f"Film {film['id']} \"{film.get('title')}\"", ""] if film else [])
    if a.note:
        section += [a.note, ""]
    section += ["### Status", "", "```text", *status_lines(L, with_next=False, film=film), "```", "",
                "### Open verdicts", "", *(opened or ["- none"]), "",
                "### Last 20 log lines", "", *[f"- {e.get('date')} {e.get('event')}" for e in data["log"][-20:]], "",
                "### Next", "", next_step(L, film), ""]
    if dest.exists():
        with open(dest, "a", encoding="utf-8") as fh:
            fh.write("\n" + "\n".join(section))
        print(f"appended a {stamp:%H:%M} section to {posix(dest)}")
    else:
        dest.write_text(f"# Handoff {stamp:%Y-%m-%d} - {data.get('title')}\n\n" + "\n".join(section), encoding="utf-8")
        print(f"wrote {posix(dest)}")


# --------------------------------------------------------------------------- argparse
class Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kw):
        kw.setdefault("allow_abbrev", False)
        super().__init__(*args, **kw)

    def error(self, message):
        raise refusal(parse_sentence(message), f"{self.prog}: {message}")


def parse_sentence(message: str) -> str:
    """argparse's complaint as a plain sentence in the director's terms; the raw text follows on line two."""
    m = re.fullmatch(r"argument ([^:]+): (.*)", message, re.S)
    if m:
        names = [x.strip() for x in m.group(1).split("/")]
        name = next((x for x in names if x.startswith("--")), names[0]).lstrip("-").replace("-", " ").replace("_", " ")
        why = m.group(2)
        if c := re.match(r"invalid choice: '?([^'(]*)'? \(choose from (.*)\)", why):
            return f"The {name} '{c.group(1)}' is not one of: {c.group(2).replace(chr(39), '')}."
        if c := re.match(r"(?:not a (?:finite )?number|invalid float value): '?([^']*)'?", why):
            return f"The {name} '{c.group(1)}' is not a number."
        if c := re.match(r"invalid int value: '?([^']*)'?", why):
            return f"The {name} '{c.group(1)}' is not a whole number."
        if why.startswith("time must be >= 0"):
            return f"The {name} must be 0 s or later."
        if why.startswith("expected"):
            return f"The {name} needs a value."
        return f"The {name} could not be read."
    if message.startswith("the following arguments are required: "):
        missing = [x.lstrip("-").replace("-", " ").replace("_", " ")
                   for x in message.split(": ", 1)[1].split(", ")]
        return f"Something is missing: {', '.join(missing)}."
    if message.startswith("unrecognized arguments"):
        return "Some of what was given is not understood here."
    return "The command could not be read."


def real_flags(s) -> None:
    s.add_argument("--real", help="the real game or world it belongs to; \"\" clears it and its source pictures")
    s.add_argument("--real-refs", help="its source pictures: library ids, comma separated; \"\" clears")


def build_parser() -> Parser:
    ap = Parser(prog="fp", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)

    def sub(name, fn, *positionals):
        s = sp.add_parser(name)
        s.add_argument("project")
        for p in positionals:
            s.add_argument(p)
        s.set_defaults(fn=fn)
        return s

    s = sub("init", cmd_init)
    s.add_argument("--title", required=True)
    s.add_argument("--aspect", default="16:9")
    s.add_argument("--fps", type=int, default=24)
    s.add_argument("--length", type=finite)
    s.add_argument("--bpm", type=finite)
    s.add_argument("--meter", default="3/4")
    s.add_argument("--video", default="seedance-2.5")
    s.add_argument("--platform", default="fal")
    s.add_argument("--stills", default="krea2")
    s.add_argument("--previs", default="blender-clay")

    s = sub("project", cmd_project)
    s.add_argument("op", choices=["set"])
    for k in ("title", "aspect", "fps", "length", "bpm", "meter", *PROJECT_ROUTE):
        s.add_argument(f"--{k}")
    s.add_argument("--background", help="the world's backstory and context, in the director's words; \"\" clears")
    s.add_argument("--background-file", help="a text file holding the background")
    s.add_argument("--bin-days", type=int, help=f"how long what was removed or edited over is kept, 1 to {BIN_MOST} "
                                                f"days, 0 for good (default {BIN_DAYS}); the director's")
    s.add_argument("--json", action="store_true")

    s = sub("bible", cmd_bible)
    s.add_argument("op", choices=["set"])
    s.add_argument("key", choices=list(BIBLE_KEYS))
    s.add_argument("value")

    s = sub("cast", cmd_cast)
    s.add_argument("op", choices=["add", "set", "fill", "remove", "list", "state"])
    s.add_argument("name", nargs="?")
    s.add_argument("value", nargs="?", help=f"state: {' | '.join(ASSET_STATES)}; fill: the sheet's file")
    for flag in ("--sheet", "--voice", "--height", "--colour", "--lora", "--about", "--voice-id", "--voice-name",
                 "--evidence", "--note"):
        s.add_argument(flag)
    real_flags(s)

    s = sub("location", cmd_location)
    s.add_argument("op", choices=["add", "set", "fill", "remove", "list", "state"])
    s.add_argument("name", nargs="?")
    s.add_argument("value", nargs="?", help=f"state: {' | '.join(ASSET_STATES)}; fill: the plate's file")
    s.add_argument("--plate")
    s.add_argument("--about")
    real_flags(s)
    s.add_argument("--evidence", help="state tested: what was run (a take jid/n, or words)")
    s.add_argument("--note")

    s = sub("film", cmd_film)
    s.add_argument("op", choices=["add", "set", "fork", "remove", "list"])
    s.add_argument("fid", nargs="?", help="set, fork, remove: the film id fNN")
    s.add_argument("--title")
    s.add_argument("--about")
    s.add_argument("--length", help="the film's target length in seconds; \"\" clears")
    s.add_argument("--budget", help="the film's budget in dollars (the director's; it warns, a job's cap refuses); \"\" clears")
    s.add_argument("--order", type=int)
    s.add_argument("--background", help="the film's backstory and context; \"\" clears")
    s.add_argument("--background-file", help="a text file holding the background")
    s.add_argument("--json", action="store_true")

    s = sub("continuity", cmd_continuity)
    s.add_argument("op", choices=["set", "list"])
    s.add_argument("sid", nargs="?", help="set: the scene id")
    s.add_argument("--time", help=f"the scene's time of day: {', '.join(continuity.TIMES)}; \"\" clears")
    s.add_argument("--cast", help="the cast member the wardrobe, props and injuries are of")
    for field in continuity.FIELDS:
        s.add_argument(f"--{field}", help=f"their {field} in this scene, a few words; \"\" clears")
    s.add_argument("--new-day", choices=["on", "off"], help="the scene starts another day: its time of day runs from there")
    s.add_argument("--scene-props", help="the props in the scene that nobody carries, a few words; \"\" clears")
    for field in (*continuity.KEYS, *continuity.FIELDS):
        s.add_argument(f"--{field.replace('_', '-')}-why",
                       help=f"why the {field.replace('_', ' ')} changes in this scene (the director's); \"\" clears")
    s.add_argument("--film", help="list: only this film")
    s.add_argument("--json", action="store_true")

    s = sub("background", cmd_background)
    s.add_argument("--film", help="that film's background, not the world's")
    s.add_argument("--json", action="store_true")

    s = sub("lock", cmd_lock)
    s.add_argument("op", choices=["add", "set", "state", "remove", "list"])
    s.add_argument("target", nargs="?", help="set, state, remove: the lock id KNNN")
    s.add_argument("value", nargs="?", help=f"state: {' | '.join(ASSET_STATES)}")
    s.add_argument("--kind", choices=LOCK_KINDS)
    s.add_argument("--owner", help="light: a place; voice, behaviour: a cast name; lens: none; other: optional")
    s.add_argument("--title")
    s.add_argument("--text", help="the exact words")
    s.add_argument("--file", help="a text file holding the exact words")
    s.add_argument("--evidence")
    s.add_argument("--note")
    s.add_argument("--json", action="store_true")

    s = sub("look", cmd_look)
    s.add_argument("op", choices=["add", "set", "use", "remove", "list"])
    s.add_argument("target", nargs="?", help="set, use, remove: the look id LKNNN; use none: no look of its own; "
                                               "list builds, list loras, list recipes: what is on this PC")
    s.add_argument("--words", help="list builds, loras, recipes: only those whose folder and name hold these words")
    s.add_argument("--build", help="the Krea build's file, as list builds names it")
    s.add_argument("--loras", help="the whole LoRA stack, JSON: [{\"path\", \"strength\", \"on\", \"trigger\"}], files as list loras names them")
    s.add_argument("--film", help="use: for this film, not the world")
    s.add_argument("--for", dest="picture", help="use: for this wanted picture, rNNN")
    s.add_argument("--title")
    s.add_argument("--clip", help="the text encoder's file")
    s.add_argument("--vae", help="the VAE's file")
    s.add_argument("--shift", help="the sampling shift; \"\" for none")
    s.add_argument("--steps")
    s.add_argument("--cfg")
    s.add_argument("--sampler")
    s.add_argument("--scheduler")
    s.add_argument("--size", help="WxH, each a multiple of 32")
    s.add_argument("--negative", help="the negative prompt")
    s.add_argument("--recipe", help="add: a recipe by its name in the ComfyUI workspace's recipe folder")
    s.add_argument("--of", help="add: the look a library picture was made with, rNNN, or a copy of a look, LKNNN")
    s.add_argument("--json", action="store_true")

    s = sub("ready", cmd_ready)
    s.add_argument("--film")
    s.add_argument("--scene")
    s.add_argument("--job")
    s.add_argument("--json", action="store_true")

    s = sp.add_parser("symptoms")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_symptoms, project="")

    s = sub("scene", cmd_scene)
    s.add_argument("op", choices=["add", "set", "remove", "list", "track"])
    s.add_argument("sid", nargs="?")
    s.add_argument("value", nargs="?", help=f"track: {' | '.join(TRACKS)}")
    s.add_argument("--name")
    s.add_argument("--purpose")
    s.add_argument("--order", type=int)
    s.add_argument("--track", choices=TRACKS)
    s.add_argument("--motion", choices=MOTIONS)
    s.add_argument("--motion-note")
    s.add_argument("--film", help="add: the film the scene is in (default: the only film); set: move it")

    s = sub("ref", cmd_ref)
    s.add_argument("op", choices=["add", "set", "remove", "list", "state", "want", "fill", "another", "same-look", "check", "prepare"])
    s.add_argument("target", nargs="?", help="add: the file | set, remove, state, fill, another, same-look, check, prepare: the library id rNNN")
    s.add_argument("--fields", help="a Krea 2 prompt as its nine fields, JSON {name: words}; those not named stay: "
                                    + ", ".join(krea_prompt.FIELDS))
    s.add_argument("--fields-of", metavar="MARK", help="with --fields: the mark of the prompt they were split from; "
                                                       "refused when it is another one now")
    s.add_argument("value", nargs="?", help=f"state: {' | '.join(ASSET_STATES)} | fill: the file")
    for flag in ("--tags", "--about", "--cast", "--location", "--scene", "--surface", "--prompt", "--prompt-file",
                 "--evidence", "--note"):
        s.add_argument(flag)
    s.add_argument("--kind", choices=list(REF_KINDS), help="want: the kind of file wanted")
    s.add_argument("--route", help="how it is or will be made: " + " | ".join(LIB_ROUTES) + "; \"\" clears")
    s.add_argument("--uses", help="how many generations it took; \"\" clears")
    real_flags(s)
    s.add_argument("--tag", help="list: only entries with this tag")

    s = sub("learn", cmd_learn)
    s.add_argument("op", choices=["add", "set", "list"])
    s.add_argument("target", nargs="?", help="set: the learning id LNNN")
    s.add_argument("--text")
    s.add_argument("--source")
    s.add_argument("--by", choices=["director", "claude"], default="claude")
    s.add_argument("--platform", action="store_true", help="also file it in the platform's inbox")
    s.add_argument("--state", choices=["kept", "dropped"])
    s.add_argument("--note")

    s = sub("package", cmd_package, "jid")
    s.add_argument("--write", action="store_true")

    s = sub("sends", cmd_sends, "jid")
    s.add_argument("--json", action="store_true")

    s = sub("affected", cmd_affected)
    s.add_argument("--json", action="store_true")
    s.add_argument("--film")

    s = sub("flag", cmd_flag)
    s.add_argument("op", choices=["add", "set", "list"])
    s.add_argument("target", nargs="?", help="set: the flag id FNNN")
    s.add_argument("--item", help="the item's key: scene:<sid>, job:<jid>, take:<jid>/<n>, rung:<sid>/<kind>, ...")
    s.add_argument("--text")
    s.add_argument("--cause")
    s.add_argument("--by", choices=FLAG_BY, default="claude")
    s.add_argument("--state", choices=FLAG_STATES)
    s.add_argument("--note")
    s.add_argument("--json", action="store_true")

    s = sub("report", cmd_report)
    s.add_argument("op", choices=["add", "list"])
    s.add_argument("--item")
    s.add_argument("--by", choices=REPORT_BY)
    s.add_argument("--file", help="add: the report file")
    s.add_argument("--of", help="add: the reviewed file")
    s.add_argument("--model")
    s.add_argument("--json", action="store_true")

    out_of_order = {"metavar": "WORDS", "help": "the director's words for work ahead of the recommended path; "
                                                "recorded in the note and the log, never required"}
    s = sub("plan", cmd_plan, "sid")
    s.add_argument("op", choices=["add"])
    s.add_argument("path")
    s.add_argument("--note")
    s.add_argument("--out-of-order", **out_of_order)

    s = sub("shots", cmd_shots, "sid")
    s.add_argument("op", choices=["import"])
    s.add_argument("shotlist")
    s.add_argument("--boards-dir")

    s = sub("shot", cmd_shot, "sid")
    s.add_argument("op", choices=["add", "set", "remove"])
    s.add_argument("shot_id")
    s.add_argument("--range", nargs=2, type=finite, metavar=("A", "B"), help="required on add")
    for flag in ("--beat", "--beats", "--size", "--angle", "--height", "--move", "--location", "--cast", "--action",
                 "--intent", "--cut-out"):
        s.add_argument(flag)
    s.add_argument("--lens", type=finite)
    s.add_argument("--keyframe", nargs="?", const="on", choices=["on", "off"])

    film_flag_ = {"help": "project story|script: the film (default: the only film)"}
    s = sub("art", cmd_art, "scope", "kind")
    s.add_argument("op", choices=["add", "retire", "amend", "remove", "show"])
    s.add_argument("path", help="add: the file or folder, or - for words given on standard input (story, script, song) | "
                                "retire, amend, show: the version, vN | remove: vN, older or all")
    s.add_argument("file", nargs="?", help="amend: the text file whose words replace the version's, or - as for add")
    s.add_argument("--rest", help="show, in a desk turn: the mark the part before ended with")
    s.add_argument("--base", help="amend: the sha1 of the version's file when it was read (show prints it); refused when it "
                                  "changed since, and required of a desk turn")
    s.add_argument("--expect", help="remove: the versions that go, v1,v2; refused when they are not exactly these")
    s.add_argument("--note")
    s.add_argument("--parent")
    s.add_argument("--out-of-order", **out_of_order)
    s.add_argument("--film", **film_flag_)

    s = sub("review", cmd_review, "scope", "kind", "v")
    s.add_argument("verdict", choices=["approve", "reject"])
    s.add_argument("--seen", help="the mark of the words that were read (words_mark); refused when they changed since")
    s.add_argument("--note")
    s.add_argument("--t", type=seconds)
    s.add_argument("--film", **film_flag_)

    s = sub("note", cmd_note, "scope")
    s.add_argument("target", nargs="*", help="<kind> <vN> | take <N> (omit for a note on the scope itself)")
    s.add_argument("--text", required=True)
    s.add_argument("--t", type=seconds)
    s.add_argument("--by", choices=["director", "claude"], default="director")
    s.add_argument("--film", **film_flag_)

    s = sub("audio", cmd_audio, "sid")
    s.add_argument("op", choices=["add", "set", "remove", "list"])
    s.add_argument("target", nargs="?", help="add: the sound file | set, remove: the audio id")
    s.add_argument("--kind")
    s.add_argument("--label")
    s.add_argument("--at", dest="at_s", type=finite, help="seconds on the scene's clock where the sound starts")
    s.add_argument("--in", dest="in_s", type=finite, help="seconds skipped at the head of the file")
    s.add_argument("--gain", dest="gain_db", type=finite, help="dB")
    s.add_argument("--mute", choices=["on", "off"])
    s.add_argument("--line", help="add: the spoken line lNN this voice sound was made from")
    s.add_argument("--voice-id", help="add --line: the voice it was spoken with (default: the line's voice now)")
    s.add_argument("--model", help="add --line: the provider's model")

    s = sub("line", cmd_line, "sid")
    s.add_argument("op", choices=["add", "set", "remove", "list"])
    s.add_argument("lid", nargs="?", help="set, remove: the line id lNN")
    s.add_argument("--who", help="a cast name or narrator")
    s.add_argument("--text")
    s.add_argument("--voice-id", help="this line's voice, over the speaker's; \"\" clears")
    s.add_argument("--at", dest="at_s", help="seconds on the scene's clock; \"\" clears")
    s.add_argument("--note")
    s.add_argument("--pos", type=int)
    s.add_argument("--keep-audio", action="store_true")
    s.add_argument("--json", action="store_true")

    s = sub("job", cmd_job, "sid")
    s.add_argument("op", choices=["add", "set", "ref", "grade", "segment"])
    s.add_argument("jid")
    s.add_argument("rest", nargs="*", help="ref: add <rNNN> | remove <rNNN> | clear; grade: draft | final; "
                                           "segment: add | set <k> | remove <k> | clear")
    s.add_argument("--shots", help="optional on a draft")
    s.add_argument("--route", help="the provider route (default from the target: fal-seedance | h3-local)")
    s.add_argument("--duration", type=finite)
    s.add_argument("--target", choices=TARGETS)
    s.add_argument("--grade", choices=GRADES, help="add: draft (default) or final (the final gate must pass)")
    s.add_argument("--video")
    s.add_argument("--clip", help="the blockout job slice (slice_jobs.py) this job sends as its guide video")
    s.add_argument("--blockout", help="the blockout version the clip was cut from (inferred from jobs.json)")
    s.add_argument("--images", type=int)
    s.add_argument("--audio", type=int)
    s.add_argument("--h3-mode", choices=H3_MODES)
    s.add_argument("--h3-size", metavar="WxH")
    s.add_argument("--h3-final", choices=["on", "off"])
    s.add_argument("--continuity", choices=MOTIONS)
    s.add_argument("--context-from", metavar="JID/N")
    s.add_argument("--frames-per-segment", type=int, help="chain: frames per segment (default 209)")
    s.add_argument("--steps", type=int, help="chain: sampler steps (default 20)")
    s.add_argument("--panel", help="segment add|set: the library entry rNNN the segment starts from")
    s.add_argument("--seed", type=int, help="segment add|set: the segment's seed")
    s.add_argument("--role", help="ref add: the role; ref set, remove: which entry. " + "|".join(REF_ROLES))
    s.add_argument("--at", help="ref add|set, role anchor: seconds into the job; ref set: \"\" clears")
    s.add_argument("--pos", type=int, help="ref add|set: 1-based position in the job's refs")
    s.add_argument("--new-role", help="ref set: the entry's new role, " + "|".join(REF_ROLES))
    s.add_argument("--as-is", metavar="WORDS", help="grade final: the director's words waiving the unmet gate")
    s.add_argument("--out-of-order", **out_of_order)

    s = sub("take", cmd_take, "jid")
    s.add_argument("args", nargs="+", help="add <path> | <N> approve|reject | <N> price")
    s.add_argument("--usd", type=finite)
    s.add_argument("--request-id")
    s.add_argument("--note")
    s.add_argument("--t", type=seconds)
    s.add_argument("--date")
    s.add_argument("--verdict", choices=["approved", "rejected", "pending"])
    s.add_argument("--symptom", action="append", help="with a rejection, repeatable: " + " | ".join(SYMPTOMS))

    s = sub("cost", cmd_cost)
    s.add_argument("op", choices=["add"])
    s.add_argument("--usd", type=finite, required=True)
    s.add_argument("--what", required=True)
    s.add_argument("--route")
    s.add_argument("--job")

    s = sub("gate", cmd_gate, "name")
    s.add_argument("state", choices=["pass", "fail", "pending"])
    s.add_argument("--evidence")
    s.add_argument("--film", help="finish: the film (default: the only film); the other gates are the world's")

    s = sub("adopt", cmd_adopt, "scope", "kind", "path")
    s.add_argument("--v")
    s.add_argument("--note")
    s.add_argument("--verdict", choices=["approved", "rejected", "pending"], default="pending")
    s.add_argument("--date")
    s.add_argument("--film", **film_flag_)

    sub("verify", cmd_verify)
    s = sub("status", cmd_status)
    s.add_argument("--json", action="store_true")
    s.add_argument("--film")
    s = sub("next", cmd_next)
    s.add_argument("--film")
    s = sub("board", cmd_board)
    s.add_argument("--film")
    s = sub("history", cmd_history)
    s.add_argument("--item", help="one item and what is inside it: scene:s01, job:j1, film:f01/story ...")
    s.add_argument("--limit", type=int, default=50)
    s.add_argument("--json", action="store_true")
    s = sub("revert", cmd_revert)
    s.add_argument("n", type=int, help="the change's number (fp history)")
    s.add_argument("--seen", type=int, help="how many entries the log held when it was looked at; refused when it moved")
    sub("archive", cmd_archive)
    sub("open-archive", cmd_open_archive, "file")
    s = sub("handoff", cmd_handoff)
    s.add_argument("--note")
    s.add_argument("--film")
    return ap


READS = ("status", "verify", "next", "affected", "sends", "ready", "symptoms", "background", "history",
         "archive")  # commands that only read the ledger (archive writes outside the project folder)
LIST_OPS = ("cast", "location", "scene", "ref", "learn", "flag", "report", "audio", "line", "film", "lock", "look",
            "continuity")  # `list`
# is a read


def is_read(a) -> bool:
    """A command that reads the ledger and writes nothing in the project folder. board and handoff write their
    files; package --write writes the job's package; both stay under the lock with every other write."""
    return (a.cmd in READS or (a.cmd == "package" and not a.write) or (a.cmd == "art" and a.op == "show")
            or (a.cmd in LIST_OPS and getattr(a, "op", None) == "list") or (a.cmd == "ref" and a.op == "check"))


def panel_refusal(a) -> str | None:
    """What a Claude turn inside the desk may not do (the director's acts): record a verdict, change a job's grade
    (make it final, or make a final job a draft), give
    the director's words (--as-is), keep or drop a learning, mark a flag addressed or ignored. None: allowed. Reads
    and field edits are always allowed; a turn may add a flag, set it to task or open, and propose."""
    if PANEL_MARK not in os.environ:
        return None
    if a.cmd == "review":
        return f"recording a verdict ({a.scope} {a.kind} {a.v} {a.verdict})"
    if a.cmd == "art" and a.op == "remove":
        return f"removing versions ({a.scope} {a.kind} {a.path})"
    if a.cmd == "art" and a.op == "amend" and (was := stored_verdict(a)) in ("approved", "rejected"):
        return f"editing {'an' if was == 'approved' else 'a'} {was} version ({a.scope} {a.kind} {a.path})"
    if a.cmd == "take":
        args = list(a.args)
        if len(args) >= 2 and args[1] in ("approve", "reject"):
            return f"recording a verdict (take {a.jid}/{args[0]} {args[1]})"
        if a.verdict in ("approved", "rejected"):
            return f"recording a verdict (a take registered as {a.verdict})"
    if a.cmd == "adopt" and a.verdict in ("approved", "rejected"):
        return f"recording a verdict (adopted as {a.verdict})"
    if a.cmd == "job" and (getattr(a, "as_is", None) is not None
                           or (a.op == "grade" and a.rest == ["final"]) or (a.op == "add" and a.grade == "final")):
        return f"making job {a.jid} final" + (" with the director's words (--as-is)" if a.as_is is not None else "")
    if a.cmd == "job" and a.op == "grade" and a.rest == ["draft"] and stored_job_grade(a) == "final":
        return f"making final job {a.jid} a draft"  # it loosens the gate and drops the director's waiver
    if a.cmd == "revert":  # it can put back a verdict, a lock or a grade as easily as a title
        return f"reverting change {a.n}"
    if a.cmd == "archive":
        return "saving an archive of the world"
    if a.cmd == "open-archive":
        return "opening an archive as a world"
    if a.cmd == "film" and a.budget is not None:
        return "setting a film's budget"
    if a.cmd == "project" and a.bin_days is not None:
        return "setting how long removed things are kept"
    if a.cmd == "continuity" and any(getattr(a, f"{f}_why") is not None for f in (*continuity.KEYS, *continuity.FIELDS)):
        return "ruling that a change between scenes is meant"
    if a.cmd == "film" and a.op == "fork":  # the parent's verdicts go along
        return f"making a variant of film {a.fid}"
    if a.cmd == "film" and a.op == "remove" and stored_variant(a):  # it goes with its scenes and their verdicts
        return f"removing the variant {a.fid}"
    if a.cmd == "gate":  # every gate write is the director's (2026-12-21); a gate is read through status
        return f"recording gate {a.name} as {a.state}"
    if a.cmd == "learn" and a.op == "set" and a.state is not None:
        return f"marking learning {a.target} {a.state}"
    if a.cmd == "flag" and a.op == "set" and a.state in ("addressed", "ignored"):
        return f"marking flag {a.target} {a.state}"
    if a.cmd in ("cast", "location", "ref", "lock") and getattr(a, "op", None) == "state":
        name = a.name if a.cmd in ("cast", "location") else a.target
        if a.value == "locked":
            return f"locking {a.cmd} {name}"
        if stored_state(a) == "locked":
            return f"unlocking {a.cmd} {name}"
    return None


def stored_job_grade(a) -> str | None:
    """The grade the ledger holds now for the job a `fp job` command names (None when it cannot be read: the command
    itself then says why)."""
    try:
        sc = find_scene(Ledger(a.project).load().data, a.sid)
        jb = next((x for x in sc["jobs"] if x["id"] == a.jid), None)
        return job_grade(jb) if jb else None
    except (UserError, LedgerError, OSError):
        return None


def stored_verdict(a) -> str | None:
    """The verdict the ledger holds now for the version an `fp art` command names (None when it cannot be read: the
    command itself then says why)."""
    try:
        data = Ledger(a.project).load().data
        kind_type, obj, _ = resolve_scope(data, a.scope)
        kind_type, obj = scope_owner(data, a, kind_type, obj, a.kind)
        return get_version(slot(kind_type, obj, a.kind), norm_v(a.path)).get("verdict")
    except (UserError, LedgerError, OSError):
        return None


def stored_variant(a) -> bool:
    """Whether the film a command names is a variant (False when it cannot be read: the command itself then says why)."""
    try:
        data = Ledger(a.project).load().data
        return forks.parent(data, find_film(data, a.fid)) is not None
    except (UserError, LedgerError, OSError):
        return False


def stored_state(a) -> str | None:
    """The state the ledger holds now for the cast member, place, library entry or lock a command names (None when it
    cannot be read: the command itself then says why)."""
    try:
        data = Ledger(a.project).load().data
        if a.cmd == "cast":
            entry = (data["bible"].get("cast") or {}).get(a.name)
        elif a.cmd == "location":
            entry = (data["bible"].get("locations") or {}).get(a.name)
        elif a.cmd == "ref":
            entry = find_ref(data, a.target)
        else:
            entry = find_lock(data, a.target)
        return state_of(entry)
    except (UserError, LedgerError, OSError):
        return None


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    try:
        a = build_parser().parse_args(argv)
        refusal = panel_refusal(a)
        if refusal:
            print(f"error: that is the director's to do on the desk: {refusal}", file=sys.stderr)
            return 3
        proj = project_dir(a.project) if (a.project or "").strip() else None
        if proj is not None and a.cmd == "init":
            proj.mkdir(parents=True, exist_ok=True)
        if proj is None or not proj.is_dir() or is_read(a):
            # nothing to guard: no project folder, or a read. A read takes no lock, so it leaves the project folder
            # exactly as it was; it is safe because every save is written beside and swapped whole (os.replace)
            return a.fn(a) or 0
        with ledger_lock(proj):  # every write, from before it reads the ledger until after it saves
            return a.fn(a) or 0
    except UserError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except LedgerError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
