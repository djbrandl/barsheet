# Craft: look plates (lens and light) and their text locks

Used in Storyboard and Assets, and by the prompt in Shots. Local renders are Krea 2 on the director's go (`pipelines/film/05-location-sheets/plate-workflow.md` for one plate per shot).

## The principle

The video model copies what it SEES in a reference far more than what it READS in a prompt. So:

1. Bake the look into the images: the lens into the location images, the light into lighting plates.
2. Hand the model only the slice of each image it needs, with one scoped line (`pipelines/film/references/craft/reference-scoping.md`).
3. Back each image with a short text lock, reused word for word in every prompt.

Prompts are written in English. Inside prompts describe the look. Never write a camera, lens or film-stock brand name: a product name invites its logo into the picture.

## Ask first

- What is being made: a location image, a lighting plate, a lock?
- The scene: script passage, mood, time of day, the main light source in the world.
- What already exists: golden images, plates, approved frames.

## Lens: pick it before the shot

Design the place in whatever model handles that design best (hard-surface sets often need a cleaner one), then pass it through the look model so the lens character is in the frame. The video model reads those traits and carries them into the video. Here the lens profile goes into the golden set image (Storyboard) and every per-shot plate (Assets).

| Job | Focal length |
|---|---|
| Location or establishing | 24 mm (about 84 degrees diagonal) |
| Location with a hero object or depth layers | 35 mm (about 63 degrees) |
| Tight interior, corridor, vehicle | 40 mm (about 57 degrees) |
| A face | 50 or 85 mm. Never 24 mm |

**The lens profile.** Write every trait as visible evidence, never as an adjective:

- **Bokeh:** elongated vertical oval highlights, named on what they sit on (lamp bulbs, a wet floor, window glow).
- **Focus:** one named focus point, the camera 1 to 3 m from it, lens wide open, and the layers that melt away named.
- **Edges:** soft focus fall-off toward the frame edges and a slight barrel bend.
- **Flare:** one restrained horizontal streak off one named bright source; blue for a cool source, warm orange for tungsten or fire. A plate with a blinding flare cannot drive a scene.
- **Texture:** real film grain; a tungsten-balanced fast stock (500-speed) for night and interiors, a daylight-balanced medium stock (250-speed) for day.
- **Frame:** a three-quarter angle, the camera to one side looking diagonally into the depth, at knee, waist or chest height. The source frames 2.39:1; the house format is 16:9 (`pipelines/film/03-previs/references/blockout-rules.md`).
- **Cherry-pick:** a trait the director does not want (barrel bend, colour fringing) is dropped, and the prompt says so.

**Assembly order of a location prompt:** film still; the location in one line and its mood; angle, focal length and lens height; what is in frame from foreground to background; palette as a 60/30/10 split; the light (source, colour, direction, contrast); the focus point with its distance and what melts in front of and behind it; the bokeh and what it sits on; the one flare and its source; edge fall-off; grain and stock; one line of real physics (haze, dust or rain backlit in visible streaks); "indistinguishable from a real photograph"; an empty plate with no characters, no text, no logo; aspect ratio.

## Light: fight the flattening

The video model pulls every shot toward the same even exposure, and typing "darker" only goes so far. Make plates in which the light cannot be misread. A lighting plate is a kind of image `pipelines/film/rules.md` (rule 5) does not list yet: it needs the director's ruling before one is sent to a video model.

Rules for a lighting plate:

- One dominant key with a clear direction and a hard edge.
- A backlight or rim that separates subjects from the background.
- Deep shadow that still holds texture. Crushed black reads as a mistake.
- Motivated practicals (lamps, fire, screens) as small accents.
- A warm/cool contrast between key and fill, or key and sky.
- **Shadow side:** place the key beyond the subject and frame the plate from the unlit side, so it already shows the fall-off the video should have.
- **Sky or world plates as well:** what is outside the window or the hull, so interiors and exteriors share one light.
- No characters, no text. The same lens profile as the location images.

**Assembly order of a lighting-plate prompt:** lighting reference plate of the location; the key (colour temperature, direction, what it rakes across); the backlight and what it rims; which side is in deep shadow with readable texture; the practicals; haze or steam catching the light in shafts; key beyond the subject, camera on the shadow side; high contrast, low-key exposure, natural material colour.

## The lighting lock

A plate alone drifts from shot to shot.

1. Gather the location's lighting plates (the source uses up to about 20).
2. Write what they share as one text block: key source and direction, colour temperatures, contrast, shadow depth and quality, rim, haze, practicals, and a NEVER line: what this light must never become (a warm sunset, flat overcast, lifted shadows).
3. Test the lock with the plates across 5 to 10 generations (a spend; the director's go). Tighten whatever drifts.
4. Reuse it word for word in every prompt for that location.

## The lens lock

One block, reused word for word: aspect; the lens character in visible traits (vertical oval bokeh, shallow focus with a motivated rack focus, soft edge fall-off, slight edge bend, one restrained horizontal flare, organic film grain); no clean computer-generated look.

## The shadow-side block

"Shoot the shadow side: key light from beyond the subject, camera on the unlit side of the face. High contrast, strong fall-off from light to shadow, rim light separating subject from background. Shadows hold texture and faces stay readable, never crushed to black."

- **Use** for hero close-ups, dialogue, night, interiors, tension.
- **Skip or soften** for comedy, wides where several faces must read, daylight exteriors, fast action where a shadowed face gets lost.
- Always keep the "never crushed" line: the model overshoots contrast on faces.

## Check before anything is animated

| Check | What is looked for | If not |
|---|---|---|
| Location image | vertical oval bokeh, one named focus point, a restrained flare | name the focus point; cut to one flare source |
| Lighting plate | a clear key direction, rim, textured deep shadow, framed from the shadow side | rewrite with the key beyond the subject and the shadow side named |
| Lighting lock | the same light across the 5 to 10 test generations | add a NEVER line for the drift |
| Shadow side | faces shaped by fall-off, background drops away, shadows hold detail | crushed: add "faces readable, gentle bounce on the shadow side"; flat: add the block |

These are facts to report; the director judges each picture.

## When the director says

| The note | Change |
|---|---|
| Everything is sharp | Name a focus point 1 to 3 m from the camera and write "wide open" |
| The bokeh is round | "Elongated vertical oval highlights", named on what they sit on |
| The flare blows out the frame | One source only, "restrained", and lower that source's brightness |
| Fisheye look | Add "rectilinear" and go to 35 mm |
| The face is stretched | A person was put on 24 mm; use 50 or 85 mm |
| Shots go flat or even | The lighting lock is missing or soft; name the direction and "deep shadow on the [side]" |
| The light drifts warm between shots | Add the NEVER line |
| Faces crushed to black | Keep the shadow side; add "shadows hold texture, faces readable, gentle bounce" |
| Still flat with the lock | Add the shadow-side block; check the lighting plate itself was framed from the shadow side |
| A brand or logo appears | A product name is in the prompt; replace it with a description of the look |

## Output

One block per prompt, titled with the plate or lock it is. Ask before moving to the next.
