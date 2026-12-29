# Craft: stills with Nano Banana 3, on the Google plan or by hand

Two stills routes beside Krea 2 (the director's rulings, 2026-12-21 and 2026-12-26): `nano-banana-3-plan`, one press on the desk, and `nano-banana-3`, by hand in Google's app. Both are the same model under the same subscription. They replace nothing: video stays on the video model and Krea 2 stays the local route. The route is set for a world (`route.stills`) or for one picture (its `route`).

## How the route runs

| | On the plan | By hand |
|---|---|---|
| Reference pictures | up to 3 | up to 14 |
| Size | about a megapixel, no choice | 1K or 2K |
| Shapes | 1:1, 2:3, 3:2, 3:4, 4:3, 9:16, 16:9 | the app's own list |

On the plan the director presses "Make it": Google's command-line tool (`agy`) makes the picture under their sign-in and the desk brings it in. No key, no charge; it counts against the plan's limits. What is written below for the prompt holds for both. By hand:

1. Claude writes the prompt and the list of references to attach, each with what to take and what to leave, on a wanted picture: `fp ref <p> want --kind image --route nano-banana-3 --about "..." --prompt-file F`. Name each cast member and place it shows (`--cast`, `--location`): their faces, sheets and plates are the references that go along. The whole set for one of them: `reference-set.md`. An art style in use (`style-words.md`) is added by the desk, with its example pictures as the last references. It stands under Wanted on Pictures, in Assets.
2. The director presses "Copy prompt and open references" there: the prompt is on the clipboard and a folder opens with the references, numbered in the order the prompt names them. They run it in Google's own app, under the subscription. The desk sends nothing for these.
3. The director drops the result on the same wanted picture, which keeps the prompt and references as laid out (`fp ref <p> fill <id> <file> --surface "<where it was made>" --uses N`). The surface and the number of generations are recorded: limits differ by surface, and the subscription's quota is finite.
4. The picture starts as `draft`. It is `tested` once a version was made with it; only the director locks it.

The command-line extension with an API key is a different thing: it bills per picture, apart from the subscription. That is a paid service (`_shared/house-rules/process.md`) and needs the director's go for the spend. It is not built.

## Writing for it

- **Settings in plain words inside the prompt.** No flags and no stylisation value. A register is said as light, form and wear ("softer light, rounder forms, gentler wear").
- **Aspect:** the house 16:9 by default. The app offers a short list of aspects (Dated facts), so a wider frame (7:3 for a row of figures, a cinema-wide plate) is asked for in words and checked on the frame that comes back, or made 16:9 and cropped.
- **Size:** variants at 1K, the picks at 2K. Upscale the locked pick; never regenerate it. A picture whose skin and hair must hold is made at 2K.
- **References:** up to 14, attached in the order the prompt names them. Tag each with the one thing it controls (style, anatomy, palette, a texture) and what to ignore: the take and leave of `pipelines/film/references/craft/reference-scoping.md`.
- Everything in `design-method.md` and `look-plates.md` holds: the named base, the wrong things as objects, one backdrop for the project, each view its own image, the lens written as visible evidence.

## Edits

- An edit changes one named part. Every edit is a new version, and the master from before the edit is kept.
- After every edit check the whole subject, not only the changed part: face, hands, texture. Regions nobody touched drift over many turns.
- Never more than two edits in a chain. For a third change, go back to the clean master and regenerate.
- A transparent cut-out is a derivative. The master on the project's backdrop stays the reference of record.

## What is checked on every picture

Facts to report; the director judges the picture.

- The same face, costume and proportions as the master. Consistency is this model's strength; it is not guaranteed.
- No softening or blotching after an edit.
- The frame's real aspect after a crop.

## Not tested here

- Whether chained edits soften the picture as they did on the source's models.
- How literally it follows a take-and-leave tag.
- How a picture made here behaves in a paid video take. The motion test before a lock still applies, and each paid test is the director's go.

## Dated facts

Checked on the web 2026-12-21. Google's own pages gave the sizes; the rest is from secondary reports or from the model before this one, as marked. Recheck before relying on one.

| Fact | Value | From |
|---|---|---|
| Sizes | 1K and 2K native; upscale to 2K, 4K or 8K | Google's developer guide |
| Aspects in the Gemini app | 16:9, 4:3, 1:1, 3:4, 9:16 | one press report |
| Aspects through the API | includes 21:9 | the model before it (Nano Banana Pro); not found for 3 |
| Google's command-line tool (`agy` 1.6.4) | Nano Banana 3; up to 3 reference pictures; seven shapes; 1344 x 756 and 864 x 1152 came back; about 17 s each | two trials with made-up pictures, 2026-12-26 |
| Reference pictures per generation, by hand | up to 14 | Nano Banana Pro; no figure found for 3 |
| Marks on every output | a hidden watermark and content credentials; say so when a platform or a client cares | the adapted notes |
| Covered by the subscription | the Gemini app and AI Studio | the adapted notes |
| API price per picture | about $0.034 at 1K, $0.050 at 2K, $0.113 at 4K, $0.34 at 8K; paid tier only | secondary reports citing Google's price page |
| Command-line extension | signs in with an API key; lists Nano Banana 2, Pro and v1, not 3 | the adapted notes |
