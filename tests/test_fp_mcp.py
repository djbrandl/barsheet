"""Tests for scripts/film_production/desk/fp_mcp.py (the desk turn's tool server).

Every test works on a temp projects folder built with the desk tests' builder; the real projects and the real platform
inbox are never touched, and nothing here runs a render, an upload or a spend.
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "tests"))

from world_file import read_world  # noqa: E402
from film_production import fp  # noqa: E402
from test_film_desk import build_alpha, touch  # noqa: E402

_spec = importlib.util.spec_from_file_location("film_desk_fp_mcp", REPO / "scripts/film_production/desk/fp_mcp.py")
mcp = importlib.util.module_from_spec(_spec)
sys.modules["film_desk_fp_mcp"] = mcp
_spec.loader.exec_module(mcp)

BEATS = """SCENE 1 — One (beats v1) | clip 8 s | Waltz @ 180 BPM (bar = 1.0 s)
Location: hall

## Structure
D1. Setup: a door.

## Beats
1. A door opens. [D1]
"""


@pytest.fixture
def world(tmp_path):
    projects = tmp_path / "projects"
    projects.mkdir()
    alpha = build_alpha(projects)
    assert fp.main(["init", str(projects / "other"), "--title", "Other"]) in (0, None)
    touch(projects / "other" / "story.md", "x")
    inbox = tmp_path / "platform" / "learnings.jsonl"
    inbox.parent.mkdir()
    cfg = mcp.Config(projects, "alpha", inbox)
    platform = mcp.Config(projects, None, inbox)
    return cfg, platform, alpha, projects, inbox


def call(cfg, tool, args, words=None):
    return mcp.call(cfg, tool, {"args": args, **({} if words is None else {"text": words})})


def refused(cfg, tool, args) -> str:
    text, err = call(cfg, tool, args)
    assert err, (args, text)
    return text


# --------------------------------------------------------------------------- the director's acts
@pytest.mark.parametrize("args", [
    ["review", "alpha", "s01", "stills", "v1", "keep"],
    ["review", "alpha", "s01", "stills", "v1", "unkeep"],
    ["review", "alpha", "s01", "stills", "v1", "use", "--note", "no"],
    ["take", "alpha", "j_a", "1", "approve"],
    ["take", "alpha", "j_a", "1", "reject"],
    ["take", "alpha", "j_a", "add", "jobs/j_a/take_1.mp4", "--verdict", "approved"],
    ["adopt", "alpha", "s01", "stills", "stills/s01/v001", "--verdict", "approved"],
    ["job", "alpha", "s01", "grade", "j_a", "final"],
    ["project", "alpha", "set", "--bin-days", "1"],
    ["job", "alpha", "s01", "grade", "j_a", "draft"],
    ["job", "alpha", "s01", "grade", "j_old", "final"],
    ["job", "alpha", "s01", "add", "j_new", "--grade", "final"],
    ["job", "alpha", "s01", "add", "j_new", "--grade=final"],
    ["learn", "alpha", "set", "L001", "--state", "kept"],
    ["flag", "alpha", "set", "F001", "--state", "addressed"],
    ["flag", "alpha", "set", "F001", "--state=ignored"],
    ["gate", "alpha", "previs", "pass"],
    ["film", "alpha", "set", "f01", "--budget", "50"],
    ["film", "alpha", "set", "f01", "--review-arrivals", "on"], ["film", "alpha", "set", "f01", "--review-arrivals=off"],
    ["film", "alpha", "add", "--title", "More", "--budget="],
    ["project", "alpha", "set", "--model", "idea=gemini"],
    ["project", "alpha", "set", "--title", "T", "--model=idea="],
    ["gate", "alpha", "previs", "fail", "--evidence", "x"],
    ["gate", "alpha", "previs", "pending"],
    ["gate", "alpha", "finish", "pass", "--film", "f01", "--evidence", "notes.md"],
    ["note", "alpha", "s01", "--text", "hi", "--by", "director"],
    ["learn", "alpha", "add", "--text", "hi", "--by=director"],
    ["cast", "alpha", "state", "Bronson", "locked"],
    ["location", "alpha", "state", "Hall", "locked", "--evidence", "x"],
    ["ref", "alpha", "state", "r001", "locked"],
    ["lock", "alpha", "state", "K001", "locked"],
    ["revert", "alpha", "3"],
    ["project", "alpha", "set", "--campaign-file", "notes.md"],
    ["project", "alpha", "set", "--campaign-file="],
    ["session", "alpha", "settle", "n001", "--accept", "c01"],
    ["session", "alpha", "write", "n001", "--seen", "x"],
    ["session", "alpha", "strike", "n001", "--seen", "x"],
    ["session", "alpha", "remove", "n001"],
])
def test_the_directors_acts_are_refused_before_anything_runs(world, monkeypatch, args):
    cfg, platform, alpha, *_ = world
    before = (alpha / "production.json").read_bytes()
    monkeypatch.setattr(mcp.subprocess, "run", lambda *a, **k: pytest.fail("nothing may run"))
    for c in (cfg, platform):
        text = refused(c, "fp", args)
        assert text.startswith("That is the director's to do on the desk: ") and text.count(".") == 1, text
    assert (alpha / "production.json").read_bytes() == before


def test_a_turn_writes_as_claude_only(world, monkeypatch):
    cfg, *_ = world
    monkeypatch.setattr(mcp.subprocess, "run", lambda *a, **k: pytest.fail("nothing may run"))
    assert "never as gemini" in refused(cfg, "fp", ["report", "alpha", "add", "--by", "gemini", "--item", "x"])
    assert "never as platform" in refused(cfg, "fp", ["flag", "alpha", "add", "--by=platform", "--text", "t",
                                                      "--item", "scene:s01"])


# --------------------------------------------------------------------------- projects, commands, paths
def test_only_the_turns_own_project_and_the_platform_any(world, monkeypatch):
    cfg, platform, *_ = world
    assert "belongs to project alpha" in refused(cfg, "fp", ["status", "other"])
    assert "not a path" in refused(cfg, "fp", ["status", "../projects/alpha"])
    assert "not a path" in refused(platform, "fp", ["status", str(world[2])])
    assert "right after the command" in refused(cfg, "fp", ["status", "--json", "alpha"])
    assert "no project nope" in refused(platform, "fp", ["status", "nope"])
    assert "project list" in refused(cfg, "fp", ["init", "alpha", "--title", "x"])
    text, err = call(platform, "fp", ["status", "other"])
    assert not err and "Other" in text


def test_the_allowlist_is_fps_own_parser(world):
    cfg, *_ = world
    import argparse
    sub = next(a for a in fp.build_parser()._actions if isinstance(a, argparse._SubParsersAction))
    assert mcp.fp_commands() == tuple(sub.choices) and "status" in mcp.fp_commands()
    for bad in ("run", "h3_run", "exec", "--go", "python"):
        assert refused(cfg, "fp", [bad, "alpha"])
    for ask in (["shot", "alpha", "s01", "set", "s01_sh010", "--help"], ["fp", "shot", "-h"]):  # what a command takes
        said, failed = mcp.call(cfg, "fp", {"args": ask})
        assert not failed and "--length" in said and "move along" in said
    said, failed = mcp.call(cfg, "fp", {"args": ["--help"]})
    assert not failed and "status" in said and "shot" in said
    assert "--length" in refused(cfg, "fp", ["shot", "alpha", "s01", "set", "s01_sh010", "--dur", "2"])  # a wrong option names the right ones
    assert mcp.fp_argv(cfg, ["art", "alpha", "scene:s01", "beats", "show", "v1"])[0][2] == "s01"  # a scope named as brief names it
    said = refused(cfg, "fp", ["status", "alpha", "--nope"]).splitlines()           # fp's own usage refusal
    assert said[0] == "Some of what was given is not understood here." and "--nope" in said[1]  # sentence, then hint


@pytest.mark.parametrize("args", [
    ["art", "alpha", "s01", "stills", "add", "C:/Windows/win.ini"],
    ["art", "alpha", "s01", "stills", "add", "../../etc"],
    ["plan", "alpha", "s01", "add", str(REPO / "AGENTS.md")],
    ["ref", "alpha", "add", str(REPO / "scripts" / "film_production" / "fp.py")],
    ["ref", "alpha", "add", "../other/story.md"],
    ["ref", "alpha", "add", "refs/../../other/story.md"],
    ["take", "alpha", "j_a", "add", str(Path.home() / "x.mp4")],
    ["cast", "alpha", "set", "Bronson", "--sheet=\\\\host\\share\\a.png"],
    ["note", "alpha", "s01", "--text", "x", "--t", "1", "--by", "claude", "../../secret"],
])
def test_a_path_outside_the_project_is_refused(world, monkeypatch, args):
    cfg, *_ = world
    monkeypatch.setattr(mcp.subprocess, "run", lambda *a, **k: pytest.fail("nothing may run"))
    assert refused(cfg, "fp", args)


def test_another_projects_file_is_outside_and_the_platform_stays_in_the_projects_folder(world, monkeypatch):
    cfg, platform, alpha, projects, _ = world
    monkeypatch.setattr(mcp.subprocess, "run", lambda *a, **k: pytest.fail("nothing may run"))
    other = str(projects / "other" / "story.md")
    assert "outside the project" in refused(cfg, "fp", ["art", "alpha", "project", "story", "add", other])
    assert "outside the projects folder" in refused(platform, "fp", ["art", "other", "project", "story", "add",
                                                                     str(REPO / "AGENTS.md")])
    assert "outside" in refused(cfg, "beats_check", [str(REPO / "AGENTS.md")])


def test_bad_args_are_refused(world):
    cfg, *_ = world
    for args in ([], "status alpha", [1, 2], ["status", "alpha\x07"], ["x" * 30000]):
        assert refused(cfg, "fp", args)
    assert "no tool" in refused(cfg, "run", ["status", "alpha"])


# --------------------------------------------------------------------------- learnings and beats_check
def test_learnings_never_rules_and_keeps_to_the_desks_inbox(world, monkeypatch):
    cfg, platform, _, _, inbox = world
    assert refused(platform, "learnings", ["rule", "P0001", "accept", "--words", "yes"]).startswith(
        "That is the director's to do on the desk")
    assert "--file" in refused(platform, "learnings", ["--file", "x.jsonl", "list"])
    assert "--file" in refused(platform, "learnings", ["list", "--file=x.jsonl"])
    assert "add, list" in refused(cfg, "learnings", ["propose", "P0001", "--outcome", "rule", "--text", "t"])
    assert "belongs to project alpha" in refused(cfg, "learnings", ["add", "--text", "t", "--project", "other"])
    assert refused(cfg, "learnings", ["add", "--text", "t", "--by", "director"])
    text, err = call(cfg, "learnings", ["add", "--text", "doors open inward", "--by", "claude"])
    assert not err and "P0001 open" in text
    rec = json.loads(inbox.read_text(encoding="utf-8").splitlines()[-1])
    assert rec["project"] == "alpha" and rec["by"] == "claude"                       # the turn's project, filled in
    text, err = call(platform, "learnings", ["propose", "P0001", "--outcome", "rule", "--text", "add a rule"])
    assert not err and "proposed" in text


def test_beats_check_runs_on_a_project_file(world):
    cfg, _, alpha, *_ = world
    touch(alpha / "scenes" / "s01" / "beats_v001.md", BEATS)
    text, err = call(cfg, "beats_check", [str(alpha / "scenes/s01/beats_v001.md"), "--beats-only"])
    assert not err and ("PASS" in text or "FAIL" in text)
    assert "one file" in refused(cfg, "beats_check", ["--beats-only"])
    assert "takes a file" in refused(cfg, "beats_check", [str(alpha / "beats.md"), "--go"])
    assert "no file" in refused(cfg, "beats_check", [str(alpha / "nope.md")])


# --------------------------------------------------------------------------- running
def test_the_happy_path_runs_fp_on_the_project_folder(world):
    cfg, _, alpha, *_ = world
    text, err = call(cfg, "fp", ["status", "alpha"])
    assert not err and "Alpha Film" in text and str(alpha) not in text
    words = 'a note & echo pwned | x > y "q" %PATH%'
    text, err = call(cfg, "fp", ["note", "alpha", "s01", "--text", words])
    assert not err, text
    notes = read_world(alpha)["scenes"][0]["notes"]
    assert notes[-1]["text"] == words and notes[-1]["by"] == "claude"                # one argument; Claude's note
    text, err = call(cfg, "fp", ["flag", "alpha", "add", "--item", "scene:s01", "--text", "t", "--cause", "c"])
    assert not err, text
    text, err = call(cfg, "fp", ["review", "alpha", "s01", "stills", "v1", "approve"])
    assert err


def test_a_turn_may_set_its_own_projects_fields_and_no_others(world):
    cfg, *_ = world
    text, err = call(cfg, "fp", ["project", "alpha", "set", "--title", "Alpha & Co", "--bpm", "90"])
    assert not err and "Alpha & Co" in text, text
    led = read_world(cfg.base)
    assert led["title"] == "Alpha & Co" and led["format"]["bpm"] == 90
    text = refused(cfg, "fp", ["project", "alpha", "set", "--aspect", "wide"])
    assert text.splitlines()[0] == "error: The aspect 'wide' is not width:height, such as 16:9."
    refused(cfg, "fp", ["project", "other", "set", "--title", "X"])
    said = refused(cfg, "fp", ["shot", "alpha", "s01", "add", "sh099"]).splitlines()  # a turn gets the hint too
    assert said[0].startswith("error: ") and "time range" in said[0] and "--range" in said[1]


def test_a_project_relative_path_means_the_project(world):
    cfg, platform, alpha, *_ = world
    text, err = call(cfg, "fp", ["ref", "alpha", "add", "refs/stray.png", "--tags", "probe"])
    assert not err, text
    lib = fp.library_of(read_world(alpha))
    assert any(e.get("path") == "refs/stray.png" for e in lib)
    touch(alpha / "scenes" / "s01" / "beats_v001.md", BEATS)
    text, err = call(cfg, "beats_check", ["scenes/s01/beats_v001.md", "--beats-only"])
    assert not err and ("PASS" in text or "FAIL" in text)
    touch(alpha / "refs" / "hall two.png", "two")
    text, err = call(platform, "fp", ["ref", "alpha", "add", "alpha/refs/hall two.png"])     # the platform: from projects/
    assert not err, text


def test_argv_is_a_list_with_no_shell_and_the_panel_mark(world, monkeypatch):
    cfg, _, alpha, _, inbox = world
    seen = {}

    def fake(argv, **kw):
        seen.update(argv=argv, **kw)
        return subprocess.CompletedProcess(argv, 0, b"ok\n", b"")

    monkeypatch.setattr(mcp.subprocess, "run", fake)
    text, err = call(cfg, "fp", ["status", "alpha", "--json"])
    assert (text, err) == ("ok", False)
    assert isinstance(seen["argv"], list) and seen["shell"] is False
    assert seen["argv"][1:] == [str(mcp.FP_DIR / "fp.py"), "status", str(alpha.resolve()), "--json"]
    assert seen["env"]["FILM_DESK_PANEL"] == "claude" and seen["env"]["FILM_PLATFORM_LEARNINGS"] == str(inbox.resolve())
    assert seen["cwd"] == str(alpha.resolve()) and seen["timeout"] == mcp.TIMEOUT_S and seen["stdin"] == subprocess.DEVNULL


def test_a_crash_or_odd_exit_is_generic_and_a_refusal_is_the_tools_own(world, monkeypatch):
    cfg, *_ = world
    answers = iter([
        subprocess.CompletedProcess([], 1, b"", b'Traceback (most recent call last):\n  File "x", line 1\nBoom: C:/secret'),
        subprocess.CompletedProcess([], 5, b"", b"something odd at C:/secret"),
        subprocess.CompletedProcess([], 1, b"", b"error: no such scene s09"),
    ])
    monkeypatch.setattr(mcp.subprocess, "run", lambda *a, **k: next(answers))
    assert call(cfg, "fp", ["status", "alpha"]) == (mcp.GENERIC, True)
    assert call(cfg, "fp", ["status", "alpha"]) == (mcp.GENERIC, True)
    assert call(cfg, "fp", ["status", "alpha"]) == ("error: no such scene s09", True)

    def boom(*a, **k):
        raise subprocess.TimeoutExpired("fp", 1)

    monkeypatch.setattr(mcp.subprocess, "run", boom)
    text, err = call(cfg, "fp", ["status", "alpha"])
    assert err and "stopped" in text


def test_the_output_is_capped(world, monkeypatch):
    cfg, *_ = world
    monkeypatch.setattr(mcp.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess([], 0, b"x" * (mcp.MAX_OUT * 2), b""))
    text, err = call(cfg, "fp", ["status", "alpha"])
    assert not err and len(text) < mcp.MAX_OUT + 100 and text.endswith("characters)")


# --------------------------------------------------------------------------- the protocol
def test_the_protocol_answers_initialize_list_call_ping_and_unknown(world):
    cfg, *_ = world
    lines = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "fp", "arguments": {"args": ["take", "alpha", "j_a", "1", "approve"]}}},
        {"jsonrpc": "2.0", "id": 4, "method": "ping"},
        {"jsonrpc": "2.0", "id": 5, "method": "resources/list"},
    ]
    rfile = io.BytesIO(b"".join(json.dumps(x).encode() + b"\n" for x in lines) + b"not json\n")
    wfile = io.BytesIO()
    mcp.serve(cfg, rfile, wfile)
    out = [json.loads(x) for x in wfile.getvalue().splitlines()]
    assert [o["id"] for o in out] == [1, 2, 3, 4, 5, None]                            # no answer to a notification
    assert out[0]["result"]["protocolVersion"] == "2025-06-18" and "tools" in out[0]["result"]["capabilities"]
    assert [t["name"] for t in out[1]["result"]["tools"]] == ["fp", "learnings", "beats_check"]
    assert out[2]["result"]["isError"] is True and "director's" in out[2]["result"]["content"][0]["text"]
    assert out[3]["result"] == {} and out[4]["error"]["code"] == -32601 and out[5]["error"]["code"] == -32700
    unknown = mcp.answer(cfg, {"jsonrpc": "2.0", "id": 9, "method": "initialize", "params": {"protocolVersion": "1999"}})
    assert unknown["result"]["protocolVersion"] == mcp.PROTOCOLS[0]


# --------------------------------------------------------------------------- the reshape's commands
def test_a_thing_the_director_locked_is_not_changed_by_a_turn_at_either_layer(world, monkeypatch):
    cfg, _, alpha, *_ = world
    assert fp.main(["cast", str(alpha), "state", "Bronson", "locked"]) in (0, None)   # the director, outside a turn
    assert fp.main(["lock", str(alpha), "add", "--kind", "lens", "--text", "35mm"]) in (0, None)
    assert fp.main(["lock", str(alpha), "state", "K001", "locked"]) in (0, None)
    before = (alpha / "production.json").read_bytes()
    with monkeypatch.context() as m:                                                 # fp_mcp's own check
        m.setattr(mcp.subprocess, "run", lambda *a, **k: pytest.fail("nothing may run"))
        for args in (["cast", "alpha", "state", "Bronson", "tested"], ["lock", "alpha", "state", "K001", "draft"]):
            text = refused(cfg, "fp", args)
            assert text == "That is the director's to do on the desk: unlocking what the director locked.", text
    monkeypatch.setattr(mcp, "leaving_locked", lambda a, pdir: None)                 # fp's panel refusal (exit 3)
    for args, name in ((["cast", "alpha", "state", "Bronson", "tested"], "cast Bronson"),
                       (["lock", "alpha", "state", "K001", "draft"], "lock K001")):
        text, err = call(cfg, "fp", args)
        assert err and text.startswith("error: ") and f"unlocking {name}" in text, text
    monkeypatch.setattr(mcp, "director_act", lambda a: None)
    text, err = call(cfg, "fp", ["cast", "alpha", "state", "Zed", "locked"])
    assert err and "locking cast Zed" in text, text
    assert (alpha / "production.json").read_bytes() == before
    r = subprocess.run([sys.executable, str(REPO / "scripts/film_production/fp.py"), "cast", str(alpha), "state",
                        "Bronson", "draft"], capture_output=True, text=True,
                       env={**os.environ, "FILM_DESK_PANEL": "1"})
    assert r.returncode == 3 and "director's to do on the desk" in r.stderr


def test_a_turn_hands_in_what_it_drafts_from_session_notes_and_settles_nothing(world, monkeypatch, tmp_path):
    cfg, _, alpha, *_ = world
    camp = touch(tmp_path / "outside/campaign.md", "# Campaign\n")
    assert fp.main(["project", str(alpha), "set", "--campaign-file", str(camp)]) in (0, None)
    assert "outside the project" in refused(cfg, "fp", ["session", "alpha", "add", "--title", "T", "--file", str(camp)])
    touch(alpha / "pasted.txt", "They crossed the marsh.")
    found = "## Film: Salt\nStrength: strong\nWhy: It gives back what it took.\nAbout: The marsh.\n"
    for args, words in ((["add", "--title", "Night one", "--file", "pasted.txt"], None), (["candidates", "n001", "-"], found),
                        (["campaign", "n001"], None)):
        text, err = call(cfg, "fp", ["session", "alpha", *args], words)
        assert not err and str(camp) not in text and camp.as_posix() not in text, text
    touch(alpha / "sessions/n001/campaign_001.md", "# Campaign\n\nThe marsh.\n")
    text, err = call(cfg, "fp", ["session", "alpha", "propose", "n001"])
    assert not err, text
    text, err = call(cfg, "fp", ["session", "alpha", "list", "--json"])
    (s,) = json.loads(text)
    before = (alpha / "production.json").read_bytes()
    monkeypatch.setattr(mcp, "director_act", lambda a: None)                         # fp's panel refusal (exit 3)
    for args in (["settle", "n001", "--accept", "c01"], ["write", "n001", "--seen", s["campaign"]["mark"]],
                 ["strike", "n001", "--seen", s["campaign"]["mark"]], ["remove", "n001"]):
        text, err = call(cfg, "fp", ["session", "alpha", *args])
        assert err and "director's to do on the desk" in text, text
    text, err = call(cfg, "fp", ["project", "alpha", "set", "--campaign-file="])
    assert err and "setting the campaign file" in text
    assert (alpha / "production.json").read_bytes() == before and camp.read_text() == "# Campaign\n"


def test_a_turn_saves_and_opens_no_archive(world, monkeypatch):
    cfg, _, alpha, projects, _ = world
    touch(alpha / "a.zip", "x")
    monkeypatch.setattr(mcp.subprocess, "run", lambda *a, **k: pytest.fail("nothing may run"))
    assert "director's to do on the desk: saving an archive" in refused(cfg, "fp", ["archive", "alpha"])
    assert refused(cfg, "fp", ["open-archive", "alpha", "a.zip"])
    assert not (projects.parent / "backups").exists()


def test_a_turn_does_not_change_a_finals_grade(world, monkeypatch):
    cfg, _, alpha, *_ = world
    led = read_world(alpha)
    jb = led["scenes"][0]["jobs"][0]
    jb["grade"] = "final"
    (alpha / "production.json").write_text(json.dumps(led, indent=2), encoding="utf-8")
    touch(alpha / "jobs/j_a/prompt.txt", "A door opens. The turn rewrote this.\n")     # the turn's own file edit
    before = (alpha / "production.json").read_bytes()
    with monkeypatch.context() as m:                                                 # fp_mcp's own check
        m.setattr(mcp.subprocess, "run", lambda *a, **k: pytest.fail("nothing may run"))
        text = refused(cfg, "fp", ["job", "alpha", "s01", "grade", "j_a", "draft"])
        assert text == "That is the director's to do on the desk: making final take j_a a draft.", text
    assert (alpha / "production.json").read_bytes() == before
    text, err = call(cfg, "fp", ["job", "alpha", "s01", "add", "j_a", "--grade", "draft"])  # add cannot change it
    assert err, text
    jb = read_world(alpha)["scenes"][0]["jobs"][0]
    assert jb["grade"] == "final"
    monkeypatch.setattr(mcp, "director_act", lambda a: None)                         # fp's panel refusal (exit 3)
    text, err = call(cfg, "fp", ["job", "alpha", "s01", "grade", "j_a", "draft"])
    assert err and "director's to do on the desk" in text, text                      # waits on fp.py (model-fix)
    jb = read_world(alpha)["scenes"][0]["jobs"][0]
    assert jb["grade"] == "final"


def test_a_turn_runs_the_reshapes_commands(world):
    cfg, platform, alpha, *_ = world
    a, b = (f"r{len(fp.library_of(fp.Ledger(str(alpha)).load().data)) + i:03d}" for i in (1, 2))  # after the pictures in use
    for args in (["film", "alpha", "add", "--title", "The Second Film"],
                 ["film", "alpha", "list", "--json"],
                 ["lock", "alpha", "add", "--kind", "voice", "--owner", "Bronson", "--text", "low gravel, slow"],
                 ["lock", "alpha", "state", "K001", "tested", "--evidence", "j_a/1"],
                 ["cast", "alpha", "state", "Zed", "tested", "--evidence", "take j_a/1"],
                 ["location", "alpha", "state", "Hall", "tested", "--evidence", "j_a/1"],
                 ["ref", "alpha", "want", "--kind", "image", "--about", "the hall at dusk", "--route", "nano-banana-3",
                  "--prompt", "a long hall at dusk"],
                 ["ref", "alpha", "fill", a, "refs/stray.png", "--surface", "Google's app", "--uses", "2"],
                 ["ref", "alpha", "state", a, "tested", "--evidence", "j_a/1"],
                 ["ref", "alpha", "want", "--kind", "image", "--about", "the hall", "--route", "krea2"],
                 ["ref", "alpha", "set", b, "--fields", json.dumps({"camera": "Eye level, wide shot: a hall.", "light": "a lamp"})],
                 ["ref", "alpha", "check", b],
                 ["ready", "alpha"]):
        text, err = call(cfg, "fp", args)
        assert not err, (args, text)
    led = read_world(alpha)
    assert [f["title"] for f in led["films"]][-1] == "The Second Film"
    assert fp.state_of(led["bible"]["cast"]["Zed"]) == "tested" and fp.state_of(led["locks"][0]) == "tested"
    *_, r1, r2 = fp.library_of(led)
    assert r2["prompt"] == "Eye level, wide shot: a hall. a lamp."
    assert (r1["path"], r1.get("route"), fp.state_of(r1)) == ("refs/stray.png", "nano-banana-3", "tested")
    said = refused(cfg, "fp", ["take", "alpha", "j_a", "2", "reject", "--symptom", "identity"])  # a verdict
    assert said.startswith("That is the director's to do on the desk: recording a version's verdict.")
    for c in (cfg, platform):
        text, err = call(c, "fp", ["symptoms"])
        assert not err and "identity" in text, text
    assert "outside" in refused(cfg, "fp", ["ref", "alpha", "fill", "r001", "C:/Windows/win.ini"])
    for what, name in (("cast", "Bronson"), ("location", "Hall")):
        assert "outside" in refused(cfg, "fp", [what, "alpha", "fill", name, "C:/Windows/win.ini"])
    assert "outside" in refused(cfg, "fp", ["ref", "alpha", "want", "--kind", "text", "--about", "x",
                                            "--prompt-file", "C:/Windows/win.ini"])


def test_a_turn_reads_and_sets_background_even_when_it_looks_like_a_path(world):
    cfg, _platform, alpha, *_ = world
    words = "/ the old road\n\nand ../ what lies behind it"
    for args in (["project", "alpha", "set", "--background", words], ["film", "alpha", "set", "f01", f"--background={words}"]):
        text, err = call(cfg, "fp", args)
        assert not err and "what lies behind" not in text, text
    for args in (["background", "alpha"], ["background", "alpha", "--film", "f01"]):  # one text a call
        text, err = call(cfg, "fp", args)
        assert not err and text.count("what lies behind it") == 1, text
    # a file named like a key is not read into the ledger through an fp option, inside the project or not
    (alpha / "my_token.txt").write_text("sk-not-for-a-turn", encoding="utf-8")
    for args in (["film", "alpha", "set", "f01", "--background-file", "my_token.txt"],
                 ["project", "alpha", "set", "--background-file", "my_token.txt"],
                 ["lock", "alpha", "add", "--kind", "other", "--title", "x", "--file", "my_token.txt"],
                 ["cast", "alpha", "set", "Bronson", "--sheet", "my_token.txt"],
                 ["location", "alpha", "set", "Hall", "--plate", "my_token.txt"],
                 ["prop", "alpha", "add", "Cup", "--picture", "my_token.txt"],
                 ["prop", "alpha", "add", "Cup", "--picture=my_token.txt"],
                 ["prop", "alpha", "fill", "Cup", "my_token.txt"],
                 ["guise", "alpha", "set", "cast:Bronson/g01", "--picture", "my_token.txt"]):
        assert "key or a secret" in refused(cfg, "fp", args), args
    assert fp.name_refused(fp.Ledger(str(alpha)).load(), alpha / "my_token.txt", alpha / "my_token.txt")  # and no Read opens it
    # no picture, video, sound, Blender file or document is one by its name (a document is looked into: fp.holds_a_key)
    for name in ("color_key.png", "hall_key.png", "chroma key.blend", "color_key.json", "The Secret.md", "secret_door.png", "token_spin.mp4", "api_key.wav"):
        mcp.check_path(cfg, f"refs/{name}")
    for name in ("secrets_prod.json", "falkey.txt", "key.json", "elevenlabs.key", ".env.local"):
        with pytest.raises(mcp.Refused, match="key or a secret"):
            mcp.check_path(cfg, f"refs/{name}")
    (alpha / "The Secret.md").write_text("r8_" + "aB3d" * 9, encoding="utf-8")  # made up
    with pytest.raises(mcp.Refused, match="holds what reads as a key"):
        mcp.check_path(cfg, "The Secret.md")
    text, _ = call(cfg, "fp", ["background", "alpha", "--film", "f01"])
    assert "sk-not-for-a-turn" not in text
    # the longest background still comes back whole, as text and as JSON with every character escaped
    worst = '"' * fp.BACKGROUND_MAX
    assert not call(cfg, "fp", ["film", "alpha", "set", "f01", "--background", worst])[1]
    text, err = call(cfg, "fp", ["background", "alpha", "--film", "f01", "--json"])
    assert not err and json.loads(text)["background"] == worst
    assert "outside" in refused(cfg, "fp", ["project", "alpha", "set", "--background-file", "C:/Windows/win.ini"])


def test_a_redraft_turn_reads_and_registers_one_new_version_of_each_of_its_texts_and_nothing_else(world, monkeypatch):
    _, _, alpha, projects, inbox = world
    song = touch(alpha / "story/song_v001.md", "one\n")
    assert fp.main(["art", str(alpha), "project", "song", "add", str(song)]) in (0, None)
    touch(alpha / "scenes/s01/plan_v9.md", "plan\n")
    made = []
    monkeypatch.setattr(mcp, "serve", lambda cfg, *_: made.append(cfg))
    base = ["--projects", str(projects), "--project", "alpha", "--inbox", str(inbox)]
    assert mcp.main(base) == mcp.main([*base, "--new-versions", "project song", "s01 plan"]) == 0
    assert mcp.main([*base, "--new-versions"]) == 0
    plain, redraft, none = made
    assert (plain.new_versions, none.new_versions, redraft.new_versions) == (None, [], [("project", "song"), ("s01", "plan")])
    before = (alpha / "production.json").read_bytes()
    for args in (["art", "alpha", "s01", "blockout", "retire", "v1", "--note", "old"],                  # an approved one
                 ["art", "alpha", "project", "song", "amend", "v1", "-"],
                 ["art", "alpha", "project", "song", "add", "story/song_v001.md"],                      # a file, not its words
                 ["art", "alpha", "s01", "beats", "add", "-"], ["plan", "alpha", "s01", "add", "scenes/s01/plan_v9.md"],
                 ["package", "alpha", "j_a", "--write"], ["board", "alpha"],
                 ["cast", "alpha", "set", "Bronson", "--about", "tall"], ["note", "alpha", "s01", "--text", "x"],
                 ["flag", "alpha", "add", "--item", "job:j_a", "--text", "x"], ["learn", "alpha", "add", "--text", "x"],
                 ["scene", "alpha", "add", "s09", "--name", "Nine", "--purpose", "x"],
                 ["adopt", "alpha", "s01", "stills", "stills/s01/v001"]):
        said, err = say(redraft, args, "x\n") if args[-1] == "-" else (refused(redraft, "fp", args), True)
        assert err and "one new version of each of its texts, nothing else: art alpha project song add -; " in said, (args, said)
    assert "only reads the ledger" in say(none, ["art", "alpha", "project", "song", "add", "-"], "x\n")[0]
    assert (alpha / "production.json").read_bytes() == before and song.read_text(encoding="utf-8") == "one\n"
    for args in (["status", "alpha"], ["cast", "alpha", "list"], ["background", "alpha"], ["affected", "alpha"]):
        text, err = call(redraft, "fp", args)
        assert not err, (args, text)
    assert say(redraft, ["art", "alpha", "project", "song", "add", "-"], " \n")[1]  # what fp refuses does not count
    for args in (["art", "alpha", "project", "song", "add", "-"], ["plan", "alpha", "s01", "add", "-"]):
        text, err = say(redraft, args, "two\n")
        assert not err, (args, text)
    registered = (alpha / "production.json").read_bytes()
    for args in (["plan", "alpha", "s01", "add", "-"], ["art", "alpha", "s01", "plan", "add", "-"]):
        assert "is registered already" in say(redraft, args, "plan, corrected\n")[0]
    for cfg in (redraft, none):
        assert "files no learning" in refused(cfg, "learnings", ["add", "--text", "sneaked", "--by", "claude"])
        assert not call(cfg, "learnings", ["list"])[1]
    assert (alpha / "production.json").read_bytes() == registered
    assert not inbox.exists() or "sneaked" not in inbox.read_text(encoding="utf-8")
    touch(alpha / "newer.md", "three\n")
    base = call(plain, "fp", ["art", "alpha", "project", "song", "show", "v2"])[0].split()[1]
    text, err = call(plain, "fp", ["art", "alpha", "project", "song", "amend", "v2", "newer.md", "--base", base])
    assert not err, text


def test_a_turn_amends_a_text_version_and_never_removes_one(world, monkeypatch, tmp_path):
    cfg, _, alpha, *_ = world
    touch(alpha / "story/song_v001.md", "one\n")
    assert fp.main(["art", str(alpha), "project", "song", "add", str(alpha / "story/song_v001.md")]) in (0, None)
    touch(alpha / "new.md", "two\n")
    out = touch(tmp_path / "out.md", "x\n")
    assert "outside" in refused(cfg, "fp", ["art", "alpha", "project", "song", "amend", "v1", str(out)])
    assert refused(cfg, "fp", ["art", "alpha", "project", "song", "remove", "v1"]).startswith(
        "That is the director's to do on the desk: ")
    assert refused(cfg, "fp", ["art", "alpha", "project", "song", "remove", "all"]).startswith(
        "That is the director's to do on the desk: ")
    assert "names the words it read" in refused(cfg, "fp", ["art", "alpha", "project", "song", "amend", "v1", "new.md"])
    shown, err = call(cfg, "fp", ["art", "alpha", "project", "song", "show", "v1"])
    assert not err and shown.startswith("base ") and shown.endswith("one"), shown
    text, err = say(cfg, ["art", "alpha", "project", "song", "amend", "v1", "-", "--base", shown.split()[1]], "two\r\nlines\n")
    assert not err, text
    assert (alpha / "story/song_v001.md").read_bytes() == b"two\nlines\n"
    # a file it names is read and left, whoever wrote it: the director's draft, and what the project runs on
    base = call(cfg, "fp", ["art", "alpha", "project", "song", "show", "v1"])[0].split()[1]
    text, err = call(cfg, "fp", ["art", "alpha", "project", "song", "amend", "v1", "new.md", "--base", base])
    assert not err and (alpha / "new.md").read_text(encoding="utf-8") == "two\n", text
    base = call(cfg, "fp", ["art", "alpha", "project", "song", "show", "v1"])[0].split()[1]
    call(cfg, "fp", ["art", "alpha", "project", "song", "amend", "v1", "production.json", "--base", base])
    assert (alpha / "production.json").is_file()


def say(cfg, args, words):
    return mcp.call(cfg, "fp", {"args": args, "text": words})


def test_a_turn_gives_the_words_of_every_text_version_with_the_call(world):
    cfg, _, alpha, *_ = world
    for scope, kind, rel in (("film:f01", "story", "story/f01/story_v001.md"), ("film:f01", "script", "story/f01/script_v001.md"),
                             ("project", "song", "story/song_v001.md"), ("s01", "beats", "scenes/s01/beats_v002.md"),
                             ("s01", "plan", "scenes/s01/plan_v002.md"), ("j_a", "prompt", "jobs/j_a/prompt_v2.txt")):
        text, err = say(cfg, ["art", "alpha", scope, kind, "add", "-", "--note", "from the talk"], "Once \u2014 \u201cagain\u201d.\n")
        assert not err and rel in text, text
        assert (alpha / rel).read_text(encoding="utf-8") == "Once \u2014 \u201cagain\u201d.\n"
    before = (alpha / "production.json").read_bytes()
    add = ["art", "alpha", "film:f01", "script", "add"]
    touch(alpha / "notes/mine.md", "x\n")
    assert "with the call itself" in refused(cfg, "fp", [*add, "notes/mine.md"])  # a turn could write over that file later
    assert "with the call itself" in refused(cfg, "fp", ["adopt", "alpha", "film:f01", "script", "notes/mine.md"])
    assert "with the call itself" in refused(cfg, "fp", ["plan", "alpha", "s01", "add", "./notes/mine.md"])
    assert "give the words as `text`" in refused(cfg, "fp", [*add, "-"])
    for args, words, why in ((["status", "alpha"], "x", "`text` goes with"), ([*add, "-"], "a\x00b", "control character"),
                             ([*add, "-"], "  \n", "empty"), ([*add, "-"], 7, "words themselves"),
                             (["art", "alpha", "s01", "refs", "add", "-"], "x", "Only the words of a text")):
        text, err = say(cfg, args, words)
        assert err and why in text, text
    assert (alpha / "production.json").read_bytes() == before
    by_name = {t["name"]: t["inputSchema"]["properties"] for t in mcp.tools_list()}
    assert "text" in by_name["fp"] and "text" in by_name["beats_check"] and "text" not in by_name["learnings"]


def test_the_track_of_a_plan_is_read_from_the_words_and_they_are_checked_before_they_are_given(world):
    cfg, _, alpha, *_ = world
    plan = "# Hall\n\nTrack: direct\n"
    text, err = say(cfg, ["plan", "alpha", "s01", "add", "-"], plan)
    assert not err and "track direct" in text, text
    check = lambda args, **k: mcp.call(cfg, "beats_check", {"args": args, **k})  # noqa: E731
    before = sorted(p for p in alpha.rglob("*"))
    text, err = check(["-", "--beats-only"], text="# Hall\n\nno beats\n")
    assert not err and "FAIL" in text and sorted(p for p in alpha.rglob("*")) == before, text
    assert "give the words as `text`" in check(["-"])[0]
    touch(alpha / "a.md", "# Hall\n")
    assert "in place of the file" in check(["a.md"], text="x")[0]


def test_the_next_step_told_to_a_turn_names_no_file_for_a_text(world, capsys):
    cfg, _, alpha, projects, _ = world
    assert fp.main(["init", str(projects / "bare"), "--title", "Bare", "--length", "20"]) in (0, None)
    plain = mcp.Config(projects, None, None)
    capsys.readouterr()
    fp.main(["next", str(projects / "bare")])
    assert "story add <story.md>" in capsys.readouterr().out  # at the command line it is a file
    text, err = call(plain, "fp", ["next", "bare"])
    assert not err and "story add -" in text and ".md>" not in text, text
    assert fp.main(["job", str(alpha), "s01", "add", "j_new", "--duration", "5", "--target", "h3"]) in (0, None)
    text, _ = call(cfg, "fp", ["package", "alpha", "j_new"])
    assert "prompt add -" in text and "prompt.txt" not in text, text


def test_a_text_that_quotes_a_crash_is_shown_and_a_crash_is_not(world, monkeypatch):
    cfg, _, alpha, *_ = world
    quote = "The screen reads:\nTraceback (most recent call last)\n"
    assert not say(cfg, ["art", "alpha", "project", "song", "add", "-"], quote)[1]
    text, err = call(cfg, "fp", ["art", "alpha", "project", "song", "show", "v1"])
    assert not err and "Traceback (most recent call last)" in text
    monkeypatch.setattr(mcp, "FP_DIR", touch(alpha / "broken/fp.py", "print('Traceback (most recent call last)')\n1 / 0\n").parent)
    text, err = call(cfg, "fp", ["status", "alpha"])
    assert err and text == mcp.GENERIC


def test_a_long_text_is_shown_in_parts_and_its_base_only_after_the_last(world):
    cfg, _, alpha, *_ = world
    words = "".join(f"{i}. The door opens on the hall and nobody is there, again.\n" + "\n" * (i % 3) for i in range(900))
    f = touch(alpha / "story/song_v001.md", words)
    assert fp.main(["art", str(alpha), "project", "song", "add", str(f)]) in (0, None)
    show, got, rest = ["art", "alpha", "project", "song", "show", "v1"], "", []
    first = None
    while True:
        text, err = call(cfg, "fp", [*show, *rest])
        assert not err and "output cut" not in text, text[-200:]
        head, body = text.split("\n\n", 1)
        if head.startswith("base "):
            break
        assert fp.file_sha1(f) not in text
        body, _, foot = body.rpartition("\n(part ")
        got += body
        rest = ["--rest", foot.split("--rest ")[1].rstrip(")")]
        first = first or rest
    assert (got + body).rstrip() == words.rstrip() and head.split()[1] == fp.file_sha1(f) and len(words) > mcp.MAX_OUT
    f.write_text(words.replace("nobody", "Mara"), encoding="utf-8")  # the director edits between two parts
    assert "read it again from the start" in refused(cfg, "fp", [*show, *first])


@pytest.mark.parametrize("scope", [["project", "story", "--film", "f01"], ["project", "story", "--film=f01"],
                                   ["film:f01", "story"]])
def test_a_turn_neither_removes_a_version_nor_writes_over_a_kept_one_however_the_film_is_named(world, scope):
    cfg, _, alpha, *_ = world
    f = touch(alpha / "story/story_v001.md", "one\n")
    assert fp.main(["art", str(alpha), "film:f01", "story", "add", str(f)]) in (0, None)
    touch(alpha / "new.md", "two\n")
    where, kind, *film = scope
    for which in ("v1", "older", "all"):
        assert refused(cfg, "fp", ["art", "alpha", where, kind, "remove", which, *film]).startswith(
            "That is the director's to do on the desk: ")
    assert fp.main(["review", str(alpha), "film:f01", "story", "v1", "keep"]) in (0, None)
    text = refused(cfg, "fp", ["art", "alpha", where, kind, "amend", "v1", "new.md", *film])
    assert "the director's to do on the desk" in text and "writing over a version they kept" in text
    assert f.read_text(encoding="utf-8") == "one\n"


def test_a_draft_adds_a_place_in_words(world):
    cfg, _, alpha, *_ = world
    text, err = call(cfg, "fp", ["location", "alpha", "add", "Yard", "--about", "a walled yard, wet stone"])
    assert not err, text
    assert "guises" not in read_world(alpha)["bible"]["locations"]["Yard"]
