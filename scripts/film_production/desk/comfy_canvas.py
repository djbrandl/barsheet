"""What ComfyUI holds from the director's canvas, as facts, for the press that starts a local render.

ComfyUI keeps the results of the last job it ran, whoever sent it. A render sent by the desk therefore replaces what a
run on the canvas left there: the next run on that canvas starts from the beginning. Two reads, never a write: GET /queue
(h3_run's own) and GET /history for the newest job. Stdlib only.
"""
from __future__ import annotations

import http.client
import importlib
import json
import os
import urllib.request
from datetime import datetime

WAIT_S = 5
NOT_A_CANVAS = ("longtake",)  # the long-take runner sends its workflow along, as a canvas does


def address(paid) -> str:
    """The ComfyUI a local render of this desk goes to."""
    return paid.comfy or os.environ.get("COMFY_URL") or importlib.import_module("h3_run").DEFAULT_COMFY


def newest(url: str) -> dict | None:
    """The newest job ComfyUI remembers: {id, canvas, at (epoch seconds or None)}; None when it remembers none. Raises
    when it cannot be read."""
    with urllib.request.urlopen(url.rstrip("/") + "/history?max_items=1", timeout=WAIT_S) as r:
        jobs = json.loads(r.read().decode("utf-8"))
    if not isinstance(jobs, dict):
        raise ValueError("ComfyUI's history is not an object")
    if not jobs:
        return None
    ident, job = list(jobs.items())[-1]
    sent = job["prompt"][3]  # [number, id, graph, extra_data, outputs]
    canvas = (isinstance(sent.get("extra_pnginfo"), dict) and "workflow" in sent["extra_pnginfo"]
              and sent.get("client_id") not in NOT_A_CANVAS)
    at = None
    for said in ((job.get("status") or {}).get("messages") or []):
        ms = said[1].get("timestamp") if isinstance(said, list) and len(said) > 1 and isinstance(said[1], dict) else None
        if isinstance(ms, (int, float)) and not isinstance(ms, bool):
            at = ms / 1000
    return {"id": ident, "canvas": canvas, "at": at}


def when(at: float | None) -> str:
    if at is None:
        return "at a time it did not keep"
    try:
        t = datetime.fromtimestamp(at)
    except (OSError, OverflowError, ValueError):
        return "at a time it did not keep"
    return f"at {t:%H:%M}" + ("" if t.date() == datetime.now().date() else f" on {t.day} {t:%b}")


def lost(canvas: dict, was: str | None, unread: bool, what: str) -> str | None:
    """Why `what` ("render", "picture") may not start over what ComfyUI holds now; None when it may. was, unread: the job
    ComfyUI held at the check, and whether that could not be read then: what was said there, the press knew."""
    n = canvas["running"] + canvas["pending"]
    if n:
        return (f"ComfyUI is working on {n} job{'' if n == 1 else 's'} now, and the {what} would replace the results: "
                f"prepare the {what} again when its queue is empty")
    if canvas["holds"] and canvas["id"] != was:
        return (f"ComfyUI ran a job from its canvas after this check, and the {what} would replace its results: "
                f"prepare the {what} again")
    if canvas["holds"] is None and not unread:
        return f"whether ComfyUI holds results of your canvas could not be read just now: prepare the {what} again"
    return None


def read(url: str) -> dict:
    """{reachable, running, pending, holds, id, lines}. holds: the newest job came from a canvas (None: could not be
    read). id: that job's. lines: what to say before a render is pressed, nothing when there is nothing to lose."""
    st = importlib.import_module("h3_run").comfy_state(url)
    out = {**st, "holds": False, "id": None, "lines": []}
    if not st["reachable"]:
        return out
    n = st["running"] + st["pending"]
    if n:
        out["lines"].append(f"ComfyUI is working on {n} job{'' if n == 1 else 's'} now. A render starts only when its "
                            "queue is empty.")
    try:
        job = newest(url)
    except (OSError, http.client.HTTPException, ValueError, LookupError, TypeError, AttributeError):
        out["holds"] = None
        out["lines"].append("Whether ComfyUI holds results of your canvas could not be read. A render replaces any it "
                            "holds.")
        return out
    if job:
        out.update(holds=job["canvas"], id=job["id"])
        if job["canvas"]:
            out["lines"].append(f"A render replaces what the ComfyUI canvas holds: the results of its last run, sent "
                                f"{when(job['at'])}. The next run on that canvas then starts from the beginning.")
    return out
