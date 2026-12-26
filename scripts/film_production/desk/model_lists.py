"""The models of every assistant that is set up here, as its own service or program lists them: asked when the desk starts, when a list is
a day old and is wanted, and on Refresh. The last answer is kept beside the desk's own files, so the pages have it at once and go on
having it, with its day, while a service is away. No list is written down in barsheet, except Claude Code's four words for its newest
(core/assistants.py), which stand when it does not answer.

settle() is what a turn begins with: the exact model behind "the newest of a kind", an effort that model takes, and a plain sentence
for one that is no longer offered. Nothing here sends a message or costs anything."""
from __future__ import annotations

import json
import logging
import re
import subprocess
import tempfile
import threading
import time
from dataclasses import asdict, fields
from pathlib import Path

import agent_turn
import gemini_turn
import service_turn
from film_production.core import assistants, files as files_, model_names, wires
from film_production.core.assistant import EFFORTS, PROGRAM, Model

log = logging.getLogger("film-desk.models")

DAY_S = 24 * 3600
HERE_S = 60  # what is on a server of one's own changes as its owner loads and deletes
AGAIN_S = 60  # one that did not answer is asked again after this, or on Refresh
CLAUDE_S = 30
ASK = {"type": "control_request", "request_id": "models", "request": {"subtype": "initialize"}}  # what the Agent SDK opens a talk with: no message
ROOM = re.compile(r"\s*[\[(][^\])]*[\])]$")  # "[1m]" after a model: how much room it is given
WAIT_S = 8  # a page waits this long for the slowest; its answer is there the next time
GONE = "{name} no longer offers {model}. Choose another in the list of models."


def claude_models(cmd: list[str], env: dict) -> list[Model]:
    """Claude Code's models for the plan it is signed in with. ValueError or OSError when it does not say. Its answer holds the account too:
    nothing of it is logged."""
    got = subprocess.run([*cmd, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--restricted",
                          "--strict-mcp-config", "--tools", ""], input=json.dumps(ASK).encode() + b"\n", env=env, capture_output=True,
                         timeout=CLAUDE_S, cwd=tempfile.gettempdir(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    rows: list = []
    for line in got.stdout.splitlines():
        try:
            x = json.loads(line)
            if x.get("type") == "control_response":
                rows = x["response"]["response"]["models"]
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    out: list[Model] = []
    rows = [x for x in rows if isinstance(x, dict)] if isinstance(rows, list) else []
    for x in sorted(rows, key=lambda x: x.get("value") == "default"):  # the account's own last: most often it is one of the others
        word, name = (ROOM.sub("", str(x.get(k) or "")) for k in ("value", "resolvedModel"))
        if not assistants.CLAUDE_NAME.fullmatch(name) or any(m.id == name for m in out):
            continue
        if word == "default":
            word = model_names.kind_of(name)[0].removeprefix("claude-")
            word = "" if any(m.newest_as == word for m in out) else word
        takes = x.get("supportedEffortLevels") if x.get("supportsEffort") is True else None
        follows = word if word in assistants.CLAUDE_MODELS else ""
        out.append(Model(name, f"Claude {ROOM.sub('', x['displayName'])}" if isinstance(x.get("displayName"), str) and x.get("value") != "default" else "", None, None, True, True, False,
                         tuple(e for e in EFFORTS if e in takes) if isinstance(takes, list) else (), "", follows, not follows))
    if not out:
        raise ValueError("no model in its answer")
    return out


class Lists:
    """One desk's. file: where the last answers are kept."""

    def __init__(self, app, file: Path):
        self.app, self.file = app, file
        self.guard = threading.Lock()
        self.locks = {who: threading.RLock() for who in assistants.ASSISTANTS}
        self.failed: dict[str, tuple[float, str]] = {}  # who -> (when, the sentence)
        self.turned = dict.fromkeys(assistants.ASSISTANTS, 0)  # how often its key or address changed: an answer to the one before is not kept
        self.kept = self._read()

    def _read(self) -> dict[str, dict]:
        """{who: {at, url, models}} of what is kept, only what reads."""
        try:
            got = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        names, out = {f.name for f in fields(Model)}, {}
        for who, x in got.items() if isinstance(got, dict) else ():
            try:
                if who in assistants.ASSISTANTS:
                    out[who] = {"at": float(x["at"]), "url": str(x["url"]), "models": [
                        Model(**{k: tuple(v) if k == "efforts" else v for k, v in m.items() if k in names}) for m in x["models"]]}
            except (KeyError, TypeError, ValueError, AttributeError):
                continue
        return out

    def _write(self) -> None:
        """With the guard held. A desk that cannot keep them still has them."""
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            files_.swap_in(self.file, files_.as_json({who: {**x, "models": [asdict(m) for m in x["models"]]} for who, x in self.kept.items()}))
        except OSError:
            log.exception("the lists of models could not be kept")

    # ---- asking
    def ready(self) -> list[str]:
        """Those that can be asked: set up here, whether or not a model is chosen."""
        return [a.id for a in assistants.ASSISTANTS.values() if service_turn.why_not(self.app, assistants.Choice(a, "x")) is None]

    def of(self, who: str) -> dict | None:
        """What is kept of one, None when there is nothing or it is another address's."""
        x = self.kept.get(who)
        return x if x and x["url"] == assistants.url_of(assistants.ASSISTANTS[who]) else None

    def old(self, who: str) -> bool:
        if (f := self.failed.get(who)) and time.monotonic() - f[0] < AGAIN_S:
            return False
        x, most = self.of(who), HERE_S if assistants.ASSISTANTS[who].moves else DAY_S
        return x is None or not 0 <= time.time() - x["at"] < most

    def ask(self, who: str) -> list[Model]:
        """Its models, asked now. wires.Trouble when it does not say; what was kept stays."""
        with self.locks[who]:
            return self._ask(who)

    def _ask(self, who: str) -> list[Model]:
        a, app, turned = assistants.ASSISTANTS[who], self.app, self.turned[who]
        url = assistants.url_of(a)
        try:
            if who == assistants.CLAUDE:
                found = claude_models(app.claude_cmd or [], app.turn_env())
            elif who == assistants.GEMINI:
                found = model_names.marked(a, gemini_turn.models(gemini_turn.tool(app.paid) or []))
            else:
                found = model_names.marked(a, agent_turn.wire_to(a).models())
        except wires.Trouble as e:
            self.failed[who] = (time.monotonic(), str(e))
            raise
        except (OSError, ValueError, IndexError, subprocess.SubprocessError) as e:
            why = ("Claude Code did not list its models. Its newest of each kind can still be chosen." if who == assistants.CLAUDE else
                   "Gemini's tool did not list its models. Run agy login once in a terminal, then try again.")
            self.failed[who] = (time.monotonic(), why)
            raise wires.Trouble("away", why, type(e).__name__ if who == assistants.CLAUDE else str(e)) from None
        with self.guard:
            if turned != self.turned[who]:
                return found
            self.failed.pop(who, None)
            self.kept[who] = {"at": time.time(), "url": url, "models": found}
            self._write()
        return found

    def refresh(self, now: bool = False, these: list[str] | None = None, wait: float = WAIT_S) -> None:
        """Ask each whose list is old, or every one, at the same time, and wait for them a while. these: only those."""
        def one(who: str) -> None:
            with self.locks[who]:  # another page is asking: its answer does
                if now or self.old(who):
                    try:
                        self.ask(who)
                    except wires.Trouble as e:
                        log.info("%s: %s", e, e.raw)
                    except Exception:  # one that answers oddly takes nothing from the others
                        log.exception("the models of %s could not be read", who)
        going = [threading.Thread(target=one, args=(who,), daemon=True) for who in (these or self.ready()) if now or self.old(who)]
        until = time.monotonic() + wait
        for t in going:
            t.start()
        for t in going:
            t.join(max(0, until - time.monotonic()))

    def forget(self, who: str) -> None:
        """Another key or address: its list may be another."""
        with self.guard:
            self.turned[who] += 1
            self.failed.pop(who, None)
            if self.kept.pop(who, None):
                self._write()

    # ---- what the pages get, and a turn
    def view(self) -> dict:
        """{who: {at, why, old, models: [...]}} of those that are set up. at: seconds, None when it was never listed; why: what it said
        instead the last time."""
        out = {}
        for who in self.ready():
            x, f = self.of(who), self.failed.get(who)
            out[who] = {"at": x and x["at"], "why": f[1] if f else None, "old": self.old(who), "models": [said(m) for m in x["models"]] if x else []}
        return out

    def find(self, who: str, name: str) -> Model | None:
        """The model of its list called this, or the one that is the newest of the kind."""
        return next((m for m in (self.of(who) or {"models": []})["models"] if name in (m.id, m.newest_as)), None)

    def settle(self, c: assistants.Choice) -> assistants.Choice:
        """The same choice with the exact model it means today and an effort that model takes. wires.Trouble when it is no longer offered:
        nobody else answers in its place. What is known is used at once, and an old list asked for again beside the turn. Claude Code knows
        its newest, and takes models its list does not show: it refuses one itself."""
        who, a = c.id, c.assistant
        name, effort = assistants.model_of(c), assistants.effort_of(c)
        if not name:
            return assistants.Choice(a, "", effort)
        follows = name.startswith("~")
        own = who == assistants.CLAUDE
        m = self.find(who, name)
        if m is not None and self.old(who):
            self.refresh(these=[who], wait=0)
        elif m is None and not own and (follows or a.how == PROGRAM):
            try:
                self.ask(who)
            except wires.Trouble:
                if follows:
                    raise
            else:
                m = self.find(who, name)
                if m is None:
                    raise wires.Trouble("model", GONE.format(name=assistants.said_name(a), model=name.removeprefix("~")))
        if m is not None:
            effort = model_names.nearest(effort, m.efforts) or (m.effort if who == assistants.GEMINI else "")
        return assistants.Choice(a, name if own or m is None else m.id, effort)


def said(m: Model) -> dict:
    """A model as the pages get it: what is not known is left out."""
    return {k: v for k, v in asdict(m).items() if v not in (None, "", (), []) and not (v is False and k in ("older", "away"))}
