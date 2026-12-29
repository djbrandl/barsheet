# Film production: the runbook

The director is the user. The main session is the first AD: it reads the ledger, says where the project stands, does the
ONE step the director is on, and hands over the artefact. It registers what it makes: the newest version is the one in
use, and the work goes on from it. It never pushes a declined alternative, and never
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

## The six steps
| # | Step | What is inside it | Ledger | Folder | The director's part |
|---|---|---|---|---|---|
| 1 | Idea | the film's idea, talked out with the director; the hook | the film's `story` | `01-premise`; `routines/story-from-idea.md` | none: not a rung |
| 2 | Script | the script and its spoken lines | the film's `script`; `fp line` | `01-premise`; `routines/script-to-scenes.md` | none: not a rung |
| 3 | Storyboard | the scenes; cinematic-director stage 1 (purpose card + numbered beats) and stage 2 (Director's Plan: shot table, floor plan, runtime, track); shot stills and boards (Krea 2 with `render_recipes.py`, Nano Banana 3 on the Google plan or by hand, or a paid picture model), iterated WITH the director one note at a time; the location look is decided here, and each location gets ONE golden set image (`pipelines/film/references/location-phase.md`) | `beats`, `plan`, `stills` | `01-premise`, `02-inspiration-images` | the track; going back to an earlier version |
| 4 | Assets | everything a shot needs that is its own piece of work. Cast sheets: one single full-body figure on white with a cast shadow per image; another view or state is another image, never a panel. Place plates: one per shot camera, empty of people, painted from the blockout. Locks: lens, light, voice, behaviour (`fp lock`). Voices and sound. Wanted pictures (`fp ref want`). Guides, on the full and quick tracks: blender-previs built from the stills, then blender-blockout (moving blocks, moving camera). Each asset is `draft`, `tested` or `locked`; `fp ready` says per shot what exists and what is missing | `previs`, `blockout`, `refs`; asset states; `locks`; `library` | `03-previs`, `04-character-sheets`, `05-location-sheets`; `references/craft/` | locking an asset is the director's act |
| 5 | Shoot | one job (a take, on the desk): the prompt from the blockout hand-off sheet and the assets, the references, the package; then its `takes` (the desk's versions, one a video): watched, Gemini's facts, marked final or set aside; a rejection names its symptom and goes back to the step that owns the cause (`references/craft/take-symptoms.md`) | `prompt`, `draft`, `final` | `06-seedance`, `07-h3-local`, `08-happywan`, `09-magi`; skill **take-review** | every generation: a press, with its cost on it, a paid one confirmed first; marking a version final |
| 6 | Cut | the final versions in order, the sound under the cut, assembly | "Finish Film", one press on Cut | `06-seedance/stage.md` | `fp gate <p> finish pass --film <fid>` |

The rung ladder is `beats, plan, stills, previs, blockout, refs, prompt, draft, final, finish`. `fp status` and `fp next`
print `step N/6 <name>` on every scene line. `fp next` walks the ladder: takes to pick first, then the first unmet rung.
A rung is met when it has a version (`final`: a picked take). A scene's status is the last rung of the unbroken run of met rungs from beats, never the furthest rung touched.

The ladder is the recommended path, not a rail (the director, 2026-12-20). Any step may be worked at any time, and
nothing waits for an approval (the director, 2026-12-22). A job's `grade` is **draft** or **final**: a label for what its
videos are meant for, read by no check and no price. Either is generated the same way; what is missing or changed is listed beside the press. Only the director
changes it. "Protect This Version" (on a text; "Lock" in a version menu) is an optional mark: Claude does not write over a kept one. A scene's track is `full`,
`quick` or `direct` (no pre-vis and no blockout: the plan's shots go straight to a job).

## Four targets, one model
A job names its target: `seedance` (paid, over fal), `happywan` (paid, over Replicate, at the job's quality), `magi`
(paid, over fal, 1080p) or `h3` (local, free, this PC's GPU). The same shots, references and prompt compile into any package (`fp package`); what each
target needs is in `pipelines/film/06-seedance/CONTEXT.md`, `pipelines/film/08-happywan/CONTEXT.md`, `pipelines/film/09-magi/CONTEXT.md` and
`pipelines/film/07-h3-local/CONTEXT.md`. An H3 take is registered in the
ledger like any other. H3's limits: at most two or three character pictures per job, and a run longer than one job is
a chain of 2 to 6 segments (`pipelines/film/07-h3-local/long-take.md`). Every run, paid or local,
starts on the director's go.
