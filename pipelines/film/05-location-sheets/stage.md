# Stage: look refs

## 6. Look refs - `krea/krea2_blockout_plate.json` (card `map/krea/krea2_blockout_plate.md`)
- **In:** the approved blockout's `.blend` (the plate workflow renders each shot camera's depth from it, figures
  hidden), the golden set images, the approved look (style LoRAs + style text), the cast.
- **Work:** per job, the location plates (one per shot camera, painted from the approved blockout with
  `krea/krea2_blockout_plate.json`: blockout depth from the shot camera, figures off, through the Krea 2 depth Control
  LoRA on the locked look, so plate and guide share one framing; inputs, loop and rules in `pipelines/film/05-location-sheets/plate-workflow.md`),
  the character figures of who is in the job (one full-body figure on white with a soft cast shadow per image), the
  voice clips. One image, one purpose (`pipelines/film/rules.md` hard rule 4): no collages, no multi-panel sheets. Plates and figures must be
  consistent (rule 5). A staging bug found while painting is fixed in the blockout, never in the paint.
  `krea/krea2_previs_paint.json` painted frames are not a Seedance input (ruled out for plates 2026-11-04).
- **Out:** one refs folder per version (e.g. `refs/<sid>/v001/`): `plate_<shot>.png` per shot, the character figures,
  the voice clips.
- **Audit:** every file at or below output size (`projects/dnd_mv_dragon_waltz/tools/refs_at_output_size.py`); at
  most 30 images per job; no surviving primitive (box, capsule, grey) in a painted frame. Every plate: its void check has no blue where the shot sees solid ground or buildings, and its edge overlay puts the blockout's masses on the painted ones; set additions used for a plate are written into the set file before the refs are approved. Where a plate and the blockout disagree about a mass, the set is conformed to the plate (cameras and animation locked) and rendered as the next blockout version, re-approved from a side-by-side, before the refs are approved (SKILL.md "The location phase").
- **Gate:** the director approves the set (look and identity).
- **fp:** `fp art <p> <sid> refs add refs/<sid>/v001 --note "..."`, review.
