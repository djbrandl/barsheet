"""One picture by Google's picture model on the plan the director is signed in to: Google's own command-line tool (`agy`) makes it with
the one tool it has for that, and nothing else of it can run. No key and no price: it counts against the plan's own limits.

picture_send.py calls this for a model whose way is PLAN (core/picture_model.py); it is no command of its own. The tool is started as a
review and a Gemini conversation start it (gemini_tool.py): every permission is refused by name, paid AI credits are off and are
looked for in all it says, and it is not started at all while its own settings have them on.

The reference pictures are laid as numbered copies, without the text inside, in a folder of the run's own that goes when the run ends.
The model that carries the request on is told to pass it on as it stands; the tool's own record of the call is read afterwards, so what is
kept with a picture is what was really sent. A picture that left a reference or the shape out is not kept.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

if (_scripts := str(Path(__file__).resolve().parents[1])) not in sys.path:
    sys.path.insert(0, _scripts)
from film_production import gemini_tool, review_run  # noqa: E402
from film_production.core import files as files_  # noqa: E402
from film_production.core.picture_model import Made, NotMade  # noqa: E402

FOLDER, AGENT, CALL, MODEL = "barsheet_picture_", "painter", "generate_image", "gemini-nano-banana-3"
WAIT_S = 300  # two of them took 17 s each on 2026-12-26
PAUSES = (5, 20)  # seconds before each further try when Google has no room: seen on 2026-12-26, seconds after one that went well
ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
SAVED = re.compile(r"image is saved at (.+?\.(?:jpe?g|png|webp))\b", re.I)
FULL = re.compile(r"no capacity|\bunavailable\b|\b503\b|overloaded", re.I)
ABOUT = f"""---
name: {AGENT}
description: Makes one picture.
mainAgent: true
subagent: false
excludeDefaultComponents: true
tools: [{CALL}]
---
The message is a JSON object: the arguments of one call of {CALL}. Make that one call, with every argument exactly as it stands there. \
Change, add and leave out nothing, and never call it a second time, whatever comes back. Then answer with one word: done, or failed.
"""
NONE = "Google's tool is not on this PC (agy). Settings, Tools and keys says how to get it."
WHY = {"quota": "Your Google plan's limit is used up for now. Try again later, or make it another way",
       "turned": "Google turned it away for the moment, too much at once. Try again in a minute",
       "full": "Google has no room for another picture at the moment. Try again in a few minutes",
       "signin": "Google's tool is not signed in on this PC: run agy once and sign in",
       "failed": "Google's tool made no picture of it; the run log has its reason"}
CREDITS = "Google's tool says it used paid AI credits. Turn Use AI Credits off (run agy, then /settings) before the next one."
REWORDED = "Google's tool changed words of the prompt on the way; the picture's page has the words it was made with."


def command(given: str | None) -> list[str] | None:
    """The tool as a command; None when it is not there. A batch file is not used: cmd.exe reads the settings' quotes again."""
    found = review_run.find_tool(given or os.environ.get("FILM_REVIEW_TOOL"))
    if found and not Path(found).is_file():
        found = shutil.which(found)
    return None if not found or found.lower().endswith((".cmd", ".bat")) else review_run.tool_cmd(found)


def not_now(given: str | None) -> list[str]:
    if command(given) is None:
        return [NONE]
    why = gemini_tool.not_now()
    return [why] if why else []


def record_of(cid: str) -> Path:
    """The tool's own folder of one conversation: its record and what was made in it."""
    return Path.home() / ".gemini" / "antigravity-cli" / "brain" / cid


class Full(NotMade):
    """Google had no room for it: nothing was made, and the same request can go again."""


def calls_of(folder: Path) -> tuple[list[dict], list[str], list[str]]:
    """(the arguments of every picture that was asked for in it, the files it says it saved, what it says went wrong)."""
    calls, saved, wrong = [], [], []
    for obj in review_run.events((folder / ".system_generated" / "logs" / "transcript_full.jsonl").read_text("utf-8", "replace")):
        for c in obj.get("tool_calls") if isinstance(obj.get("tool_calls"), list) else []:
            if isinstance(c, dict) and c.get("name") == CALL and isinstance(c.get("args"), dict):
                calls.append(c["args"])
        if obj.get("type") not in ("USER_INPUT", "PLANNER_RESPONSE") and isinstance(obj.get("content"), str):
            saved += SAVED.findall(obj["content"])
            wrong += [x.strip() for x in obj["content"].splitlines() if re.search(r"\berror\b|\bfailed\b", x, re.I)]
    return calls, saved, wrong


def told(out: str, err: str) -> None:
    """What the tool said, for the run's log; the director never sees it."""
    said = review_run.parse_answer(out)
    for x in (said[2], err[-1500:]):
        for line in (x or "").splitlines():
            if line.strip():
                print(f"  {line.strip()[:300]}")


def same(a, b) -> bool:
    return isinstance(a, str) and " ".join(a.split()) == " ".join(b.split())


def make(given: str | None, prompt: str, files: list[tuple[Path, bytes]], aspect: str) -> Made:
    """One picture; asked for again after a pause while Google has no room for it."""
    t0 = time.monotonic()
    for pause in (*PAUSES, None):
        waited = time.monotonic() - t0
        try:
            return replace(once(given, prompt, files, aspect), waited=waited)
        except Full:
            if pause is None:
                raise
            print(f"  Google has no room for another picture; the next try is in {pause} s", flush=True)
            time.sleep(pause)


def once(given: str | None, prompt: str, files: list[tuple[Path, bytes]], aspect: str) -> Made:
    cmd = command(given)
    if why := not_now(given):  # asked again right before each start: its settings change outside the desk
        raise NotMade(why[0].rstrip("."))
    folder = Path(tempfile.mkdtemp(prefix=FOLDER)).resolve()
    try:
        (folder / ".agents" / "agents").mkdir(parents=True)
        files_.new(folder / ".agents" / "agents" / f"{AGENT}.md", ABOUT.encode())
        paths = []
        for i, (f, data) in enumerate(files, 1):
            files_.new(folder / f"{i:02d}{f.suffix.lower()}", data)  # no name of the world's goes along
            paths.append(str(folder / f"{i:02d}{f.suffix.lower()}"))
        ask = {"Prompt": prompt, "ImageName": "picture", **({"ImagePaths": paths} if paths else {}), "AspectRatio": aspect}
        held = gemini_tool.settings(toolPermission="request-review", permissions=gemini_tool.denied((), cmd[-1]))
        line = json.dumps({"event": "user", "message": {"content": json.dumps(ask)}}) + "\n"
        code, out, err = review_run.run_tool(
            [*cmd, "--input-format", "stream-json", "--output-format", "stream-json", *gemini_tool.arguments(held), "--agent", AGENT],
            folder, line, WAIT_S, review_run.environment(os.environ, cmd[-1].lower().endswith(".py")))
    finally:
        review_run.remove_folder(folder)
    paid = review_run.credits_used(out, err)

    def no(why: str) -> NotMade:
        return NotMade(f"{why}. {CREDITS.rstrip('.')}" if paid else why, last=paid)
    end = review_run.envelope(out) or {}
    cid = next((x["conversation_id"] for x in (end, *review_run.events(out)) if isinstance(x.get("conversation_id"), str)), "")
    try:
        calls, saved, wrong = calls_of(record_of(cid)) if ID.fullmatch(cid) else ([], [], [])
    except OSError:
        calls, saved, wrong = [], [], []
    if not saved:
        told(out, "\n".join([err, *wrong]))
        said = "\n".join([review_run.parse_answer(out)[2] or "", err, *wrong])
        kind = review_run.trouble(said)
        if code is None:
            raise no(f"Google's tool gave no picture in {WAIT_S // 60} minutes")
        # asked again only when the tool's own record shows the call and Google's no to it: anything less, and one may have been made
        if kind == "failed" and not paid and calls and any(map(FULL.search, wrong)):
            raise Full(WHY["full"])
        raise no(WHY[kind])
    args = calls[-1] if calls else {}
    lost = len(paths) - len([p for p in paths if p in (args.get("ImagePaths") or [])])
    if lost or (args.get("ImagePaths") or []) != paths or args.get("AspectRatio") != aspect or not isinstance(args.get("Prompt"), str):
        raise no("Google's tool did not send it as it was written, so its picture is not kept. Make it again")
    f = Path(saved[-1])
    if not files_.inside(record_of(cid), f):
        raise no(WHY["failed"])
    try:
        data = f.read_bytes()
    except OSError:
        raise no("Google's tool says the picture is made, and its file is not there. Make it again") from None
    clean = same(args["Prompt"], prompt)
    return Made(data, prompt if clean else args["Prompt"], MODEL, tuple(x for x, on in ((REWORDED, not clean), (CREDITS, paid)) if on), paid)
