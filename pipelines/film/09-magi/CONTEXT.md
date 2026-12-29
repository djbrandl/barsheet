# Shoot, MAGI-2 route: a paid take over fal

Fill one take's fields and write its prompt so that the director can start it on MAGI-2. It is paid: the director starts it, I never do.

## Inputs

- **Working:** the take's fields (`fp job <p> <sid> set|ref`), its `jobs/<jid>/prompt.txt`.
- **Reference:** the take's brief (`fp brief <p> <jid>`); `pipelines/film/09-magi/prompt.md`; `pipelines/film/references/craft/performance-direction.md`.

## Do NOT load

`pipelines/film/06-seedance/`, `pipelines/film/07-h3-local/`, `pipelines/film/08-happywan/`; anything about body motion.

## Process

1. `fp job <p> <sid> set <jid> --target magi`. It makes 1080p and nothing smaller, so there is no cheap preview: what is unsure is tried in a run of its own of 4 to 6 seconds first. Say so when the take is long and nothing like it was made yet; the director decides.
2. The pictures: `fp job <p> <sid> ref <jid> fill`, then what the shots need besides, 10 at most. Their order is their number: Image 1, Image 2.
3. Write the prompt from the brief alone, by `prompt.md`, as a new version (`fp art <p> <jid> prompt add -`).
4. `fp package <p> <jid>`: each rule the prompt breaks has its line. Fix those lines; a rule is never satisfied by making the prompt worse, say so instead.
5. `fp package <p> <jid> --write`; report the length, the price and what is left.

## What it takes

4 to 30 s in whole seconds, 1080p; none or up to 10 pictures (JPG or PNG, 30 MB, sides of 16 to 10,000 pixels, 16 megapixels); up to 5 videos and 5 sounds of 2 to 30 s, 30 s in all of each. A guide clip keeps its own length: it need not be as long as the take. A picture it is to start or end on is not built here.

$0.10 for every second made (fal's price, read 2026-12-24). What is sent costs nothing. The runner is `pipelines/film/tools/seedance_http.py <job folder>` (a dry run; `--go` is paid). Its key: `FAL_KEY` or `fal_token.txt` beside the runner, the one Seedance uses. Never open it.

Sand AI rewrites a prompt unless it is told not to. The runner tells it not to: the words that are sent are the words of the version in use.

## Outputs

`jobs/<jid>/prompt.txt` (a new version), `package.json`, `job.json`.

## Check

`fp package <p> <jid>` prints no problem, and the director has seen the prompt and the price. I report a version's facts and never judge it.
