# Script from the story

Asks first: how the outline splits into scenes and how long each runs (recommend one scene per place or per turn of the outline, with lengths that sum to the film's length).

Turns a film's current story into a registered script, one section per scene.

## Inputs

- **Working:** `projects/<p>/story/<fid>/` (fp writes the next `script_vNNN.md` there).
- **Reference:** `pipelines/film/01-premise/story.md` (what a script holds); for the film's first scene `pipelines/film/references/craft/story-hook.md`; the film's current story; its background (`fp background <p> --film <fid>`); the ledger's cast and locations.

## Do NOT load

- Any scene's beats or plan; the plan format and the shot language (a script has no camera directions); another film's story.

## Process

1. `fp status <p> --film <fid>`; `fp background <p> --film <fid>`. No story version: stop and say so.
2. Read the current story. Ask the one question as one table: scene, the outline lines it holds, place, cast, length.
3. Write the script in the form `story.md` gives. Every outline line lands in a scene, none dropped, none reordered. A scene, an action or a spoken line the story does not hold is marked `[added]`. An open question of the story stays open: write around it and name it in the report, never settle it. What a person does stands as what the eyes, the hands and the breath do, never as the name of a feeling; a line has room to be said (about two words a second, and the pauses).
4. `fp art <p> film:<fid> script add - --note "from story vN"`, with the whole text as the call's `text` (fp names and writes the file). The script's note says which story version it came from.
5. Report: the scenes and their lengths against the film's length, the lines marked `[added]`, the open questions written around.

## Outputs

- `story/<fid>/script_vNNN.md`, registered and in use.

## Check

`fp status <p> --film <fid>` shows the script version, and every outline line of the story is in a scene.
