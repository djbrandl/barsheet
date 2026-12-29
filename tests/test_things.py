"""What every thing of a film can do: a copy of it, and out it goes with one press. What it cost stays counted, its files stay
on disk and Undo brings all of it back. And a beat more or less, with the shots pointing at the same beats as before."""
import json

import pytest
from world_file import read_world  # noqa: E402

from test_film_desk import ok, pdesk, refused  # noqa: E402,F401
from test_forks import p, run  # noqa: E402,F401
from test_one_press import files, last, log_add, money, plain  # noqa: E402,F401
from test_assumed import BEATS, assumed, beats_check  # noqa: E402
from test_targets import fp, load, touch  # noqa: E402

SEQ = ("takes_seq", "pieces_seq", "filmed")  # a number is not given twice; a take keeps what it filmed once its run is changed


def same(x):
    return ({k: same(y) for k, y in plain(x).items() if k not in SEQ} if isinstance(x, dict) else [same(y) for y in x] if isinstance(x, list) else x)


def film_spend(p, fid="f01"):
    L = fp.Ledger(str(p)).load()
    return fp.film_facts(L, fid)["spend"]


@pytest.fixture
def full(p):
    run(p, "take", "j1", "add", str(touch(p / "jobs/j1/take_2.mp4", b"two")), "--usd", "1")
    run(p, "take", "j1", "2", "approve")
    run(p, "shot", "s01", "add", "s01_sh020", "--range", "5", "8")
    run(p, "flag", "add", "--item", "take:j1/1", "--text", "look", "--by", "director")
    return p


@pytest.mark.parametrize("what, said", [
    (("take", "j1", "1", "remove"), "version j1/1 removed with 1 flag"), (("take", "j1", "2", "remove"), "version j1/2 removed"),
    (("job", "s01", "remove", "j1"), "take j1 removed with 2 versions, 1 flag"), (("shot", "s01", "remove", "s01_sh010"), "shot s01_sh010 removed"),
    (("scene", "remove", "s01"), "scene s01 removed with 1 take, 2 versions, 1 flag"), (("scene", "remove", "s02"), "scene s02 removed")])
def test_a_thing_goes_whole_its_cost_stays_and_undo_brings_it_back(full, capsys, what, said):
    p = full
    was, there, paid, spent = load(p), files(p), money(p), film_spend(p)
    capsys.readouterr()
    run(p, *what)
    assert said in capsys.readouterr().out.splitlines()
    now = files(p)
    assert {k for k in there if not k.startswith("backups/")} <= now.keys()  # no file is deleted
    assert money(p) == paid and film_spend(p) == spent
    assert fp.spend_facts(fp.Ledger(str(p)).load())["removed"] == []  # it is in its film's spend, not told twice
    run(p, "revert", last(p))
    assert same(load(p)) == same(was) and "removed" not in load(p) and money(p) == paid and film_spend(p) == spent


def test_what_was_removed_from_a_film_that_goes_later_is_still_paid_for(full):
    p = full
    paid = money(p)
    run(p, "film", "add", "--title", "Second")
    run(p, "take", "j1", "2", "remove")
    run(p, "film", "remove", "f01")
    assert money(p) == paid
    assert sum(x["usd"] for x in fp.spend_facts(fp.Ledger(str(p)).load())["removed"]) == 5


def test_a_number_and_an_id_are_not_given_again(full, capsys):
    p = full
    run(p, "take", "j1", "2", "remove")
    run(p, "take", "j1", "add", str(touch(p / "jobs/j1/take_3.mp4", b"three")))
    assert [t["n"] for t in load(p)["scenes"][0]["jobs"][0]["takes"]] == [1, 3]
    run(p, "job", "s01", "remove", "j1")
    run(p, "job", "s02", "add", "j1", "--duration", "5", code=1)
    assert "is of the removed take j1, which can be put back" in capsys.readouterr().err


def test_the_shots_behind_a_removed_one_close_up_and_its_runs_let_it_go(full):
    p = full
    run(p, "shot", "s01", "remove", "s01_sh010")
    sc = load(p)["scenes"][0]
    assert [(s["id"], s["range_s"]) for s in sc["shots"]] == [("s01_sh020", [0, 3])] and sc["jobs"][0]["shots"] == []


def test_nothing_goes_while_a_run_of_it_is_going(full, capsys):
    p = full
    touch(p / "takes/runs/going.json", json.dumps({"job": "j1"}).encode())
    for what in (("job", "s01", "remove", "j1"), ("scene", "remove", "s01")):
        run(p, *what, code=1)
        assert "A run is going (take j1)" in capsys.readouterr().err
    assert len(load(p)["scenes"][0]["jobs"]) == 1


def test_a_copy_has_the_settings_and_its_own_texts_and_no_take(full):
    p = full
    run(p, "job", "s01", "copy", "j1")
    a, b = load(p)["scenes"][0]["jobs"]
    assert b["id"] != a["id"] and b["takes"] == [] and b["grade"] == "draft" and b["shots"] == a["shots"] and b["refs"] == a["refs"]
    was, new = (x["prompt"]["versions"][-1]["path"] for x in (a, b))
    assert was != new and (p / was).read_bytes() == (p / new).read_bytes()
    run(p, "shot", "s01", "copy", "s01_sh010")
    assert [s["range_s"] for s in load(p)["scenes"][0]["shots"]] == [[0, 5], [5, 10], [10, 13]]


def test_a_scene_is_copied_behind_itself(full):
    p = full
    was = load(p)
    run(p, "scene", "copy", "s01")
    led = load(p)
    rows = sorted(led["scenes"], key=lambda s: s["order"])
    assert [s["id"] for s in rows] == ["s01", "s03", "s02"] and len({s["order"] for s in rows}) == 3
    new = rows[1]
    assert new["name"].endswith("(copy)") and len(new["shots"]) == 2 and all(jb["takes"] == [] for jb in new["jobs"])
    assert new["artifacts"]["beats"]["versions"][0]["path"].startswith("scenes/s03/")
    run(p, "revert", last(p))
    assert same(load(p)) == same(was)


def test_a_turn_takes_out_nothing_that_holds_something(full, capsys, monkeypatch):
    p = full
    run(p, "scene", "add", "s09", "--name", "Empty")
    monkeypatch.setenv(fp.PANEL_MARK, "1")
    for what in (("take", "j1", "1", "remove"), ("job", "s01", "remove", "j1"), ("scene", "remove", "s01"), ("scene", "copy", "s01"), ("job", "s01", "copy", "j1")):
        assert fp.main([what[0], str(p), *what[1:]]) not in (0, None), what
    capsys.readouterr()
    assert fp.main(["scene", str(p), "remove", "s09"]) in (0, None)


# --------------------------------------------------------------------------- beats
def numbers(text):
    return [(n, words) for n, _, _, words in assumed.beat_lines(text, beats_check)]


def test_a_beat_put_in_moves_the_others_down_and_a_beat_out_moves_them_up():
    was = numbers(BEATS)
    more = assumed.put_in(BEATS, 2, "The lamp goes out.", beats_check)
    assert numbers(more)[2] == (3, "The lamp goes out.") and len(numbers(more)) == len(was) + 1
    assert beats_check.check(beats_check.load_plan(more, True), True)[0] == []
    assert numbers(assumed.drop(more, 3, beats_check)) == was
    assert numbers(assumed.put_in(BEATS, 0, "First.", beats_check))[:2] == [(1, "First."), (2, was[0][1])]
    assert numbers(assumed.put_in(BEATS, len(was), "Last.", beats_check))[-1] == (len(was) + 1, "Last.")
    for wrong in (lambda: assumed.put_in(BEATS, 99, "x", beats_check), lambda: assumed.put_in(BEATS, 1, "  ", beats_check), lambda: assumed.drop(BEATS, 99, beats_check)):
        with pytest.raises(ValueError):
            wrong()


def test_the_shots_follow_a_beat_added_or_removed_and_go_back_with_the_list(p):
    run(p, "shot", "s01", "set", "s01_sh010", "--beats", "2-3")  # numbers, while there is no list
    held = lambda: load(p)["scenes"][0]["shots"][0]["beats"]
    beats = lambda sc: fp.rows_.shown(sc, sc["shots"][0]["beats"])
    listed = lambda name, *ns: str(touch(p / f"scenes/s01/{name}.md", ("## Beats\n" + "".join(f"{i}. Beat {n}.\n" for i, n in enumerate(ns, 1))).encode()))
    run(p, "art", "s01", "beats", "add", listed("b2", 1, 2, 3))
    assert held() == ["b02", "b03"]  # its beats from now on, whatever comes before them
    run(p, "art", "s01", "beats", "add", listed("b3", 0, 1, 2, 3), "--rows=-,b01,b02,b03")
    assert beats(load(p)["scenes"][0]) == "3-4"
    run(p, "art", "s01", "beats", "add", listed("b4", 0, 1, 3))  # what matches keeps its id without being told
    assert beats(load(p)["scenes"][0]) == "3"
    run(p, "review", "s01", "beats", "v2", "use")
    assert beats(load(p)["scenes"][0]) == "2-3"
    run(p, "review", "s01", "beats", "v3", "use")
    assert beats(load(p)["scenes"][0]) == "3-4" and held() == ["b02", "b03"]


# --------------------------------------------------------------------------- the same on the desk
def test_the_desk_adds_copies_and_removes(pdesk):
    d = pdesk
    led = lambda: read_world(d.projects / "beta")
    sc = next(s for s in led()["scenes"] if s["jobs"] and s["shots"])
    job, shot = sc["jobs"][0]["id"], sc["shots"][0]["id"]
    for body, word in (({"op": "job.copy", "scene": sc["id"], "id": job}, "job"), ({"op": "shot.copy", "scene": sc["id"], "id": shot}, "shot"), ({"op": "scene.copy", "sid": sc["id"]}, "scene")):
        out = ok(d, body)
        kind, new = out["change"]["item"].split(":")
        assert kind == word and new not in (job, shot, sc["id"])
        ok(d, {"op": "scene.remove", "sid": new} if word == "scene" else {"op": f"{word}.remove", "scene": sc["id"], "id": new})
    assert "Traceback" not in refused(d, {"op": "take.remove", "id": job, "n": 999})
    board = d.get("/api/projects/beta/storyboard")
    assert board[0] == 200
