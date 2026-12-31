"""Review on arrival (arrivals.py, desk/arrival_runs.py): what the director adds to a film whose switch is on goes to Gemini
by itself, once: E36. Stand-ins only: nothing is sent anywhere."""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import time
from pathlib import Path

import pytest

from world_file import picture_of, read_world  # noqa: E402
from test_film_desk import desk  # noqa: F401  (a fixture)
from test_film_desk_runs import TOOLS, until, runs, rw, touch  # noqa: F401
import runs_base  # noqa: E402
from film_production import fp
from test_find import NODE, page_code

NOTHING = {"waiting": [], "going": None, "left": [], "sent": []}
ANA = "FILE CHECK: ana_sheet.png: opened yes\nFILE CHECK: hall.png: opened yes\n"


@pytest.fixture
def w(rw, monkeypatch):  # noqa: F811
    """The review desk with the real fp behind it; film f01 holds s01."""
    monkeypatch.setenv("FILM_FP", str(Path(fp.__file__).resolve()))
    for k in ("CLAUDECODE", "FILM_DESK_PRESS", "FILM_DESK_PANEL"):
        monkeypatch.delenv(k, raising=False)

    def do(*argv, by="director", code=0):
        with monkeypatch.context() as m:
            if by == "claude":
                m.setenv("CLAUDECODE", "1")
            assert (fp.main([argv[0], str(rw.p), *map(str, argv[1:])]) or 0) == code, argv

    n = iter(range(2, 99))

    def take(**k):
        f = touch(rw.p / f"jobs/j_a/take_{(i := next(n))}.mp4", bytes([i]) * 200)
        do("take", "j_a", "add", f, **k)
        return f"take:j_a/{i}"

    def look(rounds=1):
        for _ in range(rounds):
            rw.mgr.arrivals.look()
            until(lambda: not (rw.p / "takes/runs/review.json").exists(), timeout=30)
        rw.mgr.arrivals.look()
        return rw.mgr.status("proj")["review"]["arrivals"]

    rw.do, rw.take, rw.look = do, take, look
    rw.on = lambda: do("film", "set", "f01", "--review-arrivals", "on")
    rw.data = lambda: read_world(rw.p)
    rw.items = lambda: [r["item"] for r in rw.data().get("reports") or []]
    return rw


def test_off_by_default_and_only_the_director_turns_it_on(w, capsys):
    w.take()
    assert w.look() is None and w.sent() == [] and "review_arrivals" not in w.data()["films"][0]
    w.do("film", "set", "f01", "--review-arrivals", "on", by="claude", code=1)
    w.do("film", "add", "--title", "B", "--review-arrivals", "on", code=1)
    assert "only the director turns it on or off" in capsys.readouterr().err
    assert len(w.data()["films"]) == 1 and w.look() is None


def test_what_the_director_adds_goes_once_and_what_was_there_or_claude_adds_does_not(w):
    old = w.take()
    w.on()
    assert w.look()["films"] == {"f01": NOTHING}
    new, _ = w.take(), w.take(by="claude")
    st = w.look(3)
    assert w.items() == [new] and len(w.sent()) == 1 and old not in w.items()
    [gone] = st["films"]["f01"].pop("sent")
    assert gone["key"] == new and gone["said"] is None and re.fullmatch(r"\d+ files?, [\d.]+ (KB|MB)", gone["what"]) and gone["at"].startswith("20")
    assert st == {"films": {"f01": {"waiting": [], "going": None, "left": []}}, "stopped": None, "held": None, "tool": True}
    w.on()  # pressed again: nothing starts over
    w.look(2)
    assert len(w.sent()) == 1
    w.do("film", "set", "f01", "--review-arrivals", "off")
    w.take()
    assert w.look()["films"] == {"f01": {**NOTHING, "sent": [gone]}} and len(w.sent()) == 1  # off, and what went stays told
    w.on()  # what came while it was off was not asked for
    assert w.look()["films"]["f01"]["waiting"] == [] and len(w.sent()) == 1


def test_pictures_of_a_scene_a_shot_and_the_library_arrive_and_a_guide_and_a_sheet_do_not(w):
    w.on()
    w.do("art", "s01", "stills", "add", touch(w.p / "stills/s01/v002/s01_01_a.png", b"n" * 50).parent)
    w.do("art", "s01_01", "board", "add", touch(w.p / "boards/new.png", b"b" * 50))
    w.do("ref", "add", touch(w.p / "refs/lamp.png", b"l" * 50), "--about", "a lamp", "--scene", "s01")
    w.do("ref", "add", touch(w.p / "refs/other.png", b"o" * 50), "--about", "no film's")
    w.do("art", "s01", "blockout", "add", touch(w.p / "blockout/s01/guide_v002.mp4", b"g" * 50))
    w.do("cast", "set", "Ana", "--sheet", touch(w.p / "cast/ana2.png", b"a" * 50))
    w.look(5)
    lamp = next(x["id"] for x in w.data()["library"] if x["path"] == "refs/lamp.png")
    assert sorted(w.items()) == [f"library:{lamp}", "rung:s01/stills", "shot:s01_01"]


def test_what_is_ruled_replaced_or_put_back_before_its_turn_is_not_sent(w):
    w.do("ref", "add", touch(w.p / "refs/lamp.png", b"l" * 50), "--about", "a lamp", "--scene", "s01")
    n = w.data()["log"][-1]["n"]
    w.on()
    ruled = w.take()
    w.do("take", "j_a", ruled.rpartition("/")[2], "reject")
    w.do("art", "s01", "stills", "add", touch(w.p / "stills/s01/v002/s01_01_a.png", b"1" * 50).parent)
    w.do("art", "s01", "stills", "add", touch(w.p / "stills/s01/v003/s01_01_a.png", b"2" * 50).parent)
    w.do("revert", n)
    w.do("revert", w.data()["log"][-1]["n"])  # the picture is back, by a revert: not an arrival
    w.look(3)
    [r] = w.data()["reports"]
    assert (r["item"], r["of"]) == ("rung:s01/stills", "stills/s01/v003/s01_01_a.png")
    assert w.data()["library"][-1]["path"] == "refs/lamp.png"


def test_a_scene_moved_into_the_film_brings_nothing_that_was_in_it(w):
    w.do("film", "add", "--title", "B")
    w.do("film", "set", "f02", "--review-arrivals", "on")
    w.take()
    w.do("scene", "set", "s01", "--film", "f02")
    assert w.look()["films"] == {"f02": NOTHING}
    new = w.take()
    w.look(2)
    assert w.items() == [new]


def test_a_variant_starts_with_it_off_and_what_waits_in_the_parent_still_goes(w):
    w.on()
    w.do("ref", "add", touch(w.p / "refs/lamp.png", b"l" * 50), "--about", "a lamp", "--scene", "s01")
    new = w.take()
    w.do("film", "fork", "f01")
    d = w.data()
    lamp = next(x for x in d["library"] if x["path"] == "refs/lamp.png")
    assert d["films"][1]["forked_from"]["film"] == "f01" and "review_arrivals" not in d["films"][1] and len(lamp["scenes"]) == 2
    assert fp.film_facts(fp.Ledger(str(w.p)).load(), "f02")["review_arrivals"] is None
    st = w.look(3)
    assert sorted(w.items()) == [f"library:{lamp['id']}", new] and list(st["films"]) == ["f01"]


@pytest.mark.parametrize("change", [
    lambda f, log: f["review_arrivals"].update(go="0" * 32), lambda f, log: f["review_arrivals"].update(go="../../x"),
    lambda f, log: log[-1].update(by="claude"), lambda f, log: log[-1].pop("changes"), lambda f, log: log[-1].update(n="x"),
    lambda f, log: f.update(review_arrivals=True), lambda f, log: f.update(review_arrivals={"world": 3})])
def test_a_switch_the_director_did_not_turn_on_here_is_off(w, change):
    w.on()
    d = w.data()
    change(d["films"][0], d["log"])
    (w.p / "production.json").write_text(json.dumps(d), encoding="utf-8")
    w.take()
    assert w.look() is None and w.sent() == []
    L = fp.Ledger(str(w.p)).load()
    assert fp.film_facts(L, "f01")["review_arrivals"] is None
    time.sleep(1.1)  # a later press: its stamp is in whole seconds
    w.on()  # the director's press makes it theirs, from now on
    new = w.take()
    w.look(2)
    assert w.items() == [new]


def test_reverting_off_does_not_turn_it_on(w):
    w.on()
    w.do("film", "set", "f01", "--review-arrivals", "off")
    w.do("revert", w.data()["log"][-1]["n"])  # its words never said that anything would be uploaded
    w.take()
    assert w.look() is None and w.sent() == [] and fp.film_facts(fp.Ledger(str(w.p)).load(), "f01")["review_arrivals"] is None


@pytest.mark.parametrize("mode, words", [("quota", "used up"), ("signin", "sign"), ("credits-spent", "AI credits")])
def test_a_stop_waits_for_go_on_and_then_sends_what_was_not_read(w, monkeypatch, mode, words):
    w.on()
    one, two = w.take(), w.take()
    monkeypatch.setenv("STUB_MODE", mode)
    st = w.look(3)
    assert len(w.sent()) == 1 and words in st["stopped"] and st["films"]["f01"]["waiting"] == [one, two]
    monkeypatch.setenv("STUB_MODE", "ok")
    assert w.look() == st and len(w.sent()) == 1
    assert w.mgr.arrivals.go_on("proj") == {"ok": True} and w.mgr.status("proj")["review"]["arrivals"]["stopped"] is None
    w.look(3)
    assert w.items() == [one, two] and len(w.sent()) == 3


def test_one_turned_away_for_the_moment_goes_again_by_itself_and_not_for_ever(w, monkeypatch):
    w.on()
    one = w.take()
    monkeypatch.setenv("STUB_MODE", "busy")
    st = w.look(3)
    assert st["stopped"] is None and "goes again by itself in 5 minutes" in st["held"] and st["films"]["f01"]["waiting"] == [one]
    assert len(w.sent()) == 1 and st["films"]["f01"]["left"] == []
    monkeypatch.setattr(runs.arrival_runs, "LATER_MIN", (0, 0))
    w.mgr.arrivals.go_on("proj")
    st = w.look(5)
    assert [x["said"] for x in st["films"]["f01"]["sent"]][-1] == "Gemini turned it away for the moment."  # goes by itself
    assert len(w.sent()) == 4 and "turned it away for the moment" in st["stopped"] and st["films"]["f01"]["waiting"] == [one]
    monkeypatch.setenv("STUB_MODE", "ok")
    w.mgr.arrivals.go_on("proj")
    w.look(2)
    assert w.items() == [one]


def sent_files(w):
    return [[n for n, _ in json.loads(x)["files"]] for x in w.sent()]


def test_a_picture_claude_put_there_does_not_go_with_the_directors_take(w):
    w.on()
    w.do("cast", "set", "Ana", "--sheet", touch(w.p / "cast/by_turn.png", b"T" * 70), by="claude")
    w.do("ref", "add", touch(w.p / "refs/claude.png", b"C" * 90), "--about", "x", "--cast", "Ana", by="claude")
    w.do("job", "s01", "ref", "j_a", "add", w.data()["library"][-1]["id"], "--role", "character", by="claude")
    w.take()
    w.look(2)
    [files] = sent_files(w)
    assert "hall.png" in files and not {"by_turn.png", "claude.png"} & set(files)  # the plate was there before the switch
    report = (w.p / w.data()["reports"][-1]["path"]).read_text(encoding="utf-8")
    assert "the sheet of Ana: Claude added it after the switch went on" in report
    assert "; not sent: the sheet of Ana: Claude added it" in w.look(0)["films"]["f01"]["sent"][0]["what"]  # and on the film's row
    page = w.mgr.review_prepare("proj", "take:j_a/2")  # a press sends what its list shows
    assert "cast/by_turn.png" in [f["name"] for f in page["files"]]
    w.mgr.review_cancel("proj", page["quote"])
    w.do("cast", "set", "Ana", "--sheet", touch(w.p / "cast/mine.png", b"M" * 70))
    w.take()
    w.look(2)
    assert "mine.png" in sent_files(w)[-1]
    w.do("cast", "set", "Ana", "--sheet", w.p / "cast/by_turn.png", by="claude")
    w.do("revert", w.data()["log"][-1]["n"])  # back to the director's own, by the director
    w.take()
    w.look(2)
    assert "mine.png" in sent_files(w)[-1]


def test_a_library_picture_the_director_added_goes_only_when_they_put_it_on_the_job(w):
    w.do("cast", "set", "Ana", "--sheet", "")
    w.on()
    w.do("ref", "add", touch(w.p / "refs/lamp.png", b"l" * 50), "--about", "x", "--cast", "Ana")
    rid = w.data()["library"][-1]["id"]
    w.do("job", "s01", "ref", "j_a", "add", rid, "--role", "character", by="claude")
    w.take()
    w.look(2)
    assert "lamp.png" not in sent_files(w)[-1]
    w.do("job", "s01", "ref", "j_a", "remove", rid)
    w.do("job", "s01", "ref", "j_a", "add", rid, "--role", "character")
    w.take()
    w.look(2)
    assert "lamp.png" in sent_files(w)[-1]


def test_no_file_outside_the_world_goes_without_a_press(w, tmp_path):
    out = touch(tmp_path / "private/passport.png", b"SECRET" * 30)
    w.do("cast", "set", "Ana", "--sheet", out)
    w.on()
    w.take()
    w.do("ref", "add", touch(tmp_path / "private/lamp.png", b"l" * 50), "--about", "a lamp", "--scene", "s01")
    st = w.look(3)
    assert len(w.sent()) == 1 and "passport.png" not in sent_files(w)[0]
    assert "not in the world's folder" in json.dumps(st["films"]["f01"]["left"]) or not Path(w.data()["library"][-1]["path"]).is_absolute()


@pytest.mark.parametrize("odd", [None, "", "yesterday", 5])
def test_a_switch_with_no_date_is_off_everywhere(w, odd):
    w.on()
    d = w.data()
    d["films"][0]["review_arrivals"].pop("on_since") if odd is None else d["films"][0]["review_arrivals"].update(on_since=odd)
    (w.p / "production.json").write_text(json.dumps(d), encoding="utf-8")
    assert fp.film_facts(fp.Ledger(str(w.p)).load(), "f01")["review_arrivals"] is None
    assert w.mgr._job_gate(w.p, w.p / "jobs/j_a")["sends"]["arrival"] is False
    w.take()
    w.look(2)
    assert w.sent() == []


def test_a_stopped_review_leaves_no_copy_behind(w, monkeypatch, tmp_path):
    temp = tmp_path / "T"
    temp.mkdir()
    for k in ("TEMP", "TMP", "TMPDIR"):
        monkeypatch.setenv(k, str(temp))
    monkeypatch.setattr(tempfile, "tempdir", None)
    monkeypatch.setenv("STUB_SLEEP", "30")
    q = w.mgr.review_prepare("proj", "take:j_a/1")
    w.mgr.review_start("proj", q["quote"])
    until(lambda: any(runs.arrival_runs.review_run.HANDED in f.read_text(encoding="utf-8") for f in (w.p / "takes/runs").glob("review_*.log")), timeout=20)
    assert list(temp.glob("film_review_*/*"))
    w.mgr.review_stop("proj")
    until(lambda: not (w.p / "takes/runs/review.json").exists(), timeout=20)
    assert list(temp.glob("film_review_*")) == []
    touch(temp / f"film_review_{'a' * 32}/take_1.mp4", b"left")  # one that was ended while no desk ran
    w.mgr.arrivals.watch()
    until(lambda: not list(temp.glob("film_review_*")), timeout=10)


def test_a_description_is_not_the_facts_a_picture_waits_for(w):
    w.on()
    w.do("ref", "add", touch(w.p / "refs/lamp.png", b"l" * 50), "--about", "a lamp", "--scene", "s01")
    key = f"library:{w.data()['library'][-1]['id']}"
    q = w.mgr.review_prepare("proj", key, None, "describe")
    w.mgr.review_start("proj", q["quote"])
    until(lambda: not (w.p / "takes/runs/review.json").exists(), timeout=30)
    assert w.look()["films"]["f01"]["sent"] == [] or len(w.sent()) == 2
    w.look(2)
    assert [(r["item"], r.get("brief")) for r in w.data()["reports"]] == [(key, "describe"), (key, None)] and len(w.sent()) == 2


def test_what_was_sent_is_kept_with_what_came_of_it_and_a_refused_one_was_not_sent(w, monkeypatch):
    w.on()
    one = w.take()
    w.look(2)
    [r] = w.data()["reports"]
    head = (w.p / r["path"]).read_text(encoding="utf-8")
    assert "- sent by: the review on arrival of film f01, not a press\n" in head
    monkeypatch.setenv("STUB_MODE", "error")
    two = w.take()
    st = w.look(2)["films"]["f01"]
    assert [(x["key"], x["said"]) for x in st["sent"]] == [(two, runs_base.REVIEW_END["failed"]), (one, None)]
    rec = json.loads((w.p / "takes/runs/arrivals.json").read_text(encoding="utf-8"))
    assert [x["film"] for x in rec["sent"]] == ["f01", "f01"]
    # a run that ended before the tool was started handed nothing over
    monkeypatch.setenv("STUB_FFMPEG_FAIL", "proxy")
    monkeypatch.setattr(runs.arrival_runs.Arrivals, "_handed", staticmethod(lambda pdir, g: None))
    w.take()
    assert len(w.look(2)["films"]["f01"]["sent"]) == 2


@pytest.mark.parametrize("log, what", [("x\nhanded to Gemini's tool: 2 files, 1.4 MB\nreport: r\n", "2 files, 1.4 MB"),
                                       ("  not sent: words of the prompt\nsends:\n  a.mp4 (1.4 MB) as a.mp4, as it is\n  not sent: the sheet of Bo: Claude added it\n"
                                        "handed to Gemini's tool: 1 file, 1.4 MB\n", "1 file, 1.4 MB; not sent: the sheet of Bo: Claude added it"),
                                       ("refused: it changed; nothing was sent\n", None), (None, "")])
def test_whether_anything_left_this_pc_is_read_from_the_runs_log(tmp_path, log, what):
    if log is not None:
        touch(tmp_path / "a.log", log)
    assert runs.arrival_runs.Arrivals._handed(tmp_path, {"log": "a.log"}) == what
    assert runs.arrival_runs.Arrivals._handed(tmp_path, {}) == ""  # a record of before


def test_a_record_of_before_the_list_goes_on(w):
    w.on()
    touch(w.p / "takes/runs/arrivals.json", '{"tried": {}, "going": null, "stopped": null, "failures": 0}')
    new = w.take()
    assert [x["key"] for x in w.look(2)["films"]["f01"]["sent"]] == [new]


def test_a_failure_is_named_and_not_sent_again_and_two_in_a_row_stop_the_rest(w, monkeypatch):
    w.on()
    keys = [w.take() for _ in range(3)]
    monkeypatch.setenv("STUB_MODE", "error")
    st = w.look(4)
    assert len(w.sent()) == 2 and st["stopped"] == runs_base.REVIEW_END["failed"]
    assert [x["key"] for x in st["films"]["f01"]["left"]] == keys[:2] and st["films"]["f01"]["waiting"] == keys[2:]
    monkeypatch.setenv("STUB_MODE", "ok")
    w.mgr.arrivals.go_on("proj")
    w.look(3)
    assert w.items() == keys[2:] and len(w.sent()) == 3


def test_it_stands_back_while_the_director_reviews_and_when_the_tool_is_not_here(w, monkeypatch, tmp_path):
    w.on()
    new = w.take()
    q = w.mgr.review_prepare("proj", "take:j_a/1")  # the director reads what would go
    st = w.look(2)
    assert w.sent() == [] and st["films"]["f01"]["waiting"] == [new]
    assert w.mgr.review_start("proj", q["quote"])["ok"]  # and their quote still holds
    w.look(3)
    assert w.items() == ["take:j_a/1", new]
    w.mgr.reviewer_tool = str(tmp_path / "none.exe")
    w.take()
    st = w.look(2)
    assert len(w.sent()) == 2 and st["tool"] is False and len(st["films"]["f01"]["waiting"]) == 1


def test_it_waits_while_paid_credits_are_on_and_goes_on_by_itself_when_they_are_off(w, monkeypatch, tmp_path):
    home = tmp_path / "home"
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))
    kept = touch(home / ".gemini/antigravity-cli/settings.json", '{"useG1Credits": true}')
    w.on()
    keys = [w.take(), w.take(), w.take()]
    st = w.look(3)
    assert w.sent() == [] and "antigravity-cli/settings.json has them on" in st["held"] and st["stopped"] is None
    assert st["films"]["f01"] == {"waiting": keys, "going": None, "left": [], "sent": []}
    touch(kept, '{"useG1Credits": false}')
    st = w.look(4)
    assert w.items() == keys and st["held"] is None


def test_a_desk_that_closed_on_a_review_neither_loses_nor_repeats_it(w, monkeypatch):
    w.on()
    key = w.take()
    monkeypatch.setenv("STUB_SLEEP", "2")
    w.mgr.arrivals.look()
    until(lambda: w.sent() or w.mgr.status("proj")["review"]["busy"], timeout=20)
    w.mgr.shutdown()  # this desk ends; the tool goes on
    other = runs.RunManager(w.projects, None, TOOLS, reviewer_tool=str(w.agy))
    other.arrivals.look()
    assert other.status("proj")["review"]["arrivals"]["films"]["f01"]["going"] == key
    until(lambda: w.items() and not (w.p / "takes/runs/review.json").exists(), timeout=40)
    for _ in range(3):
        other.arrivals.look()
    st = other.status("proj")["review"]["arrivals"]
    assert w.items() == [key] and len(w.sent()) == 1 and {**st["films"]["f01"], "sent": []} == NOTHING
    # one whose end nobody saw is named, never sent again
    late = w.take()
    rec = json.loads((w.p / "takes/runs/arrivals.json").read_text(encoding="utf-8"))
    n = w.data()["log"][-1]["n"]
    rec["going"] = {"id": f"{n}:{late}", "key": late, "path": w.data()["scenes"][0]["jobs"][0]["takes"][-1]["path"],
                    "date": "2026-12-22T00:00:00Z", "run": "gone"}
    (w.p / "takes/runs/arrivals.json").write_text(json.dumps(rec), encoding="utf-8")
    for _ in range(3):
        other.arrivals.look()
    [left] = other.status("proj")["review"]["arrivals"]["films"]["f01"]["left"]
    assert left["key"] == late and "not sent again" in left["said"] and len(w.sent()) == 1
    assert other.status("proj")["review"]["arrivals"]["stopped"] == "How the last one ended is not known."  # and nothing after it goes
    other.shutdown()


def test_two_desks_never_work_one_row_and_a_stop_seen_by_one_holds_both(w, monkeypatch):
    w.on()
    one, two = w.take(), w.take()
    other = runs.RunManager(w.projects, None, TOOLS, reviewer_tool=str(w.agy))
    monkeypatch.setenv("STUB_MODE", "quota")
    monkeypatch.setenv("STUB_SLEEP", "1.5")
    w.mgr.arrivals.look()
    late = time.monotonic() + 60
    while time.monotonic() < late:  # the other desk looks, and settles the run's marker, all the while: until the run has ended
        other.arrivals.look()
        other.status("proj")
        if not (w.p / "takes/runs/review.json").exists():
            break
        assert "Another desk" in other.status("proj")["review"]["arrivals"]["held"]
        time.sleep(0.1)
    until(lambda: w.mgr._review_runs["proj"]["state"] != "running", timeout=20)  # the desk that started it has seen it end too
    monkeypatch.setenv("STUB_MODE", "ok")
    for d in (other, w.mgr, other, w.mgr, other):
        d.arrivals.look()
    assert len(w.sent()) == 1 and all("used up" in d.status("proj")["review"]["arrivals"]["stopped"] for d in (other, w.mgr))
    other.arrivals.go_on("proj")  # pressed on either desk, for whichever takes the row
    w.look(3)
    assert w.items() == [one, two]
    other.shutdown()


def test_the_director_stops_the_one_that_goes_and_the_row_waits(w, monkeypatch):
    w.on()
    one, two = w.take(), w.take()
    with pytest.raises(runs.RunError, match="no review is going"):
        w.mgr.review_stop("proj")
    monkeypatch.setenv("STUB_SLEEP", "30")
    w.mgr.arrivals.look()
    until(lambda: any(runs.arrival_runs.review_run.HANDED in f.read_text(encoding="utf-8") for f in (w.p / "takes/runs").glob("review_*.log")), timeout=20)
    began = time.monotonic()
    assert w.mgr.review_stop("proj") == {"ok": True}
    until(lambda: not (w.p / "takes/runs/review.json").exists(), timeout=15)
    assert time.monotonic() - began < 15
    monkeypatch.setenv("STUB_SLEEP", "0")
    st = w.look(2)
    assert st["stopped"] == "You stopped the last one." and st["films"]["f01"]["waiting"] == [two] and w.items() == []
    assert st["films"]["f01"]["left"] == [{"key": one, "said": runs_base.REVIEW_END["stopped"]}]
    w.mgr.arrivals.go_on("proj")
    w.look(3)
    assert w.items() == [two] and len(w.sent()) == 1  # the stand-in notes a call when it answers: the stopped one never did


def test_nothing_goes_while_a_turn_runs_or_when_it_is_turned_off_during_the_dry_run(w, monkeypatch):
    w.on()
    new = w.take()
    w.mgr.arrivals.turn = lambda world: True
    st = w.look(2)
    assert w.sent() == [] and "A conversation is running" in st["held"] and st["films"]["f01"]["waiting"] == [new]
    w.mgr.arrivals.turn = lambda world: False
    real = w.mgr._review_prepare

    def meanwhile(change):
        def prepare(*a, **k):
            q = real(*a, **k)
            change()
            return q
        return prepare
    monkeypatch.setattr(w.mgr, "_review_prepare", meanwhile(lambda: setattr(w.mgr.arrivals, "turn", lambda world: True)))
    w.look(1)
    w.mgr.arrivals.turn = lambda world: False
    monkeypatch.setattr(w.mgr, "_review_prepare", meanwhile(lambda: w.do("film", "set", "f01", "--review-arrivals", "off")))
    w.look(1)
    assert w.sent() == [] and w.items() == []


def test_only_what_was_registered_goes(w):
    w.on()
    one = w.take()
    touch(w.p / w.data()["scenes"][0]["jobs"][0]["takes"][-1]["path"], b"other" * 50)  # overwritten while it waits
    folder = touch(w.p / "stills/s01/v002/s01_01_a.png", b"n" * 50).parent
    w.do("art", "s01", "stills", "add", folder)
    touch(folder / "holiday.png", b"h" * 50)
    st = w.look(3)["films"]["f01"]
    assert w.sent() == [] and [x["key"] for x in st["left"]] == [one, "rung:s01/stills"] and st["waiting"] == []
    assert all("not what was added" in x["said"] for x in st["left"])
    # a sheet that was replaced in its place stays here, and the take goes without it
    touch(w.p / picture_of(w.data(), "Ana"), b"someone else" * 9)
    new = w.take()
    w.look(2)
    names = [n for n, _ in json.loads(w.sent()[0])["files"]]
    [r] = w.data()["reports"]
    text = (w.p / r["path"]).read_text(encoding="utf-8")
    assert w.items() == [new] and not any("ana" in n for n in names) and "the sheet of Ana: what is in its place now" in text


def test_an_archive_and_a_copied_folder_start_with_it_off(w, tmp_path):
    w.on()
    kept = tmp_path / "kept"
    shutil.copytree(w.p, kept)
    root = tmp_path / "elsewhere/projects"
    shutil.copytree(w.p, root / "proj")  # another projects folder, the same name
    assert fp.film_facts(fp.Ledger(str(root / "proj")).load(), "f01")["review_arrivals"] is None
    assert w.look()["films"] == {"f01": NOTHING}
    shutil.rmtree(w.p)
    shutil.copytree(kept, w.p)  # the folder is deleted and its copy, still on, put in its place under the same name
    w.take()
    assert w.look(2) is None and w.sent() == [] and fp.film_facts(fp.Ledger(str(w.p)).load(), "f01")["review_arrivals"] is None


def test_a_ledger_put_back_from_before_it_went_off_does_not_turn_it_on(w):
    w.on()
    was = (w.p / "production.json").read_bytes()
    w.do("film", "set", "f01", "--review-arrivals", "off")
    (w.p / "production.json").write_bytes(was)
    w.take()
    assert w.look(2) is None and w.sent() == []


def test_turning_a_copy_on_or_off_leaves_the_one_it_was_copied_from(w):
    w.on()
    twin = w.p.parent / "twin"
    shutil.copytree(w.p, twin)
    for x in ("off", "on", "off"):
        assert not fp.main(["film", str(twin), "set", "f01", "--review-arrivals", x])
        assert fp.film_facts(fp.Ledger(str(w.p)).load(), "f01")["review_arrivals"]


def test_a_waiting_picture_whose_scenes_are_edited_stays_in_the_row(w):
    w.do("scene", "add", "s09", "--name", "Nine")
    w.on()
    w.do("ref", "add", touch(w.p / "refs/lamp.png", b"l" * 50), "--about", "a lamp", "--scene", "s01")
    rid = w.data()["library"][-1]["id"]
    w.do("ref", "set", rid, "--scene", "s09")
    w.look(2)
    assert w.items() == [f"library:{rid}"]


def test_a_record_that_cannot_be_read_is_said_and_go_on_starts_a_new_one(w):
    w.on()
    old = w.take()
    f = touch(w.p / "takes/runs/arrivals.json", '{"tried"')
    st = w.look(2)
    assert "cannot read its list" in st["stopped"] and st["films"]["f01"]["waiting"] == [old] and w.sent() == []
    w.mgr.arrivals.go_on("proj")
    st = w.look(2)
    assert st["stopped"] is None and "may have been sent already" in st["films"]["f01"]["left"][0]["said"] and w.sent() == []
    assert (f.parent / "arrivals_unread_1.json").read_text() == '{"tried"'
    new = w.take()
    w.look(2)
    assert w.items() == [new]


@pytest.mark.parametrize("text", ["", "[]", '{"tried": []}', '{"tried": {"a": 1}, "going": null, "stopped": null, "failures": 0}',
                                  '{"tried": {}, "going": null, "stopped": null, "failures": 0, "sent": [1]}'])
def test_a_record_that_cannot_be_read_sends_nothing(w, text):
    w.on()
    w.take()
    touch(w.p / "takes/runs/arrivals.json", text)
    w.look(2)
    assert w.sent() == []


def test_a_picture_the_review_does_not_read_is_named_not_mistaken_for_another(w):
    w.do("art", "s01_01", "board", "add", touch(w.p / "boards/real.png", b"r" * 50))
    w.on()
    w.do("art", "s01_01", "paint", "add", touch(w.p / "boards/paint.png", b"p" * 50))  # its board stands before it
    st = w.look(2)
    assert w.sent() == [] and st["films"]["f01"]["left"] == [
        {"key": "shot:s01_01", "said": "A review of this shot reads its board, not this picture."}]


def test_the_desk_turns_it_on_but_not_during_a_turn_of_that_world(desk):  # noqa: F811
    same = {"Sec-Fetch-Site": "same-origin"}
    on = {"op": "film.set", "fid": "f01", "review_arrivals": True}
    status, out, _ = desk.post("/api/projects/alpha/set", on, headers=same)
    assert status == 200, out
    film = lambda: desk.get("/api/projects/alpha")[1]["films"][0]  # noqa: E731
    assert film()["review_arrivals"] and desk.get("/api/projects/alpha/run")[1]["review"]["arrivals"] is None  # no watch here
    assert desk.post("/api/projects/alpha/review/go-on", {}, headers=same)[0] == 200
    assert desk.post("/api/projects/alpha/review/go-on", {}, headers={"Sec-Fetch-Site": "cross-site"})[0] == 403
    off = {**on, "review_arrivals": False}
    desk.app.runs["alpha"] = object()
    assert desk.post("/api/projects/alpha/set", on, headers=same)[0] == 409  # it starts uploads
    assert film()["review_arrivals"] and desk.post("/api/projects/alpha/set", off, headers=same)[0] == 200  # off stops them: at any time
    assert not film()["review_arrivals"] and desk.post("/api/projects/alpha/set", on, headers=same)[0] == 409
    desk.app.runs["elsewhere"] = desk.app.runs.pop("alpha")
    assert desk.post("/api/projects/alpha/set", on, headers=same)[0] == 200
    desk.app.runs.clear()


def test_a_desk_that_starts_watches_for_what_arrives_and_waits_for_a_turn(tmp_path, monkeypatch, capsys):
    import test_film_desk as t
    apps, began = [], []

    def serve(app):
        apps.append(app)

        def forever():
            raise KeyboardInterrupt
        return type("Httpd", (), {"serve_forever": staticmethod(forever), "server_close": staticmethod(lambda: None)})
    monkeypatch.setattr(t.server, "make_server", serve)
    monkeypatch.setattr(runs.arrival_runs.Arrivals, "watch", lambda self: began.append(self))
    assert t.server.main(["--projects", str(tmp_path), "--no-open", "--port", "8899"]) == 0
    [app] = apps
    assert began == [app.paid.arrivals] and app.paid.arrivals.turn("alpha") is False
    app.runs["alpha"] = object()
    assert app.paid.arrivals.turn("alpha") is True and app.paid.arrivals.turn("beta") is False


@NODE
def test_the_films_page_says_what_waits_goes_and_was_not_read(tmp_path):
    film = {"waiting": ["take:j/1"], "going": None, "left": []}
    given = [None, {"films": {}}, {"films": {"f01": film}, "stopped": None, "tool": True},
             {"films": {"f01": {**film, "waiting": []}}, "stopped": None, "tool": True},
             {"films": {"f01": {**film, "going": "take:j/2"}}, "stopped": None, "tool": True},
             {"films": {"f01": film}, "stopped": None, "held": "Credits are on", "tool": True},
             {"films": {"f01": film}, "stopped": "The quota.", "tool": True}, {"films": {"f01": film}, "stopped": None, "tool": False}]
    code = "const { arrivalWords } = await import('./js/arrivals.js'); out(DATA.map((x) => arrivalWords(x, 'f01').state));"
    assert page_code(tmp_path, code, given) == [
        *["The desk looks for new ones every few seconds."] * 2, "1 waits for a review.", "Nothing waits for a review.",
        {"key": "take:j/2", "waits": "1 waits"}, "Nothing is sent now; 1 waits. Credits are on.", "Stopped; 1 waits. The quota.",
        "The Gemini tool is not on this PC, so nothing is sent; 1 waits."]


@NODE
def test_one_that_was_sent_and_not_read_is_listed_once(tmp_path):
    left = [{"key": "take:j/1", "said": "You stopped it."}, {"key": "take:j/2", "said": "Its file changed."}]
    st = {"films": {"f01": {**NOTHING, "left": left, "sent": [{"key": "take:j/1", "at": "2026-12-22T09:00:00Z", "what": "1 file, 90 KB", "said": "You stopped it."}]}}, "tool": True}
    code = "const { arrivalWords } = await import('./js/arrivals.js'); const w = arrivalWords(DATA, 'f01'); out([w.left, w.sent]);"
    assert page_code(tmp_path, code, st) == [left[1:], st["films"]["f01"]["sent"]]


@NODE
def test_the_films_page_lists_what_was_sent_and_the_switch_says_what_is_never_sent(tmp_path):
    sent = [{"key": "take:j/2", "at": "2026-12-22T10:00:00Z", "what": "2 files, 1.4 MB", "said": None},
            {"key": "take:j/1", "at": "2026-12-22T09:00:00Z", "what": "", "said": "The review failed; no report was kept."}]
    code = ("const { sentWords, ARRIVALS_HINT } = await import('./js/arrivals.js');"
            "out([sentWords(DATA, null).map((x) => x.words), sentWords(null, null), ARRIVALS_HINT]);")
    [two, one], none, hint = page_code(tmp_path, code, sent)
    assert two.startswith("take j/2, ") and two.endswith(", 2 files, 1.4 MB") and one.endswith(": The review failed; no report was kept.")
    assert none == [] and all(x in hint for x in ("without asking again", "is not sent", "drops what waits")) and hint.count(". ") <= 2


@NODE
def test_a_run_that_makes_a_take_says_it_goes_on_to_google(w, tmp_path):
    code = "const { goesOn } = await import('./js/arrivals.js'); out(DATA.map((s) => goesOn(s)));"
    gate = lambda: w.mgr._job_gate(w.p, w.p / "jobs/j_a")["sends"]["arrival"]  # noqa: E731
    off = gate()
    w.on()
    assert (off, gate()) == (False, True)
    on, *none = page_code(tmp_path, code, [{"arrival": True}, {"arrival": False}, {}, None])
    assert "uploaded to Google" in on and none == ["", "", ""]


@pytest.mark.parametrize("by", ["director", "claude"])
def test_a_scene_moved_into_the_film_brings_no_library_picture_along(w, by):
    w.do("film", "add", "--title", "B")
    w.do("scene", "add", "s02", "--name", "Later", "--film", "f02")
    w.on()  # f01 only
    w.do("ref", "add", touch(w.p / "refs/private.png", b"l" * 50), "--about", "for the other film", "--scene", "s02")
    assert w.look(1)["films"] == {"f01": NOTHING}
    w.do("scene", "set", "s02", "--film", "f01", by=by)
    assert w.look(2)["films"] == {"f01": NOTHING} and w.sent() == []
    w.do("ref", "add", touch(w.p / "refs/new.png", b"n" * 50), "--about", "of now", "--scene", "s02")  # what is added there now goes
    w.look(2)
    assert w.items() == [f"library:{w.data()['library'][-1]['id']}"]


@pytest.mark.parametrize("by", ["director", "claude"])
def test_a_picture_that_is_linked_or_registered_again_did_not_arrive(w, by):
    w.do("scene", "add", "s09", "--name", "Nine")
    old = touch(w.p / "refs/old.png", b"o" * 50)
    w.do("ref", "add", old, "--about", "there before")
    w.on()
    w.do("ref", "add", touch(w.p / "refs/loose.png", b"q" * 50), "--about", "in no film")
    for r in w.data()["library"][-2:]:
        w.do("ref", "set", r["id"], "--scene", "s01", by=by)
    w.do("art", "s01_01", "board", "add", old, by=by)  # the same file, now as a board
    w.do("art", "s01_01", "board", "add", touch(w.p / "boards/again.png", b"o" * 50), by=by)  # the same picture under another name
    assert w.look(2)["films"] == {"f01": NOTHING} and w.sent() == []


def test_a_shot_or_a_job_that_moves_brings_nothing_and_an_unlogged_change_sends_nothing(tmp_path, monkeypatch):
    from film_production import arrivals, changes
    monkeypatch.setattr(arrivals, "since", lambda data, film, world: 1 if film["id"] == "f01" else None)
    pic = lambda n: {"v": "v1", "path": f"{n}.png", "sha1": n * 40, "verdict": "pending"}  # noqa: E731
    shot = {"id": "sh1", "artifacts": {"board": {"current": "v1", "versions": [pic("a")]}}}
    job = {"id": "j1", "takes": [{"n": 1, "path": "t.mp4", "sha1": "b" * 40, "verdict": "pending"}]}
    states = [{"scenes": [{"id": "s1", "film": "f01", "shots": [], "jobs": []}, {"id": "s2", "film": "f02", "shots": [], "jobs": []}], "library": []}]

    def save(change):
        states.append(json.loads(json.dumps(states[-1])))
        change(*states[-1]["scenes"])
    save(lambda one, two: (two["shots"].append(shot), two["jobs"].append(job)))  # they arrive in the other film
    save(lambda one, two: (one["shots"].append(two["shots"].pop()), one["jobs"].append(two["jobs"].pop())))
    save(lambda one, two: one["jobs"].append({"id": "j2", "takes": []}))
    save(lambda one, two: one["jobs"][1]["takes"].append({**job["takes"][0], "n": 2}))  # the take put with another job
    save(lambda one, two: one["jobs"][1]["takes"].append({"n": 3, "path": "u.mp4", "sha1": "c" * 40, "verdict": "pending"}))
    log = [{"n": i + 2, "by": "director", "date": "d", "changes": changes.diff(a, b)} for i, (a, b) in enumerate(zip(states, states[1:]))]
    data = {**states[-1], "log": log, "films": [{"id": "f01"}, {"id": "f02"}]}
    assert [a["key"] for a in arrivals.arrived(data, {"id": "f01"}, tmp_path)] == ["take:j2/3"]
    assert arrivals.stands(data, "f01", tmp_path, "take:j2/3", "u.mp4") and not arrivals.stands(data, "f01", tmp_path, "take:j1/1", "t.mp4")
    del log[-1]["changes"]  # a save that does not say what it did
    assert arrivals.arrived(data, {"id": "f01"}, tmp_path) == []


def test_the_sheet_of_someone_claude_put_in_the_shot_does_not_go_with_the_directors_take(w):
    w.do("cast", "add", "Cid", "--sheet", touch(w.p / "cast/cid.png", b"C" * 70))
    w.on()
    w.do("shot", "s01", "set", "s01_01", "--cast", "Ana,Cid", by="claude")
    w.take()
    w.look(2)
    assert "cid.png" not in sent_files(w)[-1] and "ana_sheet.png" in sent_files(w)[-1]
    w.do("shot", "s01", "set", "s01_01", "--cast", "Ana")
    w.do("shot", "s01", "set", "s01_01", "--cast", "Ana,Cid")
    w.take()
    w.look(2)
    assert "cid.png" in sent_files(w)[-1]


@pytest.mark.parametrize("change", ["off", "ruled", "moved"])
def test_what_is_over_while_it_is_made_ready_is_not_sent(w, monkeypatch, tmp_path, change):
    from test_review_run import FFMPEG
    go = tmp_path / "go"
    wait = f"import os, time\nend = time.time() + 40\nwhile not os.path.exists({str(go)!r}) and time.time() < end:\n    time.sleep(0.1)\n"
    monkeypatch.setenv("FILM_FFMPEG", str(touch(tmp_path / "tools/slow_ffmpeg.py", wait + FFMPEG)))
    w.do("film", "add", "--title", "B")
    w.on()
    w.do("take", "j_a", "add", touch(w.p / "jobs/j_a/take_2.mp4", b"\1" * 21_000_000))
    w.mgr.arrivals.look()
    until(lambda: any("proxy: " in f.read_text(encoding="utf-8") for f in (w.p / "reviews").glob("*.log")), timeout=30)
    w.do(*{"off": ("film", "set", "f01", "--review-arrivals", "off"), "ruled": ("take", "j_a", "2", "reject"),
           "moved": ("scene", "set", "s01", "--film", "f02")}[change])
    go.touch()
    until(lambda: not (w.p / "takes/runs/review.json").exists(), timeout=40)
    st = w.look(1)
    assert w.sent() == [] and w.items() == []
    rec = json.loads((w.p / "takes/runs/arrivals.json").read_text(encoding="utf-8"))
    assert rec["failures"] == 0 and rec["stopped"] is None and rec["sent"] == [] and (st["films"] == {} or st["films"]["f01"] == NOTHING)


def test_a_take_whose_prompt_holds_a_key_is_not_sent_and_the_page_says_why_once(w):
    from test_review_run import KEY
    w.on()
    f = touch(w.p / "jobs/j_a/prompt_v002.txt", f"A door. {KEY}")
    w.do("art", "j_a", "prompt", "add", f)
    new = w.take()
    st = w.look(3)["films"]["f01"]
    assert w.sent() == [] and st["waiting"] == [] and [x["key"] for x in st["left"]] == [new]
    assert "prompt of take j_a holds what reads as a key" in st["left"][0]["said"] and KEY not in json.dumps(st)


def test_it_waits_while_the_tool_has_a_hooks_file(w, monkeypatch, tmp_path):
    for k in ("USERPROFILE", "HOME"):
        monkeypatch.setenv(k, str(tmp_path / "home"))
    hooks = touch(tmp_path / "home/.gemini/config/hooks.json", "{}")
    w.on()
    new = w.take()
    st = w.look(2)
    assert w.sent() == [] and "hooks.json" in st["held"] and st["films"]["f01"]["waiting"] == [new]
    hooks.unlink()
    w.look(2)
    assert w.items() == [new]
