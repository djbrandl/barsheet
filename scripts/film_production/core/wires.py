"""The ways a language model's service is spoken to (assistant.Assistant.wire), all read the same from outside: a Wire is begun
with the system's words, the conversation and the tools; step() sends it and gives what the model said and which tools it calls;
answer() gives it the tools' answers for the next step. Each keeps the conversation in its service's own form and only ever adds
to it, because some refuse one that was changed. Stdlib only.

  responses   OpenAI's Responses API
  messages    Anthropic's Messages API
  chat        the chat completions form that OpenAI began and most others speak: a server of one's own
  google      the same, for Gemini with a key
  openrouter  the same, with OpenRouter's own words for how hard a model thinks
  lmstudio    the same, with LM Studio's own list of models and way to load one
  ollama      Ollama's own chat, which takes the room to work in (over its chat completions it cuts a long text without a word)

What went wrong is a Trouble with one plain sentence; the service's own words go to the log, never to the page, and never a key."""
from __future__ import annotations

import http.client
import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

from .assistant import EFFORTS, Model, this_pc

ANTHROPIC_VERSION = "2026-10-21"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
FALLS_BACK = ("claude-opus-5-5", "claude-opus-5-6", "claude-sonnet-5-5", "claude-sonnet-5-6", "claude-fable-5-1", "claude-fable-5-2")
QUIET_S = 900  # a model on this PC can take minutes to be loaded and to read a long text before its first word
ASK_S = 20  # a question that is answered at once, as the list of models
AGAIN = (2.0, 8.0)  # waits before a request that was turned away for the moment goes again
AGAIN_MAX_S = 30.0  # ... or as long as the service says, up to this
BUSY = (408, 409, 429, 500, 502, 503, 504, 529)
CHARS = 3.2  # characters of a token, on the safe side for English and JSON
GONE = "(This answer was taken out to make room. Ask for it again if you still need it.)"
MAX_LINE = 64 * 1024 * 1024


class Trouble(Exception):
    """A request that came to nothing. str: the sentence for the page; kind: key, model, room, busy, quota, away, refused, cut or odd;
    raw: the service's own words for the log."""

    def __init__(self, kind: str, words: str, raw: str = ""):
        super().__init__(words)
        self.kind, self.raw = kind, raw


@dataclass
class Call:
    """One tool call. args: what it is called with; None when the model wrote something that does not read."""
    id: str
    name: str
    args: dict | None


@dataclass
class Step:
    text: str = ""
    calls: list[Call] = field(default_factory=list)
    used: tuple[int, int] = (0, 0)  # tokens read and written, 0 where the service does not say


@dataclass
class Said:
    """One message of the conversation so far. pictures: (mime, base64) each, with the director's words only."""
    role: str  # user or assistant
    text: str
    pictures: tuple = ()


# --------------------------------------------------------------------------- the line
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the key to wherever it points: it is a failure instead."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102
        return None


def _opener(url: str):
    on_this_pc = this_pc((urllib.parse.urlsplit(url).hostname or "").lower())
    return urllib.request.build_opener(_NoRedirect(), *([urllib.request.ProxyHandler({})] if on_this_pc else []))


def as_args(x) -> dict | None:
    """What a model wrote as a tool's arguments: an object, or JSON text of one. No text at all is no arguments."""
    if isinstance(x, str):
        try:
            x = json.loads(x) if x.strip() else {}
        except (ValueError, RecursionError):
            return None
    return x if isinstance(x, dict) else {} if x is None else None


def roughly(x) -> int:
    """About how many tokens a text or a message takes. A picture is counted as a flat thousand."""
    text = x if isinstance(x, str) else re.sub(r"[A-Za-z0-9+/=]{4000,}", " " * 3200, json.dumps(x, ensure_ascii=False))
    return int(len(text) / CHARS) + 1


class Wire:
    """One conversation with one model. say(piece) gets the model's words as they come; think() is called when it thinks."""
    sheds = False  # whether old tool answers may be taken out of the conversation to make room

    def __init__(self, name: str, url: str, key: str = "", model: str = "", context: int = 0, quiet_s: float = QUIET_S, effort: str = ""):
        self.name, self.url, self.key, self.model, self.effort = name, url, key, model, effort  # effort "": as the model has it
        self.context, self.quiet_s = context, quiet_s
        self.system, self.tools, self.log = "", [], []

    # ---- what each one answers
    def headers(self) -> dict:
        return {"Authorization": f"Bearer {self.key}"} if self.key else {}

    def models(self) -> list[Model]:
        raise NotImplementedError

    def thinks(self, x: dict) -> tuple[tuple, str]:
        """(the efforts it takes, the one it uses when none is named) of one model of the service's list."""
        return (), ""

    def body(self) -> tuple[str, dict]:
        """(the path, the request)."""
        raise NotImplementedError

    def read(self, events, say, think) -> Step:
        raise NotImplementedError

    def as_said(self, m: Said) -> dict:
        raise NotImplementedError

    def as_tool(self, name: str, doc: str, schema: dict) -> dict:
        return {"type": "function", "function": {"name": name, "description": doc, "parameters": schema}}

    def answers(self, rows: list[tuple[Call, str, bool]]) -> None:
        """The answers to a step's calls: (the call, the words, whether it failed)."""
        raise NotImplementedError

    def answer(self, rows: list[tuple[Call, str, bool]], pictures=()) -> None:
        """The same, and the pictures the model asked to see, (mime, base64) each: most services take one in a person's message only."""
        self.answers(rows)
        if pictures:
            self.log.append(self.as_said(Said("user", "(From the tools: the pictures asked for, in that order.)", tuple(pictures))))

    def ready(self) -> None:
        """Whatever has to be done at the service before the first step."""

    def about(self, name: str) -> Model | None:
        """One model as the service describes it, None when it does not list it."""
        return next((m for m in self.models() if m.id == name), None)

    # ---- the same for all
    def begin(self, system: str, talk: list[Said], tools: list[tuple[str, str, dict]]) -> None:
        self.system = system
        self.tools = [self.as_tool(*t) for t in tools]
        self.log = [self.as_said(m) for m in talk]

    def size(self) -> int:
        return roughly(self.system) + roughly(self.tools) + sum(map(roughly, self.log))

    def room_for(self) -> int:
        """Tokens that may be sent: the rest is for the answer. 0: no limit is known."""
        return self.context - min(4096, self.context // 4) if self.context else 0

    def shed(self, m: dict) -> bool:
        """Take the words out of one message if it is a tool's answer; whether it was."""
        return False

    def make_room(self) -> None:
        room = self.room_for()
        if not room or self.size() <= room:
            return
        if self.sheds:
            for m in self.log[:-1]:
                if self.shed(m) and self.size() <= room:
                    return
        raise Trouble("room", f"This needs room for about {self.size():,} tokens, and {self.model or self.name} is set to work in "
                              f"{self.context:,}. Give it more in Settings, start a new conversation, or choose another model.")

    def step(self, say=lambda piece: None, think=lambda: None) -> Step:
        self.make_room()
        path, body = self.body()
        spoke = []

        def said(piece: str) -> None:
            spoke.append(piece)
            say(piece)
        for wait in (*AGAIN, None):
            try:
                with self.open(path, body, self.quiet_s) as r:
                    return self.read(self.events(r), said, think)
            except Trouble as e:
                if wait is None or spoke or e.kind not in ("busy", "away") or e.kind == "away" and self.near():
                    raise
                time.sleep(min(max(wait, getattr(e, "after", 0.0)), AGAIN_MAX_S))
            except (OSError, http.client.HTTPException) as e:
                raise self.lost(e) from None
        raise AssertionError("unreachable")

    def near(self) -> bool:
        return this_pc((urllib.parse.urlsplit(self.url).hostname or "").lower())

    def lost(self, e: BaseException) -> Trouble:
        why = getattr(e, "reason", e)
        if isinstance(why, (TimeoutError, socket.timeout)):
            return Trouble("away", f"{self.name} did not answer in time.", self.clean(repr(e)))
        return Trouble("away", f"{self.name} does not answer at {self.url}. Is it running?" if self.near() else
                       f"{self.name} could not be reached. Is this PC online?", self.clean(repr(e)))

    def clean(self, text: str) -> str:
        """Words for the log: no key, whole or in part."""
        text = text.replace(self.key, "(key)") if self.key else text
        return re.sub(r"\b(?:sk|AIza|rk|pk|or)[-_][\w*.-]{6,}|AIza[\w-]{10,}", "(key)", text)[:1500]

    def open(self, path: str, body: dict | None = None, wait_s: float = ASK_S, url: str = ""):
        """The answer of one request, still to be read. body: None asks with GET."""
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8", "replace")
        req = urllib.request.Request((url or self.url) + path, data=data, method="GET" if data is None else "POST", headers={
            "Content-Type": "application/json", "User-Agent": "barsheet", **self.headers()})
        try:
            return _opener(req.full_url).open(req, timeout=wait_s)
        except urllib.error.HTTPError as e:
            with e:
                try:
                    raw = e.read(20_000).decode("utf-8", "replace")
                except (OSError, http.client.HTTPException):
                    raw = ""
            t = self.refused(e.code, raw)
            after = e.headers.get("Retry-After") if e.headers else None
            t.after = float(after) if after and re.fullmatch(r"\d{1,4}(\.\d+)?", after) else 0.0
            raise t from None
        except (OSError, http.client.HTTPException, ValueError) as e:
            raise self.lost(e) from None

    def ask(self, path: str, body: dict | None = None, url: str = "", wait_s: float = ASK_S) -> dict:
        """One request answered whole."""
        try:
            with self.open(path, body, wait_s, url) as r:
                got = json.loads(r.read(MAX_LINE).decode("utf-8", "replace"))
        except (OSError, http.client.HTTPException) as e:
            raise self.lost(e) from None
        except (ValueError, RecursionError):
            got = None
        if not isinstance(got, dict):
            raise self.strange("no JSON object")
        return got

    def strange(self, raw: str = "") -> Trouble:
        return Trouble("odd", f"{self.name} answered in a way barsheet does not know.", self.clean(raw))

    def refused(self, status: int, raw: str) -> Trouble:
        """The sentence for a request the service turned away, by its status and what its words are about."""
        low = raw.lower()
        kept = self.clean(f"HTTP {status}: {raw}")
        it = self.model or "that model"
        if status in (401, 403) and not ("model" in low and "access" in low):
            return Trouble("key", f"{self.name} did not accept the key. Look at it in Settings." if self.key else
                           f"{self.name} asks for a key. Add it in Settings.", kept)
        if re.search(r"insufficient_quota|credit balance|billing|payment|exceeded your current quota", low) or status == 402:
            return Trouble("quota", f"{self.name} says the account behind the key has nothing left to spend, or its limit is reached.", kept)
        if re.search(r"context.{0,20}(length|window|size)|too many tokens|maximum context|prompt is too long|n_ctx|exceeds the available", low):
            return Trouble("room", f"This conversation is too long for {it}. Start a new one, or choose a model with more room.", kept)
        if status in (400, 422) and re.search(r"reasoning[_. ]effort|thinking[_ ]level|\beffort\b", low):
            return Trouble("effort", f"{it} does not take that effort. Choose another, or Auto, in the list of models.", kept)
        if status == 404 or re.search(r"model.{0,60}(not found|does not exist|not exist)|no such model|does not have access to model", low):
            return Trouble("model", f"{self.name} has no model called {it} for you. Choose one in Settings.", kept)
        if re.search(r"(not|n't) support\w* tool|tools?.{0,30}not supported|tool use is not", low):
            return Trouble("tools", f"{it} cannot use tools, so it can only take Ask and Check. Choose another model for the rest.", kept)
        if status in BUSY:
            return Trouble("busy", f"{self.name} is busy or limits how often you may ask. Try again in a minute." if status < 500 or status == 529 else
                           f"{self.name} has a fault of its own right now. Try again later.", kept)
        if 300 <= status < 400:
            return Trouble("odd", f"{self.name} answered with another address, which barsheet does not follow. Check its address in Settings.", kept)
        return Trouble("refused", f"{self.name} did not take the request.", kept)

    def events(self, r):
        """The JSON objects of a stream of server-sent events."""
        rows: list[str] = []
        for raw in iter(lambda: r.readline(MAX_LINE), b""):
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if line.startswith("data:"):
                rows.append(line[5:].removeprefix(" "))
            elif not line and rows:
                yield from self._event(rows)
                rows = []
        yield from self._event(rows)

    def _event(self, rows: list[str]):
        text = "\n".join(rows).strip()
        if not text or text == "[DONE]":
            return
        try:
            got = json.loads(text)
        except (ValueError, RecursionError):
            raise self.strange(text[:300]) from None
        if isinstance(got, dict):
            yield got

    def broke(self, raw: str) -> Trouble:
        """An error that came inside a stream that had begun."""
        t = self.refused(0, raw)
        busy = re.search(r"overloaded|rate.?limit|unavailable|server.?error|disconnected|timeout", raw.lower())
        return t if t.kind != "refused" else Trouble("busy" if busy else "cut", f"{self.name} stopped in the middle of its answer. Try again.", t.raw)


def _tokens(got: dict, read: str, wrote: str) -> tuple[int, int]:
    return tuple(got.get(k) if isinstance(got.get(k), int) else 0 for k in (read, wrote))  # type: ignore[return-value]


class Hidden:
    """Leaves out what a model writes between <think> and </think> at the start of its words: some servers pass it on as words."""
    OPEN, SHUT = "<think>", "</think>"

    def __init__(self, say, think):
        self.say, self.think, self.held, self.state = say, think, "", "start"

    def __call__(self, piece: str) -> None:
        if self.state == "said":
            return self.say(piece)
        self.held += piece
        if self.state == "start":
            text = self.held.lstrip()
            if len(text) < len(self.OPEN) and self.OPEN.startswith(text):
                return None
            if not text.startswith(self.OPEN):
                self.state = "said"
                return self.say(self.held)
            self.state, self.held = "think", text[len(self.OPEN):]
            self.think()
        at = self.held.find(self.SHUT)
        if at >= 0:
            rest, self.state = self.held[at + len(self.SHUT):].lstrip(), "said"
            return self.say(rest) if rest else None
        return None

    def end(self) -> None:
        if self.state == "start" and self.held.strip():
            self.say(self.held)


# --------------------------------------------------------------------------- chat completions
class Chat(Wire):
    sheds = True

    def models(self) -> list[Model]:
        got = self.ask("/models").get("data")
        out = []
        for x in sorted((x for x in got if isinstance(x, dict) and isinstance(x.get("id"), str)) if isinstance(got, list) else [],
                        key=lambda x: -x["created"] if isinstance(x.get("created"), (int, float)) else 0):
            takes = x.get("supported_parameters")  # OpenRouter's own fields, which others leave out
            shape = x.get("architecture") if isinstance(x.get("architecture"), dict) else {}
            into = shape.get("input_modalities")
            made = shape.get("output_modalities")
            if isinstance(made, list) and "text" not in made:
                continue
            n = x.get("context_length")
            out.append(Model(x["id"].removeprefix("models/"), x.get("name") if isinstance(x.get("name"), str) else "",
                             n if isinstance(n, int) else None, None,
                             "tools" in takes if isinstance(takes, list) else None, "image" in into if isinstance(into, list) else None,
                             False, *self.thinks(x)))
        return [m for m in out if not NO_TALK.search(m.id)]

    def body(self) -> tuple[str, dict]:
        return "/chat/completions", {
            "model": self.model, "messages": [{"role": "system", "content": self.system}, *self.log], "stream": True,
            "stream_options": {"include_usage": True}, **({"tools": self.tools} if self.tools else {}), **(self.hard() if self.effort else {})}

    def hard(self) -> dict:
        """The effort as the request says it."""
        return {"reasoning_effort": self.effort}

    def as_said(self, m: Said) -> dict:
        if not m.pictures:
            return {"role": m.role, "content": m.text}
        return {"role": m.role, "content": [*({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{data}"}}
                                              for mime, data in m.pictures), {"type": "text", "text": m.text}]}

    def read(self, events, say, think) -> Step:
        text, calls, extra, used, end = [], [], {}, (0, 0), None
        shown = Hidden(lambda p: (text.append(p), say(p)), think)
        for ev in events:
            if ev.get("error"):
                raise self.broke(json.dumps(ev["error"]))
            if isinstance(ev.get("usage"), dict):
                used = _tokens(ev["usage"], "prompt_tokens", "completion_tokens")
            rows = ev.get("choices")
            row = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else {}
            end = row.get("finish_reason") or end
            d = row.get("delta") if isinstance(row.get("delta"), dict) else {}
            if d.get("reasoning_content") or d.get("reasoning"):
                think()
            if isinstance(d.get("reasoning_details"), list):  # OpenRouter: wanted back as it came
                extra.setdefault("reasoning_details", []).extend(d["reasoning_details"])
            if isinstance(d.get("extra_content"), dict):  # Gemini: the mark of its thinking, on a reply with no tool call
                extra["extra_content"] = {**extra.get("extra_content", {}), **d["extra_content"]}
            if isinstance(d.get("content"), str) and d["content"]:
                shown(d["content"])
            for x in d["tool_calls"] if isinstance(d.get("tool_calls"), list) else []:
                self._gather(calls, x)
        shown.end()
        if end is None and not calls and not text:
            raise Trouble("cut", f"{self.name} ended without an answer. Try again.")
        if end == "content_filter":
            raise Trouble("refused", f"{self.name} would not answer this.")
        if end is None:
            raise Trouble("cut", f"{self.name} stopped in the middle of its answer. Try again.")
        if end == "length":
            raise Trouble("cut", f"{self.model} ran out of room in the middle of its answer. Give it more room in Settings.")
        words = "".join(text)
        for i, c in enumerate(calls):
            c["id"] = c.get("id") or f"call_{len(self.log)}_{i}"
        self.log.append({"role": "assistant", "content": words or None, **extra, **({"tool_calls": calls} if calls else {})})
        return Step(words, [Call(c["id"], c["function"]["name"], as_args(c["function"]["arguments"])) for c in calls], used)

    @staticmethod
    def _gather(calls: list[dict], x) -> None:
        """One piece of a tool call joined to its call. Gemini leaves the index out and sends each call whole, with the mark of its
        thinking in extra_content, which has to come back on the same call."""
        if not isinstance(x, dict):
            return
        f = x.get("function") if isinstance(x.get("function"), dict) else {}
        at, ident = x.get("index"), x.get("id")
        c = next((c for c in calls if c["_at"] == at), None) if isinstance(at, int) else calls[-1] if calls and not ident and not f.get("name") else None
        if c is not None and ident and c.get("id") and ident != c["id"] and f.get("name"):  # several calls, all with index 0
            c = None
        if c is None:
            calls.append(c := _Call({"type": "function", "function": {"name": "", "arguments": ""}}, at))
        if isinstance(ident, str) and ident:
            c["id"] = ident
        c["function"]["name"] += f["name"] if isinstance(f.get("name"), str) and not c["function"]["name"] else ""
        args = f.get("arguments")
        c["function"]["arguments"] += args if isinstance(args, str) else json.dumps(args) if isinstance(args, dict) else ""
        for k, v in x.items():
            if k not in ("index", "id", "type", "function") and v is not None:
                c[k] = v

    def answers(self, rows) -> None:
        for c in self.log[-1].get("tool_calls") or []:  # one that does not read would be refused when it is sent back
            if as_args(c["function"]["arguments"]) is None:
                c["function"]["arguments"] = "{}"
        self.log += [{"role": "tool", "tool_call_id": c.id, "content": words} for c, words, _ in rows]

    def shed(self, m: dict) -> bool:
        if m.get("role") != "tool" or m["content"] == GONE:
            return False
        m["content"] = GONE
        return True


class _Call(dict):
    """A tool call as it is sent back, and beside it the index its pieces came under."""

    def __init__(self, x: dict, at):
        super().__init__(x)
        self.at = at

    def __getitem__(self, k):
        return self.at if k == "_at" else super().__getitem__(k)


NO_TALK = re.compile(r"embed|whisper|tts|transcri|dall-e|image|moderation|realtime|audio|sora|veo|imagen|rerank|babbage|davinci|lyria|robotics|"
                     r"computer-use|search-preview|\baqa\b", re.I)  # what a service lists beside the models that talk


def _known(values) -> tuple:
    """Those of a service's words that the pages offer, the least first."""
    return tuple(e for e in EFFORTS if e in values) if isinstance(values, (list, dict)) else ()


class Google(Chat):
    """Its list says nothing of effort: which model takes what is from aistudio.google.com/docs/openai (read 2026-12-26)."""

    def thinks(self, x: dict) -> tuple[tuple, str]:
        name = x["id"].removeprefix("models/")
        if not re.match(r"gemini-(2\.5|[34]|helium)\b", name):
            return (), ""
        most = re.match(r"gemini-(4-(neon|hydrogen)|helium)\b", name)
        return (*(("minimal",) if name.startswith("gemini-helium") else ()), "low", "medium", "high", *(("xhigh",) if most else ())), ""


class OpenRouter(Chat):
    def thinks(self, x: dict) -> tuple[tuple, str]:
        got = x.get("reasoning")
        if not isinstance(got, dict) or "supported_efforts" not in got:
            return (), ""
        takes = EFFORTS if got["supported_efforts"] is None else _known(got["supported_efforts"])  # null: all of them
        return takes, got["default_effort"] if got.get("default_effort") in takes else ""

    def hard(self) -> dict:
        return {"reasoning": {"effort": self.effort}}


class LMStudio(Chat):
    """LM Studio loads a model with little room unless it is asked for more, so the desk asks before the first step."""

    def models(self) -> list[Model]:
        got = self.ask("/api/v1/models").get("models")
        out = []
        for x in got if isinstance(got, list) else []:
            if isinstance(x, dict) and x.get("type") == "llm" and isinstance(x.get("key"), str):
                can = x.get("capabilities") if isinstance(x.get("capabilities"), dict) else {}
                out.append(Model(x["key"], str(x.get("display_name") or ""), x.get("max_context_length"), None,
                                 can.get("trained_for_tool_use"), can.get("vision")))
        return out

    def body(self) -> tuple[str, dict]:
        path, body = super().body()
        return "/v1" + path, body

    def ready(self) -> None:
        row = next((x for x in self.ask("/api/v1/models").get("models") or [] if isinstance(x, dict) and x.get("key") == self.model), None)
        if row is None:
            raise Trouble("model", f"LM Studio has no model called {self.model}. Choose one in Settings.")
        most = row.get("max_context_length")
        self.context = min(self.context, most) if isinstance(most, int) and most else self.context
        loaded = [(x.get("config") or {}).get("context_length") or 0 for x in row.get("loaded_instances") or [] if isinstance(x, dict)]
        if max(loaded, default=0) >= self.context:
            return
        if loaded:  # it is loaded with less, by the director or another program: that is not undone, it is worked with
            self.context = max(loaded)
            return
        self.ask("/api/v1/models/load", {"model": self.model, "context_length": self.context}, wait_s=self.quiet_s)


# --------------------------------------------------------------------------- OpenAI's Responses
class Responses(Wire):
    def models(self) -> list[Model]:
        return Chat.models(self)  # type: ignore[arg-type]

    def thinks(self, x: dict) -> tuple[tuple, str]:
        """OpenAI's list says nothing of it, and its guide that each model takes some of these (developers.openai.com, read 2026-12-26):
        offered by the name. One that a model does not take is refused, in a sentence."""
        if not re.match(r"o\d|gpt-([5-9]|\d\d)", x["id"]) or "chat" in x["id"]:
            return (), ""
        return ("low", "medium", "high", *(("xhigh",) if re.match(r"gpt-([6-9]|\d\d)", x["id"]) else ())), ""

    def as_tool(self, name: str, doc: str, schema: dict) -> dict:
        return {"type": "function", "name": name, "description": doc, "parameters": schema, "strict": False}

    def as_said(self, m: Said) -> dict:
        if not m.pictures:
            return {"role": m.role, "content": m.text}
        return {"role": m.role, "content": [*({"type": "input_image", "image_url": f"data:{mime};base64,{data}"}
                                              for mime, data in m.pictures), {"type": "input_text", "text": m.text}]}

    def body(self) -> tuple[str, dict]:
        return "/responses", {"model": self.model, "instructions": self.system, "input": self.log, "stream": True, "store": False,
                              "include": ["reasoning.encrypted_content"], **({"reasoning": {"effort": self.effort}} if self.effort else {}),
                              **({"tools": self.tools} if self.tools else {})}

    def read(self, events, say, think) -> Step:
        text, items, end, used = [], [], None, (0, 0)
        for ev in events:
            kind = ev.get("type")
            if kind in ("response.output_text.delta", "response.refusal.delta") and isinstance(ev.get("delta"), str):
                text.append(ev["delta"])
                say(ev["delta"])
            elif kind == "response.output_item.added" and (ev.get("item") or {}).get("type") == "reasoning":
                think()
            elif kind == "response.output_item.done" and isinstance(ev.get("item"), dict):
                items.append(ev["item"])
            elif kind == "error":
                raise self.broke(json.dumps(ev))
            elif kind in ("response.completed", "response.failed", "response.incomplete"):
                r = ev.get("response") if isinstance(ev.get("response"), dict) else {}
                end = kind.rpartition(".")[2]
                if isinstance(r.get("usage"), dict):
                    used = _tokens(r["usage"], "input_tokens", "output_tokens")
                if end == "failed":
                    raise self.broke(json.dumps(r.get("error")))
                if end == "incomplete":
                    why = (r.get("incomplete_details") or {}).get("reason")
                    raise Trouble("refused", f"{self.name} would not go on with this.") if why == "content_filter" else \
                        Trouble("cut", f"{self.name} ran out of room before its answer was done. Try again, or ask for less at once.")
        if end is None:
            raise Trouble("cut", f"{self.name} stopped in the middle of its answer. Try again.")
        self.log += items  # every one, the thinking too: the next request has to hold them as they came
        calls = [Call(x["call_id"], str(x.get("name")), as_args(x.get("arguments"))) for x in items
                 if x.get("type") == "function_call" and isinstance(x.get("call_id"), str)]
        return Step("".join(text), calls, used)

    def answers(self, rows) -> None:
        self.log += [{"type": "function_call_output", "call_id": c.id, "output": words} for c, words, _ in rows]


# --------------------------------------------------------------------------- Anthropic's Messages
class Messages(Wire):
    most_out = 64_000

    def headers(self) -> dict:
        return {"x-api-key": self.key, "anthropic-version": ANTHROPIC_VERSION,
                **({"anthropic-beta": FALLBACK_BETA} if self.steps_in() else {})}

    def steps_in(self) -> bool:
        """Whether another Claude answers when this one's own safeguards decline: the models that take it."""
        return self.model.startswith(FALLS_BACK)

    def models(self) -> list[Model]:
        got = self.ask("/models?limit=100").get("data")
        out = []
        for x in got if isinstance(got, list) else []:
            if isinstance(x, dict) and isinstance(x.get("id"), str) and x.get("lifecycle") != "retired":
                n, m = x.get("max_input_tokens"), x.get("max_tokens")
                out.append(Model(x["id"], str(x.get("display_name") or ""), n if isinstance(n, int) else None,
                                 m if isinstance(m, int) else None, True, True, False, *self.thinks(x)))
        return out

    def thinks(self, x: dict) -> tuple[tuple, str]:
        can = x.get("capabilities") if isinstance(x.get("capabilities"), dict) else {}
        takes = can.get("effort") if isinstance(can.get("effort"), dict) else {}
        return _known({k: v for k, v in takes.items() if isinstance(v, dict) and v.get("supported") is True}), ""

    def as_tool(self, name: str, doc: str, schema: dict) -> dict:
        return {"name": name, "description": doc, "input_schema": schema}

    def as_said(self, m: Said) -> dict:
        return {"role": m.role, "content": [*({"type": "image", "source": {"type": "base64", "media_type": mime, "data": data}}
                                              for mime, data in m.pictures), {"type": "text", "text": m.text}]}

    def body(self) -> tuple[str, dict]:
        return "/messages", {"model": self.model, "max_tokens": self.most_out, "system": self.system, "messages": self.log, "stream": True,
                             "cache_control": {"type": "ephemeral"}, **({"fallbacks": "default"} if self.steps_in() else {}),
                             **({"output_config": {"effort": self.effort}} if self.effort else {}), **({"tools": self.tools} if self.tools else {})}

    def read(self, events, say, think) -> Step:
        blocks, written, stop, read, wrote = {}, {}, None, 0, 0
        for ev in events:
            kind, i = ev.get("type"), ev.get("index")
            if kind == "message_start":
                u = (ev.get("message") or {}).get("usage") or {}
                read = sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            elif kind == "content_block_start" and isinstance(ev.get("content_block"), dict):
                blocks[i] = dict(ev["content_block"])
                if blocks[i].get("type") in ("thinking", "redacted_thinking"):
                    think()
            elif kind == "content_block_delta" and i in blocks:
                d = ev.get("delta") or {}
                k = {"text_delta": "text", "thinking_delta": "thinking", "signature_delta": "signature"}.get(d.get("type"))
                if k and isinstance(d.get(k), str):
                    blocks[i][k] = (blocks[i].get(k) or "") + d[k]
                    if k == "text":
                        say(d[k])
                elif d.get("type") == "input_json_delta":
                    written[i] = written.get(i, "") + (d.get("partial_json") or "")
            elif kind == "message_delta":
                stop = (ev.get("delta") or {}).get("stop_reason") or stop
                wrote = (ev.get("usage") or {}).get("output_tokens") or wrote
            elif kind == "error":
                raise self.broke(json.dumps(ev.get("error")))
        if stop == "refusal":
            raise Trouble("refused", f"{self.name} would not answer this.")
        if stop is None or stop in ("max_tokens", "model_context_window_exceeded", "schema_enforcement_failed"):
            raise Trouble("cut", f"{self.name} stopped in the middle of its answer. Try again, or ask for less at once.")
        calls = []
        for i, b in blocks.items():
            if b.get("type") == "tool_use":
                args = as_args(written[i]) if i in written else as_args(b.get("input"))
                b["input"] = args or {}
                calls.append(Call(str(b.get("id")), str(b.get("name")), args))
        self.log.append({"role": "assistant", "content": [b for b in blocks.values() if b.get("type") != "text" or b.get("text")]})
        return Step("".join(b.get("text") or "" for b in blocks.values() if b.get("type") == "text"),
                    calls if stop == "tool_use" else [], (read, wrote))

    def answers(self, rows) -> None:
        self.log.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": c.id, "content": words, **({"is_error": True} if failed else {})} for c, words, failed in rows]})

    def answer(self, rows, pictures=()) -> None:
        super().answer(rows, pictures)
        if pictures:  # one message: what the person says after a tool call has to begin with its answers
            shown = self.log.pop()
            self.log[-1]["content"] += shown["content"]


# --------------------------------------------------------------------------- Ollama
class Ollama(Wire):
    sheds = True

    def models(self) -> list[Model]:
        got = self.ask("/api/tags").get("models")
        names = [x["name"] for x in got if isinstance(x, dict) and isinstance(x.get("name"), str)] if isinstance(got, list) else []
        return [m for m in map(self.about, names) if m is not None]

    def about(self, name: str) -> Model | None:
        """One model as Ollama describes it; None for one that does not talk (an embedding model)."""
        got = self.ask("/api/show", {"model": name})
        can = got.get("capabilities")
        if isinstance(can, list) and "completion" not in can:
            return None
        info = got.get("model_info") if isinstance(got.get("model_info"), dict) else {}
        most = next((v for k, v in info.items() if k.endswith(".context_length") and isinstance(v, int)), None)
        return Model(name, "", most, None, "tools" in can if isinstance(can, list) else None, "vision" in can if isinstance(can, list) else None,
                     bool(got.get("remote_host")), *self.thinks(got))

    def thinks(self, x: dict) -> tuple[tuple, str]:
        got = x.get("thinking") if isinstance(x.get("thinking"), dict) else {}
        takes = _known(got.get("values"))
        return takes, got["default"] if got.get("default") in takes else ""

    def ready(self) -> None:
        m = self.about(self.model)
        if m is not None and m.context:
            self.context = min(self.context, m.context)

    def as_said(self, m: Said) -> dict:
        return {"role": m.role, "content": m.text, **({"images": [data for _, data in m.pictures]} if m.pictures else {})}

    def body(self) -> tuple[str, dict]:
        return "/api/chat", {"model": self.model, "messages": [{"role": "system", "content": self.system}, *self.log], "stream": True,
                             "options": {"num_ctx": self.context}, **({"think": self.effort} if self.effort else {}), **({"tools": self.tools} if self.tools else {})}

    def events(self, r):
        for raw in iter(lambda: r.readline(MAX_LINE), b""):
            yield from self._event([raw.decode("utf-8", "replace")])

    def read(self, events, say, think) -> Step:
        text, thought, calls, last = [], [], [], None
        shown = Hidden(lambda p: (text.append(p), say(p)), think)
        for ev in events:
            if ev.get("error"):
                raise self.broke(str(ev["error"]))
            m = ev.get("message") if isinstance(ev.get("message"), dict) else {}
            if m.get("thinking"):
                thought.append(str(m["thinking"]))
                think()
            if isinstance(m.get("content"), str) and m["content"]:
                shown(m["content"])
            calls += [x for x in m.get("tool_calls") or [] if isinstance(x, dict) and isinstance(x.get("function"), dict)]
            if ev.get("done"):
                last = ev
        shown.end()
        if last is None:
            raise Trouble("cut", f"{self.name} stopped in the middle of its answer. Try again.")
        if last.get("done_reason") == "length":
            raise Trouble("cut", f"{self.model} ran out of room before its answer was done. Give it more in Settings.")
        words = "".join(text)
        for c in calls:
            c["function"]["arguments"] = as_args(c["function"].get("arguments")) or {}  # Ollama refuses anything but an object
        self.log.append({"role": "assistant", "content": words, **({"thinking": "".join(thought)} if thought else {}),
                         **({"tool_calls": calls} if calls else {})})
        return Step(words, [Call(str(c.get("id") or f"call_{len(self.log)}_{i}"), str(c["function"].get("name")), c["function"]["arguments"])
                            for i, c in enumerate(calls)], _tokens(last, "prompt_eval_count", "eval_count"))

    def answers(self, rows) -> None:
        self.log += [{"role": "tool", "tool_name": c.name, "content": words} for c, words, _ in rows]

    shed = Chat.shed


WIRES: dict[str, type[Wire]] = {"responses": Responses, "messages": Messages, "chat": Chat, "google": Google, "openrouter": OpenRouter,
                                "lmstudio": LMStudio, "ollama": Ollama}
