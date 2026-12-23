# Film platform: what it can do

Kept by the platform specialist. Three grades, stated as facts: **proven** (a real run did it on this PC), **built, unproven** (it passes its tests against stand-ins; no real run yet), **not built**. Update a line only when its grade changes, with the date. Last full pass: 2026-12-21.

## The model and its commands

| Capability | Grade | Note |
|---|---|---|
| One ledger per world: its films (each an idea, a script, scenes, shots, jobs, takes) and what they share (cast, places, library, locks, sound, lines, learnings, flags, reports, money) | built, unproven | Schema v5, 2026-12-21. An older ledger reads as one film and is rewritten only on its first write. Dragon Waltz (a v3 ledger) reads unchanged; no world has been written in v5 yet. |
| A film made again as a variant that names its parent; neither changes the other, and takes and spend are counted once; removed whole again while none of its jobs was run | built, unproven | 2026-12-22. Clicked through on the scratch desk. |
| Wardrobe, props, injuries and time of day per scene, a contradiction between two scenes flagged with both named, all of it beside the job's prompt | built, unproven | 2026-12-22. Clicked through on the scratch desk. Compares words, not meaning: "grey coat" and "gray jacket" read as a contradiction. Drafting it from a script has not been tried with the real Claude. |
| A film's place among the seven steps; readiness by shot (what each shot needs, what exists, the earliest missing thing) | built, unproven | 2026-12-21. `fp ready`. Asks nothing new of a draft. |
| Asset state (draft, tested, locked) and verbatim locks (lens, light, voice, behaviour) | built, unproven | 2026-12-21. Locking and unlocking are the director's. A lock missing from a final's prompt is a notice. |
| A cast member or place in words alone, listed as wanting its picture and counted missing until it has one | built, unproven | 2026-12-22. Clicked through on the scratch desk. |
| A design marked as from a real game or world, with its source pictures; a conversation turn that would replace its description, picture, LoRA, prompt or mark, write or remove a lock of it, or dress it in a scene without a source picture, is refused with the reason; a shot or job that uses one with no source picture says so | built, unproven | 2026-12-22. Clicked through on the scratch desk; the refusal is tested on the turn's own tool, no real turn has met it. The pictures are not sent with a job by themselves: they are attached as references as before. |
| A wanted picture with its prompt and route, filled by a file | built, unproven | 2026-12-21. Routes: Krea 2 on this PC, Nano Banana 3 by hand. |
| Every picture keeps what made it (prompt, look, settings, seed, route, references); another like it, or its look on another subject, from that record | proven | Tried on 2026-12-22 with real renders: the record held the recipe as sent, and "Another like this" made one with a new seed. The look on another subject was tried on stand-ins only. Pictures brought in as files read "not recorded". |
| A Krea 2 prompt written in nine fields in the guide's order, filled in from what the world says, sent as one prompt | built, unproven | 2026-12-22. The field hints are read from the ComfyUI workspace's Krea guide. |
| A Krea 2 prompt checked against the Krea guide, the failing field named, before it is sent; a draft written by Claude against the same guide | built, unproven | 2026-12-22. The rules are written from the guide by hand; a guide whose list changes is said, and the rules then need a look. No draft by the real Claude yet. |
| A rejected take names what was wrong and where the work goes back to | built, unproven | 2026-12-21. The fix ladder in `pipelines/film/rules.md` decides. |
| Work in any order with no approvals: the newest version is the one in use, an earlier one is one press away, "Keep this one" is an optional mark; a draft or a final starts on one press with its cost on it, and what is missing or changed is listed beside the button | built, unproven | 2026-12-22. Clicked through on the scratch desk from an empty world to a started final, with a stand-in for the paid tool; no real run has been started this way. |
| "What no longer agrees" after a change (`fp affected`) | built, unproven | Ran read-only on Dragon Waltz: 9 facts. |
| A job compiled into a package for Seedance or local H3 | built, unproven | |
| A job's prompt checked against the director's prompt laws, each broken one with its line | built, unproven | 2026-12-22. Clicked through on the scratch desk and read over 26 earlier prompts. A word list and simple grammar: it can miss, and it can name a line that is fine, so a law that is only a word list says "none found", not "kept". Notices only. |

## Runs (each starts only on the director's go)

| Capability | Grade | Note |
|---|---|---|
| A paid Seedance take through the runners | proven outside the desk | Dragon Waltz takes were made this way. From the desk's button: built, unproven. |
| A Seedance job with no guide clip | built, unproven | 2026-12-21: a draft or a final, on any track; a guided track says that the clip is missing. No real run yet. |
| A draft priced and run from the desk | built, unproven | 2026-12-21. Same check, price and cap as a final. |
| A still through Nano Banana 3 | by hand | The platform writes the prompt; one press copies it and opens a folder with its references, numbered (built, unproven, 2026-12-22: the press opened no real folder yet); the director runs it in Google's app and drops the file in. The references include the source pictures of a real design. Calling it from code would bill an API key per picture: not built. |
| A wanted picture made on this PC with Krea 2, from the desk | proven | Tried on 2026-12-22 from the scratch desk: five pictures, 8 to 55 s (the first loaded the model), each at the size asked for; a sixth stopped while it ran, and only that job ended. One press when nothing would be lost, the card still holds and none like it is on record as over five minutes. Words only: no reference is sent. A ComfyUI closed or restarted during a run was tried on the stand-in only. A job started on the canvas in the moment between the last look and the sending is not caught. |
| A cast member's missing sheet or a place's missing plate made in one press, its prompt from what the world says | built, unproven | 2026-12-22. One plate was made with real Krea by the same tool; the press itself was walked on stand-ins. |
| Several of one wanted picture made on one press, side by side; keep, remove, more like one | proven | Tried on 2026-12-22 with the tool: two of one place, 24 s each, then one that starts from the first (60 % repainted, 29 s). Keep, remove and the page were walked on stand-ins. |
| A new look made from a picture that is there, on this PC (Krea identity edit) or by hand | proven | Tried on 2026-12-22 with the tool, one picture of a place: 1280x736 in 50 s; asked for four glass bottles in place of the clay bowls, it shows three. Not tried on a person yet. The by-hand route was walked on stand-ins. |
| A ComfyUI recipe opened as a look; a desk picture opened in ComfyUI with its graph | built, unproven | 2026-12-22. Of 3251 Krea recipes on this PC 3250 read as looks; one takes its negative prompt from another node and is refused. A real picture's graph was the same as the one its saved look builds; no file has been dropped on a real canvas yet. |
| Saved looks: the world's, a film's, one picture's; model build and LoRAs picked from what is installed, trigger words added | proven | Tried on 2026-12-22: one picture's look with one LoRA, its trigger words sent first. A world's and a film's look were tried on stand-ins only. Read only from the real folders: 24 Krea builds, 857 Krea LoRAs, 475 with trigger words on record and 50 whose notes are not clear about them. |
| One local H3 job, up to 15 s | built, unproven | Needs one real render. |
| A chained H3 run, 2 to 6 segments (16 to 44 s), through the long-take runner | built, unproven | The long-take runner itself has not completed a real GPU run (`pipelines/long-take/procedure.md`). |
| Re-rolling one segment of a finished chain | not built | A changed seed is a new run. |
| A job that starts from an earlier take's frames | not built | A chain is the built way to hold continuity. |
| A Geiru chain | not built | Started by hand in ComfyUI (`map/h3/geiru.md`). |
| Spoken lines through ElevenLabs | built, unproven | Needs the owner's key file (elevenlabs_key.txt in the film tools folder) and one real line. The desk's Speak these lines asks for the character count typed back before it starts. |
| Music | by hand | The platform writes the brief; the director makes the track and drops it in. Suno has no public interface. |

## Review

| Capability | Grade | Note |
|---|---|---|
| Gemini reads a video file with its sound (Antigravity tool `agy`, the owner's plan login) | proven | 2026-12-20: a 6 s take (2.4 MB, 41 s) and an 8:45 clip (40 MB, 8 min). The tool is at `%LOCALAPPDATA%\agy\bin\agy.exe`. |
| The desk's Review with Gemini (brief compiled from the plan, report kept on the item) | proven | 2026-12-22, on made-up material: six real sends started by hand with the desk's own review command, five came back with a report, one was cut off by a time limit. The press on the desk itself and a take of a real film: not yet. |
| A take's review against its references: the sheets, the plates and the shot list go with it, listed before the press | proven | 2026-12-22, on a made-up take with one sheet and one plate: the report compares the take with both. |
| A review's facts as flags on the shots, each with its time, its kind and what was seen; what does not fit stays text | proven | 2026-12-22, on made-up material: two takes and a cut kept to the form. No flag was wrong in what it saw; sound was rough in time and in words. |
| Takes of a shot side by side on one clock, Gemini's facts and the director's verdict under each | built, unproven | 2026-12-22. Tried on test patterns in the browser, not on real takes. |
| A reference clip's arc as the start of a story: Gemini reads the clip, Claude writes a new version of the idea from that read, in one go from the Idea step or the clip's entry | built, unproven | 2026-12-22. The real tool read one made-up clip; the turn that writes the idea ran as a stand-in only. |
| A sheet, a plate or a library picture put into words by Gemini, shown beside the present description, saved on one press | built, unproven | 2026-12-22. The real tool described one made-up sheet in the form asked for; saving it was clicked through with the stand-in. |
| Gemini's plan on Health: the last used-up refusal, and how many reviews went through since | built, unproven | 2026-12-22. Read off the desk's own run logs; no real refusal has been met on the desk yet. |
| Claude reviewing pictures or video itself | not offered | The director's ruling: Gemini reviews pictures and video. |

## The desk

| Capability | Grade | Note |
|---|---|---|
| World page, the film's strip, and a page per step (idea, script, storyboard, assets, shots, pick, cut); platform; a discussion on every item | built, unproven | 2026-12-21: clicked through on the scratch desk with stand-in tools. No real film has been taken through it. |
| A form for every field; flags, learnings, lines, the package, the platform inbox | built, unproven | 2026-12-21. |
| The conversation leading: change cards, the screen following, routines by name, a button handed over for each run | built, unproven | 2026-12-21. Routine files: `pipelines/film/routines/CONTEXT.md`. |
| Review of ramifications on save | built, unproven | 2026-12-21. |
| A running turn shown on the conversation panel, and in the top bar while the panel is not on screen: what Claude is doing in plain words, for how long (panel), Stop; one next message held and sent when it ends | built, unproven | 2026-12-22. Clicked through on the scratch desk with a stand-in turn; the words have not been read off a real turn. |
| Activity on every item: who changed what (you or Claude) and when, before and after; Undo puts a change back as a new change, any one from Activity or the last one that can be undone from a menu | built, unproven | 2026-12-22. Records from that day on. A take, a spend, a review report and a job that was run stay. A turn's edit inside a note and the take log are not in it. |
| Idea, script and song brief: edit the version in use in place, remove one version, the older ones or all; a copy is kept before a removal | built, unproven | 2026-12-22. Clicked through on the scratch desk. Both are undone while the copy is kept. |
| What was removed or edited over goes back from Undo or from Backup, and goes for good after a time each world sets (30 days when not set; archives are never emptied) | built, unproven | 2026-12-22. Clicked through on the scratch desk. It goes with the world's next change after its time, and Activity says so. |
| Compare two versions of an idea, script, song brief, beats list, plan or prompt side by side, changed lines marked | built, unproven | 2026-12-22. Clicked through on the scratch desk. |
| A first draft from a button on an empty step: idea, script, scenes, beats, plan, asset list, prompt | built, unproven | 2026-12-22. Clicked through with a stand-in turn; no real turn has written one. |
| What a first draft assumed: each added line and open question of an idea, script or beats list on a card, accepted or struck | built, unproven | 2026-12-22. Clicked through on the scratch desk with texts in the routines' form; no real draft has been through it. |
| Session notes: paste a game session, get films and scenes ticked to be made in one save, and a drafted change to the campaign file shown beside it, written on one press | built, unproven | 2026-12-22. Clicked through on the scratch desk with invented notes and a stand-in turn; no real turn has drafted from notes, and no real campaign file has been written. The notes and the campaign file are in nothing that goes to Google; what was made from them goes like any other text of the world. A picture's copy for a review goes without the words ComfyUI writes into the file. |
| A world saved as one archive and opened again as a new world; the ledger copied before every removal, with any file the removal deletes | built, unproven | 2026-12-22. Clicked through on the scratch desk; no real world has been saved yet. On the same disk as the worlds: a copy on a second disk is made by hand. |
| A film's cut as an edit list (CMX 3600): picked takes and laid sound, with what it leaves out named | built, unproven | 2026-12-22. Not opened in an editing program yet. Nothing is rendered. |
| Waiting on you: the takes to pick and the runs that failed or are paid for and not fetched, of every world and film, on one page, its count in the top bar; approve or reject a take there, a rejected one naming what was wrong | built, unproven | 2026-12-22. Clicked through on the scratch desk's two worlds; no real world has been ruled on there. |
| Find and go to (J): every film, scene, shot, job, cast member, place, take and version of every world; keys A, R, N, P for approving and rejecting a take, next, previous. A key only opens the take's dialog | built, unproven | 2026-12-22. Clicked through on the scratch desk's worlds; not used on a real one. |
| Cost and time before every press: paid take, price check, local render, Gemini review, voice run, archive. Time is what past runs took, or "no run yet" | built, unproven | 2026-12-22. Timed on stand-ins only; runs made before that day have no time. Fetches and conversation turns too. |
| Review on arrival, a switch per film, off until the director turns it on: each take and picture they add goes to Gemini by itself, one at a time; it stops at a used-up quota, a lost sign-in, two failures, the director's Stop or an end nobody saw, and waits for Go on | built, unproven | 2026-12-22. Run with the stand-in reviewer only; nothing has been uploaded by it. |
| Gemini watches a film's whole cut with its sound; each shot's time as seen against the plan | built, unproven | 2026-12-22. The join was run on made clips with the PC's ffmpeg, up to 125 takes; the real tool watched one made-up cut. Not known: whether Gemini's times are good to a tenth of a second, from which on the page calls a shot late or early. |
| Run queue: takes and renders of every world in the director's order, each with cost and time; a warning when a local render would replace what the ComfyUI canvas holds | built, unproven | 2026-12-22. Clicked through on the scratch desk; the real ComfyUI was asked what its canvas holds, and the warning named its last job. Nothing in it starts by itself. |
| Out of date, per film and world, and one press that redrafts the texts behind a change, in order, as new versions in use; takes and guides are held for the director | built, unproven | 2026-12-22. Clicked through with a stand-in Claude; no real turn has redrafted a film. The block that lets such a turn write only its new files is tested as settings, not on the real tool: turn 13 of `tests/probe_desk_turn.py` tries it and has not been run. |
| A budget per film, and a world's Spend section: films, jobs, caps, other costs | built, unproven | 2026-12-22. Clicked through on the scratch desk. Going over a budget is said, not refused; the job's cap refuses. |
| Health page: each tool live, stand-in or not set up; whether it answers; whether its key is in place; what cannot run now | built, unproven | 2026-12-21. Read on stand-ins only; no provider's address has been tried yet. It cannot tell whether a key or a login is accepted. |
| A conversation turn kept to project edits: no commands, no run, no pick, no change to a kept version, no ruling, no grade change, no locking | built, unproven | 2026-12-21: a turn has no way to run a command, only project file edits and three fixed tools. A probe with the real Claude tool saw six attempts refused. Rebuilt after an adversarial review got past the first guard (a list of blocked commands). |
| Gemini answering Ask and Review in the conversation, read only, from text the desk sends it | built, unproven | 2026-12-22. Stand-in only: no real message has gone to Google. The tool's settings and the shape of its answers are from its help, its documentation and the words in the program. `tests/probe_gemini_turn.py` proves it, by the director's hand; until then the desk says so. |
| A default model per step, set per world; every reply names its model | built, unproven | 2026-12-22. Clicked through on the scratch desk. Gemini's reply says Gemini: its tool does not name the version. |
| Contradictions between a world's scripts, cast list, places, locks and backgrounds, read by Gemini in one press, each with both places | built, unproven | 2026-12-22. Stand-in only: what the real model finds, misses or invents is not known. The desk checks that the quoted words stand in the text, not that the two disagree. |
| A second opinion from the other model, under any finished reply | built, unproven | 2026-12-22. Clicked through on the scratch desk with stand-ins for both. |
| Speaking to the agent, or hearing it | not built | |

## Never

Animating bodies for a video model's guide; a render, upload or spend started by the agent; a quality verdict from anyone but the director (house rules).
