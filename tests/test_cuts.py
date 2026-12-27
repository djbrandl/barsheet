"""A film's cuts as the ledger holds them (core/cuts.py, cutting.py): taken from an older ledger as they played, several of a film with
one in use, a shot and a take that play twice, and what a save, a copy, a removal and Undo do to them."""
import copy
import json

import pytest
from world_file import read_world  # noqa: E402

from test_film_desk import ok, pdesk, refused  # noqa: E402,F401
from test_forks import p, run  # noqa: E402,F401
from test_one_press import last  # noqa: E402
from test_targets import fp, load, save, touch  # noqa: E402

from film_production import cut_reel  # noqa: E402
from film_production.core import cut, cuts  # noqa: E402


def held(p, fid="f01") -> dict:
    """The film's cut in use."""
    return cuts.in_use(next(f for f in load(p)["films"] if f["id"] == fid))


def plays(p, sid="s01") -> list:
    """(shot, take, from, to) of what the film shows, in order."""
    L = fp.Ledger(str(p)).load()
    sc = fp.find_scene(L.data, sid)
    return [(x["shots"], f"{x['job']['id']}/{x['take']['n']}", x["start_s"], x["end_s"]) for x in cut.lay(L.data, sc, cut_reel.shots_of(L, sc)[0])]


def says(p, capsys, *argv, code=0) -> str:
    capsys.readouterr()
    run(p, *argv, code=code)
    return "".join(capsys.readouterr())


def will_not(p, capsys, *argv) -> str:
    """What the command says; it writes nothing."""
    was = (p / "production.json").read_bytes()
    capsys.readouterr()
    assert fp.main([argv[0], str(p), *argv[1:]]) == 1 and (p / "production.json").read_bytes() == was
    return capsys.readouterr().err


@pytest.fixture
def full(p):
    """Two shots of 3 s in s01, two takes that show both, a second run whose take shows the first shot alone, and a sound."""
    run(p, "shot", "s01", "set", "s01_sh010", "--range", "0", "3")
    run(p, "shot", "s01", "add", "s01_sh020", "--range", "3", "6")
    run(p, "job", "s01", "set", "j1", "--shots", "s01_sh010,s01_sh020")
    run(p, "take", "j1", "add", str(touch(p / "jobs/j1/take_2.mp4", b"two")))
    run(p, "job", "s01", "copy", "j1")
    jid = load(p)["scenes"][0]["jobs"][-1]["id"]
    run(p, "job", "s01", "set", jid, "--shots", "s01_sh010")
    run(p, "take", jid, "add", str(touch(p / f"jobs/{jid}/take_1.mp4", b"other")))
    led = load(p)
    for jb in led["scenes"][0]["jobs"]:
        for t in jb["takes"]:
            t["filmed"] = [{"id": s, "length_s": 3} for s in jb["shots"]]
    save(p, led)
    run(p, "take", "j1", "1", "approve")
    run(p, "audio", "s01", "add", str(touch(p / "audio/hit.wav", b"hit")), "--kind", "sfx", "--at", "4")
    return p


def other(p) -> str:
    return load(p)["scenes"][0]["jobs"][-1]["id"]


# --------------------------------------------------------------------------- from a ledger of before
def before(p) -> dict:
    """The ledger of `full` as it was held before a film had cuts, arranged by hand: the second shot first, trimmed, and finished."""
    led = load(p)
    film, sc = led["films"][0], led["scenes"][0]
    sound = cuts.in_use(film)["sounds"][0]
    for k in ("cuts", "cut", "cuts_seq"):
        film.pop(k, None)
    for f in led["films"]:
        f.setdefault("finish", None)
    film["finish"] = {"state": "passed", "date": "2026-12-01T10:00:00Z"}
    jb = sc["jobs"][0]
    jb["takes"][0].update(verdict="superseded")
    jb["takes"][1].update(verdict="approved", trim={"sh020": {"in_s": 3.5, "out_s": 5.5, "lead_s": 0.5}})
    sc.update(cut_order=["sh020", "sh010"], audio=[{**{k: v for k, v in sound.items() if k != "piece"}, "id": "a01", "at_s": 1}])
    led["log"] = [{k: v for k, v in e.items() if k != "changes"} for e in led["log"]]
    return led


def test_an_older_ledger_plays_as_it_did_and_its_old_places_are_gone(full):
    p = full
    save(p, before(p))
    assert plays(p) == [(["s01_sh020"], "j1/2", 0, 2), (["s01_sh010"], "j1/2", 2, 5)]
    run(p, "scene", "set", "s02", "--name", "Any save")
    led = load(p)
    film, sc = led["films"][0], led["scenes"][0]
    assert "finish" not in film and not {"cut_order", "cut_off", "audio"} & set(sc) and not any("trim" in t for t in sc["jobs"][0]["takes"])
    c = held(p)
    assert (c["id"], c["finished"]["state"], c["arranged"]) == ("cut1", "passed", ["s01"])
    assert [(x["shot"], x["take"], cuts.trim(x)) for x in c["pieces"] if x["scene"] == "s01"] == [
        ("s01_sh020", "j1/2", {"in_s": 3.5, "out_s": 5.5, "lead_s": 0.5}), ("s01_sh010", "j1/2", {})]
    assert [t["verdict"] for t in sc["jobs"][0]["takes"]] == ["used", "used"]
    assert [(x["id"], x["piece"], x["at_s"]) for x in c["sounds"]] == [("s01/a01", c["pieces"][0]["id"], 1)]


def test_taking_it_in_twice_is_taking_it_in_once(full):
    data = before(full)
    data["scenes"][0]["cut_off"] = ["sh010"]
    assert cuts.migrate(data) and (once := copy.deepcopy(data))
    assert cuts.migrate(data) == [] and data == once
    cuts.keep(data, once)
    assert data == once


@pytest.mark.parametrize("odd", [
    {"cut_order": "sh010", "cut_off": [1, None]}, {"cut_order": ["gone", "sh010"], "cut_off": ["gone"]}, {"audio": None}, {"audio": []},
    {"audio": [{"id": "x", "kind": "sfx", "path": "audio/hit.wav", "at_s": "1"}]}])
def test_values_edited_by_hand_in_an_older_ledger_do_not_stop_it(full, odd):
    data = before(full)
    data["scenes"][0].update(odd)
    data["scenes"][0]["jobs"][0]["takes"][0]["trim"] = "none"
    save(full, data)
    run(full, "scene", "set", "s02", "--name", "Any save")
    assert {x["shot"] for x in held(full)["pieces"] if x["scene"] == "s01"} >= {"s01_sh010", "s01_sh020"}
    assert plays(full)


@pytest.mark.parametrize("bad", ["cut1", [{"name": "no id"}], [{"id": "cut1", "pieces": "pc1"}], [{"id": "cut1", "sounds": [{"kind": "sfx"}]}], [{"id": "cut1"}, {"id": "cut1"}],
                                 [{"id": "cut1", "pieces": [{"id": "pc1", "take": 3}]}]])
def test_cuts_that_cannot_be_read_are_said(full, bad):
    data = load(full)
    data["films"][0]["cuts"] = bad
    save(full, data)
    with pytest.raises(fp.LedgerError, match="film f01: 'cuts'"):
        fp.Ledger(str(full)).load()


def test_a_change_made_before_says_why_it_is_not_undone(full, capsys):
    p = full
    save(p, before(p))
    run(p, "scene", "set", "s02", "--name", "Any save")
    led = load(p)
    n = led["log"][-1]["n"]
    led["log"][-1]["changes"] = [{"path": ["scenes", "s01", "jobs", "j1", "takes", "2", "verdict"], "before": "pending", "after": "approved"}]
    save(p, led)
    said = will_not(p, capsys, "revert", str(n))
    assert "\n" not in said.strip() and "cut" in said


# --------------------------------------------------------------------------- several cuts, one in use
def test_a_new_cut_is_a_copy_in_use_and_the_one_before_stays_as_it_is(full, capsys):
    p = full
    was = held(p)
    run(p, "cut", "new", "--name", "Short")
    assert (held(p)["id"], held(p)["name"]) == ("cut2", "Short")
    assert (held(p)["pieces"], held(p)["sounds"]) == (was["pieces"], was["sounds"])
    run(p, "scene", "cut", "s01", "off", "--shot", "s01_sh020")
    run(p, "take", "j1", "2", "approve")
    assert plays(p) == [(["s01_sh010"], "j1/2", 0, 3)] and load(p)["films"][0]["cuts"][0] == was
    run(p, "cut", "use", "cut1")
    assert plays(p) == [(["s01_sh010", "s01_sh020"], "j1/1", 0, 6)]
    L = fp.Ledger(str(p)).load()
    sc, jb = cut.job_of(L.data, "j1")
    assert [cut.verdict(L.data, sc, jb, t) for t in jb["takes"]] == ["approved", "superseded"]
    said = says(p, capsys, "cut", "list")
    assert "cut1 Cut 1  [in use]: 2 pieces" in said and "cut2 Short: 1 pieces" in said


def test_only_the_cut_in_use_is_finished(full):
    p = full
    run(p, "gate", "finish", "pass", "--film", "f01")
    run(p, "cut", "new")
    assert held(p)["finished"] is None and fp.film_facts(fp.Ledger(str(p)).load(), "f01")["finish"] is None
    run(p, "cut", "use", "cut1")
    assert fp.film_facts(fp.Ledger(str(p)).load(), "f01")["finish"]["state"] == "passed"


def test_a_cut_is_named_and_removed_and_the_only_one_stays(full, capsys):
    p = full
    assert "only cut" in will_not(p, capsys, "cut", "remove", "cut1") and "no cut cut7" in will_not(p, capsys, "cut", "use", "cut7")
    run(p, "cut", "new")
    run(p, "cut", "set", "cut2", "--name", "Short", "--note", "for the trailer")
    run(p, "cut", "set", "cut1", "--name", "Long")
    assert "Another cut of this film is called" in will_not(p, capsys, "cut", "set", "cut2", "--name", "long")
    assert "nothing changed" in says(p, capsys, "cut", "set", "cut2", "--name", "Short") and "nothing changed" in says(p, capsys, "cut", "use", "cut2")
    was = held(p)
    run(p, "cut", "remove", "cut2")
    assert held(p)["name"] == "Long"
    run(p, "revert", last(p))
    assert held(p) == was
    run(p, "cut", "remove", "cut2")
    run(p, "cut", "new")
    assert held(p)["id"] == "cut3"  # a number is not given twice


def test_undo_of_a_new_cut_waits_for_what_was_used_since(full, capsys):
    p = full
    run(p, "cut", "new")
    first = last(p)
    run(p, "cut", "new")
    assert "Undo that one first" in will_not(p, capsys, "revert", first)
    run(p, "revert", last(p))
    run(p, "revert", first)
    assert [c["id"] for c in load(p)["films"][0]["cuts"]] == ["cut1"] and held(p)["id"] == "cut1"


def test_what_plays_is_the_directors_from_a_conversation_too(full, monkeypatch):
    p = full
    run(p, "cut", "new")
    was = (p / "production.json").read_bytes()
    monkeypatch.setenv(fp.PANEL_MARK, "1")
    for argv in (("cut", "use", "cut1"), ("cut", "remove", "cut2"), ("scene", "cut", "s01", "take", "--shot", "s01_sh010", "--take", "j1/2")):
        run(p, *argv, code=3)
    assert (p / "production.json").read_bytes() == was


# --------------------------------------------------------------------------- a shot and a take, more than once
def test_a_shot_plays_twice_each_time_its_own_way(full, capsys):
    p = full
    run(p, "scene", "cut", "s01", "again", "--shot", "sh010")
    assert plays(p) == [(["s01_sh010"], "j1/1", 0, 3), (["s01_sh010", "s01_sh020"], "j1/1", 3, 9)]
    one, two, three = [x["id"] for x in held(p)["pieces"] if x["scene"] == "s01"]
    run(p, "scene", "cut", "s01", "trim", "--shot", "sh010", "--piece", two, "--from", "1", "--to", "2")
    run(p, "scene", "cut", "s01", "later", "--shot", "sh010", "--piece", two)
    assert plays(p) == [(["s01_sh010", "s01_sh020"], "j1/1", 0, 6), (["s01_sh010"], "j1/1", 6, 7)]
    run(p, "scene", "cut", "s01", "take", "--shot", "sh010", "--piece", two, "--take", f"{other(p)}/1")
    assert [x[1] for x in plays(p)] == ["j1/1", f"{other(p)}/1"]
    run(p, "scene", "cut", "s01", "off", "--shot", "sh010", "--piece", two)
    assert len(plays(p)) == 1 and held(p)["left_out"] == []  # the shot still plays: nothing of it is left out
    run(p, "scene", "cut", "s01", "again", "--shot", "sh010")
    assert "nothing changed" not in says(p, capsys, "scene", "cut", "s01", "planned") and plays(p) == [(["s01_sh010", "s01_sh020"], "j1/1", 0, 6)]
    assert "not in the cut any more" in will_not(p, capsys, "scene", "cut", "s01", "off", "--shot", "sh010", "--piece", two)


def test_a_pick_goes_to_every_piece_it_shows_and_leaves_the_others_theirs(full):
    p = full
    run(p, "scene", "cut", "s01", "again", "--shot", "sh010")
    run(p, "take", other(p), "1", "approve")
    assert [x["take"] for x in held(p)["pieces"] if x["scene"] == "s01"] == [f"{other(p)}/1"] * 2 + ["j1/1"]
    run(p, "take", other(p), "1", "reject")
    assert [x["take"] for x in held(p)["pieces"] if x["scene"] == "s01"] == [None, None, "j1/1"]


def test_only_a_take_that_shows_the_shot_and_is_not_set_aside_can_be_chosen(full, capsys):
    p = full
    assert "no take" in will_not(p, capsys, "scene", "cut", "s01", "take", "--shot", "sh020", "--take", f"{other(p)}/1")
    run(p, "take", "j1", "2", "reject")
    assert "set aside" in will_not(p, capsys, "scene", "cut", "s01", "take", "--shot", "sh020", "--take", "j1/2")


def test_a_sound_goes_with_its_piece_and_is_back_with_it(full):
    p = full

    def at():
        L = fp.Ledger(str(p)).load()
        return [x["at_s"] for x in fp.laid_sounds(L, fp.find_scene(L.data, "s01"))]
    assert at() == [4]
    run(p, "scene", "cut", "s01", "again", "--shot", "sh010")
    assert at() == [7]
    run(p, "scene", "cut", "s01", "off", "--shot", "sh020")
    assert at() == [7]
    run(p, "scene", "cut", "s01", "planned")
    assert at() == [4]


# --------------------------------------------------------------------------- what the plan, a copy and a removal do
def test_a_new_shot_is_in_every_cut_behind_the_one_before_it_and_a_shot_that_goes_comes_back_with_undo(full):
    p = full
    run(p, "cut", "new")
    run(p, "shot", "s01", "add", "s01_sh015", "--after", "s01_sh010", "--length", "2")
    order = lambda: [[x["shot"][4:] for x in c["pieces"] if x["scene"] == "s01"] for c in load(p)["films"][0]["cuts"]]
    assert order() == [["sh010", "sh015", "sh020"]] * 2
    was = load(p)["films"]
    run(p, "shot", "s01", "remove", "s01_sh020")
    assert order() == [["sh010", "sh015"]] * 2
    run(p, "revert", last(p))
    assert load(p)["films"] == was


def test_a_take_and_a_scene_that_go_come_back_into_the_cut(full):
    p = full
    was = load(p)["films"]
    for what in (("take", "j1", "1", "remove"), ("scene", "remove", "s01"), ("job", "s01", "remove", "j1")):
        run(p, *what)
        assert "j1/1" not in json.dumps(held(p)["pieces"])
        run(p, "revert", last(p))
        assert load(p)["films"] == was


def test_a_copied_scene_and_a_variant_have_the_order_and_the_sounds_but_no_takes(full):
    p = full
    run(p, "scene", "cut", "s01", "later", "--shot", "sh010")
    run(p, "cut", "new", "--name", "Short")
    run(p, "scene", "copy", "s01")
    new = next(s["id"] for s in load(p)["scenes"] if s["id"] not in ("s01", "s02"))
    for c in load(p)["films"][0]["cuts"]:
        assert [(x["shot"], x["take"]) for x in c["pieces"] if x["scene"] == new] == [(f"{new}_sh020", None), (f"{new}_sh010", None)]
        assert [x["id"] for x in c["sounds"]] == ["s01/a01", f"{new}/a01"] and new in c["arranged"]
    run(p, "film", "fork", "f01")
    one, two = load(p)["films"]
    assert [c["name"] for c in two["cuts"]] == ["", "Short"] and two["cut"] and not any(x["take"] for c in two["cuts"] for x in c["pieces"])
    assert [len(c["sounds"]) for c in two["cuts"]] == [2, 2] and len(two["cuts"][0]["pieces"]) == len(one["cuts"][0]["pieces"])


def test_a_scene_that_goes_to_another_film_takes_its_part_along(full):
    p = full
    was = plays(p)
    run(p, "film", "add", "--title", "Second")
    run(p, "scene", "set", "s01", "--film", "f02")
    assert plays(p) == was and [x["id"] for x in held(p, "f02")["sounds"]] == ["s01/a01"]
    assert not [x for x in held(p)["pieces"] if x["scene"] == "s01"] and held(p)["sounds"] == []


# --------------------------------------------------------------------------- the desk
def test_the_page_is_told_the_cuts_the_pieces_and_what_can_play(pdesk):
    d = pdesk
    see = lambda: d.get("/api/projects/beta/timeline?film=f01")[1]
    assert see()["cuts"] == [{"id": "cut1", "name": "Cut 1", "own": False, "note": "", "in_use": True}]
    sid, first = see()["scene"]["id"], see()["shots"][0]
    out = ok(d, {"op": "scene.cut", "sid": sid, "step": "again", "shot": first["id"], "piece": first["piece"]})
    assert out["change"]["n"] == read_world(d.projects / "beta")["log"][-1]["n"]
    two = see()["shots"][:2]
    assert two[0]["id"] == two[1]["id"] and two[0]["piece"] != two[1]["piece"]
    ok(d, {"op": "cut.new", "fid": "f01", "name": "Short"})
    assert [(c["name"], c["in_use"]) for c in see()["cuts"]] == [("Cut 1", False), ("Short", True)]
    ok(d, {"op": "cut.set", "fid": "f01", "id": "cut2", "name": ""})
    ok(d, {"op": "cut.use", "fid": "f01", "id": "cut1"})
    ok(d, {"op": "cut.remove", "fid": "f01", "id": "cut2"})
    assert "only cut" in refused(d, {"op": "cut.remove", "fid": "f01", "id": "cut1"})
    status, seen = d.get("/api/projects/beta/activity?item=cut:f01/cut1")[:2]
    assert status == 200 and all("pc" not in f["field"] for c in seen["changes"] for f in c["fields"])
