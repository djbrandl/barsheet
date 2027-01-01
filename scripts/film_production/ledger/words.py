"""The words, limits and rules every part of the ledger tool shares: what reads as a key, the refusals, the lists of kinds."""
from __future__ import annotations

import argparse
import fnmatch
import math
import os
import re
from pathlib import Path

from film_production.core import assistants, base, files as files_, idents, kinds, paid, settings, stills

ROOT = Path(__file__).resolve().parents[3]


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
REF_ROLES = ("character", "location", "look", "prop", "framing", "first", "last", "anchor", "panel", "guide", "voice", "music",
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
AUDIO_FADE = (0.0, 600.0)  # seconds a sound comes in, or goes out, over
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


LEDGER_BUSY, HELD, FileLock, _retry = base.LEDGER_BUSY, base.HELD, base.FileLock, base.retry


def ledger_lock(proj: Path) -> FileLock:
    """Held by every write of a ledger, from before it is read until after it is saved (the CLI in main(), the runners
    through record_take)."""
    return FileLock(Path(proj) / (LEDGER + ".lock"))


def project_dir(ref: str) -> Path:
    if os.path.isabs(ref) or "/" in ref or "\\" in ref or ref.startswith("."):
        return Path(ref).resolve()
    return ROOT / "projects" / ref


def the_tool():
    """The ledger tool as the files beside it get it (fp.py): every name of these files in one place. Asked for at a call, never
    while a file loads."""
    from film_production import fp
    return fp
