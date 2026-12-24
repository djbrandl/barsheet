# Assets: character sheets locked

**DRAFT (ruling R10): written from the two rules that mention this step. Correct it.**

Every cast member in the scene gets reference images the video model can hold on to across every job.

- **In:** the bible's cast entries (sheet, height in words, identity colour, voice clip), the stills from the storyboard step for the look, the plan for who appears and in what state.
- **Rule:** one full-body figure on white with a soft cast shadow per image. Another view or state of the same character is another image, never a panel. A multi-panel generation may be cut apart into single figures before sending (ruling 2026-10-28). Heights are written in words in the prompt.
- **Make:** Krea 2, on my go. `user/default/workflows/krea/krea2_character_sheet.json` gives a multi-angle sheet to cut into singles; a single-figure still also serves.
- **Out:** `refs/<sid>/vNNN/`, the same refs version folder that holds the Assets plates.
- **Check:** each file shows one figure, whole body, nothing else; images at output size (`projects/dnd_mv_dragon_waltz/tools/refs_at_output_size.py` is the existing checker); figures plus plates stay within 30 images per job.
- **My part:** I lock the figures I want held. A locked figure is reused, not regenerated, in later scenes.
- **Craft:** `pipelines/film/references/craft/CONTEXT.md`, this step's rows.
- **Which pictures, and their prompts:** `pipelines/film/references/craft/reference-set.md`; Claude enters the set by `pipelines/film/routines/asset-pictures.md`. A look that is not settled yet comes first: `pipelines/film/routines/cast-designs.md`.
- **Not written yet:** which workflow is the standard, and what "locked" still allows to change.
- **Do NOT load:** plate or Seedance prompt files.
