"""Did an answer of the platform change? Run by hand around a rebuild that must change none.

    py -3.13 tests/answers.py record <folder>  [--world <path of a world folder>]     in the copy as it was
    py -3.13 tests/answers.py compare <folder> [--world <path of a world folder>]     in the copy that was changed

record builds the same made-up worlds in a temp folder (answers_worlds.py), asks the platform the same things
(answers_parts.py: every read route of the desk, found in its code; fp's reads; some 50 changes, each then reverted; the desk's
presses; paid runs against the tests' stand-in and against the real runner with a stand-in network; the hashes a press
confirms) and writes the answers to <folder>. compare asks again and prints each difference: what was asked, where in the
answer, before, after. Exit 0: none. 1: there are some. 2: it could not tell.
--world: a copy of that world is read too, and the world itself is only read. Its answers are then in <folder>: private, never
to be committed. When its files changed since the record, compare says so and stops.

What is not compared as it is, the same way each time (class Masks):
  - the run's temp folder, this copy's folder and the user's own folder, by name: they differ between copies, not answers.
  - ids made at random (a request, a quote, a run, a change of the page): each value that secrets or uuid handed out in this run
    is noted (answers_guard.py), and only those are replaced, by <id 1>, <id 2> ... in the order an answer names them. So a hash,
    which is never one of them, always shows, and so does an id that is missing, or not the same one as elsewhere in the answer.
  - the four letters of a run's id in the name of its log.
  - the port of the stand-in on this PC.
  - real seconds: how long the price check's program took on this PC. Its row in takes/runs/times.jsonl is set to 2 s before the
    platform is asked again, so what is said and summed from it is compared. And the lines a run had printed at the moment its
    start was answered: all of them are in the next answer.
  - `rev` in the answer to a press: it holds the moment a file was written. In a read it is compared: files are given a time.
Dates are not masked: every process of a run has a clock that stands still and is moved on by hand, so a wrong date shows.
Not asked: the pages' own files (html, js), a conversation with Claude, the queue's writes, the start of a local render, a review
or a voice run, and anything that needs a provider."""
from __future__ import annotations

import argparse
import contextlib
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))
START = 1796119200.0  # 2026-12-01 10:00 UTC: the run's clock. Before the real day, so no file is ever too old for the platform
PORTS = range(8860, 8869)
BIG = 16 << 20  # of a file of --world over this, the copy holds the first megabyte
NOTHING = "(nothing)"
FAILED = "the whole part could not be asked"


class ToolError(Exception):
    """answers.py could not do its work: exit 2, never "no difference"."""


# --------------------------------------------------------------------------- what is masked
class Masks:
    def __init__(self, folders: dict[str, str], ids=(), port: int | None = None):
        self.folders = []
        for path, name in sorted(folders.items(), key=lambda x: -len(x[0])):
            parts = [re.escape(p) for p in re.split(r"[\\/]+", path.rstrip("\\/"))]
            self.folders.append((re.compile(r"(?:\\\\|[\\/])".join(parts), re.I), f"<{name}>"))
        ids = sorted({x for x in ids if len(x) >= 8}, key=len, reverse=True)
        self.ids = re.compile("|".join(map(re.escape, ids))) if ids else None
        self.port = re.compile(rf"\b(127\.0\.0\.1|localhost):{port}\b") if port else None

    def answer(self, x):
        """One answer with the masks over it. The ids are numbered as this answer names them."""
        names: dict[str, str] = {}
        return self._walk(x, names)

    def _walk(self, x, names):
        if isinstance(x, dict):
            return {self._text(k, names): self._walk(v, names) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [self._walk(v, names) for v in x]
        return self._text(x, names) if isinstance(x, str) else x

    def _text(self, s: str, names: dict) -> str:
        for rx, name in self.folders:
            s = rx.sub(lambda m, name=name: name, s)
        if self.ids:
            s = self.ids.sub(lambda m: names.setdefault(m[0], f"<id {len(names) + 1}>"), s)
        s = re.sub(r"(_\d{8}T\d{6}_)[0-9a-f]{4}(?=\.log\b)", r"\1<id>", s)
        return self.port.sub(r"\1:<port>", s) if self.port else s


# --------------------------------------------------------------------------- what differs
def _named(rows: list) -> list[str] | None:
    """The names of a list's rows, when each row has its own: a change in one is not a change in all that follow."""
    for key in ("id", "n", "v", "job", "item"):
        if all(isinstance(r, dict) and isinstance(r.get(key), (str, int)) for r in rows):
            names = [str(r[key]) for r in rows]
            if len(set(names)) == len(names):
                return names
    return None


def differences(a, b, at: str = "") -> list[tuple[str, object, object]]:
    """[(where, before, after)]: everything in which two answers differ."""
    if type(a) is not type(b):  # 1, 1.0 and true are three answers
        return [(at, a, b)]
    if a == b and json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True):
        return []
    out = []
    if isinstance(a, dict):
        for k in dict.fromkeys([*a, *b]):
            here = f"{at}.{k}" if at else str(k)
            if k not in a or k not in b:
                out.append((here, a.get(k, NOTHING), b.get(k, NOTHING)))
            else:
                out += differences(a[k], b[k], here)
        return out
    if not isinstance(a, list):
        return [(at, a, b)]
    na, nb = _named(a) if a else [], _named(b) if b else []
    if na is not None and nb is not None:
        if [x for x in na if x in nb] != [x for x in nb if x in na]:
            out.append((f"{at} (the order)", na, nb))
        ra, rb = dict(zip(na, a)), dict(zip(nb, b))
        for n in dict.fromkeys([*na, *nb]):
            here = f"{at}[{n}]"
            out += differences(ra[n], rb[n], here) if n in ra and n in rb else [(here, ra.get(n, NOTHING), rb.get(n, NOTHING))]
        return out
    text = [[json.dumps(x, sort_keys=True) for x in side] for side in (a, b)]
    for op, i, i2, j, j2 in difflib.SequenceMatcher(None, *text, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        for k in range(max(i2 - i, j2 - j)):
            here = f"{at}[{i + k}]"
            if i + k < i2 and j + k < j2:
                out += differences(a[i + k], b[j + k], here)
            else:
                out.append((here, a[i + k] if i + k < i2 else NOTHING, b[j + k] if j + k < j2 else NOTHING))
    return out


def shown(a, b, width: int = 160) -> tuple[str, str]:
    """Two values short enough to read, cut around the first place where they part."""
    a, b = (x if x is NOTHING else json.dumps(x, ensure_ascii=False) for x in (a, b))
    part = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    start = max(0, part - 60) if max(len(a), len(b)) > width else 0
    return tuple(("..." if start else "") + x[start:start + width] + ("..." if len(x) > start + width else "") for x in (a, b))


# --------------------------------------------------------------------------- a run
class StandIn(BaseHTTPRequestHandler):
    """ComfyUI with nothing to do and the canvas's job as its last, and a voice provider with no voices."""

    def do_GET(self):
        last = {"canvas": {"prompt": [1, "canvas", {}, {"client_id": "a-browser", "extra_pnginfo": {"workflow": {}}}, []],
                           "status": {"messages": [["execution_start", {"timestamp": int(START * 1000)}]]}}}
        body = {"/queue": {"queue_running": [], "queue_pending": []}, "/history": last,
                "/v2/voices": {"voices": [], "has_more": False}}.get(self.path.split("?")[0])
        data = json.dumps(body).encode()
        self.send_response(404 if body is None else 200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


@contextlib.contextmanager
def stand_in():
    class Server(ThreadingHTTPServer):
        allow_reuse_address = False  # on Windows a second one would get the port as well
        daemon_threads = True

    for port in PORTS:
        try:
            srv = Server(("127.0.0.1", port), StandIn)
            break
        except OSError:
            continue
    else:
        raise ToolError(f"none of the ports {PORTS[0]} to {PORTS[-1]} is free")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield port
    finally:
        srv.shutdown()
        srv.server_close()


@contextlib.contextmanager
def run_folder():
    """The run's folder: always the same one, since a path of another length is another answer. A second run waits its turn."""
    run = Path(os.path.realpath(tempfile.gettempdir())) / "barsheet_answers"
    with open(run.with_suffix(".lock"), "a+b") as fh:
        said, end = False, time.monotonic() + 600
        while not _lock(fh):
            if time.monotonic() > end:
                raise ToolError("another run of answers.py has not ended in 10 minutes")
            if not said:
                print("another run of answers.py is going: waiting for it", file=sys.stderr, flush=True)
                said = True
            time.sleep(0.5)
        _clear(run)
        run.mkdir()
        (run / "made_by_answers").touch()
        try:
            yield run
        finally:
            _clear(run)


def _lock(fh) -> bool:
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _clear(run: Path) -> None:
    if not run.exists():
        return
    if not (run / "made_by_answers").is_file():
        raise ToolError(f"{run} is there and is not of answers.py: move it away")
    for _ in range(50):  # a program that just ended may hold its files a moment longer
        shutil.rmtree(run, ignore_errors=True)
        if not run.exists():
            return
        time.sleep(0.1)
    raise ToolError(f"{run} could not be removed")


def child_env(run: Path, home: Path, port: int) -> dict:
    """Nothing of this PC but Windows and this Python: no key, no setting of the platform, no program on the PATH."""
    keep = ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "LANG", "LD_LIBRARY_PATH")
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    base = os.path.dirname(sys.executable)
    system = [os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32")] if os.name == "nt" else ["/usr/bin", "/bin"]
    for d in ("temp", "user", "comfy"):
        (home / d).mkdir(exist_ok=True)
    tools = run / "tools"
    return {**env, "PATH": os.pathsep.join([base, *system]), "PYTHONPATH": str(run / "guard"), "PYTHONHASHSEED": "0",
            "PYTHONIOENCODING": "utf-8", "PYTHONPYCACHEPREFIX": str(run / "pycache"), "PYTHONNOUSERSITE": "1",
            "ANSWERS_HOME": str(home), "ANSWERS_RUN": str(run), "ANSWERS_PORT": str(port),
            **{k: str(home / "temp") for k in ("TEMP", "TMP", "TMPDIR")},
            **{k: str(home / "user") for k in ("USERPROFILE", "HOME", "LOCALAPPDATA", "APPDATA")},
            "BARSHEET_COMFY_HOME": str(home / "comfy"), "FILM_PLATFORM_LEARNINGS": str(home / "platform/learnings.jsonl"),
            "FILM_FFPROBE": str(tools / "ffprobe.py"), "FILM_FFMPEG": str(tools / "none.py"), "FAL_KEY": "test",
            "STUB_MARKER": str(home / "temp/stub.txt"), "STUB_FFMPEG_MARKER": str(home / "temp/ffmpeg.txt"),
            "LT_OUT": str(home / "lt_out"), "FAKE_RUNNER_SECONDS": "0"}


FFPROBE = r'''import json, struct, sys
data = open(sys.argv[-1], "rb").read(64)
w, h = struct.unpack(">II", data[16:24]) if data[:4] == b"\x89PNG" else (1280, 720)
long = data.split()[1].decode() if data[:5] == b"clip " else "8.0"
print(json.dumps({"format": {"duration": long}, "streams": [{"codec_type": "video", "width": w, "height": h}, {"codec_type": "audio"}]}))
'''


def ask(parts: list[str], known: dict | None, world: Path | None, more_env: dict | None = None) -> tuple[dict, dict]:
    """({part: {what was asked: its answer, masked}}, the routes asked)."""
    import answers_parts
    found = answers_parts.routes(answers_parts.SERVER.read_text(encoding="utf-8"))
    if known is None and len(found["read"]) < 20:
        raise ToolError("the desk's read routes were not found in its code: routes() in answers_parts.py looks for them there")
    read = {k: sorted({*found["read"].get(k, []), *(known or {}).get(k, [])}) for k in sorted({*found["read"], *(known or {})})}
    with run_folder() as run, stand_in() as port:
        (run / "guard").mkdir()
        shutil.copyfile(REPO / "tests/answers_guard.py", run / "guard/sitecustomize.py")
        (run / "tools").mkdir()
        (run / "tools/ffprobe.py").write_text(FFPROBE, encoding="utf-8")
        (run / "tools/none.py").write_text("", encoding="utf-8")
        ctx = {"worlds": str(run / "worlds"), "settled": START, "routes": read, "world": str(world_copy(world, run)) if world else None}

        def one(name: str) -> dict:
            home = run / re.sub(r"\W+", "_", name)
            home.mkdir()
            (home / "clock").write_text(f"{ctx['settled']:.1f}")
            (home / "ctx.json").write_text(json.dumps(ctx), encoding="utf-8")
            r = subprocess.run([sys.executable, str(REPO / "tests/answers.py"), "_part", name], cwd=str(home), capture_output=True,
                               env={**child_env(run, home, port), **(more_env or {})}, stdin=subprocess.DEVNULL, timeout=900)
            if r.returncode:
                said = (r.stderr + r.stdout).decode("utf-8", "replace").strip()
                if known is None or name == "worlds":
                    raise ToolError(f"{name} could not be asked:\n{said[-3000:]}")
                return {FAILED: said.splitlines()[-12:]}  # one part that a change broke hides none of the others
            ids = {x for f in home.glob("randoms.*") for x in f.read_text(encoding="utf-8").split()}
            masks = Masks({str(run): "run", str(REPO): "platform", str(Path.home()): "user"}, ids, port)
            got = json.loads((home / "answers.json").read_text(encoding="utf-8"))
            return {masks.answer(k): masks.answer(v) for k, v in got.items()}

        out = {"routes": {"the desk's routes": found}}
        out["worlds"] = one("worlds")
        ctx["settled"] = float((run / "worlds/clock").read_text())
        with ThreadPoolExecutor(min(len(parts) + 2, max(2, os.cpu_count() or 2))) as pool:
            todo = {n: pool.submit(one, n) for n in [*parts, *(("world desk", "world fp") if world else ())]}
            out.update({n: f.result() for n, f in todo.items()})
        refused = sorted({x for f in run.glob("*/refused.*") for x in f.read_text(encoding="utf-8").splitlines()})
        if refused:
            raise ToolError("something was tried that a run may not do, and was refused:\n  " + "\n  ".join(refused[:20]))
    return out, read


# --------------------------------------------------------------------------- a world that exists
def fingerprint(world: Path) -> dict:
    return {f.relative_to(world).as_posix(): [f.stat().st_size, f.stat().st_mtime_ns] for f in sorted(world.rglob("*")) if f.is_file()}


def world_copy(world: Path, run: Path) -> Path:
    sys.path.insert(0, str(REPO / "scripts/film_production"))
    import fp
    dest = run / "given" / world.name
    for f in world.rglob("*"):
        if f.is_file() and not fp.is_key_file(f.name) and not fp.holds_a_key(f) and f.suffix != ".lock":
            to = dest / f.relative_to(world)
            to.parent.mkdir(parents=True, exist_ok=True)
            with open(f, "rb") as a, open(to, "wb") as b:
                if f.stat().st_size > BIG:
                    b.write(a.read(1 << 20))
                else:
                    shutil.copyfileobj(a, b)
    return dest


# --------------------------------------------------------------------------- record, compare
def record(folder: Path, world: Path | None = None, parts=None, more_env=None) -> dict:
    import answers_parts
    folder = Path(folder)
    if folder.exists() and any(folder.iterdir()) and not (folder / "record.json").is_file():
        raise ToolError(f"{folder} holds other files: name an empty folder")
    was = fingerprint(world) if world else None
    got, read = ask(all_parts() if parts is None else parts, None, world, more_env)
    if world and fingerprint(world) != was:
        raise ToolError("the world was changed while it was read: record it again")
    if stopped := [f"{q}: {a}" for part_ in got.values() for q, a in part_.items() if q.endswith(answers_parts.STOPPED)]:
        raise ToolError("not every paid run came to its end here:\n  " + "\n  ".join(stopped))
    folder.mkdir(parents=True, exist_ok=True)
    for f in folder.glob("*.json"):
        f.unlink()
    for name, answers in got.items():
        (folder / f"{name.replace(' ', '_').replace(',', '-')}.json").write_text(
            json.dumps({"part": name, "answers": answers}, indent=1, ensure_ascii=False), encoding="utf-8")
    (folder / "record.json").write_text(json.dumps({
        "python": sys.version.split()[0], "parts": list(got), "routes": read,
        "world": {"path": str(world), "files": was} if world else None}, indent=1), encoding="utf-8")
    return got


def recorded(folder: Path) -> tuple[dict, dict]:
    try:
        top = json.loads((Path(folder) / "record.json").read_text(encoding="utf-8"))
        got = {}
        for f in Path(folder).glob("*.json"):
            if f.name != "record.json":
                part = json.loads(f.read_text(encoding="utf-8"))
                got[part["part"]] = part["answers"]
    except (OSError, ValueError, KeyError) as e:
        raise ToolError(f"{folder} does not hold a record: {e}")
    if missing := set(top["parts"]) - set(got):
        raise ToolError(f"the record in {folder} is not whole: {', '.join(sorted(missing))}")
    return top, {name: got[name] for name in top["parts"]}  # the routes and the worlds first: a change there is in all the rest


def compare(folder: Path, world: Path | None = None, more_env=None) -> list[tuple[str, str, object, object]]:
    """[(what was asked, where in the answer, before, after)]"""
    top, before = recorded(folder)
    if top["python"].rpartition(".")[0] != sys.version.split()[0].rpartition(".")[0]:
        raise ToolError(f"the record was made with Python {top['python']}: compare with the same one")
    if world and (not top["world"] or Path(top["world"]["path"]).resolve() != world.resolve()):
        raise ToolError("the record does not hold that world: record with the same --world")
    if world and fingerprint(world) != top["world"]["files"]:
        raise ToolError("the world's files changed since the record: record it again")
    if not world:
        before = {k: v for k, v in before.items() if not k.startswith("world ")}
    now, _ = ask([p for p in before if p not in ("routes", "worlds") and not p.startswith("world ")], top["routes"], world, more_env)
    if world and fingerprint(world) != top["world"]["files"]:
        raise ToolError("the world was changed while it was read")
    return between(before, now)


def between(before: dict, now: dict) -> list[tuple[str, str, object, object]]:
    out = []
    for part in dict.fromkeys([*before, *now]):
        a, b = before.get(part, {}), now.get(part, {})
        if FAILED in b:
            out.append((f"{part}: {len(a)} answers", "", "they were given", b))
            continue
        for q in dict.fromkeys([*a, *b]):
            if q not in a or q not in b:
                out.append((q, "", a.get(q, NOTHING), b.get(q, NOTHING)))
            else:
                out += [(q, *d) for d in differences(a[q], b[q])]
    return out


def all_parts() -> list[str]:
    import answers_parts
    return list(answers_parts.PARTS)


def part(name: str) -> None:
    import answers_parts
    home = Path(os.environ["ANSWERS_HOME"])
    ctx = json.loads((home / "ctx.json").read_text(encoding="utf-8"))
    ctx = SimpleNamespace(**{**ctx, "worlds": Path(ctx["worlds"]), "world": Path(ctx["world"]) if ctx["world"] else None})
    got = answers_parts.run_part(name, home, ctx)
    (home / "answers.json").write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")


def main(argv: list[str]) -> int:
    if argv[:1] == ["_part"]:
        part(argv[1])
        return 0
    if argv[:1] == ["_runner"]:
        import answers_parts
        answers_parts.runner(argv[1:])
        return 0
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("do", choices=("record", "compare"))
    ap.add_argument("folder", type=Path)
    ap.add_argument("--world", type=Path, help="a world folder that exists: a copy of it is read as well")
    a = ap.parse_args(argv)
    began = time.monotonic()
    try:
        if a.world and not (a.world / "production.json").is_file():
            raise ToolError(f"{a.world} is not a world: it has no production.json")
        world = a.world.resolve() if a.world else None
        if a.do == "record":
            got = record(a.folder, world)
            n = {k: len(v) for k, v in got.items()}
            print(f"recorded {sum(n.values())} answers in {a.folder} ({time.monotonic() - began:.0f} s)")
            if world:
                print("the record holds answers about your own world: never commit it")
            return 0
        found = compare(a.folder, world)
        for q, at, before, after in found:
            x, y = shown(before, after)
            print(f"{q}\n    at     {at or '(the whole answer)'}\n    before {x}\n    after  {y}")
        if len(found) > 20:
            print("the places most of them are at:")
            places = Counter(re.sub(r"\[[^\]]*\]", "[]", f[1]) or "(the whole answer)" for f in found)
            print("\n".join(f"  {n:5} {place}" for place, n in places.most_common(10)))
        print(f"{len(found)} differences in {len({f[0] for f in found})} answers" if found else "no difference",
              f"({time.monotonic() - began:.0f} s)")
        return 1 if found else 0
    except (ToolError, subprocess.TimeoutExpired) as e:
        print(f"answers.py could not tell: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
