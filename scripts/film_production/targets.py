"""Film platform targets: the video models a job can be compiled for, and the compile (contract 4, Part 3).

    compile(L, sc, job) -> (package, problems)      pure: reads the ledger dict and the files' facts; no network,
                                                     no subprocess; never raises on a bad model, it reports
    write_package(L, sc, job) -> (paths, problems)  writes jobs/<jid>/package.json; for a paid model, the runner's
                                                     job.json when the job is model-driven; for a chained h3 job,
                                                     the long-take runner's spec (longtake_spec.generated.json)
    fits(L, sc, job) -> [one dict per model]         pure: the same job compiled for every model of TARGETS

A model is a row of TARGETS (its facts and its capability table), an adapter in ADAPTERS, and its key in fp.TARGETS.

A problem is a sentence in the director's words: what it means for the take, and what to change. What only the terminal
needs, the fp command that fixes it or the file a limit is from, stands apart in brackets, and the page leaves it out
(`plain`). Every H3 limit below names the file it comes from. Stages:
pipelines/film/06-seedance/stage.md and pipelines/film/08-happywan/CONTEXT.md (paid), pipelines/film/07-h3-local/CONTEXT.md
(local). Stdlib only.
"""
from __future__ import annotations

import copy
import json
import os
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from film_production import fp, happywan_lint, prompt_lint  # noqa: E402
from film_production.core import cut, files as files_, happywan as hw  # noqa: E402

PACKAGE = "package.json"
PACKAGE_SCHEMA = "film_package/v1"
WRITTEN_BY = "scripts/film_production/targets.py"  # marks a job.json this module wrote (model-driven)

IMAGE_ROLES = ("character", "location", "look", "prop", "first", "last", "anchor", "panel")
VIDEO_ROLES = ("guide",)
AUDIO_ROLES = ("voice", "music", "sound")
H3_ONLY_ROLES = ("first", "last", "anchor", "panel")
PICTURE_ROLES = ("character", "location", "look", "prop")
FILE_WORDS = {"image": "picture", "video": "video", "audio": "sound"}
EXT_KIND = {".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image", ".mp4": "video", ".mov": "video",
            ".wav": "audio", ".mp3": "audio", ".flac": "audio", ".ogg": "audio", ".m4a": "audio",
            ".md": "text", ".txt": "text"}

# --- H3 limits, each from the file named
H3_MAX_SINGLE_S = 15  # scripts/h3_studio.py cmd_video: "H3 clips must be > 0 and <= 15 s"
H3_FPS = 24  # scripts/h3_studio.py: length from round(duration * 24); scripts/digital_double/common.py FPS = 24
H3_SIZE = (1344, 768)  # scripts/h3_studio.py video: --width 1344 --height 768 defaults
H3_SNAP = 32  # scripts/h3_studio.py: width and height snapped down to /32, at least 32
H3_STEPS = {False: 10, True: 20}  # scripts/h3_studio.py: 10 steps with the turbo LoRA, --final = 20 steps
H3_MODES = {"t2v": "from the prompt alone", "i2v": "from a first picture", "fl2v": "from a first and a last picture",
            "ref2v": "from reference pictures"}  # scripts/h3_studio.py: no image / --first / --first --last / --ref
ASPECT_TOL = 0.01  # the long-take runner's panel tolerance (pipelines/long-take/procedure.md: "more than 1 % off")
H3_STUDIO = "scripts/h3_studio.py"
# --- the long-take runner (a chained job), from scripts/workflows/run_longtake.py load_spec and procedure.md
LT_RUNNER = "scripts/workflows/run_longtake.py"
LT_SPEC = "longtake_spec.generated.json"  # written by write_package beside package.json
LT_MIN, LT_MAX = 2, 6  # MIN_SCENES, MAX_PANELS: the canvas has six Load/Tag Panel pairs
LT_SIZE = (512, 1024)  # load_spec defaults; the proven pilot size
LT_MIN_SIDE = 256  # load_spec: multiples of 32 and at least 256
LT_FRAMES, LT_STEPS = 209, 20  # load_spec defaults; procedure.md: 209 standard, 20 steps
LT_CARRY = 39  # CARRY: the fixed 39-frame carried window; frames_per_scene must exceed twice it
GEIRU = "the Geiru chain canvases, map/h3/geiru.md, started with the suite's Chain button"

# --- the fal Seedance route, read from pipelines/film/tools/seedance_http.py FAL_SEEDANCE (never imported or run)
SEEDANCE_ROUTE = "fal-seedance"
KLING_ROUTES = ("fal-kling", "fal", "wavespeed", "replicate")  # the runner's other routes (its ROUTES; a test holds them)
SEEDANCE_MODEL = "seedance-2.5"
SEEDANCE_FAL_MODEL = "bytedance/seedance-2.5/us/reference-to-video"
SEEDANCE_DURATIONS = range(4, 31)
SEEDANCE_MAX = {"image": 30, "video": 10, "audio": 10}
SEEDANCE_MAX_FILES = 50
SEEDANCE_RATE_720P_WITH_VIDEO = 0.2838  # seedance_price(): 720p with video inputs, input + output seconds
SEEDANCE_RATE_720P_NO_VIDEO = 0.4730  # seedance_price(): 720p with no video input, output seconds only
SEEDANCE_RATES = {"720p": (SEEDANCE_RATE_720P_NO_VIDEO, SEEDANCE_RATE_720P_WITH_VIDEO), "480p": (0.2205, 0.1323)}  # (none, a video)
SEEDANCE_RESOLUTION = "720p"  # the runner's non-draft check: resolution == 720p
SEEDANCE_ASPECT = "16:9"
SEEDANCE_ASPECTS = ("16:9", "9:16", "1:1", "21:9")  # the runner's ASPECTS
SEEDANCE_QUALITIES = {"720p": ("720p", False), "480p-preview": ("480p", True)}  # a job's quality -> (resolution, the runner's draft)

# --- HappyWan over Replicate: its numbers are core/happywan.py's
PAID_RUNNER = "pipelines/film/tools/seedance_http.py"
RUN_ROUTES = {"seedance": (SEEDANCE_ROUTE,), "happywan": tuple(hw.MODELS)}  # a paid target -> the routes the desk starts it on
LENGTHS = {"seedance": SEEDANCE_DURATIONS, "happywan": hw.DURATIONS}  # ... and the seconds that have a price
SETTINGS = {"seedance": {"quality": tuple(SEEDANCE_QUALITIES), "aspect": SEEDANCE_ASPECTS},  # what a paid job can be set to
            "happywan": {"quality": tuple(hw.QUALITIES), "aspect": hw.ASPECTS}}
PICTURES_MAX = {"seedance": SEEDANCE_MAX["image"], "happywan": hw.MAX["image"]}

# the capability table: the same questions of every model, answered from the constants above
CAPABILITIES = ("Length", "A longer take", "Pictures", "First and last picture", "Guide video", "Sound sent with it",
                "Picture size", "Cost")


def capability(says: dict, source: str) -> list[dict]:
    """A model's column of the table, in order: {question: answer, or (answer, the file it is from)}. A question with no
    answer reads as not known, never as a guess."""
    out = []
    for what in CAPABILITIES:
        x = says.get(what, "not known")
        out.append({"what": what, "says": x if isinstance(x, str) else x[0], "from": source if isinstance(x, str) else x[1]})
    return out


TARGETS = {
    "seedance": {"label": "Seedance 2.5 (fal, paid)", "kind": "paid", "stage": "pipelines/film/06-seedance/CONTEXT.md",
                 "needs_guide": False, "runner": "pipelines/film/tools/seedance_http.py",
                 "roles": ["character", "location", "look", "prop", "guide", "voice", "music", "sound"],
                 "can": capability({
                     "Length": f"{SEEDANCE_DURATIONS[0]} to {SEEDANCE_DURATIONS[-1]} s, in whole seconds",
                     "A longer take": "no: one job is one take",
                     "Pictures": f"1 to {SEEDANCE_MAX['image']}, as references; {SEEDANCE_MAX_FILES} files in all",
                     "First and last picture": "no",
                     "Guide video": f"none, or up to {SEEDANCE_MAX['video']}",
                     "Sound sent with it": f"none, or up to {SEEDANCE_MAX['audio']} files: voice, music or sound",
                     "Picture size": f"{SEEDANCE_RESOLUTION}, or a 480p preview; {', '.join(SEEDANCE_ASPECTS)}",
                     "Cost": f"${SEEDANCE_RATE_720P_NO_VIDEO:.4f} a second; with a guide video "
                             f"${SEEDANCE_RATE_720P_WITH_VIDEO:.4f} a second of guide and take together",
                 }, "pipelines/film/tools/seedance_http.py")},
    "happywan": {"label": "HappyWan (Replicate, paid)", "kind": "paid", "stage": "pipelines/film/08-happywan/CONTEXT.md",
                 "needs_guide": False, "runner": PAID_RUNNER,
                 "roles": ["character", "location", "look", "prop", "guide", "voice", "music", "sound"],
                 "can": capability({
                     "Length": f"{hw.DURATIONS[0]} to {hw.DURATIONS[-1]} s, in whole seconds",
                     "A longer take": "no: one job is one take",
                     "Pictures": f"none, or up to {hw.MAX['image']}, as references",
                     "First and last picture": "the model can, but not with references: not built here",
                     "Guide video": f"none, or up to {hw.MAX['video']}, {hw.CLIP_S[1]} s together",
                     "Sound sent with it": f"none, or up to {hw.MAX['audio']} files, {hw.CLIP_S[1]} s together; it makes its own sound too",
                     "Picture size": f"{', '.join(hw.RESOLUTIONS)}: the job's quality; {', '.join(hw.ASPECTS)}",
                     "Cost": "; ".join(hw.quality_words(q) for q in hw.QUALITIES) + "; a guide video's seconds cost too",
                 }, "scripts/film_production/core/happywan.py")},
    "h3": {"label": "MiniMax H3 (local ComfyUI)", "kind": "local", "stage": "pipelines/film/07-h3-local/CONTEXT.md",
           "needs_guide": False, "runner": "scripts/film_production/h3_run.py",
           "roles": ["character", "location", "look", "prop", "first", "last", "anchor", "music", "sound"],
           "max_single_s": H3_MAX_SINGLE_S,
           "can": capability({
               "Length": f"up to {H3_MAX_SINGLE_S} s",
               "A longer take": (f"a chain of {LT_MIN} to {LT_MAX} segments, each from its own panel", LT_RUNNER),
               "Pictures": "in mode ref2v, 1 or more as references; the runner states no most",
               "First and last picture": "a first, a first and a last, or pictures held at set times; not in mode ref2v",
               "Guide video": "no",
               "Sound sent with it": "none, or one soundtrack, not in mode ref2v; no voice",
               "Picture size": f"{H3_SIZE[0]}x{H3_SIZE[1]} unless the job sets one, in steps of {H3_SNAP}",
               "Cost": "no charge: this PC's own graphics card",
           }, H3_STUDIO)},
}


# --------------------------------------------------------------------------- small facts
def job_target(job: dict) -> str | None:
    """The job's target; a v3 job has none: seedance when its route names seedance."""
    t = job.get("target")
    if t:
        return t if isinstance(t, str) else None
    return "seedance" if "seedance" in str(job.get("route") or "").lower() else None


def job_dir(L, job: dict) -> Path:
    return Path(L.dir) / "jobs" / str(job["id"])


def job_dir_inside(L, job: dict) -> bool:
    """The job folder is exactly one level under the project's jobs/ (an id with .., a separator or a drive is not)."""
    root = (Path(L.dir) / "jobs").resolve()
    return job_dir(L, job).resolve().parent == root and job_dir(L, job).name == str(job["id"])


def h3_frames(duration_s: float) -> int:
    """scripts/h3_studio.py: valid_h3_length(max(5, round(duration * 24))); the 17k+5 snap is
    scripts/digital_double/common.py valid_h3_length."""
    n = max(5, round(duration_s * H3_FPS))
    return n if (n - 5) % 17 == 0 else n + (17 - (n - 5) % 17)


def png_size(path: Path) -> tuple[int, int] | None:
    try:
        with open(path, "rb") as fh:
            head = fh.read(24)
    except OSError:
        return None
    if len(head) == 24 and head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR":
        return struct.unpack(">II", head[16:24])
    return None


def jpeg_size(path: Path) -> tuple[int, int] | None:
    """Width and height from the first SOFn marker of a JPEG."""
    try:
        with open(path, "rb") as fh:
            if fh.read(2) != b"\xff\xd8":
                return None
            while True:
                b = fh.read(1)
                while b == b"\xff":
                    b = fh.read(1)
                if not b:
                    return None
                marker = b[0]
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                    continue
                seg = fh.read(2)
                if len(seg) < 2:
                    return None
                n = struct.unpack(">H", seg)[0]
                if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                    body = fh.read(5)
                    if len(body) < 5:
                        return None
                    h, w = struct.unpack(">HH", body[1:5])
                    return w, h
                fh.seek(n - 2, 1)
    except OSError:
        return None


def picture_size(path: Path) -> tuple[int, int] | None:
    return png_size(path) or jpeg_size(path)


def rel_to(base: Path, p: Path) -> str:
    try:
        return os.path.relpath(p, base).replace("\\", "/")
    except ValueError:  # another drive
        return fp.posix(p)


def num_text(x) -> str:
    return str(fp.num(x))


def sha_of(L, f: Path) -> str:
    """A file's sha1, each file read once for a ledger that remembers them (fits)."""
    known = getattr(L, "hashed", None)
    if known is None:
        return fp.facts(f)[0]
    if f not in known:
        known[f] = fp.facts(f)[0]
    return known[f]


def read_job_json(L, job: dict) -> dict | None:
    """jobs/<jid>/job.json, what a paid run reads; None: there is none; {}: it does not read as one."""
    f = job_dir(L, job) / "job.json"
    if not f.is_file():
        return None
    try:
        written = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return written if isinstance(written, dict) else {}


def by_hand(written: dict) -> bool:
    return written.get("written_by") != WRITTEN_BY


def hand_file(L, job: dict) -> dict | None:
    """The job's hand-written job.json, which is what a paid run sends and is charged for, not the job's own fields:
    {reads, route, seconds, res, files: [(kind, path)], usd (None: no price from here)}; None: there is none."""
    written = read_job_json(L, job)
    if written is None or not by_hand(written):
        return None
    takes = fp.sibling("takes")
    inputs = written.get("inputs")
    lists = inputs if isinstance(inputs, dict) else {}
    files = [(k, (job_dir(L, job) / x).resolve()) for k in SEEDANCE_MAX
             for x in (lists.get(f"reference_{k}s") if isinstance(lists.get(f"reference_{k}s"), list) else [])
             if isinstance(x, str) and x.strip()]
    return {**takes.asked(written), "reads": isinstance(inputs, dict), "files": files,
            "usd": takes.price_on_file(written)[0] if written.get("route") == SEEDANCE_ROUTE else None}


# --------------------------------------------------------------------------- shared parts
def prompt_part(L, sc: dict, job: dict, problems: list[str]) -> dict | None:
    sl = job.get("prompt") or {}
    cur = fp.current(sl) if isinstance(sl.get("versions"), list) else None
    jid = job["id"]
    if cur is None:
        problems.append(f"no prompt version yet: there is nothing to send "
                        f"(fp art {L.cli} {jid} prompt add {fp.words_hint(f'jobs/{jid}/prompt.txt')})")
        return None
    f = fp.abs_path(L, cur["path"])
    part = {"path": cur["path"], "v": cur.get("v"), "sha1": None}
    if outside := fp.outside_prompt(L, job):
        problems.append(outside)
        return part
    if not f.is_file():
        problems.append(f"prompt {cur.get('v')} is missing on disk: {cur['path']}. Write a new version")
        return part
    part["sha1"] = sha_of(L, f)
    return part  # a file edited since it was saved is sent as it is now; fp.send_facts says so


def ref_entries(L, job: dict, problems: list[str]) -> list[dict]:
    """The job's refs joined with the library, in the job's order; each with its kind, file and current sha1."""
    library = {e.get("id"): e for e in (L.data.get("library") or []) if isinstance(e, dict)}
    out = []
    for r in job.get("refs") or []:
        rid, role = r.get("ref"), r.get("role")
        e = library.get(rid)
        if e is None:
            problems.append(f"{rid} is not in the project library (fp ref {L.cli} list): remove it from the job "
                            f"(fp job {L.cli} <sid> ref {job['id']} remove {rid})")
            continue
        f = fp.abs_path(L, e.get("path") or "")
        kind = e.get("kind") or EXT_KIND.get(f.suffix.lower())
        ent = {"id": rid, "path": e.get("path"), "role": role, "tags": list(e.get("tags") or []),
               "about": e.get("about") or "", "label": None, "at_s": r.get("at_s"), "sha1": None,
               "kind": kind, "file": f}
        if not f.is_file():
            problems.append(f"{rid} is missing on disk: {e.get('path')}")
        else:
            ent["sha1"] = sha_of(L, f)
        want = ("image" if role in IMAGE_ROLES else "video" if role in VIDEO_ROLES
                else "audio" if role in AUDIO_ROLES else None)
        if want is None:
            problems.append(f"{rid} has the unknown role {role!r}: use one of "
                            f"{', '.join(IMAGE_ROLES + VIDEO_ROLES + AUDIO_ROLES)}")
        elif kind != want:
            article = "an" if want[0] in "aeiou" else "a"
            problems.append(f"role {role} needs {article} {want}: {rid} is {kind or 'of unknown kind'} ({e.get('path')})")
        out.append(ent)
    return out


def public(ent: dict) -> dict:
    return {k: ent[k] for k in ("id", "path", "role", "tags", "about", "label", "at_s", "sha1")}


def clip_video(L, job: dict, problems: list[str]) -> dict | None:
    """The job clip (cut from a blockout) or the job's input video, as the guide; None when the job has neither."""
    clip = job.get("clip") or {}
    stored = clip.get("path") or (job.get("inputs") or {}).get("video")
    if not stored:
        return None
    f = fp.abs_path(L, stored)
    g = {"path": stored, "source": "clip" if clip.get("path") else "inputs.video", "label": None, "sha1": None}
    if not f.is_file():
        problems.append(f"the guide video {stored} is missing on disk")
        return g
    g["sha1"] = sha_of(L, f)
    if clip.get("path") and clip.get("sha1") and clip["sha1"] != g["sha1"]:
        problems.append(f"the job clip {stored} changed since the job was added: cut a new job from the blockout")
    return g


# --------------------------------------------------------------------------- seedance
def seedance_quality(job: dict) -> str:
    q = job.get("quality")
    return q if q in SEEDANCE_QUALITIES else SEEDANCE_RESOLUTION


def quality_choices(target: str) -> list[tuple[str, str]]:
    """What a paid job's quality can be, in words: [(value, words)]."""
    if target == "happywan":
        return [(q, hw.quality_words(q)) for q in hw.QUALITIES]
    return [(q, f"{'A preview, ' if draft else ''}{res}: ${SEEDANCE_RATES[res][0]:.2f} a second") for q, (res, draft) in SEEDANCE_QUALITIES.items()]


def aspect_of(L, job: dict) -> str:
    """The picture shape a paid job asks for: its own, else HappyWan's is the world's and Seedance's 16:9."""
    world = (L.data.get("format") or {}).get("aspect") if job_target(job) == "happywan" else None
    return job.get("aspect") or world or SEEDANCE_ASPECT


def settings_view(L, job: dict) -> dict:
    """What a job's model can be set to beside its length and pictures, as it stands: {quality: {now, res, choices}, aspect:
    {now, choices}, sound} of a paid one, {h3: {size, steps, seed, final, loras, chain}} of a local one; {} for the rest."""
    t = job_target(job)
    if t in SETTINGS:
        now_ = hw.quality_of(job) if t == "happywan" else seedance_quality(job)
        res = hw.QUALITIES[now_][1] if t == "happywan" else SEEDANCE_QUALITIES[now_][0]
        return {"quality": {"now": now_, "res": res, "choices": [list(x) for x in quality_choices(t)]},
                "aspect": {"now": aspect_of(L, job), "choices": list(SETTINGS[t]["aspect"])}, "sound": job.get("sound", True)}
    if t != "h3":
        return {}
    h3, sc = job.get("h3") or {}, fp.job_scene(L.data, job) or {}
    chain = (h3.get("continuity") or (sc.get("motion") or {}).get("mode")) == "chain"
    w, h = LT_SIZE if chain else H3_SIZE
    final = bool(h3.get("final"))
    return {"h3": {"size": f"{h3.get('width') or w}x{h3.get('height') or h}", "steps": h3.get("steps") or (LT_STEPS if chain else H3_STEPS[final]),
                   "steps_set": bool(h3.get("steps")), "seed": h3.get("seed"), "final": final, "loras": h3.get("loras") or [], "chain": chain}}


def seedance_price(duration: int, with_video: bool = True, res: str = SEEDANCE_RESOLUTION) -> dict:
    """The runner's own rule (seedance_http.py seedance_price) at a job's size. With a reference video, which the runner
    requires to be as long as the output: billed = video seconds + output seconds at the video rate. With none (a job
    with no guide): the output seconds at the no-video rate. The runner re-checks it."""
    rate = SEEDANCE_RATES[res][with_video]
    if not with_video:
        return {"rate_per_s": rate, "billed_seconds": duration, "usd": round(duration * rate, 2),
                "basis": f"seedance_http.py seedance_price: {res} with no video input, output seconds only"}
    secs = duration * 2
    return {"rate_per_s": rate, "billed_seconds": secs, "usd": round(secs * rate, 2),
            "basis": f"seedance_http.py seedance_price: {res} with video inputs, input + output seconds; the reference "
                     "video is as long as the output (the runner checks both)"}


def paid_files(L, sc: dict, job: dict, pkg: dict, refs: list[dict], problems: list[str], model: str, label) -> tuple[list, list, list]:
    """What a paid model is sent, in the order it is sent: (pictures, videos, sounds), each with the name its prompt calls it by.
    label: that name, from the kind and the number."""
    for e in refs:
        if e["role"] in H3_ONLY_ROLES:
            held = "a picture held at a set time" if e["role"] == "anchor" else f"a {e['role']} picture"
            problems.append(f"{model} does not take {held}: use {e['id']} as a character, location, look or prop "
                            f"picture, or remove it (fp job {L.cli} {sc['id']} ref {job['id']} remove {e['id']})")
    images = [e for e in refs if e["role"] in PICTURE_ROLES]
    guide_refs = [e for e in refs if e["role"] in VIDEO_ROLES]
    audios = [e for e in refs if e["role"] in AUDIO_ROLES]
    guide = clip_video(L, job, problems)
    videos = ([guide] if guide else []) + guide_refs
    for kind, sent in (("image", images), ("video", videos), ("audio", audios)):
        for i, e in enumerate(sent, 1):
            e["label"] = label(kind, i)
    pkg["guide"] = guide or (public(guide_refs[0]) if guide_refs else None)  # None: a job with no guide video
    pkg["audio"] = [public(e) for e in audios]
    return images, videos, audios


def compile_seedance(L, sc: dict, job: dict, pkg: dict, refs: list[dict], problems: list[str]) -> None:
    jid, jdir = job["id"], job_dir(L, job)
    images, videos, audios = paid_files(L, sc, job, pkg, refs, problems, "Seedance",  # pipelines/film/06-seedance/prompt.md hard rule 1
                                        lambda kind, n: f"{kind}_{n}")
    d = job.get("duration_s")
    if not (isinstance(d, (int, float)) and float(d).is_integer() and int(d) in SEEDANCE_DURATIONS):
        problems.append(f"a Seedance take is 4 to 30 seconds long, in whole seconds: this job "
                        f"{f'is {d} s' if d is not None else 'has no length yet'} "
                        f"(fp job {L.cli} {sc['id']} set {jid} --duration S)")

    jj, written = jdir / "job.json", read_job_json(L, job)
    if written is not None and by_hand(written):
        pkg["job_json"] = {"path": rel_to(Path(L.dir), jj), "by": "hand", "spec": None,
                           "note": "job.json is hand-written: the runner sends its lists, and the package leaves it "
                                   "as it is"}
        if job.get("refs"):
            problems.append(f"the job's references would not be sent: a paid take sends the files that jobs/{jid}/job.json, "
                            f"written by hand, names. Move that file out of the folder, or clear the job's references "
                            f"(fp job {L.cli} {sc['id']} ref {jid} clear)")
        return
    if job.get("route") != SEEDANCE_ROUTE:
        problems.append(f"Seedance runs over the route {SEEDANCE_ROUTE}: this job's route is {job.get('route') or 'not set'} "
                        f"(fp job {L.cli} {sc['id']} set {jid} --route {SEEDANCE_ROUTE})")
    counts = {"image": len(images), "video": len(videos), "audio": len(audios)}
    if counts["image"] < 1:
        problems.append("Seedance needs at least one reference picture: a character, a location, a look or a prop")
    for k, mx in SEEDANCE_MAX.items():
        if counts[k] > mx:
            problems.append(f"Seedance takes at most {mx} {FILE_WORDS[k]}s: this job has {counts[k]} (seedance_http.py)")
    if sum(counts.values()) > SEEDANCE_MAX_FILES:
        problems.append(f"Seedance takes at most {SEEDANCE_MAX_FILES} files in all: this job has "
                        f"{sum(counts.values())}")
    prompt, (res, draft) = pkg.get("prompt"), SEEDANCE_QUALITIES[seedance_quality(job)]
    inputs = {"prompt_file": rel_to(jdir, fp.abs_path(L, prompt["path"])) if prompt else "prompt.txt",
              "duration": int(d) if isinstance(d, (int, float)) else d,
              "resolution": res, "aspect_ratio": aspect_of(L, job), "generate_audio": job.get("sound", True), **({"draft": True} if draft else {}),
              "reference_images": [rel_to(jdir, e["file"]) for e in images],
              "reference_videos": [rel_to(jdir, fp.abs_path(L, v["path"])) for v in videos],
              "reference_audios": [rel_to(jdir, e["file"]) for e in audios]}
    spec = {"name": f"{L.data.get('project')} {sc['id']} {jid}", "route": SEEDANCE_ROUTE, "model": SEEDANCE_MODEL,
            "fal_model": SEEDANCE_FAL_MODEL, "inputs": inputs,
            "price": seedance_price(inputs["duration"], bool(videos), res) if isinstance(inputs["duration"], int) else None,
            "written_by": WRITTEN_BY, "package": PACKAGE}
    pkg["job_json"] = {"path": rel_to(Path(L.dir), jj), "by": "model", "spec": spec,
                       "note": "model-driven: written from the ledger"}


# --------------------------------------------------------------------------- happywan
def compile_happywan(L, sc: dict, job: dict, pkg: dict, refs: list[dict], problems: list[str]) -> None:
    jid, jdir, quality = job["id"], job_dir(L, job), hw.quality_of(job)
    images, videos, audios = paid_files(L, sc, job, pkg, refs, problems, "HappyWan", hw.name)
    d = job.get("duration_s")
    timed = isinstance(d, (int, float)) and float(d).is_integer() and int(d) in hw.DURATIONS
    if not timed:
        problems.append(f"a HappyWan take is {hw.DURATIONS[0]} to {hw.DURATIONS[-1]} seconds long, in whole seconds: this job "
                        f"{f'is {d} s' if d is not None else 'has no length yet'} "
                        f"(fp job {L.cli} {sc['id']} set {jid} --duration S)")
    written = read_job_json(L, job)
    if written is not None and by_hand(written):
        problems.append(f"jobs/{jid}/job.json was written by hand, and a paid take sends what that file says: move it out of the "
                        f"folder, and it is written from this job")
        return
    counts = {"image": len(images), "video": len(videos), "audio": len(audios)}
    problems += [f"HappyWan takes at most {mx} {FILE_WORDS[k]}s: this job has {counts[k]} (happywan.py)"
                 for k, mx in hw.MAX.items() if counts[k] > mx]
    aspect = aspect_of(L, job)
    if aspect not in hw.ASPECTS:
        problems.append(f"HappyWan does not make pictures of {aspect}: it makes {', '.join(hw.ASPECTS)}")
    prompt, (route, res) = pkg.get("prompt"), hw.QUALITIES[quality]
    inputs = {"prompt_file": rel_to(jdir, fp.abs_path(L, prompt["path"])) if prompt else "prompt.txt",
              "duration": int(d) if isinstance(d, (int, float)) else d,
              "resolution": res, "aspect_ratio": aspect, "generate_audio": job.get("sound", True),
              "reference_images": [rel_to(jdir, e["file"]) for e in images],
              "reference_videos": [rel_to(jdir, fp.abs_path(L, v["path"])) for v in videos],
              "reference_audios": [rel_to(jdir, e["file"]) for e in audios]}
    spec = {"name": f"{L.data.get('project')} {sc['id']} {jid}", "route": route, "model": hw.MODELS[route], "inputs": inputs,
            "price": hw.price(route, res, int(d), int(d) if videos else 0) if timed else None,  # the runner holds the guide to the length
            "written_by": WRITTEN_BY, "package": PACKAGE}
    pkg["job_json"] = {"path": rel_to(Path(L.dir), jdir / "job.json"), "by": "model", "spec": spec,
                       "note": "model-driven: written from the ledger"}


# --------------------------------------------------------------------------- h3
def find_take_ref(data, ref: str) -> bool:
    return cut.take_ref(data, ref) is not None


BLOCK = re.compile(r"^\s*\[(header|footer|segment\s+(\d+))\]\s*$", re.I)
PANEL_TAG = re.compile(r"[@#]panel(\d+)")


def prompt_blocks(text: str) -> tuple[dict, list[str]]:
    """A chain's prompt file: a line [header], a line [footer], lines [segment 1] .. [segment N], each followed by its
    text. Returns ({"header": str, "footer": str, 1: str, 2: str, ...}, problems)."""
    blocks: dict = {}
    problems: list[str] = []
    key, stray = None, False
    for line in text.splitlines():
        m = BLOCK.match(line)
        if m:
            key = int(m.group(2)) if m.group(2) else m.group(1).lower()
            if key in blocks:
                problems.append(f"the prompt has the block [{m.group(1).lower()}] twice: keep one")
            blocks[key] = []
        elif key is None:
            stray = stray or bool(line.strip())
        else:
            blocks[key].append(line)
    if stray:
        problems.append("the prompt has text before its first block: start it with a line [header]")
    return {k: "\n".join(v).strip() for k, v in blocks.items()}, problems


def compile_chain(L, sc: dict, job: dict, pkg: dict, refs: list[dict], problems: list[str]) -> None:
    """One continuous take through the long-take runner: its spec, checked as the runner's load_spec and
    pipelines/long-take/procedure.md's spec rules check it, so the runner never refuses what compiled clean."""
    jid, sid = job["id"], sc["id"]
    setp, segp = f"fp job {L.cli} {sid} set {jid}", f"fp job {L.cli} {sid} segment {jid}"
    h3 = job.get("h3") or {}  # nothing set: the runner's defaults
    cont = pkg["continuity"]
    for e in refs:
        problems.append(f"a chained take sends only its segments' panels: {e['id']} would not be sent, remove it "
                        f"(fp job {L.cli} {sid} ref {jid} remove {e['id']})")
    def given(key, default):
        return default if h3.get(key) is None else h3[key]
    w, h = given("width", LT_SIZE[0]), given("height", LT_SIZE[1])
    frames, steps = given("frames_per_segment", LT_FRAMES), given("steps", LT_STEPS)
    segs = h3.get("segments") if isinstance(h3.get("segments"), list) else []
    n = len(segs)
    if not LT_MIN <= n <= LT_MAX:
        problems.append(f"a chain has {LT_MIN} to {LT_MAX} segments, each with a panel and a seed: this job has {n} "
                        f"({segp} add --panel rNNN --seed N)")
    ok_size = isinstance(w, int) and isinstance(h, int) and not isinstance(w, bool) and not isinstance(h, bool) \
        and w % 32 == 0 and h % 32 == 0 and w >= LT_MIN_SIDE and h >= LT_MIN_SIDE
    if not ok_size:
        problems.append(f"a chain's width and height are multiples of 32, at least {LT_MIN_SIDE}: this job has {w}x{h} "
                        f"({setp} --h3-size WxH)")
    if not (isinstance(frames, int) and not isinstance(frames, bool) and frames % 17 == 5 and frames > 2 * LT_CARRY):
        problems.append(f"a segment is 209 frames, the proven length, or another count of 17k+5 above {2 * LT_CARRY}: "
                        f"this job has {frames} ({setp} --frames-per-segment 209)")
    if not (isinstance(steps, int) and not isinstance(steps, bool) and steps >= 1):
        problems.append(f"the steps are a whole number of 1 or more: this job has {steps} ({setp} --steps 20)")

    library = {e.get("id"): e for e in (L.data.get("library") or []) if isinstance(e, dict)}
    seg_out, panels = [], []
    for k, s in enumerate(segs, 1):
        s = s if isinstance(s, dict) else {}
        rid, seed = s.get("panel"), s.get("seed")
        e = library.get(rid)
        out = {"panel": rid, "seed": seed, "path": None, "sha1": None}
        seg_out.append(out)
        if not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
            problems.append(f"segment {k} needs a fixed seed, a whole number of 0 or more ({segp} set {k} --seed N)")
        if e is None:
            problems.append(f"segment {k} names {rid or 'no panel'}, which is not in the project library "
                            f"({segp} set {k} --panel rNNN)")
            panels.append(None)
            continue
        f = fp.abs_path(L, e.get("path") or "")
        out["path"] = e.get("path")
        kind = e.get("kind") or EXT_KIND.get(f.suffix.lower())
        if kind != "image":
            problems.append(f"segment {k}'s panel {rid} is {kind or 'of unknown kind'}, not a picture "
                            f"({segp} set {k} --panel rNNN)")
        if not f.is_file():
            problems.append(f"segment {k}'s panel {rid} is missing on disk: {e.get('path')}")
            panels.append(None)
            continue
        out["sha1"] = sha_of(L, f)
        panels.append(f)
        size = picture_size(f) if kind == "image" else None
        if kind == "image" and size is None:
            problems.append(f"segment {k}'s panel {rid} is not a PNG or JPEG whose size can be read: save it as PNG")
        elif size and ok_size and abs((size[0] / size[1]) / (w / h) - 1) > ASPECT_TOL:
            problems.append(f"segment {k}'s panel {rid} is {size[0]}x{size[1]} and the take {w}x{h}: the "
                            f"panel would be cropped. Crop it to the take's shape yourself, or change "
                            f"the take's size ({setp} --h3-size WxH)")

    text, blocks = "", {}
    if pkg.get("prompt") and pkg["prompt"].get("sha1"):
        try:
            text = files_.text(files_.named(L.dir, pkg["prompt"]["path"]))
        except (OSError, UnicodeDecodeError):
            problems.append(f"the prompt {pkg['prompt']['path']} does not read as UTF-8 text")
        blocks, bp = prompt_blocks(text)
        problems += bp
        for name in ("header", "footer"):
            if not blocks.get(name):
                problems.append(f"the prompt has no {name} text: add a line [{name}] and the {name} under it "
                                f"(as a new prompt version)")
            elif PANEL_TAG.search(blocks[name]):
                problems.append(f"the prompt's {name} names a panel; it is shared by every segment, so a panel is "
                                f"named only in its own segment")
        for k in range(1, n + 1):
            body = blocks.get(k)
            if not body:
                problems.append(f"the prompt has no text for segment {k}: add a line [segment {k}] and its beats")
                continue
            if "#panel" in body.lower():
                problems.append(f"segment {k} writes #panel; a panel is named @panel{k}")
            other = sorted({int(x) for x in re.findall(r"@panel(\d+)", body)} - {k})
            if other:
                problems.append(f"segment {k} names @panel{', @panel'.join(map(str, other))}; a segment names only "
                                f"its own panel, @panel{k}")
        extra = sorted(k for k in blocks if isinstance(k, int) and not 1 <= k <= n)
        if extra:
            problems.append(f"the prompt has text for segment {', '.join(map(str, extra))}, which the job does not "
                            f"have: add the segment or remove the block")
        if "REPLACE:" in text:
            problems.append("the prompt still has REPLACE: placeholders: write the words in")

    delivered = frames + (n - 1) * (frames - LT_CARRY) if isinstance(frames, int) and n else None
    run_name = re.sub(r"[^A-Za-z0-9_-]", "_", f"{L.data.get('project')}_{jid}")[:70]
    spec = {"run_name": run_name, "scene_count": n, "width": w, "height": h, "frames_per_scene": frames,
            "steps": steps, "header": blocks.get("header", ""), "footer": blocks.get("footer", ""),
            "scenes": [{"panel": fp.posix(p) if p else None, "seed": s["seed"], "beat": blocks.get(k, "")}
                       for k, (s, p) in enumerate(zip(seg_out, panels), 1)],
            "generated_by": WRITTEN_BY, "package": PACKAGE}
    cont.update({"built": True, "segments": seg_out, "spec": spec,
                 "spec_path": rel_to(Path(L.dir), job_dir(L, job) / LT_SPEC),
                 "delivered_frames": delivered,
                 "length_s": round(delivered / H3_FPS, 2) if delivered else None,
                 "joins_s": [round((frames + j * (frames - LT_CARRY)) / H3_FPS, 2) for j in range(n - 1)]
                 if delivered else []})
    pkg["h3"] = {"mode": "chain", "width": w, "height": h, "final": None, "steps": steps, "frames": frames,
                 "duration_s": job.get("duration_s"), "args": [], "runner": LT_RUNNER}


def mode_from(refs: list[dict]) -> str:
    """The mode of a job that names none, from the pictures it sends: there is one that takes them."""
    roles = {e["role"] for e in refs}
    if "first" in roles or "last" in roles:
        return "fl2v" if "last" in roles else "i2v"
    return "ref2v" if roles & set(PICTURE_ROLES) else "t2v"


def compile_h3(L, sc: dict, job: dict, pkg: dict, refs: list[dict], problems: list[str]) -> None:
    jid, sid = job["id"], sc["id"]
    setp = f"fp job {L.cli} {sid} set {jid}"
    ways = "it works " + ", ".join(list(H3_MODES.values())[:-1]) + " or " + list(H3_MODES.values())[-1]
    h3 = job.get("h3")
    motion = (sc.get("motion") or {}).get("mode") or "none"
    cont = ((h3 or {}).get("continuity") or motion)
    ctx_from = (h3 or {}).get("context_from")
    pkg["continuity"] = {"mode": cont, "context_from": ctx_from, "segments": (h3 or {}).get("segments"),
                         "built": cont == "none"}
    if ctx_from and not find_take_ref(L.data, ctx_from):
        problems.append(f"the take this job carries on from does not exist: {ctx_from} ({setp} --context-from JID/N)")
    if cont == "context":
        problems.append(f"carrying on from an earlier take's frames is not built: H3 takes stills only ({H3_STUDIO}). For "
                        f"one long take, make it one chained job ({setp} --continuity chain); to carry on from a still, "
                        "add the earlier take's last frame to the library and use it as the first picture")
    elif cont == "chain":
        compile_chain(L, sc, job, pkg, refs, problems)
        return
    elif cont != "none":
        problems.append(f"the continuity {cont!r} is not known: it is none, context or chain ({setp} --continuity none)")

    for e in refs:
        if e["role"] == "guide":
            problems.append(f"H3 takes no guide video: {e['id']} would not be sent (a guided local run is {GEIRU})")
        elif e["role"] == "voice":
            problems.append(f"H3 takes no voice reference: {e['id']} would not be sent. It takes one soundtrack, as music "
                            f"or sound")
        elif e["role"] == "panel":
            problems.append(f"{e['id']} is a panel, which only a chained take uses, one for each segment "
                            f"(fp job {L.cli} {sid} segment {jid} add --panel {e['id']}): change what it is used as, or "
                            f"remove it")
    h3 = h3 or {}
    mode = h3.get("mode") or mode_from(refs)
    w = h3.get("width") or H3_SIZE[0]
    h = h3.get("height") or H3_SIZE[1]
    final = bool(h3.get("final"))
    d = job.get("duration_s")
    info = {"mode": mode, "width": None, "height": None, "final": final, "steps": h3.get("steps") or H3_STEPS[final], "frames": None,
            "duration_s": d, "args": [], **{k: h3[k] for k in ("seed", "loras") if h3.get(k) not in (None, [])}}
    pkg["h3"] = info
    if mode not in tuple(H3_MODES):
        problems.append(f"H3 has not been told how to use this job's pictures: {ways}"
                        f"{f'; {mode} is none of them' if mode else ''} ({setp} --h3-mode {'|'.join(H3_MODES)})")
        return
    try:
        sw, sh = (int(w) // H3_SNAP) * H3_SNAP, (int(h) // H3_SNAP) * H3_SNAP
    except (TypeError, ValueError):
        sw = sh = 0
    if sw < H3_SNAP or sh < H3_SNAP:
        problems.append(f"the H3 size {w}x{h} is too small: at least {H3_SNAP} px a side ({setp} --h3-size WxH)")
    info["width"], info["height"] = sw, sh
    frames = None
    if not isinstance(d, (int, float)) or d <= 0:
        problems.append(f"this job has no length yet ({setp} --duration S)")
    elif d > H3_MAX_SINGLE_S:
        problems.append(f"{num_text(d)} s is too long for one H3 take, which is {H3_MAX_SINGLE_S} s at most: shorten it, "
                        f"split it into jobs, or make it one long take, a chain ({H3_STUDIO})")
    else:
        frames = h3_frames(d)
        info["frames"] = frames

    by_role: dict[str, list[dict]] = {}
    for e in refs:
        by_role.setdefault(e["role"], []).append(e)
    firsts, lasts = by_role.get("first", []), by_role.get("last", [])
    pictures = [e for e in refs if e["role"] in PICTURE_ROLES]
    anchors = by_role.get("anchor", [])
    sound = [e for e in refs if e["role"] in ("music", "sound")]
    works = f"H3 is set to work {H3_MODES[mode]}"
    if len(firsts) > 1 or len(lasts) > 1:
        problems.append("H3 takes one first and one last picture at most")
    if mode == "i2v" and (len(firsts) != 1 or lasts):
        problems.append(f"{works}: it needs one first picture and no last picture")
    if mode == "fl2v" and (len(firsts) != 1 or len(lasts) != 1):
        problems.append(f"{works}: it needs one of each")
    if mode == "t2v" and (firsts or lasts):
        problems.append(f"{works}, so the first and last pictures would not be sent: set H3 to work from them, or remove "
                        f"them")
    if mode == "ref2v":
        if not pictures:
            problems.append(f"{works}: it needs at least one, of a character, a location, a look or a prop")
        if firsts or lasts or anchors or sound:
            problems.append(f"{works}: it then takes no first or last picture, none held at a set time, and no soundtrack "
                            f"({H3_STUDIO})")
    elif pictures:
        problems.append(f"{works}, so its reference pictures would not be sent ({', '.join(e['id'] for e in pictures)}): "
                        f"set H3 to work from reference pictures, or remove them")
    if len(sound) > 1:
        problems.append(f"H3 takes one soundtrack: {' and '.join(e['id'] for e in sound)} are all sound, keep one")

    args = ["--prompt-file", str(fp.abs_path(L, pkg["prompt"]["path"])) if pkg.get("prompt") else "",
            "--duration", num_text(d) if isinstance(d, (int, float)) else "", "--width", str(sw), "--height", str(sh)]
    if mode == "ref2v":
        for i, e in enumerate(pictures, 1):
            e["label"] = f"Picture {i}"  # scripts/h3_studio.py: <Picture N> = Nth --ref
            args += ["--ref", str(e["file"])]
    else:
        if firsts and mode in ("i2v", "fl2v"):
            firsts[0]["label"] = "first"
            args += ["--first", str(firsts[0]["file"])]
            size = png_size(firsts[0]["file"])
            if size and sw and sh and abs(size[0] / size[1] - sw / sh) > ASPECT_TOL * (sw / sh):
                problems.append(f"the first picture {firsts[0]['id']} is {size[0]}x{size[1]} and the take {sw}x{sh}: "
                                f"H3 would stretch the picture (_shared/models/h3/modes-anchors.md). Give the take the "
                                f"picture's shape, or crop the picture ({setp} --h3-size WxH)")
        if lasts and mode == "fl2v":
            lasts[0]["label"] = "last"
            args += ["--last", str(lasts[0]["file"])]
        for e in anchors:
            if e.get("at_s") is None:
                problems.append(f"{e['id']} is held at a set time, and no time is set "
                                f"(fp job {L.cli} {sid} ref {jid} add {e['id']} --role anchor --at SEC)")
                continue
            frame = round(float(e["at_s"]) * H3_FPS)
            e["label"] = f"anchor@f{frame}"
            if frames is not None and not 0 <= frame < frames:
                problems.append(f"{e['id']} is held at {num_text(e['at_s'])} s, past the end of the take "
                                f"(frame {frame} of 0..{frames - 1}, {H3_STUDIO})")
            args += ["--anchor", f"{e['file']}@{frame}"]
        if sound:
            sound[0]["label"] = "soundtrack"
            args += ["--audio", str(sound[0]["file"])]
    if final:
        args.append("--final")
    if h3.get("steps"):
        args += ["--steps", str(h3["steps"])]
    if h3.get("seed") is not None:
        args += ["--seed", str(h3["seed"])]
    for x in h3.get("loras") or []:
        file = Path(fp.COMFY_HOME) / "models" / "loras" / x["lora"]
        if not file.is_file():
            problems.append(f"the LoRA {file.stem} is not on this PC any more: take it off the run ({setp} --h3-loras JSON)")
        args += ["--lora", f"{x['lora'].replace('/', os.sep)}:{num_text(x['strength'])}"]
    info["args"] = args
    pkg["audio"] = [public(e) for e in sound]


# --------------------------------------------------------------------------- the adapters
def hand_problems(L, job: dict, hand: dict) -> list[str]:
    """What a paid run refuses in a hand-written job.json; its length is compile_seedance's to say."""
    where = f"jobs/{job['id']}/job.json"
    if not hand["reads"]:
        return [f"{where} was written by hand and does not read, so what a take would send cannot be told"]
    out, count = [], {k: sum(kind == k for kind, _ in hand["files"]) for k in SEEDANCE_MAX}
    if hand["route"] in KLING_ROUTES:
        out.append(f"{where} names the route {hand['route']}, which makes the take with Kling 4.0, not Seedance")
    elif hand["route"] in tuple(hw.MODELS):
        out.append(f"{where} names the route {hand['route']}, which makes the take with HappyWan, not Seedance")
    elif hand["route"] != SEEDANCE_ROUTE:
        out.append(f"{where} names {'the route ' + str(hand['route']) if hand['route'] else 'no route'}: Seedance runs over "
                   f"{SEEDANCE_ROUTE}")
    if not count["image"]:
        out.append(f"{where} names no picture: Seedance needs at least one")
    out += [f"Seedance takes at most {mx} {FILE_WORDS[k]}s: {where} names {count[k]}"
            for k, mx in SEEDANCE_MAX.items() if count[k] > mx]
    if len(hand["files"]) > SEEDANCE_MAX_FILES:
        out.append(f"Seedance takes at most {SEEDANCE_MAX_FILES} files in all: {where} names {len(hand['files'])}")
    return out + [f"{fp.store_path(L, f)} is missing on disk, and {where} sends it" for _, f in hand["files"] if not f.is_file()]


def hand_asks(hand: dict) -> str:
    return ", ".join((f"{num_text(hand['seconds'])} s" if hand["seconds"] is not None else "no length", str(hand["res"])))


def guide_of(job: dict) -> str | None:
    return (job.get("clip") or {}).get("path") or (job.get("inputs") or {}).get("video")


def seedance_leaves(L, job: dict, hand: dict | None) -> list[str]:
    h3, out, guide = job.get("h3") or {}, [], guide_of(job)
    if h3.get("continuity") == "chain" and h3.get("segments"):
        out.append(f"the chain: its {len(h3['segments'])} segments with their panels")
    if h3.get("width") and h3.get("height"):
        makes = str(hand["res"]) if hand else f"{SEEDANCE_QUALITIES[seedance_quality(job)][0]}, {job.get('aspect') or SEEDANCE_ASPECT}"
        out.append(f"the size {h3['width']}x{h3['height']}: Seedance makes {makes}")
    if guide and hand and hand["reads"] and fp.abs_path(L, guide).resolve() not in [f for _, f in hand["files"]]:
        out.append(f"the guide video {guide}: jobs/{job['id']}/job.json, written by hand, does not name it")
    return out


def happywan_leaves(L, job: dict, hand: dict | None) -> list[str]:
    h3, out = job.get("h3") or {}, []
    if h3.get("continuity") == "chain" and h3.get("segments"):
        out.append(f"the chain: its {len(h3['segments'])} segments with their panels")
    if h3.get("width") and h3.get("height"):
        out.append(f"the size {h3['width']}x{h3['height']}: HappyWan makes {hw.QUALITIES[hw.quality_of(job)][1]}, the job's quality")
    return out


def h3_leaves(L, job: dict, hand: dict | None) -> list[str]:
    guide = guide_of(job)
    out = [f"the guide video {guide}"] if guide else []
    if hand is None:
        return out
    library = {e.get("id"): e for e in L.data.get("library") or []}
    own = [guide, *((library.get(r.get("ref")) or {}).get("path") for r in job.get("refs") or [])]
    said = {fp.abs_path(L, x).resolve() for x in own if x}
    return out + [f"what the job.json written by hand asks for ({hand_asks(hand)}): H3 works from the job's own length "
                  f"and references"] + [f"the {FILE_WORDS[k]} {fp.store_path(L, f)}, which only that file names"
                                        for k, f in dict.fromkeys(hand["files"]) if f not in said]


# target -> (compile: the job into this model's package, with what the model refuses as problems;
#            leaves: what the job, or its hand-written job.json, holds that this model is not sent, where the compile
#            counts it as no problem)
ADAPTERS = {"seedance": (compile_seedance, seedance_leaves), "h3": (compile_h3, h3_leaves),
            "happywan": (compile_happywan, happywan_leaves)}


# --------------------------------------------------------------------------- the prompt check
def sent_prompt(L, job: dict, inputs: dict, text: str | None, v: str | None) -> tuple[str | None, str | None]:
    """(the text of the prompt file a hand-written job.json names, how to call it): the current version when it is that
    file, else the file by its path in the project (text None: it does not read, or lies outside the project)."""
    named = inputs.get("prompt_file")
    at = files_.named(L.dir, named if isinstance(named, str) and named else "prompt.txt", job_dir(L, job))
    cur = fp.current(fp.slot("job", job, "prompt"))
    if cur and at.file == files_.named(L.dir, cur["path"]).file:
        return text, v
    try:
        return files_.text(at), at.stored
    except files_.Outside:
        return None, "the file job.json names, outside the project"
    except (OSError, ValueError):
        return None, at.stored


def prompt_check(L, job: dict, pkg: dict | None, words: str | None = None) -> dict | None:
    """The job's current prompt against the grammar of its route and the director's prompt laws (prompt_lint.py holds
    both): {"v", "rows": [{"id", "law", "state": ok | broken | other, "why", "hits": [{"line", "words", "says"}],
    "read", "gate"}], "broken": n, "grammar": whose rules the gate rows are, or None}. gate: what is broken there stands beside
    Start; every other row is a law of the director's. None:
    no prompt to read. pkg: the job's compiled package (None when it does not compile): what it sends is what the
    runner checks the prompt with. With a hand-written job.json v is the prompt file it names, when that is not the
    current version's. words: a text of the director's that is not saved yet, checked in its place. "gone", with no rows: the prompt is there in the ledger and its file does not read."""
    text, v = fp.prompt_text(L, job) if words is None else (words, None)
    target, seconds, rows, pkg = job_target(job), job.get("duration_s"), [], pkg or {}
    number = lambda x: float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None
    inputs = None
    if target in RUN_ROUTES:
        jj = pkg.get("job_json") or {}
        inputs = (jj.get("spec") or {}).get("inputs")
        if jj.get("by") == "hand":  # the runner sends a hand-written job.json's own lists and its own prompt file
            try:
                inputs = json.loads((job_dir(L, job) / "job.json").read_text(encoding="utf-8"))["inputs"]
            except (OSError, ValueError, KeyError, TypeError):
                inputs = None
            if isinstance(inputs, dict) and words is None:
                text, v = sent_prompt(L, job, inputs, text, v)
    if text is None:
        return {"v": v, "rows": [], "broken": 0, "gone": True} if v else None
    music, grammar = any(r.get("role") == "music" for r in job.get("refs") or []), None
    if isinstance(inputs, dict):
        seconds = inputs.get("duration", seconds)
        sent = [len(x) if isinstance(x, list) else 0 for x in (inputs.get(f"reference_{k}s") for k in ("image", "video", "audio"))]
    if target == "happywan":
        grammar = happywan_lint.GRAMMAR
        if isinstance(inputs, dict):
            rows += [{**r, "gate": True} for r in happywan_lint.rows(text, *sent, number(seconds), music)]
    elif target == "seedance":
        grammar = "the Seedance grammar"
        checks = [("the Seedance grammar", None, ["not checked: what the job sends could not be read"])]
        if isinstance(inputs, dict):
            checks = prompt_lint.lint(text, *sent, number(seconds),
                                      conceit=prompt_lint.job_conceit(job_dir(L, job)))["checks"]
        for i, (name, ok, said) in enumerate(checks):
            rows.append({"id": f"grammar-{i}", "law": name[:1].upper() + name[1:], "gate": True, "read": None,
                         "state": "other" if ok is None else "ok" if ok else "broken",
                         "why": said[0] if ok is None else None,
                         "hits": [] if ok is None else [
                             {"line": x.lines[0], "words": None, "says": re.sub(r" \(line \d+\)$", "", x)} for x in said]})
    elif (pkg.get("continuity") or {}).get("mode") == "chain":  # a chain's times are each segment's own
        frames = (pkg["continuity"].get("spec") or {}).get("frames_per_scene")
        seconds = frames / H3_FPS if number(frames) else None
    known = target if target in TARGETS else None
    rows = [{**r, "gate": False} for r in prompt_lint.laws(text, known, number(seconds), music)] + rows
    return {"v": v, "rows": rows, "broken": sum(r["state"] == "broken" for r in rows), "grammar": grammar}


def prompt_notices(check: dict | None) -> list[str]:
    """The check as sentences: one per broken law and line."""
    if check and check.get("gone"):
        return [f"prompt {check['v']} could not be checked: its file is gone or does not read."]
    return [f"prompt {check['v']}, {r['law']}: line {h['line']}, {h['says']}"
            for r in check["rows"] if r["state"] == "broken" for h in r["hits"]] if check else []


# --------------------------------------------------------------------------- the API
def compile(L, sc: dict, job: dict) -> tuple[dict, list[str]]:  # noqa: A001 (the contract's name)
    problems: list[str] = []
    if not job_dir_inside(L, job):
        problems.append(f"the job id {job.get('id')!r} does not name a folder inside the project's jobs/ folder: "
                        f"give the job a plain id (letters, digits, _ . -)")
    target = job_target(job)
    d = job.get("duration_s")
    pkg = {"schema": PACKAGE_SCHEMA, "project": L.data.get("project"), "scene": sc["id"], "job": job["id"],
           "target": target, "grade": job.get("grade") or "final", "duration_s": d, "prompt": None, "refs": [],
           "guide": None, "audio": [], "h3": None, "continuity": None, "compiled": fp.now(), "problems": problems}
    if target == fp.OWN:  # its takes are the director's own files: nothing is sent, and nothing is missing
        return pkg, problems
    if target not in TARGETS:
        problems.append(f"this job is aimed at {'no model' if target is None else f'{target}, which is not a model here'} "
                        f"(fp job {L.cli} {sc['id']} set {job['id']} --target {'|'.join(TARGETS)})")
        return pkg, problems
    pkg["prompt"] = prompt_part(L, sc, job, problems)
    refs = ref_entries(L, job, problems)
    ADAPTERS[target][0](L, sc, job, pkg, refs, problems)
    pkg["refs"] = [public(e) for e in refs]
    return pkg, problems


def aim(job: dict, target: str) -> dict:
    """The job as `fp job set --target` leaves it, but for its prompt: the one in use now is what a comparison reads."""
    aimed = {**copy.deepcopy(job), "target": target, "route": fp.aimed_route(job, target)}
    back = (aimed.get("kept") or {}).get(target) or {}
    for k in fp.SENT_WITH:
        aimed.pop(k, None)
        if k in back:
            aimed[k] = back[k]
    return aimed


def plain(L, sentence: str) -> str:
    """A problem without what only the terminal needs: the brackets that hold the fp command or a tool's file."""
    s = re.sub(r"\s*\((?:fp |[^()]*\.(?:py|md)\b)[^()]*\)", "", sentence.replace(f" {L.cli} ", " @ ")).strip()
    return s[:1].upper() + s[1:] if re.match(r"[a-z]+ ", s) else s  # an id or a path that begins it stays as it is


def money_said(L, job: dict, label: str, usd: float | None) -> list[str]:
    """What stands against paying for a take of this job at `usd`: its cap (as the cap check counts) and its film's
    budget. One sentence each; [] when neither is passed."""
    takes, out, money = fp.sibling("takes"), [], fp.money
    try:
        cap = takes.cap_for(takes.read_log(Path(L.dir)), job["id"])
        fp.off_ledger(L)  # reads what is paid for beside the ledger, once
        spent = fp.money_.cap_total(fp.money_.against_cap(L.data, L.outside, job["id"]))
        past = fp.over_by(spent + (usd or 0), cap)
        if past:
            out.append(f"A {label} take goes {money(past)} above the job's cap of {money(cap)} ({money(spent)} spent)."
                       if usd is not None else f"The job is {money(past)} above its cap of {money(cap)}.")
    except takes.UserError:
        out.append("The take log does not read, so the job's cap could not be checked.")
    b = fp.film_budget(L, job["id"], usd)
    now_ = fp.over_by(b["spent"], b["usd"]) if b else None
    if now_:
        out.append(f"The film {b['title'] or b['film']} is {money(now_)} over its budget of {money(b['usd'])}.")
    elif b and b["over"]:
        out.append(f"A {label} take puts the film {b['title'] or b['film']} {money(b['over'])} over its budget of "
                   f"{money(b['usd'])}.")
    return out


def count_said(n: int, shared: int) -> str:
    """How many problems the job has on one model, in a sentence."""
    if not n:
        return "No problem found in this job for it."
    both = "both models" if len(TARGETS) == 2 else "every model"
    alike = "" if not shared else f", on {both}" if shared == n else f", {shared} of them on {both}"
    return f"{n} problem{'s' if n > 1 else ''}{alike}."


def fits(L, sc: dict, job: dict, package: dict | None = None) -> list[dict]:
    """The one job against every model of TARGETS, nothing written: {target, label, kind, now: the job is aimed at it,
    set: the field that aims it there (None when now), cannot: what stands against a take on this model alone, shared: what
    stands against one on every model alike (the same list on each), problems: both, in the order the page lists them, said:
    their count in a sentence, leaves: what it is not sent, usd: a paid take's price (None: no price from here), prompt:
    {v, broken} or None, note: a hand-written job.json is what runs, money: what is over its cap or budget, uses: how H3
    will use the job's pictures, when the job does not say it itself, can: the model's capabilities}. package: the job's compile,
    when the caller has it: the files it read are not read again."""
    L = copy.copy(L)
    L.hashed = {fp.abs_path(L, x["path"]): x["sha1"] for x in package_files(package or {}) if x.get("path") and x.get("sha1")}
    cur, out, hand = job_target(job), [], hand_file(L, job)
    for t, row in TARGETS.items():
        aimed = job if t == cur else aim(job, t)
        file = hand if t == "seedance" else None  # what a run of it reads in place of the job's own fields
        d = aimed.get("duration_s") if not file else fp.num(file["seconds"]) if file["seconds"] is not None else None
        # a file that does not read has no length to judge: hand_problems says so, once
        pkg, problems = compile(L, sc, {**aimed, "duration_s": d if not file or file["reads"] else SEEDANCE_DURATIONS[0]})
        check = prompt_check(L, aimed, pkg)
        spec = (pkg.get("job_json") or {}).get("spec") or {}
        usd = file["usd"] if file else spec["price"]["usd"] if spec.get("price") and d in LENGTHS[t] else None
        out.append({"target": t, "label": row["label"], "kind": row["kind"], "now": t == cur, "set": None if t == cur else {"target": t},
                    "cannot": problems + (hand_problems(L, job, file) if file else []),
                    "leaves": ADAPTERS[t][1](L, job, hand), "usd": usd,
                    "prompt": check and {"v": check["v"], "broken": check["broken"]},
                    "note": f"This job's job.json was written by hand: a take sends what that file says ({hand_asks(file)})."
                    if file and file["reads"] else None,
                    "money": money_said(L, job, row["label"].split(" (")[0], usd) if row["kind"] == "paid" else [],
                    "uses": None if (aimed.get("h3") or {}).get("mode") else H3_MODES.get((pkg["h3"] or {}).get("mode")),
                    "can": row["can"]})
    alike = [p for p in out[0]["cannot"] if all(p in m["cannot"] for m in out)]
    for m in out:
        m["cannot"] = [plain(L, p) for p in m["cannot"] if p not in alike]
        m["shared"] = [plain(L, p) for p in alike]
        m["problems"] = m["shared"] + m["cannot"]
        m["said"] = count_said(len(m["problems"]), len(alike))
    return out


def package_files(pkg: dict) -> list[dict]:
    """Every file a compiled package names with its sha1."""
    lists = pkg.get("refs"), pkg.get("audio"), (pkg.get("continuity") or {}).get("segments")
    return [x for x in (pkg.get("prompt"), pkg.get("guide"), *(y for z in lists if isinstance(z, list) for y in z))
            if isinstance(x, dict)]


def fits_lines(models: list[dict]) -> list[str]:
    """fits as text (fp package --models)."""
    out = [f"{'both' if len(models) == 2 else 'all'} refuse: {p}" for p in models[0]["shared"]]
    for m in models:
        cost = ("no charge" if m["kind"] == "local" else "no price from here" if m["usd"] is None
                else f"about ${m['usd']:.2f} a take")
        out.append(f"{m['target']}: {m['label']}, {cost}" + (" (the job is aimed at it)" if m["now"] else ""))
        out += [f"  {m['said']}"] + [f"  {x}" for x in (m["note"], *m["money"]) if x]
        out += [f"  cannot: {p}" for p in m["cannot"]] + [f"  not sent: {x}" for x in m["leaves"]]
        if m["prompt"] and m["prompt"]["broken"]:
            out.append(f"  prompt {m['prompt']['v']}: {m['prompt']['broken']} rules broken for this model")
        out += [f"  {c['what'].lower()}: {c['says']}" for c in m["can"]]
    return out


def write_json(path: Path, obj: dict) -> None:
    """Written beside, then swapped whole (contract law 7)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    files_.swap_in(path, files_.as_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n"))


def write_package(L, sc: dict, job: dict) -> tuple[list[str], list[str]]:
    """package.json always; a paid model's job.json only when the job is model-driven and the package has no problem
    (a route, a count or a role the runner would not catch must not reach a paid runner's input)."""
    if not job_dir_inside(L, job):
        raise fp.UserError(f"job id {job.get('id')!r} does not name a folder inside {fp.posix(Path(L.dir) / 'jobs')}; "
                           f"nothing written")
    pkg, problems = compile(L, sc, job)
    jdir = job_dir(L, job)
    jj = pkg.get("job_json")
    write_jj = bool(pkg["target"] in RUN_ROUTES and jj and jj["by"] == "model" and not problems)
    if jj and jj["by"] == "model" and problems:
        jj["note"] = ("not written: the package has problems; a job.json already in the job folder is from an "
                      "earlier write")
    paths = []
    write_json(jdir / PACKAGE, pkg)
    paths.append(fp.posix(jdir / PACKAGE))
    if write_jj:
        write_json(jdir / "job.json", jj["spec"])
        paths.append(fp.posix(jdir / "job.json"))
    cont = pkg.get("continuity") or {}
    if pkg["target"] == "h3" and cont.get("mode") == "chain" and cont.get("spec"):
        write_json(jdir / LT_SPEC, cont["spec"])  # generated every time; the runner reads it, nobody edits it
        paths.append(fp.posix(jdir / LT_SPEC))
    return paths, problems
