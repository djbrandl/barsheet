"""One part of a chained H3 take made again (E61): the parts a long take keeps, the graph of the new part, the joins and their frame count, which
version it starts from and what stands against it, the runner, and the press on the desk. A stand-in ComfyUI; no GPU, no port 8000."""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from standin_h3 import H3Comfy
from test_carry_on import clip
from test_film_desk import SAME, Desk
from test_h3_render import by_title, named, run, ui  # noqa: F401  (ui: a fixture)
from test_targets import CHAIN_TEXT, add_chain, build, fp, load, save, targets, touch

from film_production import colour_hold, h3_render, h3_run

pytestmark = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg is not on this computer")
F, STEP = 90, 90 - 39  # frames of a part, and from one part's start to the next's


def fp_run(*args):
    """(exit code, what it said) of fp."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = fp.main([*map(str, args)])
    return code or 0, out.getvalue()


def frames_of(f):
    np = pytest.importorskip("numpy")
    return [float(x.mean() * 255) for x in colour_hold._frames(np, f, 64, 64, False)]


def grey(tmp, name, level, hz=300):
    """A part of one flat grey, so that every frame of a joined take says which part it is from."""
    import subprocess
    f = tmp / name
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0x{level:02x}{level:02x}{level:02x}:s=64x64:r=24", "-f", "lavfi",
                    "-i", f"sine=f={hz}:r=48000", "-frames:v", str(F), "-t", str(F / 24), "-pix_fmt", "yuv420p", str(f)], check=True)
    return f


# --------------------------------------------------------------------------- the joins
@pytest.mark.parametrize("joins", [None, ["fade"] * 3, ["cut"] * 3, ["fade", "cut", "fade"], ["cut", "fade", "cut"], ["fade", "fade", "cut"], ["cut", "cut", "fade"]])
def test_a_joined_take_has_the_frames_of_a_whole_run_whatever_its_joins(tmp_path, joins):
    levels = [40, 90, 140, 200]
    h3_render.join([grey(tmp_path, f"{i}.mp4", x) for i, x in enumerate(levels)], F, tmp_path / "whole.mp4", joins)
    got = colour_hold.facts(tmp_path / "whole.mp4")
    assert got["frames"] == 4 * F - 3 * 39 and got["fps"] == 24 and abs(got["audio_s"] - got["frames"] / 24) < 0.1
    seen = frames_of(tmp_path / "whole.mp4")
    for i, how in enumerate(joins or ["fade"] * 3, 1):
        one, two, at = levels[i - 1], levels[i], i * STEP
        if how == "cut":
            assert abs(seen[at + 16] - one) < 4 and abs(seen[at + 17] - two) < 4, (i, seen[at + 14:at + 20])
        else:
            assert one + 8 < seen[at + 19] < two - 8 and abs(seen[at + 39] - two) < 4


def test_the_sound_goes_over_within_an_eighth_of_a_second_of_the_cut(tmp_path):
    np = pytest.importorskip("numpy")
    import subprocess
    h3_render.join([grey(tmp_path, "a.mp4", 50, 300), grey(tmp_path, "b.mp4", 150, 3000)], F, tmp_path / "w.mp4", ["cut"])
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(tmp_path / "w.mp4"), "-ac", "1", "-ar", "48000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    x, at = np.frombuffer(raw, np.int16).astype(float), int((STEP + 17) / 24 * 48000)

    def high(a, b):  # how much of the sound is the second part's
        s = np.abs(np.fft.rfft(x[at + int(a * 48000):at + int(b * 48000)]))
        f = np.fft.rfftfreq(int(b * 48000) - int(a * 48000), 1 / 48000)
        return s[f > 1500].sum() / s.sum()
    assert high(-0.3, -0.1) < 0.1 and high(0.1, 0.3) > 0.9


# --------------------------------------------------------------------------- the renderer
def spec_of(ui, n=3, seeds=None):
    spec = {"width": 64, "height": 64, "frames_per_scene": F, "steps": 20, "header": "One man, one take.", "footer": "No music.",
            "scenes": [{"panel": str(ui.tmp / "one.png"), "seed": (seeds or range(1, n + 1))[k - 1], "beat": f"@panel{k} He walks on."} for k in range(1, n + 1)]}
    f = ui.tmp / "spec.json"
    f.write_text(json.dumps(spec), encoding="utf-8")
    return f


def whole(ui, n=3, out="take_1"):
    ui.films = [clip(ui.tmp, f"f{i}.mp4", F).read_bytes() for i in range(n)]
    assert run(ui, "chain", spec_of(ui, n), "--out", ui.tmp / f"{out}.mp4", "--parts", ui.tmp / f"{out}.parts") == 0
    return ui.tmp / f"{out}.parts"


def again(ui, k, kept, out, n=3):
    return run(ui, "chain", spec_of(ui, n), "--out", ui.tmp / f"{out}.mp4", "--parts", ui.tmp / f"{out}.parts", "--again", k, "--kept", kept)


def test_a_whole_run_keeps_its_parts_and_part_after_part_is_made_again(ui, capsys):
    pytest.importorskip("numpy")
    one = whole(ui)
    first = h3_render.read_parts(one)
    assert first["joins"] == ["fade", "fade"] and first["again"] is None and len(first["files"]) == 3
    assert first["take_sha1"] == h3_render.files.sha1(ui.tmp / "take_1.mp4") and sorted(x.name for x in ui.tmp.glob(".*")) == []
    ui.graphs.clear()
    before = one
    for k, joins, out in ((2, ["fade", "cut"], "take_2"), (3, ["fade", "fade"], "take_3"), (2, ["fade", "cut"], "take_4"), (1, ["cut", "cut"], "take_5")):
        was = h3_render.read_parts(before)
        assert again(ui, k, before, out) == 0, capsys.readouterr().out
        got = h3_render.read_parts(ui.tmp / f"{out}.parts")
        assert got["joins"] == joins and got["again"] == k and got["kept"] == before.name
        same = [x["sha1"] == y["sha1"] for x, y in zip(was["parts"], got["parts"])]
        assert all(same[i] for i in range(3) if i != k - 1)
        assert colour_hold.facts(ui.tmp / f"{out}.mp4")["frames"] == 3 * F - 2 * 39
        before = ui.tmp / f"{out}.parts"
    assert len(ui.graphs) == 4 and h3_render.read_parts(one) == first  # one part a run, and the version it started from stays


def test_the_new_part_is_held_at_both_its_ends_by_picture_and_its_end_without_sound(ui):
    one = whole(ui)
    ui.graphs.clear()
    assert again(ui, 2, one, "take_2") == 0 and again(ui, 1, one, "take_3") == 0 and again(ui, 3, one, "take_4") == 0
    mid, first, last = map(by_title, ui.graphs)
    assert mid["Open on Them"]["frame_idx"] == 0 and "audio" in mid["Open on Them"] and mid["Seed"]["noise_seed"] == 2
    assert mid["End on Them"]["frame_idx"] == STEP and STEP % 17 == 0 and "audio" not in mid["End on Them"]
    assert (mid["Its First Frames"]["batch_index"], mid["Its First Frames"]["length"]) == (0, 22) and STEP + 22 == F - 17
    assert named(ui.graphs[0], mid["End on Them"]["image"]) == "Its First Frames"
    kept = h3_render.read_parts(one)["files"]
    assert ui.uploads[mid["Load the Part Before"]["file"]] == kept[0].read_bytes() and ui.uploads[mid["Load the Part After"]["file"]] == kept[2].read_bytes()
    assert "Open on the Panel" in first and "End on Them" in first and "Open on Them" not in first
    assert "Open on Them" in last and "End on Them" not in last
    for graph in ui.graphs:
        for x in graph.values():
            need, may = (ui.offers[x["class_type"]]["input"][k] for k in ("required", "optional"))
            assert set(need) <= {k.split(".")[0] for k in x["inputs"]} <= {*need, *may}, x["_meta"]["title"]


def test_two_parts_either_one(ui):
    one = whole(ui, 2)
    for k, joins in ((1, ["cut"]), (2, ["fade"])):
        assert again(ui, k, one, f"again_{k}", 2) == 0
        assert h3_render.read_parts(ui.tmp / f"again_{k}.parts")["joins"] == joins
        assert colour_hold.facts(ui.tmp / f"again_{k}.mp4")["frames"] == 2 * F - 39


def test_frames_of_a_video_are_never_held_on_the_last_frame(ui):
    t = SimpleNamespace(frames=F)
    for frame, long in ((F - 22, 22), (STEP, 39), (F - 2, 2)):
        with pytest.raises(h3_render.Refused, match="the last of the clip's 90: ComfyUI crashed on that"):
            h3_render.Take.pin(t, "x", frame, image=["1", 0], long=long)
    (ui.tmp / "p.txt").write_text("He sits.", encoding="utf-8")  # a still there is H3's own last picture, and is sent
    assert run(ui, "video", "--prompt-file", ui.tmp / "p.txt", "--out", ui.tmp / "v.mp4", "--anchor", f"{ui.tmp / 'one.png'}@123") == 0
    assert any(n["inputs"].get("frame_idx") == 123 for g in ui.graphs for n in g.values())


@pytest.mark.parametrize("harm, args, why", [
    (lambda d: (d / "part_1.mp4").unlink(), {}, "its part 1 is not there any more"),
    (lambda d: (d / "part_3.mp4").write_bytes(b"mine"), {}, "its part 3 is not the one it was made of: the file changed"),
    (lambda d: (d / "parts.json").write_text("{}"), {}, "the list of its parts does not read"),
    (lambda d: shutil.rmtree(d), {}, "its parts were not kept"),
    (lambda d: None, {"k": 4}, "there is no part 4: the take has 3"),
    (lambda d: None, {"k": 0}, "there is no part 0: the take has 3"),
    (lambda d: None, {"n": 2}, "are 3 of 90 frames, 64x64, and this take is another")])
def test_what_it_cannot_start_from_is_refused_before_anything_is_queued(ui, capsys, harm, args, why):
    one = whole(ui)
    harm(one)
    ui.graphs.clear()
    assert again(ui, args.get("k", 2), one, "take_2", args.get("n", 3)) == 2
    assert why in capsys.readouterr().out and ui.graphs == [] and not (ui.tmp / "take_2.mp4").exists()


def test_a_take_stands_when_its_parts_cannot_be_kept(ui, capsys):
    (ui.tmp / "take_1.parts").mkdir()
    ui.films = [clip(ui.tmp, "f.mp4", F).read_bytes()]
    assert run(ui, "chain", spec_of(ui, 2), "--out", ui.tmp / "take_1.mp4", "--parts", ui.tmp / "take_1.parts") == 0
    assert "parts: not kept" in capsys.readouterr().out and (ui.tmp / "take_1.mp4").exists() and list((ui.tmp / "take_1.parts").iterdir()) == []


# --------------------------------------------------------------------------- the ledger
@pytest.fixture
def world(tmp_path):
    p = build(tmp_path)
    add_chain(p)
    return made(p)


def made(p):
    return SimpleNamespace(p=p, dir=p / "jobs/c1", job=lambda: next(j for j in load(p)["scenes"][0]["jobs"] if j["id"] == "c1"))


def version(w, n, joins=("fade", "fade"), again=None, kept=None):
    """Version n as a run leaves it: the video, its kept parts, its entry with what the package said."""
    p = w.p
    code, out = fp_run("package", p, "c1", "--write")
    assert code == 0, out
    take, d = touch(w.dir / f"take_{n}.mp4", f"video {n}".encode()), w.dir / f"take_{n}.parts"
    d.mkdir()
    rows = [{"file": f"part_{k}.mp4", "sha1": fp.file_sha1(touch(d / f"part_{k}.mp4", f"part {k} of {n}".encode()))} for k in (1, 2, 3)]
    (d / "parts.json").write_text(json.dumps({"width": 64, "height": 64, "frames": 209, "take_sha1": fp.file_sha1(take), "parts": rows, "joins": list(joins),
                                              "again": again, "kept": kept}), encoding="utf-8")
    line = fp.record_take(w.dir, take, usd=0, request_id=f"r{n}", route="h3-local")
    assert f"version c1/{n} registered" in line, line


def rule(w, k, n=None):
    L = fp.Ledger(str(w.p)).load()
    sc = fp.find_scene(L.data, "s01")
    return fp.part_again(L, sc, next(j for j in sc["jobs"] if j["id"] == "c1"), k, n)["n"]


def why_not(w, k, n=None):
    with pytest.raises(fp.UserError) as e:
        rule(w, k, n)
    return str(e.value)


def seeds(w):
    return [x["seed"] for x in w.job()["h3"]["segments"]]


def test_again_gives_the_part_a_new_seed_as_one_change_and_the_version_remembers(world):
    w = world
    version(w, 1)
    code, out = fp_run("job", w.p, "s01", "segment", "c1", "again", 2)
    assert code == 0 and "--part 2 --from 1 --go" in out, out
    now = seeds(w)
    assert (now[0], now[2]) == (1001, 1003) and now[1] != 1002
    version(w, 2, ("fade", "cut"), again=2, kept="take_1.parts")
    assert w.job()["takes"][1]["made_with"]["again"] == {"part": 2, "from": 1} and "again" not in w.job()["takes"][0]["made_with"]
    assert rule(w, 3) == rule(w, 2) == 2 and rule(w, 2, 1) == 1  # version 1 can be named still


def test_undo_of_the_seed_after_the_new_version_is_there_goes_back_to_the_first(world):
    w = world
    version(w, 1)
    fp_run("job", w.p, "s01", "segment", "c1", "again", 2, "--seed", 77)
    n = load(w.p)["log"][-1]["n"]
    version(w, 2, ("fade", "cut"), again=2, kept="take_1.parts")
    code, out = fp_run("revert", w.p, n)
    assert code == 0, out
    assert seeds(w) == [1001, 1002, 1003] and [t["n"] for t in w.job()["takes"]] == [1, 2]
    assert rule(w, 1) == rule(w, 3) == 1  # the version made with the take as it is now, though it is not the newest


@pytest.mark.parametrize("change, k, why", [
    (("segment", "c1", "set", 3, "--seed", 5), 2, "changed since version 1: the seed of part 3. Make part 3 again first, or put its seed back; or generate the take whole"),
    (("segment", "c1", "set", 2, "--panel", "r012"), 2, "the panel of part 2"),
    (("set", "c1", "--steps", 12), 2, "changed since version 1: the steps"),
    (("set", "c1", "--h3-size", "256x512"), 2, "pixel size"),
    (("segment", "c1", "remove", 3), 2, "how many parts it has"),
    (("set", "c1", "--continuity", "none"), 2, "is not made in parts")])
def test_anything_else_that_changed_asks_for_the_whole_take(world, change, k, why):
    version(world, 1)
    code, out = fp_run("job", world.p, "s01", *change)
    assert code == 0, out
    assert why in why_not(world, k)
    was = seeds(world)
    assert fp_run("job", world.p, "s01", "segment", "c1", "again", k)[0] == 1 and seeds(world) == was


def test_a_new_prompt_and_a_panel_painted_over_ask_for_the_whole_take(world):
    version(world, 1)
    was = (world.p / "refs/p3.png").read_bytes()
    touch(world.p / "refs/p3.png", b"painted over")
    assert "the picture of part 3's panel" in why_not(world, 1)
    (world.p / "refs/p3.png").write_bytes(was)
    assert rule(world, 1) == 1
    f = touch(world.p / "words.txt", CHAIN_TEXT.replace("sits down", "lies down"))
    code, out = fp_run("art", world.p, "c1", "prompt", "add", f)
    assert code == 0, out
    assert "the prompt" in why_not(world, 1)


def test_the_files_and_the_numbers_that_cannot_be_right(world):
    assert "take c1 has no video yet: generate it first, whole" in why_not(world, 1)
    version(world, 1)
    assert "no part 4 (take c1 has 3)" in why_not(world, 4) and "no part 0" in why_not(world, 0) and "has no version 9" in why_not(world, 1, 9)
    d = world.dir / "take_1.parts"
    (d / "part_2.mp4").write_bytes(b"mine")
    assert "version 1: its part 2 is not the one it was made of: the file changed. Generate the take once more" in why_not(world, 1)
    (d / "part_2.mp4").unlink()
    assert "its part 2 is not there any more" in why_not(world, 1)
    shutil.rmtree(d)
    assert "made before parts were kept. Generate the take once more, whole" in why_not(world, 1)


def test_parts_of_another_video_are_not_this_versions(world):
    version(world, 1)
    f = world.dir / "take_1.parts/parts.json"
    f.write_text(f.read_text(encoding="utf-8").replace(fp.file_sha1(world.dir / "take_1.mp4"), "0" * 40), encoding="utf-8")
    assert "the parts beside it are another video's" in why_not(world, 1)


def test_an_older_version_serves_where_the_newest_lost_its_parts(world):
    version(world, 1)
    version(world, 2)
    assert rule(world, 1) == 2
    shutil.rmtree(world.dir / "take_2.parts")
    assert rule(world, 1) == 1


def test_the_seed_typed_is_a_new_one(world):
    version(world, 1)
    code, out = fp_run("job", world.p, "s01", "segment", "c1", "again", 1, "--seed", 1001)
    assert code == 1 and "was made with the seed 1001" in out and seeds(world)[0] == 1001
    fp_run("job", world.p, "s01", "segment", "c1", "set", 1, "--seed", 5)  # typed and saved, then pressed
    said = len(load(world.p)["log"])
    code, out = fp_run("job", world.p, "s01", "segment", "c1", "again", 1)
    assert code == 0 and "its seed 5 is new already" in out and seeds(world)[0] == 5 and len(load(world.p)["log"]) == said
    code, out = fp_run("job", world.p, "s01", "set", "c1", "--from", 1)
    assert code == 1 and "only a part that is made again" in out


def test_a_seed_that_any_version_was_made_with_is_not_a_new_one(world):
    version(world, 1)
    assert fp_run("job", world.p, "s01", "segment", "c1", "again", 2, "--seed", 77)[0] == 0
    version(world, 2, joins=("fade", "cut"), again=2, kept="take_1.parts")
    code, out = fp_run("job", world.p, "s01", "segment", "c1", "again", 2, "--from", 1)  # from the first once more: 77 would repeat version 2
    assert code == 0 and "is new already" not in out and seeds(world)[1] not in (1002, 77)
    code, out = fp_run("job", world.p, "s01", "segment", "c1", "again", 2, "--from", 1, "--seed", 77)
    assert code == 1 and "was made with the seed 77" in out


def test_an_archive_of_the_world_holds_the_parts(world):
    from film_production import backups
    version(world, 1)
    held = {rel for rel, _ in backups._tree(world.p, lambda f: False)[0]}
    assert {"jobs/c1/take_1.mp4", *(f"jobs/c1/take_1.parts/{x}" for x in ("parts.json", "part_1.mp4", "part_2.mp4", "part_3.mp4"))} <= held


# --------------------------------------------------------------------------- the runner and the desk
@pytest.fixture
def comfy():
    c = H3Comfy()
    yield c
    c.close()


def test_the_runner_names_the_part_and_the_folder_it_starts_from(world, comfy, capsys):
    version(world, 1)
    assert h3_run.main([str(world.dir), "--part", "2", "--comfy", comfy.url]) == 0
    out = capsys.readouterr().out
    assert f"--parts {world.dir / 'take_2.parts'} --again 2 --kept {world.dir / 'take_1.parts'}" in out
    assert "makes part 2 again and nothing else: the other parts are version 1's" in out and "blocked:" not in out
    assert h3_run.main([str(world.dir), "--part", "9", "--go", "--comfy", comfy.url]) == 3
    assert "part 9 cannot be made again: no part 9" in capsys.readouterr().out and comfy.graphs == []
    assert h3_run.main([str(world.dir), "--from", "1", "--comfy", comfy.url]) != 0


@pytest.fixture
def desk(tmp_path, comfy):
    """A desk whose renders are the real renderer's, on the stand-in ComfyUI, with a chained take of three short parts."""
    pytest.importorskip("numpy")
    tool = tmp_path / "h3.py"
    root = Path(h3_render.__file__).parents[1]
    tool.write_text(f"import runpy, sys\nsys.path.insert(0, {str(root)!r})\nrunpy.run_path({str(Path(h3_render.__file__))!r}, run_name='__main__')\n", encoding="utf-8")
    d = Desk(tmp_path, run_options={"h3_render": str(tool), "comfy": comfy.url})
    (tmp_path / "w").mkdir()
    p = shutil.copytree(build(tmp_path / "w"), d.projects / "chain")
    add_chain(p, width=256, height=512, frames_per_segment=F)
    comfy.films = [clip(tmp_path, "f.mp4", F, size="256x512").read_bytes()]
    w = made(p)
    yield SimpleNamespace(d=d, w=w, comfy=comfy, post=lambda path, body: d.post(f"/api/projects/chain/{path}", body, headers=SAME)[:2],
                          again=lambda: next(j for s in d.get("/api/projects/chain/model")[1]["scenes"] for j in s["jobs"] if j["id"] == "c1")["again"])
    d.close()


def ended(x):
    for _ in range(600):
        run_ = x.d.get("/api/projects/chain/run")[1]["local"]["run"]
        if run_["state"] != "running":
            return run_
        time.sleep(0.1)
    raise AssertionError("the run did not end")


def test_the_press_on_the_desk_from_the_whole_take_to_the_new_version(desk):
    w, segs = desk.w, lambda: seeds(desk.w)
    assert [(x["k"], x["from"]) for x in desk.again()["parts"]] == [(1, None), (2, None), (3, None)]
    assert "has no video yet: generate it first, whole" in desk.again()["parts"][0]["why_not"] and desk.again()["time"] == "no run yet"
    code, no = desk.post("local/prepare", {"job": "c1", "part": 2})
    assert code == 409 and "has no video yet" in no["error"] and segs() == [1001, 1002, 1003]
    code, q = desk.post("local/prepare", {"job": "c1"})
    assert code == 200, q
    assert desk.post("local/start", {"quote": q["quote"], "confirm": "c1"})[0] == 202 and ended(desk)["state"] == "done"
    assert [(x["k"], x["from"], x["why_not"]) for x in desk.again()["parts"]] == [(k, 1, None) for k in (1, 2, 3)]
    assert desk.again()["time"] == "no run yet"  # a whole take's time says nothing about a part's
    # one part: the seed changes with the start and not before it
    code, q = desk.post("local/prepare", {"job": "c1", "part": 2, "seed": 42})
    assert code == 200 and q["time"] == "no run yet" and segs() == [1001, 1002, 1003], q
    code, r = desk.post("local/start", {"quote": q["quote"], "confirm": "c1"})
    assert code == 202 and segs() == [1001, 42, 1003], r
    assert desk.post("local/start", {"quote": q["quote"], "confirm": "c1"})[0] == 410 and desk.post("local/prepare", {"job": "c1", "part": 3})[0] == 409
    assert ended(desk)["state"] == "done" and segs() == [1001, 42, 1003]
    one, two = w.job()["takes"]
    assert two["made_with"]["again"] == {"part": 2, "from": 1} and (w.dir / "take_1.parts").is_dir() and len(desk.comfy.graphs) == 4
    assert colour_hold.facts(w.dir / "take_2.mp4")["frames"] == colour_hold.facts(w.dir / "take_1.mp4")["frames"] == 3 * F - 2 * 39
    shown = next(j for j in desk.d.get("/api/projects/chain/takes")[1]["jobs"] if j["id"] == "c1")
    assert shown["versions"][-1]["current"] and shown["versions"][-1]["n"] == 2 and shown["takes"][-1]["made_with"]["again"] == {"part": 2, "from": 1}
    assert "took" in desk.again()["time"] and {x["from"] for x in desk.again()["parts"]} == {2}
    code, out = fp_run("revert", w.p, r["change"]["n"])  # what Undo does
    assert code == 0 and segs() == [1001, 1002, 1003] and len(w.job()["takes"]) == 2, out


def test_two_presses_at_once_change_one_seed_and_start_one_run(desk):
    version(desk.w, 1)
    files_of(desk)
    (_, q) = desk.post("local/prepare", {"job": "c1", "part": 1})
    got = []
    both = [threading.Thread(target=lambda: got.append(desk.post("local/start", {"quote": q["quote"], "confirm": "c1"})[0])) for _ in range(2)]
    [t.start() for t in both], [t.join() for t in both]
    assert sorted(got) == [202, 410], q
    ended(desk)
    assert len(desk.comfy.graphs) == 1 and len([e for e in load(desk.w.p)["log"] if "to be made again" in e["event"]]) == 1


def test_a_comfyui_that_got_busy_leaves_the_seed_as_it_was(desk):
    version(desk.w, 1)
    files_of(desk)
    (_, q) = desk.post("local/prepare", {"job": "c1", "part": 1})
    desk.comfy.running = [[1, "other", {}, {}, []]]
    code, r = desk.post("local/start", {"quote": q["quote"], "confirm": "c1"})
    assert code == 409 and "ComfyUI is working on 1 job now" in r["error"] and seeds(desk.w) == [1001, 1002, 1003]
    desk.comfy.running = []
    (_, q) = desk.post("local/prepare", {"job": "c1", "part": 1})
    (desk.w.dir / "take_1.parts/part_2.mp4").write_bytes(b"mine")  # by hand, between the check and the press
    code, r = desk.post("local/start", {"quote": q["quote"], "confirm": "c1"})
    assert code == 409 and "part 2 is not the one it was made of" in r["error"] and seeds(desk.w) == [1001, 1002, 1003]
    assert desk.d.get("/api/projects/chain/run")[1]["local"]["busy"] is None  # its place was given back


def files_of(desk):
    """The kept parts of version 1 as real videos, for a run that uses them."""
    d = desk.w.dir / "take_1.parts"
    got = json.loads((d / "parts.json").read_text(encoding="utf-8"))
    for x in got["parts"]:
        (d / x["file"]).write_bytes(desk.comfy.films[0])
        x["sha1"] = fp.file_sha1(d / x["file"])
    (d / "parts.json").write_text(json.dumps({**got, "width": 256, "height": 512, "frames": F}), encoding="utf-8")
