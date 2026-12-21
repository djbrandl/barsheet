"""The live director's stage: a pre-vis version open in a windowed Blender, its cameras and blocks re-directed by a few
verbs, and the result saved as a layer file the next headless run merges over the set (previs_run.py --stage).

Opened by scripts/blender/stage_open.py, which copies a version's .blend to a scratch folder and attaches this module.
Driven over the Blender MCP (execute_blender_code):

    import stage_lib as S
    result = S.camera("sh020", to={"loc": [0.4, -1.6, 1.3], "aim": "fynn"})

Verbs: shots, spec, goto, play, stop, camera, take, capture, block, look, check, drop, save, status.

Why the live view can be trusted: every edit re-builds the camera or the block with the SAME functions the headless
run uses (bx_previs.place_camera, previs_lib.animate_cameras, previs_lib.figure_paths) from the SAME values the layer
file stores, rounded first. scripts/blender/tests/stage_smoke proves the layer reproduces the live frames in a run.

What the stage may not change (the plan owns them): lens, size, camera height class, duration, shot order, and whether
a shot's camera moves at all (HOLD). Mounted cameras (`ride`) belong to the scene's own script. Set boxes are not
edited here. The live .blend is scratch; the layer file is the only thing that lasts.
Contract: pipelines/film/03-previs/references/previs-rules.md '## Stage layer'.
"""
import json
import math
import sys
import tempfile
import time
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view as w2c
from mathutils import Matrix, Vector

sys.dont_write_bytecode = True
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.append(str(_HERE))
import previs_lib as L  # noqa: E402

P = L.P
S = {}                                   # the attached session; empty until attach()
PATHS = ("location", "rotation_euler", "scale")
MOVE_KEYS = ("to", "keys", "follow")     # what makes a camera move; refused on a shot the plan holds
DIGITS = 4                               # layer values are rounded to 0.1 mm / 0.0001 deg before they are applied


class StageError(Exception):
    """Something the stage will not do; the message says why and where the change belongs instead."""


# ----------------------------------------------------------------------------- session
def _need():
    if not S:
        raise StageError("no stage is attached: open one with  python scripts/blender/stage_open.py <version folder>")


def _sc():
    _need()
    sc = bpy.data.scenes[S["scene"]]
    P.activate(sc)
    return sc


def _row(sid):
    _need()
    if sid not in S["rows"]:
        raise StageError(f"no shot '{sid}' in this version ({', '.join(S['order'])})")
    return S["rows"][sid]


def _span(row):
    return row["frame"], row["frame"] + row["block"] - 1


def _cam(row):
    return bpy.data.objects[row["camera"]["name"]]


def _chars():
    return {o.name[3:]: o for o in bpy.data.objects
            if o.name.startswith("CH-") and o.parent is None and "eye_height" in o and o.users_scene}


def _moving(row):
    """The plan lets this shot's camera move: a live block whose move is not HOLD."""
    return bool(row.get("live")) and row["move"].strip().upper() != "HOLD"


def _r(v):
    return [round(float(x), DIGITS) + 0.0 for x in v]


class _quiet:
    """previs_lib collects BUILD_NOTES lines in a module list during a headless run; the stage must not grow it."""
    def __enter__(self):
        self.keep = {k: list(v) for k, v in L.NOTES.items()}

    def __exit__(self, *exc):
        for k, v in self.keep.items():
            L.NOTES[k][:] = v


def attach(session_json):
    """Bind this module to the open scratch .blend: the version's shot table, the set it was built from and the layer
    file. A layer saved earlier is applied again, blocks first and cameras after them, as the run orders them."""
    ses = json.loads(Path(session_json).read_text(encoding="utf-8"))
    shots = json.loads(Path(ses["shots_json"]).read_text(encoding="utf-8"))
    sc = bpy.data.scenes.get(shots["scene"])
    if sc is None:
        raise StageError(f"this .blend has no scene '{shots['scene']}' (shots.json of {ses['version']})")
    for w in bpy.context.window_manager.windows:
        w.scene = sc
    if bpy.context.scene != sc:
        raise StageError(f"scene '{sc.name}' could not be made the window scene; frame measurements would be stale")
    rows = {r["id"]: r for r in shots["shots"]}
    if any(r["camera"]["name"] == "CAM-theater" for r in rows.values()):
        raise StageError("a theater pass has one shared camera: there is nothing to direct on it")
    base, marks = {"shots": {}, "blocking": {}}, {}
    if ses.get("set"):
        raw = json.loads(Path(ses["set"]).read_text(encoding="utf-8-sig"))
        base = {"shots": raw.get("shots", {}), "blocking": raw.get("blocking", {})}
        marks = {str(k).lower(): v for k, v in raw.get("marks", {}).items()}
    S.clear()
    S.update(session=ses, scene=sc.name, rows=rows, order=[r["id"] for r in shots["shots"]], base=base, marks=marks,
             have_set=bool(ses.get("set")), layer={"shots": {}, "blocking": {}}, dirty=False, looks=0)
    lp = Path(ses["layer"])
    if lp.is_file():
        saved = json.loads(lp.read_text(encoding="utf-8"))
        for sid, figs in saved.get("blocking", {}).items():
            for n, b in figs.items():
                block(sid, n, _replace=b)
        for sid, o in saved.get("shots", {}).items():
            camera(sid, _replace=o)
        S["dirty"] = False
    return status()


def status():
    """Where the session stands: the version, the layer file, what is edited and whether it is saved."""
    _need()
    ses = S["session"]
    return {"version": ses["version"], "scene": S["scene"], "set": ses.get("set") or "not found: placements are read "
            "off the scene, and figures cannot be re-blocked", "layer": ses["layer"],
            "cameras_edited": sorted(S["layer"]["shots"]),
            "blocks_edited": [f"{s} {n}" for s in sorted(S["layer"]["blocking"]) for n in sorted(S["layer"]["blocking"][s])],
            "unsaved": S["dirty"], "shots": len(S["order"])}


def shots():
    """The shot table as the director reads it, with who placed each camera: stage, set, rule or mount."""
    _need()
    out = []
    for sid in S["order"]:
        row = S["rows"][sid]
        f, end = _span(row)
        out.append({"id": sid, "at_s": row["start_s"], "dur_s": row["dur"], "frames": [f, end], "size": row["size"],
                    "lens": row["lens"], "move": row["move"], "subjects": row["subjects"], "camera": _placed(sid),
                    "blocks_edited": sorted(S["layer"]["blocking"].get(sid, {}))})
    return out


def _base_cam(sid):
    return {k: v for k, v in S["base"]["shots"].get(sid, {}).items() if k in L.CAMERA_KEYS}


def _placed(sid):
    if sid in S["layer"]["shots"]:
        return "stage"
    b = _base_cam(sid)
    if "ride" in b or _cam(S["rows"][sid]).parent is not None:
        return "mount"
    return "set" if "loc" in b else "rule"


def spec(sid):
    """The shot's camera as the set file holds it: the stage's entry, else the set's (which may place it by rule:
    azimuth, or nothing at all)."""
    _row(sid)
    return json.loads(json.dumps(S["layer"]["shots"].get(sid) or _base_cam(sid)))


# ----------------------------------------------------------------------------- cameras
def _table_row(sid, o):
    """The run's shot-table row for one shot, from shots.json plus a checked camera entry: what bx_previs.place_camera
    and previs_lib.animate_cameras read."""
    row = S["rows"][sid]
    hm = L.beats_check.HEIGHT_CELL.match(row["height_plan"])
    t = {"id": sid, "frame": row["frame"], "block": row["block"], "camera": row["camera"]["name"], "move": row["move"],
         "dur": row["dur"], "live": bool(row.get("live")), "subjects": list(row["subjects"]), "lens": row["lens"],
         "size": row["size"], "height": float(hm.group(2)) if hm.group(2) else hm.group(1).lower()}
    t.update(o)
    return t


def _named(o):
    """Every figure a camera entry names (aim, follow, the aims of its end and waypoints)."""
    vals = [o.get("aim"), o.get("follow"), (o.get("to") or {}).get("aim")] + [k.get("aim") for k in o.get("keys") or []]
    return {v.lower() for v in vals if isinstance(v, str)}


def _checked(sid, o, chars):
    """A camera entry through the run's own checks (previs_lib.apply_staging on a one-shot table) -> the entry as the
    run would read it. Names must be figures in this scene."""
    bad = set(o) - L.SHOT_KEYS
    if bad:
        raise StageError(f"{sid}: {sorted(bad)} are not camera keys ({sorted(L.CAMERA_KEYS)})")
    missing = sorted(n for n in _named(o) if n not in chars)
    if missing:
        raise StageError(f"{sid}: {missing} are not figures in this scene ({', '.join(sorted(chars))})")
    if "loc" in o:
        L._vec(o["loc"], 3, f"{sid}.loc", allow=(3,))
        if "aim" not in o:
            raise StageError(f"{sid}: a camera with loc needs aim (a figure's name or [x, y, z])")
    if "aim" in o and not isinstance(o["aim"], str):
        L._vec(o["aim"], 3, f"{sid}.aim", allow=(3,))
    row = S["rows"][sid]
    s = {"id": sid, "beats": [], "size": row["size"], "dur": row["dur"], "move": row["move"]}
    st = {"source": "stage", "shots": {sid: json.loads(json.dumps(o))}, "blocking": {}, "line": None,
          "line_given": True, "travel": {}}
    try:
        with _quiet():
            L.apply_staging([], [s], chars, st)
    except L.PrevisError as e:
        raise StageError(str(e)) from None
    return {k: s[k] for k in o}


def _build_camera(sid, o):
    """Place and animate one shot's camera from its entry, exactly as the run does."""
    sc, row, chars = _sc(), S["rows"][sid], _chars()
    cam = _cam(row)
    t = _table_row(sid, _checked(sid, o, chars))
    cam.animation_data_clear()
    try:
        with _quiet():
            if t["height"] in ("low", "high", "between"):
                L.resolve_heights(sc, [t], chars)
            P.place_camera(sc, cam, t, chars)
            if t["live"]:
                L.animate_cameras(sc, [t], chars)
    except L.PrevisError as e:
        raise StageError(str(e)) from None
    sc.frame_set(row["frame"])
    return t


def _norm_cam(o):
    out = {}
    for k, v in o.items():
        if k in ("loc",) or (k == "aim" and not isinstance(v, str)):
            out[k] = _r(v)
        elif k == "aim":
            out[k] = v.lower()
        elif k == "to":
            out[k] = {a: (b.lower() if isinstance(b, str) else _r(b)) for a, b in v.items()}
        elif k == "keys":
            out[k] = sorted(({a: (round(float(b), DIGITS) if a == "t" else b.lower() if isinstance(b, str) else _r(b))
                              for a, b in key.items()} for key in v), key=lambda key: key["t"])
        elif k == "follow":
            out[k] = v.lower()
        else:
            out[k] = v
    return out


def camera(sid, loc=None, aim=None, to=None, keys=None, follow=None, ease=None, _replace=None, **other):
    """Re-direct one shot's camera. Anything not given keeps its value; to=False, keys=False or follow=False drops it.

    loc [x, y, z] and aim (a figure's name or [x, y, z]): the camera at the shot's first frame.
    to {loc, aim}: the camera at the last frame. keys [{t, loc, aim}]: waypoints at fractions of the shot (replaces
    to). follow "name": the aim stays on that figure. ease False: constant speed, a move that carries across the cut.
    A moving shot with neither to nor keys makes the plan's move at the house rate from its start.
    -> the entry as saved, the end camera, and check(sid)."""
    row = _row(sid)
    if other:
        raise StageError(f"camera(): {sorted(other)} cannot be set here. The stage sets loc, aim, to, keys, follow and "
                         "ease; lens, size, height and duration are the plan's")
    if _placed(sid) == "mount":
        raise StageError(f"{sid}: this camera is mounted on a figure (ride). Mounts are set in the scene's own files")
    sc, cam = _sc(), _cam(row)
    if _replace is not None:
        new = dict(_replace)
    else:
        given = {k: v for k, v in (("loc", loc), ("aim", aim), ("to", to), ("keys", keys), ("follow", follow))
                 if v is not None}
        if not _moving(row) and any(given.get(k) for k in MOVE_KEYS):
            raise StageError(f"{sid} is '{row['move']}' in the plan, so its camera is locked: the stage can re-place it "
                             "(loc, aim) but a move there is a plan change (cinematic-director)")
        new = {k: v for k, v in spec(sid).items() if k not in ("azimuth", "push")}
        if "loc" not in new or "aim" not in new:       # placed by rule until now: its start becomes a hand placement
            sc.frame_set(row["frame"])
            new.setdefault("loc", list(cam.matrix_world.translation))
            new["aim"] = new.get("aim", list(cam["aim"]))
        for k, v in given.items():
            if v is False:
                new.pop(k, None)
            else:
                new[k] = v
        if given.get("to"):
            new.pop("keys", None)
        if given.get("keys"):
            new.pop("to", None)
        if ease is not None:
            new.pop("ease", None)
            if not ease:
                new["ease"] = False
    new = _norm_cam(new)
    if not {"loc", "aim"} <= set(new):
        raise StageError(f"{sid}: a stage camera needs loc and aim")
    t = _build_camera(sid, new)
    S["layer"]["shots"][sid] = new
    S["dirty"] = True
    return {"shot": sid, "camera": new, "end": t.get("camera_end"), "check": check(sid)}


def _pose_now(sid):
    """The camera's pose as it stands this instant, keyed or not, read before anything changes the frame."""
    row = S["rows"][sid]
    cam = _cam(row)
    m = cam.matrix_world.copy()
    q = m.to_quaternion()
    fwd, right = q @ Vector((0, 0, -1)), q @ Vector((1, 0, 0))
    loc = m.translation.copy()
    d = 0.0
    chars = _chars()
    if row["subjects"] and row["subjects"][0] in chars:      # aim point: on the view axis, abreast of the main subject
        o = chars[row["subjects"][0]]
        d = (o.matrix_world @ Vector((0, 0, o["eye_height"])) - loc).dot(fwd)
    if d < 0.3:
        d = max(0.3, (Vector(cam.get("aim", loc + fwd)) - loc).length)
    warn = []
    roll = math.degrees(math.asin(max(-1.0, min(1.0, right.z))))
    if abs(roll) > 0.5:
        warn.append(f"roll {roll:.1f} deg dropped: stage cameras are level, as the set file's are")
    if abs(cam.data.lens - row["lens"]) > 0.01:
        warn.append(f"lens {cam.data.lens:g} mm ignored: the plan owns the lens ({row['lens']} mm); a lens change is a plan change")
    return loc, loc + fwd * d, warn


def take(sid, at=None):
    """Take the camera's pose as it stands now (moved by hand, keyed or not) as the shot's start, end or a waypoint.
    at: "start", "end", a fraction 0..1 of the shot, or None for the frame the timeline is on."""
    row = _row(sid)
    sc = _sc()
    f, end = _span(row)
    loc, aim, warn = _pose_now(sid)
    if at is None:
        if not f <= sc.frame_current <= end:
            raise StageError(f"the timeline is on frame {sc.frame_current}, outside {sid} ({f}-{end}); go to the shot or say at=")
        at = (sc.frame_current - f) / max(1, end - f)
    at = {"start": 0.0, "end": 1.0}.get(at, at)
    if not isinstance(at, (int, float)) or not 0 <= at <= 1:
        raise StageError("take(at=): 'start', 'end' or a fraction 0..1 of the shot")
    if at == 0:
        out = camera(sid, loc=list(loc), aim=list(aim))
    else:
        cur = spec(sid)
        pose = {"loc": list(loc), "aim": list(aim)}
        old = list(cur.get("keys") or ([dict(cur["to"], t=1.0)] if cur.get("to") else []))
        if at == 1 and not [k for k in old if float(k["t"]) < 1]:
            out = camera(sid, to=pose)
        else:
            out = camera(sid, keys=[k for k in old if abs(float(k["t"]) - at) > 1e-6] + [dict(pose, t=float(at))])
    out["warnings"] = warn + out.get("warnings", [])
    return out


def capture(sid):
    """Read a camera the director keyed by hand in Blender (location keys inside the shot) into the stage: the first
    frame is the start, a single later key on the last frame is the end, anything else becomes waypoints. With no later
    key only the start is re-placed and the shot keeps the move it had."""
    row = _row(sid)
    sc, cam = _sc(), _cam(row)
    f, end = _span(row)
    frames = sorted({int(round(k.co.x)) for fc in P.fcurves(cam) if fc.data_path == "location"
                     for k in fc.keyframe_points if f < int(round(k.co.x)) <= end})
    poses, warn = [], []
    for fr in [f] + (frames if _moving(row) else []):
        sc.frame_set(fr)
        loc, aim, w = _pose_now(sid)
        poses.append((fr, list(loc), list(aim)))
        warn += [x for x in w if x not in warn]
    args = {"loc": poses[0][1], "aim": poses[0][2]}
    later = poses[1:]
    if len(later) == 1 and later[0][0] == end:
        args["to"] = {"loc": later[0][1], "aim": later[0][2]}
    elif later:
        args["keys"] = [{"t": (fr - f) / (end - f), "loc": loc, "aim": aim} for fr, loc, aim in later]
    out = camera(sid, **args)
    out["warnings"] = warn
    return out


# ----------------------------------------------------------------------------- blocks
# How the run blocks a figure, which every function here mirrors (previs_lib.block_shots, then figure_paths):
#   1. Shot by shot, in order, it sets the figure to its entry's loc / facing / scale (whatever the entry leaves out
#      stays as the previous shot's STEPPED pose), runs the scene's hooks and keys the result at the shot's first
#      frame. That key is the shot's stepped pose.
#   2. Only then it adds each shot's own keys (a walk, a leap). They never carry into the next shot: a figure that
#      walks in one shot is back on its stepped pose in the next unless that shot's entry places it.
CH = {"loc": [("location", i) for i in range(3)], "facing": [("rotation_euler", 2)],
      "tilt": [("rotation_euler", 0), ("rotation_euler", 1)], "scale": [("scale", i) for i in range(3)]}
ENTRY = ("loc", "facing", "scale")       # what an entry can place at the first frame; tilt comes only from keys


def _fcs(root):
    return [fc for fc in P.fcurves(root) if fc.data_path in PATHS]


def _curve_value(root, c, frame):
    fc = next((fc for fc in _fcs(root) if (fc.data_path, fc.array_index) == c), None)
    return fc.evaluate(frame) if fc else getattr(root, c[0])[c[1]]


def _merged_block(sid, name):
    return S["layer"]["blocking"].get(sid, {}).get(name) or S["base"]["blocking"].get(sid, {}).get(name) or {}


def _entry_value(g, e):
    if g == "loc":
        return list(L._vec(e["loc"], 3, "loc"))
    if g == "facing":
        return [math.radians(float(e["facing"]))]
    s = e["scale"]
    return [float(s)] * 3 if isinstance(s, (int, float)) else [float(x) for x in s]


def _key_frames(row, e):
    """[(frame, groups that key sets)] of an entry's own keys, in time order."""
    f, end = _span(row)
    return sorted(((f + int(round(float(k["t"]) * (end - f))), {g for g in CH if g in k}) for k in e.get("keys") or []),
                  key=lambda x: x[0])


def _stepped(root, name, idx, g):
    """The pose the run steps for this figure at the first frame of shot number idx, one channel group: the entry's
    own value, else the key on that frame (which also holds whatever a scene hook did), else, where the shot's own
    first key overwrote that frame, the stepped pose of the shot before; before the first shot, the mark."""
    while idx >= 0:
        sid = S["order"][idx]
        e = _merged_block(sid, name)
        if g in ENTRY and g in e:
            return _entry_value(g, e)
        f = S["rows"][sid]["frame"]
        if not any(fr == f and g in gs for fr, gs in _key_frames(S["rows"][sid], e)):
            return [_curve_value(root, c, f) for c in CH[g]]
        idx -= 1
    m = S["marks"].get(name)
    if m is None:                                          # a figure the scene's own script made: its first key
        return [_curve_value(root, c, S["rows"][S["order"][0]]["frame"]) for c in CH[g]]
    return {"loc": list(L._vec(m["loc"], 3, "mark")), "facing": [math.radians(float(m.get("facing", 0)))],
            "tilt": [0.0, 0.0], "scale": [1.0, 1.0, 1.0]}[g]


def _checked_block(sid, name, b):
    """A block entry through the run's own checks (previs_lib.load_set on a one-figure set)."""
    doc = {"marks": {name: {"loc": [0, 0]}}, "blocking": {sid: {name: b}}}
    with tempfile.TemporaryDirectory(prefix="previs_stage_") as d:
        p = Path(d) / "block.json"
        p.write_text(json.dumps(doc), encoding="utf-8")
        try:
            with _quiet():
                return L.load_set(p, None)["blocking"][sid][name]
        except L.PrevisError as e:
            raise StageError(str(e).replace(str(p), "stage")) from None


def _norm_block(b):
    out = {}
    for k, v in b.items():
        if k in ("loc", "to"):
            out[k] = _r(v)
        elif k == "keys":
            out[k] = sorted(({a: _num(x) for a, x in key.items()} for key in v), key=lambda key: key["t"])
        elif k in ("facing", "scale"):
            out[k] = _num(v)
        else:
            out[k] = v
    return out


def _num(v):
    """A number or a list of numbers (a per-axis scale, a loc, a tilt), rounded; anything else as it is."""
    if isinstance(v, (list, tuple)):
        return _r(v)
    return round(float(v), DIGITS) if isinstance(v, (int, float)) and not isinstance(v, bool) else v


def block(sid, name, loc=None, facing=None, scale=None, keys=None, to=None, ease=None, _replace=None, **other):
    """Re-block one figure in one shot. Anything not given keeps its value; loc=False, keys=False or to=False drops it.

    loc [x, y(, z)], facing (deg), scale: the block at the shot's first frame; it stands there in the later shots too,
    until one of them places it again. keys [{t, loc, facing, tilt, scale}]: waypoints at fractions of this shot,
    eased (a walk to a mark, a leap, a fall); to [x, y, z]: a straight path at constant speed to the last frame.
    A move inside a shot does NOT carry into the next shot (the run steps each shot from the placements, not from
    where a walk ended): to keep the figure where it walked to, place it there in the next shot as well.
    Limbs are never keyed. Every camera that frames or aims at the figure is re-built.
    -> the entry as saved, the later shots that followed, the cameras re-built, and check() of each shot touched."""
    row = _row(sid)
    name = str(name).lower()
    sc, chars = _sc(), _chars()
    if other:
        raise StageError(f"block(): {sorted(other)} cannot be set here (loc, facing, scale, keys, to, ease)")
    if not S["have_set"]:
        raise StageError("re-blocking needs the set file the version was built from (it says where each figure is "
                         "placed and where it merely stands): open the stage with --set <set.json>")
    if name not in chars:
        raise StageError(f"'{name}' is not a figure in this scene ({', '.join(sorted(chars))})")
    old_e = _merged_block(sid, name)
    if _replace is not None:
        new = dict(_replace)
    else:
        new = dict(old_e)
        for k, v in (("loc", loc), ("facing", facing), ("scale", scale), ("keys", keys), ("to", to)):
            if v is False:
                new.pop(k, None)
            elif v is not None:
                new[k] = v
        if ease is not None:
            new.pop("ease", None)
            if not ease:
                new["ease"] = False
    new = _norm_block(new)
    if (new.get("keys") or "to" in new) and not row.get("live"):
        raise StageError(f"{sid} is a held still on this timeline ({row['block']} frames). A figure that moves inside it "
                         "makes the shot live, which changes every later frame number: add the keys in the set file and "
                         "re-run the pre-vis, then open that version")
    b = _checked_block(sid, name, new)
    root = chars[name]
    f, end = _span(row)
    i = S["order"].index(sid)
    old_step = {g: _stepped(root, name, i, g) for g in CH}
    prev = {g: _stepped(root, name, i - 1, g) for g in CH}
    # this shot's stepped pose under the new entry: its own value; a value the old entry gave and the new one dropped
    # falls back to the shot before; anything neither entry names is left as it was (a hook may have set it)
    target = {g: _entry_value(g, b) if g in ENTRY and g in b else prev[g] if g in ENTRY and g in old_e else old_step[g]
              for g in CH}
    for fc in _fcs(root):                                  # this shot's keys only; the rest of the timeline stays
        for k in [k for k in fc.keyframe_points if f <= int(round(k.co.x)) <= end][::-1]:
            fc.keyframe_points.remove(k)
        fc.update()
    sc.frame_set(f)
    for g, vals in target.items():
        for (path, idx), v in zip(CH[g], vals):
            getattr(root, path)[idx] = v
    for p in PATHS:
        root.keyframe_insert(p, frame=f)
    for fc in _fcs(root):
        for k in fc.keyframe_points:
            if int(round(k.co.x)) == f:
                k.interpolation = "CONSTANT"
        fc.update()
    t = _table_row(sid, {})
    try:
        with _quiet():
            L.figure_paths(sc, [t], chars, {"source": "stage", "blocking": {sid: {name: b}}})
    except L.PrevisError as e:
        raise StageError(str(e)) from None
    S["layer"]["blocking"].setdefault(sid, {})[name] = new
    S["dirty"] = True
    followed = _carry_on(root, name, i, old_step, target)
    rebuilt = []
    for s in [sid] + followed:                             # cameras read the figures: re-build those that read this one
        how = _placed(s)
        if how != "mount" and (name in _named(spec(s)) or (how == "rule" and name in S["rows"][s]["subjects"])):
            _build_camera(s, spec(s))
            rebuilt.append(s)
    sc.frame_set(f)
    return {"shot": sid, "figure": name, "block": new, "followed_in": followed, "cameras_rebuilt": rebuilt,
            "check": {s: check(s) for s in [sid] + followed}}


def _carry_on(root, name, i, old, new):
    """The stepped pose of shot i changed from `old` to `new`: every later shot whose entry does not place that channel
    group itself stood on the old pose and now stands on the new one. In such a shot the group's keys that the run
    read off the stepped pose move by the difference: the first-frame key, and each of the shot's own keys up to the
    first one that sets the group. A key that no longer equals the old pose (a scene hook set it) ends the chain."""
    delta = {g: [b - a for a, b in zip(old[g], new[g])] for g in CH}
    live = {g: any(abs(d) > 1e-7 for d in delta[g]) for g in CH}
    by = {(fc.data_path, fc.array_index): fc for fc in _fcs(root)}
    followed = []
    for j in range(i + 1, len(S["order"])):
        if not any(live.values()):
            break
        sid = S["order"][j]
        row = S["rows"][sid]
        nf = row["frame"]
        e = _merged_block(sid, name)
        kf = _key_frames(row, e)
        touched = False
        for g in CH:
            if not live[g]:
                continue
            if g in ENTRY and g in e:
                live[g] = False                            # the shot places it itself
                continue
            first_set = next((fr for fr, gs in kf if g in gs), None)
            frames = ([] if first_set == nf else [nf]) + [fr for fr, _ in kf if fr > nf and (first_set is None or fr < first_set)]
            if frames and any(abs(_curve_value(root, c, frames[0]) - o) > 1e-5 for c, o in zip(CH[g], old[g])):
                live[g] = False                            # not the pose we are replacing: a hook's, leave it
                continue
            for c, d in zip(CH[g], delta[g]):
                fc = by.get(c)
                for k in (fc.keyframe_points if fc else ()):
                    if int(round(k.co.x)) in frames:
                        k.co.y += d
                        k.handle_left.y += d
                        k.handle_right.y += d
                if fc:
                    fc.update()
            touched = touched or bool(frames)
        if touched:
            followed.append(sid)
    return followed


# ----------------------------------------------------------------------------- looking and checking
def goto(sid):
    """Put the timeline on the shot's first frame, limit playback to the shot and look through its camera."""
    row = _row(sid)
    sc = _sc()
    f, end = _span(row)
    sc.use_preview_range, sc.frame_preview_start, sc.frame_preview_end = True, f, end
    sc.frame_set(f)
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == "VIEW_3D":
                a.spaces.active.region_3d.view_perspective = "CAMERA"
    return {"shot": sid, "frames": [f, end], "seconds": row["dur"], "move": row["move"], "camera": _placed(sid)}


def _view():
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == "VIEW_3D":
                return {"window": w, "screen": w.screen, "area": a}
    return None


def play(sid=None):
    """Play the shot (or the frames already in range) in the viewport, looping."""
    if sid:
        goto(sid)
    v = _view()
    if v is None:
        raise StageError("no 3D viewport is open to play in")
    with bpy.context.temp_override(**v):
        if not v["screen"].is_animation_playing:
            bpy.ops.screen.animation_play()
    return {"playing": True}


def stop():
    v = _view()
    if v and v["screen"].is_animation_playing:
        with bpy.context.temp_override(**v):
            bpy.ops.screen.animation_cancel(restore_frame=False)
    return {"playing": False}


def look(sid, at=(0.0, 0.5, 1.0), pct=50):
    """Render the shot through its camera at fractions of its length -> PNG paths (Workbench, the run's renderer;
    pct of 1280x720). A held still renders its first frame only."""
    row = _row(sid)
    sc = _sc()
    f, end = _span(row)
    frames = [f] if not row.get("live") else list(dict.fromkeys(f + int(round(a * (end - f))) for a in at))
    out = Path(S["session"]["dir"]) / "look"
    out.mkdir(parents=True, exist_ok=True)
    S["looks"] += 1
    r = sc.render
    keep = r.resolution_percentage
    r.resolution_percentage = pct
    try:
        paths = [P.render_frame(sc, fr, str(out / f"{S['looks']:03d}_{sid}_f{fr:04d}.png")) for fr in frames]
    finally:
        r.resolution_percentage = keep
        sc.frame_set(f)
    return {"shot": sid, "frames": frames, "images": paths}


def check(sid):
    """Measured facts for one shot, on the frames the run's audit samples: is the main subject's eye and head top in
    frame, is the eye unblocked on the first and last frame, how big is the subject, is the camera inside the set.
    A fast look only: the run's audit stays the gate."""
    row = _row(sid)
    sc, chars = _sc(), _chars()
    cam = _cam(row)
    f, end = _span(row)
    out = {"shot": sid, "problems": [], "warnings": []}
    inside = lambda v: v.z > 0 and 0 <= v.x <= 1 and 0 <= v.y <= 1  # noqa: E731
    main = row["subjects"][0] if row["subjects"] and row["subjects"][0] in chars else None
    frames = sorted(set(range(f, end + 1, L.LIVE_STEP)) | {end}) if row.get("live") else [f]
    enters = bool(S["base"]["shots"].get(sid, {}).get("enters"))
    fp = L._footprint()
    for fr in frames:
        sc.frame_set(fr)
        p = cam.matrix_world.translation
        if fr in (f, end) and L._outside(fp, p.x, p.y):
            out["warnings"].append(f"camera outside the set bounds ({p.x:.2f}, {p.y:.2f}) at f{fr}; wall cheat")
        if main is None or (enters and fr != end):
            continue
        o = chars[main]
        mw = o.matrix_world
        base, top, eye = mw.translation.copy(), mw @ Vector((0, 0, o["height"])), mw @ Vector((0, 0, o["eye_height"]))
        e, tp, b = w2c(sc, cam, eye), w2c(sc, cam, top), w2c(sc, cam, base)
        if fr in (f, end):
            cover = (tp.y - b.y) if (b.z > 0 and tp.z > 0) else 0.0
            out["first" if fr == f else "last"] = {"frame": fr, "subject": main, "size": P.size_class(cover),
                                                   "covers": round(cover, 2), "eye_xy": [round(e.x, 2), round(e.y, 2)],
                                                   "camera": _r(p)[:3]}
        if not inside(e):
            out["problems"].append(f"{main}: eye out of frame at f{fr}")
        elif not inside(tp):
            out["problems"].append(f"{main}: head cut at f{fr}")
        elif fr in (f, end):
            vis, blk = P.line_of_sight(sc, cam.matrix_world.translation, eye, o)
            if not vis:
                out["problems"].append(f"{main}: eye hidden behind {blk} at f{fr}")
    if len(out["problems"]) > 6:
        out["problems"] = out["problems"][:6] + [f"(+{len(out['problems']) - 6} more)"]
    out["plan"] = {"size": row["size"], "lens": row["lens"], "move": row["move"], "seconds": row["dur"]}
    if enters:
        out["warnings"].append("subject enters: judged on the last frame only")
    sc.frame_set(f)
    return out


# ----------------------------------------------------------------------------- saving
def drop(sid, name=None):
    """Forget the stage's camera for a shot (or one figure's block in it). The live scene keeps showing the edit until
    the stage is opened again: the scratch .blend has no memory of the version's own placement."""
    _row(sid)
    if name is None:
        gone = S["layer"]["shots"].pop(sid, None)
    else:
        gone = S["layer"]["blocking"].get(sid, {}).pop(str(name).lower(), None)
        if not S["layer"]["blocking"].get(sid):
            S["layer"]["blocking"].pop(sid, None)
    if gone is None:
        raise StageError(f"the stage holds no edit for {sid}{' ' + name if name else ''}")
    S["dirty"] = True
    return {"dropped": f"{sid}{' ' + name if name else ''}", "note": "save, then open the stage again to see the "
            "version's own placement"}


def save():
    """Write the layer file: every camera and block the stage holds, in the set file's shapes. It never goes inside
    the version folder (the ledger hashes that)."""
    _need()
    ses = S["session"]
    lp, ver = Path(ses["layer"]).resolve(), Path(ses["version"]).resolve()
    if ver == lp.parent or ver in lp.parents:
        raise StageError(f"the layer may not be written inside the version folder {ver}: the ledger hashes it")
    doc = {"_stage": {"format": 1, "from": ver.as_posix(), "scene": S["scene"], "set": ses.get("set"),
                      "saved": time.strftime("%Y-%m-%dT%H:%M:%S")},
           "shots": S["layer"]["shots"], "blocking": S["layer"]["blocking"]}
    lp.parent.mkdir(parents=True, exist_ok=True)
    tmp = lp.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    tmp.replace(lp)
    S["dirty"] = False
    return {"layer": str(lp), "cameras": sorted(doc["shots"]),
            "blocks": [f"{s} {n}" for s in sorted(doc["blocking"]) for n in sorted(doc["blocking"][s])],
            "next_run": f'--stage "{lp}"'}
