"""Smoke test for the live stage: what the stage shows is what the next run builds.

  python scripts/blender/tests/stage_smoke/run_smoke.py        (about 3 minutes; headless; any Python 3)

On the previs_smoke fixture: one base pre-vis run, then for each variant of stage edits (stage_smoke.py VARIANTS):
open the base version on the stage (a scratch copy, background Blender), edit, save the layer and dump every frame's
camera and figure matrices; run the pre-vis again with --stage <layer>; dump that run's .blend; compare.
Pass = every camera and figure matrix of every frame agrees within TOL, the edits really moved something, and the
run's BUILD_NOTES names the layer. Output under %SMOKE_OUT%\\stage_smoke (default %TEMP%\\blender_smoke), wiped each run.
Exit codes: 0 pass, 1 a comparison failed, 2 a step failed to run.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
FIX = HERE.parent / "previs_smoke"
BLENDER = os.environ.get("BLENDER", r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
TOL = 1e-4          # metres / matrix units: layer values are rounded to 1e-4 before the stage applies them
MOVED = 0.05        # an edited shot must differ from the base run by at least this, or the test proves nothing


def run(cmd, log, ok=(0,)):
    with open(log, "w", encoding="utf-8", errors="replace") as f:
        rc = subprocess.run([str(c) for c in cmd], stdout=f, stderr=subprocess.STDOUT).returncode
    if rc not in ok:
        print(f"STEP FAILED (exit {rc}): {log}")
        print("".join(Path(log).read_text(encoding="utf-8", errors="replace").splitlines(True)[-25:]))
        sys.exit(2)
    return rc


def previs(out, log, layer=None):
    cmd = [BLENDER, "--background", "--factory-startup", "--python", REPO / "scripts/blender/previs_run.py", "--",
           "--plan", FIX / "plan.md", "--cast", FIX / "cast.json", "--set", FIX / "set.json", "--out", out]
    return run(cmd + (["--stage", layer] if layer else []), log, ok=(0, 1))


def worst(a, b):
    """Largest absolute difference between two dumps -> (value, where)."""
    top = (0.0, "")
    for sid in a:
        if len(a[sid]) != len(b[sid]):
            return float("inf"), f"{sid}: {len(a[sid])} frames vs {len(b[sid])}"
        for i, (fa, fb) in enumerate(zip(a[sid], b[sid])):
            pairs = [("camera", fa["cam"], fb["cam"]), ("lens", [fa["lens"]], [fb["lens"]])]
            pairs += [(n, fa["figs"][n], fb["figs"][n]) for n in fa["figs"]]
            for what, xa, xb in pairs:
                d = max(abs(x - y) for x, y in zip(xa, xb))
                if d > top[0]:
                    top = (d, f"{sid} frame +{i} {what}")
    return top


def main():
    root = Path(os.environ.get("SMOKE_OUT") or Path(tempfile.gettempdir()) / "blender_smoke") / "stage_smoke"
    shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True)
    base = root / "base"
    rc = previs(base, root / "base.log")
    print(f"base run exit {rc}")
    run([BLENDER, "--background", "--factory-startup", next(base.glob("previs_v*.blend")), "--python",
         HERE / "stage_smoke.py", "--", "--mode", "dump", "--shots", base / "shots.json", "--out", root / "base.json"],
        root / "base_dump.log")
    base_frames = json.loads((root / "base.json").read_text(encoding="utf-8"))["frames"]
    failed = False
    for v in ("A", "B"):
        layer = root / f"stage_{v}.json"
        o = subprocess.run([sys.executable, REPO / "scripts/blender/stage_open.py", base, "--layer", layer, "--no-launch"],
                           capture_output=True, text=True)
        if o.returncode:
            print(o.stdout + o.stderr)
            sys.exit(2)
        scratch = Path(next(x for x in o.stdout.splitlines() if x.startswith("STAGE scratch")).split(None, 2)[2])
        run([BLENDER, "--background", "--factory-startup", scratch / "stage.blend", "--python", HERE / "stage_smoke.py",
             "--", "--mode", "edit", "--variant", v, "--session", scratch / "session.json", "--out", root / f"live_{v}.json"],
            root / f"live_{v}.log")
        out = root / f"run_{v}"
        rc = previs(out, root / f"run_{v}.log", layer=layer)
        run([BLENDER, "--background", "--factory-startup", next(out.glob("previs_v*.blend")), "--python",
             HERE / "stage_smoke.py", "--", "--mode", "dump", "--shots", out / "shots.json", "--out", root / f"run_{v}.json"],
            root / f"run_{v}_dump.log")
        live = json.loads((root / f"live_{v}.json").read_text(encoding="utf-8"))
        ran = json.loads((root / f"run_{v}.json").read_text(encoding="utf-8"))["frames"]
        d, where = worst(live["frames"], ran)
        moved, mwhere = worst(live["frames"], base_frames)
        named = "stage layer" in (out / "BUILD_NOTES.md").read_text(encoding="utf-8", errors="replace")
        looks = all(Path(p).is_file() and Path(p).stat().st_size > 1000 for p in live["look"]["images"])
        audit = json.loads((out / "audit.json").read_text(encoding="utf-8"))["problems"]
        ok = d <= TOL and moved >= MOVED and named and looks
        failed |= not ok
        print(f"variant {v}: {'PASS' if ok else 'FAIL'} | live vs run max diff {d:.2e} ({where or 'none'}) | edits moved "
              f"{moved:.2f} vs base ({mwhere}) | layer named in BUILD_NOTES: {named} | look renders: {looks} | "
              f"layered run exit {rc}, audit problems {len(audit)}")
        for p in audit:
            print(f"   audit: {p}")
    print(f"stage smoke exit {1 if failed else 0}  ({root})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
