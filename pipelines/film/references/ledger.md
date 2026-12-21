# The production ledger: `projects/<project>/production.json`

One JSON file is the truth for a project. The skill never relies on conversation memory for state: every stage starts
with `fp status` and ends with an `fp` command that records what was made and what the director said. `fp board`
renders the same file as `production.md`; `fp handoff` writes `HANDOFF_<date>.md` from it.

Tool: `python scripts/film_production/fp.py <cmd> <project> ...` (stdlib only; tests in `tests/test_film_production.py`).
Every write bumps `updated` and appends to `log`. Every write (each writing fp command, and a runner's `record_take`)
holds an OS lock on `production.json.lock` from its read to its save, and saves beside then swaps the file whole. A read
(`status`, `verify`, `next`, `affected`, `package` without `--write`, every `list`) takes no lock and leaves the
project folder untouched. Paths are stored relative to the project folder when inside it,
absolute otherwise. Registering an artifact records its sha1 and size so a silently replaced file is detectable
(`fp verify`). A version may be a **directory** (a stills, pre-vis or refs version folder): it records `bytes` = total
size, `files` = file count and `sha1` over the sorted relative file names + each file's size + each file's content sha1
(no mtimes; `Thumbs.db`, `desktop.ini`, `.DS_Store` ignored).

## Versioning rules
- A revision is a new **version folder or file registered in the ledger**, never a renamed copy left beside the
  current one. The ledger's `current` pointer says which version is live.
- Generated files rebuilt from a script are new versions too (`_vNNN` files, `vNNN/` folders); the script and its
  inputs are the source of truth, the render is evidence. A broken artifact is replaced, never kept beside its fix.
- A take is never overwritten: `take_<N>.mp4` + `take_<N>.json`; verdicts attach to the take.
- Never edit or add to a registered file or folder; register the next version instead. The plan is the case that
  bites: stage 2 writes a NEW `scenes/<sid>/plan_vNNN.md` with the approved beats copied in, never the registered
  `beats_vNNN.md` edited in place.
- Material that is not taken forward (concepts, a superseded approach) is retired, not deleted and not judged:
  `fp art <p> <scope> <kind> retire vN --note "<why>"`.
- Existing projects keep their layout; `fp adopt` points the ledger at files where they are.

## Track
`scene.track` is `quick`, `full`, `direct` or `null` (unset = full). `fp plan add` reads the plan's `Track:` line and
sets the scene's track; approving a plan version restores that version's track (but see below); `fp scene <p> track <sid>
quick|full|direct` records the director's switch. Quick is refused when the current plan runs over 15 s, has more than
4 shots, or names more than one place on a `Location:` header line. Quick drops `previs`. Direct drops `stills`,
`previs` and `blockout`: no guide clip, the prompt and the references carry the take. Approving a plan keeps a track
the director switched to himself unless it is quick and the plan does not fit quick.

## Ladder and derived status
Order: `beats -> plan -> stills -> previs (full track) -> blockout -> refs -> prompt -> draft -> final -> finish`. A scene's
`status` is the last rung of the unbroken run of met rungs from `beats` (`setup` when none), never the furthest rung
touched. Scene kinds are met when the current version is approved. `prompt` is met when every **ladder job** has an
approved current prompt; `draft` when every ladder job has a take; `final` when every ladder job has an approved take.
`finish` is a project gate: after every scene is final, `next` asks for `fp gate <p> finish pass --evidence <path>`.

A **ladder job** is a `final` job whose `clip` was cut from the scene's approved blockout (on the direct track: every
final job). Drafts, a final job without a clip and one cut from a blockout later superseded or rejected are off the
ladder: they stay in the ledger, their spend counts, their pending verdicts still surface, they never hold it up.
Re-slice the approved blockout and add new jobs; a job that already has a prompt or takes cannot take a different clip.

`fp next` prints open verdicts first (any pending current version of beats, plan, stills, previs, blockout, shot
board/paint, refs, job prompts, then pending takes; legacy kinds never), then the first unmet rung with the skill or
command to run. It never spends money and never approves.

## The order ruling (2026-12-20)
The ladder is the recommended path, not a wall. Work may be done in any order, and drafts may run loosely.
- `fp art|plan ... add` ahead of the path registers and prints `note: ahead of: <rungs> unmet` (each with the command
  that meets it); the version note and the log record it. `--out-of-order "<the director's words>"` adds his words to
  that record; it is never required, empty words are refused. `fp adopt` and a draft job's prompt record nothing.
- A **job** is `draft` (the default) or `final`. A draft runs with no stage gate; its takes are marked draft, and a take
  counts toward a rung only when its own grade is final. `fp job ... grade <jid> final` (and `add --grade final`) checks the **final gate**: every rung before
  `prompt` met, except that the blockout is judged by the job's own clip (cut from the approved blockout, file
  unchanged). A refusal lists each unmet rung with its command. `--as-is "<the director's words>"` makes it final
  anyway and stores the waiver (`words`, `date`, `unmet`). Grading final promotes the job's draft takes (each gets
  `grade: final` and `promoted: {from, date, by, waiver}`); grading back to draft clears the waiver and keeps the
  takes final. A re-add (upsert) of an existing job changes only the fields given and never re-judges its grade.

## The director's six steps
`fp status` (each scene line), `fp next` (the line's prefix), `production.md` (a `step` column in Scenes) and
`fp handoff` name the step in the director's words, `step N/6 <name>`:

| Rung(s) | Step |
|---|---|
| beats, plan | `step 1/6 premise` |
| stills (and a pending shot board) | `step 2/6 inspiration images` |
| previs, blockout | `step 3/6 pre-vis` |
| refs (and a pending shot paint) | `step 4-5/6 sheets locked` |
| prompt, draft, final (and a pending take) | `step 6/6 seedance prompt` |

A scene's step is that of its first unmet rung (`step 6/6` once all are met). The `next` line reads
`NEXT: step N/6 <name> | <sid> <rung>: ...`; the finish line reads `NEXT: after step 6/6 | (all scenes) finish: ...`;
`NEXT: done: ...` carries no step. Pending verdicts still come first, so `next` can name a later step than the scene's
own (a pending pre-vis while stills are unmet).

## Runner gate
Before `--go`, the runners call `fp.run_gate(job_folder, videos)`. A draft passes ("no stage gate; the take is marked
draft"); a waived final passes, naming the waiver. A final job passes when the final gate holds and, on quick/full, its
clip is the approved blockout's, unchanged, and among the videos `job.json` sends; on direct with no clip check.
Otherwise `--go` stops before any upload with the reason. A dry run prints the same line. `--resume` is not gated. A
job folder no ledger lists passes with a line saying so.

## What a change touches
`fp affected` (the mechanical list), `fp flag` (judged problems) and `fp report` (a reviewer's file on an item): what
each kind means is in `ledger-commands.md`. Neither blocks anything.

## Runner writes
The runners (`pipelines/film/tools/seedance_http.py` fal, `seedance_comfy.py` Replicate) call `fp.record_take` after
a `--go` or `--resume`; the take gets the job's grade and target and its `made_with` snapshot:
- the project is the folder above the job folder that holds `production.json`; the job id is the job folder's name;
- a downloaded take is registered as `take_N.mp4`, pending, `usd` = the run's price estimate, `request_id` = the
  provider's request id (fal) or the ComfyUI prompt id (the node holds the Replicate prediction), a `claude` note with
  the route, the request id and the lint result or the override reason;
- a request the provider failed after submit is registered as `take_N.json`, pending, `usd` unknown, the error in the
  note; once the dashboard shows the charge: `fp take <p> <jid> <N> price --usd X`;
- a request id already registered is not added again (a `--resume` after a registered run);
- a dry run writes nothing; a missing ledger or job is printed ("take not registered"), never raised, so a paid take is
  never lost to a ledger problem.

## Interpretations
- **Adding a version makes it current** (pending), so "current is pending" means "awaiting the director". An explicit
  lower `--v` in `adopt` leaves `current` alone unless adopted as approved.
- **Verify checks each path against its latest registration.** A file registered again as the next version is checked
  against that registration only.
- **Adds are upserts.** Re-running `cast`/`location`/`scene`/`shot`/`job` add (and `shots import`) updates the given
  fields and keeps every artifact, version and take; a job's grade changes only through `fp job ... grade`.
- **Take notes at registration** are by `director` when `--verdict` decides the take, else by `claude`.
- **Handoff time is local**; the ledger itself is UTC.
