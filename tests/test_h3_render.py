"""barsheet's own H3 renderer (scripts/film_production/h3_render.py) and its client, against a stand-in of an ordinary ComfyUI."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "tests"))

from film_production import colour_hold, h3_render, local_comfy  # noqa: E402
from standin_h3 import FILES, H3Comfy, offers  # noqa: E402

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not on this computer")


@pytest.fixture
def ui(tmp_path, monkeypatch):
    monkeypatch.setattr(local_comfy.time, "sleep", lambda s: None)
    ui = H3Comfy()
    ui.tmp = tmp_path
    (tmp_path / "p.txt").write_text("[Shot 1] A baker closes the shop.\n", encoding="utf-8")
    for n in ("one.png", "two.png", "voice.wav"):
        (tmp_path / n).write_bytes(n.encode())
    yield ui
    ui.close()


def run(ui, *args) -> int:
    return h3_render.main([*map(str, args), "--comfy", ui.url])


def video(ui, *args) -> int:
    (ui.tmp / "take.mp4").unlink(missing_ok=True)
    return run(ui, "video", "--prompt-file", ui.tmp / "p.txt", "--out", ui.tmp / "take.mp4", "--seed", 7, *args)


def by_title(graph: dict) -> dict:
    return {n["_meta"]["title"]: n["inputs"] for n in graph.values()}


def named(graph: dict, wire: list) -> str:
    return graph[wire[0]]["_meta"]["title"]


def guide_clip(at, frames: int, size="1280x720", fps=24) -> str:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size={size}:rate={fps}", "-frames:v", str(frames), "-pix_fmt", "yuv420p", str(at)], check=True)
    return str(at)


@pytest.mark.parametrize("have, sent", [(241, 243), (243, 243), (60, 73), (300, 243)])
def test_a_reference_video_is_sent_whole_in_the_shape_of_the_clip(tmp_path, have, sent):
    got = h3_render.colour_hold.facts(h3_render.laid_guide(guide_clip(tmp_path / "g.mp4", have), 832, 480, 243, tmp_path / "laid.mp4"))
    assert (got["width"], got["height"], got["fps"], got["frames"], got["audio"]) == (832, 480, 24, sent, False)


def test_a_reference_video_goes_to_h3_as_its_first_video(ui):
    assert video(ui, "--ref", ui.tmp / "one.png", "--ref-video", guide_clip(ui.tmp / "g.mp4", 124)) == 0
    graph, = ui.graphs
    t = by_title(graph)
    assert named(graph, t["Prompt and References"]["ref_videos.ref_video_0"]) == "Video 1" and named(graph, t["Video 1"]["video"]) == "Load Video 1"


def test_every_node_and_wire_of_a_graph_is_one_that_comfyui_offers(ui):
    here = ui.tmp
    assert video(ui, "--first", here / "one.png", "--last", here / "two.png", "--anchor", f"{here / 'one.png'}@40", "--audio", here / "voice.wav",
                 "--lora", "ink.safetensors:0.8") == 0
    assert video(ui, "--ref", here / "one.png", "--ref", here / "two.png", "--ref-audio", here / "voice.wav", "--pin-audio", f"{here / 'voice.wav'}@36+1.5",
                 "--ref-video", guide_clip(here / "g.mp4", 40)) == 0
    for graph in ui.graphs:
        for n in graph.values():
            need, may = (ui.offers[n["class_type"]]["input"][k] for k in ("required", "optional"))
            top = {k.split(".")[0] for k in n["inputs"]}
            assert set(need) <= top <= {*need, *may}, n["_meta"]["title"]
            for k, x in n["inputs"].items():
                kind = (need.get(k) or may.get(k) or [None])[0]
                if isinstance(x, list):
                    gives = ui.offers[graph[x[0]]["class_type"]]["output"][x[1]]
                    assert gives == kind or "." in k, (n["_meta"]["title"], k)


def test_a_draft_has_the_speed_lora_and_a_final_all_its_steps(ui):
    assert video(ui) == 0 and video(ui, "--final") == 0
    draft, final = map(by_title, ui.graphs)
    assert draft["Speed LoRA"]["lora_name"] == FILES["LoraLoaderModelOnly"][1][0] and draft["Steps"]["steps"] == 10
    assert "Speed LoRA" not in final and final["Steps"]["steps"] == 20
    assert draft["Prompt and Pictures"]["length"] == 124 and draft["Seed"]["noise_seed"] == 7
    assert draft["Prompt and Pictures"]["prompt"] == "[Shot 1] A baker closes the shop."
    assert draft["Load Video VAE"]["vae_name"] == "minimax_h3_video_vae_fp16.safetensors"  # the same model in another weight
    assert (ui.tmp / "take.mp4").read_bytes() == b"a video"


def test_a_recording_is_held_for_its_own_seconds_and_a_name_never_leaves(ui):
    assert video(ui, "--ref", ui.tmp / "one.png", "--pin-audio", f"{ui.tmp / 'voice.wav'}@36+1.5") == 0
    graph, = ui.graphs
    t = by_title(graph)
    assert t["Hold Line 1 at 36"]["frame_idx"] == 36 and named(graph, t["Guider"]["conditioning"]) == "Hold Line 1 at 36"
    assert t["Line 1: its own seconds"]["duration"] == 1.5
    assert not [x for x in ui.uploads if "voice" in x or "one" in x] and set(ui.uploads.values()) == {b"one.png", b"voice.wav"}


@pytest.mark.parametrize("args, why", [
    (("--last", "one.png"), "a last picture needs a first one"),
    (("--ref", "one.png", "--first", "two.png"), "reference pictures go with no first"),
    (("--ref-audio", "voice.wav"), "only beside reference pictures"),
    (("--ref-video", "one.png"), "a reference video only beside reference pictures"),
    (("--ref", "one.png", "--ref-video", "two.png"), "the reference video two.png"),
    (("--duration", "16"), "at most 15 s"),
    (("--anchor", "one.png@900"), "held at frame 900, and the clip has 124"),
    (("--lora", "gone.safetensors"), "does not list the LoRA gone.safetensors"),
    (("--prompt-file", "marked.txt"), "still holds {{s01/l01}} where a name or a line's words belong")])
def test_what_h3_cannot_make_is_refused_before_anything_is_queued(ui, capsys, args, why):
    (ui.tmp / "marked.txt").write_text("[Shot 1] She (S1) says, <d>[English] {{s01/l01}}</d>\n", encoding="utf-8")  # a line nothing filled in
    assert video(ui, *(ui.tmp / x if x.endswith((".png", ".wav", ".txt")) else x for x in args)) == 2
    assert why in capsys.readouterr().out and ui.graphs == []


def test_a_missing_file_is_named_with_where_it_goes_and_comes_from(ui, capsys):
    ui.offers = offers({**FILES, "CLIPLoader": ("clip_name", ["umt5.safetensors"])})
    assert run(ui, "check") == 0
    assert capsys.readouterr().out.strip() == ("ComfyUI has no qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors. It goes into ComfyUI's models/text_encoders "
                                               "and comes from huggingface.co/Comfy-Org/MiniMax-H3.")
    del ui.offers["MiniMaxH3AddGuide"]
    assert video(ui) == 2 and "too old for H3" in capsys.readouterr().out
    ui.offers = offers()
    assert run(ui, "check", "--ref") == 0 and "nothing is missing" in capsys.readouterr().out
    assert h3_render.missing("http://127.0.0.1:9", False, False) == []  # it says nothing, so nothing is claimed


def test_each_job_is_named_before_it_is_sent(ui, capsys):
    assert video(ui) == 0
    ids = [x[len(h3_render.JOB):] for x in capsys.readouterr().out.splitlines() if x.startswith(h3_render.JOB)]
    assert len(ids) == 2 and ids[-1] == "job1"  # ours first, then the one this older ComfyUI gave it


def test_a_job_comfyui_no_longer_has_ends_the_wait(ui, capsys):
    ui.lost = True
    assert video(ui) == 2 and "no longer has this job" in capsys.readouterr().out


def test_localhost_is_asked_at_its_number():
    """Windows looks for another meaning of the name first, two seconds at every request."""
    from film_production.core import comfy
    assert comfy.direct("http://localhost:8188/") == comfy.direct("http://127.0.0.1:8188") == "http://127.0.0.1:8188"
    c = comfy.Comfy("http://localhost:8000")
    assert (c.url, c.at) == ("http://localhost:8000", "http://127.0.0.1:8000")


def test_a_file_that_is_there_is_never_written_over(ui, capsys):
    (ui.tmp / "kept.mp4").write_bytes(b"kept")
    assert run(ui, "video", "--prompt-file", ui.tmp / "p.txt", "--out", ui.tmp / "kept.mp4") == 2
    assert "kept.mp4 is there already" in capsys.readouterr().out and ui.graphs == [] and (ui.tmp / "kept.mp4").read_bytes() == b"kept"


def test_a_failure_there_reaches_the_director_without_its_text(ui, capsys):
    ui.ends = "Allocation failed at C:/secret"
    assert video(ui) == 2
    said = capsys.readouterr().out.splitlines()
    assert said[-1] == "no version: ComfyUI did not finish it; its own words are in the run's log" and "C:/secret" in said[-2]
    assert not (ui.tmp / "take.mp4").exists()
    ui.running = [[1, "other", {}, {}, []]]
    assert video(ui) == 2 and "ComfyUI is busy" in capsys.readouterr().out and len(ui.graphs) == 1


def film(to: Path, frames: int, brighter: float = 0.0, size="64x64") -> bytes:
    """A test film whose picture may grow brighter by so much a frame, with sound."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=24", "-f", "lavfi", "-i", "sine=f=300:r=48000",
                    "-vf", f"eq=brightness='{brighter}*n':eval=frame", "-frames:v", str(frames), "-t", str(frames / 24), "-pix_fmt", "yuv420p", str(to)], check=True)
    return to.read_bytes()


@needs_ffmpeg
def test_a_long_take_opens_each_part_on_the_last_frames_of_the_one_before(ui, capsys):
    pytest.importorskip("numpy")
    ui.films = [film(ui.tmp / f"f{i}.mp4", 90) for i in (1, 2, 3)]
    spec = {"width": 64, "height": 64, "frames_per_scene": 90, "steps": 20, "header": "One man, one take.", "footer": "No music.",
            "scenes": [{"panel": str(ui.tmp / "one.png"), "seed": k, "beat": f"@panel{k} He walks on."} for k in (1, 2, 3)]}
    (ui.tmp / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
    assert run(ui, "chain", ui.tmp / "spec.json", "--out", ui.tmp / "long.mp4") == 0, capsys.readouterr().out
    first, second, third = map(by_title, ui.graphs)
    assert "Open on the Panel" in first and "Open on Them" not in first
    for later in (second, third):
        assert (later["Its Last Frames"]["batch_index"], later["Its Last Frames"]["length"]) == (51, 39)
        assert later["Open on Them"]["frame_idx"] == 0 and later["Their Sound"]["start_index"] == 51 / 24
    words = second["Prompt and References"]["prompt"]
    assert words.startswith("One man, one take.") and words.endswith("No music.") and "<Picture 1> He walks on." in words and "@panel" not in words
    got = colour_hold.facts(ui.tmp / "long.mp4")
    assert got["frames"] == 3 * 90 - 2 * 39 and got["audio"]


@needs_ffmpeg
def test_the_colours_are_brought_back_to_how_the_clip_began(tmp_path):
    np = pytest.importorskip("numpy")
    film(tmp_path / "drifts.mp4", 72, brighter=0.002)
    colour_hold.hold(tmp_path / "drifts.mp4", tmp_path / "held.mp4", None)

    def light(f: Path) -> list[float]:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
        return [float(x.mean()) for x in np.frombuffer(raw, np.uint8).reshape(-1, 64 * 64)]
    was, now = light(tmp_path / "drifts.mp4"), light(tmp_path / "held.mp4")
    assert len(was) == len(now) == 72 and was[-1] - was[0] > 30 and abs(now[-1] - now[0]) < 10
    assert colour_hold.facts(tmp_path / "held.mp4")["audio"]


def test_a_model_file_is_found_by_its_name():
    have = ["krea\\krea2_turbo_int8_convrot.safetensors", "a/ink.safetensors", "b/ink.safetensors", "qwen3vl_4b_bf16.safetensors"]
    assert local_comfy.offered(have, "a\\ink.safetensors") == "a/ink.safetensors"
    assert local_comfy.offered(have, "ink.safetensors") is None  # two of that name: neither is guessed
    assert local_comfy.same_model(have, "krea2_turbo_fp8_scaled.safetensors") == have[0]
    assert local_comfy.same_model(have, "qwen3vl_4b_fp8_scaled.safetensors") == have[3]
    assert local_comfy.same_model(have, "krea2_raw_fp8_scaled.safetensors") is None
