"""An H3 job rendered by hand: its graph taken into ComfyUI to change and run there, and the video brought back as a take.

    python scripts/film_production/comfy_hand.py <job folder> export          # its pictures and a workflow into ComfyUI
    python scripts/film_production/comfy_hand.py <job folder> found           # the videos that workflow made, not brought in yet
    python scripts/film_production/comfy_hand.py <job folder> bring FILE [--move]   # a video as the job's next take
    add --h3-studio PATH (env FILM_H3_STUDIO), --comfy URL (env COMFY_URL), --output DIR (ComfyUI's output folder)

export builds the graph h3_studio.py itself would send for the job's package.json (its own code builds it; nothing is
queued), uploads the files it names into ComfyUI's input folder, lays the graph out as a canvas and adds it to ComfyUI's
workflow list under barsheet/<world>/, never over one that is there. The clip is saved under output/barsheet/<world>/<job>/.

bring copies a file into the job folder as take_N and registers it (pending, usd 0, route h3-local). ComfyUI writes the
graph it ran into its files; when it reads, the take says what was set otherwise than in the job, and a prompt that was
changed there is kept beside the take (take_N_prompt.txt). Refused inside a desk panel turn, as a render is.

The last line is `facts: {...}` for the desk. Exit: 0 done, 1 refused with the reason, 2 the ledger does not read.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from film_production import fp, h3_run, targets  # noqa: E402
from film_production.core import base, comfy as comfy_, cut, files, names  # noqa: E402

FOLDER = "barsheet"  # in ComfyUI's workflow list and in its output folder
VIDEO = (".mp4", ".mov", ".webm", ".m4v")
NOTE_TITLE = "From barsheet"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PROMPT_NODES = ("MiniMaxH3ReferenceToVideo", "MiniMaxH3ImageToVideo")
LINKS = {"MODEL", "CLIP", "VAE", "CONDITIONING", "LATENT", "IMAGE", "MASK", "AUDIO", "VIDEO", "NOISE", "GUIDER", "SAMPLER",
         "SIGMAS", "*"}  # what comes over a wire; every other plain type is a field of its node

# h3_studio.py's own code builds the graph and uploads the files; what would queue it is replaced by what prints it
BUILD = r"""
import importlib.util, json, sys
from pathlib import Path
studio = Path(sys.argv[1])
sys.path.insert(0, str(studio.parent))
spec = importlib.util.spec_from_file_location("h3_studio", studio)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
def keep(c, nodes, save_id, *a, **k):
    print("graph: " + json.dumps({"nodes": nodes, "save": str(save_id)}))
    sys.exit(0)
m.run_graph = keep
sys.argv = [str(studio), "video", *sys.argv[2:]]
m.main()
"""


# --------------------------------------------------------------------------- the graph as a canvas
def _spec(offers: dict, kind: str) -> dict:
    if not isinstance(offers.get(kind), dict):
        raise fp.UserError(f"this ComfyUI has no node {kind}, which H3 renders with")
    return offers[kind]


def _node(nid: str, n: dict, spec: dict) -> tuple[dict, list]:
    """A node of a canvas, and the wires into it: [(place among its inputs, from node, its output)]."""
    given, slots, values, named, wires = n["inputs"], [], [], {}, []
    for part in ("required", "optional"):
        rows = (spec.get("input") or {}).get(part) or {}
        for name in (spec.get("input_order") or {}).get(part) or rows:
            kind, more = rows[name][0], rows[name][1] if len(rows[name]) > 1 and isinstance(rows[name][1], dict) else {}
            free = {"shape": 7} if part == "optional" else {}
            if kind == "COMFY_AUTOGROW_V3":  # as many as are used, and an empty one to add the next with
                t = more["template"]
                row = next(iter((t["input"].get("required") or t["input"].get("optional")).values()))
                used = [k for k in given if k.startswith(name + ".")]
                for k in [*used, *([f"{name}.{t['prefix']}{len(used)}"] if len(used) < t.get("max", 99) else [])]:
                    if k in given:
                        wires.append((len(slots), *given[k]))
                    slots.append({"label": k.split(".", 1)[1], "name": k, "type": row[0], **free, "link": None})
            elif isinstance(given.get(name), list) or (isinstance(kind, str) and (kind in LINKS or kind.startswith("VHS_"))):
                if isinstance(given.get(name), list):
                    wires.append((len(slots), *given[name]))
                slots.append({"name": name, "type": kind, **free, "link": None})
            else:
                value = given.get(name, more.get("default"))
                values.append(value)
                named[name] = value
                if more.get("control_after_generate"):
                    values.append("fixed")
                if more.get("image_upload") or more.get("audio_upload"):
                    values.append("image" if more.get("image_upload") else None)
    for name in given:  # what a node takes beside its spec (the video node's settings of its format)
        if name not in named and not isinstance(given[name], list):
            named[name] = given[name]
    texts = [str(v) for v in named.values()]
    tall = any(len(t) > 200 for t in texts)
    size = [520 if tall else 340, 60 + 24 * (len(slots) + len(named)) + (420 if tall else 0) + (260 if n["class_type"] == "LoadImage" else 0)]
    return {"id": int(nid), "type": n["class_type"], "pos": [0, 0], "size": size, "flags": {}, "order": 0, "mode": 0,
            "inputs": slots, "outputs": [{"name": label, "type": kind, "links": []} for kind, label in
                                         zip(spec.get("output") or [], spec.get("output_name") or spec.get("output") or [])],
            "title": n.get("_meta", {}).get("title") or n["class_type"], "properties": {"Node name for S&R": n["class_type"]},
            "widgets_values": named if n["class_type"].startswith("VHS_") else values}, wires


def canvas(nodes: dict, offers: dict, words: str) -> dict:
    """The graph as ComfyUI's page keeps one: columns from the loaders to the clip, and a note of what it is."""
    made = {k: _node(k, n, _spec(offers, n["class_type"])) for k, n in nodes.items()}
    depth: dict[str, int] = {}

    def deep(k: str) -> int:
        if k not in depth:
            depth[k] = 1 + max((deep(str(w[1])) for w in made[k][1]), default=-1)
        return depth[k]

    for k in made:
        deep(k)
    for k, (_, wires) in made.items():  # a loader stands beside the first node that takes it
        if not wires and (after := [depth[j] for j, (_, ws) in made.items() if any(str(w[1]) == k for w in ws)]):
            depth[k] = min(after) - 1
    links, columns = [], {}
    for order, k in enumerate(sorted(made, key=lambda k: (depth[k], int(k)))):
        node, _ = made[k]
        node["order"] = order
        columns.setdefault(depth[k], []).append(node)
    x = 0
    for d in sorted(columns):
        y = 0
        for node in columns[d]:
            node["pos"] = [x, y]
            y += node["size"][1] + 60
        x += max(n["size"][0] for n in columns[d]) + 80
    for k, (node, wires) in made.items():
        for place, src, out in wires:
            ident = len(links) + 1
            source = made[str(src)][0]
            links.append([ident, int(src), out, int(k), place, source["outputs"][out]["type"]])
            node["inputs"][place]["link"] = ident
            source["outputs"][out]["links"].append(ident)
    last = max(int(k) for k in made) + 1
    note = {"id": last, "type": "MarkdownNote", "pos": [0, -300], "size": [520, 240], "flags": {}, "order": len(made), "mode": 0,
            "inputs": [], "outputs": [], "title": NOTE_TITLE, "properties": {}, "widgets_values": [words]}
    return {"last_node_id": last, "last_link_id": len(links), "nodes": [*(n for n, _ in made.values()), note], "links": links,
            "groups": [], "config": {}, "extra": {}, "version": 0.4}


# --------------------------------------------------------------------------- export
def place(L, job: dict) -> str:
    return f"{FOLDER}/{L.dir.name}/{job['id']}"


def plain(words: str) -> str:
    """Words that a file may be called by."""
    return re.sub(r"\s+", " ", re.sub(r'[\x00-\x1f<>:"/\\|?*%]', " ", words)).strip(" .")[:90] or "run"


def build(studio: str, args: list[str], comfy: str, spare: Path) -> tuple[dict, str]:
    """(the graph, the id of the node that saves the clip) as h3_studio.py makes it for this job."""
    try:
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", BUILD, studio, *args, "--out", str(spare)], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", cwd=str(fp.ROOT), timeout=300,
                           env=dict(os.environ, COMFY_URL=comfy), creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        raise fp.UserError("the renderer's own graph could not be read")
    line = next((x for x in r.stdout.splitlines() if x.startswith("graph: ")), None)
    if line is None:
        print((r.stdout + r.stderr).strip()[-3000:], file=sys.stderr)
        raise fp.UserError("the renderer made no graph of this run")
    got = json.loads(line[len("graph: "):])
    return got["nodes"], got["save"]


def export(L, sc: dict, job: dict, a) -> dict:
    pkg = package(L, sc, job)
    if (pkg.get("continuity") or {}).get("mode") == "chain":
        raise fp.UserError("this run is a chain of parts, which only the desk can run: a single run can be taken into ComfyUI")
    c = comfy_.Comfy(a.comfy)
    if not h3_run.comfy_state(a.comfy)["reachable"]:
        raise fp.UserError("ComfyUI does not answer. Start it, then press again")
    offers = c.offers()
    nodes, save = build(a.h3_studio, targets.args_in_words(L, job, pkg["h3"]["args"]), a.comfy, L.dir / "jobs" / job["id"] / "by_hand.mp4")
    nodes[save]["inputs"]["filename_prefix"] = f"{place(L, job)}/clip"
    book = names.book(L.data)
    run, scene = names.call(book, f"job:{job['id']}"), names.call(book, f"scene:{sc['id']}")
    words = (f"**{run}**\n\n{scene}, in {L.data.get('title') or L.dir.name}\n\nThis is what the desk would run. Change what you like "
             "and press Run. The seed is fixed: change it, or set it to randomize, for another take.\n\nThen, on the run's page in "
             "barsheet, press **In ComfyUI** again: the videos made here are listed there, to bring in as takes.")
    drawn = canvas(nodes, offers, words)
    folder, stem = f"{FOLDER}/{plain(L.data.get('title') or L.dir.name)}", plain(f"{scene.split('. ')[0]}, {run}")
    for n in range(1, 1000):
        name = stem if n == 1 else f"{stem} ({n})"
        if c.save_workflow(f"{folder}/{name}", drawn):
            print(f"workflow: {folder}/{name}")
            return {"folder": folder.split("/"), "name": name, "pictures": sum(n["class_type"] == "LoadImage" for n in nodes.values())}
    raise fp.UserError("ComfyUI's list is full of this run's workflows: remove some there")


def package(L, sc: dict, job: dict) -> dict:
    """The job as it is now, compiled for H3; refused with its first problem."""
    if targets.job_target(job) != "h3":
        raise fp.UserError("this run is not on H3: set its model to H3 first")
    pkg, problems = targets.compile(L, sc, job)
    if problems:
        raise fp.UserError(targets.plain(L, problems[0]))
    ok, line = fp.run_gate(L.dir / "jobs" / job["id"])
    if not ok:
        raise fp.UserError(line)
    return pkg


# --------------------------------------------------------------------------- back
def made_there(L, job: dict, output: Path) -> list[Path]:
    """The videos this job's workflow saved, newest first, without those that are its takes already. A clip with sound is
    written twice, once without it: that one is left out."""
    folder = output / place(L, job)
    if not folder.is_dir():
        return []
    here = [f for f in folder.iterdir() if f.suffix.lower() in VIDEO and f.is_file()]
    whole = {f.name for f in here}
    here = [f for f in here if f"{f.stem}-audio{f.suffix}" not in whole]
    held = cut.files_held(job)
    sizes = {n for n, _ in held}
    return sorted((f for f in here if f.stat().st_size not in sizes or (f.stat().st_size, fp.file_sha1(f)) not in held),
                  key=lambda f: f.stat().st_mtime, reverse=True)


def _png_graph(f: Path) -> str | None:
    with open(f, "rb") as fh:
        if fh.read(8) != b"\x89PNG\r\n\x1a\n":
            return None
        while len(head := fh.read(8)) == 8:
            size, kind = struct.unpack(">I4s", head)
            if kind == b"IDAT":
                return None
            data = fh.read(size)
            fh.read(4)
            if kind == b"tEXt" and data.startswith(b"prompt\0"):
                return data[7:].decode("latin-1")
    return None


def _video_graph(f: Path) -> str | None:
    tool = os.environ.get("FILM_FFPROBE") or shutil.which("ffprobe")
    if not tool:
        return None
    r = subprocess.run([*([sys.executable] if tool.endswith(".py") else []), tool, "-v", "error", "-show_entries", "format_tags=prompt", "-of", "json", str(f)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, creationflags=NO_WINDOW)
    return ((json.loads(r.stdout or "{}").get("format") or {}).get("tags") or {}).get("prompt")


def graph_of(f: Path) -> dict | None:
    """The graph ComfyUI ran for this video: from the file, or from the two it writes beside one with sound."""
    stem = f.stem.removesuffix("-audio")
    for look, at in ((_video_graph, f), (_png_graph, f.with_name(f"{stem}.png")), (_video_graph, f.with_name(f"{stem}{f.suffix}"))):
        try:
            got = look(at) if at.is_file() else None
            for _ in range(2):  # a video's is written as text in text
                got = json.loads(got) if isinstance(got, str) else got
        except (OSError, ValueError, subprocess.TimeoutExpired, struct.error):
            continue
        if isinstance(got, dict) and got and all(isinstance(n, dict) and isinstance(n.get("inputs"), dict) for n in got.values()):
            return got
    return None


def used(graph: dict) -> dict:
    """{prompt, seed, steps, size, frames, loras} of an H3 graph; what is wired in rather than typed is left out."""
    def typed(kinds, name):
        return next((n["inputs"][name] for n in graph.values() if n.get("class_type") in kinds
                     and isinstance(n["inputs"].get(name), (str, int, float))), None)
    w, h = typed(PROMPT_NODES, "width"), typed(PROMPT_NODES, "height")
    return {"prompt": typed(PROMPT_NODES, "prompt"), "seed": typed(("RandomNoise",), "noise_seed"), "steps": typed(("BasicScheduler",), "steps"),
            "size": f"{w}x{h}" if w and h else None, "frames": typed(PROMPT_NODES, "length"),
            "loras": [f"{str(n['inputs'].get('lora_name')).replace(chr(92), '/').rsplit('/', 1)[-1]} {n['inputs'].get('strength_model')}"
                      for n in graph.values() if n.get("class_type") == "LoraLoaderModelOnly"]}


def said(u: dict, h3: dict) -> str:
    """What a video made by hand was made with, and what of it is not as the job says."""
    def row(label, now_, was):
        return "" if now_ is None else f"{label} {now_}" + (f" (the run says {was})" if was is not None and str(was) != str(now_) else "")
    rows = [row("seed", u["seed"], None), row("steps", u["steps"], h3.get("steps")),
            row("size", u["size"], f"{h3['width']}x{h3['height']}" if h3.get("width") else None),
            row("frames", u["frames"], h3.get("frames")), f"LoRAs {', '.join(u['loras'])}" if u["loras"] else ""]
    return "; ".join(x for x in rows if x)


def is_video(f: Path) -> bool:
    """Whether ffprobe finds a picture track in it; True when there is no ffprobe to ask."""
    tool = os.environ.get("FILM_FFPROBE") or shutil.which("ffprobe")
    if not tool:
        return True
    try:
        r = subprocess.run([*([sys.executable] if tool.endswith(".py") else []), tool, "-v", "error", "-show_entries",
                            "stream=codec_type", "-of", "json", str(f)], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60, creationflags=NO_WINDOW)
        return any(s.get("codec_type") == "video" for s in json.loads(r.stdout or "{}").get("streams") or [])
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return True


def bring(L, sc: dict, job: dict, a) -> dict:
    """A video as the job's next take: one made with its workflow, or with a.own the director's own file, for any job, whatever made it."""
    src = Path(a.file)
    if src.suffix.lower() not in VIDEO:
        raise fp.UserError(f"a take is a video file ({', '.join(VIDEO)})")
    if not src.is_file():
        raise fp.UserError("that video is not there any more")
    if not is_video(src):
        raise fp.UserError("that file does not read as a video")
    if a.own and a.usd is not None and not (math.isfinite(a.usd) and 0 <= a.usd < 100000):
        raise fp.UserError("what it cost is a number of dollars from 0 up")
    if not a.own and targets.job_target(job) != "h3":
        raise fp.UserError("this run is not on H3: set its model to H3 first")
    sha = fp.file_sha1(src)
    if twin := cut.take_of_file(job, sha):
        if a.move:  # a second copy of what the take holds
            src.unlink(missing_ok=True)
        raise fp.UserError(f"that video is Take {twin['n']} of this run already")
    if a.own:
        return bring_own(L, job, src, a)
    # one dropped as a file is often still in ComfyUI's folder, where the graph it came from lies beside it
    there = next((f for f in made_there(L, job, a.output) if f.stat().st_size == src.stat().st_size and fp.file_sha1(f) == sha), src)
    graph = graph_of(there)
    pkg, _ = targets.compile(L, sc, job)
    u = used(graph) if graph else None
    jdir = L.dir / "jobs" / job["id"]
    jdir.mkdir(parents=True, exist_ok=True)
    to = h3_run.next_take_path(jdir, job).with_suffix(src.suffix.lower())
    words = to.with_name(f"{to.stem}_prompt.txt")
    files.copy_new(src, to)
    try:
        take, _ = fp.add_take(job, to, L, usd=0, route=h3_run.ROUTE)
        own = pkg.get("prompt") or {}
        text = fp.files_.text(fp.files_.named(L.dir, own["path"]), data=L.data).strip() if own.get("path") and fp.abs_path(L, own["path"]).is_file() else None
        changed = u["prompt"].strip() if u and u["prompt"] and u["prompt"].strip() != text else None
        mw = {**fp.package_facts(pkg), "shots": fp.shots_made(L, job), "by_hand": True}
        if changed or not u:  # its words are not a version of the job's, or are not known
            mw["prompt"] = None
        if changed:
            files.swap_in(words, files.as_text(changed + "\n"))
            mw["own_prompt"] = fp.store_path(L, words)
        take["made_with"] = mw
        facts = said(u, pkg.get("h3") or {}) if u else "what it was made with is not in the file"
        fp.add_note(take, f"made by hand in ComfyUI: {facts}" + (f"; its prompt was changed there, {words.name}" if changed else ""),
                    None, "claude")
        L.save(f"take {job['id']}/{take['n']} added, made by hand in ComfyUI (pending): {take['path']}")
    except BaseException:
        for f in (to, words):
            f.unlink(missing_ok=True)
        raise
    if a.move:
        src.unlink(missing_ok=True)
    print(f"take {job['id']}/{take['n']} registered (pending): {take['path']}")
    return {"take": take["n"], "prompt": changed, "known": bool(u)}


def bring_own(L, job: dict, src: Path, a) -> dict:
    jdir = L.dir / "jobs" / job["id"]
    jdir.mkdir(parents=True, exist_ok=True)
    to = h3_run.next_take_path(jdir, job).with_suffix(src.suffix.lower())
    files.copy_new(src, to)
    try:
        take, _ = fp.add_take(job, to, L, usd=a.usd or 0, route=fp.OWN)
        fp.add_note(take, f"the director's own video, {src.name}", None, "claude")
        L.save(f"take {job['id']}/{take['n']} added, the director's own video (pending): {take['path']}" + (f", {fp.money(a.usd)}" if a.usd else ""))
    except BaseException:
        to.unlink(missing_ok=True)
        raise
    if a.move:
        src.unlink(missing_ok=True)
    print(f"take {job['id']}/{take['n']} registered (pending): {take['path']}")
    return {"take": take["n"], "prompt": None, "known": False}


# --------------------------------------------------------------------------- the command
def run(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="comfy_hand.py", description="An H3 job rendered by hand in ComfyUI.", allow_abbrev=False)
    ap.add_argument("job_dir")
    ap.add_argument("act", choices=("export", "found", "bring"))
    ap.add_argument("file", nargs="?")
    ap.add_argument("--move", action="store_true", help="bring: the file given goes, once its copy is the take")
    ap.add_argument("--own", action="store_true", help="bring: the director's own file, for a job of any model; nothing of the job made it")
    ap.add_argument("--usd", type=float, help="bring --own: what the director says it cost")
    ap.add_argument("--h3-studio", default=os.environ.get("FILM_H3_STUDIO") or str(fp.COMFY_HOME / targets.H3_STUDIO))
    ap.add_argument("--comfy", default=os.environ.get("COMFY_URL") or h3_run.DEFAULT_COMFY)
    ap.add_argument("--output", type=Path, default=fp.COMFY_HOME / "output")
    a = ap.parse_args(argv)
    if a.act != "found" and "FILM_DESK_PANEL" in os.environ:
        print(h3_run.PANEL_REFUSAL)
        return 1
    if (a.act == "bring") != bool(a.file):
        raise fp.UserError("bring takes the video's file; export and found take none")
    job_dir = Path(a.job_dir).resolve()
    L, job, sc = fp.job_ledger(job_dir)
    if job is None:
        raise fp.UserError(f"there is no job {job_dir.name} here")
    if a.act == "bring":
        with fp.ledger_lock(L.dir):
            L, job, sc = fp.job_ledger(job_dir)  # again, now that nothing else writes it
            facts = bring(L, sc, job, a)
    elif a.act == "export":
        facts = export(L, sc, job, a)
    else:
        facts = {"videos": [{"path": str(f), "name": f.name, "bytes": f.stat().st_size, "at": f.stat().st_mtime}
                            for f in made_there(L, job, a.output)]}
    print("facts: " + json.dumps(facts, ensure_ascii=False))
    return 0


def main(argv=None) -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    try:
        return run(argv)
    except (fp.UserError, base.UserError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except fp.LedgerError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
