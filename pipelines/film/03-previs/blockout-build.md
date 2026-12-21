# Blockout: build order, hook file, commands, outputs

## Build order

0. **Probe.** Read the approved pre-vis folder (or plan), cast.json and set.json. Note what is ours to add:
   performance lines, light events, a POV shot's held prop.
1. **Format.** `L.start_scene` sets 16:9, 24 fps, 1280x720 (or 960x540 with `--size` for speed) and frames
   1..fps x seconds. It also parks the defaults, sets a dark world and the Standard view transform, and builds the
   BLK collections.
2. **Set.** `L.build_set(ctx.set, ctx.coll)`: boxes at true scale in palette colours, seats, emissive fixtures and
   the key light.
3. **Figures.** `L.figure_for(name, spec, seated_on=..., location=..., facing_deg=...)`: a block in its cast colour
   (default style: a body volume about shoulder-wide plus a head sphere, head top at the cast height; seated, a shorter
   body standing on the seat top; `spec["head_colour"]` colours the head). No other figure style is used.
4. **Props.** Literal primitives at true position. A POV shot's held thing is one block on the camera: `L.pov_prop(cam, frames, prop)`. No hands are built; the prompt describes them.
5. **Lights and events.** `L.light_event([...], [(frame, level), ...])` for blackouts and flickers; include
   `"WORLD"` to take the ambient down with them. Root keys (location, heading) carry placement and `L.event(frame,
   text, end, obj)` registers each placement beat; `L.performance(frame_a, frame_b, text, who=...)` registers what the
   bodies do, never keyed, for the sheet's Performance (text only) section. A cut dressed as an effect is one of two
   named cut types (house-rules, "Cut types"): the white tear (`light_event` up for one frame) or the strobe glitch
   (`L.strobe_glitch`: two states swapped every frame with a sideways lens-shift jolt, then a clean lock).
6. **Cameras and cuts.** `L.shot_camera(shot, position, aim[, end_position])` per shot. Position comes from
   `L.previs_camera(shot)` on the full track, or `L.position_for(shot, aim, tallest_subject_m)` on the quick track.
   `blockout_run` then binds the cuts.
7. **Motion polish.** `B.smooth_keys` on every keyed part. Handheld goes on as NOISE, measured with `B.audit_handheld`.
8. **Audits.** `L.deliver` runs them and refuses to render while any problem stands (`--force` carries them into the
   sheet). Fix the scene, never the threshold.
9. **Finalize.** The render is lit in Eevee to PNG, encoded with ffmpeg. It produces the guide clip, the labelled
   director's copy, stills and a contact sheet, the cut list and the sheet. Look at the contact sheet, then slice
   job clips outside the blockout folder: several clips into `projects/<p>/jobs/_slices_<sid>_<vNNN>/`, then one
   `jobs/<jid>/` per clip (a job folder is one job); a single clip straight into its `jobs/<jid>/`.

**Environment-only pass (on by default; `--no-env-pass` skips it).** This renders `guide_env_vNNN.mp4`, the same
cameras, timing and keyed light with every `FIG_` object, everything parented under a figure, and every `PRP_pov_`
part hidden. It has three uses. It is the review site's "characters off" layer, so the director can swap figures out
while the clip plays. Location plates come from the same figures-off view of each shot camera: the workflow
`krea/krea2_blockout_plate.json` reads this blockout's .blend directly (depth from the shot camera, figures hidden)
and paints the plate, so the refs and the guide share one layout (film-production "Location plates"). A shot camera
that stands inside a set needs the set closed in every direction it sees, or the plate paints a void. The pass is also the fallback guide when figures copy badly into the video model.
Skipping it leaves the site's toggle off, with the reason shown.

**Conform version (after the plates).** When a shot's painted plate disagrees with the set about a mass, the
`conform` block in this blockout's `set.json` is changed to match the plate (shape and rules: film-production "Conform
geometry"; applied by the runner after `build_set`, so the approved pre-vis is untouched), with that shot camera held fixed, and the scene renders as the next version.
Cameras, cuts, timing and figure keys are unchanged, so nothing is re-animated; a figure that touches a changed mass
gets that one key re-set and the contact, intersection and ground audits must pass. Hand it over as "same cameras,
set conformed to the plates" with a side-by-side against the previous version (film-production "The location phase").

**Review site (every delivered version).** `L.deliver` ends by writing `<out>/review/`, the director's review page
for the version it just rendered, and prints its path and the serve command. Pass `--project <p> --sid <sid>` so its
notes can go to the ledger; without them the page works and says why sending is off. What the page does: see
Director review below.

## The hook file (scene.py)

`blockout_run.py` calls, in order: `build_set(ctx)`, `build_cast(ctx)`, `shot_<id>(ctx, shot)` for every row (id
with non-word characters as `_`), the optional `block(ctx)` for performance spanning shots, then `qc(ctx)`. That last
hook returns `{"subjects": {id: [principal, ...]}, "heroes", "others", "sides", "ground", "text_only"}`. `ctx`
carries shots, shot (by id), cast, set, coll, figs, `F` (seconds to frames), `L`, `B` and `K`. The worked example is
`scripts/blender/tests/blockout_smoke/scene.py`: a blackout, a head turn to the lens, a reach that stops short of the
viewer's hands, and a POV close-up.

## Commands

```
"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python-exit-code 3 ^
  --python scripts\blender\blockout_run.py -- --shots <previs vNNN folder | shots.json | plan.md> ^
  --cast cast.json --set set.json --scene scene.py --out projects\<p>\blockout\<sid> [--size 960x540] ^
  [--song song.wav --song-offset 12.0] [--force] [--keep-png] [--no-env-pass] [--project <p> --sid <sid>]
python scripts\film_production\review_site\serve.py <out>   (the review site: open it, take notes, send them to the ledger)
python scripts\film_production\review_site\build_site.py <out> --version N [--project <p> --sid <sid> --plan <plan>]   (rebuild a version's site)
python scripts\blender\slice_jobs.py <out>\guide_v001.mp4 <out>\cutlist_v001.json --max-seconds 15 --out projects\<p>\jobs\_slices_<sid>_v001
python scripts\film_production\side_by_side.py <job clip.mp4> <take_N.mp4> --jobs <slices>\jobs.json --clip <job clip.mp4> ^
  --cutlist <out>\handoff_v001.md --out projects\<p>\jobs\<jid>\review_N   (whole guide: drop --jobs/--clip)
blender --background <out>\blockout_v001.blend --python scripts\blender\handoff_sheet.py -- --out sheet.md   (rebuild a sheet)
python scripts\film_production\fp.py art <project> <sid> blockout add <out>\guide_v001.mp4   (register the file, not the folder)
scripts\blender\tests\blockout_smoke\run_smoke.cmd   (smoke test, about 40 s)
```

Exit codes (as blender-previs): 0 delivered; 1 the audits refused the render; 2 a contract or usage error, with
nothing built (a plan that fails `beats_check.py`, is not `Track: quick` or runs over 15 s or 4 shots; a missing or
malformed input; a set or cast the builders reject); 3 an unexpected crash, with a traceback in the log. Blender would
end an uncaught error at 0, as if delivered, so the runner catches it, and `--python-exit-code 3` covers errors before
the runner starts. Never pipe Blender's output through `Select-Object -First`, which kills the render mid-run. Log to a
file instead.

## Output contract (one `--out` per scene; versions never overwritten)

| File | What |
|---|---|
| `guide_vNNN.mp4` | the Seedance input: lit, no audio, no burn-in, H.264 crf 12 yuv420p faststart |
| `guide_labeled_vNNN.mp4` | the director's copy: shot id, size, move, span, timecode and frame burnt in, song muxed |
| `guide_env_vNNN.mp4` | figures and POV parts hidden, same cameras, timing and light (default on; absent with `--no-env-pass`) |
| `handoff_vNNN.md` | the hand-off sheet: format, colour legend, set palette, cut list, cast, entities, choices (`L.choice`), artifacts with timecodes (blackouts, white flashes and strobe glitches, frame by frame), events, performance (text only, `L.performance`), motion states, tie-breaks; the cast table's Pose cell is read off the keys (standing, airborne, lying, with spans) |
| `cutlist_vNNN.json` | the cut list for the slicer and the side-by-side |
| `audit_vNNN.json` | every audit, its measurements, the engine; `problems` must be `[]` |
| `stills_vNNN/`, `contact_vNNN.png` | the first, middle and last frame of each shot plus every event frame, tiled and labelled |
| `blockout_vNNN.blend` | scratch copy of the built scene (also written on a refusal, for inspection) |
| `review/` | the director's review site for the newest delivered version (`index.html`, `app.js`, `style.css`, `data.json`); regenerated with the version, never hand-edited |
| `notes_vNNN.json` | the director's notes on version NNN, written by the review site's server; no rebuild ever touches it |
