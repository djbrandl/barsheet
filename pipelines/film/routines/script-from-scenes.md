# Script from the scenes

Asks first: what the script should do where the scenes and the idea disagree (recommend: it follows the scenes, and the report names each difference).

Turns the scenes a film has, made before its script, into a registered script, one section per scene. The scenes stay as they are.

## Inputs

- **Working:** `projects/<p>/story/<fid>/` (fp writes the next `script_vNNN.md` there).
- **Reference:** `pipelines/film/01-premise/story.md` (what a script holds); the film's scenes: names, purposes, beats where there are any, else their shots, and their spoken lines; its idea, where there is one; its background (`fp background <p> --film <fid>`); the ledger's cast and locations.

## Do NOT load

- The plan format and the shot language (a script has no camera directions); any video model's folder; another film's story.

## Process

1. `fp status <p> --film <fid>`; `fp background <p> --film <fid>`; `fp scene <p> list`. No scenes: stop and say so.
2. Ask the one question.
3. Per scene of the film: `fp brief <p> <sid>` (its purpose, its shots with the beats they show, who and where) and `fp line <p> <sid> list` (its spoken lines). With beats, the action follows the beats; without, what happens in the shots.
4. Write the script in the form `story.md` gives: one `## <sid> <name>` section for each scene, with the id and the name exactly as `fp scene <p> list` has them, in that order. No section is added, left out, joined or renamed: a scene that says nothing of what happens keeps its section, with what is known of it. `Purpose:` is the scene's own, `Length:` is the sum of its shots. Sizes, lenses and moves are left out. Every spoken line of the scene stands under `Dialogue:` as `NAME: line`, word for word and in its order, so it stays the same line; no other is written. A purpose or an action the scenes do not hold is marked `[added]`.
5. With an idea in use: where the scenes leave something open, write what agrees with it. Where the two contradict each other the script follows the scenes; name each contradiction in the report, and settle none.
6. `fp art <p> film:<fid> script add - --from-below --note "from the scenes"`, with the whole text as the call's `text` (fp names and writes the file).
7. Report: the scenes and their lengths against the film's length, the lines marked `[added]`, the contradictions with the idea, the scenes that say nothing of what happens.

## Outputs

- `story/<fid>/script_vNNN.md`, registered and in use.

## Check

`fp status <p> --film <fid>` shows the script version, `fp scene <p> list` is what it was, and every scene in it has its section.
