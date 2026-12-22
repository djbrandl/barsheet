# Script to scenes

Asks first: which track each scene takes (recommend `direct` for a draft, `quick` or `full` where a guide clip is wanted, with the reason per scene).

Turns the script's scene headings into scenes in the ledger, each with its purpose and track.

## Inputs

- **Working:** the ledger's scenes.
- **Reference:** the film's current script, approved or not (`fp status <p>` names it); `pipelines/film/01-premise/story.md` (script to scenes); `pipelines/film/01-premise/CONTEXT.md` (tracks).

## Do NOT load

- Beats and plan rules (the next step, per scene); the Seedance and H3 folders.

## Process

1. `fp status <p> --film <fid>`; `fp scene <p> list`.
2. List the script's `##` headings against the scenes that exist: to add, to rename, in the ledger but not in the script (never removed here: name them).
3. Ask the one question, as one table of scenes with a recommended track each.
4. Per new scene: `fp scene <p> add <sid> --name "..." --purpose "<its Purpose line>" --order k --film <fid>`, then `fp scene <p> set <sid> --track <t>`.
5. Report the scenes added and their tracks, the script lengths against the project's length, and `fp affected <p>`. The next step is each scene's beats (`pipelines/film/01-premise/stage.md`).

## Outputs

- Scenes in the ledger with purpose, order and track.

## Check

`fp scene <p> list` holds one scene per script heading, in script order.
