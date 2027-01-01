# Shoot, HappyWan route: a paid take over Replicate

Fill one take's fields and write its prompt so that the director can start it on HappyWan. It is paid: the director starts it, I never do.

## Inputs

- **Working:** the take's fields (`fp job <p> <sid> set|ref`), its `jobs/<jid>/prompt.txt`.
- **Reference:** the take's brief (`fp brief <p> <jid>`); `pipelines/film/08-happywan/prompt.md`; `pipelines/film/references/craft/performance-direction.md`.

## Do NOT load

`pipelines/film/06-seedance/`, `pipelines/film/07-h3-local/`; anything about body motion.

## Process

1. `fp job <p> <sid> set <jid> --target happywan`. Quality: `--quality 480p|720p|1080p`, or `prime-480p|prime-720p|prime-1080p` for the faster model; 480p when nothing is set. The director chooses it beside Start: say what each costs, change it only when asked. The prompt is the same at every quality.
2. The pictures: `fp job <p> <sid> ref <jid> fill`, then what the shots need besides. Their order is their number: Image 1, Image 2. A shot that came from a clip can have a frame of it, which the take sends as a framing picture: `fp shots <p> <sid> frames` pulls one for each shot at its middle, `fp shot <p> <sid> frame <shot> --at S` one at a chosen moment, and `fill` attaches them.
3. Write the prompt from the brief alone, by `prompt.md`, as a new version (`fp art <p> <jid> prompt add -`).
4. `fp package <p> <jid>`: each rule the prompt breaks has its line. Fix those lines; a rule is never satisfied by making the prompt worse, say so instead.
5. `fp package <p> <jid> --write`; report the length, the quality, the price and what is left.

## What it takes

2 to 45 s in whole seconds; 480p, 720p or 1080p; none or up to 50 pictures; a guide clip as long as the take; sounds of 2 to 45 s, 45 s in all. Replicate's prices, read 2026-12-23, a second:

| | 480p | 720p | 1080p | A second of guide clip |
|---|---|---|---|---|
| HappyWan | $0.05 | $0.10 | $0.20 | the same |
| HappyWan Prime | $0.068 | $0.14 | $0.28 | 60 % of it |

Pictures, sounds and words cost nothing more; a run that fails is not charged. The runner is `pipelines/film/tools/seedance_http.py <job folder>` (a dry run; `--go` is paid). Its key: `REPLICATE_API_TOKEN` or `replicate_token.txt` beside the runner. Never open it.

## Outputs

`jobs/<jid>/prompt.txt` (a new version), `package.json`, `job.json`.

## Check

`fp package <p> <jid>` prints no problem, and the director has seen the prompt and the price. I report a version's facts and never judge it.
