# Shoot, local route: the H3 package

Fill one job's fields so the platform can render it on MiniMax H3 here. The director starts the render; I never do.

## Inputs

- **Working:** the job's fields (`fp job <p> <sid> set|ref`), its `jobs/<jid>/prompt.txt`, the scene's motion (`fp scene <p> set <sid> --motion`).
- **Reference:** `fp package <p> <jid>`; the scene's script section and plan; `fp ref <p> list`; only the topics below.

| Deciding | Load |
|---|---|
| Mode, anchors, clip length | `_shared/models/h3/modes-anchors.md`; a bridge: `_shared/models/h3/bridges-keyframes.md` |
| Which pictures, in what role | `_shared/models/h3/ref2va-references.md` |
| The prompt | skill **h3-prompt-writing** (`.claude/skills/h3-prompt-writing/SKILL.md` in the ComfyUI workspace); `_shared/models/h3/prompting.md`; `_shared/models/h3/fight-shots.md`; `_shared/models/h3/audio-lipsync.md`; what somebody does and how they say it: `pipelines/film/references/craft/performance-direction.md` |
| Draft or final settings | `_shared/models/h3/ladder-loras-drift.md` |
| Longer than one job, or jobs that must join | `_shared/models/h3/memory-offload.md`; `.claude/skills/h3-long-take/SKILL.md`, `pipelines/long-take/CONTEXT.md` (a take from panels); `map/h3/geiru.md`, `map/h3/notes/geiru-suite.md` (a chain; a desk turn cannot open these two) |

## Do NOT load

`pipelines/film/06-seedance/`; every H3 topic at once; other `map/h3/notes/` files; anything about body motion.

## Process

1. `fp status <p>`, then `fp package <p> <jid>`: read the problems first.
2. Continuity, per scene: `none` (each job stands alone), `context` (a job starts from the frames before it), `chain` (one action longer than a single job). Say which and why in one line; the director decides.
3. Fill the fields: target `h3`, mode, size, duration, references with roles (two or three character pictures a job at most).
4. Write the prompt as a new version and register it: it is then the one in use. `fp package <p> <jid>` names each prompt law it breaks, with its line: fix those lines.
5. `fp package <p> <jid> --write`; report the package and any problem left.

A line with its own recording is held at its moment (the brief says "held at 1.5 s"): H3 speaks it there, in that voice. The prompt names no
file for it. It says at that time who speaks, gives the line word for word as it was recorded inside `<d>` (when the two differ, H3 says the prompt's words in a voice of its own), says that the lips move on these words only and
close after them, and gives the shot no other speech in those seconds. A recording the brief calls `<Audio N>` is a loose reference: define
it as that speaker's voice, and expect little of it.

A job that `rehearses` another (`fp job <p> <sid> rehearse <jid>`) is a look at how that job's words come out as action, acting and timing before it is paid for. Keep its settings; keep what happens, when, and how it is played in the paid prompt's own words as closely as H3's form allows. Do not mend that prompt here in silence: a mend goes into the shot or into both.

## Outputs

`jobs/<jid>/prompt.txt` (a new version), `jobs/<jid>/package.json`.

## Check

`fp package <p> <jid>` prints no problems and the director has seen the prompt. I report a take's facts and never judge it.
