# The desk: the director's app

A local browser app over the film pipeline. An agent fills in the world's data model in conversation; the director can change every field of it by hand through forms; the desk runs the model against the tools only on the director's own press. What it keeps of its own: the discussions, who changed what, how long runs took, archives and what was there before a removal. Reshaped 2026-12-21: a world holds films, a film is walked in seven steps, and the pages are those steps.

## Start

- The director: `start.bat` in the platform's folder (any Python 3.11 or later; local rendering needs `comfy_home` set in `barsheet.local.json`). It opens `http://127.0.0.1:8770/`; closing its window stops the desk, never a run that is going.
- A Claude session: the preview named `barsheet` in `.claude/launch.json`. It runs with the live tools: never press a check or a start there. Opening Health is safe there: it makes one bare connection per internet service, with no key, no request and no charge.
- To exercise runs: `python tests/scratch_desk.py --port <n>`. It serves these page files over a throwaway world with two films, wired to stand-in tools; nothing real can be started from it, and it never touches `projects/` or the platform inbox.
- Tests: `tests/test_film_desk.py`, `test_film_desk_runs.py`, `test_fp_mcp.py`, `test_film_production.py`, `test_changes.py`, `test_takes.py`, `test_targets.py`, `test_h3_run.py`, `test_review_run.py`, `test_review_flags.py`, `test_compare.py`, `test_voice_run.py`, `test_learnings.py`, `test_tool_health.py`, `test_find.py`, `test_backups.py`, `test_edit_list.py`, `test_cut_reel.py`, `test_run_times.py`. `tests/probe_desk_turn.py` is run by hand: it tries a real Claude turn against the turn's limits, on decoys.

## Pages

A **world** is one project folder and one ledger: cast, places, look, locks, library, song, learnings, money. A **film** is one script inside it: idea, script, scenes, shots, takes, cut. The top bar holds the world menu, the film menu ("All films", "New film"), the steps, the spend (red when a film is over its budget; it opens the world's Spend section), what each tool is wired to, and the links to Waiting on you (with its count), Health and Platform. A slim strip of the film stays under it on every step.

The steps are the navigation, in the order a film is usually made. The order is a recommendation, never a wall: any step opens at any time, and a draft runs on whatever exists. Each step shows its state for this film (done, current, none yet, or how many things wait on the director). The current step is the step of the film's next work, the same one with the same number in the film menu, on the world page and in the sentence above the strip; an open verdict is always the next work, so a take to judge puts the film at Pick while an earlier step is still open. When scenes stand at different steps the film is at the step of the first scene, in order, with work left, and an earlier step where another scene still has work carries no mark. The world's song sets no film's step: while it waits it is listed under the world's title and in each film's "Waiting on you".

| Page | Shows | The director's writes |
|---|---|---|
| World | the films with their step, length and spend; the Spend section; the world's out-of-date list, flags, learnings and settings; its archives and what was kept before each removal | new film, film title, about, length, budget, order, removal; world settings; an archive |
| Film (the strip) | one strip across the window in the film's own bars: scenes in order, each current job a stretch on its shots' range, each showing the furthest picture made for it. Above it one sentence: what waits on the director, what is running, or the next step; and planned length against the film's target. Below: this film's waiting items, or the selected stretch | verdicts; every Edit and Add below |
| Idea | the film's idea, by version, and the world's song brief | new versions, an edit in place, removals, verdicts |
| Script | the film's script, by version, and the spoken lines scene by scene | new versions, an edit in place, removals, verdicts, lines |
| Storyboard | one scene: rungs, structure, shots, notes, history | scene and shot forms, boards, notes |
| Assets | first, readiness by shot: what each shot needs, what exists, its state, the earliest missing thing. Then cast, places, look and locks, voices and sound, guides (pre-vis and blockout, each its own job), wanted pictures, the library, the inbox | uploads, tags, descriptions, voices; state (draft, tested, locked); a lock's exact words; a cast member or place in words, its picture later; a wanted picture and the file that fills it |
| Shots | a job: its prompt, references, lock notices, package, what a run would send, what a take costs and how long such takes took, spend against the cap and the film's budget, the run section | job form, references and roles, grade, caps, a run |
| Pick | the takes of the film's jobs: watch one, or two to four of a shot side by side; the Gemini review, approve or reject | verdicts; on a rejection, what was wrong |
| Cut | one scene's cut on a time axis with sound; the whole cut watched by Gemini, each shot's time against the plan; the film's cut as an edit list; the film's finish gate | sounds, notes, a voice run, the finish gate |
| Waiting on you | every open verdict of every world and film, by world: each row names the item (the link to its own page), its film, scene and step, opens its file, and says for a take whether Gemini has reviewed it | verdicts, in place, as on the item's own page |
| Platform | the platform inbox, the capability list, the rules | a ruling on each learning |
| Health | one row per tool (Claude Code, the paid routes, ComfyUI, the Gemini reviewer, ElevenLabs, ffmpeg, Blender): live, stand-in or not set up; whether it answers; whether its key is in place; what cannot run now and why | none; "Check again" looks again |

Addresses are `#/p/<world>/f/<film>/<step>[/<item>]`; `#/p/<world>` is the world page; `#/waiting`, `#/platform` and `#/health` belong to no world. Addresses from before the reshape land on their new page.

Colour means one thing each: filled amber waits on the director; a hollow amber ring is worth a look (out of date, an open flag); cyan is the machine running; red is refused, failed or over a limit. Approved work carries no colour. The ground is neutral grey because takes are judged on it.

Background (backstory and context, the director's words) is a section of the world page for the world and of a film's home, above "This film", for the film; "Edit background" opens it as one text.

## Waiting on you

The top bar's "Waiting on you" counts the open verdicts of every world and opens them on one page (`#/waiting`). It lists what each world's own pages list, no more: ideas, scripts, song briefs, storyboard versions, guides, reference sets, prompts and takes with no verdict yet.

- **Approve and Reject** open the item's own dialog and send the same request. A rejection needs its note; a rejected take can name what was wrong, and the page then shows where the work goes back to. The row leaves and the counts follow.
- **Compare takes** (Pick, where a shot has two takes or more with a video): the takes of the job and of the other jobs that cover one of its shots, up to four at once, the newest two of the job first. One clock moves all of them: play, a frame, the speed, the bar; one take's sound at a time. Takes of different jobs line up where the shot they share starts, when every shot of those jobs has a time; else the page says they are not lined up. Under each stand what Gemini lists, a time going to that place in every take, and Approve and Reject with the same dialogs as elsewhere. They stand in the order they were made; nothing ranks them. A take with no video on this PC is counted, not shown.
- **A take's row** says when Gemini last reported on it, with the link to those facts on Pick, or that there is no Gemini review yet, or that the file changed since the report.
- **It never rules for the director.** Nothing is prefilled, nothing is ordered by merit, and there is no press for several at once. While a conversation turn runs, a verdict is refused here as everywhere.
- **What is not in it:** a learning waiting for a ruling (Platform), a proposed change (its conversation), a flag (its film).
- A world whose ledger cannot be read is named as not listed; the others are shown. The page and the count read the worlds again every 15 seconds.

## Finding things, and the keys

**J**, on any page, opens a box over it (also "Find and go to" in the world menu). It finds films, scenes, shots, jobs, cast, places, takes and versions of every world, the open film's first; every word typed has to match a thing's name, kind, scene, film or world. Up and Down choose, Enter goes to its page. An older version opens there: in its dropdown for the idea, script, song brief and look references, over the page for the rest. A world that cannot be read is named.

| Key | Does |
|---|---|
| A, R | open the dialog of Approve or Reject, on the film page, Idea, Script, Storyboard and its shot dialog, Shots, Pick and Waiting on you |
| N, P | next, previous: the take on Pick (every listed take, on into the next job), the job on Shots, elsewhere the next thing that waits |

- **A key never rules.** The verdict is the press in the dialog. Where several things wait and none is chosen, the first A or R only chooses one, and a white outline shows which. When the chosen one was ruled meanwhile, A or R chooses another and says so, also when only one is left.
- **When no key counts:** the cursor is in a field, Ctrl, Alt or the Windows key is held, a dialog with nothing to rule on is open (J still opens over a shot's dialog, which has its own address), or the cursor is in the conversation. If the page took away the field being typed in, the keys wait for a click or Tab.
- N and P stay put on Pick and Shots while the page holds something typed, words or a number, that is not saved; on every page the box says that going loses it.
- Assets offers no verdict: a waiting reference set is ruled from the film page or Waiting on you. A learning on Platform is ruled by click.

## Idea, script and song brief: editing and removing versions

"Edit" opens the chosen version's text. "Save as a new version" writes the next version, waiting on a verdict. "Save", offered on the current version only, changes that version itself: an approved one stays approved, a rejected one waits again, and the page shows when it was edited. It is refused when the version changed since the box was opened (reopen it), and when anything else in the world names its file or a registered folder that holds it (save a new version instead). With no version yet the button reads "Write the first version". "Remove this version" (any version but the current one) and "Remove older versions" delete the files, after a copy of each and of the ledger as it was is kept (Backup, below); if the copy cannot be written, nothing is removed. Putting a removed version back is not built yet, nor is undoing an edit in place, whose earlier words are not kept. Exactly the versions the dialog lists are removed: when they changed meanwhile it is refused, and you look again. A file still used elsewhere, outside the project, whose name reads as a key, or that could not be deleted stays where it is, and the message says so. Removing, and saving over an approved or rejected version, are refused while a conversation turn runs; a turn itself edits only a version that waits on a verdict.

"Wipe the idea" (script, song brief), offered with the current version on screen, removes every version and deletes their files after one confirmation, with the same copy kept first. Scenes, beats and plans made from it stay. The column is empty again and the next version number counts on. A note typed with "Save" shows under the version's note with its date.

## Draft buttons on an empty step

Where a step holds nothing and the step before has something, a button asks for a first draft: the idea from the background or the film's about line, the script from the idea, the scenes from the script, a scene's beats, a scene's plan from its beats, the asset list from the script or idea, and a prompt from the storyboard. It sends `Draft the routine <name> for <id>.` as a Do turn in the world conversation. The turn reads the routine and `pipelines/film/routines/CONTEXT.md` (A first draft), takes the recommendation instead of asking, registers what it writes as pending and says what it assumed. It can register story, script and beats versions and plans, add and set scenes, add cast and places in words (a missing sheet or plate is wanted by itself), list other wanted pictures, add draft jobs and write a package. It cannot give a verdict, remove anything, make a job final or start a run. It shows as any turn does, with Stop. A press while a turn runs is held as the next message (a routine's button too); when one is held already it waits in the conversation's box.

**An idea from a clip.** "Start from a clip" on an empty idea, or "Start an idea from this clip" on a video in Assets, opens one dialog: choose the video or drop one (it joins the library), then Prepare and Start its story read, a Gemini review that says what happens in order, the turn, the shots and the ending. The clip is uploaded, so the panel lists it first. When the read lands while the dialog is open, Claude writes a new version of the idea from it at once in the world conversation; clear the box to read it first and press Write the idea yourself. A clip read before needs no second read. A read of an earlier clip, or one that does not show it opened the clip, says so and nothing is written from it.

## Assets: state, locks, wanted

- **State.** A cast member, a place and a library entry are `draft`, `tested` or `locked`. `tested` records the evidence. `locked` and unlocking are the director's own acts; a locked thing refuses a change of its files and removal until the director unlocks it.
- **Locks.** A lock is exact words that go into every prompt they apply to, unchanged: a lens, the light, a voice, a behaviour. A final whose prompt lacks an applying lock's words shows a notice; it is not a gate.
- **No picture yet.** A cast member needs only a name, a place a name and words. Until one has its sheet or plate, its card says so and Wanted lists it first, with its words and the library entries that name it; a picture dropped there becomes its sheet or plate, never in place of one that is there by then. One whose file is gone is listed again and says so; a locked one says to unlock it first. A place without its plate stays a draft. Readiness counts the picture as missing in each shot that names it.
- **Wanted.** A picture that does not exist yet is entered with its prompt and its route (Krea 2 on this PC, or Nano Banana 3 by hand in Google's app). The page offers the prompt to copy and takes the finished file. No code calls Google. A wanted entry stays a draft and is never sent with a job until it is filled.
- **Readiness** asks nothing new of a draft. It lists what a shot's final would need and reads a lock that does not exist as "none yet".

## Pick: where a rejected take goes back to

A rejection can name what was wrong (identity, place, look, voice, acting, staging, camera, something missing, pacing, an artefact, sound, other). Each names the step and the thing the work goes back to, with a link (`craft/take-symptoms.md`; the house fix ladder in `pipelines/film/rules.md` decides). Two rejections with the same cause since the last approved take raise a notice on the job: change the asset or the plan, not the prompt again.

## Forms

Every field the director may set has a form, opened from an Edit or Add beside the thing itself, and works with the conversation closed. A form calls one field operation (`POST /api/projects/<p>/set`), which runs the ledger command; a refusal is the tool's own sentence beside the field; a save shows each field before and after. "Review ramifications" on a save asks Claude what the change touches. Computed fields are shown and not editable. The audit of field against form is re-run when a field is added (`ledger-schema.md` is the list of fields).

## Activity: who changed what, and Revert

Every item in the ledger has an Activity button beside Discuss: the world, a film, its idea and script, the song brief, a scene, a rung, a shot, a job, a take, a cast member, a place, a lock, a library or wanted entry, a line, a sound, a scene's timeline. It lists the item's changes and those inside it, newest first: You or Claude, when, what was logged, each field before and after. The world's lists everything.

- **Revert** first shows what goes back, over the whole change, then "Put it back" does it as a new change, which can be reverted too. It is the director's act: a turn may read the history, never revert.
- **What stays.** A take, what was spent, a review report, a job that was run, and the prompt version or picture a take was made with say so in place of the button. So do, until putting them back is built, an edit in place and the removal of a version. A revert is held to the same rules as the commands: one that would leave what a command refuses, or undo something decided again since, is refused and names what is in the way.
- **What does not come back** is said before the press: a picture or voice file that is gone, a voice run and its cost.
- **Where it shows.** A scene's move is in both films' lists; a flag is in the list of the thing it is about.
- **Files.** A revert changes the ledger, never a file. A version it takes away keeps its file, and its number is not used again, also when its job or scene is made again.
- **Not in it:** a text file a turn wrote over directly, and what the take log holds (caps, a test take's judgement). Changes made before 2026-12-22 are listed on the world without who made them, and cannot be reverted.

## Spend

The Spend section of the world page (`#/p/<world>/spend`): each film against its budget, its jobs with takes, dollars and cap, the costs that belong to no film's job, and the time spent by the runs the desk has timed (a stand-in's apart). It adds up what is on record, each once: the ledger's takes and costs, and two kinds of take the ledger does not hold, each on its own line. Those are a take only the take log has (a test) and a paid request that was sent and is not in the ledger yet. Both count against the film's budget where the job belongs to a film. A take with no price on record is counted as not priced, never as free; a charge written down nowhere is not in it. "Over" is told to the cent.

## Backup: archives, and what is kept before a removal

Both are in `backups/<world>/` beside `projects/`, on the same disk and not in the repository. The Backup section of the world page lists them.

- **An archive** is one zip of the world's whole folder, read back before it gets its name. "Open an archive" (All worlds, or the world's own list) unpacks one as a new world; it never writes over a world. A zip from another disk is put in `backups/` first. The world's title is the saved one.
- **What an archive leaves out** is named on its row and before it is opened: a file whose name reads as a key or a secret (`fp.KEY_NAMES`, the names a turn may not read; pictures, video, sound and documents are spared), a link to another folder, and a file the world uses from outside its folder. A file or folder that cannot be read stops the archive, with its name.
- **It waits** for a run of the world and for a conversation turn to end, and while it is saved no run and no turn starts in that world.
- **An opened world** keeps the text of its conversations; each starts a new Claude session on its next turn. A paid request that was sent and never fetched stays with the world that sent it and is fetched there only. To get a lost world back whole, open its archive under its own name.
- **Before every removal** the ledger as it was is copied to `removed/` and the removed thing's files are named: any entry a save takes out, by a form, a command or a revert. Most removals leave the files in the world, so they are only named; removing a version of an idea, script or song brief deletes its file, so that is copied too. If the copy cannot be written nothing is removed. A field that is cleared removes nothing. To put a removed thing back use Revert in Activity; a removed version waits for that to be built.
- The section says what `backups/<world>` holds in all. Nothing in it is ever deleted by the desk.

## Edit list

"Make the edit list" on the Cut page gives the film's cut as CMX 3600 text (`.edl`), saved by the browser. It holds what "The cut" plays: scenes in order from 01:00:00:00, each approved take at its job's place, the laid sounds cut to their scene. The page says what it leaves out: a span with no approved take, a muted sound, a sound past the three tracks the format has beside the takes' own, a file whose length cannot be read. An approved take that is not on the cut is named with the reason: a draft job, a job cut from a blockout that is not the approved one, shots with no times, a missing file, a newer approved take of the same job. A sound's level is only a comment in it. It names files by where they are now, copies none and renders nothing.

## Runs

Four kinds, each started only by the director on the desk: a paid Seedance take, a local H3 render or chain, a Gemini review of a picture or video, spoken lines through ElevenLabs.

1. **Before any click** the run section says what would be sent: the prompt version and whether it is the approved one, the route, every file with its size (or that nothing is uploaded), and what would be written.
2. **Check** (free): the tool's dry run and a price or a cost that holds for a few minutes and only while the job's files stay as they were. The paid check uploads the job's reference files to the provider; its button says so. Cost and Time are shown before Start on every run, and a price already on file before the check.
3. **Start**: a paid take asks for a second press on a dialog that names the price; a review asks on a dialog that names the files; a local render and a voice run ask the director to type what the panel names (the job id, the character count). One run at a time per kind.
4. **After**: the desk confirms the result is in the ledger and shows the outcome sentence.

- A **final** runs only what the director approved. An unapproved or edited prompt, a file that changed, a reference added after approval, a changed model, length or setting, or a package that no longer matches the model refuses the check, with the fix. A waiver covers only the rungs it names: on a guided track a waived final still sends its approved clip unless the waiver names the blockout.
- A **draft** runs on whatever exists, with or without a guide clip, and shows the same facts as notices. It goes through the same check, price and cap as a final.
- A job's **grade** is the director's in both directions. Marking a job final promotes only the draft takes made with what the final would send; the others stay drafts and are named.
- **What a take's review sends.** The take, the sheet of each cast member and the plate of each place in its shots (a sheet can be a folder; with none, a picture of them the job sends), and the request, which holds the shot list and the prompt. The panel lists every file with what it is for, who or what goes without a picture, and the request word for word. A picture never blocks or loses a review: everyone and every place gets one picture first, then the rest up to 12; past the size cap it goes as a smaller copy; one that cannot go is named, file by file, as not sent. When a file, the shot list or the prompt changes between that panel and Start, nothing is sent and the panel says to prepare again.
- **Review on arrival** (a film's settings; off unless the director turns it on, and only they can): from that press on, each take and picture they add to that film is uploaded to Google for Gemini's facts without another question, one at a time, through the same check and the same slot as the button. A take from a run they start counts as theirs. A take goes with its sheets, plates, shot list and prompt; a picture of a scene, a shot or the library with its shots' words. Never sent: what Claude adds, what was there before, what a revert puts back, a guide or an animatic, a cast sheet or plate by itself, and what is ruled or replaced before its turn. The switch does not travel: an opened archive or a copied world starts with it off. The film's page says since when it is on, what waits, what goes, what was sent to Google and when (also after it is turned off) and what was not read; a report it brought says so. The check of a take or a local render, and Pick on a take that waits, say that the take goes on to Google. Turning it off drops what waits; the one being read finishes. It stops, and waits for Go on (both hold for every film of the world), when the tool has no sign-in, the plan's quota is used up, credit use is reported, or two reviews in a row fail; nothing is sent twice by itself. It runs only while the desk runs.
- **The whole cut, watched** (Cut, "Watch the whole cut"). The film's approved takes in order with their own sound and the laid sounds under them, as the edit list has them, joined into one file on this PC for that review and deleted after it: 720 lines, 480 for a long film, always under the 20 MB cap; a cut too long for that is refused, and the refusal says the longest one review takes. The panel names every take and sound in it and each span that is black for want of an approved take. The answer gives the time each shot is on screen, and the page sets it against the plan: how much later it starts, how much longer it runs. What departs lands as flags on the shots, on the film's clock; a newer watch replaces the open flags of the last. When the cut, its sound or the plan changed since, the page says the times are of an earlier cut.
- **What a review may cost.** The plan's quota, never money: the tool is started with its AI credits and its API-key mode off, and gets only the variables it needs to start, so no paid cloud login reaches it. Before each start the desk reads the tool's own settings files (its own, the shared one, each project's): when any has paid credits on, or cannot be read, nothing is sent and the refusal names the file; reviews on arrival wait and go on by themselves once it is off. In a review the tool may read the files it was handed, and nothing else. When it reports credit use all the same, the run ends with that said and no other review should start until its setting is off.
- **What a review answers.** Its facts are there to read: nobody has to close one, none holds anything back, and none lights a ring on the film strip; the film's page lists them folded under its flags, where one can still be addressed or made a task. A take, a guide, an animatic, stills and a board are asked for separate facts: the shot, the time, the kind (departs from the plan, cast, place, sound, defect) and what was seen or heard. Each lands as a flag on its shot, or on the reviewed item when no one shot fits; on Pick its time goes to that place in the player. A line with an unknown shot, no time, a time past the end or a word that praises or ranks does not fit: it stays in the report and is counted. An answer with no line that fits, or one not verified as having read the file, is kept as text and says so. A newer review that lists facts replaces the open flags of the last one, and a rejection of that version closes them, each with a note that says which; an approval leaves them open; a flag made a task stays. A review that lands after the take or version was ruled opens nothing: its facts stay with the report. A sheet or plate Gemini did not confirm opening is named on the report and on each fact that leans on it: "judged without the sheet of Ana".
- No cap, a cap the take would pass, a failed lint: refused. Money rules are the same for drafts.
- **Time** is what past runs took, never an estimate. Every run that ends with a result while the desk watches adds one line to its world's `takes/runs/times.jsonl`. A panel reads the lines of every world on this PC: runs of the same kind and size first, else the others with their size named, else "no run yet". A failed run and a run that ended while the desk was closed are not timed; a stand-in's times never speak for a real tool. Fetching a result, fetching the voices, saving and opening an archive are timed the same way. A conversation turn too: the line under the mode chips says what the last turns in that mode took, and that a turn uses the Claude plan. What belongs to no world is kept in `projects/.film_desk_turns/`.
- **A film's budget** is what the director means to spend on it: its takes, those the ledger does not hold yet included, plus the costs that name its jobs. The panel and the last dialog say when a take goes over it. It warns; only a job's cap refuses. A conversation turn cannot set or clear it.
- A run outlives the desk; a desk started while one is going shows it as running. A request sent and never fetched blocks a new take of that job until it is fetched: no new charge.
- A provider's own reply text never reaches the page; the desk's log holds it.
- The runners started by hand still do not check the cap: that ruling waits (`pipelines/film/references/craft/ownership.md`).

## The conversation

- Each message is one unattended Claude Code run on this PC's login, resumed by session id. Four ways to ask: Ask changes nothing; Review reports facts against the plan and rules; Revise makes a pending version or a proposed change; Do may take the free steps. A turn is told the world, the film and the step it was opened on.
- **While a turn runs**, one line under the messages says what Claude is doing (reading a file, updating the shots, thinking, writing the answer) and for how long, with Stop. It is on the panel of every conversation and world, and names where the turn runs when that is not the one shown, with Go to it. Stop ends the turn; what it had already changed stays. Where the panel is not on screen (Waiting on you, Health, the list of worlds, the panel hidden, a narrow window) the same stands in the top bar with Stop, and a press on it opens the conversation; it takes the place of the tool list there. Nothing the desk does by itself opens another conversation or moves the cursor or what is typed: a ramifications review a ticked box asks for runs in its own conversation, unopened.
- **The next message.** What is written while a turn runs is held above the box (Send next) and sent in its own conversation when the turn, and its ramifications review if ticked, has finished. One is held per world, with Edit and Remove. After a stop or an error, or when Claude has just proposed a change or a learning there, it is not sent by itself and says why. One that was not sent is also named in the top bar while the panel is not on screen, and on the panel in another world. A message the desk refuses goes back into the box with its mode; when something else is typed there, it is held instead. A turn and the message held behind it live on the open page: closing it or loading it again ends both, and the page asks first while a message is held.
- **A turn cannot run a command.** It has no shell, no web fetch and no connector. It can read its own project folder and the film documentation folders, edit the project's text files (idea, script, scene texts, prompts, notes), and call three fixed tools: the ledger command, the learnings inbox, the beats check. It cannot read the rest of the workspace, so key files are out of reach whatever they are called.
- **The director's acts are refused to a turn** by the tools themselves and again by the server while a turn runs: a verdict, a gate, a job's grade or a waiver, a cap, a ruling, locking or unlocking, changing or removing a locked thing, closing a flag or a learning, removing a version or saving over one that was approved or rejected, a revert, and every run. A note a turn leaves when it works ahead is recorded as Claude's.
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
- **Health looks, it never runs.** A key is looked for by name, never opened. A service on the internet gets one connection opened and closed: no key, no request, no charge. ComfyUI is asked for its queue. Claude Code, the reviewer, ffmpeg and Blender are looked for on this PC and not started, so whether a login or a key is accepted shows only when it is used.
- **Never raw error text.** A failure is one plain sentence; the log has the rest.

## Changing it

- Server: `scripts/film_production/desk/server.py`, stdlib only. Reads import `fp`, `takes`, `beats_check`; every write is a subprocess call. A read for one film takes `?film=<id>`. How a turn is launched and what it may touch is `claude_command`; the turn's tools are `scripts/film_production/desk/fp_mcp.py`. Change either only with its tests, the probe and an adversarial review.
- Runs: `scripts/film_production/desk/runs.py`, the only code that starts a tool with `--go`. Same rule.
- Health: `scripts/film_production/desk/tool_health.py`. A new tool gets a row there; the paid routes' key names and addresses are copied from the runner and a test holds them together.
- What the jump box finds: `scripts/film_production/desk/finder.py`.
- Page: `scripts/film_production/desk/static/`. `main.js` is the shell and the router; `nav.js` builds every address; `filmstrip.js` and the views folder's `film.js` are the strip; one file per page in the views folder (`world`, `idea`, `script`, `storyboard`, `assets`, `shots`, `pick`, `cut`, `platform`, `health`, `waiting`); `forms.js` holds every form; `verdicts.js` the dialogs for a verdict, which every page that takes one opens; `keys.js` the keys and the marks a page puts on what they act on; `jump.js` the jump box; `activity.js` the Activity dialog; `backups.js` the Backup section and "Open an archive"; `runs.js` the run section; `claude.js` the conversation, `nextmessage.js` when the message held behind a turn may go. The page never decides whether a job can run or by which route: the server says. An item's buttons come in one order: Edit, Flag, Activity, Discuss.
- Run times: `scripts/film_production/desk/run_times.py` keeps them and writes the sentence. The money of a world: `fp.spend_facts` and `fp.film_budget`.
- What is removed: `scripts/film_production/backups.py` is the one store. `Ledger.save` asks it before a save that takes an entry out; a command that deletes files names them in `save(deletes=...)` and deletes them after it.
- A new ledger field: the command in `fp.py`, the field operation in the server, the form, then the forms audit.
- After a change: run the tests, then use the page that changed on the scratch desk.

## Not built

- Nano Banana 3 called from code (it would bill an API key per picture: a paid service that needs the director's go).
- Splitting one scene's version history into two films.
- A rough cut rendered to a video file (the edit list names the files, it renders nothing; waits on a ruling, `craft/ownership.md`).
- Starting a pre-vis or a blockout from the desk; re-rolling one segment of a chain.
- Putting one kept file back from `backups/`, or emptying it after a time.
- Retiring or deleting a reference, a board or a storyboard version.
- Speaking to the agent, or hearing it.
- The ComfyUI workspace's shot planner stays as it is, for projects without a film ledger.
