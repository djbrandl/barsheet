"""A shot's camera and its people as blocks, from where its pictures show them. Pure, standard library only.

core/camera_solve.py works a camera out from points of a set that is known. Here the set is known badly or hardly at all, as in a sketch, and what is
read off each picture is where every person is in it: the head with its height, the hips, the feet, how they hold themselves. The height of a head says how
far off somebody is, their feet and the horizon how high the camera is. Both are worked out at once, for all the pictures of a shot together, with the
points of the set beside them where there are any, and held loosely to where the reader says that they stand in the place.

A camera is as in camera_solve. A block is the page's person (scripts/blockout/app/blockman.js): one rigid body with a head on it. It stands, it is lower
than it stands (low), or the whole of it leans or lies; it has no limbs. Angles of people (faces, to) are as the camera sees them: 0 towards it, 90 to
the right of the picture."""
from __future__ import annotations

import math
import time
from operator import mul
from typing import Callable

from film_production.core.camera_solve import NEAR, READING, _axes, _see, _turns

HEAD, WIDE, DEEP, BACK = 0.13, 0.26, 0.16, -0.01  # of a person's height: the side of the head, the body, how far the head sits back (blockman.js BODIES)
LOWEST = 0.3  # against their height (reply.js "low")
MARK, SIZE = 1.3 * READING, 0.09  # how far off a head is read: its place, of the picture's height, and its size, of itself
ROUGHER = {"hips": 3, "feet": 2, "beyond": 6}  # as many times as far off: what a robe hides, what stands on uneven ground, what lies outside the picture and is worked out
FIRST, LONGEST = 14, 12.0  # the steps from each height before the best goes on alone; the seconds after which a shot stays as it is by then. Eight shots are read at once, and a conversation waits 130 s for them (fp_mcp.py SCENE_S)
WRONG = 3.0  # from so many times that on a mark counts less and less
FACES = {"towards the camera": 0, "away": 180, "left": -90, "right": 90, "towards the camera and left": -45, "towards the camera and right": 45, "away and left": -135, "away and right": 135}
LEANS = {"none": 0, "towards the camera": 0, "away from the camera": 180, "left": -90, "right": 90}
# how high, its spread, and the spread of the lean in degrees; a lean that is None is the one that was read
POSTURES = {"standing": (1, None, 0.03, 6), "running": (0.95, None, 0.04, 8), "lunging": (0.85, None, 0.08, 10), "crouching": (0.62, None, 0.1, 10), "kneeling": (0.68, None, 0.08, 10),
            "sitting": (0.55, None, 0.06, 10), "on hands and knees": (0.7, 65, 0.08, 12), "lying on back": (1, 84, 0.05, 8), "lying on front": (1, 84, 0.05, 8), "lying on side": (1, 84, 0.05, 8),
            "leaping": (0.85, None, 0.1, 15), "hanging in the air": (1, None, 0.06, 15)}
AIR = ("leaping", "hanging in the air")
MOVES = {"still": "", "turns": "a", "zooms": "f", "travels": "pa", "all": "paf"}


def _matmul(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def _turned(face: float, lean: float, to: float):
    """The turn of somebody who faces `face` and leans by `lean` towards `to` (radians, 0 is +z, a quarter +x)."""
    (c, s), t, u = (math.cos(to), math.sin(to)), math.sin(lean), 1 - math.cos(lean)
    tilt = ((1 - u * s * s, t * s, -u * c * s), (-t * s, 1 - u, -t * c), (-u * c * s, t * c, 1 - u * c * c))
    a, b = math.cos(face), math.sin(face)
    return _matmul(tilt, ((a, 0, b), (0, 1, 0), (-b, 0, a)))


def _by(m, x, y, z):
    return (m[0][0] * x + m[0][1] * y + m[0][2] * z, m[1][0] * x + m[1][1] * y + m[1][2] * z, m[2][0] * x + m[2][1] * y + m[2][2] * z)


def rotation(m) -> list[float]:
    """The degrees round x, y and z that make this turn, as three.js has them."""
    y = math.asin(max(-1.0, min(1.0, m[0][2])))
    x, z = (math.atan2(-m[1][2], m[2][2]), math.atan2(-m[0][1], m[0][0])) if abs(m[0][2]) < 0.99999 else (math.atan2(m[2][1], m[1][1]), 0.0)
    return [round(math.degrees(v), 2) for v in (x, y, z)]


def _block(h: float, low: float, m):
    """(the corners of its head, its hips, how far its lowest corner is under the middle of its underside), from that middle."""
    neck, w, d, s = max(low - HEAD, 0.02) * h, WIDE / 2 * h, DEEP / 2 * h, HEAD / 2 * h
    head = [_by(m, a * s, y, BACK * h + b * s) for a in (-1, 1) for y in (neck, neck + 2 * s) for b in (-1, 1)]
    under = min(min(p[1] for p in head), min(_by(m, a * w, y, b * d)[1] for a in (-1, 1) for y in (0, neck) for b in (-1, 1)))
    return head, _by(m, 0, neck * 0.42, 0), under


def _outline(camera, aspect: float, points) -> tuple[float, float, float, float]:
    """(across, down, height, the nearest depth) of some points as a camera (place, axes, tan) sees them."""
    seen = [_see(*camera, aspect, p) for p in points]
    us, vs = [s[0] for s in seen], [s[1] for s in seen]
    return (min(us) + max(us)) / 2, (min(vs) + max(vs)) / 2, max(vs) - min(vs), min(s[2] for s in seen)


def _held(miss: list[float]) -> list[float]:
    """Huber's way with one wrong mark."""
    far = math.sqrt(sum(v * v for v in miss))
    w = 1.0 if far <= WRONG else math.sqrt(WRONG * (2 * far - WRONG)) / far
    return [v * w for v in miss]


def _posture(seen: dict) -> tuple[float, float, float, float, float, float, bool]:
    """(low, lean, to, face, the spread of low, of lean, whether they are off the ground) that a reader's words stand for."""
    name = seen.get("posture") if seen.get("posture") in POSTURES else "standing"
    low, lean, loose, sway = POSTURES[name]
    lean = min(max(seen.get("lean") or 0.0, 0.0), 175.0) if lean is None else lean
    to, face = LEANS.get(seen.get("lean_to"), 0), FACES.get(seen.get("faces"), 0)
    if lean > 45 and seen.get("hips"):  # who lies across the picture lies the way their head is from their hips
        across, down = seen["head"][0] - seen["hips"][0], seen["head"][1] - seen["hips"][1]
        if abs(across) > abs(down) * 0.3:
            to = 90 if across > 0 else -90
    if name == "lying on back":
        face = to + 180
    elif name == "lying on front":
        face = to
    feet = seen.get("feet")
    if not feet or not 0 <= feet[1] <= 1.02:
        loose = max(loose, 0.12)  # how high they stand is not in the picture
    return low, math.radians(lean), math.radians(to), math.radians(face), loose, math.radians(sway), name in AIR


class _Fit:
    """Unknowns in one list, and terms that each depend on a few of them, so that a step costs what the terms cost."""

    def __init__(self):
        self.first, self.least, self.most, self.terms = [], [], [], []

    def add(self, value: float, least: float = -1e9, most: float = 1e9) -> int:
        self.first.append(min(max(value, least), most))
        self.least.append(least)
        self.most.append(most)
        return len(self.first) - 1

    def near(self, i: int, value: float, spread: float) -> None:
        self.terms.append(((i,), lambda x: [(x[0] - value) / spread]))

    def alike(self, i: int, j: int, spread: float, by: float = 0.0) -> None:
        self.terms.append(((i, j), lambda x: [(x[1] - x[0] - by) / spread]))

    def cost(self, x) -> float:
        return sum(v * v for at, f in self.terms for v in f([x[i] for i in at]))

    def settle(self, x, rounds: int = 60, until: float = math.inf) -> tuple[list[float], float]:
        """Step by step to where the terms cost least. until: the second of time.monotonic() at which it stops where it is."""
        n, cost, damp = len(x), self.cost(x), 1e-2
        for _ in range(rounds):
            if time.monotonic() > until:
                break
            # the last unknown comes first: a person is tied to the next picture's and to the camera, so with the cameras at the end the rows stay short
            a, g = [[0.0] * (i + 1) for i in range(n)], [0.0] * n
            for at, f in self.terms:
                mine = [x[i] for i in at]
                r, cols = f(mine), []
                for k, v in enumerate(mine):
                    mine[k] = v + 1e-5
                    cols.append([(q - p) * 1e5 for p, q in zip(r, f(mine))])
                    mine[k] = v
                for p, i in enumerate(at):
                    g[n - 1 - i] -= sum(map(mul, cols[p], r))
                    for q in range(p + 1):
                        u, v = n - 1 - i, n - 1 - at[q]
                        a[max(u, v)][min(u, v)] += sum(map(mul, cols[p], cols[q]))
            starts = [next((k for k, v in enumerate(row) if v), i) for i, row in enumerate(a)]
            for _ in range(9):
                step = _cholesky(a, g, damp, starts)
                if step is not None:
                    y = [min(max(v + s, lo), hi) for v, s, lo, hi in zip(x, reversed(step), self.least, self.most)]
                    less = self.cost(y)
                    if less < cost:
                        break
                damp *= 6
            else:
                return x, cost
            done, x, cost, damp = cost - less < 1e-5 * cost + 1e-9, y, less, max(damp / 8, 1e-8)
            if done:
                break
        return x, cost


def _cholesky(a, g, damp: float, starts: list[int]) -> list[float] | None:
    """x of (a + damp of its diagonal) x = g, of the lower half of a, whose rows are nought before their starts."""
    n, low, y = len(g), [], []
    for i, s in enumerate(starts):
        mine, row = a[i], []  # row: from column s on
        for j in range(s, i):
            other, t = low[j], starts[j]
            row.append((mine[j] - (sum(map(mul, row, other[s - t:-1])) if t <= s else sum(map(mul, row[t - s:], other)))) / other[-1])
        left = mine[i] * (1 + damp) + 1e-9 - sum(map(mul, row, row))
        if left <= 0:
            return None
        y.append((g[i] - sum(map(mul, row, y[s:]))) / math.sqrt(left))
        row.append(math.sqrt(left))
        low.append(row)
    for i in range(n - 1, -1, -1):
        row, s = low[i], starts[i]
        y[i] = v = y[i] / row[-1]
        for k in range(s, i):
            y[k] -= row[k - s] * v
    return y


def match(figures: list[dict], guesses: list[dict], aspect: float, does: str = "still", horizons: list[float | None] = (), points: list[dict] = ()) -> dict:
    """The camera and the blocks of one shot in each of its pictures: {cameras: [one a picture], people: [for each figure, one a picture: {position, rotation, low} or None],
    miss: how far off the heads are, of the picture's height: the most of any but one in ten}.
    figures: [{h: metres, seen: [one a picture: {head: (across, down, height), sure, hips, feet, posture, lean, lean_to, faces} or None], at: [(x, z) where the reader has them, or None]}].
    guesses: the reader's camera in each picture. does: camera_solve.MODES. horizons: down from the top, or None. points: as camera_solve has them, one place seen for each picture."""
    until, best = time.monotonic() + LONGEST, None
    for high in dict.fromkeys((max(0.1, round(guesses[0]["position"][1], 2)), 0.5, 1.5)):  # it may end where it began: from a camera on the ground, and from one at eye height
        fit, told = _asked(figures, guesses, aspect, does, list(horizons) or [None] * len(guesses), points, high)
        x, cost = fit.settle(fit.first, FIRST, until)
        if best is None or cost < best[0] * 0.98:
            best = cost, x, fit, told
    _, x, fit, told = best
    return told(fit.settle(x, until=until)[0])


def _asked(figures, guesses, aspect, does, horizons, points, high) -> tuple[_Fit, Callable[[list[float]], dict]]:
    """The unknowns and the terms of a shot from a camera `high`, and what match() tells of them once they are settled."""
    n, fit, differ = len(guesses), _Fit(), MOVES.get(does, "")
    # the camera is put where the people are as far off as their heads say, and stand about where the reader has them
    aims = [_turns(g["position"], g["target"]) for g in guesses]
    rolls = [math.radians(g.get("roll") or 0) for g in guesses]
    tans = [18 / g["lens"] for g in guesses]
    pitched = [math.atan((v - 0.5) * 2 * tans[j] / aspect) if v is not None else aims[j][1] for j, v in enumerate(horizons)]

    def off(j: int, f: dict) -> tuple[float, float]:
        """How far to the right and ahead of the camera somebody is."""
        u, v, size = f["seen"][j]["head"]
        ax, deep = _axes(aims[j][0], pitched[j], 0), aspect * 0.5 * HEAD * f["h"] / (max(size, 0.004) * tans[j])
        ray = [a + b * (2 * u - 1) * tans[j] + c * (1 - 2 * v) * tans[j] / aspect for a, b, c in zip(*ax)]
        return ray[0] * deep, ray[2] * deep

    places = []
    for j, g in enumerate(guesses):
        here = [(f["at"][j], off(j, f)) for f in figures if f["seen"][j] and f["at"][j]]
        places.append([sum(a[k] - o[k] for a, o in here) / len(here) for k in (0, 1)] if here else [g["position"][0], g["position"][2]])
    if "p" not in differ:
        places = [[sum(p[k] for p in places) / n for k in (0, 1)]] * n
    cams = []
    for j, g in enumerate(guesses):
        def own(part, value, *limits, j=j):
            return fit.add(value, *limits) if not j or part in differ else None
        row = {"p": [own("p", places[j][0]), own("p", high, 0.05, 200.0), own("p", places[j][1])], "a": [own("a", aims[j][0]), own("a", pitched[j], -1.55, 1.55)],
               "f": [own("f", math.log(g["lens"]), 2.1, 6.0)], "r": [own("r", rolls[0], -1.6, 1.6)]}
        cams.append({k: [cams[0][k][i] if v is None else v for i, v in enumerate(vs)] for k, vs in row.items()})
    far = max(1.0, sum(math.hypot(*off(j, f)) for f in figures for j in range(n) if f["seen"][j]) / max(1, sum(s is not None for f in figures for s in f["seen"])))
    for j, (c, g) in enumerate(zip(cams, guesses)):
        if j and "p" in differ:
            for k in range(3):
                fit.alike(cams[j - 1]["p"][k], c["p"][k], 0.6 * far)
        if not j or "p" in differ:
            fit.near(c["p"][1], g["position"][1], max(0.5, 0.35 * far))
            for k, v in ((0, places[j][0]), (2, places[j][1])):
                fit.near(c["p"][k], v, far)
        if not j or "a" in differ:
            fit.near(c["a"][0], aims[j][0], 0.45)
            fit.near(c["a"][1], pitched[j], 0.15 if horizons[j] is None else 0.45)
        if not j or "f" in differ:
            fit.near(c["f"][0], math.log(g["lens"]), 0.2)
    fit.near(cams[0]["r"][0], rolls[0], 0.035)
    slots = [[*c["p"], *c["a"], c["f"][0], c["r"][0]] for c in cams]

    def eye(x):
        return x[:3], _axes(x[3], x[4], x[6]), 18 / math.exp(x[5])

    for j, v in enumerate(horizons):
        if v is not None:
            fit.terms.append((tuple(slots[j][4:6]), lambda x, v=v: _held([(0.5 + 0.5 * aspect * math.tan(x[0]) * math.exp(x[1]) / 18 - v) / 0.04])))
    for p in points:
        for j, spot in enumerate(p["seen"]):
            if spot is not None:
                def of(x, p=p, spot=spot):
                    u, v, deep = _see(*eye(x), aspect, p["world"])
                    back = max(0.0, NEAR - deep) * 5
                    return _held([(u - spot[0] + math.copysign(back, u - 0.5)) / READING, (v - spot[1]) / aspect / READING])
                fit.terms.append((tuple(slots[j]), of))

    poses, heads = [], []
    for f in figures:
        row, before = [], None
        for j, seen in enumerate(f["seen"]):
            if seen is None:
                row.append(None)
                continue
            low, lean, to, face, loose, sway, air = _posture(seen)
            dx, dz = off(j, f)
            at = [fit.add(places[j][0] + dx), fit.add(places[j][1] + dz), fit.add(low, LOWEST, 1.0), fit.add(lean, -0.1, 3.05), fit.add(to), fit.add(0.5 if air else 0.0, 0.0, 60.0 if air else 0.0)]
            fit.near(at[2], low, 2 * loose)
            fit.near(at[3], lean, 2 * sway)
            fit.near(at[4], to, 1.0 if lean < 0.8 else 0.25)
            if air:
                fit.near(at[5], 0.5, 5.0)
            if f["at"][j]:
                for k in (0, 1):
                    fit.near(at[k], f["at"][j][k], max(1.0, 0.4 * far))
            if before:
                was, low0, lean0 = before
                for k in (0, 1):
                    fit.alike(was[k], at[k], 0.8 if "p" in differ else 3.0)  # where both could have moved, it is rather the camera
                if abs(low0 - low) < 0.05:
                    fit.alike(was[2], at[2], 0.12)
                    fit.alike(was[3], at[3], 0.2, lean - lean0)
            before = (at, low, lean)
            marks = [(k, seen[k], (MARK * (ROUGHER[k] if 0 <= seen[k][1] <= 1.02 and -0.02 <= seen[k][0] <= 1.02 else 2 * ROUGHER["beyond"]))) for k in ("hips", "feet")
                     if seen.get(k) and -0.5 < seen[k][1] < 1.6 and -0.5 < seen[k][0] < 1.5]
            wide = 1.0 if seen.get("sure", True) else 3.0

            def of(x, h=f["h"], face=face, seen=seen, marks=marks, wide=wide):
                camera, (px, pz, low, lean, to, up) = eye(x), x[7:]
                head, hips, under = _block(h, low, _turned(face - x[3], lean, to - x[3]))
                move = lambda p: (p[0] + px, p[1] + up - under, p[2] + pz)  # noqa: E731
                u, v, size, deep = _outline(camera, aspect, [move(p) for p in head])
                back = max(0.0, 0.1 - deep) * 5
                out = _held([(u - seen["head"][0]) * aspect / MARK / wide, (v - seen["head"][1]) / MARK / wide, math.log(max(size, 1e-6) / seen["head"][2]) / SIZE / wide + back / MARK])
                for k, spot, spread in marks:
                    u, v, _ = _see(*camera, aspect, move(hips if k == "hips" else (0, 0, 0)))
                    out += _held([(u - spot[0]) * aspect / spread, (v - spot[1]) / spread])
                return out

            fit.terms.append(((*slots[j], *at), of))
            heads.append((j, at, seen, f["h"], face))
            row.append((at, face))
        poses.append(row)

    def told(x):
        cameras, people, miss = [], [], []
        for s in slots:
            place, (yaw, pitch, lens, roll) = [x[i] for i in s[:3]], [x[i] for i in s[3:]]
            ahead = _axes(yaw, pitch, 0)[0]
            cameras.append({"position": [round(v, 3) for v in place], "target": [round(a + b * max(1.0, far), 3) for a, b in zip(place, ahead)], "lens": round(math.exp(lens), 1), "roll": round(math.degrees(roll), 2)})
        for f, row in zip(figures, poses):
            out = []
            for j, it in enumerate(row):
                if it is None:
                    out.append(None)
                    continue
                at, face = it
                px, pz, low, lean, to, up = (x[i] for i in at)
                yaw = x[slots[j][3]]
                m = _turned(face - yaw, lean, to - yaw)
                head, _, under = _block(f["h"], low, m)
                out.append({"position": [round(px, 3), round(up - under, 3), round(pz, 3)], "rotation": rotation(m), "low": round(low, 3)})
                u, v, _, _ = _outline(eye([x[i] for i in slots[j]]), aspect, [(p[0] + px, p[1] + up - under, p[2] + pz) for p in head])
                if f["seen"][j].get("sure", True):
                    miss.append(math.hypot((u - f["seen"][j]["head"][0]) * aspect, v - f["seen"][j]["head"][1]))
            people.append(out)
        miss.sort()
        return {"cameras": cameras, "people": people, "miss": round(miss[int(0.9 * (len(miss) - 1))], 4) if miss else None}

    return fit, told
