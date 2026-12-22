"""Tests for scripts/film_production/desk/run_times.py: what past runs say about the next, and that nothing is guessed."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "film_production" / "desk"))
import run_times as rt  # noqa: E402


@pytest.mark.parametrize("seconds, text", [(0.3, "under 1 s"), (41, "41 s"), (59.7, "1 min"), (190, "3 min 10 s"),
                                           (3600, "1 h"), (3900, "1 h 5 min"), (7199, "2 h")])
def test_a_length_in_words(seconds, text):
    assert rt.words(seconds) == text


def test_no_past_run_says_so_and_a_like_run_comes_first(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    said = lambda size: rt.said(rt.read([a, b]), "paid", "live", size)  # noqa: E731
    assert said("5 s at 480p") == "no run yet"
    rt.add(a, "paid", "test", "r0", "5 s at 480p", 1)          # a stand-in's time says nothing about the real tool
    rt.add(a, "local", "live", "r1", "5 s at 480p", 700)       # nor does another kind's
    assert said("5 s at 480p") == "no run yet"
    rt.add(a, "paid", "live", "r2", "10 s at 720p", 300)
    assert said("5 s at 480p") == "no run yet like this; the one other (10 s at 720p) took 5 min"
    rt.add(b, "paid", "live", "r3", "15 s at 720p", 600)       # every world's runs are this PC's
    assert said("5 s at 480p") == "no run yet like this; 2 others took 5 min to 10 min, the last (15 s at 720p) 10 min"
    rt.add(b, "paid", "live", "r4", "5 s at 480p", 120)
    assert said("5 s at 480p") == "the last run like this took 2 min"
    rt.add(a, "paid", "live", "r5", "5 s at 480p", 180)
    assert said("5 s at 480p") == "2 past runs like this took 2 min to 3 min"


def test_one_run_counts_once_and_a_broken_line_is_left_out(tmp_path):
    a, copy = tmp_path / "a", tmp_path / "a_2"
    rt.add(a, "paid", "live", "r1", "5 s", 60)
    rt.add(a, "voice", "live", "r2", None, 60)                 # nothing was sent: no time to keep
    f = a / "takes" / "runs" / rt.FILE
    good = json.loads(f.read_text(encoding="utf-8"))
    bad = ["not json", "[]", json.dumps({**good, "run": "x", "seconds": "9"}), json.dumps({**good, "run": "y", "seconds": -1}),
           json.dumps({**good, "run": "z", "seconds": float("nan")}), json.dumps({**good, "run": None}),
           json.dumps(good)]                                   # the same run seen by a second desk
    f.write_text(f.read_text(encoding="utf-8") + "\n".join(bad) + "\n", encoding="utf-8")
    (copy / "takes" / "runs").mkdir(parents=True)
    (copy / "takes" / "runs" / rt.FILE).write_bytes(f.read_bytes())  # an opened archive holds its first world's lines
    assert [r["run"] for r in rt.read([a, copy, tmp_path / "none"])] == ["r1"]
    rt.add(a, "paid", "test", "r3", "5 s", 4)                  # a stand-in's time is never added to a real one's
    assert rt.totals(a) == {"real": {"paid": {"n": 1, "seconds": 60.0, "took": "1 min"}},
                            "stand_in": {"paid": {"n": 1, "seconds": 4.0, "took": "4 s"}}}


def test_the_last_turns_of_a_mode_in_a_few_words(tmp_path):
    said = lambda: rt.last_said(rt.read([tmp_path]), "turn", "live", "ask", "turn")  # noqa: E731
    rt.add(tmp_path, "turn", "live", "t0", "do", 900)
    assert said() == "no run yet"
    rt.add(tmp_path, "turn", "live", "t1", "ask", 600)
    assert said() == "the last turn took 10 min"
    for i in range(2, 7):
        rt.add(tmp_path, "turn", "live", f"t{i}", "ask", i * 10)
    assert said() == "the last 5 turns took 20 s to 1 min"
