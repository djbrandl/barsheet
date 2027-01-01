"""What answers.py asks, part by part. Each part runs in a process of its own, under answers_guard, in a folder of its own,
and gives {what was asked: what came back}. A new part goes into PARTS."""
from __future__ import annotations

import ast
import contextlib
import hashlib
import importlib.util
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

REPO = Path(__file__).resolve().parents[1]
SERVER = REPO / "scripts/film_production/desk/server.py"
RUNNER = REPO / "pipelines/film/tools/seedance_http.py"
sys.path[:0] = [str(REPO / "tests"), str(REPO / "scripts/film_production"), str(REPO / "scripts/film_production/desk")]
import answers_worlds as worlds  # noqa: E402
from answers_worlds import touch  # noqa: E402
from world_file import read_world  # noqa: E402

DESK_PORT = 8869  # the name the desk is called by; nothing listens on it: its handler is called in this process
WAIT_S = 90
STOPPED = "it stopped there"


# --------------------------------------------------------------------------- the platform, in this process
class Platform:
    def __init__(self, home: Path):
        self.home = home
        import fp
        import takes
        self.fp, self.takes = fp, takes

    def tick(self, seconds: int = 60) -> None:
        f = self.home / "clock"
        now = float(f.read_text())
        with open(f, "r+b") as fh:  # the same length: a reader never finds it empty
            fh.write(f"{now + seconds:.1f}".encode())

    def said(self, main, *argv) -> dict:
        """A command as a terminal sees it: how it ended and what it said."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main([str(x) for x in argv]) or 0
            except SystemExit as e:
                code = e.code
        got = {"exit": code}
        try:
            got["json"] = json.loads(out.getvalue())
        except ValueError:
            got["out"] = out.getvalue().splitlines()
        if err.getvalue():
            got["err"] = err.getvalue().splitlines()
        return got

    def type(self, cmd: str, world: Path, *argv) -> dict:
        return self.said(self.fp.main, cmd, world, *argv)


class _Line:
    """What http.server needs of a socket, with one request on it."""

    def __init__(self, request: bytes):
        self.request, self.answer = request, bytearray()

    def makefile(self, mode, *_):
        return io.BytesIO(self.request)

    def sendall(self, data):
        self.answer += data

    def settimeout(self, _):
        pass


class Desk:
    """The desk's own request handler, called without a socket."""

    def __init__(self, P: Platform, projects: Path, runner: list[str] | None = None):
        import server
        tools, plat = P.home / "tools", P.home / "platform"
        if not plat.is_dir():
            import scratch_desk
            scratch_desk.load_tests()
            from test_h3_run import STUB
            from test_review_run import AGY
            touch(plat / "capabilities.md", "# Capabilities\n\n## Video\n\n- Seedance 2.5 reference-to-video\n")
            touch(plat / "learnings.jsonl", "")
            for name, text in (("h3.py", STUB), ("agy.py", AGY), ("voice.txt", "made up\n")):
                touch(tools / name, text)
        at = f"http://127.0.0.1:{os.environ['ANSWERS_PORT']}"
        self.app = server.App(projects, DESK_PORT, claude_cmd=[], media_root=projects.parent, platform_dir=plat,
                              runner_cmd=runner or [sys.executable, str(REPO / "tests/fake_seedance_runner.py")],
                              routines_dir=touch(P.home / "routines/none.txt", "").parent,
                              run_options={"h3_render": str(tools / "h3.py"), "comfy": at,
                                           "reviewer_tool": str(tools / "agy.py"), "voice_api": at,
                                           "voice_key_file": str(tools / "voice.txt"), "voices_file": str(P.home / "voices.json")})
        self.handler = server.make_handler(self.app)

    def ask(self, method: str, path: str, body=None, data: bytes = b"", **headers) -> dict:
        if body is not None:
            data = json.dumps(body).encode()
        head = {"Host": f"127.0.0.1:{DESK_PORT}", "Origin": f"http://127.0.0.1:{DESK_PORT}", "Sec-Fetch-Site": "same-origin",
                "Content-Type": "application/json", "Content-Length": str(len(data)), **headers}
        line = _Line(f"{method} {path} HTTP/1.0\r\n".encode() + "".join(f"{k}: {v}\r\n" for k, v in head.items()).encode()
                     + b"\r\n" + data)
        self.handler(line, ("127.0.0.1", 1), SimpleNamespace())
        top, _, got = bytes(line.answer).partition(b"\r\n\r\n")
        kind = re.search(rb"(?im)^content-type: *([^;\r\n]+)", top)
        out = {"status": int(top.split(b" ", 2)[1])}
        if kind and kind[1] == b"application/json":
            return {**out, "json": json.loads(got)}
        return {**out, "type": kind[1].decode() if kind else None, "bytes": len(got), "sha1": hashlib.sha1(got).hexdigest()}

    def get(self, path: str) -> dict:
        return self.ask("GET", path)

    def post(self, path: str, body=None, **kw) -> dict:
        return self.ask("POST", path, body, **kw)


def settle(folder: Path, at: float) -> None:
    """Every file as old as the frozen clock says: how the desk tells that a world changed is a file's time and size."""
    for f in folder.rglob("*"):
        os.utime(f, (at, at))


# --------------------------------------------------------------------------- the routes, from the desk's own code
def routes(source: str) -> dict:
    """{"read": {path: [the words it takes after ?]}, "write": [path]}: what do_GET, _api_get, _world_get and _api_post compare a request
    with. A world's routes start with */."""
    tree = ast.parse(source)
    fns = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in ("do_GET", "_api_get", "_world_get", "_api_post")}

    def words(node) -> set[str]:
        out = set()
        for n in ast.walk(node):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get" \
                    and isinstance(n.func.value, ast.Name) and n.func.value.id == "q" and n.args and isinstance(n.args[0], ast.Constant):
                out.add(n.args[0].value)
            elif isinstance(n, ast.Compare) and isinstance(n.left, ast.Constant) and isinstance(n.left.value, str) \
                    and isinstance(n.comparators[0], ast.Name) and n.comparators[0].id == "q":
                out.add(n.left.value)
            elif isinstance(n, ast.Name) and n.id == "film":
                out.add("film")
        return out

    def named(fn) -> dict:
        found = {}
        for n in ast.walk(fn):
            if isinstance(n, ast.If) and isinstance(n.test, ast.Compare) and isinstance(n.test.left, ast.Name) \
                    and n.test.left.id in ("path", "sub"):
                pre = "*/" if n.test.left.id == "sub" else ""
                for c in ast.walk(n.test.comparators[0]):
                    if isinstance(c, ast.Constant) and isinstance(c.value, str):
                        found[pre + c.value] = set().union(*(words(x) for x in n.body))
            elif isinstance(n, ast.If) and isinstance(n.test, ast.Call) and isinstance(n.test.func, ast.Attribute) \
                    and n.test.func.attr == "startswith" and isinstance(n.test.args[0], ast.Constant):
                found[n.test.args[0].value] = set()
            elif isinstance(n, ast.Dict) and n.keys and all(isinstance(k, ast.Constant) and isinstance(k.value, str) for k in n.keys):
                parent = "" if n.keys[0].value[:1] == "/" else "*/"
                calls = ast.Lambda if fn.name in ("_api_get", "_world_get") else (ast.Attribute, ast.Tuple)
                if all(isinstance(v, calls) for v in n.values):
                    found.update({parent + k.value: words(v) for k, v in zip(n.keys, n.values)})
        return found

    read = {}
    for name in ("do_GET", "_api_get", "_world_get"):
        read.update(named(fns[name]) if name in fns else {})
    return {"read": {k: sorted(v) for k, v in sorted(read.items()) if k != "/api/"},
            "write": sorted(named(fns["_api_post"])) if "_api_post" in fns else []}


# --------------------------------------------------------------------------- what is asked of a world
def keys_of(d: dict) -> list[str]:
    """Every item of a ledger by the key the desk uses, read from the file and not through the platform."""
    out = ["project", "story", "script", "song"]
    for f in d.get("films") or []:
        out += [f"film:{f['id']}", f"film:{f['id']}/story", f"film:{f['id']}/script"]
    for sc in d.get("scenes") if isinstance(d.get("scenes"), list) else []:
        out += [f"scene:{sc['id']}", f"timeline:{sc['id']}"] + [f"rung:{sc['id']}/{k}" for k in ("beats", "plan", "stills", "blockout")]
        out += [f"shot:{x['id']}" for x in sc.get("shots") or []]
        for j in sc.get("jobs") or []:
            out += [f"job:{j['id']}"] + [f"take:{j['id']}/{t['n']}" for t in j.get("takes") or []]
        out += [f"audio:{sc['id']}/{x['id']}" for x in sc.get("audio") or []] + [f"line:{sc['id']}/{x['id']}" for x in sc.get("lines") or []]
    bible = d.get("bible") or {}
    out += [f"cast:{n}" for n in bible.get("cast") or {}] + [f"location:{n}" for n in bible.get("locations") or {}]
    return out + [f"library:{x['id']}" for x in d.get("library") or []] + ["ref:hall.png", "take:nobody/1", "nonsense"]


class Asked:
    """The values each word after ? is asked with, for one world."""

    def __init__(self, world: Path):
        try:
            d = read_world(world)
        except (OSError, ValueError):
            d = {}
        scenes = d.get("scenes") if isinstance(d.get("scenes"), list) else []
        jobs = [j["id"] for sc in scenes for j in sc.get("jobs") or []]
        files = sorted(f.relative_to(world).as_posix() for f in world.rglob("*") if f.is_file())
        folders = sorted({p for f in files for p in [Path(f).parent.as_posix()] if p != "."})
        log = [e["n"] for e in d.get("log") or [] if isinstance(e.get("n"), int)] or list(range(1, len(d.get("log") or []) + 1))
        self.jobs, self.files, self.films = jobs, files, [f["id"] for f in d.get("films") or []] or ["f01"]
        self.values = {
            "film": [None, *self.films, "f99"], "scene": [None, *(sc["id"] for sc in scenes), "s99"],
            "path": [None, "../elsewhere/private.txt", "nothing.txt", *files, *folders], "job": [None, *jobs, "nobody"],
            "id": [None, *jobs, "nobody"], "key": [None, *keys_of(d)], "item": [None, *keys_of(d)],
            "before": [None, *(str(n) for n in log[len(log) // 2:][:1]), "x"], "n": [None, "0", "99999", "x", *(str(n) for n in log)],
            "measure": [None, ""]}

    def queries(self, words: list[str]) -> list[str]:
        """Each word through its values while the others keep their first; the last word that is none of ours gets one."""
        out = [""]
        for w in words:
            for v in self.values.get(w, [None, "x1"]):
                if v is not None:
                    out.append(f"?{w}={quote(v, safe='/:')}")
        if set(words) == {"item", "before"} and len(self.values["before"]) > 2:
            out += [f"?item={quote(k, safe='/:')}&before={self.values['before'][1]}" for k in self.values["item"][1:12]]
        return list(dict.fromkeys(out))


PRICES = [f"?seconds={s}&res={r}&guide={g}&runs={n}&route={route}" for s, r, g, n, route in (
    (5, "480p", 0, 1, "fal"), (5, "720p", 5, 3, "fal"), (12.5, "1080p", 0, 1, "fal"), (5, "480p", 5, 1, "replicate"),
    (5, "480p", 0, 1, "wavespeed"), (0, "480p", 0, 1, "fal"), (5, "9p", 0, 1, "fal"))] + ["", "?seconds=5"]


ASKS = "/api/assistants/models"  # asks programs and services outside the desk, with their keys: a run may not, and what they say changes


def read_desk(P: Platform, projects: Path, names: list[str], known: dict, everywhere: bool = True) -> dict:
    """Every read route but ASKS, those the record knew and those the code has now, for each world."""
    desk, out = Desk(P, projects), {}
    for route, words in known.items():
        if route.startswith("*/"):
            for name in names:
                for q in Asked(projects / name).queries(words):
                    path = f"/api/projects/{name}" + (f"/{route[2:]}" if route != "*/" else "") + q
                    out[f"GET {path}"] = desk.get(path)
        elif route == "/media/":
            for name in names:
                for f in [x for x in Asked(projects / name).files if not x.endswith(".json")][:12] + ["production.json", "nothing.png"]:
                    out[f"GET /media/{name}/{f}"] = desk.get(f"/media/{name}/{quote(f)}")
        elif route == "/media-root/":
            for f in ("elsewhere/private.txt", "nothing.png"):
                out[f"GET /media-root/{f}"] = desk.get(f"/media-root/{f}")
        elif everywhere and route != ASKS:
            for q in PRICES if route == "/api/price" else Asked(projects).queries(words):
                out[f"GET {route}{q}"] = desk.get(route + q)
    if everywhere:
        for path in ("/api/nothing", "/api/projects/nobody", "/api/projects/nobody/run"):
            out[f"GET {path}"] = desk.get(path)
    desk.app.shutdown()
    return out


def read_fp(P: Platform, projects: Path, names: list[str]) -> dict:
    out = {}
    for name in names:
        w, asked = projects / name, Asked(projects / name)
        films = [(), *(("--film", f) for f in (*asked.films, "f99"))]
        typed = [("verify",), ("history", "--limit", "9999"), ("history", "--limit", "9999", "--json"), ("history", "--item", "film:f01"),
                 *((c, *more, *film) for c in ("status", "ready", "affected") for more in ((), ("--json",)) for film in films),
                 *(("next", *film) for film in films), *(("background", *film) for film in films),
                 *((c, "list") for c in ("film", "scene", "cast", "location", "ref", "lock", "learn", "flag", "report", "continuity")),
                 *((c, sc, "list") for c in ("line", "audio") for sc in asked.values["scene"][1:]),
                 *((c, j, *more) for j in (*asked.jobs, "nobody") for c in ("sends", "package") for more in ((), ("--json",))
                   if (c, more) != ("package", ("--json",)))]
        for cmd, *argv in typed:
            out[" ".join(["fp", cmd, name, *argv])] = P.type(cmd, w, *argv)
        out[f"takes.py log {name} show"] = P.said(P.takes.main, "log", w, "show")
        for j in asked.jobs:
            out[f"takes.py check {name} {j}"] = P.said(P.takes.main, "check", w, "--job", j, "--seconds", "5", "--res", "480p")
    return out


# --------------------------------------------------------------------------- the parts
OLD = ["old1", "old2", "old3", "old4"]
GROUPS = {"scratch": ["alpha", "h3demo", "doors"], "rich": ["rich"], "older": [*OLD, "broken", "shape", "no_ledger"], "opened": ["opened"]}


def build(P: Platform, ctx) -> dict:
    """The worlds, once; every other part takes a copy."""
    projects = P.home / "projects"
    projects.mkdir()
    worlds.scratch(P, projects)
    r = worlds.rich(P, projects)
    worlds.opened(P, projects, r)
    for v in range(1, 5):
        worlds.old(projects, v)
    worlds.broken(projects)
    at = float((P.home / "clock").read_text())
    settle(P.home / "projects", at)
    settle(P.home / "backups", at)
    return {f"world {d.name}": {"files": {f.relative_to(d).as_posix(): [f.stat().st_size, hashlib.sha1(f.read_bytes()).hexdigest()]
                                          for f in sorted(d.rglob("*")) if f.is_file() and f.name != "production.json"},
                                "ledger": ledger(d)}
            for d in sorted(projects.iterdir()) if d.name != ".lock" and d.is_dir()}


def copy_of_worlds(P: Platform, ctx) -> Path:
    for name in ("projects", "elsewhere", "backups"):
        shutil.copytree(ctx.worlds / name, P.home / name, copy_function=shutil.copy2)
    settle(P.home / "projects", ctx.settled)
    return P.home / "projects"


def ledger(world: Path):
    f = world / "production.json"
    if not f.is_file():
        return None
    text = f.read_text(encoding="utf-8")
    try:
        return {"saved": json.loads(text), "form": form(text)}
    except ValueError:
        return {"text": text}


def form(text: str) -> str:
    """How a ledger is written, beyond what it says: the order of its keys and its spacing. Values are left out of it, so a
    masked one does not show here."""
    d = json.loads(text)

    def order(x):
        return [[k, order(v)] for k, v in x.items()] if isinstance(x, dict) else [order(v) for v in x] if isinstance(x, list) else 0
    plain = json.dumps(d, indent=2, ensure_ascii=False)
    return hashlib.sha1(json.dumps(order(d)).encode()).hexdigest() + (" as json.dumps writes it" if text.rstrip("\n") == plain else
                                                                      " in another form") + f", {len(text) - len(text.rstrip())} at the end"


def reads(P: Platform, ctx) -> dict:
    return read_desk(P, copy_of_worlds(P, ctx), GROUPS[ctx.arg], ctx.routes, everywhere=ctx.arg == "rich")


def typed(P: Platform, ctx) -> dict:
    return read_fp(P, copy_of_worlds(P, ctx), [n for g in GROUPS.values() for n in g])


def world(P: Platform, ctx) -> dict:
    """A world that exists: a copy of the copy answers.py made, which left its key files out."""
    projects = P.home / "projects"
    shutil.copytree(ctx.world, projects / ctx.world.name)
    settle(projects, ctx.settled)
    if ctx.arg == "fp":
        return read_fp(P, projects, [ctx.world.name])
    return read_desk(P, projects, [ctx.world.name], ctx.routes)


# ---- writes
def steps(w: Path) -> list[tuple]:
    f = lambda rel, text: str(touch(w / rel, text))  # noqa: E731
    return [
        ("project", "set", "--title", "Rich World II", "--bpm", "96"),
        ("project", "set", "--background", "They were friends once.", "--length", "50"),
        ("film", "set", "f01", "--about", "a dance", "--budget", "12.25"),
        ("film", "add", "--title", "Fourth"),
        ("film", "fork", "f02", "--title", "The Stair, again"),
        ("scene", "add", "s09", "--name", "Nine", "--film", "f02"),
        ("scene", "set", "s01", "--name", "The long hall", "--motion", "chain", "--order", "7"),
        ("shot", "s01", "set", "sh010", "--cast", "", "--size", "wide", "--range", "0", "2.25"),
        ("shot", "s01", "add", "sh050", "--range", "12", "14", "--location", "Yard"),
        ("shot", "s01", "remove", "sh050"),
        ("shot", "s01", "remove", "sh030"),  # refused: a job has it
        ("continuity", "set", "s02", "--time", "night"),
        ("cast", "set", "Ann", "--height", "short", "--voice-id", "vAnn"),
        ("cast", "add", "Bo", "--about", "a boy"),
        ("cast", "state", "Ann", "locked"),
        ("location", "set", "Hall", "--about", "a long hall"),
        ("location", "add", "Attic", "--about", "low beams"),
        ("ref", "set", "r001", "--tags", "warm,lamp"),
        ("ref", "want", "--kind", "image", "--about", "dusk"),
        ("ref", "state", "r001", "locked"),
        ("lock", "set", "K001", "--text", "50mm"),
        ("lock", "remove", "K002"),
        ("line", "s01", "set", "l02", "--text", "Who?", "--at", "2.5"),
        ("line", "s01", "remove", "l03"),
        ("audio", "s01", "set", "a01", "--mute", "on", "--gain", "-3"),
        ("audio", "s01", "remove", "a03"),
        ("job", "s01", "add", "j9", "--duration", "4", "--shots", "sh010"),
        ("art", "j9", "prompt", "add", f("jobs/j9/prompt.txt", "A hall.\n")),
        ("job", "s01", "set", "j2", "--duration", "8"),
        ("job", "s01", "ref", "j1", "set", "r001", "--new-role", "look"),
        ("job", "s01", "ref", "j1", "remove", "r002"),
        ("job", "s01", "segment", "j4", "set", "1", "--seed", "99"),
        ("package", "j1", "--write"),
        ("take", "j2", "add", f("jobs/j2/take_2.mp4", "clip 3 new\n"), "--usd", "0.85", "--request-id", "req-j2-2"),
        ("take", "j3", "1", "approve", "--note", "yes"),
        ("take", "j1", "2", "reject", "--symptom", "identity", "--note", "not her"),
        ("take", "j3", "1", "price", "--usd", "0.8"),
        ("note", "j1", "--text", "slower"),
        ("review", "film:f01", "story", "v2", "keep"),
        ("review", "film:f01", "story", "v1", "use"),
        ("art", "film:f01", "story", "add", f("story/f01/story_v003.md", "# story\n\nThird.\n"), "--note", "third"),
        ("art", "film:f01", "script", "retire", "v1", "--note", "old"),
        ("plan", "s02", "add", f("scenes/s02/plan_v002.md", worlds.PLAN.replace("menace", "dread"))),
        ("flag", "add", "--item", "scene:s01", "--text", "too dark"),
        ("flag", "set", "F001", "--state", "ignored"),
        ("learn", "add", "--text", "stairs go down"),
        ("report", "add", "--item", "take:j6/1", "--by", "gemini", "--file", f("takes/reviews/j6_1.md", "# Report\n\nA car.\n"),
         "--of", "jobs/j6/take_1.mp4"),
        ("cost", "add", "--usd", "1.75", "--what", "a voice", "--job", "j6"),
        ("gate", "finish", "pass", "--film", "f01"),
        ("bible", "set", "lessons", "memory:doors"),
        ("scene", "set", "s04", "--film", "f01"),
        ("job", "s01", "set", "j1", "--duration", "-1"),  # refused: nothing is written
        ("shot", "s01", "set", "sh999", "--size", "wide"),
        ("take", "j1", "9", "approve"),
        ("ref", "remove", "r001"),
        ("scene", "remove", "s04"),
        ("film", "remove", "f04"),
    ]


def changed(was: dict, now: dict) -> dict:
    """What a write did to the ledger, its log left out (it is given on its own)."""
    from answers import differences
    bare = lambda d: {k: v for k, v in d.items() if k not in ("log", "updated")}  # noqa: E731
    return {path: {"before": a, "after": b} for path, a, b in differences(bare(was), bare(now))}


def after(w: Path, was: dict) -> tuple[dict, dict]:
    now = worlds.led(w)
    return now, {"ledger": changed(was, now), "log": now["log"][len(was["log"]):], "form": form((w / "production.json").read_text(encoding="utf-8")),
                 **({} if now["log"][:len(was["log"])] == was["log"] else {"the log before": "is not what it was"})}


def writes(P: Platform, ctx) -> dict:
    projects = copy_of_worlds(P, ctx)
    w, out = projects / "rich", {}
    todo, first = steps(w), worlds.led(w)
    was = first
    for i, (cmd, *argv) in enumerate(todo, 1):
        P.tick()
        said = P.type(cmd, w, *argv)
        now, did = after(w, was)
        words = " ".join(x if len(x) < 40 else x[:37] + "..." for x in (cmd, *(a.replace(str(w), "") for a in argv)))
        out[f"write {i:02} fp {words}"] = {**said, **did}
        was = now
    out["write, the whole ledger after them"] = ledger(w)
    desk = Desk(P, projects)
    ns = [e["n"] for e in was["log"][len(first["log"]):]]
    for n in ns:  # each as it stands under the later ones: what may go back, and what stops it
        out[f"revert, the page before {n}"] = desk.get(f"/api/projects/rich/activity/preview?n={n}")
    desk.app.shutdown()
    for n in reversed(ns):
        P.tick()
        said = P.type("revert", w, n)
        was, did = after(w, was)
        out[f"revert {n}"] = {**said, **did}
    out["revert, what is not as it was before the first write"] = changed(first, was)
    out["revert, the files of the world"] = files_of(w)
    for v in (1, 4):  # an older ledger is saved as today's by its first write
        o = projects / f"old{v}"
        said = P.type("note", o, "s01", "--text", "again")
        out[f"write to old{v}"] = {**said, "ledger": ledger(o)}
    return out


def files_of(w: Path) -> list[str]:
    return sorted(f.relative_to(w).as_posix() for f in w.rglob("*") if f.is_file() and f.suffix not in (".lock", ".tmp"))


def presses(P: Platform, ctx) -> dict:
    """What the director's page sends, but for the runs."""
    projects = copy_of_worlds(P, ctx)
    desk, w, out = Desk(P, projects), projects / "rich", {}
    was = worlds.led(w)
    # a press that holds {x} takes it from the answer before
    todo = [("set", {"op": "scene.set", "sid": "s01", "name": "The hall at night"}),
            ("set", {"op": "shot.set", "scene": "s01", "id": "sh010", "size": "wide"}),
            ("set", {"op": "job.set", "scene": "s01", "id": "j2", "duration": 4}),
            ("set", {"op": "film.set", "fid": "f01", "budget": 20}),
            ("set", {"op": "line.add", "scene": "s02", "who": "Ann", "text": "Who is there?"}),
            ("set", {"op": "text.new", "scope": "film:f01", "kind": "story", "text": "# story\n\nA new one.\n"}),
            ("set", {"op": "ref.set", "id": "r001", "about": "her face"}),
            ("set", {"op": "nothing"}),
            ("takes/cap", {"job": "j6", "usd": 7.5}), ("takes/verdict", {"job": "j3", "take": 1, "verdict": "approve"}),
            ("takes/note", {"job": "j3", "take": 1, "text": "hold", "t": 1.5}),
            ("takes/judge", {"job": "j1", "take": 2, "win": "the door"}),
            ("review", {"scope": "film:f01", "kind": "story", "v": "v1", "act": "use"}),
            ("note", {"scope": "s02", "text": "darker"}), ("cast", {"name": "Bo", "colour": "red"}),
            ("location", {"name": "Attic", "plate": "refs/stray.png"}),
            ("board", {"shot": "sh020", "file": "refs/_inbox/new one.png"}),
            ("audio", {"scene": "s02", "kind": "sfx", "file": "audio/s01/creak.wav", "at": 1}),
            ("audio/set", {"scene": "s01", "id": "a01", "gain": -9}), ("audio/remove", {"scene": "s01", "id": "a03"}),
            ("check", {"job": "j1", "seconds": 5, "res": "480p"}), ("check", {"job": "j6", "seconds": 90, "res": "1080p"}),
            ("local/prepare", {"job": "j4"}), ("review/prepare", {"key": "take:j1/2"}), ("voice/prepare", {"scene": "s01"}),
            ("voice/prepare", {"scene": "s01", "lines": ["l01"]})]
    for i, (route, body) in enumerate(todo, 1):
        P.tick()
        said = desk.post(f"/api/projects/rich/{route}", body)
        if isinstance(said.get("json"), dict) and "rev" in said["json"]:
            said["json"]["rev"] = "<when it was written>"
        was, did = after(w, was)
        out[f"press {i:02} {route} {json.dumps(body)}"] = {**said, **did}
    P.tick()
    out["press upload"] = desk.post("/api/projects/rich/upload?name=late.png", data=worlds.png(20, 20), **{"Content-Type": "image/png"})
    out["press, the files of the world"] = files_of(w)
    out["press, the take log"] = [json.loads(x) for x in (w / "takes/log.jsonl").read_text(encoding="utf-8").splitlines()]
    desk.app.shutdown()
    return out


# ---- the hashes a press confirms
def marks(P: Platform, ctx) -> dict:
    projects = copy_of_worlds(P, ctx)
    desk, fp, out = Desk(P, projects), P.fp, {}
    for name in ("alpha", "h3demo", "doors", "rich", "opened"):
        w = projects / name
        for jid in Asked(w).jobs:
            jd = w / "jobs" / jid
            if (jd / "job.json").is_file():
                spec = json.loads((jd / "job.json").read_text(encoding="utf-8"))
                got = {k: (f, fp.file_sha1(f) if f.is_file() else None) for k, f in fp.job_json_files(jd, spec).items()}
                try:
                    out[f"the mark of a paid take, {name} {jid}"] = fp.run_mark(jd, spec["route"], spec, got)
                except Exception as e:  # noqa: BLE001  what it does with a file that is gone is an answer too
                    out[f"the mark of a paid take, {name} {jid}"] = f"{type(e).__name__}: {e}"
            if worlds.job_of(worlds.led(w), jid).get("target") == "h3" or jid == "j_a":  # the last: refused, a paid job
                P.tick()
                shown = desk.post(f"/api/projects/{name}/local/prepare", {"job": jid})
                out[f"the mark of a local render, {name} {jid}"] = shown
                mark = {**(shown.get("json", {}).get("mark") or {}), "the prompt": "0" * 40}
                out[f"a local render that is not as shown, {name} {jid}"] = desk.post(
                    f"/api/projects/{name}/local/prepare", {"job": jid, "mark": mark})
    desk.app.shutdown()
    return out


# ---- paid runs, against stand-ins
def paid_world(P: Platform, home: Path) -> Path:
    w = home / "projects/w"
    do = worlds.Hand(P, w)
    do("init", "--title", "W")
    do("film", "set", "f01", "--title", "One", "--budget", "20")
    do("scene", "add", "s01", "--name", "The hall", "--film", "f01")
    for sid, a, b in (("sh1", 0, 2), ("sh2", 2, 5)):
        do("shot", "s01", "add", sid, "--range", a, b)
    do("ref", "add", touch(w / "refs/ann.png", worlds.png(640, 640)), "--about", "her")
    for jid in ("j", "k"):
        do("job", "s01", "add", jid, "--shots", "sh1,sh2", "--duration", "5", "--target", "seedance", "--route", "fal-seedance")
        do("art", jid, "prompt", "add", touch(w / f"jobs/{jid}/prompt.txt", "The woman of image_1 opens a door.\n"))
        do("job", "s01", "ref", jid, "add", "r001", "--role", "character")
        do("package", jid, "--write")
        do.log("cap", "--job", jid, "--usd", "30")
    return w


def _no_lines_yet(said: dict) -> dict:
    """What a run had printed by the moment its start was answered hangs on the PC; the whole of it is in the next look."""
    run = said.get("json", {}).get("run") or {}
    if run.get("state") == "running":
        run.pop("lines", None)
    return said


class Paid:
    """One world and its desk; press() is the director's price check and start."""

    def __init__(self, P: Platform, home: Path, live: bool):
        self.P, self.w, self.live = P, paid_world(P, home), live
        self.jd = self.w / "jobs/j"
        self.desk = Desk(P, home / "projects", [sys.executable, str(REPO / "tests/answers.py"), "_runner"] if live else None)
        self.settle()

    def settle(self) -> None:
        """How long the price check's program took on this PC is not an answer: its row says 2 s from here on."""
        f = self.w / "takes/runs/times.jsonl"
        if f.is_file():
            rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()]
            rows = [{**x, "seconds": 2.0} if x.get("kind") == "check" and isinstance(x.get("seconds"), float) else x for x in rows]
            f.write_text("".join(json.dumps(x) + "\n" for x in rows), encoding="utf-8")
        settle(self.w, float((self.P.home / "clock").read_text()))

    def post(self, route: str, body: dict) -> dict:
        return self.desk.post(f"/api/projects/w/{route}", body)

    def ended(self) -> None:
        end = time.monotonic() + WAIT_S
        while True:
            run = self.desk.get("/api/projects/w/run")["json"]
            if (run["run"] or {}).get("state") != "running" and not run["busy"]:
                return
            if time.monotonic() > end:
                raise RuntimeError(f"a stand-in run did not end in {WAIT_S} s")
            time.sleep(0.05)

    def prepare(self, job="j", **mark) -> dict:
        self.P.tick()
        self.settle()
        shown = self.desk.get(f"/api/projects/w/takes/check-facts?job={job}")
        return self.post("run/prepare", {"job": job, "mark": {**(shown.get("json", {}).get("mark") or {}), **mark}})

    def press(self, mode="ok", before_start=lambda: None, usd=None) -> dict:
        os.environ["FAKE_RUNNER_MODE"] = "ok"
        asked = self.prepare()
        out = {"prepare": asked}
        q = asked.get("json", {}).get("quote")
        if q:
            before_start()
            os.environ["FAKE_RUNNER_MODE"] = mode
            out["start"] = self.post("run/start", {"quote": q["id"], "confirm_usd": usd or q["usd"], "label": "performance"})
            self.ended()
            _no_lines_yet(out["start"])
        return out

    def fetch(self, rid: str, mode="ok", **take) -> dict:
        self.P.tick()
        os.environ["FAKE_RUNNER_MODE"] = mode
        out = self.post("run/resume", {"job": "j", "request_id": rid, **take})
        self.ended()
        return _no_lines_yet(out)

    def typed(self, *argv, mode="ok") -> dict:
        """The runner as a terminal starts it, past the desk."""
        self.P.tick()
        r = subprocess.run([*self.desk.app.paid.runner_cmd, str(self.jd), *argv], capture_output=True, stdin=subprocess.DEVNULL,
                           timeout=WAIT_S, env={**os.environ, "FAKE_RUNNER_MODE": mode})
        out, err = (x.decode("utf-8", "replace").splitlines() for x in (r.stdout, r.stderr))
        return {"exit": r.returncode, "out": out, "err": err}

    def not_made(self, n: int) -> dict:
        self.P.tick()
        return self.post("run/not-made", {"job": "j", "take": n})

    def id_of(self, n: int) -> str:
        return json.loads((self.jd / f"take_{n}.json").read_text(encoding="utf-8")).get("prediction_id") or "none"

    def look(self) -> dict:
        """What the job, the waiting list and the money say now, and what lies on disk."""
        self.settle()
        get = lambda p: self.desk.get(p)["json"]  # noqa: E731
        w = "/api/projects/w"
        out = {k: get(p) for k, p in (("run", f"{w}/run"), ("job", f"{w}/job?id=j"), ("money", f"{w}/spend"), ("waiting", "/api/waiting"),
                                      ("takes", f"{w}/takes"), ("worlds", "/api/projects"), ("check", f"{w}/takes/check-facts?job=j"))}
        out["fp status"] = self.P.type("status", self.w)
        out["fp off_ledger"] = self.P.fp.off_ledger(self.P.fp.Ledger(str(self.w)).load())
        out["takes.py check"] = self.P.said(self.P.takes.main, "check", self.w, "--job", "j", "--seconds", "5", "--res", "480p")
        out["the ledger's job"] = worlds.job_of(worlds.led(self.w), "j")
        out["log"] = worlds.led(self.w)["log"][-3:]
        out["files"] = {}
        for f in sorted((*self.jd.iterdir(), *(self.w / "takes").rglob("*"))):
            if f.is_file() and f.suffix not in (".lock", ".tmp"):
                try:
                    text = f.read_text(encoding="utf-8")
                except (OSError, ValueError):
                    text = "cannot be read"
                try:
                    text = json.loads(text) if f.suffix == ".json" else [json.loads(x) for x in text.splitlines()] if f.suffix == ".jsonl" else text
                except ValueError:
                    pass
                out["files"][f.relative_to(self.w).as_posix()] = text
        return out


@contextlib.contextmanager
def held(f: Path):
    """The file as another program holds it: there, and not to be opened."""
    if os.name != "nt":  # a folder of that name cannot be opened as a file
        data = f.read_bytes()
        f.unlink()
        f.mkdir()
        yield
        f.rmdir()
        f.write_bytes(data)
        return
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = ctypes.c_void_p
    k.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    h = k.CreateFileW(str(f), 0x80000000, 0, None, 3, 0x80, None)
    if h in (None, ctypes.c_void_p(-1).value):
        raise OSError(f"{f.name} could not be held")
    try:
        yield
    finally:
        k.CloseHandle(ctypes.c_void_p(h))


def paid(P: Platform, ctx) -> dict:
    """The scenarios of ctx.arg ("test ok" ...): the desk's presses against a stand-in runner, or against the real runner
    whose network is a stand-in. After each press: how it answered and what the platform says."""
    kind, _, which = ctx.arg.partition(" ")
    out = {}
    for name in which.split(","):
        s = Paid(P, P.home / name, kind == "live")
        here = {}

        def step(words: str, answer=None, here=here, s=s):
            here[words] = {"answer": answer, **s.look()}

        try:
            SCENARIOS[name](s, step)
        except Exception as e:  # noqa: BLE001  a rebuilt platform may not come as far as this one: that is an answer
            here[STOPPED] = f"{type(e).__name__}: {e}"
        s.desk.app.shutdown()
        out.update({f"{kind} runner, {name}: {k}": v for k, v in here.items()})
    return out


def _ok(s, step):
    step("before", s.prepare())
    step("asked and answered", s.press())
    step("a second take", s.press())
    step("the first approved", s.post("takes/verdict", {"job": "j", "take": 1, "verdict": "approve"}))


def _unclear(s, step):
    step("no answer", s.press("noanswer"))
    step("the next one is refused", s.prepare())
    step("another job goes on", s.prepare("k"))
    step("closed as not made", s.not_made(1))
    step("closed twice", s.not_made(1))
    step("asked again and answered", s.press())


def _found(s, step):
    step("no answer", s.press("noanswer"))
    step("an id the provider does not know", s.fetch("found-0", "unknown", take=1))
    step("found by its id", s.fetch("found-1", take=1))
    step("the same id again", s.fetch("found-1", take=1))


def _failed(s, step):
    step("sent, and not fetched", s.press("fail"))
    step("the next one is refused", s.prepare())
    step("fetched later", s.fetch(s.id_of(1)))
    step("a request nobody made", s.fetch("nobody-1"))


def _damaged(s, step):
    step("no answer", s.press("noanswer"))
    f = s.jd / "take_1.json"
    good = f.read_bytes()
    f.write_bytes(good[:40])
    step("its record damaged", s.prepare())
    step("a damaged one is not fetched", s.fetch("found-1", take=1))
    step("set aside", s.not_made(1))
    s.press("fail")
    (s.jd / "take_2.json").write_bytes(b"[]")
    step("a sent one damaged", s.prepare())


def _held(s, step):
    s.press("noanswer")
    with held(s.jd / "take_1.json"):
        step("held by another program", s.prepare())
        step("not closed while it is held", s.not_made(1))
    step("let go", s.prepare())
    s.not_made(1)
    s.press("fail")
    with held(s.jd / "take_2.json"):
        step("a sent one held", s.prepare())
    lock = s.P.fp.send_lock(s.jd)
    touch(s.jd / "take_3.json", (s.jd / "take_1.json").read_text(encoding="utf-8").replace('"cleared"', '"was cleared"'))
    assert lock.acquire(1)
    try:
        step("its run still waits", s.prepare())
        step("not closed while its run waits", s.not_made(3))
    finally:
        lock.release()


def _refused(s, step):
    step("refused by the provider", s.press("refused"))
    step("another price than the one shown", s.press(usd=0.01))
    step("changed after the check", s.press(before_start=lambda: touch(s.jd / "prompt.txt", "Another one.\n")))
    step("not what the page showed", s.prepare(**{"the prompt": "0" * 40}))


def _away(s, step):
    s.press("noanswer")
    asked = json.loads((s.jd / "take_1.json").read_text(encoding="utf-8"))["asked"]["id"]
    s.not_made(1)
    s.press("fail")
    rid = s.id_of(2)
    worlds.asked(s.w, "j", 3, asked={"id": "ask-3", "at": "2026-11-20T10:00:00Z", "what": "5 s at 480p", "usd": 1.1})
    touch(s.w / "takes/runs" / s.P.fp.OPENED, json.dumps({asked: "the first world", rid: "the first world", "ask-3": "the first world"}))
    step("requests of the world it was opened from", s.prepare())
    step("one of them is not fetched here", s.fetch(rid))
    touch(s.w / "takes/runs" / s.P.fp.OPENED, "{")
    step("whose they are cannot be read", s.prepare())


def _odd(s, step):
    step("the id is said and not written", s.press("unwritten"))
    s.not_made(1)
    step("the video came, the ledger did not hear", s.press("noledger"))
    step("it is registered", s.fetch(s.id_of(2)))
    step("no answer at all, nothing written", s.press("notake"))


def _typed(s, step):
    """The runner's own checks, which hold when the job changes between the press and the request."""
    spec = json.loads((s.jd / "job.json").read_text(encoding="utf-8"))
    past_lint = "--lint-override=a test"

    def go(*argv, mode="ok", usd=spec["price"]["usd"]):
        return s.typed("--go", f"--confirmed={json.dumps({'usd': usd, 'mark': mark})}", past_lint, *argv, mode=mode)

    mark = s.desk.get("/api/projects/w/takes/check-facts?job=j")["json"]["mark"]
    step("the check", s.typed())
    step("another price than was confirmed", go(usd=0.01))
    step("no answer", go(mode="noanswer"))
    step("the next one is not sent", go())
    step("the first was not made, and this one is sent", go("--not-made", "1", mode="noanswer"))
    worlds.asked(s.w, "j", 3)
    step("an id, and two requests it may be of", s.typed("--resume", "found-1"))
    step("the id is that of the second", s.typed("--resume", "found-1", "--take", "2"))
    s.not_made(3)
    touch(s.jd / "prompt.txt", "Another one.\n")
    step("the prompt changed after it was confirmed", go())


SCENARIOS = {f.__name__[1:]: f for f in (_ok, _unclear, _found, _failed, _damaged, _held, _refused, _away, _odd, _typed)}
PARTS = {**{f"reads {g}": reads for g in GROUPS}, "fp": typed, "writes": writes, "presses": presses, "marks": marks,
         **{f"paid {kind} {which}": paid for kind, sets in (
             ("test", ("ok,unclear", "found,failed", "damaged,held", "refused,away", "odd")),
             ("live", ("ok,refused", "unclear,typed", "found,failed", "damaged,held"))) for which in sets}}


# --------------------------------------------------------------------------- the real runner, its network a stand-in
def runner(argv: list[str]) -> None:
    """seedance_http.py as the desk starts it, in a process of its own. FAKE_RUNNER_MODE says how the provider answers."""
    import scratch_desk
    scratch_desk.load_tests()
    import test_seedance_http as t
    spec = importlib.util.spec_from_file_location("seedance_http", RUNNER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mode, net = os.environ.get("FAKE_RUNNER_MODE", "ok"), t.Net()
    n = len(list(Path(argv[0]).glob("take_*.json"))) + 1  # an id of its own for each request of the job
    at = f"https://queue.fal.run/x/requests/request-{n:04}"
    net.answer = {"noanswer": net.RequestException("x"), "refused": t.Answer({"detail": "bad"}, status=422)}.get(
        mode, t.Answer({"request_id": at.rpartition("/")[2], "status_url": at + "/status", "response_url": at}))
    net.down = mode in ("fail", "unknown")
    sys.modules["requests"] = net
    mod.probe = lambda f: {"streams": [{"codec_type": "video", "codec_name": "png", "width": 640, "height": 640, "r_frame_rate": "24/1"}],
                           "format": {"duration": "5"}}
    sys.argv = [str(RUNNER), *argv]
    mod.main()


def run_part(name: str, home: Path, ctx) -> dict:
    logging.disable(logging.CRITICAL)
    P = Platform(home)
    exec(os.environ.get("ANSWERS_FAULT", ""), {"P": P, "fp": P.fp})  # test_answers.py puts a fault in here, to see it found
    if name == "worlds":
        return build(P, ctx)
    if name.startswith("world "):
        ctx.arg = name.removeprefix("world ")
        return world(P, ctx)
    ctx.arg = name.partition(" ")[2]
    return PARTS[name](P, ctx)
