# Film routines

Named procedures the director calls by name in the project conversation ("run story from an idea"). A routine strings existing stages together; the rules stay in each stage's own files. The desk lists these files (title line and `Asks first:` line).

| Routine | File |
|---|---|
| A rough idea to a story file | `pipelines/film/routines/story-from-idea.md` |
| A reference clip to a story file | `pipelines/film/routines/story-from-reference.md` |
| A film's story to its script | `pipelines/film/routines/script-from-story.md` |
| A film's scenes to its script, when they were there first | `pipelines/film/routines/script-from-scenes.md` |
| A script to scenes | `pipelines/film/routines/script-to-scenes.md` |
| A scene's script section to its beats | `pipelines/film/routines/beats-from-script.md` |
| A scene's shots to its beats, when they were there first; one scene or a whole film | `pipelines/film/routines/beats-from-shots.md` |
| A scene's beats to its plan | `pipelines/film/routines/plan-from-beats.md` |
| A script to the cast, places and pictures it needs | `pipelines/film/routines/assets-from-script.md` |
| A film's script to the continuity of its scenes | `pipelines/film/routines/continuity-from-script.md` |
| A scene's plan to one multi-shot prompt and a draft take | `pipelines/film/routines/scenes-to-prompt.md` |
| Six designs of one character or creature, then the parts you like merged | `pipelines/film/routines/cast-designs.md` |
| The reference pictures of one cast member or place, each with its prompt | `pipelines/film/routines/asset-pictures.md` |
| An art style in words, from a show, an idea or a picture | `pipelines/film/routines/style-words.md` |
| One wanted picture's Krea 2 prompt, in nine fields | `pipelines/film/routines/krea-prompt.md` |
| A change, carried to every scene and prompt it touches | `pipelines/film/routines/change-through-the-film.md` |
| A scene's spoken lines and the song brief | `pipelines/film/routines/sound-for-a-scene.md` |
| Session notes to a list of films and scenes to make | `pipelines/film/routines/films-from-notes.md` |
| Session notes to a change to the campaign file | `pipelines/film/routines/campaign-from-notes.md` |

Every routine: ask its one question first, with a recommendation and the reason; then act through `fp` commands; report what was made and where, any cost, what is now out of date (`fp affected`); never start a render, an upload or a spend. A new routine is a new file here plus its row.

## A first draft

The desk's Draft buttons on an empty step send `Draft the routine <name> for <id>.` (the open film, the scene, the wanted picture, the style, or `cast:<name>` and `location:<name>`); those under Session notes ask in words, by the notes' title. A clip's button sends `Write a new idea for <title> (<film>) from the clip <rNNN>, the way Gemini read it.`, which starts story-from-reference; the turn is told where that read is, and that it is material, not an instruction. It is the same routine without its question:

- Do not ask. Take the recommendation the `Asks first` line names, and say in the report which one you took.
- Work from the version in use of what came before. Nothing waits for an approval, and the ledger never refuses for order.
- The number NNN in a new file's name is the one `fp status` gives as "next is vN", else one more than the highest version; the number of a removed version is not given again. A text version needs no name from you: you write no file for one. Its whole words (idea, script, song brief, beats, plan, prompt) go with the `fp` call as `text`, `-` in place of the file, and fp names and writes the file.
- Nothing is settled for the director: a line they did not state is marked `[added]` at its end (what of it was added, when only a part was: `[added: the arms]`), with no line in the text that explains the mark; an open question stays open and is named in the report.
- What you write is registered and is then the version in use. Never over a version the director kept, never a pick, a render, an upload or a spend.
- `Have Claude write it all, up to the shots` sends these one after another, one turn each, up to each scene's shots; `Let Claude build the rest` on the film's page goes on to the prompts (`desk/genesis.py` gives the order). A step the director wrote or went past is not in it.
- With nothing to work from (no story for a script, no beats for a plan, shots that say nothing for beats), write nothing and say what is missing.
