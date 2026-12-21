# Research: draft the pre-vis set from one location still (2026-11-01)

Packet: MoGe-2 + SAM 3.1 + plane fits + one scale anchor -> `set_draft.json` for blender-previs.
Read-only research. Nothing installed, no model run. Local facts verified against the live server
(`/object_info` on :8000, fetched 2026-11-01) and the Desktop core source
(`C:\Users\djbra\ComfyUI-Installs\ComfyUI\ComfyUI`, core 0.38).

## Decisions (recommended)

1. **Run MoGe inside ComfyUI, not as a pip package.** Core 0.38 ships native MoGe nodes
   (`LoadMoGeModel`, `MoGeInference`, `MoGeRender`, `MoGePointMapToMesh`, `MoGeGeometryToFOV`,
   `comfy_extras/nodes_moge.py`); they are registered on the running server today and load MoGe-1, -2 and -3.
   The upstream `moge` package would pull `gradio>=6`, `opencv-python-headless` (a second OpenCV beside the
   venv's) and FlexGEMM built from git on Triton into the Desktop venv. Native = zero install, same server and
   VRAM manager as SAM 3.1, one graph, one queue. This replaces the packet's "venv python for MoGe": the venv
   python runs the script and all geometry, ComfyUI runs both models.
2. **Weights:** `moge_2_vitl_normal_fp16.safetensors` (661,859,924 bytes, MIT) from HF `Comfy-Org/MoGe`,
   folder `geometry_estimation/`, into `models/geometry_estimation/` (folder exists, empty; the loader's option
   list is empty today). The filename cache is mtime-checked, so no restart. **Not downloaded: needs the go**
   (new model, outside the "models we have" pre-approval). MoGe-3 ViT-L (`moge_3_vitl_fp16.safetensors`,
   740,652,334 bytes) is a same-node drop-in for an A/B; keep MoGe-2 as the default.
3. **Point map out of ComfyUI with stock nodes only:** `MoGeInference(apply_mask=false)` ->
   `MoGePointMapToMesh(decimation=1, discontinuity_threshold=0, texture=false)` -> `SaveGLB`. Verified in code:
   with every point finite and threshold 0 the mesh keeps one vertex per pixel in row-major order, UV =
   (col/(W-1), row/(H-1)) with no flip, float32 written as-is; the node multiplies by (1,-1,-1) into glTF, so
   `P_cv = V * (1,-1,-1)`. FOV/focal via `MoGeGeometryToFOV` -> `PreviewAny` (text in /history). Validity mask
   and normals via `MoGeRender` -> `SaveImage`. No custom node. Fallback only if the GLB route misbehaves: a
   ~30-line output node that writes the MOGE_GEOMETRY dict to .npz.
4. **SAM: one text encode + one `SAM3_Detect` per element, with a `:N` suffix.** A plain `CLIPTextEncode`
   yields **at most one detection per prompt** (`nodes_sam3.py:38`); `"column:24"` raises the cap to 24
   (`sam3_clip.py:30`). Commas split one encode into several prompts whose detections come back merged and
   unlabelled, so never put two elements in one encode.
5. **Geometry: MoGe gives the camera and two planes; boxes come from casting mask pixels onto those planes.**
   Per-pixel depth on an illustration is the least trustworthy output; FOV and two large planes are robust
   aggregates. MoGe points stay as the cross-check and the only source for hanging elements.
6. **No new Python deps.** numpy RANSAC (about 20 lines) + `trimesh.points.plane_fit` + `skimage.measure.ransac`
   (`LineModelND`) + `cv2.fitLine` / `cv2.projectPoints` / `cv2.createLineSegmentDetector`. open3d 0.20.0 has a
   cp312 win_amd64 wheel (PyPI, 2026-09-16) but nothing here needs it. `pygltflib` is already in the venv.
7. **Room origin (lead to confirm):** on the floor at the camera's x, halfway between the camera's ground point
   and the main wall foot. Camera lands at (0, -D/2, h), wall face at y = +D/2. Reason: the visible action floor
   lies between camera and wall, so marks near (0,0) are in frame, and it matches the set.json example (camera
   at -Y, back wall at +Y). The packet's alternative: origin under the camera, camera at (0, 0, h).

## 1. MoGe-2 facts

- Repo `github.com/microsoft/MoGe`: code MIT (DINOv2 parts Apache-2.0); weights MIT per the HF card of
  `Comfy-Org/MoGe`. MoGe-2 paper arXiv 2507.02546 (2025-07-03, NeurIPS 2025). MoGe-3 released 2026-08-18
  (README news), paper arXiv 2607.17967.
- Upstream HF ids: `Ruicheng/moge-2-vitl-normal` (331M, metric + normal), `moge-2-vitl` (326M, no normal),
  `moge-2-vitb-normal` (104M), `moge-2-vits-normal` (35M), `moge-3-vitl` (370M), `moge-3-vitg` (1.25B),
  `moge-vitl` (v1, no metric). Comfy-Org fp16 repacks: moge_1_vitl, moge_2_vitl_normal, moge_3_vitl,
  moge_3_vitg (2,501,605,198 bytes). Repo created 2026-05-13, last modified 2026-09-23.
- Upstream install (fallback only): `pip install git+https://github.com/microsoft/MoGe.git` (py >= 3.10,
  numpy >= 2, torch >= 2.4, gradio, utils3d-moge/pipeline/flex-gemm git pins; Windows not mentioned). API:
  `MoGeModel.from_pretrained("Ruicheng/moge-2-vitl-normal").infer(img_3HW_0to1)` (`moge.model.v2`) ->
  `points` (H,W,3), `depth`, `mask`, `intrinsics` (3,3), `normal`. Native core `MoGeModel.infer`
  (`comfy/ldm/moge/model.py:355`) returns the same keys, metric scale applied (`:412`), on the Desktop's own
  torch 2.10+cu130 / numpy 2.3.5 / py3.12 (nodes registered live). Core's v3 refiner needs no FlexGEMM.
- **Conventions:** points and normals in the OpenCV camera frame, x right, y down, z forward, metres
  (MoGe-2/3). Intrinsics normalised: fx by width, fy by height, cx = cy = 0.5. Normals only on `-normal` v2 and
  all v3. Aspect ratio 2:1 to 1:2 (docs); our still is 1344x768 (1.75), inside.
- **Lens on the house 36 mm horizontal sensor:** `lens_mm = 36 * K[0,0] = 18 / tan(fov_x / 2)`.
- VRAM: not published; ViT-L fp16 weights 0.66 GB, 60 ms/image on A100/3090 fp16 (README). No 5090 concern.
- **Node packs:** native supersedes; `kijai/ComfyUI-MoGe` is v1 only (no metric), depth image + mesh, no point
  map/FOV socket. Native `MOGE_GEOMETRY` (`nodes_moge.py:23`) leaves the graph only as mesh, images, FOV floats.

## 2. Alternatives (fallback only)

- **Apple Depth Pro** (ICLR 2025; HF `apple/DepthPro`, 2024-10-03): metric depth + `focallength_px`. Weights
  licence `apple-amlr` (research use), no normals, no ComfyUI node, conda py3.9 recipe. Focal second opinion only.
- **Depth Anything V2 metric:** indoor (Hypersim, 20 m) / outdoor (VKITTI2, 80 m) heads; no focal or intrinsics,
  so points need an FOV from elsewhere. Small Apache-2.0, Base/Large CC-BY-NC-4.0. Not installed (only relative
  depth preprocessors are).
- **PerspectiveFields** (CVPR 2023, arXiv 2212.03239): roll, pitch, vFOV (+ principal point), no depth; trained on
  photos; licence not verified. Camera cross-check only; section 5's vanishing-point check covers it dep-free.
- **Depth Anything 3** is also native in core 0.38 (`LoadDA3Model`, `DA3Inference`), no weights on disk. Second
  native fallback if MoGe fails on illustration; not researched further.
- **Why MoGe-2 stays the pick:** one pass gives intrinsics, metric point map and normals, MIT, already native.
  MoGe-3 is a same-node swap whose gain is fine detail; its metric scale comes from MoGe-2 (paper).

## 3. SAM 3.1 through the API (verified against live object_info)

- The text node is plain **`CLIPTextEncode`** fed by output 1 (CLIP) of
  `CheckpointLoaderSimple(sam3.1_multiplex_fp16.safetensors)`. Same pattern as
  `scripts/digital_double/graphs.py:59` (`mask_graph`).
- Prompt syntax (`comfy/text_encoders/sam3_clip.py:30`): `"<name>:<max>"`, 32 tokens max, parentheses
  stripped. `SAM3_Detect` resizes to 1008x1008 internally and returns masks at input size.
- Outputs: `masks` MASK, shape [N,H,W] with `individual_masks=true`; `bboxes` is `list[list[dict]]` (per frame)
  of `{x, y, width, height, score}` in input pixels. Masks and boxes share one order (score descending,
  `nodes_sam3.py:223`). `PreviewAny` json-dumps the boxes into `/history` -> `outputs[id].text[0]`. `SaveImage`
  writes the N masks in batch order. N = 0 gives an empty batch: take the count from `[[]]` (empty-batch save
  not exercised).
- Reuse `Comfy` (`scripts/digital_double/common.py:240`) and `G` (`graphs.py:38`) via `sys.path.insert`, as
  `side_by_side.py` does. Gaps: pass an explicit upload name (default prefix `dd__`); `output_files` skips
  SaveGLB's `"3d"` key (`nodes_save_3d.py:605`), so read it directly.

Minimal API graph (one queue; repeat the `column` block per element plus `floor` and `wall`):

```json
{
 "1":  {"class_type": "LoadImage", "inputs": {"image": "fp__draftset__dance_hall_gold.png"}, "_meta": {"title": "Load Still"}},
 "2":  {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "sam3.1_multiplex_fp16.safetensors"}, "_meta": {"title": "SAM 3.1 Model"}},
 "3":  {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 1], "text": "column:24"}, "_meta": {"title": "Prompt column"}},
 "4":  {"class_type": "SAM3_Detect", "inputs": {"model": ["2", 0], "image": ["1", 0], "conditioning": ["3", 0],
        "threshold": 0.4, "refine_iterations": 2, "individual_masks": true}, "_meta": {"title": "Detect column"}},
 "5":  {"class_type": "MaskToImage", "inputs": {"mask": ["4", 0]}, "_meta": {"title": "Masks column"}},
 "6":  {"class_type": "SaveImage", "inputs": {"images": ["5", 0], "filename_prefix": "fp_draft_set/dance_hall_gold/sam_column"}, "_meta": {"title": "Save column"}},
 "7":  {"class_type": "PreviewAny", "inputs": {"source": ["4", 1]}, "_meta": {"title": "Boxes column"}},
 "10": {"class_type": "LoadMoGeModel", "inputs": {"model_name": "moge_2_vitl_normal_fp16.safetensors"}, "_meta": {"title": "MoGe-2 Model"}},
 "11": {"class_type": "MoGeInference", "inputs": {"moge_model": ["10", 0], "image": ["1", 0], "resolution_level": 9,
        "fov_x_degrees": 0.0, "batch_size": 1, "force_projection": true, "apply_mask": false, "refine_steps": 0}, "_meta": {"title": "Run MoGe"}},
 "12": {"class_type": "MoGePointMapToMesh", "inputs": {"moge_geometry": ["11", 0], "batch_index": 0, "decimation": 1,
        "discontinuity_threshold": 0.0, "texture": false}, "_meta": {"title": "Point Map Grid"}},
 "13": {"class_type": "SaveGLB", "inputs": {"mesh": ["12", 0], "filename_prefix": "fp_draft_set/dance_hall_gold/points"}, "_meta": {"title": "Save Point Map"}},
 "14": {"class_type": "MoGeRender", "inputs": {"moge_geometry": ["11", 0], "output": "mask"}, "_meta": {"title": "Valid Mask"}},
 "15": {"class_type": "SaveImage", "inputs": {"images": ["14", 0], "filename_prefix": "fp_draft_set/dance_hall_gold/moge_mask"}, "_meta": {"title": "Save Valid Mask"}},
 "16": {"class_type": "MoGeRender", "inputs": {"moge_geometry": ["11", 0], "output": "normal_opengl"}, "_meta": {"title": "Normals"}},
 "17": {"class_type": "SaveImage", "inputs": {"images": ["16", 0], "filename_prefix": "fp_draft_set/dance_hall_gold/moge_normal"}, "_meta": {"title": "Save Normals"}},
 "18": {"class_type": "MoGeRender", "inputs": {"moge_geometry": ["11", 0], "output": "depth_colored"}, "_meta": {"title": "Depth Preview"}},
 "19": {"class_type": "SaveImage", "inputs": {"images": ["18", 0], "filename_prefix": "fp_draft_set/dance_hall_gold/moge_depth"}, "_meta": {"title": "Save Depth"}},
 "20": {"class_type": "MoGeGeometryToFOV", "inputs": {"moge_geometry": ["11", 0], "axis": "horizontal", "unit": "degrees"}, "_meta": {"title": "Camera FOV"}},
 "21": {"class_type": "PreviewAny", "inputs": {"source": ["20", 0]}, "_meta": {"title": "FOV x deg"}},
 "22": {"class_type": "PreviewAny", "inputs": {"source": ["20", 1]}, "_meta": {"title": "Focal px"}}
}
```

Decoding: normals `n_cv = (2*rgb - 1) * (1, -1, -1)` (the OpenGL render flips y and z); 8-bit is fine for plane
seeding. Check the GLB vertex count equals H*W; if not, place vertices by their UVs.

## 4. Geometry recipe (venv python; camera frame first)

Ray for column c, row r: `d = (((c+0.5)/W - 0.5)/fx_n, ((r+0.5)/H - 0.5)/fy_n, 1)`. Hit on plane `n.p = k`:
`p = d * k / (n.d)`. `tau` = 1% of the median floor depth (scale-free).

- **(a) Floor.** Candidates: SAM `floor` mask AND MoGe-valid AND normal within 25 deg of camera-up (-y); if SAM
  finds no floor, the bottom 30% of rows with the same normal test. numpy RANSAC (500 iterations, 3-point
  planes, inliers |n.p - k| < tau), refined on the inliers with `trimesh.points.plane_fit`. Flip n so the
  camera is on the positive side; camera height h0 = the camera's distance to the plane. Exit 2 when inliers
  are under 60% of candidates or h0 <= 0.
- **(b) Main wall.** Candidates: SAM `wall` mask plus the masks of wall-mounted elements (window, doorway),
  minus floor inliers, normals with |n.n_floor| < 0.25. Project onto the floor plane (2D basis e1, e2) and fit
  the wall foot line with `skimage.measure.ransac(pts2d, LineModelND, min_samples=2, residual_threshold=tau)`;
  the wall is perpendicular to the floor by construction. Re-run on the outliers to report a second wall; the
  main wall is the line with the most inliers.
- **(c) Room frame.** Z = floor normal. Y = horizontal unit vector from the camera's ground point toward the
  wall line, perpendicular to it. X = Y x Z (right-handed). R = rows [X; Y; Z]. Origin O per decision 7.
  `p_room = R @ (p_cam - O)`.
- **(d) Camera.** `loc = -R @ O`. Aim = loc + `R @ (0,0,1)` * t, t = median z of the centre 1% of pixels (the
  surface the optical axis hits). `lens = 36 * fx_n`. Roll = `atan2(n_x, -n_y)` of the floor normal in camera
  frame; set.json has no roll (aim + world up), so warn above 1 deg. MoGe's principal point is the centre,
  the same as a Blender camera with shift 0. Portrait stills also need a horizontal sensor fit at 36 mm in
  Blender (check the toolkit's sensor_fit).
- **(e) Elements.** Per SAM instance: `cv2.erode` 2 px, drop MoGe-invalid pixels and depth-edge pixels (3x3
  depth span > 4%).
  - **Floor-standing** (lowest mask pixels meet the floor): cast the bottom pixel of each mask column onto the
    floor for contact points and width (x p5..p95). Height: cast each column's top pixel, intersect it with
    the vertical plane through that column's contact point, take the median z. This is single-view
    metrology from the floor and the camera only.
  - **Wall-mounted** (window, doorway, door): cast every mask pixel onto the wall plane, x and z p2..p98,
    dims [w, 0.10, h], loc on the wall face; the sill height comes out free.
  - **Hanging** (chandelier): MoGe points only, room-frame p5..p95 per axis, flagged "depth only".
  - Depth (y) is never observed. cyl and sphere: depth = width. Box against the wall: extend to the wall
    face. Free box: max(MoGe y spread p5..p95, 0.2 * width), flagged "depth guessed".
  - rot = 0 for architecture (the frame is wall-aligned); free furniture takes yaw from `cv2.minAreaRect` on
    its xy points. loc = bottom centre; snap z to 0 within tau of the floor.
  - Flag "cut by frame" when the mask touches the image border (that extent is a lower bound). Cross-check
    each box against its own MoGe points (p5..p95); flag disagreement over 25%.
- **Kind.** CLI table (section 7); auto hint: horizontal-normal azimuth spread across a mask > 60 deg = cyl.
- **Repeats.** One group per element. Shared dims = median of the instances; keep per-instance dims only when
  their spread is over 30%, and flag it. Spacing along the wall: s0 = median gap, index k = round((x - x0)/s0),
  `np.polyfit(k, x, 1)` for regular positions. A gap near 2s means one probably hidden: add it and record it
  in kept as inferred. Names `column_01..N`.
- **Distance drift.** `np.polyfit(distance, height, 1)` over identical repeats; if the drift across the
  colonnade exceeds 10% of the median height, warn "scale drifts with distance" and take the group's dims from
  the nearest uncut instances.
- **(f) Anchor.** s = metres / measured size on the axis (median over the anchor element's uncut instances).
  Scale every room coordinate by s: dims, loc, camera loc, aim. Scaling is about the floor origin, so z = 0
  holds; lens is unchanged. Report s; `|s - 1|` is MoGe's own metric error on this still, which on
  illustration is information, not failure.

## 5. Overlay (match-frame lines)

- Still lines: `cv2.createLineSegmentDetector()` (verified present in the venv's OpenCV 4.10; contrib
  `cv2.ximgproc.createFastLineDetector` also present). Keep segments longer than 3% of width; colour A (cyan).
- Horizon = vanishing line of the floor: `l = K_px^-T n`, `K_px = [[fx_n W, 0, W/2], [0, fy_n H, H/2], [0, 0, 1]]`,
  clipped to the frame, yellow. Mark the vanishing points of X and Y with `K_px @ (R^T e)`.
- Boxes: 8 room corners -> camera (`R^T p + O`) -> `cv2.projectPoints` (zero distortion); edges in colour B
  (magenta) with name labels.
- Focal cross-check: vanishing point of the column verticals and one along the wall; for orthogonal
  directions `f_px^2 = -(v1 - c).(v2 - c)`. Report it beside MoGe's focal. Skip when the camera is near level
  (vertical VP at infinity), which is likely on our still.
- Grey render: the same LSD on blender-previs's grey match render, its lines in colour B over the still's
  colour A; misregistration shows as doubled lines. Same pinhole when Blender has 36 mm horizontal fit, shift 0.

## 6. Risks on painted stills (`refs/dance hall gold.png`, 1344x768)

- **No published test of MoGe on paintings or illustration** (searched 2026-11-01); unknown until a first run.
- **Metric scale is meaningless on art;** the anchor overrides it by design. MoGe-2 also shows "scale
  collapse", far structures metrically shrunk (Xiangli, Chen, Tsang, Snavely, "Honey, I Shrunk the Arc de
  Triomphe!", arXiv 2606.02379, 2026-06). The repeat-height regression detects it; floor-plane metrology
  limits the damage.
- **Mirror-polished floor (this still):** column and candle reflections. MoGe may put reflected geometry below
  the floor and SAM `column` may return reflections. Floor RANSAC rejects sub-floor points while the true
  surface dominates the floor mask. Drop instances whose MoGe points sit below z = -0.1 m (pre-scale) or that
  mirror another instance across its foot line.
- **Night windows** (dark, stars) may be marked invalid or pushed far by MoGe. Wall-mounted elements use
  wall-plane casting, never MoGe points.
- **Painted perspective is not one exact pinhole;** the overlay shows the match-frame residual, not hides it.
- **Chandeliers cut by the frame, no ceiling visible:** hanging height is depth-only; leave the ceiling out.
- **SAM on stylised art** may need threshold 0.35 to 0.4 and may merge adjacent columns; counts are "detected".
- **Oblique wall:** the wall recedes left, so the solved camera has a non-zero azimuth. Expected.

## 7. Proposed CLI

```
.venv\Scripts\python.exe scripts\film_production\draft_set.py --image "projects\dnd_mv_dragon_waltz\refs\dance hall gold.png" ^
  --elements "column,window,pedestal,candelabra,chandelier,doorway" --anchor "pedestal=1.1" --out <folder>
  [--anchor-axis z] [--threshold 0.4] [--moge moge_2_vitl_normal_fp16.safetensors] [--max-per-element 24]
```

- Element syntax `name[:kind][:place]`, place = floor, wall or hang. Defaults from a table: column -> cyl/floor;
  window, door, doorway, arch -> box/wall; chandelier -> sphere/hang; anything else -> box/floor. Two SAM
  prompts always run in addition: `floor` and `wall`. Each element goes to SAM as `"<name>:<max>"`.
- **Runs where:** the venv python runs the script (upload, graph, queue, wait, fetch, all geometry, overlay,
  report). ComfyUI :8000 runs MoGe-2 and SAM 3.1 in one graph. Blender does nothing at this step;
  blender-previs reads the `reference` block later and renders the match frame.
- **Outputs in `--out`:** `set_draft.json` (boxes for floor, wall_main and element instances, plus `reference`:
  image, anchor `{box: "pedestal_01", axis, metres, note: "median of N; MoGe said X m"}`, camera
  `{loc, aim: [x,y,z], lens}`, kept, simplified); `moge/` (points.glb raw, points.ply room frame via trimesh,
  depth/normal/mask PNGs, intrinsics.json with fov_x, fov_y, fx_n, fy_n, lens_mm, focal_px, W, H, model);
  `sam/` (`<element>_<k>.png`, sam.json with prompt, threshold, count, scored boxes); `planes.json` (planes,
  inlier shares, h0, roll, second wall); `overlay.png`; `report.md` (inventory per element = the automatic
  `kept` list, anchor s, MoGe metric error, camera, checks pass/fail).
- **Contract gap:** set.json requires `marks` per character; the draft has none until the director adds them.
- **Exit 2** when the anchor element is not detected, the floor fit fails its checks, or the MoGe weights are
  missing (name the file and the HF path).

## Sources (fetched 2026-11-01 unless dated)

- MoGe: https://github.com/microsoft/MoGe (MoGe-3 news 2026-08-18) ; deps .../MoGe/main/pyproject.toml (raw)
- Papers: MoGe-2 https://arxiv.org/abs/2507.02546 (2025-07-03) ; MoGe-3 https://huggingface.co/papers/2607.17967 ;
  scale collapse https://arxiv.org/abs/2606.02379 (2026-06-01, v2 2026-06-26)
- Comfy-Org repack https://huggingface.co/Comfy-Org/MoGe (MIT, sizes via HF tree API) ; docs https://docs.comfy.org/tutorials/utility/moge
- kijai pack https://github.com/kijai/ComfyUI-MoGe (nodes.py: v1 ViT-L, depth image + mesh only)
- Depth Pro https://github.com/apple/ml-depth-pro + https://huggingface.co/apple/DepthPro ; Depth Anything V2
  https://github.com/DepthAnything/Depth-Anything-V2 ; PerspectiveFields https://github.com/jinlinyi/PerspectiveFields ;
  open3d https://pypi.org/pypi/open3d/0.20.0/json (2026-09-16)
- Local code: core `comfy_extras/nodes_moge.py` (:23, :213, :388, :401), `comfy/ldm/moge/model.py` (:355, :412),
  `comfy_extras/nodes_sam3.py` (:38, :223), `comfy/text_encoders/sam3_clip.py` (:30), `comfy_extras/nodes_save_3d.py`
  (:605); repo `scripts/digital_double/common.py:240`, `graphs.py:38,59`.
