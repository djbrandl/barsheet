# Seedance prompt: workflow, first paid take, outputs

## Workflow
**Written from:** the blockout in use and the take's clip cut from it (`fp status` shows both). With no guide clip the
prompt is written from the plan and the references, and the runner sends no video.

1. Read the hand-off sheet and `fp status`. Confirm the refs and which label each takes (images in slot order,
   then the video, then audio).
2. Write the five sections in order from `pipelines/film/06-seedance/references/framework.md`. Work from the sheet table above, not from memory of
   the scene.
3. Lint: `python scripts/film_production/prompt_lint.py projects/<p>/jobs/<jid>/prompt.txt --images N --videos N --audios N --duration S`
   `--sheet <handoff_vNNN.md> --shots sh050,sh060,...` adds the conceit check (each tagged shot's move stated in Action).
   The runners run it on their own when `job.json` carries `"handoff": "blockout/<sid>/handoff_vNNN.md"` (relative to
   the project folder) and `jobs.json` sits in the job folder or beside the clip; put the `handoff` key in every new job.json. A sheet with a
   Conceit table that cannot be matched to the clip's shots fails the lint: it is never read as nothing to check.
   Fix genuine prompt defects; if a lint check false-fires on legitimate wording (e.g., a valid colour/material
   descriptor), leave the prompt as it is: the finding is a notice beside the desk's Start and refuses nothing. Lint
   names the line of each failure, and lists the director's prompt laws it breaks as notices (they refuse nothing). It
   checks form; it cannot see whether each Action line is something the blockout shows—read that against the contact sheet.
4. Build `projects/<p>/jobs/<jid>/job.json`. Dry-run the route's runner for the price line:
   `python pipelines/film/tools/seedance_http.py projects/<p>/jobs/<jid>` for fal (with a key, the dry run also uploads the refs
   to fal's CDN, free and reused by `--go`) or `python pipelines/film/tools/seedance_comfy.py projects/<p>/jobs/<jid>` for
   Replicate. Both print the lint result too.
5. Hand over the output contract. The paid run is the director's press on the price.

**The lint is read before the spend.** On the desk its findings stand first in the list beside Start, and the director's
press goes on past them. A runner started by hand refuses `--go` on them, before any upload, unless it is given
`--lint-override "<reason>"` (the director's word; the desk gives its own press as the reason). The reason is written into
`projects/<p>/jobs/<jid>/take_N.json` (`prompt_lint.override`). The dry run always prints the result.

## Verify on the first paid take
Bare labels (`image_1`) are proven on ByteDance's own node only. The first fal take confirms them; if fal ignores them,
add the bracket form as a second binding in the definitions block, in the entry's parentheses
(`- `image_1` ([Image1]) — Name: ...`), never anywhere else. The lint accepts it there and nowhere else.

## Output contract
1. `projects/<p>/jobs/<jid>/prompt.txt` (a desk turn writes no file: `fp art <p> <jid> prompt add -` with the words as the call's `text`), with the word count (record only) and the lint result.
2. The take's inputs. **fal:** `prompt`, `task` "reference", `image_urls`, `video_urls`, `audio_urls`, `resolution`,
   `duration`, `aspect_ratio`, `generate_audio`. **Replicate:** `reference_images`, `reference_videos`,
   `reference_audios`, `duration`, `resolution`, `aspect_ratio`, `generate_audio`, `seed`. In `job.json` these are the
   `inputs` block.
3. The price line from the runner's dry run.
4. Anything the prompt asked for that the blockout does not show, so the director can fix the blockout first.
