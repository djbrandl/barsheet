"""Inside Blender (background), for run_smoke.py: either make a set of stage edits on an opened scratch .blend, save
the layer and dump every frame (--mode edit), or just dump every frame of a run's .blend (--mode dump).

The dump is {shot id: [{"cam": 16 floats, "lens": mm, "figs": {name: 16 floats}} per frame of the shot]}.
"""
import argparse
import json
import sys
from pathlib import Path

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import stage_lib as S  # noqa: E402

VARIANTS = {
    # A: waypoints + follow on the moving shot, a HOLD re-placed by a figure's name, and a figure re-blocked in the
    #    first shot that then simply stands there in the two later shots (one of them framed by rule).
    "A": lambda: [
        S.camera("sh020", loc=[1.5, -1.8, 1.0], aim=[-0.6, 0.5, 0.8],
                 keys=[{"t": 0.5, "loc": [1.0, -1.7, 1.0]}, {"t": 1, "loc": [0.6, -1.6, 0.95]}], follow="fynn"),
        S.block("sh010", "bronson", loc=[0.9, 0.8], facing=-110),
        S.camera("sh010", loc=[0.4, -5.0, 1.4], aim="bronson"),
    ],
    # B: an end camera aimed at a figure by name at constant speed, under a figure that walks and turns inside the
    #    shot (the camera is re-built after the walk; the walk must NOT carry into the next shot, as in the run),
    #    and a camera taken from a pose set by hand.
    "B": lambda: [
        S.camera("sh020", loc=[1.2, -2.0, 0.9], aim="fynn", to={"loc": [0.2, -1.4, 0.9], "aim": "fynn"}, ease=False),
        S.block("sh020", "fynn", keys=[{"t": 0, "loc": [-0.6, 0.5]}, {"t": 0.6, "loc": [-0.9, 0.9], "facing": 60},
                                         {"t": 1, "loc": [-1.1, 1.2], "facing": 20, "tilt": [0, 8]}]),
        _hand_take(),
    ],
}


def _hand_take():
    """Move sh030's camera by hand (unkeyed, with some roll) and take it as the shot's start."""
    S.goto("sh030")
    cam = bpy.data.objects["CAM-sh030"]
    cam.location.x += 0.35
    cam.location.z += 0.2
    cam.rotation_euler.y += 0.05
    bpy.context.view_layer.update()
    return S.take("sh030", "start")


def dump(shots_json):
    shots = json.loads(Path(shots_json).read_text(encoding="utf-8"))
    sc = bpy.data.scenes[shots["scene"]]
    for w in bpy.context.window_manager.windows:
        w.scene = sc
    assert bpy.context.scene == sc, "the previs scene is not the context scene"
    figs = {o.name[3:]: o for o in bpy.data.objects if o.name.startswith("CH-") and o.parent is None and "eye_height" in o}
    flat = lambda m: [round(x, 6) for row in m for x in row]  # noqa: E731
    out = {}
    for r in shots["shots"]:
        cam = bpy.data.objects[r["camera"]["name"]]
        rows = []
        for f in range(r["frame"], r["frame"] + r["block"]):
            sc.frame_set(f)
            rows.append({"cam": flat(cam.matrix_world), "lens": cam.data.lens,
                         "figs": {n: flat(o.matrix_world) for n, o in figs.items()}})
        out[r["id"]] = rows
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("edit", "dump"), required=True)
    ap.add_argument("--session")
    ap.add_argument("--variant", choices=sorted(VARIANTS))
    ap.add_argument("--shots")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if a.mode == "edit":
        S.attach(a.session)
        results = VARIANTS[a.variant]()
        looked = S.look("sh020")
        saved = S.save()
        doc = {"frames": dump(S.S["session"]["shots_json"]), "results": results, "look": looked, "saved": saved}
    else:
        doc = {"frames": dump(a.shots)}
    Path(a.out).write_text(json.dumps(doc), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.stdout.flush()
        sys.exit(3)
