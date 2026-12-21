# blender-blockout house rules

Numbers, file shapes and conventions for `scripts/blender/blockout_lib.py`, `blockout_run.py`, `handoff_sheet.py`,
`slice_jobs.py` and `scripts/film_production/side_by_side.py`. The constants live at the top of `blockout_lib.py`; this
page says what each one is and why. The vendored contract (`scripts/blender/vendor/scenario-skills/skills/dcc/blender/scenario-blender-blockout/references/contract.md`)
covers what this page does not (dimensions, lens table, rigs, handheld budgets).

## Format

| Setting | Value | Why |
|---|---|---|
| Aspect, fps | 16:9, 24 fps, `fps_base` 1 | the song grid and Seedance's output |
| Resolution | 1280x720 (default) or 960x540 (`--size`, faster turnaround) | Seedance's output size; never larger. The working Haunted Subway guide was 960x540 |
| Frames | 1 .. 24 x seconds; shot i starts at 1 + 24 x (sum of earlier `dur`) | cuts on bar lines (bar = 1.0 s at 180 BPM 3/4) |
| Clip length | 10-15 s per job clip | longer drifted (Scenario: 20-30 s; ours: 30 s) |
| Engine | Eevee (`BLENDER_EEVEE`), 32 TAA samples, ray tracing off | lit, with soft shadows, about 0.13-0.18 s a frame at 1280x720 on the 5090 |
| View transform | Standard, look None | colours read as authored; AgX desaturates identity colours |
| Materials | roughness 0.9, specular IOR level 0.2 (`matte_materials`) | clay: a glossy face mirrors the ceiling and loses its hue |
| Encode | PNG sequence -> `ffmpeg -framerate 24 -i f_%04d.png -c:v libx264 -pix_fmt yuv420p -crf 12 -preset medium -movflags +faststart` | a plain web H.264 file, frame-exact |

## Plan vocabulary (shared with cinematic-director and blender-previs)

Size is the visible frame height at the subject, as a multiple of the tallest subject's height: ews 4, wide 2,
full 1.15, mws 0.8, medium 0.6, mcu 0.4, cu 0.25, ecu 0.12. Camera distance = visible height x lens / 20.25 mm
(a 36 mm sensor fitted to 16:9). Height is `eye` (within 0.15 m of the mean eye line), `low` (below every eye
line), `high` (above every eye line) or `between`, with optional metres (`eye 1.2m`). A class without metres needs
`height=` from the eye lines on the quick track (`L.eye_z`). A pre-vis measured height `eye:<name> 1.6m` is read
as bare metres with no class (the pre-vis measures it on unposed mannequins). On the full track the audits judge the
plan's size cell, never the pre-vis's measured size (director 2026-11-03: a pre-vis camera that measured "full" on a
planned medium is not held to whole-figure framing); `size_measured` rides along on the row. Move is `HOLD` or one named move with its motivation in
parentheses (character movement, attention shift, reveal, emotional change). Mcu, cu and ecu frame the head:
`<figure>_head` is the vendored framing audit's subject on those shots.

## cast.json

```json
{
  "A": {"height_m": 1.72, "colour": [0.9, 0.72, 0.04], "colour_name": "yellow",
        "features": "young commuter in a yellow rain jacket", "becomes": "the commuter in the yellow rain jacket (image_1)"},
  "B": {"height_m": 1.62, "colour": [0.21, 0.012, 0.025], "head_colour": [0.32, 0.32, 0.33], "identity": "eyeless",
        "features": "old woman in a maroon coat, grey hair, hollow eye sockets", "becomes": "the old woman in the maroon coat (image_2)"}
}
```

`height_m` and `colour` (linear RGB 0-1, the Blender object colour) are required, and the values match the pre-vis
cast file and the prompt. Optional keys:
- `colour_name`: the legend word; otherwise the nearest named colour.
- `becomes`: the legend's reference, naming the prompt's service slot (`image_1`, `video_1`, `audio_1`) so the sheet
  pastes into the prompt's definitions block unchanged. The sheet rewrites a stray `@image1` to `image_1`.
- `features`: free text for the cast table.
- `style`: `block` (a body volume plus a head sphere, no limbs). It is the only style used (director, 2026-12-07); performance is never keyed.
- `head_colour`: grey hair, a pale face.
- `identity`: `eyeless`, `mask` or `tail`.
- `kit_features`: K.FEATURES names for a featured capsule.

Keys starting with `_` are comments. The Dragon Waltz palette (red Bronson, blue Fynn, and so on) is in
`pipelines/film/03-previs/references/previs-rules.md`.

## set.json

The pre-vis set file is read as it is, with `dims`, `loc` (bottom centre), `kind` (box, cyl, cone, sphere), `rot`
(deg about Z) and `colour`. Names without a role prefix become `ENV_<name>`. Recolour every grey box near the real
palette, or the set-palette audit refuses the build. The blockout adds:

| Key | Shape | What |
|---|---|---|
| `name` | string | the scene name in the sheet's title |
| `world_rgb` | `[r, g, b]` | the room's flat ambient (bounce stand-in); about 0.05 for a lit interior, keyed with blackouts |
| boxes `seat` | `true` | records `seat_top` off the geometry; marks can sit on it |
| boxes `becomes` | text | what the mass becomes, for the legend and entities |
| boxes `size` / `location` | centre spelling | alternative to `dims` / `loc` |
| `emissive` | list of boxes + `colour`, `strength` | visible light fixtures (own material, keyable) |
| `lights` | `{name, type AREA, shape, size [x, y], loc, rotation_deg, energy W, colour, becomes}` | the key light under the fixture; set its energy by test stills (60 W lit a 3.6 x 3 m car true) |
| marks `seated_on` | a seat box name | the figure is posed onto that seat |

The pre-vis validator refuses these extra keys, so keep the blockout's set.json beside the pre-vis one. Staging keys
(`line`, `travel`, `blocking`, `shots`) are ignored. The blockout re-performs the scene in the hook file.
The blockout ignores `reference`, pre-vis's record of the location still the set was built from (pre-vis house-rules).

## Events registry

`L.event(frame, text, end=None, obj=None, kind="motion")` appends to the `BLK_events` text datablock (JSON, in frame
order). `L.light_event` registers its own changes (`kind="light"`). `text` is written for the prompt writer: what
happens, in words ("turns her head from the window to look into the lens"). The sheet prints it with the exact span.
`L.performance(frame_a, frame_b, text, who=...)` appends to `BLK_performance`: how bodies move, in words, never keyed
and never audited for motion; the sheet lists the lines in time order under "Performance (text only, not in the
clip)". `L.choice(text)` appends to `BLK_choices`: a call the build made where the plan or the brief left room, or where two of
their rules collided; the sheet lists them under Choices. `qc_events` proves each event; the stills include every
event's frame (a light change on its frame, a move on its last frame).

## Hook file

See `pipelines/film/03-previs/blockout-build.md`, "The hook file". Patterns from the smoke test:
- A blackout is `light_event([fixture, key], [(1, 1), (F(1.5), 0), (F(2.0), 1)])` plus
  `light_event("WORLD", [(1, 1), (F(1.5), 0.1), (F(2.0), 1)])`. Near-black is not black: a 10 % trace keeps the
  frames reading as a dark room, not a cut.
- A head turn or a reach is performance: `L.performance(F(2.5), F(2.5) + 9, "turns her head from the window to look
  straight into the lens", who=a)`. Nothing is keyed for it; the sheet lists it under Performance (text only).
- A figure that flies, falls or lies down is placed by its root only: location along the path and, for a fall, one
  plain tip from upright to lying (a single 90 deg rotation, so nothing swings through the set). Never a tumble.
- A POV close-up uses `L.pov_prop(cam, (start, end), {"name": "PRP_pov_player", "size": [...], "colour": [...],
  "becomes": "..."})`: the held thing as one block fixed to the camera. No hands, thumbs or sleeves are built (retired
  2026-12-07); the sheet says they are not in the clip and the prompt describes them.

## Cut types

A cut dressed as an effect is one of two named types; the prompt writes each one by its own wording
(seedance-prompt-writing, House rules).

| Type | Guide clip | Sheet |
|---|---|---|
| White tear | `light_event(["WORLD", <key>, <fill>, ...], [(1, 1.0), (cut, 10000.0), (cut + 1, 1.0)])`: world and lights to white for exactly the cut frame | Artifacts: "white flash ... keyed up"; Events: "to white for 1 frame" |
| Strobe glitch | `L.strobe_glitch(before_parts, after_parts, (f0, f1), [cameras either side of the cut])`: the two states of one person, placed in the same spot, alternate every frame from f0 (after, before, after, ...), the frame jolted sideways `STROBE_SHIFT` (0.04 of the width) on the `after` frames, sign alternating, through the cameras' lens `shift_x` (CONSTANT keys), so no camera moves and a HOLD stays a hold; locked on `after`, centred, from f1 + 1. Floor: 6 frames across the cut (8 in Dragon Waltz s00, 141-148 around the cut at 145), ending before the next keyed action | Artifacts: one "strobe glitch" line read off the keys frame by frame (which state renders, the jolt); Events: kind `glitch`; Motion states and a tie-break fence it to its frames; the contact sheet carries every strobe frame and the lock frame |

The caller keeps `show_only` spans for the two states (before: up to f1, after: from f0); `strobe_glitch` keys the
visibility per frame only across f0 - 1 .. f1 + 1. The two states differ only in what the cast gives them (the s00
blocks differ in head colour), so the jolt carries most of what reads on screen.
