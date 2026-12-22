# Stage: beats and plan

## 1. Beats (per scene) - cinematic-director, stage 1
- **In:** the scene, its song section and lyric timings, the canon, the video's signature-move ledger.
- **Work (main session):** the purpose card, the dramatic structure (3-8 lines, exactly one turn) and the numbered
  beats of information, one fact per line, `[added]` on every beat the director did not state, sized at about
  clip seconds / 1.75 beats. A new treatment is a new beats list (same facts, new order), never a reordered shot table.
- **Out:** `scenes/<sid>/beats_vNNN.md`.
- **Audit:** none on the content (it is the director's text);
  `python scripts/film_production/beats_check.py --beats-only projects/<p>/scenes/<sid>/beats_vNNN.md` checks the form.
- **Gate:** the director approves the beats. Nothing is drawn, built or rendered before this.
- **fp:** `fp art <p> <sid> beats add scenes/<sid>/beats_v001.md --note "..."` (a desk turn: `-` for the file and the words as the call's `text`, here and in `beats_check`), then
  `fp review <p> <sid> beats v1 approve|reject --note "<their words>"`.

## 2. Plan (per scene) - cinematic-director, stage 2
- **In:** the approved beats.
- **Work (main session):** write a NEW file `scenes/<sid>/plan_vNNN.md`: copy the approved beats file's header,
  `## Structure` and `## Beats` in, then add the shot table `| id | beats | size | lens | height | move | dur | intent |
  cut |` grouping consecutive beats (none dropped, duplicated or reordered), the floor plan (action line, journeys,
  cameras), the runtime line, the `Track:` line, shot notes with a "because" each. Never edit the registered beats
  file: `fp verify` names it as changed. Contract: `pipelines/film/01-premise/references/plan-format.md`.
- **Out:** `scenes/<sid>/plan_vNNN.md`. The check's cut list (`id start end dur`) is what later stages read.
- **Audit:** `python scripts/film_production/beats_check.py projects/<p>/scenes/<sid>/plan_vNNN.md` passes.
- **Gate (GATE 2):** the director approves the plan with its track: table, floor plan (not needed on `direct`), runtime and the `Track:` line.
  Quick needs the director's choice and a plan of at most 15 s, 4 shots and one location.
- **fp:** `fp plan <p> <sid> add scenes/<sid>/plan_v001.md --note "..."` (a desk turn: `-` and `text`, as above; reads `Track:` and sets the scene's track).
  `fp review <p> <sid> plan v1 approve` runs `beats_check` on the file and refuses a failing plan (it prints the FAIL
  lines), and refuses a `Track: quick` plan over the quick limits. A later switch, `fp scene <p> track <sid> quick`,
  is refused when the current plan exceeds them (a `Location:` header line naming two places counts). After approval
  `fp shots <p> <sid> import scenes/<sid>/plan_v001.md` creates the shots (`<sid>_sh010`, ...) with ranges summed from
  `dur`. Concept plans not taken forward: `fp art <p> <sid> plan retire vN --note "<why>"` (history, no verdict).
