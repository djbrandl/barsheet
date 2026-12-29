# Framework: the hand-off sheet and the skeleton

## 6. The hand-off sheet, and how each section becomes prompt text

### Sheet layout (the `blender-blockout` skill writes it with `scripts/blender/handoff_sheet.py`; every number is read off the built scene)
```
# <scene> blockout hand-off
Format: <fps> fps, <W>x<H>, frames <a>..<b> (<seconds> s). Guide clip: <file>. Stills: <dir>. [Environment pass: <file>]. Rendered lit with <engine>.
## Colour legend    Colour | Display | Element | Becomes (reference)    (figure rows, head rows, a POV character's held prop)
Set palette         Colour | Display | Elements | Becomes             (set masses; emissive rows are real light sources)
## Cut list         Shot | Camera | Frames | Start | End | Duration | Lens | Size | Move | Cut in
## Cast             Figure | Style | Colour | Height | Pose | Features | Becomes
## Entities         - Blocked as proxies: ...   - POV held prop: ...   - Text only, not in the clip: ...
## Artifacts, with timecodes     near-black frames (a real blackout), light levels, a POV prop block at the frame bottom, engine and audit notes
## Events (with timecodes)      the story events, in time order
## Motion states    camera motion, "sits / stands perfectly still", registered moves, light changes with timecode
## Tie-breaks       five fixed lines (the clip wins; a light change is a story event; seated stays seated; ...)
```
The sheet covers the whole blockout. The take's clip is a slice of it cut on shot boundaries, so a prompt uses only the
Cut list rows, Events and Artifacts inside its slice, and its duration is the slice's length.

### Worked mapping: the Haunted Subway prompt read back as a sheet
The real sheet for that take was not available, so the left column is what such a sheet would have to contain for the
prompt's lines to be true. Quotes are from the prompt.

| Sheet section | Prompt line it produced |
|---|---|
| Format line: 21 s | Subject: "`video_1` — 21-second 3D blockout video"; Constraints: "Total video duration: exactly 21 seconds."; Ending: "until the 21-second video ends" |
| Colour legend: the elderly woman's stand-in becomes `image_4`; POV rows (the viewer's own hands, sleeves); the young woman has no stand-in body | Subject: "matching `image_4`"; Action at every reveal: "Her appearance matches `image_4`"; Subject limit: only "her hands, forearms, denim sleeves, waist, lap, and upper legs" may enter the frame; the colour is never written |
| Cut list: one continuous first-person take with a look-around, a pause and a right turn | Camera: "Use `video_1` as the definitive camera animation reference ..."; Action order sentence: "empty subway → look around with nobody visible → return to a straight-ahead view → pause → hear the elderly woman's laugh → turn right → discover her sitting at the far end of the subway" |
| Entities, Text only: passengers are extras | Action opening: passengers match `image_2` and `image_3`; Continuity: "No additional passengers after the initial disappearance." |
| Artifacts: near-black frames (a blackout) | Action subsections "First blackout" and "Successive blackouts": "As the lights start to fail, the young woman begins breathing slightly heavier."; "During each blackout, the elderly woman's position changes instantaneously while the screen is completely dark."; "Do not add extra blackouts, additional appearances, or intermediate positions." |
| Events: laugh, right turn, reveal, the next positions, the close-up | the Action subsections in that order (the Haunted Subway prompt predates the 2026-11-04 timestamp rule; a prompt written now heads each with its timestamp) |
| Motion states: she is revealed in new positions, never walking | "The elderly woman never visibly walks, slides, or moves between these locations." |
| Tie-breaks: the clip wins; the clip owns the camera; a light change is a story event | Action opening: "must fit within the existing blockout choreography"; Camera: "the blockout's actual camera animation must always take priority over simulated naturalism"; the dark is written as real darkness |
| Not on the sheet: the reaching hand, the line, the laugh, the gasp | The hand is fenced in Action and again in Constraints as "a localized performance enhancement"; sounds sit in Action relative to events and again in Audio |

### Cast lines from the Colour legend and Cast (any piece)
Colour legend row: `| blue | #2255cc | FIG_lead (lead) | the lead, image_2 |`.
Cast row: `| FIG_lead | featured | blue | 1.80 m | standing | goggles | goggles, scarf | the lead |`.
Prompt (Subject): "<Name> is the lead, tall, wearing goggles and a scarf, matching `image_2`." No colour, no figure name.
Action: "At <mm:ss.mmm>, <Name> crosses toward the door", at the time the sheet's Events give, shifted to the take's clip.

## 7. Skeleton (fill every `<...>`; all five sections, every attached label)

```
## Subject

Reference asset definitions — use these exact labels throughout the generation:

- `image_1` — <Name> character sheet: Use as the definitive reference for <role>. It establishes <face, hair, build, height in words, wardrobe, props>. It does not define camera framing, the opening composition or the white sheet background.
- `image_2` — <Location> plate, shot <shot>: Use as the reference for the framing of the shot at <mm:ss.mmm> and for <materials, era, light, palette, set dressing>. It does not define where anything stands and holds no people.
- `video_1` — <N>-second 3D blockout video: This is the definitive reference for all camera movement, viewing angles, shot order, action beats, lighting changes, character positions, spatial continuity, reveal timing, final framing, and total duration. Match the existing animation and pacing exactly.
- `audio_1` — <Name>'s voice clip: Use for <Name>'s voice timbre only. Do not speak any words from it.

<Cast list: one line per figure: <Name>, matching `image_1`: <where in frame>.>

## Action

<the three opening paragraphs from section 2>

### <mm:ss.mmm>–<mm:ss.mmm> — <Opening phase>

At <mm:ss.mmm>, <what is in frame and where.> <Identity reminder: matches `image_1`.> <Performance; sound cue at its timestamp.> <What must not happen yet.>

### <mm:ss.mmm>–<mm:ss.mmm> — <Turn or reveal phase>

At <mm:ss.mmm>, <what is in frame and where.> The order is essential: <a> → <b> → <c>.

### Spoken language lock

<section 2 template>

### <mm:ss.mmm> — Ending: <what is on screen>

<section 2 template>

## Camera

<section 3: delegation paragraph, what the camera is, prohibitions, priority line>

## Style

<section 4>

## Constraints

Blockout fidelity and timing

<section 5 bullets>

Reference fidelity

- `image_1`: <role in one line>.
- `image_2`: <role in one line>.
- `video_1`: Definitive <N>-second reference for camera animation, scene timing, blocking, and ending.
- `audio_1`: <Name>'s voice timbre only.

<Mechanic group label>

- <order and prohibitions>

Character and environmental continuity

- <bullets>

Audio and dialogue performance

- <bullets>

Final frame

- <bullets>

Negative prompts

no <...>, no <...>, no subtitles, no captions, no text overlays, no extra shots, no altered event order, and no changes to the established <N>-second 3D blockout timing.

Highest-priority instruction: `video_1` is the definitive <N>-second motion, camera, and timing blueprint. `image_1` controls <...> only. `image_2` controls <...>. `audio_1` supplies <Name>'s voice timbre only. Preserve <the key order of events>. End on <the held image> without cutting to black.
```
