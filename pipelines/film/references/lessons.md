# Film: rules learned after the runbooks

Rules that are not in the stage files. Evidence stays in the project named at the end.

## Planning a multi-shot piece

- **Music is fixed input; picture follows it.** Never ask for a Suno length or section order (only lyrics can be set). Plan shots in flexible ranges, then measure the track that comes back (bpm, sections, bass-band onsets and drop-outs) and cut to the real hits, never to an assumed bar grid.
- **Voice-over is timed from real takes.** Before takes exist, estimate hype-announcer lines at about 2 words per second plus pauses and label every length provisional. Once takes and music exist, rebuild the timeline from their measured lengths.
- **Build the plan cut by cut.** Every cut names its method, its inputs, a 17k+5 render length that covers every reuse of it, a risk and a fallback. An adversarial reviewer goes over the plan before I see it. Order the work so a complete still-based cut exists early. A route is not a fallback until it has rendered a real shot here.
- **A promo ahead of an event never shows an outcome that has not happened** (no belt, trophy, podium or confetti). End the event beat unresolved.
- **Once a subject cannot be reached, every remaining to-do names its source** (my ElevenLabs announcer, public sources, generated) and never implies the subject. Label subject-voiced material by who reads it.

## Pre-vis and blockout

- **A passing audit is a framing check, not a review.** Before a pre-vis, blockout or draft goes to me, watch it in time (a frame sheet across every shot, not the contact sheet) and ask of each figure: could a real body do this, and is it the same size and in the same place as in the shot before?
- **A figure never changes size.** `scale` on a block is for a figure that is a different size for the whole scene, set once in the cast. A crouch is height only, `"scale": [1, 1, z]`, never a uniform scale. If a block cannot show something, say so and put the choice to me; never use scale, a teleport or sinking through the floor to stand in for it.
- **Where the video model should perform a hit, a throw or a fall,** key `"hide": true` on the block at that moment (and `"hide": false` where it returns) and write that stretch into the prompt. A zoom inside a move is the shot key `lens_from`.
- **A camera I place or move by hand for a shot is that shot's camera.** Bind the shot's marker to it before making start frames, references or a blockout clip; leave the superseded camera untouched; say in the report which camera each frame came from.
- **Close a blockout set in every direction any shot camera can see,** so depth-driven plates do not paint voids. For depth passes, unlink a hidden figure over merged spans; a keyed `hide_render` is not enough.
- **A framing fix is one constant offset.** It adds no camera motion. Heads stay in frame.
- **Lint and audit gates are aids.** Override a false positive; never let a rigid check break a scene that reads.

## Ledger and paid runs

- A shared ledger merges per record on save, never a whole-file dump; two concurrent commands never touch the same shot or file.
- Paid takes run on deliverable shots only, after my go for that job's cost.
- Audio lists ask for words, voice, mood and rough length, never exact timing. Prompts name moves, not static poses, and carry no list of banned music words.

Evidence: `projects/vox_scream_worlds/` (plan, shot bible, pre-vis scenes `s07_volkus` and `s10_bheta`, `tests/atlas_trial_2026-12-03/`).

## More references

- Director corrections on camera fixes, moving blocks and the process (moved from memory): `pipelines/film/references/director-corrections.md`.
- Dated research, opened only to reopen a decision: `pipelines/film/references/research/`.
