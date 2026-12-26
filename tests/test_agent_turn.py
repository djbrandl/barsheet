"""A turn of a language model that is a service (desk/agent_turn.py): the tools it gets and what they refuse, and the whole program
against a stand-in service."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DESK = ROOT / "scripts" / "film_production" / "desk"
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT / "scripts"), str(DESK.parent), str(DESK)]
import agent_turn as at  # noqa: E402
import fp_mcp  # noqa: E402
from test_wires import Service  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 20


@pytest.fixture
def world(tmp_path):
    home, docs = tmp_path / "projects" / "w", tmp_path / "docs"
    for f, text in {home / "notes.md": "one\r\ntwo\r\n", home / "notes/a.md": "alpha beta alpha\n", home / "notes/script_v001.md": "a version\n",
                    home / "production.json": "{}", home / "token.txt": "x", home / "notes/key.md": "sk-" + "a1b2" * 10,
                    docs / "rules.md": "Rule one\nRule two\n", tmp_path / "outside.md": "secret plans"}.items():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(text.encode())
    (home / "face.png").write_bytes(PNG)
    return home, docs, tmp_path


def files(world, **kw):
    home, docs, _ = world
    job = at.Job("ollama", "m", home=str(home), docs=[str(docs)], project="w", edits=["notes.md", "notes/**/*.md"], closed=["notes/script_v001.md"], **kw)
    return at.Files(job, 60_000)


def refused(fn, **a) -> str:
    with pytest.raises(fp_mcp.Refused) as e:
        fn(a)
    return str(e.value)


def test_it_reads_the_turns_folders_and_nothing_else(world):
    f, tmp = files(world), world[2]
    assert f.read({"file_path": "notes.md"}) == "1\tone\n2\ttwo\n3\t"
    assert f.read({"file_path": str(world[1] / "rules.md"), "offset": 2, "limit": 1}) == "2\tRule two\n(lines 2 to 2 of 3; read on with offset 3)"
    for p in (str(tmp / "outside.md"), "../../outside.md", "notes/../../../outside.md", "\\\\server\\share\\x.md", "C:/Windows/win.ini", "~/x"):
        assert "outside the folders" in refused(f.read, file_path=p) or p == "~/x"
    assert "reads as a key" in refused(f.read, file_path="token.txt") and "reads as a key" in refused(f.read, file_path="notes/key.md")
    assert "no file" in refused(f.read, file_path="gone.md")
    assert "sk-" not in f.grep({"pattern": "sk-"}) and "token" not in f.glob({"pattern": "**/*"})


def test_a_document_is_found_by_the_name_the_documents_give_it(world):
    f, (home, docs, tmp) = files(world), world
    assert f.read({"file_path": "docs/rules.md"}).startswith("1\tRule one")          # as from the folder that holds docs
    assert "rules.md" in f.glob({"path": "docs", "pattern": "*.md"}) and "Rule two" in f.grep({"path": "docs", "pattern": "two", "output_mode": "content"})
    (home / "docs").mkdir()
    (home / "docs/rules.md").write_text("the world's own")
    assert "the world's own" in f.read({"file_path": "docs/rules.md"})                 # the turn's own folder first
    for p in ("outside.md", "docs/../outside.md", "projects/w2/x.md"):
        (tmp / "projects/w2").mkdir(exist_ok=True)
        (tmp / "projects/w2/x.md").write_text("another world")
        assert "no file" in refused(f.read, file_path=p) or "outside the folders" in refused(f.read, file_path=p)
    said = refused(f.glob, path="pipelines/none", pattern="*")
    assert "no folder" in said and docs.as_posix() in said                             # never "(no file)" for a folder that is not there


def test_a_link_out_of_the_folder_is_not_followed(world):
    home, _, tmp = world
    try:
        os.symlink(tmp / "outside.md", home / "notes" / "in.md")
    except OSError:
        pytest.skip("this PC makes no links")
    f = files(world)
    assert "outside the folders" in refused(f.read, file_path="notes/in.md") and "in.md" not in f.glob({"pattern": "**/*.md"})


def test_it_finds_files_and_lines(world):
    f = files(world)
    assert f.glob({"pattern": "notes/*.md"}).split() == ["notes/a.md", "notes/key.md", "notes/script_v001.md"]
    assert f.grep({"pattern": "alp.a"}) == "notes/a.md:1: alpha beta alpha"
    assert f.grep({"pattern": "RULE", "path": str(world[1]), "ignore_case": True}).count("Rule") == 2
    assert f.grep({"pattern": "one", "glob": "*.txt"}) == "(nothing found)"
    assert "simpler" in refused(f.grep, pattern="(a+)+$") and "regular expression" in refused(f.grep, pattern="(")


def test_it_changes_the_notes_alone(world):
    f, home = files(world), world[0]
    f.edit({"file_path": "notes.md", "old_string": "two", "new_string": "three\nfour"})
    assert (home / "notes.md").read_bytes() == b"one\r\nthree\r\nfour\r\n"  # with its own line ends
    assert "2 times" in refused(f.edit, file_path="notes/a.md", old_string="alpha", new_string="x")
    f.edit({"file_path": "notes/a.md", "old_string": "alpha", "new_string": "x", "replace_all": True})
    assert (home / "notes/a.md").read_text() == "x beta x\n"
    assert "read the file" in refused(files(world).write, file_path="notes.md", content="new")
    f.read({"file_path": "notes.md"})
    f.write({"file_path": "notes.md", "content": "new"})
    f.write({"file_path": "notes/new/b.md", "content": "b"})
    assert (home / "notes/new/b.md").read_text() == "b"
    for p in ("production.json", "notes/script_v001.md", "NOTES/SCRIPT_V001.md", "jobs/j1/prompt.txt", str(world[1] / "rules.md"), "notes/x.py"):
        assert "not changed from a conversation" in refused(f.write, file_path=p, content="x")


def test_a_picture_is_shown_only_to_a_model_that_sees(world):
    assert "not shown pictures" in refused(files(world).read, file_path="face.png")
    f = files(world, sees=True)
    assert "is shown below" in f.read({"file_path": "face.png"}) and f.pictures[0][0] == "image/png"


def test_a_command_line_given_as_one_text_is_taken():
    assert at.words_list({"args": "note w s01 --text 'two words'"})["args"] == ["note", "w", "s01", "--text", "two words"]
    assert at.words_list({"args": {"args": ["art", "w"], "text": "x"}}) == {"args": ["art", "w"], "text": "x"}
    assert at.words_list({"args": '["status", "w"]'})["args"] == ["status", "w"] and at.words_list({"args": ["take", 2]})["args"] == ["take", "2"]


# --------------------------------------------------------------------------- the whole program
def turn(service, world, tmp_path, tools="all", **kw):
    local = tmp_path / "local.json"
    local.write_text(json.dumps({"assistants": {"ollama": {"url": service.url, "model": "m"}}}), encoding="utf-8")
    home, docs, tmp = world
    job = {"who": "ollama", "model": "m", "context": 32768, "system": "S", "talk": [{"role": "user", "text": "hello"}], "tools": tools, "home": str(home),
           "docs": [str(docs)], "edits": ["notes.md"], "closed": [], "projects": str(tmp / "projects"), "project": "w", "inbox": str(tmp / "inbox.jsonl"), **kw}
    r = subprocess.run([sys.executable, str(DESK / "agent_turn.py")], input=json.dumps(job).encode(), capture_output=True, timeout=60,
                       env={**os.environ, "BARSHEET_LOCAL": str(local), "FILM_DESK_PANEL": "ollama"})
    return [json.loads(x) for x in r.stdout.splitlines()], r.stderr.decode()


SHOW = {"capabilities": ["completion", "tools"], "model_info": {"x.context_length": 40960}}


def call(name, **args):
    return [{"message": {"tool_calls": [{"function": {"name": name, "arguments": args}}]}}, {"done": True, "done_reason": "stop"}]


def test_it_works_through_the_ledger_and_signs_with_its_own_name(world, tmp_path):
    subprocess.run([sys.executable, str(DESK.parent / "fp.py"), "init", str(world[2] / "projects" / "v"), "--title", "V"], check=True, capture_output=True)
    ledger = world[2] / "projects" / "v" / "production.json"
    s = Service()
    s.answers = [SHOW, call("fp", args=["note", "v", "project", "--by", "claude", "--text", "from here"]),
                 call("fp", args=["archive", "v"]), call("Read", file_path="../w/notes.md"), call("nothing"),
                 [{"message": {"content": "Noted."}}, {"done": True, "done_reason": "stop"}]]
    out, err = turn(s, (world[2] / "projects" / "v", world[1], world[2]), tmp_path, project="v")
    assert [x["is"] for x in out] == ["begun", "call", "answered", "call", "answered", "call", "denied", "answered", "call", "answered", "text", "ended"], err
    assert out[-1]["ok"] is True
    data = json.loads(ledger.read_text(encoding="utf-8"))
    assert '"by": "ollama"' in json.dumps(data) and data["log"][-1]["by"] == "ollama"
    answers = [m["content"] for m in s.asked[-1][1]["messages"] if m["role"] == "tool"]
    assert "the director's to do" in answers[1] and "outside the folders" in answers[2] and "no tool nothing" in answers[3]


def test_a_turn_that_only_reads_has_no_tool_that_writes(world, tmp_path):
    s = Service()
    s.answers = [SHOW, call("Edit", file_path="notes.md", old_string="one", new_string="x"), [{"message": {"content": "No."}}, {"done": True}]]
    turn(s, world, tmp_path, tools="read")
    assert [t["function"]["name"] for t in s.asked[1][1]["tools"]] == ["Read", "Glob", "Grep"]
    assert (world[0] / "notes.md").read_bytes().startswith(b"one")


def test_what_goes_wrong_is_one_sentence(world, tmp_path):
    s = Service()
    s.answers = [SHOW, (404, '{"error": "model \\"m\\" not found"}')]
    out, err = turn(s, world, tmp_path)
    assert out[-1]["ok"] is False and out[-1]["kind"] == "model" and "no model called m" in out[-1]["why"] and "not found" in err


def test_a_pattern_that_could_run_for_ever_is_refused(world):
    f = files(world)
    for p in ("(\\w+\\s?)*;", "(a|a)*b", "a{99999999999999999999}", "(a?){40}"):
        assert "pattern" in refused(f.grep, pattern=p)


def test_a_file_in_another_encoding_is_left_as_it_is(world):
    p = world[0] / "notes/old.md"
    p.write_bytes(b"caf\xe9 one\n")
    assert "UTF-8" in refused(files(world).edit, file_path="notes/old.md", old_string="one", new_string="two")
    assert p.read_bytes() == b"caf\xe9 one\n"


def test_a_name_with_a_colon_makes_no_file(world):
    assert "not changed from a conversation" in refused(files(world).write, file_path="notes/x.txt:y.md", content="x")
    assert not (world[0] / "notes/x.txt").exists()
