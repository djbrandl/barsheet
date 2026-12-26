"""The contract of an assistant: who can answer a conversation, write a text or look at a picture. core/assistants.py lists them;
the desk, the ledger tool and the pages read one through this and name none of them. Two kinds: a program of its maker that is on
this PC and signed in there (Claude Code, Google's agy), and a service that barsheet speaks to itself, over the internet with a
key or on this PC (core/wires.py says how, desk/agent_turn.py works with it). Stdlib only, no network."""
from __future__ import annotations

import ipaddress
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

KEYS = Path(__file__).resolve().parents[3] / "pipelines" / "film" / "tools"  # git ignores the key files there
PROGRAM, SERVICE = "program", "service"
EFFORTS = ("minimal", "low", "medium", "high", "xhigh", "max")  # how hard a model thinks before it answers, the least first


@dataclass(frozen=True)
class Assistant:
    id: str  # what a world, a conversation and the ledger call it
    name: str  # as the pages say it in a sentence: "Write with Claude"
    title: str  # as a list offers it
    maker: str | None  # who gets the words; None: they stay on this PC
    how: str  # PROGRAM or SERVICE
    # ---- a program
    agy: bool = False  # Google's own (desk/gemini_turn.py), on the plan it is signed in with there
    offers: str = ""  # how the names of its models begin, among all that the program lists
    first: str = ""  # its model when none is chosen; "": the program's own choice
    # ---- a service
    wire: str = ""  # a key of wires.WIRES
    url: str = ""  # its address; "": the setting says it
    moves: bool = False  # the setting can name another address; else a key goes to its maker's own and nowhere else
    key_env: str = ""
    needs_key: bool = False  # else a key is sent only when there is one
    key_page: str = ""  # where a key is made
    paid: bool = False  # each message costs money on the key's account
    context: int = 0  # tokens a model is given to work in, when neither the service nor the setting says; 0: as many as it has
    # ----
    kinds: bool = False  # its models are its maker's own and named by kind and number, so "the newest of a kind" can be chosen (core/model_names.py)

    @property
    def key_file(self) -> Path:
        return KEYS / f"{self.id}_key.txt"


@dataclass(frozen=True)
class Model:
    """A model as its service lists it. None: the service does not say."""
    id: str
    name: str = ""
    context: int | None = None  # tokens
    most_out: int | None = None  # tokens of one answer
    tools: bool | None = None  # it can use tools, so it can take a turn that changes something
    sees: bool | None = None  # it can be given pictures
    away: bool = False  # Ollama: it runs on another machine than the one asked
    efforts: tuple = ()  # of EFFORTS, those it takes; (): it has no such choice, or its service does not say
    effort: str = ""  # the one it uses when none is named, "" when its service does not say
    newest_as: str = ""  # the name that goes on standing for the newest of its kind; only the newest one has it
    older: bool = False  # another of its kind is newer


def address(url: str) -> str:
    """A service's address as it is used, or ValueError with the sentence for the page. A key never goes over an open line: plain
    http is for this PC and the home network only."""
    try:
        at = urllib.parse.urlsplit(url.strip())
        host, port = (at.hostname or "").lower(), at.port  # port: ValueError for one that is none
    except ValueError:
        raise ValueError("That address cannot be read.") from None
    if at.scheme not in ("http", "https") or not host or at.username or at.password or at.query or at.fragment:
        raise ValueError("An address starts with http:// or https:// and holds no name, password or question mark.")
    if at.scheme == "http" and not near(host):
        raise ValueError("Over the internet the address has to start with https://.")
    return f"{at.scheme}://{at.netloc}{at.path.rstrip('/')}"


def this_pc(host: str) -> bool:
    try:
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:  # a name, whatever it begins with
        return False


def near(host: str) -> bool:
    """This PC, or one on the home network."""
    if this_pc(host) or host.endswith((".local", ".lan", ".home")) or "." not in host and ":" not in host:
        return True
    part = host.split(".")
    if len(part) != 4 or not all(x.isdigit() and int(x) < 256 for x in part):
        return False
    a, b = int(part[0]), int(part[1])
    return a == 10 or (a, b) == (192, 168) or a == 172 and 16 <= b < 32 or a == 100 and 64 <= b < 128  # the last: Tailscale
