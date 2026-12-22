# Cinematic Director

Every scene gets thought and purpose; not every scene gets drama. This skill decides **what the audience must learn**
(the beats), then **why** each shot looks and moves the way it does, and records both in a plan a script can check. It
never writes the video prompt, builds nothing and spends no money.

The order is fixed by the director's ruling of 2026-11-01, after three fully animated 40 s concepts were built before any
beat or shot list was approved: **beats, then shots, then cheap pre-vis stills, then the blockout.** The method is
Scenario Labs' previs skill (Hjalti Hjalmarsson's Blender Studio method): write a beats-of-information list before any
shot, one fact per line; group consecutive beats into shots; a new treatment re-orders the same facts. Process and
reasoning: `_archive/tasks/research_previs_process_2026-11-01.md`.

Grounding for the craft rules: `projects/dnd_music_video/director_research_findings.md` (McKee on beats and value
shifts, Mamet on scene objectives, Mascelli's Five C's, Block's contrast/affinity, Murch's rule of six, StudioBinder / No
Film School / Every Frame a Painting craft references, plus the Seedance constraints) — every claim there is tagged
SOURCED or JUDGEMENT.

Pipeline: description -> story -> Suno song -> lyric map -> **cinematic-director stage 1 (beats)** -> *director
approves* -> **stage 2 (shots)** -> *director approves* -> inspiration images (Krea stills; each location's golden
set image; both tracks) -> blender-previs (pre-vis stills + animatic; `Track: full` only) -> blender-blockout (guide
clip) -> refs (character figures, one plate per shot camera) -> seedance-prompt-writing (from the blockout's hand-off sheet) ->
Seedance 2.5 via fal (the Replicate node is the alternate) -> edit -> upscale.

Two files per scene, both in `projects/<p>/scenes/<sid>/`, each registered in the film-production ledger as a version and
never edited once registered: stage 1 writes `beats_vNNN.md`; stage 2 writes a separate `plan_vNNN.md`.

## Inputs (ask only for what is missing)
1. The scene: what happens, who is present (with relative heights), where.
2. Song section(s) it covers, BPM and the lyric lines with their timings (from the lyric map). Bar length = 240 / BPM s.
3. Clip duration (4-30 s; a scene can span several clips).
4. Tone: comedy, menace, wonder, calm, triumph, grief.
5. Where it sits on the video's intensity curve: low, rising, peak, release.
6. The video's **signature-move ledger** (which once-per-video moves are already spent) from the video's plan file.
7. Canon: `projects/dnd_campaign/campaign_story.md` — never stage events the table didn't have.

## Stage 1 — Purpose card + Beats
1. **Purpose card** — `pipelines/film/01-premise/references/beats.md`. One sentence: "This scene exists so that the audience ___." The value
   line (opening -> closing, each + or -), the driver and what they want, tone, intensity target, and type: drama,
   comedy, breath or performance/concept. If nothing changes, it is a **breath scene** — shoot it as rest, not as
   drama.
   **Conceit** (director 2026-11-08, after take 1 of s01 lost the dance at Fury's beat): when the scene has one idea
   every action plays on (s01: every fight is a dance move carried on across the cut), write it as a header line
   `Conceit (<key>): <sentence> | Test: <one-line test>` and tag the move on the beats, `[<key>: <the move on both
   sides of the cut>]`. `beats_check.py` then refuses a development block with no tagged beat (opt a block out with
   `<key>: none (<why>)` on its D line) and, in the plan, a shot whose beats carry a tag without one in its intent
   cell. The tag travels: the blockout's Performance lines carry it (audit `conceit`), the hand-off sheet prints a
   `## Conceit` table, the prompt lint checks each shot's Action phase states the move, and the review site's beats
   checklist asks "reads on screen as the <key>". A beat whose fight half is not the move is caught here, at gate 1.
2. **Dramatic structure (3-8)** under `## Structure` — active verb + function (setup / development / turn / reaction /
   button) + the lyric or section under it + who dominates the frame, and now the **information beats it contains**.
   Mark the **turn** (exactly one; the value flips there). More than 8 = two scenes; fewer than 3 = a moment (fine in a
   music video).
3. **Beats of information** under `## Beats` — a numbered list in story order, **one fact per line**. A fact is
   something the audience must learn or see. Rules:
   - A beat names a fact, not a shot: "the mug is raised overhead", never "close-up on the mug". No camera words.
   - Two things the audience must learn on one line are two beats.
   - Mark `[added]` on every beat the director did not state. The director keeps or strikes each one.
   - End with a count line: `Count: N beats`.
   - **Size the list from the runtime**: a cinematic cut spends about 1.6 to 1.9 s per beat, so aim for clip seconds / 1.75
     beats (20 s -> 11 beats). Too few beats and the shots drag; too many and the cut cannot breathe.
   - A new treatment re-orders the same facts. To tell the scene another way, write a new beats list (same facts, new
     order, renumbered) and get it approved. Never reorder inside the shot table.

**GATE 1 — the director approves the beats list before any shot is designed. Nothing is drawn, built or rendered before.**
Write the header (without `Track:`), `## Structure` and `## Beats` to `beats_vNNN.md`; run `beats_check.py --beats-only`
on it; show the Purpose card, the structure and the beats. A desk turn writes no file for it: `beats_check` with `-` and the
words as the call's `text`, then `fp art <p> <sid> beats add -` with the same `text`; fp names and writes the file.

## Stage 2 — Director's Plan
Write a **separate** `plan_vNNN.md`. It copies the approved header, `## Structure` and `## Beats` verbatim, so
`beats_check.py` runs on the plan file alone, and adds `Track:` and the stage 2 sections. The registered
`beats_vNNN.md` is never edited. To change a beat, write the next `beats_vNNN.md`, get it approved, then write a new
plan version that copies it. In a desk turn both go with the call, as in stage 1: `fp plan <p> <sid> add -` for the plan.

Design each shot from its beats. Never lay shots over a finished performance.
4. **Track** — `Track: full` (plan -> inspiration images -> pre-vis -> blockout) is the default. `Track: quick`
   (plan -> inspiration images -> blockout; it skips only the pre-vis) only when the scene is at most 15 s, at most 4 shots, one location, **and the director
   chooses it**.
5. **Shots** — `pipelines/film/01-premise/references/shot-language.md`. Group consecutive beats into shots: nothing dropped, nothing in two shots,
   ascending order. For each shot fill one row of the `## Shots` table (`pipelines/film/01-premise/references/plan-format.md`): beats, size, lens,
   camera height, **hold or one move** defaulted by rule 1 — a move names its motivation (character movement, attention
   shift, reveal, emotional change); an action-beat hold names its reason — duration in whole seconds on the bar grid,
   **intent** (the reason for any non-neutral choice, `neutral` otherwise) and the cut trigger and type. Below the table,
   one prose entry per shot with its action, screen sides and one line **"because ___"**; flag shots whose meaning
   depends on exact framing as **keyframe candidates**.
6. **Floor plan** — the action line (all cameras on one side), the journeys, where each camera stands, in words.
7. **Inspiration** — `pipelines/film/01-premise/references/inspirations.md`. Reach for a named shot idea only when its earning condition is met.
8. **Runtime** — total seconds, beats, seconds per beat against the 1.6 to 1.9 budget. The song may force an overrun;
   the check warns, and the rhythm check says why.
9. **Rhythm check** — the checklist below, then
   `python scripts/film_production/beats_check.py plan_vNNN.md --approved beats_vNNN.md` must pass. `--approved` fails
   on the first beat whose number or text differs from the approved beats file, so the plan cannot drift from what the
   director signed off.

**GATE 2 — the director approves the plan (table, floor plan, runtime) and its track (`quick`, `full` or `direct`; a direct plan has no floor plan) before pre-vis
or blockout starts.** The track is the director's choice; show both consequences when proposing `quick`.
