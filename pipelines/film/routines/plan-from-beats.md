# Plan from the beats

Asks first: the scene's track (recommend `direct` for a draft; `quick` or `full` where a guide clip is wanted, with the reason).

Turns one scene's current beats into its plan: the shot table, the runtime and the track.

## Inputs

- **Working:** `projects/<p>/scenes/<sid>/` (the next `plan_vNNN.md`).
- **Reference:** `pipelines/film/01-premise/stage.md` (2. Plan); `pipelines/film/01-premise/references/plan-format.md` and `shot-language.md`; the scene's current beats.

## Do NOT load

- Any video model's folder; pre-vis and blockout files.

## Process

1. `fp status <p>`. Read the scene's current beats; none: stop and say so.
2. Ask the one question.
3. Write a new `scenes/<sid>/plan_vNNN.md` as the plan stage gives it: the beats file's header, structure and beats copied in unchanged, the shot table grouping consecutive beats (none dropped, duplicated or reordered), the runtime line, the `Track:` line, a "because" on each shot note. The registered beats file is never edited.
4. `python scripts/film_production/beats_check.py <the file>`; fix until it passes.
5. `fp plan <p> <sid> add scenes/<sid>/plan_vNNN.md --note "from beats vN"`. Beats with no approval: the ledger records the plan as ahead of them; nothing more is needed.
6. Report: the shots, the runtime against the scene's length, the track, anything added. The shots are created from the plan after the director approves it: name that step, do not run it.

## Outputs

- `scenes/<sid>/plan_vNNN.md`, registered, pending, with the scene's track set from it.

## Check

`beats_check` passes on the plan and `fp status <p>` shows it pending.
