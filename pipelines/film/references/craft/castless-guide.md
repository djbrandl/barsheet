# Craft: the castless guide and added shots

The source's way of handing a Blender pre-vis to the video model: the pre-vis holds the camera, the video model holds the performance, and the cast is taken out of the guide so the model puts it back in, alive.

It departs from standing rulings and is not in use until the director rules: figures here are plain blocks that MOVE through every shot, "every event the audience must see is a keyed event in the blockout", and a parked block locked a character in place (`pipelines/film/rules.md`, Rules that hold across steps). The council's proposed trial and its decision rule are in `pipelines/film/references/research/2026-12-20-practitioner-method-council.md`.

## The castless render

1. Block the scene and the camera with simple stand-ins, as a pre-vis is built now.
2. Add one second to the start of the timeline: a static wide of the whole location, from high and to one side, showing every landmark the scene uses. The model learns where everything is before the camera moves in.
3. Hide every character stand-in from the render. Keep the set, the props, the vehicles and every camera move exactly as built.
4. Render it fast and flat at 24 fps (the source uses a viewport render, never a full lit one) and save it beside the regular pre-vis with CASTLESS first in the file name.
5. Stop there. The camera, the timing and the set are never changed to make the castless version work.

## The prompt

**Opening paragraph, always first.** It states, in plain order, what the take is and how the sources fit: the video is a guide for camera position, camera movement, timing and geography only; it contains no characters; the cast comes from the attached character images, placed as described below, with full performance, weight and physics; the look comes from the attached location image. Under the standing rule the prompt never describes how the guide looks (`pipelines/film/06-seedance/prompt.md`, rule 2), so the look line names what to match and stops.

**Putting the cast back.** For each character:

- where they stand, by something measurable ("seated on the bench left of the hearth"; "within one metre of the stable door");
- what they do as the camera passes them;
- what they say.

The guide holds the camera; the prompt holds the people.

**Close every prompt** with the sound line: only the dialogue and the physical sounds of the scene; no music.

The source's prompts for this route also carry no em dash (commas, full stops and hyphens only). The house grammar's own headings are unchanged.

## Adding shots the pre-vis never had

The guide is not a cage. A wide, a close-up or a reaction that was never blocked is written in, anchored to a beat, and the model returns to the guide afterwards. One line per added shot, in this exact form:

```
ADD SHOT: after [the line or action it follows], cut to a [shot size] of [character] [specific action]. Hold for [length]. Then cut back to the previz camera exactly where it left off.
```

- Use it for reactions, inserts, wides and small in-character moments.
- Keep the geography, the lighting and who stands where the same as in the guide.
- Every added shot returns to the guide camera exactly where it left off.
- An added shot lengthens the output past the guide. The standing rule sets the prompt's duration equal to the guide clip's (`pipelines/film/06-seedance/prompt.md`, rule 7); how the two are reconciled is unsettled here.

## Order of the finished prompt

Opening paragraph; cast placement; the beat-by-beat action with the ADD SHOT lines in script order; the sound line. Nothing else: no notes, no explanation.

## When it comes back wrong

| The version shows | Cause | Change |
|---|---|---|
| Figures slide or float | The guide was read as performance | Restate that the guide is camera and timing only; give the cast weight and footfalls in words |
| It looks like grey blocks | The guide was read as the look | Point the look at the location image, never at the guide |
| An added shot never came back | Its return line is missing | End it with "Then cut back to the previz camera exactly where it left off." |
| Someone switched places | Positions were not restated | Restate each character's measured position, in the added shot as well |

The first two rows hold for a guide of moving blocks too.

## What it changes if adopted

| Today | With a castless guide |
|---|---|
| Blocks carry every figure's position, path and timing | The prompt carries positions in words; the guide carries camera, timing and geography |
| A figure the beats move must move in the guide | No figure is in the guide |
| The hand-off sheet lists block events and motion states | The sheet would list camera events and landmarks, and each figure's measurable position per shot |
| Coverage is what was blocked | Coverage can be added by ADD SHOT lines |
