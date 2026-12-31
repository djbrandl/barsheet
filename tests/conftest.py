"""Who runs the tests does not decide what they read: a Claude Code session marks its shells, and fp takes a command from
one as Claude's (fp.actor). The tests set the marks they are about."""
import atexit
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import ModuleType

import pytest

os.environ.pop("CLAUDECODE", None)

# every process of a side-by-side run (pytest -n) has a temp folder of its own, so no two tests meet in one
_tmp = tempfile.mkdtemp(prefix="bt_")
atexit.register(shutil.rmtree, _tmp, ignore_errors=True)
os.environ["TMP"] = os.environ["TEMP"] = os.environ["TMPDIR"] = _tmp
tempfile.tempdir = None

# nor does what their own Gemini tool is set to (gemini_tool.credits_refusal reads the home folder)
_home = tempfile.mkdtemp(prefix="barsheet_tests_home_")
atexit.register(shutil.rmtree, _home, ignore_errors=True)
os.environ["USERPROFILE"] = os.environ["HOME"] = _home

# nor who answers on this PC, nor where its ComfyUI is (core/settings.py)
os.environ.pop("BARSHEET_COMFY_HOME", None)
os.environ["BARSHEET_LOCAL"] = os.path.join(_home, "barsheet.local.json")

# nor is the real one ever started: a desk with no Claude turns to Gemini, whose program would be found on this PC
os.environ["FILM_REVIEW_TOOL"] = os.path.join(_home, "no Gemini here")


# ----------------------------------------------------------------------------- a name of the ledger tool set to something else
_set = pytest.MonkeyPatch.setattr


def _set_where_it_is(self, target, name, *rest, **more) -> None:
    """fp.py only gathers the names of its parts (scripts/film_production/ledger/): what a test puts in place of one of them is put into
    every part that has it, and into each copy of fp that is loaded."""
    of_fp = isinstance(target, ModuleType) and target.__name__.split(".")[-1] == "fp" and isinstance(name, str) and hasattr(target, name)
    was = getattr(target, name) if of_fp else None
    parts = [m for n, m in list(sys.modules.items()) if n in ("fp", "film_production.fp") or n.startswith("film_production.ledger.")] if of_fp else []
    _set(self, target, name, *rest, **more)
    for m in parts:
        if m is not target and vars(m).get(name) is was:
            _set(self, m, name, *rest, **more)


pytest.MonkeyPatch.setattr = _set_where_it_is


# ----------------------------------------------------------------------------- the fast tier (tests/run_tests.py)
SLOW = Path(__file__).with_name("slow_tests.txt")  # the tests that took SLOW_S or more in the last recorded whole run, one a line
SLOW_S = 2.0
_took: dict[str, float] = {}


def _name(nodeid: str) -> str:
    """A test as the list names it, wherever pytest was started: its file's name and the rest."""
    file, _, rest = nodeid.partition("::")
    return f"{Path(file).name}::{rest}"


def pytest_addoption(parser):
    parser.addoption("--fast", action="store_true", help="leave out the tests in tests/slow_tests.txt, but for test files changed since origin/main")
    parser.addoption("--record-slow", metavar="FILE", help=f"write the tests that took {SLOW_S:g} s or more to FILE")


def _changed() -> set[str]:
    """The test files that differ from origin/main, committed or not: all of such a file runs in the fast tier."""
    root, out = Path(__file__).parent.parent, ""
    for cmd in (["git", "diff", "--name-only", "origin/main", "--", "tests"], ["git", "ls-files", "--others", "--exclude-standard", "--", "tests"]):
        try:
            out += subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=30).stdout
        except (OSError, subprocess.TimeoutExpired):
            pass
    return {Path(x).name for x in out.split()}


def pytest_collection_modifyitems(config, items):
    if not config.getoption("--fast") or not SLOW.is_file():
        return
    slow, changed = set(SLOW.read_text(encoding="utf-8").split("\n")), _changed()
    drop = [it for it in items if _name(it.nodeid) in slow and Path(str(it.fspath)).name not in changed]
    if drop:
        config.hook.pytest_deselected(items=drop)
        gone = set(map(id, drop))
        items[:] = [it for it in items if id(it) not in gone]


def pytest_runtest_logreport(report):
    _took[report.nodeid] = _took.get(report.nodeid, 0.0) + report.duration  # its setup, call and teardown


def pytest_sessionfinish(session):
    out = session.config.getoption("--record-slow")
    if out and not hasattr(session.config, "workerinput"):  # the one that gathers the others' reports writes it
        Path(out).write_text("\n".join(sorted(_name(k) for k, v in _took.items() if v >= SLOW_S)) + "\n", encoding="utf-8")
