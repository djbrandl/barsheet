# Pre-vis: command, what the director receives, Blender traps

## Command

```
"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup ^
  --python scripts/blender/previs_run.py -- --plan <plan.md> --cast <cast.json> [--set <set.json>] ^
  --out projects/<p>/previs/<sid>/v001 [--song <song.mp3> --song-start <s>] [--theater] [--force] ^
  [--stage projects/<p>/previs/<sid>/stage_vNNN.json] [--project <p> --sid <sid>]
python scripts\film_production\review_site\serve.py projects\<p>\previs\<sid>\v001   (the review site)
```

- **`--stage`:** the layer saved on the live stage (skill **director-stage**: an existing version open in Blender,
  cameras and blocks re-directed in seconds, checked, saved). Its cameras and blocks win over the set file's; shape
  and rules in house-rules `## Stage layer`. Use the stage for camera and blocking notes on a version that already
  exists, instead of a file edit and a full run per note.
- **Exit codes** are the same as blender-blockout's:
  - 0 means delivered.
  - 1 means the audit has problems and the animatic was refused, or the MP4 check failed.
  - 2 means a contract or usage error. The message names the file, the key and the fix.
  - 3 means an unexpected crash, with the traceback printed. Nothing in the folder is a delivery.
- **Version folder:** `--out` must be new or empty. One run is one version, and nothing is ever overwritten.
- **`--force`:** renders the animatic past audit problems. BUILD_NOTES then says so, and the director must be
  told which problems were forced.
- **Smoke test:** `scripts\blender\tests\previs_smoke\run_smoke.cmd`. It takes about 30 s and covers 3 shots, 2
  figures, a room, a bar-click song and a match frame against a synthetic location still (`reference.png`).
- **Orbit into the reference:** `scripts/blender/previs_orbit.py` shows the director the grey set against the
  location still it was built from: one camera turns round the room and lands on the still's camera, under the
  still. `--still` renders only the landing frame as a match-frame sheet, the fast loop for tuning the set and its
  reference camera. Command and outputs: house-rules `## Tools`.
- **Draft the set from the still:** `scripts/film_production/draft_set.py` runs MoGe-2 and SAM 3.1 on the running
  ComfyUI and writes `set_draft.json` (boxes, camera, anchor, inventory; no marks), an overlay and a report. It is a
  first draft for step 3, never a finished set. Command and outputs: house-rules `## Tools`.

## What the director receives

From the version folder:
- `contact_sheet_v001.png`: one stamped still per shot (shot, lens, camera height class and metres, size, seconds, move: intent).
- `floor_plan_v001.png`: cameras with field of view and labels, the action line in red, journeys in green.
- `ab/<id>_ab_v001.png`: lens A/B at equal subject size for every non-neutral shot.
- `match_frame.png` and `match_frame.json`, when the set file has a `reference` block. The sheet shows the location
  still, the grey set from the still's camera, and a 50/50 blend of the two, stamped with the scale anchor and the
  camera. A reference with `lines` adds a fourth panel: the grey set under the still's line drawing. It proves
  the grey set is that room before any shot camera is judged.
- `animatic_v001.mp4` (clean) and `animatic_burnin_v001.mp4` (file, shot and frame burned in), both with the song.
- `shotlist.md`, `BUILD_NOTES.md` (measured, match frame, cheated, chosen by rule, looked at, human calls).
- `stills/` (clean), `thumbs/` (stamped), `audit.json`, `shots.json`, `previs_v001.blend`.
- `review/`: the review site, written by the run whenever there is an animatic (pass `--project` and `--sid` so its
  notes can go to the ledger). It plays the animatic with the song (M), a cut list that seeks, a timeline with shot
  boundaries and note pins, frame steps, speeds and a shot loop (L). A note (N) is pinned to the shot and frame with a
  thumbnail and saved at once. Its tabs hold the shot list and build notes, the audit (rows seek), the stamped stills,
  the contact sheet, floor plan and A/B sheets, a beats checklist ("reads on screen", marked at a frame) and a compare
  against a sibling version folder (v001 beside v003). The characters on/off toggle swaps to the set-only animatic
  (`animatic_env_vNNN.mp4`, cut from `stills_env/`): every pre-vis version renders its stills and animatic twice, with the
  block figures and set-only (director's rule 2026-11-02). `?` lists every key.

Open it with `python scripts/film_production/review_site/serve.py projects/<p>/previs/<sid>/vNNN`. The notes file
is `projects/<p>/previs/<sid>/notes_vNNN.json`, beside the version folder and never inside it: the ledger hashes the
folder, so a file added to it after registering breaks `fp verify`. The site is built before registering and is part
of the hashed folder; never rebuild it after that.

Register the folder, then record the director's verdict and timed notes (the site's "Send to ledger" runs the same
`fp note`, one per note, with its time):

```
python scripts/film_production/fp.py art <project> <sid> previs add projects/<p>/previs/<sid>/v001 --note "..."
python scripts/film_production/fp.py note <project> <sid> previs v1 --text "hold sh020 a bar longer" --t 4.5
python scripts/film_production/fp.py review <project> <sid> previs v1 approve|reject --note "..."
```

The ledger's `vN` is its own counter, so a refused run's folder (v002) never becomes a ledger version. A rhythm
or staging note sends the scene back through this stage, as a plan edit or a set file edit, into the next
version folder. A beat note goes back to cinematic-director.

## Blender 5.2 traps (hit on 5.2.3 LTS)

- **The MP4 writer works.** The toolkit's `bx_review.playblast` writes H.264 directly once media type is set
  to `VIDEO` before `FFMPEG`. The clay scripts' note "this build has no video writer" is stale. They read the
  format list while the media type was still IMAGE, and that list shows FFMPEG only after media type VIDEO. The
  smoke animatic came out at 1280x720, 24/1 fps, 192 frames, 8.000 s, with AAC audio of 8.000 s.
- **A Python error in a `--python` script still exits Blender with code 0.** The runner catches its own errors
  and calls `sys.exit` with 0, 1 or 2, verified from the shell.
- **Blender's Python writes `__pycache__` into every imported folder**, including the vendored toolkit. Both the
  runner and the adapter set `sys.dont_write_bytecode`.
- **The toolkit inks floor-plan labels on the 0.09 previs world.** Labels for cameras outside the set vanish
  there. The adapter renders the plan on a mid-grey ground and restores the world afterwards.
- **`--factory-startup` brings its own cube, light and camera scene.** The runner removes it in background
  mode, so the saved .blend holds only the previs and edit scenes.
- The toolkit already handles the rest; see its SKILL.md "Blender 5.2 notes". That covers `render.opengl`
  failing headless, `keyframe_insert` ignoring the stepped preference, stale `frame_set` on a non-window scene,
  and markers binding only through `marker.camera`.
