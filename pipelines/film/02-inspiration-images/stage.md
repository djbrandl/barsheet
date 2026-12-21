# Stage: inspiration images

## 3. Inspiration images (stills) - Krea 2 recipes
- **In:** the approved plan: its shot table, floor plan and the locations it names.
- **Work (main session, with the director):** Recipe Loader recipes for the shot stills and boards under
  `user/default/workflows/recipes/projects/<p>/...`, rendered with
  `python scripts/film_production/render_recipes.py <recipe|folder> --out projects/<p>/stills/<sid>/vNNN --thumb`, and
  iterated one note at a time: show the render, ask what to change, change only that, render again. The location look is
  decided here, and each location gets ONE golden set image: empty of people and creatures, in the approved look, the
  place's canon for the set build (Assets: the pre-vis) and for settling plate disagreements later (`pipelines/film/references/location-phase.md`),
  saved as `golden_<location>.png` in the stills folder. One image, one purpose (`pipelines/film/rules.md` hard rule 4): no multi-panel
  images. The boards frame the shots; they never go to Seedance.
- **Out:** `stills/<sid>/vNNN/`: the approved panels and boards (`<shot id>_*.png`), optional `CONTACT_*.jpg`, optional
  `SHOTLIST.md`. A new round of changes is a new version folder.
- **Audit:** none on the pictures (they are the director's call); `fp verify` hashes the folder once registered.
- **Gate:** the director approves the stills folder. Pre-vis starts from it and may not start without it.
- **fp:** `fp art <p> <sid> stills add stills/<sid>/vNNN --note "..."`, then
  `fp review <p> <sid> stills vN approve|reject --note "<their words>"`. Register only a folder the director has seen and
  wants filed, and never add files to it after registering. The quick track keeps this rung.
