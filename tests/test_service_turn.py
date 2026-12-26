"""A conversation answered by a model that is a service (desk/service_turn.py and server.py's half), the whole way: the page's message,
agent_turn as a program of its own, a stand-in service on this PC, the events, the thread and the ledger. And the page's settings of
who answers."""
from __future__ import annotations

import json
import time

import pytest

from test_gemini_turn import SAME, G, desk, js, needs_node, opinion, said, thread  # noqa: F401  (desk is a fixture)
from test_consistency import add_script, row, source, view
from test_wires import Service
from world_file import read_world

import service_turn
from film_production.core import assistant, assistants

PAGE = lambda d: {**SAME(d), "Sec-Fetch-Site": "same-origin"}  # noqa: E731


def words(*parts) -> list:
    return [{"choices": [{"index": 0, "delta": {"content": x}}]} for x in parts] + [{"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}, "[DONE]"]


def calls(name, **given) -> list:
    return [{"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "id": "c1", "type": "function", "function": {
        "name": name, "arguments": json.dumps(given)}}]}}]}, {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}, "[DONE]"]


@pytest.fixture
def house(desk, tmp_path, monkeypatch):
    """The desk with "Your model server" set up as the one that answers, at a stand-in; .service is it."""
    s = Service()
    monkeypatch.setenv("BARSHEET_LOCAL", str(tmp_path / "local.json"))
    monkeypatch.setattr(assistant, "KEYS", tmp_path / "keys")
    service_turn._known.clear()
    assistants.set_up("other", {"url": s.url, "model": "m-1", "name": "House"})
    assistants.set_default("other")
    desk.service = s
    yield desk
    s.httpd.shutdown()
    s.httpd.server_close()


def talk(d, message="hello", **body):
    return d.sse({"project": "alpha", "thread": "project", "mode": "do", "message": message, **body})


# --------------------------------------------------------------------------- a turn
def test_the_one_this_pc_names_answers_works_and_signs(house):
    house.service.answers = [calls("fp", args=["flag", "alpha", "add", "--item", "project", "--text", "The door is blue"]), words("It is ", "flagged.")]
    status, events = talk(house, "flag the door")
    assert status == 200 and events[-1]["type"] == "done" and events[-1]["ok"], events
    assert said(events) == "It is flagged." and [e["name"] for e in events if e["type"] == "tool"] == ["mcp__desk__fp"]
    asked, reply = thread(house)["turns"]
    assert (reply["role"], reply["model"], reply["text"], reply["ended"]) == ("other", "other:m-1", "It is flagged.", "done")
    data = read_world(house.alpha)
    assert [f["by"] for f in data["flags"]] == ["other"] and data["log"][-1]["by"] == "other"
    first = house.service.asked[0][1]
    assert first["messages"][0]["role"] == "system" and "You are House, the assistant of this desk" in first["messages"][0]["content"]
    assert first["messages"][-1] == {"role": "user", "content": "flag the door"}
    assert {t["function"]["name"] for t in first["tools"]} == {"Read", "Glob", "Grep", "Edit", "Write", "fp", "learnings", "beats_check"}


def test_the_talk_so_far_goes_along_in_turn(house):
    house.service.answers = [words("One."), words("Two.")]
    talk(house, "first")
    talk(house, "second", mode="ask")
    sent = house.service.asked[1][1]["messages"][1:]
    assert [(m["role"], m["content"]) for m in sent[-3:]] == [("user", "first"), ("assistant", "One."), ("user", "second")]


def test_no_two_of_one_side_stand_in_a_row():
    turns = [{"role": r, "text": t, "type": "turn"} for r, t in (("claude", "lost"), ("director", "a"), ("director", "b"), ("gemini", "c"), ("openai", "d"))]
    assert service_turn.talk(turns, "e") == [{"role": "user", "text": "a\n\nb"}, {"role": "assistant", "text": "c\n\nd"}, {"role": "user", "text": "e"}]


def test_what_was_asked_and_stopped_is_not_asked_again():
    turns = [{"role": "director", "text": "a", "type": "turn"}, {"role": "gemini", "text": "", "ended": "stopped", "type": "turn"},
             {"role": "director", "text": "b", "type": "turn"}, {"role": "gemini", "text": "half", "ended": "error", "type": "turn"}]
    assert [x["text"] for x in service_turn.talk(turns, "c")] == ["a", service_turn.CUT["stopped"], "b", f"half\n{service_turn.CUT['error']}", "c"]


def test_a_refusal_is_said_in_a_sentence_and_kept(house):
    house.service.answers = [(401, '{"error": {"message": "bad key sk-abc"}}')]
    status, events = talk(house)
    assert status == 200 and events[-1]["ok"] is False and "key" in events[-1]["problem"] and "sk-abc" not in json.dumps(events)
    turn = thread(house)["turns"][-1]
    assert turn["ended"] == "error" and turn["problem"] == events[-1]["problem"]


def test_one_that_is_not_set_up_is_refused_before_a_line_is_written(house):
    status, (e,) = talk(house, model="openai")
    assert status == 503 and e["error"] == "GPT is not set up on this PC: it needs a key." and thread(house)["turns"] == []
    assert talk(house, model="nobody")[0] == 400 and talk(house, model="claude:x")[0] == 400


def test_a_model_without_tools_answers_from_text_and_does_nothing_else(house):
    assistants.set_up("ollama", {"url": house.service.url, "model": "small"})
    house.service.answers = [{"capabilities": ["completion"], "model_info": {"x.context_length": 8192}}]
    status, (e,) = talk(house, model="ollama")
    assert status == 409 and e["error"] == "small cannot use tools, so it answers Ask and Check only. Choose another model for the rest."
    assert thread(house)["turns"] == []
    house.service.answers = [{"capabilities": ["completion"], "model_info": {"x.context_length": 8192}},
                             [{"message": {"content": "A door."}, "done": False}, {"message": {"content": ""}, "done": True, "done_reason": "stop"}]]
    status, events = talk(house, "what is it about?", model="ollama", mode="ask")
    assert status == 200 and said(events) == "A door.", events
    path, body, _ = house.service.asked[-1]
    assert path == "/api/chat" and "tools" not in body and body["messages"][-1]["content"].endswith("what is it about?")
    assert any(x.startswith("sent ") for x in thread(house)["turns"][-1]["tools"])


def test_a_key_in_a_message_leaves_this_pc_for_nobody(house, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "x" * 20)
    status, (e,) = talk(house, "use sk-" + "a1b2" * 10, model="openai:gpt-x")
    assert status == 400 and "OpenAI" in e["error"] and thread(house)["turns"] == []


def test_stop_ends_it(house):
    def slow(_):
        time.sleep(8)
        return words("late")
    house.service.answers = [slow]
    began = time.monotonic()
    status, events = house.sse({"project": "alpha", "thread": "project", "mode": "do", "message": "x"},
                               lambda ev: ev["type"] == "session" and house.post("/api/claude/stop", {"project": "alpha"}))
    assert status == 200 and time.monotonic() - began < 7 and thread(house)["turns"][-1]["ended"] == "stopped"


def test_opinions_go_both_ways(house):
    house.service.answers = [words("Mine."), words("I disagree.")]
    talk(house)
    status, events = opinion(house, thread(house)["turns"][-1]["at"])
    assert status == 200 and events[-1]["ok"], events
    (o,) = thread(house)["turns"][-1]["opinions"]
    assert o["role"] == "claude"
    talk(house, "again", model="claude")
    status, events = opinion(house, thread(house)["turns"][-1]["at"], model="other")
    (o,) = thread(house)["turns"][-1]["opinions"]
    assert (o["role"], o["text"]) == ("other", "I disagree.")
    assert {t["function"]["name"] for t in house.service.asked[-1][1]["tools"]} & {"Edit", "Write"} == set()


def test_a_world_is_read_for_contradictions_without_gemini(house, monkeypatch):
    add_script(house)
    monkeypatch.setattr(G, "tool", lambda paid: None)
    at = source(house, "Script of")
    house.service.answers = [words(json.dumps({"contradictions": [row(a=at, qa="Ann is ten", b=at, qb="She opens the door")]}))]
    status, events = house.sse({"project": "alpha", "thread": "project", "mode": "check"})
    assert status == 200 and events[-1]["ok"], events
    last = view(house)["last"]
    assert last["by"] == "House" and len(last["rows"]) == 1 and "tools" not in house.service.asked[-1][1]
    assert house.post("/api/projects/alpha/set", {"op": "check.flag", "at": last["at"], "n": 1}, headers=SAME(house))[0] == 200
    assert read_world(house.alpha)["flags"][-1]["by"] == "other" and view(house)["last"]["rows"][0]["flag"]


# --------------------------------------------------------------------------- the page's settings
def test_who_answers_is_set_on_the_page_and_a_key_is_never_said_back(house, tmp_path):
    key = "k-" + "q7w8" * 8
    status, d, _ = house.post("/api/assistants/key", {"who": "openai", "key": key}, headers=PAGE(house))
    of = lambda d, who: next(a for a in d["assistants"] if a["id"] == who)  # noqa: E731
    assert status == 200 and of(d, "openai")["key"] and key not in json.dumps(d) and (tmp_path / "keys/openai_key.txt").read_text() == key
    assert of(d, "openai")["why"].endswith("choose one of its models.") and of(d, "openai")["why_named"] is None
    d = house.post("/api/assistants/set", {"who": "openai", "model": "gpt-x"}, headers=PAGE(house))[1]
    assert of(d, "openai")["why"] is None and d["answers"] == "other"
    d = house.post("/api/assistants/default", {"model": "openai"}, headers=PAGE(house))[1]
    assert (d["default"], d["answers"]) == ("openai", "openai")
    d = house.post("/api/assistants/default", {"model": ""}, headers=PAGE(house))[1]
    assert (d["default"], d["answers"]) == ("", "claude")
    house.post("/api/assistants/key", {"who": "openai", "key": ""}, headers=PAGE(house))
    assert not (tmp_path / "keys/openai_key.txt").exists()
    assert key not in (tmp_path / "local.json").read_text()
    health = house.get("/api/health")[1]
    assert health["answers"] == "claude" and [a["id"] for a in health["assistants"]] == list(assistants.ASSISTANTS)


@pytest.mark.parametrize("what,body,status", [
    ("default", {"model": "nobody"}, 400), ("default", {"model": "gemini:--x"}, 400), ("set", {"who": "openai", "url": "https://evil.example"}, 400),
    ("set", {"who": "other", "url": "http://evil.example"}, 400), ("set", {"who": "nobody", "model": "x"}, 400), ("set", {"who": "other", "key": "x"}, 400),
    ("key", {"who": "claude", "key": "abcdefghijk"}, 400), ("key", {"who": "openai", "key": "two words here"}, 400), ("key", {"who": "openai"}, 404), ("x", {}, 404)])
def test_a_setting_that_cannot_be_is_refused(house, what, body, status):
    assert house.post(f"/api/assistants/{what}", body, headers=PAGE(house))[0] == status


def test_only_the_desks_own_page_sets_who_answers(house):
    assert house.post("/api/assistants/default", {"model": "claude"}, headers=SAME(house))[0] == 403
    assert house.post("/api/assistants/default", {"model": "claude"}, headers={**PAGE(house), "Sec-Fetch-Site": "cross-site"})[0] == 403
    assert assistants.default().id == "other"


def test_a_service_is_asked_for_its_models(house):
    house.service.answers = [{"data": [{"id": "m-1"}, {"id": "m-2"}]}, (500, "boom at C:\\secret")]
    d = house.get("/api/assistants/models?who=other")[1]
    assert [m["id"] for m in d["models"]] == ["m-1", "m-2"] and d["why"] is None
    d = house.get("/api/assistants/models?who=other")[1]
    assert d["models"] == [] and d["why"] and "secret" not in d["why"]
    assert house.get("/api/assistants/models?who=nobody")[0] == 404


# --------------------------------------------------------------------------- the page's own rules (static/js/models.js)
@needs_node
def test_the_page_offers_what_is_set_up_and_names_who_answers(house):
    d = service_turn.view(house.app)
    on = lambda expr: js(f"(setAssistants({json.dumps(d)}), {expr})")  # noqa: E731
    assert on("groups().map((g) => g.id)") == ["claude", "gemini", "google-claude", "other"]
    assert on("groups({ not: 'claude' }).map((g) => g.id)") == ["gemini", "google-claude", "other"]
    assert on("groups({ only: 'openai' }).map((g) => g.id)") == ["openai"] and on("nobody()") is False
    assert on("[ai(), modelName(''), whoOf('claude-opus-5-6'), modelName('claude')]") == ["House", "House (m-1)", "Claude", "Claude, account default"]
    assert on("[destination(''), destination('opus'), destination('ollama:gpt-oss:120b-cloud')]") == [None, "Anthropic", "Ollama's own machines"]
    asks = lambda **k: on(f"answering({json.dumps({'choice': None, 'models': {'script': 'openai', 'shoot': 'opus'}, 'step': 'script', **k})})")  # noqa: E731
    assert (asks(), asks(step="shoot"), asks(choice="gemini")) == ("", "opus", "gemini")
    assert on("[otherThan('claude'), otherThan('other'), writerOf('other'), writerOf('director'), writerOf('x')]") == ["other", "claude", "House", "You", ""]


@needs_node
def test_words_begun_for_one_company_do_not_go_to_another_because_the_page_changed():
    assert js("[goesTo('', 'gemini'), goesTo('gemini', ''), goesTo('opus', 'fable'), goesTo(null, 'gemini'), goesTo('gemini', 'gemini')]") == [
        "", "gemini", "fable", "gemini", "gemini"]
    assert js("switched('', 'gemini', 'Script')").endswith("choose Gemini in the list to send it to Google.")


def test_the_newest_reply_goes_whole_and_a_key_stays_here():
    long = "a" * 9000 + "\nPROPOSED CHANGE\nPaint it red."
    turns = [{"role": r, "text": t, "type": "turn"} for r, t in (("director", "one"), ("openai", "b" * 9000), ("director", "two"), ("openai", long))]
    sent = service_turn.talk(turns, "yes")
    assert sent[-2]["text"] == long and len(sent[1]["text"]) < 4100
    turns[0]["text"] = "it is sk-" + "a1b2" * 10
    assert "sk-" not in json.dumps(service_turn.talk(turns, "yes", away=True)) and "sk-" in json.dumps(service_turn.talk(turns, "yes"))


def test_claude_carries_out_what_another_proposed(house):
    house.service.answers = [words("Because.\n\nPROPOSED CHANGE\nPaint the door red.")]
    talk(house, "what about the door")
    assert thread(house)["proposal"]
    status, events = talk(house, "Apply the proposed change.", mode="apply", model="claude")
    assert status == 200 and events[-1]["ok"], events
    sent = json.JSONDecoder().raw_decode(said(events), len("Hello "))[0]["stdin"]
    assert sent.startswith("Apply the proposed change.") and "Paint the door red." in sent and "Another assistant proposed" in sent


def test_a_model_that_ollama_runs_elsewhere_is_not_said_to_stay_here(house, monkeypatch):
    monkeypatch.setattr(service_turn, "about", lambda c, m: assistant.Model(m, tools=True, away=True))
    status, answer = talk(house)
    assert status == 400 and "Ollama's own machines" in str(answer) and house.service.asked == []


@needs_node
def test_words_for_this_pc_never_go_to_a_company_by_themselves(house):
    assistants.set_default("claude")
    on = lambda expr: js(f"(setAssistants({json.dumps(service_turn.view(house.app))}), {expr})")  # noqa: E731
    assert on("[goesTo('other', ''), goesTo('other', 'opus'), goesTo('opus', 'other')]") == ["other", "other", "other"]
    assert "own machines" in on("costWords('ollama:Big:120B-Cloud')")


def test_thinking_is_told_once_not_for_every_word():
    t = service_turn.Translator("other", "other:m", lambda tool, given: "Reading", "Thinking")
    said_ = [e for x in ({"is": "begun"}, *[{"is": "thinking"}] * 5, {"is": "call", "name": "fp", "input": {}}, {"is": "answered"},
                         *[{"is": "thinking"}] * 5, {"is": "text", "delta": "Hi"}, {"is": "thinking"})
             for e in t.feed(json.dumps(x).encode())]
    assert [e["type"] for e in said_] == ["session", "doing", "tool", "doing", "text", "doing"]
