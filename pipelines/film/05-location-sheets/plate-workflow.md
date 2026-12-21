# Location plates: the blockout-plate workflow

## Location plates (Assets): the blockout-plate workflow
**Purpose.** A location plate tells the video model what the place looks like. A plate whose framing disagrees with the
guide clip wins over the guide (Seedance and H3 both, 2026-11-04: the bridge, dive and landing shots followed the
Storyboard inspiration stills, not the blockout). So every plate is painted FROM the shot camera it serves: same camera,
horizon and masses as the guide, in the approved look, with no people or creatures. Approved method, director
2026-11-04 ("the 0.8 really nails it").

**Tool.** ComfyUI workflow `krea/krea2_blockout_plate.json` (built by `scripts/workflows/build_krea2_blockout_plate.py`;
card `map/krea/krea2_blockout_plate.md`). Its `🎬 Blockout Shot Depth` node runs Blender on the
blockout .blend and returns, for one shot camera with the figures hidden: a depth map, a shaded void check, a layout
draft and the shot's size. The depth drives the Krea 2 depth Control LoRA on the locked look (Kroma + the project's
style LoRAs + its style text). It saves two plates per run, control 0.8 and 1.0, with an edge overlay and a
plate-vs-blockout wipe.

**Inputs.**
- The APPROVED blockout `.blend` (Assets: the blockout), the shot id (camera `CAM_<shot>`) and a frame (0 = middle of the shot).
- Optional set additions: a JSON of boxes `{name, min, max, becomes}` in metres, plus `hide` (blockout parts they
  replace). Used to close the set where the shot looks into a void; once approved, they belong in the scene's set file
  and the next blockout version, never left as test-only boxes.
- Near clamp in metres (0 = automatic; 15-25 when the subject is far away).
- The layout prompt (written per shot, below) and the look (LoRAs + style text) decided in Storyboard.
- Optional, for a place the blockout has not built: a concept still turned into blocks with
  `scripts/film_production/draft_set.py` (scale from one known-size object). draft_set works in the still's own
  coordinates; aligning its boxes to the blockout is a hand step (a rotation and offset matched on one shared feature,
  as `projects/dnd_mv_dragon_waltz/tests/plaza_loop_2026-11-04/build_plaza.py` did), then they are saved as a set
  additions file.

**The loop, per shot.**
1. Run the node; look at the void check. Blue where the shot should see ground, a far bank, a wall or a skyline = a
   hole: close it with additions boxes and run again ("a bridge to nowhere" otherwise; lessons.md 2026-11-04).
2. Write the plate layout from the draft: where each mass sits in frame, how big, how far, ending "No people." Name
   the place, never "a grand X" as the subject: Krea paints a named subject huge and close.
3. Queue; pick between 0.8 (big, near structures: the bridge) and 1.0 (small, far subjects: the plaza hall) with the
   edge overlay; the director judges the plate.
4. Compare plate and blockout (edge overlay, wipe). Where a mass disagrees, conform the set (location phase, item 4)
   and re-render the guide; the plate stays.
5. Save each approved plate as its own image at or below output size, named for its shot (`plate_<shot>.png`), in the
   refs folder with the character figures. One image, one purpose: never a collage or a labelled multi-panel sheet.

**Ruled out** (2026-11-04 tests): image-to-image, Identity Edit v1/V2, Kroma + Identity Edit V2 + NAG, embellishment
passes over the blockout's colour frame. Rules: `_shared/models/krea/depth-plates.md`.
