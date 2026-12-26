"""What leaves this PC for money: the video providers (fal, WaveSpeed, Replicate) and the voice (ElevenLabs). Each one's address,
where its key where its key is kept and how it is asked are written here and nowhere else, and no other program sends it anything. What a model
takes and costs is its own file's (paid_model.py).

A key goes to its provider's own host only, and no redirect is followed with it: key_get() and key_post() for the video
providers, voice_call() for the voice. What is uploaded is a Piece: the bytes that were read once and held to the sha1 that was confirmed, never a
path that is read again. ComfyUI (this PC) and the Gemini program are not in here.

rq is `requests` and s a session of it, given by the runner: core itself needs the standard library only."""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from . import files, paid, requests_store as store
from .paid_model import PaidModel

KEYS = Path(__file__).resolve().parents[3] / "pipelines" / "film" / "tools"  # git ignores the key files there
UA = "Mozilla/5.0"  # Replicate's API answered 403 to urllib's default agent (2026-10-31)
MB = 1_000_000  # decimal MB: the stricter reading of every size limit
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".mp4": "video/mp4",
        ".mov": "video/quicktime", ".mp3": "audio/mpeg", ".wav": "audio/wav"}
KINDS = ("image", "video", "audio")
UPLOAD_MB = 100  # in one request: fal and Replicate allow more, but only in parts, which is not built here


# ---------------------------------------------------------------- what the provider said
class NotMade(SystemExit):
    """The provider refused the request itself: nothing was made or billed."""


class NoAnswer(SystemExit):
    """Nobody can tell whether the request was made. pid: its id, when the unclear answer held one."""

    def __init__(self, text, pid=None):
        super().__init__(text)
        self.pid = pid if isinstance(pid, str) and pid else None


# how every route says that it cannot tell whether the paid request was made; the provider's own words come after it
UNSURE = ("submit outcome unknown: the request may be queued and billed. Do NOT resubmit; check {} first.")


def refused(r):
    """The provider's own no to a request: it made nothing. Any other answer (a gateway's 5xx) leaves that open."""
    return 400 <= r.status_code < 500 and r.status_code != 408


def transient(r):
    return r.status_code in (429, 500, 502, 503, 504)


def rjson(r):
    try:
        return r.json()
    except ValueError:
        return {"message": r.text[:300]}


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


def key_post(s, url, home, headers, timeout, **body):
    """One POST that carries it, held to the same."""
    if not own_address(url, home):
        sys.exit("NOT SENT: that address is not the provider's own. The key was not sent there, and nothing was sent.")
    return s.post(url, headers=headers, timeout=timeout, allow_redirects=False, **body)


def in_path(pid):
    return urllib.parse.quote(str(pid), safe="")


def can_be_a_key(key):
    """Whether it can stand in a request: one word of plain signs. Any other text is refused before it is used, because the
    libraries below say what they cannot send."""
    return re.fullmatch(r"[!-~]+", key) is not None


NO_KEY = ("holds a space, a line break or another sign that no key has. Nothing was sent. Leave the key in it and nothing else.")


def read_key(env, path):
    """(a provider's key, where it was found), (None, None) without one: from the environment, else from its file. Ends the run,
    without showing it, when what is there cannot be a key."""
    key, where = os.environ.get(env, "").strip(), f"env {env}"
    if not key and path.exists():
        key, where = path.read_bytes().decode("utf-8", "replace").strip(), path.name
    if not key:
        return None, None
    if not can_be_a_key(key):
        sys.exit(f"NOT READY: {where} {NO_KEY}")
    return key, where


# ---------------------------------------------------------------- the files that are uploaded

@dataclass(frozen=True)
class Piece:
    """One file as it is uploaded: its bytes, read once."""
    file: Path  # the run's private copy
    data: bytes

    @property
    def name(self):
        return self.file.name

    @property
    def mime(self):
        return MIME[self.file.suffix.lower()]

    @property
    def sha256(self):
        return hashlib.sha256(self.data).hexdigest()


def piece(file, sha1=None):
    """The file as it is sent. sha1: of the bytes that were checked and confirmed; any others end the run."""
    data = file.read_bytes()
    if sha1 is not None and hashlib.sha1(data).hexdigest() != sha1:
        sys.exit(f"NOT SENT: {file.name} is not the file that was checked any more. Nothing was billed. Start the take again.")
    return Piece(file, data)


def cached_upload(route, p, job_dir, do_upload, original=None):
    """Reuse an upload of the same bytes on the same route while the host still keeps it. p: the Piece that do_upload()
    uploads; original: the job's own file. An entry without `copied` was written before the bytes hashed were the bytes
    uploaded: its URL may hold others, and it is not used."""
    keeps = route.provider.cache_days
    if keeps <= 0:
        url = do_upload()
        print(f"  uploaded {p.name} -> {url}")
        return url
    cache_file = job_dir / f"{route.provider.id}_uploads.json"
    cache = json.loads(cache_file.read_text(encoding="utf-8")) if cache_file.exists() else {}
    hit = cache.get(p.sha256)
    if hit and hit.get("copied") and time.time() - hit["uploaded_epoch"] < keeps * 86400:
        return hit["url"]
    url = do_upload()
    cache[p.sha256] = {"file": os.path.relpath(original or p.file, job_dir).replace("\\", "/"), "size": len(p.data),
                       "url": url, "copied": True, "uploaded_epoch": time.time(),
                       "uploaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    files.swap_in(cache_file, files.as_json(cache))
    print(f"  uploaded {p.name} -> {url}")
    return url


def put_to_ticket(rq, method, url, p, headers):
    """The bytes to the address a provider gave for them. It is signed itself: no key goes along."""
    return rq.request(method, url, data=io.BytesIO(p.data), headers=headers, timeout=900)


def download(rq, url, part):
    """A finished take into the file `part`, without a key."""
    with rq.get(url, headers={"User-Agent": UA}, stream=True, timeout=600) as got:
        got.raise_for_status()
        files.pour(part, got.iter_content(1 << 20))


def upload(route, file, ctx, job_dir, send):
    """The address of one of the run's files at the provider. ctx: "held", the sha1 of each file that was checked and
    confirmed, and "origin", the job's own file for each private copy. send(piece): the route's upload."""
    p = piece(file, ctx.get("held", {}).get(file))
    return cached_upload(route, p, job_dir, lambda: send(p), ctx.get("origin", {}).get(file))


# ---------------------------------------------------------------- the contracts

@dataclass
class Provider:
    """How one provider is spoken to, whatever model it runs there."""
    id: str
    name: str  # as the pages say it
    api: str  # where the key goes, and nowhere else
    key_env: str
    key_file: Path
    cache_days: int  # an uploaded file is used again for so long
    upload: Callable  # (rq, s, key, piece) -> its address there
    submit: Callable  # (rq, s, key, body, job, path, app) -> the record of the request
    fetch: Callable  # (rq, s, key, record) -> done | failed | pending | retry | stop, and what of it
    can_poll: Callable  # (record) -> whether it says where to ask
    rec_for_id: Callable  # (request id, app) -> a record, for one that was lost
    address: Callable  # (path) -> what the runner prints
    key_page: str = ""  # where a key is made


@dataclass
class Route:
    """One model over one provider, as the paid runner (pipelines/film/tools/seedance_http.py) reads it. The runner has no words of
    any model or provider: what differs is a field here."""
    name: str
    provider: Provider
    model: str
    # what it takes
    durations: range
    durations_label: str
    image_max: int
    video_max: int
    max_files: int
    video_mb: float
    video_s: tuple
    video_total: float
    video_px: tuple
    fps_range: tuple
    # how a prompt names a file
    tag: Callable
    tag_re: re.Pattern
    kind_of: Callable
    # the request
    price: Callable  # (inputs, seconds of each video) -> (seconds charged, seconds of video among them, dollars a second)
    label: Callable  # (job) -> where it goes
    build: Callable  # (ctx, inputs, urls, job, prep) -> the body
    submit: Callable  # (rq, s, key, body, job) -> the record
    rec_for_id: Callable  # (request id) -> a record
    image_min: int = 1
    video_min: int = 1
    resolutions: tuple = ("720p",)
    aspects: tuple = ("16:9", "9:16", "1:1", "21:9")
    image_exts: tuple = (".png", ".jpg", ".jpeg")
    image_codecs: tuple = ("png", "mjpeg")
    image_rules: bool = False  # Kling: min side 300 px, aspect 2:5-5:2
    image_px: tuple | None = None
    image_mp: float | None = None
    guide_is_length: bool = True  # the videos together are as long as the take
    audio: bool = True
    audio_max: int = 0
    audio_s: tuple = (0, 0)
    audio_total: float | None = None
    keep_sound: str | None = None
    gen_audio: bool = False
    body_kinds: tuple = KINDS
    src_tag: re.Pattern | None = None  # None: the runner's own forms
    bare_labels: bool = False
    prompt_cap: int | None = None
    prompt_warn: int | None = None
    prompt_note: str = ""
    lint: bool = False
    drafts: bool = False  # it has the provider's own 480p preview
    output_note: Callable = lambda inp: ""
    job_checks: Callable = lambda job: []
    quote: Callable = lambda rq, s, key, body, ctx: None
    dry_quote: Callable | None = None
    prepare: Callable | None = None
    extra_cost: Callable | None = None


def sends_files(job):
    inp = job.get("inputs") or {}
    return any(inp.get(f"reference_{k}s") for k in KINDS)


def route_of(m: PaidModel, name: str) -> Route:
    """The route of a paid model: everything of it is what the model and its provider say of themselves."""
    way, x = m.ways[name], m.limits
    provider = PROVIDERS[way.provider]

    def price(inp, durs):
        guide = round(sum(durs)) if m.guide_is_length else 0
        secs, rate = m.charge(name, inp["resolution"], inp["duration"], guide)
        return secs, guide, rate

    return Route(
        name=name, provider=provider, model=way.model, durations=m.durations, durations_label=f"{m.durations[0]}-{m.durations[-1]} s",
        image_min=m.fewest_pictures, image_max=m.most["image"], video_min=0, video_max=m.most["video"], audio_max=m.most["audio"],
        max_files=x.files or sum(m.most.values()), video_mb=UPLOAD_MB, video_s=x.clip_s, video_total=x.clips_s, video_px=x.clip_px,
        fps_range=x.clip_fps, audio_s=x.sound_s, audio_total=x.sounds_s, image_px=x.image_px, image_mp=x.image_mp, image_exts=x.image_exts,
        image_codecs=x.image_codecs, resolutions=tuple(dict.fromkeys(q.res for q in m.qualities.values() if not q.draft)), aspects=m.aspects,
        guide_is_length=m.guide_is_length, gen_audio=True, tag=m.sent_name, tag_re=m.SENT, kind_of=lambda k: k.group(1).lower(), src_tag=m.NAMES,
        bare_labels=m.bare_names, prompt_cap=m.prompt_max, prompt_warn=m.prompt_warn, prompt_note=m.prompt_note, lint=m.refuses_prompt,
        drafts=any(q.draft for q in m.qualities.values()), output_note=m.output_note, price=price,
        label=lambda job: provider.address(m.endpoint(name, sends_files(job))),
        build=lambda ctx, inp, urls, job, prep=None: m.body(name, ctx["text"], inp, {k: [urls[str(p)] for p in ctx[f"{k}s"]] for k in KINDS}),
        submit=lambda rq, s, key, body, job: provider.submit(rq, s, key, body, job, m.endpoint(name, sends_files(job)), way.app),
        rec_for_id=lambda pid: provider.rec_for_id(pid, way.app), dry_quote=fal_dry_quote if m.uploads_on_check else None)


# Kling 4.0's reference limits (Replicate schema, Kling guide, fal x-fal blocks)
KLING_MEDIA = dict(video_s=(3, 30.05), video_total=30.05, video_px=(700, 4553), image_rules=True)


# ---------------------------------------------------------------- Replicate (kwaivgi/kling-v4.0, schema 2026-10-31)

RP_API = "https://api.replicate.com/v1"


def bearer(key):
    return {"Authorization": f"Bearer {key}", "User-Agent": UA}


def rp_upload(rq, s, key, p):
    # Replicate's documented form: one "content" part with filename and type
    r = key_post(s, f"{RP_API}/files", RP_API, bearer(key), 600, files={"content": (p.name, p.data, p.mime)})
    if r.status_code not in (200, 201):
        sys.exit(f"upload failed for {p.name}: HTTP {r.status_code} {r.text[:300]} (nothing billed)")
    return r.json()["urls"]["get"]


def rp_build(ctx, inp, urls, job, prep=None):
    return {"prompt": ctx["text"], "duration": inp["duration"], "resolution": inp["resolution"],
            "aspect_ratio": inp["aspect_ratio"], "reference_images": [urls[str(p)] for p in ctx["images"]],
            "reference_videos": [urls[str(p)] for p in ctx["videos"]]}


def rp_submit(rq, s, key, body, job):
    version, r = job.get("version"), None
    try:
        if version:
            r = key_post(s, f"{RP_API}/predictions", RP_API, bearer(key), 120, json={"version": version, "input": body})
        if r is None:  # an official model is asked for by its name
            r = key_post(s, f"{RP_API}/models/{job['model']}/predictions", RP_API, bearer(key), 120, json={"input": body})
        elif r.status_code in (404, 422) and "version" in r.text.lower():
            # official models may refuse a pinned version id; a 4xx here created nothing, so this is not a resubmit
            print(f"  version route refused (HTTP {r.status_code}); using the model route")
            r = key_post(s, f"{RP_API}/models/{job['model']}/predictions", RP_API, bearer(key), 120, json={"input": body})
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
            "model": job["model"], "version": pred.get("version", version), "status": pred.get("status")}


def rp_fetch(rq, s, key, rec):
    r = key_get(s, rec["poll_url"], RP_API, bearer(key))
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


# ---------------------------------------------------------------- WaveSpeed (_archive/tasks/research_wavespeed_kling4_api_2026-10-31.md)
# Built and dry-running; nothing key-dependent exercised. Not the default route since 2026-10-31 (user moved to fal).

WS_API = "https://api.wavespeed.ai/api/v3"
WS_MODEL = "kwaivgi/kling-v4.0/reference-to-video"


def ws_upload(rq, s, key, p):
    """Ticket + PUT (no Authorization on the pre-signed URL), legacy multipart fallback under 100 MB."""
    size, why = len(p.data), ""
    try:
        r = key_post(s, f"{WS_API}/media/uploads", WS_API, bearer(key), 60,
                     json={"filename": p.name, "size": size, "content_type": p.mime})
        body = rjson(r)
        if r.status_code == 200 and body.get("code") == 200:
            d = body["data"]
            up = d["upload"]
            pr = put_to_ticket(rq, up.get("method", "PUT"), up["url"], p, up.get("headers") or {})
            if 200 <= pr.status_code < 300:
                return d["download_url"]
            why = f"PUT HTTP {pr.status_code}"
        else:
            why = f"ticket HTTP {r.status_code} {body.get('message', '')}"
    except (rq.RequestException, KeyError) as e:
        why = type(e).__name__
    if size >= 100 * MB:
        sys.exit(f"upload of {p.name} failed ({why}) and it is too big for the legacy upload")
    print(f"  upload ticket failed for {p.name} ({why}); using the legacy upload")
    r = key_post(s, f"{WS_API}/media/upload/binary", WS_API, bearer(key), 900, files={"file": (p.name, p.data, p.mime)})
    body = rjson(r)
    if r.status_code != 200 or body.get("code") != 200:
        sys.exit(f"upload of {p.name} failed: HTTP {r.status_code} {body.get('message', '')} (nothing billed)")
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
    r = key_post(s, f"{WS_API}/model/price", WS_API, bearer(key), 60, json={"model_id": WS_MODEL, "inputs": body})
    b = rjson(r)
    if r.status_code == 200 and b.get("code") == 200:
        return f"WaveSpeed quote: {json.dumps(b.get('data'))}"
    return f"WaveSpeed quote failed: HTTP {r.status_code} code {b.get('code')} {b.get('message', '')}"


def ws_dry_quote(route, rq, s, key, job_dir, inp, ctx):
    print("  quote: uploading the reference video so WaveSpeed can measure it (free, kept 7 days, reused by --go)")
    urls = {str(f): upload(route, f, ctx, job_dir, lambda p: ws_upload(rq, s, key, p)) for f in ctx["videos"]}
    body = ws_build({**ctx, "images": [], "audios": []}, inp, urls, None)  # images and audio are not priced
    return ws_quote(rq, s, key, body, ctx) + "  (computed above: list price, before any promotion)"


def ws_submit(rq, s, key, body, job):
    try:
        r = key_post(s, f"{WS_API}/{WS_MODEL}", WS_API, bearer(key), 120, json=body)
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
    r = key_get(s, f"{WS_API}/predictions/{in_path(store.id_of(rec))}/result", WS_API, bearer(key))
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


# ---------------------------------------------------------------- fal (_archive/tasks/research_fal_kling4_api_2026-10-31.md)

FAL_QUEUE = "https://queue.fal.run"
FAL_REST, FAL_CDN = "https://rest.fal.ai", "https://v3.fal.media"
FAL_MODEL = "kling/v4/reference-to-video"  # the listed endpoint, not the unlisted fal-ai/kling-video/... duplicate
FAL_VOICE_MODEL = "fal-ai/kling-video/create-voice"
FAL_VOICE_USD = 0.007
FAL_VOICE_CACHE = "fal_voice.json"
FAL_TAG = {"image": "Image", "video": "Video", "audio": "Voice"}  # the voice clip becomes voice_ids -> @Voice1


def fal_auth(key):
    return {"Authorization": f"Key {key}", "User-Agent": UA}


def fal_upload(rq, s, key, p):
    """fal CDN v3: token, then raw bytes with X-Fal-File-Name -> access_url; GCS initiate + PUT as the fallback."""
    why, url = "", None
    try:
        cdn = getattr(s, "fal_cdn", None)  # the token serves the whole session
        if cdn is None:
            r = key_post(s, f"{FAL_REST}/storage/auth/token?storage_type=fal-cdn-v3", FAL_REST,
                         {**fal_auth(key), "Content-Type": "application/json"}, 60, json={})
            if r.status_code != 200:
                raise ValueError(f"token HTTP {r.status_code} {r.text[:200]}")
            cdn = s.fal_cdn = r.json()
        r = key_post(s, f"{FAL_CDN}/files/upload", FAL_CDN,
                     {"Authorization": f"{cdn.get('token_type', 'Bearer')} {cdn['token']}", "Content-Type": p.mime,
                      "X-Fal-File-Name": p.name, "User-Agent": UA}, 900, data=io.BytesIO(p.data))
        if r.status_code in (200, 201) and rjson(r).get("access_url"):
            url = r.json()["access_url"]
        else:
            why = f"CDN upload HTTP {r.status_code} {r.text[:200]}"
    except rq.RequestException as e:  # its text can hold the header with the key
        why = type(e).__name__
    except (ValueError, KeyError) as e:
        why = f"{type(e).__name__}: {e}"[:200]
    if url is None:
        print(f"  fal CDN upload failed for {p.name} ({why}); using the GCS upload")
        r = key_post(s, f"{FAL_REST}/storage/upload/initiate?storage_type=gcs", FAL_REST, fal_auth(key), 60,
                     json={"file_name": p.name, "content_type": p.mime})
        b = rjson(r)
        if r.status_code != 200 or not b.get("upload_url"):
            sys.exit(f"upload of {p.name} failed: HTTP {r.status_code} {str(b)[:300]} (nothing billed)")
        pr = put_to_ticket(rq, "PUT", b["upload_url"], p, {"Content-Type": p.mime})
        if not 200 <= pr.status_code < 300:
            sys.exit(f"upload of {p.name} failed: PUT HTTP {pr.status_code} (nothing billed)")
        url = b["file_url"]
    ext = p.file.suffix
    if not url.split("?")[0].lower().endswith(ext.lower()):  # the Replicate take_1 failure, caught early
        sys.exit(f"fal returned {url} for {p.name}: the {ext} extension was lost (nothing billed)")
    return url


def fal_voice_state(job_dir, clip):
    cache_file = job_dir / FAL_VOICE_CACHE
    cache = json.loads(cache_file.read_text(encoding="utf-8")) if cache_file.exists() else {}
    return cache_file, cache, cache.get(clip.sha256) or {}


def fal_extra_cost(job_dir, audios, usd):
    if not audios:
        return ""
    _, _, st = fal_voice_state(job_dir, piece(audios[0]))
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
    own = ctx["audios"][0]
    clip = piece(own, ctx.get("held", {}).get(own))
    cache_file, cache, st = fal_voice_state(job_dir, clip)
    if st.get("voice_id"):
        print(f"  voice    reusing {st['voice_id']}")
        return {"voice_ids": [st["voice_id"]], "voice_clip": clip.name}
    if not st.get("request_id"):  # submit once; a crash after this point resumes the same request on the next run
        clip_url = cached_upload(FAL, clip, job_dir, lambda: fal_upload(rq, s, key, clip), ctx["origin"].get(own))
        try:
            r = key_post(s, f"{FAL_QUEUE}/{FAL_VOICE_MODEL}", FAL_QUEUE, fal_auth(key), 120, json={"voice_url": clip_url})
        except rq.RequestException as e:
            sys.exit(f"create-voice outcome unknown ({type(e).__name__}); check the fal dashboard before rerunning")
        b = rjson(r)
        if r.status_code != 200 or not b.get("request_id"):
            sys.exit(f"create-voice refused: HTTP {r.status_code} {str(b)[:300]}")
        st = {"clip": os.path.relpath(ctx["origin"].get(own, own), job_dir).replace("\\", "/"), "clip_url": clip_url,
              "request_id": b["request_id"], **fal_addresses(b, "fal-ai/kling-video"),
              "requested_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        cache[clip.sha256] = st
        files.swap_in(cache_file, files.as_json(cache))
        print(f"  create-voice {b['request_id']} submitted (${FAL_VOICE_USD})")
    res = fal_queue_wait(rq, s, key, st["status_url"], st["response_url"], "create-voice", 600)
    if not res.get("voice_id"):
        sys.exit(f"create-voice returned no voice_id: {str(res)[:300]}")
    st.update({"voice_id": res["voice_id"], "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    cache[clip.sha256] = st
    files.swap_in(cache_file, files.as_json(cache))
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
        r = key_post(s, f"{FAL_QUEUE}/{endpoint}", FAL_QUEUE, fal_auth(key), 120, json=body)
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


def fal_made(body):
    """(the address of what a finished request made, what fal says of it): a video, or the one picture that was asked for."""
    if not isinstance(body, dict):
        return None, {}
    kind, x = ("video", body.get("video")) if body.get("video") else ("images", body.get("images"))
    first = x[0] if isinstance(x, list) and x else x
    return (first.get("url") if isinstance(first, dict) else None), {kind: x}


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
    url, made = fal_made(body)
    if res.status_code != 200 or not url:
        return "failed", (f"HTTP {res.status_code}", json.dumps(body.get("detail", body))[:600], body)
    return "done", (url, {**made, "metrics": st.get("metrics"),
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
            url = upload(route, p, ctx, job_dir, lambda x: fal_upload(rq, s, key, x))
            print(f"    {route.tag(k, i):<9} {url}")
    return "fal price: fal publishes no price endpoint for this model; the Billed line above is the estimate"


PROVIDERS = {
    "fal": Provider(
        "fal", "fal", FAL_QUEUE, "FAL_KEY", KEYS / "fal_token.txt", cache_days=6, upload=fal_upload, submit=fal_submit, fetch=fal_fetch,  # its CDN keeps files at least 7 days
        can_poll=lambda rec: "status_url" in rec and "response_url" in rec,
        rec_for_id=lambda pid, app: {"prediction_id": pid, **fal_addresses({"request_id": pid}, app)}, address=lambda path: f"{FAL_QUEUE}/{path}",
        key_page="https://fal.ai/dashboard/keys"),
    "replicate": Provider(
        "replicate", "Replicate", RP_API, "REPLICATE_API_TOKEN", KEYS / "replicate_token.txt", cache_days=0, upload=rp_upload,  # its files are not used again across runs
        submit=lambda rq, s, key, body, job, path, app: rp_submit(rq, s, key, body, job), fetch=rp_fetch, can_poll=lambda rec: "poll_url" in rec,
        rec_for_id=lambda pid, app: {"prediction_id": pid, "poll_url": f"{RP_API}/predictions/{in_path(pid)}"},
        address=lambda path: f"{RP_API}/models/{path}", key_page="https://replicate.com/account/api-tokens"),
    "wavespeed": Provider(
        "wavespeed", "WaveSpeed", WS_API, "WAVESPEED_API_KEY", KEYS / "wavespeed_token.txt", cache_days=6, upload=ws_upload,
        submit=lambda rq, s, key, body, job, path, app: ws_submit(rq, s, key, body, job), fetch=ws_fetch, can_poll=lambda rec: "prediction_id" in rec,
        rec_for_id=lambda pid, app: {"prediction_id": pid}, address=lambda path: path, key_page="https://wavespeed.ai/accesskey"),
}

# ---------------------------------------------------------------- Kling 4.0: no job is aimed at it; its runner still fetches what was made
KLING = dict(image_max=10, video_max=5, durations=range(3, 31), durations_label="3-30 s", max_files=15)
REPLICATE = Route(
    **KLING_MEDIA, **KLING, name="replicate", provider=PROVIDERS["replicate"], model="kwaivgi/kling-v4.0",
    label=lambda job: f"{job['model']} @ {job.get('version', '?')[:12]}",
    job_checks=lambda job: [("Replicate version id", bool(re.fullmatch(r"[0-9a-f]{64}", job.get("version", ""))), job.get("version", ""))],
    tag=lambda kind, n: f"@{kind}_{n}", tag_re=re.compile(r"@(image|video)_(\d+)"), kind_of=lambda m: m.group(1), audio=False, video_mb=300,
    prompt_cap=26000, price=lambda inp, durs: (inp["duration"] + max(min(round(sum(durs)), 30), inp["duration"]),
                                               min(round(sum(durs)), 30), {"720p": 0.094, "1080p": 0.141}.get(inp["resolution"])),
    build=rp_build, submit=rp_submit, rec_for_id=lambda pid: PROVIDERS["replicate"].rec_for_id(pid, ""), body_kinds=("image", "video"),
    fps_range=(24, 1e9))
WAVESPEED = Route(
    **KLING_MEDIA, **KLING, name="wavespeed", provider=PROVIDERS["wavespeed"], model="kwaivgi/kling-v4.0", label=lambda job: WS_MODEL,
    tag=lambda kind, n: f"@{kind.capitalize()}{n}", tag_re=re.compile(r"@(Image|Video|Audio)(\d+)"), kind_of=lambda m: m.group(1).lower(),
    audio_max=3, audio_s=(5, 30), keep_sound="keep_original_sound", video_mb=200,
    prompt_note="WaveSpeed limit unverified: fal 26,000, some wrappers 2,500; sent as-is", price=ws_price, build=ws_build, quote=ws_quote,
    submit=ws_submit, rec_for_id=lambda pid: PROVIDERS["wavespeed"].rec_for_id(pid, ""), dry_quote=ws_dry_quote, fps_range=(24, 1e9))
FAL = Route(
    **KLING_MEDIA, **KLING, name="fal-kling", provider=PROVIDERS["fal"], model="kwaivgi/kling-v4.0", label=lambda job: f"{FAL_QUEUE}/{FAL_MODEL}",
    tag=lambda kind, n: f"@{FAL_TAG[kind]}{n}", tag_re=re.compile(r"@(Image|Video|Voice)(\d+)"),
    kind_of=lambda m: {"Image": "image", "Video": "video", "Voice": "audio"}[m.group(1)], audio_max=3, audio_s=(5, 30), video_mb=UPLOAD_MB,
    prompt_cap=26000, price=fal_price, build=fal_build, submit=fal_submit, rec_for_id=lambda pid: PROVIDERS["fal"].rec_for_id(pid, "kling/v4"),
    dry_quote=fal_dry_quote, body_kinds=("image", "video"), prepare=fal_prepare, extra_cost=fal_extra_cost, fps_range=(23.9, 60.05))

ROUTES = {**{r: route_of(m, r) for m in paid.PAID.values() for r in m.ways},
          "fal-kling": FAL, "fal": FAL, "wavespeed": WAVESPEED, "replicate": REPLICATE}  # "fal" = fal-kling's old name


# ---------------------------------------------------------------- ElevenLabs: the voice

VOICE_API = "https://api.elevenlabs.io"
OUTPUT_FORMAT = "mp3_44100_128"  # the endpoint's default, named explicitly; any plan may use it
CODE_RE = re.compile(r"[a-z0-9_]{1,64}")
QUOTA_CODES = {"quota_exceeded", "insufficient_credits"}
MAX_AUDIO_BYTES = 64 * 1024 * 1024
MAX_JSON_BYTES = 8 * 1024 * 1024
MAX_ERROR_BYTES = 64 * 1024


class Refused(Exception):
    """Nothing was sent: exit 3, message only."""


class Failed(Exception):
    """A request did not give what was asked: exit 4. The message is ours; status and code go to the log."""

    def __init__(self, sentence: str, status=None, code: str = "none"):
        super().__init__(sentence)
        self.status, self.code = status, code


API_HOST = "api.elevenlabs.io"
LOOPBACK_HOSTS = ("127.0.0.1", "::1", "localhost")


def check_api(url: str) -> str:
    """The key goes to exactly two kinds of address: https://api.elevenlabs.io (default port, no path), or this PC
    (127.0.0.1, ::1, localhost; http or https, any port: the stand-in in tests). Anything else is refused before the
    key file is touched."""
    bad = Refused(f"--api must be {VOICE_API} or an address on this PC (127.0.0.1, ::1, localhost): {url!r}")
    try:
        u = urllib.parse.urlsplit(url.strip())
        host, port = (u.hostname or "").lower(), u.port
    except ValueError:
        raise bad from None
    if (u.scheme not in ("http", "https") or u.username or u.password or u.query or u.fragment
            or u.path not in ("", "/")):
        raise bad
    if host in LOOPBACK_HOSTS:
        return url.strip().rstrip("/")
    if u.scheme == "https" and host == API_HOST and port in (None, 443):
        return VOICE_API
    raise bad


def is_loopback(api: str) -> bool:
    return (urllib.parse.urlsplit(api).hostname or "").lower() in LOOPBACK_HOSTS


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the key header to wherever it points: it is a failure instead."""

    def redirect_request(self, req, fp_, code, msg, headers, newurl):  # noqa: D102
        return None


def _opener(api: str):
    handlers = [_NoRedirect()]
    if is_loopback(api):
        handlers.append(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener(*handlers)


def provider_code(body: bytes) -> str:
    """The provider's short error code (detail.code, else the legacy detail.status), or "none". Nothing else of the
    body is kept."""
    try:
        obj = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return "none"
    d = obj.get("detail") if isinstance(obj, dict) else None
    if isinstance(d, dict):
        for k in ("code", "status"):
            v = d.get(k)
            if isinstance(v, str) and CODE_RE.fullmatch(v):
                return v
    return "none"


def trouble(status, code: str) -> str:
    if code in QUOTA_CODES or status == 402:
        return "the account has no characters left for this request"
    if status == 401:
        return "ElevenLabs did not accept the key (401)"
    if status == 429:
        return "ElevenLabs is limiting requests or busy right now (429); try again later"
    if isinstance(status, int) and status >= 500:
        return f"ElevenLabs had a server error ({status})"
    if isinstance(status, int) and 300 <= status < 400:
        return f"ElevenLabs answered with a redirect ({status}), which is not followed"
    return f"ElevenLabs refused the request (HTTP {status})"


def voice_call(api: str, key_file: Path, method: str, path: str, query: dict | None = None, body: dict | None = None,
               accept: str = "application/json", timeout: float = 120.0, limit: int = MAX_JSON_BYTES):
    """One request; returns (status, content type, bytes). The key is read here, at the moment of the call, and
    goes only into the request header. Raises Failed with one sentence of ours."""
    try:
        key = key_file.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        raise Refused(f"the key file {str(key_file).replace(chr(92), '/')} could not be read") from None
    if not key:
        raise Refused(f"the key file {str(key_file).replace(chr(92), '/')} is empty")
    if not can_be_a_key(key):
        raise Refused(f"the key file {str(key_file).replace(chr(92), '/')} {NO_KEY}")
    url = api + path + (("?" + urllib.parse.urlencode(query)) if query else "")
    headers = {"xi-api-key": key, "Accept": accept}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    del key, headers
    try:
        with _opener(api).open(req, timeout=timeout) as r:
            raw = r.read(limit + 1)
            status, ctype = r.status, r.headers.get("Content-Type") or ""
    except urllib.error.HTTPError as e:
        try:
            code = provider_code(e.read(MAX_ERROR_BYTES))
        except (OSError, socket.timeout):
            code = "none"
        status = e.code
        raise Failed(trouble(status, code), status, code) from None
    except (socket.timeout, TimeoutError):
        raise Failed(f"ElevenLabs did not answer within {timeout:g} s", None, "timeout") from None
    except (urllib.error.URLError, OSError, ValueError):
        raise Failed("ElevenLabs could not be reached", None, "unreachable") from None
    finally:
        req = None  # noqa: F841  (the request object holds the header; drop it now)
    if len(raw) > limit:
        raise Failed("the answer was larger than this runner accepts", status, "too_large")
    return status, ctype, raw


def is_mp3(data: bytes, ctype: str) -> bool:
    if ctype.split(";")[0].strip().lower().startswith(("application/json", "text/")):
        return False
    return data[:3] == b"ID3" or (len(data) >= 2 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0)


def speak(api: str, key_file: Path, voice: str, text: str, model: str, timeout: float) -> bytes:
    status, ctype, data = voice_call(api, key_file, "POST", f"/v1/text-to-speech/{urllib.parse.quote(voice, safe='')}",
                                     {"output_format": OUTPUT_FORMAT}, {"text": text, "model_id": model},
                                     accept="audio/mpeg", timeout=timeout, limit=MAX_AUDIO_BYTES)
    if not data or not is_mp3(data, ctype):
        raise Failed("the answer was not audio", status, "not_audio")
    return data
