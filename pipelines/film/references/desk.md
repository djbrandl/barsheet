# Film Desk: the director's app

A local browser app over the film pipeline. An agent fills in the project's data model in conversation; the director can change every field of it by hand through forms; the desk runs the model against the tools only on the director's own press. It keeps nothing of its own except the discussions. Rebuilt 2026-12-21 (the Film screen, forms for every field, four kinds of run, a turn with no way to run a command).

## Start

- The director: `scripts/launch_film_desk.cmd` (any Python 3.11 or later; local rendering needs `comfy_home` set in `barsheet.local.json`). It opens `http://127.0.0.1:8770/`; closing its window stops the desk, never a run that is going.
- A Claude session: the preview named `barsheet` in `.claude/launch.json`. It runs with the live tools: never press a check or a start there. To exercise runs, start a copy with stand-in tools (the tests' builders and `tests/fake_seedance_runner.py`).
- Tests: `tests/test_film_desk.py`, `test_film_desk_runs.py`, `test_fp_mcp.py`, `test_film_production.py`, `test_takes.py`, `test_targets.py`, `test_h3_run.py`, `test_review_run.py`, `test_voice_run.py`, `test_learnings.py`. `tests/probe_desk_turn.py` is run by hand: it tries a real Claude turn against the turn's limits, on decoys.

## Screens

The top bar holds the project menu, the views, the spend and what each tool is wired to. A slim strip of the film stays under it on every view.

| Screen | Shows | The director's writes |
|---|---|---|
| Film | the project's home. One strip across the window in the film's own bars: scenes in order, each current job a stretch on its shots' range, each showing the furthest picture made for it (words, still, pre-vis, blockout, take). Above it one sentence: what waits on the director, or what is running, or the next step; and planned length against the target. Below: the whole film (waiting, out of date, flags, learnings, project facts) or the selected stretch (picture, has, lacks, earlier tries, the text to read, its shots, references, lines, sounds) | verdicts; every Edit and Add below |
| Editor | the whole project left to right: one column per scene, one row per part | the same forms |
| Story | the story, script and song brief, by version, with the routine buttons | new versions, verdicts |
| References | cast with voices, places, the tagged library, an inbox | uploads, tags, descriptions, voices |
| Storyboard | one scene: rungs, structure, shots, notes, history | scene and shot forms, boards, notes |
| Takes | a job: its package, what a run would send, guide and take in sync, spend against the cap, the run section for its target | job form, references and roles, grade, verdicts, caps, a run |
| Timeline | one scene's cut on a time axis with sound, and its spoken lines | sounds, lines, notes, a voice run |
| Platform | the platform inbox, the capability list, the rules | a ruling on each learning |

Colour means one thing each: filled amber waits on the director; a hollow amber ring is worth a look (out of date, an open flag); cyan is the machine running; red is refused, failed or over a limit. Approved work carries no colour. The ground is neutral grey because takes are judged on it.

## Forms

Every field the director may set has a form, opened from an Edit or Add beside the thing itself, and works with the conversation closed. A form calls one field operation (`POST /api/projects/<p>/set`), which runs the ledger command; a refusal is the tool's own sentence beside the field; a save shows each field before and after. "Review ramifications" on a save asks Claude what the change touches. Computed fields are shown and not editable. The audit of field against form is re-run when a field is added (`ledger-schema.md` is the list of fields).

## Runs

Four kinds, each started only by the director on the desk: a paid Seedance take, a local H3 render or chain, a Gemini review of a picture or video, spoken lines through ElevenLabs.

1. **Before any click** the run section says what would be sent: the prompt version and whether it is the approved one, the route, every file with its size, and what would be written.
2. **Check** (free): the tool's dry run and a price or a cost that holds for a few minutes and only while the job's files stay as they were. The paid check uploads the job's reference files to the provider; its button says so.
3. **Start**: the director types the confirmation the panel asks for (the price, the job id, the megabytes, the character count). One run at a time per kind.
4. **After**: the desk confirms the result is in the ledger and shows the outcome sentence.

- A **final** runs only what the director approved. An unapproved or edited prompt, a file that changed, a reference added after approval, or a package that no longer matches the model refuses the check, with the fix. A waiver does not cover this. A **draft** runs on whatever exists and shows the same facts as notices.
- No cap, a cap the take would pass, a failed lint: refused. Money rules are the same for drafts.
- A run outlives the desk; a desk started while one is going shows it as running. A request sent and never fetched blocks a new take of that job until it is fetched: no new charge.
- A provider's own reply text never reaches the page; the desk's log holds it.
- The runners started by hand still do not check the cap: that ruling waits (`pipelines/film/references/craft/ownership.md`).

## The conversation

- Each message is one unattended Claude Code run on this PC's login, resumed by session id. Four ways to ask: Ask changes nothing; Review reports facts against the plan and rules; Revise makes a pending version or a proposed change; Do may take the free steps.
- **A turn cannot run a command.** It has no shell, no web fetch and no connector. It can read its own project folder and the film documentation folders, edit the project's text files (story, scene texts, prompts, notes), and call three fixed tools: the ledger command, the learnings inbox, the beats check. It cannot read the rest of the workspace, so key files are out of reach whatever they are called.
- **The director's acts are refused to a turn** by the tools themselves and again by the server while a turn runs: a verdict, a gate, a final or a waiver, a cap, a ruling, closing a flag or a learning, and every run. A note a turn leaves when it works ahead is recorded as Claude's.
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

- Server: `scripts/film_production/desk/server.py`, stdlib only. Reads import `fp`, `takes`, `beats_check`; every write is a subprocess call. How a turn is launched and what it may touch is `claude_command`; the turn's tools are `scripts/film_production/desk/fp_mcp.py`. Change either only with its tests, the probe and an adversarial review.
- Runs: `scripts/film_production/desk/runs.py`, the only code that starts a tool with `--go`. Same rule.
- Page: `scripts/film_production/desk/static/`. `main.js` is the shell; `filmstrip.js` and the views folder's `film.js` are the Film screen; `forms.js` holds every form; `runs.js` the run section; `claude.js` the conversation; one file per view.
- A new ledger field: the command in `fp.py`, the field operation in the server, the form, then the forms audit.
- After a change: run the tests, then use the screen that changed on a copy with stand-in tools.

## Not built

- A rough cut written to a file (waits on a ruling, `craft/ownership.md`).
- Starting a pre-vis or a blockout from the desk; re-rolling one segment of a chain.
- Retiring or deleting a reference, a board or a version.
- Speaking to the agent, or hearing it.
- The ComfyUI workspace's shot planner stays as it is, for projects without a film ledger.
