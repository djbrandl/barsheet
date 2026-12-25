# Plan format — the contract `beats_check.py` reads

Two files per scene, both in `projects/<p>/scenes/<sid>/`, each a registered ledger version that is never edited:
- `beats_vNNN.md` (stage 1): the header without `Track:`, `## Structure` and `## Beats`. Checked with `--beats-only`.
- `plan_vNNN.md` (stage 2): a separate file that copies the header, `## Structure` and `## Beats` verbatim, then
  adds `Track:`, `## Shots`, `## Floor plan`, `## Runtime`, `## Shot notes` and `## Ledger and checks`. Because the beats
  travel inside it, the check runs on the plan file alone. Changing a beat means a new beats version,
  then a new plan version.

Section headings are exactly these (case-insensitive, two `#`). A full valid plan file: `example-tavern.md`.

```
python scripts/film_production/beats_check.py plan_vNNN.md --against beats_vNNN.md   # stage 2: everything below
python scripts/film_production/beats_check.py --beats-only beats_vNNN.md              # stage 1: header, Structure, Beats only
```
`--against <beats_vNNN.md>` (optional, normal for stage 2) also compares the plan's `## Beats` list with that
file's: same count, same numbers, same text after whitespace is normalised. It fails naming the first differing beat
(`beat 7 differs from the beats file: plan has ..., the file has ...`), or the first extra beat when the counts differ.
Without the flag the check cannot know the copy is faithful.
Exit 0 pass, 1 plan problems (one `FAIL` line each), 2 file unreadable. On a pass it prints shots, beats, total seconds,
seconds per beat, any `WARN`, and the cut list (`id start end dur`, cumulative seconds) that blender-previs and
blender-blockout read.

## Header (before the first `##`)
```
SCENE <n> — <name> | clip <N> s | <song section(s)> @ <BPM> BPM (bar = <x> s) | intensity: <low|rising|peak|release>
Location: <name>[, <name>...]
Track: quick | full | direct
Purpose: This scene exists so that the audience <...>.
Conceit (<key>): <sentence> | Test: <sentence>
Value: <opening> (<+/->) -> <closing> (<+/->) | Driver: <who> wants <what> | Tone: <...> | Type: <drama|comedy|breath|performance>
Blocking: <screen sides, depth planes, heights, eyelines; "never swap sides">
```
- `Location:` is required (in `beats_vNNN.md` too, since the plan copies the header; `Locations:` reads the same): the places the scene plays in, comma-separated,
  so no comma inside a name; the same name twice counts once. It is what the quick-track one-location rule reads.
- `Track:` is required in `plan_vNNN.md` and absent from `beats_vNNN.md`; it is the scene's track while the plan is in use. `full` = plan -> director's pre-vis (stills + animatic) -> blockout. `quick` = plan -> blockout
  directly, allowed only when the scene is at most 15 s, at most 4 shots, one location, and the director chooses it. The
  check enforces the seconds, shot and one-location limits. `direct` = plan -> references -> prompt, with no stills,
  pre-vis or blockout; the check skips only the floor plan for it (the staging the pre-vis and blockout build from).
- `Conceit (<key>):` is optional (director 2026-11-08). `<key>` is one word (`dance`); the line must carry `| Test:`. When
  present: beats may carry `[<key>: <text>]` tags (non-empty); every `## Structure` line whose function is `development`
  must contain at least one tagged beat, or opt out with `<key>: none (<why>)` anywhere on that line; and every shot whose
  `beats` include a tagged beat must carry a `[<key>: ...]` tag in its `intent` cell. Tags in the beats without a Conceit
  line are refused. The tag is what the blockout, the sheet, the prompt lint and the review site read downstream.
- `clip <N> s` is optional, but when present it must equal the sum of the `dur` cells (and in `--beats-only` mode it gives
  the seconds-per-beat estimate).

## `## Structure` — the dramatic beats (3-8)
One line per dramatic beat, each ending in the information beats it contains, then the turn:
```
D1. <active verb> — <setup|development|turn|reaction|button> — <lyric or section> — frame power: <who> — beats 1-2
D2. ... — beat 3
TURN = D<k>            (TURN = none for a breath scene)
```
The `beats` lists of all D lines together cover every beat in `## Beats` exactly once, in ascending order. A line is
`D<number>.` at the start and `beats <range or list>` at the end.

## `## Beats` — the beats of information
```
1. <one fact the audience must learn or see>
2. <a fact the director did not state> [added]

Count: <N> beats
```
Numbered `1..N` with no gaps, story order, one fact per line, `[added]` on every line the director did not state. The
`Count:` line is required and must equal the list length.

## `## Shots` — the table
Header row, exactly:

`| id | beats | size | lens | height | move | dur | intent | cut |`

then a `|---|` separator row and one row per shot. Cells never contain a `|`.

| Column | Grammar | Notes |
|---|---|---|
| id | `sh010`, `sh020`, ... | `sh` + a multiple of ten, strictly ascending |
| beats | `1-3` or `4,5` (mixed `1-3,5` allowed) | the shot's beats; consecutive across the table: nothing dropped, nothing in two shots, ascending order |
| size | `ews` `wide` `full` `mws` `medium` `mcu` `cu` `ecu` | scale in `shot-language.md` |
| lens | focal length in mm: `35` or `35mm` | one lens per shot; never keyed across a cut |
| height | `eye` `low` `high` `between`, optionally with metres: `low 0.6m` | camera height against the subjects' eye lines |
| move | `HOLD`, or one named move with its motivation in parentheses: `tilt up (character movement)` | motivations: character movement, attention shift, reveal, emotional change |
| dur | whole seconds, digits only: `4` | lands on the song's bar grid (rhythm check, not scripted) |
| intent | the reason for any non-neutral choice; `neutral` otherwise; plus the `[<key>: ...]` tag when the shot's beats carry one | required reason when size is `cu`/`ecu`, or height is not `eye`, or move is not `HOLD`; never empty; the tag when the header has a Conceit line and a beat of the shot is tagged |
| cut | the cut trigger and type: `as his weight settles: hard cut` | last shot: how the clip ends |

## `## Floor plan`
Plain text, three parts: the **action line** (which line, and that every camera stays on one side of it); the
**journeys** (out left to right, back right to left, reversed only when the character reverses; say so when nobody
travels); where **each camera stands**, in words, one line per shot id (distance, height, what it faces).

## `## Runtime`
`Total: <N> s | Beats: <N> | Per beat: <x.xx> s | Budget: 1.6-1.9 s per beat`

Total must equal the sum of `dur`, Beats the list length, Per beat total / beats (to 0.06 s). Outside the budget the
check prints a `WARN`, never a failure, because music videos run to the song; say why in the rhythm check.

## `## Shot notes`
The reasoning, one entry per shot, below the table: `[sh010 | WHO, WHO] <action and positions, screen sides>. Because: <...>.
[KEYFRAME CANDIDATE]`. Between the action and the because, the acting in up to four labelled parts, each a sentence or two, only those the
moment has: `Want: <...>. Changes: <...>. Reaction: <...>. Pause: <where, and how many seconds>.` They become fields of the shot
(`pipelines/film/references/craft/performance-direction.md`, Four answers for each shot). A pause fits inside the shot's `dur`. Do not restate size, lens, height, move or cut here; the table owns them, and two copies drift.

## `## Ledger and checks`
`Signature moves used:` and `Rhythm check:` (pass/fail per checklist item). The plan carries no reference-mode line: the
prompt is written from the blockout's hand-off sheet, never from the plan (on the direct track, with no blockout, from
the plan and the references).

## What the check refuses
| Problem | Message names |
|---|---|
| A beat in no shot | the missing beat numbers |
| A beat in two shots, or twice in one | the beat and the shots |
| Shots out of ascending beat order, or ids not ascending tens | the shot and the beat it follows |
| A beat number past the list end | the shot and the list length |
| `dur` not a whole number, bad size / lens / height / move cell | the shot and the cell |
| `intent` empty, or `neutral` on a cu/ecu, non-eye or moving shot | the shot and what makes it non-neutral |
| Structure, count line, runtime line or `clip N s` disagreeing with the list or table | the two numbers |
| `Track: quick` over 15 s or 4 shots, or `Location:` naming more than one place | the plan's seconds and shots, or the locations |
| No `Location:` line | the missing line |
