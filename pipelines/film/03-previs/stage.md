# Stage: pre-vis and blockout

## 4. Pre-vis (full track only) - blender-previs
- **In:** the approved plan, the approved stills folder (`stills/<sid>/vNNN/`: the set is drafted from each location's
  golden set image in it, and a pre-vis may not start without it), `cast.json`, `scenes/<sid>/set.json`, the song and the section's start
  second. The location still is named in the set file's `reference` block and the set is built from it (blender-previs
  step "Set from reference": the match frame proves the grey set is that room before any shot camera is judged).
- **Work (Sonnet packet builds and renders; the main session looks):** mannequins in the cast colours on a grey set,
  one camera per shot on a marker, stamped stills, contact sheet, floor plan with the action line, lens A/B sheets on
  non-neutral shots, the animatic cut to the song with every block moving through its beats and every camera move eased. Blocks move; limbs are never animated (director 2026-11-03). Command, flags and traps:
  `pipelines/film/03-previs/previs.md`. A rhythm note becomes a plan or set-file edit and a new version folder; a beat note goes back
  to stage 1.
- **Out:** `previs/<sid>/vNNN/` (contract in `pipelines/film/03-previs/references/previs-outputs-tools.md`: `contact_sheet_vNNN.png`,
  `floor_plan_vNNN.png`, `ab/`, `animatic_vNNN.mp4`, `animatic_burnin_vNNN.mp4`, `shotlist.md`, `shots.json`,
  `BUILD_NOTES.md`, `audit.json`, `stills/`, `thumbs/`, `previs_vNNN.blend`, `review/`: the review site, built by the
  runner; pass `--project <p> --sid <sid>`; with a set `reference`, also `match_frame.png` and `match_frame.json`,
  and the ledger version records the still as `inputs.reference_image`).
- **Audit:** `audit.json` problems empty (the runner refuses the animatic otherwise; `--force` must be disclosed);
  runtime within budget; the agent opens every sheet and appends `## Looked at` to BUILD_NOTES before registering;
  with a set `reference`, the Looked-at line under `## Match frame` is filled too.
- **Gate:** the director approves the contact sheet and the animatic.
- **Review:** register the folder, then open the review site:
  `python scripts/film_production/review_site/serve.py projects/<p>/previs/<sid>/vNNN`. The animatic plays with the
  cut list, beats checklist, sheets, audit and a compare against a sibling version; notes go to the ledger from the site
  (one `fp note ... --t` per note). The notes file sits beside the folder, never in it.
- **fp:** `fp art <p> <sid> previs add previs/<sid>/v001 --note "..."`; time-anchored notes
  `fp note <p> <sid> previs v1 --text "<note>" --t 4.5`; `fp review <p> <sid> previs v1 approve|reject --note "..."`.
  Register only a folder the director will look at, and never add files to it after registering.

## 5. Blockout - blender-blockout
- **In:** full track: the approved pre-vis folder (its `shots.json`); quick track: the approved plan and stills. `cast.json`, the
  blockout set file (recoloured near the real palette, lights, seats), the hook file `scene.py` with the placements, paths, swaps and light events (never limb performance, ruling 2026-11-01),
  optionally the song and its offset.
- **Work (Sonnet packets build and render; the main session reviews):** a lit, coloured, fully animated guide clip at
  output size in which every event the audience must see is a keyed, registered event; one lens per shot, eased moves,
  hard cuts on bar lines; the hand-off sheet read off the scene. Rules, commands and traps: `pipelines/film/03-previs/blockout.md`.
- **Out:** in `blockout/<sid>/`: `guide_vNNN.mp4` (the Seedance input), `guide_env_vNNN.mp4` (characters off; on by
  default, `--no-env-pass` skips it), `guide_labeled_vNNN.mp4` (the director's copy), `handoff_vNNN.md` (the prompt's
  input), `cutlist_vNNN.json`, `audit_vNNN.json`, `stills_vNNN/`, `contact_vNNN.png`, `blockout_vNNN.blend` (scratch),
  `review/` (the review site, built by the runner; pass `--project <p> --sid <sid>`).
- **Audit:** `audit_vNNN.json` problems empty (vendored audits + ours: plan agreement, glitch match, headroom, actor
  lock `qc_lock` (on a moving shot the principal's head stays in frame: the camera locks on the actor, not on the
  space they will enter), size >= 25 %, contact gap, continuity, screen sides, events, set palette); the contact sheet
  looked at.
- **Gate:** the director approves the blockout after watching it once in the review site, with the sheet beside it.
- **Review:** register the guide, then open the review site:
  `python scripts/film_production/review_site/serve.py projects/<p>/blockout/<sid>`. Characters on/off (C) swaps to
  the characters-off clip while playing, side by side (S) shows both, compare (V) plays another version beside it;
  notes go to the ledger from the site (one `fp note ... --t` per note).
- **fp:** register the version's guide file: `fp art <p> <sid> blockout add blockout/<sid>/guide_v001.mp4 --note "..."`
  (its sheet, cut list, stills and contact sheet share the `_v001`), as the blockout skill does; fp refuses a folder
  for this kind. Notes with
  `--t`; `fp review <p> <sid> blockout v1 approve|reject`. Approving a blockout supersedes the earlier approved one, and
  every job cut from the superseded one drops to history (re-slice and add new jobs).
  Optional: `fp shots <p> <sid> import blockout/<sid>/cutlist_v001.json` records the built cut times and lenses.
- **After approval:** `python scripts/blender/slice_jobs.py projects/<p>/blockout/<sid>/guide_v001.mp4
  projects/<p>/blockout/<sid>/cutlist_v001.json --max-seconds 15 --out <dir>` cuts 10-15 s job clips on shot
  boundaries and writes `jobs.json`. `<dir>` is `projects/<p>/jobs/<jid>` when the scene fits one clip, and
  `projects/<p>/jobs/_slices_<sid>_v001` when it needs several (each clip then gets its own `jobs/<jid>/`). It refuses
  an `--out` inside the blockout folder: files beside a registered guide would break `fp verify`.
