# Craft: scoping references and reusing locks

Used when a Shots prompt is written, and when Assets (the cast sheets and the plates) decide which images to make. Label syntax and the definitions block are in `pipelines/film/06-seedance/references/framework.md`; this file says what goes in them.

## One owner per variable

The video model copies what it sees, so every input leaks everything it shows. Each variable has one owner, and everything else that input shows is fenced. The table of owners, and the two open trials, are in `pipelines/film/references/craft/ownership.md`.

## The scoped line

Every reference gets exactly one line: what to take from it and what to leave. A reference with no line is not attached.

| Reference | Take | Leave |
|---|---|---|
| Character or creature design | appearance | its pose, expression and framing |
| Group design | the designs | poses and framing. Then say how many of each appear in this shot, and each one's state in this scene |
| Close-up of one part or prop | that design ("every one has two such ...") | its pose and framing |
| Location look reference (source) | materials, plants, rock, water, mist, colours, light, lens character | its framing: "no shot is framed like it" |
| Per-shot plate (standing ruling) | the framing of its one shot, and the look | where anyone stands; it holds no people |
| Lighting plate | light direction, colour, contrast | its composition, framing and set |
| Voice clip | timbre, pitch, accent | its picture, framing, wardrobe, performance, words; "never a shot" |
| Start frame | "the exact first frame", then described in full in words | nothing |
| Guide video | camera position, camera movement, timing, geography | its look |

- **Take a slice.** A whole frame is not needed: just the blocking, just the light, just the lens.
- **State the scene's difference from the reference.** A design shows one state. If this scene differs (mouths closed, a weapon sheathed, covered in mud), say so in that reference's line and again in the shot.
- **Sizes in words.** "The hound's shoulder is level with a man's chest; the lantern is small beside it."
- **Restate at the end.** One closing block says which reference supplies what (the Constraints "Reference fidelity" group here; the source calls it the global lock).

## References leak

- Whatever is in a reference turns up in every version. An empty plate on a table gives empty plates in every version; a stray object on a wall can change the whole generation. Clean a reference before it is used.
- A reference shows up as a shot: add "never a shot" to its line.
- The video copies a design's pose: add "appearance only, never its pose or framing".
- A room's layout keeps breaking: make a second angle of the room and attach that, instead of fighting it in the prompt.
- A character sheet that is darker or meaner-looking can change the voice the model picks (`pipelines/film/references/craft/voice-lock.md`).

## Start frames, end frames, gaps

- **A frame grab joins a cut.** End one generation on a frame and start the next on that same frame. On fal a first or last frame exists only on the image-to-video endpoint and cannot be combined with reference audio (`pipelines/film/06-seedance/references/audio-voice.md`).
- **Fill one gap, never regenerate a scene.** Assemble the edit with a blank where the missing shot goes, attach it, and ask for only that shot. Not tried here.

## Locks

A lock is a short block of prompt text that has been shown to hold, stored once and pasted word for word.

| Lock | Holds | Made in |
|---|---|---|
| Lens lock | the lens character | `pipelines/film/references/craft/look-plates.md` |
| Lighting lock, one per location | the light, with its NEVER line | the same file |
| Voice lock, one per character | the voice, with the accent to avoid | `pipelines/film/references/craft/voice-lock.md` |
| Behaviour lock, one per creature or character | how it moves and acts every time it appears (the source pre-wrote a personality for each head of a many-headed creature, and every animator pasted that same text) | `pipelines/film/references/craft/performance-direction.md` |
| Global lock | every invariant of one clip, restated last: which reference supplies what, the one camera rule per shot, each gaze target, what never happens, no music | `pipelines/film/references/craft/shot-block-grammar.md` |

- A lock is tested before it is reused (a lighting lock across 5 to 10 generations; a voice across 2 to 3).
- It is pasted verbatim. A changed word makes a new version, tested again.
- A lock belongs to its character, creature or location, not to one film: a recurring party's locks are reused in every production.
- When a prompt that worked stops working, compare it with the stored locks and the logged wins to find the word that changed (`pipelines/film/references/craft/generation-method.md`).

## Words per shot

Fewer on busy scenes: a lot of movement and coverage means fewer words per shot. Two people on one master frame can carry more detail.
