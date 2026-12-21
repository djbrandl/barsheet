# Assets: location sheets locked

One plate per shot camera, empty of people and creatures, painted from the approved blockout. Where a plate and the set disagree, the set is conformed and the blockout re-approved.

| Load | For |
|---|---|
| `pipelines/film/05-location-sheets/stage.md` | inputs, work, outputs, gate |
| `pipelines/film/05-location-sheets/plate-workflow.md` | the plate workflow, its inputs, the loop, what was ruled out |
| `pipelines/film/references/location-phase.md` | golden image, set, plates; conform geometry |
| `_shared/models/krea/depth-plates.md` | depth-control settings |

- **Workflow:** `user/default/workflows/krea/krea2_blockout_plate.json` (card `map/krea/krea2_blockout_plate.md`; read it before changing the file). A render needs my go.
- **Out:** `refs/<sid>/vNNN/plate_<shot>.png`; a conform makes the next blockout version.
- **Check:** the void check shows no blue; the edge overlay matches; every image at output size; at most 30 images per job.
- **Gate:** I approve the refs folder (Assets: the cast sheets' figures and these plates together).
- **Craft:** `pipelines/film/references/craft/CONTEXT.md`, this step's rows.
- **Do NOT load:** Seedance prompt files; `user/default/workflows/krea/krea2_previs_paint.json` (ruled out for plates).
