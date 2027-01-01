# Craft: planning, running and reviewing generations

Holds on every step; most of it bites at Shots. Its aim is fewer wasted generations. The price planner, the take log and the pre-generation check are `scripts/film_production/takes.py` (commands: `pipelines/film/references/craft/takes-tool.md`).

## Ask first

- The whole scene or script, start to finish.
- The locked assets for it: figures, plates, voice clips, props. An asset with no motion test is flagged before anything is planned.
- What already exists: which performances and which actions have an approved version.
- What the edit has asked for, if a rough cut exists.

## Seven rules

1. **The first pass is 80%, and it is cut together early.** The first goal for a scene is getting its beats across, not perfect generations. A rough version of the whole scene goes into an edit fast, to show what lands and what needs cutting; dialogue that reads well can fall flat on screen. Nobody spends days perfecting one beat before the scene has been seen cut together. (An assembly needs the director's go.)
2. **Draft first, finish later.** Blocking, camera position and timing are judged in draft at 480p; the winner is rendered at the finishing resolution. The model is a little less capable in draft, so fights, crowds and heavy movement are tested at 720p. Results change between resolutions: the final check is at delivery resolution. To test one moment cheaply, shorten the clip, never lower the resolution. Draft is where the nitpicking happens, in one-line fixes ("Remove the smoke rising from the figures in shot 1"); only the shots that miss are regenerated.
3. **Test before you scale.** Every asset gets one or two test generations before a scene is built on it (`pipelines/film/references/craft/design-method.md`, Locking). Some faults show only under pressure, in one kind of action: flag every new scenario as a risk. Assets are locked, and so are prompts: lighting, behaviour, voices (`pipelines/film/references/craft/reference-scoping.md`, Locks). A video reference costs more; use one only when a costume or likeness keeps drifting and nothing else fixes it. For a voice, a 10 to 15 s audio clip is enough.
4. **Every generation has one job,** named at the top of its prompt:
   - **PERFORMANCE:** strong deliveries and clean dialogue. Only the blocking the story needs (who is lying down, who stands, who does what on which line). No loud effect over any line.
   - **BLOCKING / ACTION:** the action moment itself. No dialogue; figures start in position and go straight to the action.
   - No prompt is written without its label.
   - Check the inventory of approved versions first: performances covered, generate action; action covered, generate performances.
5. **Performances are not rushed.** A scene that reads as rushed is usually a duration problem (`pipelines/film/references/craft/performance-direction.md`, Timing).
6. **Deliver what the edit needs.** Three or four confident versions per shot, not everything generated. No editing while generating: aim for the closest usable material, not a perfect sequence. Once a rough cut exists, a revision targets the exact moment asked for and never re-runs a scene. A version can be right alone and still fail in the cut when its blocking does not match the next shot: check it against its neighbours.
7. **Log why generations work and fail** (below), and read the log before writing any prompt.

## The review loop

- Watch every version before another is run. Generating again without reviewing is how budgets disappear.
- Run the same prompt 2 to 3 times before changing it. One bad version can be a fluke; change the prompt only when the same fault shows in every version.
- Claude is given the clip, not only notes, and reports what it shows against the prompt.
- Fix one or two things per round. A long list of changes breaks what already worked.
- Lock what works; salvage a good moment from a bad version by describing it (`pipelines/film/references/craft/performance-direction.md`, Notes on a version).
- Save every prompt that works.
- **The cap:** about 5 generations per usable clip. Past 7, splicing the best parts of the versions in hand is usually the better way; it is advice, and only the dollar cap stops a version. The council adds a cap in dollars, set by the director before the first version, because a count of versions means nothing without a price.

## Breaking a scene into generations

For each generation the plan states: its label (PERFORMANCE or BLOCKING / ACTION); what it must deliver; its duration with room for pauses; draft, 720p or finishing resolution; its price. A run ends at a turn of the scene's beats (an act of it), never inside a line or an action, and is no longer than you can afford to make again: a run is made again whole, so one bad shot costs all of it (inbox P0005; a planning rule from a published workflow, not measured here). The source plans 15 to 30 s generations; the standing rule here is 10 to 15 s guide clips (`pipelines/film/06-seedance/prompt.md`, rule 7).

```
PERFORMANCE GENERATION, [scene], [N] s
Goal: clean dialogue and strong deliveries. Blocking is secondary.
Essential blocking only: [who is where, who does what on which line].
Clean dialogue audio: no gunfire, explosions or loud effects over any line.
[dialogue, word for word, with a performance note per line]
```

```
BLOCKING / ACTION GENERATION, [scene], [N] s
Goal: the action moment. No dialogue.
Figures start: [positions].
The moment: [the action, beat by beat].
Camera: [the coverage needed].
```

## Before every generation

- Is this a test? Then draft, or a shorter clip.
- Is every asset in the shot locked and tested?
- PERFORMANCE or BLOCKING / ACTION?
- Are there already enough versions of this? Check the inventory.
- Is a video reference really needed, or will an audio clip do?
- Was the last version reviewed, and did something specific change?
- Has the director seen this price and said go?

## The take log

One entry per version:

- **What Changed** since the previous version: one variable.
- **WIN:** the part of the prompt that worked and what it got right (camera, staging, performance, timing).
- **FAIL:** what went wrong and the likely cause.
- **FLAG:** the exact words that tripped a content filter. Flags are not always the words expected.
- **Stamp:** model, endpoint, resolution, date. A lock or a win holds for the model version it was made on and is retested when that changes.

Failures are recorded as carefully as wins. Claude writes the observed facts and the variable changed. WIN and FAIL are the director's words: nothing is logged as a win on Claude's judgement. Before a new prompt, a wording that failed before draws a warning ("last time this failed because ..."), and a failing prompt is compared with the logged wins to find what changed.

## What a take costs

fal Seedance 2.5 at 16:9, per the 2026-10-31 rate card; the runner's dry-run price line is the figure that counts.

| | 480p | 720p | 1080p |
|---|---|---|---|
| Per output second, no guide video | $0.2205 | $0.4730 | $1.164 |
| Per billed second with a guide video (guide seconds plus output seconds) | $0.1323 | $0.2838 | $0.6984 |
| 5 s, no guide | $1.10 | $2.37 | $5.82 |
| 10 s with a 10 s guide | $2.65 | $5.68 | $13.97 |
| 15 s with a 15 s guide | $3.97 | $8.51 | $20.95 |

- Image and audio references are free. `draft: true` renders 480p and can be completed later at 1080p only.
- At the source's cap, a 10 s guided clip is four 480p drafts and one 720p finish: $16.27 (about $98 per finished minute); with a 1080p finish, $24.56 (about $147).
- The source's platform, Dreamina, at November 2026 list prices: a 30 s draft about $4.50, full quality about $30, with video references $60 to $90 or more. The same 30 s on fal: $6.62 at 480p, $34.92 at 1080p, and with a 30 s guide video $17.03 at 720p or $41.90 at 1080p. Guided takes cost less on fal; unguided drafts cost less on Dreamina, which has no API route here.
