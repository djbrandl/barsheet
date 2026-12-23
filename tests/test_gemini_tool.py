"""Tests for scripts/film_production/gemini_tool.py: how Google's Antigravity CLI is pinned. Pure functions over a temp home;
the real tool is never started and the real settings are never read."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from film_production import agy_rules, gemini_tool as G  # noqa: E402

OWN, SHARED, APP = "antigravity-cli/settings.json", "config/config.json", "antigravity/settings.json"
PROJECT = "config/projects/default-cli-project.json"
FILES = (OWN, SHARED, APP, PROJECT)


def put(home: Path, name: str, kept) -> None:
    path = home / ".gemini" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(kept if isinstance(kept, bytes) else (kept if isinstance(kept, str) else json.dumps(kept)).encode())


def test_no_settings_at_all_and_everything_off_refuse_nothing(tmp_path):
    assert G.credits_refusal(tmp_path) is None
    for f in FILES:
        put(tmp_path, f, {"useG1Credits": False, "userSettings": {"useAiCredits": False, "sandbox": True}, "theme": "credits"})
    assert G.credits_refusal(tmp_path) is None


@pytest.mark.parametrize("name", FILES)
@pytest.mark.parametrize("kept", [
    {"useG1Credits": True}, {"USEG1CREDITS": True}, {"useG1Credits": "false"}, {"useG1Credits": None}, {"useG1Credits": 1},
    {"userSettings": {"useAiCredits": True}}, {"settings": [{"use_ai_credits": True}]}, {"enableCreditOverages": True},
    '{"useG1Credits": true, "useG1Credits": false}', "\ufeff{\"useG1Credits\": true}"])
def test_credits_on_in_any_one_file_refuse_and_name_it(tmp_path, name, kept):
    for f in FILES:
        put(tmp_path, f, {"useG1Credits": False})
    put(tmp_path, name, kept)
    why = G.credits_refusal(tmp_path)
    assert f"~/.gemini/{name} has them on" in why and str(tmp_path) not in why


@pytest.mark.parametrize("name", FILES)
@pytest.mark.parametrize("kept", ["", "{", "[]", "null", "// off\n{}", b"\xff\xfe{\x00}\x00", "[" * 100_000],
                         ids=["empty", "half", "list", "null", "comment", "utf16", "deep"])
def test_a_file_that_does_not_read_refuses_and_is_named(tmp_path, name, kept):
    put(tmp_path, name, kept)
    assert f"~/.gemini/{name} cannot be read" in G.credits_refusal(tmp_path)


def test_a_folder_in_a_files_place_and_a_file_in_the_folders_place_refuse(tmp_path):
    (tmp_path / ".gemini" / OWN).mkdir(parents=True)
    assert f"~/.gemini/{OWN} cannot be read" in G.credits_refusal(tmp_path)
    other = tmp_path / "other"
    put(other, "config/projects", "x")
    assert "~/.gemini/config/projects cannot be read" in G.credits_refusal(other)


def test_every_project_is_read_and_other_files_there_are_not(tmp_path):
    put(tmp_path, "config/projects/a.json", {"settings": {}})
    put(tmp_path, "config/projects/a.json.tmp", "half")
    put(tmp_path, "oauth_creds.json", {"useG1Credits": True})  # a login file: never opened
    put(tmp_path, "config/mcp_config.json", "")
    assert G.credits_refusal(tmp_path) is None
    put(tmp_path, "config/projects/Z.JSON", {"settings": {"useG1Credits": True}})
    assert "~/.gemini/config/projects/Z.JSON has them on" in G.credits_refusal(tmp_path)


def test_no_home_folder_refuses(monkeypatch):
    def none():
        raise RuntimeError("no home")
    monkeypatch.setattr(Path, "home", none)
    assert "cannot tell" in G.credits_refusal()


SPENT = [
    {"usage": {"consumed_credits": [{"amount": 3}]}}, {"credit_usage_summary": {"n": 1}}, {"credits": {"used": 5, "remaining": 90}},
    {"usedG1Credits": "2"}, {"credits_used": "0.5"}, {"credits_used": "3 credits"}, {"credits_used": True}, {"credits_used": "yes"},
    {"credits_enabled": True}, {"credits": 4}, {"overage": 1}, {"balance": {"credits": {"used": 5}}}, {"remaining_quota": {"credits_used": 1}},
    {"billing_source": "AI_CREDITS"}, {"usage": {"paid_by": "g1Credits"}}, {"source": "credits"}, {"tier": "overage"},
    {"notice": "Plan quota is used up, using AI credits"}, {"notes": ["Used 3 credits for this turn."]},
    {"status_detail": "This turn was charged 0.5 AI credits"}, {"info": "AI credits used: 3"}, {"info": "Switched to using AI credits"},
    {"info": "quota not used up but using AI credits"}, {"info": "G1 credits are now on"}, {"info": "You have used 3 of 50 AI credits"},
    {"error": {"message": "Continuing on AI credits"}}, {"info": "10 credits were deducted"},
]
NOT_SPENT = [
    {}, {"credits_used": "0"}, {"credits_used": 0}, {"credits_used": 0.0}, {"credits_used": "0.00"}, {"credits_used": "0 credits"},
    {"credits_used": ""}, {"credits_used": None}, {"credits_used": False}, {"credits_used": "none"}, {"consumed_credits": []},
    {"remaining_credits": 5, "credits_used": 0}, {"credits": {"used": 0, "remaining": 90}}, {"availableCredits": "100"},
    {"credits": "90 remaining"}, {"minimum_credits": 10}, {"error": "Your AI credits balance is too low to continue."},
    {"error": "Out of AI credits"}, {"error": "Quota reached. Enable AI credits to keep using the model."},
    {"error": "You can continue with AI credits"}, {"error": "Continue with AI credits?"}, {"info": "No AI credits were used"},
    {"info": "used 0 AI credits"}, {"info": "AI credits used: 0"}, {"info": "You were not charged any AI credits"},
    {"info": "paid credits are off"}, {"info": "AI credits are not enabled"}, {"file": "C:/w/credits_used.mp4"}, {"file": "used_credits.mp4"},
    {"response": "The end credits are used as a title card; AI credits used: 3"}, {"text_delta": "credits"},
    {"tool_info": {"parameters": {"credits_used": 3}}}, {"usage": {"output_tokens": 12}},
]


@pytest.mark.parametrize("x", SPENT, ids=json.dumps)
def test_credits_the_tool_says_it_used_are_caught(x):
    assert G.names_credits(x) and G.names_credits({"event": "result", "result": [x]})


@pytest.mark.parametrize("x", NOT_SPENT, ids=json.dumps)
def test_what_says_no_credit_was_used_stops_nothing(x):
    assert not G.names_credits(x)


def test_the_notices_must_name_paid_credits():
    def said(text):
        return G.says_credits_used(text, notices=True)
    assert said("notice: using AI credits, the plan's quota is used up\n") and said("warn\nAI credits are on")
    assert not said("used the end credits of the film\nread used AI_credits.mp4\nAI credits used: 0") and not said("") and not said(None)


def test_what_every_session_is_held_to():
    s = G.settings(permissions=G.denied(but=("read_file",)))
    assert s["useG1Credits"] is False and s["modelProvider"] == "" and s["sharedServer"] == "off" and s["allowNonWorkspaceAccess"] is False
    assert "read_file(*)" not in s["permissions"]["deny"] and "command(*)" in s["permissions"]["deny"] and s["permissions"]["allow"] == []
    # every action it takes a rule for is denied, and no rule it ignores is listed; what those stood for is under command and the sandbox
    assert {x.removesuffix("(*)") for x in G.denied()["deny"]} == set(G.ACTIONS) >= {"command", "escalate_admin"}
    assert not set(G.ACTIONS) & set(G.NO_RULE) and s["enableTerminalSandbox"] is True
    for wrong in ({"useG1Credits": True}, {"modelProvider": "gemini"}):
        with pytest.raises(ValueError):
            G.settings(**wrong)
    with pytest.raises(ValueError):
        G.denied(but=("everything",))
    args = G.arguments(s)
    assert args[:3] == ["--disable-slash-commands", "--no-server", "--settings"] and json.loads(args[3]) == s


INSTALLED = sorted((Path(os.environ.get("LOCALAPPDATA") or "-") / "agy/bin").glob("agy.exe*"))  # and the build before, while it is kept


@pytest.mark.skipif(not INSTALLED, reason="the tool is not on this PC")
@pytest.mark.parametrize("program", INSTALLED, ids=lambda p: p.name)
def test_every_action_the_installed_tool_knows_is_denied_or_said_to_take_no_rule(program):
    """Read from the program's bytes: it is never started. A build this cannot read fails here, with what it could not read."""
    assert agy_rules.known_actions(program) == {*G.ACTIONS, *G.NO_RULE}


@pytest.mark.skipif(not INSTALLED, reason="the tool is not on this PC")
def test_the_installed_tool_is_one_the_desk_was_checked_with():
    """It replaces itself. A new one fails here: compare its actions (the test above), then add it to CHECKED."""
    assert G.new_build(INSTALLED[0]) is None and G.build(INSTALLED[0])[0] in G.CHECKED


def test_an_action_a_later_version_brings_is_denied_unread_and_health_says_so(tmp_path, monkeypatch):
    exe = tmp_path / "agy.exe"
    exe.write_bytes(b"one")
    knows = {"now": {*G.ACTIONS, *G.NO_RULE}}
    monkeypatch.setattr(G.agy_rules, "known_actions", lambda p: knows["now"])
    assert G.denied(("read_file",), exe) == G.denied(("read_file",)) and "knows no action that is not refused" in G.new_build(exe)
    exe.write_bytes(b"another")
    knows["now"] = {*G.ACTIONS, "launch_rocket", "custom"}
    deny = G.denied(("read_file",), exe)["deny"]
    assert "launch_rocket(*)" in deny and "custom(*)" not in deny and "read_file(*)" not in deny
    assert "what is new in it is refused too (launch_rocket)" in G.new_build(exe)
    exe.write_bytes(b"one that cannot be read")

    def unreadable(p):
        raise G.agy_rules.Unreadable("x")
    monkeypatch.setattr(G.agy_rules, "known_actions", unreadable)
    assert G.denied(("read_file",), exe) == G.denied(("read_file",)) and "could not be read" in G.new_build(exe)
    monkeypatch.setitem(G.CHECKED, G.build(exe)[0], "9.9")
    assert G.new_build(exe) is None
    for none in (None, "", tmp_path / "gone.exe", tmp_path / "stand_in.py"):
        assert G.build(none) is None and G.new_build(none) is None


def imm(at: int, letters: bytes) -> bytes:  # cmp [rsi + at], letters
    return {1: b"\x80\x7e", 2: b"\x66\x81\x7e", 4: b"\x81\x7e"}[len(letters)] + bytes([at]) + letters


def test_the_reader_of_the_tools_actions_follows_every_way_and_says_what_it_cannot_read(tmp_path):
    # "read" and "rest" by the letters they share, then one more word: jne to the last, je to an accepting end
    end = b"\xc3"
    tail = imm(0, b"mcps") + b"\x74\x02" + b"\xeb\x01" + end
    second = imm(2, b"st") + b"\x74" + bytes([len(tail) - 1]) + b"\xeb" + bytes([len(tail)])
    code = imm(0, b"re") + b"\x75" + bytes([6 + 2 + len(second)]) + imm(2, b"ad") + b"\x74" + bytes([len(second) + len(tail) - 1]) + second + tail
    assert agy_rules.words(code, 0, 4, len(code)) == {"read", "rest", "mcps"}
    with pytest.raises(agy_rules.Unreadable, match=r"does not know at \+0x6, for a word of 4 letters: f4"):
        agy_rules.words(code[:6] + b"\xf4" + code[7:], 0, 4, len(code))
    with pytest.raises(agy_rules.Unreadable, match="none of them could be read"):
        agy_rules.words(b"\xeb\x00", 0, 4, 2)
    other = tmp_path / "other.exe"
    other.write_bytes(b"MZ" + b"\0" * 200)
    with pytest.raises(agy_rules.Unreadable, match="not a 64-bit Windows program"):
        agy_rules.known_actions(other)


def test_only_the_named_variables_reach_the_tool():
    env = {"Path": "p", "USERPROFILE": "u", "GEMINI_API_KEY": "k", "GOOGLE_APPLICATION_CREDENTIALS": "f", "FILM_DESK_PANEL": "", "STUB_MODE": "ok"}
    assert G.environment(env) == {"Path": "p", "USERPROFILE": "u"}
