# Blender blockout: the Seedance guide clip

The guide clip is the one input Seedance copies motion from. It copies the camera path, framing, lens feel, easing,
cut points, shot lengths, the position and scale of every mass, facing and every trajectory. It invents everything
else: materials, faces, wardrobe, sound, and any event the clip does not show. So this stage has full authority over
motion and layout and none over look. A director's pre-vis (blender-previs) is judged for idea and rhythm; this clip
is a different artifact, built after that approval, and is never shown to the model as an animatic.

Depth: the vendored Scenario toolkit (MIT, read-only) at
`scripts/blender/vendor/scenario-skills/skills/dcc/blender/scenario-blender-blockout/`: `SKILL.md`,
and in its `references/` folder: `contract.md` (names, dimensions, lenses, rigs, handheld budgets), `cast.md` (stand-in styles; its `jointed` and `mannequin` styles are retired here, rule 4),
`audits.md`, `handoff.md` (sheet template, tested limits). Our layer, thresholds and file
shapes: [pipelines/film/03-previs/references/blockout-rules.md](pipelines/film/03-previs/references/blockout-rules.md). Process: `_archive/tasks/research_previs_process_2026-11-01.md`
(section 6a describes the working guide clip).

## Where it sits

cinematic-director (beats, plan) -> inspiration images (the approved stills folder, with each location's golden set
image) -> blender-previs (pre-vis stills, animatic; approved) -> **blender-blockout** (guide clip, sheet, job clips;
approved) -> refs (character figures; one plate per shot camera from `krea/krea2_blockout_plate.json`; any conform
version) -> seedance-prompt-writing -> take -> side-by-side review. Steps and gates: film-production.

## Inputs

- **Shots.** Full track: the approved pre-vis version folder (its `shots.json`: the plan cells, subjects, and every
  camera's location, aim and lens as placed). Quick track: the plan `.md` with the shot table
  `| id | beats | size | lens | height | move | dur | intent | cut |`. `dur` is whole seconds (bar lines). Each
  row's `cut` cell is the cut out of that shot; `match` in it makes the next cut a match cut.
- **cast.json** (project-wide): `{"name": {"height_m", "colour": [r, g, b], "features", ...}}`, the same colours as
  the pre-vis and the prompt.
- **set.json** `figures_off` (director's staging rule, 2026-11-08): `{"sh050": ["zephyros"], "sh080": ["*"]}` hides
  those figure blocks from the guide render on that shot only. The block stays where its place in frame must hold (a
  match cut's landing side, a hit on a head, an over-the-shoulder pair, a figure on a ledge, size against a dragon); it
  goes off where the performance should breathe (a solo dance). Hidden figures keep their keys: the audits judge them,
  the sheet's Motion states still say where they go, and a `## Figures in the clip` table says per shot what the guide
  shows and what the prompt must place in words. Why: the no-block test (`jobs/s01_zephyros_noblock_v001`) carried
  camera, cut and place from a figure-less guide and the director preferred its animation; the blocks had bought only
  placement at the cut and the hit. A figure with visibility keys of its own (a swap, a POV part) cannot be listed.
- **set.json**: the pre-vis set file's boxes (`dims`, `loc` = bottom centre), recoloured near the real palette,
  plus the blockout's keys: `emissive` fixtures, `lights`, `world_rgb` ambient, `seat` boxes, `becomes`, and a
  `seated_on` per mark.
- **scene.py**: the hook file you write for the scene's performance (below). Optional: the song and its offset.

## The ten rules

1. **Full authority over layout, paths, timing and camera; none over look or performance.** The model copies the
   camera path, framing, lens feel, easing, cut points, shot lengths, and where every mass is, how big it is, which
   way it faces and where it travels. It invents the materials, faces, wardrobe, sound, and HOW a body moves: steps,
   gestures, a lift, a tumble, a bow. *Why:* the division of layout and camera is what the model does with a
   reference video, and take 1 of Dragon Waltz s00 (2026-11-01) proved it also copies limb animation literally: a
   box-limbed waltz came back as a box-limbed waltz. Director: "We need just general boxes. Leave Seedance to do the
   animation. We just place the rough location of the subjects and we worry about camera motion."
2. **Every placement event the audience must see is keyed and visible; no performance is keyed.** Keyed: a figure's
   location and heading over time (a path, a jump, a rise into the air, a drop to the floor), a swap (one figure
   hidden, another shown), a light change (emission or energy keyed), a cut. Never keyed: limbs, head turns, reaches,
   poses, dance steps, a bow. There is no exception (director, 2026-12-07: the guide stops at blockout; body
   animation is not an option, a fallback or a test). Those go on the hand-off sheet as **Performance (text only)** lines, registered with
   `L.performance`, and the prompt carries them. When the plan has a Conceit line, the Performance line of every shot
   whose intent cell carries `[<key>: ...]` carries the tag too, in its text (`L.performance(a, b, "... [dance: the
   twist becomes a whirling tornado of green flame ...]", who=...)`); the `conceit` audit refuses the render otherwise,
   and the sheet prints a `## Conceit` table (shot, plan tag, the Performance line) that the prompt lint reads.
   Register each placement event with `L.event`; `qc_events` proves it
   moves and is on screen. *Why:* if the clay does not show WHERE, Seedance invents the layout (that is how we got
   "hugging"); if the clay shows HOW, Seedance copies the clay's stiffness.
3. **Set complete, at scale, coloured near the real palette (seat blue, wall cream), never previs grey.** Lights are
   real: emissive fixtures, one key light, blackouts and flickers keyed. *Why:* the working Haunted Subway clip was
   a whole coloured car, rendered lit. A grey box set hands the model nothing, and a bare grey playblast was once
   refused at a provider's input screen.
4. **Figures are plain blocks in reference colours.** Every figure is a `block`: one body volume at the cast height
   plus a head sphere, no limbs, no posed parts. Seated figures are a shorter block on the seat. A swap between two
   states of one person is two blocks that differ only in colour or head, swapped on the cut. `jointed` figures and
   modelled identity features are retired (director, 2026-12-07). *Why:* limbs make the model copy a stiff
   gait and a stiff dance (Scenario's cast tests; Dragon Waltz s00 take 1).
5. **Camera grammar.** One camera per shot, bound to a `CUT_` marker, hard cuts, zero transition frames. One lens per
   shot, never keyed across a cut. Moves are Bezier-eased, and keys run 12 frames past every cut. Handheld is only
   NOISE modifiers. Reframe by moving the aim target. No static camera two cuts in a row (a plan rule: the audit
   records the plan's consecutive HOLDs as a warning), and every move has its motivation in the plan. Match cuts hold the hero's screen position within 0.02 on an identical lens. The camera
   locks on the actor, not on the space they will enter: on a moving shot the principal's whole head stays in frame
   on every frame (`qc_lock`, every 2 frames). *Why:* a key on a cut freezes motion there, a lens step reads as a pop,
   and keyed jitter reads as shake. A frame waiting on empty space hands the model a shot without its actor, and the
   take loses them or invents their entrance.
6. **Audits before anyone looks.** These are the vendored audits (frames, cuts, framing, occlusion, distance,
   intersections, ground, handheld, state) plus ours: plan agreement, glitch match, headroom, actor lock, size >= 25 %,
   contact gap >= 0.02 m, camera continuity, screen sides, events, set palette. The audit json must hold no problems. Then
   look at the contact sheet: the first, middle and last frame of every shot, plus every event frame. *Why:*
   numbers catch what eyes skim past, and eyes catch what numbers cannot see, such as a hand that reads as a tray.
7. **Guide clips run 10 to 15 s.** A longer scene is several job clips cut on shot boundaries, each one continuous
   performance (`slice_jobs.py`). *Why:* Scenario's 10 to 15 s clips held layout and its 20 to 30 s clips drifted.
   Our 9 s job held and our 30 s job drifted.
8. **The sheet is written from the scene.** Every number on it is read off the build (`handoff_sheet.py`), never
   retyped, and the sheet is the prompt's input. *Why:* a retyped cut time drifts from the clip, and the clip wins.
9. **Judge the take on a synced side-by-side** with the guide clip (`side_by_side.py`). A geometry miss goes back to
   this stage; an identity or look miss goes to the refs or the prompt. The director gets facts, never verdicts.
   *Why:* single frames hide drift. The sweep shows it.
10. **The script is the source of truth; the live .blend is scratch.** Anything placed live (Blender MCP, port 9877)
    is written back into set.json or scene.py and re-rendered as the next version. Nothing is overwritten; versions
    are `_v###`. *Why:* only a script reproduces the clip after a note.
