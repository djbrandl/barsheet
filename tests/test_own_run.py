"""What a run can be told by hand: the director's own video as its take, a prompt and settings kept for each model, the settings
of H3 and of the paid models in what is sent, and a prompt that is cleared."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "tests"))

from film_production import comfy_hand, fp, targets  # noqa: E402
from film_production.core.seedance import MODEL  # noqa: E402
from test_targets import SD, add_job, build, do, job_of, load, touch  # noqa: E402


@pytest.fixture
def p(tmp_path, monkeypatch):
    for k in (fp.PANEL_MARK, "CLAUDECODE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(comfy_hand, "is_video", lambda f: b"words" not in f.read_bytes())
    return build(tmp_path)


def compiled(p, jid="j"):
    L = fp.Ledger(str(p)).load()
    sc = fp.find_scene(L.data, "s01")
    return targets.compile(L, sc, next(j for j in sc["jobs"] if j["id"] == jid))


def bring(p, f, *more):
    return comfy_hand.main([str(p / "jobs/j"), "bring", str(f), "--own", *more])


# --------------------------------------------------------------------------- the director's own video
def test_a_run_of_the_directors_own_video_lacks_nothing_and_takes_a_file(p, capsys):
    assert do(p, "job", "s01", "add", "j", "--target", "own", "--duration", 6) == 0
    assert compiled(p)[1] == [] and job_of(p)["route"] == "own"
    assert fp.has_words(job_of(p))  # no prompt is asked of it
    f = touch(p.parent / "mine.MOV", b"a film")
    assert bring(p, f, "--usd", "1.5") == 0
    t = job_of(p)["takes"][0]
    assert (t["n"], t["usd"], t["verdict"]) == (1, 1.5, "pending") and t["path"].endswith(".mov")
    assert t["made_with"]["own"] and t["made_with"]["prompt"] is None
    assert f.is_file()  # a copy came in
    assert [x for x in fp.affected(fp.Ledger(str(p)).load()) if x["kind"] == "stale-take"] == []


def test_it_goes_into_a_run_of_any_model_and_stays_right_when_the_run_changes(p):
    add_job(p, "j", **SD)
    assert bring(p, touch(p.parent / "a.mp4", b"one")) == 0
    assert job_of(p)["takes"][0]["usd"] == 0
    assert do(p, "job", "s01", "set", "j", "--duration", 9) == 0
    assert do(p, "job", "s01", "set", "j", "--target", "h3") == 0
    assert [x for x in fp.affected(fp.Ledger(str(p)).load()) if x["kind"] == "stale-take"] == []


@pytest.mark.parametrize("name, body, more, says", [
    ("a.mp4", b"words", [], "does not read as a video"), ("a.txt", b"x", [], "a version is a video file"),
    ("a.mp4", b"x", ["--usd", "-1"], "number of dollars")])
def test_what_is_no_video_or_no_price_leaves_nothing(p, capsys, name, body, more, says):
    add_job(p, "j", **SD)
    assert bring(p, touch(p.parent / name, body), *more) == 1
    assert says in capsys.readouterr().err and job_of(p)["takes"] == []


def test_the_same_file_twice_is_said(p, capsys):
    add_job(p, "j", **SD)
    f = touch(p.parent / "a.mp4", b"one")
    assert bring(p, f) == 0 and bring(p, f) == 1
    assert "is Version 1 of this take already" in capsys.readouterr().err


# --------------------------------------------------------------------------- a prompt and settings for each model
def test_each_model_keeps_its_prompt_its_settings_and_who_set_them(p):
    add_job(p, "j", **SD)
    assert do(p, "job", "s01", "set", "j", "--quality", "480p-preview", "--aspect", "9:16", "--sound", "off") == 0
    before = job_of(p)
    assert do(p, "job", "s01", "set", "j", "--target", "happywan") == 0
    there = job_of(p)
    assert there["prompt"]["current"] is None and not any(k in there for k in fp.SENT_WITH)
    assert not any(k in there["made_by"] for k in fp.SENT_WITH)
    assert do(p, "art", "j", "prompt", "add", touch(p / "jobs/j/hw.txt", "Another text.")) == 0
    assert job_of(p)["prompt"]["versions"][-1]["for"] == "happywan"
    assert do(p, "job", "s01", "set", "j", "--quality", "720p", "--target", "seedance") == 0  # the new model's own quality
    back = job_of(p)
    assert back["prompt"]["current"] == "v1" and (back["aspect"], back["sound"], back["quality"]) == ("9:16", False, "720p")
    assert {k: back["made_by"][k] for k in fp.SENT_WITH} == {k: before["made_by"][k] for k in fp.SENT_WITH} == dict.fromkeys(fp.SENT_WITH, "hand")
    assert do(p, "job", "s01", "set", "j", "--target", "happywan") == 0
    assert job_of(p)["prompt"]["current"] == "v2"


def test_claude_leaves_the_settings_the_director_chose(p, monkeypatch, capsys):
    add_job(p, "j", target="h3", h3="ref2v")
    assert do(p, "job", "s01", "set", "j", "--steps", 14) == 0
    monkeypatch.setenv(fp.PANEL_MARK, "1")
    assert do(p, "job", "s01", "set", "j", "--steps", 20) != 0
    assert "set by the director" in capsys.readouterr().err
    assert do(p, "job", "s01", "set", "j", "--h3-final", "on") == 0
    assert job_of(p)["made_by"]["steps"] == "hand" and job_of(p)["made_by"]["h3_final"] == "ai"


def test_a_setting_of_another_model_is_refused(p, capsys):
    add_job(p, "j", **SD)
    assert do(p, "job", "s01", "set", "j", "--quality", "1080p") != 0
    assert "720p, 480p-preview" in capsys.readouterr().err
    add_job(p, "h", target="h3", h3="ref2v")
    assert do(p, "job", "s01", "set", "h", "--sound", "off") != 0


# --------------------------------------------------------------------------- what is sent
def test_seedances_preview_shape_and_sound_are_sent_and_priced(p):
    add_job(p, "j", **SD)
    full = compiled(p)[0]["job_json"]["spec"]["inputs"]
    assert (full["resolution"], full["aspect_ratio"], full["generate_audio"]) == ("720p", "16:9", True) and "draft" not in full
    assert do(p, "job", "s01", "set", "j", "--quality", "480p-preview", "--aspect", "21:9", "--sound", "off") == 0
    got = compiled(p)[0]["job_json"]
    x = got["spec"]["inputs"]
    assert (x["resolution"], x["aspect_ratio"], x["generate_audio"], x["draft"]) == ("480p", "21:9", False, True)
    assert MODEL.price("fal-seedance", "480p", 10)["usd"] < MODEL.price("fal-seedance", "720p", 10)["usd"]


def test_h3s_steps_seed_and_loras_reach_the_renderer_and_a_missing_one_is_said(p, monkeypatch, tmp_path):
    monkeypatch.setenv("BARSHEET_COMFY_HOME", str(tmp_path / "comfy"))
    touch(tmp_path / "comfy/models/loras/h3/style/ink.safetensors", b"x")
    add_job(p, "j", target="h3", h3="ref2v", refs=[("r002", "character")])
    plain = compiled(p)[0]["h3"]
    assert "seed" not in plain and "loras" not in plain and "--steps" not in plain["args"]
    rows = json.dumps([{"lora": "h3\\style\\ink.safetensors", "strength": 0.8}])
    assert do(p, "job", "s01", "set", "j", "--steps", 14, "--h3-seed", 77, "--h3-loras", rows) == 0
    pkg, problems = compiled(p)
    args = [str(x).replace("\\", "/") for x in pkg["h3"]["args"]]
    assert args[args.index("--steps") + 1] == "14" and args[args.index("--seed") + 1] == "77"
    assert args[args.index("--lora") + 1] == "h3/style/ink.safetensors:0.8" and not any("LoRA" in x for x in problems)
    (tmp_path / "comfy/models/loras/h3/style/ink.safetensors").unlink()
    assert any("LoRA ink is not on this PC" in x for x in compiled(p)[1])
    assert do(p, "job", "s01", "set", "j", "--steps=", "--h3-seed=", "--h3-loras", "[]") == 0
    assert compiled(p)[0]["h3"] == plain


@pytest.mark.parametrize("rows", ["nope", "[1]", '[{"lora": "../x.safetensors"}]', '[{"lora": "x.txt"}]', '[{"lora": "x.safetensors", "strength": 99}]',
                                  '[{"lora": "x.safetensors"}, {"lora": "X.safetensors"}]'])
def test_a_lora_list_that_is_none_is_refused(p, rows):
    add_job(p, "j", target="h3", h3="ref2v")
    was = job_of(p)
    assert do(p, "job", "s01", "set", "j", "--h3-loras", rows) != 0 and job_of(p) == was


# --------------------------------------------------------------------------- a cleared prompt
def test_a_cleared_prompt_is_kept_among_its_versions_and_the_run_asks_for_one(p, capsys):
    add_job(p, "j", **SD)
    assert do(p, "review", "j", "prompt", "v1", "unuse") == 0
    assert job_of(p)["prompt"]["current"] is None and len(job_of(p)["prompt"]["versions"]) == 1
    assert any("no prompt" in x for x in compiled(p)[1]) and not fp.has_words(job_of(p))
    assert do(p, "review", "j", "prompt", "v1", "unuse") != 0
    assert do(p, "review", "j", "prompt", "v1", "use") == 0 and job_of(p)["prompt"]["current"] == "v1"
    assert load(p)["scenes"][0]["jobs"][0]["id"] == "j"


def test_only_a_runs_prompt_is_cleared(p, capsys):
    assert do(p, "review", "s01", "blockout", "v1", "unuse") != 0
    assert "Only a take's prompt" in capsys.readouterr().err
