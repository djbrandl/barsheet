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
import functools
import hashlib
import importlib.util
import json
import math
import os
import random
import shutil
import re
import sys
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
from film_production.core import assistants, base, clock, cut, cuts, files as files_, film_format, glb, guises, idents, kinds, model, names as names_, paid, rehearsals, requests_store, settings, shelf, shelf_undo, sources, spoken, standing, stills, tracks, versions  # noqa: E402
from film_production.core import money as money_, plan as plan_, rows as rows_, said as said_  # noqa: E402  (`money` is a figure in words here, `rows` and `said` any list)
from film_production.desk import assumed  # noqa: E402  (pure: how a text's beats are told apart)



def comfy_home() -> Path:
    """ComfyUI's folder, as this PC is set now (core/settings.py), for its models and its input and output; this one when none is set, so
    that what is looked for there is not found."""
    return settings.comfy_home() or ROOT


SCHEMA = idents.SCHEMA
PLAIN = "film_production/v5"  # the same, with the names themselves where v6 has ids; it stays so until `fp names` converts it
OLD_SCHEMAS = ("film_production/v1", "film_production/v2", "film_production/v3", "film_production/v4")  # migrated on
# load, saved as PLAIN
LEDGER = base.LEDGER
# The rungs `draft` and `final` (a take exists / a picked take exists) keep their names: the desk reads them. They
# are not the job grade `draft | final` (what its takes are meant for). No rung waits on an approval (2026-12-22).
LADDER = ("beats", "plan", "stills", "previs", "blockout", "refs", "prompt", "draft", "final", "finish")
KINDS = {"scene": ("beats", "plan", "stills", "previs", "blockout", "refs"), "shot": ("board", "paint"),
         "job": ("prompt",), "project": ("story", "script", "song"), "film": ("story", "script")}
PROJECT = "project"  # the scope word for the world's own kinds; never a scene, shot or job id
KIND_SAID = {"job": "take", "take": "version"}  # what a sentence calls the kinds that the ledger and the commands name otherwise
FILM_KINDS = KINDS["film"]  # held by a film; `project story|script` means the film named by --film, or the only film
FILM_SCOPE = "film:"  # `film:<fid>` is a film's scope as it is typed
LEGACY = {"scene": ("legacy_boards",)}  # retired rungs: kept as history, never on the ladder
RUNG = {"beats": "beats", "plan": "plan", "stills": "stills", "previs": "previs", "blockout": "blockout",
        "refs": "refs", "prompt": "prompt", "board": "board", "paint": "refs",  # shot paint = painted blockout frames
        "story": "story", "script": "script", "song": "song"}  # project kinds: not rungs
# quick: plan -> stills -> blockout; full: plan -> stills -> previs -> blockout; direct: no guide video, plan -> refs
TRACKS = ("quick", "full", "direct")
GUIDE_RUNGS = ("stills", "previs", "blockout")  # optional on the direct track, never required there
MOTIONS = ("none", "context", "chain")  # what a local H3 run of the scene needs to hold continuity
TARGETS = (*paid.PAID, "h3")  # the keys of the target registry (targets.py)
OWN = "own"  # a run whose takes are the director's own video files: no model, no prompt, nothing to start
JOB_TARGETS = (*TARGETS, OWN)  # what a job can be aimed at
GRADES = ("draft", "final")
REF_ROLES = ("character", "location", "look", "prop", "first", "last", "anchor", "panel", "guide", "voice", "music",
             "sound")
H3_MODES = ("t2v", "i2v", "fl2v", "ref2v")
FILE_KINDS = ("beats", "plan", "blockout", "story", "script", "song")  # one file per version (story, script: markdown)
DIR_KINDS = ("stills",)  # one folder per version: the shot stills, stills/<sid>/vNNN
# The six steps (core/kinds.py) over the ladder's rungs: a recommended path, never a wall. Idea and script are the
# film's story and script (not rungs); a shot board is storyboard work, a shot paint asset work, a run and its takes the shoot.
STEP_NAMES = kinds.STEP_NAMES
STEPS = {rung: f"{STEP_NAMES.index(s) + 1}/{len(STEP_NAMES)} {s}" for rung, s in kinds.RUNG_STEP.items()}
ASSET_STATES = ("draft", "tested", "locked")  # a cast member's, a place's, a library entry's and a lock's; absent: draft
LOCK_KINDS = ("lens", "light", "voice", "behaviour", "other")  # craft/reference-scoping.md, Locks
LOCK_OWNER = {"lens": None, "light": "place", "voice": "cast", "behaviour": "cast", "other": "any"}
LOCK_TEXT_MAX = 4000
LIB_ROUTES = (*stills.STILLS, "blender", "elevenlabs", stills.BY_HAND, "other")  # how a library file is made
STILLS_ROUTES = tuple(stills.STILLS)  # route.stills: the picture models (core/stills.py)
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
                        "or floats", "step": "shoot", "first": "The performance lines of the prompt"},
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
                 "step": "shoot", "first": "A new version with the same inputs, once; then name it in the prompt's "
                                           "exclusions"},
    "sound": {"label": "Music or sound is wrong", "step": "cut",
              "first": "The sound laid under the cut, or the sound reference"},
    "other": {"label": "Something else", "step": "shoot", "first": "Say what in the note"},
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
             "audio": AUDIO_EXT, "model": (".glb",), "text": (".md", ".txt", ".json")}
KIND_WORDS = {"model": "3D model"}  # what a sentence calls the kinds of file that have another name there
TAG_RE = re.compile(r"[a-z0-9-]{1,32}|shot-[a-z0-9-]+")  # the second: names.shot_mark, as long as the shot's id
TAGS_MAX = 12
ABOUT_MAX = 600  # a line of words about something: a library entry's `about`, a note
LOOK_MAX = 3000  # a cast member's and a place's `about`: all that an eye sees of them
LEARNING_MAX = 1000
BACKGROUND_MAX = 12000  # the world's and a film's background: backstory and context, the director's words
# What reads as a key, one rule in two parts. No turn is given such a file, no archive holds one.
# By its name (KEY_NAMES, an ordered list: the last pattern that fits decides, "!" says it is none): the fixed names and
# extensions of key files (KEY_FILES), and in a .txt, .json, .cfg, .ini, .yaml, .yml or .toml file, or one with no extension, a
# name with key, keys, token, secret, password or credential in it. "key" may end a longer word (falkey) but not a plain one
# (monkey), and a film's own keys (shape keys, a colour key, key frames: FILM_KEYS) are none. No other type is a key by such
# a word: a script, a picture, a sheet or a 3D file never is.
# By what it holds (holds_key): also what is named otherwise. A file the ledger names is never refused by its name, only by
# this. An archive leaves out by KEY_FILES and by this, never by a word in a name (archive_leaves).
# A Claude turn's own Read is denied by these very patterns (app_turns.py turn_settings; Claude Code reads them as a .gitignore).
KEY_TYPES = ("txt", "json", "cfg", "ini", "yaml", "yml", "toml")
PLAIN_WORDS = ("monkey", "donkey", "turkey", "hockey", "jockey", "mickey", "whiskey", "smokey", "lackey", "malarkey", "flunkey",
               "hickey", "pokey", "jokey")
FILM_KEYS = (*(f"{w}{gap}key" for w in ("shape", "color", "colour", "chroma") for gap in ("", "?")), "key?light", "key?frame", "key?pose")
OTHER_EXT = (".md", ".pdf", ".doc*", ".rtf", ".odt", ".html", ".fountain", ".fdx", ".srt", ".vtt", ".png", ".jp*g", ".webp", ".gif",
             ".bmp", ".tif*", ".exr", ".hdr", ".psd", ".svg", ".mp[34]", ".mov", ".webm", ".mkv", ".m4[av]", ".avi", ".wav", ".flac",
             ".ogg", ".aac", ".aif*", ".blend*", ".fbx", ".glb", ".gltf", ".obj")


def _key_words(ends: tuple[str, ...], plain_end: str) -> list[str]:
    key = [f"{k}{rest}" for k in ("key", "keys") for rest in ("", "[!a-z]*")]

    def none(words) -> list[str]:
        return [f"!*{w}{s}{rest}{plain_end}" for w in words for s in ("", "s") for rest in ("", "[!a-z]*")]
    return [*(f"*{k}{e}" for e in ends for k in key), *none(PLAIN_WORDS), *(f"*[!a-z]{k}{e}" for e in ends for k in key), *none(FILM_KEYS),
            *(f"*{w}{e}" for e in ends for w in ("token*", "password*", "passwd*", "credential*",
                                                 "secret", "secret[!a]*"))]  # not a secretary


KEY_FILES = ("credentials*", "passwd*", "id_rsa*", "id_dsa*", "id_ecdsa*", "id_ed25519*", *(f"!*{x}" for x in OTHER_EXT),
             "service-account*.json", "service_account*.json", "auth.json", ".env", ".env.*", "*.env", ".netrc", "_netrc", ".npmrc",
             ".pypirc", "*.pem", "*.key", "*.pfx", "*.p12", "*.ppk", "*.kdbx")
KEY_NAMES = (*_key_words(("",), ""), "!*.*", *_key_words(tuple(f".{x}" for x in KEY_TYPES), ".*"), *KEY_FILES)


def _name_rule(patterns: tuple[str, ...]):
    rows = [(not n.startswith("!"), re.compile(fnmatch.translate(n.removeprefix("!")))) for n in reversed(patterns)]

    def fits(path: str) -> bool:
        name = re.split(r"[\\/]", path)[-1].lower()
        return next((hit for hit, p in rows if p.match(name)), False)
    return fits


reads_as_secret = _name_rule(KEY_NAMES)  # by the name alone, of a path or a bare name
is_key_file = _name_rule(KEY_FILES)

KEY_TEXT_MAX = 64_000  # bytes: a larger file is no key file
KEY_REST = 40  # characters beside the one long string in a file that is little else; never more than the string itself
KEY_MARKS = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY|PuTTY-User-Key-File|(?<![A-Za-z0-9])(?:"
    r"sk-(?=[\w-]*\d)[\w-]{20,}|sk_(?:live|test)_\w{16,}|sk_[0-9a-f]{32,}|AIza[\w-]{30,}|GOCSPX-[\w-]{20,}|ya29\.[\w-]{20,}|"
    r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}|glpat-[\w-]{20,}|xox[abeprs]-[\w-]{10,}|A[KS]IA[0-9A-Z]{16}|r8_[A-Za-z0-9]{30,}|"
    r"hf_[A-Za-z0-9]{30,}|npm_[A-Za-z0-9]{30,}|pypi-[\w-]{30,}|eyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]{10,}|"
    r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}:[0-9a-f]{32})")
_LONG = re.compile(r"[A-Za-z0-9_\-+/=.:~]{20,}")
_PLAIN_PART = re.compile(r"[a-z]{0,45}(?:[A-Z][a-z]{1,20}){0,6}\d{0,6}|[A-Z]{1,20}\d{0,6}|\d{1,14}(?:[TZ]\d{0,2}|[a-z]{1,3}\d{0,4})?")


def holds_key(text: str) -> bool:
    """A text that holds a private key or a key of a known form, or is little else than one long unbroken string that is no
    name, path, address or time."""
    return bool(key_in(text))


def key_in(text: str) -> str:
    """The first of what reads as a key in a text (holds_key), "" when nothing does."""
    text = text.replace("\0", "")  # UTF-16 read as UTF-8
    if m := KEY_MARKS.search(text):
        return m[0]
    long = max((x.strip(".:~/-") for x in _LONG.findall(text)), key=len, default="")
    if len(long) < 20 or len(set(long)) < 8 or len(long) > 5000 or "://" in long or re.search(r"\.[A-Za-z][A-Za-z0-9]{1,4}$", long):
        return ""
    if sum(map(len, text.split())) - len(long) > min(KEY_REST, len(long)):
        return ""
    return long if sum(len(x) for x in re.split(r"[_\-+/=.:~]", long) if not _PLAIN_PART.fullmatch(x)) >= 12 else ""


def holds_a_key(path: Path) -> bool:
    """holds_key of a small text file; False for any other, and for one that does not read."""
    try:
        if path.stat().st_size > KEY_TEXT_MAX:
            return False
        raw = path.read_bytes()
    except OSError:
        return False
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return holds_key(raw.decode("utf-16", "replace"))
    return b"\0" not in raw and holds_key(raw.decode("utf-8", "replace"))


UserError = base.UserError


def refusal(sentence: str, hint: str | None = None) -> UserError:
    """A refusal the desk's forms show: line one a plain sentence in the director's terms (no flag, command or
    placeholder), the command hint, if any, on line two."""
    return UserError(sentence + (f"\n{hint}" if hint else ""))


class LedgerError(Exception):
    """Ledger missing or corrupt: exit 2."""


now = base.now
money = base.money


num = base.num


def posix(p) -> str:
    return str(p).replace("\\", "/")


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


IGNORED_FILES, file_sha1, facts = files_.IGNORED_FILES, files_.sha1, files_.facts


PANEL_MARK = "FILM_DESK_PANEL"  # set by the desk on its turns, to the assistant's id (core/assistants.py); the desk's own routes call fp without it
PRESS_MARK = "FILM_DESK_PRESS"  # set by the desk on what the director presses, his runs included
QUEUE_MARK = "FILM_DESK_QUEUE"  # set by the desk on a run its queue started for the director
FROM_QUEUE = "started from the queue"


def actor() -> str:
    """Who this command is for, an assistant or the director: a desk turn is its assistant's, a press on the desk the
    director's. At a terminal, a command a Claude Code session types is Claude's (it marks its shells with CLAUDECODE)."""
    if PANEL_MARK in os.environ:
        return who if assistants.is_one(who := os.environ[PANEL_MARK]) else assistants.CLAUDE
    return "claude" if "CLAUDECODE" in os.environ and PRESS_MARK not in os.environ else "director"


def writer() -> str:
    """Who a note that comes with a command is by: the assistant whose turn it is, else this PC's own, as notes a program leaves are."""
    who, own = actor(), assistants.default()
    return who if who != "director" else own.id if own else assistants.CLAUDE


# --------------------------------------------------------------------------- the cross-process lock
LEDGER_BUSY, HELD, FileLock, _retry = base.LEDGER_BUSY, base.HELD, base.FileLock, base.retry


def ledger_lock(proj: Path) -> FileLock:
    """Held by every write of a ledger, from before it is read until after it is saved (the CLI in main(), the runners
    through record_take)."""
    return FileLock(Path(proj) / (LEDGER + ".lock"))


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
        self.outside: money_.Beside | None = None  # what is paid for beside the ledger, read once per load
        self.copies: dict | None = None  # what kept_copy read of the backups, once per load
        self.makers: dict | None = None  # what the history tells of who made a property (model.told_by), once per load
        self.marks: dict[str, str] = {}  # {a beat's words: how its file stores them}, for the rows read in this command
        self.unmarked: list[dict] = []  # the scripts from before their lines were rows (said.migrate); the first save writes them
        self.made: set = set()  # (id(entry), key) of the properties this command itself says the maker of

    @property
    def cli(self) -> str:
        """The project as it should be typed in a suggested command."""
        return f'"{self.ref}"' if " " in self.ref else self.ref

    def load(self) -> "Ledger":
        if not self.path.is_file():
            raise LedgerError(f"no ledger at {posix(self.path)}; run fp init")
        try:
            self.text = _retry(lambda: self.path.read_text(encoding="utf-8"), 3.0)
            data = idents.ledger(self.text)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            raise LedgerError(f"ledger corrupt: {posix(self.path)}: {e}")
        check_shape(data, self.path)
        pass_over_rejected(data)
        self.migrated = migrate(data, self)  # read-only commands never write; the first save writes v3 and logs this
        derive_status(data)  # in memory: an older ledger's stored status followed an older ladder
        self.data = data
        self.unmarked = said_.migrate(data, lambda x: _script_bytes(self, x), lambda raw, was: as_held(self, raw, was))
        self.outside = self.copies = self.makers = None
        return self

    def kept_copy(self, save: dict, path: str) -> Path | None:
        """The copy of a file that a save (an entry of history) deleted or wrote over; None when it is not kept."""
        if self.copies is None:
            self.copies = {(r["n"], r["at"], f.get("path")): backups.home(self.dir) / "removed" / r["id"] / f["kept"]
                           for r in backups.kept(self.dir) for f in r["files"] if f.get("kept")}
        copy_ = self.copies.get((save["n"], save["date"], path))
        return copy_ if copy_ is not None and copy_.is_file() else None

    def save(self, *events: str, reverts: int | None = None, deletes: list[str] = (),
             writes: list[tuple[str, bytes]] = (), outside: "sessions.Outside | None" = None, recorded: bool = True, same_words: bool = False) -> None:
        """Write the ledger with its events. The events of one save share its number n and who made it; the first one
        holds what the save changed (changes.py), which is what fp history shows and fp revert undoes. deletes: the files
        the caller deletes once this is saved; they are copied to the backups first. writes: files of the world written
        with it, (path as the ledger has it, what it holds): one that is there is copied to the backups first too, and
        put back as it was when the ledger cannot be saved. outside: the write of the campaign file, the one file outside the
        world (sessions.Outside): the ledger is saved with the write marked as open, then the file is written, then the
        mark goes, so a write that is cut short is seen at the next look (sessions.mend). recorded: False for the
        conversion of a world (naming.convert), which keeps its own copy and is no change to undo. same_words: a text written here is
        no other text: what it was made from stays as it was noted."""
        if not base.is_held(self.dir / (LEDGER + ".lock"), mine=True):  # held by another thread of the desk is not held here
            # a read runs without the lock (main: READS), so a write that reached here unlocked is a bug in fp itself
            raise UserError(f"internal: a save of {posix(self.path)} without the ledger lock; nothing written")
        here = sys.modules[__name__] if outside else None  # a paid runner loads this file by its path: it is no module there
        ledger_was = sessions.ready(here, self, outside) if outside else None
        stamp = now()
        self.data["updated"] = stamp
        log = self.data["log"]
        log += [{"date": stamp, "event": e} for e in self.migrated]
        self.migrated = []
        derive_status(self.data)
        entries = [{"date": stamp, "event": e, "n": len(log) + 1, "by": actor()}
                   for e in (*events, *([FROM_QUEUE] if events and QUEUE_MARK in os.environ else []))]
        was = self._as_read() if self.text is not None else None
        writes = [*writes, *self._marks_put(was, {p for p, _ in writes})]
        keep_numbers(self.data, was)
        cuts.keep(self.data, was)
        if was is not None and recorded:
            rough_stills.keep(self, check_ref_free)
        cut.keep_filmed(self.data, was, lambda sc, jb: _to_film(self, sc, jb))
        if reverts is None and not same_words:
            sources.keep(self.data, was)
        if was is not None and bin_days(was) != bin_days(self.data):
            self.data["bin_since"] = stamp  # what is kept already gets the whole new time from here on (backups.goes)
        changed = changes.diff(was, self.data) if entries and was is not None and recorded else []
        if changed and reverts is None and not same_words and model.stamp(self.data, changed, model.HAND if actor() == "director" else model.AI, self.made):
            changed = changes.diff(was, self.data)  # with who made what
        if changed:
            entries[0]["changes"] = copy.deepcopy(changed)  # what was there then, never the entries as they live on
        if entries and reverts is not None:
            entries[0]["reverts"] = reverts
        log += entries
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(LEDGER + ".tmp")  # what _write writes beside the ledger
        gone = changes.removed(was, self.data) if entries and was is not None else []
        written = [(p, abs_path(self, p).resolve(), raw) for p, raw in writes]
        was_there = {f: f.read_bytes() if f.is_file() else None for _, f, _ in written}
        same = {m["path"] for m in self.unmarked}  # it only gets its marks: it reads as it did
        self.unmarked = []
        over = [p for p, f, raw in written if was_there[f] is not None and not (p in same and idents.spelled(raw, self.data) == idents.spelled(was_there[f], self.data))] + ([outside.path] if outside else [])
        kept = self._keep_removed(gone, deletes, over, entries) if (gone or deletes or over) and recorded else None
        days, emptied, done, marked = bin_days(self.data), [], [], False
        try:
            if outside:
                sessions.open_mark(here, self, outside, kept, entries[0]["n"])
            if entries and days:  # what is past its time goes with this save, which says so
                emptied = backups.take(self.dir, days, self.data.get("bin_since"), sessions.needed(self.data))
            if emptied:
                log.append({"date": stamp, "event": f"emptied after {days} {'day' if days == 1 else 'days'}: "
                            + _kept_names([r for r, *_ in emptied]), "n": entries[0]["n"], "by": entries[0]["by"]})
            text = self._stored(was)
            for _, f, raw in written:
                f.parent.mkdir(parents=True, exist_ok=True)
                if was_there[f] is None:
                    files_.new(f, raw)
                elif not files_.swap_in(f, raw, was=was_there[f]):
                    raise refusal(CHANGED_SINCE)
                done.append((f, was_there[f], raw))
            self._write(text)
            if outside:
                marked = True
                sessions.write_over(here, self, outside, ledger_was)
        except sessions.CutShort as exc:  # the ledger keeps the open mark and the copy it names
            self.text = text
            for _, _, d in emptied:
                backups.drop(d)
            raise refusal(str(exc)) from exc
        except BaseException as exc:
            if marked and not isinstance(exc, UserError):
                raise  # ended in the middle of the write: the open mark and the copy it names stay
            left, newer = self._take_back(tmp, done, emptied)
            if kept and not left and not newer:
                backups.drop(kept)  # nothing was removed
            if left or newer:
                raise refusal("This could not be saved" + (
                    f", and the words before could not be put back into {', '.join(left)}, which holds the new ones now. The disk "
                    "may be full" if left else "") + "." + (
                    f" Another program saved {', '.join(newer)} meanwhile, so that is left as it is." if newer else "")
                    + (f" The words before are kept in {backups.PLACE}/{self.dir.resolve().name}/removed/{kept.name}."
                       if kept else "")) from exc
            if outside and isinstance(exc, OSError):
                raise refusal(sessions.NOT_SAVED) from exc
            raise
        self.text = text
        if outside:
            self.data.pop(sessions.OPEN, None)
            with contextlib.suppress(OSError):  # what the file holds says it was written: the next look takes the mark away
                self._write(done_text := self._stored(was))
                self.text = done_text
        for _, _, d in emptied:
            backups.drop(d)

    def _stored(self, was: dict | None) -> str:
        """The ledger as its file has it: the names of characters and places as ids (core/idents.py)."""
        return json.dumps(idents.stored(self.data, self.text, was, kept=self.marks), indent=2, ensure_ascii=False) + "\n"

    def _write(self, text: str) -> None:
        tmp = self.path.with_name(LEDGER + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        _retry(lambda: os.replace(tmp, self.path), 10.0)  # written beside, then swapped whole

    def _take_back(self, tmp: Path, wrote: list, emptied: list) -> tuple[list[str], list[str]]:
        """After a save that failed: the files, wrote as [(which, its words before or None, what this save wrote)], are what
        the ledger on disk says again. The half-written ledger goes first: on a full disk its room is what the words before
        need. (The files that still hold the new words, those another program saved since and that are left to it)."""
        left, newer = [], []
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        backups.give_back(emptied)
        for f, raw, mine in wrote:
            try:
                if f.exists() and f.read_bytes() != mine:
                    newer.append(store_path(self, f))
                    continue
                f.unlink(missing_ok=True) if raw is None else files_.swap_in(f, raw)
            except OSError:
                if raw is not None:
                    left.append(store_path(self, f))
        return left, newer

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
                "said": [e["event"] for e in entries], **({"edit": True} if edit else {})}, archive_leaves(self, {**going, **files}))
        except OSError:
            if edit:
                raise refusal("The copy of the words this replaces could not be written, so nothing was changed. The disk "
                              "may be full, or a file may be open in another program.")
            raise refusal("The copy that is made before a removal could not be written, so nothing was removed. The disk "
                          "may be full, or a file may be open in another program.")

    def _marks_put(self, was: dict | None, taken: set) -> list[tuple[str, bytes]]:
        """The scripts from before their lines were rows get their marks with this save, which is none of its changes: [(path, bytes)] to write.
        taken: the files the save itself writes; such a one is read at the next load, unless it was read in just now."""
        todo = [m for m in self.unmarked if m["path"] not in taken]
        done = said_.put_marks(self.data, todo)
        if was is not None:
            said_.put_marks(was, done)
        if n := sum(m["now"] != m["was"] for m in done):
            self.data["log"].append({"date": self.data["updated"], "event": f"{said_.MIGRATED}{n} {'film' if n == 1 else 'films'} by their marks"})
        return [(m["path"], m["now"]) for m in done if m["now"] != m["was"]]

    def _as_read(self) -> dict:
        """The ledger as this command read it, in today's shape: a migration is not one of the save's changes."""
        data = idents.ledger(self.text, idents.names_of(self.data))  # told in the names of now: a new name is one change, in `names`
        check_shape(data, self.path)
        pass_over_rejected(data)
        migrate(data, self)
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

    if not isinstance(data, dict) or data.get("schema") not in (SCHEMA, PLAIN, *OLD_SCHEMAS):
        bad(f"schema is not {SCHEMA}")
    for key, typ in (("scenes", list), ("costs", list), ("gates", dict), ("log", list), ("bible", dict)):
        data.setdefault(key, typ())
        if not isinstance(data[key], typ):
            bad(f"'{key}' is not a {typ.__name__}")
    data["log"] = [e if isinstance(e, dict) else {"event": str(e)} for e in data["log"]]  # a line written by hand
    for key, typ in (("artifacts", dict), ("library", list), ("learnings", list), ("flags", list), ("reports", list),
                     ("films", list), ("locks", list), ("sessions", list), ("looks", list), ("styles", list)):  # v4 and v5; absent on older schemas
        if key in data and not isinstance(data[key], typ):
            bad(f"'{key}' is not a {typ.__name__}")
    for book in guises.WORD:
        if book in data["bible"]:
            held = data["bible"][book] = data["bible"][book] or {}
            if not isinstance(held, dict):
                bad(f"'{book}' is not a dict")
            if odd := next((n for n, one in held.items() if one is not None and not isinstance(one, dict)), None):
                bad(f"'{book}' entry {odd} is not a dict")
    for key in ("library", "learnings", "flags", "reports", "films", "locks", "sessions", "looks", "styles"):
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
        if "cuts" in f and not cuts.readable(f["cuts"]):
            bad(f"film {f['id']}: 'cuts' is not a list of cuts, each with an id, and pieces and sounds with theirs")
    for sc in data["scenes"]:
        if not isinstance(sc, dict) or not isinstance(sc.get("id"), str):
            bad("a scene has no id")
        if data.get("schema") in (SCHEMA, PLAIN) and sc.get("film") is not None and sc.get("film") not in film_ids:
            bad(f"scene {sc['id']} names film {sc.get('film')}, which is not one of the films")
        for key in ("shots", "jobs"):
            items = sc.setdefault(key, [])
            if not isinstance(items, list) or not all(isinstance(x, dict) and isinstance(x.get("id"), str) for x in items):
                bad(f"scene {sc['id']}: '{key}' entries need an id")
        for jb in sc["jobs"]:
            if not isinstance(jb.setdefault("takes", []), list):
                bad(f"take {jb['id']}: 'takes' is not a list")
        audio = sc.get("audio")  # of before the film's cut held them (cuts.migrate)
        if audio is not None and not (isinstance(audio, list) and all(
                isinstance(x, dict) and isinstance(x.get("id"), str) for x in audio)):
            bad(f"scene {sc['id']}: 'audio' entries need an id")
        if "cut" in sc and not cuts.readable([sc["cut"]]):
            bad(f"scene {sc['id']}: 'cut' is not a cut with an id, and pieces and sounds with theirs")
        lines = sc.get("lines")  # optional (2026-12-20, no schema bump): absent means no spoken lines
        if lines is not None and not (isinstance(lines, list) and all(
                isinstance(x, dict) and isinstance(x.get("id"), str) and isinstance(x.get("text"), str) for x in lines)):
            bad(f"scene {sc['id']}: 'lines' entries need an id and a text")


def migrate(data, L: Ledger) -> list[str]:
    """Older schemas -> PLAIN in place, one step at a time. v1 -> v2: the retired scene rung `boards` becomes
    `legacy_boards` (history, off the ladder). v2 -> v3: an empty `stills` slot per scene (the rung between plan and
    previs). v3 -> v4: project story/script slots, library, learnings, scene motion, job target/grade/waiver/refs/h3,
    take grade/target. v4 -> v5: one film f01 titled as the project holds every scene, the project's story and script
    slots and a world finish gate; its target length is the format's; an empty lock list. Every version, verdict,
    note, take and cost is kept as it was. Then what each part of the platform brings to its own shape. L: whose files the beats are
    read from. Returns the log events."""
    said_.begin(data)
    return [*_to_plain(data), *film_format.migrate(data), *cuts.migrate(data), *shelf.migrate(data), *guises.migrate(data),
            *rows_.migrate(data, lambda entry: _beats_file(L, data, entry)),
            *_plans_in(L, data)]  # each by the shape it finds, in this order


def _to_plain(data) -> list[str]:
    if data["schema"] in (SCHEMA, PLAIN):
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
    events.append(f"migrate film_production/v4 -> {PLAIN}: one film f01 \"{title}\" holding {len(data['scenes'])} "
                  f"scene(s), the story and script" + (" and the finish gate" if finish else "") + "; locks")
    data["schema"] = PLAIN
    return events


def route_target(route) -> str | None:
    """A job's target from its provider route: one of TARGETS when the route names one, else None."""
    r = str(route or "").lower()
    return OWN if r == OWN else next((t for t in ("h3", *paid.PAID) if t in r), None)


def store_path(L: Ledger, p: Path) -> str:
    """Relative to the project folder when inside it, absolute otherwise; forward slashes."""
    return files_.named(L.dir, p).stored


def abs_path(L: Ledger, stored: str) -> Path:
    return files_.place_of(L.dir, stored)


def picture_there(L: Ledger, stored: str | None) -> bool:
    """Whether a sheet or plate the ledger names is a file that is there: a path whose file is gone is no picture."""
    return isinstance(stored, str) and bool(stored) and abs_path(L, stored).is_file()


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
        return no_model(need_file(L, value))
    return need_stills(L, value) if kind in DIR_KINDS else no_model(need_artifact(L, value))


def no_model(f: Path) -> Path:
    """The file, where a picture, a video or a sound is asked for: a 3D model is none of them, and no video or picture model is sent one."""
    if f.suffix.lower() in REF_KINDS["model"]:
        raise refusal(f"{f.name} is a 3D model. It is used on the 3D Blockout page, and not as a picture, a video or a sound.")
    return f


STILLS_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]*_.+\.png|CONTACT_.+\.jpe?g|SHOTLIST\.md", re.I)


def need_stills(L: Ledger, value: str) -> Path:
    """A stills version folder, flat: the approved panels/boards `<shot id>_*.png`, an optional `CONTACT_*.jpg` and an
    optional `SHOTLIST.md`. Anything else is refused, so the version holds only its stills."""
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


def media_or_ref(L: Ledger, value: str) -> str:
    """path_or_ref for a picture, a video or a sound."""
    no_model(Path(value))
    return path_or_ref(L, value)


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
    return isinstance(obj, dict) and "cuts" in obj and "title" in obj and "shots" not in obj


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
        raise UserError(f"unknown scope {scope}: not a scene, shot or take id")
    if len(hits) > 1:
        raise UserError(f"scope {scope} is ambiguous: " + ", ".join(f"{KIND_SAID.get(c, c)} in {sc['id']}" for c, _, sc in hits))
    return hits[0]


def check_id(data, ident: str, cat: str, scene: dict | None = None) -> None:
    """New ids are unique across scenes, shots and jobs (scopes are looked up by id alone)."""
    if not ID_RE.fullmatch(ident):
        raise UserError(f"bad id '{ident}': use letters, digits, _ . or -")
    if ident == PROJECT:
        raise UserError(f"'{PROJECT}' is the project's own scope word; pick another id")
    for c, _, sc in id_owners(data, ident):
        if c != cat or (scene is not None and sc is not scene):
            raise UserError(f"id {ident} is already a {KIND_SAID.get(c, c)} in scene {sc['id']}")
    alike = next((sc["id"] for sc in data["scenes"] if cat == "scene" and sc["id"] != ident and sc["id"].casefold() == ident.casefold()), None)
    if alike and not any(sc["id"] == ident for sc in data["scenes"]):  # each has folders by its id, and Windows holds the two for one
        raise UserError(f"id {ident} is the scene {alike} in other letters; pick another id")
    gone = next((x for x in requests_store.removed(data) if ident in x["ids"]), None)
    if gone:
        kind = gone.get("kind") or "film"
        raise refusal(f"The id {ident} is of the removed {KIND_SAID.get(kind, kind)} {gone['id']}, which can be put back. Pick another id.")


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
        said = KIND_SAID.get(kind_type, kind_type)
        raise UserError(f"'{kind}' is not a {said} kind; {said} kinds: {' '.join(KINDS[kind_type])}")
    if kind_type == PROJECT and kind in FILM_KINDS:  # the project's story and script: the world's only film's
        obj, kind_type = pick_film(obj), "film"
    if kind_type == "scene" and kind == "plan":
        holder, key = obj, "plan"
    elif kind_type == "job":
        holder, key = obj, "prompt"
    else:
        holder, key = obj.setdefault("artifacts", {}), kind
    sl = holder.setdefault(key, empty_slot()) if isinstance(holder, dict) else None
    if not isinstance(sl, dict):  # edited by hand into no slot: read as empty, and left as it is
        sl = empty_slot()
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


current = base.current


def words_mark(world: Path, entry: dict) -> str:
    """What names the words of a version as they are now: the sha1 of its text as it reads (a turn can write over the file
    itself, and a name in it can become another), of anything else what it was registered with. An edit in place names the words it was made from by it."""
    f = Path(world) / str(entry.get("path") or "")
    if f.suffix.lower() in (".md", ".txt"):
        try:
            return hashlib.sha1(idents.spelled(f.read_bytes(), Path(world))).hexdigest()
        except OSError:
            pass  # not there: what was registered
    return entry.get("sha1") or hashlib.sha1(  # a folder has no sha1 of its own
        f"{entry.get('path')}|{entry.get('bytes')}|{entry.get('date')}".encode("utf-8", "replace")).hexdigest()


def chosen(sl: dict) -> tuple[dict | None, str]:
    """(the version in use, what an older ledger's rejection says about it, or ''). Everything that shows or sends a
    version asks here: a newer one that was rejected was passed over, or the one in use was rejected and none is left."""
    cur = current(sl)
    if cur is None:
        return None, ""
    newer = [x["v"] for x in sl["versions"] if isinstance(x, dict) and x.get("verdict") == "rejected"
             and vnum(x.get("v")) > vnum(cur.get("v"))]
    if newer:
        return cur, (f"{', '.join(newer)} {'is' if len(newer) == 1 else 'are'} newer and {'was' if len(newer) == 1 else 'were'} "
                     f"rejected earlier, so {cur['v']} is the one in use")
    return cur, (f"{cur['v']} is the one in use, though it was rejected earlier: no other version is left"
                 if cur.get("verdict") == "rejected" else "")


def kept_versions(data) -> list[dict]:
    """Every version the director marked "Keep this one", of every text and picture of the world."""
    return [x for _, sl in slots_of(data) if isinstance(sl, dict) and isinstance(sl.get("versions"), list)
            for x in sl["versions"] if isinstance(x, dict) and x.get("verdict") in KEEP_MARKS]


def pass_over_rejected(data) -> None:
    """An older ledger's version that was rejected under the old rule is not the one in use while another is left: the
    newest that is neither rejected nor retired stays in use (chosen says so). Rejecting one is no longer possible."""
    for _, sl in slots_of(data):
        if not isinstance(sl, dict) or not isinstance(sl.get("versions"), list):
            continue
        versions = [x for x in sl["versions"] if isinstance(x, dict)]
        cur = next((x for x in versions if x.get("v") == sl.get("current")), None)
        live = [x for x in versions if x.get("verdict") not in ("rejected", "retired") and vnum(x.get("v"))]
        if cur and cur.get("verdict") == "rejected" and live:
            sl["current"] = max(live, key=lambda x: vnum(x["v"]))["v"]


def rejected_words(L: "Ledger", film: dict | None = None) -> list[str]:
    """chosen's words for every idea, script, step and prompt of the film (or of every film): fp next and the page."""
    out = []
    for f in [film] if film else films_in_order(L.data):
        rows = [("the idea" if k == "story" else "the script", slot("film", f, k)) for k in FILM_KINDS]
        for sc in film_scenes(L.data, f):
            rows += [(f"the {RUNG_WORDS[k]} of {sc['id']}", slot("scene", sc, k)) for k in KINDS["scene"]]
            rows += [(f"the prompt of {jb['id']}", slot("job", jb, "prompt")) for jb in sc["jobs"]]
        out += [f"{what}: {said}" for what, sl in rows if (said := chosen(sl)[1])]
    return out


def in_use(sl: dict) -> bool:
    """Whether the slot has a version in use: the newest, or the one the director went back to. A step is done when
    its text or picture exists; no verdict is asked."""
    return current(sl) is not None


KEEP_MARKS = ("approved", "superseded")  # how a kept version is stored: superseded is an older ledger's earlier approval
MARK_WORDS = {"pending": "", "approved": "kept", "superseded": "kept earlier"}


def mark_of(x: dict, used: bool = False) -> str:
    """A version's mark in words: '', 'kept', 'kept earlier', 'retired', or an older ledger's 'rejected', which the one in
    use (used) is never marked with: chosen says it."""
    verdict = x.get("verdict") or ""
    if used and verdict == "rejected":
        return ""
    return MARK_WORDS.get(verdict, verdict) if isinstance(verdict, str) else ""


def version_note(x: dict) -> str:
    """A version's note, without the words an older ledger added about working ahead of the order."""
    return re.sub(r"(?:^|; )ahead of: .*$", "", str(x.get("note") or ""))


def version_words(cur: dict) -> str:
    """'v2', 'v2 kept': the version in use and its mark."""
    return f"{cur.get('v')} {mark_of(cur, True)}".strip()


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
    def held(x: dict):  # an entry edited by hand into no dict holds none
        return x["artifacts"].items() if isinstance(x.get("artifacts"), dict) else ()

    for kind, sl in held(data):
        yield kind, sl
    for f in data.get("films") or []:
        for kind, sl in held(f):
            yield f"{FILM_SCOPE}{f['id']}/{kind}", sl
    for sc in data["scenes"]:
        if sc.get("plan"):
            yield f"{sc['id']}/plan", sc["plan"]
        for x in (sc, *sc["shots"]):
            for kind, sl in held(x):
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
                 for seq in ("audio_seq", "lines_seq", "beats_seq")]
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
        for seq in ("audio_seq", "lines_seq", "beats_seq"):
            if kept.get(f"{sc['id']}/{seq}", 0) > (sc.get(seq) or 0):
                sc[seq] = kept[f"{sc['id']}/{seq}"]


def new_version(L: Ledger, sl: dict, f: Path, note=None, parent=None, v=None, date=None, raw: bytes | None = None) -> dict:
    """Register a file as the next version (or an explicit one); the highest version is the one in use. Its verdict
    `pending` means no mark: nobody waits on it. raw: what the file will hold, when the save itself writes it."""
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


LOOKED_UP_MAX = 6  # questions one version keeps


def looked_up(a, entry: dict) -> None:
    """What was looked up online for this text and where (--looked-up, a file of desk/lookup.py): each question with the pages it was
    answered from, and not the answers, which stand in the conversation. A version edited in place keeps those it had."""
    if getattr(a, "looked_up", None) is None:
        return
    try:
        rows = json.loads(Path(a.looked_up).read_text(encoding="utf-8"))
        new = [{"question": str(x["question"])[:300], "by": str(x["by"])[:40], "sources": [{"title": str(s["title"])[:160], "url": s["url"]} for s in x["sources"]
                if re.fullmatch(r"https?://[^\s<>\"']{1,500}", s["url"])]} for x in rows if "why" not in x]
    except (OSError, ValueError, KeyError, TypeError):
        raise refusal("What was looked up could not be read.")
    had = entry.get("looked_up") or []
    if rows := [*had, *(x for x in new if x not in had)][-LOOKED_UP_MAX:]:
        entry["looked_up"] = rows


def add_note(target: dict, text: str, t=None, by: str = "director", date: str | None = None, **more) -> None:
    note = {**more, **({"t": num(t)} if t is not None else {})}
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
        raise UserError(f"bad version number '{n}'")
    if t := cut.take_of(job, int(n)):
        return t
    raise UserError(f"take {job['id']} has no version {n}")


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
    """draft | final: a label, what the job's takes are meant for. No check, refusal or price reads it. A job with no grade predates v4 (migrated as final)."""
    return jb.get("grade") or "final"


short_id, holds, replacing = cut.short_id, cut.holds, cut.replacing


def replaces_words(shots: list[str]) -> str:
    return f"replaces {', '.join(shots)} once a version of it is final"


def _to_film(L: Ledger, sc: dict, jb: dict) -> cut.Filmed:
    """cut.to_film, from the ledger's shots."""
    return cut.to_film(sc, jb, sc["shots"])


def shots_in(L: Ledger, sc: dict, jb: dict, take: dict) -> cut.Filmed:
    """The shots a take's file holds: as kept with it, else as its job's shots stand."""
    return cut.filmed(take) or _to_film(L, sc, jb)


def filmed_now(L: Ledger, sc: dict, jb: dict) -> list[dict]:
    return _to_film(L, sc, jb).stored()


def shots_made(L: Ledger, job: dict) -> list[dict]:
    """What a take of the job made now keeps of its shots (made_with's shots): their order and lengths."""
    sc, _ = cut.job_of(L.data, job["id"])
    known = _to_film(L, sc, job)
    ids = known.starts(sc)
    return known.stored() + [{"id": s, "length_s": None} for s in job.get("shots") or [] if short_id(sc, s) not in ids]


lay_shots, ladder_jobs, standing_jobs = cut.lay, cut.stands_on, cut.standing


def shots_without_job(data, sc: dict) -> list[str]:
    return [sh["id"] for sh in sc["shots"] if cut.shot_job(data, sc, sh["id"]) is None] if ladder_jobs(data, sc) else []


def has_words(job: dict) -> bool:
    """Whether the job has what a take is made from: its prompt, or none needed because the take is the director's own video."""
    return job.get("target") == OWN or in_use(slot("job", job, "prompt"))


def pictured(data, sc: dict) -> bool:
    """Whether the scene is past its pictures with no set of them registered: everyone and every place its shots show has
    one in the world, or each of its runs has a take already."""
    jobs = ladder_jobs(data, sc)
    kind = {book: k for k, (book, *_) in guises.KINDS.items()}
    shown = [guises.file(data, (data["bible"].get(book) or {}).get(n), guises.worn(data, sc, kind[book], n)) for sh in sc["shots"] for book, names in (
        ("cast", sh.get("cast") or []), ("locations", [x for x in [guises.place_of(sc, sh)] if x]), ("props", guises.props_of(sh))) for n in names]
    return bool(shown) and all(shown) or bool(jobs) and all(jb["takes"] for jb in jobs)


def rung_met(data, sc: dict, rung: str) -> bool:
    """Whether a rung of the scene is done."""
    jobs = ladder_jobs(data, sc)
    if rung in KINDS["scene"]:
        return in_use(slot("scene", sc, rung)) or rung == "refs" and pictured(data, sc)
    if rung == "prompt":
        return bool(jobs) and not shots_without_job(data, sc) and all(has_words(jb) for jb in jobs)
    if rung == "draft":
        return bool(jobs) and all(jb["takes"] for jb in jobs)
    if rung == "final":
        return bool(jobs) and all(cut.picked_take(data, sc, jb) for jb in jobs)
    raise ValueError(rung)


def derive_status(data) -> None:
    for sc in data["scenes"]:
        try:
            for sh in sc["shots"]:
                sh["status"] = next((k for k in ("paint", "board") if in_use(slot("shot", sh, k))), "new")
            run = []  # the unbroken run of met rungs from beats, never the furthest rung touched
            for rung in ladder(sc):
                if not rung_met(data, sc, rung):
                    break
                run.append(rung)
            sc["status"] = run[-1] if run else "setup"
        except (AttributeError, KeyError, TypeError):
            continue  # an entry of it does not read: the ledger still loads, with the status it was saved with


def step(rung: str) -> str:
    """The director's name for a rung: 'step 3/6 storyboard'."""
    return f"step {STEPS[rung]}"


def step_key(text: str) -> str:
    """'step 3/6 storyboard' -> 'storyboard'."""
    return text.rsplit(" ", 1)[-1]


def scene_step(L: Ledger, sc: dict, live: dict | None = None) -> str:
    """The step the scene is on: that of its first need (step 6/6 cut once it has none)."""
    return step(next((n.rung for n in standing.Things(sys.modules[__name__], L, live).needs_of(sc) if not n.passed), "finish"))


RUNG_WORDS = {"beats": "beats list", "plan": "plan", "stills": "stills", "previs": "pre-vis", "blockout": "blockout",
              "refs": "reference pictures"}


def job_gaps(L: Ledger, sc: dict, job: dict) -> dict:
    """What stands between a job and its brief (model.Job.gaps)."""
    return model.World(sys.modules[__name__], L).job(job["id"]).gaps()


def carry_of(sc: dict, job: dict) -> str | None:
    """The version a take continues from, "<job>/<n>"; None: it continues from nothing. Whether that version is there is not asked."""
    h3 = job.get("h3") or {}
    held = (h3.get("continuity") or motion(sc)["mode"]) == "context"
    return h3.get("context_from") if held and job.get("target") == "h3" else None


def carry_in_use(L: Ledger, sc: dict, job: dict, t: dict) -> tuple[dict, dict, str | None]:
    """(job, version, shot) in use where this version ends: the one of the last shot it films. A take with no place in the film stands for
    itself, with no shot."""
    held = {x for x, _ in cut.filmed(t).short(sc)} or {cut.short_id(sc, x) for x in job.get("shots") or []}
    last = next((s["id"] for s in reversed(names_.in_order(sc)) if cut.short_id(sc, s["id"]) in held), None)
    if last and not job.get("rehearses") and (on := cut.in_use(L.data, sc, last)):
        return (*on, last)
    return job, next(reversed(cut.videos(job)), t), None


def carry_choices(L: Ledger, scenes: list[dict], sc: dict, job: dict) -> list[dict]:
    """The versions of these scenes that a take can continue from: [{take, before}], the version in use of the shot just before the take's
    first, in its scene, at the top (before), then the others as they come. None of an archived take, nor of the take itself."""
    rows = [f"{jb['id']}/{t['n']}" for s in scenes for jb in s["jobs"] if jb is not job and not jb.get("archived")
            for t in reversed(cut.videos(jb)) if t.get("path")]
    order = [cut.short_id(sc, s["id"]) for s in names_.in_order(sc)]
    first = min((order.index(x) for x in (cut.short_id(sc, s) for s in job.get("shots") or []) if x in order), default=0)
    on = cut.in_use(L.data, sc, order[first - 1]) if first else None
    top = f"{on[0]['id']}/{on[1]['n']}" if on else None
    return [{"take": x, "before": x == top} for x in sorted(rows, key=lambda x: x != top)]


def carry_news(L: Ledger, sc: dict, job: dict) -> list[str]:
    """Why the version a take continues from is not what it was, as sentences: another one is in use now, or its file changed or is gone."""
    ref = carry_of(sc, job)
    if not ref:
        return []
    jid, _, n = ref.partition("/")
    theirs, src = cut.job_of(L.data, jid)
    t = cut.take_ref(L.data, ref)
    said = f"version {n} of {jid}"
    if t is None:
        return [f"it continues from {said}, which is not there any more"]
    out, (used, now_, shot) = [], carry_in_use(L, theirs, src, t)
    if now_ is not t and used.get("id") != job.get("id"):  # a take that also films that shot is no other version of it
        out.append(f"it continues from {said}; version {now_['n']} of {used['id']} is the one in use" + (f" for {shot}" if shot else ""))
    sha, _, there = _sha_now(abs_path(L, t["path"])) if t.get("path") else (None, None, False)
    if not there:
        out.append(f"it continues from {said}, whose file is gone")
    elif t.get("sha1") and sha != t["sha1"]:
        out.append(f"it continues from {said}, whose file changed since it was made")
    return out


def missing_before(L: Ledger, sc: dict, job: dict) -> list[str]:
    """What is missing or older than what is in use when this job runs, as sentences: listed beside the button, never a
    reason to refuse. What the scene simply does not have is one line, the last."""
    out, without = [], []
    for r in ladder(sc):
        if LADDER.index(r) >= LADDER.index("prompt"):
            break
        cur, said = chosen(slot("scene", sc, r))
        if said:
            out.append(f"the {RUNG_WORDS[r]} of the scene {sc.get('name') or sc['id']}: {said}")
        if not cur and not (r == "refs" and job.get("refs")):  # the job's own pictures are pictures too
            without.append(RUNG_WORDS[r])
    if said := chosen(slot("job", job, "prompt"))[1]:
        out.append(f"this take's prompt: {said}")
    out += carry_news(L, sc, job)
    out += job_gaps(L, sc, job)["lines"]
    if not job.get("shots"):
        out.append("this take names no shots, so its video has no place in the cut")
    clip, bo = job.get("clip"), current(slot("scene", sc, "blockout"))
    if track(sc) == "direct":
        clip = bo = None
    elif not clip:
        without.append("guide clip")
    if bo and clip and clip.get("blockout") != bo["v"]:
        out.append(f"the guide clip was cut from blockout {clip.get('blockout')}; {bo['v']} is the one in use")
    if other := model.other_guide(job):
        out.append(other)
    if without:
        out.append(f"the scene {sc.get('name') or sc['id']} has no {names_.listed(without, 'or')} yet: a video is generated without them too")
    return out


def open_items(L: Ledger, sc: dict):
    """The take of each job that waits for the director: (rung, what, command). Nothing else waits on them in the ledger."""
    p = L.cli
    for jb in sc["jobs"]:
        for t in cut.to_pick(L.data, sc, jb):
            yield ("take", f"{jb['id']} take {t['n']}",
                   f'fp take {p} {jb["id"]} {t["n"]} approve|reject [--note "..."] [--t SEC]')


def next_step(L: Ledger, film: dict | None = None, picks: bool = True, live: dict | None = None) -> str:
    """next_work as a line: 'NEXT: step N/6 <the step> | <scene> <rung>: <what to do>'."""
    rung, what = next_work(L, film, picks, live)
    return f"NEXT: {step(rung)} | {what}" if rung else f"NEXT: {what}"


def film_step(L: Ledger, film: dict, live: dict | None = None) -> str:
    """The film's step: the step of its next work, so the film line and the next line cannot differ (cut once the film
    is done)."""
    return step(next_work(L, film, live=live)[0] or "finish")


def next_work(L: Ledger, film: dict | None = None, picks: bool = True, live: dict | None = None) -> tuple[str | None, str]:
    """(rung, '<scene> <rung>: <what to do>') for the world (film None: films in order, what waits for the director first
    everywhere; picks False: what comes next beside it) or one film: standing.Things.needs, with how each is done from the command
    line. The rung is None once everything is done. live: standing.Things."""
    all_ = standing.Things(sys.modules[__name__], L, live)
    films = [film] if film else films_in_order(L.data)
    strays = [] if film else orphan_scenes(L.data)
    if not films and not strays:
        return "story", f"(no film): fp film {L.cli} add --title T"
    needs = [n for f in films for n in all_.needs(f)] + [n for sc in strays for n in all_.needs_of(sc)]
    asks = [n for n in needs if n.act in ("watch", "look", "fetch")]
    for n in (asks if picks else []) + [n for n in needs if n not in asks and not n.passed]:
        return n.rung, how_to(L, n)
    if coming := all_.coming([sc for f in films for sc in film_scenes(L.data, f)] + strays):
        return "draft", f"{', '.join(coming)} is being made: nothing to do until it is here"
    return None, "done: every scene has its versions in the cut and the film is finished"


def how_to(L: Ledger, need: standing.Need) -> str:
    """How a need is met from the command line."""
    p, data, rung = L.cli, L.data, need.rung
    kind, _, ident = need.key.partition(":")
    film = next((f for f in data.get("films") or [] if f["id"] == need.film), None)
    flag = film_flag(data, film) if film else ""
    if rung in FILM_KINDS:
        scope, what = film_scope(data, film), {"story": "the story in prose", "script": "the script, scene by scene"}[rung]
        return f"{scope} {rung}: write {what} (markdown), then fp art {p} {scope} {rung} add {words_hint(rung + '.md')}"
    if rung == "finish":
        where = "(all scenes)" if not flag else f"(film {film['id']}, all scenes)"
        return (f"{where} finish: every shot is in the cut; when the film is done the director presses \"This film is finished\" on Cut "
                f"(fp gate {p} finish pass{flag})")
    if kind == "film":
        return (f'(no scenes) beats: add the first scene: fp scene {p} add s01 --name "..."{flag} then '
                f"/cinematic-director stage 1 and fp art {p} s01 beats add {words_hint('beats.md')}")
    sid = need.scene
    sc = find_scene(data, sid)
    say = lambda rest: f"{sid} {rung}{rest}"  # noqa: E731
    if need.act == "watch":
        jid, _, n = ident.rpartition("/")
        return say(f": the director picks version {n} of {jid} -> "
                   + next(cmd for _, what, cmd in open_items(L, sc) if what == f"{jid} take {n}"))
    if need.act in ("look", "fetch"):
        return say(f": {ident} {standing.ASKS[next((k for k, (act, w) in standing.ASKS.items() if need.words.endswith(w)), 'failed')][1]}"
                   f"{'. ' + need.why if need.why else ''}")
    if rung == "beats":
        return say(f": /cinematic-director stage 1 (purpose card + beats), beats_check.py --beats-only, "
                   f"then fp art {p} {sid} beats add {words_hint('beats.md')}")
    if rung == "plan":
        if kind == "beat":
            return say(f": beat {ident.rpartition('/')[2]} is in no shot: fp shot {p} {sid} add ... --beats N, or fp shot {p} {sid} set <shot> --beats N,M")
        return say(f": /cinematic-director stage 2 (shot table, floor plan, runtime, Track), "
                   f"beats_check.py, then fp plan {p} {sid} add {words_hint('plan.md')}")
    if rung == "stills":
        return say(f": shot stills and the location look rendered with Krea 2 from the plan "
                   f"(render_recipes.py --out stills/{sid}/vNNN), one note at a time with the director, "
                   f"then fp art {p} {sid} stills add stills/{sid}/vNNN")
    if rung == "previs":
        return say(f" (track full): /blender-previs from the stills then fp art {p} {sid} "
                   f"previs add <previs/{sid}/vNNN>; the director judges the contact sheet and animatic, notes with --t")
    if rung == "blockout":
        return say(f" (track {track(sc)}): /blender-blockout then fp art {p} {sid} blockout add "
                   f"<blockout/{sid}/guide_vNNN.mp4>; the director watches the labelled copy with the hand-off sheet")
    if rung == "refs":
        return say(f": a picture of {ident} (a location plate: pipelines/film/05-location-sheets/plate-workflow.md): fp {kind} {p} set \"{ident}\" "
                   f"--{OWNED[kind][1]} <file>, or a set for the scene: fp art {p} {sid} refs add <refs folder>")
    if rung == "prompt" and need.act == "add":
        bare = shots_without_job(L.data, sc)
        cover = f" for {', '.join(bare)}" if bare else ""
        cur = current(slot("scene", sc, "blockout"))
        if cur is None:
            return say(f" (track {track(sc)}): fp job {p} {sid} add <jid> --shots ... --duration S "
                       f"--target {'|'.join(TARGETS)}{cover}, then the target's prompt skill and "
                       f"fp art {p} <jid> prompt add {words_hint('prompt.txt')}")
        return say(f": slice blockout {cur['v']} (slice_jobs.py, 10-15 s clips; --out jobs/<jid> for "
                   f"one clip, jobs/_slices_{sid}_vNNN for several, each then its own jobs/<jid>/) "
                   f"then fp job {p} {sid} add <jid> --clip <clip.mp4> --shots ... --route ... --duration S{cover}")
    target = next(jb for jb in sc["jobs"] if jb["id"] == ident).get("target")
    if rung == "prompt":
        m = paid.PAID.get(target)
        if m and m.timed:
            return say(f": /{m.skill} from fp brief {p} {ident}, then fp art {p} {ident} prompt add {words_hint('prompt.txt')}")
        return say(f": /seedance-prompt-writing from the hand-off sheet, prompt_lint.py, then "
                   f"fp art {p} {ident} prompt add {words_hint('prompt.txt')}")
    if rung == "draft":
        if target == OWN:
            return say(f": {ident} takes the director's own video, which they add to it on the desk's Takes page")
        return say(f": dry-run {ident} for the price line, run it on the user's go-word; the runner "
                   f"registers the version (by hand: fp take {p} {ident} add <take.mp4> --usd X --request-id ID)")
    if need.why:
        return say(f": {ident} needs a new version ({need.why.rstrip('.')}): run it again on the user's go-word (the runner registers the version)")
    return say(f": no version of {ident} is in the cut; apply the fix-ladder rung from the last "
               f"rejection, then run it again on the user's go-word (the runner registers the version)")


# --------------------------------------------------------------------------- status text
def over_by(spent: float, limit: float | None) -> float | None:
    """Dollars past a budget or a cap, or None: within it, on it, or none set. The one comparison behind every "over" that
    is shown: both sides to the cent first, so a sum of floats never puts a film a hair past its budget."""
    past = 0 if limit is None else round(round(spent, 2) - round(limit, 2), 2)
    return past if past > 0 else None


def off_ledger(L: "Ledger") -> list[dict]:
    """What is paid for and the ledger does not hold (money.outside)."""
    if L.outside is None:
        L.outside = money_.read(L.data, L.dir)
    return money_.outside(L.data, L.outside)


def world_spend(L: "Ledger") -> dict:
    """The world's money to the cent: {takes, costs, outside (off_ledger), total, unpriced}."""
    return money_.of_world(L.data, off_ledger(L))


def spend_parts(s: dict) -> str:
    return (f"versions {money(s['takes'])} + other costs {money(s['costs'])}"
            + (f" + versions not in the ledger {money(s['outside'])}" if s["outside"] else ""))


def format_line(data) -> str:
    r = data.get("route") or {}
    return (f"a new film starts with {film_format.words(film_format.of(data, None))} | route video {r.get('video')} via {r.get('platform')}, "
            f"stills {r.get('stills')}, previs {r.get('previs')}")


def vcell(sl: dict) -> str:
    c = current(sl)
    return version_words(c) if c else "-"


def vnext(sl: dict) -> str:
    """The next version's number where the list alone would mislead, since a removed number is not given again."""
    return f" (next is v{next_vnum(sl)})" if next_vnum(sl) != next_vnum({"versions": sl["versions"]}) else ""


def vline(sl: dict) -> str:
    return vcell(sl) + vnext(sl)


def take_summary(data, sc: dict, jb: dict) -> str:
    return ", ".join(f"#{t['n']} {cut.verdict(data, sc, jb, t)} {money(t.get('usd'))}" for t in jb["takes"])


def slot_counts(sl: dict) -> str:
    n = Counter(x.get("verdict") for x in sl["versions"])
    rest = [f"{MARK_WORDS.get(k, k)} {n[k]}" for k in ("approved", "superseded", "rejected", "retired") if n[k]]
    return f"current {vcell(sl):<12} versions {len(sl['versions'])}" + (f": {', '.join(rest)}" if rest else "")


def clip_cell(sc: dict, jb: dict) -> str:
    c, bo = jb.get("clip"), current(slot("scene", sc, "blockout"))
    if not c:
        return "no blockout clip"
    return (f"clip {Path(c['path']).name} (blockout {c.get('blockout')}"
            + (f"; {bo['v']} is in use)" if bo and bo["v"] != c.get("blockout") else ")"))


def project_line(data) -> str:
    """'project: story v1 kept | script - | song - | library 3 | learnings 1 open, 2 kept, 0 dropped'; the story
    and script are the only film's (with several films each film's line carries its own)."""
    n = Counter(x.get("state") for x in data.get("learnings") or [])
    films = data.get("films") or []
    own = (f"story {vline(slot('film', films[0], 'story'))} | script {vline(slot('film', films[0], 'script'))} | "
           if len(films) == 1 else "")
    return (f"project: {own}song {vline(slot(PROJECT, data, 'song'))} | "
            f"library {len(data.get('library') or [])} | learnings {n['open']} open, {n['kept']} kept, "
            f"{n['dropped']} dropped")


def song_against_plan(song_s, planned_s) -> str:
    """' (7.2 s longer than the plan)' where a film's finished song and its planned shots differ by a second or more."""
    if not song_s or not planned_s or abs(d := float(song_s) - float(planned_s)) < 1:
        return ""
    return f" ({num(round(abs(d), 1))} s {'longer' if d > 0 else 'shorter'} than the plan)"


def film_line(L: Ledger, film: dict) -> str:
    """'film f01 "Title"  [step 3/6 storyboard | 2 scene(s), 12 s planned of 36 s | story v1 | script - |
    finish -]'."""
    f = film_facts(L, film["id"])
    target = f" of {num(f['target_length_s'])} s" if f["target_length_s"] else ""
    return (f"film {film['id']} \"{film.get('title')}\"  [{f['step']} | {len(f['scenes'])} scene(s), "
            f"{num(round(f['planned_s'], 3))} s planned{target} | story {vline(slot('film', film, 'story'))} | "
            f"script {vline(slot('film', film, 'script'))} | finish {(cuts.finished(film) or {}).get('state') or '-'}"
            f" | spend {money(f['spend']['total'])}"
            + (f" of {money(f['budget_usd'])} budget" if f["budget_usd"] is not None else "")
            + (f" | finished song \"{song['label']}\"" + (f", {num(song['seconds'])} s" if song.get("seconds") else "")
               + song_against_plan(song.get("seconds"), f["planned_s"]) if (song := film_format.song_file(film)) else "")
            + f" | format {film_format.words(film_format.of(L.data, film), 'target_length_s')}"
            + f" | waiting {f['waiting']}]")


def status_lines(L: Ledger, with_next: bool = True, film: dict | None = None) -> list[str]:
    """The world's status grouped by film (film None), or one film's."""
    data = L.data
    spent = world_spend(L)
    unpriced, unread = spent["unpriced"], money_.unread(off_ledger(L))
    out = [f"{data.get('title')} [{data.get('project')}]  updated {data.get('updated')}",
           format_line(data),
           f"spend {money(spent['total'])} to date = {spend_parts(spent)} "
           f"(a version's usd is spend; cost entries are extra items, summed once)"
           + (f"; {unpriced} version(s) unpriced" if unpriced else "")
           + (f"; not known, because it cannot be read: {', '.join(unread)}" if unread else "")]
    bible = data["bible"]
    out.append(f"bible: cast {', '.join(bible.get('cast') or {}) or '-'} | "
               f"locations {', '.join(bible.get('locations') or {}) or '-'}")
    states = asset_counts(data)
    out.append("assets: " + " | ".join(f"{what} " + (", ".join(f"{n[s]} {s}" for s in ASSET_STATES if n[s]) or "0")
                                       for what, n in states.items()))
    out.append(project_line(data))
    gates = [f"{k} {g.get('state')}" for k, g in data["gates"].items()]
    gates += [f"finish{'' if len(data.get('films') or []) == 1 else ' ' + f['id']} {done.get('state')}"
              for f in films_in_order(data) if (done := cuts.finished(f))]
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
        out.append(f"{sc['id']} {sc.get('name', '')}  [{scene_step(L, sc)} | status {sc.get('status', 'setup')} | "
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
                         f"kept {sum(1 for s in sls if (current(s) or {}).get('verdict') == 'approved')}")
        out.append(f"  shots    {len(shots)}: " + " | ".join(parts) if shots else "  shots    0")
        sound = Counter(x.get("kind") for x in cuts.sounds(data, sc))
        if sound:
            out.append("  audio: " + ", ".join(f"{sound[k]} {k}" for k in AUDIO_KINDS if sound[k]))
        mo = motion(sc)
        out.append(f"  motion   {mo['mode']}" + (f": {mo['note']}" if mo["note"] else ""))
        n_lines, n_cur = line_counts(data, sc)
        if n_lines:
            out.append(f"  lines    {n_lines} ({n_cur} with a current sound)")
        live = {jb["id"] for jb in ladder_jobs(data, sc)}
        for jb in sc["jobs"]:
            out.append(f"  take {jb['id']} [{','.join(jb.get('shots', []))}] {job_grade(jb)} "
                       f"{jb.get('target') or '-'} {jb.get('route')} {num(jb.get('duration_s') or 0)} s  "
                       + ("" if track(sc) == "direct" else clip_cell(sc, jb) + "  ")
                       + f"refs {len(jb['refs']) if isinstance(jb.get('refs'), list) else 0}  prompt {vcell(slot('job', jb, 'prompt'))}  "
                       f"versions {len(jb['takes'])}" + (f": {take_summary(data, sc, jb)}" if jb["takes"] else "")
                       + ("  [archived]" if jb.get("archived") else "" if jb["id"] in live else f"  ({replaces_words(open_)})" if (open_ := replacing(data, sc, jb))
                          else f"  (a rehearsal of {jb['rehearses']})" if jb.get("rehearses")
                          else "  (its shots are carried by another take)" if jb.get("shots")
                          else "  (names no shots)"))
        for jb in sc["jobs"]:
            out += [f"  notice: {x}" for x in same_failure_notices_job(jb)]
        if not sc["jobs"]:
            out.append("  takes    -")
    return out


# --------------------------------------------------------------------------- films, assets, locks, readiness (v5)
def film_facts(L: Ledger, fid: str) -> dict:
    """What a film adds up to: its scenes in order, planned seconds (the sum of scene_planned_s), spend (takes of its
    jobs + costs naming its jobs + its jobs' takes the ledger does not hold), over (dollars past its budget), takes waiting on the director, its step."""
    data = L.data
    film = find_film(data, fid)
    scenes = film_scenes(data, film)
    out = [jb for x in data.get("removed") or [] if x.get("film") == fid for jb in x["jobs"]]  # what it cost stays the film's
    jids = {jb["id"] for sc in scenes for jb in sc["jobs"]} | {jb["id"] for jb in out}
    takes = [t for jb in (*(jb for sc in scenes for jb in sc["jobs"]), *out) for t in jb["takes"]]
    spent = money_.add_up(takes, [c for c in data["costs"] if c.get("job") in jids],
                          [r for r in off_ledger(L) if r["film"] == film["id"]])
    waiting = sum(1 for sc in scenes for _ in open_items(L, sc))
    st = film_step(L, film)
    return {"id": film["id"], "title": film.get("title"), "about": film.get("about") or "", "order": film.get("order"),
            "background_characters": len(background_of(film)), "forked_from": forks.parent(data, film),
            "target_length_s": film_target(data, film), "format": film_format.of(data, film), "budget_usd": film.get("budget_usd"),
            "over": over_by(spent["total"], film.get("budget_usd")), "scenes": [sc["id"] for sc in scenes],
            "review_arrivals": reviews_arrivals(L, film),
            "planned_s": num(round(sum(scene_planned_s(L, sc) or 0 for sc in scenes), 3)),
            "spend": spent, "removed": {"takes": (n := sum(len(jb["takes"]) for jb in out)),
                                        "usd": round(money_.paid([t for jb in out for t in jb["takes"]])[0], 2)} if out else None,
            "waiting": waiting, "step": st, "step_key": step_key(st), "finish": cuts.finished(film)}


def reviews_arrivals(L: Ledger, film: dict) -> str | None:
    """Since when what the director adds to the film goes to Gemini by itself, or None: the switch is off."""
    return film[arrivals.FIELD].get("on_since") if arrivals.since(L.data, film, L.dir) is not None else None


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
    only the take log holds), cap_spent (what its cap counts), costs: [its cost entries]}. removed: the films that were removed
    and had takes, {id, title, date, takes, usd, unpriced}. total is the films' totals + loose + removed + other + outside."""
    data = L.data
    whole, off = world_spend(L), off_ledger(L)

    def jobs(scenes: list[dict]) -> list[dict]:
        return [{"id": jb["id"], "scene": sc["id"], "takes": len(jb["takes"]),
                 "unpriced": (own := money_.paid(jb["takes"]))[1], "usd": round(own[0], 2),
                 "logged_usd": round(sum(r["usd"] or 0 for r in off if r["job"] == jb["id"] and r["state"] == "log"), 2),
                 "cap_spent": money_.cap_total(money_.against_cap(data, L.outside, jb["id"])),
                 "costs": [c for c in data["costs"] if c.get("job") == jb["id"]]}
                for sc in scenes for jb in sc["jobs"]]

    films = [{**{k: f[k] for k in ("id", "title", "budget_usd", "over", "spend", "removed")},
              "jobs": jobs(film_scenes(data, find_film(data, f["id"]))), "outside": [r for r in off if r["film"] == f["id"]]}
             for f in (film_facts(L, x["id"]) for x in films_in_order(data))]
    loose = jobs(orphan_scenes(data))
    named = {jb["id"] for group in (*(f["jobs"] for f in films), loose) for jb in group} | {
        jb["id"] for x in data.get("removed") or [] if x.get("film") in {f["id"] for f in films} for jb in x["jobs"]}
    known = {f["id"] for f in films}
    return {"total": whole["total"], "takes": whole["takes"], "costs": whole["costs"], "outside_usd": whole["outside"],
            "unpriced": whole["unpriced"], "films": films, "loose": loose, "removed": removed_spend(data),
            "outside": [r for r in off if r["film"] not in known], "other": [c for c in data["costs"] if c.get("job") not in named]}


def removed_spend(data) -> list[dict]:
    """What was removed and had takes, with what those cost: it stays in the world's spend. What was in a film that is still
    there is in that film's spend instead (film_facts)."""
    out, films = [], {f["id"] for f in data.get("films") or []}
    for f in requests_store.removed(data):
        if f.get("film") in films:
            continue
        takes = [t for jb in f["jobs"] for t in jb["takes"]]
        if takes:
            usd, unpriced = money_.paid(takes)
            out.append({**{k: f.get(k) for k in ("id", "title", "date")}, **({"kind": f["kind"]} if f.get("kind") else {}), "takes": len(takes), "usd": round(usd, 2),
                        "unpriced": unpriced})
    return out


def film_target(data, film: dict) -> float | None:
    """The film's target length; None when it has none."""
    return film_format.of(data, film)["target_length_s"]


def state_of(entry: dict | None) -> str | None:
    """An asset's state (absent reads as draft); None when there is no entry."""
    return None if entry is None else (entry.get("state") or "draft")


def asset_counts(data) -> dict:
    """{"cast"|"places"|"props"|"locks"|"library": Counter of states}."""
    bible = data["bible"]
    return {what: Counter(state_of(x) for x in items) for what, items in (
        ("cast", (bible.get("cast") or {}).values()), ("places", (bible.get("locations") or {}).values()),
        ("props", (bible.get("props") or {}).values()),
        ("locks", data.get("locks") or []), ("library", library_of(data)))}


def same_failures(job: dict) -> list[str]:
    """The symptoms two or more rejected takes of the job share since its most recent approved take (an approval,
    later superseded or not, clears the count), in table order."""
    n = Counter(k for t in cut.since_picked(job) if t.get("verdict") == "rejected"
                for k in dict.fromkeys(t.get("symptoms") or []))
    return [k for k in SYMPTOMS if n[k] >= 2]


def same_failure_notices_job(job: dict) -> list[str]:
    return [f"Same failure twice on {job['id']} ({SYMPTOMS[k]['label']}): change one thing before another version, or "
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
            list(dict.fromkeys(x for sh in shots if (x := guises.place_of(sc, sh)))))


def job_props(data, job: dict) -> list[str]:
    """The props of the job's shots, each once."""
    return list(dict.fromkeys(n for sh in job_scene(data, job)["shots"] if sh["id"] in (job.get("shots") or []) for n in guises.props_of(sh)))


def in_world(L: Ledger, stored: str) -> bool:
    return files_.inside(L.dir, stored)


def outside_prompt(L: Ledger, job: dict) -> str | None:
    """Why the job's current prompt is not read, shown or sent: a world that came as an archive can name any file of this
    PC. None: it lies in the world, or there is none."""
    cur = current(slot("job", job, "prompt"))
    return None if cur is None or in_world(L, cur["path"]) else \
        f"The prompt of {job['id']} lies outside this world. Write a new version."


def prompt_text(L: Ledger, job: dict) -> tuple[str | None, str | None]:
    """(the job's current prompt text, its version); (None, v or None) when there is none or it cannot be read."""
    cur = current(slot("job", job, "prompt"))
    if cur is None:
        return None, None
    try:
        return files_.text(files_.named(L.dir, cur["path"]), "replace", L.data), cur["v"]
    except (OSError, files_.Outside):
        return None, cur["v"]


def lock_goes(data, k: dict, job: dict) -> bool:
    """Whether fixed words belong in a job's prompt: those of its shots' cast, places and props, and the world's own of the lens."""
    cast, places = job_cast_places(data, job)
    owner = k.get("owner")
    return owner in cast or owner in places or owner in job_props(data, job) if owner else k.get("kind") == "lens"


def locks_for_job(L: Ledger, job: dict) -> list[dict]:
    """The locks that apply to a job: those owned by a cast member or place of its shots, plus the world's ownerless
    lens locks; `present`: whether the current prompt holds the lock's words (whitespace collapsed, case kept), None
    with no readable prompt."""
    text, _ = prompt_text(L, job)
    flat = " ".join(text.split()) if text is not None else None
    out = []
    for k in L.data.get("locks") or []:
        if lock_goes(L.data, k, job):
            out.append({"id": k["id"], "kind": k.get("kind"), "owner": k.get("owner"), "title": k.get("title") or "",
                        "state": state_of(k),
                        "present": None if flat is None else " ".join((k.get("text") or "").split()) in flat})
    return out


def film_of_job(data, job: dict) -> dict | None:
    """The film a job's scene is in; in a world with one film, that one."""
    films, fid = data.get("films") or [], (job_scene(data, job) or {}).get("film")
    return next((f for f in films if f["id"] == fid), films[0] if len(films) == 1 else None)


def lock_notices(L: Ledger, job: dict) -> list[str]:
    """A locked lock, or the film's style, whose words are not in the job's prompt: a notice."""
    text, v = prompt_text(L, job)
    style = styles.chosen(L.data, film_of_job(L.data, job))[0]
    words = " ".join(((style or {}).get("words") or "").split())
    said = [f"The style {style['title']} is in use and its words are not in take {job['id']}'s prompt {v}."] \
        if words and text is not None and words not in " ".join(text.split()) else []
    return said + [f"Lock {x['id']} ({x['kind']}" + (f" of {x['owner']}" if x["owner"] else "") + f") is locked and its words "
            f"are not in take {job['id']}'s prompt {v}." for x in locks_for_job(L, job)
            if x["state"] == "locked" and x["present"] is False]


def real_notices(data, job: dict) -> list[str]:
    """A design of the job's shots or references that is from a real game or world and has no source picture: a notice,
    never a gate."""
    return real_designs.missing(data, *job_cast_places(data, job), [r.get("ref") for r in job.get("refs") or []], job_props(data, job))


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
    prompt = f"take {job['id']}'s prompt" + (f" {cur['v']}" if cur else "")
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
        elif key == "sound" and sc and (cuts.sounds(data, sc) or any(film_format.song_file(f) for f in data.get("films") or [] if f["id"] == sc.get("film"))):
            items, where = [f"timeline:{sc['id']}"], f"the sound laid under {sc['id']}"
        out.append({"key": key, "label": s["label"], "step": s["step"], "first": s["first"],
                    "where": where or s["first"], "points_at": items})
    return out


NEED_STEP = {"stills": 2, "cast": 3, "place": 3, "prop": 3, "look": 3, "voice": 3, "line": 3, "guide": 3, "wanted": 3,
             "motion": 4, "prompt": 4}  # the need's step (index in STEP_NAMES), for `earliest`


def _need(key, kind, label, exists, state=None, own_job=None, note="", optional=False) -> dict:
    """One need of a shot. `optional`: a lock, stills, a pre-vis or a blockout (a run starts without them): never missing, never the earliest."""
    return {"key": key, "kind": kind, "label": label, "exists": bool(exists), "state": state, "own_job": own_job,
            "note": note, "optional": optional}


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
            raise refusal(f"{job} is a {kind_type}, not a take.")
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
        sound = line_heard(data, sc, ln)
        return [_need(f"voice:{who}", "voice", f"{who}'s voice", v or sound, None, None, v or ("its own file" if sound else "no voice")),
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
            shots_out, who = [], casting.who_in(sys.modules[__name__], L, sc)
            for sh in sc["shots"]:
                if only is not None and sh["id"] not in only:
                    continue
                needs, (shown, loc) = [], who[sh["id"]]
                speakers = {ln.get("who") for ln in by_shot.get(sh["id"], [])}
                for n in shown:
                    e = cast_book.get(n)
                    pic = guises.file(data, e, guises.worn(data, sc, "cast", n))
                    note = ("not in the cast" if e is None else "no sheet" if not pic else
                            pic if picture_there(L, pic) else f"sheet file missing: {pic}")
                    needs.append(_need(f"cast:{n}", "cast", f"{n}'s picture", e and picture_there(L, pic),
                                       state_of(e), "cast sheet", note))
                    needs.append(lock_need(f"cast:{n}:behaviour", "cast", f"{n}'s fixed words for behaviour", "behaviour", n))
                    if n in speakers:
                        needs.append(lock_need(f"cast:{n}:voice", "cast", f"{n}'s fixed words for the voice", "voice", n, "voice lock"))
                if loc:
                    e = places.get(loc)
                    pic = guises.file(data, e, guises.worn(data, sc, "location", loc))
                    note = ("not a place of this world" if e is None else "no plate" if not pic else
                            pic if picture_there(L, pic) else f"plate file missing: {pic}")
                    needs.append(_need(f"place:{loc}", "place", f"{loc}'s picture", e and picture_there(L, pic),
                                       state_of(e), "plate", note))
                    needs.append(lock_need(f"place:{loc}:light", "place", f"{loc}'s fixed words for the light", "light", loc))
                for n in guises.props_of(sh):
                    e = (data["bible"].get("props") or {}).get(n)
                    pic = guises.file(data, e, guises.worn(data, sc, "prop", n))
                    needs.append(_need(f"prop:{n}", "prop", f"{n}'s picture", e and picture_there(L, pic), state_of(e), None,
                                       "not a prop of this world" if e is None else "no picture" if not pic else
                                       pic if picture_there(L, pic) else f"picture file missing: {pic}"))
                needs.append(lock_need("look:lens", "look", "the fixed words for the lens", "lens", None))
                seen = set()
                for ln in by_shot.get(sh["id"], []):
                    for x in voice_needs(sc, ln):
                        if x["key"] not in seen:
                            seen.add(x["key"])
                            needs.append(x)
                for rung, own in ((("previs", "pre-vis"), ("blockout", "blockout")) if tr == "full" else
                                  (("blockout", "blockout"),) if tr == "quick" else ()):
                    c = current(slot("scene", sc, rung))
                    needs.append(_need(f"guide:{sid}/{rung}", "guide", f"the scene's {own}", c, None, own,
                                       version_words(c) if c else "no version", optional=True))  # a run starts without it
                if tr in ("quick", "full"):
                    c = current(slot("scene", sc, "stills"))
                    needs.append(_need(f"stills:{sid}", "stills", "the scene's stills", c, None, "stills",
                                       version_words(c) if c else "no version", optional=True))
                jb = cut.shot_job(data, sc, sh["id"])
                h3 = (jb or {}).get("h3") or {}
                mode = h3.get("continuity") or motion(sc)["mode"]
                if mode in ("context", "chain") and jb and jb.get("target") == "h3":
                    if mode == "context":
                        cf = h3.get("context_from")
                        m = re.fullmatch(r"(.+)/(\d+)", cf or "")
                        there = bool(m and cut.take_ref(data, cf))
                        needs.append(_need(f"motion:{jb['id']}", "motion", "the version it carries on from", there, None,
                                           None, (cf if there else f"{cf} is not a version yet") if cf else "none named"))
                    else:
                        segs = h3.get("segments") or []
                        needs.append(_need(f"motion:{jb['id']}", "motion", "the chain's panels", segs, None, None,
                                           f"{len(segs)} panel(s)"))
                for x in library_of(data):
                    if shelf.to_make(x) and x.get("kind") != "model" and (sid in links(x, "scenes")
                                            or set(links(x, "cast")) & set(shown)
                                            or (loc and loc in links(x, "locations"))
                                            or set(links(x, "props")) & set(guises.props_of(sh))):
                        needs.append(_need(f"wanted:{x['id']}", "wanted", x.get("about") or x["id"], False,
                                           state_of(x), "picture" if x.get("kind") == "image" else None,
                                           f"wanted {x.get('kind')}" + (f", route {x['route']}" if x.get("route") else "")))
                cur = current(slot("job", jb, "prompt")) if jb else None
                own_file = bool(jb) and jb.get("target") == OWN
                notices = (lock_notices(L, jb) + same_failure_notices_job(jb)) if jb else []
                notices += real_designs.missing(data, shown, [loc] if loc else [],
                                                [r.get("ref") for r in (jb or {}).get("refs") or []], guises.props_of(sh))
                p_need = _need(f"prompt:{jb['id'] if jb else sh['id']}", "prompt", "the prompt", cur or own_file, None, None,
                               "no take films this shot yet" if jb is None else
                               f"take {jb['id']} uses the director's own video" if own_file else
                               f"take {jb['id']} prompt {version_words(cur)}" if cur else
                               f"take {jb['id']} has no prompt")
                p_need["notices"] = notices
                needs.append(p_need)
                needs = [x for x in needs if x["exists"] or not x["optional"]] + \
                    [x for x in needs if not x["exists"] and x["optional"]]  # absent locks: last
                if jb:  # the runner's own judgement (run_gate): what stops a run, and what is only listed beside it
                    s = send_facts(L, sc, jb)
                    run = {"ready": not s["problems"], "unmet": s["problems"], "notices": s["notices"]}
                else:
                    run = {"ready": False, "unmet": ["no take films this shot yet"], "notices": []}
                missing = sorted((x for x in needs if not x["exists"] and not x["optional"]),
                                 key=lambda x: NEED_STEP[x["kind"]])
                shots_out.append({
                    "shot": sh["id"], "range_s": sh.get("range_s"), "job": jb["id"] if jb else None, "needs": needs,
                    "run": run,
                    "earliest": dict(missing[0]) if missing else None,
                    "cautions": [{"key": x["key"], "label": x["label"], "state": x["state"]} for x in needs
                                 if x["exists"] and x["state"] in ("draft", "tested")]})
            every = [x for s in shots_out for x in s["needs"]] + scene_needs
            counts = Counter({"shots": len(shots_out), "ready": sum(s["run"]["ready"] for s in shots_out),
                              "missing": len({x["key"] for x in every if not x["exists"] and not x["optional"]}),
                              "cautions": len({x["key"] for x in every
                                               if x["exists"] and x["state"] in ("draft", "tested")})})
            f_counts.update(counts)
            out_scenes.append({"id": sid, "name": sc.get("name"), "track": tr,
                               "counts": {k: counts[k] for k in ("shots", "ready", "missing",
                                                                 "cautions")},
                               "needs": scene_needs, "shots": shots_out})
        out_films.append({"id": f["id"] if f else None, "title": f.get("title") if f else "(scenes in no film)",
                          "counts": {k: f_counts[k] for k in ("shots", "ready", "missing",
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


@functools.lru_cache(maxsize=None)
def sibling(name: str):
    """A module beside this file (beats_check), by path: works as a script, a package import and a runner import. Loaded once:
    a page asks for the same ones for every shot."""
    spec = importlib.util.spec_from_file_location(f"fp_{name}", Path(__file__).with_name(f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def beats_check():
    """The checker of beats and plans."""
    return sibling("beats_check")


changes = sibling("changes")
backups = sibling("backups")
sessions = sibling("sessions")
review_flags = sibling("review_flags")
arrivals = sibling("arrivals")
looks = sibling("looks")
styles = sibling("styles")
bare_media = sibling("bare_media")
krea_prompt = sibling("krea_prompt")
real_designs = sibling("real_designs")
forks = sibling("forks")
continuity = sibling("continuity")
guise = sibling("guise")
pictures = sibling("pictures")
casting = sibling("casting")
recordings = sibling("recordings")
things = sibling("things")
cutting = sibling("cutting")
naming = sibling("naming")
rough_stills = sibling("rough_stills")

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
    notes = model.of_plan(text)[1]
    for r in rows:
        r["fields"].update({k: v for k, v in notes.get(r["nn"], {}).items() if k != "names"})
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
PROJECT_FORMAT = film_format.FIELDS
PROJECT_ROUTE = ("video", "platform", "stills", "previs")


def project_fields(title, aspect, fps, length, bpm, meter, video, platform, stills, previs) -> dict:
    """The project's own fields, checked: init and `project set` share it. Returns {"title", "format", "route"};
    bar_s follows from bpm and metre. Refusals are plain sentences."""
    title = free_text(str(title or ""), "the title", 200)
    if not title:
        raise UserError("The project needs a title.")
    given = {"meter": meter, "aspect": aspect, "fps": fps, "target_length_s": length, "bpm": bpm}
    form = {k: film_format.checked(k, x) for k, x in given.items()}
    route = {}
    for key, x in (("video", video), ("platform", platform), ("stills", stills), ("previs", previs)):
        x = free_text(str(x or ""), f"the {key} route", 80)
        if not x:
            raise UserError(f"The {key} route needs a name.")
        route[key] = x
    return {"title": title, "route": route,
            "format": {**{k: form[k] for k in PROJECT_FORMAT}, "bar_s": film_format.bar_seconds(form["bpm"], form["meter"])}}


def cmd_init(a):
    L = Ledger(a.project)
    if L.path.exists():
        raise UserError(f"a ledger already exists at {posix(L.path)}")
    pf = project_fields(a.title, a.aspect, a.fps, a.length, a.bpm, a.meter, a.video, a.platform, a.stills, a.previs)
    stills_route(pf["route"]["stills"])
    stamp = now()
    film = {"id": "f01", "title": pf["title"], "about": "", "order": 1, **film_format.started(pf),
            "artifacts": {k: empty_slot() for k in FILM_KINDS}, "created": stamp}
    cuts.start(film)
    L.data = {"schema": SCHEMA, "names": {}, "guises_from": 0, "said_from": 0, "pictures_from": 0, "project": L.dir.name, "title": pf["title"], "created": stamp, "updated": stamp,
              "format": pf["format"], "route": pf["route"],
              "bible": {"story": None, "canon": None, "style_recipe": None, "lessons": [], "cast": {}, "locations": {}, "props": {}},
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


def campaign_file(data) -> str:
    """The director's campaign file, outside the world ("" when they have not set one)."""
    v = data.get("campaign_file")
    return v.strip() if isinstance(v, str) else ""


def check_campaign_file(L: Ledger, value: str) -> Path:
    """The campaign file a value names, or a refusal: a whole path to a text file that is there, outside the platform."""
    p = Path(value)
    if not p.is_absolute() or value.startswith(("//", "\\\\")):
        raise refusal("Give the campaign file's full path, starting with the drive letter, such as C:\\Notes\\campaign.md.")
    near = files_.near_path(p)  # a network place is never touched: it can hang the desk
    if near is None:
        raise refusal("The campaign file must be on this PC. This path leads to a network drive.")
    try:
        f = near.resolve()
        there, size = f.is_file(), f.stat().st_size if f.is_file() else 0
    except (OSError, ValueError):
        there, size, f = False, 0, p
    if not there:
        raise refusal("There is no file at the path set as Campaign file.")
    if {p.suffix.lower(), f.suffix.lower()} - set(sessions.CAMPAIGN_EXT) or reads_as_secret(p.name) or reads_as_secret(f.name) \
            or holds_a_key(f):
        raise refusal("The campaign file must be a text file, .md or .txt, and not one that reads as a key.")
    if files_.inside(L.dir, f) or files_.inside(ROOT, f):
        raise refusal("The campaign file must be one outside this platform's folder and this world's.")
    if size > sessions.CAMPAIGN_BYTES:
        raise refusal("The campaign file is longer than 1 MB, which is the most that can be read here.")
    return f


TURN_MODELS = f"{', '.join((*assistants.CLAUDE_MODELS, *assistants.ASSISTANTS))}, an assistant's own as openai:MODEL, each with #EFFORT after it when it should think more or less"


def check_step_model(step: str, model: str) -> None:
    if step not in STEP_NAMES:
        raise refusal(f"There is no step {step!r} (steps: {', '.join(STEP_NAMES)}).")
    if assistants.named(model) is None:
        raise refusal(f"There is no model {model!r} to answer the {step} step (models: {TURN_MODELS}).")


def step_models(data: dict) -> dict[str, str]:
    """Who answers a conversation about each step first, {step: model}: the entries the command would take. A step that
    is not named is answered by whoever this PC's setting names (core/assistants.py)."""
    m = data.get("models")
    m = {**{now: m[was] for was, now in kinds.WAS_STEP.items() if was in m}, **m} if isinstance(m, dict) else {}
    return {s: m[s] for s in STEP_NAMES if assistants.named(m.get(s))}


def project_view(data: dict) -> dict:
    f, r = data.get("format") or {}, data.get("route") or {}
    return {"title": data.get("title"), "format": {k: f.get(k) for k in (*PROJECT_FORMAT, "bar_s")},
            "route": {k: r.get(k) for k in PROJECT_ROUTE}}


def cmd_project(a):
    """The project's own fields after init: title, format and route; an ordinary edit (allowed on the desk panel)."""
    L = Ledger(a.project).load()
    before = project_view(L.data)
    f, r = before["format"], before["route"]
    models = step_models(L.data)
    for pair in a.model or []:
        step, sep, model = pair.partition("=")
        if not sep:
            raise refusal(f"'{pair}' does not name a step and a model.", "fp project <p> set --model STEP=MODEL")
        if model:
            check_step_model(step, model)
            models[step] = model
        else:
            check_step_model(step, assistants.CLAUDE)  # the step still has to be one
            models.pop(step, None)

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
    campaign = campaign_file(L.data)
    if a.campaign_file is not None:
        campaign = a.campaign_file.strip().strip('"').strip()  # Windows copies a path in quotes
        if campaign:
            campaign = posix(check_campaign_file(L, campaign))
            sessions.read_file(sys.modules[__name__], Path(campaign))
    background = text_or_file(L, a.background, a.background_file, "the background", BACKGROUND_MAX)
    after = {"title": pf["title"], "format": pf["format"], "route": pf["route"]}
    bg0 = background_of(L.data)
    bg1 = bg0 if background is None else background
    changed = ([("title", before["title"], after["title"])] if after["title"] != before["title"] else []) + [
        (k, before[g][k], after[g][k]) for g, keys in (("format", (*PROJECT_FORMAT, "bar_s")), ("route", PROJECT_ROUTE))
        for k in keys if after[g][k] != before[g][k]]
    if bg1 != bg0:
        changed.append(("background", bg0, bg1))
    models0 = step_models(L.data)
    changed += [(f"model of {s}", models0.get(s), models.get(s)) for s in STEP_NAMES if models0.get(s) != models.get(s)]
    if a.bin_days is not None and a.bin_days != bin_days(L.data):
        changed.append(("days removed things are kept", bin_days(L.data), a.bin_days))
    if campaign != campaign_file(L.data):
        changed.append(("campaign file", campaign_file(L.data) or "none", campaign or "none"))
    given = [k for k in ("title", "aspect", "fps", "length", "bpm", "meter", *PROJECT_ROUTE, "background", "background_file",
                         "bin_days", "campaign_file", "model")
             if getattr(a, k) is not None]
    if not given:
        raise UserError("Nothing to change: name at least one field of the project.\n"
                        "fp project <p> set [--title T] [--aspect W:H] [--fps N] [--length S] [--bpm N] [--meter B/U] "
                        "[--video V] [--platform P] [--stills S] [--previs P] [--background T | --background-file F] "
                        "[--bin-days N] [--campaign-file F] [--model STEP=MODEL]")
    by = actor()
    # the background is counted, never quoted, in the log and the printed line
    said = ", ".join(f"background ({len(v1)} characters)" if k == "background" else f"{k} {v0} -> {v1}" for k, v0, v1 in changed)
    if changed:
        L.data["title"] = after["title"]
        L.data.setdefault("format", {}).update(after["format"])
        L.data.setdefault("route", {}).update(after["route"])
        if bg1 != bg0:
            L.data["background"] = bg1
        if models != models0:
            L.data["models"] = models
        if a.bin_days is not None:
            L.data["bin_days"] = a.bin_days
        if campaign != campaign_file(L.data):
            L.data["campaign_file"] = campaign
        L.save(f"project set by {by}: " + said)
    if a.json:
        # the background is reported by its length: the text is read with `fp background`
        print(json.dumps({"before": before, "after": after, "changed": [k for k, _, _ in changed], "by": by,
                          "background_characters": {"before": len(bg0), "after": len(bg1)}},
                         indent=2, ensure_ascii=False))
    else:
        print(f"project set: {said}" if changed else "project set: nothing changed")
        if after["format"] != before["format"] and L.data.get("films"):
            print("note: a new film starts with this; the films there are keep their own: "
                  f"fp film {L.cli} set FID [--aspect W:H] [--fps N] [--length S] [--bpm N] [--meter B/U]")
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


def _list_entries(data: dict, what: str, entries: dict, empty: str) -> None:
    if not entries:
        print(empty)
    for name, e in entries.items():
        print(f"{name} [{state_of(e)}]: " + entry_fields(data, what, e))


def entry_fields(data: dict, what: str, e: dict) -> str:
    """A cast or place entry's fields as words, its picture by the file it has; its state is shown on its own and its state log never."""
    return ", ".join(f"{k} {', '.join(map(str, v)) if isinstance(v, list) else v}" for k, v in guises.plain(data, what, e).items()
                     if v not in (None, "") and k not in ("state", "state_log", "made_by", "guises_seq"))


# What being locked holds: these fields of the entry and its removal (None: every field). A picture's lock guards the picture itself: its
# file and how it was made. Whom it shows and what it is for is not its own; a picture in use is guarded by the lock of who uses it.
LOCK_HOLDS = {"cast": ("sheet", "guises", "voice"), "location": ("plate", "guises"), "prop": ("picture", "guises"),
              "library": (*shelf.USED, "route", "surface", "prompt", "prompt_fields", "uses", "size", "aspect", "sent_as"), "lock": None}


def check_unlocked(kind: str, name: str, entry: dict | None, fields=None) -> None:
    """A locked thing is unlocked before what it holds changes, or before it goes (fields None)."""
    if state_of(entry) != "locked":
        return
    if fields is None or LOCK_HOLDS[kind] is None or set(fields) & set(LOCK_HOLDS[kind]):
        name = {"library": f"Library {name}", "lock": f"Lock {name}"}.get(kind, name)
        raise refusal(f"{name} is locked. Unlock it first.")


def why_not(check, *args) -> str | None:
    """The sentence a check refuses with, None when it does not: what a page says at a press that cannot act now."""
    try:
        check(*args)
    except UserError as exc:
        return str(exc).split("\n")[0]
    return None


def check_ref_free(L: Ledger, entry: dict) -> None:
    """Whether a library entry may go: nothing holds it that has to let go of it first."""
    rid = entry["id"]
    check_unlocked("library", rid, entry)
    if said := [(sc, ln) for sc in L.data["scenes"] for ln in sc.get("lines") or [] if ln.get("clip") == rid]:
        sc, ln = said[0]
        raise refusal(f"Library {rid} is the recording of a spoken line ({ln.get('who') or 'nobody'}: \"{ln.get('text') or ''}\"). Take it off there first.",
                      f"fp line {L.cli} {sc['id']} set {ln['id']} --clip \"\"")
    if users := [jb["id"] for sc in L.data["scenes"] for jb in sc["jobs"] if any(r.get("ref") == rid for r in jb.get("refs") or [])]:
        raise refusal(f"Library {rid} is sent by {', '.join(f'take {x}' for x in users)}. Take it off there first.", f"fp job {L.cli} SID ref JID remove {rid}")
    check_source_free(L.data, rid)
    if shown := [k for k in L.data.get("styles") or [] if rid in styles.refs(k)]:
        raise refusal(f"Library {rid} is an example picture of the style {', '.join(k.get('title') or k['id'] for k in shown)}. Take it off there first.",
                      f"fp style {L.cli} set {shown[0]['id']} --refs \"\"")
    for kind, name, _ in guises.holders(L.data, rid):  # whoever has it in use has none then
        check_unlocked(kind, name, guises.member(L.data, kind, name), [guises.KINDS[kind][1]])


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
        raise refusal(said, "The director can change it by hand, on its page on Assets.")


def check_real_lock(data, *owners) -> None:
    said = real_designs.lock_problem(data, *owners) if PANEL_MARK in os.environ else None
    if said:
        raise refusal(said, "The director can write it by hand, under Fixed words on Assets.")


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
    """An asset's or a lock's state, with its log entry; tested can say what was run (the evidence). Locking and
    leaving locked are the director's acts (panel_refusal). Returns the log event."""
    if value not in ASSET_STATES:
        raise refusal(f"Give {what} a state: {', '.join(ASSET_STATES)}.")
    evidence = free_text(evidence or "", "the evidence", ABOUT_MAX)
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
    """Where a cast member, a place or a prop (field cast | location | prop) is named: shots and library entries."""
    hits = []
    for sc in data["scenes"]:
        if field == "location" and sc.get("location") == name:
            hits.append(f"scene {sc['id']}")
        for sh in sc["shots"]:
            if name in ((sh.get("cast") or []) if field == "cast" else guises.props_of(sh) if field == "prop" else [sh.get("location")]):
                hits.append(f"shot {sh['id']}")
        if field == "cast":
            hits += [f"line {sc['id']}/{ln['id']}" for ln in sc.get("lines") or [] if ln.get("who") == name]
            hits += [f"the continuity of {sc['id']}"] if name in continuity.view(sc)["cast"] else []
    key = OWNED[field][3]
    hits += [f"library {x['id']}" for x in library_of(data) if name in links(x, key)]
    hits += [f"lock {k['id']}" for k in data.get("locks") or []
             if k.get("owner") == name and LOCK_OWNER.get(k.get("kind")) in ("any", "place" if field == "location" else field)]
    return hits


def frees(data, what: str, name: str) -> list[dict]:
    """The library entries that stop naming a cast member, a place or a prop when it goes: a wanted or a locked one stands in the way."""
    return [x for x in library_of(data) if name in links(x, OWNED[what][3]) and not shelf.to_make(x) and state_of(x) != "locked"]


def named_by(data, what: str, name: str) -> list[str]:
    """What stands in the way of removing one: bible_users without the pictures that let go of it by themselves."""
    free = {f"library {x['id']}" for x in frees(data, what, name)}
    return [x for x in bible_users(data, what, name) if x not in free]


def check_unnamed(data, what: str, name: str) -> None:
    """A cast member (what: cast), a place (what: location) or a prop goes only when nothing names it."""
    users = bible_users(data, what, name)
    if users:
        raise UserError(f"{what} {name} is named by {', '.join(users)}; change those first")


def check_plate(L: Ledger, name: str, entry: dict, was: dict | None, how: str | None = None) -> None:
    """A place is its plate picture, or words until it has one; without the plate it stays draft. was: the place as it
    is now. One that is past draft already keeps its state when its plate's file goes missing: the file is asked for
    when the state or the plate is given, so a ledger with a lost file can still be changed and reverted."""
    rid, plate, state = guises.pid(entry), guises.file(L.data, entry), state_of(entry)
    if state != "draft":
        if not plate:
            raise refusal(f"The place {name} cannot be {state} without its plate picture.", how)
        given = was is not None and (state_of(was) == "draft" or guises.pid(was) != rid)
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
        raise refusal(f"There is no {WHO[what]} {a.name} in this world.")
    check_unlocked(what, a.name, entry, [key])
    if picture_there(L, there := guises.file(L.data, entry)):
        raise refusal(f"The {key} of {a.name} is there already: {there}.", f"fp {what} {L.cli} set {a.name} --{key} P")
    f = need_file(L, a.value)
    if ref_kind(f) != "image":
        raise refusal(f"The {key} of {a.name} is a picture; {f.name} is {kind_said(ref_kind(f))}.")
    was, before = copy.deepcopy(entry), guises.pid(entry)
    guises.put(was, None)  # one that is named here is not there
    rid, more = picture_id(L, what, a.name, entry, store_path(L, f))
    guises.put(entry, rid)
    check_real_kept(L.data, what, a.name, was, entry)
    more += casting.arrived(sys.modules[__name__], L, what, a.name, before)
    L.save(f"{what} {a.name} {key} filled: {guises.file(L.data, entry)}{more}")
    print(f"{what} {a.name} [{state_of(entry)}]: " + entry_fields(L.data, what, entry) + more)
    return 0


def _bible_entry(L: Ledger, a, book: str, what: str, path_keys: tuple, text_keys: tuple):
    """add | set | copy | fill | remove of one cast or location entry. add upserts; set changes an existing entry only; fill
    gives it the picture (the first of path_keys) it has none of; a flag given as "" clears that field; remove refuses while a shot or a library entry names the entry."""
    entries = L.data["bible"].setdefault(book, {})
    if not a.name:
        raise refusal(f"Name the {what} entry.", f"fp {what} {L.cli} {a.op} NAME ...")
    if a.op in ("set", "copy", "remove", "state", "rename", "mentions", "settle") and a.name not in entries:
        raise UserError(f"no {what} {a.name} (have: {', '.join(entries) or 'none'})")
    if a.op in ("rename", "mentions", "settle"):
        if any(getattr(a, k) is not None for k in (*path_keys, *text_keys, "about", *real_designs.FIELDS, "evidence", "note")):
            raise refusal("Another name is given by itself.", f"fp {what} {L.cli} rename {a.name} NEW")
        if a.op == "rename":
            return naming.name_anew(sys.modules[__name__], L, what, a.name, a.value)
        if a.op == "settle":
            each = [x for x in (a.value or "").split(",") if x]
            for i, one in enumerate(each or [""]):  # several are several changes, each with its own Undo
                try:
                    naming.settle(sys.modules[__name__], L if i == 0 else Ledger(str(L.dir)).load(), what, a.name, one)
                except UserError as e:
                    if i == 0:
                        raise
                    print(f"notice: {one} is not settled: {e}")
            return 0
        rows = naming.mentions(sys.modules[__name__], L, what, a.name)
        print("\n".join(f"{x['id']}  {x['item']} {x['what']}: {x['line']}" for x in rows) or "none")
        return 0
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
    if a.op == "copy":
        if any(getattr(a, k) is not None for k in (*path_keys, *text_keys, "about", *real_designs.FIELDS)):
            raise refusal("A copy takes no field: change it once it is there.", f"fp {what} {L.cli} copy {a.name}")
        return things.copy_named(sys.modules[__name__], L, what, entries, a.name)
    check_unlocked(what, a.name, entries.get(a.name),
                   None if a.op == "remove" else [k for k in path_keys if getattr(a, k) is not None])
    if a.op == "remove":
        field = OWNED[what][3]
        # its pictures stay in the library and stop naming it; a wanted or locked one still stands in the way
        own = frees(L.data, what, a.name)
        for x in own:
            x[field] = [y for y in x[field] if y != a.name]
        check_unnamed(L.data, what, a.name)
        check_real_kept(L.data, what, a.name, entries[a.name], None)
        del entries[a.name]
        guises.forget(L.data, what, a.name)
        L.save(f"{what} {a.name} removed" + (f"; library {', '.join(x['id'] for x in own)} no longer names it" if own else ""))
        print(f"{what} {a.name} removed")
        return 0
    existed = a.name in entries
    entry = copy.deepcopy(entries.get(a.name, {}))
    changed, more = False, ""
    for key in (*path_keys, *text_keys, "about"):
        value = getattr(a, key)
        if value is None:
            continue
        changed = True
        if key == "about":
            value = free_text(value, "the description", LOOK_MAX)
        if key == path_keys[0]:
            picked = value
            continue
        if value == "":
            entry.pop(key, None)
        elif key == "about":
            entry[key] = value
        elif key == "voice_id":
            entry[key] = voice_id(value)
        elif key == "voice_name":
            entry[key] = free_text(value, "the voice name", 120)
        else:
            entry[key] = media_or_ref(L, value) if key in path_keys else value
    if getattr(a, path_keys[0]) is not None:  # after the words, which its library entry takes
        rid, more = picture_id(L, what, a.name, entry, path_or_ref(L, picked)) if picked else (None, "")
        guises.put(entry, rid)
    changed = bool(set_real(L, a, what, a.name, entry)) or changed
    if a.op == "set" and not changed:
        raise refusal(f"Nothing to change: give {what} {a.name} at least one new value.",
                      "fields: " + ", ".join(f"--{k.replace('_', '-')}"
                                             for k in (*path_keys, *text_keys, "about", *real_designs.FIELDS)))
    check_real_kept(L.data, what, a.name, entries.get(a.name), entry)
    check_hand(L, a, entries.get(a.name), f"{what} {a.name}", [k for k in (*text_keys, "about") if getattr(a, k) is not None])
    if what == "location":
        check_plate(L, a.name, entry, entries.get(a.name), f"fp location {L.cli} {a.op} {a.name} --about T | --plate P")
    before = guises.pid(entries.get(a.name))
    entries[a.name] = entry
    if getattr(a, path_keys[0]):
        more += casting.arrived(sys.modules[__name__], L, what, a.name, before)
    L.save(f"{what} {a.name} " + ("updated" if existed else "added") + more)
    print(f"{what} {a.name} [{state_of(entry)}]: " + (entry_fields(L.data, what, entry) or "(no fields)") + more)
    return 0


def cmd_cast(a):
    L = Ledger(a.project).load()
    if a.op == "list":
        return _list_entries(L.data, "cast", L.data["bible"].setdefault("cast", {}), "no cast")
    return _bible_entry(L, a, "cast", "cast", ("sheet", "voice"), ("height", "colour", "lora", "voice_id", "voice_name"))


def cmd_location(a):
    L = Ledger(a.project).load()
    if a.op == "list":
        return _list_entries(L.data, "location", L.data["bible"].setdefault("locations", {}), "no locations")
    return _bible_entry(L, a, "locations", "location", ("plate",), ())


def cmd_prop(a):
    L = Ledger(a.project).load()
    if a.op == "list":
        return _list_entries(L.data, "prop", L.data["bible"].setdefault("props", {}), "no props")
    return _bible_entry(L, a, "props", "prop", ("picture",), ())


def cmd_guise(a):
    return guise.command(sys.modules[__name__], a)


def cmd_names(a):
    """The characters and places of a world with their ids."""
    L = Ledger(a.project).load()
    if a.convert:
        return naming.convert(sys.modules[__name__], L)
    if not idents.held(L.data):
        print(f"held as plain words (fp names {L.cli} --convert holds them by id)")
    in_use = idents.live(L.data)
    for i, x in idents.names_of(L.data).items():
        print(f"{i} {x['name']}" + (f" (was {', '.join(x['was'])})" if x.get("was") else "") + ("" if i in in_use else "  [removed]"))
    return 0


def new_scene(data, sid: str, name: str, purpose: str, film: str, order: int | None = None) -> dict:
    """A scene of a film, added to the ledger: last in order unless order says."""
    if order is None:
        order = max((sc.get("order", 0) for sc in data["scenes"]), default=0) + 1
    data["scenes"].append({"id": sid, "name": name, "order": order, "purpose": purpose, "film": film, "location": None,
                           "track": None, "motion": {"mode": "none", "note": ""}, "plan": empty_slot(),
                           "artifacts": {k: empty_slot() for k in KINDS["scene"] if k != "plan"},
                           "shots": [], "jobs": [], "status": "setup"})
    return data["scenes"][-1]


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
        if not a.sid or a.value_ not in TRACKS:
            raise refusal(f"Name the scene and a track: {', '.join(TRACKS)}.", f"fp scene {L.cli} track SID {'|'.join(TRACKS)}")
        sc = find_scene(data, a.sid)
        event = set_track(L, sc, a.value_)
        L.save(event)
        print(f"scene {a.sid} track {a.value_}")
        return 0
    if a.op == "cut":
        return cutting.arrange(sys.modules[__name__], L, a)
    if a.shot is not None or a.piece is not None or a.take is not None:
        raise UserError("--shot, --piece and --take go with `fp scene P cut SID ...`")
    if a.value_ is not None:
        raise UserError(f"unexpected argument '{a.value_}'")
    if not a.sid:
        raise refusal("Name the scene.", f"fp scene {L.cli} {a.op} SID ...")
    if a.op == "remove":
        return things.remove_scene(sys.modules[__name__], L, find_scene(data, a.sid))
    if a.op == "copy":
        return things.copy_scene(sys.modules[__name__], L, find_scene(data, a.sid))
    if a.op == "set":
        return _set_scene(L, a, find_scene(data, a.sid))
    if a.location is not None:
        raise refusal("The place is given to an existing scene, not when it is added.", f"fp scene {L.cli} set {a.sid} --location NAME")
    if a.track is not None or a.motion is not None or a.motion_note is not None:
        raise refusal("The track and the motion are changed on an existing scene, not when it is added.",
                      f"fp scene {L.cli} set {a.sid} --track T --motion M")
    check_id(data, a.sid, "scene")
    existing = next((sc for sc in data["scenes"] if sc["id"] == a.sid), None)
    if existing is None:
        if not a.name:
            raise refusal(f"A new scene needs a name.", f"fp scene {L.cli} add {a.sid} --name N")
        film = pick_film(data, a.film)["id"]
        added = new_scene(data, a.sid, a.name, a.purpose or "", film, a.order)
        order, writes = added["order"], script_has(L, added)
        L.save(f"scene {a.sid} added to film {film}: {a.name}", writes=writes)
        print(f"scene {a.sid} added (order {order}, film {film})")
        return 0
    for key in ("name", "purpose", "order"):
        if getattr(a, key) is not None:
            existing[key] = getattr(a, key)
    if a.film is not None:
        existing["film"] = find_film(data, a.film)["id"]
    L.save(f"scene {a.sid} updated")
    print(f"scene {a.sid} updated")


def cmd_cut(a):
    return cutting.cmd_cut(sys.modules[__name__], a)


def cmd_continuity(a):
    """What each scene says of its time of day, wardrobe, props and injuries, and where two scenes clash
    (continuity.py). A clash is a notice, never a gate."""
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
                print(f"  {who}: " + "; ".join(f"{k} {e[k] or '-'}{why(e[k + '_why'])}" for k in continuity.FIELDS)
                      )
            for text in x["contradictions"]:
                print(f"  clash: {text}")
        print(f"clashes: {sum(len(x['contradictions']) for x in out)}")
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


def set_track(L: Ledger, sc: dict, value: str) -> str:
    """The director's track switch. Returns the log event; what does not fit the quick limits is said, not refused."""
    was, plan = sc.get("track"), current(slot("scene", sc, "plan"))
    sc["track"], sc["track_by"] = value, "director"
    if value == "quick" and plan:
        for x in quick_problems(L, plan):
            print(f"notice: plan {plan['v']} is past the quick track's limits: {x}")
    return f"scene {sc['id']} track {value}" + (f" (was {was})" if was and was != value else "")


def use_plan(L: Ledger, sc: dict, entry: dict, was: str | None, raw: bytes | None = None, who: str | None = None, beats: str | None = None) -> list[str]:
    """A plan that comes into use (registered, or gone back to; was: the version it takes over from) sets the scene's track, unless the
    director set it, and is checked: every problem is a `notice:` line, none stops it. raw: what its file will hold, when the save itself
    writes it. The rows in use are kept on the version that goes. One that was in use before puts its own back; a new one is read into them,
    but for what the director made by hand (who: whose words the plan is). beats: the version of the beats list it counts by (None: the one
    in use). Returns the log events."""
    rows_.leave(sc, was)
    made = _rows_back(L, sc, held, was) if (held := entry.pop("rows", None)) else []
    tr, was = entry.get("track"), sc.get("track")
    if was in TRACKS and sc.get("track_by") == "director" and tr in TRACKS:
        if tr != was:
            print(f"notice: plan {entry['v']} of {sc['id']} names the track {tr}; the scene stays on {was}, the track you chose")
        tr = None
    problems = plan_check(L, entry, raw)[2]
    if (tr or was) == "quick":
        problems = list(dict.fromkeys(problems + quick_problems(L, entry, raw)))
    for x in problems:
        print(f"notice: plan {entry['v']} of {sc['id']}: {x}")
    try:
        text = idents.spelled(raw, L.data).decode("utf-8-sig") if raw is not None else files_.text(files_.named(L.dir, entry["path"]), "replace", L.data)
    except (OSError, UnicodeDecodeError, files_.Outside):
        text = ""
    if not held:
        made = shots_from_plan(L, sc, text, who or model.AI, beats, was) if text else []
        entry["read"] = bool(made)
    if tr not in TRACKS:
        return made
    sc["track"], sc["track_by"] = tr, "plan"
    return ([f"scene {sc['id']} track {tr} (from plan {entry['v']})"] if was != tr else []) + made


def _set_scene(L: Ledger, a, sc: dict):
    """fp scene <p> set <sid>: name, purpose, order, track, motion mode and note; only the flags given change."""
    events = []
    check_hand(L, a, sc, f"scene {sc['id']}", [k for k in model.Scene.keys() if k != "name" and getattr(a, k) is not None])
    for key in model.Scene.keys():
        value = getattr(a, key)
        if value is not None:
            value = free_text(value, f"the {key}", ABOUT_MAX)
            if key == "location":
                check_named(L.data, "location", [value] if value else [])
                was_there, value = casting.shown(sys.modules[__name__], L, sc), value or None
                if not sc.get("location") and {sh.get("location") for sh in sc["shots"]} == {value}:  # the place they all named by themselves is the scene's now
                    for sh in sc["shots"]:
                        sh["location"] = None
            if key == "name" and not value:
                raise refusal("The scene's name is empty.")
            sc[key] = value
            own(L, sc, [key])
            events.append(f"{key} \"{value}\"" if key != "location" else f"place {value or '(cleared)'}")
            if key == "location":
                events[-1] += casting.follow(sys.modules[__name__], L, sc, was_there)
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
                      "fields: --name, --purpose, --value, --driver, --tone, --blocking, --location, --order, --film, --track, --motion, --motion-note")
    L.save(f"scene {sc['id']} set: " + ", ".join(events))
    print(f"scene {sc['id']} set: " + ", ".join(events))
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


def plan_check(L: Ledger, entry: dict, raw: bytes | None = None):
    """(beats_check module, parsed plan, problems) for a registered plan version, as it reads now (plan_words)."""
    f = abs_path(L, entry["path"])
    if raw is None and not f.is_file():
        return None, None, [f"plan file missing: {entry['path']}"]
    bc, sc = sibling("beats_check"), next((x for x in L.data["scenes"] if any(v is entry for v in slot("scene", x, "plan")["versions"])), None)
    text = plan_words(L, sc, entry) if raw is None and sc and entry.get("read") else idents.spelled(raw or f.read_bytes(), L.data).decode("utf-8-sig", errors="replace")
    plan = bc.load_plan(text.replace("\r\n", "\n"))
    return bc, plan, bc.check(plan)[0]


def quick_problems(L: Ledger, entry: dict, raw: bytes | None = None) -> list[str]:
    """Why a plan version cannot run on the quick track: over 15 s, over 4 shots, or more than one location named on
    its `Location:` header line (beats_check's own pattern and comma-separated parse, beats_check.location_names)."""
    bc, plan, problems = plan_check(L, entry, raw)
    if plan is None or plan.parse_problems or not plan.shots:
        return problems or ["the plan has no shot table to check"]
    if not all(bc.seconds(s["dur"]) for s in plan.shots):
        return [f"plan fails beats_check: {problems[0]}" if problems else "a dur cell is not a number of seconds"]
    total, shots, reasons = sum(bc.seconds(s["dur"]) for s in plan.shots), len(plan.shots), []
    if total > bc.QUICK_MAX_SECONDS:
        reasons.append(f"it runs {total} s (quick allows {bc.QUICK_MAX_SECONDS} s)")
    if shots > bc.QUICK_MAX_SHOTS:
        reasons.append(f"it has {shots} shots (quick allows {bc.QUICK_MAX_SHOTS})")
    places = bc.location_names("\n".join(plan.head))
    if len(places) > 1:
        reasons.append(f"it names {len(places)} locations ({', '.join(places)}; quick allows one)")
    return reasons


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


def not_over_kept(L: Ledger, f: Path) -> None:
    """Refuse a turn's file that is a kept version's own: the words it wrote over that version are not registered."""
    if PANEL_MARK in os.environ and f.is_file():
        for x in kept_versions(L.data):
            if x.get("path") and abs_path(L, str(x["path"])).resolve() == f.resolve():
                raise refusal(f"The director kept the version in {x['path']}: a turn does not write over it. Write the new "
                              "words into a new file and register that one.")


def as_held(L: Ledger, raw: bytes, was: bytes | None = None) -> bytes:
    """A text as this world stores it: with the ids of the characters and places it names (idents). was: the stored words it comes
    from, whose lines that stay are kept as they are."""
    if not idents.held(L.data):
        return raw
    try:
        return idents.book(L.data).rewrite(raw.decode("utf-8"), was.decode("utf-8", "replace") if was else None).encode("utf-8")
    except UnicodeDecodeError:
        return raw


def _prompt_held(L: Ledger, job: dict, raw: bytes, was: bytes | None) -> bytes:
    """A prompt as this world stores it: a line of its scene that it has somebody say is the line's mark (said.in_prompt)."""
    try:
        text = said_.in_prompt(raw.decode("utf-8"), cut.job_of(L.data, job["id"])[0])
    except UnicodeDecodeError:
        return raw
    return as_held(L, text.encode("utf-8"), was)


# ----------------------------------------------------------------------------- the script and its lines (core/said.py)
def _script_bytes(L: Ledger, entry: dict) -> bytes | None:
    """What the file of a version of the script holds; None when it is not there, not this world's or no text."""
    try:
        at = files_.named(L.dir, entry.get("path"))
        raw = at.file.read_bytes() if isinstance(at, files_.WorldPath) and at.file.suffix.lower() == ".md" else None
        return raw if raw is None or raw.decode("utf-8") is not None else None
    except (OSError, UnicodeDecodeError, files_.NotAPath):
        return None


def script_raw(L: Ledger, film: dict, entry: dict | None) -> bytes | None:
    """The same, with the marks it gets at the next save."""
    if entry is None:
        return None
    found = next((m["now"] for m in L.unmarked if (m["film"], m["v"], m["path"]) == (film["id"], entry["v"], entry.get("path"))), None)
    return found if found is not None and not entry.get("said") else _script_bytes(L, entry)


def _speaks(L: Ledger):
    return lambda who: who == NARRATOR or who in (L.data["bible"].get("cast") or {})


def _left(L: Ledger, left: list[tuple]) -> None:
    for sid, lid in left:
        ln = find_line(find_scene(L.data, sid), lid, gone=True)
        print(f"notice: {ln['who']}: \"{names_.short(ln['text'])}\" is not in the script any more, so it is out of scene {sid}. It is kept with "
              "its recording and time, and is back with a script that has it")


def _script_read(L: Ledger, film: dict, entry: dict, raw: bytes, was: bytes | None) -> bytes:
    """A script's words are read into rows. Returns what its file is to hold."""
    new, left = said_.read_in(L.data, film, entry, raw, was, _speaks(L))
    _left(L, left)
    if was is not None:  # the lines of the text that stay keep what was settled in them
        was = idents.SAID.sub(lambda m: m[0].replace(f"/{m[3]}/", f"/{entry['v']}/", 1) if m[3] else m[0], was.decode("utf-8", "replace")).encode("utf-8")
    return as_held(L, new, was)


def _script_new(L: Ledger, film: dict, entry: dict, raw: bytes) -> bytes:
    """The words of a new version of the script, before it is registered: as its file is to hold them. entry: its number; what is noted on it is added."""
    cur = said_.in_use(film)
    was = script_raw(L, film, cur)
    if was is not None:
        said_.keep(L.data, film, cur, was)
    return _script_read(L, film, entry, raw, was)


def _script_wrote(entry: dict, raw: bytes, new: bytes) -> list[tuple[str, bytes]]:
    """Its file holds the same words in another way now."""
    if new == raw:
        return []
    said_.took(entry, new)
    entry["said"] = True
    return [(entry["path"], new)]


def _script_use(L: Ledger, film: dict, entry: dict | None, before: str | None) -> list[tuple[str, bytes]]:
    """Another version of the script is in use (before: the one until now): that one keeps what its lines said, and this one's lines are the rows. Returns
    the files to write."""
    old = next((x for x in said_.slot(film)["versions"] if x.get("v") == before), None)
    was = script_raw(L, film, old)
    if was is not None:
        said_.keep(L.data, film, old, was)
    raw = script_raw(L, film, entry)
    if raw is None:
        return []
    if entry.get("said"):
        _left(L, said_.put_in(L.data, film, entry, raw, was))
        return []
    new = _script_read(L, film, entry, raw, was)
    return _script_wrote(entry, raw, new)


def _script_binds(L: Ledger, sc: dict) -> list[tuple[str, bytes]]:
    """A line of the scene says what the script in use has typed there: it is that line. Returns the files to write."""
    film = next((f for f in L.data.get("films") or [] if f["id"] == sc.get("film")), None)
    cur = film and said_.in_use(film)
    raw = script_raw(L, film, cur) if cur else None
    if raw is None or (new := said_.bind(L.data, film, raw)) == raw:
        return []
    return _script_wrote(cur, raw, as_held(L, new, raw))


def script_has(L: Ledger, sc: dict) -> list[tuple[str, bytes]]:
    """A scene came into the ledger: what the script in use has said in it are its rows. Returns the files to write."""
    film = next((f for f in L.data.get("films") or [] if f["id"] == sc.get("film")), None)
    cur = film and said_.in_use(film)
    raw = script_raw(L, film, cur) if cur else None
    if raw is None:
        return []
    new = said_.scene_comes(L.data, film, sc, raw, _speaks(L))
    return _script_wrote(cur, raw, as_held(L, new, raw)) if new != raw else []


def _before(L: Ledger, obj: dict, kind: str, entry: dict | None = None) -> bytes | None:
    """The stored words of the version that a new one (entry) follows; None when there is none to read."""
    sl = slot("scene" if kind in ("beats", "plan") else "job" if kind == "prompt" else PROJECT if obj is L.data else "film", obj, kind)
    was = next((x for x in reversed(sl["versions"]) if x is not entry and x.get("path")), None)
    try:
        return files_.stored(files_.named(L.dir, was["path"])) if was else None
    except (OSError, files_.Outside, files_.NotAPath):
        return None


def prompt_brought_in(L: Ledger, obj: dict, kind: str, entry: dict) -> Path | None:
    """A prompt registered from a file outside the world: its copy in the job's folder, which the entry then names (never
    over a file that is there). None: nothing to copy. The file it came from stays as it is."""
    if kind != "prompt" or in_world(L, entry["path"]):
        return None
    words = _prompt_held(L, obj, abs_path(L, entry["path"]).read_bytes(), _before(L, obj, kind, entry))
    n = vnum(entry["v"])
    copy = files_.new_named(L.dir / "jobs" / obj["id"], "prompt" if n == 1 else f"prompt_v{n}", ".txt", words, nth=2)
    entry.update(path=store_path(L, copy), sha1=hashlib.sha1(words).hexdigest(), bytes=len(words))
    return copy


def save_or_drop(L: Ledger, copy: Path | None, *events: str, writes=()) -> None:
    """L.save; a prompt's copy does not stay when the ledger could not be saved."""
    try:
        L.save(*events, writes=writes)
    except BaseException:
        if copy:
            copy.unlink(missing_ok=True)
        raise


def _register(L: Ledger, a, kind_type: str, obj: dict, kind: str):
    sl, raw, script = slot(kind_type, obj, kind), None, kind == "script" and kind_type == "film"
    noted = {"v": f"v{next_vnum(sl)}"}

    def held_(words: bytes) -> bytes:
        if script:
            return _script_new(L, obj, noted, words)
        return (_prompt_held(L, obj, words, _before(L, obj, kind)) if kind == "prompt" else as_held(L, words, _before(L, obj, kind)))
    if a.path == WORDS_FROM_CALL:
        if kind not in TEXT_KINDS:
            raise refusal(f"Only the words of a text are given with the call ({', '.join(TEXT_KINDS)}); any other version is a file.")
        raw, n = held_(called_words().encode("utf-8")), next_vnum(sl)
        while (f := L.dir.resolve() / words_path(kind, n, obj["id"] if kind_type != PROJECT else None)).exists():
            n += 1  # a file that is there is never written over, registered or not
    else:
        f = need_version(L, kind, a.path)
        check_turn_file(L, kind, f)
        not_over_kept(L, f)
        script = script and f.suffix.lower() == ".md" and f.is_file() and files_.inside(L.dir, f)
        if kind in TEXT_KINDS and f.is_file() and files_.inside(L.dir, f) and (held := held_(was := f.read_bytes())) != was:
            raw = held
    if kind_type in (PROJECT, "film") and kind in FILM_KINDS + ("song",) and f.suffix.lower() != ".md":
        raise UserError(f"a {kind} version is one markdown file (.md): {f.name}")
    inputs, was, before = previs_inputs(L, kind, f), rows_.of(obj) if kind == "beats" else [], sl.get("current")
    entry = new_version(L, sl, f, note=a.note, parent=getattr(a, "parent", None), raw=raw)
    if kind == "board":
        rough_stills.told_of(L.data, entry)
    copy = prompt_brought_in(L, obj, kind, entry) if raw is None else None
    if script:
        entry.update(noted)
    if a.note and PANEL_MARK in os.environ:  # a desk turn wrote this note: never shown as the director's
        entry["note_by"] = actor()
    looked_up(a, entry)
    if inputs:
        entry["inputs"] = inputs
    events = [f"{oid(obj)} {kind} {entry['v']} registered: {entry['path']}" + (f" ({a.note})" if a.note else "")
              + (f"; {ref_line(entry)}" if inputs else "")]
    tr = plan_track(f, raw) if kind == "plan" else None
    if tr:
        entry["track"] = tr
    if kind == "plan":
        events += use_plan(L, obj, entry, before, raw, model.HAND if actor() == "director" and len(sl["versions"]) > 1 else model.AI)
    if kind == "beats":
        _beats_come(L, obj, entry, raw or f.read_bytes(), was, getattr(a, "rows", None))
    if kind == "prompt":  # what it was written from, so that a later change of any of it is known by name
        entry["brief"] = model.World(sys.modules[__name__], L).job(obj["id"]).to_brief(idents.said_in(raw or _before(L, obj, kind) or b"")).marks()
        entry["for"] = obj.get("target")
    if getattr(a, "from_below", False):
        sources.written_from_below(L.data, kind, obj, entry)
    save_or_drop(L, copy, *events, writes=[(entry["path"], raw)] if raw is not None else [])
    print(f"{oid(obj)} {kind} {entry['v']} registered, now in use: {entry['path']}" + (f"; track {tr}" if tr else "")
          + (f"; {ref_line(entry)}" if inputs else ""))


def beats_in(L: Ledger, raw: bytes, data: dict) -> list[str]:
    """The beats of a text as its file has it: their lines without the numbers, told in the names of now. How each stands in the file is kept
    beside them (L.marks), so that they are stored so too."""
    text, held = (x.decode("utf-8-sig", "replace").replace("\r\n", "\n") for x in (idents.spelled(raw, data), raw))
    out, lines = [], held.split("\n")
    for _, start, end, said in assumed.beat_lines(text, beats_check()):
        out.append(said)
        first = beats_check().BEAT_LINE.match(lines[start])
        if first:
            now_, was = rows_.row(said), rows_.row(" ".join([first[2], *lines[start + 1:end]]))
            L.marks |= {now_[k]: was[k] for k in ("text", "why") if k in now_ and k in was}
    return out


def _beats_file(L: Ledger, data: dict, entry: dict) -> list[str] | None:
    """beats_in of a version's file; None when it cannot be read."""
    try:
        return beats_in(L, files_.stored(files_.named(L.dir, entry.get("path"))), data)
    except (OSError, files_.Outside, files_.NotAPath):
        return None


def _beats_come(L: Ledger, sc: dict, entry: dict, raw: bytes, was: list[dict], spec: str | None) -> None:
    """The text of a new beats version is read into its rows, once. was: those of the list it follows; spec: whose each beat is
    (b01,-,b02; - a new one), where the press knows."""
    words, ids = beats_in(L, raw, L.data), None
    if spec is not None:
        ids = [None if x.strip() == "-" else x.strip() for x in spec.split(",")]
        known = [x for x in ids if x]
        if len(ids) != len(words) or len(set(known)) < len(known) or not set(known) <= {r["id"] for r in was}:
            raise refusal("The beats named are not those of the text. Look again.")
    rows_.read_in(sc, entry, words, was, ids)
    rows_.take_numbers(sc)


def cmd_plan(a):
    L = Ledger(a.project).load()
    sc = find_scene(L.data, a.sid)
    if a.op == "print":
        return _print_plan(L, sc, a.path, a.to)
    if a.path is None or a.to is not None:
        raise refusal("Name the plan's file to add it.", f"fp plan {L.cli} {sc['id']} add <plan.md>")
    _register(L, a, "scene", sc, "plan")


def _print_plan(L: Ledger, sc: dict, v: str | None, to: str | None):
    """fp plan <p> <sid> print [vN] [--to FILE]: plan_words, for a tool that needs a file. The ledger is not written, and no version's file is."""
    sl = slot("scene", sc, "plan")
    entry = get_version(sl, norm_v(v)) if v else current(sl)
    if entry is None:
        raise refusal(f"{sc['id']} has no shot plan in use.")
    try:
        text = plan_words(L, sc, entry)
    except (OSError, files_.Outside, files_.NotAPath):
        raise refusal(f"The file of plan {entry['v']} is missing: {entry['path']}")
    if to is None:
        print(text, end="" if text.endswith("\n") else "\n")
        return
    f = Path(to).resolve()
    if any(x.get("path") and abs_path(L, str(x["path"])).resolve() == f for _, sl in slots_of(L.data) if isinstance(sl, dict) for x in sl.get("versions") or []):
        raise refusal("That file is a version's own. Name another one.")
    f.parent.mkdir(parents=True, exist_ok=True)
    files_.swap_in(f, text.encode("utf-8"))
    print(f"plan {entry['v']} of {sc['id']}, as its shots are now: {posix(f)}")


def cmd_art(a):
    L = Ledger(a.project).load()
    kind_type, obj, sc = resolve_scope(L.data, a.scope)
    kind_type, obj = scope_owner(L.data, a, kind_type, obj, a.kind)
    if a.file is not None and a.op != "amend":
        raise refusal("A text file is named only when a version is edited in place.")
    if a.base is not None and a.op != "amend":
        raise refusal("The text a version held before is named only when it is edited in place.")
    if a.rows is not None and not (a.op == "add" and a.kind == "beats"):
        raise refusal("Whose each beat is, is said only when a beats list is added.")
    if a.from_below and not (a.op == "add" and (a.kind == "beats" or a.kind == "script" and kind_type == "film")):
        raise refusal("Only a script or a beats list that is added is written from what stands below it.")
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
    _register(L, a, kind_type, obj, a.kind)


def _retire(L: Ledger, a, kind_type: str, obj: dict, kind: str):
    """Take a version out of use as history: verdict `retired` (the old one kept in `retired_from`); a note may say why.
    A retired version in use hands over to the newest one that is not history."""
    if a.parent:
        raise refusal("A parent version applies when a version is added, not when it is retired.")
    sl = slot(kind_type, obj, kind)
    entry = get_version(sl, norm_v(a.path))
    if entry.get("verdict") == "retired":
        raise UserError(f"{oid(obj)} {kind} {entry['v']} is already retired")
    entry["retired_from"], writes = entry.get("verdict"), []
    entry["verdict"] = "retired"
    events = [f"{oid(obj)} {kind} {entry['v']} retired (was {entry['retired_from']})" + (f": {a.note}" if a.note else "")]
    if a.note:
        add_note(entry, a.note, None, writer())
    if sl.get("current") == entry["v"]:
        live = [x for x in sl["versions"] if x.get("verdict") not in ("retired", "rejected")]
        sl["current"] = max(live, key=lambda x: vnum(x["v"]))["v"] if live else None
        if kind == "plan" and live:
            events += use_plan(L, obj, current(sl), entry["v"])
        elif kind == "plan":
            rows_.leave(obj, entry["v"])
        if kind == "beats":
            rows_.take_numbers(obj)
        if kind == "script" and kind_type == "film":
            writes = _script_use(L, obj, current(sl), entry["v"])
    L.save(*events, writes=writes)
    print(f"{oid(obj)} {kind} {entry['v']} retired; in use: {sl['current'] or 'none'}")


CHANGED_SINCE = "This version changed since you opened it; reopen it."


SHOW_PART = 20_000  # characters of a text a desk turn is shown at once: under fp_mcp.MAX_OUT, so nothing is cut


def _show(L: Ledger, sl: dict, kind: str, v: str, rest: str | None = None):
    """A text version's words under the mark that names them: what an edit in place gives back as its --base. A desk turn
    gets a long text in parts, each ending with the mark that asks for the next, and the base only with the last: it
    rewrites a text it has read whole, and one that changed between two parts is read again."""
    entry = get_version(sl, norm_v(v))
    at = files_.named(L.dir, entry["path"])
    if at.file.suffix.lower() not in (".md", ".txt"):
        raise UserError(f"{kind} {entry['v']} is not a text")
    if isinstance(at, files_.WorldPath) and not at.file.is_file():
        raise UserError(f"the file of {kind} {entry['v']} is missing: {entry['path']}")
    raw = plan_at(L, at.file).encode("utf-8") if kind == "plan" else files_.words(at, L.data)
    sha, words = hashlib.sha1(raw).hexdigest(), _utf8(raw, f"the file of {kind} {entry['v']}")
    parts, about = [], " ".join(filter(None, (kind, entry["v"], mark_of(entry, entry is current(sl))))) + f": {entry['path']}"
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
        raise refusal("Only the idea, the script and the song brief are edited in place or removed; for any "
                      "other text, register a new version or retire this one.")


def check_amend(L: Ledger, kind: str, sl: dict, v: str) -> None:
    """A version whose words may be written over in its own file: the current one, not history, its file there, inside
    the project and named by nothing else."""
    check_text_kind(kind)
    entry = get_version(sl, v)
    if entry.get("verdict") == "retired":
        raise UserError(f"{kind} {v} is retired: history is not edited")
    if v != sl.get("current"):
        raise UserError(f"only the current version is edited in place (current {sl.get('current') or '-'}): "
                        f"save {v} as a new version instead")
    target = abs_path(L, entry["path"]).resolve()
    if not files_.inside(L.dir, target):
        raise UserError(f"the file of {kind} {v} is not inside the project")
    if not target.is_file():
        raise UserError(f"the file of {kind} {v} is missing: {entry['path']}")
    if holds_a_key(target):
        raise UserError(f"{entry['path']} holds what reads as a key, so its words would not be kept: save a new version instead")
    if _in_use(L, target, _named_paths(L, but=entry)):
        raise UserError(f"another registered entry or a setting of this world names {entry['path']}, or a folder that "
                        "holds it: save a new version instead")


def older_versions(sl: dict) -> tuple[list[dict], list[dict]]:
    """The versions before the current one as `remove older` takes them: (those that go, those the director kept, which stay)."""
    cur = sl.get("current")
    before = [x for x in sl["versions"] if cur and vnum(x["v"]) < vnum(cur)]
    return [x for x in before if x.get("verdict") not in KEEP_MARKS], [x for x in before if x.get("verdict") in KEEP_MARKS]


def check_remove(kind: str, sl: dict, gone: list[dict], every: bool, kept: list[dict] = ()) -> None:
    """The versions that may be removed with their files: any but the current one, or every one there is. kept: those a removal
    of several leaves (older_versions). A revert only takes a version off the list and leaves its file, so ledger_problems has nothing to ask here."""
    check_text_kind(kind)
    if not gone and kept:
        raise refusal("Every older version is protected: nothing was removed.")
    if not gone:
        raise UserError("nothing to remove")
    if not every and any(x["v"] == sl.get("current") for x in gone):
        raise UserError(f"{kind} {sl['current']} is the current version: it is not removed")


def _text_versions(a, kind_type: str, obj: dict, kind: str) -> dict:
    """The slot an edit in place or a removal is about."""
    check_text_kind(kind)
    if a.parent:
        raise refusal("A parent version applies when a version is added.")
    return slot(kind_type, obj, kind)


# keys of the ledger that hold words, names or ids: a lone word under one of them (a flag on the item `story`, a film
# titled Story) is not the folder of that name. Under any other key it is taken for a folder, so a file is kept rather
# than deleted. A string with a slash, or one that is the file itself, is a path under every key.
WORD_KEYS = {*model.ACTING, "blocking", "driver", "duration_s", "lens", "range_s", "staging", "tone", "value", "about", "action", "added", "angle", "background", "beat", "beats", "by", "cast", "cause", "colour", "cut_out",
             "film", "grade", "height", "id", "injuries", "injuries_why", "intent", "item", "kind", "label", "location",
             "locations", "mode", "model", "move", "name", "note", "owner", "project", "prompt", "props", "props_why",
             "purpose", "role", "route", "said", "scene_props",
             "scene_props_why", "scenes", "shots", "size", "source", "state", "status", "surface", "tags", "target", "text", "time", "time_why", "title",
             "track", "verdict", "wardrobe", "wardrobe_why", "what", "who", "why", "words"}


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
        os.path.normcase(str(p)) in named[1] for p in f.parents if p != root and files_.inside(root, p))


def _utf8(raw: bytes, what: str) -> str:
    """A text file's words, without a byte order mark and with one kind of line end."""
    try:
        return raw.decode("utf-8-sig").replace("\r\n", "\n")
    except UnicodeDecodeError:
        raise UserError(f"{what} is not UTF-8 text")


WORDS_FROM_CALL = "-"  # in place of a file: the words come with the command (standard input)
WORDS_MAX = 200_000


TEXT_KINDS = ("story", "script", "song", "beats", "plan", "prompt")  # the versions that are words
# all a desk turn's own file tools write in a world, never a version (check_turn_file): its notes, and its copy of the campaign
# file, whose other lines must stay as they are (sessions.py; a copy changed after it was handed in is not written)
TURN_FILES = ("notes.md", "notes/**/*.md", "sessions/*/campaign_*.md")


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
            f == (L.dir / "notes.md").resolve() or files_.inside(L.dir / "notes", f) or files_.inside(L.dir / sessions.FOLDER, f)):
        raise refusal("A turn gives the words of a new version with the call itself, not as one of its notes.",
                      f"fp art {L.cli} SCOPE {kind} add {WORDS_FROM_CALL}   (the words in `text`)")


def _amend(L: Ledger, a, kind_type: str, obj: dict, kind: str):
    """Write new words over the file of the version in use (Ledger.save keeps the old ones). A file they come from is read
    and left, whoever wrote it. A desk turn never writes over a version the director kept (panel_refusal says the same
    before the lock)."""
    sl = _text_versions(a, kind_type, obj, kind)
    if a.file is None:
        raise refusal("Editing in place needs the version and the file that holds the new text.",
                      f"fp art {L.cli} SCOPE {kind} amend vN FILE   ({WORDS_FROM_CALL}: the words come with the command)")
    entry = get_version(sl, norm_v(a.path))
    v, who, was = entry["v"], actor(), entry.get("verdict")
    check_amend(L, kind, sl, v)
    if PANEL_MARK in os.environ and was in KEEP_MARKS:
        raise refusal(f"The director kept {v}: a turn does not write over it. Write a new version.")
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
        if not files_.inside(L.dir, source):
            raise UserError("the file with the new text must be inside the project")
        new = source.read_bytes()
    script, read = kind == "script" and kind_type == "film", False
    if a.base is not None and a.base.strip().lower() != hashlib.sha1(idents.spelled(old, L.data)).hexdigest():  # the file's own words, not
        raise refusal(CHANGED_SINCE)  # what is registered: a file can be written over without the ledger knowing
    if not script:
        new = as_held(L, new, old)
    elif idents.spelled(new, L.data) != idents.spelled(old, L.data) and new.strip():
        new, read = _script_read(L, obj, entry, new, script_raw(L, obj, entry)), True
    old_sha, new_sha = (hashlib.sha1(x).hexdigest() for x in (old, new))
    words = _utf8(new, "the new text")
    if not words.strip():
        raise UserError("the new text is empty")
    if words == _utf8(old, f"the file of {kind} {v}") and not read:  # the words of a line stand on its row
        raise UserError("nothing changed")
    entry["sha1"], entry["bytes"] = new_sha, len(new)
    if new != old:  # else only a line's words, which stand on its row
        entry.pop("typed", None)
        entry["edited"], entry["edited_by"] = now(), who
    looked_up(a, entry)
    if was == "rejected":
        entry["verdict"] = "pending"
    if a.note:
        add_note(entry, a.note, None, who)
    L.save(f"{oid(obj)} {kind} {v} amended by {who} (sha1 {old_sha[:8]} -> {new_sha[:8]}, "
           f"{len(old)} -> {len(new)} bytes): {entry['path']}", writes=[(entry["path"], new)] if new != old else [])
    print(f"{oid(obj)} {kind} {v} amended: {entry['path']}")


KEPT = ("still used elsewhere", "outside the project", "it could not be deleted",  # why a removed version's file stays
        "it reads as a key, so no copy of it is made")
KEPT_LINE = re.compile(rf"kept (v\d+) \(({'|'.join(KEPT)})\): (.+)")  # one stdout line per file kept; the desk reads it


def _remove(L: Ledger, a, kind_type: str, obj: dict, kind: str):
    """Take versions out of the ledger and delete their files, which the save copies to the backups first: with no copy
    nothing goes. The current version stays, unless all of them go. A file that stays is said, with why (KEPT_LINE)."""
    sl = _text_versions(a, kind_type, obj, kind)
    if a.note:
        raise refusal("A removed version takes no note.")
    cur = sl.get("current")
    expect = None if a.expect is None else {norm_v(x) for x in a.expect.split(",") if x.strip()}
    stay = []
    if a.path == "older":
        gone, stay = older_versions(sl)
    else:
        gone = list(sl["versions"]) if a.path == "all" else [get_version(sl, norm_v(a.path))]
    check_remove(kind, sl, gone, a.path == "all", stay)
    if expect is not None and expect != {x["v"] for x in gone}:
        raise refusal("The versions changed since this was shown; look again.")
    sl["versions"] = [x for x in sl["versions"] if x not in gone]
    if a.path == "all":
        sl["current"] = None
    number_gone(sl, max(vnum(x["v"]) for x in gone))
    named = _named_paths(L)
    L.save(*(f"{oid(obj)} {kind} {x['v']} removed by {actor()}"
             f"{' (was kept)' if x.get('verdict') in KEEP_MARKS else ''}: {x.get('path')}" for x in gone),
           deletes=[x["path"] for x in gone if x.get("path") and not _stays(L, abs_path(L, x["path"]).resolve(), named)])
    for x in gone:
        print(f"{oid(obj)} {kind} {x['v']} removed")
        why = _delete_file(L, abs_path(L, x["path"]).resolve(), named) if x.get("path") else None
        if why:
            print(f"kept {x['v']} ({why}): {x['path']}")
    if stay:
        print(f"{oid(obj)} {kind} {', '.join(x['v'] for x in stay)} not removed: protected by the director")


def _stays(L: Ledger, f: Path, named: tuple[set[str], set[str]]) -> str | None:
    """Why a removed version's file is not deleted (one of KEPT), None when it is."""
    if not files_.inside(L.dir, f):
        return KEPT[1]
    if f == L.path.resolve() or _in_use(L, f, named):
        return KEPT[0]
    return KEPT[3] if holds_a_key(f) else None  # the ledger names it, so its name alone is no reason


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


def positive(seconds: float) -> float:
    if seconds <= 0:
        raise refusal("A shot is longer than 0 s.")
    return seconds


def new_shot(shot_id: str) -> dict:
    return {"id": shot_id, "range_s": None, "beat": None, "size": None, "angle": None, "move": None,
            "location": None, "cast": [], "action": None, "cut_out": None, "keyframe_candidate": False,
            "artifacts": {"board": empty_slot(), "paint": empty_slot()}, "status": "new"}


def keep(L: Ledger, row: dict, fields: dict, who: str) -> list[str]:
    """Give an entry these properties as made by `who` (model.HAND | model.AI). What the director made by hand stays as it is
    when it is a model's turn: its keys are returned."""
    path = next((x.path for x in model.every(sys.modules[__name__], L) if x.row is row), ())
    stays = []
    for k, v in fields.items():
        if row.get(k) == v:
            continue
        if who == model.AI and (model.maker(row, k) or model.told_by(L).get((*path, k))) == model.HAND:
            stays.append(k)
            continue
        row[k] = v
        model.mark(row, [k], who)
        L.made.add((id(row), k))
    return stays


def _plan_file(L: Ledger, data: dict, entry: dict) -> dict | bool | None:
    """What a plan version's file says, as rows_.migrate_plans reads it."""
    try:
        text = files_.text(files_.named(L.dir, entry.get("path")), "replace", data)
    except (OSError, files_.Outside, files_.NotAPath):
        return None
    try:
        return {"scene": model.of_plan(text)[0], "shots": {r["nn"]: r["fields"] for r in parse_plan_shots(text)[0]}}
    except UserError:
        return False


def _plans_in(L: Ledger, data: dict) -> list[str]:
    """rows_.migrate_plans over this data, which need not be the ledger's own."""
    view, me = copy.copy(L), sys.modules[__name__]
    view.data, view.makers = data, None
    return rows_.migrate_plans(data, lambda entry: _plan_file(L, data, entry), new_shot, lambda sc: casting.who_in(me, view, sc), lambda: naming._marks(me, view))


def plan_words(L: Ledger, sc: dict, entry: dict) -> str:
    """A version of the shot plan as text: its file, saying what its rows say. Those of the version in use are the shots themselves, so it never
    says something else than they do. One whose text was not read into rows is its file."""
    text, mine = files_.text(files_.named(L.dir, entry["path"]), "replace", L.data), entry is current(slot("scene", sc, "plan"))
    held = rows_.kept(sc) if mine else entry.get("rows")
    if not entry.get("read") or not held:
        return text
    bc, beats, structure = beats_check(), rows_.of(sc, held["beats"]), None
    if beats and (new := rows_.printed(text, beats, assumed.beat_lines(text, bc))) != text:
        text, of = new, get_version(slot("scene", sc, "beats"), held["beats"])
        with contextlib.suppress(OSError, files_.Outside, files_.NotAPath):
            structure = files_.text(files_.named(L.dir, of["path"]), "replace", L.data)
    shots, more = list(held["shots"].items()), {}
    if mine:
        at = {rows_.short(sc, sh): sh for sh in sc["shots"]}
        known, noted = list(L.data["bible"].get("cast") or {}), model.of_plan(text)[1]
        said = casting.finder(known, text)
        more = {"track": sc["track"] if sc.get("track") in TRACKS else None,
                "places": list(dict.fromkeys(p for nn, _ in shots if (p := guises.place_of(sc, at[nn])))),
                "names": {nn: f["cast"] for nn, f in shots if model.maker(at[nn], "cast") == model.HAND and f.get("cast")
                          and set(said((noted.get(nn) or {}).get("names", ""))) != set(f["cast"])}}
    return plan_.printed(text, held["scene"], shots, {nn: bc._spans(rows_.numbers(sc, f.get("beats"), held["beats"])) for nn, f in shots}, structure, **more)


def plan_at(L: Ledger, path) -> str | None:
    """plan_words of the version whose file is at a path; None when it is no plan's."""
    f = Path(path).resolve()
    return next((plan_words(L, sc, x) for sc in L.data["scenes"] for x in slot("scene", sc, "plan")["versions"]
                 if x.get("path") and abs_path(L, str(x["path"])).resolve() == f), None)


def _rows_back(L: Ledger, sc: dict, held: dict, was: str | None) -> list[str]:
    """A version of the plan that was in use before has its rows back on the shots and the scene, whoever made them. Returns the log events."""
    created = len(sc["shots"])
    L.made |= {(id(row), k) for row, keys in rows_.put_in(sc, held, was, new_shot) for k in keys}
    if not all("cast" in f for f in held["shots"].values()):  # read from its file, which names them in its words only
        casting.write_down(sys.modules[__name__], L, sc)
    return [f"{sc['id']}: its {len(held['shots'])} shots are the plan's ({len(sc['shots']) - created} new)", *_sent_too(L, sc)]


def _sent_too(L: Ledger, sc: dict) -> list[str]:
    return [f"{jb['id']} sends {', '.join(came)} too" for jb in sc["jobs"]
            if not cut.all_picked(L.data, sc, jb) and (came := casting.attach(sys.modules[__name__], L, sc, jb))]


def shots_from_plan(L: Ledger, sc: dict, text: str, who: str, beats: str | None = None, was: str | None = None) -> list[str]:
    """A new plan's text, read into the shots and the scene once. Returns the log events. A plan that does not pass its check changes nothing
    (use_plan has said why)."""
    try:
        rows, _ = parse_plan_shots(text)
    except UserError:
        return []
    created, stays = 0, []
    for r in rows:
        sid = f"{sc['id']}_{r['nn']}"
        shot = next((x for x in sc["shots"] if x["id"] == sid), None)
        if shot is None:
            if any(x["id"] == sid for s in L.data["scenes"] for x in s["shots"]):
                return []
            shot = new_shot(sid)
            sc["shots"].append(shot)
            created += 1
        shot.pop("beside_plan", None)
        r["fields"]["beats"] = rows_.named(r["fields"]["beats"], rows_.of(sc, beats))
        if model.maker(sc, "location") == model.HAND and not shot.get("location"):
            r["fields"].pop("location", None)  # the director's place for the scene stands
        stays += [f"{r['nn']} {k.replace('_', ' ')}" for k in keep(L, shot, r["fields"], who)]
    rows_.leave_out(sc, {r["nn"] for r in rows}, was)
    mine = {k: v for k, v in model.of_plan(text)[0].items() if k != "purpose" or not sc.get("purpose") or who == model.HAND}
    stays += [f"the scene's {k}" for k in keep(L, sc, mine, who)]
    casting.write_down(sys.modules[__name__], L, sc, text)
    sent = _sent_too(L, sc)
    if stays:
        print(f"yours, so left as they are: {', '.join(stays)}")
    return [f"{sc['id']}: its {len(rows)} shots are the plan's ({created} new)", *sent]


def cmd_from_clip(a):
    """fp from-clip <p> <film> FILE: the scenes and shots of a video of the library, as the director corrected them on the desk (clip_shots.py), in one save."""
    from film_production import clip_shots  # it loads ffmpeg's side, which no other command needs
    L = Ledger(a.project).load()
    film = find_film(L.data, a.fid)
    try:
        plan = json.loads(Path(a.file).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        raise UserError("the list of scenes and shots could not be read") from None
    try:
        clip_shots.build(sys.modules[__name__], L, film, plan)
    except clip_shots.No as exc:
        raise UserError(str(exc)) from None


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
    stays = []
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
        if model.maker(sc, "location") == model.HAND and not shot.get("location"):
            r["fields"].pop("location", None)  # the director's place for the scene stands
        if "beats" in r["fields"]:
            r["fields"]["beats"] = rows_.named(r["fields"]["beats"], rows_.of(sc))
        stays += [f"{r['nn']} {k.replace('_', ' ')}" for k in keep(L, shot, r["fields"], model.AI)]
        if r["nn"] in boards:
            sl = slot("shot", shot, "board")
            sha = facts(boards[r["nn"]])[0]
            if any(x.get("sha1") == sha for x in sl["versions"]):
                continue
            note = f"shotlist import: {store_path(L, src)}" if not sl["versions"] else "re-import: board file changed"
            new_version(L, sl, boards[r["nn"]], note=note)
            registered += 1
    me = sys.modules[__name__]
    casting.write_down(me, L, sc)
    sent = [f"{jb['id']} sends {', '.join(came)} too" for jb in sc["jobs"]
            if not cut.all_picked(L.data, sc, jb) and (came := casting.attach(me, L, sc, jb))]
    L.save("; ".join([f"shots import {sc['id']}: {created} new, {updated} updated, {registered} boards registered "
                      f"from {store_path(L, src)}", *sent]))
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    if stays:
        print(f"yours, so left as they are: {', '.join(stays)}")
    print(f"{sc['id']}: {created} shots new, {updated} updated, {registered} boards registered")


def own(L: Ledger, row: dict, keys) -> None:
    """These properties were just written by this command's actor: the director's are made by hand, and stay so when a model
    writes them on the director's word."""
    for k in keys:
        if actor() == "director" or model.maker(row, k) != model.HAND:
            model.mark(row, [k], model.HAND if actor() == "director" else model.AI)
        L.made.add((id(row), k))


def check_hand(L: Ledger, a, row: dict | None, what: str, keys) -> None:
    """A model changes what the director made by hand only on their word (--asked)."""
    if actor() == "director" or getattr(a, "asked", False) or row is None:
        return
    path = next((x.path for x in model.every(sys.modules[__name__], L) if x.row is row), ())
    keys = [k for k in keys if getattr(a, k, None) is None or str(getattr(a, k)) != str(row.get(k))]  # the same words change nothing
    mine = [k for k in keys if (model.maker(row, k) or model.told_by(L).get((*path, k))) == model.HAND]
    if mine:
        raise refusal(f"The {', '.join(k.replace('_', ' ') for k in mine)} of {what} {'were' if len(mine) > 1 else 'was'} set by the "
                      "director. Say what you would change and why; change it only when they ask for it in this conversation.",
                      "with their word: the same command and --asked")


def cmd_made(a):
    """fp made <item>: who made each property. fp made <item> <property,...> hand|ai: the director keeps it, or gives it to the
    model. item: scene:, shot:, job:, cast:, location:."""
    L = Ledger(a.project).load()
    x = model.World(sys.modules[__name__], L).item(a.item)
    if x is None:
        raise UserError(f"nothing in this world is called {a.item}")
    if a.keys is None:
        if a.json:
            print(json.dumps({"item": a.item, "made": x.makers()}, ensure_ascii=False))
        for k, label, _ in () if a.json else x.PROPS:
            print(f"{label}: {x.words(k) or '-'}  [{x.by(k) or 'nobody yet'}]")
        return 0
    keys = name_list(a.keys)
    can = (*x.keys(), *getattr(x, "SETTINGS", ()))
    if a.by is None or not keys or any(k not in can for k in keys):
        raise refusal(f"Name the property and who makes it: {', '.join(can)}; hand or ai.", f"fp made {L.cli} {a.item} size hand")
    if actor() != "director" and a.by == model.AI and not a.asked:
        raise refusal("Only the director gives a property of theirs to the model.", "with their word: the same command and --asked")
    for k in keys:  # one that was read from the plan until now is kept on the object from here
        if x.row.get(k) in (None, "", []) and k != "range_s" and x.value(k) not in (None, "", []):
            x.row[k] = x.value(k)
    model.mark(x.row, keys, a.by)
    L.made |= {(id(x.row), k) for k in keys}
    said = f"{a.item}: {', '.join(keys)} {'is kept as the director set it' if a.by == model.HAND else 'may be reworked by the model'}"
    L.save(said)
    print(said)
    return 0


def cmd_brief(a):
    """fp brief <item>: what is known of a scene, a shot, a job, a cast member or a place and of everything it points to; of a
    job, also what its prompt must hold."""
    L = Ledger(a.project).load()
    w = model.World(sys.modules[__name__], L)
    x = w.item(a.item) or w.shot(a.item) or w.job(a.item) or w.item(f"scene:{a.item}")
    if x is None:
        raise UserError(f"nothing in this world is called {a.item}")
    if a.json:
        print(json.dumps({**x.to_brief().as_json(), "unsaid": x.gaps()["unsaid"] if isinstance(x, model.Job) else []}, indent=2, ensure_ascii=False))
    else:
        print(x.to_prompt() if isinstance(x, model.Job) else x.to_brief().text(), end="")
    return 0


def _picture_off(L: Ledger, shot: dict) -> int:
    """fp shot picture-remove: no picture of its own is in use any more. Its versions, their files and the library stay."""
    sl = slot("shot", shot, "board")
    entry = current(sl)
    if entry is None:
        raise refusal("This shot has no picture of its own.")
    if PANEL_MARK in os.environ and entry.get("verdict") in KEEP_MARKS:
        raise refusal(f"The director kept {entry['v']}, the picture of this shot: a turn does not take it off.")
    at = abs_path(L, entry["path"]).resolve()
    for e in library_of(L.data):
        if shelf.path(e) and abs_path(L, shelf.path(e)).resolve() == at:
            check_unlocked("library", e["id"], e)
    sl["current"] = None
    L.save(f"{shot['id']} board {entry['v']} out of use")
    print(f"{shot['id']} board {entry['v']} out of use: the shot has no picture of its own")
    return 0


def cmd_shot(a):
    L = Ledger(a.project).load()
    sc = find_scene(L.data, a.sid)
    shot = next((x for x in sc["shots"] if x["id"] == a.shot_id), None)
    if a.op != "add" and shot is None:
        raise UserError(f"scene {sc['id']} has no shot {a.shot_id}")
    if a.prompt is not None and a.op != "picture-want":
        raise refusal("A prompt is given when a shot's picture is wanted.", f"fp shot {L.cli} {sc['id']} picture-want {a.shot_id} --prompt T")
    if a.op == "remove":
        return things.remove_shot(sys.modules[__name__], L, sc, shot)
    if a.op == "picture-remove":
        return _picture_off(L, shot)
    if a.op == "picture-want":
        return rough_stills.cmd_want(sys.modules[__name__], L, sc, shot, a.prompt)
    if a.op == "copy":
        return things.copy_shot(sys.modules[__name__], L, sc, shot)
    if a.op == "add":
        check_id(L.data, a.shot_id, "shot", sc)
        if a.after is not None:
            prev = next((x for x in clock.timed(sc) if x["id"] == a.after), None)
            if prev is None:
                raise refusal("The shot it would come after is not in this scene, or has no time.")
            end, span = prev["range_s"][1], positive(a.length if a.length is not None else clock.NEW_S)
            clock.place(sc, clock.later(sc, end, span, a.after), cuts.sounds(L.data, sc))
            a.range = [end, end + span]
        if a.range is None:
            raise UserError(f"Shot {a.shot_id} needs a time range (where it starts and ends in seconds) to be added.\n"
                            f"fp shot {L.cli} {sc['id']} add {a.shot_id} --range A B")
    if a.beats:
        a.beats = rows_.named(a.beats, rows_.of(sc))
    changed = []
    if a.op == "set" and (a.length is not None or a.step is not None):
        if shot not in clock.timed(sc):
            raise refusal("This shot has no time yet: give it its start and end first.")
        new = clock.grow(sc, shot["id"], positive(a.length)) if a.length is not None else clock.swap(sc, shot["id"], -1 if a.step == "earlier" else 1)
        if new is None:
            raise refusal(f"This is the {'first' if a.step == 'earlier' else 'last'} shot of the scene already.")
        ids = clock.place(sc, new, cuts.sounds(L.data, sc))
        for x in sc["shots"]:
            if x["id"] in ids:
                own(L, x, ["range_s"])
        changed.append("length" if a.length is not None else f"place, {a.step}")
    if a.range is not None:
        lo, hi = a.range
        if lo < 0 or hi < lo:
            raise refusal("The time range must start at 0 s or later and end no earlier than it starts.")
    created = shot is None
    if created:
        shot = new_shot(a.shot_id)
        plan = current(slot("scene", sc, "plan"))
        if plan:  # added by hand beside this plan: it stands with the plan's own shots until another plan is in use
            shot["beside_plan"] = plan["v"]
        sc["shots"].append(shot)
    if a.range is not None:
        shot["range_s"] = [num(lo), num(hi)]
        changed.append("range")
    check_hand(L, a, shot, "shot " + a.shot_id, [k for k in model.Shot.keys() if getattr(a, "range" if k == "range_s" else k, None) is not None])
    for key in ("name", "beat", "beats", "size", "angle", "height", "move", "location", "action", "intent", "why", "staging", "cut_out", *model.ACTING):
        if getattr(a, key) is not None:
            shot[key] = getattr(a, key) or None  # "" clears the field
            if key == "location":
                casting.in_scene(sc, [shot])
            changed.append(key)
    if a.lens is not None:
        if a.lens <= 0:
            raise refusal("The lens is a focal length in millimetres, above 0.")
        shot["lens"] = num(a.lens)
        changed.append("lens")
    if a.cast is not None:
        shot["cast"] = name_list(a.cast)
        changed.append("cast")
    if a.props is not None:
        named = list(dict.fromkeys(name_list(a.props)))
        check_named(L.data, "prop", [x for x in named if x not in guises.props_of(shot)])
        shot["props"] = named
        changed.append("props")
    if set_ := [k for k in model.Shot.keys() if getattr(a, "range" if k == "range_s" else k, None) is not None]:
        own(L, shot, set_)  # also one that is cleared: it is meant to be empty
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
    """The director's three acts on a text or picture: `keep` (a mark that says they like this version), `unkeep`, and
    `use` (go back to an earlier version, or forward again). None of them is needed for anything to go on."""
    L = Ledger(a.project).load()
    kind_type, obj, _ = resolve_scope(L.data, a.scope)
    kind_type, obj = scope_owner(L.data, a, kind_type, obj, a.kind)
    sl = slot(kind_type, obj, a.kind)
    entry = get_version(sl, norm_v(a.v))
    if a.t is not None and not a.note:
        raise UserError("--t anchors a --note; give the note too")
    v, was, said, events = entry["v"], sl.get("current"), {"keep": "kept", "unkeep": "no longer kept", "use": "in use", "unuse": "out of use"}[a.act], []
    writes: list = []
    if a.act == "unuse":
        if kind_type != "job":
            raise refusal("Only a take's prompt is taken out of use with nothing in its place; go back to another version instead.")
        if v != was:
            raise UserError(f"{oid(obj)} {a.kind} {v} is not the version in use")
        sl["current"] = None
        L.save(f"{oid(obj)} {a.kind} {v} {said}")
        print(f"{oid(obj)} {a.kind} {v} {said}: the take has no prompt until one is written")
        return
    if a.act == "use":
        if v == was:
            raise UserError(f"{oid(obj)} {a.kind} {v} is the version in use already")
        verdict = entry.get("verdict")
        if verdict == "retired":
            verdict = entry.get("retired_from")
        entry["verdict"] = "approved" if verdict in KEEP_MARKS else "pending"  # it is work again, not history
        sl["current"] = v
        said += f" (was {was or 'none'})"
        if a.kind == "plan":
            of = [x["v"] for x in slot("scene", obj, "beats")["versions"] if str(x.get("date") or "") <= str(entry.get("date") or "")]
            events = use_plan(L, obj, entry, was, beats=of[-1] if of else None)  # its numbers are those of the list it was written from
        elif a.kind == "beats":
            rows_.take_numbers(obj)
        elif a.kind == "script" and kind_type == "film":
            writes = _script_use(L, obj, entry, was)
    else:
        if a.act == "keep" and entry.get("verdict") == "approved":
            raise UserError(f"{oid(obj)} {a.kind} {v} is kept already")
        if a.act == "unkeep" and entry.get("verdict") not in KEEP_MARKS:
            raise UserError(f"{oid(obj)} {a.kind} {v} is not kept")
        entry["verdict"] = "approved" if a.act == "keep" else "pending"
    entry.pop("retired_from", None)
    if a.note:
        add_note(entry, a.note, a.t, "director")
    L.save(f"{oid(obj)} {a.kind} {v} {said}" + (f": {a.note}" if a.note else ""), *events, writes=writes)
    print(f"{oid(obj)} {a.kind} {v} {said}")


def shot_note(a, L: Ledger, kind_type: str, obj: dict) -> None:
    """A note at a moment of a shot, t seconds into it, that says what it is for (kinds.NOTE_FOR): add, change nN, remove nN. on: the blockout version it was
    written over."""
    if kind_type != "shot":
        raise refusal("A note for the blockout, the prompt or the story stands on a shot.", f"fp note {L.cli} SHOT --for {'|'.join(kinds.NOTE_FOR)} --t SEC --text ...")
    notes, (op, nid) = obj.setdefault("notes", []), a.target or ("add", None)
    note = next((n for n in notes if nid and n.get("id") == nid), None)
    if op != "add" and note is None:
        raise refusal("That note is not there any more.", f"fp note {L.cli} {obj['id']} list")
    text = None if a.text is None else free_text(a.text, "the note", ABOUT_MAX)
    if text == "" or op == "add" and text is None:
        raise refusal("The note is empty.")
    if op == "remove":
        notes.remove(note)
        said = f"removed: {note['text']}"
    elif op == "add":
        n = obj["notes_seq"] = obj.get("notes_seq", 0) + 1
        add_note(obj, text, a.t, a.by, id=f"n{n}", **{"for": a.about}, **({"on": norm_v(a.on)} if a.on else {}))
        nid, said = f"n{n}", f"by {a.by}: {text}"
    else:
        note.update({k: v for k, v in (("text", text), ("t", None if a.t is None else num(a.t)), ("for", a.about)) if v is not None})
        if a.done is not None:
            note.update(done=True) if a.done else note.pop("done", None)
        said = f"changed: {note['text']}" + ("" if a.done is None else ", done" if a.done else ", open again")
    L.save(f"note {nid} on {oid(obj)} {said}")
    print(f"note {nid} on {oid(obj)} {said}")


def list_notes(a, L: Ledger, kind_type: str, obj: dict) -> None:
    """The open notes of a scene's shots, or of one shot, in their order."""
    shots = obj["shots"] if kind_type == "scene" else [obj] if kind_type == "shot" else None
    if shots is None:
        raise refusal("Name a scene or a shot to list its notes.")
    rows = [(s, n) for s in shots for n in timed_notes(s) if a.about in (None, n["for"])]
    for s, n in rows:
        print(f"{s['id']} {n['id']}" + (f" at {num(n['t'])} s into it" if "t" in n else "") + f" [{n['for']}]: {n['text']}")
    if not rows:
        print(f"no open notes on {oid(obj)}")


def timed_notes(shot: dict, about: str | None = None) -> list[dict]:
    """A shot's open notes that say what they are for, in the order of their moments."""
    return sorted((n for n in shot.get("notes") or [] if n.get("for") and not n.get("done") and about in (None, n["for"])), key=lambda n: n.get("t") or 0)


def cmd_note(a):
    """fp note <p> SCOPE [KIND vN | take N] --text ... | SHOT --for blockout|prompt|story [--t SEC] [--on vN] --text ... | SHOT change nN [...] [--done | --open] |
    SHOT remove nN | SCENE|SHOT list [--for ...]"""
    L = Ledger(a.project).load()
    kind_type, obj, _ = resolve_scope(L.data, a.scope)
    rest = a.target
    if rest == ["list"]:
        return list_notes(a, L, kind_type, obj)
    if len(rest) == 2 and rest[0] in ("change", "remove") or a.about and not rest:
        return shot_note(a, L, kind_type, obj)
    if a.about or a.on or a.done is not None:
        raise refusal("What a note is for goes with a note on a shot.")
    if a.text is None:
        raise refusal("The note is empty.")
    kind_type, obj = scope_owner(L.data, a, kind_type, obj, rest[0] if len(rest) == 2 else None)
    if not rest:
        target, what, said = obj, oid(obj), oid(obj)
    elif len(rest) == 2 and rest[0] == "take":
        if kind_type != "job":
            raise UserError(f"{a.scope} is a {kind_type}; versions belong to takes")
        target = find_take(obj, rest[1])
        what, said = f"{oid(obj)} take {target['n']}", f"version {target['n']} of {oid(obj)}"
    elif len(rest) == 2:
        target = get_version(slot(kind_type, obj, rest[0]), norm_v(rest[1]))
        what = said = f"{oid(obj)} {rest[0]} {target['v']}"
    else:
        raise refusal("Say what the note is on: a text (its kind and version) or a video of a take (its number).",
                      f"fp note {L.cli} SCOPE [KIND vN | take N] --text ...")
    add_note(target, a.text, a.t, a.by)
    at = f" at {num(a.t)} s" if a.t is not None else ""
    L.save(f"note on {what}{at} by {a.by}: {a.text}")
    print(f"note added to {said}{at}")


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


def film_song(L: Ledger, film: dict, path: str) -> dict:
    """A film's finished song as the film holds it: one file, under every scene in step (scene_sounds)."""
    f = need_file(L, path)
    if f.suffix.lower() not in AUDIO_EXT:
        raise UserError(f"{f.name} is not a sound file ({', '.join(AUDIO_EXT)})")
    from film_production import review_run  # it imports this module
    tool = os.environ.get("FILM_FFPROBE") or shutil.which("ffprobe")
    seconds = (review_run.probe(review_run.tool_cmd(tool), f) or {}).get("duration") if tool else None
    sha, size, _ = facts(f)
    return {"path": store_path(L, f), "label": audio_label(f.stem[:AUDIO_LABEL_MAX]), "sha1": sha, "bytes": size,
            "seconds": num(round(seconds, 3)) if seconds else None, "date": now()}


def song_stays(L: Ledger, film: dict, was: dict | None) -> tuple[list[str], list[str]]:
    """What another song on the film leaves as it was: the scenes that have a song of their own, and the takes that send the file
    the song was. Nothing is listed as out of date for it: a video is held against what it was sent."""
    if not was or was.get("sha1") == (film_format.song_file(film) or {}).get("sha1"):
        return [], []
    own = [sc["id"] for sc in film_scenes(L.data, film) if any(x.get("kind") == "song" for x in cuts.sounds(L.data, sc))]
    old = {x["id"] for x in library_of(L.data) if was.get("sha1") and x.get("sha1") == was["sha1"]}
    sends = [jb["id"] for sc in film_scenes(L.data, film) for jb in sc["jobs"]
             if not jb.get("archived") and any(r.get("ref") in old for r in jb.get("refs") or [])]
    return own, sends


def song_stays_said(own: list[str], sends: list[str]) -> list[str]:
    """The same, a sentence each."""
    return ([f"{', '.join(own)} {'has a song' if len(own) == 1 else 'have songs'} of {'its' if len(own) == 1 else 'their'} own and "
             f"keep{'s' if len(own) == 1 else ''} {'it' if len(own) == 1 else 'them'}"] if own else []) + (
            [f"take{'' if len(sends) == 1 else 's'} {', '.join(sends)} still send{'s' if len(sends) == 1 else ''} the song it was"] if sends else [])


def laid_sounds(L: Ledger, sc: dict) -> list[dict]:
    """The sounds laid on a scene in the cut in use, with their times on its clock."""
    return cut.sounds(L.data, sc, sibling("cut_reel").shots_of(L, sc)[0]) if cuts.sounds(L.data, sc) else []


def scene_sounds(L: Ledger, sc: dict) -> list[dict]:
    """The sounds under a scene: those laid on it and, unless it has a song of its own, the film's song from where the
    scenes before it have brought it. That one is `film_song`: it is in the ledger once, on the film."""
    laid = laid_sounds(L, sc)
    film = next((f for f in L.data.get("films") or [] if f["id"] == sc.get("film")), None)
    song = film_format.song_file(film)
    if not song or any(x.get("kind") == "song" for x in laid):
        return laid
    before = 0.0
    for x in film_scenes(L.data, film):
        if x["id"] == sc["id"]:
            break
        before += scene_played_s(L, x)
    if song.get("seconds") and before >= song["seconds"]:
        return laid  # it has ended before this scene
    return [{"id": "song", "kind": "song", "path": song["path"], "sha1": song["sha1"], "label": song["label"], "at_s": 0,
             "in_s": num(round(before, 3)), "gain_db": song.get("gain_db") or 0, "mute": False, "film_song": True}, *laid]


def cmd_audio(a):
    L = Ledger(a.project).load()
    sc = find_scene(L.data, a.sid)
    entries, stored = laid_sounds(L, sc), cuts.sounds(L.data, sc)
    hang = lambda x, at: cut.hang(L.data, sc, sibling("cut_reel").shots_of(L, sc)[0], x, at)  # noqa: E731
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
        laid = {**entry, "id": f"{sc['id']}/{entry['id']}"}
        cuts.to_change(L.data, sc)["sounds"].append(laid)
        hang(laid, entry["at_s"])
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
    of = stored[entries.index(entry)]
    if a.op == "remove":
        cuts.take_off(L.data, sc, [of])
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
    of.update({k: entry[k] for k in ("label", "in_s", "gain_db", "mute")})
    if a.at_s is not None:
        hang(of, entry["at_s"])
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


def find_line(sc: dict, lid: str, gone: bool = False) -> dict:
    """gone: also one that left the scene (said.py)."""
    line = next((x for x in (*(sc.get("lines") or []), *(sc.get("lines_gone") or [] if gone else [])) if x["id"] == lid), None)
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


def line_sounds(data, sc: dict, lid: str) -> list[dict]:
    return [x for x in cuts.named(data, sc) if (x.get("made_from") or {}).get("line") == lid]


def sound_is_current(data, line: dict, sound: dict) -> bool:
    mf = sound.get("made_from") or {}
    return mf.get("text_sha1") == text_sha1(line["text"]) and mf.get("voice_id") == line_voice(data, line)


def line_heard(data, sc: dict, line: dict) -> bool:
    """Whether a line has its sound: its own recording, or one placed on the cut that was made from its text and voice as they are now."""
    return recordings.of(data, line) is not None or any(sound_is_current(data, line, x) for x in line_sounds(data, sc, line["id"]))


def line_counts(data, sc: dict) -> tuple[int, int]:
    """(lines, lines with a sound as they are now)."""
    lines = sc.get("lines") or []
    return len(lines), sum(1 for ln in lines if line_heard(data, sc, ln))


def next_line(sc: dict) -> int:
    """The number of the scene's next spoken line: a removed one's is never given again."""
    issued = [int(m.group(1)) for x in (*(sc.get("lines") or []), *(sc.get("lines_gone") or [])) if (m := re.fullmatch(r"l(\d+)", x["id"]))]
    return max([sc.get("lines_seq") or 0, *issued]) + 1


def _said_already(L: Ledger, sc: dict, new: dict) -> dict | None:
    """The line with these words that the script in use says and that was removed from the scene: back in it, for the words are taken in again."""
    film = next((f for f in L.data.get("films") or [] if f["id"] == sc.get("film")), None)
    says = idents.said_in((script_raw(L, film, said_.in_use(film)) if film and said_.in_use(film) else None) or b"")
    ln = next((x for x in sc.get("lines_gone") or [] if f"{sc['id']}/{x['id']}" in says and (x["who"], x["text"]) == (new["who"], new["text"])), None)
    return said_.back(sc, ln["id"]) if ln else None


def cmd_line(a):
    """fp line <p> <sid> add --who N --text T [--voice-id ID] [--at SEC] [--note T] [--pos k] | set <lNN> [...] [--clip rNNN|FILE|""] |
    cut [<lNN>] --from rNNN|FILE [--in SEC] [--out SEC] [the fields of add]: its recording, out of a longer one; with no lNN a new line |
    copy <lNN> | remove <lNN> [--keep-audio] | list [--json]: the scene's spoken lines, in order."""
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
            cur, clip = line_heard(data, sc, ln), recordings.of(data, ln)
            sound = f", recording {clip['id']}" if clip else ", sound current" if cur else ""
            print(f"{ln['id']} {ln['who']}" + (f" at {num(ln['at_s'])} s" if ln.get("at_s") is not None else "")
                  + f" [voice {v or 'none'}{sound}]: {ln['text']}"
                  + (f" | note {ln['note']}" if ln.get("note") else ""))
        return 0
    if a.json:
        raise refusal("The JSON form is for the list only.")
    if a.op == "cut" and not a.source or a.op != "cut" and any(x is not None for x in (a.source, a.in_s, a.out_s)):
        raise refusal("Say what recording the line is cut from." if a.op == "cut" else "A recording and its times go with cutting a line.",
                      f"fp line {L.cli} {sc['id']} cut [lNN] --from rNNN --in SEC --out SEC")
    if a.clip is not None and a.op != "set":
        raise refusal("A line gets its own sound file once it is there.", f"fp line {L.cli} {sc['id']} set lNN --clip FILE")
    me, writes = sys.modules[__name__], []
    if a.op != "remove" and (a.keep_audio or a.with_audio):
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

    if a.op == "add" or a.op == "cut" and not a.lid:
        if a.lid:
            raise UserError(f"unexpected argument '{a.lid}': add numbers the line itself")
        if a.who is None or a.text is None:
            raise refusal("A new line needs its speaker and its words.",
                          f"fp line {L.cli} {sc['id']} add --who N --text T [--voice-id ID] [--at SEC] [--pos k]")
        n = next_line(sc)
        ln = {"id": f"l{n:02d}", "who": "", "text": "", "voice_id": None, "at_s": None, "note": ""}
        apply(ln)
        if was := _said_already(L, sc, ln):  # it is the line the script has there, taken in again
            ln, n = was, n - 1
            apply(ln)
        pos = len(lines) + 1 if a.pos is None else a.pos
        if not 1 <= pos <= len(lines) + 1:
            raise refusal(f"The position is 1 to {len(lines) + 1}.")
        lines.insert(pos - 1, ln)
        sc["lines"], sc["lines_seq"] = lines, n
        done = f"line {ln['id']} added to {sc['id']} at {pos} of {len(lines)}: {ln['who']}: {ln['text'][:60]}"
        if a.op == "cut":
            done += recordings.cut_line(me, L, sc, ln, a.source, a.in_s, a.out_s)
        writes = _script_binds(L, sc)
        if a.op != "cut" and not line_voice(data, ln):
            print(f"warning: {ln['who']} has no voice yet (fp cast {L.cli} set {ln['who']} --voice-id ID, or "
                  f"--voice-id on the line)", file=sys.stderr)
    else:
        if not a.lid:
            raise refusal("Name the line.", f"fp line {L.cli} {sc['id']} {a.op} lNN")
        ln = find_line(sc, a.lid)
        if a.op == "copy":
            if any(getattr(a, k) is not None for k in fields) or a.pos is not None:
                raise refusal("A copy takes no field: change it once it is there.", f"fp line {L.cli} {sc['id']} copy {ln['id']}")
            return things.copy_line(sys.modules[__name__], L, sc, ln)
        if a.op == "remove":
            if any(getattr(a, k) is not None for k in fields) or a.pos is not None:
                raise refusal("Removing a line takes no field.", f"fp line {L.cli} {sc['id']} remove lNN [--keep-audio]")
            made = line_sounds(data, sc, ln["id"])
            if made and a.with_audio:
                cuts.take_off(data, sc, [x for x in cuts.sounds(data, sc) if cuts.sound_name(x) in [y["id"] for y in made]])
            elif made and not a.keep_audio:
                raise refusal(f"Line {ln['id']} has placed sound made from it ({', '.join(x['id'] for x in made)}); remove "
                                  f"that sound first, or keep it.", f"fp audio {L.cli} {sc['id']} remove aNN | "
                                  f"fp line {L.cli} {sc['id']} remove {ln['id']} --keep-audio")
            said_.let_go(sc, ln)
            recordings.take_off(me, L, sc, ln)
            done = f"line {ln['id']} removed from {sc['id']}" + (
                f" (sound {', '.join(x['id'] for x in made)} {'with it, the files stay' if a.with_audio else 'kept'})" if made else "")
        else:
            if all(getattr(a, k) is None for k in (*fields, "clip", "source")) and a.pos is None:
                raise refusal(f"Nothing to change: give line {ln['id']} at least one new value.",
                          "fields: --who, --text, --voice-id, --at, --note, --pos, --clip")
            apply(ln)
            also = ""
            if a.source:
                also = recordings.cut_line(me, L, sc, ln, a.source, a.in_s, a.out_s)
            elif a.clip:
                also = recordings.own_file(me, L, sc, ln, a.clip)
            elif a.clip == "" and ln.get("clip"):
                recordings.take_off(me, L, sc, ln)
                also = ", its recording taken off"
            if a.pos is not None:
                if not 1 <= a.pos <= len(lines):
                    raise refusal(f"The position is 1 to {len(lines)}.")
                lines.remove(ln)
                lines.insert(a.pos - 1, ln)
                sc["lines"] = lines
            done = f"line {ln['id']} set on {sc['id']}: {ln['who']}: {ln['text'][:60]}{also}"
            if a.who is not None or a.text is not None:
                writes = _script_binds(L, sc)
    L.save(done, writes=writes)
    print(recordings.shown(done))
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
    if c:
        return c["v"]
    raise refusal(f"Which blockout {clip.name} came from is not recorded beside it; name the blockout version.",
                      "--blockout vN")


def clip_given(L: Ledger, sc: dict, a) -> tuple[Path, dict] | None:
    """The guide clip that --clip and --blockout name: (its file, what the ledger says of it); None: no --clip."""
    if not a.clip:
        if a.blockout:
            raise refusal("A blockout version names where a guide clip was cut from; give the clip too.")
        return None
    f = no_model(need_file(L, a.clip))
    v = norm_v(a.blockout) if a.blockout else clip_blockout(L, sc, f)
    get_version(slot("scene", sc, "blockout"), v)
    sha, size, _ = facts(f)
    return f, {"path": store_path(L, f), "blockout": v, "sha1": sha, "bytes": size}


JOB_USAGE = ("fp job <p> <sid> add <jid> ... | set <jid> ... | ref <jid> add <rNNN> --role R [--at SEC] [--pos k] | "
             "ref <jid> set <rNNN> [--role R] [--new-role R2] [--at SEC|\"\"] [--pos k] [--by rNNN] | "
             "ref <jid> remove <rNNN> [--role R] | ref <jid> clear | ref <jid> fill | grade <jid> draft|final | "
             "segment <jid> add --panel rNNN [--seed N] [--pos k] | segment <jid> set <k> [--panel rNNN] [--seed N] | "
             "segment <jid> again <k> [--from N] [--seed N] | segment <jid> remove <k> | segment <jid> clear | rehearse <jid> | archive <jid> | unarchive <jid>")
H3_SET_FLAGS = ("h3_mode", "h3_size", "h3_final", "continuity", "context_from", "frames_per_segment", "steps", "h3_seed", "h3_loras")
JOB_SET_FLAGS = ("name", "shots", "duration", "target", "route", "quality", "aspect", "sound", "video", "images", "audio", *H3_SET_FLAGS)


def check_job_shots(sc: dict, jid: str, shots: list[str]) -> None:
    """A job names shots of its scene."""
    known = {sh["id"] for sh in sc["shots"]}
    unknown = [s for s in shots if s not in known]
    if unknown:
        raise UserError(f"Scene {sc['id']} has no shot {', '.join(unknown)}.")


def job_shots(sc: dict, jid: str, value: str) -> list[str]:
    """--shots as typed."""
    shots = name_list(value)
    check_job_shots(sc, jid, shots)
    return shots


def check_clip_change(job: dict, how: str | None = None) -> None:
    """What was written or made for one guide clip never goes with another: a new clip is a new job."""
    if (job.get("prompt") or {}).get("versions") or job["takes"]:
        raise refusal(f"Take {job['id']} already has a prompt or versions made for "
                      f"{(job.get('clip') or {}).get('path') or 'its old guide video'}; a new clip is a new take, and "
                      f"the old take stays as history.", how)


def no_h3(continuity: str) -> dict:
    """H3 settings with nothing set yet: the runner's defaults stand."""
    return {"mode": None, "width": None, "height": None, "final": False, "continuity": continuity, "context_from": None,
            "segments": None, "frames_per_segment": None, "steps": None}


def check_h3(job: dict, how: str | None = None) -> None:
    if job.get("target") != "h3":
        raise refusal(f"Take {job['id']} targets {job.get('target') or 'nothing'}; the H3 settings apply only to a "
                      f"take that targets H3.", how)


def default_route(target: str) -> str:
    m = paid.PAID.get(target)
    return m.route if m else {"h3": "h3-local", OWN: OWN}.get(target, "fal-seedance")


def aimed_route(job: dict, target: str) -> str | None:
    """The route of a job aimed at another target: it follows the target when it was the old target's or there is none."""
    route = job.get("route")
    old = job.get("target") or route_target(route)
    return default_route(target) if not route or (old and old != target and route_target(route) == old) else route


SENT_WITH = ("quality", "aspect", "sound")  # a paid job's settings: each model keeps its own, as it keeps its prompt


def aim_at(job: dict, target: str) -> list[str]:
    """Aim a job at another model. The prompt in use and the settings of the one it leaves are kept under that model's name in
    `kept`, and what it had for this one comes back: a prompt is written for one model. What to log of it."""
    was = job.get("target") or route_target(job.get("route"))
    if was == target:
        return []
    sl, kept, made = slot("job", job, "prompt"), job.setdefault("kept", {}), job.get("made_by") or {}
    if was and (sl["current"] or any(k in job for k in SENT_WITH)):
        kept[was] = {"prompt": sl["current"], **{k: job[k] for k in SENT_WITH if k in job}, "made": {k: made[k] for k in SENT_WITH if k in made}}
    back = kept.pop(target, None) or {}
    model.mark(job, SENT_WITH, None)
    for k, who in (back.get("made") or {}).items():
        model.mark(job, [k], who)
    for k in SENT_WITH:
        job.pop(k, None)
        if k in back:
            job[k] = back[k]
    using = next((x for x in sl["versions"] if x.get("v") == sl["current"]), None)
    if was and using:
        using.setdefault("for", was)  # one from before a version said which model it was written for
    there = next((x for x in sl["versions"] if x.get("v") == back.get("prompt") and x.get("verdict") != "retired"), None)
    before, sl["current"] = sl["current"], there and there["v"]
    if not kept:
        del job["kept"]
    job["target"] = target
    own_run = target != "h3" and job.pop("rehearses", None)  # for a model that costs money it is a run like any other
    return ([OWN_RUN] if own_run else []) + (
        [f"prompt {sl['current'] or 'none yet'} (was {before})"] if before != sl["current"] else [])


OWN_RUN = "a run of its own, no rehearsal"  # as the log says it


def set_sent(L: Ledger, a, job: dict, how: str) -> list[str]:
    """--quality, --aspect, --sound of a paid job. What to log of them."""
    given = [k for k in SENT_WITH if getattr(a, k) is not None]
    if not given:
        return []
    can = load_targets().SETTINGS.get(job.get("target"))
    if can is None:
        raise refusal(f"The {given[0]} is a setting of a paid model only: {paid.names('and', lambda m: m.name)}.", how)
    for k in given:
        if k != "sound" and (v := getattr(a, k)) not in can[k]:
            raise refusal(f"The {k} of a {job['target']} take is one of {', '.join(can[k])}: {v}.")
        job[k] = a.sound == "on" if k == "sound" else getattr(a, k)
    own(L, job, given)
    return [f"{k} {getattr(a, k)}" for k in given]


H3_LORA = re.compile(r"[^\x00-\x1f:*?\"<>|]{1,300}\.safetensors", re.I)


def h3_lora_rows(text: str) -> list[dict]:
    """--h3-loras: [{"lora": its file under ComfyUI's models/loras, "strength": 1}] as JSON, in the order they are applied."""
    how = """--h3-loras '[{"lora": "h3/style/NAME.safetensors", "strength": 0.8}]'"""
    try:
        rows = [(x["lora"].replace("\\", "/"), x.get("strength", 1)) for x in json.loads(text)]
    except (ValueError, TypeError, KeyError, AttributeError):
        raise refusal("The LoRAs are a list of files, each with its strength.", how)
    for name, s in rows:
        if not H3_LORA.fullmatch(name) or ".." in name.split("/") or name.startswith("/"):
            raise refusal(f"{name} is not a LoRA file under ComfyUI's models/loras.", how)
        if isinstance(s, bool) or not isinstance(s, (int, float)) or not -10 <= s <= 10:
            raise refusal(f"The strength of {name} must be a number from -10 to 10.", how)
    if len({name.lower() for name, _ in rows}) < len(rows):
        raise refusal("A LoRA is in the list twice.", how)
    return [{"lora": name, "strength": num(s)} for name, s in rows]


def cmd_job(a):
    L = Ledger(a.project).load()
    sc = find_scene(L.data, a.sid)
    if a.from_version is not None and (a.op != "segment" or a.rest[:1] != ["again"]):
        raise refusal("--from names the version whose other parts are kept, and only a part that is made again has one.")
    if (a.panel is not None or a.seed is not None) and a.op != "segment":
        raise refusal("A panel and a seed belong to a chain segment, not to this change.",
                      f"fp job {L.cli} SID segment JID ...")
    if a.op == "add":
        if a.rest:
            raise UserError(f"unexpected argument '{a.rest[0]}'")
        return _add_job(L, a, sc)
    job = next((jb for jb in sc["jobs"] if jb["id"] == a.jid), None)
    if job is None:
        raise UserError(f"scene {sc['id']} has no take {a.jid}")
    if a.op in ("set", "copy", "remove", "rehearse", "archive", "unarchive"):
        if a.rest:
            raise UserError(f"unexpected argument '{a.rest[0]}'")
        if a.op in ("archive", "unarchive"):
            return _archive_job(L, sc, job, a.op == "archive")
        if a.op == "rehearse":
            return _rehearse_job(L, sc, job)
        if a.op == "set":
            return _set_job(L, a, sc, job)
        if a.op == "copy":
            return things.copy_job(sys.modules[__name__], L, sc, job, clip_given(L, sc, a))
        return things.remove_job(sys.modules[__name__], L, sc, job)
    if a.op == "ref":
        return _job_ref(L, a, sc, job)
    if a.op == "track":
        return _job_track(L, a, sc, job)
    if a.op == "segment":
        return _job_segment(L, a, sc, job)
    return _grade_job(L, a, sc, job)


ARCHIVED = "This take is archived."  # why nothing of it is started, said by every way to start one
ARCHIVED_FIRST = f"{ARCHIVED} Unarchive it first."  # why it gets no video, no rehearsal and no verdict


def being_made(L: Ledger, sc: dict, job: dict) -> str | None:
    """Why a job cannot be put away now: something of it is being made, is paid for and not here, or stands in the desk's queue."""
    jid = job["id"]
    asked = requests_store.open_of(L.dir / "jobs" / jid)
    if run_going(L, [["scenes", sc["id"], "jobs", jid]], {jid}) or any(r.state == requests_store.ASKED for r in asked):
        return "This take is being generated. Archive it when that has ended."
    if asked:
        return "A request of this take got no answer and may have been charged. Settle that first, then archive the take."
    if any(r["job"] == jid and r["state"] == "sent" for r in off_ledger(L)):
        return "A version of this take is paid for and not here yet. Fetch it first, then archive the take."
    try:  # the desk's own queue, beside the worlds (desk/run_queue.py)
        rows = json.loads((L.dir.resolve().parent / ".film_desk_turns/takes/runs/queue.json").read_text(encoding="utf-8"))["entries"]
        queued = any(x.get("world") == L.dir.resolve().name and x.get("job") == jid and not x.get("ended") for x in rows)
    except (OSError, ValueError, LookupError, TypeError, AttributeError):  # none, or it does not read: an archived take does not start
        queued = False
    return "This take is in the queue. Take it out of the queue first, then archive it." if queued else None


def _may_archive(L: Ledger, sc: dict, job: dict) -> None:
    """Refuses to put away what is being made, or plays in a cut."""
    if why := being_made(L, sc, job):
        raise refusal(why)
    for c, _ in cuts.every(L.data):
        if ref := next((p["take"] for p in (*c["pieces"], *c["left_out"]) if str(p.get("take")).rpartition("/")[0] == job["id"]), None):
            f = cuts.film_of(L.data, sc)
            where = "" if f is None or cuts.in_use(f) is c else f" in {cuts.called(c)}"
            raise refusal(f"Version {ref.rpartition('/')[2]} of this take is final{where}. Take it back to draft first.")


def _archive_job(L: Ledger, sc: dict, job: dict, on: bool) -> int:
    """fp job archive | unarchive: put away, a job is asked for nothing, carries no shot and is not started; all of it stays."""
    jid, verb = job["id"], "archived" if on else "taken out of the archive"
    if bool(job.get("archived")) == on:
        print(f"take {jid} is {'archived' if on else 'not archived'} already")
        return 0
    if on:
        _may_archive(L, sc, job)
        job["archived"] = True
    else:
        del job["archived"]
    cuts.put_away(L.data, {jid})
    L.save(f"job {jid} {verb}")
    print(f"take {jid} {verb}")
    return 0


def _rehearse_job(L: Ledger, sc: dict, job: dict) -> int:
    """fp job rehearse: the local H3 runs that rehearse this one, made or brought up to its shots, length and pictures. Their prompt is
    written after, from their own brief. Nothing of the run changes, and nothing is started."""
    how = f"fp job {L.cli} {sc['id']} rehearse JID"
    if job.get("archived"):
        raise refusal(ARCHIVED_FIRST)
    if job.get("rehearses"):
        raise refusal(f"Take {job['id']} is a rehearsal itself.", how)
    if job.get("target") in ("h3", OWN):
        raise refusal(f"Take {job['id']} costs nothing as it is: start it, or add your video.")
    if not job.get("duration_s") or not job.get("shots"):
        raise refusal(f"Take {job['id']} has no {'length' if job.get('shots') else 'shots'} yet, so there is nothing to rehearse.")
    times = {s["id"]: cut.range_of(s) for s in sc["shots"]}
    timed = sorted((r[0], s, r[1] - r[0]) for s in job["shots"] if (r := times.get(s)))
    pieces = rehearsals.parts([(s, n) for _, s, n in timed] if len(timed) == len(job["shots"]) else [], float(job["duration_s"]), load_targets().H3_MAX_SINGLE_S)
    there, w_h = rehearsals.of(sc, job["id"]), rehearsals.size(film_format.of_scene(L.data, sc)["aspect"])
    ids, said = [jb["id"] for x in L.data["scenes"] for jb in x["jobs"]], []
    pieces = [(shots or list(job["shots"]), secs) for shots, secs in pieces]
    left, found = list(there), {}
    for close in (lambda jb, shots: set(jb["shots"]) == set(shots), lambda jb, shots: set(jb["shots"]) & set(shots)):
        for i, (shots, _) in enumerate(pieces):  # the part that films the same shots, else one that films some of them
            if i not in found and (jb := next((x for x in left if close(x, shots)), None)):
                found[i] = jb
                left.remove(jb)
    row = casting.seated(job)
    for i, (shots, secs) in enumerate(pieces):
        new = {"shots": shots, "duration_s": num(round(secs, 3)), "refs": rehearsals.sent(job.get("refs") or [])}
        casting.hear(sys.modules[__name__], L, sc, {**new, "target": "h3", "without": job.get("without")})
        if jb := found.get(i):
            if moved := [k for k, v in new.items() if jb.get(k) != v]:
                jb.update(copy.deepcopy(new))
                casting.reseat(jb, row)
                said.append(f"job {jb['id']} set: {', '.join({'duration_s': 'duration', 'refs': 'pictures and sounds'}.get(k, k) for k in moved)} as job {job['id']}")
            continue
        jid = free_id(L, ids, "j1", _taken_ids(L))
        ids.append(jid)
        sc["jobs"].append({"id": jid, "rehearses": job["id"], "route": default_route("h3"), "target": "h3", "grade": "draft", **new,
                           **({"without": list(job["without"])} if job.get("without") else {}),
                           "h3": {**no_h3("none"), "width": w_h[0], "height": w_h[1]}, "prompt": empty_slot(),
                           "inputs": {"video": None, "images": 0, "audio": 0}, "takes": []})
        casting.reseat(sc["jobs"][-1], row)
        said.append(f"job {jid} added, a rehearsal of {job['id']}")
    for extra in left:  # the run is shorter now: a part with a prompt or a take of its own stays to be looked at
        if not extra["takes"] and not has_words(extra) and not any(set(extra["shots"]) == set(shots) for shots, _ in pieces):
            sc["jobs"].remove(extra)
            said.append(f"job {extra['id']} taken out: {job['id']} has no such part now")
    if said:
        L.save("; ".join(said))
    print("; ".join(map(desk_event, said)) or f"the rehearsal of {job['id']} films what it films already")
    return 0


def _add_job(L: Ledger, a, sc: dict):
    """fp job add: an upsert. A new job is a draft unless --grade final."""
    check_id(L.data, a.jid, "job", sc)
    job = next((jb for jb in sc["jobs"] if jb["id"] == a.jid), None)
    if job is not None and a.grade and a.grade != job_grade(job):
        raise refusal(f"Take {a.jid} is {job_grade(job)}; its grade is changed on its own.",
                      f"fp job {L.cli} {sc['id']} grade {a.jid} {a.grade}")
    grade = a.grade or (job_grade(job) if job else "draft")
    target = a.target or (job or {}).get("target") or route_target(a.route) or "seedance"
    shots = job_shots(sc, a.jid, a.shots) if a.shots is not None else (job or {}).get("shots") or []
    if a.duration is None and job is None:
        raise refusal(f"A new take needs its length in seconds.", f"fp job {L.cli} {sc['id']} add {a.jid} --duration S")
    if a.duration is not None and a.duration <= 0:
        raise refusal("The take's length must be above 0 s.")
    duration = num(a.duration) if a.duration is not None else job["duration_s"]
    route = a.route or (job or {}).get("route") or default_route(target)
    for name in ("images", "audio"):
        if getattr(a, name) is not None and getattr(a, name) < 0:
            raise refusal(f"The number of {name} inputs cannot be below 0.")
    if a.role or a.new_role or a.at is not None or a.pos is not None or a.panel or a.seed is not None:
        raise refusal("A role, time or position belongs to a reference, and a panel or seed to a chain segment; none "
                      "of them to adding a take.")
    if any(getattr(a, k) is not None for k in H3_SET_FLAGS):
        raise refusal("The H3 settings are changed on an existing take, not when it is added.",
                      f"fp job {L.cli} {sc['id']} set {a.jid} --h3-mode M ...")
    _, clip = clip_given(L, sc, a) or (None, None)
    if clip and job is not None and (job.get("clip") or {}).get("sha1") != clip["sha1"]:
        check_clip_change(job, f"fp job {L.cli} {sc['id']} add NEW_JID --clip ...")
    created = job is None
    if a.pictures is not None and not created:
        raise refusal(f"Take {a.jid} is there already; its references are changed one at a time.",
                      f"fp job {L.cli} {sc['id']} ref {a.jid} add rNNN --role R")
    notices = []
    if created:
        job = {"id": a.jid, "shots": [], "route": None, "duration_s": None, "target": target, "grade": grade,
               "refs": [], "h3": None, "prompt": empty_slot(),
               "inputs": {"video": None, "images": 0, "audio": 0}, "takes": []}
        sc["jobs"].append(job)
        job["shots"] = shots
        job["refs"], notices = first_refs(L, sc, shots, target, a.pictures)
        if a.pictures is not None:  # what was left unticked is not put back
            job["without"] = [casting.key(*x) for x in casting.unsent(sys.modules[__name__], L, sc, job)]
            if not job["without"]:
                del job["without"]
    # an upsert's changed target or length is logged as a set, so the send facts can say it changed
    moved = [] if created else ([f"target {target}"] if target != job.get("target") else []) + \
        ([f"duration {num(duration)} s"] if duration != job.get("duration_s") else [])
    if not created:
        moved += aim_at(job, target)
    job.update({"shots": shots, "route": route, "duration_s": duration, "target": target})
    if not created:
        casting.aimed(sys.modules[__name__], L, sc, job)
    if a.name is not None:
        job["name"] = a.name.strip() or None
        own(L, job, ["name"])
    set_sent(L, a, job, f"fp job {L.cli} {sc['id']} set {a.jid} --target {'|'.join(paid.PAID)}")
    inputs = job.setdefault("inputs", {})
    if clip:
        things.follow_no_more(sys.modules[__name__], L, job)  # a take has one guide
        job["clip"] = clip
        inputs["video"] = clip["path"]  # the job clip is the guide video the runner sends; --video overrides
    if a.video:
        inputs["video"] = media_or_ref(L, a.video)
    for name in ("images", "audio"):
        if getattr(a, name) is not None:
            inputs[name] = getattr(a, name)
    tail = f", clip {clip['path']} from blockout {clip['blockout']}" if clip else ""
    L.save(f"job {a.jid} " + ("added" if created else "updated") + f" ({grade}, {target}): {','.join(shots)} "
           f"{route} {num(duration)} s{tail}" + (f"; set: {'; '.join(moved)}" if moved else ""))
    print(f"take {a.jid} " + ("added" if created else "updated") + f" ({grade}, {target})" + tail
          + (f", sends {', '.join(r['ref'] for r in job['refs'])}" if created and job["refs"] else ""))
    for x in notices:
        print(f"notice: {x}")
    return 0


def picture_limit(sc: dict, target: str, reg=None) -> int | None:
    """How many reference pictures a new job of the scene can send; None: the model states no number. reg: targets.py, loaded."""
    if target == "h3":  # a chained take sends its segments' panels and nothing else
        return 0 if motion(sc)["mode"] == "chain" else None
    return (reg or load_targets()).PICTURES_MAX.get(target)


def first_refs(L: Ledger, sc: dict, shots: list[str], target: str, given: str | None) -> tuple[list[dict], list[str]]:
    """What a new job sends: (its refs, notices). The sheets, then the plates, of its shots' cast and places, then the
    example pictures of the style in use; or, of the cast and places, those that are given ([{"cast": NAME}, {"location": NAME}] as JSON), as many as its model takes."""
    me = sys.modules[__name__]
    there = [*casting.subjects(me, L, sc, shots), *casting.heard(me, L, sc, {"target": target, "shots": shots})]
    if given is not None:
        try:
            want = [next(iter(x.items())) for x in json.loads(given)]
        except (ValueError, TypeError, AttributeError, StopIteration):
            raise refusal("The pictures are a list of cast members and places.", """--pictures '[{"cast": "NAME"}]'""")
        odd = [x for x in want if x not in there]
        if odd:
            raise refusal(f"{odd[0][1]} has no picture in the shots of this take. Look again.")
        there = [x for x in there if x in want or x[0] in ("style", "line")]
    limit, refs = picture_limit(sc, target), []
    _, left = casting.add(me, L, sc, target, refs, there)
    return refs, [f"The model takes {limit or 'no'} reference picture{'' if limit == 1 else 's'} for this take, so these are "
                  f"not sent: {', '.join(left)}."] if left else []


def _set_job(L: Ledger, a, sc: dict, job: dict):
    """fp job set: only the flags given change; h3 settings need target h3 and start the job's h3 block."""
    if a.clip or a.blockout or a.grade or a.role or a.new_role or a.at is not None or a.pos is not None:
        raise refusal("That is not a take's setting: a new clip is a new take, and the grade is changed on its own.",
                      "fields: " + ", ".join("--" + k.replace("_", "-") for k in JOB_SET_FLAGS))
    if all(getattr(a, k) is None for k in JOB_SET_FLAGS):
        raise refusal(f"Nothing to change: give take {job['id']} at least one new value.",
                      "fields: " + ", ".join("--" + k.replace("_", "-") for k in JOB_SET_FLAGS))
    check_hand(L, a, job, f"take {job['id']}", [k for k, given in (("name", a.name), ("target", a.target), ("duration_s", a.duration)) if given is not None]
               + [k for k in (*SENT_WITH, *H3_SET_FLAGS) if getattr(a, k) is not None])
    changed = []
    if a.name is not None:
        job["name"] = a.name.strip() or None
        own(L, job, ["name"])
        changed.append(f"name {job['name'] or '-'}")
    if a.shots is not None:
        job["shots"] = job_shots(sc, job["id"], a.shots)
        changed.append(f"shots {','.join(job['shots']) or '-'}")
        if came := casting.attach(sys.modules[__name__], L, sc, job):
            changed.append(f"it sends {', '.join(came)} too")
    if a.duration is not None:
        if a.duration <= 0:
            raise refusal("The take's length must be above 0 s.")
        job["duration_s"] = num(a.duration)
        changed.append(f"duration {num(a.duration)} s")
    if a.target is not None:
        new = aimed_route(job, a.target)
        changed += [f"target {a.target}", *aim_at(job, a.target)]
        if came := casting.aimed(sys.modules[__name__], L, sc, job):
            changed.append(f"it sends {', '.join(came)} too")
        # the route follows the target when it was the old target's; an h3 block stays (kept for a switch back,
        # ignored by the seedance compile, which reads no h3 settings)
        if a.route is None and job.get("route") != new:
            changed.append(f"route {new} (was {job.get('route') or 'not set'}: the {a.target} default)")
            job["route"] = new
    if a.route is not None:
        if not a.route.strip():
            raise refusal("The route is empty.")
        job["route"] = a.route.strip()
        changed.append(f"route {job['route']}")
    changed += set_sent(L, a, job, f"fp job {L.cli} SID set {job['id']} --target {'|'.join(paid.PAID)}")
    inputs = job.setdefault("inputs", {})
    if a.video is not None:
        inputs["video"] = media_or_ref(L, a.video) if a.video else None
        changed.append(f"video {inputs['video'] or '-'}")
    for name in ("images", "audio"):
        if getattr(a, name) is not None:
            if getattr(a, name) < 0:
                raise refusal(f"The number of {name} inputs cannot be below 0.")
            inputs[name] = getattr(a, name)
            changed.append(f"{name} {inputs[name]}")
    h3_flags = [k for k in H3_SET_FLAGS if getattr(a, k) is not None]
    if h3_flags:
        check_h3(job, f"fp job {L.cli} SID set {job['id']} --target h3")
        h3 = job.get("h3")
        if h3 is None:
            h3 = no_h3(motion(sc)["mode"])
        if a.h3_mode is not None:
            h3["mode"] = a.h3_mode or None  # "" clears it: the mode is told from the job's pictures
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
            if a.continuity is None and h3.get("continuity") != "chain":  # to choose a version is to continue from it, and nothing is not to
                h3["continuity"] = "context" if h3["context_from"] else "none"
        for key in ("frames_per_segment", "steps"):
            value = getattr(a, key)
            if value is not None:
                if value != "" and value < 1:
                    raise refusal(f"The {key.replace('_', ' ')} must be 1 or more.")
                h3[key] = None if value == "" else value
        if a.h3_seed is not None:
            if a.h3_seed == "":
                h3.pop("seed", None)
            elif not a.h3_seed.isascii() or not a.h3_seed.isdigit() or int(a.h3_seed) >= 2 ** 48:
                raise refusal(f"The seed '{a.h3_seed}' is not a whole number from 0 up.")
            else:
                h3["seed"] = int(a.h3_seed)
        if a.h3_loras is not None:
            h3["loras"] = h3_lora_rows(a.h3_loras)
            if not h3["loras"]:
                del h3["loras"]
        job["h3"] = h3
        own(L, job, h3_flags)
        changed.append("h3 " + ", ".join(f"{k} {h3.get(k)}" for k in ("mode", "width", "height", "final", "continuity",
                                                                        "context_from", "frames_per_segment", "steps"))
                       + (f", seed {h3['seed']}" if "seed" in h3 else "")
                       + (f", LoRAs {', '.join(x['lora'] for x in h3['loras'])}" if h3.get("loras") else ""))
    L.save(f"job {job['id']} set: " + "; ".join(changed))
    print(f"take {job['id']} set: " + "; ".join("a take of its own, no rehearsal" if x == OWN_RUN else x for x in changed))
    return 0


def context_job(data, jid: str) -> dict:
    src = next((o for c, o, _ in id_owners(data, jid) if c == "job"), None)
    if src is None:
        raise refusal(f"The version to carry on from names take {jid}, which is not in this project.")
    return src


def context_ref(L: Ledger, value: str) -> str | None:
    """--context-from <jid>/<take n> (or none): the job must exist; a take not yet made is warned about."""
    if value.strip().lower() == "none":
        return None
    m = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9_.-]*)/(\d+)", value.strip())
    if not m:
        raise refusal(f"'{value}' is not a take and version number to carry on from, such as j1/2, or none.")
    src = context_job(L.data, m.group(1))
    if not cut.take_of(src, int(m.group(2))):
        print(f"warning: take {m.group(1)} has no version {m.group(2)} yet", file=sys.stderr)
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
        raise refusal(f"The anchor at {num(at_s)} s is past the take's {num(job['duration_s'])} s.")


def check_sent_once(jid: str, refs: list[dict], rid: str, role: str) -> None:
    """refs: the other references of the job."""
    if any(r.get("ref") == rid and r.get("role") == role for r in refs):
        raise UserError(f"take {jid} already sends {rid} as {role}")


def filled_ref(data, rid: str, how: str | None = None) -> dict:
    """The library entry a job sends: it exists and has its file."""
    entry = find_ref(data, rid)
    if shelf.to_make(entry):
        raise refusal(f"Library {rid} is wanted: it has no file yet. Fill it first.", how)
    if entry.get("kind") == "model":
        raise refusal(f"Library {rid} is a 3D model. It is used on the 3D Blockout page, and no take is sent one.")
    return entry


def _job_track(L: Ledger, a, sc: dict, job: dict) -> int:
    """fp job track <jid> FILE --track KIND --of rNNN --start S --duration N [--who NAME]: the take follows a stretch of a clip, sent as it is or as a track of it (core/tracks.py).
    The file is a library video that knows its clip, and the one guide the take has; its prompt says what it is. A take with a prompt or versions made for a
    blockout stays as it is, and a copy of it follows the clip."""
    how = f"fp job {L.cli} {sc['id']} track {job['id']} FILE --track {'|'.join(kinds.TRACKS)} --of rNNN --start S --duration N [--who NAME]"
    if len(a.rest) != 1 or a.track is None or a.of is None or a.start is None or a.duration is None or a.start < 0 or a.duration <= 0:
        raise refusal("Name the video, what it is, the clip it is made of, and where its stretch begins and how long it is.", how)
    m = paid.PAID.get(job.get("target"))
    if m is None or not m.most.get("video"):
        raise refusal(f"The model of take {job['id']} follows no video. Choose {' or '.join(x.name for x in paid.PAID.values() if x.most.get('video'))} for it first.")
    lo, hi = m.limits.clip_s
    if not lo <= a.duration <= hi:
        raise refusal(f"{m.name} follows a video of {num(lo)} to {num(hi)} seconds.")
    if m.guide_is_length and not (float(a.duration).is_integer() and int(a.duration) in m.durations):
        raise refusal(f"{m.name} makes a take as long as the video it follows, in whole seconds from {m.durations[0]} to {m.durations[-1]}.")
    if find_ref(L.data, a.of).get("kind") != "video":
        raise refusal(f"Library {a.of} is not a video.")
    if a.who:
        check_named(L.data, "cast", [a.who])
    f = need_file(L, a.rest[0])
    if ref_kind(f) != "video":
        raise refusal(f"{f.name} is not a video.")
    text, _ = prompt_text(L, job)
    old, track = _before(L, job, "prompt"), {"kind": a.track, "of": a.of, "start": num(a.start), "seconds": num(a.duration)}

    def follow(jb: dict) -> tuple[str, list]:
        me, lib = sys.modules[__name__], L.data["library"]
        entry = next((e for e in lib if shelf.path(e) == store_path(L, f)), None)
        if entry is None:
            entry = library_add(L, f)
            entry["about"] = (said := tracks.said(track))[0].upper() + said[1:]
        entry["track"] = track
        blocks = jb.pop("clip", None) or (jb.get("inputs") or {}).get("video")
        jb["inputs"] = {**(jb.get("inputs") or {}), "video": None}
        at = things.follow_no_more(me, L, jb)
        if at is None and blocks:  # the blockout went before the other videos
            at = next((i for i, r in enumerate(jb.get("refs") or []) if r.get("role") == "guide"), None)
        item = {"ref": entry["id"], "role": "guide", "at_s": None, **({"who": a.who} if a.who else {})}
        casting.put_in(me, L, sc, jb, item)
        if at is not None:  # in the place of the one before it, so that every other video keeps the number its prompt says
            row, jb["refs"] = casting.seated(jb), [r for r in jb["refs"] if r is not item]
            jb["refs"].insert(at, item)
            casting.reseat(jb, row)
        did = [f"job {jb['id']} follows the {tracks.said(track)} ({entry['id']})" + (f", as {a.who}" if a.who else "")]
        if m.guide_is_length and jb.get("duration_s") != track["seconds"]:
            jb["duration_s"] = track["seconds"]
            own(L, jb, ["duration_s"])
            did.append(f"{track['seconds']} s long")
        if text is None:
            return ", ".join(did), []
        words = model.World(me, L).job(jb["id"]).follows(entry)
        new, too = tracks.put(text, words["said"], m, words["n"])
        if too:
            print(f"notice: the prompt says something of {m.file_name('video', words['n'])} in another place too. Read it once more.")
        if not m.follows_clip:
            print(f"notice: no clip or track was tried with {m.name} yet, and the other sections of its prompt still speak of what was sent before. {m.name}'s prompt is best built again.")
        if new == text:
            return ", ".join(did), []
        raw, sl = _prompt_held(L, jb, new.encode("utf-8"), old), slot("job", jb, "prompt")
        n = next_vnum(sl)
        while (at := L.dir.resolve() / words_path("prompt", n, jb["id"])).exists():
            n += 1
        v = new_version(L, sl, at, raw=raw)
        v["brief"] = model.World(me, L).job(jb["id"]).to_brief(idents.said_in(raw)).marks()
        v["for"] = jb.get("target")
        return ", ".join([*did, f"prompt {v['v']} says so"]), [(v["path"], raw)]

    if ((job.get("clip") or {}).get("path") or (job.get("inputs") or {}).get("video")) and (job["takes"] or (job.get("prompt") or {}).get("versions")):
        return things.copy_job(sys.modules[__name__], L, sc, job, change=follow)
    did, writes = follow(job)
    L.save(did, writes=writes)
    print(desk_event(did))
    return 0


def _job_ref(L: Ledger, a, sc: dict, job: dict):
    """fp job ref <jid> add <rNNN> --role R [--at SEC] [--pos k] | set <rNNN> [--role R] [--new-role R2] [--at SEC|""]
    [--pos k] [--by rMMM: that one in its place] | remove <rNNN> [--role R] | clear | fill: the library entries the job sends, in order (fill: those of its
    shots' cast, places and style it does not send yet). An entry is one
    reference in one role; a reference may be sent in several roles."""
    jid = job["id"]
    refs = job.setdefault("refs", [])
    sub, row = a.rest[0] if a.rest else None, casting.seated(job)
    me = sys.modules[__name__]
    if sub == "fill" and len(a.rest) == 1:
        casting.write_down(me, L, sc)
        came = casting.attach(me, L, sc, job)
        if not came:
            print(f"take {jid} sends every picture and recording of its shots already"
                  + (f", but for those left out by hand: {', '.join(job['without'])}" if job.get("without") else ""))
            return 0
        L.save(f"job {jid} sends {', '.join(came)} too")
        print(f"take {jid} sends {', '.join(came)} too: name each in the prompt")
        return 0
    if sub == "clear" and len(a.rest) == 1:
        n, was = len(refs), [r.get("ref") for r in refs]
        job["refs"] = []
        job.pop("seats", None)
        casting.left_out(me, L, sc, job, was)
        L.save(f"job {jid} refs cleared ({n})")
        print(f"take {jid} refs cleared ({n})")
        return 0
    if sub not in ("add", "set", "remove") or len(a.rest) != 2:
        raise refusal("Say which change to the take this is.", JOB_USAGE)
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
            raise UserError(f"take {jid} does not send {rid}")
        if a.role is not None:
            hit = next((r for r in mine if r.get("role") == a.role), None)
            if hit is None:
                raise UserError(f"take {jid} sends {rid} as {', '.join(r['role'] for r in mine)}, not as {a.role}")
            return hit
        if len(mine) > 1:
            raise refusal(f"Take {jid} sends {rid} as {', '.join(r['role'] for r in mine)}: say which role.")
        return mine[0]

    if sub == "remove":
        if at is not None or a.pos is not None:
            raise refusal("Removing a reference takes no time or position.", f"fp job {L.cli} {sc['id']} ref {jid} remove rNNN [--role R]")
        if a.role is None:
            if not any(r.get("ref") == rid for r in refs):
                raise UserError(f"take {jid} does not send {rid}")
            job["refs"] = [r for r in refs if r.get("ref") != rid]
            done = f"job {jid} ref {rid} removed"
        else:
            hit = the_entry()
            job["refs"] = [r for r in refs if r is not hit]
            done = f"job {jid} ref {rid} as {a.role} removed"
        casting.reseat(job, row)
        casting.left_out(me, L, sc, job, [rid])
        L.save(done)
        print(desk_event(done))
        return 0
    if sub == "set":
        if a.new_role is None and at is None and a.pos is None and a.by is None:
            raise refusal(f"Nothing to change: give reference {rid} a new role, time or position, or another entry in its place.")
        hit = the_entry()
        if a.by is not None:  # another file in the same place: its number in the prompt stays
            if a.new_role is not None or at is not None or a.pos is not None:
                raise refusal("Another entry takes the place, the role and the time of the one before it: change those by themselves.")
            entry = filled_ref(L.data, a.by, f"fp ref {L.cli} fill {a.by} FILE")
            if entry.get("kind") != find_ref(L.data, rid).get("kind"):
                raise refusal(f"Library {a.by} is not the same kind of file as {rid}.")
            check_sent_once(jid, [r for r in refs if r is not hit], a.by, hit["role"])
            hit["ref"] = a.by
            casting.left_out(me, L, sc, job, [rid])
            done = f"job {jid} ref {rid} replaced by {a.by}, position {refs.index(hit) + 1} of {len(refs)}"
            L.save(done)
            print(desk_event(done))
            return 0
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
        casting.reseat(job, row)
        done = (f"job {jid} ref {rid} set: {role}" + (f" (was {was})" if role != was else "")
                + (f" at {num(at_s)} s" if at_s is not None else "") + (", time cleared" if cleared else "")
                + f", position {pos} of {len(refs)}")
        L.save(done)
        print(desk_event(done))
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
    if a.pos is None:
        pos = casting.put_in(me, L, sc, job, item)
        refs = job["refs"]
    else:
        refs.insert(pos - 1, item)
        casting.reseat(job, row)
    casting.left_out(me, L, sc, job)
    done = (f"job {jid} ref {rid} ({entry.get('kind')}) added as {a.role}"
            + (f" at {num(at)} s" if at is not None else "") + f", position {pos} of {len(refs)}")
    L.save(done)
    print(desk_event(done))
    return 0


CHAIN_MAX = 6  # parts of a long take; that it has 2 is targets.py's check
CHAIN_FRAMES = 209  # frames per segment
CHAIN_STEPS = 20


def check_chain(segments: list) -> None:
    if len(segments) > CHAIN_MAX:
        raise UserError(f"a chain holds at most {CHAIN_MAX} segments")


def _job_segment(L: Ledger, a, sc: dict, job: dict):
    """fp job segment <jid> add --panel rNNN [--seed N] [--pos k] | set <k> [--panel] [--seed] | remove <k> | clear:
    the panels of a chained H3 job (one continuous take), in order. The first segment
    sets frames_per_segment and steps to the runner's defaults when they are unset.
    again <k> [--from N] [--seed N]: part k gets a new seed, to be made again from version N's other parts (part_again)."""
    jid = job["id"]
    if job.get("target") != "h3":
        raise refusal(f"Take {jid} is not an H3 take, and a chain is one.",
                      f"fp job {L.cli} {sc['id']} set {jid} --target h3 --continuity chain")
    h3 = job.get("h3") or no_h3("chain")  # a segment is a part of a chain
    segs = list(h3.get("segments") or [])
    sub = a.rest[0] if a.rest else None
    if sub == "clear" and len(a.rest) == 1:
        h3["segments"] = None
        L.save(f"job {jid} segments cleared ({len(segs)})")
        print(f"take {jid} segments cleared ({len(segs)})")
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
    elif sub == "again" and len(a.rest) == 2:
        if a.panel is not None:
            raise refusal("A part is made again on the panel it has.")
        k = int(a.rest[1]) if a.rest[1].isdigit() else 0
        t = part_again(L, sc, job, k, a.from_version)
        was = segs[k - 1]["seed"]
        used = {s[k - 1].get("seed") for v in cut.videos(job) if len(s := (v.get("made_with") or {}).get("segments") or []) >= k}  # by any version
        if a.seed is not None and a.seed in used:
            raise refusal(f"Part {k} was made with the seed {a.seed}: type another, or none for a random one.")
        if a.seed is None:  # one that was set since and that no version was made with is the new one already
            a.seed = was if was is not None and was not in used else next(x for x in iter(lambda: random.randrange(2 ** 48), None) if x not in used)
        segs[k - 1] = {**segs[k - 1], "seed": a.seed}
        what = f"{k} to be made again from version {t['n']}"
        print(f"run it: python scripts/film_production/h3_run.py {posix(L.dir / 'jobs' / jid)} --part {k} --from {t['n']} --go "
              f"(the package first: fp package {L.cli} {jid} --write)")
        if a.seed == was:
            print(f"take {jid} segment {what}: its seed {was} is new already")
            return 0
    elif sub in ("set", "remove") and len(a.rest) == 2:
        k = a.rest[1]
        if not k.isdigit() or not 1 <= int(k) <= len(segs):
            raise UserError(f"no segment {k} (take {jid} has {len(segs)})")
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
        raise refusal("Say which change to the take this is.", JOB_USAGE)
    if a.seed is not None and a.seed < 0:
        raise refusal("The seed cannot be below 0.")
    h3["segments"] = segs or None
    job["h3"] = h3
    if segs:
        h3["frames_per_segment"] = h3.get("frames_per_segment") or CHAIN_FRAMES
        h3["steps"] = h3.get("steps") or CHAIN_STEPS
    if h3.get("continuity") != "chain":
        print(f"warning: take {jid} continuity is {h3.get('continuity')}; segments are run as a chain "
              f"(fp job {L.cli} {sc['id']} set {jid} --continuity chain)", file=sys.stderr)
    done = (f"job {jid} segment {what}: " + ", ".join(f"{i}. {s['panel']}" + (f" seed {s['seed']}" if s.get("seed")
                                                                            is not None else "")
                                                       for i, s in enumerate(segs, 1)) if segs else
            f"job {jid} segment {what}: none left")
    L.save(done)
    print(desk_event(done))
    return 0


def part_changes(L: Ledger, sc: dict, job: dict, t: dict, k: int) -> list[str]:
    """What of a chained job, but for part k's seed, is not what version t was made with, in words."""
    mw, segs = t.get("made_with") or {}, (job.get("h3") or {}).get("segments") or []
    then = mw.get("segments") or []
    if not then:
        return ["what it was made with is not known"]
    if len(then) != len(segs):
        return ["how many parts it has"]
    out = [f"the {what} of part {i}" for i, (x, y) in enumerate(zip(then, segs), 1) for what in ("panel", "seed")
           if x.get(what) != y.get(what) and (what, i) != ("seed", k)]
    lib = {e.get("id"): shelf.flat(e) for e in L.data.get("library") or []}
    out += [f"the picture of part {i}'s panel" for i, x in enumerate(then, 1)
            if (p := (lib.get(x.get("panel")) or {}).get("path")) and x.get("sha1") and _sha_now(abs_path(L, p))[0] != x["sha1"]]
    return [*out, *(x for x in versions.changed(sys.modules[__name__], L, sc, job, t) if x != versions.PARTS)]  # those are named above


def part_again(L: Ledger, sc: dict, job: dict, k: int, n: int | None = None, whole: bool = True) -> dict:
    """The version whose other parts are kept when part k of a chained job is made again: version n, else the newest that has kept parts and
    was made with the job as it is now, else as it is but for part k's seed. UserError: it cannot be made again, and why.
    whole: the parts' files are read too."""
    render, h3 = load_targets().h3_render, job.get("h3") or {}
    segs = h3.get("segments") or []
    if job.get("target") != "h3" or (h3.get("continuity") or motion(sc)["mode"]) != "chain":
        raise UserError(f"take {job['id']} is not made in parts")
    if not 1 <= k <= len(segs):
        raise UserError(f"no part {k} (take {job['id']} has {len(segs)})")
    if n is not None and find_take(job, str(n)) and cut.no_video(find_take(job, str(n))):
        raise UserError(f"version {n} has no video")
    if not cut.videos(job):
        raise UserError(f"take {job['id']} has no video yet: generate it first, whole")
    fits, why = [], None
    for t in reversed(cut.videos(job)):
        if n not in (None, t["n"]) or not t.get("path"):
            continue
        try:
            got = render.read_parts(render.parts_folder(abs_path(L, t["path"])), whole)
            if got["take_sha1"] != t.get("sha1"):
                raise render.Refused("the parts beside it are another video's")
        except render.Refused as e:
            why = why or (None if str(e) == render.NOT_KEPT else f"version {t['n']}: {e}. Generate the take once more, whole")
            continue
        if moved := list(dict.fromkeys(part_changes(L, sc, job, t, k))):
            other = re.fullmatch(r"the seed of part (\d+)", moved[0]) if len(moved) == 1 else None  # a seed no version was made with yet
            why = why or f"changed since version {t['n']}: {', '.join(moved)}. " + (
                f"Make part {other[1]} again first, or put its seed back; or generate the take whole" if other else "Generate the take whole")
            continue
        if t["made_with"]["segments"][k - 1].get("seed") == segs[k - 1].get("seed"):
            return t
        fits.append(t)
    if fits:
        return fits[0]
    raise UserError(why or (f"version {n} has no kept parts" if n is not None else "no version of this take has kept parts")
                    + ": it was made before parts were kept. Generate the take once more, whole")


def panel_ref(L: Ledger, rid: str) -> str:
    entry = filled_ref(L.data, rid, f"fp ref {L.cli} fill {rid} FILE")
    if entry.get("kind") != "image":
        raise UserError(f"a segment's panel is a picture: {rid} is {entry.get('kind')}")
    return rid


def _grade_job(L: Ledger, a, sc: dict, job: dict):
    """fp job grade <jid> draft|final: the label only."""
    if len(a.rest) != 1 or a.rest[0] not in GRADES:
        raise refusal("Say which change to the take this is.", JOB_USAGE)
    grade, was = a.rest[0], job_grade(job)
    job["grade"] = grade
    L.save(f"job {job['id']} grade {grade} (was {was})")
    print(f"take {job['id']} grade {grade} (was {was})")
    return 0


def own_made(L: Ledger, job: dict) -> dict:
    """What is known of a take that is the director's own file: the shots it stands for, and that nothing of the job made it."""
    return {"prompt": None, "refs": [], "guide_sha1": None, "duration_s": None, "segments": [], "shots": shots_made(L, job), "own": True}


def add_take(job: dict, f: Path, L: Ledger, usd=None, request_id=None, date=None, verdict="pending",
             note=None, t=None, route=None) -> tuple[dict, list[dict]]:
    """Append take N+1 with its file facts; a picked one supersedes as in cut.decide(). route: the one its run was sent
    over, when the caller knows it. A paid take is made with what its run's record says was sent, and with nothing known
    when there is none: the job may have changed since. One request is one take, whether or not the caller knew its id.
    Returns (take, superseded)."""
    sha, size, _ = facts(f)
    n = cut.last_n(job) + 1
    r = requests_store.of_take(L.dir / "jobs" / job["id"], f, request_id)
    if r and r.id:
        request_id, route = r.id, r.route
    if dup := cut.take_of_request(job, request_id):
        raise UserError(f"request {request_id} is already version {dup['n']} of {job['id']}")
    if r:
        requests_store.step(r.state, "register")
    rec = r.record if r else {}
    was = rec["sent"] if isinstance(rec.get("sent"), dict) else {}
    now_ = None if rec and job.get("target") == "h3" else job.get("target")  # a paid run's take is never a local one
    target = (route_target(route) if route else None) or was.get("target") or now_
    grade, mw = (None, made_with(L, job, f)) if target == "h3" else (None, own_made(L, job)) if target == OWN else sent_of(rec, L, job)
    take = {"n": n, "path": store_path(L, f), "usd": usd, "date": date or now(), "request_id": request_id,
            "verdict": "pending", "notes": [], "sha1": sha, "bytes": size, "grade": grade or job_grade(job),
            "target": target, "made_with": mw}
    job["takes"].append(take)
    sup = cut.decide(L.data, job_scene(L.data, job), job, take, verdict) if verdict != "pending" else []
    if verdict == "approved":  # used in the film: a run like any other
        job.pop("rehearses", None)
    if note:  # a decided take's note is the director's verdict note; a pending take's is the registrar's
        add_note(take, note, t, "director" if verdict != "pending" else writer(), date)
    if r and target not in ("h3", OWN) and mw is None:
        add_note(take, "what this version was made with is not known: its run could not keep it", None, writer(), date)
    return take, sup


def lint_fact(lint) -> str:
    if not lint:
        return "prompt lint: not run on this route"
    if lint.get("ok"):
        return "prompt lint: pass"
    return f"prompt lint: {len(lint.get('failures') or [])} finding(s), gone on with: {lint.get('override')}"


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
    "whether the director looked at each file this sends",
    "a change made by editing production.json or its log by hand",
    "whether a file job.json sends has changed when it is not in the project library (it has no registered "
    "sha1; `registered_sha1` is null and `changed` is null)",
    "files a runner sends beyond job.json's inputs, the take's clip and its library references",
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
    """What a start of this job would send, as facts; read-only. The shape: ledger-commands.md (`fp sends`).
    problems: plain sentences, each one a reason the run cannot be made (a file that is gone, no prompt). notices: what
    is missing before it (missing_before), what a hand-written job.json leaves out, and what changed since the job last
    ran, or since its prompt in use was written. They stop nothing. package_drift: the generated package no longer
    matches the job; the desk writes it again before a run, and a run by hand stops on it (run_gate)."""
    jid, sid, data = job["id"], sc["id"], L.data
    log = data.get("log") or []
    cur = current(slot("job", job, "prompt"))
    problems: list[str] = []
    notices: list[str] = missing_before(L, sc, job)
    jf = L.dir / "jobs" / jid / "job.json"  # a Seedance job's inputs: what seedance_* uploads
    try:
        spec = json.loads(jf.read_text(encoding="utf-8")) if jf.is_file() else {}
        ji = spec.get("inputs")
    except (OSError, UnicodeDecodeError, ValueError, AttributeError):
        spec, ji = {}, None
        problems.append(f"jobs/{jid}/job.json does not parse: what the run sends cannot be read")
    if job.get("archived"):
        problems.insert(0, ARCHIVED)
    ji = ji if isinstance(ji, dict) else None
    prompt = None
    at, since = None, {"date": None, "what": None}  # the log entry changes are counted from
    if cur is None:
        problems.append(f"take {jid} has no prompt yet")
    else:
        marks = tuple([f"{jid} prompt {cur['v']} {x}" for x in ("registered", "approved", "kept", "in use")]
                      + [f"adopt {jid} prompt {cur['v']} "])
        runs = tuple(f"take {jid}/{t.get('n')} added" for t in job["takes"]
                     if isinstance(t, dict) and not (t.get("made_with") or {}).get("own"))  # the director's own file sent nothing
        at = next((i for i in range(len(log) - 1, -1, -1)
                   if str(log[i].get("event", "")).startswith(marks + runs)), None)
        if at is not None:
            event = str(log[at].get("event"))
            since = {"date": log[at].get("date"),
                     "what": f"version {event.split('/', 1)[1].split()[0]}" if event.startswith("take ") else
                     f"prompt {cur['v']} was written"}
        at_, x, path = files_.named(L.dir, cur["path"]), cur, cur["path"]
        named = (ji or {}).get("prompt_file") if job.get("target") != "h3" else None
        if isinstance(named, str) and named and (other := files_.named(L.dir, named, jf.parent)).file != at_.file:
            at_ = other  # the run sends the file job.json names, whichever version is in use
            path = at_.stored if isinstance(at_, files_.WorldPath) else at_.file.name
            x = next((x for x in job["prompt"]["versions"] if isinstance(x, dict) and isinstance(x.get("path"), str)
                      and files_.named(L.dir, x["path"]).file == at_.file), {})
            notices.append(f"the take's inputs name {'prompt ' + str(x.get('v')) if x else path}: the run sends that, not "
                           f"{cur.get('v')}, the one in use")
        outside = outside_prompt(L, job) or (None if isinstance(at_, files_.WorldPath) else
                                             f"jobs/{jid}/job.json names a prompt outside this world: name one inside it")
        sha, size, exists = (None, None, at_.file.is_file()) if outside else _sha_now(at_.file)
        said = x.get("v") or path
        prompt = {"path": path, "v": x.get("v"), "kept": x.get("verdict") in KEEP_MARKS,
                  "registered_sha1": x.get("sha1"), "sha1_now": sha, "bytes": size, "exists": exists,
                  "matches_registered": (sha == x.get("sha1")) if sha and x.get("sha1") else None}
        sends = None  # the words that go out, once they were read
        if outside:
            problems.append(outside)
        elif not exists:
            problems.append(f"prompt {said} of take {jid} is missing on disk: {path}. Write a new version")
        elif not (sends := files_.words(at_, L.data)).strip():
            problems.append(f"prompt {said} of take {jid} is empty")
        elif idents.left_open(sends.decode("utf-8", "replace")):
            problems.append(f"prompt {said} of take {jid} speaks of somebody who is not in this world any more ({idents.left_open(sends.decode('utf-8', 'replace'))}). "
                            "Write their name in it")
        elif x.get("sha1") and sha != x["sha1"]:
            notices.append(f"the prompt's file was edited after it was saved as {said}: the run sends the edited words")

    def later(prefixes) -> list[dict]:
        """Log entries after `at`, in order (the log is append-only; same-second entries keep their order)."""
        return [] if at is None else [e for e in log[at + 1:] if str(e.get("event", "")).startswith(prefixes)]

    left = []  # what a job.json written by hand does not send
    listed = {name: x for name, x in files_.job_files(L.dir, jf.parent, ji or {}).items() if name != "prompt"}  # job.json's own
    by_hand = {x.file for x in listed.values()} \
        if ji is not None and job.get("target") != "h3" and not spec.get("written_by") else None

    def leaves_out(path) -> bool:
        return by_hand is not None and abs_path(L, path or "").resolve() not in by_hand

    files = []
    lib = {x["id"]: shelf.flat(x) for x in library_of(data)}
    clip = job.get("clip") or {}
    guide = clip.get("path") or (job.get("inputs") or {}).get("video")
    if guide and leaves_out(guide):
        left.append("the guide clip")
    elif guide:
        sha, size, exists = _sha_now(abs_path(L, guide))
        reg = clip.get("sha1") if clip.get("path") == guide else None
        files.append({"role": "guide", "ref": None, "path": guide, "bytes": size, "exists": exists,
                      "registered_sha1": reg, "sha1_now": sha,
                      "changed": (sha != reg) if exists and reg else (None if exists else True),
                      # a job with a prompt version refuses a new clip (it must be a new job)
                      "changed_since": False if at is not None else None})
    if ref := carry_of(sc, job):
        t = cut.take_ref(data, ref) or {}
        sha, size, exists = _sha_now(abs_path(L, t["path"])) if t.get("path") else (None, None, False)
        render, says = load_targets().h3_render, None
        if exists:
            try:
                says = load_targets().carried_said(f"version {ref.split('/')[1]} of {ref.split('/')[0]}", render.tail_of(abs_path(L, t["path"]))["sound"])
            except render.Refused:
                pass  # the package says why
        files.append({"role": "opening", "ref": None, "says": says,
                      "path": t.get("path"), "bytes": size, "exists": exists, "registered_sha1": t.get("sha1"), "sha1_now": sha,
                      "changed": (sha != t["sha1"]) if exists and t.get("sha1") else (None if exists else True), "changed_since": None})
        if prompt and sends:
            prompt["as_sent"] = render.carried_words(sends.decode("utf-8", "replace").strip())
    entries = [(r.get("ref"), r.get("role")) for r in job.get("refs") or []]
    if job.get("target") == "h3":
        entries += [(x.get("panel"), "panel") for x in (job.get("h3") or {}).get("segments") or []]
    for rid, role in entries:
        e = lib.get(rid)
        if e is None:
            files.append({"role": role, "ref": rid, "path": None, "bytes": None, "exists": False,
                          "registered_sha1": None, "sha1_now": None, "changed": True, "changed_since": None})
            problems.append(f"{role} {rid} is not in the project library: remove it from take {jid} or add the file")
            continue
        if leaves_out(e.get("path")):
            left.append(f"{role} {rid}")
            continue
        sha, size, exists = _sha_now(abs_path(L, e.get("path") or ""))
        hit = later((f"job {jid} ref {rid} ", f"job {jid} segment"))
        hit = [x for x in hit if f" {rid} " in f" {x.get('event')} ".replace(":", " ").replace(",", " ")
               .replace(".", " ")]
        item = {"role": role, "ref": rid, "path": e.get("path"), "bytes": size, "exists": exists,
                "registered_sha1": e.get("sha1"), "sha1_now": sha,
                "changed": (sha != e.get("sha1")) if exists else True,
                "changed_since": bool(hit) if at is not None else None}
        files.append(item)
        if not exists:
            problems.append(f"{role} {rid} is missing on disk: {e.get('path')}")
        elif item["changed"]:
            notices.append(f"{role} {rid}: the file {e.get('path')} changed since it was added to the library")
        elif hit:
            notices.append(f"{role} {rid} was added or changed since {since['what']}")
    if left:
        notices.append(f"the take's inputs were written by hand and leave out {', '.join(left)}: the run does not send "
                       f"{'it' if len(left) == 1 else 'them'}")
    by_path = {}
    for x in lib.values():
        try:
            by_path[abs_path(L, shelf.path(x) or "").resolve()] = shelf.flat(x)
        except OSError:
            pass
    sent = {abs_path(L, x["path"]).resolve() for x in files if x.get("path")}
    for name, x in listed.items():
        if x.file in sent:
            continue
        sent.add(x.file)
        e, role = by_path.get(x.file), name.split(" ")[0]
        sha, size, exists = _sha_now(x.file)
        reg = e.get("sha1") if e else None
        item = {"role": role, "ref": e["id"] if e else None, "path": x.stored, "bytes": size, "exists": exists,
                "registered_sha1": reg, "sha1_now": sha,
                "changed": (sha != reg) if exists and reg else (None if exists else True), "changed_since": None}
        files.append(item)
        if not exists:
            problems.append(f"job.json sends {item['path']}, which is missing on disk")
        elif item["changed"]:
            notices.append(f"{role} {e['id']}: the file {item['path']} changed since it was added to the library")
    for f in files:
        if f["role"] == "guide" and f["exists"] is False:
            problems.append(f"the guide video {f['path']} is missing on disk")
        elif f["role"] == "guide" and f["changed"]:
            notices.append(f"the guide video {f['path']} changed since the take was made")
    gone = [e for e in later((f"job {jid} ref ", f"job {jid} refs cleared", f"job {jid} segments cleared"))
            if "removed" in str(e.get("event")) or "cleared" in str(e.get("event"))]
    if gone:
        notices.append(f"a reference was removed since {since['what']}")
    mine = (cur or {}).get("for")  # a prompt is written for one model, and each model has its own
    if mine and mine != job.get("target"):
        notices.append(f"prompt {cur['v']} was written for {load_targets().TARGETS.get(mine, {}).get('label', mine)}")
    moved = []  # the job's target, length and H3 settings (its h3 block, segments included)
    for e in later((f"job {jid} set: ", f"job {jid} updated ", f"job {jid} segment ")):
        text = str(e.get("event"))
        parts = text.split("set: ", 1)[1].split("; ") if "set: " in text else []
        what = [name for name, pre in (("target", "target "), ("length", "duration "), ("H3 settings", "h3 "))
                if any(p.startswith(pre) for p in parts)]
        if text.startswith(f"job {jid} segment "):
            what.append("H3 settings")
        moved += [x for x in what if x != "target" or not mine]
    if moved:
        notices.append(f"the {' and '.join(dict.fromkeys(moved))} changed since {since['what']}")
    sent_by = {"refs": "references", "target": "target", "duration_s": "length", "route": "route", "quality": "quality", "h3": "H3 settings",
               "shots": "shots", "clip": "clip", "inputs": "inputs"}  # a revert is known by what it changed, not its words
    back = [sent_by[c["path"][4]] for e in ([] if at is None else log[at + 1:]) if e.get("reverts")
            for c in e.get("changes") or [] if c["path"][:4] == ["scenes", sid, "jobs", jid] and c["path"][4:5]
            and c["path"][4] in sent_by]
    if back:
        notices.append(f"the {' and '.join(dict.fromkeys(back))} went back to an earlier state since {since['what']}")
    try:
        drift = package_drift(L, sc, job)
    except UserError as e:
        drift = None
        problems.append(f"the package of take {jid} could not be compiled ({e})")
    return {"job": jid, "scene": sid, "target": job.get("target"), "route": job.get("route"),
            "grade": job_grade(job), "duration_s": job.get("duration_s"), "prompt": prompt, "since": since,
            "files": files, "package_drift": drift, "problems": problems, "notices": notices, "cannot_know": SEND_CANNOT_KNOW}


def cmd_sends(a):
    L = Ledger(a.project).load()
    kind_type, job, sc = resolve_scope(L.data, a.jid)
    if kind_type != "job":
        raise UserError(f"{a.jid} is a {kind_type}, not a take")
    f = send_facts(L, sc, job)
    if a.json:
        print(json.dumps(f, indent=2, ensure_ascii=False))
        return 0
    pr = f["prompt"]
    print(f"take {f['job']} ({f['scene']}): {f['grade']}, target {f['target']}, route {f['route']}, "
          f"{num(f['duration_s'] or 0)} s")
    print("prompt: " + ("none" if pr is None else
                        f"{pr['v'] or 'the file'}{' kept' if pr['kept'] else ''} {pr['path']}, file "
                        + {True: "matches", False: "DIFFERS", None: "not checked"}[pr["matches_registered"]]
                        ))
    for x in f["files"]:
        print(f"  {x['role']:<9} {x['ref'] or '-':<5} {x['path']}  {x['bytes'] if x['bytes'] is not None else '?'} "
              f"bytes" + ("  CHANGED" if x["changed"] else "") + ("  new since the last run or prompt" if x["changed_since"] else ""))
    if f["package_drift"] is not None:
        print("package: " + ("matches the compile" if not f["package_drift"] else
                             "differs: " + ", ".join(f["package_drift"][:6])))
    for p_ in f["problems"]:
        print(f"problem: {p_}")
    for n_ in f["notices"]:
        print(f"notice: {n_}")
    print(f"sends: {len(f['files'])} file(s), {len(f['problems'])} problem(s)")
    return 0


def run_gate(job_dir, strict: bool = False) -> tuple[bool, str]:
    """Runner preflight for --go: (may it start, one line). A run does not start when send_facts finds a problem, or
    when the generated package no longer matches the job (it would send what the job was). What is missing or changed is
    listed in the line and stops nothing. The grade and the approvals are not read. strict=True makes a folder with no
    ledger, or a job the ledger does not list, fail closed. Never raises."""
    try:
        job_dir = Path(job_dir).resolve()
        L, job, sc = job_ledger(job_dir)
        if L is None:
            return (False, f"ledger: no {LEDGER} above {posix(job_dir)}; strict gate refused") if strict else (
                True, f"ledger: no {LEDGER} above {posix(job_dir)}; nothing to check"
            )
        if job is None:
            if strict:
                return False, f"ledger: {L.data.get('project')} has no registered take {job_dir.name}; strict gate refused"
            return True, (f"ledger: {L.data.get('project')} has no take {job_dir.name}; nothing to check, and a video will "
                          f"not be registered")
        jid, grade, s = job["id"], job_grade(job), send_facts(L, sc, job)
        problems, notes = list(s["problems"]), s["notices"]
        if s["package_drift"]:
            problems.append(f"jobs/{jid}/package.json differs from what the take compiles to now "
                            f"({', '.join(s['package_drift'][:6])}): fp package {L.cli} {jid} --write")
        if problems:
            more = f" ({len(problems) - 1} more: fp sends {L.cli} {jid})" if len(problems) > 1 else ""
            return False, f"ledger: take {jid} cannot run: {problems[0]}{more}"
        return True, f"ledger: take {jid} is a {grade}" + (f"; notices: {' | '.join(notes)}" if notes else "")
    except (UserError, LedgerError, OSError) as e:
        return False, f"ledger: {e}; --go waits until the ledger reads"
    except Exception:  # an entry with a shape no command writes
        return False, f"ledger: the entry of take {Path(job_dir).name} does not read; --go waits until it does"


def named_in(world: Path, f: Path) -> dict[str, str]:
    """{id: name} of who and what a prompt's file speaks of, as they are called now, and {scene/line: its words} of the lines it has said; {} when its words
    are as they stand."""
    try:
        raw = f.read_bytes()
    except OSError:
        return {}
    ids, said = idents.ids_in(raw), idents.said_in(raw)
    names, lines = idents.world_names(world) if ids else {}, idents.world_lines(world) if said else {}
    return {**{i: names[i]["name"] for i in ids if i in names}, **{k: lines[k]["text"] for k in said if k in lines}}


def digest(x) -> str:
    return hashlib.sha1(json.dumps(x, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def run_mark(job_dir: Path, route: str, spec: dict, files: dict[str, tuple[Path, str | None]]) -> dict[str, str]:
    """Everything a paid run of job.json `spec` sends, as {what it is: a hash}. files: {"prompt", "image 1", ...: (the
    file, its sha1)}. The desk gives it to the page with what it shows, the press sends it back, and the runner, handed
    it with the price, sends only what it marks."""
    proj = next(d for d in (job_dir, *job_dir.parents) if (d / LEDGER).is_file())
    inp = spec["inputs"] if isinstance(spec.get("inputs"), dict) else {}
    lists = {"prompt_file", "reference_images", "reference_videos", "reference_audios"}
    settings = [route, {k: v for k, v in inp.items() if k not in lists}, {k: spec[k] for k in ("model", "version") if k in spec}]
    rel = lambda f: x.stored if isinstance(x := files_.named(proj, f), files_.WorldPath) else f.name  # noqa: E731
    called = named_in(proj, files["prompt"][0])
    return {"the prompt": str(files["prompt"][1]), "the run's settings": digest(settings),
            **({"the names and lines in the prompt": digest(called)} if called else {}),
            **{f"{name}, {rel(f)}": str(sha) for name, (f, sha) in files.items() if name != "prompt"}}


def job_json_files(jdir: Path, spec: dict) -> dict[str, Path]:
    """The files a job.json sends, by the names of run_mark."""
    return {name: x.file for name, x in files_.job_files(base.world_of(jdir) or jdir, jdir, spec["inputs"]).items()}


def sent_facts(L: Ledger, job: dict, spec: dict, files: dict[str, tuple[Path, str | None]],
               package: bytes | None = None) -> dict:
    """What a run of job.json `spec` sends, as a take remembers it (package_facts); files: as run_mark, each with the
    sha1 of the bytes sent. The package.json next to it names the references only where it holds this same job.json."""
    prompt, sent = files["prompt"], [x for name, x in files.items() if name != "prompt"]
    sha, base = dict(sent), {"package_sha1": None, "compiled": None}
    hand = spec.get("written_by") != load_targets().WRITTEN_BY
    try:
        pkg = json.loads(package.decode("utf-8")) if package and not hand else {}
        pkg = pkg if pkg.get("job_json", {}).get("spec") == spec else {}
    except (ValueError, TypeError, AttributeError):
        pkg = {}
    part = pkg.get("prompt") or {}
    v = next((x.get("v") for x in reversed((job.get("prompt") or {}).get("versions") or [])
              if abs_path(L, x["path"]).resolve() == prompt[0] and x.get("sha1") in (None, prompt[1])), None)
    if v is None:
        v = part.get("v") if part.get("sha1") == prompt[1] else store_path(L, prompt[0])
    if pkg:
        base = {"package_sha1": hashlib.sha1(package).hexdigest(), "compiled": pkg.get("compiled")}
        refs = [{"id": r.get("id"), "sha1": sha.get(abs_path(L, r["path"]).resolve(), r.get("sha1")), "role": r.get("role")}
                for r in pkg.get("refs") or []]
        guide = abs_path(L, pkg["guide"]["path"]).resolve() if pkg.get("guide") else None
    else:
        library = {abs_path(L, shelf.path(e)).resolve(): e["id"] for e in library_of(L.data) if shelf.path(e)}
        roles = {r.get("ref"): r.get("role") for r in job.get("refs") or []}
        clip = (job.get("clip") or {}).get("path") or (job.get("inputs") or {}).get("video")
        clip = abs_path(L, clip).resolve() if clip else None
        guide = clip if clip in sha else next((f for name, (f, _) in files.items() if name.startswith("video ")), None)
        ids = [(library.get(f) or store_path(L, f), h) for f, h in sent if f != clip]
        refs = [{"id": i, "sha1": h, "role": roles.get(i)} for i, h in ids]
    called = named_in(L.dir, prompt[0])
    return {**base, "prompt": {"v": v, "sha1": prompt[1]}, **({"names": called} if called else {}), "refs": refs, "guide_sha1": sha.get(guide),
            "duration_s": spec["inputs"].get("duration"), "resolution": spec["inputs"].get("resolution"),
            "draft": bool(spec["inputs"].get("draft")), "settings": versions.settings_of_inputs(spec["inputs"]), "segments": [], "sent": "hand" if hand else "job",
            "shots": shots_made(L, job)}


def sent_record(job_dir, spec: dict, files: dict, package: bytes | None) -> dict | None:
    """Runner hook, before anything is sent: what take_N.json keeps of it, beside the request's id, for whoever registers
    the take, whenever that is. None: it could not be told. Never raises."""
    try:
        L, job, _ = job_ledger(Path(job_dir).resolve())
        return {"grade": job_grade(job), "target": job.get("target"),
                "made_with": sent_facts(L, job, spec, files, package)} if job else None
    except Exception:  # a record is no reason to stop a run
        return None


# the paid requests of a job's folder: core/requests_store.py
send_lock, sending = requests_store.send_lock, requests_store.sending
clear_unanswered, answer_request, which_open = requests_store.clear, requests_store.find, requests_store.which_open


def open_request(r: requests_store.PaidRequest) -> dict:
    """An open request as a page gets it; request_id: the provider's id, when its run saw one."""
    return {"take": r.take, "said": r.said, "running": r.state == requests_store.ASKED,
            "unread": "held" if r.state == requests_store.WHOSE else r.unread, "request_id": r.seen_id}


def unanswered(jdir: Path) -> list[dict]:
    """The paid requests of a job folder that are open here."""
    return [open_request(r) for r in requests_store.open_of(jdir)]


def request_held(jdir: Path, rid: str) -> str | None:
    """Where the world of this job folder has the provider's request `rid` already, in words: a take, or a run's record.
    Raises when it is in none of them and one cannot be opened now."""
    L = job_ledger(jdir)[0]
    if L is None:
        return None
    for jb in (jb for sc in L.data["scenes"] for jb in sc["jobs"]):
        if t := cut.take_of_request(jb, rid):
            return f"request {rid} is already version {t['n']} of {jb['id']}"
    r = requests_store.by_id(requests_store.of_world(L.dir, away={}), rid)
    return f"request {rid} is already the one in {r.file.name} of {r.folder.name}" if r else None


def sent_of(rec: dict, L: Ledger | None = None, job: dict | None = None) -> tuple[str | None, dict | None]:
    """(the job's grade when it was sent, what the take was made with) as a run's record holds them; (None, None): none.
    With L, a record written while the ledger did not read (`unread`: the run's bare facts) is told now."""
    s = rec["sent"] if isinstance(rec.get("sent"), dict) else {}
    mw, bare = s.get("made_with"), s.get("unread")
    if mw is None and L and job and isinstance(bare, dict):
        try:
            jdir, package = L.dir / "jobs" / job["id"], bare.get("package")
            mw = sent_facts(L, job, bare["spec"], {k: ((jdir / f).resolve(), sha) for k, (f, sha) in bare["files"].items()},
                            package.encode("utf-8") if package else None)
        except (KeyError, TypeError, ValueError, AttributeError):  # not a shape the runner writes
            mw = None
    if not (isinstance(mw, dict) and isinstance(mw.get("prompt"), dict) and mw.get("sent") in ("hand", "job")
            and all(isinstance(mw.get(k), list) and all(isinstance(x, dict) for x in mw[k]) for k in ("refs", "segments"))):
        return None, None
    return s.get("grade"), naming.sent_then(L, job, mw) if L and job else mw


def sends_now(L: Ledger, job: dict, pkg: dict) -> dict | None:
    """What a run of the job would send now, to hold a take against: its compile's facts, or a hand-written job.json's
    own, which is what is sent then. None: that file does not read."""
    if (pkg.get("job_json") or {}).get("by") != "hand":
        return package_facts(pkg)
    jdir = L.dir / "jobs" / job["id"]
    try:
        spec = json.loads((jdir / "job.json").read_text(encoding="utf-8"))
        return sent_facts(L, job, spec, {k: (f, file_sha1(f) if f.is_file() else None)
                                         for k, f in job_json_files(jdir, spec).items()})
    except (OSError, ValueError, TypeError, KeyError, AttributeError, UserError):
        return None


def comparable(mw: dict, now_: dict | None) -> bool:
    """A take whose record is of the job's own fields says nothing of what a hand-written job.json sent."""
    return bool(now_) and (now_.get("sent") != "hand" or bool(mw.get("sent")))


def record_take(job_dir, take_path, *, usd, request_id, route, lint=None, error=None) -> str:
    """Runner hook: register a downloaded take, or a failed paid request's record, as a pending take of the job named
    by its folder, in the ledger found above that folder. Never raises: a ledger problem must not lose a paid take;
    the returned line says what happened. A request id already in the job's takes is not added twice."""
    try:
        job_dir = Path(job_dir).resolve()
        proj = next((d for d in (job_dir, *job_dir.parents) if (d / LEDGER).is_file()), None)
        if proj is None:
            return f"ledger: no {LEDGER} above {posix(job_dir)}; version not registered"
        with ledger_lock(proj):
            return _record_take(job_dir, Path(take_path).resolve(), usd, request_id, route, lint, error)
    except (UserError, LedgerError, OSError) as e:
        return f"ledger: {e}; version not registered"
    except Exception:  # an entry with a shape no command writes
        return f"ledger: the entry of take {Path(job_dir).name} does not read; version not registered"


def _record_take(job_dir: Path, f: Path, usd, request_id, route, lint, error) -> str:
    """record_take's body, under the ledger lock."""
    L, job, _ = job_ledger(job_dir)
    if L is None:
        return f"ledger: no {LEDGER} above {posix(job_dir)}; version not registered"
    if job is None:
        return (f"ledger: {L.data.get('project')} has no take {job_dir.name}; version not registered (register it: "
                f"fp job {L.cli} <sid> add {job_dir.name} ..., then fp take {L.cli} {job_dir.name} add {posix(f)})")
    try:
        take, _ = add_take(job, f, L, usd=usd, request_id=request_id, route=route)
    except UserError as e:
        return f"ledger: {e}; nothing added"
    note = f"runner {route}, request {request_id}"
    if usd is not None:
        note += f"; usd {money(usd)} is the runner's price estimate"
    note += f"; {lint_fact(lint)}"
    if error:
        note += (f"; FAILED at the provider: {error}; no video; billing not confirmed: check the dashboard, then "
                 f"fp take {L.cli} {job['id']} {take['n']} price --usd X")
    add_note(take, note, None, writer())
    L.save(f"take {job['id']}/{take['n']} added by the {route} runner (pending): {take['path']} {money(usd)}"
           + (" FAILED" if error else ""))
    return f"ledger: version {job['id']}/{take['n']} registered (pending) {money(usd)} in {L.data.get('project')}"


def answered_by(L: Ledger, job: dict, request_id: str | None, n: int | None) -> float | None:
    """`take add --request-id` of a paid request that got no answer: the id closes it, so the money counts once and the take
    is made with what that request sent. Returns its price; None: this id belongs to no open request."""
    jdir = L.dir / "jobs" / job["id"]
    if n is not None and not request_id:
        raise UserError("--asked goes with --request-id: the id of the request that version N asked for")
    if not request_id or request_held(jdir, request_id):  # add_take refuses it, or has its record
        return None
    try:
        n = which_open(jdir, n)
        r = answer_request(jdir, n, request_id) if n is not None else None
    except OSError:
        raise UserError("the paid requests of this take could not be read; the video was not added")
    if n is not None and not r:
        raise UserError(f"the request of version {n} is not open any more; look again")
    return r.usd if r else None


def _paid_for(L: Ledger, job: dict, given: list[str], request_id: str | None) -> bool:
    """Whether a video given to `take add` is what a request of the job was asked for: that one comes in, whatever became of the job."""
    jdir = L.dir / "jobs" / job["id"]
    return bool(given and requests_store.of_take(jdir, abs_path(L, given[0]), request_id) or request_id and requests_store.open_of(jdir))


def cmd_take(a):
    L = Ledger(a.project).load()
    kind_type, job, _ = resolve_scope(L.data, a.jid)
    if kind_type != "job":
        raise UserError(f"{a.jid} is a {kind_type}, not a take")
    args = a.args
    if a.t is not None and not a.note:
        raise UserError("--t anchors a --note; give the note too")
    symptoms = take_symptoms(a.symptom)
    rejecting = (args[0] == "add" and a.verdict == "rejected") or (len(args) == 2 and args[1] == "reject")
    check_symptoms(symptoms, "rejected" if rejecting else None, f"fp take {L.cli} {job['id']} N reject --symptom K")
    if job.get("archived") and (a.verdict == "approved" or args[1:] == ["approve"] or args[0] == "add" and not _paid_for(L, job, args[1:], a.request_id)):
        raise refusal(ARCHIVED_FIRST)
    if args[0] == "add":
        if len(args) != 2:
            raise UserError("fp take <p> <jid> add <path> [--usd X] [--request-id ID [--asked N]] [--note ... [--t SEC]] "
                            "[--date ISO] [--verdict approved|rejected|pending]")
        if a.usd is not None and a.usd < 0:
            raise UserError("--usd must be >= 0")
        check_date(a.date)
        verdict = a.verdict or "pending"
        f = no_model(need_file(L, args[1]))
        known = answered_by(L, job, a.request_id, a.asked)
        a.usd = known if a.usd is None else a.usd
        take, sup = add_take(job, f, L, a.usd, a.request_id, a.date, verdict, a.note, a.t)
        if symptoms:
            take["symptoms"] = symptoms
        n = take["n"]
        tail = f"; superseded take {', '.join(str(x['n']) for x in sup)}" if sup else ""
        tail += f"; symptoms {', '.join(symptoms)}" if symptoms else ""
        L.save(f"take {job['id']}/{n} added ({verdict}): {take['path']} {money(a.usd)}"
               + (f" ({a.note})" if a.note else "") + tail)
        print(f"version {job['id']}/{n} registered ({verdict}{tail.replace('superseded take', 'superseded version')}) {money(a.usd)}: {take['path']}")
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
            add_note(take, a.note, None, writer())
        L.save(f"take {job['id']}/{take['n']} price {money(a.usd)} (was {money(was)})"
               + (f": {a.note}" if a.note else ""))
        print(f"version {job['id']}/{take['n']} price {money(a.usd)} (was {money(was)})")
        return 0
    if len(args) == 2 and args[1] == "name":
        if a.name is None:
            raise UserError("fp take <p> <jid> <N> name --name \"...\"")
        take = find_take(job, args[0])
        take["name"] = a.name.strip() or None
        L.save(f"take {job['id']}/{take['n']} named {take['name'] or '-'}")
        print(f"version {job['id']}/{take['n']} named {take['name'] or '-'}")
        return 0
    if len(args) == 2 and args[1] == "remove":
        return things.remove_take(sys.modules[__name__], L, job_scene(L.data, job), job, find_take(job, args[0]))
    if len(args) == 2 and args[1] == "draft":
        return _draft_take(L, a, job, find_take(job, args[0]))
    if len(args) != 2 or args[1] not in ("approve", "reject"):
        raise UserError("fp take <p> <jid> <N> approve|reject [--note ...] [--t SEC]   |   <N> draft   |   <N> price --usd X   |   <N> remove")
    if a.usd is not None or a.request_id is not None or a.date or a.verdict:
        raise UserError("--usd, --request-id, --date and --verdict apply to take add")
    take = find_take(job, args[0])
    verdict = "approved" if args[1] == "approve" else "rejected"
    sup = cut.decide(L.data, job_scene(L.data, job), job, take, verdict)
    if verdict == "approved" and job.pop("rehearses", None):  # used in the film after all: a run like any other
        print(f"take {job['id']} is one of the film's takes now, no rehearsal")
    if symptoms:  # symptoms belong to the take's current rejection: a new verdict replaces or clears them
        take["symptoms"] = symptoms
    else:
        take.pop("symptoms", None)
    if a.note:
        add_note(take, a.note, a.t, "director")
    if verdict == "rejected":  # approved, its flags stay open: nothing they name was addressed
        review_flags.close(L.data, f"take:{job['id']}/{take['n']}", "the version was rejected", [take.get("path") or ""])
    tail = f"; superseded take {', '.join(str(x['n']) for x in sup)}" if sup else ""
    tail += f"; symptoms {', '.join(symptoms)}" if symptoms else ""
    L.save(f"take {job['id']}/{take['n']} {verdict}" + (f": {a.note}" if a.note else "") + tail)
    print(f"version {job['id']}/{take['n']} {verdict}{tail.replace('superseded take', 'superseded version')}")
    for x in same_failure_notices_job(job) if verdict == "rejected" else ():
        print(f"notice: {x}")


def _draft_take(L: Ledger, a, job: dict, take: dict) -> int:
    """fp take N draft: no word on it any more, neither final nor set aside. It leaves every cut, as one that is set aside does."""
    if a.usd is not None or a.request_id is not None or a.date or a.verdict or a.note or a.t is not None:
        raise UserError("take draft takes no options")
    n = take["n"]
    if cut.no_video(take):
        raise refusal(f"Version {n} has no video, so it cannot be a draft.")
    if take.get("verdict") in (None, "pending"):
        print(f"version {job['id']}/{n} is a draft already")
        return 0
    cut.decide(L.data, job_scene(L.data, job), job, take, "pending")
    take.pop("symptoms", None)
    L.save(f"take {job['id']}/{n} back to draft")
    print(f"version {job['id']}/{n} back to draft")
    return 0


def check_symptoms(symptoms, verdict: str | None, how: str | None = None) -> None:
    if symptoms and verdict != "rejected":
        raise refusal("Symptoms go with a rejection: they say why the version failed.", how)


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
        c = cuts.in_use(cuts.start(film))
        c["finished"] = {**{k: v for k, v in (c["finished"] or {}).items() if k == "evidence"}, **gate}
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
    not_over_kept(L, f)
    inputs, was, before = previs_inputs(L, a.kind, f), rows_.of(obj) if a.kind == "beats" else [], sl.get("current")
    entry = new_version(L, sl, f, note=a.note, v=norm_v(a.v) if a.v else None, date=a.date)
    copy = prompt_brought_in(L, obj, a.kind, entry)
    if inputs:
        entry["inputs"] = inputs
    events = []
    if a.verdict != "pending":
        entry["verdict"] = a.verdict
        if a.verdict == "approved":
            sl["current"] = entry["v"]
    if a.kind == "beats":
        _beats_come(L, obj, entry, f.read_bytes(), was, None)
    if a.kind == "plan" and sl["current"] == entry["v"]:
        entry["track"] = plan_track(f)
        events = use_plan(L, obj, entry, before)
    elif a.kind == "plan":  # beside the one in use: its rows are its file's
        _plans_in(L, L.data)
    writes = _script_use(L, obj, entry, before) if a.kind == "script" and kind_type == "film" and sl["current"] == entry["v"] else []
    save_or_drop(L, copy, f"adopt {oid(obj)} {a.kind} {entry['v']} ({a.verdict}): {entry['path']}", *events, writes=writes)
    print(f"{oid(obj)} {a.kind} {entry['v']} adopted ({a.verdict}); current {sl['current']}: {entry['path']}")


# --------------------------------------------------------------------------- what a change touches (Part 6)
FLAG_BY = (*assistants.ASSISTANTS, "director", "platform")
FLAG_STATES = ("open", "addressed", "task", "ignored")
REPORT_BY = tuple(assistants.ASSISTANTS)  # who looked at a picture or a video
LENGTH_TOL_S = 0.5


PACKAGE_VOLATILE = ("compiled", "written_by", "generated_by", "grade", "verdict")  # stamps and marks: never a difference
# in what the run sends (verdict: the prompt's, in packages written before it was dropped)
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
            raise UserError(f"the compile of take {job['id']} failed inside targets.py")
    now_ = json.loads(json.dumps(compiled, default=str))  # the form it would be written in
    return _diff_paths(written, now_)


def package_facts(pkg: dict) -> dict:
    """The fields of a compiled package a take remembers and `fp affected` compares: prompt version and sha1, each
    ref's id, sha1 and role, the guide's sha1, the duration, a chain's segments (panel id, its sha1, seed), and the version it continues
    from with its sha1 (carries; none: nothing). settings: read by versions.changed alone."""
    prompt = pkg.get("prompt") if isinstance(pkg.get("prompt"), dict) else None
    guide = pkg.get("guide") if isinstance(pkg.get("guide"), dict) else None
    cont = pkg.get("continuity") if isinstance(pkg.get("continuity"), dict) else {}
    carries = cont.get("carries")
    segs = cont.get("segments") if cont.get("mode") == "chain" and isinstance(cont.get("segments"), list) else []
    return {"prompt": {"v": prompt.get("v"), "sha1": prompt.get("sha1")} if prompt else None,
            "refs": [{"id": r.get("id"), "sha1": r.get("sha1"), "role": r.get("role")}
                     for r in pkg.get("refs") or [] if isinstance(r, dict)],
            "guide_sha1": guide.get("sha1") if guide else None, "duration_s": pkg.get("duration_s"), "settings": versions.settings_of(pkg),
            "segments": [{"panel": x.get("panel"), "sha1": x.get("sha1"), "seed": x.get("seed")}
                         for x in segs if isinstance(x, dict)],
            **({"carries": {"take": carries.get("take"), "sha1": carries.get("sha1")}} if carries else {})}


def again_of(L: Ledger, job: dict, video: Path | None) -> dict:
    """{"again": {part, from}} of a video that was made by making one part of an earlier version again: the parts kept beside it say so."""
    render = load_targets().h3_render
    try:
        got = render.read_parts(render.parts_folder(video), whole=False) if video else {}
    except render.Refused:
        return {}
    if not got.get("again"):
        return {}
    was = next((t["n"] for t in job["takes"] if t.get("path") and render.parts_folder(abs_path(L, t["path"])).name == got.get("kept")), None)
    return {"again": {"part": got["again"], "from": was}}


def made_with(L: Ledger, job: dict, video: Path | None = None) -> dict | None:
    """A take's snapshot of jobs/<jid>/package.json at registration; None when there is none or it does not parse.
    Never raises (record_take must not lose a paid take)."""
    try:
        f = L.dir / "jobs" / job["id"] / "package.json"
        if not f.is_file():
            return None
        pkg = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(pkg, dict):
            return None
        called = named_in(L.dir, abs_path(L, pkg["prompt"]["path"])) if (pkg.get("prompt") or {}).get("path") else {}
        return {"package_sha1": file_sha1(f), **package_facts(pkg), **({"names": called} if called else {}), "compiled": pkg.get("compiled"),
                "shots": shots_made(L, job), **again_of(L, job, video)}
    except (OSError, ValueError, TypeError, AttributeError, KeyError, StopIteration):
        return None


def facts_drift(then: dict, now_: dict, what: str) -> list[tuple[str, str]]:
    """(text, cause) for each remembered fact that differs from the current compile."""
    out = []
    p0, p1 = then.get("prompt"), now_.get("prompt")
    if then.get("own"):
        return []  # the director's own file: made with nothing of the job's
    if then.get("by_hand") and not p0:
        pass  # rendered by hand with words of its own: there is no version to be behind
    elif not p1:
        pass  # no prompt is in use now: it was cleared, or the job was aimed at another model
    elif (p0 or {}).get("v") != (p1 or {}).get("v"):
        out.append((f"{what} was made with prompt {(p0 or {}).get('v') or 'none'}; the current prompt is "
                    f"{(p1 or {}).get('v') or 'none'}", "prompt"))
    elif (p0 or {}).get("sha1") != (p1 or {}).get("sha1"):
        out.append((f"{what} was made with prompt {(p0 or {}).get('v')} before its file changed", "prompt file"))
    r0 = {r["id"]: r for r in then.get("refs") or []}
    r1 = {r["id"]: r for r in now_.get("refs") or []}
    for rid, r in r0.items():
        if rid not in r1:
            out.append((f"{what} was made with {rid}, which the take no longer sends", f"ref {rid}"))
        elif r.get("sha1") != r1[rid].get("sha1"):
            out.append((f"{what} was made with {rid} before it changed", f"ref {rid}"))
        elif r.get("role") != r1[rid].get("role"):
            out.append((f"{what} was made with {rid} as {r.get('role')}; it is {r1[rid].get('role')} now", f"ref {rid}"))
    for rid in r1:
        if rid not in r0:
            out.append((f"{what} was made without {rid}, which the take sends now", f"ref {rid}"))
    if then.get("guide_sha1") != now_.get("guide_sha1"):
        out.append((f"{what} was made with another guide video than the take's now", "guide"))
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
        out.append((f"{what} was made with {len(s0)} segment(s); the take has {len(s1)} now", "segments"))
    c0, c1 = then.get("carries") or {}, now_.get("carries") or {}
    if c0.get("take") != c1.get("take"):
        out.append((f"{what} was made to continue from {c0.get('take') or 'nothing'}; it is {c1.get('take') or 'nothing'} now", "carries"))
    elif c0.get("sha1") != c1.get("sha1"):
        out.append((f"{what} was made to continue from {c0.get('take')} before its file changed", "carries"))
    if then.get("duration_s") != now_.get("duration_s"):
        out.append((f"{what} was made at {then.get('duration_s')} s; the take is {now_.get('duration_s')} s now",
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
    lengths = [float(d) for jb in ladder_jobs(L.data, sc)
               if isinstance(d := jb.get("duration_s"), (int, float)) and not isinstance(d, bool) and d > 0]
    if lengths and not shots_without_job(L.data, sc):
        return num(round(sum(lengths), 3))
    return plan_runtime(L, sc)


def scene_played_s(L: Ledger, sc: dict) -> float:
    """A scene's seconds on the cut, where a filmed shot is as long as its take has it."""
    ends = [r[1] for x in cut.arranged(L.data, sc, sc["shots"]) if (r := cut.range_of(x))]
    return max(ends) if ends else scene_planned_s(L, sc) or 0.0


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
                yield f"take:{jb['id']}/{t.get('n')}", f"version {t.get('n')} of {jb['id']}", t
        for x in cuts.named(data, sc):
            yield f"audio:{sid}/{x.get('id')}", f"{sid} audio {x.get('id')}", x
    for x in library_of(data):
        yield f"library:{x.get('id')}", f"library {x.get('id')}", shelf.flat(x)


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
    film: only what belongs to that film (its story, script, scenes and what they hold, its length). It is only ever shown:
    a file that did not change since it was read is not read again (files.for_show)."""
    with files_.for_show(L.dir):
        return _affected(L, film)


def _affected(L: Ledger, film: dict | None) -> list[dict]:
    data, out, world = L.data, [], model.World(sys.modules[__name__], L)

    def add(item, kind, text, cause):
        out.append({"item": item, "kind": kind, "text": text, "cause": cause})

    jobs = [(sc, jb) for sc in scenes_in_order(data) for jb in sc["jobs"] if not jb.get("archived")]  # one that is put away is behind nothing
    lib = {x["id"]: x for x in library_of(data)}
    try:
        targets = load_targets()
    except UserError:
        targets = None
    for sc, jb in jobs:  # takes whose shots were reordered, re-timed, added or taken out since
        said = lambda rows: ", ".join(f"{sid} {f'{num(s)} s' if s is not None else '(no time)'}" for sid, s in rows)
        now_ = None
        for t in jb["takes"]:
            if t.get("verdict") == "rejected" or not (then := cut.filmed(t).short(sc)):  # a rejected take has no use left to warn of
                continue
            now_ = _to_film(L, sc, jb).short(sc) if now_ is None else now_
            then = [x for x in then if x[1] is not None or x[0] in {sid for sid, _ in now_}]
            if then != now_:
                add(f"take:{jb['id']}/{t['n']}", "stale-take", f"version {t['n']} of {jb['id']} was made as {said(then)}; "
                    f"its shots are now {said(now_) or 'none'}", "shots")
    for sc, jb in jobs:  # takes that continue from a version that is not the one in use, or not what it was
        for text in carry_news(L, sc, jb):
            add(f"job:{jb['id']}", "carried", f"take {jb['id']}: {text}", "carries")
    for sc, jb in jobs:  # stale takes and packages, against what the model compiles to now
        jid, jdir = jb["id"], L.dir / "jobs" / jb["id"]
        if targets is None:
            break
        try:
            pkg, _ = targets.compile(L, sc, jb)
            now_ = sends_now(L, jb, pkg)
        except Exception:  # the executor's own failure: the job is not compared, never a traceback
            continue
        for t in (t for t in jb["takes"] if t.get("verdict") != "rejected"):
            made, aimed = (x if isinstance(x, str) else None for x in (t.get("target"), jb.get("target")))
            if made and aimed and made != aimed and OWN not in (made, aimed):
                was, is_ = ((targets.TARGETS.get(m) or {}).get("label", m) for m in (made, aimed))
                add(f"take:{jid}/{t['n']}", "stale-take", f"version {t['n']} of {jid} was made with {was}; the take is aimed at "
                    f"{is_} now", "model")
            if t.get("made_with") and comparable(t["made_with"], now_):
                for text, cause in facts_drift(t["made_with"], now_, f"version {t['n']} of {jid}"):
                    add(f"take:{jid}/{t['n']}", "stale-take", text, cause)
        drift = package_drift(L, sc, jb, pkg)
        if drift == [PACKAGE_UNREADABLE]:
            add(f"job:{jid}", "stale-package", f"jobs/{jid}/package.json does not parse", "package")
        elif drift:
            add(f"job:{jid}", "stale-package", f"jobs/{jid}/package.json differs from what take {jid} compiles to "
                f"now: {', '.join(drift[:8])}" + (f" and {len(drift) - 8} more" if len(drift) > 8 else ""), "package")
        elif drift is None and any("made_with" in t for t in jb["takes"]):  # takes registered since v4; a v3 take predates packages
            add(f"job:{jid}", "stale-package", f"take {jid} has versions and no jobs/{jid}/package.json", "package")
    users: dict[str, list[str]] = {}  # file item -> the jobs and takes made with it
    for sc, jb in jobs:
        for r in jb.get("refs") or []:
            users.setdefault(f"library:{r.get('ref')}", []).append(f"take {jb['id']}")
        for s_ in (jb.get("h3") or {}).get("segments") or []:
            users.setdefault(f"library:{s_.get('panel')}", []).append(f"take {jb['id']}")
        for t in jb["takes"]:
            mw = t.get("made_with") or {}
            for rid in [r.get("id") for r in mw.get("refs") or []] + [x.get("panel") for x in mw.get("segments") or []]:
                users.setdefault(f"library:{rid}", []).append(f"version {t['n']} of {jb['id']}")
            users.setdefault(f"job:{jb['id']}", []).append(f"version {t['n']} of {jb['id']}")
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
        for jb in (jb for s, jb in jobs if s is sc):
            span = [ranges[s] for s in jb.get("shots") or [] if s in ranges]
            if span and jb.get("duration_s") is not None:
                total = sum(float(b) - float(a) for a, b in span)
                if abs(total - float(jb["duration_s"])) > LENGTH_TOL_S:
                    add(f"job:{jb['id']}", "length", f"take {jb['id']} runs {num(jb['duration_s'])} s; its shots "
                        f"span {num(round(total, 3))} s", "duration")
        runtime = plan_runtime(L, sc)
        jobs_ = ladder_jobs(data, sc)
        if runtime is not None and jobs_ and not shots_without_job(data, sc):
            total = sum(float(jb.get("duration_s") or 0) for jb in jobs_)
            if abs(total - runtime) > LENGTH_TOL_S:
                add(f"scene:{sid}", "length", f"{sid}'s takes run {num(round(total, 3))} s; the plan runs "
                    f"{num(runtime)} s", "duration")
        length = runtime if runtime is not None else length
        if length is None:
            continue
        for x in laid_sounds(L, sc):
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
    for f in films_in_order(data):  # each film's scenes against its target length
        scenes = film_scenes(data, f)
        target = film_target(data, f)
        lengths = [x for sc in scenes if (x := plan_runtime(L, sc) or scene_length(sc)) is not None]
        planned = bool(scenes) and all(plan_runtime(L, sc) is not None for sc in scenes)
        whose = "the film's" if single else f"film {f['id']}'s"
        if target and lengths and sum(lengths) > float(target) + LENGTH_TOL_S:
            add(PROJECT, "length", f"the scenes run {num(round(sum(lengths), 3))} s; {whose} target is "
                f"{num(target)} s", "target length")
        elif target and planned and sum(lengths) < float(target) - LENGTH_TOL_S:  # short once every scene is planned
            add(PROJECT, "length", f"every scene is planned and they run {num(round(sum(lengths), 3))} s; "
                f"{whose} target is {num(target)} s", "target length")

    def older(sl, up, up_slot, what, one=True, the="the"):
        """The sentence for a text that was not made from what is in use above it now; None when it was."""
        if not (gone := sources.changed(sl, up, up_slot)):
            return None
        then, now_ = gone
        be, are = ("was", "is") if one else ("were", "is")
        if sources.back(then, now_):
            return f"{what} {be} written from {up} {then['v']}; the {up} in use {'are' if up == 'beats' else are} {now_['v']} again"
        if (now_.get("edited") or "") > (now_.get("date") or ""):
            return f"{what} {be} written before {the} current {up} {'were' if up == 'beats' else 'was'} last edited"
        return f"{what} {be} registered before {the} current {up}"

    for f in films_in_order(data):  # older-than: made from something else than what is in use above it now
        if said := older(slot("film", f, "script"), "story", slot("film", f, "story"), "the current script"):
            add("script", "older-than", said + ("" if single else f" (film {f['id']})"), "story")
    for sc in scenes_in_order(data):
        sid = sc["id"]
        plan = max((c := current(slot("scene", sc, "plan")) or {}).get("date") or "", c.get("edited") or "") or None
        if said := older(slot("scene", sc, "beats"), "script", sources.above(data, "beats", sc), f"{sid}'s current beats", one=False):
            add(f"rung:{sid}/beats", "older-than", said, "script")
        if said := older(slot("scene", sc, "plan"), "beats", slot("scene", sc, "beats"), f"{sid}'s current plan", the="its"):
            add(f"rung:{sid}/plan", "older-than", said, "beats")
        for kind in sources.GUIDES:  # one that does not say what it was made from is not judged
            if (gone := sources.changed(slot("scene", sc, kind), "plan", slot("scene", sc, "plan"))) and gone[0]:
                add(f"rung:{sid}/{kind}", "older-guide", f"{sid}'s {kind} {current(slot('scene', sc, kind))['v']} was made from plan "
                    f"{gone[0]['v']}; the plan in use is {gone[1]['v']}" + (", edited since" if gone[0]["v"] == gone[1]["v"] else ""), "plan")
        for jb in standing_jobs(data, sc):
            prompt = max((c := current(slot("job", jb, "prompt")) or {}).get("date") or "", c.get("edited") or "") or None
            if other := world.job(jb["id"]).behind():  # it says what it was written from
                add(f"job:{jb['id']}", "older-than", f"changed since take {jb['id']}'s current prompt was written: {', '.join(other)}",
                    "brief")
            elif plan and prompt and prompt < plan and not isinstance((current(slot("job", jb, "prompt")) or {}).get("brief"), dict):
                add(f"job:{jb['id']}", "older-than", f"take {jb['id']}'s current prompt was registered before "
                    f"{sid}'s current plan", "plan")
    for sc, jb in jobs:  # missing: a shot or a library entry the job names, a role with no file
        known = {sh["id"] for sh in sc["shots"]}
        for s in jb.get("shots") or []:
            if s not in known:
                add(f"job:{jb['id']}", "missing", f"take {jb['id']} names shot {s}, which {sc['id']} no longer has",
                    f"shot {s}")
        for r in jb.get("refs") or []:
            e = lib.get(r.get("ref"))
            if e is None:
                add(f"job:{jb['id']}", "missing", f"take {jb['id']} sends {r.get('ref')}, which is not in the library",
                    f"ref {r.get('ref')}")
            elif not abs_path(L, e.get("path") or "").is_file():
                add(f"job:{jb['id']}", "missing", f"take {jb['id']}'s {r.get('role')} {r.get('ref')} has no file: "
                    f"{e.get('path')}", f"ref {r.get('ref')}")
        for s in ((jb.get("h3") or {}).get("segments") or []):
            if s.get("panel") not in lib:
                add(f"job:{jb['id']}", "missing", f"take {jb['id']}'s chain panel {s.get('panel')} is not in the "
                    f"library", f"ref {s.get('panel')}")
    cast = data["bible"].get("cast") or {}
    for sc in scenes_in_order(data):  # spoken lines: a sound made from an older text or voice; a speaker with no voice
        sid, lines = sc["id"], {ln["id"]: ln for ln in sc.get("lines") or []}
        for x in cuts.named(data, sc):
            mf = x.get("made_from")
            if not mf:
                continue
            ln = lines.get(mf.get("line"))
            if ln is None:
                add(f"audio:{sid}/{x['id']}", "missing", f"sound {x['id']} was made from line {mf.get('line')}, which "
                    f"{sid} no longer has", f"line {mf.get('line')}")
                continue
            if x.get("mute") and any(sound_is_current(data, ln, y) for y in line_sounds(data, sc, ln["id"]) if y is not x):
                continue  # it is silent, and another speaks the line as it is
            if mf.get("text_sha1") != text_sha1(ln["text"]):
                add(f"line:{sid}/{ln['id']}", "stale-voice", f"sound {x['id']} was made from an earlier text of line "
                    f"{ln['id']}", "text")
            now_voice = line_voice(data, ln)
            if mf.get("voice_id") != now_voice:
                add(f"line:{sid}/{ln['id']}", "stale-voice", f"sound {x['id']} of line {ln['id']} was spoken with "
                    f"voice {mf.get('voice_id') or 'none'}; the line's voice is {now_voice or 'none'} now", "voice")
        for ln in lines.values():  # one spoken outside the desk, its file dropped in, needs no voice here
            if not line_voice(data, ln) and not line_heard(data, sc, ln):
                who = ln.get("who")
                add(f"line:{sid}/{ln['id']}", "missing", f"line {ln['id']}'s speaker {who} has no voice"
                    + ("" if who == NARRATOR or who in cast else f" ({who} is not in the cast)"), f"voice {who}")
    for r in data.get("reports") or []:
        read = r["of"] if isinstance(r.get("of"), str) else ""
        of = abs_path(L, read)
        if not read or not (of.is_file() or of.is_dir()):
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
    if item == FILM_SCOPE + film["id"]:
        return True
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
    for x in sources.pictures_behind(L.data) if not a.film else ():
        print(f"worth a look  {x['item']}: {x['text']}")
    return 0


def cmd_still_right(a):
    """fp still-right <item>: what is out of date still fits as it is: it is kept as made from what is in use now."""
    L = Ledger(a.project).load()
    said = sources.still_right(sys.modules[__name__], L, check_item(L, a.item))
    if said is None:
        raise UserError(f"{a.item} has nothing that was made from something else")
    L.save(f"still right as it is: {said}")
    print(f"still right as it is: {said}")
    return 0


ITEM_RE = re.compile(r"(project|story|script|song)|(scene|timeline):(.+)|rung:([^/]+)/(.+)|(shot|job):(.+)|"
                     r"take:([^/]+)/(\d+)|audio:([^/]+)/(.+)|(cast|location|prop|ref|library):(.+)|line:([^/]+)/(.+)|"
                     r"film:([^/]+)|cut:([^/]+)/([^/]+)")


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
                      f"step, shot, take, version, timeline, sound, cast member, location, reference, library entry, "
                      f"line or film).", "project, story, script, scene:<sid>, rung:<sid>/<kind>, shot:<id>, job:<jid>, "
                      "take:<jid>/<n>, timeline:<sid>, audio:<sid>/<aNN>, cast:<name>, location:<name>, ref:<path>, "
                      "library:<rNNN>, line:<sid>/<lNN>, song, film:<fid>")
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
            raise UserError(f"no {KIND_SAID.get(cat, cat)} {m.group(7)}")
    elif m.group(8):
        job = next((o for c, o, _ in id_owners(data, m.group(8)) if c == "job"), None)
        if job is None:
            raise UserError(f"no take {m.group(8)}")
        find_take(job, m.group(9))
    elif m.group(10):
        sc = find_scene(data, m.group(10))
        if not any(x["id"] == m.group(11) for x in cuts.named(data, sc)):
            raise UserError(f"scene {sc['id']} has no audio {m.group(11)}")
    elif m.group(12):
        cat, name = m.group(12), m.group(13)
        if cat == "library":
            find_ref(data, name)
        elif cat == "ref":
            if locate(L, name, "any") is None:
                raise UserError(f"file not found: {name}")
        elif name not in (data["bible"].get(OWNED[cat][0]) or {}):
            raise UserError(f"no {cat} {name}")
    elif m.group(14):
        find_line(find_scene(data, m.group(14)), m.group(15))
    elif m.group(16):
        find_film(data, m.group(16))
    elif m.group(17) and not any(c["id"] == m.group(18) for c in find_film(data, m.group(17))["cuts"]):
        raise UserError(f"film {m.group(17)} has no cut {m.group(18)}")
    return key


def next_id(items: list[dict], prefix: str, data: dict, seq_key: str, width: int = 3) -> tuple[str, int]:
    issued = [int(m.group(1)) for x in items if (m := re.fullmatch(prefix + r"(\d+)", x["id"]))]
    given = data.get(seq_key)
    n = max([given if type(given) is int else 0, *issued]) + 1  # a removed id is never reused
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
            at = " ".join(y for y in (review_flags.stamp(x), x.get("kind")) if y)
            without = review_flags.without_words(x.get("without"))
            print(f"{x['id']} [{x['state']}] {x['item']} by {x['by']}: " + (f"{at}: " if at else "") + x["text"]
                  + (f" ({without})" if without else "")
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
                        "[--model M] [--flags <flags.json>]")
    item = check_item(L, a.item)
    rep, of = need_file(L, a.file), locate(L, a.of, "any")
    if of is None:
        raise UserError(f"file or directory not found: {a.of}")
    rid, n = next_id(reports, "R", L.data, "reports_seq")
    entry = {"id": rid, "item": item, "by": a.by, "model": free_text(a.model or "", "--model", 120) or None,
             "path": store_path(L, rep), "sha1": facts(rep)[0], "of": store_path(L, of), "of_sha1": facts(of)[0],
             "date": now(), **({"brief": a.brief} if a.brief else {})}
    tail = file_facts(L, entry, a.flags) if a.flags else ""
    reports.append(entry)
    L.data["reports_seq"] = n
    L.save(f"report {rid} on {item} by {a.by}: {entry['path']} of {entry['of']}{tail}")
    print(f"report {rid} registered on {item}: {entry['path']}{tail}")
    return 0


def ruled(L: Ledger, item: str, of: str) -> str | None:
    """Why the facts of a review of this file ask for nothing any more: the verdict its take has, or that another version of
    the text or picture is in use. None: they are open."""
    m = ITEM_RE.fullmatch(item)
    if m.group(8):
        job = next(o for c, o, _ in id_owners(L.data, m.group(8)) if c == "job")
        verdict = cut.verdict(L.data, job_scene(L.data, job), job, find_take(job, m.group(9)))
        return None if verdict == "pending" else f"it was already {verdict}"
    slots = []
    if m.group(4):
        sc = find_scene(L.data, m.group(4))
        slots = [sc.get("plan") if m.group(5) == "plan" else (sc.get("artifacts") or {}).get(m.group(5))]
    elif m.group(6) == "shot":
        shot = next(o for c, o, _ in id_owners(L.data, m.group(7)) if c == "shot")
        slots = (shot.get("artifacts") or {}).values()
    of_it = [v["v"] == sl.get("current") for sl in slots for v in (sl or {}).get("versions") or []
             if v.get("path") and (v["path"] == of or of.startswith(f"{v['path']}/"))]
    return "another version is in use" if of_it and not any(of_it) else None


def file_facts(L: Ledger, entry: dict, given: str) -> str:
    """The facts a review lists (review_run.py's flags file), each filed as an open flag on its shot, in the report's own
    save; as a closed one when the take has its verdict or the version is not in use any more, so they stay with the report
    and ask for nothing. A new reading takes the place of the open flags of earlier reviews of the same file. Returns the tail of the
    line that says so."""
    f = need_file(L, given)
    try:
        facts_ = review_flags.check(json.loads(f.read_text(encoding="utf-8-sig")))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        why = "it is not JSON" if isinstance(exc, (OSError, UnicodeDecodeError, json.JSONDecodeError)) else exc
        raise refusal(f"{f.name} is not a list of a review's facts: {why}.")
    entry.update(answer=facts_["answer"], left=facts_["left"])
    if facts_["unread"]:
        entry["unread"] = facts_["unread"]
    if facts_["answer"] == "text":
        return "; kept as text"
    # it takes the place of the earlier ones of this file, of a version not in use any more, and of any earlier whole cut
    of = [r["of"] for r in L.data["reports"] if r["item"] == entry["item"] and (
        r["of"] == entry["of"] or entry["item"].startswith(FILM_SCOPE) or not entry["item"].startswith("take:") and ruled(L, r["item"], r["of"]))]
    closed = review_flags.close(L.data, entry["item"], f"replaced by a newer review ({entry['id']})", of)
    note = ruled(L, entry["item"], entry["of"]) or ""
    state = "addressed" if note else "open"
    flags = L.data.setdefault("flags", [])
    for x in facts_["flags"]:
        try:
            item = check_item(L, x["item"])
        except UserError:  # a shot that went while the review ran: the fact stays on what was reviewed
            item = entry["item"]
        fid, L.data["flags_seq"] = next_id(flags, "F", L.data, "flags_seq")
        flags.append({"id": fid, "item": item, "text": free_text(x["text"], "the flag's text", ABOUT_MAX), "cause": "",
                      "by": entry["by"], "state": state, "date": entry["date"], "note": note, "report": entry["id"],
                      "kind": x["kind"], "t": x.get("t"), "t_end": x.get("t_end"),
                      **({"without": x["without"]} if x.get("without") else {})})
    n = len(facts_["flags"])
    return (f"; {n} fact{'' if n == 1 else 's'} "
            + (f"kept with the report, no open flags: {note}" if note else "filed as flags") if n else "; it lists nothing to flag") \
        + (f"; {len(closed)} earlier flag{'' if len(closed) == 1 else 's'} closed" if closed else "")


def ref_kind(f: Path) -> str:
    for kind, exts in REF_KINDS.items():
        if f.suffix.lower() in exts:
            return kind
    raise UserError(f"{f.name} is not a reference file the library takes: "
                    + "; ".join(f"{KIND_WORDS.get(k, k)} {' '.join(v)}" for k, v in REF_KINDS.items()))


def kind_said(kind: str | None) -> str:
    """A kind of file with "a" where a sentence has it: "a 3D model"; the others as they are."""
    return f"a {KIND_WORDS[kind]}" if kind in KIND_WORDS else str(kind)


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
            text = idents.read(f)
        except (OSError, UnicodeDecodeError):
            raise refusal(f"{f.name} is not a text file that can be read.")
    return None if text is None else long_text(text, what, limit)


def check_named(data, what: str, names: list[str]) -> None:
    """The cast, locations (what: location) and scenes a library entry names are in the project."""
    known = {sc["id"] for sc in data["scenes"]} if what == "scene" else \
        data["bible"].get(OWNED[what][0]) or {}
    unknown = [n for n in names if n not in known]
    if unknown:
        raise refusal(f"The {what} named {', '.join(unknown)} is not in the project (have: "
                      f"{', '.join(sorted(known)) or 'none'}).")


def ref_fields(L: Ledger, a, entry: dict) -> list[str]:
    """Apply --name, --tags, --about, --cast, --location, --scene, --route, --surface, --prompt|--prompt-file, --uses to a
    library entry (each replaces; "" clears), and --real, --real-refs; returns the names of the fields changed. Cast,
    locations and scenes must exist in the ledger."""
    was, changed = dict(entry), []
    if a.name is not None:
        entry.pop("name", None)
        if a.name.strip():
            entry["name"] = a.name.strip()[:80]
        changed.append("name")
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
    for flag, key in (("cast", "cast"), ("location", "locations"), ("prop", "props"), ("scene", "scenes")):
        value = getattr(a, flag)
        if value is None:
            continue
        names = list(dict.fromkeys(name_list(value)))
        check_named(L.data, flag, names)
        entry[key] = names
        for n in [x for x in guises.said(entry, key) if x not in names] if flag in guises.KINDS else []:
            guises.choose(entry, flag, n, None)
        changed.append(key)
    if a.guise is not None:
        kind, name, _, gid = guise.whose(sys.modules[__name__], L.data, a.guise)
        if name not in links(entry, OWNED[kind][3]):
            raise refusal(f"This picture does not show {name}, so it shows no look of theirs.")
        guises.choose(entry, kind, name, gid)
        changed.append("look")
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
    for key, what in (("size", "sizes"), ("aspect", "aspects")):
        value = getattr(a, key)
        if value is None:
            continue
        m = stills.away(entry.get("route"))
        if value and (m is None or value not in getattr(m, what)):
            raise refusal(f"The {key} '{value}' is not one of {m.name}'s: {', '.join(getattr(m, what))}." if m else
                          f"A {key} is chosen for a picture that is sent to a model. Set its route first.")
        chosen = {k: v for k, v in {**(entry.get("sent_as") or {}), key: value}.items() if v}
        entry.pop("sent_as", None)
        if chosen:
            entry["sent_as"] = chosen
        changed.append(key)
    changed += set_real(L, a, "library", entry["id"], entry)
    check_real_kept(L.data, "library", entry["id"], was, entry)
    return changed


REF_FIELD_FLAGS = ("tags", "about", "cast", "location", "prop", "scene", "route", "surface", "prompt", "prompt_file", "fields", "uses", "size", "aspect",
                   *real_designs.FIELDS)


def krea_fields(data, entry: dict) -> tuple[dict, bool]:
    """(the nine fields of a wanted Krea picture, whether they are on record): its own, its prompt split into them, or with
    no prompt what the world has written about what it shows."""
    if krea_prompt.words_of(entry).strip():
        return krea_prompt.fields_of(entry)
    bible, named = data["bible"], links(entry, "scenes")

    def book(kind):  # each in the words of the look it has in this picture
        return {n: {**one, "about": guises.words(one, gid)} if (gid := guises.worn(data, entry, kind, n)) != guises.FIRST else one
                for n, one in (bible.get(guises.KINDS[kind][0]) or {}).items()}
    return krea_prompt.prefill(entry, book("cast"), book("location"), data.get("locks") or [],
                               [{**continuity.view(sc), "places": continuity.places(sc)} for sc in data["scenes"] if sc["id"] in named], book("prop")), False


HAND_ROUTES = tuple(r for r in LIB_ROUTES if stills.by_hand(r))  # made by the director outside barsheet, which sends nothing
HAND_DIR = "by_hand"  # <project>/by_hand/<rNNN>/: the prompt and copies of the references, to work from
HAND_LIST = "prepared.json"
STYLE_ONLY = "style only"  # what an example picture of the style in use is called among the references


def may_go_along(L: Ledger, f: Path) -> bool:
    """A picture by its name and, outside the world, by its first bytes too."""
    if f.suffix.lower() not in REF_KINDS["image"]:
        return False
    if files_.inside(L.dir, f):
        return True
    with open(f, "rb") as fh:
        head = fh.read(12)
    return PANEL_MARK not in os.environ and (head.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")) or head[:4] + head[8:] == b"RIFFWEBP")


def hand_references(L: Ledger, entry: dict) -> list[tuple[str, Path]]:
    """What goes along with a picture made by hand or by a provider, [(what it is, the file)]: the face and the sheet of its cast and
    the plates of its places, each with the source pictures of one that is a real design, in the order the prompt names them, then the
    others, then the picture's own source pictures; one that is not there is left out, and so is a file that is no picture:
    a world that came as an archive can name any file of this PC. A desk turn gets the world's own alone."""
    out, bible, words = [], L.data["bible"], krea_prompt.words_of(entry).lower()
    lib, me = {x["id"]: x for x in library_of(L.data)}, sys.modules[__name__]

    def put(what, stored, at):
        f = abs_path(L, stored) if isinstance(stored, str) and stored.strip() else None
        if f and f.is_file() and all(f != g for _, g, _ in out) and may_go_along(L, f):
            out.append((what, f, at))

    if pictures.parent(entry):  # the picture a new look starts from: its prompt says it is the first
        put("the picture to change", pictures.parent(entry)["path"], -1)
    for word, (kind, what, _, key) in OWNED.items():
        for name in links(entry, key):
            one, at = (bible.get(kind) or {}).get(name) or {}, words.find(str(name).lower())
            at = at if at >= 0 else len(words)
            for x in pictures.faces(L.data, name) if kind == "cast" else ():
                put(f"{name}'s face", shelf.path(x), at)
            own_ = pictures.fills(entry) == (word, name)
            if not own_ or guises.worn(L.data, entry, word, name) != guises.FIRST:  # a new sheet is made from the words, not from the old one; one of a further look, from the first
                put(f"{name}'s {what}", guises.file(L.data, one, guises.FIRST if own_ else casting.look_sent(me, L, entry, word, name)), at)
            for rid in real_designs.refs(one):
                put(f"source picture {rid}", shelf.path(lib.get(rid)), at)
    for rid in real_designs.refs(entry):
        put(f"source picture {rid}", shelf.path(lib.get(rid)), len(words) + 1)
    for rid in styles.refs(pictures.style_of(sys.modules[__name__], L.data, entry)[0]):  # last: the prompt says so
        put(f"{STYLE_ONLY} {rid}", shelf.path(lib.get(rid)), len(words) + 2)
    return [(what, f) for what, f, at in sorted(out, key=lambda x: x[2])]


def prepare_by_hand(L: Ledger, entry: dict) -> tuple[Path, dict]:
    """The folder the director works from: prompt.txt and numbered copies of the references, with a list of both. What an
    earlier press put there goes first; any other file in it stays."""
    rid = entry["id"]
    if not shelf.to_make(entry):
        raise refusal(f"Library {rid} already has its file. Ask for another like it.")
    if entry.get("route") not in HAND_ROUTES:
        raise refusal(f"Library {rid} is not made by hand. Set its route first.")
    prompt = krea_prompt.words_of(entry).strip()
    if not prompt:
        raise refusal(f"Library {rid} has no prompt yet. Write one first.")
    prompt = pictures.sent_words(sys.modules[__name__], L, entry)
    folder = L.dir / HAND_DIR / rid
    try:
        return folder, lay_out(L, entry, folder, prompt)
    except OSError:
        raise refusal(f"The folder {HAND_DIR}/{rid} could not be written: a file in it may be open in another program. "
                      "Close it and press again.")


def lay_out(L: Ledger, entry: dict, folder: Path, prompt: str) -> dict:
    """The list goes first, marked unfinished, and again when all is there: a copy that fails halfway is on it, so the next
    press takes it away."""
    if os.path.normcase(files_.named(L.dir, folder).stored) != os.path.normcase(f"{HAND_DIR}/{entry['id']}"):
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
    done = {"date": now(), "route": entry["route"], "prompt": prompt, "references": refs, **pictures.style_mark(sys.modules[__name__], L.data, entry)}
    write = lambda x: files_.swap_in(folder / HAND_LIST, files_.as_json(x))  # noqa: E731
    write({**done, "unfinished": True})
    for f, x in zip(files, refs):
        files_.swap_in(folder / x["copy"], bare_media.without_words(f.read_bytes()))
    files_.swap_in(folder / "prompt.txt", files_.as_text(prompt + "\n"))
    write(done)
    return done


def hand_list(L: Ledger, rid: str, unfinished: bool = False) -> dict:
    """What was last prepared for a picture made by hand; {} when nothing was, or it does not read. One that was not
    finished counts only when asked for."""
    try:
        x = json.loads(files_.text(files_.named(L.dir, f"{HAND_DIR}/{rid}/{HAND_LIST}")))
    except (OSError, ValueError, UserError):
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
    bits = [f"{x['id']} {x.get('kind')} " + (str(shelf.path(x)) if not shelf.to_make(x) else "(wanted)")]
    if x.get("state"):  # absent reads as draft and is not shown
        bits.append(f"[{x['state']}]")
    if x.get("tags"):
        bits.append(f"[{', '.join(x['tags'])}]")
    for key in ("cast", "locations", "props", "scenes"):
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
    dup = next((x for x in lib if shelf.path(x) == stored and x is not entry), None)
    if dup:
        raise refusal(f"{stored} is already library entry {dup['id']}; change that entry instead.",
                      how and how.replace("rNNN", dup["id"]))


def check_filled(entry: dict, state: str, how: str | None = None) -> None:
    """A wanted entry stays draft until it is filled."""
    if shelf.to_make(entry) and state in ("tested", "locked"):
        raise refusal(f"{entry['id']} has no file yet. Fill it first.", how)


def library_file(L: Ledger, lib: list[dict], entry: dict, f: Path, take: dict | None = None) -> str:
    """Put a file into a library entry, as the director's own or as one of its takes; one file is one entry."""
    stored = store_path(L, f)
    check_one_entry(lib, stored, entry, f"fp ref {L.cli} set rNNN ...")
    if ref_kind(f) == "model" and (why := glb.why_not(f)):
        raise refusal(why)
    sha, size, _ = facts(f)
    (entry if take is None else take).update({"path": stored, "sha1": sha, "bytes": size})
    return stored


def library_add(L: Ledger, f: Path) -> dict:
    """A new library entry for a file that is there. An id is never reused."""
    lib = L.data["library"]
    rid, n = next_id(lib, "r", L.data, "library_seq")
    entry = {"id": rid, "path": None, "kind": ref_kind(f), "tags": [], "about": "", "cast": [], "locations": [], "scenes": [],
             "sha1": None, "bytes": None, "date": now()}
    library_file(L, lib, entry, f)
    lib.append(entry)
    L.data["library_seq"] = n
    return entry


def owned_entry(L: Ledger, what: str, name: str, gid: str = guises.FIRST) -> dict | None:
    """The library entry of the picture in use of a look; None when there is no picture file."""
    entry = guises.picture(L.data, L.data["bible"][OWNED[what][0]][name], gid)
    there = entry and picture_there(L, shelf.path(entry)) and abs_path(L, shelf.path(entry)).suffix.lower() in REF_KINDS["image"]
    return entry if there else None


def picture_id(L: Ledger, what: str, name: str, entry: dict, stored: str, gid: str = guises.FIRST) -> tuple[str, str]:
    """(the library id of a file that becomes the picture of somebody's look, what the save says of it): one file is one library entry, and one
    that has none gets it, also a file that is not there yet. stored: the file as the ledger names it, or a library id."""
    lib = L.data.setdefault("library", [])
    by_id = next((x for x in lib if x["id"] == stored), None)
    if by_id and (shelf.to_make(by_id) or by_id.get("kind") != "image"):
        raise refusal(f"Library {stored} is not a picture that is there.", f"fp ref {L.cli} list")
    f = no_model(abs_path(L, stored))
    if hit := by_id or next((x for x in lib if shelf.path(x) == stored), None):
        if by_id and name not in links(hit, OWNED[what][3]):
            hit[OWNED[what][3]] = [*links(hit, OWNED[what][3]), name]
        if not any((k, n) == (what, name) and g != gid for k, n, g in guises.holders(L.data, hit["id"])):  # it shows the look it is the picture of
            guises.choose(hit, what, name, gid)
        return hit["id"], ""
    if f.is_file() and f.suffix.lower() in REF_KINDS["image"]:
        made = library_add(L, f)
    else:
        made = guises.entry_of(L.data, stored)
        if f.exists():
            made["sha1"], made["bytes"], _ = facts(f)
    made.update({"tags": [OWNED[what][2]], OWNED[what][3]: [name], "about": guises.words(entry, gid)[:ABOUT_MAX]})
    guises.choose(made, what, name, gid)
    return made["id"], f"; library {made['id']} added"


# cast, places and props: (the book, its picture's field, the role a job sends it as and its tag, the library's field for its name)
OWNED = {"cast": ("cast", "sheet", "character", "cast"), "location": ("locations", "plate", "location", "locations"),
         "prop": ("props", "picture", "prop", "props")}
WHO = {"cast": "cast member", "location": "place", "prop": "prop"}  # what a refusal calls one of them


def want_after(L: Ledger, a, src: dict) -> dict:
    """A wanted picture asked for after one that is there. `another`: the same words, look and references, for a new seed;
    `same-look`: its look only, for a subject the director names. The look goes along as it was made with."""
    if src.get("kind") != "image" or shelf.to_make(src):
        raise refusal(f"Library {src['id']} is not a picture that is there, so nothing can be made like it.")
    lib, made = L.data["library"], looks.made_with(src)
    rid, n = next_id(lib, "r", L.data, "library_seq")
    same = a.op == "same-look"  # of the picture its look alone: not the shot it was for, nor that it was a rough still of it
    off = lambda t: made and looks.made_rough(src) and t == looks.ROUGH or same and str(t).startswith(pictures.SHOT_TAG)  # noqa: E731
    entry = {"id": rid, "kind": "image", "tags": [t for t in src.get("tags") or [] if not off(t)], "about": "", "cast": [],
             "locations": [], "scenes": [], "state": "draft", "date": now(),
             "route": looks.ROUTE if made else src.get("route"), "like": looks.like_of(src, whole=same)}
    if a.op == "another":
        hand = looks.as_dict(shelf.file(src).get("made_with"))  # what was laid out for one made by hand
        entry.update({"about": src.get("about") or f"another like {src['id']}",
                      "prompt": pictures.plain_of(made) or (hand.get("by") in ("hand", "sent") and pictures.plain_of(hand)) or src.get("prompt"),
                      **{k: list(src.get(k) or []) for k in ("cast", "locations", "props", "scenes") if k != "props" or src.get(k)},
                      **{k: copy.deepcopy(src[k]) for k in (*real_designs.FIELDS, "parent", "sent_as", "guises") if src.get(k)}})
        if entry["prompt"] and krea_prompt.fields_of({**src, "prompt": entry["prompt"]})[1]:
            entry["prompt_fields"] = dict(src["prompt_fields"])
        pictures.same_style(sys.modules[__name__], L.data, src, entry)
    else:
        if not made or made.get("edit"):
            raise refusal(f"Library {src['id']} was made from another picture, so it has no recipe of its own." if made else
                          f"The recipe of library {src['id']} was not recorded, so it cannot be used for another subject.")
        if not free_text(a.about or "", "the description", ABOUT_MAX):
            raise refusal("Say what the new picture shows.", "--about T")
    ref_fields(L, a, entry)
    lib.append(entry)
    L.data["library_seq"] = n
    return entry


def changed_since(entry: dict, made: dict) -> dict:
    """{"changed": True} for made_with when the entry's prompt is no longer the one its picture was made from (with a style:
    the one before the style was added)."""
    return {} if krea_prompt.words_of(entry).strip() == pictures.plain_of(made).strip() else {"changed": True}


def record_still(proj: Path, rid: str, file: Path, made: dict, cost: dict | None = None, onto: str | None = None) -> str:
    """Runner hook: the picture a run made fills its wanted entry, with what made it. cost: what it cost (pictures.spent), in the
    same save. onto: the shot whose own press made it (rough_stills.arrived); no turn of an assistant can say so. Never raises: the
    picture is on disk; the returned line says what happened."""
    try:
        with ledger_lock(proj):
            L = Ledger(str(proj)).load()
            entry = find_ref(L.data, rid)
            if not shelf.to_make(entry):
                return f"ledger: library {rid} already has its file; the new picture is not registered"
            check_unlocked("library", rid, entry)
            take = {}
            stored = library_file(L, L.data["library"], entry, Path(file), take)
            entry.pop("look", None)  # chosen for the making; made_with says which it was
            entry.pop("style", None)
            take.update({"date": now(), "made_with": {**made, **changed_since(entry, made)}})
            shelf.use(entry, shelf.add(entry, take), now())
            also = pictures.fill(sys.modules[__name__], L, entry, onto=None if PANEL_MARK in os.environ else onto)
            L.save(f"library {rid} filled by {pictures.maker_said(made)}: {stored}{pictures.spent(L, cost)}{also}")
            return f"ledger: library {rid} registered (draft): {stored}{also}" + (
                "; its prompt was changed while it was made, and what made it names the one that was sent"
                if take["made_with"].get("changed") else "")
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
        entry = {"id": rid, "kind": a.kind, "tags": [], "about": "", "cast": [], "locations": [],
                 "scenes": [], "state": "draft", "date": now()}
        ref_fields(L, a, entry)
        if a.guise is None and len(links(entry, "scenes")) == 1:  # a picture of one scene shows them as they are in it
            sc = find_scene(L.data, entry["scenes"][0])
            for kind in guises.KINDS:
                for name in links(entry, OWNED[kind][3]):
                    guises.choose(entry, kind, name, guises.worn(L.data, sc, kind, name))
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
        entry = library_add(L, f)
        ref_fields(L, a, entry)
        L.save(f"library {entry['id']} added: {entry['kind']} {entry['path']}")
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
        if not shelf.to_make(entry):
            raise refusal(f"Library {entry['id']} already has its file; add the new file as its own entry.",
                          f"fp ref {L.cli} add FILE")
        check_unlocked("library", entry["id"], entry)
        f = need_file(L, a.value)
        if ref_kind(f) != entry.get("kind"):
            raise refusal(f"Library {entry['id']} wants a {KIND_WORDS.get(entry.get('kind'), entry.get('kind'))} file; {f.name} is {kind_said(ref_kind(f))}.")
        entry.pop("look", None)
        entry.pop("style", None)
        used = hand_list(L, entry["id"]) if entry.get("route") in HAND_ROUTES else {}
        came, made = next((t for t in shelf.takes(entry) if t["path"] == store_path(L, f)), None), {}
        if came or used:  # one of its takes, or what came back from what was laid out; else a file of the director's
            take = came or {"date": now()}
            stored = library_file(L, lib, entry, f, take)
        else:
            stored = library_file(L, lib, entry, f)
        if used and not came:  # the desk knows what it laid out, not what was sent
            made = take["made_with"] = {"by": "hand", "date": now(), "route": used.get("route"), "prompt": used["prompt"],
                                  "references": [x["path"] for x in used["references"]], "prepared": used.get("date"),
                                  **{k: used[k] for k in ("style",) if used.get(k)}, **changed_since(entry, used)}
        if came or used:
            shelf.use(entry, came["n"] if came else shelf.add(entry, take), now())
        changed = ref_fields(L, a, entry)
        also = pictures.fill(sys.modules[__name__], L, entry)
        L.save(f"library {entry['id']} filled: {entry['kind']} {stored}" + (f"; {', '.join(changed)}" if changed else "") + also)
        print(f"library {entry['id']} filled: {ref_cell(entry)}{also}")
        if made.get("changed"):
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
        check_ref_free(L, entry)
        check_real_kept(L.data, "library", entry["id"], entry, None)
        also = pictures.let_go(sys.modules[__name__], L, entry)
        L.data["library"] = [x for x in lib if x is not entry]
        L.save(f"library {entry['id']} removed: {shelf.path(entry) or 'wanted'} (the file stays){also}")
        print(f"library {entry['id']} removed (the file stays): {shelf.path(entry) or 'wanted'}")
        return 0
    changed = ref_fields(L, a, entry)
    if not changed:
        raise refusal(f"Nothing to change: give library {entry['id']} at least one new value.",
                      "fields: --tags, --about, --cast, --location, --scene, --route, --surface, --prompt, "
                      "--prompt-file, --fields, --uses, --real, --real-refs")
    check_unlocked("library", entry["id"], entry, changed)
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
    cast, places, things_ = (data["bible"].get(x) or {} for x in ("cast", "locations", "props"))
    need = LOCK_OWNER[kind]
    if need is None and owner:
        raise refusal(f"A {kind} lock is the world's; it has no owner.")
    if need == "place" and owner not in places:
        raise refusal(f"A {kind} lock belongs to a place (places: {', '.join(places) or 'none'}).", "--owner PLACE")
    if need == "cast" and owner not in cast:
        raise refusal(f"A {kind} lock belongs to a cast member (cast: {', '.join(cast) or 'none'}).", "--owner NAME")
    if need == "any" and owner and all(owner not in x for x in (cast, places, things_)):
        raise refusal(f"{owner} is no cast member, place or prop of this world.")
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


def new_film(data, title: str, about: str, order: int | None = None) -> dict:
    """A film of the world, added to the ledger: last in order unless order says, in the world's format."""
    films = data.setdefault("films", [])
    fid, data["films_seq"] = next_id(films, "f", data, "films_seq", 2)
    films.append({"id": fid, "title": title, "about": about,
                  "order": order if order is not None else max((f.get("order", 0) for f in films), default=0) + 1,
                  **film_format.started(data), "artifacts": {k: empty_slot() for k in FILM_KINDS}, "created": now()})
    cuts.start(films[-1])
    return films[-1]


LOOK_ID = "LK"


def find_look(data, lid: str) -> dict:
    hit = next((k for k in data.get("looks") or [] if k["id"] == lid), None)
    if hit is None:
        raise UserError(f"no recipe {lid} (have: {', '.join(k['id'] for k in data.get('looks') or []) or 'none'})")
    return hit


def look_uses(data, lid: str) -> list[str]:
    """Where a look is chosen: the world, a film, a picture still wanted."""
    return ((["the world"] if data.get("look") == lid else [])
            + [f"film {f['id']}" for f in films_in_order(data) if f.get("look") == lid]
            + [f"library {x['id']}" for x in library_of(data) if x.get("look") == lid])


def find_style(data, sid: str) -> dict:
    hit = styles.held(data).get(sid)
    if hit is None:
        raise UserError(f"no style {sid} (have: {', '.join(styles.held(data)) or 'none'})")
    return hit


def style_uses(data, sid: str) -> list[str]:
    """Where a style is chosen: the world, a film, a picture still wanted."""
    return ((["the world"] if data.get("style") == sid else [])
            + [f"film {f['id']}" for f in films_in_order(data) if f.get("style") == sid]
            + [f"library {x['id']}" for x in library_of(data) if x.get("style") == sid])


def style_cell(data, k: dict) -> str:
    where = style_uses(data, k["id"])
    return (f"{k['id']} \"{k.get('title')}\"" + (f", from: {k['note']}" if k.get("note") else "")
            + (f", example pictures {', '.join(styles.refs(k))}" if styles.refs(k) else "")
            + (f"; in use for {', '.join(where)}" if where else "; not in use") + f"\n  {k.get('words') or '(no words yet)'}")


def cmd_style(a):
    """Styles: the art style of the world's pictures and films in words, with example pictures. The first one is in use at
    once, for the whole world; a film or a wanted picture may have its own, or none. The words are added to a picture's
    prompt when it is sent; a video prompt carries them itself."""
    L = Ledger(a.project).load()
    data = L.data
    have = data.setdefault("styles", [])
    given = {k: getattr(a, k) for k in ("title", "note", "words", "file", "refs") if getattr(a, k) is not None}
    if a.op != "use" and a.picture is not None:
        raise refusal("A picture goes with choosing a style.", f"fp style {L.cli} use ST001 --for rNNN")
    if a.op == "list":
        if a.target or given:
            raise refusal("The list takes only a film, for the style in use there.", f"fp style {L.cli} list [--film F]")
        if a.film:
            k = styles.chosen(data, find_film(data, a.film))[0]
            print(style_cell(data, k) if k else "no style is in use")
            return 0
        print(json.dumps(have, indent=2, ensure_ascii=False) if a.json else "\n".join(style_cell(data, k) for k in have) or "no styles")
        return 0
    if a.json:
        raise refusal("The JSON form is for the list only.")
    if a.op != "use" and a.film:
        raise refusal("A film goes with choosing a style.", f"fp style {L.cli} use ST001 --film F")
    if a.op in ("use", "remove") and given:
        raise refusal("What a style says is changed on the style itself.", f"fp style {L.cli} set ST001 ...")
    if a.op in ("add", "set"):
        words = text_or_file(L, a.words, a.file, "the style's words", styles.WORDS_MAX)
        shown = None if a.refs is None else list(dict.fromkeys(x.strip() for x in a.refs.split(",") if x.strip()))
        for rid in shown or []:
            x = find_ref(data, rid)
            if x.get("kind") != "image" or shelf.to_make(x):
                raise refusal(f"Library {rid} is not a picture that is there, so it cannot be an example of a style.")
        new = {"title": None if a.title is None else free_text(a.title, "the title", 120),
               "note": None if a.note is None else free_text(a.note, "the note", ABOUT_MAX), "words": words, "refs": shown}
    if a.op == "add":
        if a.target:
            raise UserError(f"unexpected argument '{a.target}': add numbers the style itself")
        if not new["title"]:
            raise refusal("A new style needs a name.", "--title T")
        sid, n = next_id(have, styles.STYLE_ID, data, "styles_seq")
        k = {"id": sid, "title": new["title"], "note": new["note"] or "", "words": new["words"] or "", "refs": new["refs"] or [],
             "by": actor(), "date": now()}
        have.append(k)
        data["styles_seq"] = n
        first = not data.get("style")
        if first:
            data["style"] = sid
        said = f"style {sid} added: {k['title']}" + (", in use for the world" if first else "")
        L.save(said)
        print(said)
        return 0
    if not a.target:
        raise refusal("Name the style.", f"fp style {L.cli} {a.op} ST001")
    if a.op == "use":
        if a.film and a.picture:
            raise refusal("Choose the style for a film or for a picture, not both.")
        own = bool(a.film or a.picture)
        if a.target == "same" and not own:
            raise refusal("The world has nothing above it to take a style from.", f"fp style {L.cli} use none")
        sid = a.target if a.target in ("same", styles.OFF) else find_style(data, a.target)["id"]
        holder, who = data, "the world"
        if a.film:
            holder = find_film(data, a.film)
            who = f"film {holder['id']}"
        elif a.picture:
            holder = find_ref(data, a.picture)
            who = f"library {holder['id']}"
            if not shelf.to_make(holder) or holder.get("kind") != "image":
                raise refusal(f"Library {holder['id']} is not a picture still to be made, so no style can be chosen for it.")
        to = None if sid == "same" or (sid == styles.OFF and not own) else sid
        if to == holder.get("style"):
            raise refusal("Nothing to change: that is what is chosen now.")
        if to:
            holder["style"] = to
        else:
            holder.pop("style")
        event = f"style of {who}: " + ("none" if sid == styles.OFF else "the one of its film or the world" if sid == "same" else
                                       f"{sid} {find_style(data, sid).get('title')}")
        L.save(event)
        print(event)
        return 0
    k = find_style(data, a.target)
    if a.op == "set":
        if new["title"] == "":
            raise refusal("The style's name is empty.")
        changed = [x for x, v in new.items() if v is not None and v != (k.get(x) or type(v)())]
        if not changed:
            raise refusal(f"Nothing to change: give style {k['id']} at least one new value.", "fields: --title, --note, --words, --file, --refs")
        k.update({x: new[x] for x in changed})
        L.save(f"style {k['id']} set: {', '.join(changed)}")
        print(f"style {k['id']} set: {', '.join(changed)}")
        return 0
    for holder in (data, *(data.get("films") or []), *library_of(data)):  # nothing keeps a style that is gone
        if holder.get("style") == k["id"]:
            holder.pop("style")
    data["styles"] = [x for x in have if x is not k]
    L.save(f"style {k['id']} removed: {k.get('title')}")
    print(f"style {k['id']} removed; pictures already made stay as they are")
    return 0


def look_changes(a, k: dict) -> list[str]:
    """Apply the setting flags of `fp look` to a look's recipe; the names of what changed. "" clears the shift."""
    recipe = k["recipe"] = looks.look_of(looks.as_dict(k.get("recipe")))
    for part in ("model", "size"):
        recipe[part] = dict(looks.as_dict(recipe.get(part)))
    changed = []
    if a.build is not None and a.build != recipe["model"].get("unet"):
        if a.build not in [x["path"] for x in looks.builds(comfy_home())["builds"]]:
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
        raise refusal(f"A recipe holds at most {looks.LORAS_MAX} LoRAs.")
    before = {x["path"]: x for x in held}
    here = {x["path"] for x in looks.find_loras(comfy_home(), limit=sys.maxsize)["loras"]} if any(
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
    loader. A look starts from the Krea guide's settings, a recipe kept in ComfyUI's folder, a picture made here or another look.
    One is the world's default; a film or a wanted picture may choose its own."""
    L = Ledger(a.project).load()
    data = L.data
    held = data.setdefault("looks", [])
    if a.op == "list" and a.target:
        find = {"builds": looks.builds, "recipes": looks.find_recipes, "loras": looks.find_loras}.get(a.target)
        if find is None:
            raise refusal("The list is of the world's recipes, or of what is on this PC: builds, loras, recipes (ComfyUI's).")
        got = find(comfy_home(), a.words or "")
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
            print("no recipes")
        return 0
    if a.json:
        raise refusal("The JSON form is for the list only.")
    if a.op != "use" and (a.film is not None or a.picture is not None):
        raise refusal("A film or a picture goes with choosing a recipe.", f"fp look {L.cli} use LK001 [--film F | --for rNNN]")
    if a.op != "add" and (a.recipe or a.of):
        raise refusal("A recipe or a picture to start from goes with a new recipe.", f"fp look {L.cli} add ...")
    if a.op in ("use", "remove") and any(getattr(a, x) is not None for x in ("title", *LOOK_SETTINGS)):
        raise refusal("A recipe's settings are changed on the recipe itself.", f"fp look {L.cli} set LK001 ...")
    if a.op == "add":
        if a.target:
            raise UserError(f"unexpected argument '{a.target}': add numbers the look itself")
        if a.recipe and a.of:
            raise refusal("A recipe starts from one thing: one of ComfyUI's or a picture, not both.")
        title, source, notes = "", looks.GUIDE_TITLE, []
        recipe = looks.look_of(looks.GUIDE)
        if a.recipe:
            try:
                recipe, notes = looks.from_recipe(looks.read_recipe(comfy_home(), a.recipe))
                notes += looks.with_triggers(recipe, comfy_home())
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
                raise refusal(f"The recipe of library {src['id']} was not recorded, so no recipe can be saved from it.")
            if made.get("edit"):
                raise refusal(f"Library {src['id']} was made from another picture, so it has no recipe of its own to save.")
            try:
                recipe, notes = looks.from_recipe(made["recipe"])
            except ValueError as e:
                raise refusal(str(e))
            title, source = f"as {src['id']}", f"picture {src['id']}"
        title = free_text(a.title or title, "the title", 120)
        if not title:
            raise refusal("A new recipe needs a name.", "--title T")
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
        raise refusal("Name the recipe.", f"fp look {L.cli} {a.op} LK001")
    if a.op == "use":
        if a.film and a.picture:
            raise refusal("Choose the recipe for a film or for a picture, not both.")
        k = None if a.target == "none" else find_look(data, a.target)
        holder, who = data, "the world"
        if a.film:
            holder = find_film(data, a.film)
            who = f"film {holder['id']}"
        elif a.picture:
            holder = find_ref(data, a.picture)
            who = f"library {holder['id']}"
            if not shelf.to_make(holder) or holder.get("kind") != "image":
                raise refusal(f"Library {holder['id']} is not a picture still to be made, so no recipe can be chosen for it.")
        if (k and k["id"]) == holder.get("look"):
            raise refusal("Nothing to change: that recipe is the one chosen now.")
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
                raise refusal("The recipe's name is empty.")
        if not changed:
            raise refusal(f"Nothing to change: give recipe {k['id']} at least one new value.")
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


def _current_jobs(data, sc: dict) -> list[dict]:
    """The scene's current jobs: those on the ladder, the open replacements and the drafts. Any other final job is history."""
    on = [jb["id"] for jb in ladder_jobs(data, sc)]
    keep = {jb["id"] for jb in rehearsals.runs(sc) if jb["id"] in on or job_grade(jb) == "draft" or replacing(data, sc, jb)}
    return [jb for jb in sc["jobs"] if (jb.get("rehearses") or jb["id"]) in keep]  # a rehearsal goes with its run


def _taken_ids(L: Ledger) -> set[str]:
    """Every id a scene, shot or job of the world has, or had and left versions under."""
    return {key.split("/")[0] for key in L.data.get("removed_max") or {}} | {
        x for gone in requests_store.removed(L.data) for x in gone["ids"]} | {
        x["id"] for sc in L.data["scenes"] for x in (sc, *sc["shots"], *sc["jobs"])}


def free_id(L: Ledger, ids: list[str], first: str, taken: set[str]) -> str:
    """The id a form fills in for one more of `ids` (in their order): the newest numbered one's pattern counted on, by tens
    where the numbers go by tens; `first` when none has a number. Never one that is taken or left files behind."""
    last = next((m for x in reversed(ids) if (m := re.fullmatch(r"(.*?)([0-9]{1,6})", x))), None)
    stem, digits = last.groups() if last else re.fullmatch(r"(.*?)([0-9]+)", first).groups()
    used = [int(m[1]) for x in ids if (m := re.fullmatch(re.escape(stem) + r"([0-9]{1,6})", x))]
    start = used[0] if used else int(digits)
    step = 10 if len(digits) > 1 and start and start % 10 == 0 else 1
    n = (max(used) // step + 1) * step if used else start
    while (new := f"{stem}{n:0{len(digits)}d}") in taken or any(
            (L.dir / folder / new).exists() for folder in ("jobs", "scenes", "stills", "previs", "blockout", "refs")):
        n += step
    return new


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


def _copy_job_json(L: Ledger, old: str, new: str, copied: dict[Path, Path], made: list[Path], marks: tuple | None = None) -> None:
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
        files_.new(made[-1], text)
        return
    if spec.get("written_by") == load_targets().WRITTEN_BY:
        return

    def moved(rel):
        if not isinstance(rel, str) or not rel.strip():
            return rel
        f = files_.named(L.dir, rel, was).file
        try:
            return posix(os.path.relpath(copied.get(f, f), now_.resolve()))
        except ValueError:  # another drive
            return posix(copied.get(f, f))

    inputs = spec.get("inputs")
    if isinstance(inputs, dict):
        words = inputs.get("prompt_file") or "prompt.txt"
        if isinstance(words, str):
            _copy_text(L, {"path": posix(was / words)}, f"jobs/{new}", copied, made, marks)
        inputs["prompt_file"] = moved(words)
        for key in ("reference_images", "reference_videos", "reference_audios"):
            if isinstance(inputs.get(key), list):
                inputs[key] = [moved(x) for x in inputs[key]]
    now_.mkdir(parents=True, exist_ok=True)
    made.append(now_ / "job.json")
    files_.new(made[-1], files_.as_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n"))


def _copy_text(L: Ledger, entry: dict, folder: str, copied: dict[Path, Path], made: list[Path], marks: tuple | None = None) -> None:
    """The variant's own copy of a text version's file; the entry then names it. A file that is gone, one that holds a key, or a
    prompt outside the world (outside_prompt), is not copied and the entry keeps naming the parent's. copied: what this folder
    has already; made: every file written; marks: whose lines it has said now (said.renamed)."""
    f = abs_path(L, entry.get("path") or "").resolve()
    if not entry.get("path") or not f.is_file() or holds_a_key(f) or (
            folder.startswith("jobs/") and not in_world(L, entry["path"])):
        return
    if f not in copied:
        target = L.dir / folder / f.name
        n = 1
        while target.exists():
            n += 1
            target = L.dir / folder / f"{f.stem}_{n}{f.suffix}"
        target.parent.mkdir(parents=True, exist_ok=True)
        made.append(target)
        raw = f.read_bytes() if marks else b""
        new = said_.renamed(raw, *marks) if marks else raw
        if new != raw:
            files_.new(target, new)
        else:
            files_.copy_new(f, target)
        copied[f] = target.resolve()
    if marks and entry.get("sha1") == file_sha1(f):
        entry["sha1"], entry["bytes"] = facts(copied[f])[:2]
    entry["path"] = store_path(L, copied[f])


def drop_made(L: Ledger, made: list[Path]) -> None:
    """Take away the files of a copy that could not be saved, and the folders that were made for them."""
    for f in made:
        f.unlink(missing_ok=True)
        for d in (f.parent, f.parent.parent):
            if d != L.dir and d.is_dir() and not any(d.iterdir()):
                d.rmdir()


def _fork_film(L: Ledger, a, film: dict) -> int:
    """fp film fork: the film again as a variant (forks.py says what goes along). The files first, then one save; a fork that
    cannot be saved leaves no file behind."""
    if any(x is not None for x in (a.about, *(getattr(a, k) for k in FILM_FORMAT), a.budget, a.order, a.background, a.background_file)):
        raise refusal("A variant starts as its parent is; only its title is given. Change the rest on the variant.",
                      f"fp film {L.cli} fork {film['id']} --title T")
    data, films = L.data, L.data["films"]
    title = free_text(a.title if a.title is not None else f"{str(film.get('title'))[:180]} (variant)", "the title", 200)
    if not title:
        raise refusal("The variant needs a title.", f"fp film {L.cli} fork {film['id']} --title T")
    fid, seq = next_id(films, "f", data, "films_seq", 2)
    new = copy.deepcopy({k: v for k, v in film.items() if k not in ("budget_usd", "cuts", "cut", "cuts_seq", "created", "forked_from",
                                                                            arrivals.FIELD)})  # a standing upload is given per film
    new.update(id=fid, title=title, order=max((f.get("order", 0) for f in films), default=0) + 1,
               created=now(), forked_from={"film": film["id"], "title": film.get("title"), "films": [film["id"], *forks.line_of(film)]})
    order = max((sc.get("order", 0) for sc in data["scenes"]), default=0)
    scenes, sids, jids, history_jobs, taken = [], {}, {}, 0, _taken_ids(L)
    for i, sc in enumerate(film_scenes(data, film), 1):
        sids[sc["id"]] = _fresh_scene_id(L, sc, taken)
        jobs = _current_jobs(data, sc)
        history_jobs += len(sc["jobs"]) - len(jobs)
        for jb in jobs:
            jids[jb["id"]] = _fresh_job_id(L, fid, jb["id"], taken)
        scenes.append({**forks.copy_scene(sc, sids[sc["id"]], fid, jobs, jids), "order": order + i})
    cuts.fork(film, new, [(sc["id"], sids[sc["id"]], forks.shot_names(sc, sids[sc["id"]])) for sc in film_scenes(data, film)])
    forks.carry_on([jb for sc in scenes for jb in sc["jobs"]], jids)
    made: list[Path] = []
    marks = ((film["id"], fid), sids)
    said_.copied(new, sids)
    try:
        copied: dict[str, dict[Path, Path]] = {}  # by folder: a file two owners name is copied for each
        for entry, folder in forks.texts(new, fid, scenes):
            _copy_text(L, entry, folder, copied.setdefault(folder, {}), made, marks)
        for old, jid in jids.items():
            _copy_job_json(L, old, jid, copied.setdefault(f"jobs/{jid}", {}), made, marks)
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
        drop_made(L, made)
        if isinstance(e, OSError):
            raise refusal("The variant's files could not be written, so no variant was made. The disk may be full, or a "
                          "file may be open in another program.")
        raise
    print(f"film {fid} added (order {new['order']}): {title}, a variant of {film['id']}")
    print(f"copied: {len(scenes)} scene(s), {len(jids)} take(s) as drafts, {len(made)} file(s)")
    if history_jobs:
        print(f"note: {history_jobs} take(s) that are history stay with {film['id']}")
    return 0


def run_going(L: Ledger, held: list, jids: set) -> str | None:
    """What is going for the things at these places of the ledger, by the desk's run markers: its job, its scene or the item that is reviewed; None when nothing is."""
    for name in backups.RUN_MARKS:
        f = L.dir / "takes" / "runs" / name
        if not f.exists():
            continue
        m = _run_mark(f)
        if not m:
            return "a run whose marker cannot be read now"
        if m.get("job") in jids:
            return f"take {m['job']}"
        at = ["scenes", m["scene"]] if m.get("scene") else item_path(L.data, m.get("key")) or []
        if any(at[:len(x)] == x for x in held):
            return m.get("key") or f"scene {m['scene']}"
    return None


def film_places(L: Ledger, film: dict) -> list:
    """The places of a film and its scenes in the ledger."""
    return [["films", film["id"]], *(["scenes", sc["id"]] for sc in film_scenes(L.data, film))]


def film_going(L: Ledger, film: dict) -> str | None:
    """What of a film is going now, as run_going says it."""
    return run_going(L, film_places(L, film), {jb["id"] for sc in film_scenes(L.data, film) for jb in sc["jobs"]})


def no_film_run(L: Ledger, film: dict) -> list:
    """film_places; refused while a run of it is going."""
    held, going = film_places(L, film), film_going(L, film)
    if going:
        raise refusal(f"A run of film {film['id']} is going ({going}). Remove the film when it has ended.")
    return held


def _remove_film(L: Ledger, film: dict) -> int:
    """fp film remove: the film goes whole, with its scenes and all they hold, the flags and reports on them. No file is
    deleted and what its takes cost stays in the spend (removed_films), so fp revert brings all of it back."""
    fid, scenes = film["id"], film_scenes(L.data, film)
    sids, jobs = {sc["id"] for sc in scenes}, [(sc, jb) for sc in scenes for jb in sc["jobs"]]
    held = no_film_run(L, film)
    its = lambda x: (item_path(L.data, x.get("item")) or [None, None])[:2] in held
    data = copy.deepcopy(L.data)
    data["films"] = [f for f in data["films"] if f["id"] != fid]
    data["scenes"] = [sc for sc in data["scenes"] if sc["id"] not in sids]
    data["films_seq"] = max(next_id(L.data["films"], "f", L.data, "films_seq", 2)[1] - 1, 0)
    n = {}
    for key in ("flags", "reports"):
        gone = {x["id"] for x in data.get(key) or [] if its(x)}
        n[key] = len(gone)
        if gone:
            data[key] = [x for x in data[key] if x["id"] not in gone]
    for x in library_of(data):
        if sids & set(links(x, "scenes")):
            x["scenes"] = [s for s in x["scenes"] if s not in sids]
    data.setdefault("removed_films", []).append({
        "id": fid, "title": film.get("title"), "date": now(),
        "ids": [x["id"] for sc in scenes for x in (sc, *sc["shots"], *sc["jobs"])],
        "jobs": cut.costs_of([jb for _, jb in jobs])})
    cuts.keep(data, L.data)
    there = ledger_problems(L, L.data)
    new = [said for key, said in ledger_problems(L, data).items() if key not in there]
    if new:
        raise refusal(f"Film {fid} cannot be removed as things stand: {new[0]}", " | ".join(new[1:6]) or None)
    waits = [r for r in off_ledger(L) if r["film"] == fid and r["state"] in ("asked", "sent", "here")]
    takes = sum(len(jb["takes"]) for _, jb in jobs)
    parts = [f"{k} {what}{'' if k == 1 else 's'}" for k, what in (
        (len(scenes), "scene"), (takes, "take"), (n["flags"], "flag"), (n["reports"], "report")) if k]
    L.data = data
    said = f"film {fid} removed" + (" with " + ", ".join(parts) if parts else "")
    shown = said.replace(" take", " version")  # the log keeps its word
    L.save(f"{said}: {film.get('title')}")
    print(shown)
    if parts:
        print("its files stay in their folders")
    if waits:
        print(f"notice: {len(waits)} paid {'request' if len(waits) == 1 else 'requests'} of it did not arrive in the ledger. "
              "To fetch what was paid for, undo the removal first.")
    return 0


FILM_FORMAT = {"aspect": "aspect", "fps": "fps", "length": "target_length_s", "bpm": "bpm", "meter": "meter"}  # flag: field
FORMAT_WORDS = {"aspect": "aspect ratio", "fps": "frames per second", "target_length_s": "target length", "bpm": "tempo", "meter": "metre"}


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

    form = {k: film_format.typed(k, x) for flag, k in FILM_FORMAT.items() if (x := getattr(a, flag)) is not None}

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

    if a.review_arrivals is not None and (a.op != "set" or actor() != "director"):
        raise refusal("Review on arrival uploads what is added to a film to Google without asking again: only the director "
                      "turns it on or off, in the film's settings. A new film starts with it off.")
    if a.op == "add":
        if a.fid:
            raise UserError(f"unexpected argument '{a.fid}': add numbers the film itself")
        title = free_text(a.title or "", "the title", 200)
        if not title:
            raise refusal("A new film needs a title.", f"fp film {L.cli} add --title T")
        film = new_film(data, title, free_text(a.about or "", "the description", ABOUT_MAX), a.order)
        film_format.put(film, **form)
        fid = film["id"]
        if a.song is not None:
            raise refusal("Add the film first, then its song.", f"fp film {L.cli} set FID --song FILE")
        if background:
            film["background"] = background
        if a.budget is not None and budget(a.budget) is not None:
            film["budget_usd"] = budget(a.budget)
        L.save(f"film {fid} added: {title}")
        print(f"film {fid} added (order {film['order']}): {title}")
        return 0
    if not a.fid:
        raise refusal("Name the film.", f"fp film {L.cli} {a.op} FID")
    film = find_film(data, a.fid)
    if a.op == "fork":
        return _fork_film(L, a, film)
    if a.song is not None and a.op != "set":
        raise refusal("A film's song is set on the film.", f"fp film {L.cli} set {film['id']} --song FILE")
    if a.op == "remove":
        if any(x is not None for x in (a.title, a.about, *form, a.budget, a.order, background)):
            raise refusal("Removing a film takes no field.", f"fp film {L.cli} remove {film['id']}")
        return _remove_film(L, film)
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
    film_format.put(film, **form)
    changed += [f"{FORMAT_WORDS[k]} {x if x is not None else '-'}" for k, x in form.items()]
    if a.budget is not None:
        film["budget_usd"] = budget(a.budget)
        changed.append(f"budget {money(film['budget_usd']) if film['budget_usd'] is not None else '-'}")
    stays: list[str] = []
    if a.song is not None:
        if a.song.strip():
            was = film_format.song_file(film)
            film["song"] = film_format.with_song(film, film_song(L, film, a.song))
            changed.append(f"song \"{film['song']['label']}\"")
            stays = song_stays_said(*song_stays(L, film, was))
        elif film_format.song_file(film):
            film["song"] = film_format.with_song(film, None)
            changed.append("song - (the file stays)")
        else:
            raise refusal(f"Film {film['id']} has no song.")
    if a.song_gain is not None:
        if not film_format.song_file(film):
            raise refusal(f"Film {film['id']} has no song.")
        film["song"]["gain_db"] = num(audio_range("The volume", a.song_gain, *AUDIO_GAIN, "dB"))
        changed.append(f"song volume {film['song']['gain_db']:g} dB")
    if a.order is not None:
        film["order"] = a.order
        changed.append(f"order {a.order}")
    was_go = film[arrivals.FIELD].get("go") if isinstance(film.get(arrivals.FIELD), dict) else None
    if a.review_arrivals == "off":
        film.pop(arrivals.FIELD, None)
        changed.append("review on arrival off")
    elif a.review_arrivals == "on":
        if reviews_arrivals(L, film) is None:  # on already: what waits since then still counts
            film[arrivals.FIELD] = {"on_since": now(), "go": arrivals.give(L.dir)}
            for e in [guises.picture(data, one, g["id"]) for _, _, one, g in guises.every(data)]:  # they go with a take: as they are now
                if e and not e.get("sha1") and picture_there(L, e.get("path")):
                    e["sha1"], e["bytes"], _ = facts(abs_path(L, e["path"]))
        else:
            was_go = None
        changed.append("review on arrival on: what the director adds from now on is uploaded to Google for Gemini's facts")
    if not changed:
        raise refusal(f"Nothing to change: give film {film['id']} at least one new value.",
                      "fields: --title, --about, --aspect, --fps, --length, --bpm, --meter, --budget, --song, --order, --background, --background-file, "
                      "--review-arrivals")
    L.save(f"film {film['id']} set: {', '.join(changed)}")
    if a.review_arrivals is not None:
        arrivals.take_back(L.dir, was_go)
    print(f"film {film['id']} set: {', '.join(changed)}")
    for line in stays:
        print(f"notice: {line}")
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
    """What each shot still needs, and whether it can run: a read, it writes and blocks nothing."""
    L = Ledger(a.project).load()
    with files_.for_show(L.dir):
        r = readiness(L, a.film, a.scene, a.job)
    if a.json:
        print(json.dumps(r, indent=2, ensure_ascii=False))
        return 0

    def counts(c):
        return (f"{c['shots']} shot(s), {c['ready']} can run, "
                f"{c['missing']} missing, {c['cautions']} not locked")

    for f in r["films"]:
        print(f"film {f['id'] or '-'} \"{f['title']}\": {counts(f['counts'])}")
        for sc in f["scenes"]:
            print(f"  {sc['id']} {sc['name'] or ''} (track {sc['track']}): {counts(sc['counts'])}")
            for x in sc["needs"]:
                print(f"    scene needs {'have' if x['exists'] else 'MISSING'} {x['label']}: {x['note']}")
            for sh in sc["shots"]:
                e = sh["earliest"]
                print(f"    {sh['shot']} [take {sh['job'] or '-'}] {'can run' if sh['run']['ready'] else 'cannot run'}"
                      + (f" | earliest missing: {e['label']}" + (f" ({e['own_job']})" if e["own_job"] else "") if e else ""))
                for u in sh["run"]["unmet"]:
                    print(f"      stops   {u}")
                for u in sh["run"]["notices"]:
                    print(f"      notice  {u}")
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
    names = idents.names_of(data)
    p, whole = c["path"], next((x for x in (c.get("after"), c.get("before")) if isinstance(x, dict)), {})
    if p[0] in ("flags", "reports") and len(p) > 1 and p[1] != changes.ORDER:
        entry = whole if "item" in whole else changes.at(data, p[:2])
        about = item_path(data, entry.get("item") if isinstance(entry, dict) else None)
        inside = changes.items_of(about, films.get(about[1])) if about else []
        return {**{key: 0 for key, _ in inside}, **dict(changes.items_of(p, names=names))}
    if p[0] == "films" and p[2:3] == ["cuts"] and len(p) > 5:
        return cuts.items_changed(data, c)
    if p[0] == "scenes" and len(p) > 1:
        its = (c.get("before"), c.get("after")) if p[2:] == ["film"] else (films.get(p[1], whole.get("film")),)
        return {key: depth for film in its for key, depth in changes.items_of(p, film)}
    return dict(changes.items_of(p, names=names))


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
        book = {"cast": ["bible", "cast"], "location": ["bible", "locations"], "prop": ["bible", "props"], "library": ["library"]}.get(m.group(12))
        return book and [*book, m.group(13)]
    if m.group(6) or m.group(8):
        cat, ident = m.group(6) or "job", m.group(7) or m.group(8)
        sid = next((sc["id"] for c, _, sc in id_owners(data, ident) if c == cat), None)
        return sid and ["scenes", sid, f"{cat}s", ident, *(["takes", m.group(9)] if m.group(8) else [])]
    if m.group(16):
        return ["films", m.group(16)]
    sid = item_scene(key)
    if m.group(17):
        return ["films", m.group(17), "cuts", m.group(18)]
    if m.group(2):
        return ["scenes", sid]
    if m.group(4):
        return ["scenes", sid, *(["plan"] if m.group(5) == "plan" else ["artifacts", m.group(5)])]
    if m.group(10):  # in the cut that plays
        film = next((cuts.film_of(data, sc) for sc in data["scenes"] if sc["id"] == sid), None)
        return film and ["films", film["id"], "cuts", film["cut"], "sounds", f"{sid}/{m.group(11)}"]
    return ["scenes", sid, "lines", m.group(15)]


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
        if p[0] == "scenes" and len(p) == 6 and p[4] == "takes" and "after" in c:
            return "A version stays on record: a run, its cost and a sent request cannot be undone. Reject the version instead."
        if why := cuts.before_cuts(c):
            return why
        if p[0] == "costs" or (len(p) == 7 and p[4] == "takes" and p[6] == "usd"):
            return "What was spent stays on record. Enter the right amount instead."
        if p[0] == "reports" and "after" in c:  # one that went with its film comes back
            return "A review report stays on record: the request it answers was sent."
        if p[0] == "learnings" and len(p) == 2 and (c.get("after") or {}).get("platform"):
            return "This learning is also in the platform's inbox, where an undo does not reach."
        if p[0] == "scenes" and len(p) == 4 and p[2] == "jobs" and "before" not in c and job_was_run(L, p[3]):
            return f"Take {p[3]} was run or is running, so it stays."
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
                return f"Take {ran} was run or is running, so it stays."
            continue  # its files are the parent's: what the parent's runs used stays on record there
        what, keys = "", []
        if p[0] == "library" and len(p) > 1 and ("before" not in c if len(p) == 2 else p[2] in shelf.USED):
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
            return f"{what} was used by a run of take {job}, so it stays on record."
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
            runs = {f"take_{n}" for n in requests_store.numbers(L.dir / "jobs" / jid)} | marks.get(jid, set())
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
    if requests_store.numbers(L.dir / "jobs" / jid):
        return True
    return any(_run_mark(f).get("job") == jid for f in (L.dir / "takes" / "runs").glob("*.json"))


def ledger_problems(L: Ledger, data: dict) -> dict[tuple, str]:
    """What the commands would refuse in the ledger `data`, {what is wrong: one sentence}. Every rule is the function the
    command itself calls (check_*, and those they share), so a revert is held to it without a second copy. A revert may
    add no problem to those of the ledger L holds now. Rules a command judges only at the moment of a change (a
    clip that is replaced, an H3 setting) are asked only where data differs from L's."""
    out: dict[tuple, str] = {}
    then = copy.copy(L)
    then.data = data

    def rule(key: tuple, who: str, check, *args) -> None:
        try:
            check(*args)
        except UserError as e:
            said = str(e).splitlines()[0]
            out[key] = f"{who}: {said}" if who else said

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
        sha = {x.get("v"): x.get("sha1") for x in was_slots.get(key, {}).get("versions") or []}
        for v in [x["v"] for x in vs if x.get("sha1") != sha.get(x["v"], x.get("sha1")) and key.split("/")[-1] in KINDS[PROJECT]]:  # other
            # words in the same version; in any other text only a word that was settled as a name (naming.settle)
            rule(("amend", key, v), who, check_amend, L, key.split("/")[-1], was_slots[key], v)
    for what, (book, *_) in OWNED.items():
        now_, was = (d["bible"].get(book) or {} for d in (data, L.data))
        for name in was:
            if name not in now_:
                rule((what, name), "", check_unnamed, data, what, name)
    for name, entry in (data["bible"].get("locations") or {}).items():
        rule(("plate", name), "", check_plate, then, name, entry, (L.data["bible"].get("locations") or {}).get(name))
    for kind, name, _, g in guises.every(data):
        if g.get("picture"):
            rule(("picture", kind, name, g["id"], g["picture"]), f"the picture of {name}", find_ref, data, g["picture"])
    jobs = {jb["id"]: jb for sc in L.data["scenes"] for jb in sc["jobs"]}
    for sc in data["scenes"]:
        sid = sc["id"]
        rule(("film", sid, sc.get("film")), f"scene {sid}", find_film, data, sc.get("film"))
        for who in continuity.view(sc)["cast"]:
            rule(("continuity", sid, who), f"the continuity of scene {sid}", check_named, data, "cast", [who])
        for ln in sc.get("lines") or []:
            rule(("speaker", sid, ln["id"], ln.get("who")), f"line {sid}/{ln['id']}", check_speaker, data, ln.get("who"))
            if ln.get("clip"):
                rule(("clip", sid, ln["id"], ln["clip"]), f"line {sid}/{ln['id']}", find_ref, data, ln["clip"])
        for au in cuts.named(data, sc):
            if (au.get("made_from") or {}).get("line"):
                rule(("line", sid, au["id"]), f"sound {sid}/{au['id']}", find_line, sc, au["made_from"]["line"], True)
        for jb in sc["jobs"]:
            _job_problems(then, sc, jb, jobs.get(jb["id"]), rule)
    for c, _ in cuts.every(data):
        for p in c["pieces"]:
            rule(("piece", c["id"], p["id"], p["take"]), f"{cuts.called(c)}, a piece of {p['shot']}", check_plays, data, p)
    lib = library_of(data)
    for x in lib:
        who = f"library {x['id']}"
        for what, field in (("cast", "cast"), ("location", "locations"), ("prop", "props"), ("scene", "scenes")):
            for name in links(x, field):
                rule((who, what, name), who, check_named, data, what, [name])
        if at := shelf.path(x):
            rule((who, "path", at), who, check_one_entry, lib, at, x)
        rule((who, "state"), "", check_filled, x, state_of(x))
    for step, model in (data["models"].items() if isinstance(data.get("models"), dict) else ()):
        rule(("model", step, str(model)), "", check_step_model, step, model)
    for who, holder in (("the world", data), *((f"film {f['id']}", f) for f in data.get("films") or []),
                        *((f"library {x['id']}", x) for x in lib)):
        if holder.get("look"):
            rule(("look", who, str(holder["look"])), who, find_look, data, holder["look"])
        if holder.get("style") and holder["style"] != styles.OFF:
            rule(("style", who, str(holder["style"])), who, find_style, data, holder["style"])
    for kind, name, x in real_designs.entries(data):
        rule(("source", kind, name), "", check_source_name, kind, name, x)
        for rid in real_designs.refs(x):
            rule(("source", kind, name, rid), "", check_source_ref, data, kind, name, rid)
    for k in data.get("locks") or []:
        rule(("lock", k["id"], k.get("owner")), f"lock {k['id']}", lock_owner, data, k.get("kind"), k.get("owner"))
    if campaign_file(data) and campaign_file(data) != campaign_file(L.data):
        rule(("campaign_file",), "", check_campaign_file, L, campaign_file(data))
    for k in data.get("looks") or []:
        rule(("look", k["id"]), f"look {k['id']}", check_look, k)
    for k in data.get("styles") or []:
        for rid in styles.refs(k):
            rule(("style", k["id"], rid), f"style {k['id']}", find_ref, data, rid)
    scenes = {sc["id"] for sc in data["scenes"]}
    for x in [*(data.get("flags") or []), *(data.get("reports") or [])]:
        sid = item_scene(x.get("item"))
        if x.get("state") not in ("addressed", "ignored") or (sid and sid not in scenes):  # _remove_scene: any flag
            rule(("item", x["id"], x.get("item")), f"{'flag' if 'state' in x else 'report'} {x['id']}", check_item, then,
                 x.get("item"))
    return out


def check_plays(data, p: dict) -> None:
    """A piece of a cut plays a take that is there and shows its shot."""
    if not p["take"]:
        return
    jid, _, n = p["take"].rpartition("/")
    sc, jb = cut.job_of(data, jid)
    t = cut.take_of(jb, n) if jb else None
    if t is None:
        raise refusal(f"{p['take']} is not there.")
    if not cut.shows(sc, t, p["shot"]):
        raise refusal(f"{p['take']} does not show {p['shot']}.")


def _job_problems(L: Ledger, sc: dict, jb: dict, was: dict | None, rule) -> None:
    """ledger_problems for one job; was: the job as it is now (None: it would come back)."""
    jid, who, refs, h3 = jb["id"], f"take {jb['id']}", jb.get("refs") or [], jb.get("h3") or {}
    segments = h3.get("segments") or []
    for sh in jb.get("shots") or []:
        rule((jid, "shot", sh), who, check_job_shots, sc, jid, [sh])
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
    for t in jb["takes"]:
        rule((jid, "symptoms", t.get("n")), f"version {t.get('n')} of {jid}", check_symptoms, t.get("symptoms"), t.get("verdict"))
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


FILE_FIELDS = ("sheet", "voice", "plate", "video", "campaign_file")  # a path kept as typed, with no sha1: a command warns, never refuses


def _typed_files(key, x):
    if isinstance(x, dict):
        for k, y in x.items():
            yield from _typed_files(k, y)
        if x.get("tags") is not None and not x.get("sha1"):  # a library entry whose file's contents are not noted
            yield from _typed_files("video", x.get("path"))
    elif key in FILE_FIELDS and isinstance(x, str) and x and not re.match(r"[A-Za-z]{2,}:", x):  # not memory:...
        yield x


EDITED = re.compile(r"(?:project|film:(\S+)) (story|script|song) (v\d+) (amended|removed) by \w+(?: \(was (\w+))?.*", re.S)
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
    was = MARK_WORDS.get(m[5], m[5])
    return (f"{TEXT_WORDS[m[2]]} {m[3]} {'edited in place' if m[4] == 'amended' else 'removed'}"
            + (f", film {m[1]}" if m[1] else "") + (f" (it was {was})" if was else ""))


SAID_JOB = re.compile(r"(^|; |\b(?:as|of|on) )job[ :](?=[\w-])")
SAID_TAKE = re.compile(r"\btake[ :]([\w-]+)/(\d+)")
SAID_OVER = re.compile(r"; superseded take (?=[\d, ]+(?:; symptoms [\w, -]+)?$)")
SAID_WITH = re.compile(r"^((?:film|scene|job) [\w-]+ removed with )(.+)$")  # what went along, as things.remove and a film's removal count it
SAID_TRY = re.compile(r"^(library [\w-]+ (?:is )?)take (?=\d)")  # a picture's tries are its versions
SAID_SENT = re.compile(r"(; (?:not )?sent by )job(s?) (?=[\w., -]+(?:; not sent by jobs? [\w., -]+)?$)")


def _went_along(m) -> str:
    """The counts of a removal in the desk's words. A scene's are the log's while they count jobs; a film's and a job's count no jobs, and
    say version once they are reworded, so nothing is reworded twice."""
    said = m[2]
    if m[1].startswith("scene ") and not re.search(r"\d+ jobs?\b", said) or re.search(r"\d+ versions?\b", said):
        return m[0]
    said = re.sub(r"(\d+ )take(s?)\b", r"\1version\2", said)
    return m[1] + re.sub(r"(\d+ )job(s?)\b", r"\1take\2", said)


def desk_event(event: str) -> str:
    """plain_event as the desk's pages are given it: a job is a take there, and one of its videos a version. The log keeps the ledger's words, which
    other code finds entries by. Only what the ledger wrote is reworded: what stands behind a colon is mostly the director's, or a file."""
    undid, body = re.match(r"((?:Undid change \d+: )*)(.*)", plain_event(event), re.S).groups()
    words = lambda x: SAID_JOB.sub(r"\1take ", SAID_TAKE.sub(r"version \2 of \1", x))  # noqa: E731
    head, colon, rest = body.partition(": ")
    if head.startswith(("job ", "cut of ", "emptied after ")):  # the last names what was kept of, each by its own event
        rest = words(rest)
    elif head.startswith("take "):
        head, rest = (head, SAID_OVER.sub("; superseded version ", rest)) if colon else (SAID_OVER.sub("; superseded version ", head), rest)
    head = re.sub(r"^note on ([\w-]+) take (\d+)", r"note on version \2 of \1", head)
    head = SAID_TRY.sub(r"\1version ", SAID_WITH.sub(_went_along, head))
    said = f"{words(head)}{colon}{rest}"
    return undid + SAID_SENT.sub(r"\1take\2 ", said)


def revert_notices(L: Ledger, save: dict) -> list[str]:
    """What a revert that goes through cannot do, or leaves for the director to see to: plain sentences."""
    out = []
    for c in save["changes"]:
        p, was, now_ = c["path"], c.get("before"), c.get("after")
        if p[0] in ("bible", "scenes"):
            out += [f"The file {f} is not there any more. Its name goes back, the picture or sound does not."
                    for f in (*_typed_files(p[-1], was), *(guises.files_in(L.data, was, p[-1]) if p[0] == "bible" else ())) if not abs_path(L, f).exists()]
        if p[4:5] == ["sounds"] and len(p) == 6 and "before" not in c and (now_ or {}).get("made_from"):
            out.append(f"Sound {p[5].partition('/')[2]} was made by a voice run. The run, its cost and the file stay on record; only the "
                       f"sound leaves the scene.")
    return list(dict.fromkeys(out))


def _beside_current(L: Ledger, save: dict) -> tuple[list[dict], list[str]]:
    """The changes to put back, and what to say of them: versions that were removed with the current one, whose slot
    holds a new one in use by now, come back as earlier versions beside it."""
    found, said = list(save["changes"]), []
    for c in save["changes"]:
        sl = changes.at(L.data, c["path"][:-1]) if c["path"][-1] == "current" else None
        gone = [x for x in found if x["path"][:-1] == [*c["path"][:-1], "versions"] and "after" not in x]
        if not gone or not isinstance(sl, dict) or sl.get("current") in (None, c.get("after")):
            continue
        found.remove(c)
        said.append(f"{sl['current']} stays the version in use; what comes back stands before it.")
    return found, said


def _stands(s: dict, n: int) -> bool:
    """Whether a save (of history) came after change n and stands in the way of its Undo. One that was undone since, and that Undo, do not:
    undoing either would bring it back, and lead here again."""
    return bool(s["n"]) and s["n"] > n and not s["reverted_by"] and (s["reverts"] or 0) <= n


def revert_plan(L: Ledger, n: int) -> tuple[dict, dict, list[str], list[tuple[str, bytes]], "sessions.Outside | None"]:
    """(the ledger's data with change n put back, the change, its notices, the files to write with it and the write of
    the campaign file, as Ledger.save takes them), or a UserError saying why it cannot be. Nothing is written here. A version comes back only with the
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
    then = film_format.from_before(L.data, n, L.migrated)
    found, said = film_format.as_now(L.data, found, then), said + film_format.notice(found, then)
    data, writes, outside = copy.deepcopy(L.data), [], None
    whole = any("after" not in c and (c["path"][0] == "films" and len(c["path"]) == 2 or c["path"][0] == "scenes" and (
        len(c["path"]) == 2 or c["path"][2] in ("shots", "jobs") and (len(c["path"]) == 4 or len(c["path"]) == 6 and c["path"][4] == "takes")))
        for c in found)  # a film, or what things.py takes out
    here = sys.modules[__name__]
    if any(c["path"][0] == "sessions" for c in found):
        sessions.check_whole(here, L)
    for c in found:  # a removal done again: the list it is noted in went with its undo
        if c["path"][0] in ("removed_films", "removed"):
            data.setdefault(c["path"][0], [])
    saves = [s["changes"] for s in reversed(history(L.data)) if s["n"] and s["n"] > n]
    since = [c for s in saves for c in s]
    beats = lambda entry: _beats_file(L, data, entry)  # noqa: E731
    try:
        found, way = rows_.to_undo(L.data, save["changes"], found, [(s["changes"], _stands(s, n), s["reverts"] is not None) for s in history(L.data) if s["n"] and s["n"] > n], beats,
                                  lambda d: _plans_in(L, d))
    except rows_.Settled:
        raise refusal("What you set by hand is what the shot plan says now, so nothing of this change is left to undo.")
    except rows_.NoList:
        raise refusal("This was made over a beats list that is not there any more, so it cannot be put back. Set which beats the shot shows on Storyboard instead.")
    old = n <= cuts.born(L.data["log"], L.migrated)
    found = said_.told_now(L.data, found)
    way = way or said_.in_the_way(L.data, save["changes"], [(s["n"], s["changes"], _stands(s, n), s["reverts"] is not None) for s in history(L.data) if s["n"] and s["n"] > n])
    pictured = shelf_undo.in_the_way(L.data, save["changes"], [(s["changes"], _stands(s, n), s["reverts"] is not None) for s in history(L.data) if s["n"] and s["n"] > n])
    for sc in data["scenes"]:  # a list it is noted in went with its undo
        if any(c["path"][:3] == ["scenes", sc["id"], "lines_gone"] for c in found):
            sc.setdefault("lines_gone", [])
    try:
        if way:
            raise changes.ChangedSince(way["path"], lambda c: c is way)
        guises.unfold(data, found, n)
        shelf.unfold(data, found, n)
        if old:  # told as the cuts hold it now; its looks stay as they were then, where unfold has put the world's
            found = cuts.added_before(L.data, found, since, lambda d: [*_to_plain(d), *film_format.migrate(d), *cuts.migrate(d)])
        todo = found if any("changed" in c for c in found) else cuts.to_undo(L.data, found, saves)
        if no := next((c for c in todo if "changed" in c), None):
            raise changes.ChangedSince(no["changed"], no.get("by"))
        changes.put_back(data, todo)
        if cuts.archived_final(L.data, data):
            raise refusal(ARCHIVED_FIRST)
        for sc, jb in ((sc, jb) for sc in L.data["scenes"] for jb in sc["jobs"] if not jb.get("archived")):  # an unarchiving undone archives
            if (cut.job_of(data, jb["id"])[1] or {}).get("archived"):
                _may_archive(L, sc, jb)
        if pictured:
            raise changes.ChangedSince(pictured["path"], lambda c: c is pictured)
        if path := cuts.half(data, found):
            raise changes.ChangedSince(path)
        cuts.migrate(data)  # what comes back from before a film held its cut
        shelf.migrate(data)
        guises.migrate(data)
        for sc in data["scenes"]:
            said_.tidy(sc)
        rows_.migrate(data, beats)
        _plans_in(L, data)
        guises.fold(data, found, n)
        guises.strays(data)
        cuts.keep(data, L.data)
        if save["reverts"] is None:  # else what goes was there before the save that is undone now
            cuts.forget(data, found)
        cut.undone(L.data, data, found, since, old, lambda d, sc: sibling("cut_reel").shots_of(L, sc)[0])
        if data.get("names") != L.data.get("names"):  # a name goes back: everything is told in it again
            if name := idents.twice(L.data, data["names"]):
                raise refusal(f"There is another {name} in this world now, so this name cannot go back. Give that one another name first.")
            for i in idents.live(L.data):
                idents.make_way(data["names"], i)
            data = idents.renamed({**data, "names": L.data["names"]}, data["names"], L.text, L._as_read())
    except changes.ChangedSince as e:
        its = [changes.ChangedSince(c["path"]).by for c in found if "before" not in c and len(c["path"]) == 2]  # a film or a scene, with all it came with
        if any(c["path"] == e.path and "before" not in c for c in found) and len(e.path) == 2:
            e.by = lambda c: any(by(c) for by in its)
        standing = lambda by: next((s for s in history(L.data) if _stands(s, n) and any(map(by, s["changes"]))), None)  # noqa: E731
        later = standing(e.by)
        if not later and n <= data.get("guises_from", 0) and e.path[0] == "scenes" and e.path[2:3] == ["shots"]:  # the place was on the shot then
            places = lambda x: [sh.get("location") or None for sh in (x if isinstance(x, list) else [x]) if isinstance(sh, dict)]  # noqa: E731
            if places(changes.at(data, e.path)) != places(next((c.get("after") for c in found if c["path"] == e.path), None)):
                later = standing(lambda c: c["path"] == [*e.path[:2], "location"])
        if pictured:  # the newest of what stands on it goes first
            later = max(filter(None, (later, standing(lambda c: c is pictured))), key=lambda s: s["n"])
        raise refusal("What this changed was changed again since" + (
            f", by change {later['n']} ({desk_event(later['events'][0])}). {on_record(L, later) or 'Undo that one first.'}"
            if later else f", and no Undo leads back to it. {cuts.instead(e.path)}"))
    for at in {tuple(c["path"][:c["path"].index("made_by")]) for c in found if "made_by" in c["path"]}:
        row = changes.at(data, list(at))
        if isinstance(row, dict) and row.get("made_by") == {}:  # it said nothing of who made it before
            del row["made_by"]
    for c in found:
        p = c["path"]
        outside = outside or sessions.undo_write(here, L, save, c)
        edit = p[-3:-2] == ["versions"] and p[-1] == "sha1"
        if edit and changes.at(L.data, [*p[:-3], "current"]) != p[-2]:
            later = next((s for s in history(L.data) if s["n"] and s["n"] > n and s["reverts"] is None and not s["reverted_by"]
                          and any(x["path"] == [*p[:-3], "current"] for x in s["changes"])), None)
            raise refusal(f"{p[-2]} is not the version in use any more, so its edit cannot be undone" + (
                f": change {later['n']} came after it ({desk_event(later['events'][0])}). "
                f"{on_record(L, later) or 'Undo that one first.'}" if later else "."))
        if p[-2:-1] == ["versions"] and "before" not in c:  # its number is not given again: its file is still there
            number_gone(changes.at(data, p[:-2]), vnum(p[-1]))
        back = changes.at(data, p if p[-1] not in ("path", "sha1") else p[:-1])
        if p[0] == "library" and p[2:] == ["take"]:
            back = shelf.in_use(changes.at(data, p[:2]))
        for x in _files_of(back if back is not changes.MISSING else None):
            f, kept = abs_path(L, x["path"]), L.kept_copy(save, x["path"])
            if edit and (not f.is_file() or file_sha1(f) != c.get("after")):
                raise refusal(f"The file {x['path']} was written over since, outside the ledger, so this edit cannot be "
                              "undone. What it holds now is on the page: edit it there.")
            if edit or (kept is not None and not f.exists() and files_.inside(L.dir, f)):
                writes.append((x["path"], kept.read_bytes()))
            elif whole and (not f.exists() or facts(f)[0] != x["sha1"]):  # one lost file never keeps the rest away
                said.append(f"The file {x['path']} is gone or has changed since. All the rest is back.")
            elif not f.exists() or facts(f)[0] != x["sha1"]:
                raise refusal(f"The file {x['path']} is gone or has changed since, so this cannot be put back.")
    writes += naming.packages_back(here, L, data, found)
    for jb in (jb for sc in data["scenes"] for jb in sc["jobs"]):  # a take that is back from before its prompt's names were held by id
        if jb.get("seats") == []:  # an undo took the last one out
            del jb["seats"]
        for t in jb["takes"]:
            if isinstance((t.get("made_with") or {}).get("prompt"), dict):
                t["made_with"] = naming.sent_then(L, jb, t["made_with"])
    writes += sessions.files_back(here, L, data, save, {p for p, _ in writes})
    if any(c["path"][0] == "format" for c in save["changes"]):
        data["format"]["bar_s"] = film_format.bar_seconds(data["format"].get("bpm"), data["format"].get("meter"))
    there = ledger_problems(L, L.data)
    new = [said for key, said in ledger_problems(L, data).items() if key not in there]
    was, ids = ([x["id"] for sc in d["scenes"] for x in (sc, *sc["shots"], *sc["jobs"])] for d in (L.data, data))
    if twice := next((x for x in ids if ids.count(x) > max(1, was.count(x))), None):
        raise refusal(f"This cannot be put back: the id {twice} was given to something else since.")
    if new and whole:  # what was loose in it when it went, or came loose since: said, and never keeps it away
        said += [f"Back, with this still open: {x}" for x in new[:6]]
    elif new:
        raise refusal(f"This cannot be put back as things stand: {new[0]}", " | ".join(new[1:6]) or None)
    for key in ("removed_films", "removed"):
        if not data.get(key):
            data.pop(key, None)
    check_shape(data, L.path)
    return data, save, [*said, *revert_notices(L, save)], writes, outside


def cmd_history(a):
    """Who changed what, newest first: the world's, or one item's with --item (a thread key)."""
    L = Ledger(a.project).load()
    rows = history(L.data, a.item)
    if a.json:
        print(json.dumps(rows[:a.limit], indent=2, ensure_ascii=False))
        return 0
    for s in rows[:a.limit]:
        print(f"{s['n'] or '-'} {s['date']} {s['by'] or '?'}: {'; '.join(map(desk_event, s['events']))}"
              + (f" [reverted by {s['reverted_by']}]" if s["reverted_by"] else ""))
    print(f"changes: {min(len(rows), a.limit)} of {len(rows)}")
    return 0


def cmd_revert(a):
    """Put back what one change changed, as a new change: the director's act."""
    L = Ledger(a.project).load()
    if a.seen is not None and a.seen != len(L.data["log"]):
        raise refusal("The world changed since this was shown. Look again.")
    here = sys.modules[__name__]
    sessions.mend(here, L)
    data, save, notices, writes, outside = revert_plan(L, a.n)
    for film in L.data.get("films") or []:  # undoing an Undo takes a film away as Remove does
        if all(f["id"] != film["id"] for f in data.get("films") or []):
            no_film_run(L, film)
    was, L.data = L.data, data
    away = sessions.files_gone(here, L, was)
    said, what = f"reverted change {a.n}: ", f"the revert of change {save['reverts']}" if save["reverts"] else save["events"][0]
    L.save(said + what, reverts=a.n, writes=writes, deletes=sessions.may_go(here, L, away), outside=outside)
    sessions.take_away(here, L, away)
    print(said + desk_event(what))
    for x in notices:
        print(f"notice: {x}")
    return 0


def outside_files(L: Ledger) -> list[str]:
    """The files the ledger names that are not in the world's folder: an archive of the folder does not hold them."""
    return [p for p in _registered(L) if not files_.inside(L.dir, p)]


def _registered(L: Ledger) -> list[str]:
    """Every text, picture, sound and video the ledger names, as it names them."""
    data = {k: v for k, v in L.data.items() if k != "log"}
    return list(dict.fromkeys([*(x["path"] for x in _files_of(data)), *_typed_files("", data), *(p for x in library_of(data) for p in _typed_files("", x))]))


def named_files(L: Ledger) -> dict[str, Path]:
    """_registered by the file each one is on this disk (normcase), with that file."""
    out = {}
    for stored in _registered(L):
        with contextlib.suppress(files_.NotAPath):
            p = files_.named(L.dir, stored).file
            out[os.path.normcase(str(p))] = p
    return out


def name_refused(L: Ledger | None, *paths: Path) -> bool:
    """One of the paths has a key's name and leads to a file the ledger does not name."""
    odd = [p for p in paths if reads_as_secret(p.name)]
    return bool(odd) and (L is None or any(os.path.normcase(str(p.resolve())) not in named_files(L) for p in odd))


def stays_here(L: Ledger, at, path: Path) -> str | None:
    """Why no word of this text file goes to Google, in a turn or a review, in words that follow its name; None when only what
    it says is left to be looked at (holds_key). at: the file as files.named has it; path: as the ledger names it."""
    if not isinstance(at, files_.WorldPath):
        return "lies outside this world"
    if name_refused(L, at.file, path):
        return "has a key file's name"
    return "is a file of another folder too (a hard link)" if at.file.stat().st_nlink > 1 else None


def archive_leaves(L: Ledger | None, named=()):
    """fn(file): it stays out of an archive, and of the copy before a removal. named: files the ledger named till now."""
    own = {*(named_files(L) if L else ()), *(os.path.normcase(str(p)) for p in named)}
    return lambda f: is_key_file(f.name) and os.path.normcase(str(f.resolve())) not in own or holds_a_key(f)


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
            file, facts = backups.save_archive(L.dir, str(L.data.get("title") or L.dir.name), archive_leaves(L),
                                               outside_files(L))
    except backups.Problem as e:
        raise refusal(str(e))
    except OSError:
        raise refusal("The archive could not be written. The disk may be full or read only.")
    print(f"archive saved: {posix(file)}")
    print(f"{facts['files']} files, {facts['bytes'] / 1e6:.1f} MB")
    for x in facts["left_out"]:
        print(f"notice: not in it: {x['path']} ({x['why']})")


OPENED, requests_elsewhere = requests_store.ELSEWHERE, requests_store.elsewhere


def settle_opened(L: Ledger, name: str, came_from: str) -> None:
    """What an opened world may not take over from the one that was archived. Its conversations keep their text, and the
    next turn starts a new Claude session (the old ones are not in the archive). No film uploads what is added to it. A paid request that was sent and never
    fetched stays the world's that sent it, unless this is that world again, under its own name."""
    on = [f for f in L.data["films"] if f.pop(arrivals.FIELD, None) is not None]
    if on:
        with ledger_lock(L.dir):
            L.save(f"opened from an archive: review on arrival off for {', '.join(f['id'] for f in on)}")
    for f in sorted((L.dir / "discussions").glob("*.jsonl")):
        text = f.read_bytes()
        with open(f, "ab") as fh:
            fh.write((b"" if not text or text.endswith(b"\n") else b"\n")
                     + (json.dumps({"type": "opened", "at": now(), "from": came_from}, ensure_ascii=False) + "\n").encode("utf-8"))
    for f in L.dir.glob("jobs/*/*_uploads.json"):  # the addresses of files uploaded there: the next run uploads its own, free
        f.unlink()
    requests_store.leave_behind(L.dir, name, came_from)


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
    folder; --models says instead what each model would make of the job. The ledger is only read."""
    L = Ledger(a.project).load()
    kind_type, job, sc = resolve_scope(L.data, a.jid)
    if kind_type != "job":
        raise UserError(f"{a.jid} is a {kind_type}, not a take")
    try:
        targets = load_targets()
        if a.models:
            print("\n".join(targets.fits_lines(targets.fits(L, sc, job))))
            return 0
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
        checked = [] if a.write else [*job_gaps(L, sc, job)["lines"],
                                      *targets.prompt_notices(targets.prompt_check(L, job, package))]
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
        yield f"library {x.get('id')}", shelf.flat(x)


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
                yield f"version {t.get('n')} of {jb['id']}", t
        for x in cuts.named(data, sc):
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
    for x in rejected_words(L, film):
        print(f"notice: {x}")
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
    unpriced, unread = spent["unpriced"], money_.unread(off_ledger(L))
    out = [f"# {data.get('title')}" + (f" - {film.get('title')}" if film else "") + " - production board", "",
           f"Project `{data.get('project')}`, ledger updated {data.get('updated')}. "
           f"Generated by `fp board` from {LEDGER}; edit the ledger, not this file.", "",
           format_line(data), "",
           f"Spend to date {money(spent['total'])} = {spend_parts(spent)}"
           + (f" ({unpriced} version(s) unpriced)" if unpriced else "")
           + (f"; not known, because it cannot be read: {', '.join(unread)}" if unread else "") + ".", "",
           project_line(data), "",
           *[x for f in ([film] if film else films_in_order(data)) for x in (film_line(L, f), "")],
           "## Scenes", ""]
    scenes = film_scenes(data, film) if film else scenes_in_order(data)
    out += md_table(["id", "name", "order", "step", "status", "track", *KINDS["scene"], "shots", "takes"],
                    [[sc["id"], sc.get("name"), sc.get("order"), scene_step(L, sc), sc.get("status"), track(sc),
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
        out += md_table(["id", "range", "beat", "size / angle / move", "location", "cast", "props", "board", "paint"],
                        [[sh["id"],
                          f"{sh['range_s'][0]}-{sh['range_s'][1]} s" if sh.get("range_s") else "",
                          sh.get("beat") or (f"beats {said}" if (said := rows_.shown(sc, sh.get("beats"))) else None),
                          " / ".join(str(sh.get(k) or (sh.get("height") if k == "angle" else None) or "-")
                                     for k in ("size", "angle", "move")),
                          guises.place_of(sc, sh), ", ".join(sh.get("cast") or []), ", ".join(guises.props_of(sh)),
                          vcell(slot("shot", sh, "board")), vcell(slot("shot", sh, "paint"))]
                         for sh in sc["shots"]]) if sc["shots"] else ["(no shots)"]
        out += ["", "### Takes", ""]
        rows = []
        for jb in sc["jobs"]:
            usd = money_.paid(jb["takes"])[0]
            verdicts = ", ".join(f"{t['n']} {cut.verdict(L.data, sc, jb, t)}" for t in jb["takes"]) or "-"
            rows.append([jb["id"], ", ".join(jb.get("shots", [])), jb.get("route"),
                         f"{num(jb.get('duration_s') or 0)} s", vcell(slot("job", jb, "prompt")),
                         f"{len(jb['takes'])} / {money(usd)} / {verdicts}",
                         "direct" if track(sc) == "direct" else clip_cell(sc, jb),
                         job_grade(jb), jb.get("target"),
                         len(jb.get("refs") or [])])
        out += md_table(["id", "shots", "route", "duration", "prompt", "versions: n / usd / verdict", "clip", "grade",
                         "target", "refs"], rows) if rows else ["(no takes)"]
    out += ["", "## Library", ""]
    out += md_table(["id", "kind", "path", "tags", "about", "cast", "locations", "props", "scenes"],
                    [[x["id"], x.get("kind"), shelf.path(x), ", ".join(x.get("tags") or []), x.get("about"),
                      ", ".join(links(x, "cast")), ", ".join(links(x, "locations")), ", ".join(links(x, "props")),
                      ", ".join(links(x, "scenes"))] for x in library_of(data)]) \
        if library_of(data) else ["(no library entries)"]
    learned = data.get("learnings") or []
    out += ["", "## Learnings", ""]
    out += md_table(["id", "state", "by", "text", "source", "platform", "note"],
                    [[x["id"], x.get("state"), x.get("by"), x.get("text"), x.get("source"), x.get("platform"),
                      x.get("note")] for x in learned]) if learned else ["(no learnings)"]
    out += ["", "## Costs", ""]
    out += md_table(["date", "usd", "what", "route", "take"],
                    [[c.get("date"), money(c.get("usd")), c.get("what"), c.get("route"), c.get("job")]
                     for c in data["costs"]]) if data["costs"] else ["(no extra costs; what the versions cost is in the takes tables)"]
    out += ["", "## Log (last 15)", ""] + [f"- {e.get('date')} {desk_event(str(e.get('event')))}" for e in data["log"][-15:]]
    out += ["", "## Next", "", next_step(L, film), ""]
    dest = L.dir / ("production.md" if film is None else f"production_{film['id']}.md")
    files_.swap_in(dest, files_.as_text("\n".join(out)))
    print(f"wrote {posix(dest)}")


def cmd_handoff(a):
    L = Ledger(a.project).load()
    data = L.data
    stamp = datetime.now().astimezone()
    dest = L.dir / f"HANDOFF_{stamp:%Y-%m-%d}.md"
    film = find_film(data, a.film) if a.film else None
    opened = [f"- {sc['id']} version {n} of {jid} -> {cmd}" for sc in (film_scenes(data, film) if film else scenes_in_order(data))
              for _rung, what, cmd in open_items(L, sc) for jid, n in [what.split(" take ")]]
    section = [f"## {stamp:%H:%M}", ""] + ([f"Film {film['id']} \"{film.get('title')}\"", ""] if film else [])
    if a.note:
        section += [a.note, ""]
    section += ["### Status", "", "```text", *status_lines(L, with_next=False, film=film), "```", "",
                "### Versions to pick", "", *(opened or ["- none"]), "",
                "### Last 20 log lines", "", *[f"- {e.get('date')} {desk_event(str(e.get('event')))}" for e in data["log"][-20:]], "",
                "### Next", "", next_step(L, film), ""]
    if dest.exists():
        with open(dest, "a", encoding="utf-8") as fh:
            fh.write("\n" + "\n".join(section))
        print(f"appended a {stamp:%H:%M} section to {posix(dest)}")
    else:
        files_.swap_in(dest, files_.as_text(f"# Handoff {stamp:%Y-%m-%d} - {data.get('title')}\n\n" + "\n".join(section)))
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


def count_or_none(text: str):
    return int(text) if text else ""


def asked_flag(s) -> None:
    s.add_argument("--asked", action="store_true", help="the director asked for this change in words: what they set by hand may be changed")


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
    s.add_argument("--model", action="append", metavar="STEP=MODEL",
                   help=f"who answers a conversation about a step first ({TURN_MODELS}); \"STEP=\" clears")
    s.add_argument("--bin-days", type=int, help=f"how long what was removed or edited over is kept, 1 to {BIN_MOST} "
                                                f"days, 0 for good (default {BIN_DAYS}); the director's")
    s.add_argument("--campaign-file", help="the campaign file outside the world, its whole path; \"\" clears; the director's")
    s.add_argument("--json", action="store_true")

    s = sub("bible", cmd_bible)
    s.add_argument("op", choices=["set"])
    s.add_argument("key", choices=list(BIBLE_KEYS))
    s.add_argument("value")

    s = sub("cast", cmd_cast)
    s.add_argument("op", choices=["add", "set", "rename", "mentions", "settle", "copy", "fill", "remove", "list", "state"])
    s.add_argument("name", nargs="?")
    s.add_argument("value", nargs="?", help=f"state: {' | '.join(ASSET_STATES)}; fill: the sheet's file; rename: the new name; "
                   "settle: the mark of one of its mentions")
    for flag in ("--sheet", "--voice", "--height", "--colour", "--lora", "--about", "--voice-id", "--voice-name",
                 "--evidence", "--note"):
        s.add_argument(flag)
    asked_flag(s)
    real_flags(s)

    s = sub("location", cmd_location)
    s.add_argument("op", choices=["add", "set", "rename", "mentions", "settle", "copy", "fill", "remove", "list", "state"])
    s.add_argument("name", nargs="?")
    s.add_argument("value", nargs="?", help=f"state: {' | '.join(ASSET_STATES)}; fill: the plate's file; rename: the new name; "
                   "settle: the mark of one of its mentions")
    s.add_argument("--plate")
    s.add_argument("--about")
    asked_flag(s)
    real_flags(s)
    s.add_argument("--evidence", help="state tested: what was run (a version as jid/n, or words)")
    s.add_argument("--note")

    s = sub("prop", cmd_prop)
    s.add_argument("op", choices=["add", "set", "rename", "mentions", "settle", "copy", "fill", "remove", "list", "state"])
    s.add_argument("name", nargs="?")
    s.add_argument("value", nargs="?", help=f"state: {' | '.join(ASSET_STATES)}; fill: the picture's file; rename: the new name; "
                   "settle: the mark of one of its mentions")
    for flag in ("--picture", "--about", "--evidence", "--note"):
        s.add_argument(flag)
    asked_flag(s)
    real_flags(s)

    s = sub("names", cmd_names)
    s.add_argument("--convert", action="store_true", help="hold them by id from now on (once, for a world from before that)")

    s = sub("session", lambda a: sessions.command(sys.modules[__name__], a))
    s.add_argument("op", choices=["add", "list", "candidates", "settle", "campaign", "propose", "strike", "write", "remove", "mend"])
    s.add_argument("nid", nargs="?", help="the session notes, nNNN")
    s.add_argument("path", nargs="?", help=f"candidates: -, the drafted films and scenes come with the command, in the form {sessions.FORM}")
    s.add_argument("--title")
    s.add_argument("--file", help="add: the notes, a text file")
    s.add_argument("--accept", help="settle: the candidates to make films and scenes of, c01,c02 (the director's)")
    s.add_argument("--strike", help="settle: the candidates to leave out (the director's)")
    s.add_argument("--added", help="settle: of those made, the ones that keep what the writer added, as a note (the director's)")
    s.add_argument("--how", choices=["back", "leave"], help="mend: after a write of the campaign file that was cut short, put the "
                   "text from before back or leave the file as it is (the director's)")
    s.add_argument("--seen", help="strike, write: the mark of the change that was shown (the director's)")
    s.add_argument("--json", action="store_true")

    s = sub("film", cmd_film)
    s.add_argument("op", choices=["add", "set", "fork", "remove", "list"])
    s.add_argument("fid", nargs="?", help="set, fork, remove: the film id fNN")
    s.add_argument("--title")
    s.add_argument("--about")
    s.add_argument("--aspect", help="its frame size, width:height; a new film starts with the world's, as with the next four")
    s.add_argument("--fps", help="its frames per second, a whole number")
    s.add_argument("--length", help="the film's target length in seconds; \"\" clears")
    s.add_argument("--bpm", help="the tempo of its song, in beats per minute; \"\" clears; the length of a bar follows")
    s.add_argument("--meter", help="the metre of its song, such as 3/4")
    s.add_argument("--budget", help="the film's budget in dollars (the director's; it warns, a take's cap refuses); \"\" clears")
    s.add_argument("--song", help="set: the film's finished song, a sound file; it plays under every scene that has no song "
                                  "of its own; \"\" takes it off")
    s.add_argument("--song-gain", type=float, metavar="DB", help="set: how loud the film's song plays, in dB: 0 as the file is, minus is quieter")
    s.add_argument("--order", type=int)
    s.add_argument("--review-arrivals", choices=["on", "off"], help="set: each version and picture the director adds from now "
                   "on is uploaded to Google for Gemini's facts (the director's alone)")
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

    s = sub("style", cmd_style)
    s.add_argument("op", choices=["add", "set", "use", "remove", "list"])
    s.add_argument("target", nargs="?", help="set, use, remove: the style id STNNN; use none: no style there; use same (a film, a "
                                               "picture): no choice of its own")
    s.add_argument("--title")
    s.add_argument("--note", help="where it comes from: a show, a picture, an idea")
    s.add_argument("--words", help="the style in words: what an eye sees, not a name")
    s.add_argument("--file", help="the words, from a text file")
    s.add_argument("--refs", help="its example pictures: library ids, comma separated; \"\" clears")
    s.add_argument("--film", help="use: for this film; list: the one in use there")
    s.add_argument("--for", dest="picture", help="use: for this wanted picture, rNNN")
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
    s.add_argument("--recipe", help="add: a recipe by its name in ComfyUI's recipe folder")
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
    s.add_argument("op", choices=["add", "set", "copy", "remove", "list", "track", "cut"])
    s.add_argument("sid", nargs="?")
    s.add_argument("value_", metavar="value", nargs="?", help=f"track: {' | '.join(TRACKS)} | cut: {' | '.join(cut.STEPS)}, on the cut alone")
    s.add_argument("--shot", help="cut: the shot to move, leave out, trim or put back")
    s.add_argument("--piece", help="cut: which piece of the shot, when the cut has it twice (pcN)")
    s.add_argument("--take", help="cut take: the version the piece plays, JOB/N")
    s.add_argument("--from", dest="from_", type=finite, help="cut trim: where it starts in its version's file, in seconds")
    s.add_argument("--to", type=finite, help="cut trim: where it ends in its version's file")
    s.add_argument("--lead", type=finite, help="cut trim: its own sound is heard this long before its picture (minus: it starts later)")
    s.add_argument("--tail", type=finite, help="cut trim: its own sound goes on this long after its picture (minus: it ends sooner)")
    s.add_argument("--name")
    s.add_argument("--purpose")
    s.add_argument("--value", help="what turns in the scene: how it opens -> how it closes")
    s.add_argument("--driver", help="who wants what in it")
    s.add_argument("--tone")
    s.add_argument("--blocking", help="who stands where, and which way they look")
    s.add_argument("--location", help="set: the place it happens in, for each of its shots that has none of its own; \"\" clears")
    asked_flag(s)
    s.add_argument("--order", type=int)
    s.add_argument("--track", choices=TRACKS)
    s.add_argument("--motion", choices=MOTIONS)
    s.add_argument("--motion-note")
    s.add_argument("--film", help="add: the film the scene is in (default: the only film); set: move it")

    s = sub("cut", cmd_cut)
    s.add_argument("op", choices=["list", "new", "use", "set", "remove"])
    s.add_argument("cut", nargs="?", help="use, set, remove: the cut, cutN")
    s.add_argument("--name", help="new, set: what it is called; empty: by its number")
    s.add_argument("--note", help="new, set")
    s.add_argument("--film")

    s = sub("ref", cmd_ref)
    s.add_argument("op", choices=["add", "set", "remove", "list", "state", "want", "fill", "another", "same-look", "check", "prepare"])
    s.add_argument("target", nargs="?", help="add: the file | set, remove, state, fill, another, same-look, check, prepare: the library id rNNN")
    s.add_argument("--fields", help="a Krea 2 prompt as its nine fields, JSON {name: words}; those not named stay: "
                                    + ", ".join(krea_prompt.FIELDS))
    s.add_argument("--fields-of", metavar="MARK", help="with --fields: the mark of the prompt they were split from; "
                                                       "refused when it is another one now")
    s.add_argument("value", nargs="?", help=f"state: {' | '.join(ASSET_STATES)} | fill: the file")
    for flag in ("--name", "--tags", "--about", "--cast", "--location", "--prop", "--scene", "--surface", "--prompt", "--prompt-file",
                 "--evidence", "--note"):
        s.add_argument(flag)
    s.add_argument("--guise", metavar="KIND:NAME/gNN", help="which look of somebody or a place in it the picture shows; without /gNN the first")
    s.add_argument("--kind", choices=list(REF_KINDS), help="want: the kind of file wanted")
    s.add_argument("--route", help="how it is or will be made: " + " | ".join(LIB_ROUTES) + "; \"\" clears")
    s.add_argument("--uses", help="how many generations it took; \"\" clears")
    for k in ("size", "aspect"):
        s.add_argument(f"--{k}", help=f"the {k} of a picture that a paid model makes; \"\" clears")
    real_flags(s)
    s.add_argument("--tag", help="list: only entries with this tag")

    s = sub("guise", cmd_guise)
    guise.flags(sys.modules[__name__], s)

    s = sub("picture", lambda a: pictures.command(sys.modules[__name__], a))
    s.add_argument("op", choices=pictures.OPS)
    s.add_argument("target", help="want, add: cast:NAME | location:NAME; make: the wanted entry rNNN; new: cast:NAME | library:rNNN; "
                                  "keep, remove, restore: the library entry rNNN")
    s.add_argument("value", nargs="?", help="keep, remove, restore: the number of the version")
    s.add_argument("--about", help="add: what the picture shows of them; without it their sheet or plate")
    s.add_argument("--change", help="new: what is different in the new picture")
    s.add_argument("--seen", help="new: the picture it starts from, as it was shown; refused when it is another one now")
    s.add_argument("--route", help="want, add, make, new: how it is made: " + " | ".join(LIB_ROUTES))

    s = sub("learn", cmd_learn)
    s.add_argument("op", choices=["add", "set", "list"])
    s.add_argument("target", nargs="?", help="set: the learning id LNNN")
    s.add_argument("--text")
    s.add_argument("--source")
    s.add_argument("--by", choices=["director", *assistants.ASSISTANTS], default="claude")
    s.add_argument("--platform", action="store_true", help="also file it in the platform's inbox")
    s.add_argument("--state", choices=["kept", "dropped"])
    s.add_argument("--note")

    s = sub("package", cmd_package, "jid").add_mutually_exclusive_group()
    s.add_argument("--write", action="store_true")
    s.add_argument("--models", action="store_true")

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
    s.add_argument("--brief", choices=("arc", "describe", "style", "layout", "shots"), help="add: what Gemini was asked for, when it was not facts")
    s.add_argument("--flags", help="add: the facts the review lists (review_run.py's flags file), filed as flags")
    s.add_argument("--json", action="store_true")

    s = sub("plan", cmd_plan, "sid")
    s.add_argument("op", choices=["add", "print"], help="print: the plan in use (or a version, vN) as text, as the shots are now")
    s.add_argument("path", nargs="?")
    s.add_argument("--to", metavar="FILE", help="print: write it there")
    s.add_argument("--note")
    s.add_argument("--looked-up", metavar="FILE", help="what was looked up online for it; the desk adds this by itself")

    s = sub("from-clip", cmd_from_clip)
    s.add_argument("fid", metavar="film")
    s.add_argument("file", help="JSON: {clip, cast, places, scenes: [{name, purpose, place, shots: [{from, to, action, beat, size, move, cast}]}]}")

    s = sub("shots", cmd_shots, "sid")
    s.add_argument("op", choices=["import"])
    s.add_argument("shotlist")
    s.add_argument("--boards-dir")

    s = sub("brief", cmd_brief)
    s.add_argument("item", help="a scene, shot or take id, or cast:<name>, location:<name>")
    s.add_argument("--json", action="store_true")

    s = sub("still-right", cmd_still_right)
    s.add_argument("item", help="script, film:<fid> (its script), rung:<sid>/<kind>, job:<jid> (its prompt), "
                                "shot:<id>, cast:<name>, location:<name> (their pictures)")

    s = sub("made", cmd_made)
    s.add_argument("item", help="scene:<sid>, shot:<id>, job:<jid>, cast:<name>, location:<name>")
    s.add_argument("keys", nargs="?", help="the properties, comma-separated")
    s.add_argument("by", nargs="?", choices=[model.HAND, model.AI])
    s.add_argument("--json", action="store_true")
    asked_flag(s)

    s = sub("shot", cmd_shot, "sid")
    s.add_argument("op", choices=["add", "set", "copy", "remove", "picture-remove", "picture-want"])
    s.add_argument("shot_id")
    s.add_argument("--prompt", help="picture-want: what its picture is made from (default: the shot's own words); nothing is made by it")
    s.add_argument("--range", nargs=2, type=finite, metavar=("A", "B"), help="required on add")
    s.add_argument("--name", help="what it is called on the page, in a few words")
    s.add_argument("--after", help="add: after this shot; the ones behind it move along")
    s.add_argument("--length", type=finite, help="its seconds (with --after, or set: the shots behind it move along)")
    s.add_argument("--step", choices=["earlier", "later"], help="set: change places with the shot before or after it")
    for flag in ("--beat", "--beats", "--size", "--angle", "--height", "--move", "--location", "--cast", "--props", "--action",
                 "--intent", "--cut-out"):
        s.add_argument(flag)
    s.add_argument("--why", help="why this shot: what it is for in the scene")
    s.add_argument("--staging", help="where the camera stands")
    s.add_argument("--want", help="its acting: what they are after in this moment")
    s.add_argument("--turn", help="its acting: what changes, at which instant, and what shows it")
    s.add_argument("--reaction", help="its acting: who takes it in, and what their face does")
    s.add_argument("--pause", help="its acting: a stillness on purpose, where it falls and how many seconds, like \"1.5 s after the door shuts\"")
    asked_flag(s)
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
    s.add_argument("--rows", metavar="IDS", help="add, beats: whose each beat of the text is, by the ids of the list in use, - for a new one (b01,-,b02); "
                                                 "without it the beats that match keep theirs")
    s.add_argument("--from-below", action="store_true", help="add, script or beats: it was written from the scenes or the shots that are there, which "
                                                             "agree with it as they are")
    s.add_argument("--looked-up", metavar="FILE", help="add, amend: what was looked up online for it; the desk adds this by itself")
    s.add_argument("--expect", help="remove: the versions that go, v1,v2; refused when they are not exactly these")
    s.add_argument("--note")
    s.add_argument("--parent")
    s.add_argument("--film", **film_flag_)

    s = sub("review", cmd_review, "scope", "kind", "v")
    s.add_argument("act", choices=["keep", "unkeep", "use", "unuse"], help="keep: the director likes this version (optional) | "
                   "use: make it the version in use, to go back to an earlier one | unuse: a take's prompt, cleared until another is written")
    s.add_argument("--note")
    s.add_argument("--t", type=seconds)
    s.add_argument("--film", **film_flag_)

    s = sub("note", cmd_note, "scope")
    s.add_argument("target", nargs="*", help="<kind> <vN> | take <N> (omit for a note on the scope itself) | of a shot: change <nN> | remove <nN> | list")
    s.add_argument("--text")
    s.add_argument("--t", type=seconds, help="of a shot's note: seconds into the shot")
    s.add_argument("--for", dest="about", choices=list(kinds.NOTE_FOR), help="a shot's note: what it is to change")
    s.add_argument("--on", help="a shot's note: the blockout version it was written over")
    state = s.add_mutually_exclusive_group()
    state.add_argument("--done", action="store_const", const=True)
    state.add_argument("--open", dest="done", action="store_const", const=False)
    s.add_argument("--by", choices=["director", *assistants.ASSISTANTS], default="director")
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
    s.add_argument("op", choices=["add", "set", "cut", "copy", "remove", "list"])
    s.add_argument("lid", nargs="?", help="set, copy, remove: the line id lNN | cut: the line that gets the recording; without it a new line")
    s.add_argument("--who", help="a cast name or narrator")
    s.add_argument("--text")
    s.add_argument("--voice-id", help="this line's voice, over the speaker's; \"\" clears")
    s.add_argument("--at", dest="at_s", help="seconds on the scene's clock; \"\" clears")
    s.add_argument("--note")
    s.add_argument("--pos", type=int)
    s.add_argument("--from", dest="source", help="cut: the recording, a library sound rNNN or a sound file")
    s.add_argument("--in", dest="in_s", type=finite, help="cut: where the line starts in the recording, in seconds")
    s.add_argument("--out", dest="out_s", type=finite, help="cut: where it ends")
    s.add_argument("--clip", help="set: the line's own recording, a library sound rNNN or a sound file; \"\" takes it off")
    keep = s.add_mutually_exclusive_group()
    keep.add_argument("--keep-audio", action="store_true", help="remove: the sounds made from the line stay placed")
    keep.add_argument("--with-audio", action="store_true", help="remove: they leave the timeline too")
    s.add_argument("--json", action="store_true")

    s = sub("job", cmd_job, "sid")
    s.add_argument("op", choices=["add", "set", "copy", "remove", "ref", "grade", "segment", "rehearse", "archive", "unarchive", "track"])
    s.add_argument("jid")
    s.add_argument("rest", nargs="*", help="ref: add <rNNN> | remove <rNNN> | clear; grade: draft | final; "
                                           "segment: add | set <k> | remove <k> | clear")
    s.add_argument("--name", help="what the take is called on the page, in a few words")
    s.add_argument("--shots", help="optional on a draft")
    s.add_argument("--pictures", metavar="JSON", help="add: which cast sheets and plates of its shots a new take starts with, "
                                                      "[{\"cast\": NAME}, {\"location\": NAME}] (default: all)")
    s.add_argument("--route", help="the provider route (default from the target: " + " | ".join([*(m.route for m in paid.PAID.values()), "h3-local"]) + ")")
    s.add_argument("--quality", help="a paid take's: " + "; ".join(f"{m.name}'s {', '.join(m.qualities)} (default: {m.quality})" for m in paid.PAID.values()))
    s.add_argument("--aspect", metavar="W:H", help="a paid take's picture shape")
    s.add_argument("--sound", choices=["on", "off"], help="a paid take's: whether the model makes sound too (default: on)")
    s.add_argument("--duration", type=finite)
    s.add_argument("--target", choices=JOB_TARGETS, help="the model, or own: its versions are the director's own video files")
    s.add_argument("--grade", choices=GRADES, help="add: draft (default) or final, what its versions are meant for")
    s.add_argument("--video")
    s.add_argument("--clip", help="the blockout slice (slice_jobs.py) this take sends as its guide video")
    s.add_argument("--blockout", help="the blockout version the clip was cut from (inferred from jobs.json)")
    s.add_argument("--track", choices=kinds.TRACKS, help="track: what FILE is of the clip")
    s.add_argument("--of", help="track: the clip in the library, rNNN")
    s.add_argument("--start", type=finite, help="track: where its stretch begins in that clip, in seconds; --duration is how long it is")
    s.add_argument("--who", help="track: whose the motion is, by name")
    s.add_argument("--images", type=int)
    s.add_argument("--audio", type=int)
    s.add_argument("--h3-mode", choices=(*H3_MODES, ""))
    s.add_argument("--h3-size", metavar="WxH")
    s.add_argument("--h3-final", choices=["on", "off"])
    s.add_argument("--continuity", choices=MOTIONS)
    s.add_argument("--context-from", metavar="JID/N")
    s.add_argument("--frames-per-segment", type=int, help="chain: frames per segment (default 209)")
    s.add_argument("--steps", type=count_or_none, help="H3: sampler steps (\"\": the usual, 10, final and chain 20)")
    s.add_argument("--h3-seed", metavar="N", help="H3: the seed of every version (\"\": another each time)")
    s.add_argument("--h3-loras", metavar="JSON", help="H3: LoRAs in order, [{\"lora\": FILE under models/loras, \"strength\": 1}] ([]: none)")
    s.add_argument("--panel", help="segment add|set: the library entry rNNN the segment starts from")
    s.add_argument("--seed", type=int, help="segment add|set|again: the segment's seed")
    s.add_argument("--from", dest="from_version", type=int, metavar="N", help="segment again: the version whose other parts are kept (default: the newest that can be)")
    s.add_argument("--role", help="ref add: the role; ref set, remove: which entry. " + "|".join(REF_ROLES))
    s.add_argument("--at", help="ref add|set, role anchor: seconds into the take; ref set: \"\" clears")
    s.add_argument("--pos", type=int, help="ref add|set: 1-based position in the take's refs")
    asked_flag(s)
    s.add_argument("--new-role", help="ref set: the entry's new role, " + "|".join(REF_ROLES))
    s.add_argument("--by", help="ref set: the library entry (rNNN) that is sent in its place")

    s = sub("take", cmd_take, "jid")
    s.add_argument("--name", help="with <N> name: what the version is called on the page")
    s.add_argument("args", nargs="+", help="add <path> | <N> approve|reject|draft | <N> name | <N> price | <N> remove")
    s.add_argument("--usd", type=finite)
    s.add_argument("--request-id")
    s.add_argument("--asked", type=int, metavar="N", help="add: --request-id is that of version N, which got no answer")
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


READS = ("brief", "status", "verify", "next", "affected", "sends", "ready", "symptoms", "background", "history",
         "archive")  # commands that only read the ledger (archive writes outside the project folder)
LIST_OPS = ("cast", "location", "prop", "scene", "ref", "learn", "flag", "report", "audio", "line", "film", "cut", "lock", "look", "style",
            "session", "continuity", "guise")  # `list`
# is a read


def is_read(a) -> bool:
    """A command that reads the ledger and writes nothing in the project folder. board and handoff write their
    files; package --write writes the job's package; both stay under the lock with every other write."""
    return (a.cmd in READS or (a.cmd == "package" and not a.write) or (a.cmd == "art" and a.op == "show") or (a.cmd == "plan" and a.op == "print" and a.to is None)
            or (a.cmd == "made" and a.keys is None) or (a.cmd in LIST_OPS and getattr(a, "op", None) == "list") or (a.cmd == "ref" and a.op == "check")
            or (a.cmd in OWNED and a.op == "mentions") or (a.cmd == "names" and not a.convert))


def panel_refusal(a) -> str | None:
    """What a Claude turn inside the desk may not do (the director's acts): pick or reject a take, keep a version or go
    back to one, change a job's grade (what its takes are meant for), keep or drop a learning, mark a flag addressed or
    ignored. None: allowed. Reads and field edits are always allowed; a turn may add a flag, set it to task or open, and
    propose."""
    if PANEL_MARK not in os.environ:
        return None
    if a.cmd == "scene" and a.op == "cut" and a.value_ == "take" or a.cmd == "cut" and a.op in ("use", "remove"):
        return "choosing what plays in the film"
    if a.cmd == "review":
        return (f"going back to a version ({a.scope} {a.kind} {a.v})" if a.act == "use" else
                f"marking a version kept or not ({a.scope} {a.kind} {a.v})")
    if a.cmd == "art" and a.op == "remove":
        return f"removing versions ({a.scope} {a.kind} {a.path})"
    if a.cmd == "art" and a.op == "amend" and stored_verdict(a) in KEEP_MARKS:
        return f"writing over a version they kept ({a.scope} {a.kind} {a.path})"
    if a.cmd == "art" and a.op == "retire" and stored_verdict(a) in KEEP_MARKS:
        return f"taking a version they kept out of use ({a.scope} {a.kind} {a.path})"
    if a.cmd == "take":
        args = list(a.args)
        if len(args) >= 2 and args[1] in ("approve", "reject", "draft"):
            return f"recording a verdict (version {args[0]} of take {a.jid}: {args[1]})"
        if len(args) >= 2 and args[1] == "remove":
            return f"removing version {args[0]} of take {a.jid}"
        if a.verdict in ("approved", "rejected"):
            return f"recording a verdict (a version registered as {a.verdict})"
    if a.cmd == "adopt" and a.verdict in ("approved", "rejected"):
        return f"marking a version ({a.kind} adopted as {a.verdict})"
    if a.cmd == "job" and ((a.op == "grade" and a.rest == ["final"]) or (a.op == "add" and a.grade == "final")):
        return f"making take {a.jid} final"
    if a.cmd == "job" and a.op == "grade" and a.rest == ["draft"] and stored_job_grade(a) == "final":
        return f"making final take {a.jid} a draft"
    if a.cmd == "job" and a.op in ("archive", "unarchive"):
        return f"archiving take {a.jid}" if a.op == "archive" else f"taking take {a.jid} out of the archive"
    if a.cmd == "revert":  # it can put back a verdict, a lock or a grade as easily as a title
        return f"undoing change {a.n}"
    if a.cmd == "job" and a.op == "track":
        return f"having take {a.jid} follow a clip"
    if a.cmd == "from-clip":
        return f"making the scenes of film {a.fid} from a video"
    if a.cmd == "still-right":
        return f"saying that {a.item} is still right as it is"
    if a.cmd == "archive":
        return "saving an archive of the world"
    if a.cmd == "open-archive":
        return "opening an archive as a world"
    if a.cmd == "film" and a.budget is not None:
        return "setting a film's budget"
    if a.cmd == "project" and a.model is not None:  # a Gemini default sends the world's text to Google
        return "choosing who answers a step"
    if a.cmd == "project" and a.bin_days is not None:
        return "setting how long removed things are kept"
    if a.cmd == "project" and a.campaign_file is not None:
        return "setting the campaign file"
    if a.cmd == "session" and a.op in sessions.DIRECTORS:
        return sessions.DIRECTORS[a.op]
    if a.cmd == "film" and a.review_arrivals is not None:
        return "turning a film's review on arrival on or off"
    if a.cmd == "continuity" and any(getattr(a, f"{f}_why") is not None for f in (*continuity.KEYS, *continuity.FIELDS)):
        return "ruling that a change between scenes is meant"
    if a.cmd == "film" and a.op == "fork":  # the parent's verdicts go along
        return f"making a variant of film {a.fid}"
    if a.cmd == "film" and a.op == "remove" and stored_film_held(a):  # it goes with its scenes and their verdicts
        return f"removing film {a.fid} with all it holds"
    if a.cmd in ("scene", "job") and a.op == "copy":  # the verdicts on its texts go along
        return f"copying {KIND_SAID.get(a.cmd, a.cmd)} {a.sid if a.cmd == 'scene' else a.jid}"
    if a.cmd in ("scene", "shot", "job") and a.op == "remove" and (held := stored_held(a)):
        return f"removing {held}"
    if a.cmd == "gate":  # every gate write is the director's (2026-12-21); a gate is read through status
        return f"recording gate {a.name} as {a.state}"
    if a.cmd == "picture" and a.op in pictures.DIRECTORS:
        return f"choosing between the pictures made for library {a.target}"
    if a.cmd == "learn" and a.op == "set" and a.state is not None:
        return f"marking learning {a.target} {a.state}"
    if a.cmd == "flag" and a.op == "set" and a.state in ("addressed", "ignored"):
        return f"marking flag {a.target} {a.state}"
    if a.cmd == "report" and a.op == "add" and a.flags:  # it closes the flags of the item's earlier reviews
        return "filing a review's facts as flags"
    if a.cmd in (*OWNED, "ref", "lock") and getattr(a, "op", None) == "state":
        name = a.name if a.cmd in OWNED else a.target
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


def stored_film_held(a) -> bool:
    """Whether the film a command names holds anything (False when it cannot be read: the command itself then says why)."""
    try:
        data = Ledger(a.project).load().data
        film = find_film(data, a.fid)
        on_it = [x for k in ("flags", "reports") for x in data.get(k) or []
                 if (item_path(data, x.get("item")) or [None, None])[:2] == ["films", film["id"]]]
        return (bool(film_scenes(data, film) or on_it or film.get("background") or film.get("budget_usd") or film_format.song_file(film))
                or any(slot("film", film, k)["versions"] for k in FILM_KINDS))
    except (UserError, LedgerError, OSError):
        return False


def stored_held(a) -> str | None:
    """The scene, shot or job a command names with what it holds that is not only settings, in words; None when it holds nothing
    (or cannot be read: the command itself then says why)."""
    try:
        data = Ledger(a.project).load().data
        sc = find_scene(data, a.sid)
        at = ["scenes", sc["id"]] + ([] if a.cmd == "scene" else [f"{a.cmd}s", a.shot_id if a.cmd == "shot" else a.jid])
        x = sc if a.cmd == "scene" else next((y for y in sc[at[2]] if y["id"] == at[3]), {"id": at[3]})
        held = [kind for key, sl in slots_of(data) if key.split("/")[0] == x["id"] and sl.get("versions") for kind in [key.split("/")[-1]]]
        if a.cmd == "scene":
            held += [f"{len(sc[k])} {'takes' if k == 'jobs' else k}" for k in ("shots", "jobs") if sc[k]] + [k for k in ("audio", "lines", "continuity") if sc.get(k)]
        held += [f"{len(x['takes'])} versions"] if x.get("takes") else []
        held += [f["id"] for f in data.get("flags") or [] if (item_path(data, f.get("item")) or [])[:len(at)] == at and not f.get("report")]
        return f"{KIND_SAID.get(a.cmd, a.cmd)} {x['id']}, which holds {', '.join(dict.fromkeys(held))}" if held else None
    except (UserError, LedgerError, OSError):
        return None


def stored_state(a) -> str | None:
    """The state the ledger holds now for the cast member, place, library entry or lock a command names (None when it
    cannot be read: the command itself then says why)."""
    try:
        data = Ledger(a.project).load().data
        if a.cmd in OWNED:
            entry = (data["bible"].get(OWNED[a.cmd][0]) or {}).get(a.name)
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
