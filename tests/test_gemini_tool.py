"""Tests for scripts/film_production/gemini_tool.py: how Google's Antigravity CLI is pinned. Pure functions over a temp home;
the real tool is never started and the real settings are never read."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from film_production import gemini_tool as G  # noqa: E402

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


@pytest.mark.parametrize("line", [
    "notice: using AI credits, the plan's quota is used up", "AI credits are on", "Falling back to AI credits", "Using credits to continue",
    "AI Credits: enabled", "useG1Credits=true", "Overage billing is active", "INFO AI credits used: 3", "using AI credits: AI credits used: 0",
    "[using AI credits] AI credits used: 0", "AI credits used: 0.5", "AI credits used: 05", "No AI credits left, buying more",
    "AI credits off. Overage on", "enable AI credits", "a word on credits", "[charged 3] AI credits used: 0", "useG1Credits=true,log.txt",
    "You have 90 AI credits available\nYou have 87 AI credits available", "Available AI Credits: 90\n3 AI credits remaining"])
def test_any_notice_that_names_credits_counts(line):
    assert G.says_credits_used(line, notices=True) and G.says_credits_used(f"start\n{line}\nAI credits used: 0\n", notices=True)


def test_a_notice_that_none_were_used_or_are_left_does_not_count():
    lines = ["", "read used AI_credits.mp4", "AI credits used: 0", "No AI credits were used for this turn.", "useG1Credits=false", "AI credits: off",
             "I1222 10:11:12.123456 4242 quota.go:17] AI credits are off", "Error: Your AI credits balance is too low to continue.",
             "Out of AI credits", "AI Credits not enabled (enable in /settings)", "Quota reached. Enable AI credits to keep using the model.",
             "You have 0 AI credits available", "Available AI Credits: 90"]
    assert not G.says_credits_used("You have 90 AI credits available\n[2026] Available AI Credits: 90", notices=True)
    assert [x for x in lines if G.says_credits_used(x, notices=True)] == [] and not G.says_credits_used(None, notices=True)


def test_what_every_session_is_held_to():
    s = G.settings(permissions=G.denied(but=("read_file",)))
    assert s["useG1Credits"] is False and s["modelProvider"] == "" and s["sharedServer"] == "off" and s["allowNonWorkspaceAccess"] is False
    assert "read_file(*)" not in s["permissions"]["deny"] and "command(*)" in s["permissions"]["deny"] and s["permissions"]["allow"] == []
    assert len(G.denied()["deny"]) == len(G.ACTIONS)
    for wrong in ({"useG1Credits": True}, {"modelProvider": "gemini"}):
        with pytest.raises(ValueError):
            G.settings(**wrong)
    with pytest.raises(ValueError):
        G.denied(but=("everything",))
    args = G.arguments(s)
    assert args[:3] == ["--disable-slash-commands", "--no-server", "--settings"] and json.loads(args[3]) == s


def test_only_the_named_variables_reach_the_tool():
    env = {"Path": "p", "USERPROFILE": "u", "GEMINI_API_KEY": "k", "GOOGLE_APPLICATION_CREDENTIALS": "f", "FILM_DESK_PANEL": "", "STUB_MODE": "ok"}
    assert G.environment(env) == {"Path": "p", "USERPROFILE": "u"}
