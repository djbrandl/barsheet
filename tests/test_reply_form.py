"""The form of a reply: the one text on it that every assistant is told, the WHY lines read off it and set beside what the ledger
changed, and the block "Changes" under it, made from the ledger's own records (desk/reply_form.py, js/work.js changesBlock)."""
from __future__ import annotations

import http.client
import json
import re
import time

import pytest

from test_film_desk import FP_PY, cpdesk, ok, prompt_in, server, thread_file, thread_lines  # noqa: F401  (cpdesk is a fixture; it finds the desk's modules)
import desk_base  # noqa: E402
from test_find import NODE
from test_gemini_turn import desk  # noqa: F401  (a fixture house stands on)
from test_pictures_page import page  # noqa: F401  (a fixture)
from test_service_turn import house, talk, words  # noqa: F401  (house is a fixture)
import consistency
import gemini_turn
import reply_form as R


# --------------------------------------------------------------------------- what an assistant is told
def test_every_kind_of_turn_is_told_to_answer_first_in_the_same_words(cpdesk):  # noqa: F811
    assert desk_base.safe_words(R.WHY_RULE, 4000) == R.WHY_RULE  # survives the panel prompt's filter
    told = {}
    for mode in ("do", "ask", "review", "revise"):
        told[mode] = prompt_in(cpdesk.sse({"project": "beta", "message": "x", "mode": mode})[1])
    told["platform"] = prompt_in(cpdesk.sse({"thread": "platform", "message": "x"})[1])
    told["no tools"] = gemini_turn.Packet().text("", "x")
    assert all(x.count(R.ANSWER) == 1 and "panel is narrow" not in x for x in told.values())
    assert {k for k, x in told.items() if R.WHY_RULE in x} == {"do", "revise"}  # those that can change the ledger
    assert R.ANSWER not in consistency.INTRO  # its answer is a list for the desk, not a reply


def test_a_service_is_told_the_same(house):  # noqa: F811
    house.service.answers = [words("Yes.\n\nWHY cast:Bronson: he is taller now"), words("Yes.")]
    done = talk(house)[1][-1]
    system = house.service.asked[0][1]["messages"][0]["content"]
    assert system.count(R.ANSWER) == 1 and R.WHY_RULE in system
    assert done["said_only"] == ["cast:Bronson"] and done["changes"] == []
    talk(house, "again")
    assert "WHY cast" not in json.dumps(house.service.asked[1][1]["messages"][1:])


# --------------------------------------------------------------------------- the lines
@pytest.mark.parametrize("row, key, why", [
    ("WHY shot:s01_sh010: The door has to be seen first.", "shot:s01_sh010", "The door has to be seen first."),
    ("- **WHY `job:s01_j01`:** the lens: it was too long", "job:s01_j01", "the lens: it was too long"),
    ("  WHY rung:s01/beats: x", "rung:s01/beats", "x"),
    ("WHY cast: Ann O'Neil: her coat is red", "cast:Ann O'Neil", "her coat is red"),
    ("WHY script: one scene is gone: the storm", "script", "one scene is gone: the storm"),
    ("WHY s01_sh010: x", "s01_sh010", "x"),
])
def test_a_why_line_is_read_in_the_forms_a_model_writes_it(row, key, why):
    assert R.split(f"Done.\n\n{row}\n") == ("Done.", [(key, why)])


@pytest.mark.parametrize("text", ["Why this works: it is short.", "WHY THIS MATTERS: the door.", "WHY shot:s01_sh010", "He asks WHY: nobody knows.", "Done.\n"])
def test_other_words_stay_in_the_reply_as_they_are(text):
    assert R.split(text) == (text, [])


def test_no_reason_is_dropped_however_many_there_are():
    text = "Done.\n\n" + "\n".join(f"WHY cast:P{i}: r{i}" for i in range(200))
    assert R.split(text) == ("Done.", [(f"cast:P{i}", f"r{i}") for i in range(200)])


def test_reasons_count_in_the_last_lines_alone_and_leave_no_empty_block_behind():
    assert R.split("Done.\n```\nWHY cast:Ann: x\n```\n1. WHY cast:Bo: y") == ("Done.", [("cast:Ann", "x"), ("cast:Bo", "y")])
    for text in ("Done.\n> WHY cast:Ann: x", "WHY cast:Ann: x\nThat is all.", "```\nWHY cast:Ann: x\nls\n```", "WHY 1080p: it is the native size"):
        assert R.split(text) == (text, []), text


def test_no_form_takes_in_another():
    text = "Done.\nPROPOSED LEARNING\nDoors open\ninward.\nWHY cast:Ann: x\nREADY local job:j_b\nQUESTION\nWHY story: should he leave?\n- yes\n- no"
    left, whys = R.split(text)
    assert whys == [("cast:Ann", "x")]
    assert server.question_of(left) == {"text": "WHY story: should he leave?", "answers": ["yes", "no"]}
    assert desk_base.proposed_learning({"text": left, "ended": "done", "mode": "do"}) == "Doors open inward."
    assert server.question_of("QUESTION\nREADY local job:j_b") is None


@pytest.mark.parametrize("text", ["WHY cast:a" + " " * 80_000 + "b", "WHY cast:" + "a:" * 40_000, ("WHY " * 20_000), "`" * 80_000, "-----BEGIN PRIVATE KEY" * 4_000, "WHY cast:a: b\n" * 8_000], ids="spaces colons whys marks blocks lines".split())
def test_a_reply_of_any_shape_is_read_in_no_time(text):
    at = time.perf_counter()
    R.split(text)
    R.without_keys(text)
    shown = R.Shown()
    for i in range(0, len(text), 400):
        shown.feed(text[i:i + 400])
    assert time.perf_counter() - at < 0.5


@pytest.mark.parametrize("text", ["Done.\n\nWHY cast:Ann: x\n", "Done.\n\nWHY cast:Ann: x\nNo, wait.\nWHY cast:Bo: y", "Why not?\n- a\n- b\n\n```\nWHY cast:Ann: x\n```", "```\ncode\n```\nWHY cast:A: b",
                                  "QUESTION\nWHY story: go?\n- yes\n- no", "A\n1. one\n2. two\n\nWHY song: x", "WHY", ""])
def test_the_page_is_shown_the_reply_without_reasons_however_it_is_cut_up(text):
    whole = R.split(text)[0]
    for size in (1, 3, 1000):
        shown, out = R.Shown(), ""
        for i in range(0, len(text), size):
            out += shown.feed(text[i:i + size])
            assert whole.startswith(out.rstrip()), (size, out)
        assert (out + shown.rest(whole)).rstrip() == whole.rstrip()


# --------------------------------------------------------------------------- the screen
KEY = "sk-" + "ant-api03-" + "Zx9Qw3Er5Ty7Ui1Op2As4Df6Gh8Jk0Lz" * 2


def test_a_key_never_passes_however_it_comes_in():
    text = f"The key is {KEY}, so\nuse it. WHY cast:{KEY}: because"
    assert KEY not in R.without_keys(text) and R.without_keys("A plain sentence about s01_sh010.") == "A plain sentence about s01_sh010."
    for size in (1, 7, 50):
        screen = R.Screen(R.without_keys)
        out = "".join(screen.feed(text[i:i + size]) for i in range(0, len(text), size)) + screen.rest()
        assert KEY[:20] not in out and out.startswith("The key is ") and R.GONE in out


# --------------------------------------------------------------------------- a turn, from its reply to the thread
def write(d, code: str) -> list[str]:
    """What a turn runs to change the ledger as `code` says (D: its data)."""
    return ["-c", f"""import sys
sys.path[:0] = [{str(FP_PY.parent)!r}, {str(FP_PY.parent.parent)!r}]
import fp
with fp.ledger_lock({str(d.projects / 'beta')!r}):
    L = fp.Ledger({str(d.projects / 'beta')!r}).load()
    D = L.data
    S = D["scenes"][0]
    {code}
    L.save("changed")
"""]


def turn(d, monkeypatch, edits, message, on_event=None, **body):
    """The done event of a turn that makes these edits: the arguments of fp, or -c and a program."""
    monkeypatch.setenv("FAKE_EDIT", json.dumps([x if x[0] == "-c" else [str(FP_PY), *x] for x in edits]))
    done = d.sse({"project": "beta", "message": message, **body}, on_event)[1][-1]
    monkeypatch.delenv("FAKE_EDIT")
    return done


def last(d, key="project") -> dict:
    return d.get(f"/api/projects/beta/thread?key={key}")[1]["turns"][-1]


def undo(d, n):
    ok(d, {"op": "change.revert", "n": n, "seen": d.get(f"/api/projects/beta/activity/preview?n={n}")[1]["seen"]})


def by_item(turn_):
    return {c["item"]: c for c in turn_["changes"]}


def test_reasons_are_kept_with_the_turn_and_undo_says_how_things_stand(cpdesk, monkeypatch):  # noqa: F811
    d = cpdesk
    beta = str(d.projects / "beta")
    done = turn(d, monkeypatch, [["scene", beta, "set", "s01", "--name", "Renamed"], ["job", beta, "s01", "set", "j_b", "--duration", "11"]],
                "edit it LEARN\nWHY scene:s01: The old name gave the end away.\nWHY cast:Bronson: He is taller.")
    scene, job = done["changes"]
    assert scene["why"] == "The old name gave the end away." and "why" not in job and done["said_only"] == ["cast:Bronson"]
    assert len(scene["undo"]) == len(job["undo"]) == 1 and scene["undo"] != job["undo"] and "undo_off" not in scene
    kept = last(d)
    assert kept["changes"] == done["changes"] and kept["said_only"] == done["said_only"] and "WHY" not in kept["text"].split("}")[-1]
    assert d.get("/api/projects/beta/thread?key=project")[1]["learning"]["text"] == "Doors in this film open inward."
    line = thread_lines(d, "project", "beta")[-1]  # only what the ledger cannot give back
    assert "changes" not in line and line["reasons"] == [{"item": "scene:s01", "why": scene["why"]}] and line["said_only"] == ["cast:Bronson"]
    assert line["span"][0] < scene["undo"][0] < job["undo"][0] == line["span"][1] and "span" not in kept
    undo(d, scene["undo"][0])
    scene, job = last(d)["changes"]
    assert (scene["undo"], scene["undo_off"]) == ([], R.UNDONE) and "undo_off" not in job


def test_every_change_makes_a_row_with_its_values_whole(cpdesk, monkeypatch):  # noqa: F811
    d = cpdesk
    long = "a tall cook " * 40
    turn(d, monkeypatch, [["cast", str(d.projects / "beta"), "add", "Ann", "--about", long + "in red"], write(d, 'S["shots"][0]["action"] = "x" * 500 + "a"')], "edit it")
    edits = {
        "cast:Ann": 'D["bible"]["cast"]["Ann"]["about"] = D["bible"]["cast"]["Ann"]["about"].replace("red", "blue")',
        "shot:s01_sh010": 'S["shots"][0]["action"] = "x" * 500 + "b"',
        "shot:s01_sh020": 'S["shots"][1]["notes"] = "slower"',
        "project": 'D["background"] = "a cold war"',
        "location:Pier": 'D["bible"].setdefault("locations", {})["Pier"] = {"about": "", "sources": [{"title": "t", "url": "https://example.org"}]}',
    }
    for item, code in edits.items():
        done = turn(d, monkeypatch, [write(d, code)], "edit it")
        rows = by_item(done)
        assert done["changed"] and item in rows and rows[item]["undo"] and "said_only" not in done, (item, done)
        assert last(d)["changes"] == done["changes"]
        if item == "cast:Ann":
            (f,) = rows[item]["fields"]
            assert f["before"].endswith("in red") and f["after"].endswith("in blue") and len(f["after"]) > 480
        if item == "shot:s01_sh010":
            assert [(f["before"][-1], f["after"][-1]) for f in rows[item]["fields"]] == [("a", "b")]


def test_a_text_that_is_only_said_to_agree_with_another_is_no_row(cpdesk, monkeypatch):  # noqa: F811
    edit = 'fp.sources.written_from_below(D, "beats", S, {"v": "v9", "sha1": "abc"}); S["name"] = "Renamed"'  # the plan's version keeps another mark
    done = turn(cpdesk, monkeypatch, [write(cpdesk, edit)], "edit it")
    assert set(by_item(done)) == {"scene:s01"} and [f["field"] for f in done["changes"][0]["fields"]] == ["name"]


def test_the_directors_own_change_meanwhile_is_no_row(cpdesk, monkeypatch):  # noqa: F811
    d = cpdesk
    beta, did = str(d.projects / "beta"), []

    def mine(ev):
        if ev["type"] == "change" and not did:
            did.append(1)
            ok(d, {"op": "scene.set", "sid": "s01", "purpose": "to say goodbye"})
            ok(d, {"op": "scene.add", "sid": "s02", "name": "Dock", "purpose": "p"})
            ok(d, {"op": "scene.set", "sid": "s02", "name": "Mine"})
    done = turn(d, monkeypatch, [["scene", beta, "set", "s01", "--name", "Renamed"], ["-c", "import time; time.sleep(3)"]],
                "edit it\nWHY scene:s01: better\nWHY scene:s02: also", mine)
    assert did
    for x in (done, last(d)):
        (row,) = x["changes"]
        assert [f["field"] for f in row["fields"]] == ["name"] and row["yours"] and len(row["undo"]) == 1 and "undo_off" not in row
        assert x["said_loose"] == ["scene:s02"] and "said_only" not in x
    undo(d, row["undo"][0])
    s01 = d.ledger("beta")["scenes"][0]
    assert s01["name"] == "Two passengers" and s01["purpose"] == "to say goodbye"


def test_a_rename_an_addition_and_a_thing_that_came_and_went_are_one_row_each(cpdesk, monkeypatch):  # noqa: F811
    d = cpdesk
    beta = str(d.projects / "beta")
    done = turn(d, monkeypatch, [["cast", beta, "add", "Ann", "--about", "a tall cook"]], "edit it")
    assert [(c["item"], c.get("is")) for c in done["changes"]] == [("cast:Ann", "added")] and done["changes"][0]["undo"]
    done = turn(d, monkeypatch, [["cast", beta, "rename", "Ann", "Zed"]], "edit it\nWHY cast:Ann: a better name")
    (row,) = done["changes"]
    assert (row["item"], row.get("is"), row["fields"], row["why"]) == ("cast:Zed", None, [{"field": "name", "before": "Ann", "after": "Zed"}], "a better name")
    turn(d, monkeypatch, [["cast", beta, "rename", "Zed", "Kim"]], "edit it")
    earlier = d.get("/api/projects/beta/thread?key=project")[1]["turns"][3]["changes"]
    assert len(earlier) == 1 and earlier[0]["why"] == "a better name"  # the reason finds it under its third name
    done = turn(d, monkeypatch, [["scene", beta, "add", "s77", "--name", "N", "--purpose", "p"], ["scene", beta, "remove", "s77"]], "edit it")
    (row,) = done["changes"]
    assert (row["item"], row["is"], len(row["undo"])) == ("scene:s77", "passed", 2)


@pytest.mark.parametrize("how", ["stopped", "timeout", "gone"])
def test_a_turn_that_was_cut_off_shows_the_same_block(cpdesk, monkeypatch, how):  # noqa: F811
    d = cpdesk
    message = "edit it\nWHY scene:s01: better"
    edits = [["scene", str(d.projects / "beta"), "set", "s01", "--name", "Renamed"], ["-c", "import time; time.sleep(25)"]]
    if how == "timeout":
        d.app.claude_timeout = 6.0
    if how == "gone":
        monkeypatch.setenv("FAKE_EDIT", json.dumps([[str(FP_PY), *edits[0]], edits[1]]))
        conn = http.client.HTTPConnection("127.0.0.1", d.port, timeout=30)
        conn.request("POST", "/api/claude", json.dumps({"project": "beta", "message": message}), {"Origin": f"http://127.0.0.1:{d.port}", "Content-Type": "application/json"})
        r = conn.getresponse()
        while b'"change"' not in r.readline():
            pass
        r.close()
        conn.close()
    else:
        turn(d, monkeypatch, edits, message, lambda ev: ev["type"] == "change" and how == "stopped" and d.post("/api/claude/stop", {"project": "beta"}))
    until = time.time() + 20
    while last(d)["role"] == "director" and time.time() < until:
        time.sleep(0.2)
    x = last(d)
    (row,) = x["changes"]
    assert x["ended"] != "done" and x["changed"] and row["why"] == "better" and row["undo"] and "undo_off" not in row
    assert "WHY" not in x["text"].split("}")[-1]


def test_keys_and_paths_in_a_reply_and_its_reasons_are_kept_nowhere(cpdesk):  # noqa: F811
    d = cpdesk
    path = str(d.projects / "beta" / "jobs")
    events = d.sse({"project": "beta", "message": f"x\nWHY cast:{KEY}: it is {KEY}\nWHY library:{path}: y\nWHY cast:Bo: {KEY}"})[1]
    seen = "".join(json.dumps(e) for e in events) + thread_lines(d, "project", "beta")[-1]["text"] + json.dumps(last(d))
    assert KEY[:24] not in seen and len(events[-1]["said_only"]) == 3
    assert json.dumps(path)[1:-1] not in json.dumps(events[-1]["said_only"])


@pytest.mark.parametrize("body", [{"mode": "ask", "project": "beta"}, {"mode": "review", "project": "beta"}, {"thread": "platform"}])
def test_a_turn_that_was_not_told_to_give_reasons_keeps_such_a_line_as_text(cpdesk, body):  # noqa: F811
    events = cpdesk.sse({"message": "x\nWHY story: the hero leaves early", **body})[1]
    said = "".join(e["delta"] for e in events if e["type"] == "text")
    assert said.endswith("\nWHY story: the hero leaves early") and "said_only" not in events[-1]


@pytest.mark.parametrize("mode, watched, whys", [("do", True, 1), ("revise", True, 1), ("ask", True, 0), ("ramify", True, 0), ("do", False, 0)])
def test_only_a_turn_that_can_change_the_ledger_is_read_for_reasons(mode, watched, whys):
    t = server.Turn(desk_base.Item("project", "project", "", "The world"), mode)  # a second opinion, and the platform's conversation, watch no ledger
    t.watch = object() if watched else None
    out = [*t.hear([{"type": "text", "delta": "So.\nWHY story: he leaves"}]), *t.close()]
    assert len(t.whys) == whys and t.text == ("So." if whys else "So.\nWHY story: he leaves")
    assert "".join(e["delta"] for e in out).rstrip() == t.text


@pytest.mark.parametrize("field, value", [("undo", [[1]]), ("span", [[1]]), ("span", ["a", 2]), ("span", [5, 2]), ("span", [True, 2]), ("reasons", [{"item": 4, "why": "x"}]), ("reasons", "x"),
                                          ("said_only", [3]), ("flags", [[1]]), ("ready", [4]), ("affected", True), ("question", {"text": 4}), ("changes", [{"item": "scene:s01", "link": "javascript:x", "fields": [{"field": 4}], "undo": [[1]]}])], ids=range(13))
def test_one_bad_value_in_a_kept_reply_hides_nothing_and_makes_no_row(cpdesk, monkeypatch, field, value):  # noqa: F811
    d = cpdesk
    turn(d, monkeypatch, [["scene", str(d.projects / "beta"), "set", "s01", "--name", "Renamed"]], "edit it")
    f = thread_file(d, "project", "beta")
    rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()]
    rows[-1][field] = value
    f.write_text("".join(json.dumps(x) + "\n" for x in rows), encoding="utf-8")
    status, got, *_ = d.get("/api/projects/beta/thread?key=project")
    assert status == 200 and len(got["turns"]) == 2 and got["turns"][-1]["text"] and "javascript" not in json.dumps(got)
    assert field in ("changes", "undo", "span") or field not in got["turns"][-1]
    for c in got["turns"][-1].get("changes", []):
        assert c["item"] == "scene:s01" and all(type(n) is int for n in c["undo"])


def test_a_reply_from_before_its_numbers_were_kept_is_told_by_its_time(cpdesk, monkeypatch):  # noqa: F811
    d = cpdesk
    turn(d, monkeypatch, [["scene", str(d.projects / "beta"), "set", "s01", "--name", "Renamed"]], "edit it")
    f = thread_file(d, "project", "beta")
    rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()]
    del rows[-1]["span"]
    rows[-1]["changes"] = [{"item": "cast:Made up", "label": "x", "link": None, "fields": []}]
    f.write_text("".join(json.dumps(x) + "\n" for x in rows), encoding="utf-8")
    (row,) = last(d)["changes"]
    assert row["item"] == "scene:s01" and row["undo"]


def test_a_key_matches_only_what_is_there(cpdesk, monkeypatch):  # noqa: F811
    d = cpdesk
    (d.projects / "beta/story").mkdir(exist_ok=True)
    (d.projects / "beta/story/new.md").write_text("INT. CAR\n", encoding="utf-8")
    done = turn(d, monkeypatch, [["art", str(d.projects / "beta"), "film:f01", "script", "add", str(d.projects / "beta/story/new.md")]], "edit it\nWHY film:f99/script: x\nWHY film:f01/script: y\nWHY shot:s09_sh990: z")
    (row,) = done["changes"]
    assert row["item"] == "film:f01/script" and row["why"] == "y" and done["said_only"] == ["film:f99/script", "shot:s09_sh990"]


def test_other_names_of_a_thing_find_its_row():
    row = lambda item, *around, names=(): {"item": item, "fields": [], "saves": [1], "names": set(names), "around": set(around)}  # noqa: E731
    data = {"films": [{"id": "f01"}, {"id": "f02"}], "scenes": [], "bible": {}, "names": {}}
    rows = [row("shot:s01_sh010", "scene:s01"), row("job:s01_j01", "scene:s01"), row("rung:s02/beats", "scene:s02"), row("film:f02/script", "film:f02"), row("location:Hall", "project"), row("project")]
    keys = {"s01_sh010": 0, "take:s01_j01": 1, "job:s01_j01/prompt": 1, "beats:s02": 2, "scene:s02": 2, "film:f02/script": 3, "film:f02": 3, "place:hall": 4, "world": 5}
    for key, at in keys.items():
        assert R.pair(data, rows, [(key, "because")]) == ([{"item": rows[at]["item"], "why": "because"}], []), key
    assert R.pair(data, rows, [("scene:s01", "x"), ("script", "x"), ("film:f01/script", "x")]) == ([], ["scene:s01", "script", "film:f01/script"])
    assert R.pair(data, rows, [("project", "One."), ("world", "Two.")])[0] == [{"item": "project", "why": "One. Two."}]


def test_two_hundred_reasons_are_all_listed(cpdesk):  # noqa: F811
    done = cpdesk.sse({"project": "beta", "message": "x" + "".join(f"\nWHY cast:P{i}: r" for i in range(200))})[1][-1]
    assert done["said_only"] == [f"cast:P{i}" for i in range(200)] and done["changes"] == []


def test_an_undo_that_spans_things_is_on_each_of_their_rows(cpdesk, monkeypatch):  # noqa: F811
    d = cpdesk
    done = turn(d, monkeypatch, [write(d, 'S["name"] = "Both"; S["shots"][0]["action"] = "Both."; S["shots"][1]["action"] = "Both too."')], "edit it")
    rows = by_item(done)
    assert set(rows) == {"scene:s01", "shot:s01_sh010", "shot:s01_sh020"} and len({tuple(c["undo"]) for c in rows.values()}) == 1


# --------------------------------------------------------------------------- the block
BLOCK = """
  document.body.appendChild(Object.assign(document.createElement('div'), { id: 'overlays' }));
  const { changesBlock, doneWords } = await import('./js/work.js');
  const { setNames } = await import('./js/names.js');
  setNames({ 'scene:s01': { n: 1, name: 'The hall', scene: null }, 'shot:s01_sh010': { n: 1, name: 'The door', scene: 's01' }, 'job:j1': { n: 2, name: 'All of it', scene: 's01' } });
  const f = (field, before, after) => ({ field, before, after });
  const block = (changes, how) => changesBlock({ project: 'beta' }, changes, how);
  const rows = (b) => b.all.filter((x) => x.tagName === 'DETAILS');
  const undo = (r) => r.all.find((x) => x.tagName === 'BUTTON' && text(x) === 'Undo');
"""


@NODE
def test_a_change_is_a_closed_row_that_opens_to_before_after_why_and_undo(page):  # noqa: F811
    got = page(BLOCK + """
      const b = block([
        { item: 'shot:s01_sh010', link: '#/shot', why: 'The door <b>first</b>.', undo: [7], fields: [f('action', 'She waits.', 'She opens the door.'), f('range_s', '0, 3', '0, 5')] },
        { item: 'job:j1', link: '#/job', undo: [7, 8], fields: [f('prompt', 'v1 (8 characters)', 'v2 (900 characters)')] },
        { item: 'rung:s01/beats', undo: [], undo_off: 'This is undone.', fields: [f('beats', '', 'v1 (80 characters)')] },
        { item: 'cast:Ann', is: 'added', fields: [f('about', '', 'a cook')] },
        { item: 'cast:Bob', is: 'removed', fields: [f('about', 'a cook', '')] }], { saidOnly: ['cast:Zed'] });
      const r = rows(b);
      out({ all: text(b), heads: r.map((x) => text(x.firstChild)), open: r.map((x) => x.open), icons: r.map((x) => x.firstChild.firstChild.tagName), links: r.map((x) => (x.all.find((y) => y.tagName === 'A') || { attrs: { href: null } }).attrs.href),
        terms: r[0].all.filter((x) => x.tagName === 'DT').map(text), was: r[0].all.filter((x) => x.tagName === 'DEL').map(text), now: r[0].querySelectorAll('.rev-cl-now').map(text),
        why: r.map((x) => text(x.querySelector('.rev-cl-why') || document.createElement('i'))), bold: r[0].all.filter((x) => x.tagName === 'B').length, undo: r.map((x) => !undo(x).disabled), more: r.map((x) => text(x.lastChild)), whole: !!find(r[1], 'Show All'),
        none: block([]), live: !!undo(rows(block([{ item: 'cast:Ann', fields: [f('about', '', 'x')] }], { live: true }))[0]) });
    """)
    assert got["heads"] == ["Scene 1, Shot 1. The door Action, Time in scene", "Scene 1, Take 2. All of it Prompt", "The beats of Scene 1 (The hall) Written", "Ann Added", "Bob Removed"]
    assert got["all"].startswith("Changes: 5") and got["all"].endswith("Said, but nothing in the ledger changed: Zed")
    assert not any(got["open"]) and set(got["icons"]) == {"SVG"} and got["links"] == ["#/shot", "#/job", None, None, None]
    assert got["terms"] == ["Action", "Time in scene"] and got["was"] == ["She waits.", "0 to 3 s"] and got["now"] == ["She opens the door.", "0 to 5 s"]
    assert got["why"] == ["WhyThe door <b>first</b>.", "", "", "", ""] and got["bold"] == 1  # the reason is text, never HTML
    assert got["undo"] == [True, True, False, False, False] and "This is undone." in got["more"][2]
    assert "Saved together with Scene 1, Take 2. All of it" in got["more"][0]
    assert got["whole"] and got["none"] is None and not got["live"]


@NODE
def test_the_seventh_change_and_on_wait_behind_a_press(page):  # noqa: F811
    got = page(BLOCK + """
      const many = Array.from({ length: 9 }, (_, i) => ({ item: `cast:P${i}`, undo: [i + 1], fields: [f('about', 'a', 'b')] }));
      const b = block(many), six = rows(block(many.slice(0, 6)));
      const before = rows(b).length;
      find(b, 'Show All 9').click();
      out({ before, after: rows(b).length, gone: !find(b, 'Show All 9'), six: six.length, done: doneWords(many) });
    """)
    assert got == {"before": 6, "after": 9, "gone": True, "six": 6, "done": "changed 9 characters"}


@NODE
def test_show_all_compares_the_versions_of_the_change_and_opens_long_values(page):  # noqa: F811
    got = page(BLOCK + """
      const asked = [];
      serve([['/compare', (_, url) => { asked.push(url); return { a: { v: 'v1' }, b: { v: 'v2' }, versions: [], current: 'v3', rows: [{ is: 'changed', a: { n: 1, text: [['old', true]] }, b: { n: 1, text: [['new', true]] } }] }; }]]);
      const long = 'x'.repeat(500);
      const r = rows(block([{ item: 'film:f01/script', undo: [3], fields: [f('script', 'v1', 'v2')] }, { item: 'cast:Ann', undo: [4], yours: true, fields: [f('about', long + ' red', long + ' blue')] },
        { item: 'cast:Zed', undo: [5], fields: [f('name', 'Ann', 'Zed')] }, { item: 'scene:s77', is: 'passed', undo: [6, 7], fields: [] }]));
      find(r[0], 'Show All').click();
      await settle();
      const now = r[1].querySelectorAll('.rev-cl-now')[0], first = text(now);
      find(r[1], 'Show All').click();
      out({ asked: asked.map(String), shown: text(document.getElementById('overlays')), first, whole: text(now) === long + ' blue', yours: text(r[1]), heads: r.map((x) => text(x.firstChild)) });
    """)
    assert len(got["asked"]) == 1 and "a=v1" in got["asked"][0] and "b=v2" in got["asked"][0] and "new" in got["shown"]
    assert "blue" in got["first"] and len(got["first"]) < 320 and got["whole"] and "You also changed it meanwhile" in got["yours"]
    assert got["heads"][2:] == ["Zed Name: Zed instead of Ann", "Scene s77 Added, then removed"]


@NODE
def test_many_reasons_without_a_change_fold_and_none_is_cut(page):  # noqa: F811
    got = page(BLOCK + "const b = block([], { saidOnly: Array.from({ length: 200 }, (_, i) => `cast:P${i}`), saidLoose: ['scene:s01'] }); out({ said: text(b), open: b.all.filter((x) => x.tagName === 'DETAILS').map((x) => !!x.open) });")
    assert "200 things" in got["said"] and all(re.search(rf"P{i}(?!\d)", got["said"]) for i in range(200)) and got["open"] == [False]
    assert "Scene 1. The hall" in got["said"]


@NODE
def test_a_conversation_read_again_draws_the_same_block(page, cpdesk, monkeypatch):  # noqa: F811
    d = cpdesk
    turn(d, monkeypatch, [["scene", str(d.projects / "beta"), "set", "s01", "--name", "Renamed"]], "edit it\nWHY scene:s01: The old name gave the end away.")
    get = lambda rest: d.get(f"/api/projects/beta{rest}")[1]  # noqa: E731
    got = page("""
      for (const id of ['toasts', 'overlays']) document.body.appendChild(Object.assign(document.createElement('div'), { id }));
      const { setNames } = await import('./js/names.js');
      setNames(DATA.names);
      const { mountPanel } = await import('./js/claude.js');
      serve([['/thread', () => DATA.thread], ['/', () => ({})]]);
      const el = document.createElement('div');
      document.body.appendChild(el);
      const panel = mountPanel(el, { health: {}, viewCtx: () => ({ project: 'beta', data: { title: 'Beta' }, projects: { projects: [] } }), threads: () => [], panelShown: () => true, setDock() {}, refreshHealth: async () => {} });
      panel.setProject('beta');
      await settle();
      const blocks = el.querySelectorAll('.rev-cl-changed');
      out({ n: blocks.length, said: text(blocks[0]), undo: !find(blocks[0], 'Undo').disabled });
    """, {"names": get("")["names"], "thread": get("/thread?key=project")})
    assert got["n"] == 1 and got["said"].startswith("Changes: 1Scene 1. Renamed Name") and "WhyThe old name gave the end away." in got["said"] and got["undo"]
