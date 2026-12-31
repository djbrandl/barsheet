"""The desk's health page (GET /api/health/tools): each tool, what it is wired to, whether it answers, whether its key is
there, and what cannot run now.

Nothing here starts a tool, opens a key file or sends a request that could cost anything. A key is
looked for by name only. A service on the internet gets one bare connection, opened and closed: no key, no request. ComfyUI is asked for
its queue (GET /queue, h3_run's own read). Claude Code, the Gemini reviewer, ffmpeg and Blender are looked for on this PC
and never run, so a sign-in is not something this can tell. The file of Gemini's tool, which replaces itself, is compared with
the ones the desk was checked with. What is known of Gemini's quota is read off past runs' logs. What each tool is wired to is RunManager's own answer, the
one the top bar shows.
"""
from __future__ import annotations

import importlib
import importlib.util
import logging
import os
import re
import shutil
import socket
import sys
import threading
import time
import urllib.parse
from pathlib import Path

import blockout3d
import comfy_canvas
import runs_base

HERE = Path(__file__).resolve().parent
FP_DIR = HERE.parent
ROOT = FP_DIR.parents[1]
if str(FP_DIR) not in sys.path:
    sys.path.insert(0, str(FP_DIR))
import gemini_tool  # noqa: E402
import review_run  # noqa: E402
from film_production.core import paid, sends, settings, stills  # noqa: E402  (its table of providers: nothing is sent from here)

log = logging.getLogger("film-desk.health")

TOOLS_DIR = ROOT / "pipelines" / "film" / "tools"
STAGE_OPEN = ROOT / "scripts" / "blender" / "stage_open.py"
CONNECT_S = 5  # one bare connection, its name lookup and every address of the host together
COMFY_S = 6  # ComfyUI's queue, the same way
WAIT_S = 9  # every check together: longer than either, so a slow network never costs a row its other facts


def paid_tools() -> tuple[dict, ...]:
    """The providers the desk starts paid takes and pictures on, each with the models it runs. One that no model goes through is no tool of the desk."""
    out = []
    for p in sends.PROVIDERS.values():
        makes = [m.name for m in paid.PAID.values() if any(w.provider == p.id for w in m.ways.values())]
        stills_ = [m.name for m in stills.STILLS.values() if stills.sent(m.route) and m.way.provider == p.id]
        if makes or stills_:
            use = [*([f"{' and '.join(makes)} videos"] if makes else []), *([f"{' and '.join(stills_)} pictures"] if stills_ else [])]
            work = [*([f"a paid {' or '.join(makes)} video"] if makes else []), *([f"a {' or '.join(stills_)} picture"] if stills_ else [])]
            out.append({"id": p.id, "name": p.name, "use": f"Paid {', and '.join(use)}", "work": " or ".join(work),
                        "env": p.key_env, "key": p.key_file, "page": p.key_page, "host": urllib.parse.urlsplit(p.api).hostname})
    return tuple(out)


PAID = paid_tools()


# --------------------------------------------------------------------------- small facts
def within(seconds: float, fn, default):
    """fn's answer, or default when it fails or takes longer: a name lookup has no limit of its own, and a socket's
    limit counts anew for each address of a host."""
    out = []

    def run():
        try:
            out.append(fn())
        except Exception:
            log.exception("a reachability check failed")

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(seconds)
    return out[0] if out else default


def touch_address(host: str, port: int) -> bool:
    """One connection, opened and closed; nothing is sent."""
    try:
        with socket.create_connection((host, port), timeout=CONNECT_S):
            return True
    except (OSError, UnicodeError):
        return False


def connects(host: str, port: int = 443) -> bool:
    return within(CONNECT_S, lambda: touch_address(host, port), False)


def posix(path) -> str:
    return path.as_posix() if path else ""


def found(program) -> bool:
    return bool(program) and (Path(program).is_file() or shutil.which(str(program)) is not None)


def is_script(program) -> bool:
    """A .py where a program is expected is a tests' stand-in (reviewer_kind's rule)."""
    return str(program).lower().endswith(".py")


def said(state: str, label: str, note: str = "") -> dict:
    return {"state": state, "label": label, "note": note}


def answer(ok: bool, where: str) -> dict:
    return said("yes", "yes", where) if ok else said("no", "no", where)


def here(ok: bool, note: str = "") -> dict:
    """A program on this PC: installed or not. Never "yes": the service behind it was not asked."""
    return said("yes", "installed on this PC", note) if ok else said("no", "not installed on this PC", note)


NO_KEY = said("none", "none needed")
STAND_IN_KEY = said("none", "not checked", "a stand-in")


def key_fact(there: bool, note: str) -> dict:
    return said("yes", "in place", "looked for, not opened") if there else said("no", "missing", note)


def key_reason(there: bool) -> str | None:
    """Why a key stops the work; the key's own column says which key."""
    return None if there else "Its key is missing."


def stops(work: str, *why) -> list[dict]:
    """[{work, why}] when there is a reason this work cannot run now, else []."""
    why = [w for w in why if w]
    return [{"work": work, "why": why}] if why else []


def row(id, name, use, wired, reach, key=NO_KEY, blocked=(), sets=None) -> dict:
    """blocked: what cannot run now, from stops(). A stand-in's key is never looked at, whatever the tool. sets: what the page can
    set up of it (save): {key: whether one is in place, env: the variable that goes before it, page: where one is made}, or
    {folder, url, env: the variables that go before them}; none of a
    stand-in, whose key would be the real one's."""
    return {"id": id, "name": name, "use": use, "wired": wired, "reach": reach,
            "key": STAND_IN_KEY if wired == "test" else key, "blocked": list(blocked), "sets": None if wired == "test" else sets}


def key_sets(file: Path, env: str, page: str) -> dict:
    return {"key": file.is_file(), "env": env if env and os.environ.get(env, "").strip() else "", "page": page}


ELEVENLABS_PAGE = "https://elevenlabs.io/app/settings/api-keys"


def save(app, tool: str, given: dict) -> None:
    """What the director sets up of a tool on its page: a key ("" removes it), or where ComfyUI is. ValueError with the sentence."""
    if tool == "comfyui":
        if not all(isinstance(given.get(k), str) for k in ("folder", "url")):
            raise ValueError("ComfyUI is set up with its folder and its address.")
        return settings.set_comfy(given["folder"], given["url"])
    file = app.paid._voice_key_path() if tool == "elevenlabs" else next((r["key"] for r in PAID if r["id"] == tool), None)
    if file is None or not isinstance(given.get("key"), str):
        raise ValueError("That tool takes no key.")
    settings.save_key(file, given["key"])


# --------------------------------------------------------------------------- the tools
def claude_wired(cmd: list[str]) -> str:
    return "none" if not cmd else "test" if any(is_script(c) for c in cmd) else "live"


def claude_code(app) -> dict:
    cmd = app.claude_cmd
    ok = bool(cmd) and found(cmd[0])
    wired = claude_wired(cmd)
    reach = here(ok, "whether it is signed in shows at the next message" if ok and wired == "live" else "")
    why = None if ok else "The Claude Code program was not found on this PC."
    if app.claude_batch:
        reach = said("no", "installed, but not usable", app.claude_batch)
        why = (f"It is installed as {app.claude_batch}, a batch file, and the desk cannot pass a message through one "
               f"safely. Install the claude executable.")
    return row("claude", "Claude Code", "The conversation on every page", wired, reach,
               blocked=stops("any message to Claude", why))


def paid_route(app, r: dict) -> dict:
    wired = app.paid.runner
    if wired == "test":
        return row(r["id"], r["name"], r["use"], wired, said("untried", "not tried", "the stand-in sends nothing"))
    # the runner reads the variable first, then the file
    there = bool(os.environ.get(r["env"], "").strip()) or r["key"].is_file()
    runner = ("The paid runner is not set up on this desk." if wired == "none"
              # the runner is started with this same Python
              else "It needs one more Python package. In a terminal: py -m pip install requests (python3 on a Mac or Linux)."
              if importlib.util.find_spec("requests") is None else None)
    ok = connects(r["host"])
    return row(r["id"], r["name"], r["use"], wired, answer(ok, r["host"]),
               key_fact(there, ""),
               stops(r["work"], runner, key_reason(there), None if ok else f"{r['host']} does not answer."),
               key_sets(r["key"], r["env"], r["page"]))


def comfyui(app) -> dict:
    h3 = importlib.import_module("h3_run")
    paid = app.paid
    url = comfy_canvas.address(paid)

    got = {}  # filled as ComfyUI answers: a slow list of its files does not make it one that does not answer

    def ask() -> None:
        got["queue"] = h3.comfy_state(url)
        if got["queue"]["reachable"]:
            c = h3.h3_render.Comfy(url)
            for ref in (False, True):
                got[ref] = h3.h3_render.missing(c, ref, False)

    within(COMFY_S, ask, None)
    st, plain, ref = got.get("queue") or {"reachable": False}, got.get(False) or [], got.get(True) or []
    ok = st["reachable"]
    away = None if ok else f"ComfyUI does not answer at {url}. Start ComfyUI."
    if not ok and url == settings.USUAL_COMFY and within(COMFY_S, lambda: h3.comfy_state(settings.OTHER_COMFY), {"reachable": False})["reachable"]:
        away = f"ComfyUI answers at {settings.OTHER_COMFY}, not at {url}: give that address here."
    blocked = (stops("an H3 render on this PC", away) if away else
               stops("an H3 draft from words or a first picture", *plain) + stops("an H3 draft from reference pictures", *ref))
    return row("comfyui", "ComfyUI", "H3 videos and Krea 2 pictures on this PC's own graphics card", paid.local_kind(),
               answer(ok, f"{url}, {st['running']} running, {st['pending']} waiting" if ok else url),
               blocked=blocked + stops("a picture on this PC (Krea 2)", away),
               sets={"folder": posix(settings.comfy_home()), "url": settings.comfy_url(),
                     "env": [v for v in (settings.COMFY_HOME, settings.COMFY_URL) if os.environ.get(v)]})


REFUSALS = ("quota", "turned", "signin", "credits")
REVIEW_LOG = re.compile(r"review_(\d{8}T\d{6})_\w+\.log")


def plan_meter(root: Path) -> dict:
    """What the desk can say of the plan. What is left is not asked for (`agy usage` asks Google), so: the last time each kind of refusal was met,
    newest first, [{kind: quota | turned | signin | credits, at, world, item, words: the tool's own, since: how many gave their
    report after it}], and how many gave one in all. A refusal other than a used-up plan is left out once a review went through.
    Read off the desk's own run logs, whose names hold when each began (UTC); one that is also in a world opened from an
    archive counts once."""
    logs = {f.name: f for f in sorted(Path(root).glob("*/takes/runs/review_*.log"), reverse=True) if REVIEW_LOG.fullmatch(f.name)}
    refusals, since = {}, 0
    for name in sorted(logs, reverse=True):
        f, t = logs[name], REVIEW_LOG.fullmatch(name)[1]
        try:
            lines = [x.strip() for x in f.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
        except OSError:
            continue
        end, line = runs_base.tool_end_review(lines)
        if end in REFUSALS and end not in refusals and (end == "quota" or not since):
            item = next((x.partition(": ")[2].partition(": ")[2] for x in lines if x.startswith("item: ")), "")
            at = f"{t[:4]}-{t[4:6]}-{t[6:11]}:{t[11:13]}:{t[13:]}Z"
            said = re.search(r'\("(.*)"\)', line or "")
            refusals[end] = {"kind": end, "at": at, "world": f.parents[2].name, "item": item, "words": said[1] if said else "",
                             "since": since}
        since += end in ("done", "unregistered")
    return {"refusals": list(refusals.values()), "through": since}


def gemini(app) -> dict:
    wired = app.paid.reviewer_kind()
    ok = wired != "none"
    held = gemini_tool.not_now()
    program = review_run.find_tool(app.paid.reviewer_tool or os.environ.get("FILM_REVIEW_TOOL")) if ok else None
    return {"build": gemini_tool.new_build(program), "plan": plan_meter(app.root)} | row(
               "gemini", "Gemini", "Reviews of pictures and video; makes pictures with Nano Banana 3; writes and answers in a conversation", wired,
               here(ok, "Google is not asked; whether it is signed in shows only when it runs." if wired == "live" else ""),
               said("none", "none needed", "it uses the plan's login"),
               stops("a review with Gemini", None if ok else "The agy program was not found on this PC.", held and f"{held}."))


def elevenlabs(app) -> dict:
    vr = importlib.import_module("voice_run")
    wired = app.paid.voice_kind()
    path = app.paid._voice_key_path()
    there = path.is_file()
    try:
        u = urllib.parse.urlsplit(vr.check_api(app.paid.voice_api or os.environ.get("FILM_ELEVENLABS_URL")
                                               or vr.DEFAULT_API))
    except vr.Refused:
        reach = answer(False, "the address set for it is not ElevenLabs' own")
        away = "The address set for it is not ElevenLabs' own, and the voice run refuses it."
    else:
        ok = connects(u.hostname, u.port or (443 if u.scheme == "https" else 80))
        reach = answer(ok, u.hostname)
        away = None if ok else f"{u.hostname} does not answer."
    return row("elevenlabs", "ElevenLabs", "Spoken lines", wired, reach, key_fact(there, ""),
               stops("speaking a scene's lines", key_reason(there), away), key_sets(path, "", ELEVENLABS_PAGE))


def ffmpeg(app) -> dict:
    """Each use by the program it calls: a paid take and the blockout scripts call plain ffmpeg and ffprobe from the
    PATH; only a review takes the ones FILM_FFMPEG and FILM_FFPROBE name (review_run.py)."""
    names = ("ffmpeg", "ffprobe")
    lost = {n: None if shutil.which(n) else f"{n} is not on this PC's PATH." for n in names}
    given = {n: os.environ.get(f"FILM_{n.upper()}") for n in names}
    review = {n: lost[n] if not p else None if found(p) else f"The {n} set for reviews was not found."
              for n, p in given.items()}
    ok = not any(lost.values())
    own = [n for n, p in given.items() if p]
    note = "" if not own else "reviews use a stand-in" if any(is_script(given[n]) for n in own) else \
        f"reviews use their own {' and '.join(own)}"
    return row("ffmpeg", "ffmpeg and ffprobe", "Measuring clips, smaller copies for review, guide clips",
               "live" if ok else "none", here(ok, note), blocked=[
                   *(stops("a paid video", lost["ffprobe"]) if app.paid.runner == "live" else ()),
                   *stops("a review of a file too large to send as it is", review["ffmpeg"]),
                   *stops("the check that a review read its file", review["ffprobe"]),
                   *stops("a pre-vis or a blockout", *lost.values())])


def blender(app) -> dict:
    spec = importlib.util.spec_from_file_location("stage_open", STAGE_OPEN)
    stage = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(stage)  # plain constants and functions: outside Blender nothing runs on import
    ok = Path(stage.BLENDER).is_file()
    return row("blender", "Blender", "Pre-vis and blockouts, started from a Claude session, not from the desk",
               "live" if ok else "none", here(ok), blocked=stops(
                   "a pre-vis or a blockout", None if ok else "Blender 5.2 was not found in its usual folder on this PC."))


def node(app) -> dict:
    why = blockout3d.why_no_node()
    return row("node", "Node", "The 3D Blockout page", "none" if why else "live", here(not why), blocked=stops("blocking a scene in 3D", why))


def checks(app) -> list[tuple[str, str, object]]:
    return [("claude", "Claude Code", lambda: claude_code(app)),
            *((r["id"], r["name"], lambda r=r: paid_route(app, r)) for r in PAID),
            ("comfyui", "ComfyUI", lambda: comfyui(app)), ("gemini", "Gemini reviewer", lambda: gemini(app)),
            ("elevenlabs", "ElevenLabs", lambda: elevenlabs(app)),
            ("ffmpeg", "ffmpeg and ffprobe", lambda: ffmpeg(app)), ("blender", "Blender", lambda: blender(app)),
            ("node", "Node", lambda: node(app))]


def tools(app) -> dict:
    """{tools: [row, ...]} in a fixed order, every check at once. A check that fails or never answers is a row that says
    so (wired and key null: not known); the reason is in the desk's log."""
    todo = checks(app)
    done: dict[str, dict] = {}

    def run(id, fn):
        try:
            done[id] = fn()
        except Exception:
            log.exception("the health check of %s failed", id)

    threads = [threading.Thread(target=run, args=(id, fn), daemon=True) for id, _, fn in todo]
    for t in threads:
        t.start()
    end = time.monotonic() + WAIT_S
    for t in threads:
        t.join(max(0.0, end - time.monotonic()))
    return {"tools": [done.get(id) or row(id, name, "", None, said("untried", "not known",
                                                                   "the check did not finish"), None)
                      for id, name, _ in todo]}
