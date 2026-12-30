"""core/camera_solve.py: the camera of a shot from points of the set as its stills show them, and how sure that is."""
from __future__ import annotations

import math
import random

import pytest
from test_film_desk import fp  # noqa: F401  (puts scripts on the path)
from film_production.core import camera_solve

WIDE = 16 / 9
SET = [(-4, 0, -5), (4, 0, -5), (-4, 3, -5), (4, 3, -5), (0, 0.75, -0.5), (2, 0.75, -0.5), (0, 0, -0.5), (2, 0.75, -1.5), (-1.5, 0, 0.5), (-1.5, 1.7, 0.5)]


def seen_by(cams, points=SET, noise=0.0, rng=None):
    off = (lambda: rng.gauss(0, noise)) if noise else (lambda: 0.0)
    rows = []
    for p in points:
        uv = [camera_solve.project(c, WIDE, p) for c in cams]
        rows.append({"world": list(p), "seen": [(x[0] + off(), x[1] + off() * WIDE) if x and 0 <= x[0] <= 1 and 0 <= x[1] <= 1 else None for x in uv]})
    return rows


def cam(position, target, lens=35.0, roll=0.0):
    return {"position": list(position), "target": list(target), "lens": lens, "roll": roll}


def test_exact_points_give_the_camera_back_and_it_is_sure():
    true = cam((2, 1.7, 6), (0, 1, -1), 28)
    got = camera_solve.solve(seen_by([true]), [cam((0, 1.6, 8), (0, 1.2, 0))], WIDE)
    (c,), (within,) = got["cameras"], got["within"]
    assert math.dist(c["position"], true["position"]) < 0.1 and abs(c["lens"] - 28) < 0.6 and got["sure"] == "sure" and got["off"] < 0.001 and got["odd"] == []
    assert within >= math.dist(c["position"], true["position"])


@pytest.mark.parametrize("does, first, last", [
    ("still", cam((1, 1.6, 6), (0, 1, 0)), cam((1, 1.6, 6), (0, 1, 0))),
    ("turns", cam((0, 1.6, 6), (-1, 1, 0)), cam((0, 1.6, 6), (1.2, 1, 0))),
    ("zooms", cam((0, 1.6, 7), (0, 1, 0), 28), cam((0, 1.6, 7), (0, 1, 0), 45)),
    ("travels", cam((0, 1.6, 7), (0, 1, 0)), cam((0.8, 1.6, 5), (0, 1, 0)))])
def test_what_a_camera_does_not_do_is_the_same_in_both_stills(does, first, last):
    rows = seen_by([first, last], noise=0.008, rng=random.Random(3))
    a, b = camera_solve.solve(rows, [cam((0, 1.5, 7.5), (0, 1.2, 0)), cam((0, 1.5, 6.5), (0, 1.2, 0))], WIDE, does)["cameras"]
    turned = math.dist([x - y for x, y in zip(a["target"], a["position"])], [x - y for x, y in zip(b["target"], b["position"])])
    if does != "travels":
        assert a["position"] == b["position"]
        assert (turned < 1e-6) is (does != "turns") and (a["lens"] == b["lens"]) is (does != "zooms")
    else:
        moved = [y - x for x, y in zip(a["position"], b["position"])]
        assert a["lens"] == b["lens"] and math.dist(moved, (0.8, 0, -2)) < 0.7


def test_the_stated_error_holds_the_true_place_about_nine_times_in_ten_and_sure_ones_are_closer():
    rng, inside, sure, other, n = random.Random(11), 0, [], [], 40
    for _ in range(n):
        true = cam((rng.uniform(-4, 4), rng.uniform(0.8, 3), rng.uniform(3, 8)), (rng.uniform(-1, 1), 1, rng.uniform(-2, 0)), rng.choice([24, 28, 35, 50]))
        rows = seen_by([true], noise=0.01, rng=rng)
        if sum(r["seen"][0] is not None for r in rows) < 5:
            n -= 1
            continue
        got = camera_solve.solve(rows, [cam([v + rng.gauss(0, 1) if i != 1 else 1.6 for i, v in enumerate(true["position"])], (0, 1.2, 0), 35)], WIDE)
        far = math.dist(got["cameras"][0]["position"], true["position"])
        inside += far <= got["within"][0]
        (sure if got["sure"] == "sure" else other).append(far)
    assert inside >= 0.8 * n
    assert sure and other and sorted(sure)[len(sure) // 2] < sorted(other)[len(other) // 2]


def test_one_wrong_point_is_named_and_does_not_carry_the_camera_off():
    true = cam((2, 1.7, 6), (0, 1, -1), 28)
    rows = seen_by([true])
    rows[2]["seen"] = [(rows[2]["seen"][0][0] + 0.25, rows[2]["seen"][0][1])]
    got = camera_solve.solve(rows, [cam((1, 1.6, 7), (0, 1.2, 0))], WIDE)
    assert got["odd"] == [2] and got["sure"] != "sure" and math.dist(got["cameras"][0]["position"], true["position"]) < 0.8


def test_too_few_points_leave_the_guess_and_say_so():
    guess = cam((0, 1.6, 6), (0, 1, 0), 40)
    got = camera_solve.solve(seen_by([guess], SET[:3]), [guess], WIDE)
    assert got["measured"] is False and got["sure"] == "guess" and got["within"] == [None] and got["cameras"] == [guess]
    travels = seen_by([guess, guess])
    for r in travels[2:]:
        r["seen"][1] = None  # the last still shows two of them
    assert camera_solve.solve(travels, [guess, guess], WIDE, "travels")["measured"] is False
    assert camera_solve.solve(travels, [guess, guess], WIDE, "still")["measured"] is True  # the first still is enough for one that stands


def test_an_end_that_no_point_was_seen_in_is_a_guess():
    first, last = cam((0, 1.6, 6), (-1, 1, 0)), cam((0, 1.6, 6), (1.2, 1, 0))
    rows = seen_by([first, last])
    sure = lambda keep: camera_solve.solve([{**r, "seen": [r["seen"][0], r["seen"][1] if i < keep else None]} for i, r in enumerate(rows)], [first, last], WIDE, "turns")["sure"]  # noqa: E731
    assert sure(99) == "sure" and sure(3) != "sure" and sure(0) == "guess"
