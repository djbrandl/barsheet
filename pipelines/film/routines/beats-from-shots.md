# Beats from the shots

Asks first: which scene, or every one of the film (recommend the first scene in order that has shots and no beats; for a film, every such scene).

Turns a scene's shots, made before its beats (from a video, a blockout or by hand), into its purpose card and its beats list, and tells each shot which beats it shows. The shots stay as they are.

## Inputs

- **Working:** `projects/<p>/scenes/<sid>/` (fp writes the next `beats_vNNN.md` there).
- **Reference:** `pipelines/film/01-premise/stage.md` (1. Beats) and `pipelines/film/01-premise/references/beats.md`; the scene's shots, its spoken lines and the notes on its shots; the film's background, and its idea and script where there are any; the canon. Where the shots say nothing of what happens: the hand-off sheet of the scene's blockout in use.

## Do NOT load

- The plan format and the shot language (this routine writes no plan); any video model's folder; another scene's beats.

## Process

1. `fp status <p>`. Asked for a film id: every scene of that film that has shots and no beats, in the film's order, steps 2 to 7 for one after another in the same turn. A scene that has beats is left alone.
2. Ask the one question.
3. `fp brief <p> <sid>` gives the shots: what happens, who is in it, size, move, times (their order is that of their times). `fp line <p> <sid> list` gives the spoken lines, `fp note <p> <sid> list` the open notes. Where the shots say nothing of what happens, read the hand-off sheet: `handoff_vNNN.md` beside the guide, with the guide's number (`fp history <p> --item rung:<sid>/blockout` names the guide in use). When the shots, the sheet and the notes all say nothing, write nothing for this scene, and say in the report which shots need a line of what happens.
4. Write the beats list as the beats stage gives it, for the calls below (no file of your own): the purpose card, the structure with exactly one turn, the numbered beats, one fact a line, in the order of the shots. What happens comes from the shots, the lines, the sheet and the notes; the number of beats follows from them, not from the length. Whatever none of them says is marked `[added]`, and is only what the shots can carry as they are. Each beat belongs to one shot. A shot may show several beats that follow each other; one that shows nothing new gets none, and is named in the report.
5. The `beats_check` tool, args `- --beats-only`, with the list as the call's `text`; fix what it names.
6. `fp art <p> <sid> beats add - --from-below --note "from the shots"`, with the whole text as the call's `text` (fp names and writes the file). A purpose, value, driver or tone the scene does not have yet goes on it from the card: `fp scene <p> set <sid> --purpose "..."`.
7. For each shot: `fp shot <p> <sid> set <shot> --beats "1-2"`, the numbers of the beats it shows. Change nothing else: not its action, its order or its length, and no shot is added or removed. Every beat ends up in a shot.
8. Report, scene by scene: the turn, the beat count, the beats marked `[added]`, the shots with no beat, and any scene nothing was written for, with what it lacks.

## Outputs

- `scenes/<sid>/beats_vNNN.md`, registered and in use, and on each shot the beats it shows.

## Check

The form check passes, `fp status <p>` shows the scene's beats version, and `fp brief <p> <sid>` shows every beat under a shot.
