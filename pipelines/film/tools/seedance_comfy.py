"""Run one film Seedance job through the local 🎬 Seedance 2.5 (Replicate) node on ComfyUI (:8000).

    python pipelines/film/tools/seedance_comfy.py <job folder>          # dry run: checks the job, prints what would be sent and the cost
    python pipelines/film/tools/seedance_comfy.py <job folder> --go     # PAID: uploads the refs, queues the node, saves take_N.mp4 here
    add --lint-override "<reason>"          # --go although the prompt lint failed; the reason goes into take_N.json

The node checks the job against Replicate's limits before anything is uploaded or billed and downscales the
references to the output resolution. After a --go the take is registered in the project ledger (production.json
above the job folder, job id = folder name): take_N.mp4 at the price line, or take_N.json with an unconfirmed price
when the node failed after queueing. A dry run writes nothing. Never run --go without the user's go-ahead for that
specific spend."""
import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
from film_production.core import files as files_, requests_store as store  # noqa: E402

PROJECT = None  # set in main() from the job folder


def project_of(job_dir):
    """The project folder: the nearest folder above the job that holds production.json, else two levels up."""
    for p in job_dir.parents:
        if (p / "production.json").exists():
            return p
    return job_dir.parents[1]
API = "http://localhost:8000"
RATE = {"480p": 0.1028, "720p": 0.2312}  # $/s with no video input (references/replicate.md, 2026-10-28)
RATE_VIDEO = {"480p": 0.4304, "720p": 0.9676}  # $/s once any reference video is attached (node README, 2026-10-29)
# Refs go to the top level of input/ with this prefix: Load Image lists only top-level files, so refs in a subfolder
# fail the canvas check ("Missing Inputs") even though the server would accept them.
PREFIX = "waltz_"


def load_lint():
    """The prompt lint of the seedance-prompt-writing skill (scripts/film_production/prompt_lint.py), by path."""
    spec = importlib.util.spec_from_file_location("prompt_lint", ROOT / "scripts" / "film_production" / "prompt_lint.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_fp():
    """The film-production ledger tool (scripts/film_production/fp.py), by path."""
    spec = importlib.util.spec_from_file_location("fp", ROOT / "scripts" / "film_production" / "fp.py")
    fp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fp)
    return fp


def ledger_gate(job_dir):
    """(ok, line): fp.run_gate, whether the job can run (its files are there, its prompt has words, its package is the
    job's); what is missing before it is in the line. A ledger tool that does not load refuses --go: nothing has
    been spent yet."""
    try:
        return load_fp().run_gate(job_dir)
    except Exception as e:  # report, do not crash the dry run; --go waits
        return False, f"ledger: {type(e).__name__}: {e}; --go waits until the ledger reads"


def ledger_take(job_dir, path, usd, request_id, lint, error=None):
    """Register the take with scripts/film_production/fp.py (record_take). Printed, never raised: the take is paid."""
    try:
        msg = load_fp().record_take(job_dir, path, usd=usd, request_id=request_id, route="replicate-seedance", lint=lint,
                                    error=error)
    except Exception as e:  # a broken ledger module must not lose a paid take; the file is on disk either way
        msg = f"ledger: {type(e).__name__}: {e}; take not registered (fp take ... add {path})"
    print("  " + msg)


def named(prompt, kind, n):
    """A file counts as named in either form: the Replicate tag [Image2] or the slot label image_2."""
    return f"[{kind.capitalize()}{n}]" in prompt or re.search(rf"(?<![A-Za-z0-9_]){kind}_{n}(?![0-9])", prompt) is not None


def audio_seconds(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def post_json(path, body):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())


def upload(path):
    b = uuid.uuid4().hex
    body = (f"--{b}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n"
            f"--{b}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{PREFIX}{path.name}\"\r\n"
            f"Content-Type: image/png\r\n\r\n").encode() + path.read_bytes() + f"\r\n--{b}--\r\n".encode()
    req = urllib.request.Request(API + "/upload/image", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    r = json.loads(urllib.request.urlopen(req, timeout=60).read())
    return f"{r['subfolder']}/{r['name']}" if r.get("subfolder") else r["name"]


def main():
    ap = argparse.ArgumentParser(allow_abbrev=False)  # "--g" must never read as --go
    ap.add_argument("job")
    ap.add_argument("--go", action="store_true", help="submit the PAID job")
    ap.add_argument("--lint-override", metavar="REASON",
                    help="with --go: run although the prompt lint failed; the reason is written into take_N.json")
    args = ap.parse_args()
    if args.go and "FILM_DESK_PANEL" in os.environ:  # set at all, even to nothing
        sys.exit("refused: a paid run cannot be started from the desk's Claude panel. The director starts it.")
    global PROJECT
    job_dir = Path(args.job).resolve()
    PROJECT = project_of(job_dir)
    job = json.loads((job_dir / "job.json").read_text(encoding="utf-8"))
    try:
        prompt = files_.text(files_.named(PROJECT, job["prompt_file"], job_dir)).strip()
    except files_.Outside:  # a job.json from an archive can name any file of this PC
        sys.exit("NOT READY: the prompt that job.json names lies outside this world. Nothing was read or sent.")
    images = [PROJECT / p for p in job["reference_images"]]
    audios = [PROJECT / p for p in job["reference_audios"]]
    videos = [(job_dir / p).resolve() for p in job.get("reference_videos", [])]  # job-folder relative; the node takes a path

    problems = [f"missing: {p}" for p in images + videos + audios if not p.exists()]
    for kind, files in (("image", images), ("video", videos), ("audio", audios)):
        for i in range(1, len(files) + 1):
            if not named(prompt, kind, i):
                problems.append(f"[{kind.capitalize()}{i}] / {kind}_{i} is attached but never named in the prompt")
        if named(prompt, kind, len(files) + 1):
            problems.append(f"the prompt names {kind}_{len(files) + 1} but only {len(files)} {kind}s are attached")
    if not 4 <= job["duration"] <= 30:
        problems.append("duration must be 4-30 s")
    if len(images) > 30 or len(videos) > 10 or len(audios) > 10:
        problems.append("too many references")
    total_audio = sum(audio_seconds(a) for a in audios if a.exists())
    if total_audio > 30:
        problems.append(f"reference audio totals {total_audio:.1f} s (max 30)")
    words = len(prompt.split())
    rate = (RATE_VIDEO if videos else RATE)[job["resolution"]]
    cost = job["duration"] * rate
    print(f"{job['name']}\n  {job['duration']} s, {job['resolution']}, {job['aspect_ratio']}, audio "
          f"{'on' if job['generate_audio'] else 'off'}, seed {job['seed']}\n  prompt: {words} words, {len(prompt)} chars")
    for i, p in enumerate(images, 1):
        print(f"  [Image{i}] {p.relative_to(PROJECT)}")
    for i, p in enumerate(videos, 1):
        print(f"  [Video{i}] {p}")
    for i, p in enumerate(audios, 1):
        print(f"  [Audio{i}] {p.relative_to(PROJECT)}")
    print(f"  tier: {'video' if videos else 'image'} input, ${rate}/s")
    print(f"  cost: ${cost:.2f} per take")
    cap = job.get("word_cap")  # optional explicit limit set in job.json; there is no default cap (retired 2026-11-01)
    print(f"  Words: {words}" + (f" / {cap}" if cap else " (no cap)"))
    if cap and words > cap:
        problems.append(f"prompt is {words} words; job.json word_cap is {cap}")
    lint_mod = load_lint()
    lint_res = lint_mod.lint(prompt, len(images), len(videos), len(audios), job["duration"],
                             conceit=lint_mod.job_conceit(job_dir))  # job.json `handoff` + jobs.json shots
    print(*lint_mod.summary_lines(lint_res), sep="\n")  # the dry run prints it with the price line; --go is gated on it
    gate_ok, gate_line = ledger_gate(job_dir)
    print("  " + gate_line + ("" if gate_ok or args.go else " (--go will be refused)"))  # informational on a dry run
    if args.go and not gate_ok:  # the run cannot be what it says; nothing is sent
        problems.append(gate_line)
    lint_override = None
    if args.go and not lint_res["ok"]:  # a failing prompt stops the paid run before any upload
        lint_override = (args.lint_override or "").strip() or None
        if not lint_override:
            problems.append("prompt lint FAILED (failure lines above): --go is refused. Fix the prompt, or pass "
                            "--lint-override \"<reason>\" (a non-empty reason, written into take_N.json)")
    if problems:
        sys.exit("NOT READY:\n  " + "\n  ".join(problems))
    if not args.go:
        print("dry run OK - nothing sent" + ("" if lint_res["ok"] else
              " (prompt lint FAILED: --go is refused unless --lint-override \"<reason>\" is given)"))
        return

    # take_N.json is written before anything is sent, so an override is never lost; a failed run's record counts too
    lint_rec = {"ok": lint_res["ok"], "override": lint_override, "failures": lint_res["failures"]}
    record = {"route": "replicate", "job": job["name"], "prompt_words": words,
              "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(), "prompt_lint": lint_rec}
    n = store.note(job_dir, record)

    graph = {}
    for i, p in enumerate(images, 1):
        graph[str(i)] = {"class_type": "LoadImage", "_meta": {"title": f"Ref Image {i}"},
                         "inputs": {"image": upload(p)}}
    node = {"prompt": prompt, "model": job["model"], "resolution": job["resolution"],
            "aspect_ratio": job["aspect_ratio"], "duration": job["duration"],
            "generate_audio": job["generate_audio"], "seed": job["seed"], "timeout_seconds": 900}
    for i in range(1, len(images) + 1):
        node[f"reference_image_{i}"] = [str(i), 0]
    for i, v in enumerate(videos, 1):
        node[f"reference_video_{i}"] = str(v)  # a file path: the node reads and uploads it itself
    for i, a in enumerate(audios, 1):
        node[f"reference_audio_{i}"] = str(a)
    graph["100"] = {"class_type": "ReplicateSeedance", "_meta": {"title": "Seedance Job"}, "inputs": node}

    pid = post_json("/prompt", {"prompt": graph, "client_id": "dragon-waltz-seedance"})["prompt_id"]
    print(f"queued {pid}")
    record["comfy_prompt_id"] = pid  # the request id the ledger cites (the node holds the Replicate prediction)
    store.note(job_dir, record, n)
    t0 = time.time()
    while True:
        time.sleep(5)
        h = json.loads(urllib.request.urlopen(f"{API}/history/{pid}", timeout=30).read())
        if pid not in h:
            if time.time() - t0 > 1200:
                sys.exit("still not finished after 20 min - check the ComfyUI queue")
            continue
        st = h[pid].get("status", {})
        if st.get("status_str") == "error":
            msgs = [m for m in st.get("messages", []) if m[0] == "execution_error"]
            error = msgs[0][1].get("exception_message", "")[:500] if msgs else "unknown"
            record["error"] = error
            store.note(job_dir, record, n)
            ledger_take(job_dir, store.one(job_dir, n).file, None, pid, lint_rec, error=f"node error: {error[:300]}")
            sys.exit("job failed: " + error)
        gifs = h[pid]["outputs"].get("100", {}).get("gifs", [])
        if gifs:
            break
    src = ROOT / "output" / gifs[0]["subfolder"] / gifs[0]["filename"]
    dst = job_dir / f"take_{n}.mp4"
    files_.copy_new(src, dst)
    print(f"done in {time.time() - t0:.0f} s -> {dst.relative_to(PROJECT) if dst.is_relative_to(PROJECT) else dst}")
    ledger_take(job_dir, dst, round(cost, 2), pid, lint_rec)


if __name__ == "__main__":
    main()
