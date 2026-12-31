"""A clip as a 3D blockout (clip_layout.py, and the desk's side of it): its cuts and stills, what a reader is asked, its answer checked, and the answer in the
scene as one change. The canvas is the real one, on Node, and ffmpeg is the real one; the answers are worked out from a set and cameras that are known."""
from __future__ import annotations

import json
import math
import time
import re
import shutil
import subprocess
from types import SimpleNamespace

import pytest
from test_blockout3d_chat import ask, by_hand, desk, last, step, things  # noqa: F401
from test_blockout3d_desk import opened, press, scene
from test_match_solve import horizon, seen
from test_film_desk import fp, touch
from film_production import clip_layout as cl, review_run
from film_production.core import camera_solve

pytestmark = pytest.mark.skipif(not all(map(shutil.which, ("node", "ffmpeg", "ffprobe"))), reason="node or ffmpeg is not on this PC")
CLIP, LAYOUT, UNDO = (f"/api/projects/alpha/blockout3d/{x}" for x in ("clip", "layout", "undo"))
WIDE = 16 / 9
WALK = (-2, -3), (0, -2)  # where Ann is
WALL, TABLE = ([0, 0, -5], [8, 3, 0.2]), ([1, 0, -1], [2, 0.75, 1])
CAMS = {1: [((0, 1.6, 7), (0, 1.1, 0), 35), ((0, 1.6, 5), (0, 1.1, -1), 35)], 2: [((3, 1.7, 5), (0, 1, -1), 28)]}


def corners(at, size):
    (x, y, z), (w, h, d) = at, size
    return [[x + a * w / 2, y + b * h, z + c * d / 2] for a in (-1, 1) for b in (0, 1) for c in (-1, 1)]


def times(bounds=(0, 2, 4)) -> list:
    """Three pictures of each shot: its first, its middle and its last, one after the other all the way."""
    return [[[a, a, a], [(a + b) / 2, a, (a + b) / 2], [b, (a + b) / 2, b]] for a, b in zip(bounds, bounds[1:])]


def answer(bounds=(0, 2, 4), **shot1) -> dict:
    """What a reader that reads without a fault says of CAMS over that set; Ann goes from the wall to the table in the first half of shot 1 and is not in shot 2."""
    shots = []
    for n, cams in CAMS.items():
        cams = [{"position": list(p), "target": list(t), "lens": f} for p, t, f in cams]
        middle = {k: [(x + y) / 2 for x, y in zip(cams[0][k], cams[-1][k])] for k in ("position", "target")} | {"lens": cams[0]["lens"]}
        cams = [cams[0], middle, cams[-1]]
        see = lambda c, p: (lambda uv: [round(uv[0], 3), round(uv[1], 3)] if uv and 0 <= uv[0] <= 1 and 0 <= uv[1] <= 1 else None)(camera_solve.project(c, WIDE, p))  # noqa: E731
        points = [{"of": f"corner {i}", "world": p, "seen": {str(k): see(c, p) for k, c in enumerate(cams, 1)}} for i, p in enumerate(corners(*WALL)[1::2] + corners(*TABLE))]
        a, b = bounds[n - 1], bounds[n]
        ann = lambda c, at: {"id": "a", **seen(c, *at, 1.7), "head_seen": True, "position": [at[0], 0, at[1]]}  # noqa: E731
        shots.append({"n": n, "place": "hall", "flat": False, "points": points,
                      "camera": {"does": "travels" if n == 1 else "still", "words": "slow push in" if n == 1 else "stands", "from_s": a, "to_s": b, "even": True, "position": [0.5, 1.5, 6.5], "target": [0, 1, 0],
                                 "end_position": [0, 1.5, 5.5], "end_target": [0, 1, 0], "lens": 40, "tilted": 0},
                      "pictures": [{"p": k, "horizon": horizon(c), "figures": [ann(c, WALK[min(k, 2) - 1])] if n == 1 else [], "things": []} for k, c in enumerate(cams, 1)]})
    shots[0] |= shot1
    return {"places": [{"id": "hall", "set": [{"name": "Back wall", "shape": "box", "position": WALL[0], "size": WALL[1], "turn": 0}, {"name": "Table", "shape": "box", "position": TABLE[0], "size": TABLE[1]}]}],
            "figures": [{"id": "a", "name": "Woman in red", "height": 1.7}], "shots": shots}


def film(at, seconds=(2, 2), size="640x360"):
    """A clip whose picture changes at once after each of `seconds`."""
    looks = ("testsrc", "mandelbrot", "smptebars", "rgbtestsrc", "testsrc2")
    at.parent.mkdir(parents=True, exist_ok=True)
    inputs = [x for i, s in enumerate(seconds) for x in ("-f", "lavfi", "-t", str(s), "-i", f"{looks[i % len(looks)]}=size={size}:rate=24")]
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", "".join(f"[{i}:v]format=yuv420p,setsar=1[v{i}];" for i in range(len(seconds)))
                    + "".join(f"[v{i}]" for i in range(len(seconds))) + f"concat=n={len(seconds)}:v=1[o]", "-map", "[o]", "-pix_fmt", "yuv420p", str(at)], check=True, timeout=60)
    return at


@pytest.fixture
def clip(desk):  # noqa: F811
    """The desk with a clip of two shots in its library: (desk, the clip's id, a function that files a reading of it as Gemini's report)."""
    d = desk
    film(d.alpha / "refs/ref clip.mp4")
    assert fp.main(["ref", str(d.alpha), "add", "refs/ref clip.mp4", "--tags", "reference"]) == 0
    rid = next(e["id"] for e in d.app.load("alpha")[0].data["library"] if "ref clip" in json.dumps(e))
    count = iter(range(1, 99))

    def read(said, check="matches ffprobe for every file", bounds=(0, 2, 4), moments=None):
        n = next(count)
        rows = "".join(cl.SHOT_LINE.format(n=i, a=a, b=b, pictures=cl.picture_words(row, ["a.jpg", "b.jpg", "c.jpg"])) + "\n" for i, (a, b, row) in enumerate(zip(bounds, bounds[1:], moments or times(bounds)), 1))
        touch(d.alpha / f"reviews/lay{n}.md", (f"# Gemini review\n\n- brief: layout\n- read check: {check}\n\n## Brief\n\n{rows}\n## Gemini's report\n\n"
              f"FILE CHECK: clip.mp4: duration 4 s, sound no\n```json\n{json.dumps(said)}\n```\n").replace("\n", "\r\n").encode())
        assert fp.main(["report", str(d.alpha), "add", "--item", f"library:{rid}", "--by", "gemini", "--file", f"reviews/lay{n}.md", "--of", "refs/ref clip.mp4", "--brief", "layout"]) == 0
    return SimpleNamespace(d=d, rid=rid, read=read)


def look(c, **body):
    return press(c.d, CLIP, {"scene": "s01", "clip": c.rid, **body})[:2]


def lay(c, onto=None, who=None, report=None):
    report = report or look(c)[1]["read"]["id"]
    return press(c.d, LAYOUT, {"scene": "s01", "clip": c.rid, "report": report, "onto": onto or {"1": "sh005", "2": "sh010"}, "who": who or {}})[:2]


def keys(now: dict, sid: str) -> list:
    return (now["timeline"] if now["shot"] == sid else next(s for s in now["shots"] if s["id"] == sid)["timeline"])["keys"]


# ----------------------------------------------------------------------------- the clip
def test_a_clip_is_cut_where_its_picture_changes_and_the_director_can_cut_it_otherwise(clip):
    status, it = look(clip)
    assert status == 200 and it["bounds"] == [0, pytest.approx(2, abs=0.05), pytest.approx(4, abs=0.05)] and it["read"] is None and it["why"] == ""
    assert [s["id"] for s in it["shots"]] == ["sh005", "sh010"] and it["cast"] == ["Zed", "Bronson"] and len(it["stills"]) == 2
    assert all(x["exists"] and x["url"] for pair in it["stills"] for x in pair)
    folder = clip.d.alpha / cl.FOLDER / clip.rid
    was = {f.name for f in folder.iterdir()}
    assert look(clip)[1]["stills"] == it["stills"] and {f.name for f in folder.iterdir()} == was  # made once
    status, other = look(clip, cuts=[0.5, 1.5, 3, 3.9])
    assert status == 200 and other["bounds"] == [0.5, 1.5, 3, 3.9] and len(other["stills"]) == 3 and not was & ({f.name for f in folder.iterdir()} - {cl.KEPT})
    assert look(clip)[1]["bounds"] == [0.5, 1.5, 3, 3.9] and [f.name for f in folder.parent.iterdir()] == [clip.rid]
    for bad in ([], [1], [2, 1], [0, 0.1], [0, 9, 10], "0, 2", [0, "2"], [0, True], [-1, 2], [x / 4 for x in range(12)]):
        assert look(clip, cuts=bad)[0] == 400
    assert look(clip)[1]["bounds"] == [0.5, 1.5, 3, 3.9]
    film(clip.d.alpha / "refs/ref clip.mp4", (1, 1, 1))  # another film in its place
    assert len(look(clip)[1]["stills"]) == 3


def test_what_is_no_clip_is_refused_in_words(clip):
    touch(clip.d.alpha / "refs/broken.mp4", b"no video")
    assert fp.main(["ref", str(clip.d.alpha), "add", "refs/broken.mp4", "--tags", "reference"]) == 0
    broken = next(e["id"] for e in clip.d.app.load("alpha")[0].data["library"] if "broken" in json.dumps(e))
    for rid, words in ((broken, "The clip"), ("r999", "is not a video of the library")):
        status, body, _ = press(clip.d, CLIP, {"scene": "s01", "clip": rid})
        assert status == 400 and words in body["error"] and "Error" not in body["error"]
    assert clip.d.post(CLIP, {"scene": "s01", "clip": clip.rid}, headers={"Sec-Fetch-Site": "cross-site"})[0] == 403 == clip.d.post(LAYOUT, {})[0]


@pytest.mark.parametrize("size", ["640x360", "360x640"])
def test_the_stills_have_the_clips_own_shape(tmp_path, size):
    it = cl.prepared(tmp_path, "r001", film(tmp_path / "c.mp4", (1, 1), size), "x")
    assert it["aspect"] == pytest.approx(eval(size.replace("x", "/")), rel=0.01)
    asked = "\n".join(cl.asks(it, video="c.mp4"))
    assert f"{it['aspect']:.2f} times as wide" in asked and all(x in asked for row in it["stills"] for x in row) and len(cl.SHOT_READ.findall(asked)) == 2
    assert "You do not see the movement" not in asked and "You do not see the movement" in "\n".join(cl.asks(it))


def made(at, *args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args, str(at)], check=True, timeout=60)
    return at


def test_the_stills_come_from_the_pictures_own_times(tmp_path, monkeypatch):
    """A sound that runs on, few pictures a second, times that are not even: the last picture is there all the same."""
    test = ("-f", "lavfi", "-i", "testsrc=size=320x180:rate=24:duration=2")
    longer = made(tmp_path / "a.mp4", *test, "-f", "lavfi", "-i", "sine=duration=2.6", "-pix_fmt", "yuv420p")
    few = made(tmp_path / "b.mp4", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=4:duration=2", "-pix_fmt", "yuv420p")
    uneven = made(tmp_path / "c.mp4", *test, "-vf", "setpts='if(lt(N,24),N,24+(N-24)*3)/(24*TB)'", "-fps_mode", "vfr", "-pix_fmt", "yuv420p")
    for i, (f, length) in enumerate(((longer, 2), (few, 2), (uneven, 3.875))):
        it = cl.prepared(tmp_path, f"r{i}", f, "x")
        assert it["bounds"] == [0, pytest.approx(length, abs=0.15)] and len(it["stills"]) == 1 and len(it["moments"][0]) == 1
    one = made(tmp_path / "d.mp4", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=24:duration=0.04", "-pix_fmt", "yuv420p")
    with pytest.raises(cl.No, match="single picture"):
        cl.prepared(tmp_path, "r9", one, "x")
    real = cl.files_.move_new  # Windows: a picture of the folder is being read all the while
    monkeypatch.setattr(cl.files_, "move_new", lambda a, b: (_ for _ in ()).throw(PermissionError()) if a.name == "r1" else real(a, b))
    was = cl.kept(tmp_path, "r1")
    with pytest.raises(cl.No):
        cl.prepared(tmp_path, "r1", few, "x", [0, 1, 2])
    assert cl.kept(tmp_path, "r1") == was and sorted(f.name for f in (tmp_path / cl.FOLDER).iterdir()) == ["r0", "r1", "r2"]


# ----------------------------------------------------------------------------- the answer
def test_only_what_holds_of_an_answer_is_kept():
    said = answer()
    said["places"][0]["set"] += [{"name": "Nowhere", "size": [1, 1, 1]}, {"name": "Huge", "position": [0, 0, 9e9], "size": [1, 1, 1]}, {"name": "Odd", "shape": "dragon", "position": [0, 0, 0], "size": [1, 1, 1]}, 7]
    said["shots"][0]["points"] += [{"of": "x", "world": [1, 2], "seen": {"1": [0.5, 0.5]}}, {"of": "y", "world": [1, 2, 3], "seen": {"1": [5, 0.5]}}, None]
    said["shots"] += [{"n": 9}, {"n": 1}, "no", {"n": True}]
    got = cl.reading(f"Here it is:\n```json\n{json.dumps(said)}\n```", [0, 2, 4], times())
    assert [t["name"] for t in got["places"]["hall"]] == ["Back wall", "Table", "Odd"] and got["places"]["hall"][2]["shape"] == "box"
    assert [s["n"] for s in got["shots"]] == [1, 2] and len(got["shots"][0]["points"]) == 12 and len(got["left"]) == 3
    assert cl.reading(json.dumps(said), [0, 2, 4], times()) == got == cl.reading(said, [0, 2, 4], times())
    odd = answer()
    odd["shots"][0]["camera"] |= {"does": ["travels"], "lens": 10 ** 400, "from_s": 10 ** 400}
    assert cl.reading(odd, [0, 2, 4], times())["shots"][0]["does"] == "still"
    bare = cl.reading({"shots": [{"n": 1}]}, [0, 2, 4], times())
    assert bare["shots"][0]["guesses"][0]["lens"] == 35 and cl.cameras(bare, WIDE)[0]["sure"] == "guess"
    for none in ("", "no idea", "{", "[1]", json.dumps({"shots": []}), json.dumps({"shots": "x"}), json.dumps({"places": []}), "{" * 5000):
        with pytest.raises(cl.No):
            cl.reading(none, [0, 2, 4], times())


def test_the_cameras_of_a_faultless_reading_are_the_clips(clip):
    rows = cl.cameras(cl.reading(answer(), [0, 2, 4], times()), WIDE)
    assert "Matched: heads within 1%" in cl.said(rows[0]) and "Measured: within about" in cl.said(rows[1])
    for row, cams in zip(rows, (rows[0]["cameras"][::2], rows[1]["cameras"])):
        assert row["sure"] == "sure"
        for got, (position, _, lens) in zip(cams, CAMS[row["n"]], strict=True):
            assert math.dist(got["position"], position) < 0.25 and abs(got["lens"] - lens) < 2
    start, there, stays = rows[0]["people"]["a"]
    assert math.dist(start["position"], (-2, 0, -3)) < 0.6 and math.dist(there["position"], (0, 0, -2)) < 0.6 and math.dist(there["position"], stays["position"]) < 0.2 and there["low"] > 0.95
    flat = cl.cameras(cl.reading(answer(flat=True, pictures=[]), [0, 2, 4], times()), WIDE)[0]
    assert flat["cameras"] == [cl.FLAT] and "no depth" in cl.said(flat)


# ----------------------------------------------------------------------------- in the scene
def test_a_clip_is_laid_out_as_one_change_with_one_undo(clip):
    clip.read(answer())
    it = look(clip)[1]
    assert it["read"]["same"] and it["read"]["things"] == 2 and [s["sure"] for s in it["read"]["shots"]] == ["sure", "sure"] and it["read"]["figures"] == [{"id": "a", "name": "Woman in red"}]
    before = scene(clip.d)
    status, got = lay(clip)
    assert status == 200 and [(c["n"], c["shot"]) for c in got["cameras"]] == [(1, "sh005"), (2, "sh010")]
    now = scene(clip.d)
    assert things(clip.d) == ["back-wall", "table", "woman-in-red"] and [s["id"] for s in now["shots"]] == [s["id"] for s in before["shots"]]
    first, second = keys(now, "sh005"), keys(now, "sh010")
    assert [k["t"] for k in first] == [0, 1, 2] and len(second) == 1 and first[0]["ease"] == "linear"
    assert math.dist(first[0]["position"], (0, 1.6, 7)) < 0.25 and math.dist(first[2]["position"], (0, 1.6, 5)) < 0.25
    # she goes from the wall to the table in the first half of shot 1, and is behind the camera of shot 2
    who = next(o for o in now["objects"] if o["id"] == "woman-in-red")
    path = [(k["t"], k["position"], k["rotation"][1]) for k in who["anim"]]
    assert path[0][0] == 0 and math.dist(path[0][1], (-2, 0, -3)) < 0.6 and any(t == 1 and math.dist(p, (0, 0, -2)) < 0.6 for t, p, _ in path) and path[-1][1][2] > 20
    assert opened(clip.d)["laid"]["clip"] == clip.rid
    assert step(clip.d) and scene(clip.d)["objects"] == [] and keys(scene(clip.d), "sh005") == keys(before, "sh005")  # Ctrl+Z in the scene: one step
    assert step(clip.d, "redo") and len(things(clip.d)) == 3
    s = got["laid"]["scene3d"]
    assert press(clip.d, UNDO, {"scene": "s01", "reply": s["reply"]})[0] == 200 and things(clip.d) == [] and opened(clip.d)["laid"]["scene3d"]["undone"] is True


def test_laid_out_again_it_takes_its_own_place_and_leaves_what_was_there(clip):
    by_hand(clip.d, {"op": "add", "type": "box", "name": "Mine", "position": [3, 0, 0]})
    clip.read(answer())
    lay(clip)
    wall = lambda: next(o for o in scene(clip.d)["objects"] if o["id"] == "back-wall")["position"]  # noqa: E731
    assert things(clip.d) == ["back-wall", "mine", "table", "woman-in-red"] and wall() == [200, 0, -5]  # beside it
    camera = keys(scene(clip.d), "sh010")
    assert camera[0]["position"][0] > 190
    first = opened(clip.d)["laid"]
    status, got = lay(clip)  # the same once more: nothing to change, and the Undo of the one before stays
    assert status == 200 and got["same"] is True and got["laid"] == first and first["scene3d"]["undone"] is False
    lay(clip, onto={"2": "sh010"})
    assert things(clip.d) == ["back-wall", "mine", "table"] and wall() == [200, 0, -5]


def test_a_scene_of_many_shots_is_laid_out_from_two_stretches_of_a_clip(clip):
    spot = lambda now, who, sid: next(o for o in now["objects"] if o["id"] == who)["anim"]  # noqa: E731
    one, two = answer((0, 1, 2)), answer((2, 3, 4))
    clip.read(one, bounds=(0, 1, 2))
    assert lay(clip, onto={"1": "sh005"}, who={"a": "Zed"})[0] == 200
    before = scene(clip.d)
    zed = next(o["id"] for o in before["objects"] if o.get("note") == "cast:Zed")
    began = [k for k in spot(before, zed, "sh005") if k["t"] < 1.9]
    clip.read(two, bounds=(2, 3, 4))
    status, got = lay(clip, onto={"1": "sh010"}, who={"a": "Zed"})
    now = scene(clip.d)
    assert status == 200 and got["beside"] is True and things(clip.d) == ["back-wall", "back-wall-2", "table", "table-2", zed]
    assert keys(now, "sh005") == keys(before, "sh005") and [k for k in spot(now, zed, "sh005") if k["t"] < 1.9] == began and keys(now, "sh010")[0]["position"][0] > 190
    # the second stretch once more takes its own place, and the first too, while the other stays
    lay(clip, onto={"1": "sh010"}, who={"a": ""})
    assert things(clip.d) == ["back-wall", "back-wall-2", "table", "table-2", "woman-in-red", zed] and math.dist(keys(scene(clip.d), "sh010")[0]["position"], keys(now, "sh010")[0]["position"]) < 0.2  # a plain block is as high as the reader says, Zed as Zed is
    now = scene(clip.d)
    clip.read(one, bounds=(0, 1, 2.1))
    lay(clip, onto={"1": "sh005"}, who={"a": ""})
    assert len(things(clip.d)) == 6 and zed not in things(clip.d) and keys(scene(clip.d), "sh010") == keys(now, "sh010")
    # another stretch in place of all there is
    clip.read(answer((0.5, 2, 3.5)), bounds=(0.5, 2, 3.5))
    lay(clip)
    assert things(clip.d) == ["back-wall", "table", "woman-in-red"]


def test_what_the_director_has_in_the_scene_stays_where_it_is(clip):
    by_hand(clip.d, {"op": "add", "type": "box", "name": "Left", "w": 2, "position": [-5, 0, 0]}, {"op": "add", "type": "person", "name": "Zed", "note": "cast:Zed", "position": [1, 0, 1]})
    clip.read(answer())
    assert lay(clip, onto={"1": "sh005"}, who={"a": "Zed"})[1]["beside"] is True
    now = scene(clip.d)
    zed = next(o for o in now["objects"] if o["id"] == "zed")
    assert next(o for o in now["objects"] if o["id"] == "back-wall")["position"][0] == 200  # not in the set that was there, which lies at the left
    assert [k["position"] for k in zed["anim"] if k["t"] >= 2] == [[1, 0, 1]] and math.dist(zed["anim"][0]["position"], [198, 0, -3]) < 0.6  # in the shot that got nothing he stands where he stood
    by_hand(clip.d, {"op": "duplicate", "id": "table", "name": "My table"})
    lay(clip, onto={"1": "sh005"}, who={"a": ""})
    assert {"My table", "Left", "Zed", "Woman in red"} <= {o["name"] for o in scene(clip.d)["objects"]}


def test_names_that_are_the_casts_and_a_camera_that_looks_straight_down(clip):
    said = answer()
    said["figures"] = [{"id": "a", "name": "Zed"}, {"id": "b", "name": "Zed"}]
    said["places"][0]["set"].append({"name": "Zed", "shape": "box", "position": [2, 0, 2], "size": [1, 1, 1]})
    said["shots"][1]["camera"] |= {"position": [0, 8, 0], "target": [0, 0, 0]}
    said["shots"][1]["points"] = []
    clip.read(said)
    assert lay(clip, who={"a": "Zed", "b": ""})[0] == 200
    walks = [o for o in scene(clip.d)["objects"] if o["type"] == "person" and o.get("anim")]
    assert [o.get("note") for o in walks] == ["cast:Zed"]
    assert abs(walks[0]["anim"][-1]["position"][0]) >= 50  # out of a picture taken from above
    assert lay(clip, who={"a": "", "b": ""})[0] == 200 and not [o for o in scene(clip.d)["objects"] if o.get("note") == "cast:Zed"]


def test_a_figure_can_be_someone_of_the_cast_and_is_there_once(clip):
    clip.read(answer())
    assert lay(clip, who={"a": "Zed"})[0] == 200
    zed = next(o for o in scene(clip.d)["objects"] if o.get("note") == "cast:Zed")
    assert things(clip.d) == ["back-wall", "table", zed["id"]]
    assert lay(clip, who={"a": "Zed"})[0] == 200 and things(clip.d) == ["back-wall", "table", zed["id"]]
    assert lay(clip, who={"a": ""})[0] == 200 and "woman-in-red" in things(clip.d)


def test_a_cast_member_is_as_tall_as_the_ledger_says_and_still_frames_as_read(clip):
    """The ledger has a height in words; the scene in metres, and the camera is worked out for that."""
    clip.read(answer())
    assert lay(clip, who={"a": "Bronson"})[0] == 200
    now = scene(clip.d)
    him = next(o for o in now["objects"] if o.get("note") == "cast:Bronson")
    assert him["params"]["h"] == 2.03
    x, y, z = him["anim"][0]["position"]
    read_at = answer()["shots"][0]["pictures"][0]["figures"][0]["head"]
    k = keys(now, "sh005")[0]
    assert camera_solve.project({"position": k["position"], "target": k["target"], "lens": 18 / WIDE / math.tan(math.radians(k["fov"] / 2))}, WIDE, (x, y + 2.03 * him["anim"][0]["scale"][1] * 0.935, z)) == pytest.approx(read_at[:2], abs=0.04)


def test_two_places_stand_apart_and_a_move_is_stretched_over_a_longer_shot_onto_its_beats(clip):
    assert fp.main(["film", str(clip.d.alpha), "set", "f01", "--bpm", "100"]) in (0, None)
    said = answer()
    said["places"].append({"id": "street", "set": [{"name": "Kerb", "shape": "plane", "position": [0, 0, 0], "size": [20, 0, 6]}]})
    said["shots"][1]["place"] = "street"
    clip.read(said, moments=[[[0, 0, 0], [1.15, 0, 1.15], [2, 1.15, 2]], times()[1]])  # 1.725 s into the longer shot, which begins at 2 s; the beats are 0.6 s apart
    opened(clip.d)
    assert lay(clip, onto={"1": "sh010", "2": "sh005"})[0] == 200
    now = scene(clip.d)
    at = {o["id"]: o["position"][0] for o in now["objects"]}
    assert at["back-wall"] == 0 and at["kerb"] == 200 and keys(now, "sh005")[0]["position"][0] > 190 and [k["t"] for k in keys(now, "sh010")] == [0, 1.6, 3]
    walk = next(o for o in now["objects"] if o["id"] == "woman-in-red")["anim"]
    assert any(k["t"] == pytest.approx(3.6, abs=1e-3) and math.dist(k["position"], [0, 0, -2]) < 0.6 for k in walk), walk


def test_a_place_as_wide_as_a_plain_does_not_reach_into_the_next(clip):
    said = answer()
    said["places"][0]["set"].append({"name": "Ground", "shape": "plane", "position": [0, 0, 0], "size": [420, 0, 420]})
    said["places"].append({"id": "street", "set": [{"name": "Kerb", "shape": "plane", "position": [0, 0, 0], "size": [420, 0, 6]}]})
    said["shots"][1]["place"] = "street"
    clip.read(said)
    assert lay(clip)[0] == 200
    at = {o["id"]: o["position"][0] for o in scene(clip.d)["objects"]}
    assert at["ground"] == 0 and at["kerb"] - 210 >= 210 + cl.CLEAR


def test_a_time_written_a_frame_beside_a_cut_is_that_cut():
    assert cl._onto_cuts([0, 1.98, 2.5, 4], [2.021, 2.4]) == [0, 2.021, 2.5, 4]


def test_a_change_at_once_is_over_before_the_next_frame_and_who_leaves_is_gone(clip):
    """As a drawn clip has it: a drawing is held, and the next one is there. In a shot as long as the clip's, no beat moves it."""
    assert fp.main(["film", str(clip.d.alpha), "set", "f01", "--bpm", "100"]) in (0, None)
    said = answer()
    said["shots"][0]["pictures"][2]["figures"] = []
    clip.read(said, moments=[[[0, 0, 0], [0.75, 0.708, 0.75], [1.5, 1.458, 1.5]], times()[1]])
    opened(clip.d)
    assert lay(clip, onto={"1": "sh005"})[0] == 200
    walk = next(o for o in scene(clip.d)["objects"] if o["id"] == "woman-in-red")["anim"]
    row = [(k["t"], k["position"][2]) for k in walk if k["t"] < 1.9]
    assert [t for t, _ in row] == [0, 0.708, 0.75, 1.466, 1.5] and row[0][1] == row[1][1] and row[2][1] == row[3][1] == pytest.approx(-2, abs=0.35) and row[4][1] > 20
    held = keys(scene(clip.d), "sh005")
    assert [k["t"] for k in held] == [0, 0.708, 0.75, 1.458, 1.5] and held[0]["position"] == held[1]["position"] and held[2]["position"] == held[3]["position"]


def test_the_pictures_of_a_shot_are_its_drawings_and_no_caption_and_no_flash():
    w, h = cl.SMALL[0], cl.SMALL[1] * 3 // 4
    look = lambda x, base=200: bytes(base if abs(i % w - x) > 8 else 90 for i in range(w * h))  # noqa: E731
    drawn = [look(10)] * 12 + [look(40)] * 12 + [look(0, 5)] * 3 + [look(40)] * 9 + [look(52)] * 12
    frames = [round(i / 24, 3) for i in range(len(drawn))]
    got = cl.moments_in(frames, drawn, 0, 2)
    assert got == [[frames[1]] * 3, [0.5, frames[11], 0.5], [1.5, frames[35], 1.5]]
    slides = [look(8 + i) for i in range(48)]  # it moves all the while: stages of it, each on its way from the one before
    got = cl.moments_in(frames, slides, 0, 2)
    assert 3 <= len(got) <= cl.MOST_PICTURES and got[-1][0] == frames[46] and all(a[0] == b[1] and b[2] == b[0] for a, b in zip(got, got[1:]))
    assert cl.moments_in(frames, [look(8)] * 48, 0, 2) == [[frames[1]] * 3] and len(cl.moments_in(frames[:1], drawn[:1], 0, 0.04)) == 1


def test_a_loose_thing_is_where_the_picture_has_it_and_out_of_it_where_it_is_not(clip):
    said = answer()
    said["things"] = [{"id": "s", "name": "Sword", "shape": "box", "size": [1, 0.1, 0.1]}, {"id": "b", "name": "Ball", "shape": "sphere", "size": [0.3, 0.3, 0.3]}]
    for p in said["shots"][0]["pictures"][:2]:
        p["things"] = [{"id": "s", "at": [0.7, 0.4], "long": 0.2, "tilt": 30}, {"id": "b", "at": [0.3, 0.6], "long": 0.05}, {"id": "nobody", "at": [0, 0], "long": 0.1}]
    row = cl.cameras(cl.reading(said, [0, 2, 4], times()), WIDE)[0]
    sword, ball = row["things"]["s"], row["things"]["b"]
    a = math.radians(sword[0]["rotation"][2])
    middle = [sword[0]["position"][0] - 0.05 * math.sin(a), sword[0]["position"][1] + 0.05 * math.cos(a), sword[0]["position"][2]]
    assert camera_solve.project(row["cameras"][0], WIDE, middle) == pytest.approx((0.7, 0.4), abs=0.01) and sword[0]["rotation"][2] == 30 and sword[2] is None
    x, y, z = ball[1]["position"]
    assert camera_solve.project(row["cameras"][1], WIDE, (x, y + 0.15, z)) == pytest.approx((0.3, 0.6), abs=0.01)
    clip.read(said)
    assert lay(clip)[0] == 200
    out = next(o for o in scene(clip.d)["objects"] if o["name"] == "Sword")["anim"]
    assert out[0]["position"][2] < 7 and out[-1]["position"][2] > 20 and {"sword", "ball"} <= set(things(clip.d))


def test_a_still_ball_stays_where_it_is_while_the_camera_travels_past_nobody(clip):
    said = answer()
    path = [{"position": [0, 1.6, 7 - z], "target": [0, 1, -5], "lens": 35, "roll": 0} for z in (0, 1, 2)]
    for p, c in zip(said["shots"][0]["pictures"], path):
        u, v = camera_solve.project(c, WIDE, (0.5, 0.5, 0))
        p |= {"figures": [], "things": [{"id": "b", "at": [u, v], "long": 1 / (math.dist(c["position"], (0.5, 0.5, 0)) * 2 * 18 / 35)}]}
    said["things"] = [{"id": "b", "name": "Ball", "shape": "sphere", "size": [1, 1, 1]}]
    row = cl.cameras(cl.reading(said, [0, 2, 4], times()), WIDE)[0]
    assert not row["people"] and len(row["cameras"]) == 2 and all(math.dist(b["position"], (0.5, 0, 0)) < 0.5 for b in row["things"]["b"]), row["things"]


@pytest.mark.parametrize("frames", [1, 2, 5])
def test_a_shot_of_a_few_frames_takes_all_that_happens_in_a_longer_one(frames):
    """Whoever comes and goes in it does so inside it, one picture after the other."""
    said = answer()
    row = said["shots"][0]["pictures"]
    said["shots"][0]["pictures"] = [{**row[k // 2], "p": k + 1, "figures": row[k // 2]["figures"] if k % 2 else []} for k in range(6)]
    read = cl.reading(said, [0, 2, 4], [[[0, 0, 0], *([t, t - 0.3, t] for t in (0.4, 0.8, 1.2, 1.6, 1.99))], times()[1]])
    now = {"fps": 24, "width": 1280, "height": 720, "cast": [], "shots": [{"id": "s", "frames": frames}]}
    ops = cl.laid({"objects": []}, now, "r1", read, WIDE, {1: "s"}, {})["ops"]
    moves = [(o["at"], round(o["at"] + o["over"], 3)) for o in ops if o["op"] == "anim.move"]
    assert len(moves) == 5 and all(0 <= a < b <= frames / 24 for a, b in moves) and all(b <= c + 1e-9 for (_, b), (c, _) in zip(moves, moves[1:]))
    assert [o["t"] for o in ops if o["op"] == "key.add"] == sorted(o["t"] for o in ops if o["op"] == "key.add")


def test_a_camera_read_under_the_ground_comes_up_with_what_it_looks_at():
    (c,) = cl._plain([{"position": [0, -3, 0], "target": [0, 0.05, 0], "lens": 35, "roll": 0.2}])
    assert c["position"] == [0, 0.05, 0] and c["target"] == [0, 3.1, 0] and c["roll"] == 0


def test_the_pictures_of_a_long_shot_in_motion_are_picked_in_moments():
    n = 2880  # two minutes in which it never rests
    looks = [bytes((i * 7 + x * (1 + i % 5)) % 256 for x in range(cl.SMALL[0] * 27)) for i in range(48)]
    since = time.monotonic()
    got = cl.moments_in([i / 24 for i in range(n)], [looks[i % 48] for i in range(n)], 0, 120)
    assert len(got) == cl.MOST_PICTURES and time.monotonic() - since < 8


def test_times_the_director_typed_stay_where_the_stills_are_of_an_older_kind(clip):
    assert look(clip, cuts=[0.5, 1.5, 3])[0] == 200
    kept = clip.d.alpha / cl.FOLDER / clip.rid / cl.KEPT
    it = json.loads(kept.read_text(encoding="utf-8"))
    del it["moments"]
    kept.write_text(json.dumps(it), encoding="utf-8")
    assert look(clip)[1]["bounds"] == [0.5, 1.5, 3] and "moments" in json.loads(kept.read_text(encoding="utf-8"))
    with pytest.raises(cl.No, match="read again"):
        cl.read_report("- shot 1: 0.00 to 2.00 s of the video. Its first picture is a.jpg, its last b.jpg\n## Gemini's report\n{}")


def test_a_picture_that_nothing_is_said_of_is_left_out(clip):
    said = answer()
    said["shots"][0]["pictures"].pop()
    got = cl.reading(said, [0, 2, 4], times())
    assert len(got["shots"][0]["moments"]) == 2 == len(got["shots"][0]["figures"]["a"]) and all(len(p["seen"]) == 2 for p in got["shots"][0]["points"]) and any("1 of the 3 pictures of shot 1" in x for x in got["left"])


def test_what_cannot_be_laid_out_changes_nothing(clip):
    clip.read(answer(), check="not verified as having read the file (clip.mp4: no FILE CHECK line)")
    assert look(clip)[1]["read"] is None and "nothing in its answer shows" in look(clip)[1]["why"]
    clip.read({"nothing": 1})
    assert "no layout that can be read" in look(clip)[1]["why"]
    clip.read(answer())
    rid = look(clip)[1]["read"]["id"]
    for body in ({"onto": {"1": "nope"}}, {"onto": {"7": "sh005"}}, {"onto": {"1": ""}}, {"report": "R999"}):
        assert lay(clip, **{"report": rid, **body})[0] == 400, body
    assert press(clip.d, LAYOUT, {"scene": "s01", "clip": clip.rid, "report": rid, "onto": ["sh005"]})[0] == 400
    (it,) = clip.d.app.canvases._open.values()
    with it.making:
        assert lay(clip)[0] == 409
    assert things(clip.d) == []
    clip.read({"nothing": 1})  # a later one that is of no use leaves the one before in use, and is said
    assert look(clip)[1]["read"]["id"] == rid and "no layout that can be read" in look(clip)[1]["why"]
    look(clip, cuts=[0, 1, 4])
    assert look(clip)[1]["read"]["same"] is False


# ----------------------------------------------------------------------------- in a conversation
def test_a_reply_reads_the_stills_and_lays_the_clip_out_with_one_undo(clip):
    (_, _, asked, did), done = ask(clip.d, [{"clip": clip.rid}, {"clip": clip.rid, "reading": answer(), "into": {"1": "sh010"}}])
    for f in re.findall(r"[^\s,]\S*_shot\d_\d\.jpg", asked):
        assert (clip.d.alpha / f).is_file()  # as a turn finds it, which works in the world's folder
    assert "You do not see the movement" in asked and "no arms or legs" in asked and '"Zed"' in asked and "sh005, sh010" in asked
    assert did.startswith("Shot 1 of the clip, in sh010: Matched: heads within") and "back-wall" in did
    assert done["scene3d"] and len(things(clip.d)) == 3
    s = last(clip.d)["scene3d"]
    assert press(clip.d, UNDO, {"scene": "s01", "reply": s["reply"]})[0] == 200 and things(clip.d) == []


def test_a_reading_goes_by_the_times_it_was_read_at(clip, monkeypatch):
    laid, seen = cl.reading, []
    monkeypatch.setattr(cl, "reading", lambda said, bounds, moments: (seen.append(list(bounds)), laid(said, bounds, moments))[1])
    real = clip.d.app.scene3d_clip
    def between(it, body):  # the director gives other times while the stills are read
        got = real(it, body)
        if body.get("reading") is None:
            look(clip, cuts=[1, 3, 4])
        return got
    monkeypatch.setattr(clip.d.app, "scene3d_clip", between)
    (*_, did), _ = ask(clip.d, [{"clip": clip.rid}, {"clip": clip.rid, "reading": answer()}])
    assert did.startswith("Shot 1 of the clip") and seen[-1] == [0, pytest.approx(2, abs=0.05), pytest.approx(4, abs=0.05)]


def test_a_reply_that_only_reads_or_gives_no_layout_changes_nothing(clip):
    for mode, calls, words in (("ask", [{"clip": clip.rid}], "only reads"), ("do", [{"clip": "r999"}], "is not a video of the library"), ("do", [{"clip": clip.rid}, {"clip": clip.rid, "reading": {"a": 1}}], "no shot of the clip"), ("do", [{"clip": clip.rid, "reading": answer()}], "with clip alone first"),
                               ("do", [{"reading": answer()}], "go with clip"), ("do", [{"clip": clip.rid, "ops": [{"op": "remove", "id": "x"}]}], "go with clip"), ("do", [{"clip": "../x"}], "is not a video of the library")):
        assert words in " ".join(ask(clip.d, calls, mode)[0]), calls
    assert things(clip.d) == []


def test_a_recording_that_does_not_say_how_long_it_is_is_measured(tmp_path):
    """A screen recording's .webm has no length in its head: Gemini's own word for it is checked against the last picture's end."""
    f = tmp_path / "reel.webm"
    with f.open("wb") as out:  # written to a pipe, so that nothing can be put into its head afterwards
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-t", "2", "-i", "testsrc=size=160x90:rate=24", "-f", "webm", "-"], check=True, timeout=60, stdout=out)
    said = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)], capture_output=True, text=True, timeout=60).stdout
    assert "N/A" in said and review_run.probe(["ffprobe"], f)["duration"] == pytest.approx(2, abs=0.05)
