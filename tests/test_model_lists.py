"""The lists of models that fill themselves (desk/model_lists.py), what a model's name says (core/model_names.py), the efforts each
service's list tells of (core/wires.py), and what a turn is started with. The stand-ins of the desk's own tests; nothing real is asked."""
from __future__ import annotations

import json
import threading
import time

import pytest

from test_gemini_turn import desk, thread  # noqa: F401  (desk is a fixture)
from test_service_turn import house  # noqa: F401  (a fixture)
from test_wires import service, begun  # noqa: F401  (service is a fixture)

import model_lists
from film_production.core import assistants, model_names, wires
from film_production.core.assistant import EFFORTS, Model

named = assistants.named


@pytest.fixture(autouse=True)
def nobody_real(monkeypatch):
    """The desk's tests carry keys that are none (test_gemini_turn.py), and LM Studio may run on this PC: neither is asked."""
    ready = model_lists.Lists.ready
    monkeypatch.setattr(model_lists.Lists, "ready", lambda self: [who for who in ready(self) if who in ("claude", "gemini", "google-claude", "other")])


# --------------------------------------------------------------------------- names
@pytest.mark.parametrize("name, kind, number", [
    ("claude-opus-5-6", "claude-opus", (5, 6)), ("claude-haiku-4-5-20251001", "claude-haiku", (4, 5)), ("gpt-5.2-mini", "gpt-mini", (5, 2)),
    ("gpt-6-2026-03-04", "gpt", (6,)), ("o4-mini", "o-mini", (4,)), ("gemini-4-neon", "gemini-neon", (4,)), ("gemini-helium", "gemini-helium", ())])
def test_a_name_says_its_kind_and_its_number(name, kind, number):
    assert model_names.kind_of(name) == (kind, number)


def test_the_newest_of_each_kind_is_marked_and_can_be_followed():
    ids = ["gpt-5", "gpt-6", "gpt-6-2026-03-04", "gpt-5-mini", "o3"]
    got = {m.id: (m.older, m.newest_as) for m in model_names.marked(assistants.ASSISTANTS["openai"], [Model(i) for i in ids])}
    assert got == {"gpt-5": (True, ""), "gpt-6": (False, "~gpt"), "gpt-6-2026-03-04": (True, ""), "gpt-5-mini": (False, "~gpt-mini"), "o3": (False, "~o")}
    own = [Model("qwen-3"), Model("qwen-2")]
    assert model_names.marked(assistants.ASSISTANTS["ollama"], own) == own  # what its owner put there: none is older


def test_an_effort_a_model_does_not_take_becomes_the_nearest():
    assert [model_names.nearest(e, ("low", "medium", "high")) for e in ("max", "minimal", "medium", "")] == ["high", "low", "medium", ""]
    assert model_names.nearest("high", ()) == "" and model_names.nearest("medium", ("low", "high")) == "low"


@pytest.mark.parametrize("words, who, model, effort", [
    ("opus#high", "claude", "opus", "high"), ("claude#low", "claude", "", "low"), ("claude-opus-5-5", "claude", "claude-opus-5-5", ""),
    ("openai:gpt-6#xhigh", "openai", "gpt-6", "xhigh"), ("gemini:~gemini-neon", "gemini", "~gemini-neon", ""),
    ("gemini:gemini-4-neon-high", "gemini", "gemini-4-neon", "high")])  # the last as worlds had it before the two were kept apart
def test_a_choice_is_written_with_its_effort(words, who, model, effort):
    c = named(words)
    assert (c.id, c.model, c.effort) == (who, model, effort)
    assert named(str(c)) == c


@pytest.mark.parametrize("words", ["opus#loud", "openai:gpt-6#", "claude-opus-5-5; rm", "nobody:x", "openai:--x"])
def test_what_is_no_choice_is_refused(words):
    assert named(words) is None


# --------------------------------------------------------------------------- what each service says of effort, and how it is asked for
LISTED = [
    ("messages", {"data": [{"id": "c-1", "capabilities": {"effort": {"supported": True, "low": {"supported": True}, "high": {"supported": True}, "max": {"supported": False}, "xhigh": None}}},
                           {"id": "c-0", "lifecycle": "retired"}, {"id": "c-2"}]}, {"c-1": ("low", "high"), "c-2": ()}),
    ("responses", {"data": [{"id": "gpt-6"}, {"id": "gpt-5"}, {"id": "gpt-4.1"}, {"id": "o3"}]},
     {"gpt-6": ("low", "medium", "high", "xhigh"), "gpt-5": ("low", "medium", "high"), "gpt-4.1": (), "o3": ("low", "medium", "high")}),
    ("google", {"data": [{"id": "models/gemini-4-neon"}, {"id": "models/gemini-4-carbon"}, {"id": "models/gemini-2.0-flash"}]},
     {"gemini-4-neon": ("low", "medium", "high", "xhigh"), "gemini-4-carbon": ("low", "medium", "high"), "gemini-2.0-flash": ()}),
    ("openrouter", {"data": [{"id": "a/one", "reasoning": {"supported_efforts": ["high", "low", "none"], "default_effort": "low"}}, {"id": "a/all", "reasoning": {"supported_efforts": None}}, {"id": "a/no"}]},
     {"a/one": ("low", "high"), "a/all": EFFORTS, "a/no": ()}),
]


@pytest.mark.parametrize("kind, answer, efforts", LISTED, ids=[x[0] for x in LISTED])
def test_each_list_says_which_efforts_a_model_takes(service, kind, answer, efforts):  # noqa: F811
    service.answers = [answer]
    got = wires.WIRES[kind]("Stand-in", service.url, "k-123456789").models()
    assert {m.id.removeprefix("models/"): m.efforts for m in got} == efforts


@pytest.mark.parametrize("kind, said", [("messages", {"output_config": {"effort": "high"}}), ("responses", {"reasoning": {"effort": "high"}}),
                                        ("google", {"reasoning_effort": "high"}), ("openrouter", {"reasoning": {"effort": "high"}}),
                                        ("ollama", {"think": "high"})])
def test_an_effort_is_asked_for_in_the_service_s_own_words_and_only_when_chosen(service, kind, said):  # noqa: F811
    assert said.items() <= begun(kind, service, effort="high").body()[1].items()
    assert not set(said) & set(begun(kind, service).body()[1])


def test_an_effort_a_service_refuses_is_said_plainly(service):  # noqa: F811
    service.answers = [(400, json.dumps({"error": {"message": "Unsupported value: 'xhigh' is not supported with this model.", "param": "reasoning.effort"}}))]
    with pytest.raises(wires.Trouble) as e:
        begun("responses", service, effort="xhigh").step(lambda x: None, lambda: None)
    assert e.value.kind == "effort" and "does not take that effort" in str(e.value) and "Unsupported" not in str(e.value)


# --------------------------------------------------------------------------- the desk's lists
def test_every_assistant_that_is_set_up_lists_its_models_and_the_answer_is_kept(desk):  # noqa: F811
    assert desk.app.lists.view()["claude"]["models"] == []  # nothing is asked before someone wants it
    got = desk.get("/api/assistants/models")[1]
    assert set(got) == {"claude", "gemini", "google-claude"} and all(x["why"] is None and not x["old"] for x in got.values())
    claude = {m["id"]: m for m in got["claude"]["models"]}
    assert claude["claude-opus-5-6"]["newest_as"] == "opus" and claude["claude-opus-5-5"]["older"] and "efforts" not in claude["claude-haiku-4-5-20251001"]
    kept = desk.app.lists.file.read_text(encoding="utf-8")
    assert "someone" not in kept  # the account in Claude Code's answer goes nowhere
    assert model_lists.Lists(desk.app, desk.app.lists.file).view() == desk.app.lists.view()
    assert desk.get("/api/assistants")[1]["lists"] == json.loads(json.dumps(got))


def test_a_list_is_asked_again_when_it_is_a_day_old_or_on_refresh(desk, monkeypatch):  # noqa: F811
    lists, asked = desk.app.lists, []
    monkeypatch.setattr(lists, "ask", asked.append)
    lists.kept = {who: {"at": time.time() - age, "url": assistants.url_of(assistants.ASSISTANTS[who]), "models": [Model("x")]} for who, age in (("claude", 3600), ("gemini", 90000), ("google-claude", 3600))}
    desk.get("/api/assistants/models")
    assert asked == ["gemini"]
    desk.get("/api/assistants/models?now=1")
    assert sorted(asked[1:]) == ["claude", "gemini", "google-claude"]


def test_one_that_does_not_answer_keeps_its_last_list_and_is_not_asked_at_once_again(house):  # noqa: F811
    house.service.answers = [{"data": [{"id": "m-1"}]}, (500, "Traceback: secret"), {"data": [{"id": "m-2"}]}]
    lists = house.app.lists
    lists.ask("other")
    got = house.get("/api/assistants/models?now=1")[1]["other"]
    assert [m["id"] for m in got["models"]] == ["m-1"] and got["at"] and got["why"] and "secret" not in got["why"]
    n = len(house.service.asked)
    lists.refresh()
    assert len(house.service.asked) == n
    lists.forget("other")  # another key or address: the old list says nothing
    assert lists.of("other") is None


def test_the_newest_of_a_kind_becomes_the_exact_model_when_a_turn_starts(desk):  # noqa: F811
    settle = lambda words: str(desk.app.lists.settle(named(words)))  # noqa: E731
    assert settle("gemini:~gemini-neon#high") == "gemini:gemini-9-neon#high"
    assert settle("gemini:gemini-9-neon") == "gemini:gemini-9-neon#low"  # its program has no model without an effort: the list's own
    assert settle("gemini:gemini-9-neon#max") == "gemini:gemini-9-neon#high"
    assert settle("opus#high") == "opus#high" and settle("claude") == "claude"  # Claude Code knows its newest


@pytest.mark.parametrize("words", ["gemini:gemini-7-neon", "gemini:~gemini-iron", "gemini:claude-opus-8", "google-claude:gemini-9-neon"])
def test_a_model_that_is_no_longer_offered_is_said_and_nobody_answers_for_it(desk, words):  # noqa: F811
    status, body = desk.sse({"project": "alpha", "mode": "do", "message": "hello", "model": words})
    assert status == 409 and "no longer offers" in json.dumps(body)


def test_claude_code_is_asked_for_a_model_its_list_does_not_show(desk):  # noqa: F811
    assert desk.app.lists.ask("claude") and str(desk.app.lists.settle(named("claude-opus-4-1#high"))) == "claude-opus-4-1#high"


def test_a_model_with_more_room_is_the_same_and_the_account_s_own_fills_a_gap(monkeypatch):
    rows = [{"value": "default", "resolvedModel": "claude-opus-5-6[1m]", "displayName": "Default"},
            {"value": "sonnet[1m]", "resolvedModel": "claude-sonnet-5-6[1m]", "displayName": "Sonnet 5.6 (1M context)"},
            {"value": "claude-sonnet-5-6", "resolvedModel": "claude-sonnet-5-6", "displayName": "Sonnet 5.6"}, "odd", {"value": None}]
    said = json.dumps({"type": "control_response", "response": {"response": {"models": rows}}}).encode()
    monkeypatch.setattr(model_lists.subprocess, "run", lambda *a, **k: type("Got", (), {"stdout": said})())
    assert [(m.id, m.name, m.newest_as) for m in model_lists.claude_models(["claude"], {})] == [
        ("claude-sonnet-5-6", "Claude Sonnet 5.6", "sonnet"), ("claude-opus-5-6", "", "opus")]


def test_an_answer_to_the_key_before_is_not_kept(house):  # noqa: F811
    lists = house.app.lists

    def answer(body):
        lists.forget("other")  # the key is replaced while the service still answers
        return {"data": [{"id": "m-old"}]}
    house.service.answers = [answer]
    lists.ask("other")
    assert lists.of("other") is None


def test_a_turn_does_not_wait_for_an_old_list(desk, monkeypatch):  # noqa: F811
    lists, asked = desk.app.lists, threading.Event()
    lists.ask("gemini")
    lists.kept["gemini"]["at"] -= 2 * 86400

    def slow(who):
        asked.set()
        time.sleep(3)
    monkeypatch.setattr(lists, "ask", slow)
    t = time.monotonic()
    assert str(lists.settle(named("gemini:~gemini-neon#high"))) == "gemini:gemini-9-neon#high" and time.monotonic() - t < 2
    assert asked.wait(5)


def test_an_exact_name_goes_through_when_no_list_can_be_had(desk, monkeypatch):  # noqa: F811
    def away(who):
        raise wires.Trouble("away", "It does not answer.")
    monkeypatch.setattr(desk.app.lists, "ask", away)
    assert str(desk.app.lists.settle(named("claude-opus-5-6#max"))) == "claude-opus-5-6#max"
    with pytest.raises(wires.Trouble):
        desk.app.lists.settle(named("gemini:~gemini-neon"))


def test_claude_code_is_started_with_the_model_and_the_effort(desk):  # noqa: F811
    at = lambda cmd, flag: cmd[cmd.index(flag) + 1] if flag in cmd else None  # noqa: E731
    for words, model, effort in (("opus#high", "opus", "high"), ("claude#max", "default", "max"), ("claude-opus-5-5", "claude-opus-5-5", None)):
        cmd = desk.app.claude_command("alpha", None, words, {}, read_only=True)
        assert (at(cmd, "--model"), at(cmd, "--effort")) == (model, effort)
