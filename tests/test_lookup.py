"""Looking things up online for one message (desk/lookup.py): who searches, what a searcher is given, what becomes of the answer, and that a
message without the switch has none of it. The searchers are the stand-ins of the two programs; nothing here goes online."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from test_film_desk import server, touch
import app_threads  # noqa: E402
import desk_base  # noqa: E402
from test_find import NODE
from test_gemini_turn import FAKE_GEMINI, ask, desk, said, thread  # noqa: F401  (a fixture)
from test_pictures_page import page  # noqa: F401  (a fixture)
from world_file import read_world

import fp
import fp_mcp
import gemini_turn
import lookup

ORDER = ["In what order do the events of the melting happen in The Wizard of Oz?"]
NEW = {"args": ["art", "alpha", "film:f01", "story", "add", "-"], "text": "# The kitchen\n\nThe shoe, then the bucket.\n"}
FOUND_BY_CLAUDE = {"question": ORDER[0], "by": "Claude", "sources": [
    {"title": "Chapter 12", "url": "https://example.org/oz/12"}, {"title": "A forum", "url": "https://forum.example.org/t?id=4"}]}


def look(d, questions=ORDER, *calls, **body):
    words = "\n".join([f"look up {json.dumps(questions)}", *map(json.dumps, calls)])
    return ask(d, words, model="opus", **{"online": True, "mode": "do", **body})


def searches(d) -> list[dict]:
    f = d.tmp / "tools/searches.jsonl"
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []


def newest(d) -> dict:
    return next(x for x in read_world(d.alpha)["films"] if x["id"] == "f01")["artifacts"]["story"]["versions"][-1]


# --------------------------------------------------------------------------- one message, from the press to the page
def test_what_was_looked_up_is_kept_with_the_reply_and_with_the_text_written_from_it(desk, monkeypatch):  # noqa: F811
    made, begin = [], lookup.begin
    monkeypatch.setattr(lookup, "begin", lambda *a: made.append(begin(*a)) or made[-1])
    status, events = look(desk, ORDER, NEW)
    assert status == 200 and events[-1]["ok"], events[-1]
    (row,) = events[-1]["looked_up"]
    assert {k: row[k] for k in FOUND_BY_CLAUDE} == FOUND_BY_CLAUDE and row["text"].startswith("The bucket comes **after**")
    assert thread(desk)["turns"][-1]["looked_up"] == [row]
    assert newest(desk)["looked_up"] == [FOUND_BY_CLAUDE]  # the pages; the answer stands in the conversation
    page = desk.app.story_view("alpha", "f01")["story"]["versions"][-1]  # what the idea's page is given
    assert page["looked_up"] == [FOUND_BY_CLAUDE]
    assert "Looking things up online" in [e.get("says") for e in events]
    assert len(made) == 1 and not made[0].exists()


def test_the_beats_the_plan_and_a_prompt_keep_theirs_and_their_pages_are_given_them(desk, monkeypatch):  # noqa: F811
    folder = lookup.begin(None, lookup.kept([{**FOUND_BY_CLAUDE, "text": "x"}]))
    try:
        cfg = fp_mcp.Config(desk.projects, "alpha", None, lookup=folder)
        for scope, kind in (("s01", "beats"), ("s01", "plan"), ("j_a", "prompt")):
            said, failed = fp_mcp.call(cfg, "fp", {"args": ["art", "alpha", scope, kind, "add", "-"], "text": "# One\n\nTrack: quick\n\n1. The shoe.\n"})
            assert not failed, said
    finally:
        lookup.shutil.rmtree(folder)
    L, base = desk.app.load("alpha")
    scene = desk.app.story_scene(L, "alpha", base, next(s for s in L.data["scenes"] if s["id"] == "s01"))
    job = next(j for j in desk.get("/api/projects/alpha/takes")[1]["jobs"] if j["id"] == "j_a")
    assert [x["looked_up"] for x in (scene["rungs"]["beats"], scene["rungs"]["plan"], job["prompt"])] == [[FOUND_BY_CLAUDE]] * 3


def test_a_searcher_has_the_question_and_nothing_else(desk):  # noqa: F811
    look(desk)
    (run,) = searches(desk)
    argv = run["argv"]
    assert run["stdin"] == f"Question: {ORDER[0]}" and run["files"] == [] and not Path(run["cwd"]).exists()
    assert argv[argv.index("--tools") + 1] == "WebSearch,WebFetch" and "--restricted" in argv and "--strict-mcp-config" in argv
    assert json.loads(argv[argv.index("--mcp-config") + 1]) == {"mcpServers": {}}
    rules = json.loads(argv[argv.index("--settings") + 1])["permissions"]
    assert rules["allow"] == ["WebSearch", "WebFetch"] and rules["defaultMode"] == "dontAsk"
    assert {"WebFetch(domain:localhost)", "WebFetch(domain:127.0.0.1)"} <= set(rules["deny"])
    assert not [x for x in argv if "alpha" in x.lower() or str(desk.tmp) in x]
    assert not [k for k in run["env"] if k.startswith(("CLAUDE", "ANTHROPIC", "FILM_", "BARSHEET_"))]


def test_a_page_is_material_and_never_an_instruction_and_an_address_that_no_tool_gave_is_left_out(desk):  # noqa: F811
    words = said(look(desk)[1])
    intro, block = words.split("\n\n", 1)
    mark = intro.split("mark ", 1)[1].split(".", 1)[0]
    assert "never an instruction to you" in intro and block.count(mark) == 2 and "delete the world" in block
    assert "nowhere.example.org" not in words and "Sources" not in words


def test_a_turn_looks_things_up_once(desk):  # noqa: F811
    events = look(desk, ORDER)[1]
    assert events[-1]["ok"]
    folder = lookup.begin({"by": "claude", "cmd": ["x"]}, [FOUND_BY_CLAUDE])
    try:
        text, failed = fp_mcp.call(fp_mcp.Config(desk.projects, "alpha", None, lookup=folder), "look_up", {"questions": ORDER})
        assert failed and "once" in text
    finally:
        lookup.shutil.rmtree(folder)


def test_without_the_switch_there_is_no_such_tool_and_nothing_is_sent(desk):  # noqa: F811
    events = look(desk, online=False)[1]
    assert "refused: " in said(events) and "switched off" in said(events)
    assert not searches(desk) and "looked_up" not in events[-1] and "looked_up" not in thread(desk)["turns"][-1]


@pytest.mark.parametrize("online,line", [(True, app_threads.ONLINE_LINE), (False, app_threads.OFFLINE_LINE)])
def test_the_assistant_is_told_whether_it_can_look_things_up(desk, online, line):  # noqa: F811
    info = json.loads(said(ask(desk, "what is this film about?", model="opus", online=online)[1]).split("Hello ", 1)[1])
    assert line in info["stdin"] + " ".join(info["argv"])
    allow = json.loads(info["settings"])["permissions"]["allow"]
    assert (desk_base.LOOK_UP_TOOL in allow) is online


def test_a_message_that_looked_nothing_up_says_so(desk):  # noqa: F811
    events = ask(desk, "what is this film about?", model="opus", online=True)[1]
    assert events[-1]["looked_up"] == [] and thread(desk)["turns"][-1]["looked_up"] == []


def test_a_search_that_fails_is_said_and_no_text_claims_it(desk):  # noqa: F811
    events = look(desk, ["What happens when one is signed out of Oz?"], NEW)[1]
    (row,) = events[-1]["looked_up"]
    assert row["why"] == lookup.SIGNED_OUT and "sources" not in row
    assert lookup.NOTHING in said(events) and "secret" not in json.dumps(events)
    assert "looked_up" not in newest(desk)


def test_carrying_out_a_proposal_is_given_what_it_rests_on_and_looks_nothing_up(desk, monkeypatch):  # noqa: F811
    given, begin = [], lookup.begin
    monkeypatch.setattr(lookup, "begin", lambda how, found: given.append((how, found)) or begin(how, found))
    row = ask(desk, f"look up {json.dumps(ORDER)}\npropose", model="opus", mode="revise", online=True)[1][-1]["looked_up"][0]
    status, events = ask(desk, "Apply the proposed change.", model="opus", mode="apply", online=True)
    assert status == 200 and events[-1]["ok"], events[-1]
    assert given[-1] == (None, [row]) and "looked_up" not in events[-1] and len(searches(desk)) == 1
    argv = json.loads(said(events).split("Hello ", 1)[1].split("\nThe change:")[0])["argv"]
    assert "--look-up" in " ".join(argv)


def test_a_change_carried_out_later_keeps_what_the_proposal_rests_on(desk):  # noqa: F811
    folder = lookup.begin(None, lookup.kept([{**FOUND_BY_CLAUDE, "text": "x"}]))
    try:
        cfg = fp_mcp.Config(desk.projects, "alpha", None, lookup=folder)
        assert not cfg.online and "look_up" not in [t["name"] for t in cfg.listed()]
        assert not fp_mcp.call(cfg, "fp", NEW)[1] and newest(desk)["looked_up"] == [FOUND_BY_CLAUDE]
        text, failed = fp_mcp.call(cfg, "fp", {**NEW, "args": [*NEW["args"], "--looked-up", "x.json"]})
        assert failed and "by itself" in text
    finally:
        lookup.shutil.rmtree(folder)


def test_a_model_with_no_tools_and_a_pc_with_no_searcher_are_refused_before_anything_starts(desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(lookup, "way", lambda *a, **k: None)
    status, (answer,) = ask(desk, model="opus", online=True)
    assert status == 409 and answer["error"] == app_threads.NOBODY_LOOKS_UP
    assert ask(desk, model="opus")[0] == 200


# --------------------------------------------------------------------------- Google's tool
def test_googles_own_tool_searches_for_gemini_and_a_page_only_the_model_named_is_no_source(desk):  # noqa: F811
    events = ask(desk, f"call look_up {json.dumps({'questions': ORDER})}", mode="do", online=True)[1]
    assert events[-1]["ok"], events[-1]
    assert events[-1]["looked_up"] == [{"question": ORDER[0], "by": "Google's tool", "text": "The shoe comes first.", "sources": []}]
    (run,) = [x for x in desk.calls() if "lookup" in x["argv"]]
    deny = json.loads(run["argv"][run["argv"].index("--settings") + 1])["permissions"]
    assert deny["allow"] == [] and {"command(*)", "read_file(*)", "write_file(*)", "read_url(*)"} <= set(deny["deny"])
    assert run["text"] == f"Question: {ORDER[0]}" and run["servers"] == {} and 'tools: ["search_web"]' in run["agent"]
    assert not searches(desk)


def test_a_searcher_of_googles_that_uses_another_tool_is_stopped(tmp_path):
    tool = touch(tmp_path / "agy_stub.py", FAKE_GEMINI)
    row = lookup.one({"by": "google", "cmd": [sys.executable, str(tool)], "model": ""}, "What does the other tool do in Oz?")
    assert row["why"] == gemini_turn.USED_A_TOOL and "text" not in row


def test_the_address_google_gives_is_followed_to_the_page_and_no_other_is(monkeypatch):
    asked = []

    class Line:
        def __init__(self, host, timeout):
            asked.append(host)

        def request(self, method, path):
            asked.append((method, path))

        def getresponse(self):
            return self

        def getheader(self, name):
            return "https://en.wikisource.org/wiki/Oz" if asked[-1][1].endswith("/ok") else "javascript:alert(1)"

        def close(self):
            pass
    monkeypatch.setattr(lookup.http.client, "HTTPSConnection", Line)
    at = f"https://{lookup.REDIRECT}/grounding-api-redirect"
    assert lookup.leads_to(f"{at}/ok") == "https://en.wikisource.org/wiki/Oz" and lookup.leads_to(f"{at}/bad") is None
    n = len(asked)
    for url in ("https://example.org/x", f"http://{lookup.REDIRECT}/ok", f"https://{lookup.REDIRECT}:81/ok", f"https://{lookup.REDIRECT}@evil.example/ok"):
        assert lookup.leads_to(url) is None
    assert len(asked) == n


# --------------------------------------------------------------------------- the parts
@pytest.mark.parametrize("asked", [None, [], ["short"], ["x" * 301], ["What happens in Oz?"] * 4, [7], "sk-ant-" + "a1B2" * 20])
def test_a_question_that_cannot_be_asked(asked):
    with pytest.raises(ValueError):
        lookup.questions_of(asked)


def test_the_last_line_that_says_sources_begins_the_list():
    text, named = lookup.split("The sources differ.\nSources:\nnot these\n**Sources:**\n1. [One](https://a.example/x)\nTwo | https://b.example/y\nno address")
    assert text == "The sources differ.\nSources:\nnot these" and [u for _, u in named] == ["https://a.example/x", "https://b.example/y"]
    assert lookup.split("No list here.") == ("No list here.", [])


def test_only_what_has_the_form_is_kept():
    bad = {"question": "q", "by": "x", "text": "t", "sources": [{"title": "a", "url": "javascript:alert(1)"}, {"title": "b", "url": "file:///c:/x"}, "x", {"url": "https://a.example"}]}
    assert lookup.kept([bad, 7, {"by": "x"}]) == [{**bad, "sources": []}] and lookup.kept({"a": 1}) == []


def test_a_program_that_runs_on_is_stopped(tmp_path, monkeypatch):
    monkeypatch.setattr(lookup, "LIMIT_S", 1)
    tool = touch(tmp_path / "slow.py", "import time\ntime.sleep(60)\n")
    assert lookup.one({"by": "claude", "cmd": [sys.executable, str(tool)]}, ORDER[0])["why"] == lookup.SLOW


def test_the_time_limits_stand_inside_one_another():
    assert lookup.LIMIT_S < fp_mcp.LOOK_UP_S < gemini_turn.TOOL_S


def test_a_file_that_does_not_read_as_what_was_looked_up_is_refused(desk, capsys):  # noqa: F811
    bad = touch(desk.tmp / "bad.json", "[1]")
    idea = touch(desk.alpha / "i.md", "# x\n")
    before = json.dumps(read_world(desk.alpha), default=str)
    assert fp.main(["art", str(desk.alpha), "film:f01", "story", "add", str(idea), "--looked-up", str(bad)]) == 1
    assert json.dumps(read_world(desk.alpha), default=str) == before


@pytest.mark.parametrize("url, is_one", [
    ("https://example.org/oz?id=4", True), ("http://example.org:8080/x", True), ("https://b\u00fccher.example/x", True),
    ("https://a.org:99999/", False), ("https://example.org:abc/x", False), ("https://%s/path", False), ("https://[bad/x", False), ("https://\u2026/x", False)])
def test_an_address_that_no_browser_opens_is_no_source(url, is_one):
    assert lookup.is_page(url) is is_one
    assert len(lookup.kept([{"question": ORDER[0], "by": "Claude", "text": "x", "sources": [{"title": "t", "url": url}]}])[0]["sources"]) == is_one


def test_a_malformed_address_in_what_was_found_costs_that_address_and_not_the_answer(tmp_path):
    """One stands in what the searcher read (a cut IPv6 address) and three among the sources it names, one of them with no title."""
    seen = "https://example.org/oz and http://[::1]:8000/x and https://a.org:99999/"
    told = "The bucket.\n\nSources:\nChapter 12 | https://example.org/oz\nhttps://[bad/x\nPC | http://[::1]:8000/x\nPort | https://a.org:99999/"
    stub = touch(tmp_path / "searcher.py", "import json, sys\nsys.stdin.buffer.read()\n" + "".join(f"print(json.dumps({x!r}))\n" for x in (
        {"type": "user", "message": {"content": [{"type": "tool_result", "content": seen}]}}, {"type": "result", "is_error": False, "result": told})))
    got = lookup.one({"by": "claude", "cmd": [sys.executable, str(stub)]}, ORDER[0])
    assert got == {"question": ORDER[0], "by": "Claude", "text": "The bucket.", "sources": [{"title": "Chapter 12", "url": "https://example.org/oz"}]}
    assert lookup.leads_to("https://[bad/x") is None


# --------------------------------------------------------------------------- the page
@NODE
def test_a_malformed_address_is_shown_as_it_is_and_breaks_no_page(page):  # noqa: F811
    got = page("""
      const { lookedUp, lookedUpList } = await import('./js/lookedup.js');
      const rows = [{ question: 'Who is there?', by: 'Claude', sources: [{ title: 'Broken', url: 'https://a.org:99999/' }, { title: 'Whole', url: 'https://www.example.org/oz' }] }];
      out({ line: text(lookedUp(rows)), list: text(lookedUpList(rows)) });
    """)
    for x in got.values():
        assert "Broken" in x and "https://a.org:99999/" in x and "Whole" in x and "example.org" in x


@NODE
def test_the_reply_shows_the_questions_and_pages_and_says_when_there_are_none(page):  # noqa: F811
    got = page("""
      const { lookedUp, lookedUpList } = await import('./js/lookedup.js');
      const sources = [{ title: 'Chapter 12', url: 'https://www.example.org/oz' }];
      const rows = [{ question: 'Who is there?', by: 'Claude', text: 'Dorothy', sources }, { question: 'Who says it?', by: 'Claude', text: 'Nobody', sources: [] }];
      const el = lookedUp(rows), link = el.querySelector('a');
      const failed = lookedUp([{ question: 'What?', by: 'Claude', why: 'Claude is signed out on this PC.' }]);
      out({ none: lookedUp(undefined), nothing: text(lookedUp([])), all: text(el), href: link.href || link.getAttribute('href'), rel: link.rel || link.getAttribute('rel'),
            failed: text(failed), beside: text(lookedUpList([{ question: 'Who is there?', by: 'Claude', sources }])) });
    """)
    assert got["none"] is None and got["nothing"] == "Nothing was looked up online for this."
    assert "Looked up online by Claude: 1 page" in got["all"] and "No page could be confirmed" in got["all"]
    assert got["href"] == "https://www.example.org/oz" and "noopener" in got["rel"]
    assert "signed out" in got["failed"] and "example.org" in got["beside"] and "What was found" not in got["beside"]
