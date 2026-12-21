"""Tests for scripts/film_production/learnings.py (the film platform's learnings inbox).

Every test writes to a tmp_path file (--file or FILM_PLATFORM_LEARNINGS); the platform's real file is never touched.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from film_production import learnings  # noqa: E402

SCRIPT = REPO / "scripts" / "film_production" / "learnings.py"


@pytest.fixture
def inbox(tmp_path, monkeypatch):
    monkeypatch.delenv("FILM_DESK_PANEL", raising=False)
    path = tmp_path / "film-platform" / "learnings.jsonl"
    monkeypatch.setenv("FILM_PLATFORM_LEARNINGS", str(path))
    return path


def run(capsys, *args):
    code = learnings.main([str(a) for a in args])
    out, err = capsys.readouterr()
    return code, out, err


def ok(capsys, *args):
    code, out, err = run(capsys, *args)
    assert code == 0, f"{args} -> {code}\n{out}\n{err}"
    return out


def lines(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


def test_the_default_file_is_the_platforms_and_the_env_overrides_it(tmp_path, monkeypatch):
    monkeypatch.delenv("FILM_PLATFORM_LEARNINGS", raising=False)
    assert learnings.inbox() == REPO / "pipelines" / "film-platform" / "learnings.jsonl"
    monkeypatch.setenv("FILM_PLATFORM_LEARNINGS", str(tmp_path / "x.jsonl"))
    assert learnings.inbox() == tmp_path / "x.jsonl"
    assert learnings.inbox(tmp_path / "y.jsonl") == tmp_path / "y.jsonl"


def test_a_learning_goes_open_proposed_accepted_closed(capsys, inbox):
    out = ok(capsys, "add", "--text", "  H3 drifts   past 10 s ", "--project", "dragon", "--source", "s01 take 3")
    assert out.strip() == "platform learning P0001 open: H3 drifts past 10 s"
    assert inbox.is_file() and inbox.with_name("learnings.jsonl.lock").is_file()  # the folder is made on first write
    ok(capsys, "add", "--text", "second", "--by", "director")
    ok(capsys, "propose", "P0001", "--outcome", "rule", "--text", "add a 10 s cap to the H3 topic")
    ok(capsys, "rule", "P0001", "accept", "--words", "yes, cap it")
    ok(capsys, "close", "P0001", "--changed", "_shared/models/h3/CONTEXT.md, pipelines\\film\\x.md", "--note", "capped")
    recs = lines(inbox)
    assert [r["state"] for r in recs] == ["open", "open", "proposed", "accepted", "closed"]  # appended, never rewritten
    last = recs[-1]
    assert (last["id"], last["project"], last["source"], last["by"]) == ("P0001", "dragon", "s01 take 3", "claude")
    assert last["proposal"] == {"outcome": "rule", "text": "add a 10 s cap to the H3 topic"}
    assert last["ruling"]["words"] == "yes, cap it" and last["ruling"]["date"].endswith("Z")
    assert last["changed"] == ["_shared/models/h3/CONTEXT.md", "pipelines/film/x.md"] and last["note"] == "capped"
    assert set(last) == {"id", "text", "project", "source", "by", "date", "updated", "state", "proposal", "ruling",
                         "changed", "note"}
    state = learnings.current()
    assert list(state) == ["P0001", "P0002"] and state["P0002"]["by"] == "director"
    assert ok(capsys, "list", "--state", "open").strip() == "P0002 [open] second"
    listed = json.loads(ok(capsys, "list", "--json"))
    assert [r["state"] for r in listed] == ["closed", "open"]
    assert "P0001 [closed] H3 drifts past 10 s (project dragon) | proposal rule:" in ok(capsys, "list")


def test_refusals_are_one_line_and_append_nothing(capsys, inbox, monkeypatch):
    ok(capsys, "add", "--text", "one")
    before = inbox.read_bytes()
    for args, msg in ((["add", "--text", "  "], "text is empty"), (["add", "--text", "x" * 1001], "too long"),
                      (["add", "--text", "a\x07b"], "control character"),
                      (["rule", "P0001", "accept", "--words", "yes"], "rules on a proposed learning"),
                      (["close", "P0001", "--changed", "a.md", "--note", "n"], "only an accepted learning is closed"),
                      (["propose", "P0009", "--outcome", "app", "--text", "t"], "no platform learning P0009"),
                      (["propose", "P0001", "--outcome", "maybe", "--text", "t"], "invalid choice"),
                      (["rule", "P0001", "accept"], "--words")):
        code, out, err = run(capsys, *args)
        assert code == 1 and msg in err and err.count("\n") == 1 and "Traceback" not in err, (args, err)
    ok(capsys, "propose", "P0001", "--outcome", "decline", "--text", "already covered by the H3 topic")
    for args, msg in ((["rule", "P0001", "decline", "--words", "  "], "the director's words"),
                      (["close", "P0001", "--changed", " , ", "--note", "n"], "--changed names the files")):
        code, _, err = run(capsys, *args)
        assert code == 1 and msg in err, (args, err)
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    code, _, err = run(capsys, "rule", "P0001", "decline", "--words", "no")
    assert code == 1 and "cannot be made from the Film Desk's Claude panel" in err
    monkeypatch.delenv("FILM_DESK_PANEL")
    assert len(lines(inbox)) == 2 and inbox.read_bytes().startswith(before)
    ok(capsys, "rule", "P0001", "decline", "--words", "no")
    code, _, err = run(capsys, "propose", "P0001", "--outcome", "app", "--text", "again")
    assert code == 1 and "is declined" in err


def test_file_option_and_a_corrupt_file(capsys, tmp_path, monkeypatch):
    monkeypatch.delenv("FILM_PLATFORM_LEARNINGS", raising=False)
    path = tmp_path / "other.jsonl"
    ok(capsys, "--file", path, "add", "--text", "via --file")
    assert lines(path)[0]["id"] == "P0001"
    with open(path, "a", encoding="utf-8") as fh:
        fh.write("{not json\n")
    code, _, err = run(capsys, "--file", path, "list")
    assert code == 2 and "line 2 is not JSON" in err and "Traceback" not in err


def test_cli_process(tmp_path):
    path = tmp_path / "p.jsonl"
    r = subprocess.run([sys.executable, str(SCRIPT), "--file", str(path), "add", "--text", "from a process"],
                       capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip() == "platform learning P0001 open: from a process"
    r = subprocess.run([sys.executable, str(SCRIPT), "--file", str(path), "bogus"], capture_output=True, text=True)
    assert r.returncode == 1 and "Traceback" not in r.stderr
