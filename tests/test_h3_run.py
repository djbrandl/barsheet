"""Tests for scripts/film_production/h3_run.py: the local H3 executor.

A stand-in h3_studio script (written into the temp folder) and a stand-in ComfyUI HTTP server on an ephemeral port.
The real h3_studio is never run, port 8000 is never touched, nothing is sent anywhere.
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
from test_targets import add_chain, add_job, build, load, save, touch  # noqa: E402

STUB = '''import os, sys
args = sys.argv[1:]
with open(os.environ["STUB_MARKER"], "a", encoding="utf-8") as fh:
    fh.write(" ".join(args) + " | COMFY_URL=" + os.environ.get("COMFY_URL", "") + "\\n")
print("grade lock: on")
if os.environ.get("STUB_FAIL"):
    print("ComfyUI said no")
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
        self.stops = None  # a list: a job may be taken out, and what was asked is kept here
        owner = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/history?max_items=1":
                    body = json.dumps(dict(list(owner.history.items())[-1:])).encode()
                elif self.path == "/queue":
                    body = json.dumps({"queue_running": owner.running, "queue_pending": owner.pending}).encode()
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
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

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
    stub = touch(tmp_path / "stub_h3_studio.py", STUB)
    marker = tmp_path / "marker.txt"
    comfy = Comfy()
    monkeypatch.setenv("STUB_MARKER", str(marker))
    monkeypatch.setenv("FILM_H3_STUDIO", str(stub))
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
    monkeypatch.setattr(fp, "run_gate", lambda job_dir, videos=(), strict=False: (False, "ledger: test gate says no"))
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
    assert "ledger: take j1/1 registered (pending) $0.00" in out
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
    assert code == h3_run.EXIT_FAILED == 4 and "failed: h3_studio exited 2" in out
    assert takes(env) == [] and "ComfyUI said no" in logs(env)[0].read_text(encoding="utf-8")


def job(pid: str, prefix: str, client: str = "x") -> list:
    return [1, pid, {"9": {"class_type": "VHS_VideoCombine", "inputs": {"filename_prefix": prefix}}}, {"client_id": client}, []]


@pytest.mark.parametrize("waits", [False, True])
def test_a_stop_ends_the_render_and_takes_only_its_own_job_out(env, capsys, waits):
    env.stub.write_text("import time\nprint('sent', flush=True)\ntime.sleep(60)\n", encoding="utf-8")
    env.comfy.stops = []
    stop, mine, other = env.p / "stop", job("mine", "h3_studio/clip"), job("other", "barsheet/clip")

    def press():
        until = time.monotonic() + 20
        while time.monotonic() < until and not logs(env):
            time.sleep(0.05)
        env.comfy.running, env.comfy.pending = ([other], [mine]) if waits else ([mine], [other])
        stop.touch()

    threading.Thread(target=press, daemon=True).start()
    code, out = run(env, "--go", f"--stop-file={stop}", capsys=capsys)
    assert code == h3_run.EXIT_STOPPED and "stopped: the render was stopped; no take was made" in out and "may still" not in out
    assert env.comfy.stops == [("/queue", {"delete": ["mine"]}) if waits else ("/interrupt", {"prompt_id": "mine"})]
    assert [x[1] for x in env.comfy.running + env.comfy.pending] == ["other"]
    assert takes(env) == [] and not stop.exists()


def test_a_render_that_ended_by_itself_is_a_take_though_stop_was_pressed(env, capsys, monkeypatch):
    monkeypatch.setattr(h3_run, "STOP_LOOK_S", 30)  # the press comes between two looks
    env.stub.write_text(STUB + f"open(r'{env.p / 'stop'}', 'w').close()\n", encoding="utf-8")
    code, out = run(env, "--go", f"--stop-file={env.p / 'stop'}", capsys=capsys)
    assert code == 0 and len(takes(env)) == 1 and not (env.p / "stop").exists()


def test_the_jobs_of_a_chain_are_known_by_who_sent_them(env):
    env.comfy.running, env.comfy.pending = [job("a", "h3_studio/clip")], [job("b", "video/x", "longtake")]
    c = h3_run.comfy_.Comfy(env.comfy.url)
    assert h3_run.our_jobs(c, True) == ["b"] and h3_run.our_jobs(c, False) == ["a"]


def test_a_job_of_the_same_tool_behind_it_stays(env):
    env.comfy.stops = []
    env.comfy.running, env.comfy.pending = [job("mine", "h3_studio/clip")], [[2, *job("later", "h3_studio/clip")[1:]]]
    assert h3_run.end_jobs(env.comfy.url, False) is True
    assert env.comfy.stops == [("/interrupt", {"prompt_id": "mine"})] and [x[1] for x in env.comfy.pending] == ["later"]


def test_go_without_an_output_file_is_a_failure(env, capsys, monkeypatch):
    monkeypatch.setenv("STUB_NO_FILE", "1")
    code, out = run(env, "--go", capsys=capsys)
    assert code == 4 and "h3_studio wrote no take" in out and takes(env) == []


# --------------------------------------------------------------------------- a chained job (stand-in long-take runner)
STUB_LT = r'''import json, os, sys
from pathlib import Path


class Stop(Exception):
    pass


def load_spec(path):
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    if os.environ.get("LT_MODE") == "badspec":
        raise Stop("spec problems:\n  scene 2: beat is empty")
    return {"n": spec["scene_count"], "start": 1}


def budget(pf, args):
    return f"GPU budget: this job ~{1.2 + 2.6 * pf['n']:.1f} min (stopped at {7 * pf['n']} min)"


def main():
    args = sys.argv[1:]
    with open(os.environ["STUB_MARKER"], "a", encoding="utf-8") as fh:
        fh.write("longtake " + " ".join(args) + "\n")
    mode = os.environ.get("LT_MODE", "ok")
    pf = load_spec(args[0])
    print(f"longtake_x: {pf['n']} scenes")
    if mode == "invalid":
        print("VALIDATION FAILED:\n  class X missing")
        sys.exit(2)
    print("VALIDATION PASSED: 40 nodes, 0 warnings, 0 errors")
    print(budget(pf, None))
    if "--dry-run" in args:
        print("GPU gate right now: free (dry run: nothing freed, nothing queued)")
        return
    out = Path(os.environ["LT_OUT"])
    out.mkdir(parents=True, exist_ok=True)
    print("=" * 20)
    if mode == "none":
        print("stopped: queue became busy before /free")
        print("HANDOVER: no take to hand over")
        print("GPU time used: 0.0 min over 0 jobs queued")
        sys.exit(1)
    take = out / "run_1.mp4"
    take.write_bytes(b"24 fps take")
    (out / "run_1_qc.txt").write_bytes(b"qc report")
    if mode == "no48":
        print(f"HANDOVER: {take}  [QC FAIL (first failing scene 2)]")
        print("  48 fps copy FAILED (cadence): none kept; the deliverable is the 24 fps take below")
        print(f"  24 fps take: {take}")
    else:
        (out / "run_1_48fps.mp4").write_bytes(b"48 fps copy")
        print(f"HANDOVER: {take}  [QC PASS]")
        print(f"  deliverable (48 fps, RIFE 4.26 x2 of the 24 fps take below, all 48 fps proofs held): "
              f"{out / 'run_1_48fps.mp4'}")
        print(f"  24 fps take: {take}")
    print(f"  QC report: {out / 'run_1_qc.txt'}")
    print("GPU time used: 9.3 min over 1 job queued")


if __name__ == "__main__":
    main()
'''


@pytest.fixture
def chain(tmp_path, monkeypatch):
    p = build(tmp_path)
    add_chain(p)
    L = fp.Ledger(str(p)).load()
    sc = fp.find_scene(L.data, "s01")
    _, problems = targets.write_package(L, sc, sc["jobs"][0])
    assert problems == []
    stub = touch(tmp_path / "stub_run_longtake.py", STUB_LT)
    marker, out = tmp_path / "marker.txt", tmp_path / "output"
    comfy = Comfy()
    monkeypatch.setenv("STUB_MARKER", str(marker))
    monkeypatch.setenv("FILM_LONGTAKE", str(stub))
    monkeypatch.setenv("COMFY_URL", comfy.url)
    monkeypatch.setenv("LT_OUT", str(out))
    for k in ("FILM_DESK_PANEL", "LT_MODE"):
        monkeypatch.delenv(k, raising=False)
    e = SimpleNamespace(p=p, jdir=p / "jobs" / "c1", stub=stub, marker=marker, out=out, comfy=comfy,
                        calls=lambda: marker.read_text(encoding="utf-8").splitlines() if marker.exists() else [])
    yield e
    comfy.close()


def chain_takes(e) -> list[dict]:
    return load(e.p)["scenes"][0]["jobs"][0]["takes"]


def test_chain_dry_run_runs_the_spec_check_not_the_runner(chain, capsys):
    before = sorted(x.name for x in chain.jdir.iterdir())
    code, out = run(chain, capsys=capsys)
    assert code == 0
    spec = chain.jdir / "longtake_spec.generated.json"
    assert f"-X utf8 {chain.stub} {spec}" in out and "--auto-reroll" not in out
    assert "chain of 3 segments x 209 frames at 512x1024, 20 steps -> 549 frames, 22.88 s" in out
    assert "spec check PASSED (the runner's load_spec)" in out and "GPU budget: this job ~9.0 min" in out
    assert "runner check: not run (the runner's own dry run reads ComfyUI's /object_info" in out
    assert chain.calls() == [] and sorted(x.name for x in chain.jdir.iterdir()) == before


def test_chain_dry_run_spec_check_failing(chain, capsys, monkeypatch):
    monkeypatch.setenv("LT_MODE", "badspec")
    code, out = run(chain, capsys=capsys)
    assert code == 0 and "spec check FAILED: spec problems:   scene 2: beat is empty" in out


def test_chain_runner_check_passing_and_failing(chain, capsys, monkeypatch):
    code, out = run(chain, "--runner-check", capsys=capsys)
    assert code == 0
    assert chain.calls() == [f"longtake {chain.jdir / 'longtake_spec.generated.json'} --dry-run"]
    assert "runner check: VALIDATION PASSED: 40 nodes, 0 warnings, 0 errors; GPU budget: this job ~9.0 min" in out
    monkeypatch.setenv("LT_MODE", "invalid")
    code, out = run(chain, "--runner-check", capsys=capsys)
    assert code == 0 and "runner check: VALIDATION FAILED:" in out
    assert chain_takes(chain) == [] and not list(chain.jdir.glob("h3_run_*.log"))


def test_chain_runner_check_refused_in_a_panel_turn(chain, capsys, monkeypatch):
    monkeypatch.setenv("FILM_DESK_PANEL", "")
    code, out = run(chain, "--runner-check", capsys=capsys)
    assert code == 3 and "long-take runner's check" in out and chain.calls() == []


def test_chain_go_copies_the_handover_deliverable_into_the_job(chain, capsys):
    code, out = run(chain, "--go", capsys=capsys)
    assert code == 0, out
    assert chain.calls() == [f"longtake {chain.jdir / 'longtake_spec.generated.json'}"]  # no --dry-run, no --auto-reroll
    [t] = chain_takes(chain)
    assert t["path"] == "jobs/c1/take_1.mp4" and t["usd"] == 0
    assert (chain.jdir / "take_1.mp4").read_bytes() == b"48 fps copy"
    assert (chain.jdir / "take_1_24fps.mp4").read_bytes() == b"24 fps take"
    assert (chain.jdir / "take_1_qc.txt").read_bytes() == b"qc report"
    assert not list(chain.jdir.glob("*.tmp"))
    note = t["notes"][-1]["text"]
    assert f"the take take_1.mp4 is a copy of the 48 fps copy, {fp.posix(chain.out / 'run_1_48fps.mp4')}" in note
    assert f"24 fps take take_1_24fps.mp4 (copy of {fp.posix(chain.out / 'run_1.mp4')})" in note
    assert f"QC report take_1_qc.txt (copy of {fp.posix(chain.out / 'run_1_qc.txt')})" in note
    assert "QC PASS" in note and "GPU time used: 9.3 min over 1 job queued" in note
    [log] = chain.jdir.glob("h3_run_*.log")
    text = log.read_text(encoding="utf-8")
    assert "HANDOVER: " in text and "registered (pending)" in text


def test_chain_go_never_copies_over_an_existing_take(chain, capsys):
    touch(chain.jdir / "take_1.mp4", b"older file")
    assert run(chain, "--go", capsys=capsys)[0] == 0
    assert (chain.jdir / "take_1.mp4").read_bytes() == b"older file"
    [t] = chain_takes(chain)
    assert t["path"] == "jobs/c1/take_2.mp4" and (chain.jdir / "take_2_qc.txt").is_file()


def test_chain_go_without_48fps_registers_the_24fps_take(chain, capsys, monkeypatch):
    monkeypatch.setenv("LT_MODE", "no48")
    code, out = run(chain, "--go", capsys=capsys)
    assert code == 0, out
    [t] = chain_takes(chain)
    assert t["path"] == "jobs/c1/take_1.mp4" and (chain.jdir / "take_1.mp4").read_bytes() == b"24 fps take"
    note = t["notes"][-1]["text"]
    assert "a copy of the 24 fps take" in note and "24 fps take: the take itself" in note
    assert not (chain.jdir / "take_1_24fps.mp4").exists()


def test_chain_go_copy_failure_registers_nothing(chain, capsys, monkeypatch):
    def broken(src, dst):
        raise OSError("disk full")
    monkeypatch.setattr(h3_run, "copy_beside", broken)
    code, out = run(chain, "--go", capsys=capsys)
    src = fp.posix(chain.out / "run_1_48fps.mp4")
    assert code == h3_run.EXIT_UNREGISTERED == 5
    assert f"rendered but not registered: the runner's take {src} could not be copied into the job folder" in out
    assert chain_takes(chain) == [] and not (chain.jdir / "take_1.mp4").exists()
    [log] = chain.jdir.glob("h3_run_*.log")
    assert src in log.read_text(encoding="utf-8") and "disk full" not in out


def test_chain_go_with_no_take_registers_nothing(chain, capsys, monkeypatch):
    monkeypatch.setenv("LT_MODE", "none")
    code, out = run(chain, "--go", capsys=capsys)
    assert code == 4 and "the runner handed over no take" in out and chain_takes(chain) == []
    monkeypatch.setenv("LT_MODE", "invalid")
    code, out = run(chain, "--go", capsys=capsys)
    assert code == 4 and "the runner printed no HANDOVER" in out and chain_takes(chain) == []


def test_chain_go_keeps_every_refusal(chain, capsys):
    chain.comfy.running = [["x"]]
    code, out = run(chain, "--go", capsys=capsys)
    assert code == 3 and "queue is not empty" in out and chain.calls() == []
    chain.comfy.running = []
    touch(chain.p / "refs/p2.png", b"other")
    code, out = run(chain, "--go", capsys=capsys)
    assert code == 3 and "segment 2 panel r011 refs/p2.png changed" in out and chain.calls() == []


def test_chain_go_refused_when_the_spec_file_was_edited(chain, capsys):
    spec = chain.jdir / "longtake_spec.generated.json"
    data = json.loads(spec.read_text(encoding="utf-8"))
    data["steps"] = 30
    spec.write_text(json.dumps(data), encoding="utf-8")
    code, out = run(chain, "--go", capsys=capsys)
    assert code == 3 and "longtake_spec.generated.json is missing or differs from the package" in out


def test_real_runner_refused_on_another_comfy_address(chain, capsys, monkeypatch):
    monkeypatch.setenv("FILM_LONGTAKE", str(h3_run.real_longtake()))
    code, out = run(chain, "--go", capsys=capsys)  # COMFY_URL is the stand-in's ephemeral port
    assert code == 3 and "the long-take runner talks only to http://127.0.0.1:8000" in out


def test_parse_handover_shapes():
    assert h3_run.parse_handover(["x", "y"]) is None
    assert h3_run.parse_handover(["HANDOVER: no take to hand over", "GPU time used: 0.0 min over 0 jobs queued"]) == \
        {"take": False, "head": "HANDOVER: no take to hand over", "gpu": "GPU time used: 0.0 min over 0 jobs queued"}
    ho = h3_run.parse_handover(["HANDOVER (best of 2 takes): C:/o/t.mp4  [no QC verdict]",
                                "  no 48 fps copy: QC did not finish, and the 48 fps step runs only after it",
                                "GPU time used: at least 4.0 min over 2 jobs queued"])
    assert ho["deliverable"] == "C:/o/t.mp4" and ho["verdict"] == "no QC verdict" and "QC did not finish" in ho["kind"]
    ho = h3_run.parse_handover(["HANDOVER: C:/o/t.mp4  [QC PASS]",
                                "  24 fps take: C:/o/t_cadence_fixed.mp4 (held-frame repaired copy, all repair proofs held)",
                                "  QC report: C:/o/t_qc.txt"])
    assert ho["deliverable"] == "C:/o/t_cadence_fixed.mp4" and ho["qc"] == "C:/o/t_qc.txt"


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
