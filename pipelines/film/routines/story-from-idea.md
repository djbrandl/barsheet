# Story from an idea

Asks first: how long is the piece (recommend the length already set on the project, else the shortest that holds the idea).

Turns the director's rough idea, as told in the conversation, into a registered story file. As a first draft with no idea told in the conversation, the idea is the film's own line (`fp film <p> list`) and its background (`fp background <p> --film <fid>`).

## Inputs

- **Working:** `projects/<p>/story/<fid>/` (fp writes the film's next `story_vNNN.md` there).
- **Reference:** `pipelines/film/01-premise/story.md` (what a story file holds); `pipelines/film/references/craft/story-hook.md` (how the first seconds hold); the ledger's cast, locations and `bible.canon`.

## Do NOT load

- Any scene's beats or plan; another project's story.

## Process

1. `fp status <p>`; `fp film <p> list` (which film: the one the director has open or names).
2. Say back the idea in one line; ask the one question if the length is not set.
3. Write the story file in the order `story.md` gives. A line the director did not say is marked `[added]`; undecided points go under Open questions, never filled in. The outline's first line is the hook, by `story-hook.md`: when the idea gives none, offer one there, marked `[added]`.
4. `fp art <p> film:<fid> story add - --note "<what the conversation gave>"`, with the whole text as the call's `text` (fp names and writes the file).
5. Report: the logline, the turn, how many outline lines are `[added]`, the open questions.

## Outputs

- `story/<fid>/story_vNNN.md`, registered and in use.

## Check

`fp status <p>` shows the story version and the director has been shown its open questions.
