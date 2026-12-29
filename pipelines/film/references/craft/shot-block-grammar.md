# Craft: the shot-block prompt (a take with no guide video)

The source's grammar for a generation directed entirely in text, from one start frame or from reference images alone. The five-section grammar in `pipelines/film/06-seedance/prompt.md` stays the grammar here. The council's verdict: do not swap; add the locks and per-shot optics to the five sections; this guide-free grammar waits until a static dialogue shot needs it, because a take with no guide hands camera and position back to text, the weakest owner (`pipelines/film/references/craft/ownership.md`).

Not run here. Three things in it depart from standing rules, so its first use needs the director's ruling: it opens with a scene context (the standing rule is describe, never narrate, no premise); the camera is written in words; and time is written as ranges inside each shot, because there is no guide clip to take timestamps from. `scripts/film_production/prompt_lint.py` checks the five-section grammar only.

## The blocks, in order

1. **SCENE CONTEXT.** The register in one phrase, then what happens, in order, as a few plain sentences of visible action. It may end on two or three register words. No backstory.
2. **OUTPUT.** Duration, fps, the number of shots and each one's length, the times of the hard cuts, real-time speed, native sound only, no music, no subtitles.
3. **ACTIVE REFERENCES.** One scoped line per reference (`pipelines/film/references/craft/reference-scoping.md`). A start frame is named "the exact first frame" and then described in full: the subject, the framing, every detail with its count and side, what sits where in the frame, the background. Then a SIZES line. Then anything about this scene that differs from a reference (how many of each design appear in each location, and each one's state there).
4. **SHOT n (start to end),** one block per shot:
   - **FIRST FRAME:** what is in frame at the shot's first frame, foreground to background.
   - **OPTICS:** a "lens lock" (focal length or field of view); depth of field; the distance of each layer from the lens ("the foreground head about 0.5 m from the lens and soft; focus fixed on her about 2.5 m away; everything behind her soft"); where focus stays for the whole shot.
   - **CAMERA:** height, angle to the subject, the mount (locked off, or handheld with a natural sway steady enough to hold focus), and one move with its distance over the shot ("a slow push in of about 1.5 m"; "booms straight down from about 3 m to about 0.5 m"), or "completely static, no movement of any kind".
   - **ACTION:** time ranges inside the shot, sub-second where a beat is fast. Each range says who, where in frame, the screen direction, what the body does, where the eyes are, and tags the reference at every appearance. It says what stays hidden and how the audience reads it ("the wound stays hidden; we read it from the motion: his hand never leaves his side"). The last range runs "until the cut".
   - **EXPRESSION** (a single-shot performance take): the reaction restated as its own block: realism first, the one switch, restraint (`pipelines/film/references/craft/performance-direction.md`).
   - **AUDIO:** the sounds in order, each with its source and its distance ("close to the lens"); "raw on-set location sound"; no music.
   - **HARD CUT.** between shots.
5. **GLOBAL LOCK.** Every invariant restated: which reference supplies what (and that camera positions are original where a reference is look-only); each shot's camera in one clause; wardrobe and props in every shot; each figure's gaze in each shot; the rules of this world (what touches what, what never happens, which state a creature is in at which location); no music anywhere.
6. **LIGHTING.** Per shot, tied to its look reference: time of day, quality, colour, sources, wet highlights, shadow depth, practicals; how small light sources behave ("each a soft diffused glow"; a glow "whose source is always outside the frame"). It closes on a grain line that describes the film look without a brand name (`pipelines/film/references/craft/look-plates.md`).

## Proportions seen in the source

- One 16 s output held 4 shots (3, 7, 3 and 3 s) and 8 references, joined by hard cuts.
- One 5 s single shot from a start frame, static camera, one reaction, took 78 runs across 15 versions of the prompt. A single performance beat can be the most expensive thing in a piece: price it before starting.
- Capitals mark the few things that must hold ("LOCKED ON ONE SPOT", "ONE SINGLE SWITCH"). Used sparingly.
- The repetition is deliberate: an invariant is stated in the shot, again in the expression block and again in the global lock.

## Devices in the worked prompts

- **Foreground pass-by:** a soft, close object or figure crosses the lens at the start of a shot and clears the frame to reveal the subject in focus beyond it.
- **Reveal by the move:** the camera travels along a surface and the subject opens up at the end of the move.
- **Keep it off screen and read it from motion,** for anything better implied than shown.
- **Light from off camera:** a glow drifts across a face while its source never enters the frame.
- **Camera moves sized in metres and centimetres,** never "slowly pushes in" alone.
- **Screen direction stated** for every crossing ("left to right").
- **One three-quarter rule:** shots sit at a slight three-quarter angle to their subject unless the shot is the one exception, and the global lock names the exception.

## Which grammar for which take

| The take | Grammar | fal endpoint |
|---|---|---|
| A guide video is attached | five sections (`pipelines/film/06-seedance/prompt.md`) | reference-to-video |
| No guide; one start frame; one performance beat | shot-block, a single shot | image-to-video (takes a first frame; no reference images or audio) |
| No guide; several shots from reference images | shot-block, several shots | reference-to-video with no video attached |

Endpoint facts: `pipelines/film/references/research/2026-10-31-fal-seedance25-api.md` (a dated record).
