"""The desk's side of the assistants (core/assistants.py): which of them can answer on this PC, who answers when nobody is named,
and a turn by one that is a service: what it is given (Job, for desk/agent_turn.py) and its lines as the desk's events."""
from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import agent_turn  # noqa: E402
import gemini_turn  # noqa: E402
import lookup  # noqa: E402
import fp  # noqa: E402
from film_production.core import assistants, model_names, wires  # noqa: E402
from film_production.core.assistant import Model  # noqa: E402

log = logging.getLogger("film-desk.assistants")

PROGRAM_PY = HERE / "agent_turn.py"
FOLDER = "desk_turn_"
PLATFORM = ":platform"  # the platform's conversation, as the server names it
KNOWN_S = 300  # what a service said of a model is asked again after this
# added to the panel's prompt, which was written for Claude Code
LINE = ("You are {name}, the assistant of this desk. Where a rule or a guide here says Claude, it means you. The tools you have are the ones "
        "you are given with this request, and no others: a skill or a guide is a file, which you read. Use a tool when the answer needs it; "
        "several that do not wait for each other can go in one step. When the work is done, answer the director in words.")
CUT = {"stopped": "(The director stopped this turn.)", "error": "(This turn ended in an error.)"}  # a turn's line that says how it ended
TOLD = "Answer the director from the text you are given."
NO_TOOLS = "{model} cannot use tools, so it answers Ask and Check only. Choose another model for the rest."
HOLDS_KEY = "Your message holds what reads as a key, and it would go to {to}. Take it out, then send again."


# --------------------------------------------------------------------------- who can answer here
def why_not(app, c: assistants.Choice) -> str | None:
    """Why this one cannot answer on this PC, in a sentence; None when nothing is known to stand in its way."""
    if c.id == assistants.CLAUDE:
        return None if app.claude_cmd else "Claude Code was not found on this PC. Install it and sign in, then start the desk again."
    if c.assistant.agy:
        return None if gemini_turn.tool(app.paid) else f"{gemini_turn.NOT_FOUND}. Install Google's Antigravity CLI and run agy login, then start the desk again."
    if why := assistants.missing(c.assistant, c.model):
        return f"{assistants.name_of(c.id)} is not set up on this PC: {why[0].lower()}{why[1:]}"
    return None


def chosen(app) -> assistants.Choice:
    """Who answers when nobody is named: the one this PC's setting names, else Claude Code, else the first that is set up."""
    if c := assistants.default():
        return c
    all_ = [assistants.Choice(a) for a in assistants.ASSISTANTS.values()]
    return next((c for c in all_ if why_not(app, c) is None), all_[0])


def checker(app) -> assistants.Choice:
    """Who reads a whole world for contradictions when nobody is named: Gemini, whose room is the largest, when it is here."""
    c = assistants.Choice(assistants.ASSISTANTS[assistants.GEMINI])
    return chosen(app) if why_not(app, c) else c


def other(app, who: str) -> assistants.Choice | None:
    """One that can judge what `who` answered: this PC's own choice when that is another, else the first other that is set up."""
    rest = [chosen(app), *map(assistants.Choice, assistants.ASSISTANTS.values())]
    return next((c for c in rest if c.id != who and why_not(app, c) is None), None)


def rows(app) -> list[dict]:
    """The assistants as the pages offer them. No key is opened."""
    out = []
    for a in assistants.ASSISTANTS.values():
        c = assistants.Choice(a)
        own = assistants.setting(a.id) if a.id != assistants.CLAUDE else {}
        model = own.get("model", "")
        out.append({"id": a.id, "name": assistants.said_name(a), "title": a.title, "how": a.how, "why": why_not(app, c),
                    "why_named": why_not(app, assistants.Choice(a, "x")),  # for one of its models by name
                    "model": model, "effort": own.get("effort", ""), "first": a.first, "goes_to": assistants.goes_to(c), "cost": assistants.cost_words(c), "paid": a.paid, "looks_up": lookup.NAMES[way["by"]] if (way := lookup.way(app, bool(a.agy))) else None,
                    **({"url": assistants.url_of(a), "moves": a.moves, "needs_key": a.needs_key, "key": assistants.key_there(a),
                        "key_page": a.key_page, "context": own.get("context") or a.context or None} if a.how == assistants.SERVICE else {})})
    return out


def view(app) -> dict:
    set_ = assistants.default()
    return {"lists": app.lists.view(), "assistants": rows(app), "default": str(set_) if set_ else "", "answers": str(chosen(app)), "checks": str(checker(app)), "claude_models": list(assistants.CLAUDE_MODELS)}


# --------------------------------------------------------------------------- what a service says of its models
_known: dict[tuple, tuple[float, Model]] = {}
_lock = threading.Lock()


def about(c: assistants.Choice, model: str) -> Model:
    """What is known of a model before it is asked. The makers' own services say nothing of tools and pictures: theirs take both.
    One on this PC, and one of many makers, is looked up, so a turn that it cannot take is refused before it begins."""
    a = c.assistant
    if a.how == assistants.PROGRAM or a.wire not in ("ollama", "lmstudio") and a.id != "openrouter":
        return Model(model, tools=True, sees=a.id != "other")
    at = (a.id, assistants.url_of(a), model)
    with _lock:
        kept = _known.get(at)
    if kept and time.monotonic() - kept[0] < KNOWN_S:
        return kept[1]
    m = agent_turn.wire_to(a, model).about(model)
    if m is None:
        raise wires.Trouble("model", f"{assistants.said_name(a)} has no model called {model}. Choose one in Settings.")
    with _lock:
        _known[at] = (time.monotonic(), m)
    return m


# --------------------------------------------------------------------------- a turn
def talk(turns: list[dict], message: str, away: bool = False) -> list[dict]:
    """The conversation's last turns and the message, as the model gets them: the director's words and the replies in turn, the
    director's first, no two of one side in a row (some models take no other form). The newest reply goes whole: what it proposes stands
    at its end. away: they leave this PC, so what holds a key is left out."""
    kept, size = [], 0
    for x in reversed(turns[-gemini_turn.TALK_TURNS:]):
        words = x.get("text") if isinstance(x.get("text"), str) else ""
        if x.get("role") != "director" and x.get("ended") in CUT:  # else what was asked and stopped reads as still to be done
            words = f"{words.strip()}\n{CUT[x['ended']]}"
        if not words.strip():
            continue
        most = gemini_turn.TALK_EACH if any(role == "assistant" for role, _ in kept) or x.get("role") == "director" else gemini_turn.TALK_MAX
        words = words.strip()
        if away and fp.holds_key(words):
            words = "(left out: it holds what reads as a key)"
        elif len(words) > most:
            words = "(cut) " + words[-most:] if most == gemini_turn.TALK_MAX else words[:most] + " (cut)"
        size += min(len(words), gemini_turn.TALK_EACH)
        if size > gemini_turn.TALK_MAX:
            break
        if x.get("type") == "opinion":
            words = f"(A second opinion on that, by {assistants.name_of(x.get('role'))}:)\n{words}"
        kept.append(("user" if x.get("role") == "director" else "assistant", words))
    out: list[dict] = []
    for role, words in [*reversed(kept), ("user", message)]:
        if out and out[-1]["role"] == role:
            out[-1]["text"] += "\n\n" + words
        elif out or role == "user":
            out.append({"role": role, "text": words})
    return out


def model_words(c: assistants.Choice) -> tuple[str, str]:
    """(the model, the effort) as the one that runs it is told: Google's program takes the two as one name."""
    model, effort = assistants.model_of(c), assistants.effort_of(c)
    return (model_names.together(model, effort) if model else "", "") if c.assistant.agy else (model, effort)


def room(turn) -> int:
    """The tokens the model of a turn has to work in, as far as that is known; 0: nobody says."""
    # a model of this PC gets the room the setting says, since more of it costs memory; another all it has, as far as that is known
    return assistants.setting(turn.choice.id).get("context") or turn.choice.assistant.context or (turn.facts.context if turn.facts else 0) or 0


def job(app, name: str, turn, system: str, said: list[dict], tools: str, only: list | None = None) -> dict:
    """What agent_turn is given: the same folders, files and tools a Claude turn has (App.turn_settings)."""
    c, platform = turn.choice, name == PLATFORM
    model, effort = model_words(c)
    writes = tools == agent_turn.ALL and only is None
    return {"who": c.id, "model": model, "effort": effort, "context": room(turn), "system": system, "talk": said, "tools": tools, "sees": bool(turn.facts.sees),
            "home": str(app.turn_cwd(name)), "docs": [str(d) for d in app.turn_dirs(name)],
            "edits": list(("**/*.md",) if platform else fp.TURN_FILES) if writes else [],
            "closed": ["discussions/**"] if platform else app.texts_in_notes(name) if writes else [],
            "projects": str(app.root), "project": None if platform else name, "inbox": str(app.platform_inbox),
            "new_versions": None if only is None else [list(x) for x in only], "lookup": str(turn.lookup or ""), "scene3d": turn.scene and turn.scene.tool}


def launch(app, given: dict) -> tuple:
    """What start_claude needs: the command, a new empty folder, the environment, and the job on its stdin."""
    a = assistants.ASSISTANTS[given["who"]]
    env = {**app.turn_env(), fp.PANEL_MARK: a.id, "PYTHONIOENCODING": "utf-8"}
    if a.key_env in os.environ:  # turn_env takes Anthropic's out: a Claude turn runs on the plan it is signed in with
        env[a.key_env] = os.environ[a.key_env]
    return ([sys.executable, str(PROGRAM_PY)], Path(tempfile.mkdtemp(prefix=FOLDER)), env, json.dumps(given, ensure_ascii=False).encode("utf-8", "replace"))


class Translator:
    """agent_turn's lines -> the desk's events. doing: fn(tool, its input) -> what it does, in words. reader: makes such lines of a
    program's own (gemini_turn.Reader)."""

    def __init__(self, who: str, name_of_model: str, doing, thinking: str, reader=None):
        self.who, self.model, self.doing, self.thinking, self.reader = who, name_of_model, doing, thinking, reader
        self.finished = False
        self.at_it = False  # the page has been told that it thinks, and nothing else came since

    def ended(self, stderr: list[str]) -> str:
        return self.reader.ended(stderr) if self.reader else f"{assistants.name_of(self.who)} ended without an answer."

    @staticmethod
    def called(x: dict) -> str:
        """A tool as the desk names it: its own by the server's name, as Claude Code does."""
        name = str(x.get("name") or "tool")
        return f"mcp__desk__{name}" if name in agent_turn.fp_mcp.TOOL_DOCS else name

    def feed(self, line: bytes) -> list[dict]:
        if self.reader:
            return [e for x in self.reader(line) for e in self.told(x)]
        try:
            return self.told(json.loads(line.decode("utf-8", "replace")))
        except ValueError:
            return []

    def told(self, x) -> list[dict]:
        kind = x.get("is") if isinstance(x, dict) else None
        told, self.at_it = self.at_it, kind in ("thinking", "answered")
        if kind == "begun":
            return [{"type": "session", "id": None, "model": self.model}]
        if kind in ("thinking", "answered"):
            return [] if told else [{"type": "doing", "says": self.thinking}]  # a service says so for every word it thinks
        if kind == "text" and isinstance(x.get("delta"), str):
            return [{"type": "text", "delta": x["delta"]}]
        if kind in ("call", "denied"):
            name, given = self.called(x), x.get("input") if isinstance(x.get("input"), dict) else {}
            summary = next((v[:160] for v in (*(given.get(k) for k in ("file_path", "pattern")), *given.values()) if isinstance(v, str)), "")
            return [{"type": "denied", "name": name, "summary": summary} if kind == "denied" else
                    {"type": "tool", "name": name, "summary": summary, "says": self.doing(name, given)}]
        if kind == "ended":
            self.finished = True
            return self.closing(x)
        return []

    def closing(self, x: dict) -> list[dict]:
        done = {"type": "done", "ok": x.get("ok") is True, "duration_ms": x.get("ms") if isinstance(x.get("ms"), int) else 0}
        if not done["ok"]:
            return [{**done, "problem": str(x.get("why") or self.ended([]))[:400]}]
        return [done]
