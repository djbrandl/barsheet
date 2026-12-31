"""core/match_solve.py: a shot's camera and its people as blocks, from where its pictures show them. What is seen is worked out here by itself, from boxes that stand or lie square to the world."""
from __future__ import annotations

import math
import random
import time

import pytest
from test_film_desk import fp  # noqa: F401  (puts scripts on the path)
from film_production.core import camera_solve, match_solve

WIDE = 16 / 9


def cam(position, target, lens=35.0, roll=0.0):
    return {"position": list(position), "target": list(target), "lens": lens, "roll": roll}


def seen(camera, x, z, h=1.8, up=0.0, lies=False, posture=None, off=lambda: 0.0, **more):
    """What a reader measures of somebody who stands at x, z and faces +z, or lies there with the head to +x."""
    side, neck = 0.13 * h, 0.87 * h
    if lies:
        head, hips = [(x + a, b, z + c) for a in (neck, h) for b in (0.02, 0.02 + side) for c in (-side / 2, side / 2)], (x + neck * 0.42, 0.08 * h, z)
    else:
        head, hips = [(x + a, up + b, z - 0.01 * h + c) for a in (-side / 2, side / 2) for b in (neck, h) for c in (-side / 2, side / 2)], (x, up + neck * 0.42, z)
    at = [camera_solve.project(camera, WIDE, p) for p in head]
    (us, vs), spot = zip(*at), lambda p: [v + off() for v in camera_solve.project(camera, WIDE, p)]
    return {"head": [(min(us) + max(us)) / 2 + off(), (min(vs) + max(vs)) / 2 + off(), (max(vs) - min(vs)) * (1 + off())], "sure": True, "hips": spot(hips), "feet": spot((x, up, z)),
            "posture": posture or ("lying on back" if lies else "standing"), "lean": 85 if lies else 0, "lean_to": "right" if lies else "none", "faces": "towards the camera", **more}


def horizon(camera):
    d = [b - a for a, b in zip(camera["position"], camera["target"])]
    return 0.5 + 0.5 * WIDE * d[1] / math.hypot(d[0], d[2]) * camera["lens"] / 18


def test_two_people_and_the_camera_come_back_from_one_picture():
    true = cam((0.4, 1.1, 4), (0, 1.0, 0), 40)
    figures = [{"h": 1.9, "seen": [seen(true, -0.6, 0, 1.9)], "at": [[-0.6, 0]]}, {"h": 1.7, "seen": [seen(true, 0.7, -1.5, 1.7)], "at": [[0.7, -1.5]]}]
    got = match_solve.match(figures, [cam((0, 1.6, 6), (0, 1.2, 0))], WIDE, "still", [horizon(true)])
    a, b = (x[0] for x in got["people"])
    assert got["miss"] < 0.01 and abs(got["cameras"][0]["position"][1] - 1.1) < 0.12
    assert abs(math.dist(a["position"], b["position"]) - math.hypot(1.3, 1.5)) < 0.35 and abs(a["position"][1]) < 0.02 and min(a["low"], b["low"]) > 0.93


def test_somebody_who_lies_lies_and_somebody_who_leaps_is_off_the_ground():
    true = cam((0.5, 0.6, 4), (0.5, 0.6, 0), 30)
    got = match_solve.match([{"h": 1.8, "seen": [seen(true, 0, 0, lies=True)], "at": [[0, 0]]}, {"h": 1.8, "seen": [seen(true, -0.5, -1, up=0.9, posture="hanging in the air")], "at": [[-0.5, -1]]}],
                            [cam((0.5, 1, 5), (0.5, 0.8, 0), 30)], WIDE, "still", [horizon(true)])
    lies, hangs = (x[0] for x in got["people"])
    assert got["miss"] < 0.03 and any(70 < abs(lies["rotation"][i]) < 110 for i in (0, 2)), lies
    assert 0.5 < hangs["position"][1] < 1.3 and lies["position"][1] < 0.35


def test_a_camera_that_stands_still_is_one_and_one_that_travels_leaves_people_where_they_stand():
    walk = [cam((0, 1.4, 5 - k), (0, 1.2, 0)) for k in (0, 1, 2)]
    here = lambda cams: [{"h": 1.8, "seen": [seen(c, x, z) for c in cams], "at": [[x, z]] * 3} for x, z in ((-0.5, 0), (0.6, -1))]  # noqa: E731
    got = match_solve.match(here(walk), [cam((0, 1.6, 5), (0, 1.2, 0))] * 3, WIDE, "travels", [horizon(c) for c in walk])
    went = got["cameras"][0]["position"][2] - got["cameras"][2]["position"][2]
    assert 1.4 < went < 2.5 and all(math.dist(p[0]["position"], p[2]["position"]) < 0.4 for p in got["people"]) and got["miss"] < 0.02
    got = match_solve.match(here(walk[:1] * 3), [cam((0, 1.6, 5), (0, 1.2, 0))] * 3, WIDE, "still")
    assert got["cameras"][0] == got["cameras"][1] == got["cameras"][2]


def test_points_of_the_set_say_which_way_it_looks():
    true = cam((3, 1.5, 3), (0, 1, 0))
    corners = [(-4, 0, -5), (4, 0, -5), (-4, 3, -5), (0, 0.75, -0.5), (1, 0, -0.5), (-2, 0, -3)]
    points = [{"world": list(p), "seen": [uv if uv and 0 <= uv[0] <= 1 and 0 <= uv[1] <= 1 else None]} for p in corners for uv in [camera_solve.project(true, WIDE, p)]]
    figures = [{"h": 1.8, "seen": [seen(true, 0, 0)], "at": [None]}]
    got = match_solve.match(figures, [cam((1.5, 1.6, 4.5), (0, 1.2, 0))], WIDE, "still", [horizon(true)], points)
    assert math.dist(got["cameras"][0]["position"], true["position"]) < 0.5 and math.dist(got["people"][0][0]["position"], (0, 0, 0)) < 0.4


def test_a_rough_reading_still_frames_as_it_was_read_and_what_is_not_read_is_not_there():
    rng, true = random.Random(5), [cam((0, 1.2, 4 - k * 0.3), (0, 1.1, 0)) for k in range(4)]
    a = [seen(c, -0.5 + 0.1 * k, 0, off=lambda: rng.gauss(0, 0.015)) for k, c in enumerate(true)]
    b = [None, *(seen(c, 0.8, -1, off=lambda: rng.gauss(0, 0.015)) for c in true[1:3]), None]
    got = match_solve.match([{"h": 1.8, "seen": a, "at": [[-0.5, 0]] * 4}, {"h": 1.8, "seen": b, "at": [None] * 4}], [true[0]] * 4, WIDE, "travels")
    assert got["miss"] < 0.04 and [p is None for p in got["people"][1]] == [True, False, False, True]


@pytest.mark.parametrize("face, lean, to", [(0, 0, 0), (40, 25, 90), (-120, 85, -60), (170, 175, 10), (90, 90, 90)])
def test_a_turn_is_written_as_the_canvas_has_it(face, lean, to):
    m = match_solve._turned(*map(math.radians, (face, lean, to)))
    x, y, z = map(math.radians, match_solve.rotation(m))
    (a, b), (c, d), (e, f) = ((math.cos(v), math.sin(v)) for v in (x, y, z))
    again = match_solve._matmul(match_solve._matmul(((1, 0, 0), (0, a, -b), (0, b, a)), ((c, 0, d), (0, 1, 0), (-d, 0, c))), ((e, -f, 0), (f, e, 0), (0, 0, 1)))
    assert all(abs(p - q) < 1e-3 for r, s in zip(m, again) for p, q in zip(r, s))
    up = [r[1] for r in m]  # the way its head points: `lean` from upright, towards `to`
    assert up == pytest.approx([math.sin(math.radians(lean)) * math.sin(math.radians(to)), math.cos(math.radians(lean)), math.sin(math.radians(lean)) * math.cos(math.radians(to))], abs=1e-6)


def test_a_crowd_in_six_pictures_is_worked_out_in_seconds():
    """The desk works it out while the page or a conversation waits."""
    rng = random.Random(5)
    true = [cam((0.3 * j, 1.4, 7 - 0.5 * j), (0, 1.1, 0), 30) for j in range(6)]
    figures = [{"h": 1.7, "seen": [seen(c, (p - 2.5) * 0.9 + 0.1 * j, -0.6 * (p % 3), 1.7, off=lambda: rng.gauss(0, 0.012)) for j, c in enumerate(true)], "at": [[(p - 2.5) * 0.9, -0.6 * (p % 3)]] * 6} for p in range(5)]
    since = time.process_time()
    got = match_solve.match(figures, [cam((0, 1.6, 8), (0, 1.2, 0))] * 6, WIDE, "travels", [horizon(c) for c in true])
    assert got["miss"] < 0.03 and time.process_time() - since < match_solve.LONGEST


def test_a_shot_that_takes_too_long_stays_as_far_as_it_came(monkeypatch):
    monkeypatch.setattr(match_solve, "LONGEST", 0.0)
    true = cam((0.4, 1.1, 4), (0, 1.0, 0), 40)
    got = match_solve.match([{"h": 1.8, "seen": [seen(true, 0, 0)], "at": [[0, 0]]}], [true], WIDE, "still")
    assert len(got["cameras"]) == 1 and got["people"][0][0]["low"] > 0.3 and got["miss"] is not None
