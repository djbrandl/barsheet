# Pre-vis: output folder and tools

## Output folder (one run = one version)

`projects/<p>/previs/<sid>/vNNN/`, new or empty. A run into a folder that already holds files exits 2 and touches
nothing.

| File | What |
|---|---|
| `audit.json` | `{problems, warnings, rows}` from `P.audit`; the gate is `problems == []` |
| `stills/<id>_v001.png` | clean stills, the animatic's source and a paint-over base |
| `thumbs/<id>_v001.png` | the same stills stamped: shot, lens, camera class and metres, size, seconds, move: intent |
| `contact_sheet_v001.png` | the thumbs tiled, up to 4 per row |
| `floor_plan_v001.png` | top view: camera cones, field of view, labels, action line (red), journeys (green) |
| `ab/<id>_ab_v001.png` | lens A/B sheet per non-neutral shot (with the single-lens frames beside it) |
| `match_frame.png` | only with a set `reference`: stamp strip (anchor, camera) over still / grey set from the still's camera / 50/50 blend (/ grey + the still's lines, with `lines`) |
| `match_frame.json` | only with a set `reference`: image path as written in the set, resolved path, image and render size, camera and aim point, anchor and measured size; the ledger reads its resolved path |
| `animatic_v001.mp4`, `animatic_burnin_v001.mp4`, `animatic_env_v001.mp4` | every shot plays its block motion and camera move with the song; env = the same cut with every figure hidden; H.264 1280x720 24 fps, AAC when a song is given; absent when the audit refused |
| `shotlist.md` | beats plus the shot table with measured size, lens, height and edit in/out (`P.shot_list_markdown`) |
| `shots.json` | the shot table with each camera's location, rotation, lens and aim: blender-blockout's input |
| `BUILD_NOTES.md` | measured (audit rows, ffprobe facts), match frame (with a reference), cheated or placed by hand, chosen by rule, files, the look list, human calls; the agent appends `## Looked at` |
| `previs_v001.blend` | the `01_blend` previs scene and the `01_edit` animatic scene |
| `review/` | the director's review site (`index.html`, `app.js`, `style.css`, `data.json`; `scripts/film_production/review_site/build_site.py`), written by the run when there is an animatic; regenerated with the version, never hand-edited |

The director's notes from the site go to `notes_<folder>.json` BESIDE the version folder
(`projects/<p>/previs/<sid>/notes_vNNN.json`), never inside it, and no rebuild ever writes them. The site is built
before the folder is registered, so the ledger's hash covers it; never rebuild a registered version's site.

## Tools

- **Orbit into the reference** (needs a set `reference` aimed at a box or a point; renders the set alone):
  `blender --background --factory-startup --python-exit-code 3 --python scripts/blender/previs_orbit.py -- --set
  <set.json> --out <folder> [--seconds 14] [--hold 2] [--fps 24] [--aim <box | x,y,z>] [--still] [--force]`
- **`--aim`:** the orbit's starting look-at, eased to the reference aim over the turn. A box name means the box's
  centre at 0.4 of its height; `x,y,z` is a point (`--aim=-3,2,1` for a
  leading minus). Default: the footprint centre 1.5 m up. An unknown box exits 2.
- **Orbit outputs:** `orbit_v_reference.mp4` (the still on top, the grey orbit below at the still's size capped 1344
  wide, H.264 crf 18, stamped with the anchor and camera, the hold ending "| MATCH"), `orbit/frame_NNNN.png` and
  `orbit.json` (render size, frames, camera path, reference as resolved, landing and MP4 checks); `--still` writes
  `orbit_still.png` (as `match_frame.png`) and `orbit.json` instead. `--out` is new or empty unless `--force`, which
  rewrites the tool's files in place. Exit codes are the runner's; 1 is a reference audit problem (nothing rendered)
  or a failed MP4 check.
- **Draft the set from the still** (step 3; ComfyUI running on :8000, MoGe-2 and SAM 3.1 weights on disk):
  `<comfy_home>\.venv\Scripts\python.exe scripts\film_production\draft_set.py --image <still> --elements "column,window,pedestal"
  --anchor "pedestal=1.1" --out <folder> [--max-per-element 24] [--threshold 0.5] [--server http://127.0.0.1:8000]
  [--wall auto|+y|none] [--keep-comfy] (`--wall none` for outdoor stills: no main wall, nothing is discarded as "behind" it)` (127.0.0.1, not localhost: here that name costs 2 s per request)
- **How it reads the still:** MoGe-2 gives the camera (lens = 36 x fx), a metric point map and normals; SAM 3.1
  detects each element (one prompt per element). The floor and main wall are plane fits; the room frame is Z up, the
  main wall at +Y facing -Y, the origin on the floor at the camera's x halfway to the wall. Elements whose base meets
  the floor are measured on it; an element resting on another stands on it; window, door, doorway and arch go onto
  the wall; chandelier hangs at MoGe's depth. Then everything is scaled so the anchor element's median height is the
  given metres. `--wall +y` picks the wall the camera faces most squarely instead of the largest one; the report
  hints at it when the auto pick sits more than 30 deg off the camera's view. Wall, floor and wall-mounted depths are
  metres after the scale.
- **Draft outputs** (`--out` is rewritten in place): `set_draft.json` (boxes, `reference` with image, anchor,
  camera, `kept` = the inventory lines "N element", `simplified` = [], `lines`); `report.md` (inventory with counts
  per element, planes and residuals, camera, anchor scale, every box, dropped detections and why, warnings,
  parameters, the match-frame check command); `overlay.png` (the still's line segments, the solved horizon, each
  detection boxed and named, the anchor green, drops red); `lines_still.png`; `moge/` (depth, normals, mask,
  `points.ply`, `intrinsics.json`); `sam/` (masks, `boxes.json`, `counts.json`).
- **Beside the still** (the stable paths `reference.image` and `reference.lines` name, so a re-run into `--out` and a
  copy to scenes/ both keep resolving): `<stem>.lines.png`, and `<stem>.upright.png` only when the still carries an
  EXIF rotation (Blender ignores it; `reference.image` then names the upright copy).
- **Cache:** ComfyUI's results are cached in `<out>/comfy/<image hash>/`, one folder per part keyed by the graph
  version, the model and (SAM) prompt, threshold and refine passes; a part made with other settings, or damaged, is
  recomputed, and a complete cache needs no server or GPU. A failed ComfyUI job prints the node and its first error
  line and leaves the full error in `<out>/comfy/error.json`. ComfyUI's own copies (its `input/fp__draftset__*`,
  `output/fp_draft_set/`) are removed after each run unless `--keep-comfy`.
- **The draft has no marks**, so it is not a valid set.json: copy it to the scene's set.json, add the marks (and
  `line`), simplify by hand, then run step 4. Counts are detections, not verified objects: check them on overlay.png.
- **Draft exit codes:** 0 draft delivered; 1 geometry not solved (no floor or wall plane, or no anchor instance;
  report.md says why, no set_draft.json); 2 usage error, ComfyUI not answering or a ComfyUI run failed, or weights
  missing (the message prints the download); 3 unexpected crash.
