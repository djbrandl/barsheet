"""Run one film Seedance job through the local 🎬 Seedance 2.5 (Replicate) node on your ComfyUI.

Optional: it needs a ComfyUI node of your own that sends Seedance jobs to Replicate; barsheet has none. fal (seedance_http.py) needs no ComfyUI.

    python pipelines/film/tools/seedance_comfy.py <job folder>               # dry run: checks the job, prints what would be sent and the cost
    python pipelines/film/tools/seedance_comfy.py <job folder> --go          # PAID: uploads the refs, queues the node ONCE, waits, saves take_N.mp4
    python pipelines/film/tools/seedance_comfy.py <job folder> --resume <id> # no new charge: waits for a queued job and fetches its video
    add --lint-override "<reason>"          # --go although the prompt lint failed; the reason goes into take_N.json
    add --not-made N                        # --go after it is not known what became of take N: you looked, and it was not made
    add --take N                            # --resume with an id read in ComfyUI, for take N

It is held to what seedance_http.py is held to, by the same functions: the job's files are copied once, checked and sent as they were
checked; take_N.json is written before the job is queued; an open request stops the next --go; the take is registered in the project
ledger (production.json above the job folder, job id = folder name) at the price line, or take_N.json with an unconfirmed price when
the node failed.
The node asks Replicate with its own key and keeps Replicate's id to itself. The id here is ComfyUI's own (the prompt id): Replicate
does not know it, and ComfyUI forgets it when it restarts. Until then --resume fetches the video again. After that the request is open:
look at your predictions at replicate.com, and add a video that ComfyUI's output folder holds by hand (fp take ... add).
The node reads reference videos and audio from this run's own copies, which go when the run ends: a job that has not begun by then
fails in the node, before anything is billed.
A dry run writes nothing. Never run --go without the user's go-ahead for that specific spend."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for folder in (ROOT / "scripts", Path(__file__).resolve().parent):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
import seedance_http as http  # noqa: E402
from film_production.core import base, comfy, files as files_, idents, requests_store as store, sends, settings  # noqa: E402

API = settings.comfy_url()
ROUTE = "replicate-seedance"
RATE = {"480p": 0.1028, "720p": 0.2312}  # $/s with no video input (references/replicate.md, 2026-10-28)
RATE_VIDEO = {"480p": 0.4304, "720p": 0.9676}  # $/s once any reference video is attached (node README, 2026-10-29)
# Refs go to the top level of input/ with this prefix: Load Image lists only top-level files, so refs in a subfolder
# fail the canvas check ("Missing Inputs") even though the server would accept them.
PREFIX = "barsheet_"
NODE = "100"  # the Seedance node's place in the graph
KEYS = ("duration", "resolution", "aspect_ratio", "generate_audio", "seed", "model")  # job.json's, as the node takes them
POLL_S, TIMEOUT_S = 5, 60 * 60


def named(prompt, kind, n):
    """A file counts as named in either form: the Replicate tag [Image2] or the slot label image_2."""
    return f"[{kind.capitalize()}{n}]" in prompt or re.search(rf"(?<![A-Za-z0-9_]){kind}_{n}(?![0-9])", prompt) is not None


def audio_seconds(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def upload(path):
    """A picture under its own name, for a canvas that names its pictures so (a project's make_wf_js.py). A paid run does not use
    it: two pictures can have one name (upload_piece)."""
    return comfy.Comfy(API).upload(PREFIX + path.name, path.read_bytes())


def upload_piece(ui, p):
    """The checked bytes under a name that only they can have."""
    name = f"{PREFIX}{p.sha256}{p.file.suffix.lower()}"
    if (got := ui.upload(name, p.data)) != name:
        sys.exit(f"NOT SENT: ComfyUI keeps the picture {p.name} under another name than it was given ({got}). Nothing was billed.")
    return name


def load(job_dir):
    """(job.json, the prompt, the media, {"prompt": its sha1}), as http.load. This program's job.json is flat: its pictures and
    audio are named from the world, its videos from the job folder. Every file lies in the world."""
    world = base.world_of(job_dir) or job_dir.parents[1]
    job = json.loads((job_dir / "job.json").read_text(encoding="utf-8"))
    try:
        raw = files_.stored(files_.named(world, job["prompt_file"], job_dir))
        media = {k: [files_.named(world, x, at) for x in job.get(f"reference_{k}s") or []]
                 for k, at in (("image", None), ("video", job_dir), ("audio", None))}
    except files_.Outside:  # a job.json from an archive can name any file of this PC
        sys.exit("NOT READY: the prompt that job.json names lies outside this world. Nothing was read or sent.")
    except files_.NotAPath as e:
        sys.exit(f"NOT READY: {e}. Nothing was read or sent.")
    for x in (x for rows in media.values() for x in rows):
        if not isinstance(x, files_.WorldPath):
            sys.exit(f"NOT READY: {x.file.name}, which job.json names, lies outside this world. Nothing was read or sent.")
    if lacks := [k for k in ("name", *KEYS) if k not in job]:
        sys.exit(f"NOT READY: job.json has no {', '.join(lacks)}. Nothing was read or sent.")
    prompt = idents.spelled(raw, base.world_of(job_dir)).decode("utf-8").replace("\r\n", "\n").replace("\r", "\n").strip()
    if idents.left_open(prompt):
        sys.exit(f"NOT READY: the prompt speaks of somebody this world does not know ({idents.left_open(prompt)}). Nothing was sent.")
    return world, job, prompt, {k: [x.file for x in rows] for k, rows in media.items()}, {"prompt": hashlib.sha1(raw).hexdigest()}


def preflight(world, job_dir, job, prompt, media, origin, args):
    """Print the job and every check; (problems, what of the lint the record keeps, usd)."""
    images, videos, audios = media["image"], media["video"], media["audio"]
    problems = [f"missing: {origin.get(p, p)}" for rows in media.values() for p in rows if not p.exists()]
    for kind, files in media.items():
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
    for kind, files in media.items():
        for i, p in enumerate(files, 1):
            print(f"  [{kind.capitalize()}{i}] {os.path.relpath(origin.get(p, p), world)}")
    print(f"  tier: {'video' if videos else 'image'} input, ${rate}/s")
    print(f"  cost: ${cost:.2f} per version")
    cap = job.get("word_cap")  # optional explicit limit set in job.json; there is no default cap (retired 2026-11-01)
    print(f"  Words: {words}" + (f" / {cap}" if cap else " (no cap)"))
    if cap and words > cap:
        problems.append(f"prompt is {words} words; job.json word_cap is {cap}")
    lint_mod = http.load_lint()
    lint = lint_mod.lint(prompt, len(images), len(videos), len(audios), job["duration"],
                         conceit=lint_mod.job_conceit(job_dir), track=lint_mod.job_track(job_dir))  # job.json `handoff` + jobs.json shots
    print(*lint_mod.summary_lines(lint), sep="\n")  # the dry run prints it with the price line; --go is gated on it
    gate_ok, gate_line = http.ledger_gate(job_dir)
    print("  " + gate_line + ("" if gate_ok or args.go else " (--go will be refused)"))  # informational on a dry run
    if args.go and not gate_ok:  # the run cannot be what it says; nothing is sent
        problems.append(gate_line)
    override = None
    if args.go and not lint["ok"]:  # a failing prompt stops the paid run before any upload
        override = (args.lint_override or "").strip() or None
        if not override:
            problems.append("prompt lint FAILED (failure lines above): --go is refused. Fix the prompt, or pass "
                            "--lint-override \"<reason>\" (a non-empty reason, written into take_N.json)")
    return problems, {"ok": lint["ok"], "override": override, "failures": lint["failures"]}, round(cost, 2)


def send(ui, job_dir, job, prompt, lint, usd, own, media, origin, read):
    """The job, queued once: its request (store.PaidRequest). media: the run's copies, own: the job's files."""
    held = http.held(media, read)
    ui.waiting()  # it answers, or nothing is uploaded
    names = [upload_piece(ui, sends.piece(p, held[p])) for p in media["image"]]
    for p in (*media["video"], *media["audio"]):  # the node reads these copies itself
        sends.piece(p, held[p])
    spec = {**job, "inputs": {k: job[k] for k in KEYS}}  # the shape that what is sent is told in (fp.sent_facts)
    kept = http.sent_record(job_dir, spec, {"prompt": (files_.named(base.world_of(job_dir) or job_dir, job["prompt_file"], job_dir).file, read["prompt"]),
                                            **{f"{k} {i}": (p, read[f"{k} {i}"]) for k in media for i, p in enumerate(own[k], 1)}}, None)
    pid = str(uuid.uuid4())
    # a node whose inputs are those of an earlier job gives that one's video again, with nothing made: the limit differs each time
    node = {"prompt": prompt, **spec["inputs"], "timeout_seconds": 900 + int(pid[:8], 16) % 1000,
            **{f"reference_image_{i}": [str(i), 0] for i in range(1, len(names) + 1)},
            **{f"reference_{k}_{i}": str(p) for k in ("video", "audio") for i, p in enumerate(media[k], 1)}}
    graph = {**{str(i): {"class_type": "LoadImage", "_meta": {"title": f"Ref Image {i}"}, "inputs": {"image": x}} for i, x in enumerate(names, 1)},
             NODE: {"class_type": "ReplicateSeedance", "_meta": {"title": "Seedance Job"}, "inputs": node}}
    with http.asking(job_dir):  # written before it is queued: whatever happens now, it is known
        r = store.ask(job_dir, ROUTE, f"{job['duration']} s at {job['resolution']}", usd, kept, comfy=pid)
        r = http.answered(r, lambda: (ui.queue(graph, pid), {}), {"prompt_lint": lint},
                          "ComfyUI queued it as {pid} -> take_{n}.json (its own id, not Replicate's: while ComfyUI runs, --resume {pid} fetches the video)")
    rel = lambda p: os.path.relpath(origin[p], job_dir).replace("\\", "/")
    return http.moved(r, store.keep(r, {
        "job": job["name"], "inputs": spec["inputs"], "local_files": {rel(p): x for p, x in zip(media["image"], names)},
        "files_read_by_the_node": [rel(p) for p in (*media["video"], *media["audio"])],
        "prompt_words": len(prompt.split()), "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest()}))


def wait(ui, pid, once=False):
    """What ComfyUI says of the job when it has ended, or does not know it: (comfy.ENDED | comfy.GONE, its graph, its entry). once: also
    when it still waits."""
    t0, gone, told = time.time(), 0, None
    while time.time() - t0 < TIMEOUT_S:
        try:
            state, graph, entry = ui.look(pid)
            gone = gone + 1 if state == comfy.GONE else 0
            if state == comfy.ENDED or gone == 3 or once and state == comfy.WAITING:
                return state, graph, entry
        except comfy.Unreachable as e:
            state = str(e)
        if state != told:
            told = state
            print(f"  {state}", flush=True)
        time.sleep(POLL_S)
    sys.exit(f"not finished after {TIMEOUT_S // 60} min (that is no failure): --resume {pid} waits on, no new charge")


def found(ui, job_dir, pid, take):
    """The request --resume calls for. One that is open is answered for by ComfyUI first: then the id is its own."""
    r, opened = http.take_for(job_dir, pid, take)
    if r is None:
        sys.exit(f"NOT FETCHED: no request of this take has the id {pid}.")
    if not r.comfy:
        sys.exit("NOT FETCHED: this request did not go out through ComfyUI. seedance_http.py <job folder> --resume fetches it, no new charge.")
    if not opened:
        return r
    n, (state, graph, _) = r.take, wait(ui, pid, once=True)
    if state == comfy.GONE or (graph.get(NODE) or {}).get("class_type") != "ReplicateSeedance":
        what = "does not know the id" if state == comfy.GONE else "has another kind of job under the id"
        sys.exit(f"NOT FETCHED: ComfyUI {what} {pid}. Version {n} stays as it is. {r.said}")
    try:
        r = store.find(job_dir, n, pid, comfy=True)
    except base.UserError as e:
        sys.exit(f"NOT FETCHED: {e}")
    return r or sys.exit(f"NOT FETCHED: the request of version {n} is not open any more. Look again.")


def finish(ui, r):
    """Wait for the job, and bring its video home."""
    t0, pid = time.time(), r.id
    state, _, entry = wait(ui, pid)
    if state == comfy.GONE:
        if r.state != store.ANSWERED:
            sys.exit(f"NOT FETCHED: ComfyUI does not know {pid} any more. Version {r.take} stays as it is.")
        r = http.moved(r, store.forget(r))
        n = r.take
        sys.exit(f"NOT FETCHED: ComfyUI does not know {pid} any more: it was restarted, or the job was taken out of its queue. Version {n} may have "
                 f"been charged: look at your predictions at replicate.com. A video that was made can lie in ComfyUI's output folder: fp take "
                 f"<project> {r.folder.name} add <file> --asked {n} --request-id <its id at Replicate>. If it was not made: --go --not-made {n}.")
    video, why, again = comfy.ending(entry, NODE)
    if why:
        r = http.moved(r, store.fail(r, "error", why, None))
        http.ledger_take(r, r.file, ROUTE, error=f"node error: {why[:300]}")
        sys.exit("no version was made: " + why)
    if again:
        print("  note: ComfyUI gave the video of an earlier run again; nothing was made or billed for this one, so this version costs $0")
        r = http.moved(r, store.keep(r, {"price_estimate_usd": 0, "given_again": True}))
    http.bring(r, ui.address(video), video, lambda part: ui.fetch(video, part), ROUTE, t0)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(allow_abbrev=False)  # "--g" must never read as --go
    ap.add_argument("job")
    ap.add_argument("--go", action="store_true", help="submit the PAID request for one version")
    ap.add_argument("--resume", metavar="ID", help="wait for a job ComfyUI has, and fetch its video (no new charge)")
    ap.add_argument("--lint-override", metavar="REASON",
                    help="with --go: run although the prompt lint failed; the reason is written into take_N.json")
    ap.add_argument("--not-made", metavar="N", type=int, help="with --go: you looked, and the request of version N was not made")
    ap.add_argument("--take", metavar="N", type=int, help="with --resume: the id is that of version N, which is open")
    args = ap.parse_args()
    if args.go and "FILM_DESK_PANEL" in os.environ:  # set at all, even to nothing
        sys.exit("refused: a paid run cannot be started from a conversation on the desk. The director starts it.")
    if args.go and args.resume:
        sys.exit("--go asks for a new version and --resume fetches one: give one of them.")
    job_dir = Path(args.job).resolve()
    try:
        ui = comfy.Comfy(API)
        if args.resume:
            finish(ui, found(ui, job_dir, args.resume, args.take))
            return
        world, job, prompt, own, read = load(job_dir)
        if args.go:
            http.no_open_request(job_dir, args.not_made)
        with http.copies_folder() as folder:  # what is checked is what is sent
            media, origin, read = http.private_copy(own, folder, read)
            problems, lint, usd = preflight(world, job_dir, job, prompt, media, origin, args)
            if problems:
                sys.exit("NOT READY:\n  " + "\n  ".join(problems))
            if not args.go:
                print("dry run OK - nothing sent" + ("" if lint["ok"] else
                      " (prompt lint FAILED: --go is refused unless --lint-override \"<reason>\" is given)"))
                return
            finish(ui, send(ui, job_dir, job, prompt, lint, usd, own, media, origin, read))
    except comfy.Unreachable as e:
        sys.exit(f"STOPPED: {e}. A job that was queued is not lost: --resume <its id> fetches its video, no new charge.")
    except base.UserError as e:
        sys.exit(f"STOPPED: {e}")


if __name__ == "__main__":
    main()
