"""House adapter over the vendored Scenario previs toolkit (bx_previs, MIT) for the director's pre-vis.

Imported by scripts/blender/previs_run.py and by per-scene copies of it. The vendored files are never edited; every
house difference lives here. Contract (plan table, cast/set JSON, output folder): pipelines/film/03-previs/
references/previs-rules.md. Headless only: blender --background --factory-startup --python <runner> -- <args>.
"""
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True   # the vendored toolkit stays byte-for-byte as fetched
REPO = Path(__file__).resolve().parents[2]
VENDOR = REPO / "scripts" / "blender" / "vendor" / "scenario-skills" / "skills" / "dcc" / "blender"
for _p in (VENDOR / "scenario-blender-previs-storyboard" / "scripts", VENDOR / "scenario-blender-expert" / "scripts",
           REPO / "scripts" / "film_production"):
    if str(_p) not in sys.path:
        sys.path.append(str(_p))
import beats_check  # noqa: E402  the plan contract's own parser and gate (stdlib only)
import bx_previs as P  # noqa: E402
if str(REPO / "scripts" / "blender") not in sys.path:
    sys.path.append(str(REPO / "scripts" / "blender"))
from blockout_lib import BLOCK_BODY, BLOCK_D, BLOCK_HEAD, BLOCK_W  # noqa: E402  the blockout's figure proportions

RES, FPS, PCT = (1280, 720), 24, 100     # house format: stills and animatic at the output size
AB_LENSES = (35, 50, 85)                 # toolkit procedures P8; the shot's own lens is added
PUSH = 1.1                               # end scale of a fake push-in on a still (toolkit procedures P10)
GREYS = {"grey_dark": P.GREY_DARK, "grey": P.GREY, "grey_light": P.GREY_LIGHT}
PLAN_GROUND = P.GREY_DARK[:3]            # floor-plan background: camera labels outside the set stay legible
STAGE_KEYS = {"boxes", "marks", "line", "travel", "blocking", "shots", "reference"}
BOX_KEYS = {"name", "dims", "loc", "kind", "rot", "colour", "movable", "far"}
SHOT_KEYS = {"subjects", "azimuth", "aim", "loc", "push", "cross", "pov", "travel", "justify",
             "to", "ride", "live", "enters", "keys", "follow", "ease", "lens_from",   # camera moves: end, waypoints, mount, follow, ease
             "detail"}                    # hands, feet, a thing: the face is out of frame by design
# A shot's camera placement and move. A stage layer (merge_layer) replaces them as one group, never key by key: a layer
# entry is the whole camera of its shot, so a base `to` or `azimuth` can never survive under a re-placed start.
CAMERA_KEYS = {"azimuth", "aim", "loc", "push", "to", "ride", "keys", "follow", "ease", "lens_from"}
LAYER_KEYS = {"_stage", "shots", "blocking"}   # the live stage's layer file (scripts/blender/stage_lib.py writes it)
TO_KEYS = {"loc", "aim"}                 # shots.<id>.to: the camera at the shot's last frame
CAM_KEY_KEYS = {"t", "loc", "aim"}       # shots.<id>.keys: camera waypoints at fractions of the shot, eased between
# blocking.<shot>.<name>.keys: block waypoints at fractions of the shot, eased between. Blocks move (journeys, a leap, a
# fall, a lift, a throw: position, facing, tilt); only limbs are never animated (director 2026-11-03: "We animate the
# BLOCKS, we don't animate more than just simple blocks unless we need it").
BLOCK_KEY_KEYS = {"t", "loc", "facing", "tilt", "scale", "hide"}
# Default camera moves from the plan's move verb when the set gives no `to` (each use is written into BUILD_NOTES)
TILT_DEG_S, PAN_DEG_S, ARC_DEG_S, TRACK_M_S, CRANE_M_S = 4.0, 6.0, 4.0, 0.3, 0.3
LIVE_STEP = 2                            # frames between the per-frame audit samples of a moving shot
REF_KEYS = {"image", "anchor", "camera", "kept", "simplified"}   # the set built from a location still; all required
REF_OPTIONAL = {"lines"}                                         # the still's line overlay (RGBA PNG, still-sized)
ANCHOR_KEYS = {"box", "axis", "metres", "note"}                  # box and metres required; axis defaults to z
REF_CAMERA_KEYS = {"loc", "aim", "lens"}                         # all required
ANCHOR_TOL = 0.02                        # metres: the anchor box's dim may differ from the stated scale by this much
LENS_MM = (1, 5000)                      # Blender's lens field range (5.2: hard min 1 mm, clamped silently; soft max 5000)
MATCH_W = 1280                           # match-frame render width cap; the height follows the still's aspect
SHEET_GUTTER, SHEET_BG = 6, 0.06         # the toolkit's contact-sheet tiling (bx_previs._tile)
PARTS = {"chest", "head", "arm_L", "arm_R"}   # the mannequin's layout controls (P.pose keyword names)
NAME = re.compile(r"^[a-z][a-z0-9_]*$")

NOTES = {"cheats": [], "decisions": []}  # what BUILD_NOTES reports as cheated / chosen; one headless run per process


class PrevisError(Exception):
    """A contract problem in the inputs; the message names the file, the key and the fix."""


def note(kind, text):
    NOTES[kind].append(text)


# ----------------------------------------------------------------------------- inputs
def _json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except OSError as e:
        raise PrevisError(f"cannot read {path}: {e.strerror}") from None
    except json.JSONDecodeError as e:
        raise PrevisError(f"{path}: not valid JSON ({e.msg} at line {e.lineno})") from None


def _vec(v, n, where, allow=(2, 3)):
    if not isinstance(v, (list, tuple)) or len(v) not in allow or not all(isinstance(x, (int, float)) for x in v):
        raise PrevisError(f"{where} must be a list of {' or '.join(map(str, allow))} numbers, got {v!r}")
    return tuple(float(x) for x in v) + (0.0,) * (n - len(v))


def _name(n, where):
    n = str(n).lower()
    if not NAME.match(n):
        raise PrevisError(f"{where}: name '{n}' must be lowercase letters, digits and _ (starting with a letter)")
    return n


def cast_from_json(path):
    """{name: {"height_m": 2.03, "colour": [r, g, b], "kind": "human"}} -> {name: {height_m, colour, kind}}.
    Colours are 0-1 floats (Blender object colour); kind is the toolkit's human (default) or robot mannequin.
    The file is project-wide and shared with blender-blockout: only these three keys are read, every other key
    (features, becomes, identity, ...) and every `_`-prefixed name is ignored."""
    data = _json(path)
    if not isinstance(data, dict):
        raise PrevisError(f"{path}: cast must be an object {{name: {{height_m, colour}}}}")
    cast = {}
    for raw, c in data.items():
        if str(raw).startswith("_"):
            continue
        n = _name(raw, f"{path}")
        if not isinstance(c, dict):
            raise PrevisError(f"{path}: {raw} must be an object with height_m and colour, got {c!r}")
        h = c.get("height_m")
        if not isinstance(h, (int, float)) or not 0.1 <= h <= 30:
            raise PrevisError(f"{path}: {raw}.height_m must be metres between 0.1 and 30, got {h!r}")
        col = _vec(c.get("colour"), 3, f"{path}: {raw}.colour", allow=(3,))
        if not all(0 <= x <= 1 for x in col):
            raise PrevisError(f"{path}: {raw}.colour must be 0-1 floats (Blender object colour), got {list(col)}")
        kind = c.get("kind", "human")
        if kind not in ("human", "robot"):
            raise PrevisError(f"{path}: {raw}.kind must be human or robot, got {kind!r}")
        cast[n] = {"height_m": float(h), "colour": col, "kind": kind}
    if not cast:
        raise PrevisError(f"{path}: no cast members (names starting with _ are comments)")
    return cast


def check_song(song, start, seconds):
    """The song must be readable audio covering start .. start + seconds; Blender silently mixes an unreadable file
    to silence, which would ship a mute animatic as delivered."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=duration:format=duration",
                            "-of", "json", str(song)], capture_output=True, text=True)
    except OSError:
        raise PrevisError("ffprobe is not on PATH; it is needed to check the song") from None
    d = json.loads(r.stdout or "{}") if r.returncode == 0 else {}
    if not d.get("streams"):
        raise PrevisError(f"song {song}: no audio stream (not an audio file?)")
    dur = float(d["streams"][0].get("duration") or d.get("format", {}).get("duration") or 0)
    if dur < start + seconds:
        raise PrevisError(f"song {song}: {dur:.2f} s long, the scene needs {start:.2f} + {seconds} s (check --song-start)")
    return dur


def shots_from_plan(plan_md):
    """Parse the Director's Plan with the contract's own parser and gate (beats_check), then build the toolkit's
    BEATS list and SHOTS specs and re-check the grouping with P.shot_list. -> (beats, shots, plan_warnings).
    Neutral intent becomes "" so the toolkit's audit still flags a camera the metres put off the eye line."""
    try:
        text = beats_check.words(plan_md)
    except OSError as e:
        raise PrevisError(f"cannot read plan {plan_md}: {e.strerror}") from None
    plan = beats_check.load_plan(text)
    problems, warnings, _facts = beats_check.check(plan)
    if problems:
        raise PrevisError(f"plan check failed (scripts/film_production/beats_check.py {plan_md}):\n  "
                          + "\n  ".join(problems))
    beats = [t for _, t in plan.beats]
    shots = []
    for row in plan.shots:
        hm = beats_check.HEIGHT_CELL.match(row["height"])
        hclass, metres = hm.group(1).lower(), hm.group(2)
        move, intent = row["move"].strip(), row["intent"].strip()
        hold = move.upper() == "HOLD"
        neutral = intent.lower().rstrip(".") == "neutral"
        spec = {"id": row["id"], "beats": beats_check.parse_beat_spec(row["beats"]), "size": row["size"].lower(),
                "lens": int(beats_check.LENS_CELL.match(row["lens"]).group(1)),
                "height": float(metres) if metres else hclass, "height_plan": row["height"].strip(),
                "move": move, "dur": beats_check.seconds(row["dur"]), "cut": row["cut"].strip(),
                "intent": "" if neutral else (intent if hold else f"{move}: {intent}")}
        if not hold:                       # the camera moves across the shot: a live block, one previs frame per frame
            spec["live"], spec["block"] = True, int(round(spec["dur"] * FPS))
        shots.append(spec)
    try:
        P.shot_list(beats, shots)
    except ValueError as e:
        raise PrevisError(f"beat grouping check failed (bx_previs.shot_list): {e}") from None
    return beats, shots, warnings


def merge_layer(data, layer_json, src):
    """The live stage's layer over the raw set data, before any of it is checked -> (data, summary line).
    The layer is {"shots": {id: camera}, "blocking": {id: {name: block}}} in the set file's own shapes
    (house-rules '## Stage layer'). A layer shot is that shot's whole camera (loc and aim required): it replaces every
    CAMERA_KEYS key of the set's entry and keeps the rest (subjects, cross, enters, ...). A layer block replaces that
    figure's entry in that shot. Shapes are then checked by load_set and apply_staging like any hand-written set."""
    layer = _json(layer_json)
    where = f"stage layer {layer_json}"
    if not isinstance(layer, dict) or set(layer) - LAYER_KEYS:
        bad = sorted(set(layer) - LAYER_KEYS) if isinstance(layer, dict) else layer
        raise PrevisError(f"{where}: top-level keys must be among {sorted(LAYER_KEYS)}; got {bad}")
    lshots, lblock = layer.get("shots", {}), layer.get("blocking", {})
    if not isinstance(lshots, dict) or not isinstance(lblock, dict):
        raise PrevisError(f"{where}: 'shots' and 'blocking' must be JSON objects")
    shots = {k: dict(v) for k, v in data.get("shots", {}).items() if isinstance(v, dict)}
    for sid, o in lshots.items():
        if not isinstance(o, dict) or set(o) - CAMERA_KEYS or not {"loc", "aim"} <= set(o):
            raise PrevisError(f"{where}: shots.{sid} must be the shot's whole camera: loc and aim, plus any of "
                              f"{sorted(CAMERA_KEYS - {'loc', 'aim'})}; got {sorted(o) if isinstance(o, dict) else o!r}")
        shots[sid] = {**{k: v for k, v in shots.get(sid, {}).items() if k not in CAMERA_KEYS}, **o}
    blocking = {k: dict(v) for k, v in data.get("blocking", {}).items() if isinstance(v, dict)}
    for sid, chars in lblock.items():
        if not isinstance(chars, dict):
            raise PrevisError(f"{where}: blocking.{sid} must be {{name: {{loc, facing, keys, ...}}}}")
        blocking.setdefault(sid, {}).update(chars)
    summary = (f"stage layer {Path(layer_json).name}: cameras {', '.join(sorted(lshots)) or 'none'}; blocking "
               + (", ".join(f"{s} {n}" for s in sorted(lblock) for n in sorted(lblock[s])) or "none"))
    return {**data, "shots": shots, "blocking": blocking}, summary


def load_set(set_json, plan_md, layer=None):
    """The scene's set and staging: set.json, or a ```json block under the plan's '## Set' heading (same shape).
    A relative reference image path is read from the folder of the file that holds the set. `layer`: the live stage's
    layer file, merged over the set before the checks (merge_layer)."""
    if layer:
        if set_json:
            data, src, base = _json(set_json), str(set_json), Path(set_json).resolve().parent
        else:
            raise PrevisError("a stage layer needs --set <set.json>: it cannot be merged into a plan's '## Set' block")
        if not isinstance(data, dict):
            raise PrevisError(f"{src}: the set must be a JSON object with {sorted(STAGE_KEYS)}")
        data, summary = merge_layer(data, layer, src)
        note("cheats", summary)
        src = f"{src} + {Path(layer).resolve()}"
    elif set_json:
        data, src, base = _json(set_json), str(set_json), Path(set_json).resolve().parent
    else:
        base = Path(plan_md).resolve().parent
        text = beats_check.words(plan_md)
        sec = re.search(r"^##\s+set\s*$(.*?)(?=^##\s|\Z)", text, re.M | re.S | re.I)
        block = re.search(r"```(?:json)?\s*\n(.*?)```", sec.group(1), re.S) if sec else None
        if not block:
            raise PrevisError(f"no set: pass --set <set.json> or put a ```json block under '## Set' in {plan_md}")
        try:
            data = json.loads(block.group(1))
        except json.JSONDecodeError as e:
            raise PrevisError(f"{plan_md} '## Set' block: not valid JSON ({e.msg} at line {e.lineno})") from None
        src = f"{plan_md} ## Set"
    if not isinstance(data, dict):                # other top-level keys belong to blender-blockout and are ignored
        raise PrevisError(f"{src}: the set must be a JSON object with {sorted(STAGE_KEYS)}")
    if not data.get("marks") or not isinstance(data["marks"], dict):
        raise PrevisError(f"{src}: 'marks' is required: {{name: {{loc: [x, y], facing: deg}}}} for every character in the scene")
    for key, typ in (("boxes", list), ("travel", dict), ("blocking", dict), ("shots", dict)):
        if not isinstance(data.get(key, typ()), typ):
            raise PrevisError(f"{src}: '{key}' must be a {'list' if typ is list else 'JSON object'}")
    if any(not isinstance(v, dict) for v in data.get("blocking", {}).values()):
        raise PrevisError(f"{src}: blocking must be {{shot id: {{name: {{loc, facing, scale, parts}}}}}}")
    st = {"source": src, "boxes": [], "marks": {}, "line": None, "travel": {}, "blocking": {}, "shots": {}}
    for i, b in enumerate(data.get("boxes", [])):
        if not isinstance(b, dict) or not {"name", "dims", "loc"} <= set(b):   # other box keys (becomes) are ignored
            raise PrevisError(f"{src}: boxes[{i}] needs name, dims, loc (optional {', '.join(sorted(BOX_KEYS - {'name', 'dims', 'loc'}))}); got {b!r}")
        col = b.get("colour", "grey_light")
        if isinstance(col, str):
            if col not in GREYS:
                raise PrevisError(f"{src}: boxes[{i}].colour must be one of {sorted(GREYS)} or [r, g, b]")
            col = GREYS[col]
        else:
            col = (*_vec(col, 3, f"{src}: boxes[{i}].colour", allow=(3,)), 1.0)
        if b.get("kind", "box") not in ("box", "cyl", "cone", "sphere"):
            raise PrevisError(f"{src}: boxes[{i}].kind must be box, cyl, cone or sphere")
        if any(x["name"] == str(b["name"]) for x in st["boxes"]):
            raise PrevisError(f"{src}: boxes[{i}].name '{b['name']}' is already a box; every box needs its own name")
        st["boxes"].append({"name": str(b["name"]), "dims": _vec(b["dims"], 3, f"{src}: boxes[{i}].dims", allow=(3,)),
                            "loc": _vec(b["loc"], 3, f"{src}: boxes[{i}].loc"), "kind": b.get("kind", "box"),
                            "rot": float(b.get("rot", 0)), "colour": col, "movable": bool(b.get("movable", False)),
                            "far": bool(b.get("far", False))})
    for raw, m in data["marks"].items():
        n = _name(raw, f"{src} marks")
        if not isinstance(m, dict) or set(m) - {"loc", "facing"} or "loc" not in m:
            raise PrevisError(f"{src}: marks.{raw} must be {{loc: [x, y], facing: deg}}")
        st["marks"][n] = {"loc": _vec(m["loc"], 3, f"{src}: marks.{raw}.loc"), "facing": float(m.get("facing", 0))}
    if "line" in data:
        ln = data["line"]
        if ln is not None and (not isinstance(ln, list) or len(ln) != 2):
            raise PrevisError(f"{src}: line must be [nameA, nameB] or null")
        st["line"] = [_name(x, f"{src} line") for x in ln] if ln else None
        st["line_given"] = True
    st["travel"] = {_name(k, f"{src} travel"): v for k, v in data.get("travel", {}).items()}
    if any(v not in ("left", "right") for v in st["travel"].values()):
        raise PrevisError(f"{src}: travel values must be 'left' or 'right' (screen direction of the journey)")
    for sid, chars in data.get("blocking", {}).items():
        st["blocking"][sid] = {}
        for raw, b in chars.items():
            if not isinstance(b, dict) or set(b) - {"loc", "facing", "scale", "parts", "to", "keys", "ease"}:
                raise PrevisError(f"{src}: blocking.{sid}.{raw} must use loc, facing, scale, parts, to, keys, ease")
            if "to" in b:
                _vec(b["to"], 3, f"{src}: blocking.{sid}.{raw}.to")
            for i, k in enumerate(b.get("keys", [])):
                where = f"{src}: blocking.{sid}.{raw}.keys[{i}]"
                if not isinstance(k, dict) or "t" not in k or set(k) - BLOCK_KEY_KEYS or not 0 <= float(k["t"]) <= 1:
                    raise PrevisError(f"{where} must be {{t: 0..1 of the shot, loc, facing, tilt: [x, y] deg, scale}}")
                if "loc" in k:
                    _vec(k["loc"], 3, where + ".loc")
                if "tilt" in k:
                    _vec(k["tilt"], 2, where + ".tilt", allow=(2,))
            if set(b.get("parts", {})) - PARTS:
                raise PrevisError(f"{src}: blocking.{sid}.{raw}.parts keys must be among {sorted(PARTS)} "
                                  "(rotations in degrees, e.g. \"head\": [20, 0, 0] nods forward)")
            st["blocking"][sid][_name(raw, f"{src} blocking.{sid}")] = b
    for sid, o in data.get("shots", {}).items():
        if not isinstance(o, dict) or set(o) - SHOT_KEYS:
            bad = sorted(set(o) - SHOT_KEYS) if isinstance(o, dict) else o
            raise PrevisError(f"{src}: shots.{sid} keys must be among {sorted(SHOT_KEYS)} (the plan owns size, lens, "
                              f"height, dur and intent); got {bad}")
        st["shots"][sid] = o
    if "reference" in data:
        st["reference"] = _reference(data["reference"], st, base)
    return st


def _keys(d, allowed, required, where):
    """Refuse unknown keys, then missing ones, naming them."""
    if not isinstance(d, dict):
        raise PrevisError(f"{where} must be a JSON object with {', '.join(sorted(allowed))}")
    unknown, missing = sorted(set(d) - allowed), sorted(required - set(d))
    if unknown:
        raise PrevisError(f"{where}: unknown key {', '.join(map(repr, unknown))} (allowed: {', '.join(sorted(allowed))})")
    if missing:
        raise PrevisError(f"{where}: {', '.join(map(repr, missing))} required (house-rules.md, set.json reference)")


def _metres(v, where):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not v > 0:
        raise PrevisError(f"{where} must be a positive number, got {v!r}")
    return float(v)


def _lens(v, where):
    """Focal length in mm within Blender's lens field range (1-5000). Below 1 mm Blender clamps to 1 without a word, so
    the render would not be the lens the stamp names."""
    mm = _metres(v, where)
    if not LENS_MM[0] <= mm <= LENS_MM[1]:
        raise PrevisError(f"{where} must be {LENS_MM[0]}-{LENS_MM[1]} mm (Blender's lens range; it clamps below 1 mm "
                          f"silently), got {v!r}")
    return mm


def _texts(v, where):
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        raise PrevisError(f"{where} must be a list of strings (it may be empty), got {v!r}")
    return list(v)


def _reference(r, st, base):
    """The set's location still (house-rules '## set.json', reference): the image, the scale anchor, Claude's estimate
    of the still's camera in set coordinates, and what was kept and simplified. Shape errors are contract errors (exit
    2); whether the image exists and the anchor box measures to the stated metres is the audit's (reference_audit)."""
    where = f"{st['source']}: reference"
    _keys(r, REF_KEYS | REF_OPTIONAL, REF_KEYS, where)
    img = r["image"]
    if not isinstance(img, str) or not img.strip():
        raise PrevisError(f"{where}.image must be the still's path, relative to the set file's folder or absolute")
    lines = r.get("lines")
    if lines is not None and (not isinstance(lines, str) or not lines.strip()):
        raise PrevisError(f"{where}.lines must be the line overlay's path (an RGBA PNG the still's size, e.g. draft_set.py's "
                          "lines_still.png), relative to the set file's folder or absolute")
    a = r["anchor"]
    _keys(a, ANCHOR_KEYS, {"box", "metres"}, f"{where}.anchor")
    if not isinstance(a["box"], str) or not a["box"]:
        raise PrevisError(f"{where}.anchor.box must name a set box, got {a['box']!r}")
    axis = a.get("axis", "z")
    if axis not in ("x", "y", "z"):
        raise PrevisError(f"{where}.anchor.axis must be x, y or z (the box's dims axis), got {axis!r}")
    if not isinstance(a.get("note", ""), str):
        raise PrevisError(f"{where}.anchor.note must be a string")
    c = r["camera"]
    _keys(c, REF_CAMERA_KEYS, REF_CAMERA_KEYS, f"{where}.camera")
    aim = c["aim"]
    if isinstance(aim, str):
        boxes, marks = [b["name"] for b in st["boxes"]], st["marks"]
        if aim in boxes:
            aim = {"box": aim}
        elif aim.lower() in marks:
            aim = {"mark": aim.lower()}
        else:
            raise PrevisError(f"{where}.camera.aim '{aim}' is not a box or a mark (boxes: {', '.join(boxes) or 'none'}; "
                              f"marks: {', '.join(marks)}); use a name or [x, y, z]")
    else:
        aim = {"point": _vec(aim, 3, f"{where}.camera.aim", allow=(3,))}
    path = Path(img)
    out = {"image": img, "path": path if path.is_absolute() else base / path,
           "anchor": {"box": a["box"], "axis": axis, "metres": _metres(a["metres"], f"{where}.anchor.metres"),
                      "note": a.get("note", "")},
           "camera": {"loc": _vec(c["loc"], 3, f"{where}.camera.loc", allow=(3,)), "aim": aim,
                      "aim_given": c["aim"], "lens": _lens(c["lens"], f"{where}.camera.lens")},
           "kept": _texts(r["kept"], f"{where}.kept"), "simplified": _texts(r["simplified"], f"{where}.simplified")}
    if lines is not None:
        lp = Path(lines)
        out["lines"], out["lines_path"] = lines, lp if lp.is_absolute() else base / lp
    return out


# ----------------------------------------------------------------------------- scene
def house_scene(name):
    """P.setup_scene at the house format (1280x720, 24 fps, 100 %), made the context scene."""
    sc = P.setup_scene(name, res=RES, fps=FPS, pct=PCT)
    if bpy.context.scene != sc:
        raise PrevisError(f"scene '{name}' is not the window scene; frame_set measurements would be stale")
    return sc


def build_set(sc, stage):
    """Real-scale primitives from the set boxes -> {name: object}. Each box is a new object in SET: P.prop reuses any
    object already holding the name, so a leftover of the removed factory scene (Cube, Camera, Light; in no scene) is
    deleted first, and a name an object in a scene already holds is refused."""
    props = {}
    for b in stage["boxes"]:
        old = bpy.data.objects.get(b["name"])
        if old is not None:
            if old.users_scene:
                raise PrevisError(f"{stage['source']}: box '{b['name']}' clashes with the {old.type.lower()} object "
                                  f"'{old.name}' already in scene {old.users_scene[0].name}; rename the box")
            bpy.data.objects.remove(old)
        props[b["name"]] = P.prop(sc, b["name"], b["dims"], b["loc"], color=b["colour"], kind=b["kind"], rot_z=b["rot"])
    return props


def block_figure(sc, name, height, loc, facing=0.0, color=P.BLUE_GREY):
    """A cast member as a plain block, the blockout's figure (blockout_lib.block_figure, same proportions): a body box
    BLOCK_W x BLOCK_D x BLOCK_BODY of the height from the floor and a head sphere BLOCK_HEAD across with its top at the
    height. No limbs and no layout controls: a lift is the block raised, a dip the block lowered or tilted (director,
    2026-11-02: "Pre vis right now needs blocks"). Built in the toolkit's character shape (root empty CH-<name> at the
    feet with height, eye_height = the head's centre, kind "block") so placement, audit and floor plan read it as a
    mannequin. -> root."""
    c = P.coll(sc, f"CH-{name}")
    H = float(height)
    root = bpy.data.objects.new(f"CH-{name}", None)
    root.empty_display_type, root.empty_display_size = "PLAIN_AXES", H * 0.3
    c.objects.link(root)
    body_h = BLOCK_BODY * H
    head_z = body_h + BLOCK_HEAD * H / 2 - 0.01 * H
    for part, kind, dims, centre in (("body", "box", (BLOCK_W * H, BLOCK_D * H, body_h), (0, 0, body_h / 2)),
                                     ("head", "sphere", (BLOCK_HEAD * H,) * 3, (0, 0, head_z))):
        ob = bpy.data.objects.new(f"{name}-{part}", P._bm_mesh(f"{name}-{part}", kind, dims, centre))
        c.objects.link(ob)
        ob.parent, ob.color = root, color
        if part == "head":                 # a crouch shortens the body only: the head stays round and sits on the body
            for path, i, expr in (("scale", 2, "1/s"), ("location", 2, f"{body_h:.6f}*(1-1/s)")):
                d = ob.driver_add(path, i).driver
                d.type, d.expression = "SCRIPTED", expr
                v = d.variables.new()
                v.name, v.type = "s", "TRANSFORMS"
                v.targets[0].id, v.targets[0].transform_type, v.targets[0].transform_space = root, "SCALE_Z", "LOCAL_SPACE"
    root["height"], root["eye_height"], root["kind"] = H, head_z, "block"
    P.pose(root, loc=loc, facing=facing)
    return root


def mannequins(sc, cast, placements):
    """One block figure per placed character at its mark, in its cast colour -> {name: root}. Pre-vis figures are
    blocks, as in the blockout (director 2026-11-02); the cast's kind (human/robot) no longer changes the figure."""
    chars = {}
    for n, m in placements.items():
        if n not in cast:
            raise PrevisError(f"mark '{n}' is not in the cast ({', '.join(cast)})")
        c = cast[n]
        chars[n] = block_figure(sc, n, c["height_m"], m["loc"], facing=m["facing"], color=(*c["colour"], 1.0))
    return chars


def apply_staging(beats, shots, chars, stage, theater=False):
    """Fill each spec's subjects and the set.json per-shot overrides before P.shot_list.
    Subjects default to the characters the shot's beats name, in order of first mention (the first is the main
    subject); a cu/ecu frames only the first; a shot whose beats name nobody frames everyone on a mark."""
    ids = {s["id"] for s in shots}
    for sid in list(stage["shots"]) + list(stage["blocking"]):
        if sid not in ids:
            raise PrevisError(f"{stage['source']}: shot '{sid}' is not in the plan ({', '.join(sorted(ids))})")
    names = list(chars)
    if stage["line"] is None and not stage.get("line_given") and len(names) >= 2:
        stage["line"] = names[:2]
        note("decisions", f"action line defaults to the first two marks: {names[0]} - {names[1]}")
    for n in (stage["line"] or []) + list(stage["travel"]):
        if n not in chars:
            raise PrevisError(f"{stage['source']}: '{n}' (line/travel) has no mark")
    for s in shots:
        o = dict(stage["shots"].get(s["id"], {}))
        if "subjects" in o:
            subj = [_name(x, f"{stage['source']} shots.{s['id']}.subjects") for x in o.pop("subjects")]
            bad = [x for x in subj if x not in chars]
            if bad or not subj:
                raise PrevisError(f"{stage['source']}: shots.{s['id']}.subjects {bad or subj} must name characters with marks")
            note("cheats", f"{s['id']}: subjects set by hand: {', '.join(subj)}")
        else:
            text = " ".join(beats[b - 1] for b in s["beats"]).lower()
            hits = sorted((m.start(), n) for n in names if (m := re.search(rf"\b{re.escape(n)}\b", text)))
            subj = [n for _, n in hits] or names
            if s["size"] in ("cu", "ecu"):
                subj = subj[:1]
            note("decisions", f"{s['id']}: subjects from the beat text: {', '.join(subj)}")
        s["subjects"] = subj
        for k, v in o.items():
            if k == "aim" and isinstance(v, str):
                v = _name(v, f"{stage['source']} shots.{s['id']}.aim")
            if k == "to":
                if not isinstance(v, dict) or set(v) - TO_KEYS or not v:
                    raise PrevisError(f"{stage['source']}: shots.{s['id']}.to must be {{loc: [x, y, z], aim: [x, y, z] "
                                      "or a name}}: the camera at the shot's last frame")
                if "loc" in v:
                    _vec(v["loc"], 3, f"{stage['source']} shots.{s['id']}.to.loc", allow=(3,))
                if isinstance(v.get("aim"), str):
                    v = dict(v, aim=_name(v["aim"], f"{stage['source']} shots.{s['id']}.to.aim"))
                elif "aim" in v:
                    _vec(v["aim"], 3, f"{stage['source']} shots.{s['id']}.to.aim", allow=(3,))
            if k == "keys":
                for i, ck in enumerate(v if isinstance(v, list) else [None]):
                    where = f"{stage['source']}: shots.{s['id']}.keys[{i}]"
                    if not isinstance(ck, dict) or "t" not in ck or set(ck) - CAM_KEY_KEYS or not 0 < float(ck["t"]) <= 1:
                        raise PrevisError(f"{where} must be {{t: 0..1 of the shot, loc: [x, y, z], aim: [x, y, z] or a name}}")
                    if "loc" in ck:
                        _vec(ck["loc"], 3, where + ".loc", allow=(3,))
            if k == "follow" and _name(v, f"{stage['source']} shots.{s['id']}.follow") not in chars:
                raise PrevisError(f"{stage['source']}: shots.{s['id']}.follow '{v}' must name a character with a mark")
            if k == "ride" and _name(v, f"{stage['source']} shots.{s['id']}.ride") not in chars:
                raise PrevisError(f"{stage['source']}: shots.{s['id']}.ride '{v}' must name a character with a mark")
            s[k] = v
            if k == "push":
                note("cheats", f"{s['id']}: push set by hand to {v}")
            if k == "detail" and v:
                note("cheats", f"{s['id']}: detail shot: {subj[0]}'s face is out of frame by design; its eye is not checked")
        moving_content = any("to" in b or "keys" in b for b in stage["blocking"].get(s["id"], {}).values())
        if (o.get("live") or o.get("ride") or moving_content) and not s.get("live"):
            s["live"], s["block"] = True, int(round(s["dur"] * FPS))
            note("decisions", f"{s['id']}: locked camera, live block (moving content: "
                              f"{'the camera rides ' + o['ride'] if o.get('ride') else 'a figure path'})")
        placed = sorted(k for k in o if k in ("azimuth", "aim", "loc"))
        if placed and not theater:
            note("cheats", f"{s['id']}: camera placed by hand ({', '.join(f'{k} {o[k]}' for k in placed)})")
        if theater:                           # one front camera for every block: per-shot placements do not apply
            s.update(cam="CAM-theater", fit="all", size="wide", lens=35, height="eye", subjects=names, intent="")
            for k in ("push", "azimuth", "aim", "loc"):
                s.pop(k, None)
        if theater:
            for k in ("live", "block", "to", "ride", "enters"):
                s.pop(k, None)
    if theater:
        note("decisions", "theater pass: one locked-off 35 mm camera at mean eye height framing every mark at every block")


def block_shots(sc, table, chars, props, stage, hooks=()):
    """Stepped blocking (Charge): at each shot's first frame apply the set.json blocking, run the block hooks, key
    every movable, then force CONSTANT keys. -> movables (characters, their controls, movable set pieces)."""
    P.activate(sc)
    movers = P.movables(*chars.values()) + [props[b["name"]] for b in stage["boxes"] if b["movable"]]
    loose = {b["name"]: props[b["name"]] for b in stage["boxes"] if b["movable"]}
    chars_only, chars = chars, {**loose, **chars}    # blocking may also place and key a movable set box (a crumbling ledge)
    for t in table:
        f = t["frame"]
        sc.frame_set(f)                          # holds the previous block's pose
        for n, b in stage["blocking"].get(t["id"], {}).items():
            if n not in chars:
                raise PrevisError(f"{stage['source']}: blocking.{t['id']}.{n} has no mark")
            parts = {k: tuple(v) for k, v in b.get("parts", {}).items()}
            if parts and chars[n].get("kind") == "block":
                note("decisions", f"{t['id']}: {n} parts {sorted(parts)} ignored: pre-vis figures are blocks (no limbs)")
                parts = {}
            P.pose(chars[n], loc=_vec(b["loc"], 3, f"blocking.{t['id']}.{n}.loc") if "loc" in b else None,
                   facing=b.get("facing"), **parts)
            _set_scale(chars[n], b.get("scale"))
            note("cheats", f"{t['id']}: {n} re-blocked ({', '.join(sorted(b))})")
        for sid, fn in hooks:
            if sid in (None, t["id"]):
                fn(f, t, chars, props)
                note("cheats", f"{t['id']}: block hook {fn.__name__}")
        P.key_block(movers, f)
    P.make_stepped(movers)
    left = P.stepped_report(movers)
    if left:
        raise PrevisError(f"blocking keys not stepped after make_stepped: {left}")
    figure_paths(sc, table, chars, stage)
    chars = chars_only
    return movers


def _eye_z_rotated(obj):
    """The toolkit's eye_z (bx_previs) reads the eye straight above the root; a block that flips, dips or falls is
    tilted, so its eye is the head's real world height: the root's matrix applied to (0, 0, eye_height)."""
    return (obj.matrix_world @ Vector((0.0, 0.0, obj["eye_height"]))).z


P.eye_z = _eye_z_rotated          # blocks tilt now (director 2026-11-03); every audit reads the tilted head


def _ease(fcs, f0, f1, ease=True):
    """Bezier ease (or LINEAR with ease=False: a move that carries across the cut at constant speed, like the ballroom
    arc and the pair's travel) on every key of these curves from frame f0 up to (not including) f1; the key at f1 stays
    CONSTANT so the pose holds until the next shot's stepped key."""
    for fc in fcs:
        for k in fc.keyframe_points:
            x = int(round(k.co.x))
            if f0 <= x < f1 and not ease:
                k.interpolation = "LINEAR"
            elif f0 <= x < f1:
                k.interpolation, k.easing = "BEZIER", "AUTO"
                k.handle_left_type = k.handle_right_type = "AUTO_CLAMPED"
            elif x == f1:
                k.interpolation = "CONSTANT"
        fc.update()


def _set_scale(root, scale):
    """A block's scale: one number (a figure that is a different size, a cheat) or [x, y, z]. A crouch is
    [1, 1, 0.6]: only the height shrinks, the body keeps its width (director 2026-12-01: a person never grows)."""
    if scale is None:
        return
    root.scale = (float(scale),) * 3 if isinstance(scale, (int, float)) else tuple(float(x) for x in scale)


def figure_keys(sc, t, root, n, keys, ease=True):
    """blocking.<shot>.<name>.keys: block waypoints at fractions of the shot (t 0..1), eased between: a journey, a leap,
    a fall, a lift, a throw as position, facing, tilt and scale of the block. Limbs are never keyed."""
    f, end = t["frame"], t["frame"] + t["block"] - 1
    last = f
    for k in sorted(keys, key=lambda k: float(k["t"])):
        fr = f + int(round(float(k["t"]) * (end - f)))
        sc.frame_set(fr)
        P.pose(root, loc=_vec(k["loc"], 3, "key loc") if "loc" in k else None, facing=k.get("facing"))
        _set_scale(root, k.get("scale"))
        if "tilt" in k:
            root.rotation_euler.x, root.rotation_euler.y = (math.radians(a) for a in k["tilt"])
        for p in ("location", "rotation_euler", "scale"):
            root.keyframe_insert(p, frame=fr)
        if "hide" in k:                    # the block leaves the picture from this key on (true) or returns (false):
            for ob in [root, *root.children_recursive]:   # the stretch the prompt performs with no motion reference
                if ob.type == "MESH":
                    first = not (ob.animation_data and ob.animation_data.action and
                                 any(fc.data_path == "hide_render" for fc in P.fcurves(ob)))
                    if first and fr > sc.frame_start:   # a lone key holds back to frame 1: shown until this key
                        ob.hide_render = ob.hide_viewport = False
                        ob.keyframe_insert("hide_render", frame=sc.frame_start)
                        ob.keyframe_insert("hide_viewport", frame=sc.frame_start)
                    ob.hide_render = ob.hide_viewport = bool(k["hide"])
                    ob.keyframe_insert("hide_render", frame=fr)
                    ob.keyframe_insert("hide_viewport", frame=fr)
        last = max(last, fr)
    _ease([fc for fc in P.fcurves(root) if fc.data_path in ("location", "rotation_euler", "scale")], f, last, ease)
    sc.frame_set(f)
    note("decisions", f"{t['id']}: {n} moves through {len(keys)} block keys (eased), frames {f}-{last}")


def figure_paths(sc, table, chars, stage):
    """blocking.<shot>.<name>.to: a position path inside a live block, linear from the shot's first frame to its last
    (a vehicle or a creature at cruising speed: the dragon flying). blocking.<shot>.<name>.keys: eased block waypoints
    (figure_keys) for everything else that moves."""
    for t in table:
        for n, b in stage["blocking"].get(t["id"], {}).items():
            if "keys" in b:
                if not t.get("live"):
                    raise PrevisError(f"{stage['source']}: blocking.{t['id']}.{n}.keys needs a live block")
                figure_keys(sc, t, chars[n], n, b["keys"], ease=b.get("ease", True))
            if "to" not in b:
                continue
            if not t.get("live"):
                raise PrevisError(f"{stage['source']}: blocking.{t['id']}.{n}.to needs a live block (a moving shot)")
            root, f, end = chars[n], t["frame"], t["frame"] + t["block"] - 1
            sc.frame_set(f)
            start = root.location.copy()
            root.location = _vec(b["to"], 3, f"blocking.{t['id']}.{n}.to")
            root.keyframe_insert("location", frame=end)
            for fc in P.fcurves(root):          # only this shot's keys: never re-step another shot's moving keys
                if fc.data_path != "location":
                    continue
                for k in fc.keyframe_points:
                    x = int(round(k.co.x))
                    if x == f:
                        k.interpolation = "LINEAR"
                    elif x == end:
                        k.interpolation = "CONSTANT"
            root.location = start
            sc.frame_set(f)
            note("cheats", f"{t['id']}: {n} travels a position path {tuple(round(v, 2) for v in start)} -> "
                           f"{tuple(round(v, 2) for v in b['to'])} across the shot (placement only)")


def resolve_heights(sc, table, chars):
    """Turn a plan height of low/high/between without metres into metres from the subjects' eye lines at the shot's
    frame: low = half the lowest eye line, high = the highest eye line + 1.0 m, between = midway between them."""
    P.activate(sc)
    for t in table:
        h = t.get("height")
        if h not in ("low", "high", "between"):
            continue
        sc.frame_set(t["frame"])
        eyes = [P.eye_z(chars[n]) for n in t["subjects"]]
        z = {"low": 0.5 * min(eyes), "high": max(eyes) + 1.0, "between": (min(eyes) + max(eyes)) / 2}[h]
        t["height"] = round(z, 3)
        note("decisions", f"{t['id']}: '{h}' with no metres -> camera at {z:.2f} m")


def _footprint():
    """The set's XY footprint: (lo_x, hi_x, lo_y, hi_y) over every box in the SET collection; None with no boxes."""
    c = bpy.data.collections.get("SET")
    pts = [o.matrix_world @ Vector(b) for o in (c.objects if c else ()) if o.type == "MESH" for b in o.bound_box]
    if not pts:
        return None
    return min(p.x for p in pts), max(p.x for p in pts), min(p.y for p in pts), max(p.y for p in pts)


def _outside(fp, x, y):
    return fp is not None and not (fp[0] <= x <= fp[1] and fp[2] <= y <= fp[3])


def outside_set(sc, table):
    """Shot cameras standing outside the set's XY footprint (the extents of every box in the SET collection): a wall
    cheat the pictures hide. -> one warning line per shot; none when the set has no boxes."""
    fp, out = _footprint(), []
    for t in table:
        sc.frame_set(t["frame"])
        p = bpy.data.objects[t["camera"]].matrix_world.translation
        if _outside(fp, p.x, p.y):
            out.append(f"{t['id']}: camera outside the set bounds ({p.x:.2f}, {p.y:.2f}); wall cheat")
    return out


def reference_audit(stage):
    """The set.json reference rules -> (problems, warnings, (width, height) of the still or None). Problems: the still
    is missing or unreadable, the anchor box is not a set box, or its dim on the anchor axis is more than ANCHOR_TOL off
    the stated metres. Warning: the reference camera stands outside the set footprint (a wall cheat, as for shots)."""
    ref = stage.get("reference")
    if not ref:
        return [], [], None
    problems, warnings, size = [], [], None
    if not ref["path"].is_file():
        problems.append(f"reference: image not found: {ref['image']} ({ref['path'].as_posix()})")
    else:
        try:
            im = bpy.data.images.load(str(ref["path"]), check_existing=False)
        except RuntimeError:
            problems.append(f"reference: image {ref['image']} cannot be read by Blender")
        else:
            size = tuple(im.size)
            bpy.data.images.remove(im)
            if not all(size):
                problems.append(f"reference: image {ref['image']} has no pixels")
                size = None
    if "lines_path" in ref:                          # the lines panel registers only on a still-sized overlay
        if not ref["lines_path"].is_file():
            problems.append(f"reference: lines not found: {ref['lines']} ({ref['lines_path'].as_posix()})")
        else:
            try:
                lm = bpy.data.images.load(str(ref["lines_path"]), check_existing=False)
            except RuntimeError:
                problems.append(f"reference: lines {ref['lines']} cannot be read by Blender")
            else:
                lsize = tuple(lm.size)
                bpy.data.images.remove(lm)
                if size and lsize != size:
                    problems.append(f"reference: lines {ref['lines']} is {lsize[0]}x{lsize[1]} but the still is "
                                    f"{size[0]}x{size[1]}; the overlay must be the still's size")
    a = ref["anchor"]
    box = next((b for b in stage["boxes"] if b["name"] == a["box"]), None)
    if box is None:
        problems.append(f"reference: anchor box '{a['box']}' is not in boxes "
                        f"({', '.join(b['name'] for b in stage['boxes']) or 'none'})")
    else:
        dim = box["dims"]["xyz".index(a["axis"])]
        if abs(dim - a["metres"]) > ANCHOR_TOL + 1e-9:
            problems.append(f"reference: anchor box '{a['box']}' {a['axis']} is {dim:.2f} m but the anchor says "
                            f"{a['metres']:.2f} m (off by {abs(dim - a['metres']):.2f} m; tolerance {ANCHOR_TOL} m)")
    x, y, _ = ref["camera"]["loc"]
    if _outside(_footprint(), x, y):
        warnings.append(f"reference: camera outside the set bounds ({x:.2f}, {y:.2f}); wall cheat")
    return problems, warnings, size


def _aim_point(aim, chars, props):
    """A reference camera aim -> world point: a box's bounding-box centre (the object build_set made for it), a
    character's eye, or the point given."""
    if "point" in aim:
        return Vector(aim["point"])
    if "mark" in aim:
        o = chars[aim["mark"]]
        return Vector((*o.matrix_world.translation.xy, P.eye_z(o)))
    o = props[aim["box"]]
    return sum((o.matrix_world @ Vector(c) for c in o.bound_box), Vector()) / 8


def _pixels(path, w, h):
    """An image file as an (h, w, 4) float array of its stored values (bottom row first), scaled to w x h. Non-Color
    keeps a 16-bit or float file from being linearised, so every panel holds display-encoded values like an 8-bit PNG."""
    import numpy as np
    im = bpy.data.images.load(str(path), check_existing=False)
    try:
        im.colorspace_settings.name = "Non-Color"
        if tuple(im.size) != (w, h):
            im.scale(w, h)
        a = np.empty(w * h * 4, dtype=np.float32)
        im.pixels.foreach_get(a)
        return a.reshape(h, w, 4)
    finally:
        bpy.data.images.remove(im)


def _readable(path):
    """path when Blender can load it as an image with pixels, else None."""
    if path is None or not path.is_file():
        return None
    try:
        im = bpy.data.images.load(str(path), check_existing=False)
    except RuntimeError:
        return None
    ok = all(im.size)
    bpy.data.images.remove(im)
    return path if ok else None


def ref_aim_point(ref, chars, props):
    """The reference camera's aim as a world point, rounded to 0.1 mm (+ 0.0: no "-0.00" on a stamp)."""
    return Vector(round(v, 4) + 0.0 for v in _aim_point(ref["camera"]["aim"], chars, props))


def ref_stamp(ref, aim):
    """The reference's stamp line: 'scale: <box> <axis> = <m> m | camera loc (x, y, z) aim [<name> ](x, y, z) <lens> mm'."""
    a, c = ref["anchor"], ref["camera"]
    aim_txt = (f"{c['aim_given']} " if isinstance(c["aim_given"], str) else "") + \
        f"({aim.x:.2f}, {aim.y:.2f}, {aim.z:.2f})"
    return (f"scale: {a['box']} {a['axis']} = {a['metres']:.2f} m | camera loc "
            f"({c['loc'][0]:.2f}, {c['loc'][1]:.2f}, {c['loc'][2]:.2f}) aim {aim_txt} {c['lens']:g} mm")


def match_frame(sc, table, stage, chars, props, out, size):
    """The reference camera's view of the grey set beside the location still, at the first shot's frame and the
    still's aspect (width MATCH_W, or the still's width if smaller). Writes match_frame.png (match_sheet) and
    match_frame.json. -> the json's facts plus the two paths."""
    iw, ih = size
    w = min(MATCH_W, iw)
    png, js = out / "match_frame.png", out / "match_frame.json"
    facts = match_sheet(sc, table[0]["frame"], stage, chars, props, png, size, (w, max(1, round(w * ih / iw))))
    js.write_text(json.dumps(facts, indent=1), encoding="utf-8")
    return {**facts, "png": png, "json": js}


def match_sheet(sc, frame, stage, chars, props, png, size, res):
    """Renders the SET collection alone (no mannequins) from the reference camera at `frame` and res (w, h), in a
    scratch scene removed afterwards, and writes `png`: a stamp strip naming the scale anchor and the camera over three
    panels at equal height (reference | grey render | 50/50 blend; tiled like the contact sheet). With a reference
    `lines` overlay a fourth panel shows the grey render with the still's lines composited over it by their alpha, and
    the stamp ends "| lines". size is the still's (width, height). -> match_frame.json's facts."""
    import numpy as np
    ref = stage["reference"]
    a, c = ref["anchor"], ref["camera"]
    iw, ih = size
    w, h = res
    g = SHEET_GUTTER
    lines = _readable(ref.get("lines_path"))        # a missing or unreadable overlay is the audit's problem, not a crash
    n = 4 if lines else 3
    P.activate(sc)
    sc.frame_set(frame)
    aim = ref_aim_point(ref, chars, props)
    box = next((b for b in stage["boxes"] if b["name"] == a["box"]), None)
    ms = P.setup_scene(f"{sc.name} match", res=(w, h), fps=FPS, pct=100)   # links the SET collection, Workbench greys
    cd = bpy.data.cameras.new("CAM-reference")
    cam = bpy.data.objects.new("CAM-reference", cd)
    tmp = Path(tempfile.mkdtemp(prefix="previs_match_"))
    try:
        ms.collection.objects.link(cam)
        cd.sensor_fit, cd.sensor_width, cd.lens = "HORIZONTAL", P.SENSOR_W, c["lens"]
        cd.clip_start, cd.clip_end = 0.01, 200.0
        cam.location = c["loc"]
        P.look_at(cam, aim)
        ms.camera = cam
        grey = P.render_frame(ms, frame, str(tmp / "grey.png"))
        text = f"match frame | {ref_stamp(ref, aim)} | reference / grey set / 50-50 blend" + (" | lines" if lines else "")
        sw = n * w + (n - 1) * g                             # the strip spans the panels and their gutters
        font = max(10, min(max(12, h // 24), int(sw / (0.62 * (len(text) + 2)))))   # mono font: ~0.6 em per char
        sh = int(font * 1.6)
        for lc in ms.view_layers[0].layer_collection.children:
            lc.exclude = True                                # the strip is the stamp on an empty world
        ms.render.resolution_x, ms.render.resolution_y = sw, sh
        P._stamp(ms.render, text, size=font)
        strip = P.render_frame(ms, frame, str(tmp / "strip.png"))
        refp, greyp = _pixels(ref["path"], w, h), _pixels(grey, w, h)
        panels = [refp, greyp, 0.5 * refp + 0.5 * greyp]
        if lines:
            lp = _pixels(lines, w, h)
            panels.append(greyp * (1 - lp[..., 3:4]) + lp * lp[..., 3:4])   # the still's lines over the grey render
        sheet = np.full((3 * g + h + sh, sw + 2 * g, 4), SHEET_BG, dtype=np.float32)
        for i, panel in enumerate(panels):
            sheet[g:g + h, g + i * (w + g):g + i * (w + g) + w] = panel     # rows are stored bottom-up
        sheet[2 * g + h:2 * g + h + sh, g:g + sw] = _pixels(strip, sw, sh)
        sheet[..., 3] = 1.0
        img = bpy.data.images.new("PREVIS_match_frame", sheet.shape[1], sheet.shape[0], alpha=True)
        try:
            img.pixels.foreach_set(sheet.ravel())
            img.filepath_raw, img.file_format = str(png), "PNG"
            img.save()
        finally:
            bpy.data.images.remove(img)
    finally:
        P.activate(sc)
        bpy.data.scenes.remove(ms)
        bpy.data.objects.remove(cam)
        bpy.data.cameras.remove(cd)
        shutil.rmtree(tmp, ignore_errors=True)
    facts = {"image": ref["image"], "image_resolved": ref["path"].resolve().as_posix(), "image_size": [iw, ih],
             "render_size": [w, h], "frame": frame, "set": stage["source"].replace("\\", "/"),
             "camera": {"loc": list(c["loc"]), "aim": c["aim_given"], "aim_point": [round(v, 4) for v in aim],
                        "lens": c["lens"], "sensor_width_mm": P.SENSOR_W},
             "anchor": {**a, "measured": box["dims"]["xyz".index(a["axis"])] if box else None},
             "sheet": png.name, "panels": ["reference", "grey render (set only)", "50/50 blend"], "stamp": text}
    if lines:
        facts.update(lines=ref["lines"], lines_resolved=lines.resolve().as_posix())
        facts["panels"].append("grey render + still lines")
    return facts


def movers_between_shots(sc, table, chars):
    """Characters whose root moves between consecutive shots (the floor plan's journeys)."""
    P.activate(sc)
    seen = {}
    for t in table:
        sc.frame_set(t["frame"])
        for n, o in chars.items():
            seen.setdefault(n, []).append(o.matrix_world.translation.copy())
    return [n for n, ps in seen.items() if any((b - a).length > 0.05 for a, b in zip(ps, ps[1:]))]


# ----------------------------------------------------------------------------- outputs
def _verb(move):
    return move.split("(")[0].strip().lower()


def _point(v, chars):
    if isinstance(v, str):
        o = chars[v]
        return Vector((*o.matrix_world.translation.xy, P.eye_z(o)))
    return Vector(v)


def _end_camera(t, loc0, aim0, chars):
    """The camera at the shot's last frame: the set's `to`, else the plan's move verb at the house rates. -> (loc, aim,
    how) or None for a verb with no camera path (held, noted)."""
    from mathutils import Matrix
    o = t.get("to")
    if o:
        return (Vector(o["loc"]) if "loc" in o else loc0.copy(), _point(o["aim"], chars) if "aim" in o else aim0.copy(),
                "set file")
    v, secs = _verb(t["move"]), float(t["dur"])
    f = aim0 - loc0
    d = f.length
    f.normalize()
    right = f.cross(Vector((0, 0, 1))).normalized()
    if any(k in v for k in ("push", "dolly in", "move in", "creep in", "zoom in")) and "out" not in v:
        return loc0 + f * d * (1 - 1 / PUSH), aim0.copy(), f"push in to 1/{PUSH} of the distance"
    if any(k in v for k in ("pull back", "pull out", "dolly out", "push out")):
        return loc0 - f * d * (PUSH - 1), aim0.copy(), f"pull back to {PUSH}x the distance"
    if "tilt" in v:
        ang = math.radians(TILT_DEG_S * secs) * (-1 if "down" in v else 1)
        return loc0.copy(), loc0 + Matrix.Rotation(ang, 3, right) @ (aim0 - loc0), f"tilt {TILT_DEG_S} deg/s"
    if "pan" in v:
        ang = math.radians(PAN_DEG_S * secs) * (-1 if "right" in v else 1)
        return loc0.copy(), loc0 + Matrix.Rotation(ang, 3, "Z") @ (aim0 - loc0), f"pan {PAN_DEG_S} deg/s"
    if "arc" in v or "orbit" in v:
        ang = math.radians(ARC_DEG_S * secs) * (1 if "right" in v else -1)
        return aim0 + Matrix.Rotation(ang, 3, "Z") @ (loc0 - aim0), aim0.copy(), f"arc {ARC_DEG_S} deg/s"
    if "track" in v or "truck" in v:
        sh = right * TRACK_M_S * secs * (1 if "right" in v else -1)
        return loc0 + sh, aim0 + sh, f"track {TRACK_M_S} m/s"
    if any(k in v for k in ("crane", "boom", "pedestal", "jib")):
        sh = Vector((0, 0, CRANE_M_S * secs * (-1 if "down" in v else 1)))
        return loc0 + sh, aim0 + sh, f"crane {CRANE_M_S} m/s"
    return None


def animate_cameras(sc, table, chars):
    """The plan's camera moves (director 2026-11-02: "There's no camera movements on these shots."): every live shot's
    camera is keyed linearly from where build_shots placed it (first frame) to its end camera (last frame), or, with
    `ride`, parented to that figure so it travels with the figure's path. HOLD shots stay locked. Writes t['camera_end']."""
    P.activate(sc)
    for t in table:
        if not t.get("live"):
            continue
        cam = bpy.data.objects[t["camera"]]
        f, end = t["frame"], t["frame"] + t["block"] - 1
        sc.frame_set(f)
        loc0, aim0 = cam.matrix_world.translation.copy(), Vector(cam["aim"])
        if t.get("ride"):
            root = chars[t["ride"]]
            mw = cam.matrix_world.copy()
            cam.parent = root
            cam.matrix_parent_inverse = root.matrix_world.inverted()
            cam.matrix_world = mw
            sc.frame_set(end)
            m = cam.matrix_world
            fwd = m.to_quaternion() @ Vector((0, 0, -1))
            t["camera_end"] = {"loc": [round(x, 3) for x in m.translation],
                               "aim": [round(x, 3) for x in m.translation + fwd * (aim0 - loc0).length],
                               "how": f"rides {t['ride']}"}
            sc.frame_set(f)
            continue
        if t.get("keys"):                  # waypoints: the move shaped by the set file
            pts, loc, aim = [(f, loc0, aim0)], loc0, aim0
            for ck in sorted(t["keys"], key=lambda k: float(k["t"])):
                loc = Vector(ck["loc"]) if "loc" in ck else loc
                aim = _point(ck["aim"], chars) if "aim" in ck else aim
                pts.append((f + int(round(float(ck["t"]) * (end - f))), loc, aim))
            loc1, aim1, how = loc, aim, f"{len(t['keys'])} waypoints (set file)"
        else:
            e = _end_camera(t, loc0, aim0, chars)
            if e is None:
                note("decisions", f"{t['id']}: '{t['move']}' names no camera path; the camera holds its first frame")
                continue
            loc1, aim1, how = e
            if how != "set file":
                note("decisions", f"{t['id']}: '{t['move']}' animated by the house rate ({how})")
            pts = [(f, loc0, aim0), (end, loc1, aim1)]
        rot0 = cam.rotation_euler.copy()
        for frame, loc, aim in pts:
            cam.location = loc
            cam.rotation_euler = (aim - loc).to_track_quat("-Z", "Y").to_euler("XYZ", rot0)
            rot0 = cam.rotation_euler.copy()
            cam.keyframe_insert("location", frame=frame)
            if not t.get("follow"):
                cam.keyframe_insert("rotation_euler", frame=frame)
        _ease(P.fcurves(cam), f, end + 1, t.get("ease", True))   # eased starts and stops unless the move runs on
        if t.get("lens_from"):             # a zoom with the move: lens_from on every point but the last, the plan's lens there
            for frame, _l, _a in pts:
                cam.data.lens = float(t["lens_from"]) if frame != pts[-1][0] else float(t["lens"])
                cam.data.keyframe_insert("lens", frame=frame)
            _ease(P.fcurves(cam.data), f, end + 1, t.get("ease", True))
            how += f", zoom {t['lens_from']:g} to {t['lens']:g} mm"
        if t.get("follow"):                # the aim stays on the subject while the camera travels its path
            subj = chars[t["follow"]]
            for fr in range(f, end + 1, 2):    # aim at the block's centre (tilt-aware) every other frame
                sc.frame_set(fr)
                c = cam.matrix_world.translation.copy()
                a = subj.matrix_world @ Vector((0.0, 0.0, 0.55 * subj["height"]))
                cam.rotation_euler = (a - c).to_track_quat("-Z", "Y").to_euler("XYZ", cam.rotation_euler)
                cam.keyframe_insert("rotation_euler", frame=fr)
            how += f", aim follows {t['follow']}"
        t["camera_end"] = {"loc": [round(x, 3) for x in loc1], "aim": [round(x, 3) for x in aim1], "how": how}
        sc.frame_set(f)


def first_frame_eyes(sc, table, chars, rep):
    """What the toolkit's first-frame eye check cannot know. A detail shot (`detail`: hands, feet, a thing; the face is
    out of frame by design) has no eye to find, so its eye problems are dropped. A block that lies or leans (tilt) has
    its head away from the spot above its feet, where the toolkit looks for the eye: its eye is read again at the
    head's real place, in the toolkit's words."""
    from bpy_extras.object_utils import world_to_camera_view as w2c
    P.activate(sc)
    for t in table:
        if not t.get("subjects"):
            continue
        n = t["subjects"][0]
        o, mine = chars[n], f"{t['id']}: main subject {n} eye"
        sc.frame_set(t["frame"])
        tilted = abs(o.rotation_euler.x) > 1e-3 or abs(o.rotation_euler.y) > 1e-3
        if not (t.get("detail") or tilted):
            continue
        rep["problems"] = [x for x in rep["problems"] if not x.startswith(mine)]
        if t.get("detail") or t.get("enters"):
            continue
        cam = bpy.data.objects[t["camera"]]
        eye = o.matrix_world @ Vector((0.0, 0.0, o["eye_height"]))
        v = w2c(sc, cam, eye)
        if not (v.z > 0 and 0 <= v.x <= 1 and 0 <= v.y <= 1):
            rep["problems"].append(f"{mine} line out of frame")
        else:
            vis, blk = P.line_of_sight(sc, cam.matrix_world.translation, eye, o)
            if not vis:
                rep["problems"].append(f"{mine} hidden behind {blk}")
    sc.frame_set(table[0]["frame"])


def live_audit(sc, table, chars, rep):
    """Every sampled frame of a moving shot (every LIVE_STEP frames and the last): the main subject's eye and head top
    inside the frame (headroom), the eye unblocked on the first and last frames. A shot whose subject `enters` is judged
    on its last frame instead of its first (the toolkit's first-frame eye problem for it is replaced)."""
    from bpy_extras.object_utils import world_to_camera_view as w2c
    P.activate(sc)
    inside = lambda v: v.z > 0 and 0 <= v.x <= 1 and 0 <= v.y <= 1  # noqa: E731
    for t in table:
        if not t.get("live") or not t.get("subjects") or t.get("detail"):
            continue
        n = t["subjects"][0]
        o, cam = chars[n], bpy.data.objects[t["camera"]]
        f, end = t["frame"], t["frame"] + t["block"] - 1
        moving_cam = t.get("move", "").upper() != "HOLD" or t.get("ride")
        if t.get("enters"):
            rep["problems"] = [x for x in rep["problems"] if not x.startswith(f"{t['id']}: main subject")]
        frames = sorted(set(range(f, end + 1, LIVE_STEP)) | {end}) if moving_cam else ([end] if t.get("enters") else [])
        bad = []
        for fr in frames:
            sc.frame_set(fr)
            mw = o.matrix_world                 # tilt-aware: a block that flips, dips or falls carries its head with it
            top = mw @ Vector((0.0, 0.0, o["height"]))
            eye = mw @ Vector((0.0, 0.0, o["eye_height"]))
            e, tp = w2c(sc, cam, eye), w2c(sc, cam, top)
            if not inside(e):
                bad.append(f"eye out at f{fr}")
            elif not inside(tp):
                bad.append(f"head cut at f{fr}")
            elif fr in (f, end):
                vis, blk = P.line_of_sight(sc, cam.matrix_world.translation, eye, o)
                if not vis:
                    bad.append(f"eye hidden behind {blk} at f{fr}")
        row = next((r for r in rep["rows"] if r["id"] == t["id"]), None)
        if row is not None:
            row["live"] = {"frames": [f, end], "sampled": len(frames), "problems": bad[:5]}
        if bad:
            rep["problems"].append(f"{t['id']}: moving shot, main subject {n}: {'; '.join(bad[:3])}"
                                   + (f" (+{len(bad) - 3} more)" if len(bad) > 3 else ""))
    sc.frame_set(table[0]["frame"])


class figures_hidden:
    """with figures_hidden(chars): every figure and anything parented to one (not a riding camera) is hidden from the
    render: the characters-off pass."""
    def __init__(self, chars):
        self.objs = [o for r in chars.values() for o in (r, *r.children_recursive)
                     if o.type != "CAMERA" and not o.hide_render]

    def __enter__(self):
        for o in self.objs:
            o.hide_render = True

    def __exit__(self, *exc):
        for o in self.objs:
            o.hide_render = False


def contact_sheet_moves(sc, table, out, chars):
    """Stamped thumbs (thumbs/<id>_v001.png at the first frame; <id>_mid / <id>_end for moving shots) tiled three to a
    row: a moving shot fills a row (first / mid / last); held shots share rows."""
    first = P.render_stills(sc, table, str(out / "thumbs"), stamp=True, chars=chars)
    more = []
    for t in table:
        if t.get("live"):
            more += [dict(t, id=f"{t['id']}_mid", frame=t["frame"] + t["block"] // 2),
                     dict(t, id=f"{t['id']}_end", frame=t["frame"] + t["block"] - 1)]
    extra = P.render_stills(sc, more, str(out / "thumbs"), stamp=True, chars=chars) if more else {}
    order = []
    for t in table:
        order.append(first[t["id"]])
        if t.get("live"):
            order += [extra[f"{t['id']}_mid"], extra[f"{t['id']}_end"]]
    return P._tile(order, 3, P._versioned(str(out), "contact_sheet"))


def _ab_live(sc, t, lenses, out_dir):
    """Lens A/B on a moving shot's first frame: the camera's keys and mount are lifted for the renders (the toolkit's
    A/B moves an unkeyed camera) and put back after."""
    cam = bpy.data.objects[t["camera"]]
    sc.frame_set(t["frame"])
    mw = cam.matrix_world.copy()
    action = cam.animation_data.action if cam.animation_data else None
    parent, inv = cam.parent, cam.matrix_parent_inverse.copy()
    try:
        if cam.animation_data:
            cam.animation_data.action = None
        cam.parent = None
        cam.matrix_world = mw
        return P.ab_lens(sc, t, lenses, out_dir)
    finally:
        if parent is not None:
            cam.parent, cam.matrix_parent_inverse = parent, inv
        if action is not None:
            cam.animation_data.action = action
        sc.frame_set(t["frame"])


def fresh_out(out_dir):
    """The version folder must be new or empty: one run = one ledger version, nothing overwritten."""
    out = Path(out_dir).resolve()
    if out.exists() and any(out.iterdir()):
        raise PrevisError(f"{out} already holds a run; pre-vis versions are never overwritten. Use the next version "
                          "folder (v002, v003, ...)")
    out.mkdir(parents=True, exist_ok=True)
    return out


def _versioned(out, label, ext):
    v = 1
    while (out / f"{label}_v{v:03d}{ext}").exists():
        v += 1
    return out / f"{label}_v{v:03d}{ext}"


def _probe(mp4, want_frames, audio):
    """ffprobe facts and the checks that matter: 1280x720, 24 fps, frame count, audio present when a song is given."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_entries",
                            "stream=codec_type,codec_name,width,height,r_frame_rate,nb_read_frames,duration"
                            ":format=duration", "-of", "json", str(mp4)], capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError) as e:
        return {"error": f"ffprobe failed: {e}"}, [f"{Path(mp4).name}: ffprobe could not read it"]
    d = json.loads(r.stdout)
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), {})
    a = next((s for s in d.get("streams", []) if s.get("codec_type") == "audio"), None)
    facts = {"video": f"{v.get('codec_name')} {v.get('width')}x{v.get('height')} {v.get('r_frame_rate')} fps "
                      f"{v.get('nb_read_frames')} frames {float(v.get('duration', 0)):.3f} s",
             "audio": f"{a.get('codec_name')} {float(a.get('duration', 0)):.3f} s" if a else "none",
             "container": f"{float(d.get('format', {}).get('duration', 0)):.3f} s"}
    bad = []
    if (v.get("width"), v.get("height")) != RES or v.get("r_frame_rate") != f"{FPS}/1":
        bad.append(f"{Path(mp4).name}: {facts['video']} is not {RES[0]}x{RES[1]} at {FPS} fps")
    if str(v.get("nb_read_frames")) != str(want_frames):
        bad.append(f"{Path(mp4).name}: {v.get('nb_read_frames')} frames, the cut list says {want_frames}")
    if audio and not a:
        bad.append(f"{Path(mp4).name}: no audio stream though a song was given")
    return facts, bad


def deliver(sc, table, out_dir, song=None, *, beats, chars, props, stage, movers, song_start=0.0, force=False,
            plan_warnings=(), sources=None, theater=False, project=None, sid=None):
    """Audit (with the set's reference rules), stamped stills, contact sheet, floor plan, lens A/B on non-neutral shots,
    the match frame when the set has a reference still, animatic clean + burn-in
    (refused while the audit has problems unless force), shotlist.md, shots.json, BUILD_NOTES.md, the .blend, then the
    director's review site in <out>/review/ when there is an animatic to review (project/sid enable its ledger notes).
    -> exit code: 0 delivered, 1 audit refused or the MP4 check failed."""
    t0 = time.time()
    out = Path(out_dir)
    P.activate(sc)
    rep = P.audit(sc, table, chars, line=tuple(stage["line"]) if stage["line"] else None, travel=stage["travel"],
                  stepped=movers)
    ref_problems, ref_warnings, ref_size = reference_audit(stage)
    rep["problems"] += ref_problems
    first_frame_eyes(sc, table, chars, rep)
    live_audit(sc, table, chars, rep)
    for w in outside_set(sc, table) + ref_warnings:
        rep["warnings"].append(w)
        note("cheats", w)
    (out / "audit.json").write_text(json.dumps({"problems": rep["problems"], "warnings": rep["warnings"],
                                                "rows": rep["rows"]}, indent=1, default=str), encoding="utf-8")
    stills = P.render_stills(sc, table, str(out / "stills"))
    sheet = contact_sheet_moves(sc, table, out, chars)
    world, ground = sc.world, tuple(sc.world.color)
    world.color = PLAN_GROUND        # the toolkit's ink labels vanish on the 0.09 previs world outside the set
    try:
        plan_png = P.floor_plan(sc, table, chars, str(_versioned(out, "floor_plan", ".png")),
                                line=tuple(stage["line"]) if stage["line"] else None,
                                paths=movers_between_shots(sc, table, chars),
                                hide=[props[b["name"]] for b in stage["boxes"] if b.get("far")])   # the plan frames the action, not a horizon
    finally:
        world.color = ground
    ab = {}
    for t in table:
        if t.get("intent") and not theater:
            lenses = tuple(sorted(set(AB_LENSES) | {int(round(t["lens"]))}))
            ab[t["id"]] = (_ab_live if t.get("live") else P.ab_lens)(sc, t, lenses, str(out / "ab"))
    match = match_frame(sc, table, stage, chars, props, out, ref_size) if ref_size else None
    stills_env = env_stills(sc, table, chars, out)
    mp4s, mp4_facts, mp4_bad = {}, {}, []
    refused = bool(rep["problems"]) and not force
    if not refused:
        edit = sc.name.replace("_blend", "_edit")
        sounds = [(str(song), table[0]["id"], -int(round(song_start * FPS)))] if song else []
        want = sum(int(round(t["dur"] * FPS)) for t in table)
        for label, src, burn in (("animatic_env", stills_env, False), ("animatic", stills, False),
                                 ("animatic_burnin", stills, True)):
            p = _versioned(out, label, ".mp4")      # the env cut first: the saved .blend keeps the main edit
            if label == "animatic_env":             # moving shots are scene strips: hide the figures while they render
                with figures_hidden(chars):
                    P.animatic(sc, table, src, str(p), edit_name=edit, sounds=sounds, burn_in=burn, res_pct=PCT)
            else:
                P.animatic(sc, table, src, str(p), edit_name=edit, sounds=sounds, burn_in=burn, res_pct=PCT)
            mp4s[label] = p
            mp4_facts[label], bad = _probe(p, want, bool(song))
            mp4_bad += bad
    (out / "shotlist.md").write_text(P.shot_list_markdown(beats, table, title=f"Shot list: {sc.name}"), encoding="utf-8")
    (out / "shots.json").write_text(json.dumps(_shots_json(sc, table), indent=1, default=str), encoding="utf-8")
    blend = out / "previs_v001.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend), copy=True)
    files = {"audit": out / "audit.json", "stills": out / "stills", "thumbs": out / "thumbs",
             "stills without characters": out / "stills_env", "thumbs without characters": out / "thumbs_env",
             "contact sheet": Path(sheet),
             "floor plan": Path(plan_png), **{f"A/B {k}": Path(v) for k, v in ab.items()},
             **({"match frame": match["png"], "match frame json": match["json"]} if match else {}),
             **{k: v for k, v in mp4s.items()}, "shot list": out / "shotlist.md", "shots json": out / "shots.json",
             "blend": blend}
    (out / "BUILD_NOTES.md").write_text(
        _build_notes(sc, table, rep, files, mp4_facts, mp4_bad, refused, force, plan_warnings, sources or {},
                     song, song_start, time.time() - t0, reference=stage.get("reference"), match=match),
        encoding="utf-8")
    if mp4s:
        review_site(out, project=project, sid=sid)
    return 1 if refused or mp4_bad else 0


def env_stills(sc, table, chars, out):
    """The characters-off pass: every figure (and anything parented to one) hidden from the render, then the clean
    stills into stills_env/ and the stamped ones into thumbs_env/, the same frames and cameras as the main pass, for
    the review site's with/without-characters swap and animatic_env. -> {shot id: clean still path}."""
    with figures_hidden(chars):
        paths = P.render_stills(sc, table, str(out / "stills_env"))
        P.render_stills(sc, table, str(out / "thumbs_env"), stamp=True, chars=chars)
    return paths


def review_site(out, project=None, sid=None):
    """The director's review site for this version folder (<out>/review/; scripts/film_production/review_site): the
    animatic with notes tied to shot and frame. Built before the folder is registered, so the ledger's hash covers it;
    the notes file lives beside the folder. A failure is printed, never fatal to the delivery."""
    rs = str(REPO / "scripts" / "film_production" / "review_site")
    if rs not in sys.path:
        sys.path.insert(0, rs)
    sys.modules.pop("build_site", None)
    import build_site

    return build_site.deliver_hook(out, kind="previs", project=project, sid=sid)


def _shots_json(sc, table):
    """Machine-readable shot table with camera transforms: the blockout stage's input beside shotlist.md."""
    rows, t_s = [], 0
    for t in table:
        cam = bpy.data.objects[t["camera"]]
        sc.frame_set(t["frame"])
        m = cam.matrix_world
        rows.append({k: t.get(k) for k in ("id", "beats", "beat_text", "size", "size_measured", "lens", "height_plan",
                                            "height_measured", "move", "push", "dur", "intent", "cut", "subjects",
                                            "frame", "edit_in", "edit_out", "live", "block")}
                    | {"start_s": t_s, "end_s": t_s + t["dur"], "camera_end": t.get("camera_end"),
                       "camera": {"name": cam.name, "loc": [round(x, 4) for x in m.translation],
                                  "rot_deg": [round(math.degrees(a), 3) for a in m.to_euler()],
                                  "lens": round(cam.data.lens, 2), "aim": [round(x, 4) for x in cam.get("aim", [])]}})
        t_s += t["dur"]
    return {"scene": sc.name, "fps": FPS, "res": list(RES), "total_s": t_s, "shots": rows}


def _match_notes(ref, match):
    """BUILD_NOTES '## Match frame': what the set was built from and what was dropped, with a Looked-at line the agent
    fills after opening match_frame.png (the Set-from-reference gate)."""
    a, c = ref["anchor"], ref["camera"]
    aim = c["aim_given"] if isinstance(c["aim_given"], str) else "({:.2f}, {:.2f}, {:.2f})".format(*c["aim_given"])
    L = ["## Match frame", "",
         f"- image: {ref['image']}" + (f" ({match['image_size'][0]}x{match['image_size'][1]})" if match else ""),
         f"- anchor: scale: {a['box']} {a['axis']} = {a['metres']:.2f} m" + (f" ({a['note']})" if a["note"] else "")
         + (f"; the box measures {match['anchor']['measured']:.2f} m" if match and match["anchor"]["measured"] is not None
            else ""),
         f"- camera: loc ({c['loc'][0]:.2f}, {c['loc'][1]:.2f}, {c['loc'][2]:.2f}), aim {aim}, {c['lens']:g} mm on a "
         f"{P.SENSOR_W:g} mm horizontal sensor"
         + (f"; rendered {match['render_size'][0]}x{match['render_size'][1]} at frame {match['frame']}" if match else ""),
         ("- sheet: match_frame.png (reference | grey render of the set | 50/50 blend"
          + (" | grey render + the still's lines" if match.get("lines") else "") + "), match_frame.json" if match else
          "- match frame NOT rendered: the reference image is missing or unreadable (see the audit problems)"),
         "- Kept:"] + [f"  - {k}" for k in ref["kept"] or ["(none recorded)"]]
    L += ["- Simplified:"] + [f"  - {s}" for s in ref["simplified"] or ["(none recorded)"]]
    L += ["- Looked at: (to fill after opening match_frame.png: which walls, openings, floor lines and furniture of the "
          "still meet the grey set in the blend panel, and which do not)"]
    return L


def _build_notes(sc, table, rep, files, mp4_facts, mp4_bad, refused, force, plan_warnings, sources, song,
                 song_start, secs, reference=None, match=None):
    total = sum(t["dur"] for t in table)
    n_beats = max(b for t in table for b in t["beats"])
    L = [f"# Build notes: {sc.name}", "",
         f"Blender {bpy.app.version_string}, bx_previs {P.__version__}, house format {RES[0]}x{RES[1]} {FPS} fps. "
         f"Delivery stage took {secs:.1f} s.", ""]
    L += [f"- {k}: {v}" for k, v in sources.items()]
    L += [f"- song: {song} from {song_start:.2f} s" if song else "- song: none (silent animatic)", ""]
    L += ["## Measured", "",
          f"Runtime {total} s for {n_beats} beats = {total / n_beats:.2f} s per beat (budget 1.6-1.9 s; music videos run "
          "to the song).", ""]
    L += [f"- plan WARN {w}" for w in plan_warnings]
    L += ["| shot | lens | camera | pitch | size planned/measured | subjects (eye in frame, eye visible, blockers) |",
          "|---|---|---|---|---|---|"]
    by = {t["id"]: t for t in table}
    for r in rep["rows"]:
        subj = "; ".join(f"{n}: {'in' if s['eye_in'] else 'OUT'}, {'seen' if s['eye_visible'] else 'HIDDEN'}"
                         f"{', blocked by ' + '/'.join(s['blockers']) if s['blockers'] else ''}"
                         for n, s in r.get("subjects", {}).items())
        L.append(f"| {r['id']} | {r['lens']:.0f} mm | {r['height']} {r['cam_z']:.2f} m | {r['pitch']:+.1f} deg | "
                 f"{by[r['id']].get('size')}/{r.get('size_measured', '-')} | {subj} |")
    L += ["", f"Audit problems: {rep['problems'] or 'none'}", f"Audit warnings: {rep['warnings'] or 'none'}", ""]
    if refused:
        L += ["**Animatic refused**: the audit has problems. Fix them and run into the next version folder, or pass "
              "--force to render it anyway.", ""]
    elif force and rep["problems"]:
        L += ["**Animatic forced past audit problems (--force).** The director must be told which.", ""]
    for k, f in mp4_facts.items():
        L.append(f"- {k}: video {f.get('video')}; audio {f.get('audio')}; container {f.get('container')}")
    L += [f"- MP4 CHECK FAILED: {b}" for b in mp4_bad]
    moving = [t for t in table if t.get("live")]
    if moving:
        L += ["", "## Camera moves", "",
              "Moving shots are live blocks: the camera keyed linearly from its first frame to its last over the shot's "
              "duration (figures held; a figure path only where the set gives one). Stills are first frames; the "
              "contact sheet shows first / mid / last.", ""]
        for t in moving:
            ce = t.get("camera_end") or {}
            sc.frame_set(t["frame"])
            c0 = bpy.data.objects[t["camera"]].matrix_world.translation
            L.append(f"- {t['id']} {t['move']}: camera ({c0.x:.2f}, {c0.y:.2f}, {c0.z:.2f}) -> "
                     + (f"({ce['loc'][0]:.2f}, {ce['loc'][1]:.2f}, {ce['loc'][2]:.2f}), aim end "
                        f"({ce['aim'][0]:.2f}, {ce['aim'][1]:.2f}, {ce['aim'][2]:.2f}) [{ce['how']}]" if ce else "held")
                     + f" over {t['dur']} s")
    if reference:
        L += [""] + _match_notes(reference, match)
    L += ["", "## Cheated or placed by hand", ""] + [f"- {c}" for c in NOTES["cheats"] or ["nothing"]]
    L += ["", "## Chosen by rule (no plan cell said it)", ""] + [f"- {c}" for c in NOTES["decisions"] or ["nothing"]]
    L += ["", "## Files", ""] + [f"- {k}: {Path(v).name}{'/' if Path(v).is_dir() else ''}" for k, v in files.items()]
    L += ["", "## To look at before handing over", "",
          "Open each picture and record what it shows under a '## Looked at' heading appended to this file:"]
    if match:
        L += ["- match frame (first): the room in the blend panel lines up with the still (walls, openings, floor "
              "lines, furniture); fill the Looked-at line under '## Match frame'"]
    L += ["- contact sheet: every beat visible, one focal point per shot, hero readable, nothing between camera and hero, "
          "pose readable from this camera, stamps legible",
          "- floor plan: every camera on one side of the action line, journeys in the direction rule",
          "- A/B sheets: whether the planned lens isolates or keeps context as the intent says",
          "- the burn-in animatic: shot order and holds against the cut list, every planned camera move present",
          "- the characters-off pass (thumbs_env/, animatic_env): the same frames with the set alone, every shot", "",
          "## Human calls (the numbers cannot judge these)", "",
          "Whether the idea reads, whether the rhythm sits on the song, whether a hold is milked too long, mood and "
          "performance. The director decides on the contact sheet and the animatic.", ""]
    return "\n".join(L)
