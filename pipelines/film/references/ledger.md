# The production ledger: `projects/<project>/production.json`

One JSON file is the truth for a project (a **world**). The skill never relies on conversation memory for state: every stage starts
with `fp status` and ends with an `fp` command that records what was made and what the director said. `fp board`
renders the same file as `production.md`; `fp handoff` writes `HANDOFF_<date>.md` from it.

Tool: `python scripts/film_production/fp.py <cmd> <project> ...` (stdlib only; tests in `tests/test_film_production.py`).
Every write bumps `updated` and appends to `log`. Every write (each writing fp command, and a runner's `record_take`)
holds an OS lock on `production.json.lock` from its read to its save, and saves beside then swaps the file whole. A read
(`status`, `verify`, `next`, `affected`, `ready`, `symptoms`, `package` without `--write`, every `list`) takes no
lock and leaves the
project folder untouched. Paths are stored relative to the project folder when inside it,
absolute otherwise. Registering an artifact records its sha1 and size so a silently replaced file is detectable
(`fp verify`). A version may be a **directory** (a stills, pre-vis or refs version folder): it records `bytes` = total
size, `files` = file count and `sha1` over the sorted relative file names + each file's size + each file's content sha1
(no mtimes; `Thumbs.db`, `desktop.ini`, `.DS_Store` ignored).

## World and films
A **world** is the project folder and its one ledger: what films share (cast, places, the look, locks, the reference
library, the song, learnings, money, the world gates such as `method_proof`). A **film** is one script inside it
(`films[]`, ids `fNN` never reused): its own idea (`story`), `script`, scenes (each scene names its `film`), shots,
jobs, takes and its `finish` gate. With one film nothing takes `--film`: `project story|script` and `gate finish`
mean the only film. With several, `project story|script`, `gate finish` and `scene add` without `--film` are refused
with the film list; `film:<fid>` is a film's own scope. `status`, `next`, `board`, `handoff`, `affected` and `ready`
take `--film`; without it they cover the world, grouped by film. A scene moves with its shots, jobs and takes
(`fp scene set --film`).

## Versioning rules
- A revision is a new **version folder or file registered in the ledger**, never a renamed copy left beside the
  current one. The ledger's `current` pointer says which version is live.
- Generated files rebuilt from a script are new versions too (`_vNNN` files, `vNNN/` folders); the script and its
  inputs are the source of truth, the render is evidence. A broken artifact is replaced, never kept beside its fix.
- A take is never overwritten: `take_<N>.mp4` + `take_<N>.json`; verdicts attach to the take.
- Never edit or add to a registered file or folder; register the next version instead. The plan is the case that
  bites: stage 2 writes a NEW `scenes/<sid>/plan_vNNN.md` with the approved beats copied in, never the registered
  `beats_vNNN.md` edited in place.
- Two exceptions, for the idea (`story`), the `script` and the `song` brief only, whose approvals run no gate:
  the current version may be edited in place (`fp art ... amend`; a desk turn only while it is pending), and any other
  version may be removed with its file by the director (`fp art ... remove`), or all of them at once (`remove all`).
  A file anything else in the ledger names, itself or by a folder that holds it, is not edited in place, and is kept
  when its version is removed. A removed number is never given again.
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
`finish` is a film's gate: after every scene of the film is final, `next` asks for `fp gate <p> finish pass
[--film F] --evidence <path>`.

A **ladder job** is a `final` job whose `clip` was cut from the scene's approved blockout (on the direct track: every
final job). Drafts, a final job without a clip and one cut from a blockout later superseded or rejected are off the
ladder: they stay in the ledger, their spend counts, their pending verdicts still surface, they never hold it up.
Re-slice the approved blockout and add new jobs; a job that already has a prompt or takes cannot take a different clip.

`fp next` prints open verdicts first (the films' pending story and script, the world's song (left out with `--film`), then any pending current
version of beats, plan, stills, previs, blockout, shot board/paint, refs, job prompts, then pending takes; legacy kinds
never), then film by film: the story and script while no scene has approved beats, a first scene, the first unmet rung
with the skill or command to run, the film's finish. Same-failure notices follow on their own `notice:` lines. It never
spends money and never approves.

## The order ruling (2026-12-20)
The ladder is the recommended path, not a wall. Work may be done in any order, and drafts may run loosely.
- `fp art|plan ... add` ahead of the path registers and prints `note: ahead of: <rungs> unmet` (each with the command
  that meets it); the version note and the log record it. `--out-of-order "<the director's words>"` adds his words to
  that record; it is never required, empty words are refused. `fp adopt` and a draft job's prompt record nothing.
- A **job** is `draft` (the default) or `final`. A draft runs with no stage gate; its takes are marked draft, and a take
  counts toward a rung only when its own grade is final. `fp job ... grade <jid> final` (and `add --grade final`) checks the **final gate**: every rung before
  `prompt` met, except that the blockout is judged by the job's own clip (cut from the approved blockout, file
  unchanged). A refusal lists each unmet rung with its command. `--as-is "<the director's words>"` makes it final
  anyway and stores the waiver (`words`, `date`, `unmet`). A waiver covers only the rungs it names; `blockout` in it
  covers the clip checks. Grading final promotes the job's draft takes made with what the job sends now (each gets
  `grade: final` and `promoted: {from, date, by, waiver}`): a take whose `made_with` snapshot differs from the compile
  (prompt version and sha1, refs, guide, length, segments, as `fp affected` compares) or that has none stays a draft,
  and the output names each one on a `take N stays a draft: <why>` line. Grading back to draft clears the waiver and
  keeps the takes final. Changing an existing job's grade either way is the director's (refused on the desk panel). A
  re-add (upsert) of an existing job changes only the fields given and never re-judges or changes its grade.

## The seven steps
Idea, Script, Storyboard, Assets, Shots, Pick, Cut: the recommended path, never a wall (any step may be worked at any
time; a draft runs on whatever exists; no gate is added). `fp status` (each film and scene line), `fp next` (the
line's prefix), `production.md` (the `step` column in Scenes) and `fp handoff` name it `step N/7 <name>` (`fp.STEPS`):

| Kind(s) or rung(s) | Step |
|---|---|
| a film's `story` (and the world's song) | `step 1/7 idea` |
| a film's `script` | `step 2/7 script` |
| beats, plan, stills (and a pending shot board) | `step 3/7 storyboard` |
| previs, blockout, refs (and a pending shot paint) | `step 4/7 assets` |
| prompt, draft | `step 5/7 shots` |
| final (and a pending take) | `step 6/7 pick` |
| finish | `step 7/7 cut` |

Idea and script are not rungs and never hold a scene. A scene's step is that of its first unmet rung (`step 7/7 cut`
once all are met). A film's step (`fp.film_step`) is the step of its next work, the one `fp next --film` names
(`fp.next_work`; `step 7/7 cut` once it is done): the film line and the next line have one source. The `next` line reads
`NEXT: step N/7 <name> | <where> <rung>: ...`, the finish line `NEXT: step 7/7 cut | (all scenes) finish: ...`;
`NEXT: done: ...` carries no step. Pending verdicts still come first, so `next` can name a later step than the scene's
own.

The world and each film hold `background`: free text, the director's backstory and context, at most 12000
characters, absent reads as empty (`fp project set --background`, `fp film set <fid> --background`, read with `fp background`).
Nothing gates on it.

## Asset state and locks
Each cast member, place, library entry and lock has `state` `draft | tested | locked` (absent reads as draft) and a
`state_log`. `tested` needs `--evidence` (what was run: a take `jid/n`, or words). Anyone sets draft or tested;
setting `locked` and leaving it are the director's (refused on the desk panel). While locked, a file field (a cast
`sheet` or `voice`, a place's `plate`, a library entry's file) does not change and the entry is not removed: "<name> is
locked. Unlock it first."; about, tags and notes stay editable. A **lock** is verbatim text as an asset: kinds `lens`
(the world's, no owner), `light` (a place), `voice` and `behaviour` (a cast member), `other` (owner optional); a changed
text keeps the old one in `history`; a locked lock neither changes nor goes. `fp.locks_for_job` lists the locks a job
answers to (owned by a cast member or place of its shots, plus lens locks) and whether its current prompt holds each
lock's words (whitespace collapsed, case kept); a locked lock whose words are absent is a **notice** in `fp package`,
`fp ready` and the desk's run section, never a gate.

## Wanted assets, readiness, symptoms
- A library entry may be **wanted** before its file (`fp ref want`): `wanted: true`, no path, with `route` (`krea2`,
  `nano-banana-3`, `blender`, `elevenlabs`, `by-hand`, `other`), `prompt`, later `surface` and `uses`. `fp ref fill`
  registers the file and clears `wanted`. `fp verify` skips it; no job sends it (adding it to a job or a chain is refused
  until filled) and it stays draft: tested or locked is refused ("rNNN has no file yet. Fill it first.") until filled.
  `route.stills` is `krea2` or `nano-banana-3` (`fp.STILLS_ROUTES`); Nano Banana 3 is made by hand in
  Google's own app: barsheet keeps the prompt and the references to attach and takes the file back with `fill`.
- **A Krea 2 prompt has nine fields** (`krea_prompt.py`): `prompt_fields` beside the `prompt` they join to, which is what is sent.
- **What made a picture** is `made_with` on its library entry, written by the run that made it (`still_run.py`, started by
  the director), or by `fill` from what `fp ref prepare` laid out for a picture made by hand; one registered as a file has none. `fp ref another` and `fp ref same-look` read it. A wanted
  picture's recipe comes from `looks.resolve`: its own `look`, else the recipe of the picture it is `like` when that was
  recorded, else its film's `look`, else the world's, else the Krea guide's settings.
- A **cast member or place with no picture yet** wants its sheet or plate: the ledger holds no second entry for it. A
  place needs words (`about`) or its plate; without the plate, or when its file is gone, it cannot be made tested or
  locked ("The place <name> cannot be tested without its plate picture."); one that is already keeps its state. A path whose file
  is gone is no picture. `fp cast|location fill` gives the missing one and never replaces one that is there. Readiness
  counts the picture as missing for each shot that names it.
- A cast member, place or library entry may belong to a **real, named game, product or world**: `real` (the name) and
  `real_refs` (its source pictures, library ids), set with `--real` and `--real-refs` (`""` clears; clearing the name
  clears the pictures). On such a design a desk turn never replaces a description, height, sheet, plate, LoRA or prompt
  that is there, nor a source picture's own description; it writes and removes no lock of it, does not remove it, change the mark or
  take a source picture off, and a scene's wardrobe for it (`fp continuity`) follows the same rule. It may add a source picture, and with one named fill what is empty and mark a design that
  has words or a picture. The director may do all of it. A job or shot that uses one with no source picture gets a
  notice. Refused to everyone: source pictures with no name, one that is not a picture in the library, and removing a
  library entry that is a design's source picture. The rules: `real_designs.py`.
- **Readiness** (`fp ready`, `fp.readiness`) is a read: per shot in story order, its needs (cast sheet, the place's
  plate, each spoken line timed inside the shot with its speaker's voice and its sound, the guide rungs of the track,
  stills, the carried-on take of an H3 context or chain job, wanted entries of the scene or of its cast and place, the
  prompt with its lock and same-failure notices), whether it is ready for a draft (in a job with a prompt) and for a
  final, the earliest missing need in step order and the assets that exist but are not locked. The final block is the
  runner gate's own judgement of the job run as a final (`fp.final_judgement`, shared with `run_gate`), less what only
  a runner knows (the videos `job.json` sends): rungs unmet and not waived, the clip, every send-facts problem (a
  prompt not approved among them) as `unmet`; a waiver shows as `waived: true` with its rungs in `waived_unmet`. For a
  draft job it says what a final of the job would still need.
  Locks are optional needs (`optional: true`): each cast member's behaviour lock, the voice lock of one who speaks in
  the shot, the place's light lock, the lens lock. An absent one is listed last as `none    <lock> (optional)`, never
  counts as missing and is never the earliest; one that exists shows its state in place, and a locked one absent from
  the prompt is a notice. A speaker with no voice is missing (the voice, not its lock). It blocks nothing.
- **Symptoms** (`fp.SYMPTOMS`, `fp symptoms`): a rejected take may carry `symptoms` (`--symptom K`, only with a
  rejection). `fp.take_route` sends each to its step and the thing it points at (the cast member, place or lock of the
  job's shots; for staging, camera and missing the scene's current blockout, or the job's prompt on the direct
  track; for pacing the plan and beats; the prompt), else the table's words. The table agrees with the Fix ladder in
  `rules.md`. Symptoms belong to the take's current rejection: a new rejection replaces them, any other verdict
  clears them. Two rejected takes of one job since its most recent approved take sharing a symptom put "Same
  failure twice on <job> (<label>): change one thing before another take, or step up one rung." in `fp status`,
  `fp next`, `fp package`, `fp ready` and the take's rejection; an approved take clears it.

## Runner gate
Before `--go`, the runners call `fp.run_gate(job_folder, videos)`. A draft passes ("no stage gate; the take is marked
draft"). A final job passes when the final gate holds (a waiver covers the rungs it names, and passes naming it) and,
on quick/full unless the waiver names blockout, its clip is the approved blockout's, unchanged, and among the videos `job.json` sends (a Seedance job.json that sends no
video does not send it: refused; an H3 job's guide goes through its package); on direct with no clip check.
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
