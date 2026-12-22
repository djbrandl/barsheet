# The desk: the director's app

A local browser app over the film pipeline. An agent fills in the world's data model in conversation; the director can change every field of it by hand through forms; the desk runs the model against the tools only on the director's own press. It keeps nothing of its own except the discussions. Reshaped 2026-12-21: a world holds films, a film is walked in seven steps, and the pages are those steps.

## Start

- The director: `start.bat` in the platform's folder (any Python 3.11 or later; local rendering needs `comfy_home` set in `barsheet.local.json`). It opens `http://127.0.0.1:8770/`; closing its window stops the desk, never a run that is going.
- A Claude session: the preview named `barsheet` in `.claude/launch.json`. It runs with the live tools: never press a check or a start there.
- To exercise runs: `python tests/scratch_desk.py --port <n>`. It serves these page files over a throwaway world with two films, wired to stand-in tools; nothing real can be started from it, and it never touches `projects/` or the platform inbox.
- Tests: `tests/test_film_desk.py`, `test_film_desk_runs.py`, `test_fp_mcp.py`, `test_film_production.py`, `test_takes.py`, `test_targets.py`, `test_h3_run.py`, `test_review_run.py`, `test_voice_run.py`, `test_learnings.py`. `tests/probe_desk_turn.py` is run by hand: it tries a real Claude turn against the turn's limits, on decoys.

## Pages

A **world** is one project folder and one ledger: cast, places, look, locks, library, song, learnings, money. A **film** is one script inside it: idea, script, scenes, shots, takes, cut. The top bar holds the world menu, the film menu ("All films", "New film"), the steps, the spend and what each tool is wired to. A slim strip of the film stays under it on every step.

The steps are the navigation, in the order a film is usually made. The order is a recommendation, never a wall: any step opens at any time, and a draft runs on whatever exists. Each step shows its state for this film (done, current, none yet, or how many things wait on the director).

| Page | Shows | The director's writes |
|---|---|---|
| World | the films with their step, length and spend; the world's out-of-date list, flags, learnings and settings | new film, film title, about, length, order, removal; world settings |
| Film (the strip) | one strip across the window in the film's own bars: scenes in order, each current job a stretch on its shots' range, each showing the furthest picture made for it. Above it one sentence: what waits on the director, what is running, or the next step; and planned length against the film's target. Below: this film's waiting items, or the selected stretch | verdicts; every Edit and Add below |
| Idea | the film's idea, by version, and the world's song brief | new versions, verdicts |
| Script | the film's script, by version, and the spoken lines scene by scene | new versions, verdicts, lines |
| Storyboard | one scene: rungs, structure, shots, notes, history | scene and shot forms, boards, notes |
| Assets | first, readiness by shot: what each shot needs, what exists, its state, the earliest missing thing. Then cast, places, look and locks, voices and sound, guides (pre-vis and blockout, each its own job), wanted pictures, the library, the inbox | uploads, tags, descriptions, voices; state (draft, tested, locked); a lock's exact words; a wanted picture and the file that fills it |
| Shots | a job: its prompt, references, lock notices, package, what a run would send, spend against the cap, the run section | job form, references and roles, grade, caps, a run |
| Pick | the takes of the film's jobs: watch, the Gemini review, approve or reject | verdicts; on a rejection, what was wrong |
| Cut | one scene's cut on a time axis with sound; the film's finish gate | sounds, notes, a voice run, the finish gate |
| Platform | the platform inbox, the capability list, the rules | a ruling on each learning |

Addresses are `#/p/<world>/f/<film>/<step>[/<item>]`; `#/p/<world>` is the world page. Addresses from before the reshape land on their new page.

Colour means one thing each: filled amber waits on the director; a hollow amber ring is worth a look (out of date, an open flag); cyan is the machine running; red is refused, failed or over a limit. Approved work carries no colour. The ground is neutral grey because takes are judged on it.

Background (backstory and context, the director's words) is a section of the world page for the world and of a film's home, above "This film", for the film; "Edit background" opens it as one text.

## Idea, script and song brief: editing and removing versions

"Edit" opens the chosen version's text. "Save as a new version" writes the next version, waiting on a verdict. "Save", offered on the current version only, changes that version itself: an approved one stays approved, a rejected one waits again, and the page shows when it was edited. It is refused when the version changed since the box was opened (reopen it), and when anything else in the world names its file or a registered folder that holds it (save a new version instead). With no version yet the button reads "Write the first version". "Remove this version" (any version but the current one) and "Remove older versions" delete the files and cannot be undone. Exactly the versions the dialog lists are removed: when they changed meanwhile it is refused, and you look again. A file still used elsewhere, outside the project, or that could not be deleted is kept, and the message says so. Removing, and saving over an approved or rejected version, are refused while a conversation turn runs; a turn itself edits only a version that waits on a verdict.

"Wipe the idea" (script, song brief), offered with the current version on screen, removes every version and deletes their files after one confirmation; it cannot be undone. Scenes, beats and plans made from it stay. The column is empty again and the next version number counts on. A note typed with "Save" shows under the version's note with its date.

## Draft buttons on an empty step

Where a step holds nothing and the step before has something, a button asks for a first draft: the idea from the background or the film's about line, the script from the idea, the scenes from the script, a scene's beats, a scene's plan from its beats, the asset list from the script or idea, and a prompt from the storyboard. It sends `Draft the routine <name> for <id>.` as a Do turn in the world conversation. The turn reads the routine and `pipelines/film/routines/CONTEXT.md` (A first draft), takes the recommendation instead of asking, registers what it writes as pending and says what it assumed. It can register story, script and beats versions and plans, add and set scenes, add cast, list wanted pictures, add draft jobs and write a package. It cannot give a verdict, remove anything, make a job final or start a run; a new place needs its plate picture, so it cannot add a place without one. A press while a turn runs sends nothing: the message waits in the conversation's box.

## Assets: state, locks, wanted

- **State.** A cast member, a place and a library entry are `draft`, `tested` or `locked`. `tested` records the evidence. `locked` and unlocking are the director's own acts; a locked thing refuses a change of its files and removal until the director unlocks it.
- **Locks.** A lock is exact words that go into every prompt they apply to, unchanged: a lens, the light, a voice, a behaviour. A final whose prompt lacks an applying lock's words shows a notice; it is not a gate.
- **Wanted.** A picture that does not exist yet is entered with its prompt and its route (Krea 2 on this PC, or Nano Banana 3 by hand in Google's app). The page offers the prompt to copy and takes the finished file. No code calls Google. A wanted entry stays a draft and is never sent with a job until it is filled.
- **Readiness** asks nothing new of a draft. It lists what a shot's final would need and reads a lock that does not exist as "none yet".

## Pick: where a rejected take goes back to

A rejection can name what was wrong (identity, place, look, voice, acting, staging, camera, something missing, pacing, an artefact, sound, other). Each names the step and the thing the work goes back to, with a link (`craft/take-symptoms.md`; the house fix ladder in `pipelines/film/rules.md` decides). Two rejections with the same cause since the last approved take raise a notice on the job: change the asset or the plan, not the prompt again.

## Forms

Every field the director may set has a form, opened from an Edit or Add beside the thing itself, and works with the conversation closed. A form calls one field operation (`POST /api/projects/<p>/set`), which runs the ledger command; a refusal is the tool's own sentence beside the field; a save shows each field before and after. "Review ramifications" on a save asks Claude what the change touches. Computed fields are shown and not editable. The audit of field against form is re-run when a field is added (`ledger-schema.md` is the list of fields).

## Runs

Four kinds, each started only by the director on the desk: a paid Seedance take, a local H3 render or chain, a Gemini review of a picture or video, spoken lines through ElevenLabs.

1. **Before any click** the run section says what would be sent: the prompt version and whether it is the approved one, the route, every file with its size (or that nothing is uploaded), and what would be written.
2. **Check** (free): the tool's dry run and a price or a cost that holds for a few minutes and only while the job's files stay as they were. The paid check uploads the job's reference files to the provider; its button says so.
3. **Start**: a paid take asks for a second press on a dialog that names the price; a local render, a review and a voice run ask the director to type what the panel names (the job id, the megabytes, the character count). One run at a time per kind.
4. **After**: the desk confirms the result is in the ledger and shows the outcome sentence.

- A **final** runs only what the director approved. An unapproved or edited prompt, a file that changed, a reference added after approval, a changed model, length or setting, or a package that no longer matches the model refuses the check, with the fix. A waiver covers only the rungs it names: on a guided track a waived final still sends its approved clip unless the waiver names the blockout.
- A **draft** runs on whatever exists, with or without a guide clip, and shows the same facts as notices. It goes through the same check, price and cap as a final.
- A job's **grade** is the director's in both directions. Marking a job final promotes only the draft takes made with what the final would send; the others stay drafts and are named.
- No cap, a cap the take would pass, a failed lint: refused. Money rules are the same for drafts.
- A run outlives the desk; a desk started while one is going shows it as running. A request sent and never fetched blocks a new take of that job until it is fetched: no new charge.
- A provider's own reply text never reaches the page; the desk's log holds it.
- The runners started by hand still do not check the cap: that ruling waits (`pipelines/film/references/craft/ownership.md`).

## The conversation

- Each message is one unattended Claude Code run on this PC's login, resumed by session id. Four ways to ask: Ask changes nothing; Review reports facts against the plan and rules; Revise makes a pending version or a proposed change; Do may take the free steps. A turn is told the world, the film and the step it was opened on.
- **A turn cannot run a command.** It has no shell, no web fetch and no connector. It can read its own project folder and the film documentation folders, edit the project's text files (idea, script, scene texts, prompts, notes), and call three fixed tools: the ledger command, the learnings inbox, the beats check. It cannot read the rest of the workspace, so key files are out of reach whatever they are called.
- **The director's acts are refused to a turn** by the tools themselves and again by the server while a turn runs: a verdict, a gate, a job's grade or a waiver, a cap, a ruling, locking or unlocking, changing or removing a locked thing, closing a flag or a learning, and every run. A note a turn leaves when it works ahead is recorded as Claude's.
- A turn hands a run over with a button ("Check local render: j1"); the press and everything after it are the director's.
- A change a turn makes appears as a card (before, after) and the screen follows it. A learning a turn proposes waits for the director.
- The desk pastes the house rules and the film pipeline's entry pages into every turn, since a turn cannot reach them itself.
- Discussions are kept in the project, one file per item, added to and never rewritten.
- What remains open by design: a turn can shape a job (prompt text, references, settings) before the director presses. The run section's "what would be sent" and the final's approval check are what stand in front.

## Rules built in

- **Writes go through the tools.** The server never writes a ledger or a take log itself. `fp` holds a lock while it writes.
- **The director's click is the director's word.** Verdicts, caps, labels and what changed are never prefilled or written as a side effect.
- **It never judges.** No quality words: facts, and the verdicts the director gave. Review of pictures and video is Gemini's report, shown as facts.
- **This machine only.** It binds 127.0.0.1, checks the Host header, takes writes only from its own page, serves media only from inside the workspace, never `_archive/`.
- **Never raw error text.** A failure is one plain sentence; the log has the rest.

## Changing it

- Server: `scripts/film_production/desk/server.py`, stdlib only. Reads import `fp`, `takes`, `beats_check`; every write is a subprocess call. A read for one film takes `?film=<id>`. How a turn is launched and what it may touch is `claude_command`; the turn's tools are `scripts/film_production/desk/fp_mcp.py`. Change either only with its tests, the probe and an adversarial review.
- Runs: `scripts/film_production/desk/runs.py`, the only code that starts a tool with `--go`. Same rule.
- Page: `scripts/film_production/desk/static/`. `main.js` is the shell and the router; `nav.js` builds every address; `filmstrip.js` and the views folder's `film.js` are the strip; one file per page in the views folder (`world`, `idea`, `script`, `storyboard`, `assets`, `shots`, `pick`, `cut`, `platform`); `forms.js` holds every form; `runs.js` the run section; `claude.js` the conversation. The page never decides whether a job can run or by which route: the server says.
- A new ledger field: the command in `fp.py`, the field operation in the server, the form, then the forms audit.
- After a change: run the tests, then use the page that changed on the scratch desk.

## Not built

- Nano Banana 3 called from code (it would bill an API key per picture: a paid service that needs the director's go).
- Splitting one scene's version history into two films.
- A rough cut written to a file (waits on a ruling, `craft/ownership.md`).
- Starting a pre-vis or a blockout from the desk; re-rolling one segment of a chain.
- Retiring or deleting a reference, a board or a version.
- Speaking to the agent, or hearing it.
- The ComfyUI workspace's shot planner stays as it is, for projects without a film ledger.
