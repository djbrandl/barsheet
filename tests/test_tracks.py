"""A take that follows a clip: the clip itself, or its depth, skeleton or motion track. What its prompt says of it (core/tracks.py), fp job track, and the desk that makes a
track and gives it to a take (desk/track_runs.py). ComfyUI's Python is stood in for: what it runs, track_make.py, needs a graphics card."""
from __future__ import annotations

import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
from test_film_desk import Desk
from test_targets import add_job, build, comp, fp, has, load, touch

import track_runs
from film_production import prompt_lint
from film_production.core import kinds, tracks
from film_production.core.paid import PAID

HW, MAGI, SEED = PAID["happywan"], PAID["magi"], PAID["seedance"]
ON = dict(happywan=dict(target="happywan", route="happywan", h3=None), seedance=dict(target="seedance", route="fal-seedance", h3=None))


# --------------------------------------------------------------------------- the words
@pytest.mark.parametrize("kind", kinds.TRACKS)
@pytest.mark.parametrize("m", [HW, MAGI, SEED], ids=lambda m: m.id)
def test_every_kind_is_said_with_whose_motion_it_is_and_what_not_to_copy(kind, m):
    said = tracks.lines(kind, m, 1, "Mia", 2)
    assert m.file_name("video", 1) in said and f"Mia, shown in {m.file_name('image', 2)}" in said and "Follow " in said and "Take nothing" in said
    assert "{" not in said and "None" not in tracks.lines(kind, m, 1)
    assert not prompt_lint.GREY_RE.search(said) or m.timed  # Seedance's check refuses a grey figure


def test_the_words_stand_behind_the_pictures_and_in_place_of_what_was_said_of_the_video():
    words = tracks.lines("depth", HW, 1, "Mia", 1)
    text = "Image 1 is Mia: keep her face.\n\nA 5-second film.\n\n0-5s: Mia dances."
    new, too = tracks.put(text, words, HW, 1)
    assert new.split("\n\n") == ["Image 1 is Mia: keep her face.", words, "A 5-second film.", "0-5s: Mia dances."] and not too
    other = tracks.lines("skeleton", HW, 1, "Mia", 1)
    assert tracks.put(new, other, HW, 1) == (new.replace(words, other), False)
    assert tracks.put(new, words, HW, 1)[0] == new
    assert tracks.put("0-5s: as in Video 1.", words, HW, 1) == (f"{words}\n\n0-5s: as in Video 1.", True)
    assert tracks.put("Video 10 is a door.", words, HW, 1)[0].startswith("Video 10 is a door.\n\nVideo 1 is a depth map")  # another video's line stays


def test_only_the_sentences_that_say_what_the_video_is_go():
    words = tracks.lines("depth", HW, 1, "Mia", 1)
    put = lambda t: tracks.put(t, words, HW, 1)  # noqa: E731
    assert put("Video 1 is the blockout: follow its path. Image 1 is Mia: keep her red coat.\n\n0-5s: x") == (f"{words} Image 1 is Mia: keep her red coat.\n\n0-5s: x", False)
    assert put("Image 1 is Mia. The green block in Video 1 is Mia. Follow its path. Take nothing of how Video 1 looks. She dances.") == (f"Image 1 is Mia. {words} She dances.", False)
    for kind in kinds.TRACKS:  # our own go whole, in the middle of a line too
        assert put(f"Image 1 is Mia. {tracks.lines(kind, HW, 1, 'Mia', 1)} She dances.") == (f"Image 1 is Mia. {words} She dances.", False)
    for t in ("0s-5s: x\nVideo 1 is a door.", "Shot 1 | 0-5 seconds | A\nVideo 1 is a door.", "Video 1's camera pushes in as she turns.", "Image 1 is Mia, as in Video 1. She runs."):
        assert t in put(t)[0].replace(f"{words}\n\n", "").replace(f"\n\n{words}", "") and put(t)[1]  # the director's words stay, and it is said


def test_seedance_gets_an_entry_of_its_own_kind_and_no_word_of_a_blockout():
    words = tracks.lines("depth", SEED, 1, "Mia", 1)
    text = "## Subject\nReference asset definitions - use these exact labels throughout the generation:\n- `image_1`: Mia\n- `video_1`: the 5-second 3D blockout video\n\n## Action\nx\n\n## Camera\nx"
    new, _ = tracks.put(text, words, SEED, 1)
    assert "blockout" not in new and new.split("\n")[3] == words
    asks = lambda **k: " ".join(prompt_lint.lint(new, 1, 1, 0, 5, **k)["failures"])  # noqa: E731
    assert "3D blockout video" in asks() and "3D blockout video" not in asks(track="depth") and "'Blockout fidelity and timing'" not in asks(track="depth")
    assert "is no blockout" in " ".join(prompt_lint.lint(text, 1, 1, 0, 5, track="depth")["failures"])


# --------------------------------------------------------------------------- the ledger
@pytest.fixture
def world(tmp_path):
    p = build(tmp_path)
    assert fp.main(["cast", str(p), "add", "Mia"]) in (0, None)
    assert fp.main(["ref", str(p), "set", "r002", "--cast", "Mia"]) in (0, None)
    touch(p / "tracks/r005_depth.mp4", b"depth")
    touch(p / "tracks/r005_skeleton.mp4", b"skeleton")
    return p


def track(p, jid, kind="depth", *more, seconds="8"):
    return fp.main(["job", str(p), "s01", "track", jid, str(p / f"tracks/r005_{kind}.mp4"), "--track", kind, "--of", "r005", "--start", "3", "--duration", seconds, *more])


def job(p, jid):
    return next(j for j in load(p)["scenes"][0]["jobs"] if j["id"] == jid)


def words_of(p, jid):
    L = fp.Ledger(str(p)).load()
    return fp.prompt_text(L, next(j for j in L.data["scenes"][0]["jobs"] if j["id"] == jid))[0]


def test_a_take_follows_one_track_and_its_prompt_and_length_say_so(world):
    add_job(world, "j1", **ON["happywan"], refs=[("r001", "location"), ("r002", "character")], clip=False)
    assert track(world, "j1", "depth", "--who", "Mia") in (0, None)
    jb, entry = job(world, "j1"), load(world)["library"][-1]
    assert entry["track"] == {"kind": "depth", "of": "r005", "start": 3, "seconds": 8} and entry["about"] == "Depth of r005, 3 to 11 s"
    assert jb["duration_s"] == 8 and jb["refs"][-1] == {"ref": entry["id"], "role": "guide", "at_s": None, "who": "Mia"}
    assert jb["prompt"]["current"] == "v2" and "Mia, shown in Image 2" in words_of(world, "j1") and words_of(world, "j1").endswith("A door opens.\n")
    spec = comp(world, "j1")[0]["job_json"]["spec"]
    assert spec["track"] == "depth" and spec["inputs"]["duration"] == 8 and [Path(x).name for x in spec["inputs"]["reference_videos"]] == ["r005_depth.mp4"]
    brief = fp.model.World(fp, fp.Ledger(str(world)).load()).job("j1").to_prompt()
    assert tracks.lines("depth", HW, 1, "Mia", 2) in brief and "do not tell the moves again" in brief
    # another one takes its place, in the prompt too
    assert track(world, "j1", "skeleton", "--who", "Mia") in (0, None)
    assert [r["ref"] for r in job(world, "j1")["refs"] if r["role"] == "guide"] == [load(world)["library"][-1]["id"]]
    assert "depth map" not in words_of(world, "j1") and "drawn skeleton" in words_of(world, "j1")
    # and undone, the take is as it was
    for n in [x["n"] for x in fp.history(load(world))][:2]:
        assert fp.main(["revert", str(world), str(n)]) in (0, None)
    assert job(world, "j1")["duration_s"] == 5 and job(world, "j1")["prompt"]["current"] == "v1" and len(job(world, "j1")["refs"]) == 2


def test_a_take_made_for_a_blockout_stays_and_a_copy_follows_the_clip(world, capsys):
    add_job(world, "j1", **ON["happywan"], refs=[("r002", "character")])
    was = job(world, "j1")
    assert was["clip"]["blockout"] == "v1"
    assert track(world, "j1") in (0, None)
    assert job(world, "j1") == was
    new = load(world)["scenes"][0]["jobs"][-1]
    assert new["id"] != "j1" and "clip" not in new and new["duration_s"] == 8 and new["refs"][-1]["role"] == "guide"
    assert "Video 1 is a depth map" in words_of(world, new["id"]) and "added as a copy of j1" in capsys.readouterr().out
    assert not has(comp(world, new["id"])[1], "guide video")


def other_video(p, jid="j1"):
    door = p / f"refs/{jid}_door.mp4"
    touch(door, jid.encode())
    assert fp.main(["ref", str(p), "add", str(door)]) in (0, None)
    rid = load(p)["library"][-1]["id"]
    assert fp.main(["job", str(p), "s01", "ref", jid, "add", rid, "--role", "guide"]) in (0, None)


def sent(p, jid):
    return [Path(x).name for x in comp(p, jid)[0]["job_json"]["spec"]["inputs"]["reference_videos"]]


def test_the_other_videos_keep_their_numbers(world):
    add_job(world, "j1", **ON["happywan"], clip=False)
    track(world, "j1")
    other_video(world)
    track(world, "j1", "skeleton")
    assert sent(world, "j1") == ["r005_skeleton.mp4", "j1_door.mp4"] and "Video 1 is a drawn skeleton" in words_of(world, "j1")
    add_job(world, "j2", **ON["seedance"])
    other_video(world, "j2")
    track(world, "j2")
    new = load(world)["scenes"][0]["jobs"][-1]["id"]
    assert sent(world, new) == ["r005_depth.mp4", "j2_door.mp4"] and comp(world, new)[0]["job_json"]["spec"]["track"] == "depth"
    add_job(world, "j9", **ON["happywan"], clip=False)  # nothing before it: the video that was there stays Video 1
    other_video(world, "j9")
    track(world, "j9")
    assert sent(world, "j9") == ["j9_door.mp4", "r005_depth.mp4"] and "Video 2 is a depth map" in words_of(world, "j9")


def test_a_blockout_takes_the_place_of_the_clip(world, capsys):
    add_job(world, "j0", **ON["happywan"])
    clip = job(world, "j0")["clip"]["path"]
    add_job(world, "j1", **ON["happywan"], clip=False)
    track(world, "j1")
    capsys.readouterr()
    assert fp.main(["job", str(world), "s01", "copy", "j1", "--clip", str(world / clip), "--blockout", "v1"]) in (0, None), capsys.readouterr().err
    new = load(world)["scenes"][0]["jobs"][-1]
    assert not [r for r in new["refs"] if r["role"] == "guide"] and "written for a clip that the take followed" in capsys.readouterr().out
    assert [r for r in job(world, "j1")["refs"] if r["role"] == "guide"]


def test_a_blockout_without_a_prompt_gives_way_in_place(world):
    add_job(world, "j1", **ON["happywan"], prompt=False)
    assert track(world, "j1") in (0, None)
    assert "clip" not in job(world, "j1") and job(world, "j1")["inputs"]["video"] is None and len(load(world)["scenes"][0]["jobs"]) == 1


@pytest.mark.parametrize("target, seconds, says", [("h3", "8", "follows no video"), ("happywan", "7.5", "whole seconds"), ("happywan", "50", "seconds")])
def test_what_a_model_cannot_follow_is_said(world, capsys, target, seconds, says):
    add_job(world, "j1", **ON.get(target, {}), clip=False)
    was = load(world)
    assert track(world, "j1", seconds=seconds) == 1
    assert says in capsys.readouterr().err and load(world) == was


def test_only_the_director_has_a_take_follow_a_clip(world, monkeypatch, capsys):
    add_job(world, "j1", **ON["happywan"], clip=False)
    monkeypatch.setenv(fp.PANEL_MARK, "1")
    assert track(world, "j1") and "follow a clip" in capsys.readouterr().err


# --------------------------------------------------------------------------- the desk
@pytest.fixture
def desk(tmp_path, monkeypatch):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg is not on this PC")
    d = Desk(tmp_path)
    clip = d.alpha / "refs/dance.mp4"
    clip.parent.mkdir(exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=405x721:rate=30:duration=6", "-c:v", "libx264", "-pix_fmt", "yuv444p", str(clip)], check=True, timeout=60)
    assert fp.main(["ref", str(d.alpha), "add", str(clip)]) in (0, None)
    d.clip = d.ledger()["library"][-1]["id"]
    tool = touch(tmp_path / "maker.py", "import shutil, sys\nprint('progress 0.5', flush=True)\n"
                 "if 'skeleton' in sys.argv: print('NO: Nobody is in it.'); sys.exit(3)\nif 'motion' in sys.argv: raise SystemExit('C:/secret/path broke')\nshutil.copy(sys.argv[1], sys.argv[2])\n")
    monkeypatch.setattr(track_runs, "TOOL", tool)
    monkeypatch.setattr(track_runs, "why_not", lambda kind: None)
    monkeypatch.setattr(track_runs.settings, "comfy_python", lambda: Path(sys.executable))
    yield d
    d.close()


def ask(d, kind="depth", act=None, **more):
    return d.post("/api/projects/alpha/track", {"clip": d.clip, "kind": kind, "start": 1, "seconds": 4, **more, **({"act": act} if act else {})}, headers={"Sec-Fetch-Site": "same-origin"})[:2]


def made(d, kind="depth", **more):
    assert ask(d, kind, "make", **more)[0] == 200
    for _ in range(200):
        status, it = ask(d, kind, **more)
        assert status == 200, it
        if it["state"] != "making":
            return it
        time.sleep(0.05)
    raise AssertionError("it is never done")


def test_a_track_is_made_watched_and_given_to_a_take(desk):
    assert ask(desk)[1]["state"] == "none" and abs(ask(desk)[1]["length"] - 6) < 0.1
    give = lambda: desk.post("/api/projects/alpha/set", {"op": "job.track", "scene": "s01", "id": "j9", "clip": desk.clip, "kind": "depth", "start": 1, "seconds": 4})[:2]  # noqa: E731
    assert desk.post("/api/projects/alpha/set", {"op": "job.add", "scene": "s01", "id": "j9", "target": "happywan", "shots": [], "duration": 5})[0] == 200
    assert give()[0] == 400  # not before it is there
    it = made(desk)
    assert it["state"] == "ready" and it["file"]["exists"] and it["raw"]["exists"]
    got = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v", "-show_entries", "stream=width,height,nb_read_frames,r_frame_rate", "-of", "csv=p=0", str(desk.alpha / it["raw"]["path"])],
                         capture_output=True, text=True, check=True).stdout.strip()
    assert got == "404,720,24/1,96" or got.startswith("404,") and got.endswith("24/1,96"), got
    status, res = give()
    assert status == 200 and res["change"]["item"] == "job:j9", res
    jobs = desk.get("/api/projects/alpha/takes")[1]["jobs"]
    j9 = next(j for j in jobs if j["id"] == "j9")
    assert j9["duration_s"] == 4 and j9["follows"]["track"]["kind"] == "depth" and j9["guide"]["name"].endswith("_depth.mp4")
    assert j9["reference"]["file"]["path"] == it["raw"]["path"] and (j9["reference"]["clip"], j9["reference"]["whole"]) == (desk.clip, True)  # watched beside the clip itself
    assert all(j["reference"] is None for j in jobs if j["id"] != "j9")


def test_what_cannot_be_made_is_said_in_words_and_never_as_the_tool_said_it(desk):
    assert made(desk, "skeleton")["why"] == "Nobody is in it."
    it = made(desk, "motion")
    assert it["state"] == "failed" and it["why"] == track_runs.FAILED
    assert ask(desk, start=4)[0] == 400 and ask(desk, caption="16-8")[0] == 400
    assert made(desk, "raw")["state"] == "ready"
    assert not [f for f in (desk.alpha / "tracks").iterdir() if "raw" not in f.name]


def test_a_stretch_the_picture_does_not_have_is_no_track(desk):
    clip = desk.alpha / "refs/short.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=24:duration=3", "-f", "lavfi", "-i", "sine=duration=10", "-c:v", "libx264", "-c:a", "aac", str(clip)], check=True, timeout=60)
    fp.main(["ref", str(desk.alpha), "add", str(clip)])
    rid = desk.ledger()["library"][-1]["id"]
    status, it = ask(desk, clip=rid, start=1, seconds=4)
    assert status == 400 and "3.0 s long" in it["error"]
    assert made(desk, "raw", clip=rid, start=1, seconds=2)["state"] == "ready"


def test_a_stop_leaves_nothing_and_another_waits(desk, monkeypatch, tmp_path):
    monkeypatch.setattr(track_runs, "TOOL", touch(tmp_path / "slow.py", "import time\nprint('progress 0.1', flush=True)\ntime.sleep(60)\n"))
    assert ask(desk, act="make")[1]["state"] == "making"
    assert ask(desk, "motion", "make")[0] == 400 and ask(desk, "motion")[1]["busy"]
    assert ask(desk, "motion", act="stop")[1]["state"] == "none" and not ask(desk)[1]["busy"]  # also from a page that shows another one


def test_what_a_pc_lacks_is_named(monkeypatch, tmp_path):
    monkeypatch.setattr(track_runs.shutil, "which", lambda x: x)
    monkeypatch.setattr(track_runs.settings, "comfy_home", lambda: None)
    assert track_runs.why_not("raw") is None and "Tools and keys" in track_runs.why_not("motion")
    monkeypatch.setattr(track_runs.settings, "comfy_home", lambda: tmp_path)
    monkeypatch.setattr(track_runs.settings, "comfy_python", lambda: tmp_path / "python.exe")
    assert track_runs.why_not("motion") is None and "Depth Anything V2 Large" in track_runs.why_not("depth") and "yolo11m-pose.pt" in track_runs.why_not("skeleton")
