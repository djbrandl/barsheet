# Film production: the runbook

The director is the user. The main session is the first AD: it reads the ledger, says where the project stands, does the
ONE step the director is on, ends the turn with the artefact and one question, and records the verdict in their words.
It never calls a step done without an approved version in the ledger, never pushes a declined alternative, and never
calls a still, a take, a pre-vis or a blockout good or bad.

The process is the director's own, 2026-11-02: "I want to think of a premise, generate some inspiration images, do a
pre-vis, lock my character sheets, location sheets, and send it off to seedance with a prompt." Those six steps ARE the
process. Beats, plan, blockout, look refs, the review site and the runners are tools used inside a step, never a stage
in the director's vocabulary.

Read next: `pipelines/film/rules.md`, then the one stage folder `fp next` names (its `CONTEXT.md` says what to load).
The ledger: `pipelines/film/references/ledger.md`; every command: `pipelines/film/references/ledger-commands.md`.
Tool: `python scripts/film_production/fp.py <cmd> <project> ...`. It touches no GPU, network or money.

## The six steps
| # | Step (the director's name) | What is inside it | Ledger rung(s) | Gate (director) |
|---|---|---|---|---|
| 1 | premise | the story, then cinematic-director stage 1 (purpose card + numbered beats) and stage 2 (Director's Plan: shot table, floor plan, runtime, track) | `beats`, `plan` | beats approved, then plan approved with its track |
| 2 | inspiration images | shot stills and boards from the plan, Krea 2 recipes rendered with `render_recipes.py`, iterated WITH the director one note at a time; the location look is decided here, and each location gets ONE golden set image (its canon; `pipelines/film/references/location-phase.md`) | `stills` (a version folder) | stills folder approved |
| 3 | pre-vis | blender-previs built FROM the approved stills (set built from each location's golden set image: the stage the characters are placed and animated on; block figures, camera moves), then blender-blockout (the animated guide clip) | `previs`, `blockout` | previs approved, then blockout approved |
| 4 | character sheets locked | every cast member in the scene: one single full-body figure on white with a cast shadow per image; another view or state of the same character is another image, never a panel (a multi-panel generation cut apart into single figures before sending is allowed, ruling 2026-10-28) | `refs` (with 5) | with 5 |
| 5 | location sheets locked | one plate per shot camera, empty of people and creatures, painted from the approved blockout with `krea/krea2_blockout_plate.json` (`pipelines/film/05-location-sheets/plate-workflow.md`); set masses conformed to the plates where they disagree, cameras and animation locked (a blockout version, re-approved); each plate is its own image, never combined | `refs` (4 and 5 are one refs version folder) | refs approved |
| 6 | seedance prompt | seedance-prompt-writing from the blockout hand-off sheet + the locked sheets; then the take, on the director's go-word | `prompt`, `draft`, `final` | prompt + price approved; take verdict |

The rung ladder is `beats, plan, stills, previs, blockout, refs, prompt, draft, final, finish`. `fp status` and `fp next`
print `step N/6 <name>` on every scene line (beats and plan = 1, stills = 2, previs and blockout = 3, refs = 4-5, prompt,
draft and final = 6). `fp next` walks the ladder: open verdicts first, then the first unmet rung. A scene's status is the
last rung of the unbroken run of approved rungs from beats, never the furthest rung touched.

The ladder is the recommended path, not a rail (the director, 2026-12-20). Any step may be registered ahead of an
earlier one; the ledger notes what it ran ahead of. A job is a **draft** (runs on whatever exists) or a **final** (held
to the gates, or waived in the director's words); only the director makes a draft final. A scene's track is `full`,
`quick` or `direct` (no pre-vis and no blockout: the plan's shots go straight to a job).

## Two targets, one model
A job names its target: `seedance` (paid, through the runners) or `h3` (local, free, this PC's GPU). The same shots,
references and prompt compile into either package (`fp package`); what each target needs is in
`pipelines/film/06-seedance/CONTEXT.md` and `pipelines/film/07-h3-local/CONTEXT.md`. An H3 take is registered in the
ledger like any other. H3's limits: at most two or three character pictures per job, and a run longer than one job is
a chain of 2 to 6 segments (`_shared/models/h3/ref2va-references.md`, skill `h3-long-take`). Every run, paid or local,
starts on the director's go.
