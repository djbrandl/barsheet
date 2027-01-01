# Ledger: commands

## Commands (the contract fp.py implements)
```
fp init <p> --title T [--aspect 16:9] [--fps 24] [--length S] [--bpm N] [--meter 3/4] [--video seedance-2.5] [--platform fal] [--stills krea2|nano-banana-3-plan|nano-banana-3|seedream-5.5] [--previs blender-clay]
    # also writes film f01, titled as the project and with the same format
fp project <p> set [init's flags but --title optional; --length ""/--bpm "" clear] [--json]   # bar_s follows; logs who
    # aspect, fps, length, bpm and meter are what a new film starts with: it changes no film there is (fp film <p> set <fid> does that)
    # --model STEP=fable|opus|sonnet|haiku|gemini, repeatable ("STEP=" clears): who answers a conversation about the step
    #   first; the director's: a desk turn may not set it
    # --stills is a picture model of core/stills.py
fp project <p> set --background T | --background-file F               # the world's background: backstory, context; "" clears
fp project <p> set --bin-days N   # how long what was removed or edited over is kept: 1 to 3650, 0 for good; 30 when never set. A new time counts from today for what is kept already. The director's
fp project <p> set --campaign-file F   # the director's own campaign file outside the platform, a whole path; "" clears. The director's
fp film <p> add --title T [--about T] [--aspect W:H] [--fps N] [--length S] [--bpm N] [--meter B/U] [--order k]   # a new film fNN (never reused); its format is the world's where it is not given
fp film <p> set <fid> [--title T] [--about T] [--aspect W:H] [--fps N] [--length S|""] [--bpm N|""] [--meter B/U] [--order k] [--song FILE|""] [--song-gain DB] [--song-mute on|off] [--song-trim-end S] [--song-fade-in S] [--song-fade-out S] | remove <fid> | list [--json]   # remove: whole, with all it holds; files stay, its versions' cost stays in the spend
fp film <p> fork <fid> [--title T]                        # the director's: the film again as a variant, "<title> (variant)" by default
    # new ids for its scenes, shots and current takes, and an own file for each text (idea, script, beats, plan, prompts);
    #   versions keep their mark, takes start as drafts. Pictures, guides, clips and sounds
    #   are named, not copied; cast, places, locks and library are shared. Versions, costs, caps, budget, flags, reports,
    #   the finish and history takes stay with the parent. A copied take's --context-from names the copy's version.
    #   `remove <fid>` on a variant is the director's: it goes whole, its files stay, and it can be undone. Refused once one of
    #   its takes was run, a report is about it, or it holds a scene that was not copied with it
    # add and set also take --budget USD (0.01 to 100000, "" clears; what the director means to spend: a desk turn may not
    #   set it, and going over it refuses nothing)
    # set also takes --song FILE (the film's finished song; "" takes it off), and --review-arrivals on|off: from then on each version and picture the director adds to the film is uploaded
    #   to Google for Gemini's facts, by the running desk; off by default, and the director's alone (desk.md, Runs)
    # add and set also take --background T | --background-file F (the film's background, at most 12000 characters; "" clears)
fp background <p> [--film F] [--json]                            # read: the world's background, or with --film that film's
    # remove: only a film with no scene and no story or script version that is not retired (fp art <p> film:<fid>
    #   story|script retire vN --note "..."); list --json prints fp.film_facts per film
fp bible <p> set story|canon|style|lessons <path-or-ref>
fp cast <p> add|set <Name> [--sheet P] [--voice P] [--height "6'8\""] [--colour red] [--lora P] [--about T] [--voice-id ID] [--voice-name N]   # also: list
fp cast <p> remove <Name>                                   # refused while a shot, line, library entry or lock names it
fp location <p> add|set <name> [--plate P] [--about T]      # add needs one of them; also: list, remove <name>
    # cast, location, prop and ref add|set (ref want too): [--real "<real game or world>"] [--real-refs r004,r007]; "" clears.
    #   A desk turn replaces no words, height, sheet, plate, LoRA or prompt of such a design, writes and removes no lock of it,
    #   does not remove it, and replaces no wardrobe a scene gives it; it fills what is empty; source pictures are optional (ledger.md)
fp prop <p> add|set <name> [--picture P] [--about T]        # a thing that is designed or has to match, also a vehicle; a creature is cast. All that `location` has: list, copy, rename, mentions, settle, fill, state, remove
fp guise <p> list [KIND:NAME]                                 # the looks of a character, a place or a prop (KIND cast | location | prop); the first, g01, is the thing as described
fp guise <p> add KIND:NAME --name N [--about T]              # one more look; --about: what differs from their own description
fp guise <p> set KIND:NAME/gNN [--name N] [--about T] [--picture rNNN|FILE] [--asked]   # --picture: its picture in use ("" none)
fp guise <p> remove KIND:NAME/gNN                            # a scene that had it has the first one; g01 is never removed
fp guise <p> wear <sid> KIND:NAME[/gNN]                      # the look they have in a scene; without /gNN the first. The scene's runs send its picture
fp scene <p> set <sid> --location NAME                       # the place a scene happens in; a shot with no place of its own is there ("" clears)
fp cast|location <p> rename <name> <new name>                # one change: every text, shot, line and picture says the new name; finished versions keep theirs
fp cast|location <p> mentions <name>                         # where the word of an earlier name still stands as a plain word, each with its mark
fp cast|location <p> settle <name> <mark>[,<mark>...]        # those are this one: they say the name from now on
fp names <p> [--convert]                                     # who has which id; --convert: a world from before ids, once, with a copy kept
fp cast|location <p> fill <name> <file>                     # the sheet or plate it has none of (or whose file is gone); never replaces one
fp cast|location <p> state <name> draft|tested|locked [--evidence E] [--note T]   # --evidence is optional; a place whose plate is not there stays draft
    # locked, and leaving locked, are the director's; while locked --sheet/--voice/--plate and remove are refused
fp lock <p> add --kind lens|light|voice|behaviour|other [--owner N] [--title T] (--text T | --file F)
    # owner: lens none, light a place, voice/behaviour a cast name, other optional; the text is kept as written
fp lock <p> set <KNNN> [--kind K] [--owner N] [--title T] [--text T | --file F]   # a new text keeps the old in history
fp lock <p> state <KNNN> draft|tested|locked [--evidence E] [--note T] | remove <KNNN> | list [--kind K] [--owner N] [--json]
    # set and remove are refused while the lock is locked
fp scene <p> add <sid> --name N [--purpose "..."] [--order k] [--film F]   # default: the only film; also: list
fp scene <p> set <sid> [--name N] [--purpose T] [--order k] [--film F] [--track quick|full|direct] [--motion none|context|chain] [--motion-note T] [--light T] [--sound T] [--details T]
    # --film moves the scene with its shots, takes and versions
fp continuity <p> set <sid> [--time dawn|morning|noon|afternoon|dusk|evening|night] [--time-why W] [--new-day on|off]
    # [--scene-props P [--scene-props-why W]]: props nobody carries, held against the last earlier scene in the same place
    # [--cast <Name> --wardrobe W --props P --injuries I, each with its -why]; a few words each, parts apart by commas; "" clears
    # --new-day: the scene starts another day (a dawn or morning after a night does by itself), so an earlier hour is no clash
    # a value is held against the last earlier scene of the film that says something of the same thing; another one is a
    #   clash until its -why says the change is meant (the director's; a new value drops it). A notice
fp continuity <p> list [--film F] [--json]
fp scene <p> copy <sid>                                     # behind it, with its shots, texts and current takes under new ids; no versions
fp scene <p> remove <sid>                                   # with all it holds and the flags and reports on it. So do shot, job and take remove:
    #   no file is deleted, what the versions cost stays in the film's spend, fp revert brings it back whole; refused while a run of it is going
fp scene <p> park <sid>                                     # kept with all it holds, and no part of the film; unpark: back in it
fp scene <p> track <sid> quick|full|direct                  # the director's track
fp scene <p> cut <sid> earlier|later|off|on|again --shot S [--piece pcN] | planned   # the order on the cut alone; again: it plays once more, right after. --piece: which one, of a shot that is there twice
fp scene <p> cut <sid> take --shot S --take JOB/N [--piece pcN]   # another version that shows the shot, for this place alone
fp scene <p> cut <sid> trim --shot S [--from S] [--to S] [--lead S] [--tail S] | whole --shot S   # where the shot starts and ends in its version; its own sound earlier or longer than its picture
fp scene <p> cut <sid> sound --shot S [--piece pcN] [--mute on|off] [--gain DB] [--fade-in S] [--fade-out S]   # how the shot's own sound is heard, whichever version plays; --take JOB/N in place of --shot: every shot that plays it
fp cut <p> list | new [--name N] [--note T] | set CUT [--name N] [--note T] | use CUT | remove CUT   [--film F]   # a film's cuts, one in use; new: a copy of it, in use from then on
fp plan <p> <sid> add <plan.md> [--note "..."]   # reads Track:, sets the track and the shots (the director's own values stay); each beats_check problem is a notice
fp plan <p> <sid> print [vN] [--to FILE]   # the plan as its shots are now, in the plan's own form; read this, not the version's file. --to: into a file, for a tool
fp brief <p> <sid|shot|jid|cast:NAME|location:NAME|prop:NAME> [--json]    # all that is known of it and of what it points to; of a take, also what its prompt must hold
fp film-check <p> --film <fid> [--scene s01,s02 | --gaps]    # the film in short, and the readings its check takes; --scene: one of them, those scenes in full with their prompts and what a reader who wrote none of it is asked; --gaps: only what a prompt leaves out of its scene and where two scenes clash
fp made <p> <scene:|shot:|job:|cast:|location:|prop:ID> [<property,...> hand|ai] [--json]   # who made each property; hand is kept as it is, ai may be reworked
fp from-clip <p> <film> <list.json>   # the desk's press "Create Scenes and Shots": scenes, shots, beats, cast and places of a video of the library, in one save; refused to a turn
fp shots <p> <sid> import <plan.md | cutlist_vNNN.json | legacy shotlist.md> [--boards-dir D]
    # plan.md shot table (must pass beats_check): shots <sid>_<id>, range_s summed from dur; cutlist json: range_s
    #   and lens from the build; else the legacy table. --boards-dir registers D/<id>_*.png as each shot's board.
fp shots <p> <sid> frames [--take JID]                       # a frame of its clip, at its middle, for every shot that came from one and has none yet of the stretch it has now; --take: of that take's shots, each frame attached to it
fp shot <p> <sid> add|set <shot_id> [--name "..."] [--range a b] [--beats ...] [--beat ...] [--size ...] [--lens MM] [--height ...] [--angle ...] [--move ...] [--intent ...] [--location ...] [--cast a,b] [--props a,b] [--action ...] [--want ...] [--turn ...] [--reaction ...] [--pause ...] [--windup ...] [--impact ...] [--details ...] [--why ...] [--staging ...] [--asked] [--cut-out ...] [--keyframe [on|off]]
    # add needs --range, or --after <shot> --length S (the shots behind it move along); set --length S or --step earlier|later moves them too.
    #   --name: what the page calls it, a few words; on set "" clears a field. --asked (also scene, job, cast, location): the director asked for it in words,
    #   so a model may change what they set by hand
fp shot <p> <sid> copy <shot_id>                            # right after it, as long as it, without its pictures
fp shot <p> <sid> picture-want <shot_id> [--prompt T]       # its picture as a wanted one, from its own words; made on this PC it is a rough still
fp shot <p> <sid> frame <shot_id> [--at S] [--take JID]    # a frame of the clip the shot came from, into the library; S on the scene's clock, default the shot's middle; --take: attached to that take
fp shot <p> <sid> remove <shot_id>                          # out of the takes that make it too; the shots behind it close up
fp art <p> <scope> <kind> add <path-or-dir> [--note "..."] [--parent vN] [--film F]   # then the one in use
    # a prompt from a file outside the world is copied into jobs/<jid>/ and the copy is registered (adopt too)
    # film:<fid>: story script (.md) | project: song (.md), and story script of --film F or the only film
    #   (refused with the film list when there are several) | scene: beats stills previs blockout refs (plan via
    #   fp plan) | shot: board paint | job: prompt. review, note and adopt take the same scopes and --film
    # <path> may be `-` for a text (story, script, song, beats, plan, prompt; `fp plan ... add -` too): the words come
    #   on standard input and fp names and writes the version's file. A desk turn gives them as the fp tool's `text`; its
    #   file tools write notes only
    # --from-below (add, script or beats): written from the scenes or the shots that were there first: the beats, or the plan, that are
    #   there agree with it and are not out of date
    # --looked-up FILE (add, amend, `fp plan ... add`): what was looked up online for the text. The desk adds it by itself; a turn cannot
fp art <p> <scope> <kind> retire <vN> --note "..."         # history; one in use hands over to the newest left
fp art <p> <scope> <kind> show <vN> [--rest MARK]            # a text version: "base SHA1" of its file, then its words
    # in a desk turn a text over 20000 characters comes in parts: each names the --rest for the next, the last has the base
fp art <p> <scope> <kind> amend <vN> <file>|- [--base SHA1] [--note "..."] [--film F]
    # story, script, song only: the file's text (UTF-8, inside the project) is written over the CURRENT version's own
    #   file; sha1, bytes, edited and edited_by are updated. A kept version stays kept, and a desk
    #   turn does not amend one. --base: the sha1 of
    #   the version's file when it was read (show prints it); refused when the file changed since, whoever wrote it. A
    #   desk turn must give it. <file> itself is read and left as it is. Refused when anything else in the ledger names
    #   the file or a folder that holds it. The log line holds both sha1s and both sizes
fp art <p> <scope> <kind> remove <vN>|older|all [--expect v1,v2] [--film F]
    # story, script, song only, the director's act: any version but the current, every one older than it, or all of
    #   them, the current included (the slot is then empty). The entry goes, and its file with it; the number is never
    #   given again (adopt --v refuses it too). --expect: the versions that go; refused when they are not exactly
    #   these. The ledger and every file that goes are copied to the backups first (no copy, no removal). A file that
    #   stays prints one line, `kept vN (still used elsewhere|outside the project|it could not be deleted|it
    #   reads as a key, so no copy of it is made): <path>`; it is in use when anything in the ledger but the log names
    #   it or a folder that holds it. fp revert undoes amend and remove while the copy each makes first is kept (--bin-days)
fp review <p> <scope> <kind> <vN> keep|unkeep|use [--note "..."] [--t SEC]   # the director's, each optional
    # keep: a mark for a version they like; use: go back to an earlier version (or forward again)
fp note <p> <scope> [<kind> <vN> | take <N>] --text "..." [--t SEC] [--by director|claude]
fp note <p> <shot> --for blockout|prompt|story --text "..." [--t SEC] [--on vN]   # what is to change at a moment of a shot, SEC into it; --on: the blockout version it was written over
fp note <p> <shot> change nN [--text "..."] [--for F] [--t SEC] [--done | --open]  |  <shot> remove nN  |  <scene|shot> list [--for F]   # list: the open ones
    # the open ones for the prompt are in fp brief of every take that holds the shot
fp job <p> <sid> add <jid> --duration S [--name "..."] [--shots a,b] [--target seedance|happywan|magi|h3] [--route R] [--quality Q] [--grade draft|final] [--clip <job clip>] [--blockout vN] [--video P] [--images N] [--audio N] [--pictures JSON]   # a new take sends the sheets and plates of its shots' cast and places and the style's example pictures, and for HappyWan the frames of its shots; --pictures '[{"cast": NAME}, {"location": NAME}]': of the cast and places only those
    # a draft unless --grade final; --route defaults from the target (h3-local, else
    #   fal-seedance, happywan or fal-magi); --clip: the slice_jobs clip, blockout version from jobs.json beside it, --blockout overrides
fp job <p> <sid> set <jid> [--shots a,b] [--duration S] [--target T] [--route R] [--quality 480p|720p|1080p|prime-480p|prime-720p|prime-1080p (HappyWan; Seedance: 720p|480p-preview; MAGI-2: 1080p)] [--video P] [--images N] [--audio N]
    [--h3-mode t2v|i2v|fl2v|ref2v|""] [--h3-size WxH] [--h3-final on|off] [--continuity none|context|chain]
    [--context-from JID/N|none] [--frames-per-segment N] [--steps N]   # h3 settings need target h3; no --h3-mode, or "": it follows from the pictures
    # --context-from: the version it continues from; it sets --continuity context, and none sets it back (a chain stays one)
fp job <p> <sid> ref <jid> add <rNNN> --role R [--at SEC] [--pos k] | remove <rNNN> [--role R] | clear | fill   # --at: anchors only; fill: the pictures of its shots' cast, places and style, and for HappyWan their frames, it does not send yet
fp job <p> <sid> ref <jid> set <rNNN> [--role R] [--new-role R2] [--at SEC|""] [--pos k]   # one entry; --role when it has several
fp job <p> <sid> track <jid> FILE --track depth|skeleton|motion|raw --of rNNN --start S --duration N [--who NAME]   # the take follows that stretch of a clip; the desk makes FILE (Follow a Clip); the director's
fp job <p> <sid> copy <jid> | remove <jid>                  # a copy is a draft with its settings, references and prompt, and no versions
fp job <p> <sid> rehearse <jid>                       # the small free H3 take that shows a paid take's shots first, made or brought up to it, with its pictures in order, as many as H3 takes (9), but for those taken off the rehearsal by hand; its prompt is written after
fp job <p> <sid> grade <jid> draft|final              # a label: what its videos are meant for
fp job <p> <sid> segment <jid> add --panel rNNN [--seed N] [--pos k] | set <k> [--panel rNNN] [--seed N] | remove <k> | clear
    # a chained H3 take's panels (2 to 6, pictures from the library); the first sets frames_per_segment 209, steps 20
    # and, on a take with no H3 settings yet, continuity chain
fp job <p> <sid> segment <jid> again <k> [--from N] [--seed N]   # a new seed (without --seed the one set since that version, else a random one) for part k alone, to be made again with version N's other
    # parts (without --from the newest that fits); refused when no version kept its parts or anything but that seed changed since. It renders nothing: h3_run.py --part k does
fp ref <p> add <file> [--tags a,b] [--about T] [--cast a,b] [--location a,b] [--prop a,b] [--scene s01,s02] [--route R] [--surface T] [--prompt T | --prompt-file F] [--uses N]
    # library entry rNNN; --route krea2|nano-banana-3-plan|nano-banana-3|seedream-5.5|blender|elevenlabs|by-hand|other
fp ref <p> want --kind image|video|audio|model|text --about T [--tags ..] [--cast N] [--location N] [--prop N] [--scene S] [--route R] [--prompt T | --prompt-file F]
    # a wanted entry rNNN, no file yet, state draft; no take sends it until filled; `ref state` to tested or locked
    #   is refused until filled: "rNNN has no file yet. Fill it first." + fp ref <p> fill rNNN FILE
fp ref <p> prepare <rNNN>          # a picture made by hand: its prompt and numbered copies of its references in by_hand/<rNNN>/; the ledger is not changed
fp ref <p> fill <rNNN> <file> [--surface T] [--uses N]       # the file of a wanted entry, of its kind: the director's own, or a version when `prepare` laid it out
fp ref <p> set <rNNN> --size 2K --aspect 16:9   # for a picture that a paid model makes: one of its own sizes and shapes; "" goes back to the usual
fp ref <p> set <rNNN> --fields '{"camera": "...", "light": "..."}'   # a Krea 2 prompt as its nine fields, joined into `prompt` in this order:
    #   camera head hair skin clothing arms background light capture; a field not named stays; not with --prompt; prints the check
fp ref <p> check <rNNN>            # the prompt against the Krea guide: `fails <field>`, `look at <field>`, then whether it passes; writes nothing
fp ref <p> set <rNNN> [add's flags; "" clears] | state <rNNN> draft|tested|locked [--evidence E] [--note T]
fp ref <p> another <rNNN> | same-look <rNNN> --about T [want's flags]   # a wanted picture like one that is there: its words
    #   and look, or its look alone; `python scripts/film_production/still_run.py <p> <rNNN>` shows what making it here would send, `picture_send.py` the same for a model it is sent to, with its price or on the Google plan
fp picture <p> want cast:NAME[/gNN] | location:NAME[/gNN] | prop:NAME[/gNN] [--route R]   # the wanted entry for a missing sheet or plate, its prompt from the world's words; filling it sets the sheet or plate
fp picture <p> add cast:NAME | location:NAME | prop:NAME [--about T] [--route R]   # one more picture of them, also when one is in use: --about says what it shows (none: the whole
    #   figure or the wide place). The first is the one in use when made; a later one joins their pictures, and the one in use goes along as its reference
fp picture <p> make <rNNN> [--route R]   # gives a wanted picture the route (krea2) and the prompt it lacks; makes nothing by itself. krea2 sends words only, so no reference picture goes along
fp picture <p> keep|remove|restore <rNNN> <N>   # the director's choice between the versions of a picture, by number: keep uses it, remove takes it away from the ones to choose from; no file goes
    # `still_run.py <p> <rNNN> --n 4 [--like N]` shows what making several, or more like one, would send
fp picture <p> new cast:NAME | library:<rNNN> --change T [--route krea2|nano-banana-3-plan|nano-banana-3|seedream-5.5|by-hand] [--seen PATH]   # a wanted picture that is a change of one that is there; a sheet that is not in the library yet is added to it; the parent is not touched
fp ref <p> remove <rNNN> | list [--tag T]   # remove keeps the file; refused while a take sends it or it is locked
fp style <p> list [--film F] [--json] | add --title T [--note T] [--words T | --file F] [--refs rNNN,...]
    | set <STNNN> [the same fields] | use <STNNN|none|same> [--film F | --for rNNN] | remove <STNNN>
    # the art style of the pictures and films in words, with example pictures. The first one is in use at once for the world; a film or a
    # wanted picture may have its own, or none (same: no choice of its own). The words are added to a picture's prompt when it is
    # sent or laid out, never stored in it; a video prompt carries them itself. How they are written: craft/style-words.md
fp look <p> list [builds|loras|recipes [--words W]] [--json] | add [--title T] [--recipe <name> | --of <rNNN|LKNNN>] [settings]
    | set <LKNNN> [--title T] [settings] | use <LKNNN|none> [--film F | --for rNNN] | remove <LKNNN>
    # a saved Krea recipe: from the guide's settings, a recipe kept in ComfyUI's folder by its name, a picture made here, a look.
    # settings: --build FILE (one of list builds) --loras JSON (the whole stack: [{"path", "strength", "on", "trigger"}],
    # paths as list loras gives them) --size WxH --steps N --cfg N --sampler S --scheduler S --shift N|"" --clip FILE --vae FILE --negative T.
    # use: the world's look, a film's own, a wanted picture's own; none: no look of its own
fp package <p> <jid> [--write | --models]    # targets.py compiles the take for its target; --write writes jobs/<jid>/package.json
    # --models: read-only, the take against every model: what each refuses, is not sent, costs, and what it can take
    # without --write, each prompt law the current prompt breaks follows as a notice: line, with its line number
fp learn <p> add --text T [--source S] [--by director|claude] [--platform]   # --platform also files it as PNNNN
fp learn <p> set <LNNN> [--state kept|dropped] [--note T] | list
fp affected <p> [--film F] [--json]   # read-only: everything that no longer agrees (ledger.md, What a change touches)
fp ready <p> [--film F] [--scene S] [--job J] [--json]   # read-only: each shot's needs, and whether its take can run
fp symptoms [--json]              # the symptom table (no project)
fp sends <p> <jid> [--json]       # read-only: what a run of the take would send, what stops it, what is missing or changed
fp flag <p> add --item KEY --text T [--cause C] [--by claude|director|gemini|platform]
fp flag <p> set <FNNN> --state open|addressed|task|ignored [--note T] | list [--state S] [--item KEY] [--json]
fp report <p> add --item KEY --by gemini|claude --file <report.md> --of <reviewed file> [--model M] [--flags <flags.json>] [--brief arc|describe|layout]
    # --flags (review_run.py writes it): each fact becomes an open flag on its shot, in the same save; open flags of earlier
    # reviews of that file are closed. A rejection of the version, or of the scene's or shot's version, closes them too; a task stays
    # --brief (review_run.py writes it): a story read or a description, not a review
fp report <p> list [--item KEY] [--json]
fp take <p> <jid> add <path> [--usd X] [--request-id ID] [--note "..." [--t SEC]] [--date ISO] [--verdict approved|rejected|pending] [--symptom K ...]
fp take <p> <jid> <N> approve|reject [--note "..."] [--t SEC] [--symptom K ...]
    # --symptom (repeatable) only with a rejection: identity place look voice acting staging camera missing pacing artefact sound other
fp take <p> <jid> <N> name --name "..."                     # what the page calls it; without one, after what the director wrote about it
fp take <p> <jid> <N> remove                                # its number is not given again
fp take <p> <jid> <N> price --usd X [--note "..."]           # a failed run's charge, confirmed on the dashboard
fp audio <p> <sid> add <path> --kind song|voice|sfx [--label T] [--at SEC] [--in SEC] [--gain DB] [--line lNN [--voice-id ID] [--model M]]   # also: list
fp line <p> <sid> add --who <Name|narrator> --text T [--voice-id ID] [--at SEC] [--note T] [--pos k]   # ledger-sound.md
fp line <p> <sid> set <lNN> [same flags] | remove <lNN> [--keep-audio | --with-audio] | list [--json]
fp line <p> <sid> cut [lNN] --from <rNNN|FILE> --in SEC --out SEC [flags of add]   # the line's own recording, sent with its takes, on no cut
fp line <p> <sid> set <lNN> --clip <rNNN|FILE|"">              # a file that holds the line alone; "" takes it off
fp line <p> <sid> set <lNN> --gain DB                           # how loud it is in the cut; 0 as it was recorded
fp audio <p> <sid> set <aNN> [--label T] [--at SEC] [--in SEC] [--trim-end SEC] [--fade-in SEC] [--fade-out SEC] [--gain DB] [--mute on|off]
fp audio <p> <sid> remove <aNN>                              # the entry goes, the file stays; an id is never reused
fp cost <p> add --usd X --what "..." [--route R] [--job J]
fp gate <p> <name> pass|fail|pending [--evidence "..."] [--film F]   # finish: the film's; --evidence is a note, optional, kept when the finish is taken back (--film or the only film); others the world's
fp adopt <p> <scope> <kind> <path-or-dir> [--v N] [--note "..."] [--verdict approved|rejected|pending] [--date ISO]
fp verify <p>                     # every registered file, folder and take's clip exists and matches its sha1 (wanted entries have none)
fp status <p> [--film F] [--json]   # one screen: asset states, per film its line, per scene step + status + track,
                                    #   each kind, History, shots, takes, same-failure notices, spend; --json: the
                                    #   ledger, with --film only that film and its scenes
fp next <p> [--film F]            # the single next step on the recommended path, prefixed with its step N/6;
                                  #   same-failure notices follow as notice: lines
fp board <p> [--film F]           # writes production.md (production_<fid>.md with --film) next to the ledger
fp handoff <p> [--note "..."] [--film F]   # writes HANDOFF_<YYYY-MM-DD>.md (status, versions to pick, log tail, next step)
```
Item keys (flags, reports, `affected`): `project`, `story`, `script` (the only film's; with several films an
`affected` text names the film), `scene:<sid>`, `rung:<sid>/<kind>`, `shot:<id>`,
`job:<jid>`, `take:<jid>/<n>`, `timeline:<sid>`, `audio:<sid>/<aNN>`, `cast:<name>`, `location:<name>`, `prop:<name>`, `ref:<path>`,
`library:<rNNN>`, `line:<sid>/<lNN>`, `song`, `film:<fid>` (a report on it is of its whole cut); a flag's or report's key must name something that exists.

`--json`: `flag list`, `report list`, `line list`, `lock list` print entries as stored (ledger-schema.md,
ledger-sound.md); `film list` prints `fp.film_facts`; `ready` prints `fp.readiness`; `symptoms` prints `fp.SYMPTOMS`.

**For the desk** (functions the server calls): `fp.film_facts(data, fid)` -> `{id, title, about, order, background_characters,
target_length_s, format {aspect, fps, target_length_s, bpm, meter, bar_s} (`film_format.of`), budget_usd (or null), over (dollars past it, or null), review_arrivals (since when, or null), scenes [sid in order], planned_s (each scene's planned length: its shot ranges, else its current takes' lengths, else its plan's runtime), spend {takes, costs
(entries naming its takes), outside (its takes' versions the ledger does not hold: `fp.off_ledger`), total, unpriced (no figure, or one that cannot be read)}, waiting (versions to pick), step ("step N/6 name"), step_key, finish, forked_from {film, title, gone} or null}`;
`fp.film_step(L, film)` (the step of `fp.next_work(L, film)`); `fp.readiness(L, film=None, scene=None, job=None)` -> `{"films": [{id, title, counts,
scenes: [{id, name, track, counts, needs, shots: [{shot, range_s, job, needs [{key, kind, label, exists, state,
own_job, note, optional[, notices]}], run {ready, unmet [sentence], notices [sentence]},
earliest, cautions [{key, label,
state}]}]}]}]}`, counts `{shots, ready, missing, cautions}`; a lock need (behaviour, voice, light, lens
lock) is `optional: true`: an absent one is listed last, note "none yet", never counted missing, never `earliest`;
`run` is `fp.send_facts`' own judgement (run_gate's too): `unmet` what
stops it, `notices` what is missing or changed; `fp.locks_for_job(L, job)` -> `[{id,
kind, owner, title, state, present}]`, `fp.lock_notices(L, job)`; `fp.take_route(data, job, take)` -> `[{key, label,
step, first, where, points_at}]`; `fp.same_failures(job)`, `fp.same_failure_notices_job(job)` (rejected versions since
the take's most recent approved version); `fp.asset_counts(data)`;
`fp.SYMPTOMS`, `fp.STILLS_ROUTES`, `fp.LIB_ROUTES`, `fp.LOCK_KINDS`, `fp.ASSET_STATES`, `fp.STEP_NAMES`.

Platform inbox: `python scripts/film_production/learnings.py [--file F] add --text T [--project P] [--source S]
[--by B] | list [--state S] [--json] | propose <PNNNN> --outcome covered|rule|app|trial|decline --text T | rule <PNNNN>
accept|decline [--words "<the director's>"] | close <PNNNN> --changed a.md,b.md --note T` (env
`FILM_PLATFORM_LEARNINGS` moves the file; a ruling is refused from a conversation on the desk).

**Symptoms** (`fp.SYMPTOMS`, in this order; agrees with the Fix ladder in `rules.md`):

| key | label | step | first place to look |
|---|---|---|---|
| identity | Face or costume drifts from the sheet | assets | The character's sheet, then the stills, then the prompt; set the sheet back to draft |
| place | The place is wrong or changes between shots | assets | The place's plate and lock |
| look | Light, lens or colour is off the look | assets | The place's light lock and the lens lock, then the plates |
| voice | The voice changes, the accent slips or speech is rushed | assets | The voice lock, then the line against the shot's seconds |
| acting | Acting reads false: cartoon emotion, a frozen listener, a repeated tic, a figure that slides or floats | shots | The performance lines of the prompt |
| staging | A figure is in the wrong spot, at the wrong size or facing the wrong way, or two swap places | assets | The blockout: position, scale and facing are keyed there. With no guide, the measured positions in the prompt |
| camera | The camera path, the framing or the cut frame is not the plan's | assets | The blockout's camera; the shot's plate owns its framing |
| missing | An event never appears, or one was invented | assets | The blockout: every event the audience must see is keyed there. With no guide, the beat line in the prompt |
| pacing | Shot order, a hold too long, a beat that lands wrong | storyboard | The plan or the beats, then the pre-vis |
| artefact | A sound setup that rendered badly: a glitch, burned-in text, extra limbs or people | shots | A new version with the same inputs, once; then name it in the prompt's exclusions |
| sound | Music or sound is wrong | cut | The sound laid under the cut, or the sound reference |
| other | Something else | shots | Say what in the note |

`fp.take_route` points staging, camera and missing at `rung:<sid>/blockout` (its current version, "no version yet"
when none) on the quick and full tracks, at `job:<jid>` (its prompt) on direct; pacing at the scene's plan and beats;
identity, place, look and voice at the cast, place and locks of the take's shots; acting and artefact at the prompt.

**What `fp affected` reports** (read-only facts, `{"item", "kind", "text", "cause"}`): `stale-take` (a version's
`made_with` (prompt, reference sha1 or role, chain panel, sha1 or seed, guide, the version it continues from, duration) differs from the compile now, or its shots were reordered, re-timed, added or taken out since);
`stale-package` (`fp.package_drift`: package.json against the whole compile bar `compiled`, `written_by`,
`generated_by`; unparsable; or missing while the take has v4 versions); `changed-file` (`fp verify`, naming its users); `length` (a take against its shots' span, over 0.5 s; a scene's ladder takes against the plan's
runtime; a sound or timed note past the scene; a film's scenes over its target length,
or under it once every scene has a plan); `older-than` (script made from another story than the one in use, beats from another script, plan from other beats: by the `sources` each version keeps, else by date; the prompt of a ladder
take before its plan; history takes are left out); `older-guide` (pre-vis or blockout made from another plan); `missing` (a shot, a library entry or a chain panel a take names);
`carried` (a take continues from a version that is not the one in use, or whose file changed or is gone);
`stale-report`; `stale-voice` (ledger-sound.md); `continuity` (two scenes of a film that clash in time of day,
wardrobe, props or injuries, with no reason given). Pictures made before what they show was changed are listed apart, as "worth a look". `fp still-right <p> <item>` (the director's) keeps an item as made from what is in use now.

**Who changed what**: `fp history <p> [--item KEY] [--limit N] [--json]` lists the changes, newest first, of the world or of
one item and what is inside it (KEY: an item key as above). `fp revert <p> <n> [--seen N]` puts back what change n
changed, as a new change that can itself be undone. An edit in place and a removed version come back with their words, from the copy
kept before them. It is refused, with the reason, when: that copy is gone (older than --bin-days, or from before copies were made); an edited file
was written over since outside the ledger, or its version is not the current one any more (it names the change to undo first);
it brought in a version,
a cost, a review report or a take that was run, or a prompt version or library entry a version was made with or a run may have
used (they stay on record); an entry, a verdict, a state or a current version was changed again since (a plain field goes
back whatever it holds now); the result would break a rule of the commands that holds now (`fp.ledger_problems`: every rule
is the function the command itself calls, so a new rule belongs in a `check_*` that both call); a registered file is gone
or differs. A `notice:` line says what does not come back: a sheet, plate or voice file that is gone, a voice run and its
cost. A version whose slot has another current one by now comes back beside it. It deletes no file.
`--seen`: the log's length when it was looked at; refused when it grew.

**Session notes** (`sessions.py`; desk.md, Session notes): `fp session <p> add --title T --file F`, `list [--json]`;
`candidates <nid> -` takes a draft of films and scenes in, its words with the command (the form:
`pipelines/film/routines/films-from-notes.md`), in place of those that still wait; `campaign <nid>` copies the campaign file into the world and names the copy to edit;
`propose <nid>` hands it in. The director's: `settle <nid> --accept c01,c02 --strike c03 [--added c01]` makes films and scenes and
leaves others out (`--added`: those that keep what the writer added, as a note); `write|strike <nid> --seen MARK` for the change that was shown; `remove <nid>`;
`mend --how back|leave` after a write of the campaign file that was cut short (without `--how`: settle what needs nobody).

**Backups** (`backups.py`; `backups/<world>/` beside `projects/`): every save that takes an entry out first copies the
ledger as it was to `removed/<when>_<change>/` (`removed.json` names the entry's files), with the files the command
deletes (`Ledger.save(deletes=...)`); no copy, no removal. `fp archive <p>` writes `archives/<world>_<when>.zip`; it is
refused while a run of the world is going, and no run or turn starts until it is done (`fp.archive_lock`); a `notice:`
line, and the zip's manifest, name each thing that is not in it. `fp open-archive <new world> <zip>` unpacks one as a new
world, never over a folder, and leaves nothing when the archive is damaged; `takes/runs/opened_from.json` then names the
unfetched paid requests that stay with the world that sent them.

**A conversation on the desk** (`FILM_DESK_PANEL` set, any value): exit 3, "that is the director's to do on the desk:
...", for `review`, `take approve|reject`, `scene cut take`, `cut use|remove` or `--verdict approved|rejected`, `adopt --verdict approved|rejected`,
`art amend` of a version the director kept, `job grade final`, `job add --grade final`, `job grade draft` of a final take
("making final take <jid> a draft"), every `gate` write, every `revert`, `archive`, `open-archive`, `session settle|write|strike|remove`, `project set --campaign-file`, `learn set --state`, `flag set --state addressed|ignored`, `report add --flags`,
a `cast|location|ref|lock state` to `locked` or of a thing that is locked; takes.py: `log judge`, `log cap`, `log add` with a verdict, `check --cap-usd` or `--uncapped`. Under it a version's
note is Claude's (`note_by: claude`).

**`fp sends`** (`fp.send_facts`): `{job, scene, target, route, grade, duration_s, prompt{path, v, kept,
registered_sha1, sha1_now, bytes, exists, matches_registered}, since{date, what}, files[{role, ref, path, bytes, exists,
registered_sha1, sha1_now, changed, changed_since[, says]}], package_drift, problems, notices, cannot_know}`. `prompt` is the file the
run sends (`as_sent`: its words as a take that continues from another sends them): the one a job.json written by hand names, with a notice when that is not the version in use. `problems` stop a
run (`run_gate`), and so does `package_drift` by hand; `notices` stop nothing. `since` is the last version, or the writing or mark
of the prompt in use when that is later: a reference, target, length or H3 setting (segments included) changed or
undone after it is the notice "the length changed since version 2".

A typed path is tried against the working directory, then the project folder. Exit codes: 0 ok, 1 refusal (a plain
sentence, a hint may follow), 2 ledger missing or corrupt, 3 refused on the desk panel. Plain UTF-8 text; no command touches the
GPU, the network, or money.
