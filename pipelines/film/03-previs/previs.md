# Director's pre-vis

Part of step 4, Assets, of the director's seven steps (stage 4 of the production ladder, after the stills) (`_archive/tasks/research_previs_process_2026-11-01.md`, section 3). The director judges
the plan's idea and rhythm here, in minutes, from a contact sheet and an animatic. The guide clip for Seedance
is a different artifact, built later by **blender-blockout**. Never hand this animatic to a video model.

## Stance

- **Make the cheapest version that still conveys the idea.** Use mannequins, Workbench greys, the cast colours,
  and no lighting.
- **The blocks move and the cameras move; only limbs are never animated** (director 2026-11-03: "We animate the BLOCKS, we don't animate more than just simple blocks unless we need it."). Every figure travels its
  beats as a block in every shot where the beats move it: journeys, a leap, a dip, a fall, a lift, a throw, a spin
  are block position, facing and tilt keys (`blocking.<id>.<name>.keys`, eased). A block parked through a shot whose
  beats move it is a defect, never a style: the blockout inherits it and Seedance locks the character to that spot.
  "Pre vis right now needs blocks, not the full animation yet" (2026-11-02) means no limb animation, NOT frozen figures.
- **Cameras make the plan's moves cinematically** (cinematic-director's camera language): eased starts and stops,
  waypoints (`shots.<id>.keys`), the aim kept on the subject (`follow`), a mount riding its vehicle; never a
  constant-rate drift at a house rate when the set file can shape the move. HOLD shots stay locked, but their
  blocks still move.
- **The plan decides; this stage shows.** Size, lens, height, move, duration and intent come from the plan's
  shot table. Where people stand and where cameras sit comes from the set file. If a shot looks wrong, the fix
  goes into one of those two files, never into the picture.
- **Run the measurable audit before anyone looks.** An empty problem list is required before the animatic
  renders. Only the pictures catch occlusions, cut-off wides and unreadable poses, so the agent opens every
  sheet before handing over.

Toolkit: the vendored Scenario `bx_previs` (MIT, read-only) at
`scripts/blender/vendor/scenario-skills/skills/dcc/blender/scenario-blender-previs-storyboard/`. For depth, read
its `SKILL.md` (method, camera language, quality gates) and the `procedures.md` in its `references/` folder (tested code per stage).
Our adapter is `scripts/blender/previs_lib.py` and the headless entry is `scripts/blender/previs_run.py`. Never
edit the vendored files; adapt in `previs_lib.py`.

## Inputs

| Input | Source | Contract |
|---|---|---|
| Director's Plan | cinematic-director stage 2, `Track: full`, approved | `## Beats` + `## Shots` table; `beats_check.py` must pass |
| cast.json | project-wide, once | `{"name": {"height_m": 2.03, "colour": [r, g, b]}}`, colours 0-1 |
| set.json | per scene (or a ```json block under `## Set` in the plan) | boxes, marks, optional line, travel, blocking, per-shot camera overrides, optional `reference` |
| location still (required: from the approved stills version) | the scene's approved location reference | named by set.json's `reference` block; the set is built from it |
| song | the project's track | the scene's section start in seconds via `--song-start` |

The approved `stills` version (`stills/<sid>/vNNN/`, the director's inspiration images) is an input too: a pre-vis may
not start without it, the ledger refuses `previs add` while it is unmet, and the set is drafted from the location
still in it.

The exact shapes, the house palette and every default are in `pipelines/film/03-previs/references/previs-rules.md`.

## Step ladder

| # | Step | Gate |
|---|---|---|
| 1 | Beats to shots | `python scripts/film_production/beats_check.py <plan.md>` passes. The runner repeats it and `P.shot_list` (no beat dropped, duplicated or reordered) |
| 2 | Set file | Every character in the scene has a mark. Close the set in every direction a shot camera sees (open stage walls cause "bridge to nowhere" depth plates, 2026-11-04). The scale reads next to a 2.1 m door |
| 3 | Draft set from still (optional, recommended; when the scene has a location still) | Run `draft_set.py` (house-rules `## Tools`) with the elements the director names and one anchor. Read report.md's inventory as the `kept` list, copy set_draft.json to the scene's set.json, add the marks (and `line`), simplify by hand, then continue with Set from reference. Gate: the report names every listed element with a count, the anchor instance is highlighted in overlay.png, and the camera lands within the match frame's judgment |
| 4 | Set from reference (when the scene has a location still) | Open the still and state its scale anchor in words ("the double door is head height x 1.05, so 2.1 m"). Write `kept` first as a literal inventory of the architecture (count the columns per bay, what stands between them, what each pedestal carries), then lay out the boxes to that inventory. Estimate the still's camera in set coordinates. Fill `simplified`, then run (`previs_orbit.py --still` is the fast loop). Judge `match_frame.png` twice: for camera (horizon height, where the wall lines converge, size of the nearest element) and for features (every `kept` item recognisable in the grey panel; a room that lines up but shows the wrong objects is not a match, lesson 2026-11-01). Edit the set file until both pass, running each pass into the next version folder. Then fill the Looked-at line under BUILD_NOTES `## Match frame`. Gate: the reference audit rules pass (house-rules, set.json `reference`) and the Looked-at line is filled |
| 5 | Theater pass (optional) | `--theater`: one locked-off 35 mm camera at mean eye height for every block. In the audit rows every subject's `head_in` and `feet_in` is true |
| 6 | Blocking | Marks, then the set file's per-shot `blocking`, then any `@block` hooks. Every movable is keyed at every shot start and stepped |
| 7 | Cameras on markers | `P.build_shots`: size, lens and height from the plan; azimuth, aim or loc from the set file's `shots` overrides; then `L.animate_cameras` keys every moving shot's camera to its end camera (`to`, `ride`, or the verb's house rate) |
| 8 | Audit | `audit.json` problems == []. Otherwise the run exits 1 and renders no animatic. Fix the files and run into the next version folder |
| 9 | Look | Open the contact sheet, floor plan and A/B sheets. Append `## Looked at` to BUILD_NOTES.md with what each shows |
| 10 | Animatic | Clean, burn-in and characters-off MP4s with the song; every shot plays its block motion and its camera move (HOLD: a locked camera on moving blocks). The MP4 check (1280x720, 24 fps, frame count = sum of `dur`) is in BUILD_NOTES |
| 11 | Deliver | Register the version folder in the ledger and hand the director the file list below |

Blocking beyond "stand here, face there" (a turn mid-scene, a prop that moves): copy
`scripts/blender/previs_run.py` to `projects/<p>/previs/<sid>/previs_vNNN.py` and add hooks in its marked section
(`@block("<shot id>")` on a function that takes `frame, shot, chars, props`). A hook never poses a body part: limbs
are never animated.

Hooks may move characters and the set boxes marked `"movable": true`. Those are keyed at every block, so a
cheat never leaks into an earlier shot. The copy must stay inside the repo, because it finds `previs_lib.py` by
walking up.

## Handoff to blender-blockout

The approved version folder is the blockout's input. `shots.json` gives the machine-readable shot table: beats,
size, lens, measured height, subjects, edit in and out, and seconds. It also gives each camera's location,
rotation, lens and aim. `shotlist.md` is the human copy and `previs_v001.blend` holds the cameras and marks. The
blockout keeps the cast colours (same values, see house-rules) and adds what this stage leaves out: animated
moves, performance events, one lens per shot never keyed across a cut, eased moves, and the hand-off sheet.

## What the numbers cannot judge

The audit proves several things. Each cut switches to the right camera, and the main subject's eye is in frame
and unblocked. Measured size and height match the plan, every camera stays on one side of the action line,
journeys keep screen direction, keys are stepped, and the MP4 matches the cut list. It cannot say whether the
idea reads, whether a hold carries the joke or is milked, whether the cut lands on the song, or whether the
mood and the performance are right. Those are the director's calls on the contact sheet and the animatic.
Report facts, never quality verdicts on the director's behalf.
