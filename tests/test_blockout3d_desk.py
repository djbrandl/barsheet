"""The 3D Blockout on the desk (desk/blockout3d.py): the canvas it runs for a scene, what the ledger gives it, an export as a blockout version,
and a take's clip of it. The canvas is the real one, on Node; the video a page would draw is made by ffmpeg."""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import shutil
import subprocess
import threading
import time

import pytest
from made_glb import glb
from test_film_desk import Desk, fp, touch
import blockout3d

pytestmark = pytest.mark.skipif(not all(map(shutil.which, ("node", "ffmpeg", "ffprobe"))), reason="node or ffmpeg is not on this PC")
OPEN, EXPORT = "/api/projects/alpha/blockout3d/open", "/api/projects/alpha/blockout3d/export"


@pytest.fixture
def desk(tmp_path):
    d = Desk(tmp_path)
    p = str(d.alpha)
    for sid, a, b, who in (("sh005", "0", "2", "Zed"), ("sh010", "2", "5", "Bronson")):
        assert fp.main(["shot", p, "s01", "add", sid, "--range", a, b, "--cast", who, "--location", "Hall"]) in (0, None)
    yield d
    d.close()


def press(d, path: str, body: dict):
    """A press on the desk's own page."""
    return d.post(path, body, headers={"Sec-Fetch-Site": "same-origin"})


def scene(d) -> dict:
    return json.loads((d.alpha / "blockout3d/s01/scene.json").read_text(encoding="utf-8"))


def lengths(now: dict) -> list:
    """Of its shots, in order: the open one's timeline stands at the top of the scene."""
    return [(s.get("timeline") or now["timeline"])["duration"] for s in now["shots"]]


def opened(d) -> dict:
    status, body, _ = press(d, OPEN, {"scene": "s01"})
    assert status == 200 and body["url"], body
    return body


def draws(monkeypatch, frames: int | None = None, meanwhile=lambda: None, **more) -> None:
    """Stands in for the page: the video it would draw, of `frames` frames, with the sheet's facts as the canvas gives them. more: what else it answers."""
    real = blockout3d.Canvas.ask

    def ask(self, path, body, wait):
        if path != "/api/barsheet/export":
            return real(self, path, body, wait)
        now, at = self.told, 0
        shots = []
        for s in now["shots"]:
            a, at = at, at + s["frames"]
            shots.append({"id": s["id"], "camera": f"CAM_{s['id']}", "frames": [a + 1, at], "start_s": a / now["fps"], "end_s": at / now["fps"],
                          "duration_s": s["frames"] / now["fps"], "lens_mm": [35, 35]})
        out = self.out / "guide.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size={now['width']}x{now['height']}:rate={now['fps']}", "-f", "lavfi", "-i", "sine",
                        "-frames:v", str(frames or at), "-shortest", "-pix_fmt", "yuv420p", str(out)], check=True, timeout=60)
        meanwhile()
        cut = {"fps": now["fps"], "resolution": [now["width"], now["height"]], "frames": [1, at], "guide": f"guide_{body['version']}.mp4", "shots": shots}
        return {"ok": True, "path": str(out), "cutlist": cut, "sheet": "# Blockout hand-off\n", **more}

    monkeypatch.setattr(blockout3d.Canvas, "ask", ask)


def test_a_scene_opens_with_the_ledgers_shots_and_follows_a_new_length(desk):
    body = opened(desk)
    now = scene(desk)
    assert lengths(now) == [2, 3] and now["controls"]["barsheet"]["ids"] == {"sh005": "sh005", "sh010": "sh010"}
    assert now["controls"]["barsheet"]["cast"] == [{"name": "Zed", "height": None, "colour": "#3f76ed"}, {"name": "Bronson", "height": 2.03, "colour": "#e73f3f"}]
    assert (now["meta"]["width"], now["meta"]["height"]) == (1280, 720)
    assert desk.post("/api/projects/alpha/set", {"op": "shot.set", "scene": "s01", "id": "sh005", "length": 4})[0] == 200
    assert opened(desk)["url"] == body["url"] and lengths(scene(desk)) == [4, 3]


def test_the_canvas_takes_facts_and_exports_from_the_desk_alone(desk):
    port = int(opened(desk)["url"].rstrip("/").rsplit(":", 1)[1])
    for path in ("/api/barsheet", "/api/barsheet/export"):
        for headers in ({}, {"X-Barsheet-Key": "0" * 48}):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            c.request("POST", path, "{}", {"Content-Type": "application/json", **headers})
            assert c.getresponse().status == 403
            c.close()
    assert desk.post(OPEN, {"scene": "s01"}, headers={"Sec-Fetch-Site": "cross-site"})[0] == 403 == desk.post(EXPORT, {"scene": "s01"})[0]
    assert press(desk, OPEN, {"scene": "nope"})[0] == 404


def test_a_canvas_that_ended_is_started_again_and_all_of_them_end_with_the_desk(desk):
    first = opened(desk)["url"]
    (it,) = desk.app.canvases._open.values()
    it.proc.kill()
    it.proc.wait(10)
    assert opened(desk)["url"] != first and not it.out.exists()
    (it,) = desk.app.canvases._open.values()
    desk.app.canvases.stop()
    assert it.proc.poll() is not None and not it.out.exists()


def test_the_one_looked_at_longest_ago_makes_room_unless_its_video_is_being_made(tmp_path, monkeypatch):
    monkeypatch.setattr(blockout3d, "MOST", 2)
    now = {"width": 1280, "height": 720, "fps": 24, "shots": [{"id": "a", "name": "a", "frames": 24, "lens": 35}], "song": None, "grid": None, "cast": []}
    C = blockout3d.Canvases()
    try:
        a = C.open(tmp_path, "a", now, {"http://127.0.0.1:8770"})
        b = C.open(tmp_path, "b", now, {"http://127.0.0.1:8770"})
        with a.making:
            C.open(tmp_path, "c", now, {"http://127.0.0.1:8770"})
        assert a.runs() and not b.runs()
    finally:
        C.stop()


def test_without_node_the_page_says_so_and_a_scene_with_no_times_says_what_it_needs(desk, monkeypatch):
    monkeypatch.setattr(blockout3d, "node", lambda: None)
    body = press(desk, OPEN, {"scene": "s01"})[1]
    assert body["url"] is None and "Node is not on this PC" in body["why"]
    assert fp.main(["scene", str(desk.alpha), "add", "s02", "--name", "Two"]) in (0, None)
    body = press(desk, OPEN, {"scene": "s02"})[1]
    assert body["url"] is None and body["shots"] == 0 and "lengths" in body["why"]


def test_an_export_with_no_page_open_says_so_and_leaves_nothing(desk):
    opened(desk)
    status, body, _ = press(desk, EXPORT, {"scene": "s01"})
    assert status == 400 and "is not open" in body["error"]
    assert [f.name for f in (desk.alpha / "blockout/s01").iterdir()] == ["guide_v001.mp4"]


def canvas(d) -> blockout3d.Canvas:
    (it,) = d.app.canvases._open.values()
    return it


def asks(it: blockout3d.Canvas, path: str, body: dict | None = None) -> tuple[int, dict]:
    """The canvas asked as its own page asks it."""
    c = http.client.HTTPConnection("127.0.0.1", it.port, timeout=10)
    try:
        c.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body), {"Content-Type": "application/json"})
        r = c.getresponse()
        return r.status, json.loads(r.read())
    finally:
        c.close()


def test_a_scene_file_that_cannot_be_read_is_left_as_it_is(desk):
    f = desk.alpha / "blockout3d/s01/scene.json"
    touch(f, b'{"meta": {"name": "cut o')
    body = press(desk, OPEN, {"scene": "s01"})[1]
    assert body["url"] is None and "left as it is: blockout3d/s01/scene.json" in body["why"]
    assert f.read_bytes() == b'{"meta": {"name": "cut o'
    f.unlink()
    assert lengths(scene(desk)) == [2, 3] if opened(desk) else False


def test_a_page_that_is_left_ends_its_export_at_once(desk):
    opened(desk)
    page = http.client.HTTPConnection("127.0.0.1", canvas(desk).port, timeout=20)
    page.request("GET", "/api/events?client=c1")
    events, got = page.getresponse(), []
    run = threading.Thread(target=lambda: got.append(press(desk, EXPORT, {"scene": "s01"})))
    run.start()
    while events.readline() != b"event: rpc\n":  # the page is asked for the video
        pass
    events.close()
    page.close()
    run.join(15)
    assert got and got[0][0] == 400 and "was left before" in got[0][1]["error"]
    assert not canvas(desk).making.locked()


@pytest.mark.skipif(os.name != "nt", reason="only Windows keeps a file that is open from being replaced")
def test_a_change_that_cannot_be_saved_is_not_made(desk):
    opened(desk)
    it, box = canvas(desk), {"ops": [{"op": "add", "type": "box", "name": "Crate"}], "source": "ui"}
    with open(desk.alpha / "blockout3d/s01/scene.json", "rb"):
        status, body = asks(it, "/api/op", box)
    assert status == 500 and body["error"] == "The scene could not be saved, so nothing was changed. Try again."
    assert "Crate" not in json.dumps(asks(it, "/api/doc")[1]) and "Crate" not in json.dumps(scene(desk))
    assert asks(it, "/api/op", box)[0] == 200
    assert [o["name"] for o in scene(desk)["objects"]].count("Crate") == 1


def test_what_the_canvas_stumbles_over_is_in_the_log_and_not_on_the_page(desk, caplog):
    opened(desk)
    it = canvas(desk)
    got = it.ask("/api/barsheet", {"shots": None}, 10)
    assert got == {"ok": False, "error": "That did not work. The server log has the reason."}
    end = time.monotonic() + 5
    while "TypeError" not in caplog.text and time.monotonic() < end:
        time.sleep(0.05)
    assert "TypeError" in caplog.text


def test_a_slow_start_keeps_no_other_scene_waiting(tmp_path, monkeypatch):
    go, begun = threading.Event(), threading.Event()

    class Slow:
        def __init__(self, scene, desks):
            self.used, self.making, self.stopped = 0, threading.Lock(), False
            if scene.parent.name == "slow":
                begun.set()
                go.wait(10)

        runs, tell = lambda self: True, lambda self, now: None

        def stop(self):
            self.stopped = True

    monkeypatch.setattr(blockout3d, "Canvas", Slow)
    C, got = blockout3d.Canvases(), []
    first = threading.Thread(target=lambda: got.append(C.open(tmp_path, "slow", {}, set())))
    first.start()
    assert begun.wait(5)
    C.open(tmp_path, "quick", {}, set())  # would stand here until the slow one is up
    go.set()
    first.join(5)
    assert len(got) == 1 and len(C._open) == 2


def test_a_node_that_was_too_old_is_asked_again(monkeypatch):
    said = iter([18, None, 22])
    monkeypatch.setattr(blockout3d, "_FIT", set())
    monkeypatch.setattr(blockout3d, "_version", lambda path: next(said))
    assert "needs 20" in blockout3d.why_no_node() and "does not answer" in blockout3d.why_no_node()
    assert blockout3d.why_no_node() is None and blockout3d.why_no_node() is None


def test_two_scenes_do_not_differ_in_the_case_of_their_ids_alone(desk, capsys):
    assert fp.main(["scene", str(desk.alpha), "add", "S01", "--name", "Two"]) not in (0, None)
    assert "is the scene s01 in other letters" in "".join(capsys.readouterr())


def test_an_export_does_not_replace_a_blockout_made_meanwhile(desk, monkeypatch):
    other = desk.alpha / "blockout/s01/guide_v002.mp4"
    draws(monkeypatch, meanwhile=lambda: touch(other, b"from Blender"))
    status, body, _ = press(desk, EXPORT, {"scene": "s01"})
    assert status == 400 and "made meanwhile" in body["error"]
    assert other.read_bytes() == b"from Blender" and len(list(other.parent.iterdir())) == 2


def test_an_export_is_the_next_blockout_and_a_new_take_gets_its_stretch(desk, monkeypatch):
    draws(monkeypatch)
    touch(desk.alpha / "blockout/s01/guide_v004.mp4", b"left by hand")  # a file of a version the ledger does not know is not written over
    status, body, _ = press(desk, EXPORT, {"scene": "s01"})
    assert status == 200 and body["boxes"] == [], body
    folder = desk.alpha / "blockout/s01"
    assert {f.name for f in folder.iterdir()} == {"guide_v001.mp4", "guide_v004.mp4", "guide_v005.mp4", "guide_labeled_v005.mp4", "cutlist_v005.json", "handoff_v005.md"}
    assert body["watch"]["name"] == "guide_labeled_v005.mp4" and body["blockout"]["file"]["name"] == "guide_v005.mp4"
    is_ = blockout3d.slicer().ffprobe(folder / "guide_v005.mp4")
    assert (is_["nb_read_frames"], is_["audio_streams"]) == (120, 0)
    assert {t["id"]: t["why"] for t in body["takes"]}["j_a"].startswith("It has a prompt")
    # Undo puts the one before it in use again
    assert fp.main(["revert", str(desk.alpha), str(body["undo"])]) in (0, None)
    assert press(desk, OPEN, {"scene": "s01"})[1]["blockout"]["file"]["name"] == "guide_v001.mp4"
    status, body, _ = press(desk, EXPORT, {"scene": "s01"})
    assert status == 200 and body["blockout"]["file"]["name"] == "guide_v006.mp4"
    # a take of the second shot: 72 frames of its own
    assert desk.post("/api/projects/alpha/set", {"op": "job.add", "scene": "s01", "id": "j9", "target": "h3", "shots": ["sh010"], "duration": 3})[0] == 200
    status, res, _ = desk.post("/api/projects/alpha/set", {"op": "job.guide", "scene": "s01", "id": "j9"})
    assert status == 200 and res["change"]["item"] == "job:j9", res
    (job,) = [j for j in desk.ledger()["scenes"][0]["jobs"] if j["id"] == "j9"]
    assert job["clip"]["blockout"] == body["blockout"]["v"]
    assert blockout3d.slicer().ffprobe(desk.alpha / job["clip"]["path"])["nb_read_frames"] == 72
    # taken back: the take has no clip; given again: the file that stands there is used, not made twice
    assert fp.main(["revert", str(desk.alpha), str(res["change"]["n"])]) in (0, None)
    assert not next(j for j in desk.ledger()["scenes"][0]["jobs"] if j["id"] == "j9").get("clip")
    assert desk.post("/api/projects/alpha/set", {"op": "job.guide", "scene": "s01", "id": "j9"})[0] == 200
    assert next(j for j in desk.ledger()["scenes"][0]["jobs"] if j["id"] == "j9")["clip"]["path"] == job["clip"]["path"]


@pytest.mark.parametrize("frames, moves, says", [(100, False, "does not have the frames"), (None, True, "were changed while")])
def test_a_video_that_is_not_the_scenes_is_not_kept(desk, monkeypatch, frames, moves, says):
    longer = lambda: fp.main(["shot", str(desk.alpha), "s01", "set", "sh010", "--length", "4"]) if moves else None  # noqa: E731
    draws(monkeypatch, frames, longer)
    status, body, _ = press(desk, EXPORT, {"scene": "s01"})
    assert status == 400 and says in body["error"], body
    assert [f.name for f in (desk.alpha / "blockout/s01").iterdir()] == ["guide_v001.mp4"]
    assert len(desk.ledger()["scenes"][0]["artifacts"]["blockout"]["versions"]) == 1


def told(d) -> list[dict]:
    """The 3D models the canvas is told of when the page looks."""
    return d.app.blockout3d_scene("alpha", {"scene": "s01"})[3]["models"]


def test_the_canvas_is_told_of_the_worlds_models_whose_file_is_there(desk):
    assert told(desk) == []
    p = str(desk.alpha)
    files = [touch(desk.alpha / f"refs/{n}", glb((s, 1, 1))) for n, s in (("crane.GLB", 1), ("tree.glb", 2), ("gone.glb", 3))]
    outside = touch(desk.tmp / "tram.glb", glb((4, 1, 1)))
    ids = []
    for f, more in ((files[0], ["--name", "The crane"]), (files[1], []), (files[2], []), (outside, [])):
        assert fp.main(["ref", p, "add", str(f), *more]) in (0, None)
        ids.append(desk.ledger()["library"][-1]["id"])
    assert fp.main(["ref", p, "want", "--kind", "model", "--about", "not here yet"]) in (0, None)
    files[2].unlink()
    row = lambda rid, name, f: {"id": rid, "file": f"{rid}.glb", "name": name, "v": hashlib.sha1(f.read_bytes()).hexdigest()[:8], "path": str(f)}  # noqa: E731
    want = [row(ids[0], "The crane", files[0]), row(ids[1], "tree", files[1]), row(ids[3], "tram", outside)]
    got = told(desk)
    assert [{**x, "path": None} for x in got] == [{**x, "path": None} for x in want] and all(os.path.samefile(a["path"], b["path"]) and os.path.isabs(a["path"]) for a, b in zip(got, want))
    files[1].write_bytes(glb((2, 9, 1)))  # written over outside the desk: the canvas loads it anew
    assert told(desk)[1]["v"] == row(ids[1], "tree", files[1])["v"] != want[1]["v"]


def test_an_export_names_the_models_drawn_as_boxes_and_one_added_meanwhile_does_not_stop_it(desk, monkeypatch):
    f = touch(desk.alpha / "refs/crane.glb", glb())
    draws(monkeypatch, meanwhile=lambda: fp.main(["ref", str(desk.alpha), "add", str(f)]), boxes=["Oak"])
    status, body, _ = press(desk, EXPORT, {"scene": "s01"})
    assert status == 200 and body["boxes"] == ["Oak"], body


def test_why_a_take_cannot_have_its_stretch():
    why = lambda job, listed: blockout3d.why_not_on({"takes": [], **job}, listed)  # noqa: E731
    abc = ["a", "b", "c"]
    assert why({"shots": ["b", "c"]}, abc) is None and why({"shots": ["c", "b"]}, abc) is None
    assert "names no shots" in why({"shots": []}, abc) and "does not have all" in why({"shots": ["z"]}, abc)
    assert "follow one another" in why({"shots": ["a", "c"]}, abc) and "already" in why({"shots": ["a"], "takes": [{"n": 1}]}, abc)


# ----------------------------------------------------------------------------- a new take from one that has a prompt or versions
def set_(d, body: dict) -> tuple[int, dict]:
    return d.post("/api/projects/alpha/set", body)[:2]


def takes_of(d) -> dict:
    return {jb["id"]: jb for jb in d.ledger()["scenes"][0]["jobs"]}


@pytest.fixture
def filmed(desk, monkeypatch):
    """j_a has a prompt, versions, a picture and settings, and its clip of v1; the blockout in use is a later one."""
    p = str(desk.alpha)
    rid = next(x["id"] for x in desk.ledger()["library"] if x["path"] == "refs/bronson.png")
    assert fp.main(["job", p, "s01", "ref", "j_a", "add", rid, "--role", "character"]) in (0, None)
    f = desk.alpha / "production.json"
    held = json.loads(f.read_text(encoding="utf-8"))
    held["scenes"][0]["jobs"][0]["target"] = "seedance"  # it named its route alone
    f.write_text(json.dumps(held), encoding="utf-8")
    assert fp.main(["job", p, "s01", "set", "j_a", "--quality", "720p", "--sound", "off", "--name", "The door"]) in (0, None)
    draws(monkeypatch)
    assert press(desk, EXPORT, {"scene": "s01"})[0] == 200
    return desk


def test_a_new_take_from_one_has_its_words_and_settings_and_its_clip_of_the_blockout_in_use(filmed):
    d, was = filmed, filmed.ledger()
    old = takes_of(d)["j_a"]
    files = {f for f in d.alpha.rglob("*") if f.is_file()}
    (row,) = [t for t in press(d, OPEN, {"scene": "s01"})[1]["takes"] if t["id"] == "j_a"]
    assert row["anew"] and row["why"].startswith("It has a prompt")
    sound = fp.main(["verify", str(d.alpha)])
    status, res = set_(d, {"op": "job.anew", "scene": "s01", "id": "j_a"})
    assert status == 200, res
    new_id = res["change"]["item"].removeprefix("job:")
    assert fp.main(["verify", str(d.alpha)]) == sound  # the ledger with it is as good as before
    now = takes_of(d)
    new, v = now[new_id], press(d, OPEN, {"scene": "s01"})[1]["blockout"]["v"]
    assert now["j_a"] == old and new_id != "j_a"  # the old one stays, with its versions and what they cost
    assert new["takes"] == [] and {k: new.get(k) for k in ("shots", "target", "refs", "duration_s", "route", "quality", "sound")} == {
        k: old.get(k) for k in ("shots", "target", "refs", "duration_s", "route", "quality", "sound")} and new["refs"] and new["sound"] is False
    entry = new["prompt"]["versions"][-1]
    assert (d.alpha / entry["path"]).read_text(encoding="utf-8") == "A door opens.\n" and entry["path"].startswith(f"jobs/{new_id}/")
    assert new["clip"]["blockout"] == v != "v1" and new["inputs"]["video"] == new["clip"]["path"]
    assert new["clip"]["path"].startswith(f"jobs/{new_id}/") and blockout3d.slicer().ffprobe(d.alpha / new["clip"]["path"])["nb_read_frames"] == 72
    assert (d.alpha / new["clip"]["path"]).with_name("jobs.json").is_file()
    # its shots are the new one's from now on
    assert [t["id"] for t in press(d, OPEN, {"scene": "s01"})[1]["takes"]].count("j_a") == 0
    # one Undo takes all of it back, and no file of before is touched
    assert res["change"]["n"] and fp.main(["revert", str(d.alpha), str(res["change"]["n"])]) in (0, None)
    assert takes_of(d) == {jb["id"]: jb for jb in was["scenes"][0]["jobs"]} and all(f.is_file() for f in files)


def test_a_new_take_says_that_its_prompt_is_from_the_earlier_blockout_until_it_is_written_again(filmed):
    d = filmed
    status, res = set_(d, {"op": "job.anew", "scene": "s01", "id": "j_a"})
    jid = res["change"]["item"].removeprefix("job:")
    v = takes_of(d)[jid]["clip"]["blockout"]
    said = f"The prompt was written for blockout v1, and the guide clip is of {v}"
    late = lambda: [x["text"] for x in d.app.affected_list("alpha", fresh=True) if x["item"] == f"job:{jid}" and x["kind"] == "older-than"]  # noqa: E731

    def before() -> list[str]:
        L = fp.Ledger(str(d.alpha)).load()
        sc = L.data["scenes"][0]
        return [x for x in fp.missing_before(L, sc, next(jb for jb in sc["jobs"] if jb["id"] == jid)) if "was written" in x]

    assert status == 200 and [x for x in res["lines"] if x.startswith(f"notice: {said}")]  # over the bar, after the save
    assert late() and late()[0].endswith("the blockout") and before()[0].startswith(said)  # and on its page, as long as it holds
    # a copy of it, and a new take from it, know it too
    status, again = set_(d, {"op": "job.anew", "scene": "s01", "id": jid})
    assert status == 200 and [x for x in again["lines"] if x.startswith(f"notice: {said}")]
    assert set_(d, {"op": "job.remove", "scene": "s01", "id": again["change"]["item"].removeprefix("job:")})[0] == 200
    assert set_(d, {"op": "text.new", "scope": jid, "kind": "prompt", "text": "A door opens slowly."})[0] == 200
    assert not late() and not before()
    # the first words in use again: they are still the earlier blockout's; kept as right on the director's word, they are not
    assert fp.main(["review", str(d.alpha), jid, "prompt", "v1", "use"]) in (0, None)
    assert late() and before()
    assert fp.main(["still-right", str(d.alpha), f"job:{jid}"]) in (0, None)
    assert not late() and not before()


def test_a_new_take_is_not_made_when_its_shots_are_not_in_the_blockout_or_the_clip_cannot_be_cut(filmed, monkeypatch):
    d = filmed
    p = str(d.alpha)
    assert fp.main(["shot", p, "s01", "add", "sh020", "--range", "5", "7"]) in (0, None)
    assert fp.main(["job", p, "s01", "add", "j7", "--shots", "sh010,sh020", "--duration", "5", "--target", "h3"]) in (0, None)
    assert set_(d, {"op": "text.new", "scope": "j7", "kind": "prompt", "text": "Two shots."})[0] == 200
    there = lambda: (d.ledger(), {f for f in (d.alpha / "jobs").rglob("*")})  # noqa: E731
    was = there()
    assert set_(d, {"op": "job.anew", "scene": "s01", "id": "j7"}) == (400, {"error": "The blockout does not have all of its shots."})
    jobs = {jb["id"]: jb["anew"] for jb in d.get("/api/projects/alpha/takes")[1]["jobs"]}
    assert jobs["j_a"]["why"] == "" and jobs["j7"]["why"] == "The blockout does not have all of its shots."
    assert there() == was

    def broken(*a, **k):
        raise OSError("disk gone at C:/secret")
    with monkeypatch.context() as m:
        m.setattr(blockout3d.slicer(), "slice_guide", broken)
        status, res = set_(d, {"op": "job.anew", "scene": "s01", "id": "j_a"})
    assert status == 400 and "could not be cut" in res["error"] and "secret" not in json.dumps(res) and there() == was


def test_a_new_take_that_cannot_be_saved_leaves_no_file(filmed, monkeypatch, capsys):
    d = filmed
    cut = touch(d.tmp / "guide_v002/guide_v002_job01.mp4", b"clip")
    was = {f for f in (d.alpha / "jobs").rglob("*")}
    monkeypatch.setattr(fp.Ledger, "save", lambda *a, **k: (_ for _ in ()).throw(OSError("full")))
    assert fp.main(["job", str(d.alpha), "s01", "copy", "j_a", "--clip", str(cut), "--blockout", "v1"]) == 1
    assert "nothing was copied" in "".join(capsys.readouterr()) and {f for f in (d.alpha / "jobs").rglob("*")} == was


def test_a_job_json_written_by_hand_names_the_new_clip(filmed):
    d = filmed
    f = d.alpha / "jobs/j_a/job.json"
    f.write_text(json.dumps({"model": "m", "inputs": {"prompt_file": "prompt.txt", "reference_videos": ["clip.mp4"]}}), encoding="utf-8")
    status, res = set_(d, {"op": "job.anew", "scene": "s01", "id": "j_a"})
    assert status == 200, res
    new = takes_of(d)[res["change"]["item"].removeprefix("job:")]
    home = d.alpha / "jobs" / new["id"]
    (named,) = json.loads((home / "job.json").read_text(encoding="utf-8"))["inputs"]["reference_videos"]
    assert (home / named).resolve() == (d.alpha / new["clip"]["path"]).resolve()
