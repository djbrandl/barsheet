# Blockout: QC thresholds, output folder, environment pass

## QC thresholds (ours; every one returns a problem list)

| Check | Pass | Source |
|---|---|---|
| `qc_table` | a marker binds `CAM_<id>` on each shot's first frame; the camera lens equals the table's; the camera height fits its class against the subjects' eye lines (a figure lying down at the shot's first frame has no eye line and is left out) | plan agreement |
| `qc_glitch_match` | across a match cut, every shared subject's head moves <= 0.02 of the frame in u and v, on an identical lens | clay `previs_A.py` |
| `qc_headroom` | principal: head top never above v 0.96, head centre within u 0.02-0.98, never below the frame or behind the lens. Others: never chopped while in frame | clay `headroom_qc.py` |
| `qc_lock` | on every shot with a move, all eight corners of the principal's head box stay in frame and ahead of the lens, sampled every 2 frames plus the last; a miss names the shot and its first failing frame | old lesson 2026-11-01: "the camera locks on the actor, not on the space they will enter" |
| `qc_size` | principal (the first subject) >= 0.25 of frame height on every frame: the longer of its box's screen height and the screen length of its own foot-to-head axis (a lying or flipping body is its length on screen, not its thickness) | clay `previs_A.py` |
| `qc_contact` | heroes never come within 0.02 m of each other or of `others` (townsfolk, props, a POV prop); a captor reaches and falls short | clay `previs_A.py`; box broad phase, mesh BVH narrow phase |
| `qc_continuity` | HOLD holds (travel < 1 mm, turn < 0.05 deg) and a move moves; across a match cut the camera-local velocity stays within 10 deg and 20 %; a static camera two cuts in a row is a warning naming the shots, never a problem (demoted 2026-11-01, the plan decides holds) | clay `previs_A.py` |
| `qc_smooth` | inside a shot the camera's turn speed changes <= 1.0 deg/frame and its travel speed <= 0.1 m/frame per frame (no jolt) | director 2026-11-03: "NOT SMOOTH AT ALL" |
| `qc_sides` | `(left, right, [ids])`: left's head stays left of right's whenever both are on screen | clay (Bronson left of the noble) |
| `qc_events` | each registered event moves >= 1 cm or 2 deg (a light: its level changes on the frame), and part of its mesh is on screen on at least one frame of the event; a strobe glitch (kind `glitch`): on every strobe frame and the lock frame the keyed state renders (one state shown, the other hidden, on screen) with the keyed lens shift, and the lock frame is centred | rule 2 |
| `set_palette` | no box left in a previs grey name (`grey_dark`, `grey`, `grey_light`) | rule 3 |
| `shot_table` | a moving shot names its motivation and a non-neutral intent | rule 5 |

Vendored, run by `L.run_audits`: `B.audit_frames`, `B.audit_cuts`, `B.audit_framing` (whole figure on ews, wide and
full), `B.audit_occlusion` (principal), `B.audit_distance` (full-figure shots), `B.audit_intersections` (figure
roots; a box hit stands only when the meshes interpenetrate, `L.confirm_intersections`), `B.audit_ground` (only the figures `qc["ground"]` names, standing or walking), `B.audit_handheld` (every
camera, measured) and `B.state_audit` (census; objects without a role prefix are a problem).

### Entrances and accepted deviations (the `qc` hook)

- `"enters": [ids]` (the pre-vis set file's `shots.<id>.enters`): the principal comes into frame during the shot. Its
  framing, occlusion, headroom, lock and size are judged from the frame it has come in (box centre in frame; on ews,
  wide and full also every box corner within -0.05..1.05). A principal that never comes in is a problem.
- `"accept": {audit name: the director's words}`: that audit's findings go to the audit json's `accepted` list and the
  sheet's Artifacts as "Accepted deviation (director)" lines (per pair or shot, counted, with the worst overlap), not
  to `problems`. Only on the director's word, named per audit. Standing rule (director 2026-11-03: "Seedance can eat
  some of the things like small collisions between blocks, skull overlaps. It doesn't necessarily do it to scale/size
  of an item and mis-framed shots (blocks/heads out of frame)."): `intersections`, `contact` and an occlusion by a
  partner's block may be accepted; framing, headroom, lock, size and table never are. Fix those in the scene.

### Camera fixes on a copied pre-vis camera

- `L.reframe(cam, shot, rules, axes=("yaw", "pitch"), max_deg=12)`: the smallest ONE CONSTANT pan (about world Z)
  and tilt (about the lens's X) for the whole shot that puts every rule's points in their window on every frame. A
  constant rotation adds no motion: the camera moves exactly as the approved one did. Only the rotation keys change
  (lens, path, timing untouched). Rules are `(kind, figure, (umin, umax, vmin, vmax))`: kind `head` (all head-box
  corners), `head_top`, `centre` (box centre) or `head_top_on_screen` (while any of the figure is on screen its head
  top must be in; a figure leaving past a side edge is free). The window `(0.03, 0.97, 0.03, 0.94)` clears the framing
  margin and the 4 % headroom. If no constant holds, a slow Gaussian curve (sigma 8) is tried and `qc_smooth` must
  still pass. Never a per-frame solve (lesson 2026-11-03: it kicked sh050 by 6 deg in one frame). If neither holds,
  change the camera's setup or put the shot to the director as fix-or-accept.
- `L.smooth_rotation(cam, shot, sigma=3)`: low-passes a follow camera that whips or stops dead (Gaussian, end frames
  held). The sheet's Choices records the largest change of aim.
- `qc_smooth` (always run): inside a shot, the camera's turn speed changes by at most 1.0 deg/frame and its travel
  speed by at most 0.1 m/frame from one frame to the next. A cut is not a jolt. A riding camera is measured in the
  world, as seen.
- Riding cameras (parented to a vehicle or creature) are reframed by their mount, not by `reframe`. A mount camera
  that is still relative to its mount counts as holding for `qc_continuity`, and the environment-only pass keeps it.
- A move whose start breaks the plan's size (a pull back starting closer than a planned wide) starts later on the same
  line and keeps its end; a camera under or inside a subject is restaged, on the director's word, and written in Choices.

## Output folder and ledger

One `--out` folder per scene (for example `projects/<p>/blockout/<sid>/`). Each delivered run takes the next
`vNNN` and writes the files in the output contract in `pipelines/film/03-previs/blockout-build.md` (`guide_env_vNNN.mp4` unless `--no-env-pass`). A refused
run writes `audit_vNNN.json` and the scratch `blockout_vNNN.blend`, and leaves that version number free for the
retry.

Review site: every delivered run ends with `review/` (`index.html`, `app.js`, `style.css`, `data.json`), the
director's page for the version just rendered, built by `scripts/film_production/review_site/build_site.py` with the
run's `--project`, `--sid` and `--shots` (its beats). It is regenerated with each version and never hand-edited;
`build_site.py <out> --version N` rebuilds it for an older version. The director's notes are
`notes_vNNN.json`, one per version, beside the guide. The site's server writes them and nothing else does: a rebuild
never touches them. They sit outside what the ledger hashes (`guide_vNNN.mp4` only), so `fp verify` stays clean.
Serve with `python scripts/film_production/review_site/serve.py <out>`.

Job clips go OUTSIDE the blockout folder. A job folder is ONE job for the runners and the ledger (`job.json` +
`take_N`, ledger id = folder name):
- Several clips: slice into a staging folder, `projects/<p>/jobs/_slices_<blockout vNNN>/` (clips + `jobs.json`).
  Then give each clip its own `projects/<p>/jobs/<jid>/`, whose `job.json` points at that clip.
- One clip: slice straight into its `projects/<p>/jobs/<jid>/`.

`slice_jobs.py` requires `--out` and refuses one inside the guide's folder, because files written beside a
registered guide break `fp verify`. A take's review goes into its job folder, `projects/<p>/jobs/<jid>/review_N/`,
made with `side_by_side.py <job clip> <take_N> --jobs <jobs.json> --clip <job clip>` so the cut list is timed from
that clip's first frame (`--start-offset SEC` when there is no jobs.json).

## Environment-only pass

`--env-pass` adds `guide_env_vNNN.mp4`: the same cameras, timing and keyed light, with every `FIG_` object, everything
parented under a figure, and every `PRP_pov_` part hidden. Keyed visibility is muted for the pass and restored. It is
the fallback guide when figures copy badly. Location plates are NOT painted over its frames (the flat stand-in colours
read as surfaces; `_shared/models/krea/depth-plates.md`): `krea/krea2_blockout_plate.json` renders each shot camera's depth from
the blockout .blend, figures hidden, and paints the plate from that. On by default, because the review site's characters on/off toggle plays it; `--no-env-pass`
skips it and the site shows the toggle off with that reason.

## Ledger

The ledger registers the version's guide file, not the folder:

```
python scripts/film_production/fp.py art <project> <sid> blockout add projects/<p>/blockout/<sid>/guide_v001.mp4 --note "v001 guide clip"
```
