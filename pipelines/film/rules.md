# Film production: rules that hold on every step

## Words
- **golden set image**: one per location, the canon (Storyboard: the stills). **plate**: one per shot camera, the location as that
  shot sees it (Assets: the plates). **character figure** (or character sheet): one figure on white. **board**: a framing sketch
  for the director. **refs**: the ledger rung and folder holding a scene's figures, plates and voice clips (Assets: the sheets and plates;
  "look refs" and "sheets locked" name the same rung). **set additions**: boxes added to the blockout set
  (`{name, min, max, becomes}` in metres, plus `hide`).

## Hard rules
1. **One step per turn.** A turn ends with the artefact (a picture or a text) and ONE question. Nothing is generated, built,
   rendered or spawned past it. Never "write a recipe + render + report" in one sweep. A request for a list, a plan or a
   verdict gets that artefact, not the tooling behind it.
2. **A render is a draft for the director's eyes.** Show it, ask what to change, change only that, render again. Nothing is
   registered or called done until the director says so.
3. **The ledger tracks order as an aid, not a prison.** `fp art | plan | job ... add` checks whether earlier rungs are
   met and accepts `--out-of-order "<director's words>"` whenever the director wants to skip ahead or re-run an existing
   job. Never let a pending newer version block a job the director explicitly wants to run. `fp adopt` (history) is exempt.
4. **One image, one purpose (director 2026-11-04).** Every image sent to a video model shows one thing: one character
   (one view or state), or one shot's plate. No collages, no multi-panel character sheets, no combined location sheets.
5. **The kinds of image, and what may drift.**
   - **Golden set image:** one per location, the place's canon (Storyboard: the stills). Never sent to the video model.
   - **Plates:** one per shot camera, painted from the blockout (Assets: the plates). A plate defines the shot's framing AND its
     look; it must match the guide's camera, because the video model follows the plate's framing over the guide's
     (Seedance and H3 trials, 2026-11-04).
   - **Character figures:** one full-body figure on white with a cast shadow, consistent across every job.
   - **Shot boards:** may drift; framing references for the director only, never sent to Seedance.
   - **Painted frames** (`paint`, `krea/krea2_previs_paint.json`): the Identity Edit paint-over, ruled out for plates
     on 2026-11-04; not a Seedance input. The kind stays in the ledger for history.
6. **Spend.** No subagent, no batch render, no paid job without the director's go on that spend. Subagents never run on
   Fable; creative calls (QC, prompt writing, arbitration) stay in the main session and are not delegated to Opus or
   cheaper models; sonnet = defined packets, haiku = lookups.
7. **Reports** say what was done and what was NOT verified. Banned for anything the director has not approved: "done",
   "ready", "shipped".
8. **The director gatekeeps review.** Hand over files and measured facts, never a quality verdict.

## The session loop (every invocation)
1. `fp status <p>`, then `fp next <p>`. No ledger: `fp init` and setup. A project that predates the ledger: `fp adopt` its
   files first, in one session.
2. Report at the director's altitude in a few lines: which step, what exists, what is approved, what waits on them, what it
   has cost. No paths unless they ask.
3. Do that one step by its tool's skill. One question when a judgement is theirs (beats, plan, track, a spend, a verdict),
   recommended option first.
4. When they say it is the one: `fp art | plan | shots | job ... add` with a `--note` saying what changed since the last
   version. Registering is not approving.
5. Record the verdict verbatim: `fp review ... approve|reject --note "<their words>" [--t SEC]`.
6. Session end: `fp board`, `fp handoff --note "..."`, a lesson for every correction (`fp learn`; the method's in
   `pipelines/film/references/lessons.md`), memory for canon changes.

## Two tracks
- **full** (the default): plan, stills, pre-vis, blockout. The director judges idea and rhythm on cheap stills before
  anyone animates.
- **quick**: plan, stills, blockout. It skips the `previs` rung only, never `stills`. Allowed only when the scene is at
  most 15 s, at most 4 shots, one location, AND the director chooses it. `beats_check.py` refuses a quick plan over 15 s,
  over 4 shots or naming more than one location.
- **direct**: plan, then a job. No pre-vis and no blockout; the plan needs no floor plan. For a draft made for
  inspiration or pacing, or a scene the director wants loosely guided. The director chooses it.
- The track is part of what the director approves with the plan. The plan's `Track:` line sets the scene's track at
  `fp plan add`; `fp scene <p> track <sid> quick|full|direct` records a switch and refuses quick over the limits.

## Rules that hold across steps
- **Lanes.** The clay decides framing, motion and timing. The stills decide the look; the plates carry the look AND the
  shot's framing (painted from the clay's cameras, so the two agree). The prompt decides identity, performance and sound. No artifact speaks outside its lane.
- **Figures are plain blocks** in pre-vis and blockout, and the blocks MOVE: position, heading, tilt, height, swaps,
  light events, cuts and camera are keyed through every shot; limbs are never keyed (director 2026-11-03: "We animate the BLOCKS, we don't animate more than just simple blocks unless we need it."). The prompt owns the
  performance (how a limb moves); the blocks own where everyone goes. A block parked through a shot whose beats move
  it locks that character in Seedance. Pre-vis cameras make the plan's moves cinematically (eased, motivated).
- **The animatic never goes to a video model.** The guide clip (blockout) is the only motion input Seedance sees.
- **Every event the audience must see is a keyed event in the blockout.** Seedance invents what the clay does not show.
- **The prompt never describes the blockout's look**, describes what to show (never tells a story), and states time only as the guide clip's own timestamps (director 2026-11-04).
- **Guide clips run 10 to 15 s.** A longer scene is several jobs cut on shot boundaries, which sit on bar lines.
- **Fix ladder, one change per take, the rung written in the rejection note:**

| Miss in the take | Goes back to |
|---|---|
| geometry: camera path, framing, cut frame, position, scale, facing, a missing or invented event | Assets: the blockout |
| rhythm: shot order, a hold too long, a beat that lands wrong | Assets: the pre-vis, or Storyboard: the plan or the beats |
| identity or look: face, wardrobe, palette, materials | Storyboard: the stills, Assets: the sheets, or Shots: the prompt |
| a good setup that rendered badly | a new take, same inputs |

## Versioning: nothing overwritten
- Every revision is a new file or version folder, registered in the ledger; its `current` pointer says which is live.
  Name a new file one past the kind's highest version number in `fp status` (not its count); never write over a
  file; never rename a registered file.
- Scripts are the source of truth; a live `.blend` is scratch. Anything placed live (Blender MCP) is written back into
  the set or hook file and rendered as the next version.
- A take is never overwritten: `take_N.mp4` + `take_N.json`; verdicts attach to the take.
- Never edit a registered file. `fp verify` re-hashes every registered file and folder and names any that changed. The plan
  is a new file with the approved beats copied in, never the registered beats file edited in place.
- Exception: `fp art ... amend` changes the current idea, script or song brief in place; a turn only when the
  director asks and while it awaits its verdict.
- Material not taken forward is retired, not judged: `fp art <p> <sid> <kind> retire vN --note "<why>"`.
  Deleting is the director's alone.
- Never leave a broken file beside its replacement, and never keep a backup inside `projects/`.

## Spending
- Every paid or GPU-heavy step is proposed with its price (the runner's dry-run price line) and runs only on the director's
  go-word for that step. An ambiguous go-word gets one confirming question.
- `--lint-override "<reason>"` only on the director's word; the runner writes it into `take_N.json` and the ledger note.
- Report the ledger's spend line with every status. Draft the shortest deliverable slice before the full scene.

## Review: the director gatekeeps
- Hand over the file and the facts: stills (the folder and its contact sheet), pre-vis (contact sheet, floor plan, animatic,
  audit facts), blockout (labelled copy, contact sheet, cut list, artifacts and motion states), take (the side-by-side
  folder: `side_by_side.mp4`, sweep sheets, per-shot pairs, `FACTS.md`).
- Record their words verbatim, time-anchored where they point at a moment (`--t SEC`). Never start the next step without
  the verdict.

## Crew
- Judgement stays in the main session: beats, plans, prompts, the facts handed to the director, verdict wording.
- Sonnet packets for mechanics (builds, renders, slicing, runners, ledger registration), haiku for lookups, both only
  with the director's go on that spend (rule 6).

## What this skill is not
It does not write beats, plans or prompts (cinematic-director and seedance-prompt-writing do), does not build Blender
scenes (blender-previs and blender-blockout do), does not run ComfyUI jobs by hand, and does not judge pictures. It keeps
the production honest: one ledger, one next step, one verdict at a time.
