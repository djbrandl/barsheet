# Sound for a scene

Asks first: whose lines are spoken and by which voice (recommend each cast member's own voice; name anyone who has none).

Puts a scene's spoken lines into the ledger ready to be voiced, and writes the brief for music the director makes by hand.

## Inputs

- **Working:** the scene's `lines`; the cast's voices; `projects/<p>/audio/` (the next song brief).
- **Reference:** the scene's section of the current script (its `NAME: line` dialogue); `pipelines/film/06-seedance/references/audio-voice.md` (what is known about voices and songs); `pipelines/film/references/craft/voice-lock.md` (a voice that holds) and `performance-direction.md` beside it (timing, the dialogue block); `fp line <p> <sid> list`.

## Do NOT load

- Any video model's prompt rules; another scene.

## Process

1. `fp status <p>`; `fp line <p> <sid> list`.
2. Ask the one question. A voice comes from the list the desk keeps (Fetch my voices is the director's click).
3. Per dialogue line of the script not yet in the ledger: `fp line <p> <sid> add --who <Name> --text "<the line, as written>" [--at SEC]`. Never reword a line; a change is the director's. Count its words against its shot (about two a second, and the pauses): a line that will not fit is named in the report, with the seconds it needs. A speaker with no voice: write their voice brief (age, pitch, timbre, accent and the one to avoid, pace, how it changes under stress) into the report.
4. Music: write the song brief (style line, lyrics or "instrumental", target length, where the hits must fall, taken from the plan's shot times) and register it: `fp art <p> project song add -`, with the whole text as the call's `text` (fp names and writes the file). The director makes the track and drops it in.
5. Report: lines added, characters to be spoken, anyone without a voice, `fp affected <p>`. Name the button (Speak these lines); start nothing: a voice run spends the director's ElevenLabs characters.

## Outputs

- Lines in the ledger; a registered song brief.

## Check

`fp line <p> <sid> list` holds every spoken line of the script section, each with a speaker that has a voice or is named as missing one.
