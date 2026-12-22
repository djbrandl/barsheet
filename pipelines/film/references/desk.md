# The desk: the director's app

A local browser app over the film pipeline. An agent fills in the world's data model in conversation; the director can change every field of it by hand through forms; the desk runs the model against the tools only on the director's own press. What it keeps of its own: the discussions, who changed what, how long runs took, archives and what was there before a removal. Reshaped 2026-12-21: a world holds films, a film is walked in seven steps, and the pages are those steps.

## Start

- The director: `start.bat` in the platform's folder (any Python 3.11 or later; local rendering needs `comfy_home` set in `barsheet.local.json`). It opens `http://127.0.0.1:8770/`; closing its window stops the desk, never a run that is going.
- A Claude session: the preview named `barsheet` in `.claude/launch.json`. It runs with the live tools: never press a check or a start there. Opening Health is safe there: it makes one bare connection per internet service, with no key, no request and no charge.
- To exercise runs: `python tests/scratch_desk.py --port <n>`. It serves these page files over a throwaway world with two films, wired to stand-in tools; nothing real can be started from it, and it never touches `projects/` or the platform inbox.
- Tests: `tests/test_film_desk.py`, `test_film_desk_runs.py`, `test_fp_mcp.py`, `test_film_production.py`, `test_changes.py`, `test_takes.py`, `test_targets.py`, `test_h3_run.py`, `test_review_run.py`, `test_voice_run.py`, `test_learnings.py`, `test_tool_health.py`, `test_find.py`, `test_backups.py`, `test_edit_list.py`, `test_run_times.py`, `test_prompt_check.py`, `test_real_designs.py`, `test_forks.py`, `test_continuity.py`, `test_compare.py`, `test_undo.py`, `test_assumed.py`, `test_phone.py`. `tests/probe_desk_turn.py` is run by hand: it tries a real Claude turn against the turn's limits, on decoys.

## Pages

A **world** is one project folder and one ledger: cast, places, look, locks, library, song, learnings, money. A **film** is one script inside it: idea, script, scenes, shots, takes, cut. The top bar holds the world menu, the film menu ("All films", "New film"), the steps, the spend (red when a film is over its budget; it opens the world's Spend section), what each tool is wired to, and the links to Waiting on you (with its count), Health and Platform. The world menu also opens the run queue and says how many jobs are in it. A slim strip of the film stays under it on every step.

The steps are the navigation, in the order a film is usually made. The order is a recommendation, never a wall: any step opens at any time, and a draft runs on whatever exists. Each step shows its state for this film (done, current, none yet, or how many things wait on the director). The current step is the step of the film's next work, the same one with the same number in the film menu, on the world page and in the sentence above the strip; an open verdict is always the next work, so a take to judge puts the film at Pick while an earlier step is still open. When scenes stand at different steps the film is at the step of the first scene, in order, with work left, and an earlier step where another scene still has work carries no mark. The world's song sets no film's step: while it waits it is listed under the world's title and in each film's "Waiting on you".

| Page | Shows | The director's writes |
|---|---|---|
| World | the films with their step, length and spend; the Spend section; the real games and worlds its designs belong to; what is out of date in every film and in the world's own things; its flags, learnings and settings; its archives and what was kept before each removal | new film, a variant of a film, film title, about, length, budget, order, removal; world settings; an archive |
| Film (the strip) | one strip across the window in the film's own bars: scenes in order, each current job a stretch on its shots' range, each showing the furthest picture made for it. Above it one sentence: what waits on the director, what is running, or the next step; and planned length against the film's target. Below: this film's waiting items and what is out of date, or the selected stretch | verdicts; one press to redraft what is out of date; every Edit and Add below |
| Idea | the film's idea, by version, and the world's song brief | new versions, an edit in place, removals, verdicts |
| Script | the film's script, by version, and the spoken lines scene by scene | new versions, an edit in place, removals, verdicts, lines |
| Storyboard | one scene: rungs, structure, continuity, shots, notes, history | scene and shot forms, continuity, boards, notes |
| Assets | first, readiness by shot: what each shot needs, what exists, its state, the earliest missing thing. Then cast, places, look and locks, voices and sound, guides (pre-vis and blockout, each its own job), wanted pictures, the library, the inbox | uploads, tags, descriptions, voices; state (draft, tested, locked); a lock's exact words; a cast member or place in words, its picture later; a wanted picture and the file that fills it |
| Shots | a job: its prompt, references, lock notices, package, the job against each model, the prompt check, what a run would send, what a take costs and how long such takes took, spend against the cap and the film's budget, the run section | job form, references and roles, grade, caps, a run |
| Pick | the takes of the film's jobs: watch, the Gemini review, approve or reject | verdicts; on a rejection, what was wrong |
| Cut | one scene's cut on a time axis with sound; the film's cut as an edit list; the film's finish gate | sounds, notes, a voice run, the finish gate |
| Waiting on you | every open verdict of every world and film, by world: each row names the item (the link to its own page), its film, scene and step, opens its file, and says for a take whether Gemini has reviewed it | verdicts, in place, as on the item's own page |
| Run queue | what is running on this PC, then the jobs lined up from every world, in the director's order: cost, time, the film's budget, what ComfyUI's canvas would lose | the order, a removal; a check opens the job's own |
| Platform | the platform inbox, the capability list, the rules | a ruling on each learning |
| Health | one row per tool (Claude Code, the paid routes, ComfyUI, the Gemini reviewer, ElevenLabs, ffmpeg, Blender): live, stand-in or not set up; whether it answers; whether its key is in place; what cannot run now and why | none; "Check again" looks again |

Addresses are `#/p/<world>/f/<film>/<step>[/<item>]`; `#/p/<world>` is the world page; `#/waiting`, `#/runs`, `#/platform` and `#/health` belong to no world. Addresses from before the reshape land on their new page.

Colour means one thing each: filled amber waits on the director; a hollow amber ring is worth a look (out of date, an open flag); cyan is the machine running; red is refused, failed or over a limit. Approved work carries no colour. The ground is neutral grey because takes are judged on it.

Background (backstory and context, the director's words) is a section of the world page for the world and of a film's home, above "This film", for the film; "Edit background" opens it as one text.

## A variant of a film

A film's Settings has "Make a variant": a second film that starts as the first one is and says "variant of <title>" on the world page and on its own. Its idea, script, scenes, shots, lines and current jobs come along with their versions and verdicts, and changing one film never changes the other. The cast, places, locks and library stay shared. Takes, spend, the budget, flags, reports and jobs that are history stay with the parent; each copied job starts as a draft and its prompt waits on the director again, because an approval covers what that one job sends. Making one is the director's press, never a turn's. A copied local job that carried on from a take names the same take of its own copy, which is not there yet: the job says "not a take yet". A take of a job that has no copy stays the one it names. A shot shows the pictures made for its parents' shot, the whole line back, until it has its own. "Remove this variant", in its Settings, takes it away with its scenes, shots, jobs and the flags on them, until one of its jobs was run, a review report is about it or another film's job carries on from it. That is the director's press too. The ledger as it was is kept first (Backup), no file is deleted, and Revert on the world's Activity brings the variant back. A scene moved into it is moved out first. Revert on the making of a variant works only while nothing on it has changed since. An answer that lands after they left the page opens nothing: a line says the film is made, with a link.

## Waiting on you

The top bar's "Waiting on you" counts the open verdicts of every world and opens them on one page (`#/waiting`). It lists what each world's own pages list, no more: ideas, scripts, song briefs, storyboard versions, guides, reference sets, prompts and takes with no verdict yet.

- **Approve and Reject** open the item's own dialog and send the same request. A rejected version needs its note; a rejected take can have one and can name what was wrong, and the page then shows where the work goes back to. The row leaves and the counts follow.
- **A take's row** says when Gemini last reported on it, with the link to those facts on Pick, or that there is no Gemini review yet, or that the file changed since the report.
- **It never rules for the director.** Nothing is prefilled, nothing is ordered by merit, and there is no press for several at once. While a conversation turn runs, a verdict is refused here as everywhere.
- **What is not in it:** a learning waiting for a ruling (Platform), a proposed change (its conversation), a flag (its film).
- A world whose ledger cannot be read is named as not listed; the others are shown. The page and the count read the worlds again every 15 seconds.

## Phone review

"Review from your phone" on Waiting on you turns it on, shows an address and a six-digit code, and lists the paired phones. The phone opens the address on the same Wi-Fi, takes the code once, and shows every take that waits, of every world: watch it, Approve in one tap, Reject (the desk's dialog; a reason and what went wrong are both optional), Save note, at the moment the clip stands at if ticked. Each verdict leaves a line at the foot of the page with Undo, for five minutes. While it is on, the top bar says "phone review on" in place of the tool lines, which stay in the world menu and on Health.

- **Off until the director turns it on**, at every start of the desk. Turning it on and a new code are presses on the desk's own page and refused while a conversation turn runs; Turn off never is. It turns itself off, and says so, when the PC slept more than ten seconds, joined another network (told by the router, also when the address is the same), was off its own for half a minute, or when the desk can no longer check. Off, or closing the desk, forgets every phone.
- **What a phone reaches.** Those takes' clips, their verdicts and notes, and Undo of the verdicts that same phone gave. No run, spend, form, conversation, Gemini fact or other file: anything else is not found. A clip is served only while its take waits.
- **The code** pairs one phone, for ten minutes, and closes after five wrong tries. Remove takes one phone out and stops what it plays. A paired phone is known by a key and by the address it paired from: its key from another address is refused, the top bar turns to "phone: look", and the dialog names that address. A phone the Wi-Fi gives a new address has to be paired again.
- **A verdict** is refused when the take was ruled, removed or replaced since the phone showed it, and while a turn runs. A take whose video is missing is named on the phone and ruled at the desk. A note typed and not saved holds the verdict back, and stays readable when its take leaves the list. With no answer in 20 seconds the phone's buttons are free again and it says to check at the desk: the verdict may have been saved. **Undo** is Revert of that one change: the take waits again, and the history keeps both. It is refused while a turn runs, after five minutes, and when the take was ruled again since.
- **Home network only.** It opens the address of the network card that holds the default gateway, and answers home addresses only, on the port after the desk's (8771). Only what Windows counts as a network card of this PC is offered (or Hyper-V's switch over one), so a VPN's or a virtual machine's address is not, whatever it calls itself. Where Windows does not say what an adapter is, those known by name as VPNs or virtual machines are left out. When the home one cannot be told (Wi-Fi and cable at once, no gateway), each is listed by its name in Windows and none is chosen; when the cards cannot be read at all, every home address of this PC is listed as "Adapter not known".
- **A phone is named in the history.** A verdict or a note from a phone reads "by phone", with the phone's name, in Activity and in `fp history`. Anyone who has the Wi-Fi's password could read what the phone and the PC send each other.
- **Windows' firewall.** The first time, Windows may ask whether Python may use the network. Allow, for private networks only, leaves a rule that stays after Turn off and is for every program that runs with this Python and every port. Cancel leaves a rule that blocks: the phone never connects, and Windows does not ask again. Either is changed under Windows Security, Firewall & network protection, Allow an app through firewall, Change settings: tick Private on each Python line, or Remove it. When a phone cannot connect, look there first, then that it is on the same Wi-Fi (not a guest network, mobile data or a VPN). The dialog says the same.

## Out of date, and the redraft

A section of a film's home and of the world page (`#/p/<world>/out-of-date`: every film, then what belongs to none). What is out of date is what `fp affected` says; the section adds what follows from it, in three groups.

- **Texts, in the order they are redrafted:** script, beats, plan, prompt. Each says what it is older than, with that version, or which text above it leaves it behind. "Redraft these N" sends one Do turn in the world's conversation: Claude writes each as its next version by its routine, and all of them wait on the director. That turn writes no file at all: it hands each text's words to the ledger tool, which lets it read and register one new version of each, and refuses the rest: a second one, an edit in place, retiring a version, a cast entry, a job's fields, its package, a note. What is out of date is read when the turn begins, not when the page was. The button says how long the turn may work, that checks and runs wait until it ends, and when the idea itself still waits for a verdict. A long film takes more than one press; the button says how many of how many. A turn with many texts gets a longer time limit.
- **A text whose routine is not in `pipelines/film/routines/`** is listed without the press, and what comes after it waits for it: `script-from-story`, `beats-from-script`, `plan-from-beats`, `scenes-to-prompt`.
- **Held for your press:** takes, guides, stills, spoken lines, reviews, packages. Each says why and where it is made again; a take can be put in the run queue. None is started from here.
- **Yours to settle:** lengths that disagree, a missing file, a registered file edited by hand.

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

"Edit" opens the chosen version's text. "Save as a new version" writes the next version, waiting on a verdict. "Save", offered on the current version only, changes that version itself: an approved one stays approved, a rejected one waits again, and the page shows when it was edited. It is refused when the version changed since the box was opened, by another window or by a turn (what was typed stays in the box), and when anything else in the world names its file or a registered folder that holds it (save a new version instead). With no version yet the button reads "Write the first version". Under "More", "Remove this version" (any version but the current one) and "Remove older versions" delete the files, after a copy of each and of the ledger as it was is kept (Backup, below); if the copy cannot be written, nothing is removed. The words an edit in place replaces are kept the same way. Both are put back by Undo (below). Exactly the versions the dialog lists are removed: when they changed meanwhile it is refused, and you look again. A file still used elsewhere, outside the project, whose name reads as a key, or that could not be deleted stays where it is, and the message says so. Removing, and saving over an approved or rejected version, are refused while a conversation turn runs; a turn itself edits only a version that waits on a verdict.

"Wipe the idea" (script, song brief), under "More" too, offered with the current version on screen, removes every version and deletes their files after one confirmation, with the same copy kept first. Scenes, beats and plans made from it stay. The column is empty again and the next version number counts on. A note typed with "Save" shows under the version's note with its date.

## Comparing two versions

"Compare versions", under "More" on the idea, the script, the song brief, a scene's beats and plan, and a job's prompt, once there are two. The version before the current one stands left of the current one, or the version on screen when that is an older one; either side can be any version. A changed line has its changed words underlined (its changed sentences, when it is over 1,000 characters), an added or removed one stands alone, a sign between the columns says which, and a long run of unchanged lines folds to one line that opens. A list that was renumbered keeps its lines together. A version whose file is gone says so. It reads only.

## What the draft assumed

While the current idea, script or beats list waits on a verdict, a card above it lists each line its draft marked `[added]` and each open question, with Accept and Strike. Nothing changes before Save, and what is left unpicked stays marked. An accepted line loses its mark. An accepted question stays in the text as open, marked `[left open]`, and is not asked again. A struck line goes by itself: what stands under it stays (a struck scene heading leaves its lines), the card says how many lines that is, and the list it was in is numbered again. Save changes the idea or the script itself, so Undo takes it back; for beats it writes a new version, with the count and the structure's beat numbers following. It is refused when the text changed meanwhile, or when a part of the structure would hold no beat.

These are not verdicts: the version still waits, and the lines are not in the "Waiting on you" count. A plan and a prompt have no card: a plan copies the marks of its beats, which are settled there, and a prompt holds none.

## Draft buttons on an empty step

Where a step holds nothing and the step before has something, a button asks for a first draft: the idea from the background or the film's about line, the script from the idea, the scenes from the script, a scene's beats, a scene's plan from its beats, the asset list from the script or idea, and a prompt from the storyboard. It sends `Draft the routine <name> for <id>.` as a Do turn in the world conversation. The turn reads the routine and `pipelines/film/routines/CONTEXT.md` (A first draft), takes the recommendation instead of asking, registers what it writes as pending and says what it assumed. It can register story, script and beats versions and plans, add and set scenes, add cast and places in words (a missing sheet or plate is wanted by itself), list other wanted pictures, add draft jobs and write a package. It cannot give a verdict, remove anything, make a job final or start a run. It shows as any turn does, with Stop. A press while a turn runs is held as the next message (a routine's button too); when one is held already it waits in the conversation's box. A second press of the same button while its draft runs or is held sends nothing, and a draft for a step that has filled meanwhile is refused.

## Storyboard: continuity

Under a scene's head, "Continuity" holds its time of day, the props nobody carries and, for each cast member in its shots or lines, wardrobe, props and injuries. "Add someone" takes in a cast member that no shot or line of the scene names. A job's page on Shots shows the same beside the prompt, a line each, to read only. The folded line says how many contradictions there are. Each is named with both scenes and both values, and is listed with what is out of date on the film's page.

- A value is held against the last earlier scene of the same film that says something of the same thing. A scene that says nothing is not held against anything: write "none" for no props or no injury left. Case, spacing and the order between commas do not matter; other words do.
- A time of day contradicts when it runs back within the day (dawn, morning, noon, afternoon, dusk, evening, night). "A new day" on the scene starts another one, and a dawn or morning after a night is the next day by itself. A turn may set it when the script says so. It speaks for the hour only: another coat is still named.
- Props nobody carries are held against the last earlier scene in the same place (the shots' location). With no place on the shots nothing is compared.
- In Edit, "why it changes here" makes a change one that is meant, and the contradiction goes. That is the director's: a turn fills in values and never says why. A new value drops the old reason, and the form says so; the same words in another case or order keep it.
- Nothing is refused for a contradiction. With nothing said and a script there, a button drafts the film's continuity from it.

## Assets: state, locks, wanted

- **State.** A cast member, a place and a library entry are `draft`, `tested` or `locked`. `tested` records the evidence. `locked` and unlocking are the director's own acts; a locked thing refuses a change of its files and removal until the director unlocks it.
- **Locks.** A lock is exact words that go into every prompt they apply to, unchanged: a lens, the light, a voice, a behaviour. A final whose prompt lacks an applying lock's words shows a notice; it is not a gate.
- **No picture yet.** A cast member needs only a name, a place a name and words. Until one has its sheet or plate, its card says so and Wanted lists it first, with its words and the library entries that name it; a picture dropped there becomes its sheet or plate, never in place of one that is there by then. One whose file is gone is listed again and says so; a locked one says to unlock it first. A place without its plate stays a draft. Readiness counts the picture as missing in each shot that names it.
- **From a real game or world.** Edit on a cast member, a place or a library entry takes the name of the real game, product or world it belongs to, and its source pictures from the library. Its card then says "real, from <name>" with those pictures, or "no source picture yet"; a wanted picture that names it lists them to attach; the world page lists every source with its designs (`#/p/<world>/sources`). A conversation turn is told the source. It may fill an empty description, height, sheet or plate once a source picture is named, and is refused, with the reason, another one, another LoRA or prompt, other words on a source picture, a lock of the design, a removal, or taking the mark or a source picture off; it marks a design that has words or a picture only with a source picture. The director changes any of it by hand. A job or shot that uses such a design with no source picture says so as a notice. A picture stays in the library while it is a design's source picture.
- **Wanted.** A picture that does not exist yet is entered with its prompt and its route (Krea 2 on this PC, or Nano Banana 3 by hand in Google's app). The page offers the prompt to copy and takes the finished file. No code calls Google. A wanted entry stays a draft and is never sent with a job until it is filled.
- **Readiness** asks nothing new of a draft. It lists what a shot's final would need and reads a lock that does not exist as "none yet".

## Shots: one job, any model

A job's Package has one line, "Models": what the job is aimed at, and how many problems it has on each model the platform knows (Seedance 2.5, paid; H3, on this PC). The same line says when a take would pass the job's cap or its film's budget. It opens on a click: what both refuse alike, then a card per model with what stands against a take of this job on it, what would be left behind (a guide video, a chain, a size), how many of its prompt rules the prompt breaks, and about what a take costs. "What it takes" opens its capabilities, the same questions for each. Nothing is checked, priced or sent by it.

- **One count.** The number on a card is its whole list: the model's own problems, those on both, and the prompt rules a paid take is refused for. "Problems" in the Package is that same list for the model the job is aimed at. The run section below still says what the run itself finds.
- **"Aim the job at it"** sets the job's Target, the field of the job's form. The route follows it, and a first aim at H3 sets how H3 works from the job's references: from a first and a last picture, from a first one, from reference pictures, or from the prompt alone. It changes nothing else, and nothing is sent. A model that refuses something can still be aimed at. While a run of the job is going its model stays, here, in the form and in a revert.
- **A hand-written job.json** is what a paid run sends, not the job's own fields. The Seedance card then gives that file's length, size, route and price, says so, and says what a run would refuse in it; the H3 card lists the files that would stay behind.
- **A job.json the platform wrote** is never run once the job has changed (another model, length, reference): a draft and a final are both refused before anything is uploaded, with what changed, until Write package writes it again. One with the platform's mark (`written_by`) counts as its own, also when edited by hand: take the mark out to keep it yours.
- **A take is the model's that made it**, whatever the job is aimed at by the time it arrives, and it remembers the prompt, files and length that were sent, also when it is fetched after the job changed. The routes `replicate` and `wavespeed` of the paid runner make Kling 4.0, so a hand-written job.json that names one is said to, on the card and on the take. A draft take of the other model is listed as out of date and stays a draft when the job is made final.
- The price is the one in the hand-written file, else the rate on file, with a guide video counted as long as the take; the check prices the real one.
- One home: `scripts/film_production/targets.py`. A model is a row of `TARGETS` with its capabilities, an adapter in `ADAPTERS`, and its name in `fp.TARGETS`; no page names one. A turn reads the same with `fp package <p> <jid> --models`.

## Shots: the prompt check

A job's Package ends with its current prompt against the director's prompt laws, as a checklist folded to one line with the count of broken ones; it opens on a click. A law is kept, broken or not judged; one that is only a word list says "none found", which is not "kept". A broken law names each line that breaks it, with the words there; something missing names the line it should follow. Nothing asks for it: it is read again with the page. With a hand-written `job.json` the file it names is checked, the one the runner sends; a prompt whose file is gone says so.

- **The laws are notices.** No buzzwords, only what a camera sees, one camera job per shot, a closing line that keeps wardrobe, props, layout and light, audio on purpose, no dead time, exact length, lean, the positive state. They refuse nothing, on a draft or a final.
- **The Seedance grammar** is listed apart, for a Seedance job: a paid take is refused while one of its lines is broken, as before. A job whose hand-off sheet cannot be read, or whose clip no `jobs.json` names, breaks its line on the sheet's moves: it is never passed as "nothing to check". A variant's job is held to its parent's sheet.
- Where that grammar decides otherwise (it asks for a paragraph of negatives and sets no length cap) the law says so and is not judged. What no text check can judge says "Yours to read".
- Spoken words and words in quotes are not judged.
- One home: `scripts/film_production/prompt_lint.py`. A turn reads the same lines as notices of `fp package <p> <jid>`.

## Pick: where a rejected take goes back to

A rejection can name what was wrong (identity, place, look, voice, acting, staging, camera, something missing, pacing, an artefact, sound, other). Each names the step and the thing the work goes back to, with a link (`craft/take-symptoms.md`; the house fix ladder in `pipelines/film/rules.md` decides). Two rejections with the same cause since the last approved take raise a notice on the job: change the asset or the plan, not the prompt again.

## Forms

Every field the director may set has a form, opened from an Edit or Add beside the thing itself, and works with the conversation closed. A form calls one field operation (`POST /api/projects/<p>/set`), which runs the ledger command; a refusal is the tool's own sentence beside the field; a save shows each field before and after. "Review ramifications" on a save asks Claude what the change touches. Computed fields are shown and not editable. The audit of field against form is re-run when a field is added (`ledger-schema.md` is the list of fields).

## Activity: who changed what, and Undo

Every item in the ledger has an Activity button beside Discuss: the world, a film, its idea and script, the song brief, a scene, a rung, a shot, a job, a take, a cast member, a place, a lock, a library or wanted entry, a line, a sound, a scene's timeline. It lists the item's changes and those inside it, newest first: You or Claude, when, what was logged, each field before and after. The world's lists everything.

- **Undo** first shows what goes back, over the whole change (of a text its words, side by side), then "Put it back" does it as a new change, which can be undone too. It is the director's act: a turn may read the history, never undo.
- **Undo the last change** is in the world menu, for the whole world, and under "More" on the idea, the script, the song brief and a scene's beats and plan, for that one. It takes the newest change that stands, so pressed twice it goes one further back. When that one stays on record (a spend, a run), it offers the newest one before it that can be undone, and names the one it passed over.
- **An edit in place and a removed version** go back with their words, from the copy kept before them. Not when the copy has gone after its time, or was never made (an edit from before 2026-12-22); not over words written into the file outside the ledger; and not when a later version is current by now: it names the change to undo first. The old words of an approved version come back waiting for a verdict; undoing that undo brings the approval back too. A removed version comes back beside the one that is current by then.
- **What stays.** A take, what was spent, a review report, a job that was run, and the prompt version or picture a take was made with say so in place of the button. An undo is held to the same rules as the commands: one that would leave what a command refuses, or undo something decided again since, is refused and names what is in the way.
- **What does not come back** is said before the press: a picture or voice file that is gone, a voice run and its cost.
- **Where it shows.** A scene's move is in both films' lists; a flag is in the list of the thing it is about.
- **Files.** But for those two, an undo changes the ledger, never a file. A version it takes away keeps its file, and its number is not used again, also when its job or scene is made again.
- **Not in it:** a note a turn wrote over directly, and what the take log holds (caps, a test take's judgement). Changes made before 2026-12-22 are listed on the world without who made them, and cannot be undone.

## Spend

The Spend section of the world page (`#/p/<world>/spend`): each film against its budget, its jobs with takes, dollars and cap, the costs that belong to no film's job, and the time spent by the runs the desk has timed (a stand-in's apart). It adds up what is on record, each once: the ledger's takes and costs, and two kinds of take the ledger does not hold, each on its own line. Those are a take only the take log has (a test) and a paid request that was sent and is not in the ledger yet. Both count against the film's budget where the job belongs to a film. A take with no price on record is counted as not priced, never as free; a charge written down nowhere is not in it. "Over" is told to the cent.

## Backup: archives, and what is kept before a removal

Both are in `backups/<world>/` beside `projects/`, on the same disk and not in the repository. The Backup section of the world page lists them.

- **An archive** is one zip of the world's whole folder, read back before it gets its name. "Open an archive" (All worlds, or the world's own list) unpacks one as a new world; it never writes over a world. A zip from another disk is put in `backups/` first. The world's title is the saved one.
- **What an archive leaves out** is named on its row and before it is opened: a file whose name reads as a key or a secret (`fp.KEY_NAMES`, the names a turn may not read; pictures, video, sound and documents are spared), a link to another folder, and a file the world uses from outside its folder. A file or folder that cannot be read stops the archive, with its name.
- **It waits** for a run of the world and for a conversation turn to end, and while it is saved no run and no turn starts in that world.
- **An opened world** keeps the text of its conversations; each starts a new Claude session on its next turn. A paid request that was sent and never fetched stays with the world that sent it and is fetched there only. To get a lost world back whole, open its archive under its own name.
- **Before every removal** the ledger as it was is copied to `removed/` and the removed thing's files are named: any entry a save takes out, by a form, a command or a revert. Most removals leave the files in the world, so they are only named; removing a version of an idea, script or song brief deletes its file, so that is copied too. If the copy cannot be written nothing is removed. A field that is cleared removes nothing. "Put back" on its row, or Undo in Activity, puts a removed thing back.
- **An edit in place** keeps the words it replaces in the same store; the section counts them in one line.
- **They go for good** after the time in World settings, "Keep removed things for (days)": 30 when it was never set, 0 for good. Each row says when. They are emptied with the world's next change after that, and Activity says what went; reading this section empties nothing. A new time counts from the day it is set for what is kept already, so a shorter one takes nothing at once. A time that cannot be read empties nothing. The time is the director's to set, not a turn's. Archives are never emptied.
- The section says what `backups/<world>` holds in all.

## Edit list

"Make the edit list" on the Cut page gives the film's cut as CMX 3600 text (`.edl`), saved by the browser. It holds what "The cut" plays: scenes in order from 01:00:00:00, each approved take at its job's place, the laid sounds cut to their scene. The page says what it leaves out: a span with no approved take, a muted sound, a sound past the three tracks the format has beside the takes' own, a file whose length cannot be read. An approved take that is not on the cut is named with the reason: a draft job, a job cut from a blockout that is not the approved one, shots with no times, a missing file, a newer approved take of the same job. A sound's level is only a comment in it. It names files by where they are now, copies none and renders nothing.

## Runs

Four kinds, each started only by the director on the desk: a paid Seedance take, a local H3 render or chain, a Gemini review of a picture or video, spoken lines through ElevenLabs.

1. **Before any click** the run section says what would be sent: the prompt version and whether it is the approved one, the route, every file with its size (or that nothing is uploaded), and what would be written.
2. **Check** (free): the tool's dry run and a price or a cost that holds for a few minutes and only while the job's files stay as they were. The paid check uploads the job's reference files to the provider; its button says so. Cost and Time are shown before Start on every run, and a price already on file before the check.
3. **Start**: a paid take asks for a second press on a dialog that names the price, and sends the files that were priced at that price or nothing ("NOT SENT", in the run's lines, when the job was written again in between); a local render, a review and a voice run ask the director to type what the panel names (the job id, the megabytes, the character count). One run at a time per kind.
4. **After**: the desk confirms the result is in the ledger and shows the outcome sentence.

- A **final** runs only what the director approved. An unapproved or edited prompt, a file that changed, a reference added after approval, a changed model, length or setting, or a package that no longer matches the model refuses the check, with the fix. A waiver covers only the rungs it names: on a guided track a waived final still sends its approved clip unless the waiver names the blockout.
- A **draft** runs on whatever exists, with or without a guide clip, and shows the same facts as notices. It goes through the same check, price and cap as a final.
- A job's **grade** is the director's in both directions. Marking a job final promotes only the draft takes made with what the final would send; the others stay drafts and are named.
- No cap, a cap the take would pass, a failed lint: refused. Money rules are the same for drafts.
- **Time** is what past runs took, never an estimate. Every run that ends with a result while the desk watches adds one line to its world's `takes/runs/times.jsonl`. A panel reads the lines of every world on this PC: runs of the same kind and size first, else the others with their size named, else "no run yet". A failed run and a run that ended while the desk was closed are not timed; a stand-in's times never speak for a real tool. Fetching a result, fetching the voices, saving and opening an archive are timed the same way. A conversation turn too: the line under the mode chips says what the last turns in that mode took, and that a turn uses the Claude plan. What belongs to no world is kept in `projects/.film_desk_turns/`.
- **A film's budget** is what the director means to spend on it: its takes, those the ledger does not hold yet included, plus the costs that name its jobs. The panel and the last dialog say when a take goes over it. It warns; only a job's cap refuses. A conversation turn cannot set or clear it.
- A run outlives the desk; a desk started while one is going shows it as running. A request sent and never fetched blocks a new take of that job until it is fetched: no new charge.
- A provider's own reply text never reaches the page; the desk's log holds it.
- The runners started by hand still do not check the cap: that ruling waits (`pipelines/film/references/craft/ownership.md`).

## Run queue

`#/runs`, from the world menu, which says how many jobs are in it. A job is added from its Run section on Shots ("Add to the run queue"), or from what is out of date. One that cannot run at all is refused with the reason; so is one whose own run or fetch is going, until that ends.

- **It is an order, not a go.** Nothing in it starts by itself. Check opens the job's own check, for a paid take on Shots; its price, cap, gate and second press are the same as without the queue, and a price that ran out is asked for again.
- **A row** says the cost on file, the time such runs took, and for a paid take the film's budget with a take that is going and what is queued before it, each counted once. One take or render runs at a time, and none is checked while a conversation turn runs or a world is being saved: the page says which it is.
- **A row leaves** when its run ends with a take, wherever that run was pressed. A run that ends without one leaves the row with the reason; so does a paid request that still has to be fetched.
- **What the ComfyUI canvas holds.** ComfyUI keeps only its last job's results. When that job was sent from its canvas, the queue and the check of every local render say that the render replaces them, and since when they are there. The start asks again, and is refused while ComfyUI has any job, or when a canvas job ran after the check; the render is then prepared again. When ComfyUI answers but cannot say what it holds, the check says that, and a start whose check did not say it is refused. One gap stays: a canvas job that starts in the last moment, after the desk's look and before the tool queues its own, cannot be caught; the render then waits behind it and replaces its results.
- It is kept in `projects/.film_desk_turns/takes/runs/queue.json`, 100 jobs at most. A file that does not read is set aside beside it at the next change.

## The conversation

- Each message is one unattended Claude Code run on this PC's login, resumed by session id. Four ways to ask: Ask changes nothing; Review reports facts against the plan and rules; Revise makes a pending version or a proposed change; Do may take the free steps. A turn is told the world, the film and the step it was opened on.
- **While a turn runs**, one line under the messages says what Claude is doing (reading a file, updating the shots, thinking, writing the answer) and for how long, with Stop. It is on the panel of every conversation and world, and names where the turn runs when that is not the one shown, with Go to it. Stop ends the turn; what it had already changed stays. Where the panel is not on screen (Waiting on you, Health, the list of worlds, the panel hidden, a narrow window) the same stands in the top bar with Stop, and a press on it opens the conversation; it takes the place of the tool list there. Nothing the desk does by itself opens another conversation or moves the cursor or what is typed: a ramifications review a ticked box asks for runs in its own conversation, unopened.
- **The next message.** What is written while a turn runs is held above the box (Send next) and sent in its own conversation when the turn, and its ramifications review if ticked, has finished. One is held per world, with Edit and Remove. After a stop or an error, or when Claude has just proposed a change or a learning there, it is not sent by itself and says why. One that was not sent is also named in the top bar while the panel is not on screen, and on the panel in another world. A message the desk refuses goes back into the box with its mode; when something else is typed there, it is held instead. A turn and the message held behind it live on the open page: closing it or loading it again ends both, and the page asks first while a message is held.
- **A verdict is on the words that were read.** Approve and Reject carry the mark of the version as the page showed it, on every page and by key; when it was rewritten meanwhile, by anyone, the verdict is refused and the version is opened again. A turn's edit in place carries the same mark, so it never lands on words the director saved while it ran; and a turn's file tools cannot write a text version at all (idea, script, song brief, beats, plan, prompt): it hands the whole words to the ledger tool, which names and writes the file, never over one of the director's.
- **A turn cannot run a command.** It has no shell, no web fetch and no connector. It can read its own project folder and the film documentation folders, edit the project's notes (`notes.md`, `notes/`), and call three fixed tools: the ledger command (which also takes the words of a text version), the learnings inbox, the beats check. It cannot read the rest of the workspace, so key files are out of reach whatever they are called.
- **The director's acts are refused to a turn** by the tools themselves and again by the server while a turn runs: a verdict, a gate, a job's grade or a waiver, a cap, a ruling, locking or unlocking, changing or removing a locked thing, making or removing a variant, replacing the words or picture of a design marked as from a real game or world, writing or removing a lock of one, dressing one in a scene with no source picture or in other clothes than the scene has, closing a flag or a learning, removing a version or saving over one that was approved or rejected, an undo, how long removed things are kept, and every run. A note a turn leaves when it works ahead is recorded as Claude's.
- A turn hands a run over with a button ("Check local render: j1"); the press and everything after it are the director's.
- A change a turn makes appears as a card (before, after) and the screen follows it. A learning a turn proposes waits for the director.
- The desk pastes the house rules and the film pipeline's entry pages into every turn, since a turn cannot reach them itself.
- Discussions are kept in the project, one file per item, added to and never rewritten.
- What remains open by design: a turn can shape a job (prompt text, references, settings) before the director presses. The run section's "what would be sent" and the final's approval check are what stand in front.

## Rules built in

- **Writes go through the tools.** The server never writes a ledger or a take log itself. `fp` holds a lock while it writes.
- **The director's click is the director's word.** Verdicts, caps, labels and what changed are never prefilled or written as a side effect.
- **It never judges.** No quality words: facts, and the verdicts the director gave. Review of pictures and video is Gemini's report, shown as facts.
- **This machine only.** Phone review is a second listener with its own short list of answers (above). The desk itself binds 127.0.0.1, checks the Host header, takes writes only from its own page, serves media only from inside the workspace, never `_archive/`.
- **Health looks, it never runs.** A key is looked for by name, never opened. A service on the internet gets one connection opened and closed: no key, no request, no charge. Replicate's key belongs in `pipelines/film/tools/replicate_token.txt`, beside fal's `fal_token.txt` (or in the variable `REPLICATE_API_TOKEN`); one left in the ComfyUI workspace is not looked for. ComfyUI is asked for its queue. Claude Code, the reviewer, ffmpeg and Blender are looked for on this PC and not started, so whether a login or a key is accepted shows only when it is used.
- **Never raw error text.** A failure is one plain sentence; the log has the rest.

## Changing it

- Server: `scripts/film_production/desk/server.py`, stdlib only. Reads import `fp`, `takes`, `beats_check`; every write is a subprocess call. A read for one film takes `?film=<id>`. How a turn is launched and what it may touch is `claude_command`; the turn's tools are `scripts/film_production/desk/fp_mcp.py`. Change either only with its tests, the probe and an adversarial review.
- Runs: `scripts/film_production/desk/runs.py`, the only code that starts a tool with `--go`. Same rule.
- The run queue: `scripts/film_production/desk/run_queue.py` keeps the order and starts nothing; `comfy_canvas.py` beside it reads what ComfyUI holds.
- Health: `scripts/film_production/desk/tool_health.py`. A new tool gets a row there; the paid routes' key names and addresses are copied from the runner and a test holds them together.
- Phone review: `scripts/film_production/desk/phone.py`; which address is the home one, `home_net.py` beside it. An answer to a phone is added there by name, never by letting a phone into the desk's own handler, and only with an adversarial review. Its tests and the scratch desk stay on 127.0.0.1.
- What is out of date and what a redraft is told: `scripts/film_production/desk/redraft.py`; the page's section is `outofdate.js`.
- What the jump box finds: `scripts/film_production/desk/finder.py`.
- What a draft assumed: `scripts/film_production/desk/assumed.py` (finds and settles the lines), `static/js/assumed.js` (the card). The marks are the first-draft routines' own.
- Two texts side by side: `scripts/film_production/desk/compare.py` (the lines), `static/js/compare.js` (the page).
- Page: `scripts/film_production/desk/static/`. `main.js` is the shell and the router; `nav.js` builds every address; `filmstrip.js` and the views folder's `film.js` are the strip; one file per page in the views folder (`world`, `idea`, `script`, `storyboard`, `assets`, `shots`, `pick`, `cut`, `platform`, `health`, `waiting`, `queue`); `forms.js` holds every form; `verdicts.js` the dialogs for a verdict, which every page that takes one opens; `keys.js` the keys and the marks a page puts on what they act on; `jump.js` the jump box; `activity.js` the Activity dialog; `phonedesk.js` the phone review dialog, `phone.html` and `phone.js` the phone's own page; `backups.js` the Backup section and "Open an archive"; `runs.js` the run section; `claude.js` the conversation, `nextmessage.js` when the message held behind a turn may go. The page never decides whether a job can run or by which route: the server says. An item's buttons come in one order: Edit, Flag, Activity, Discuss.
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
