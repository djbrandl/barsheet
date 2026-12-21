"""blockout_run: headless entry for a guide-clip blockout. The plan (shot table), the cast and the set come in as files;
the scene's performance comes from a hook file the author writes per scene.

  "C:\\Program Files\\Blender Foundation\\Blender 5.2\\blender.exe" --background --factory-startup --python-exit-code 3 \\
      --python scripts/blender/blockout_run.py -- --shots plan.md --cast cast.json --set set.json --scene scene.py \\
      --out <dir> [--size 1280x720|960x540] [--song song.wav --song-offset 12.0] [--force] [--keep-png] [--no-env-pass] \\
      [--project <p> --sid <sid>]

--shots   full track: the approved pre-vis version folder or its shots.json (cameras as placed, subjects); quick
          track: the plan .md with `| id | beats | size | lens | height | move | dur | intent | cut |`, dur in whole
          seconds (bar lines). The previs shotlist.md is the human copy and is not read.
--size    1280x720 (Seedance output size, default) or 960x540 (faster turnaround).
--force   render even when audits report problems (they are carried into the sheet as artifacts).
Exit codes (as blender-previs): 0 delivered; 1 the audits refused the render; 2 a contract or usage error (plan
check FAIL, a full-track or over-limit plan, a missing or malformed input file, a hook file without its hooks, a
set/cast the builders reject), nothing built or rendered; 3 an unexpected crash (traceback printed). Run Blender with
--python-exit-code 3, so an error before main() also exits 3 instead of 0.
A plan .md (quick track) must pass scripts/film_production/beats_check.py, say Track: quick, and stay within 15 s and
4 shots; a previs folder or shots.json was gated upstream.
--env-pass  (default on; --no-env-pass skips it) also render guide_env_vNNN.mp4: every FIG_ and PRP_pov_ object hidden,
          same cameras, timing and light (the review site's characters-off layer, source frames for painted location
          refs, fallback guide when figures copy badly).
--project, --sid  the ledger project and scene, written into the review site so its notes can go to the ledger
          (optional: without them the site still works and says why sending is off).
Every delivered version ends with the director's review site in <out>/review/ (review_site/build_site.py); the run
prints its path and the serve command.

The hook file (`--scene`) is a plain Python module; blockout_run calls, in order:

  build_set(ctx)          required. ENV_/PRP_ masses, emissive fixtures, LGT_ lights: usually L.build_set(ctx.set, ctx.coll)
  (then the runner applies set.json's optional `conform` block: L.apply_conform; the hook does not call it)
  build_cast(ctx)         required. Figures with L.figure_for (plain blocks: a body volume and a head, no limbs) at their marks,
                          POV props that are not per shot.
  shot_<id>(ctx, shot)    one per shot row, id with non-word characters as '_' (shot_sh010). Places CAM_<id> with
                          L.shot_camera (the table's lens; position from the pre-vis or L.position_for) and keys every
                          event of that shot's frames: root keys for placement, L.performance for performance (text only), L.light_event for light
                          changes, L.pov_prop for a POV shot's held prop, and L.event(frame, text, end, obj) for each one.
  block(ctx)              optional. Placement that spans shots (keys run past every cut).
  qc(ctx) -> dict         required. {"subjects": {id: [principal, ...]}, "heroes": [...], "others": [...],
                          "sides": [(left, right, [ids])], "ground": [standing figures], "text_only": [...]}.

ctx carries: shots (rows with start/end frames, plus subjects and the placed camera on the full track), shot (by id),
cast, set, fps, size, seconds, coll (role collections), figs (cast name -> FIG_ root), F (seconds -> frame),
L (blockout_lib), B (bx_blockout), K (bx_kits), args. On the full track place each camera where the pre-vis put it:
`loc, aim = L.previs_camera(shot)`; on the quick track compute it: `L.position_for(shot, aim, tallest_subject_m)`.
Then blockout_run binds the cuts and calls L.deliver. Example: scripts/blender/tests/blockout_smoke/scene.py.
"""
import argparse
import importlib.util
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.dont_write_bytecode = True  # no __pycache__ beside the vendored toolkit or the scene's hook file
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
for _m in ("blockout_lib", "handoff_sheet"):
    sys.modules.pop(_m, None)
import blockout_lib as L  # noqa: E402


def _args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(prog="blockout_run.py")
    ap.add_argument("--shots", required=True, help="previs version folder / shots.json, or plan.md with the shot table")
    ap.add_argument("--cast", required=True, help="cast.json")
    ap.add_argument("--set", required=True, help="set.json")
    ap.add_argument("--scene", required=True, help="hook file with build_set, build_cast, shot_<id>, qc")
    ap.add_argument("--out", required=True)
    ap.add_argument("--size", default="1280x720", choices=sorted(L.SIZES))
    ap.add_argument("--song")
    ap.add_argument("--song-offset", type=float, default=0.0, help="seconds into the song where the clip starts")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--keep-png", action="store_true")
    ap.add_argument("--env-pass", action=argparse.BooleanOptionalAction, default=True,
                    help="render the characters-off guide_env_vNNN.mp4 (default on; --no-env-pass skips it)")
    ap.add_argument("--plan", help="full track: the approved plan .md whose intent and cut cells (with the conceit tags) "
                                   "replace the pre-vis rows' copies; it also feeds the review site's beats")
    ap.add_argument("--project", help="ledger project for the review site's notes (bare name or project folder)")
    ap.add_argument("--sid", help="ledger scene id for the review site's notes")
    return ap.parse_args(argv)


def overlay_plan(shots, plan_path):
    """Replace each pre-vis row's intent and cut with the approved plan's (same shot ids, same order, same durations):
    the plan is the source of those cells and of the [<key>: ...] conceit tags, while the pre-vis gives the cameras."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "film_production"))
    import beats_check
    plan = beats_check.load_plan(Path(plan_path).read_text(encoding="utf-8-sig"))
    rows = {r["id"]: r for r in plan.shots}
    ids = [s["id"] for s in shots]
    if list(rows) != ids:
        raise ContractError(f"{plan_path}: shot ids {list(rows)} differ from the pre-vis rows {ids}")
    for s in shots:
        r = rows[s["id"]]
        if int(r["dur"]) != s["dur_s"]:
            raise ContractError(f"{plan_path}: {s['id']} dur {r['dur']} s differs from the pre-vis row ({s['dur_s']} s)")
        s["intent"], s["cut"] = r["intent"], r["cut"]


class ContractError(Exception):
    """An input breaks the contract (plan, cast, set, hook file, song): exit 2, nothing built or rendered."""


def plan_gate(path):
    """A plan .md is the quick track: it must pass the plan contract's own gate (beats_check.py, as blender-previs uses
    it), be Track: quick, and stay within 15 s and 4 shots. A previs version folder or shots.json was gated upstream
    and passes through. Returns the plan's warnings."""
    p = Path(path)
    if p.is_dir() or p.suffix.lower() == ".json":
        return []
    text = p.read_text(encoding="utf-8-sig")
    if not re.search(r"^\|\s*id\s*\|\s*beats\s*\|", text, re.I | re.M):
        return []  # not a plan table (a previs shotlist.md, say): parse_shots explains what to pass instead
    fp_dir = str(HERE.parent / "film_production")
    if fp_dir not in sys.path:
        sys.path.insert(0, fp_dir)
    import beats_check  # stdlib only; the plan contract's parser and gate

    problems, warnings, facts = beats_check.check(beats_check.load_plan(text))
    if problems:
        raise ContractError(f"plan check failed (scripts/film_production/beats_check.py {p}):\n  " + "\n  ".join(problems))
    if facts.get("track") != "quick":
        raise ContractError(f"{p} is Track: {facts.get('track')}; a full-track plan goes through blender-previs first, so pass "
                            f"the approved previs version folder (its shots.json)")
    if facts["total"] > beats_check.QUICK_MAX_SECONDS or facts["shots"] > beats_check.QUICK_MAX_SHOTS:
        raise ContractError(f"{p}: the quick track allows at most {beats_check.QUICK_MAX_SECONDS} s and "
                            f"{beats_check.QUICK_MAX_SHOTS} shots (this plan: {facts['total']} s, {facts['shots']} shots)")
    return warnings


def _hooks(path):
    spec = importlib.util.spec_from_file_location("blockout_scene", str(Path(path).resolve()))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    missing = [h for h in ("build_set", "build_cast", "qc") if not hasattr(mod, h)]
    if missing:
        raise ContractError(f"{path}: hook file lacks {missing}")
    return mod


def main():
    """0 delivered, 1 the audits refused the render; a ContractError (exit 2) for a broken input."""
    t0 = time.time()
    a = _args()
    try:  # inputs: anything wrong here is the caller's contract, not a crash
        for p in [a.shots, a.cast, a.set, a.scene] + ([a.song] if a.song else []):
            if not Path(p).exists():
                raise ContractError(f"not found: {p}")
        for w in plan_gate(a.shots):
            print(f"PLAN WARN {w}")
        shots = L.parse_shots(a.shots, L.FPS)
        if a.plan:  # the approved plan's intent and cut cells over the pre-vis rows (the conceit tags ride in intent)
            overlay_plan(shots, a.plan)
        hooks = _hooks(a.scene)
        cast = L.cast_from_json(a.cast)
        setspec = L.load_json(a.set)
    except (ValueError, KeyError, OSError) as exc:  # json.JSONDecodeError is a ValueError
        raise ContractError(f"{type(exc).__name__}: {exc}") from exc
    absent = [s["id"] for s in shots if not hasattr(hooks, "shot_" + re.sub(r"\W", "_", s["id"]))]
    if absent:
        raise ContractError(f"{a.scene}: no shot hook for {absent} (define shot_<id>(ctx, shot))")
    seconds = sum(s["dur_s"] for s in shots)
    coll = L.start_scene(setspec.get("name", Path(a.set).stem), a.size, L.FPS, seconds, tuple(setspec.get("world_rgb", (0.004, 0.004, 0.005))))
    try:
        L.record_conceit(shots)  # the plan's [<key>: ...] tags: qc_conceit holds the Performance lines to them
    except ValueError as exc:
        raise ContractError(str(exc)) from exc
    ctx = SimpleNamespace(shots=shots, shot={s["id"]: s for s in shots}, cast=cast, set=setspec, fps=L.FPS, size=L.SIZES[a.size],
                          seconds=seconds, coll=coll, figs={}, F=lambda t: L.frame_at(t, L.FPS), L=L, B=L.B, K=L.K, args=a)
    try:  # the builders raise ValueError for a set, cast or seat the scene cannot be built from
        hooks.build_set(ctx)
        L.apply_conform(ctx.set, coll)   # set.json `conform`: masses matched to the approved plates, after the copy
        hooks.build_cast(ctx)
        for s in shots:
            getattr(hooks, "shot_" + re.sub(r"\W", "_", s["id"]))(ctx, s)
        if hasattr(hooks, "block"):
            hooks.block(ctx)
        L.bind_shots(shots)
        qc = hooks.qc(ctx)
        L.apply_figures_off(shots, setspec.get("figures_off", {}))  # set.json: blocks hidden from the guide per shot
    except ValueError as exc:
        raise ContractError(f"building the scene: {exc}") from exc
    res = L.deliver(a.out, shots, qc, song=a.song, song_offset=a.song_offset, force=a.force,
                    text_only=qc.get("text_only", ()), keep_png=a.keep_png, env_pass=a.env_pass,
                    project=a.project, sid=a.sid, plan=a.plan or a.shots)
    print(f"BLOCKOUT WALL {time.time() - t0:.1f} s")
    return 0 if res["rendered"] else 1


if __name__ == "__main__":
    try:
        rc = main()
    except ContractError as exc:
        print(f"BLOCKOUT ERROR: {exc}")
        rc = 2
    except Exception:  # Blender would exit 0 on an uncaught error and look delivered
        import traceback

        traceback.print_exc()
        print("BLOCKOUT CRASH (exit 3)")
        rc = 3
    sys.stdout.flush()
    sys.exit(rc)
