"""Speak a scene's lines with ElevenLabs and place each file on the scene (contract 4, Part 11.2). Paid: the director
starts it; Claude never does.

    python scripts/film_production/voice_run.py <project> <sid> [--line lNN ...]                  # dry run: no network
    python scripts/film_production/voice_run.py <project> <sid> [--line lNN ...] --go --expect H  # speaks
    python scripts/film_production/voice_run.py voices [--go]                  # the account's voices, characters left
    options: --model M (default eleven_multilingual_v2), --api URL (env FILM_ELEVENLABS_URL),
             --key-file PATH (env FILM_ELEVENLABS_KEY_FILE), --voices-file PATH (env FILM_ELEVENLABS_VOICES),
             --fp PATH (env FILM_FP: the fp used to register), --timeout S (120)

The dry run lists each line it would speak (who, voice name and id, characters), the total characters (the provider's
billing unit), every problem, where each file would be written, and a hash of all of that. Lines that already have a
current sound (fp.sound_is_current) are skipped unless named with --line. --go needs that hash back as --expect: it is
refused when the lines, voices or model changed since the dry run, when there is a problem, when the key file is missing,
or inside a Film Desk Claude turn (FILM_DESK_PANEL set at all). Per line: one request, the audio written to
audio/voice/<sid>_<lNN>_<UTC stamp>.mp3 in the project (written under a temp name, then linked to its final name,
never over a file: a final name only ever holds the whole audio), then `fp audio <p> <sid> add <file>
--kind voice --label "<who>: <first words>" --line lNN --voice-id ID --model M [--at SEC]`. A failed line stops the
run; lines already made stay. A run log takes/runs/voice_<sid>_<stamp>_<pid>.log keeps status codes and the
provider's short error code, never the key and never a response body.

`voices --go` makes read-only requests (the voices list, page by page, and the subscription) and writes the voice ids,
names and characters left to pipelines/film/tools/elevenlabs_voices.json for the desk's voice picker.

The provider's interface (checked 2026-12-20):
  key header `xi-api-key`                     https://elevenlabs.io/docs/api-reference/authentication
  POST /v1/text-to-speech/{voice_id}?output_format=mp3_44100_128, JSON {"text", "model_id"} -> the audio bytes
                                              https://elevenlabs.io/docs/api-reference/text-to-speech/convert
  GET /v2/voices?page_size=100[&next_page_token=T] -> {voices: [{voice_id, name}], has_more, next_page_token}
                                              https://elevenlabs.io/docs/api-reference/voices/search
  GET /v1/user/subscription -> {tier, character_count, character_limit, next_character_count_reset_unix, status}
                                              https://elevenlabs.io/docs/api-reference/user/subscription/get
  errors {"detail": {"type", "code", "message", "status" (legacy), ...}}
                                              https://elevenlabs.io/docs/eleven-api/resources/errors

Exit codes: 0 done (dry run printed, or every line made and registered); 1 bad input; 2 ledger missing or corrupt;
3 refused (nothing was sent); 4 a request failed (lines made before it stay); 5 a file was made but the ledger did not
register it (the line says how to register it by hand).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from film_production import fp  # noqa: E402

EXIT_OK, EXIT_INPUT, EXIT_LEDGER, EXIT_REFUSED, EXIT_FAILED, EXIT_UNREGISTERED = 0, 1, 2, 3, 4, 5
DEFAULT_API = "https://api.elevenlabs.io"
# The endpoint's own default model (text-to-speech/convert); the models page names it the most stable on long-form.
DEFAULT_MODEL = "eleven_multilingual_v2"
OUTPUT_FORMAT = "mp3_44100_128"  # the endpoint's default, named explicitly; any plan may use it
DEFAULT_TIMEOUT_S = 120.0
KEY_FILE = fp.ROOT / "pipelines" / "film" / "tools" / "elevenlabs_key.txt"
VOICES_FILE = fp.ROOT / "pipelines" / "film" / "tools" / "elevenlabs_voices.json"
VOICE_DIR = "audio/voice"
RUNS_DIR = "takes/runs"
MODEL_RE = re.compile(r"[a-z0-9_]{1,64}")
CODE_RE = re.compile(r"[a-z0-9_]{1,64}")
QUOTA_CODES = {"quota_exceeded", "insufficient_credits"}
MAX_AUDIO_BYTES = 64 * 1024 * 1024
MAX_JSON_BYTES = 8 * 1024 * 1024
MAX_ERROR_BYTES = 64 * 1024
MAX_VOICE_PAGES = 50
LABEL_WORDS = 8
FP_TIMEOUT_S = 120
PANEL_REFUSAL = "a paid voice run cannot be started from the Film Desk's Claude panel. The director starts it."


class Refused(Exception):
    """Nothing was sent: exit 3, message only."""


class Failed(Exception):
    """A request did not give what was asked: exit 4. The message is ours; status and code go to the log."""

    def __init__(self, sentence: str, status=None, code: str = "none"):
        super().__init__(sentence)
        self.status, self.code = status, code


# --------------------------------------------------------------------------- the address
API_HOST = "api.elevenlabs.io"
LOOPBACK_HOSTS = ("127.0.0.1", "::1", "localhost")


def check_api(url: str) -> str:
    """The key goes to exactly two kinds of address: https://api.elevenlabs.io (default port, no path), or this PC
    (127.0.0.1, ::1, localhost; http or https, any port: the stand-in in tests). Anything else is refused before the
    key file is touched."""
    bad = Refused(f"--api must be {DEFAULT_API} or an address on this PC (127.0.0.1, ::1, localhost): {url!r}")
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
        return DEFAULT_API
    raise bad


def is_loopback(api: str) -> bool:
    return (urllib.parse.urlsplit(api).hostname or "").lower() in LOOPBACK_HOSTS


# --------------------------------------------------------------------------- the one place the key is read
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


def call(api: str, key_file: Path, method: str, path: str, query: dict | None = None, body: dict | None = None,
         accept: str = "application/json", timeout: float = DEFAULT_TIMEOUT_S, limit: int = MAX_JSON_BYTES):
    """One request; returns (status, content type, bytes). The key is read here, at the moment of the call, and
    goes only into the request header. Raises Failed with one sentence of ours."""
    try:
        key = key_file.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        raise Refused(f"the key file {fp.posix(key_file)} could not be read") from None
    if not key:
        raise Refused(f"the key file {fp.posix(key_file)} is empty")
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
        raise Failed(f"ElevenLabs did not answer within {fp.num(timeout)} s", None, "timeout") from None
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
    status, ctype, data = call(api, key_file, "POST", f"/v1/text-to-speech/{urllib.parse.quote(voice, safe='')}",
                               {"output_format": OUTPUT_FORMAT}, {"text": text, "model_id": model},
                               accept="audio/mpeg", timeout=timeout, limit=MAX_AUDIO_BYTES)
    if not data or not is_mp3(data, ctype):
        raise Failed("the answer was not audio", status, "not_audio")
    return data


# --------------------------------------------------------------------------- the plan (no network)
def clean(text, cap: int = 100) -> str:
    s = "".join(ch for ch in str(text) if unicodedata.category(ch) not in ("Cc", "Cf"))
    return " ".join(s.split())[:cap]


def read_voices(path: Path) -> dict:
    """The voices file the `voices --go` call wrote, or {} when it is missing or does not read."""
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return {}
    return obj if isinstance(obj, dict) else {}


def label_for(who: str, text: str) -> str:
    words = " ".join(text.split()).split(" ")
    first = " ".join(words[:LABEL_WORDS]) + (" ..." if len(words) > LABEL_WORDS else "")
    label = f"{who}: {first}"
    cap = fp.AUDIO_LABEL_MAX
    return label if len(label) <= cap else label[:cap - 4].rstrip() + " ..."


def plan(L, sc: dict, named: list[str] | None, model: str, voices: dict) -> dict:
    data = L.data
    lines = sc.get("lines") or []
    cast = data["bible"].get("cast") or {}
    known = {v.get("voice_id"): v.get("name") for v in voices.get("voices") or [] if isinstance(v, dict)}
    if named:
        have = {ln["id"] for ln in lines}
        unknown = [x for x in named if x not in have]
        if unknown:
            raise fp.UserError(f"scene {sc['id']} has no line {', '.join(unknown)} "
                               f"(have: {', '.join(sorted(have)) or 'none'})")
        chosen, skipped = [ln for ln in lines if ln["id"] in named], []
    else:
        chosen, skipped = [], []
        for ln in lines:
            cur = [x["id"] for x in fp.line_sounds(sc, ln["id"]) if fp.sound_is_current(data, ln, x)]
            (skipped if cur else chosen).append((ln, cur) if cur else ln)
    items, problems = [], []
    for ln in chosen:
        who, text = ln.get("who") or "", ln.get("text") or ""
        voice = fp.line_voice(data, ln)
        if who == fp.NARRATOR or ln.get("voice_id"):
            name = known.get(voice) or ((cast.get(who) or {}).get("voice_name")
                                        if voice and voice == (cast.get(who) or {}).get("voice_id") else None)
        else:
            name = (cast.get(who) or {}).get("voice_name") or known.get(voice)
        if who != fp.NARRATOR and who not in cast:
            problems.append(f"{ln['id']}: the speaker {who or '(none)'} is not in the cast")
        if not voice:
            problems.append(f"{ln['id']}: {who or 'the speaker'} has no voice (fp cast {L.cli} set {who or '<Name>'} "
                            f"--voice-id ID, or --voice-id on the line)")
        elif not fp.VOICE_ID_RE.fullmatch(voice):
            problems.append(f"{ln['id']}: the voice id {voice!r} is not a voice id")
        if not text.strip():
            problems.append(f"{ln['id']}: the text is empty")
        items.append({"id": ln["id"], "who": who, "text": text, "voice_id": voice, "voice_name": name,
                      "at_s": ln.get("at_s"), "chars": len(text)})
    facts = {"project": L.data.get("project"), "scene": sc["id"], "model": model, "format": OUTPUT_FORMAT,
             "lines": [{k: it[k] for k in ("id", "who", "text", "voice_id", "at_s")} for it in items],
             "problems": problems}
    h = hashlib.sha1(json.dumps(facts, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    return {"items": items, "skipped": skipped, "problems": problems, "chars": sum(i["chars"] for i in items),
            "hash": h}


# --------------------------------------------------------------------------- files written by --go
def stamp() -> str:
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())


def reserve(folder: Path, base: str, ext: str) -> Path:
    """A new file name in folder, created empty and exclusively: base.ext, else base_1.ext, ..."""
    folder.mkdir(parents=True, exist_ok=True)
    k = 0
    while True:
        p = folder / (f"{base}{ext}" if k == 0 else f"{base}_{k}{ext}")
        try:
            os.close(os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            return p
        except FileExistsError:
            k += 1


def place_audio(folder: Path, base: str, ext: str, data: bytes) -> Path:
    """Write data under a temp name in folder, then give it its final name (base.ext, else base_1.ext, ...) with
    os.link, which fails rather than overwrite. A file with the final name exists only when it holds all of data; on
    any failure the temp file goes and nothing is left behind."""
    folder.mkdir(parents=True, exist_ok=True)
    tmp = reserve(folder, f".{base}_{os.getpid()}", ext + ".tmp")
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        k = 0
        while True:
            p = folder / (f"{base}{ext}" if k == 0 else f"{base}_{k}{ext}")
            try:
                os.link(tmp, p)
                return p
            except FileExistsError:
                k += 1
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def write_json_beside(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


class RunLog:
    """takes/runs/voice_<sid>_<stamp>_<pid>.log: a new name per run, rewritten beside and swapped whole per line."""

    def __init__(self, proj: Path, sid: str):
        self.path = reserve(proj / RUNS_DIR, f"voice_{sid}_{stamp()}_{os.getpid()}", ".log")
        self.lines: list[str] = []

    def add(self, line: str) -> None:
        self.lines.append(f"{fp.now()} {line}".rstrip("\n"))
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text("\n".join(self.lines) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)


def tool_cmd(path: str) -> list[str]:
    return [sys.executable, path] if path.lower().endswith(".py") else [path]


def fp_add(fp_path: str, proj: Path, sid: str, f: Path, it: dict, model: str) -> list[str]:
    cmd = [*tool_cmd(fp_path), "audio", str(proj), sid, "add", str(f), "--kind", "voice",
           "--label", label_for(it["who"], it["text"]), "--line", it["id"], "--voice-id", it["voice_id"],
           "--model", model]
    if it.get("at_s") is not None:
        cmd += ["--at", str(fp.num(it["at_s"]))]
    return cmd


# --------------------------------------------------------------------------- the scene run
def scene_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="voice_run.py", allow_abbrev=False,
                                 description="Speak a scene's lines with ElevenLabs.")
    ap.add_argument("project")
    ap.add_argument("sid")
    ap.add_argument("--line", nargs="+", action="extend", metavar="lNN", help="speak these lines (even if current)")
    ap.add_argument("--go", action="store_true", help="speak (the director's start); without it, a dry run")
    ap.add_argument("--expect", help="the hash the dry run printed")
    common(ap)
    return ap


def common(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--model", default=DEFAULT_MODEL, help=f"the ElevenLabs model id (default {DEFAULT_MODEL})")
    ap.add_argument("--api", default=os.environ.get("FILM_ELEVENLABS_URL") or DEFAULT_API)
    ap.add_argument("--key-file", default=os.environ.get("FILM_ELEVENLABS_KEY_FILE") or str(KEY_FILE))
    ap.add_argument("--voices-file", default=os.environ.get("FILM_ELEVENLABS_VOICES") or str(VOICES_FILE))
    ap.add_argument("--fp", default=os.environ.get("FILM_FP") or str(Path(fp.__file__).resolve()))
    ap.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_S, help="seconds a request may take")


def left_line(voices: dict, path: Path) -> str:
    ch = voices.get("characters") if isinstance(voices.get("characters"), dict) else None
    if not ch or not isinstance(ch.get("left"), int):
        return f"characters left: not known (voice_run.py voices --go writes {fp.posix(path)})"
    return (f"characters left: {ch['left']} of {ch.get('limit')} as of {voices.get('fetched') or 'an unknown date'} "
            f"({path.name})")


def run_scene(argv) -> int:
    a = scene_parser().parse_args(argv)
    if a.go and "FILM_DESK_PANEL" in os.environ:  # set at all, even to nothing; before anything is read
        raise Refused(PANEL_REFUSAL)
    api = check_api(a.api)
    if not MODEL_RE.fullmatch(a.model):
        raise fp.UserError(f"--model {a.model!r} is not a model id (lowercase letters, digits and _)")
    if a.timeout <= 0:
        raise fp.UserError("--timeout must be > 0")
    key_file, voices_file = Path(a.key_file), Path(a.voices_file)
    L = fp.Ledger(a.project).load()
    sc = fp.find_scene(L.data, a.sid)
    voices = read_voices(voices_file)
    p = plan(L, sc, list(dict.fromkeys(a.line)) if a.line else None, a.model, voices)
    items = p["items"]
    blockers = [f"problem: {x}" for x in p["problems"]]
    if not key_file.is_file():
        blockers.append(f"the key file {fp.posix(key_file)} is missing (one line: the ElevenLabs key)")

    name = f" ({sc['name']})" if sc.get("name") else ""
    print(f"scene {sc['id']}{name} of {L.data.get('project')}: {len(items)} line(s) to speak, {len(p['skipped'])} "
          f"skipped (a current sound); model {a.model}, {OUTPUT_FORMAT}, {api}")
    for it in items:
        at = f" at {fp.num(it['at_s'])} s" if it.get("at_s") is not None else ""
        voice = (f"voice {it['voice_name'] or 'name not known'} ({it['voice_id']})" if it["voice_id"]
                 else "no voice")
        print(f"  {it['id']} {it['who'] or '(no speaker)'}: {voice}, {it['chars']} characters{at} -> "
              f"{VOICE_DIR}/{sc['id']}_{it['id']}_<stamp>.mp3")
    for ln, cur in p["skipped"]:
        print(f"  {ln['id']} {ln.get('who')}: skipped, current sound {', '.join(cur)} (name it with --line to speak "
              f"it again)")
    print(f"total: {p['chars']} characters (the provider bills characters)")
    print(left_line(voices, voices_file))
    print(f"writes: each file in {fp.posix(L.dir / VOICE_DIR)}, a run log in {fp.posix(L.dir / RUNS_DIR)}; registers "
          f"each with")
    print(f"  fp audio {L.cli} {sc['id']} add <file> --kind voice --label \"<who>: <first words>\" --line lNN "
          f"--voice-id ID --model {a.model} [--at SEC]")
    for b in blockers:
        print(f"  blocked: {b}")
    print(f"expect: {p['hash']}")
    if not a.go:
        if items and not blockers:
            go = ["voice_run.py", a.project, sc["id"], *(["--line", *a.line] if a.line else []),
                  *(["--model", a.model] if a.model != DEFAULT_MODEL else []), "--go", "--expect", p["hash"]]
            print("to speak: " + subprocess.list2cmdline(go))
        print("dry run: nothing sent, nothing written" + (" (--go would be refused)" if blockers else ""))
        return EXIT_OK

    if not a.expect:
        raise Refused("--go needs --expect <the hash the dry run printed>")
    if a.expect != p["hash"]:
        raise Refused("the lines, voices or model changed since the dry run: run it again and use its hash")
    if blockers:
        raise Refused(blockers[0] + (f" (and {len(blockers) - 1} more above)" if len(blockers) > 1 else ""))
    if not items:
        print("nothing to speak: every line has a current sound")
        return EXIT_OK
    return speak_lines(L, sc, a, api, key_file, items, p)


def speak_lines(L, sc, a, api: str, key_file: Path, items: list[dict], p: dict) -> int:
    log = RunLog(L.dir, sc["id"])
    log.add(f"start: {L.data.get('project')} {sc['id']}, {len(items)} line(s), {p['chars']} characters, model "
            f"{a.model}, {OUTPUT_FORMAT}, {api}, expect {p['hash']}")
    made = 0
    for it in items:
        log.add(f"{it['id']} request: voice {it['voice_id']}, {it['chars']} characters")
        try:
            audio = speak(api, key_file, it["voice_id"], it["text"], a.model, a.timeout)
        except Refused as e:
            log.add(f"{it['id']} refused before the request: {e}")
            if not made:
                raise
            print(f"failed: {it['id']}: {e}; {made} of {len(items)} line(s) made before it stay; "
                  f"log {fp.posix(log.path)}")
            return EXIT_FAILED
        except Failed as e:
            log.add(f"{it['id']} failed: HTTP {e.status if e.status is not None else 'none'}, code {e.code}")
            print(f"failed: {it['id']}: {e}; {made} of {len(items)} line(s) made before it stay; "
                  f"log {fp.posix(log.path)}")
            return EXIT_FAILED
        try:
            f = place_audio(L.dir / VOICE_DIR, f"{sc['id']}_{it['id']}_{stamp()}", ".mp3", audio)
        except OSError:
            log.add(f"{it['id']} failed: HTTP 200, {len(audio)} bytes; the file could not be written")
            print(f"failed: {it['id']}: the audio came back but could not be written in "
                  f"{fp.posix(L.dir / VOICE_DIR)}; log {fp.posix(log.path)}")
            return EXIT_FAILED
        log.add(f"{it['id']} HTTP 200, {len(audio)} bytes -> {fp.store_path(L, f)}")
        reg = fp_add(a.fp, L.dir, sc["id"], f, it, a.model)
        try:
            r = subprocess.run(reg, cwd=str(fp.ROOT), capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=FP_TIMEOUT_S)
            rcode, rout = r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()
        except (OSError, subprocess.TimeoutExpired):
            rcode, rout = None, "fp could not be run or did not finish"
        log.add(f"{it['id']} fp exit {rcode}: {rout}")
        if rcode != 0:
            print(f"made but not registered: {it['id']} is in {fp.posix(f)}; register it with "
                  + subprocess.list2cmdline(reg) + f"; log {fp.posix(log.path)}")
            return EXIT_UNREGISTERED
        made += 1
        print(f"{it['id']}: {fp.posix(f)}; " + (rout.splitlines()[-1] if rout else "registered"))
    log.add(f"done: {made} line(s) made and registered")
    print(f"done: {made} line(s), {p['chars']} characters; log {fp.posix(log.path)}")
    return EXIT_OK


# --------------------------------------------------------------------------- voices
def run_voices(argv) -> int:
    ap = argparse.ArgumentParser(prog="voice_run.py voices", allow_abbrev=False,
                                 description="List the ElevenLabs account's voices and the characters left.")
    ap.add_argument("--go", action="store_true", help="ask ElevenLabs (the director's start); without it, a dry run")
    common(ap)
    a = ap.parse_args(argv)
    if a.go and "FILM_DESK_PANEL" in os.environ:
        raise Refused(PANEL_REFUSAL)
    api = check_api(a.api)
    if a.timeout <= 0:
        raise fp.UserError("--timeout must be > 0")
    key_file, out = Path(a.key_file), Path(a.voices_file)
    print(f"asks: GET {api}/v2/voices?page_size=100 (each page), GET {api}/v1/user/subscription (read-only)")
    print(f"writes: {fp.posix(out)}")
    if not a.go:
        blocked = "" if key_file.is_file() else f" (--go would be refused: the key file {fp.posix(key_file)} is missing)"
        print("dry run: nothing sent, nothing written" + blocked)
        return EXIT_OK
    if not key_file.is_file():
        raise Refused(f"the key file {fp.posix(key_file)} is missing (one line: the ElevenLabs key)")
    try:  # no run log: the call reads, spends nothing and writes one file
        found, token = [], None
        for _ in range(MAX_VOICE_PAGES):
            q = {"page_size": 100, **({"next_page_token": token} if token else {})}
            _, _, raw = call(api, key_file, "GET", "/v2/voices", q, timeout=a.timeout)
            page = json.loads(raw.decode("utf-8"))
            for v in page.get("voices") or []:
                if isinstance(v, dict) and isinstance(v.get("voice_id"), str) and fp.VOICE_ID_RE.fullmatch(v["voice_id"]):
                    found.append({"voice_id": v["voice_id"], "name": clean(v.get("name") or "")})
            token = page.get("next_page_token") if page.get("has_more") else None
            if not token:
                break
        _, _, raw = call(api, key_file, "GET", "/v1/user/subscription", timeout=a.timeout)
        sub = json.loads(raw.decode("utf-8"))
        used, limit = int(sub.get("character_count")), int(sub.get("character_limit"))
    except Failed as e:
        print(f"failed: {e} (HTTP {e.status if e.status is not None else 'none'}); nothing written")
        return EXIT_FAILED
    except (UnicodeDecodeError, ValueError, TypeError, AttributeError):
        print("failed: ElevenLabs answered in a shape this runner does not read; nothing written")
        return EXIT_FAILED
    reset = sub.get("next_character_count_reset_unix")
    reset_iso = (datetime.fromtimestamp(reset, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                 if isinstance(reset, (int, float)) else None)
    obj = {"fetched": fp.now(), "voices": found,
           "characters": {"used": used, "limit": limit, "left": max(0, limit - used), "reset": reset_iso,
                          "tier": clean(sub.get("tier") or "", 40)}}
    write_json_beside(out, obj)
    print(f"voices: {len(found)}")
    for v in found:
        print(f"  {v['voice_id']}  {v['name']}")
    print(f"characters left: {obj['characters']['left']} of {limit} this period"
          + (f" (resets {reset_iso})" if reset_iso else ""))
    print(f"written: {fp.posix(out)}")
    return EXIT_OK


def run(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "voices":
        return run_voices(argv[1:])
    return run_scene(argv)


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
        print("error: a file could not be read or written", file=sys.stderr)
        return EXIT_INPUT


if __name__ == "__main__":
    sys.exit(main())
