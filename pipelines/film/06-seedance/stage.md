# Stage: prompt, take, finish

## 7. Prompt - seedance-prompt-writing
- **In:** the hand-off sheet, the take's clip and its `jobs.json` entry, the refs and voice clips.
- **Work (main session):** register the take from its clip, then the five-section prompt (Subject with reference
  definitions, Action in event phases, Camera as delegation plus prohibitions, short Style, Constraints) and
  `job.json`; lint it; dry-run the runner for the price line. The prompt names no blockout look and no timestamps.
- **Out:** `jobs/<jid>/prompt.txt`, `jobs/<jid>/job.json` in the route runner's shape (fal: the `inputs` block, whose
  reference video is the take's clip), the lint result, the price line, and a list of anything the prompt needs that the
  blockout does not show (fix the blockout first).
- **Audit:** `python scripts/film_production/prompt_lint.py projects/<p>/jobs/<jid>/prompt.txt --images N --videos N
  --audios N --duration S` passes; the duration equals the length of the take's clip.
- **The director's part:** the go for the spend, with the price in front of them. The prompt itself waits for nobody.
- **fp:** `fp job <p> <sid> add <jid> --clip jobs/<jid>/guide_v001_job01.mp4 --shots <sid>_sh010,<sid>_sh020
  --route fal-seedance --duration S` (the blockout version is read from `jobs.json`; `--blockout vN` overrides);
  `fp art <p> <jid> prompt add jobs/<jid>/prompt.txt --note "..."` (a desk turn: `-` for the file and the words as the call's `text`); review. A take without `--clip` stays off the
  ladder (history). A new clip for a take that already has a prompt or versions is a new take id.

## 8. Take
- **In:** the prompt in use, the price, the director's go-word for this run.
- **Work (main session or a Sonnet packet, on the go-word only):** the route's runner. fal:
  `python pipelines/film/tools/seedance_http.py projects/<p>/jobs/<jid>` (dry run) then `... --go`; a lost poll resumes with
  `--resume <request id>` at no new charge. Replicate, optional, through a ComfyUI node of your own:
  `python pipelines/film/tools/seedance_comfy.py projects/<p>/jobs/<jid> [--go]`; `--resume <ComfyUI's id>` fetches its video again
  while ComfyUI runs. By hand both refuse `--go` when the lint fails
  unless `--lint-override "<reason>"` (director's word only; the desk's Start carries it). A take in the ledger is refused when it
  cannot run: no prompt, a file that is gone, a `job.json` that does not parse, a package that no longer matches the take
  (`fp.run_gate`; a dry run prints the same lines, and what changed or is left out as notices). `--resume` starts no new charge and is never refused. The two
  runners in `pipelines/film/tools/` serve every project.
- **The runner writes the ledger:** after the download it registers `take_N.mp4` as a pending version with usd = the
  price estimate, the request id, and the lint or override facts in the note. A request the provider failed after
  submit is registered as `take_N.json` with usd unknown; check the dashboard and record it with
  `fp take <p> <jid> <N> price --usd X`. A dry run writes nothing; a resumed request is not added twice. If the
  runner prints "version not registered", register by hand: `fp take <p> <jid> add jobs/<jid>/take_N.mp4 --usd X
  --request-id ID`.
- **Review facts:** `python scripts/film_production/side_by_side.py <job clip> projects/<p>/jobs/<jid>/take_N.mp4
  --out projects/<p>/jobs/<jid>/review_N` (add `--cutlist projects/<p>/blockout/<sid>/cutlist_vNNN.json` only when the
  take's clip is the whole guide; the cut list is timed from the guide's first frame, so for a later take's clip leave it
  out and the cuts are detected in the clip). Hand the director `side_by_side.mp4`, the sweep sheets, the per-shot
  pairs and `FACTS.md`. No quality words.
- **The pick:** the director's, with the fix-ladder rung in a rejection: `fp take <p> <jid> <N> approve|reject --note
  "<their words>; rung: <blockout|pre-vis|refs|prompt|new version>" [--t SEC]`.
- **Fix ladder, one change per version:** geometry -> blockout; rhythm -> pre-vis (or plan, beats); identity or look ->
  refs or prompt; a good setup that rendered badly -> the same inputs, a new version.
- **Slice first:** the shortest deliverable take proves the scene before the rest of its takes run.

## 9. Final and finish
- **In:** a picked version for every take of every scene.
- **Work:** the song and dialogue regenerated to the grid; assembly (FilmCraft or ffmpeg) of the picked versions in cut
  order; local upscale (SeedVR2) if wanted.
- **The director's word on the cut:** "This film is finished" on Cut, with a note if they want one, and Undo beside it (`fp gate <p> finish pass --film <fid>`; `--film` may be left out in a world with one film).
- **Audit:** `fp verify <p>` before any handoff claims completeness.
- **Every session end:** `fp board` (writes `production.md`), `fp handoff --note "..."` (writes `HANDOFF_<date>.md`),
  lessons for every correction the same session, memory for canon changes.
