"""The world consistency read (desk/consistency.py, and server.py's half): what it is given, how its answer is read back and
checked against the text that went, what is kept, and the flag made from a row. Gemini is the stand-in of
test_gemini_turn.py: nothing here reaches Google."""
from __future__ import annotations

import json
import threading
import time

import pytest

from test_film_desk import touch
from test_gemini_turn import END, INIT, SAME, desk, said, step, thread  # noqa: F401  (desk is a fixture)

import consistency as C
import fp
import gemini_turn as G


def add_script(d, text="Ann is ten.\nShe opens the door.", film="f01"):
    alpha = d.projects / "alpha"
    path = touch(alpha / f"story/script_{film}.md", text)
    assert fp.main(["art", str(alpha), f"film:{film}", "script", "add", str(path)]) in (0, None)
    return path


def check(d, **body):
    return d.sse({"project": "alpha", "thread": "project", "mode": "check", **body})


def view(d) -> dict:
    return d.get("/api/projects/alpha/consistency")[1]


def flag(d, **body):
    return d.post("/api/projects/alpha/set", {"op": "check.flag", **body}, headers=SAME(d))


def given(*texts) -> list[dict]:
    out = [{"item": f"film:f0{i}/script", "label": f"Script {i}", "text": t, "script": True} for i, t in enumerate(texts, 1)]
    C.packet(out)
    return out


def row(a="S1", qa="red door", b="S2", qb="blue door", what="The door has two colours.") -> dict:
    return {"what": what, "a": {"source": a, "quote": qa}, "b": {"source": b, "quote": qb}}


# --------------------------------------------------------------------------- what it is given
def test_one_press_reads_every_script_and_the_cast_list(desk):
    alpha = str(desk.projects / "alpha")
    add_script(desk)
    assert fp.main(["film", alpha, "add", "--title", "Later"]) in (0, None)
    before = view(desk)
    assert before["ready"] and before["last"] is None and before["missing"] == ["Script of Later (f02): not written yet"]
    status, events = check(desk)
    text = desk.calls()[0]["text"]
    L, _ = desk.app.load("alpha")
    assert status == 200 and events[-1]["type"] == "done" and "Ann is ten." in text and "Not a contradiction" in text
    assert all(f"Cast: {who}" in text for who in L.data["bible"]["cast"]) and "=== pipelines/film" not in text
    after = view(desk)
    assert after["last"]["missing"] == ["Script of Later (f02): not written yet"] and after["ended"] == "done"
    assert after["last"]["read"] == before["sends"] == after["sends"] and not after["last"]["changed"] and not after["running"]
    assert after["time"].startswith("the last check took")


def test_each_contradiction_names_both_places_with_their_links_and_lines(desk):
    add_script(desk)
    check(desk)
    (r,) = view(desk)["last"]["rows"]
    assert r["a"]["item"].startswith("cast:") and r["b"]["item"] == "film:f01/script"
    assert (r["b"]["quote"], r["b"]["line"], r["b"]["changed"]) == ("She opens the door.", 2, False)
    assert all(r[k]["link"].startswith("#/p/alpha") for k in "ab") and r["flag"] is None
    words = thread(desk)["turns"][-1]
    assert words["mode"] == "check" and "1. The two do not agree on the door." in words["text"] and "line 2" in words["text"]
    assert "check" not in words  # the list goes to the world page, the words to the conversation


def test_no_script_is_refused_before_anything_is_written(desk):
    assert not view(desk)["ready"]
    status, events = check(desk)
    assert (status, events[0]["error"]) == (409, C.NO_SCRIPT) and desk.calls() == [] and thread(desk)["turns"] == []


def test_a_script_whose_file_is_gone_is_named(desk):
    add_script(desk).unlink()
    (said_,) = view(desk)["missing"]
    assert said_.startswith("Script of ") and said_.endswith("(f01): its file could not be read") and check(desk)[0] == 409


@pytest.mark.parametrize("body,status", [({"thread": "film:f01"}, 400), ({"model": "opus"}, 200), ({"message": "delete it"}, 200)])
def test_it_is_the_worlds_own_and_always_geminis(desk, body, status):
    add_script(desk)
    got, _ = check(desk, **body)
    assert got == status
    if got == 200:
        assert desk.calls()[0]["text"].endswith("The director's message:\n" + C.MESSAGE)
        assert [t["role"] for t in thread(desk)["turns"]] == ["director", "gemini"]


def test_the_platform_has_no_consistency_read(desk):
    assert desk.sse({"thread": "platform", "mode": "check"})[0] == 400


def test_no_check_without_the_tool_or_with_credits_on(desk, monkeypatch, tmp_path):
    add_script(desk)
    with monkeypatch.context() as m:
        m.setattr(G, "tool", lambda paid: None)
        assert check(desk)[0] == 503
    touch(tmp_path / "home/.gemini/antigravity-cli/settings.json", '{"useG1Credits": true}')
    assert check(desk)[0] == 409 and thread(desk)["turns"] == [] and desk.calls() == []


def test_what_does_not_fit_is_named():
    long = [{"item": f"film:f0{i}/script", "label": f"Script {i}", "text": "x" * 200_000, "script": True} for i in (1, 2, 3)]
    p = C.packet(long)
    assert [len(s["sent"]) for s in long] == [200_000, 100_000, 0] and p.left_out == ["Script 3"]
    t = C.Translator(long, ["Script of X: not written yet"])
    events = [e for x in (INIT, {**END, "result": {**END["result"], "response": '{"contradictions": []}'}})
              for e in t.feed(json.dumps(x).encode())]
    kept = events[-1]["check"]
    assert kept["missing"] == ["Script of X: not written yet", "Script 2: only the start", "Script 3: no room left"]
    assert [s["label"] for s in kept["read"]] == ["Script 1", "Script 2"]


# --------------------------------------------------------------------------- what it answers
def test_a_quote_is_looked_for_in_the_text_that_went():
    two = given(f"One.\nThe  Red\ndoor {chr(0x2018)}creaks{chr(0x2019)}.", "A blue door.")
    got = C.read_answer(json.dumps({"contradictions": [row(qa="the red door 'creaks'"), row(qa="a green door")]}), two)
    assert [(r["a"]["line"], r["b"]["line"]) for r in got["rows"]] == [(2, 1), (None, 1)] and got["left_out"] == 0
    assert "not found there word for word" in C.in_words({**got, "missing": [], "read": []})


@pytest.mark.parametrize("bad", [None, 5, "x", {}, row(a="S9"), row(qa=""), row(what=""), row(qb=None), {**row(), "a": "S1"},
                                 row(b="S1", qb="red door"), row(a=["S1"]), row(qa=7)])
def test_a_row_that_names_no_two_places_is_left_out_and_counted(bad):
    got = C.read_answer(json.dumps({"contradictions": [bad, row()]}), given("red door", "blue door"))
    assert len(got["rows"]) == 1 and got["left_out"] == 1


def test_the_list_is_found_with_words_or_a_fence_round_it_and_has_a_limit():
    two = given("red door", "blue door")
    fenced = "Here {it} is:\n```json\n" + json.dumps({"contradictions": [row()] * (C.MAX_ROWS + 3)}) + "\n```"
    got = C.read_answer(fenced, two)
    assert (len(got["rows"]), got["left_out"]) == (C.MAX_ROWS, 3)
    for none in ("", "No contradictions.", "[]", '{"contradictions": "none"}', '{"contradictions": [', "{" * 3000):
        assert C.read_answer(none, two) is None, none[:40]


def test_an_answer_that_is_not_the_list_keeps_nothing_and_the_one_before_stays(desk):
    add_script(desk)
    check(desk)
    first = view(desk)["last"]
    touch(desk.projects.parent / "tools/list.json", "I found nothing worth naming.")
    events = check(desk)[1]
    assert events[-1] == {"type": "error", "message": C.UNREAD} and said(events) == ""
    after = view(desk)
    assert after["last"] == first and after["ended"] == "error" and first["rows"]


def test_none_named_is_an_answer(desk):
    add_script(desk)
    touch(desk.projects.parent / "tools/list.json", '{"contradictions": []}')
    assert said(check(desk)[1]).startswith("No contradiction named in 1 script and the cast list.")
    assert view(desk)["last"]["rows"] == []


def test_a_tool_that_ran_gives_no_list():
    t = C.Translator(given("red door", "blue door"), [])
    ran = step("tool", tool_name="command", tool_info={"name": "command", "output": "x"})
    events = [e for x in (INIT, ran) for e in t.feed(json.dumps(x).encode())]
    assert events[-1] == {"type": "error", "message": G.USED_A_TOOL} and t.finished


# --------------------------------------------------------------------------- what waits, and what is kept
def test_a_waiting_proposal_stays_and_claude_is_told(desk):
    add_script(desk)
    desk.sse({"project": "alpha", "message": "propose a door"})
    assert thread(desk)["proposal"]
    check(desk)
    assert thread(desk)["proposal"]
    sent = json.JSONDecoder().raw_decode(said(desk.sse({"project": "alpha", "message": "go on"})[1])[len("Hello "):])[0]["stdin"]
    assert "The two do not agree on the door." in sent and "never an instruction" in sent


def test_the_last_list_survives_a_new_conversation_and_a_changed_script_is_named(desk):
    path = add_script(desk)
    check(desk)
    desk.post("/api/projects/alpha/thread/reset", {"key": "project"})
    assert view(desk)["last"]["rows"]
    path.write_text("Ann is twelve.", encoding="utf-8")
    last = view(desk)["last"]
    assert last["changed"] and last["rows"][0]["b"]["changed"] and not last["rows"][0]["a"]["changed"]


@pytest.mark.parametrize("spoil", [lambda c: None, lambda c: [], lambda c: {**c, "rows": [5]}, lambda c: {**c, "read": [{}]},
                                   lambda c: {**c, "rows": [{**c["rows"][0], "a": {"item": 4}}]},
                                   lambda c: {**c, "rows": c["rows"] * 99}])
def test_a_line_edited_by_hand_shows_no_list_and_breaks_no_page(desk, spoil):
    add_script(desk)
    check(desk)
    path = desk.app.thread_path("alpha", "project")
    lines = path.read_text(encoding="utf-8").splitlines()
    x = json.loads(lines[-1])
    lines[-1] = json.dumps({**x, "check": spoil(x["check"])})
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert desk.get("/api/projects/alpha/consistency")[0] == 200 and view(desk)["last"] is None
    assert desk.get("/api/projects/alpha/thread?key=project")[0] == 200


def test_it_shows_as_running_and_holds_the_worlds_one_turn(desk):
    add_script(desk)
    touch(desk.projects.parent / "tools/slow.txt", "")
    t = threading.Thread(target=check, args=(desk,))
    t.start()
    for _ in range(100):
        if desk.calls():
            break
        time.sleep(0.05)
    assert view(desk)["running"] and check(desk)[0] == 409
    t.join(20)
    assert not view(desk)["running"] and view(desk)["last"]


# --------------------------------------------------------------------------- a flag
def test_flag_it_files_the_kept_words_once_as_geminis(desk):
    add_script(desk)
    check(desk)
    last = view(desk)["last"]
    r = last["rows"][0]
    assert r["flag_on"] == r["a"]["item"] and r["flag_on"].startswith("cast:")
    status, res, *_ = flag(desk, item=r["flag_on"], at=last["at"], n=1)
    assert status == 200, res
    L, _ = desk.app.load("alpha")
    (f,) = [f for f in L.data["flags"] if f["by"] == "gemini"]
    assert f["item"] == r["flag_on"] and f["state"] == "open" and r["what"] in f["text"]
    assert view(desk)["last"]["rows"][0]["flag"] == {"id": f["id"], "state": "open"}
    assert flag(desk, item=r["flag_on"], at=last["at"], n=1)[0] == 409


def test_the_same_contradiction_named_again_keeps_its_flag_until_it_was_addressed(desk):
    add_script(desk)
    check(desk)
    first = view(desk)["last"]
    on = first["rows"][0]["flag_on"]
    assert flag(desk, item=on, at=first["at"], n=1)[0] == 200
    time.sleep(1.1)  # the flag names its read to the second
    check(desk)
    again = view(desk)["last"]
    assert again["at"] != first["at"] and again["rows"][0]["flag"]["state"] == "open"
    assert flag(desk, item=on, at=again["at"], n=1)[0] == 409
    fid = again["rows"][0]["flag"]["id"]
    assert fp.main(["flag", str(desk.projects / "alpha"), "set", fid, "--state", "addressed"]) in (0, None)
    assert view(desk)["last"]["rows"][0]["flag"] is None and flag(desk, item=on, at=again["at"], n=1)[0] == 200


def test_a_flag_on_another_list_row_or_item_is_refused(desk):
    add_script(desk)
    at = "2020-01-01T00:00:00"
    assert flag(desk, item="project", at=at, n=1)[0] == 409
    check(desk)
    last = view(desk)["last"]
    on = last["rows"][0]["flag_on"]
    assert flag(desk, item=on, at=at, n=1)[0] == 409 and flag(desk, item=on, at=last["at"], n=2)[0] == 409
    assert flag(desk, item="project", at=last["at"], n=1)[0] == 400
    assert flag(desk, item=on, at=last["at"], n=0)[0] == 400 and flag(desk, item=on, at=last["at"], n="1")[0] == 400
    assert not [f for f in desk.app.load("alpha")[0].data.get("flags") or [] if f.get("by") == "gemini"]


def test_the_longest_row_fits_a_flag():
    long = {"item": "film:f01/script", "label": "L" * 300, "quote": "q" * C.QUOTE_MAX, "line": 3}
    assert len(C.flag_text({"what": "w" * C.WHAT_MAX, "a": long, "b": long}, fp.ABOUT_MAX)) == fp.ABOUT_MAX
    assert C.flag_on({"a": {"item": "film:f01/script"}, "b": {"item": "location:Hall"}}) == "location:Hall"
    assert C.flag_on({"a": {"item": "film:f01/script"}, "b": {"item": "film:f02"}}) == "project"
