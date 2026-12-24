# One wanted picture's Krea 2 prompt, in nine fields

Asks first: what the picture must show that is not written yet (recommend what its description, its cast and its places already say).

Writes the prompt of one wanted picture on the Krea 2 route as the nine fields the desk shows, so that it passes the check against the Krea guide.

## Inputs

- **Working:** the entry (`fp ref <p> list`; its id is in the request); the entries of the cast and places it names; `fp lock <p> list`; `fp background <p> [--film F]`.
- **Reference:** `_shared/models/krea/prompting.md` under `comfy_home`, the one guide of the form. Read it, change nothing there. For somebody designed here `pipelines/film/references/craft/design-method.md` says what makes them more than the model's average.

## Do NOT load

- Other recipes or prompts as models for the wording; any video model's folder.

## Process

1. Take what the entry, its cast, its places and their light locks say. A detail nobody wrote is marked `[added]` in the report, never in the prompt.
2. Write the nine fields, one or two sentences each: `camera` (angle, framing, who as "34yo", what they do), `head` (head, gaze, expression), `hair`, `skin` (skin and what is on it, then body build), `clothing`, `arms` (each arm and hand, then the legs), `background` (named objects with their side), `light` (its direction and the shadows), `capture` (a closing sentence on the medium). Leave `head`, `hair`, `skin`, `clothing` and `arms` empty when nobody is in the picture.
3. Leave out praise words, weights, tags and the look's trigger words: the desk puts those first by itself.
4. `fp ref <p> set <rNNN> --fields '{"camera": "...", "light": "..."}'`. It prints the check: rewrite a field that `fails`, by name, and set it again; stop after three rounds and report what still fails.

## Outputs

The nine fields on the entry, sent as one prompt. Report what was added, and any line that says `look at`.

## Check

- `fp ref <p> check <rNNN>` says the prompt passes. No picture is made: that is the director's press.
