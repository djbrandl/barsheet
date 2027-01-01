"""What an assistant's program prints while it works, turned into what the page shows."""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path, PureWindowsPath

import fp  # read only: writes go through fp.py run as a subprocess
from desk_base import LOOK_UP_TOOL, SCENE_TOOL, SIGNED_OUT, TOOL_SERVER


def summary_of(inp) -> str:
    if not isinstance(inp, dict):
        return ""
    for key in ("command", "file_path", "pattern"):
        if isinstance(inp.get(key), str):
            return inp[key][:160]
    return next((v[:160] for v in inp.values() if isinstance(v, str)), "")


# what a turn is doing, in plain words, for the status line of the conversation panel
THINKING = "Thinking"
# by command: what one that only reads does, and one that writes (fp.is_read tells them apart); the rest is "Using the ledger"
FP_THINGS = {"project": "the world's settings", "bible": "the world's notes", "cast": "the cast",
             "location": "the places", "prop": "the props", "film": "the films", "lock": "the locks", "look": "the recipes", "style": "the styles", "scene": "the scenes", "cut": "the film's cuts",
             "ref": "the reference library", "learn": "the learnings", "flag": "the flags", "report": "the reports",
             "art": "the versions", "plan": "the plan", "shots": "the shots", "shot": "the shots", "audio": "the sound",
             "session": "the session notes",
             "line": "the spoken lines", "job": "the takes", "take": "the versions", "cost": "the costs",
             "continuity": "the scenes' continuity", "guise": "the looks", "picture": "the wanted pictures", "made": "who made what"}
FP_READING = {**{k: f"Reading {v}" for k, v in FP_THINGS.items()},
              "status": "Reading where the work stands", "next": "Reading where the work stands",
              "ready": "Checking what each shot still needs", "affected": "Checking what is out of date",
              "brief": "Reading all that is known of it", "film-check": "Checking the film", "background": "Reading the background", "history": "Reading who changed what",
              "symptoms": "Reading what can be wrong with a video", "sends": "Checking what a take would send",
              "verify": "Checking the files the ledger names", "package": "Checking a take's package"}
FP_WRITING = {**{k: f"Updating {v}" for k, v in FP_THINGS.items()},
              "note": "Writing a note", "board": "Writing the production board", "handoff": "Writing a handoff note",
              "package": "Writing a take's package", "adopt": "Filing a version"}


@lru_cache(maxsize=1)
def fp_parser():
    return fp.build_parser()


def fp_words(args: list) -> str:
    """One ledger command in plain words, read or write as fp itself tells them apart."""
    if not args or not all(isinstance(a, str) for a in args) or {"-h", "--help"} & set(args):
        return "Using the ledger"
    try:
        a = fp_parser().parse_args(args)
    except (Exception, SystemExit):  # not a command fp takes: the tool refuses it
        return "Using the ledger"
    return (FP_READING if fp.is_read(a) else FP_WRITING).get(a.cmd, "Using the ledger")


def file_words(value, home: Path | None) -> str:
    """A file a turn's tool names: its name inside the turn's own folder, else the documentation (all it may read)."""
    if not isinstance(value, str) or not value.strip():
        return "a file"
    path = PureWindowsPath(value) if os.name == "nt" else Path(value)
    parts = path.parts
    if path.is_absolute():
        if home is None or not path.is_relative_to(home):
            return "the documentation"
        parts = path.relative_to(home).parts
    name = " ".join((parts or ("a file",))[-1].split())[:80]
    if name == "production.json":
        return "the ledger"
    if len(parts) == 3 and parts[0] == "jobs" and name.startswith("prompt"):
        return f"the prompt of {parts[1][:80]}"
    return name


def doing_words(name, inp, home: Path | None = None) -> str:
    """One tool call of a turn in plain words. An unknown tool or command is only "using" something."""
    name, inp = name if isinstance(name, str) else "", inp if isinstance(inp, dict) else {}
    if name in ("Glob", "Grep"):
        return "Searching the files"
    verb = {"Read": "Reading", "Edit": "Editing", "Write": "Writing"}.get(name)
    if verb:
        return f"{verb} {file_words(inp.get('file_path'), home)}"
    args = inp.get("args") if isinstance(inp.get("args"), list) else []
    if name == f"mcp__{TOOL_SERVER}__fp":
        return fp_words(args)
    if name == f"mcp__{TOOL_SERVER}__learnings":
        return ("Using" if not args else "Reading" if args[0] == "list" else "Updating") + " the learnings"
    if name == f"mcp__{TOOL_SERVER}__beats_check":
        return "Checking the beats and the plan"
    if name == LOOK_UP_TOOL:
        return "Looking things up online"
    if name == SCENE_TOOL:
        return "Changing the 3D scene" if inp.get("ops") else "Reading the 3D scene"
    return "Using a tool"


def denied_event(d) -> tuple[str | None, dict]:
    if not isinstance(d, dict):
        return None, {}
    ident = d.get("tool_use_id") or d.get("id")
    name = d.get("tool_name") or d.get("name") or "tool"
    return ident, {"type": "denied", "name": name, "summary": summary_of(d.get("tool_input") or d.get("input"))}


class Translator:
    """Claude's stream-json lines -> the desk's events."""

    @staticmethod
    def ended(stderr: list[str]) -> str:
        """The sentence for a child that went away without a result."""
        return "Claude ended without an answer."

    def __init__(self, home: Path | None = None, effort: str = ""):
        self.home = home  # the turn's own folder: a file in it is said by its name
        self.effort = f"#{effort}" if effort else ""  # what it was started with: its lines name the model alone
        self.finished = False
        self.seen_denied: set = set()
        self.signed_out = False
        self.open: dict = {}  # the tool calls not answered yet: id -> what each does in plain words

    def tool(self, block: dict) -> dict:
        says = doing_words(block.get("name"), block.get("input"), self.home)
        if isinstance(block.get("id"), str):
            self.open[block["id"]] = says
        return {"type": "tool", "name": block.get("name") or "tool", "summary": summary_of(block.get("input")),
                "says": says}

    def denial(self, d) -> list[dict]:
        ident, ev = denied_event(d)
        if not ev or (ident is not None and ident in self.seen_denied):
            return []
        if ident is not None:
            self.seen_denied.add(ident)
        return [ev]

    def feed(self, line: bytes) -> list[dict]:
        try:
            obj = json.loads(line.decode("utf-8", "replace"))
        except ValueError:
            return []
        if not isinstance(obj, dict):
            return []
        kind = obj.get("type")
        if kind == "system":
            if obj.get("subtype") == "init" and isinstance(obj.get("session_id"), str):
                return [{"type": "session", "id": obj["session_id"],
                         **({"model": obj["model"] + self.effort} if isinstance(obj.get("model"), str) else {})}]
            if obj.get("subtype") == "permission_denied":
                return self.denial(obj)
        elif kind == "stream_event":
            ev = obj.get("event")
            block = ev.get("content_block") if isinstance(ev, dict) and ev.get("type") == "content_block_start" else None
            if isinstance(block, dict) and block.get("type") in ("thinking", "redacted_thinking"):
                return [{"type": "doing", "says": THINKING}]
            if isinstance(block, dict) and block.get("type") == "tool_use":  # its input is still being written
                return [{"type": "doing", "says": doing_words(block.get("name"), None)}]
            delta = ev.get("delta") if isinstance(ev, dict) and ev.get("type") == "content_block_delta" else None
            if isinstance(delta, dict) and delta.get("type") == "text_delta" and isinstance(delta.get("text"), str):
                return [{"type": "text", "delta": delta["text"]}]
        elif kind == "assistant":
            self.signed_out = self.signed_out or obj.get("error") == "authentication_failed"
            content = (obj.get("message") or {}).get("content") if isinstance(obj.get("message"), dict) else None
            return [self.tool(b) for b in content or [] if isinstance(b, dict) and b.get("type") == "tool_use"]
        elif kind == "user":  # a tool answered: what still runs, else Claude reads the answer
            content = (obj.get("message") or {}).get("content") if isinstance(obj.get("message"), dict) else None
            done = [b.get("tool_use_id") for b in content if isinstance(b, dict) and b.get("type") == "tool_result"] \
                if isinstance(content, list) else []
            self.open = {ident: says for ident, says in self.open.items() if ident not in done}
            if done:
                return [{"type": "doing", "says": next(reversed(self.open.values()), THINKING)}]
        elif kind == "result":
            self.finished = True
            events = []
            for d in obj.get("permission_denials") or []:
                events += self.denial(d)
            ms = obj.get("duration_ms")
            events.append({"type": "done", "ok": not obj.get("is_error"),
                           "duration_ms": int(ms) if isinstance(ms, (int, float)) else 0,
                           **({"why": SIGNED_OUT} if obj.get("is_error") and self.signed_out else {})})
            return events
        return []
