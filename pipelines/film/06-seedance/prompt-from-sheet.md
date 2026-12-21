# Seedance prompt: from hand-off sheet to prompt, and the house rules that stay

## From hand-off sheet to prompt
The `blender-blockout` skill writes the sheet (`scripts/blender/handoff_sheet.py`), every number read off the built
scene. Its section names are the ones below.

| Sheet section | Becomes | How |
|---|---|---|
| Format line | the duration figure | the seconds of the job's clip, which is a slice of the blockout: "<N>-second 3D blockout video" in Subject, "Total video duration: exactly <N> seconds" in Blockout fidelity, the ending line; equals the job duration. File names on this line are for the director, not the prompt |
| Colour legend (Colour, Display, Element, Becomes) | cast lines by role | Subject and Action name each person by role and what they do, anchored to their label ("matches `image_3`"); Colour and Display are never written. Head, hair and identity-feature rows feed the character line. POV rows (the viewer's own hands, thumbs, sleeves; held props) feed the Camera "what the camera is" paragraph and the Subject limit on which body parts may appear |
| Set palette (Colour, Display, Elements, Becomes) | the real materials and light sources | name what "Becomes" says in the environment entry and Style (worn seats, fluorescent tubes); an emissive row is a real light source; the colours are never written |
| Cut list (Shot, Camera, Frames, Start, End, Duration, Lens, Size, Move, Cut in) | the order of the Action subsections and the Camera delegation | one phase per shot or run of shots, its heading opening with the shot's start time as mm:ss.mmm from the job clip's start (hard rule 3); Size, Move and Cut in name the phase and state the shot's composition ("the close-up", "Bronson small at lower centre"); shot numbers, frame numbers and lens are dropped |
| Cast (Figure, Style, Colour, Height, Pose, Features, Becomes) | the character lines | heights in words; Pose is kept (seated stays seated); Features go in the identity line; a featured figure gets a paragraph, an extra gets a clause |
| Entities: Blocked as proxies | the real object, named plainly in Action | "the boxes on the bench = luggage" becomes "luggage on the bench"; the stand-in is never mentioned |
| Entities: POV held prop | Camera and Subject | the clip shows only the held thing, as a block fixed to the camera; the prompt describes the viewer's own hands and sleeves holding it; never the face or the body |
| Entities: Text only, not in the clip | an Action line plus a counting rule | the rule goes in Character and environmental continuity ("no more than four pedestrians") |
| Artifacts, with timecodes | Action phases and lighting cues at their timestamps (job-clip time) | near-black frames are a real blackout, not a gap: the phase says "the lights fail" and what the dark hides, never "a gap" or "a missing frame"; other light-level lines become lighting cues; a POV prop block at the frame bottom is the thing the viewer holds, and the prompt adds the viewer's own hands; a floor grid is replaced by naming the real ground once in the environment entry; engine and audit lines are for the director |
| Events (with timecodes) | the Action subsections, in time order | each event's timecode, shifted to the job clip, opens the sentence that places it ("At 00:02.792, ..."); each event becomes what the audience sees, with its order sentence and what must not happen yet |
| Motion states | sentences in words | "creeps forward", "sits perfectly still": a state; light changes listed here become Action cues at their timestamps |
| Tie-breaks | Camera, the Action opening, Highest-priority | the clip defines the camera path and wins any disagreement about motion, position, timing or a light change; each figure and object in `video_1` is the real person or object this prompt and the references describe, at the position and scale the video gives; seated stays seated, nobody is added |

## House rules that stay (copied over from the old skill, not weakened)
- `generate_audio: true` always. **No music in the prompt**; the song is laid in post. The audio-policy sentence goes in
  the *Audio and dialogue performance* group (`pipelines/film/06-seedance/references/audio-voice.md`).
- **Voice:** a voice clip is attached as audio and bound timbre-only in its definitions entry. The voice identity card
  is pasted verbatim into the Spoken language lock. Spoken lines are staged in close or medium close.
- **A spoken line is quoted identically wherever it appears.** The exact line goes in the Spoken language lock. It may
  be quoted again in the Constraints audio group and in the highest-priority paragraph, character for character, never
  paraphrased; a piece of the line quoted for emphasis must be an exact piece. Why: a reworded copy gives the model two
  lines to speak. The lint compares every quoted copy with the lock's line (apostrophe style and trailing punctuation
  are ignored). Do not attach notes to single words of the line.
- **Name moves, never poses** (director 2026-11-08). A performance line names the recognisable move and its target
  (breakdancing, a windmill into a flare; a spinning kick to the zombie's head) and never the shape the body holds
  between moves ("arms tucked, legs together", "arms crossed", "knees bending, one hand touching the path"). Those words
  are instructions: the tuck rendered as a ball. The lint fails them in Action.
- **Figures the guide does not show.** When the sheet's `## Figures in the clip` table lists a figure as hidden for a
  shot, `video_1`'s definition says the clip shows that place without them, and that shot's Action phase places the
  figure in words: its place in frame, its height and its size relative to the frame, read off the sheet's Motion
  states. The test proved words alone drift on height at a cut ("three metres up" left through the top of frame), so
  state the place in frame at the cut, not a height in metres.
- **Neutral wording for struggle and death.** A violence pre-check kills runs at $0.
- **One image, one purpose (director 2026-11-04).** No collages and no multi-panel sheets, for characters or places.
- **Character figures:** a single full-body figure on plain white with a soft cast shadow (1024x1024, standing,
  three-quarter view), heights in words, no size charts or line-ups. Another view or state of a character is another
  image.
- **Location plates define the shot's framing AND its look.** The video model follows a plate's framing over the
  guide's (Seedance and H3 trials), so every plate is painted from the shot camera it serves
  (`krea/krea2_blockout_plate.json`, film-production "Location plates"): one plate per shot, each its own image. Its
  definitions entry says which shot and timestamp it serves and that it defines that shot's framing, environment,
  materials and light; it never defines who stands where (the video does) and holds no people.
- **All references at or below output size** (`projects/dnd_mv_dragon_waltz/tools/refs_at_output_size.py`); **30-image cap**.
- Two named cut types; the word "glitch" alone renders as a dissolve, so always write the mechanics:
  - A **white tear** is written "a one-frame white flash then a hard cut, no dissolve".
  - A **strobe glitch** (the sheet's Artifacts line "strobe glitch") is written "for a fraction of a second the picture
    jolts and tears sideways and strobes between <state A> and <state B>, then locks hard on <state B>, clean, no
    artefacts afterward, on the identical framing", with its sound sting (a needle-scratch / tape-screech), a ban on
    dissolve, fade, crossfade and morph, and a fence: "after the lock the image is clean and stable for the rest of the
    video". Camera: the jolts belong to the glitch, the camera stands still. Dragon Waltz s00, 2026-11-02.
- Pairs who must not embrace are named as **separate pairings**, each one stated.
- **English prompts.** A refusal mentioning real people or privacy is a reference problem (face classifier): make the
  reference more painterly.
