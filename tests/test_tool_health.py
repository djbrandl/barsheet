"""Tests for scripts/film_production/desk/tool_health.py (the desk's Health page) and its read, GET /api/health/tools.

No provider is ever contacted: every connection that is not to this PC fails the test, and the live rows are read with a
stand-in for the one connection the page makes.
"""
from __future__ import annotations

import builtins
import importlib.util
import io
import json
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))
from test_film_desk import FAKE_CLAUDE, FAKE_RUNNER, Desk, server, touch  # noqa: E402
from test_find import NODE, page_code  # noqa: E402
from test_h3_run import Comfy  # noqa: E402

health = server.tool_health
ENV = ("FAL_KEY", "REPLICATE_API_TOKEN", "WAVESPEED_API_KEY", "COMFY_URL", "FILM_H3_STUDIO", "FILM_LONGTAKE",
       "FILM_REVIEW_TOOL", "FILM_ELEVENLABS_URL", "FILM_ELEVENLABS_KEY_FILE", "FILM_ELEVENLABS_VOICES", "FILM_FFMPEG",
       "FILM_FFPROBE")
LIVE_RUNNER = [sys.executable, str(server.LIVE_RUNNER)]


@pytest.fixture(autouse=True)
def nothing_leaves_this_pc(monkeypatch):
    """The code under test swallows a failed connection, so an outside one is recorded and fails the test at its end."""
    real, outside = socket.create_connection, []

    def only_here(address, *a, **k):
        if address[0] not in ("127.0.0.1", "localhost", "::1"):
            outside.append(address)
            raise OSError("no test may leave this PC")
        return real(address, *a, **k)

    monkeypatch.setattr(socket, "create_connection", only_here)
    for k in ENV:
        monkeypatch.delenv(k, raising=False)
    yield
    assert outside == [], "a test reached for an address outside this PC"


@pytest.fixture
def make(tmp_path):
    """make(**App options) -> the desk; closed after the test."""
    made = []

    def build(**kw):
        made.append(Desk(tmp_path, **kw))
        return made[-1]

    yield build
    for d in made:
        d.close()


@pytest.fixture
def comfy():
    c = Comfy()
    yield c
    c.close()


def answers(monkeypatch, yes=True) -> list:
    """Stands in for the page's one bare connection; returns the addresses asked for."""
    asked = []
    monkeypatch.setattr(health, "connects", lambda host, port=443: asked.append((host, port)) or yes)
    return asked


def table(d) -> dict:
    status, body, _ = d.get("/api/health/tools")
    assert status == 200
    assert [t["id"] for t in body["tools"]] == ["claude", "fal", "replicate", "wavespeed", "comfyui", "gemini",
                                                "elevenlabs", "ffmpeg", "blender"]
    return {t["id"]: t for t in body["tools"]}


def whys(row: dict) -> dict:
    return {b["work"]: b["why"] for b in row["blocked"]}


def paid_keys(monkeypatch, folder: Path, *there: str) -> None:
    """The paid routes with their key files in a throwaway folder, the named ones in place."""
    monkeypatch.setattr(health, "PAID", tuple({**r, "key": folder / f"{r['id']}_token.txt"} for r in health.PAID))
    for r in health.PAID:
        if r["id"] in there:
            touch(r["key"], "not a real key")


def test_the_paid_routes_are_the_runners_own():
    """Key names, key files and addresses are written out in tool_health.PAID: they must stay the runner's."""
    spec = importlib.util.spec_from_file_location("seedance_http_read", server.LIVE_RUNNER)
    http = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(http)
    assert tuple(r["route"] for r in health.PAID) == server.film_runs.ROUTES
    hosts = {"fal": http.sends.FAL_QUEUE, "replicate": http.sends.RP_API, "wavespeed": http.sends.WS_API}
    for r in health.PAID:
        route = http.ROUTES[r["route"]]
        assert (r["env"], r["key"]) == (route.key_env, route.key_file)
        assert r["key"].parent == server.LIVE_RUNNER.parent and r["key"].match("*token*.txt")  # git ignores it there
        assert hosts[r["id"]].split("/")[2] == r["host"]


def test_stand_ins_are_named_and_contact_no_provider(make, comfy, tmp_path, monkeypatch):
    asked = answers(monkeypatch)
    stub = touch(tmp_path / "stub.py", "")
    key = touch(tmp_path / "secret" / "voice.txt", "made up")
    comfy.running = [1]
    monkeypatch.setenv("FILM_FFMPEG", str(stub))
    monkeypatch.setenv("FILM_FFPROBE", str(stub))
    d = make(claude_cmd=[sys.executable, str(touch(tmp_path / "fake_claude.py", FAKE_CLAUDE))],
             runner_cmd=[sys.executable, str(FAKE_RUNNER)],
             run_options={"h3_studio": str(stub), "longtake": str(stub), "comfy": comfy.url, "reviewer_tool": str(stub),
                          "voice_api": "http://127.0.0.1:9", "voice_key_file": str(key)})
    T = table(d)
    for id in ("claude", "fal", "replicate", "wavespeed", "comfyui", "gemini", "elevenlabs"):
        assert (T[id]["wired"], T[id]["blocked"]) == ("test", []), id
        assert T[id]["key"] == {"state": "none", "label": "not checked", "note": "a stand-in"}, id
    assert T["fal"]["reach"]["state"] == "untried"
    assert T["gemini"]["reach"]["label"] == "installed on this PC"
    assert T["comfyui"]["reach"] == {"state": "yes", "label": "yes",
                                     "note": f"{comfy.url}, 1 running, 0 waiting"}
    assert asked == [("127.0.0.1", 9)] and comfy.other == []


def test_live_routes_say_which_key_is_missing_and_what_it_stops(make, comfy, tmp_path, monkeypatch):
    asked = answers(monkeypatch)
    paid_keys(monkeypatch, tmp_path / "keys", "fal")
    monkeypatch.setenv("WAVESPEED_API_KEY", "x")
    d = make(runner_cmd=LIVE_RUNNER, run_options={"comfy": comfy.url, "voice_key_file": str(tmp_path / "none.txt")})
    T = table(d)
    assert (T["fal"]["wired"], T["fal"]["key"]["state"], T["fal"]["blocked"]) == ("live", "yes", [])
    assert T["wavespeed"]["key"]["state"] == "yes"  # the variable counts, as it does for the runner
    assert T["replicate"]["key"]["state"] == "no"
    assert T["replicate"]["key"]["note"] == "replicate_token.txt, or the variable REPLICATE_API_TOKEN"
    assert whys(T["replicate"]) == {"a job that names the Replicate route": ["Its key is missing."]}
    assert (T["elevenlabs"]["wired"], T["elevenlabs"]["key"]["state"]) == ("none", "no")
    assert T["elevenlabs"]["key"]["note"] == "none.txt"
    assert whys(T["elevenlabs"]) == {"speaking a scene's lines": ["Its key is missing."]}
    assert sorted(asked) == [("api.elevenlabs.io", 443), ("api.replicate.com", 443), ("api.wavespeed.ai", 443),
                             ("queue.fal.run", 443)]
    assert str(tmp_path) not in str(T)  # no folder of this PC on the page
    # the page and the top bar name one state for each tool
    H = d.get("/api/health")[1]
    assert (T["fal"]["wired"], T["comfyui"]["wired"], T["gemini"]["wired"], T["elevenlabs"]["wired"]) == (
        H["runner"], H["local"], H["reviewer"], H["voice"])


def test_a_key_file_is_never_opened(make, comfy, tmp_path, monkeypatch):
    answers(monkeypatch)
    paid_keys(monkeypatch, tmp_path / "keys", "fal", "replicate", "wavespeed")
    voice = touch(tmp_path / "keys" / "voice_token.txt", "not a real key")
    d = make(runner_cmd=LIVE_RUNNER, run_options={"comfy": comfy.url, "voice_key_file": str(voice)})
    opened = []
    for mod in (builtins, io):  # Path.open and Path.read_text go through io.open
        real = mod.open
        monkeypatch.setattr(mod, "open", lambda f, *a, _real=real, **k: opened.append(str(f)) or _real(f, *a, **k))
    T = table(d)
    assert all(T[i]["key"]["state"] == "yes" for i in ("fal", "replicate", "wavespeed", "elevenlabs"))
    assert not [f for f in opened if "token" in f]


def test_what_does_not_answer_or_is_not_there_is_said(make, tmp_path, monkeypatch):
    answers(monkeypatch, yes=False)
    paid_keys(monkeypatch, tmp_path / "keys", "fal")
    with socket.socket() as s:  # a port nothing listens on
        s.bind(("127.0.0.1", 0))
        away = f"http://127.0.0.1:{s.getsockname()[1]}"
        d = make(run_options={"comfy": away, "h3_studio": str(tmp_path / "gone.py"), "reviewer_tool": "no-such-agy",
                              "voice_key_file": str(touch(tmp_path / "voice.txt", "made up"))})
        monkeypatch.setattr(health.shutil, "which", lambda *a, **k: None)
        T = table(d)
    assert T["comfyui"]["reach"]["state"] == "no"
    single = whys(T["comfyui"])["a single H3 render"]
    assert single[0].startswith("gone.py was not found")
    assert single[1] == f"ComfyUI does not answer at {away}. Start ComfyUI."
    assert whys(T["fal"]) == {"a paid Seedance take": ["The paid runner is not set up on this desk.",
                                                       "queue.fal.run does not answer."]}
    assert whys(T["elevenlabs"]) == {"speaking a scene's lines": ["api.elevenlabs.io does not answer."]}
    assert T["claude"]["wired"] == T["gemini"]["wired"] == T["ffmpeg"]["wired"] == "none"
    assert whys(T["ffmpeg"])["a pre-vis or a blockout"] == ["ffmpeg is not on this PC's PATH.",
                                                            "ffprobe is not on this PC's PATH."]


def test_a_connection_that_hangs_costs_only_its_own_answer(make, comfy, tmp_path, monkeypatch):
    """A name lookup has no limit of its own: the key and the wiring are still told, inside the page's wait."""
    hold = threading.Event()
    real, asked = socket.create_connection, []

    def hangs(address, *a, **k):
        if address[0] == "127.0.0.1":
            return real(address, *a, **k)
        asked.append(address[0])
        hold.wait(30)
        raise OSError("let go")

    monkeypatch.setattr(socket, "create_connection", hangs)
    monkeypatch.setattr(health, "CONNECT_S", 1)
    paid_keys(monkeypatch, tmp_path / "keys")
    d = make(runner_cmd=LIVE_RUNNER, run_options={"comfy": comfy.url, "voice_key_file": str(tmp_path / "none.txt")})
    t0 = time.monotonic()
    try:
        T = table(d)
    finally:
        hold.set()
    assert time.monotonic() - t0 < health.WAIT_S and len(asked) == 4
    assert T["fal"]["wired"] == "live" and T["fal"]["key"]["state"] == "no" and T["fal"]["reach"]["state"] == "no"
    assert whys(T["fal"]) == {"a paid Seedance take": ["Its key is missing.", "queue.fal.run does not answer."]}
    assert whys(T["elevenlabs"])["speaking a scene's lines"][0] == "Its key is missing."


def test_the_connection_limits_fit_inside_the_wait():
    assert max(health.CONNECT_S, health.COMFY_S) + 2 < health.WAIT_S


def test_a_corrected_comfy_home_is_seen_by_the_next_look(make, comfy, tmp_path, monkeypatch):
    answers(monkeypatch)
    monkeypatch.delenv("BARSHEET_COMFY_HOME", raising=False)
    h3 = health.importlib.import_module("h3_run")
    monkeypatch.setattr(h3.fp, "ROOT", tmp_path)
    config, home = tmp_path / h3.fp.LOCAL_CONFIG, tmp_path / "Comfy"
    config.write_text(json.dumps({"comfy_home": str(tmp_path / "wrong")}), encoding="utf-8")
    touch(home / h3.targets.H3_STUDIO, "")
    touch(home / "scripts/digital_double/common.py", "")
    d = make(run_options={"comfy": comfy.url})
    assert set(whys(table(d)["comfyui"])) == {"a single H3 render", "a chained H3 render", "a picture on this PC (Krea 2)"}
    config.write_text(json.dumps({"comfy_home": str(home)}), encoding="utf-8")
    now = whys(table(d)["comfyui"])  # only the long-take runner is missing: a single render is not stopped
    assert list(now) == ["a chained H3 render"] and now["a chained H3 render"][0].startswith("run_longtake.py was not")
    touch(home / h3.targets.LT_RUNNER, "")
    assert table(d)["comfyui"]["blocked"] == []


def test_something_else_on_comfyuis_port_does_not_answer_for_it(make, tmp_path, monkeypatch):
    answers(monkeypatch)
    with socket.create_server(("127.0.0.1", 0)) as srv:
        def babble():
            while True:
                try:
                    conn, _ = srv.accept()
                except OSError:
                    return
                with conn:
                    conn.recv(4096)
                    conn.sendall(b"220 not a web server\r\n")

        threading.Thread(target=babble, daemon=True).start()
        url = f"http://127.0.0.1:{srv.getsockname()[1]}"
        T = table(make(run_options={"comfy": url, "h3_studio": str(tmp_path / "gone.py")}))
    why = whys(T["comfyui"])["a single H3 render"]
    assert T["comfyui"]["reach"]["state"] == "no" and T["comfyui"]["wired"] == "live"
    assert why[0].startswith("gone.py was not found") and why[1].startswith("ComfyUI does not answer")


def test_claude_code_as_a_batch_file_says_so(make, comfy, tmp_path, monkeypatch):
    answers(monkeypatch)
    d = make(claude_cmd=[str(touch(tmp_path / "bin" / "claude.cmd", ""))], run_options={"comfy": comfy.url})
    row = table(d)["claude"]
    assert row["reach"] == {"state": "no", "label": "installed, but not usable", "note": "claude.cmd"}
    why = whys(row)["any message to Claude"][0]
    assert "batch file" in why and "not found" not in why and str(tmp_path) not in why


def test_ffmpeg_is_judged_by_what_each_use_calls(make, comfy, tmp_path, monkeypatch):
    """A review takes the programs FILM_* names; the paid runner and the blockout scripts take the PATH's."""
    answers(monkeypatch)
    stub = str(touch(tmp_path / "stub.py", ""))
    for n in ("FILM_FFMPEG", "FILM_FFPROBE"):
        monkeypatch.setenv(n, stub)
    real = health.shutil.which
    monkeypatch.setattr(health.shutil, "which", lambda n, *a, **k: None if n == "ffprobe" else
                        "ffmpeg" if n == "ffmpeg" else real(n, *a, **k))
    d = make(runner_cmd=LIVE_RUNNER, run_options={"comfy": comfy.url})
    row = table(d)["ffmpeg"]
    gone = ["ffprobe is not on this PC's PATH."]
    assert row["wired"] == "none" and whys(row) == {"a paid take": gone, "a pre-vis or a blockout": gone}
    monkeypatch.setattr(health.shutil, "which", lambda n, *a, **k: n)
    monkeypatch.setenv("FILM_FFMPEG", str(tmp_path / "gone.exe"))
    monkeypatch.setattr(health, "found", lambda p: Path(p).is_file())
    row = table(d)["ffmpeg"]
    assert row["wired"] == "live" and list(whys(row)) == ["a review of a file too large to send as it is"]


def test_a_voice_address_the_run_would_refuse_is_never_tried(make, comfy, tmp_path, monkeypatch):
    asked = answers(monkeypatch)
    d = make(run_options={"comfy": comfy.url, "voice_api": "https://elsewhere.example",
                          "voice_key_file": str(touch(tmp_path / "voice.txt", "made up"))})
    T = table(d)
    assert T["elevenlabs"]["reach"]["state"] == "no" and "refuses it" in str(T["elevenlabs"]["blocked"])
    assert "elsewhere.example" not in [host for host, _ in asked]


def test_a_check_that_fails_or_hangs_is_one_row_not_an_error(make, comfy, monkeypatch, caplog):
    answers(monkeypatch)
    hold = threading.Event()

    def broken(app):
        raise RuntimeError(r"C:\secret\place")

    monkeypatch.setattr(health, "gemini", broken)
    monkeypatch.setattr(health, "blender", lambda app: hold.wait(20))
    monkeypatch.setattr(health, "WAIT_S", 4)
    d = make(run_options={"comfy": comfy.url})
    try:
        T = table(d)
    finally:
        hold.set()
    for id in ("gemini", "blender"):
        assert T[id]["wired"] is None and T[id]["reach"]["note"] == "the check did not finish"
    assert T["comfyui"]["reach"]["state"] == "yes"
    assert "secret" not in str(T) and "the health check of gemini failed" in caplog.text


def test_connects_is_one_bare_connection():
    with socket.create_server(("127.0.0.1", 0)) as srv:
        assert health.connects("127.0.0.1", srv.getsockname()[1]) is True
        conn, _ = srv.accept()
        with conn:
            conn.settimeout(5)
            assert conn.recv(16) == b""  # closed again, and nothing was sent
        port = srv.getsockname()[1]
    assert health.connects("127.0.0.1", port) is False


def test_the_health_read_refuses_another_site(make):
    d = make()
    assert d.get("/api/health/tools", headers={"Host": "evil.example"})[0] == 403
    assert d.get("/api/health/tools", headers={"Sec-Fetch-Site": "cross-site"})[0] == 403


def test_the_plan_meter_names_the_last_refusal_and_what_went_through_since(tmp_path):
    assert health.plan_meter(tmp_path) == {"refusals": [], "through": 0}  # no world, no review yet
    runs, item = tmp_path / "alpha/takes/runs", "item: take:j/3: take 3 of job j (scene s01)\n"
    quota = item + "failed: the plan's quota is used up for now; try again later; log x.log\n"
    touch(runs / "review_20261220T090000_aaaa.log", quota)
    touch(tmp_path / "beta/takes/runs/review_20261221T090000_bbbb.log", quota.replace("j/3: take 3", "k/1: take 1"))
    touch(runs / "review_20261221T100000_cccc.log", item + "report: reviews/a.md\nreport R001 registered on take:j/3\n")
    touch(runs / "review_20261221T110000_dddd.log", item + "failed: the agy tool gave no report (exit 1)\n")
    touch(runs / "review_20261221T120000_eeee.log", item + "handed to Gemini's tool: 1 file, 0.1 MB\n")  # one that goes
    touch(runs / "review_notes.log", quota)
    touch(tmp_path / "alpha_2/takes/runs/review_20261221T100000_cccc.log", (runs / "review_20261221T100000_cccc.log").read_bytes())
    last = {"kind": "quota", "at": "2026-12-21T09:00:00Z", "world": "beta", "item": "take 1 of job j (scene s01)", "words": "", "since": 1}
    assert health.plan_meter(tmp_path) == {"through": 1, "refusals": [last]}
    turned = item + 'failed: Gemini turned the review away for now ("too many requests"); try again in a few minutes; log x.log\n'
    touch(runs / "review_20261221T130000_ffff.log", turned)
    got = health.plan_meter(tmp_path)["refusals"]  # a limit of the moment is told as one, beside the used-up plan
    assert [(r["kind"], r["words"], r["since"]) for r in got] == [("turned", "too many requests", 0), ("quota", "", 1)]
    touch(runs / "review_20261221T140000_abcd.log", item + "report: reviews/b.md\nreport R002 registered on take:j/3\n")
    assert [r["kind"] for r in health.plan_meter(tmp_path)["refusals"]] == ["quota"]  # one went through since: over
    touch(runs / "review_20261221T150000_abce.log", item + "failed: the agy tool has no sign-in on this PC; the owner runs agy login once\n")
    assert [r["kind"] for r in health.plan_meter(tmp_path)["refusals"]] == ["signin", "quota"]


def test_the_reviewers_row_says_when_paid_credits_hold_it(make, tmp_path, monkeypatch):
    answers(monkeypatch)
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    f = touch(tmp_path / "home/.gemini/config/config.json", '{"userSettings": {"useAiCredits": true}}')
    stub = touch(tmp_path / "stub.py", "")
    d = make(run_options={"reviewer_tool": str(stub)})
    [why] = whys(table(d)["gemini"])["a review with Gemini"]
    assert "config/config.json" in why and str(tmp_path) not in why
    touch(f, '{"userSettings": {"useAiCredits": false}}')
    assert whys(table(d)["gemini"]) == {} and table(d)["gemini"]["plan"] == {"refusals": [], "through": 0}


def test_the_reviewers_row_names_a_program_the_desk_was_not_checked_with(make, tmp_path, monkeypatch):
    answers(monkeypatch)
    exe = touch(tmp_path / "agy.exe", b"another version")  # read, never started: it is no program
    d = make(run_options={"reviewer_tool": str(exe)})
    row = table(d)["gemini"]
    assert "a version this desk was not checked with" in row["build"] and whys(row) == {}  # said; nothing is refused
    monkeypatch.setitem(health.gemini_tool.CHECKED, health.gemini_tool.build(exe)[0], "9.9")
    assert table(d)["gemini"]["build"] is None


@NODE
def test_the_page_says_what_is_known_of_the_plan(tmp_path):
    code = "const { planWords } = await import('./js/views/health.js'); out(DATA.map(planWords));"
    r = {"kind": "quota", "at": "2026-12-21T09:00:00Z", "world": "beta", "item": "take 1 of job k", "words": "", "since": 1}
    none, one, moment, no = page_code(tmp_path, code, [{"refusals": [], "through": 2}, {"refusals": [r], "through": 5},
                                      {"refusals": [{**r, "kind": "turned", "words": "too many requests", "since": 0}], "through": 5}, None])
    assert "What is left of the plan is not looked up here." in none and "It has not said so far that the plan is used up; 2 reviews have gone through." in none and no == ""
    assert "it said the plan was used up (take 1 of job k, in beta). Since then 1 review has gone through." in one
    assert 'turned a review away for the moment, which says nothing of the plan (take 1 of job k, in beta): "too many requests". Since then no review' in moment
    assert moment.endswith("It has not said so far that the plan is used up.")
