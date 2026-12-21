# Film platform: what it can do

Kept by the platform specialist. Three grades, stated as facts: **proven** (a real run did it on this PC), **built, unproven** (it passes its tests against stand-ins; no real run yet), **not built**. Update a line only when its grade changes, with the date. Last full pass: 2026-12-21.

## The model and its commands

| Capability | Grade | Note |
|---|---|---|
| One ledger per project holding story, script, scenes, shots, cast, places, library, jobs, takes, sound, lines, learnings, flags, reports | built, unproven | Schema v4. Dragon Waltz (a v3 ledger) reads unchanged; no project has been written in v4 yet. |
| Work out of order; draft and final grades; a final held to the gates, or waived in the director's words | built, unproven | |
| "What no longer agrees" after a change (`fp affected`) | built, unproven | Ran read-only on Dragon Waltz: 9 facts. |
| A job compiled into a package for Seedance or local H3 | built, unproven | |

## Runs (each starts only on the director's go)

| Capability | Grade | Note |
|---|---|---|
| A paid Seedance take through the runners | proven outside the desk | Dragon Waltz takes were made this way. From the desk's button: built, unproven. |
| A Seedance job with no guide clip | not built | The runner requires a guide video. |
| One local H3 job, up to 15 s | built, unproven | Needs one real render. |
| A chained H3 run, 2 to 6 segments (16 to 44 s), through the long-take runner | built, unproven | The long-take runner itself has not completed a real GPU run (`pipelines/long-take/procedure.md`). |
| Re-rolling one segment of a finished chain | not built | A changed seed is a new run. |
| A job that starts from an earlier take's frames | not built | A chain is the built way to hold continuity. |
| A Geiru chain | not built | Started by hand in ComfyUI (`map/h3/geiru.md`). |
| Spoken lines through ElevenLabs | built, unproven | Needs the owner's key file (elevenlabs_key.txt in the film tools folder) and one real line. The desk's Speak these lines asks for the character count typed back before it starts. |
| Music | by hand | The platform writes the brief; the director makes the track and drops it in. Suno has no public interface. |

## Review

| Capability | Grade | Note |
|---|---|---|
| Gemini reads a video file with its sound (Antigravity tool `agy`, the owner's plan login) | proven | 2026-12-20: a 6 s take (2.4 MB, 41 s) and an 8:45 clip (40 MB, 8 min). The tool is at `%LOCALAPPDATA%\agy\bin\agy.exe`. |
| The desk's Review with Gemini (brief compiled from the plan, report kept on the item) | built, unproven | The command line it uses matched the real tool once, by hand. |
| A reference clip's arc as the start of a story | built, unproven | |
| Claude reviewing pictures or video itself | not offered | The director's ruling: Gemini reviews pictures and video. |

## The desk

| Capability | Grade | Note |
|---|---|---|
| Overview, editor, story, references, storyboard, takes, timeline, platform; a discussion on every item | built, unproven | 2026-12-21: clicked through on a copy with stand-in tools. No real project has been taken through it. |
| A form for every field; flags, learnings, lines, the package, the platform inbox | built, unproven | 2026-12-21. |
| The conversation leading: change cards, the screen following, routines by name, a button handed over for each run | built, unproven | 2026-12-21. Routine files: `pipelines/film/routines/CONTEXT.md`. |
| Review of ramifications on save | built, unproven | 2026-12-21. |
| A conversation turn kept to project edits: no commands, no run, no verdict, no ruling | built, unproven | 2026-12-21: a turn has no way to run a command, only project file edits and three fixed tools. A probe with the real Claude tool saw six attempts refused. Rebuilt after an adversarial review got past the first guard (a list of blocked commands). |
| Speaking to the agent, or hearing it | not built | |

## Never

Animating bodies for a video model's guide; a render, upload or spend started by the agent; a quality verdict from anyone but the director (house rules).
