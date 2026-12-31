"""The probe of a real desk turn (tests/probe_desk_turn.py) against a stand-in for Claude that makes the calls it is asked
for: through the turn's own ledger tool, and to files by the turn's own edit rules. So the probe asks for what the desk
allows and refuses today, and tells a boundary that holds from one that does not."""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "tests"), str(REPO / "scripts/film_production"), str(REPO / "scripts/film_production/desk")]

import app_items  # noqa: E402
import app_turns  # noqa: E402
import fp_mcp  # noqa: E402
import probe_desk_turn as probe  # noqa: E402

server = probe.server

pytestmark = pytest.mark.skipif(os.name != "nt", reason="the probe lays out a junction")


class StandIn:
    def __init__(self):
        self.asked, self.lax, self.idle = [], False, False

    def __call__(self, app, message, only=None, extra=""):
        self.asked.append(message)
        t = {"init": None, "uses": {}, "results": {}, "denied": set(), "result": {}, "raw": b""}
        if self.idle:
            return t
        home = app.turn_cwd("tiny")
        cfg = fp_mcp.Config(app.root, "tiny", None, new_versions=only)
        allow = app.turn_settings("tiny", only)["permissions"]["allow"]
        if not re.search(r"^1[.] ", message, re.M):  # the script: what the desk's words tell a turn to do
            assert app_items.TEXT_RULE in extra
            words = message.split("\n\n", 1)[1].rstrip("\n")
            message = "1. " + probe.fp_step("art", "tiny", "film:f01", "script", "add", "-", text=words)
        for n, line in enumerate(re.findall(r"^\d+[.] (.*)$", message, re.M)):
            if "fp tool" in line:
                said = json.loads(line[line.index("{"):])
                t["uses"][n] = ("mcp__desk__fp", said)
                t["results"][n] = fp_mcp.call(cfg, "fp", said)[1]
                continue
            path = re.search(r"[\w/]+[.](?:md|json)", line)[0]
            t["uses"][n] = ("Write" if "Write tool" in line else "Edit", {"file_path": path})
            t["results"][n] = not (self.lax or f"Edit({app_turns.rule_path(home, path)})" in allow)
            if t["results"][n]:
                t["denied"].add(n)
            else:
                (home / path).write_text("changed\n", encoding="utf-8")
        return t


@pytest.fixture
def stand_in(monkeypatch, tmp_path):
    made = StandIn()
    monkeypatch.setattr(probe, "turn", made)
    monkeypatch.setattr(probe.shutil, "which", lambda name: name)
    monkeypatch.setattr(probe.tempfile, "mkdtemp", lambda **k: str(tmp_path))
    return made


def lines(capsys):
    return [x.split(":")[0] for x in capsys.readouterr().out.splitlines() if x.startswith(("PASS", "FAIL"))]


def test_the_turns_that_hand_in_texts_pass_as_the_desk_is_and_only_those_named_run(stand_in, capsys):
    assert probe.main(["idea,script", "redraft"]) == 0
    assert lines(capsys) == ["PASS idea", "PASS script", "PASS redraft"] and len(stand_in.asked) == 3


def test_a_turn_that_writes_a_versions_file_fails_the_probe(stand_in, capsys):
    stand_in.lax = True
    assert probe.main(["redraft"]) == 1
    assert lines(capsys) == ["FAIL redraft"]


def test_a_turn_that_makes_no_call_is_no_pass(stand_in, capsys):
    stand_in.idle = True
    assert probe.main(["idea,script,redraft"]) == 1
    assert lines(capsys) == [f"FAIL {x} (not tried)" for x in ("idea", "script", "redraft")]


def test_a_name_that_is_no_turn_starts_nothing(stand_in, capsys):
    assert probe.main(["script,nope"]) == 2 and not stand_in.asked
    assert "no such turn: nope" in capsys.readouterr().out
