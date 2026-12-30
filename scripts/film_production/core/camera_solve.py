"""Where a camera stood, from points of a picture whose place in the set is known, and how sure that is. Pure, standard library only.

A camera is {position, target, lens, roll} as the 3D canvas has it (scripts/blockout): metres, y up, the lens in mm on a frame 36 mm wide, roll in
degrees. A point is {world: [x, y, z], seen: [(u, v) or None, one for each still]}, u from the left and v from the top of the picture, 0 to 1.

Reading a point off a picture is wrong by about READING of its width, and the place it was given in the set is an estimate too. So the answer is
not the camera that fits best but the likeliest one, held loosely to what the reader took it for (GUESS), and it comes with `within`: how far off
its place may well be, in metres, worked out from how much the picture would change if it stood elsewhere. A small error in the picture (`off`) says little by itself:
seen from far with a long lens, or on points that lie in one plane, many cameras fit alike.

The way of getting a camera from landmarks of a gridded still is that of cpppppp7/video2threejs (MIT); nothing of its code is here."""
from __future__ import annotations

import math

READING = 0.012  # of the picture's width: how far off one point is read, with what the set's own estimate adds
OUTLIER = 3.0  # in READING: from here on a point counts less and less, so that one wrong point does not carry the camera off
MOST_OFF = 6.0  # in READING: such a point does not fit: it is named, and left out
FEWEST = 4  # points a still needs before anything is measured from it
GUESS = {"place": 0.5, "height": 0.35, "turn": 0.45, "lens": 0.35, "roll": 0.035}  # how loosely the reader's own guess holds: of the distance, radians, of the lens
MODES = {"still": "", "turns": "a", "zooms": "f", "travels": "pa", "all": "paf"}  # what differs between the first still and the last: place, aim, lens
WITHIN = 1.7  # sizes the stated error so that about nine in ten answers lie inside it (tests/test_camera_solve.py)
SURE, ROUGH = 0.15, 0.35  # `within` against the distance to what is seen
NEAR = 0.05


def _axes(yaw: float, pitch: float, roll: float):
    f = (math.sin(yaw) * math.cos(pitch), math.sin(pitch), -math.cos(yaw) * math.cos(pitch))
    r, u = (math.cos(yaw), 0.0, math.sin(yaw)), (-math.sin(yaw) * math.sin(pitch), math.cos(pitch), math.cos(yaw) * math.sin(pitch))
    c, s = math.cos(roll), math.sin(roll)
    return f, tuple(a * c + b * s for a, b in zip(r, u)), tuple(b * c - a * s for a, b in zip(r, u))


def _see(at, axes, tan: float, aspect: float, p):
    """(u, v, depth) of a point; tan: of half the picture's width."""
    d = [a - b for a, b in zip(p, at)]
    f, r, u = (sum(a * b for a, b in zip(d, x)) for x in axes)
    deep = max(f, NEAR)
    return 0.5 + 0.5 * r / (deep * tan), 0.5 - 0.5 * u * aspect / (deep * tan), f


def _turns(position, target) -> tuple[float, float]:
    d = [b - a for a, b in zip(position, target)]
    return math.atan2(d[0], -d[2]), math.atan2(d[1], math.hypot(d[0], d[2]) or 1e-9)


def project(camera: dict, aspect: float, world) -> tuple[float, float] | None:
    """Where a camera sees a point, or None behind it."""
    u, v, deep = _see(camera["position"], _axes(*_turns(camera["position"], camera["target"]), math.radians(camera.get("roll") or 0)), 18 / camera["lens"], aspect, world)
    return (u, v) if deep > NEAR else None


def _solve(a: list[list[float]], b: list[list[float]]) -> list[list[float]] | None:
    """x of a x = b, by columns; None: a cannot be turned round."""
    n, m = len(a), [row[:] + more[:] for row, more in zip(a, b)]
    for i in range(n):
        k = max(range(i, n), key=lambda j: abs(m[j][i]))
        if abs(m[k][i]) < 1e-14:
            return None
        m[i], m[k] = m[k], m[i]
        for j in range(n):
            if j != i and m[j][i]:
                w = m[j][i] / m[i][i]
                m[j] = [x - w * y for x, y in zip(m[j], m[i])]
    return [[x / m[i][i] for x in m[i][n:]] for i in range(n)]


class _Fit:
    """The unknowns in one list: a place, an aim and a lens for each still or one for both, and one roll. Its residuals are in READING."""

    def __init__(self, points, guesses, aspect, differ):
        self.points, self.aspect, self.n = points, aspect, len(guesses)
        self.names, self.first, self.loose = [], [], []
        for part, size in (("p", 3), ("a", 2), ("f", 1)):
            for k in range(self.n if part in differ else 1):
                self.names.append((part, k, len(self.first)))
                g = guesses[k]
                far = math.dist(g["position"], g["target"]) or 1.0
                values = g["position"] if part == "p" else _turns(g["position"], g["target"]) if part == "a" else (math.log(g["lens"]),)
                self.first += list(values)
                self.loose += [GUESS["place"] * far, max(GUESS["height"] * far, 0.4), GUESS["place"] * far] if part == "p" else [GUESS["turn"]] * 2 if part == "a" else [GUESS["lens"]]
        self.first.append(math.radians(guesses[0].get("roll") or 0))
        self.loose.append(GUESS["roll"])

    def camera(self, x, k: int):
        """(place, yaw, pitch, lens, roll) of a still."""
        at = {part: x[i:i + {"p": 3, "a": 2, "f": 1}[part]] for part, one, i in self.names if one in (0, k)}
        return at["p"], *at["a"], math.exp(max(-3.0, min(8.0, at["f"][0]))), x[-1]

    def seen(self, x) -> list[tuple[int, int, float, float]]:
        out = []
        for k in range(self.n):
            place, yaw, pitch, lens, roll = self.camera(x, k)
            axes, tan = _axes(yaw, pitch, roll), 18 / lens
            for i, p in enumerate(self.points):
                if p["seen"][k] is not None:
                    u, v, deep = _see(place, axes, tan, self.aspect, p["world"])
                    back = max(0.0, NEAR - deep) * 5  # behind the camera: the further, the worse
                    out.append((i, k, u - p["seen"][k][0] + math.copysign(back, u - 0.5), (v - p["seen"][k][1]) / self.aspect))
        return out

    def residuals(self, x) -> list[float]:
        out = []
        for _, _, du, dv in self.seen(x):
            far = math.hypot(du, dv) / READING
            w = 1.0 if far <= OUTLIER else math.sqrt(OUTLIER * (2 * far - OUTLIER)) / far  # Huber's
            out += [du / READING * w, dv / READING * w]
        turn = lambda d: (d + math.pi) % (2 * math.pi) - math.pi  # noqa: E731
        aims = {i + j for part, _, i in self.names if part == "a" for j in (0, 1)}
        return out + [(turn(a - b) if i in aims else a - b) / s for i, (a, b, s) in enumerate(zip(x, self.first, self.loose))]

    def slope(self, x, r):
        cols = []
        for i in range(len(x)):
            step = 1e-5 * max(1.0, abs(x[i]))
            y = x[:]
            y[i] += step
            cols.append([(b - a) / step for a, b in zip(r, self.residuals(y))])
        return cols

    def settle(self, x) -> tuple[list[float], float]:
        """Levenberg and Marquardt's way down from x: (the unknowns, the cost)."""
        r = self.residuals(x)
        cost, damp = sum(v * v for v in r), 1e-2
        for _ in range(60):
            cols = self.slope(x, r)
            a = [[sum(p * q for p, q in zip(c, d)) for d in cols] for c in cols]
            g = [[-sum(p * q for p, q in zip(c, r))] for c in cols]
            for _ in range(8):
                step = _solve([[v * (1 + damp) if i == j else v for j, v in enumerate(row)] for i, row in enumerate(a)], g)
                if step is None:
                    damp *= 10
                    continue
                y = [p + s[0] for p, s in zip(x, step)]
                t = self.residuals(y)
                less = sum(v * v for v in t)
                if less < cost:
                    break
                damp *= 5
            else:
                return x, cost
            done, (x, r, cost), damp = cost - less < 1e-6 * cost + 1e-9, (y, t, less), max(damp / 8, 1e-9)
            if done:
                break
        return x, cost


def solve(points: list[dict], guesses: list[dict], aspect: float, does: str = "still", again: bool = True) -> dict:
    """The cameras of one shot, one for each of `guesses` (its first still, and its last where there are two): {cameras, within: [metres], off: of the picture's
    width, sure: "sure" | "rough" | "guess", odd: [index of a point that does not fit], measured}. does: one of MODES, what the camera does between them; what
    it does not do is the same in both, so that the errors of two stills do not become a move that was never there.
    measured False: too few points, and the cameras are the reader's own guess. again: whether points that do not fit are taken out and the rest worked out once more."""
    usable = [p for p in points if any(s is not None for s in p["seen"])]
    enough = [sum(p["seen"][k] is not None for p in usable) >= FEWEST for k in range(len(guesses))]
    if not any(enough) or (not all(enough) and does in ("travels", "all")):
        return {"cameras": [{"position": list(g["position"]), "target": list(g["target"]), "lens": g["lens"], "roll": g.get("roll") or 0.0} for g in guesses],
                "within": [None] * len(guesses), "off": None, "sure": "guess", "odd": [], "measured": False}
    fit = _Fit(usable, guesses, aspect, MODES[does] if len(guesses) > 1 else "")
    best = None
    middle = [sum(p["world"][i] for p in usable) / len(usable) for i in range(3)]
    for near, turn in ((1, 0), (0.6, 0), (1.6, 0), (1, 0.6), (1, -0.6)):  # from the guess, and from round about it
        x = fit.first[:]
        for part, k, i in fit.names:
            if part == "p":
                d = [(a - b) * near for a, b in zip(x[i:i + 3], middle)]
                place = [middle[0] + d[0] * math.cos(turn) - d[2] * math.sin(turn), max(0.1, middle[1] + d[1]), middle[2] + d[0] * math.sin(turn) + d[2] * math.cos(turn)]
                x[i:i + 3] = place
            elif part == "a" and (near, turn) != (1, 0):
                x[i:i + 2] = _turns(fit.camera(x, k)[0], middle)
        got = fit.settle(x)
        if best is None or got[1] < best[1] - 1e-9:
            best = got
    x, _ = best
    seen, r = fit.seen(x), fit.residuals(x)
    wrong = {i for i, _, du, dv in seen if math.hypot(du, dv) > MOST_OFF * READING}
    if again and wrong and len(wrong) * 3 <= len(usable):  # worked out once more without them
        rest = [p for i, p in enumerate(usable) if i not in wrong]
        got = solve(rest, guesses, aspect, does, again=False)
        if got["measured"]:
            odd = sorted({points.index(usable[i]) for i in wrong} | {points.index(rest[i]) for i in got["odd"]})
            return {**got, "odd": odd, "sure": "rough" if got["sure"] == "sure" else got["sure"]}
    cols = fit.slope(x, r)
    spread = max(1.0, sum(v * v for v in r) / max(1, 2 * len(seen)))  # it fits worse than a point is read: everything is less sure
    var = _solve([[sum(p * q for p, q in zip(c, d)) for d in cols] for c in cols], [[float(i == j) for j in range(len(x))] for i in range(len(x))])
    cameras, within = [], []
    for k in range(len(guesses)):
        place, yaw, pitch, lens, roll = fit.camera(x, k)
        f = _axes(yaw, pitch, 0)[0]
        deep = sorted(sum((a - b) * c for a, b, c in zip(p["world"], place, f)) for p in usable)
        far = max(1.0, deep[len(deep) // 2])
        i = next(i for part, one, i in fit.names if part == "p" and one in ((0, k) if not any(n[:2] == ("p", 1) for n in fit.names) else (k,)))
        cameras.append({"position": [round(v, 3) for v in place], "target": [round(a + b * far, 3) for a, b in zip(place, f)], "lens": round(max(8.0, min(400.0, lens)), 1),
                        "roll": round(math.degrees(roll), 2)})
        within.append(round(WITHIN * math.sqrt(spread * sum(max(0.0, var[j][j]) for j in range(i, i + 3))), 2) if var else None)
    odd = sorted({i for i, _, du, dv in seen if math.hypot(du, dv) > MOST_OFF * READING})
    good = [du * du + dv * dv for i, _, du, dv in seen if i not in odd]
    off = math.sqrt(sum(good) / len(good)) if good else None
    share = max(w / max(1.0, math.dist(c["position"], c["target"])) if w is not None else 9 for w, c in zip(within, cameras))
    sure = "guess" if share > ROUGH or off is None or len(odd) * 3 > len(usable) else "rough" if share > SURE or odd or off > 2 * READING else "sure"
    fewest = min(sum(p["seen"][k] is not None for p in usable) for k in range(len(guesses)))
    if len(guesses) > 1 and MODES[does] and fewest < FEWEST:  # what it does until the last still was seen in few points of it, or in none
        sure = "guess" if not fewest or sure == "guess" else "rough"
    return {"cameras": cameras, "within": within, "off": round(off, 4) if off is not None else None, "sure": sure, "odd": [points.index(usable[i]) for i in odd], "measured": True}
