# Film pipeline

An AI film or music video around one ledger (`projects/<name>/production.json`). I fill the ledger's fields; the platform compiles a take into a package and runs it on the director's go. The steps are the recommended path; work may run ahead.

**Start:** `python scripts/film_production/fp.py status <project>`, then `next <project>`. Load `overview.md` and `rules.md` here, then only the step's folder.

| Step | Contract |
|---|---|
| Setup | `pipelines/film/00-setup/CONTEXT.md` |
| 1 Premise: story, script, beats, plan | `pipelines/film/01-premise/CONTEXT.md` |
| 2 Inspiration images | `pipelines/film/02-inspiration-images/CONTEXT.md` |
| 3 Pre-vis, blockout, live stage | `pipelines/film/03-previs/CONTEXT.md` |
| 4 Character sheets | `pipelines/film/04-character-sheets/CONTEXT.md` |
| 5 Location sheets | `pipelines/film/05-location-sheets/CONTEXT.md` |
| 6 Seedance prompt, take, finish | `pipelines/film/06-seedance/CONTEXT.md` |
| 6 on local H3 | `pipelines/film/07-h3-local/CONTEXT.md` |
| 6 on HappyWan | `pipelines/film/08-happywan/CONTEXT.md` |
| 6 on MAGI-2 | `pipelines/film/09-magi/CONTEXT.md` |

**Before writing or judging words, read their guide:** "Words and their guide" in `pipelines/film/references/craft/CONTEXT.md` names it.

When the step needs it, in `pipelines/film/references/`: `ledger.md`, `ledger-commands.md`, `ledger-sound.md`, `ledger-schema.md` (errors), `folder-layout.md`, `location-phase.md`, `lessons.md`, `desk.md`.

- **Routines** by name: `pipelines/film/routines/CONTEXT.md`.
- **Tools:** `scripts/film_production/`, `scripts/blender/`; paid runners: `pipelines/film/tools/`.
- **A learning:** `fp learn <project> add --text "..."`; one that holds for every film adds `--platform`.
- **Done when:** the version is registered, and what I said of it is a note in my words (`fp note`); a session ends with `fp board` and `fp handoff`.
- **Do NOT load:** another step's folder; `production.json`; older `HANDOFF_*.md`; anything about body motion.
