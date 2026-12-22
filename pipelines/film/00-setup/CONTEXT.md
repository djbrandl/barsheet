# Film step 0: setup (once per project)

| Load | For |
|---|---|
| `pipelines/film/00-setup/stage.md` | inputs, work, the method proof, audit |
| `pipelines/film/references/folder-layout.md` | where each artefact lives |
| `pipelines/film/references/ledger-commands.md` | `fp init`, `bible`, `cast`, `location`, `scene` |

- **In:** the idea, the deliverable (length, aspect, fps), the song or audio plan, the canon, the cast, the locations, the route (one video model per video).
- **Out:** `production.json`, the bible, `cast.json`, the scene list with one purpose line per scene.
- **Done when:** the scene list is in the ledger and I have seen it. The method proof is recorded with `fp gate`; `fp verify <project>` passes.
- **Do NOT load:** any later step's folder.
