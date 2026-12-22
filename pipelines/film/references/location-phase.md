# The location phase (Storyboard and Assets)

## The location phase (Storyboard and Assets)
Director 2026-11-04: a location runs golden image -> set -> plates -> conform. Building the set from the golden image
(item 2) is how a location starts; conforming the set to the plates (item 4) is how each shot is corrected after.
1. **Golden set image (Storyboard: the stills).** Each location gets ONE generated set image in the approved look, empty of people and
   creatures. It is the place's canon: what it is made of, how big each mass is, what stands where. File:
   `stills/<sid>/vNNN/golden_<location>.png` in the approved stills folder; `fp location <p> add <location> --plate <it>`
   records it in the bible (the bible's location "plate" IS the golden set image; a place already there in words takes it with
   `fill`), and the pre-vis set file's
   `reference` block names it. It is never sent to the video model: the per-shot plates are.
2. **Build the set from it (Assets: the pre-vis).** The blockout set is built from the golden image: masses, scale
   from one known-size object, the image's camera solved (`scripts/film_production/draft_set.py`, then blender-previs
   "Set from reference" and its match frame). From then on the set is a stage: shot cameras are placed on it and the
   characters' paths are animated across it. Close the set in every direction a shot camera will see.
3. **Paint one plate per shot camera (Assets: the plates).** The blockout-plate workflow (next section) paints each shot's plate
   from the blockout's depth from that camera.
4. **Conform the set to the plates (Assets: the plates).** One golden image shows the place from one camera only; every
   other shot sees parts it never showed, and that shot's plate paints its own version of them. Where a plate and the
   blockout disagree about a mass, the set is adjusted to the plate with the shot camera held fixed, so the same blocks
   stay matched in frame to the painted image. Conform changes set masses only (heights, footprints, added or removed
   buildings, steps, an invented tower). Cameras, cuts, timing and figure paths are locked: the guide is re-rendered,
   not re-animated. The exception is a figure that touches a changed mass (a landing on steps, a hand on a wall): that
   key is re-set and the blockout audits (contact, intersections, ground) prove it.
   - One camera cannot tell a nearer, smaller block from a farther, bigger one: the plate's estimated depth and any
     other shot that sees the same mass decide.
   - Two shots' plates disagree about one mass: the golden image decides; if it does not show the mass, the director
     does, and the answer goes into the set file.
   - Plate and blockout already agree (the bridge at 0.8): no conform, the step is skipped.
   - Conformed masses render as the next blockout version, which the director re-approves as "same cameras, set
     conformed to the plates" from a side-by-side. Written as a `conform` block in the blockout's `set.json` ("Conform geometry" below).
   - Approving the conform version supersedes the earlier blockout, and every job cut from it drops to history
     (ledger rule): re-slice and re-add the jobs. Conform therefore runs BEFORE any job of the scene is sliced; the refs
     version is registered after the conform version is approved, so the plates are approved with it.
   - Tooling: the disagreement check is by eye today (the workflow's edge overlay and wipe). An automatic disagreement
     map (the plate's estimated depth minus the blockout's depth, same camera) is planned, not built.

## Conform geometry: where it is written
Director 2026-11-04: in a `conform` block in the blockout's own `set.json`; the approved pre-vis is never touched.
The blockout runner applies it right after the scene's `build_set` hook (`L.apply_conform`, `scripts/blender/blockout_lib.py`):
```json
"conform": {"hide": ["ENV_cy_hall_window_", "ENV_cy_step_"],
            "boxes": [{"name": "CNF_hall_front", "min": [-24.6, -5990.8, 0.0], "max": [24.6, -5988.0, 10.6],
                       "becomes": "the white marble dance hall front", "like": "^ENV_cy_hall$"}]}
```
- `hide`: name prefixes of built objects the conform replaces; they are removed from the build (a prefix that matches
  nothing is refused).
- `boxes`: the same shape as the plate workflow's set additions (`name`, `min`, `max` in world metres, corners in either
  order), plus `becomes` (required: the hand-off sheet and the plate's layout draft read it) and `colour` [r, g, b] or
  `like` (a regex of a built object whose material it shares). So an approved additions file moves into the block as
  it is, plus `becomes` and `like`/`colour` on each box.
- The hand-off sheet's Choices records the conform (boxes added, objects replaced). Rebuild into the next blockout
  version; the plate workflow then reads the conformed .blend with no additions file.
- Proved 2026-11-04: the plaza hall additions as a conform block on a copy of s01 blockout v3 reproduce the additions
  test's sh130 depth pixel for pixel; the blockout smoke test still delivers with no conform block.
