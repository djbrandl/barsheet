"""answers.py finds a changed answer and no other: the tool itself, on a few of its parts."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import answers  # noqa: E402
import answers_parts  # noqa: E402
import answers_worlds  # noqa: E402

PARTS = ["writes", "fp", "paid test odd"]
# four faults of the kind a rebuild brings, put into the processes that are asked (never into the platform's files)
FAULT = """
import json
save, off, step = fp.Ledger.save, fp.off_ledger, fp.next_step

def saved(self, *events, **kw):
    out = save(self, *events, **kw)
    f = self.dir / "production.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    if d["log"][-1]["event"].startswith("cost"):
        d["log"].pop()                                      # a history entry is lost
    for x in d.get("films", []):
        if "budget_usd" in x:
            x["budget"] = x.pop("budget_usd")               # a saved key has another name
    f.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    return out

def a_cent_more(L):
    return [{**r, "usd": r["usd"] + 0.01} if r["usd"] else r for r in off(L)]

if P.home.name == "writes":
    fp.Ledger.save = saved
elif P.home.name == "fp":
    import sys
    for m in [m for n, m in sys.modules.items() if n.startswith("film_production.ledger.") or m is fp]:
        if hasattr(m, "off_ledger"):
            m.off_ledger = a_cent_more                      # an amount
        if hasattr(m, "next_step"):
            m.next_step = lambda *a, **k: step(*a, **k) + "."  # an answer
"""


@pytest.fixture(scope="module")
def kept(tmp_path_factory):
    folder = tmp_path_factory.mktemp("answers") / "record"
    answers.record(folder, parts=PARTS)
    return folder


def test_two_records_of_one_copy_are_equal(kept):
    assert answers.compare(kept) == []


def test_each_kind_of_change_is_found_and_said_where(kept):
    found = answers.compare(kept, more_env={"ANSWERS_FAULT": FAULT})
    at = lambda q, path: [(b, a) for w, p, b, a in found if w.startswith(q) and path in p]  # noqa: E731
    assert any(a == b + "." for b, a in at("fp next rich", "out"))
    assert at("write 03", "ledger.films[f01].budget_usd") == [({"before": 9.5, "after": 12.25}, answers.NOTHING)]
    assert (12.25, answers.NOTHING) in at("write, the whole ledger", "films[f01].budget_usd")
    [(entry, now)] = [(b, a) for w, p, b, a in found if w.startswith("write ") and " fp cost add" in w and p.startswith("log")]
    assert entry["event"].startswith("cost $1.75") and now == answers.NOTHING
    assert any("$" in str(b) and "$" in str(a) for b, a in at("fp status rich", "out"))
    assert not [w for w, *_ in found if w.startswith("test runner")]  # nothing was put in there


def test_what_a_run_may_not_do_is_refused_and_ends_it():
    tries = {"written: ": "open(P.home.parent.parent / 'outside.txt', 'w')",
             "a key file was to be opened: ": f"open({str(answers.REPO / 'fal_token.txt')!r})",
             "a ledger outside the run was to be opened: ": f"open({str(answers.REPO / 'production.json')!r})",
             "a connection to ('127.0.0.1', 8770)": "import socket; socket.create_connection(('127.0.0.1', 8770), 1)",
             "another program was to be started: git": "import subprocess; subprocess.run(['git', 'status'])"}
    fault = "".join(f"try:\n    {x}\nexcept OSError:\n    pass\n" for x in tries.values())
    with pytest.raises(answers.ToolError, match="was refused") as said:
        answers.ask([], None, None, {"ANSWERS_FAULT": fault})
    assert [x for x in tries if x not in str(said.value)] == []


def test_what_is_masked_and_what_is_not():
    m = answers.Masks({r"C:\t\run": "run", r"C:\copy": "platform"}, ["0123456789abcdef", "fedcba98"], 8861)
    assert m.answer({"a": r"C:\t\run\w\x.png", "b": "c:/T/run/w", "c": json.dumps(r"C:\copy\a"), "d": "http://127.0.0.1:8861/q"}) == {
        "a": r"<run>\w\x.png", "b": "<run>/w", "c": r'"<platform>\\a"', "d": "http://127.0.0.1:<port>/q"}
    one = m.answer(["fedcba98", "0123456789abcdef", "fedcba98"])
    assert one == ["<id 1>", "<id 2>", "<id 1>"] != m.answer(["fedcba98", "0123456789abcdef", "0123456789abcdef"])
    same = ["da39a3ee5e6b4b0d3255bfef95601890afd80709", "2026-12-01T10:00:00Z", "$2.36", 2.36, "req-j1-1", "j_take1_20261201T100000_ab12.txt"]
    assert m.answer(same) == same
    assert m.answer("j_take1_20261201T100000_ab12.log") == "j_take1_20261201T100000_<id>.log"


def test_differences_say_where():
    was = {"jobs": [{"id": "a", "usd": 1}, {"id": "b", "usd": 2}], "lines": ["one", "two", "three"], "n": 1}
    d = answers.differences
    assert d(was, json.loads(json.dumps(was))) == []
    assert d(was, {**was, "jobs": [{"id": "b", "usd": 2.5}]}) == [("jobs[a]", {"id": "a", "usd": 1}, answers.NOTHING), ("jobs[b].usd", 2, 2.5)]
    assert d(was, {**was, "jobs": was["jobs"][::-1]}) == [("jobs (the order)", ["a", "b"], ["b", "a"])]
    assert d(was, {**was, "lines": ["one", "three"]}) == [("lines[1]", "two", answers.NOTHING)]
    assert [x[0] for x in d(was, {**was, "n": 1.0})] == [x[0] for x in d(was, {**was, "n": True})] == ["n"]
    assert d({"a": None}, {}) == [("a", None, answers.NOTHING)]


def test_the_form_of_a_ledger_is_its_keys_order_and_spacing():
    form, d = answers_parts.form, {"a": 1, "b": {"c": 2, "d": 3}}
    text = json.dumps(d, indent=2) + "\n"
    assert form(text) == form(text.replace("3", "4"))
    turned = json.dumps({"a": 1, "b": {"d": 3, "c": 2}}, indent=2) + "\n"
    assert len({form(x) for x in (text, text[:-1], json.dumps(d), turned)}) == 4


def test_every_read_route_is_found_in_the_desks_code():
    found = answers_parts.routes(answers_parts.SERVER.read_text(encoding="utf-8"))["read"]
    assert {"*/", "*/run", "*/spend", "*/job", "*/activity/preview", "/api/waiting", "/api/projects", "/api/price", "/media/"} <= set(found)
    assert found["*/takes"] == ["film"] and found["*/timeline"] == ["film", "scene"] and found["*/backups"] == ["measure"]
    more = answers_parts.routes("def _api_get(self, path, q):\n    if sub == 'new':\n        return app.new(q.get('since'))\n"
                                "    reads = {'other': lambda: app.other(name, film)}\n")
    assert more["read"] == {"*/new": ["since"], "*/other": ["film"]}


def test_a_world_that_exists_is_read_and_not_written(tmp_path):
    w = answers_worlds.old(tmp_path, 4)
    answers_worlds.touch(w / "my_token.txt", "r8_MADEUP" + "aB3d" * 8)  # a key is told by what it holds
    was = answers.fingerprint(w)
    answers.record(tmp_path / "record", w, parts=[])
    got = answers.recorded(tmp_path / "record")[1]
    assert got["world desk"]["GET /api/projects/old4/spend"]["status"] == 200 and got["world fp"]["fp status old4"]["exit"] == 0
    assert "GET /media/old4/my_token.txt" not in got["world desk"] and answers.fingerprint(w) == was
    assert answers.compare(tmp_path / "record", w) == []
    answers_worlds.touch(w / "notes.md", "more")
    with pytest.raises(answers.ToolError, match="changed since the record"):
        answers.compare(tmp_path / "record", w)
