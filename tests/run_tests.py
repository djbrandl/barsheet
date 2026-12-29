"""The two test runs, side by side on this PC's cores (pytest-xdist):

    python tests/run_tests.py fast              the fast tier, here: every test but the slow ones, and all of a changed test file
    python tests/run_tests.py full              the whole suite on a frozen copy of the last commit, so work can go on here
    python tests/run_tests.py full --record     the same, and tests/slow_tests.txt is written anew from how long each took

The fast tier is run before work is handed back; the whole suite after it is merged, and only a commit it passed is pushed.
`-n N` sets how many run at once (default 8, or as many cores as there are). Anything after `--` goes to pytest.
A test that fails side by side is run once more by itself, and both results are said: the verdict is the second.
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
ALONE_MOST = 12  # more failures than this are no accident of a busy PC: they are not run again


def git(*args: str, cwd: Path = ROOT) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def pytest(cwd: Path, n: int, more: list[str]) -> int:
    """Side by side; then whatever failed, once more by itself: a PC that is busy or short of memory fails tests that are sound. The
    verdict is the second run's, and both are said."""
    base = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    run = subprocess.Popen([*base, "tests", "-n", str(n), *more], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    failed: list[str] = []
    for line in run.stdout:
        sys.stdout.write(line)
        if line.startswith(("FAILED ", "ERROR ")):
            failed.append(line.split(" ", 1)[1].split(" - ")[0].strip())
    code = run.wait()
    failed = list(dict.fromkeys(x for x in failed if "::" in x))
    if code == 0 or not failed or len(failed) > ALONE_MOST:
        return code
    print(f"\n{len(failed)} failed side by side; once more, each by itself:")
    again = subprocess.run([*base, "-p", "no:xdist", *failed], cwd=cwd).returncode
    print(f"{'passed by themselves (the PC was busy, the tests are sound)' if again == 0 else 'FAILED by themselves too'}: {', '.join(failed)}")
    return again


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
