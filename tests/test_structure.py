"""What goes round the doors of scripts/film_production/core/, counted per file from the syntax tree. The numbers are ceilings
that only fall: a new count is a rule about to be written a second time, and the answer is to call the one that is there."""
from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
FP = "scripts/film_production/"
RUNNERS = "pipelines/film/tools/"
FILES = sorted([*(REPO / FP).rglob("*.py"), *(REPO / RUNNERS).glob("*.py")])
RECORD_KEYS = {"prediction_id", "asked", "price_estimate_usd"}  # what only a paid request's record holds
RECORD_NAME = re.compile(r"take_(\{\}|\*|\(?\\d|\(?\[0-9).*(json|\{\}|\*|\\w\+)|take_\*")
WRITERS = {"write_text", "write_bytes", "rename"}
OS_WRITERS = {("os", "replace"), ("os", "rename"), ("shutil", "copy"), ("shutil", "copy2"), ("shutil", "copyfile"),
              ("shutil", "copytree"), ("shutil", "move"), ("json", "dump")}


def text_of(node) -> str | None:
    """A string as it is written, with {} for each part an f-string fills in."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
        return node.value if isinstance(node.value, str) else node.value.decode("latin-1")
    if isinstance(node, ast.JoinedStr):
        return "".join(str(v.value) if isinstance(v, ast.Constant) else "{}" for v in node.values)
    return None


def key_of(node) -> str | None:
    """The key a dict is read or written at: d["key"], d.get("key"), d.setdefault("key")."""
    if isinstance(node, ast.Subscript):
        return text_of(node.slice)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("get", "setdefault", "pop") and node.args:
        return text_of(node.args[0])
    return None


def called(node) -> tuple[str | None, str] | None:
    """(the name it is called on, the function) of a call."""
    if not isinstance(node, ast.Call):
        return None
    f = node.func
    if isinstance(f, ast.Name):
        return None, f.id
    return (f.value.id if isinstance(f.value, ast.Name) else "", f.attr) if isinstance(f, ast.Attribute) else None


def writes(node) -> bool:
    at = called(node)
    if at is None:
        return False
    if at in OS_WRITERS or at[1] in WRITERS:
        return True
    if at[1] == "replace" and at[0] is not None and len(node.args) == 1 and not node.keywords:  # Path.replace; a string's has two
        return True
    if at[1] == "open" and at[0] != "os":
        mode = node.args[1 if at[0] is None else 0:][:1] + [k.value for k in node.keywords if k.arg == "mode"]
        return any(re.search(r"[wax+]", text_of(m) or "") for m in mode)
    return False


def asks(node) -> bool:
    """A request over the network: urlopen, or a get, post, put, request or open of something that has a request's own arguments
    (a queue's get names nothing it gets)."""
    at = called(node)
    return at is not None and (at[1] == "urlopen" or at[1] in ("get", "post", "put", "request", "open") and bool(node.args)
                               and any(k.arg in ("headers", "timeout", "stream", "allow_redirects") for k in node.keywords))


def counts(tree: ast.AST) -> Counter:
    n: Counter = Counter()
    said = {id(b.body[0].value) for b in ast.walk(tree) if isinstance(b, (ast.Module, ast.ClassDef, ast.FunctionDef))
            and b.body and isinstance(b.body[0], ast.Expr)}  # what a file says of itself
    said |= {id(v) for x in ast.walk(tree) if isinstance(x, ast.JoinedStr) for v in x.values}
    ledger = {id(x) for c in ast.walk(tree) if isinstance(c, ast.ClassDef) and c.name == "Ledger" for x in ast.walk(c)}  # its save
    for node in ast.walk(tree):
        name = None if id(node) in said else text_of(node)
        n["request"] += bool(name and " " not in name and RECORD_NAME.search(name)) + (key_of(node) in RECORD_KEYS)
        n["write"] += writes(node) and id(node) not in ledger
        n["network"] += asks(node)
        n["takes"] += key_of(node) == "takes"
        n["inside"] += (called(node) or ("", ""))[1] == "is_relative_to"
        n["picked"] += key_of(node) == "filmed" or isinstance(node, ast.Compare) and any(key_of(x) == "verdict" for x in ast.walk(node)) \
            and any(text_of(x) in ("approved", "superseded") for x in ast.walk(node))
    return n


def measured() -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {"request": {}, "write": {}, "network": {}, "takes": {}, "inside": {}, "picked": {}}
    for f in FILES:
        name = f.relative_to(REPO).as_posix()
        n = counts(ast.parse(f.read_text(encoding="utf-8")))
        for kind, at_home in HOME.items():
            if n[kind] and name not in at_home:
                out[kind][name] = n[kind]
    return out


# Where each thing belongs, and so is not counted. "network": sends.py for a paid run, wires.py for the language models, the others talk to this PC's
# ComfyUI or look whether an address answers. "inside": whether a file belongs to a world is files.named's to say; the rest is about the
# repository's own folders. "picked": whether a take is, and what its file holds; fp's two ask whether a text or picture was kept.
HOME = {
    "request": {FP + "core/requests_store.py"},
    "write": {FP + "core/files.py"},
    "inside": {FP + "core/files.py"},
    "network": {FP + "core/sends.py", FP + "core/wires.py", FP + "core/comfy.py", FP + "h3_run.py", FP + "desk/comfy_canvas.py", FP + "desk/tool_health.py"},
    "picked": {FP + "core/cut.py"},
    "takes": {f.relative_to(REPO).as_posix() for f in FILES if f.parent.name in ("core", "ledger")},
}
CEILING: dict[str, dict[str, int]] = {
    "request": {},
    "write": {RUNNERS + "seedance_http.py": 1, FP + "backups.py": 8, FP + "desk/run_times.py": 1, FP + "desk/runs_paid.py": 1, FP + "desk/runs_tools.py": 1,
              FP + "desk/app_threads.py": 1, FP + "draft_set.py": 9, FP + "ledger/archive.py": 2, FP + "learnings.py": 1,
              FP + "review_site/build_site.py": 3, FP + "review_site/serve.py": 2, FP + "side_by_side.py": 1, FP + "takes.py": 2,
              FP + "track_make.py": 1},
    "network": {},
    "inside": {FP + "backups.py": 1, FP + "desk/app_runs.py": 2, FP + "desk/app_turns.py": 1, FP + "desk/turn_events.py": 1},
    "takes": {FP + "desk/app_film.py": 5, FP + "desk/app_items.py": 4, FP + "desk/app_reads.py": 2, FP + "desk/app_world.py": 6, FP + "desk/app_writes.py": 2,
              FP + "desk/finder.py": 1, FP + "desk/redraft.py": 1, FP + "desk/runs_facts.py": 1, FP + "desk/runs_paid.py": 1, FP + "desk/server.py": 1,
              FP + "edit_list.py": 1},
    "picked": {FP + "ledger/shots.py": 1, FP + "ledger/state.py": 1},
}
# fp as the desk loads it and as the runners do, and the paid runner by its path: one core between them.
BOTH = """
import importlib.util, sys
sys.path.insert(0, sys.argv[1] + "/scripts/film_production")
import fp
from film_production import fp as again
spec = importlib.util.spec_from_file_location("runner", sys.argv[1] + "/pipelines/film/tools/seedance_http.py")
spec.loader.exec_module(importlib.util.module_from_spec(spec))
assert fp is not again and fp.UserError is again.UserError and fp.FileLock is again.FileLock
"""


@pytest.mark.parametrize("kind", HOME)
def test_nothing_new_goes_round_the_doors(kind):
    now = measured()[kind]
    more = {f: f"{n}, at most {CEILING[kind].get(f, 0)}" for f, n in now.items() if n > CEILING[kind].get(f, 0)}
    assert not more, f"{kind}: call what core/ has for it"
    assert now == CEILING[kind], f"{kind}: fewer than before: write the lower number down, so that it stays"


def test_a_request_that_costs_money_goes_through_one_of_five_functions():
    """Two that carry a provider's key, the voice's own, and two that carry none."""
    tree = ast.parse((REPO / FP / "core/sends.py").read_text(encoding="utf-8"))
    at = [f.name for f in tree.body if any(asks(x) for x in ast.walk(f))]
    assert at == ["key_get", "key_post", "put_to_ticket", "download", "voice_call"]


@pytest.mark.parametrize("way", [["{fp}", "--help"], ["{runner}", "--help"], ["{comfy}", "--help"], ["{takes}", "--help"],
                                 ["{h3}", "--help"], ["{voice}", "--help"], ["-c", BOTH]])
def test_every_program_finds_core_from_any_folder(tmp_path, way):
    at = {"fp": FP + "fp.py", "takes": FP + "takes.py", "h3": FP + "h3_run.py", "voice": FP + "voice_run.py",
          "runner": RUNNERS + "seedance_http.py", "comfy": RUNNERS + "seedance_comfy.py"}
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    args = [str(REPO / at[a[1:-1]]) if a[1:-1] in at else a for a in way]
    r = subprocess.run([sys.executable, *args, *([str(REPO)] if way[0] == "-c" else [])], cwd=tmp_path, env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stderr[-800:]
