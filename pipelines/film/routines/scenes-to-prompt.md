# Scenes to one prompt

Asks first: which model runs it (recommend local H3 for a draft: no spend; Seedance needs a guide clip and a paid go).

Turns one scene's plan and the cast's descriptions into one multi-shot prompt and a draft job that is ready to check.

## Inputs

- **Working:** `projects/<p>/jobs/<jid>/` (the prompt version, the package).
- **Reference:** the scene's current plan; the cast and location entries (`about`); the library; `pipelines/film/references/craft/performance-direction.md`. For H3: `pipelines/film/07-h3-local/CONTEXT.md`. For Seedance: `pipelines/film/06-seedance/CONTEXT.md`.

## Do NOT load

- The other model's folder; pre-vis and blockout files (a direct job has no guide).

## Process

1. `fp status <p>`. A cast member in the scene with no `about`: write it first (`fp cast <p> set <Name> --about "..."`), or ask if it cannot be read from the story.
2. Ask the one question.
3. `fp job <p> <sid> add <jid> --duration <the plan's runtime> --shots <ids> --target <t>` (a draft).
4. Attach references with their roles: `fp job <p> <sid> ref <jid> add <rNNN> --role character|location|look`. Of a cast member's set: the face, the sheet, and only the sides, expressions and details these shots show.
5. Write the prompt by that model's contract: every shot of the plan in order with its range, each character described as the cast entry has it, with the scene's own time of day, wardrobe, props and injuries (`fp continuity <p> list`). What a performer does is written as `performance-direction.md` gives it: brow, eyes, mouth and hands with their time, never the name of a feeling alone; something for the listener to do; no tic twice. An art style in use (`fp style <p> list --film F`) goes in whole, word for word, where that model's contract puts the look, and then nothing in the prompt asks for a photograph, film stock or real skin. Register: `fp art <p> <jid> prompt add -`, with the whole text as the call's `text` (fp names and writes the file).
6. `fp package <p> <jid>`: each prompt law the prompt breaks is a notice with its line; fix those lines in a new version. Then `fp package <p> <jid> --write`. Fix every problem it lists that is a field; report the rest.
7. Report: length, shot count, anything added to the plan and why, what it does not hold (speech, sound), the package's problems. Name the button; start nothing.

## Outputs

- A draft job with shots, references, a registered prompt and `package.json`.

## Check

`fp package <p> <jid>` lists no problem that a field could fix, and no run was started.
