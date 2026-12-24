# Craft: stills with Seedream 5.5, sent to fal

A paid picture model (ByteDance, over fal). It takes reference pictures along, so it can hold a cast member or a real design, and nobody has to carry files to another app. The route is `seedream-5.5`, for a world (`route.stills`) or for one picture (its `route`).

No prompt guide of its maker was found (searched 2026-12-24). What stands here comes from the examples on fal's own pages and from the house guides, and no picture has been made with it from barsheet yet. Treat each line as a start, not as a finding.

## How the route runs

1. Claude writes the prompt on a wanted picture: `fp ref <p> want --kind image --route seedream-5.5 --about "..." --prompt-file F`, with each cast member and place it shows (`--cast`, `--location`): their faces, sheets and plates are what goes along.
2. The director presses "Make it". The desk shows the prompt as sent, every picture that goes along, the size and the price. The press that names the price sends it.
3. The picture comes back onto the entry by itself, as a draft. Its cost stands with the world's other costs.

## Writing for it

- **One descriptive paragraph,** in whole sentences: who or what, where, how the camera sees it, the light, the surfaces. No tags, no weights, no praise words.
- **Size and shape are settings,** not words: they are chosen on the picture's card.
- **The pictures that go along are named by the desk.** It adds a last line, "Image 1 is Ada's face; Image 2 is Ada, the whole figure", in the order they are sent. Do not number them yourself unless one needs a job of its own: when the prompt says "Image 1" already, the desk adds nothing, and the prompt then has to name them all.
- **Say what each picture is for and what to leave** when it could be read two ways: the take and leave of `pipelines/film/references/craft/reference-scoping.md`.
- **Lettering** that must be readable goes in quotation marks, word for word.
- Everything in `reference-set.md`, `design-method.md` and `look-plates.md` holds. An art style in use (`style-words.md`) is added by the desk, with its example pictures last.

## Changing a picture

A new version sends the picture it changes first. Name the one thing that changes, then say what stays as it is: the face, the pose, the light, the framing. One change for each version.

## Not known

- How well a face holds over several pictures, and from which size.
- Whether it keeps to a take-and-leave line.
- The longest prompt: fal states none.
- A picture cannot be made again: this version gives no seed.

## Dated facts

Read on fal's own pages of `bytedance/seedream/v5.5`, 2026-12-24. The numbers the desk uses are in `scripts/film_production/core/seedream.py`.

| Fact | Value |
|---|---|
| Price of a picture | $0.03 at 1K, $0.0525 at 2K, $0.1185 at 4K |
| Each picture that goes along | $0.012 more |
| Pictures that go along | up to 10 |
| Size | 921,600 to 8,294,400 pixels in all |
