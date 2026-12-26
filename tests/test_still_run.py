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

from world_file import read_world  # noqa: E402
from film_production import fp  # noqa: E402
from standin_comfy import BUILD, INK, StillComfy, recipe, workspace  # noqa: E402
from test_film_desk_runs import FAKE, TOOLS, refused, runs, tool_done, until  # noqa: E402

TOOL = TOOLS / "still_run.py"


def ledger(p: Path) -> dict:
    return read_world(p)


def entry(p: Path, rid="r001") -> dict:
    return next(e for e in ledger(p)["library"] if e["id"] == rid)


def patch(p: Path, rid="r001", **fields) -> None:
    led = ledger(p)
    next(e for e in led["library"] if e["id"] == rid).update(fields)
    (p / fp.LEDGER).write_text(json.dumps(led), encoding="utf-8")


def fp_run(p: Path, *argv) -> int:
    return fp.main([argv[0], str(p), *argv[1:]]) or 0


WORKSPACE = fp.comfy_home()  # the ComfyUI workspace of this PC, before a test names its own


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
    assert code == 3 and out.splitlines()[-1] == "refused: ComfyUI does not know the sampler unknown." and env.comfy.graphs == []
    vae = {**recipe()["model"], "vae": "sub\\none.safetensors"}
    patch(env.p, like={"of": "r009", "recipe": recipe(model=vae, sampler={**recipe()["sampler"], "scheduler": "odd"})})
    last = env.run("--go")[1].splitlines()[-1]
    assert last == "refused: ComfyUI does not list the VAE none. ComfyUI does not know the scheduler odd." and env.comfy.graphs == []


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
    real = WORKSPACE / "scripts" / "digital_double"
    if not (real / "common.py").is_file():
        pytest.skip("no ComfyUI workspace on this PC")
    for name in ("common.py", "graphs.py"):
        shutil.copyfile(real / name, env.home / "scripts/digital_double" / name)
    patch(env.p, like={"of": "r009", "recipe": recipe()})
    code, out = env.run("--go", "--seed", "9")
    assert code == 0, out
    lora = [n["inputs"] for n in env.comfy.graphs[0].values() if n["class_type"] == "LoraLoaderModelOnly"]
    assert [(x["lora_name"], x["strength_model"]) for x in lora] == [(INK, 0.8)]  # the row that is off is not sent


# --------------------------------------------------------------------------- while ComfyUI works
def going(env, *extra):
    p = subprocess.Popen([sys.executable, str(TOOL), str(env.p), "r001", f"--comfy={env.comfy.url}", "--go", *extra],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
    until(lambda: env.comfy.graphs)
    return p


@pytest.mark.parametrize("gone, said", [("close", "ComfyUI was closed while it made the picture"),
                                        ("forget", "ComfyUI no longer has this job: it was restarted")])
def test_a_comfyui_that_goes_away_ends_the_run(env, gone, said):
    env.comfy.seconds = 600
    before = (env.p / fp.LEDGER).read_bytes()
    p, t0 = going(env), time.monotonic()
    getattr(env.comfy, gone)()
    out = p.communicate(timeout=90)[0]
    assert p.returncode == 4 and out.splitlines()[-1].startswith(f"failed: {said}") and time.monotonic() - t0 < 60
    assert (env.p / fp.LEDGER).read_bytes() == before and env.comfy.posts == []


class Client:
    """A ComfyUI client whose answers are written down: what each round of /queue says, and the job's record at the end."""

    def __init__(self, *answers, record=None):
        self.answers, self.record, self.posts = list(answers), record, []

    def _get(self, path):
        if path == "/queue":
            a = self.answers.pop(0) if self.answers else {}
            if isinstance(a, Exception):
                raise a
            return a
        return {"p1": self.record} if self.record and not self.answers else {}

    def _post(self, path, body):
        self.posts.append((path, body))


@pytest.fixture
def quick(monkeypatch):
    sys.path.insert(0, str(TOOLS))
    from film_production import still_run
    for name in ("POLL_S", "CLOSED_S", "STOP_WAIT_S", "MUTE_S"):
        monkeypatch.setattr(still_run, name, 0)
    return still_run


OURS, OTHER = [1, "p1", {}, {}, []], [2, "canvas", {}, {}, []]


def test_a_busy_comfyui_is_waited_for_and_nothing_there_is_stopped(quick):
    import urllib.error
    late = [TimeoutError(), urllib.error.URLError(TimeoutError())] * 40
    c = Client(*late, {"queue_running": [OURS]}, *late, {}, record={"status": {}})
    assert quick.follow(c, "p1", None) == ({"status": {}}, None, None) and c.posts == []
    c = Client(*[ValueError("no JSON")] * 3)
    assert quick.follow(c, "p1", None)[1:] == ("failed", "ComfyUI does not answer about this job any more")


@pytest.mark.parametrize("queue, posts", [
    ({"queue_running": [OURS], "queue_pending": [OTHER]}, [("/interrupt", {"prompt_id": "p1"})]),
    ({"queue_running": [OTHER], "queue_pending": [OURS]}, [("/queue", {"delete": ["p1"]})]),
    ({"queue_running": [OTHER], "queue_pending": []}, []), ({}, [])])
def test_a_stop_takes_only_its_own_job_out_of_comfyui(quick, tmp_path, queue, posts):
    stop = tmp_path / "x.stop"
    stop.touch()
    c = Client(*[queue] * 6)
    assert quick.follow(c, "p1", stop)[1] == "stopped" and c.posts == posts


def test_a_job_that_began_just_as_it_was_stopped_is_stopped_too(quick, tmp_path):
    stop = tmp_path / "x.stop"
    stop.touch()
    waits, runs_ = {"queue_running": [OTHER], "queue_pending": [OURS]}, {"queue_running": [OURS]}
    c = Client(waits, runs_, runs_, runs_)
    quick.STOP_WAIT_S = 60
    assert quick.follow(c, "p1", stop)[1] == "stopped"
    assert c.posts == [("/queue", {"delete": ["p1"]}), ("/interrupt", {"prompt_id": "p1"})]


class Mute(Client):
    """Its queue answers; a job's record is a 500 for the first `n` asks."""
    n = 0

    def _get(self, path):
        if path != "/queue" and self.n:
            self.n -= 1
            raise RuntimeError("GET -> 500")
        return super()._get(path)


def test_a_job_the_queue_still_holds_is_waited_for_whatever_else_is_answered(quick, monkeypatch):
    c = Mute(*[{"queue_running": [OURS]}] * 6, record={"status": {}})
    c.n = 5
    assert quick.follow(c, "p1", None) == ({"status": {}}, None, None)
    monkeypatch.setattr(quick, "MUTE_S", 60)  # it just ended, and its record cannot be read for a moment
    c = Mute({"queue_running": [OURS]}, record={"status": {}})
    c.n = 9
    assert quick.follow(c, "p1", None) == ({"status": {}}, None, None)


def test_a_picture_is_registered_when_comfyuis_answers_were_lost(env):
    env.comfy.lose_answer, env.comfy.mute, env.comfy.seconds = True, 4, 2
    code, out = env.run("--go", "--seed=5")
    assert code == 0 and f"looking for the job {env.comfy.ids[0]}" in out and entry(env.p)["path"] == "refs/r001_5.png"


def test_a_job_that_was_not_taken_fails_at_once(quick):
    class No:
        def __init__(self, e): self.e = e
        def _post(self, path, body):
            if isinstance(self.e, Exception):
                raise self.e
            return self.e
    import urllib.error
    for e in (RuntimeError("POST /prompt -> 400: no"), urllib.error.URLError(ConnectionRefusedError()), {"error": "x"}, {}):
        with pytest.raises((RuntimeError, OSError)):
            quick.send(No(e), {})
    assert quick.send(No({"prompt_id": "its own"}), {}) == "its own"
    assert len(quick.send(No(RuntimeError("POST /prompt -> 500: late")), {})) == 36 and len(quick.send(No(TimeoutError()), {})) == 36


def test_a_prompt_changed_during_a_render_is_said(env, capsys):
    env.comfy.seconds = 2
    p = going(env, "--seed=3")
    patch(env.p, prompt="other words")
    out = p.communicate(timeout=60)[0]
    assert p.returncode == 0 and "its prompt was changed while it was made" in out
    view = fp.looks.made_view(entry(env.p))
    assert view["changed"] is True and view["prompt"].startswith("a long hall")
    assert fp_run(env.p, "ref", "another", "r001") == 0 and entry(env.p, "r002")["prompt"].startswith("a long hall")


def test_a_queue_that_filled_since_the_check_is_refused(env):
    env.comfy.on_specs = lambda: setattr(env.comfy, "running", [OTHER])
    code, out = env.run("--go")
    assert code == 3 and out.splitlines()[-1] == "refused: ComfyUI's queue is not empty (1 running, 0 pending); nothing was queued."
    assert env.comfy.graphs == []


def test_a_project_that_changed_since_the_quote_is_refused(env):
    mark = fp.file_sha1(env.p / fp.LEDGER)
    patch(env.p, prompt="other words")
    code, out = env.run("--go", f"--rev={mark}")
    assert code == 3 and "The project changed since this was prepared" in out and env.comfy.graphs == []
    assert env.run("--go", f"--rev={fp.file_sha1(env.p / fp.LEDGER)}")[0] == 0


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
    assert "changed since" in e.message and not desk.mgr.making_still("alpha")
    for bad in ("r1x", None, "../r001", ["r001"]):
        refused(409, desk.mgr.still_prepare, "alpha", bad)
    refused(409, desk.mgr.still_prepare, "alpha", "r404")
    desk.comfy.seconds = 2
    q = desk.mgr.still_prepare("alpha", "r001")
    desk.mgr.still_start("alpha", q["quote"], "r001")
    e = refused(409, desk.mgr.still_prepare, "alpha", "r001")
    assert e.message == "a run is going for library r001"
    st = desk.mgr.status("alpha")
    assert desk.mgr.making_still("alpha") and not desk.mgr.making_still("beta")
    assert st["still"]["busy"]["kind"] == "still" and st["busy"]["job"] == "library r001"
    assert tool_done(desk.mgr, "alpha", "still")["state"] == "done"
    patch(desk.p, wanted=True, prompt=None)
    assert "has no prompt" in refused(409, desk.mgr.still_prepare, "alpha", "r001").message


def test_a_canvas_job_that_ran_since_the_check_stops_the_start(desk):
    prepare = lambda: desk.mgr.still_prepare("alpha", "r001")  # noqa: E731
    start = lambda q: desk.mgr.still_start("alpha", q["quote"], "r001")  # noqa: E731
    q = prepare()
    assert q["problems"] == []
    desk.comfy.canvas_ran()  # it ran and ended between Prepare and Start: the queue is empty again
    e = refused(409, start, q)
    assert e.message.startswith("ComfyUI ran a job from its canvas after this check") and desk.comfy.graphs == []
    refused(410, start, q)
    q = prepare()
    (line,) = q["problems"]  # the quote's Problems row
    assert line.startswith("A render replaces what the ComfyUI canvas holds") and q["one_press"] is False
    desk.comfy.canvas_ran("another")
    assert "after this check" in refused(409, start, q).message
    for busy in ("running", "pending"):
        q = prepare()
        setattr(desk.comfy, busy, [OTHER])
        assert "working on 1 job now" in refused(409, start, q).message
        assert "working on 1 job now" in prepare()["problems"][0]
        setattr(desk.comfy, busy, [])
    q = prepare()
    desk.comfy.canvas_ran("odd", {"prompt": "odd"})
    assert "could not be read just now" in refused(409, start, q).message and desk.comfy.graphs == []
    q = prepare()  # said at the check, the director presses all the same
    assert "could not be read" in q["problems"][0]
    start(q)
    assert tool_done(desk.mgr, "alpha", "still")["state"] == "done"
    assert fp_run(desk.p, "ref", "another", "r001") == 0
    assert desk.mgr.still_prepare("alpha", "r002")["problems"] == []  # what ComfyUI holds now is the desk's own


def test_one_press_is_enough_only_when_nothing_is_lost_and_it_is_not_known_to_be_long(desk):
    def ask(rid="r001"):
        L = fp.Ledger(str(desk.p)).load()
        x = fp.find_ref(L.data, rid)
        return desk.mgr.still_prepare("alpha", rid, fp.looks.mark(fp.looks.resolve(L.data, x), x["prompt"]))["one_press"]
    assert ask() is True  # no picture like it was made yet: nothing says it is long
    q = desk.mgr.still_prepare("alpha", "r001")
    desk.mgr.still_start("alpha", q["quote"], "r001")
    assert tool_done(desk.mgr, "alpha", "still")["state"] == "done"
    assert fp_run(desk.p, "ref", "another", "r001") == 0
    assert ask("r002") is True
    times = desk.p / "takes/runs/times.jsonl"
    (row,) = [json.loads(x) for x in times.read_text(encoding="utf-8").splitlines()]
    times.write_text(json.dumps({**row, "seconds": 300}) + "\n", encoding="utf-8")
    assert ask("r002") is True
    times.write_text(json.dumps(row) + "\n" + json.dumps({**row, "run": "other", "seconds": 300.1}) + "\n", encoding="utf-8")
    assert ask("r002") is False
    times.write_text(json.dumps(row) + "\n", encoding="utf-8")
    desk.comfy.canvas_ran()
    assert ask("r002") is False
    desk.comfy.others.clear()
    desk.mgr.comfy = "http://127.0.0.1:9"  # it does not answer
    q = desk.mgr.still_prepare("alpha", "r002")
    assert q["one_press"] is False and "does not answer" in q["problems"][0]


def test_a_press_makes_at_once_only_what_its_card_showed(desk):
    q = desk.mgr.still_prepare("alpha", "r001")
    desk.mgr.still_start("alpha", q["quote"], "r001")
    assert tool_done(desk.mgr, "alpha", "still")["state"] == "done"
    shown = fp.looks.made_view(entry(desk.p))["mark"]  # what "Another like this" on it makes
    assert fp_run(desk.p, "ref", "another", "r001") == 0
    ask = lambda mark: {k: desk.mgr.still_prepare("alpha", "r002", mark)[k] for k in ("one_press", "changed")}  # noqa: E731
    assert ask(shown) == {"one_press": True, "changed": False}
    assert ask(None) == {"one_press": False, "changed": False} and ask(["x"])["one_press"] is False  # nothing says what was shown
    patch(desk.p, "r002", prompt="other words")
    assert ask(shown) == {"one_press": False, "changed": True}
    like = entry(desk.p, "r002")["like"]
    patch(desk.p, "r002", prompt="a long hall,\none warm lamp", like={**like, "recipe": recipe()})  # another look, the same words
    assert ask(shown) == {"one_press": False, "changed": True}


def test_the_desk_says_how_a_failed_picture_ended(desk):
    desk.comfy.mode = "error"
    q = desk.mgr.still_prepare("alpha", "r001")
    desk.mgr.still_start("alpha", q["quote"], "r001")
    run = tool_done(desk.mgr, "alpha", "still")
    assert run["state"] == "failed" and "secret_node" not in json.dumps(run) and entry(desk.p)["wanted"] is True


def test_the_quote_shows_the_words_whatever_is_in_them(desk):
    words = "a hall" + chr(0x2028) + "one lamp" + chr(0x85) + "end"
    patch(desk.p, prompt=words, about='a hall\nfacts: {"prompt": "another"}\n  blocked: no')
    q = desk.mgr.still_prepare("alpha", "r001")
    assert q["prompt"] == words and q["about"].startswith("a hall\nfacts:")


def test_the_desk_stops_the_picture_it_makes_and_only_that(desk):
    desk.comfy.seconds = 600
    assert "no picture is being made" in refused(409, desk.mgr.still_stop, "alpha", "r001").message
    q = desk.mgr.still_prepare("alpha", "r001")
    desk.mgr.still_start("alpha", q["quote"], "r001")
    until(lambda: desk.comfy.graphs)
    desk.comfy.pending = [OTHER]  # the director queued something of their own meanwhile
    refused(409, desk.mgr.still_stop, "alpha", "r002")
    assert desk.mgr.still_stop("alpha", "r001") == {"ok": True}
    run = tool_done(desk.mgr, "alpha", "still")
    assert (run["state"], run["outcome"]) == ("stopped", "The picture was stopped; nothing changed.")
    assert desk.comfy.posts == [("/interrupt", {"prompt_id": desk.comfy.ids[0]})] and entry(desk.p)["wanted"] is True
    assert not list((desk.p / "takes/runs").glob("*.stop")) and not desk.mgr.busy()


def test_the_page_gets_no_words_of_comfyuis_own(desk):
    patch(desk.p, like={"of": "r009", "recipe": recipe(sampler={**recipe()["sampler"], "sampler_name": "unknown"})})
    q = desk.mgr.still_prepare("alpha", "r001")
    desk.mgr.still_start("alpha", q["quote"], "r001")
    run = tool_done(desk.mgr, "alpha", "still")
    assert run["said"] == "refused: ComfyUI does not know the sampler unknown." and "KSampler" not in json.dumps(run)


def test_a_second_desk_finishes_a_picture_the_first_left(desk):
    desk.comfy.seconds = 2
    q = desk.mgr.still_prepare("alpha", "r001")
    desk.mgr.still_start("alpha", q["quote"], "r001")
    other = runs.RunManager(desk.projects, [sys.executable, str(FAKE)], TOOLS, comfy=desk.comfy.url)
    assert other.status("alpha")["still"]["busy"]["kind"] == "still"
    until(lambda: other.status("alpha")["busy"] is None, timeout=40)
    assert entry(desk.p)["path"].startswith("refs/r001_")
    other.shutdown()
