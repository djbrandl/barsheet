# A change, through the whole film

Asks first: nothing when the change says where it holds; else whether it holds for the whole film or one scene (recommend the whole film).

Takes one change the director asks for and carries it to every scene and prompt it touches, then has the film read as a whole. It holds for every change to a film that has prompts, asked for by name or not, and for what "Check the Film" named.

## Inputs

- **Working:** `fp brief <p> <sid>` of each scene it touches (it holds the scene, its shots, its people as they are there, and the style); the prompt in use of each of their takes (`fp art <p> <jid> prompt show <vN>`).
- **Reference:** `fp film-check <p> --film <fid> --gaps` (what a prompt leaves out of its scene, and two scenes that clash); the prompt file of each take's model, before its prompt is written.

## Do NOT load

- Another film; the ledger whole; a model's folder that no take of this change is aimed at.

## Process

1. **Place it.** Save the change on the thing it is true of, before any prompt. The model's prompt is never the only place that holds it.

   | The change is about | It is saved on |
   |---|---|
   | how somebody or a place always is | the cast member, place or prop (`fp cast`, `fp location`, `fp prop`) |
   | clothes, injuries, what they carry, from one scene on | that scene's continuity (`fp continuity <p> set <sid> --cast <Name> ...`); a later scene that says nothing keeps the injuries |
   | light, sound, where everybody stands, what must be seen in a scene | the scene (`fp scene <p> set <sid>`) |
   | an action, its wind-up, its impact, a cut's time, what must be seen in a shot | the shot (`fp shot <p> <sid> set <shid>`) |
   | the drawing, the colours, how it moves | the film's style |

2. **Trace it.** Name every scene and take it touches: all scenes the person is in, the scenes after an injury or a lost thing, the scene before and after a changed end or start, every take of a changed shot, for every model it is aimed at. `fp affected <p> --film <fid>` names what was left behind.
3. **Rewrite.** One new version of the prompt of each take named in 2, from its scene's brief, in its model's own form, with a note that says the change. What the change does not touch stays word for word: times, lines, cuts, the other shots. An archived take, and one marked final, is left and named.
4. **Check what was written.** `fp package <p> <jid>` for each (the form, the injuries, the scene's direction), then `fp film-check <p> --film <fid> --gaps`. Mend what they name, or say why it stays.
5. **Have the film read by somebody else.** One reader that wrote none of it makes all five passes in one read: Characters, Condition, Staging, Action, Look.
   - Only the scenes named in 2 are read in full, each with the one before and after it; the rest of the film stands beside them in short.
   - On the desk: do not read it yourself. The desk has it read when your answer has ended, and lists what was named under "Check the Film" on the film's page.
   - In a session with subagents: one fresh subagent, told only to run `python scripts/film_production/fp.py film-check <p> --film <fid> --scene <those scenes, s01,s02>` and answer as its text asks. More than some four scenes: one run after the other, by the same subagent. Never more than one subagent. The whole film, asked for by name: every line that the command prints without `--scene`.
6. **Settle what it named.** A prompt against its own scene: the scene holds, the prompt is rewritten. A scene against what the director said: what they said holds. Two scenes against each other, a clash the story may mean, anything the director wrote by hand: not yours; ask. Read once more only what was rewritten; no second round of the whole film.
7. **Report:** what was changed and where it is saved, which prompts are new, which takes were left and why, and what needs the director's word. Each video made before the change is named as made from the older words.

## Outputs

- The change on its thing in the ledger; a new prompt version for each take it touches; no video, no upload, no spend.

## Check

`fp film-check <p> --film <fid> --gaps` names nothing that the report does not explain, and every take named in step 2 has a prompt newer than the change, or stands in the report.
