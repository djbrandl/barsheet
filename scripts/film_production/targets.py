"""Film platform targets: the video models a job can be compiled for, and the compile (contract 4, Part 3).

    compile(L, sc, job) -> (package, problems)      pure: reads the ledger dict and the files' facts; no network,
                                                     no subprocess but ffprobe, once for the video a take continues
                                                     from; never raises on a bad model, it reports
    write_package(L, sc, job) -> (paths, problems)  writes jobs/<jid>/package.json; for a paid model, the runner's
                                                     job.json when the job is model-driven; for a chained h3 job,
                                                     the renderer's plan of it (longtake_spec.generated.json)
    fits(L, sc, job) -> [one dict per model]         pure: the same job compiled for every model of TARGETS

A model is a row of TARGETS (its facts and its capability table), an adapter in ADAPTERS, and its key in fp.TARGETS. A paid one
gets all three from its own file (core/paid.py lists them): one compile, compile_paid, serves every one of them.

A problem is a sentence in the director's words: what it means for the take, and what to change. What only the terminal
needs, the fp command that fixes it or the file a limit is from, stands apart in brackets, and the page leaves it out
(`plain`). Every H3 limit below names the file it comes from. Stages:
each paid model's `stage`, pipelines/film/07-h3-local/CONTEXT.md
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
from film_production import fp, guide_lint, h3_render, prompt_lint  # noqa: E402
from film_production.core import cut, files as files_, film_format, h3 as h3_, paid, shelf  # noqa: E402
from film_production.core.paid import PAID  # noqa: E402
from film_production.core.paid_model import FRAMING, KINDS, PICTURES as PICTURE_ROLES  # noqa: E402
from film_production.core.sends import PROVIDERS  # noqa: E402

PACKAGE = "package.json"
PACKAGE_SCHEMA = "film_package/v1"
WRITTEN_BY = "scripts/film_production/targets.py"  # marks a job.json this module wrote (model-driven)

VIDEO_ROLES = ("guide",)
AUDIO_ROLES = ("voice", "music", "sound")
H3_ONLY_ROLES = ("first", "last", "anchor", "panel")
IMAGE_ROLES = (*PICTURE_ROLES, FRAMING, *H3_ONLY_ROLES)
FILE_WORDS = {"image": "picture", "video": "video", "audio": "sound"}
EXT_KIND = {".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image", ".mp4": "video", ".mov": "video",
            ".wav": "audio", ".mp3": "audio", ".flac": "audio", ".ogg": "audio", ".m4a": "audio",
            ".md": "text", ".txt": "text"}

# --- H3 limits: what the renderer takes (h3_render.py)
H3_RENDER = "scripts/film_production/h3_render.py"
H3_MAX_SINGLE_S = h3_render.MAX_S
H3_FPS = h3_render.FPS
H3_SIZE = (1344, 768)
H3_SNAP = h3_render.SNAP
H3_STEPS = {False: 10, True: 20}  # a draft with a speed LoRA, a final without
H3_MODES = {"t2v": "from the prompt alone", "i2v": "from a first picture", "fl2v": "from a first and a last picture",
            "ref2v": "from reference pictures"}  # no picture / --first / --first --last / --ref
ASPECT_TOL = h3_render.SHAPE_TOL
# --- one long take, a chain of parts
LT_SPEC = "longtake_spec.generated.json"  # written by write_package beside package.json
LT_MIN, LT_MAX = 2, 6
LT_SIZE = (512, 1024)
LT_MIN_SIDE = 256
LT_FRAMES, LT_STEPS = 209, 20
LT_CARRY = h3_render.CARRY  # the frames two parts share; a part has more than twice as many

# --- the paid models: each one's numbers are its own file's (core/paid.py lists them)
KLING_ROUTES = ("fal-kling", "fal", "wavespeed", "replicate")  # the runner's other routes (its ROUTES; a test holds them)
PAID_RUNNER = "pipelines/film/tools/seedance_http.py"
RUN_ROUTES = {t: tuple(m.ways) for t, m in PAID.items()}  # a paid target -> the routes the desk starts it on
SETTINGS = {t: {"quality": tuple(m.qualities), "aspect": m.aspects} for t, m in PAID.items()}  # what a paid job can be set to
PICTURES_MAX = {t: m.most["image"] for t, m in PAID.items()}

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
    **{t: {"label": m.label({k: p.name for k, p in PROVIDERS.items()}), "kind": "paid", "stage": m.stage, "needs_guide": False, "runner": PAID_RUNNER,
           "roles": list(m.roles), "can": capability(m.can(), f"scripts/film_production/core/{t}.py")} for t, m in PAID.items()},
    "h3": {"label": "MiniMax H3 (local ComfyUI)", "kind": "local", "stage": "pipelines/film/07-h3-local/CONTEXT.md",
           "needs_guide": False, "runner": "scripts/film_production/h3_run.py",
           "roles": [*PICTURE_ROLES, "first", "last", "anchor", "guide", "voice", "music", "sound"],
           "max_single_s": H3_MAX_SINGLE_S,
           "can": capability({
               "Length": f"up to {H3_MAX_SINGLE_S} s",
               "A longer take": (f"a chain of {LT_MIN} to {LT_MAX} segments, each from its own panel", H3_RENDER),
               "Pictures": f"in mode ref2v, 1 to {h3_.MODEL.most['image']} as references",
               "First and last picture": "a first, a first and a last, or pictures held at set times; not in mode ref2v",
               "Guide video": f"in mode ref2v up to {h3_.MODEL.most['video']}, each no longer than the take; else none",
               "Sound sent with it": (f"in mode ref2v up to {h3_.MODEL.most['audio']} files, voice, music or sound, "
                                       f"{h3_.MODEL.limits.sounds_s} s together, and each recorded line held at its moment; "
                                       "else none, or one soundtrack"),
               "Picture size": f"{H3_SIZE[0]}x{H3_SIZE[1]} unless the take sets one, in steps of {H3_SNAP}",
               "Cost": "no charge: this PC's own graphics card",
           }, H3_RENDER)},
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
    return h3_render.length_of(round(duration_s * H3_FPS))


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


def sends_hand(L, job: dict) -> bool:
    """Whether a paid run of the job sends a job.json written by hand, so that the job's own fields change nothing of it."""
    m = PAID.get(job_target(job))
    written = read_job_json(L, job) if m and m.by_hand else None
    return written is not None and by_hand(written)


def _named(folder: Path, name: str) -> Path | None:
    """The file a hand-written job.json names; None: a name no file can have (a null in it), which hand_problems says."""
    try:
        return (folder / name).resolve()
    except (OSError, ValueError):
        return None


def hand_file(L, job: dict) -> dict | None:
    """The job's hand-written job.json, which is what a paid run sends and is charged for, not the job's own fields:
    {reads, route, seconds, res, files: [(kind, path)], usd (None: no price from here)}; None: there is none."""
    written = read_job_json(L, job)
    if written is None or not by_hand(written):
        return None
    takes = fp.sibling("takes")
    inputs = written.get("inputs")
    lists = inputs if isinstance(inputs, dict) else {}
    named = [(k, x, _named(job_dir(L, job), x)) for k in KINDS
             for x in (lists.get(f"reference_{k}s") if isinstance(lists.get(f"reference_{k}s"), list) else [])
             if isinstance(x, str) and x.strip()]
    files = [(k, f) for k, _, f in named if f is not None]
    return {**takes.asked(written), "reads": isinstance(inputs, dict), "files": files, "no_file": [x for _, x, f in named if f is None],
            "usd": takes.price_on_file(written)[0] if paid.by_route(written.get("route")) else None}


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
    library = {e.get("id"): shelf.flat(e) for e in (L.data.get("library") or []) if isinstance(e, dict)}
    out = []
    for r in job.get("refs") or []:
        rid, role = r.get("ref"), r.get("role")
        e = library.get(rid)
        if e is None:
            problems.append(f"{rid} is not in the project library (fp ref {L.cli} list): remove it from the take "
                            f"(fp job {L.cli} <sid> ref {job['id']} remove {rid})")
            continue
        f = fp.abs_path(L, e.get("path") or "")
        kind = e.get("kind") or EXT_KIND.get(f.suffix.lower())
        ent = {"id": rid, "path": e.get("path"), "role": role, "tags": list(e.get("tags") or []),
               "about": e.get("about") or "", "label": None, "at_s": r.get("at_s"), "sha1": None,
               "kind": kind, "file": f, **({"track": e["track"]["kind"]} if e.get("track") else {})}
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
        problems.append(f"the take's clip {stored} changed since the take was added: cut a new take from the blockout")
    return g


# --------------------------------------------------------------------------- the paid models
def aspect_of(L, job: dict, m) -> str:
    """The picture shape a job asks of a paid model: its own, else the model's or its film's."""
    return m.aspect_of(job, film_format.of_job(L.data, job)["aspect"])


def settings_view(L, job: dict) -> dict:
    """What a job's model can be set to beside its length and pictures, as it stands: {quality: {now, res, choices}, aspect:
    {now, choices}, sound} of a paid one, {h3: {size, steps, seed, final, loras, chain}} of a local one; {} for the rest."""
    t = job_target(job)
    if m := PAID.get(t):
        now_ = m.quality_of(job)
        return {"quality": {"now": now_, "res": m.qualities[now_].res, "choices": [[q, m.quality_words(q)] for q in m.qualities]},
                "aspect": {"now": aspect_of(L, job, m), "choices": list(m.aspects)}, "sound": job.get("sound", True)}
    if t != "h3":
        return {}
    h3, sc = job.get("h3") or {}, fp.job_scene(L.data, job) or {}
    chain = (h3.get("continuity") or (sc.get("motion") or {}).get("mode")) == "chain"
    w, h = LT_SIZE if chain else H3_SIZE
    final = bool(h3.get("final"))
    return {"h3": {"size": f"{h3.get('width') or w}x{h3.get('height') or h}", "steps": h3.get("steps") or (LT_STEPS if chain else H3_STEPS[final]),
                   "steps_set": bool(h3.get("steps")), "seed": h3.get("seed"), "final": final, "loras": h3.get("loras") or [], "chain": chain}}


def settings_now(L, job: dict) -> dict:
    """The settings a run of the job would have now, by its fields, as a take remembers them (versions.settings_of of its compile), read from the
    ledger alone. h3_mode only where the job names one: else it follows from the pictures."""
    if m := PAID.get(job_target(job)):
        q = m.qualities[m.quality_of(job)]
        return {"quality": f"{q.res}{' draft' if q.draft else ''}", "aspect": aspect_of(L, job, m), "sound": job.get("sound", True)}
    if not (h3 := settings_view(L, job).get("h3")):
        return {}
    own = job.get("h3") or {}
    if h3["chain"]:
        return {"h3_mode": "chain", "h3_size": h3["size"], "steps": h3["steps"], "frames_per_segment": own.get("frames_per_segment") or LT_FRAMES}
    size = "x".join(str(int(x) // H3_SNAP * H3_SNAP) for x in h3["size"].split("x"))
    return {**({"h3_mode": own["mode"]} if own.get("mode") else {}), "h3_size": size, "steps": h3["steps"], "h3_final": h3["final"],
            "h3_seed": h3["seed"], "h3_loras": h3["loras"]}


def paid_files(L, sc: dict, job: dict, pkg: dict, refs: list[dict], problems: list[str], m) -> tuple[list, list, list]:
    """What a paid model is sent, in the order it is sent: (pictures, videos, sounds), each with the name its prompt calls it by."""
    for e in refs:
        if e["role"] in H3_ONLY_ROLES:
            held = "a picture held at a set time" if e["role"] == "anchor" else f"a {e['role']} picture"
            problems.append(f"{m.name} does not take {held}: use {e['id']} as a character, location, look or prop "
                            f"picture, or remove it (fp job {L.cli} {sc['id']} ref {job['id']} remove {e['id']})")
    images = [e for e in refs if e["role"] in m.pictures]
    guide_refs = [e for e in refs if e["role"] in VIDEO_ROLES]
    audios = [e for e in refs if e["role"] in AUDIO_ROLES]
    guide = clip_video(L, job, problems)
    videos = ([guide] if guide else []) + guide_refs
    for kind, sent in (("image", images), ("video", videos), ("audio", audios)):
        for i, e in enumerate(sent, 1):
            e["label"] = m.file_name(kind, i)
    pkg["guide"] = guide or (public(guide_refs[0]) if guide_refs else None)  # None: a job with no guide video
    pkg["audio"] = [public(e) for e in audios]
    return images, videos, audios


def compile_paid(L, sc: dict, job: dict, pkg: dict, refs: list[dict], problems: list[str]) -> None:
    """The job as a paid model's job.json (PaidModel), with what the model refuses as problems."""
    m, jid, jdir = PAID[job_target(job)], job["id"], job_dir(L, job)
    images, videos, audios = paid_files(L, sc, job, pkg, refs, problems, m)
    d = job.get("duration_s")
    timed = isinstance(d, (int, float)) and float(d).is_integer() and int(d) in m.durations
    if not timed:
        problems.append(f"a {m.name} take is {m.durations[0]} to {m.durations[-1]} seconds long, in whole seconds: this take "
                        f"{f'is {d} s' if d is not None else 'has no length yet'} "
                        f"(fp job {L.cli} {sc['id']} set {jid} --duration S)")
    path, written = rel_to(Path(L.dir), jdir / "job.json"), read_job_json(L, job)
    if written is not None and by_hand(written):
        if not m.by_hand:
            problems.append(f"jobs/{jid}/job.json was written by hand, and a paid generation sends what that file says: move it out of the "
                            f"folder, and it is written from this take")
            return
        pkg["job_json"] = {"path": path, "by": "hand", "spec": None,
                           "note": "job.json is hand-written: the runner sends its lists, and the package leaves it "
                                   "as it is"}
        if job.get("refs"):
            problems.append(f"the take's references would not be sent: a paid generation sends the files that jobs/{jid}/job.json, "
                            f"written by hand, names. Move that file out of the folder, or clear the take's references "
                            f"(fp job {L.cli} {sc['id']} ref {jid} clear)")
        return
    if len(m.ways) == 1 and job.get("route") != m.route:
        problems.append(f"{m.name} runs over the route {m.route}: this take's route is {job.get('route') or 'not set'} "
                        f"(fp job {L.cli} {sc['id']} set {jid} --route {m.route})")
    counts, most = {"image": len(images), "video": len(videos), "audio": len(audios)}, m.limits.files
    if counts["image"] < m.fewest_pictures:
        problems.append(f"{m.name} needs at least one reference picture: a character, a location, a look or a prop")
    problems += [f"{m.name} takes at most {mx} {FILE_WORDS[k]}s: this take has {counts[k]} ({m.id}.py)"
                 for k, mx in m.most.items() if counts[k] > mx]
    if most and sum(counts.values()) > most:
        problems.append(f"{m.name} takes at most {most} files in all: this take has {sum(counts.values())}")
    aspect = aspect_of(L, job, m)
    if aspect not in m.aspects:
        problems.append(f"{m.name} does not make pictures of {aspect}: it makes {', '.join(m.aspects)}")
    prompt, q = pkg.get("prompt"), m.qualities[m.quality_of(job)]
    inputs = {"prompt_file": rel_to(jdir, fp.abs_path(L, prompt["path"])) if prompt else "prompt.txt",
              "duration": int(d) if isinstance(d, (int, float)) else d,
              "resolution": q.res, "aspect_ratio": aspect, "generate_audio": job.get("sound", True), **({"draft": True} if q.draft else {}),
              "reference_images": [rel_to(jdir, e["file"]) for e in images],
              "reference_videos": [rel_to(jdir, fp.abs_path(L, v["path"])) for v in videos],
              "reference_audios": [rel_to(jdir, e["file"]) for e in audios]}
    spec = {"name": f"{L.data.get('project')} {sc['id']} {jid}", "route": q.route, "model": m.ways[q.route].model, **m.extra, "inputs": inputs,
            "price": m.price(q.route, q.res, int(d), int(d) if videos and m.guide_is_length else 0) if timed else None,  # the runner holds such a guide to the length
            **next(({"track": v["track"]} for v in videos if v.get("track")), {}),  # the prompt check asks for no blockout then
            "written_by": WRITTEN_BY, "package": PACKAGE}
    pkg["job_json"] = {"path": path, "by": "model", "spec": spec, "note": "model-driven: written from the ledger"}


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
    """One continuous take of several parts: the renderer's plan of it, checked here, so that what compiled clean is not refused
    there."""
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
        problems.append(f"a chain has {LT_MIN} to {LT_MAX} segments, each with a panel and a seed: this take has {n} "
                        f"({segp} add --panel rNNN --seed N)")
    ok_size = isinstance(w, int) and isinstance(h, int) and not isinstance(w, bool) and not isinstance(h, bool) \
        and w % 32 == 0 and h % 32 == 0 and w >= LT_MIN_SIDE and h >= LT_MIN_SIDE
    if not ok_size:
        problems.append(f"a chain's width and height are multiples of 32, at least {LT_MIN_SIDE}: this take has {w}x{h} "
                        f"({setp} --h3-size WxH)")
    if not (isinstance(frames, int) and not isinstance(frames, bool) and frames % 17 == 5 and frames > 2 * LT_CARRY):
        problems.append(f"a segment is 209 frames, the proven length, or another count of 17k+5 above {2 * LT_CARRY}: "
                        f"this take has {frames} ({setp} --frames-per-segment 209)")
    if not (isinstance(steps, int) and not isinstance(steps, bool) and steps >= 1):
        problems.append(f"the steps are a whole number of 1 or more: this take has {steps} ({setp} --steps 20)")

    library = {e.get("id"): shelf.flat(e) for e in (L.data.get("library") or []) if isinstance(e, dict)}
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
            text = files_.text(files_.named(L.dir, pkg["prompt"]["path"]), data=L.data)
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
            problems.append(f"the prompt has text for segment {', '.join(map(str, extra))}, which the take does not "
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
                 "duration_s": job.get("duration_s"), "args": [], "runner": H3_RENDER}


def mode_from(refs: list[dict]) -> str:
    """The mode of a job that names none, from the pictures it sends: there is one that takes them."""
    roles = {e["role"] for e in refs}
    if "first" in roles or "last" in roles:
        return "fl2v" if "last" in roles else "i2v"
    return "ref2v" if roles & set(PICTURE_ROLES) else "t2v"


def h3_takes_guide(mode: str | None, continuity: str | None) -> bool:
    """Whether a take made this way is sent its guide video: one that goes on from another has its times from that one."""
    return mode == "ref2v" and continuity not in ("context", "chain")


def h3_sounds_refused(L, heard: list[dict]) -> list[str]:
    """What H3 does not take of the sounds a run sends beside its reference pictures."""
    m, lib, out = h3_.MODEL, {e.get("id"): e for e in L.data.get("library") or []}, []
    long = {e["id"]: fp.recordings.sent_s(lib.get(e["id"]) or {}) or fp.recordings.seconds(e["file"]) or 0 for e in heard if e["file"].is_file()}
    low, high = m.limits.sound_s
    if len(heard) > m.most["audio"]:
        out.append(f"H3 takes at most {m.most['audio']} sounds: this take sends {len(heard)}")
    out += [f"{k} lasts {num_text(round(s, 2))} s: H3 takes sounds of {low} to {high} s" for k, s in long.items() if s and not low <= s <= high]
    if sum(long.values()) > m.limits.sounds_s:
        out.append(f"H3 takes {m.limits.sounds_s} s of sound together: this take sends {num_text(round(sum(long.values()), 2))} s")
    return out


def carried_said(what: str, sound: bool) -> str:
    """What of an earlier version is sent, in words."""
    return f"the last {h3_render.CARRY_S:.1f} s of {what}, {'picture and sound' if sound else 'picture alone: it has no sound there'}"


def compile_carry(L, job: dict, pkg: dict, setp: str, problems: list[str]) -> Path | None:
    """The version a take continues from, into pkg["continuity"]["carries"]; -> its video. None: it cannot, and the problem says why."""
    ref, info = pkg["continuity"]["context_from"], pkg["h3"]
    other = f"choose another version ({setp} --context-from JID/N), or nothing ({setp} --context-from none)"
    if not ref:
        problems.append(f"this take is to continue from an earlier version, and none is chosen: {other}")
        return None
    t = cut.take_ref(L.data, ref)
    if t is None:
        problems.append(f"the version this take continues from does not exist: {ref}. {other[:1].upper()}{other[1:]}")
        return None
    if ref.split("/")[0] == job["id"]:
        problems.append(f"this take is to continue from {ref}, which is a version of itself: {other}")
        return None
    f = fp.abs_path(L, t["path"]) if t.get("path") and not cut.no_video(t) else None
    if f is None or not f.is_file():
        problems.append(f"{ref}, which this take continues from, {'has no video' if f is None else 'has lost its video: the file is gone'}: {other}")
        return None
    w, h = info["width"], info["height"]
    if w < H3_SNAP or h < H3_SNAP:
        return None  # said already
    try:
        got = h3_render.carried_clip(f, w, h)
    except h3_render.OtherShape as e:
        fits = f"give this take the size {e.fits} ({setp} --h3-size {e.fits}), or " if e.fits else ""
        problems.append(f"{ref}, which this take continues from, is {e.its} and this take {w}x{h}, which is another shape: {fits}{other}")
        return None
    except h3_render.Refused as e:
        problems.append(f"this take cannot continue from {ref}: {e}. {other[:1].upper()}{other[1:]}")
        return None
    d = job.get("duration_s")
    made, delivered = h3_render.carried_frames(d) if info["frames"] is not None else (None, None)
    info["frames"] = delivered
    pkg["continuity"]["carries"] = {"take": ref, "path": fp.store_path(L, f), "sha1": sha_of(L, f), "width": got["width"], "height": got["height"],
                                    "frames": got["frames"], "sound": got["sound"], "held": h3_render.CARRY, "sampled": made, "delivered": delivered}
    return f


def compile_h3(L, sc: dict, job: dict, pkg: dict, refs: list[dict], problems: list[str]) -> None:
    jid, sid = job["id"], sc["id"]
    setp = f"fp job {L.cli} {sid} set {jid}"
    ways = "it works " + ", ".join(list(H3_MODES.values())[:-1]) + " or " + list(H3_MODES.values())[-1]
    h3 = job.get("h3")
    motion = (sc.get("motion") or {}).get("mode") or "none"
    cont = ((h3 or {}).get("continuity") or motion)
    ctx_from = (h3 or {}).get("context_from")
    pkg["continuity"] = {"mode": cont, "context_from": ctx_from, "segments": (h3 or {}).get("segments"),
                         "built": cont in ("none", "context")}
    if cont == "chain":
        compile_chain(L, sc, job, pkg, refs, problems)
        return
    if cont not in ("none", "context"):
        problems.append(f"the continuity {cont!r} is not known: it is none, context or chain ({setp} --continuity none)")

    for e in refs:
        if e["role"] == "panel":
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
        problems.append(f"H3 has not been told how to use this take's pictures: {ways}"
                        f"{f'; {mode} is none of them' if mode else ''} ({setp} --h3-mode {'|'.join(H3_MODES)})")
        return
    try:
        sw, sh = (int(w) // H3_SNAP) * H3_SNAP, (int(h) // H3_SNAP) * H3_SNAP
    except (TypeError, ValueError):
        sw = sh = 0
    if sw < H3_SNAP or sh < H3_SNAP:
        problems.append(f"the H3 size {w}x{h} is too small: at least {H3_SNAP} px a side ({setp} --h3-size WxH)")
    info["width"], info["height"] = sw, sh
    if not isinstance(d, (int, float)) or d <= 0:
        problems.append(f"this take has no length yet ({setp} --duration S)")
    elif d > H3_MAX_SINGLE_S:
        problems.append(f"{num_text(d)} s is too long for one H3 take, which is {H3_MAX_SINGLE_S} s at most: shorten it, "
                        f"split it into takes, or make it one long take, a chain ({H3_RENDER})")
    elif cont == "context" and d > h3_render.CARRY_MAX_S:
        problems.append(f"{num_text(d)} s is too long for a take that continues from another, which is {num_text(h3_render.CARRY_MAX_S)} s at most: "
                        f"the {num_text(h3_render.CARRY_S)} s it opens on are made with it, and H3 makes {H3_MAX_SINGLE_S} s. Shorten it, or "
                        f"split it into takes ({setp} --duration S)")
    else:
        info["frames"] = h3_frames(d)
    carried = compile_carry(L, job, pkg, setp, problems) if cont == "context" else None
    frames = info["frames"]

    by_role: dict[str, list[dict]] = {}
    for e in refs:
        by_role.setdefault(e["role"], []).append(e)
    firsts, lasts = by_role.get("first", []), by_role.get("last", [])
    pictures = [e for e in refs if e["role"] in PICTURE_ROLES]
    anchors = by_role.get("anchor", [])
    voices, sound = [e for e in refs if e["role"] == "voice"], [e for e in refs if e["role"] in ("music", "sound")]
    heard = [e for e in refs if e["role"] in AUDIO_ROLES]
    works = f"H3 is set to work {H3_MODES[mode]}"
    takes_guide = h3_takes_guide(mode, cont)
    guide, more = clip_video(L, job, problems) if takes_guide else None, by_role.get("guide", [])  # a clip that is not sent is in h3_leaves
    guides = ([guide] if guide else []) + (more if takes_guide else [])
    for i, e in enumerate(guides, 1):
        e["label"] = h3_.MODEL.file_name("video", i)[1:-1]  # h3_render.py: <Video N> = Nth --ref-video
    pkg["guide"] = guide or (public(guides[0]) if guides else None)
    if more and mode != "ref2v":
        problems.append(f"{works}, and it takes a guide video only beside reference pictures: {' and '.join(e['id'] for e in more)} would not be sent. "
                        f"Set H3 to work from reference pictures, or remove it")
    elif more and not takes_guide:
        problems.append(f"a take that continues from another takes no guide video: remove {' and '.join(e['id'] for e in more)}, or continue from "
                        f"nothing ({setp} --context-from none)")
    elif len(guides) > h3_.MODEL.most["video"]:
        problems.append(f"H3 takes at most {h3_.MODEL.most['video']} guide videos: this take sends {len(guides)}")
    if cont == "context" and (firsts or lasts or anchors):
        opening = " and ".join(e["id"] for e in [*firsts, *lasts, *anchors])
        problems.append(f"a take that continues from another opens on that one's frames, so it takes no first or last picture and none held at a "
                        f"set time: remove {opening}, or continue from nothing ({setp} --context-from none)")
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
        if firsts or lasts or anchors:
            problems.append(f"{works}: it then takes no first or last picture and none held at a set time ({H3_RENDER})")
        if len(pictures) > h3_.MODEL.most["image"]:
            problems.append(f"H3 takes at most {h3_.MODEL.most['image']} reference pictures: this take sends {len(pictures)}")
        held = fp.casting.pinned(fp, L, sc, job)
        problems += h3_sounds_refused(L, [e for e in heard if e["id"] not in held])
    elif pictures:
        problems.append(f"{works}, so its reference pictures would not be sent ({', '.join(e['id'] for e in pictures)}): "
                        f"set H3 to work from reference pictures, or remove them")
    if mode != "ref2v" and voices:
        problems.append(f"{works}, and it takes a voice only beside reference pictures: {' and '.join(e['id'] for e in voices)} "
                        f"would not be sent. Set H3 to work from reference pictures, or remove it")
    if mode != "ref2v" and len(sound) > 1:
        problems.append(f"H3 takes one soundtrack: {' and '.join(e['id'] for e in sound)} are all sound, keep one")

    args = ["--prompt-file", str(fp.abs_path(L, pkg["prompt"]["path"])) if pkg.get("prompt") else "",
            "--duration", num_text(d) if isinstance(d, (int, float)) else "", "--width", str(sw), "--height", str(sh)]
    if carried:
        args += ["--carry-on", str(carried)]
    if mode == "ref2v":
        for i, e in enumerate(pictures, 1):
            e["label"] = f"Picture {i}"  # h3_render.py: <Picture N> = Nth --ref
            args += ["--ref", str(e["file"])]
        for e in guides:
            args += ["--ref-video", str(fp.abs_path(L, e["path"]))]
        for i, e in enumerate([e for e in heard if e["id"] not in held], 1):
            e["label"] = f"Audio {i}"  # h3_render.py: <Audio N> = Nth --ref-audio
            args += ["--ref-audio", str(e["file"])]
        lib = {x.get("id"): x for x in L.data.get("library") or []}
        for e in heard:
            for at in held.get(e["id"], ()):
                frame = round(at * H3_FPS)
                e["label"] = f"held at {num_text(at)} s"
                if frames is not None and frame >= frames:
                    problems.append(f"{e['id']} is said at {num_text(at)} s, past the end of the take: make the take longer, or move the line")
                long = lib[e["id"]].get("seconds") or fp.recordings.seconds(e["file"]) or H3_MAX_SINGLE_S
                args += ["--pin-audio", f"{e['file']}@{frame}+{num_text(round(float(long), 3))}"]
    else:
        if firsts and mode in ("i2v", "fl2v"):
            firsts[0]["label"] = "first"
            args += ["--first", str(firsts[0]["file"])]
            size = png_size(firsts[0]["file"])
            if size and sw and sh and abs(size[0] / size[1] - sw / sh) > ASPECT_TOL * (sw / sh):
                problems.append(f"the first picture {firsts[0]['id']} is {size[0]}x{size[1]} and the take {sw}x{sh}: "
                                f"H3 would stretch the picture. Give the take the "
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
                                f"(frame {frame} of 0..{frames - 1}, {H3_RENDER})")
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
        if (Path(fp.comfy_home()) / "models/loras").is_dir() and not fp.looks.there(fp.comfy_home(), "loras", x["lora"]):  # else ComfyUI says it
            problems.append(f"the LoRA {fp.looks.file_name(x['lora'])} is not on this PC any more: take it off the take ({setp} --h3-loras JSON)")
        args += ["--lora", f"{x['lora'].replace('/', os.sep)}:{num_text(x['strength'])}"]
    info["args"] = args
    pkg["audio"] = [public(e) for e in heard]


# --------------------------------------------------------------------------- the adapters
def hand_problems(L, job: dict, hand: dict, m) -> list[str]:
    """What a paid run refuses in a hand-written job.json; its length is compile_paid's to say."""
    where = f"jobs/{job['id']}/job.json"
    if not hand["reads"]:
        return [f"{where} was written by hand and does not read, so what a generation would send cannot be told"]
    out, count, other = [], {k: sum(kind == k for kind, _ in hand["files"]) for k in KINDS}, paid.by_route(hand["route"])
    if hand["route"] in KLING_ROUTES:
        out.append(f"{where} names the route {hand['route']}, which makes the video with Kling 4.0, not {m.name}")
    elif other not in (m, None):
        out.append(f"{where} names the route {hand['route']}, which makes the video with {other.name}, not {m.name}")
    elif other is None:
        out.append(f"{where} names {'the route ' + str(hand['route']) if hand['route'] else 'no route'}: {m.name} runs over "
                   f"{m.route}")
    if count["image"] < m.fewest_pictures:
        out.append(f"{where} names no picture: {m.name} needs at least one")
    out += [f"{m.name} takes at most {mx} {FILE_WORDS[k]}s: {where} names {count[k]}" for k, mx in m.most.items() if count[k] > mx]
    if m.limits.files and len(hand["files"]) > m.limits.files:
        out.append(f"{m.name} takes at most {m.limits.files} files in all: {where} names {len(hand['files'])}")
    out += [f"{where} names {x!r}, which no file can be called" for x in hand.get("no_file") or []]
    return out + [f"{fp.store_path(L, f)} is missing on disk, and {where} sends it" for _, f in hand["files"] if not f.is_file()]


def hand_asks(hand: dict) -> str:
    return ", ".join((f"{num_text(hand['seconds'])} s" if hand["seconds"] is not None else "no length", str(hand["res"])))


def guide_of(job: dict) -> str | None:
    return (job.get("clip") or {}).get("path") or (job.get("inputs") or {}).get("video")


def paid_leaves(L, job: dict, hand: dict | None, m) -> list[str]:
    h3, out, guide = job.get("h3") or {}, [], guide_of(job)
    if h3.get("continuity") == "chain" and h3.get("segments"):
        out.append(f"the chain: its {len(h3['segments'])} segments with their panels")
    if h3.get("continuity") == "context" and h3.get("context_from"):
        out.append(f"{carried_said(h3['context_from'], True)}: only H3 continues from another version")
    if not m.by_hand:
        hand = None  # no file written by hand is run on this model
    if h3.get("width") and h3.get("height"):
        makes = str(hand["res"]) if hand else f"{m.qualities[m.quality_of(job)].res}, {aspect_of(L, job, m)}"
        out.append(f"the size {h3['width']}x{h3['height']}: {m.name} makes {makes}")
    if guide and hand and hand["reads"] and fp.abs_path(L, guide).resolve() not in [f for _, f in hand["files"]]:
        out.append(f"the guide video {guide}: jobs/{job['id']}/job.json, written by hand, does not name it")
    return out


def h3_leaves(L, job: dict, hand: dict | None) -> list[str]:
    guide = guide_of(job)
    h3 = job.get("h3") or {}
    sent = h3_takes_guide(h3.get("mode") or mode_from(job.get("refs") or []), h3.get("continuity") or ((fp.job_scene(L.data, job) or {}).get("motion") or {}).get("mode"))
    out = [f"the guide video {guide}"] if guide and not sent else []
    if hand is None:
        return out
    library = {e.get("id"): shelf.flat(e) for e in L.data.get("library") or []}
    own = [guide, *((library.get(r.get("ref")) or {}).get("path") for r in job.get("refs") or [])]
    said = {fp.abs_path(L, x).resolve() for x in own if x}
    return out + [f"what the job.json written by hand asks for ({hand_asks(hand)}): H3 works from the take's own length "
                  f"and references"] + [f"the {FILE_WORDS[k]} {fp.store_path(L, f)}, which only that file names"
                                        for k, f in dict.fromkeys(hand["files"]) if f not in said]


# target -> (compile: the job into this model's package, with what the model refuses as problems;
#            leaves: what the job, or its hand-written job.json, holds that this model is not sent, where the compile
#            counts it as no problem)
ADAPTERS = {**{t: (compile_paid, lambda L, job, hand, m=m: paid_leaves(L, job, hand, m)) for t, m in PAID.items()}, "h3": (compile_h3, h3_leaves)}


# --------------------------------------------------------------------------- the prompt check
IN_WORDS = "prompt_in_words.txt"  # beside a job's prompt: the same with the names in it, for a program that reads the file itself


def args_in_words(L, job: dict, args: list[str], folder: Path | None = None) -> list[str]:
    """The arguments of the H3 studio with a prompt file that says names and the words of spoken lines: it reads the file by its path. Written anew for each run,
    beside the job's prompt, or in `folder`."""
    args = list(args)
    at = args.index("--prompt-file") + 1 if "--prompt-file" in args else None
    f = Path(args[at]) if at and args[at] else None
    if f is None or not f.is_file() or not (fp.idents.ids_in(raw := f.read_bytes()) or fp.idents.said_in(raw)):
        return args
    text = fp.idents.spelled(raw, L.data)
    if left := fp.idents.left_open(text.decode("utf-8", "replace")):
        raise fp.UserError(f"the prompt speaks of somebody or of a line that is not in this world any more ({left}). Write the name or the words in it")
    to = (folder or L.dir / "jobs" / job["id"]) / IN_WORDS
    files_.swap_in(to, text)
    args[at] = str(to)
    return args


def sent_prompt(L, job: dict, inputs: dict, text: str | None, v: str | None) -> tuple[str | None, str | None]:
    """(the text of the prompt file a hand-written job.json names, how to call it): the current version when it is that
    file, else the file by its path in the project (text None: it does not read, or lies outside the project)."""
    named = inputs.get("prompt_file")
    at = files_.named(L.dir, named if isinstance(named, str) and named else "prompt.txt", job_dir(L, job))
    cur = fp.current(fp.slot("job", job, "prompt"))
    if cur and at.file == files_.named(L.dir, cur["path"]).file:
        return text, v
    try:
        return files_.text(at, data=L.data), at.stored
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
    if m := PAID.get(target):
        grammar = m.grammar
    if m and m.timed:
        if isinstance(inputs, dict):
            rows += [{**r, "gate": True} for r in guide_lint.rows(target, text, *sent, number(seconds), music)]
    elif m:
        checks = [(grammar, None, ["not checked: what the take sends could not be read"])]
        if isinstance(inputs, dict):
            checks = prompt_lint.lint(text, *sent, number(seconds),
                                      conceit=prompt_lint.job_conceit(job_dir(L, job)), track=((pkg.get("job_json") or {}).get("spec") or {}).get("track"))["checks"]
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
    rows = [{**r, "gate": False} for r in (*prompt_lint.laws(text, known, number(seconds), music), *injuries_row(L, job, text), *directed_row(L, job, text, known, number(seconds)))] + rows
    return {"v": v, "rows": rows, "broken": sum(r["state"] == "broken" for r in rows), "grammar": grammar}


def injuries_row(L, job: dict, text: str) -> list[dict]:
    """The law that injuries hold, as a row of prompt_check: who of the take's shots is hurt in its scene (continuity.hurt), and
    what of it the prompt does not say. Nobody hurt: no row."""
    sc = next((s for s in L.data.get("scenes") or [] if any(j is job or j.get("id") == job.get("id") for j in s.get("jobs") or [])), None)
    film = next((f for f in L.data.get("films") or [] if sc and f["id"] == sc.get("film")), None)
    if film is None:
        return []
    shots = job.get("shots") or []
    seen = {who for sh in sc.get("shots") or [] if sh["id"] in shots for who in sh.get("cast") or []}
    here = {who: x for who, x in fp.continuity.hurt(fp.film_scenes(L.data, film)).get(sc["id"], {}).items() if who in seen}
    if not here:
        return []
    hits = [{"line": 1, "words": None, "says": f"nothing says that {who} has: {part}" + ("" if x["scene"] == sc["id"] else f" (since {x['name']})")}
            for who, x in here.items() for part in fp.continuity.unsaid(x["value"], text)]
    return [{"id": "injuries", "law": "Injuries hold from shot to shot and from scene to scene", "state": "broken" if hits else "ok", "why": None,
             "hits": hits, "read": "whether every shot that shows the hurt part says so", "listed": False}]


ONLY_SAID = {"windup": re.compile(r"\bwind(?:s|ing)?[ -]up\b", re.I), "impact": re.compile(r"\bimpact frame|\bflash of (?:black|white)\b", re.I)}


def directed_row(L, job: dict, text: str, target: str | None, seconds: float | None) -> list[dict]:
    """The law that what the scene and its shots hold of wind-ups, impacts and what must be seen is in the prompt, whichever
    model it is for, as a row of prompt_check; and that a prompt has no wind-up or impact its shot does not hold, which the next
    prompt would be without. A shot's own is looked for in that shot of the prompt. None of it: no row."""
    one = fp.model.World(fp, L).job(job["id"])
    if one is None:
        return []
    parts = prompt_lint._Prompt(text, target, seconds).shots
    who = {m.group(1): m.group(2) for m in re.finditer(r"(<Subject \d+>) is ([^,:.]+)", text)}  # an H3 prompt says a person by a label
    named = lambda t: re.sub(r"<Subject \d+>", lambda m: who.get(m.group(0), m.group(0)), t)
    its = {s.id: named(text[x[1]:x[2]]) for s, x in zip(one.shots, parts)} if len(parts) == len(one.shots) else {}
    asked = []  # (what it is, its words, where it is looked for, the share of its words that must be there)
    for s in one.shots:
        where = its.get(s.id, named(text))
        asked += [(f"the {fp.kinds.label('shot', k).lower()} of shot {s.short}", s.words(k), where, 1 / 3)  # a long direction is said shorter
                  for k in ("windup", "impact") if s.words(k)]
        asked += [(f"what must be seen in shot {s.short}", part, where, 0.5) for part in s.words("details").split(";") if part.strip()]
    asked += [("what must be seen in the scene", part, named(text), 0.5) for part in one.scene.words("details").split(";") if part.strip()]
    only = [(s, k) for s in one.shots for k, said in ONLY_SAID.items() if s.id in its and not s.words(k) and said.search(its[s.id])]
    if not asked and not only:
        return []
    hits = [{"line": 1, "words": None, "says": f"{what} is not in it: {part.strip()}"} for what, part, where, share in asked if not fp.continuity.told(part, where, share)]
    hits += [{"line": 1, "words": None, "says": f"shot {s.short} has {'a wind-up' if k == 'windup' else 'an impact'} here that the shot itself does not hold: "
              f"another model's prompt would be without it (fp shot {L.cli} {one.scene.id} set {s.id} --{k} \"...\")"} for s, k in only]
    return [{"id": "directed", "law": "What the scene holds is in the prompt of every model", "state": "broken" if hits else "ok", "why": None,
             "hits": hits, "read": "whether it says them as they are meant", "listed": False}]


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
        problems.append(f"the take id {job.get('id')!r} does not name a folder inside the project's jobs/ folder: "
                        f"give the take a plain id (letters, digits, _ . -)")
    target = job_target(job)
    d = job.get("duration_s")
    pkg = {"schema": PACKAGE_SCHEMA, "project": L.data.get("project"), "scene": sc["id"], "job": job["id"],
           "target": target, "grade": job.get("grade") or "final", "duration_s": d, "prompt": None, "refs": [],
           "guide": None, "audio": [], "h3": None, "continuity": None, "compiled": fp.now(), "problems": problems}
    if target == fp.OWN:  # its takes are the director's own files: nothing is sent, and nothing is missing
        return pkg, problems
    if target not in TARGETS:
        problems.append(f"this take is aimed at {'no model' if target is None else f'{target}, which is not a model here'} "
                        f"(fp job {L.cli} {sc['id']} set {job['id']} --target {'|'.join(TARGETS)})")
        return pkg, problems
    pkg["prompt"] = prompt_part(L, sc, job, problems)
    refs = ref_entries(L, job, problems)
    problems += [f"{PAID[target].name if target in PAID else h3_.NAME} does not take a framing picture: remove it (fp job {L.cli} {sc['id']} ref {job['id']} remove {e['id']})"
                 for e in refs if e["role"] == FRAMING and FRAMING not in TARGETS[target]["roles"]]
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
            out.append(f"A {label} version goes {money(past)} above the take's cap of {money(cap)} ({money(spent)} spent)."
                       if usd is not None else f"The take is {money(past)} above its cap of {money(cap)}.")
    except takes.UserError:
        out.append("The log of versions does not read, so the take's cap could not be checked.")
    b = fp.film_budget(L, job["id"], usd)
    now_ = fp.over_by(b["spent"], b["usd"]) if b else None
    if now_:
        out.append(f"The film {b['title'] or b['film']} is {money(now_)} over its budget of {money(b['usd'])}.")
    elif b and b["over"]:
        out.append(f"A {label} version puts the film {b['title'] or b['film']} {money(b['over'])} over its budget of "
                   f"{money(b['usd'])}.")
    return out


def count_said(n: int, shared: int) -> str:
    """How many problems the job has on one model, in a sentence."""
    if not n:
        return "No problem found in this take for it."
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
        aimed, m = job if t == cur else aim(job, t), PAID.get(t)
        file = hand if m and m.by_hand else None  # what a run of it reads in place of the job's own fields
        d = aimed.get("duration_s") if not file else fp.num(file["seconds"]) if file["seconds"] is not None else None
        # a file that does not read has no length to judge: hand_problems says so, once
        pkg, problems = compile(L, sc, {**aimed, "duration_s": d if not file or file["reads"] else m.durations[0]})
        check = prompt_check(L, aimed, pkg)
        spec = (pkg.get("job_json") or {}).get("spec") or {}
        usd = file["usd"] if file else spec["price"]["usd"] if spec.get("price") and d in m.durations else None
        out.append({"target": t, "label": row["label"], "kind": row["kind"], "now": t == cur, "set": None if t == cur else {"target": t},
                    "cannot": problems + (hand_problems(L, job, file, m) if file else []),
                    "leaves": ADAPTERS[t][1](L, job, hand), "usd": usd,
                    "prompt": check and {"v": check["v"], "broken": check["broken"]},
                    "note": f"This take's job.json was written by hand: a generation sends what that file says ({hand_asks(file)})."
                    if file and file["reads"] else None,
                    "money": money_said(L, job, row["label"].split(" (")[0], usd) if row["kind"] == "paid" else [],
                    "uses": None if (aimed.get("h3") or {}).get("mode") else H3_MODES.get((pkg["h3"] or {}).get("mode")),
                    "can": row["can"]})
    alike = [p for p in out[0]["cannot"] if all(p in m["cannot"] for m in out)]
    for x in out:
        x["cannot"] = [plain(L, p) for p in x["cannot"] if p not in alike]
        x["shared"] = [plain(L, p) for p in alike]
        x["problems"] = x["shared"] + x["cannot"]
        x["said"] = count_said(len(x["problems"]), len(alike))
    return out


def package_files(pkg: dict) -> list[dict]:
    """Every file a compiled package names with its sha1."""
    cont = pkg.get("continuity") or {}
    lists = pkg.get("refs"), pkg.get("audio"), cont.get("segments")
    return [x for x in (pkg.get("prompt"), pkg.get("guide"), cont.get("carries"), *(y for z in lists if isinstance(z, list) for y in z))
            if isinstance(x, dict)]


def fits_lines(models: list[dict]) -> list[str]:
    """fits as text (fp package --models)."""
    out = [f"{'both' if len(models) == 2 else 'all'} refuse: {p}" for p in models[0]["shared"]]
    for m in models:
        cost = ("no charge" if m["kind"] == "local" else "no price from here" if m["usd"] is None
                else f"about ${m['usd']:.2f} a version")
        out.append(f"{m['target']}: {m['label']}, {cost}" + (" (the take is aimed at it)" if m["now"] else ""))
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
        raise fp.UserError(f"take id {job.get('id')!r} does not name a folder inside {fp.posix(Path(L.dir) / 'jobs')}; "
                           f"nothing written")
    pkg, problems = compile(L, sc, job)
    jdir = job_dir(L, job)
    jj = pkg.get("job_json")
    write_jj = bool(pkg["target"] in RUN_ROUTES and jj and jj["by"] == "model" and not problems)
    if jj and jj["by"] == "model" and problems:
        jj["note"] = ("not written: the package has problems; a job.json already in the take's folder is from an "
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
