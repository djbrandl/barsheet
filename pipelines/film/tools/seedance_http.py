"""Run one film job on a paid video model (Seedance 2.5, HappyWan, MAGI-2: core/paid.py has them; the Kling 4.0 routes stay in code, never
as a default) over HTTP: fal, Replicate or WaveSpeed (sends.PROVIDERS). No ComfyUI. This file names no model and no provider: what
differs between them is a field of their Route (sends.py).

    python pipelines/film/tools/seedance_http.py <job folder>                    # dry run: checks, inputs, price (+ the route's quote)
    python pipelines/film/tools/seedance_http.py <job folder> --go               # PAID: upload, submit ONCE, poll, save take_N.mp4
    python pipelines/film/tools/seedance_http.py <job folder> --resume <id>      # no new charge: poll and download an existing request
    add --route fal-seedance|happywan|happywan-prime|fal-magi|fal-kling|wavespeed|replicate   # override the job's route; a job with no route is refused
    add --lint-override "<reason>"                           # --go on a Seedance route whose prompt fails the lint
    add --confirmed '{"usd": 2.84, "mark": {...}}'           # --go sends only what this marks (fp.run_mark), at this price: the desk's
    add --not-made N                                         # --go after take N got no answer: you looked, and it was not made
    add --take N                                             # --resume with an id read off the provider's page, for take N

Every route has the same shape: pre-flight -> upload -> write to take_N.json what is asked for -> submit once -> add the
request's id to it -> poll -> download -> ffprobe -> register the take in the project ledger (production.json above the job folder; the job id is
the folder name; a request the provider failed is registered as take_N.json with an unconfirmed price; dry runs write
nothing). prompt.txt is written once in Replicate's tag style (@image_1, @video_1, @audio_1) and converted
per route when sent; a route with no audio input drops the "@audio_1 = ..." line and the audio files. Paths in
job.json are relative to the job folder. Keys are read from env first, then a token file, and are never printed:
fal = FAL_KEY / fal_token.txt beside this file; WaveSpeed = WAVESPEED_API_KEY / wavespeed_token.txt beside this file;
Replicate = REPLICATE_API_TOKEN / replicate_token.txt beside this file.
Route status: there is no default route (2026-12-08): job.json names it ("fal-seedance" for Seedance 2.5) or --route does.
fal-kling (2026-10-31): kling/v4/reference-to-video; Bronson's clip becomes a voice id via
create-voice, cached in fal_voice.json; with a key the dry run uploads to fal's CDN, free, but never calls
create-voice or the model. Replicate's Kling wrapper rejected a Files-API video on take_1 ("Videos must be .mp4 or
.mov. Got no extension"; not billed). WaveSpeed is built and dry-runs, but nothing key-dependent was exercised.
Never run --go without the user's go-ahead for that specific spend."""
import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import stat
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
from film_production.core import base, files as files_, idents, paid, requests_store as store, sends  # noqa: E402
from film_production.core.sends import KINDS, MB, ROUTES, NoAnswer, NotMade  # noqa: E402
KNOWN_INPUTS = {"prompt_file", "duration", "resolution", "aspect_ratio", "reference_images", "reference_videos",
                "reference_audios", "keep_original_sound", "generate_audio", "draft"}
POLL_S, REPORT_S, TIMEOUT_S = 5, 15, 60 * 60
# source prompts use Replicate-Kling tags (@image_1) or Seedance tags ([Image1]); every route converts from either
SRC_TAG = re.compile(r"@(image|video|audio)_(\d+)|\[(Image|Video|Audio)(\d+)\]")
ANY_TAG = re.compile(r"@(?:[Ii]mage|[Vv]ideo|[Aa]udio|[Vv]oice|[Ee]lement)\w*|\[(?:[Ii]mage|[Vv]ideo|[Aa]udio|[Vv]oice)\w*\]")
# Seedance routes also take the slot labels image_1 / video_1 / audio_1 (seedance-prompt-writing grammar, 2026-11-01)
BARE_LABEL = re.compile(r"(?<![A-Za-z0-9_])(image|video|audio)_(\d+)(?![0-9])")


# ---------------------------------------------------------------- shared helpers

def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "stream=codec_type,codec_name,width,height,r_frame_rate,channels:format=duration",
                          "-of", "json", str(path)], capture_output=True, text=True)
    return json.loads(out.stdout) if out.returncode == 0 else None


def fps(rate):
    num, _, den = rate.partition("/")
    return float(num) / float(den or 1) if float(den or 1) else 0.0


def job_files(job_dir, inp):
    """The files job.json names (files.job_files), held to the world the job lies in."""
    return files_.job_files(base.world_of(job_dir) or job_dir, job_dir, inp)


def load(job_dir):
    """(job.json, its inputs, the prompt, the media, {"prompt": the sha1 of the prompt as read}): each file is read once,
    so what is checked is what is sent."""
    job = json.loads((job_dir / "job.json").read_text(encoding="utf-8"))
    inp = job["inputs"]
    try:
        named = job_files(job_dir, inp)
        raw = files_.stored(named["prompt"])  # its sha1 is what the ledger knows the prompt by; who it names is told as they are called now
    except files_.Outside:
        sys.exit("NOT READY: the prompt that job.json names lies outside this world. Nothing was read or sent.")
    except files_.NotAPath as e:
        sys.exit(f"NOT READY: {e}. Nothing was read or sent.")
    prompt = idents.spelled(raw, base.world_of(job_dir)).decode("utf-8").replace("\r\n", "\n").replace("\r", "\n").strip()
    if idents.left_open(prompt):
        sys.exit(f"NOT READY: the prompt speaks of somebody this world does not know ({idents.left_open(prompt)}). Nothing was sent.")
    media = {k: [x.file for name, x in named.items() if name.startswith(k + " ")] for k in KINDS}
    return job, inp, prompt, media, {"prompt": hashlib.sha1(raw).hexdigest()}


def private_copy(media, folder, read):
    """The media copied into `folder`: (the same lists of the copies, copy -> original, `read` with each copy's sha1).
    What is checked, priced and uploaded is the copy, whatever is written to the job meanwhile."""
    copies, origin, read = {k: [] for k in KINDS}, {}, dict(read)
    for k in KINDS:
        for i, p in enumerate(media[k], 1):
            dst = Path(folder) / f"{k}_{i}" / p.name
            if p.is_file():
                dst.parent.mkdir()
                files_.copy_new(p, dst)
                read[f"{k} {i}"] = hashlib.sha1(dst.read_bytes()).hexdigest()
            copies[k].append(dst)
            origin[dst] = p
    return copies, origin, read


def held(media, read):
    """The sha1 each private copy was checked with: only those bytes are uploaded (sends.piece)."""
    return {p: read.get(f"{k} {i}") for k in KINDS for i, p in enumerate(media[k], 1)}


COPIES = "barsheet_send_"  # the folders in the temp folder that hold a run's private copies
COPIES_MARK = b"barsheet: the private copies of one paid run\n"  # what `held` in such a folder says


def ours(folder):
    """Whether `folder` is one that a run made for its copies. A link or a junction is not, nor is one without the mark."""
    there, held = os.lstat(folder), os.lstat(folder / "held")
    if any(getattr(st, "st_file_attributes", 0) & 0x400 for st in (there, held)):  # FILE_ATTRIBUTE_REPARSE_POINT
        return False
    return stat.S_ISDIR(there.st_mode) and stat.S_ISREG(held.st_mode) and (folder / "held").read_bytes() == COPIES_MARK


@contextlib.contextmanager
def copies_folder():
    """A new folder for a run's private copies, held (its `held` file is locked) while the run needs it. Those of runs
    that were killed are removed first. Nothing about removing one decides how a run ends."""
    fp = None
    with contextlib.suppress(Exception):  # without the ledger tool nothing is sent; a dry run goes on
        fp = load_fp()
        for old in Path(tempfile.gettempdir()).glob(COPIES + "*"):
            with contextlib.suppress(OSError):
                if not ours(old) or time.time() - old.stat().st_mtime < 60:  # just made: another run's, not held yet
                    continue  # (one that is held cannot be read on Windows: an OSError)
                lock = fp.FileLock(old / "held")
                if lock.acquire(0):
                    lock.release()
                    shutil.rmtree(old, ignore_errors=True)
    folder = Path(tempfile.mkdtemp(prefix=COPIES))
    held = None
    with contextlib.suppress(Exception):
        held = fp.FileLock(folder / "held")
        held.path.write_bytes(COPIES_MARK)
        held.acquire(0)
    try:
        yield folder
    finally:
        with contextlib.suppress(Exception):
            held.release()
        shutil.rmtree(folder, ignore_errors=True)  # a scanner that holds a copy: the next run removes it


def confirmed_text(text):
    """--confirmed: {"usd": the price that was confirmed, "mark": fp.run_mark of what was shown with it}."""
    try:
        c = json.loads(text)
        return {"cents": round(float(c["usd"]) * 100), "mark": dict(c["mark"])}
    except (ValueError, TypeError, KeyError, OverflowError):
        raise argparse.ArgumentTypeError("not a confirmed price and what it was for")


def sent_files(job_dir, inp, own, read):
    """What a run sends, by name: {"prompt", "image 1", ...: (the job's own file, the sha1 of the bytes sent)}."""
    return {"prompt": (job_files(job_dir, inp)["prompt"].file, read["prompt"]),
            **{f"{k} {i}": (p, read.get(f"{k} {i}")) for k in KINDS for i, p in enumerate(own[k], 1)}}


def check_mark(said, job_dir, route, job, files):
    """Ends the run, before anything is uploaded, when what was read is not what the press was shown. said None: a run
    from the terminal, with nothing confirmed beside it."""
    if not said:
        return
    now = load_fp().run_mark(job_dir, route, job, files)
    other = sorted(k for k in {*now, *said["mark"]} if now.get(k) != said["mark"].get(k))
    if other:
        sys.exit(f"NOT SENT: the take changed after its price was confirmed ({', '.join(other)}). Nothing was uploaded or "
                 f"billed. Start the take again.")


def check_price(said, usd):
    if said and (usd is None or round(usd * 100) != said["cents"]):
        sys.exit(f"NOT SENT: this version costs {'an unknown price' if usd is None else f'${usd:.2f}'} and "
                 f"${said['cents'] / 100:.2f} was confirmed. Nothing was uploaded or billed. Start the take again.")


def load_lint():
    """The prompt lint of the seedance-prompt-writing skill (scripts/film_production/prompt_lint.py), by path."""
    spec = importlib.util.spec_from_file_location("prompt_lint", ROOT / "scripts" / "film_production" / "prompt_lint.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_fp():
    """The film-production ledger tool (scripts/film_production/fp.py), by path."""
    spec = importlib.util.spec_from_file_location("fp", ROOT / "scripts" / "film_production" / "fp.py")
    fp = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = fp  # it hands itself to its helpers under this name
    spec.loader.exec_module(fp)
    return fp


def ledger_gate(job_dir):
    """(ok, line): fp.run_gate, whether the job can run (its files are there, its prompt has words, its package is the
    job's); what is missing before it is in the line. A ledger tool that does not load refuses --go: nothing has
    been spent yet."""
    try:
        return load_fp().run_gate(job_dir)
    except Exception as e:  # report, do not crash the dry run; --go waits
        return False, f"ledger: {type(e).__name__}: {e}; --go waits until the ledger reads"


def ledger_take(r, path, route, error=None):
    """Register the take with scripts/film_production/fp.py (record_take): usd = the run's price estimate, unless the
    provider failed the request (usd unknown until the dashboard confirms). Printed, never raised: the take is paid."""
    try:
        msg = load_fp().record_take(r.folder, path, usd=None if error else r.usd, request_id=r.id, route=route,
                                    lint=r.record.get("prompt_lint"), error=error)
    except Exception as e:  # a broken ledger module must not lose a paid take; the file is on disk either way
        msg = f"ledger: {type(e).__name__}: {e}; version not registered (fp take ... add {path})"
    print("  " + msg)


def convert_prompt(prompt, route):
    """Source prompt (@image_1 or [Image1] style) -> the route's tags. Returns (text, first 3 conversions, leftovers)."""
    text = prompt if route.audio else re.sub(r"(?m)^(?:@audio_\d+|\[Audio\d+\]) =.*(?:\n|$)", "", prompt)
    sample = []

    def sub(m):
        new = route.tag((m.group(1) or m.group(3)).lower(), int(m.group(2) or m.group(4)))
        if new != m.group(0) and len(sample) < 3 and (m.group(0), new) not in sample:
            sample.append((m.group(0), new))
        return new
    text = (route.src_tag or SRC_TAG).sub(sub, text)
    leftovers = [t for t in ANY_TAG.findall(text) if not route.tag_re.fullmatch(t)]
    return text, sample, leftovers


def take_for(job_dir, pid, take=None):
    """(the request `pid` calls for, whether it is open): the one whose record holds that id; for an id read off the provider's
    page, the one here that is open (store.which_open; take: the one it was said to be); else (None, False)."""
    try:
        rows = store.of_job(job_dir, away={})
        if r := store.by_id(rows, pid):
            return r, False
        for x in rows:
            if x.state == store.DAMAGED:
                print(f"  note: {x.said}")
        fp = load_fp()
        if held := fp.request_held(job_dir, pid):
            sys.exit(f"NOT FETCHED: {held}")
        if take is None:  # an open one can name it already
            take = next((x.take for x in rows if x.open and x.seen_id == pid), None)
        n = store.which_open(job_dir, take)
        return (None, False) if n is None else (store.one(job_dir, n), True)
    except base.UserError as e:
        sys.exit(f"NOT FETCHED: {str(e).replace('--asked N', '--take N')}")
    except Exception as e:  # the ledger does not read
        sys.exit(f"NOT FETCHED: the requests of this take could not be read ({type(e).__name__})")


# ---------------------------------------------------------------- pre-flight (shared, route-parameterised)

def preflight(route, job, inp, prompt, media, job_dir, origin=None):
    """Print the job and every check for this route; return (problems, ctx). origin: copy -> the job's own file."""
    checks, warns = [], []

    def check(label, ok, detail=""):
        checks.append((label, ok, detail))

    rel = lambda p: os.path.relpath((origin or {}).get(p, p), job_dir).replace("\\", "/")
    images, videos = media["image"], media["video"]
    audios = media["audio"] if route.audio else []
    keep = bool(inp.get("keep_original_sound", False)) if route.keep_sound else None
    print(job.get("name", job_dir.name))
    print(f"  route    {route.name}  ({route.label(job)})")
    print(f"  output   {inp['duration']} s, {inp['resolution']}, {inp['aspect_ratio']}"
          + (f", {route.keep_sound} {str(keep).lower()}" if route.keep_sound else "") + route.output_note(inp))
    dropped = [x for x, on in (("reference_audios", media["audio"] and not route.audio),
                               ("keep_original_sound", inp.get("keep_original_sound") and not route.keep_sound),
                               ("generate_audio", "generate_audio" in inp and not route.gen_audio)) if on]
    if dropped:
        print(f"  note     {route.name} has no input for {', '.join(dropped)}: dropped"
              + (" (and the @audio line)" if "reference_audios" in dropped else ""))
    check(f"model is {route.model}", job["model"] == route.model, job["model"])
    for label, ok, detail in route.job_checks(job):
        check(label, ok, detail)
    check("only known inputs (no start/end image, no base/edit video)", set(inp) <= KNOWN_INPUTS,
          ", ".join(sorted(set(inp) - KNOWN_INPUTS)) or "ok")
    if inp.get("draft"):  # fal Seedance draft: a 480p preview with a draft_id, completable at 1080p within 14 days
        check("draft only where the provider has one", route.drafts, route.name)
        check("draft resolution == 480p", inp["resolution"] == "480p", inp["resolution"])
    else:
        check(f"resolution == {' or '.join(route.resolutions)}", inp["resolution"] in route.resolutions, inp["resolution"])
    check("aspect ratio allowed", inp["aspect_ratio"] in route.aspects, inp["aspect_ratio"])

    check(f"image count <= {route.image_max}", route.image_min <= len(images) <= route.image_max,
          f"{len(images)} images")
    exts, codecs = route.image_exts, route.image_codecs
    for i, p in enumerate(images, 1):
        t = route.tag("image", i)
        if not p.exists():
            check(f"{t} exists", False, rel(p))
            continue
        st = ((probe(p) or {}).get("streams") or [{}])[0]
        w, h, codec, size = st.get("width", 0), st.get("height", 0), st.get("codec_name", "?"), p.stat().st_size
        print(f"  {t:<9} {rel(p):40s} {w}x{h}  {codec}  {size / MB:.1f} MB")
        fmt_ok = p.suffix.lower() in exts and codec in codecs and size <= 30 * MB
        if route.image_rules:  # Kling: min side 300 px, aspect 2:5-5:2; Seedance on fal publishes no pixel rule
            check(f"{t} jpg/png, <=30 MB, min side >=300, aspect 2:5-5:2",
                  fmt_ok and min(w, h) >= 300 and 0.4 <= w / max(h, 1) <= 2.5,
                  f"{codec} {size / MB:.1f} MB {w}x{h} aspect {w / max(h, 1):.2f}")
            continue
        check(f"{t} jpg/png{'/webp' if '.webp' in exts else ''}, <=30 MB", fmt_ok,
              f"{codec} {size / MB:.1f} MB {w}x{h} aspect {w / max(h, 1):.2f}")
        if route.image_px:
            lo, hi = route.image_px
            check(f"{t} sides {lo}-{hi} px", lo <= min(w, h) and max(w, h) <= hi, f"{w}x{h}")
        if route.image_mp:
            check(f"{t} <= {route.image_mp:g} megapixels", w * h <= route.image_mp * 1e6, f"{w * h / 1e6:.1f}")

    video_durs, video_has_audio = [], []
    lo_v = route.video_min  # Seedance takes a job with no guide video (the ledger says so beside a final)
    check(f"{lo_v}-{route.video_max} reference videos", lo_v <= len(videos) <= route.video_max, f"{len(videos)} videos")
    for i, p in enumerate(videos, 1):
        t = route.tag("video", i)
        if not p.exists():
            check(f"{t} exists", False, rel(p))
            continue
        info = probe(p) or {}
        v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
        aus = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
        w, h, rate = v.get("width", 0), v.get("height", 0), fps(v.get("r_frame_rate", "0/1"))
        dur, size = float(info.get("format", {}).get("duration", 0)), p.stat().st_size
        video_durs.append(dur)
        video_has_audio.append(bool(aus))
        audio = ", ".join(f"{a['codec_name']} {a.get('channels', '?')}ch" for a in aus) or "NO AUDIO"
        print(f"  {t:<9} {rel(p):40s} {w}x{h}  {rate:g} fps  {dur:.2f} s  {v.get('codec_name', '?')}"
              f" + audio {audio}  {size / MB:.1f} MB")
        lo_fps, hi_fps = route.fps_range
        fps_label = f"{lo_fps:g}-{hi_fps:g} fps" if hi_fps < 1000 else f">={lo_fps:g} fps"
        (lo_s, hi_s), (lo_px, hi_px) = route.video_s, route.video_px
        check(f"{t} mp4/mov, {lo_s:g}-{hi_s:g} s, sides {lo_px}-{hi_px} px, <={route.video_mb} MB, aspect 2:5-5:2, "
              f"{fps_label}",
              p.suffix.lower() in (".mp4", ".mov") and lo_s <= dur <= hi_s and lo_px <= min(w, h) and max(w, h) <= hi_px
              and size <= route.video_mb * MB and 0.4 <= w / max(h, 1) <= 2.5 and lo_fps <= rate <= hi_fps,
              f"{dur:.2f} s {w}x{h} {rate:g} fps {size / MB:.1f} MB")
        if aus:
            check(f"{t} has an audio stream", True, audio)
        elif inp.get("keep_original_sound"):
            warns.append(f"{t} has no audio stream; the user wants the pre-vis audio on the reference")
    check(f"reference videos total <= {route.video_total:g} s", sum(video_durs) <= route.video_total,
          f"{sum(video_durs):.2f} s")
    if videos and route.guide_is_length:
        check(f"duration allowed ({route.durations_label}) and == round(reference video length)",
              inp["duration"] in route.durations and inp["duration"] == round(sum(video_durs)),
              f"duration {inp['duration']}, video {sum(video_durs):.2f} s")
    else:
        check(f"duration allowed ({route.durations_label})" + ("" if videos else ", no reference video"), inp["duration"] in route.durations,
              f"duration {inp['duration']}")

    if route.audio:
        lo, hi = route.audio_s
        check(f"audio count <= {route.audio_max}", len(audios) <= route.audio_max, f"{len(audios)} audios")
        heard = 0.0
        for i, p in enumerate(audios, 1):
            t = route.tag("audio", i)
            if not p.exists():
                check(f"{t} exists", False, rel(p))
                continue
            info = probe(p) or {}
            a = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), {})
            dur, size = float(info.get("format", {}).get("duration", 0)), p.stat().st_size
            heard += dur
            print(f"  {t:<9} {rel(p):40s} {a.get('codec_name', '?')} {a.get('channels', '?')}ch"
                  f"  {dur:.2f} s  {size / MB:.2f} MB")
            check(f"{t} mp3/wav, {lo:g}-{hi:g} s",
                  p.suffix.lower() in (".mp3", ".wav") and (a.get("codec_name") == "mp3" or
                                                            str(a.get("codec_name", "")).startswith("pcm_"))
                  and lo <= dur <= hi, f"{a.get('codec_name')} {dur:.2f} s")
        if most := route.audio_total:
            check(f"sounds total <= {most:g} s", heard <= most + 0.5, f"{heard:.2f} s")
    check(f"<= {route.max_files} files in total", len(images) + len(videos) + len(audios) <= route.max_files,
          f"{len(images) + len(videos) + len(audios)} files")
    if route.keep_sound:
        check(f"{route.keep_sound} is true/false and has a video", isinstance(inp.get("keep_original_sound", False), bool)
              and (not keep or bool(videos)), str(keep).lower())
        if keep and not all(video_has_audio):
            warns.append(f"{route.keep_sound} is on but a reference video has no audio stream")

    text, sample, leftovers = convert_prompt(prompt, route)
    words, chars = len(text.split()), len(text)
    counts = {"image": len(images), "video": len(videos), "audio": len(audios)}
    if sample:
        print("  tags     " + ", ".join(f"{a} -> {b}" for a, b in sample) + "  (first 3 conversions)")
    print(f"  prompt   {words} words, {chars} chars" + (f" / {route.prompt_cap}" if route.prompt_cap else
                                                        f" ({route.prompt_note})"))
    if route.prompt_cap:
        check(f"prompt <= {route.prompt_cap:,} chars", chars <= route.prompt_cap, f"{chars}")
    if route.prompt_warn and chars > route.prompt_warn:
        warns.append(f"prompt is {chars} chars, over the {route.prompt_warn:,}-char unverified limit; the working "
                     f"ByteDance-node prompt was 28,600 characters, so do not trim on this account; sent as-is")
    check("every tag converts to the route's style", not leftovers, ", ".join(sorted(set(leftovers))) or "clean")
    bare = route.bare_labels  # Seedance routes: image_1 / video_1 / audio_1 count as naming a file

    def named(k, n):
        return bool(re.search(re.escape(route.tag(k, n)) + r"(?!\d)", text)) or \
            (bare and re.search(rf"(?<![A-Za-z0-9_]){k}_{n}(?![0-9])", text) is not None)
    missing = [route.tag(k, n) + (f" / {k}_{n}" if bare else "") for k in KINDS for n in range(1, counts[k] + 1)
               if not named(k, n)]
    check("prompt names every attached file", not missing, ", ".join(missing) or "all named")
    extra = sorted({m.group(0) for m in route.tag_re.finditer(text) if int(m.group(2)) > counts[route.kind_of(m)]})
    if bare:
        extra += sorted({m.group(0) for m in BARE_LABEL.finditer(text) if int(m.group(2)) > counts[m.group(1)]})
    check("prompt names no tag beyond the attached files", not extra, ", ".join(extra) or "none")
    check("prompt never says 'edit @video' (edit mode keeps the clay look)",
          not re.search(r"\bedit\s+(?:@video|video_\d)", text, re.I), "")

    secs, ref_s, rate = route.price(inp, video_durs)
    usd = round(secs * rate, 2) if rate else None
    pr = job.get("price", {})
    check("job.json price matches the computed price",
          rate is not None and pr.get("rate_per_s") == rate and pr.get("billed_seconds") == secs and pr.get("usd") == usd,
          f"job.json {pr} vs computed {secs} s x ${rate} = ${usd}")

    print("  checks")
    for label, ok, detail in checks:
        print(f"    [{'OK' if ok else 'FAIL'}] {label}" + (f"  ({detail})" if detail else ""))
    for w in warns:
        print(f"    [WARN] {w}")
    lint_res = None
    if route.lint:  # the Seedance grammar; Kling prompts use another layout
        lint_mod = load_lint()
        lint_res = lint_mod.lint(prompt, len(images), len(videos), len(audios), inp["duration"],
                                 conceit=lint_mod.job_conceit(job_dir), track=lint_mod.job_track(job_dir))  # job.json `handoff` + jobs.json shots
        print(*lint_mod.summary_lines(lint_res), sep="\n")  # advisory: the director sees it with the price line
    note = route.extra_cost(job_dir, audios, usd) if route.extra_cost and usd is not None else ""
    print(f"  Billed {inp['duration']} s out + {ref_s} s ref = {secs} s x ${rate} = "
          + (f"${usd:.2f}" if usd is not None else "unknown (no rate for this resolution)") + note)
    problems = [label + (f" ({detail})" if detail else "") for label, ok, detail in checks if not ok]
    return problems, {"text": text, "usd": usd, "keep": keep, "images": images, "videos": videos, "audios": audios,
                      "video_durs": video_durs, "origin": origin or {}, "lint": lint_res, "lint_ok": lint_res is None or lint_res["ok"]}


# ---------------------------------------------------------------- run (shared)

def send(route, job_dir, args, job, inp, prompt, media, read, rq, s, key):
    """Everything up to the one paid submission: the request (store.PaidRequest). Refuses before any upload when the
    files or the price are not the ones that were confirmed."""
    no_open_request(job_dir, args.not_made)
    package = job_dir / "package.json"
    package = package.read_bytes() if package.is_file() else None  # it only names what is sent (fp.sent_facts)
    with copies_folder() as folder:
        own, (media, origin, read) = media, private_copy(media, folder, read)
        files = sent_files(job_dir, inp, own, read)
        check_mark(args.confirmed, job_dir, route.name, job, files)
        problems, ctx = preflight(route, job, inp, prompt, media, job_dir, origin)
        gate_ok, gate_line = ledger_gate(job_dir)
        print("  " + gate_line)
        if not gate_ok:  # the run cannot be what it says; nothing uploaded or billed
            problems.append(gate_line)
        if problems:
            sys.exit("NOT READY:\n  " + "\n  ".join(problems))
        check_price(args.confirmed, ctx["usd"])
        lint_override = (args.lint_override or "").strip() or None
        if not ctx["lint_ok"] and not lint_override:  # refuse before any upload or charge
            sys.exit("LINT FAILED: the prompt does not pass the seedance-prompt-writing lint (failure lines above). "
                     "--go is refused; nothing was uploaded or billed. Fix the prompt, or pass "
                     "--lint-override \"<reason>\" (a non-empty reason, written into take_N.json).")
        prompt_lint = None if ctx["lint"] is None else {
            "ok": ctx["lint"]["ok"], "override": None if ctx["lint"]["ok"] else lint_override,
            "failures": ctx["lint"]["failures"]}
        kept = sent_record(job_dir, job, {k: f for k, f in files.items() if k == "prompt" or route.audio
                                          or not k.startswith("audio ")}, package)
        ctx = {**ctx, "origin": origin, "held": held(media, read)}
        urls = {str(p): sends.upload(route, p, ctx, job_dir, lambda x: route.provider.upload(rq, s, key, x))
                for k in route.body_kinds for p in ctx[f"{k}s"]}
        prep = route.prepare(rq, s, key, ctx, job_dir) if route.prepare else {}  # e.g. fal's voice id
        body = route.build(ctx, inp, urls, job, prep)
        q = route.quote(rq, s, key, body, ctx)
        if q:
            print("  " + q)
        with asking(job_dir):  # written before it is asked for: whatever happens now, it is known
            r = store.ask(job_dir, route.name, f"{inp['duration']} s at {inp['resolution']}", ctx["usd"], kept)

            def submit():
                extra = route.submit(rq, s, key, body, job)  # exactly once; exits on any doubt, never retries
                return store.id_of(extra), extra
            r = answered(r, submit, {"prompt_lint": prompt_lint} if prompt_lint else {},
                         "request {pid} submitted -> take_{n}.json (resume with --resume {pid})")
        return moved(r, store.keep(r, {
            "inputs": {k: v for k, v in body.items() if k != "prompt"},
            "local_files": {os.path.relpath(origin[Path(k)], job_dir).replace("\\", "/"): v for k, v in urls.items()},
            "prompt_file": inp.get("prompt_file") or "prompt.txt", "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
            "sent_prompt_sha256": hashlib.sha256(ctx["text"].encode("utf-8")).hexdigest(),
            "prompt_words": len(ctx["text"].split()), "prompt_chars": len(ctx["text"]),
            "quote": q, **({"prepared": prep} if prep else {})}))


def answered(r, submit, more, said):
    """The request `r` goes out, once, and what is known of it afterwards is in its record. submit(): (its id, what else the
    provider told); said: the line for the run's log."""
    try:
        pid, extra = submit()
    except NotMade as e:
        left = unwritten(lambda: store.refuse(r))
        raise NotMade(f"{e}\n  note: the record of version {r.take} could not be removed ({left})") if left else e
    except NoAnswer as e:
        left = unwritten(lambda: moved(r, store.lose(r, e.pid)))
        raise NoAnswer(f"{e}\n  note: its id {e.pid} could not be written to version {r.take} ({left})") if left else e
    try:
        r = moved(r, store.answer(r, pid, {**extra, **more}))  # the id first, before anything else
    finally:  # into the run's log whatever became of the record; an output that is closed costs neither
        with contextlib.suppress(OSError, ValueError):
            print("  " + said.format(pid=pid, n=r.take), flush=True)
    return r


def moved(was, r):
    """`r`, what a step made of the request `was`. When its file was held by another program it is kept under another number
    by now; the desk goes by this line."""
    if r.take != was.take:
        with contextlib.suppress(OSError, ValueError):
            print(f"  the record of this request is take_{r.take}.json from here on", flush=True)
    return r


@contextlib.contextmanager
def only_its_kind():
    """A connection that fails ends the run with the kind of the error alone: its text can hold the key or a signed address."""
    import requests
    try:
        yield
    except requests.RequestException as e:
        sys.exit(f"STOPPED: the connection to the provider failed ({type(e).__name__}). A request that was submitted is not lost: "
                 f"--resume <its request id> fetches it, no new charge.")


def unwritten(step):
    """Why a step after the provider's word could not be written, or None: it never hides that word."""
    try:
        step()
    except Exception as e:
        return str(e) if isinstance(e, base.UserError) else type(e).__name__


@contextlib.contextmanager
def asking(job_dir):
    """Held (store.send_lock) from before the paid request goes out until its answer is written: everyone else sees that this
    run still waits, two runs never ask at once, and the system lets go of it when the run is killed."""
    lock = store.send_lock(job_dir)
    if not store.got(lock, 2):
        sys.exit("NOT SENT: another run of this take still waits for the provider's answer. Nothing was billed.")
    try:
        no_open_request(job_dir, mine=True)  # one may have been asked for while this run checked and uploaded
        yield
    finally:
        lock.release()


def no_open_request(job_dir, not_made=None, mine=False):
    """Ends a new --go while an earlier request of this job is open: it may have been charged. not_made: the take whose
    request the director looked up and found was not made. mine: the caller holds asking()."""
    try:
        if not_made is not None:
            try:
                store.clear(job_dir, not_made)
            except store.StepRefused as e:
                sys.exit(f"NOT SENT: {e} Nothing was uploaded or billed.")
        still = store.open_of(job_dir, waits=False if mine else None)
        if any(r.state == store.WHOSE for r in still):
            raise base.Unreadable
    except Exception as e:
        sys.exit(f"NOT SENT: the earlier requests of this take could not be read ({type(e).__name__}). Nothing was uploaded "
                 f"or billed.")
    if still:
        r = still[0]
        there = r.comfy or f"If it is there: --resume <its request id> --take {r.take}, no new charge."
        how = {store.UNCLEAR: f" {there} If it was not made: --go --not-made {r.take}",
               store.DAMAGED: f" If it was not made: --go --not-made {r.take}, which sets the damaged record aside"}
        sys.exit(f"NOT SENT: {r.said}{how.get(r.state, '')}")


def sent_record(job_dir, job, files, package):
    """What take_N.json keeps of what is sent (fp.sent_record), for whoever registers the take. While the ledger does not
    read, the bare facts (`unread`): fp.sent_of tells them when it does."""
    kept = None
    with contextlib.suppress(Exception):
        kept = load_fp().sent_record(job_dir, job, files, package)
    if kept:
        return kept
    print("  ledger: it does not read at this moment: what is sent is kept beside the request and told when it does")
    return {"grade": None, "made_with": None, "unread": {
        "spec": job, "package": package.decode("utf-8", "replace") if package else None,
        "files": {k: [os.path.relpath(f, job_dir).replace("\\", "/") if f.drive == job_dir.drive else str(f), sha]
                  for k, (f, sha) in files.items()}}}


def run(route, job_dir, args, loaded=(), found=None):
    """loaded: what a new run sends, as load() read it; found: with --resume, take_for's answer."""
    import requests
    key, _ = sends.read_key(route.provider.key_env, route.provider.key_file)
    if not key:
        sys.exit(f"no {route.name} key ({route.provider.key_env} or {route.provider.key_file.name})")
    s = requests.Session()
    opened = False  # an id read off the provider's page, for a request that is open here: not its own until it is answered for
    if args.resume:
        r, opened = found  # r None: no record here has this id
        rec = r.record if r else {}
        if not rec or opened or not route.provider.can_poll(rec):
            rec = {**rec, "route": route.name, **route.rec_for_id(args.resume)}
    else:
        r = send(route, job_dir, args, *loaded, requests, s, key)
        rec = r.record

    pid = store.id_of(rec)
    t0, last, backoff = time.time(), 0.0, 2
    while True:
        if time.time() - t0 > TIMEOUT_S:
            sys.exit(f"still running after {TIMEOUT_S // 60} min (a client timeout is not a failure); "
                     f"resume with --resume {pid}")
        try:
            state, info = route.provider.fetch(requests, s, key, rec)
        except requests.RequestException as e:
            state, info = "retry", type(e).__name__
        if opened and state != "retry":
            said = re.search(r"HTTP \d{3}\b", info) if state == "stop" else \
                re.search(r"HTTP 404\b", str(info[0])) if state == "failed" else None
            if state == "stop" or said:  # not known there, or not given: the take stays open
                sys.exit(f"NOT FETCHED: the provider gave no video for the request {pid}{f' ({said[0]})' if said else ''}. Look at the id on its "
                         f"own page. Version {r.take} stays as it is.")
            try:
                n, r = r.take, store.find(job_dir, r.take, pid)
            except base.UserError as e:
                sys.exit(f"NOT FETCHED: {e}")
            if r is None:
                sys.exit(f"NOT FETCHED: the request of version {n} is not open any more. Look again.")
            opened = False
        if state in ("done", "failed"):  # with the address it was fetched at
            r = store.adopt(job_dir, rec) if r is None else r if rec == r.record else moved(r, store.keep(r, rec))
        if state == "done":
            url, data = info
            break
        if state == "failed":
            status, error, data = info
            r = moved(r, store.fail(r, status, error, data))
            ledger_take(r, r.file, route.name, error=f"{status}: {str(error)[:300]}")
            sys.exit(f"request {pid} {status}: {error}")
        if state == "stop":
            sys.exit(f"poll stopped: {info}; it may still be running; resume with --resume {pid}")
        if state == "retry":
            print(f"  poll: {info}; retrying in {backoff} s")
            time.sleep(backoff)
            backoff = min(60, backoff * 2)
            continue
        backoff = 2
        if time.time() - last >= REPORT_S:
            last = time.time()
            print(f"  {info}  {time.time() - t0:.0f} s")
        time.sleep(POLL_S)

    bring(r, url, data, lambda part: sends.download(requests, url, part), route.name, t0)


def bring(r, url, final, download, route, t0):
    """The video of a request whose provider is done with it: fetched whole, looked at, put in its place and registered."""
    r = moved(r, store.done(r, url, final))  # a failed download can be retried with --resume
    part = r.video.with_suffix(".mp4.part")
    download(part)
    info = probe(part) or {}
    v = next((st for st in info.get("streams", []) if st.get("codec_type") == "video"), {})
    aus = [st for st in info.get("streams", []) if st.get("codec_type") == "audio"]
    res = {"duration_s": float(info.get("format", {}).get("duration", 0)), "width": v.get("width"),
           "height": v.get("height"), "fps": fps(v.get("r_frame_rate", "0/1")),
           "audio_streams": [f"{a['codec_name']} {a.get('channels', '?')}ch" for a in aus]}
    r = moved(r, store.keep(r, {"result": res}))  # the last word of the record: its number is the video's
    r = store.fetch(r, part)
    dst = r.video
    print(f"done in {time.time() - t0:.0f} s -> {dst}")
    print(f"  {res['duration_s']:.2f} s  {res['width']}x{res['height']}  {res['fps']:g} fps  "
          f"audio: {', '.join(res['audio_streams']) or 'none'}")
    ledger_take(r, dst, route)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # the price line carries a non-cp1252 sign
    ap = argparse.ArgumentParser(allow_abbrev=False)  # "--g" must never read as --go
    ap.add_argument("job")
    ap.add_argument("--go", action="store_true", help="submit the PAID request for one version")
    ap.add_argument("--resume", metavar="REQUEST_ID", help="poll and download an existing request (no new charge)")
    ap.add_argument("--route", choices=sorted(ROUTES), help="override the take's route")
    ap.add_argument("--lint-override", metavar="REASON",
                    help="with --go: run although the prompt lint failed; the reason is written into take_N.json")
    ap.add_argument("--confirmed", metavar="JSON", type=confirmed_text,
                    help="with --go: the price that was confirmed and the mark of what it was for; anything else is not sent")
    ap.add_argument("--not-made", metavar="N", type=int,
                    help="with --go: you looked at the provider's page, and the request of version N that got no answer was not made")
    ap.add_argument("--take", metavar="N", type=int,
                    help="with --resume: the id is that of version N, which got no answer")
    args = ap.parse_args()
    if args.go and "FILM_DESK_PANEL" in os.environ:  # set at all, even to nothing
        sys.exit("refused: a paid run cannot be started from a conversation on the desk. The director starts it.")
    job_dir = Path(args.job).resolve() if Path(args.job).is_absolute() else (Path.cwd() / args.job).resolve()
    if not (job_dir / "job.json").exists() and not store.numbers(job_dir):
        job_dir = (ROOT / args.job).resolve()
    found, loaded = None, ()
    if args.resume:  # the request's own record says where it went; the job may name another route by now, or nothing
        found = take_for(job_dir, args.resume, args.take)
        if found[0] and found[0].comfy:
            sys.exit(f"NOT FETCHED: {found[0].comfy}")
        name = (found[0].record.get("route") if found[0] else None) or args.route
        if not name:
            with contextlib.suppress(OSError, ValueError, AttributeError):
                name = json.loads((job_dir / "job.json").read_text(encoding="utf-8")).get("route")
    else:
        loaded = job, inp, prompt, media, read = load(job_dir)
        name = args.route or job.get("route")
    if name and not isinstance(name, str):
        sys.exit(f"NOT READY: the {'record of this request' if args.resume else 'job.json'} does not name its route in "
                 f"words, so nothing was asked of any provider.")
    if name not in ROUTES:
        sys.exit(f'NOT READY: {"no record of this request, and " if args.resume else ""}job.json names '
                 f'{"no route" if not name else "an unknown route " + repr(name)}; set "route" '
                 f'({", ".join(f"{m.route} for {m.title}" for m in paid.PAID.values())}) or pass --route. Known: {", ".join(sorted(ROUTES))}')
    route = ROUTES[name]
    if args.go or args.resume:
        with only_its_kind():
            run(route, job_dir, args, loaded, found)
        return
    with copies_folder() as folder:  # what is checked and uploaded is one private copy, as when it is sent
        media, origin, read = private_copy(media, folder, read)
        dry_run(route, job_dir, job, inp, prompt, media, origin, read)


def dry_run(route, job_dir, job, inp, prompt, media, origin, read):
    problems, ctx = preflight(route, job, inp, prompt, media, job_dir, origin)
    ctx["held"] = held(media, read)
    gate_ok, gate_line = ledger_gate(job_dir)
    print("  " + gate_line + ("" if gate_ok else " (--go will be refused)"))  # informational on a dry run
    key, src = sends.read_key(route.provider.key_env, route.provider.key_file)
    print(f"  key      " + (f"{route.name} key found ({src}, value not shown)" if key else f"no {route.name} key yet"))
    if problems:
        sys.exit("NOT READY:\n  " + "\n  ".join(problems))
    if route.dry_quote:
        if key:
            import requests
            with only_its_kind():
                print("  " + route.dry_quote(route, requests, requests.Session(), key, job_dir, inp, ctx))
        else:
            print(f"  {route.name} quote: skipped, no {route.name} key yet")
    print("dry run OK - nothing submitted" + ("" if ctx.get("lint_ok", True) else
          " (prompt lint FAILED: --go is refused unless --lint-override \"<reason>\" is given)"))


if __name__ == "__main__":
    main()
