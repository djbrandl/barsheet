"""Film production ledger CLI: one JSON file is the truth for a project.

    python scripts/film_production/fp.py <command> <project> ...

Contract (schema, versioning rules, commands, exit codes):
    pipelines/film/references/ledger.md
<project> is a bare name (projects/<name>/) or a path to the project folder; the ledger is <project>/production.json.
Exit codes: 0 ok, 1 user error, 2 ledger missing or corrupt. Stdlib only; no GPU, no network, no money.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import re
import sys
import time
import unicodedata
from collections import Counter
from datetime import datetime, timezone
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
SCHEMA = "film_production/v4"
OLD_SCHEMAS = ("film_production/v1", "film_production/v2", "film_production/v3")  # migrated on load, saved as SCHEMA
LEDGER = "production.json"
# The rungs `draft` and `final` (a take exists / an approved take exists) keep their names: the desk reads them. They
# are not the job grade `draft | final` (exploration / where the gate applies).
LADDER = ("beats", "plan", "stills", "previs", "blockout", "refs", "prompt", "draft", "final", "finish")
KINDS = {"scene": ("beats", "plan", "stills", "previs", "blockout", "refs"), "shot": ("board", "paint"),
         "job": ("prompt",), "project": ("story", "script", "song")}
PROJECT = "project"  # the scope word for the project's own kinds; never a scene, shot or job id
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
# The director's six steps (2026-11-02) over the ladder's rungs; a shot board is an inspiration image, a take step 6
STEPS = {"story": "1/6 premise", "script": "1/6 premise", "song": "1/6 premise", "beats": "1/6 premise", "plan": "1/6 premise",
         "stills": "2/6 inspiration images",
         "board": "2/6 inspiration images", "previs": "3/6 pre-vis", "blockout": "3/6 pre-vis",
         "refs": "4-5/6 sheets locked", "prompt": "6/6 seedance prompt", "draft": "6/6 seedance prompt",
         "final": "6/6 seedance prompt", "take": "6/6 seedance prompt"}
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

    @property
    def cli(self) -> str:
        """The project as it should be typed in a suggested command."""
        return f'"{self.ref}"' if " " in self.ref else self.ref

    def load(self) -> "Ledger":
        if not self.path.is_file():
            raise LedgerError(f"no ledger at {posix(self.path)}; run fp init")
        try:
            data = json.loads(_retry(lambda: self.path.read_text(encoding="utf-8"), 3.0))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            raise LedgerError(f"ledger corrupt: {posix(self.path)}: {e}")
        check_shape(data, self.path)
        self.migrated = migrate(data)  # read-only commands never write; the first save writes v3 and logs this
        if self.migrated:  # the ladder changed under the stored status; re-derive it in memory too
            derive_status(data)
        self.data = data
        return self

    def save(self, *events: str) -> None:
        if os.path.normcase(str((self.dir / (LEDGER + ".lock")).resolve())) not in HELD:
            # a read runs without the lock (main: READS), so a write that reached here unlocked is a bug in fp itself
            raise UserError(f"internal: a save of {posix(self.path)} without the ledger lock; nothing written")
        stamp = now()
        self.data["updated"] = stamp
        for e in [*self.migrated, *events]:
            self.data["log"].append({"date": stamp, "event": e})
        self.migrated = []
        derive_status(self.data)
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(LEDGER + ".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        _retry(lambda: os.replace(tmp, self.path), 10.0)  # written beside, then swapped whole


def check_shape(data, path: Path) -> None:
    def bad(msg):
        raise LedgerError(f"ledger corrupt: {posix(path)}: {msg}")

    if not isinstance(data, dict) or data.get("schema") not in (SCHEMA, *OLD_SCHEMAS):
        bad(f"schema is not {SCHEMA}")
    for key, typ in (("scenes", list), ("costs", list), ("gates", dict), ("log", list), ("bible", dict)):
        data.setdefault(key, typ())
        if not isinstance(data[key], typ):
            bad(f"'{key}' is not a {typ.__name__}")
    for key, typ in (("artifacts", dict), ("library", list), ("learnings", list), ("flags", list), ("reports", list)):  # v4; absent on older schemas
        if key in data and not isinstance(data[key], typ):
            bad(f"'{key}' is not a {typ.__name__}")
    for key in ("library", "learnings", "flags", "reports"):
        if not all(isinstance(x, dict) and isinstance(x.get("id"), str) for x in data.get(key) or []):
            bad(f"'{key}' entries need an id")
    for sc in data["scenes"]:
        if not isinstance(sc, dict) or not isinstance(sc.get("id"), str):
            bad("a scene has no id")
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
    take grade/target. Every version, verdict, note, take and cost is kept as it was. Returns the log events (none for
    v4)."""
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
    events.append(f"migrate film_production/v3 -> {SCHEMA}: project story, script and song slots, library, learnings, "
                  f"flags, reports; motion none on {len(data['scenes'])} scene(s); {jobs} job(s) graded final, target from the route")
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


def find_ref(data, rid: str) -> dict:
    hit = next((x for x in library_of(data) if x["id"] == rid), None)
    if hit is None:
        raise UserError(f"no library entry {rid} (have: {', '.join(x['id'] for x in library_of(data)) or 'none'})")
    return hit


def oid(obj: dict) -> str:
    """A scope's id as it is typed: a scene, shot or job id, or `project` for the ledger itself."""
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
    """(kind type, owner, scene) for a scope: a scene, shot or job id, or the word `project` (owner = the ledger)."""
    if scope == PROJECT:
        return PROJECT, data, None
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


def slot(kind_type: str, obj: dict, kind: str) -> dict:
    if kind not in KINDS[kind_type]:
        raise UserError(f"'{kind}' is not a {kind_type} kind; {kind_type} kinds: {' '.join(KINDS[kind_type])}")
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


def approved_current(sl: dict) -> bool:
    c = current(sl)
    return c is not None and c.get("verdict") == "approved"


def get_version(sl: dict, v: str) -> dict:
    for x in sl["versions"]:
        if x.get("v") == v:
            return x
    raise UserError(f"no version {v} (have: {', '.join(x['v'] for x in sl['versions']) or 'none'})")


def new_version(L: Ledger, sl: dict, f: Path, note=None, parent=None, v=None, date=None) -> dict:
    """Register a file as the next version (or an explicit one); the highest version becomes current."""
    v = v or f"v{max((vnum(x['v']) for x in sl['versions']), default=0) + 1}"
    if any(x.get("v") == v for x in sl["versions"]):
        raise UserError(f"{v} is already registered")
    if parent:
        parent = norm_v(parent)
        get_version(sl, parent)
    sha, size, nfiles = facts(f)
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
    """The director's name for a rung: 'step 2/6 inspiration images'."""
    return f"step {STEPS[rung]}"


def scene_step(sc: dict) -> str:
    """The step the scene is on: its first unmet rung's (step 6 once every rung is met)."""
    return step(next((r for r in ladder(sc) if not rung_met(sc, r)), "final"))


VERSION_HINT = {"beats": "<beats.md>", "stills": "stills/{sid}/vNNN", "previs": "previs/{sid}/vNNN",
                "blockout": "blockout/{sid}/guide_vNNN.mp4", "refs": "<refs folder>"}


def meet_cmd(L: Ledger, sc: dict, rung: str) -> str:
    """The command that meets an unmet scene rung: the review of its pending current version, else the add."""
    c = current(slot("scene", sc, rung))
    if c and c.get("verdict") == "pending":
        return f'fp review {L.cli} {sc["id"]} {rung} {c["v"]} approve --note "..."'
    if rung == "plan":
        return f"fp plan {L.cli} {sc['id']} add <plan.md>"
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


def clip_problem(L: Ledger, sc: dict, job: dict, videos=()) -> str | None:
    """Why a final job on the full or quick track may not run on its guide clip (None: it may): the clip's own
    blockout version is approved and no newer version is, the clip is unchanged, and the runner sends it."""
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
    if videos and os.path.normcase(str(f.resolve())) not in {os.path.normcase(str(Path(v).resolve())) for v in videos}:
        return f"job.json does not send the ledger's clip {clip['path']}"
    return None


def final_unmet(L: Ledger, sc: dict, job: dict) -> list[tuple[str, str]]:
    """(rung, what meets it) for every check the final gate would fail on this job; [] when it would pass."""
    out = [(r, f"{step(r)} -> {meet_cmd(L, sc, r)}") for r in gate_rungs(sc) if not rung_met(sc, r)]
    if track(sc) != "direct":
        why = clip_problem(L, sc, job)
        if why:
            out.append(("blockout", why))
    return out


def open_items(L: Ledger, sc: dict):
    """Pending verdicts in ladder order: (rung, what, command)."""
    p = L.cli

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


def project_open(L: Ledger):
    """Pending verdicts on the project's own kinds (story, script, song): (kind, what, command)."""
    for kind in KINDS[PROJECT]:
        c = current(slot(PROJECT, L.data, kind))
        if c and c.get("verdict") == "pending":
            yield (kind, f"{PROJECT} {kind} {c['v']}",
                   f'fp review {L.cli} {PROJECT} {kind} {c["v"]} approve|reject --note "..."')


def next_step(L: Ledger) -> str:
    """'NEXT: step N/6 <the director's name> | <scene> <rung>: <what to do>'."""
    p, data = L.cli, L.data
    scenes = scenes_in_order(data)
    for kind, what, cmd in project_open(L):  # pending verdicts come before new work, the project's own first
        return f"NEXT: {step(kind)} | {PROJECT} {kind}: director review of {what} -> {cmd}"
    for sc in scenes:
        for rung, what, cmd in open_items(L, sc):
            return f"NEXT: {step(rung)} | {sc['id']} {rung}: director review of {what} -> {cmd}"
    if not any(rung_met(sc, "beats") for sc in scenes):  # a project starts from its story and script
        for kind, what in (("story", "the story in prose"), ("script", "the script, scene by scene")):
            if not slot(PROJECT, data, kind)["versions"]:
                return (f"NEXT: {step(kind)} | {PROJECT} {kind}: write {what} (markdown), then "
                        f"fp art {p} {PROJECT} {kind} add <{kind}.md>")
    if not scenes:
        return (f'NEXT: {step("beats")} | (no scenes) beats: fp scene {p} add s01 --name "..." then '
                f"/cinematic-director stage 1 and fp art {p} s01 beats add <beats.md>")
    for sc in scenes:
        sid = sc["id"]
        jobs = ladder_jobs(sc)

        def say(rung, rest):
            return f"NEXT: {step(rung)} | {sid} {rung}{rest}"

        if not rung_met(sc, "beats"):
            return say("beats", f": /cinematic-director stage 1 (purpose card + beats), beats_check.py --beats-only, "
                                f"then fp art {p} {sid} beats add <beats.md>")
        if not rung_met(sc, "plan"):
            return say("plan", f": /cinematic-director stage 2 (shot table, floor plan, runtime, Track), "
                               f"beats_check.py, then fp plan {p} {sid} add <plan.md>")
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
                                     f"fp art {p} <jid> prompt add <prompt.txt>{tail}")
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
                                  f"fp art {p} {missing[0]} prompt add <prompt.txt>")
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
    if (data["gates"].get("finish") or {}).get("state") != "passed":
        return (f"NEXT: after step 6/6 | (all scenes) finish: assemble and polish the approved takes, then "
                f"fp gate {p} finish pass --evidence <path>")
    return "NEXT: done: every scene is final and the finish gate passed"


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
    """'project: story v1 approved | script - | library 3 | learnings 1 open, 2 kept, 0 dropped'."""
    n = Counter(x.get("state") for x in data.get("learnings") or [])
    return (f"project: story {vcell(slot(PROJECT, data, 'story'))} | script {vcell(slot(PROJECT, data, 'script'))} | "
            f"song {vcell(slot(PROJECT, data, 'song'))} | "
            f"library {len(data.get('library') or [])} | learnings {n['open']} open, {n['kept']} kept, "
            f"{n['dropped']} dropped")


def status_lines(L: Ledger, with_next: bool = True) -> list[str]:
    data = L.data
    t_usd, c_usd, unpriced = spend(data)
    out = [f"{data.get('title')} [{data.get('project')}]  updated {data.get('updated')}",
           format_line(data),
           f"spend {money(t_usd + c_usd)} to date = takes {money(t_usd)} + other costs {money(c_usd)} "
           f"(take usd is spend; cost entries are extra items, summed once)"
           + (f"; {unpriced} take(s) unpriced" if unpriced else "")]
    bible = data["bible"]
    out.append(f"bible: cast {', '.join(bible.get('cast') or {}) or '-'} | "
               f"locations {', '.join(bible.get('locations') or {}) or '-'}")
    out.append(project_line(data))
    if data["gates"]:
        out.append("gates: " + ", ".join(f"{k} {g.get('state')}" for k, g in data["gates"].items()))
    for sc in scenes_in_order(data):
        tr = sc.get("track") or "unset (full by default)"
        out.append(f"{sc['id']} {sc.get('name', '')}  [{scene_step(sc)} | status {sc.get('status', 'setup')} | "
                   f"track {tr}]")
        for kind in KINDS["scene"]:
            sl = slot("scene", sc, kind)
            if not sl["versions"]:
                out.append(f"  {kind:<8} -" + ("" if kind in ladder(sc) else "  (skipped: quick track)"
                                                 if track(sc) == "quick" else "  (optional on the direct track)"))
                continue
            out.append(f"  {kind:<8} {slot_counts(sl)}")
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
                       + f"  prompt {vcell(slot('job', jb, 'prompt'))}  "
                       f"takes {len(jb['takes'])}" + (f": {take_summary(jb)}" if jb["takes"] else "")
                       + (f"  waiver {w.get('date')} (unmet: {', '.join(w.get('unmet') or []) or 'none'})"
                          if w else ""))
        for jb in sc["jobs"]:
            if job_grade(jb) == "draft":
                out.append(f"  draft {jb['id']} [{','.join(jb.get('shots', []))}] target {jb.get('target') or '-'} "
                           f"{jb.get('route')} {num(jb.get('duration_s') or 0)} s  refs {len(jb.get('refs') or [])}  "
                           f"prompt {vcell(slot('job', jb, 'prompt'))}  takes {len(jb['takes'])}"
                           + (f": {take_summary(jb)}" if jb["takes"] else "") + "  (off the ladder)")
        if not sc["jobs"]:
            out.append("  jobs     -")
    if with_next:
        out.append(next_step(L))
    return out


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
                       "bar_s": num(round(int(m.group(1)) * 60 / bpm, 4)) if bpm else None}}


def cmd_init(a):
    L = Ledger(a.project)
    if L.path.exists():
        raise UserError(f"a ledger already exists at {posix(L.path)}")
    pf = project_fields(a.title, a.aspect, a.fps, a.length, a.bpm, a.meter, a.video, a.platform, a.stills, a.previs)
    stamp = now()
    L.data = {"schema": SCHEMA, "project": L.dir.name, "title": pf["title"], "created": stamp, "updated": stamp,
              "format": pf["format"], "route": pf["route"],
              "bible": {"story": None, "canon": None, "style_recipe": None, "lessons": [], "cast": {}, "locations": {}},
              "artifacts": {k: empty_slot() for k in KINDS[PROJECT]}, "library": [], "learnings": [], "flags": [], "reports": [],
              "scenes": [], "costs": [], "gates": {}, "log": []}
    L.save(f"init '{a.title}'")
    print(f"ledger started: {posix(L.path)}")
    print(next_step(L))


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
    after = {"title": pf["title"], "format": pf["format"], "route": pf["route"]}
    changed = ([("title", before["title"], after["title"])] if after["title"] != before["title"] else []) + [
        (k, before[g][k], after[g][k]) for g, keys in (("format", (*PROJECT_FORMAT, "bar_s")), ("route", PROJECT_ROUTE))
        for k in keys if after[g][k] != before[g][k]]
    given = [k for k in ("title", "aspect", "fps", "length", "bpm", "meter", *PROJECT_ROUTE) if getattr(a, k) is not None]
    if not given:
        raise UserError("Nothing to change: name at least one field of the project.\n"
                        "fp project <p> set [--title T] [--aspect W:H] [--fps N] [--length S] [--bpm N] [--meter B/U] "
                        "[--video V] [--platform P] [--stills S] [--previs P]")
    by = "claude" if PANEL_MARK in os.environ else "director"
    if changed:
        L.data["title"] = after["title"]
        L.data.setdefault("format", {}).update(after["format"])
        L.data.setdefault("route", {}).update(after["route"])
        L.save(f"project set by {by}: " + ", ".join(f"{k} {v0} -> {v1}" for k, v0, v1 in changed))
    if a.json:
        print(json.dumps({"before": before, "after": after, "changed": [k for k, _, _ in changed], "by": by},
                         indent=2, ensure_ascii=False))
    else:
        print(("project set: " + ", ".join(f"{k} {v0} -> {v1}" for k, v0, v1 in changed)) if changed
              else "project set: nothing changed")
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
        print(f"{name}: " + ", ".join(f"{k} {v}" for k, v in e.items() if v not in (None, "")))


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
    key = "cast" if field == "cast" else "locations"
    hits += [f"library {x['id']}" for x in library_of(data) if name in (x.get(key) or [])]
    return hits


def _bible_entry(L: Ledger, a, book: str, what: str, path_keys: tuple, text_keys: tuple):
    """add | set | remove of one cast or location entry. add upserts; set changes an existing entry only; a flag
    given as "" clears that field; remove refuses while a shot or a library entry names the entry."""
    entries = L.data["bible"].setdefault(book, {})
    if not a.name:
        raise refusal(f"Name the {what} entry.", f"fp {what} {L.cli} {a.op} NAME ...")
    if a.op in ("set", "remove") and a.name not in entries:
        raise UserError(f"no {what} {a.name} (have: {', '.join(entries) or 'none'})")
    if a.op == "remove":
        users = bible_users(L.data, "cast" if what == "cast" else "location", a.name)
        if users:
            raise UserError(f"{what} {a.name} is named by {', '.join(users)}; change those first")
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
    if a.op == "set" and not changed:
        raise refusal(f"Nothing to change: give {what} {a.name} at least one new value.",
                      "fields: " + ", ".join(f"--{k.replace('_', '-')}" for k in (*path_keys, *text_keys, "about")))
    if what == "location" and not entry.get("plate"):
        raise refusal(f"Location {a.name} needs its plate picture.", f"fp location {L.cli} {a.op} {a.name} --plate P")
    entries[a.name] = entry
    L.save(f"{what} {a.name} " + ("updated" if existed else "added"))
    print(f"{what} {a.name}: " + (", ".join(f"{k} {v}" for k, v in entry.items()) or "(no fields)"))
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
            print(f"{sc['id']} (order {sc.get('order')}) {sc.get('name')}  [status {sc.get('status')}]")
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
        order = a.order if a.order is not None else max((sc.get("order", 0) for sc in data["scenes"]), default=0) + 1
        data["scenes"].append({"id": a.sid, "name": a.name, "order": order, "purpose": a.purpose or "", "track": None,
                               "motion": {"mode": "none", "note": ""}, "plan": empty_slot(),
                               "artifacts": {k: empty_slot() for k in KINDS["scene"] if k != "plan"},
                               "shots": [], "jobs": [], "status": "setup"})
        L.save(f"scene {a.sid} added: {a.name}")
        print(f"scene {a.sid} added (order {order})")
        return 0
    for key in ("name", "purpose", "order"):
        if getattr(a, key) is not None:
            existing[key] = getattr(a, key)
    L.save(f"scene {a.sid} updated")
    print(f"scene {a.sid} updated")


def set_track(L: Ledger, sc: dict, value: str) -> str:
    """The director's track switch; quick is held to the current plan's limits. Returns the log event."""
    plan = current(slot("scene", sc, "plan"))
    if value == "quick" and plan:
        reasons = quick_problems(L, plan)
        if reasons:
            raise UserError(f"scene {sc['id']} cannot go quick on plan {plan['v']}: " + "; ".join(reasons))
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
                      "fields: --name, --purpose, --order, --track, --motion, --motion-note")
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
    keys = (f"scene:{sc['id']}", f"timeline:{sc['id']}")
    flagged = [x["id"] for x in L.data.get("flags") or []
               if x.get("item") in keys or str(x.get("item")).startswith((f"rung:{sc['id']}/", f"line:{sc['id']}/",
                                                                         f"audio:{sc['id']}/"))]
    held += [f"flag(s) {', '.join(flagged)}"] if flagged else []
    users = [f"library {x['id']}" for x in library_of(L.data) if sc["id"] in (x.get("scenes") or [])]
    if held or users:
        raise refusal(f"Scene {sc['id']} holds {', '.join(held + users)}; only an empty scene is removed (retire its "
                      f"versions instead).", f"fp art {L.cli} {sc['id']} KIND retire vN --note ...")
    L.data["scenes"] = [x for x in L.data["scenes"] if x is not sc]
    L.save(f"scene {sc['id']} removed")
    print(f"scene {sc['id']} removed")
    return 0


def plan_track(f: Path) -> str | None:
    """The `Track:` line of a plan file (quick | full | direct), read with beats_check's own pattern; None when absent,
    a warning when unreadable as a track."""
    if not f.is_file():
        return None
    m = sibling("beats_check").TRACK_LINE.search(f.read_text(encoding="utf-8-sig", errors="replace"))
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
    sl = slot(kind_type, obj, kind)
    f = need_version(L, kind, a.path)
    if kind_type == PROJECT and f.suffix.lower() != ".md":
        raise UserError(f"a {kind} version is one markdown file (.md): {f.name}")
    inputs = previs_inputs(L, kind, f)
    if kind_type == "job" and job_grade(obj) == "draft":  # a draft is never on the ladder: nothing to be ahead of
        reason = None
        if a.out_of_order is not None:
            print(f"warning: job {oid(obj)} is a draft, off the ladder; --out-of-order not recorded", file=sys.stderr)
    else:
        reason = order_guard(L, sc, RUNG[kind], f"{oid(obj)} {kind}", a.out_of_order)
    note = "; ".join(x for x in (a.note, reason) if x)
    entry = new_version(L, sl, f, note=note, parent=getattr(a, "parent", None))
    if note and PANEL_MARK in os.environ:  # a desk turn wrote this note: never shown as the director's
        entry["note_by"] = "claude"
    if inputs:
        entry["inputs"] = inputs
    events = [f"{oid(obj)} {kind} {entry['v']} registered: {entry['path']}" + (f" ({note})" if note else "")
              + (f"; {ref_line(entry)}" if inputs else "")]
    tr = plan_track(f) if kind == "plan" else None
    if tr:  # the latest plan sets the scene's track; approving a plan version restores that version's track
        entry["track"] = tr
        if obj.get("track") != tr:
            events.append(f"scene {oid(obj)} track {tr} (from plan {entry['v']})")
        obj["track"] = tr
        obj["track_by"] = "plan"
    L.save(*events)
    print(f"{oid(obj)} {kind} {entry['v']} registered (pending): {entry['path']}" + (f"; track {tr}" if tr else "")
          + (f"; {ref_line(entry)}" if inputs else "") + (f"; {reason}" if reason else ""))


def cmd_plan(a):
    L = Ledger(a.project).load()
    sc = find_scene(L.data, a.sid)
    _register(L, a, "scene", sc, "plan", sc)


def cmd_art(a):
    L = Ledger(a.project).load()
    kind_type, obj, sc = resolve_scope(L.data, a.scope)
    if a.op == "retire":
        return _retire(L, a, kind_type, obj, a.kind)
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
    sl = slot(kind_type, obj, a.kind)
    entry = get_version(sl, norm_v(a.v))
    if a.t is not None and not a.note:
        raise UserError("--t anchors a --note; give the note too")
    verdict = "approved" if a.verdict == "approve" else "rejected"
    if verdict == "approved" and kind_type == "scene" and a.kind == "plan":  # the plan gate's audit is beats_check
        _, _, problems = plan_check(L, entry)
        if problems:
            raise UserError(f"{oid(obj)} plan {entry['v']} fails beats_check; not approved\n"
                            + "\n".join(f"FAIL {x}" for x in problems))
        if entry.get("track") == "quick":
            reasons = quick_problems(L, entry)
            if reasons:
                raise UserError(f"{oid(obj)} plan {entry['v']} says Track: quick but " + "; ".join(reasons))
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
        if name != NARRATOR and name not in (data["bible"].get("cast") or {}):
            raise refusal(f"The speaker {name or '(nothing)'} is neither a cast member nor the {NARRATOR}; add them to the "
                          f"cast first.", f"fp cast {L.cli} add NAME")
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


def job_shots(sc: dict, value: str, grade: str) -> list[str]:
    """--shots as typed: shots of the scene; empty only on a draft."""
    shots = name_list(value)
    known = {sh["id"] for sh in sc["shots"]}
    unknown = [s for s in shots if s not in known]
    if unknown:
        raise UserError(f"Scene {sc['id']} has no shot {', '.join(unknown)}.")
    if not shots and grade == "final":
        raise UserError("The job names no shots; a final job must name the shots it covers (only a draft may have "
                        "none).")
    return shots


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
    shots = job_shots(sc, a.shots, grade) if a.shots is not None else (job or {}).get("shots") or []
    if job is None and grade == "final" and not shots:
        raise UserError(f"Job {a.jid} names no shots; a final job must name the shots it covers (only a draft may "
                        f"have none).\nfp job {L.cli} {sc['id']} add {a.jid} --shots a,b ...")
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
    if (clip and job is not None and (job.get("clip") or {}).get("sha1") != clip["sha1"]
            and (slot("job", job, "prompt")["versions"] or job["takes"])):
        raise refusal(f"Job {a.jid} already has a prompt or takes made for "
                      f"{(job.get('clip') or {}).get('path') or 'its old guide video'}; a new clip is a new job, and "
                      f"the old job stays as history.", f"fp job {L.cli} {sc['id']} add NEW_JID --clip ...")
    created = job is None
    if created:
        job = {"id": a.jid, "shots": [], "route": None, "duration_s": None, "target": target, "grade": grade,
               "waiver": None, "refs": [], "h3": None, "prompt": empty_slot(),
               "inputs": {"video": None, "images": 0, "audio": 0}, "takes": []}
        sc["jobs"].append(job)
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
           f"{route} {num(duration)} s{tail}")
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
        job["shots"] = job_shots(sc, a.shots, job_grade(job))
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
        if job.get("target") != "h3":
            raise refusal(f"Job {job['id']} targets {job.get('target') or 'nothing'}; the H3 settings apply only to a "
                          f"job that targets H3.", f"fp job {L.cli} SID set {job['id']} --target h3")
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


def context_ref(L: Ledger, value: str) -> str | None:
    """--context-from <jid>/<take n> (or none): the job must exist; a take not yet made is warned about."""
    if value.strip().lower() == "none":
        return None
    m = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9_.-]*)/(\d+)", value.strip())
    if not m:
        raise refusal(f"The context take '{value}' is not a job and take number such as j1/2, or none.")
    src = next((o for c, o, _ in id_owners(L.data, m.group(1)) if c == "job"), None)
    if src is None:
        raise refusal(f"The context take names job {m.group(1)}, which is not in this project.")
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

    def check_role(role, at_s):
        if (at_s is not None) != (role == "anchor"):
            raise refusal("A time goes with an anchor reference, and an anchor needs one.")
        if at_s is not None and job.get("duration_s") and at_s > float(job["duration_s"]):
            raise refusal(f"The anchor at {num(at_s)} s is past the job's {num(job['duration_s'])} s.")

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
        check_role(role, at_s)
        if role != hit["role"] and any(r.get("ref") == rid and r.get("role") == role for r in refs):
            raise UserError(f"job {jid} already sends {rid} as {role}")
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
    entry = find_ref(L.data, rid)
    if a.role not in REF_ROLES:
        raise refusal(f"The role is one of {', '.join(REF_ROLES)}.")
    if at == "":
        raise refusal("An anchor reference needs its time in seconds.")
    check_role(a.role, at)
    if any(r.get("ref") == rid and r.get("role") == a.role for r in refs):
        raise UserError(f"job {jid} already sends {rid} as {a.role}")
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
        if len(segs) >= CHAIN_MAX:
            raise UserError(f"a chain holds at most {CHAIN_MAX} segments")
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
    entry = find_ref(L.data, rid)
    if entry.get("kind") != "image":
        raise UserError(f"a segment's panel is a picture: {rid} is {entry.get('kind')}")
    return rid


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
    if not job.get("shots"):
        raise UserError(f"Job {jid} names no shots; a final job must name the shots it covers.\n"
                        f"fp job {L.cli} {sc['id']} set {jid} --shots a,b")
    unmet = final_unmet(L, sc, job)
    if unmet and a.as_is is None:
        raise refusal(f"Job {jid} cannot be final: earlier steps are unmet ({', '.join(r for r, _ in unmet)}). Only the "
                      f"director's words can waive them.", "; ".join(f"{r}: {why}" for r, why in unmet)
                      + " | or --as-is \"WORDS\"")
    if not unmet and a.as_is is not None:
        print(f"warning: the final gate passes for {jid}; --as-is not recorded", file=sys.stderr)
    was = job_grade(job)
    job["grade"] = "final"
    job["waiver"] = ({"words": free_text(a.as_is, "the director's words", ABOUT_MAX), "unmet": [r for r, _ in unmet],
                      "date": now()} if unmet else None)
    tail = (f"; waiver: unmet {', '.join(job['waiver']['unmet'])}, the director: \"{job['waiver']['words']}\""
            if unmet else "")
    drafts = [t for t in job["takes"] if not take_counts(t)]  # promoted with the job; a later draft grade keeps them
    stamp = now()
    for t in drafts:
        t["grade"] = "final"
        t["promoted"] = {"from": "draft", "date": stamp, "by": "director",
                         "waiver": job["waiver"]["words"] if job["waiver"] else None}
    if drafts:
        tail += f"; {len(drafts)} draft take(s) promoted to final: {', '.join(str(t['n']) for t in drafts)}"
    L.save(f"job {jid} grade final (was {was}){tail}")
    print(f"job {jid} grade final (was {was}){tail}")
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
    The shape: scratchpad send-facts.md and ledger-commands.md (`fp sends`). problems: plain sentences, each one a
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
                        f"add <prompt.txt>) and approve it on the desk")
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
    a final job with the director's waiver passes, naming it. A final job runs when every rung of the scene's ladder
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
        facts_ = send_facts(L, sc, job)
        if job_grade(job) == "draft":
            notes = facts_["problems"]
            return True, (f"ledger: job {jid} is a draft: no stage gate; the take is marked draft"
                          + (f"; notices: {' | '.join(notes)}" if notes else ""))

        def refused(problems):
            more = f" ({len(problems) - 1} more: fp sends {L.cli} {jid})" if len(problems) > 1 else ""
            return False, f"ledger: job {jid} is final and may not run: {problems[0]}{more}"

        w = job.get("waiver")
        if w:  # the waiver covers unmet rungs; what the run sends is still held to what the director approved
            if facts_["problems"]:
                return refused(facts_["problems"])
            return True, (f"ledger: job {jid} is final as it stands by the director's waiver of {w.get('date')} "
                          f"(unmet: {', '.join(w.get('unmet') or []) or 'none'}); no stage gate")
        unmet = [r for r in gate_rungs(sc) if not rung_met(sc, r)]
        if unmet:
            return False, (f"ledger: job {jid} is final but earlier rung(s) are unmet: "
                           + "; ".join(f"{r} -> {meet_cmd(L, sc, r)}" for r in unmet)
                           + f"; or make it a draft: fp job {L.cli} {sc['id']} grade {jid} draft")
        if track(sc) != "direct":
            # The clip's own version must be approved. A newer version still pending does not block a job cut from
            # the approved one (2026-11-08: a test job during a blockout iteration); a newer APPROVED version does,
            # since the scene has moved on and the job must be re-cut from it.
            why = clip_problem(L, sc, job, videos)
            if why:
                return False, f"ledger: {why}"
        if facts_["problems"]:  # a final always needs its approved prompt and unchanged files (strict or not)
            return refused(facts_["problems"])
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
        n = take["n"]
        tail = f"; superseded take {', '.join(str(x['n']) for x in sup)}" if sup else ""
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
    if a.note:
        add_note(take, a.note, a.t, "director")
    tail = f"; superseded take {', '.join(str(x['n']) for x in sup)}" if sup else ""
    L.save(f"take {job['id']}/{take['n']} {verdict}" + (f": {a.note}" if a.note else "") + tail)
    print(f"take {job['id']}/{take['n']} {verdict}{tail}")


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
    L = Ledger(a.project).load()
    state = {"pass": "passed", "fail": "failed", "pending": "pending"}[a.state]
    gate = {"state": state, "date": now()}
    if a.evidence:
        gate["evidence"] = a.evidence
    L.data["gates"][a.name] = gate
    L.save(f"gate {a.name} {state}" + (f": {a.evidence}" if a.evidence else ""))
    print(f"gate {a.name} {state}")


def cmd_adopt(a):
    L = Ledger(a.project).load()
    kind_type, obj, _ = resolve_scope(L.data, a.scope)
    sl = slot(kind_type, obj, a.kind)
    check_date(a.date)
    f = need_version(L, a.kind, a.path)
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


def _entries(data):
    """(item key, where, entry) for every registered file: the desk's thread key of what owns it."""
    for kind in KINDS[PROJECT]:
        for x in ((data.get("artifacts") or {}).get(kind) or {}).get("versions", []):
            yield kind, f"{PROJECT} {kind} {x.get('v')}", x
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


def affected(L: Ledger) -> list[dict]:
    """Everything that no longer agrees, as facts: [{"item", "kind", "text", "cause"}], in a fixed order. Read-only."""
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
        add(item, "changed-file", f"{where}: {x['path']} " + ("is missing" if state == "MISSING" else
                                                              "differs from the registered file")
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
    target = (data.get("format") or {}).get("target_length_s")
    lengths = [x for sc in data["scenes"] if (x := plan_runtime(L, sc) or scene_length(sc)) is not None]
    planned = bool(data["scenes"]) and all(plan_runtime(L, sc) is not None for sc in data["scenes"])
    if target and lengths and sum(lengths) > float(target) + LENGTH_TOL_S:
        add(PROJECT, "length", f"the scenes run {num(round(sum(lengths), 3))} s; the project's target is "
            f"{num(target)} s", "target length")
    elif target and planned and sum(lengths) < float(target) - LENGTH_TOL_S:  # short only once every scene is planned
        add(PROJECT, "length", f"every scene is planned and they run {num(round(sum(lengths), 3))} s; the "
            f"project's target is {num(target)} s", "target length")

    def date_of(sl):
        c = current(sl)
        return c.get("date") if c else None

    story, script = date_of(slot(PROJECT, data, "story")), date_of(slot(PROJECT, data, "script"))
    if story and script and script < story:  # older-than: built before what it is built from
        add("script", "older-than", "the current script was registered before the current story", "story")
    for sc in scenes_in_order(data):
        sid = sc["id"]
        beats, plan = date_of(slot("scene", sc, "beats")), date_of(slot("scene", sc, "plan"))
        if script and beats and beats < script:
            add(f"rung:{sid}/beats", "older-than", f"{sid}'s current beats were registered before the current "
                f"script", "script")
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
    return out


def cmd_affected(a):
    L = Ledger(a.project).load()
    found = affected(L)
    if a.json:
        print(json.dumps(found, indent=2, ensure_ascii=False))
        return 0
    for x in found:
        print(f"{x['kind']:<13} {x['item']}: {x['text']}")
    print(f"affected: {len(found)}")
    return 0


ITEM_RE = re.compile(r"(project|story|script|song)|(scene|timeline):(.+)|rung:([^/]+)/(.+)|(shot|job):(.+)|"
                     r"take:([^/]+)/(\d+)|audio:([^/]+)/(.+)|(cast|location|ref|library):(.+)|line:([^/]+)/(.+)")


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


def ref_fields(L: Ledger, a, entry: dict) -> list[str]:
    """Apply --tags, --about, --cast, --location, --scene to a library entry (each replaces; "" clears); returns
    the names of the fields changed. Cast, locations and scenes must exist in the ledger."""
    changed = []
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
    bible = L.data["bible"]
    for flag, key, known in (("cast", "cast", set(bible.get("cast") or {})),
                             ("location", "locations", set(bible.get("locations") or {})),
                             ("scene", "scenes", {sc["id"] for sc in L.data["scenes"]})):
        value = getattr(a, flag)
        if value is None:
            continue
        names = list(dict.fromkeys(name_list(value)))
        unknown = [n for n in names if n not in known]
        if unknown:
            raise refusal(f"The {flag} named {', '.join(unknown)} is not in the project (have: "
                          f"{', '.join(sorted(known)) or 'none'}).")
        entry[key] = names
        changed.append(key)
    return changed


def ref_cell(x: dict) -> str:
    bits = [f"{x['id']} {x.get('kind')} {x.get('path')}"]
    if x.get("tags"):
        bits.append(f"[{', '.join(x['tags'])}]")
    for key in ("cast", "locations", "scenes"):
        if x.get(key):
            bits.append(f"{key} {', '.join(x[key])}")
    if x.get("about"):
        bits.append(f"- {x['about']}")
    return " ".join(bits)


def cmd_ref(a):
    """The reference library: one entry per file the project uses as a reference. The file is never copied or moved;
    an id is never reused."""
    L = Ledger(a.project).load()
    lib = L.data.setdefault("library", [])
    if a.op == "list":
        if a.target:
            raise UserError(f"unexpected argument '{a.target}'")
        if any(getattr(a, k) is not None for k in ("tags", "about", "cast", "location", "scene")):
            raise refusal("A tag filter is for the list; the fields belong to adding and changing an entry.")
        hits = [x for x in lib if not a.tag or a.tag.lower() in (x.get("tags") or [])]
        if not hits:
            print("no library entries" + (f" tagged {a.tag}" if a.tag else ""))
        for x in hits:
            print(ref_cell(x))
        return 0
    if a.tag is not None:
        raise refusal("A tag filter is for the list; give the tags themselves to add or change an entry.")
    if not a.target:
        raise refusal("Name the file to add." if a.op == "add" else "Name the library entry.",
                      f"fp ref {L.cli} {a.op} " + ("PATH [...]" if a.op == "add" else "rNNN"))
    if a.op == "add":
        f = need_file(L, a.target)
        kind = ref_kind(f)
        stored = store_path(L, f)
        dup = next((x for x in lib if x.get("path") == stored), None)
        if dup:
            raise refusal(f"{stored} is already library entry {dup['id']}; change that entry instead.",
                          f"fp ref {L.cli} set {dup['id']} ...")
        issued = [int(m.group(1)) for x in lib if (m := re.fullmatch(r"r(\d+)", x["id"]))]
        n = max([L.data.get("library_seq") or 0, *issued]) + 1  # a removed id is never reused
        sha, size, _ = facts(f)
        entry = {"id": f"r{n:03d}", "path": stored, "kind": kind, "tags": [], "about": "", "cast": [],
                 "locations": [], "scenes": [], "sha1": sha, "bytes": size, "date": now()}
        ref_fields(L, a, entry)
        lib.append(entry)
        L.data["library_seq"] = n
        L.save(f"library {entry['id']} added: {kind} {stored}")
        print(f"library {entry['id']} added: {ref_cell(entry)}")
        return 0
    entry = find_ref(L.data, a.target)
    if a.op == "remove":
        users = [jb["id"] for sc in L.data["scenes"] for jb in sc["jobs"]
                 if any(r.get("ref") == entry["id"] for r in jb.get("refs") or [])]
        if users:
            raise refusal(f"Library {entry['id']} is sent by job(s) {', '.join(users)}; remove it from those jobs "
                          f"first.", f"fp job {L.cli} SID ref JID remove {entry['id']}")
        L.data["library"] = [x for x in lib if x is not entry]
        L.save(f"library {entry['id']} removed: {entry.get('path')} (the file stays)")
        print(f"library {entry['id']} removed (the file stays): {entry.get('path')}")
        return 0
    changed = ref_fields(L, a, entry)
    if not changed:
        raise refusal(f"Nothing to change: give library {entry['id']} at least one new value.",
                      "fields: --tags, --about, --cast, --location, --scene")
    L.save(f"library {entry['id']} set: {', '.join(changed)}")
    print(f"library {entry['id']} set: {ref_cell(entry)}")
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
    if a.write:
        for p in paths:
            print(f"wrote {posix(p)}")
    print(f"package {job['id']} ({job.get('target') or '-'}, {job_grade(job)}): "
          + (f"{len(problems)} problem(s)" if problems else "no problems"))
    return 0


def registered_entries(data):
    """(where, entry) for every registered file, in registration order; the reference library last."""
    for kind in KINDS[PROJECT]:
        for x in ((data.get("artifacts") or {}).get(kind) or {}).get("versions", []):
            yield f"{PROJECT} {kind} {x.get('v')}", x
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
    if a.json:
        print(json.dumps(L.data, indent=2, ensure_ascii=False))
        return 0
    print("\n".join(status_lines(L)))


def cmd_next(a):
    print(next_step(Ledger(a.project).load()))


def md_table(headers: list[str], rows: list[list]) -> list[str]:
    def cell(x):
        return "" if x is None else str(x).replace("|", "\\|").replace("\n", " ")
    return (["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
            + ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows])


def cmd_board(a):
    L = Ledger(a.project).load()
    data = L.data
    t_usd, c_usd, unpriced = spend(data)
    out = [f"# {data.get('title')} - production board", "",
           f"Project `{data.get('project')}`, ledger updated {data.get('updated')}. "
           f"Generated by `fp board` from {LEDGER}; edit the ledger, not this file.", "",
           format_line(data), "",
           f"Spend to date {money(t_usd + c_usd)} = takes {money(t_usd)} + other costs {money(c_usd)}"
           + (f" ({unpriced} take(s) unpriced)" if unpriced else "") + ".", "",
           project_line(data), "",
           "## Scenes", ""]
    scenes = scenes_in_order(data)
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
                      ", ".join(x.get("cast") or []), ", ".join(x.get("locations") or []),
                      ", ".join(x.get("scenes") or [])] for x in library_of(data)]) \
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
    out += ["", "## Next", "", next_step(L), ""]
    dest = L.dir / "production.md"
    dest.write_text("\n".join(out), encoding="utf-8")
    print(f"wrote {posix(dest)}")


def cmd_handoff(a):
    L = Ledger(a.project).load()
    data = L.data
    stamp = datetime.now().astimezone()
    dest = L.dir / f"HANDOFF_{stamp:%Y-%m-%d}.md"
    opened = [f"- {PROJECT} {kind}: {what} -> {cmd}" for kind, what, cmd in project_open(L)]
    opened += [f"- {sc['id']} {rung}: {what} -> {cmd}" for sc in scenes_in_order(data)
               for rung, what, cmd in open_items(L, sc)]
    section = [f"## {stamp:%H:%M}", ""]
    if a.note:
        section += [a.note, ""]
    section += ["### Status", "", "```text", *status_lines(L, with_next=False), "```", "",
                "### Open verdicts", "", *(opened or ["- none"]), "",
                "### Last 20 log lines", "", *[f"- {e.get('date')} {e.get('event')}" for e in data["log"][-20:]], "",
                "### Next", "", next_step(L), ""]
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
    s.add_argument("--json", action="store_true")

    s = sub("bible", cmd_bible)
    s.add_argument("op", choices=["set"])
    s.add_argument("key", choices=list(BIBLE_KEYS))
    s.add_argument("value")

    s = sub("cast", cmd_cast)
    s.add_argument("op", choices=["add", "set", "remove", "list"])
    s.add_argument("name", nargs="?")
    for flag in ("--sheet", "--voice", "--height", "--colour", "--lora", "--about", "--voice-id", "--voice-name"):
        s.add_argument(flag)

    s = sub("location", cmd_location)
    s.add_argument("op", choices=["add", "set", "remove", "list"])
    s.add_argument("name", nargs="?")
    s.add_argument("--plate")
    s.add_argument("--about")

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

    s = sub("ref", cmd_ref)
    s.add_argument("op", choices=["add", "set", "remove", "list"])
    s.add_argument("target", nargs="?", help="add: the file | set, remove: the library id rNNN")
    for flag in ("--tags", "--about", "--cast", "--location", "--scene"):
        s.add_argument(flag)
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

    s = sub("art", cmd_art, "scope", "kind")
    s.add_argument("op", choices=["add", "retire"])
    s.add_argument("path", help="add: the file or folder | retire: the version, vN")
    s.add_argument("--note")
    s.add_argument("--parent")
    s.add_argument("--out-of-order", **out_of_order)

    s = sub("review", cmd_review, "scope", "kind", "v")
    s.add_argument("verdict", choices=["approve", "reject"])
    s.add_argument("--note")
    s.add_argument("--t", type=seconds)

    s = sub("note", cmd_note, "scope")
    s.add_argument("target", nargs="*", help="<kind> <vN> | take <N> (omit for a note on the scope itself)")
    s.add_argument("--text", required=True)
    s.add_argument("--t", type=seconds)
    s.add_argument("--by", choices=["director", "claude"], default="director")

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

    s = sub("cost", cmd_cost)
    s.add_argument("op", choices=["add"])
    s.add_argument("--usd", type=finite, required=True)
    s.add_argument("--what", required=True)
    s.add_argument("--route")
    s.add_argument("--job")

    s = sub("gate", cmd_gate, "name")
    s.add_argument("state", choices=["pass", "fail", "pending"])
    s.add_argument("--evidence")

    s = sub("adopt", cmd_adopt, "scope", "kind", "path")
    s.add_argument("--v")
    s.add_argument("--note")
    s.add_argument("--verdict", choices=["approved", "rejected", "pending"], default="pending")
    s.add_argument("--date")

    sub("verify", cmd_verify)
    s = sub("status", cmd_status)
    s.add_argument("--json", action="store_true")
    sub("next", cmd_next)
    sub("board", cmd_board)
    s = sub("handoff", cmd_handoff)
    s.add_argument("--note")
    return ap


READS = ("status", "verify", "next", "affected", "sends")  # commands that only read the ledger and write no file
LIST_OPS = ("cast", "location", "scene", "ref", "learn", "flag", "report", "audio", "line")  # their `list` op is a read


def is_read(a) -> bool:
    """A command that reads the ledger and writes nothing in the project folder. board and handoff write their
    files; package --write writes the job's package; both stay under the lock with every other write."""
    return (a.cmd in READS or (a.cmd == "package" and not a.write)
            or (a.cmd in LIST_OPS and getattr(a, "op", None) == "list"))


PANEL_MARK = "FILM_DESK_PANEL"  # set by the desk on its Claude turns; the desk's own routes call fp without it


def panel_refusal(a) -> str | None:
    """What a Claude turn inside the desk may not do (the director's acts): record a verdict, make a job final, give
    the director's words (--as-is), keep or drop a learning, mark a flag addressed or ignored. None: allowed. Reads
    and field edits are always allowed; a turn may add a flag, set it to task or open, and propose."""
    if PANEL_MARK not in os.environ:
        return None
    if a.cmd == "review":
        return f"recording a verdict ({a.scope} {a.kind} {a.v} {a.verdict})"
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
    if a.cmd == "gate":  # every gate write is the director's (2026-12-21); a gate is read through status
        return f"recording gate {a.name} as {a.state}"
    if a.cmd == "learn" and a.op == "set" and a.state is not None:
        return f"marking learning {a.target} {a.state}"
    if a.cmd == "flag" and a.op == "set" and a.state in ("addressed", "ignored"):
        return f"marking flag {a.target} {a.state}"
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
