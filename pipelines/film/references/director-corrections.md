# Film: director corrections on camera, blocks and process

Moved verbatim from Claude memory on 2026-12-08; each section keeps its wording, and its audit line says what was stale on that date.

## feedback-camera-fix-no-added-motion

*Framing fixes on approved cameras = one constant offset; per-frame solves made jerky motion the director rejected*

Moved verbatim from Claude memory (feedback_camera_fix_no_added_motion), 2026-12-08.

> Audit 2026-12-08: Correction 2026-11-03 (Dragon Waltz s01 v1, sh050). qc_smooth verified in scripts/blender/blockout_lib.py (3 hits). Thresholds (1 deg/frame, 0.1 m/frame) belong in the blockout contract.

A framing fix on a copied or approved camera is one constant pan, tilt or shift for the whole shot. A constant adds no motion. Never use a per-frame correction. Prove the result with `qc_smooth` (blockout_lib: turn speed change <= 1 deg/frame, travel <= 0.1 m/frame) and compare per-frame motion with the approved source before handing over.

**Why:** 2026-11-03, Dragon Waltz s01 blockout v1. A per-frame reframe on sh050 added 6-degree single-frame kicks; every audit passed because none measured smoothness. Director: "NO that camera motion is NOT SMOOTH AT ALL on Zephyros".

**How to apply:** any blockout or pre-vis camera edit. If no constant works, change the setup or put the shot to the director as fix-or-accept. See `pipelines/film/references/director-corrections.md` and the lesson in _shared/environment/tooling-rules.md.

## feedback-previs-blocks-move

*Pre-vis/blockout blocks MOVE through their beats (journeys, leaps, falls, throws as block keys); only limbs are never animated; cameras ease and follow. Never freeze figures.*

Moved verbatim from Claude memory (feedback_previs_blocks_move), 2026-12-08.

> Audit 2026-12-08: Correction and confirmation 2026-11-03. The quote "we don't animate more than simple blocks unless we need it" is narrowed by the 2026-12-07 hard rule (no animation at all beyond blocks).

In pre-vis and blockout the character blocks move through every beat (position, facing, tilt keys, eased); only
hands/arms/legs are never animated. Cameras make cinematic, eased, motivated moves. A parked block in a shot whose
beats move it is a defect: Seedance locks the character to that spot.

**Why:** 2026-11-03 the s01 pre-vis froze every figure because a skill line misread "Pre vis right now needs blocks,
not the full animation yet" as "figures are held". Director: "We animate the BLOCKS, we don't animate more than just
simple blocks unless we need it." ... "Never make this mistake again."

**How to apply:** before any pre-vis/blockout hand-over, compare each shot's start/mid/end frames; every figure the
beats move must be somewhere else by the end. Read director rulings for what they restrict, never widen them into a
freeze. Lesson 2026-11-03 in _shared/environment/tooling-rules.md. Related: `pipelines/film/references/director-corrections.md`, `projects/dnd_mv_dragon_waltz/project-record.md`.

**Confirmed 2026-11-03 (v013):** after the rebuild with moving blocks, eased/follow cameras and per-shot motion
checks, the director: "This is much better. Whatever change you made, this is the correct correction to the method."
Keep this method: block keys per beat, cameras that follow or ease, a motion check on every shot before hand-over.

## project-film-production-process

*Film-production process (reset 2026-11-02) - the director's six steps (premise, inspiration images, pre-vis, character sheets locked, location sheets locked, seedance prompt) ARE the process; one step per turn; the ledger refuses out-of-order registration; runbook .claude/skills/film-production/, ledger scripts/film_production/fp.py; start sessions with fp status + fp next*

Moved verbatim from Claude memory (project_film_production_process), 2026-12-08.

> Audit 2026-12-08: Skill and fp.py exist and carry the same runbook, so this restates them. Owner quotes worth keeping in memory: "contemplating completely abandoning the project due to your inability to manage the framework/workflow."; th

**The process (director, 2026-11-02):** "I want to think of a premise, generate some inspiration images, do a pre-vis,
lock my character sheets, location sheets, and send it off to seedance with a prompt." Those six steps are the process;
beats, plan, blockout, look refs, the review site and the runners are tools inside a step, never a stage of their own.

| # | Step | Ledger rung(s) | Gate |
|---|---|---|---|
| 1 | premise (story, beats list, Director's Plan) | `beats`, `plan` | beats approved, then plan approved with its track |
| 2 | inspiration images (shot stills/boards, Krea 2, iterated with the director) | `stills` (version folder) | stills folder approved |
| 3 | pre-vis (blender-previs FROM the stills, then blender-blockout) | `previs`, `blockout` | each approved |
| 4 | character sheets locked | `refs` | with 5 |
| 5 | location sheets locked | `refs` | refs approved |
| 6 | seedance prompt, then the take on the go-word | `prompt`, `draft`, `final` | prompt + price approved; take verdict |

Quick track (at most 15 s, 4 shots, one location, director's choice) skips `previs` only, never `stills`.

**Hard rules in brief:** one step per turn, ending in the artefact and ONE question; a render is a draft for the director's
eyes (one note, change only that, render again; nothing registered or called done until they say so); the ledger enforces
order (override only `--out-of-order "<their words>"`); one generation per SETTING; plates and figures must be
consistent, shot boards may drift and never go to Seedance; no subagent, batch render or paid job without their go on
that spend (never Fable; opus judges, sonnet packets, haiku lookups); reports say what was NOT verified and never call
unapproved work done; the director gatekeeps review (files and measured facts, no quality verdicts).

**Where it lives:** runbook `.claude/skills/film-production/SKILL.md` + references/stages.md (per stage) +
references/ledger.md (schema, commands). Tool `python scripts/film_production/fp.py <cmd> <project>`; ledger
`projects/<p>/production.json`; `fp status` / `fp next` / `fp board` (production.md) / `fp handoff` (HANDOFF_<date>.md);
tests `tests/test_film_production.py`. The 2026-11-02 spec added the `stills` rung, order refusal and `step N/6` in
status/next (schema v3); confirm with `fp status` that it landed. Stage skills: cinematic-director (beats, plan),
blender-previs, blender-blockout, seedance-prompt-writing. Stills renderer `scripts/film_production/render_recipes.py`;
review site `scripts/film_production/review_site/serve.py <version folder>`; Scenario Blender skills vendored (MIT) at
`scripts/blender/vendor/scenario-skills/` (never edit; adapters in `previs_lib.py` / `blockout_lib.py`); set drafting
`scripts/film_production/draft_set.py`; this Blender 5.2 build writes MP4 (set media_type VIDEO first).

**Why (2026-11-02):** one session built the pre-vis before the shot stills (the ladder's own order), spent about a quarter
of the director's weekly budget on that out-of-order pre-vis and its tooling, grouped boards and unrelated locations into
grids nobody needed, and fired and filed renders without review, each report confident. Director: "contemplating
completely abandoning the project due to your inability to manage the framework/workflow." Root cause: rules scattered
over five skills and 240+ lessons, applied from memory, run in unbroken sweeps with no checkpoint. Lesson 2026-11-02
"Film-production process reset" in _shared/environment/tooling-rules.md.

**History kept:** the skill was built 2026-10-31 (ledger-driven runbook, from the AI Video School pre-vis lesson plus our
pipeline skills); 2026-11-01 ladder v2 split pre-vis into a director's pre-vis and a blockout after takes disappointed
(the clay was review piece and guide clip, no performance events, prompts described the clay; the working "Haunted
Subway" Seedance job is the bar). After the first paid s00 take Seedance copied box limbs literally, so figures are plain
blocks and the prompt owns the performance. Dragon Waltz is adopted in the ledger. Related: `projects/dnd_mv_dragon_waltz/project-record.md`,
[[feedback_user_gatekeeps_video_review]], feedback_seedance_reference_format (archived memory), `_shared/house-rules/working-method.md`,
`_shared/environment/outside-tools.md`.

Step 5 (location sheets) method, 2026-11-04: one plate per shot camera, painted from the APPROVED blockout with ComfyUI workflow krea/krea2_blockout_plate.json (🎬 Blockout Shot Depth node -> Krea 2 depth Control LoRA on the locked look); close voids with set additions, write the prompt as a layout, 0.8 near / 1.0 far; a job's plates combined into one labelled location sheet. Never send step-2 inspiration stills as plates. Runbook section "Location plates" in .claude/skills/film-production/SKILL.md. Related: `map/krea/notes/krea2_blockout_plate.md`.

Location phase (director 2026-11-04): golden set image per location (step 2, canon) -> set built from it, a stage for cameras + character paths (step 3) -> one plate per shot camera (step 5) -> conform set masses to the plates where they disagree, cameras/animation locked, re-render not re-animate, re-approve as a blockout version. Conformed masses live in a `conform` block in the blockout's set.json (director 2026-11-04), applied by blockout_run after build_set (L.apply_conform); built and proved on a copy of s01 v3. Disagreement map tool planned, not built. Runbook section "The location phase".

Index line before the 2026-11-29 index compaction (detail moved here): the director's six steps (premise → inspiration images → pre-vis → character sheets → location sheets → Seedance prompt) are the process; one step per turn; ledger refuses out-of-order; runbook .claude/skills/film-production; start with fp status + fp next; location phase = golden set image -> set -> per-shot plates (krea/krea2_blockout_plate.json) -> conform set to plates
