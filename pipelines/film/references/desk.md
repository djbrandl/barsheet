# The desk: the director's app

A local browser app over the film pipeline. An agent fills in the world's data model in conversation; the director can change every field of it by hand through forms; the desk runs the model against the tools only on the director's own press. What it keeps of its own: the discussions, who changed what, how long runs took, archives and what was there before a removal. Reshaped 2026-12-21: a world holds films, a film is walked in seven steps, and the pages are those steps.

## Start

- The director: `start.bat` in the platform's folder (any Python 3.11 or later; local rendering needs `comfy_home` set in `barsheet.local.json`). It opens `http://127.0.0.1:8770/`; closing its window stops the desk, never a run that is going.
- A Claude session: the preview named `barsheet` in `.claude/launch.json`. It runs with the live tools: never press a check or a start there. Opening Health is safe there: it makes one bare connection per internet service, with no key, no request and no charge.
- To exercise runs: `python tests/scratch_desk.py --port <n>`. It serves these page files over a throwaway world with two films, wired to stand-in tools; nothing real can be started from it, and it never touches `projects/` or the platform inbox.
- Tests: `tests/test_film_desk.py`, `test_probe_desk_turn.py`, `test_film_desk_runs.py`, `test_fp_mcp.py`, `test_film_production.py`, `test_changes.py`, `test_takes.py`, `test_targets.py`, `test_h3_run.py`, `test_review_run.py`, `test_voice_run.py`, `test_learnings.py`, `test_tool_health.py`, `test_find.py`, `test_backups.py`, `test_edit_list.py`, `test_compare.py`, `test_undo.py`, `test_assumed.py`, `test_run_times.py`, `test_prompt_check.py`, `test_real_designs.py`, `test_forks.py`, `test_continuity.py`. `tests/probe_desk_turn.py` is run by hand: it tries a real Claude turn against the turn's limits, on decoys.

## Pages

A **world** is one project folder and one ledger: cast, places, look, locks, library, song, learnings, money. A **film** is one script inside it: idea, script, scenes, shots, takes, cut. The top bar holds the world menu, the film menu ("All films", "New film"), the steps, the spend (red when a film is over its budget; it opens the world's Spend section), what each tool is wired to, and the links to Waiting on you (with its count), Health and Platform. The world menu also opens the run queue and says how many jobs are in it. A slim strip of the film stays under it on every step.

The steps are the navigation, in the order a film is usually made. The order is a recommendation, never a wall: any step opens at any time, the newest version of each text and picture is the one in use, and nothing waits for an approval. Each step shows its state for this film (done, current, none yet, or how many things wait on the director). The current step is the step of the film's next work, the same one with the same number in the film menu, on the world page and in the sentence above the strip; a take to pick is always the next work, so it puts the film at Pick while an earlier step is still open. When scenes stand at different steps the film is at the step of the first scene, in order, with work left, and an earlier step where another scene still has work carries no mark. The world's song sets no film's step.

| Page | Shows | The director's writes |
|---|---|---|
| World | the films with their step, length and spend; the Spend section; the real games and worlds its designs belong to; what is out of date in every film and in the world's own things; its flags, learnings and settings; its archives and what was kept before each removal | new film, a variant of a film, film title, about, length, budget, order, removal; world settings; an archive |
| Film (the strip) | one strip across the window in the film's own bars: scenes in order, each current job a stretch on its shots' range, each showing the furthest picture made for it. Above it one sentence: what waits on the director, what is running, or the next step; and planned length against the film's target. Below: this film's takes to pick, runs that failed and what is out of date, or the selected stretch | clearing a failed run; one press to redraft what is out of date; every Edit and Add below |
| Idea | the film's idea, by version, and the world's song brief | new versions, an edit in place, going back to a version, keeping one, removals |
| Script | the film's script, by version, and the spoken lines scene by scene | new versions, an edit in place, going back to a version, keeping one, removals, lines |
| Storyboard | one scene: rungs with their version menus, structure, continuity, shots, notes, history | scene and shot forms, continuity, boards, notes, going back to a version, keeping one |
| Assets | first, readiness by shot: what each shot needs, what exists, its state, the earliest missing thing. Then cast, places, look and locks, voices and sound, guides (pre-vis and blockout, each its own job), wanted pictures, the library, the inbox | uploads, tags, descriptions, voices; state (draft, tested, locked); a lock's exact words; a cast member or place in words, its picture later; a wanted picture and the file that fills it |
| Shots | a job: its prompt, references, lock notices, package, the prompt check, what a run would send, what a take costs and how long such takes took, spend against the cap and the film's budget, the run section | job form, references and roles, draft or final, caps, a run, going back to a prompt, keeping one |
| Pick | the takes of the film's jobs: watch, the Gemini review, approve or reject | verdicts; on a rejection, what was wrong |
| Cut | one scene's cut on a time axis with sound, and a line where several jobs have an approved take of one shot; the film's cut as an edit list; the film's finish | sounds, notes, a voice run, "This film is finished" (one press, and Undo) |
| Waiting on you | the takes to pick and the runs that failed or are paid for and not fetched, of every world and film: each row names the item (the link to its own page), its film, scene and step, opens a take's file and says whether Gemini has reviewed it | approve or reject a take, clear a failed run or a request that was not made |
| Run queue | what is running on this PC, then the jobs lined up from every world, in the director's order: cost, time, the film's budget, what ComfyUI's canvas would lose | the order, a removal; a check opens the job's own |
| Platform | the platform inbox, the capability list, the rules | a ruling on each learning |
| Health | one row per tool (Claude Code, the paid routes, ComfyUI, the Gemini reviewer, ElevenLabs, ffmpeg, Blender): live, stand-in or not set up; whether it answers; whether its key is in place; what cannot run now and why | none; "Check again" looks again |

Addresses are `#/p/<world>/f/<film>/<step>[/<item>]`; `#/p/<world>` is the world page; `#/waiting`, `#/runs`, `#/platform` and `#/health` belong to no world. Addresses from before the reshape land on their new page.

Colour means one thing each: filled amber waits on the director; a hollow amber ring is worth a look (out of date, an open flag); cyan is the machine running; red is refused, failed or over a limit. Work in use carries no colour. The ground is neutral grey because takes are judged on it. Sections are told apart by depth, not colour: each stands on the ground as its own panel with a title row. An icon (`static/js/icons.js`) goes with its words and never replaces them; the same kind of action has the same icon on every page.

Background (backstory and context, the director's words) is a section of the world page for the world and of a film's home, above "This film", for the film; "Edit background" opens it as one text.

## A variant of a film

A film's Settings has "Make a variant": a second film that starts as the first one is and says "variant of <title>" on the world page and on its own. Its idea, script, scenes, shots, lines and current jobs come along with their versions and marks, and changing one film never changes the other. The cast, places, locks and library stay shared. Takes, spend, the budget, flags, reports and jobs that are history stay with the parent; each copied job starts as a draft. Making one is the director's press, never a turn's. A copied local job that carried on from a take names the same take of its own copy, which is not there yet: the job says "not a take yet". A take of a job that has no copy stays the one it names. A shot shows the pictures made for its parents' shot, the whole line back, until it has its own. "Remove this variant", in its Settings, takes it away with its scenes, shots, jobs and the flags on them, until one of its jobs was run, a review report is about it or another film's job carries on from it. That is the director's press too. The ledger as it was is kept first (Backup), no file is deleted, and Revert on the world's Activity brings the variant back. A scene moved into it is moved out first. Revert on the making of a variant works only while nothing on it has changed since. An answer that lands after they left the page opens nothing: a line says the film is made, with a link.

## Versions

The newest version of a text or picture is the one in use, unless the director went back to another. Nothing waits for an approval and no version is counted. The versions stay behind the menu that shows the one in use ("v3", or "v3, kept"): beside the name on Idea and Script, on each rung and board of the Storyboard, and on a job's prompt on Shots.

- **Use this version** goes back to an earlier one, or forward again, in one press. A plan that comes into use sets the scene's track, unless you chose the track yourself, and is checked; what does not add up is said and stops nothing.
- **Keep this one** marks a version the director likes, and a second press takes the mark off. It is never asked for. Claude does not write over a kept version, nor remove any. While Claude works in the world, Keep waits until Claude is done.
- There is no Reject on a text or a picture: go back to an earlier version, or leave a note of one line on it (Note, beside Keep this one). An older ledger's rejections and earlier approvals stay in the history with their words; when its newest version was rejected, the last one that was not is in use, and the menu says so.

## Waiting on you

The top bar's "Waiting on you" counts what needs the director in every world and opens it on one page (`#/waiting`): takes to pick, runs that failed, takes paid for that are not here yet, and paid requests that got no answer. Nothing else is in it.

- **Approve** is one press. **Reject** opens a small form: a note and what went wrong, both optional; the page then shows where the work goes back to. Undo stands beside either answer, here and on Pick. The row leaves and the counts follow.
- **A failed run** says why and leaves on "Clear", or when the job runs again. A failed review or voice run is told where it was started. **A paid take that is not here** is fetched on Shots, at no new charge.
- **A paid request that got no answer** (the connection broke, the provider's gateway failed, the run was killed while it asked) may have been charged. The row says what was asked for, at what price and when, and that the provider's own page has the answer. "It was not made" closes it. On Shots there is also "It was made: fetch it", with the request's id from that page (filled in when the run left it): the take arrives as the one that was asked for, at its price. While its run still waits, the row says "still running" and takes neither answer. A run's record that cannot be read is named too, and the job does not run again until it reads ("Look again") or the director says the run was not made, which sets a damaged record aside under another name.
- **It never picks for the director.** Nothing is prefilled or ordered by merit, and there is no press for several at once.

## Out of date, and the redraft

A section of a film's home and of the world page (`#/p/<world>/out-of-date`: every film, then what belongs to none). What is out of date is what `fp affected` says; the section adds what follows from it, in three groups.

- **Texts, in the order they are redrafted:** script, beats, plan, prompt. Each says what it is older than, with that version, or which text above it leaves it behind. "Redraft these N" sends one Do turn in the world's conversation: Claude writes each as its next version by its routine, which is then the one in use, and the next text follows from it. That turn writes no file at all: it hands each text's words to the ledger tool, which lets it read and register one new version of each, and refuses the rest: a second one, an edit in place, retiring a version, a cast entry, a job's fields, its package, a note. What is out of date is read when the turn begins, not when the page was. The button says how long the turn may work and that checks and runs wait until it ends. A long film takes more than one press; the button says how many of how many. A turn with many texts gets a longer time limit.
- **A text whose routine is not in `pipelines/film/routines/`** is listed without the press, and what comes after it waits for it: `script-from-story`, `beats-from-script`, `plan-from-beats`, `scenes-to-prompt`.
- **Held for your press:** takes, guides, stills, spoken lines, reviews, packages. Each says why and where it is made again; a take can be put in the run queue. None is started from here.
- **Yours to settle:** lengths that disagree, a missing file, a registered file edited by hand.

## Finding things, and the keys

**J**, on any page, opens a box over it (also "Find and go to" in the world menu). It finds films, scenes, shots, jobs, cast, places, takes and versions of every world, the open film's first; every word typed has to match a thing's name, kind, scene, film or world. Up and Down choose, Enter goes to its page. An older version opens there: in its dropdown for the idea, script, song brief and look references, over the page for the rest. A world that cannot be read is named.

| Key | Does |
|---|---|
| A, R | open the dialog of Approve or Reject of a take, on Pick and Waiting on you; on the film page they choose the take, and Enter opens it |
| N, P | next, previous: the take on Pick (every listed take, on into the next job), the job on Shots, elsewhere the next thing that waits on the director |

- **A key never rules.** The verdict is the press in the dialog. Where several things wait and none is chosen, the first A or R only chooses one, and a white outline shows which. When the chosen one was ruled meanwhile, A or R chooses another and says so, also when only one is left.
- **When no key counts:** the cursor is in a field, Ctrl, Alt or the Windows key is held, a dialog with nothing to rule on is open (J still opens over a shot's dialog, which has its own address), or the cursor is in the conversation. If the page took away the field being typed in, the keys wait for a click or Tab.
- N and P stay put on Pick and Shots while the page holds something typed, words or a number, that is not saved; on every page the box says that going loses it.
- The keys act on takes only. A learning on Platform is ruled by click.

## Idea, script and song brief: editing and removing versions

"Edit" opens the chosen version's text. "Save as a new version" writes the next version, which is then the one in use. "Save", offered on the version in use only, changes that version itself (a kept one stays kept), and the page shows when it was edited. It is refused when the version changed since the box was opened, by another window or by a turn (what was typed stays in the box), and when anything else in the world names its file or a registered folder that holds it (save a new version instead). With no version yet the button reads "Write the first version". Under "More", "Remove this version" (any version but the one in use) and "Remove older versions" delete the files, after a copy of each and of the ledger as it was is kept (Backup, below); if the copy cannot be written, nothing is removed. The words an edit in place replaces are kept the same way. Both are put back by Undo (below). Exactly the versions the dialog lists are removed: when they changed meanwhile it is refused, and you look again. A file still used elsewhere, outside the project, whose name reads as a key, or that could not be deleted stays where it is, and the message says so. None of this waits for a conversation turn; a turn itself never edits a kept version.

"Wipe the idea" (script, song brief), under "More" too, offered with the version in use on screen, removes every version and deletes their files after one confirmation, with the same copy kept first. Scenes, beats and plans made from it stay. The column is empty again and the next version number counts on. A note typed with "Save" shows under the version's note with its date.

## Comparing two versions

"Compare versions", under "More" on the idea, the script and the song brief, and in the version menu of a scene's beats and plan and of a job's prompt, once there are two. The version before the one in use stands left of it, or the version on screen when that is an older one; either side can be any version. A changed line has its changed words underlined (its changed sentences, when it is over 1,000 characters), an added or removed one stands alone, a sign between the columns says which, and a long run of unchanged lines folds to one line that opens. A list that was renumbered keeps its lines together. A version whose file is gone says so. It reads only.

## What the draft assumed

While the idea, script or beats list in use holds something its draft marked, a card with it lists each line marked `[added]` and each open question, with Accept and Strike. Nothing changes before Save, and what is left unpicked stays marked. An accepted line loses its mark. An accepted question stays in the text as open, marked `[left open]`, and is not asked again. A struck line goes by itself: what stands under it stays (a struck scene heading leaves its lines), the card says how many lines that is, and the list it was in is numbered again. Save changes the idea or the script itself, so Undo takes it back; for beats it writes a new version, with the count and the structure's beat numbers following. It is refused when the text changed meanwhile, or when a part of the structure would hold no beat.

Nothing waits for these: the next text is written from the version as it stands, and the lines are not in the "Waiting on you" count. A plan and a prompt have no card: a plan copies the marks of its beats, which are settled there, and a prompt holds none.

## Draft buttons on an empty step

Where a step holds nothing and the step before has something, a button asks for a first draft: the idea from the background or the film's about line, the script from the idea, the scenes from the script, a scene's beats, a scene's plan from its beats, the asset list from the script or idea, and a prompt from the storyboard. It sends `Draft the routine <name> for <id>.` as a Do turn in the world conversation. The turn reads the routine and `pipelines/film/routines/CONTEXT.md` (A first draft), takes the recommendation instead of asking, registers what it writes, which is then in use, and says what it assumed. It can register story, script and beats versions and plans, add and set scenes, add cast and places in words (a missing sheet or plate is wanted by itself), list other wanted pictures, add draft jobs and write a package. It cannot give a verdict, remove anything, make a job final or start a run. It shows as any turn does, with Stop. A press while a turn runs is held as the next message (a routine's button too); when one is held already it waits in the conversation's box. A second press of the same button while its draft runs or is held sends nothing, and a draft for a step that has filled meanwhile is refused.

## Storyboard: continuity

Under a scene's head, "Continuity" holds its time of day, the props nobody carries and, for each cast member in its shots or lines, wardrobe, props and injuries. "Add someone" takes in a cast member that no shot or line of the scene names. A job's page on Shots shows the same beside the prompt, a line each, to read only. The folded line says how many contradictions there are. Each is named with both scenes and both values, and is listed with what is out of date on the film's page.

- A value is held against the last earlier scene of the same film that says something of the same thing. A scene that says nothing is not held against anything: write "none" for no props or no injury left. Case, spacing and the order between commas do not matter; other words do.
- A time of day contradicts when it runs back within the day (dawn, morning, noon, afternoon, dusk, evening, night). "A new day" on the scene starts another one, and a dawn or morning after a night is the next day by itself. A turn may set it when the script says so. It speaks for the hour only: another coat is still named.
- Props nobody carries are held against the last earlier scene in the same place (the shots' location). With no place on the shots nothing is compared.
- In Edit, "why it changes here" makes a change one that is meant, and the contradiction goes. That is the director's: a turn fills in values and never says why. A new value drops the old reason, and the form says so; the same words in another case or order keep it.
- Nothing is refused for a contradiction. With nothing said and a script there, a button drafts the film's continuity from it.

## Assets: state, locks, wanted

- **State.** A cast member, a place and a library entry are `draft`, `tested` or `locked`. `tested` records the evidence. `locked` and unlocking are the director's own acts; a locked thing refuses a change of its files and removal until the director unlocks it.
- **Locks.** A lock is exact words that go into every prompt they apply to, unchanged: a lens, the light, a voice, a behaviour. A final whose prompt lacks an applying lock's words shows a notice.
- **No picture yet.** A cast member needs only a name, a place a name and words. Until one has its sheet or plate, its card says so and Wanted lists it first, with its words and the library entries that name it; a picture dropped there becomes its sheet or plate, never in place of one that is there by then. One whose file is gone is listed again and says so; a locked one says to unlock it first. A place without its plate stays a draft. Readiness counts the picture as missing in each shot that names it.
- **From a real game or world.** Edit on a cast member, a place or a library entry takes the name of the real game, product or world it belongs to, and its source pictures from the library. Its card then says "real, from <name>" with those pictures, or "no source picture yet"; a wanted picture that names it lists them to attach; the world page lists every source with its designs (`#/p/<world>/sources`). A conversation turn is told the source. It may fill an empty description, height, sheet or plate once a source picture is named, and is refused, with the reason, another one, another LoRA or prompt, other words on a source picture, a lock of the design, a removal, or taking the mark or a source picture off; it marks a design that has words or a picture only with a source picture. The director changes any of it by hand. A job or shot that uses such a design with no source picture says so as a notice. A picture stays in the library while it is a design's source picture.
- **Wanted.** A picture that does not exist yet is entered with its prompt and its route (Krea 2 on this PC, or Nano Banana 3 by hand in Google's app). The page offers the prompt to copy and takes the finished file. No code calls Google. A wanted entry stays a draft and is never sent with a job until it is filled.
- **Readiness** asks nothing new of a draft. It says whether a shot's final could run, what is missing or changed for it, and reads a lock that does not exist as "none yet".

## Shots: the prompt check

A job's Package ends with its current prompt against the director's prompt laws, as a checklist folded to one line with the count of broken ones; it opens on a click. A law is kept, broken or not judged; one that is only a word list says "none found", which is not "kept". A broken law names each line that breaks it, with the words there; something missing names the line it should follow. Nothing asks for it: it is read again with the page. With a hand-written `job.json` the file it names is checked, the one the runner sends; a prompt whose file is gone says so.

- **The laws are notices.** No buzzwords, only what a camera sees, one camera job per shot, a closing line that keeps wardrobe, props, layout and light, audio on purpose, no dead time, exact length, lean, the positive state. They refuse nothing, on a draft or a final.
- **The Seedance grammar** is listed apart, for a Seedance job: a paid take is refused while one of its lines is broken, as before. A job whose hand-off sheet cannot be read, or whose clip no `jobs.json` names, breaks its line on the sheet's moves: it is never passed as "nothing to check". A variant's job is held to its parent's sheet.
- Where that grammar decides otherwise (it asks for a paragraph of negatives and sets no length cap) the law says so and is not judged. What no text check can judge says "Yours to read".
- Spoken words and words in quotes are not judged.
- One home: `scripts/film_production/prompt_lint.py`. A turn reads the same lines as notices of `fp package <p> <jid>`.

## Pick: where a rejected take goes back to

A rejection can name what was wrong (identity, place, look, voice, acting, staging, camera, something missing, pacing, an artefact, sound, other). Each names the step and the thing the work goes back to, with a link (`craft/take-symptoms.md`; the house fix ladder in `pipelines/film/rules.md` decides). Two rejections with the same cause since the last picked take raise a notice on the job: change the asset or the plan, not the prompt again.

## Forms

Every field the director may set has a form, opened from an Edit or Add beside the thing itself, and works with the conversation closed. A form calls one field operation (`POST /api/projects/<p>/set`), which runs the ledger command; a refusal is the tool's own sentence beside the field; a save closes the form with one plain sentence, which says when something no longer agrees (the job form has several parts and stays open). A first beats list or plan opens with an outline to write over. No page shows a command. "Review ramifications" on a save asks Claude what the change touches. Computed fields are shown and not editable. The audit of field against form is re-run when a field is added (`ledger-schema.md` is the list of fields).

## Activity: who changed what, and Undo

Every item in the ledger has an Activity button beside Discuss: the world, a film, its idea and script, the song brief, a scene, a rung, a shot, a job, a take, a cast member, a place, a lock, a library or wanted entry, a line, a sound, a scene's timeline. It lists the item's changes and those inside it, newest first: You or Claude, when, what was logged, each field before and after. The world's lists everything.

- **Undo** first shows what goes back, over the whole change (of a text its words, side by side), then "Put it back" does it as a new change, which can be undone too. It is the director's act: a turn may read the history, never undo.
- **Undo the last change** is in the world menu, for the whole world, and under "More" on the idea, the script, the song brief and a scene's beats and plan, for that one. It takes the newest change that stands, so pressed twice it goes one further back. When that one stays on record (a spend, a run), it offers the newest one before it that can be undone, and names the one it passed over.
- **An edit in place and a removed version** go back with their words, from the copy kept before them. Not when the copy has gone after its time, or was never made (an edit from before 2026-12-22); not over words written into the file outside the ledger; and not when another version is in use by now: it names the change to undo first. A mark ("kept") stays as it is. A removed version comes back beside the one that is in use by then.
- **What stays.** A take, what was spent, a review report, a job that was run, and the prompt version or picture a take was made with say so in place of the button. An undo is held to the same rules as the commands: one that would leave what a command refuses, or undo something decided again since, is refused and names what is in the way.
- **What does not come back** is said before the press: a picture or voice file that is gone, a voice run and its cost.
- **Where it shows.** A scene's move is in both films' lists; a flag is in the list of the thing it is about.
- **Files.** But for those two, an undo changes the ledger, never a file. A version it takes away keeps its file, and its number is not used again, also when its job or scene is made again.
- **Not in it:** a note a turn wrote over directly, and what the take log holds (caps, a test take's judgement). Changes made before 2026-12-22 are listed on the world without who made them, and cannot be undone.

## Spend

The Spend section of the world page (`#/p/<world>/spend`): each film against its budget, its jobs with takes, dollars and cap, the costs that belong to no film's job, and the time spent by the runs the desk has timed (a stand-in's apart). It adds up what is on record, each once: the ledger's takes and costs, and two kinds of take the ledger does not hold, each on its own line. Those are a take only the take log has (a test) and a paid request that was sent and is not in the ledger yet. Both count against the film's budget where the job belongs to a film. A take with no price on record is counted as not priced, never as free. A record that cannot be read is a line of its own, not priced, that names it; a charge written down nowhere is not in it. "Over" is told to the cent.

## Backup: archives, and what is kept before a removal

Both are in `backups/<world>/` beside `projects/`, on the same disk and not in the repository. The Backup section of the world page lists them.

- **An archive** is one zip of the world's whole folder, read back before it gets its name. "Open an archive" (All worlds, or the world's own list) unpacks one as a new world; it never writes over a world. A zip from another disk is put in `backups/` first. The world's title is the saved one.
- **What an archive leaves out** is named on its row and before it is opened: a file whose name reads as a key or a secret (`fp.KEY_NAMES`, the names a turn may not read; pictures, video, sound and documents are spared), a link to another folder, and a file the world uses from outside its folder. A file or folder that cannot be read stops the archive, with its name.
- **It waits** for a run of the world and for a conversation turn to end, and while it is saved no run and no turn starts in that world.
- **An opened world** keeps the text of its conversations; each starts a new Claude session on its next turn. A paid request that was sent and never fetched stays with the world that sent it and is fetched there only; the copy's job runs without it. Files sent to a provider from there are uploaded again, free. To get a lost world back whole, open its archive under its own name.
- **Before every removal** the ledger as it was is copied to `removed/` and the removed thing's files are named: any entry a save takes out, by a form, a command or a revert. Most removals leave the files in the world, so they are only named; removing a version of an idea, script or song brief deletes its file, so that is copied too. If the copy cannot be written nothing is removed. A field that is cleared removes nothing. "Put back" on its row, or Undo in Activity, puts a removed thing back.
- **An edit in place** keeps the words it replaces in the same store; the section counts them in one line.
- **They go for good** after the time in World settings, "Keep removed things for (days)": 30 when it was never set, 0 for good. Each row says when. They are emptied with the world's next change after that, and Activity says what went; reading this section empties nothing. A new time counts from the day it is set for what is kept already, so a shorter one takes nothing at once. A time that cannot be read empties nothing. The time is the director's to set, not a turn's. Archives are never emptied.
- The section says what `backups/<world>` holds in all.

## Edit list

"Make the edit list" on the Cut page gives the film's cut as CMX 3600 text (`.edl`), saved by the browser. It holds what "The cut" plays: scenes in order from 01:00:00:00, each shot by the newest job with a picked take of it (a job under a newer one plays before and after it), from where that shot lies in the take's file, the laid sounds cut to their scene. The page says what it leaves out: a span with no picked take, a muted sound, a sound past the three tracks the format has beside the takes' own, a file whose length cannot be read. A picked take that is not on the cut is named with the reason: a newer job carries its shots, its job names no shots, shots with no times or under others, a missing file, a newer picked take of the same job. A sound's level is only a comment in it. It names files by where they are now, copies none and renders nothing.

## Runs

Four kinds, each started only by the director on the desk: a paid Seedance take, a local H3 render or chain, a Gemini review of a picture or video, spoken lines through ElevenLabs.

1. **Before any click** the run section says what would be sent (the prompt version, every file with its size) and what is missing or changed, each thing once. The provider, the time, the cap, the film's budget and a sum for another length are under Details. The job's generated files are written again by the desk when they are out of date; a job file written by hand is never touched, and the list says what it leaves out.
2. **A paid take** starts with one press on the button that carries its price. The press uploads the job's reference files, asks the provider for the exact price and starts the take when that is no more than the price on the button; when it is more, nothing starts and the new price is on the button. With no price on file the button gets the exact price first; with no cap on the job, "Set cap" stands in its place. That price holds for a few minutes and only while the job's files stay as they were.
3. **A local render and a voice run** are checked (free) when their panel opens: it shows what would run, its cost and time, and what is missing or changed. One press on Start runs it, after the same check again. **A review**: "Prepare" shows what would be sent; nothing goes to Google before its Start. One run at a time per kind.
4. **After**: the desk confirms the result is in the ledger and shows the outcome sentence.

- **A press sends what the page showed.** When the prompt, a file, a line, a voice or a setting is not the one shown any more, nothing is uploaded or started; the page names what changed and shows it as it is now.
- **The list beside the button** stops nothing. What the prompt check finds on a paid take stands first; then what is missing (no stills, no guide clip), then what changed since the last take. The press goes on past all of it. When the check finds something that was not in the list yet, nothing starts and the list shows it.
- **A paid take sends what was shown, at the price that was shown, or nothing.** The tool that sends it checks both again on its own copy of the files: when the job was written again in between, the run ends as failed with "NOT SENT" and what changed, and nothing is uploaded or billed. The take remembers the prompt, files and length that were sent, its size and whether it was a draft, also when it is fetched after the job changed. The free check before it uploads from such a copy too.
- **Before a paid request goes out it is written down.** When no answer comes, the job shows it first and the next press reads "It was not made: run again", with the price: it closes that request and goes on as Start does. Until then nothing new of that job is sent. "It was made: fetch it" stands beside it: with the request's id from the provider's page, its take is fetched into its own place, at no new charge.
- **What stops a run** is one that cannot be made: no prompt or an empty one, a file that is gone, what the provider or the model does not take.
- **Draft and final** say what a take is meant for. Nothing that is sent, checked or charged depends on it.
- That label is the director's in both directions. It changes no take.
- No cap, or a cap the take would pass: refused.
- **Time** is what past runs took, never an estimate. Every run that ends with a result while the desk watches adds one line to its world's `takes/runs/times.jsonl`. A panel reads the lines of every world on this PC: runs of the same kind and size first, else the others with their size named, else "no run yet". A failed run and a run that ended while the desk was closed are not timed; a stand-in's times never speak for a real tool. Fetching a result, fetching the voices, saving and opening an archive are timed the same way. A conversation turn too: the line under the mode chips says what the last turns in that mode took, and that a turn uses the Claude plan. What belongs to no world is kept in `projects/.film_desk_turns/`.
- **A film's budget** is what the director means to spend on it: its takes, those the ledger does not hold yet included, plus the costs that name its jobs. The panel says so beside the button when a take goes over it. It warns; only a job's cap refuses. The cap counts what was paid for and never arrived too. A conversation turn cannot set or clear it.
- A run outlives the desk; a desk started while one is going shows it as running. A request sent and never fetched blocks a new take of that job until it is fetched: no new charge. It is fetched as its own record says, whatever the job is by then.
- A provider's own reply text never reaches the page; the desk's log holds it. The page says what is known: the request was refused, or it may still be queued and charged.
- The runners started by hand still do not check the cap: that ruling waits (`pipelines/film/references/craft/ownership.md`).

## Run queue

`#/runs`, from the world menu, which says how many jobs are in it. A job is added from its Run section on Shots ("Add to the run queue"), or from what is out of date. One that cannot run at all is refused with the reason; so is one whose own run or fetch is going, until that ends.

- **It is an order, not a go.** Nothing in it starts by itself. Check opens the job's own check, for a paid take on Shots; its price, cap and press are the same as without the queue, and a price that ran out is asked for again.
- **A row** says the cost on file, the time such runs took, and for a paid take the film's budget with a take that is going and what is queued before it, each counted once. One take or render runs at a time, and none is checked while Claude works in its world or the world is being saved: the page says which it is.
- **A row leaves** when its run ends with a take, wherever that run was pressed. A run that ends without one leaves the row with the reason; so does a paid request that still has to be fetched.
- **What the ComfyUI canvas holds.** ComfyUI keeps only its last job's results. When that job was sent from its canvas, the queue and the check of every local render say that the render replaces them, and since when they are there. The start asks again, and is refused while ComfyUI has any job, or when a canvas job ran after the check; the render is then prepared again. When ComfyUI answers but cannot say what it holds, the check says that, and a start whose check did not say it is refused. One gap stays: a canvas job that starts in the last moment, after the desk's look and before the tool queues its own, cannot be caught; the render then waits behind it and replaces its results.
- It is kept in `projects/.film_desk_turns/takes/runs/queue.json`, 100 jobs at most. A file that does not read is set aside beside it at the next change.

## The conversation

- Each message is one unattended Claude Code run on this PC's login, resumed by session id. Four ways to ask: Ask changes nothing; Review reports facts against the plan and rules; Revise makes a new version or a proposed change; Do may take the free steps. A turn is told the world, the film and the step it was opened on.
- **While a turn runs**, one line under the messages says what Claude is doing (reading a file, updating the shots, thinking, writing the answer) and for how long, with Stop. It is on the panel of every conversation and world, and names where the turn runs when that is not the one shown, with Go to it. Stop ends the turn; what it had already changed stays. Where the panel is not on screen (Waiting on you, Health, the list of worlds, the panel hidden, a narrow window) the same stands in the top bar with Stop, and a press on it opens the conversation; it takes the place of the tool list there. Nothing the desk does by itself opens another conversation or moves the cursor or what is typed: a ramifications review a ticked box asks for runs in its own conversation, unopened.
- **The next message.** What is written while a turn runs is held above the box (Send next) and sent in its own conversation when the turn, and its ramifications review if ticked, has finished. One is held per world, with Edit and Remove. After a stop or an error, or when Claude has just proposed a change or a learning there, it is not sent by itself and says why. One that was not sent is also named in the top bar while the panel is not on screen, and on the panel in another world. A message the desk refuses goes back into the box with its mode; when something else is typed there, it is held instead. A turn and the message held behind it live on the open page: closing it or loading it again ends both, and the page asks first while a message is held.
- **A save in place lands on the words that were read.** It carries the mark of the version as the page, or a turn, read it, and is refused when anyone rewrote it meanwhile, so neither writes over the other unseen. A turn's file tools cannot write a text version at all (idea, script, song brief, beats, plan, prompt): it hands the whole words to the ledger tool, which names and writes the file, never over one of the director's.
- **A turn cannot run a command.** It has no shell, no web fetch and no connector. It can read its own project folder and the film documentation folders, edit the project's notes (`notes.md`, `notes/`), and call three fixed tools: the ledger command (which also takes the words of a text version), the learnings inbox, the beats check. It cannot read the rest of the workspace, so key files are out of reach whatever they are called.
- **The director's acts are refused to a turn** by its tools; it has none that reaches the desk's own address, so the director's presses never wait for it, in any world. Only what costs money or uploads (a paid take, a review, spoken lines), a cap or budget, a variant and an archive wait while Claude works in the same world, so that what goes out is what was shown. Refused to a turn: picking a take, keeping a version or going back to one, the finish, a job's grade, a cap, a ruling, locking or unlocking, changing or removing a locked thing, making or removing a variant, replacing the words or picture of a design marked as from a real game or world, writing or removing a lock of one, dressing one in a scene with no source picture or in other clothes than the scene has, closing a flag or a learning, removing a version or saving over one they kept, an undo, how long removed things are kept, and every run. A turn waits for nothing between texts: it goes on from the version it just wrote. Its notes are recorded as Claude's.
- A turn hands a run over with a button ("Check local render: j1"); the press and everything after it are the director's.
- A change a turn makes appears as a card (before, after) and the screen follows it. A learning a turn proposes waits for the director.
- The desk pastes the house rules and the film pipeline's entry pages into every turn, since a turn cannot reach them itself.
- Discussions are kept in the project, one file per item, added to and never rewritten.
- What remains open by design: a turn can shape a job (prompt text, references, settings) before the director presses. The run section's "what would be sent", with what changed since the last take, is what stands in front.

## Rules built in

- **Writes go through the tools.** The server never writes a ledger or a take log itself. `fp` holds a lock while it writes.
- **The director's click is the director's word.** Verdicts and caps are never prefilled or written as a side effect. A take started with no label is logged as a performance take, with what changed since the last one read from the ledger.
- **It never judges.** No quality words: facts, and the verdicts the director gave. Review of pictures and video is Gemini's report, shown as facts.
- **This machine only.** It binds 127.0.0.1, checks the Host header, takes writes only from its own page, serves media only from inside the workspace, never `_archive/`.
- **Health looks, it never runs.** A key is looked for by name, never opened. A service on the internet gets one connection opened and closed: no key, no request, no charge. Replicate's key belongs in `pipelines/film/tools/replicate_token.txt`, beside fal's `fal_token.txt` (or in the variable `REPLICATE_API_TOKEN`); one left in the ComfyUI workspace is not looked for. ComfyUI is asked for its queue. Claude Code, the reviewer, ffmpeg and Blender are looked for on this PC and not started, so whether a login or a key is accepted shows only when it is used.
- **Never raw error text.** A failure is one plain sentence; the log has the rest.

## Changing it

- Server: `scripts/film_production/desk/server.py`, stdlib only. Reads import `fp`, `takes`, `beats_check`; every write is a subprocess call. A read for one film takes `?film=<id>`. How a turn is launched and what it may touch is `claude_command`; the turn's tools are `scripts/film_production/desk/fp_mcp.py`. Change either only with its tests, the probe and an adversarial review.
- Runs: `scripts/film_production/desk/runs.py`, the only code that starts a tool with `--go`. Same rule.
- The run queue: `scripts/film_production/desk/run_queue.py` keeps the order and starts nothing; `comfy_canvas.py` beside it reads what ComfyUI holds.
- Health: `scripts/film_production/desk/tool_health.py`. A new tool gets a row there; the paid routes' key names and addresses are copied from the runner and a test holds them together.
- What is out of date and what a redraft is told: `scripts/film_production/desk/redraft.py`; the page's section is `outofdate.js`.
- What the jump box finds: `scripts/film_production/desk/finder.py`.
- What a draft assumed: `scripts/film_production/desk/assumed.py` (finds and settles the lines), `static/js/assumed.js` (the card). The marks are the first-draft routines' own.
- Two texts side by side: `scripts/film_production/desk/compare.py` (the lines), `static/js/compare.js` (the page).
- Page: `scripts/film_production/desk/static/`. `main.js` is the shell and the router; `nav.js` builds every address; `filmstrip.js` and the views folder's `film.js` are the strip; one file per page in the views folder (`world`, `idea`, `script`, `storyboard`, `assets`, `shots`, `pick`, `cut`, `platform`, `health`, `waiting`, `queue`); `forms.js` holds every form; `verdicts.js` the version menu with its presses, and the dialogs for a take's verdict; `keys.js` the keys and the marks a page puts on what they act on; `jump.js` the jump box; `activity.js` the Activity dialog; `backups.js` the Backup section and "Open an archive"; `runs.js` the run section; `claude.js` the conversation, `nextmessage.js` when the message held behind a turn may go. The page never decides whether a job can run or by which route: the server says. An item's buttons come in one order: Edit, Flag, Activity, Discuss.
- Run times: `scripts/film_production/desk/run_times.py` keeps them and writes the sentence. The money of a world: `fp.spend_facts` and `fp.film_budget`.
- What is removed: `scripts/film_production/backups.py` is the one store. `Ledger.save` asks it before a save that takes an entry out; a command that deletes files names them in `save(deletes=...)` and deletes them after it; one that writes over a file hands the bytes to `save(writes=...)`, which keeps the old ones, writes the file with the ledger and puts it back when the ledger cannot be saved.
- A new ledger field: the command in `fp.py`, the field operation in the server, the form, then the forms audit.
- After a change: run the tests, then use the page that changed on the scratch desk.

## Not built

- Nano Banana 3 called from code (it would bill an API key per picture: a paid service that needs the director's go).
- Splitting one scene's version history into two films.
- A rough cut rendered to a video file (the edit list names the files, it renders nothing; waits on a ruling, `craft/ownership.md`).
- Starting a pre-vis or a blockout from the desk; re-rolling one segment of a chain.
- Retiring or deleting a reference, a board or a storyboard version.
- Speaking to the agent, or hearing it.
- The ComfyUI workspace's shot planner stays as it is, for projects without a film ledger.
