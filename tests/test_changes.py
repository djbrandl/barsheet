"""Tests for the ledger's history: what each save changed and who made it (fp.Ledger.save, changes.py), fp history and
fp revert. Every test works on a tmp_path project."""
from __future__ import annotations

import copy
import hashlib
import json
import random
import subprocess
import sys

import pytest

from test_film_production import (QUICK_PLAN, approve, init, ledger, ok, proj, run, scene, touch,  # noqa: F401
                                  shotlist, unordered)

from film_production import changes, fp  # noqa: E402  (test_film_production puts scripts/ on the path)


def last(proj) -> dict:
    return ledger(proj)["log"][-1]


def bare(proj) -> dict:
    """The ledger without its log and date, the counters that only go up and empty lists (absent means none)."""
    def strip(x):
        if isinstance(x, dict):
            return {k: strip(v) for k, v in x.items()
                    if k not in ("log", "updated", "removed_max") and not k.endswith("_seq") and v != []}
        return [strip(v) for v in x] if isinstance(x, list) else x
    return strip(ledger(proj))


def undo(capsys, proj, n=None) -> str:
    return ok(capsys, "revert", proj, n if n is not None else last(proj)["n"])


def refused(capsys, proj, n=None) -> str:
    before = (proj / "production.json").read_bytes()
    code, _, err = run(capsys, "revert", proj, n if n is not None else last(proj)["n"])
    assert code == 1 and (proj / "production.json").read_bytes() == before
    return err


@pytest.fixture
def world(capsys, proj, unordered):
    """A world with one of everything: cast, a place, a library picture, a lock, a scene with shots, a line, a sound, a
    job that sends the picture, an approved idea."""
    init(capsys, proj)
    for f in ("refs/ann.png", "refs/hall.png", "refs/lamp.png", "audio/rain.wav"):
        touch(proj / f, f)
    ok(capsys, "cast", proj, "add", "Ann", "--sheet", "refs/ann.png")
    ok(capsys, "location", proj, "add", "Hall", "--plate", "refs/hall.png")
    ok(capsys, "ref", proj, "add", proj / "refs/lamp.png", "--about", "a lamp")
    ok(capsys, "lock", proj, "add", "--kind", "lens", "--text", "35mm at eye height")
    ok(capsys, "shot", proj, "s01", "add", "sh010", "--range", "0", "2", "--cast", "Ann", "--location", "Hall")
    ok(capsys, "shot", proj, "s01", "add", "sh020", "--range", "2", "5")
    ok(capsys, "line", proj, "s01", "add", "--who", "Ann", "--text", "Who left it on?")
    ok(capsys, "audio", proj, "s01", "add", proj / "audio/rain.wav", "--kind", "sfx")
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "sh010", "--duration", "5")
    ok(capsys, "job", proj, "s01", "ref", "j1", "add", "r001", "--role", "prop")
    ok(capsys, "art", proj, "project", "story", "add", touch(proj / "story/story_v001.md", "one"))
    approve(capsys, proj, "project", "story")
    return proj


# --------------------------------------------------------------------------- what a save records
def test_a_save_records_what_it_changed_and_who(capsys, proj, monkeypatch):
    init(capsys, proj)
    assert "changes" not in ledger(proj)["log"][0]  # init: there was nothing before
    ok(capsys, "scene", proj, "set", "s01", "--name", "Two")
    e = last(proj)
    assert e["by"] == "director" and e["n"] == len(ledger(proj)["log"])
    assert e["changes"] == [{"path": ["scenes", "s01", "name"], "before": "One dance", "after": "Two"}]
    monkeypatch.setenv("FILM_DESK_PANEL", "1")  # a desk turn
    ok(capsys, "scene", proj, "set", "s01", "--name", "Three")
    assert last(proj)["by"] == "claude"
    monkeypatch.delenv("FILM_DESK_PANEL")
    monkeypatch.setenv("CLAUDECODE", "1")  # a session at the terminal
    ok(capsys, "scene", proj, "set", "s01", "--name", "Four")
    assert last(proj)["by"] == "claude"
    monkeypatch.setenv("FILM_DESK_PRESS", "1")  # a press on a desk that a session started
    ok(capsys, "scene", proj, "set", "s01", "--name", "Five")
    assert last(proj)["by"] == "director"


def test_a_migration_is_not_a_change(capsys, proj):
    init(capsys, proj)
    d = ledger(proj)
    d["schema"] = "film_production/v4"
    film = d.pop("films")[0]
    d["artifacts"].update(film["artifacts"])
    for k in ("films_seq", "locks", "locks_seq"):
        d.pop(k)
    for sc in d["scenes"]:
        sc.pop("film")
    (proj / "production.json").write_text(json.dumps(d), encoding="utf-8")
    ok(capsys, "scene", proj, "set", "s01", "--name", "Two")
    assert [c["path"] for c in last(proj)["changes"]] == [["scenes", "s01", "name"]]
    assert "n" not in ledger(proj)["log"][-2] and "migrate" in ledger(proj)["log"][-2]["event"]


def test_what_a_save_records_is_a_copy(capsys, world):
    """The entry in the log keeps what was there then, whatever happens to the entry later."""
    ok(capsys, "lock", world, "add", "--kind", "other", "--text", "first words")
    n = last(world)["n"]
    ok(capsys, "lock", world, "set", "K002", "--text", "other words")
    kept = next(e for e in ledger(world)["log"] if e.get("n") == n)["changes"]
    assert [c["after"]["text"] for c in kept] == ["first words"]


@pytest.mark.parametrize("a, b", [
    ({"x": 1}, {"x": 2, "y": [1]}),
    ({"notes": [{"t": 1}, {"t": 2}]}, {"notes": [{"t": 1}, {"t": 9}, {"t": 2}]}),
    ({"refs": [{"ref": "a"}, {"ref": "b"}]}, {"refs": [{"ref": "b"}, {"ref": "a"}]}),
    ({"v": [{"id": "a", "k": 1}, {"id": "b"}, {"id": "c"}]}, {"v": [{"id": "c"}, {"id": "d"}, {"id": "a", "k": 2}]}),
    ({"v": [{"id": "a"}, {"id": "b"}, {"id": "c"}, {"id": "d"}]}, {"v": [{"id": "d"}]}),
    ({"s": None}, {"s": [{"panel": "r1"}]}),
    ({}, {"s": [{"id": "a"}]}),
])
def test_putting_back_is_the_exact_opposite(a, b):
    was, now = copy.deepcopy(a), copy.deepcopy(b)
    found = json.loads(json.dumps(changes.diff(a, b)))
    changes.put_back(b, found)
    assert not changes.diff(a, b) and changes.diff(was, now) == found


# --------------------------------------------------------------------------- reverting
COMMANDS = [
    ("project", "set", "--title", "Other", "--bpm", "90"),
    ("project", "set", "--background", "They were friends once."),
    ("film", "set", "f01", "--about", "a dance"),
    ("film", "add", "--title", "Second"),
    ("scene", "add", "s02", "--name", "Two"),
    ("scene", "set", "s01", "--name", "Two", "--motion", "chain"),
    ("shot", "s01", "set", "sh010", "--cast", "", "--size", "wide"),
    ("shot", "s01", "remove", "sh020"),
    ("cast", "set", "Ann", "--height", "tall"),
    ("cast", "add", "Bo"),
    ("cast", "add", "status"),
    ("cast", "state", "Ann", "locked"),
    ("location", "set", "Hall", "--about", "a long hall"),
    ("ref", "set", "r001", "--tags", "warm,lamp"),
    ("ref", "want", "--kind", "image", "--about", "dusk"),
    ("lock", "set", "K001", "--text", "50mm"),
    ("lock", "remove", "K001"),
    ("line", "s01", "set", "l01", "--text", "Who?"),
    ("line", "s01", "remove", "l01"),
    ("audio", "s01", "set", "a01", "--mute", "on"),
    ("audio", "s01", "remove", "a01"),
    ("job", "s01", "add", "j2", "--duration", "4"),
    ("job", "s01", "set", "j1", "--duration", "8", "--target", "h3", "--h3-mode", "ref2v"),
    ("job", "s01", "ref", "j1", "set", "r001", "--new-role", "look"),
    ("job", "s01", "ref", "j1", "clear"),
    ("note", "j1", "--text", "slower"),
    ("review", "project", "story", "v1", "reject", "--note", "too long"),
    ("art", "project", "story", "retire", "v1", "--note", "old"),
    ("flag", "add", "--item", "scene:s01", "--text", "too long"),
    ("learn", "add", "--text", "doors open inward"),
    ("gate", "finish", "pass"),
    ("bible", "set", "lessons", "memory:doors"),
]


@pytest.mark.parametrize("args", COMMANDS, ids=lambda a: " ".join(a[:3]))
def test_every_kind_of_change_goes_back_and_comes_again(capsys, world, args):
    before = bare(world)
    ok(capsys, args[0], world, *args[1:])
    n, after = last(world)["n"], bare(world)
    assert after != before
    undo(capsys, world)
    assert bare(world) == before
    e = last(world)
    assert e["reverts"] == n and e["event"].startswith(f"reverted change {n}: ")
    assert [x["n"] for x in ledger(world)["log"] if x.get("n") == n]  # the change itself stays in the log
    undo(capsys, world)  # the revert is a change like any other
    assert bare(world) == after


def test_a_plain_field_goes_back_past_later_changes(capsys, world):
    ok(capsys, "scene", world, "set", "s01", "--name", "Two", "--purpose", "p2")
    n = last(world)["n"]
    ok(capsys, "scene", world, "set", "s01", "--name", "Three", "--order", "9")
    undo(capsys, world, n)
    sc = scene(world)
    assert (sc["name"], sc["purpose"], sc["order"]) == ("One dance", "test", 9)


def test_a_tempo_that_goes_back_takes_its_bar_with_it(capsys, world):
    ok(capsys, "project", world, "set", "--bpm", "90")
    n = last(world)["n"]
    ok(capsys, "project", world, "set", "--meter", "4/4")
    undo(capsys, world, n)
    f = ledger(world)["format"]
    assert (f["bpm"], f["meter"], f["bar_s"]) == (180, "4/4", round(4 * 60 / 180, 4))


def test_a_note_is_taken_out_from_among_later_ones(capsys, world):
    for text in ("one", "two", "three"):
        ok(capsys, "note", world, "s01", "--text", text)
    undo(capsys, world, last(world)["n"] - 1)
    assert [x["text"] for x in scene(world)["notes"]] == ["one", "three"]


def test_a_version_that_goes_back_keeps_its_file_and_its_number(capsys, world):
    f = touch(world / "story/story_v002.md", "two")
    ok(capsys, "art", world, "project", "story", "add", f)
    n = last(world)["n"]
    undo(capsys, world)
    sl = ledger(world)["films"][0]["artifacts"]["story"]
    assert sl["current"] == "v1" and [x["v"] for x in sl["versions"]] == ["v1"] and sl["removed_max"] == 2
    assert f.read_text(encoding="utf-8") == "two"
    ok(capsys, "art", world, "project", "story", "add", touch(world / "story/story_v003.md", "three"))
    assert ledger(world)["films"][0]["artifacts"]["story"]["current"] == "v3"  # v2 is not given again
    undo(capsys, world)
    f.write_text("other words", encoding="utf-8")
    assert "is gone or has changed since" in refused(capsys, world, n + 1)
    f.write_text("two", encoding="utf-8")
    undo(capsys, world, n + 1)  # the revert reverted: v2 is back while its file is what it registered
    assert ledger(world)["films"][0]["artifacts"]["story"]["current"] == "v2"


def test_an_approval_goes_back_and_never_leaves_two(capsys, world):
    ok(capsys, "review", world, "project", "story", "v1", "reject")
    rejected = last(world)["n"]
    ok(capsys, "art", world, "project", "story", "add", touch(world / "story/story_v002.md", "two"))
    approve(capsys, world, "project", "story", "v2")
    assert "has two approved, v1 and v2" in refused(capsys, world, rejected)
    undo(capsys, world)
    undo(capsys, world, rejected)
    sl = ledger(world)["films"][0]["artifacts"]["story"]
    assert [(x["v"], x["verdict"]) for x in sl["versions"]] == [("v1", "approved"), ("v2", "pending")]


def test_a_verdict_given_again_since_names_the_later_change(capsys, world):
    ok(capsys, "cast", world, "state", "Ann", "tested", "--evidence", "j1/1")
    n = last(world)["n"]
    ok(capsys, "cast", world, "state", "Ann", "draft")
    assert f"changed again since, by change {n + 1} (cast Ann state draft (was tested))" in refused(capsys, world, n)
    ok(capsys, "scene", world, "add", "s02", "--name", "Two")
    n = last(world)["n"]
    ok(capsys, "shot", world, "s02", "add", "x1", "--range", "0", "1")
    assert f"by change {n + 1} " in refused(capsys, world, n)  # an entry with later work in it is not taken away


@pytest.mark.parametrize("setup, later, said", [
    (("cast", "add", "Bo"), ("shot", "s01", "set", "sh020", "--cast", "Bo"), "cast Bo is named by shot sh020"),
    (("film", "add", "--title", "B"), ("scene", "set", "s01", "--film", "f02"), "scene s01: There is no film f02"),
    (("shot", "s01", "add", "sh030", "--range", "5", "6"), ("job", "s01", "set", "j1", "--shots", "sh010,sh030"),
     "job j1: Scene s01 has no shot sh030"),
    (("line", "s01", "remove", "l01"), None, None),
    (("job", "s01", "ref", "j1", "remove", "r001"), ("ref", "remove", "r001"), "job j1: no library entry r001"),
    (("job", "s01", "ref", "j1", "remove", "r001"), ("job", "s01", "ref", "j1", "add", "r001", "--role", "prop"),
     "job j1 already sends r001 as prop"),
])
def test_a_revert_leaves_nothing_naming_what_is_gone(capsys, world, setup, later, said):
    ok(capsys, setup[0], world, *setup[1:])
    n = last(world)["n"]
    if later is None:
        undo(capsys, world, n)
        return
    ok(capsys, later[0], world, *later[1:])
    assert said in refused(capsys, world, n)


def test_a_locked_thing_is_unlocked_first(capsys, world):
    ok(capsys, "cast", world, "set", "Ann", "--sheet", "refs/lamp.png")
    n = last(world)["n"]
    ok(capsys, "cast", world, "state", "Ann", "locked")
    assert "Ann is locked. Unlock it first." in refused(capsys, world, n)
    undo(capsys, world)  # the locking itself goes back
    undo(capsys, world, n)
    assert ledger(world)["bible"]["cast"]["Ann"]["sheet"] == "refs/ann.png"


def test_a_tested_place_keeps_its_plate(capsys, world):
    ok(capsys, "location", world, "add", "Yard", "--about", "wet stones")
    ok(capsys, "location", world, "set", "Yard", "--plate", "refs/lamp.png")
    n = last(world)["n"]
    ok(capsys, "location", world, "state", "Yard", "tested", "--evidence", "j1/1")
    assert "The place Yard cannot be tested without its plate picture." in refused(capsys, world, n)
    undo(capsys, world)
    undo(capsys, world, n)  # back to its words
    yard = ledger(world)["bible"]["locations"]["Yard"]
    assert "plate" not in yard and yard["about"] == "wet stones"


def test_a_run_a_spend_and_a_report_stay(capsys, world):
    touch(world / "jobs/j1/take_1.mp4", "a take")
    ok(capsys, "take", world, "j1", "add", world / "jobs/j1/take_1.mp4", "--usd", "1.5")
    assert "A take stays on record" in refused(capsys, world)
    ok(capsys, "take", world, "j1", "1", "price", "--usd", "2")
    assert "What was spent stays on record" in refused(capsys, world)
    ok(capsys, "cost", world, "add", "--usd", "2", "--what", "upscale")
    assert "What was spent stays on record" in refused(capsys, world)
    ok(capsys, "report", world, "add", "--item", "take:j1/1", "--by", "gemini", "--file", touch(world / "rep.md", "r"),
       "--of", world / "jobs/j1/take_1.mp4")
    assert "A review report stays on record" in refused(capsys, world)
    ok(capsys, "take", world, "j1", "1", "reject", "--symptom", "camera")
    undo(capsys, world)  # its verdict is the director's to take back
    assert [(t["verdict"], t.get("symptoms")) for t in scene(world)["jobs"][0]["takes"]] == [("pending", None)]


def test_a_job_that_was_run_stays(capsys, world):
    ok(capsys, "job", world, "s01", "add", "j2", "--duration", "4")
    marker = touch(world / "takes/runs/going.json", json.dumps({"job": "j2"}))
    assert "Job j2 was run or is running" in refused(capsys, world)
    marker.unlink()
    asked = touch(world / "jobs/j2/take_1.json", "{}")  # a request sent, its result not fetched
    assert "Job j2 was run or is running" in refused(capsys, world)
    asked.unlink()
    undo(capsys, world)
    assert [j["id"] for j in scene(world)["jobs"]] == ["j1"]


def test_a_revert_after_the_prompt_was_approved_is_flagged(capsys, world):
    """What a job sends may not move under an approved prompt by way of a revert either."""
    ok(capsys, "job", world, "s01", "set", "j1", "--duration", "8")
    length = last(world)["n"]
    ok(capsys, "job", world, "s01", "ref", "j1", "remove", "r001")
    refs = last(world)["n"]
    ok(capsys, "art", world, "j1", "prompt", "add", touch(world / "jobs/j1/prompt.txt", "A lamp."))
    approve(capsys, world, "j1", "prompt")

    def problems():
        L = fp.Ledger(str(world)).load()
        sc = L.data["scenes"][0]
        return [p for p in fp.send_facts(L, sc, sc["jobs"][0])["problems"] if "went back to an earlier state" in p]

    assert problems() == []
    undo(capsys, world, length)
    undo(capsys, world, refs)
    assert len(problems()) == 1 and "job j1's length and references went back" in problems()[0]
    approve(capsys, world, "j1", "prompt")
    assert problems() == []


def test_refusals(capsys, world, monkeypatch):
    assert "There is no change 999" in refused(capsys, world, 999)
    ok(capsys, "scene", world, "set", "s01", "--name", "Two")
    n = last(world)["n"]
    code, _, err = run(capsys, "revert", world, n, "--seen", len(ledger(world)["log"]) - 1)
    assert code == 1 and "changed since this was shown" in err
    ok(capsys, "revert", world, n, "--seen", len(ledger(world)["log"]))
    assert f"already undone, by change {n + 1}" in refused(capsys, world, n)
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    code, _, err = run(capsys, "revert", world, n + 1)
    assert code == 3 and "director's to do on the desk: reverting change" in err
    ok(capsys, "history", world)  # reading it is anyone's


def test_reverts_of_reverts(capsys, world):
    ok(capsys, "scene", world, "set", "s01", "--name", "Two")
    n = last(world)["n"]
    for _ in range(3):
        undo(capsys, world)
    by = {s["n"]: s["reverted_by"] for s in fp.history(ledger(world))}
    assert (by[n], by[n + 1], by[n + 2], by[n + 3]) == (n + 1, None, n + 3, None)
    assert scene(world)["name"] == "One dance"


# --------------------------------------------------------------------------- whose changes they are
def test_an_item_shows_its_changes_and_those_inside_it(capsys, world):
    d = ledger(world)

    def of(item):
        return [s["events"][0] for s in fp.history(d, item)][::-1]

    assert of("cast:Ann") == ["cast Ann added"] and of("location:Hall") == ["location Hall added"]
    assert of("lock:K001")[0].startswith("lock K001 added") and of("library:r001")[0].startswith("library r001 added")
    assert len(of("job:j1")) == 2 and of("job:j1")[0].startswith("job j1 added")
    assert of("shot:sh010") == ["shot sh010 added"] and len(of("line:s01/l01")) == 1
    assert of("audio:s01/a01") == of("timeline:s01") and len(of("timeline:s01")) == 1
    assert of("story") == of("film:f01/story") and len(of("story")) == 2
    assert set(of("shot:sh010") + of("job:j1") + of("line:s01/l01")) < set(of("scene:s01")) < set(of("film:f01"))
    assert len(of("project")) == len(d["log"]) and of("scene:s09") == []


def test_what_was_logged_before_is_the_worlds_and_stays(capsys, world):
    d = ledger(world)
    for e in d["log"][:3]:
        for k in ("n", "by", "changes"):
            e.pop(k, None)
    (world / "production.json").write_text(json.dumps(d), encoding="utf-8")
    rows = fp.history(ledger(world))
    assert [r["n"] for r in rows[-3:]] == [None] * 3 and rows[-1]["events"][0].startswith("init")
    out = ok(capsys, "history", world, "--limit", "2")
    assert out.splitlines()[-1] == f"changes: 2 of {len(rows)}" and " director: " in out


def test_the_tool_reverts_as_a_script_too(capsys, world):
    ok(capsys, "scene", world, "set", "s01", "--name", "Two")
    r = subprocess.run([sys.executable, fp.__file__, "revert", str(world), str(last(world)["n"])], capture_output=True,
                       text=True)
    assert r.returncode == 0 and r.stdout.startswith("reverted change ") and scene(world)["name"] == "One dance"


# --------------------------------------------------------------------------- a revert is held to the commands' rules
FULL_PLAN = QUICK_PLAN.replace("Track: quick", "Track: full")
LONG_PLAN = FULL_PLAN.replace("| HOLD | 3 |", "| HOLD | 9 |").replace("Total: 6 s", "Total: 18 s")


def package(proj, jid="j1", v="v1", refs=("r001",)):
    """What the job's next paid run leaves, so that its take says what it was made with."""
    lib = {x["id"]: x for x in ledger(proj).get("library") or []}
    made = {"prompt": {"v": v, "sha1": "p"}, "refs": [{"id": r, "sha1": lib[r]["sha1"], "role": "prop"} for r in refs]}
    touch(proj / "jobs" / jid / "take_1.json", json.dumps({"route": "fal-seedance", "prediction_id": "q", "sent": {
        "grade": "final", "made_with": {**made, "segments": [], "sent": "job"}}}))


def prompt(capsys, proj, jid="j1", v=1) -> int:
    f = touch(proj / "jobs" / jid / ("prompt.txt" if v == 1 else f"prompt_v{v}.txt"), f"prompt {v}")
    ok(capsys, "art", proj, jid, "prompt", "add", f)
    return last(proj)["n"]


def test_what_a_take_was_made_with_stays(capsys, world):
    """MUST 1: the prompt version and the library entry a take names."""
    lamp = next(e["n"] for e in ledger(world)["log"] if e["event"].startswith("library r001 added"))
    first = prompt(capsys, world)
    package(world)
    ok(capsys, "take", world, "j1", "add", touch(world / "jobs/j1/take_1.mp4", "a take"))
    ok(capsys, "job", world, "s01", "ref", "j1", "clear")  # the job sends the picture no more: the take still names it
    second = prompt(capsys, world, v=2)
    undo(capsys, world, second)  # no take was made with it
    assert "Prompt v1 was used by a run of job j1, so it stays on record" in refused(capsys, world, first)
    assert "Library r001 was used by a run of job j1, so it stays on record" in refused(capsys, world, lamp)


@pytest.mark.parametrize("trace", ["marker", "request", "take without its package"])
def test_what_a_run_may_have_used_stays(capsys, world, trace):
    """MUST 1: a run marker, a request sent, a take that does not say what it was made with."""
    lamp = next(e["n"] for e in ledger(world)["log"] if e["event"].startswith("library r001 added"))
    n = prompt(capsys, world)
    if trace == "marker":
        touch(world / "takes/runs/going.json", json.dumps({"job": "j1", "file_n": 1}))
    elif trace == "request":
        touch(world / "jobs/j1/take_1.json", json.dumps({"request_id": "q"}))
    else:
        ok(capsys, "take", world, "j1", "add", touch(world / "out/a.mp4", "a take"))
    ok(capsys, "job", world, "s01", "ref", "j1", "clear")
    assert "Prompt v1 was used by a run" in refused(capsys, world, n)
    assert "Library r001 was used by a run" in refused(capsys, world, lamp)


def test_a_filled_picture_a_take_used_is_not_emptied(capsys, world):
    ok(capsys, "ref", world, "want", "--kind", "image", "--about", "dusk")
    ok(capsys, "ref", world, "fill", "r002", touch(world / "refs/dusk.png", "dusk"))
    n = last(world)["n"]
    prompt(capsys, world)
    package(world, refs=("r002",))
    ok(capsys, "take", world, "j1", "add", touch(world / "jobs/j1/take_1.mp4", "a take"))
    assert "Library r002 was used by a run" in refused(capsys, world, n)


def test_a_track_never_goes_back_to_quick_past_its_limits(capsys, world):
    """MUST 2."""
    ok(capsys, "plan", world, "s01", "add", touch(world / "plan1.md", QUICK_PLAN))
    ok(capsys, "scene", world, "track", "s01", "full")
    n = last(world)["n"]
    ok(capsys, "plan", world, "s01", "add", touch(world / "plan2.md", LONG_PLAN))
    code, _, err = run(capsys, "scene", world, "track", "s01", "quick")
    assert code == 1 and "cannot go quick on plan v2: it runs 18 s" in err
    assert "cannot go quick on plan v2: it runs 18 s" in refused(capsys, world, n)  # the command's own sentence
    undo(capsys, world)  # the long plan goes: quick fits again
    undo(capsys, world, n)
    assert scene(world)["track"] == "quick"


def test_an_approval_that_comes_back_passes_the_plan_gate(capsys, world):
    plan = touch(world / "plan1.md", FULL_PLAN)
    ok(capsys, "plan", world, "s01", "add", plan)
    approve(capsys, world, "s01", "plan")
    ok(capsys, "review", world, "s01", "plan", "v1", "reject")
    plan.write_text("no plan any more", encoding="utf-8")
    assert "s01 plan v1 fails beats_check" in refused(capsys, world)


def test_a_final_job_keeps_the_shots_it_covers(capsys, world):
    """MUST 3."""
    ok(capsys, "job", world, "s01", "add", "j2", "--duration", "4")
    ok(capsys, "job", world, "s01", "set", "j2", "--shots", "sh020")
    n = last(world)["n"]
    ok(capsys, "job", world, "s01", "grade", "j2", "final", "--as-is", "a test")
    assert "Job j2 names no shots; a final job must name the shots it covers." in refused(capsys, world, n)


def test_a_job_goes_back_to_final_only_past_the_gate(capsys, world):
    ok(capsys, "scene", world, "track", "s01", "direct")
    ok(capsys, "art", world, "s01", "beats", "add", touch(world / "beats.md", "beats"))
    approve(capsys, world, "s01", "beats")
    ok(capsys, "plan", world, "s01", "add", touch(world / "plan1.md", FULL_PLAN.replace("Track: full", "Track: direct")))
    approve(capsys, world, "s01", "plan")
    ok(capsys, "art", world, "s01", "refs", "add", touch(world / "refs.md", "refs"))
    approve(capsys, world, "s01", "refs")
    ok(capsys, "job", world, "s01", "grade", "j1", "final")
    ok(capsys, "job", world, "s01", "grade", "j1", "draft")
    n = last(world)["n"]
    ok(capsys, "review", world, "s01", "refs", "v1", "reject")
    assert "Job j1 cannot be final: earlier steps are unmet (refs)" in refused(capsys, world, n)
    undo(capsys, world)
    undo(capsys, world, n)
    assert scene(world)["jobs"][0]["grade"] == "final"


def test_removed_numbers_outlive_the_job_and_the_scene(capsys, world):
    """SHOULD 4: an id used again starts after the numbers it gave before."""
    ok(capsys, "job", world, "s01", "add", "j2", "--duration", "4")
    job = last(world)["n"]
    undo(capsys, world, prompt(capsys, world, "j2"))
    undo(capsys, world, job)
    ok(capsys, "job", world, "s01", "add", "j2", "--duration", "4")
    prompt(capsys, world, "j2", 2)
    assert [x["v"] for x in scene(world)["jobs"][1]["prompt"]["versions"]] == ["v2"]
    ok(capsys, "scene", world, "add", "s02", "--name", "Two")
    ok(capsys, "line", world, "s02", "add", "--who", "narrator", "--text", "Later.")
    ok(capsys, "art", world, "s02", "beats", "add", touch(world / "b1.md", "b"))
    undo(capsys, world)
    ok(capsys, "line", world, "s02", "remove", "l01")
    ok(capsys, "scene", world, "remove", "s02")
    ok(capsys, "scene", world, "add", "s02", "--name", "Two")
    ok(capsys, "line", world, "s02", "add", "--who", "narrator", "--text", "Later.")
    ok(capsys, "art", world, "s02", "beats", "add", touch(world / "b2.md", "b"))
    sc = scene(world, "s02")
    assert [x["id"] for x in sc["lines"]] == ["l02"]
    assert [x["v"] for x in sc["artifacts"]["beats"]["versions"]] == ["v2"]


def test_an_imported_board_of_a_shot_made_again_takes_a_new_number(capsys, world, shotlist):
    md, boards = shotlist
    ok(capsys, "shots", world, "s01", "import", md, "--boards-dir", boards)
    undo(capsys, world)
    ok(capsys, "shots", world, "s01", "import", md, "--boards-dir", boards)
    assert {sl["current"] for sh in scene(world)["shots"][2:] for sl in [sh["artifacts"]["board"]]} == {"v2"}


def test_a_job_another_job_goes_on_from_stays(capsys, world):
    """SHOULD 5."""
    ok(capsys, "job", world, "s01", "add", "j2", "--duration", "4")
    n = last(world)["n"]
    ok(capsys, "job", world, "s01", "set", "j1", "--target", "h3", "--h3-mode", "i2v", "--context-from", "j2/1")
    assert "job j1: The context take names job j2, which is not in this project" in refused(capsys, world, n)


def test_one_file_is_never_two_library_entries(capsys, world):
    """SHOULD 6."""
    ok(capsys, "job", world, "s01", "ref", "j1", "clear")
    ok(capsys, "ref", world, "remove", "r001")
    n = last(world)["n"]
    ok(capsys, "ref", world, "add", world / "refs/lamp.png")
    assert "refs/lamp.png is already library entry r00" in refused(capsys, world, n)


@pytest.mark.parametrize("make, later, said", [
    ([("ref", "s01", "j1", "remove", "r001"), ("set", "--duration", "9"), ("ref", "s01", "j1", "add", "r001", "--role",
      "anchor", "--at", "8"), ("ref", "s01", "j1", "remove", "r001")], ("set", "--duration", "5"),
     "The anchor at 8 s is past the job's 5 s"),
    ([("set", "--target", "h3", "--h3-mode", "i2v"), ("set", "--h3-mode", "t2v")], ("set", "--target", "seedance"),
     "the H3 settings apply only to a job that targets H3"),
])
def test_a_jobs_settings_are_held_to_each_other(capsys, world, make, later, said):
    def job(args):
        args = ("ref", *args[2:]) if args[0] == "ref" else (args[0], "j1", *args[1:])
        ok(capsys, "job", world, "s01", *args)
    for args in make:
        job(args)
    n = last(world)["n"]
    job(later)
    assert said in refused(capsys, world, n)


def test_a_chain_never_grows_past_its_length(capsys, world):
    ok(capsys, "job", world, "s01", "set", "j1", "--target", "h3", "--h3-mode", "i2v", "--continuity", "chain")
    for seed in range(6):
        ok(capsys, "job", world, "s01", "segment", "j1", "add", "--panel", "r001", "--seed", seed)
    ok(capsys, "job", world, "s01", "segment", "j1", "remove", "2")
    n = last(world)["n"]
    ok(capsys, "job", world, "s01", "segment", "j1", "add", "--panel", "r001", "--seed", "9")
    assert "a chain holds at most 6 segments" in refused(capsys, world, n)


def test_a_clip_never_changes_under_a_prompt(capsys, world):
    ok(capsys, "art", world, "s01", "blockout", "add", touch(world / "guide_v001.mp4", "guide"))
    ok(capsys, "job", world, "s01", "add", "j1", "--clip", touch(world / "a.mp4", "a"), "--blockout", "v1")
    ok(capsys, "job", world, "s01", "add", "j1", "--clip", touch(world / "b.mp4", "b"), "--blockout", "v1")
    n = last(world)["n"]
    prompt(capsys, world)
    assert "a new clip is a new job" in refused(capsys, world, n)


def test_symptoms_never_stay_without_their_rejection(capsys, world):
    ok(capsys, "take", world, "j1", "add", touch(world / "a.mp4", "a take"))
    ok(capsys, "take", world, "j1", "1", "reject")
    n = last(world)["n"]
    ok(capsys, "take", world, "j1", "1", "reject", "--symptom", "camera")
    assert "Symptoms go with a rejection" in refused(capsys, world, n)


def test_a_flag_of_any_state_holds_its_scene(capsys, world):
    ok(capsys, "scene", world, "add", "s02", "--name", "Two")
    n = last(world)["n"]
    ok(capsys, "flag", world, "add", "--item", "scene:s02", "--text", "long")
    ok(capsys, "flag", world, "set", "F001", "--state", "ignored")
    code, _, err = run(capsys, "scene", world, "remove", "s02")
    assert code == 1 and "flag(s) F001" in err
    assert "flag F001: unknown scene s02" in refused(capsys, world, n)


def test_locked_holds_the_same_fields_for_a_revert(capsys, world):
    ok(capsys, "cast", world, "set", "Ann", "--height", "tall")
    height = last(world)["n"]
    ok(capsys, "cast", world, "state", "Ann", "locked")
    ok(capsys, "cast", world, "set", "Ann", "--about", "quiet")  # the command changes a locked entry's words
    undo(capsys, world, height)
    ok(capsys, "lock", world, "set", "K001", "--title", "Lens")
    n = last(world)["n"]
    ok(capsys, "lock", world, "state", "K001", "locked")
    assert "Lock K001 is locked. Unlock it first." in refused(capsys, world, n)


def test_a_scenes_move_and_a_flag_show_where_they_belong(capsys, world):
    """SHOULD 7."""
    ok(capsys, "film", world, "add", "--title", "Second")
    ok(capsys, "scene", world, "set", "s01", "--film", "f02")
    move = last(world)["n"]
    ok(capsys, "flag", world, "add", "--item", "shot:sh010", "--text", "soft")
    flag = last(world)["n"]
    ok(capsys, "flag", world, "set", "F001", "--state", "addressed")
    d = ledger(world)

    def of(item):
        return {s["n"] for s in fp.history(d, item)}

    assert move in of("film:f01") and move in of("film:f02") and move in of("scene:s01")
    for item in ("shot:sh010", "scene:s01", "film:f02", "project"):
        assert {flag, flag + 1} <= of(item), item
    assert flag not in of("shot:sh020") | of("film:f01")


def test_a_revert_says_what_it_does_not_bring_back(capsys, world):
    """SHOULD 8 and 9."""
    ok(capsys, "cast", world, "set", "Ann", "--sheet", "refs/lamp.png")
    sheet = last(world)["n"]
    (world / "refs/ann.png").unlink()
    assert "notice: The file refs/ann.png is not there any more" in undo(capsys, world, sheet)
    ok(capsys, "audio", world, "s01", "add", touch(world / "audio/l01.wav", "spoken"), "--kind", "voice", "--line", "l01",
       "--voice-id", "v1")
    out = undo(capsys, world)
    assert "notice: Sound a02 was made by a voice run. The run, its cost and the file stay on record" in out
    ok(capsys, "scene", world, "set", "s01", "--name", "Two")
    assert "notice" not in undo(capsys, world)


# --------------------------------------------------------------------------- any commands, then any reverts
def a_command(rng, proj):
    """One command a director or a turn might give, drawn at random; many are refused, which is part of the draw."""
    pick = rng.choice
    sid, jid, sh = pick(("s01", "s02")), pick(("j1", "j2")), pick(("sh010", "sh020", "x1"))
    name, place, rid = pick(("Ann", "Bo")), pick(("Hall", "Yard")), pick(("r001", "r002", "r003"))
    v, n = pick(("v1", "v2", "v3")), rng.randrange(10 ** 9)
    img = pick(("refs/ann.png", "refs/hall.png", "refs/lamp.png"))

    def new(path, text=None):
        return touch(proj / path.format(n=n), text or str(n))

    def fetched():
        """A take beside its run's record, for the job that has one."""
        f, record = new(f"jobs/{jid}/take_{n}.mp4"), proj / "jobs" / jid / "take_1.json"
        if record.is_file():
            touch(f.with_suffix(".json"), json.dumps({**json.loads(record.read_text(encoding="utf-8")), "prediction_id": str(n)}))
        return f

    return pick([
        lambda: ("cast", pick(("add", "remove")), name), lambda: ("cast", "set", name, "--sheet", img),
        lambda: ("cast", "state", name, pick(("draft", "locked"))),
        lambda: ("location", "add", place, "--plate", img), lambda: ("location", "remove", place),
        lambda: ("location", "add", place, "--about", "x"), lambda: ("location", "set", place, "--plate", ""),
        lambda: ("location", "fill", place, img), lambda: ("cast", "fill", name, img),
        lambda: ("location", "state", place, pick(("draft", "tested")), "--evidence", "x"),
        lambda: ("film", "add", "--title", "B"), lambda: ("film", "remove", "f02"),
        lambda: ("scene", "add", "s02", "--name", "Two"), lambda: ("scene", "remove", "s02"),
        lambda: ("scene", "set", sid, "--film", pick(("f01", "f02"))),
        lambda: ("scene", "track", sid, pick(("quick", "full", "direct"))),
        lambda: ("plan", sid, "add", new("plan_{n}.md", pick((QUICK_PLAN, FULL_PLAN, LONG_PLAN)))),
        lambda: ("review", sid, "plan", v, pick(("approve", "reject"))),
        lambda: ("art", sid, pick(("plan", "blockout")), "retire", v, "--note", "old"),
        lambda: ("art", sid, "blockout", "add", new("guide_{n}.mp4")),
        lambda: ("shot", sid, "add", pick((sh, "j2")), "--range", "0", "3", "--cast", name, "--location", place),
        lambda: ("shot", sid, "set", sh, "--cast", pick((name, ""))), lambda: ("shot", sid, "remove", sh),
        lambda: ("job", sid, "add", pick((jid, "x1")), "--duration", pick(("3", "9"))),
        lambda: ("job", sid, "add", jid, "--clip", new("clip_{n}.mp4"), "--blockout", v),
        lambda: ("job", sid, "set", jid, "--shots", pick((sh, "sh010,sh020", ""))),
        lambda: ("job", sid, "set", jid, "--duration", pick(("3", "9"))),
        lambda: ("job", sid, "set", jid, "--target", pick(("h3", "seedance"))),
        lambda: ("job", sid, "set", jid, "--h3-mode", pick(("i2v", "t2v")), "--context-from", pick(("j1/1", "j2/1"))),
        lambda: ("job", sid, "grade", jid, "draft"), lambda: ("job", sid, "grade", jid, "final", "--as-is", "a test"),
        lambda: ("job", sid, "ref", jid, "add", rid, "--role", pick(("prop", "look"))),
        lambda: ("job", sid, "ref", jid, "add", rid, "--role", "anchor", "--at", pick(("2", "8"))),
        lambda: ("job", sid, "ref", jid, pick(("remove",)), rid),
        lambda: ("job", sid, "segment", jid, "add", "--panel", rid), lambda: ("job", sid, "segment", jid, "remove", "1"),
        lambda: ("art", jid, "prompt", "add", new("jobs/prompt_{n}.txt")),
        lambda: ("review", jid, "prompt", v, pick(("approve", "reject"))),
        lambda: ("take", jid, "add", fetched()), lambda: ("take", jid, "1", "approve"),
        lambda: ("take", jid, pick(("1", "2")), "reject", *pick(((), ("--symptom", "camera")))),
        lambda: ("line", sid, "add", "--who", pick((name, "narrator")), "--text", "Go."),
        lambda: ("line", sid, "remove", "l01", *pick(((), ("--keep-audio",)))),
        lambda: ("audio", sid, "add", new("audio/{n}.wav"), "--kind", "voice", "--line", pick(("l01", "l02"))),
        lambda: ("audio", sid, "remove", pick(("a01", "a02"))),
        lambda: ("ref", "add", img), lambda: ("ref", "remove", rid), lambda: ("ref", "want", "--kind", "image", "--about", "x"),
        lambda: ("ref", "fill", rid, img), lambda: ("ref", "state", rid, pick(("draft", "tested")), "--evidence", "x"),
        lambda: ("ref", "set", rid, "--cast", pick((name, "")), "--location", pick((place, "")), "--scene", pick((sid, ""))),
        lambda: ("lock", "add", "--kind", "voice", "--owner", name, "--text", "low"), lambda: ("lock", "remove", "K002"),
        lambda: ("lock", "set", "K002", *pick((("--kind", "light", "--owner", place), ("--kind", "voice", "--owner", name)))),
        lambda: ("flag", "add", "--item", pick((f"scene:{sid}", f"shot:{sh}", f"job:{jid}", f"library:{rid}")), "--text", "x"),
        lambda: ("flag", "set", "F001", "--state", pick(("open", "addressed"))),
        lambda: ("art", "project", "story", "add", new("story/{n}.md")),
        lambda: ("art", "project", "story", "amend", v, new("new_{n}.txt")),
        lambda: ("art", "project", "story", "remove", pick((v, "older", "all"))),
        lambda: ("review", "project", "story", v, pick(("approve", "reject"))),
    ])()


def objections(capsys, proj) -> dict:
    """What the commands themselves say against the ledger as it stands: each thing that hangs on another is given again
    as it is now, through its command. {what was given: the refusal}. The ledger is left as it was."""
    path = proj / "production.json"
    was, d, out = path.read_bytes(), ledger(proj), {}

    def give(*args, key=None):
        code, _, err = run(capsys, args[0], proj, *args[1:])
        if code:
            out[key or tuple(args)] = err.splitlines()[0]

    for name, e in (d["bible"].get("locations") or {}).items():
        give("location", "set", name, "--about", "same")
    for x in d.get("library") or []:
        give("ref", "set", x["id"], "--cast", ",".join(x["cast"]), "--location", ",".join(x["locations"]), "--scene",
             ",".join(x["scenes"]))
        give("ref", "state", x["id"], fp.state_of(x), "--evidence", "x")
    for f in d["films"]:
        for x in f["artifacts"]["story"]["versions"]:
            if hashlib.sha1((proj / x["path"]).read_bytes()).hexdigest() != x["sha1"]:
                out[f["id"], x["v"]] = "not the words it was registered with"
    paths = [x["path"] for x in d.get("library") or [] if x.get("path")]
    if len(paths) != len(set(paths)):
        out["one file twice"] = str(paths)
    for k in d.get("locks") or []:
        give("lock", "set", k["id"], "--kind", k["kind"], "--owner", k["owner"] or "", "--title", "same")
    for x in d.get("flags") or []:
        if x["state"] == "open":
            give("flag", "add", "--item", x["item"], "--text", "same")
    ids = [x["id"] for sc in d["scenes"] for x in (sc, *sc["shots"], *sc["jobs"])]
    if len(ids) != len(set(ids)):
        out["one id twice"] = str(ids)
    for sc in d["scenes"]:
        sid = sc["id"]
        give("scene", "set", sid, "--film", sc["film"])
        for ln in sc.get("lines") or []:
            give("line", sid, "set", ln["id"], "--who", ln["who"])
        for x in sc["plan"]["versions"]:
            if x["verdict"] == "approved":
                give("review", sid, "plan", x["v"], "approve")
        for jb in sc["jobs"]:
            jid, h3 = jb["id"], jb.get("h3") or {}
            give("job", sid, "set", jid, "--shots", ",".join(jb["shots"]))
            if h3 and jb["target"] == "h3":
                give("job", sid, "set", jid, "--context-from", h3["context_from"] or "none")
                give("job", sid, "segment", jid, "clear")
                for i, x in enumerate(h3["segments"] or []):
                    give("job", sid, "segment", jid, "add", "--panel", x["panel"], key=(jid, "panel", x["panel"]))
            give("job", sid, "ref", jid, "clear")
            for r in jb["refs"]:
                at = ("--at", r["at_s"]) if r["at_s"] is not None else ()
                give("job", sid, "ref", jid, "add", r["ref"], "--role", r["role"], *at)
            for t in jb["takes"]:
                if t.get("symptoms") and t["verdict"] != "rejected":
                    out[jid, "symptoms", t["n"]] = "symptoms without a rejection"
        for who, sl in [(sid, sc["plan"]), *((jb["id"], jb["prompt"]) for jb in sc["jobs"])]:
            if sum(x["verdict"] == "approved" for x in sl["versions"]) > 1:
                out[who, "approved"] = "two approved"
        if sc.get("track") == "quick" and sc.get("track_by") == "director":
            give("scene", "track", sid, "quick")
    path.write_bytes(was)
    return out


def used_by_takes(d) -> set:
    """What the takes say they were made with, that the ledger still holds."""
    lib = {x["id"] for x in d.get("library") or []}
    jobs = [jb for sc in d["scenes"] for jb in sc["jobs"]]
    said = {(jb["id"], t["n"], what) for jb in jobs for t in jb["takes"] if t.get("made_with") for what in [
        t["made_with"]["prompt"]["v"], *(r["id"] for r in t["made_with"]["refs"])]}
    have = {(jb["id"], x["v"]) for jb in jobs for x in jb["prompt"]["versions"]}
    return {(jid, n, w) for jid, n, w in said if w in lib or (jid, w) in have}


@pytest.mark.parametrize("seed", range(6))
def test_no_revert_leaves_what_a_command_would_refuse(capsys, world, seed):
    """Random commands, then random reverts (of reverts too) with more commands among them. After each revert that goes through, every command that
    took the ledger's values before still takes them; no take loses what it was made with; no number is given twice."""
    rng = random.Random(seed)
    highest: dict = {}

    def numbers():
        d = ledger(world)
        for key, sl in fp.slots_of(d):
            fresh = [int(x["v"][1:]) for x in sl["versions"]]
            assert fp.next_vnum(sl) > highest.get(key, 0), key
            highest[key] = max([highest.get(key, 0), *fresh])
        return d

    prompt(capsys, world)
    package(world)

    def command() -> bool:
        args = a_command(rng, world)
        code, _, err = run(capsys, args[0], world, *args[1:])
        assert code in (0, 1), err
        numbers()
        return code == 0

    reverted = 0
    while sum(command() for _ in range(5)) and len(ledger(world)["log"]) < 60:
        pass
    before = objections(capsys, world)
    for _ in range(60):
        if rng.random() < 0.3 and sum(command() for _ in range(4)):
            before = objections(capsys, world)
        kept = used_by_takes(ledger(world))
        code, out, err = run(capsys, "revert", world, rng.choice([e["n"] for e in ledger(world)["log"] if e.get("n")][8:]))
        assert code in (0, 1), err
        if code:
            continue
        reverted += 1
        d = numbers()
        after = objections(capsys, world)
        assert {k: why for k, why in after.items() if k not in before} == {}, out
        assert kept <= used_by_takes(d), out
        before = after
    assert reverted > 5


# --------------------------------------------------------------------------- an edit in place, and a removal
def test_an_edit_in_place_and_a_removal_are_in_the_history_and_are_put_back(capsys, world, monkeypatch):
    story = lambda: ledger(world)["films"][0]["artifacts"]["story"]
    approved = last(world)["n"]
    monkeypatch.setenv("CLAUDECODE", "1")  # a session at the terminal: the entry, its note and the history agree on who
    ok(capsys, "art", world, "project", "story", "amend", "v1", touch(world / "new.md", "other words"), "--note", "shorter")
    monkeypatch.delenv("CLAUDECODE")
    amended = last(world)
    assert amended["by"] == "claude" and "story v1 amended by claude (was approved" in amended["event"]
    assert story()["versions"][0]["edited_by"] == story()["versions"][0]["notes"][-1]["by"] == "claude"
    v1 = world / "story/story_v001.md"
    undo(capsys, world)
    assert v1.read_text() == "one" and "edited" not in story()["versions"][0] and story()["versions"][0]["sha1"] == fp.file_sha1(v1)
    undo(capsys, world)  # and the undo is undone
    assert v1.read_text() == "other words" and story()["versions"][0]["edited_by"] == "claude"
    ok(capsys, "revert", world, amended["n"])
    assert v1.read_text() == "one"
    ok(capsys, "revert", world, last(world)["n"])
    ok(capsys, "art", world, "project", "story", "add", touch(world / "story/story_v002.md", "two"))
    ok(capsys, "art", world, "project", "story", "remove", "v1")
    removed = last(world)
    assert removed["by"] == "director" and "story v1 removed by director (was approved)" in removed["event"]
    assert not v1.exists()
    err = refused(capsys, world, approved)
    assert f"v1 was removed since, by change {removed['n']}. Undo that one first." in err
    undo(capsys, world)
    assert v1.read_text() == "other words" and [x["v"] for x in story()["versions"]] == ["v1", "v2"]
    ok(capsys, "art", world, "project", "story", "remove", "all")
    assert not story()["versions"] and not v1.exists()
    seen = [s["n"] for s in fp.history(ledger(world), "film:f01/story")]
    assert {amended["n"], removed["n"], last(world)["n"]} <= set(seen)
    ok(capsys, "art", world, "project", "story", "add", touch(world / "story/story_v003.md", "three"))
    assert story()["current"] == "v3"
    undo(capsys, world)  # taking an added version off the list is still a revert like any other, and so is its own revert
    undo(capsys, world)
    assert story()["current"] == "v3" and (world / "story/story_v003.md").is_file()


def test_what_an_edit_in_place_is_refused_for_is_one_of_the_ledgers_rules(capsys, world):
    ok(capsys, "art", world, "project", "story", "add", touch(world / "story/story_v002.md", "two"))
    L = fp.Ledger(str(world)).load()
    data = copy.deepcopy(L.data)
    for x in data["films"][0]["artifacts"]["story"]["versions"]:
        x["sha1"] = "0" * 40
    said = [text for key, text in fp.ledger_problems(L, data).items() if key[0] == "amend"]
    assert len(said) == 1 and "only the current version is edited in place" in said[0]  # v1; v2 may be
    assert not [k for k in fp.ledger_problems(L, L.data) if k[0] == "amend"]
