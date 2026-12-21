"""Director's pre-vis, headless: an approved Director's Plan -> stamped stills, contact sheet, floor plan, lens A/B,
measurable audit and an animatic (with the song) in which the blocks move and the cameras move (eased); limbs are
never animated. One new version folder.

  blender --background --factory-startup --python scripts/blender/previs_run.py -- --plan <plan.md>
      --cast <cast.json> [--set <set.json>] --out <version folder> [--song <audio> [--song-start S]] [--theater] [--force]
      [--stage <stage_vNNN.json>] [--project <p> --sid <sid>]

--set omitted: the ```json block under the plan's '## Set' heading. --theater: one locked-off 35 mm camera for every
block (the theater pass). --force: render the animatic although the audit has problems (BUILD_NOTES says so).
--stage: the live stage's layer (scripts/blender/stage_lib.py), merged over --set: its cameras and blocks win.
--project, --sid: the ledger project and scene, written into the review site (<out>/review/) so its notes can go to
the ledger; optional. Every run with an animatic ends with that site and prints its path and the serve command.
Exit codes: 0 delivered, 1 audit problems (animatic refused) or the MP4 check failed, 2 contract or usage error,
3 unexpected crash (traceback printed).

Moving shots (plan move not HOLD) are live blocks whose cameras animate across the shot (previs_lib.animate_cameras).
Blocking beyond "stand here, face there" (set.json marks + blocking): copy this file to
projects/<p>/previs/<sid>/previs_vNNN.py and add @block hooks in the marked section. Contract:
pipelines/film/03-previs/references/previs-rules.md
"""
import argparse
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True   # no __pycache__ in the vendored toolkit or the repo from Blender's Python


def _repo():
    for d in Path(__file__).resolve().parents:
        if (d / "scripts" / "blender" / "previs_lib.py").is_file():
            return d
    raise SystemExit(f"previs_run: no scripts/blender/previs_lib.py above {__file__}")


sys.path.insert(0, str(_repo() / "scripts" / "blender"))
import bpy  # noqa: E402
import previs_lib as L  # noqa: E402

P = L.P
HOOKS = []


def block(shot_id=None):
    """Register fn(frame, shot, chars, props) to run at a shot's first frame (every shot when shot_id is None), after
    the set.json blocking and before the keys. Move only characters and set pieces marked "movable": true; every
    such object is keyed at every block, so a cheat never leaks into an earlier shot."""
    def deco(fn):
        HOOKS.append((shot_id, fn))
        return fn
    return deco


# ----------------------------------------------------------------------------- per-scene blocking (in a copy)
# @block("sh020")
# def fynn_looks_up(frame, shot, chars, props):
#     P.pose(chars["fynn"], head=(-25, 0, 0), arm_R=(-60, 0, 0))


# ----------------------------------------------------------------------------- run
def _args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(prog="previs_run.py")
    ap.add_argument("--plan", required=True)
    ap.add_argument("--cast", required=True)
    ap.add_argument("--set")
    ap.add_argument("--out", required=True)
    ap.add_argument("--song")
    ap.add_argument("--song-start", type=float, default=0.0, help="seconds into the song where this scene begins")
    ap.add_argument("--theater", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--stage", help="the live stage's layer file, merged over --set (previs_lib.merge_layer)")
    ap.add_argument("--project", help="ledger project for the review site's notes (bare name or project folder)")
    ap.add_argument("--sid", help="ledger scene id for the review site's notes")
    return ap.parse_args(argv)


def main():
    t0 = time.time()
    a = _args()
    if a.song and not Path(a.song).is_file():
        raise L.PrevisError(f"song not found: {a.song}")
    beats, shots, plan_warnings = L.shots_from_plan(a.plan)               # gate: plan check + P.shot_list
    if a.song:
        L.check_song(a.song, a.song_start, sum(s["dur"] for s in shots))
    out = L.fresh_out(a.out)
    cast = L.cast_from_json(a.cast)
    stage = L.load_set(a.set, a.plan, layer=a.stage)
    label = Path(a.plan).stem + (" theater" if a.theater else "")
    sc = L.house_scene(f"01_blend {label}")
    if bpy.app.background and "Scene" in bpy.data.scenes and bpy.data.scenes["Scene"] != sc:
        bpy.data.scenes.remove(bpy.data.scenes["Scene"])                   # factory cube/light/camera stay out
    props = L.build_set(sc, stage)
    chars = L.mannequins(sc, cast, stage["marks"])
    L.apply_staging(beats, shots, chars, stage, theater=a.theater)
    table = P.shot_list(beats, shots)
    movers = L.block_shots(sc, table, chars, props, stage, HOOKS)
    L.resolve_heights(sc, table, chars)
    P.build_shots(sc, table, chars)
    L.animate_cameras(sc, table, chars)
    code = L.deliver(sc, table, out, song=a.song, beats=beats, chars=chars, props=props, stage=stage, movers=movers,
                     song_start=a.song_start, force=a.force, plan_warnings=plan_warnings, theater=a.theater,
                     project=a.project, sid=a.sid,
                     sources={"plan": a.plan, "cast": a.cast, "set": stage["source"], "runner": __file__,
                              "hooks": ", ".join(f"{s or 'every shot'}:{f.__name__}" for s, f in HOOKS) or "none"})
    print(f"PREVIS {'DONE' if code == 0 else 'REFUSED'} {out} in {time.time() - t0:.1f} s (see BUILD_NOTES.md)")
    return code


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    try:
        rc = main()
    except L.PrevisError as e:
        print(f"PREVIS ERROR: {e}")
        rc = 2
    except Exception:                         # Blender would exit 0 on an uncaught error and look delivered
        import traceback
        traceback.print_exc()
        print("PREVIS CRASH: unexpected error above; nothing in the output folder is a delivery")
        rc = 3
    sys.stdout.flush()
    sys.exit(rc)
