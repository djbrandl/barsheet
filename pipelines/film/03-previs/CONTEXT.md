# Assets: pre-vis, then blockout

The pre-vis is for me to judge idea and rhythm (contact sheet, animatic). The blockout is the guide clip the video model copies. Blocks and cameras move; limbs are never keyed. An animatic is never handed to a video model.

Both: `pipelines/film/03-previs/stage.md` (ledger side).

| Doing | Load | Then, only when needed |
|---|---|---|
| Pre-vis build | `pipelines/film/03-previs/previs.md`, `pipelines/film/03-previs/previs-run.md` | `pipelines/film/03-previs/references/previs-rules.md` (defaults, cast, stage layer); `pipelines/film/03-previs/references/previs-set-json.md` (writing a set file); `pipelines/film/03-previs/references/previs-outputs-tools.md` (output folder, draft-set and orbit tools) |
| Rebuild a scene as its next version | agent **previs-rebuild** (Sonnet): it reports facts, I look | |
| Re-direct a camera or a block path live | `pipelines/film/03-previs/live-stage.md` | |
| Blockout build | `pipelines/film/03-previs/blockout.md`, `pipelines/film/03-previs/blockout-build.md` | `pipelines/film/03-previs/references/blockout-rules.md` (formats, cast and set, cut types); `pipelines/film/03-previs/references/blockout-qc.md` (an audit problem) |
| A blockout the director made by hand on the desk (3D Blockout) | `pipelines/film/references/desk.md`, "3D Blockout: a scene blocked by hand" | the same files as a Blender one: guide, cut list, hand-off sheet |
| Blockout review and hand-off | `pipelines/film/03-previs/blockout-review.md` | |

- **Tools:** `scripts/blender/previs_run.py`, `scripts/blender/blockout_run.py` (headless Blender 5.2). A build needs my go.
- **Files inside a version folder are always named `_v001`** (`animatic_v001.mp4`, `previs_v001.blend`); the folder carries the version.
- **Done when:** the audit has no problems, a frame sheet was watched in time, and I have been handed the file; the same again for the blockout. Nothing waits for my approval.
- **Craft:** `pipelines/film/references/craft/CONTEXT.md`, this step's rows.
- **Do NOT load:** pre-vis and blockout files together; the vendored toolkit under `scripts/blender/vendor/` unless a file here sends you there.
