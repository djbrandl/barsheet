"""Run one compiled H3 job on the local ComfyUI (contract 4, Part 3). The director starts it; Claude never does.

    python scripts/film_production/h3_run.py <job folder>                  # dry run: checks, the exact command(s), ComfyUI state
    python scripts/film_production/h3_run.py <job folder> --go             # renders
    python scripts/film_production/h3_run.py <job folder> --runner-check   # a chained job: also the long-take runner's own dry run
    --stop-file FILE: end the render, and its own job in ComfyUI, when FILE appears; nothing is registered then (exit 6)
    add --h3-studio PATH (env FILM_H3_STUDIO), --longtake PATH (env FILM_LONGTAKE), --comfy URL (env COMFY_URL,
    default http://localhost:8000)

Reads <job folder>/package.json (written by `fp package <p> <jid> --write`), re-checks every file's sha1 and
re-compiles the job from the ledger. A single job (continuity none) renders through scripts/h3_studio.py video into
take_N.mp4. A chained job (continuity chain) renders through the long-take runner (scripts/workflows/run_longtake.py)
on the generated spec beside the package; the deliverable its HANDOVER block names is copied into the job folder
as take_N.mp4 (its 24 fps take and QC report beside it as take_N_24fps.mp4, take_N_qc.txt) and that copy is the
take; no take is registered when the HANDOVER says there is none. --auto-reroll is never passed: a re-roll is a new go.

--go refuses inside a desk panel turn (FILM_DESK_PANEL set at all), when the package has problems, a file or the
ledger changed since the package was written, fp.run_gate says the run cannot be what it is, ComfyUI cannot be reached, or its queue is
not empty. A run writes its own log h3_run_<stamp>_<pid>.log in the job folder and registers the take as pending
(fp.record_take, usd 0, route h3-local). A dry run writes nothing.

The long-take runner's own dry run is not part of the plain dry run: it reads ComfyUI's /object_info, /queue and
/system_stats on 127.0.0.1:8000 (an address it does not let anyone change), runs nvidia-smi and a PowerShell process
listing, and copies the panels into ComfyUI's input/ folder. --runner-check runs it on the director's word.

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
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from film_production import fp, h3_sounds, targets  # noqa: E402
from film_production.core import base, comfy as comfy_, cut, files, requests_store  # noqa: E402

ROUTE = "h3-local"
DEFAULT_COMFY = "http://localhost:8000"
RUNNER_ADDRESSES = ("http://127.0.0.1:8000", "http://localhost:8000")  # run_longtake.py S is fixed at 127.0.0.1:8000
REAL_LONGTAKE = fp.COMFY_HOME / targets.LT_RUNNER
PANEL_REFUSAL = "refused: a local render cannot be started from a conversation on the desk. The director starts it."
CHECK_REFUSAL = ("refused: the long-take runner's check reads ComfyUI and the GPU and cannot be started from the Film "
                 "Desk's Claude panel. The director starts it.")
RUNNER_TOUCHES = ("the runner's own dry run reads ComfyUI's /object_info, /queue and /system_stats on 127.0.0.1:8000, "
                  "runs nvidia-smi, and copies the panels into ComfyUI's input/ folder")
EXIT_OK, EXIT_INPUT, EXIT_LEDGER, EXIT_REFUSED, EXIT_FAILED, EXIT_UNREGISTERED, EXIT_STOPPED = 0, 1, 2, 3, 4, 5, 6
STOP_LOOK_S = 0.5  # how often the stop file is looked for
STOP_WAIT_S = 60  # how long a stopped job may take to leave ComfyUI: it ends at its next step
SETTLE_S = 3  # how long a job may take to show in the queue when its renderer ended right as it sent it


def comfy_state(url: str) -> dict:
    """GET /queue only: reachable, running, pending. Never POSTs."""
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/queue", timeout=5) as r:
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
    """Files whose sha1 differs from the package's (or that are gone): the prompt, the refs, a chain's panels."""
    items = [("prompt", pkg["prompt"])] if pkg.get("prompt") else []
    items += [(r.get("id"), r) for r in pkg.get("refs") or []]
    cont = pkg.get("continuity") or {}
    if cont.get("mode") == "chain":
        items += [(f"segment {k} panel {s.get('panel')}", s) for k, s in enumerate(cont.get("segments") or [], 1)]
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


def parse_handover(lines: list[str]) -> dict | None:
    """The long-take runner's HANDOVER block (run_longtake.py handover()). None when the output has none."""
    start = next((i for i, x in enumerate(lines) if x.startswith("HANDOVER")), None)
    if start is None:
        return None
    gpu = next((x.strip() for x in lines[start:] if x.startswith("GPU time used:")), None)
    head = lines[start].rstrip()
    if head.startswith("HANDOVER: no take"):
        return {"take": False, "head": head, "gpu": gpu}
    m = re.match(r"HANDOVER[^:]*: (.+?)  \[(.*)\]$", head)
    out = {"take": True, "head": head, "gpu": gpu, "final": m.group(1) if m else None,
           "verdict": m.group(2) if m else None, "deliverable": None, "kind": None, "take24": None, "qc": None}
    for x in lines[start + 1:]:
        if not x.startswith("  "):
            break
        if mm := re.match(r"\s+deliverable \(48 fps[^)]*\): (.+)$", x):
            out["deliverable"], out["kind"] = mm.group(1).strip(), "the 48 fps copy"
        elif mm := re.match(r"\s+24 fps take: (.+?)(?: \(held-frame repaired copy.*\))?$", x):
            out["take24"] = mm.group(1).strip()
        elif mm := re.match(r"\s+QC report: (.+)$", x):
            out["qc"] = mm.group(1).strip()
    if out["deliverable"] is None:
        out["deliverable"], out["kind"] = (out["take24"], "the 24 fps take") if out["take24"] else \
            (out["final"], "the assembled take (QC did not finish)")
    return out


SPEC_CHECK = r"""
import argparse, importlib.util, sys
from pathlib import Path
runner, spec = Path(sys.argv[1]), sys.argv[2]
sys.path.insert(0, str(runner.parent))
mod_spec = importlib.util.spec_from_file_location("run_longtake", runner)
m = importlib.util.module_from_spec(mod_spec)
mod_spec.loader.exec_module(m)
try:
    pf = m.load_spec(spec)
except m.Stop as e:
    print("spec check FAILED: " + str(e).replace("\n", " "))
    sys.exit(0)
print("spec check PASSED (the runner's load_spec)")
print(m.budget(pf, argparse.Namespace(auto_reroll=0, timeout_min=None)))
"""


def spec_check(longtake: Path, spec: Path) -> list[str]:
    """The runner's own spec check (load_spec: the spec, the panel files and their sizes) and its GPU budget line
    (budget()), run in a child process. Importing the runner and these two functions read files only: no network,
    no GPU, nothing written (scripts/workflows/run_longtake.py; its imports define constants and functions only)."""
    if not spec.is_file():
        return ["spec check: not run, the spec file is not written yet"]
    try:
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", SPEC_CHECK, str(longtake), str(spec)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(fp.ROOT),
                           timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return ["spec check: the runner could not be loaded"]
    lines = [x for x in r.stdout.splitlines() if x.strip()]
    if r.returncode != 0 or not lines:
        return [f"spec check: the runner could not be loaded (exit {r.returncode})"]
    return lines


copy_beside = files.copy_new  # a take as the renderer left it, never over a file


def runner_path(p: str) -> Path:
    q = Path(p)
    return q if q.is_absolute() else fp.ROOT / q


def our_jobs(c: comfy_.Comfy, chain: bool) -> list[str]:
    """The ids of this render's jobs in ComfyUI: h3_studio's by the name it saves its clip under, and the first of that name,
    since the queue was empty when it started; the long-take runner's by the name it sends them with. A job from the
    canvas, or of anything else, is neither."""
    def ours(row) -> bool:
        if chain:
            return len(row) > 3 and isinstance(row[3], dict) and row[3].get("client_id") == "longtake"
        return any(isinstance(n, dict) and str((n.get("inputs") or {}).get("filename_prefix") or "").startswith("h3_studio/")
                   for n in row[2].values())
    found = [row[1] for row in sorted(c.waiting(), key=lambda row: row[0]) if ours(row)]
    return found if chain else found[:1]


def end_jobs(url: str, chain: bool) -> bool:
    """This render's jobs taken out of ComfyUI, once its renderer has ended. False: one may still be there."""
    try:
        c = comfy_.Comfy(url)
    except base.UserError:
        return False
    told, began, last_seen = {}, time.monotonic(), None
    while time.monotonic() - began < STOP_WAIT_S:
        try:
            here = [x for x in our_jobs(c, chain) if chain or not told or x in told]
            for pid in here:
                if told.get(pid) != "running":  # asked once while it waits and once while it runs
                    told[pid] = c.take_out(pid) or told.get(pid)
            if here:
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
            return (0 if proc.wait() == 0 else EXIT_STOPPED), lines
        reader.join(STOP_LOOK_S)
    return proc.wait(), lines


def run(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="h3_run.py", description="Run one compiled H3 job on the local ComfyUI.",
                                 allow_abbrev=False)  # --g must never mean --go
    ap.add_argument("job_dir", help="the job folder (projects/<p>/jobs/<jid>) holding package.json")
    ap.add_argument("--go", action="store_true", help="render (the director's go); without it, a dry run")
    ap.add_argument("--runner-check", action="store_true",
                    help="a chained job's dry run also runs the long-take runner's own --dry-run (reads ComfyUI and "
                         "the GPU, copies the panels into ComfyUI's input/)")
    ap.add_argument("--stop-file", type=Path, help="end the render, and its job in ComfyUI, when this file appears")
    ap.add_argument("--h3-studio", default=os.environ.get("FILM_H3_STUDIO") or str(fp.COMFY_HOME / targets.H3_STUDIO))
    ap.add_argument("--longtake", default=os.environ.get("FILM_LONGTAKE") or str(REAL_LONGTAKE))
    ap.add_argument("--comfy", default=os.environ.get("COMFY_URL") or DEFAULT_COMFY)
    a = ap.parse_args(argv)
    if "FILM_DESK_PANEL" in os.environ and (a.go or a.runner_check):  # set at all, even to nothing; before the job
        print(PANEL_REFUSAL if a.go else CHECK_REFUSAL)
        return EXIT_REFUSED
    if a.go and a.runner_check:
        raise fp.UserError("--runner-check is a dry run; --go renders: give one of them")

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
    if a.runner_check and not chain:
        raise fp.UserError("--runner-check is for a chained job (continuity chain); this package is a single job")

    L, job, sc = fp.job_ledger(job_dir)
    blockers: list[str] = [f"package problem: {p}" for p in pkg.get("problems") or []]
    if L is None:
        blockers.append(f"no {fp.LEDGER} above {fp.posix(job_dir)}")
    elif job is None:
        blockers.append(f"{L.data.get('project')} has no job {job_dir.name}")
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
    if chain:
        spec = job_dir / targets.LT_SPEC
        longtake = runner_path(a.longtake)
        cmd = [sys.executable, "-X", "utf8", str(longtake), str(spec)]
        try:
            on_disk = json.loads(spec.read_text(encoding="utf-8")) if spec.is_file() else None
        except (OSError, UnicodeDecodeError, ValueError):
            on_disk = None
        if on_disk != (pkg.get("continuity") or {}).get("spec"):
            blockers.append(f"the long-take spec {targets.LT_SPEC} is missing or differs from the package: "
                            f"fp package <p> {job_dir.name} --write")
        if (os.path.normcase(str(longtake.resolve())) == os.path.normcase(str(REAL_LONGTAKE.resolve()))
                and a.comfy.rstrip("/") not in RUNNER_ADDRESSES):
            blockers.append(f"the long-take runner talks only to http://127.0.0.1:8000, not {a.comfy}")
        cont = pkg["continuity"]
        print(f"job {pkg.get('job')} ({pkg.get('project')} {pkg.get('scene')}), target h3, grade {pkg.get('grade')}, "
              f"chain of {len(cont.get('segments') or [])} segments x {h3.get('frames')} frames at "
              f"{h3.get('width')}x{h3.get('height')}, {h3.get('steps')} steps -> {cont.get('delivered_frames')} frames, "
              f"{cont.get('length_s')} s; joins at {', '.join(str(j) for j in cont.get('joins_s') or [])} s")
    else:
        cmd = [*h3_sounds.command(a.h3_studio, h3.get("args", [])), "--out", str(take)]
        print(f"job {pkg.get('job')} ({pkg.get('project')} {pkg.get('scene')}), target h3, grade {pkg.get('grade')}, "
              f"mode {h3.get('mode')}, {h3.get('width')}x{h3.get('height')}, {h3.get('frames')} frames, "
              f"{h3.get('steps')} steps{' (final)' if h3.get('final') else ''}")
    st = comfy_state(a.comfy)
    print(gate_line)
    print(state_line(a.comfy, st))
    print("command:")
    print("  " + subprocess.list2cmdline(cmd))
    if chain:
        print(f"writes: the runner's take and its QC report under output/video/longtake/, its chain folder under "
              f"output/h3_chains/; then the finished take copied to {fp.posix(take)} (its 24 fps take and QC report "
              f"beside it, and the run's log), which waits on Shoot")
    else:
        print(f"writes: {fp.posix(take)}, which waits on Shoot, and the run's log beside it")
    for b in blockers:
        print(f"  blocked: {b}")
    if not a.go:
        if chain:
            for line in spec_check(longtake, spec):
                print(line)
        if chain and not a.runner_check:
            print(f"runner check: not run ({RUNNER_TOUCHES}); its graph validation comes from: "
                  f"{subprocess.list2cmdline(cmd + ['--dry-run'])}  (or add --runner-check)")
        elif chain:
            code, lines = stream(cmd + ["--dry-run"], dict(os.environ), None)
            if code is None:
                print(f"runner check: the runner could not be started ({fp.posix(longtake)})")
            else:
                keep = [x for x in lines if x.startswith(("VALIDATION", "GPU budget", "GPU gate", "spec problems"))]
                print("runner check: " + ("; ".join(keep) if keep else f"no validation line (exit {code})"))
        print("dry run: nothing started, nothing written" + (" (--go would be refused)" if blockers else ""))
        return EXIT_OK

    if blockers:
        print(f"refused: {blockers[0]}" + (f" (and {len(blockers) - 1} more above)" if len(blockers) > 1 else ""))
        return EXIT_REFUSED
    if not st["reachable"]:
        print(f"refused: ComfyUI is not reachable at {a.comfy}. Start it with scripts/launch_comfy_desktop.cmd.")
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
    env = dict(os.environ, COMFY_URL=a.comfy)  # h3_studio reads COMFY_URL (scripts/digital_double/common.py)
    code, lines = stream(cmd, env, log, a.stop_file)
    if a.stop_file and a.stop_file.exists() and code != 0:  # a render that had ended by itself is a take all the same
        gone = end_jobs(a.comfy, chain)
        a.stop_file.unlink(missing_ok=True)
        why = "the render was stopped; no take was made" + (
            "" if gone else ". ComfyUI may still be working on it: look at its queue")
        log.add(f"{fp.now()} stopped: {why}")
        print(f"stopped: {why}")
        return EXIT_STOPPED
    if a.stop_file:
        a.stop_file.unlink(missing_ok=True)
    if code is None:
        log.add(f"{fp.now()} failed: {fp.posix(cmd[3] if chain else cmd[1])} could not be started")
        print(f"failed: the renderer could not be started; log {fp.posix(log.path)}")
        return EXIT_FAILED
    note = None
    if chain:
        ho = parse_handover(lines)
        if ho is None or not ho["take"]:
            why = (f"the runner handed over no take (exit {code})" if ho else
                   f"the runner printed no HANDOVER (exit {code}): nothing was rendered, or it stopped before the end")
            log.add(f"{fp.now()} failed: {why}")
            print(f"failed: {why}; no take registered; log {fp.posix(log.path)}")
            return EXIT_FAILED
        src = Path(ho["deliverable"])
        src = src if src.is_absolute() else fp.ROOT / src
        if not src.is_file():
            log.add(f"{fp.now()} failed: the HANDOVER names {ho['deliverable']}, which is not on disk")
            print(f"failed: the HANDOVER names {ho['deliverable']}, which is not on disk; log {fp.posix(log.path)}")
            return EXIT_FAILED
        take = next_take_path(job_dir, job)
        try:
            copy_beside(src, take)
        except OSError:
            log.add(f"{fp.now()} rendered, not registered: the deliverable {fp.posix(src)} could not be copied to "
                    f"{fp.posix(take)}")
            print(f"rendered but not registered: the runner's take {fp.posix(src)} could not be copied into the job "
                  f"folder; log {fp.posix(log.path)}")
            return EXIT_UNREGISTERED
        extras = []
        for label, value, suffix in (("24 fps take", ho["take24"], "_24fps.mp4"), ("QC report", ho["qc"], "_qc.txt")):
            orig = Path(value) if value else None
            orig = orig if orig is None or orig.is_absolute() else fp.ROOT / orig
            if orig is None:
                extras.append(f"{label}: not named")
            elif not orig.is_file():
                extras.append(f"{label} {fp.posix(orig)} (not on disk, not copied)")
            elif label == "24 fps take" and os.path.normcase(str(orig.resolve())) == os.path.normcase(str(src.resolve())):
                extras.append(f"{label}: the take itself")
            else:
                dst = take.with_name(take.stem + suffix)
                try:
                    copy_beside(orig, dst)
                    extras.append(f"{label} {dst.name} (copy of {fp.posix(orig)})")
                except OSError:
                    extras.append(f"{label} {fp.posix(orig)} (copy failed, not copied)")
        note = (f"long-take runner HANDOVER: the take {take.name} is a copy of {ho['kind']}, {fp.posix(src)}; "
                f"{ho['verdict'] or 'no verdict'}; " + "; ".join(extras) + f"; {ho['gpu'] or 'GPU time not printed'}; "
                f"run log {log.path.name}")
    elif code != 0 or not take.is_file():
        why = f"h3_studio exited {code}" if code != 0 else "h3_studio wrote no take"
        log.add(f"{fp.now()} failed: {why}")
        print(f"failed: {why}; log {fp.posix(log.path)}")
        return EXIT_FAILED
    line = fp.record_take(job_dir, take, usd=0, request_id=run_id, route=ROUTE)
    log.add(f"{fp.now()} take {fp.posix(take)}; {line}")
    print(f"take: {fp.posix(take)}")
    print(line)
    m = re.search(r"take \S+/(\d+) registered \(pending\)", line)
    if note and m and L is not None:
        rc = fp.main(["note", str(L.dir), job["id"], "take", m.group(1), "--text", note, "--by", fp.writer()])
        log.add(f"{fp.now()} note on take {m.group(1)}: {note}" + ("" if rc in (0, None) else f" (not saved: exit {rc})"))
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
        print("error: a file in the job folder could not be read or written", file=sys.stderr)
        return EXIT_INPUT


if __name__ == "__main__":
    sys.exit(main())
