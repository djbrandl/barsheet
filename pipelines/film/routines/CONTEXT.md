# Film routines

Named procedures the director calls by name in the project conversation ("run story from an idea"). A routine strings existing stages together; the rules stay in each stage's own files. The Film Desk lists these files (title line and `Asks first:` line).

| Routine | File |
|---|---|
| A rough idea to a story file | `pipelines/film/routines/story-from-idea.md` |
| A reference clip to a story file | `pipelines/film/routines/story-from-reference.md` |
| An approved script to scenes | `pipelines/film/routines/script-to-scenes.md` |
| A scene's plan to one multi-shot prompt and a draft job | `pipelines/film/routines/scenes-to-prompt.md` |
| Cast descriptions and sheet prompts | `pipelines/film/routines/cast-sheets.md` |
| A scene's spoken lines and the song brief | `pipelines/film/routines/sound-for-a-scene.md` |

Every routine: ask its one question first, with a recommendation and the reason; then act through `fp` commands; report what was made and where, any cost, what is now out of date (`fp affected`); never start a render, an upload or a spend. A new routine is a new file here plus its row.
