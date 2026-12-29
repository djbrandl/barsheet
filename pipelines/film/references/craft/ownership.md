# Craft: one owner per variable

The page the council asked for first (2026-12-20). The video model copies what it sees over what it reads, so every input leaks everything it shows. Each variable gets ONE owner; everything else that input shows is fenced by its scoped line (`pipelines/film/references/craft/reference-scoping.md`).

| Variable | Owner in force | What that input also shows | The source's owner | Standing |
|---|---|---|---|---|
| Camera path, timing, cuts | the guide video | the stand-ins' shapes; the set's flat look | the guide video; text where there is none | in force |
| Where each figure stands and goes | the guide video, as moving blocks | the block's shape (an early version copied box limbs); a parked block locks its figure | the prompt, by measurable position, over a castless guide | trial (a) |
| A shot's framing | that shot's plate | its light and dressing | the prompt; location images are look-only | in force: here a plate's framing beat the guide's |
| Identity, wardrobe, proportions | the character figure, one per image | pose, expression, backdrop | a design image or a multi-panel sheet | in force; the council keeps it |
| Place: materials, palette, dressing | the plate | its framing (owned, above) | a look reference | in force |
| Lens character | nobody | | the location image plus a lens lock | a gap to fill (`pipelines/film/references/craft/look-plates.md`) |
| Light | nobody; the plate carries it by accident | | a lighting plate plus a lighting lock | trial (d) |
| Performance, sound, size relations | the prompt | | the prompt | in force |
| Voice | the audio clip plus the identity card | the face also pulls the voice | the audio clip, the brief and a lock block | in force; the ladder is added (`pipelines/film/references/craft/voice-lock.md`) |

## What the council decided without a trial

These are recommendations; a change to a standing rule takes the director's ruling.

- **(b) The prompt grammar stays five sections** with "describe, never narrate". The lens lock, the lighting lock and per-shot optics are added to it. The source's guide-free grammar (`pipelines/film/references/craft/shot-block-grammar.md`) waits until a static dialogue shot needs it.
- **(c) One image, one purpose stays.** It is the stricter use of the source's own claim: a scoped text line is the weaker fix for a visual leak. Reopen only when a scene runs out of reference slots.
- **(e) White stays.** Any constant neutral backdrop serves.

## Trial (a): a castless guide against moving blocks

A paid test. It runs only on the director's go. Not run.

- **The shot:** one 5 s beat in which a figure travels to a keyed position under a camera move. A static dialogue shot cannot show the difference.
- **The arms:** the same references and performance text; one guide with moving blocks, one castless render of the same guide with positions written in words (`pipelines/film/references/craft/castless-guide.md`). 480p, three runs per arm, $1.32 a run: $7.94.
- **Shown unlabelled.** The director marks each clip yes or no on three things: it reached the keyed position on time; the camera matched the guide; no trace of the stand-in.
- **The rule, fixed before spending:** castless replaces blocks only at 3 of 3 on the first two marks. A miss, or a tie on every mark, keeps moving blocks.

## Trial (d): a lighting plate added to the framing plate

A paid test. It runs only on the director's go. Not run.

- The per-shot framing plate stays. One lighting plate is added, scoped "light direction, colour and contrast only; not its composition, framing or set".
- Three runs against trial (a)'s moving-blocks arm as the control: $3.97. If it passes, one confirming run at 720p, $2.84, because look shifts with resolution.
- **The rule, fixed before spending:** adopt if the framing holds in all three and the light matches the plate in at least two, more often than the control does. Any framing leak sends light to a text lock alone.

Both trials together: about $14.75 (`python scripts/film_production/takes.py plan` prices the plan file).

## Waiting on the director

Nothing below is in force. Each is a place where the method needs a ruling before it changes how a step runs.

1. A lighting plate as a kind of image sent to a video model (`pipelines/film/rules.md`, rule 5), after trial (d).
2. The lens lock, the lighting lock and per-shot optics added to the five-section grammar, and to its lint.
3. The cast sheets' draft contract: `pipelines/film/references/craft/design-method.md` proposes answers to its three open points (how many views, what locked allows, the motion test before the lock).
4. Generation labels in the plan's shot table; a rough-cut rung after the versions; draft resolution as the runner's default; the cap check inside the runners' `--go`.
5. First use of the guide-free grammar, the group image, the multi-panel sheet and the video character sheet. The council's advice on the last three is to leave them out.

## Evidence expires

A ruling, a lock and a logged win each hold for the model version, the provider and the resolution they were seen on. Each carries that stamp, and each is retested when one of the three changes (`pipelines/film/references/craft/generation-method.md`, The take log).
