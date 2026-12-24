# Film pipeline

An AI film or music video around one ledger (`projects/<name>/production.json`). I fill the ledger's fields; the platform compiles a job into a package and runs it on the director's go. The steps are the recommended path: work may run ahead, the newest version is the one in use, and nothing waits for an approval.

**Start:** `python scripts/film_production/fp.py status <project>`, then `next <project>`. Load `pipelines/film/overview.md` and `pipelines/film/rules.md`, then only the folder of the step in hand.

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

When the step needs it, in `pipelines/film/references/`: `ledger.md`, `ledger-commands.md`, `ledger-sound.md`, `ledger-schema.md` (errors), `folder-layout.md`, `location-phase.md`, `lessons.md`, `desk.md`.

- **Routines** I can be asked to run by name: `pipelines/film/routines/CONTEXT.md`.
- **Tools:** `scripts/film_production/`, `scripts/blender/`, `pipelines/film/tools/` (paid runners).
- **A learning:** `fp learn <project> add --text "..."`; one that holds for every film adds `--platform` (`pipelines/film-platform/CONTEXT.md`).
- **Done when:** the version is registered, and what I said of it is a note in my words (`fp note`); a session ends with `fp board` and `fp handoff`.
- **Do NOT load:** another step's folder; `production.json` itself; older `HANDOFF_*.md` files; anything about body motion (house rules).
