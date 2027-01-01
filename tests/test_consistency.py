"""The world consistency read (desk/consistency.py, and server.py's half): what it is given, how its answer is read back and
checked against the text that went, what is kept, and the flag made from a row. Gemini is the stand-in of
test_gemini_turn.py: nothing here reaches Google."""
from __future__ import annotations

import json
import threading
import time

import pytest

from world_file import read_world  # noqa: E402
from test_film_desk import touch
from test_gemini_turn import END, INIT, SAME, desk, said, step, thread  # noqa: F401  (desk is a fixture)

import consistency as C
import fp
import gemini_turn as G
import service_turn


def reading(texts, missing):
    """What reads a turn of Gemini's for the list, as server.py puts it together."""
    return C.Listed(service_turn.Translator("gemini", "gemini", lambda *a: "", "", G.Reader()), texts, missing)


def add_script(d, text="Ann is ten.\nShe opens the door.", film="f01"):
    alpha = d.projects / "alpha"
    path = touch(alpha / f"story/script_{film}.md", text)
    assert fp.main(["art", str(alpha), f"film:{film}", "script", "add", str(path)]) in (0, None)
    return path


def check(d, **body):
    return d.sse({"project": "alpha", "thread": "project", "mode": "check", **body})


def view(d) -> dict:
    return d.get("/api/projects/alpha/consistency")[1]


def answers(d, *rows) -> None:
    """What the stand-in answers from now on."""
    touch(d.projects.parent / "tools/list.json", json.dumps({"contradictions": list(rows)}))


def source(d, label: str) -> str:
    """The number a text has in the packet, by its label's start."""
    given, _ = C.sources(*d.app.load("alpha"))
    C.packet(given)
    return next(s["id"] for s in given if s["label"].startswith(label))


def flag(d, **body):
    return d.post("/api/projects/alpha/set", {"op": "check.flag", **body}, headers=SAME(d))


def given(*texts) -> list[dict]:
    out = [{"item": f"film:f0{i}/script", "label": f"Script {i}", "text": t, "script": True, "first": 1} for i, t in enumerate(texts, 1)]
    C.packet(out)
    return out


def row(a="S1", qa="the red door", b="S2", qb="the blue door", what="The door has two colours.") -> dict:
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
    assert said_.startswith("Script of ") and said_.endswith("(f01): its file could not be read, or may not be sent") and check(desk)[0] == 409


@pytest.mark.parametrize("body,status", [({"thread": "film:f01"}, 400), ({"message": "delete it"}, 200)])
def test_it_is_the_worlds_own_and_geminis_when_nobody_is_named(desk, body, status):
    add_script(desk)
    got, _ = check(desk, **body)
    assert got == status
    if got == 200:
        assert desk.calls()[0]["text"].endswith("The director's message:\n" + C.MESSAGE)
        assert [t["role"] for t in thread(desk)["turns"]] == ["director", "gemini"]


def test_the_platform_has_no_consistency_read(desk):
    assert desk.sse({"thread": "platform", "mode": "check"})[0] == 400


def test_another_reads_it_when_it_is_named_or_gemini_is_not_here(desk, monkeypatch):
    add_script(desk)
    assert check(desk, model="opus")[0] == 200
    monkeypatch.setattr(G, "tool", lambda paid: None)
    assert check(desk)[0] == 200 and desk.calls() == []
    assert [t["role"] for t in thread(desk)["turns"]] == ["director", "claude"] * 2


def test_no_check_with_credits_on(desk, tmp_path):
    add_script(desk)
    touch(tmp_path / "home/.gemini/antigravity-cli/settings.json", '{"useG1Credits": true}')
    assert check(desk)[0] == 409 and thread(desk)["turns"] == [] and desk.calls() == []


def test_what_does_not_fit_is_named():
    long = [{"item": f"film:f0{i}/script", "label": f"Script {i}", "text": "x" * 200_000, "script": True} for i in (1, 2, 3)]
    p = C.packet(long)
    assert [len(s["sent"]) for s in long] == [200_000, 100_000, 0] and p.left_out == ["Script 3"]
    t = reading(long, ["Script of X: not written yet"])
    events = [e for x in (INIT, {**END, "result": {**END["result"], "response": '{"contradictions": []}'}})
              for e in t.feed(json.dumps(x).encode())]
    kept = events[-1]["check"]
    assert kept["missing"] == ["Script of X: not written yet", "Script 2: only its first 100,000 characters", "Script 3: no room left"]
    assert [s["label"] for s in kept["read"] if s["sent"]] == ["Script 1", "Script 2"]


def test_what_will_not_fit_is_named_before_the_press_and_is_no_change_after_it(desk, monkeypatch):
    monkeypatch.setattr(G, "AGY_MAX", G.TOTAL_MAX)  # no other reader has more room
    add_script(desk, "It rains on. " * 20_000)  # 260,000 characters
    for film in ("f02", "f03"):
        assert fp.main(["film", str(desk.projects / "alpha"), "add", "--title", f"Film {film}"]) in (0, None)
        add_script(desk, "The sun is out. " * 12_000, film)
    before = view(desk)
    (half, none) = before["cut"]
    assert half.startswith("Script of Film f02 (f02): only its first ") and none == "Script of Film f03 (f03): no room left"
    assert not [x for x in before["sends"] if "f02" in x or "f03" in x] and [x for x in before["sends"] if "(f01)" in x]
    check(desk)
    last = view(desk)["last"]
    assert last["missing"] == before["cut"] and not last["changed"] and "Script of Film f03 (f03)" not in last["read"]


def test_a_script_longer_than_a_read_takes_is_never_said_to_go_whole(desk, monkeypatch):
    monkeypatch.setattr(G, "AGY_MAX", G.TOTAL_MAX)  # no other reader has more room
    add_script(desk, "\n" * 9_000 + "She waits. " * 31_000)  # 350,000 characters; what is read of it is cut, then fits
    before = view(desk)
    (half,) = before["cut"]
    assert half.startswith("Script of ") and "only its first " in half and not [x for x in before["sends"] if x.startswith("Script")]
    check(desk)
    assert view(desk)["last"]["missing"] == before["cut"] and "(cut: it is longer)" in desk.calls()[0]["text"]


def test_a_text_that_holds_a_key_is_named_and_not_sent(desk):
    add_script(desk)
    key = "r8_" + "aB3d" * 10
    assert fp.main(["project", str(desk.projects / "alpha"), "set", "--background", f"Our key: {key}"]) in (0, None)
    assert "World background: it holds a key, so it is not sent" in view(desk)["missing"]
    check(desk)
    assert key not in desk.calls()[0]["text"]


def test_the_locks_are_sent_and_a_flag_goes_to_a_locks_owner(desk):
    alpha = str(desk.projects / "alpha")
    add_script(desk)
    who = next(iter(desk.app.load("alpha")[0].data["bible"]["cast"]))
    for argv in (["--kind", "behaviour", "--owner", who, "--title", "calm", "--text", "Never opens a door himself."],
                 ["--kind", "lens", "--text", "Only 35mm, low contrast."]):
        assert fp.main(["lock", alpha, "add", *argv]) in (0, None)
    assert {f"Lock K001: behaviour of {who}", "Lock K002: lens of the world"} <= set(view(desk)["sends"])
    answers(desk, row(source(desk, "Lock K001"), "Never opens a door himself.", source(desk, "Script of"), "She opens the door."),
            row(source(desk, "Lock K002"), "Only 35mm, low contrast.", source(desk, "Script of"), "She opens the door."))
    check(desk)
    assert "Never opens a door himself." in desk.calls()[0]["text"] and "Only 35mm, low contrast." in desk.calls()[0]["text"]
    last = view(desk)["last"]
    assert last["rows"][0]["a"]["link"].endswith("/f/f01/assets/lock%3AK001") and last["rows"][0]["a"]["line"] is None
    assert [flag(desk, at=last["at"], n=n)[0] for n in (1, 2)] == [200, 200]
    assert [f["item"] for f in desk.app.load("alpha")[0].data["flags"]] == [f"cast:{who}", "project"]


def test_a_line_number_is_the_files_own_and_a_cast_member_has_none(desk):
    add_script(desk, "\n\n  Ann is ten.\nShe opens the door.\n")
    who = next(iter(desk.app.load("alpha")[0].data["bible"]["cast"]))
    check(desk)
    (r,) = view(desk)["last"]["rows"]
    assert (r["a"]["line"], r["b"]["line"]) == (None, 4) and r["a"]["link"] == f"#/p/alpha/f/f01/assets/cast%3A{who}"


# --------------------------------------------------------------------------- what it answers
@pytest.mark.parametrize("quote,text,found,line", [
    ("Ann is ten", "Ann is tense.\nOften.", 0, None), ("Ann is ten.", "Now\nAnn is ten, she says.", 1, 2), ("ten", "Ann is ten.", None, None),
    ("door creaks", "The door creaks.", None, None), ("Ann is ten", "Ann is ten.\nann  is\nten!", 2, 1), ("\"I'm not here,\"", "\u201cI\u2019m not here\u201d", 1, 1),
    ("...", "x ... y", None, None), ("(she is) late", "Ann (she is) late", 1, 1), ("Ann is \u2026", "Ann is", None, None)])
def test_a_quote_is_found_by_whole_words_and_counted(quote, text, found, line):
    assert C.find(quote, text) == (found, line)


def test_a_quote_found_twice_or_too_short_says_so():
    got = C.read_answer(json.dumps({"contradictions": [row(qa="Ann is ten", qb="ten")]}), given("Ann is ten. Ann is ten.", "ten"))
    words = C.in_words({**got, "missing": [], "read": []})
    assert "Script 1, line 1, there 2 times, the first shown:" in words and "Script 2, too few words to look for:" in words


def test_half_a_character_in_the_answer_loses_nothing(desk):
    add_script(desk)
    half = "\\ud83d"
    answers(desk, row(qa="x y z", what="The door HALF differs.", b=source(desk, "Script of"), qb="She opens HALF the door."))
    path = desk.projects.parent / "tools/list.json"
    path.write_text(path.read_text(encoding="utf-8").replace("HALF", half), encoding="utf-8")
    events = check(desk)[1]
    assert events[-1]["type"] == "done"
    (r,) = view(desk)["last"]["rows"]
    assert r["what"] == "The door differs." and (r["b"]["quote"], r["b"]["found"]) == ("She opens the door.", 1)


def test_a_quote_is_looked_for_in_the_text_that_went():
    two = given(f"One.\nThe  Red\ndoor {chr(0x2018)}creaks{chr(0x2019)}.", "A door.")
    got = C.read_answer(json.dumps({"contradictions": [row(qa="the red door 'creaks'"), row(qa="a green door")]}), two)
    assert [(r["a"]["line"], r["b"]["line"]) for r in got["rows"]] == [(2, None), (None, None)] and got["left_out"] == 0
    assert "not found there word for word" in C.in_words({**got, "missing": [], "read": []})


@pytest.mark.parametrize("bad", [None, 5, "x", {}, row(a="S9"), row(qa=""), row(what=""), row(qb=None), {**row(), "a": "S1"},
                                 row(b="S1", qb="the red door"), row(a=["S1"]), row(qa=7)])
def test_a_row_that_names_no_two_places_is_left_out_and_counted(bad):
    got = C.read_answer(json.dumps({"contradictions": [bad, row()]}), given("the red door", "the blue door"))
    assert len(got["rows"]) == 1 and got["left_out"] == 1


def test_the_list_is_found_with_words_or_a_fence_round_it_and_has_a_limit():
    two = given("the red door", "the blue door")
    fenced = "Here {it} is:\n```json\n" + json.dumps({"contradictions": [row()] * (C.MAX_ROWS + 3)}) + "\n```"
    got = C.read_answer(fenced, two)
    assert (len(got["rows"]), got["left_out"], got["over"]) == (C.MAX_ROWS, 0, 3)
    words = C.in_words({**got, "missing": [], "read": []})
    assert f"3 more rows not shown: a read keeps {C.MAX_ROWS}." in words and "no two places" not in words
    for none in ("", "No contradictions.", "[]", '{"contradictions": "none"}', '{"contradictions": [', "{" * 3000):
        assert C.read_answer(none, two) is None, none[:40]


def test_an_answer_that_is_not_the_list_keeps_nothing_and_the_one_before_stays(desk):
    add_script(desk)
    check(desk)
    first = view(desk)["last"]
    touch(desk.projects.parent / "tools/list.json", "I found nothing worth naming.")
    events = check(desk)[1]
    assert events[-1]["problem"] == C.UNREAD and not events[-1]["ok"] and said(events) == ""
    after = view(desk)
    assert after["last"] == first and after["ended"] == "error" and first["rows"]


def test_none_named_is_an_answer(desk):
    add_script(desk)
    touch(desk.projects.parent / "tools/list.json", '{"contradictions": []}')
    assert said(check(desk)[1]).startswith("No contradiction named in 1 script and the cast list.")
    assert view(desk)["last"]["rows"] == []


def test_a_tool_that_ran_gives_no_list():
    t = reading(given("the red door", "the blue door"), [])
    ran = step("tool", tool_name="command", tool_info={"name": "command", "output": "x"})
    events = [e for x in (INIT, ran) for e in t.feed(json.dumps(x).encode())]
    assert (events[-1]["ok"], events[-1]["problem"], t.finished) == (False, G.USED_A_TOOL, True)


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
    status, res, *_ = flag(desk, at=last["at"], n=1)
    assert status == 200, res
    L, _ = desk.app.load("alpha")
    (f,) = [f for f in L.data["flags"] if f["by"] == "gemini"]
    assert f["item"] == r["a"]["item"] and f["item"].startswith("cast:") and f["state"] == "open" and r["what"] in f["text"]
    assert view(desk)["last"]["rows"][0]["flag"] == {"id": f["id"], "state": "open"}
    assert flag(desk, at=last["at"], n=1)[0] == 409


def test_the_same_contradiction_named_in_other_words_keeps_its_flag_until_it_was_addressed(desk):
    add_script(desk, "Ann is ten.\nShe opens the red door at night.")
    cast, script = source(desk, "Cast: "), source(desk, "Script of")
    quote = f"name: {next(iter(desk.app.load('alpha')[0].data['bible']['cast']))}"
    answers(desk, row(cast, quote, script, "She opens the red door", "The door."), row(cast, quote, script, "Ann is ten."))
    check(desk)
    first = view(desk)["last"]
    assert flag(desk, at=first["at"], n=1)[0] == 200
    time.sleep(1.1)  # the flag names its read to the second
    # the other way round, in another place of the list, said in other words, with more of the line quoted
    answers(desk, row(cast, quote, script, "Ann is ten."), row(script, "she opens the red door at night.", cast, quote, "Who opens it?"))
    check(desk)
    again = view(desk)["last"]
    assert again["at"] != first["at"] and [bool(x["flag"]) for x in again["rows"]] == [False, True]
    assert flag(desk, at=again["at"], n=2)[0] == 409
    fid = again["rows"][1]["flag"]["id"]
    assert fp.main(["flag", str(desk.projects / "alpha"), "set", fid, "--state", "addressed"]) in (0, None)
    assert view(desk)["last"]["rows"][1]["flag"] is None and flag(desk, at=again["at"], n=2)[0] == 200


def test_a_flag_on_another_list_or_row_is_refused(desk):
    add_script(desk)
    at = "2020-01-01T00:00:00"
    assert flag(desk, at=at, n=1)[0] == 409
    check(desk)
    last = view(desk)["last"]
    assert flag(desk, at=at, n=1)[0] == 409 and flag(desk, at=last["at"], n=2)[0] == 409
    assert flag(desk, at=last["at"], n=0)[0] == 400 and flag(desk, at=last["at"], n="1")[0] == 400
    assert not [f for f in desk.app.load("alpha")[0].data.get("flags") or [] if f.get("by") == "gemini"]


def test_a_flag_on_a_cast_member_that_is_gone_goes_to_the_world(desk):
    add_script(desk)
    check(desk)
    last = view(desk)["last"]
    path = desk.projects / "alpha/production.json"
    data = read_world(path)
    data["bible"]["cast"].pop(last["rows"][0]["a"]["item"][5:])
    path.write_text(json.dumps(data), encoding="utf-8")
    assert flag(desk, at=last["at"], n=1)[0] == 200
    assert [f["item"] for f in desk.app.load("alpha")[0].data["flags"]] == ["project"]


def test_the_longest_row_fits_a_flag_and_names_both_places():
    def long(item, mark):
        return {"item": item, "label": mark * 300, "quote": mark.lower() * C.QUOTE_MAX, "line": 3000, "found": 200}
    text = C.flag_text({"what": "w" * C.WHAT_MAX, "a": long("project", "L"), "b": long("film:f02", "M")}, fp.ABOUT_MAX)
    assert len(text) <= fp.ABOUT_MAX and all(x in text for x in ("LLL...", '"lll', "MMM...", '"mmm')) and text.endswith('..."')
