# Film craft

A practitioner's method, made generic: how to design, light, direct, voice and budget what the seven steps make. It is method, not rulings: `pipelines/film/rules.md` wins wherever a file here departs from it, and each file names its departures. Load the row for the step in hand.

All files are in `pipelines/film/references/craft/`.

| Step | Doing | File |
|---|---|---|
| any | Which input owns what; open trials; what waits on me | `ownership.md` |
| Idea, Script | The hook; shots written before generating | `story-hook.md` |
| Storyboard, Assets | Design a character, creature or prop; lock it | `design-method.md` |
| Assets | Which pictures a cast member or place needs, and their prompts | `reference-set.md` |
| Assets | An art style in words, for every picture and the video prompts | `style-words.md` |
| Assets | Stills made by hand with Nano Banana 3 | `stills-nano-banana.md` |
| Assets | Stills sent to Seedream 5.5 (paid) | `stills-seedream.md` |
| Storyboard, Assets | Lens and lighting plates, their text locks | `look-plates.md` |
| Shots, Pick | Performance lines; notes after a take | `performance-direction.md` |
| Assets, Shots | A voice that holds | `voice-lock.md` |
| Shots | Scoped reference lines, leaks, locks | `reference-scoping.md` |
| Shots, Pick | Plan, price, review and log generations | `generation-method.md`, `takes-tool.md` |
| Pick | Where a rejected take goes back to | `take-symptoms.md` |
| Assets | Castless guide, added shots (not in use) | `castless-guide.md` |
| Shots | Guide-free prompt grammar (waits; a Seedance job with no guide clip follows the last section of `pipelines/film/06-seedance/prompt.md`) | `shot-block-grammar.md` |

## Words and their guide

Read before writing, changing or judging them (`scripts/film_production/core/guides.py` is the same list; C = `pipelines/film/references/craft`):

| Words | Guide |
|---|---|
| A Seedance prompt | `pipelines/film/06-seedance/prompt.md`, `C/reference-scoping.md` |
| A HappyWan prompt | `pipelines/film/08-happywan/prompt.md` |
| A MAGI-2 prompt | `pipelines/film/09-magi/prompt.md` |
| An H3 prompt | `.claude/skills/h3-prompt-writing/SKILL.md`, `_shared/models/h3/prompting.md` (ComfyUI workspace) |
| What somebody does, feels or how they say a line, in a plan or any video prompt | `C/performance-direction.md` |
| A character, creature or prop that is designed here | `C/design-method.md` |
| A reference picture's prompt | `C/reference-set.md`, with `C/stills-nano-banana.md`, `C/stills-seedream.md` or `_shared/models/krea/prompting.md` by its route |
| A place's picture, its light | `C/look-plates.md` |
| A voice | `C/voice-lock.md` |
| The opening of a film | `C/story-hook.md` |
| Why a take failed | `C/take-symptoms.md` |

- **Tool:** `scripts/film_production/takes.py` (no network, no money).
- **Skills:** **cast-design**, **take-review**.
- **Do NOT load:** the castless guide and the guide-free grammar unless I ask; `pipelines/film/references/research/2026-12-20-practitioner-method-council.md` (the council record; only to reopen a decision).
