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


def test_the_record_of_a_failed_request_is_not_a_take_to_pick():
    jb = {"id": "j1", "takes": [take(1, path="jobs/j1/take_1.json"), take(2), take(3, "rejected")]}
    assert [t["n"] for t in cut.to_pick(jb)] == [2]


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
