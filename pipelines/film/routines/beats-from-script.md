# Beats from the script

Asks first: which scene (recommend the first scene in order that has no beats).

Turns one scene's script section into its purpose card and its beats list.

## Inputs

- **Working:** `projects/<p>/scenes/<sid>/` (the next `beats_vNNN.md`).
- **Reference:** `pipelines/film/01-premise/stage.md` (1. Beats) and `pipelines/film/01-premise/references/beats.md`; the scene's section of the current script; the scene in the ledger (purpose, length); the canon.

## Do NOT load

- The plan format; any video model's folder; another scene's beats.

## Process

1. `fp status <p>`. Read the scene's section of the current script; with no script, the scene's purpose and the film's story.
2. Ask the one question.
3. Write `scenes/<sid>/beats_vNNN.md` as the beats stage gives it: the purpose card, the structure with exactly one turn, the numbered beats, one fact a line, sized to the scene's length. A beat the script does not hold is marked `[added]`.
4. `python scripts/film_production/beats_check.py --beats-only <the file>`; fix what it names.
5. `fp art <p> <sid> beats add scenes/<sid>/beats_vNNN.md --note "from script vN"`.
6. Report: the turn, the beat count against the scene's length, the beats marked `[added]`. Stop for the verdict.

## Outputs

- `scenes/<sid>/beats_vNNN.md`, registered, pending.

## Check

The form check passes and `fp status <p>` shows the scene's beats pending.
