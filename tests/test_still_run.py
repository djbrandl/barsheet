"""Tests for scripts/film_production/still_run.py (one wanted picture on the local ComfyUI) and the desk's still run.

A stand-in ComfyUI on an ephemeral port and a stand-in workspace folder (tests/standin_comfy.py). still_run.py runs as its
own process, as the desk runs it. No GPU, port 8000 is never touched, nothing is sent anywhere.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "tests"))

from film_production import fp  # noqa: E402
from standin_comfy import BUILD, INK, StillComfy, recipe, workspace  # noqa: E402
from test_film_desk_runs import FAKE, TOOLS, refused, runs, tool_done, until  # noqa: E402

TOOL = TOOLS / "still_run.py"


def ledger(p: Path) -> dict:
    return json.loads((p / fp.LEDGER).read_text(encoding="utf-8"))


def entry(p: Path, rid="r001") -> dict:
    return next(e for e in ledger(p)["library"] if e["id"] == rid)


def patch(p: Path, rid="r001", **fields) -> None:
    led = ledger(p)
    next(e for e in led["library"] if e["id"] == rid).update(fields)
    (p / fp.LEDGER).write_text(json.dumps(led), encoding="utf-8")


def fp_run(p: Path, *argv) -> int:
    return fp.main([argv[0], str(p), *argv[1:]]) or 0


@pytest.fixture
def env(tmp_path, monkeypatch):
    p = tmp_path / "projects" / "alpha"
    assert fp.main(["init", str(p), "--title", "Alpha", "--bpm", "120", "--length", "30"]) in (0, None)
    assert fp_run(p, "ref", "want", "--kind", "image", "--about", "the hall at dusk", "--route", "krea2",
                  "--prompt", "a long hall,\none warm lamp") == 0
    home, comfy = workspace(tmp_path / "comfy"), StillComfy()
    for k in ("FILM_DESK_PANEL", "COMFY_URL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("BARSHEET_COMFY_HOME", str(home))

    def run(*extra, **more):
        r = subprocess.run([sys.executable, str(TOOL), str(p), "r001", f"--comfy={comfy.url}", *extra], text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", timeout=60,
                           env={**os.environ, **more})
        return r.returncode, r.stdout
    yield SimpleNamespace(p=p, home=home, comfy=comfy, run=run, projects=p.parent)
    comfy.close()


# --------------------------------------------------------------------------- the tool
def test_a_dry_run_says_what_would_be_made_and_writes_nothing(env):
    before = sorted(str(x) for x in env.p.rglob("*"))
    code, out = env.run("--seed", "5")
    facts = json.loads(next(x for x in out.splitlines() if x.startswith("facts: "))[7:])
    assert code == 0 and "blocked" not in out and "dry run: nothing started" in out
    assert (facts["seed"], facts["prompt"], facts["look"]["source"]) == (5, "a long hall,\none warm lamp", "guide")
    assert facts["settings"]["build"] == "krea2_turbo_fp8_scaled" and facts["settings"]["size"] == "1344x768"
    assert sorted(str(x) for x in env.p.rglob("*")) == before and env.comfy.graphs == []


def test_go_fills_the_entry_with_what_made_it(env):
    code, out = env.run("--go", "--seed", "5")
    assert code == 0, out
    e = entry(env.p)
    assert "wanted" not in e and e["path"] == "refs/r001_5.png" and e["state"] == "draft"
    made = e["made_with"]
    assert (made["route"], made["prompt"], made["references"], made["graph"]) == ("krea2", "a long hall,\none warm lamp", [], True)
    assert made["recipe"]["sampler"] == {**fp.looks.GUIDE["sampler"], "seed": 5} and made["recipe"]["model"]["unet"] == BUILD
    from PIL import Image
    with Image.open(env.p / e["path"]) as im:
        assert json.loads(im.info["prompt"]) == env.comfy.graphs[0]  # the graph ComfyUI was sent is in the file
    assert [x.name for x in (env.p / "refs").iterdir() if x.is_file()] == ["r001_5.png"]
    assert env.run("--go")[0] == 3 and len(env.comfy.graphs) == 1  # it has its picture: a second start is refused


@pytest.mark.parametrize("fields, word", [
    ({"route": "nano-banana-3"}, "not on the Krea 2 route"), ({"route": None}, "not on the Krea 2 route"),
    ({"prompt": None}, "has no prompt"), ({"prompt": "  "}, "has no prompt"), ({"kind": "audio"}, "not a picture"),
    ({"state": "locked"}, "is locked"),
    ({"like": {"of": "r009", "recipe": recipe(model={"unet": "krea\\gone.safetensors", "clip": "c", "vae": "v"})}}, "is not on this PC"),
    ({"like": {"of": "r009", "recipe": recipe(size={"width": 1000, "height": 768})}}, "multiple of 32"),
    ({"like": {"of": "r009", "recipe": recipe(sampler="odd", loras=[3])}}, "The steps are a whole number"),
])
def test_what_cannot_be_made_is_refused_before_comfyui_is_asked(env, fields, word):
    patch(env.p, **fields)
    code, out = env.run()
    assert code == 0 and word in out and "would be refused" in out
    before = (env.p / fp.LEDGER).read_bytes()
    code, out = env.run("--go")
    assert code == 3 and "refused: " in out and env.comfy.graphs == [] and (env.p / fp.LEDGER).read_bytes() == before


def test_go_refuses_in_a_panel_turn_and_with_comfyui_down_or_busy(env):
    code, out = env.run("--go", FILM_DESK_PANEL="")
    assert code == 3 and "The director starts it" in out
    env.comfy.running = [["x"]]
    assert env.run("--go")[0] == 3
    env.comfy.running = []
    code, out = env.run("--go", "--comfy=http://127.0.0.1:9")
    assert code == 3 and "is not reachable" in out
    assert env.comfy.graphs == [] and entry(env.p)["wanted"] is True


def test_a_look_naming_what_comfyui_does_not_offer_is_refused(env):
    patch(env.p, like={"of": "r009", "recipe": recipe(sampler={**recipe()["sampler"], "sampler_name": "unknown"})})
    code, out = env.run("--go")
    assert code == 3 and "refused: ComfyUI does not offer what the look names" in out and env.comfy.graphs == []


@pytest.mark.parametrize("mode, last", [("error", "did not finish the picture"), ("garbage", "not a picture that reads")])
def test_a_failed_render_changes_nothing(env, mode, last):
    env.comfy.mode = mode
    before = (env.p / fp.LEDGER).read_bytes()
    code, out = env.run("--go")
    assert code == 4 and last in out.splitlines()[-1] and "secret_node" not in out.splitlines()[-1]
    assert (env.p / fp.LEDGER).read_bytes() == before and not [x for x in (env.p / "refs").rglob("*") if x.is_file()]


def test_a_picture_without_its_graph_says_so(env):
    env.comfy.mode = "no_graph"
    code, out = env.run("--go")
    assert code == 0 and "holds no graph" in out and entry(env.p)["made_with"]["graph"] is False


def test_a_picture_made_while_the_entry_was_filled_is_kept_and_said(env):
    env.comfy.seconds = 2
    p = subprocess.Popen([sys.executable, str(TOOL), str(env.p), "r001", f"--comfy={env.comfy.url}", "--go", "--seed=3"],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
    until(lambda: env.comfy.graphs)
    (env.p / "refs/by_hand.png").write_bytes(b"other")
    assert fp_run(env.p, "ref", "fill", "r001", str(env.p / "refs/by_hand.png")) == 0
    out = p.communicate(timeout=60)[0]
    assert p.returncode == 5 and "already has its file" in out
    assert (env.p / "refs/r001_3.png").is_file() and entry(env.p)["path"] == "refs/by_hand.png"


def test_the_real_client_of_the_workspace_makes_one(env):
    """The workspace's own client and graph builder, copied into the stand-in folder and run against the stand-in server."""
    real = fp.COMFY_HOME / "scripts" / "digital_double"
    if not (real / "common.py").is_file():
        pytest.skip("no ComfyUI workspace on this PC")
    for name in ("common.py", "graphs.py"):
        shutil.copyfile(real / name, env.home / "scripts/digital_double" / name)
    patch(env.p, like={"of": "r009", "recipe": recipe()})
    code, out = env.run("--go", "--seed", "9")
    assert code == 0, out
    lora = [n["inputs"] for n in env.comfy.graphs[0].values() if n["class_type"] == "LoraLoaderModelOnly"]
    assert [(x["lora_name"], x["strength_model"]) for x in lora] == [(INK, 0.8)]  # the row that is off is not sent


# --------------------------------------------------------------------------- another like this, same look
def made(env, seed="5") -> dict:
    code, out = env.run("--go", "--seed", seed)
    assert code == 0, out
    return entry(env.p)


def test_another_like_this_wants_the_same_again(env):
    patch(env.p, tags=["hall"], like={"of": "r009", "recipe": recipe()})
    src = made(env)
    assert fp_run(env.p, "ref", "another", "r001") == 0
    new = entry(env.p, "r002")
    assert new["wanted"] is True and "path" not in new and "made_with" not in new
    assert (new["about"], new["prompt"], new["route"], new["tags"]) == (src["about"], src["prompt"], "krea2", ["hall"])
    assert new["like"]["of"] == "r001" and new["like"]["recipe"] == fp.looks.look_of(src["made_with"]["recipe"])
    assert "seed" not in new["like"]["recipe"]["sampler"]  # a new seed is the point
    assert fp_run(env.p, "ref", "remove", "r001") == 0  # the look stays with the entry that asked for it
    L = fp.Ledger(str(env.p)).load()
    assert fp.looks.resolve(L.data, fp.find_ref(L.data, "r002"))["recipe"]["size"] == {"width": 1024, "height": 1024}


def test_same_look_takes_the_look_and_the_new_subject(env, capsys):
    made(env)
    assert fp_run(env.p, "ref", "same-look", "r001") != 0 and "Say what the new picture shows" in capsys.readouterr().err
    assert fp_run(env.p, "ref", "same-look", "r001", "--about", "the cellar", "--prompt", "a low cellar") == 0
    new = entry(env.p, "r002")
    assert (new["about"], new["prompt"], new["scenes"], new["like"]["of"]) == ("the cellar", "a low cellar", [], "r001")


def test_a_picture_with_nothing_recorded(env, capsys):
    (env.p / "refs").mkdir(exist_ok=True)
    (env.p / "refs/old.png").write_bytes(b"old")
    assert fp_run(env.p, "ref", "add", str(env.p / "refs/old.png"), "--about", "an old hall") == 0
    view = fp.looks.made_view(entry(env.p, "r002"))
    assert view["by_run"] is False and not any(view[k] for k in ("prompt", "look", "seed", "route", "references", "settings"))
    assert fp_run(env.p, "ref", "same-look", "r002", "--about", "x") != 0 and "was not recorded" in capsys.readouterr().err
    assert fp_run(env.p, "ref", "another", "r002") == 0 and entry(env.p, "r003")["like"] == {"of": "r002"}
    assert fp_run(env.p, "ref", "another", "r001") != 0 and "not a picture that is there" in capsys.readouterr().err


@pytest.mark.parametrize("odd", ["text", {"recipe": "x"}, {"recipe": {"sampler": 3, "loras": "x", "prompts": [], "size": None}}, []])
def test_hand_edited_records_read_without_a_crash(env, odd):
    patch(env.p, made_with=odd, like=odd)
    L = fp.Ledger(str(env.p)).load()
    fp.looks.made_view(L.data["library"][0])
    fp.looks.facts(fp.looks.resolve(L.data, L.data["library"][0])["recipe"])


# --------------------------------------------------------------------------- the desk's run
@pytest.fixture
def desk(env):
    mgr = runs.RunManager(env.projects, [sys.executable, str(FAKE)], TOOLS, comfy=env.comfy.url)
    yield SimpleNamespace(mgr=mgr, **vars(env))
    until(lambda: not mgr.busy(), timeout=30)
    mgr.shutdown()


def test_the_desk_quotes_then_makes_the_picture_it_quoted(desk):
    q = desk.mgr.still_prepare("alpha", "r001")
    assert q["entry"] == "r001" and q["prompt"] == "a long hall,\none warm lamp" and q["settings"]["steps"] == 8
    assert q["problems"] == [] and q["time"] and desk.comfy.graphs == []
    refused(400, desk.mgr.still_start, "alpha", q["quote"], "r002")
    assert desk.mgr.still_start("alpha", q["quote"], "r001")["run"]["state"] == "running"
    run = tool_done(desk.mgr, "alpha", "still")
    assert run["state"] == "done" and run["key"] == "library:r001", run
    assert entry(desk.p)["made_with"]["recipe"]["sampler"]["seed"] == q["seed"]
    refused(410, desk.mgr.still_start, "alpha", q["quote"], "r001")  # one quote, one picture


def test_the_desk_refuses_what_changed_what_is_blocked_and_a_second_run(desk):
    q = desk.mgr.still_prepare("alpha", "r001")
    assert fp_run(desk.p, "ref", "set", "r001", "--prompt", "another hall") == 0
    e = refused(409, desk.mgr.still_start, "alpha", q["quote"], "r001")
    assert "changed since" in e.message
    for bad in ("r1x", None, "../r001", ["r001"]):
        refused(409, desk.mgr.still_prepare, "alpha", bad)
    refused(409, desk.mgr.still_prepare, "alpha", "r404")
    desk.comfy.seconds = 2
    q = desk.mgr.still_prepare("alpha", "r001")
    desk.mgr.still_start("alpha", q["quote"], "r001")
    e = refused(409, desk.mgr.still_prepare, "alpha", "r001")
    assert e.message == "a run is going for library r001"
    st = desk.mgr.status("alpha")
    assert st["still"]["busy"]["kind"] == "still" and st["busy"]["job"] == "library r001"
    assert tool_done(desk.mgr, "alpha", "still")["state"] == "done"
    patch(desk.p, wanted=True, prompt=None)
    assert "has no prompt" in refused(409, desk.mgr.still_prepare, "alpha", "r001").message


def test_the_desk_says_how_a_failed_picture_ended(desk):
    desk.comfy.mode = "error"
    q = desk.mgr.still_prepare("alpha", "r001")
    desk.mgr.still_start("alpha", q["quote"], "r001")
    run = tool_done(desk.mgr, "alpha", "still")
    assert run["state"] == "failed" and "secret_node" not in json.dumps(run) and entry(desk.p)["wanted"] is True


def test_a_second_desk_finishes_a_picture_the_first_left(desk):
    desk.comfy.seconds = 2
    q = desk.mgr.still_prepare("alpha", "r001")
    desk.mgr.still_start("alpha", q["quote"], "r001")
    other = runs.RunManager(desk.projects, [sys.executable, str(FAKE)], TOOLS, comfy=desk.comfy.url)
    assert other.status("alpha")["still"]["busy"]["kind"] == "still"
    until(lambda: other.status("alpha")["busy"] is None, timeout=40)
    assert entry(desk.p)["path"].startswith("refs/r001_")
    other.shutdown()
