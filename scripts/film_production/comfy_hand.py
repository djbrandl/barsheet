"""An H3 job rendered by hand: its graph taken into ComfyUI to change and run there, and the video brought back as a take.

    python scripts/film_production/comfy_hand.py <job folder> export          # its pictures and a workflow into ComfyUI
    python scripts/film_production/comfy_hand.py <job folder> workflow FILE   # the same workflow into FILE alone, nothing into ComfyUI
    python scripts/film_production/comfy_hand.py <job folder> found           # the videos that workflow made, not brought in yet
    python scripts/film_production/comfy_hand.py <job folder> bring FILE [--move]   # a video as the job's next take
    add --comfy URL (env COMFY_URL), --output DIR (ComfyUI's output folder)

export builds the graph h3_render.py itself would send for the job's package.json (its own code builds it; nothing is
queued), uploads the files it names into ComfyUI's input folder, lays the graph out as a canvas and adds it to ComfyUI's
workflow list under barsheet/<world>/, never over one that is there. The clip is saved under output/barsheet/<world>/<job>/.

workflow reads from ComfyUI which nodes and models it has, and sends it nothing: its note lists the files the workflow loads, which
export would have put there.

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
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from film_production import fp, h3_render, h3_run, targets  # noqa: E402
from film_production.core import base, comfy as comfy_, cut, files, names, settings  # noqa: E402
from film_production.local_comfy import Comfy  # noqa: E402

FOLDER = "barsheet"  # in ComfyUI's workflow list and in its output folder
VIDEO = (".mp4", ".mov", ".webm", ".m4v")
NOTE_TITLE = "From barsheet"
NO_ANSWER = "ComfyUI does not answer. Start it, then press again"
ODD_ANSWER = "ComfyUI is running but did not answer what the workflow needs. Check that it is the ComfyUI with the H3 nodes"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PROMPT_NODES = ("MiniMaxH3ReferenceToVideo", "MiniMaxH3ImageToVideo")
LINKS = {"MODEL", "CLIP", "VAE", "CONDITIONING", "LATENT", "IMAGE", "MASK", "AUDIO", "VIDEO", "NOISE", "GUIDER", "SAMPLER",
         "SIGMAS", "*"}  # what comes over a wire; every other plain type is a field of its node

# --------------------------------------------------------------------------- the graph as a canvas
def _spec(offers: dict, kind: str) -> dict:
    if not isinstance(offers.get(kind), dict):
        raise fp.UserError(f"this ComfyUI has no node {kind}, which H3 renders with")
    return offers[kind]


def _choices(name: str, row: list, given: dict) -> list:
    """The fields of a choice that brings fields of its own, in the order the page keeps them: what is chosen, then each field of it."""
    options = row[1].get("options") or []
    value = given.get(name, options[0]["key"] if options else None)
    out, of = [value], next((x["inputs"] for x in options if x["key"] == value), {})
    for part in ("required", "optional"):
        for k, inner in (of.get(part) or {}).items():
            out += _choices(f"{name}.{k}", inner, given) if inner[0] == "COMFY_DYNAMICCOMBO_V3" else [given.get(f"{name}.{k}", inner[1].get("default"))]
    return out


def _node(nid: str, n: dict, spec: dict) -> tuple[dict, list]:
    """A node of a canvas, and the wires into it: [(place among its inputs, from node, its output)]."""
    given, slots, values, wires = n["inputs"], [], [], []
    for part in ("required", "optional"):
        rows = (spec.get("input") or {}).get(part) or {}
        for name in (spec.get("input_order") or {}).get(part) or rows:
            if name not in rows:
                continue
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
            elif kind == "COMFY_DYNAMICCOMBO_V3":
                values += _choices(name, rows[name], given)
            elif isinstance(given.get(name), list) or (isinstance(kind, str) and kind in LINKS):
                if isinstance(given.get(name), list):
                    wires.append((len(slots), *given[name]))
                slots.append({"name": name, "type": kind, **free, "link": None})
            else:
                first = kind[0] if isinstance(kind, list) and kind else (more.get("options") or [None])[0]
                values.append(given.get(name, more.get("default", first)))
                if more.get("control_after_generate"):
                    values.append("fixed")
                if more.get("image_upload") or more.get("video_upload") or more.get("audio_upload"):
                    values.append(None if more.get("audio_upload") else "image")
    tall = any(len(str(v)) > 200 for v in values)
    size = [520 if tall else 340, 60 + 24 * (len(slots) + len(values)) + (420 if tall else 0) + (260 if n["class_type"] == "LoadImage" else 0)]
    return {"id": int(nid), "type": n["class_type"], "pos": [0, 0], "size": size, "flags": {}, "order": 0, "mode": 0,
            "inputs": slots, "outputs": [{"name": label, "type": kind, "links": []} for kind, label in
                                         zip(spec.get("output") or [], spec.get("output_name") or spec.get("output") or [])],
            "title": n.get("_meta", {}).get("title") or n["class_type"], "properties": {"Node name for S&R": n["class_type"]},
            "widgets_values": values}, wires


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


class Unsent(Comfy):
    """A ComfyUI that is read and given nothing: a file has the name it would be kept by. files: {that name: the file}."""

    def __init__(self, url: str):
        super().__init__(url)
        self.files: dict[str, Path] = {}

    def upload(self, path, name: str | None = None) -> str:
        name = name or self.kept_as(path, Path(path).read_bytes())
        self.files[name] = Path(path)
        return name


def build(args: list[str], c: Comfy) -> tuple[dict, str]:
    """(the graph, the id of the node that saves the clip) as h3_render.py makes it for this job; its files are uploaded on the way."""
    try:
        nodes, save, _ = h3_render.video_graph(c, h3_render.arguments().parse_args(["video", *args, "--out", "-"]), whole=False)
    except h3_render.Refused as e:
        raise fp.UserError(str(e))
    except (OSError, ValueError, RuntimeError) as e:
        print(f"ComfyUI's own words: {type(e).__name__} {e}", file=sys.stderr)
        raise fp.UserError("ComfyUI did not take this take's pictures or did not say what it has")
    return nodes, save


def drawing(L, sc: dict, job: dict, a, args: list[str], c: Comfy) -> tuple[dict, str, str]:
    """(the canvas of what the desk would run, what the job is called, what its scene is). c: where its files go."""
    if not h3_run.comfy_state(a.comfy)["reachable"]:
        raise fp.UserError(NO_ANSWER)
    try:
        offers = comfy_.Comfy(a.comfy).offers()
    except comfy_.Unreachable as e:
        print(f"ComfyUI's own words: {e}", file=sys.stderr)
        raise fp.UserError(ODD_ANSWER if isinstance(e, comfy_.Odd) else NO_ANSWER) from None
    nodes, save = build(args, c)
    nodes[save]["inputs"]["filename_prefix"] = f"{place(L, job)}/clip"
    book = names.book(L.data)
    run, scene = names.call(book, f"job:{job['id']}"), names.call(book, f"scene:{sc['id']}")
    words = (f"**{run}**\n\n{scene}, in {L.data.get('title') or L.dir.name}\n\nThis is what the desk would run. Change what you like "
             "and press Run. The seed is fixed: change it, or set it to randomize, for another version.\n\nThen, on the take's page in "
             "barsheet, press **In ComfyUI** again: the videos made here are listed there, to bring in as versions.")
    if isinstance(c, Unsent) and c.files:
        words += "\n\nCopy these files into ComfyUI's input folder first, under the names it loads:\n\n" \
            + "\n".join(f"- {name}: {fp.store_path(L, f)}" for name, f in c.files.items())
    return canvas(nodes, offers, words), run, scene


def workflow(L, sc: dict, job: dict, a) -> dict:
    """The workflow export makes, of the job as it stands, into the file a.file alone: nothing goes into ComfyUI or the world, and nothing
    is queued."""
    if targets.job_target(job) != "h3":
        raise fp.UserError("This take is not on H3, and only an H3 take has a ComfyUI workflow")
    if targets.settings_view(L, job)["h3"]["chain"]:
        raise fp.UserError("This take is a chain of parts, which only the desk can generate: there is no one workflow of it")
    if not fp.has_words(job):
        raise fp.UserError("This take has no prompt yet")
    pkg, problems = targets.compile(L, sc, job)
    if problems:
        raise fp.UserError(targets.plain(L, problems[0]))
    with tempfile.TemporaryDirectory(prefix="barsheet_hand_") as tmp:
        drawn, _, _ = drawing(L, sc, job, a, targets.args_in_words(L, job, pkg["h3"]["args"], Path(tmp)), Unsent(a.comfy))
    files.swap_in(Path(a.file), files.as_json(drawn))
    return {"bytes": Path(a.file).stat().st_size}


def export(L, sc: dict, job: dict, a) -> dict:
    pkg = package(L, sc, job)
    if (pkg.get("continuity") or {}).get("mode") == "chain":
        raise fp.UserError("this take is a chain of parts, which only the desk can generate: a take in one part can be taken into ComfyUI")
    c = comfy_.Comfy(a.comfy)
    drawn, run, scene = drawing(L, sc, job, a, targets.args_in_words(L, job, pkg["h3"]["args"]), Comfy(a.comfy))
    folder, stem = f"{FOLDER}/{plain(L.data.get('title') or L.dir.name)}", plain(f"{scene.split('. ')[0]}, {run}")
    for n in range(1, 1000):
        name = stem if n == 1 else f"{stem} ({n})"
        if c.save_workflow(f"{folder}/{name}", drawn):
            print(f"workflow: {folder}/{name}")
            return {"folder": folder.split("/"), "name": name, "pictures": sum(n["type"] == "LoadImage" for n in drawn["nodes"])}
    raise fp.UserError("ComfyUI's list is full of this take's workflows: remove some there")


def package(L, sc: dict, job: dict) -> dict:
    """The job as it is now, compiled for H3; refused with its first problem."""
    if targets.job_target(job) != "h3":
        raise fp.UserError("this take is not on H3: set its model to H3 first")
    pkg, problems = targets.compile(L, sc, job)
    if problems:
        raise fp.UserError(targets.plain(L, problems[0]))
    ok, line = fp.run_gate(L.dir / "jobs" / job["id"])
    if not ok:
        raise fp.UserError(line)
    return pkg


# --------------------------------------------------------------------------- back
def made_there(L, job: dict, output: Path | None) -> list[Path]:
    """The videos this job's workflow saved, newest first, without those that are its takes already. A clip with sound is
    written twice, once without it: that one is left out."""
    folder = output / place(L, job) if output else None
    if folder is None or not folder.is_dir():
        return []
    here = [f for f in folder.iterdir() if f.suffix.lower() in VIDEO and f.is_file()]
    whole = {f.name for f in here}
    here = [f for f in here if f"{f.stem}-audio{f.suffix}" not in whole]
    held = cut.files_held(job)
    sizes = {n for n, _ in held}
    return sorted((f for f in here if f.stat().st_size not in sizes or (f.stat().st_size, fp.file_sha1(f)) not in held),
                  key=lambda f: f.stat().st_mtime, reverse=True)


def from_comfy(L, job: dict, url: str, to: Path, name: str | None = None) -> list[dict]:
    """The same, of what ComfyUI itself remembers having made since it started, for when its folder is not known: {name, bytes, at}, or with
    `name` that one alone, fetched into `to`: {name, bytes, at, path}."""
    c, rows = Comfy(url), {}
    try:
        jobs = c._get("/history", 60)
    except (OSError, ValueError, comfy_.http.client.HTTPException):
        raise fp.UserError("ComfyUI does not answer, so the videos made there cannot be listed: start it, or drop the video in") from None
    for entry in jobs.values() if isinstance(jobs, dict) else ():
        ends = [m[1].get("timestamp") for m in (entry.get("status") or {}).get("messages") or [] if len(m) > 1 and isinstance(m[1], dict)]
        for f in c.output_files(entry):
            if str(f.get("subfolder") or "").replace("\\", "/") == place(L, job) and Path(f["filename"]).suffix.lower() in VIDEO \
                    and name in (None, f["filename"]):
                rows[f["filename"]] = (f, max((x for x in ends if isinstance(x, (int, float))), default=0) / 1000)
    held = cut.files_held(job)
    sizes, out = {n for n, _ in held}, []
    for f, at in rows.values():
        size, copy = c.at.size(f), to / Path(f["filename"]).name
        if size is None:
            continue
        if name or size in sizes:
            c.fetch(f, copy)
            if (size, fp.file_sha1(copy)) in held:
                continue
        out.append({"name": f["filename"], "bytes": size, "at": at, **({"path": str(copy)} if name else {})})
    return sorted(out, key=lambda x: x["at"], reverse=True)


def found(L, job: dict, a) -> list[dict]:
    if a.output:
        return [{"name": f.name, "bytes": f.stat().st_size, "at": f.stat().st_mtime} for f in made_there(L, job, a.output)]
    with tempfile.TemporaryDirectory(prefix="barsheet_hand_") as tmp:
        return from_comfy(L, job, a.comfy, Path(tmp))


def bring_made(L, sc: dict, job: dict, a) -> dict:
    """bring, for one of found by its name."""
    with tempfile.TemporaryDirectory(prefix="barsheet_hand_") as tmp:
        rows = [str(f) for f in made_there(L, job, a.output)] if a.output else [x["path"] for x in from_comfy(L, job, a.comfy, Path(tmp), a.made)]
        a.file = next((x for x in rows if Path(x).name == a.made), None)
        if a.file is None:
            raise fp.UserError("that video is not there any more, or is a version already")
        return bring(L, sc, job, a)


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
        return "" if now_ is None else f"{label} {now_}" + (f" (the take says {was})" if was is not None and str(was) != str(now_) else "")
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
    if job.get("archived"):
        raise fp.refusal(fp.ARCHIVED_FIRST)
    src = Path(a.file)
    if src.suffix.lower() not in VIDEO:
        raise fp.UserError(f"a version is a video file ({', '.join(VIDEO)})")
    if not src.is_file():
        raise fp.UserError("that video is not there any more")
    if not is_video(src):
        raise fp.UserError("that file does not read as a video")
    if a.own and a.usd is not None and not (math.isfinite(a.usd) and 0 <= a.usd < 100000):
        raise fp.UserError("what it cost is a number of dollars from 0 up")
    if not a.own and targets.job_target(job) != "h3":
        raise fp.UserError("this take is not on H3: set its model to H3 first")
    sha = fp.file_sha1(src)
    if twin := cut.take_of_file(job, sha):
        if a.move:  # a second copy of what the take holds
            src.unlink(missing_ok=True)
        raise fp.UserError(f"that video is Version {twin['n']} of this take already")
    if a.own:
        return bring_own(L, job, src, a)
    # one dropped as a file is often still in ComfyUI's folder, where the graph it came from lies beside it
    there = next((f for f in made_there(L, job, a.output) if f.stat().st_size == src.stat().st_size and fp.file_sha1(f) == sha), src)
    graph = graph_of(there)
    pkg, _ = targets.compile(L, sc, job)
    u = used(graph) if graph else None
    carries = (pkg.get("continuity") or {}).get("carries")  # its graph holds the words and the frames as they are sent
    jdir = L.dir / "jobs" / job["id"]
    jdir.mkdir(parents=True, exist_ok=True)
    to = h3_run.next_take_path(jdir, job).with_suffix(src.suffix.lower())
    words = to.with_name(f"{to.stem}_prompt.txt")
    files.copy_new(src, to)
    try:
        take, _ = fp.add_take(job, to, L, usd=0, route=h3_run.ROUTE)
        own = pkg.get("prompt") or {}
        text = fp.files_.text(fp.files_.named(L.dir, own["path"]), data=L.data).strip() if own.get("path") and fp.abs_path(L, own["path"]).is_file() else None
        if text is not None and carries:
            text = h3_render.carried_words(text).strip()
        changed = u["prompt"].strip() if u and u["prompt"] and u["prompt"].strip() != text else None
        mw = {**fp.package_facts(pkg), "shots": fp.shots_made(L, job), "by_hand": True}
        if changed or not u:  # its words are not a version of the job's, or are not known
            mw["prompt"] = None
        if changed:
            files.swap_in(words, files.as_text(changed + "\n"))
            mw["own_prompt"] = fp.store_path(L, words)
        take["made_with"] = mw
        facts = said(u, {**(pkg.get("h3") or {}), **({"frames": carries["sampled"]} if carries else {})}) if u else "what it was made with is not in the file"
        fp.add_note(take, f"made by hand in ComfyUI: {facts}" + (f"; its prompt was changed there, {words.name}" if changed else ""),
                    None, fp.writer())
        L.save(f"take {job['id']}/{take['n']} added, made by hand in ComfyUI (pending): {take['path']}")
    except BaseException:
        for f in (to, words):
            f.unlink(missing_ok=True)
        raise
    if a.move:
        src.unlink(missing_ok=True)
    print(f"version {job['id']}/{take['n']} registered (pending): {take['path']}")
    return {"take": take["n"], "prompt": changed, "known": bool(u)}


def bring_own(L, job: dict, src: Path, a) -> dict:
    jdir = L.dir / "jobs" / job["id"]
    jdir.mkdir(parents=True, exist_ok=True)
    to = h3_run.next_take_path(jdir, job).with_suffix(src.suffix.lower())
    files.copy_new(src, to)
    try:
        take, _ = fp.add_take(job, to, L, usd=a.usd or 0, route=fp.OWN)
        fp.add_note(take, f"the director's own video, {src.name}", None, fp.writer())
        L.save(f"take {job['id']}/{take['n']} added, the director's own video (pending): {take['path']}" + (f", {fp.money(a.usd)}" if a.usd else ""))
    except BaseException:
        to.unlink(missing_ok=True)
        raise
    if a.move:
        src.unlink(missing_ok=True)
    print(f"version {job['id']}/{take['n']} registered (pending): {take['path']}")
    return {"take": take["n"], "prompt": None, "known": False}


# --------------------------------------------------------------------------- the command
def run(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="comfy_hand.py", description="An H3 take rendered by hand in ComfyUI.", allow_abbrev=False)
    ap.add_argument("job_dir")
    ap.add_argument("act", choices=("export", "workflow", "found", "bring"))
    ap.add_argument("file", nargs="?")
    ap.add_argument("--move", action="store_true", help="bring: the file given goes, once its copy is the version")
    ap.add_argument("--own", action="store_true", help="bring: the director's own file, for a take of any model; nothing of the take made it")
    ap.add_argument("--usd", type=float, help="bring --own: what the director says it cost")
    ap.add_argument("--comfy", default=settings.comfy_url())
    ap.add_argument("--made", metavar="NAME", help="bring: one of found, in place of a file")
    home = settings.comfy_home()
    ap.add_argument("--output", type=Path, default=home / "output" if home else None, help="ComfyUI's output folder; without it ComfyUI is asked")
    a = ap.parse_args(argv)
    if a.act != "found" and "FILM_DESK_PANEL" in os.environ:
        print(h3_run.PANEL_REFUSAL)
        return 1
    if (a.act in ("bring", "workflow")) != bool(a.file or a.made) or a.act == "workflow" and not a.file:
        raise fp.UserError("bring takes the video's file, or --made and its name; workflow the file to write; export and found take none")
    job_dir = Path(a.job_dir).resolve()
    L, job, sc = fp.job_ledger(job_dir)
    if job is None:
        raise fp.UserError(f"there is no take {job_dir.name} here")
    if a.act == "bring":
        with fp.ledger_lock(L.dir):
            L, job, sc = fp.job_ledger(job_dir)  # again, now that nothing else writes it
            facts = (bring_made if a.made else bring)(L, sc, job, a)
    elif a.act == "export":
        facts = export(L, sc, job, a)
    elif a.act == "workflow":
        facts = workflow(L, sc, job, a)
    else:
        facts = {"videos": found(L, job, a)}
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
