"""A film's cuts as the ledger holds them (core/cuts.py, cutting.py): taken from an older ledger as they played, several of a film with
one in use, a shot and a take that play twice, and what a save, a copy, a removal and Undo do to them."""
import copy
import json
import random

import pytest
from world_file import read_world  # noqa: E402

from test_film_desk import ok, pdesk, refused  # noqa: E402,F401
from test_forks import p, run  # noqa: E402,F401
from test_one_press import last  # noqa: E402
from test_targets import fp, load, save, touch  # noqa: E402

import cut_was  # noqa: E402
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
    assert [x["take"] for x in held(p)["pieces"] if x["scene"] == "s01"] == ["j1/1"] * 3


def test_only_a_take_that_shows_the_shot_and_is_not_set_aside_can_be_chosen(full, capsys):
    p = full
    assert "is not a version" in will_not(p, capsys, "scene", "cut", "s01", "take", "--shot", "sh020", "--take", f"{other(p)}/1")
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
        assert "j1/1" not in [x["take"] for x in held(p)["pieces"]]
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


# --------------------------------------------------------------------------- Undo, with other presses in between
def on_cut(p, *argv):
    run(p, "scene", "cut", "s01", *argv)


def of_shots(p, c=None) -> list:
    """[(shot, take, trim)] of a cut's pieces of s01: the one in use."""
    return [(x["shot"][4:], x["take"], cuts.trim(x)) for x in (c or held(p))["pieces"] if x["scene"] == "s01"]


def cut_no(p, i) -> dict:
    return load(p)["films"][0]["cuts"][i]


def heard_at(p) -> list:
    L = fp.Ledger(str(p)).load()
    return [x["at_s"] for x in fp.laid_sounds(L, fp.find_scene(L.data, "s01"))]


def test_undo_of_a_trim_is_of_the_take_it_was_made_on(full, capsys):
    p = full
    on_cut(p, "trim", "--shot", "sh010", "--from", "1", "--to", "3")
    first = last(p)
    on_cut(p, "trim", "--shot", "sh010", "--from", "1.5")
    second = last(p)
    on_cut(p, "take", "--shot", "sh010", "--take", f"{other(p)}/1")
    seen, at = plays(p), heard_at(p)
    run(p, "revert", second)
    assert plays(p) == seen and heard_at(p) == at
    for argv in (("cut", "list"), ("next",), ("status",)):
        run(p, *argv)
    on_cut(p, "take", "--shot", "sh010", "--take", "j1/1")
    assert of_shots(p)[0] == ("sh010", "j1/1", {"in_s": 1, "out_s": 3})
    run(p, "revert", first)
    assert of_shots(p)[0] == ("sh010", "j1/1", {})


def test_undo_never_leaves_a_trim_that_plays_nothing(full, capsys):
    p = full
    on_cut(p, "trim", "--shot", "sh010", "--from", "2", "--to", "3")
    on_cut(p, "trim", "--shot", "sh010", "--from", "0")
    n = last(p)
    on_cut(p, "trim", "--shot", "sh010", "--to", "1")
    assert "Undo that one first" in will_not(p, capsys, "revert", n)
    on_cut(p, "whole", "--shot", "sh010")
    assert "Undo that one first" in will_not(p, capsys, "revert", n)


@pytest.mark.parametrize("tr", [{"in_s": 1}, {"in_s": "1", "out_s": 2}, {"in_s": 2, "out_s": 1}, "all", None])
def test_a_trim_edited_by_hand_into_half_of_one_is_none(full, tr):
    led = load(full)
    cuts.in_use(led["films"][0])["pieces"][0]["trims"] = {"j1/1": tr}
    save(full, led)
    assert plays(full) == [(["s01_sh010", "s01_sh020"], "j1/1", 0, 6)]
    on_cut(full, "planned")


def test_undo_of_a_pick_brings_the_take_before_with_its_own_trim(full):
    p = full
    run(p, "take", "j1", "2", "approve")
    n = last(p)
    on_cut(p, "trim", "--shot", "sh010", "--from", "1", "--to", "2")
    run(p, "revert", n)
    assert of_shots(p) == [("sh010", "j1/1", {}), ("sh020", "j1/1", {})]


def test_undo_of_a_trim_after_the_shot_was_left_out(full):
    p = full
    on_cut(p, "trim", "--shot", "sh020", "--from", "3.5", "--to", "6")
    n = last(p)
    on_cut(p, "off", "--shot", "sh020")
    run(p, "revert", n)
    on_cut(p, "on", "--shot", "sh020")
    assert plays(p) == [(["s01_sh010", "s01_sh020"], "j1/1", 0, 6)] and heard_at(p) == [4]


def test_undo_of_a_trim_keeps_a_sound_that_lay_under_the_shot_already_in_step(full):
    p = full
    on_cut(p, "trim", "--shot", "sh010", "--from", "0", "--to", "2")
    assert heard_at(p) == [3]
    on_cut(p, "trim", "--shot", "sh020", "--from", "3.5", "--to", "6")
    n = last(p)
    assert heard_at(p) == [2.5]
    run(p, "revert", n)
    assert heard_at(p) == [3]
    run(p, "revert", last(p))
    assert heard_at(p) == [2.5]


def test_undo_of_a_moved_sound_after_the_cut_was_changed(full):
    p = full
    run(p, "audio", "s01", "set", "a01", "--at", "5")
    n = last(p)
    on_cut(p, "trim", "--shot", "sh010", "--from", "0", "--to", "2")
    assert heard_at(p) == [4]
    run(p, "revert", n)
    assert heard_at(p) == [3]  # a second into sh020, which plays a second sooner


def test_undo_of_a_longer_shot_after_a_voice_that_moved_with_it_went_under_a_shot(full):
    p = full
    led = load(p)
    led["scenes"][0]["lines"][0]["at_s"] = 4
    x = cuts.in_use(led["films"][0])["sounds"][0]  # as a world from before with a plan has it: under no piece yet
    x.pop("piece")
    x.update(kind="voice", made_from={"line": led["scenes"][0]["lines"][0]["id"]}, at_s=4)
    save(p, led)
    run(p, "shot", "s01", "set", "s01_sh010", "--length", "4")
    n = last(p)
    assert heard_at(p) == [5]
    on_cut(p, "again", "--shot", "sh020")
    assert cuts.in_use(load(p)["films"][0])["sounds"][0]["piece"]
    run(p, "revert", n)
    assert heard_at(p) == [4]


def test_a_variant_is_in_the_cut_its_parent_has_in_use(full):
    p = full
    run(p, "cut", "new", "--name", "Short")
    on_cut(p, "off", "--shot", "sh020")
    run(p, "film", "fork", "f01")
    two = load(p)["films"][1]
    assert two["cut"] == "cut2" and [x["shot"][-5:] for x in cuts.in_use(two)["left_out"]] == ["sh020"]


def test_the_order_that_stays_is_the_one_that_was_shown_with_a_shot_only_the_plan_has(full, monkeypatch):
    """Five shots in the plan's text, sh020 removed on Storyboard, one trimmed, one left out."""
    p = full
    for i, x in enumerate(("sh030", "sh040", "sh050")):
        run(p, "shot", "s01", "add", f"s01_{x}", "--range", str(6 + 3 * i), str(9 + 3 * i))
    run(p, "job", "s01", "set", "j1", "--shots", ",".join(f"s01_sh0{i}0" for i in range(1, 6)))
    run(p, "shot", "s01", "remove", "s01_sh020")
    shots_of = cut_reel.shots_of
    named = [{"id": f"s01_sh0{i}0", "range_s": [3 * i - 3, 3 * i]} for i in range(1, 6)]
    monkeypatch.setattr(cut_reel, "shots_of", lambda L, sc: (copy.deepcopy(named), []) if sc["id"] == "s01" else shots_of(L, sc))
    monkeypatch.setattr(fp.sibling("cut_reel"), "shots_of", cut_reel.shots_of)

    def order():
        L = fp.Ledger(str(p)).load()
        return [x["id"][4:] for x in cut.arranged(L.data, fp.find_scene(L.data, "s01"), named)]
    assert order() == ["sh010", "sh020", "sh030", "sh040", "sh050"]
    on_cut(p, "trim", "--shot", "sh010", "--from", "0", "--to", "2")
    on_cut(p, "off", "--shot", "sh050")
    assert order() == ["sh010", "sh020", "sh030", "sh040"]
    on_cut(p, "later", "--shot", "sh030")
    run(p, "shot", "s01", "add", "s01_sh060", "--after", "s01_sh040", "--length", "1")
    on_cut(p, "on", "--shot", "sh050")
    assert order() == ["sh010", "sh020", "sh040", "sh030", "sh050"]


def test_a_shot_and_a_scene_that_come_back_play_in_a_cut_made_since_too(full):
    p = full
    for what in (("shot", "s01", "remove", "s01_sh020"), ("scene", "remove", "s01")):
        was, at = of_shots(p), heard_at(p)
        run(p, *what)
        n = last(p)
        run(p, "cut", "new")
        run(p, "revert", n)
        for c in load(p)["films"][0]["cuts"]:
            assert of_shots(p, c) == was
            assert c["sounds"][0]["piece"] == next(x["id"] for x in c["pieces"] if x["shot"] == "s01_sh020") and not c["gone"] and not c["away"]
        assert heard_at(p) == at


def test_a_take_set_aside_gives_way_to_the_one_before(full):
    p, jid = full, other(full)
    run(p, "take", jid, "1", "approve")
    run(p, "take", "j1", "2", "approve")
    run(p, "take", "j1", "2", "reject")
    assert of_shots(p) == [("sh010", f"{jid}/1", {}), ("sh020", "j1/1", {})]
    run(p, "take", jid, "1", "reject")
    assert of_shots(p) == [("sh010", "j1/1", {}), ("sh020", "j1/1", {})]
    run(p, "take", "j1", "1", "reject")
    assert of_shots(p) == [("sh010", None, {}), ("sh020", None, {})]
    run(p, "revert", last(p))
    assert of_shots(p) == [("sh010", "j1/1", {}), ("sh020", "j1/1", {})]


def test_a_take_set_aside_in_a_world_from_before_gives_way_to_the_older_runs(full):
    p, jid = full, other(full)
    led = before(p)
    led["scenes"][0]["jobs"][-1]["takes"][0]["verdict"] = "approved"
    save(p, led)
    assert [x[1] for x in plays(p)] == ["j1/2", f"{jid}/1"]
    run(p, "take", jid, "1", "reject")
    assert [x[1] for x in plays(p)] == ["j1/2", "j1/2"]


def test_a_removed_run_comes_back_beside_what_was_used_since(full):
    p, jid = full, other(full)
    run(p, "job", "s01", "remove", "j1")
    n = last(p)
    assert of_shots(p) == [("sh010", None, {}), ("sh020", None, {})]
    run(p, "take", jid, "1", "approve")
    run(p, "revert", n)
    assert of_shots(p) == [("sh010", f"{jid}/1", {}), ("sh020", "j1/1", {})]
    run(p, "take", jid, "1", "reject")
    assert of_shots(p) == [("sh010", "j1/1", {}), ("sh020", "j1/1", {})]


@pytest.mark.parametrize("by_undo", [False, True])
def test_a_scene_that_goes_to_another_film_and_back_loses_nothing_of_any_cut(full, by_undo):
    p = full
    run(p, "cut", "new")
    on_cut(p, "later", "--shot", "sh010")
    on_cut(p, "off", "--shot", "sh020")
    run(p, "cut", "new")
    on_cut(p, "on", "--shot", "sh020")
    run(p, "film", "add", "--title", "Second")
    was = load(p)["films"][0]
    run(p, "scene", "set", "s01", "--film", "f02")
    n = last(p)
    assert plays(p) and not any(x["scene"] == "s01" for c in load(p)["films"][0]["cuts"] for x in c["pieces"] + c["left_out"])
    if by_undo:
        run(p, "revert", n)
    else:
        run(p, "scene", "set", "s01", "--film", "f01")
    one, two = load(p)["films"]
    assert one["cuts"] == was["cuts"] and one["cut"] == was["cut"] and cuts.in_use(two)["pieces"] == []


def test_what_was_done_to_a_scene_in_the_other_film_comes_back_with_it(full):
    p = full
    run(p, "cut", "new")
    run(p, "film", "add", "--title", "Second")
    run(p, "scene", "set", "s01", "--film", "f02")
    n = last(p)
    run(p, "take", "j1", "2", "approve")
    run(p, "revert", n)
    assert [of_shots(p, c)[0][1] for c in load(p)["films"][0]["cuts"]] == ["j1/1", "j1/2"]
    assert [x["id"] for x in cut_no(p, 1)["pieces"]] == [x["id"] for x in cut_no(p, 0)["pieces"]]


def test_a_copy_that_is_undone_and_done_again_has_its_order(full):
    p = full
    was = load(p)["films"][0]["cuts"]
    run(p, "shot", "s01", "add", "s01_sh015", "--after", "s01_sh010", "--length", "2")
    run(p, "revert", last(p))
    assert load(p)["films"][0]["cuts"] == [{**was[0], "pieces_seq": was[0]["pieces_seq"] + 1}]  # nothing of it stays behind
    on_cut(p, "later", "--shot", "sh010")
    run(p, "scene", "copy", "s01")
    run(p, "revert", last(p))
    run(p, "revert", last(p))
    new = next(s["id"] for s in load(p)["scenes"] if s["id"] not in ("s01", "s02"))
    assert [x["shot"][-5:] for x in held(p)["pieces"] if x["scene"] == new] == ["sh020", "sh010"] and f"{new}/a01" in [x["id"] for x in held(p)["sounds"]]


def test_undo_of_a_shot_removed_before_the_cut_was_a_thing(full, capsys):
    """The save took sh010 out and moved a voice as it closed the gap."""
    p = full
    run(p, "shot", "s01", "add", "s01_sh030", "--range", "6", "9")
    now = before(p)
    sc = now["scenes"][0]
    sc["audio"] = [{**sc["audio"][0], "id": "a01", "kind": "voice", "made_from": {"line": "l01"}, "at_s": 7}, {**sc["audio"][0], "id": "a02", "at_s": 1}]
    for k in ("cut_order",):
        sc.pop(k)
    sc["jobs"][0]["takes"][1].pop("trim")
    then = copy.deepcopy(now)  # as it was
    sc["shots"], sc["jobs"][0]["shots"] = sc["shots"][1:], ["s01_sh020"]
    sc["jobs"][1]["shots"] = []
    for s in sc["shots"]:
        s["range_s"] = [x - 3 for x in s["range_s"]]
    sc["audio"][0]["at_s"] = 4
    n = len(now["log"]) + 1
    now["log"].append({"date": "2026-12-01T10:00:00Z", "event": "shot s01_sh010 removed", "n": n, "by": "director", "changes": fp.changes.diff(
        {k: v for k, v in then.items() if k != "log"}, {k: v for k, v in now.items() if k != "log"})})
    save(p, now)
    run(p, "scene", "set", "s02", "--name", "Any save")
    assert heard_at(p) == [4, 1]
    run(p, "revert", str(n))
    assert [x[1:] for x in plays(p)] == [("j1/2", 0, 6)] and heard_at(p) == [7, 1]


@pytest.mark.parametrize("path, word", [(["scenes", "s01", "audio", "a01"], "sound"), (["scenes", "s01", "cut_order"], "Move the shot"), (["films", "f01", "finish"], "Finish the film"),
                                        (["scenes", "s01", "jobs", "j1", "takes", "1", "trim"], "Trim the shot")])
def test_what_cannot_be_undone_from_before_says_what_to_do(full, capsys, path, word):
    p = full
    led = load(p)
    led["log"][-1]["changes"] = [{"path": path, "after": {"id": "a01"}}]
    save(p, led)
    said = will_not(p, capsys, "revert", str(led["log"][-1]["n"]))
    assert word in said and "instead" in said or "take that back there" in said


def test_a_take_set_aside_while_its_shot_is_gone_plays_again_with_undo(full):
    p, was = full, of_shots(full)
    run(p, "shot", "s01", "remove", "s01_sh020")
    gone = last(p)
    run(p, "take", "j1", "1", "reject")
    run(p, "revert", last(p))
    run(p, "revert", gone)
    assert of_shots(p) == was and [x[1] for x in plays(p)] == ["j1/1"]


def test_a_take_set_aside_and_used_again_while_its_shot_is_gone_plays_when_the_shot_is_back(full):
    p = full
    run(p, "shot", "s01", "remove", "s01_sh020")
    gone = last(p)
    run(p, "take", "j1", "1", "reject")
    run(p, "take", "j1", "1", "approve")
    run(p, "revert", gone)
    assert of_shots(p) == [("sh010", "j1/1", {}), ("sh020", "j1/1", {})]


def test_a_shot_that_comes_back_does_not_play_a_take_that_is_still_set_aside(full):
    p = full
    run(p, "take", "j1", "2", "approve")
    run(p, "shot", "s01", "remove", "s01_sh020")
    gone = last(p)
    run(p, "take", "j1", "2", "reject")
    run(p, "revert", gone)
    assert of_shots(p) == [("sh010", "j1/1", {}), ("sh020", "j1/1", {})]


def test_a_take_set_aside_while_its_scene_is_in_another_film_is_back_in_every_cut(full):
    p = full
    run(p, "cut", "new")
    run(p, "film", "add", "--title", "Second")
    was = load(p)["films"][0]["cuts"]
    run(p, "scene", "set", "s01", "--film", "f02")
    moved = last(p)
    run(p, "take", "j1", "1", "reject")
    run(p, "revert", last(p))
    run(p, "revert", moved)
    assert load(p)["films"][0]["cuts"] == was


@pytest.fixture
def three(full):
    """`full` with a third shot, whose own run has a take in use."""
    p = full
    run(p, "shot", "s01", "add", "s01_sh030", "--range", "6", "9")
    run(p, "job", "s01", "copy", "j1")
    jid = other(p)
    run(p, "job", "s01", "set", jid, "--shots", "s01_sh030")
    run(p, "take", jid, "add", str(touch(p / f"jobs/{jid}/take_1.mp4", b"third")))
    led = load(p)
    led["scenes"][0]["jobs"][-1]["takes"][0]["filmed"] = [{"id": "s01_sh030", "length_s": 9}]
    save(p, led)
    run(p, "take", jid, "1", "approve")
    return p


def order_of(p) -> list:
    return [x[0] for x in of_shots(p)]


def test_undo_of_use_it_again_leaves_a_later_move(three):
    p = three
    on_cut(p, "again", "--shot", "sh010")
    again = last(p)
    on_cut(p, "earlier", "--shot", "sh030")
    assert order_of(p) == ["sh010", "sh010", "sh030", "sh020"]
    run(p, "revert", again)
    assert order_of(p) == ["sh010", "sh030", "sh020"] and held(p)["arranged"] == ["s01"]
    run(p, "revert", last(p))
    assert order_of(p) == ["sh010", "sh010", "sh030", "sh020"]


def test_undo_of_use_it_again_with_nothing_moved_since_is_the_plans_order(three):
    p, was = three, held(three)
    on_cut(p, "again", "--shot", "sh010")
    again = last(p)
    on_cut(p, "trim", "--shot", "sh030", "--from", "0", "--to", "2")
    run(p, "revert", again)
    assert order_of(p) == ["sh010", "sh020", "sh030"] and held(p)["arranged"] == was["arranged"] == []


def test_undo_of_an_older_move_names_the_later_one(three, capsys):
    p = three
    on_cut(p, "later", "--shot", "sh010")
    first = last(p)
    on_cut(p, "later", "--shot", "sh010")
    assert order_of(p) == ["sh020", "sh030", "sh010"]
    said = will_not(p, capsys, "revert", str(first))
    assert f"by change {last(p)} " in said and "Undo that one first." in said
    run(p, "revert", last(p))
    run(p, "revert", first)
    assert order_of(p) == ["sh010", "sh020", "sh030"] and held(p)["arranged"] == []


@pytest.mark.parametrize("many", [4, 5])
def test_undo_of_any_of_two_or_three_moves_is_exact_or_refused(three, many):
    """Nothing is written: the presses and the Undo work on the ledger in memory."""
    p = three
    for i in range(4, many + 1):
        run(p, "shot", "s01", "add", f"s01_sh0{i}0", "--range", str(3 * i - 3), str(3 * i))
    L = fp.Ledger(str(p)).load()
    base, seen_ = copy.deepcopy(L.data), {"back": 0, "refused": 0}
    n0 = max(e.get("n") or 0 for e in base["log"])
    order = lambda data: [x["shot"] for x in cut.lined(data, data["scenes"][0], data["scenes"][0]["shots"])]  # noqa: E731

    def moved(data, i, step):
        """The world with the i-th shot of the cut moved, saved; None: it stands at the end."""
        new = copy.deepcopy(data)
        sc = new["scenes"][0]
        shots = sc["shots"]
        cut.settle(new, sc, shots)
        before_ = cut.moments(new, sc, shots)
        if not cut.arrange(new, sc, shots, step, cut.lined(new, sc, shots)[i]):
            return None
        cut.follow(new, sc, before_, cut.moments(new, sc, shots))
        cuts.keep(new, data)
        new["log"] = [*data["log"], {"n": n0 + len(data["log"]) - len(base["log"]) + 1, "date": "2026-12-27T10:00:00Z", "event": "cut of s01: a shot moved", "by": "director",
                                     "changes": fp.changes.diff({k: v for k, v in data.items() if k != "log"}, {k: v for k, v in new.items() if k != "log"})}]
        return new

    def tried(states):
        now = order(states[-1])
        for k in range(1, len(states) if len(states) > 2 else 0):
            L.data = states[-1]
            try:
                got = fp.revert_plan(L, n0 + k)[0]
            except fp.UserError as e:
                named = int(str(e).split("by change ")[1].split()[0])
                assert now != order(states[k]) and n0 + k < named < n0 + len(states), [order(x) for x in states]
                seen_["refused"] += 1
            else:
                assert now == order(states[k]) and order(got) == order(states[k - 1]), [order(x) for x in states]
                seen_["back"] += 1
        if len(states) < 4:
            for i in range(many):
                for step in ("earlier", "later"):
                    if new := moved(states[-1], i, step):
                        tried([*states, new])
    tried([base])
    steps = 2 * (many - 1)
    assert sum(seen_.values()) == 2 * steps ** 2 + 3 * steps ** 3 and min(seen_.values()) >= steps ** 2


def test_undo_of_leaving_out_puts_the_shot_where_the_later_moves_have_it(three):
    p = three
    on_cut(p, "off", "--shot", "sh020")
    off = last(p)
    on_cut(p, "later", "--shot", "sh010")
    run(p, "revert", off)
    assert order_of(p) == ["sh030", "sh020", "sh010"]


def test_undo_of_a_second_use_taken_out_is_refused_when_the_order_changed_since(three, capsys):
    p = three
    on_cut(p, "again", "--shot", "sh010")
    on_cut(p, "off", "--shot", "sh010")
    off = last(p)
    on_cut(p, "later", "--shot", "sh010")
    assert f"by change {last(p)} " in will_not(p, capsys, "revert", str(off))
    run(p, "revert", last(p))
    run(p, "revert", off)
    assert order_of(p) == ["sh010", "sh010", "sh020", "sh030"]


def led_back(p, capsys, n) -> list[int]:
    """Undo of n as a director goes about it, who first undoes what a refusal names: the changes named on the way."""
    named, done = [], []
    while True:
        capsys.readouterr()
        if not fp.main(["revert", str(p), str(n if not named else named[-1])]):
            if not named:
                return done
            done.append(named.pop())
            continue
        said = capsys.readouterr().err
        if "by change " not in said or "Undo that one first" not in said:
            assert "instead" in said or "stays" in said, said
            return done
        k = int(said.split("by change ")[1].split()[0].rstrip(")."))
        assert k not in done and k not in named, said
        named.append(k)


def test_undo_in_a_cut_that_was_removed_leads_somewhere(three, capsys):
    p = three
    run(p, "cut", "new")
    on_cut(p, "off", "--shot", "sh010")
    off = last(p)
    run(p, "cut", "remove", "cut2")
    gone = last(p)
    run(p, "shot", "s01", "set", "s01_sh010", "--step", "later")
    assert led_back(p, capsys, off) == [int(gone)]
    assert not cut_no(p, 1)["left_out"] and [x["shot"][4:] for x in cut_no(p, 1)["pieces"]] == ["sh020", "sh010", "sh030"]


def test_undo_of_a_variant_that_was_changed_in_several_places_leads_back(three, capsys):
    p = three
    was = load(p)["films"]
    run(p, "film", "fork", "f01")
    n, sid = last(p), next(s["id"] for s in load(p)["scenes"] if s["film"] == "f02" and s["shots"])
    run(p, "shot", sid, "remove", f"{sid}_sh030")
    run(p, "shot", sid, "set", f"{sid}_sh020", "--length", "1")
    run(p, "scene", "cut", sid, "later", "--shot", "sh010")
    changed = [int(n) + i for i in (3, 2, 1)]
    assert led_back(p, capsys, n) == changed and [f["id"] for f in load(p)["films"]] == [f["id"] for f in was]


def test_undo_right_after_leaving_out_a_shot_that_stood_behind_a_removed_one(three):
    p = three
    on_cut(p, "later", "--shot", "sh010")
    was = held(p)
    for shot, left in (("sh020", "sh010"), ("sh030", None)):
        run(p, "shot", "s01", "remove", f"s01_{shot}")
        if left:
            on_cut(p, "off", "--shot", left)
            run(p, "revert", last(p))
        run(p, "revert", str(int(last(p)) - (2 if left else 0)))
        assert held(p)["pieces"] == was["pieces"] and held(p)["left_out"] == []


def test_a_removed_shot_is_back_behind_the_second_use_it_stood_behind(three):
    p = three
    on_cut(p, "again", "--shot", "sh020")
    was = held(p)["pieces"]
    run(p, "shot", "s01", "remove", "s01_sh030")
    gone = last(p)
    on_cut(p, "off", "--shot", "sh020", "--piece", next(x["id"] for x in reversed(was) if x["shot"] == "s01_sh020"))
    run(p, "revert", last(p))
    run(p, "revert", gone)
    assert held(p)["pieces"] == was


def test_a_plans_order_that_was_made_the_cuts_own_is_undone_from_the_newest(three, capsys):
    p = three
    on_cut(p, "again", "--shot", "sh030")
    on_cut(p, "off", "--shot", "sh030")
    off = last(p)
    run(p, "shot", "s01", "set", "s01_sh030", "--step", "earlier")
    on_cut(p, "again", "--shot", "sh030")
    assert led_back(p, capsys, off) == [int(off) + 2, int(off) + 1] and order_of(p) == ["sh010", "sh020", "sh030", "sh030"]


def test_shots_left_out_are_listed_as_before_when_their_scene_is_back_in_its_film(three):
    p = three
    run(p, "film", "add", "--title", "Second")
    on_cut(p, "off", "--shot", "sh030")
    on_cut(p, "off", "--shot", "sh010")
    was = load(p)["films"][0]["cuts"]
    run(p, "scene", "set", "s01", "--film", "f02")
    run(p, "revert", last(p))
    assert load(p)["films"][0]["cuts"] == was


def test_a_refusal_with_no_undo_that_helps_says_what_to_do_on_the_page(three, capsys):
    p = three
    run(p, "cut", "new")
    on_cut(p, "later", "--shot", "sh010")
    moved = last(p)
    led = load(p)
    c = cuts.in_use(led["films"][0])
    c["pieces"].reverse()  # by an edit of the file, which no change tells
    save(p, led)
    said = will_not(p, capsys, "revert", str(moved))
    assert "no Undo leads back to it. Move the shot, leave it out or put it back on Cut instead." in said


def test_what_was_moved_and_undone_while_a_shot_was_gone_leaves_its_place(three):
    p = three
    on_cut(p, "earlier", "--shot", "sh030")
    was = load(p)["films"][0]["cuts"][0]
    run(p, "shot", "s01", "remove", "s01_sh030")
    gone = last(p)
    for what in (("again", "--shot", "sh010"), ("later", "--shot", "sh010"), ("off", "--shot", "sh010")):
        on_cut(p, *what)
        run(p, "revert", last(p))
    run(p, "revert", gone)
    assert {**load(p)["films"][0]["cuts"][0], "pieces_seq": 0} == {**was, "pieces_seq": 0}


def test_a_shot_removed_behind_a_piece_that_goes_with_undo_stands_where_that_one_stood(three):
    p = three
    on_cut(p, "again", "--shot", "sh010")
    again = last(p)
    run(p, "shot", "s01", "remove", "s01_sh020")
    gone = last(p)
    run(p, "revert", again)
    run(p, "revert", gone)
    assert order_of(p) == ["sh010", "sh020", "sh030"]


def test_undo_of_a_trim_leaves_a_sound_that_lay_free_as_it_was_and_the_trim_done_again_moves_it(three):
    p = three
    on_cut(p, "again", "--shot", "sh030")
    led = load(p)
    sound = cuts.in_use(led["films"][0])["sounds"][0]
    sound.pop("piece")
    sound["at_s"] = 7  # laid by its time alone
    save(p, led)
    was = held(p)["sounds"]
    on_cut(p, "trim", "--shot", "sh010", "--from", "0", "--to", "2")
    assert heard_at(p) == [6]
    run(p, "revert", last(p))
    assert held(p)["sounds"] == was
    run(p, "revert", last(p))
    assert heard_at(p) == [6]


def seen(p) -> dict:
    """What every cut holds, without the numbers next to be given and the ids of the pieces."""
    out = {}
    for f in load(p)["films"]:
        for c in f["cuts"]:
            at = {x["id"]: (k, i) for k in ("pieces", "left_out") for i, x in enumerate(c[k])}
            out[f["id"], c["id"]] = f["cut"], c["name"], c["arranged"], [[{k: v for k, v in x.items() if k not in ("id", "after")} for x in c[box]] for box in (
                "pieces", "left_out")], [{**x, "piece": at.get(x.get("piece")), "held": (x.get("held") or {}).get("at_s")} for x in c["sounds"]]
    return out


@pytest.mark.parametrize("n", range(8))
def test_undo_right_after_any_press_is_the_world_before_it(three, n):
    """Presses made up for n; each is undone and done again, and in the end all of them are undone, the newest first."""
    p, r, did = three, random.Random(n), []
    run(p, "audio", "s01", "add", str(touch(p / "audio/two.wav", b"two")), "--kind", "voice", "--at", "1")
    for _ in range(6):
        led = load(p)
        if not (having := [x for x in led["scenes"] if x["shots"] and x["jobs"]]):
            break
        sc = r.choice(having)
        sid, shot, jb = sc["id"], r.choice(sc["shots"])["id"], r.choice(sc["jobs"])
        cut_ = [("scene", "cut", sid, x, "--shot", shot) for x in ("earlier", "later", "off", "on", "again", "whole")] + [("scene", "cut", sid, "planned")]
        cut_ += [("scene", "cut", sid, "trim", "--shot", shot, "--from", str(a), "--to", str(a + 1.5)) for a in (0, 1)]
        things = [("shot", sid, "remove", shot), ("shot", sid, "set", shot, "--length", "2"), ("shot", sid, "copy", shot), ("scene", "copy", sid), ("scene", "remove", sid),
                  ("film", "fork", sc["film"]), ("cut", "new"), ("cut", "new")]
        takes = [("take", jb["id"], str(t["n"]), x) for t in jb["takes"] for x in ("approve", "reject")]
        was, n0 = seen(p), len(led["log"])
        if len(led["films"]) > 1:
            things = things[:-2]
        fp.main([(what := r.choice(r.choice([x for x in (cut_, things, takes) if x])))[0], str(p), *what[1:]])
        now = seen(p)
        if len(load(p)["log"]) == n0 or not load(p)["log"][-1].get("changes"):
            continue
        run(p, "revert", last(p))
        assert seen(p) == was, (did, what)
        run(p, "revert", last(p))
        assert seen(p) == now, (did, what)
        did.append((last(p), what, was))
    for i, what, was in reversed(did):
        run(p, "revert", i)
        assert seen(p) == was, what


def test_undo_of_as_planned_brings_a_shot_used_twice_back_where_it_stood(three):
    p = three
    for what in (("again", "--shot", "sh020"), ("later", "--shot", "sh010")):
        on_cut(p, *what)
    was = held(p)
    assert order_of(p) == ["sh020", "sh010", "sh020", "sh030"]
    on_cut(p, "planned")
    assert order_of(p) == ["sh010", "sh020", "sh030"]
    run(p, "revert", last(p))
    assert held(p) == was


def test_a_change_that_cannot_be_undone_names_the_one_that_stands_in_the_way(three, capsys):
    p = three
    run(p, "cut", "new")
    n = last(p)
    on_cut(p, "later", "--shot", "sh010")
    moved = last(p)
    on_cut(p, "off", "--shot", "sh020")
    run(p, "revert", last(p))
    assert f"by change {moved} " in will_not(p, capsys, "revert", str(n))
    run(p, "revert", moved)
    run(p, "revert", n)
    assert len(load(p)["films"][0]["cuts"]) == 1


def test_undo_of_a_new_cut_or_a_variant_after_a_removal_was_undone(three):
    p = three
    run(p, "scene", "copy", "s01")
    was = load(p)["films"]
    for new in (("cut", "new"), ("film", "fork", "f01")):
        run(p, *new)
        n = last(p)
        for what in (("scene", "remove", "s01"), ("shot", "s01", "remove", "s01_sh020")):
            made = load(p)["films"]
            run(p, *what)
            run(p, "revert", last(p))
            assert load(p)["films"] == made  # its sounds stand where they stood
        run(p, "revert", n)
        assert [{k: v for k, v in f.items() if k != "cuts_seq"} for f in load(p)["films"]] == [{k: v for k, v in f.items() if k != "cuts_seq"} for f in was]


# --------------------------------------------------------------------------- Undo of what was done before a film held its cut
def then_saved(p, was: dict, now: dict, event: str) -> int:
    """The number of a save that made `now` of `was`, both of before a film held its cut; the world is at `now`."""
    n = len(now["log"]) + 1
    now["log"].append({"date": "2026-12-01T10:00:00Z", "event": event, "n": n, "by": "director", "changes": fp.changes.diff(
        {k: v for k, v in was.items() if k != "log"}, {k: v for k, v in now.items() if k != "log"})})
    save(p, now)
    return n


def as_planned(p, *sounds) -> tuple[dict, dict]:
    """(the world of before, its scene), as planned and with nothing trimmed; sounds: when each starts."""
    led = before(p)
    sc = led["scenes"][0]
    one = sc["audio"][0]
    sc.pop("cut_order")
    sc["jobs"][0]["takes"][1].pop("trim")
    sc["audio"] = [{**one, "id": f"a0{i}", "at_s": t} for i, t in enumerate(sounds, 1)]
    return led, sc


@pytest.mark.parametrize("opened", [False, True])
def test_a_trimmed_shot_removed_before_comes_back_with_its_trim(three, opened):
    p, jid = three, other(three)
    was, sc = as_planned(p)
    take = sc["jobs"][-1]["takes"][0]
    take.update(verdict="approved", trim={"sh030": {"in_s": 7, "out_s": 8}})
    now = copy.deepcopy(was)
    sc = now["scenes"][0]
    sc["shots"], sc["jobs"][-1]["shots"] = sc["shots"][:2], []
    n = then_saved(p, was, now, "shot s01_sh030 removed")
    if opened:
        run(p, "scene", "set", "s02", "--name", "Any save")
    run(p, "revert", str(n))
    assert of_shots(p)[-1] == ("sh030", f"{jid}/1", {"in_s": 7, "out_s": 8}) and plays(p)[-1] == (["s01_sh030"], f"{jid}/1", 6, 7)


def test_a_sound_starts_when_it_did_when_a_newer_run_is_used_before(full):
    """A sound lay under sh020 trimmed to 1-3; the run whose take is used now begins elsewhere."""
    p = full
    led, sc = as_planned(p, 3.5)
    sc["jobs"][0]["takes"][1]["trim"] = {"sh020": {"in_s": 1, "out_s": 3}}
    sc["audio"][0]["under"] = {"shot": "s01_sh020", "src_s": 2.5, "t": 3.5}
    save(p, led)
    assert heard_at(p) == [3.5]
    run(p, "scene", "set", "s02", "--name", "Any save")
    assert heard_at(p) == [3.5]
    on_cut(p, "trim", "--shot", "sh020", "--from", "1", "--to", "2.5")  # it is in step with its shot again
    assert heard_at(p) == [4.5]
    run(p, "revert", last(p))
    assert heard_at(p) == [3.5]
    run(p, "revert", last(p))
    assert heard_at(p) == [4.5]


def test_undo_of_a_trim_leaves_a_sound_that_kept_its_number_as_it_was(three):
    """It lay at 7 s of the scene, under no shot; the trim puts it at 7 s of the last shot's piece."""
    p = three
    led = load(p)
    sound = cuts.in_use(led["films"][0])["sounds"][0]
    sound.pop("piece")
    sound["at_s"] = 7
    save(p, led)
    was = held(p)["sounds"]
    on_cut(p, "trim", "--shot", "sh030", "--from", "0", "--to", "1")
    run(p, "revert", last(p))
    assert held(p)["sounds"] == was and heard_at(p) == [7]


@pytest.mark.parametrize("step", ["later", "off"])
def test_a_sound_whose_moment_was_trimmed_off_before_goes_with_its_shot_as_it_did(three, capsys, step):
    """It lay under sh010 at 1.5 s when 2 s of it were cut away; then the take of a newer run was used, which has the moment."""
    p = three
    led, sc = as_planned(p, 1.5)
    sc["audio"][0]["under"] = {"shot": "s01_sh010", "src_s": 1.5, "t": 1.5}
    sc["jobs"][0]["takes"][1]["trim"] = {"sh010": {"in_s": 2, "out_s": 3}}
    sc["jobs"][1]["takes"][0]["verdict"] = "approved"
    was, shots = copy.deepcopy(sc), sc["shots"]
    save(p, led)
    assert heard_at(p) == [1.5]
    before_ = cut_was.moments(was, shots)
    cut_was.arrange(was, shots, step, "s01_sh010")
    cut_was.follow(was, before_, cut_was.moments(was, shots))
    told = says(p, capsys, "scene", "cut", "s01", step, "--shot", "sh010")
    assert heard_at(p) == [was["audio"][0]["at_s"]] and ("moved along" in told) == (was["audio"][0]["at_s"] != 1.5)
    assert ("1 sound moved along" in told) == (step == "later")
    run(p, "revert", last(p))
    assert heard_at(p) == [1.5]


def test_undo_of_a_shorter_shot_and_of_a_removed_take_from_before_sounds_as_it_did(full):
    p = full
    was, sc = as_planned(p, 5)
    now = copy.deepcopy(was)
    now["scenes"][0]["shots"][0]["range_s"], now["scenes"][0]["shots"][1]["range_s"], now["scenes"][0]["audio"][0]["at_s"] = [0, 2], [2, 5], 4
    n = then_saved(p, was, now, "shot s01_sh010 is shorter")
    assert heard_at(p) == [4]
    run(p, "revert", str(n))
    assert heard_at(p) == [5]


def test_undo_of_a_removed_trimmed_take_from_before_leaves_its_sound_where_it_is(full):
    p = full
    was, sc = as_planned(p, 3)
    sc["jobs"][0]["takes"][1]["trim"] = {"sh010": {"in_s": 0, "out_s": 1}}
    now = copy.deepcopy(was)
    now["scenes"][0]["jobs"][0]["takes"].pop()
    n = then_saved(p, was, now, "take j1/2 removed")
    assert heard_at(p) == [3]
    run(p, "revert", str(n))
    assert heard_at(p) == [3] and of_shots(p)[0] == ("sh010", "j1/2", {"in_s": 0, "out_s": 1})


def test_a_take_removed_before_comes_back_behind_the_newer_one_used_since(full):
    p = full
    was, sc = as_planned(p)
    sc["jobs"][0]["takes"][0]["verdict"], sc["jobs"][0]["takes"][1]["verdict"] = "approved", "pending"
    now = copy.deepcopy(was)
    now["scenes"][0]["jobs"][0]["takes"].pop(0)
    n = then_saved(p, was, now, "take j1/1 removed")
    run(p, "take", "j1", "2", "approve")
    run(p, "revert", str(n))
    assert [x[1] for x in plays(p)] == ["j1/2"]


def test_a_shot_removed_before_plays_its_own_run_again_though_a_newer_run_plays_the_others(full):
    p, jid = full, other(full)
    was, sc = as_planned(p)
    sc["jobs"][0]["takes"][1]["trim"] = {"sh020": {"in_s": 3.5, "out_s": 5}}
    sc["jobs"][1]["takes"][0]["verdict"] = "approved"
    now = copy.deepcopy(was)
    sc = now["scenes"][0]
    sc["shots"].pop()
    sc["jobs"][0]["shots"] = ["s01_sh010"]
    n = then_saved(p, was, now, "shot s01_sh020 removed")
    run(p, "revert", str(n))
    assert plays(p) == [(["s01_sh010"], f"{jid}/1", 0, 3), (["s01_sh020"], "j1/2", 3, 4.5)]


def copied_before(p) -> tuple[dict, dict]:
    """(before, after) a scene was copied, with sounds laid."""
    was, sc = as_planned(p, 4, 1)
    sc["cut_order"] = ["sh020", "sh010"]
    now = copy.deepcopy(was)
    new = json.loads(json.dumps(now["scenes"][0]).replace("s01", "s03"))
    new["order"], new["jobs"] = 3, []
    now["scenes"].append(new)
    return was, now


@pytest.mark.parametrize("since", [(), ("scene", "set", "s02", "--name", "Any save"), ("scene", "cut", "s01", "later", "--shot", "sh020")])
def test_undo_of_a_scene_copied_before(full, since):
    p = full
    n = then_saved(p, *copied_before(p), "scene s01 copied")
    if since:
        run(p, *since)
    run(p, "revert", str(n))
    assert [s["id"] for s in load(p)["scenes"]] == ["s01", "s02"] and {x["id"].split("/")[0] for x in held(p)["sounds"]} == {"s01"}
    assert len(plays(p)) == 2 or since[:2] == ("scene", "cut")


def test_undo_of_a_scene_copied_before_and_cut_since_names_the_change_to_undo_first(full, capsys):
    p = full
    n = then_saved(p, *copied_before(p), "scene s01 copied")
    run(p, "scene", "cut", "s03", "later", "--shot", "sh020")
    then = last(p)
    assert f"by change {then}" in will_not(p, capsys, "revert", str(n))
    run(p, "revert", then)
    run(p, "revert", last(p))
    run(p, "revert", last(p))
    run(p, "revert", str(n))
    assert [s["id"] for s in load(p)["scenes"]] == ["s01", "s02"]


@pytest.mark.parametrize("since", [False, True])
def test_undo_of_a_variant_made_before(full, since):
    p = full
    was, sc = as_planned(p, 4, 1)
    now = copy.deepcopy(was)
    new = json.loads(json.dumps(now["scenes"][0]).replace("s01", "s03"))
    new.update(film="f02", jobs=[])
    now["scenes"].append(new)
    now["films"].append({**copy.deepcopy(now["films"][0]), "id": "f02", "title": "A variant", "finish": None, "forked_from": {"film": "f01"}})
    n = then_saved(p, was, now, "film f02 is a variant")
    if since:
        run(p, "scene", "set", "s02", "--name", "Any save")
    run(p, "revert", str(n))
    assert [f["id"] for f in load(p)["films"]] == ["f01"] and [s["id"] for s in load(p)["scenes"]] == ["s01", "s02"]


def test_put_back_as_planned_keeps_a_sound_in_step_with_a_shot_that_was_left_out(full):
    p = full
    on_cut(p, "trim", "--shot", "sh020", "--from", "3.5", "--to", "6")
    assert heard_at(p) == [3.5]
    on_cut(p, "off", "--shot", "sh020")
    on_cut(p, "planned")
    assert heard_at(p) == [4]


def test_a_take_is_used_while_any_cut_has_it_and_in_none_once_set_aside(full):
    p = full
    take = lambda n: next(t for t in load(p)["scenes"][0]["jobs"][0]["takes"] if t["n"] == n)["verdict"]
    run(p, "take", "j1", "2", "approve")
    n = last(p)
    run(p, "cut", "new")
    run(p, "revert", n)
    assert [of_shots(p, c)[0][1] for c in load(p)["films"][0]["cuts"]] == ["j1/1", "j1/2"] and take(2) == "used"
    run(p, "cut", "use", "cut1")
    run(p, "take", "j1", "2", "reject")
    assert [of_shots(p, c)[0][1] for c in load(p)["films"][0]["cuts"]] == ["j1/1", "j1/1"] and take(2) == "rejected"
    run(p, "revert", last(p))
    assert [of_shots(p, c)[0][1] for c in load(p)["films"][0]["cuts"]] == ["j1/1", "j1/2"] and take(2) == "used"


def test_claude_is_told_what_a_take_is_in_the_cut_of_now(pdesk):
    d = pdesk
    L = fp.Ledger(str(d.projects / "beta")).load()
    sc, jb = next((sc, jb) for sc in L.data["scenes"] for jb in sc["jobs"] if jb["takes"])
    t, base = jb["takes"][0], d.projects / "beta"
    cut.decide(L.data, sc, jb, t, "approved")
    for want in ("approved", "superseded"):
        lines = [*d.app.item_job(L, "beta", base, jb["id"])[1], *d.app.item_take(L, "beta", base, cuts.ref(jb, t))[1]]
        assert sum(want in x for x in lines) == 2 and not any("used" in x for x in lines)
        for piece in cuts.everything(cuts.of(L.data, sc)):
            piece.update(take=None, takes=[])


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


# --------------------------------------------------------------------------- against how it played before
def made_up(n: int) -> tuple[dict, list[dict]]:
    """(a ledger of before with one scene, its shots with those only the plan's text has), a different one for each n."""
    r = random.Random(n)
    names, at, shots = [f"sh{i:02d}0" for i in range(1, r.randint(2, 6) + 1)], 0, []
    for x in names:
        long = r.choice([1, 2, 3])
        shots.append({"id": f"s01_{x}", "range_s": None if r.random() < 0.06 else [at, at + long]})
        at += long + (r.choice([-0.5, 1]) if r.random() < 0.1 else 0)
    if not any(s["range_s"] for s in shots):
        shots[0]["range_s"] = [0, 2]
    own = [s for s in shots if r.random() < 0.7] or shots[:1]
    jobs = []
    for j in range(r.randint(1, 4)):
        holds = sorted(r.sample([s["id"] for s in shots], r.randint(1, len(shots))))
        takes = []
        for k in range(1, r.randint(1, 3) + 1):
            t = {"n": k, "path": f"jobs/j{j + 1}/take_{k}.mp4", "verdict": r.choice(["approved", "approved", "superseded", "pending", "rejected"]), "notes": [],
                 "filmed": [{"id": s, "length_s": r.choice([1, 2, 3])} for s in holds if r.random() < 0.9]}
            if r.random() < 0.5:
                a = r.choice([0, 0.5, 1])
                t["trim"] = {r.choice(holds)[4:]: {"in_s": a, "out_s": a + r.choice([0.5, 1, 2]), **({"lead_s": 0.5} if a and r.random() < 0.3 else {})}}
            takes.append(t)
        jobs.append({"id": f"j{j + 1}", "shots": holds, "takes": takes, "inputs": {}, "prompt": None})
    sc = {"id": "s01", "film": "f01", "order": 1, "shots": copy.deepcopy(own), "jobs": jobs, "lines": [], "notes": [], "artifacts": {},
          "audio": [{"id": f"a0{i}", "kind": r.choice(["sfx", "voice", "song"]), "at_s": r.randint(0, int(at)) + r.choice([0, 0.25])} for i in range(1, r.randint(1, 4))]}
    if len(own) < len(shots):  # the text that has the others
        sc["plan"] = {"current": "v1", "versions": [{"v": "v1", "path": "scenes/s01/plan_v001.md"}]}
    if r.random() < 0.5:
        sc["cut_order"] = r.sample(names, r.randint(1, len(names)))
    if r.random() < 0.4:
        sc["cut_off"] = r.sample(names, r.randint(1, len(names) - 1))
    if len({x for x in sc.get("cut_off", [])} | {s["id"][4:] for s in shots if not s["range_s"]}) == len(names):
        sc.pop("cut_off")
    if n % 2:
        cut_then(sc, shots, random.Random(-n))
    return {"films": [{"id": "f01", "title": "", "finish": None}], "scenes": [sc]}, shots


def cut_then(sc: dict, shots: list[dict], r: random.Random) -> None:
    """A few presses of before on the scene: moved, left out, trimmed, each with what lay under it; a take used or set aside, which moved no sound."""
    for _ in range(r.randint(1, 6)):
        step, sid = r.choice(["earlier", "later", "off", "on", "trim", "whole", "use", "use", "aside"]), r.choice([s["id"] for s in shots if s["range_s"]])
        if step in ("use", "aside"):
            jb = r.choice(sc["jobs"])
            t = r.choice(jb["takes"])
            for x in jb["takes"] if step == "use" else ():
                x["verdict"] = "superseded" if x["verdict"] == "approved" else x["verdict"]
            t["verdict"] = "approved" if step == "use" else "rejected"
            continue
        on, off, before_ = cut_was.on_the_cut(sc, sid), sid in cut_was.off_of(sc, shots), cut_was.moments(sc, shots)
        if step in ("trim", "whole") and (not on or off) or (step == "on") != off or step == "off" and len(cut_was.arranged(sc, shots)) < 2:
            continue
        if step in ("trim", "whole"):
            cut_was.set_trim(sc, on[1], sid, {"in_s": r.choice([0, 0.5, 1]), "out_s": r.choice([1.5, 2, 3])} if step == "trim" else None)
        else:
            cut_was.arrange(sc, shots, step, sid)
        cut_was.follow(sc, before_, cut_was.moments(sc, shots))


def same_on_both(n: int) -> str | None:
    """Where the scene made up for n plays or sounds otherwise than before, as it is taken in and after each of a few presses; None: nowhere."""
    r, (old, shots) = random.Random(n + 0.5), made_up(n)
    new = copy.deepcopy(old)
    cuts.migrate(new)
    a, b = old["scenes"][0], new["scenes"][0]
    ends = sorted(s["range_s"] for s in shots if s["range_s"])
    over = any(x[1] > y[0] for x, y in zip(ends, ends[1:]))  # two shots of the plan at one time: a sound there now stays with one of them
    did = []
    for _ in range(6):
        here = [(x["job"]["id"], x["take"]["n"], x["start_s"], x["end_s"], x["in_s"], x["shots"], x["lead_s"], x["tail_s"]) for x in cut.lay(new, b, shots)]
        if (want := cut_was.lay(a, shots)) != here:
            return f"{did}: played {want}, plays {here}"
        want, here = {x["id"]: x["at_s"] for x in a["audio"]}, {x["id"]: x["at_s"] for x in cut.sounds(new, b, shots)}
        if not over and any(abs(want[k] - here[k]) > 2e-3 for k in want):
            return f"{did}: sounded at {want}, sounds at {here}"
        step, sid = r.choice(["earlier", "later", "off", "on", "planned", "trim", "whole"]), r.choice([s["id"] for s in shots if s["range_s"]])
        on, off = cut_was.on_the_cut(a, sid), sid in cut_was.off_of(a, shots)
        if step in ("trim", "whole") and (not on or off) or (step == "on") != off and step != "planned" or step == "off" and len(cut_was.arranged(a, shots)) < 2:
            continue
        did.append((step, sid))
        before_ = cut_was.moments(a, shots)
        cut.settle(new, b, shots)
        c = cuts.of(new, b)
        p, now = (cuts.pieces(c, "s01", sid) + cuts.left(c, "s01", sid))[0], cut.moments(new, b, shots)
        if step in ("trim", "whole"):
            to = {"in_s": 0.5, "out_s": r.choice([1, 1.5, 2])} if step == "trim" else None
            cut_was.set_trim(a, on[1], sid, to)
            cuts.set_trim(p, to)
        else:
            cut_was.arrange(a, shots, step, sid)
            cut.arrange(new, b, shots, step, p)
        cut_was.follow(a, before_, cut_was.moments(a, shots))
        cut.follow(new, b, now, cut.moments(new, b, shots))
        cuts.keep(new, copy.deepcopy(new))
    return None


def test_every_made_up_scene_plays_and_sounds_as_it_did_with_shots_only_the_plan_has_too():
    assert [(n, x) for n in range(800) if (x := same_on_both(n))] == []


@pytest.mark.parametrize("arranged", [False, True])
def test_undo_of_leaving_out_a_shot_that_stood_behind_one_that_was_removed_then(three, capsys, arranged):
    p = three
    run(p, "shot", "s01", "add", "s01_sh040", "--range", "9", "12")
    for step, sid in [("earlier", "sh040")] * 3 + [("later", "sh010")] * 2 if arranged else ():
        on_cut(p, step, "--shot", sid)
    was = order_of(p)
    assert was == (["sh040", "sh020", "sh030", "sh010"] if arranged else ["sh010", "sh020", "sh030", "sh040"])
    run(p, "shot", "s01", "remove", "s01_sh020")
    gone = last(p)
    on_cut(p, "off", "--shot", "sh030")
    off = last(p)
    run(p, "revert", gone)
    assert order_of(p) == [x for x in was if x != "sh030"]
    run(p, "revert", off)
    assert order_of(p) == was and not held(p)["left_out"]


def test_undo_of_a_move_is_still_refused_when_the_shot_that_came_back_was_not_all_that_moved(three, capsys):
    p = three
    run(p, "shot", "s01", "add", "s01_sh040", "--range", "9", "12")
    run(p, "shot", "s01", "remove", "s01_sh020")
    gone = last(p)
    on_cut(p, "later", "--shot", "sh030")
    later = last(p)
    run(p, "revert", gone)
    on_cut(p, "earlier", "--shot", "sh030")
    moved = last(p)
    assert f"by change {moved} " in will_not(p, capsys, "revert", later)
