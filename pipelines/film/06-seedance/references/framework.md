# The grammar, section by section

Taken from the Haunted Subway prompt (`example-haunted-subway.md`), the one Seedance 2.5 reference-to-video prompt that
worked. Every template below is a pattern found in that text. The rules in `pipelines/film/06-seedance/prompt.md` (labels, banned words, time only
as the video's timestamps, describe never narrate, no cap, duration equality) apply to every section. Where a template
below or the Haunted Subway example tells a story or carries no times, the 2026-11-04 rules win. Write in **English**. Sections appear in this order and
nowhere else: Subject, Action, Camera, Style, Constraints.

The prompt's input is the blockout **hand-off sheet** (section 6). Write from the sheet, not from memory of the scene.

## 1. `## Subject`

### Reference asset definitions
Open with this sentence, then a blank line, then one bullet per attached reference in attachment order (images by slot,
then the video, then audio):

```
Reference asset definitions — use these exact labels throughout the generation:

- `image_1` — <Short name>: Use as the definitive reference for <role>. It establishes <what it may define>. It does not define <what it must not>.
```

Rules for every entry:
- The label is in backticks and starts the bullet. One entry per reference. A reference with no entry is not attached.
- **May define** (pick what applies): identity, face, hair, build, wardrobe, props, proportions, heights in words /
  environment, materials, era, light, palette, period details / look.
- **Must not define:** for a character sheet, camera framing, the opening composition, where anything stands, the
  white sheet background and the sheet layout. For a location plate, where anything stands (the video gives that) and
  people (it holds none); a plate DOES define the framing of the one shot it serves (director 2026-11-04: the model
  follows the plate's framing over the guide's, so each plate is painted from its shot camera). A reference's strongest restriction goes in an `Important:` paragraph
  right under its bullet (the working prompt does this for the character sheet: it is "NOT a camera-framing reference").
- Describe the reference in words only as far as the prompt needs to bind it (age, hair, garments, props). The picture
  carries the rest.

| Reference type | Entry says |
|---|---|
| Character sheet (single figure on white) | definitive reference for that person: face, hair, build, wardrobe, props; not framing, not the white background, not the sheet layout |
| Location plate (one per shot, painted from that shot camera) | reference for the framing of shot <shot> at <mm:ss.mmm> and its environment: materials, era, light, palette, set dressing; not where anything stands, no people |
| Style master | reference for painting or rendering style, palette, materials; nothing else (its subjects and angles are not part of the shot) |
| Voice clip | `audio_N` — <Name>'s voice clip: voice timbre only; do not speak any words from it |
| The video | see below |

**The video entry** names the clip "the <N>-second 3D blockout video" and makes it "the definitive reference for all
camera movement, viewing angles, shot order, action beats, lighting changes, character positions, spatial continuity,
reveal timing, final framing, and total duration. Match the existing animation and pacing exactly." Add nouns only for
things this piece really has (blackouts, a match cut). Never say what the video looks like.

### Cast list (no premise)
After the definitions: one line per figure, its label, its name and where it stands in frame ("Bronson, matching
`image_1`: frame left in the ballroom."). If two figures could be confused, add their relative position or height in
words. No premise, backstory, theme or mood (director 2026-11-04). Never name a stand-in colour.

## 2. `## Action`

### Opening paragraphs (word for word)
```
The supplied <N>-second `video_1` 3D blockout is the absolute authority for all animation, action timing, character placement, camera movement, lighting changes, and scene transitions.

Reproduce the exact sequence of events established in `video_1`. Do not create a new interpretation of the scene or redistribute its timing.

The following descriptions establish visual content, identity, audio, and performance only. They must fit within the existing blockout choreography without introducing new action beats or changing the pacing.
```

### One `###` subsection per shot or event phase, in time order, headed by its timestamps
Read the phases off the sheet's Cut list and Events (with timecodes), shifted to the start of the take's clip. Head each
subsection with its timestamp range and what is shown (`### 00:07.000–00:10.000 — Plaza: the dragon lands`). Write each
event's time inline where it starts ("At 00:02.000, ..."). Each subsection holds, as short plain sentences:

1. **What is in frame**, in the video's order: who and what, where in frame, real objects by their real names. No
   narrator transitions ("the piece opens", "on the haul comes"), no story.
2. **Identity reminders:** "matches `image_N`" at every appearance of a person or place that must hold.
3. **Performance:** breath, expression, gesture, posture, how the person moves. Emotion through actions.
4. **Sound cues at their timestamps or tied to the event:** "At 00:07.400, the thud of the landing." Never a loose
   "after 5 seconds".
5. **Order sentences** wherever order is the point: "The order is essential: a → b → c → d."
6. **What must NOT happen yet:** "The elderly woman must not appear before the rightward turn reveals her."

The blockout never shows how a body moves (ruling 2026-11-01: figures are plain blocks). Write the performance in full
in every subsection, with full-body mechanics (the sheet's Performance lines), and bind it to the clip's placement:

```
<Describe the performance in full.> It is performed within the positions and timing `video_1` gives for these figures; if the shot provides insufficient time, minimize it rather than change the camera or duration.
```

Say the same thing once more in Constraints (section 5) so the fence sits in two places.

A light change in the clip is a story event, and darkness is real darkness in the scene. Near-black frames in the
sheet's Artifacts are a blackout: write "the lights fail" or "the car falls into complete darkness", say what the dark
hides, and never call it a gap, a cut, a fade or a missing frame.

Describe a motion state in words when the sheet lists one ("creeps forward", "stands perfectly still"), because a slow
stand-in move reads either way on screen. A state is not a timing.

### Spoken language lock (only when someone speaks)
```
### Spoken language lock

ALL SPOKEN DIALOGUE MUST BE IN <LANGUAGE>.

<Name> speaks exclusively in clear, fluent <language>. <Name> speaks the exact line below, word for word.

No translation, paraphrasing, improvised speech, or additional dialogue. No invented syllables, gibberish, or unintelligible vocalizations.

Exact spoken dialogue — <Name>:

“<the line>”

<Name>'s voice: <voice identity card, pasted verbatim>.

<Delivery: pace, emphasis, expression, what the face does while speaking.> Preserve accurate lip synchronization.
```
The exact line is quoted here. It may be quoted again in the Constraints audio group and in the Highest-priority
paragraph, but always **identically**, character for character, never paraphrased; a piece quoted for emphasis must be
an exact piece of the line. The lint compares every quoted copy with this one (apostrophe style and trailing
punctuation are ignored). The marker `Exact spoken dialogue — <Name>:` is what the lint reads, so keep it. The voice
clip is bound in its Subject entry as timbre only. Laughs, breaths and gasps are named as nonverbal in this
subsection. Stage the line in a close or medium close moment of the blockout.

### The ending subsection (last)
```
### <mm:ss.mmm> — Ending: <what is on screen>

After <the last event>, <who> remains <where>. <What stays still.>

The scene remains on <the final image> until the <N>-second video ends.

Do not cut to black, fade out, or introduce any additional ending.

The existing `video_1` blockout controls the exact duration of <the last event> and the remaining hold.
```

## 3. `## Camera`
1. **One delegation paragraph:** "Use `video_1` as the definitive camera animation reference. Reproduce its camera
   animation as closely as possible, including the exact camera path, timing, viewpoint, height, orientation, framing,
   pauses, and final close-up." Add the piece's own events if they are camera events (head turns, blackout alignment).
2. **What the camera IS in this piece**, only if it is a character: whose eyes, eye height, "the camera remains at her
   natural eye height and follows the exact orientation established by `video_1`". Otherwise omit.
3. **Order of reveals as a camera matter:** "Only after the laugh does the camera turn right, revealing ...".
4. **Prohibitions:** "Do not independently introduce camera pushes, dramatic zooms, handheld shaking, additional head
   turns, lens changes, or new coverage."
5. **Last line:** "The blockout's actual camera animation must always take priority over simulated naturalism."

A reference must never be read as a camera reference: say so when a sheet or plate could be mistaken for an opening shot.
