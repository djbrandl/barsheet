# Stage: beats and plan

## 1. Beats (per scene) - cinematic-director, stage 1
- **In:** the scene, its song section and lyric timings, the canon, the video's signature-move ledger.
- **Work (main session):** the purpose card, the dramatic structure (3-8 lines, exactly one turn) and the numbered
  beats of information, one fact per line, `[added]` on every beat the director did not state, sized at about
  clip seconds / 1.75 beats. A new treatment is a new beats list (same facts, new order), never a reordered shot table.
- **Out:** `scenes/<sid>/beats_vNNN.md`.
- **Audit:** none on the content (it is the director's text);
  `python scripts/film_production/beats_check.py --beats-only projects/<p>/scenes/<sid>/beats_vNNN.md` checks the form.
- **The director's part:** none is needed; the plan follows from the registered list. What they say of it is a note.
- **fp:** `fp art <p> <sid> beats add scenes/<sid>/beats_v001.md --note "..."` (a desk turn: `-` for the file and the words as the call's `text`, here and in `beats_check`), then
  `fp review <p> <sid> beats v1 use` goes back to a version, `keep` marks one they like.

## 2. Plan (per scene) - cinematic-director, stage 2
- **In:** the beats.
- **Work (main session):** write a NEW file `scenes/<sid>/plan_vNNN.md`: copy the beats file's header,
  `## Structure` and `## Beats` in, then add the shot table `| id | beats | size | lens | height | move | dur | intent |
  cut |` grouping consecutive beats (none dropped, duplicated or reordered), the floor plan (action line, journeys,
  cameras), the runtime line, the `Track:` line, shot notes with a "because" each. Never edit the registered beats
  file: `fp verify` names it as changed. Contract: `pipelines/film/01-premise/references/plan-format.md`.
- **Out:** `scenes/<sid>/plan_vNNN.md`. The check's cut list (`id start end dur`) is what later stages read.
- **Audit:** `python scripts/film_production/beats_check.py projects/<p>/scenes/<sid>/plan_vNNN.md` passes.
- **The director's part:** the track. Quick is their choice, for a plan of at most 15 s, 4 shots and one location.
- **A plan that is there:** its shots are what holds. Read it with `fp plan <p> <sid> print`, never the version's file, and write the next version from that.
- **fp:** `fp plan <p> <sid> add scenes/<sid>/plan_v001.md --note "..."` (a desk turn: `-` and `text`, as above; reads `Track:` and sets the scene's track).
  Registering runs `beats_check` on the file and prints what fails, and what puts a `Track: quick` plan over the quick
  limits (a `Location:` header line naming two places counts): notices, nothing is refused. A later switch is `fp scene <p> track <sid> quick`.
  It also sets the scene's shots (`<sid>_sh010`, ...) from the plan, with ranges summed from `dur`, but for what the director set by hand. Concept plans not taken forward: `fp art <p> <sid> plan retire vN --note "<why>"` (history).
