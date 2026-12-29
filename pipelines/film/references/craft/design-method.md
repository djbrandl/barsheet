# Craft: designing a cast member, creature or prop

Used in Storyboard (exploring) and Assets (locking). The stills route is Krea 2, Nano Banana 3 (`pipelines/film/references/craft/stills-nano-banana.md`) or Seedream 5.5 (`stills-seedream.md`, beside it). Renders are local Krea 2 on the director's go; a paid image model is its own spend. Krea wording: `pipelines/film/references/craft/krea-prompting.md` (for a person, its slot order governs slots 3 to 6 below).

## Why this method

A category noun alone ("a bear", "a knight", "a dragon") returns the model's average, the same one everyone else gets. Build the other way round: a real, named base with real anatomy, then one to three things that should not be there, each written as a physical object.

## Ask first, in one message

- What does it do in the scene, and how big is it next to a person?
- One register only: frightening, funny, endearing or sad.
- Seen once, or does it come back? Alone, or a group?
- What look is already locked for the project (style, palette, golden images, canon)?

## The loop

1. **Six designs.** Write six prompts for six different designs of the same subject. Change the base, or change the wrong thing, from design to design. Never hand over one design.
2. **Merge.** The director names the parts they want from each design. Write one prompt that merges those parts and nothing else.
3. **One change per version.** Number every version. Each version changes one thing, so the director knows what that change did. A hero design can take dozens of versions (the source reports 88 for one); local renders cost time, not money.
4. **Lock** (below).

## Prompt order

1. **Medium.** For photoreal: "A real photograph of" or "Photorealistic full-body portrait of". For a styled project, the project's style line.
2. **The base, by name, and its size** against something everyone knows ("as tall as a doorway", "the size of a house cat", "longer than a rowing boat").
3. **Framing:** full body, slight three-quarter view, the pose, what it stands on.
4. **Real anatomy** in plain physical words with exact colours: coat or skin, eyes, teeth; for a person, face, hair, build and each garment.
5. **The wrong things, one to three.** For each: where it attaches, how many there are, what it is made of, what it ends in. ("From the base of each horn, four thin glass-clear tubes hang to the jaw; each ends in a small brass hook.")
6. **Wear,** if it has lived a hard life: scars, sores, dirt, moss, dried blood, frayed cloth.
7. **A scale object** on the floor beside it: "a life-sized helmet beside one paw for scale".
8. **Backdrop, the same every time:** a seamless neutral studio background, even light, a portrait lens (85 mm; 50 mm for a full person-shaped figure; 35 or 50 mm for a very tall or very wide subject).
9. **Close on the surface,** for a photoreal project: true-to-life skin with pores, real fabric weight and wear; photoreal, no computer-generated look, no text, no watermark.
10. **Settings last.** The aspect follows the subject's shape: 16:9 for a long body, 7:3 for a group or a low, wide subject, 3:4 for an upright figure, 1:1 for a stout one. On a model with a stylisation setting: low for endearing, high for menace. Krea 2 has no such setting; no equivalent is tested here.

## Rules

- **Restraint.** It reads as a living animal or person with a few extras. Stop at three wrong things.
- **Name the base.** Never "monster", "alien" or "fantasy creature" as the noun.
- **The object, not the adjective.** "A second row of small hooked teeth behind the first" works; "terrifying teeth" does not.
- **One backdrop for every design in a project,** so the video model takes the subject and nothing else. The standing ruling is white with a soft cast shadow (`pipelines/film/rules.md`, rule 5); the source uses seamless mid-grey.
- **A location is its own image** with no subject in it, opened as "A real photograph, wide shot".
- **A group in one image** (source practice): every member in one frame, each described differently (coat colour, ear shape, size), so it reads as a litter and not as copies. This departs from "one image, one purpose" (rule 4) and is not in use until the director rules.

## Patterns in the source's design set

- **The scale object comes from the subject's own world and size:** something a person wears or carries for a small creature, a saddle for one the size of a pony, a skull for a giant.
- **A family from one template.** Three builds of one species share every sentence but the build (tall and spindly, short and stout, squat), so they read as kin.
- **One motif across species ties a world together:** the same growth, plating or sickness written in the same words on unrelated animals of one region.
- **A sentient creature gets a mind and a culture:** a look ("wary, intelligent, a faint frown", "a sly grin, head tilted"), something worn, something carried.
- **A person-shaped design stands in a neutral pose:** upright, facing the camera, arms at the sides, with one expression word.
- **A face-only version** for a speaking humanoid: front-on, centred, filling the frame from crown to chin, on a 100 mm macro lens, with macro detail of pores, veins and hairs.
- **The wrong thing can be a condition, not a body part:** an ordinary animal coated in, wearing or carrying something absurd.
- **A hero set piece gets one wide image of the creature in its place,** as well as its studio design.
- **Texture by reference:** separate close references for hair, skin, cloth and backdrop, each named in the prompt for the one thing taken from it. Attach the images in the order the prompt names them, and set skin tone against the character image: paler than, warmer than or the same as.

## One image, or several views

- **Seen once:** one full-body image. No sheet.
- **Recurring, or a detail that must match shot to shot:** more views. The source makes one multi-panel sheet (full body front, three-quarter, profile, back; one large face close-up; detail inserts; face framed like 85 mm, bodies like 50 mm; identical face, costume and proportions in every panel). The standing ruling here: each view is its own image, and a multi-panel generation is cut into singles before sending.
- **A speaking character gets an expression bank:** the same figure amused, angry, mid-speech, mouth open, from a low and a high angle. Attach the one the shot needs.

## Locking

- **Not the default face.** Describe a specific face (the source blends several reference photos it has the rights to into a new one) and never prompt a generic "handsome man".
- **Generate wide, select narrow.** Many variations, the director picks, the picks are locked.
- **At most one or two chained edits.** Every edit of an edit softens and smudges the image, and that carries into the video. For a costume change, regenerate the same pose and mask the change in. A soft or blotchy asset goes back to the earliest clean generation.
- **The face close-up is the anchor.** Get it once; the wider views can take revisions.
- **Light every reference evenly.** The drama comes from the lighting plates (`pipelines/film/references/craft/look-plates.md`).
- **Motion test before the lock.** One or two short video generations per asset. The source found about half of the designs that looked fine as stills fell apart in motion (proportions, muddy texture). A new kind of action is a new risk: flag it. Each paid test needs the director's go; whether a free local H3 test predicts a Seedance failure is untested here.
- **Locked means locked.** Only the locked version is used from then on, and it is reused across scenes and productions, never regenerated.

## Handing the design to the video model

- One scoped line per reference: what to take and what to leave (`pipelines/film/references/craft/reference-scoping.md`).
- State sizes in words as well: "the hound's shoulder is level with a man's chest; the lantern is small beside it".

## When the director says

| The note | Change |
|---|---|
| It looks like any generic monster | The base got lost. Put its name and real anatomy back at the front |
| It looks like a toy or a render | Open with the photograph line and add wear |
| Too many parts fighting | Cut back to one wrong thing |
| The wrong thing is a blur | Say what it is made of and what it ends in |
| No sense of size | Add the scale object |
| The video copied the design's pose | Add "appearance only, never its pose or framing" to its reference line |
| Soft, smudged or blotchy | Too many chained edits; return to the earliest clean generation |

## Output

One block per prompt, titled with the subject and the version number. After the first six, ask which parts to merge before writing anything else.
