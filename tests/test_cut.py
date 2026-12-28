"""core/cut.py by itself: takes and jobs by their names, what is picked, what a file holds and why a take is not on the cut. Which
take the film shows for a shot, and the jobs that stand, are tested with fp (test_film_production.py)."""
from __future__ import annotations

import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from film_production.core import cut, cuts  # noqa: E402


def take(n, verdict="pending", shots=None, **k) -> dict:
    return {"n": n, "verdict": verdict, "path": f"takes/{n}.mp4", **({"made_with": {"shots": [{"id": s, "length_s": x} for s, x in shots]}}
                                                                    if shots else {}), **k}


def scene(*jobs, **held) -> dict:
    """Shots of 3 s: every one a job names. jobs: (id, shots, takes). held: what a scene held of its cut before a film had cuts."""
    names = sorted({s for _, shots, _ in jobs for s in shots})
    return {"id": "s01", "shots": [{"id": f"s01_{s}", "range_s": [3 * i, 3 * i + 3]} for i, s in enumerate(names)],
            "jobs": [{"id": jid, "shots": shots, "takes": takes} for jid, shots, takes in jobs], **held}


def film(*scenes) -> dict:
    """The ledger of one film with these scenes, as it is loaded: approved takes, trims and laid sounds have become its cut."""
    data = {"films": [{"id": "f01"}], "scenes": [{"film": "f01", **sc} for sc in scenes]}
    cuts.migrate(data)
    return data


def one(*jobs, **held) -> tuple[dict, dict]:
    data = film(scene(*jobs, **held))
    return data, data["scenes"][0]


def piece(data, sc, shot, n=0) -> dict:
    c = cuts.of(data, sc)
    return [*cuts.pieces(c, sc["id"], shot), *cuts.left(c, sc["id"], shot)][n]


def step(data, sc, what, shot=None, n=0) -> bool:
    return cut.arrange(data, sc, sc["shots"], what, shot and piece(data, sc, shot, n))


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
    data, sc = one(("j1", ["a"], [take(1, "superseded"), take(3, "approved"), take(2, "approved"), take(4, "rejected"), take(5)]))
    jb = sc["jobs"][0]
    said = lambda: [cut.verdict(data, sc, jb, t) for t in jb["takes"]]
    assert cut.picked_take(data, sc, jb)["n"] == 3 and said() == ["superseded", "approved", "superseded", "rejected", "pending"]
    assert [t["n"] for t in cut.since_picked(jb)] == [4, 5]
    assert cut.tally(data, [(sc, jb)]) == {"total": 5, "pending": 1, "approved": 1, "rejected": 1}
    assert [t["n"] for t in cut.decide(data, sc, jb, jb["takes"][4], "approved")] == [3]
    assert said() == ["superseded"] * 3 + ["rejected", "approved"]
    assert cut.decide(data, sc, jb, jb["takes"][0], "rejected") == [] and cut.picked_take(data, sc, jb)["n"] == 5
    assert cut.decide(data, sc, jb, jb["takes"][4], "rejected") == [] and cut.picked_take(data, sc, jb)["n"] == 3  # the one before plays again


def test_a_take_passed_over_by_a_later_pick_waits_no_more():
    data, sc = one(("j1", ["a"], [take(n, v) for n, v in enumerate(("pending", "rejected", "pending", "superseded", "approved"), 1)]))
    jb = sc["jobs"][0]
    assert cut.to_pick(data, sc, jb) == []
    jb["takes"].append(take(6))                                                          # one that came after it does
    assert [t["n"] for t in cut.to_pick(data, sc, jb)] == [6]
    cut.decide(data, sc, jb, jb["takes"][4], "rejected")                                 # the pick is taken back: the old ones stay passed over
    assert [t["n"] for t in cut.to_pick(data, sc, jb)] == [6]
    data, sc = one(("j1", ["a"], [take(1), take(2, "rejected"), take(3)]))
    assert [t["n"] for t in cut.to_pick(data, sc, sc["jobs"][0])] == [3]                 # of one job only its newest video
    sc["jobs"][0]["archived"] = True
    assert cut.to_pick(data, sc, sc["jobs"][0]) == []


def test_a_take_waits_no_more_once_a_later_take_of_another_job_shows_its_shots():
    data, sc = one(("j1", ["a"], [take(1, date="2026-01-01")]), ("j2", ["a", "b"], [take(1, "approved", date="2026-01-02")]))
    old, whole = sc["jobs"]
    assert cut.to_pick(data, sc, old) == []
    whole["takes"][0]["date"] = "2025-12-31"                                             # an earlier one took nothing over from it
    assert [t["n"] for t in cut.to_pick(data, sc, old)] == [1]
    old["shots"].append("s01_c")                                                         # nor does one that lacks a shot of it
    whole["takes"][0]["date"] = "2026-01-02"
    assert [t["n"] for t in cut.to_pick(data, sc, old)] == [1]


def test_the_record_of_a_failed_request_is_not_a_take_to_pick():
    data, sc = one(("j1", ["a"], [take(1, path="jobs/j1/take_1.json"), take(2), take(3, path="jobs/j1/take_3.json")]))
    assert [t["n"] for t in cut.to_pick(data, sc, sc["jobs"][0])] == [2]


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


def test_a_take_that_is_used_and_not_on_the_cut_has_its_reason():
    data, sc = one(("j1", ["a"], [take(1, "approved")]), ("j2", ["a", "b"], [take(1, "approved"), take(2, "approved")]), ("j3", [], [take(1, "approved")]))
    j1, j2, j3 = sc["jobs"]
    laid = {x["job"]["id"] for x in cut.lay(data, sc, sc["shots"])}
    assert laid == {"j2"}
    assert [cut.verdict(data, sc, jb, t) for jb in sc["jobs"] for t in jb["takes"]] == ["superseded", "superseded", "approved", "approved"]
    assert cut.off_the_cut(data, sc, j3, j3["takes"][0], laid) == "its take names no shots"
    assert cut.off_the_cut(data, sc, j2, j2["takes"][1], laid) is None
    assert cut.off_the_cut(data, sc, j2, j2["takes"][1], set()) == "its shots have no times, or other shots lie over them"
    assert cut.takes_of(sc, "a") == [(j2, j2["takes"][1]), (j2, j2["takes"][0]), (j1, j1["takes"][0])]


def test_the_newest_take_of_a_shot_is_of_the_newest_job_whose_file_holds_it():
    data, sc = one(("j1", ["a", "b"], [take(1)]), ("j2", ["a", "b"], [take(1, shots=[("a", 3)])]), ("j3", ["a"], []))
    last = lambda jb: next(reversed(jb["takes"]), None)
    at = lambda shot: (got := cut.newest(sc, shot, last)) and got[0]["id"]
    assert (at("a"), at("b"), at("c")) == ("j2", "j1", None)
    row = {"id": "s01_a", "piece": piece(data, sc, "a")}
    assert cut.carried(data, sc, row) == (sc["jobs"][2], None) and cut.on_the_cut(data, sc, "a") is None  # nothing is picked


def plays(data, sc) -> list:
    return [([cut.short_id(sc, s) for s in x["shots"]], x["start_s"], x["end_s"], x["in_s"]) for x in cut.lay(data, sc, sc["shots"])]


def test_shots_are_moved_and_left_out_on_the_cut_alone():
    """The take stays whole: its pieces are played from where they stand in its file. The shots keep their own times."""
    data, sc = one(("j1", ["a", "b", "c"], [take(1, "approved", [("a", 3), ("b", 3), ("c", 3)])]))
    planned = [dict(s) for s in sc["shots"]]
    assert plays(data, sc) == [(["a", "b", "c"], 0, 9, 0)] and [s["range_s"] for s in cut.arranged(data, sc, sc["shots"])] == [s["range_s"] for s in planned]
    assert step(data, sc, "earlier", "c") and cut.by_hand(data, sc)
    assert plays(data, sc) == [(["a"], 0, 3, 0), (["c"], 3, 6, 6), (["b"], 6, 9, 3)]
    assert step(data, sc, "off", "a")
    assert plays(data, sc) == [(["c"], 0, 3, 6), (["b"], 3, 6, 3)]
    assert not step(data, sc, "earlier", "c")  # it is the first that plays: the one left out does not count
    assert step(data, sc, "on", "a") and plays(data, sc)[0] == (["a"], 0, 3, 0)
    assert step(data, sc, "later", "c") and not cut.by_hand(data, sc)  # back where the plan has it
    assert step(data, sc, "later", "a") and step(data, sc, "planned") and not step(data, sc, "planned")
    assert plays(data, sc) == [(["a", "b", "c"], 0, 9, 0)] and sc["shots"] == planned and not cut.by_hand(data, sc)


def test_a_shot_the_plan_gains_or_loses_finds_its_place_in_a_cut_made_by_hand():
    data, sc = one(("j1", ["a", "b", "c"], []), cut_order=["c", "a", "gone"], cut_off=["gone"])
    order = lambda: [s["id"] for s in cut.arranged(data, sc, sc["shots"])]
    assert order() == ["s01_c", "s01_a", "s01_b"] and [s["range_s"] for s in cut.arranged(data, sc, sc["shots"])] == [[0, 3], [3, 6], [6, 9]]
    text = [*sc["shots"], {"id": "s01_d", "range_s": [9, 12]}]  # the plan's text has one more, the ledger does not know it yet
    assert [s["id"] for s in cut.arranged(data, sc, text)] == ["s01_c", "s01_d", "s01_a", "s01_b"]
    sc["shots"].append(text[-1])
    cuts.keep(data, None)
    assert order() == ["s01_c", "s01_d", "s01_a", "s01_b"]


def test_a_take_whose_shots_are_all_left_out_says_so():
    data, sc = one(("j1", ["a"], [take(1, "approved")]), ("j2", ["b"], [take(1, "approved")]), cut_off=["a"])
    laid = {x["job"]["id"] for x in cut.lay(data, sc, sc["shots"])}
    assert laid == {"j2"} and cut.off_the_cut(data, sc, sc["jobs"][0], sc["jobs"][0]["takes"][0], laid) == "its shots are left out of the cut"


def test_a_shot_trimmed_by_eye_plays_that_part_of_its_take_and_the_rest_closes_up():
    data, sc = one(("j1", ["a", "b", "c"], [take(1, "approved", [("a", 3), ("b", 3), ("c", 3)])]))
    b = piece(data, sc, "b")
    assert cut.source_of(data, sc, sc["shots"], b) == (3, 6)
    assert cuts.set_trim(b, {"in_s": 3.5, "out_s": 5})
    assert not cuts.set_trim(b, {"in_s": 3.5, "out_s": 5})                                # the same again changes nothing
    assert plays(data, sc) == [(["a"], 0, 3, 0), (["b"], 3, 4.5, 3.5), (["c"], 4.5, 7.5, 6)]
    assert cut.source_of(data, sc, sc["shots"], b) == (3.5, 5) and not cut.by_hand(data, sc)
    cuts.set_trim(b, {"in_s": 2, "out_s": 7})                                             # longer than planned: the file has it
    assert plays(data, sc) == [(["a"], 0, 3, 0), (["b"], 3, 8, 2), (["c"], 8, 11, 6)]
    assert step(data, sc, "planned") and not cuts.trim(b) and plays(data, sc) == [(["a", "b", "c"], 0, 9, 0)]


def test_a_trim_is_of_its_take_alone():
    data, sc = one(("j1", ["a"], [take(1, "approved", [("a", 3)]), take(2, shots=[("a", 3)])]))
    jb = sc["jobs"][0]
    first, two = jb["takes"]
    cuts.set_trim(piece(data, sc, "a"), {"in_s": 1, "out_s": 2})
    cut.decide(data, sc, jb, two, "approved")
    assert plays(data, sc) == [(["a"], 0, 3, 0)] and not cut.by_hand(data, sc)
    cut.decide(data, sc, jb, first, "approved")
    assert plays(data, sc) == [(["a"], 0, 1, 1)]                                          # used again, it has its trim again


def test_a_takes_own_sound_starts_before_its_picture_or_goes_on_after_it():
    data, sc = one(("j1", ["a"], [take(1, "approved", [("a", 3)])]), ("j2", ["b"], [take(1, "approved", [("b", 3)])]))
    a, b = piece(data, sc, "a"), piece(data, sc, "b")
    said = lambda: [(x["job"]["id"], x["start_s"], x["end_s"], x["in_s"], x["of"]) for x in cut.heard(cut.lay(data, sc, sc["shots"]), 6)]
    assert said() == []                                                                  # each is heard with its picture
    cuts.set_trim(b, {"in_s": 1, "out_s": 4, "lead_s": 0.5})
    assert said() == [("j2", 2.5, 6, 0.5, [1])]
    cuts.set_trim(a, {"in_s": 0, "out_s": 3, "tail_s": -0.5})
    assert said() == [("j1", 0, 2.5, 0, [0]), ("j2", 2.5, 6, 0.5, [1])]
    cuts.set_trim(b, {"in_s": 1, "out_s": 4, "lead_s": 5, "tail_s": 9})                   # never before the file, nor past the scene
    assert said()[1] == ("j2", 2, 6, 0, [1])


def test_one_files_sound_is_not_heard_over_itself():
    data, sc = one(("j1", ["a", "b"], [take(1, "approved", [("a", 3), ("b", 3)])]))
    cuts.set_trim(piece(data, sc, "b"), {"in_s": 3, "out_s": 6, "lead_s": 1})
    assert [(x["start_s"], x["end_s"], x["in_s"], x["of"]) for x in cut.heard(cut.lay(data, sc, sc["shots"]), 6)] == [(0, 6, 0, [0, 1])]


def test_laid_sounds_and_notes_keep_their_moment_in_the_picture():
    data, sc = one(("j1", ["a", "b", "c"], [take(1, "approved", [("a", 3), ("b", 3), ("c", 3)])]),
                   audio=[{"id": "song", "kind": "song", "at_s": 0}, {"id": "v", "kind": "voice", "at_s": 4}, {"id": "s", "kind": "sfx", "at_s": 6.5}],
                   notes=[{"t": 7, "text": "here"}, {"text": "of the scene"}])
    shots = sc["shots"]
    at = lambda: [x["at_s"] for x in cut.sounds(data, sc, shots)] + [sc["notes"][0]["t"]]

    def change(do):
        before = cut.moments(data, sc, shots)
        do()
        cut.follow(data, sc, before, cut.moments(data, sc, shots))
        return at()

    assert at() == [0, 4, 6.5, 7]
    assert change(lambda: cuts.set_trim(piece(data, sc, "b"), {"in_s": 3.5, "out_s": 6})) == [0, 3.5, 6, 6.5]
    assert change(lambda: step(data, sc, "earlier", "c")) == [0, 6.5, 3.5, 4]
    assert change(lambda: step(data, sc, "planned")) == [0, 4, 6.5, 7]
    assert change(lambda: step(data, sc, "off", "b")) == [0, 4, 3.5, 4]                   # a sound of the shot that is gone stays
    assert change(lambda: step(data, sc, "earlier", "c")) == [0, 4, 0.5, 1]
    assert change(lambda: step(data, sc, "planned")) == [0, 4, 6.5, 7]                    # and is under it again with the shot
    assert not any("held" in x for x in cuts.of(data, sc)["sounds"])
    change(lambda: step(data, sc, "off", "b"))
    cut.hang(data, sc, shots, cuts.of(data, sc)["sounds"][1], 1)                          # moved by hand since: it is where the director put it
    assert change(lambda: step(data, sc, "planned")) == [0, 1, 6.5, 7]


def test_a_trim_leaves_the_takes_of_shots_the_plan_no_longer_names_on_the_cut():
    sc = scene(("j1", ["s01_a"], [take(1, "approved", [("a", 5)])]), ("j2", ["s01_c"], [take(1, "approved", [("c", 5)])]),
               ("j0", ["s01_old"], [take(1, "approved", [("old", 5)])]))
    sc["shots"] = [{"id": "s01_a", "range_s": [0, 5]}, {"id": "s01_c", "range_s": [10, 15]}]
    data = film(sc)
    sc, a = data["scenes"][0], piece(data, data["scenes"][0], "a")
    gone = [{"id": "s01_old", "range_s": [5, 10]}]
    laid = lambda: [(x["job"]["id"], x["start_s"], x["end_s"]) for x in cut.lay(data, sc, sc["shots"], gone)]  # noqa: E731
    assert laid() == [("j1", 0, 5), ("j0", 5, 10), ("j2", 10, 15)]
    cuts.set_trim(a, {"in_s": 0, "out_s": 5, "lead_s": 0, "tail_s": 0.5})
    assert laid() == [("j1", 0, 5), ("j0", 5, 10), ("j2", 10, 15)]
    cuts.set_trim(a, {"in_s": 0, "out_s": 3, "lead_s": 0, "tail_s": 0})
    assert laid() == [("j1", 0, 3), ("j0", 3, 8), ("j2", 8, 13)]                             # it moves along like the plan's


@pytest.mark.parametrize("shot, at, new", [("b", 6, {"in_s": 2, "out_s": 5}), ("a", 4.5, {"in_s": 0, "out_s": 3})])
def test_a_sound_whose_moment_is_trimmed_off_is_back_with_it(shot, at, new):
    sc = scene(("j1", ["s01_a"], [take(1, "approved", [("a", 5)])]), ("j2", ["s01_b"], [take(1, "approved", [("b", 5)])]))
    sc["shots"] = [{"id": "s01_a", "range_s": [0, 5]}, {"id": "s01_b", "range_s": [5, 10]}]
    data = film({**sc, "audio": [{"id": "a01", "kind": "voice", "at_s": at}]})
    sc = data["scenes"][0]
    for trim in (new, None):
        was = cut.moments(data, sc, sc["shots"])
        cuts.set_trim(piece(data, sc, shot), trim)
        cut.follow(data, sc, was, cut.moments(data, sc, sc["shots"]))
    assert cut.sounds(data, sc, sc["shots"]) == [{"id": "a01", "kind": "voice", "at_s": at}]
