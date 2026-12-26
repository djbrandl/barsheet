"""Tests for scripts/film_production/draft_set.py (draft the pre-vis set from one location still).

The geometry runs on a synthetic room ray-cast through a pinhole camera of known pose: what MoGe would return (point
map, normals, validity) and what SAM would return (one mask per object). No GPU and no server. The one test that needs
ComfyUI checks the API graph against the live node specs and skips when :8000 is down.
"""
from __future__ import annotations

import json
import math
import shutil
import sys
import urllib.request
from pathlib import Path

import pytest

# draft_set builds a set through ComfyUI: it needs OpenCV and numpy
cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from film_production import draft_set as D  # noqa: E402

CM, DEG = 0.02, 0.5                         # the tolerances: 2 cm, 0.5 degrees
W, H, FXN = 1344, 768, 0.85                 # square pixels: fy_n = fx_n * W / H
FYN = FXN * W / H
# The camera stands as far behind the room origin as the main wall stands in front of it, at x 0, so the frame the
# tool solves (origin on the floor at the camera's x, halfway to the wall) is this world frame and expectations are
# literal. Camera height 1.0 m is under the pedestal tops, as in the dance hall still: the top faces stay hidden. At
# 5-6 m one pixel row on the floor spans about 3 cm, so 2 cm holds for depths read off the floor.
CAM, YAW, PITCH = np.array([0.0, -3.5, 1.0]), -20.0, -3.0   # degrees; yaw 0 looks along +Y, negative turns left
WALL_Y, END_X, WALL_TOP = 3.5, -6.5, 6.0
BOXES = {                                   # label: (centre x, centre y, z0, size x, size y, size z)
    "pedestal_a": (0.0, 2.0, 0.0, 1.0, 0.6, 1.1),     # straight ahead of the camera's x: its sides are hidden
    "pedestal_b": (-3.0, 2.0, 0.0, 1.0, 0.6, 1.1),    # to the left: its right side face shows
    "statue": (0.0, 2.0, 1.1, 0.3, 0.3, 0.6),         # stands on pedestal_a
}
COLUMN = (-1.5, 2.7, 0.25, 2.4)             # centre x, centre y, radius, height (its top inside the frame)
WINDOW = (-5.5, -4.5, 1.5, 3.0)             # on the main wall: x0, x1, z0, z1


def camera_basis():
    """Rows: OpenCV right, down, forward in room coordinates."""
    y, p = math.radians(YAW), math.radians(PITCH)
    f = np.array([math.cos(p) * math.sin(y), math.cos(p) * math.cos(y), math.sin(p)])
    r = np.cross(f, [0.0, 0, 1])
    r /= np.linalg.norm(r)
    return np.vstack([r, np.cross(f, r), f])


def raycast():
    """The room seen by the camera -> (P camera frame, normals camera frame, valid, labels (H, W) str, hits room)."""
    M = camera_basis()
    u, v = np.meshgrid(np.arange(W), np.arange(H))
    d = D.pixel_rays(u.ravel(), v.ravel(), W, H, FXN, FYN) @ M          # room-frame directions
    o = CAM
    n_rays = len(d)
    best_t = np.full(n_rays, np.inf)
    normal = np.zeros((n_rays, 3))
    label = np.full(n_rays, "", dtype=object)

    def take(t, ok, n, name):
        ok = ok & (t > 1e-6) & (t < best_t)
        best_t[ok] = t[ok]
        normal[ok] = n[ok] if np.ndim(n) == 2 else n
        label[ok] = name

    with np.errstate(divide="ignore", invalid="ignore"):
        t = -o[2] / d[:, 2]
        p = o + d * t[:, None]
        take(t, (p[:, 0] >= END_X) & (p[:, 1] <= WALL_Y), np.array([0, 0, 1.0]), "floor")
        t = (WALL_Y - o[1]) / d[:, 1]
        p = o + d * t[:, None]
        take(t, (p[:, 0] >= END_X) & (p[:, 2] >= 0) & (p[:, 2] <= WALL_TOP), np.array([0, -1.0, 0]), "wall_main")
        t = (END_X - o[0]) / d[:, 0]
        p = o + d * t[:, None]
        take(t, (p[:, 1] <= WALL_Y) & (p[:, 2] >= 0) & (p[:, 2] <= WALL_TOP), np.array([1.0, 0, 0]), "wall_end")
        for name, (cx, cy, z0, sx, sy, sz) in BOXES.items():
            lo, hi = np.array([cx - sx / 2, cy - sy / 2, z0]), np.array([cx + sx / 2, cy + sy / 2, z0 + sz])
            t1, t2 = (lo - o) / d, (hi - o) / d
            tn, tf = np.minimum(t1, t2), np.maximum(t1, t2)
            t_in, axis = tn.max(1), tn.argmax(1)
            ok = t_in <= tf.min(1)
            n = np.zeros((n_rays, 3))
            n[np.arange(n_rays), axis] = -np.sign(d[np.arange(n_rays), axis])
            take(t_in, ok, n, name)
        cx, cy, r, h = COLUMN
        a = d[:, 0] ** 2 + d[:, 1] ** 2
        b = 2 * (d[:, 0] * (o[0] - cx) + d[:, 1] * (o[1] - cy))
        c = (o[0] - cx) ** 2 + (o[1] - cy) ** 2 - r * r
        t = (-b - np.sqrt(b * b - 4 * a * c)) / (2 * a)
        p = o + d * t[:, None]
        n = np.c_[(p[:, 0] - cx) / r, (p[:, 1] - cy) / r, np.zeros(n_rays)]
        take(t, (b * b - 4 * a * c >= 0) & (p[:, 2] >= 0) & (p[:, 2] <= h), n, "column")
    valid = np.isfinite(best_t)
    hit = o + d * np.where(valid, best_t, np.nan)[:, None]
    P = (hit - o) @ M.T
    N = normal @ M.T
    lab = label.reshape(H, W)
    win = (lab == "wall_main") & (hit[:, 0].reshape(H, W) >= WINDOW[0]) & (hit[:, 0].reshape(H, W) <= WINDOW[1]) & \
          (hit[:, 2].reshape(H, W) >= WINDOW[2]) & (hit[:, 2].reshape(H, W) <= WINDOW[3])
    return P.reshape(H, W, 3), N.reshape(H, W, 3), valid.reshape(H, W), lab, win


def det(k, mask, score):
    ys, xs = np.nonzero(mask)
    return {"k": k, "mask": mask, "bbox": {"x": float(xs.min()), "y": float(ys.min()), "width": float(np.ptp(xs) + 1),
                                           "height": float(np.ptp(ys) + 1), "score": score}}


@pytest.fixture(scope="module")
def scene():
    P, N, valid, lab, win = raycast()
    moge = {"P": P, "normals": N, "valid": valid, "edge": D.depth_edges(P), "fx_n": FXN, "fy_n": FYN}
    sam = {"floor": [det(0, lab == "floor", 0.9)], "wall": [det(0, (lab == "wall_main") | (lab == "wall_end"), 0.9)],
           "pedestal": [det(0, lab == "pedestal_a", 0.9), det(1, lab == "pedestal_b", 0.8)],
           "statue": [det(0, lab == "statue", 0.9)], "column": [det(0, lab == "column", 0.9)],
           "window": [det(0, win, 0.9)]}
    for name in ("pedestal_a", "pedestal_b", "statue", "column"):
        assert (lab == name).sum() > 500, f"{name} is not in view"
    assert win.sum() > 500 and (lab == "wall_end").sum() > 5000
    return moge, sam


def solved(scene, anchor=("pedestal", 1.1)):
    moge, sam = scene
    return D.solve(moge, sam, ["pedestal", "statue", "column", "window"], anchor, "auto")


@pytest.fixture(scope="module")
def res(scene):
    return solved(scene)


def box(res, name):
    b = next((b for b in res["boxes"] if b["name"] == name), None)
    assert b is not None, f"no box {name} in {[x['name'] for x in res['boxes']]}"
    return np.array(b["loc"]), np.array(b["dims"]), b


def test_floor_plane_and_camera_height(res):
    up_cam = camera_basis() @ np.array([0, 0, 1.0])
    ang = math.degrees(math.acos(min(1.0, float(res["floor"]["n"] @ up_cam))))
    assert ang < DEG
    assert abs(res["floor"]["d"] - CAM[2]) < CM
    assert res["floor"]["share"] > 0.99


def test_room_frame_camera_and_lens(res):
    assert abs(res["D"] - (WALL_Y - CAM[1])) < CM                # wall distance from the camera's ground point
    assert abs(res["scale"] - 1) < 0.01                           # the anchor matches the synthetic scale
    assert np.allclose(res["cam_scaled"]["loc"], CAM, atol=CM)    # origin halfway to the wall at the camera's x
    c = res["camera"]
    assert abs(c["yaw_deg"] - YAW) < DEG and abs(c["pitch_deg"] - PITCH) < DEG and abs(c["roll_deg"]) < DEG
    assert res["cam_scaled"]["lens"] == round(36 * FXN, 2)
    assert D.lens_mm(FXN) == pytest.approx(36 * FXN)


def test_end_wall_found(res):
    assert len(res["end_walls"]) == 1
    assert abs(res["end_walls"][0]["x"] - END_X) < CM
    assert any(b["name"] == "wall_end_west" for b in res["boxes"])
    assert not any(b["name"] == "ceiling" for b in res["boxes"])  # no ceiling in the scene


def test_floor_standing_boxes(res):
    for name, (cx, cy, z0, sx, sy, sz) in (("pedestal_01", BOXES["pedestal_b"]), ("pedestal_02", BOXES["pedestal_a"])):
        loc, dims, b = box(res, name)
        assert np.allclose(dims, [sx, sy, sz], atol=CM), (name, dims)
        assert np.allclose(loc, [cx, cy, z0], atol=CM), (name, loc)
        assert b["kind"] == "box" and b["colour"] == "grey_light"
    assert res["anchor_item"]["name"] == "pedestal_02"            # the nearest uncut pedestal


def test_column_cylinder(res):
    cx, cy, r, h = COLUMN
    loc, dims, b = box(res, "column_01")
    assert b["kind"] == "cyl"
    assert np.allclose(dims, [2 * r, 2 * r, h], atol=CM), dims
    assert np.allclose(loc, [cx, cy, 0], atol=CM), loc


def test_stacked_element_stands_on_its_support(res):
    cx, cy, z0, sx, sy, sz = BOXES["statue"]
    loc, dims, b = box(res, "statue_01")
    it = next(i for i in res["instances"] if i["name"] == "statue_01")
    assert "stands on pedestal" in it["flags"]
    assert b["colour"] == "grey_dark"
    assert abs(loc[0] - cx) < CM and abs(loc[1] - cy) < CM and abs(loc[2] - z0) < CM
    assert abs(dims[0] - sx) < CM and abs(dims[2] - sz) < CM     # its depth is not observable from the front


def test_wall_mounted_window(res):
    x0, x1, z0, z1 = WINDOW
    loc, dims, b = box(res, "window_01")
    assert np.allclose(dims, [x1 - x0, D.WINDOW_DEPTH, z1 - z0], atol=CM), dims
    assert np.allclose(loc, [(x0 + x1) / 2, WALL_Y - D.WINDOW_DEPTH / 2, z0], atol=CM), loc
    assert b["colour"] == "grey_dark"


def test_anchor_scales_everything_about_the_floor_origin(scene, res):
    one, two = res, solved(scene, ("pedestal", 2.2))
    assert abs(two["scale"] / one["scale"] - 2) < 1e-9
    assert np.allclose(two["cam_scaled"]["loc"], 2 * np.array(one["cam_scaled"]["loc"]), atol=0.002)
    assert two["cam_scaled"]["lens"] == one["cam_scaled"]["lens"]
    for name in ("pedestal_02", "column_01", "statue_01"):
        assert np.allclose(box(two, name)[1], 2 * box(one, name)[1], atol=0.002)
        assert np.allclose(box(two, name)[0], 2 * box(one, name)[0], atol=0.002)
    assert box(two, "pedestal_02")[1][2] == pytest.approx(2.2, abs=0.001)
    w1, w2 = box(one, "window_01"), box(two, "window_01")       # sizes scale; the depth is metres after the scale
    assert np.allclose(w2[1][[0, 2]], 2 * w1[1][[0, 2]], atol=0.002) and w2[1][1] == D.WINDOW_DEPTH
    assert w2[0][1] == pytest.approx(2 * WALL_Y * one["scale"] - D.WINDOW_DEPTH / 2, abs=0.01)
    for name, axis, metres in (("floor", 2, D.FLOOR_T), ("wall_main", 1, D.WALL_T), ("wall_end_west", 0, D.WALL_T)):
        assert box(two, name)[1][axis] == metres


def test_missing_anchor_element_is_unsolved(scene):
    moge, sam = scene
    with pytest.raises(D.Unsolved, match="anchor"):
        D.solve(moge, {**sam, "vase": []}, ["pedestal", "vase"], ("vase", 0.5), "auto")


def test_horizon_of_a_pitched_camera():
    K = D.k_matrix(W, H, FXN, FYN)
    up_cam = camera_basis() @ np.array([0, 0, 1.0])
    a, b, c = D.horizon_line(K, up_cam)
    v_mid = -(a * K[0, 2] + c) / b                                # the horizon's row at the image centre column
    want = K[1, 2] - FYN * H * math.tan(math.radians(-PITCH))
    assert abs(v_mid - want) < 1.0                                # looking down puts the horizon above the centre


def test_wall_pick_auto_vs_facing():
    fwd = np.array([0.0, 1.0])
    side = np.array([0.2, 1.0]) / np.hypot(0.2, 1.0)
    big_side = {"origin": np.array([-4.0, 2.0]), "dir": side, "support": 9000}   # a side wall, slightly ahead
    front = {"origin": np.array([0.0, 6.0]), "dir": np.array([1.0, 0.0]), "support": 3000}      # y = 6, faces us
    behind = {"origin": np.array([0.0, -3.0]), "dir": np.array([1.0, 0.0]), "support": 20000}   # behind the camera
    lines = [big_side, front, behind]
    assert D.pick_main_wall(lines, fwd, "auto") == 0              # most support among the lines ahead
    assert D.pick_main_wall(lines, fwd, "+y") == 1                # the one the camera faces most squarely
    assert D.pick_main_wall([behind], fwd, "auto") is None


def test_dedupe_same_object_and_merged_group():
    def inst(e, k, score, box_):
        m = np.zeros((40, 60), bool)
        m[box_[0]:box_[1], box_[2]:box_[3]] = True
        return {"element": e, "k": k, "mask": m, "bbox": {"score": score}}
    a = inst("column", 0, 0.8, (0, 40, 0, 10))
    b = inst("column", 1, 0.7, (0, 40, 20, 30))
    group = inst("column", 2, 0.6, (0, 40, 0, 30))                # holds a and b: a merged pair
    win = inst("window", 0, 0.9, (5, 30, 40, 55))
    door = inst("doorway", 0, 0.6, (5, 30, 41, 55))                # the same pixels as the window
    dropped = []
    kept = D.dedupe([a, b, group, win, door], dropped)
    assert [(i["element"], i["k"]) for i in kept] == [("column", 0), ("column", 1), ("window", 0)]
    why = {(d["element"], d["k"]): d["why"] for d in dropped}
    assert why[("column", 2)].startswith("a merged group")
    assert why[("doorway", 0)].startswith("the same object as window k=0")


def test_base_band_ignores_overhangs():
    m = np.zeros((100, 50), bool)
    m[10:30, 0:50] = True                                         # arms
    m[10:90, 22:28] = True                                        # stem down to the foot at row 89
    rows, cols, band = D.base_of(m)
    assert set(cols) == set(range(22, 28)) and set(rows) == {89}
    assert band[89].all() and not band[30].any()


def test_arguments():
    assert D.parse_elements(" Column, window ,pedestal") == ["column", "window", "pedestal"]
    assert D.parse_anchor("pedestal=1.1", ["pedestal"]) == ("pedestal", 1.1)
    for bad in ("pedestal", "pedestal=", "pedestal=0", "vase=1"):
        with pytest.raises(D.Usage):
            D.parse_anchor(bad, ["pedestal"])
    for bad in ("", "floor", "column,column", "Column!"):
        with pytest.raises(D.Usage):
            D.parse_elements(bad)


# ----------------------------------------------------------------------------- a ComfyUI that answers from the room
FOV_X = math.degrees(2 * math.atan(0.5 / FXN))
FOV_Y = math.degrees(2 * math.atan(0.5 / FYN))
ELEMENTS = "pedestal,statue,column,window"


def write_glb(path, V, UV):
    """A SaveGLB-shaped file: POSITION and TEXCOORD_0 float32, one primitive, no node transform."""
    import pygltflib
    V, UV = np.ascontiguousarray(V, np.float32), np.ascontiguousarray(UV, np.float32)
    blob = V.tobytes() + UV.tobytes()
    gl = pygltflib.GLTF2(
        scene=0, scenes=[pygltflib.Scene(nodes=[0])], nodes=[pygltflib.Node(mesh=0)],
        meshes=[pygltflib.Mesh(primitives=[pygltflib.Primitive(attributes=pygltflib.Attributes(POSITION=0,
                                                                                                TEXCOORD_0=1))])],
        accessors=[pygltflib.Accessor(bufferView=0, componentType=5126, count=len(V), type="VEC3",
                                      max=V.max(0).tolist(), min=V.min(0).tolist()),
                   pygltflib.Accessor(bufferView=1, componentType=5126, count=len(UV), type="VEC2")],
        bufferViews=[pygltflib.BufferView(buffer=0, byteOffset=0, byteLength=V.nbytes),
                     pygltflib.BufferView(buffer=0, byteOffset=V.nbytes, byteLength=UV.nbytes)],
        buffers=[pygltflib.Buffer(byteLength=len(blob))])
    gl.set_binary_blob(blob)
    gl.save_binary(str(path))


def write_moge_outputs(d, P, N, valid):
    """What MoGePointMapToMesh + SaveGLB and MoGeRender + SaveImage write: finite vertices only (row-major, UV =
    col/(W-1), row/(H-1)) in glTF axes (x, -y, -z); the mask; normals as normal_opengl (x, -y, -z), 0.5 n + 0.5."""
    d.mkdir(parents=True, exist_ok=True)
    rows, cols = np.nonzero(np.isfinite(P).all(-1))
    write_glb(d / "points.glb", P[rows, cols] * [1, -1, -1], np.c_[cols / (W - 1), rows / (H - 1)])
    cv2.imwrite(str(d / "mask.png"), (valid * 255).astype(np.uint8))
    rgb = np.clip((N * [1, -1, -1]) * 0.5 + 0.5, 0, 1) * 255
    cv2.imwrite(str(d / "normal.png"), np.rint(rgb[..., ::-1]).astype(np.uint8))
    cv2.imwrite(str(d / "depth.png"), np.zeros((H, W, 3), np.uint8))


class FakeComfy(D.Comfy):
    """Answers like ComfyUI for the synthetic room. Class knobs: up, weights, fov_text, fail; jobs records each graph."""
    up, weights, fov_text, fail, jobs, raw, sam, tmp = True, True, None, False, [], None, None, None

    def __init__(self, url):
        self.url, self.files = url, {}

    def alive(self):
        return type(self).up

    def _get(self, path, timeout=30):
        if path.startswith("/history/"):
            return {"pid": {"status": {"messages": [["execution_error", {
                "node_id": self.failed_node, "node_type": "SAM3_Detect",
                "exception_message": "CUDA out of memory\nmore lines", "traceback": ["..."]}]]}}}
        key = path.rsplit("/", 1)[1]
        name = {"LoadMoGeModel": "model_name", "CheckpointLoaderSimple": "ckpt_name"}[key]
        opts = {"LoadMoGeModel": [D.MOGE_FILE] if type(self).weights else [], "CheckpointLoaderSimple": ["sam\\" + D.SAM_FILE]}  # in a folder of its own
        return {key: {"input": {"required": {name: ["COMBO", {"options": opts[key]}]}}}}

    def upload(self, path, name=None, overwrite=True):
        return name

    def queue(self, graph, partial_targets=None):
        type(self).jobs.append(graph)
        self.graph = graph
        return "pid"

    def wait(self, prompt_id, timeout=0, poll=0, label=""):
        g = self.graph
        if type(self).fail:
            self.failed_node = next(k for k, v in g.items() if v["class_type"] == "SAM3_Detect")
            raise RuntimeError("draft_set failed: {...}")
        P, N, valid, lab, win = type(self).raw
        tmp = type(self).tmp
        outs, n = {}, 0

        def save(arr, nid):
            nonlocal n
            n += 1
            f = f"f{n}.png"
            cv2.imwrite(str(tmp / f), arr)
            self.files[f] = tmp / f
            outs.setdefault(nid, {}).setdefault("images", []).append({"filename": f, "subfolder": "", "type": "output"})

        src = lambda nid, key: g[g[nid]["inputs"][key][0]]                     # noqa: E731
        prompt_of = lambda det: g[det["inputs"]["conditioning"][0]]["inputs"]["text"].split(":")[0]  # noqa: E731
        moge_dir = tmp / "moge_src"
        if any(v["class_type"] == "MoGeInference" for v in g.values()):
            write_moge_outputs(moge_dir, P, N, valid)
        for nid, v in g.items():
            ct = v["class_type"]
            if ct == "SaveGLB":
                self.files["points.glb"] = moge_dir / "points.glb"
                outs[nid] = {"3d": [{"filename": "points.glb", "subfolder": "", "type": "output"}]}
            elif ct == "SaveImage" and src(nid, "images")["class_type"] == "MoGeRender":
                mode = src(nid, "images")["inputs"]["output"]
                key = {"mask": "mask", "normal_opengl": "normal", "depth_colored": "depth"}[mode]
                save(cv2.imread(str(moge_dir / f"{key}.png")), nid)
            elif ct == "SaveImage":                                            # pad + SAM masks
                bat = g[src(nid, "images")["inputs"]["mask"][0]]              # MaskToImage <- Batch Masks
                det = g[bat["inputs"]["masks.mask1"][0]]
                save(np.zeros((H, W, 3), np.uint8), nid)
                for d in type(self).sam.get(prompt_of(det), []):
                    save(np.repeat(d["mask"][..., None] * 255, 3, 2).astype(np.uint8), nid)
            elif ct == "PreviewAny":
                s = g[v["inputs"]["source"][0]]
                if s["class_type"] == "MoGeGeometryToFOV":
                    val = (FOV_X if s["inputs"]["axis"] == "horizontal" else FOV_Y) if v["inputs"]["source"][1] == 0 \
                        else FYN * H
                    text = str(val) if type(self).fov_text is None else type(self).fov_text
                else:
                    text = json.dumps([[d["bbox"] for d in type(self).sam.get(prompt_of(s), [])]])
                outs[nid] = {"text": [text]}
        return {"outputs": outs, "status": {"completed": True}}

    def fetch(self, f, dest):
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.files[f["filename"]], dest)
        return dest


@pytest.fixture(scope="module")
def raw():
    return raycast()


@pytest.fixture
def fake(raw, scene, tmp_path, monkeypatch):
    """FakeComfy in place of the client; ComfyUI's folder is one in tmp_path; a still at the
    synthetic size (an upright PNG) at tmp_path/still.png."""
    src = tmp_path / "comfy_src"
    src.mkdir()
    FakeComfy.up, FakeComfy.weights, FakeComfy.fov_text, FakeComfy.fail = True, True, None, False
    FakeComfy.jobs, FakeComfy.raw, FakeComfy.sam, FakeComfy.tmp = [], raw, scene[1], src
    monkeypatch.setattr(D, "Comfy", FakeComfy)
    monkeypatch.setenv("BARSHEET_COMFY_HOME", str(tmp_path / "comfy"))
    lab = raw[3]
    still = np.full((H, W, 3), 90, np.uint8)
    for i, name in enumerate(("floor", "wall_main", "wall_end", "pedestal_a", "pedestal_b", "statue", "column")):
        still[lab == name] = (40 + 30 * i, 200 - 20 * i, 60 + 25 * i)
    cv2.imwrite(str(tmp_path / "still.png"), still)
    return tmp_path


def cli(tmp, *extra, out="out", elements=ELEMENTS, anchor="pedestal=1.1", image="still.png"):
    return ["--image", str(tmp / image), "--elements", elements, "--anchor", anchor, "--out", str(tmp / out), *extra]


def sam_texts(graph):
    return sorted(v["inputs"]["text"] for v in graph.values() if v["class_type"] == "CLIPTextEncode")


def test_glb_and_normals_round_trip(raw, tmp_path):
    P0, N, valid, lab, win = raw
    sky = P0.copy()
    sky[:60] = np.nan                                             # no hit: MoGe's mesh drops those vertices
    for case, P in (("full grid", P0), ("placed by UV", sky)):
        d = tmp_path / case
        write_moge_outputs(d, P, N, valid)
        (d / "done.json").write_text(json.dumps({"graph": D.GRAPH_VERSION, "model": D.MOGE_FILE, "fov_x": FOV_X,
                                                 "fov_y": FOV_Y, "focal_px": FYN * H}), encoding="utf-8")
        m = D.load_moge(d, W, H)
        fin = np.isfinite(P).all(-1)
        assert np.array_equal(np.isfinite(m["P"]).all(-1), fin), case
        assert np.allclose(m["P"][fin], P[fin], atol=1e-4), case   # float32 positions, OpenCV axes again
        assert np.array_equal(m["valid"], valid & fin), case
        cos = (m["normals"][valid] * N[valid]).sum(-1)
        assert np.degrees(np.arccos(np.clip(cos, -1, 1))).max() < 1.0, case   # 8-bit normals within a degree
        assert m["fx_n"] == pytest.approx(FXN) and m["fy_n"] == pytest.approx(FYN)


def test_floor_prompt_goes_bare_and_the_pad_matches_the_still(fake):
    a = D.args(cli(fake, "--max-per-element", "1"))
    D.comfy_stage(a, fake / "out" / "comfy" / "h", (W, H))
    g = FakeComfy.jobs[-1]
    assert sam_texts(g) == ["column", "floor", "pedestal", "statue", "wall:8", "window"]   # N == 1 goes bare
    pad = next(v for v in g.values() if v["class_type"] == "SolidMask")["inputs"]
    assert (pad["width"], pad["height"]) == (W, H)


def test_a_model_is_asked_for_as_comfyui_lists_it(fake, monkeypatch):
    a = D.args(cli(fake))
    D.comfy_stage(a, fake / "out" / "comfy" / "h", (W, H))
    assert {v["inputs"]["ckpt_name"] for v in FakeComfy.jobs[-1].values() if v["class_type"] == "CheckpointLoaderSimple"} == {"sam\\" + D.SAM_FILE}

    def closed(*a, **k):
        raise D.base.UserError("ComfyUI gave no answer")
    monkeypatch.setattr(FakeComfy, "upload", closed)
    with pytest.raises(D.Usage, match="did not take the job"):
        D.comfy_stage(a, fake / "out" / "comfy" / "i", (W, H))


def test_each_run_saves_into_a_new_folder():
    """An identical graph would make ComfyUI replay cached outputs whose files clean_comfy already removed."""
    prefixes = [sorted(v["inputs"]["filename_prefix"] for v in D.build_graph("x.png", "tag", True, {"floor": 1}, 0.5,
                                                                               (W, H))[0].values()
                       if "filename_prefix" in v["inputs"]) for _ in range(2)]
    assert all(a.startswith("fp_draft_set/tag/") for a in prefixes[0])
    assert not set(prefixes[0]) & set(prefixes[1])


def test_cache_hit_miss_and_damage(fake):
    cache = fake / "out" / "comfy" / "h"
    a = D.args(cli(fake))
    moge, sam = D.comfy_stage(a, cache, (W, H))
    assert len(FakeComfy.jobs) == 1 and len(sam["pedestal"]) == 2
    FakeComfy.up = False                                          # a complete cache needs no server
    D.comfy_stage(a, cache, (W, H))
    assert len(FakeComfy.jobs) == 1
    FakeComfy.up = True
    D.comfy_stage(D.args(cli(fake, elements=ELEMENTS + ",vase")), cache, (W, H))   # a new element: only its prompt
    g = FakeComfy.jobs[-1]
    assert sam_texts(g) == ["vase:24"] and not any(v["class_type"] == "MoGeInference" for v in g.values())
    D.comfy_stage(D.args(cli(fake, "--threshold", "0.4")), cache, (W, H))          # a new threshold: all SAM, no MoGe
    g = FakeComfy.jobs[-1]
    assert len(sam_texts(g)) == 6 and not any(v["class_type"] == "MoGeInference" for v in g.values())
    meta = cache / D.moge_key() / "done.json"                     # made by another model: MoGe again
    meta.write_text(meta.read_text(encoding="utf-8").replace(D.MOGE_FILE, "moge_1_vitl_fp16.safetensors"),
                    encoding="utf-8")
    D.comfy_stage(a, cache, (W, H))
    g = FakeComfy.jobs[-1]
    assert any(v["class_type"] == "MoGeInference" for v in g.values()) and sam_texts(g) == []
    (cache / D.moge_key() / "points.glb").write_bytes(b"damaged")  # a damaged part is a miss, not a crash
    moge, _ = D.comfy_stage(a, cache, (W, H))
    assert any(v["class_type"] == "MoGeInference" for v in FakeComfy.jobs[-1].values())
    assert np.isfinite(moge["P"]).any()
    n = len(FakeComfy.jobs)
    (cache / "sam" / D.sam_key("pedestal", 24, 0.5) / "mask_000.png").unlink()
    D.comfy_stage(a, cache, (W, H))
    assert len(FakeComfy.jobs) == n + 1 and sam_texts(FakeComfy.jobs[-1]) == ["pedestal:24"]


def test_run_delivers_the_draft_and_cleans_comfy(fake):
    (fake / "comfy/input").mkdir(parents=True)
    (fake / "comfy/input" / "keep.png").write_bytes(b"x")
    assert D.run(cli(fake)) == 0
    out = fake / "out"
    draft = json.loads((out / "set_draft.json").read_text(encoding="utf-8"))
    assert "marks" not in draft
    ref = draft["reference"]
    assert set(ref) == {"image", "anchor", "camera", "kept", "simplified", "lines"}
    assert ref["image"] == (fake / "still.png").resolve().as_posix()
    assert ref["lines"] == (fake / "still.lines.png").resolve().as_posix()          # beside the still, not in --out
    assert ref["kept"] == ["2 pedestal", "1 statue", "1 column", "1 window"] and ref["simplified"] == []
    assert ref["anchor"]["box"] in {b["name"] for b in draft["boxes"]}
    lines = cv2.imread(ref["lines"], cv2.IMREAD_UNCHANGED)
    assert lines.shape == (H, W, 4) and lines[..., 3].any()
    assert np.array_equal(lines, cv2.imread(str(out / "lines_still.png"), cv2.IMREAD_UNCHANGED))
    for f in ("overlay.png", "report.md", "moge/points.ply", "moge/intrinsics.json", "sam/boxes.json",
              "sam/counts.json", "sam/pedestal_0.png"):
        assert (out / f).is_file(), f
    counts = json.loads((out / "sam" / "counts.json").read_text(encoding="utf-8"))
    assert counts["pedestal"] == {"detected": 2, "kept": 2, "dropped": 0}
    assert counts["floor"] == {"detected": 1, "role": "plane helper"}
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "## Inventory" in report and "## Match-frame check" in report and "facing 0 looks toward -Y" in report
    assert "floor: " in report and "SAM floor mask" in report
    assert not (fake / "comfy/input" / f"fp__draftset__{D.image_hash(fake / 'still.png')}.png").exists()
    assert (fake / "comfy/input" / "keep.png").exists()           # only this run's files are removed


def test_run_rotated_jpeg_gets_an_upright_copy(fake):
    from PIL import Image
    up = cv2.imread(str(fake / "still.png"))[..., ::-1]
    exif = Image.Exif()
    exif[0x0112] = 6                                              # stored turned; shown rotated 90 deg clockwise
    Image.fromarray(up).transpose(Image.Transpose.ROTATE_90).save(fake / "turned.jpg", exif=exif, quality=95)
    assert D.run(cli(fake, image="turned.jpg")) == 0
    pad = next(v for v in FakeComfy.jobs[-1].values() if v["class_type"] == "SolidMask")["inputs"]
    assert (pad["width"], pad["height"]) == (W, H)                # sized from the upright still, as LoadImage sees it
    ref = json.loads((fake / "out" / "set_draft.json").read_text(encoding="utf-8"))["reference"]
    assert ref["image"].endswith("turned.upright.png") and cv2.imread(ref["image"]).shape[:2] == (H, W)


def test_run_exit_codes(fake, capsys):
    assert D.run(cli(fake, anchor="vase=0.5", elements=ELEMENTS + ",vase", out="o1")) == 1   # anchor never detected
    assert "NOT SOLVED" in (fake / "o1" / "report.md").read_text(encoding="utf-8")
    assert not (fake / "o1" / "set_draft.json").exists()
    FakeComfy.up = False
    assert D.run(cli(fake, out="o2")) == 2
    assert "not answering" in capsys.readouterr().err
    FakeComfy.up, FakeComfy.weights = True, False
    assert D.run(cli(fake, out="o3")) == 2
    assert "hf.exe download Comfy-Org/MoGe" in capsys.readouterr().err
    FakeComfy.weights, FakeComfy.fov_text = True, ""
    assert D.run(cli(fake, out="o4")) == 2
    assert "no fov_x value" in capsys.readouterr().err
    FakeComfy.fov_text, FakeComfy.fail = None, True
    assert D.run(cli(fake, out="o5")) == 2
    err = capsys.readouterr().err
    assert "failed at 'Detect " in err and "CUDA out of memory" in err and "more lines" not in err
    assert json.loads((fake / "o5" / "comfy" / "error.json").read_text(encoding="utf-8"))["exception_message"]
    assert D.run(cli(fake, anchor="pedestal")) == 2               # malformed argument
    assert D.run(["--image", str(fake / "still.png")]) == 2       # argparse: required arguments missing


def test_clean_comfy_removes_only_this_run(tmp_path, monkeypatch):
    D.clean_comfy("fp__draftset__abc.png", "abc")  # no folder of ComfyUI's is known: nothing to do
    monkeypatch.setenv("BARSHEET_COMFY_HOME", str(tmp_path))
    (tmp_path / "input").mkdir()
    for f in ("fp__draftset__abc.png", "other.png"):
        (tmp_path / "input" / f).write_bytes(b"x")
    for tag in ("abc", "def"):
        (tmp_path / "output" / "fp_draft_set" / tag).mkdir(parents=True)
    D.clean_comfy("fp__draftset__abc.png", "abc")
    assert sorted(p.name for p in (tmp_path / "input").iterdir()) == ["other.png"]
    assert [p.name for p in (tmp_path / "output" / "fp_draft_set").iterdir()] == ["def"]
    D.clean_comfy(None, "def")
    assert not (tmp_path / "output" / "fp_draft_set").exists()       # the empty parent goes too


def test_slugs_collide_and_anchor_matches_by_slug():
    assert D.slug("Oil-Lamp") == D.slug("oil lamp") == D.slug("oil_lamp") == "oil_lamp"
    with pytest.raises(D.Usage, match="twice"):
        D.parse_elements("oil lamp,oil-lamp")
    assert D.parse_anchor("oil-lamp=0.5", ["oil lamp"]) == ("oil lamp", 0.5)
    assert D.sam_prompt("oil lamp", 1) == "oil lamp" and D.sam_prompt("oil lamp", 3) == "oil lamp:3"
    assert D.sam_key("oil lamp", 3, 0.5) != D.sam_key("oil lamp", 3, 0.4)


SERVER = "http://127.0.0.1:8000"            # not "localhost": on this box that name costs 2 s per request


def _server(url=SERVER):
    try:
        urllib.request.urlopen(url + "/system_stats", timeout=3).read()
        return True
    except OSError:
        return False


@pytest.mark.skipif(not _server(), reason="ComfyUI is not answering on :8000")
def test_graph_matches_live_node_specs():
    graph, ids = D.build_graph("x.png", "test", True, {"column": 24, "floor": 1}, 0.5, (1344, 768))
    with urllib.request.urlopen(f"{SERVER}/object_info", timeout=120) as r:
        spec = json.loads(r.read())
    for node in graph.values():
        assert node["class_type"] in spec, f"{node['class_type']} is not registered"
        inputs = spec[node["class_type"]]["input"]
        names = set(inputs.get("required", {})) | set(inputs.get("optional", {}))
        for key in node["inputs"]:
            assert key.split(".")[0] in names, f"{node['_meta']['title']}: input {key} not in {sorted(names)}"
    assert {"glb", "mask", "normal", "depth", "fov_x", "fov_y", "focal_px", "sam_save_column", "sam_boxes_floor"} <= set(ids)
