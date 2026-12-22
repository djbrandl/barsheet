"""Run one film job (Seedance 2.5; the Kling 4.0 routes stay in code, never as a default) over HTTP: fal, WaveSpeed or Replicate. No ComfyUI.

    python pipelines/film/tools/seedance_http.py <job folder>                    # dry run: checks, inputs, price (+ the route's quote)
    python pipelines/film/tools/seedance_http.py <job folder> --go               # PAID: upload, submit ONCE, poll, save take_N.mp4
    python pipelines/film/tools/seedance_http.py <job folder> --resume <id>      # no new charge: poll and download an existing request
    add --route fal-seedance|fal-kling|wavespeed|replicate   # override the job's route; a job with no route is refused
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
import math
import os
import re
import secrets
import shutil
import subprocess
import sys
import stat
import tempfile
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
UA = "Mozilla/5.0"  # Replicate's API answered 403 to urllib's default agent (2026-10-31)
ASPECTS = {"16:9", "9:16", "1:1", "21:9"}
KNOWN_INPUTS = {"prompt_file", "duration", "resolution", "aspect_ratio", "reference_images", "reference_videos",
                "reference_audios", "keep_original_sound", "generate_audio", "draft"}
MB = 1_000_000  # decimal MB: the stricter reading of every size limit
POLL_S, REPORT_S, TIMEOUT_S = 5, 15, 60 * 60
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".mp4": "video/mp4",
        ".mov": "video/quicktime", ".mp3": "audio/mpeg", ".wav": "audio/wav"}
KINDS = ("image", "video", "audio")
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


def load(job_dir):
    """(job.json, its inputs, the prompt, the media, {"prompt": the sha1 of the prompt as read}): each file is read once,
    so what is checked is what is sent."""
    job = json.loads((job_dir / "job.json").read_text(encoding="utf-8"))
    inp = job["inputs"]
    prompt_file = (job_dir / inp["prompt_file"]).resolve()
    world = next((d for d in (job_dir, *job_dir.parents) if (d / "production.json").is_file()), job_dir)
    if not prompt_file.is_relative_to(world):  # a job.json from an archive can name any file of this PC
        sys.exit("NOT READY: the prompt that job.json names lies outside this world. Nothing was read or sent.")
    words = prompt_file.read_bytes()
    prompt = words.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n").strip()
    media = {k: [(job_dir / p).resolve() for p in inp.get(f"reference_{k}s", [])] for k in KINDS}
    return job, inp, prompt, media, {"prompt": hashlib.sha1(words).hexdigest()}


def private_copy(media, folder, read):
    """The media copied into `folder`: (the same lists of the copies, copy -> original, `read` with each copy's sha1).
    What is checked, priced and uploaded is the copy, whatever is written to the job meanwhile."""
    copies, origin, read = {k: [] for k in KINDS}, {}, dict(read)
    for k in KINDS:
        for i, p in enumerate(media[k], 1):
            dst = Path(folder) / f"{k}_{i}" / p.name
            if p.is_file():
                dst.parent.mkdir()
                shutil.copyfile(p, dst)
                read[f"{k} {i}"] = hashlib.sha1(dst.read_bytes()).hexdigest()
            copies[k].append(dst)
            origin[dst] = p
    return copies, origin, read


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


def read_key(env, path):
    if os.environ.get(env, "").strip():
        return os.environ[env].strip(), f"env {env}"
    if path.exists() and path.read_text(encoding="utf-8").strip():
        return path.read_text(encoding="utf-8").strip(), path.name
    return None, None


def rjson(r):
    try:
        return r.json()
    except ValueError:
        return {"message": r.text[:300]}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sent_files(job_dir, inp, own, read):
    """What a run sends, by name: {"prompt", "image 1", ...: (the job's own file, the sha1 of the bytes sent)}."""
    return {"prompt": ((job_dir / inp["prompt_file"]).resolve(), read["prompt"]),
            **{f"{k} {i}": (p, read.get(f"{k} {i}")) for k in KINDS for i, p in enumerate(own[k], 1)}}


def check_mark(said, job_dir, route, job, files):
    """Ends the run, before anything is uploaded, when what was read is not what the press was shown. said None: a run
    from the terminal, with nothing confirmed beside it."""
    if not said:
        return
    now = load_fp().run_mark(job_dir, route, job, files)
    other = sorted(k for k in {*now, *said["mark"]} if now.get(k) != said["mark"].get(k))
    if other:
        sys.exit(f"NOT SENT: the job changed after its price was confirmed ({', '.join(other)}). Nothing was uploaded or "
                 f"billed. Start the take again.")


def check_price(said, usd):
    if said and (usd is None or round(usd * 100) != said["cents"]):
        sys.exit(f"NOT SENT: this take costs {'an unknown price' if usd is None else f'${usd:.2f}'} and "
                 f"${said['cents'] / 100:.2f} was confirmed. Nothing was uploaded or billed. Start the take again.")


def cached_upload(route, path, job_dir, do_upload, original=None):
    """Reuse an upload of the same bytes on the same route while the host still keeps it. path: a private copy, so that
    the bytes hashed are the bytes uploaded; original: where it came from. An entry without `copied` was written before
    that was so: its URL may hold other bytes, and it is not used."""
    if route.cache_days <= 0:
        url = do_upload()
        print(f"  uploaded {path.name} -> {url}")
        return url
    cache_file = job_dir / f"{route.cache_name}_uploads.json"
    cache = json.loads(cache_file.read_text(encoding="utf-8")) if cache_file.exists() else {}
    digest = sha256(path)
    hit = cache.get(digest)
    if hit and hit.get("copied") and time.time() - hit["uploaded_epoch"] < route.cache_days * 86400:
        return hit["url"]
    url = do_upload()
    cache[digest] = {"file": os.path.relpath(original or path, job_dir).replace("\\", "/"), "size": path.stat().st_size,
                     "url": url, "copied": True, "uploaded_epoch": time.time(),
                     "uploaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    write_record(cache_file, cache)
    print(f"  uploaded {path.name} -> {url}")
    return url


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


def ledger_take(job_dir, path, rec, route, error=None):
    """Register the take with scripts/film_production/fp.py (record_take): usd = the run's price estimate, unless the
    provider failed the request (usd unknown until the dashboard confirms). Printed, never raised: the take is paid."""
    try:
        msg = load_fp().record_take(job_dir, path, usd=None if error else rec.get("price_estimate_usd"),
                             request_id=rec.get("prediction_id"), route=route.name, lint=rec.get("prompt_lint"),
                             error=error)
    except Exception as e:  # a broken ledger module must not lose a paid take; the file is on disk either way
        msg = f"ledger: {type(e).__name__}: {e}; take not registered (fp take ... add {path})"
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
    text = SRC_TAG.sub(sub, text)
    leftovers = [t for t in ANY_TAG.findall(text) if not route.tag_re.fullmatch(t)]
    return text, sample, leftovers


def next_take(job_dir):
    nums = [int(m.group(1)) for f in job_dir.glob("take_*.*") if (m := re.fullmatch(r"take_(\d+)\.(mp4|json)", f.name))]
    return max(nums, default=0) + 1


def take_for(job_dir, pid, take=None):
    """(N, its record, whether that request is open) of request `pid`; for an id read off the provider's page, of the
    request here that is open (fp.which_open; take: the one it was said to be); else (the next N, None, False)."""
    for f in sorted(job_dir.glob("take_*.json")):
        m = re.fullmatch(r"take_(\d+)\.json", f.name)
        try:
            rec = json.loads(f.read_text(encoding="utf-8")) if m else None
        except (OSError, ValueError):
            continue
        if isinstance(rec, dict) and rec.get("prediction_id") == pid:
            return int(m.group(1)), rec, False
    fp = load_fp()
    try:
        if held := fp.request_held(job_dir, pid):
            sys.exit(f"NOT FETCHED: {held}")
        n = fp.which_open(job_dir, take)
        return (n, fp.run_file(job_dir / f"take_{n}.json"), True) if n is not None else (next_take(job_dir), None, False)
    except fp.UserError as e:
        sys.exit(f"NOT FETCHED: {str(e).replace('--asked N', '--take N')}")
    except (fp.LedgerError, OSError, ValueError) as e:
        sys.exit(f"NOT FETCHED: the requests of this job could not be read ({type(e).__name__})")


def write_record(path, rec):
    """Beside, then swapped whole: a run that is killed never leaves half a record."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    for wait in (0.05, 0.2, 0.5, 1, 2, 4, None):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:  # on Windows: a reader has it open for this moment
            if wait is None:
                raise
            time.sleep(wait)


class NotMade(SystemExit):
    """The provider refused the request itself: nothing was made or billed."""


class NoAnswer(SystemExit):
    """Nobody can tell whether the request was made. pid: its id, when the unclear answer held one."""

    def __init__(self, text, pid=None):
        super().__init__(text)
        self.pid = pid if isinstance(pid, str) and pid else None


# ---------------------------------------------------------------- where a key may go

def own_address(url, home):
    """url, when it is on the provider's own host over https (home: the route's fixed address), else None. A record can come
    from someone else's archive, so its address is only words until this has read it."""
    if not isinstance(url, str) or not re.fullmatch(r"[!-~]+", url) or "\\" in url:
        return None
    try:
        at = urllib.parse.urlsplit(url)
    except ValueError:
        return None
    return url if (at.scheme, at.netloc) == ("https", urllib.parse.urlsplit(home).netloc) else None


def key_get(s, url, home, headers):
    """One GET that carries the provider's key: only to its own host, and no redirect is followed with it."""
    if not own_address(url, home):
        sys.exit("NOT FETCHED: the record of this request names an address that is not the provider's own. The key was not "
                 "sent there, and nothing was fetched.")
    r = s.get(url, headers=headers, timeout=60, allow_redirects=False)
    if 300 <= r.status_code < 400:
        sys.exit("NOT FETCHED: the provider's address sent the request on to another one. The key was not sent there, and "
                 "nothing was fetched.")
    return r


def in_path(pid):
    return urllib.parse.quote(str(pid), safe="")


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
        check("draft only on fal Seedance", route.name == "fal-seedance", route.name)
        check("draft resolution == 480p", inp["resolution"] == "480p", inp["resolution"])
    else:
        check("resolution == 720p", inp["resolution"] == "720p", inp["resolution"])
    check("aspect ratio allowed", inp["aspect_ratio"] in ASPECTS, inp["aspect_ratio"])

    check(f"image count <= {route.image_max}", 1 <= len(images) <= route.image_max, f"{len(images)} images")
    for i, p in enumerate(images, 1):
        t = route.tag("image", i)
        if not p.exists():
            check(f"{t} exists", False, rel(p))
            continue
        st = ((probe(p) or {}).get("streams") or [{}])[0]
        w, h, codec, size = st.get("width", 0), st.get("height", 0), st.get("codec_name", "?"), p.stat().st_size
        print(f"  {t:<9} {rel(p):40s} {w}x{h}  {codec}  {size / MB:.1f} MB")
        fmt_ok = p.suffix.lower() in (".png", ".jpg", ".jpeg") and codec in ("png", "mjpeg") and size <= 30 * MB
        if route.image_rules:  # Kling: min side 300 px, aspect 2:5-5:2; Seedance on fal publishes no pixel rule
            check(f"{t} jpg/png, <=30 MB, min side >=300, aspect 2:5-5:2",
                  fmt_ok and min(w, h) >= 300 and 0.4 <= w / max(h, 1) <= 2.5,
                  f"{codec} {size / MB:.1f} MB {w}x{h} aspect {w / max(h, 1):.2f}")
            continue
        check(f"{t} jpg/png, <=30 MB", fmt_ok,
              f"{codec} {size / MB:.1f} MB {w}x{h} aspect {w / max(h, 1):.2f}")

    video_durs, video_has_audio = [], []
    lo_v = getattr(route, "video_min", 1)  # Seedance takes a job with no guide video (the ledger says so beside a final)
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
    if videos:
        check(f"duration allowed ({route.durations_label}) and == round(reference video length)",
              inp["duration"] in route.durations and inp["duration"] == round(sum(video_durs)),
              f"duration {inp['duration']}, video {sum(video_durs):.2f} s")
    else:
        check(f"duration allowed ({route.durations_label}), no reference video", inp["duration"] in route.durations,
              f"duration {inp['duration']}")

    if route.audio:
        lo, hi = route.audio_s
        check(f"audio count <= {route.audio_max}", len(audios) <= route.audio_max, f"{len(audios)} audios")
        for i, p in enumerate(audios, 1):
            t = route.tag("audio", i)
            if not p.exists():
                check(f"{t} exists", False, rel(p))
                continue
            info = probe(p) or {}
            a = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), {})
            dur, size = float(info.get("format", {}).get("duration", 0)), p.stat().st_size
            print(f"  {t:<9} {rel(p):40s} {a.get('codec_name', '?')} {a.get('channels', '?')}ch"
                  f"  {dur:.2f} s  {size / MB:.2f} MB")
            check(f"{t} mp3/wav, {lo:g}-{hi:g} s",
                  p.suffix.lower() in (".mp3", ".wav") and (a.get("codec_name") == "mp3" or
                                                            str(a.get("codec_name", "")).startswith("pcm_"))
                  and lo <= dur <= hi, f"{a.get('codec_name')} {dur:.2f} s")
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
    bare = getattr(route, "bare_labels", False)  # Seedance routes: image_1 / video_1 / audio_1 count as naming a file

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
    if getattr(route, "lint", False):  # the Seedance grammar; Kling prompts use another layout
        lint_mod = load_lint()
        lint_res = lint_mod.lint(prompt, len(images), len(videos), len(audios), inp["duration"],
                                 conceit=lint_mod.job_conceit(job_dir))  # job.json `handoff` + jobs.json shots
        print(*lint_mod.summary_lines(lint_res), sep="\n")  # advisory: the director sees it with the price line
    note = route.extra_cost(job_dir, audios, usd) if route.extra_cost and usd is not None else ""
    print(f"  Billed {inp['duration']} s out + {ref_s} s ref = {secs} s x ${rate} = "
          + (f"${usd:.2f}" if usd is not None else "unknown (no rate for this resolution)") + note)
    problems = [label + (f" ({detail})" if detail else "") for label, ok, detail in checks if not ok]
    return problems, {"text": text, "usd": usd, "keep": keep, "images": images, "videos": videos, "audios": audios,
                      "video_durs": video_durs, "origin": origin or {}, "lint": lint_res, "lint_ok": lint_res is None or lint_res["ok"]}


# ---------------------------------------------------------------- run (shared)

def send(route, job_dir, args, job, inp, prompt, media, read, rq, s, key):
    """Everything up to the one paid submission: (N, the record take_N.json holds). Refuses before any upload when the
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
        urls = {str(p): cached_upload(route, p, job_dir, lambda p=p: route.upload(rq, s, key, p), origin[p])
                for k in route.body_kinds for p in ctx[f"{k}s"]}
        prep = route.prepare(rq, s, key, ctx, job_dir) if route.prepare else {}  # e.g. fal's voice id
        body = route.build(ctx, inp, urls, job, prep)
        q = route.quote(rq, s, key, body, ctx)
        if q:
            print("  " + q)
        with asking(job_dir):
            n = next_take(job_dir)
            asked = {"route": route.name, **ask(f"{inp['duration']} s at {inp['resolution']}", ctx["usd"]), "sent": kept}
            write_record(job_dir / f"take_{n}.json", asked)  # before it is asked for: whatever happens now, it is known
            try:
                extra = route.submit(rq, s, key, body, job)  # exactly once; exits on any doubt, never retries
            except NotMade:
                (job_dir / f"take_{n}.json").unlink(missing_ok=True)
                raise
            except NoAnswer as e:
                if e.pid:
                    asked["asked"]["request_id"] = e.pid
                    write_record(job_dir / f"take_{n}.json", asked)
                raise
            pid = extra["prediction_id"]
            print(f"  request {pid} submitted -> take_{n}.json (resume with --resume {pid})", flush=True)
            write_record(job_dir / f"take_{n}.json", {**asked, **extra,  # the id first, before anything else
                                                       **({"prompt_lint": prompt_lint} if prompt_lint else {})})
        rec = {**asked, **extra, "inputs": {k: v for k, v in body.items() if k != "prompt"},
               "local_files": {os.path.relpath(origin[Path(k)], job_dir).replace("\\", "/"): v for k, v in urls.items()},
               "prompt_file": inp["prompt_file"], "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
               "sent_prompt_sha256": hashlib.sha256(ctx["text"].encode("utf-8")).hexdigest(),
               "prompt_words": len(ctx["text"].split()), "prompt_chars": len(ctx["text"]),
               "price_estimate_usd": ctx["usd"], "quote": q, **({"prepared": prep} if prep else {}),
               **({"prompt_lint": prompt_lint} if prompt_lint else {})}
        write_record(job_dir / f"take_{n}.json", rec)
        return n, rec


def ask(what, usd):
    """The part of take_N.json written before the paid request goes out. Until the request's id is beside it, nobody knows
    whether it was made (fp.unanswered)."""
    return {"asked": {"id": secrets.token_hex(8), "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                      "what": what, "usd": usd}, "price_estimate_usd": usd}


@contextlib.contextmanager
def asking(job_dir):
    """Held (fp.send_lock) from before the paid request goes out until its answer is written: everyone else sees that this
    run still waits, two runs never ask at once, and the system lets go of it when the run is killed."""
    lock = load_fp().send_lock(job_dir)
    if not lock.acquire(2):
        sys.exit("NOT SENT: another run of this job still waits for the provider's answer. Nothing was billed.")
    try:
        no_open_request(job_dir, mine=True)  # one may have been asked for while this run checked and uploaded
        yield
    finally:
        lock.release()


def no_open_request(job_dir, not_made=None, mine=False):
    """Ends a new --go while an earlier request of this job is open: it may have been charged. not_made: the take whose
    request the director looked up and found was not made. mine: the caller holds asking()."""
    try:
        fp = load_fp()
        try:
            if not_made is not None:
                fp.clear_unanswered(job_dir, not_made)
        except fp.UserError as e:
            sys.exit(f"NOT SENT: {e} Nothing was uploaded or billed.")
        still = fp.unanswered(job_dir, look=not mine)
    except Exception as e:
        sys.exit(f"NOT SENT: the earlier requests of this job could not be read ({type(e).__name__}). Nothing was uploaded "
                 f"or billed.")
    if still:
        u = still[0]
        how = "" if u["running"] or u["unread"] == "held" else (
            f" If it was not made: --go --not-made {u['take']}, which sets the damaged record aside" if u["unread"] else
            f" If it is there: --resume <its request id> --take {u['take']}, no new charge. If it was not made: --go "
            f"--not-made {u['take']}")
        sys.exit(f"NOT SENT: {u['said']}{how}")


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
    key, _ = read_key(route.key_env, route.key_file)
    if not key:
        sys.exit(f"no {route.name} key ({route.key_env} or {route.key_file.name})")
    s = requests.Session()
    opened = False  # an id read off the provider's page, for a request that is open here: not its own until it is answered for
    if args.resume:
        n, rec, opened = found
        rec = rec if rec and not opened and route.can_poll(rec) else {**(rec or {}), "route": route.name, **route.rec_for_id(args.resume)}
    else:
        n, rec = send(route, job_dir, args, *loaded, requests, s, key)

    pid = rec["prediction_id"]
    t0, last, backoff = time.time(), 0.0, 2
    while True:
        if time.time() - t0 > TIMEOUT_S:
            sys.exit(f"still running after {TIMEOUT_S // 60} min (a client timeout is not a failure); "
                     f"resume with --resume {pid}")
        try:
            state, info = route.fetch(requests, s, key, rec)
        except requests.RequestException as e:
            state, info = "retry", type(e).__name__
        if opened and state != "retry":
            said = re.search(r"HTTP \d{3}\b", info) if state == "stop" else \
                re.search(r"HTTP 404\b", str(info[0])) if state == "failed" else None
            if state == "stop" or said:  # not known there, or not given: the take stays open
                sys.exit(f"NOT FETCHED: the provider gave no take for the request {pid}{f' ({said[0]})' if said else ''}. Look at the id on its "
                         f"own page. Take {n} stays as it is.")
            fp = load_fp()
            try:
                if not fp.answer_request(job_dir, n, pid):
                    sys.exit(f"NOT FETCHED: the request of take {n} is not open any more. Look again.")
            except fp.UserError as e:
                sys.exit(f"NOT FETCHED: {e}")
            opened = False
        if state == "done":
            url, data = info
            break
        if state == "failed":
            status, error, data = info
            rec.update({"status": status, "error": error, "final": data})
            write_record(job_dir / f"take_{n}.json", rec)
            ledger_take(job_dir, job_dir / f"take_{n}.json", rec, route, error=f"{status}: {str(error)[:300]}")
            sys.exit(f"request {pid} {status}: {error}")
        if state == "stop":
            sys.exit(f"poll stopped: {info}; the job may still be running; resume with --resume {pid}")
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

    rec.update({"status": "completed", "final": data, "output_url": url})
    write_record(job_dir / f"take_{n}.json", rec)  # a failed download can be retried with --resume
    dst = job_dir / f"take_{n}.mp4"
    part = dst.with_suffix(".mp4.part")
    with requests.get(url, headers={"User-Agent": UA}, stream=True, timeout=600) as r:  # no key to the CDN
        r.raise_for_status()
        with part.open("wb") as fh:
            for chunk in r.iter_content(1 << 20):
                fh.write(chunk)
    part.replace(dst)
    info = probe(dst) or {}
    v = next((st for st in info.get("streams", []) if st.get("codec_type") == "video"), {})
    aus = [st for st in info.get("streams", []) if st.get("codec_type") == "audio"]
    res = {"duration_s": float(info.get("format", {}).get("duration", 0)), "width": v.get("width"),
           "height": v.get("height"), "fps": fps(v.get("r_frame_rate", "0/1")),
           "audio_streams": [f"{a['codec_name']} {a.get('channels', '?')}ch" for a in aus]}
    rec["result"] = res
    write_record(job_dir / f"take_{n}.json", rec)
    print(f"done in {time.time() - t0:.0f} s -> {dst}")
    print(f"  {res['duration_s']:.2f} s  {res['width']}x{res['height']}  {res['fps']:g} fps  "
          f"audio: {', '.join(res['audio_streams']) or 'none'}")
    ledger_take(job_dir, dst, rec, route)


# how every route says that it cannot tell whether the paid request was made; the provider's own words come after it
UNSURE = ("submit outcome unknown: the request may be queued and billed. Do NOT resubmit; check {} first.")


def refused(r):
    """The provider's own no to a request: it made nothing. Any other answer (a gateway's 5xx) leaves that open."""
    return 400 <= r.status_code < 500 and r.status_code != 408


def transient(r):
    return r.status_code in (429, 500, 502, 503, 504)


# Kling 4.0 reference limits (Replicate schema, Kling guide, fal x-fal blocks); Seedance on fal overrides them
KLING_MEDIA = dict(video_s=(3, 30.05), video_total=30.05, video_px=(700, 4553), image_rules=True, prompt_warn=None,
                   output_note=lambda inp: "", gen_audio=False)


# ---------------------------------------------------------------- Replicate (kwaivgi/kling-v4.0, schema 2026-10-31)

RP_API = "https://api.replicate.com/v1"


def rp_upload(rq, s, key, p):
    with p.open("rb") as fh:  # Replicate's documented form: one "content" part with filename and type
        r = s.post(f"{RP_API}/files", headers={"Authorization": f"Bearer {key}", "User-Agent": UA},
                   files={"content": (p.name, fh, MIME[p.suffix.lower()])}, timeout=600, allow_redirects=False)
    if r.status_code not in (200, 201):
        sys.exit(f"upload failed for {p.name}: HTTP {r.status_code} {r.text[:300]} (nothing billed)")
    return r.json()["urls"]["get"]


def rp_build(ctx, inp, urls, job, prep=None):
    return {"prompt": ctx["text"], "duration": inp["duration"], "resolution": inp["resolution"],
            "aspect_ratio": inp["aspect_ratio"], "reference_images": [urls[str(p)] for p in ctx["images"]],
            "reference_videos": [urls[str(p)] for p in ctx["videos"]]}


def rp_submit(rq, s, key, body, job):
    auth = {"Authorization": f"Bearer {key}", "User-Agent": UA}
    try:
        r = s.post(f"{RP_API}/predictions", headers=auth, json={"version": job["version"], "input": body}, timeout=120,
                   allow_redirects=False)
        if r.status_code in (404, 422) and "version" in r.text.lower():
            # official models may refuse a pinned version id; a 4xx here created nothing, so this is not a resubmit
            print(f"  version route refused (HTTP {r.status_code}); using the model route")
            r = s.post(f"{RP_API}/models/{job['model']}/predictions", headers=auth, json={"input": body}, timeout=120,
                       allow_redirects=False)
    except rq.RequestException as e:
        sys.exit(f"{UNSURE.format('your predictions at replicate.com')} ({type(e).__name__})")
    if refused(r):
        raise NotMade(f"could not create the prediction: HTTP {r.status_code} {r.text[:500]} (nothing billed)")
    pred = rjson(r)
    if r.status_code not in (200, 201) or not pred.get("id"):
        raise NoAnswer(f"{UNSURE.format('your predictions at replicate.com')} HTTP {r.status_code} {r.text[:500]}", pred.get("id"))
    urls = pred["urls"] if isinstance(pred.get("urls"), dict) else {}
    return {"prediction_id": pred["id"],
            "poll_url": own_address(urls.get("get"), RP_API) or f"{RP_API}/predictions/{in_path(pred['id'])}",
            "model": job["model"], "version": pred.get("version", job["version"]), "status": pred.get("status")}


def rp_fetch(rq, s, key, rec):
    r = key_get(s, rec["poll_url"], RP_API, {"Authorization": f"Bearer {key}", "User-Agent": UA})
    if transient(r):
        return "retry", f"HTTP {r.status_code}"
    if r.status_code != 200:
        return "stop", f"HTTP {r.status_code} {r.text[:200]}"
    pred = r.json()
    st = pred.get("status")
    if st == "succeeded":
        out = pred.get("output")
        out = out[0] if isinstance(out, list) and out else out
        if out:
            return "done", (out, {k: pred.get(k) for k in ("metrics", "created_at", "started_at", "completed_at")})
        return "failed", (st, "no output", pred)
    if st in ("failed", "canceled"):
        return "failed", (st, pred.get("error"), {"logs_tail": (pred.get("logs") or "")[-2000:]})
    return "pending", st


REPLICATE = SimpleNamespace(
    **KLING_MEDIA, name="replicate", cache_name="replicate", model="kwaivgi/kling-v4.0", image_max=10, video_max=5,
    durations=range(3, 31), durations_label="3-30 s", key_env="REPLICATE_API_TOKEN",
    key_file=HERE / "replicate_token.txt",
    label=lambda job: f"{job['model']} @ {job.get('version', '?')[:12]}",
    job_checks=lambda job: [("Replicate version id", bool(re.fullmatch(r"[0-9a-f]{64}", job.get("version", ""))),
                             job.get("version", ""))],
    tag=lambda kind, n: f"@{kind}_{n}", tag_re=re.compile(r"@(image|video)_(\d+)"), kind_of=lambda m: m.group(1),
    audio=False, audio_max=0, audio_s=(0, 0), keep_sound=None, max_files=15, video_mb=300,
    prompt_cap=26000, prompt_note="", cache_days=0,  # Files-API uploads are not reused across runs
    price=lambda inp, durs: (inp["duration"] + max(min(round(sum(durs)), 30), inp["duration"]),
                             min(round(sum(durs)), 30), {"720p": 0.094, "1080p": 0.141}.get(inp["resolution"])),
    upload=rp_upload, build=rp_build, quote=lambda rq, s, key, body, ctx: None, submit=rp_submit, fetch=rp_fetch,
    can_poll=lambda rec: "poll_url" in rec,
    rec_for_id=lambda pid: {"prediction_id": pid, "poll_url": f"{RP_API}/predictions/{in_path(pid)}"},
    dry_quote=None, body_kinds=("image", "video"), prepare=None, extra_cost=None, fps_range=(24, 1e9),
)


# ---------------------------------------------------------------- WaveSpeed (_archive/tasks/research_wavespeed_kling4_api_2026-10-31.md)
# Built and dry-running; nothing key-dependent exercised. Not the default route since 2026-10-31 (user moved to fal).

WS_API = "https://api.wavespeed.ai/api/v3"
WS_MODEL = "kwaivgi/kling-v4.0/reference-to-video"


def ws_upload(rq, s, key, path):
    """Ticket + PUT (no Authorization on the pre-signed URL), legacy multipart fallback under 100 MB."""
    auth = {"Authorization": f"Bearer {key}", "User-Agent": UA}
    size, mime, why = path.stat().st_size, MIME[path.suffix.lower()], ""
    try:
        r = s.post(f"{WS_API}/media/uploads", headers=auth,
                   json={"filename": path.name, "size": size, "content_type": mime}, timeout=60, allow_redirects=False)
        body = rjson(r)
        if r.status_code == 200 and body.get("code") == 200:
            d = body["data"]
            up = d["upload"]
            with path.open("rb") as fh:
                pr = rq.request(up.get("method", "PUT"), up["url"], data=fh, headers=up.get("headers") or {}, timeout=900)
            if 200 <= pr.status_code < 300:
                return d["download_url"]
            why = f"PUT HTTP {pr.status_code}"
        else:
            why = f"ticket HTTP {r.status_code} {body.get('message', '')}"
    except (rq.RequestException, KeyError) as e:
        why = type(e).__name__
    if size >= 100 * MB:
        sys.exit(f"upload of {path.name} failed ({why}) and it is too big for the legacy upload")
    print(f"  upload ticket failed for {path.name} ({why}); using the legacy upload")
    with path.open("rb") as fh:
        r = s.post(f"{WS_API}/media/upload/binary", headers=auth, files={"file": (path.name, fh, mime)}, timeout=900,
                   allow_redirects=False)
    body = rjson(r)
    if r.status_code != 200 or body.get("code") != 200:
        sys.exit(f"upload of {path.name} failed: HTTP {r.status_code} {body.get('message', '')} (nothing billed)")
    return body["data"]["download_url"]


def ws_build(ctx, inp, urls, job, prep=None):
    body = {"prompt": ctx["text"]}
    for k in KINDS:
        if ctx[f"{k}s"]:
            body[f"{k}s"] = [urls[str(p)] for p in ctx[f"{k}s"]]
    body.update({"keep_original_sound": ctx["keep"], "resolution": inp["resolution"], "duration": inp["duration"],
                 "aspect_ratio": inp["aspect_ratio"]})
    return body


def ws_quote(rq, s, key, body, ctx):
    r = s.post(f"{WS_API}/model/price", headers={"Authorization": f"Bearer {key}", "User-Agent": UA},
               json={"model_id": WS_MODEL, "inputs": body}, timeout=60, allow_redirects=False)
    b = rjson(r)
    if r.status_code == 200 and b.get("code") == 200:
        return f"WaveSpeed quote: {json.dumps(b.get('data'))}"
    return f"WaveSpeed quote failed: HTTP {r.status_code} code {b.get('code')} {b.get('message', '')}"


def ws_dry_quote(route, rq, s, key, job_dir, inp, ctx):
    print("  quote: uploading the reference video so WaveSpeed can measure it (free, kept 7 days, reused by --go)")
    urls = {str(p): cached_upload(route, p, job_dir, lambda p=p: ws_upload(rq, s, key, p), ctx["origin"].get(p))
            for p in ctx["videos"]}
    body = ws_build({**ctx, "images": [], "audios": []}, inp, urls, None)  # images and audio are not priced
    return ws_quote(rq, s, key, body, ctx) + "  (computed above: list price, before any promotion)"


def ws_submit(rq, s, key, body, job):
    try:
        r = s.post(f"{WS_API}/{WS_MODEL}", headers={"Authorization": f"Bearer {key}", "User-Agent": UA},
                   json=body, timeout=120, allow_redirects=False)
    except rq.RequestException as e:
        sys.exit(f"{UNSURE.format('the recent tasks at wavespeed.ai')} ({type(e).__name__})")
    b = rjson(r)
    if r.status_code != 200 or b.get("code") != 200 or not (b.get("data") or {}).get("id"):
        msg = str(b.get("message", ""))
        if not refused(r):
            raise NoAnswer(f"{UNSURE.format('the recent tasks at wavespeed.ai')} HTTP {r.status_code} code {b.get('code')} {msg}",
                           (b.get("data") or {}).get("id"))
        if re.search(r"prompt", msg, re.I) and re.search(r"length|long|char|exceed|too|max", msg, re.I):
            raise NotMade(f"WaveSpeed rejected the prompt length (HTTP {r.status_code}): {msg}\nNot retried: trim by hand.")
        raise NotMade(f"submit refused: HTTP {r.status_code} code {b.get('code')} {msg}.")
    d = b["data"]
    return {"prediction_id": d["id"], "model_id": WS_MODEL, "status": d.get("status"), "created_at": d.get("created_at")}


def ws_fetch(rq, s, key, rec):
    r = key_get(s, f"{WS_API}/predictions/{in_path(rec['prediction_id'])}/result", WS_API,
                {"Authorization": f"Bearer {key}", "User-Agent": UA})
    if transient(r):
        return "retry", f"HTTP {r.status_code}"
    if r.status_code != 200:
        return "stop", f"HTTP {r.status_code} {rjson(r).get('message', '')}"
    d = rjson(r).get("data") or {}
    st = d.get("status")
    if st == "completed":
        if d.get("outputs"):
            return "done", (d["outputs"][0], {k: d.get(k) for k in ("timings", "has_nsfw_contents", "created_at")})
        return "failed", (st, "no output", d)
    if st in ("failed", "cancelled", "timeout", "deleted"):
        return "failed", (st, d.get("error"), d)
    return "pending", st


def ws_price(inp, durs):  # the page's formula: each clip floored at 3 s, total capped at 30, rounded up
    d, res = inp["duration"], inp["resolution"]
    v = math.ceil(min(sum(min(max(x, 3), 30) for x in durs), 30)) if durs else 0
    rate_us = ({"720p": 94000, "1080p": 141000} if v else {"720p": 157000, "1080p": 235000}).get(res)
    return (d + max(d, v) if v else d), v, (rate_us / 1e6 if rate_us else None)


WAVESPEED = SimpleNamespace(
    **KLING_MEDIA, name="wavespeed", cache_name="wavespeed", model="kwaivgi/kling-v4.0", image_max=10, video_max=5,
    durations=range(3, 31), durations_label="3-30 s", key_env="WAVESPEED_API_KEY", key_file=HERE / "wavespeed_token.txt",
    label=lambda job: WS_MODEL, job_checks=lambda job: [],
    tag=lambda kind, n: f"@{kind.capitalize()}{n}", tag_re=re.compile(r"@(Image|Video|Audio)(\d+)"),
    kind_of=lambda m: m.group(1).lower(),
    audio=True, audio_max=3, audio_s=(5, 30), keep_sound="keep_original_sound", max_files=15, video_mb=200,
    prompt_cap=None, prompt_note="WaveSpeed limit unverified: fal 26,000, some wrappers 2,500; sent as-is",
    cache_days=6, price=ws_price, upload=ws_upload, build=ws_build, quote=ws_quote, submit=ws_submit, fetch=ws_fetch,
    can_poll=lambda rec: "prediction_id" in rec, rec_for_id=lambda pid: {"prediction_id": pid},
    dry_quote=ws_dry_quote, body_kinds=KINDS, prepare=None, extra_cost=None, fps_range=(24, 1e9),
)


# ---------------------------------------------------------------- fal (_archive/tasks/research_fal_kling4_api_2026-10-31.md)

FAL_QUEUE = "https://queue.fal.run"
FAL_MODEL = "kling/v4/reference-to-video"  # the listed endpoint, not the unlisted fal-ai/kling-video/... duplicate
FAL_VOICE_MODEL = "fal-ai/kling-video/create-voice"
FAL_VOICE_USD = 0.007
FAL_VOICE_CACHE = "fal_voice.json"
FAL_SINGLE_UPLOAD_MB = 100  # single-request CDN upload; fal allows 300 MB videos, but multipart is not built here
FAL_TAG = {"image": "Image", "video": "Video", "audio": "Voice"}  # the voice clip becomes voice_ids -> @Voice1
_fal_cdn = {}


def fal_auth(key):
    return {"Authorization": f"Key {key}", "User-Agent": UA}


def fal_upload(rq, s, key, path):
    """fal CDN v3: token, then raw bytes with X-Fal-File-Name -> access_url; GCS initiate + PUT as the fallback."""
    mime, why, url = MIME[path.suffix.lower()], "", None
    try:
        if "token" not in _fal_cdn:
            r = s.post("https://rest.fal.ai/storage/auth/token?storage_type=fal-cdn-v3",
                       headers={**fal_auth(key), "Content-Type": "application/json"}, json={}, timeout=60,
                       allow_redirects=False)
            if r.status_code != 200:
                raise ValueError(f"token HTTP {r.status_code} {r.text[:200]}")
            _fal_cdn.update(r.json())
        with path.open("rb") as fh:
            r = s.post("https://v3.fal.media/files/upload", data=fh, timeout=900, allow_redirects=False,
                       headers={"Authorization": f"{_fal_cdn.get('token_type', 'Bearer')} {_fal_cdn['token']}",
                                "Content-Type": mime, "X-Fal-File-Name": path.name, "User-Agent": UA})
        if r.status_code in (200, 201) and rjson(r).get("access_url"):
            url = r.json()["access_url"]
        else:
            why = f"CDN upload HTTP {r.status_code} {r.text[:200]}"
    except (rq.RequestException, ValueError, KeyError) as e:
        why = why or f"{type(e).__name__}: {e}"[:200]
    if url is None:
        print(f"  fal CDN upload failed for {path.name} ({why}); using the GCS upload")
        r = s.post("https://rest.fal.ai/storage/upload/initiate?storage_type=gcs", headers=fal_auth(key),
                   json={"file_name": path.name, "content_type": mime}, timeout=60, allow_redirects=False)
        b = rjson(r)
        if r.status_code != 200 or not b.get("upload_url"):
            sys.exit(f"upload of {path.name} failed: HTTP {r.status_code} {str(b)[:300]} (nothing billed)")
        with path.open("rb") as fh:
            pr = rq.put(b["upload_url"], data=fh, headers={"Content-Type": mime}, timeout=900)
        if not 200 <= pr.status_code < 300:
            sys.exit(f"upload of {path.name} failed: PUT HTTP {pr.status_code} (nothing billed)")
        url = b["file_url"]
    if not url.split("?")[0].lower().endswith(path.suffix.lower()):  # the Replicate take_1 failure, caught early
        sys.exit(f"fal returned {url} for {path.name}: the {path.suffix} extension was lost (nothing billed)")
    return url


def fal_voice_state(job_dir, clip):
    cache_file = job_dir / FAL_VOICE_CACHE
    cache = json.loads(cache_file.read_text(encoding="utf-8")) if cache_file.exists() else {}
    return cache_file, cache, cache.get(sha256(clip)) or {}


def fal_extra_cost(job_dir, audios, usd):
    if not audios:
        return ""
    _, _, st = fal_voice_state(job_dir, audios[0])
    if st.get("voice_id"):
        print(f"  voice    cached {st['voice_id']} (created {st.get('created_at', '?')}): no create-voice charge")
        return ""
    print(f"  voice    will be created (${FAL_VOICE_USD}) from {audios[0].name} on --go")
    return f" (+ ${FAL_VOICE_USD} voice) ≈ ${usd + FAL_VOICE_USD:.2f}"


def fal_queue_wait(rq, s, key, status_url, response_url, what, limit_s):
    """Poll a fal queue request to COMPLETED and return the result body (exits on a model error)."""
    t0 = time.time()
    while time.time() - t0 < limit_s:
        r = key_get(s, status_url, FAL_QUEUE, fal_auth(key))
        if r.status_code in (200, 202) and rjson(r).get("status") == "COMPLETED":
            st = rjson(r)
            if st.get("error"):
                sys.exit(f"{what} failed: {st.get('error_type')} {st['error']}")
            res = key_get(s, response_url, FAL_QUEUE, fal_auth(key))
            if res.status_code != 200:
                sys.exit(f"{what} failed: HTTP {res.status_code} {res.text[:300]}")
            return res.json()
        if r.status_code not in (200, 202) and not transient(r):
            sys.exit(f"{what}: status HTTP {r.status_code} {r.text[:200]}")
        time.sleep(3)
    sys.exit(f"{what} not finished after {limit_s} s; rerun to keep waiting on the same request")


def fal_prepare(rq, s, key, ctx, job_dir):
    """Bronson's voice id: reuse the cached id for this exact clip, else run create-voice once ($0.007)."""
    if not ctx["audios"]:
        return {}
    clip = ctx["audios"][0]
    cache_file, cache, st = fal_voice_state(job_dir, clip)
    if st.get("voice_id"):
        print(f"  voice    reusing {st['voice_id']}")
        return {"voice_ids": [st["voice_id"]], "voice_clip": clip.name}
    digest = sha256(clip)
    if not st.get("request_id"):  # submit once; a crash after this point resumes the same request on the next run
        clip_url = cached_upload(FAL, clip, job_dir, lambda: fal_upload(rq, s, key, clip), ctx["origin"].get(clip))
        try:
            r = s.post(f"{FAL_QUEUE}/{FAL_VOICE_MODEL}", headers=fal_auth(key), json={"voice_url": clip_url}, timeout=120,
                       allow_redirects=False)
        except rq.RequestException as e:
            sys.exit(f"create-voice outcome unknown ({type(e).__name__}); check the fal dashboard before rerunning")
        b = rjson(r)
        if r.status_code != 200 or not b.get("request_id"):
            sys.exit(f"create-voice refused: HTTP {r.status_code} {str(b)[:300]}")
        st = {"clip": os.path.relpath(ctx["origin"].get(clip, clip), job_dir).replace("\\", "/"), "clip_url": clip_url,
              "request_id": b["request_id"], **fal_addresses(b, "fal-ai/kling-video"),
              "requested_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        cache[digest] = st
        cache_file.write_text(json.dumps(cache, indent=2), encoding="utf-8")
        print(f"  create-voice {b['request_id']} submitted (${FAL_VOICE_USD})")
    res = fal_queue_wait(rq, s, key, st["status_url"], st["response_url"], "create-voice", 600)
    if not res.get("voice_id"):
        sys.exit(f"create-voice returned no voice_id: {str(res)[:300]}")
    st.update({"voice_id": res["voice_id"], "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    cache[digest] = st
    cache_file.write_text(json.dumps(cache, indent=2), encoding="utf-8")
    print(f"  voice    created {res['voice_id']} -> {FAL_VOICE_CACHE}")
    return {"voice_ids": [res["voice_id"]], "voice_clip": clip.name}


def fal_build(ctx, inp, urls, job, prep=None):
    body = {"prompt": ctx["text"], "duration": inp["duration"], "resolution": inp["resolution"],
            "aspect_ratio": inp["aspect_ratio"], "image_urls": [urls[str(p)] for p in ctx["images"]],
            "video_urls": [urls[str(p)] for p in ctx["videos"]]}
    if (prep or {}).get("voice_ids"):
        body["voice_ids"] = prep["voice_ids"]
    return body


def fal_addresses(b, app):
    """Where a fal request's state and result are: as its answer says, else built as fal builds them (owner/alias)."""
    at = f"{FAL_QUEUE}/{app}/requests/{in_path(b['request_id'])}"
    return {"status_url": own_address(b.get("status_url"), FAL_QUEUE) or at + "/status",
            "response_url": own_address(b.get("response_url"), FAL_QUEUE) or at}


def fal_submit(rq, s, key, body, job, endpoint=FAL_MODEL, app="kling/v4"):
    try:
        r = s.post(f"{FAL_QUEUE}/{endpoint}", headers=fal_auth(key), json=body, timeout=120, allow_redirects=False)
    except rq.RequestException as e:
        sys.exit(f"{UNSURE.format('the requests list on the fal dashboard')} ({type(e).__name__})")
    b = rjson(r)
    if r.status_code != 200 or not b.get("request_id"):
        detail = b.get("detail", b.get("message", ""))
        msg = json.dumps(detail)[:600] if not isinstance(detail, str) else detail[:600]
        if not refused(r):
            raise NoAnswer(f"{UNSURE.format('the requests list on the fal dashboard')} HTTP {r.status_code} {msg}", b.get("request_id"))
        if re.search(r"prompt", msg, re.I) and re.search(r"length|long|char|exceed|too|max|26000", msg, re.I):
            raise NotMade(f"fal rejected the prompt length (HTTP {r.status_code}): {msg}\nNot retried: trim by hand.")
        raise NotMade(f"submit refused: HTTP {r.status_code} {msg}.")
    return {"prediction_id": b["request_id"], "endpoint": endpoint, **fal_addresses(b, app),
            "cancel_url": b.get("cancel_url"), "status": b.get("status")}


def fal_fetch(rq, s, key, rec):
    r = key_get(s, rec["status_url"], FAL_QUEUE, fal_auth(key))
    if transient(r):
        return "retry", f"HTTP {r.status_code}"
    if r.status_code not in (200, 202):
        return "stop", f"status HTTP {r.status_code} {r.text[:200]}"
    st = rjson(r)
    if st.get("status") != "COMPLETED":
        qp = st.get("queue_position")
        return "pending", f"{st.get('status')}" + (f" (queue position {qp})" if qp is not None else "")
    if st.get("error"):
        return "failed", ("error", f"{st.get('error_type')}: {st['error']}", st)
    res = key_get(s, rec["response_url"], FAL_QUEUE, fal_auth(key))
    if transient(res):
        return "retry", f"result HTTP {res.status_code}"
    body = rjson(res)
    url = ((body.get("video") or {}) if isinstance(body, dict) else {}).get("url")
    if res.status_code != 200 or not url:
        return "failed", (f"HTTP {res.status_code}", json.dumps(body.get("detail", body))[:600], body)
    return "done", (url, {"video": body["video"], "metrics": st.get("metrics"),
                          **{k: body[k] for k in ("seed", "draft_id") if k in body}})


def fal_price(inp, durs):  # model page: input + output seconds, minimum 2x the output
    d, res = inp["duration"], inp["resolution"]
    v = min(round(sum(durs)), 30)
    if v:
        return max(v + d, 2 * d), v, {"720p": 0.094, "1080p": 0.141}.get(res)
    return d, 0, {"720p": 0.157, "1080p": 0.235}.get(res)


def fal_dry_quote(route, rq, s, key, job_dir, inp, ctx):
    """Upload (free, cached for --go) so the final URLs are shown. Never calls create-voice or the model."""
    kinds = [k for k in ("image", "video") if ctx[f"{k}s"]]
    print("  uploads  (fal CDN, free, reused by --go)")
    for k in kinds:
        for i, p in enumerate(ctx[f"{k}s"], 1):
            url = cached_upload(route, p, job_dir, lambda p=p: fal_upload(rq, s, key, p), ctx["origin"].get(p))
            print(f"    {route.tag(k, i):<9} {url}")
    return "fal price: fal publishes no price endpoint for this model; the Billed line above is the estimate"


FAL = SimpleNamespace(
    **KLING_MEDIA, name="fal-kling", cache_name="fal", model="kwaivgi/kling-v4.0", image_max=10, video_max=5,
    durations=range(3, 31), durations_label="3-30 s", key_env="FAL_KEY", key_file=HERE / "fal_token.txt",
    label=lambda job: f"{FAL_QUEUE}/{FAL_MODEL}", job_checks=lambda job: [],
    tag=lambda kind, n: f"@{FAL_TAG[kind]}{n}",
    tag_re=re.compile(r"@(Image|Video|Voice)(\d+)"),
    kind_of=lambda m: {"Image": "image", "Video": "video", "Voice": "audio"}[m.group(1)],
    audio=True, audio_max=3, audio_s=(5, 30), keep_sound=None, max_files=15, video_mb=FAL_SINGLE_UPLOAD_MB,
    prompt_cap=26000, prompt_note="", cache_days=6,  # fal CDN keeps files at least 7 days
    price=fal_price, upload=fal_upload, build=fal_build, quote=lambda rq, s, key, body, ctx: None,
    submit=fal_submit, fetch=fal_fetch,
    can_poll=lambda rec: "status_url" in rec and "response_url" in rec,
    # fal_client builds queue URLs from owner/alias only (kling/v4); used only when take_N.json is missing
    rec_for_id=lambda pid: {"prediction_id": pid, **fal_addresses({"request_id": pid}, "kling/v4")},
    dry_quote=fal_dry_quote, body_kinds=("image", "video"), prepare=fal_prepare, extra_cost=fal_extra_cost,
    fps_range=(23.9, 60.05),
)


# ---------------------------------------------------------------- fal Seedance 2.5 (pipelines/film/references/research/2026-10-31-fal-seedance25-api.md)

FAL_SEEDANCE_MODEL = "bytedance/seedance-2.5/us/reference-to-video"  # public; the global id is unlisted


def seedance_build(ctx, inp, urls, job, prep=None):
    body = {"prompt": ctx["text"], "task": "reference", "image_urls": [urls[str(p)] for p in ctx["images"]]}
    if ctx["videos"]:  # a job with no guide video sends none, as a job with no sound sends no audio_urls
        body["video_urls"] = [urls[str(p)] for p in ctx["videos"]]
    if ctx["audios"]:
        body["audio_urls"] = [urls[str(p)] for p in ctx["audios"]]
    body.update({"resolution": inp["resolution"], "duration": str(inp["duration"]),  # an enum STRING on fal
                 "aspect_ratio": inp["aspect_ratio"], "generate_audio": bool(inp.get("generate_audio", True))})
    if inp.get("draft"):
        body["draft"] = True   # fal overrides resolution to 480p and returns a draft_id
    return body


def seedance_price(inp, durs):  # model page: x0.6 with video inputs, charged on input + output seconds
    d, res = inp["duration"], inp["resolution"]
    v = round(sum(durs))
    if v:
        return v + d, v, {"480p": 0.1323, "720p": 0.2838, "1080p": 0.6984}.get(res)
    return d, 0, {"480p": 0.2205, "720p": 0.4730, "1080p": 1.164}.get(res)


def seedance_note(inp):
    gen = str(bool(inp.get("generate_audio", True))).lower()
    return (f', duration sent as "{inp["duration"]}", task reference, generate_audio {gen}'
            + (", DRAFT (480p preview, draft_id kept; the draft's own rate is unverified, 480p assumed)"
               if inp.get("draft") else ""))


FAL_SEEDANCE = SimpleNamespace(
    name="fal-seedance", cache_name="fal", model="seedance-2.5", image_max=30, video_min=0, video_max=10,
    durations=range(4, 31), durations_label="4-30 s, sent as a string", key_env="FAL_KEY",
    key_file=HERE / "fal_token.txt", label=lambda job: f"{FAL_QUEUE}/{FAL_SEEDANCE_MODEL}", job_checks=lambda job: [],
    tag=lambda kind, n: f"@{kind.capitalize()}{n}", tag_re=re.compile(r"@(Image|Video|Audio)(\d+)"),
    kind_of=lambda m: m.group(1).lower(),
    audio=True, audio_max=10, audio_s=(1.8, 30.2), keep_sound=None, max_files=50,
    video_mb=FAL_SINGLE_UPLOAD_MB, video_s=(1.8, 30.2), video_total=30.2, video_px=(300, 6000), image_rules=False,
    prompt_cap=None, prompt_warn=15000, prompt_note="no published cap; 15,000 is an unverified third-party figure",
    output_note=seedance_note, gen_audio=True, cache_days=6, price=seedance_price, upload=fal_upload,
    bare_labels=True, lint=True,
    build=seedance_build, quote=lambda rq, s, key, body, ctx: None,
    submit=lambda rq, s, key, body, job: fal_submit(rq, s, key, body, job, FAL_SEEDANCE_MODEL, "bytedance/seedance-2.5"),
    fetch=fal_fetch,
    can_poll=lambda rec: "status_url" in rec and "response_url" in rec,
    # owner/alias rule (bytedance/seedance-2.5); used only when take_N.json is missing
    rec_for_id=lambda pid: {"prediction_id": pid, **fal_addresses({"request_id": pid}, "bytedance/seedance-2.5")},
    dry_quote=fal_dry_quote, body_kinds=KINDS, prepare=None, extra_cost=None, fps_range=(24, 60),
)


ROUTES = {"fal-seedance": FAL_SEEDANCE, "fal-kling": FAL, "fal": FAL, "wavespeed": WAVESPEED,
          "replicate": REPLICATE}  # "fal" = fal-kling's old name


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # the price line carries a non-cp1252 sign
    ap = argparse.ArgumentParser(allow_abbrev=False)  # "--g" must never read as --go
    ap.add_argument("job")
    ap.add_argument("--go", action="store_true", help="submit the PAID job")
    ap.add_argument("--resume", metavar="REQUEST_ID", help="poll and download an existing request (no new charge)")
    ap.add_argument("--route", choices=sorted(ROUTES), help="override the job's route")
    ap.add_argument("--lint-override", metavar="REASON",
                    help="with --go: run although the prompt lint failed; the reason is written into take_N.json")
    ap.add_argument("--confirmed", metavar="JSON", type=confirmed_text,
                    help="with --go: the price that was confirmed and the mark of what it was for; anything else is not sent")
    ap.add_argument("--not-made", metavar="N", type=int,
                    help="with --go: you looked at the provider's page, and the request of take N that got no answer was not made")
    ap.add_argument("--take", metavar="N", type=int,
                    help="with --resume: the id is that of take N, which got no answer")
    args = ap.parse_args()
    if args.go and "FILM_DESK_PANEL" in os.environ:  # set at all, even to nothing
        sys.exit("refused: a paid run cannot be started from the desk's Claude panel. The director starts it.")
    job_dir = Path(args.job).resolve() if Path(args.job).is_absolute() else (Path.cwd() / args.job).resolve()
    if not (job_dir / "job.json").exists() and not any(job_dir.glob("take_*.json")):
        job_dir = (ROOT / args.job).resolve()
    found, loaded = None, ()
    if args.resume:  # the request's own record says where it went; the job may name another route by now, or nothing
        found = take_for(job_dir, args.resume, args.take)
        name = (found[1] or {}).get("route") or args.route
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
                 f'("fal-seedance" for Seedance 2.5) or pass --route. Known: {", ".join(sorted(ROUTES))}')
    route = ROUTES[name]
    if args.go or args.resume:
        run(route, job_dir, args, loaded, found)
        return
    with copies_folder() as folder:  # what is checked and uploaded is one private copy, as when it is sent
        media, origin, _ = private_copy(media, folder, read)
        dry_run(route, job_dir, job, inp, prompt, media, origin)


def dry_run(route, job_dir, job, inp, prompt, media, origin):
    problems, ctx = preflight(route, job, inp, prompt, media, job_dir, origin)
    gate_ok, gate_line = ledger_gate(job_dir)
    print("  " + gate_line + ("" if gate_ok else " (--go will be refused)"))  # informational on a dry run
    key, src = read_key(route.key_env, route.key_file)
    print(f"  key      " + (f"{route.name} key found ({src}, value not shown)" if key else f"no {route.name} key yet"))
    if problems:
        sys.exit("NOT READY:\n  " + "\n  ".join(problems))
    if route.dry_quote:
        if key:
            import requests
            print("  " + route.dry_quote(route, requests, requests.Session(), key, job_dir, inp, ctx))
        else:
            print(f"  {route.name} quote: skipped, no {route.name} key yet")
    print("dry run OK - no job submitted" + ("" if ctx.get("lint_ok", True) else
          " (prompt lint FAILED: --go is refused unless --lint-override \"<reason>\" is given)"))


if __name__ == "__main__":
    main()
