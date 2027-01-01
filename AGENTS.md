# barsheet

An AI video production platform for one director. An agent fills in a world's data model in conversation; the director can change every field by hand; the platform runs the model against the tools only on the director's press. This file routes. The house rules load with it:

@_shared/house-rules/process.md
@_shared/house-rules/creative-limits.md

## Start here

- A world (one project folder, one ledger) holds films; a film is one script. `python scripts/film_production/fp.py status <project>`, then `next <project>`; `--film <id>` for one film; `ready <project>` for what each shot still needs. The ledger (`projects/<name>/production.json`) is the state; never load it whole.
- Backstory and context the director wrote for the world or a film: `fp background <p> [--film F]`. Read it before drafting.
- The pipeline's entry page and its steps: `pipelines/film/CONTEXT.md`.
- The director's app (the desk): `pipelines/film/references/desk.md`. Start it with `start.bat` in this folder.
- What the platform can and cannot do today, and the learnings inbox: `pipelines/film-platform/CONTEXT.md`.

## The flow

Six steps per film: idea, script, storyboard, assets, shoot, cut (`pipelines/film/overview.md`). The order is the recommended path, never a wall. The newest version of each text and picture is the one in use, and nothing waits for an approval: a take's `grade`, draft or final, only says what its videos are meant for, and what is missing or changed is listed beside the press that generates one. Cost against caps, what went out of date, and learnings run across every step.

A change I ask for in a film that has prompts goes by the routine `pipelines/film/routines/change-through-the-film.md`, named or not: saved on its thing, carried to every scene and prompt it touches, then the film read as a whole by one who wrote none of it.

## Who owns what

One owner per layer. Where two overlap, the owner decides; never average two rules.

| Layer | Owner | Needs | Produces |
|---|---|---|---|
| State, order, cost | skill **film-production** (the ledger) | a project | status, the next step, registered versions |
| Story, beats, shot plan | skill **cinematic-director** | an idea or script | beats list, Director's Plan |
| Cast, creatures, props, look plates, voice lock | skill **cast-design**; `pipelines/film/references/craft/CONTEXT.md` | a brief, a base | reference images, sheets, locks |
| Camera, blocking, timing | skills **blender-previs**, **director-stage**, **blender-blockout** | the plan in use | pre-vis, guide clip, hand-off sheet |
| Prompt for a paid Seedance take | skill **seedance-prompt-writing** | hand-off sheet, references | prompt, inputs, price |
| Prompt for a paid HappyWan take | skill **happywan-prompt-writing**; `pipelines/film/08-happywan/CONTEXT.md` | the take's brief | prompt |
| Prompt for a paid MAGI-2 take | skill **magi-prompt-writing**; `pipelines/film/09-magi/CONTEXT.md` | the take's brief | prompt |
| Prompt and package for a local take | skill **h3-prompt-writing**; `pipelines/film/07-h3-local/CONTEXT.md` | the same | an H3 package |
| Versions: plan, price, log, review | skill **take-review** | a take, a cap | a logged version, facts for the director |

Precedence when rules conflict: budget and rights, then locked assets and verbatim locks, then performance clarity, then look consistency, then novelty.

## ComfyUI is an outside tool

Local rendering runs on any ComfyUI, with its own nodes: H3 video by `scripts/film_production/h3_render.py`, Krea 2 pictures by `render_recipes.py`, both through `local_comfy.py`. Its address and, optionally, its folder are set on the desk under Tools and keys (`barsheet.local.json`; example: `barsheet.example.json`). Change nothing in that folder from a barsheet task.

| Ask | Read |
|---|---|
| An H3 prompt | skill **h3-prompt-writing**, `pipelines/film/07-h3-local/prompt.md` |
| A long H3 take, in parts | `pipelines/film/07-h3-local/long-take.md` |
| A Krea picture | `pipelines/film/references/craft/krea-prompting.md` |

## Never in the repository

Project folders (`projects/*/`), key files (`pipelines/film/tools/*.txt`), `barsheet.local.json`. Never open a key file; check only that it exists.
