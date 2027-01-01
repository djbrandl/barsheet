# The stage ladder: per stage, what goes in, the work, the files that come out, the audit, the fp commands

Order: **setup -> beats -> plan -> inspiration images (stills) -> pre-vis (full track only) -> blockout -> look refs ->
prompt -> take -> final**. These are the tools under the director's six steps (`pipelines/film/overview.md`): storyboard = stages 1-3,
assets = 4-6, shoot = 7-9; idea and script come before the ladder and the cut after it. The numbers here
are ladder positions; `fp status` prints the director's step numbers.
Every stage ends with an `fp` command: what it registers is the version in use, and the next stage follows from it.
`fp next` says where the project stands. Any stage may be worked at any time; what is missing is said, not refused. Nothing below spends money or GPU time
without the director's go for that step. The stage skills own the method; this page owns the order, the hand-offs and the
ledger.

`<p>` is the project (`projects/<p>/`), `<sid>` a scene id (`s01`), `<jid>` a take's id. The folder table and every `fp`
command use paths relative to the project folder, which is how the ledger stores them (fp resolves them there). Every
other command runs from the repo root and spells the path out: `projects/<p>/...`.

## Folder layout (one place per artifact; every revision is a new file or folder)
| Artifact | Where | Written by |
|---|---|---|
| the story and the script, one file per version | `story/story_vNNN.md`, `story/script_vNNN.md` | `pipelines/film/01-premise/story.md` |
| beats list, one file per version | `scenes/<sid>/beats_vNNN.md` | cinematic-director stage 1 |
| Director's Plan, a NEW file per version: the beats copied in, stage 2 sections added; the registered beats file is never edited | `scenes/<sid>/plan_vNNN.md` | cinematic-director stage 2 |
| cast file (heights, colours, legend words) | `cast.json` (project-wide) | setup; read by blender-previs and blender-blockout |
| set files | `scenes/<sid>/set.json` (pre-vis) and the blockout's set file beside it | blender-previs, blender-blockout |
| shot stills, one version folder: the panels and boards (`<shot id>_*.png`), optional `CONTACT_*.jpg`, optional `SHOTLIST.md` | `stills/<sid>/vNNN/` | `scripts/film_production/render_recipes.py`, from the recipes in `recipes/<sid>/` |
| pre-vis version folder | `previs/<sid>/vNNN/` | blender-previs (`previs_run.py --out`) |
| blockout files | `blockout/<sid>/guide_vNNN.mp4`, `guide_env_vNNN.mp4`, `guide_labeled_vNNN.mp4`, `handoff_vNNN.md`, `cutlist_vNNN.json`, `audit_vNNN.json`, `stills_vNNN/`, `contact_vNNN.png`, `blockout_vNNN.blend` | blender-blockout (`blockout_run.py --out blockout/<sid>`) |
| review site (regenerated with the version, never hand-edited) | `previs/<sid>/vNNN/review/`; `blockout/<sid>/review/` (the newest version) | the stage runner, via `scripts/film_production/review_site/build_site.py` |
| the director's review notes (never written by a rebuild; outside what the ledger hashes) | `previs/<sid>/notes_vNNN.json`; `blockout/<sid>/notes_vNNN.json` | the review site's server, `scripts/film_production/review_site/serve.py` |
| the takes' clips | one clip: `jobs/<jid>/`; several clips: `jobs/_slices_<sid>_vNNN/`, then each clip its own `jobs/<jid>/`; always with `jobs.json`, never in the blockout folder | `scripts/blender/slice_jobs.py` |
| refs (look refs), one folder per version | e.g. `refs/<sid>/vNNN/`: `plate_<shot>.png` per shot, one character figure per image, voice clips | a depth-guided picture model of your own (plates), the character-sheet renders, Voicebox |
| a take | `jobs/<jid>/`: `prompt.txt` (v1, then `prompt_vN.txt`), `package.json` (compiled from the ledger: `fp package`), `job.json` (seedance), `take_N.mp4`, `take_N.json` | the prompt stage, `fp package`, the target's runner |
| a picture asked of a provider | `sent/<rNNN>/take_N.json`, one a picture: the paid request; the picture itself goes to `refs/` | `scripts/film_production/picture_send.py` |
| a clip a take follows, or its depth, skeleton or motion | `tracks/<rNNN>_<clip's sha>_<start>_<length>_<kind>.mp4` | the desk, Follow a Clip |
| a version's review | `jobs/<jid>/review_N/` | `scripts/film_production/side_by_side.py` |
| a picture made by hand: its prompt and numbered copies of its references, replaced at each press | `by_hand/<rNNN>/` | `fp ref <p> prepare`, from the desk's press |
| the take log: what changed per version and why it worked or failed (appended, never rewritten) | `takes/log.jsonl` | `scripts/film_production/takes.py` |
| a reviewer's report on a version, video or picture (facts only; registered with `fp report`) | `reviews/<item>_<UTC stamp>.md`, its run log and the facts it lists (`.flags.json`) beside it | `scripts/film_production/review_run.py` |
| a discussion with Claude about one item, kept by the desk | `discussions/<kind>__<item>-<hash>.jsonl`; `project.jsonl` is the general one | the desk (`pipelines/film/references/desk.md`) |
| a paid take started from the desk: the runner's output, the run in progress, and the label and change of a version sent but not yet fetched | `takes/runs/<jid>_take<N>_<stamp>.log`; `going.json` with its kept `going.lock` beside it, and a `going_<run>.json` for each more that goes at the same time; `kept_<jid>_take<N>.json` (goes once the version is fetched) | the desk (`pipelines/film/references/desk.md`) |
| a local render, a review or a voice run started from the desk | `takes/runs/<jid>_local_<stamp>.log`, `review_<stamp>.log`, `<sid>_desk_voice_<stamp>.log`; `review.json`, `voice.json`, each with its kept `.lock` (the run in progress; a local render shares `going.json`) | the desk |
| a spoken line | `audio/voice/<sid>_<lNN>_<UTC stamp>.mp3` | `scripts/film_production/voice_run.py` |
| the brief for music the director makes by hand | `story/song_vNNN.md` | the desk, through `fp art <p> project song add` |
| a shot's board pictures; a scene's placed sound (song, voice, effects) | `boards/<file>`, `audio/<file>` | the desk, through `fp art <shot> board add` and `fp audio add` |
| a world as one archive; the ledger as it was before each removal, with the files the removal deletes | outside the project: `backups/<p>/archives/`, `backups/<p>/removed/` beside `projects/` | `fp archive`; `fp.py` on every removal |
| the ledger and the texts as they were before their names became ids | `backups/<p>/before_names/`, never emptied | `fp names --convert`, once per world |
| a game session's notes; the campaign file as it was, and the copy with the change | `sessions/<nid>/notes.md`; `was_NNN.md`; `campaign_NNN.md` | the desk and a turn, through `fp session` |
| the write locks of the ledger and the take log (kept, never deleted) | `production.json.lock`, `takes/log.jsonl.lock` | `fp.py`, `takes.py` |

The folder's name IS the take's id in the ledger: the runners find the ledger by walking up from that folder and register
the version on the take of that name. One folder holds one take, with its own `job.json` pointing at its clip. Slicing has
two cases: one clip goes straight into `jobs/<jid>/`; several clips go into `jobs/_slices_<sid>_vNNN/` (the scene id
keeps two scenes' `guide_v001` slices apart), and each clip then gets its own `jobs/<jid>/` whose `job.json` points
at it.
