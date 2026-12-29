# Assets: location sheets locked

One plate per shot camera, empty of people and creatures, painted from the blockout. Where a plate and the set disagree, the set is conformed and the blockout rendered as its next version.

| Load | For |
|---|---|
| `pipelines/film/05-location-sheets/stage.md` | inputs, work, outputs |
| `pipelines/film/05-location-sheets/plate-workflow.md` | the plate workflow, its inputs, the loop, what was ruled out |
| `pipelines/film/references/location-phase.md` | golden image, set, plates; conform geometry |

- **Tool:** a depth-guided picture model of your own in ComfyUI; barsheet has no workflow for it. A render needs my go, and the plate comes in as a file.
- **Out:** `refs/<sid>/vNNN/plate_<shot>.png`; a conform makes the next blockout version.
- **Check:** the void check shows no blue; the edge overlay matches; every image at output size; at most 30 images per take.
- **Done when:** the refs folder (the cast sheets' figures and these plates together) is registered and I have seen it.
- **Craft:** `pipelines/film/references/craft/CONTEXT.md`, this step's rows.
- **Do NOT load:** Seedance prompt files.
