"""The assistants barsheet can work with, in the order the pages offer them, and which of them this PC uses. A new one: its row
here, and a new way of speaking in core/wires.py only when it speaks none of those that are there.

What is chosen is a setting of this PC, in barsheet.local.json at the root (never in the repository):
  "assistant": the one that answers when nothing else is named: "claude", or "<assistant>:<model>"
  "assistants": {"<assistant>": {"model": ..., "effort": ..., "url": ..., "context": ..., "name": ...}}
A key is never in there: it is in a file of its own (Assistant.key_file) or in the environment. A world names who answers a step
the same way; one that is not set up on the PC the world is opened on is answered by that PC's own. The ways to write one:
  "claude", "gemini", "openai"      an assistant, with the model its setting or its program names
  "openai:gpt-6", "claude-opus-5-6"  exactly this model (Claude Code's have no assistant before them)
  "opus", "gemini:~gemini-neon"     the newest of a kind, whichever that is on the day (Claude Code's own word, or "~" and the kind)
  any of them and "#high"           how hard it thinks (assistant.EFFORTS)"""
from __future__ import annotations

import os
import re
import urllib.parse
from dataclasses import dataclass

from . import model_names, settings
from .assistant import EFFORTS, PROGRAM, SERVICE, Assistant, address, this_pc

CLAUDE, GEMINI = "claude", "gemini"  # each its maker's own program

ASSISTANTS: dict[str, Assistant] = {a.id: a for a in (
    Assistant(CLAUDE, "Claude", "Claude, with your Claude plan", "Anthropic", PROGRAM),
    Assistant(GEMINI, "Gemini", "Gemini, with your Google plan", "Google", PROGRAM, agy=True, offers="gemini-", kinds=True),
    Assistant("google-claude", "Claude on Google", "Claude, on your Google plan", "Google", PROGRAM, agy=True, offers="claude-",
              first="~claude-opus", kinds=True),  # without a choice the program would answer with a Gemini model
    Assistant("openai", "GPT", "GPT, with an OpenAI key", "OpenAI", SERVICE, wire="responses", url="https://api.openai.com/v1",
              key_env="OPENAI_API_KEY", needs_key=True, key_page="https://platform.openai.com/api-keys", paid=True, kinds=True),
    Assistant("google", "Gemini", "Gemini, with a Google AI key", "Google", SERVICE, wire="google",
              url="https://generativelanguage.googleapis.com/v1beta/openai", key_env="GEMINI_API_KEY", needs_key=True,
              key_page="https://aistudio.google.com/apikey", paid=True, kinds=True),
    Assistant("anthropic", "Claude", "Claude, with an Anthropic key", "Anthropic", SERVICE, wire="messages",
              url="https://api.anthropic.com/v1", key_env="ANTHROPIC_API_KEY", needs_key=True,
              key_page="https://platform.claude.com/settings/keys", paid=True, kinds=True),
    Assistant("ollama", "Ollama", "Ollama, on this PC", None, SERVICE, wire="ollama", url="http://127.0.0.1:11434",
              moves=True, key_env="OLLAMA_API_KEY", context=32768),
    Assistant("lmstudio", "LM Studio", "LM Studio, on this PC", None, SERVICE, wire="lmstudio", url="http://127.0.0.1:1234",
              moves=True, key_env="LM_API_TOKEN", context=32768),
    Assistant("openrouter", "OpenRouter", "OpenRouter, many models with one key", "OpenRouter", SERVICE, wire="openrouter",
              url="https://openrouter.ai/api/v1", key_env="OPENROUTER_API_KEY", needs_key=True, key_page="https://openrouter.ai/keys",
              paid=True),
    Assistant("other", "Your model server", "Another server that speaks like OpenAI's", "the server you name", SERVICE, wire="chat",
              moves=True, key_env="BARSHEET_MODEL_KEY", context=32768),
)}
CLAUDE_MODELS = ("fable", "opus", "sonnet", "haiku")  # Claude Code's own names for its newest of each kind
CLAUDE_NAME = re.compile(r"claude-[a-z0-9][a-z0-9.-]{0,80}")  # one of its models by its full name
MODEL_NAME = re.compile(r"[A-Za-z0-9][\w./:@+ -]{0,158}")
CONTEXTS = (4096, 2_000_000)
FIELDS = ("model", "effort", "url", "context", "name")  # what the setting of a service can hold; of Google's program: the first two


@dataclass(frozen=True)
class Choice:
    """Who answers: an assistant, one of its models ("": the one its setting names, or a program's own default; "~": the newest of a
    kind) and how hard it thinks ("": as the setting or the model itself has it)."""
    assistant: Assistant
    model: str = ""
    effort: str = ""

    @property
    def id(self) -> str:
        return self.assistant.id

    def __str__(self) -> str:
        """As a world or a setting holds it."""
        words = self.id if not self.model else self.model if self.id == CLAUDE else f"{self.id}:{self.model}"
        return f"{words}#{self.effort}" if self.effort else words


def named(words) -> Choice | None:
    """The choice that a world, a page or a setting writes as `words`; None when it is none. "" is no choice: see chosen()."""
    if not isinstance(words, str) or not words:
        return None
    words, hard, effort = words.partition("#")
    if hard and effort not in EFFORTS:
        return None
    if words in CLAUDE_MODELS or CLAUDE_NAME.fullmatch(words):
        return Choice(ASSISTANTS[CLAUDE], words, effort)
    who, colon, model = words.partition(":")
    a = ASSISTANTS.get(who)
    if a is None or colon and (a.id == CLAUDE or not is_model(a, model)) or effort and not model and a.id != CLAUDE:
        return None
    return Choice(a, *(model_names.apart(model) if a.agy and not effort else (model, effort)))


def is_model(a: Assistant, words: str) -> bool:
    """Whether `words` can name one of its models, or the newest of a kind."""
    return bool(MODEL_NAME.fullmatch(words.removeprefix("~") if a.kinds else words))


def name_of(who) -> str:
    """The name of whoever wrote something: an assistant's, else the director's or the word itself."""
    a = ASSISTANTS.get(who)
    return said_name(a) if a else str(who)


def is_one(who) -> bool:
    """Whether `who`, as a note, a flag or a conversation has it, is an assistant."""
    return isinstance(who, str) and who in ASSISTANTS


def on_agy(who) -> bool:
    """Whether Google's own program answers for `who`."""
    return is_one(who) and ASSISTANTS[who].agy


# --------------------------------------------------------------------------- this PC's settings
def setting(who: str) -> dict:
    """What this PC's setting holds for one assistant: only what is of its kind."""
    all_ = settings.local().get("assistants")
    got = all_.get(who) if isinstance(all_, dict) else None
    got = got if isinstance(got, dict) else {}
    out = {k: got[k].strip() for k in ("model", "effort", "url", "name") if isinstance(got.get(k), str) and got[k].strip()}
    if out.get("effort") not in EFFORTS:
        out.pop("effort", None)
    if on_agy(who) and "model" in out and "effort" not in out:  # as it was written before the two were kept apart
        out |= {k: v for k, v in zip(("model", "effort"), model_names.apart(out["model"])) if v}
    n = got.get("context")
    return out | ({"context": n} if isinstance(n, int) and not isinstance(n, bool) and CONTEXTS[0] <= n <= CONTEXTS[1] else {})


def said_name(a: Assistant) -> str:
    return setting(a.id).get("name") or a.name if a.id == "other" else a.name


def url_of(a: Assistant) -> str:
    """Where a service is reached, "" when nothing says so or what says so is no address."""
    try:
        return address(a.moves and setting(a.id).get("url") or a.url)
    except ValueError:
        return ""


def model_of(c: Choice) -> str:
    return c.model or ("" if c.id == CLAUDE else setting(c.id).get("model") or c.assistant.first)


def effort_of(c: Choice) -> str:
    """How hard it is asked to think: the setting's is for the setting's own model."""
    return c.effort or ("" if c.model or c.id == CLAUDE else setting(c.id).get("effort", ""))


def goes_to(c: Choice) -> str | None:
    """Who gets the words of a message, None when they stay on this PC."""
    a = c.assistant
    if a.moves:
        host = urllib.parse.urlsplit(url_of(a)).hostname or ""
        if not this_pc(host):
            return host or a.maker or "an address that is not set"
        # Ollama passes a model of its cloud on to its own machines, from the same address
        return "Ollama's own machines" if a.id == "ollama" and re.search(r"[:-]cloud$", model_of(c), re.I) else None
    return a.maker


def cost_words(c: Choice) -> str:
    """Where the words of a message go and what it costs, as the page says it."""
    to = goes_to(c)
    return ("It stays on this PC and costs nothing." if to is None else
            f"Your words go to {to}, and each message is charged to your key." if c.assistant.paid else
            f"Your words go to {to}, within the plan you are signed in with." if c.assistant.how == PROGRAM else
            f"Your words go to {to}.")


def key_there(a: Assistant) -> bool:
    """Looked for by name only: the file is not opened."""
    return bool(a.key_env and os.environ.get(a.key_env, "").strip()) or a.key_file.is_file()


def missing(a: Assistant, model: str = "") -> str | None:
    """What a service still needs before it can answer, in one sentence; None when nothing is known to be missing."""
    if a.needs_key and not key_there(a):
        return "It needs a key."
    if not url_of(a):
        return "It needs an address."
    return None if model or setting(a.id).get("model") else "Choose one of its models."


def default() -> Choice | None:
    """The one this PC's setting names, None when it names none."""
    return named(settings.local().get("assistant"))


def set_default(words: str) -> None:
    """Who answers when nothing else is named; "": back to the first that is set up."""
    if words and named(words) is None:
        raise ValueError("That is no assistant barsheet knows.")

    def change(now: dict) -> None:
        now.pop("assistant", None)
        if words:
            now["assistant"] = words
    settings.change(change)


def set_up(who: str, given: dict) -> None:
    """Fields of one assistant's setting; "" or None takes one away: a service's, or the model of a maker's program and its effort, which
    goes with the model it was chosen for. ValueError with the sentence for the page."""
    a = ASSISTANTS.get(who)
    if a is None or a.id == CLAUDE or set(given) - set(FIELDS if a.how == SERVICE else FIELDS[:2]):
        raise ValueError("That is no setting barsheet knows.")
    kept = {**({"effort": ""} if "model" in given else {}), **{k: v.strip() if isinstance(v, str) else v for k, v in given.items()}}
    if kept.get("url") and not a.moves:
        raise ValueError(f"{a.title} has one address, its maker's.")
    if kept.get("url"):
        kept["url"] = address(kept["url"])
    if kept.get("model") and not (isinstance(kept["model"], str) and is_model(a, kept["model"])):
        raise ValueError("That is not the name of a model.")
    if kept.get("effort") and kept["effort"] not in EFFORTS:
        raise ValueError(f"How hard it thinks is one of: {', '.join(EFFORTS)}.")
    if kept.get("name") and (len(kept["name"]) > 40 or not kept["name"].isprintable()):
        raise ValueError("A name is at most 40 characters.")
    n = kept.get("context")
    if n and not (isinstance(n, int) and not isinstance(n, bool) and CONTEXTS[0] <= n <= CONTEXTS[1]):
        raise ValueError(f"The room to work in is a number of tokens from {CONTEXTS[0]:,} to {CONTEXTS[1]:,}.")

    def change(now: dict) -> None:
        all_ = now.get("assistants") if isinstance(now.get("assistants"), dict) else {}
        mine = all_.get(who) if isinstance(all_.get(who), dict) else {}
        mine = {k: v for k, v in {**mine, **kept}.items() if v}
        all_ = {**all_, who: mine} if mine else {k: v for k, v in all_.items() if k != who}
        now.pop("assistants", None)
        if all_:
            now["assistants"] = all_
    was = url_of(a)
    settings.change(change)
    if urllib.parse.urlsplit(url_of(a)).netloc != urllib.parse.urlsplit(was).netloc and a.key_file.is_file():
        set_key(who, "")  # it was given for the address before


def set_key(who: str, key: str) -> None:
    """A service's key in its own file, which git ignores; "" removes it. What was there is not read."""
    a = ASSISTANTS.get(who)
    if a is None or a.how != SERVICE:
        raise ValueError("That assistant takes no key.")
    settings.save_key(a.key_file, key)
