# House rules for the director's pre-vis

Where our pipeline overrides the vendored Scenario toolkit's defaults, and the exact input and output contracts that
`scripts/blender/previs_lib.py` enforces. A contract break exits 2 with a message naming the file, the key and the fix.

## Overrides of the toolkit's defaults

| Toolkit default | House rule | Why |
|---|---|---|
| 1920x1080, stills at 50 % | 1280x720, 100 %, 24 fps | our output size; the animatic is judged at it |
| greys plus one red pop for the hero | every cast member in their identity colour, everything else grey | the same colours carry into the blockout and the Seedance prompt |
| `dur` any seconds | whole seconds on the song's bar grid (180 BPM 3/4: bar = 1.0 s) | cuts land on bar lines; the plan check enforces whole seconds |
| animate live shots | every block moves through its beats (eased keys: position, facing, tilt) and every camera move animates, eased | blocks and cameras move, limbs never (director 2026-11-03); a parked block locks the character in Seedance |
| floor plan on the dark previs world | floor plan on a mid-grey ground (0.3) | the toolkit's ink labels vanish outside the set otherwise |
| one .blend iterated | one version folder per run, never overwritten | the ledger registers a folder by content hash |

## Defaults chosen by rule (each one is written into BUILD_NOTES when it fires)

- **Subjects.** A shot frames the characters its beats name, in order of first mention. The first one named is the
  main subject, the one the audit checks. A `cu` or `ecu` frames only that first one. A shot whose beats name nobody
  frames everyone on a mark. Override with `shots.<id>.subjects`.
- **Camera moves.** A shot whose `move` is not HOLD is a live block of `dur x 24` frames whose camera is keyed linearly
  from its first frame to its end camera: `shots.<id>.to`, else the verb at the house rates (push in to 1/1.1 of the
  distance, pull back to 1.1x, tilt 4 deg/s, pan 6 deg/s, arc 4 deg/s, track or crane 0.3 m/s; a verb with none of
  these holds, noted). Each rate used is written into BUILD_NOTES; `## Camera moves` lists every start and end
  camera. Stills are first frames; the contact sheet shows first / mid / last of every moving shot, three to a row.
  The audit samples every second frame of a moving shot: the main subject's eye and head top in frame (headroom) on
  every sample, its eye unblocked on the first and last frames.
- **Heights without metres.** `low` is half the lowest subject eye line. `high` is the highest eye line + 1.0 m.
  `between` is midway between the lowest and highest eye lines. `eye` is the subjects' mean eye line, as the toolkit
  places it. Metres in the plan cell (`low 0.6m`) always win.
- **Lens A/B.** Every shot whose intent is not `neutral` gets an A/B at 35, 50 and 85 mm (the toolkit procedures' set)
  plus its own lens, with the subject held at equal size.
- **Action line.** When the set file has no `line`, the line runs between the first two marks. Write `"line": null`
  for no line.
- **Neutral intent.** `neutral` in the plan becomes an empty intent. The toolkit's audit then still flags a camera that
  the metres put off the eye line, and the stamp and shot list show the intent blank.

## The plan (owned by cinematic-director)

The contract is `pipelines/film/01-premise/references/plan-format.md`. The runner parses the plan with that
contract's own parser and gate (`scripts/film_production/beats_check.py`, imported, never copied), so a plan that
fails `beats_check.py` never reaches Blender. The runner reads `## Beats` and the `## Shots` table:

`| id | beats | size | lens | height | move | dur | intent | cut |`

| Column | Used as |
|---|---|
| id | camera `CAM-<id>`, the marker, the still name |
| beats | the beat grouping (checked again by `P.shot_list`); the beat text picks the subjects |
| size | `P.SIZES` key: ews 4, wide 2, full 1.15, mws 0.8, medium 0.6, mcu 0.4, cu 0.25, ecu 0.12 (visible height in subject heights) |
| lens | focal length, 36 mm horizontal sensor |
| height | `eye`/`low`/`high`/`between`, metres optional (see defaults) |
| move | `HOLD` (locked camera, blocks still move) or a move, animated and eased, shaped by the set file's `to`, `keys`, `follow` |
| dur | seconds held in the animatic (`dur x 24` frames) |
| intent | stamped on the still; non-neutral shots get a lens A/B |
| cut | carried into shots.json for the blockout |

An optional `## Set` heading holding a ```json block of the set file's shape replaces `--set`.

## cast.json (project-wide)

```json
{
  "bronson": {"height_m": 2.03, "colour": [0.90, 0.15, 0.15]},
  "fynn":    {"height_m": 0.91, "colour": [0.15, 0.35, 0.95], "kind": "human"}
}
```

- **cast.json is project-wide and shared with blender-blockout.** Pre-vis reads only `height_m`, `colour` and `kind`.
  It ignores every other key (the blockout's `features`, `becomes`, `identity`, `colour_name`, ...) and every
  `_`-prefixed name, so a `_comment` key is allowed.
- Names are matched case-insensitively, so "Bronson" in a beat means `bronson`.
- `height_m` is in metres.
- `colour` is three 0-1 floats, the Blender object colour.
- `kind` is `human` (default) or `robot`, the toolkit's two mannequins.

House palette, the same values as `projects/dnd_mv_dragon_waltz/clay/lib.py` `COLOURS` (the map the Seedance prompt
cites). Heights are from the project's assets.md.

| Cast | Colour | RGB | Height |
|---|---|---|---|
| Bronson | red | 0.90, 0.15, 0.15 | 2.03 m |
| Fynn | blue | 0.15, 0.35, 0.95 | 0.91 m |
| Norm | green | 0.15, 0.75, 0.25 | 1.02 m |
| Fury | purple | 0.65, 0.20, 0.85 | 1.42 m |
| Zephyros | cyan | 0.10, 0.85, 0.90 | 1.83 m |
| Elias | gold | 0.95, 0.80, 0.15 | 1.78 m |
| dead / undead | bone-white | 0.88, 0.88, 0.82 | per figure |
| dragon | violet | 0.50, 0.22, 0.85 | per figure |

## Stage layer (optional): edits made on the live stage

`--stage <stage_vNNN.json>` merges a layer over `--set` before any check (`previs_lib.merge_layer`). The live stage
writes it (skill **director-stage**, `scripts/blender/stage_lib.py`); it may also be written by hand.

```json
{
  "_stage": {"format": 1, "from": "<the version folder it was made on>", "scene": "...", "set": "...", "saved": "..."},
  "shots": {"sh190": {"loc": [2.85, -1.3, 1.6], "aim": [5.516, 0.0, 1.554],
                      "to": {"loc": [3.91, -0.78, 1.6535], "aim": [5.5, 0.0, 1.6035]}}},
  "blocking": {"sh020": {"fynn": {"keys": [{"t": 0, "loc": [-0.6, 0.5]}, {"t": 1, "loc": [-1.1, 1.2], "facing": 20}]}}}
}
```

- **shots.** Each entry is that shot's WHOLE camera in the set file's shapes: `loc` and `aim` are required, plus any
  of `to`, `keys`, `follow`, `ease`. It replaces every camera key of the set's entry (`azimuth`, `aim`, `loc`, `push`,
  `to`, `ride`, `keys`, `follow`, `ease`) and keeps the rest (`subjects`, `cross`, `enters`, ...).
- **blocking.** Each figure entry replaces that figure's entry in that shot, in the set file's shapes.
- **Contract.** Top-level keys other than `_stage`, `shots`, `blocking`, a shot entry without `loc` and `aim` or with a
  non-camera key, exit 2 naming the key. Everything merged is then checked like a hand-written set. A layer needs
  `--set`; it cannot be merged into a plan's `## Set` block.
- **BUILD_NOTES** lists the layer under Cheated ("stage layer <file>: cameras ...; blocking ..."), and each layered
  camera as placed by hand.
- **Where it lives.** Beside the version folder it was made on (`projects/<p>/previs/<sid>/stage_vNNN.json`), never
  inside a version folder. It is an input of the NEXT version, like the set file.
- **Per-scene runner copies** pass it themselves: `L.load_set(<set>, None, layer=<file>)`.

## Ledger

```
python scripts/film_production/fp.py art <project> <sid> previs add projects/<p>/previs/<sid>/vNNN --note "<what changed>"
python scripts/film_production/fp.py note <project> <sid> previs v<N> --text "<note>" --t <seconds into the animatic>
python scripts/film_production/fp.py review <project> <sid> previs v<N> approve|reject --note "<verdict>"
```

A folder holding `match_frame.json` records the still on its ledger version (`inputs.reference_image`), stored like
every ledger path: the file's resolved path (`image_resolved`), relative to the project folder when inside it,
absolute otherwise. `fp status` and production.md show it as `ref: <that path>`.

Register only a folder the director will look at, one that exited 0 or was forced with the problems disclosed. The
ledger hashes the folder's content, so never add files to a registered folder; the `## Looked at` notes go in before
registering. The director's review happens in the review site
(`python scripts/film_production/review_site/serve.py projects/<p>/previs/<sid>/vNNN`): its "Send to ledger" runs the
`fp note` above for each note, with the note's time, and its notes file sits outside the folder.
