# The live stage

A pre-vis run of a real scene takes minutes (Dragon Waltz s01: 23 shots, 435 s), and every camera nudge used to be a
file edit plus a full run. The stage is the fast loop inside the pre-vis step: an approved or draft version open in
Blender, one shot re-directed in a tenth of a second, looked at, checked, and saved as a **layer**. The next run reads
the layer and builds exactly what the stage showed.

It is a tool inside film-production Assets (pre-vis), not a rung. Nothing here is registered in the ledger; the
version the next run makes is.

## Stance

- **The plan still decides.** The stage sets where a camera stands, where it looks, how it travels, and where the
  blocks stand and go. Lens, size, camera height class, duration, shot order and whether a camera moves at all (HOLD)
  are the plan's: the stage refuses them and says where the change belongs.
- **What you see is what the run builds.** Every edit goes through the run's own functions from the values the layer
  stores. `scripts/blender/tests/stage_smoke/run_smoke.py` proves it (live frames against a layered run, to 1e-6).
- **The live .blend is scratch.** It sits in the system temp folder and is replaced on every open. The layer file is
  the only thing that lasts; the version folder is only ever read.
- **Look, then report facts.** After a move: render frames (`look`), read them, run `check`. Hand the director the
  facts and the frames. The director judges the move.
- **Blocks only, no limbs**, as everywhere in pre-vis.

## Open

```
python scripts\blender\stage_open.py projects\<p>\previs\<sid>\vNNN [--set <set.json>] [--layer <file>]
```

- Copies the version's `.blend` to `%TEMP%\previs_stage\...`, starts Blender windowed on it and attaches the stage.
- `--set`: the set file the version was built from; found on its own from the version's BUILD_NOTES. Without it the
  cameras still work, and re-blocking is refused.
- `--layer`: where edits are saved. Default `projects\<p>\previs\<sid>\stage_vNNN.json`, beside the version folder
  like the review notes. A layer already there is applied on opening, so a stage can be closed and picked up again.
- A **theater** version has one shared camera and is refused.

## Talk to it

Through the `blender` MCP server (`execute_blender_code`) or, when no connector answers,
`python scripts\blender\stage_say.py -c "<code>"` (same socket, port 9877). Print what you want back:

```python
import stage_lib as S, json
print(json.dumps(S.camera("sh190", to={"loc": [3.91, -0.78, 1.65], "aim": [5.5, 0.0, 1.6]})))
```

| Verb | Does |
|---|---|
| `S.shots()` | the shot table: frames, size, lens, move, subjects, and who placed each camera (`stage`, `set`, `rule`, `mount`) |
| `S.spec(sid)` | the shot's camera as the set file holds it |
| `S.goto(sid)`, `S.play(sid)`, `S.stop()` | timeline on the shot, viewport through its camera, loop playback |
| `S.camera(sid, loc, aim, to, keys, follow, ease)` | re-direct the camera; anything not given keeps its value, `False` drops it |
| `S.take(sid, at)` | take the camera's pose as it stands now (moved by hand, keyed or not) as `"start"`, `"end"` or a fraction; no `at` = the frame the timeline is on |
| `S.capture(sid)` | read a camera the director keyed by hand in Blender |
| `S.block(sid, name, loc, facing, scale, keys, to, ease)` | re-block one figure in one shot |
| `S.look(sid, at=(0, .5, 1))` | render frames through the shot camera -> PNG paths; open them |
| `S.check(sid)` | eye and head in frame on the audit's sample frames, eye unblocked at both ends, measured size, wall cheats |
| `S.drop(sid[, name])` | forget an edit (shows again after re-opening) |
| `S.save()`, `S.status()` | write the layer; what is edited and unsaved |

Shapes are the set file's own (house-rules `## set.json`): `loc` [x, y, z]; `aim` a figure's name or a point; `to`
{loc, aim} the camera at the last frame; `keys` [{t, loc, aim}] waypoints; `follow` a figure the aim stays on.

## The loop

1. `S.shots()`, `S.goto(sid)`, `S.look(sid)`: see what the version has.
2. The director says the move, or poses the camera in the viewport and says "take". Turn the words into numbers from
   the scene (a figure's eye at the last frame, a fraction of the way in), never from a guess about the room.
3. `S.camera(...)` or `S.take(...)`. Its result carries `check`: fix any problem before showing anything.
4. `S.look(sid)`, open the frames, then tell the director what changed in plain terms, with the frames.
5. On their word, `S.save()`. Unsaved edits die with the Blender window.
6. Next version: the scene's run with `--stage <layer>` (below), then the normal pre-vis hand-over and ledger steps.

## Rules the run's own behaviour forces

- **A named aim on an end or a waypoint reads where the figure stands at the shot's FIRST frame.** For a figure
  that travels, use `follow`, or a point read off its eye at the frame you mean.
- **A walk inside a shot does not carry into the next shot.** The run steps every shot from the placements, so the
  figure is back on its stepped pose in the next shot unless that shot places it. To keep it where it walked to,
  `S.block` the next shot there too. A placement (`loc`, `facing`) does carry, until a later shot places the figure.
- **A held still cannot gain a move live.** A figure that moves inside a HOLD still makes the shot live in the run and
  renumbers every later frame: put those keys in the set file and re-run, then open that version.
- **A moving shot with no `to` and no `keys`** makes the plan's move at the house rate from wherever its start is.
- **Mounted cameras** (`ride`) belong to the scene's own script. Set boxes are not edited on the stage.
- **Roll and lens set by hand are dropped**, with a warning: cameras are level, and the plan owns the lens.

## Into the next run

`previs_run.py --stage <layer>` merges the layer over `--set` before any check (`previs_lib.load_set(...,
layer=...)`); BUILD_NOTES lists it under Cheated. A layer camera replaces that shot's whole camera; a layer block
replaces that figure's entry in that shot. A per-scene runner copy (`projects/<p>/previs/<sid>/previs_vNNN.py`) needs
the same flag passed to its own `L.load_set` call when the next version's copy is cut. The layer names the version it
was made on (`_stage.from`); after a plan or set change that moves frames or marks, open the stage on the new version
and check each layered shot again before trusting it.

## Proof

- `python scripts\blender\tests\stage_smoke\run_smoke.py` (about 3 minutes, headless): two sets of edits on the
  previs_smoke fixture, each compared frame by frame with a run that read the saved layer.
- On a real scene, `S._build_camera(sid, S.spec(sid))` for every shot reproduces the run's cameras (Dragon Waltz s01
  v017: 22 cameras, worst difference 1.2e-7).
