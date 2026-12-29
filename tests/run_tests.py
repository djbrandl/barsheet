"""The two test runs, side by side on this PC's cores (pytest-xdist):

    python tests/run_tests.py fast              the fast tier, here: every test but the slow ones, and all of a changed test file
    python tests/run_tests.py full              the whole suite on a frozen copy of the last commit, so work can go on here
    python tests/run_tests.py full --record     the same, and tests/slow_tests.txt is written anew from how long each took

The fast tier is run before work is handed back; the whole suite after it is merged, and only a commit it passed is pushed.
`-n N` sets how many run at once (default 8, or as many cores as there are). Anything after `--` goes to pytest.
The whole run prints the commit it tested. Exit code: pytest's."""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SLOW = "tests/slow_tests.txt"


def git(*args: str, cwd: Path = ROOT) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def pytest(cwd: Path, n: int, more: list[str]) -> int:
    return subprocess.run([sys.executable, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider", "-n", str(n), *more], cwd=cwd).returncode


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tier", choices=("fast", "full"))
    ap.add_argument("-n", type=int, default=min(8, os.cpu_count() or 1), help="how many run at once")
    ap.add_argument("--record", action="store_true", help=f"full: write {SLOW} anew")
    ap.add_argument("more", nargs="*", help="after --: given to pytest")
    a = ap.parse_args(argv)
    t0 = time.time()
    if a.tier == "fast":
        code = pytest(ROOT, a.n, ["--fast", *a.more])
        print(f"fast tier: {time.time() - t0:.0f} s, {a.n} at once")
        return code
    commit = git("rev-parse", "HEAD")
    if git("status", "--porcelain", "--untracked-files=no"):
        print("note: what is not committed here is not in the copy that is tested")
    copy = Path(tempfile.mkdtemp(prefix="barsheet_suite_"))
    try:
        git("worktree", "add", "--detach", str(copy / "w"), commit)
        slow = copy / "slow_tests.txt"
        code = pytest(copy / "w", a.n, [*(["--record-slow", str(slow)] if a.record else []), *a.more])
        if a.record and slow.is_file():
            shutil.copyfile(slow, ROOT / SLOW)
            print(f"{SLOW} written anew: {len(slow.read_text(encoding='utf-8').split())} slow tests")
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(copy / "w")], cwd=ROOT, capture_output=True)
        shutil.rmtree(copy, ignore_errors=True)
    print(f"whole suite on {commit[:7]}: {time.time() - t0:.0f} s, {a.n} at once, {'clean' if code == 0 else 'NOT clean'}")
    return code


if __name__ == "__main__":
    sys.exit(main())
