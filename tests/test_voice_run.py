"""Tests for scripts/film_production/voice_run.py: a scene's lines spoken through ElevenLabs.

Stand-ins only: an HTTP server on 127.0.0.1 with an ephemeral port (audio, 401, quota, 429, 500, a hang past the
timeout, a body that is not audio, a redirect, the voices and subscription reads) and a stand-in fp; one test registers
through the real fp on a temp project. The key file is a temp file holding a made-up value. Nothing is sent to
ElevenLabs, no GPU, no port 8000.
"""
from __future__ import annotations

import json
import re
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from world_file import read_world  # noqa: E402
from film_production import fp, voice_run  # noqa: E402
from film_production.core import cuts  # noqa: E402

KEY = "made-up-test-key-7f3a9c"
SECRET = "PROVIDER-MESSAGE-TEXT"
MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + b"\x00" * 200
QUALITY = re.compile(r"\b(good|clean|best|working)\b", re.I)

FP_STUB = r'''import os, sys
with open(os.environ["STUB_FP_MARKER"], "a", encoding="utf-8") as fh:
    fh.write("\t".join(sys.argv[1:]) + "\n")
print("audio a01 added to " + sys.argv[3] + ": voice")
sys.exit(int(os.environ.get("STUB_FP_EXIT", "0")))
'''


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, status, body: bytes, ctype="application/json", extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _err(self, status, code, legacy=False):
        d = {"status": code, "message": SECRET} if legacy else {"type": "x", "code": code, "message": SECRET}
        self._send(status, json.dumps({"detail": d}).encode())

    def handle_any(self):
        srv = self.server
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else b""
        u = urllib.parse.urlsplit(self.path)
        srv.calls.append({"method": self.command, "path": u.path, "query": urllib.parse.parse_qs(u.query),
                          "key": self.headers.get("xi-api-key"), "body": json.loads(body) if body else None})
        if u.path == "/elsewhere":
            return self._send(200, MP3, "audio/mpeg")
        if u.path == "/v2/voices":
            q = urllib.parse.parse_qs(u.query)
            if "next_page_token" in q:
                page = {"voices": [{"voice_id": "VOICEbbb222", "name": "Bram\x07 Deep"}], "has_more": False,
                        "next_page_token": None, "total_count": 2}
            else:
                page = {"voices": [{"voice_id": "VOICEaaa111", "name": "Ava"}], "has_more": True,
                        "next_page_token": "t2", "total_count": 2}
            return self._send(200, json.dumps(page).encode())
        if u.path == "/v1/user/subscription":
            return self._send(200, json.dumps({"tier": "creator", "character_count": 1200, "character_limit": 100000,
                                               "next_character_count_reset_unix": 1767225600,
                                               "status": "active"}).encode())
        mode = srv.modes.pop(0) if len(srv.modes) > 1 else srv.modes[0]
        if mode == "ok":
            return self._send(200, MP3, "audio/mpeg")
        if mode == "401":
            return self._err(401, "invalid_api_key")
        if mode == "quota":
            return self._err(401, "quota_exceeded", legacy=True)
        if mode == "429":
            return self._err(429, "rate_limit_exceeded")
        if mode == "500":
            return self._err(500, "internal_error")
        if mode == "notaudio":
            return self._send(200, json.dumps({"note": SECRET}).encode())
        if mode == "redirect":
            return self._send(302, b"", extra={"Location": "/elsewhere"})
        if mode == "hang":
            time.sleep(3)
            try:
                self._send(200, MP3, "audio/mpeg")
            except OSError:
                pass

    do_GET = do_POST = handle_any


@pytest.fixture
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    srv.daemon_threads = True
    srv.calls, srv.modes = [], ["ok"]
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    t.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def ledger(p: Path, lines=None, cast=None, audio=None) -> None:
    sc = {"id": "s01", "name": "Arrival", "purpose": "Ana arrives", "order": 1, "track": "direct",
          "motion": {"mode": "none", "note": ""},
          "artifacts": {k: {"current": None, "versions": []} for k in fp.KINDS["scene"]},
          "shots": [], "jobs": [],
          "lines": lines if lines is not None else [
              {"id": "l01", "who": "Ana", "text": "Is anyone here?", "voice_id": None, "at_s": 2.5, "note": ""},
              {"id": "l02", "who": "narrator", "text": "Nobody had come to the hall in years.",
               "voice_id": "VOICEnar999", "at_s": None, "note": ""}],
          "lines_seq": 2}
    if audio is not None:
        sc["audio"] = audio
    data = {"schema": "film_production/v4", "project": "proj", "scenes": [sc], "costs": [], "gates": {}, "log": [],
            "bible": {"cast": cast if cast is not None else
                      {"Ana": {"voice_id": "VOICEana123", "voice_name": "Ava", "about": "red hair"}}},
            "artifacts": {"story": {"current": None, "versions": []}, "script": {"current": None, "versions": []}},
            "library": [], "learnings": [], "flags": [], "reports": []}
    p.mkdir(parents=True, exist_ok=True)
    (p / "production.json").write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def env(tmp_path, monkeypatch, server):
    p = tmp_path / "proj"
    ledger(p)
    key = tmp_path / "secret" / "key.txt"
    key.parent.mkdir()
    key.write_text(KEY + "\n", encoding="utf-8")
    stub = tmp_path / "tools" / "fp_stub.py"
    stub.parent.mkdir()
    stub.write_text(FP_STUB, encoding="utf-8")
    fmark = tmp_path / "fp.txt"
    monkeypatch.setenv("FILM_ELEVENLABS_URL", f"http://127.0.0.1:{server.server_address[1]}")
    monkeypatch.setenv("FILM_ELEVENLABS_KEY_FILE", str(key))
    monkeypatch.setenv("FILM_ELEVENLABS_VOICES", str(tmp_path / "voices.json"))
    monkeypatch.setenv("FILM_FP", str(stub))
    monkeypatch.setenv("STUB_FP_MARKER", str(fmark))
    for k in ("FILM_DESK_PANEL", "STUB_FP_EXIT"):
        monkeypatch.delenv(k, raising=False)
    lines = lambda f: f.read_text(encoding="utf-8").splitlines() if f.exists() else []  # noqa: E731
    return SimpleNamespace(p=p, key=key, srv=server, tmp=tmp_path, voices=tmp_path / "voices.json",
                           fp_calls=lambda: [x.split("\t") for x in lines(fmark)])


def run(*args, capsys):
    code = voice_run.main([str(a) for a in args])
    out = capsys.readouterr()
    return code, out.out + out.err


def expect_of(text: str) -> str:
    return re.search(r"^expect: ([0-9a-f]{12})$", text, re.M).group(1)


def written(e) -> list[Path]:
    d = e.p / "audio" / "voice"
    return sorted(d.glob("*.mp3")) if d.exists() else []


def logs(e) -> list[Path]:
    d = e.p / "takes" / "runs"
    return sorted(d.glob("voice_*.log")) if d.exists() else []


def no_leak(e, out: str) -> None:
    for text in [out, *(f.read_text(encoding="utf-8") for f in logs(e))]:
        assert KEY not in text
        assert SECRET not in text


# --------------------------------------------------------------------------- dry run
def test_dry_run_lists_lines_and_sends_nothing(env, capsys):
    code, out = run(env.p, "s01", capsys=capsys)
    assert code == 0
    assert "2 line(s) to speak, 0 skipped" in out
    assert "l01 Ana: voice Ava (VOICEana123), 15 characters at 2.5 s -> audio/voice/s01_l01_<stamp>.mp3" in out
    assert "l02 narrator: voice name not known (VOICEnar999), 37 characters" in out
    assert "total: 52 characters" in out
    assert "--go --expect " + expect_of(out) in out
    assert "dry run: nothing sent, nothing written" in out
    assert env.srv.calls == [] and written(env) == [] and logs(env) == []
    assert not QUALITY.search(out)


def test_hash_is_stable_and_moves_with_the_lines(env, capsys):
    h1 = expect_of(run(env.p, "s01", capsys=capsys)[1])
    assert h1 == expect_of(run(env.p, "s01", capsys=capsys)[1])
    assert h1 != expect_of(run(env.p, "s01", "--model", "eleven_flash_v2_5", capsys=capsys)[1])
    ledger(env.p, cast={"Ana": {"voice_id": "VOICEother1", "voice_name": "Other"}})
    assert h1 != expect_of(run(env.p, "s01", capsys=capsys)[1])


def test_problems_are_listed_and_block_go(env, capsys):
    ledger(env.p, lines=[{"id": "l01", "who": "Bo", "text": "Hi", "voice_id": None, "at_s": None, "note": ""},
                         {"id": "l02", "who": "narrator", "text": " ", "voice_id": None, "at_s": None, "note": ""}])
    code, out = run(env.p, "s01", capsys=capsys)
    assert code == 0
    assert "problem: l01: the speaker Bo is not in the cast" in out
    assert "problem: l01: Bo has no voice" in out
    assert "problem: l02: narrator has no voice" in out
    assert "problem: l02: the text is empty" in out
    assert "--go would be refused" in out
    code, out = run(env.p, "s01", "--go", "--expect", expect_of(out), capsys=capsys)
    assert code == 3 and "refused: problem: l01" in out
    assert env.srv.calls == []


def test_current_sound_is_skipped_unless_named(env, capsys):
    mf = {"line": "l01", "text_sha1": fp.text_sha1("Is anyone here?"), "voice_id": "VOICEana123", "model": "m"}
    ledger(env.p, audio=[{"id": "a01", "kind": "voice", "path": "audio/voice/x.mp3", "made_from": mf}])
    code, out = run(env.p, "s01", capsys=capsys)
    assert "1 line(s) to speak, 1 skipped" in out and "l01 Ana: skipped, current sound a01" in out
    code, out = run(env.p, "s01", "--line", "l01", capsys=capsys)
    assert "1 line(s) to speak, 0 skipped" in out and "l01 Ana: voice Ava" in out
    code, out = run(env.p, "s01", "--line", "l09", capsys=capsys)
    assert code == 1 and "has no line l09" in out


def test_characters_left_come_from_the_voices_file(env, capsys):
    env.voices.write_text(json.dumps({"fetched": "2026-12-20T10:00:00Z", "voices": [
        {"voice_id": "VOICEnar999", "name": "Old Narrator"}], "characters": {"left": 900, "limit": 1000}}))
    out = run(env.p, "s01", capsys=capsys)[1]
    assert "characters left: 900 of 1000 as of 2026-12-20T10:00:00Z" in out
    assert "voice Old Narrator (VOICEnar999)" in out


# --------------------------------------------------------------------------- refusals
def test_panel_refuses_go_before_anything(env, capsys, monkeypatch):
    monkeypatch.setenv("FILM_DESK_PANEL", "")
    code, out = run(env.tmp / "no_such_project", "s01", "--go", "--expect", "x", capsys=capsys)
    assert code == 3 and "a conversation on the desk" in out
    code, out = run("voices", "--go", capsys=capsys)
    assert code == 3
    assert env.srv.calls == []


def test_go_needs_the_dry_runs_hash(env, capsys):
    code, out = run(env.p, "s01", "--go", capsys=capsys)
    assert code == 3 and "--expect" in out
    code, out = run(env.p, "s01", "--go", "--expect", "000000000000", capsys=capsys)
    assert code == 3 and "changed since the dry run" in out
    assert env.srv.calls == [] and logs(env) == []


def test_missing_key_file_is_a_refusal_naming_it(env, capsys):
    missing = env.tmp / "nokey.txt"
    h = expect_of(run(env.p, "s01", "--key-file", missing, capsys=capsys)[1])
    code, out = run(env.p, "s01", "--key-file", missing, "--go", "--expect", h, capsys=capsys)
    assert code == 3 and fp.posix(missing) in out and "missing" in out
    assert env.srv.calls == []


@pytest.mark.parametrize("url,ok", [
    ("http://example.com", False), ("https://example.com", False), ("http://10.0.0.5:9000", False),
    ("https://api.elevenlabs.io.evil.com", False), ("https://evil.com/api.elevenlabs.io", False),
    ("http://api.elevenlabs.io", False), ("https://api.elevenlabs.io:8443", False),
    ("https://api.elevenlabs.io/v1", False), ("https://api.us.elevenlabs.io", False),
    ("https://127.0.0.2", False), ("ftp://127.0.0.1", False), ("https://user:pw@api.elevenlabs.io", False),
    ("https://api.elevenlabs.io?x=1", False),
    ("https://api.elevenlabs.io", True), ("https://API.elevenlabs.io/", True), ("https://api.elevenlabs.io:443", True),
    ("http://localhost:1", True), ("https://localhost:1", True), ("http://127.0.0.1:1", True),
    ("http://[::1]:1", True)])
def test_api_override_is_elevenlabs_or_loopback(env, capsys, url, ok):
    code, out = run(env.p, "s01", "--api", url, capsys=capsys)
    assert (code == 0) is ok
    if not ok:
        assert code == 3 and "refused" in out


def test_a_refused_address_never_touches_the_key_file(env, capsys, monkeypatch):
    seen = []
    real = Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: (seen.append(self), real(self, *a, **k))[1])
    monkeypatch.setattr(Path, "is_file", lambda self: (seen.append(self), True)[1])
    monkeypatch.setenv("FILM_ELEVENLABS_URL", "https://example.com")
    for args in ((env.p, "s01", "--go", "--expect", "x"), ("voices", "--go")):
        code, out = run(*args, capsys=capsys)
        assert code == 3 and "refused" in out
    assert env.key not in seen and env.srv.calls == []


@pytest.mark.parametrize("args", [("PROJ", "s01", "--g"), ("PROJ", "s01", "--exp", "x"), ("voices", "--g")])
def test_abbreviated_options_are_not_accepted(env, capsys, args):
    args = [str(env.p) if a == "PROJ" else a for a in args]
    with pytest.raises(SystemExit) as ex:
        voice_run.main(args)
    assert ex.value.code == 2
    assert env.srv.calls == [] and logs(env) == [] and not env.voices.exists()


def test_bad_model_id(env, capsys):
    code, out = run(env.p, "s01", "--model", "../x", capsys=capsys)
    assert code == 1


# --------------------------------------------------------------------------- --go
def test_go_speaks_each_line_and_registers_it(env, capsys):
    h = expect_of(run(env.p, "s01", capsys=capsys)[1])
    code, out = run(env.p, "s01", "--go", "--expect", h, capsys=capsys)
    assert code == 0, out
    calls = env.srv.calls
    assert [c["path"] for c in calls] == ["/v1/text-to-speech/VOICEana123", "/v1/text-to-speech/VOICEnar999"]
    assert all(c["method"] == "POST" and c["key"] == KEY for c in calls)
    assert calls[0]["query"] == {"output_format": ["mp3_44100_128"]}
    assert calls[0]["body"] == {"text": "Is anyone here?", "model_id": "eleven_multilingual_v2"}
    files = written(env)
    assert len(files) == 2 and all(f.read_bytes() == MP3 for f in files)
    assert re.fullmatch(r"s01_l01_\d{8}T\d{6}Z\.mp3", files[0].name)
    reg = env.fp_calls()
    assert reg[0][:4] == ["audio", str(env.p), "s01", "add"]
    assert reg[0][5:] == ["--kind", "voice", "--label", "Ana: Is anyone here?", "--line", "l01", "--voice-id",
                          "VOICEana123", "--model", "eleven_multilingual_v2", "--at", "2.5"]
    assert "--at" not in reg[1] and reg[1][reg[1].index("--voice-id") + 1] == "VOICEnar999"
    assert "done: 2 line(s), 52 characters" in out
    log = logs(env)[0].read_text(encoding="utf-8")
    assert "l01 HTTP 200" in log and "l02 fp exit 0" in log
    no_leak(env, out)


@pytest.mark.parametrize("mode,words,code_in_log", [
    ("401", "did not accept the key", "HTTP 401, code invalid_api_key"),
    ("quota", "no characters left", "HTTP 401, code quota_exceeded"),
    ("429", "limiting requests", "HTTP 429, code rate_limit_exceeded"),
    ("500", "server error (500)", "HTTP 500, code internal_error"),
    ("notaudio", "was not audio", "HTTP 200, code not_audio"),
    ("redirect", "redirect (302)", "HTTP 302, code none"),
])
def test_a_failed_request_stops_with_one_sentence(env, capsys, mode, words, code_in_log):
    env.srv.modes = [mode]
    h = expect_of(run(env.p, "s01", capsys=capsys)[1])
    code, out = run(env.p, "s01", "--go", "--expect", h, capsys=capsys)
    assert code == 4 and words in out and "0 of 2 line(s) made" in out
    assert len(env.srv.calls) == 1 and "/elsewhere" not in [c["path"] for c in env.srv.calls]
    assert written(env) == [] and env.fp_calls() == []
    assert code_in_log in logs(env)[0].read_text(encoding="utf-8")
    no_leak(env, out)


def test_a_hang_past_the_timeout_fails(env, capsys):
    env.srv.modes = ["hang"]
    h = expect_of(run(env.p, "s01", capsys=capsys)[1])
    code, out = run(env.p, "s01", "--go", "--expect", h, "--timeout", "1", capsys=capsys)
    assert code == 4 and "did not answer within 1 s" in out
    assert "code timeout" in logs(env)[0].read_text(encoding="utf-8")
    assert written(env) == []
    no_leak(env, out)


def test_lines_made_before_a_failure_stay(env, capsys):
    env.srv.modes = ["ok", "500"]
    h = expect_of(run(env.p, "s01", capsys=capsys)[1])
    code, out = run(env.p, "s01", "--go", "--expect", h, capsys=capsys)
    assert code == 4 and "1 of 2 line(s) made before it stay" in out
    assert len(written(env)) == 1 and len(env.fp_calls()) == 1


def everything(e) -> list[str]:
    d = e.p / "audio" / "voice"
    return sorted(f.name for f in d.iterdir()) if d.exists() else []


@pytest.mark.parametrize("mode", ["500", "notaudio"])
def test_a_failed_request_leaves_no_file(env, capsys, mode):
    env.srv.modes = [mode]
    h = expect_of(run(env.p, "s01", capsys=capsys)[1])
    code, out = run(env.p, "s01", "--go", "--expect", h, capsys=capsys)
    assert code == 4 and everything(env) == []


@pytest.mark.parametrize("where", ["fsync", "link"])
def test_a_write_failure_leaves_no_file(env, capsys, monkeypatch, where):
    def boom(*a, **k):
        raise OSError(28, "no space left")
    monkeypatch.setattr(voice_run.os, where, boom)
    h = expect_of(run(env.p, "s01", capsys=capsys)[1])
    code, out = run(env.p, "s01", "--go", "--expect", h, capsys=capsys)
    assert code == 4 and "could not be written" in out
    assert len(env.srv.calls) == 1 and everything(env) == [] and env.fp_calls() == []
    no_leak(env, out)


def test_a_spoken_line_never_goes_over_a_file(tmp_path):
    (tmp_path / "s01_l01_X.mp3").write_bytes(b"old")
    p = voice_run.files.new_named(tmp_path, "s01_l01_X", ".mp3", MP3)
    assert p.name == "s01_l01_X_1.mp3" and p.read_bytes() == MP3
    assert (tmp_path / "s01_l01_X.mp3").read_bytes() == b"old"
    assert sorted(f.name for f in tmp_path.iterdir()) == ["s01_l01_X.mp3", "s01_l01_X_1.mp3"]


def test_made_but_not_registered(env, capsys, monkeypatch):
    monkeypatch.setenv("STUB_FP_EXIT", "1")
    h = expect_of(run(env.p, "s01", capsys=capsys)[1])
    code, out = run(env.p, "s01", "--go", "--expect", h, capsys=capsys)
    assert code == 5 and "made but not registered" in out and "register it with" in out
    assert len(written(env)) == 1 and len(env.srv.calls) == 1
    no_leak(env, out)


def test_empty_key_file_is_refused_without_sending(env, capsys):
    env.key.write_text("  \n", encoding="utf-8")
    h = expect_of(run(env.p, "s01", capsys=capsys)[1])
    code, out = run(env.p, "s01", "--go", "--expect", h, capsys=capsys)
    assert code == 3 and "is empty" in out and env.srv.calls == []


def test_registers_through_the_real_fp(env, capsys):
    real = str(Path(fp.__file__).resolve())
    h = expect_of(run(env.p, "s01", capsys=capsys)[1])
    code, out = run(env.p, "s01", "--go", "--expect", h, "--fp", real, capsys=capsys)
    assert code == 0, out
    data = read_world(env.p)
    audio = cuts.named(data, data["scenes"][0])
    assert [a["made_from"]["line"] for a in audio] == ["l01", "l02"]
    assert audio[0]["made_from"]["voice_id"] == "VOICEana123"
    assert audio[0]["made_from"]["model"] == "eleven_multilingual_v2"
    assert audio[0]["at_s"] == 2.5 and audio[0]["label"] == "Ana: Is anyone here?"
    code, out = run(env.p, "s01", capsys=capsys)
    assert "0 line(s) to speak, 2 skipped" in out


# --------------------------------------------------------------------------- voices
def test_voices_dry_run_sends_nothing(env, capsys):
    code, out = run("voices", capsys=capsys)
    assert code == 0 and "dry run: nothing sent" in out
    assert env.srv.calls == [] and not env.voices.exists()


def test_voices_go_lists_pages_and_characters_left(env, capsys):
    code, out = run("voices", "--go", capsys=capsys)
    assert code == 0, out
    paths = [(c["method"], c["path"], c["query"].get("next_page_token")) for c in env.srv.calls]
    assert paths == [("GET", "/v2/voices", None), ("GET", "/v2/voices", ["t2"]), ("GET", "/v1/user/subscription", None)]
    assert all(c["key"] == KEY for c in env.srv.calls)
    obj = json.loads(env.voices.read_text(encoding="utf-8"))
    assert obj["voices"] == [{"voice_id": "VOICEaaa111", "name": "Ava"}, {"voice_id": "VOICEbbb222", "name": "Bram Deep"}]
    assert obj["characters"]["left"] == 98800 and obj["characters"]["reset"] == "2026-01-01T00:00:00Z"
    assert "characters left: 98800 of 100000" in out
    assert KEY not in out


def test_voices_failure_writes_nothing(env, capsys, monkeypatch):
    monkeypatch.setattr(voice_run, "voice_call", lambda *a, **k: (_ for _ in ()).throw(
        voice_run.Failed("ElevenLabs did not accept the key (401)", 401, "invalid_api_key")))
    code, out = run("voices", "--go", capsys=capsys)
    assert code == 4 and "did not accept the key" in out and not env.voices.exists()


@pytest.mark.parametrize("key", [f"{KEY}\nsecond", f"{KEY} x", f"{KEY}\x07x", f"{KEY}\u00e9"])
def test_a_key_that_cannot_be_one_is_refused_without_showing_it(env, capsys, key):
    h = expect_of(run(env.p, "s01", capsys=capsys)[1])
    env.key.write_text(key, encoding="utf-8")
    code, out = run(env.p, "s01", "--go", "--expect", h, capsys=capsys)
    assert code == 3 and "no key has" in out and env.srv.calls == []
    no_leak(env, out)
