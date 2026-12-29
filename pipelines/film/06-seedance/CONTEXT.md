# Shoot, Cut: Seedance prompt, take, finish

The prompt is written from the blockout hand-off sheet and the locked sheets, in one grammar. Every paid run needs my go for that spend, after I have seen the prompt and the price line.

| Doing | Load | Then, only when needed |
|---|---|---|
| Any of it | `pipelines/film/06-seedance/stage.md` (ledger side, runners) | |
| Write the prompt | `pipelines/film/references/craft/performance-direction.md`, `pipelines/film/06-seedance/prompt.md` (a take with no guide clip: its last section), `pipelines/film/06-seedance/prompt-from-sheet.md`, `pipelines/film/06-seedance/prompt-workflow.md` | `pipelines/film/06-seedance/references/framework.md` (Subject, Action, Camera); `pipelines/film/06-seedance/references/framework-constraints.md`; `pipelines/film/06-seedance/references/framework-handoff.md` (sheet layout, skeleton) |
| Voices, sound, singing | `pipelines/film/06-seedance/references/audio-voice.md` | |
| Limits, price, a take that fails | `pipelines/film/06-seedance/references/replicate.md` | |

- **Check:** `scripts/film_production/prompt_lint.py` checks the prompt before money is spent. On the desk its findings stand first beside Start and refuse nothing: my press goes on past them. By hand the runner wants `--lint-override "<my words>"`. The prompt is never bent to fit the lint.
- **Runners (dry run by default; `--go` is paid):** `python pipelines/film/tools/seedance_http.py <job folder>` (fal) or `python pipelines/film/tools/seedance_comfy.py <job folder>` (Replicate, through a ComfyUI node of your own; optional). Every `job.json` names its `route`. Never open the key files beside the runners.
- **Out:** `jobs/<jid>/prompt.txt`, `job.json`, `take_N.mp4`; the runner registers the version.
- **Finish:** I press "This film is finished" on Cut (`fp gate <project> finish pass`), then `fp verify`. No final or assembly without my go.
- **Craft:** `pipelines/film/references/craft/CONTEXT.md`, this step's rows.
- **Do NOT load:** `pipelines/film/06-seedance/references/example-haunted-subway.md` (7.8k tokens; its premise and untimed phases are the anti-pattern now; open it only for label bindings and fences); blockout files other than the hand-off sheet.
