# Ledger: schema, kinds, migrations

## Names by id: schema v6 (`film_production/v6`, since 2026-12-25)
A character or a place is named once, in `names`, and everything else says its id. Everything below is v5 as every tool reads it, with the names in it; only the file differs.
```json
{"schema": "film_production/v6",
 "names": {"c01": {"name": "Vera Quill", "first": "Tailor", "was": ["Tailor"]}, "p01": {"name": "the shop", "first": "the shop"}},
 "bible": {"cast": {"{{c01}}": {}}}}
```
- `c..` is a character, `p..` a place. An id is never given again. `first` never changes: what is compared or filed by a name (`fp affected`, a conversation) uses it, so another name puts nothing out of date. `was` holds the earlier names.
- **The mark** is `{{c01}}`, in the ledger and in the words of every idea, script, beats, plan and prompt. `|upper`, `|title`, `|first` say how the name was written there. A word that may be anyone ("a tailor") is no mark; nor is a name that is an ordinary word too where any word has a capital ("Will you come?"), nor one that a character and a place share.
- Before a rename, what was typed before the character was added is held by its id too; no word changes.
- `core/idents.py` is the one place that reads and writes marks. Read a ledger with `Ledger(...).load()`, a text with `files.text` or `idents.read`: never the file by itself. What is sent holds names; a mark that nobody has is refused.
- A checksum of a text is of its file, marks and all, so another name leaves it as it is. A version of a take keeps the names its prompt was sent with (`made_with.names`), and its prompt is shown in those. A prompt version whose file was rewritten with marks keeps `held_from`: `{sha1 before: {sha1, names, parts}}` (`parts`: the words before, where they held marks already), by which a request sent before finds it.
- A v5 world works as plain words until it is converted, once: by the desk when it starts, by `fp names <p> --convert`, or by its first rename. Every file that is rewritten is first copied to `backups/<p>/before_names/`. It waits while a run is going. One that was cut off is put back and done again at the next start.

## A film's format (since 2026-12-27)
Frame size (`aspect`), `fps`, `target_length_s` and the song's `bpm` and `meter` are the film's: `{"aspect", "fps", "target_length_s", "song": {"bpm", "meter"}}`.
The length of a bar follows from tempo and metre and is not stored on a film. `core/film_format.of(data, film)` is the one answer, `of_scene` for a scene.
The world's `format` is only what a new film starts with, and what a scene in no film has. The models (`route`) stay the world's; a run's own `aspect` goes before its film's.

## Schema v5 (`film_production/v5`, since 2026-12-21; v4 on 2026-12-20, v3 `stills` 2026-11-02, v2 2026-11-01)
The v3 core below, plus the v4 fields, plus the v5 fields after them.
```json
{
  "schema": "film_production/v5",
  "project": "night_ball", "title": "The Night Ball", "created": "...", "updated": "...",
  "format": {"aspect": "16:9", "fps": 24, "target_length_s": 40, "bpm": 180, "meter": "3/4", "bar_s": 1.0},
  "route": {"video": "seedance-2.5", "platform": "fal", "stills": "krea2", "previs": "blender-clay"},
  "bible": {"story": "story.md", "canon": "canon.md", "style_recipe": "...",
            "lessons": ["pipelines/film/references/lessons.md"], "cast": {"Ada": {"guises": [{"id": "g01", "picture": "r005"}], "voice": "...", "height": "6'8\"",
            "colour": "red", "lora": "..."}}, "locations": {"gold ballroom": {"guises": [{"id": "g01", "picture": "r007"}]}}},
  "scenes": [
    {"id": "s01", "name": "...", "order": 1, "purpose": "This scene exists so that ...", "track": "full",
     "plan": {"current": "v1", "versions": [
        {"v": "v1", "path": "scenes/s01/plan_v001.md", "note": "...", "date": "...", "verdict": "approved",
         "sha1": "...", "bytes": 0, "track": "full", "read": true}]},
     "beats_seq": 2, "artifacts": {"beats": {"current": "v1", "versions": [{..., "rows": [{"id": "b01", "text": "..."}, {"id": "b02", "text": "...", "added": true, "why": "..."}]}]}, "stills": {...}, "previs": {...},
                   "blockout": {...}, "refs": {...}, "legacy_boards": {...}},
     "shots": [
        {"id": "s01_sh010", "range_s": [0, 4], "beats": ["b01", "b02"], "size": "wide", "lens": 35, "height": "eye 1.5m",
         "move": "HOLD", "intent": "neutral", "cut_out": "as he plants a boot: hard cut", "beat": null, "angle": null,
         "location": null, "cast": [], "made_by": {"cast": "hand|ai"}, "why": null, "staging": null, "action": null, "want": null, "turn": null, "reaction": null, "pause": null, "windup": null, "impact": null, "details": null, "keyframe_candidate": false,
         "from_clip": {"clip": "r022", "from": 3.25, "to": 4.09},  # only on a shot made from a video: its stretch there
         "artifacts": {"board": {"current": null, "versions": []}, "paint": {"current": null, "versions": []}},
         "status": "new"}],
     "jobs": [
        {"id": "j01", "shots": ["s01_sh010", "s01_sh020"], "route": "fal-seedance", "duration_s": 12,
         "clip": {"path": "jobs/j01/guide_v001_job01.mp4", "blockout": "v1", "sha1": "...", "bytes": 0},
         "inputs": {"video": "jobs/j01/guide_v001_job01.mp4", "images": 6, "audio": 1},
         "prompt": {"current": "v1", "versions": [...]},
         "takes": [{"n": 1, "path": "jobs/j01/take_1.mp4", "usd": 5.11, "date": "...", "request_id": "01a1...",
                    "verdict": "pending", "sha1": "...", "bytes": 0,
                    "notes": [{"text": "runner fal-seedance, request 01a1...; usd $5.11 is the runner's price estimate; prompt lint: pass",
                               "by": "claude", "date": "..."}]}]}],
     "notes": [{"text": "...", "by": "claude", "date": "..."}],
     "status": "plan"}
  ],
  "costs": [{"date": "...", "usd": 5.65, "what": "...", "route": "fal-seedance", "job": "s00_throw_v006"}],
  "gates": {"method_proof": {"state": "passed", "evidence": "...", "date": "..."}},
  "log": [{"date": "...", "event": "...", "n": 41, "by": "claude|director|gemini", "changes": [...], "reverts": 38}]
}
```
`made_by`, on a scene, shot, take, cast member, place and prop: who made each property, the director by hand (`hand`) or a model
(`ai`); written by the save itself, read through `core/model.py` (an older entry is told from `log`; the shots' old `who_by` is
read as it). A scene also holds `value`, `driver`, `tone` and `blocking`. A prompt version holds `brief`: `{part: mark}` of what it
was written from, so that what changed since is known by name.
`log`: the events of one save share `n` (its number) and `by` (a desk turn or a Claude Code session's command: claude;
a press on the desk or a command typed by hand: director). The first of them holds `changes`, what the save changed:
`{"path": ["scenes", "s01", "name"], "before": "...", "after": "..."}`, a missing side meaning there was nothing; the shapes
are in `changes.py`. `reverts`: the change this one put back. Entries from before 2026-12-22 and migration entries have
only `date` and `event`. Derived values (`updated`, a scene's and a shot's `status`, `bar_s`) and counters are not recorded.
A slot's `removed_max` is the highest version number an undo or a removal took away: it is never given again. The top-level
`removed_max` keeps the highest number of each slot, and of each scene's sounds and lines, whose scene, shot or take is gone
(`{"j2/prompt": 1, "s02/audio_seq": 3}`): when the id is used again its numbers go on from there.

v4 adds, at project level (v5 moves `story` and `script` into the film; `song` stays here):
```json
"artifacts": {"song": {"current": "v1", "versions": [...]}},
"library": [{"id": "r001", "path": "refs/fury_front.png", "kind": "image|video|audio|model|text", "tags": ["character"],
             "about": "...", "cast": ["Fury"], "locations": [], "scenes": ["s01"], "sha1": "...", "bytes": 0, "date": "...",
             "route": "krea2|nano-banana-3-plan|nano-banana-3|seedream-5.5|blender|elevenlabs|by-hand|other", "surface": "Gemini app", "prompt": "...",
             "uses": 3, "state": "draft|tested|locked", "state_log": [...],
             "frame": {"clip": "r022", "t": 3.67, "shot": "s01_sh010"}}],  # only on a frame of the clip a shot came from; t: seconds of the clip. The shot has it while it comes from that stretch of that clip (ledger.md)
"learnings": [{"id": "L001", "text": "...", "source": "...", "by": "claude|director", "state": "open|kept|dropped",
               "date": "...", "note": "", "platform": "P0001 or null"}],
"flags": [{"id": "F001", "item": "take:j1/1", "text": "...", "cause": "...", "by": "claude|director|gemini|platform",
           "state": "open|addressed|task|ignored", "date": "...", "note": "",
           "report": "R001", "kind": "departure|cast|place|sound|defect", "t": 2.1, "t_end": 3.0}],  # these four only on a
           # fact a review lists: t and t_end are seconds of the reviewed file, null for a picture's; "without": the
           # sheets and plates it leans on that the reviewer did not confirm opening, only where there are any
"reports": [{"id": "R001", "item": "take:j1/1", "by": "gemini|claude", "model": "... or null", "path": "reviews/...md",
             "sha1": "...", "of": "<the reviewed file>", "of_sha1": "...", "date": "...",
             "answer": "flags|none|text", "left": 0,  # only where facts were asked for as fields; left: lines that did not fit
             "brief": "arc|describe|style|layout",  # only on a story read, a description or a clip read as a 3D set: those are not the facts a review gives
             "unread": ["the sheet of Ana"]}]  # what the reviewer did not confirm opening, only where there is any
```
per scene `"motion": {"mode": "none|context|chain", "note": ""}` and `track` may be `direct`; per take (`jobs`):
```json
"target": "seedance|happywan|magi|h3|null", "quality": "a paid model's (core/<model>.py `qualities`); absent: its `quality`", "grade": "draft|final",
"waiver": {"words": "<the director's>", "date": "...", "unmet": ["refs"]} or null,
"refs": [{"ref": "r001", "role": "character|location|look|prop|framing|first|last|anchor|panel|guide|voice|music|sound",
          "at_s": null}],
"seats": [{"of": "cast:Ann", "at": 0}],  # only when there are any: whose picture left the row, and where in the row of refs and seats the next one goes; at null: at the end, because another who shares the picture keeps it there
"without": ["cast:Ann"],  # only when there are any: the pictures left out by hand (cast:, location:, prop:, style: or frame:), not put back by themselves. On a rehearsal style:rNNN is also a picture of its take that shows nobody
"h3": {"mode": "t2v|i2v|fl2v|ref2v", "width": 1280, "height": 720, "final": false, "continuity": "none|context|chain",
       "context_from": "j1/2 or null", "segments": [{"panel": "r004", "seed": 7}], "frames_per_segment": 209,
       "steps": 20} or null
```
(`waiver` is kept from older ledgers as it stands and stops nothing); and per version (`takes`) `grade`, `target` (a paid version's as its run was sent, else the take's when registered) and `made_with`: for a
local version the snapshot of `jobs/<jid>/package.json` at registration, for a paid one the prompt, files and length its run
sent, `{"package_sha1", "prompt": {"v", "sha1"}, "refs": [{"id", "sha1", "role"}], "guide_sha1", "duration_s",
"segments": [{"panel", "sha1", "seed"}], "compiled", "shots": [{"id", "length_s"}], "carries": {"take", "sha1"} (the version it continues from), "again": {"part", "from"} (that part alone was made, the others are version `from`'s)}` (its shots in the order they lie in
the file; `length_s` null where a shot had no time; a version without `shots` is laid by its take's until they change: the save that changes them keeps them as they were in the version's `filmed`), a paid one with `"resolution"`, `"draft"` and `"sent": "job"` (a
job.json the platform wrote) or `"hand"`, or `null` when that is not known (a note on the version says so); a version promoted with its take also holds `promoted: {"from": "draft", "date", "by",
"waiver"}`. A version note written from the desk panel has `note_by: "claude"`. A text version written in a turn that looked things up online has `looked_up: [{"question", "by", "sources": [{"title", "url"}]}]` (at most six questions; an edit in place adds to them). A version of a take made before v4 has no
`made_with` key. Ids `rNNN`, `LNNN`, `FNNN`, `RNNN` are never reused (`library_seq`, `learnings_seq`,
`flags_seq`, `reports_seq`). A missing `grade` reads as `final`. Platform learnings (`PNNNN`) are not in the ledger:
they live in `pipelines/film-platform/learnings.jsonl`, append-only, written by `scripts/film_production/learnings.py`.

v5 adds, at world level:
```json
"films": [{"id": "f01", "title": "...", "about": "", "order": 1, "aspect": "16:9", "fps": 24, "target_length_s": 40,
           "song": {"bpm": 180, "meter": "3/4"},
           "artifacts": {"story": {"current": "v1", "versions": [...]}, "script": {...}},
           "finish": {"state": "passed|failed|pending", "date": "...", "evidence": "..."} or null, "created": "..."}],
"films_seq": 1,
"styles": [{"id": "ST001", "title": "...", "note": "where it comes from", "words": "...", "refs": ["r005"], "by": "...", "date": "..."}],  # art styles;
             # "style": "ST001" on the world, a film or a wanted picture says which is in use ("none" on the last two: no style)
"locks": [{"id": "K001", "kind": "lens|light|voice|behaviour|other", "owner": "Fury" or null, "title": "...",
           "text": "<the exact words>", "state": "draft|tested|locked", "state_log": [...],
           "history": [{"text": "<an earlier text>", "by": "claude|director", "date": "..."}],
           "by": "claude|director", "date": "..."}],
"locks_seq": 1
```
per scene `"film": "f01"` (a scene is in exactly one film; one with `film` null is shown with the world as "scenes in
no film"; one naming a film the world does not hold, or a film without a title or its `story` and `script` slots,
makes the ledger corrupt, exit 2); per cast member, place, prop and library entry the optional `state` (absent reads as `draft`) and
`state_log: [{"state", "by": "claude|director", "date", "evidence", "note"}]`; a library entry that is ordered stands
there from the start with what it sends, as a run does, and its tries are `takes: [{"n", "path", "sha1", "bytes", "date", "made_with", "label", "verdict"}]` (no key while there is none; `takes_seq`, a number is never given again; `verdict: "rejected"`: taken away from the ones to choose from; a file in `refs/candidates/` or `refs/`; no `date`: from before 2026-12-28). `take` is the number of the one in use: its file, its mark and what made it stand on the version alone. The director's own file is the entry's own `path`, `sha1` and `bytes`; with neither the picture is still to be made (`core/shelf.py`; a ledger from before, with `wanted`, `candidates` and a copy of the chosen one, is read into this shape and written at the next save; `pictures_from` is the last change written the old way). A version's `made_with` (written by `still_run.py`, or by `fp ref fill` on a picture `fp ref prepare` laid out: then `by: "hand"`, `route`, `prompt`, `references` and `prepared`, the date, and no recipe; by `picture_send.py`: `by: "sent"`, `route`, `model`, `prompt` as sent and `plain` as written, `references`, `size`, `width`, `height`, `usd`, `request_id`, and its cost is an entry of `costs` with the same `request_id` and `picture`, or `plan: true` with no `size`, `usd` and `request_id` when it was made on a plan; by the run on this PC: `route`, the whole `recipe` as sent with its prompt and seed, `prompt` as written, `look: {id, title, source, of}`, `references`, `graph`: whether the file carries its ComfyUI graph). The entry may hold `sent_as: {size, aspect}` (what the director chose for a model it is sent to), `prompt_fields` (a Krea 2 prompt as its nine fields, `krea_prompt.FIELDS`, the empty ones left out; they count only while they join to `prompt`, and go when the prompt is set as one text), `fills` (`cast:NAME`, `location:NAME` or `prop:NAME`: what fills the entry also becomes that sheet or plate, when it has none; `shot:ID`: the shot's own picture, when it has none or a rough still then, or when the press on that shot itself made it, which is written nowhere; it goes when the shot goes, and `words` is the mark of its prompt while that is the one written from the shot), `made_with.look.rough` (the whole size of the look, on a picture made as a rough still; the shot's `board` version has `rough: true`), `made_with.start: {of, path, denoise, steps}` on a version that started from version `of`, `parent: {of, path, change, sheet_of}` (the library picture a new look starts from, and the cast member whose sheet it was; `made_with.edit: {of, path}` when this PC made it) and `like` (`of`: the picture it was asked for after, with a copy of its `recipe` and `look` when recorded); the world's `looks: [{"id": "LK001", "title", "recipe", "source", "by", "date"}]` (`looks_seq`, never reused; `recipe` is `comfyui_recipe/v1` with an empty positive prompt and no seed, a LoRA row may hold `trigger`, the words that go first in the prompt; absent reads as none) and `look`, the id of the one chosen for the world, a film or a wanted entry (first of entry, `like`, film, world; absent: the Krea guide's settings); a cast member's `sheet` and a place's `plate` are optional: with none the picture is wanted, and a place then has its `about`; `sheet_sha1` and `plate_sha1` beside them are the contents when the picture was set, which a review on arrival holds the file to; a cast member, place or library entry from a real game or world has `"real": "<its name>"` and `"real_refs": ["r004"]` (library pictures of it); per version of a take the optional `symptoms: ["identity", ...]`
(`fp.SYMPTOMS` keys), held only while the version is rejected (a later verdict replaces or clears them). A film's `target_length_s` null means that none is set. A cut's `finished` is the director's word on it (`gates` keeps the
world's, e.g. `method_proof`). Ids `fNN` and `KNNN` are never reused (`films_seq`, `locks_seq`). `removed_films` (absent until a film is removed): `[{id, title, date, ids, jobs: [{id, takes: [{n, usd, path, request_id}]}]}]`, the ids it held and what its versions cost; Undo takes its row out. `removed` (absent until something is) is the same list for a scene, shot, take or version, each row also with its `kind` and `film`; what its versions cost counts in that film's spend. A take's `takes_seq`: the highest version number it had when one was removed. `fp init` writes one
film `f01` titled as the project, with the same format.

The world may hold `bin_days`: how many days what was removed or edited over is kept in the backups, 0 for good; absent reads as 30, and a value
that cannot be read empties nothing. `bin_since`: when that was last changed; what was kept before then gets the whole new time from there on
(both added with no schema bump).
The world may hold `campaign_file` (a whole path outside the platform; absent reads as none) and `sessions`, each `{id: "n001", title, path, sha1, bytes, date, by, candidates, campaign}`; absent reads as none (added with no schema bump). A candidate: `{id: "c01", is: "film|scene", title, about, why, strong, said, added, state: "waiting|accepted|struck", made, of | film}`; `said` holds only what the notes say, `added` what the writer put beside it. A campaign change: `{id: "001", from, was: {path, sha1, bytes}, new: {path, sha1, bytes}, date, struck, written: {at, sha1}}`; `new` has no `sha1` until it is handed in. While the campaign file is written, and after a write that was cut short, the ledger holds `campaign_open`: `{n, from, old, new, kept, back}`. Ids are never reused (`sessions_seq`). The whole form is at the top of `sessions.py`.
A scene may hold `continuity`: `{"time": "dusk", "time_why": "", "new_day": true, "scene_props": "...", "scene_props_why": "...", "cast": {"Fury": {"wardrobe": "...", "wardrobe_why": "...", "props": "...", "props_why", "injuries", "injuries_why"}}}`, every key optional, at most 200 characters each, the names from the cast (added with no schema bump; `continuity.py`).

The world (top level) and each film may hold `background`: free text, at most 12000 characters; absent reads as empty (added with no schema bump).

The world may hold `models`: `{"<step>": "fable|opus|sonnet|haiku|gemini"}`, who answers a conversation about that step first; a step not named has Claude with the account's default. The desk skips an entry the command would refuse (added with no schema bump).

Each film may hold `review_arrivals`: `{"on_since", "go"}` while its review on arrival is on, absent when off (added with no schema bump). It counts only while `go` names a file in `projects/.film_desk_turns/arrivals/` that was made for this very folder (a copy of the folder is another) and the save that wrote it is the director's in `log` (`arrivals.py`). What the desk tried is in `takes/runs/arrivals.json`. A library entry's `sha1` is the contents when its file was named (or when a film's switch went on, for one without): a review on arrival sends a picture only while they match.

## Looks (`guises`, since 2026-12-27, no schema bump)
A character and a place are made of looks (`core/guises.py`; the stored word is `guise`, because `looks` holds the recipes). `guises: [{"id": "g01", "name", "about", "picture": "r005", "drawn_from"}]`, ids never reused (`guises_seq`). The first look is always `g01`: the thing as it is described, there without being stored, never removed. `picture` is the library id of the picture in use, the one pointer there is: no path stands on a character or a place. `drawn_from` is a mark of the description that picture was made for.
A scene says where it happens and which look each one in it has: `scenes[].location` (a place, or null; a shot's own `location` stands only where it is another place) and `scenes[].guises` (`{"cast": {"Vera": "g02"}, "locations": {...}}`; the first look is not written). A library entry's `guises`, in the same shape, says which look of each one a picture shows. A run sends, and the brief, the reviewer and the standing read, the picture and words of the look the scene names; a look with no picture sends none.

A prop is a third kind beside them, with the same fields as a place: `bible.props` (`{"{{o01}}": {"about": "...", "guises": [...]}}`), ids `oNN` in `names`, `props` on a shot and on a library entry (written only when there are any), `props` in a scene's and a library entry's `guises`. A creature is a cast member; a vehicle is a prop. What somebody carries in one scene stays words, in `continuity`.
A ledger from before held a path in `sheet` (a character) or `plate` (a place), with `sheet_sha1`/`plate_sha1` and `drawn_from` beside it. Loading brings it into this shape in memory (`guises.migrate`), and the first save writes it: a file the library does not have gets an entry of its own. A `sheet` or `plate` that is written by hand is read the same way. Undo of a change from before works: what it changed is laid back out first (`guises.unfold`). A place that all of a scene's shots named becomes the scene's, and a picture that `continuity.cast.<name>.picture` named for a scene becomes a look of that person which the scene names. `guises_from` is the last change made in the old shape (0 in a world that began in this one): undoing one of those finds things where they stood then.

A film's `song` holds, beside its tempo and metre, `{path, label, sha1, bytes, seconds (null: not known), date}` once there is a file of it: its finished song (`film_format.song_file`), played under every scene that has no `song` sound of its own (added with no schema bump). Each film may hold `budget_usd`: dollars above 0, or null; absent reads as none (added with no schema bump). A variant holds `forked_from: {"film": "f01", "title": "...", "films": ["f01"]}` (the parent, its title then; the films it comes from, the nearest first, absent in one made before they were kept), its scenes `forked_from: {"film": "f02", "scenes": ["s03", "s01"]}` (the variant it was copied for; the scenes it comes from, the nearest first; added with no schema bump). How long runs took is not in the ledger: `takes/runs/times.jsonl`, one JSON line per run (`{kind, runner, run, item, size, seconds, at}`).

Spoken lines, which are rows that the script and the prompts name by a mark (`said`, `lines`, `typed` on a script version, `lines_gone` on a scene), their recordings (`clip`, `cut_from`), cast voices, a voice sound's `made_from` and the song brief: `ledger-sound.md`.

A `story`, `script` or `song` version may hold `edited` (when its file was last edited in place, `fp art ... amend`) and
`edited_by` (`claude|director`); `sources` holds what it was made from ({"script": {"v", "sha1"}}; a shot's picture {"shot": mark}), kept by every save (`core/sources.py`); the out-of-date checks compare it, and use the later of `date` and `edited` for a version without it. A look has `drawn_from`, a mark of the description its picture was made for; a scene has `left_apart`, what the director left beside its plan. Removing versions
(`fp art ... remove`) drops their entries and keeps their numbers in `removed_max`, as above (`edited` and `edited_by` were added with no
schema bump).

Each film holds its `cuts`, the id of the one in use (`cut`) and `cuts_seq` (`core/cuts.py`; what plays of it and when is `core/cut.py`'s answer, read there, never here):

```
"cut": "cut1", "cuts_seq": 1,
"cuts": [{"id": "cut1", "name": "", "note": "", "date", "by", "finished": null or {"state": "passed", ...},
          "pieces": [{"id": "pc1", "scene": "s01", "shot": "s01_sh010", "take": "j01/2" or null, "takes": ["j01/1", "j01/2"],
                      "trims": {"j01/2": {"in_s", "out_s", "lead_s", "tail_s"}}, "mix": {"mute", "gain_db", "fade_in_s", "fade_out_s"}}],
          "left_out": [{...a piece, "after": "pc1" or null}], "arranged": ["s01"], "pieces_seq": 3,
          "sounds": [{"id": "s01/a01", "kind": "song|voice|sfx", "path", "label", "at_s", "in_s", "gain_db", "mute", "sha1", "bytes", "date",
                      "piece": "pc1", "held": {"piece", "at_s"}}],
          "gone": [{...a piece, "after"}], "away": [{"id": "s02", "went": false, "arranged": false, "pieces", "left_out", "gone", "sounds"}]}]
```
A piece is one shot and the version that plays for it, in the order they play; a shot and a version may be in several. `scene` is the stretch of the film it lies in.
`takes` are those the director used for it, the last one used at the end; `take` is worked out from them at every save: the last that is still there and not set aside.
`mix` holds what is not as its version has it of the shot's own sound, whichever version plays; a laid sound, and the film's `song`, hold the same keys and `trim_end_s` (seconds left out at its end) beside their own (`core/mix.py`). A fade runs over the start, or the end, of what is heard.
`trims`, by version: `in_s` and `out_s` (both, or no trim: as planned) are where it starts and ends in that version's file, `lead_s` and `tail_s` how long its own sound is heard
before and after it. Every shot has a piece in every cut, or is in `left_out` with what it had and the piece it stood behind; every
save sees to it. `left_out` also holds the pick of a take that names no shots (`shot` null). `arranged` names the scenes whose order is the director's; the others
follow their plan, and so does a piece marked `loose` in an arranged one: nobody placed it yet. `gone` keeps the pieces of removed shots and `away` a removed or moved scene's
part, so that Undo and a move back bring them back in every cut (`went`: the scene took this cut's part along to another film; `stood`, on a piece in `gone`: those it stood behind that went too, the last one first). A sound with a `piece` starts `at_s` after that piece does and goes with it; without one `at_s` is on its scene's clock. `held`: the piece it
lay under before that one was left out. `step`, in a world from before: the place under a piece that a sound finds when the cut is next changed by hand.
What a cut lists by scene (`sounds`, `left_out`, `arranged`) stands in the order of the scenes' ids. `in_s` of a sound: the seconds skipped at its file's head. Written by `fp scene cut`, `fp cut`, `fp audio` and `fp take`, checked by `fp verify`.
A scene in no film holds one cut of its own, `cut`. Before 2026-12-27 a scene held `cut_order`, `cut_off` and `audio`, a version `trim`, a film `finish`; `cuts.migrate` takes them in at every load.

A shot's `want`, `turn`, `reaction` and
`pause` are how it is played. A take may hold `rehearses`: the id of the take it rehearses; such a take never carries a shot
(`core/rehearsals.py`). All added 2026-12-25 with no schema bump. A shot's `windup`, `impact` and `details` and a scene's `light`, `sound` and
`details` are the direction every model's prompt is written from (`targets.directed_row`). Added 2027-01-01 with no schema bump.

A slot's `current` names the version in use: the newest as it is registered, or the one the director went back to.
A text's or picture's `verdict` is a mark: `approved` means kept (several may be), anything else no mark. `rejected` and
`superseded` come from older ledgers and are history; they refuse nothing. A version's `verdict` is `pending | used |
rejected`: `used` once a cut plays it or did; a rejected one plays in no cut; whether it plays now is what the pieces say. The commands and the pages say `approved` for a version the cut in use holds and `superseded` for one it held before. `retired` is history: set by `fp art ... retire vN --note`, the previous mark kept in
`retired_from`, still verified; retiring the version in use hands `current` to the newest one left, or to none. `use` on a
retired version brings it back. `notes[].t` is the time in seconds inside the artifact; the frame
is `round(t x fps)`, derived, not stored. A shot's note that says what it is for has `id` ("n1"; the shot's `notes_seq` counts, no number is given twice),
`for` (`blockout | prompt | story`), `t` in seconds into the shot, `on` (the blockout version it was written over) and `done`, absent while it is open.

## Beats (`rows`, since 2026-12-27, no schema bump)
Pure functions: `scripts/film_production/core/rows.py`.

- **A beat is a row** of a version of the scene's beats list: `id` (`bNN`, never given twice in the scene: `beats_seq`), `text` (what it says, with every tag but the next), `added` and `why` (the draft's `[added: why]`). The scene's beats are the rows of `current`; an older version keeps its own.
- **A shot names its beats by id.** The number anybody sees, types or reads in a file is the row's place in the list in use, computed. An id that is not in that list stays on the shot and is not shown, so a beat that comes back is shown again. `null`: nobody said. A number as text (`"7"`) stands only where there is no such row; it becomes the id when a list with that beat comes into use.
- **A text is read into rows once,** when its version is registered. A press on a beat says whose each one is (`fp art <p> <sid> beats add FILE --rows b01,-,b02`, `-` for a new one); in any other text a beat that says the same as before, or stands or reads much like it, keeps its id. The file is the print: changing it by hand changes no beat, register a new version.
- **Undo** puts the list in use or a shot's beats back only from what the change left them at, and is refused, naming the later change, when that was changed since or a shot was given a beat that would go.

## The shot plan (`read`, `rows`, `beside_plan`, since 2026-12-27, no schema bump)
The scene's shots are the only home of what the plan says of them; `core/kinds.py` `PLANNED` names the fields. Pure functions: `core/rows.py`, `core/plan.py`.

- **A plan text is read into the scene's rows once,** when it is registered or adopted: its shots, matched by id, and the scene's value, driver, tone and blocking (its purpose where the scene has none). A model's text leaves what the director set by hand. `read` on the version: true, or false for a text that fails its check, which then says nothing of the shots.
- **`beside_plan`** on a shot: it is not in the plan in use. The value is the version it was added beside or left from (`v0`: none was before). It keeps its takes, versions and cut pieces.
- **A version that is not in use keeps its rows:** `rows: {"beats": "v2", "scene": {...}, "shots": {"sh010": {fields, cast, location, made_by}}}`. The one in use has none: they are the shots. Going back puts the kept ones on the shots, those set by hand too, after what is there now was kept on the version left; a shot the older version does not have stays, `beside_plan`.
- **The file is a print.** It stays as it was registered; what a tool, a page or `fp plan <p> <sid> print [vN] [--to FILE]` reads is that text with every value the rows say otherwise put in (`fp.plan_words`), letter for letter the file where they agree. `beats_check.words` gives it for the path of a registered plan, so the check, the pre-vis and the blockout never read something the shots do not say.
- **Undo** of a plan is refused, naming the later change, when a plan came into use since, a shot came or went, or a field it wrote was written since; of a planned field, when it was written since or a plan came into use since. The times of one scene are one field.

## Kinds
| Scope | Kinds | What a version is |
|---|---|---|
| film | `story`, `script` | one markdown file each (`fp art <p> film:f01 story add story.md`; `project story` means `--film F` or the only film); not rungs, never held; `bible.story` stays as it was |
| project | `song` | one markdown file (`fp art <p> project song add song.md`); the world's, not a rung |
| scene | `beats` | one markdown file (the purpose card + beats list); a folder is refused |
| scene | `plan` | the Director's Plan file (a folder is refused); its `Track:` line is recorded on the version; when it comes into use the scene's track follows it, and `beats_check` and the quick limits are read as notices |
| scene | `stills` | a folder, `stills/<sid>/vNNN` (a file is refused): the shot stills/boards `<shot id>_*.png` (at least one), an optional `CONTACT_*.jpg`, an optional `SHOTLIST.md`, flat. Any other file or a subfolder is refused with its name, so the version holds only the pictures. Rendered with `render_recipes.py --out stills/<sid>/vNNN`, iterated with the director one note at a time; the location look is decided here |
| scene | `previs` | a blender-previs version folder; one holding `match_frame.json` (the set was built from a location still) records `inputs: {"reference_image": <its "image_resolved", stored like every ledger path: project-relative inside the project folder, absolute outside>}` on the version, shown as `ref: <path>` under the kind in `fp status` and in the scene's section of production.md for the current version (`fp art add` and `fp adopt` alike). A `match_frame.json` that does not parse, or names no `image_resolved`, is refused with that reason; a folder without one registers as before |
| scene | `blockout` | the version's `guide_vNNN.mp4`; a folder is refused (files land beside the guide later) |
| scene | `refs` | a refs folder (or one file) |
| shot | `board`, `paint` | a still per shot; `paint` = a painted blockout frame (kept for history: painted frames are not a Seedance input since 2026-11-04, plates are). Not rungs |
| job | `prompt` | `prompt.txt` |
| scene (history) | `legacy_boards` | the retired v1 scene rung `boards`: listed under History, never on the ladder, still verified |

## Migrations
Every older ledger is migrated in memory on every load, chained (v1 -> v2 -> v3 -> v4 -> v5 in one load). Read-only
commands (`status`, `next`, `verify`, `board`, `handoff`, `affected`, `ready`, `package`, the `list` ops) never write
it; the first write saves it as v5 and logs one line per step. Versions, verdicts, notes, videos, costs, log and paths
never change.
- **Beats as rows** (2026-12-27, no schema word of its own): each beats version without `rows` is read from its file (one that cannot be read is
  tried again at the next load), a shot's `"1-2"` becomes the ids of these beats, `out`, `came` and `swapped` go (`core/rows.migrate`). Log:
  `migrate: the beats of 3 scenes are rows with ids of their own, and their shots name them by these`.
- **The plan's rows** (2026-12-27, no schema word of its own, after the beats): each plan version without `read` is read from its file; older ones get
  `rows`. For the one in use the shots win: only a field that is blank on a shot and that nobody cleared is filled. `left_apart` goes
  (`core/rows.migrate_plans`). Log: `migrate: the shots of 2 scenes are what the plan says of them`.
- **A film's format** (2026-12-27, no schema word of its own yet): each film without `aspect` gets the world's frame size, fps, length
  (where it had none), tempo and metre (`core/film_format.migrate`). Log: `migrate: frame size, frames per second, length, tempo and metre
  are now each film's own, as the world had them: f01`. `fp revert` tells by that line which changes are from before.
- **v5 -> v6** is no migration on load: `fp names <p> --convert` does it once ("Names by id", above).
- **v4 -> v5**: one film `f01` titled as the project (`order` 1, `target_length_s` the format's, `about` ""), holding
  every scene (`film: f01`); the project's `story` and `script` slots move into it (`song` stays); a world
  `gates.finish` becomes its `finish`; `films_seq` 1, `locks []`. Log: `migrate film_production/v4 ->
  film_production/v5: one film f01 "<title>" holding N scene(s), the story and script[ and the finish gate]; locks`.
- **v3 -> v4**: empty `story`/`script` slots, `library`, `learnings`, `flags`, `reports`; `motion none` on each scene;
  each take `grade final` (it keeps its place on the ladder), `target` from the route (`h3` when it names h3, `seedance`
  when it names seedance, else null), `waiver null`, `refs []`, `h3 null`; each version the take's `grade` and `target`.
  Log: `migrate film_production/v3 -> film_production/v4: ...`.
- **v2 -> v3**: an empty `stills` slot on every scene; the derived `status` of a scene approved through blockout now
  stops at `plan` until its stills are approved.
- **v1 -> v2**: the scene artifact `boards` becomes `legacy_boards` (dropped when empty); empty `beats` and `blockout`
  slots and `track: null` on every scene.
