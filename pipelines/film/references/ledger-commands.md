# Ledger: commands

## Commands (the contract fp.py implements)
```
fp init <p> --title T [--aspect 16:9] [--fps 24] [--length S] [--bpm N] [--meter 3/4] [--video seedance-2.5] [--platform fal] [--stills krea2] [--previs blender-clay]
fp project <p> set [init's flags but --title optional; --length ""/--bpm "" clear] [--json]   # bar_s follows; logs who
fp bible <p> set story|canon|style|lessons <path-or-ref>
fp cast <p> add|set <Name> [--sheet P] [--voice P] [--height "6'8\""] [--colour red] [--lora P] [--about T] [--voice-id ID] [--voice-name N]   # also: list
fp cast <p> remove <Name>                                   # refused while a shot or library entry names it
fp location <p> add|set <name> [--plate P] [--about T]      # add needs --plate; also: list, remove <name>
fp scene <p> add <sid> --name N [--purpose "..."] [--order k]                              # also: list
fp scene <p> set <sid> [--name N] [--purpose T] [--order k] [--track quick|full|direct] [--motion none|context|chain] [--motion-note T]
fp scene <p> remove <sid>                                   # only an empty scene (no versions, shots, jobs, audio)
fp scene <p> track <sid> quick|full|direct                  # the director's track
fp plan <p> <sid> add <plan.md> [--note "..."] [--out-of-order "<the director's words>"]   # reads Track:, sets the track
fp shots <p> <sid> import <plan.md | cutlist_vNNN.json | legacy shotlist.md> [--boards-dir D]
    # plan.md shot table (must pass beats_check): shots <sid>_<id>, range_s summed from dur; cutlist json: range_s
    #   and lens from the build; else the legacy table. --boards-dir registers D/<id>_*.png as each shot's board.
fp shot <p> <sid> add|set <shot_id> [--range a b] [--beats ...] [--beat ...] [--size ...] [--lens MM] [--height ...] [--angle ...] [--move ...] [--intent ...] [--location ...] [--cast a,b] [--action ...] [--cut-out ...] [--keyframe [on|off]]
    # add needs --range; on set "" clears a field
fp shot <p> <sid> remove <shot_id>                          # refused while a job or a board/paint version holds it
fp art <p> <scope> <kind> add <path-or-dir> [--note "..."] [--parent vN] [--out-of-order "<the director's words>"]
    # project: story script song (.md) | scene: beats stills previs blockout refs (plan via fp plan) | shot: board paint | job: prompt
    # ahead of the recommended path it registers with a note (ledger.md, The order ruling)
fp art <p> <scope> <kind> retire <vN> --note "..."         # history without a verdict
fp review <p> <scope> <kind> <vN> approve|reject [--note "..."] [--t SEC]   # director verdicts; --t anchors the note
fp note <p> <scope> [<kind> <vN> | take <N>] --text "..." [--t SEC] [--by director|claude]
fp job <p> <sid> add <jid> --duration S [--shots a,b] [--target seedance|h3] [--route R] [--grade draft|final] [--clip <job clip>] [--blockout vN] [--video P] [--images N] [--audio N] [--out-of-order "<words>"]
    # a draft unless --grade final (must pass the final gate); --route defaults from the target (h3-local, else
    #   fal-seedance); --clip: the slice_jobs clip, blockout version from jobs.json beside it, --blockout overrides
fp job <p> <sid> set <jid> [--shots a,b] [--duration S] [--target T] [--route R] [--video P] [--images N] [--audio N]
    [--h3-mode t2v|i2v|fl2v|ref2v] [--h3-size WxH] [--h3-final on|off] [--continuity none|context|chain]
    [--context-from JID/N|none] [--frames-per-segment N] [--steps N]   # h3 settings need target h3; the first one needs --h3-mode
fp job <p> <sid> ref <jid> add <rNNN> --role R [--at SEC] [--pos k] | remove <rNNN> [--role R] | clear   # --at: anchors only
fp job <p> <sid> ref <jid> set <rNNN> [--role R] [--new-role R2] [--at SEC|""] [--pos k]   # one entry; --role when it has several
fp job <p> <sid> grade <jid> draft|final [--as-is "<the director's words>"]   # final checks the gate; --as-is waives it
fp job <p> <sid> segment <jid> add --panel rNNN [--seed N] [--pos k] | set <k> [--panel rNNN] [--seed N] | remove <k> | clear
    # a chained H3 job's panels (2 to 6, pictures from the library); the first sets frames_per_segment 209, steps 20
fp ref <p> add <file> [--tags a,b] [--about T] [--cast a,b] [--location a,b] [--scene s01,s02]   # library entry rNNN
fp ref <p> set <rNNN> [same flags] | remove <rNNN> | list [--tag T]   # remove keeps the file; refused while a job sends it
fp package <p> <jid> [--write]    # targets.py compiles the job for its target; --write writes jobs/<jid>/package.json
fp learn <p> add --text T [--source S] [--by director|claude] [--platform]   # --platform also files it as PNNNN
fp learn <p> set <LNNN> [--state kept|dropped] [--note T] | list
fp affected <p> [--json]          # read-only: everything that no longer agrees (ledger.md, What a change touches)
fp sends <p> <jid> [--json]       # read-only: what a run of the job would send, against what the director approved
fp flag <p> add --item KEY --text T [--cause C] [--by claude|director|gemini|platform]
fp flag <p> set <FNNN> --state open|addressed|task|ignored [--note T] | list [--state S] [--item KEY] [--json]
fp report <p> add --item KEY --by gemini|claude --file <report.md> --of <reviewed file> [--model M]
fp report <p> list [--item KEY] [--json]
fp take <p> <jid> add <path> [--usd X] [--request-id ID] [--note "..." [--t SEC]] [--date ISO] [--verdict approved|rejected|pending]
fp take <p> <jid> <N> approve|reject [--note "..."] [--t SEC]
fp take <p> <jid> <N> price --usd X [--note "..."]           # a failed run's charge, confirmed on the dashboard
fp audio <p> <sid> add <path> --kind song|voice|sfx [--label T] [--at SEC] [--in SEC] [--gain DB] [--line lNN [--voice-id ID] [--model M]]   # also: list
fp line <p> <sid> add --who <Name|narrator> --text T [--voice-id ID] [--at SEC] [--note T] [--pos k]   # ledger-sound.md
fp line <p> <sid> set <lNN> [same flags] | remove <lNN> [--keep-audio] | list [--json]
fp audio <p> <sid> set <aNN> [--label T] [--at SEC] [--in SEC] [--gain DB] [--mute on|off]
fp audio <p> <sid> remove <aNN>                              # the entry goes, the file stays; an id is never reused
fp cost <p> add --usd X --what "..." [--route R] [--job J]
fp gate <p> <name> pass|fail|pending [--evidence "..."]
fp adopt <p> <scope> <kind> <path-or-dir> [--v N] [--note "..."] [--verdict approved|rejected|pending] [--date ISO]
fp verify <p>                     # every registered file, folder and job clip exists and matches its sha1
fp status <p> [--json]            # one screen: per scene step + status + track, each kind, History, shots, jobs, spend
fp next <p>                       # the single next step on the recommended path, prefixed with its step N/6
fp board <p>                      # writes production.md next to the ledger
fp handoff <p> [--note "..."]     # writes HANDOFF_<YYYY-MM-DD>.md (status, open verdicts, log tail, next step)
```
Item keys (flags, reports, `affected`): `project`, `story`, `script`, `scene:<sid>`, `rung:<sid>/<kind>`, `shot:<id>`,
`job:<jid>`, `take:<jid>/<n>`, `timeline:<sid>`, `audio:<sid>/<aNN>`, `cast:<name>`, `location:<name>`, `ref:<path>`,
`library:<rNNN>`, `line:<sid>/<lNN>`, `song`; a flag's or report's key must name something that exists.

`--json`: `flag list`, `report list`, `line list` print entries as stored (ledger-schema.md, ledger-sound.md).

Platform inbox: `python scripts/film_production/learnings.py [--file F] add --text T [--project P] [--source S]
[--by B] | list [--state S] [--json] | propose <PNNNN> --outcome covered|rule|app|trial|decline --text T | rule <PNNNN>
accept|decline --words "<the director's>" | close <PNNNN> --changed a.md,b.md --note T` (env
`FILM_PLATFORM_LEARNINGS` moves the file; a ruling is refused from the Film Desk's Claude panel).

**What `fp affected` reports** (read-only facts, `{"item", "kind", "text", "cause"}`): `stale-take` (a take's
`made_with` (prompt, reference sha1 or role, chain panel, sha1 or seed, guide, duration) differs from the compile now);
`stale-package` (`fp.package_drift`: package.json against the whole compile bar `compiled`, `written_by`,
`generated_by`; unparsable; or missing while the job has v4 takes); `changed-file` (`fp verify`, naming its users); `length` (a job against its shots' span, over 0.5 s; a scene's final jobs against the plan's
runtime; a sound or timed note past the scene; the scenes over the target length, or under it once every scene has a
plan); `older-than` (script before story, beats before script, plan before beats, the prompt of a ladder or draft
job before its plan; history jobs are left out); `missing` (a shot, a library entry or a chain panel a job names);
`stale-report`; `stale-voice` (ledger-sound.md).

**The desk's Claude panel** (`FILM_DESK_PANEL` set, any value): exit 3, "that is the director's to do on the desk:
...", for `review`, a take `approve|reject` or `--verdict approved|rejected`, `adopt --verdict approved|rejected`,
`job grade final`, `job add --grade final`, any `--as-is`, every `gate` write, `learn set --state`, `flag set --state addressed|ignored`; takes.py: `log judge`, `log cap`, `log add` with a verdict, `check --cap-usd` or a raised `--cap-takes`. Under it `--out-of-order` words are Claude's
("Claude worked ahead: ...", job note `by: claude`, version `note_by: claude`).

**`fp sends`** (`fp.send_facts`): `{job, scene, target, route, grade, duration_s, prompt{path, v, verdict, approved,
approved_date, registered_sha1, sha1_now, bytes, exists, matches_registered}, approval{date, basis}, files[{role, ref,
path, bytes, exists, registered_sha1, sha1_now, changed, after_approval}], package_drift, problems, cannot_know}`;
`run_gate` refuses a final on any problem (waiver or not); a draft gets notices.

A typed path is tried against the working directory, then the project folder. Exit codes: 0 ok, 1 refusal (a plain
sentence, a hint may follow), 2 ledger missing or corrupt, 3 refused on the desk panel. Plain UTF-8 text; no command touches the
GPU, the network, or money.
