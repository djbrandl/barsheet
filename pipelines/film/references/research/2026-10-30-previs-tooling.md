# Previs research: camera movement, framing and pacing for the clay previs -> Seedance 2.5 (2026-10-30)

**Scope (user, 2026-10-30):** cinematic camera movement, careful scene framing, pacing on the action. Figures stay
grey capsules/blocks; no character models, mocap or figure rigs. Nothing was installed.

**Verification:** every bpy snippet below was executed headless on the local **Blender 5.2.3 LTS**
(`blender --background --factory-startup`). Test scripts:
`C:\Users\djbra\AppData\Local\Temp\claude\C--Users-djbra-documents-ComfyUI\e32d84bf-ab04-4281-9fa1-d18b848a7fd3\scratchpad\`
(`verify_snippets.py`, `verify_fit.py`, `verify_shotsize.py`, `verify_interp.py`, `verify_cam_props.py`).

**Why previs v2 felt flat (`clay/previs_full.py` before v3):** one camera was moved by `lerp` between two points
with the same `smoothstep` on every cut. Every move had the same acceleration curve, started and stopped on the cut,
and never combined motions (truck + pan, crane + tilt, orbit + push). v3 (rebuilt the same day from the first
version of this note) adds per-channel easing, compound moves, CameraBench names and match-frame QC. Still open in v3:
framing is set by hand per cut with no shot-size intent (section 3.2), there is one camera rather than one per cut
(2.2), and the dance cuts are still 2-3 s each, which works against how dance is conventionally shot (4.1) and below
Seedance's 4 s minimum take (4.3).

---

## 1. Verdict: top 5 to adopt now (ranked)

1. **A camera-operation library modelled on FilmFlow's 22 atomic operations, built from native Blender.**
   FilmFlow (SJTU / Shanghai AI Lab) composes shots from *concurrent* atomic operations with explicit timing:
   Dolly In/Out, Truck, Pedestal Up/Down, Orbit, Path Follow, Position/Height/Distance Follow, Pan, Tilt, Aim
   Follow, Screen Position Lock, Roll, Horizon Lock, Zoom, Frame Subject, Focus Pull/Follow, Shake/Handheld, Static
   ([paper](https://huggingface.co/papers/2610.30753), [project](https://visionary-laboratory.github.io/Filmflow/);
   code "coming soon"). Each maps to a verified native pattern in section 2: a parent hierarchy per axis of motion
   (base -> arm -> camera), Follow Path, Track To, LOC_DIFF drivers, F-curve Noise. Concurrency is the fix for
   "flat": a truck on the base, a pan on the aim target and a push on the lens run at once with different easing
   and timing. Free and headless.
2. **Shot-size-driven framing (`frame_shot`).** Name the shot (FS/MWS/CS/MS/MCU/CU/ECU), the lens and the screen
   third. The camera is then placed so the frame bottom lands exactly on the named body cut and the figure sits on
   the chosen third (verified, section 3.2). Shot-size definitions come from
   [StudioBinder](https://www.studiobinder.com/blog/types-of-camera-shots-sizes-in-film/), body landmarks from the
   eight-head canon ([Wikipedia](https://en.wikipedia.org/wiki/Artistic_canon_of_body_proportions),
   [Proko](https://www.proko.com/course-lesson/human-proportions-idealistic-figures/notes)). Use it for the start
   and end frame of every move, so each move travels between two deliberate compositions.
3. **Timing conventions written into the library defaults:** hold before the move, eased ramp in and out, no move
   shorter than about half a second, and moves that start and finish inside the cut rather than on it (section
   2.1). Use the Penner easing types Blender has built in (`SINE`/`CUBIC`/`QUINT`/`EXPO` with
   `EASE_IN`/`EASE_OUT`/`EASE_IN_OUT`); verified curve shapes are in section 2.1.
4. **A pacing pass in the Director's Plan, based on cut-length conventions and the music.** Shoot dance
   full-figure in long takes with a moving camera (Astaire's rule, 4-8 cuts per routine). Cut action fast (ASLs
   down to 2.7 s). Cut on the bar or phrase, not every beat, and cut on action at the point of contact (section 4).
   Hard constraint: Seedance takes are at least 4 s (Seadanse spec), so any shorter cut is trimmed from a longer
   take, and the previs move must be designed for the full take.
5. **Programmatic QC instead of eyeballing.** Run `world_to_camera_view` per figure per frame to assert shot size,
   thirds placement, headroom, the 180-degree line and the match-cut screen positions (sections 3.4 and 4.4). Then
   adopt CameraBench's taxonomy as the move vocabulary in the `cinematic-director` skill
   ([project](https://linzhiqiu.github.io/papers/camerabench), [HF](https://huggingface.co/datasets/syCen/CameraBench)).
   ShotBench shows VLMs are near chance at telling camera moves apart
   ([arXiv 2506.21356](https://arxiv.org/html/2506.21356v2)), so move QC must read Blender data, not a model's view
   of the render.

Not adopted: Ubisoft Shot Manager (frozen at Blender 2.93/3.3, [GitHub](https://github.com/ubisoft/shotmanager));
paid move-preset add-ons (all reproducible natively, section 6); Blender MCP servers (our file-watcher bridge
already executes code in the live Blender, section 5.4).

---

## 2. Camera movement in Blender from Python (headless)

### 2.0 Blender 5.x API note
`Action.fcurves` was removed in 5.0. F-curves live in the action's channelbag for the ID's slot
([cinevva](https://app.cinevva.com/guides/blender-5-for-game-artists),
[5.2 LTS notes](https://gamefromscratch.com/blender-5-2-lts-released/)). All easing and modifier edits go through:

```python
from bpy_extras import anim_utils
def fcurves_of(idb):
    ad = idb.animation_data
    return anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot).fcurves

def ease(idb, kind="SINE", easing="EASE_IN_OUT", path=None):
    for fc in fcurves_of(idb):
        if path is None or fc.data_path == path:
            for kp in fc.keyframe_points:
                kp.interpolation, kp.easing = kind, easing
```

### 2.1 Easing and timing conventions
| Convention | Value | Source |
|---|---|---|
| Ease in and out of every camera move; CG cameras otherwise start and stop abruptly | about 8 frames of ramp each side | [Toon Boom](https://docs.toonboom.com/help/storyboard-pro-20/storyboard/camera/add-ease.html), [Digital Matte Painting](https://www.oreilly.com/library/view/the-digital-matte/9781118078044/c13-anchor-14.xhtml) |
| Hold before a move (anticipation) and after it (settle) | 4-8 frames before, 6-12 after at 24 fps | [cursa motion-design guide](https://cursa.app/en/page/timing-and-spacing-making-motion-graphics-feel-intentional) |
| A 6-10 frame move reads as a jolt; quick emphasis wants 12-24 frames | | [cursa keyframe guide](https://cursa.app/en/page/keyframes-in-capcut-smooth-zooms-reframes-and-motion-that-follows-the-subject) |
| Run setup/establishing moves slightly slower than feels natural, because the viewer is still orienting | | [cursa motion-design guide](https://cursa.app/en/page/timing-and-spacing-making-motion-graphics-feel-intentional) |

Blender's built-in interpolation options (verified enum): `CONSTANT, LINEAR, BEZIER, SINE, QUAD, CUBIC, QUART,
QUINT, EXPO, CIRC, BACK, BOUNCE, ELASTIC`, easing `AUTO, EASE_IN, EASE_OUT, EASE_IN_OUT`. `easing` only affects the
Penner types, not `BEZIER` (Bezier shape comes from its handles). A 0->10 m move over 48 frames, sampled at
frames 1/7/13/25/37/43/49:

| Interpolation | Curve | Use |
|---|---|---|
| BEZIER (auto handles) | 0, 0.43, 1.56, 5, 8.44, 9.57, 10 | Default, gentle |
| SINE EASE_IN_OUT | 0, 0.38, 1.46, 5, 8.54, 9.62, 10 | Operator-smooth dolly/crane |
| CUBIC EASE_OUT | 0, 3.3, 5.78, 8.75, 9.84, 9.98, 10 | Launches with the action and lands softly (push-in on a reaction) |
| EXPO EASE_IN_OUT | 0, 0.02, 0.15, 5, 9.85, 9.98, 10 | Whip-like: holds, snaps, holds (whip pan, swish into a match cut) |

Pattern: key each operation on its own object or channel with its own interpolation, and stagger the start frames.
Example: base truck SINE frames 1-60, aim pan CUBIC EASE_OUT frames 10-50, lens push QUINT EASE_IN frames 30-60.

### 2.2 Shot list -> cameras bound to markers
Markers bound to a camera switch the active camera at their frame
([manual](https://docs.blender.org/manual/en/latest/animation/markers.html)). Verified: at frame 80 the active camera
is the second shot's.
```python
for name, f0, f1 in SHOTS:                       # e.g. ("sh020_pushin", 73, 120)
    cam = bpy.data.objects.new(name, bpy.data.cameras.new(name)); scene.collection.objects.link(cam)
    scene.timeline_markers.new(name, frame=f0).camera = cam
```
One camera per cut keeps each cut's moves independent and editable. Per-shot render ranges come from the sorted
markers. Each cut renders to its own clip, because Seedance reference guidance is one continuous shot with no cuts
([apidog](https://apidog.com/blog/use-seedance-2-0-reference-video)).

### 2.3 Dolly / push-in / truck / pedestal + aim
Give the camera a Track To on an aim empty. Key the camera body for the dolly, truck or pedestal, and key the aim
empty separately for the pan or tilt. Two objects give two independently timed operations. Verified.

### 2.4 Orbit and orbit-to-close (arc)
```python
pivot = empty("orbit_pivot", subject_loc)       # parent the pivot to a figure to orbit a moving couple
cam.parent = pivot; cam.location = (0, -7, 0.4)
tt = cam.constraints.new("TRACK_TO"); tt.target, tt.track_axis, tt.up_axis = pivot, "TRACK_NEGATIVE_Z", "UP_Y"
pivot.rotation_euler.z = 0;       pivot.keyframe_insert("rotation_euler", index=2, frame=121)
pivot.rotation_euler.z = math.pi; pivot.keyframe_insert("rotation_euler", index=2, frame=216)
cam.keyframe_insert("location", index=1, frame=121)
cam.location.y = -2.2;            cam.keyframe_insert("location", index=1, frame=216)   # closes in while arcing
```

### 2.5 Crane
```python
base = empty("crane_base", (5, -6, 0))           # key base.location for a tracking crane
arm = empty("crane_arm"); arm.parent = base; arm.location = (0, 0, 1.5)
cam.parent = arm; cam.location = (0, 4.0, 0)     # 4 m arm
arm.rotation_euler.x = math.radians(-10); arm.keyframe_insert("rotation_euler", index=0, frame=1)
arm.rotation_euler.x = math.radians(55);  arm.keyframe_insert("rotation_euler", index=0, frame=96)
```
Verified: the camera rises from about 0.8 m to 4.8 m. This is the same structure as the official Add Camera Rigs
crane (Arm Height/Length, [extension](https://extensions.blender.org/add-ons/add-camera-rigs/)), with no add-on and
no Python drivers.

### 2.6 Spiral descent (Follow Path)
```python
cu = bpy.data.curves.new("spiral", type="CURVE"); cu.dimensions = "3D"
sp = cu.splines.new("POLY"); N = 120; sp.points.add(N - 1)
for i in range(N):
    u = i / (N - 1); a = u * 2.5 * 2 * math.pi; r = 9 - 6.5 * u
    sp.points[i].co = (r * math.cos(a), r * math.sin(a), 12 - 10.8 * u, 1)
path = bpy.data.objects.new("spiral_path", cu); scene.collection.objects.link(path)
fp = cam.constraints.new("FOLLOW_PATH"); fp.target = path; fp.use_fixed_location = True
fp.offset_factor = 0.0; cam.keyframe_insert('constraints["Follow Path"].offset_factor', frame=1)
fp.offset_factor = 1.0; cam.keyframe_insert('constraints["Follow Path"].offset_factor', frame=216)
# then TRACK_TO onto the subject, added after Follow Path
```
The [manual](https://docs.blender.org/manual/en/latest/animation/constraints/relationship/follow_path.html)
documents Fixed Position mode with an animated Offset Factor 0..1. Any camera path a formula can describe works the
same way: S-curves, figure-eights, a rising helix.

### 2.7 Dolly zoom
```python
drv = cam.data.driver_add("lens").driver
drv.type = "SCRIPTED"
v = drv.variables.new(); v.name, v.type = "d", "LOC_DIFF"
v.targets[0].id = cam; v.targets[1].id = subject
drv.expression = "50 * d / 4.0"                  # lens_at_start * distance / distance_at_start
```
Verified: the camera tracks 4 -> 12 m while the lens goes 50 -> 150 mm. The expression is simple enough for
Blender's built-in evaluator, so it runs headless with no autoexec.

### 2.8 Handheld / shake
```python
for fc in fcurves_of(cam):                       # after keying rotation_euler once
    n = fc.modifiers.new("NOISE"); n.scale, n.strength = 18.0, 0.02
```
Animate `strength` per shot to bring shake in for chaos beats and keep it out of the waltz. Camera Shakify adds real
captured shakes, layerable with animatable influence. Version 0.5+ needs Blender 4.4+ and ships a `farm_script.py`
for non-interactive renders ([GitHub](https://github.com/EatTheFuture/camera_shakify)).

### 2.9 Lens as an animatable operation
`cam.data.lens` keys like any property, and `lens_unit = "FOV"` with `angle` sets the field of view directly
(verified: 0.9 rad = 37.26 mm). A zoom reads differently from a dolly because it changes framing without parallax
([StudioBinder moves](https://www.studiobinder.com/blog/different-types-of-camera-movements-in-film)).

---

## 3. Framing

### 3.1 Shot sizes
| Size | Frame bottom cuts at | Use | Source |
|---|---|---|---|
| EWS / ELS | subject small in frame | isolation, scale of location | [StudioBinder](https://www.studiobinder.com/blog/types-of-camera-shots-sizes-in-film/) |
| WS / LS | whole figure with space above and below | relation to surroundings | same |
| FS | head to toe | whole body plus some set; dance | same |
| MWS | about the knees | between full and medium | same |
| Cowboy | about mid-thigh | action and emotion together | same |
| MS | about the waist | buffer in dialogue | same |
| MCU | about the chest | face plus gesture | same |
| CU | face | emotion, reaction | same |
| ECU | part of the face or object fills frame | detail, intensity | same |

Hitchcock's framing rule says an object's size in frame should be proportional to its importance to the story at
that moment ([SBCC course handout](https://soma.sbcc.edu/users/DaVega/xNON_ACTIVE_CLASSES/FILMST_101/17_BIOS/Hitchcock/Hitchcock_Bio.pdf)).
Use it as the shot-size decision rule per beat.

### 3.2 `frame_shot`: place the camera from a shot size (verified)
Body landmarks as fractions of figure height come from the eight-head canon: chin 7/8, chest 6/8, navel 5/8,
crotch 4/8, knee 2/8 ([Wikipedia](https://en.wikipedia.org/wiki/Artistic_canon_of_body_proportions),
[Proko](https://www.proko.com/course-lesson/human-proportions-idealistic-figures/notes)). The cut heights and headroom
values below are my parameter choices derived from those landmarks, so tune them by eye.

```python
CUT = {"WS": -0.15, "FS": -0.04, "MWS": 0.25, "CS": 0.375, "MS": 0.55, "MCU": 0.72, "CU": 0.80, "ECU": 0.86}
HEADROOM = {"WS": 0.15, "FS": 0.05, "MWS": 0.05, "CS": 0.05, "MS": 0.04, "MCU": 0.03, "CU": 0.02, "ECU": -0.03}

def frame_shot(cam, base, height, size, azimuth_deg, lens, side=0.0):
    """side=-1/+1 puts the figure on the left/right third; 0 centres it."""
    cd = cam.data; cd.lens = lens; cd.sensor_fit = "HORIZONTAL"
    aspect = scene.render.resolution_y / scene.render.resolution_x
    vfov = 2 * math.atan(cd.sensor_width * aspect / (2 * lens))
    bottom, top = CUT[size] * height, height * (1 + HEADROOM[size])
    d = (top - bottom) / (2 * math.tan(vfov / 2))
    az = math.radians(azimuth_deg)
    fwd = Vector((-math.sin(az), math.cos(az), 0)); right = Vector((fwd.y, -fwd.x, 0))
    half_w = d * math.tan(vfov / 2) / aspect
    cam.location = Vector(base) - fwd * d + Vector((0, 0, (top + bottom) / 2)) - right * side * half_w / 3
    cam.rotation_euler = fwd.to_track_quat("-Z", "Y").to_euler()
    return d
```
Verified at 1280x720 for a 1.8 m figure on the left third:

| Shot | Lens | Distance | Head (v) | Frame bottom on cut (v) | Figure (u) |
|---|---|---|---|---|---|
| FS | 35 | 3.39 m | 0.954 | feet at 0.037 | 0.333 |
| MS | 50 | 2.18 m | 0.918 | 0.000 | 0.333 |
| MCU | 65 | 1.79 m | 0.903 | 0.000 | 0.333 |
| CU | 85 | 1.66 m | 0.909 | 0.000 | 0.333 |

This produces eye-level framing. For a low or high angle, raise or lower the camera and add a tilt. To frame a
group, use `camera_fit_coords` (3.4).

### 3.3 Lens conventions (full-frame 36 mm equivalents; Blender's default sensor width is 36 mm)
| Lens | Character | Typical use | Source |
|---|---|---|---|
| 14 mm | landscape, vast | establishing, overheads of halls and ballrooms | [wolfcrow](https://wolfcrow.com/the-most-used-focal-lengths-in-filmmaking-a-practical-look/) |
| 23-35 mm | wide: expands space, exaggerates depth, approaching subjects feel faster, hides shake | masters, tight rooms, moving camera among figures | [StudioBinder](https://www.studiobinder.com/blog/focal-length-camera-lenses-explained/), [wolfcrow](https://wolfcrow.com/the-most-used-focal-lengths-in-filmmaking-a-practical-look/) |
| 35-55 mm | standard, natural | mids and close-ups with a neutral feel | same |
| 85 mm | "beauty": face compression, background separation | emotional close-ups | [wolfcrow](https://wolfcrow.com/the-most-used-focal-lengths-in-filmmaking-a-practical-look/) |
| 70-200 mm | long: compresses space, flattens, exaggerates lateral motion and shake, "watched" feeling | stalking, crowds, chases seen from afar | [StudioBinder](https://www.studiobinder.com/blog/focal-length-camera-lenses-explained/) |

Keep the lens identical on both sides of a match cut. A cut with less than about 20 mm focal change at the same
angle reads as a jump cut ([Wikipedia, 30-degree rule](https://en.wikipedia.org/wiki/30-degree_rule)).

### 3.4 Composition helpers (native, verified)
- **Guides in the camera view:** `cam.data.show_composition_thirds`, `show_composition_golden`,
  `show_composition_golden_tria_a/b`, `show_composition_harmony_tri_a/b`, `show_composition_center`,
  `show_composition_center_diagonal`, plus `show_safe_areas`, `show_passepartout` and `passepartout_alpha` (all
  present in 5.2.3). They show in the live bridge session, not in Workbench renders.
- **Auto-framing:** `co, _ = cam.camera_fit_coords(depsgraph, flat_coords)` returns the location that frames all given
  points for the camera's current rotation (verified).
- **Screen-position QC:** `world_to_camera_view(scene, cam, point)` returns normalized (u, v, depth). Use it to assert
  thirds placement (u near 0.33 or 0.67), headroom (head v about 0.9), no frame edge cutting at a joint, and screen
  direction.
- **180-degree and 30-degree rules:** keep consecutive cameras on one side of the action line. Between two shots of
  the same subject, change the angle by at least 30 degrees or change the shot size clearly
  ([Wikipedia](https://en.wikipedia.org/wiki/30-degree_rule), [No Film School](https://nofilmschool.com/30-degree-rule-dps-editors)).
  Both are checkable from camera positions. The dance-to-reality match cuts break them on purpose: same angle, same
  size, different world.

### 3.5 Director's viewfinder tools
- **Inside Blender (live bridge):** Lock Camera to View plus fly/walk navigation lets the user operate a camera in
  the viewport. The official Add Camera Rigs extension adds Dolly, Crane and 2D rigs with widgets (v1.9.2, Blender
  4.2+, GPL-3). Its 2D rig and Aim need Auto Run Python Scripts
  ([extension](https://extensions.blender.org/add-ons/add-camera-rigs/)). Camerafly adds fly navigation to the dolly
  rig ([extension](https://extensions.blender.org/add-ons/camerafly/)).
- **Phone apps (for scouting real framing, outside our pipeline):** Cadrage (paid, iOS,
  [App Store](https://apps.apple.com/us/app/id793232740)), the Magic ViewFinder family
  ([App Store](https://apps.apple.com/app/id1481962177)), and Artemis XR on Vision Pro with virtual stand-ins
  ([App Store](https://apps.apple.com/app/id6502771664)). Higgsfield's Blender plugin drives the scene camera from a
  phone, but it runs on paid credits ([guide](https://rar.design/posts/higgsfield-blender-plugin-guide)).

---

## 4. Pacing

### 4.1 Shot-length conventions
| Context | Convention | Source |
|---|---|---|
| Classical Hollywood 1930-60 | average shot length (ASL) about 8-11 s | [Bordwell, "Intensified Continuity"](https://www.scribd.com/doc/310344009/Bordwell-Intensified-Continuity) |
| Modern films | ASL about 3-4 s by 2005 (secondary report of Cutting et al. 2010) | [phys.org](https://phys.org/news/2010-02-hollywood-movies-mathematical-formula.pdf), [PMC follow-up](https://pmc.ncbi.nlm.nih.gov/articles/PMC3485803/) |
| Action | fastest-cut genre, with ASLs as low as 2.7 s; Bordwell warns over-fast cutting of clumsy staging becomes hard to follow | [Bordwell](https://www.scribd.com/doc/310344009/Bordwell-Intensified-Continuity) |
| Dialogue | intensified continuity cuts fastest in shot/reverse-shot exchanges | same |
| Dance (Astaire) | long takes, wide, whole body in frame, 4-8 cuts per routine, no cutaways; the camera tracks or cranes with the dancers instead of cutting | [Mental Floss](https://www.mentalfloss.com/entertainment/movies/14-toe-tapping-facts-about-fred-astaire), [Ebert](https://www.rogerebert.com/?p=44184) |
| ASL caveat | one average hides the mix of short and long shots, so plan a distribution, not an average | [Cinemetrics](https://cinemetrics.uchicago.edu/article/5dcb488e-0f5c-4a5c-824b-a052518861ba) |

Applied to a dance -> reality structure: the dance cuts want fewer, longer, full-figure takes where the camera does
the work (orbit, crane, track). The reality cuts can run at action speed. The contrast between the two is itself
pacing.

### 4.2 Cutting to music
- Put a new shot on a downbeat, often one per bar or per phrase (8 or 16 beats). Keep motion inside the shot between
  cuts ([cursa CapCut guide](https://cursa.app/en/page/beat-based-editing-in-capcut-syncing-cuts-transitions-and-motion-to-music)).
- Treat cut density as a dial: one cut per bar is relaxed, per half-bar neutral, per beat dense
  ([suno.bi](https://suno.bi/blog/bpm-synced-cut-transition-method-sunomv-2026-en)). Cutting on every beat is the
  classic mechanical mistake (same source).
- Raise cut density a few beats before a section change, then land a hard cut on its first downbeat. Skipping an
  expected downbeat creates emphasis
  ([LBB](https://lbbonline.com/news/more-than-just-cutting-to-the-beat-the-nuance-of-editing-music-videos), [suno.bi](https://suno.bi/blog/bpm-synced-cut-transition-method-sunomv-2026-en)).
- For a waltz in 3/4, one bar lasts 3 x 60 / BPM seconds. Place markers on bar or phrase downbeats from the song's
  tempo map and snap cut frames to them.

### 4.3 Where to cut
- **Murch's Rule of Six:** emotion, then story, rhythm, eye-trace, the 2D screen plane and 3D space. Continuity of
  action ranks last ([UT wiki](https://wikis.utexas.edu/display/rtf318/Murch%27s+Rule+of+Six)).
- **Cut on action** at the moment of contact, for example as the hand touches the knob. Start the action in one shot
  and finish it in the next. An exit and the following entrance must match screen direction and rhythm
  ([Wikipedia](https://en.wikipedia.org/wiki/Cutting_on_action)).
- **Eye-trace:** cut when the viewer's attention is already where the next shot will put it
  ([PremiumBeat](https://www.premiumbeat.com/blog/when-and-where-to-make-the-cut-inspired-by-walter-murchs-in-the-blink-of-an-eye/)).
- **Seedance constraint:** a take is 4-30 s and a clay reference 2-30 s
  ([Seadanse spec](https://seadanse.com/tool/blender-to-seedance-2-5)). A 2-3 s cut is trimmed from a longer take.
  Render each cut's previs with handles, meaning the move continues about a second either side of the cut frames,
  and choose the exact cut point in the edit. That is also how cut-on-action overlap is built.

### 4.4 Match cut mechanics (verified)
A match cut keeps composition matched across the cut, carried by the action or subject. A graphic match keeps
shapes, colours or movement in the same place in frame ([Wikipedia](https://en.wikipedia.org/wiki/Match_cut)).
Three Blender patterns:

1. **Shared stage anchor (recommended).** Parent the cut's figures and camera to one empty and key it from the
   dance-set origin to the reality-set origin on the cut frame with CONSTANT interpolation. Measured
   camera-relative drift across the cut was 0.06 mm, which is float32 precision at a 1,200 m offset.
   ```python
   anchor = empty("stage_anchor", (0, 600, 0))                      # ballroom
   for o in (fury, partner, cam): o.parent = anchor
   anchor.keyframe_insert("location", frame=1)
   anchor.location = (0, 1200, 0); anchor.keyframe_insert("location", frame=cut_frame)   # gardens
   for fc in fcurves_of(anchor):
       for kp in fc.keyframe_points: kp.interpolation = "CONSTANT"
   ```
   The camera move runs continuously across the cut, so the reality shot inherits the dance shot's motion. That
   continuity is what makes the cut read as a glitch.
2. **Two scenes sharing one figure collection and one camera.** Call `reality.collection.children.link(FIGURES)` and
   set `reality.camera = cam`. Each scene holds only its own set. This mirrors Blender's Linked Copy scene
   ([manual](https://docs.blender.org/manual/en/latest/scene_layout/scene/introduction.html)).
3. **QC.** Compare `world_to_camera_view` (u, v) per figure on the last dance frame and the first reality frame,
   with the same lens on both sides (3.3), and fail the build above a set tolerance.

### 4.5 Shot/cut management tools
| Tool | What | Free | Fit |
|---|---|---|---|
| Native markers + `marker.camera` | cut list on the timeline, camera switching | yes | best for headless (2.2) |
| StoryLiner (WerwackFx, by Shot Manager's author) | shots, sequences, real-time NLE preview, Grease Pencil boards, OpenTimelineIO export; Blender 3.6-5.2 | from $1 (Light) to $99 | best if the user edits previs by hand ([Superhive](https://superhivemarket.com/products/storyliner), [BlenderNation](https://www.blendernation.com/2024/08/28/storyliner-a-non-linear-real-time-shot-editing-environment-for-previz-and-storyboarding/)) |
| Shot Master | shot list, one-click camera-to-marker binding, per-shot batch render; Blender 4.0-5.2 | $15 | UI convenience ([Superhive](https://superhivemarket.com/products/shot-master)) |
| Camera Configurator | per-shot camera, rig and keys; presets Dolly/Orbit/Crane/Handheld/FPS/Drone/Static; JSON shot import/export; Blender 4.3-5.1 | $10 | closest to a shot-list-JSON workflow, but the format is undocumented ([Superhive](https://superhivemarket.com/products/camera-configurator)) |
| Ubisoft Shot Manager | shot entity, storyboard mode; unmaintained, 2.93/3.3 only | yes | no ([GitHub](https://github.com/ubisoft/shotmanager)) |
| Storyboard & Animatic add-on | plane + camera per panel, marker binding, marker list export | yes | low ([docs](https://edwardswhite.gitbook.io)) |

---

## 5. Director/cinematography skills, MCPs, repos, catalogues

### 5.1 LLM-writes-camera projects (patterns to steal)
| Project | Pattern | Code | Take |
|---|---|---|---|
| FilmFlow (2026) | Interpreter (intent) -> Scout (opening viewpoint) -> Director (concurrent atomic operations with explicit timing) -> Critic (renders, reviews composition, execution and timing, revises) in Blender; 22 named operations; CinemaBench of 150 Blender scenes | coming soon | **Adopt the architecture.** It matches our setup: Claude plans, the bridge or a headless render executes, Claude reviews stills. The operation list is our library spec ([paper](https://huggingface.co/papers/2610.30753), [project](https://visionary-laboratory.github.io/Filmflow/), [news](https://aiweekly.co/alerts/sjtu-shanghai-ai-lab-open-filmflow-for-3d-camera-shots)) |
| CinemaTraj (2026) | LLM agent + 3D scene graph; splits a prompt into a sequence of parametric primitives (dolly, orbit, crane, pan, tilt, zoom, arc), collision-optimized | project page | Ground the plan in scene data: give Claude figure and set positions as data, not prose ([arXiv](https://arxiv.org/abs/2607.26910), [project](https://cinematraj.github.io/)) |
| GenDoP / DataDoP (ICCV 2025) | Auto-regressive trajectory generator; about 29K real shots captioned for movement and for directorial intent | Apache-2.0, weights on HF | Mine DataDoP's two caption styles for Director's Plan wording ([GitHub](https://github.com/3DTopia/GenDoP), [arXiv](https://arxiv.org/pdf/2504.07083)) |
| ChatCam (NeurIPS 2024) | GPT-4 decomposes compound requests; CineGPT generates; anchors to scene objects; about 1,000 Blender text/trajectory pairs | research | Same decomposition pattern ([NeurIPS](https://proceedings.neurips.cc/paper_files/paper/2024/hash/61dad41cb106aef1154a82965f42df0e-Abstract.html)) |
| E.T. + DIRECTOR (ECCV 2024) | Camera trajectories paired with character trajectories; captions describe the camera relative to the character | research | Caption template "camera <move> while <character action>" ([project](https://www.lix.polytechnique.fr/vista/projects/2024_et_courant)) |

### 5.2 Programmatic shot-grammar catalogues
| Catalogue | Contents | Access |
|---|---|---|
| CameraBench (NeurIPS 2025) | Taxonomy built with cinematographers: object-, ground- and camera-centric frames; translation, rotation, zoom, arc, steadiness, side and lead tracking; about 3k expert-labelled clips | [project](https://linzhiqiu.github.io/papers/camerabench), [HF](https://huggingface.co/datasets/syCen/CameraBench), [GitHub](https://github.com/sy77777en/CameraBench) |
| FilmFlow's 22 operations | Executable operation list (section 1) | [paper](https://huggingface.co/papers/2610.30753) |
| DataDoP | about 29K shots with movement and directorial-intent captions | [GitHub](https://github.com/3DTopia/GenDoP) |
| ShotBench / ShotQA | 3.5k expert QA over shot size, framing, angle, lens, lighting, composition and movement | [arXiv](https://arxiv.org/html/2506.21356v2), [project](https://vchitect.github.io/ShotBench-project) |
| MovieShots | 46k trailer shots, 5 scale classes, movement static/motion/push/pull | [project](https://movienet.github.io/projects/eccv20shot.html) (URLs only) |
| StudioBinder | Movement guide with the storytelling purpose of each move; shot sizes; free shot-list template | [moves](https://www.studiobinder.com/blog/different-types-of-camera-movements-in-film), [sizes](https://www.studiobinder.com/blog/types-of-camera-shots-sizes-in-film/), [template](https://studiobinder.com/download-free-shot-list-template) |

### 5.3 Claude Code / agent skills
| Skill | Take |
|---|---|
| Local `cinematic-director` | Already our Director's Plan. Extend it with the operation vocabulary, a shot size, lens and third for each key frame, and the pacing rules in section 4. No new skill is needed. |
| Seadanse Agent Skill | Free zip that drives Blender over MCP from Claude Code with five camera presets; renders on paid Seadanse credits. Read it for presets and clip specs only ([page](https://seadanse.com/tool/blender-to-seedance-2-5)). |
| osidemedia/higgsfield-ai-prompt-skill | MIT; `higgsfield-camera`, `higgsfield-motion`, `higgsfield-seedance-2-5`, `vocab.md` and a Seedance prompt linter ([GitHub](https://github.com/osidemedia/higgsfield-ai-prompt-skill)). Mine it for Seedance camera wording. |
| inferen-sh storyboard-creation | Useful continuity checklist (180-degree rule, match on action, eyeline, screen direction) and shot-list fields, but tied to the hosted inference.sh CLI ([GitHub](https://github.com/inferen-sh/skills/blob/HEAD/guides/video/storyboard-creation/SKILL.md)). Copy the checklist only. |
| furkantokkan/agent-foundry camera-cinematography | MIT; Blender-over-MCP camera skill ([listing](https://www.skillsdirectory.com/skills/furkantokkan-camera-cinematography), [source](https://github.com/furkantokkan/agent-foundry/blob/main/plugins/blender-texture-foundry/skills/camera-cinematography/SKILL.md)). Thin: 5 moves with an emotion each, a 4-row lens table, a DoF note, no shot sizes, no pacing, no code; its three reference files are 5-15 lines each. Aimed at product and lookdev stills. Three points worth copying into our checklist: start a crane-up reveal "covered" (the subject hidden at frame one); check framing at the start, middle and end of every move; no tangents where shapes meet the frame edge, plus lead room. Don't install it. Section 3 supersedes the rest. |
| Joey's five skills (@joeysnoisygroup, Oct 2026) | Free download skill files ([blog](https://higgsfield.ai/@joeysnoisygroup/blogs/all-my-claude-skills-for-better-prompting)); Shotcaller file read from the local copy, the other four not downloaded. **Shotcaller v1** (full comparison in section 7) writes Seedance 2.0/2.5 prompts on a fixed 16-slot structure. Three slots bear on camera work: a *geometry map* of who stands where, a *first frame*, and *lens locks in FOV degrees*. A further slot holds *timecoded action*. Before writing, it runs a pre-prompt check of references, scene, camera, audio and runtime, and it splits anything over the runtime cap (2.5 = 30 s, 50 references). Worth taking: state the lens in degrees of full-frame diagonal field of view, which Shotcaller's table uses (section 7.3) and which we can compute exactly from each previs camera's focal length, and describe the geometry map from figure positions. **Motiondojo** (Higgsfield Genjutsu only, paid) has a "Camera Copy" mode that carries only a reference clip's camera path into a new scene, which confirms the clay-pass idea. Castkit, Scenecraft and Story Bible Builder cover characters, sets and canon, outside this scope. |
| nolanx-ai shot-size-and-angle-language | Shot-size, angle and coverage selection rules ([repo](https://github.com/nolanx-ai/nolanx.ai)). Minor, since section 3.1 covers it. |
| thepromptindex camera-movement tag | 13 skills, mostly "in the style of" cinematographers, with no repos shown ([index](https://www.thepromptindex.com/skill-database.php?tag=camera-movement)). Skip. |
| anthropics/skills | No film, previs or Blender skill ([GitHub](https://github.com/anthropics/skills)). |

### 5.4 MCPs for Blender
| Server | Take |
|---|---|
| MCP for Blender (ahujasid, formerly blender-mcp) | `execute_blender_code` + `look` (camera views, frame strips); Blender 3.0+; MIT; unauthenticated socket, telemetry on by default, 2026 CVEs ([GitHub](https://github.com/ahujasid/blender-mcp), [comparison](https://www.strayspark.studio/blog/official-blender-mcp-server-comparison-2026)). `look` is its only addition over our bridge, and headless stills already cover it. Skip. |
| Blender Lab MCP (official) | Free, Blender 5.1+, runs LLM code unguarded ([blender.org](https://www.blender.org/lab/mcp-server/)). Revisit only if the file-watcher bridge becomes a burden. |
| Higgsfield Bridge | Hosted, account-bound, paid ecosystem ([Higgsfield](https://higgsfield.ai/blog/higgsfield-blender-plugin)). Skip. |

---

## 6. Camera add-on inventory (all reproducible natively; none needed)

| Add-on | Moves | Price | URL |
|---|---|---|---|
| Add Camera Rigs (official) | Dolly, Crane, 2D rigs | free | [extensions](https://extensions.blender.org/add-ons/add-camera-rigs/) |
| Camerafly | fly navigation for the dolly rig | free | [extensions](https://extensions.blender.org/add-ons/camerafly/) |
| Camera Shakify | captured real shakes | free | [GitHub](https://github.com/EatTheFuture/camera_shakify) |
| Camera Aspect Ratio Guides | thirds, golden, diagonal and harmonious overlays; Blender 5.0 | free | [extensions](https://extensions.blender.org/add-ons/camera-aspect-ratio-guides/) |
| Camera Configurator | Dolly/Orbit/Crane/Handheld/FPS/Drone/Static | $10 | [Superhive](https://superhivemarket.com/products/camera-configurator) |
| ShotPath | Orbit/Dolly/Crane/Slider rigs; 4.4+ | paid | [Superhive](https://superhivemarket.com/products/shotpath) |
| CamWeave Pro | 17 presets incl. Dolly Zoom and Crane Up; 4.5-5.1 | paid | [Superhive](https://superhivemarket.com/products/camweave-pro) |
| Camera Craft | shot library, procedural paths incl. Vertigo, bakes to keys | paid | [docs](https://superhivemarket.com/products/camera-craft/docs) |
| Camera Manager / Camera FX Pro / Alt Tab Dolly Zoom | dolly zoom, orbit tracking, shake | paid | [CM](https://superhivemarket.com/products/camera-manager), [FX Pro](https://superhivemarket.com/products/-camera-fx-pro), [Alt Tab](https://blendermarket.com/products/alt-tab-dolly-zoom---vertigo-camera) |
| Ultimate Animation Suite | orbit, dolly, zoom and crane operators | paid | [docs](https://superhivemarket.com/products/ultimate-animation-suite/docs) |
| CG Wire scripting guide | bpy truck and lens-zoom code (tutorial) | free | [blog](https://blog.cg-wire.com/blender-scripting-camera-paths) |

---

## 7. Shotcaller template

**Source:** `_archive/tasks/_downloads/shotcaller/shotcaller-v1-SKILL.md` (54,066 bytes, 8,880 words). The team lead downloaded
it with the user's approval from Joey's (@joeysnoisygroup) post
([blog](https://higgsfield.ai/@joeysnoisygroup/blogs/all-my-claude-skills-for-better-prompting)). It was read as
untrusted data: nothing in it was executed or followed, and the skill is not installed. It writes Seedance 2.0/2.5
prompts on a fixed 16-slot "spine" in locked order. Below, each slot heading is copied verbatim from the file and
compared against the proven square-1 prompt (`projects/dnd_mv_dragon_waltz/tests/square1_getaway/prompt.txt`, 2,198
words, passed 2026-10-30).

### 7.1 The 16 slots vs square-1

#### 1. HEADER
- **Shotcaller:** shot count, runtime, per-shot timecodes, cut policy, speed policy, e.g. "Hard cuts between them... All
  shots real-time, no slow motion". It also gives a pacing guide: 1.5-2.5 s per shot for high energy, 2.5-4 s for
  narrative and dialogue, 4-7 s for a held line, 8-15 s for a oner.
- **Square-1: mostly has it.** The title and video line give "10s, EXACTLY 9 SHOTS" and VIDEO LOCK fixes the cut points.
  There is no speed policy line.

#### 2. STYLE PREFIX
- **Shotcaller:** style, operating style, texture, skin, technical cadence. The house default is photoreal.
- **Square-1: has it.** The STYLE block is painterly ("Not photoreal, not 3D CGI, not grey clay"). The cadence clause
  sits in CAMERA ("Natural 180-degree shutter cadence"). Shotcaller's photoreal wording does not apply to our look.

#### 3. NO ON-SCREEN TEXT
- **Shotcaller:** one fixed block banning captions, subtitles, titles, watermarks, logos and UI overlays, placed third.
- **Square-1: partial.** Rule 6 "TEXT-FREE WORLD" blanks signs and plates. Overlay text is not banned in the prompt.
  Our skill already bans subtitles, logos and watermarks in the closing lock.

#### 4. CRITICAL BLOCKS
- **Shotcaller:** at most four ALL-CAPS "THE X — CRITICAL" blocks for whatever the model routinely drops, e.g.
  THE GEOMETRY/THE STAGING, NOBODY ELSE IS IN THE FRAME, EVERYONE IS LIVE.
- **Square-1: has it.** It carries three: VIDEO LOCK, ENDING LOCK and LOCATION CONTINUITY.

#### 5. ASSETS
- **Shotcaller:** one line per reference: tag, permanent identity, voice, a "THIS SCENE" clause, fidelity assertion;
  heights in cm; scoping lines for non-character references ("Controls geography, materials, and light direction only").
- **Square-1: has it, in two places.** ACTIVE REFERENCES carries role and scoping ("Camera angle not inherited") and
  CHARACTERS carries identity. Heights in cm conflict with our rule that heights go in words (skill, Inputs 4).

#### 6. GEOMETRY MAP
- **Shotcaller:** absolute lateral position of each subject, what is off-frame where, depth plane per subject and which
  planes are sharp, vertical relationships. Directions are labelled screen-relative or character-relative.
- **Square-1: partial.** Rule 2 "SEATING, LHD" fixes driver front-left and passenger front-right. There is no
  per-staging lateral and depth map; in a video job the clay clip carries it.

#### 7. FIRST FRAME
- **Shotcaller:** what is already happening at frame one, "No empty establishing hold".
- **Square-1: new.** VIDEO LOCK's frame-for-frame rule implies it, but no line describes frame one.

#### 8. OPTICS
- **Shotcaller:** a lens lock per shot, "Degrees first, mm in brackets. The model snaps to degrees", e.g.
  `LENS LOCK SHOT 1 = 47° (50mm)`. Unusual angles get a "defense battery" sentence. Spherical by default,
  anamorphic opt-in.
- **Square-1: new as degrees.** It says only "lens locked within each cut" plus an anamorphic character.

#### 9. CAMERA
- **Shotcaller:** one physical register per prompt from a four-row table. Locked-off is 0° cant with a oner or 1-2
  cuts. Gentle handheld is 3-10° with 3-5 cuts at 2.5-4 s. Heavy handheld is 12-25° with 4-6 cuts at 1.5-2.5 s.
  Violent handheld is 25-45° with 4-6 cuts at 1.5-2 s. Dialogue defaults to locked-off or gentle.
- **Square-1: has it.** All camera work is deferred to [Video1]. There is no register word.

#### 10. LIGHT & COLOUR
- **Shotcaller:** direction, quality and temperature, never fixture names; colour as three bands of roughly 70/20/10,
  each naming a source in frame.
- **Square-1: has it.** LIGHTING and COLOR are both sourced (low sun, headlights). It has no percentage bands.

#### 11. ATMOSPHERE
- **Shotcaller:** air written as full-frame density through named depth planes. No fog or volumetric shafts as
  dressing; visible vapour only where something in frame makes it.
- **Square-1: partial.** Its vapour is already sourced (tire smoke, dust, heat shimmer in PHYSICS), which matches
  Shotcaller's source rule. There is no density statement.

#### 12. ACTION TIMING
- **Shotcaller:** timecoded beats with hard cuts inline. Every visible body gets an action in every beat, across four
  motion layers: character, micro, environment, camera.
- **Square-1: has it.** SHOT 1 to SHOT 9 carry in and out times, e.g. "SHOT 8 — 7.0-7.79s".

#### 13. PHYSICS
- **Shotcaller:** the chain mass, contact, deformation, rebound, secondary lag, contact shadow, "nothing floats,
  nothing slides".
- **Square-1: has it.**

#### 14. ACTING
- **Shotcaller:** blinking, brow matched to each line, stated eyeline targets.
- **Square-1: absent.** That is low-stakes for a sunglasses driving shot, but it matters for the dance and dialogue
  cuts.

#### 15. AUDIO
- **Shotcaller:** diegetic sound named by surface; a long music-suppression tail; dialogue restated verbatim with its
  delivery.
- **Square-1: has it.** Sound design, timed SFX, "No music, no dialogue". Shotcaller's three-times verbatim dialogue
  conflicts with our rule "Dialogue never repeated elsewhere in the prompt (it burns in subtitles)".

#### 16. LOCKS
- **Shotcaller:** a positive ordered chain of what must hold, then a photoreal skin tail.
- **Square-1: has it.** HOLD FOR THE FULL TIMELINE is a positive chain. The skin tail is photoreal-specific, so skip it.

### 7.2 What is new for us
| Item | Shotcaller | Our skill today |
|---|---|---|
| Geometry map | a per-staging line: lateral, depth, vertical, off-frame, labelled directions | a seating rule only |
| First frame | one line on what is already moving at frame one | none |
| Lens in degrees | `LENS LOCK SHOT n = X° (Ymm)` per shot, plus a defence line for unusual angles | "lens locked within each cut" |
| Pre-write check | seven lines in chat (references, version, scene, dialogue, camera register and lens range, audio, runtime and shot count) then "Run it?"; approved prompts are revised in full without a new check | "Inputs (ask only for what is missing)" plus a pre-delivery parity check; nothing shown to the user before writing |
| Runtime split | past the cap (2.0: 15 s and 9 references; 2.5: 30 s and 50 references), or two camera vantages on one action, becomes two prompts; past 15 s on 2.5, state the shot budget | Duration item prefers one 30 s job; no split rule |

Also relevant to section 4: the HEADER pacing guide and the camera-register cut counts are a second published source
for shot-length conventions, consistent with Bordwell's figures.

### 7.3 The FOV convention, checked
Shotcaller's degree values are **diagonal field of view on a full-frame (36 x 24 mm) sensor**: 2·atan(21.63 / f).
Computed: 16 mm = 107.0°, 24 mm = 84.1°, 35 mm = 63.4°, 50 mm = 46.8°, 85 mm = 28.6°, 135 mm = 18.2°, 200 mm =
12.3°, 300 mm = 8.2°, matching its table rows 107/84/63/47/29/18/12/8. Horizontal FOV, which Blender's `angle`
reports with a horizontal sensor fit, is smaller (50 mm = 39.6°). Our previs cameras use a 36 mm sensor width, so
each shot's lens line is `round(degrees(2 * atan(hypot(36, 24) / 2 / cam.data.lens)))` from the camera that rendered the
clay clip. That makes the degree figure exact rather than guessed.

### 7.4 Proposed lines for `.claude/skills/seedance-prompt-writing/SKILL.md` (not applied)
Add under Parity check, each as its own test against the square-1 baseline, since square-1 is a proven prompt and the
2026-10-30 lesson changes one variable per step:

1. **Lens in degrees:** every shot carries `LENS LOCK SHOT n = <D>° (<f>mm)`, degrees first, where D is the full-frame
   diagonal 2·atan(21.63/f) of the previs camera that rendered the clip. Add one sentence defending anything wider than
   84° or longer than 29° ("a LONG lens: compressed, background close and soft, not wide-angle").
2. **Geometry map:** one GEOMETRY MAP line per staging, written from the previs figure positions and never invented:
   each figure's screen-left, centre or right position, its depth plane, what is off-frame and where, and turns labelled
   screen- or character-relative.
3. **First frame:** one FIRST FRAME line stating what is already moving in the clay clip's first frame; no empty
   establishing hold.
4. **Pre-write check:** before writing, show the user references, mode, scene, camera and lens range, audio, runtime
   and shot count in chat and wait for the go; tweaks to an approved prompt come back as the full revised prompt with
   no new check.
5. **Runtime split:** anything past 30 s (2.5) or two camera vantages on one action is two jobs, and the header states
   the shot budget.

Not proposed, because each conflicts with a standing rule: heights in cm (ours: in words), dialogue restated three
times (ours: never repeated), "No aspect ratio" (ours: the final-output 16:9 line), and the photoreal style prefix and
skin tail (ours: painterly).
