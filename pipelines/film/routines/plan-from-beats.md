# Plan from the beats

Asks first: the scene's track (recommend `direct` for a draft; `quick` or `full` where a guide clip is wanted, with the reason).

Turns one scene's current beats into its plan: the shot table, the runtime and the track.

## Inputs

- **Working:** `projects/<p>/scenes/<sid>/` (fp writes the next `plan_vNNN.md` there).
- **Reference:** `pipelines/film/01-premise/stage.md` (2. Plan); `pipelines/film/01-premise/director-rules.md`; `pipelines/film/01-premise/references/plan-format.md` and `shot-language.md`; `pipelines/film/references/craft/performance-direction.md` (how a shot is played); the scene's current beats.

## Do NOT load

- Any video model's folder; pre-vis and blockout files.

## Process

1. `fp status <p>`. Read the scene's current beats; none: stop and say so. `fp brief <p> <sid>` gives the scene as it is: what is marked [director] is kept in the plan as it stands.
2. Ask the one question.
3. Write the plan as the plan stage gives it, for the calls below (no file of your own): the beats file's header, structure and beats copied in unchanged, the shot table grouping consecutive beats (none dropped, duplicated or reordered), the runtime line, the `Track:` line, a "because" on each shot note. Each shot note says what happens and how it is played, in full, by `performance-direction.md`: the feeling under it and the one it is not, then brow, eyes, mouth and hands, what the listener does, and what each keeps doing until the cut. It becomes the shot's action, and its because the shot's reason. Before the because come the parts of the acting that the moment has, labelled `Want:`, `Changes:`, `Reaction:`, `Pause:` (with its seconds); they become the shot's own fields. A line takes about half a second a word: a shot is long enough for its line, the reaction to it and its pause together, or the length is wrong. Its bracket names the people seen in that shot by their cast names (`[sh010 | DRIVER, PASSENGER]`), never a title: that is who the shot, and the pictures its take sends, will hold. The registered beats file is never edited.
4. The `beats_check` tool, args `-`, with the plan as the call's `text`; fix until it passes.
5. `fp plan <p> <sid> add - --note "from beats vN"`, with the whole text as the call's `text` (fp names and writes the file). It prints what the check finds; nothing waits.
6. Report: the shots, the runtime against the scene's length, the track, anything added. The scene's shots are set from the plan as it is registered; a line "yours, so left as they are" names what the director set by hand and the plan did not change: say it.

## Outputs

- `scenes/<sid>/plan_vNNN.md`, registered and in use, with the scene's track set from it.

## Check

`beats_check` passes on the plan and `fp status <p>` shows it.
