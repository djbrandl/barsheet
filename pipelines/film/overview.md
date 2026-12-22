# Film production: the runbook

The director is the user. The main session is the first AD: it reads the ledger, says where the project stands, does the
ONE step the director is on, ends the turn with the artefact and one question, and records the verdict in their words.
It never calls a step done without an approved version in the ledger, never pushes a declined alternative, and never
calls a still, a take, a pre-vis or a blockout good or bad.

The process is the director's own, 2026-12-21: "I have an idea, I chat it out and generate a script. From here, we
storyboard. Define the required assets needed for references. This may be images, this may be audio, this may be
blockout. Some of those assets might be a separate workflow/task entirely to get right. After we have our assets and
scripts we need to start refining the prompt, doing drafts." With the picking of takes and the cut, those are the seven
steps. Beats, plan, stills, pre-vis, blockout, look refs, the review site and the runners are tools used inside a step.

A **world** is one project folder and its one ledger: the cast, the places, the look, the locks, the reference library,
the song, the learnings and the money. A **film** is one script inside a world, with its own idea, scenes, shots, takes
and cut (`fp film`). A world starts with one film; a second script is a second film, never a second world.
A film can have variants: a copy that names the film it was made from and changes on its own (`fp film fork`).

## The seven steps
| # | Step | What is inside it | Ledger | Folder | Gate (director) |
|---|---|---|---|---|---|
| 1 | Idea | the film's idea, talked out with the director; the hook | the film's `story` | `01-premise`; `routines/story-from-idea.md` | none: not a rung |
| 2 | Script | the script and its spoken lines | the film's `script`; `fp line` | `01-premise`; `routines/script-to-scenes.md` | none: not a rung |
| 3 | Storyboard | the scenes; cinematic-director stage 1 (purpose card + numbered beats) and stage 2 (Director's Plan: shot table, floor plan, runtime, track); shot stills and boards (Krea 2 with `render_recipes.py`, or Nano Banana 3 by hand), iterated WITH the director one note at a time; the location look is decided here, and each location gets ONE golden set image (`pipelines/film/references/location-phase.md`) | `beats`, `plan`, `stills` | `01-premise`, `02-inspiration-images` | beats approved, plan approved with its track, stills folder approved |
| 4 | Assets | everything a shot needs that is its own piece of work. Cast sheets: one single full-body figure on white with a cast shadow per image; another view or state is another image, never a panel. Place plates: one per shot camera, empty of people, painted from the approved blockout. Locks: lens, light, voice, behaviour (`fp lock`). Voices and sound. Wanted pictures (`fp ref want`). Guides, on the full and quick tracks: blender-previs built from the approved stills, then blender-blockout (moving blocks, moving camera). Each asset is `draft`, `tested` or `locked`; `fp ready` says per shot what exists and what is missing | `previs`, `blockout`, `refs`; asset states; `locks`; `library` | `03-previs`, `04-character-sheets`, `05-location-sheets`; `references/craft/` | previs, blockout and refs approved; locking an asset is the director's act |
| 5 | Shots | one job per generation: the prompt from the blockout hand-off sheet and the assets, the references, the package; drafts | `prompt`, `draft` | `06-seedance`, `07-h3-local` | a final's prompt and price approved; every run on the director's go |
| 6 | Pick | the takes: watched, Gemini's facts, approved or rejected; a rejection names its symptom and goes back to the step that owns the cause (`references/craft/take-symptoms.md`) | `final` | skill **take-review** | the take's verdict |
| 7 | Cut | the approved takes in order, the sound under the cut, assembly | the film's `finish` | `06-seedance/stage.md` | `fp gate <p> finish pass --film <fid>` |

The rung ladder is `beats, plan, stills, previs, blockout, refs, prompt, draft, final, finish`. `fp status` and `fp next`
print `step N/7 <name>` on every scene line. `fp next` walks the ladder: open verdicts first, then the first unmet rung.
A scene's status is the last rung of the unbroken run of approved rungs from beats, never the furthest rung touched.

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
