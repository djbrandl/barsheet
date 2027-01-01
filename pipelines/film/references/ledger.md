# The production ledger: `projects/<project>/production.json`

**The words.** Commands and the ledger keep older names. Every sentence, here and in what is printed or shown, uses the new ones:

| In a command or the ledger | In a sentence |
|---|---|
| a `job` (`fp job`, `jobs`, `j1`) | a **take**: "take j1" |
| a `take` (`fp take`, `takes`, `j1/2`) | a **version**, one video of a take: "version 2 of take j1" |
| a `take` of a library picture (`takes`) | a **version** of the picture, one try of it |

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
What is only shown (`affected`, `ready`, the desk's pages) reads a file again only when its size or time of change is not
what it was: the sha1 are kept in this PC's folder for temporary files (`barsheet_seen/`), never in the world, and may be
deleted at any time. What is registered, verified, confirmed or sent is always read.

## World and films
A **world** is the project folder and its one ledger: what films share (cast, places, the look, locks, the reference
library, the song, learnings, money, the world gates such as `method_proof`). A **film** is one script inside it
(`films[]`, ids `fNN` never reused): its own idea (`story`), `script`, scenes (each scene names its `film`), shots,
takes, versions and its `finish` gate. With one film nothing takes `--film`: `project story|script` and `gate finish`
mean the only film. With several, `project story|script`, `gate finish` and `scene add` without `--film` are refused
with the film list; `film:<fid>` is a film's own scope. `status`, `next`, `board`, `handoff`, `affected` and `ready`
take `--film`; without it they cover the world, grouped by film. A scene moves with its shots, takes and versions
(`fp scene set --film`).

## Versioning rules
- A revision is a new **version folder or file registered in the ledger**, never a renamed copy left beside the
  current one. The ledger's `current` pointer says which version is live.
- Generated files rebuilt from a script are new versions too (`_vNNN` files, `vNNN/` folders); the script and its
  inputs are the source of truth, the render is evidence. A broken artifact is replaced, never kept beside its fix.
- A version of a take is never overwritten: `take_<N>.mp4` + `take_<N>.json`; verdicts attach to the version.
- Never edit or add to a registered file or folder; register the next version instead. The plan is the case that
  bites: stage 2 writes a NEW `scenes/<sid>/plan_vNNN.md` with the beats in use copied in, never the registered
  `beats_vNNN.md` edited in place.
- Two exceptions, for the idea (`story`), the `script` and the `song` brief only:
  the current version may be edited in place (`fp art ... amend`; a desk turn never over a version the director kept), and any other
  version may be removed with its file by the director (`fp art ... remove`), or all of them at once (`remove all`).
  A file anything else in the ledger names, itself or by a folder that holds it, is not edited in place, and is kept
  when its version is removed. A removed number is never given again.
- Material that is not taken forward (concepts, a superseded approach) is retired, not deleted and not judged:
  `fp art <p> <scope> <kind> retire vN --note "<why>"`.
- Existing projects keep their layout; `fp adopt` points the ledger at files where they are.

## Track
`scene.track` is `quick`, `full`, `direct` or `null` (unset = full). `fp plan add` reads the plan's `Track:` line and
sets the scene's track, and so does going back to a plan version, unless the director chose the track; `fp scene <p> track <sid> quick|full|direct` records
the director's switch, which holds. A plan that comes into use is checked
(`beats_check`), and a quick one is held against its limits (15 s, 4 shots, one place on a `Location:` header line):
each problem is a `notice:` line, none refuses the plan or the track. Quick drops `previs`. Direct drops `stills`,
`previs` and `blockout`: no guide clip, the prompt and the references carry the take.

## Ladder and derived status
Order: `beats -> plan -> stills -> previs (full track) -> blockout -> refs -> prompt -> draft -> final -> finish`. A scene's
`status` is the last rung of the unbroken run of met rungs from `beats` (`setup` when none), never the furthest rung
touched. A scene kind is met when it has a version in use. `prompt` is met when every shot has a take and every **ladder
take** a prompt; `draft` when every ladder take has a version; `final` when every ladder take has a picked (approved) version.
`finish` is a film's own record: after every scene of the film is final, `next` says the director's press on
Cut is what is left (`fp gate <p> finish pass [--film F] [--evidence "a note"]`; `pending` takes it back).

**The version in use** is the newest one, unless the director went back to another (`fp review ... use`). It waits for
nobody. `keep` marks a version they like: optional, never asked for, never counted, and a desk turn does not write over
a kept one. Several versions may be kept.

The **ladder takes** are the ones that carry the scene's shots: per shot the newest take (order of adding) that holds it
and has a picked version, else the newest that holds it; the grade counts for nothing. The film's picture is laid by the
same rule, shot by shot, by one function (`lay` in `core/cut.py`): Cut, the edit list, the timeline and the strip read it. A version's
file holds its shots one after the other, so a shot starts in it after the lengths of those before it, as the version keeps
them (`made_with.shots`: the clock's order and the lengths when it was made), else as the take's shots stand. A take newer
than the carrier with no picked version is an **open replacement**: it stands with the live takes ("replaces sh020 once a version
of it is final") and takes nothing back by itself. Any other take whose shots all have another carrier is history: it
stays in the ledger, its spend counts, its versions can still be picked, it never holds the scene up. A take that already has a prompt or versions
cannot take a different clip: add a new take.

`fp next` prints the versions to pick first, then goes film by film: the story and script while no scene has beats, a first
scene, the first unmet rung with the skill or command to run, the film's finish. Same-failure notices follow on their
own `notice:` lines. It never spends money and never picks.

## No approvals (2026-12-20, 2026-12-22)
The ladder is the recommended path, not a wall. Work may be done in any order, and nothing waits for an approval.
- A **take** is `draft` (the default) or `final`: a label for what its videos are meant for, `fp job ... grade <jid>
  draft|final`. No check, refusal or price reads it. Changing an existing take's grade is the director's (refused on the desk panel). A re-add (upsert) of a
  take changes only the fields given, never its grade. A version keeps the grade it was run at; a picked draft version counts
  like any other.
- What is missing before a final, or changed since it last ran, is listed (`fp sends`, `fp ready`, the runner's line,
  beside the desk's button) and stops nothing. What stops a final is a run that could not be what it says: see The
  runner check.
- An older ledger's `waiver` on a take, `rejected` and `superseded` verdicts and promotions stay as they are recorded
  and are shown in `fp status`; nothing asks for them now. A `rejected` version that is still the newest is in use, and
  a final's notices say so.

## The six steps
Idea, Script, Storyboard, Assets, Shoot, Cut: the recommended path, never a wall (any step may be worked at any
time). `fp status` (each film and scene line), `fp next` (the
line's prefix), `production.md` (the `step` column in Scenes) and `fp handoff` name it `step N/6 <name>` (`fp.STEPS`, from the one table in `core/kinds.py`):

| Kind(s) or rung(s) | Step |
|---|---|
| a film's `story` (and the world's song) | `step 1/6 idea` |
| a film's `script` | `step 2/6 script` |
| beats, plan, stills | `step 3/6 storyboard` |
| previs, blockout, refs | `step 4/6 assets` |
| prompt, draft, final (a version to pick) | `step 5/6 shoot` |
| finish | `step 6/6 cut` |

Idea and script are not rungs and never hold a scene. A scene's step is that of its first unmet rung (`step 6/6 cut`
once all are met). A film's step (`fp.film_step`) is the step of its next work, the one `fp next --film` names
(`fp.next_work`; `step 6/6 cut` once it is done): the film line and the next line have one source. The `next` line reads
`NEXT: step N/6 <name> | <where> <rung>: ...`, the finish line `NEXT: step 6/6 cut | (all scenes) finish: ...`;
`NEXT: done: ...` carries no step. Versions to pick come first, so `next` can name a later step than the scene's
own.

The world and each film hold `background`: free text, the director's backstory and context, at most 12000
characters, absent reads as empty (`fp project set --background`, `fp film set <fid> --background`, read with `fp background`).
Nothing gates on it.

## Asset state and locks
Each cast member, place, library entry and lock has `state` `draft | tested | locked` (absent reads as draft) and a
`state_log`. `tested` needs `--evidence` (what was run: a version `jid/n`, or words). Anyone sets draft or tested;
setting `locked` and leaving it are the director's (refused on the desk panel). While locked, a file field (the pictures
in use of a character or a place, a character's `voice`, a library entry's file) does not change and the entry is not removed: "<name> is
locked. Unlock it first."; about, tags and notes stay editable. A **lock** is verbatim text as an asset: kinds `lens`
(the world's, no owner), `light` (a place), `voice` and `behaviour` (a cast member), `other` (owner optional); a changed
text keeps the old one in `history`; a locked lock neither changes nor goes. `fp.locks_for_job` lists the locks a take
answers to (owned by a cast member or place of its shots, plus lens locks) and whether its current prompt holds each
lock's words (whitespace collapsed, case kept); a locked lock whose words are absent is a **notice** in `fp package`,
`fp ready` and the desk's run section, never a gate.

## Wanted assets, readiness, symptoms
- A library entry may be **wanted** before its file (`fp ref want`): neither a version in use nor a file, with `route` (`krea2`,
  `nano-banana-3-plan`, `nano-banana-3`, `seedream-5.5`, `blender`, `elevenlabs`, `by-hand`, `other`), `prompt`, later `surface` and `uses`. `fp ref fill`
  registers the file: the director's own, or, when `fp ref prepare` laid it out, a version. `fp verify` skips it; no take sends it (adding it to a take or a chain is refused
  until filled) and it stays draft: tested or locked is refused ("rNNN has no file yet. Fill it first.") until filled.
  `route.stills` is a picture model (`core/stills.py`); a paid one and one on the director's Google plan (`nano-banana-3-plan`) are sent by `picture_send.py`. `nano-banana-3` is made by hand in
  Google's own app: barsheet keeps the prompt and the references to attach and takes the file back with `fill`.
- **A picture that is ordered is a run**, and what comes back are its versions (`takes`), numbered, one in use (`take`). One made alone is used at once; of several
  the director chooses. Choosing another moves that number and copies nothing; an own file that another takes the place of stays as a version. Undo of
  an older change that later ones stand on names the newest of them, which goes first (`core/shelf_undo.py`).
- **A Krea 2 prompt has nine fields** (`krea_prompt.py`): `prompt_fields` beside the `prompt` they join to, which is what is sent.
- **What made a picture** is `made_with` on the version, written by the run that made it (`still_run.py`, started by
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
  take a source picture off, and a scene's wardrobe for it (`fp continuity`) follows the same rule. It may mark a design, add a source picture and
  fill what is empty. The director may do all of it. Source pictures are optional: a picture is made from the description, by any
  route, and they go along when there are any. A take or shot that uses one with no picture of any kind gets a notice. Refused to everyone: source pictures with no name, one that is not a picture in the library, and removing a
  library entry that is a design's source picture. The rules: `real_designs.py`.
- **Readiness** (`fp ready`, `fp.readiness`) is a read: per shot in story order, its needs (cast sheet, the place's
  plate, each spoken line timed inside the shot with its speaker's voice and its sound, the guide rungs of the track,
  stills, the carried-on version of an H3 context or chain take, wanted entries of the scene or of its cast and place, the
  prompt with its lock and same-failure notices), whether its take can run, the
  earliest missing need in step order and the assets that exist but are not locked. The `run` block is the
  runner check's own judgement (`fp.send_facts`, shared with `run_gate`): `unmet` holds what would stop the run, `notices` what is missing or changed and stops nothing.
  Locks are optional needs (`optional: true`): each cast member's behaviour lock, the voice lock of one who speaks in
  the shot, the place's light lock, the lens lock. An absent one is listed last as `none    <its fixed words> (optional)`, never
  counts as missing and is never the earliest; one that exists shows its state in place, and a locked one absent from
  the prompt is a notice. A speaker with no voice is missing (the voice, not its lock). It blocks nothing.
- **Symptoms** (`fp.SYMPTOMS`, `fp symptoms`): a rejected version may carry `symptoms` (`--symptom K`, only with a
  rejection). `fp.take_route` sends each to its step and the thing it points at (the cast member, place or lock of the
  take's shots; for staging, camera and missing the scene's current blockout, or the take's prompt on the direct
  track; for pacing the plan and beats; the prompt), else the table's words. The table agrees with the Fix ladder in
  `rules.md`. Symptoms belong to the version's current rejection: a new rejection replaces them, any other verdict
  clears them. Two rejected versions of one take since its most recent approved version sharing a symptom put "Same
  failure twice on <take> (<label>): change one thing before another version, or step up one rung." in `fp status`,
  `fp next`, `fp package`, `fp ready` and the version's rejection; an approved version clears it.

## Frames of a shot's clip
- A shot may have come from a clip: it says so itself (`from_clip`), or its scene was laid out from one in 3D Blockout (`blockout3d/<sid>/clip.json`,
  which goes first). `core/clip_origin.py` answers for both, to the ledger and to the desk.
- `fp shot <p> <sid> frame <shot> [--at S]` pulls one frame of the shot's stretch of its clip into the library: `--at` is a second of the
  scene's clock inside the shot, set onto the stretch in proportion; without it, the shot's middle. `fp shots <p> <sid> frames` pulls the middle of
  every shot that came from a clip and has none yet, as one save, and says for each shot what came of it. The file is the clip's own picture at its
  own size, in `refs/frames/`; the same shot at the same second of the clip is the entry that is there.
- The entry holds `frame`: `{"clip": "rNNN", "t": <second of the clip>, "shot": "<shot id>"}`.
- **The frames a shot has** (`frames.of_shots`, for every reader): the pictures whose `frame` names the shot, is of the clip the shot comes from now, and lies inside the stretch it has now.
  So a shot laid out anew onto another stretch has its old frame no more, and a shot from no clip has none, whatever a removed shot of the same id had. Such a picture stays in the library and
  on the takes that send it, like any other; its brief then no longer says which shot it is of.
- **The role `framing`**: a picture that gives a shot's framing and poses; nothing of its look is taken. Any picture of the library may be sent so, a
  storyboard panel too, with no time. Only a model that says `takes_framing` (`core/paid_model.py`; HappyWan) takes it: there it is a picture like the
  others, numbered in the order sent and counted against the model's most. For any other, `fp package` says to remove it.
  Sent so, it shows nobody, no place, no prop and no style, whoever the library says is in it: their own sheets and plates are still sent, and named while they are missing (`casting.shows`).
- A take of such a model sends the frames of its shots, behind its other pictures, in the order of its shots, then of their seconds: a new take starts with them, whatever `--pictures` names of
  the cast and places, `ref <jid> fill` adds those it does not send, and one removed by hand stays out (`without`: `frame:rNNN`). A frame pulled later joins no take by itself, since a prompt
  that is written does not name it: the command names the takes that can send it. With `--take` it is attached to that take, and one the take sends in another role is turned to this one. The take's brief says of each which shot it is of, while that shot has it.

## The runner check
Before `--go`, the runners call `fp.run_gate(job_folder)`. It asks for no approval and does not read the grade. A run
does not start when it cannot be made: no prompt or an empty one, a file the take sends that is gone, a `job.json` that
does not parse, a package that no longer matches the take. Then `--go` stops before any upload with the reason. The desk
writes a generated package again before it checks a run, so it never stops there. Everything else is a notice on the same
line: a rung with no version, no guide clip or one cut from another blockout, a prompt file edited after it was saved,
what a `job.json` written by hand leaves out (it is never rewritten), and a reference, length, target or setting that
changed since the last version (or since the prompt was written). A dry run prints the same line. `--resume` is not checked.
A take's folder no ledger lists passes with a line saying so.

## What a change touches
`fp affected` (the mechanical list), `fp flag` (judged problems) and `fp report` (a reviewer's file on an item): what
each kind means is in `ledger-commands.md`. Neither blocks anything.

## Runner writes
The runners (`pipelines/film/tools/seedance_http.py` fal, `seedance_comfy.py` Replicate) call `fp.record_take` after
a `--go` or `--resume`; the version gets its grade, target and `made_with`:
- `seedance_http.py` writes what it sends into `take_N.json` (`sent`), beside the request id. Whoever registers the version
  (the runner, the desk, `fp take add`), whenever, reads that and the request id; the take may have changed since. While the
  ledger does not read, the record keeps the bare facts and they are told at registration. Without that record (a
  video added by hand) a paid version's `made_with` is `null`;
- `seedance_comfy.py` is held to the same: private copies, the record first, `--not-made N`, `--resume <id>`. The node asks
  Replicate and keeps Replicate's id, so the record holds ComfyUI's own (`comfy_prompt_id`, given before the job is queued,
  also under `asked`): only that runner fetches it, from ComfyUI (`/history`, `/view`), and ComfyUI forgets it when it restarts.
  `--resume` then opens the request again: `--not-made N`, or `fp take <p> <jid> add <file> --asked N --request-id <Replicate's id>`;
- `take_N.json` has one reader and writer, `scripts/film_production/core/requests_store.py`, for the runner, `fp` and the desk;
  its `STEPS` table says which step may follow which, and any other raises. It works while the ledger does not read;
- `take_N.json` is written before the request goes out (`asked`: what, price, time) and gets the id after. A refusal removes
  it. With no id it is open: it may have been charged, it counts as spent, and `--go` waits for `--not-made N`. A record
  that cannot be read is open too (`--not-made N` sets a damaged one aside as `take_N.json.set-aside`), unless the ledger
  has its version. What another world sent is not open.
  While `takes/runs/opened_from.json` does not read, whose an unsettled request is cannot be told: it is open, and says why;
- `jobs/<jid>/send.lock` is held while a run waits for its answer: nothing closes that request meanwhile. `requests.lock` is
  held for the moment of one write;
- a record that cannot be opened at this moment is not registered past: the line says so, and the version is registered when
  it opens. A damaged one is registered, with a note that what it was made with is not known;
- `--resume <id>` reads the route from that record, not from the take. An id no record holds is that of the open request;
  with several open, `--take N` says which. `fp take <p> <jid> add <file> --request-id ID` (`--asked N`) closes it too;
- a provider's key goes only to that provider's own host over https, whatever address a record names, and follows no redirect;
- `--go --confirmed '{"usd", "mark"}'` (the desk always passes it; the mark is `fp.run_mark`, the one the page was shown)
  sends what is marked at that price or nothing. What is checked, priced and uploaded is a private copy taken at the start, in the
  dry run too. WaveSpeed's own quote is printed and not held to the confirmed price: that is the price computed here;
- the project is the folder above the take's folder that holds `production.json`; the take's id is that folder's name;
- a downloaded version is registered as `take_N.mp4`, waiting to be picked, `usd` = the run's price estimate, `request_id` = the
  provider's request id (fal) or the ComfyUI prompt id (the node holds the Replicate prediction), a `claude` note with
  the route, the request id and the lint result or the override reason;
- a request the provider failed after submit is registered as `take_N.json`, a failed run and no version to pick, `usd` unknown, the error in the
  note; once the dashboard shows the charge: `fp take <p> <jid> <N> price --usd X`;
- a request id already registered is not added again (a `--resume` after a registered run);
- a dry run writes nothing; a missing ledger or take is printed ("version not registered"), never raised, so a paid version is
  never lost to a ledger problem.

## Interpretations
- **Adding a version makes it the one in use** (`current`). Its stored verdict `pending` means no mark; `approved` means
  kept. An explicit lower `--v` in `adopt` leaves `current` alone unless adopted as approved.
- **Verify checks each path against its latest registration.** A file registered again as the next version is checked
  against that registration only.
- **Adds are upserts.** Re-running `cast`/`location`/`scene`/`shot`/`job` add (and `shots import`) updates the given
  fields and keeps every artifact and version; a take's grade changes only through `fp job ... grade`.
- **A version's notes at registration** are by `director` when `--verdict` decides the version, else by `claude`.
- **Handoff time is local**; the ledger itself is UTC.
