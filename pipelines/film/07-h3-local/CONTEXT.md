# Shoot, local route: the H3 package

Fill one take's fields so the platform can render it on MiniMax H3, on this PC's ComfyUI. The director starts the render; I never do.

## Inputs

- **Working:** the take's fields (`fp job <p> <sid> set|ref`), its `jobs/<jid>/prompt.txt`, the scene's motion (`fp scene <p> set <sid> --motion`).
- **Reference:** the take's brief (`fp brief <p> <jid>`); `fp package <p> <jid>`; the scene's script section and plan; `fp ref <p> list`; only the topics below.

| Deciding | Load |
|---|---|
| The mode, the prompt, which pictures in what role | `pipelines/film/07-h3-local/prompt.md` |
| A long take, in parts | `pipelines/film/07-h3-local/long-take.md` |
| A take that continues from another | `pipelines/film/07-h3-local/carry-on.md` |
| What somebody does and how they say it | `pipelines/film/references/craft/performance-direction.md` |

A draft runs 10 steps with a speed LoRA, a final 20 without. A clip has 17k + 5 frames at 24 a second. A first picture has the shape of the film: another one would be stretched. The colour is held to the first picture, or to the clip's own first half second (`scripts/film_production/colour_hold.py`).

## Do NOT load

`pipelines/film/06-seedance/`; the long-take page for a take in one part; anything about body motion.

## Process

1. `fp status <p>`, then `fp package <p> <jid>`: read the problems first.
2. Continuity, per scene: `none` (each take stands alone), `context` (a take starts from the frames before it), `chain` (one action longer than H3 makes in one go). Say which and why in one line; the director decides.
3. Fill the fields: target `h3`, mode, size, duration, references with roles (two or three character pictures a take at most). A line with a recording gets its time on the scene's clock first (`fp line <p> <sid> set <lid> --at S`), and its shot the seconds the recording lasts: `fp package` says which recording is not held and which shot is too short.
4. Write the prompt from the brief alone, never from another model's prompt, as a new version and register it: it is then the one in use. `fp package <p> <jid>` names each prompt law it breaks, with its line: fix those lines.
5. `fp package <p> <jid> --write`; report the package and any problem left.

A line with its own recording is held at its moment (the brief says "held at 1.5 s"): H3 speaks it there, in that voice. The prompt names no
file for it. It says at that time who speaks, gives the line word for word as it was recorded inside `<d>` (when the two differ, H3 says the prompt's words in a voice of its own), says that the lips move on these words only and
close after them, and gives the shot no other speech in those seconds. A recording the brief calls `<Audio N>` is a loose reference: define
it as that speaker's voice, and expect little of it.

A take from reference pictures can also be sent its guide clip, the scene's blockout (`fp job <p> <sid> add|set <jid> --clip GUIDE.mp4 --blockout vN`), and up to three
guide videos in all: `<Video 1>` is the clip. It is cropped to the take's shape and sent at 24 frames a second without its sound. Another mode, a chain, or a take
that continues from another does not send it. Give the take the blockout's own length, and each shot the time of its cut there.

A take that `rehearses` another (`fp job <p> <sid> rehearse <jid>`) is a look at how that take's words come out as action, acting and timing before it is paid for. Keep its settings; keep what happens, when, and how it is played in the paid prompt's own words as closely as H3's form allows. Do not mend that prompt here in silence: a mend goes into the shot or into both.

## Outputs

`jobs/<jid>/prompt.txt` (a new version), `jobs/<jid>/package.json`.

## Check

`fp package <p> <jid>` prints no problems and the director has seen the prompt. I report a version's facts and never judge it.
