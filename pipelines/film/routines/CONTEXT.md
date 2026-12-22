# Film routines

Named procedures the director calls by name in the project conversation ("run story from an idea"). A routine strings existing stages together; the rules stay in each stage's own files. The desk lists these files (title line and `Asks first:` line).

| Routine | File |
|---|---|
| A rough idea to a story file | `pipelines/film/routines/story-from-idea.md` |
| A reference clip to a story file | `pipelines/film/routines/story-from-reference.md` |
| A film's story to its script | `pipelines/film/routines/script-from-story.md` |
| A script to scenes | `pipelines/film/routines/script-to-scenes.md` |
| A scene's script section to its beats | `pipelines/film/routines/beats-from-script.md` |
| A scene's beats to its plan | `pipelines/film/routines/plan-from-beats.md` |
| A script to the cast, places and pictures it needs | `pipelines/film/routines/assets-from-script.md` |
| A film's script to the continuity of its scenes | `pipelines/film/routines/continuity-from-script.md` |
| A scene's plan to one multi-shot prompt and a draft job | `pipelines/film/routines/scenes-to-prompt.md` |
| Cast descriptions and sheet prompts | `pipelines/film/routines/cast-sheets.md` |
| A scene's spoken lines and the song brief | `pipelines/film/routines/sound-for-a-scene.md` |
| Session notes to a list of films and scenes to make | `pipelines/film/routines/films-from-notes.md` |
| Session notes to a change to the campaign file | `pipelines/film/routines/campaign-from-notes.md` |

Every routine: ask its one question first, with a recommendation and the reason; then act through `fp` commands; report what was made and where, any cost, what is now out of date (`fp affected`); never start a render, an upload or a spend. A new routine is a new file here plus its row.

## A first draft

The desk's Draft buttons on an empty step send `Draft the routine <name> for <id>.` (the open film or the scene); those under Session notes ask in words, by the notes' title. It is the same routine without its question:

- Do not ask. Take the recommendation the `Asks first` line names, and say in the report which one you took.
- Work from the current version of what came before, approved or not. The ledger records work that is ahead of an approval; it never refuses for order.
- The number NNN in a new file's name is the one `fp status` gives as "next is vN", else one more than the highest version; the number of a removed version is not given again. A new idea, script or song brief needs no name: its words go with the `fp` call as `text`, and fp names the file.
- Nothing is settled for the director: a line they did not state is marked `[added]`, an open question stays open and is named in the report.
- What you write is registered pending. Never a verdict, a render, an upload or a spend.
- With nothing to work from (no story for a script, no beats for a plan), write nothing and say what is missing.
