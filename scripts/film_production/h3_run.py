"""Run one compiled H3 job on the local ComfyUI (contract 4, Part 3). The director starts it; Claude never does.

    python scripts/film_production/h3_run.py <job folder>                  # dry run: checks, the exact command, ComfyUI's state
    python scripts/film_production/h3_run.py <job folder> --go             # renders
    --stop-file FILE: end the render, and its own job in ComfyUI, when FILE appears; nothing is registered then (exit 6)
    add --comfy URL (env COMFY_URL, default core/settings.py's), --h3-render PATH (env FILM_H3_RENDER: a stand-in for the renderer)

Reads <job folder>/package.json (written by `fp package <p> <jid> --write`), re-checks every file's sha1 and
re-compiles the job from the ledger. h3_render.py renders it into take_N.mp4: `video` for a single job (continuity none), `chain`
on the generated plan beside the package for one long take (continuity chain).

--go refuses inside a desk panel turn (FILM_DESK_PANEL set at all), when the package has problems, a file or the
ledger changed since the package was written, fp.run_gate says the run cannot be what it is, ComfyUI lacks a model file or cannot be
reached, or its queue is not empty. A run writes its own log h3_run_<stamp>_<pid>.log in the job folder and registers the take as pending
(fp.record_take, usd 0, route h3-local). A dry run writes nothing.

Exit codes: 0 done (dry run printed, or take rendered and registered); 1 bad input (no folder, no package, not an h3
package); 2 ledger missing or corrupt; 3 refused (nothing was started); 4 the render failed or handed over no take;
5 the take was rendered but the ledger did not register it (the line says how to register it by hand).
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from film_production import fp, h3_render, targets  # noqa: E402
from film_production.core import base, comfy as comfy_, cut, files, requests_store, settings  # noqa: E402

ROUTE = "h3-local"
PANEL_REFUSAL = "refused: a local render cannot be started from a conversation on the desk. The director starts it."
EXIT_OK, EXIT_INPUT, EXIT_LEDGER, EXIT_REFUSED, EXIT_FAILED, EXIT_UNREGISTERED, EXIT_STOPPED = 0, 1, 2, 3, 4, 5, 6
STOP_LOOK_S = 0.5  # how often the stop file is looked for
STOP_WAIT_S = 60  # how long a stopped job may take to leave ComfyUI: it ends at its next step
SETTLE_S = 3  # how long a job may take to show in the queue when its renderer ended right as it sent it


def comfy_state(url: str) -> dict:
    """GET /queue only: reachable, running, pending. Never POSTs."""
    try:
        with urllib.request.urlopen(comfy_.direct(url) + "/queue", timeout=5) as r:
            q = json.loads(r.read().decode("utf-8"))
        return {"reachable": True, "running": len(q.get("queue_running") or []),
                "pending": len(q.get("queue_pending") or [])}
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError, AttributeError):  # or not HTTP at all
        return {"reachable": False, "running": 0, "pending": 0}


def state_line(url: str, st: dict) -> str:
    if not st["reachable"]:
        return f"comfyui: {url} is not reachable"
    busy = "a job is running" if st["running"] else "nothing running"
    return f"comfyui: {url} reachable; queue {st['running']} running, {st['pending']} pending ({busy})"


def changed_files(L, pkg: dict) -> list[str]:
    """Files whose sha1 differs from the package's (or that are gone): the prompt, the refs, a chain's panels, the video it continues from."""
    items = [("prompt", pkg["prompt"])] if pkg.get("prompt") else []
    items += [(r.get("id"), r) for r in pkg.get("refs") or []]
    cont = pkg.get("continuity") or {}
    if cont.get("mode") == "chain":
        items += [(f"segment {k} panel {s.get('panel')}", s) for k, s in enumerate(cont.get("segments") or [], 1)]
    if carries := cont.get("carries"):
        items.append((f"the video of {carries.get('take')}, which it continues from,", carries))
    out = []
    for name, it in items:
        if not it.get("path"):
            continue
        if name == "prompt" and not fp.in_world(L, it["path"]):
            out.append("the prompt it names lies outside this world")
            continue
        f = fp.abs_path(L, it["path"])
        now = fp.facts(f)[0] if f.is_file() else None
        if now != it.get("sha1"):
            out.append(f"{name} {it['path']}" + (" is missing" if now is None else " changed"))
    return out


def next_take_path(job_dir: Path, job: dict | None) -> Path:
    return job_dir / f"take_{max([cut.last_n(job) if job else 0, *requests_store.numbers(job_dir)]) + 1}.mp4"


def runner_path(p: str) -> Path:
    q = Path(p)
    return q if q.is_absolute() else fp.ROOT / q


def end_job(url: str, pid: str | None) -> bool:
    """This render's job taken out of ComfyUI, once its renderer has ended; any other is left alone. pid: the last job the renderer said it
    sent, None when it sent none. False: it may still be there."""
    if pid is None:
        return True
    try:
        c = comfy_.Comfy(url)
    except base.UserError:
        return False
    told, began, last_seen = None, time.monotonic(), None
    while time.monotonic() - began < STOP_WAIT_S:
        try:
            if any(row[1] == pid for row in c.waiting()):
                if told != "running":  # asked once while it waits and once while it runs
                    told = c.take_out(pid) or told
                last_seen = time.monotonic()
            elif time.monotonic() - (last_seen or began) >= (0 if told else SETTLE_S):
                return True
        except comfy_.Unreachable:  # busy, or closed: then nothing of it is left
            if not comfy_state(url)["reachable"] and time.monotonic() - began > STOP_WAIT_S / 2:
                return False
        time.sleep(STOP_LOOK_S)
    return False


def stream(cmd: list[str], env: dict, log: files.RunLog | None, stop: Path | None = None) -> tuple[int | None, list[str]]:
    """Run cmd from the workspace root, echoing and (with a log) keeping every line. (None, []) if it cannot start. When the
    file `stop` appears first, cmd is ended and (EXIT_STOPPED, its lines so far) is the answer."""
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd=str(fp.ROOT),
                                text=True, encoding="utf-8", errors="replace")
    except OSError:
        return None, []
    lines = []

    def read():
        for line in proc.stdout:
            print(line, end="")
            lines.append(line.rstrip("\n"))
            if log:
                log.add(line)

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    while reader.is_alive():  # once it has said its last, what it made is a take
        if stop and stop.exists():
            proc.terminate()
            code = proc.wait()
            reader.join(5)  # its last lines name the job to take out
            return (0 if code == 0 else EXIT_STOPPED), lines
        reader.join(STOP_LOOK_S)
    return proc.wait(), lines


def run(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="h3_run.py", description="Run one compiled H3 take on the local ComfyUI.",
                                 allow_abbrev=False)  # --g must never mean --go
    ap.add_argument("job_dir", help="the take's folder (projects/<p>/jobs/<jid>) holding package.json")
    ap.add_argument("--go", action="store_true", help="render (the director's go); without it, a dry run")
    ap.add_argument("--stop-file", type=Path, help="end the render, and its job in ComfyUI, when this file appears")
    ap.add_argument("--part", type=int, metavar="K", help="a chained take: make part K again and keep the others, from an earlier version")
    ap.add_argument("--from", dest="from_version", type=int, metavar="N", help="with --part: that version (default: the newest that can be)")
    ap.add_argument("--h3-render", default=os.environ.get("FILM_H3_RENDER") or str(fp.ROOT / targets.H3_RENDER))
    ap.add_argument("--comfy", default=settings.comfy_url())
    a = ap.parse_args(argv)
    if "FILM_DESK_PANEL" in os.environ and a.go:  # set at all, even to nothing; before the job
        print(PANEL_REFUSAL)
        return EXIT_REFUSED

    job_dir = Path(a.job_dir).resolve()
    if not job_dir.is_dir():
        raise fp.UserError(f"not a folder: {fp.posix(job_dir)}")
    pfile = job_dir / targets.PACKAGE
    if not pfile.is_file():
        raise fp.UserError(f"no {targets.PACKAGE} in {fp.posix(job_dir)}: run fp package <p> {job_dir.name} --write")
    try:
        pkg = json.loads(pfile.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        raise fp.UserError(f"{targets.PACKAGE} in {fp.posix(job_dir)} does not read as JSON: write it again with "
                           f"fp package <p> {job_dir.name} --write")
    if not isinstance(pkg, dict) or pkg.get("schema") != targets.PACKAGE_SCHEMA:
        raise fp.UserError(f"{fp.posix(pfile)} is not a {targets.PACKAGE_SCHEMA} package")
    if pkg.get("target") != "h3":
        runner = targets.TARGETS.get(pkg.get("target"), {}).get("runner", "none")
        raise fp.UserError(f"the package's target is {pkg.get('target')}, not h3; its runner is {runner}")
    chain = (pkg.get("continuity") or {}).get("mode") == "chain"
    if a.part is None and a.from_version is not None:
        raise fp.UserError("--from goes with --part: the version whose other parts are kept")
    if a.part is not None and not chain:
        raise fp.UserError(f"take {job_dir.name} is not made in parts, so there is no part {a.part} to make again")

    L, job, sc = fp.job_ledger(job_dir)
    blockers: list[str] = [f"package problem: {p}" for p in pkg.get("problems") or []]
    if L is None:
        blockers.append(f"no {fp.LEDGER} above {fp.posix(job_dir)}")
    elif job is None:
        blockers.append(f"{L.data.get('project')} has no take {job_dir.name}")
    else:
        changed = changed_files(L, pkg)
        blockers += [f"changed since the package was written: {c}" for c in changed]
        fresh, fresh_problems = targets.compile(L, sc, job)
        drift = fp.package_drift(L, sc, job, compiled=fresh)  # the one stale-package check (fp affected, the desk)
        if drift is None:
            blockers.append(f"the package is not at jobs/{job['id']}/{targets.PACKAGE} of {L.data.get('project')}: "
                            f"fp package {L.cli} {job['id']} --write")
        elif drift and not changed:
            blockers.append(f"the ledger changed since the package was written ({', '.join(drift[:8])}"
                            + (f" and {len(drift) - 8} more" if len(drift) > 8 else "")
                            + f"): fp package {L.cli} {job['id']} --write")
        blockers += [f"problem now: {p}" for p in fresh_problems if p not in (pkg.get("problems") or [])]
    gate_ok, gate_line = fp.run_gate(job_dir)
    if not gate_ok:
        blockers.append(gate_line)

    h3 = pkg.get("h3") or {}
    take = next_take_path(job_dir, job)
    render = [sys.executable, "-X", "utf8", str(runner_path(a.h3_render))]
    if chain:
        spec = job_dir / targets.LT_SPEC
        cmd = [*render, "chain", str(spec), "--out", str(take), "--parts", str(h3_render.parts_folder(take))]
        try:
            on_disk = json.loads(spec.read_text(encoding="utf-8")) if spec.is_file() else None
        except (OSError, UnicodeDecodeError, ValueError):
            on_disk = None
        if on_disk != (pkg.get("continuity") or {}).get("spec"):
            blockers.append(f"the long take's plan {targets.LT_SPEC} is missing or differs from the package: "
                            f"fp package <p> {job_dir.name} --write")
        if not shutil.which("ffmpeg"):
            blockers.append("a long take is joined with ffmpeg, which is not on this computer")
        cont = pkg["continuity"]
        print(f"take {pkg.get('job')} ({pkg.get('project')} {pkg.get('scene')}), target h3, grade {pkg.get('grade')}, "
              f"chain of {len(cont.get('segments') or [])} segments x {h3.get('frames')} frames at "
              f"{h3.get('width')}x{h3.get('height')}, {h3.get('steps')} steps -> {cont.get('delivered_frames')} frames, "
              f"{cont.get('length_s')} s; joins at {', '.join(str(j) for j in cont.get('joins_s') or [])} s")
        if a.part is not None and job is not None:
            try:
                had = fp.part_again(L, sc, job, a.part, a.from_version)
                cmd += ["--again", str(a.part), "--kept", str(h3_render.parts_folder(fp.abs_path(L, had["path"])))]
                print(f"makes part {a.part} again and nothing else: the other parts are version {had['n']}'s")
            except fp.UserError as e:
                blockers.append(f"part {a.part} cannot be made again: {e}")
    else:
        cmd = [*render, "video", *h3.get("args", []), "--out", str(take)]
        print(f"take {pkg.get('job')} ({pkg.get('project')} {pkg.get('scene')}), target h3, grade {pkg.get('grade')}, "
              f"mode {h3.get('mode')}, {h3.get('width')}x{h3.get('height')}, {h3.get('frames')} frames, "
              f"{h3.get('steps')} steps{' (final)' if h3.get('final') else ''}")
        if carries := (pkg.get("continuity") or {}).get("carries"):
            print(f"goes on from {targets.carried_said(carries['take'], carries['sound'])}: {carries.get('sampled')} frames made, {carries.get('delivered')} delivered")
            if not shutil.which("ffmpeg"):
                blockers.append("what a take opens on is cut off with ffmpeg, which is not on this computer")
    st = comfy_state(a.comfy)
    if st["reachable"]:
        blockers += h3_render.missing(a.comfy, chain or h3.get("mode") == "ref2v", chain or bool(h3.get("final")),
                                      [f"{x['lora']}:{x['strength']}" for x in h3.get("loras") or []])
    print(gate_line)
    print(state_line(a.comfy, st))
    print("command:")
    print("  " + subprocess.list2cmdline(cmd))
    print(f"writes: {fp.posix(take)}, which waits on Shoot, and the run's log beside it")
    for b in blockers:
        print(f"  blocked: {b}")
    if not a.go:
        print("dry run: nothing started, nothing written" + (" (--go would be refused)" if blockers else ""))
        return EXIT_OK

    if blockers:
        print(f"refused: {blockers[0]}" + (f" (and {len(blockers) - 1} more above)" if len(blockers) > 1 else ""))
        return EXIT_REFUSED
    if not st["reachable"]:
        print(f"refused: ComfyUI is not reachable at {a.comfy}. Start ComfyUI.")
        return EXIT_REFUSED
    if st["running"] or st["pending"]:
        print(f"refused: ComfyUI's queue is not empty ({st['running']} running, {st['pending']} pending); "
              f"nothing was queued.")
        return EXIT_REFUSED

    if not chain:
        at = cmd.index("video") + 1
        cmd = [*cmd[:at], *targets.args_in_words(L, job, cmd[at:])]
    log = files.RunLog(job_dir, f"h3_run_{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}_{os.getpid()}")
    run_id = f"{ROUTE}-{log.path.stem[len('h3_run_'):]}"
    log.add(f"{fp.now()} {run_id} start: {subprocess.list2cmdline(cmd)}")
    log.add(gate_line)
    log.add(state_line(a.comfy, st))
    env = dict(os.environ, COMFY_URL=a.comfy)  # the renderer reads it
    code, lines = stream(cmd, env, log, a.stop_file)
    if a.stop_file and a.stop_file.exists() and code != 0:  # a render that had ended by itself is a take all the same
        gone = end_job(a.comfy, next((x[len(h3_render.JOB):].strip() for x in reversed(lines) if x.startswith(h3_render.JOB)), None))
        a.stop_file.unlink(missing_ok=True)
        why = "the render was stopped; no video was made" + (
            "" if gone else ". ComfyUI may still be working on it: look at its queue")
        log.add(f"{fp.now()} stopped: {why}")
        print(f"stopped: {why}")
        return EXIT_STOPPED
    if a.stop_file:
        a.stop_file.unlink(missing_ok=True)
    if code is None:
        log.add(f"{fp.now()} failed: {fp.posix(cmd[3])} could not be started")
        print(f"failed: the renderer could not be started; log {fp.posix(log.path)}")
        return EXIT_FAILED
    if code != 0 or not take.is_file():
        said = next((x.partition(": ")[2] for x in reversed(lines) if x.startswith(("no version: ", "no take: "))), None)
        why = said or (f"the renderer ended with {code}" if code != 0 else "the renderer wrote no video")
        log.add(f"{fp.now()} failed: {why}")
        print(f"failed: {why}; log {fp.posix(log.path)}")
        return EXIT_FAILED
    line = fp.record_take(job_dir, take, usd=0, request_id=run_id, route=ROUTE)
    log.add(f"{fp.now()} version {fp.posix(take)}; {line}")
    print(f"version: {fp.posix(take)}")
    print(line)
    m = re.search(r"(?:version|take) \S+/(\d+) registered \(pending\)", line)
    print(f"log: {fp.posix(log.path)}")
    return EXIT_OK if m else EXIT_UNREGISTERED


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    try:
        return run(argv)
    except fp.UserError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_INPUT
    except fp.LedgerError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_LEDGER
    except OSError:
        print("error: a file in the take's folder could not be read or written", file=sys.stderr)
        return EXIT_INPUT


if __name__ == "__main__":
    sys.exit(main())
