"""blockout_lib: the house layer over the vendored Scenario blockout toolkit (bx_blockout, bx_kits) for the Seedance
guide clip: a fully animated, lit, coloured blockout at output size in which every event the audience must see is a
keyed, visible event.

Runs inside Blender 5.2 (headless: --background --factory-startup). The vendored modules are read-only; everything
house-specific lives here. Skill: pipelines/film/03-previs/blockout.md; thresholds and JSON shapes:
pipelines/film/03-previs/references/blockout-rules.md.

  import sys; sys.path.insert(0, r"<repo>/scripts/blender")
  for m in ("blockout_lib", "handoff_sheet", "bx_blockout", "bx_kits"): sys.modules.pop(m, None)
  import blockout_lib as L                       # L.B = bx_blockout, L.K = bx_kits
  shots = L.parse_shot_table("plan.md")         # id | beats | size | lens | height | move | dur | intent | cut
  coll = L.start_scene("subway", "1280x720", seconds=sum(s["dur_s"] for s in shots))
  L.build_set(L.load_json("set.json"), coll)   # ENV_ boxes, emissive fixtures, LGT_ lights
  fig = L.figure_for("A", cast["A"], seated_on="ENV_bench", location=(x, y), coll=coll["fig"])
  L.light_event(["ENV_strip", "LGT_key"], [(37, 0.0), (49, 1.0)], label="blackout")
  L.shot_camera(shots[0], position, target, coll=coll["cam"]); L.bind_shots(shots)
  L.performance(61, 70, "A turns her head to camera", who=fig)   # text for the sheet: nothing is keyed
  L.deliver(out_dir, shots, qc)                 # audits -> render lit -> guide/env/labeled MP4, stills, sheet, review site

Frames: shot i covers [start, end]; frame f shows time (f - 1) / fps. Every QC function returns a list of problem
strings ([] passes) and leaves its measurements in MEASURE[<name>] for audit_v###.json.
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
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

sys.dont_write_bytecode = True  # never leave __pycache__ inside the read-only vendored tree
HERE = Path(__file__).resolve().parent
_VENDOR = HERE / "vendor" / "scenario-skills" / "skills" / "dcc" / "blender"
BLOCKOUT_SCRIPTS = _VENDOR / "scenario-blender-blockout" / "scripts"
EXPERT_SCRIPTS = _VENDOR / "scenario-blender-expert" / "scripts"
for _p in (str(HERE), str(EXPERT_SCRIPTS), str(BLOCKOUT_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
for _m in ("bx_blockout", "bx_kits"):
    sys.modules.pop(_m, None)  # Blender keeps one Python: drop a copy an earlier run left
import bx_blockout as B  # noqa: E402
import bx_kits as K  # noqa: E402

# -- house constants (references/house-rules.md) ------------------------------------------------------------------
FPS = 24
SIZES = {"1280x720": (1280, 720), "960x540": (960, 540)}  # Seedance output size, or the faster turnaround
SENSOR_H = B.SENSOR_W * 9.0 / 16.0  # 20.25 mm: the 36 mm sensor fitted to 16:9
# Plan vocabulary (cinematic-director references/shot-language.md): visible frame height as a multiple of the
# tallest subject's height.
SIZE_MULT = {"ews": 4.0, "wide": 2.0, "full": 1.15, "mws": 0.8, "medium": 0.6, "mcu": 0.4, "cu": 0.25, "ecu": 0.12}
SIZE_ALIASES = {"ws": "wide", "fs": "full", "ms": "medium", "mid": "medium", "close-up": "cu", "close": "cu"}
FULL_FIGURE = {"ews", "wide", "full"}
CLOSE = {"mcu", "cu", "ecu"}  # the head is the framing subject (a seated body's centre sits below a close frame)
HEIGHT_CLASSES = ("eye", "low", "high", "between")
MOTIVATIONS = ("character movement", "attention shift", "reveal", "emotional change")
EYE_BAND_M = 0.15  # "eye" = within this of the subjects' mean eye line
HEADROOM_TOP, HEADROOM_SIDE = 0.96, 0.02  # head top never in the top 4 %; head centre never past 2 % of a side
SIZE_MIN = 0.25  # principal subject >= 25 % of frame height
CONTACT_MIN = 0.02  # metres between a hero and anyone else, every frame
MATCH_MAX = 0.02  # screen-position change of a hero across a match cut
CONT_MAX_DEG, CONT_MAX_SPEED = 10.0, 0.20  # camera continuity across a match cut
STATIC_M, STATIC_DEG = 0.001, 0.05  # below both, a camera holds
EVENT_MIN_M, EVENT_MIN_DEG = 0.01, 2.0  # an event that moves less than this is not visible
PAD = 12  # keys run this many frames past every cut
STROBE_SHIFT = 0.04  # strobe glitch: the sideways jolt, as a fraction of the frame width (lens shift_x)
SMOOTH_DEG, SMOOTH_M = 1.0, 0.1  # a camera's turn (deg/frame) or travel (m/frame) never changes by more per frame
LOCK_STEP = 2  # moving shots: the principal's whole head is checked in frame every this many frames
EEVEE_SAMPLES = 32
MATTE_ROUGHNESS, MATTE_SPECULAR = 0.9, 0.2  # clay, not plastic: a glossy top face mirrors the ceiling and loses its hue
EVENTS_TEXT = "BLK_events"
CHOICES_TEXT = "BLK_choices"  # calls the build made where the plan or brief left room (the sheet's Choices)
PERFORMANCE_TEXT = "BLK_performance"  # how bodies move, in words, never keyed (the sheet's Performance section)
CONCEIT_TEXT = "BLK_conceit"  # the plan's [<key>: ...] tags per shot (director 2026-11-08); qc_conceit and the sheet read it
CONCEIT_TAG = re.compile(r"\[\s*([A-Za-z][\w-]*)\s*:\s*([^\]]*)\]")
ROLE_PREFIXES = ("ENV", "FIG", "PRP", "CAM", "CRV", "RIG", "NULL", "LGT", "HERO", "CRT", "REF", "WHL", "TXT")
FONT_DIR, FONT = Path(r"C:\Windows\Fonts"), "arial.ttf"  # ffmpeg runs with cwd=FONT_DIR: no drive colon to escape
MP4_ARGS = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "12", "-preset", "medium", "-movflags", "+faststart"]

MEASURE = {}  # check name -> measurements of the last run, written into audit_v###.json


# -- time ----------------------------------------------------------------------------------------------------------
def frame_at(t, fps=FPS):
    """The frame that shows time t (seconds): 0.0 s is frame 1."""
    return int(round(t * fps)) + 1


def time_at(frame, fps=FPS):
    return (frame - 1) / fps


def tc(t):
    """mm:ss.mmm"""
    m, s = divmod(max(0.0, t), 60.0)
    return f"{int(m):02d}:{s:06.3f}"


# -- inputs --------------------------------------------------------------------------------------------------------
def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))  # a BOM from Windows editors is fine


def _cells(line):
    line = line.strip()
    if not line.startswith("|"):
        return None
    return [c.strip() for c in line.strip("|").split("|")]


def norm_size(text):
    s = text.strip().lower()
    s = SIZE_ALIASES.get(s, s)
    if s not in SIZE_MULT:
        raise ValueError(f"size {text!r}: use one of {sorted(SIZE_MULT)}")
    return s


def norm_size_or_none(text):
    try:
        return norm_size(text)
    except ValueError:
        return None


def is_hold(move):
    return move.strip().lower() in ("hold", "static", "locked", "lock-off", "locked off")


def _row(r, frame, fps):
    """One shot row from text cells (plan grammar) -> the dict every stage below reads."""
    sid = r["id"]
    dur_m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*s?\s*", str(r["dur"]))
    span = float(dur_m.group(1)) * fps if dur_m else 0  # in frames: 2.5 s at 24 fps is 60, a cut never falls inside a frame
    if span <= 0 or abs(span - round(span)) > 1e-6:
        raise ValueError(f"{sid}: dur {r['dur']!r} must be seconds that end on a frame at {fps} fps (4 or 2.5)")
    span, dur = int(round(span)), float(dur_m.group(1))
    dur = int(dur) if dur == int(dur) else dur
    lens_m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(mm)?\s*", str(r["lens"]), re.I)
    if not lens_m:
        raise ValueError(f"{sid}: lens {r['lens']!r} must be a focal length in mm")
    h_m = re.fullmatch(r"\s*([a-z]+)?\s*(?:(\d+(?:\.\d+)?)\s*m)?\s*", str(r["height"]).lower())
    cls = (h_m.group(1) or (None if h_m.group(2) else "eye")) if h_m else "?"
    if not h_m or (cls is not None and cls not in HEIGHT_CLASSES):
        raise ValueError(f"{sid}: height {r['height']!r}: a class {HEIGHT_CLASSES} with optional metres ('low 0.6m')")
    move = str(r["move"]).strip()
    return {
        "id": sid, "beats": r.get("beats", ""), "size": norm_size(str(r["size"])), "lens_mm": float(lens_m.group(1)),
        "height_class": cls, "height_m": float(h_m.group(2)) if h_m.group(2) else None,
        "move": move, "hold": is_hold(move), "dur_s": dur, "intent": str(r.get("intent") or "").strip(),
        "cut": str(r.get("cut") or "").strip(), "start": frame, "end": frame + span - 1,
        "start_s": time_at(frame, fps), "end_s": time_at(frame + span, fps), "subjects": [], "camera": None,
    }


def _finish_rows(rows, src):
    if not rows:
        raise ValueError(f"{src}: no shot rows")
    ids = [r["id"] for r in rows]
    if len(set(ids)) != len(ids):
        raise ValueError(f"{src}: duplicate shot ids {ids}")
    for prev, cur in zip(rows, rows[1:]):
        cur["cut_in"] = "match" if "match" in prev["cut"].lower() else "hard"
    rows[0]["cut_in"] = "start"
    return rows


def parse_shot_table(path, fps=FPS):
    """Rows of the plan's shot table (`| id | beats | size | lens | height | move | dur | intent | cut |`), with frames.
    Each row's `cut` cell is the cut OUT of that shot (cinematic-director plan-format.md); `cut_in` on the next row
    carries it. Raises on a cell the blockout cannot build from."""
    lines = Path(path).read_text(encoding="utf-8-sig").splitlines()
    head, at = None, 0
    for i, line in enumerate(lines):
        cells = _cells(line)
        if cells and {"id", "dur", "size", "lens"} <= {c.lower() for c in cells}:
            head, at = [c.lower() for c in cells], i + 1
            break
    if head is None:
        raise ValueError(f"{path}: no shot table with id, size, lens and dur columns (a previs folder: pass its shots.json)")
    if at < len(lines) and set(lines[at].replace("|", "").strip()) <= set("-: "):
        at += 1
    missing = [c for c in ("id", "size", "lens", "height", "move", "dur") if c not in head]
    if missing:
        raise ValueError(f"{path}: shot table lacks {missing}")
    rows, frame = [], 1
    while at < len(lines) and _cells(lines[at]):
        cells = _cells(lines[at])
        at += 1
        row = _row(dict(zip(head, cells + [""] * (len(head) - len(cells)))), frame, fps)
        rows.append(row)
        frame = row["end"] + 1
    return _finish_rows(rows, path)


def parse_shots_json(path, fps=FPS):
    """The approved pre-vis's shots.json (blender-previs): plan cells plus subjects (cast names) and each camera's placed
    location, aim and lens. The measured height (what the pre-vis camera really is) wins over the planned one."""
    data = load_json(path)
    if data.get("fps", fps) != fps:
        raise ValueError(f"{path}: fps {data.get('fps')} (house fps is {fps})")
    rows, frame = [], 1
    for s in data["shots"]:
        beats = s.get("beats", "")
        height = s.get("height_measured") or s.get("height_plan") or "eye"
        # The pre-vis measures "eye:<name> 1.6m" when the camera sits at one subject's eye line, which it reads off the
        # mannequin's root and standing eye height, ignoring its pose. The blockout poses figures (a body lying on the
        # floor), so that class does not carry over: keep the measured metres, with no class to hold the camera to.
        named = re.fullmatch(r"\s*eye:\S+\s+(\d+(?:\.\d+)?)\s*m\s*", str(height))
        if named:
            height = f"{named.group(1)}m"
        # The plan's size is what the audits judge (director 2026-11-03): a pre-vis camera that happens to measure
        # "full" on a planned medium is not held to whole-figure framing. The measured size rides along for the sheet.
        size = s["size"]
        cells = {"id": s["id"], "beats": ",".join(str(b) for b in beats) if isinstance(beats, list) else str(beats),
                 "size": size, "lens": s["lens"],
                 "height": height, "move": s.get("move") or "HOLD",
                 "dur": s["dur"], "intent": s.get("intent", ""), "cut": s.get("cut", "")}
        row = _row(cells, frame, fps)
        if s.get("edit_in") not in (None, row["start"]) or s.get("edit_out") not in (None, row["end"]):
            raise ValueError(f"{path}: {s['id']} edit {s.get('edit_in')}-{s.get('edit_out')} disagrees with dur ({row['start']}-{row['end']})")
        row["subjects"] = list(s.get("subjects") or [])
        row["camera"] = s.get("camera")
        row["size_measured"] = s.get("size_measured")
        rows.append(row)
        frame = row["end"] + 1
    return _finish_rows(rows, path)


def parse_shots(path, fps=FPS):
    """A previs version folder (its shots.json), a shots.json, or a plan .md with the plan's shot table."""
    p = Path(path)
    if p.is_dir():
        p = p / "shots.json"
    return parse_shots_json(p, fps) if p.suffix.lower() == ".json" else parse_shot_table(p, fps)


def previs_camera(shot):
    """(location, aim) of the camera the pre-vis placed for this shot, or None (quick track)."""
    cam = shot.get("camera") or {}
    if cam.get("loc") and cam.get("aim"):
        return tuple(cam["loc"]), tuple(cam["aim"])
    return None


def fig_names(names):
    """Cast names -> FIG_ roots (the previs subjects are cast names)."""
    return [n if n.startswith("FIG_") else f"FIG_{n}" for n in names]


def shot_table_problems(shots):
    """Plan cells the blockout depends on: a moving shot names its motivation and its intent."""
    out = []
    for s in shots:
        if not s["hold"]:
            m = re.search(r"\(([^)]*)\)", s["move"])
            if not m or not m.group(1).strip():
                out.append(f"table {s['id']}: move {s['move']!r} names no motivation in parentheses")
            if not s["intent"] or s["intent"].lower() == "neutral":
                out.append(f"table {s['id']}: a moving shot needs a stated intent")
    return out


def cast_from_json(src):
    """{"name": {"height_m": x, "colour": [r, g, b], "features": "...", ...}} -> validated dict (linear RGB 0..1).
    Optional keys: becomes, colour_name, head_colour, features. Keys starting with '_' are comments."""
    data = load_json(src) if isinstance(src, (str, Path)) else dict(src)
    out = {}
    for name, spec in data.items():
        if name.startswith("_"):
            continue
        h = float(spec["height_m"])
        rgb = tuple(float(c) for c in spec["colour"])
        if not 0.3 <= h <= 4.0 or len(rgb) != 3 or not all(0.0 <= c <= 1.0 for c in rgb):
            raise ValueError(f"cast {name}: height_m 0.3..4 and colour [r, g, b] in 0..1 (linear) required")
        out[name] = {**spec, "height_m": h, "colour": rgb}
    return out


# -- colour --------------------------------------------------------------------------------------------------------
def _srgb(c):
    c = max(0.0, min(1.0, c))
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def display_hex(rgb):
    """What the Standard view transform shows for a linear colour."""
    return "#" + "".join(f"{round(_srgb(c) * 255):02x}" for c in rgb)


_NAMED = {
    "red": (0.80, 0.05, 0.05), "maroon": (0.21, 0.012, 0.025), "orange": (0.90, 0.30, 0.02), "yellow": (0.90, 0.72, 0.04),
    "green": (0.05, 0.60, 0.12), "cyan": (0.04, 0.75, 0.80), "blue": (0.05, 0.18, 0.85), "navy": (0.01, 0.02, 0.20),
    "purple": (0.50, 0.07, 0.78), "pink": (0.90, 0.30, 0.45), "brown": (0.25, 0.12, 0.05), "beige": (0.65, 0.55, 0.38),
    "cream": (0.85, 0.75, 0.52), "white": (0.90, 0.90, 0.90), "light grey": (0.50, 0.50, 0.50),
    "grey": (0.25, 0.25, 0.25), "dark grey": (0.06, 0.06, 0.06), "black": (0.008, 0.008, 0.008),
}


def colour_name(rgb):
    """Nearest named colour, judged in display (sRGB) space."""
    d = [_srgb(c) for c in rgb]
    return min(_NAMED, key=lambda n: sum((a - _srgb(b)) ** 2 for a, b in zip(d, _NAMED[n])))


def _principled(mat):
    return next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")


def set_emission(obj, rgb, strength):
    """Emissive fixture: Emission Color + Strength on the object's own material (5.x default strength is 0)."""
    p = _principled(obj.data.materials[0])
    p.inputs["Emission Color"].default_value = (*rgb, 1.0)
    p.inputs["Emission Strength"].default_value = float(strength)
    obj["emission_base"] = float(strength)
    return obj


# -- scene ---------------------------------------------------------------------------------------------------------
def _o(x):
    return bpy.data.objects[x] if isinstance(x, str) else x


def house_format(sc, w=1280, h=720, fps=FPS, seconds=None):
    """B.lock_format for our sizes only: 1280x720 (Seedance output size, never larger) or 960x540 (faster turnaround)."""
    if (w, h) not in SIZES.values():
        raise ValueError(f"{w}x{h}: render at 1280x720 or 960x540 only")
    if seconds is None:
        raise ValueError("house_format needs the clip length in seconds")
    return B.lock_format(fps=fps, seconds=seconds, resolution=(w, h), scene=sc)


def start_scene(name, size="1280x720", fps=FPS, seconds=None, world_rgb=(0.004, 0.004, 0.005)):
    """Factory scene -> house blockout: defaults parked, format locked, dark world, Standard view transform (colours read
    as authored), BLK collection tree, an empty events registry. Returns {role: collection}."""
    sc = bpy.context.scene
    B.park(["Cube", "Light", "Camera"], scene=sc)
    house_format(sc, *SIZES[size], fps, seconds)
    sc["blk_name"] = name
    world = sc.world or bpy.data.worlds.new("World")
    sc.world = world
    world.color = world_rgb
    bg = next((n for n in world.node_tree.nodes if n.type == "BACKGROUND"), None) if world.node_tree else None
    if bg is not None:
        bg.inputs["Color"].default_value = (*world_rgb, 1.0)
        bg.inputs["Strength"].default_value = 1.0
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    B.collection("BLK", scene=sc)
    coll = {k: B.collection(f"BLK_{k}", "BLK", scene=sc) for k in ("env", "lgt", "fig", "prp", "cam")}
    for name in (EVENTS_TEXT, CHOICES_TEXT, PERFORMANCE_TEXT):
        txt = bpy.data.texts.get(name) or bpy.data.texts.new(name)
        txt.clear()
        txt.write("[]")
    return coll


def _top_z(obj):
    bpy.context.view_layer.update()
    return max((obj.matrix_world @ Vector(c)).z for c in obj.bound_box)


GREYS = {"grey_dark": (0.3, 0.3, 0.3), "grey": (0.5, 0.5, 0.5), "grey_light": (0.72, 0.72, 0.72)}  # the previs set greys
_KINDS = {"box": "box", "cyl": "cylinder", "cylinder": "cylinder", "cone": "cone", "sphere": "sphere"}


def _role_name(name):
    return name if name.split("_", 1)[0] in ROLE_PREFIXES else f"ENV_{name}"


def _centre(b, size):
    """`loc` is the bottom centre (previs set.json); `location` the centre (B.box)."""
    if "loc" in b:
        loc = list(b["loc"]) + [0.0] * (3 - len(b["loc"]))
        return (loc[0], loc[1], loc[2] + size[2] / 2.0)
    return tuple(b["location"])


def build_set(spec, coll):
    """set.json -> ENV_/PRP_ masses, emissive fixtures and LGT_ lights. Reads the previs set file's boxes as they are
    (name, dims, loc = bottom centre, kind box/cyl/cone/sphere, rot = degrees about Z, colour = a grey name or
    [r, g, b]; names without a role prefix become ENV_<name>), plus the blockout's keys: size/location (centre),
    rotation_deg, seat (records seat_top off the geometry), becomes, and the top-level emissive and lights lists.
    A box left in a previs grey is marked and refused by the set-palette audit. Staging keys (marks, line, travel,
    blocking, shots) are not set geometry and are read elsewhere; pre-vis's `reference` block (the location still
    the set was built from) is never read here. Returns {name: object}."""
    made = {}
    for b in spec.get("boxes", []):
        name = _role_name(b["name"])
        size = list(b.get("dims") or b["size"])
        centre = _centre(b, size)
        col = b.get("colour", "grey_light")
        rgb = GREYS[col] if isinstance(col, str) else tuple(col)
        role = coll["prp"] if name.startswith("PRP_") else coll["env"]
        kind = _KINDS.get(b.get("kind", "box"))
        if kind is None:
            raise ValueError(f"{name}: kind {b.get('kind')!r}: box, cyl, cone or sphere")
        if kind == "box":
            o = B.box(name, size, centre, rgb=rgb, coll=role)
        else:
            part = K.Parts()
            part.add(kind, size, (0.0, 0.0, 0.0), rgb, segments=24)
            o = part.to_object(name, centre, 0.0, role)
        if b.get("rotation_deg"):
            o.rotation_euler = [math.radians(a) for a in b["rotation_deg"]]
        elif b.get("rot"):
            o.rotation_euler = (0.0, 0.0, math.radians(float(b["rot"])))
        if isinstance(col, str):
            o["previs_grey"] = col
        if b.get("becomes"):
            o["becomes"] = b["becomes"]
        if b.get("seat"):
            o["seat_top"] = _top_z(o)
        made[o.name] = o
    for e in spec.get("emissive", []):
        name = _role_name(e["name"])
        size = list(e.get("dims") or e["size"])
        o = B.box(name, size, _centre(e, size), rgb=tuple(e["colour"]), coll=coll["env"],
                  material_name=f"MAT_EMIT_{name}")  # own material: its strength is keyed alone
        set_emission(o, tuple(e["colour"]), e["strength"])
        if e.get("becomes"):
            o["becomes"] = e["becomes"]
        made[o.name] = o
    for li in spec.get("lights", []):
        name = li["name"] if li["name"].startswith("LGT_") else f"LGT_{li['name']}"
        data = bpy.data.lights.get(name) or bpy.data.lights.new(name, li.get("type", "AREA"))
        data.energy = float(li["energy"])
        data.color = tuple(li.get("colour", (1.0, 1.0, 1.0)))
        if data.type == "AREA":
            data.shape = li.get("shape", "RECTANGLE")
            size = li.get("size", [1.0, 1.0])
            data.size = size[0]
            if data.shape in ("RECTANGLE", "ELLIPSE"):
                data.size_y = size[1]
        o = bpy.data.objects.get(name) or bpy.data.objects.new(name, data)
        o[B.TAG] = True
        if o.name not in coll["lgt"].objects:
            coll["lgt"].objects.link(o)
        o.location = li.get("loc") or li["location"]
        o.rotation_euler = [math.radians(a) for a in li.get("rotation_deg", (0, 0, 0))]
        o["energy_base"] = float(li["energy"])
        if li.get("becomes"):
            o["becomes"] = li["becomes"]
        made[name] = o
    return made


def apply_conform(spec, coll):
    """set.json's optional `conform` block: the set masses changed to match the approved per-shot plates (film-production
    "The location phase"), applied after build_set so the approved pre-vis stays untouched. Same shape as the plate
    workflow's set additions: `hide` = name prefixes of built objects the conform replaces (removed from the scene),
    `boxes` = {name, min, max, becomes} in world metres, plus `colour` [r, g, b] or `like` (a regex of a built object
    whose material the box shares). Returns the names of the boxes made."""
    conf = spec.get("conform")
    if not conf:
        return []
    prefixes = tuple(conf.get("hide", []))
    gone = [o for o in list(bpy.data.objects) if o.get(B.TAG) and prefixes and o.name.startswith(prefixes)]
    if prefixes and not gone:
        raise ValueError(f"conform hide {list(prefixes)} matches no built object")
    for o in gone:
        bpy.data.objects.remove(o, do_unlink=True)
    made = []
    for b in conf.get("boxes", []):
        for k in ("name", "min", "max", "becomes"):
            if not b.get(k):
                raise ValueError(f"conform box {b.get('name', '?')}: missing {k}")
        mn = Vector([min(p, q) for p, q in zip(b["min"], b["max"])])   # corners in either order, as the plate node
        mx = Vector([max(p, q) for p, q in zip(b["min"], b["max"])])
        size = mx - mn
        if min(size) <= 0:
            raise ValueError(f"conform box {b['name']}: zero size on an axis")
        name = _role_name(b["name"])
        if b.get("colour"):
            o = B.box(name, list(size), tuple((mn + mx) / 2), rgb=tuple(b["colour"]), coll=coll["env"])
        elif b.get("like"):
            rx = re.compile(b["like"])
            src = next((x for x in bpy.data.objects if x.get(B.TAG) and x.type == "MESH" and rx.search(x.name)
                        and x.data.materials), None)
            if src is None:
                raise ValueError(f"conform box {b['name']}: like {b['like']!r} matches no built mesh with a material")
            o = B.box(name, list(size), tuple((mn + mx) / 2), coll=coll["env"])
            o.data.materials.clear()
            o.data.materials.append(src.data.materials[0])
        else:
            raise ValueError(f"conform box {b['name']}: give colour [r, g, b] or like <object regex>")
        o["becomes"] = b["becomes"]
        o["conform"] = True
        made.append(o.name)
    choice(f"Set conformed to the plates: {len(made)} boxes added, {len(gone)} built objects replaced "
           f"({', '.join(prefixes) or 'none'}).")
    return made


def mark(spec, name):
    """A character's mark in set.json (previs spelling loc/facing, or location/facing_deg) plus the blockout's seated_on.
    Returns {"location": (x, y), "facing_deg": d, "seated_on": name or None}."""
    marks = spec.get("marks", {})
    m = marks.get(name) or marks.get(name.lower())
    if m is None:
        raise ValueError(f"set.json marks has no {name!r}")
    loc = m.get("loc") or m.get("location")
    return {"location": (loc[0], loc[1]), "facing_deg": float(m.get("facing", m.get("facing_deg", 0.0))),
            "seated_on": _role_name(m["seated_on"]) if m.get("seated_on") else None}


# -- figures -------------------------------------------------------------------------------------------------------
# A block figure (the only figure since 2026-12-07): fractions of the cast height. One body volume about shoulder-wide
# and a head sphere on top, no limbs and no posed parts; the clip places it, the prompt performs it.
BLOCK_W, BLOCK_D, BLOCK_BODY, BLOCK_HEAD, BLOCK_SEATED_BODY = 0.26, 0.15, 0.87, 0.14, 0.42  # seated head top 0.55 h above the seat


def block_figure(name, spec, seated_on=None, location=(0.0, 0.0), facing_deg=0.0, coll=None):
    """A cast member as a plain block in its reference colour: FIG_<name> (an empty at the feet, facing -Y at 0 deg) with
    FIG_<name>_body (a box BLOCK_W x BLOCK_D wide and deep, from the floor to BLOCK_BODY of the height) and
    FIG_<name>_head (a sphere BLOCK_HEAD across, its top at the cast height, origin at its centre = the eye line).
    Seated on a seat box: a shorter body (BLOCK_SEATED_BODY) standing on the seat top, the head above it. spec
    head_colour colours the head; identity features are not modelled on blocks (rule 4)."""
    h, rgb = float(spec["height_m"]), tuple(spec["colour"])
    root_name = f"FIG_{name}"
    existing = bpy.data.objects.get(root_name)
    root = B._own(existing, lambda: bpy.data.objects.new(root_name, None))
    if existing is None:
        root.empty_display_type, root.empty_display_size = "PLAIN_AXES", h * 0.3
        (coll or bpy.context.scene.collection).objects.link(root)
    if seated_on:
        seat = bpy.data.objects[seated_on]
        if "seat_top" not in seat:
            raise ValueError(f"{seated_on} is not a seat (set.json box with \"seat\": true)")
        z0, body = float(seat["seat_top"]), BLOCK_SEATED_BODY * h
    else:
        z0, body = 0.0, BLOCK_BODY * h
    B.box(f"{root_name}_body", (BLOCK_W * h, BLOCK_D * h, body), (0.0, 0.0, z0 + body / 2.0), rgb=rgb, coll=coll, parent=root,
          material_name=f"MAT_{root_name}")
    head_rgb = tuple(spec.get("head_colour") or rgb)
    p = K.Parts()
    p.add("sphere", (BLOCK_HEAD * h,) * 3, (0.0, 0.0, 0.0), head_rgb, segments=16)
    p.to_object(f"{root_name}_head", (0.0, 0.0, z0 + body + BLOCK_HEAD * h / 2.0 - 0.01 * h), 0.0, coll, parent=root,
                material_name=f"MAT_{root_name}_head")
    root.location = (location[0], location[1], 0.0)
    root.rotation_euler = (0.0, 0.0, math.radians(facing_deg))
    root["figure"], root["height"] = "block", h
    if spec.get("head_colour"):
        root["head_colour_rgb"] = list(head_rgb)
    if seated_on:
        root["seated"], root["seated_on"] = True, seated_on
    return root_name


def figure_for(name, spec, style=None, seated_on=None, location=(0.0, 0.0), facing_deg=0.0, coll=None):
    """A cast member in its reference colour, as a block (a body volume and a head, no limbs; see block_figure). There
    is no other figure: the limbed kit styles, identity features and the director-animated exception were retired on
    2026-12-07, and a `style` other than `block` (the argument or the spec's) is refused. Optional spec keys:
    head_colour, becomes, colour_name, features (text for the sheet)."""
    style = style or spec.get("style") or "block"
    if style != "block":
        raise ValueError(f"{name}: figure style {style!r} is retired (2026-12-07); blockout figures are blocks, and "
                         f"limbs, gesture and identity features belong to the prompt")
    root_name = block_figure(name, spec, seated_on=seated_on, location=location, facing_deg=facing_deg, coll=coll)
    root = bpy.data.objects[root_name]
    rgb = tuple(float(c) for c in spec["colour"])
    root["colour_rgb"] = list(rgb)
    root["colour_name"] = spec.get("colour_name") or colour_name(rgb)
    root["becomes"] = spec.get("becomes", "")
    root["features_text"] = spec.get("features", "")
    root["cast_name"] = name
    return root_name


def _head(root):
    head = bpy.data.objects.get(f"{root.name}_head")
    if head is None:
        raise ValueError(f"{root.name}: not a block figure (no {root.name}_head)")
    return head


def standing_eye_z(fig):
    """A figure's eye line when standing upright at ground level: its head sphere's centre height above its root."""
    root = _o(fig)
    return (root.matrix_world.inverted() @ _head(root).matrix_world.translation).z


def eye_z(fig, frame=None):
    """World height of a figure's eye line at `frame`: its head sphere's centre."""
    if frame is not None:
        bpy.context.scene.frame_set(frame)
    return _head(_o(fig)).matrix_world.translation.z


# -- events --------------------------------------------------------------------------------------------------------
def events():
    txt = bpy.data.texts.get(EVENTS_TEXT)
    body = txt.as_string().strip() if txt else ""
    return json.loads(body) if body else []


def choices():
    txt = bpy.data.texts.get(CHOICES_TEXT)
    body = txt.as_string().strip() if txt else ""
    return json.loads(body) if body else []


def choice(text):
    """Record a call the build made where the plan or the brief left room, or where two of their rules collided ("the
    plan's never-swapped sides over a full waltz turn"). The hand-off sheet lists them under Choices, read off the
    scene like everything else on it."""
    data = choices() + [str(text)]
    txt = bpy.data.texts.get(CHOICES_TEXT) or bpy.data.texts.new(CHOICES_TEXT)
    txt.clear()
    txt.write(json.dumps(data, indent=1))
    return text


def performances():
    txt = bpy.data.texts.get(PERFORMANCE_TEXT)
    body = txt.as_string().strip() if txt else ""
    return json.loads(body) if body else []


def performance(frame_a, frame_b, text, who=None):
    """Register a line of performance (rule 2): HOW a body moves between frame_a and frame_b (steps, a turn, a lift, a
    tumble, a bow), written for the prompt. It is never keyed and never audited for motion: the clip only places the
    figures, the prompt carries these words and the video model animates them. `who`: cast or FIG_ name(s). The sheet
    lists them in time order under "Performance (text only, not in the clip)"."""
    names = [who] if isinstance(who, str) else list(who or [])
    data = performances() + [{"frame": int(frame_a), "end": int(frame_b), "who": names, "text": str(text)}]
    txt = bpy.data.texts.get(PERFORMANCE_TEXT) or bpy.data.texts.new(PERFORMANCE_TEXT)
    txt.clear()
    txt.write(json.dumps(sorted(data, key=lambda e: (e["frame"], e["end"])), indent=1))
    return data[-1]


def record_conceit(shots):
    """Store the plan's conceit tags (`[<key>: <the move>]` in a shot's intent cell; beats_check.py puts them there) in
    the scene, so qc_conceit can hold the Performance lines to them and the hand-off sheet can print them off the
    build. Returns {"key": str, "shots": {id: tag text}} or {} when the plan carries none."""
    tags, keys = {}, set()
    for s in shots:
        for key, text in CONCEIT_TAG.findall(s.get("intent") or ""):
            if key.lower() == "added":
                continue
            tags[s["id"]] = text.strip()
            keys.add(key.lower())
    data = {"key": sorted(keys)[0], "shots": tags} if tags else {}
    if len(keys) > 1:
        raise ValueError(f"the plan's intent cells carry more than one conceit key: {sorted(keys)}")
    txt = bpy.data.texts.get(CONCEIT_TEXT) or bpy.data.texts.new(CONCEIT_TEXT)
    txt.clear()
    txt.write(json.dumps(data, indent=1))
    return data


def conceit():
    txt = bpy.data.texts.get(CONCEIT_TEXT)
    body = txt.as_string().strip() if txt else ""
    return json.loads(body) if body else {}


def conceit_performance(shot, key):
    """The Performance lines inside the shot's frames that carry a [<key>: ...] tag."""
    pat = re.compile(r"\[\s*" + re.escape(key) + r"\s*:\s*([^\]]*)\]", re.I)
    return [p for p in performances() if p["frame"] <= shot["end"] and p["end"] >= shot["start"] and pat.search(p["text"])]


def qc_conceit(shots):
    """Every shot whose plan intent carries a [<key>: ...] tag has a Performance line in its frames carrying one too: the
    conceit (every fight is a dance move carried on, say) is written where the prompt will read it, never dropped on the
    way from the beats to the clip (director 2026-11-08)."""
    con = conceit()
    problems = []
    if not con:
        return problems
    key = con["key"]
    for s in shots:
        tag = con["shots"].get(s["id"])
        if tag and not conceit_performance(s, key):
            problems.append(f"conceit {s['id']}: the plan says [{key}: {tag}] but no Performance line in frames "
                            f"{s['start']}-{s['end']} carries a [{key}: ...] tag (L.performance(a, b, '... [{key}: ...]', who=...))")
    return problems


def event(frame, text, end=None, obj=None, kind="motion"):
    """Register an event the audience must see (the sheet's motion states read it; qc_events proves it is keyed and on
    screen). obj: the object name(s) whose keys carry it."""
    data = events()
    objs = [obj] if isinstance(obj, str) else list(obj or [])
    data.append({"frame": int(frame), "end": int(end) if end is not None else None, "text": text, "obj": objs, "kind": kind})
    txt = bpy.data.texts.get(EVENTS_TEXT) or bpy.data.texts.new(EVENTS_TEXT)
    txt.clear()
    txt.write(json.dumps(sorted(data, key=lambda e: e["frame"]), indent=1))
    return data[-1]


def _world_strength():
    w = bpy.context.scene.world
    return w, next(n for n in w.node_tree.nodes if n.type == "BACKGROUND").inputs["Strength"]


def light_target(name):
    """An object, or the scene world for 'WORLD' (its Background strength is the room's ambient fill)."""
    return bpy.context.scene.world if name == "WORLD" else bpy.data.objects.get(name)


def _light_value(o):
    if isinstance(o, bpy.types.World):
        return _world_strength()[1].default_value
    if o.type == "LIGHT":
        return o.data.energy
    return _principled(o.data.materials[0]).inputs["Emission Strength"].default_value


def light_base(o):
    if isinstance(o, bpy.types.World):
        return o.get("strength_base", 1.0)
    return o.get("energy_base") if o.type == "LIGHT" else o.get("emission_base")


def light_event(targets, keys, label="light"):
    """Hard light switches (CONSTANT keys): key light energy or emission strength as a fraction of each target's level as
    built (1 = on, 0 = off). keys = [(frame, level), ...]; the level holds until the next key. 'WORLD' keys the world's
    ambient (the room's bounce stand-in) so a blackout takes it down too. Each change is registered as an event, so the
    sheet lists it with its timecode."""
    objs = [light_target(t) if isinstance(t, str) else t for t in (targets if isinstance(targets, (list, tuple)) else [targets])]
    keys = sorted(keys)
    for o in objs:
        if isinstance(o, bpy.types.World):
            w, sock = _world_strength()
            base = w.get("strength_base", sock.default_value)
            w["strength_base"] = base
            for f, lv in keys:
                sock.default_value = base * lv
                sock.keyframe_insert("default_value", frame=f)
            fcs = B.fcurves(w.node_tree)
        elif o.type == "LIGHT":
            base = o.get("energy_base", o.data.energy)
            for f, lv in keys:
                o.data.energy = base * lv
                o.data.keyframe_insert("energy", frame=f)
            o.data.energy = base * keys[0][1]
            fcs = [fc for fc in B.fcurves(o.data) if fc.data_path == "energy"]
        else:
            sock = _principled(o.data.materials[0]).inputs["Emission Strength"]
            base = o.get("emission_base", sock.default_value)
            for f, lv in keys:
                sock.default_value = base * lv
                sock.keyframe_insert("default_value", frame=f)
            fcs = [fc for fc in B.fcurves(o.data.materials[0].node_tree) if "Emission Strength" in fc.data_path or fc.data_path.endswith("default_value")]
        for fc in fcs:
            for k in fc.keyframe_points:
                k.interpolation = "CONSTANT"
            fc.update()
        o["light_keyed"] = True
    names = ["WORLD" if isinstance(o, bpy.types.World) else o.name for o in objs]
    prev = None
    for f, lv in keys:
        if prev is not None and lv != prev:
            word = "off" if lv == 0 else ("back on" if prev == 0 and lv >= 1 else f"to {lv:.0%}")
            event(f, f"{label}: {', '.join(names)} {word}", obj=names, kind="light")
        prev = lv


def show_only(objs, start, end):
    """Key hide_render/hide_viewport so objects exist only in frames start..end (a shot's POV prop, say)."""
    sc = bpy.context.scene
    for o in [_o(x) for x in objs]:
        for f, hidden in ((sc.frame_start, start > sc.frame_start), (start, False), (end + 1, True)):
            if f > sc.frame_end + PAD:
                continue
            o.hide_render = o.hide_viewport = hidden
            o.keyframe_insert("hide_render", frame=f)
            o.keyframe_insert("hide_viewport", frame=f)
        o.hide_render = o.hide_viewport = start > sc.frame_start


def strobe_glitch(before, after, frames, cameras, shift=STROBE_SHIFT, text=None):
    """The strobe glitch cut (second named cut type beside the white tear): across frames f0..f1 the picture strobes
    between two states of one person every frame and jolts sideways, then locks clean on the second state.
    `before` / `after`: the objects of each state (all parts), placed by the caller in the same spot. On f0, f0+2, ...
    `after` shows and every camera in `cameras` is shifted sideways by `shift` of the frame width, the sign
    alternating; on f0+1, f0+3, ... `before` shows and the frame is centred. From f1+1 `after` holds, centred. The
    frame jolt is the cameras' lens shift (data.shift_x), so no camera moves and a HOLD stays a hold. Keys hide_render
    and hide_viewport per frame across f0-1..f1+1 only: the caller's show_only spans stay in charge outside. Registers
    one event of kind "glitch" (qc_events proves the toggles and the jolt; the contact sheet gets every strobe frame
    plus the lock frame; the hand-off sheet lists it under Artifacts, read off these keys)."""
    sc = bpy.context.scene
    f0, f1 = int(frames[0]), int(frames[1])
    if f1 - f0 + 1 < 2:
        raise ValueError(f"strobe_glitch: {f0}-{f1} is not a strobe (two frames at least)")
    a_objs, b_objs = [_o(x) for x in before], [_o(x) for x in after]
    g = {"frames": [f0, f1], "shift": shift}
    for f in range(f0 - 1, f1 + 2):
        state, s = strobe_state(g, f)
        for objs, hidden in ((b_objs, state != "after"), (a_objs, state == "after")):
            for o in objs:
                o.hide_render = o.hide_viewport = hidden
                o.keyframe_insert("hide_render", frame=f)
                o.keyframe_insert("hide_viewport", frame=f)
        for c in [_o(x) for x in cameras]:
            c.data.shift_x = s
            c.data.keyframe_insert("shift_x", frame=f)
    for c in [_o(x) for x in cameras]:
        for fc in B.fcurves(c.data):
            if fc.data_path == "shift_x":
                for k in fc.keyframe_points:
                    k.interpolation = "CONSTANT"
                fc.update()
        c.data.shift_x = 0.0
    sc["strobe_glitches"] = json.dumps(strobe_glitches() + [{"frames": [f0, f1], "shift": shift,
                                                             "before": [o.name for o in a_objs],
                                                             "after": [o.name for o in b_objs],
                                                             "cameras": [_o(x).name for x in cameras]}])
    words = text or (f"strobe glitch: the picture jolts sideways and strobes between the two states every frame, then "
                     f"locks clean on the second at frame {f1 + 1}")
    return event(f0, words, end=f1 + 1, obj=[a_objs[0].name, b_objs[0].name], kind="glitch")


def strobe_glitches(sc=None):
    """The strobe glitches strobe_glitch keyed in this scene: [{"frames": [f0, f1], "shift", "before", "after",
    "cameras"}]."""
    sc = sc or bpy.context.scene
    return json.loads(sc.get("strobe_glitches", "[]"))


def strobe_state(g, f):
    """What a strobe glitch keys at frame f: ("before" | "after", shift as a fraction of the frame width)."""
    f0, f1 = g["frames"]
    if f < f0:
        return "before", 0.0
    if f > f1:
        return "after", 0.0
    if (f - f0) % 2:
        return "before", 0.0
    return "after", g["shift"] if ((f - f0) // 2) % 2 == 0 else -g["shift"]


def pov_prop(cam, frames, prop, distance=0.5, v=0.12, coll=None):
    """The thing a POV character holds, as one block parented to the camera: prop {"name": "PRP_pov_<x>", "size",
    "colour", "becomes"} centred left to right at screen height v, `distance` m ahead. Visible only in `frames` (start,
    end). No hands, thumbs or sleeves are built (retired 2026-12-07): they belong to the prompt, and the sheet says so.
    Returns the object name."""
    if not str(prop["name"]).startswith("PRP_pov"):
        raise ValueError(f"{prop['name']}: a POV prop is named PRP_pov_<x> (the environment pass hides that prefix)")
    cam_o = _o(cam)
    sc = bpy.context.scene
    half_h = distance * (cam_o.data.sensor_width / 2.0) / cam_o.data.lens * sc.render.resolution_y / sc.render.resolution_x
    o = B.box(prop["name"], prop["size"], (0.0, (v - 0.5) * 2 * half_h + 0.025, -distance - 0.01), rgb=tuple(prop["colour"]),
              coll=coll, parent=cam_o)
    if prop.get("becomes"):
        o["becomes"] = prop["becomes"]
    o["pov"] = cam_o.name
    show_only([o.name], *frames)
    return o.name


# -- cameras -------------------------------------------------------------------------------------------------------
def visible_height(shot, subject_height):
    """Frame height at the subject for the shot's size: multiple x the tallest subject's height (plan vocabulary)."""
    return SIZE_MULT[shot["size"]] * subject_height


def distance_for(shot, subject_height):
    """Camera distance = visible height x lens / sensor height."""
    return visible_height(shot, subject_height) * shot["lens_mm"] / SENSOR_H


def position_for(shot, target, subject_height, azimuth_deg=0.0, height=None):
    """Camera position at the shot's size/lens distance from `target`, azimuth 0 = on the -Y side looking +Y, at the
    table's height (metres) unless `height` is given."""
    z = height if height is not None else shot["height_m"]
    if z is None:
        raise ValueError(f"{shot['id']}: height {shot['height_class']!r} has no metres; pass height= from the eye lines")
    d = distance_for(shot, subject_height)
    a = math.radians(azimuth_deg)
    return (target[0] + d * math.sin(a), target[1] - d * math.cos(a), z)


def shot_camera(shot, position, target, end_position=None, end_target=None, follow=None, target_offset=(0, 0, 0), coll=None, pad=PAD):
    """One camera per shot (B.rail_camera, CAM_<id>), the table's lens, keys from start - pad to end + pad so nothing
    starts or stops on a cut. HOLD: no end_position. A move: rail from position to end_position, eased (auto-clamped
    Bezier). end_target reframes by moving the aim target, never by rotating the camera."""
    p0 = Vector(position)
    p1 = Vector(end_position) if end_position is not None else p0 + Vector((0, 0, 0.001))
    rig = B.rail_camera(shot["id"], [tuple(p0), tuple(p1)], target=tuple(target), follow=follow, target_offset=target_offset,
                        lens=shot["lens_mm"], coll=coll)
    B.key_rail(rig["dolly"], [(shot["start"] - pad, 0.0), (shot["end"] + pad, 1.0 if end_position is not None else 0.0)])
    if end_target is not None:
        tgt = bpy.data.objects[rig["target"]]
        tgt.location = tuple(target)
        tgt.keyframe_insert("location", frame=shot["start"] - pad)
        tgt.location = tuple(end_target)
        tgt.keyframe_insert("location", frame=shot["end"] + pad)
        B.smooth_keys(tgt)
    cam = bpy.data.objects[rig["camera"]]
    cam["shot_id"] = shot["id"]
    cam["shot_row"] = json.dumps({k: v for k, v in shot.items() if isinstance(v, (str, int, float, bool, type(None)))})
    return rig


def _rule_points(kind, name, dg):
    if kind == "head":
        lo, hi = _head_box(name, dg)
        return [Vector((x, y, z)) for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z)]
    if kind == "head_top":
        return [_head_points(name, dg)[1]]
    if kind == "head_top_on_screen":  # ("if", [the body's box corners], [head top]): judged per candidate pose
        c, top = _head_points(name, dg)
        lo, hi = B._world_box(B._meshes(name), dg)
        return ("if", [Vector((x, y, z)) for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z)], [top])
    if kind == "centre":
        lo, hi = B._world_box(B._meshes(name), dg)
        return [(lo + hi) / 2]
    raise ValueError(f"reframe rule kind {kind!r}: head | head_top | head_top_on_screen | centre")


def _gauss(vals, sigma):
    """Gaussian low-pass of a list (edges held), sigma in samples."""
    r = int(3 * sigma)
    w = [math.exp(-0.5 * (i / sigma) ** 2) for i in range(-r, r + 1)]
    n = len(vals)
    return [sum(wk * vals[min(max(i + k - r, 0), n - 1)] for k, wk in enumerate(w)) / sum(w) for i in range(n)]


def reframe(cam_name, shot, rules, axes=("yaw", "pitch"), max_deg=12.0, step_deg=0.25, pad=PAD, sigma=8.0):
    """Keep named things in frame by the smallest pan (yaw about world Z) and tilt (pitch about the lens's own X) added
    to a keyed camera: ONE constant offset for the whole shot, so the camera's motion is exactly the original's (a
    constant rotation adds no angular velocity; director 2026-11-03: a per-frame correction "is NOT SMOOTH AT ALL").
    When no constant offset holds every frame, the offset becomes a slow curve: each frame's own need, held over
    +-sigma frames and Gaussian-smoothed (sigma frames), raised where a frame still falls short and smoothed again, so
    its turn speed changes by well under qc_smooth's limit per frame (the audit proves it on the whole camera).
    rules: [(kind, name,
    (umin, umax, vmin, vmax))], kind "head" (all eight corners of the head box), "head_top", "head_top_on_screen" (on a pose
    that shows any of the figure, its head top must be in the window: the figure is either whole-headed in frame or
    out of it past a side edge, never a headless sliver) or "centre"; every point of
    every rule must land inside its window on every frame of the shot. The lens, the camera's path and its keys' timing
    are untouched: only its rotation keys over the shot and its pads change, all by the same offset. Returns
    {"mode": "constant" | "curve", "yaw_deg", "pitch_deg" ([min, max] for a curve), "frames_corrected", "unsolved":
    [frames no offset satisfies]}; with unsolved frames the camera is left as it was."""
    sc = bpy.context.scene
    cam = bpy.data.objects[cam_name]
    if cam.parent is not None:
        raise ValueError(f"reframe {cam_name}: a riding camera; reframe its mount instead")
    d = cam.data
    aspect = sc.render.resolution_x / sc.render.resolution_y
    k = d.lens / d.sensor_width
    n = int(round(max_deg / step_deg))
    one = sorted((i * step_deg for i in range(-n, n + 1)), key=abs)
    ys = one if "yaw" in axes else [0.0]
    ps = one if "pitch" in axes else [0.0]
    cands = sorted(((y, p) for y in ys for p in ps), key=lambda c: abs(c[0]) + abs(c[1]))
    frames = list(range(shot["start"], shot["end"] + 1))
    pose, pts = {}, {}
    for g in frames:
        sc.frame_set(g)
        dg = _dg()
        mw = cam.evaluated_get(dg).matrix_world
        pose[g] = (mw.translation.copy(), mw.to_3x3())
        pts[g] = [(_rule_points(kd, nm, dg), win) for kd, nm, win in rules]

    def fits(g, yaw, pitch):
        loc, R = pose[g]
        Ri = (Matrix.Rotation(math.radians(yaw), 3, "Z") @ R @ Matrix.Rotation(math.radians(pitch), 3, "X")).transposed()

        def uv(p):
            c = Ri @ (p - loc)
            if c.z >= -1e-6:
                return None
            return 0.5 + k * c.x / -c.z + d.shift_x, 0.5 + k * aspect * c.y / -c.z + d.shift_y * aspect

        for pp, (u0, u1, v0, v1) in pts[g]:
            if isinstance(pp, tuple):  # conditional: required only while any of the figure is on screen
                conds = [uv(p) for p in pp[1]]
                us = [c[0] for c in conds if c is not None]
                if not us or max(us) < 0.0 or min(us) > 1.0:
                    continue
                pp = pp[2]
            for p in pp:
                c = uv(p)
                if c is None or not (u0 <= c[0] <= u1 and v0 <= c[1] <= v1):
                    return False
        return True

    best = next((c for c in cands if all(fits(g, *c) for g in frames)), None)
    if best is not None:
        curve = {g: best for g in frames}
    else:
        raw = {g: next((c for c in cands if fits(g, *c)), None) for g in frames}
        unsolved = [g for g, c in raw.items() if c is None]
        if unsolved:
            return {"mode": "none", "yaw_deg": 0.0, "pitch_deg": 0.0, "frames_corrected": 0, "unsolved": unsolved}
        r = int(sigma)
        need = [[raw[g][i] for g in frames] for i in (0, 1)]
        for _round in range(40):
            held = [[max(need[i][max(0, j - r):j + r + 1], key=abs) for j in range(len(frames))] for i in (0, 1)]
            sm = [_gauss(held[i], sigma) for i in (0, 1)]
            short = [j for j, g in enumerate(frames) if not fits(g, sm[0][j], sm[1][j])]
            if not short:
                break
            for j in short:  # push the need further on the frames that fall short
                for i in (0, 1):
                    need[i][j] = need[i][j] * 1.25 if abs(need[i][j]) > 1e-9 else need[i][j]
        else:
            return {"mode": "none", "yaw_deg": 0.0, "pitch_deg": 0.0, "frames_corrected": 0,
                    "unsolved": [frames[j] for j in short]}
        curve = {g: (sm[0][j], sm[1][j]) for j, g in enumerate(frames)}
    prev = None
    for g in range(shot["start"] - pad, shot["end"] + pad + 1):
        y, p = curve[min(max(g, frames[0]), frames[-1])]
        sc.frame_set(g)
        R = cam.matrix_world.to_3x3()
        R2 = Matrix.Rotation(math.radians(y), 3, "Z") @ R @ Matrix.Rotation(math.radians(p), 3, "X")
        e = R2.to_euler("XYZ", prev if prev is not None else cam.rotation_euler)
        prev = e
        cam.rotation_euler = e
        cam.keyframe_insert("rotation_euler", frame=g)
    sc.frame_set(shot["start"])
    ys, ps = [c[0] for c in curve.values()], [c[1] for c in curve.values()]
    if best is not None:
        return {"mode": "constant", "yaw_deg": best[0], "pitch_deg": best[1],
                "frames_corrected": len(frames) if any(best) else 0, "unsolved": []}
    return {"mode": "curve", "yaw_deg": [round(min(ys), 2), round(max(ys), 2)],
            "pitch_deg": [round(min(ps), 2), round(max(ps), 2)], "frames_corrected": len(frames), "unsolved": []}


def smooth_rotation(cam_name, shot, sigma=3.0, pad=PAD):
    """Low-pass a keyed camera's rotation over the shot (Gaussian, sigma frames, the shot's end frames held), so a
    follow that whips or stops dead turns smoothly; location, lens and timing untouched. Pads hold the edge values.
    Returns {"max_change_deg": the largest per-frame difference from the original aim}."""
    sc = bpy.context.scene
    cam = bpy.data.objects[cam_name]
    if cam.parent is not None:
        raise ValueError(f"smooth_rotation {cam_name}: a riding camera")
    frames = list(range(shot["start"], shot["end"] + 1))
    qs = []
    for g in frames:
        sc.frame_set(g)
        q = cam.matrix_world.to_quaternion()
        if qs and qs[-1].dot(q) < 0:
            q.negate()
        qs.append(q)
    r = int(3 * sigma)
    w = [math.exp(-0.5 * (i / sigma) ** 2) for i in range(-r, r + 1)]
    out, worst = [], 0.0
    for j in range(len(frames)):
        acc = [0.0, 0.0, 0.0, 0.0]
        for k, wk in enumerate(w):
            q = qs[min(max(j + k - r, 0), len(qs) - 1)]
            for i in range(4):
                acc[i] += wk * q[i]
        qn = qs[j].copy()
        qn.w, qn.x, qn.y, qn.z = acc
        qn.normalize()
        worst = max(worst, math.degrees(qn.rotation_difference(qs[j]).angle))
        out.append(qn)
    prev = None
    for g in range(shot["start"] - pad, shot["end"] + pad + 1):
        e = out[min(max(g - frames[0], 0), len(out) - 1)].to_euler("XYZ", prev if prev is not None else cam.rotation_euler)
        prev = e
        cam.rotation_euler = e
        cam.keyframe_insert("rotation_euler", frame=g)
    sc.frame_set(shot["start"])
    return {"max_change_deg": round(worst, 2)}


def bind_shots(shots):
    """CUT_ markers on each shot's first frame, bound to CAM_<id> (hard cuts, zero transition frames)."""
    return B.bind_cuts([(s["start"], f"CAM_{s['id']}") for s in shots])


# -- QC (ours) -----------------------------------------------------------------------------------------------------
def _dg():
    return bpy.context.evaluated_depsgraph_get()


def _frames(shot, step=1):
    """The shot's judged frames: from its first frame, or for an `enters` shot from the frame its principal comes in."""
    return range(shot.get("judge_from", shot["start"]), shot["end"] + 1, step)


def _entry_frame(shot, name, margin=0.02):
    """First frame of the shot on which the subject has come into frame by the vendored framing pass rule: its box
    centre inside the frame and ahead of the lens, and on a full-figure size (ews, wide, full) every box corner inside
    -0.05..1.05 as well. None if it never does."""
    sc = bpy.context.scene
    whole = shot["size"] in FULL_FIGURE
    for f in range(shot["start"], shot["end"] + 1):
        sc.frame_set(f)
        lo, hi = B._world_box(B._meshes(name), _dg())
        u, v, d = _scr(sc, (lo + hi) / 2)
        if not (d > 0 and margin < u < 1 - margin and margin < v < 1 - margin):
            continue
        if whole and not all(-0.05 <= cu <= 1.05 and -0.05 <= cv <= 1.05 and cd > 0 for cu, cv, cd in
                             (_scr(sc, Vector((x, y, z))) for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z))):
            continue
        return f
    return None


def _accepted_summary(name, items, reason):
    """One line per pair or shot for the sheet's Accepted deviations: an accepted audit's findings, counted."""
    by, lines = {}, []
    for it in items:
        if isinstance(it, str):
            lines.append(f"{it} ({reason})")
            continue
        key = "/".join(it.get("pair") or []) or it.get("blocked_by") or it.get("subject") or name
        by.setdefault(key, []).append((it.get("frame"), it.get("overlap_m")))
    for key, hits in sorted(by.items()):
        frames = sorted(f for f, _ in hits if f is not None)
        worst = max((o for _, o in hits if o is not None), default=None)
        span = f"f{frames[0]}-f{frames[-1]}" if frames else ""
        lines.append(f"{name} {key}: {len(hits)} sampled frame(s) {span}" + (f", worst overlap {worst:.2f} m" if worst else "")
                     + f" ({reason})")
    return lines


def _hidden(o):
    """Hidden from the shot for the audits' purposes. A figures_off hide (blk_figoff) does not count: the block is
    placed and judged, only not drawn in the guide."""
    while o is not None:
        if o.hide_render and not o.get("blk_figoff"):
            return True
        o = o.parent
    return False


def _head_points(name, dg):
    """(centre, top) of a figure's head sphere in world space; an object with no head part: the top of its box."""
    root = bpy.data.objects[name]
    head = bpy.data.objects.get(f"{name}_head")
    if head is not None:
        lo, hi = B._world_box([head], dg)
    else:
        lo, hi = B._world_box(B._meshes(name), dg)
        lo = Vector((lo.x, lo.y, hi.z - 2 * 0.068 * root.get("height", 1.7)))
    c = (lo + hi) / 2
    return c, Vector((c.x, c.y, hi.z))


def _head_box(name, dg):
    """World box of a figure's head sphere; any other object: its box."""
    head = bpy.data.objects.get(f"{name}_head")
    if head is not None:
        return B._world_box([head], dg)
    return B._world_box(B._meshes(name), dg)


def _scr(sc, p):
    v = world_to_camera_view(sc, B._camera(sc), p)
    return v.x, v.y, v.z


def qc_headroom(shots, subjects):
    """Heads never leave frame (clay/headroom_qc.py port). Principal (first subject): head top above v 0.96, head
    centre outside u 0.02..0.98, head below frame or behind the lens. Others: head top chopped while the figure is in
    frame."""
    sc, problems, meas = bpy.context.scene, [], {}
    for s in shots:
        names = subjects.get(s["id"], [])
        if not names:
            continue
        count, worst = 0, None
        for f in _frames(s):
            sc.frame_set(f)
            dg = _dg()
            faults = []
            for i, n in enumerate(names):
                c, top = _head_points(n, dg)
                uc, vc, dc = _scr(sc, c)
                _ut, vt, _dt = _scr(sc, top)
                if i == 0:
                    if dc <= 0:
                        faults.append((9.0, n, "behind the lens", uc, vt))
                        continue
                    if vt > HEADROOM_TOP:
                        faults.append((vt - HEADROOM_TOP, n, "head top chopped" if vt > 1.0 else "head in the top 4 %", uc, vt))
                    if uc < HEADROOM_SIDE or uc > 1 - HEADROOM_SIDE:
                        faults.append((max(HEADROOM_SIDE - uc, uc - 1 + HEADROOM_SIDE), n, "off the side", uc, vt))
                    if vt < 0.0:
                        faults.append((-vt, n, "head below frame", uc, vt))
                elif dc > 0 and 0.0 <= uc <= 1.0 and vc <= 1.0 and vt > HEADROOM_TOP:
                    faults.append((vt - HEADROOM_TOP, n, "head top chopped" if vt > 1.0 else "head in the top 4 %", uc, vt))
            if faults:
                count += 1
                w = max(faults, key=lambda x: x[0])
                if worst is None or w[0] > worst[0][0]:
                    worst = (w, f)
        meas[s["id"]] = {"flagged_frames": count}
        if worst:
            (_sev, n, kind, u, v), f = worst
            problems.append(f"headroom {s['id']}: {count} frames flagged; worst f{f} {n} {kind} (u {u:.2f}, head-top v {v:.2f})")
    MEASURE["headroom"] = meas
    return problems


def qc_lock(shots, subjects, step=LOCK_STEP):
    """The camera locks on the actor, not on the space they will enter: on every shot with a move, all eight corners
    of the principal's head box stay inside the frame (and ahead of the lens) on every sampled frame (every `step`
    frames plus the last). A miss names the shot and its first failing frame."""
    sc, problems, meas = bpy.context.scene, [], {}
    for s in shots:
        names = subjects.get(s["id"], [])
        if s["hold"] or not names:
            continue
        lead, frames = names[0], list(_frames(s, step))
        if frames[-1] != s["end"]:
            frames.append(s["end"])
        failed = []
        for f in frames:
            sc.frame_set(f)
            lo, hi = _head_box(lead, _dg())
            pts = [_scr(sc, Vector((x, y, z))) for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z)]
            if not all(d > 0 and 0.0 <= u <= 1.0 and 0.0 <= v <= 1.0 for u, v, d in pts):
                failed.append(f)
        meas[s["id"]] = {"principal": lead, "frames_checked": len(frames), "frames_out": len(failed)}
        if failed:
            problems.append(f"lock {s['id']}: {lead}'s head leaves the frame on the move, first at f{failed[0]} "
                            f"({len(failed)} of {len(frames)} sampled frames); lock the camera on the actor, not the space ahead")
    MEASURE["lock"] = meas or {"moving_shots": 0}
    return problems


def _screen_length(name, sc, dg):
    """A figure's size in frame, in frame heights: the longer of its box's screen height and the screen length of its
    own long axis (root Z, foot to head). Upright, that is its screen height; lying or flipping, its body length on
    screen rather than its thickness. Any other object: its box's screen height."""
    lo, hi = B._world_box(B._meshes(name), dg)
    vs = [_scr(sc, Vector((x, y, z))) for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z)]
    vs = [p[1] for p in vs if p[2] > 0]
    size = (max(vs) - min(vs)) if vs else 0.0
    root = bpy.data.objects[name]
    if root.get("figure") and root.get("height"):
        mw = root.evaluated_get(dg).matrix_world
        a, b = _scr(sc, mw @ Vector((0, 0, 0))), _scr(sc, mw @ Vector((0, 0, root["height"])))
        if a[2] > 0 and b[2] > 0:
            aspect = sc.render.resolution_x / sc.render.resolution_y
            size = max(size, math.hypot((a[0] - b[0]) * aspect, a[1] - b[1]))
    return size


def qc_size(shots, subjects, minimum=SIZE_MIN):
    """Principal subject (first subject of each shot) >= `minimum` of frame height on every frame (`_screen_length`)."""
    sc, problems, meas = bpy.context.scene, [], {}
    for s in shots:
        names = subjects.get(s["id"], [])
        if not names:
            continue
        lead, smallest = names[0], None
        for f in _frames(s):
            sc.frame_set(f)
            size = _screen_length(lead, sc, _dg())
            if smallest is None or size < smallest[0]:
                smallest = (size, f)
        meas[s["id"]] = {"principal": lead, "min_size": round(smallest[0], 3), "frame": smallest[1]}
        if smallest[0] < minimum:
            problems.append(f"size {s['id']}: {lead} {smallest[0]:.2f} of frame height at f{smallest[1]} (minimum {minimum})")
    MEASURE["size"] = meas
    return problems


def _aabb_gap(a, b):
    (alo, ahi), (blo, bhi) = a, b
    return math.sqrt(sum(max(0.0, blo[k] - ahi[k], alo[k] - bhi[k]) ** 2 for k in range(3)))


def _world_mesh(obj, dg):
    """(BVH tree, world vertices) of an object's evaluated mesh."""
    from mathutils.bvhtree import BVHTree

    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    verts = [ev.matrix_world @ v.co for v in me.vertices]
    polys = [tuple(pl.vertices) for pl in me.polygons]
    ev.to_mesh_clear()
    return BVHTree.FromPolygons(verts, polys), verts


def _mesh_gap(a, b, dg, cache):
    """Closest distance between two mesh objects: 0 when their surfaces intersect, else the nearest vertex-to-surface
    distance both ways (exact for the box parts the kits build to well under the contact threshold)."""
    for o in (a, b):
        if o.name not in cache:
            cache[o.name] = _world_mesh(o, dg)
    (ta, va), (tb, vb) = cache[a.name], cache[b.name]
    if ta.overlap(tb):
        return 0.0
    d = [tb.find_nearest(v)[3] for v in va] + [ta.find_nearest(v)[3] for v in vb]
    return min(x for x in d if x is not None)


def qc_contact(heroes, others=(), frames=None, minimum=CONTACT_MIN, reach=3.5):
    """No touching: the closest gap between any part of a hero and any part of another hero or of `others` (figures,
    props, a POV prop) stays >= `minimum` on every frame where both are rendered. Part boxes are the broad phase (a box
    gap never exceeds the true gap); a pair whose boxes come closer than `minimum` is measured on the meshes."""
    sc = bpy.context.scene
    frames = list(frames) if frames is not None else list(range(sc.frame_start, sc.frame_end + 1))
    names = list(dict.fromkeys(list(heroes) + list(others)))
    parts = {n: B._meshes(n) for n in names}
    pairs = [(a, b) for i, a in enumerate(heroes) for b in names[i + 1:] if b != a]
    closest = {}
    for f in frames:
        sc.frame_set(f)
        dg = _dg()
        boxes = {n: [(p, B._world_box([p], dg)) for p in parts[n] if not _hidden(p)] for n in names}
        cache = {}
        for a, b in pairs:
            if not boxes[a] or not boxes[b]:
                continue
            ca = (boxes[a][0][1][0] + boxes[a][0][1][1]) / 2
            cb = (boxes[b][0][1][0] + boxes[b][0][1][1]) / 2
            if (ca - cb).length > reach + 3.0:
                continue
            gap = math.inf
            for pa, xa in boxes[a]:
                for pb, xb in boxes[b]:
                    g = _aabb_gap(xa, xb)
                    if g < minimum:
                        g = _mesh_gap(pa, pb, dg, cache)
                    gap = min(gap, g)
            if (a, b) not in closest or gap < closest[(a, b)][0]:
                closest[(a, b)] = (gap, f)
    problems = [f"contact {a}/{b}: {g:.3f} m at f{f} (minimum {minimum})" for (a, b), (g, f) in closest.items() if g < minimum]
    MEASURE["contact"] = {f"{a}/{b}": {"min_gap_m": round(g, 3), "frame": f} for (a, b), (g, f) in closest.items()}
    return problems


def confirm_intersections(hits):
    """B.audit_intersections compares whole-figure world boxes, and two figures' boxes overlap whenever they are close
    (a dance hold, a lift) without touching: its docstring calls a hit a lead. A lead stands as a problem only when a
    rendered part of one figure really interpenetrates a rendered part of the other at that frame (part boxes as the
    broad phase, mesh BVH overlap as the narrow phase, as qc_contact). Returns the confirmed hits."""
    sc, confirmed = bpy.context.scene, []
    for h in hits:
        sc.frame_set(h["frame"])
        dg = _dg()
        a, b = (bpy.data.objects[n] for n in h["pair"])
        pa = [(p, B._world_box([p], dg)) for p in B._meshes(a.name) if not _hidden(p)]
        pb = [(p, B._world_box([p], dg)) for p in B._meshes(b.name) if not _hidden(p)]
        cache, hit = {}, None
        for x, bx in pa:
            for y, by in pb:
                if _aabb_gap(bx, by) == 0.0 and _mesh_gap(x, y, dg, cache) == 0.0:
                    hit = [x.name, y.name]
                    break
            if hit:
                break
        if hit:
            confirmed.append({**h, "parts": hit})
    MEASURE["intersections"] = {"box_leads": len(hits), "confirmed_on_meshes": len(confirmed),
                                "leads": [{"frame": h["frame"], "pair": h["pair"], "box_overlap_m": h["overlap_m"]} for h in hits[:40]]}
    sc.frame_set(sc.frame_start)
    return confirmed


def _cam_pose(sc, cam_name, f, ride=False):
    """World pose of a camera at frame f. ride=True: a camera mounted on a moving figure (cam["rides"], parented to it)
    is measured in its mount's space, so a locked mount on a flying dragon is a HOLD."""
    sc.frame_set(f)
    dg = _dg()
    cam = bpy.data.objects[cam_name]
    ev = cam.evaluated_get(dg)
    m = ev.matrix_world.copy()
    if ride and cam.get("rides") and cam.parent is not None:
        # the mount's own space from the camera's own channels (parent inverse @ basis): a pose derived from the world
        # matrices loses a millimetre to float32 5 km from the origin
        m = ev.matrix_parent_inverse @ ev.matrix_basis
    return m.translation.copy(), m.to_quaternion()


def qc_continuity(shots, pad=PAD):
    """Camera grammar: the build agrees with the table (HOLD holds, a move moves); across a match cut the camera keeps
    its course (camera-local velocity within 10 deg, speed within 20 %). A static camera two cuts in a row is recorded
    as a warning in the measurements, not a problem: only the plan's consecutive HOLD cells can produce it. A camera
    that rides a figure (cam["rides"]: a mount on the dragon's back) holds or moves in its mount's space."""
    sc, problems, meas = bpy.context.scene, [], {}
    static = {}
    for s in shots:
        cam = f"CAM_{s['id']}"
        p0, q0 = _cam_pose(sc, cam, s["start"], ride=True)
        travel, turn = 0.0, 0.0
        for f in _frames(s):
            p, q = _cam_pose(sc, cam, f, ride=True)
            travel, turn = max(travel, (p - p0).length), max(turn, math.degrees(q.rotation_difference(q0).angle))
        static[s["id"]] = travel < STATIC_M and turn < STATIC_DEG
        meas[s["id"]] = {"max_travel_m": round(travel, 4), "max_turn_deg": round(turn, 3), "static": static[s["id"]]}
        if bpy.data.objects[cam].get("rides"):
            meas[s["id"]]["rides"] = bpy.data.objects[cam]["rides"]
        if s["hold"] and not static[s["id"]]:
            problems.append(f"continuity {s['id']}: table says HOLD, camera travels {travel:.3f} m / turns {turn:.2f} deg")
        if not s["hold"] and static[s["id"]]:
            problems.append(f"continuity {s['id']}: table says {s['move']!r}, camera holds")
    for a, b in zip(shots, shots[1:]):
        if static[a["id"]] and static[b["id"]]:
            # The plan owns the camera: the HOLD/move agreement above already holds the build to the table, so two
            # static cameras in a row can only come from consecutive HOLD cells in the approved plan. That is the
            # plan stage's call (a locked identical frame, a comedy hold), so it is recorded here, not refused.
            meas.setdefault("warnings", []).append(f"{a['id']}->{b['id']}: static camera two cuts in a row (consecutive "
                                                   f"HOLD cells in the plan)")
        if b.get("cut_in") == "match":
            fa, fb = a["end"], b["start"]
            pa0, _ = _cam_pose(sc, f"CAM_{a['id']}", fa - 1)
            pa1, qa = _cam_pose(sc, f"CAM_{a['id']}", fa)
            pb0, qb = _cam_pose(sc, f"CAM_{b['id']}", fb)
            pb1, _ = _cam_pose(sc, f"CAM_{b['id']}", fb + 1)
            va = qa.to_matrix().transposed() @ ((pa1 - pa0) * sc.render.fps)
            vb = qb.to_matrix().transposed() @ ((pb1 - pb0) * sc.render.fps)
            still_a, still_b = va.length < 1e-6, vb.length < 1e-6
            meas[f"{a['id']}->{b['id']}"] = {"speed_a": round(va.length, 3), "speed_b": round(vb.length, 3)}
            if still_a != still_b:
                problems.append(f"continuity {a['id']}->{b['id']} (match): camera speed {va.length:.3f} -> {vb.length:.3f} m/s "
                                f"(one side holds, the other moves)")
            elif not still_a:
                ang, ratio = math.degrees(va.angle(vb)), vb.length / va.length
                meas[f"{a['id']}->{b['id']}"]["angle_deg"] = round(ang, 2)
                if ang > CONT_MAX_DEG or abs(ratio - 1.0) > CONT_MAX_SPEED:
                    problems.append(f"continuity {a['id']}->{b['id']} (match): camera speed {va.length:.3f} -> {vb.length:.3f} m/s, "
                                    f"direction differs {ang:.1f} deg")
    MEASURE["continuity"] = meas
    return problems


def qc_smooth(shots, max_deg=SMOOTH_DEG, max_m=SMOOTH_M):
    """No jolt inside a shot: the camera's rotation speed (deg/frame) and travel speed (m/frame) change by at most
    max_deg / max_m from one frame to the next (director 2026-11-03: "that camera motion is NOT SMOOTH AT ALL").
    Measured on the shot's frames only (a cut is not a jolt); a riding camera is measured in the world, as seen."""
    sc, problems, meas = bpy.context.scene, [], {}
    for s in shots:
        cam = bpy.data.objects.get(f"CAM_{s['id']}")
        if cam is None:
            continue
        q, l = [], []
        for f in range(s["start"], s["end"] + 1):
            sc.frame_set(f)
            mw = cam.evaluated_get(_dg()).matrix_world
            q.append(mw.to_quaternion())
            l.append(mw.translation.copy())
        ang = [math.degrees(q[i].rotation_difference(q[i + 1]).angle) for i in range(len(q) - 1)]
        lin = [(l[i + 1] - l[i]).length for i in range(len(l) - 1)]
        ja = [abs(ang[i + 1] - ang[i]) for i in range(len(ang) - 1)] or [0.0]
        jl = [abs(lin[i + 1] - lin[i]) for i in range(len(lin) - 1)] or [0.0]
        ia, il = max(range(len(ja)), key=ja.__getitem__), max(range(len(jl)), key=jl.__getitem__)
        meas[s["id"]] = {"rot_jolt_deg": round(ja[ia], 3), "at": s["start"] + ia + 1, "move_jolt_m": round(jl[il], 4),
                         "move_at": s["start"] + il + 1}
        if ja[ia] > max_deg:
            problems.append(f"smooth {s['id']}: camera turn speed jumps {ja[ia]:.2f} deg/frame at f{s['start'] + ia + 1} "
                            f"(max {max_deg})")
        if jl[il] > max_m:
            problems.append(f"smooth {s['id']}: camera travel speed jumps {jl[il]:.3f} m/frame at f{s['start'] + il + 1} "
                            f"(max {max_m})")
    MEASURE["smooth"] = meas
    return problems


def qc_glitch_match(shots, subjects):
    """Match cuts: every subject of both shots holds its head's screen position within 0.02 from the outgoing shot's
    last frame to the incoming shot's first, on an identical lens."""
    sc, problems, meas = bpy.context.scene, [], {}
    for a, b in zip(shots, shots[1:]):
        if b.get("cut_in") != "match":
            continue
        names = [n for n in subjects.get(b["id"], []) if n in subjects.get(a["id"], [])]
        if not names:
            problems.append(f"match {a['id']}->{b['id']}: no subject on both sides to match")
        la, lb = a["lens_mm"], b["lens_mm"]
        sc.frame_set(a["end"])
        la = B._camera(sc).data.lens
        sc.frame_set(b["start"])
        lb = B._camera(sc).data.lens
        if abs(la - lb) > 0.01:
            problems.append(f"match {a['id']}->{b['id']}: lens {la:.1f} -> {lb:.1f} mm (a match cut keeps the lens)")
        for n in names:
            sc.frame_set(a["end"])
            ua, va, _ = _scr(sc, _head_points(n, _dg())[0])
            sc.frame_set(b["start"])
            ub, vb, _ = _scr(sc, _head_points(n, _dg())[0])
            du, dv = abs(ua - ub), abs(va - vb)
            meas[f"{a['id']}->{b['id']} {n}"] = {"du": round(du, 4), "dv": round(dv, 4)}
            if du > MATCH_MAX or dv > MATCH_MAX:
                problems.append(f"match {a['id']}->{b['id']} {n}: screen jump du {du:.3f} dv {dv:.3f} (max {MATCH_MAX})")
    MEASURE["glitch_match"] = meas or {"match_cuts": 0}
    return problems


def qc_sides(pairs, shots):
    """Screen-side ordering: pairs [(left, right, [shot ids])]: whenever both heads are on screen in those shots,
    left's head is left of right's."""
    sc, problems, meas = bpy.context.scene, [], {}
    by_id = {s["id"]: s for s in shots}
    for left, right, ids in pairs:
        bad, seen = [], 0
        for sid in ids:
            for f in _frames(by_id[sid]):
                sc.frame_set(f)
                dg = _dg()
                ul, vl, dl = _scr(sc, _head_points(left, dg)[0])
                ur, vr, dr = _scr(sc, _head_points(right, dg)[0])
                if dl > 0 and dr > 0 and 0 <= ul <= 1 and 0 <= ur <= 1 and 0 <= vl <= 1 and 0 <= vr <= 1:
                    seen += 1
                    if ul >= ur:
                        bad.append(f)
        meas[f"{left}<{right}"] = {"frames_checked": seen, "frames_swapped": len(bad)}
        if bad:
            problems.append(f"sides {left} left of {right}: swapped on {len(bad)} frames (first f{bad[0]})")
    MEASURE["sides"] = meas
    return problems


def qc_events(shots):
    """Every registered event is keyed and visible: its object really moves (>= 1 cm or 2 deg) or its light really
    changes at the event's frame, and a moving object is rendered with part of its own mesh inside the frame on at
    least one frame of the event (a reach into a close-up enters late; a turn is seen throughout)."""
    sc, problems, meas = bpy.context.scene, [], []
    for e in events():
        f0 = e["frame"]
        f1 = e["end"] if e["end"] is not None else min(sc.frame_end, f0 + 12)
        objs = [light_target(n) if e["kind"] == "light" else bpy.data.objects.get(n) for n in e["obj"]]
        if not objs or any(o is None for o in objs):
            problems.append(f"event {tc(time_at(f0))} {e['text']!r}: no object named to carry it")
            continue
        if e["kind"] == "glitch":
            problems += _qc_strobe(sc, e, meas)
            continue
        if e["kind"] == "light":
            sc.frame_set(f0 - 1)
            before = [_light_value(o) for o in objs]
            sc.frame_set(f0)
            after = [_light_value(o) for o in objs]
            changed = any(abs(a - b) > 1e-6 for a, b in zip(before, after))
            meas.append({"t": round(time_at(f0), 3), "text": e["text"], "before": before, "after": after})
            if not changed:
                problems.append(f"event {tc(time_at(f0))} {e['text']!r}: light level does not change at f{f0}")
            continue
        sc.frame_set(f0)
        start = [o.matrix_world.copy() for o in objs]
        sc.frame_set(f1)
        end = [o.matrix_world.copy() for o in objs]
        moved_m = max((b.translation - a.translation).length for a, b in zip(start, end))
        moved_deg = max(math.degrees(b.to_quaternion().rotation_difference(a.to_quaternion()).angle) for a, b in zip(start, end))
        sampled, seen = list(range(f0, f1 + 1, 2)) + ([f1] if (f1 - f0) % 2 else []), []
        for f in sampled:
            sc.frame_set(f)
            dg = _dg()
            for o in objs:
                if _hidden(o) or o.type != "MESH":
                    continue
                verts = _world_mesh(o, dg)[1]
                if any(d > 0 and 0 <= u <= 1 and 0 <= v <= 1 for u, v, d in (_scr(sc, p) for p in verts)):
                    seen.append(f)
                    break
        meas.append({"t": round(time_at(f0), 3), "text": e["text"], "moved_m": round(moved_m, 3), "turned_deg": round(moved_deg, 1),
                     "on_screen_frames": f"{len(seen)}/{len(sampled)}", "first_on_screen": seen[0] if seen else None})
        if moved_m < EVENT_MIN_M and moved_deg < EVENT_MIN_DEG:
            problems.append(f"event {tc(time_at(f0))} {e['text']!r}: nothing moves between f{f0} and f{f1}")
        if not seen:
            problems.append(f"event {tc(time_at(f0))} {e['text']!r}: never on screen between f{f0} and f{f1}")
    MEASURE["events"] = meas
    return problems


def _qc_strobe(sc, e, meas):
    """A strobe glitch event (strobe_glitch): on every frame from f0 to the lock frame, the state the keys promise is
    the one rendered (one state's parts shown, the other's hidden), part of the shown state is on screen, and the active
    camera's sideways jolt is the promised one; the lock frame is centred."""
    g = next((x for x in strobe_glitches(sc) if x["frames"][0] == e["frame"]), None)
    if g is None:
        return [f"event {tc(time_at(e['frame']))} {e['text']!r}: no strobe glitch keyed at f{e['frame']}"]
    f0, f1 = g["frames"]
    bad, rows = [], []
    for f in range(f0, f1 + 2):
        sc.frame_set(f)
        dg = _dg()
        want, shift = strobe_state(g, f)
        shown = [bpy.data.objects[n] for n in g[want]]
        other = [bpy.data.objects[n] for n in g["before" if want == "after" else "after"]]
        cam = sc.camera
        got = cam.data.shift_x if cam else None
        on = any(d > 0 and 0 <= u <= 1 and 0 <= v <= 1 for o in shown if o.type == "MESH" and not _hidden(o)
                 for u, v, d in (_scr(sc, p) for p in _world_mesh(o, dg)[1]))
        ok = (all(not _hidden(o) for o in shown) and all(_hidden(o) for o in other) and on
              and got is not None and abs(got - shift) < 1e-6)
        rows.append({"frame": f, "shows": want, "camera": cam.name if cam else None, "shift_x": round(got or 0.0, 4)})
        if not ok:
            bad.append(f)
    swaps = sum(1 for a, b in zip(rows, rows[1:]) if a["shows"] != b["shows"])
    meas.append({"t": round(time_at(f0), 3), "text": e["text"], "kind": "glitch", "frames": f"{f0}-{f1}",
                 "lock_frame": f1 + 1, "swaps": swaps, "shift": g["shift"], "rows": rows})
    if bad:
        return [f"event {tc(time_at(f0))} strobe glitch: frames {bad} do not render the keyed state, jolt or lock"]
    return []


def qc_table(shots, subjects):
    """The build agrees with the plan: bound markers on each shot's first frame, the table's lens on each camera, and
    the camera height class against the subjects' eye lines (eye: within 0.15 m of the mean; low: below every eye
    line; high: above every; between: between them)."""
    sc, problems, meas = bpy.context.scene, [], {}
    marks = {m.frame: m.camera.name for m in sc.timeline_markers if m.camera}
    for s in shots:
        cam = f"CAM_{s['id']}"
        if marks.get(s["start"]) != cam:
            problems.append(f"table {s['id']}: no marker binding {cam} at f{s['start']}")
            continue
        sc.frame_set(s["start"])
        lens = bpy.data.objects[cam].data.lens
        if abs(lens - s["lens_mm"]) > 0.01:
            problems.append(f"table {s['id']}: camera lens {lens:.1f} mm, table {s['lens_mm']:.1f} mm")
        names = subjects.get(s["id"], [])
        if not names:
            continue
        z = _cam_pose(sc, cam, s["start"])[0].z
        # A figure lying down, dipped or crouched at the shot's first frame has no eye line to hold the camera to (its
        # head is on or near the floor): its eye line below 60 % of its standing one, or its axis tilted past 60 deg.
        upright = [n for n in names if not bpy.data.objects[n].get("figure")
                   or (bpy.data.objects[n].matrix_world.to_3x3().col[2].normalized().z >= 0.5
                       and eye_z(n, s["start"]) >= 0.6 * standing_eye_z(n))]
        cls = s["height_class"]
        if not upright:
            meas[s["id"]] = {"camera_z": round(z, 3), "eye_lines": [round(eye_z(n, s["start"]), 3) for n in names],
                             "class": cls, "note": "no upright subject at the shot start: height class not judged"}
            continue
        eyes = [eye_z(n, s["start"]) for n in upright]
        if cls is None:  # bare metres: no class to hold the camera to
            meas[s["id"]] = {"camera_z": round(z, 3), "eye_lines": [round(e, 3) for e in eyes], "class": None}
            continue
        ok = {"eye": abs(z - sum(eyes) / len(eyes)) <= EYE_BAND_M, "low": z < min(eyes), "high": z > max(eyes),
              "between": min(eyes) <= z <= max(eyes)}[cls]
        meas[s["id"]] = {"camera_z": round(z, 3), "eye_lines": [round(e, 3) for e in eyes], "class": cls}
        if not ok:
            problems.append(f"table {s['id']}: camera at {z:.2f} m is not '{cls}' for eye lines {[round(e, 2) for e in eyes]}")
    MEASURE["table"] = meas
    return problems


# -- audits --------------------------------------------------------------------------------------------------------
def run_audits(shots, qc):
    """Vendored audits (frames, cuts, framing, occlusion, distance, intersections, ground, handheld, state) plus ours
    (table, glitch match, headroom, size, contact, continuity, sides, events). qc: {"subjects": {id: [FIG_..]},
    "heroes": [...], "others": [...], "sides": [(left, right, [ids])], "ground": [standing figures]}. Returns
    {"problems": [...], "checks": {...}}."""
    MEASURE.clear()
    sc = bpy.context.scene
    subjects = qc.get("subjects", {})
    accept = qc.get("accept", {})  # audit name -> the director's words: its findings are listed deviations, not problems
    checks, problems, accepted = {}, [], []

    def run(name, fn, to_problems):
        try:
            res = fn()
        except Exception as exc:  # an audit that cannot run is a problem, never a pass
            checks[name] = f"ERROR {exc!r}"
            problems.append(f"{name}: could not run ({exc!r})")
            return
        checks[name] = res
        found = [f"{name}: {p}" if not str(p).startswith(name) else str(p) for p in to_problems(res)]
        if name in accept and found:
            accepted.extend(_accepted_summary(name, res if isinstance(res, list) and res and not isinstance(res[0], str)
                                              else found, accept[name]))
            return
        problems.extend(found)

    # An `enters` shot (the pre-vis flag: its principal comes into frame during the shot) is judged from the frame the
    # principal is in; a principal that never comes in is a problem.
    shots = list(shots)
    for i, s in enumerate(shots):
        if s["id"] in qc.get("enters", ()) and subjects.get(s["id"]):
            e = _entry_frame(s, subjects[s["id"]][0])
            checks[f"enters_{s['id']}"] = e
            if e is None:
                problems.append(f"enters {s['id']}: {subjects[s['id']][0]} never comes into frame")
            else:
                shots[i] = dict(s, judge_from=e)

    seconds = (sc.frame_end - sc.frame_start + 1) / sc.render.fps
    run("shot_table", lambda: shot_table_problems(shots), lambda r: r)
    run("frames", lambda: B.audit_frames(seconds, sc.render.fps), lambda r: r)
    run("cuts", lambda: B.audit_cuts(), lambda r: r["problems"])
    for s in shots:
        names = subjects.get(s["id"], [])
        if not names:
            problems.append(f"subjects {s['id']}: no subject named for the shot")
            continue
        fr = list(_frames(s, 3)) + [s["end"]]
        whole = s["size"] in FULL_FIGURE
        framed = [f"{n}_head" if s["size"] in CLOSE and f"{n}_head" in bpy.data.objects else n for n in names]
        run(f"framing_{s['id']}", lambda: B.audit_framing({f"CAM_{s['id']}": framed}, frames=fr, whole=whole), lambda r: [json.dumps(x) for x in r])
        run(f"occlusion_{s['id']}", lambda: B.audit_occlusion(names[0], frames=fr), lambda r: [json.dumps(x) for x in r])
        if whole:
            run(f"distance_{s['id']}", lambda: B.audit_distance(names[0], frames=fr), lambda r: [json.dumps(x) for x in r])
    figs = [o.name for o in sc.objects if o.name.startswith("FIG_") and o.get("figure")]
    if len(figs) > 1:
        run("intersections", lambda: confirm_intersections(B.audit_intersections(figs)), lambda r: [json.dumps(x) for x in r])
    ground = qc.get("ground", [])
    checks["ground_skipped"] = [f for f in figs if f not in ground]  # seated figures: feet are not the contact
    if ground:
        run("ground", lambda: B.audit_ground(ground), lambda r: [json.dumps(x) for x in r])
    for cam in [o.name for o in sc.objects if o.type == "CAMERA" and o.name.startswith("CAM_")]:
        checks[f"handheld_{cam}"] = B.audit_handheld(cam)
    run("table", lambda: qc_table(shots, subjects), lambda r: r)
    run("glitch_match", lambda: qc_glitch_match(shots, subjects), lambda r: r)
    run("headroom", lambda: qc_headroom(shots, subjects), lambda r: r)
    run("lock", lambda: qc_lock(shots, subjects), lambda r: r)
    run("size", lambda: qc_size(shots, subjects), lambda r: r)
    heroes = qc.get("heroes", figs)
    run("contact", lambda: qc_contact(heroes, qc.get("others", ())), lambda r: r)
    run("continuity", lambda: qc_continuity(shots), lambda r: r)
    run("smooth", lambda: qc_smooth(shots), lambda r: r)
    run("sides", lambda: qc_sides(qc.get("sides", []), shots), lambda r: r)
    run("events", lambda: qc_events(shots), lambda r: r)
    run("conceit", lambda: qc_conceit(shots), lambda r: r)
    grey = sorted(o.name for o in sc.objects if o.get("previs_grey"))
    checks["set_palette"] = {"previs_grey": grey}
    if grey:
        problems.append(f"set_palette: {grey} still previs grey; colour them near the real palette ([r, g, b] in set.json)")
    state = B.state_audit()
    checks["state"] = state
    parked = {o.name for o in bpy.data.collections["ZZ_parked"].objects} if "ZZ_parked" in bpy.data.collections else set()
    stray = [o.name for o in sc.objects if o.name not in parked and o.name.split("_", 1)[0] not in ROLE_PREFIXES]
    if stray:
        problems.append(f"state: objects without a role prefix {stray}")
    checks["measure"] = json.loads(json.dumps(MEASURE, default=str))
    sc.frame_set(sc.frame_start)
    return {"problems": problems, "accepted": accepted, "checks": json.loads(json.dumps(checks, default=str))}


# -- render and encode ---------------------------------------------------------------------------------------------
def matte_materials():
    """Every blockout material to clay (rough, low specular), so a face lit from above keeps its identity colour
    instead of mirroring the ceiling. Emission is untouched."""
    n = 0
    for m in bpy.data.materials:
        if m.get(B.TAG) and m.node_tree:
            p = next((x for x in m.node_tree.nodes if x.type == "BSDF_PRINCIPLED"), None)
            if p is not None:
                p.inputs["Roughness"].default_value = MATTE_ROUGHNESS
                p.inputs["Specular IOR Level"].default_value = MATTE_SPECULAR
                n += 1
    return n


def pick_engine(sc, probe_dir):
    """Eevee (lit). The enum under-reports, so read it and try each Eevee id; probe-render one frame. Workbench only
    when Eevee cannot render headless here, with the reason. Returns (engine, warning or None)."""
    listed = [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    errors = []
    for cand in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            sc.render.engine = cand
        except TypeError as exc:
            errors.append(str(exc))
            continue
        try:
            sc.eevee.taa_render_samples = EEVEE_SAMPLES
            sc.eevee.use_raytracing = False  # the world ambient is the room's flat bounce; screen-space GI misses off-screen walls
            probe = Path(probe_dir) / "engine_probe.png"
            _still(sc, sc.frame_start, probe)
            import numpy as np  # bundled with Blender

            img = bpy.data.images.load(str(probe))
            px = np.empty(len(img.pixels), dtype=np.float32)
            img.pixels.foreach_get(px)
            bpy.data.images.remove(img)
            probe.unlink()
            if float(px.reshape(-1, 4)[:, :3].max()) <= 0.0:
                errors.append(f"{cand} rendered an all-black probe")
                continue
            return cand, None
        except Exception as exc:  # engine set but cannot render headless
            errors.append(f"{cand}: {exc!r}")
    sc.render.engine = "BLENDER_WORKBENCH"
    sh = sc.display.shading
    sh.light, sh.color_type, sh.show_shadows = "STUDIO", "MATERIAL", True
    return "BLENDER_WORKBENCH", f"Eevee unavailable headless (enum lists {listed}): {' | '.join(errors)}; rendered Workbench (unlit)"


def _image_settings(sc):
    s = sc.render.image_settings
    if hasattr(s, "media_type"):
        s.media_type = "IMAGE"  # 5.x: media type before file format
    s.file_format, s.color_mode, s.color_depth = "PNG", "RGB", "8"


def _still(sc, frame, path):
    _image_settings(sc)
    sc.frame_set(frame)
    sc.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def render_png_sequence(sc, out_dir, prefix="f_"):
    """Render the scene range through the bound cameras to <out_dir>/<prefix>####.png. Returns the files."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    _image_settings(sc)
    sc.render.filepath = str(out_dir / prefix)
    sc.frame_set(sc.frame_start)
    bpy.ops.render.render(animation=True)
    files = sorted(out_dir.glob(f"{prefix}[0-9][0-9][0-9][0-9].png"))
    expected = sc.frame_end - sc.frame_start + 1
    if len(files) != expected:
        raise RuntimeError(f"rendered {len(files)} frames, expected {expected}")
    return files


def _ffmpeg(args, cwd=None):
    subprocess.run(["ffmpeg", "-v", "error", "-y"] + [str(a) for a in args], check=True, cwd=str(cwd) if cwd else None)


def encode_mp4(png_dir, out_mp4, fps=FPS, audio=None, audio_offset=0.0, pattern="f_%04d.png", start_number=1):
    """PNG sequence -> H.264 MP4 (libx264 crf 12, yuv420p, faststart). No audio unless given (song muxed, cut short)."""
    args = ["-framerate", fps, "-start_number", start_number, "-i", Path(png_dir) / pattern]
    if audio:
        args += ["-ss", f"{audio_offset:.3f}", "-i", audio, "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "192k", "-shortest"]
    _ffmpeg(args + MP4_ARGS + [out_mp4])
    return Path(out_mp4)


def _txt(s):
    return s.replace("\\", "/").replace(":", " ").replace("'", "").replace(",", " ").replace("%", " pct")


def label_mp4(src, dst, shots, fps=FPS, audio=None, audio_offset=0.0):
    """Director's copy: shot id, size, move and span burnt in top left, timecode and frame top right; song muxed."""
    parts = []
    for s in shots:
        txt = _txt(f"{s['id']}  {s['size']}  {s['move']}  {s['start_s']:.3f}-{s['end_s']:.3f}s")
        parts.append(f"drawtext=fontfile={FONT}:text='{txt}':fontsize=26:fontcolor=white:box=1:boxcolor=black@0.55:boxborderw=8:"
                     f"x=20:y=16:enable='gte(t,{s['start_s']:.4f})*lt(t,{s['end_s']:.4f})'")
    parts.append(f"drawtext=fontfile={FONT}:text='%{{pts\\:hms}}  f%{{eif\\:n+1\\:d}}':fontsize=26:fontcolor=white:box=1:"
                 f"boxcolor=black@0.55:boxborderw=8:x=w-tw-20:y=16")
    args = ["-i", Path(src).resolve()]
    if audio:
        args += ["-ss", f"{audio_offset:.3f}", "-i", Path(audio).resolve(), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "192k", "-shortest"]
    _ffmpeg(args + ["-vf", ",".join(parts)] + MP4_ARGS + [Path(dst).resolve()], cwd=FONT_DIR)
    return Path(dst)


def still_frames(shots, fps=FPS):
    """(name, frame, label) for the stills: first, middle and last frame of every shot, then every registered event
    (a light change on its frame, a move on its last frame), so the director sees each event landed."""
    out = []
    for s in shots:
        for pos, f in (("first", s["start"]), ("mid", (s["start"] + s["end"]) // 2), ("last", s["end"])):
            out.append((f"{s['id']}_{pos}_f{f:04d}", f, f"{s['id']} {pos} f{f} {time_at(f, fps):.3f}s"))
    by_frame = {}
    glitches = {g["frames"][0]: g for g in strobe_glitches()}
    for e in events():
        if e["kind"] == "glitch" and e["frame"] in glitches:  # every strobe frame and the lock frame
            g = glitches[e["frame"]]
            for f in range(g["frames"][0], g["frames"][1] + 2):
                state, shift = strobe_state(g, f)
                who = g[state][0][4:] if g[state][0].startswith("FIG_") else g[state][0]
                word = ("lock " if f > g["frames"][1] else "strobe ") + who + (f" jolt {shift:+.0%}" if shift else "")
                by_frame.setdefault(f, [])
                if word not in by_frame[f]:
                    by_frame[f].append(word)
            continue
        f = e["frame"] if e["kind"] == "light" or e["end"] is None else e["end"]
        word = e["text"].split(":")[0] if e["kind"] == "light" else e["text"].split(";")[0]
        by_frame.setdefault(f, [])
        if word not in by_frame[f]:
            by_frame[f].append(word)
    for i, f in enumerate(sorted(by_frame), 1):
        out.append((f"event{i:02d}_f{f:04d}", f, f"event f{f} {time_at(f, fps):.3f}s {' + '.join(by_frame[f])[:36]}"))
    return out


def stills_and_contact(png_files, shots, stills_dir, contact_png, fps=FPS):
    """Copy the stills (still_frames) out of the render and tile them, 3 per row, labelled: one row per shot, then
    the events."""
    stills_dir = Path(stills_dir)
    stills_dir.mkdir(parents=True, exist_ok=True)
    by_frame = {int(p.stem.split("_")[-1]): p for p in png_files}
    out, tmp = [], Path(tempfile.mkdtemp(prefix="blk_contact_"))
    try:
        frames = still_frames(shots, fps)
        for i, (name, f, label) in enumerate(frames, 1):
            dst = stills_dir / f"{name}.png"
            shutil.copyfile(by_frame[f], dst)
            out.append(str(dst))
            _ffmpeg(["-i", dst.resolve(), "-vf", f"scale=640:-2,drawtext=fontfile={FONT}:text='{_txt(label)}':fontsize=22:"
                     f"fontcolor=white:box=1:boxcolor=black@0.6:boxborderw=6:x=10:y=10", (tmp / f"c_{i:03d}.png").resolve()], cwd=FONT_DIR)
        rows = math.ceil(len(frames) / 3)
        _ffmpeg(["-framerate", 1, "-i", tmp / "c_%03d.png", "-vf", f"tile=3x{rows}:padding=4:color=white", "-frames:v", 1, contact_png])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


FIGOFF_TEXT = "BLK_figures_off"  # per shot, the figure roots hidden from the guide (director's staging rule 2026-11-08)


def figures_off():
    txt = bpy.data.texts.get(FIGOFF_TEXT)
    body = txt.as_string().strip() if txt else ""
    return json.loads(body) if body else {}


def apply_figures_off(shots, spec):
    """Hide figure blocks from the guide render per shot (director 2026-11-08: the blocks stay only where staging must
    be explicit; a solo dance breathes without one). spec: {shot_id: ["*"] | [cast or FIG_ names]} from set.json
    `figures_off`. The figures keep their keys and places: the audits still judge them, the sheet still states where
    they go, and the prompt places them in words; only the render hides them, by hide_render/hide_viewport keys on the
    shot's frames. Returns {shot_id: [FIG_ roots]}. Refuses a figure that already carries visibility keys (a swap or
    POV prop): its show_only spans own it."""
    sc = bpy.context.scene
    by_id = {s["id"]: s for s in shots}
    roots = [o for o in sc.objects if o.name.startswith("FIG_") and o.get("figure")]
    out = {}
    for sid, names in (spec or {}).items():
        if sid not in by_id:
            raise ValueError(f"figures_off: {sid} is not a shot of this plan")
        s = by_id[sid]
        want = roots if "*" in names else [o for o in roots if o.name in {n if n.startswith("FIG_") else f"FIG_{n}" for n in names}]
        missing = {n if n.startswith("FIG_") else f"FIG_{n}" for n in names} - {o.name for o in roots} - {"FIG_*"}
        if missing and "*" not in names:
            raise ValueError(f"figures_off {sid}: no figure {sorted(missing)}; figures: {sorted(o.name for o in roots)}")
        for r in want:
            objs = [r] + [c for c in r.children_recursive if c.type == "MESH"]
            for o in objs:
                if any(fc.data_path in ("hide_render", "hide_viewport") for fc in B.fcurves(o)):
                    raise ValueError(f"figures_off {sid}: {o.name} already carries visibility keys (a swap or POV prop)")
            out.setdefault(sid, []).append(r.name)
    # key after the check, so a refusal leaves nothing half-keyed. The hidden frames are gathered per figure and merged
    # into spans across adjacent shots first: keying shot by shot put a "shown" key one frame before each shot, which
    # landed on the last frame of the previous shot when both hid the figure (a one-frame blip of Zephyros and Fury
    # before their match cuts, director 2026-11-09), and at frame_start re-keyed a first shot's hide away.
    spans = {}
    for sid, names in out.items():
        s = by_id[sid]
        for rn in names:
            spans.setdefault(rn, []).append((s["start"], s["end"]))
    for rn, lst in spans.items():
        lst.sort()
        merged = []
        for a, b in lst:
            if merged and a <= merged[-1][1] + 1:
                merged[-1] = (merged[-1][0], max(merged[-1][1], b))
            else:
                merged.append((a, b))
        r = bpy.data.objects[rn]
        for o in [r] + [c for c in r.children_recursive if c.type == "MESH"]:
            for a, b in merged:
                for f, hidden in ((a - 1, False), (a, True), (b + 1, False)):
                    if f > sc.frame_end + PAD:
                        continue
                    o.hide_render = hidden   # render only: a keyed hide_viewport drops the object out of the depsgraph
                    o.keyframe_insert("hide_render", frame=f)
            o.hide_render = False
            o["blk_figoff"] = True   # _hidden() ignores this hide: the figure is placed, only not drawn
    txt = bpy.data.texts.get(FIGOFF_TEXT) or bpy.data.texts.new(FIGOFF_TEXT)
    txt.clear()
    txt.write(json.dumps(out, indent=1))
    sc.frame_set(sc.frame_start)
    return out


def env_targets(sc=None):
    """What the environment pass hides: every FIG_ object and everything parented under a figure (held props),
    plus the POV character's held prop (PRP_pov_*)."""
    sc = sc or bpy.context.scene

    def under_fig(o):
        while o is not None:
            if o.name.startswith("FIG_"):
                return True
            o = o.parent
        return False

    # a camera mounted on a figure (riding the dragon) stays: it is the shot, not part of the figure
    return [o for o in sc.objects if (under_fig(o) and o.type != "CAMERA") or o.name.startswith("PRP_pov") or o.get("pov")]


def render_env_pass(sc, out, ver, fps=FPS, keep_png=False):
    """The same cameras, timing and keyed light with every figure and POV prop hidden -> guide_env_vNNN.mp4. Keyed
    visibility (POV props) is muted for the pass and restored after it."""
    saved = []
    for o in env_targets(sc):
        muted = [fc for fc in B.fcurves(o) if fc.data_path in ("hide_render", "hide_viewport") and not fc.mute]
        for fc in muted:
            fc.mute = True
        saved.append((o, o.hide_render, muted))
        o.hide_render = True
    try:
        png_dir = Path(out) / f"png_env_{ver}"
        render_png_sequence(sc, png_dir)
        mp4 = encode_mp4(png_dir, Path(out) / f"guide_env_{ver}.mp4", fps)
        if not keep_png:
            shutil.rmtree(png_dir)
    finally:
        for o, hidden, muted in saved:
            for fc in muted:
                fc.mute = False
            o.hide_render = hidden
        sc.frame_set(sc.frame_start)
    return mp4, len(saved)


def review_site(out, kind, version, **kw):
    """The director's review site for one delivered version (<out>/review/); prints its path and serve command.
    Returns the site folder, or None when it failed to build (reported, never fatal to the delivery)."""
    rs = str(HERE.parent / "film_production" / "review_site")
    if rs not in sys.path:
        sys.path.insert(0, rs)
    sys.modules.pop("build_site", None)  # Blender keeps one Python: drop a copy an earlier run left
    import build_site

    return build_site.deliver_hook(out, kind=kind, version=version, **kw)


def next_version(out_dir):
    """v### one past the last delivered guide clip in out_dir (a refused run does not use a version up)."""
    nums = [int(m.group(1)) for p in Path(out_dir).glob("guide_v*.mp4") if (m := re.fullmatch(r"guide_v(\d{3})\.mp4", p.name))]
    return f"v{(max(nums) + 1 if nums else 1):03d}"


def deliver(out_dir, shots, qc, song=None, song_offset=0.0, force=False, text_only=(), keep_png=False, env_pass=True,
            project=None, sid=None, plan=None):
    """Audits -> audit_v###.json; refuse to render while problems are non-empty unless force. Then render lit to PNG,
    encode guide_v###.mp4 (the Seedance input: no audio, no burn-in) and guide_labeled_v###.mp4 (shot id + timecode,
    song muxed, for the director), copy stills (first/middle/last of every shot) + contact_v###.png, write
    cutlist_v###.json and handoff_v###.md, save blockout_v###.blend (scratch). env_pass (default on): also
    guide_env_v###.mp4 with every figure and POV prop hidden (same cameras, timing, light). Last, the director's review
    site for this version in <out>/review/ (scripts/film_production/review_site; project/sid enable its ledger notes,
    plan gives its beats checklist). Returns a summary dict."""
    import handoff_sheet  # beside this module; imported here to avoid a cycle

    t0 = time.time()
    # Absolute: Blender resolves a relative render filepath against the drive root, not the working directory, so a
    # relative --out rendered every frame (and the Eevee probe) somewhere else and the run fell back to Workbench.
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    sc = bpy.context.scene
    ver = next_version(out)
    matte_materials()
    audit = run_audits(shots, qc)
    audit.update({"version": ver, "forced": bool(force and audit["problems"]), "audit_seconds": round(time.time() - t0, 1)})
    audit_path = out / f"audit_{ver}.json"
    blend = out / f"blockout_{ver}.blend"
    blend.unlink(missing_ok=True)  # the refused attempt's scratch copy of this version; no .blend1 backup left behind
    bpy.ops.wm.save_as_mainfile(filepath=str(blend), copy=True)  # scratch: inspect a refusal live
    if audit["problems"] and not force:
        audit_path.write_text(json.dumps(audit, indent=1), encoding="utf-8")
        print(f"BLOCKOUT REFUSED {len(audit['problems'])} problems -> {audit_path}")
        for p in audit["problems"]:
            print("  PROBLEM", p)
        return {"version": ver, "rendered": False, "audit": str(audit_path), "problems": audit["problems"]}
    engine, warning = pick_engine(sc, out)
    audit.update({"engine": engine, "engine_warning": warning})
    audit_path.write_text(json.dumps(audit, indent=1), encoding="utf-8")
    t1 = time.time()
    png_dir = out / f"png_{ver}"
    files = render_png_sequence(sc, png_dir)
    render_s = time.time() - t1
    fps = sc.render.fps
    guide = encode_mp4(png_dir, out / f"guide_{ver}.mp4", fps)
    labeled = label_mp4(guide, out / f"guide_labeled_{ver}.mp4", shots, fps, audio=song, audio_offset=song_offset)
    env, env_hidden = render_env_pass(sc, out, ver, fps, keep_png) if env_pass else (None, 0)
    stills = stills_and_contact(files, shots, out / f"stills_{ver}", out / f"contact_{ver}.png", fps)
    if not keep_png:
        shutil.rmtree(png_dir)
    rows = B.cut_list()
    by_cam = {f"CAM_{s['id']}": s for s in shots}
    cut = {"fps": fps, "resolution": [sc.render.resolution_x, sc.render.resolution_y], "frames": [sc.frame_start, sc.frame_end],
           "guide": guide.name, "shots": [{"id": by_cam[r["camera"]]["id"], "camera": r["camera"], "frames": r["frames"],
                                           "start_s": r["start_s"], "end_s": r["end_s"], "duration_s": r["duration_s"],
                                           "lens_mm": r["lens_mm"]} for r in rows]}
    (out / f"cutlist_{ver}.json").write_text(json.dumps(cut, indent=1), encoding="utf-8")
    meta = {"version": ver, "guide": guide.name, "labeled": labeled.name, "stills_dir": f"stills_{ver}", "contact": f"contact_{ver}.png",
            "engine": engine, "engine_warning": warning, "text_only": list(text_only), "song": Path(song).name if song else None,
            "forced_problems": audit["problems"] if force else [], "accepted": audit.get("accepted", []),
            "env": env.name if env else None}
    sheet = out / f"handoff_{ver}.md"
    sheet.write_text(handoff_sheet.build(meta), encoding="utf-8")
    summary = {"version": ver, "rendered": True, "engine": engine, "engine_warning": warning, "guide": str(guide), "labeled": str(labeled),
               "handoff": str(sheet), "audit": str(audit_path), "stills": stills, "contact": str(out / f"contact_{ver}.png"),
               "env": str(env) if env else None, "env_hidden_objects": env_hidden,
               "problems": audit["problems"], "render_seconds": round(render_s, 1), "total_seconds": round(time.time() - t0, 1)}
    summary["review"] = review_site(out, "blockout", ver, project=project, sid=sid, plan=plan)
    print("BLOCKOUT DELIVERED " + json.dumps(summary))
    return summary
