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

Seven steps per film: idea, script, storyboard, assets, runs, pick, cut (`pipelines/film/overview.md`). The order is the recommended path, never a wall. The newest version of each text and picture is the one in use, and nothing waits for an approval: draft and final only say what a take is meant for, and what is missing or changed is listed beside the button that starts it. Cost against caps, what went out of date, and learnings run across every step.

## Who owns what

One owner per layer. Where two overlap, the owner decides; never average two rules.

| Layer | Owner | Needs | Produces |
|---|---|---|---|
| State, order, cost | skill **film-production** (the ledger) | a project | status, the next step, registered versions |
| Story, beats, shot plan | skill **cinematic-director** | an idea or script | beats list, Director's Plan |
| Cast, creatures, props, look plates, voice lock | skill **cast-design**; `pipelines/film/references/craft/CONTEXT.md` | a brief, a base | reference images, sheets, locks |
| Camera, blocking, timing | skills **blender-previs**, **director-stage**, **blender-blockout** | the plan in use | pre-vis, guide clip, hand-off sheet |
| Prompt for a paid Seedance take | skill **seedance-prompt-writing** | hand-off sheet, references | prompt, job inputs, price |
| Prompt for a paid HappyWan take | skill **happywan-prompt-writing**; `pipelines/film/08-happywan/CONTEXT.md` | the job's brief | prompt |
| Prompt for a paid MAGI-2 take | skill **magi-prompt-writing**; `pipelines/film/09-magi/CONTEXT.md` | the job's brief | prompt |
| Prompt and package for a local take | `pipelines/film/07-h3-local/CONTEXT.md` | the same | an H3 package |
| Takes: plan, price, log, review | skill **take-review** | a job, a cap | a logged take, facts for the director |

Precedence when rules conflict: budget and rights, then locked assets and verbatim locks, then performance clarity, then look consistency, then novelty.

## The ComfyUI workspace is an outside tool

Local rendering (Krea stills, H3 video), the H3 and Krea model notes and the H3 prompt and long-take skills live in the ComfyUI workspace, named by `comfy_home` in `barsheet.local.json` (example: `barsheet.example.json`). A path that starts `_shared/models/`, `_shared/environment/`, `map/`, `user/default/`, `scripts/h3_studio.py`, `scripts/workflows/` or `scripts/digital_double/` is under that folder, not this one. Read there; change nothing there from a barsheet task.

| Ask | Read, under `comfy_home` |
|---|---|
| An H3 prompt | `.claude/skills/h3-prompt-writing/SKILL.md`, `_shared/models/h3/CONTEXT.md` |
| A continuous H3 take longer than one job | `.claude/skills/h3-long-take/SKILL.md` |
| A Krea still | `_shared/models/krea/CONTEXT.md` |

## Never in the repository

Project folders (`projects/*/`), key files (`pipelines/film/tools/*.txt`), `barsheet.local.json`. Never open a key file; check only that it exists.
