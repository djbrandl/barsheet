"""Tests for scripts/film_production/desk/runs.py (the desk's paid take).

RunManager is driven directly over temp projects built with fp.py. The runner is tests/fake_seedance_runner.py only:
nothing is sent anywhere and nothing is spent. Nothing under projects/ is touched.
"""
from __future__ import annotations

import importlib.util
import json
import os
import math
import re
import shutil
import subprocess
import sys
import logging
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from world_file import read_world  # noqa: E402
from film_production import fp, review_run, takes  # noqa: E402

sys.path.insert(0, str(REPO / "tests"))

_spec = importlib.util.spec_from_file_location(
    "film_desk_runs", REPO / "scripts" / "film_production" / "desk" / "runs.py")
runs = importlib.util.module_from_spec(_spec)
sys.modules["film_desk_runs"] = runs
_spec.loader.exec_module(runs)
import comfy_canvas  # noqa: E402
import run_times  # noqa: E402
import runs_base  # noqa: E402
import runs_facts  # noqa: E402
import runs_local  # noqa: E402
import runs_paid  # noqa: E402
import runs_tools  # noqa: E402
import targets  # noqa: E402

FAKE = REPO / "tests" / "fake_seedance_runner.py"
TOOLS = REPO / "scripts" / "film_production"


# --------------------------------------------------------------------------- fixtures
def touch(path: Path, data: bytes | str = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    return path


def job_json(jdir: Path, route="fal-seedance", price=1.32, **inputs) -> None:
    spec = {"route": route, "inputs": {"prompt_file": "prompt.txt", "duration": 5, "resolution": "480p",
                                       "reference_videos": ["clip.mp4"], **inputs}}
    if price is not None:
        spec["price"] = {"usd": price}
    touch(jdir / "job.json", json.dumps(spec, indent=2))


def build(root: Path, name: str, cap: float | None = 10) -> Path:
    """One scene with an approved blockout, a ladder job j_a (no takes yet) and a history job j_old."""
    p = root / name
    assert fp.main(["init", str(p), "--title", name.title(), "--bpm", "120", "--length", "30"]) in (0, None)
    assert fp.main(["scene", str(p), "add", "s01", "--name", "One", "--purpose", "meet"]) in (0, None)
    touch(p / "blockout/s01/guide_v001.mp4", bytes(range(256)) * 8)
    for jid in ("j_a", "j_old"):
        touch(p / f"jobs/{jid}/clip.mp4", bytes(range(200)))
        touch(p / f"jobs/{jid}/prompt.txt", "A door opens.\n")
        job_json(p / "jobs" / jid)
    ledger = read_world(p)
    sc = ledger["scenes"][0]
    sc["artifacts"]["blockout"] = {"current": "v1", "versions": [
        {"v": "v1", "path": "blockout/s01/guide_v001.mp4", "note": "", "date": "2026-11-01T00:00:00Z",
         "verdict": "approved"}]}
    sc["jobs"] = [
        {"id": "j_a", "shots": [], "route": "fal-seedance", "duration_s": 5,
         "clip": {"path": "jobs/j_a/clip.mp4", "blockout": "v1"}, "prompt": {"current": None, "versions": []},
         "inputs": {"video": "jobs/j_a/clip.mp4", "images": 0, "audio": 0}, "takes": []},
        {"id": "j_old", "shots": [], "route": "fal-seedance", "duration_s": 5,
         "prompt": {"current": None, "versions": []}, "takes": []}]
    # j_a is a final: its files are there; that the scene has no beats, plan, stills or pre-vis is said, and stops nothing
    sc["jobs"][0]["prompt"] = {"current": "v1", "versions": [
        {"v": "v1", "path": "jobs/j_a/prompt.txt", "sha1": fp.file_sha1(p / "jobs/j_a/prompt.txt"),
         "verdict": "approved", "date": "2026-11-01T00:00:00Z", "note": ""}]}
    (p / "production.json").write_text(json.dumps(ledger, indent=2), encoding="utf-8")
    if cap is not None:
        assert takes.main(["log", str(p), "cap", "--job", "j_a", "--usd", str(cap)]) == 0
    return p


def job_takes(p: Path, jid: str = "j_a") -> list[dict]:
    led = read_world(p)
    return next(j for j in led["scenes"][0]["jobs"] if j["id"] == jid)["takes"]


def log_entries(p: Path) -> list[dict]:
    return [e for e in takes.read_log(p) if e.get("kind") is None]


@pytest.fixture
def desk(tmp_path, monkeypatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    alpha = build(projects, "alpha")
    marker = tmp_path / "marker.txt"
    monkeypatch.setenv("FAKE_RUNNER_MARKER", str(marker))
    monkeypatch.setenv("FAL_KEY", "test")  # for the runners written here, which the desk takes for real ones
    monkeypatch.setenv("FAKE_RUNNER_SECONDS", "0.3")
    monkeypatch.delenv("FAKE_RUNNER_MODE", raising=False)
    monkeypatch.delenv("FILM_DESK_PANEL", raising=False)
    mgr = runs.RunManager(projects, [sys.executable, str(FAKE)], TOOLS)
    d = SimpleNamespace(tmp=tmp_path, projects=projects, alpha=alpha, marker=marker, mgr=mgr,
                        calls=lambda word="--go": [ln for ln in (marker.read_text(encoding="utf-8").splitlines()
                                                                 if marker.exists() else []) if word in ln])
    yield d
    t0 = time.time()
    while mgr.busy() and time.time() - t0 < 30:  # let a runner finish before the temp folder goes
        time.sleep(0.1)
    mgr.shutdown()


def ready(mgr, project="alpha", job="j_a") -> dict:
    r = mgr.prepare(project, job)
    assert r["ok"], r
    return r["quote"]


def wait_done(mgr, project="alpha", timeout=30) -> dict:
    t0 = time.time()
    while time.time() - t0 < timeout:
        st = mgr.status(project)
        if st["run"] and st["run"]["state"] != "running" and not mgr.busy():
            return st["run"]
        time.sleep(0.1)
    raise AssertionError("the run did not end")


def refused(code: int, fn, *args) -> runs.RunError:
    with pytest.raises(runs.RunError) as ei:
        fn(*args)
    assert ei.value.code == code, (ei.value.code, ei.value.message)
    assert "Traceback" not in ei.value.message
    return ei.value


# --------------------------------------------------------------------------- prepare
def test_no_cap_is_refused_at_the_cap_stage(desk):
    build(desk.projects, "beta", cap=None)
    r = desk.mgr.prepare("beta", "j_a")
    assert r == {"ok": False, "stage": "cap", "lines": r["lines"]}
    assert any("REFUSED" in ln and "no dollar cap" in ln for ln in r["lines"])
    assert desk.calls("") == []  # the runner was never asked


def test_over_the_cap_is_refused(desk):
    build(desk.projects, "beta", cap=1.0)
    r = desk.mgr.prepare("beta", "j_a")
    assert not r["ok"] and r["stage"] == "cap"
    assert any("over the $1.00 cap" in ln for ln in r["lines"])


def test_the_runners_check_refuses(desk, monkeypatch):
    monkeypatch.setenv("FAKE_RUNNER_MODE", "notready")
    r = desk.mgr.prepare("alpha", "j_a")
    assert not r["ok"] and r["stage"] == "dry"
    assert any("NOT READY" in ln for ln in r["lines"])
    refused(410, desk.mgr.start, "alpha", "anything", 1.32, "test", None)  # no quote was stored


def test_the_prompt_check_is_said_first_and_the_press_goes_past_it(desk, monkeypatch):
    f = desk.mgr.check_facts("alpha", "j_a")  # "A door opens." has none of the grammar's sections
    first = f["notices"][0]
    assert f["gate"]["ok"] and first.startswith("prompt v1, ") and "line 1, " in first
    monkeypatch.setenv("FAKE_RUNNER_MODE", "lint")
    q = ready(desk.mgr)
    assert q["notices"] == f["notices"]  # nothing the page had not listed
    desk.mgr.start("alpha", q["id"], 1.32, "test", None)
    assert wait_done(desk.mgr)["state"] == "done"
    (go,) = desk.calls("--go")
    assert go == f"--go --lint-override={runs_paid.LINT_PRESS}"
    monkeypatch.setenv("FAKE_RUNNER_MODE", "ok")  # a prompt that passes: no reason is given for it
    desk.mgr.start("alpha", ready(desk.mgr)["id"], 1.32, "test", None)
    wait_done(desk.mgr)
    assert desk.calls("--go")[-1] == "--go"


def test_a_crash_shows_no_traceback_and_no_absolute_path(desk, monkeypatch):
    monkeypatch.setenv("FAKE_RUNNER_MODE", "crash")
    r = desk.mgr.prepare("alpha", "j_a")
    assert not r["ok"] and r["stage"] == "dry"
    text = "\n".join(r["lines"])
    assert runs_base.TOOL_FAILED in text and "Traceback" not in text and "RuntimeError" not in text
    assert str(desk.tmp) not in text and desk.tmp.as_posix() not in text


def test_quote_fields(desk):
    q = ready(desk.mgr)
    assert set(q) == {"id", "job", "usd", "usd_source", "take", "seconds", "res", "expires_s", "first_take",
                      "check_lines", "dry_lines", "route", "prompt", "files", "bytes", "size", "uploads", "sends",
                      "gate_line", "notices", "lock_notices", "budget", "time", "target", "by_hand"}
    assert q["time"] == "no run yet" and q["lock_notices"] == []
    assert (q["route"], q["prompt"], q["files"], q["bytes"]) == ("fal-seedance", {"v": "v1"}, 1, 200)
    assert q["uploads"] == [{"kind": "video", "path": "jobs/j_a/clip.mp4", "bytes": 200, "size": "200 bytes",
                             "exists": True}]
    assert q["sends"]["job"] == "j_a" and q["sends"]["problems"] == [] and any(x.startswith("the scene One has no beats list, plan, ") for x in q["notices"])
    assert "is a final; notices: " in q["gate_line"] and "the scene One has no beats list, plan, " in q["gate_line"] and str(desk.tmp) not in json.dumps(q)
    assert (q["job"], q["usd"], q["usd_source"], q["take"], q["seconds"], q["res"], q["expires_s"], q["first_take"]) \
        == ("j_a", 1.32, "runner", 1, 5, "480p", 300, True)
    assert len(q["id"]) >= 30
    assert any("clear to ask the director" in ln for ln in q["check_lines"])
    assert any("dry run OK" in ln for ln in q["dry_lines"])
    assert any(ln.strip().startswith("job      j_a") for ln in q["dry_lines"])
    assert not any(str(desk.tmp) in ln for ln in q["dry_lines"] + q["check_lines"])
    assert desk.calls("--go") == []  # preparing spends nothing


def test_a_file_from_outside_the_world_is_listed_with_its_whole_path(tmp_path):
    world, away = tmp_path / "proj", tmp_path / "elsewhere" / "face.png"
    ups = runs.RunManager._uploads({"pdir": world, "files": {"image 1": world / "refs" / "a.png", "image 2": away}})
    assert [u["path"] for u in ups] == ["refs/a.png", away.as_posix()]


def test_price_falls_back_to_the_job_file_then_the_rates(desk, monkeypatch):
    monkeypatch.setenv("FAKE_RUNNER_MODE", "nobill")
    job_json(desk.alpha / "jobs/j_a", price=2.5)
    q = ready(desk.mgr)
    assert (q["usd"], q["usd_source"]) == (2.5, "job")
    job_json(desk.alpha / "jobs/j_a", price=None)
    q = ready(desk.mgr)
    assert (q["usd"], q["usd_source"]) == (round(takes.price(5, "480p", 5, "fal"), 2), "rates")


def test_jobs_the_desk_does_not_run(desk):
    r = desk.mgr.prepare("alpha", "j_old")  # no prompt saved: the paid runner is not asked
    assert (r["ok"], r["stage"]) == (False, "gate") and "no prompt" in r["lines"][0]
    refused(409, desk.mgr.prepare, "alpha", "j_none")
    for bad in ("..", "../alpha/jobs/j_a", "j_a/../../x", "..\\x", "C:\\x", "", None, 7):
        refused(409, desk.mgr.prepare, "alpha", bad)
    job_json(desk.alpha / "jobs/j_a", route="fal-kling")
    e = refused(409, desk.mgr.prepare, "alpha", "j_a")
    assert "route" in e.message
    (desk.alpha / "jobs/j_a/job.json").write_text("{not json", encoding="utf-8")
    refused(409, desk.mgr.prepare, "alpha", "j_a")


def test_projects_outside_the_root_are_unknown(desk):
    for bad in ("..", "../alpha", "alpha/..", "nope", "", None):
        refused(404, desk.mgr.status, bad)
        refused(404, desk.mgr.prepare, bad, "j_a")


def test_no_runner(desk):
    mgr = runs.RunManager(desk.projects, None, TOOLS)
    assert mgr.status("alpha")["runner"] == "none"
    refused(503, mgr.prepare, "alpha", "j_a")
    refused(503, mgr.start, "alpha", "q", 1.32, "test", None)
    refused(503, mgr.resume, "alpha", "j_a", "abcdef")
    assert desk.mgr.status("alpha")["runner"] == "test"
    assert runs.RunManager(desk.projects, [sys.executable, "x/seedance_http.py"], TOOLS).runner == "live"


# --------------------------------------------------------------------------- start refusals
def test_start_refuses_a_wrong_used_expired_or_foreign_quote(desk):
    q = ready(desk.mgr)
    refused(410, desk.mgr.start, "alpha", q["id"] + "x", 1.32, "test", None)
    refused(410, desk.mgr.start, "alpha", q["id"][:-1], 1.32, "test", None)
    refused(400, desk.mgr.start, "alpha", q["id"], 1.31, "test", None)  # the director's mistake leaves it live
    refused(400, desk.mgr.start, "alpha", q["id"], 1.32, "bogus", None)

    build(desk.projects, "beta")
    qb = ready(desk.mgr, "beta")
    refused(410, desk.mgr.start, "alpha", qb["id"], 1.32, "test", None)  # beta's quote is not alpha's
    refused(400, desk.mgr.start, "beta", qb["id"], 9.99, "test", None)  # still live for beta until used

    q = ready(desk.mgr)
    ready(desk.mgr)  # a new prepare replaces the old quote
    refused(410, desk.mgr.start, "alpha", q["id"], 1.32, "test", None)

    short = runs.RunManager(desk.projects, [sys.executable, str(FAKE)], TOOLS, quote_ttl_s=0)
    q = ready(short)
    refused(410, short.start, "alpha", q["id"], 1.32, "test", None)
    assert desk.calls("--go") == []

    q = ready(desk.mgr)
    assert desk.mgr.start("alpha", q["id"], 1.32, "test", None)["ok"]
    wait_done(desk.mgr)
    refused(410, desk.mgr.start, "alpha", q["id"], 1.32, "test", None)  # used: single use
    assert len(desk.calls("--go")) == 1


@pytest.mark.parametrize("confirm", ["1.32", float("nan"), float("inf"), 1.31, 1.33, True, None, [1.32], 10 ** 400,
                                     1.315, 1.3249, 1.3201, -1.32])
def test_start_needs_the_quoted_price_to_the_cent(desk, confirm):
    q = ready(desk.mgr)
    e = refused(400, desk.mgr.start, "alpha", q["id"], confirm, "test", None)
    assert e.message == "the price shown is no longer the quote"
    assert desk.calls("--go") == []


def test_a_label_and_a_change_that_are_given_are_held_to_their_form(desk):
    for label in ("Test", "final", 5):
        q = ready(desk.mgr)
        refused(400, desk.mgr.start, "alpha", q["id"], 1.32, label, None)
    q = ready(desk.mgr)
    refused(400, desk.mgr.start, "alpha", q["id"], 1.32, "test", "a change on a first take")
    # a take on record: the change that is typed is one line, 300 characters at most
    assert fp.main(["take", str(desk.alpha), "j_a", "add", str(desk.alpha / "jobs/j_a/clip.mp4"), "--usd", "1"]) == 0
    for changed in ("x" * 301, 5, "two\nlines"):
        q = ready(desk.mgr)
        assert q["first_take"] is False and q["take"] == 2
        refused(400, desk.mgr.start, "alpha", q["id"], 1.32, "test", changed)
    assert desk.calls("--go") == []


def test_one_press_starts_a_take_and_the_log_says_what_changed(desk):
    """No label, no words asked: the log keeps the desk's own facts of what is different."""
    assert fp.main(["take", str(desk.alpha), "j_a", "add", str(desk.alpha / "jobs/j_a/clip.mp4"), "--usd", "1"]) == 0
    touch(desk.alpha / "jobs/j_a/prompt_v2.txt", "A door opens slowly.\n")
    assert fp.main(["art", str(desk.alpha), "j_a", "prompt", "add", str(desk.alpha / "jobs/j_a/prompt_v2.txt")]) in (0, None)
    touch(desk.alpha / "jobs/j_a/prompt.txt", "A door opens slowly.\n")
    q = ready(desk.mgr)
    desk.mgr.start("alpha", q["id"], 1.32, None, None)
    assert wait_done(desk.mgr)["state"] == "done"
    e = log_entries(desk.alpha)[-1]
    assert (e["take"], e["label"]) == (2, "performance") and "prompt v2" in e["changed"]


def test_a_job_edited_after_prepare_is_refused(desk):
    q = ready(desk.mgr)
    touch(desk.alpha / "jobs/j_a/prompt.txt", "A door slams.\n")
    e = refused(409, desk.mgr.start, "alpha", q["id"], 1.32, "test", None)
    assert e.message == "the take changed after the check: prepare again"
    assert any("was edited after it was saved as v1" in x for x in ready(desk.mgr)["notices"])  # said; it can run
    touch(desk.alpha / "jobs/j_a/prompt.txt", "A door opens.\n")
    q = ready(desk.mgr)
    job_json(desk.alpha / "jobs/j_a", price=1.32, resolution="480p", duration=5, aspect_ratio="16:9")
    refused(409, desk.mgr.start, "alpha", q["id"], 1.32, "test", None)
    q = ready(desk.mgr)
    touch(desk.alpha / "jobs/j_a/take_1.json", "{}")  # a take appeared beside the job
    refused(409, desk.mgr.start, "alpha", q["id"], 1.32, "test", None)
    assert desk.calls("--go") == []


def test_the_cap_check_runs_again_at_start(desk):
    q = ready(desk.mgr)
    assert takes.main(["log", str(desk.alpha), "cap", "--job", "j_a", "--usd", "0.5"]) == 0
    e = refused(409, desk.mgr.start, "alpha", q["id"], 1.32, "test", None)
    assert any("REFUSED" in ln for ln in e.lines)
    assert desk.calls("--go") == []
    assert not desk.mgr.busy()


def test_the_cap_is_checked_against_the_quoted_price(desk):
    job_json(desk.alpha / "jobs/j_a", price=2.0)  # the runner bills $2.00; the rates on file say $1.32
    assert takes.main(["log", str(desk.alpha), "cap", "--job", "j_a", "--usd", "1.5"]) == 0
    r = desk.mgr.prepare("alpha", "j_a")
    assert not r["ok"] and r["stage"] == "cap"
    assert any("$2.00" in ln and "REFUSED" in ln for ln in r["lines"])
    assert takes.main(["log", str(desk.alpha), "cap", "--job", "j_a", "--usd", "10"]) == 0
    q = ready(desk.mgr)
    assert q["usd"] == 2.0 and any("the next version is $2.00" in ln for ln in q["check_lines"])
    # a cap lowered after the quote: $1.32 at the rates would pass, the quoted $2.00 does not
    assert takes.main(["log", str(desk.alpha), "cap", "--job", "j_a", "--usd", "1.5"]) == 0
    e = refused(409, desk.mgr.start, "alpha", q["id"], 2.0, "test", None)
    assert any("$2.00" in ln for ln in e.lines)
    assert desk.calls("--go") == [] and not desk.mgr.busy()


def test_an_unfetched_request_blocks_a_new_take(desk):
    q = ready(desk.mgr)
    touch(desk.alpha / "jobs/j_a/take_1.json", json.dumps({"prediction_id": "req-aaaaaa"}))
    refused(409, desk.mgr.start, "alpha", q["id"], 1.32, "test", None)
    e = refused(409, desk.mgr.prepare, "alpha", "j_a")
    assert e.message == runs_facts.UNFETCHED
    assert desk.calls("--go") == [] and len(desk.calls("")) == 1  # only the first prepare's dry run
    touch(desk.alpha / "jobs/j_a/take_1.mp4", b"video")  # fetched, but the ledger does not hold it yet
    assert refused(409, desk.mgr.prepare, "alpha", "j_a").message == runs_facts.ON_DISK
    desk.mgr.resume("alpha", "j_a", "req-aaaaaa")  # registered: the job can take again
    assert ready(desk.mgr)["take"] == 2


# --------------------------------------------------------------------------- runs
def test_happy_path(desk):
    q = ready(desk.mgr)
    r = desk.mgr.start("alpha", q["id"], 1.32, "performance", None)
    assert r["ok"] and r["run"]["state"] == "running" and r["run"]["phase"] == "paid" and r["run"]["take"] == 1
    assert desk.mgr.busy() and desk.mgr.busy("alpha") and not desk.mgr.busy("beta")
    run = wait_done(desk.mgr)
    assert (run["state"], run["exit"], run["take"], run["usd"], run["logged"], run["resume_id"]) == \
        ("done", 0, 1, 1.32, True, None)
    assert set(run) == {"id", "project", "job", "phase", "state", "started", "ended", "exit", "take", "usd", "lines",
                        "resume_id", "unanswered", "logged", "log_refused"}
    assert run["log_refused"] is None
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", run["started"]) and run["ended"] >= run["started"]
    assert not (desk.alpha / "takes/runs/going.json").exists()
    assert any(ln.startswith("done in") for ln in run["lines"])
    assert any("jobs/j_a/take_1.mp4" in ln.replace("\\", "/") for ln in run["lines"])
    assert not any(str(desk.tmp) in ln or desk.tmp.as_posix() in ln for ln in run["lines"])
    (t,) = job_takes(desk.alpha)
    assert (t["n"], t["path"], t["usd"], t["verdict"]) == (1, "jobs/j_a/take_1.mp4", 1.32, "pending")
    (e,) = log_entries(desk.alpha)
    assert (e["job"], e["take"], e["label"], e["changed"], e["usd"], e["route"], e["seconds"], e["guide"]) == \
        ("j_a", 1, "performance", "first take", 1.32, "fal", 5, 5)
    logs = list((desk.alpha / "takes/runs").glob("*.log"))
    assert len(logs) == 1 and re.fullmatch(r"j_a_take1_\d{8}T\d{6}_[0-9a-f]{4}\.log", logs[0].name)
    assert "done in" in logs[0].read_text(encoding="utf-8")
    assert desk.mgr.status("alpha")["busy"] is None

    q = ready(desk.mgr)
    assert (q["take"], q["first_take"]) == (2, False)
    desk.mgr.start("alpha", q["id"], 1.32, "action", "slower push")
    run = wait_done(desk.mgr)
    assert (run["state"], run["take"], run["logged"]) == ("done", 2, True)
    assert log_entries(desk.alpha)[-1]["changed"] == "slower push"
    assert len(desk.calls("--go")) == 2


def test_one_run_at_a_time(desk, monkeypatch):
    monkeypatch.setenv("FAKE_RUNNER_SECONDS", "2")
    build(desk.projects, "beta")
    qb = ready(desk.mgr, "beta")
    q = ready(desk.mgr)
    desk.mgr.start("alpha", q["id"], 1.32, "test", None)
    st = desk.mgr.status("beta")
    assert st["busy"] == {"project": "alpha", "job": "j_a"} and st["run"] is None
    refused(409, desk.mgr.start, "beta", qb["id"], 1.32, "test", None)
    refused(409, desk.mgr.prepare, "alpha", "j_a")
    refused(409, desk.mgr.prepare, "beta", "j_a")
    refused(409, desk.mgr.resume, "alpha", "j_a", "fake-000000")
    wait_done(desk.mgr)
    assert len(desk.calls("--go")) == 1


def test_two_starts_with_one_quote_start_one_process(desk, monkeypatch):
    monkeypatch.setenv("FAKE_RUNNER_SECONDS", "1")
    q = ready(desk.mgr)
    go = threading.Barrier(4)
    results = []

    def attempt():
        go.wait()
        try:
            results.append(desk.mgr.start("alpha", q["id"], 1.32, "test", None)["ok"])
        except runs.RunError as e:
            results.append(e.code)

    threads = [threading.Thread(target=attempt) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(True) == 1 and all(r in (True, 409, 410) for r in results), results
    wait_done(desk.mgr)
    assert len(desk.calls("--go")) == 1
    assert len(job_takes(desk.alpha)) == 1


def test_a_failed_run_is_not_retried_and_resume_fetches_it(desk, monkeypatch):
    monkeypatch.setenv("FAKE_RUNNER_MODE", "fail")
    q = ready(desk.mgr)
    desk.mgr.start("alpha", q["id"], 1.32, "test", None)
    run = wait_done(desk.mgr)
    assert run["state"] == "failed" and run["exit"] == 1 and run["logged"] is False
    rid = json.loads((desk.alpha / "jobs/j_a/take_1.json").read_text(encoding="utf-8"))["prediction_id"]
    assert run["resume_id"] == rid
    assert any("fake provider error" in ln for ln in run["lines"])
    time.sleep(1.0)
    assert len(desk.calls("--go")) == 1  # never retried
    assert job_takes(desk.alpha) == [] and log_entries(desk.alpha) == []
    assert desk.mgr.status("alpha")["unfinished"] == [{"job": "j_a", "take": 1, "request_id": rid, "on_disk": False}]
    e = refused(409, desk.mgr.prepare, "alpha", "j_a")
    assert e.message == runs_facts.UNFETCHED

    kept = runs_paid.kept_path(desk.alpha, "j_a", 1)
    assert json.loads(kept.read_text(encoding="utf-8"))["request_id"] == rid  # what the director typed, kept

    assert desk.mgr.status("alpha")["fetch_time"] == "no run yet"
    b = desk.mgr.check_facts("alpha", "j_a")["budget"]
    assert (b["spent"], b["unpriced"]) == (1.32, 0)  # it was sent: the money is out, fetched or not

    monkeypatch.setenv("FAKE_RUNNER_MODE", "ok")
    refused(409, desk.mgr.resume, "alpha", "j_a", "fake-ffffffffffff")  # not one of this job's requests
    r = desk.mgr.resume("alpha", "j_a", rid)
    assert r["run"]["phase"] == "resume"
    run = wait_done(desk.mgr)
    assert (run["state"], run["take"], run["usd"], run["logged"]) == ("done", 1, 1.32, True)
    (t,) = job_takes(desk.alpha)
    assert t["request_id"] == rid and t["path"] == "jobs/j_a/take_1.mp4"
    st = desk.mgr.status("alpha")
    assert st["unfinished"] == [] and "fetch_time" not in st
    assert [r["kind"] for r in times(desk.alpha)] == ["check", "fetch"]  # and the next fetch says what this one took
    assert desk.mgr.time_said("fetch", runs.FETCHED).startswith("the last run like this took ")
    assert desk.mgr.check_facts("alpha", "j_a")["budget"]["spent"] == 1.32  # once
    (e,) = log_entries(desk.alpha)  # the fetched take is logged with what was typed for it
    assert (e["take"], e["label"], e["changed"], e["usd"], e["route"]) == (1, "test", "first take", 1.32, "fal")
    assert not kept.exists()
    assert len(desk.calls("--go")) == 1 and len(desk.calls("--resume")) == 1
    refused(409, desk.mgr.resume, "alpha", "j_a", rid)  # finished: a second fetch is refused, no second entry
    assert len(log_entries(desk.alpha)) == 1


def fail_a_take(desk, monkeypatch, label="action", changed=None) -> str:
    """A paid take whose run ends without its take; returns its request id."""
    monkeypatch.setenv("FAKE_RUNNER_MODE", "fail")
    q = ready(desk.mgr)
    desk.mgr.start("alpha", q["id"], 1.32, label, changed)
    assert wait_done(desk.mgr)["state"] == "failed"
    monkeypatch.setenv("FAKE_RUNNER_MODE", "ok")
    return json.loads((desk.alpha / "jobs/j_a/take_1.json").read_text(encoding="utf-8"))["prediction_id"]


@pytest.mark.parametrize("how", ["runner", "desk", "disk", "another desk"])
def test_a_take_fetched_after_the_job_changed_is_made_with_what_was_sent(desk, monkeypatch, how):
    first = fp.file_sha1(desk.alpha / "jobs/j_a/prompt.txt")
    rid = fail_a_take(desk, monkeypatch)
    touch(desk.alpha / "jobs/j_a/prompt.txt", "A window opens.\n")
    job_json(desk.alpha / "jobs/j_a", duration=6)
    monkeypatch.setenv("FAKE_RUNNER_MODE", "ok" if how == "runner" else "noledger")
    if how == "disk":
        touch(desk.alpha / "jobs/j_a/take_1.mp4", b"video")
    mgr = runs.RunManager(desk.projects, [sys.executable, str(FAKE)], TOOLS) if how == "another desk" else desk.mgr
    mgr.resume("alpha", "j_a", rid)
    assert wait_done(mgr)["state"] == "done"
    mgr.shutdown()
    [take] = job_takes(desk.alpha)
    made = take["made_with"]
    assert take["target"] == "seedance"
    assert (made["prompt"]["sha1"], made["duration_s"], made["sent"]) == (first, 5, "hand")
    assert made["guide_sha1"] == fp.file_sha1(desk.alpha / "jobs/j_a/clip.mp4") and made["refs"] == []


@pytest.mark.parametrize("change", ["price", "settings", "clip", "prompt"])
def test_a_job_written_again_just_after_the_press_is_not_sent(desk, monkeypatch, change):
    q, jd, real = ready(desk.mgr), desk.alpha / "jobs/j_a", desk.mgr._popen
    write = {"price": lambda: job_json(jd, price=4.54), "settings": lambda: job_json(jd, duration=8),
             "clip": lambda: touch(jd / "clip.mp4", b"other"), "prompt": lambda: touch(jd / "prompt.txt", "A window opens.\n")}[change]
    monkeypatch.setattr(desk.mgr, "_popen", lambda *a: (write(), real(*a))[1])  # before the runner has read a file
    assert desk.mgr.start("alpha", q["id"], q["usd"], "test", None)["ok"]
    run = wait_done(desk.mgr)
    assert run["state"] == "failed" and any("NOT SENT: " + ("this version costs $4.54 and $1.32 was" if change == "price" else
                                                             "the take changed after its price was") in x for x in run["lines"])
    assert not list(jd.glob("take_*")) and job_takes(desk.alpha) == [] and not desk.mgr.status("alpha")["unfinished"]


def go(desk, monkeypatch, mode: str) -> dict:
    """One press of Start with the stand-in in `mode`; how the run ended."""
    monkeypatch.setenv("FAKE_RUNNER_MODE", mode)
    q = ready(desk.mgr)
    desk.mgr.start("alpha", q["id"], q["usd"], "test", None)
    monkeypatch.setenv("FAKE_RUNNER_MODE", "ok")
    return wait_done(desk.mgr)


def test_a_request_without_an_answer_is_named_first_and_one_press_clears_it(desk, monkeypatch):
    run = go(desk, monkeypatch, "noanswer")
    assert (run["state"], run["resume_id"], run["unanswered"]) == ("failed", None, True)
    assert runs_base.REQUEST_UNSURE in run["lines"] and runs_base.REQUEST_REFUSED not in run["lines"]
    assert "Bad gateway" not in json.dumps(run) and "nothing billed" not in run["lines"]
    [open_] = desk.mgr.status("alpha")["unanswered"]
    assert (open_["job"], open_["take"]) == ("j_a", 1) and "$1.32" in open_["said"]
    assert "This may have been charged: look at fal's own page." in open_["said"]
    said = f"{open_['said']} {runs_facts.NOT_MADE}"
    assert refused(409, desk.mgr.prepare, "alpha", "j_a").message == said
    assert desk.mgr.estimate("alpha", "j_a", desk.mgr._ledger(desk.alpha))["cannot"] == said
    assert refused(409, desk.mgr.not_made, "alpha", "j_a", 2).message == runs_base.NOT_OPEN
    monkeypatch.setenv(runs_base.PANEL, "1")
    assert refused(403, desk.mgr.not_made, "alpha", "j_a", 1).message == runs_base.IN_PANEL
    monkeypatch.delenv(runs_base.PANEL)
    assert desk.mgr.not_made("alpha", "j_a", 1) == {"ok": True}
    assert desk.mgr.status("alpha")["unanswered"] == [] and refused(409, desk.mgr.not_made, "alpha", "j_a", 1)
    run = go(desk, monkeypatch, "ok")
    assert (run["state"], run["unanswered"]) == ("done", False)
    assert [Path(t["path"]).name for t in job_takes(desk.alpha)] == ["take_2.mp4"]


def test_a_request_the_provider_refused_leaves_nothing_open(desk, monkeypatch):
    run = go(desk, monkeypatch, "refused")
    assert (run["state"], run["unanswered"]) == ("failed", False) and runs_base.REQUEST_REFUSED in run["lines"]
    assert desk.mgr.status("alpha")["unanswered"] == [] and ready(desk.mgr)["take"] == 1


def test_a_run_that_was_killed_while_it_asked_leaves_its_request_open(desk):
    asked = {"asked": {"id": "a1", "at": "2026-12-20T10:00:00Z", "what": "5 s at 480p", "usd": 1.32}}
    touch(desk.alpha / "jobs/j_a/take_1.json", json.dumps({"route": "fal-seedance", **asked}))
    live = marker(desk.alpha, pid=os.getpid(), created=runs_base.proc_created(os.getpid()))
    assert desk.mgr._unanswered(desk.alpha) == []  # it is being asked for now
    live.unlink()
    marker(desk.alpha)  # the same run, dead
    st = desk.mgr.status("alpha")
    assert st["run"]["unanswered"] is True and [u["take"] for u in st["unanswered"]] == [1]
    touch(desk.alpha / "takes/runs" / fp.OPENED, json.dumps({"a1": "elsewhere"}))  # another world asked for it
    assert desk.mgr.status("alpha")["unanswered"] == []


def test_a_job_of_an_opened_world_runs_past_what_the_other_world_asked_for(desk, monkeypatch):
    asked = {"asked": {"id": "a1", "at": "2026-12-20T10:00:00Z", "what": "5 s at 480p", "usd": 1.32}}
    touch(desk.alpha / "jobs/j_a/take_1.json", json.dumps({"route": "fal-seedance", **asked}))
    touch(desk.alpha / "takes/runs" / fp.OPENED, json.dumps({"a1": "elsewhere"}))
    assert go(desk, monkeypatch, "ok")["state"] == "done"  # the desk and the runner say the same


def test_a_request_the_director_found_is_fetched_into_its_own_take(desk, monkeypatch):
    go(desk, monkeypatch, "noanswer")
    fetch = lambda rid, take=1: desk.mgr.resume("alpha", "j_a", rid, take)  # noqa: E731
    assert "copy it from the provider's own page" in refused(409, fetch, "no").message
    assert refused(409, fetch, "found-one", 2).message == runs_base.NOT_OPEN
    monkeypatch.setenv("FAKE_RUNNER_MODE", "unknown")
    fetch("typed-wrong")
    run = wait_done(desk.mgr)
    assert (run["state"], run["resume_id"], run["unanswered"]) == ("failed", None, True)
    assert any(x.startswith("NOT FETCHED: the provider gave no video for the request typed-wrong") for x in run["lines"])
    monkeypatch.setenv("FAKE_RUNNER_MODE", "ok")
    fetch("found-one")
    run = wait_done(desk.mgr)
    assert (run["state"], run["take"], run["usd"], run["logged"]) == ("done", 1, 1.32, True)
    [take] = job_takes(desk.alpha)
    assert (take["request_id"], take["usd"], take["made_with"]["duration_s"], Path(take["path"]).name) == ("found-one", 1.32, 5, "take_1.mp4")
    assert log_entries(desk.alpha)[0]["label"] == "test" and desk.mgr.status("alpha")["unanswered"] == []
    go(desk, monkeypatch, "noanswer")
    assert refused(409, fetch, "found-one", 2).message == "request found-one is already version 1 of j_a"


def test_the_id_in_the_runs_log_fills_the_field(desk, monkeypatch):
    go(desk, monkeypatch, "noanswer")
    assert desk.mgr.status("alpha")["unanswered"][0]["request_id"] is None
    desk.mgr.not_made("alpha", "j_a", 1)
    go(desk, monkeypatch, "unwritten")  # the provider answered, and the run ended before its record said so
    [u] = desk.mgr.status("alpha")["unanswered"]
    assert u["take"] == 2 and re.fullmatch(r"fake-[0-9a-f]{12}", u["request_id"])
    desk.mgr.resume("alpha", "j_a", u["request_id"], 2)
    assert wait_done(desk.mgr)["state"] == "done"
    touch(desk.alpha / "jobs/j_a/take_2.json", json.dumps({"asked": {"id": "z"}}))  # the number again: that log is not its own
    os.utime(desk.alpha / "jobs/j_a/take_2.json", (time.time() + 60,) * 2)
    led = read_world(desk.alpha)
    led["scenes"][0]["jobs"][0]["takes"] = []
    (desk.alpha / "production.json").write_text(json.dumps(led), encoding="utf-8")
    assert [(x["take"], x["request_id"]) for x in desk.mgr.status("alpha")["unanswered"]] == [(2, None)]


def test_a_request_that_went_out_through_comfyui_is_not_the_desks_to_fetch(desk):
    jd = desk.alpha / "jobs/j_a"
    rec = {"route": "replicate-seedance", "price_estimate_usd": 1.16, "asked": {"id": "a", "usd": 1.16, "comfy_prompt_id": "comfy-id-1"}}
    f = touch(jd / "take_1.json", json.dumps({**rec, "comfy_prompt_id": "comfy-id-1"}))
    assert [u["request_id"] for u in desk.mgr.status("alpha")["unfinished"]] == ["comfy-id-1"]
    said = "--resume comfy-id-1, no new charge."
    assert said in refused(409, desk.mgr.resume, "alpha", "j_a", "comfy-id-1").message
    touch(f, json.dumps(rec))  # nobody knows what became of it
    assert desk.mgr.status("alpha")["unanswered"][0]["request_id"] == "comfy-id-1"
    assert said in refused(409, desk.mgr.resume, "alpha", "j_a", "comfy-id-1", 1).message and desk.calls("--resume") == []
    assert desk.mgr.not_made("alpha", "j_a", 1) == {"ok": True} and desk.mgr.prepare("alpha", "j_a")["ok"]


def test_a_damaged_record_is_named_and_set_aside_by_one_press(desk, monkeypatch):
    f = touch(desk.alpha / "jobs/j_a/take_1.json", '{"route": "fal-se')
    [u] = desk.mgr.status("alpha")["unanswered"]
    assert u["unread"] == "damaged" and u["said"].startswith("The record of version 1 cannot be read")
    assert refused(409, desk.mgr.prepare, "alpha", "j_a").message == f"{u['said']} {runs_facts.NOT_MADE}"
    assert refused(409, desk.mgr.resume, "alpha", "j_a", "found-one", 1).message == u["said"]
    assert desk.mgr.not_made("alpha", "j_a", 1) == {"ok": True}
    assert not f.exists() and f.with_name("take_1.json.set-aside").read_text() == '{"route": "fal-se'
    assert go(desk, monkeypatch, "ok")["state"] == "done"


def test_a_request_of_a_terminal_run_is_not_closed_while_that_run_lives(desk):
    asked = {"asked": {"id": "a1", "at": "2026-12-20T10:00:00Z", "what": "5 s at 480p", "usd": 1.32}}
    jd = desk.alpha / "jobs/j_a"
    touch(jd / "take_1.json", json.dumps({"route": "fal-seedance", **asked}))
    hold = "import sys, time; sys.path.insert(0, sys.argv[1]); import fp; fp.send_lock(sys.argv[2]).acquire(); print(1, flush=True); time.sleep(60)"
    p = subprocess.Popen([sys.executable, "-c", hold, str(TOOLS), str(jd)], stdout=subprocess.PIPE)
    try:
        p.stdout.readline()
        [u] = desk.mgr.status("alpha")["unanswered"]
        assert u["running"] and "is still running" in u["said"]
        assert refused(409, desk.mgr.not_made, "alpha", "j_a", 1).message == u["said"]
        assert refused(409, desk.mgr.resume, "alpha", "j_a", "found-one", 1).message == u["said"]
        assert refused(409, desk.mgr.prepare, "alpha", "j_a").message == u["said"]
    finally:
        p.kill()
        p.wait()
        p.stdout.close()
    assert desk.mgr.status("alpha")["unanswered"][0]["running"] is False
    assert desk.mgr.not_made("alpha", "j_a", 1) == {"ok": True}


@pytest.mark.parametrize("left", ["no job.json", "no prompt", "another route", "no route"])
def test_a_take_is_fetched_whatever_the_job_is_now(desk, monkeypatch, left):
    rid, jd = fail_a_take(desk, monkeypatch), desk.alpha / "jobs/j_a"
    if left in ("no job.json", "no prompt"):
        (jd / {"no job.json": "job.json", "no prompt": "prompt.txt"}[left]).unlink()
    else:
        job_json(jd, route="replicate" if left == "another route" else "nowhere")
    desk.mgr.resume("alpha", "j_a", rid)
    assert wait_done(desk.mgr)["state"] == "done"
    [take] = job_takes(desk.alpha)
    assert (take["request_id"], take["target"], log_entries(desk.alpha)[0]["label"]) == (rid, "seedance", "action")


def test_a_take_registered_from_disk_is_logged_with_its_kept_values(desk, monkeypatch):
    rid = fail_a_take(desk, monkeypatch)
    touch(desk.alpha / "jobs/j_a/take_1.mp4", b"video")  # the result arrived by other means
    run = desk.mgr.resume("alpha", "j_a", rid)["run"]
    assert (run["state"], run["take"], run["logged"]) == ("done", 1, True)
    (e,) = log_entries(desk.alpha)
    assert (e["take"], e["label"], e["usd"]) == (1, "action", 1.32)
    assert not runs_paid.kept_path(desk.alpha, "j_a", 1).exists()
    assert desk.calls("--resume") == []
    run = desk.mgr.status("alpha")["run"]  # a later look finishes nothing twice
    assert len(log_entries(desk.alpha)) == 1 and run["logged"] is True


def test_a_request_with_nothing_kept_is_fetched_without_an_entry(desk):
    touch(desk.alpha / "jobs/j_a/take_1.json", json.dumps({"prediction_id": "req-byhand1", "price_estimate_usd": 1.32}))
    desk.mgr.resume("alpha", "j_a", "req-byhand1")
    run = wait_done(desk.mgr)
    assert (run["state"], run["take"], run["logged"]) == ("done", 1, False)
    assert runs_paid.NOT_KEPT in run["lines"] and log_entries(desk.alpha) == []


@pytest.mark.parametrize("body", [b"{not json", json.dumps({"kind": "film-desk-kept-take", "job": "j_a", "file_n": 1,
                                                             "label": "action", "seconds": "5"}).encode()])
def test_a_corrupt_kept_record_means_no_entry_and_the_take_still_registers(desk, monkeypatch, body):
    rid = fail_a_take(desk, monkeypatch)
    kept = runs_paid.kept_path(desk.alpha, "j_a", 1)
    kept.write_bytes(body)
    desk.mgr.resume("alpha", "j_a", rid)
    run = wait_done(desk.mgr)
    assert (run["state"], run["take"], run["logged"]) == ("done", 1, False)
    assert runs_paid.NOT_KEPT in run["lines"] and log_entries(desk.alpha) == []
    assert [t["request_id"] for t in job_takes(desk.alpha)] == [rid] and not kept.exists()
    assert runs.read_marker(runs_base.marker_path(desk.alpha)) is None


def test_the_desk_follows_a_record_that_went_under_another_number(desk, monkeypatch):
    monkeypatch.setenv("FAKE_RUNNER_MODE", "moved")
    q = ready(desk.mgr)
    desk.mgr.start("alpha", q["id"], 1.32, "action", None)
    until(lambda: runs.read_marker(runs_base.marker_path(desk.alpha))["file_n"] == 2)
    st = desk.mgr.status("alpha")  # while it goes on, its request is the run's own
    assert st["run"]["state"] == "running" and st["unfinished"] == st["unanswered"] == []
    run = wait_done(desk.mgr)
    assert (run["state"], run["take"], run["usd"], run["logged"], run["resume_id"], run["unanswered"]) == ("done", 1, 1.32, True, None, False)
    [t] = job_takes(desk.alpha)
    assert Path(t["path"]).name == "take_2.mp4" and [e["take"] for e in log_entries(desk.alpha)] == [1]
    st = desk.mgr.status("alpha")
    assert st["unfinished"] == st["unanswered"] == [] and desk.mgr.prepare("alpha", "j_a")["ok"]


def test_a_fetched_take_whose_record_moved_is_logged_with_its_kept_values(desk, monkeypatch):
    rid = fail_a_take(desk, monkeypatch)
    monkeypatch.setenv("FAKE_RUNNER_MODE", "moved")
    desk.mgr.resume("alpha", "j_a", rid)
    run = wait_done(desk.mgr)
    assert (run["state"], run["take"], run["logged"]) == ("done", 1, True)
    assert log_entries(desk.alpha)[0]["label"] == "action" and not runs_paid.kept_path(desk.alpha, "j_a", 1).exists()
    assert [Path(t["path"]).name for t in job_takes(desk.alpha)] == ["take_2.mp4"]


def test_resume_refuses_bad_request_ids(desk):
    touch(desk.alpha / "jobs/j_a/take_1.json", json.dumps({"prediction_id": "req-123456"}))
    for bad in ("../../etc/passwd", "a/b/c/d/e", "short", "x" * 121, "req 123456", None, 12345678, "--go-123"):
        refused(409, desk.mgr.resume, "alpha", "j_a", bad)
    refused(409, desk.mgr.resume, "alpha", "j_old", "req-123456")
    refused(409, desk.mgr.resume, "alpha", "../alpha/jobs/j_a", "req-123456")
    assert desk.calls("") == []


def test_noledger_the_desk_registers_the_take(desk, monkeypatch):
    monkeypatch.setenv("FAKE_RUNNER_MODE", "noledger")
    q = ready(desk.mgr)
    desk.mgr.start("alpha", q["id"], 1.32, "test", None)
    run = wait_done(desk.mgr)
    assert (run["state"], run["take"], run["usd"], run["logged"]) == ("done", 1, 1.32, True)
    assert any("the desk registered it" in ln for ln in run["lines"])
    (t,) = job_takes(desk.alpha)
    assert t["path"] == "jobs/j_a/take_1.mp4" and t["usd"] == 1.32 and t["request_id"].startswith("fake-")
    assert log_entries(desk.alpha)[-1]["take"] == 1


def test_a_job_aimed_at_the_local_model_starts_no_paid_take(desk):
    q = ready(desk.mgr)  # the price is on the page; the job is aimed elsewhere in another tab
    assert fp.main(["job", str(desk.alpha), "s01", "set", "j_a", "--target", "h3"]) in (0, None)
    with pytest.raises(runs.RunError, match="aimed at MiniMax H3"):
        desk.mgr.start("alpha", q["id"], 1.32, "test", None)
    with pytest.raises(runs.RunError, match="aimed at MiniMax H3"):
        desk.mgr.prepare("alpha", "j_a")
    assert job_takes(desk.alpha) == [] and log_entries(desk.alpha) == []
    assert fp.main(["job", str(desk.alpha), "s01", "set", "j_a", "--target", "seedance"]) in (0, None)
    assert ready(desk.mgr)["usd"] == 1.32


@pytest.mark.parametrize("odd", [["h3"], {"a": 1}])
def test_a_target_that_is_no_word_breaks_no_read(desk, odd):
    f = desk.alpha / "production.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    [jb] = [j for s in data["scenes"] for j in s["jobs"] if j["id"] == "j_a"]
    jb["takes"], jb["target"] = [{"n": 1, "path": "x.mp4", "target": odd}], "seedance"
    f.write_text(json.dumps(data), encoding="utf-8")
    fp.affected(fp.Ledger(str(desk.alpha)).load())
    jb["target"] = odd
    f.write_text(json.dumps(data), encoding="utf-8")
    L = fp.Ledger(str(desk.alpha)).load()
    fp.affected(L)
    assert "no target the desk runs" in desk.mgr.run_view(desk.alpha, L, fp.resolve_scope(L.data, "j_a")[1])["why_not"]


@pytest.mark.parametrize("route", targets.KLING_ROUTES)
def test_a_route_that_makes_a_kling_take_is_never_started_nor_priced(desk, route):
    q = ready(desk.mgr)
    job_json(desk.alpha / "jobs/j_a", route=route)
    with pytest.raises(runs.RunError, match="Kling 4.0"):  # the price shown before the file changed starts nothing either
        desk.mgr.start("alpha", q["id"], 1.32, "test", None)
    with pytest.raises(runs.RunError, match="Kling 4.0"):
        desk.mgr.prepare("alpha", "j_a")
    assert job_takes(desk.alpha) == [] and log_entries(desk.alpha) == []


def test_unfinished_listing(desk):
    jd = desk.alpha / "jobs/j_a"
    touch(jd / "take_1.json", json.dumps({"prediction_id": "req-aaaaaa"}))  # never fetched
    touch(jd / "take_2.json", json.dumps({"prediction_id": "req-bbbbbb"}))
    touch(jd / "take_2.mp4", b"video")  # fetched
    touch(jd / "take_3.json", json.dumps({"prediction_id": "req-cccccc"}))  # a provider failure, in the ledger
    assert fp.main(["take", str(desk.alpha), "j_a", "add", str(jd / "take_3.json")]) == 0
    touch(jd / "take_4.json", json.dumps({"prediction_id": "../../bad"}))
    touch(jd / "take_5.json", "{broken")
    touch(desk.alpha / "jobs/j_old/take_1.json", json.dumps({"prediction_id": "req-dddddd"}))  # paid for as well
    assert desk.mgr.status("alpha")["unfinished"] == [
        {"job": "j_a", "take": 1, "request_id": "req-aaaaaa", "on_disk": False},
        {"job": "j_a", "take": 2, "request_id": "req-bbbbbb", "on_disk": True},  # a file the ledger does not hold
        {"job": "j_old", "take": 1, "request_id": "req-dddddd", "on_disk": False}]


def test_a_request_of_the_world_an_archive_was_saved_from_is_fetched_there_only(desk):
    touch(desk.alpha / "jobs/j_a/take_1.json", json.dumps({"prediction_id": "req-aaaaaa"}))
    assert fp.main(["archive", str(desk.alpha)]) in (0, None)
    z = next((desk.tmp / "backups/alpha/archives").glob("*.zip"))
    assert fp.main(["open-archive", str(desk.projects / "alpha_2"), str(z)]) in (0, None)
    row = {"job": "j_a", "take": 1, "request_id": "req-aaaaaa", "on_disk": False}
    assert desk.mgr.status("alpha")["unfinished"] == [row]
    assert desk.mgr.status("alpha_2")["unfinished"] == [{**row, "original": "alpha"}]
    e = refused(409, desk.mgr.resume, "alpha_2", "j_a", "req-aaaaaa")
    assert "from the world alpha: fetch it there" in e.message and desk.calls("--resume") == []
    assert desk.mgr.prepare("alpha_2", "j_a")["ok"]  # it is not the copy's debt: a take of its own can be made
    assert refused(409, desk.mgr.prepare, "alpha", "j_a").message == runs_facts.UNFETCHED
    touch(desk.projects / "alpha_2/takes/runs/opened_from.json", "{broken")
    [u] = desk.mgr.status("alpha_2")["unanswered"]  # it cannot be told whose it is, and every place says so
    assert (u["job"], u["take"], u["unread"]) == ("j_a", 1, "held") and "opened_from.json does not read" in u["said"]
    for press in (lambda: desk.mgr.resume("alpha_2", "j_a", "req-aaaaaa"), lambda: desk.mgr.prepare("alpha_2", "j_a"),
                  lambda: desk.mgr.not_made("alpha_2", "j_a", 1)):
        assert refused(409, press).message == u["said"]


def test_no_run_starts_in_a_world_that_is_archived(desk):
    q = ready(desk.mgr)
    fp.backups.home(desk.alpha).mkdir(parents=True)
    with fp.archive_lock(desk.alpha):
        e = refused(409, desk.mgr.start, "alpha", q["id"], q["usd"], "test", None)
        assert e.message == fp.ARCHIVING
        for kind in ("review", "voice"):
            m = desk.mgr._tool_marker(desk.alpha, kind, key="x", scene="s01")
            assert refused(409, desk.mgr._reserve_slot, desk.alpha, m, "busy").message == fp.ARCHIVING
    assert desk.calls("--go") == [] and not list((desk.alpha / "takes/runs").glob("*.json"))


def until(cond, timeout=30.0):
    t0 = time.time()
    while not cond():
        if time.time() - t0 > timeout:
            raise AssertionError("timed out")
        time.sleep(0.1)


def test_shutdown_never_kills_the_runner_and_the_next_look_finishes_it(desk, monkeypatch):
    monkeypatch.setenv("FAKE_RUNNER_SECONDS", "2")
    q = ready(desk.mgr)
    desk.mgr.start("alpha", q["id"], 1.32, "performance", None)
    desk.mgr.shutdown()
    mp4 = desk.alpha / "jobs/j_a/take_1.mp4"
    until(lambda: mp4.exists() and job_takes(desk.alpha))
    assert job_takes(desk.alpha)[0]["path"] == "jobs/j_a/take_1.mp4"
    until(lambda: not desk.mgr.busy())  # the runner ended: the first look after it does the finish step
    run = desk.mgr.status("alpha")["run"]
    assert (run["state"], run["take"], run["logged"]) == ("done", 1, True)
    assert log_entries(desk.alpha)[-1]["label"] == "performance"
    assert not (desk.alpha / "takes/runs/going.json").exists()


# --------------------------------------------------------------------------- a relaunched desk
@pytest.mark.parametrize("winner", ["second", "third"])
def test_a_second_desk_sees_the_run_and_never_spends_twice(desk, monkeypatch, winner):
    """The first desk's runner is still uploading (no take_N.json yet): a relaunched desk refuses and adopts it.
    The runner holds in its upload phase until the test releases it, so no step depends on how fast the PC is.
    Two desks then watch the run; each order of who takes the finish lock is forced once, and the desk that loses
    it reports what the winner recorded: done and logged, one log entry, one --go."""
    release = desk.tmp / "release_upload"
    held = touch(desk.tmp / "held_runner.py", f'''import os, subprocess, sys, time
if "--go" in sys.argv:
    print("  uploading 2 files (held by the test)", flush=True)
    t0 = time.time()
    while not os.path.exists({str(release)!r}) and time.time() - t0 < 120:
        time.sleep(0.05)
sys.exit(subprocess.call([sys.executable, {str(FAKE)!r}, *sys.argv[1:]]))
''')
    build(desk.projects, "beta")
    first = runs.RunManager(desk.projects, [sys.executable, str(held)], TOOLS)
    second = runs.RunManager(desk.projects, [sys.executable, str(FAKE)], TOOLS)
    try:
        qb = ready(second, "beta")
        q = ready(first)
        first.start("alpha", q["id"], 1.32, "test", None)
        first.shutdown()  # the first desk closes mid-run
        assert not list((desk.alpha / "jobs/j_a").glob("take_*.json"))
        assert second.busy() and second.busy("alpha")
        st = second.status("alpha")
        assert st["busy"] == {"project": "alpha", "job": "j_a"} and st["run"]["state"] == "running"
        refused(409, second.prepare, "alpha", "j_a")
        refused(409, second.start, "beta", qb["id"], 1.32, "test", None)
        third = runs.RunManager(desk.projects, [sys.executable, str(FAKE)], TOOLS)
        refused(409, third.prepare, "beta", "j_a")
        assert not list((desk.alpha / "jobs/j_a").glob("take_*.json"))  # still held: nothing raced past the checks
        assert third.status("alpha")["run"]["state"] == "running"  # the third desk watches the run too
        win, lose = (second, third) if winner == "second" else (third, second)
        won = threading.Event()
        win_complete, lose_complete = win._complete, lose._complete

        def winner_complete(run, code):
            try:
                win_complete(run, code)
            finally:
                won.set()

        def loser_complete(run, code):
            assert won.wait(60), "the winning desk never finished"
            lose_complete(run, code)

        monkeypatch.setattr(win, "_complete", winner_complete)
        monkeypatch.setattr(lose, "_complete", loser_complete)
        touch(release)
        for mgr in (second, third):
            run = wait_done(mgr)
            assert (run["state"], run["take"], run["logged"]) == ("done", 1, True)
        assert len(desk.calls("--go")) == 1 and len(job_takes(desk.alpha)) == 1 and len(log_entries(desk.alpha)) == 1
        assert not third.busy()
        third.shutdown()
    finally:
        second.shutdown()


def dead_pid() -> int:
    import subprocess
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def marker(p: Path, **over) -> Path:
    m = {"run_id": "deadbeef00000000", "project": p.name, "job": "j_a", "phase": "paid", "take": 1, "file_n": 1,
         "usd": 1.32, "label": "action", "changed": None, "runner": "test", "route": "fal-seedance", "seconds": 5,
         "res": "480p", "guide": 5, "before": [], "pid": dead_pid(), "created": None,
         "log": "j_a_take1_20261220T000000.log", "started": "2026-12-20T00:00:00Z", **over}
    touch(p / "takes/runs" / m["log"], "  uploading\nTraceback (most recent call last):\n  x\nBoom: no\n")
    return touch(p / "takes/runs/going.json", json.dumps(m))


def test_a_dead_runner_whose_record_moved_is_finished_from_its_log(desk):
    jd = desk.alpha / "jobs/j_a"
    touch(jd / "take_2.json", json.dumps({"prediction_id": "req-zzzzzz", "price_estimate_usd": 1.32}))
    touch(jd / "take_2.mp4", b"video")
    f = marker(desk.alpha)
    touch(desk.alpha / "takes/runs/j_a_take1_20261220T000000.log", "  the record of this request is take_2.json from here on\r\n"
          "  request req-zzzzzz submitted -> take_2.json (resume with --resume req-zzzzzz)\r\n")
    run = desk.mgr.status("alpha")["run"]
    assert (run["state"], run["take"], run["usd"], f.exists()) == ("done", 1, 1.32, False)
    assert [t["request_id"] for t in job_takes(desk.alpha)] == ["req-zzzzzz"]


def test_a_dead_runner_with_its_take_on_disk_is_finished_from_the_files(desk):
    jd = desk.alpha / "jobs/j_a"
    touch(jd / "take_1.json", json.dumps({"prediction_id": "req-zzzzzz", "price_estimate_usd": 1.32}))
    touch(jd / "take_1.mp4", b"video")
    path = marker(desk.alpha)
    assert not desk.mgr.busy()  # reconciled at once: the desk registered the take and logged it
    assert not path.exists()
    run = desk.mgr.status("alpha")["run"]
    assert (run["state"], run["take"], run["usd"], run["logged"], run["exit"]) == ("done", 1, 1.32, True, None)
    assert runs_base.TOOL_FAILED in run["lines"] and not any("Boom" in ln for ln in run["lines"])
    (t,) = job_takes(desk.alpha)
    assert t["request_id"] == "req-zzzzzz" and t["path"] == "jobs/j_a/take_1.mp4"
    assert log_entries(desk.alpha)[-1]["label"] == "action"
    assert desk.calls("") == []


def test_a_dead_runner_with_nothing_is_failed_and_frees_the_desk(desk):
    marker(desk.alpha)
    st = desk.mgr.status("alpha")
    assert st["busy"] is None and st["run"]["state"] == "failed" and st["run"]["take"] is None
    assert st["run"]["lines"][-1] == runs_paid.NO_TAKE
    assert ready(desk.mgr)["take"] == 1


def backdate(path: Path, seconds: float) -> None:
    import os
    old = time.time() - seconds
    os.utime(path, (old, old))


def test_a_pidless_marker_with_no_log_file_is_busy_then_cleared(desk):
    path = marker(desk.alpha, pid=None)
    (desk.alpha / "takes/runs" / "j_a_take1_20261220T000000.log").unlink()
    refused(409, desk.mgr.prepare, "alpha", "j_a")  # another desk is starting it now
    backdate(path, runs_base.RESERVE_STALE_S + 5)
    assert not desk.mgr.busy() and not path.exists()
    assert desk.mgr.status("alpha")["run"]["lines"][-1] == "desk: a start that never began was cleared"


def test_a_pidless_marker_whose_runner_wrote_its_log_stays_busy_until_the_runner_must_have_ended(desk):
    """skeptic3 e3: the pid write failed after Popen; age alone never frees it while the log file is recent."""
    path = marker(desk.alpha, pid=None)
    log_file = desk.alpha / "takes/runs" / "j_a_take1_20261220T000000.log"
    backdate(path, 3 * 3600)
    backdate(log_file, runs_paid.RUNNER_MAX_S - 120)
    other = runs.RunManager(desk.projects, [sys.executable, str(FAKE)], TOOLS)
    try:
        assert other.busy("alpha") and path.exists()
        refused(409, other.prepare, "alpha", "j_a")
        backdate(log_file, runs_paid.RUNNER_MAX_S + 5)
        assert not other.busy() and not path.exists()  # finished from the evidence on disk
        assert other.status("alpha")["run"]["state"] == "failed"
        assert desk.calls() == []
    finally:
        other.shutdown()
    assert runs_paid.RUNNER_MAX_S >= 3600 + 600


def hold_unreadable(path: Path):
    """Open the marker the way a scanner can: no read sharing for anyone else (Windows only)."""
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                wintypes.DWORD, wintypes.HANDLE]
    h = k32.CreateFileW(str(path), 0x80000000, 0x00000004, None, 3, 0x80, None)  # GENERIC_READ, share DELETE only
    assert h not in (None, wintypes.HANDLE(-1).value), ctypes.get_last_error()
    return lambda: k32.CloseHandle(wintypes.HANDLE(h))


@pytest.mark.skipif(sys.platform != "win32", reason="a deny-read handle is a Windows thing")
def test_a_marker_that_cannot_be_read_is_busy_for_as_long_as_that_lasts(desk):
    """skeptic3 e4: an unreadable marker is a run going, never a stale one, however old."""
    path = marker(desk.alpha)
    backdate(path, 120)
    close = hold_unreadable(path)
    other = runs.RunManager(desk.projects, [sys.executable, str(FAKE)], TOOLS)
    try:
        assert other.busy("alpha") and path.exists()
        refused(409, other.prepare, "alpha", "j_a")
    finally:
        close()
    try:
        assert not other.busy() and not path.exists()  # readable again: the dead runner is finished
        assert other.status("alpha")["run"]["lines"][-1] == runs_paid.NO_TAKE
    finally:
        other.shutdown()


def test_a_bad_marker_is_removed_with_a_line_and_never_breaks_another_project(desk):
    """skeptic3 e5: a field of the wrong type in one project's marker must not wedge every project."""
    beta = build(desk.projects, "beta")
    path = marker(desk.alpha, before=5)
    assert ready(desk.mgr, project="beta")["take"] == 1
    assert not path.exists()
    assert desk.mgr.status("alpha")["run"]["lines"][-1] == (
        "desk: the run marker could not be used (its field before is not valid); it was removed")
    touch(path, b"{not json")
    assert not desk.mgr.busy("alpha") and not path.exists()
    assert "(it is not JSON)" in desk.mgr.status("alpha")["run"]["lines"][-1]
    assert beta.is_dir()


def test_a_bad_marker_tied_to_a_live_process_stays_busy(desk):
    import os
    me = os.getpid()
    path = marker(desk.alpha, pid=me, created=runs_base.proc_created(me), seconds="five")
    assert desk.mgr.busy("alpha") and path.exists()
    refused(409, desk.mgr.prepare, "alpha", "j_a")
    path.unlink()  # this test's own process is no runner: nothing must adopt it


@pytest.mark.parametrize("field,value", [("seconds", -1), ("guide", float("inf")), ("res", "../x"), ("take", 0),
                                         ("usd", "1"), ("created", -3), ("route", 7), ("started", 1),
                                         ("before", [1, "2"]), ("pid", True), ("file_n", 1.5)])
def test_every_marker_field_is_checked(field, value):
    m = {"run_id": "deadbeef00000000", "project": "alpha", "job": "j_a", "phase": "paid", "take": 1, "file_n": 1,
         "usd": 1.32, "label": "action", "changed": None, "runner": "test", "route": "fal-seedance", "seconds": 5,
         "res": "480p", "guide": 5, "before": [], "pid": None, "created": None,
         "log": "j_a_take1_20261220T000000.log", "started": "2026-12-20T00:00:00Z"}
    assert runs_base.marker_problem(m) is None
    assert runs_base.marker_problem({**m, field: value}) == f"its field {field} is not valid"


def test_a_take_on_disk_blocks_and_registers_without_the_runner(desk):
    jd = desk.alpha / "jobs/j_a"
    touch(jd / "take_1.json", json.dumps({"prediction_id": "req-orphan1", "price_estimate_usd": 1.32}))
    touch(jd / "take_1.mp4", b"video")
    assert desk.mgr.status("alpha")["unfinished"] == [
        {"job": "j_a", "take": 1, "request_id": "req-orphan1", "on_disk": True}]
    e = refused(409, desk.mgr.prepare, "alpha", "j_a")
    assert e.message == runs_facts.ON_DISK
    r = desk.mgr.resume("alpha", "j_a", "req-orphan1")
    run = r["run"]
    assert (run["state"], run["phase"], run["take"], run["usd"], run["logged"]) == ("done", "resume", 1, 1.32, False)
    assert desk.calls("") == []  # the runner was never asked
    (t,) = job_takes(desk.alpha)
    assert t["request_id"] == "req-orphan1" and t["usd"] == 1.32
    assert desk.mgr.status("alpha")["unfinished"] == [] and log_entries(desk.alpha) == []
    assert not desk.mgr.busy()


def test_a_reader_that_cannot_start_leaves_nothing_stuck(desk, monkeypatch):
    class NoThread:
        def __init__(self, *a, **k):
            pass

        def start(self):
            raise RuntimeError("no threads")

    monkeypatch.setattr(runs_paid, "Thread", NoThread)
    q = ready(desk.mgr)
    desk.mgr.start("alpha", q["id"], 1.32, "test", None)
    assert desk.mgr.busy()
    until(lambda: not desk.mgr.busy())
    run = desk.mgr.status("alpha")["run"]
    assert (run["state"], run["take"], run["logged"]) == ("done", 1, True)
    assert len(desk.calls("--go")) == 1


# --------------------------------------------------------------------------- the panel, the outcome, the inputs
def test_nothing_spends_from_the_claude_panel(desk, monkeypatch):
    q = ready(desk.mgr)
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    for call in ((desk.mgr.prepare, "alpha", "j_a"), (desk.mgr.start, "alpha", q["id"], 1.32, "test", None),
                 (desk.mgr.resume, "alpha", "j_a", "req-123456")):
        e = refused(403, *call)
        assert e.message == runs_base.IN_PANEL
    assert desk.mgr.status("alpha")["runner"] == "test"
    monkeypatch.delenv("FILM_DESK_PANEL")
    assert desk.mgr.start("alpha", q["id"], 1.32, "test", None)["ok"]  # the panel's try did not use the quote
    wait_done(desk.mgr)


def test_a_runner_that_ends_with_no_take_is_failed(desk, monkeypatch):
    monkeypatch.setenv("FAKE_RUNNER_MODE", "notake")
    q = ready(desk.mgr)
    desk.mgr.start("alpha", q["id"], 1.32, "test", None)
    run = wait_done(desk.mgr)
    assert (run["state"], run["exit"], run["take"], run["usd"], run["logged"]) == ("failed", 0, None, None, False)
    assert run["lines"][-1] == runs_paid.NO_TAKE


def test_a_refused_take_log_entry_is_shown(desk):
    assert takes.main(["log", str(desk.alpha), "add", "--job", "j_a", "--label", "test", "--take", "1",
                       "--seconds", "5"]) == 0  # take 1 already logged by hand
    q = ready(desk.mgr)
    assert q["first_take"] is False
    desk.mgr.start("alpha", q["id"], 1.32, "test", "rerun")
    run = wait_done(desk.mgr)
    assert run["state"] == "done" and run["logged"] is False
    assert "already logged" in run["log_refused"] and not run["log_refused"].startswith("error")


def test_a_swapped_input_file_refuses_the_start(desk):
    q = ready(desk.mgr)
    touch(desk.alpha / "jobs/j_a/clip.mp4", bytes(range(199)))  # the guide clip job.json sends
    e = refused(409, desk.mgr.start, "alpha", q["id"], 1.32, "test", None)
    assert e.message == "the take changed after the check: prepare again"
    assert desk.calls("--go") == []


def test_only_this_workspaces_fake_is_a_test_runner(desk, tmp_path):
    copy = tmp_path / "fake_seedance_runner.py"
    copy.write_bytes(FAKE.read_bytes())
    assert runs.RunManager(desk.projects, [sys.executable, str(copy)], TOOLS).runner == "live"
    assert runs.RunManager(desk.projects, [sys.executable, str(FAKE)], TOOLS).runner == "test"


def test_the_cleaner():
    c = runs_base.Cleaner(Path("C:/x/projects/alpha"))
    lines = c.text("before\nTraceback (most recent call last):\n  File \"a.py\", line 1, in <module>\n"
                   "    boom()\nValueError: secret detail\nC:\\x\\projects\\alpha\\jobs\\j_a\\take_1.mp4\n"
                   + "y" * 900)
    assert lines == ["before", runs_base.TOOL_FAILED, "jobs\\j_a\\take_1.mp4", "y" * 500]


@pytest.mark.parametrize("line, said", [
    ("submit outcome unknown: the request may be queued and billed. Do NOT resubmit; check x first. HTTP 502 <html>secret", "REQUEST_UNSURE"),
    ("submit refused: HTTP 422 secret.", "REQUEST_REFUSED"), ("upload failed for a.png: HTTP 500 secret (nothing billed)", "UPLOAD_REFUSED"),
    ("poll stopped: status HTTP 404 secret; the job may still be running; resume with --resume r1", "FETCH_REFUSED")])
def test_a_providers_reply_is_told_as_what_is_known(line, said):
    lines = runs_base.Cleaner(Path("C:/x")).text(line + "\nsecret, second line")
    assert lines[0] == getattr(runs_base, said) and "secret" not in " ".join(lines)


# =========================================================================== the local H3 render and the Gemini review
# The real h3_run.py and review_run.py run as the desk runs them, against stand-ins only: the stand-in renderer of
# tests/test_h3_run.py, a stand-in ComfyUI on an ephemeral port, and the agy, ffprobe, ffmpeg and
# fp stand-ins of tests/test_review_run.py. No GPU, no port 8000, nothing sent anywhere.
sys.path.insert(0, str(REPO / "tests"))
import test_targets as tt  # noqa: E402
from test_h3_run import STUB as H3_STUB, Comfy  # noqa: E402
from test_review_run import AGY, FFMPEG, FFPROBE, FP as FP_STUB, build as review_build  # noqa: E402

SLOW = "import os as _o, time as _t\n_t.sleep(float(_o.environ.get('STUB_SLEEP', '0')))\n"


def h3_project(projects: Path, name: str) -> Path:
    p = tt.build(projects, name)
    tt.add_job(p, "j1", refs=[("r001", "first")])
    tt.add_chain(p)
    for jid in ("j1", "c1"):
        assert tt.wp(p, jid)[1] == []
    return p


@pytest.fixture
def lw(tmp_path, monkeypatch):
    """Two h3 projects (job j1 single, c1 a chain) and a manager wired to the stand-ins by its own options."""
    projects = tmp_path / "projects"
    alpha, beta = h3_project(projects, "alpha"), h3_project(projects, "beta")
    stub = touch(tmp_path / "stub_h3_render.py", SLOW + H3_STUB)
    marker = tmp_path / "marker.txt"
    comfy = Comfy()
    monkeypatch.setenv("STUB_MARKER", str(marker))
    for k in ("FILM_DESK_PANEL", "STUB_FAIL", "STUB_NO_FILE", "STUB_SLEEP", "FILM_H3_RENDER", "COMFY_URL"):
        monkeypatch.delenv(k, raising=False)
    opts = dict(h3_render=str(stub), comfy=comfy.url)
    mgr = runs.RunManager(projects, [sys.executable, str(FAKE)], TOOLS, **opts)
    d = SimpleNamespace(projects=projects, alpha=alpha, beta=beta, comfy=comfy, mgr=mgr, opts=opts, stub=stub,
                        calls=lambda: marker.read_text(encoding="utf-8").splitlines() if marker.exists() else [])
    yield d
    until(lambda: not mgr.busy(), timeout=30)
    mgr.shutdown()
    comfy.close()


def tool_done(mgr, project, kind, timeout=60) -> dict:
    t0 = time.time()
    while time.time() - t0 < timeout:
        run = mgr.status(project)[kind]["run"]
        if run and run["state"] != "running":
            return run
        time.sleep(0.2)
    raise AssertionError(f"the {kind} run did not end")


def h3_takes(p: Path, jid="j1") -> list[dict]:
    return next(j for j in tt.load(p)["scenes"][0]["jobs"] if j["id"] == jid)["takes"]


def test_local_prepare_quotes_the_dry_run_and_starts_nothing(lw):
    q = lw.mgr.local_prepare("alpha", "j1")
    assert isinstance(q["quote"], str) and q["expires_s"] == 600
    assert (q["job"], q["target"], q["grade"], q["mode"], q["problems"]) == ("j1", "h3", "draft", "i2v", [])
    assert "take_1.mp4" in q["writes"] and "minutes" not in q
    assert any("reachable; queue 0 running" in ln for ln in q["lines"])
    assert lw.calls() == [] and h3_takes(lw.alpha) == [] and lw.comfy.other == []
    assert not (lw.alpha / "takes" / "runs" / "going.json").exists()


def test_a_long_take_is_quoted_in_parts(lw):
    q = lw.mgr.local_prepare("alpha", "c1")
    assert q["mode"] == "chain" and q["problems"] == [] and lw.calls() == []
    assert any("chain of 3 segments x 209 frames" in ln for ln in q["lines"])


def test_a_package_with_problems_is_refused_with_them(lw):
    led = tt.load(lw.alpha)
    led["scenes"][0]["jobs"][0]["duration_s"] = 22
    tt.save(lw.alpha, led)
    tt.wp(lw.alpha, "j1")
    e = refused(409, lw.mgr.local_prepare, "alpha", "j1")
    assert any("22 s is too long for one H3 take" in ln for ln in e.lines)
    refused(409, lw.mgr.local_prepare, "alpha", "nope")
    e = refused(409, lw.mgr.local_prepare, "alpha", "../x")
    assert e.message == "that is not a take of this project"


def test_local_start_renders_once_and_ends_done(lw):
    q = lw.mgr.local_prepare("alpha", "j1")
    refused(410, lw.mgr.local_start, "alpha", "wrong", "j1")
    e = refused(400, lw.mgr.local_start, "alpha", q["quote"], "j2")  # the confirm is the job id
    assert e.message == "confirm with the take id, j1"
    r = lw.mgr.local_start("alpha", q["quote"], "j1")["run"]
    assert (r["kind"], r["job"], r["state"], r["found"]) == ("local", "j1", "running", False)
    refused(410, lw.mgr.local_start, "alpha", q["quote"], "j1")  # used once
    run = tool_done(lw.mgr, "alpha", "local")
    assert (run["state"], run["exit"], run["outcome"]) == ("done", 0, runs_base.LOCAL_END["done"])
    assert "registered (pending)" in run["said"] and "Traceback" not in json.dumps(run)
    (t,) = h3_takes(lw.alpha)
    assert t["usd"] == 0 and t["request_id"].startswith("h3-local-")
    assert len(lw.calls()) == 1 and f"COMFY_URL={lw.comfy.url}" in lw.calls()[0]
    text = (lw.alpha / run["log"]).read_text(encoding="utf-8")
    assert "version: " in text and run["log"].startswith("takes/runs/j1_local_")
    assert not (lw.alpha / "takes/runs/going.json").exists() and lw.mgr.status("alpha")["local"]["busy"] is None


def test_the_quote_ends_with_a_ledger_or_package_change_or_after_ten_minutes(lw, monkeypatch):
    q = lw.mgr.local_prepare("alpha", "j1")
    led = tt.load(lw.alpha)
    led["title"] = "Changed"
    tt.save(lw.alpha, led)
    e = refused(409, lw.mgr.local_start, "alpha", q["quote"], "j1")
    assert "changed since the dry run" in e.message
    refused(410, lw.mgr.local_start, "alpha", q["quote"], "j1")
    q = lw.mgr.local_prepare("alpha", "j1")
    tt.wp(lw.alpha, "j1")  # package.json written again
    pkg = lw.alpha / "jobs/j1/package.json"
    pkg.write_text(pkg.read_text(encoding="utf-8") + " ", encoding="utf-8")
    refused(409, lw.mgr.local_start, "alpha", q["quote"], "j1")
    tt.wp(lw.alpha, "j1")
    monkeypatch.setattr(runs_local, "LOCAL_QUOTE_S", 0)
    q = lw.mgr.local_prepare("alpha", "j1")
    refused(410, lw.mgr.local_start, "alpha", q["quote"], "j1")
    assert lw.calls() == []


def test_each_end_of_a_local_render_is_one_sentence(lw, monkeypatch):
    lw.comfy.pending = [["y"]]
    q = lw.mgr.local_prepare("alpha", "j1")  # the dry run reports the queue; the go refuses on it
    refused(409, lw.mgr.local_start, "alpha", q["quote"], "j1")  # and the desk before it
    q = lw.mgr.local_prepare("alpha", "j1")
    with monkeypatch.context() as m:  # the job came between the desk's look and the runner's own
        m.setattr(comfy_canvas, "read", lambda url: {"running": 0, "pending": 0, "holds": False, "id": None, "lines": []})
        lw.mgr.local_start("alpha", q["quote"], "j1")
    run = tool_done(lw.mgr, "alpha", "local")
    assert (run["state"], run["exit"], run["outcome"]) == (
        "refused", 3, "Not started: ComfyUI is working on something else now. Start this again when that is done.")
    assert run["said"].startswith("refused: ComfyUI's queue is not empty")
    lw.comfy.pending = []
    monkeypatch.setenv("STUB_FAIL", "1")
    q = lw.mgr.local_prepare("alpha", "j1")
    lw.mgr.local_start("alpha", q["quote"], "j1")
    run = tool_done(lw.mgr, "alpha", "local")
    assert (run["state"], run["exit"]) == ("failed", 4) and run["said"].startswith("failed: ComfyUI is busy, so nothing was queued; log")
    assert h3_takes(lw.alpha) == []


def test_stop_ends_the_local_render_of_that_job_only(lw, monkeypatch):
    monkeypatch.setenv("STUB_SLEEP", "30")
    lw.comfy.stops = []
    assert refused(409, lw.mgr.local_stop, "alpha", "j1").message == "no render of this take is going"
    q = lw.mgr.local_prepare("alpha", "j1")
    lw.mgr.local_start("alpha", q["quote"], "j1")
    refused(409, lw.mgr.local_stop, "alpha", "c1")
    refused(409, lw.mgr.comfy_bring, "alpha", "j1", None, str(touch(lw.alpha / "refs/_inbox/x.mp4", "v")))  # it would take its number
    assert lw.mgr.local_stop("alpha", "j1") == {"ok": True}
    run = tool_done(lw.mgr, "alpha", "local")
    assert (run["state"], run["exit"], run["outcome"]) == ("stopped", 6, runs_base.LOCAL_END["stopped"])
    assert h3_takes(lw.alpha) == [] and not list((lw.alpha / "takes/runs").glob("*.stop"))
    assert lw.mgr.local_prepare("alpha", "j1")["problems"] == []  # it can start again


def test_a_video_made_by_hand_is_brought_in_through_the_desk(lw, tmp_path, monkeypatch):
    monkeypatch.setenv("FILM_FFPROBE", str(touch(tmp_path / "probe.py", "print('{\"streams\": [{\"codec_type\": \"video\"}]}')\n")))
    lw.mgr.comfy_output = str(tmp_path / "output")
    assert lw.mgr.comfy_found("alpha", "j1") == {"videos": []}
    made = touch(tmp_path / "output/barsheet/alpha/j1/clip_00001.mp4", "a video")
    v, = lw.mgr.comfy_found("alpha", "j1")["videos"]
    assert v["name"] == made.name and set(v) == {"name", "bytes", "at"}  # no path of this PC
    refused(409, lw.mgr.comfy_bring, "alpha", "j1", "../j1/clip_00001.mp4")
    assert lw.mgr.comfy_bring("alpha", "j1", made.name)["take"] == 1 and len(h3_takes(lw.alpha)) == 1
    e = refused(409, lw.mgr.comfy_bring, "alpha", "j1", None, str(made))
    assert e.message == "That video is Version 1 of this take already."
    refused(409, lw.mgr.comfy_export, "alpha", "../x")


def test_one_render_at_a_time_across_projects_and_with_the_paid_take(lw, monkeypatch):
    monkeypatch.setenv("STUB_SLEEP", "3")
    q = lw.mgr.local_prepare("alpha", "j1")
    lw.mgr.local_start("alpha", q["quote"], "j1")
    st = lw.mgr.status("beta")
    assert st["busy"] == {"project": "alpha", "job": "j1"} and st["local"]["busy"] == {**st["busy"], "kind": "local"}
    refused(409, lw.mgr.local_prepare, "beta", "j1")
    refused(409, lw.mgr.prepare, "beta", "j1")  # the paid take shares the slot
    assert lw.mgr.busy("alpha") and not lw.mgr.busy("beta")
    tool_done(lw.mgr, "alpha", "local")
    assert lw.mgr.local_prepare("beta", "j1")["problems"] == []


def test_a_local_render_outlives_the_desk_and_the_next_desk_finishes_it(lw, monkeypatch):
    monkeypatch.setenv("STUB_SLEEP", "3")
    q = lw.mgr.local_prepare("alpha", "j1")
    lw.mgr.local_start("alpha", q["quote"], "j1")
    lw.mgr.shutdown()  # the desk closes; h3_run goes on
    second = runs.RunManager(lw.projects, [sys.executable, str(FAKE)], TOOLS, **lw.opts)
    try:
        st = second.status("alpha")
        assert st["local"]["run"]["state"] == "running" and st["local"]["run"]["found"] is True
        refused(409, second.local_prepare, "beta", "j1")
        run = tool_done(second, "alpha", "local")
        assert run["state"] == "done" and run["exit"] is None and len(h3_takes(lw.alpha)) == 1
    finally:
        second.shutdown()
    assert lw.calls() and len(lw.calls()) == 1


def tool_marker(p: Path, phase="local", log_text="", **over) -> Path:
    name = "j1_local_20261220T000000_abcd.log" if phase == "local" else "review_20261220T000000_abcd.log"
    m = {"run_id": "feedface00000000", "project": p.name, "job": "j1" if phase == "local" else None,
         "key": None if phase == "local" else "take:j_a/1", "phase": phase, "runner": "test", "pid": dead_pid(),
         "created": None, "log": name, "started": "2026-12-20T00:00:00Z", **over}
    touch(p / "takes/runs" / name, log_text)
    return touch(p / "takes/runs" / ("going.json" if phase == "local" else "review.json"), json.dumps(m))


def test_a_dead_local_render_is_finished_from_its_log(lw):
    path = tool_marker(lw.alpha, log_text="job j1 ...\nrefused: ComfyUI is not reachable at http://x. Start it.\n")
    run = lw.mgr.status("alpha")["local"]["run"]
    assert (run["state"], run["exit"], run["found"]) == ("refused", None, True)
    assert run["said"].startswith("refused: ComfyUI is not reachable") and not path.exists()
    path = tool_marker(lw.alpha, log_text="take: x\nledger: take j1/1 registered (pending) $0.00\nlog: y\n")
    assert lw.mgr.status("alpha")["local"]["run"]["state"] == "done" and not path.exists()
    path = tool_marker(lw.alpha, log_text="half a line")
    assert lw.mgr.status("alpha")["local"]["run"]["outcome"] == runs_base.LOCAL_END["unknown"]


def test_a_pidless_local_marker_stays_busy_while_its_log_is_recent(lw):
    path = tool_marker(lw.alpha, pid=None)
    import os
    old = time.time() - 3 * 3600
    os.utime(path, (old, old))
    assert lw.mgr.busy("alpha")
    refused(409, lw.mgr.local_prepare, "beta", "j1")
    log_file = lw.alpha / "takes/runs/j1_local_20261220T000000_abcd.log"
    os.utime(log_file, (time.time() - runs_base.LOCAL_MAX_S - 5,) * 2)
    assert not lw.mgr.busy() and not path.exists()


def test_neither_start_from_a_claude_panel(lw, monkeypatch):
    q = lw.mgr.local_prepare("alpha", "j1")
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    assert refused(403, lw.mgr.local_start, "alpha", q["quote"], "j1").message == runs_local.LOCAL_IN_PANEL
    refused(403, lw.mgr.local_prepare, "alpha", "j1")
    refused(403, lw.mgr.review_prepare, "alpha", "take:j1/1")
    refused(403, lw.mgr.review_start, "alpha", "q")
    assert lw.calls() == []


def test_health_says_live_test_or_none(lw, tmp_path):
    assert lw.mgr.local_kind() == "test"
    assert runs.RunManager(lw.projects, None, TOOLS).local_kind() == "live"  # the tools' defaults: the real ComfyUI
    assert runs.RunManager(lw.projects, None, TOOLS, comfy=lw.comfy.url).local_kind() == "live"  # barsheet's own renderer
    assert runs.RunManager(lw.projects, None, TOOLS, **{**lw.opts, "comfy": "http://127.0.0.1:8000"}).local_kind() == "live"
    stub = touch(tmp_path / "agy_stub.py", AGY)
    health = runs.RunManager(lw.projects, None, TOOLS, reviewer_tool=str(stub)).health()
    assert (health["local"], health["reviewer"]) == ("live", "test")
    assert runs.RunManager(lw.projects, None, TOOLS, reviewer_tool=str(tmp_path / "none.exe")).reviewer_kind() == "none"


# --------------------------------------------------------------------------- the review
@pytest.fixture
def rw(tmp_path, monkeypatch):
    projects = tmp_path / "projects"
    p = review_build(projects)  # projects/proj: a take, versions, a library, cast and places
    tools = tmp_path / "tools"
    agy = touch(tools / "agy_stub.py", SLOW + AGY)
    marks = {k: tmp_path / f"{k}.txt" for k in ("agy", "fp", "ffmpeg")}
    monkeypatch.setenv("FILM_FFPROBE", str(touch(tools / "ffprobe_stub.py", FFPROBE)))
    monkeypatch.setenv("FILM_FFMPEG", str(touch(tools / "ffmpeg_stub.py", FFMPEG)))
    monkeypatch.setenv("FILM_FP", str(touch(tools / "fp_stub.py", FP_STUB)))
    monkeypatch.setenv("STUB_MARKER", str(marks["agy"]))
    monkeypatch.setenv("STUB_FP_MARKER", str(marks["fp"]))
    monkeypatch.setenv("STUB_FFMPEG_MARKER", str(marks["ffmpeg"]))
    for k in ("STUB_MODE", "STUB_CHECK", "STUB_PROBE", "STUB_FP_EXIT", "STUB_PROXY_BYTES", "FILM_DESK_PANEL",
              "FILM_DESK_REVIEW", "FILM_REVIEW_TOOL", "STUB_SLEEP"):
        monkeypatch.delenv(k, raising=False)
    mgr = runs.RunManager(projects, None, TOOLS, reviewer_tool=str(agy))
    d = SimpleNamespace(p=p, projects=projects, mgr=mgr, agy=agy,
                        sent=lambda: marks["agy"].read_text(encoding="utf-8").splitlines() if marks["agy"].exists() else [],
                        registered=lambda: marks["fp"].read_text(encoding="utf-8").splitlines()
                        if marks["fp"].exists() else [])
    yield d
    until(lambda: mgr.status("proj")["review"]["busy"] is None, timeout=30)
    mgr.shutdown()


def test_review_prepare_shows_the_brief_and_the_files_and_sends_nothing(rw):
    r = rw.mgr.review_prepare("proj", "take:j_a/1")
    assert isinstance(r["quote"], str) and r["key"] == "take:j_a/1" and r["expires_s"] == 600
    assert "Do not give a quality judgment" in r["brief"] and "Ana walks in" in r["brief"]
    n = {f: (rw.p / f).stat().st_size for f in ("jobs/j_a/take_1.mp4", "cast/ana_sheet.png", "plates/hall.png")}
    assert r["files"] == [{"name": f, "bytes": n[f], "size": runs_base.size_text(n[f]), "mb": n[f] / 1e6, "proxy": False,
                           "shows": shows} for f, shows in zip(n, (None, "the sheet of Ana", "the plate of Hall"))]
    total = sum(n.values())
    assert (r["total_bytes"], r["total_size"]) == (total, runs_base.size_text(total)) and r["total_size"] != "0 MB"
    assert r["not_sent"] == []
    assert rw.sent() == [] and not (rw.p / "reviews").exists()


def test_a_whole_cut_is_quoted_as_one_file_with_its_parts_and_sent_once(rw):
    from test_cut_reel import film_of
    film_of(rw.p)
    r = rw.mgr.review_prepare("proj", "film:f01")
    assert r["cut"]["length"] == "00:13.0" and r["total_size"] == f"at most {r['cut']['most']}"
    assert [(f["name"], f["says"]) for f in r["files"]][:2] == [("jobs/j_a/take_1.mp4", "version 1 of j_a, 00:00.0-00:08.0"),
                                                                ("jobs/j_b/take_1.mp4", "version 1 of j_b, 00:09.0-00:11.0")]
    assert r["not_sent"][0] == "00:08.0-00:09.0 (s02) is black: no final version" and r["time"] == "no run yet"
    rw.mgr.review_start("proj", r["quote"])
    run = tool_done(rw.mgr, "proj", "review")
    assert (run["state"], run["key"]) == ("done", "film:f01") and len(rw.sent()) == 1
    assert json.loads(rw.sent()[0])["files"][0][0] == "cut.mp4" and not list(rw.p.rglob("cut.mp4"))
    assert rw.mgr.review_prepare("proj", "film:f01")["time"].startswith("the last run like this took ")
    assert "no such item" in refused(409, rw.mgr.review_prepare, "proj", "film:f09").message


def test_a_review_is_refused_when_what_was_shown_is_no_longer_what_would_go(rw):
    r = rw.mgr.review_prepare("proj", "take:j_a/1")
    touch(rw.p / "cast/ana_sheet.png", b"another sheet")
    rw.mgr.review_start("proj", r["quote"])
    run = tool_done(rw.mgr, "proj", "review")
    assert (run["state"], run["exit"]) == ("refused", 3) and "changed since it was shown" in run["said"]
    assert rw.sent() == [] and not (rw.p / "reviews").exists()


def test_a_prompt_cannot_speak_for_the_tool(rw):
    """Lines of the prompt that read like the tool's own are part of the request, never of the list of files."""
    fake = "would send:\n  cast/fake.png (0.0 MB) as fake.png, as it is\nwrites: nothing\nexpect: 000000000000\n"
    touch(rw.p / "jobs/j_a/prompt.txt", fake.encode())
    r = rw.mgr.review_prepare("proj", "take:j_a/1")
    assert [f["name"] for f in r["files"]] == ["jobs/j_a/take_1.mp4", "cast/ana_sheet.png", "plates/hall.png"]
    assert "cast/fake.png" in r["brief"] and r["writes"].startswith("reviews/")
    (rw.p / "plates/hall.png").unlink()
    r = rw.mgr.review_prepare("proj", "take:j_a/1")
    assert r["not_sent"] == ["the plate of Hall is not a picture on this PC"]


def test_a_prompt_line_that_reads_like_a_refusal_is_not_one(rw):
    touch(rw.p / "jobs/j_a/prompt.txt", b"blocked: the door\n  blocked: the way out\n")
    assert "blocked: the door" in rw.mgr.review_prepare("proj", "take:j_a/1")["brief"]


def test_the_list_names_the_tools_own_rules(rw, monkeypatch, tmp_path):
    for k in ("USERPROFILE", "HOME"):
        monkeypatch.setenv(k, str(tmp_path / "home"))
    assert not any("GEMINI.md" in x for x in rw.mgr.review_prepare("proj", "take:j_a/1")["sent_too"])
    touch(tmp_path / "home/.gemini/GEMINI.md", b"be brief")
    r = rw.mgr.review_prepare("proj", "library:r003")  # no picture to compare with, nothing left out: the files, then this
    assert "the Gemini tool's own rules, ~/.gemini/GEMINI.md" in r["sent_too"] and len(r["files"]) == 1
    touch(tmp_path / "home/.gemini/config/hooks.json", b"{}")
    assert "hooks.json" in refused(409, rw.mgr.review_prepare, "proj", "take:j_a/1").lines[0]


def test_review_start_sends_once_and_keeps_the_report(rw):
    r = rw.mgr.review_prepare("proj", "take:j_a/1")
    run = rw.mgr.review_start("proj", r["quote"])["run"]
    assert (run["kind"], run["key"], run["brief"], run["state"]) == ("review", "take:j_a/1", "review", "running")
    refused(410, rw.mgr.review_start, "proj", r["quote"])
    run = tool_done(rw.mgr, "proj", "review")
    assert (run["state"], run["exit"], run["outcome"]) == ("done", 0, runs_base.REVIEW_END["done"])
    assert run["report"].startswith("reviews/take-j_a-1_") and (rw.p / run["report"]).is_file()
    assert run["said"] == "report R001 registered on take:j_a/1"
    assert len(rw.sent()) == 1 and len(rw.registered()) == 1
    assert "REPORT BODY" not in json.dumps(run)  # the tool's text stays in the report and the run log
    assert not (rw.p / "takes/runs/review.json").exists()


@pytest.mark.parametrize("mode,state,code", [("signin", "signin", 5), ("quota", "quota", 6), ("error", "failed", 4),
                                             ("credits-spent", "credits", 8), ("busy", "turned", 9)])
def test_each_end_of_a_review_is_one_sentence(rw, monkeypatch, mode, state, code):
    monkeypatch.setenv("STUB_MODE", mode)
    r = rw.mgr.review_prepare("proj", "take:j_a/1")
    rw.mgr.review_start("proj", r["quote"])
    run = tool_done(rw.mgr, "proj", "review")
    assert (run["state"], run["exit"], run["outcome"]) == (state, code, runs_base.REVIEW_END[state])
    assert run["report"] is None and "authentication required" not in json.dumps(run)


def test_a_list_nobody_sends_gives_its_place_back(rw):
    q = rw.mgr.review_prepare("proj", "take:j_a/1")["quote"]
    assert rw.mgr.arrivals._holds(rw.p) and rw.mgr.review_cancel("proj", "another") == {"ok": True} and rw.mgr.arrivals._holds(rw.p)
    rw.mgr.review_cancel("proj", q)
    assert rw.mgr.arrivals._holds(rw.p) is None and refused(410, rw.mgr.review_start, "proj", q) and rw.sent() == []


def test_one_review_at_a_time_per_project_beside_the_render_slot(rw, monkeypatch):
    monkeypatch.setenv("STUB_SLEEP", "3")
    r = rw.mgr.review_prepare("proj", "take:j_a/1")
    rw.mgr.review_start("proj", r["quote"])
    assert rw.mgr.status("proj")["review"]["busy"] == {"key": "take:j_a/1"}
    assert refused(409, rw.mgr.review_prepare, "proj", "cast:Ana").message == runs_tools.REVIEW_BUSY
    assert not rw.mgr.busy()  # the render slot is free
    tool_done(rw.mgr, "proj", "review")
    assert rw.mgr.review_prepare("proj", "cast:Ana")["files"][0]["name"] == "cast/ana_sheet.png"


def test_review_input_is_checked_and_a_tool_refusal_passes_through(rw):
    assert refused(409, rw.mgr.review_prepare, "proj", "-x").message == runs_tools.NO_ITEM + "-x"
    refused(409, rw.mgr.review_prepare, "proj", "nothing:1")
    refused(400, rw.mgr.review_prepare, "proj", "take:j_a/1", "a\nb")
    for key in ("take:j_a/9", "take:j_zz/1", "cast:Nobody", "library:r999", "shot:s09_01"):
        assert refused(409, rw.mgr.review_prepare, "proj", key).message == runs_tools.NO_ITEM + key  # the tool's line: log
    e = refused(409, rw.mgr.review_prepare, "proj", "rung:s01/beats")  # a known item the tool will not review
    assert "is text; Gemini reviews pictures, video and sound" in e.message
    gone = runs.RunManager(rw.projects, None, TOOLS, reviewer_tool=str(rw.p / "no_tool.exe"))
    e = refused(409, gone.review_prepare, "proj", "take:j_a/1")
    assert any("agy command-line tool is not installed" in ln for ln in e.lines)


def test_a_review_found_after_a_restart_is_finished_from_its_log(rw):
    path = tool_marker(rw.p, phase="review",
                       log_text="failed: the agy tool has no sign-in on this PC; the owner runs agy login once\n")
    run = rw.mgr.status("proj")["review"]["run"]
    assert (run["state"], run["found"], run["exit"]) == ("signin", True, None) and not path.exists()
    path = tool_marker(rw.p, phase="review", key=5)
    run = rw.mgr.status("proj")["review"]["run"]
    assert "review marker could not be used (its field key is not valid)" in run["outcome"] and not path.exists()


def test_the_review_brief_is_review_or_arc(rw):
    assert rw.mgr.review_prepare("proj", "take:j_a/1")["brief_kind"] == "review"
    e = refused(409, rw.mgr.review_prepare, "proj", "take:j_a/1", None, "arc")  # arc reads a library video only
    assert e.message.startswith("--brief arc reads one video from the library")
    refused(400, rw.mgr.review_prepare, "proj", "take:j_a/1", None, "story")
    assert rw.sent() == []


# --------------------------------------------------------------------------- the voice run
from test_voice_run import KEY as VOICE_KEY, Stub as VoiceStub, ledger as voice_ledger  # noqa: E402
from test_voice_run import FP_STUB as VOICE_FP_STUB  # noqa: E402


@pytest.fixture
def vw(tmp_path, monkeypatch):
    """projects/proj with scene s01's two lines; a loopback ElevenLabs stand-in; a temp key file with a made-up value."""
    from http.server import ThreadingHTTPServer
    srv = ThreadingHTTPServer(("127.0.0.1", 0), VoiceStub)
    srv.daemon_threads = True
    srv.calls, srv.modes = [], ["ok"]
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    projects = tmp_path / "projects"
    p = projects / "proj"
    voice_ledger(p)
    key = touch(tmp_path / "secret" / "key.txt", VOICE_KEY + "\n")
    fmark = tmp_path / "fp.txt"
    monkeypatch.setenv("FILM_FP", str(touch(tmp_path / "tools" / "fp_stub.py", VOICE_FP_STUB)))
    monkeypatch.setenv("STUB_FP_MARKER", str(fmark))
    for k in ("FILM_DESK_PANEL", "STUB_FP_EXIT", "FILM_ELEVENLABS_URL", "FILM_ELEVENLABS_KEY_FILE",
              "FILM_ELEVENLABS_VOICES"):
        monkeypatch.delenv(k, raising=False)
    opts = dict(voice_api=f"http://127.0.0.1:{srv.server_address[1]}", voice_key_file=str(key),
                voices_file=str(tmp_path / "voices.json"))
    mgr = runs.RunManager(projects, None, TOOLS, **opts)
    d = SimpleNamespace(p=p, projects=projects, srv=srv, key=key, mgr=mgr, opts=opts,
                        placed=lambda: fmark.read_text(encoding="utf-8").splitlines() if fmark.exists() else [])
    yield d
    until(lambda: mgr.status("proj")["voice"]["busy"] is None, timeout=30)
    mgr.shutdown()
    srv.shutdown()
    srv.server_close()


def test_voice_prepare_lists_the_lines_and_the_characters_and_sends_nothing(vw):
    q = vw.mgr.voice_prepare("proj", "s01")
    assert isinstance(q["quote"], str) and q["expires_s"] == 600 and q["scene"] == "s01"
    assert q["lines"] == [
        {"id": "l01", "who": "Ana", "voice_name": "Ava", "voice_id": "VOICEana123", "chars": 15, "at_s": 2.5,
         "file": "audio/voice/s01_l01_<stamp>.mp3", "text": "Is anyone here?"},
        {"id": "l02", "who": "narrator", "voice_name": None, "voice_id": "VOICEnar999", "chars": 37, "at_s": None,
         "file": "audio/voice/s01_l02_<stamp>.mp3", "text": "Nobody had come to the hall in years."}]
    assert (q["skipped"], q["chars"], q["left"], q["model"], q["problems"]) == (0, 52, None,
                                                                               "eleven_multilingual_v2", [])
    assert "audio/voice" in q["writes"]
    assert vw.mgr.voice_prepare("proj", "s01", ["l02"])["chars"] == 37
    assert vw.srv.calls == [] and VOICE_KEY not in json.dumps(q)


def test_voice_start_needs_the_characters_back_and_speaks_once(vw):
    q = vw.mgr.voice_prepare("proj", "s01")
    for wrong in (51, "52", True, None):
        e = refused(400, vw.mgr.voice_start, "proj", q["quote"], wrong)
        assert e.message == "confirm with the number of characters, 52"
    r = vw.mgr.voice_start("proj", q["quote"], 52)["run"]
    assert (r["kind"], r["scene"], r["state"]) == ("voice", "s01", "running")
    refused(410, vw.mgr.voice_start, "proj", q["quote"], 52)
    run = tool_done(vw.mgr, "proj", "voice")
    assert (run["state"], run["exit"], run["outcome"]) == ("done", 0, runs_base.VOICE_END["done"])
    assert run["said"].startswith("done: 2 line(s), 52 characters")
    assert [c["method"] for c in vw.srv.calls] == ["POST", "POST"] and len(vw.placed()) == 2
    assert not (vw.p / "takes/runs/voice.json").exists() and run["log"].startswith("takes/runs/s01_desk_voice_")
    assert VOICE_KEY not in (vw.p / run["log"]).read_text(encoding="utf-8") + json.dumps(run)


def test_a_failed_voice_request_is_one_sentence(vw):
    vw.srv.modes = ["500"]
    q = vw.mgr.voice_prepare("proj", "s01")
    vw.mgr.voice_start("proj", q["quote"], 52)
    run = tool_done(vw.mgr, "proj", "voice")
    assert (run["state"], run["exit"], run["outcome"]) == ("failed", 4, runs_base.VOICE_END["failed"])
    assert vw.placed() == []


def test_one_voice_run_per_project_beside_the_render_slot(vw):
    vw.srv.modes = ["hang", "ok"]
    q = vw.mgr.voice_prepare("proj", "s01")
    vw.mgr.voice_start("proj", q["quote"], 52)
    assert vw.mgr.status("proj")["voice"]["busy"] == {"scene": "s01"}
    assert refused(409, vw.mgr.voice_prepare, "proj", "s01").message == runs_tools.VOICE_BUSY
    assert not vw.mgr.busy()
    assert tool_done(vw.mgr, "proj", "voice")["state"] == "done"


def test_a_voice_run_found_after_a_restart_is_finished_from_its_log(vw):
    name = "s01_desk_voice_20261220T000000_abcd.log"
    touch(vw.p / "takes/runs" / name, "l01: audio/voice/x.mp3; audio a01 added\nmade but not registered: l02 is in x\n")
    path = touch(vw.p / "takes/runs/voice.json", json.dumps(
        {"run_id": "feedface00000000", "project": "proj", "job": None, "key": None, "scene": "s01", "phase": "voice",
         "runner": "test", "pid": dead_pid(), "created": None, "log": name, "started": "2026-12-20T00:00:00Z"}))
    run = vw.mgr.status("proj")["voice"]["run"]
    assert (run["state"], run["found"], run["exit"]) == ("unregistered", True, None) and not path.exists()


def test_voices_refresh_and_the_voices_file(vw, monkeypatch):
    assert vw.mgr.voices() == {"voices": [], "left": None, "fetched": None, "time": "no run yet"}
    assert vw.mgr.voices_refresh() == {"ok": True, "voices": 2, "left": 98800}
    v = vw.mgr.voices()
    assert v["voices"] == [{"id": "VOICEaaa111", "name": "Ava"}, {"id": "VOICEbbb222", "name": "Bram Deep"}]
    assert v["left"] == 98800 and isinstance(v["fetched"], str) and v["time"].startswith("the last run like this took ")
    assert vw.mgr.voice_prepare("proj", "s01")["left"].startswith("98800 of 100000")
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    refused(403, vw.mgr.voices_refresh)
    refused(403, vw.mgr.voice_prepare, "proj", "s01")
    refused(403, vw.mgr.voice_start, "proj", "q", 52)


def test_voice_input_health_and_a_missing_key(vw, tmp_path):
    refused(409, vw.mgr.voice_prepare, "proj", "../s01")
    refused(400, vw.mgr.voice_prepare, "proj", "s01", ["l01", "-x"])
    refused(409, vw.mgr.voice_prepare, "proj", "s09")  # the tool's own line: unknown scene
    assert vw.mgr.health()["voice"] == "test"
    assert runs.RunManager(vw.projects, None, TOOLS, voice_key_file=str(vw.key)).voice_kind() == "live"
    gone = runs.RunManager(vw.projects, None, TOOLS, **{**vw.opts, "voice_key_file": str(tmp_path / "none.txt")})
    assert gone.voice_kind() == "none"
    e = refused(409, gone.voice_prepare, "proj", "s01")
    assert any("none.txt is missing" in ln for ln in e.lines)
    assert vw.srv.calls == []


# --------------------------------------------------------------------------- the desk's own bugs and the panel mark
def test_a_runner_refusing_the_desks_arguments_is_the_desks_bug_not_a_ledger_error(vw, monkeypatch, caplog):
    """argparse's usage text and exit 2 (an unknown flag) is told apart from a runner's own exit 2 (the ledger)."""
    real = vw.mgr._voice_args
    q = vw.mgr.voice_prepare("proj", "s01")
    monkeypatch.setattr(vw.mgr, "_voice_args", lambda: [*real(), "--no-such-flag"])  # the stand-in --api stays
    with caplog.at_level(logging.ERROR, logger=runs.log.name):
        e = refused(500, vw.mgr.voice_prepare, "proj", "s01")  # the dry run
        assert e.message == runs_base.TOOL_FAILED and "usage" not in e.message
        assert refused(500, vw.mgr.voices_refresh).message == runs_base.TOOL_FAILED
    assert "--no-such-flag" in caplog.text
    monkeypatch.setattr(vw.mgr, "_voice_args", real)
    q = vw.mgr.voice_prepare("proj", "s01")
    monkeypatch.setattr(vw.mgr, "_voice_args", lambda: [*real(), "--no-such-flag"])
    vw.mgr.voice_start("proj", q["quote"], 52)  # the start
    run = tool_done(vw.mgr, "proj", "voice")
    assert (run["state"], run["exit"], run["outcome"], run["said"]) == ("error", 2, runs_tools.TOOL_FAULT, None)
    assert vw.srv.calls == [] and vw.placed() == []
    # a runner's own exit 2 still reads as its ledger error
    assert not runs_base.usage_error(2, "error: the ledger could not be read\n")
    assert runs_base.usage_error(2, "usage: h3_run.py [-h] project job\nh3_run.py: error: unrecognized arguments: --x\n")
    assert runs_base.usage_error(None, "usage: voice_run.py voices [-h]\nvoice_run.py voices: error: unrecognized\n")


@pytest.mark.parametrize("name", ["FILM_DESK_PANEL", "film_desk_panel"])
def test_the_panel_mark_is_absent_from_every_child_environment(lw, monkeypatch, name):
    monkeypatch.setenv(name, "")
    env = lw.mgr._env()
    assert not any(k.upper() == "FILM_DESK_PANEL" for k in env)  # absent, not empty


def _mark_set_but_gate_open(monkeypatch):
    """The mark in the desk's own environment (empty), the desk's gate opened: only the child's environment decides
    whether the runner refuses --go. A leak shows as a refused run."""
    monkeypatch.setenv("FILM_DESK_PANEL", "")
    for m in (runs_facts, runs_local, runs_paid, runs_tools):
        monkeypatch.setattr(m, "in_panel", lambda: False)


def test_the_panel_mark_never_reaches_a_voice_start(vw, monkeypatch):
    plain = vw.mgr.voice_prepare("proj", "s01")
    _mark_set_but_gate_open(monkeypatch)
    q = vw.mgr.voice_prepare("proj", "s01")  # the dry run reads the same with the mark set
    assert {k: v for k, v in q.items() if k != "quote"} == {k: v for k, v in plain.items() if k != "quote"}
    vw.mgr.voice_start("proj", q["quote"], 52)
    run = tool_done(vw.mgr, "proj", "voice")
    assert (run["state"], run["exit"]) == ("done", 0), run


def test_the_panel_mark_never_reaches_a_local_start(lw, monkeypatch):
    _mark_set_but_gate_open(monkeypatch)
    q = lw.mgr.local_prepare("alpha", "j1")
    lw.mgr.local_start("alpha", q["quote"], "j1")
    assert tool_done(lw.mgr, "alpha", "local")["state"] == "done"


def test_the_panel_mark_never_reaches_a_review_start(rw, monkeypatch):
    _mark_set_but_gate_open(monkeypatch)
    r = rw.mgr.review_prepare("proj", "take:j_a/1")
    rw.mgr.review_start("proj", r["quote"])
    assert tool_done(rw.mgr, "proj", "review")["state"] == "done"


# --------------------------------------------------------------------------- a provider's own reply stays off the page
BODY_MARK = "PROVIDER-BODY-7c1e"
BODY_RUNNER = f'''import sys
args = sys.argv[1:]
print("  job      j_a  route fal-seedance", flush=True)
if "--go" in args:
    print("  uploading 2 files", flush=True)
    sys.exit('upload of clip.mp4 failed: HTTP 422 {{"detail": "{BODY_MARK} bad file",\\n  "trace": "{BODY_MARK}-2"}} '
             '(nothing billed)')
sys.exit('upload failed for clip.mp4: HTTP 403 <html>{BODY_MARK}</html> (nothing billed)')
'''


def test_a_providers_reply_never_reaches_the_page(desk, tmp_path, caplog):
    stub = touch(tmp_path / "body_runner.py", BODY_RUNNER)
    mgr = runs.RunManager(desk.projects, [sys.executable, str(stub)], TOOLS)
    with caplog.at_level(logging.WARNING, logger=runs.log.name):
        r = mgr.prepare("alpha", "j_a")
    assert not r["ok"] and r["stage"] == "dry"
    assert runs_base.UPLOAD_REFUSED in r["lines"] and "nothing billed" in r["lines"]
    assert BODY_MARK not in json.dumps(r) and BODY_MARK in caplog.text  # logged in full, never on the page
    # the same lines read back from a run's log (a run found after a restart reads them so)
    c = runs_base.Cleaner(desk.alpha)
    out = c.text(f'  uploading 2 files\nupload of x.mp4 failed: HTTP 422 {{"a": "{BODY_MARK}",\n'
                 f'  "b": "{BODY_MARK}"}} (nothing billed)\n  ledger: failed record kept\n')
    assert out == ["  uploading 2 files", runs_base.UPLOAD_REFUSED, "nothing billed", "  ledger: failed record kept"]
    assert runs_base.Cleaner(desk.alpha).text(f"poll stopped: HTTP 500 {BODY_MARK}") == [runs_base.FETCH_REFUSED]
    # the voice tool's own sentence carries a status, never a body: it stays as it is
    voice = "failed: l01: ElevenLabs refused the request (HTTP 500); 0 of 2 line(s) made before it stay; log x"
    assert runs_base.Cleaner(desk.alpha).text(voice) == [voice]
    mgr.shutdown()


def test_a_providers_reply_after_start_never_reaches_the_run(desk, tmp_path):
    stub = touch(tmp_path / "body_runner_go.py", BODY_RUNNER.replace(
        "sys.exit('upload failed for clip.mp4",
        "print('  Billed 5 s out + 5 s ref = 10 s x $0.1323 = $1.32'); print('dry run OK - no job submitted')\n"
        "if 0: sys.exit('x"))
    mgr = runs.RunManager(desk.projects, [sys.executable, str(stub)], TOOLS)
    q = ready(mgr)
    mgr.start("alpha", q["id"], q["usd"], "test", None)
    run = wait_done(mgr)
    st = mgr.status("alpha")
    assert runs_base.UPLOAD_REFUSED in run["lines"] and BODY_MARK not in json.dumps(st)
    assert BODY_MARK not in json.dumps(takes.read_log(desk.alpha))
    assert BODY_MARK not in (desk.alpha / "production.json").read_text(encoding="utf-8")
    mgr.shutdown()


# --------------------------------------------------------------------------- send facts and the job gate
def edit_job(p: Path, jid: str, **fields) -> None:
    led = read_world(p)
    jb = next(j for s in led["scenes"] for j in s["jobs"] if j["id"] == jid)
    for k, v in fields.items():
        if v is None:
            jb.pop(k, None)
        else:
            jb[k] = v
    (p / "production.json").write_text(json.dumps(led, indent=2), encoding="utf-8")


def test_check_facts_say_what_the_paid_check_uploads_without_running_it(desk):
    f = desk.mgr.check_facts("alpha", "j_a")
    assert set(f) == {"job", "route", "grade", "uploads", "upload_count", "upload_bytes", "upload_size", "sends",
                      "mark", "gate", "notices", "lock_notices", "usd", "usd_source", "budget", "time", "check_time",
                      "target", "seconds", "res", "by_hand"}
    assert (f["usd"], f["usd_source"], f["time"], f["check_time"]) == (1.32, "job", "no run yet", "no run yet")
    assert (f["job"], f["route"], f["upload_count"], f["upload_bytes"]) == ("j_a", "fal-seedance", 1, 200)
    assert (f["grade"], f["lock_notices"]) == ("final", [])
    assert f["uploads"] == [{"kind": "video", "path": "jobs/j_a/clip.mp4", "bytes": 200, "size": "200 bytes",
                             "exists": True}]
    assert f["gate"]["ok"] and f["sends"]["prompt"]["v"] == "v1"
    found = [x.startswith("prompt v1, ") for x in f["notices"]]  # what the prompt check finds stands first
    assert found[0] and found == sorted(found, reverse=True)
    assert [x for x in f["notices"] if not x.startswith("prompt v1, ")] == [
        "this take names no shots, so its video has no place in the cut",
        "the scene One has no beats list, plan, stills, pre-vis or reference pictures yet: a video is generated without them too"]
    assert desk.calls("") == []  # nothing ran: not the runner, not its check
    refused(409, desk.mgr.check_facts, "alpha", "nope")
    refused(404, desk.mgr.check_facts, "nobody", "j_a")


def test_a_run_that_cannot_be_made_uploads_nothing_and_never_starts(desk):
    q = ready(desk.mgr)
    edit_job(desk.alpha, "j_a", prompt={"current": None, "versions": []})
    refused(409, desk.mgr.start, "alpha", q["id"], 1.32, "test", None)
    r = desk.mgr.prepare("alpha", "j_a")
    assert (r["ok"], r["stage"]) == (False, "gate") and "cannot run: take j_a has no prompt" in r["lines"][0]
    assert str(desk.tmp) not in r["lines"][0] and r["sends"]["job"] == "j_a"
    assert len(desk.calls("")) == 1  # the first check only: the second (which would upload) never ran
    assert not desk.mgr.check_facts("alpha", "j_a")["gate"]["ok"]
    assert desk.calls("--go") == []


def test_a_local_run_lists_its_notices_at_either_grade_and_its_package_is_written_again(lw):
    pkg = lw.alpha / "jobs/j1/package.json"
    for grade in ("draft", "final"):
        edit_job(lw.alpha, "j1", grade=grade)
        q = lw.mgr.local_prepare("alpha", "j1")
        assert q["sends"]["grade"] == grade and grade in q["gate_line"] and q["notices"] == q["sends"]["notices"]
    pkg.write_text("{}", encoding="utf-8")  # out of date: the desk writes it, then checks what it wrote
    refused(409, lw.mgr.local_start, "alpha", q["quote"], "j1")
    q = lw.mgr.local_prepare("alpha", "j1")
    assert q["sends"]["package_drift"] == [] and json.loads(pkg.read_text(encoding="utf-8"))["job"] == "j1"
    touch(lw.alpha / "jobs/j1/prompt.txt", "Words nobody saved.\n")
    assert any("was edited after it was saved" in x for x in lw.mgr.local_prepare("alpha", "j1")["notices"])
    assert lw.calls() == []


def job_with_words(world, jid, target, role, *add) -> None:
    """A job with a picture and its prompt, registered with fp from a file."""
    (picture,) = [e["id"] for e in tt.load(world)["library"] if e["path"] == "refs/first.png"]
    for args in (["job", "s01", "add", jid, "--duration", "5", "--target", target],
                 ["job", "s01", "ref", jid, "add", picture, "--role", role], [add[0], jid, "prompt", *add[1:]]):
        assert fp.main([args[0], str(world), *map(str, args[1:])]) in (0, None)


def why_not(mgr, world, jid):
    L = fp.Ledger(str(world)).load()
    return mgr.run_view(world.resolve(), L, next(j for j in L.data["scenes"][0]["jobs"] if j["id"] == jid))["why_not"]


def test_a_prompt_from_elsewhere_is_copied_into_its_job_and_runs(lw, tmp_path, monkeypatch):
    """`fp art add` and `fp adopt` of a file outside the world: a copy in the job's folder, for a local render and a
    paid take, with no folder made first. The file it came from stays, and is not needed any more."""
    monkeypatch.setenv("FAKE_RUNNER_MARKER", str(tmp_path / "paid.txt"))
    said = "A door opens on image_1.\n"
    words, job = touch(tmp_path / "elsewhere/words.txt", said), lambda jid: lw.alpha / "jobs" / jid
    there = touch(job("j_paid") / "prompt.txt", "Not registered.\n")  # never written over
    job_with_words(lw.alpha, "j_out", "h3", "first", "adopt", words)
    job_with_words(lw.alpha, "j_paid", "seedance", "character", "art", "add", words)
    named = {j["id"]: j["prompt"]["versions"][0] for j in tt.load(lw.alpha)["scenes"][0]["jobs"] if j["id"] in ("j_out", "j_paid")}
    assert {k: x["path"] for k, x in named.items()} == {"j_out": "jobs/j_out/prompt.txt", "j_paid": "jobs/j_paid/prompt_2.txt"}
    assert {x["sha1"] for x in named.values()} == {fp.file_sha1(words)} and there.read_text() == "Not registered.\n"
    assert words.read_text() == said
    words.unlink()
    assert takes.main(["log", str(lw.alpha), "cap", "--job", "j_paid", "--usd", "10"]) == 0
    assert why_not(lw.mgr, lw.alpha, "j_out") is None and why_not(lw.mgr, lw.alpha, "j_paid") is None
    assert lw.mgr.local_prepare("alpha", "j_out")["problems"] == [] and lw.mgr.prepare("alpha", "j_paid")["ok"] is True
    words = touch(words, "Another door.\n")
    monkeypatch.setattr(fp.Ledger, "save", lambda *a, **k: (_ for _ in ()).throw(fp.LedgerError("no")))
    assert fp.main(["art", str(lw.alpha), "j_out", "prompt", "add", str(words)]) != 0
    assert not (job("j_out") / "prompt_v2.txt").exists() and words.is_file()  # not saved: no copy stays


def test_a_world_from_an_archive_never_sends_or_shows_a_file_outside_it(lw, tmp_path, monkeypatch):
    marker = tmp_path / "paid.txt"
    monkeypatch.setenv("FAKE_RUNNER_MARKER", str(marker))
    private = touch(tmp_path / "elsewhere/private.txt", "Nobody else reads this.\n")
    mine = touch(tmp_path / "mine.txt", "A door opens on image_1.\n")
    job_with_words(lw.beta, "j_loc", "h3", "first", "art", "add", mine)
    job_with_words(lw.beta, "j_paid", "seedance", "character", "art", "add", mine)
    data = tt.load(lw.beta)
    for j in data["scenes"][0]["jobs"]:
        if j["id"] in ("j_loc", "j_paid"):
            j["prompt"]["versions"][0].update(path=fp.posix(private), sha1=fp.file_sha1(private))
    tt.save(lw.beta, data)
    assert fp.main(["archive", str(lw.beta)]) in (0, None)
    (z,) = (fp.backups.home(lw.beta) / "archives").glob("*.zip")
    world = lw.projects / "opened"
    assert fp.main(["open-archive", str(world), str(z)]) in (0, None)
    assert takes.main(["log", str(world), "cap", "--job", "j_paid", "--usd", "10"]) == 0
    says = lambda jid: f"The prompt of {jid} lies outside this world. Write a new version."
    assert [why_not(lw.mgr, world, x) for x in ("j_loc", "j_paid")] == [says("j_loc"), says("j_paid")]
    assert refused(409, lw.mgr.local_prepare, "opened", "j_loc").message == says("j_loc")
    assert says("j_paid") in lw.mgr.check_facts("opened", "j_paid")["gate"]["line"]
    r = lw.mgr.prepare("opened", "j_paid")
    assert r["ok"] is False and says("j_paid") in " ".join(r["lines"])
    L = fp.Ledger(str(world)).load()
    for jid in ("j_loc", "j_paid"):
        ok, line = fp.run_gate(world / "jobs" / jid)
        assert not ok and says(jid) in line
        _, jb, sc = fp.resolve_scope(L.data, jid)
        assert fp.prompt_text(L, jb) == (None, "v1") and fp.send_facts(L, sc, jb)["prompt"]["sha1_now"] is None
        assert "Nobody" not in str([review_run.prompt_text(L, jb, None), targets.compile(L, sc, jb)])
    # nor does a variant of the film take it in, or a job.json written by hand get it past
    assert fp.main(["film", str(world), "fork", "f01"]) in (0, None)
    assert not [f for f in (world / "jobs").rglob("*.txt") if "Nobody" in f.read_text()]
    new = touch(world / "jobs/j_paid/prompt_v2.txt", "A door opens on image_1.\n")  # as "Write a new version" does
    assert fp.main(["art", str(world), "j_paid", "prompt", "add", str(new)]) in (0, None)
    assert why_not(lw.mgr, world, "j_paid") is None and lw.mgr.prepare("opened", "j_paid")["ok"] is True
    marker.unlink()
    jf = world / "jobs/j_paid/job.json"
    spec = json.loads(jf.read_text(encoding="utf-8"))
    spec.pop("written_by")
    spec["inputs"]["prompt_file"] = str(private)
    jf.write_text(json.dumps(spec), encoding="utf-8")
    assert "outside the project" in refused(409, lw.mgr.prepare, "opened", "j_paid").message
    assert not fp.run_gate(jf.parent)[0] and not marker.exists() and lw.calls() == []


def test_a_press_sends_only_what_the_page_showed(desk):
    mark = desk.mgr.check_facts("alpha", "j_a")["mark"]
    assert set(mark) == {"the prompt", "the run's settings", "video 1, jobs/j_a/clip.mp4"}
    p = desk.alpha
    touch(p / "jobs/j_a/prompt_b.txt", "Another scene.\n")
    touch(p / "refs/x.png", b"x")
    job_json(p / "jobs/j_a", prompt_file="prompt_b.txt", reference_images=["../../refs/x.png"], aspect_ratio="9:16")
    r = desk.mgr.prepare("alpha", "j_a", mark)  # the price is the same: $1.32
    assert r == {"ok": False, "stage": "changed", "lines": [
        "the prompt changed", "the run's settings changed", "image 1, refs/x.png was added"]}
    assert desk.calls("") == []  # the check, which uploads, never ran
    refused(410, desk.mgr.start, "alpha", "x", 1.32, "test", None)
    mark = desk.mgr.check_facts("alpha", "j_a")["mark"]  # the page reads it again and shows it: the next press goes
    q = desk.mgr.prepare("alpha", "j_a", mark)["quote"]
    touch(p / "refs/x.png", b"y")
    e = refused(409, desk.mgr.start, "alpha", q["id"], 1.32, "test", None)
    assert e.lines == ["image 1, refs/x.png changed"] and desk.calls("--go") == []
    job_json(p / "jobs/j_a", prompt_file="prompt_b.txt", aspect_ratio="9:16")
    assert desk.mgr.prepare("alpha", "j_a", mark)["lines"] == ["image 1, refs/x.png is no longer sent"]
    refused(400, desk.mgr.prepare, "alpha", "j_a", "x")


def test_a_local_or_voice_press_names_what_is_not_as_shown(lw, vw):
    q = lw.mgr.local_prepare("alpha", "j1")
    again = lw.mgr.local_prepare("alpha", "j1", mark=q["mark"])
    assert q["changed"] == again["changed"] == [] and again["mark"] == q["mark"]
    touch(lw.alpha / "jobs/j1/prompt.txt", "Other words.\n")
    assert lw.mgr.local_prepare("alpha", "j1", mark=q["mark"])["changed"] == ["the prompt changed"]
    q = lw.mgr.local_prepare("alpha", "j1")
    whole = lw.mgr._job_gate
    lw.mgr._job_gate = lambda *a: {**whole(*a), "notices": ["the look plate changed since the last take"]}
    now = lw.mgr.local_prepare("alpha", "j1", mark=q["mark"])  # a notice the panel did not show is shown before it starts
    assert now["changed"] == ["the list of what is missing changed"] and now["notices"] == ["the look plate changed since the last take"]
    assert lw.mgr.local_prepare("alpha", "j1", mark=now["mark"])["changed"] == []
    v = vw.mgr.voice_prepare("proj", "s01")
    assert v["changed"] == [] and vw.mgr.voice_prepare("proj", "s01", None, v["mark"])["changed"] == []
    led = read_world(vw.p)
    line = next(ln for ln in led["scenes"][0]["lines"] if ln["id"] == v["lines"][0]["id"])
    assert v["lines"][0]["text"] == line["text"]
    line["text"] = line["text"][::-1]  # as many characters
    (vw.p / "production.json").write_text(json.dumps(led), encoding="utf-8")
    now = vw.mgr.voice_prepare("proj", "s01", None, v["mark"])
    assert now["chars"] == v["chars"] and now["changed"] == [f"line {line['id']} ({line['who']}) changed"]


def test_a_generated_job_file_is_written_again_and_a_hand_written_one_never(desk):
    p, jf = desk.alpha, desk.alpha / "jobs/j_a/job.json"
    hand = jf.read_bytes()
    edit_job(p, "j_a", clip={"path": "jobs/j_old/clip.mp4", "blockout": "v1"})
    f = desk.mgr.check_facts("alpha", "j_a")
    assert any("were written by hand and leave out the guide clip" in x for x in f["notices"]) and f["gate"]["ok"]
    ready(desk.mgr)
    assert jf.read_bytes() == hand
    jf.unlink()  # with none by hand, the desk writes the job's own: a problem in it stops the run before any upload
    f = desk.mgr.check_facts("alpha", "j_a")
    assert (f["write"], f["gate"]["ok"]) == (False, False) and "at least one reference picture" in f["gate"]["line"]
    before = len(desk.calls(""))
    r = desk.mgr.prepare("alpha", "j_a")
    assert (r["ok"], r["stage"]) == (False, "gate") and len(desk.calls("")) == before and not jf.exists()
    touch(p / "refs/hall.png", tt.png(8, 8))
    assert fp.main(["ref", str(p), "add", str(p / "refs/hall.png")]) in (0, None)
    edit_job(p, "j_a", refs=[{"ref": "r001", "role": "location"}])
    assert desk.mgr.check_facts("alpha", "j_a") == {"job": "j_a", "write": True, "gate": {"ok": True, "line": ""}}
    assert ready(desk.mgr)["files"] == 2 and "written_by" in jf.read_text(encoding="utf-8")
    edit_job(p, "j_a", duration_s=6)
    assert ready(desk.mgr)["seconds"] == 6


def test_a_takes_review_never_asks_its_jobs_run_gate(rw):
    edit_job(rw.p, "j_a", grade="final")  # a final that could not run: the review still goes
    r = rw.mgr.review_prepare("proj", "take:j_a/1")
    assert "gate_line" not in r and "sends" not in r  # a review sends what its own list names, not the job's files
    rw.mgr.review_start("proj", r["quote"])
    assert tool_done(rw.mgr, "proj", "review")["state"] == "done" and rw.sent()


def test_a_voice_prepare_names_no_job(vw):
    assert vw.mgr.voice_prepare("proj", "s01")["sends"] is None


def test_the_writes_line_is_whole_sentences_on_every_prepare(vw, lw, rw):
    v = vw.mgr.voice_prepare("proj", "s01")
    assert v["writes"].endswith("and registers each in the project as a sound") and "fp " not in v["writes"]
    assert "--" not in v["writes"] and str(vw.p) not in v["writes"] + v["writes_detail"]
    assert v["writes_detail"].endswith("[--at SEC]") and "registers each with fp audio" in v["writes_detail"]
    loc = lw.mgr.local_prepare("alpha", "j1")
    assert loc["writes"] == loc["writes_detail"] and loc["writes"].endswith("which waits on Shoot, and the run's log beside it")
    r = rw.mgr.review_prepare("proj", "take:j_a/1")
    assert r["writes"].endswith("and registers it in the project as a report") and "fp" not in r["writes"].split()
    assert "registers it with" in r["writes_detail"] and not r["writes_detail"].endswith("with")
    odd = runs_base.writes_fields(vw.p, "writes: a.md. Then b\n  fp x --y\n", "report")
    assert odd == {"writes": "a.md", "writes_detail": "a.md. Then b fp x --y"}
    long = "writes: " + "; ".join(f"part {i} of a long sentence with words" for i in range(40)) + "\n  blocked: x\n"
    cut = runs_base.writes_line(vw.p, long)
    assert len(cut) <= runs_base.MAX_LINE and cut.endswith("words") and cut.startswith("part 0 ")


def test_sizes_shown_to_the_director_never_round_to_zero(rw):
    assert [runs_base.size_text(x) for x in (0, 1, 200, 999, 1000, 1499, 200_000, 999_499, 999_500, 2_400_000)] == [
        "0 bytes", "1 byte", "200 bytes", "999 bytes", "1 KB", "1 KB", "200 KB", "999 KB", "1.0 MB", "2.4 MB"]
    take = rw.p / "jobs/j_a/take_1.mp4"
    for n, shown in ((200, "200 bytes"), (2_400_000, "2.4 MB")):
        take.write_bytes(b"\0" * n)
        r = rw.mgr.review_prepare("proj", "take:j_a/1")
        assert (r["files"][0]["bytes"], r["files"][0]["size"]) == (n, shown)
        assert (r["total_bytes"], r["total_size"]) == (n + 400, runs_base.size_text(n + 400))  # and a sheet and a plate


def test_a_small_file_outside_the_project_does_not_read_as_empty(rw):
    out = touch(rw.projects.parent / "elsewhere/hall.png", b"x" * 200)
    f = rw.p / "production.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["bible"]["locations"]["Hall"]["plate"] = str(out)
    f.write_text(json.dumps(d), encoding="utf-8")
    r = rw.mgr.review_prepare("proj", "take:j_a/1")
    assert [x["size"] for x in r["files"]] == ["200 bytes", "200 bytes", "under 0.1 MB"]


def test_paid_sizes_never_round_to_zero(desk):
    f = desk.mgr.check_facts("alpha", "j_a")
    assert (f["upload_bytes"], f["upload_size"], f["uploads"][0]["size"]) == (200, "200 bytes", "200 bytes")
    q = ready(desk.mgr)
    assert (q["bytes"], q["size"], q["uploads"][0]["size"]) == (200, "200 bytes", "200 bytes")


# --------------------------------------------------------------------------- a job with no guide video
def add_no_guide_job(p: Path, jid: str, grade: str) -> None:
    """A Seedance job with no clip and no guide ref: job.json sends no video; its prompt v1 is approved."""
    touch(p / f"jobs/{jid}/prompt.txt", "A door opens.\n")
    job_json(p / "jobs" / jid, reference_videos=[])
    led = read_world(p)
    led["scenes"][0]["jobs"].append(
        {"id": jid, "shots": [], "route": "fal-seedance", "duration_s": 5, "grade": grade,
         "prompt": {"current": "v1", "versions": [
             {"v": "v1", "path": f"jobs/{jid}/prompt.txt", "sha1": fp.file_sha1(p / f"jobs/{jid}/prompt.txt"),
              "verdict": "approved", "date": "2026-11-01T00:00:00Z", "note": ""}]},
         "inputs": {"video": None, "images": 0, "audio": 0}, "takes": []})
    (p / "production.json").write_text(json.dumps(led, indent=2), encoding="utf-8")
    assert takes.main(["log", str(p), "cap", "--job", jid, "--usd", "10"]) == 0


def on_track(p: Path, track: str) -> None:
    led = read_world(p)
    led["scenes"][0]["track"] = track
    (p / "production.json").write_text(json.dumps(led, indent=2), encoding="utf-8")


def test_a_draft_with_no_guide_video_quotes_and_runs_through_the_stand_in(desk):
    add_no_guide_job(desk.alpha, "j_d", "draft")
    f = desk.mgr.check_facts("alpha", "j_d")
    assert (f["grade"], f["upload_count"], f["uploads"], f["gate"]["ok"]) == ("draft", 0, [], True)
    assert "is a draft" in f["gate"]["line"]
    q = ready(desk.mgr, job="j_d")
    assert (q["files"], q["uploads"], q["seconds"]) == (0, [], 5) and "is a draft" in q["gate_line"]
    assert any("dry run OK" in ln for ln in q["dry_lines"])
    desk.mgr.start("alpha", q["id"], 1.32, "test", None)
    run = wait_done(desk.mgr)
    assert (run["state"], run["take"]) == ("done", 1)
    (t,) = job_takes(desk.alpha, "j_d")
    assert t["path"] == "jobs/j_d/take_1.mp4"
    assert log_entries(desk.alpha)[-1]["guide"] == 0  # no guide seconds were sent


def test_a_final_with_no_guide_video_is_quoted_and_its_track_says_whether_one_is_missed(desk):
    add_no_guide_job(desk.alpha, "j_f", "final")
    missed = "guide clip"
    for track, said in (("full", True), ("direct", False)):
        on_track(desk.alpha, track)
        f = desk.mgr.check_facts("alpha", "j_f")
        assert (f["grade"], f["upload_count"], f["gate"]["ok"], missed in " ".join(f["notices"])) == ("final", 0, True, said)
        q = ready(desk.mgr, job="j_f")
        assert q["uploads"] == [] and "is a final" in q["gate_line"] and (missed in q["gate_line"]) is said


def test_check_facts_and_the_quote_name_a_locked_lock_missing_from_the_prompt(desk):
    assert fp.main(["lock", str(desk.alpha), "add", "--kind", "lens", "--text", "a 35mm lens at eye height"]) in (0, None)
    assert fp.main(["lock", str(desk.alpha), "state", "K001", "locked"]) in (0, None)
    f = desk.mgr.check_facts("alpha", "j_a")
    assert len(f["lock_notices"]) == 1 and "Lock K001 (lens) is locked" in f["lock_notices"][0]
    assert f["gate"]["ok"]  # a notice, never a gate
    assert ready(desk.mgr)["lock_notices"] == f["lock_notices"]


def test_how_a_job_runs_is_read_with_the_prepares_own_checks(desk):
    p = desk.alpha
    add_no_guide_job(p, "j_d", "draft")                                    # a draft with no guide video
    add_no_guide_job(p, "j_g", "draft")                                    # a draft with a guide video
    touch(p / "jobs/j_g/clip.mp4", bytes(range(200)))
    job_json(p / "jobs/j_g")
    led = read_world(p)
    led["scenes"][0]["jobs"] += [{"id": "j_h3", "shots": [], "target": "h3", "route": "h3-local", "duration_s": 5,
                                  "grade": "draft", "prompt": {"current": None, "versions": []}, "takes": []},
                                 {"id": "j_h3b", "shots": [], "target": "h3", "route": "h3-local", "duration_s": 5,
                                  "grade": "draft", "prompt": {"current": None, "versions": []}, "takes": []}]
    (p / "production.json").write_text(json.dumps(led, indent=2), encoding="utf-8")
    touch(p / "jobs/j_h3/package.json", "{}")
    L = fp.Ledger(str(p)).load()
    jobs = {jb["id"]: jb for jb in L.data["scenes"][0]["jobs"]}

    def view(jid):
        return desk.mgr.run_view(p.resolve(), L, jobs[jid])

    assert view("j_a") == {"kind": "paid", "route": "fal-seedance", "why_not": None}          # a ladder final
    assert view("j_d") == {"kind": "paid", "route": "fal-seedance", "why_not": None}
    assert view("j_g") == {"kind": "paid", "route": "fal-seedance", "why_not": None}
    assert view("j_h3") == {"kind": "local", "route": "h3-local", "why_not": None}
    assert view("j_h3b") == {"kind": "local", "route": None, "why_not": "take j_h3b has no prompt yet: write it first"}
    assert view("j_old") == {"kind": "paid", "route": "fal-seedance", "why_not": None}        # a final with no guide clip
    job_json(p / "jobs/j_g", route="fal-kling")                            # the prepare's sentence, word for word
    e = refused(409, desk.mgr.prepare, "alpha", "j_g")
    assert view("j_g") == {"kind": "paid", "route": None, "why_not": e.message}
    e = refused(409, desk.mgr.local_prepare, "alpha", "j_h3b")
    assert view("j_h3b")["why_not"] == e.message
    assert desk.calls("") == []                                            # nothing ran


# --------------------------------------------------------------------------- how long runs took, and the film's budget
def times(p: Path) -> list[dict]:
    f = p / "takes" / "runs" / run_times.FILE
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []


def test_a_take_that_arrived_says_how_long_the_next_like_it_may_take(desk):
    q = ready(desk.mgr)
    assert q["time"] == "no run yet"
    assert [r["kind"] for r in times(desk.alpha)] == ["check"]  # the check that uploads is timed too
    desk.mgr.start("alpha", q["id"], 1.32, "test", None)
    wait_done(desk.mgr)
    row = times(desk.alpha)[-1]
    assert (row["kind"], row["runner"], row["item"], row["size"]) == (
        "paid", "test", "j_a", "5 s at 480p, 5 s of guide clip, fal-seedance")
    assert 0 <= row["seconds"] < 30
    f = desk.mgr.check_facts("alpha", "j_a")
    assert f["time"].startswith("the last run like this took ") and f["check_time"].startswith("the last run like this took ")
    build(desk.projects, "beta")  # one PC runs every world: its first take reads the same line
    assert desk.mgr.check_facts("beta", "j_a")["time"] == f["time"]
    job_json(desk.alpha / "jobs/j_a", resolution="720p")
    assert desk.mgr.check_facts("alpha", "j_a")["time"].startswith("none of this size yet; the one before (5 s at 480p")


def test_a_run_without_its_result_or_its_end_leaves_no_time(desk, monkeypatch):
    marker(desk.alpha)  # a runner that died while no desk looked: when it ended is not known
    touch(desk.alpha / "jobs/j_a/take_1.json", json.dumps({"prediction_id": "req-zzzzzz"}))
    touch(desk.alpha / "jobs/j_a/take_1.mp4", b"video")
    assert desk.mgr.status("alpha")["run"]["state"] == "done" and times(desk.alpha) == []
    monkeypatch.setenv("FAKE_RUNNER_MODE", "fail")
    q = ready(desk.mgr)
    desk.mgr.start("alpha", q["id"], 1.32, "test", "again")
    assert wait_done(desk.mgr)["state"] == "failed"
    assert [r["kind"] for r in times(desk.alpha)] == ["check"]


def test_a_local_render_says_what_the_last_one_took(lw):
    q = lw.mgr.local_prepare("alpha", "j1")
    assert q["time"] == "no run yet"
    lw.mgr.local_start("alpha", q["quote"], "j1")
    assert tool_done(lw.mgr, "alpha", "local")["state"] == "done"
    (row,) = times(lw.alpha)
    assert (row["kind"], row["item"]) == ("local", "j1") and "i2v" in row["size"] and "steps" in row["size"]
    assert lw.mgr.local_prepare("alpha", "j1")["time"].startswith("the last run like this took ")
    assert lw.mgr.local_prepare("alpha", "c1")["time"].startswith("none of this size yet; the one before (")


def test_a_review_says_what_the_last_one_took(rw):
    q = rw.mgr.review_prepare("proj", "take:j_a/1")
    assert q["time"] == "no run yet"
    rw.mgr.review_start("proj", q["quote"])
    assert tool_done(rw.mgr, "proj", "review")["state"] == "done"
    assert times(rw.p)[-1]["size"] == q["total_size"]
    assert rw.mgr.review_prepare("proj", "take:j_a/1")["time"].startswith("the last run like this took ")


def test_a_voice_run_says_what_the_last_one_took(vw):
    q = vw.mgr.voice_prepare("proj", "s01")
    assert q["time"] == "no run yet"
    vw.mgr.voice_start("proj", q["quote"], 52)
    assert tool_done(vw.mgr, "proj", "voice")["state"] == "done"
    assert times(vw.p)[-1]["size"] == "52 characters"


def test_a_quote_carries_the_films_budget_and_going_over_it_refuses_nothing(desk):
    b = ready(desk.mgr)["budget"]
    assert (b["film"], b["usd"], b["spent"], b["after"], b["over"]) == ("f01", None, 0, 1.32, None)
    assert fp.main(["film", str(desk.alpha), "set", "f01", "--budget", "1"]) in (0, None)
    assert desk.mgr.check_facts("alpha", "j_a")["budget"]["over"] == 0.32
    q = ready(desk.mgr)
    assert q["budget"] == {"film": "f01", "title": "Alpha", "usd": 1, "spent": 0, "after": 1.32, "over": 0.32, "unpriced": 0}
    assert desk.mgr.start("alpha", q["id"], 1.32, "test", None)["ok"]  # the job's cap is what refuses a take
    wait_done(desk.mgr)


@pytest.mark.parametrize("usd", [0, -1.32, 0.001, 2e6])
def test_a_price_in_the_job_file_that_cannot_be_one_reads_as_no_price(desk, monkeypatch, usd):
    monkeypatch.setenv("FAKE_RUNNER_MODE", "nobill")  # the runner gives no figure: the job file's is asked
    p = desk.alpha / "jobs/j_a/job.json"
    p.write_text(json.dumps({**json.loads(p.read_text(encoding="utf-8")), "price": {"usd": usd}}), encoding="utf-8")
    f = desk.mgr.check_facts("alpha", "j_a")
    assert (f["usd"], f["usd_source"], f["budget"]["after"]) == (None, None, 0)
    r = desk.mgr.prepare("alpha", "j_a")
    assert (r["ok"], r["stage"]) == (False, "price")


@pytest.mark.parametrize("line", ("no job j9", "no take j9", "job j1 has no take 4", "take j1 has no version 4", "bad take number 'x'", "bad version number 'x'"))
def test_an_unknown_item_is_known_by_the_old_words_and_the_new(line):
    assert runs_tools.UNKNOWN_ITEM.match(line) and not runs_tools.UNKNOWN_ITEM.match("take j1 has no prompt yet")


def test_a_render_ends_the_same_by_the_old_words_and_the_new():
    for video, line in (("take: x", "ledger: take j1/1 registered (pending) $0.00"), ("version: x", "ledger: version j1/1 registered (pending) $0.00")):
        assert runs_base.tool_end_local([video, line, "log: y"]) == ("done", line) and runs_base.tool_end_local([video, "log: y"]) == ("unregistered", video)
