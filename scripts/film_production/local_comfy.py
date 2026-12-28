"""ComfyUI as this PC's own renderer: what the free pictures and takes ask of it (h3_render.py, render_recipes.py, still_run.py,
draft_set.py). Any ComfyUI will do. Nothing here knows its folder, its port or how its model files are filed: a file is found
by its name in the lists ComfyUI itself gives, and what it made is fetched over its own address.

The way out is core/comfy.py's. Stdlib only."""
from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import uuid
from pathlib import Path

from film_production.core import comfy

CLOSED_S = 60  # how long it may give no answer at all before it counts as closed
LOST_LOOKS = 3  # it answers, and has the job neither in its queue nor in its history


class G:
    """A graph as ComfyUI takes one: nodes by number, a wire as [node, output]."""

    def __init__(self):
        self.nodes: dict[str, dict] = {}

    def add(self, class_type: str, title: str, **inputs) -> str:
        nid = str(len(self.nodes) + 1)
        self.nodes[nid] = {"class_type": class_type, "inputs": inputs, "_meta": {"title": title}}
        return nid

    @staticmethod
    def out(nid: str, slot: int = 0) -> list:
        return [nid, slot]


def file_name(path) -> str:
    return str(path or "").replace("\\", "/").rsplit("/", 1)[-1]


def offered(options, wanted: str) -> str | None:
    """`wanted` as this ComfyUI lists it: the same path whichever way its slashes lean, else the one file of that name in any
    folder; None when it is not there, or when two folders hold one of that name."""
    if wanted in options:
        return wanted
    slashed = str(wanted).replace("\\", "/")
    for x in options:
        if str(x).replace("\\", "/") == slashed:
            return x
    named = [x for x in options if file_name(x) == file_name(wanted)]
    return named[0] if len(named) == 1 else None


_WEIGHT = re.compile(r"_(?:fp\d+|bf\d+|int\d+|nvfp\d+|w\da\d)(?:_[a-z]+)*$", re.I)


def model_name(path) -> str:
    """A model file's name without how its weights are kept: krea2_turbo_fp8_scaled and krea2_turbo_int8_convrot are one model."""
    return _WEIGHT.sub("", file_name(path).rsplit(".", 1)[0]).lower()


def same_model(options, wanted: str) -> str | None:
    """`wanted` as this ComfyUI lists it, else the same model with its weights kept another way."""
    return offered(options, wanted) or next((x for x in options if model_name(x) == model_name(wanted)), None)


class Comfy:
    def __init__(self, url: str):
        self.at = comfy.Comfy(url)
        self.url, self.client_id, self._kinds = self.at.url, "barsheet", {}

    # ---- asking
    def _get(self, path: str, timeout: float = 30):
        with self.at._ask(path, wait_s=timeout) as r:
            return json.loads(r.read())

    def _post(self, path: str, payload: dict, timeout: float = 60) -> dict:
        try:
            with self.at._ask(path, json.dumps(payload).encode(), "application/json", timeout) as r:
                body = r.read()
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"ComfyUI {path} -> {e.code}: {e.read().decode('utf-8', 'replace')[:3000]}") from None
        return json.loads(body) if body.strip() else {}

    def alive(self) -> bool:
        try:
            self._get("/queue", 5)
            return True
        except (OSError, ValueError, comfy.http.client.HTTPException):
            return False

    # ---- what it has
    def kind(self, class_type: str) -> dict | None:
        """What a node takes and gives; None when this ComfyUI has no such node."""
        if class_type not in self._kinds:
            self._kinds[class_type] = self._get(f"/object_info/{class_type}").get(class_type)
        return self._kinds[class_type]

    def options(self, class_type: str, name: str) -> list:
        """What a node offers to choose from for one of its inputs, [] when it has none."""
        rows = (self.kind(class_type) or {}).get("input") or {}
        d = {**(rows.get("required") or {}), **(rows.get("optional") or {})}.get(name)
        if not d:
            return []
        if isinstance(d[0], list):
            return d[0]
        return (d[1].get("options") or []) if len(d) > 1 and isinstance(d[1], dict) else []

    # ---- a job
    def upload(self, path, name: str | None = None) -> str:
        """A file into ComfyUI's input folder; the name a Load node takes. Named by what it holds, so nothing of the world's
        names goes along and the same file is kept once."""
        data = Path(path).read_bytes()
        return self.at.upload(name or self.kept_as(path, data), data)

    @staticmethod
    def kept_as(path, data: bytes) -> str:
        return f"barsheet_{hashlib.sha1(data).hexdigest()[:16]}{Path(path).suffix.lower()}"

    def free(self) -> None:
        """What it still holds of earlier jobs, let go: a large video model needs the room."""
        try:
            self._post("/free", {"unload_models": True, "free_memory": True}, 120)
        except (OSError, RuntimeError, ValueError):
            print("ComfyUI did not free its memory first; going on")

    def queue(self, graph: dict, pid: str | None = None) -> str:
        """The job's id. pid: the one it is asked to use (an older ComfyUI gives its own)."""
        got = self._post("/prompt", {"prompt": graph, "client_id": self.client_id, "prompt_id": pid or str(uuid.uuid4())})
        if not isinstance(got.get("prompt_id"), str):
            raise RuntimeError(f"ComfyUI did not take the job: {json.dumps(got)[:3000]}")
        return got["prompt_id"]

    def wait(self, pid: str, timeout: float = 3600, poll: float = 2.0, label: str = "") -> dict:
        """ComfyUI's record of this job once it has ended. RuntimeError: it failed there, with ComfyUI's own reason, or ComfyUI
        was closed or has the job no more; TimeoutError: it took too long, and was taken out."""
        began, shut, lost = time.monotonic(), None, 0
        while True:
            try:
                held = any(row[1] == pid for row in self.at.waiting())
                entry = self._get(f"/history/{pid}").get(pid)  # after the queue: a job that just ended is in one of the two
                shut, lost = None, 0 if held or entry else lost + 1
            except (OSError, ValueError, comfy.Unreachable, comfy.http.client.HTTPException):
                entry = None
                if self.alive():  # only too busy to answer that
                    shut = None
                else:
                    shut = shut or time.monotonic()
                    if time.monotonic() - shut > CLOSED_S:
                        raise RuntimeError(f"{label}: ComfyUI was closed while it worked") from None
            if lost >= LOST_LOOKS:
                raise RuntimeError(f"{label}: ComfyUI no longer has this job: it was restarted, or the job was taken out there")
            if entry:
                if (entry.get("status") or {}).get("status_str") == "error":
                    raise RuntimeError(f"{label}: ComfyUI ended the job: {why(entry)}")
                return entry
            if time.monotonic() - began > timeout:
                try:
                    self.at.take_out(pid)
                except comfy.Unreachable:
                    print(f"{label}: ComfyUI did not take the stop")
                raise TimeoutError(f"{label}: not done after {timeout:.0f} s, so the job was taken out of ComfyUI")
            time.sleep(poll)

    @staticmethod
    def output_files(entry: dict, node: str | None = None) -> list[dict]:
        """The files a node saved, or every node: {filename, subfolder, type}."""
        outs = entry.get("outputs") or {}
        return [f for n in ([node] if node else outs) for rows in (outs.get(n) or {}).values() if isinstance(rows, list)
                for f in rows if isinstance(f, dict) and "filename" in f]

    @staticmethod
    def output_text(entry: dict, node: str) -> str | None:
        rows = ((entry.get("outputs") or {}).get(node) or {}).get("text")
        return str(rows[0]) if isinstance(rows, list) and rows else None

    def fetch(self, file: dict, dest: Path) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.at.fetch(file, dest)
        except comfy.Unreachable as e:
            raise OSError(str(e)) from None
        return dest


def why(entry: dict) -> str:
    """ComfyUI's own reason for a job that failed."""
    said = {m[0]: m[1] for m in (entry.get("status") or {}).get("messages") or [] if isinstance(m, list) and len(m) > 1 and isinstance(m[1], dict)}
    if e := said.get("execution_error"):
        return re.sub(r"\s+", " ", f"{e.get('node_type')}: {e.get('exception_type')}: {e.get('exception_message')}")[:1500]
    return "it was stopped there" if "execution_interrupted" in said else "it names no reason"
