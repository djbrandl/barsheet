# Beats from the script

Asks first: which scene (recommend the first scene in order that has no beats).

Turns one scene's script section into its purpose card and its beats list.

## Inputs

- **Working:** `projects/<p>/scenes/<sid>/` (fp writes the next `beats_vNNN.md` there).
- **Reference:** `pipelines/film/01-premise/stage.md` (1. Beats) and `pipelines/film/01-premise/references/beats.md`; for the film's first scene `pipelines/film/references/craft/story-hook.md`; the scene's section of the current script; the scene in the ledger (purpose, length); the canon.

## Do NOT load

- The plan format; any video model's folder; another scene's beats.

## Process

1. `fp status <p>`. Read the scene's section of the current script; with no script, the scene's purpose and the film's story. `fp brief <p> <sid>` gives the scene as it is: what is marked [director] is kept.
2. Ask the one question.
3. Write the beats list as the beats stage gives it, for the calls below (no file of your own): the purpose card, the structure with exactly one turn, the numbered beats, one fact a line, sized to the scene's length. A reaction is a beat of its own: what the listener shows is often the moment. A beat the script does not hold is marked `[added]`.
4. The `beats_check` tool, args `- --beats-only`, with the list as the call's `text`; fix what it names.
5. `fp art <p> <sid> beats add - --note "from script vN"`, with the whole text as the call's `text` (fp names and writes the file).
6. Report: the turn, the beat count against the scene's length, the beats marked `[added]`.

## Outputs

- `scenes/<sid>/beats_vNNN.md`, registered and in use.

## Check

The form check passes and `fp status <p>` shows the scene's beats version.
