# Pre-vis: set.json

## set.json (per scene): set plus staging

```json
{
  "boxes": [
    {"name": "floor", "dims": [6, 8, 0.02], "loc": [0, 0, -0.02], "colour": "grey_light"},
    {"name": "wall_back", "dims": [6.3, 0.15, 2.6], "loc": [0, 4.075, 0], "colour": "grey"},
    {"name": "door", "dims": [1.0, 0.08, 2.1], "loc": [1.6, 3.96, 0], "colour": "grey_dark", "movable": true},
    {"name": "table", "dims": [1.6, 0.8, 0.75], "loc": [-1.4, 2.2, 0], "kind": "box", "rot": 0}
  ],
  "marks": {"fynn": {"loc": [-0.6, 0.5], "facing": 90}, "bronson": {"loc": [0.6, 0.5], "facing": -90}},
  "line": ["fynn", "bronson"],
  "travel": {"fynn": "right"},
  "blocking": {"sh030": {"bronson": {"parts": {"head": [20, 0, 0]}, "facing": -60}}},
  "shots": {"sh020": {"azimuth": 30}, "sh030": {"azimuth": -30, "subjects": ["bronson"]}}
}
```

- **Units and axes.** Metres, Z up, origin on the floor.
- **Shared with blender-blockout.** Top-level keys other than those shown here, and box keys other than name, dims,
  loc, kind, rot, colour, movable and far, are the blockout's (`lights`, `emissive`, `world_rgb`, `seat`, box `becomes`).
  Pre-vis ignores them. The `shots` overrides stay strict: setting a plan-owned key there is refused. The blockout
  ignores pre-vis's `reference` block (below).
- **boxes.** `dims` is x, y, z, and `loc` is the bottom centre (the toolkit's `P.prop`). `kind` is box, cyl, cone or
  sphere. `rot` is degrees about Z. `colour` is `grey_dark`, `grey`, `grey_light` (default) or `[r, g, b]`.
  `movable: true` keys the box at every block so a hook may move it. `far: true` marks far scenery (a horizon, a
  distant tower, a ground hundreds of metres wide): it is in every picture but left off the floor plan, which then
  frames the action. Every box needs its own `name`; a name used
  twice, or one an object already in a scene holds, exits 2.
- **Leave the camera-side wall out**, as on a stage. A 4th wall blocks every camera that stands outside the room,
  and the audit names it as the blocker. A shot camera outside the footprint of all set boxes gets an audit warning,
  "camera outside the set bounds (x, y); wall cheat", which is also listed under Cheated in BUILD_NOTES. It is a
  disclosed cheat, not a problem, so it does not block the animatic.
- **marks.** Required: one per character in the scene, all of them in the cast. `loc` is [x, y] or [x, y, z]. `facing`
  is the heading in degrees: 0 toward -Y (the default camera), 90 toward +X, -90 toward -X, 180 toward +Y.
- **line.** The two characters the action line runs between.
- **travel.** `{name: "left"|"right"}` gives the screen direction a journey must keep.
- **blocking.** `{shot id: {name: {loc, facing, scale, parts, to, keys}}}` places a character at that shot's first
  frame. Figures are blocks: `parts` is ignored (noted). `keys` (a list of `{t: 0..1 of the shot, loc, facing, tilt:
  [x, y] deg, scale}`) moves the block through the shot, eased between keys: every journey and action the beats give
  (a leap, a dip, a fall, a lift, a throw, a spin). `to` ([x, y, z]) is a linear path to the shot's last frame (a
  vehicle at cruising speed). Either makes the shot live. Blocks move; limbs are never keyed (director 2026-11-03).
- **shots.** Per-shot camera placement and exceptions: `azimuth` (degrees; 0 means the camera is on -Y looking +Y, 90
  means it is on +X looking -X), `aim` (a name or [x, y, z]), `loc` ([x, y, z]), `subjects`, `push`, the camera
  move keys `to` ({loc, aim}: the camera at the shot's last frame), `keys` (waypoints `{t, loc, aim}`, eased), `follow` (a character: the aim stays on it), `ride` (a character: the camera is parented to it
  and travels its path), `live` (a HOLD shot whose content moves), `enters` (the main subject comes into frame:
  judged on the last frame) and `detail` (hands, feet, a thing: the face is out of frame by design, so the eye is not
  checked; listed under Cheated), plus the toolkit's audit exceptions `cross`, `pov`, `travel`, `justify`. The plan owns size, lens, height, dur and intent;
  setting them here is refused.

### reference (optional): the set built from a location still

```json
"reference": {
  "image": "refs/location_ballroom.png",
  "anchor": {"box": "door", "axis": "z", "metres": 2.1, "note": "double door, head height x1.05"},
  "camera": {"loc": [0, -7.5, 1.6], "aim": [0, 1.0, 1.2], "lens": 28},
  "kept": ["three arched windows on the back wall", "raised dais stage right"],
  "simplified": ["chandeliers omitted", "colonnade reduced to four columns"]
}
```

The scene's generated location still has its own scale, scope and architecture. This block records how the set was
built from it, and the run proves the result with a match frame.

- **image.** The still's path, relative to the folder of the file that holds the set (set.json, or the plan for a
  `## Set` block), or absolute.
- **anchor.** The one thing in the still whose real size is known, which fixes the set's scale. `box` names a
  `boxes` entry and `metres` is its real size. `axis` is `x`, `y` or `z` (default `z`), the box's own `dims` axis.
  `note` is optional free text saying how the size was read off the picture.
- **camera.** Claude's estimate of the still's camera in set coordinates. `loc` is [x, y, z]. `aim` is a box name
  (its centre), a character with a mark (its eye) or [x, y, z]. `lens` is mm on the house 36 mm horizontal sensor,
  1-5000, Blender's lens field range. Below 1 mm Blender clamps to 1 without a word, so the stamp would name a lens
  the render did not use.
- **kept, simplified.** Free-text lists of what the set keeps from the still and what it drops or reduces. Both are
  required and may be empty.
- **lines** (optional). A line drawing of the still: an RGBA PNG at the still's size, transparent except its lines
  (`draft_set.py` writes one as `lines_still.png`). Path rules as for `image`.
- **Contract.** `image`, `anchor` (`box`, `metres`), `camera` (`loc`, `aim`, `lens`), `kept` and `simplified` are
  required; `lines` is optional. An unknown key anywhere in the block, a missing required key, a lens outside 1-5000
  mm, or an `aim` that names no box or mark exits 2 with the key named.
- **Audit** (in `audit.json`, lines prefixed `reference:`). These are problems that refuse the animatic: the image
  file is missing or Blender cannot read it; the anchor box is not in `boxes`; the anchor box's dim on `axis` differs
  from `metres` by more than 0.02 m; a `lines` file is missing, unreadable or not the still's size. A reference camera
  outside the set footprint is a warning, worded like a shot camera's ("camera outside the set bounds (x, y); wall
  cheat") and listed under Cheated in BUILD_NOTES.
- **Match frame.** The run renders the grey set alone, without mannequins, from the reference camera at the first
  shot's frame. The render is 1280 wide, or the still's width if that is smaller, with the height from the still's
  aspect. `match_frame.png` is a stamp strip naming the anchor ("scale: door z = 2.10 m") and the camera over three
  panels at equal height: the still, the grey render, and a 50/50 blend of the two. With `lines`, a fourth panel shows
  the grey render with the still's lines laid over it by their alpha, and the stamp ends "| lines": where the set
  and the still disagree, the lines miss the grey edges. The panels are tiled like the contact sheet. `match_frame.json` holds the image path as written here, the resolved path, the image and render
  sizes, the camera with its aim point, and the anchor with the measured box size. Both are written whenever the
  still is readable, also on a refused run, so the set can be iterated.
- **BUILD_NOTES `## Match frame`** lists the image, the anchor line, the camera line, Kept, Simplified and a
  Looked-at line. The agent fills the Looked-at line after opening `match_frame.png` and before registering.
