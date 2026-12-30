"""One conversation turn with a language model that is a service (core/assistants.py): the program the desk starts for it, in the
place Claude Code has for Claude. It speaks to the model over its wire (core/wires.py), carries out the tools the model calls and
goes on until the model has answered.

The model gets no more than a Claude turn gets, and here that is held by this program, not by rules handed to another:
  Read, Glob, Grep   text files of the turn's folder and of the documentation folders, never one with a key's name or a key in it
  Edit, Write        the files the turn may change (the world's notes; the platform's own pages), nothing else
  fp, learnings, beats_check   the desk's own tools, through fp_mcp.call: the same checks, the director's acts refused
  scene3d            only when the message was asked from the 3D Blockout page: that scene, through the desk
  look_up            only when the director switched it on for the message: the desk's sealed search (lookup.py)
There is no tool that runs a command or opens a connection of the model's own. The connections are to the service's address and, for scene3d, to the desk; its key is read here,
from the environment or its file, and is in no message, event or log.
A maker's own program that has the model (Google's agy, desk/gemini_turn.py) is given the same tools by the same code: --serve.

stdin: one JSON object (Job). stdout: one JSON object per line, each {"is": ...}: begun {model}, thinking, text {delta},
call {id, name, input, denied?}, answered {id}, ended {ok, ms, why, kind}. Stdlib only."""
from __future__ import annotations

import base64
import fnmatch
import json
import logging
import os
import re
import shlex
import sys
import time
from dataclasses import dataclass, field, fields
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _p in (HERE.parents[1], HERE.parent, HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import fp  # noqa: E402
import fp_mcp  # noqa: E402
from film_production.core import assistants, files as files_, sends, wires  # noqa: E402

log = logging.getLogger("agent-turn")

STEPS = 120  # times the model may be asked in one turn
READ_LINES, READ_MAX = 2000, 60_000  # of one Read
FOUND_MAX = 200  # files or lines of one search
SEARCH_BYTES = 2_000_000  # a larger file is not searched
WRITE_MAX = 400_000
PICTURES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
PICTURE_MAX = 5_000_000  # bytes
LOOKED_MAX = 20  # pictures of one turn
SKIPPED = {".git", "__pycache__", "node_modules"}
GENERIC = "The tool could not do that."
READS = ("Read", "Glob", "Grep")
ALL, NONE = "all", "none"


@dataclass
class Job:
    """What the desk asks of a turn."""
    who: str
    model: str
    effort: str = ""  # how hard it thinks (assistant.EFFORTS), "" as the model has it
    context: int = 0
    system: str = ""
    talk: list = field(default_factory=list)  # [{"role": user | assistant, "text": ...}], the last one the message
    tools: str = NONE  # all, read or none
    sees: bool = False  # the model can be shown pictures
    home: str = ""  # the turn's folder
    docs: list = field(default_factory=list)  # the folders it may read besides
    edits: list = field(default_factory=list)  # patterns of the files it may change, from its folder
    closed: list = field(default_factory=list)  # and of those among them it may not
    projects: str = ""
    project: str | None = None  # None: the platform's conversation
    inbox: str = ""
    new_versions: list | None = None  # fp_mcp.Config's
    lookup: str = ""  # fp_mcp.Config's
    scene3d: dict | None = None  # fp_mcp.Config's scene


# --------------------------------------------------------------------------- files
def pattern(glob: str) -> re.Pattern:
    """A path pattern with forward slashes, `**` for any folders, as a rule for a relative path, whatever its case."""
    out, i = "", 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out, i = out + r"(?:[^/]+/)*", i + 3
        elif glob.startswith("**", i):
            out, i = out + ".*", i + 2
        elif glob[i] in "*?":
            out, i = out + ("[^/]*" if glob[i] == "*" else "[^/]"), i + 1
        elif glob[i] == "[" and (end := glob.find("]", i + 2)) > 0:
            out, i = out + fnmatch.translate(glob[i:end + 1]).removeprefix("(?s:").rpartition(")")[0], end + 1
        elif glob[i] == "{" and (end := glob.find("}", i)) > 0:
            out, i = out + "(?:" + "|".join(map(re.escape, glob[i + 1:end].split(","))) + ")", end + 1
        else:
            out, i = out + re.escape(glob[i]), i + 1
    return re.compile(out + r"\Z", re.I | re.S)


class Files:
    """The file tools, held to the turn's folder and the documentation folders."""

    def __init__(self, job: Job, room: int):
        self.home = Path(job.home).resolve()
        self.roots = [self.home, *(Path(d).resolve() for d in job.docs)]
        self.edits, self.closed = [pattern(g) for g in job.edits], [pattern(g) for g in job.closed]
        self.world = job.project is not None
        self.room = room  # characters of one answer
        self.sees, self.looked = job.sees, 0
        self.known: dict[Path, bytes] = {}  # what a file held when the model last read or wrote it
        self.pictures: list[tuple[str, str]] = []  # to be shown to the model with this step's answers

    def at(self, said, folder: bool = False) -> Path:
        """The place a path names, or Refused. Nothing outside the roots is touched, not even to see whether it is there."""
        if not isinstance(said, str) or not said.strip() or "\0" in said:
            raise fp_mcp.Refused("give the path as text.")
        try:
            p = files_.near_path(self.meant(said.strip()))
            p = p.resolve() if p is not None else None
        except (OSError, ValueError, RuntimeError):
            p = None
        if p is None or not any(files_.inside(r, p) for r in self.roots):
            raise fp_mcp.Refused(f"{said.strip()[:160]} is outside the folders this conversation may read.")
        if not folder and self.secret(p, Path(said.strip())):
            raise fp_mcp.Refused("that file's name reads as a key or a secret; a turn does not read those.")
        if folder and not p.exists():
            raise fp_mcp.Refused(f"there is no folder {said.strip()[:160]}. The folders this conversation may read: its own (.), "
                                 f"{', '.join(r.as_posix() for r in self.roots[1:]) or 'and no other'}.")
        return p

    def meant(self, said: str) -> Path:
        """A path from the turn's folder; where nothing is there, a documentation folder's as the documents write it
        (pipelines/film/01-premise/CONTEXT.md, from the folder that holds pipelines)."""
        def there(root: Path, p: Path) -> bool:
            to = files_.near_path(p) if files_.inside(root, p) else None
            return to is not None and to.exists()

        here = Path(os.path.normpath(self.home / said))
        if Path(said).is_absolute() or there(self.home, here):
            return here
        for r in self.roots[1:]:
            for above in r.parents:
                p = Path(os.path.normpath(above / said))
                if there(r, p):
                    return p
        return here

    def secret(self, *paths: Path) -> bool:
        if not any(fp.reads_as_secret(p.name) for p in paths):
            return False
        try:
            L = fp.Ledger(str(self.home)).load() if self.world and files_.inside(self.home, paths[0]) else None
        except (fp.LedgerError, fp.UserError, OSError):
            L = None
        return fp.name_refused(L, *(p if p.is_absolute() else self.home / p for p in paths))

    def name(self, p: Path) -> str:
        return p.relative_to(self.home).as_posix() if files_.inside(self.home, p) else p.as_posix()

    def bytes_of(self, p: Path) -> bytes:
        if not p.is_file():
            raise fp_mcp.Refused(f"there is no file {self.name(p)}.")
        if p.stat().st_size > WRITE_MAX * 20:
            raise fp_mcp.Refused(f"{self.name(p)} is too large to read here.")
        raw = p.read_bytes()
        if b"\0" in raw[:8000]:
            raise fp_mcp.Refused(f"{self.name(p)} is no text file.")
        if fp.holds_key(raw.decode("utf-8", "replace")):
            raise fp_mcp.Refused("that file holds what reads as a key or a secret; a turn does not read those.")
        return raw

    def read(self, a: dict) -> str:
        p = self.at(a.get("file_path"))
        if p.suffix.lower() in PICTURES:
            return self.look(p)
        raw = self.bytes_of(p)
        self.known[p] = raw
        rows = raw.decode("utf-8", "replace").replace("\r\n", "\n").split("\n")
        first = max(1, whole(a.get("offset"), 1))
        out, size, n = [], 0, first
        for n, row in enumerate(rows[first - 1:first - 1 + max(1, min(whole(a.get("limit"), READ_LINES), READ_LINES))], first):
            line = f"{n}\t{row}"
            if out and size + len(line) > self.room:
                n -= 1
                break
            out.append(line[:self.room])
            size += len(line) + 1
        if not out:
            return f"(the file has {len(rows)} lines)"
        return "\n".join(out) + (f"\n(lines {first} to {n} of {len(rows)}; read on with offset {n + 1})" if n < len(rows) else "")

    def look(self, p: Path) -> str:
        if not p.is_file():
            raise fp_mcp.Refused(f"there is no file {self.name(p)}.")
        if not self.sees:
            raise fp_mcp.Refused("this model is not shown pictures here.")
        if p.stat().st_size > PICTURE_MAX:
            raise fp_mcp.Refused("that picture is too large to be shown here.")
        if self.looked >= LOOKED_MAX:
            raise fp_mcp.Refused(f"this turn has looked at {LOOKED_MAX} pictures, which is all it may.")
        self.looked += 1
        self.pictures.append((PICTURES[p.suffix.lower()], base64.b64encode(p.read_bytes()).decode("ascii")))
        return f"{self.name(p)} is shown below the tools' answers."

    def walk(self, base: Path):
        """The files under a folder that a turn may read, by name, links left out."""
        for folder, dirs, names in os.walk(base):
            dirs[:] = sorted(d for d in dirs if d not in SKIPPED and files_.stays_inside(Path(folder, d), base))
            for n in sorted(names):
                p = Path(folder, n)
                if n.lower() not in files_.IGNORED_FILES and files_.stays_inside(p, base) and not self.secret(p):
                    yield p

    def glob(self, a: dict) -> str:
        base = self.at(a.get("path") or ".", folder=True)
        said = str(a.get("pattern") or "").replace("\\", "/")
        if not said:
            raise fp_mcp.Refused("give the pattern, e.g. **/*.md.")
        fits, found = pattern(said.removeprefix("./")), []
        for p in self.walk(base):
            if fits.match(p.relative_to(base).as_posix()):
                found.append(self.name(p))
                if len(found) > FOUND_MAX:
                    break
        return "\n".join(found[:FOUND_MAX]) + (f"\n(the first {FOUND_MAX}; ask for less)" if len(found) > FOUND_MAX else "") or "(no file)"

    def grep(self, a: dict) -> str:
        at = self.at(a.get("path") or ".", folder=True)
        try:
            find = re.compile(str(a.get("pattern") or ""), re.I if a.get("ignore_case") else 0)
        except (re.error, OverflowError, RecursionError):
            raise fp_mcp.Refused("that pattern is no regular expression.")
        if not find.pattern or len(find.pattern) > 500 or re.search(r"\)[+*{]", find.pattern):  # a repeated group can run for ever
            raise fp_mcp.Refused("give a shorter, simpler pattern, with no repeated group.")
        fits = pattern("**/" + str(a["glob"]).replace("\\", "/").removeprefix("**/")) if a.get("glob") else None
        out, size = [], 0
        for p in [self.at(a["path"])] if at.is_file() else self.walk(at):
            if fits and at.is_dir() and not fits.match(p.relative_to(at).as_posix()) or p.stat().st_size > SEARCH_BYTES:
                continue
            raw = p.read_bytes()
            if b"\0" in raw[:8000] or fp.holds_key(text := raw.decode("utf-8", "replace")):
                continue
            for n, row in enumerate(text.splitlines(), 1):
                if find.search(row[:5000]):
                    out.append(f"{self.name(p)}:{n}: {row.strip()[:300]}")
                    size += len(out[-1])
                    if len(out) >= FOUND_MAX or size > self.room:
                        return "\n".join(out) + "\n(there is more; ask for less)"
        return "\n".join(out) or "(nothing found)"

    def mine(self, said) -> Path:
        """A file the turn may change, or Refused."""
        p = self.at(said)
        rel = p.relative_to(self.home).as_posix() if files_.inside(self.home, p) else ""
        if not rel or ":" in rel or not any(g.match(rel) for g in self.edits) or any(g.match(rel) for g in self.closed):
            raise fp_mcp.Refused("this file is not changed from a conversation. A text version is written with the fp tool, its words as text; "
                                 "the notes are notes.md and the md files under notes/." if self.world else
                                 "this file is not changed from a conversation: only the md files of the platform's own folder are.")
        return p

    def put(self, p: Path, was: bytes | None, text: str) -> None:
        if len(text) > WRITE_MAX:
            raise fp_mcp.Refused("that is too long for one file.")
        data = text.replace("\r\n", "\n").encode("utf-8", "replace")
        if was is not None and b"\r\n" in was:
            data = data.replace(b"\n", b"\r\n")
        p.parent.mkdir(parents=True, exist_ok=True)
        if not files_.swap_in(p, data, was):
            raise fp_mcp.Refused("the file changed meanwhile: read it again, then make the change.")
        self.known[p] = data

    def edit(self, a: dict) -> str:
        p = self.mine(a.get("file_path"))
        raw = self.bytes_of(p)
        try:
            text = raw.decode("utf-8").replace("\r\n", "\n")
        except UnicodeDecodeError:  # written back it would lose what cannot be read here
            raise fp_mcp.Refused("that file is not written in UTF-8, so it is not changed from here.") from None
        old, new = (str(a.get(k) if a.get(k) is not None else "").replace("\r\n", "\n") for k in ("old_string", "new_string"))
        n = text.count(old) if old else 0
        if not n:
            raise fp_mcp.Refused("old_string is not in the file as it is now: read it, then copy the words exactly.")
        if n > 1 and not a.get("replace_all"):
            raise fp_mcp.Refused(f"old_string stands there {n} times: give more of the words around it, or set replace_all.")
        self.put(p, raw, text.replace(old, new))
        return f"{self.name(p)} is changed."

    def write(self, a: dict) -> str:
        p = self.mine(a.get("file_path"))
        if not isinstance(a.get("content"), str):
            raise fp_mcp.Refused("give the whole text as content.")
        was = p.read_bytes() if p.is_file() else None
        if was is not None and self.known.get(p) != was:
            raise fp_mcp.Refused("read the file before you write over it.")
        self.put(p, was, a["content"])
        return f"{self.name(p)} is written."


def whole(x, default: int) -> int:
    return x if isinstance(x, int) and not isinstance(x, bool) else int(x) if isinstance(x, str) and x.strip().isdigit() else default


# --------------------------------------------------------------------------- the tools as the model is told of them
def _takes(required: tuple[str, ...], **props) -> dict:
    kinds = {"s": "string", "n": "integer", "b": "boolean"}
    return {"type": "object", "required": list(required), "additionalProperties": False,
            "properties": {k: {"type": kinds[v[0]], "description": v[1]} for k, v in props.items()}}


FILE_TOOLS = (
    ("Read", "Read a text file, or look at a picture. A path is from the working folder, or whole. Lines come with their numbers.",
     _takes(("file_path",), file_path=("s", "the file"), offset=("n", "the first line to read, from 1"), limit=("n", "how many lines"))),
    ("Glob", "Find files by name.", _takes(("pattern",), pattern=("s", "e.g. **/*.md"), path=("s", "the folder; left out: the working folder"))),
    ("Grep", "Find lines in text files by a regular expression.",
     _takes(("pattern",), pattern=("s", "the regular expression"), path=("s", "a file or folder; left out: the working folder"),
            glob=("s", "only files of this name, e.g. *.md"), ignore_case=("b", "capitals do not count"))),
    ("Edit", "Change words in a file: old_string, copied exactly, is replaced by new_string.",
     _takes(("file_path", "old_string", "new_string"), file_path=("s", "the file"), old_string=("s", "the words as they stand there"),
            new_string=("s", "the words in their place"), replace_all=("b", "at every place they stand"))),
    ("Write", "Write a whole file.", _takes(("file_path", "content"), file_path=("s", "the file"), content=("s", "its whole text"))),
)


def tools_for(which: str, writes: bool = True, online: bool = False, scene: bool = False) -> list[tuple[str, str, dict]]:
    if which == NONE:
        return []
    rows = [t for t in FILE_TOOLS if t[0] in READS or which == ALL and writes]
    return rows + ([(t["name"], t["description"], t["inputSchema"]) for t in fp_mcp.tools_list(online, scene)] if which == ALL else [])


def words_list(args: dict) -> dict:
    """The arguments of a desk tool with its command line as the list it has to be: smaller models write it as one text."""
    x = args.get("args")
    if isinstance(x, dict) and "args" in x:  # the whole call once more inside itself
        args, x = {**args, **x}, x["args"]
    if isinstance(x, str):
        try:
            got = json.loads(x)
        except ValueError:
            try:
                got = shlex.split(x)
            except ValueError:
                got = x.split()
        return {**args, "args": got if isinstance(got, list) else [x]}
    return {**args, "args": [str(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v for v in x]} if isinstance(x, list) else args


# --------------------------------------------------------------------------- the turn
class Tools:
    """The tools of one turn, and what comes of a call. context: tokens the model has to work in, 0 when nobody says."""

    def __init__(self, job: Job, context: int = 0):
        self.job = job
        # one answer takes at most a quarter of the room there is
        room = int(context * wires.CHARS / 4) if context else READ_MAX
        self.files = Files(job, max(4000, min(READ_MAX, room)))
        self.room = max(4000, room)
        self.desk = fp_mcp.Config(Path(job.projects), job.project, Path(job.inbox) if job.inbox else None, who=job.who, lookup=Path(job.lookup) if job.lookup else None, scene=job.scene3d,
                                  new_versions=None if job.new_versions is None else [tuple(x) for x in job.new_versions])
        self.tools = tools_for(job.tools, bool(job.edits), self.desk.online, self.desk.scene is not None)
        self.offered = {t[0]: t[2] for t in self.tools}

    def carry_out(self, call: wires.Call) -> tuple[str, bool, bool]:
        """(the answer, whether it failed, whether a rule refused it)."""
        if call.name not in self.offered:
            return f"there is no tool {call.name[:60]}. The tools are: {', '.join(self.offered) or 'none'}.", True, False
        if call.args is None:
            return "the arguments do not read as a JSON object. Call the tool again with valid JSON.", True, False
        lacks = [k for k in self.offered[call.name]["required"] if k not in call.args]
        if lacks:
            return f"the call lacks {', '.join(lacks)}.", True, False
        if call.name in fp_mcp.TOOL_DOCS:
            said, failed = fp_mcp.call(self.desk, call.name, words_list(call.args))
            if len(said) > self.room:
                said = said[:self.room] + "\n(cut here: ask for one part of it, or for one thing)"
            return said, failed, False
        try:
            return getattr(self.files, call.name.lower())(call.args), False, False
        except fp_mcp.Refused as e:
            return str(e), True, True
        except (OSError, ValueError, RuntimeError):
            log.exception("%s failed", call.name)
            return GENERIC, True, False

    # as a tool server answers for them (fp_mcp.serve)
    def listed(self) -> list[dict]:
        return [{"name": name, "description": said, "inputSchema": takes} for name, said, takes in self.tools]

    def called(self, name, args) -> tuple[list[dict], bool]:
        said, failed, _ = self.carry_out(wires.Call("", str(name), args if isinstance(args, dict) else None))
        pictures, self.files.pictures = self.files.pictures, []
        return [{"type": "text", "text": said}, *({"type": "image", "mimeType": kind, "data": data} for kind, data in pictures)], failed


class Loop(Tools):
    def __init__(self, job: Job, wire: wires.Wire, say):
        super().__init__(job, wire.context)
        self.wire, self.say = wire, say

    def run(self) -> None:
        for _ in range(STEPS):
            step = self.wire.step(lambda p: self.say("text", delta=p), lambda: self.say("thinking"))
            if not step.calls:
                if not step.text.strip():
                    raise wires.Trouble("cut", f"{self.wire.name} ended without an answer. Try again, or choose another model.")
                return
            rows = []
            for c in step.calls:
                self.say("call", id=c.id, name=c.name, input=c.args or {})
                said, failed, refused = self.carry_out(c)
                if refused:
                    self.say("denied", id=c.id, name=c.name, input=c.args or {})
                rows.append((c, said, failed))
                self.say("answered", id=c.id)
            self.wire.answer(rows, self.files.pictures)
            self.files.pictures = []
        raise wires.Trouble("cut", f"{self.wire.name} went on for {STEPS} steps without coming to an end and was stopped. What it did so far stands.")


def key_of(a) -> str:
    """The service's key; "" when it goes without one."""
    key, where = os.environ.get(a.key_env, "").strip(), a.key_env
    if not key:
        try:
            key, where = a.key_file.read_bytes().decode("utf-8", "replace").strip(), a.key_file.name
        except FileNotFoundError:
            pass
        except OSError:
            raise wires.Trouble("key", f"The key for {assistants.said_name(a)} could not be read.") from None
    if key and not sends.can_be_a_key(key):
        raise wires.Trouble("key", f"What is kept as the key for {assistants.said_name(a)} is no key ({where}). Add it again in Settings.")
    if not key and a.needs_key:
        raise wires.Trouble("key", f"{assistants.said_name(a)} needs a key. Add it in Settings.")
    return key


def wire_to(a, model: str = "", context: int = 0, **more) -> wires.Wire:
    """The line to a service of this PC's settings."""
    url = assistants.url_of(a)
    if not url:
        raise wires.Trouble("away", f"{assistants.said_name(a)} has no address yet. Add it in Settings.")
    return wires.WIRES[a.wire](assistants.said_name(a), url, key_of(a), model, context, **more)


def answer(job: Job, say) -> None:
    began = time.monotonic()
    ok, why, kind = True, "", ""
    try:
        wire = wire_to(assistants.ASSISTANTS[job.who], job.model, job.context, effort=job.effort)
        wire.ready()
        say("begun", model=job.model)
        loop = Loop(job, wire, say)
        wire.begin(job.system, [wires.Said(x["role"], x["text"]) for x in job.talk], loop.tools)
        loop.run()
    except wires.Trouble as e:
        ok, why, kind = False, str(e), e.kind
        log.error("%s: %s %s", e.kind, e, e.raw)
    except Exception:  # never a traceback to the page
        log.exception("the turn failed")
        ok, why, kind = False, "The turn ended with a fault of the desk's own. Its log has the reason.", "desk"
    say("ended", ok=ok, ms=int((time.monotonic() - began) * 1000), why=why, kind=kind)


def job_of(raw: bytes) -> Job:
    given = json.loads(raw.decode("utf-8"))
    return Job(**{f.name: given[f.name] for f in fields(Job) if f.name in given})


def main(argv=None) -> int:
    """With no argument one turn, its job on stdin. --serve <job file>: that job's tools alone, as an MCP server over stdio."""
    argv = sys.argv[1:] if argv is None else argv
    logging.basicConfig(level=logging.INFO, format="agent-turn %(levelname)s %(message)s", stream=sys.stderr)
    if argv[:1] == ["--serve"]:
        fp_mcp.serve(Tools(job_of(Path(argv[1]).read_bytes())), sys.stdin.buffer, sys.stdout.buffer)
        return 0
    job = job_of(sys.stdin.buffer.read())
    out = sys.stdout.buffer

    def say(what: str, **more) -> None:
        out.write(json.dumps({"is": what, **more}, ensure_ascii=False).encode("utf-8", "replace") + b"\n")
        out.flush()
    answer(job, say)
    return 0


if __name__ == "__main__":
    sys.exit(main())
