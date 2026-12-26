"""Draft the pre-vis set from one location still (blender-previs step "Draft set from still").

  python scripts/film_production/draft_set.py --image <still> --elements "column,window,pedestal"
      --anchor "pedestal=1.1" --out <folder> [--max-per-element 24] [--threshold 0.5]
      [--server URL] [--wall auto|+y|none] [--keep-comfy]

ComfyUI runs the two models: MoGe-2 (camera intrinsics, metric point map, normals, validity mask) and SAM 3.1 (one
text detection per element, individual masks). This script does the geometry with numpy, OpenCV, scikit-image and
trimesh: the floor plane, the main wall plane, the room frame (Z up from the floor, the main wall at +Y facing -Y,
origin on the floor at the camera's x halfway between the camera and the wall, metres), the camera in that frame, and
one box per detected instance cast onto those planes, scaled so the anchor element's median height is the stated
metres. Research and decisions: pipelines/film/references/research/2026-11-01-set-from-still.md. Set contract:
pipelines/film/03-previs/references/previs-rules.md.

Writes into --out (rewritten in place on every run; ComfyUI outputs are cached under comfy/<image hash>/, one folder
per part keyed by graph version, model and SAM settings, so a re-run on the same still skips the GPU work and needs no
server; ComfyUI's own copies in its input/ and output/ are removed after the run unless --keep-comfy):
  set_draft.json   boxes + reference block (image, anchor, camera, kept = the inventory, simplified = [], lines).
                   It has NO marks, so it is not a valid set.json until the director adds them.
  moge/            depth.png, normals.png, mask.png, points.ply (room frame, scaled), intrinsics.json
  sam/             <element>_<k>.png (k = SAM's score order), boxes.json, counts.json
  overlay.png      the still with its line segments, the solved horizon, each detection's box and label, the anchor
  lines_still.png  RGBA, transparent except the line segments and the horizon (the match frame's lines panel)
Beside the still (the stable paths set_draft.json names): <stem>.lines.png (= lines_still.png) and, only when the still
carries an EXIF rotation that Blender would ignore, <stem>.upright.png.
  report.md        inventory, planes and residuals, camera, anchor scale, dropped detections, warnings, parameters
Exit codes: 0 draft delivered, 1 geometry not solved (report.md says why), 2 usage error, ComfyUI not answering, a
ComfyUI run failed or model weights missing, 3 unexpected crash.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shutil
import sys
import uuid
from pathlib import Path

import cv2
import numpy as np

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from film_production.core import base, settings  # noqa: E402
from film_production.local_comfy import Comfy, G, offered  # noqa: E402

MOGE_FILE = "moge_2_vitl_normal_fp16.safetensors"
MOGE_DOWNLOAD = (r"hf.exe download Comfy-Org/MoGe geometry_estimation/moge_2_vitl_normal_fp16.safetensors "
                 r"--local-dir <staging>   then move the file into models\geometry_estimation\ "
                 "(661,859,924 bytes, sha256 cb1a692d03235671e959e81360d7b4d9f44aefadb1f852d6ca6aa17799d5e31f)")
SAM_FILE = "sam3.1_multiplex_fp16.safetensors"
SAM_REFINE = 2                           # SAM3_Detect refine_iterations
GRAPH_VERSION = 2                        # bump when build_graph changes what a cached output means
SENSOR_W = 36.0                          # mm, the house horizontal sensor (previs_lib / bx_previs SENSOR_W)

KIND = {"column": "cyl", "candelabra": "cyl", "chandelier": "sphere"}        # every other element is a box
WALL_ELEMENTS = {"window", "door", "doorway", "arch"}                       # cast onto a wall plane
HANG_ELEMENTS = {"chandelier"}                                              # placed from MoGe points only
HELPERS = {"floor": 1, "wall": 8}        # extra SAM prompts that restrict the plane fits: name -> max detections

# Parameters (each one is listed in report.md)
FLOOR_NORMAL_DEG = 25.0      # a floor candidate's MoGe normal is within this of up
WALL_NORMAL_DOT = 0.25       # a wall candidate's normal has |n . up| under this (near-vertical surface)
TAU_FLOOR = 0.01             # floor inlier band: this x the median floor-candidate distance
TAU_WALL = 0.02              # wall line inlier band: this x the median wall-candidate distance
FLOOR_MIN_SHARE = 0.6        # the floor plane must hold this share of its candidates
FLOOR_BAND = 0.3             # without a SAM floor mask, floor candidates come from this bottom share of rows
WALL_MIN_SUPPORT = 0.05      # a wall line needs this share of the wall candidates (and >= 500 pixels)
WALL_REGION_MIN = 0.02       # SAM wall + wall-element masks are used only when they cover this share of the image
END_WALL_DEG = 60.0          # a second line at least this far off the main wall's direction is an end wall
CEILING_MIN = 0.02           # ceiling plane needs this share of the valid pixels
ERODE_PX = 2                 # masks are eroded this much before reading MoGe points
EDGE_SPAN = 0.04             # a pixel whose 3x3 depth span exceeds this fraction is a depth edge (no MoGe reading)
CONTACT = 0.15               # bottom-band MoGe height under this x camera height = standing on the floor
SUPPORT_SHARE = 0.3          # share of an element's base resting on another detection = stands on it
BASE_BAND = 0.05             # an element's base = its lowest rows, this share of its mask height (at least 3 px)
FOOT_VISIBLE = 0.5           # floor metrology needs this share of an element's pixel columns meeting the floor
SAME_OBJECT = 0.6            # this share of the smaller mask inside another detection = the same object
REFLECT_FLOOR_SHARE = 0.6    # share of a mask on the floor plane above which it is a floor reflection
REFLECT_BELOW = 0.1          # median MoGe height below -(this x camera height) = a reflection under the floor
SPREAD = 0.30                # instances of one element share the median dims unless their heights spread more
DRIFT = 0.10                 # height drift with distance above this share of the median = scale collapse warning
CUT_PX = 2                   # a mask within this of the frame edge is cut by the frame (that extent is a minimum)
LSD_MIN = 0.03               # keep line segments longer than this share of the width
PLY_STRIDE = 2               # points.ply keeps every second pixel in each direction
RANSAC_ITERS = 500
SEED = 0
WALL_T, FLOOR_T, WINDOW_DEPTH = 0.2, 0.02, 0.10   # metres after the anchor scale: wall, floor, wall-mounted depth
BOX_DEPTH_MIN = 0.2          # a box's guessed depth is at least this x its width
CAMERA_MARGIN = 0.5          # metres: the floor reaches this far past the camera on every side (camera inside the set)
WALL_SQUARE_DEG = 30.0       # an auto-picked main wall this far off the camera's view gets a --wall +y hint
OPEN_FAR_PCT = 98            # --wall none: the set's far edge sits at this percentile of the scene's depth along the view
NAME_RE = re.compile(r"^[a-z][a-z0-9 _-]*$")

C_LINES = (255, 255, 0)      # BGR cyan: line segments of the still
C_HORIZON = (0, 230, 255)    # BGR yellow: the solved horizon
C_BOX = (255, 0, 255)        # BGR magenta: kept detections
C_ANCHOR = (0, 255, 0)       # BGR green: the anchor instance
C_DROP = (60, 60, 230)       # BGR red: dropped detections


class Usage(Exception):
    """Exit 2: malformed argument, server down, ComfyUI run failed, weights missing."""


class Unsolved(Exception):
    """Exit 1: the geometry cannot be solved; report.md says why."""


# ----------------------------------------------------------------------------- arguments
def parse_elements(text):
    """--elements -> display names (each is SAM's prompt); their slugs (box names, cache folders) must differ."""
    names = [re.sub(r"\s+", " ", e.strip().lower()) for e in text.split(",") if e.strip()]
    if not names:
        raise Usage("--elements needs at least one name, e.g. \"column,window,pedestal\"")
    for n in names:
        if not NAME_RE.match(n) or len(n) > 24:
            raise Usage(f"--elements: '{n}' must be lowercase letters, digits, spaces, _ or - (at most 24 characters)")
        if slug(n) in HELPERS:
            raise Usage(f"--elements: '{n}' is solved as a plane, not detected as an element; leave it out")
    if len({slug(n) for n in names}) != len(names):
        raise Usage("--elements lists one name twice (spaces, - and _ count as the same)")
    return names


def parse_anchor(text, elements):
    m = re.match(r"^\s*([^=]+?)\s*=\s*([0-9.]+)\s*$", text or "")
    if not m:
        raise Usage("--anchor must be \"<element>=<metres>\", e.g. \"pedestal=1.1\"")
    name, val = m.group(1).lower(), m.group(2)
    try:
        metres = float(val)
    except ValueError:
        raise Usage(f"--anchor metres '{val}' is not a number") from None
    if not 0 < metres <= 100:
        raise Usage(f"--anchor metres must be over 0 and at most 100, got {metres}")
    match = [e for e in elements if slug(e) == slug(name)]
    if not match:
        raise Usage(f"--anchor element '{name}' is not in --elements ({', '.join(elements)})")
    return match[0], metres


def args(argv=None):
    ap = argparse.ArgumentParser(prog="draft_set.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("--image", required=True)
    ap.add_argument("--elements", required=True)
    ap.add_argument("--anchor", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-per-element", type=int, default=24)
    ap.add_argument("--threshold", type=float, default=0.5)
    ap.add_argument("--server", default=settings.comfy_url())
    ap.add_argument("--wall", default="auto", choices=("auto", "+y", "none"),
                    help="auto: the main wall is the fitted wall line with the most support; +y: the one the camera "
                         "faces most squarely; none: an open exterior (street, bridge, garden) with no facing wall")
    ap.add_argument("--keep-comfy", action="store_true", help="keep this run's files in ComfyUI's input/ and output/")
    a = ap.parse_args(argv)
    a.image = Path(a.image)
    if not a.image.is_file():
        raise Usage(f"--image {a.image}: no such file")
    a.elements = parse_elements(a.elements)
    a.anchor = parse_anchor(a.anchor, a.elements)
    if not 1 <= a.max_per_element <= 64:
        raise Usage("--max-per-element must be 1-64")
    if not 0 < a.threshold < 1:
        raise Usage("--threshold must be between 0 and 1")
    a.out = Path(a.out)
    return a


def slug(name):
    """An element's key for box names and cache folders: lowercase, runs of spaces, - and _ become one _."""
    return re.sub(r"[\s_\-]+", "_", name.strip().lower())


box_prefix = slug


def place_of(element):
    return "wall" if element in WALL_ELEMENTS else "hang" if element in HANG_ELEMENTS else "floor"


def read_still(path):
    """The still upright, as ComfyUI's LoadImage sees it -> (BGR uint8, rotated). OpenCV applies a JPEG's EXIF
    orientation like LoadImage's exif_transpose; rotated says the file carries one (Blender ignores it)."""
    from PIL import Image
    bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if bgr is None:
        raise Usage(f"--image {path}: OpenCV cannot read it")
    try:
        with Image.open(path) as im:
            rotated = im.getexif().get(0x0112, 1) not in (None, 1)
    except OSError:
        rotated = False
    return bgr, rotated


# ----------------------------------------------------------------------------- ComfyUI stage
class CacheMiss(Exception):
    """A cached part was made with other settings (graph version, model, prompt, threshold)."""


def image_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]


def sam_prompt(name, max_det):
    """The SAM text. Core keeps a single ':1' prompt literally (it tokenises the original text), so N == 1 goes bare."""
    return name if max_det == 1 else f"{name}:{max_det}"


def sam_key(name, max_det, threshold):
    return f"{slug(name)}_m{max_det}_t{threshold:g}_r{SAM_REFINE}_g{GRAPH_VERSION}"


def moge_key():
    return f"{Path(MOGE_FILE).stem}_g{GRAPH_VERSION}"


def cached(loader, d, *a):
    """A cache part -> its data, or None when it is absent, made with other settings, or damaged (then removed)."""
    if not (d / "done.json").is_file():
        return None
    try:
        return loader(d, *a)
    except Exception as e:  # noqa: BLE001  any damage is a miss: the part is recomputed
        print(f"comfy: cached {d.name} unusable ({type(e).__name__}: {str(e)[:160]}); recomputing")
        shutil.rmtree(d, ignore_errors=True)
        return None


def _num(text, what):
    try:
        return float(str(text).strip())
    except ValueError:
        raise ValueError(f"no {what} value in ComfyUI's answer (got {text!r})") from None


def _first_line(text):
    return (str(text).strip().splitlines() or [""])[0][:300]


def _failure(c, pid, graph, err, cache):
    """A failed ComfyUI job -> one plain line naming the node and its first error line; the full execution_error goes
    to <out>/comfy/error.json."""
    path = cache.parent / "error.json"
    try:
        status = c._get(f"/history/{pid}").get(pid, {}).get("status", {})
    except (OSError, ValueError):
        status = {}
    errs = [m[1] for m in status.get("messages", []) if m and m[0] == "execution_error"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(errs[-1] if errs else {"error": str(err)}, indent=1), encoding="utf-8")
    e = errs[-1] if errs else {}
    title = graph.get(str(e.get("node_id")), {}).get("_meta", {}).get("title", e.get("node_type", "unknown node"))
    return Usage(f"ComfyUI failed at '{title}': {_first_line(e.get('exception_message') or err)} (full error: {path})")


def clean_comfy(upload, tag):
    """Remove this run's files from ComfyUI's own input/ and output/, where its folder is known (the cache under --out keeps the results)."""
    home = settings.comfy_home()
    if home is None:
        return
    if upload:
        (home / "input" / upload).unlink(missing_ok=True)
    d = home / "output" / "fp_draft_set"
    shutil.rmtree(d / tag, ignore_errors=True)
    if d.is_dir() and not any(d.iterdir()):
        d.rmdir()


def comfy_stage(a, cache, size):
    """MoGe and SAM through the client, cached per still under cache = <out>/comfy/<image hash>/: one folder per
    part, keyed by the graph version, the model and (SAM) prompt, threshold and refine passes. A part made with other
    settings, or damaged, is recomputed; a complete cache needs no server. -> (moge, {prompt name: detections})."""
    W, H = size
    prompts = {**{e: a.max_per_element for e in a.elements}, **HELPERS}
    moge_dir = cache / moge_key()
    sam_dirs = {n: cache / "sam" / sam_key(n, m, a.threshold) for n, m in prompts.items()}
    moge = cached(load_moge, moge_dir, W, H)
    sam = {n: cached(load_sam, d, W, H, sam_prompt(n, prompts[n]), a.threshold) for n, d in sam_dirs.items()}
    need_sam = [n for n, v in sam.items() if v is None]
    if moge is not None and not need_sam:
        print(f"comfy: cached ({cache})")
        return moge, sam
    c = Comfy(a.server)
    if not c.alive():
        raise Usage(f"ComfyUI is not answering at {a.server} (start it, then re-run)")
    try:
        moge_opts = c._get("/object_info/LoadMoGeModel")["LoadMoGeModel"]["input"]["required"]["model_name"]
        ckpt_opts = c._get("/object_info/CheckpointLoaderSimple")["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"]
    except (KeyError, OSError, ValueError) as e:
        raise Usage(f"ComfyUI at {a.server} has no MoGe or checkpoint loader ({e}); core 0.38+ is needed") from None
    opts = lambda o: o[1].get("options", []) if len(o) > 1 and isinstance(o[1], dict) and "options" in o[1] else o[0]  # noqa: E731
    named = {"MoGe-2 Model": ("model_name", offered(opts(moge_opts), MOGE_FILE)), "SAM 3.1 Model": ("ckpt_name", offered(opts(ckpt_opts), SAM_FILE))}
    if moge is None and not named["MoGe-2 Model"][1]:
        raise Usage(f"MoGe weights {MOGE_FILE} are not in models/geometry_estimation/. Download:\n  {MOGE_DOWNLOAD}")
    if need_sam and not named["SAM 3.1 Model"][1]:
        raise Usage(f"SAM 3.1 weights {SAM_FILE} are not in models/checkpoints/ (Comfy-Org/sam3.1)")
    tag, upload = cache.name, None
    (cache.parent / "error.json").unlink(missing_ok=True)
    try:
        g, ids = build_graph("", tag, moge is None, {n: prompts[n] for n in need_sam}, a.threshold, size)
        for node in g.values():  # as this ComfyUI lists them
            if x := named.get(node["_meta"]["title"]):
                node["inputs"][x[0]] = x[1]
        try:
            upload = c.upload(a.image, name=f"fp__draftset__{tag}{a.image.suffix.lower()}")
            g[ids["still"]]["inputs"]["image"] = upload
            print(f"comfy: queue MoGe={'cached' if moge is not None else 'yes'} SAM={', '.join(need_sam) or 'cached'}")
            pid = c.queue(g)
        except (OSError, RuntimeError, KeyError, ValueError, base.UserError) as e:
            raise Usage(f"ComfyUI at {a.server} did not take the job: {_first_line(e)}") from None
        try:
            entry = c.wait(pid, timeout=1800, label="draft_set")
        except RuntimeError as e:
            raise _failure(c, pid, g, e, cache) from None
        except (TimeoutError, OSError) as e:
            raise Usage(f"ComfyUI at {a.server} stopped answering during the job: {_first_line(e)}") from None
        try:
            fetched = fetch_outputs(c, entry, ids, moge is None, need_sam, moge_dir, sam_dirs, prompts, a.threshold)
        except (OSError, KeyError, ValueError, IndexError) as e:
            raise Usage(f"ComfyUI's answer is incomplete: {_first_line(e)}") from None
    finally:
        if not a.keep_comfy:
            clean_comfy(upload, tag)
    try:
        if moge is None:
            moge = load_moge(moge_dir, W, H)
        for n in fetched:
            sam[n] = load_sam(sam_dirs[n], W, H, sam_prompt(n, prompts[n]), a.threshold)
    except (OSError, KeyError, ValueError, CacheMiss) as e:
        raise Usage(f"ComfyUI returned unreadable output: {_first_line(e)}") from None
    return moge, sam


def fetch_outputs(c, entry, ids, need_moge, need_sam, moge_dir, sam_dirs, prompts, threshold):
    """Copy the job's outputs into the cache and mark each part done. -> the SAM prompt names fetched."""
    outs = entry.get("outputs", {})

    def fetch(f, dest):
        try:
            c.fetch(f, dest)
        except OSError as e:
            raise ValueError(f"could not fetch {f.get('subfolder', '')}/{f.get('filename')} ({_first_line(e)})") from None

    if need_moge:
        shutil.rmtree(moge_dir, ignore_errors=True)
        moge_dir.mkdir(parents=True)
        glb = (outs.get(ids["glb"], {}).get("3d") or [None])[0]
        if not glb:
            raise ValueError("no point-map GLB from the Save Point Map node")
        fetch(glb, moge_dir / "points.glb")
        for key in ("mask", "normal", "depth"):
            f = Comfy.output_files(entry, ids[key])
            if not f:
                raise ValueError(f"no MoGe {key} image")
            fetch(f[0], moge_dir / f"{key}.png")
        fov = {k: _num(Comfy.output_text(entry, ids[k]), k) for k in ("fov_x", "fov_y", "focal_px")}
        (moge_dir / "done.json").write_text(json.dumps({"graph": GRAPH_VERSION, "model": MOGE_FILE, **fov}, indent=1),
                                            encoding="utf-8")
    for n in need_sam:
        d = sam_dirs[n]
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
        files = Comfy.output_files(entry, ids[f"sam_save_{n}"])[1:]     # file 0 is the blank pad mask
        for k, f in enumerate(files):
            fetch(f, d / f"mask_{k:03d}.png")
        boxes = json.loads(Comfy.output_text(entry, ids[f"sam_boxes_{n}"]) or "[[]]")
        boxes = boxes[0] if boxes and isinstance(boxes[0], list) else boxes
        if len(boxes) != len(files):
            raise ValueError(f"SAM '{n}': {len(boxes)} boxes but {len(files)} masks came back")
        (d / "done.json").write_text(json.dumps({"graph": GRAPH_VERSION, "model": SAM_FILE,
                                                 "prompt": sam_prompt(n, prompts[n]), "threshold": threshold,
                                                 "refine": SAM_REFINE, "boxes": boxes}, indent=1), encoding="utf-8")
    return list(need_sam)


def build_graph(upload, tag, moge, sam, threshold, size):
    """One API graph: MoGe-2 (point map as a full-grid GLB, mask, normals, depth preview, FOV) and one SAM 3.1 detect
    per prompt (masks saved in score order, boxes as text). SaveImage refuses an empty batch, so every element's masks
    are batched behind one blank still-sized mask (file 0, skipped on fetch); zero detections then save one file.
    size is the upright still's (width, height). -> (graph, {role: node id})."""
    g, ids = G(), {}
    pre = f"fp_draft_set/{tag}/{uuid.uuid4().hex[:8]}"    # a new folder per run: ComfyUI re-runs the save nodes
    # (an identical graph would replay its cached outputs, whose files clean_comfy removed after the last run)
    img = ids["still"] = g.add("LoadImage", "Load Still", image=upload)
    if moge:
        m = g.add("LoadMoGeModel", "MoGe-2 Model", model_name=MOGE_FILE)
        geo = g.add("MoGeInference", "Run MoGe", moge_model=g.out(m), image=g.out(img), resolution_level=9,
                    fov_x_degrees=0.0, batch_size=1, force_projection=True, apply_mask=False, refine_steps=0)
        mesh = g.add("MoGePointMapToMesh", "Point Map Grid", moge_geometry=g.out(geo), batch_index=0, decimation=1,
                     discontinuity_threshold=0.0, texture=False)
        ids["glb"] = g.add("SaveGLB", "Save Point Map", mesh=g.out(mesh), filename_prefix=f"{pre}/points")
        for key, mode in (("mask", "mask"), ("normal", "normal_opengl"), ("depth", "depth_colored")):
            r = g.add("MoGeRender", f"MoGe {key}", moge_geometry=g.out(geo), output=mode)
            ids[key] = g.add("SaveImage", f"Save MoGe {key}", images=g.out(r), filename_prefix=f"{pre}/moge_{key}")
        fx = g.add("MoGeGeometryToFOV", "FOV horizontal", moge_geometry=g.out(geo), axis="horizontal", unit="degrees")
        fy = g.add("MoGeGeometryToFOV", "FOV vertical", moge_geometry=g.out(geo), axis="vertical", unit="degrees")
        ids["fov_x"] = g.add("PreviewAny", "FOV x deg", source=g.out(fx, 0))
        ids["focal_px"] = g.add("PreviewAny", "Focal px", source=g.out(fx, 1))
        ids["fov_y"] = g.add("PreviewAny", "FOV y deg", source=g.out(fy, 0))
    if sam:
        s = g.add("CheckpointLoaderSimple", "SAM 3.1 Model", ckpt_name=SAM_FILE)
        pad = g.add("SolidMask", "Blank Pad Mask", value=0.0, width=int(size[0]), height=int(size[1]))
        for n, mx in sam.items():
            enc = g.add("CLIPTextEncode", f"Prompt {n}", clip=g.out(s, 1), text=sam_prompt(n, mx))
            det = g.add("SAM3_Detect", f"Detect {n}", model=g.out(s, 0), image=g.out(img), conditioning=g.out(enc),
                        threshold=float(threshold), refine_iterations=SAM_REFINE, individual_masks=True)
            bat = g.add("BatchMasksNode", f"Pad + Masks {n}", **{"masks.mask0": g.out(pad), "masks.mask1": g.out(det, 0)})
            mi = g.add("MaskToImage", f"Masks {n}", mask=g.out(bat))
            ids[f"sam_save_{n}"] = g.add("SaveImage", f"Save {n}", images=g.out(mi),
                                         filename_prefix=f"{pre}/sam_{slug(n)}")
            ids[f"sam_boxes_{n}"] = g.add("PreviewAny", f"Boxes {n}", source=g.out(det, 1))
    return g.nodes, ids


# ----------------------------------------------------------------------------- loading
def read_glb_positions(path):
    """POSITION and TEXCOORD_0 of the first primitive of a GLB (pygltflib; no node transform is written by SaveGLB)."""
    import pygltflib
    gl = pygltflib.GLTF2().load(str(path))
    blob = gl.binary_blob()
    prim = gl.meshes[0].primitives[0]

    def acc(i, comps):
        a = gl.accessors[i]
        bv = gl.bufferViews[a.bufferView]
        off = (bv.byteOffset or 0) + (a.byteOffset or 0)
        if bv.byteStride not in (None, 0, comps * 4) or a.componentType != 5126:
            raise ValueError(f"{path}: unexpected accessor layout (stride {bv.byteStride}, type {a.componentType})")
        return np.frombuffer(blob, np.float32, a.count * comps, off).reshape(a.count, comps)

    uv = prim.attributes.TEXCOORD_0
    return acc(prim.attributes.POSITION, 3), (acc(uv, 2) if uv is not None else None)


def load_moge(moge_dir, W, H):
    """A MoGe cache part -> dict(P (H,W,3) camera-frame points, OpenCV axes; normals (H,W,3); valid (H,W); edge;
    fx_n, fy_n, fov_x, fov_y, focal_px, model). CacheMiss when made by another graph version or model; ValueError when
    damaged."""
    meta = json.loads((moge_dir / "done.json").read_text(encoding="utf-8"))
    if meta.get("graph") != GRAPH_VERSION or meta.get("model") != MOGE_FILE:
        raise CacheMiss(f"made by graph {meta.get('graph')} / {meta.get('model')}, now {GRAPH_VERSION} / {MOGE_FILE}")
    V, uv = read_glb_positions(moge_dir / "points.glb")
    Pc = V.astype(np.float64) * np.array([1.0, -1.0, -1.0])      # glTF (x, -y, -z) back to OpenCV (x, y, z)
    P = np.full((H, W, 3), np.nan)
    if len(Pc) == H * W:
        P = Pc.reshape(H, W, 3)
    elif uv is not None:
        cols = np.clip(np.rint(uv[:, 0] * (W - 1)).astype(int), 0, W - 1)
        rows = np.clip(np.rint(uv[:, 1] * (H - 1)).astype(int), 0, H - 1)
        P[rows, cols] = Pc
    else:
        raise ValueError(f"points.glb holds {len(Pc)} vertices for a {W}x{H} still and no UVs")
    mask = cv2.imread(str(moge_dir / "mask.png"), cv2.IMREAD_GRAYSCALE)
    nrm = cv2.imread(str(moge_dir / "normal.png"), cv2.IMREAD_COLOR)
    if mask is None or nrm is None or mask.shape != (H, W) or nrm.shape[:2] != (H, W):
        raise ValueError(f"MoGe mask or normals missing or not {W}x{H}")
    n = (2 * nrm[..., ::-1].astype(np.float64) / 255.0 - 1) * np.array([1.0, -1.0, -1.0])   # normal_opengl -> OpenCV
    n /= np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-9)
    finite = np.isfinite(P).all(-1) & (P[..., 2] > 0)
    valid = (mask > 127) & finite
    fov_x, fov_y = _num(meta["fov_x"], "fov_x"), _num(meta["fov_y"], "fov_y")
    if not (0 < fov_x < 180 and 0 < fov_y < 180):
        raise ValueError(f"field of view out of range ({fov_x}, {fov_y})")
    return {"P": P, "normals": n, "valid": valid, "edge": depth_edges(P), "fov_x": fov_x, "fov_y": fov_y,
            "fx_n": 0.5 / math.tan(math.radians(fov_x) / 2), "fy_n": 0.5 / math.tan(math.radians(fov_y) / 2),
            "focal_px": _num(meta["focal_px"], "focal_px"), "model": meta["model"]}


def depth_edges(P):
    """Pixels whose 3x3 depth span exceeds EDGE_SPAN of their depth (MoGe readings there mix two surfaces)."""
    finite = np.isfinite(P).all(-1) & (P[..., 2] > 0)
    z = np.where(finite, P[..., 2], 0).astype(np.float32)
    span = cv2.dilate(z, np.ones((3, 3), np.uint8)) - cv2.erode(z, np.ones((3, 3), np.uint8))
    return span > EDGE_SPAN * np.maximum(z, 1e-6)


def load_sam(sam_dir, W, H, prompt, threshold):
    """A SAM cache part -> [{"k", "mask" (H,W) bool, "bbox" {x,y,width,height,score}}] in SAM's score order.
    CacheMiss when made with another graph version, model, prompt, threshold or refine passes; ValueError when
    damaged."""
    meta = json.loads((sam_dir / "done.json").read_text(encoding="utf-8"))
    want = {"graph": GRAPH_VERSION, "model": SAM_FILE, "prompt": prompt, "threshold": threshold, "refine": SAM_REFINE}
    got = {k: meta.get(k) for k in want}
    if got != want:
        raise CacheMiss(f"made with {got}, now {want}")
    out = []
    for k, b in enumerate(meta["boxes"]):
        m = cv2.imread(str(sam_dir / f"mask_{k:03d}.png"), cv2.IMREAD_GRAYSCALE)
        if m is None or m.shape != (H, W):
            raise ValueError(f"{sam_dir.name}: mask {k} missing or not {W}x{H}")
        out.append({"k": k, "mask": m > 127, "bbox": b})
    return out


# ----------------------------------------------------------------------------- geometry (camera frame: OpenCV axes)
def pixel_rays(us, vs, W, H, fx_n, fy_n):
    """Rays (z = 1) through continuous pixel-index coordinates (u = column, v = row; pixel centres are integers)."""
    us, vs = np.asarray(us, float), np.asarray(vs, float)
    return np.stack([((us + 0.5) / W - 0.5) / fx_n, ((vs + 0.5) / H - 0.5) / fy_n, np.ones_like(us)], axis=-1)


def k_matrix(W, H, fx_n, fy_n):
    """Pixel-index intrinsics: u = fx X/Z + cx with cx = W/2 - 0.5 (so pixel centres are integers)."""
    return np.array([[fx_n * W, 0, W / 2 - 0.5], [0, fy_n * H, H / 2 - 0.5], [0, 0, 1.0]])


def cast(rays, n, d):
    """Ray (from the camera) hits on the plane n.p + d = 0 -> (points, ok); ok = the hit is in front of the camera."""
    den = rays @ n
    with np.errstate(divide="ignore", invalid="ignore"):
        t = -d / den
    ok = np.isfinite(t) & (t > 0)
    return rays * np.where(ok, t, np.nan)[..., None], ok


def ransac_plane(P, tau, iters=RANSAC_ITERS, seed=SEED, max_pts=200_000):
    """-> (n, d, inliers) for the plane n.p + d = 0 with the most points within tau, refit by least squares on its
    inliers (trimesh.points.plane_fit). None when there are under 3 points."""
    import trimesh
    P = np.asarray(P, float)
    if len(P) < 3:
        return None
    rng = np.random.default_rng(seed)
    S = P[rng.choice(len(P), max_pts, replace=False)] if len(P) > max_pts else P
    best = (-1, None, None)
    for _ in range(iters):
        a, b, c = S[rng.choice(len(S), 3, replace=False)]
        n = np.cross(b - a, c - a)
        ln = np.linalg.norm(n)
        if ln < 1e-12:
            continue
        n /= ln
        cnt = int(np.count_nonzero(np.abs(S @ n - n @ a) < tau))
        if cnt > best[0]:
            best = (cnt, n, -n @ a)
    if best[1] is None:
        return None
    n, d = best[1], best[2]
    for _ in range(2):
        inl = np.abs(P @ n + d) < tau
        if inl.sum() < 3:
            break
        c0, n2 = trimesh.points.plane_fit(P[inl])
        n = n2 / np.linalg.norm(n2)
        d = -n @ c0
    return n, d, np.abs(P @ n + d) < tau


def fit_floor(P, normals, valid, region):
    """The floor plane in the camera frame. Candidates: valid pixels in `region` whose normal is within FLOOR_NORMAL_DEG
    of up (first pass: camera up, -y; second pass: the first fit's normal). -> dict(n (up, toward the camera side), d
    (= camera height h0), tau, cand, inliers (over cand), share, rms) or raises Unsolved."""
    up = np.array([0.0, -1.0, 0.0])
    cos_t = math.cos(math.radians(FLOOR_NORMAL_DEG))
    fit = None
    for _ in range(2):
        cand = valid & region & ((normals @ up) >= cos_t)
        if cand.sum() < 500:
            raise Unsolved(f"floor: only {int(cand.sum())} candidate pixels (valid, facing up) in the floor region; "
                           "no floor plane")
        Pc = P[cand]
        tau = TAU_FLOOR * float(np.median(np.linalg.norm(Pc, axis=1)))
        r = ransac_plane(Pc, tau)
        if r is None:
            raise Unsolved("floor: RANSAC found no plane")
        n, d, inl = r
        if d < 0:
            n, d = -n, -d
        fit = {"n": n, "d": float(d), "tau": tau, "cand": cand, "inliers": inl}
        up = n
    share = float(fit["inliers"].mean())
    fit["share"] = share
    res = (P[fit["cand"]] @ fit["n"] + fit["d"])[fit["inliers"]]
    fit["rms"] = float(np.sqrt(np.mean(res ** 2)))
    if share < FLOOR_MIN_SHARE:
        raise Unsolved(f"floor: the best plane holds {share:.0%} of its {int(fit['cand'].sum())} candidates (needs "
                       f"{FLOOR_MIN_SHARE:.0%}); the floor is not one plane in MoGe's point map")
    if fit["d"] <= 0:
        raise Unsolved("floor: the camera is not above the fitted floor plane")
    return fit


def floor_basis(n):
    """Two orthonormal in-plane directions e1, e2 for the plane with normal n."""
    a = np.array([1.0, 0, 0]) if abs(n[0]) < 0.9 else np.array([0, 0, 1.0])
    e1 = np.cross(n, a)
    e1 /= np.linalg.norm(e1)
    return e1, np.cross(n, e1)


def fit_wall_lines(q2, tau, max_lines=3, seed=SEED):
    """Sequential RANSAC lines on wall points projected onto the floor (2-D). -> [{"origin", "dir", "support",
    "rms", "idx" (indices into q2)}] in the order found (largest support first)."""
    from skimage.measure import LineModelND, ransac
    rest = np.arange(len(q2))
    lines = []
    min_sup = max(500, int(WALL_MIN_SUPPORT * len(q2)))
    for _ in range(max_lines):
        if len(rest) < min_sup:
            break
        model, inl = ransac(q2[rest], LineModelND, min_samples=2, residual_threshold=tau, max_trials=1000, rng=seed)
        if model is None or inl is None or inl.sum() < min_sup:
            break
        idx = rest[inl]
        m2 = LineModelND()
        m2.estimate(q2[idx])
        res = m2.residuals(q2[idx])
        origin, direction = np.asarray(m2.params[0], float), np.asarray(m2.params[1], float)
        lines.append({"origin": origin, "dir": direction / np.linalg.norm(direction), "support": int(len(idx)),
                      "rms": float(np.sqrt(np.mean(res ** 2))), "idx": idx})
        rest = rest[~inl]
    return lines


def foot_2d(line, p=(0.0, 0.0)):
    """The foot of the perpendicular from p onto the line."""
    p = np.asarray(p, float)
    return line["origin"] + ((p - line["origin"]) @ line["dir"]) * line["dir"]


def pick_main_wall(lines, fwd2, mode="auto"):
    """The main wall among the fitted lines: only lines in front of the camera (the foot of the perpendicular from the
    camera's ground point lies ahead); auto = the largest support, +y = the line the camera faces most squarely.
    -> index or None."""
    ahead = []
    for i, ln in enumerate(lines):
        f = foot_2d(ln)
        dist = np.linalg.norm(f)
        if dist < 1e-6:
            continue
        facing = float((f / dist) @ fwd2)
        if facing > 0:
            ahead.append((i, facing, ln["support"]))
    if not ahead:
        return None
    key = (lambda t: t[2]) if mode == "auto" else (lambda t: t[1])
    return max(ahead, key=key)[0]


def room_frame(n, d, wall_origin3, wall_dir3):
    """The room frame from the floor (n.p + d = 0, n up) and the main wall's foot line on it (camera frame).
    Z = n; Y = from the camera's ground point toward the wall, perpendicular to it; X = Y x Z. Origin = the floor point
    at the camera's x, halfway between the camera's ground point and the wall. -> (R rows X;Y;Z, O, D)."""
    c0 = -d * n                                     # the camera's ground point
    u = wall_dir3 - (wall_dir3 @ n) * n
    u /= np.linalg.norm(u)
    f = wall_origin3 + ((c0 - wall_origin3) @ u) * u
    v = f - c0
    v -= (v @ n) * n
    D = float(np.linalg.norm(v))
    Y = v / D
    X = np.cross(Y, n)
    R = np.vstack([X, Y, n])
    return R, c0 + Y * D / 2, D


def to_room(P, R, O):
    return (np.asarray(P) - O) @ R.T


def camera_pose(R, O, aim_dist):
    """-> loc, aim (aim_dist along the optical axis), forward, roll/pitch/yaw in degrees, in the room frame."""
    loc = -R @ O
    fwd = R @ np.array([0.0, 0, 1])
    xr = R @ np.array([1.0, 0, 0])
    return {"loc": loc, "aim": loc + fwd * aim_dist, "forward": fwd,
            "roll_deg": math.degrees(math.asin(np.clip(xr[2], -1, 1))),
            "pitch_deg": math.degrees(math.asin(np.clip(fwd[2], -1, 1))),
            "yaw_deg": math.degrees(math.atan2(fwd[0], fwd[1]))}


def lens_mm(fx_n):
    """Focal length on the house 36 mm horizontal sensor: lens / 36 = fx_px / W = fx_n."""
    return SENSOR_W * fx_n


def horizon_line(K, n):
    """The floor's vanishing line in pixel-index coordinates: (a, b, c) with a u + b v + c = 0."""
    return np.linalg.inv(K).T @ n


def vertical_plane(R, O, y0):
    """The room plane y = y0 (wall-parallel), as (n, d) in the camera frame."""
    Y = R[1]
    return Y, -(Y @ O + y0)


def mask_edges(mask):
    """Per row: leftmost and rightmost mask pixel; per column: top and bottom. -> dict of (index, value) arrays."""
    H, W = mask.shape
    rows = np.nonzero(mask.any(1))[0]
    cols = np.nonzero(mask.any(0))[0]
    left = mask[rows].argmax(1)
    right = W - 1 - mask[rows, ::-1].argmax(1)
    top = mask[:, cols].argmax(0)
    bottom = H - 1 - mask[::-1, cols].argmax(0)
    return {"rows": rows, "left": left, "right": right, "cols": cols, "top": top, "bottom": bottom}


def extents_on_plane(edges, cam, n, d, R, O):
    """Cast the mask's silhouette edges (pixel borders) onto the plane -> robust room extents x_lo, x_hi (5th / 95th
    percentile of the row ends) and z_lo, z_hi (5th / 95th of the column ends), or None if the rays miss."""
    W, H, fx, fy = cam
    e = edges
    xl = cast(pixel_rays(e["left"] - 0.5, e["rows"], W, H, fx, fy), n, d)[0]
    xr = cast(pixel_rays(e["right"] + 0.5, e["rows"], W, H, fx, fy), n, d)[0]
    zt = cast(pixel_rays(e["cols"], e["top"] - 0.5, W, H, fx, fy), n, d)[0]
    zb = cast(pixel_rays(e["cols"], e["bottom"] + 0.5, W, H, fx, fy), n, d)[0]
    xl, xr, zt, zb = (to_room(p, R, O) for p in (xl, xr, zt, zb))
    vals = [xl[:, 0], xr[:, 0], zt[:, 2], zb[:, 2]]
    if any(not np.isfinite(v).any() for v in vals):
        return None
    xl, xr, zt, zb = (v[np.isfinite(v)] for v in vals)
    return {"x_lo": float(np.percentile(xl, 5)), "x_hi": float(np.percentile(xr, 95)),
            "z_lo": float(np.percentile(zb, 5)), "z_hi": float(np.percentile(zt, 95))}


def measure_floor_standing(mask, cam, floor, R, O, hgt, contact_h, edge):
    """Single-view metrology from the floor and the camera. The contact columns are the mask's pixel columns whose
    bottom touches the floor: MoGe height 2 px inside the mask under contact_h, and the bottom pixel on no depth edge.
    The edge test drops the columns at a silhouette's ends that show only part of a slanted side edge: their lowest
    pixel sits above the floor against the background, and cast onto the floor at a grazing angle it would land far
    behind the object. Each contact column's bottom edge cast
    onto the floor is a footprint point: x from the outer edges of the outermost contact columns, y_front / y_back from
    the nearest / farthest footprint points (y_back - y_front is the depth seen on the floor when a side face shows).
    Each contact column's top edge meets the vertical line through its footprint point at a height; z_hi is the median.
    -> (dict(y_front, y_back, x_lo, x_hi, z_lo = 0, z_hi) or None, share of columns meeting the floor). None when
    under FOOT_VISIBLE of the columns meet the floor (the base is hidden, e.g. behind floor candles: the outermost
    visible contacts are then not the object's ends) or the result is degenerate."""
    W, H, fx, fy = cam
    e = mask_edges(mask)
    probe = np.maximum(e["bottom"] - 2, e["top"])
    touch = (np.abs(hgt[probe, e["cols"]]) < contact_h) & ~edge[e["bottom"], e["cols"]]
    share = float(touch.mean())
    if share < FOOT_VISIBLE or touch.sum() < 2:
        return None, share
    cols, bottom, top = e["cols"][touch], e["bottom"][touch], e["top"][touch]
    foot = to_room(cast(pixel_rays(cols, bottom + 0.5, W, H, fx, fy), floor["n"], floor["d"])[0], R, O)
    ok = np.isfinite(foot).all(1)
    if ok.sum() < 2:
        return None, share
    cols, bottom, top, foot = cols[ok], bottom[ok], top[ok], foot[ok]
    xl = to_room(cast(pixel_rays(cols[0] - 0.5, bottom[0] + 0.5, W, H, fx, fy), floor["n"], floor["d"])[0], R, O)
    xr = to_room(cast(pixel_rays(cols[-1] + 0.5, bottom[-1] + 0.5, W, H, fx, fy), floor["n"], floor["d"])[0], R, O)
    c = -R @ O                                          # the camera in the room
    d = pixel_rays(cols, top - 0.5, W, H, fx, fy) @ R.T
    t = ((foot[:, :2] - c[:2]) * d[:, :2]).sum(1) / (d[:, :2] ** 2).sum(1)
    z_top = c[2] + t * d[:, 2]
    if not (np.isfinite(xl).all() and np.isfinite(xr).all()):
        return None, share
    m = {"y_front": float(foot[:, 1].min()), "y_back": float(foot[:, 1].max()), "x_lo": float(xl[0]),
         "x_hi": float(xr[0]), "z_lo": 0.0, "z_hi": float(np.median(z_top))}
    return (m if m["x_hi"] > m["x_lo"] and m["z_hi"] > 0 else None), share


def measure_on_plane(mask, cam, y0, R, O):
    """An instance cast onto the wall-parallel plane y = y0 (a wall, or the plane through a supporting element)."""
    return extents_on_plane(mask_edges(mask), cam, *vertical_plane(R, O, y0), R, O)


def instance_box(kind, ext, y_front=None, y_centre=None, depth=None):
    """Room-frame bottom-centre box from measured extents. Depth: width for cyl and sphere, else the given depth."""
    w = ext["x_hi"] - ext["x_lo"]
    h = ext["z_hi"] - ext["z_lo"]
    dep = w if kind in ("cyl", "sphere") else depth
    yc = y_centre if y_centre is not None else y_front + dep / 2
    return {"dims": [w, dep, h], "loc": [(ext["x_lo"] + ext["x_hi"]) / 2, yc, ext["z_lo"]]}


def share_dims(heights, distances, cut):
    """Shared dims for repeats of one element: the median over uncut instances (all when every one is cut); a
    distance drift over DRIFT of the median (scale collapse) takes the nearest 3 uncut instead. -> (index list used,
    drift share or None, spread share)."""
    heights, distances, cut = map(np.asarray, (heights, distances, cut))
    idx = np.nonzero(~cut)[0] if (~cut).any() else np.arange(len(heights))
    med = float(np.median(heights[idx]))
    spread = float((heights[idx].max() - heights[idx].min()) / med) if med > 0 and len(idx) > 1 else 0.0
    drift = None
    if len(idx) >= 3 and np.ptp(distances[idx]) > 0:
        slope = np.polyfit(distances[idx], heights[idx], 1)[0]
        drift = float(abs(slope) * np.ptp(distances[idx]) / med) if med > 0 else None
        if drift is not None and drift > DRIFT:
            idx = idx[np.argsort(distances[idx])[:3]]
    return idx, drift, spread


# ----------------------------------------------------------------------------- the solve
def solve(moge, sam, elements, anchor, wall_mode, max_det=None, res=None):
    """Everything after the models, filling `res` as each part solves (so a failure still reports the planes it
    found) -> res for the writers. Raises Unsolved with the reason."""
    P, normals, valid, edge = moge["P"], moge["normals"], moge["valid"], moge["edge"]
    H, W = valid.shape
    cam = (W, H, moge["fx_n"], moge["fy_n"])
    warnings, dropped = [], []
    res = {} if res is None else res
    res.update(warnings=warnings, dropped=dropped, W=W, H=H)
    union = lambda dets: np.any([d["mask"] for d in dets], axis=0) if dets else np.zeros((H, W), bool)  # noqa: E731
    floor_sam = union(sam.get("floor", []))
    if floor_sam.sum() > 0.01 * H * W:
        region, res["floor_region"] = floor_sam, "SAM floor mask"
    else:
        region = np.zeros((H, W), bool)
        region[int((1 - FLOOR_BAND) * H):] = True
        res["floor_region"] = f"bottom {FLOOR_BAND:.0%} of the rows (SAM found no floor)"
    floor = fit_floor(P, normals, valid, region)
    res["floor"] = floor
    n, d = floor["n"], floor["d"]
    h0 = d
    hgt = P @ n + d                                         # MoGe height of every pixel above the floor plane
    floor_all = valid & (np.abs(hgt) < floor["tau"]) & ((normals @ n) >= math.cos(math.radians(FLOOR_NORMAL_DEG)))
    # main wall: near-vertical surfaces off the floor, minus the floor-standing and hanging elements in front of it
    objects = union([x for e in elements if place_of(e) != "wall" for x in sam.get(e, [])])
    wall_hint = union(sam.get("wall", []) + [x for e in elements if place_of(e) == "wall" for x in sam.get(e, [])])
    vertical = valid & ~edge & (np.abs(normals @ n) < WALL_NORMAL_DOT) & ~floor_all & ~objects
    if (wall_hint & vertical).sum() >= WALL_REGION_MIN * H * W:
        wcand, res["wall_region"] = vertical & wall_hint, "SAM wall + wall-element masks"
    else:
        wcand, res["wall_region"] = vertical, "every near-vertical pixel off the floor and the elements"
    open_still = wall_mode == "none"     # an exterior (street, bridge, garden): no wall faces the camera
    if wcand.sum() < 500 and not open_still:
        raise Unsolved(f"wall: only {int(wcand.sum())} near-vertical candidate pixels; no wall plane")
    e1, e2 = floor_basis(n)
    Pw = P[wcand]
    q2 = np.stack([Pw @ e1, Pw @ e2], 1)                    # the floor-plane coordinates (camera ground point = 0)
    tau_w = TAU_WALL * float(np.median(np.linalg.norm(Pw, axis=1))) if len(Pw) else 0.0
    lines = fit_wall_lines(q2, tau_w) if len(Pw) >= 500 else []
    fwd = np.array([0.0, 0, 1]) - n[2] * n
    fwd2 = np.array([fwd @ e1, fwd @ e2])
    fwd2 /= np.linalg.norm(fwd2)
    if open_still:
        # No main wall: the frame's +Y is the camera's view on the floor and the set ends at a virtual far line across
        # it, past nearly every visible point, so nothing in the still is dropped as "behind the wall". Fitted lines
        # that run along the view (street fronts, parapets) still become the side ("end") walls.
        pv = P[valid & ~edge]
        far = float(np.percentile(np.stack([pv @ e1, pv @ e2], 1) @ fwd2, OPEN_FAR_PCT))
        lines.insert(0, {"origin": fwd2 * far, "dir": np.array([-fwd2[1], fwd2[0]]), "support": 0, "rms": 0.0,
                         "idx": np.zeros(0, int), "virtual": True})
        mi = 0
    else:
        mi = pick_main_wall(lines, fwd2, wall_mode)
    if mi is None:
        raise Unsolved(f"wall: no wall line in front of the camera among {len(lines)} fitted lines "
                       f"({int(wcand.sum())} candidate pixels, band {tau_w:.3f} m)")
    main = lines[mi]
    o3 = main["origin"][0] * e1 + main["origin"][1] * e2 - d * n
    dir3 = main["dir"][0] * e1 + main["dir"][1] * e2
    R, O, D = room_frame(n, d, o3, dir3)
    res.update(R=R, O=O, D=D, h0=h0, lines=lines, main=mi, tau_w=tau_w, wall_cand=int(wcand.sum()), open=open_still)
    wall_face = D / 2
    # every other line: an end wall when it runs across the main wall, else a parallel line (not a wall)
    ends = []
    for i, ln in enumerate(lines):
        if i == mi:
            continue
        ang = math.degrees(math.acos(min(1.0, abs(float(ln["dir"] @ main["dir"])))))
        pts = to_room(Pw[ln["idx"]], R, O)
        if ang >= END_WALL_DEG:
            ends.append({"x": float(np.median(pts[:, 0])), "support": ln["support"], "rms": ln["rms"], "angle": ang})
        else:
            warnings.append(f"wall line {i + 1} runs parallel to the main wall ({ang:.0f} deg off, support "
                            f"{ln['support']} px, median y {np.median(pts[:, 1]):.2f} m); not used as a wall")
    res["end_walls"] = ends
    # ceiling: downward-facing points above the camera
    ceil_c = valid & ((normals @ -n) >= math.cos(math.radians(FLOOR_NORMAL_DEG))) & (hgt > h0)
    res["ceiling"] = None
    if ceil_c.sum() >= CEILING_MIN * valid.sum():
        r = ransac_plane(P[ceil_c], TAU_FLOOR * float(np.median(np.linalg.norm(P[ceil_c], axis=1))))
        if r is not None and r[2].mean() >= FLOOR_MIN_SHARE:
            res["ceiling"] = {"z": float(np.median(hgt[ceil_c][r[2]])), "support": int(r[2].sum())}
    # camera
    cy, cx = H // 2, W // 2
    win = valid[cy - H // 20:cy + H // 20, cx - W // 20:cx + W // 20]
    zc = P[cy - H // 20:cy + H // 20, cx - W // 20:cx + W // 20, 2][win]
    aim_dist = float(np.median(zc)) if len(zc) else D
    res["camera"] = camera_pose(R, O, aim_dist)
    res["lens"] = lens_mm(moge["fx_n"])
    if wall_mode == "auto" and abs(res["camera"]["yaw_deg"]) > WALL_SQUARE_DEG:
        warnings.append(f"the camera looks {abs(res['camera']['yaw_deg']):.0f} deg off square to the main wall auto "
                        "picked (the one with the most support); if the still's subject is another wall, re-run with "
                        "--wall +y (the wall the camera faces most squarely)")
    if abs(res["camera"]["roll_deg"]) > 1:
        warnings.append(f"camera roll {res['camera']['roll_deg']:.1f} deg: set.json has no roll, so the match frame "
                        "will sit tilted against the still by that much")
    # instances
    kernel = np.ones((2 * ERODE_PX + 1, 2 * ERODE_PX + 1), np.uint8)
    Proom = to_room(P.reshape(-1, 3), R, O).reshape(H, W, 3)
    res["Proom"] = Proom
    inst = []
    for e in elements:
        for det in sam.get(e, []):
            m = det["mask"]
            if not m.any():
                dropped.append({"element": e, "k": det["k"], "why": "empty mask"})
                continue
            core = cv2.erode(m.astype(np.uint8), kernel).astype(bool) & valid & ~edge
            if core.sum() < 20:
                core = m & valid
            cut = bool(m[:CUT_PX].any() or m[-CUT_PX:].any() or m[:, :CUT_PX].any() or m[:, -CUT_PX:].any())
            inst.append({"element": e, "k": det["k"], "mask": m, "core": core, "bbox": det["bbox"], "cut": cut,
                         "place": place_of(e), "kind": KIND.get(e, "box"), "flags": []})
    for e in elements:
        if max_det and len(sam.get(e, [])) >= max_det:
            warnings.append(f"{e}: {len(sam[e])} detections = the --max-per-element cap; there may be more in the still "
                            "(re-run with a higher cap)")
    inst = dedupe(inst, dropped)
    # reflections: painted on the floor plane, or MoGe puts them under it
    keep = []
    for it in inst:
        on_floor = float(floor_all[it["mask"]].mean())
        below = float(np.median(hgt[it["core"]])) if it["core"].any() else 0.0
        if it["place"] != "hang" and on_floor > REFLECT_FLOOR_SHARE:
            dropped.append({"element": it["element"], "k": it["k"], "why": f"{on_floor:.0%} of it lies on the floor "
                                                                            "plane (a floor reflection)"})
        elif it["place"] == "floor" and below < -REFLECT_BELOW * h0:
            dropped.append({"element": it["element"], "k": it["k"], "why": f"MoGe puts it {-below:.2f} m under the "
                                                                            "floor (a floor reflection)"})
        else:
            keep.append(it)
    inst = keep
    # wall-mounted: onto the main wall, or an end wall the MoGe points sit nearer to
    for it in [i for i in inst if i["place"] == "wall"]:
        planes = [("main wall", None)] + [(f"end wall x {w['x']:.2f}", w) for w in ends]
        if open_still:                                  # no main wall to hang it on: a side wall or nothing
            planes = planes[1:]
            if not planes or not it["core"].any():
                dropped.append({"element": it["element"], "k": it["k"], "why": "--wall none has no main wall and no "
                                "side wall to cast it onto; name it as a floor element or re-run with --wall auto"})
                continue
        target = planes[0]
        if len(planes) > 1 and it["core"].any():
            med = np.median(Proom[it["core"]], axis=0)
            dist = [abs(med[1] - wall_face) if w is None else abs(med[0] - w["x"]) for _, w in planes]
            target = planes[int(np.argmin(dist))]
        it["on_wall"] = target[1]
        if target[1] is None:
            ext = measure_on_plane(it["mask"], cam, wall_face, R, O)
            if ext:
                it["box"] = instance_box("box", ext, y_centre=wall_face - WINDOW_DEPTH / 2, depth=WINDOW_DEPTH)
                it["box"]["kind"] = "box"
        else:
            w = target[1]
            X = R[0]
            side = 1 if w["x"] > 0 else -1
            ext = extents_on_plane(mask_edges(it["mask"]), cam, X, -(X @ O + w["x"]), R, O)
            if ext:                                         # on the end wall the measured run is along y
                ys = _end_wall_y(it["mask"], cam, X, -(X @ O + w["x"]), R, O)
                it["box"] = {"dims": [WINDOW_DEPTH, ys[1] - ys[0], ext["z_hi"] - ext["z_lo"]],
                             "loc": [w["x"] - side * WINDOW_DEPTH / 2, (ys[0] + ys[1]) / 2, ext["z_lo"]], "kind": "box"}
                it["flags"].append(target[0])
        if "box" not in it:
            dropped.append({"element": it["element"], "k": it["k"], "why": "its pixels miss the wall plane"})
    # floor-standing: contact first, then those resting on another detection, then MoGe depth
    floor_items = [i for i in inst if i["place"] == "floor"]
    for it in floor_items:
        rows, cols, band_rows = base_of(it["mask"])
        it["bottom_px"] = (rows, cols)
        sel = it["core"] & band_rows
        if not sel.any():
            sel = it["mask"] & valid & band_rows
        bh = hgt[sel]
        it["contact"] = bool(len(bh) and float(np.median(bh)) < CONTACT * h0)
    pending = [i for i in floor_items if not i["contact"]]
    for it in floor_items:
        if it["contact"]:
            m, share = measure_floor_standing(it["mask"], cam, floor, R, O, hgt, CONTACT * h0, edge)
            if m is None:
                it["flags"].append(f"base hidden ({share:.0%} of its columns meet the floor)")
                pending.append(it)
                continue
            it["ext"] = {k: m[k] for k in ("x_lo", "x_hi", "z_lo", "z_hi")}
            it["y_front"], it["y_back"] = m["y_front"], m["y_back"]
    shift = max(2, H // 100)
    progress = True
    while pending and progress:
        progress = False
        for it in list(pending):
            rows, cols = it["bottom_px"]
            best, best_hits, waiting = None, 0, False
            for other in floor_items:
                if other is it:
                    continue
                hits = 0
                for sh in range(1, shift + 1):
                    rr = np.clip(rows + sh, 0, H - 1)
                    hits = max(hits, int(other["mask"][rr, cols].sum()))
                if hits > SUPPORT_SHARE * len(cols) and hits > best_hits:
                    if "ext" not in other:
                        waiting = waiting or other in pending
                        continue
                    best, best_hits = other, hits
            if best is None and waiting:
                continue
            pending.remove(it)
            progress = True
            if best is not None:
                y0 = _centre_y(best, Proom)
                ext = measure_on_plane(it["mask"], cam, y0, R, O)
                if ext:
                    top = best["ext"]["z_hi"]
                    if abs(ext["z_lo"] - top) < 0.25 * (best["ext"]["z_hi"] - best["ext"]["z_lo"]):
                        ext["z_hi"] += top - ext["z_lo"]
                        ext["z_lo"] = top
                    it["ext"], it["y_centre"], it["on"] = ext, y0, best
                    it["flags"].append(f"stands on {best['element']}")
            else:
                _place_by_moge(it, cam, Proom, R, O)
    for it in pending:
        _place_by_moge(it, cam, Proom, R, O)
    for it in floor_items:
        if not it["contact"] and "y_centre" in it and not it.get("on"):
            it["flags"].insert(0, "no floor contact and nothing under it")
    for it in floor_items:
        if "ext" not in it:
            dropped.append({"element": it["element"], "k": it["k"], "why": "its pixels miss the floor and wall planes"})
            continue
        if not it.get("on") and 0 < abs(it["ext"]["z_lo"]) < CONTACT * h0:
            it["ext"]["z_lo"] = 0.0                    # its base sits in the contact band: it stands on the floor
        dep, how = box_depth(it, Proom)
        if how:
            it["flags"].append(how)
        it["depth"] = dep
        if "y_centre" in it:
            it["box"] = instance_box(it["kind"], it["ext"], y_centre=it["y_centre"], depth=dep)
        else:
            it["box"] = instance_box(it["kind"], it["ext"], y_front=it["y_front"], depth=dep)
        it["box"]["kind"] = it["kind"]
    # hanging: nothing to stand on, so the depth is MoGe's; width and height from the silhouette at that depth
    for it in [i for i in inst if i["place"] == "hang"]:
        if it["core"].sum() < 20:
            dropped.append({"element": it["element"], "k": it["k"], "why": "no valid MoGe points"})
            continue
        y0 = float(np.median(Proom[it["core"]][:, 1]))
        ext = measure_on_plane(it["mask"], cam, y0, R, O)
        if not ext:
            dropped.append({"element": it["element"], "k": it["k"], "why": "its pixels miss the plane at its depth"})
            continue
        w = ext["x_hi"] - ext["x_lo"]
        it["box"] = instance_box(it["kind"], ext, y_centre=y0,
                                 depth=w if it["kind"] in ("cyl", "sphere") else BOX_DEPTH_MIN * w)
        it["box"]["kind"] = it["kind"]
        it["flags"].append("depth from MoGe (hanging)")
    # outside the room
    cam_y = float(res["camera"]["loc"][1])
    final = []
    for it in inst:
        if "box" not in it:
            continue
        b = it["box"]
        front = b["loc"][1] - b["dims"][1] / 2
        if it["place"] == "floor" and front > wall_face + 0.1 * D:
            dropped.append({"element": it["element"], "k": it["k"], "why": f"its footprint lies {front - wall_face:.2f} m "
                                                                            "behind the main wall"})
        elif b["loc"][1] < cam_y:
            dropped.append({"element": it["element"], "k": it["k"], "why": "it lies behind the camera"})
        elif min(b["dims"]) <= 0:
            dropped.append({"element": it["element"], "k": it["k"], "why": "it measures zero or negative"})
        else:
            it["distance"] = float(np.linalg.norm(np.array(b["loc"][:2]) - res["camera"]["loc"][:2]))
            if it["cut"]:
                it["flags"].append("cut by frame")
            final.append(it)
    res["instances"] = final
    # shared dims per element, names along +X, the anchor
    groups = {}
    for e in elements:
        items = sorted([i for i in final if i["element"] == e], key=lambda i: i["box"]["loc"][0])
        for j, it in enumerate(items, 1):
            it["name"] = f"{box_prefix(e)}_{j:02d}"
        g = {"items": items, "shared": None, "drift": None, "spread": None}
        if items:
            hs = [i["box"]["dims"][2] for i in items]
            idx, drift, spread = share_dims(hs, [i["distance"] for i in items], [i["cut"] for i in items])
            g.update(drift=drift, spread=spread, used=[items[k]["name"] for k in idx])
            if drift is not None and drift > DRIFT:
                warnings.append(f"{e}: height drifts {drift:.0%} across the distance range (scale collapse); shared "
                                f"dims from the nearest uncut: {', '.join(g['used'])}")
            if spread <= SPREAD or e == anchor[0]:
                g["shared"] = [float(np.median([items[k]["box"]["dims"][a] for k in idx])) for a in range(3)]
                seen = [i["box"]["dims"][1] for i in items if "depth from its footprint" in i["flags"]]
                if seen and items[0]["kind"] == "box":          # a depth seen on the floor beats a guessed one
                    g["shared"][1] = float(np.median(seen))
                for it in items:
                    if e == anchor[0] and spread > SPREAD:
                        it["box"]["dims"][2] = g["shared"][2]
                    elif spread <= SPREAD:
                        it["box"]["dims"] = list(g["shared"])
                        if "y_front" in it and "y_centre" not in it:   # keep the measured front face
                            it["box"]["loc"][1] = it["y_front"] + g["shared"][1] / 2
                if spread > SPREAD:
                    warnings.append(f"{e}: heights spread {spread:.0%} (over {SPREAD:.0%}); only the anchor height is "
                                    "shared, widths stay per instance")
            else:
                warnings.append(f"{e}: heights spread {spread:.0%} (over {SPREAD:.0%}); dims kept per instance")
        groups[e] = g
    for it in final:                                    # a stacked element sits at its support's final centre
        if it.get("on") is not None and "box" in it["on"]:
            it["box"]["loc"][1] = it["on"]["box"]["loc"][1]
    res["groups"] = groups
    a_items = groups[anchor[0]]["items"]
    if not a_items:
        raise Unsolved(f"anchor: no '{anchor[0]}' survived detection and placement, so the scale cannot be set "
                       f"(detected {len(sam.get(anchor[0], []))}; see Dropped)")
    uncut = [i for i in a_items if not i["cut"]] or a_items
    if not [i for i in a_items if not i["cut"]]:
        warnings.append(f"anchor: every {anchor[0]} is cut by the frame; the scale comes from cut instances")
    a_item = min(uncut, key=lambda i: i["distance"])
    measured = float(groups[anchor[0]]["shared"][2])
    s = anchor[1] / measured
    res.update(anchor_item=a_item, anchor_measured=measured, scale=s)
    # set boxes: positions and sizes scale with the anchor about the floor origin; thicknesses are metres after it
    cam_loc = res["camera"]["loc"] * s
    xs = [v for it in final for v in (it["box"]["loc"][0] - it["box"]["dims"][0] / 2,
                                      it["box"]["loc"][0] + it["box"]["dims"][0] / 2)]
    fl = Proom[floor_all]
    x_lo = min([float(np.percentile(fl[:, 0], 1))] + xs) * s
    x_hi = max([float(np.percentile(fl[:, 0], 99))] + xs) * s
    for w in ends:
        if w["x"] < 0:
            x_lo = max(x_lo, w["x"] * s)
        else:
            x_hi = min(x_hi, w["x"] * s)
    x_lo, x_hi = min(x_lo, cam_loc[0] - CAMERA_MARGIN), max(x_hi, cam_loc[0] + CAMERA_MARGIN)
    y_lo = min(float(np.percentile(fl[:, 1], 1)) * s, cam_loc[1] - CAMERA_MARGIN)
    face = wall_face * s
    wall_pts = Proom[wcand][lines[mi]["idx"]] if len(lines[mi]["idx"]) else np.zeros((0, 3))
    tops = [it["box"]["loc"][2] + it["box"]["dims"][2] for it in final]
    wall_h = max([float(np.percentile(wall_pts[:, 2], 98)) if len(wall_pts) else 0.0] + tops) * s
    if res["ceiling"]:
        wall_h = max(wall_h, res["ceiling"]["z"] * s)
    xc, yc, run_x, run_y = (x_lo + x_hi) / 2, (y_lo + face) / 2, x_hi - x_lo, face - y_lo
    boxes = [{"name": "floor", "dims": [run_x, run_y, FLOOR_T], "loc": [xc, yc, -FLOOR_T], "colour": "grey_light"}]
    if not open_still:
        boxes.append({"name": "wall_main", "dims": [run_x, WALL_T, wall_h], "loc": [xc, face + WALL_T / 2, 0.0],
                      "colour": "grey"})
    for w in ends:
        side = 1 if w["x"] > 0 else -1
        boxes.append({"name": "wall_end_" + ("east" if side > 0 else "west"), "dims": [WALL_T, run_y, wall_h],
                      "loc": [w["x"] * s + side * WALL_T / 2, yc, 0.0], "colour": "grey"})
    if res["ceiling"]:
        boxes.append({"name": "ceiling", "dims": [run_x, run_y, WALL_T], "loc": [xc, yc, res["ceiling"]["z"] * s],
                      "colour": "grey"})
    for e in elements:
        for it in groups[e]["items"]:
            b = it["box"]
            dims, loc = [v * s for v in b["dims"]], [v * s for v in b["loc"]]
            if it["place"] == "wall" and it.get("on_wall") is None:     # flat on the main wall's face
                dims[1], loc[1] = WINDOW_DEPTH, face - WINDOW_DEPTH / 2
            elif it["place"] == "wall":                                   # flat on an end wall's face
                w = it["on_wall"]
                dims[0], loc[0] = WINDOW_DEPTH, w["x"] * s - (1 if w["x"] > 0 else -1) * WINDOW_DEPTH / 2
            col = "grey_dark" if it["place"] in ("wall", "hang") or it.get("on") else "grey_light"
            boxes.append({"name": it["name"], "dims": dims, "loc": loc, "kind": b["kind"], "rot": 0, "colour": col})
    for b in boxes:
        b["dims"] = [round(float(v), 3) for v in b["dims"]]
        b["loc"] = [round(float(v), 3) + 0.0 for v in b["loc"]]
    res["boxes"] = boxes
    res["cam_scaled"] = {"loc": [round(float(v), 3) + 0.0 for v in cam_loc],
                         "aim": [round(float(v) * s, 3) + 0.0 for v in res["camera"]["aim"]],
                         "lens": round(res["lens"], 2)}
    res["floor_all"] = floor_all
    return res


def base_of(mask):
    """An element's base: the bottom pixel of every mask column whose bottom lies in the lowest BASE_BAND of the mask
    (so a candelabra's foot counts, its arms do not). -> (rows, cols, band_rows (H, W) bool)."""
    e = mask_edges(mask)
    lo, hi = int(e["top"].min()), int(e["bottom"].max())
    band = max(3, int(round(BASE_BAND * (hi - lo + 1))))
    sel = e["bottom"] >= hi - band
    band_rows = np.zeros_like(mask)
    band_rows[hi - band:hi + 1] = True
    return e["bottom"][sel], e["cols"][sel], band_rows


def dedupe(inst, dropped):
    """One object, one box. A detection that holds two or more other detections (SAME_OBJECT of each inside it) is a
    merged group and goes first; then any two detections sharing SAME_OBJECT of the smaller mask are one object and the
    higher SAM score keeps it (across elements too: SAM calls a floor-length window a doorway as well)."""
    area = [int(i["mask"].sum()) for i in inst]
    inside = {}
    for a in range(len(inst)):
        for b in range(len(inst)):
            if a != b and (area[a], a) < (area[b], b):
                inter = int((inst[a]["mask"] & inst[b]["mask"]).sum())
                if inter >= SAME_OBJECT * area[a]:
                    inside.setdefault(b, []).append(a)
    gone = set()
    for b, parts in inside.items():
        if len(parts) >= 2:
            gone.add(b)
            dropped.append({"element": inst[b]["element"], "k": inst[b]["k"], "why": "a merged group: it holds "
                            + ", ".join(f"{inst[a]['element']} k={inst[a]['k']}" for a in parts)})
    for b, parts in sorted(inside.items()):
        for a in parts:
            if a in gone or b in gone:
                continue
            lose, win = (a, b) if inst[a]["bbox"]["score"] < inst[b]["bbox"]["score"] else (b, a)
            gone.add(lose)
            dropped.append({"element": inst[lose]["element"], "k": inst[lose]["k"],
                            "why": f"the same object as {inst[win]['element']} k={inst[win]['k']} (score "
                                   f"{inst[lose]['bbox']['score']:.2f} vs {inst[win]['bbox']['score']:.2f})"})
    return [i for n, i in enumerate(inst) if n not in gone]


def _centre_y(it, Proom):
    """A measured floor item's footprint centre (room y): its own plane, or its front plus half its depth."""
    return it["y_centre"] if "y_centre" in it else it["y_front"] + box_depth(it, Proom)[0] / 2


def box_depth(it, Proom):
    """Depth (room y) of a measured floor item -> (metres, flag). cyl and sphere: the width. box: the depth seen on
    the floor (a side face's footprint) when it is at least BOX_DEPTH_MIN of the width, else the MoGe spread of its
    points (5th-95th percentile), at least BOX_DEPTH_MIN of the width."""
    w = it["ext"]["x_hi"] - it["ext"]["x_lo"]
    if it["kind"] != "box":
        return w, None
    seen = it["y_back"] - it["y_front"] if "y_back" in it else 0.0
    if seen >= BOX_DEPTH_MIN * w:
        return seen, "depth from its footprint"
    ys = Proom[it["core"]][:, 1] if it["core"].any() else np.array([])
    spread = float(np.percentile(ys, 95) - np.percentile(ys, 5)) if len(ys) > 10 else 0.0
    return max(spread, BOX_DEPTH_MIN * w), "depth guessed"


def _place_by_moge(it, cam, Proom, R, O):
    """No floor contact and nothing under it: the wall-parallel plane at the MoGe median depth of its pixels."""
    if not it["core"].any():
        return
    y0 = float(np.median(Proom[it["core"]][:, 1]))
    ext = measure_on_plane(it["mask"], cam, y0, R, O)
    if ext:
        it["ext"], it["y_centre"] = ext, y0
        it["flags"].append("depth from MoGe")


def _end_wall_y(mask, cam, n, d, R, O):
    W, H, fx, fy = cam
    e = mask_edges(mask)
    ys = []
    for col in ("left", "right"):
        off = -0.5 if col == "left" else 0.5
        p = to_room(cast(pixel_rays(e[col] + off, e["rows"], W, H, fx, fy), n, d)[0], R, O)[:, 1]
        ys.append(p[np.isfinite(p)])
    allv = np.concatenate(ys)
    return float(np.percentile(allv, 5)), float(np.percentile(allv, 95))


# ----------------------------------------------------------------------------- writers
def lsd_segments(still_bgr):
    """OpenCV LSD segments of the still longer than LSD_MIN of its width -> (N, 4) x0, y0, x1, y1."""
    gray = cv2.cvtColor(still_bgr, cv2.COLOR_BGR2GRAY)
    segs = cv2.createLineSegmentDetector(0).detect(gray)[0]
    if segs is None:
        return np.zeros((0, 4))
    segs = segs.reshape(-1, 4)
    keep = np.hypot(segs[:, 2] - segs[:, 0], segs[:, 3] - segs[:, 1]) > LSD_MIN * gray.shape[1]
    return segs[keep]


def horizon_segment(K, n, W, H):
    """The horizon clipped to the frame -> ((u0, v0), (u1, v1)) or None when it is outside the still."""
    a, b, c = horizon_line(K, n)
    pts = []
    if abs(b) > 1e-12:
        for u in (0, W - 1):
            v = -(a * u + c) / b
            if 0 <= v <= H - 1:
                pts.append((u, v))
    if abs(a) > 1e-12:
        for v in (0, H - 1):
            u = -(b * v + c) / a
            if 0 <= u <= W - 1:
                pts.append((u, v))
    return (pts[0], pts[-1]) if len(pts) >= 2 else None


def write_images(out, still_bgr, res, moge, sam_all, lines_home):
    """overlay.png (segments, horizon, every detection labelled, the anchor green, drops red) and lines_still.png
    (RGBA: only the segments and the horizon, the still's size), the latter also at lines_home beside the still, the
    stable path set_draft.json names (--out is rewritten by the next run) -> facts for the report."""
    H, W = still_bgr.shape[:2]
    K = k_matrix(W, H, moge["fx_n"], moge["fy_n"])
    segs = lsd_segments(still_bgr)
    hz = horizon_segment(K, res["floor"]["n"], W, H) if "floor" in res else None
    lines = np.zeros((H, W, 4), np.uint8)
    over = still_bgr.copy()
    for x0, y0, x1, y1 in segs:
        p, q = (int(round(x0)), int(round(y0))), (int(round(x1)), int(round(y1)))
        cv2.line(lines, p, q, (*C_LINES, 255), 2, cv2.LINE_AA)
        cv2.line(over, p, q, C_LINES, 1, cv2.LINE_AA)
    if hz:
        p, q = tuple(int(round(v)) for v in hz[0]), tuple(int(round(v)) for v in hz[1])
        cv2.line(lines, p, q, (*C_HORIZON, 255), 2, cv2.LINE_AA)
        cv2.line(over, p, q, C_HORIZON, 2, cv2.LINE_AA)
        cv2.putText(over, "horizon", (min(p[0], q[0]) + 8, int(min(p[1], q[1])) - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                    C_HORIZON, 1, cv2.LINE_AA)
    font = cv2.FONT_HERSHEY_SIMPLEX
    kept = {(i["element"], i["k"]): i for i in res.get("instances", []) if "name" in i}
    drop = {(dd["element"], dd["k"]) for dd in res.get("dropped", [])}
    anchor = res.get("anchor_item")
    for e, dets in sam_all.items():
        for det in dets:
            b = det["bbox"]
            x0, y0 = int(b["x"]), int(b["y"])
            x1, y1 = int(b["x"] + b["width"]), int(b["y"] + b["height"])
            it = kept.get((e, det["k"]))
            if it is not None and it is anchor:
                cv2.rectangle(over, (x0, y0), (x1, y1), C_ANCHOR, 3)
                cv2.putText(over, f"ANCHOR {it['name']}", (x0 + 2, max(12, y0 - 6)), font, 0.5, C_ANCHOR, 2, cv2.LINE_AA)
            elif it is not None:
                cv2.rectangle(over, (x0, y0), (x1, y1), C_BOX, 1)
                cv2.putText(over, it["name"], (x0 + 2, max(12, y0 + 12)), font, 0.38, C_BOX, 1, cv2.LINE_AA)
            elif (e, det["k"]) in drop:
                cv2.rectangle(over, (x0, y0), (x1, y1), C_DROP, 1)
                cv2.putText(over, f"x {e}", (x0 + 2, max(12, y0 + 12)), font, 0.38, C_DROP, 1, cv2.LINE_AA)
    legend = ["cyan: line segments", "yellow: solved horizon", "magenta: kept detection", "green: anchor",
              "red: dropped"]
    for i, t in enumerate(legend):
        cv2.putText(over, t, (8, H - 10 - 16 * (len(legend) - 1 - i)), font, 0.45, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(over, t, (8, H - 10 - 16 * (len(legend) - 1 - i)), font, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.imwrite(str(out / "overlay.png"), over)
    cv2.imwrite(str(out / "lines_still.png"), lines)
    cv2.imwrite(str(lines_home), lines)
    return {"segments": int(len(segs)), "horizon": hz}


def write_moge(out, moge_dir, moge, res, still_rgb):
    """moge/: the depth, normal and mask renders, intrinsics.json, and points.ply (room frame and scaled when solved,
    else MoGe's camera frame)."""
    import trimesh
    d = out / "moge"
    d.mkdir(parents=True, exist_ok=True)
    for src, dst in (("depth.png", "depth.png"), ("normal.png", "normals.png"), ("mask.png", "mask.png")):
        shutil.copyfile(moge_dir / src, d / dst)
    H, W = still_rgb.shape[:2]
    K = k_matrix(W, H, moge["fx_n"], moge["fy_n"])
    (d / "intrinsics.json").write_text(json.dumps({
        "model": moge["model"], "W": W, "H": H, "fx_n": moge["fx_n"], "fy_n": moge["fy_n"],
        "K_px": K.tolist(), "K_note": "pixel-index coordinates: pixel centres are integers, cx = W/2 - 0.5",
        "fov_x_deg": moge["fov_x"], "fov_y_deg": moge["fov_y"], "focal_px": moge["focal_px"],
        "lens_mm": lens_mm(moge["fx_n"]), "sensor_width_mm": SENSOR_W}, indent=1), encoding="utf-8")
    if "Proom" in res:
        sl = (slice(None, None, PLY_STRIDE), slice(None, None, PLY_STRIDE))
        v = moge["valid"]
        pts = res["Proom"][sl][v[sl]] * res.get("scale", 1.0)
        cols = still_rgb[sl][v[sl]]
        trimesh.PointCloud(pts, colors=np.c_[cols, np.full(len(cols), 255)]).export(str(d / "points.ply"))


def write_sam(out, sam_all, res):
    """sam/: every mask as <element>_<k>.png (k = SAM's score order), boxes.json (box name or drop reason per
    detection), counts.json -> the counts."""
    d = out / "sam"
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    kept = {(i["element"], i["k"]): i for i in res.get("instances", []) if "name" in i}
    drop = {(dd["element"], dd["k"]): dd["why"] for dd in res.get("dropped", [])}
    boxes, counts = {}, {}
    for e, dets in sam_all.items():
        rows = []
        for det in dets:
            cv2.imwrite(str(d / f"{box_prefix(e)}_{det['k']}.png"), det["mask"].astype(np.uint8) * 255)
            it = kept.get((e, det["k"]))
            rows.append({"k": det["k"], "bbox": det["bbox"], "box": it["name"] if it else None,
                         "dropped": drop.get((e, det["k"]))})
        boxes[e] = rows
        if e in HELPERS:                                # floor / wall prompts only steer the plane fits
            counts[e] = {"detected": len(dets), "role": "plane helper"}
            continue
        nk = sum(1 for r in rows if r["box"])
        counts[e] = {"detected": len(dets), "kept": nk, "dropped": len(dets) - nk}
    (d / "boxes.json").write_text(json.dumps(boxes, indent=1), encoding="utf-8")
    (d / "counts.json").write_text(json.dumps(counts, indent=1), encoding="utf-8")
    return counts


def draft_json(a, res):
    """set_draft.json's content: the boxes and a reference block (no marks: the director adds them). image and lines
    are absolute paths beside the still, which no later run rewrites."""
    groups = res["groups"]
    kept = [f"{len(groups[e]['items'])} {e}" for e in a.elements if groups[e]["items"]]
    s = res["scale"]
    return {"boxes": res["boxes"],
            "reference": {"image": a.ref_image.as_posix(),
                          "anchor": {"box": res["anchor_item"]["name"], "axis": "z", "metres": a.anchor[1],
                                     "note": f"median {a.anchor[0]} height over {len(groups[a.anchor[0]]['used'])} "
                                             f"instance(s); MoGe measured {res['anchor_measured']:.2f} m (scale "
                                             f"x{s:.3f})"},
                          "camera": res["cam_scaled"], "kept": kept, "simplified": [],
                          "lines": a.lines_home.as_posix()}}


def fmt(v, nd=2):
    return "(" + ", ".join(f"{float(x):.{nd}f}" for x in v) + ")"


def write_report(out, a, res, counts, img_facts, error=None):
    """report.md: the inventory (the kept list), planes, camera, anchor, every instance, drops, warnings, parameters."""
    s = res.get("scale", 1.0)
    L = [f"# Draft set from still: {a.image.name}", "",
         f"- still: {a.image.resolve().as_posix()} ({res.get('W')}x{res.get('H')})",
         f"- elements: {', '.join(a.elements)}; anchor: {a.anchor[0]} = {a.anchor[1]:g} m; SAM threshold "
         f"{a.threshold:g}, max {a.max_per_element} per element; wall pick: {a.wall}",
         "- **This is a DRAFT.** set_draft.json has no `marks`, so it is not a valid set.json: copy it to the scene's "
         "set.json, add a mark per character (and `line`), simplify by hand, then run the match frame.",
         f"- reference.image: {a.ref_image.as_posix()}"
         + (" (an upright copy: the still carries an EXIF rotation, which Blender ignores)" if a.rotated else ""),
         f"- reference.lines: {a.lines_home.as_posix()} (beside the still; --out is rewritten by the next run)",
         "- Counts are SAM detections, not verified objects: check each on overlay.png.", ""]
    if error:
        L += ["## NOT SOLVED", "", f"- {error}", ""]
    L += ["## Inventory (the `kept` list)", "", "| element | detected | kept | dropped | placed | kind | dims (m) | cut by frame |",
          "|---|---|---|---|---|---|---|---|"]
    for e in a.elements:
        c = counts.get(e, {"detected": 0, "kept": 0, "dropped": 0})
        g = res.get("groups", {}).get(e)
        dims = fmt([v * s for v in g["shared"]]) if g and g["shared"] else "per instance" if g and g["items"] else "-"
        ncut = sum(1 for i in g["items"] if i["cut"]) if g else 0
        L.append(f"| {e} | {c['detected']} | {c['kept']} | {c['dropped']} | {place_of(e)} | {KIND.get(e, 'box')} | "
                 f"{dims} | {ncut} |")
    for h in HELPERS:
        c = counts.get(h)
        if c:
            L.append(f"| ({h}, plane helper) | {c['detected']} | - | - | - | - | - | - |")
    L.append("")
    if "floor" in res:
        f = res["floor"]
        L += ["## Planes", "",
              f"- floor: normal (camera frame) {fmt(f['n'], 3)}, camera height {f['d'] * s:.2f} m, "
              f"{f['inliers'].sum()} of {f['cand'].sum()} candidates within {f['tau'] * s:.3f} m ({f['share']:.0%}), "
              f"residual rms {f['rms'] * s:.3f} m; candidates from the {res['floor_region']}"]
    if "D" in res:
        mn = res["lines"][res["main"]]
        if res.get("open"):
            L += [f"- main wall: none (--wall none, an open still); +Y is the camera's view on the floor and the set "
                  f"ends at a virtual far line {res['D'] * s:.2f} m ahead (y = {res['D'] / 2 * s:.2f}, the "
                  f"{OPEN_FAR_PCT}th percentile of the scene's depth); no wall_main box"]
        else:
            L += [f"- main wall: {res['D'] * s:.2f} m in front of the camera's ground point (face at y = "
                  f"{res['D'] / 2 * s:.2f}), {mn['support']} of {res['wall_cand']} candidate pixels within "
                  f"{res['tau_w'] * s:.3f} m, residual rms {mn['rms'] * s:.3f} m; candidates: {res['wall_region']}"]
        for w in res["end_walls"]:
            L.append(f"- end wall at x = {w['x'] * s:.2f} m ({w['angle']:.0f} deg to the main wall), support "
                     f"{w['support']} px, residual rms {w['rms'] * s:.3f} m")
        if not res["end_walls"]:
            L.append("- end walls: none supported by the point cloud")
        L.append(f"- ceiling: {'z = %.2f m' % (res['ceiling']['z'] * s) if res['ceiling'] else 'not visible (no box)'}")
        L.append("")
    if "camera" in res:
        c = res["camera"]
        cs = res.get("cam_scaled") or {"loc": c["loc"], "aim": c["aim"], "lens": res["lens"]}
        L += ["## Camera (room frame, metres, " + ("after the anchor scale)" if "cam_scaled" in res else
                                                   "MoGe's metres: the anchor did not solve)"), "",
              f"- loc {fmt(cs['loc'])}, aim {fmt(cs['aim'])}, lens {cs['lens']:.1f} mm on the {SENSOR_W:g} mm "
              "horizontal sensor",
              f"- MoGe: fov x {res['fov_x']:.2f} deg, fov y {res['fov_y']:.2f} deg, focal {res['focal_px']:.1f} px",
              f"- pitch {c['pitch_deg']:.2f} deg, yaw {c['yaw_deg']:.2f} deg (0 = looking along +Y), roll "
              f"{c['roll_deg']:.2f} deg (set.json has no roll)",
              "- horizon: " + ("from pixel (%.0f, %.0f) to (%.0f, %.0f)" % (*img_facts["horizon"][0], *img_facts["horizon"][1])
                               if img_facts.get("horizon") else "outside the frame"),
              "- marks: facing 0 looks toward -Y (the camera side of the room), 90 toward +X, -90 toward -X, 180 toward "
              "the main wall (+Y)",
              ""]
    if "scale" in res:
        it = res["anchor_item"]
        L += ["## Anchor", "",
              f"- {a.anchor[0]}: median height {res['anchor_measured']:.3f} m in MoGe's metres over "
              f"{', '.join(res['groups'][a.anchor[0]]['used'])}; scale x{s:.3f} to {a.anchor[1]:g} m "
              f"(MoGe's metric error on this still: {abs(s - 1):.0%})",
              f"- anchor box: {it['name']} (the nearest uncut {a.anchor[0]}), highlighted green in overlay.png", ""]
    boxes = {b["name"]: b for b in res.get("boxes", [])}
    L += ["## Instances", "", "| box | SAM k | loc (m) | dims (m) | distance (m) | notes |", "|---|---|---|---|---|---|"]
    for e in a.elements:
        for it in res.get("groups", {}).get(e, {"items": []})["items"]:
            b = boxes.get(it["name"]) or it["box"]          # the set box; MoGe's metres when the anchor did not solve
            L.append(f"| {it['name']} | {it['k']} | {fmt(b['loc'])} | {fmt(b['dims'])} | {it['distance'] * s:.1f} | "
                     f"{'; '.join(it['flags'])} |")
    L += ["", "## Dropped detections", ""]
    L += [f"- {dd['element']} k={dd['k']}: {dd['why']}" for dd in res.get("dropped", [])] or ["- none"]
    L += ["", "## Warnings", ""] + ([f"- {w}" for w in res.get("warnings", [])] or ["- none"])
    L += ["", "## Match-frame check", "",
          "The draft has no marks, so the check runs on a copy outside --out: set_draft.json plus one mark, e.g.",
          '`"marks": {"bronson": {"loc": [0, 0], "facing": 90}}` (one mark needs no `line`). Then:', "",
          "```",
          '"C:\\Program Files\\Blender Foundation\\Blender 5.2\\blender.exe" --background --factory-startup '
          "--python-exit-code 3 --python scripts/blender/previs_orbit.py -- --set <copy> --out "
          f"{(a.out / 'still').as_posix()} --still --force",
          "```", "",
          "still/orbit_still.png is the match frame: still | grey set | 50/50 blend | grey set under the still's lines."]
    L += ["", "## Parameters", "",
          f"- floor: candidates face up within {FLOOR_NORMAL_DEG:g} deg; inlier band {TAU_FLOOR:g} x median distance; "
          f"must hold {FLOOR_MIN_SHARE:.0%}; RANSAC {RANSAC_ITERS} iterations, seed {SEED}",
          f"- walls: |normal . up| < {WALL_NORMAL_DOT:g}; line band {TAU_WALL:g} x median distance; a line needs "
          f"{WALL_MIN_SUPPORT:.0%} of the candidates; end wall >= {END_WALL_DEG:g} deg off the main wall",
          f"- elements: masks eroded {ERODE_PX} px for MoGe reads; floor contact when its base (lowest "
          f"{BASE_BAND:.0%} of the mask) sits under {CONTACT:g} x camera height; resting on another detection when "
          f"{SUPPORT_SHARE:.0%} of its base touches it; one object when {SAME_OBJECT:.0%} of the smaller mask lies in "
          f"another; reflection when {REFLECT_FLOOR_SHARE:.0%} lies on the floor plane or MoGe puts it "
          f"{REFLECT_BELOW:g} x camera height under the floor",
          f"- floor contact (at least {FOOT_VISIBLE:.0%} of its columns meet the floor, off any depth edge): footprint "
          "= the contact columns' bottom edges on the floor (x from the outermost, y from the nearest and farthest), "
          "height = median of each column's top edge on the vertical line over its footprint point; everything else: "
          "the silhouette on a wall-parallel plane (at the support's centre, or MoGe's depth), extents = 5th-95th "
          "percentile of the row and column ends",
          f"- repeats share the median dims of their uncut instances unless heights spread over {SPREAD:.0%}; drift "
          f"warning over {DRIFT:.0%}; cut by frame within {CUT_PX} px of the edge",
          f"- kinds: {', '.join(f'{k} {v}' for k, v in KIND.items())}, box otherwise; wall-mounted: "
          f"{', '.join(sorted(WALL_ELEMENTS))}; hanging: {', '.join(sorted(HANG_ELEMENTS))}",
          "- colours: floor grey_light, walls grey; wall-mounted, hanging and stacked elements grey_dark, "
          "floor-standing grey_light",
          f"- the floor box reaches {CAMERA_MARGIN:g} m past the camera on every side, so the reference camera stands "
          f"inside the set; wall {WALL_T:g} m, floor {FLOOR_T:g} m and wall-mounted depth {WINDOW_DEPTH:g} m are metres "
          "after the anchor scale",
          f"- a main wall auto-picked more than {WALL_SQUARE_DEG:g} deg off the camera's view gets a --wall +y hint",
          f"- --wall none (open exterior): no main wall; the far edge at the {OPEN_FAR_PCT}th percentile of depth along "
          "the view",
          f"- SAM plane helpers: {', '.join(f'{k}:{v}' for k, v in HELPERS.items())}",
          "- reference.image and reference.lines are absolute paths to files beside the still, so the draft resolves "
          "after a copy to the scene folder and after the next run rewrites --out",
          f"- ComfyUI cache: comfy/<image hash>/, one folder per part keyed by graph version {GRAPH_VERSION}, the model "
          f"and (SAM) prompt, threshold and {SAM_REFINE} refine passes; ComfyUI's own input/output copies are removed "
          "after each run unless --keep-comfy",
          f"- points.ply keeps every {PLY_STRIDE}nd pixel in each direction (room frame, scaled)",
          f"- line segments: OpenCV LSD, longer than {LSD_MIN:.0%} of the width ({img_facts.get('segments', 0)} kept)"]
    (out / "report.md").write_text("\n".join(L) + "\n", encoding="utf-8")


# ----------------------------------------------------------------------------- main
def beside(image, tag):
    """A file beside the still: <stem>.<tag>.png in the still's folder (absolute)."""
    image = Path(image).resolve()
    return image.with_name(f"{image.stem}.{tag}.png")


def main(argv=None):
    """Arguments -> ComfyUI (or the cache) -> solve -> writers. -> 0 (draft delivered) or 1 (not solved)."""
    a = args(argv)
    out = a.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "set_draft.json").unlink(missing_ok=True)      # only a run that delivers leaves a draft behind
    still_bgr, a.rotated = read_still(a.image)
    still_rgb = still_bgr[..., ::-1].copy()
    H, W = still_bgr.shape[:2]
    a.ref_image, a.lines_home = a.image.resolve(), beside(a.image, "lines")
    if a.rotated:                                         # Blender ignores EXIF: the match frame needs an upright still
        a.ref_image = beside(a.image, "upright")
        cv2.imwrite(str(a.ref_image), still_bgr)
    cache = out / "comfy" / image_hash(a.image)
    moge, sam_all = comfy_stage(a, cache, (W, H))
    elem_sam = {e: sam_all[e] for e in a.elements}
    res = {"W": W, "H": H, "fov_x": moge["fov_x"], "fov_y": moge["fov_y"], "focal_px": moge["focal_px"]}
    error = None
    try:
        solve(moge, sam_all, a.elements, a.anchor, a.wall, a.max_per_element, res)
    except Unsolved as e:
        error = str(e)
    counts = write_sam(out, elem_sam | {h: sam_all[h] for h in HELPERS}, res)
    img_facts = write_images(out, still_bgr, res, moge, elem_sam, a.lines_home)
    write_moge(out, cache / moge_key(), moge, res, still_rgb)
    write_report(out, a, res, counts, img_facts, error)
    if error:
        print(f"DRAFT NOT SOLVED: {error}\n  {out / 'report.md'}")
        return 1
    js = out / "set_draft.json"
    js.write_text(json.dumps(draft_json(a, res), indent=1), encoding="utf-8")
    cs = res["cam_scaled"]
    print(f"DRAFT DONE {out}")
    for e in a.elements:
        print(f"  {e}: detected {counts[e]['detected']}, kept {counts[e]['kept']}")
    print(f"  camera loc {fmt(cs['loc'])} aim {fmt(cs['aim'])} lens {cs['lens']:.1f} mm; anchor scale x{res['scale']:.3f}")
    for f in (js, out / "report.md", out / "overlay.png", a.lines_home):
        print(f"  {f}")
    return 0


def run(argv=None):
    """main with the exit codes: 0 draft delivered, 1 not solved, 2 usage / server / ComfyUI run / weights, 3 crash."""
    try:
        return main(argv)
    except Usage as e:
        print(f"draft_set: {e}", file=sys.stderr)
        return 2
    except SystemExit as e:                   # argparse: a malformed command line
        return e.code if isinstance(e.code, int) else 2
    except Exception:                         # noqa: BLE001  any other error is a crash, never a delivered draft
        import traceback
        traceback.print_exc()
        print("draft_set CRASH: unexpected error above; nothing in --out is a delivered draft", file=sys.stderr)
        return 3


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    sys.exit(run())
