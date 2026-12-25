"""core/cut.py by itself: takes and jobs by their names, what is picked, what a file holds and why a take is not on the cut. Which
take the film shows for a shot, and the jobs that stand, are tested with fp (test_film_production.py)."""
from __future__ import annotations

import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from film_production.core import cut  # noqa: E402


def take(n, verdict="pending", shots=None, **k) -> dict:
    return {"n": n, "verdict": verdict, "path": f"takes/{n}.mp4", **({"made_with": {"shots": [{"id": s, "length_s": x} for s, x in shots]}}
                                                                    if shots else {}), **k}


def scene(*jobs) -> dict:
    """Shots of 3 s: every one a job names. jobs: (id, shots, takes)."""
    names = sorted({s for _, shots, _ in jobs for s in shots})
    return {"id": "s01", "shots": [{"id": f"s01_{s}", "range_s": [3 * i, 3 * i + 3]} for i, s in enumerate(names)],
            "jobs": [{"id": jid, "shots": shots, "takes": takes} for jid, shots, takes in jobs]}


def test_a_job_and_a_take_are_found_by_their_names():
    sc = scene(("j1", ["a"], [take(1, request_id=None), take(3, request_id="r3")]), ("j2", ["b"], []))
    data, (one, two) = {"scenes": [sc]}, sc["jobs"]
    assert cut.job_of(data, "j2") == (sc, two) and cut.job_of(data, "j9") == (None, None)
    assert cut.take_of(one, 3) is cut.take_of(one, "3") is cut.take_ref(data, "j1/3") is cut.take_of_request(one, "r3") is one["takes"][1]
    for ref in ("j1/2", "j1", "j1/", "j9/1", "j1/x", "j2/1", None):
        assert cut.take_ref(data, ref) is None
    assert cut.take_of_request(one, None) is None  # a take of no request is not the one of an unknown request
    assert (cut.numbers(one), cut.last_n(one), cut.last_n(two)) == ([1, 3], 3, 0)


def test_one_take_is_picked_and_the_newest_counts_where_an_older_ledger_has_two():
    jb = {"id": "j1", "takes": [take(1, "superseded"), take(3, "approved"), take(2, "approved"), take(4, "rejected"), take(5)]}
    assert cut.picked_take(jb)["n"] == 3 and [t["n"] for t in cut.all_picked(jb)] == [3, 2]
    assert [t["n"] for t in cut.since_picked(jb)] == [4, 5]
    assert cut.tally(jb["takes"]) == {"total": 5, "pending": 1, "approved": 2, "rejected": 1}
    assert [t["n"] for t in cut.decide(jb["takes"], jb["takes"][4], "approved")] == [3, 2]
    assert [t["verdict"] for t in jb["takes"]] == ["superseded"] * 3 + ["rejected", "approved"]
    assert cut.decide(jb["takes"], jb["takes"][0], "rejected") == [] and cut.picked_take(jb)["n"] == 5


def test_a_take_passed_over_by_a_later_pick_waits_no_more():
    jb = {"takes": [{"n": n, "verdict": v} for n, v in enumerate(("pending", "rejected", "pending", "superseded", "approved"), 1)]}
    sc = {"jobs": [jb]}
    assert cut.to_pick(sc, jb) == []
    jb["takes"].append({"n": 6, "verdict": "pending"})                                   # one that came after it does
    assert [t["n"] for t in cut.to_pick(sc, jb)] == [6]
    jb["takes"][4]["verdict"] = "rejected"                                               # the pick is taken back: the old ones stay passed over
    assert [t["n"] for t in cut.to_pick(sc, jb)] == [6]
    none_yet = {"takes": [{"n": 1, "verdict": "pending"}, {"n": 2, "verdict": "rejected"}, {"n": 3, "verdict": "pending"}]}
    assert [t["n"] for t in cut.to_pick({"jobs": [none_yet]}, none_yet)] == [1, 3]


def test_a_take_waits_no_more_once_a_later_take_of_another_job_shows_its_shots():
    old = {"id": "j1", "shots": ["s1_a"], "takes": [take(1, date="2026-01-01")]}
    whole = {"id": "j2", "shots": ["s1_a", "s1_b"], "takes": [take(1, "approved", date="2026-01-02")]}
    sc = {"id": "s1", "jobs": [old, whole]}
    assert cut.to_pick(sc, old) == []
    whole["takes"][0]["date"] = "2025-12-31"                                             # an earlier one took nothing over from it
    assert [t["n"] for t in cut.to_pick(sc, old)] == [1]
    old["shots"].append("s1_c")                                                          # nor does one that lacks a shot of it
    whole["takes"][0]["date"] = "2026-01-02"
    assert [t["n"] for t in cut.to_pick(sc, old)] == [1]


def test_the_record_of_a_failed_request_is_not_a_take_to_pick():
    jb = {"id": "j1", "takes": [take(1, path="jobs/j1/take_1.json"), take(2), take(3, "rejected")]}
    assert [t["n"] for t in cut.to_pick({"jobs": [jb]}, jb)] == [2]


def test_what_a_file_holds_is_fixed_and_read_the_same_from_both_places():
    rows = [{"id": "s01_b", "length_s": 2}, {"id": "a", "length_s": None}, {"id": "c", "length_s": 1.5}]
    f = cut.filmed({"made_with": {"shots": rows}})
    assert f == cut.filmed({"filmed": rows}) and f.stored() == rows
    assert f.starts({"id": "s01"}) == {"b": 0, "a": 2, "c": 2}
    with pytest.raises(FrozenInstanceError):
        f.shots = ()
    for t in (None, {}, {"made_with": None}, {"filmed": "a"}, {"filmed": ["a", {}]}):
        assert not cut.filmed(t)


def test_a_take_from_before_that_was_kept_gets_it_at_the_save_that_changes_its_shots():
    was = {"scenes": [scene(("j1", ["a", "b"], [take(1), take(2, shots=[("b", 9)])]))]}
    data = {"scenes": [scene(("j1", ["b"], [take(1), take(2, shots=[("b", 9)]), take(3)]))]}
    now = lambda sc, jb: cut.to_film(sc, jb, sc["shots"])
    cut.keep_filmed(was, was, now)
    assert not any("filmed" in t for t in was["scenes"][0]["jobs"][0]["takes"])  # nothing changed
    cut.keep_filmed(data, was, now)
    one, two, three = data["scenes"][0]["jobs"][0]["takes"]
    assert one["filmed"] == [{"id": "s01_a", "length_s": 3}, {"id": "s01_b", "length_s": 3}]
    assert "filmed" not in two and "filmed" not in three  # it says so itself; it was not there before


def test_every_approved_take_that_is_not_on_the_cut_has_its_reason():
    old, new = take(1, "approved"), take(2, "approved")
    sc = scene(("j1", ["a"], [take(1, "approved")]), ("j2", ["a", "b"], [old, new]), ("j3", [], [take(1, "approved")]))
    j1, j2, j3 = sc["jobs"]
    laid = {x["job"]["id"] for x in cut.lay(sc, sc["shots"])}
    assert laid == {"j2"}
    assert cut.off_the_cut(sc, j1, j1["takes"][0], laid) == "a newer job carries its shots"
    assert cut.off_the_cut(sc, j2, old, laid) == "take 2 of the same job is newer and approved"
    assert cut.off_the_cut(sc, j3, j3["takes"][0], laid) == "its job names no shots"
    assert cut.off_the_cut(sc, j2, new, laid) is None
    assert cut.off_the_cut(sc, j2, new, set()) == "its shots have no times, or other shots lie over them"
    assert cut.also_picked(sc, "s01_a", "j2") == [(j1, j1["takes"][0])] and cut.also_picked(sc, "a", "j1") == [(j2, new)]


def test_the_newest_take_of_a_shot_is_of_the_newest_job_whose_file_holds_it():
    sc = scene(("j1", ["a", "b"], [take(1)]), ("j2", ["a", "b"], [take(1, shots=[("a", 3)])]), ("j3", ["a"], []))
    last = lambda jb: next(reversed(jb["takes"]), None)
    at = lambda shot: (got := cut.newest(sc, shot, last)) and got[0]["id"]
    assert (at("a"), at("b"), at("c")) == ("j2", "j1", None)
    assert cut.carried(sc, "a") == (sc["jobs"][2], None) and cut.on_the_cut(sc, "a") is None  # nothing is picked


def plays(sc) -> list:
    return [([cut.short_id(sc, s) for s in x["shots"]], x["start_s"], x["end_s"], x["in_s"]) for x in cut.lay(sc, sc["shots"])]


def test_shots_are_moved_and_left_out_on_the_cut_alone():
    """The take stays whole: its pieces are played from where they stand in its file. The shots keep their own times."""
    sc = scene(("j1", ["a", "b", "c"], [take(1, "approved", [("a", 3), ("b", 3), ("c", 3)])]))
    planned = [dict(s) for s in sc["shots"]]
    assert plays(sc) == [(["a", "b", "c"], 0, 9, 0)] and cut.arranged(sc, sc["shots"]) is sc["shots"]
    assert cut.arrange(sc, sc["shots"], "earlier", "s01_c")
    assert plays(sc) == [(["a"], 0, 3, 0), (["c"], 3, 6, 6), (["b"], 6, 9, 3)]
    assert cut.arrange(sc, sc["shots"], "off", "s01_a")
    assert plays(sc) == [(["c"], 0, 3, 6), (["b"], 3, 6, 3)]
    assert not cut.arrange(sc, sc["shots"], "earlier", "s01_c")  # it is the first that plays: the one left out does not count
    assert cut.arrange(sc, sc["shots"], "on", "s01_a") and plays(sc)[0] == (["a"], 0, 3, 0)
    assert cut.arrange(sc, sc["shots"], "later", "s01_c") and "cut_order" not in sc  # back where the plan has it
    assert cut.arrange(sc, sc["shots"], "later", "s01_a") and cut.arrange(sc, sc["shots"], "planned", None)
    assert plays(sc) == [(["a", "b", "c"], 0, 9, 0)] and sc["shots"] == planned and not {"cut_order", "cut_off"} & set(sc)


def test_a_shot_the_plan_gains_or_loses_finds_its_place_in_a_cut_made_by_hand():
    sc = scene(("j1", ["a", "b", "c"], []))
    sc["cut_order"], sc["cut_off"] = ["c", "a", "gone"], ["gone"]
    assert cut.cut_order(sc, sc["shots"]) == ["s01_c", "s01_a", "s01_b"]
    assert [s["range_s"] for s in cut.arranged(sc, sc["shots"])] == [[0, 3], [3, 6], [6, 9]]


def test_a_take_whose_shots_are_all_left_out_says_so():
    sc = scene(("j1", ["a"], [take(1, "approved")]), ("j2", ["b"], [take(1, "approved")]))
    sc["cut_off"] = ["a"]
    laid = {x["job"]["id"] for x in cut.lay(sc, sc["shots"])}
    assert laid == {"j2"} and cut.off_the_cut(sc, sc["jobs"][0], sc["jobs"][0]["takes"][0], laid) == "its shots are left out of the cut"


def test_a_shot_trimmed_by_eye_plays_that_part_of_its_take_and_the_rest_closes_up():
    sc = scene(("j1", ["a", "b", "c"], [take(1, "approved", [("a", 3), ("b", 3), ("c", 3)])]))
    t = sc["jobs"][0]["takes"][0]
    assert cut.source_of(sc, sc["shots"], "s01_b") == (3, 6)
    assert cut.set_trim(sc, t, "s01_b", {"in_s": 3.5, "out_s": 5})
    assert not cut.set_trim(sc, t, "s01_b", {"in_s": 3.5, "out_s": 5})                    # the same again changes nothing
    assert plays(sc) == [(["a"], 0, 3, 0), (["b"], 3, 4.5, 3.5), (["c"], 4.5, 7.5, 6)]
    assert cut.source_of(sc, sc["shots"], "s01_b") == (3.5, 5) and not cut.by_hand(sc)
    cut.set_trim(sc, t, "s01_b", {"in_s": 2, "out_s": 7})                                 # longer than planned: the file has it
    assert plays(sc) == [(["a"], 0, 3, 0), (["b"], 3, 8, 2), (["c"], 8, 11, 6)]
    assert cut.arrange(sc, sc["shots"], "planned", None) and "trim" not in t and plays(sc) == [(["a", "b", "c"], 0, 9, 0)]


def test_a_trim_is_of_its_take_alone():
    sc = scene(("j1", ["a"], [take(1, "approved", [("a", 3)]), take(2, shots=[("a", 3)])]))
    one, two = sc["jobs"][0]["takes"]
    cut.set_trim(sc, one, "s01_a", {"in_s": 1, "out_s": 2})
    cut.decide(sc["jobs"][0]["takes"], two, "approved")
    assert plays(sc) == [(["a"], 0, 3, 0)] and not cut.by_hand(sc)
    cut.decide(sc["jobs"][0]["takes"], one, "approved")
    assert plays(sc) == [(["a"], 0, 1, 1)]                                               # used again, it has its trim again


def test_a_takes_own_sound_starts_before_its_picture_or_goes_on_after_it():
    sc = scene(("j1", ["a"], [take(1, "approved", [("a", 3)])]), ("j2", ["b"], [take(1, "approved", [("b", 3)])]))
    a, b = (jb["takes"][0] for jb in sc["jobs"])
    said = lambda: [(x["job"]["id"], x["start_s"], x["end_s"], x["in_s"], x["of"]) for x in cut.heard(cut.lay(sc, sc["shots"]), 6)]
    assert said() == []                                                                  # each is heard with its picture
    cut.set_trim(sc, b, "s01_b", {"in_s": 1, "out_s": 4, "lead_s": 0.5})
    assert said() == [("j2", 2.5, 6, 0.5, [1])]
    cut.set_trim(sc, a, "s01_a", {"in_s": 0, "out_s": 3, "tail_s": -0.5})
    assert said() == [("j1", 0, 2.5, 0, [0]), ("j2", 2.5, 6, 0.5, [1])]
    cut.set_trim(sc, b, "s01_b", {"in_s": 1, "out_s": 4, "lead_s": 5, "tail_s": 9})       # never before the file, nor past the scene
    assert said()[1] == ("j2", 2, 6, 0, [1])


def test_one_files_sound_is_not_heard_over_itself():
    sc = scene(("j1", ["a", "b"], [take(1, "approved", [("a", 3), ("b", 3)])]))
    cut.set_trim(sc, sc["jobs"][0]["takes"][0], "s01_b", {"in_s": 3, "out_s": 6, "lead_s": 1})
    assert [(x["start_s"], x["end_s"], x["in_s"], x["of"]) for x in cut.heard(cut.lay(sc, sc["shots"]), 6)] == [(0, 6, 0, [0, 1])]


def test_laid_sounds_and_notes_keep_their_moment_in_the_picture():
    sc = scene(("j1", ["a", "b", "c"], [take(1, "approved", [("a", 3), ("b", 3), ("c", 3)])]))
    sc["audio"] = [{"id": "song", "kind": "song", "at_s": 0}, {"id": "v", "kind": "voice", "at_s": 4}, {"id": "s", "kind": "sfx", "at_s": 6.5}]
    sc["notes"] = [{"t": 7, "text": "here"}, {"text": "of the scene"}]
    at = lambda: [x["at_s"] for x in sc["audio"]] + [sc["notes"][0]["t"]]

    def change(do):
        before = cut.moments(sc, sc["shots"])
        do()
        return cut.follow(sc, before, cut.moments(sc, sc["shots"]))

    t = sc["jobs"][0]["takes"][0]
    assert change(lambda: cut.set_trim(sc, t, "s01_b", {"in_s": 3.5, "out_s": 6})) == 2 and at() == [0, 3.5, 6, 6.5]
    assert change(lambda: cut.arrange(sc, sc["shots"], "earlier", "s01_c")) == 2 and at() == [0, 6.5, 3.5, 4]
    assert change(lambda: cut.arrange(sc, sc["shots"], "planned", None)) == 2 and at() == [0, 4, 6.5, 7]
    assert change(lambda: cut.arrange(sc, sc["shots"], "off", "s01_b")) == 1 and at() == [0, 4, 3.5, 4]  # a sound of the shot that is gone stays
    assert change(lambda: cut.arrange(sc, sc["shots"], "earlier", "s01_c")) == 1 and at() == [0, 4, 0.5, 1]
    assert change(lambda: cut.arrange(sc, sc["shots"], "planned", None)) == 1 and at() == [0, 4, 6.5, 7]  # and is under it again with the shot
    assert not any("under" in x for x in sc["audio"])
    change(lambda: cut.arrange(sc, sc["shots"], "off", "s01_b"))
    sc["audio"][1]["at_s"] = 1                                                            # moved by hand since: it is where the director put it
    assert change(lambda: cut.arrange(sc, sc["shots"], "planned", None)) == 1 and at() == [0, 1, 6.5, 7]


def test_a_trim_leaves_the_takes_of_shots_the_plan_no_longer_names_on_the_cut():
    old = {"id": "j0", "shots": ["s01_old"], "takes": [take(1, "approved", [("old", 5)])]}
    sc = scene(("j1", ["s01_a"], [take(1, "approved", [("a", 5)])]), ("j2", ["s01_c"], [take(1, "approved", [("c", 5)])]))
    sc["jobs"].append(old)
    sc["shots"] = [{"id": "s01_a", "range_s": [0, 5]}, {"id": "s01_c", "range_s": [10, 15]}]
    gone = [{"id": "s01_old", "range_s": [5, 10]}]
    laid = lambda: [(x["job"]["id"], x["start_s"], x["end_s"]) for x in cut.lay(sc, sc["shots"], gone)]  # noqa: E731
    assert laid() == [("j1", 0, 5), ("j0", 5, 10), ("j2", 10, 15)]
    cut.set_trim(sc, sc["jobs"][0]["takes"][0], "s01_a", {"in_s": 0, "out_s": 5, "lead_s": 0, "tail_s": 0.5})
    assert laid() == [("j1", 0, 5), ("j0", 5, 10), ("j2", 10, 15)]
    cut.set_trim(sc, sc["jobs"][0]["takes"][0], "s01_a", {"in_s": 0, "out_s": 3, "lead_s": 0, "tail_s": 0})
    assert laid() == [("j1", 0, 3), ("j0", 3, 8), ("j2", 8, 13)]                             # it moves along like the plan's


@pytest.mark.parametrize("shot, at, new", [("b", 6, {"in_s": 2, "out_s": 5}), ("a", 4.5, {"in_s": 0, "out_s": 3})])
def test_a_sound_whose_moment_is_trimmed_off_is_back_with_it(shot, at, new):
    sc = scene(("j1", ["s01_a"], [take(1, "approved", [("a", 5)])]), ("j2", ["s01_b"], [take(1, "approved", [("b", 5)])]))
    sc["shots"] = [{"id": "s01_a", "range_s": [0, 5]}, {"id": "s01_b", "range_s": [5, 10]}]
    sc["audio"] = [{"id": "a01", "kind": "voice", "at_s": at}]
    t = sc["jobs"]["ab".index(shot)]["takes"][0]
    for trim in (new, None):
        was = cut.moments(sc, sc["shots"])
        cut.set_trim(sc, t, f"s01_{shot}", trim)
        cut.follow(sc, was, cut.moments(sc, sc["shots"]))
    assert sc["audio"] == [{"id": "a01", "kind": "voice", "at_s": at}]
