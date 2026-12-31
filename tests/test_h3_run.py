"""Tests for scripts/film_production/h3_run.py: the local H3 executor.

A stand-in renderer (written into the temp folder) and a stand-in ComfyUI HTTP server on an ephemeral port.
The real renderer is never run, port 8000 is never touched, nothing is sent anywhere.
"""
from __future__ import annotations

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "tests"))

from film_production import fp, h3_run, targets  # noqa: E402
from standin_h3 import offers  # noqa: E402
from test_targets import add_chain, add_job, build, load, save, touch  # noqa: E402
import patch_fp  # noqa: E402

STUB = '''import os, sys
args = sys.argv[1:]
with open(os.environ["STUB_MARKER"], "a", encoding="utf-8") as fh:
    fh.write(" ".join(args) + " | COMFY_URL=" + os.environ.get("COMFY_URL", "") + "\\n")
if os.environ.get("STUB_FAIL"):
    print("ComfyUI's own words: OutOfMemoryError at C:/x")
    print("no version: ComfyUI is busy, so nothing was queued")
    sys.exit(2)
out = args[args.index("--out") + 1]
if not os.environ.get("STUB_NO_FILE"):
    open(out, "wb").write(b"mp4 bytes")
print("video I2VA 1344x768 124f draft steps=10 seed 7: " + out)
'''


class Comfy:
    """GET /queue answers {queue_running, queue_pending}, GET /history?max_items=1 the newest of `history` ({id: job});
    anything else is recorded and refused."""

    def __init__(self):
        self.running, self.pending, self.other = [], [], []
        self.history = {}
        self.offers = None
        self.stops = None  # a list: a job may be taken out, and what was asked is kept here
        owner = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/history?max_items=1":
                    body = json.dumps(dict(list(owner.history.items())[-1:])).encode()
                elif self.path == "/queue":
                    body = json.dumps({"queue_running": owner.running, "queue_pending": owner.pending}).encode()
                elif self.path.startswith("/object_info/"):  # what it has; None: it does not say
                    kind = self.path.rsplit("/", 1)[1]
                    if owner.offers is None:
                        self.send_response(404)
                        self.end_headers()
                        return
                    body = json.dumps({kind: owner.offers[kind]} if kind in owner.offers else {}).encode()
                else:
                    owner.other.append(("GET", self.path))
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if owner.stops is not None and self.path in ("/queue", "/interrupt"):
                    owner.stops.append((self.path, json.loads(body)))
                    gone = json.loads(body)
                    gone = gone.get("delete") or [gone.get("prompt_id")]
                    owner.running = [x for x in owner.running if x[1] not in gone]
                    owner.pending = [x for x in owner.pending if x[1] not in gone]
                    self.send_response(200)
                    self.end_headers()
                    return
                owner.other.append(("POST", self.path))
                self.send_response(405)
                self.end_headers()

            def log_message(self, *a):
                pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def env(tmp_path, monkeypatch):
    p = build(tmp_path)
    add_job(p, "j1", refs=[("r001", "first")])
    L = fp.Ledger(str(p)).load()
    sc = fp.find_scene(L.data, "s01")
    _, problems = targets.write_package(L, sc, sc["jobs"][0])
    assert problems == []
    stub = touch(tmp_path / "stub_h3_render.py", STUB)
    marker = tmp_path / "marker.txt"
    comfy = Comfy()
    monkeypatch.setenv("STUB_MARKER", str(marker))
    monkeypatch.setenv("FILM_H3_RENDER", str(stub))
    monkeypatch.setenv("COMFY_URL", comfy.url)
    for k in ("FILM_DESK_PANEL", "STUB_FAIL", "STUB_NO_FILE"):
        monkeypatch.delenv(k, raising=False)
    e = SimpleNamespace(p=p, jdir=p / "jobs" / "j1", stub=stub, marker=marker, comfy=comfy,
                        calls=lambda: marker.read_text(encoding="utf-8").splitlines() if marker.exists() else [])
    yield e
    comfy.close()


def run(e, *extra, capsys=None):
    code = h3_run.main([str(e.jdir), *extra])
    out = capsys.readouterr() if capsys else None
    return code, (out.out + out.err) if out else ""


def takes(e) -> list[dict]:
    return load(e.p)["scenes"][0]["jobs"][0]["takes"]


def logs(e) -> list[Path]:
    return sorted(e.jdir.glob("h3_run_*.log"))


# --------------------------------------------------------------------------- dry run
def test_dry_run_prints_the_command_and_writes_nothing(env, capsys):
    before = sorted(x.name for x in env.jdir.iterdir())
    code, out = run(env, capsys=capsys)
    assert code == 0
    assert "video" in out and str(env.stub) in out and "--first" in out and "--prompt-file" in out
    assert f"--out {env.jdir / 'take_1.mp4'}" in out
    assert f"comfyui: {env.comfy.url} reachable; queue 0 running, 0 pending (nothing running)" in out
    assert "dry run: nothing started, nothing written" in out and "would be refused" not in out
    assert sorted(x.name for x in env.jdir.iterdir()) == before and env.calls() == [] and takes(env) == []
    assert env.comfy.other == []


def test_dry_run_reports_comfy_down_and_busy(env, capsys, monkeypatch):
    env.comfy.running, env.comfy.pending = [["x"]], [["y"], ["z"]]
    code, out = run(env, capsys=capsys)
    assert code == 0 and "queue 1 running, 2 pending (a job is running)" in out
    monkeypatch.setenv("COMFY_URL", "http://127.0.0.1:9")
    code, out = run(env, capsys=capsys)
    assert code == 0 and "comfyui: http://127.0.0.1:9 is not reachable" in out


def test_what_comfyui_does_not_have_is_named_before_anything_starts(env, capsys):
    env.comfy.offers = offers()
    assert "would be refused" not in run(env, capsys=capsys)[1]
    env.comfy.offers["LoraLoaderModelOnly"]["input"]["required"]["lora_name"] = [[]]
    want = ("ComfyUI has no minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors. It goes into ComfyUI's models/loras and comes from "
            "huggingface.co/Comfy-Org/MiniMax-H3.")
    code, out = run(env, capsys=capsys)
    assert code == 0 and want in out and "would be refused" in out
    code, out = run(env, "--go", capsys=capsys)
    assert code == 3 and want in out and env.calls() == []


def test_comfy_option_overrides_the_environment(env, capsys, monkeypatch):
    monkeypatch.setenv("COMFY_URL", "http://127.0.0.1:9")
    code, out = run(env, "--comfy", env.comfy.url, capsys=capsys)
    assert code == 0 and f"{env.comfy.url} reachable" in out


# --------------------------------------------------------------------------- refusals
@pytest.mark.parametrize("value", ["", "1"])
def test_go_refused_in_a_panel_turn_before_reading_anything(env, capsys, monkeypatch, value):
    monkeypatch.setenv("FILM_DESK_PANEL", value)
    code = h3_run.main([str(env.p / "no_such_folder"), "--go"])
    out = capsys.readouterr().out
    assert code == h3_run.EXIT_REFUSED == 3
    assert out.strip() == ("refused: a local render cannot be started from a conversation on the desk. "
                           "The director starts it.")
    assert env.calls() == []


def test_dry_run_is_allowed_in_a_panel_turn(env, capsys, monkeypatch):
    monkeypatch.setenv("FILM_DESK_PANEL", "")
    assert run(env, capsys=capsys)[0] == 0


def test_go_refused_when_the_queue_is_not_empty(env, capsys):
    env.comfy.pending = [["y"]]
    code, out = run(env, "--go", capsys=capsys)
    assert code == 3 and "refused: ComfyUI's queue is not empty (0 running, 1 pending)" in out
    assert env.calls() == [] and logs(env) == [] and takes(env) == []


def test_go_refused_when_comfy_is_unreachable(env, capsys, monkeypatch):
    monkeypatch.setenv("COMFY_URL", "http://127.0.0.1:9")
    code, out = run(env, "--go", capsys=capsys)
    assert code == 3 and "refused: ComfyUI is not reachable" in out and env.calls() == []


def test_go_refused_when_the_package_has_problems(env, capsys):
    led = load(env.p)
    led["scenes"][0]["jobs"][0]["duration_s"] = 22
    save(env.p, led)
    L = fp.Ledger(str(env.p)).load()
    sc = fp.find_scene(L.data, "s01")
    targets.write_package(L, sc, sc["jobs"][0])
    code, out = run(env, "--go", capsys=capsys)
    assert code == 3 and "refused: package problem: 22 s is too long for one H3 take" in out and env.calls() == []


def test_go_refused_when_a_file_changed_since_compile(env, capsys):
    touch(env.p / "refs/first.png", b"another picture")
    code, out = run(env, "--go", capsys=capsys)
    assert code == 3 and "refused: changed since the package was written: r001 refs/first.png changed" in out
    assert env.calls() == []


def test_go_refused_when_the_package_or_the_ledger_names_a_prompt_outside_the_world(env, capsys, tmp_path):
    """Both can come out of an archive; the file is not read."""
    private = touch(tmp_path / "elsewhere/private.txt", "Nobody else reads this.\n")
    pf = env.jdir / "package.json"
    pkg = json.loads(pf.read_text(encoding="utf-8"))
    pkg["prompt"] = {**pkg["prompt"], "path": str(private), "sha1": fp.file_sha1(private)}
    pf.write_text(json.dumps(pkg), encoding="utf-8")
    code, out = run(env, "--go", capsys=capsys)
    assert code == 3 and "the prompt it names lies outside this world" in out
    led = load(env.p)
    jb = next(j for sc in led["scenes"] for j in sc["jobs"] if j["id"] == env.jdir.name)
    jb["prompt"]["versions"][-1].update(path=str(private), sha1=fp.file_sha1(private))
    save(env.p, led)
    fp.main(["package", str(env.p), env.jdir.name, "--write"])
    code, out = run(env, "--go", capsys=capsys)
    assert code == 3 and f"The prompt of {env.jdir.name} lies outside this world. Write a new version." in out
    assert "Nobody" not in out and env.calls() == []


def test_go_refused_when_the_ledger_changed_since_compile(env, capsys):
    led = load(env.p)
    led["scenes"][0]["jobs"][0]["duration_s"] = 6
    save(env.p, led)
    code, out = run(env, "--go", capsys=capsys)
    assert code == 3 and "refused: the ledger changed since the package was written (" in out
    assert "duration_s" in out and "): fp package" in out and env.calls() == []


def test_go_refused_naming_the_h3_setting_that_changed(env, capsys):
    led = load(env.p)
    led["scenes"][0]["jobs"][0]["h3"]["final"] = True
    save(env.p, led)
    L = fp.Ledger(str(env.p)).load()
    sc = fp.find_scene(L.data, "s01")
    drift = fp.package_drift(L, sc, sc["jobs"][0])
    assert "h3.final" in drift and "h3.steps" in drift
    code, out = run(env, "--go", capsys=capsys)
    assert code == 3 and "h3.final" in out and "h3.steps" in out and env.calls() == [] and takes(env) == []


def test_matching_package_has_no_drift_and_runs(env, capsys):
    L = fp.Ledger(str(env.p)).load()
    sc = fp.find_scene(L.data, "s01")
    assert fp.package_drift(L, sc, sc["jobs"][0]) == []
    code, out = run(env, "--go", capsys=capsys)
    assert code == 0 and "ledger changed" not in out and len(takes(env)) == 1


def test_go_refused_when_the_run_gate_fails(env, capsys, monkeypatch):
    patch_fp.put(monkeypatch, "run_gate", lambda job_dir, videos=(), strict=False: (False, "ledger: test gate says no"))
    code, out = run(env, "--go", capsys=capsys)
    assert code == 3 and "refused: ledger: test gate says no" in out and env.calls() == []


def test_bad_input_exits_1(env, capsys):
    (env.jdir / "package.json").unlink()
    code, out = run(env, capsys=capsys)
    assert code == 1 and "no package.json" in out
    touch(env.jdir / "package.json", json.dumps({"schema": "film_package/v1", "target": "seedance"}))
    code, out = run(env, capsys=capsys)
    assert code == 1 and "not h3; its runner is pipelines/film/tools/seedance_http.py" in out
    assert "Traceback" not in out


# --------------------------------------------------------------------------- the run
def test_go_renders_registers_and_logs(env, capsys):
    code, out = run(env, "--go", capsys=capsys)
    assert code == 0, out
    take = env.jdir / "take_1.mp4"
    assert take.read_bytes() == b"mp4 bytes"
    calls = env.calls()
    assert len(calls) == 1 and calls[0].startswith("video --prompt-file") and f"COMFY_URL={env.comfy.url}" in calls[0]
    assert "--first" in calls[0] and f"--out {take}" in calls[0]
    t = takes(env)
    assert len(t) == 1 and t[0]["usd"] == 0 and t[0]["verdict"] == "pending" and t[0]["path"] == "jobs/j1/take_1.mp4"
    assert t[0]["request_id"].startswith("h3-local-") and "runner h3-local" in t[0]["notes"][0]["text"]
    assert "ledger: version j1/1 registered (pending) $0.00" in out
    [log] = logs(env)
    text = log.read_text(encoding="utf-8")
    assert "start:" in text and "seed 7" in text and "registered (pending)" in text
    assert t[0]["request_id"] in text
    assert env.comfy.other == []  # h3_run itself only reads /queue


def test_two_runs_never_share_a_log_or_a_take(env, capsys):
    assert run(env, "--go", capsys=capsys)[0] == 0
    assert run(env, "--go", capsys=capsys)[0] == 0
    assert len(logs(env)) == 2 and len({x.name for x in logs(env)}) == 2
    assert [x["n"] for x in takes(env)] == [1, 2] and (env.jdir / "take_2.mp4").is_file()
    assert len({x["request_id"] for x in takes(env)}) == 2


def test_go_render_failure_exits_4_and_registers_nothing(env, capsys, monkeypatch):
    monkeypatch.setenv("STUB_FAIL", "1")
    code, out = run(env, "--go", capsys=capsys)
    assert code == h3_run.EXIT_FAILED == 4 and "failed: ComfyUI is busy, so nothing was queued; log" in out
    assert takes(env) == [] and "OutOfMemoryError at C:/x" in logs(env)[0].read_text(encoding="utf-8")


def job(pid: str, prefix: str, client: str = "x") -> list:
    return [1, pid, {"9": {"class_type": "SaveVideo", "inputs": {"filename_prefix": prefix}}}, {"client_id": client}, []]


@pytest.mark.parametrize("waits", [False, True])
def test_a_stop_ends_the_render_and_takes_only_its_own_job_out(env, capsys, waits):
    env.stub.write_text("import time\nprint('ComfyUI job: mine', flush=True)\ntime.sleep(60)\n", encoding="utf-8")
    env.comfy.stops = []
    stop, mine, other = env.p / "stop", job("mine", "barsheet_h3/clip"), job("other", "barsheet/clip")

    def press():
        until = time.monotonic() + 20
        while time.monotonic() < until and not any("ComfyUI job" in f.read_text(encoding="utf-8") for f in logs(env)):
            time.sleep(0.05)
        env.comfy.running, env.comfy.pending = ([other], [mine]) if waits else ([mine], [other])
        stop.touch()

    threading.Thread(target=press, daemon=True).start()
    code, out = run(env, "--go", f"--stop-file={stop}", capsys=capsys)
    assert code == h3_run.EXIT_STOPPED and "stopped: the render was stopped; no video was made" in out and "may still" not in out
    assert env.comfy.stops == [("/queue", {"delete": ["mine"]}) if waits else ("/interrupt", {"prompt_id": "mine"})]
    assert [x[1] for x in env.comfy.running + env.comfy.pending] == ["other"]
    assert takes(env) == [] and not stop.exists()


def test_a_render_that_ended_by_itself_is_a_take_though_stop_was_pressed(env, capsys, monkeypatch):
    monkeypatch.setattr(h3_run, "STOP_LOOK_S", 30)  # the press comes between two looks
    env.stub.write_text(STUB + f"open(r'{env.p / 'stop'}', 'w').close()\n", encoding="utf-8")
    code, out = run(env, "--go", f"--stop-file={env.p / 'stop'}", capsys=capsys)
    assert code == 0 and len(takes(env)) == 1 and not (env.p / "stop").exists()


def test_a_job_of_the_same_name_from_the_canvas_stays(env):
    """An earlier clip run again by hand has the renderer's own folder in it: only the id says whose a job is."""
    env.comfy.stops = []
    env.comfy.running, env.comfy.pending = [job("by_hand", "barsheet_h3/part_1")], [[2, *job("mine", "barsheet_h3/part_2")[1:]]]
    assert h3_run.end_job(env.comfy.url, "mine") is True
    assert env.comfy.stops == [("/queue", {"delete": ["mine"]})] and [x[1] for x in env.comfy.running] == ["by_hand"]
    assert h3_run.end_job(env.comfy.url, None) is True and len(env.comfy.stops) == 1  # it had sent nothing yet


def test_go_without_an_output_file_is_a_failure(env, capsys, monkeypatch):
    monkeypatch.setenv("STUB_NO_FILE", "1")
    code, out = run(env, "--go", capsys=capsys)
    assert code == 4 and "the renderer wrote no video" in out and takes(env) == []


# --------------------------------------------------------------------------- one long take
@pytest.fixture
def chain(env):
    add_chain(env.p)
    L = fp.Ledger(str(env.p)).load()
    sc = fp.find_scene(L.data, "s01")
    _, problems = targets.write_package(L, sc, next(j for j in sc["jobs"] if j["id"] == "c1"))
    assert problems == []
    env.jdir = env.p / "jobs" / "c1"
    env.spec = env.jdir / "longtake_spec.generated.json"
    return env


def chain_takes(e) -> list[dict]:
    return next(j for j in load(e.p)["scenes"][0]["jobs"] if j["id"] == "c1")["takes"]


def test_chain_dry_run_says_what_it_makes_and_writes_nothing(chain, capsys):
    before = sorted(x.name for x in chain.jdir.iterdir())
    code, out = run(chain, capsys=capsys)
    assert code == 0 and f"{chain.stub} chain {chain.spec} --out {chain.jdir / 'take_1.mp4'}" in out
    assert "chain of 3 segments x 209 frames at 512x1024, 20 steps -> 549 frames, 22.88 s" in out and "would be refused" not in out
    assert chain.calls() == [] and sorted(x.name for x in chain.jdir.iterdir()) == before


def test_chain_go_renders_and_registers_its_take(chain, capsys):
    code, out = run(chain, "--go", capsys=capsys)
    assert code == 0, out
    assert [x.split(" | ")[0] for x in chain.calls()] == [f"chain {chain.spec} --out {chain.jdir / 'take_1.mp4'} --parts {chain.jdir / 'take_1.parts'}"]
    [t] = chain_takes(chain)
    assert t["path"] == "jobs/c1/take_1.mp4" and t["usd"] == 0 and t["verdict"] == "pending"


def test_a_long_take_needs_ffmpeg_and_the_reference_model(chain, capsys, monkeypatch):
    monkeypatch.setattr(h3_run.shutil, "which", lambda name: None)
    chain.comfy.offers = offers()
    chain.comfy.offers["UNETLoader"]["input"]["required"]["unet_name"] = [["minimax_h3_fl2va_pruned_int8_convrot.safetensors"]]
    code, out = run(chain, "--go", capsys=capsys)
    assert code == 3 and "joined with ffmpeg" in out and "ComfyUI has no minimax_h3_ref2va_pruned_int8_convrot.safetensors" in out
    assert "turbo" not in out and chain.calls() == []  # a part has all its steps


def test_chain_go_keeps_every_refusal(chain, capsys):
    chain.comfy.running = [["x"]]
    code, out = run(chain, "--go", capsys=capsys)
    assert code == 3 and "queue is not empty" in out and chain.calls() == []
    chain.comfy.running = []
    touch(chain.p / "refs/p2.png", b"other")
    code, out = run(chain, "--go", capsys=capsys)
    assert code == 3 and "segment 2 panel r011 refs/p2.png changed" in out and chain.calls() == []


def test_chain_go_refused_when_the_spec_file_was_edited(chain, capsys):
    data = json.loads(chain.spec.read_text(encoding="utf-8"))
    data["steps"] = 30
    chain.spec.write_text(json.dumps(data), encoding="utf-8")
    code, out = run(chain, "--go", capsys=capsys)
    assert code == 3 and "longtake_spec.generated.json is missing or differs from the package" in out


def test_abbreviated_go_is_not_go(env, capsys):
    with pytest.raises(SystemExit) as ex:  # argparse rejects it: no abbreviation
        h3_run.main([str(env.jdir), "--g"])
    assert ex.value.code == 2 and "unrecognized arguments: --g" in capsys.readouterr().err
    assert env.calls() == [] and takes(env) == []


def test_empty_panel_mark_refuses_go_and_abbreviation_cannot_bypass(env, capsys, monkeypatch):
    monkeypatch.setenv("FILM_DESK_PANEL", "")
    code, out = run(env, "--go", capsys=capsys)
    assert code == 3 and out.startswith("refused: a local render cannot be started from a conversation on the desk.")
    with pytest.raises(SystemExit) as ex:
        h3_run.main([str(env.jdir), "--g"])
    assert ex.value.code == 2 and env.calls() == [] and takes(env) == []
