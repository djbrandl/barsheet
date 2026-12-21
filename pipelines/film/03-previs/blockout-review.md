# Blockout: review, hand-off, fix ladder, Blender traps

## Director review

Hand over the review site, plus the sheet's cut list, artifacts and motion states as facts ("the car is black from
1.500 to 2.000 s"). Register the guide first (`fp art ... blockout add <out>/guide_vNNN.mp4`), then start the site:

```
python scripts\film_production\review_site\serve.py projects\<p>\blockout\<sid>
```

The page plays the guide with a Characters ON/OFF toggle (C) that swaps to the characters-off clip without stopping,
side by side (S), compare with another version of the scene (V), loop a shot (L), frame steps and speeds, and the song
(M). A note (N) is pinned to the frame, shot and visible layer with a thumbnail, saved to `notes_vNNN.json` at once,
and sent to the ledger from the page (one `fp note ... --t SEC` per note). Its tabs carry the hand-off sheet (cut list
rows seek), the audit (shots, frames and times seek), the stills, the contact sheet, a beats checklist ("reads on
screen", marked at a frame) and the version compare. `?` lists every key. Opened straight from disk (file://) the page
keeps notes in the browser and exports them; it cannot capture thumbnails or reach the ledger there. Record the
verdict in the ledger, which registers the version's `guide_vNNN.mp4` file, not the folder. A note becomes a change to
set.json or scene.py and a new version, never a live edit left in the .blend.

## Handoff to seedance-prompt-writing

The prompt is written from `handoff_vNNN.md`, the job clips (`jobs.json`: clip, start, end, shots) and the approved
refs. The sheet's legend maps every colour to what it becomes. Its artifacts and tie-breaks say which dark frames
are story events. Never describe the blockout's look in the prompt: its proxies' shapes anchor the model on them.

## Fix ladder

| Miss in the take | Goes back to |
|---|---|
| Camera path, framing, cut frame, position, scale, facing, a missing or invented event | this stage (geometry: blockout) |
| Rhythm, shot order, a beat that lands wrong | blender-previs / cinematic-director |
| Identity, face, wardrobe, look, palette | look refs or the prompt |
| A good setup that rendered badly | a new take, one change logged as the rung |

## Blender 5.2 traps (hit building this skill)

- **Engine id.** It is `BLENDER_EEVEE` (`BLENDER_EEVEE_NEXT` fails), and the engine enum under-reports. `pick_engine`
  tries each id and probe-renders one frame. It falls back to Workbench only with a stated warning.
- **Emission.** Strength defaults to 0. Fixtures key the Principled `Emission Strength` socket on their own material,
  with CONSTANT interpolation for hard switches.
- **Default Principled is glossy.** A top face mirrors the bright ceiling and loses its hue (the hands rendered grey).
  `matte_materials` sets every blockout material to roughness 0.9 and specular 0.2.
- **Closed rooms go black on the shadow side.** With ray tracing on, the world light is occluded inside the room,
  and screen-space GI cannot see the off-screen walls. Render with ray tracing off, and let a dim `world_rgb` stand
  in for the bounce, keyed down with every blackout (`"WORLD"` in `light_event`). Find the key's energy by test
  stills: 300 W blew out a 3.6 x 3 m room, 60 W read true.
- **Box audits overstate contact.** An axis-aligned box around a tilted or rotated block overlaps anything near it.
  `qc_contact` uses boxes as the broad phase only and measures the meshes (BVH) when boxes come closer than the
  threshold.
- **A seated body's centre sits below a close frame.** The vendored framing audit takes `<figure>_head` as the
  subject on mcu, cu and ecu shots.
- **Slotted actions.** Read F-curves through `B.fcurves`. Keyed node sockets and world strength live on the node
  tree's action.
- **The MP4 writer works on 5.2** (media type VIDEO before FFMPEG, found by blender-previs). The clip still goes
  PNG -> ffmpeg for the house encode (crf 12, faststart) and frame-exact stills.
- **`drawtext` font paths.** A drive colon breaks the filter, so ffmpeg runs with cwd `C:\Windows\Fonts` and
  `fontfile=arial.ttf`.
- **Overwriting a .blend leaves a `.blend1`.** The scratch copy of a refused version is deleted before it is
  re-saved.
