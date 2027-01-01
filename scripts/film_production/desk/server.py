"""barsheet desk server: a local browser app over the film pipeline's ledgers and take logs. Binds 127.0.0.1 only; stdlib
only. It owns no data: it reads projects/<p>/production.json (fp.py) and projects/<p>/takes/log.jsonl (takes.py) and
every change goes through those two tools run as subprocesses.

  python scripts/film_production/desk/server.py [--port 8770] [--no-open] [--projects <dir>] [--claude <exe>]
                                                [--runner <script.py>]

The page is http://127.0.0.1:<port>/. Static files are under desk/static (a missing file answers 404; /api/* works
without them). POSTs must carry this origin's Origin header; JSON bodies are capped at 1 MB. Errors are
{"error": "<message safe to show>"}: a refusal by fp.py or takes.py is the tool's own message, anything else is logged
here and answered generically.

GET  /                              the page            GET /static/<path>      files under desk/static
GET  /media/<p>/<rel>               a media file in the project (image, video, audio; byte ranges)
GET  /media-root/<rel>              a media file under the workspace root (never _archive or a dot folder)
GET  /api/health                    {ok, app, claude: {found}, gemini: {found}, rates_date, caps, runner: live|test|none, + GET /api/assistants}
GET  /api/assistants                {assistants: [{id, name, title, how: program|service, acts, why: what is missing|null, model, effort, goes_to, cost, paid,
                                    of a service also url, moves, needs_key, key: whether there is one, key_page, context}], default: this PC's setting,
                                    answers: who answers when none is named, checks: who reads a world for contradictions, claude_models,
                                    lists: as below, without asking} (core/assistants.py, desk/service_turn.py)
GET  /api/assistants/models         {<assistant>: {at, why: what it said instead|null, old, models: [{id, name, context, tools, sees, efforts, effort,
                                    newest_as, older}]}}, asking those whose list is old, or with ?now all (desk/model_lists.py); ?who= -> {models, why}:
                                    that one, asked now
POST /api/tools/<tool>              {key} ("" removes it) | comfyui {folder, url}: what a tool needs on this PC (desk/tool_health.py, save)
POST /api/assistants/default        {model: an assistant, or assistant:model, or ""} | set {who, model?, effort?, url?, context?, name?} | key {who, key} -> the
                                    list again. Kept on this PC (barsheet.local.json; a key in its own file), never in the repository
GET  /api/health/tools              {tools: [{id, name, use, wired: live|test|none, reach, key, blocked: [{work, why}]}]}:
                                    looked at now (desk/tool_health.py)
GET  /api/find                      {worlds: [{name, title, films: [{id, title}], items (desk/finder.py), names (GET project's), error}]}: what the
                                    jump box finds in every world
GET  /api/queue                     the run queue and what is going on this PC (desk/run_queue.py view)
GET  /api/queue/canvas              {reachable, running, pending, holds, id, lines}: what a local render would replace
                                    (desk/comfy_canvas.py)
POST /api/queue/add                 {project, job, mark; confirm_usd, notices and over of a paid take} | queue/move {id, before | after: id} | queue/remove {id}
                                    | queue/start {} | queue/pause {} | queue/replace {canvas: {id, unread}} | queue/width {width} -> the queue again. While it is on, its Runner starts
                                    the takes in it, in their order and as many at once as `width` says, by the routes below: add and start are the director's go
GET  /api/projects                  {projects: [...], others: [...], queued: rows of the run queue that wait}
GET  /api/waiting                   {worlds: [{name, title, films: [{id, title}], items: [a project's waiting item + scene_name
                                    + gemini: a take's newest Gemini report {id, date, stale}|null], error}]}: takes to pick, runs that failed, takes paid for and
                                    not fetched, requests that got no answer, of every world, by title; only those with one, or whose ledger cannot be read
POST /api/projects                  {name, title, aspect?, fps?, length?}            -> fp init
GET  /api/backups                   {folder, archives: [{file, world, title, saved, files, bytes, left_out, error, time}]}: every one;
                                    time: what opening one took before
POST /api/backups/open              {file: one of those, name}                       -> fp open-archive (a new world)
GET  /api/projects/<p>/backups      {folder, bytes, saving, archives: [this world's], removed: [{id, at, by, n, said, files,
                                    bytes, goes, change, undone}], edits: {count, bytes}, days, now}: days: how long what was
                                    removed is kept (0 for good); goes: when a copy is past its time (the world's next save empties it and logs that);
                                    change: the one that puts it back; ?measure=1: now {files, bytes, time}, what an
                                    archive would hold and what saving one took before
POST /api/projects/<p>/archive      {} -> {ok, lines}: fp archive; refused while a turn or a run of the world is going
GET  /api/projects/<p>/edit-list?film=  {name, text, takes, sounds, length_s, gaps, left_out}: the film's cut as an edit
                                    list (edit_list.py), from what the Cut page shows; nothing is written
GET  /api/projects/<p>/film-file?film=  {state, making, said, file, name, made, length_s, changed, left_out, captions}: the film as one video
                                    (film_file.py); &preview=1: its quick preview. POST {film, preview?, captions?} makes it from the cut as it is now;
                                    POST film-file/stop {film, preview?} ends that. Both are the director's own press
GET  /api/projects/<p>/cut-times?film=  {film, length_s, takes, shots: [{id, scene, plan, takes, covered_s, watched, seen,
                                    starts_s, runs_s}], scenes: [{id, name, at_s, length_s}], left_out, report: {id, date,
                                    changed, verified}|null}: each shot's planned time against the time Gemini's newest watch
                                    of the whole cut saw it (cut_reel.table), all on the film's clock
GET  /api/projects/<p>              the project: next step, waiting items, scenes with ladders and jobs, cast, log, its
                                    films (fp.film_facts), the six steps per film, asset counts by state
GET  /api/projects/<p>/rev          {rev, run, still}: rev changes whenever production.json or takes/log.jsonl changes; run is
                                    true while a paid or resume run is going for this project
GET  /api/projects/<p>/text?path=   a md/txt/json file in the project (400 KB cap)
GET  /api/projects/<p>/files?path=  the files of a folder in the project (recursive, 500 at most)
POST /api/projects/<p>/review       {scope, kind, v, act: keep|unkeep|use, note?, t?}  -> fp review: {ok, line, notices}
GET  /api/projects/<p>/refs         cast, locations, per-scene look refs and stills, inbox, loose files
POST /api/projects/<p>/upload?name= raw body -> refs/_inbox/<name> (never overwrites)
POST /api/projects/<p>/cast         {name, sheet?, voice?, height?, colour?}         -> fp cast add
POST /api/projects/<p>/location     {name, plate?}                                   -> fp location add
GET  /api/projects/<p>/takes        jobs with ledger takes and the merged take log, the scene's continuity (lines), the take a
                                    local job carries on from (carries_on: {take, there}) and what it can (continues: {now,
                                    open: it is to, and none is chosen, choices: [{take, before}]}; null: no), layouts ({scene: its reference video, pre-vis and blockout
                                    as videos, with where each shot is in them}), log-only tests, caps (a take's
                                    provider reply is never answered: `error` is one sentence and `failed` true)
GET  /api/projects/<p>/takes/check-facts?job=  runs.py check_facts: what the paid check would upload, sends, gate
                                    ({ok, line}: whether the run can be what it says), notices (offline: nothing runs)
GET  /api/projects/<p>/storyboard   per scene: rungs, contact sheet, structure, beats, plan shots with their pictures
                                    and job, earlier (history) shots
GET  /api/projects/<p>/rehearsal?scene= one scene's shots at their planned times, with their pictures, what is said when, the sounds laid under it, and
                                    what the clock says of it; without scene=, the whole film's, one scene after the other
GET  /api/projects/<p>/snapshot?film=&about=  the film as one text for a conversation about the thing `about` (film_snapshot.py): {text, chars, shortened}
GET  /api/projects/<p>/timeline?scene=  one scene's cut: shots, structure, guide, animatic, ladder jobs with takes,
                                    audio, timed notes
POST /api/projects/<p>/note         {scope, text, kind?, v?, t?}                     -> fp note (scene, shot, job, or a version)
POST /api/projects/<p>/board        {shot, file}                                     -> fp art ... board add
POST /api/projects/<p>/audio        {scene, file, kind, label?, at?, in?}            -> fp audio add
POST /api/projects/<p>/song         {film, file ("" takes it off)}                   -> fp film set --song
POST /api/projects/<p>/audio/set    {scene, id, label?, at?, in?, end?, fade_in?, fade_out?, gain?, mute?} -> fp audio set
POST /api/projects/<p>/audio/remove {scene, id}                                      -> fp audio remove
POST /api/projects/<p>/takes/verdict {job, take, verdict, note?, t?, symptoms?}      -> fp take (+ symptoms, route, notices)
POST /api/projects/<p>/takes/note   {job, take, text, t?}                            -> fp note
POST /api/projects/<p>/takes/judge  {job, take, win?, fail?, verdict?, passed?}      -> takes.py log judge
POST /api/projects/<p>/takes/cap    {job, usd}                                       -> takes.py log cap
POST /api/projects/<p>/check        {job, seconds, res?, guide?, assets?, cap_usd?}  -> takes.py check
GET  /api/price?seconds=&res=&guide=&runs=&route=    {usd_each, usd_total, rates_date}
GET  /api/projects/<p>/spend        fp.spend_facts (the world's money, film by film, job by job) + each job's cap_usd,
                                    cap_over and runs: {real | stand_in: {kind: {n, seconds, took}}}, what the world's timed
                                    runs took
GET  /api/projects/<p>/shot-picture?id=   {prompt, rough, replaces}: what a shot's own picture would be made from (rough_stills.py), and whether on
                                    this PC as a rough still; replaces: the shot has a real picture, which this press puts it in place of; the op shot.picture.want writes it as a wanted picture
GET  /api/projects/<p>/run          {runner, run, busy, unfinished, local, review, voice}: every run's state (desk/runs.py);
                                    fetch_time with an unfinished request: what past fetches took
POST /api/projects/<p>/local/prepare {job, mark?, part?, seed?} | local/start {quote, confirm} (202)   the local H3 render; part: of a chained
     take only this part is made again, with a new seed; the answer's change is what Undo takes back
POST /api/projects/<p>/local/stop {job} (202)   ends the local render of this run and its own job in ComfyUI only
POST /api/projects/<p>/own/bring {job, file, usd?}   the director's own video, a file of the inbox, as the run's next take
POST /api/projects/<p>/comfy/export {job} | comfy/found {job} | comfy/bring {job, name | file}   an H3 run made by hand
                                    (comfy_hand.py): its workflow and pictures put into ComfyUI, where nothing is queued; the
                                    videos that workflow made; one of them, or a file of the inbox, as the run's next take
GET  /api/projects/<p>/jobs/<job>/workflow   the same workflow as a file to keep (an attachment): nothing goes into ComfyUI, which has to answer
POST /api/projects/<p>/still/prepare {id, mark?, n?, like?: the number of a take} | still/start {quote, confirm: id, shot?: the shot whose own press this is, whose picture it replaces} (202) | still/stop {id} (202)
                                    one wanted picture on ComfyUI (Krea 2), or n to choose from; stop ends its own job only.
                                    mark: the assets read's, of what the card showed; one_press only when it is still that,
                                    changed when it is not
                                    id "all" (film?): every picture that is wanted and costs nothing. id "rough" (film): a rough still
                                    of every shot of the film that has no picture of its own, attached to its shot by the run
                                    With a paid picture model (core/stills.py) prepare never starts it: it gives the price and what is
                                    sent, and start is the go for that. still/not-made {id, take}: its request that got no answer
                                    was not made: closed
POST /api/projects/<p>/review/prepare {key, file?, brief?: review|arc|describe|style} | review/start {quote} (202)   a Gemini review
POST /api/projects/<p>/review/cancel {quote}   a prepared review that is not sent gives its place back
POST /api/projects/<p>/review/stop   ends the Gemini review that is going in this world
POST /api/projects/<p>/review/go-on  the reviews on arrival go on after a stop (GET run: review.arrivals)
POST /api/projects/<p>/voice/prepare {scene, lines?, mark?} | voice/start {quote, confirm_chars} (202)   a voice run
POST /api/voices/refresh            the voices list from the provider (the director's click); GET /api/voices
GET  /api/recipes?q=                the Krea recipes kept in ComfyUI's folder whose name holds the words: {recipes: [{name,
                                    settings, why?}], more, there}; settings null: why says what stops it; read only
GET  /api/builds                    the Krea builds on this PC: {builds: [{path, name, gb}], there}
GET  /api/loras?q=&for=h3           the Krea LoRAs (for=h3: the H3 ones) on this PC whose folder and name hold the words:
                                    {loras: [{path, name, folder, strength, on, trigger, unclear, about}], more, there}
GET  /api/krea-guide                what the Krea guide says goes in each of a prompt's nine fields: {fields: [{key,
                                    label, words}], there}; read only
POST /api/projects/<p>/hand/prepare {id, prompt?}: lays out what a wanted picture made by hand needs (its prompt, copies
                                    of its references) in <p>/by_hand/<id> and opens that folder when it holds references:
                                    {folder, opened, references}; prompt: the words copied, refused (409) when they are
                                    not the entry's any more; nothing is sent anywhere; this page's own request only
GET  /api/routines                  {routines: [{name, title, asks}]} from pipelines/film/routines/*.md
                                    (every run POST needs Sec-Fetch-Site: same-origin and is refused when encoded;
                                    each is runs.py's: checks, quotes, refusals, slots)
POST /api/projects/<p>/run/prepare  {job, mark}                                      cap check + the runner's dry run, a quote
POST /api/projects/<p>/run/start    {quote, confirm_usd, label?, changed?} (202)     the one place a paid job begins
POST /api/projects/<p>/run/resume   {job, request_id, take?}  (202)                  fetch an unfinished request, no new charge
                                    (take: the one that got no answer, whose id the director found at the provider)
POST /api/projects/<p>/run/not-made {job, take}                                      a request that got no answer was not made: closed
                                    (the three POSTs also need `Sec-Fetch-Site: same-origin`; a refusal is
                                    {error, lines?} with the manager's own status)
                                    (every read that lists scenes takes ?film=<fid>: only that film's scenes; without
                                    it the world's; an unknown film is fp's plain refusal)
GET  /api/projects/<p>/assets       cast, places, locks, library (wanted first), voices with state and state log;
                                    readiness (fp.readiness); each scene's guide rungs; asset counts
GET  /api/symptoms                  {symptoms: [{key, label, step, first}]} (fp.SYMPTOMS)
POST /api/projects/<p>/set         {op, ...args} -> {ok, lines, rev, change: {id, item, fields: [{field,
                                    before, after}], n: its number in Activity or null}, affected, caused (those of affected this save brought
                                    about; null when that cannot be told), names (GET project's)}: one field op (FIELD_OPS) -> one fp command;
                                    text.new writes the next version file (never over one) and registers it;
                                    text.amend rewrites the current idea, script or song version's own file, when it
                                    is still what `seen` named (base); text.settle {v, base, accept, strike: [line]} accepts
                                    and strikes what a draft assumed (an idea or script in place, beats as a new
                                    version); text.remove {v: vN|older|all, expect: [vN]} drops
                                    versions and their files (the director's) when they are exactly the ones expected;
                                    its answer holds kept: [{v, path, reason}] when a file was not deleted; ref.set with
                                    `fields` answers with check too: what the Krea guide misses in the prompt now; `of`, the
                                    assets read's write.of, refuses fields split from a prompt that is another one now
GET  /api/projects/<p>/model        scenes with shots and jobs, cast, locations, library, learnings, flags, reports, vocab,
                                    next (the next free ids: {scene, job, shots: {<sid>: id}})
GET  /api/projects/<p>/sessions     {campaign_file, file_problem, sessions: [{id, title, date, notes: a file, candidates: [{id, is:
                                    film|scene, title, about, why, strong, said, added, state, made, made_film, gone, of, film}], campaign:
                                    {id, state, why, at, mark, rows (desk/compare.py)}|null}]}: session notes and what was
                                    drafted from them (sessions.py), newest first; the ops session.* of /set settle them
GET  /api/projects/<p>/story        {story: {versions, current, text, assumed?}, script: {...}}; assumed: what the draft
                                    of the version in use assumed (assumed.py; also per scene of /storyboard, of its
                                    beats)
GET  /api/projects/<p>/compare?scope=&kind=&a=&b=  two versions of an idea, script, song brief, beats list, plan or
                                    prompt: {scope, kind, current, versions, a, b: {v, error}, rows (desk/compare.py)};
                                    with no b the one in use, with no a the one before it
GET  /api/projects/<p>/job?id=      {job, scene, package, problems, package_error, written: {exists, stale}, prompt,
                                    refs, takes, sends (fp.send_facts: what a start would send; null when unreadable),
                                    models (targets.fits: what each model would make of the job; null when it could not be compared),
                                    prompt_check (targets.prompt_check: {v, rows, broken, gone?}; {} with no prompt, null when
                                    it could not be run)}
GET  /api/projects/<p>/affected     {film, affected (fp affected [--film]), flags (the world's), by_item: {key: {affected, flags}}}
GET  /api/projects/<p>/genesis?film=[&to=storyboard]  {next: {message, what, step} | null, left: [what], more, cannot} (desk/genesis.py): what the
                                    film still lacks up to its first prompts, or up to its storyboard; next.message as a do turn writes the first of it
GET  /api/projects/<p>/out-of-date?film=  {films: [{id, title, entries (fp affected's), steps, held, settle (desk/redraft.py), press: {message, n, of,
                                    limit_s} | null}], world: fp affected's entries of no film}: press.message as a do turn in the
                                    world's conversation redrafts the first n of the of steps that can be
GET  /api/projects/<p>/activity?item=KEY[&before=N]  {item, changes: [{n, at, by, events, fields: [{field, before,
                                    after}], elsewhere, reverts, reverted_by, stays}], older, next}: fp.history, newest first;
                                    stays: why it is never reverted; older: entries logged before changes were kept
GET  /api/projects/<p>/activity/preview?n=N|last[&item=KEY]  {n, at, by, events, refused: [sentences] | null, seen,
                                    fields: now -> put back, texts: [{path, rows}], notices}; last: the newest change that
                                    stands (n null: none); one that cannot be undone is passed over for the
                                    newest that can, and named: passed {n, events, why}; the press is the field op
                                    change.revert {n, seen}
GET  /api/projects/<p>/reviews?key= {reports: [{id, by, model, date, path, stale, verified, brief, file}]}
POST /api/projects/<p>/track        {clip, kind, start, seconds, caption?, act?: make|stop}: a stretch of a clip for a take to follow, as it is or as its depth,
                                    skeleton or motion (desk/track_runs.py): {can, length, state, share, why, file, raw, busy}; same-origin
GET  /api/platform                  {inbox (learnings.py list), capabilities (pipelines/film-platform/capabilities.md)}
POST /api/platform/rule             {id, ruling: accept|decline, words} -> learnings.py rule (Sec-Fetch-Site: same-origin)
GET  /api/projects/<p>/threads      {threads: [{key, kind, id, label, turns, last_at, last_role, proposal, learning}]}
                                    newest first
GET  /api/projects/<p>/thread?key=  {key, kind, id, label, exists, turns (the last 200 after the last reset),
                                    earlier (every turn before those), proposal, learning: {text}|null, contracts,
                                    times: {mode: what the last turns in it took}}
GET  /api/projects/<p>/consistency  {running, ready, missing, sends (whole), cut (not, or not whole), ended, time, last: {at,
                                    rows: [{n, what, flag, a, b: {item, label, quote, line, found, link, changed}}], left_out,
                                    over, missing, read, changed}|null}:
                                    the last world consistency read (desk/consistency.py). With ?film=<fid>[&scenes=s01,s02] the check of
                                    that film, which is read in parts: also gaps, and parts: {all, changed, around: [[scene ids of
                                    one reading]]}; its last holds the rows of all readings that still stand, each with its `at`,
                                    and open: [scenes not read since they were changed]
POST /api/projects/<p>/thread/reset {key}  "New conversation": the next turn starts a fresh session (409 mid-turn)
POST /api/projects/<p>/thread/learning {key, action: keep|platform|drop} -> {ok, lines, learning: {text, action}}:
                                    the director's answer to a PROPOSED LEARNING (fp learn add --by claude
                                    [--platform]); 409 when none waits; Sec-Fetch-Site: same-origin
GET  /api/platform/thread           the platform conversation (pipelines/film-platform/discussions/platform.jsonl)
POST /api/platform/thread/reset     (no body)
POST /api/platform/thread/learning  {action: platform|drop} -> learnings.py add --by claude; same-origin
POST /api/claude                    {project, message, thread?, mode?, model?, focus?}: a server-sent event stream of
                                    session, doing, text, tool, denied, change, done and error events from one
                                    turn of the assistant `model` names (core/assistants.py; none: this PC's own), in one thread (`project`, `story`, `script`, `song` or `<kind>:<id>`, see
                                    THREAD_KINDS) and mode (do, ask, review, revise, apply, ramify, polish; decline answers {ok}
                                    as JSON and runs no Claude). The platform thread: {thread: "platform", message} with
                                    no project. `online`: true (do, ask, review, revise): this one message may look things up online
                                    (desk/lookup.py); its done event has looked_up: [{question, by, text, sources: [{title, url}]} or
                                    {question, by, why}]. Ramify (the review after a save): {project, thread, mode: "ramify", changes:
                                    [<change id>]} or {..., note: <300 characters>}; the server writes the director line;
                                    the turn only reads, and its done event holds actions: [{key, label, text}], what it
                                    suggests (its ACTION lines); a Do turn carries them out. Polish (a look at a run's prompt): {project,
                                    thread, mode: "polish", job, text: the words in the box}; the turn only reads, and its
                                    done event holds edits: {job, rows: [{why, old, new}]}. A project turn's `change` events {item, label, link, fields} follow
                                    the ledger; its done event adds {changed, changes, said_only?, said_loose?, flags, affected}. A tool event's
                                    and a doing event's `says` is what the assistant is doing in plain words. The server keeps
                                    Claude Code's session: it resumes the thread's last one after its last reset. Mode opinion:
                                    {..., mode: "opinion", of: <a finished reply's `at`>}: another assistant on that reply, read
                                    only; it is kept as a line of its own kind and answered as the reply's `opinions`.
                                    Mode check: the world consistency read, in `project` only, or with `film` that film's, with
                                    `scenes` [ids] the one reading that has those in full; what waits there
                                    goes on waiting, and the list is kept on the reply's line
POST /api/claude/stop               {project} ({thread: "platform"} for the platform conversation); the turn's stream then
                                    ends, once the project is free for the next turn

Discussions are kept in projects/<p>/discussions/<kind>__<slug>-<hash8>.jsonl (project.jsonl for the general one):
JSON lines appended under a per-project lock, never rewritten: the thread line, a director line when a turn starts, a
claude or gemini line with its `model` when it ends (however it ends), opinion lines, and reset lines.

No render starts here. A paid generation starts only from POST run/start, after run/prepare passed the cap check and the
dry run and the director's click restated the price (desk/runs.py), or from the queue the director turned on, for a take
he queued with its amount confirmed, by the same two steps (desk/run_queue.py); --runner names a stand-in script for tests. A
Claude turn has no code execution at all (turn_command): Claude Code runs in restricted mode (no Bash, PowerShell or
other code-running tool, no WebFetch, the owner's user, project and local settings ignored), with only the file tools
Read, Glob, Grep, Edit and Write, in dontAsk mode with nobody to answer a prompt, so anything not allowed by the turn's
own --settings is denied. Its file tools are confined by folder: the working folder is the project's (the platform's:
pipelines/film-platform) and the only other folders are the documentation folders (DOC_DIRS, each an --add-dir), never
the workspace root, pipelines/film/tools, scripts, user, custom_nodes or .claude. Its settings allow reading those
folders and edits only to the project's notes (the platform turn: md files of pipelines/film-platform) and
deny, with precedence, as a second layer, the ledger, take log, runs, reviews, discussions, packages, scripts, tools,
code and JSON, and key-like names. Its only other tools are desk/fp_mcp.py's fp, learnings and
beats_check (each one program with a checked argument list, never a verdict, final, ruling or run). The child, its tool
server and every program they start sit in a Job Object that dies with the turn (a turn that cannot get one does not
start). A turn by any other assistant has the same tools and folders, held by desk/agent_turn.py; Gemini's own program is
given those and none of its own (desk/gemini_turn.py). A turn child left by an earlier desk that ended without cleaning up is killed before this one listens.

Requests: a GET with `Sec-Fetch-Site: cross-site` is refused; a client path is refused before the file system is
touched when it holds a drive, a root, a colon or a dot-led or `_archive` part; a body with text that cannot be saved
as UTF-8 is refused; a tool's exit 1 is passed on only when it is the tool's own one-line `error: ...` refusal.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import webbrowser
from collections import deque
from types import SimpleNamespace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk_base import (  # noqa: E402  (first: it puts the folders on the path)
    BAD_TEXT, CHECK, CHUNK, CLAUDE, FP_DIR, GENERIC, HERE, HttpError, MEDIA_TYPES, MODES, OPINION, PLATFORM, PLATFORM_KEY, ROOT, STAGED, TURN_EXTRAS, TURN_MARKS,
    Turn, bad, hide_provider_reply, is_hidden_part, log, need_id, posix, question_of, resolve_inside)
from app_blockout import Blockouts  # noqa: E402
from app_changes import Changes  # noqa: E402
from app_film import Film  # noqa: E402
from app_items import Items  # noqa: E402
from app_reads import Reads  # noqa: E402
from app_runs import Runs  # noqa: E402
from app_threads import Threads  # noqa: E402
from app_turns import Turns  # noqa: E402
from app_world import World  # noqa: E402
from app_writes import Writes  # noqa: E402
from turn_events import THINKING, Translator, doing_words  # noqa: E402
from turn_process import ClaudeRun, kill_run  # noqa: E402
import fp  # read only: writes go through fp.py run as a subprocess
import takes  # noqa: E402
import learnings as platform_learnings  # constants and the inbox's path; written only by learnings.py
import runs as film_runs  # the only code that may start a paid run
import runs_base  # noqa: E402
import comfy_canvas  # reads ComfyUI, sends it nothing
import tool_health  # looks only: starts nothing, opens no key
import gemini_turn  # a Gemini turn's text, command and stream; started only by start_claude
import consistency  # the world consistency read: its text, its answer
import service_turn  # who can answer here, and a turn by a model that is a service
import lookup  # what a turn looks up online: who does it, and what was found
import model_lists  # the models of each of them, as they list them themselves
import film_file  # noqa: E402
import track_runs  # a stretch of a clip, or its depth, skeleton or motion, for a take to follow
import blockout3d  # the 3D canvas beside the desk: its processes, and what they export
import run_queue  # the takes that are lined up, and what starts them while the director has it on
from film_production.core import assistants, files as files_, money as money_, paid, sends as sends_  # noqa: E402

STATIC = HERE / "static"
LOOKS_AGAIN = ("run", "takes/check-facts", "film-file")  # these take in what a run left, or lead to a press: every file is read as it is


STATIC_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8",
                ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".ico": "image/x-icon",
                ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8", ".map": "application/json"}
CSP = ("default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; "
       "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; frame-src http://127.0.0.1:*")  # the 3D canvas (blockout3d.py)
MAX_JSON = 1024 * 1024
MAX_DRAIN = 64 * 1024 * 1024
# a video or sound asked for "from here on" is answered this much at a time, and the browser asks for the next piece: Firefox stops reading
# one it has enough of and keeps its connection, and after six of those (its most for one site) no page of the desk loads any more
PIECE = 256 * 1024
LIVE_RUNNER = ROOT / "pipelines" / "film" / "tools" / "seedance_http.py"
ROUTINES_DIR = ROOT / "pipelines" / "film" / "routines"


# What waits while an assistant works in the same world: what costs money or uploads a file, and a cap, so that what goes out
# is what was shown, not a text Claude is writing at that moment. A turn cannot reach these routes itself: its one tool
# that asks this desk for anything (fp_mcp.py scene3d) has the address of one route, with a key of its own (App.scene3d_call). run/prepare uploads (the paid runner's dry run). Nothing
# else of the director's waits for a turn, and no turn in another world holds anything up.
NO_TURN_ROUTES = ("run/prepare", "run/start", "review/start", "voice/start")
RUN_STARTS = (*NO_TURN_ROUTES, "run/resume", "local/start", "still/start")  # not while the world is being saved as an archive
APPLY_TEXT = "Apply the proposed change."
PLATFORM_DIR = ROOT / "pipelines" / "film-platform"


# --------------------------------------------------------------------------- small helpers


def check_utf8(obj) -> None:
    """Refuse text that cannot be written as UTF-8 (a lone surrogate): the tools would crash on it."""
    if isinstance(obj, str):
        obj.encode("utf-8")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            check_utf8(k)
            check_utf8(v)
    elif isinstance(obj, list):
        for v in obj:
            check_utf8(v)


def finite_json(obj):
    """The object with every non-finite float replaced by None (JSON has no NaN or Infinity)."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: finite_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [finite_json(v) for v in obj]
    return obj


def open_folder(folder: Path) -> bool:
    """Show a folder in this PC's file window; False when it cannot be shown."""
    try:
        os.startfile(folder)  # Windows only
        return True
    except (AttributeError, OSError):
        log.exception("could not open %s", folder)
        return False


# the keys of an answer that hold a tool's own sentences; every other key may hold words the director wrote or a form saves
TOLD = {"error", "lines", "line", "problems", "problem", "notices", "refused", "missing", "why_not", "cannot",
        "package_error", "plan_problem", "beats_problem"}


def no_commands(x, world: str | None = None, told: bool = False):
    """An answer as the pages show it: no tool sentence in it ends in an fp command (runs_base.without_commands)."""
    if isinstance(x, dict):
        return {k: no_commands(v, world, k in TOLD) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        said = [(y, no_commands(y, world, told)) for y in x]
        return [now for was, now in said if now != "" or was == ""]  # a line that was only a command goes
    return runs_base.without_commands(x, world) if told and isinstance(x, str) else x


# --------------------------------------------------------------------------- field commands (POST set)
TEXT_VERSION_GLOBS = ("story/**/*.md", "scenes/*/*.md", "jobs/*/prompt*.txt")  # where those and the prompts are


def file_stamp(f: Path) -> str:
    try:
        st = f.stat()
    except OSError:
        return "-"
    return f"{st.st_mtime_ns:x}-{st.st_size:x}"


# --------------------------------------------------------------------------- the app
class App(World, Film, Writes, Blockouts, Changes, Reads, Runs, Turns, Items, Threads):
    def __init__(self, projects_root, port: int = 8770, claude_cmd: list[str] | None = None,
                 claude_timeout: float = 1800.0, media_root: Path | None = None, ping_s: float = 5.0,
                 socket_timeout: float = 60.0, runner_cmd: list[str] | None = None, platform_dir: Path | None = None,
                 run_options: dict | None = None, routines_dir: Path | None = None, workspace: Path | None = None):
        self.root = Path(projects_root).resolve()
        self.film_files = film_file.FilmFiles()
        self.tracks = track_runs.Tracks()
        self.canvases = blockout3d.Canvases()
        self.scene_turns: dict[str, SimpleNamespace] = {}  # the key of a turn that runs -> the 3D scene it was asked from
        # the workspace a turn's documentation folders are taken from (the real one; a probe's decoy copy in tests)
        self.workspace = Path(workspace or ROOT).resolve()
        # the film platform's folder (its capability list, its conversation) and inbox; the tools are pointed at the
        # same inbox through FILM_PLATFORM_LEARNINGS, so a test's platform never touches the real one
        self.platform_dir = Path(platform_dir or PLATFORM_DIR).resolve()
        self.platform_inbox = (self.platform_dir / "learnings.jsonl" if platform_dir is not None
                               else platform_learnings.inbox().resolve())
        self.changes: dict[str, deque] = {}  # project -> its last MAX_CHANGES changes (POST set)
        self.affected_cache: dict[str, tuple] = {}  # project -> (rev, monotonic time, fp affected list)
        self.change_lock = threading.Lock()
        self.port = port
        self.media_root = Path(media_root or ROOT).resolve()
        self.claude_timeout = claude_timeout
        self.ping_s = ping_s
        self.socket_timeout = socket_timeout
        self.open_folder = open_folder  # a test's desk opens nothing
        if claude_cmd is None:
            found = shutil.which("claude")
            claude_cmd = [found] if found else []
        self.claude_batch = None  # the batch file Claude Code is installed as, when that is why the panel is off
        if claude_cmd and Path(claude_cmd[0]).suffix.lower() in (".cmd", ".bat"):
            # a batch file runs under cmd.exe, which re-reads the command line (& | % ") and so cannot carry the
            # prompt, the documents in it or the JSON options safely; an .exe gets its argv back exactly as sent
            log.warning("Claude cannot answer: %s is a batch file; install the claude executable",
                        Path(claude_cmd[0]).name)
            self.claude_batch = Path(claude_cmd[0]).name
            claude_cmd = []
        self.claude_cmd = list(claude_cmd)
        self.runs: dict[str, ClaudeRun] = {}
        self.guard = threading.Lock()
        self.archiving: set[str] = set()  # the worlds whose archive is being saved
        self.locks: dict[str, threading.Lock] = {}
        self.thread_locks: dict[str, threading.RLock] = {}  # appends to a project's discussions
        self.thread_guard = threading.Lock()
        self.thread_cache: dict[str, tuple] = {}  # thread file -> ((size, mtime), list row): the list reads a file once
        # the paid-take manager (self.runs is the Claude turns); no runner_cmd means no runner: main() names one
        # run_options: h3_render, comfy, reviewer_tool, voice_api, voice_key_file, voices_file (server options)
        self.paid = film_runs.RunManager(self.root, runner_cmd, FP_DIR, lock_for=self.project_lock, **(run_options or {}))
        self.routines_dir = Path(routines_dir or ROUTINES_DIR)
        self.queue = run_queue.RunQueue(self.root / TURN_MARKS)
        self.lists = model_lists.Lists(self, self.root / TURN_MARKS / "lists" / "models.json")  # a folder of its own: sweep_turns reads the files beside it
        self.paid.on_start, self.paid.on_end = self.queue.started, self.queue.ended
        self.paid.places = self.queue.width
        self.runner = run_queue.Runner(self)
        self.paid.on_free = lambda run: self.runner.nudge()
        self.paid.arrivals.turn = lambda world: world in self.runs  # nothing is uploaded while a turn may be changing the files
        self.set_port(port)

    def set_port(self, port: int) -> None:
        self.port = port
        self.hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        self.origins = {f"http://{h}" for h in self.hosts}

    def project_lock(self, name: str) -> threading.Lock:
        with self.guard:
            return self.locks.setdefault(name, threading.Lock())

    def thread_lock(self, name: str) -> threading.RLock:
        with self.thread_guard:  # not self.guard: a reset takes this while it holds self.guard
            return self.thread_locks.setdefault(name, threading.RLock())

    def shutdown(self) -> None:
        with self.guard:
            turns = list(self.runs.values())
        for run in turns:
            run.stopped = True
            kill_run(run)
        self.film_files.stop()
        self.tracks.stop(over=True)
        self.canvases.stop()
        self.runner.close()  # before the runs: it starts no other
        self.paid.shutdown()  # stops its reader threads; a paid runner is never killed

    def scrub(self, text: str, name: str | None = None) -> str:
        """A tool's words with the project's absolute path replaced by its name and the workspace paths removed."""
        if name:
            for p in {self.root / name, (self.root / name).resolve()}:
                for form in {str(p), posix(p)}:
                    text = re.sub(re.escape(form), name, text, flags=re.I)
        for p in {self.root, ROOT, self.media_root}:
            for form in sorted({str(p), posix(p)}, key=len, reverse=True):
                text = re.sub(re.escape(form) + r"[\\/]?", "", text, flags=re.I)
        return text

    # ---- projects and ledgers
    def proj_dir(self, name: str) -> Path:
        if not isinstance(name, str) or not fp.ID_RE.fullmatch(name):
            raise HttpError(404, "no such world")
        d = self.root / name
        if not d.is_dir():
            raise HttpError(404, "no such world")
        return d

    def load(self, name: str, hide: bool = True) -> tuple[fp.Ledger, Path]:
        """The ledger and the resolved project folder. The ledger's ref is the bare name, so the commands it words
        read `fp review <name> ...`. hide=False: as it is on disk, for a comparison with what was logged; nothing of it
        is answered without hide_replies."""
        d = self.proj_dir(name)
        L = fp.Ledger(str(d))
        try:
            L.load()
        except (fp.LedgerError, fp.UserError) as exc:
            raise HttpError(409, self.scrub(str(exc), name))
        L.ref = name
        for sc in (L.data.get("scenes") or []) if hide else []:  # every read the page gets is built from this copy
            for jb in sc.get("jobs") or []:
                for t in jb.get("takes") or []:
                    hide_provider_reply(t)
        return L, d.resolve()

    def film_refusal(self, exc: Exception, name: str) -> HttpError:
        """fp's own refusal about a film (no such film, or several and none named): its sentence, its hint."""
        rows = [self.scrub(r.strip(), name) for r in str(exc).splitlines() if r.strip()]
        return HttpError(404 if "There is no film" in str(exc) else 400, rows[0] if rows else "no such film", rows[1:])

    def need_scope(self, name: str, body: dict) -> str:
        """A body's scope: an id (a scene, shot or job), the word project, or `film:<fid>` naming a film of this world
        (an unknown film is fp's plain refusal)."""
        v = body.get("scope")
        if isinstance(v, str) and v.startswith(fp.FILM_SCOPE):
            L, _ = self.load(name)
            fid = v[len(fp.FILM_SCOPE):]
            if not fid:
                raise bad("film must be a film id like f01")
            return fp.FILM_SCOPE + self.film_of(L, name, fid)["id"]
        return need_id(body, "scope")

    def film_of(self, L: fp.Ledger, name: str, fid) -> dict | None:
        """The film a read's ?film= names (None: the whole world); an unknown one is fp's plain refusal."""
        if fid in (None, ""):
            return None
        if not isinstance(fid, str) or len(fid) > 120 or not fp.ID_RE.fullmatch(fid):
            raise bad("film must be a film id like f01")
        try:
            return fp.find_film(L.data, fid)
        except fp.UserError as exc:
            raise self.film_refusal(exc, name)

    @staticmethod
    def scenes_of(L: fp.Ledger, film: dict | None, parked: bool = False) -> list[dict]:
        """The scenes a read lists: the film's in order, or the world's; with the parked ones, last, for a page that shows them apart."""
        every = fp.film_scenes(L.data, film, parked=True) if film else fp.scenes_in_order(L.data)
        return [sc for sc in every if not sc.get("parked")] + [sc for sc in every if parked and sc.get("parked")]

    @staticmethod
    def read_log(base: Path) -> list[dict]:
        """The lines of the take log that read. A page is shown without the others; the Spend page names them (money.outside)."""
        return [hide_provider_reply(e) for e in takes.standing(base, list(money_.read_log(base).entries))]

    def ledger_rev(self, name: str) -> str:
        """What changes with the ledger or the take log."""
        base = self.proj_dir(name)
        return "|".join(map(file_stamp, (base / fp.LEDGER, takes.log_path(base))))

    def rev(self, name: str) -> str:
        """What an open page watches: the ledger, the take log and the text files a version can be, since a turn may
        write over one without the ledger changing."""
        base = self.proj_dir(name)
        texts = sorted({f for g in TEXT_VERSION_GLOBS for f in base.glob(g)})
        stamps = "".join(f"{f.relative_to(base).as_posix()} {file_stamp(f)}\n" for f in texts)
        return f"{self.ledger_rev(name)}|{hashlib.sha1(stamps.encode('utf-8', 'surrogatepass')).hexdigest()[:16]}"


# --------------------------------------------------------------------------- HTTP
def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        server_version = "film-desk/1"
        timeout = app.socket_timeout  # an idle or stalled client is dropped (the Claude stream is kept alive by pings)

        def log_message(self, fmt, *args):
            pass

        # ---- sending
        def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, code: int, obj) -> None:
            at = re.match(r"/api/projects/([^/?]+)", self.path)
            obj = no_commands(obj, unquote(at[1]) if at else None)
            body = json.dumps(finite_json(obj), ensure_ascii=False, allow_nan=False).encode("utf-8", "replace")
            self._send(code, body, "application/json; charset=utf-8")

        def _fail(self, exc: Exception) -> None:
            if isinstance(exc, HttpError):
                return self._json(exc.code, {"error": exc.message, **({"lines": exc.lines} if exc.lines else {})})
            if isinstance(exc, film_runs.RunError):
                return self._json(exc.code, {"error": exc.message, **({"lines": exc.lines} if exc.lines else {})})
            log.exception("request failed: %s %s", self.command, self.path.split("?")[0])
            self._json(500, {"error": GENERIC})

        # ---- entry points
        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            try:
                if self.headers.get("Host", "") not in app.hosts:
                    return self._send(403, b"forbidden host", "text/plain")
                if self.headers.get("Sec-Fetch-Site", "").lower() == "cross-site":
                    return self._send(403, b"cross-site request refused", "text/plain")
                parts = urlsplit(self.path)
                path = unquote(parts.path)
                self._raw_path = parts.path
                if "\x00" in path:
                    raise HttpError(404, "not found")
                if path.startswith("/api/"):
                    return self._api_get(path, parse_qs(parts.query, keep_blank_values=True))
                if path.startswith("/media-root/"):
                    return self._media(app.media_root, path[len("/media-root/"):])
                if path.startswith("/media/"):
                    name, _, rel = path[len("/media/"):].partition("/")
                    return self._media(app.proj_dir(name).resolve(), rel)
                return self._static(path)
            except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
                return
            except Exception as exc:  # never hand a traceback to the page
                try:
                    self._fail(exc)
                except OSError:
                    return

        def do_POST(self):
            raw_len = self.headers.get("Content-Length") or ""
            self._left = int(raw_len) if raw_len.isdigit() else 0
            try:
                if self.headers.get("Host", "") not in app.hosts:
                    return self._send(403, b"forbidden host", "text/plain")
                if self.headers.get("Origin") not in app.origins:
                    return self._json(403, {"error": "cross-origin request refused"})
                parts = urlsplit(self.path)
                path = unquote(parts.path)
                self._raw_path = parts.path
                if "\x00" in path:
                    raise HttpError(404, "not found")
                self._api_post(path, parse_qs(parts.query, keep_blank_values=True))
            except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
                return
            except TimeoutError:  # the browser stopped sending: nothing more to read or to answer
                self._left = 0
                self.close_connection = True
                return
            except Exception as exc:
                try:
                    self._fail(exc)
                except OSError:
                    return
            finally:
                self._drain()

        def _drain(self) -> None:
            """Read what a refused request left unread (so the browser sees the answer, not a reset)."""
            try:
                left = getattr(self, "_left", 0)
                while 0 < left <= MAX_DRAIN:
                    chunk = self.rfile.read(min(CHUNK, left))
                    if not chunk:
                        break
                    left -= len(chunk)
            except OSError:
                pass

        def _read(self, n: int) -> bytes:
            data = self.rfile.read(n)
            self._left = max(0, self._left - len(data))
            return data

        def _body(self) -> dict:
            if not self.headers.get("Content-Type", "").lower().startswith("application/json"):
                raise HttpError(415, "send JSON")
            n = self._left
            if n <= 0:
                raise bad("the body is missing")
            if n > MAX_JSON:
                raise HttpError(413, "the body is too large")
            try:
                body = json.loads(self._read(n).decode("utf-8"))
            except (UnicodeDecodeError, ValueError, RecursionError):
                raise bad("the body is not JSON")
            if not isinstance(body, dict):
                raise bad("the body must be a JSON object")
            try:
                check_utf8(body)
            except UnicodeEncodeError:
                raise bad(BAD_TEXT)
            return body

        # ---- API
        def _api_get(self, path: str, q: dict) -> None:
            if path == "/api/health":
                return self._json(200, {"ok": True, "app": "film-desk", "claude": {"found": bool(app.claude_cmd)},
                                        "gemini": {"found": gemini_turn.tool(app.paid) is not None},
                                        "rates_date": takes.RATES_DATE,
                                        "caps": {"takes": takes.CAP_TAKES, "note_at": takes.NOTE_AT_TAKES},
                                        **service_turn.view(app), "makers": {t: m.name for t, m in paid.PAID.items()},  # the paid video models, and whom each route pays
                                        "routes": {r: x.provider.name for r, x in sends_.ROUTES.items()}, "runner": app.paid.runner, **app.paid.health()})
            if path == "/api/health/tools":
                return self._json(200, tool_health.tools(app))
            if path == "/api/projects":
                return self._json(200, app.projects())
            if path == "/api/waiting":
                return self._json(200, app.waiting())
            if path == "/api/find":
                return self._json(200, app.find())
            if path == "/api/queue":
                return self._json(200, run_queue.view(app))
            if path == "/api/queue/canvas":
                return self._json(200, comfy_canvas.read(comfy_canvas.address(app.paid)))
            if path == "/api/backups":
                return self._json(200, app.all_backups())
            if path == "/api/price":
                return self._json(200, app.price(q))
            if path == "/api/platform":
                return self._json(200, app.platform())
            if path == "/api/platform/thread":
                return self._json(200, app.thread(PLATFORM, PLATFORM_KEY))
            if path == "/api/routines":
                return self._json(200, app.routines())
            if path == "/api/assistants":
                return self._json(200, service_turn.view(app))
            if path == "/api/assistants/models":  # asks the services, with a key where there is one: no message and no cost
                return self._json(200, app.assistant_models((q.get("who") or [None])[0], "now" in q))
            if path == "/api/voices":
                return self._json(200, app.paid.voices())
            if path == "/api/symptoms":
                return self._json(200, app.symptoms())
            if path == "/api/krea-guide":
                return self._json(200, app.krea_guide())
            if path == "/api/builds":
                return self._json(200, fp.looks.builds(fp.comfy_home()))
            if path == "/api/loras":
                more = {"whose": fp.looks.H3} if q.get("for") == ["h3"] else {}
                return self._json(200, fp.looks.find_loras(fp.comfy_home(), (q.get("q") or [""])[0][:200], **more))
            if path == "/api/recipes":
                return self._json(200, fp.looks.find_recipes(fp.comfy_home(), (q.get("q") or [""])[0][:200]))
            m = re.fullmatch(r"/api/projects/([^/]+)(?:/(.*))?", path)
            if not m:
                raise HttpError(404, "no such endpoint")
            name, sub = m[1], m[2] or ""
            if sub in LOOKS_AGAIN:
                return self._world_get(name, sub, q)
            with files_.for_show(app.proj_dir(name)):  # one page's read looks at each file once
                return self._world_get(name, sub, q)

        def _world_get(self, name: str, sub: str, q: dict) -> None:
            film = (q.get("film") or [None])[0]  # every read that lists scenes: only that film's, else the world's
            if sub == "":
                return self._json(200, app.project(name, film))
            if sub == "rev":
                return self._json(200, {"rev": app.rev(name), "live": app.live_mark(name), "run": app.paid.busy(name), "still": app.paid.making_still(name)})
            if sub == "run":
                if "%" in self._raw_path:  # the run routes are matched only as typed (see _api_post)
                    raise HttpError(404, "no such endpoint")
                app.proj_dir(name)
                return self._json(200, app.paid.status(name, (q.get("job") or [None])[0]))
            if sub == "compare":
                return self._json(200, app.compare_view(name, *((q.get(k) or [None])[0] for k in ("scope", "kind", "a", "b"))))
            if sub == "text":
                return self._json(200, app.text(name, (q.get("path") or [""])[0], (q.get("take") or [""])[0]))
            if sub == "files":
                return self._json(200, app.files(name, (q.get("path") or [""])[0]))
            if sub == "refs":
                return self._json(200, app.refs(name, film))
            if sub == "takes":
                return self._json(200, app.takes(name, film))
            if sub == "storyboard":
                return self._json(200, app.storyboard(name, film))
            if sub == "rehearsal":
                return self._json(200, app.rehearsal(name, (q.get("scene") or [None])[0] or None, film))
            if sub == "snapshot":  # what Ask AI hands a conversation: read here, sent nowhere
                return self._json(200, app.film_text(name, film, (q.get("about") or [""])[0]))
            if sub == "timeline":
                return self._json(200, app.timeline(name, (q.get("scene") or [None])[0] or None, film))
            if sub == "threads":
                return self._json(200, app.threads(name))
            if sub == "thread":
                return self._json(200, app.thread(name, (q.get("key") or [""])[0]))
            if sub == "takes/check-facts":  # offline: what the paid check would upload, the send facts, the gate
                app.proj_dir(name)
                return self._json(200, app.check_facts(name, (q.get("job") or [""])[0]))
            if (at := re.fullmatch(r"jobs/([^/]+)/workflow", sub)):  # a file to keep; the run routes are matched only as typed
                if "%" in self._raw_path:
                    raise HttpError(404, "no such endpoint")
                app.proj_dir(name)
                called, body = app.paid.comfy_workflow(name, at[1])
                return self._send(200, body, "application/json; charset=utf-8", {"Content-Disposition": f'attachment; filename="{called}"'})
            reads = {"model": lambda: app.model(name, film), "story": lambda: app.story_view(name, film),
                     "assets": lambda: app.assets(name, film),
                     "shot-picture": lambda: app.shot_picture(name, (q.get("id") or [""])[0]),
                     "job": lambda: app.job_view(name, (q.get("id") or [""])[0]),
                     "affected": lambda: app.affected_view(name, film),
                     "spend": lambda: app.spend_view(name), "sessions": lambda: app.sessions_view(name),
                     "out-of-date": lambda: app.out_of_date(name, film),
                     "genesis": lambda: app.genesis_view(name, film, (q.get("to") or [None])[0]),
                     "consistency": lambda: app.consistency_view(name, film, (q.get("scenes") or [None])[0]),
                     "backups": lambda: app.world_backups(name, "measure" in q), "edit-list": lambda: app.edit_list(name, film),
                     "cut-times": lambda: app.cut_times(name, film), "film-file": lambda: app.film_file(name, film, preview=bool((q.get("preview") or [""])[0])),
                     "reviews": lambda: app.reviews(name, (q.get("key") or [""])[0]),
                     "activity": lambda: app.activity(name, (q.get("item") or [""])[0], (q.get("before") or [None])[0]),
                     "activity/preview": lambda: app.revert_preview(name, (q.get("n") or [""])[0], (q.get("item") or [None])[0])}
            if sub in reads:
                return self._json(200, reads[sub]())
            raise HttpError(404, "no such endpoint")

        def _api_post(self, path: str, q: dict) -> None:
            if path == "/api/claude":
                return self._claude(self._body())
            if path == "/api/turn/scene3d":  # the scene tool of a turn that runs, by its key
                return self._json(200, app.scene3d_call(self.headers.get("X-Barsheet-Turn", ""), self._body()))
            if path == "/api/claude/stop":
                body = self._body()
                name = PLATFORM if body.get("project") is None and body.get("thread") == PLATFORM_KEY \
                    else body.get("project")
                return self._json(200, {"ok": True, "stopped": isinstance(name, str) and app.stop_claude(name)})
            if path == "/api/projects":
                return self._json(201, app.create_project(self._body()))
            if path.startswith("/api/assistants/"):
                if self.headers.get("Sec-Fetch-Site", "").lower() != "same-origin":
                    raise HttpError(403, "who answers is set from the desk's own page only")
                return self._json(200, app.assistants_set(path.removeprefix("/api/assistants/"), self._body()))
            if path.startswith("/api/tools/"):
                if self.headers.get("Sec-Fetch-Site", "").lower() != "same-origin":
                    raise HttpError(403, "a tool is set up from the desk's own page only")
                return self._json(200, app.tool_set(path.removeprefix("/api/tools/"), self._body()))
            queue_posts = {"/api/queue/add": app.queue_add, "/api/queue/move": app.queue_move, "/api/queue/remove": app.queue_remove,
                           "/api/queue/start": app.queue_start, "/api/queue/pause": app.queue_pause, "/api/queue/replace": app.queue_replace, "/api/queue/width": app.queue_width}
            if path in queue_posts:
                if "%" in self._raw_path:
                    raise HttpError(404, "no such endpoint")
                if path == "/api/queue/add":
                    return self._json(200, app.queue_add(self._body(), own=self.headers.get("Sec-Fetch-Site", "").lower() == "same-origin"))
                self._same_origin("the queue is changed from the desk's own page only")
                return self._json(200, queue_posts[path](self._body()))
            if path == "/api/backups/open":
                return self._json(201, app.open_archive(self._body()))
            if path == "/api/platform/rule":  # a ruling is the director's click on this page only
                if self.headers.get("Sec-Fetch-Site", "").lower() != "same-origin":
                    raise HttpError(403, "a ruling is made from the desk's own page only")
                return self._json(200, app.platform_rule(self._body()))
            if path == "/api/voices/refresh":  # the director's click: a request to the voice provider
                if "%" in self._raw_path:
                    raise HttpError(404, "no such endpoint")
                self._same_origin("the voices are fetched from the desk's own page only")
                return self._json(200, app.paid.voices_refresh())
            if path == "/api/platform/thread/reset":
                return self._json(200, app.thread_reset(PLATFORM, {"key": PLATFORM_KEY}))
            if path == "/api/platform/thread/learning":
                self._same_origin("a learning is answered from the desk's own page only")
                return self._json(200, app.thread_learning(PLATFORM, self._body()))
            m = re.fullmatch(r"/api/projects/([^/]+)/(.+)", path)
            if not m:
                raise HttpError(404, "no such endpoint")
            name, sub = m[1], m[2]
            if sub == "upload":
                return self._upload(name, (q.get("name") or [""])[0])
            paid = {"run/prepare": (app.run_prepare, 200), "run/start": (app.run_start, 202),
                    "run/resume": (app.run_resume, 202), "run/not-made": (app.run_not_made, 200),
                    "local/prepare": (app.local_prepare, 200),
                    "local/start": (app.local_start, 202), "review/prepare": (app.review_prepare, 200),
                    "review/start": (app.review_start, 202), "review/cancel": (app.review_cancel, 200), "review/stop": (app.review_stop, 200),
                    "review/go-on": (app.review_go_on, 200), "voice/prepare": (app.voice_prepare, 200),
                    "voice/start": (app.voice_start, 202), "still/prepare": (app.still_prepare, 200),
                    "still/start": (app.still_start, 202), "still/stop": (app.still_stop, 202), "still/not-made": (app.still_not_made, 200),
                    "local/stop": (app.local_stop, 202), "comfy/export": (app.comfy_export, 200),
                    "comfy/found": (app.comfy_found, 200), "comfy/bring": (app.comfy_bring, 200),
                    "own/bring": (app.own_bring, 200)}
            if sub in paid:  # every run: this page's own request only, on top of the Origin rule
                if "%" in self._raw_path:  # an encoded path (run/%73tart) would slip past the panel's deny patterns
                    raise HttpError(404, "no such endpoint")
                if self.headers.get("Sec-Fetch-Site", "").lower() != "same-origin":
                    raise HttpError(403, "a run is started from the desk's own page only"
                                    if not sub.startswith("run/") else "a paid video is generated from the desk's own page only")
                app.proj_dir(name)
                if sub in NO_TURN_ROUTES:
                    app.refuse_during_turn(name)
                if sub in RUN_STARTS:
                    app.refuse_while_archiving(name)  # before a quote is used up; runs.py asks again at its marker
                fn, code = paid[sub]
                return self._json(code, fn(name, self._body()))
            routes = {"review": app.review, "cast": app.cast_add, "location": app.location_add,
                      "note": app.note_add, "board": app.board_add, "audio": app.audio_add, "song": app.film_song,
                      "audio/set": app.audio_set, "audio/remove": app.audio_remove,
                      "takes/verdict": app.take_verdict, "takes/note": app.take_note, "takes/judge": app.take_judge,
                      "takes/cap": app.take_cap, "check": app.check, "thread/reset": app.thread_reset,
                      "set": app.field_set, "archive": app.archive}
            if sub in ("film-file", "film-file/stop"):
                app.proj_dir(name)
                self._same_origin("a film is made from the desk's own page only")
                b = self._body()
                return self._json(200, app.film_file(name, need_id(b, "film"), "stop" if sub.endswith("stop") else "make", b.get("preview") is True, b.get("captions") is True))
            if sub in ("blockout3d/open", "blockout3d/beside", "blockout3d/reference", "blockout3d/export", "blockout3d/undo", "blockout3d/clip", "blockout3d/layout"):
                app.proj_dir(name)
                self._same_origin("the 3D canvas is run from the desk's own page only")
                app.refuse_while_archiving(name)
                does = {"open": app.blockout3d_open, "beside": app.blockout3d_beside, "reference": app.blockout3d_reference, "export": app.blockout3d_export, "undo": app.blockout3d_undo, "clip": app.blockout3d_clip, "layout": app.blockout3d_layout}[sub.partition("/")[2]]
                return self._json(200, does(name, self._body()))
            if sub == "track":
                app.proj_dir(name)
                self._same_origin("a track is made from the desk's own page only")
                app.refuse_while_archiving(name)
                return self._json(200, app.track(name, self._body()))
            if sub == "film-shots":
                app.proj_dir(name)
                self._same_origin("a video is cut into its shots from the desk's own page only")
                app.refuse_while_archiving(name)
                return self._json(200, app.film_shots(name, self._body()))
            if sub == "thread/learning":
                app.proj_dir(name)
                self._same_origin("a learning is answered from the desk's own page only")
                return self._json(200, app.thread_learning(name, self._body()))
            if sub == "hand/prepare":
                app.proj_dir(name)
                self._same_origin("the references are opened from the desk's own page only")
                app.refuse_while_archiving(name)
                return self._json(200, app.hand_prepare(name, self._body()))
            if sub not in routes:
                raise HttpError(404, "no such endpoint")
            app.proj_dir(name)
            if sub == "takes/cap":
                app.refuse_during_turn(name)
            self._json(200, routes[sub](name, self._body()))

        def _same_origin(self, words: str) -> None:
            if self.headers.get("Sec-Fetch-Site", "").lower() != "same-origin":
                raise HttpError(403, words)

        def _upload(self, name: str, fname: str) -> None:
            app.proj_dir(name)
            raw = self.headers.get("Content-Length")
            if raw is None or not raw.isdigit():
                raise HttpError(411, "send the file with a length")
            n = int(raw)
            if n <= 0:
                raise bad("the file is empty")
            self._json(201, app.save_upload(name, fname, _CountingReader(self, n), n))

        # ---- Claude stream
        def _claude(self, body: dict) -> None:
            name = body.get("project")
            key = body.get("thread")
            if name is None and key == PLATFORM_KEY:  # the platform's conversation belongs to no project
                name = PLATFORM
            elif not isinstance(name, str):
                raise bad("project is required")
            else:
                app.proj_dir(name)
            key = "project" if key is None else key
            if not isinstance(key, str):
                raise bad("thread must be a thread key")
            mode = body.get("mode")
            mode = "do" if mode is None else mode
            if mode not in (*MODES, OPINION, CHECK):
                raise bad("mode must be one of: " + ", ".join((*MODES, OPINION, CHECK)))
            if mode == CHECK and (name == PLATFORM or key != "project"):
                raise bad("a consistency read belongs to a world, in its general conversation")
            if mode in STAGED and name == PLATFORM:
                raise bad("a review of a save or a prompt is asked in a world")
            if mode in (*STAGED, OPINION):
                message = mode  # the server writes the director line (below); the client's is ignored
            elif mode == CHECK:
                message = app.check_message(name, body.get("film"), body.get("scenes"))
            else:
                message = APPLY_TEXT if mode in ("apply", "decline") else body.get("message")  # the client's is ignored
            if not isinstance(message, str) or not 1 <= len(message) <= 20000:
                raise bad("message must be 1 to 20,000 characters")
            model = body.get("model") or ""  # a client `session` is ignored: the thread holds it
            choice = assistants.named(model) if model else None
            if model and choice is None:
                raise bad(f"model must be an assistant: {fp.TURN_MODELS}")
            choice = choice or (app.check_reader(name, body.get("film"), body.get("scenes")) if mode == CHECK else service_turn.chosen(app))
            focus = body.get("focus") if isinstance(body.get("focus"), dict) else {}
            if mode == CHECK:
                focus = {k: body[k] for k in ("film", "scenes") if body.get("film") and body.get(k) is not None}
            item = app.thread_item(name, key)
            if mode == "decline":  # no Claude run: the director's line only
                return self._json(200, app.decline(name, item))
            send = prompt = None
            if mode == "ramify":
                message, send = app.ramify_message(name, body)
            elif mode == "polish":
                message, send, prompt = app.polish_message(name, body)
            reply = app.find_reply(name, item, body.get("of")) if mode == OPINION else None
            if reply and choice.id == reply["who"]:  # another one judges it
                choice = service_turn.other(app, reply["who"])
                if choice is None:
                    raise HttpError(409, "No other assistant is set up on this PC. Add one in Settings.")
            if choice.id != CLAUDE and (why := service_turn.why_not(app, choice)):  # Claude's is said as its turn starts
                raise HttpError(503, why)
            run, turn = app.begin_turn(name, item, mode, message, str(choice), focus, send, reply, body.get("online") is True)
            turn.prompt, timer = prompt, None
            try:  # from here on, whatever happens, the child dies and the project's slot is freed
                timer = threading.Timer(app.claude_timeout * turn.limits, self._timeout, args=(run,))
                timer.daemon = True
                timer.start()
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Accel-Buffering", "no")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.flush()
                self.close_connection = True
                self._pump(run, turn, name)
            finally:
                if timer is not None:
                    timer.cancel()
                kill_run(run)
                app.end_turn(name, turn, run)  # before the slot is freed, so the next turn's lines come after it
                app.finish_run(name, run)

        @staticmethod
        def _timeout(run: ClaudeRun) -> None:
            run.timed_out = True
            kill_run(run)

        def _emit(self, event: dict) -> None:
            # half a character of a model's answer must not read as a closed browser (a ValueError, as a UnicodeError is)
            self.wfile.write(b"data: " + json.dumps(event, ensure_ascii=False).encode("utf-8", "replace") + b"\n\n")
            self.wfile.flush()

        def _watch(self, name: str, turn: Turn, events: list[dict]) -> None:
            """After a line that may follow a tool's work, the ledger's changes since the turn began as `change`
            events; a done event gets the turn's changes, flags filed, new affected entries and whether it changed."""
            if events and events[-1].get("type") == "done":
                if turn.online:
                    events[-1]["looked_up"] = lookup.found(turn.lookup)
                if turn.scene and (changed := app.scene3d_said(name, vars(turn.scene))):
                    events[-1]["scene3d"] = changed
                try:
                    events[-1]["ready"] = app.ready_of(name, turn.text) if turn.hands_over else []
                except Exception:
                    log.exception("could not read the READY lines of a turn in %s", name)
                    events[-1]["ready"] = []
                if turn.mode == "do" and events[-1].get("ok") is not False and (asks := question_of(turn.text)):
                    events[-1]["question"] = asks
                if turn.mode == "ramify":
                    events[-1]["actions"] = app.actions_of(name, turn.text)
                elif turn.mode == "polish":
                    events[-1]["edits"] = app.edits_of(turn)
            if turn.watch is None:
                if events and events[-1].get("type") == "done":
                    turn.extras = {k: events[-1][k] for k in ("why", "problem", "question", "ready", "actions", "edits", "check") if k in events[-1]}
                return
            try:
                if events and events[-1].get("type") == "done":
                    more, extra = app.turn_end(name, turn)
                    events[-1:-1] = more
                    events[-1].update(extra)
                elif not events or any(e.get("type") != "text" for e in events):
                    events[0:0] = app.watch_poll(name, turn.watch)
            except Exception:  # the stream goes on without them; the reason goes to the log
                log.exception("could not read what the turn changed in %s", name)
            finally:
                if events and events[-1].get("type") == "done":  # kept on the turn's closing line (thread GET)
                    turn.extras = {k: events[-1][k] for k in TURN_EXTRAS if k in events[-1]}

        def _pump(self, run: ClaudeRun, turn: Turn, name: str) -> None:
            """Relay the child's lines as events (each one also recorded on the turn). While it is silent, send a
            comment line every few seconds: the write fails once the browser has gone, which stops the child."""
            home = app.turn_cwd(name)
            tr = Translator(home, turn.choice.effort) if turn.who == CLAUDE else service_turn.Translator(
                turn.who, turn.model, lambda tool, given: doing_words(tool, given, home), THINKING, gemini_turn.Reader(run.stderr) if assistants.on_agy(turn.who) else None)
            tr = consistency.Listed(tr, *turn.check) if turn.check else tr
            lines: queue.Queue = queue.Queue()

            def read() -> None:
                try:
                    for line in iter(run.proc.stdout.readline, b""):
                        lines.put(line)
                except (OSError, ValueError):
                    pass
                lines.put(None)

            threading.Thread(target=read, daemon=True).start()
            try:
                for words in turn.sent:
                    event = {"type": "tool", "name": words, "summary": words, "says": "Thinking"}
                    turn.see(event)
                    self._emit(event)
                while True:
                    try:
                        line = lines.get(timeout=app.ping_s)
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
                        if run.proc.poll() is not None:  # the parent is gone: end anything it left running
                            kill_run(run)
                        continue
                    if line is None:
                        break
                    events = turn.hear(tr.feed(line))
                    self._watch(name, turn, events)
                    for event in events:
                        self._emit(event)
                    if tr.finished:
                        if events and events[-1].get("ok") is False and run.stderr:
                            log.error("%s ended with an error: %s", turn.who, " | ".join(run.stderr[-5:]))
                        break
                if not tr.finished:
                    try:
                        code = run.proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        code = None
                    if run.stopped:
                        msg = "Stopped."
                    elif run.timed_out:
                        msg = f"{assistants.name_of(turn.who)} took longer than 30 minutes and was stopped."
                    else:
                        log.error("%s ended without a result (exit %s): %s", turn.who, code, " | ".join(run.stderr[-5:]))
                        msg = tr.ended(run.stderr)
                    for event in turn.close():
                        self._emit(event)
                    self._emit({"type": "error", "message": msg})
            except (OSError, ValueError):  # the browser closed the stream (or the pipe broke): stop the child
                turn.gone = True
                kill_run(run)

        # ---- files
        def _static(self, path: str) -> None:
            if path in ("/", "/index.html"):
                path = "/static/index.html"
            if not path.startswith("/static/"):
                raise HttpError(404, "not found")
            target = resolve_inside(STATIC.resolve(), path[len("/static/"):]) if STATIC.is_dir() else None
            if target is None or not target.is_file():
                raise HttpError(404, "not found")
            extra = {"Content-Security-Policy": CSP} if target.name == "index.html" else None
            self._file(target, STATIC_TYPES.get(target.suffix.lower(), "application/octet-stream"), "no-store", extra)

        def _media(self, base: Path, rel: str) -> None:
            res = resolve_inside(base, rel) if rel else None
            if res is None or res == base or not res.is_file() or res.suffix.lower() not in MEDIA_TYPES:
                raise HttpError(404, "not found")
            if any(is_hidden_part(s) for s in (*rel.replace("\\", "/").split("/"), *res.relative_to(base).parts)):
                raise HttpError(404, "not found")
            self._file(res, MEDIA_TYPES[res.suffix.lower()], "no-cache")

        def _file(self, target: Path, ctype: str, cache: str, extra: dict | None = None) -> None:
            try:
                size = target.stat().st_size
            except OSError:
                raise HttpError(404, "not found")
            start, end, code = 0, size - 1, 200
            rng = self.headers.get("Range")
            if rng:
                m = re.fullmatch(r"\s*bytes=(\d*)-(\d*)\s*", rng)
                if not m or (not m.group(1) and not m.group(2)):
                    return self._send(416, b"", "text/plain", {"Content-Range": f"bytes */{size}"})
                if m.group(1):
                    start = int(m.group(1))
                    last = int(m.group(2)) if m.group(2) else start + PIECE - 1 if ctype.startswith(("video/", "audio/")) else size - 1
                    end = min(last, size - 1)
                else:
                    start = max(size - int(m.group(2)), 0)
                if start >= size or start > end:
                    return self._send(416, b"", "text/plain", {"Content-Range": f"bytes */{size}"})
                code = 206
            length = end - start + 1
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(length))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if self.command == "HEAD":
                return
            with open(target, "rb") as fh:
                fh.seek(start)
                left = length
                while left > 0:
                    chunk = fh.read(min(CHUNK, left))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except TimeoutError:  # a paused or buffered video: the browser reads no further, and asks for the rest when it needs it
                        self.close_connection = True  # never an answer of our own in the middle of the file
                        return
                    left -= len(chunk)

    return Handler


class _CountingReader:
    """The request body as a stream that keeps the handler's unread count (so a refusal can drain the rest)."""

    def __init__(self, handler, n: int):
        self.handler, self.n = handler, n

    def read(self, size: int) -> bytes:
        return self.handler._read(min(size, self.n))


class DeskServer(ThreadingHTTPServer):
    request_queue_size = 128  # the standard 5 turns files of one page load away when the PC is busy
    allow_reuse_address = os.name != "nt"  # on Windows it lets a second desk listen on the port of one that runs, and each page load goes to either

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(app: App) -> ThreadingHTTPServer:
    """Bind 127.0.0.1:<app.port> (0 picks a free port, written back to the app)."""
    httpd = DeskServer(("127.0.0.1", app.port), make_handler(app))
    httpd.daemon_threads = True
    app.set_port(httpd.server_address[1])
    return httpd


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="server.py", description="barsheet desk: a local browser app over the film pipeline.")
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--no-open", action="store_true", help="do not open the browser")
    ap.add_argument("--projects", help="the projects folder (default: <workspace>/projects)")
    ap.add_argument("--claude", help="the Claude Code program (default: claude on the PATH)")
    ap.add_argument("--runner", help="a stand-in for the paid runner (a test script); default: the live Seedance runner")
    for flag, words in (("--h3-render", "a stand-in for h3_render.py, which renders on ComfyUI"),
                        ("--comfy", "the ComfyUI address for the local render"),
                        ("--picture-runner", "a stand-in for picture_send.py, which sends a picture to a paid model"),
                        ("--comfy-output", "the folder ComfyUI saves into (default: the output of its own folder)"),
                        ("--reviewer-tool", "the Gemini reviewer tool (default: review_run.py finds it)"),
                        ("--voice-api", "the voice provider's address (a stand-in for tests)"),
                        ("--voice-key-file", "the voice provider's key file (never opened by the desk)"),
                        ("--voices-file", "the voices list voice_run.py writes")):
        ap.add_argument(flag, help=words)
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stderr)
    projects = Path(a.projects) if a.projects else ROOT / "projects"
    if not projects.is_dir():
        print(f"server: no projects folder at {projects}")
        return 2
    if a.runner:
        runner_cmd = [sys.executable, a.runner]
    else:
        runner_cmd = [sys.executable, str(LIVE_RUNNER)] if LIVE_RUNNER.is_file() else None
    run_options = {k: getattr(a, k) for k in ("h3_render", "comfy", "comfy_output", "picture_runner", "reviewer_tool", "voice_api",
                                               "voice_key_file", "voices_file") if getattr(a, k)}
    app = App(projects, a.port, [a.claude] if a.claude else None, runner_cmd=runner_cmd, run_options=run_options)
    try:
        httpd = make_server(app)
    except OSError as exc:
        print(f"server: cannot listen on 127.0.0.1:{a.port} ({exc.strerror or exc}); pass --port with a free port")
        return 2
    killed = app.sweep_turns()  # an earlier desk's leftover turn children: once the port says no desk runs, before anything can reach this one
    app.hold_names()
    app.paid.arrivals.watch()  # once this desk has its port: reviews on arrival, for the films the director switched on
    threading.Thread(target=app.lists.refresh, args=(True,), daemon=True).start()  # the models of each assistant: no message, no cost
    url = f"http://127.0.0.1:{app.port}/"
    print(f"BARSHEET DESK: {url}")
    print(f"  projects: {app.root}")
    own = service_turn.chosen(app)
    print(f"  claude: {app.claude_cmd[0] if app.claude_cmd else 'not found'}")
    print("  answers: " + ("nobody yet, choose one under Settings, Tools and keys" if service_turn.why_not(app, own) else assistants.name_of(own.id)))
    if killed:
        print(f"  stopped {killed} Claude turn(s) an earlier desk left running")
    print(f"  runner: {app.paid.runner}" + (" (nothing is sent and nothing is spent)" if app.paid.runner == "test" else ""))
    print("  local render: {local}, reviewer: {reviewer}, voice: {voice}".format(**app.paid.health()))
    print("  Ctrl+C stops the server.")
    sys.stdout.flush()
    if not a.no_open:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.shutdown()
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
