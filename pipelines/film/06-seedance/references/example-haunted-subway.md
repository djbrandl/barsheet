# Worked example: Haunted Subway

> **2026-11-04 (director):** keep this example for its structure, label bindings and fences only. Its premise
> paragraphs and untimed, story-told phases are the anti-pattern now: write a cast list instead of a premise, and anchor
> every phase to the guide clip's timestamps (`pipelines/film/06-seedance/prompt.md` hard rules 3 and 4).

The one prompt in the working grammar, verbatim. It is the text of a Seedance 2.5 reference-to-video take whose result the
director admires (source: a downloaded ComfyUI workflow, `Haunted Subway.json`, read as data on 2026-11-01; nothing in it
was run). Nothing inside the fenced block was edited: the escaped bullets, the curly quotes and the repeats of the spoken
line are the author's. Read it next to `framework.md`; every rule there is a pattern taken from this text.

- **Length:** 4,198 words, 28,631 characters, 446 lines. Printed for the record only, there is no cap.
- **Take:** 21 s, 720p, 16:9, `generate_audio` true, task `reference`, 4 images + 1 video, no audio reference.
- **Lint:** `python scripts/film_production/prompt_lint.py <this prompt> --images 4 --videos 1 --audios 0 --duration 21` does not pass: its Action section lacks the sentence that limits Action to visual content, identity, audio and performance, and none of its phase headings opens with a timestamp. Every other gate check passes.
- **Sections:** Subject 481 words, Action 1,680, Camera 439, Style 328, Constraints 1,270.

| Label | Role | May define | Must not define |
|---|---|---|---|
| `image_1` | Young woman turnaround sheet and Walkman | identity, proportions, wardrobe, accessories, Walkman | camera framing, opening composition, the white sheet background |
| `image_2` | Subway interior and passengers | 1985 car, seats, poles, lights, graffiti, commuters | camera framing |
| `image_3` | Second subway and passenger reference | atmosphere, period wardrobe, materials, lighting, photographic realism | camera framing |
| `image_4` | Eyeless elderly woman turnaround sheet | face, hair, wardrobe, handbag, anatomy, eyeless look | camera framing |
| `video_1` | 21-second 3D blockout | camera, viewing angles, shot order, action beats, blackouts, positions, reveal timing, final framing, duration | the look of anything (it is never described) |

The spoken line is quoted three times below (the Spoken language lock, the audio constraints, the highest-priority
paragraph) and every copy is identical, which is the house rule; the last copy omits the final period, which the lint
ignores. Pieces of the line quoted for emphasis are exact pieces. Our bullets are plain `- `; here they carry a markdown
escape, which the lint also accepts.

```text
## Subject

Reference asset definitions — use these exact labels throughout the generation:

\- `image_1` — Young woman character turnaround sheet and Walkman reference: Use as the definitive character reference for the young woman whose eyes represent the first-person POV camera. This image establishes her identity, body proportions, clothing, accessories, and Walkman design. She is a young woman in her early 20s with shoulder-length, slightly messy dark brown hair, soft facial features, brown eyes, and a natural, understated appearance. She wears an oversized acid-wash denim jacket over a faded white T-shirt, high-waisted light blue jeans, worn white sneakers, silver bracelets, and a wristwatch. Her vintage silver-and-blue Sony cassette Walkman has wired headphones.

Important: `image_1` is a character and wardrobe reference, NOT a camera-framing reference. The young woman's face, head, or full body must never be shown because the entire video takes place through her eyes. Only the parts of her body naturally visible from first-person perspective, such as her hands, forearms, denim sleeves, waist, lap, and upper legs, may enter the frame when appropriate to `video_1`. Preserve her clothing, accessories, and Walkman exactly as established in `image_1`. Do not recreate the turnaround sheet itself or introduce any third-person character shots.

\- `image_2` — Subway interior and passengers reference: Use as the primary reference for the 1985 New York subway car, including orange-yellow molded seats, stainless-steel poles, fluorescent ceiling lights, graffiti, advertisements, dark windows, and tired late-night commuters.

\- `image_3` — Additional subway interior and passengers reference: Use alongside `image_2` to establish the subway's atmosphere, authentic 1980s passenger wardrobe, interior materials, lighting, environmental wear, and photographic realism.

\- `image_4` — Eyeless elderly woman turnaround sheet: Use as the definitive identity and appearance reference for the elderly woman. Preserve her facial structure, curly gray hair, wrinkles, maroon cardigan, floral dress, body proportions, handbag, and distinctive eyeless appearance. She has dark, hollow eye cavities with no visible eyeballs, pupils, or irises. Follow the turnaround sheet for consistent facial anatomy and character identity across every appearance.

\- `video_1` — 21-second 3D blockout video: This is the definitive reference for all first-person POV camera movement, viewing angles, shot order, action beats, lighting blackouts, character positions, spatial continuity, reveal timing, final framing, and total duration. Match the existing animation and pacing exactly.

The scene takes place inside a half-full New York City subway car late at night in 1985.

The entire film is experienced through the eyes of the young woman established in `image_1`.

The young woman is never seen externally. Her identity is communicated only through the visible portions of her clothing, her hands and lap when shown by the blockout, her Walkman, her breathing, and her first-person camera movements.

The elderly woman is the central horror character, matching `image_4`. She is slightly hunched, carries a black leather handbag, and maintains a deeply disturbing smile. Her missing eyes create a sinister, uncanny appearance without excessive gore.

## Action

The supplied 21-second `video_1` 3D blockout is the absolute authority for all animation, action timing, character placement, first-person camera movement, blackouts, and scene transitions.

Reproduce the exact sequence of events established in `video_1`. Do not create a new interpretation of the scene or redistribute its timing.

The following descriptions establish narrative content, visual identity, audio, and performance only. They must fit within the existing blockout choreography without introducing new action beats or changing the pacing.

### Opening — First-person POV inside the subway

Begin at the exact camera position, orientation, and framing established in the opening of `video_1`.

The camera is positioned at the young woman's natural seated eye level, representing her eyes.

Do not use the composition of `image_1` as the opening camera shot. The image is strictly a reference for the woman, her clothing, accessories, and Walkman.

Follow the exact opening POV movement from `video_1`.

When her hands, waist, lap, or legs become visible in the blockout, they must match the woman's appearance from `image_1`.

Her jeans are high-waisted light blue denim, and her sleeves are made from the same oversized acid-wash jacket shown in her turnaround sheet.

Her silver bracelets and wristwatch remain consistent whenever visible.

The vintage Sony Walkman must match the silver-and-blue device shown in `image_1`, including its cassette window, buttons, proportions, and headphone cable.

The Walkman should appear only where it naturally belongs according to the blockout. Do not introduce extra shots or camera movements to show it.

The subway rocks subtly as it travels through the tunnel. Overhead fluorescent lights illuminate the worn interior.

The surrounding subway environment, passengers, clothing, and lighting match `image_2` and `image_3`.

Follow `video_1` exactly as the camera moves through the opening sequence.

### First blackout — Completely empty subway

The fluorescent lights begin flickering according to `video_1`.

As the lights start to fail, the young woman begins breathing slightly heavier.

Her breathing becomes subtly nervous and panicked, as though she realizes something is wrong.

The breathing remains natural and restrained, without exaggerated panting or added camera movements.

The car falls into complete darkness, with only the tiny red indicator light on the Walkman remaining visible during the initial blackout, if within the established framing of `video_1`.

When the lights return, every passenger has vanished.

The entire subway car is completely empty. There is absolutely nobody visible anywhere in the subway, including the far end of the car. The elderly woman has not appeared yet.

The POV camera follows the exact left, right, and forward head movements established in `video_1`.

As the young woman looks around, she sees only empty seats, vacant aisles, steel poles, and the deserted subway interior.

Every direction she looks is completely devoid of people.

Do not introduce the elderly woman, silhouettes, figures, or any passengers during this searching sequence.

The young woman's breathing remains slightly elevated, conveying growing anxiety without interrupting the existing camera animation.

The young woman's gaze returns straight ahead and pauses, exactly as established in `video_1`.

She remains facing forward, looking into the empty car.

Only after she has stopped looking around and is holding this forward-facing pause does a loud, dry, maniacal elderly woman's laugh suddenly echo from the far end of the subway.

The laughter breaks the silence.

### The elderly woman's first appearance — Turn to the right

After hearing the laugh, the young woman turns her head to the right, following the exact camera turn established in `video_1`.

Only as the camera turns right does the elderly woman become visible.

At the very last seat toward the far end of the subway car, on the right side of the viewer's perspective, sits the elderly woman in her maroon cardigan, her black handbag resting on her lap.

Her appearance matches the turnaround sheet in `image_4`.

Her face has the same hollow, eyeless appearance shown in `image_4`.

She smiles directly toward the viewer.

Her smile is unnerving but anatomically realistic, with deep wrinkles around her mouth and cheeks.

She remains still, her empty eye cavities oriented directly toward the POV camera.

The order is essential: empty subway → look around with nobody visible → return to a straight-ahead view → pause → hear the elderly woman's laugh → turn right → discover her sitting at the far end of the subway.

The elderly woman must not appear before the rightward turn reveals her.

### Successive blackouts — The elderly woman approaches

Follow the exact lighting interruptions, appearance positions, and reveal timing in `video_1`.

During each blackout, the elderly woman's position changes instantaneously while the screen is completely dark.

When the lights return, she is already in her next established position.

Her progression follows the blockout:

- First, seated at the far end of the car on the right, revealed after the laugh.
- Then, seated in the middle of the car.
- Then, seated directly across the aisle.
- Finally, appearing inches away from the viewer's face.

These are not new shots or independently timed sequences. They are visual descriptions of the existing blockout events.

The elderly woman never visibly walks, slides, or moves between these locations.

She maintains the same recognizable appearance, hollow eye cavities, maroon cardigan, floral dress, handbag, and disturbing smile.

Her facial appearance must remain consistent with `image_4` throughout every reveal.

The young woman's breathing remains slightly tense and frightened, without introducing any independent movement outside the blockout.

Do not add extra blackouts, additional appearances, or intermediate positions.

### Final close-up — Sudden gasp, super deep dialogue, and reaching hand

At the precise moment established by `video_1`, the lights return to reveal the elderly woman's face extremely close to the first-person camera.

Her face fills the frame.

Her appearance precisely matches `image_4`.

Her eyes are completely absent. Her eye cavities are dark and hollow, with no visible eyeballs, pupils, or irises.

The hollow cavities are naturally integrated into her facial anatomy with realistic surrounding wrinkles and shadow depth.

She is smiling broadly, facing directly toward the viewer.

Her expression is deeply unsettling. Despite her smile, there is unmistakable menace in her face.

At the instant she suddenly appears inches from the viewer's face, the young woman releases a sharp, involuntary gasp of fear.

The gasp is brief, realistic, and instinctive.

It ends quickly, allowing the elderly woman's dialogue to begin clearly without overlapping speech.

Do not add any independent camera recoil unless one already exists in `video_1`.

One of the elderly woman's aged, wrinkled hands is already reaching toward the viewer's throat, as though she is about to grasp the person behind the POV camera by the neck.

Her fingers are slightly curled, with natural spacing between them. Her arm remains physically connected to her shoulder, and the reaching gesture respects realistic anatomy.

Her hand enters the near foreground from below, reaching toward the implied neck position just beneath the camera.

She slowly curls her fingers into a possessive grasp, keeping her face clearly visible behind the hand.

The gesture is deliberate and frightening, but there is no violent shaking, strangling, or exaggerated movement.

Maintain the existing final camera framing and movement from `video_1` without adding any new recoil, camera push, or character repositioning.

The reaching gesture must fit naturally inside the final shot already established by the blockout.

### Spoken language lock — Highest priority for dialogue

ALL SPOKEN DIALOGUE MUST BE IN NATIVE AMERICAN ENGLISH (en-US).

The elderly woman speaks exclusively in clear, fluent American English, with natural American pronunciation and a subtle New York accent appropriate to 1985.

She must speak the exact English dialogue written below, word for word.

No translation, paraphrasing, improvised speech, or additional dialogue.

No Mandarin, Cantonese, Chinese, or any other non-English language.

No invented syllables, gibberish, unintelligible growling, or incomprehensible vocalizations.

The elderly woman's laugh is nonverbal. The young woman's breathing and gasp are also nonverbal.

The elderly woman begins speaking in an extremely deep, resonant, supernatural, menacing American English voice, while maintaining her disturbing smile throughout.

Her voice is already super deep when she begins the first word.

There is no gradual pitch change.

The entire line is delivered in the same unnaturally deep register.

Her tone is deliberately threatening, possessive, and disturbing.

She sounds genuinely fascinated by the viewer's eyes and completely serious about wanting them.

Exact spoken dialogue — Elderly woman:

“I bet you have pretty eyes... I'll take good care of them.”

Her voice should be extraordinarily deep, dark, resonant, and threatening, with supernatural bass resonance, but her English pronunciation must remain completely natural and clearly intelligible.

Preserve accurate American English consonants, vowels, speech rhythm, and precise lip synchronization.

The words “I'll take good care of them” are delivered with particularly disturbing, possessive emphasis, without changing the overall depth of her voice.

As she delivers those final words, her extended fingers curl slightly closer toward the viewer's neck.

Her smile never disappears.

The contrast between her friendly-looking grin, completely absent eyes, hollow eye cavities, unnaturally deep voice, and possessive reaching hand creates the horror.

Her face must not distort, stretch, or transform.

Preserve her identity, wrinkles, skin texture, smile, hair, and costume exactly as established in `image_4`.

### Final ending — Awkward smiling stare with no eyes

After finishing the dialogue, the elderly woman remains extremely close to the POV camera.

Her eyes remain completely absent.

Her hollow eye cavities face directly toward the viewer.

Her hand remains near the viewer's throat, with the fingers partially curled as though she is maintaining a gentle but threatening grasp.

She continues smiling with the same sinister expression.

She holds a prolonged, uncomfortable, awkward, unblinking stare toward the viewer, despite having no eyes.

She remains almost completely still, maintaining the disturbing smile.

There is no additional dialogue, sudden attack, exaggerated facial change, or extra movement.

The subway continues its subtle background vibration.

The scene remains on her smiling, eyeless face and reaching hand until the 21-second video ends.

Do not cut to black, fade out, or introduce any additional ending.

The existing `video_1` blockout controls the exact duration of the dialogue and remaining stare. Do not lengthen the final performance by shortening earlier events.

## Camera

STRICT FIRST-PERSON POV. THE CAMERA IS THE YOUNG WOMAN'S EYES THROUGHOUT THE ENTIRE VIDEO.

Use `video_1` as the definitive camera animation reference.

Reproduce its camera animation as closely as possible, including the exact camera path, timing, viewpoint, height, orientation, framing, head turns, pauses, blackout alignment, and final close-up.

`image_1` must never be interpreted as a camera reference or opening shot.

It is strictly the young woman's identity, clothing, accessories, body proportions, and Walkman reference.

Do not generate third-person shots of the woman, show her full body, show her face, or recreate her turnaround sheet during the video.

The camera remains at her natural eye height and follows the exact first-person orientation established by `video_1`.

When her waist, lap, thighs, knees, hands, denim sleeves, or accessories become visible, they must match the young woman shown in `image_1`.

Any visible clothing must respect realistic body positioning and the actual first-person framing.

The opening camera composition must be determined exclusively by `video_1`.

Subsequent camera views preserve the original subway layout and exact perspectives established by `video_1`, using `image_2` and `image_3` for environmental appearance.

During the empty-car sequence, the camera must complete the existing look-around movement while the entire subway is visibly unoccupied.

After the searching movement, the camera returns to its straight-ahead orientation and pauses.

The elderly woman's laugh begins during this forward-facing pause.

Only after the laugh does the POV camera turn to the right, revealing the elderly woman seated at the far end of the subway.

Do not reveal her early, place her in the straight-ahead view, or have her appear while the young woman is still looking around.

The approaching elderly woman is subsequently revealed using the same angles, shot sizes, distances, and framing already present in `video_1`.

Her design and facial anatomy must match `image_4` at every distance.

The final close-up is an extreme first-person confrontation, with the elderly woman's face inches from the viewer.

Her empty eye cavities and disturbing smile are clearly visible during the dialogue and final stare.

Her reaching hand appears close to the lower foreground, creating realistic depth separation between her fingers and her face.

The reaching gesture must be directed toward the first-person viewer's throat, not toward an imaginary person elsewhere in the carriage.

Do not independently introduce camera pushes, dramatic zooms, handheld shaking, additional head turns, lens changes, or new coverage.

Any natural train vibration or subtle body movement must remain secondary to the existing camera animation.

Preserve spatial continuity across every blackout.

The camera should feel like a real human seated inside the subway car, but the blockout's actual camera animation must always take priority over simulated naturalism.

## Style

Kodak Vision3 500T 5219 film stock.

Recreate the atmosphere of gritty late-night New York subway photography from 1985, using the supplied reference images for lighting, materials, period authenticity, costume, and visual texture.

Dense organic film grain, subtle halation around fluorescent ceiling lights, soft analog contrast, muted cyan-green fluorescent illumination, worn orange-yellow seating, subdued maroon clothing, deep greenish-black shadows, and naturally imperfect skin textures.

The subway should feel physically real and aged, with scratched metal poles, dirty windows, faded plastic seats, period advertisements, and authentic graffiti.

Match the young woman's clothing, physical characteristics, and Walkman design from `image_1` whenever these elements are visible from the first-person perspective.

Do not reproduce the white studio background or turnaround-sheet composition from `image_1`.

Match the subway environments and passenger appearances in `image_2` and `image_3`.

Match the elderly woman's identity, wardrobe, posture, and eyeless facial design in `image_4`.

Maintain realistic fluorescent light behavior throughout the scene.

During blackouts, visibility drops to absolute black, except for the small Walkman indicator during the initial blackout when visible within the blockout's framing.

When the lights return, the environment's reflections, shadows, and color temperature remain consistent.

The elderly woman should closely match the supplied turnaround sheet, retaining her curly gray hair, facial wrinkles, maroon cardigan, floral dress, lace collar, handbag, and completely absent eyes.

Her smile is disturbing because of its persistence and the threatening intent behind it, not because of exaggerated supernatural facial distortion.

Her empty eye cavities should appear realistically integrated into her face, with natural shadow depth and consistent surrounding skin texture.

Her reaching hand should look physically real, with thin aged skin, visible tendons, natural knuckle movement, slight trembling, and realistic finger articulation.

No glowing eyes, exaggerated CGI effects, or unnecessary gore.

Her super deep voice should feel profoundly unnatural and menacing, almost abyssal, but still clean, intelligible, and unmistakably American English.

The entire dialogue must maintain the same unnaturally deep register from beginning to end.

Maintain a claustrophobic, grounded psychological-horror atmosphere.

## Constraints

Blockout fidelity and timing

- Total video duration: exactly 21 seconds.
- Primary video reference: `video_1`.
- The supplied 21-second 3D blockout controls the entire temporal structure.
- Follow its exact shot order, camera positions, camera movements, movement speed, lighting changes, blackout lengths, reveal timing, character placement, and final framing.
- Do not create a separate action timeline based on this prompt.
- Do not evenly distribute time between narrative phases.
- Do not add or extend pauses, character actions, or transitions beyond the existing blockout.
- Do not accelerate earlier events to create additional time for dialogue.
- Do not independently stretch the scene to accommodate 21 seconds.
- Treat the blockout as the animation foundation and this prompt as a visual and performance enhancement.
- The reaching gesture is a localized performance enhancement within the existing final close-up, not an additional scene.
- If the existing final shot provides insufficient time for the gesture, minimize the hand movement instead of changing the blockout's camera animation or duration.
- The young woman's heavier breathing and final gasp must fit naturally into the existing blockout without retiming any shot.

Reference fidelity

- `image_1`: Young woman's character identity, body proportions, hairstyle, denim jacket, faded white T-shirt, jeans, shoes, bracelets, wristwatch, and vintage silver-and-blue Sony Walkman. Use only the body parts naturally visible from first-person POV. Never use this image to establish camera framing.
- `image_2`: 1985 subway interior, initial passengers, worn surfaces, lighting, and period details.
- `image_3`: Additional subway and passenger reference, environmental materials, clothing, and photographic atmosphere.
- `image_4`: Definitive turnaround sheet for the elderly woman's identity, costume, body proportions, smile, and hollow, eyeless facial anatomy.
- `video_1`: Definitive 21-second reference for camera animation, scene timing, blocking, blackouts, and ending.

First-person POV and empty-car reveal

- Maintain strict first-person POV throughout.
- The young woman is never externally visible.
- No third-person shots, external camera angles, over-the-shoulder replacements, reflections revealing her face, or views of her full body.
- Only her hands, arms, clothing, waist, lap, or legs may appear naturally when the existing blockout framing reveals them.
- After the first blackout, the subway must be completely empty in every direction.
- The elderly woman must not be visible during the initial look-around.
- The POV returns straight ahead and pauses before the laugh.
- The elderly woman's laugh begins while the camera is facing forward.
- The camera then turns right to reveal the elderly woman at the far end.
- Camera movement must reproduce `video_1` rather than invent new movements.

Character and environmental continuity

- Preserve the young woman's exact clothing, accessories, body proportions, and Walkman from `image_1`.
- Preserve the elderly woman's exact facial identity, hair, clothing, posture, handbag, persistent smile, and missing eyes according to `image_4`.
- Maintain identical subway architecture and layout across all illuminated moments.
- No additional passengers after the initial disappearance.
- All subsequent elderly-woman positional changes occur exclusively during blackouts.
- No visible walking or teleportation effects.
- Maintain realistic lighting direction, coherent shadows, and environmental continuity.

Final reaching gesture

- During the last blackout, the elderly woman assumes her final established position.
- When the lights return, one of her hands is already partially extended toward the POV viewer's neck.
- Her fingers are naturally curled, as though she is about to grasp the viewer's throat.
- The fingers may tighten slightly during the dialogue.
- Keep her arm physically connected to her body, with realistic joint movement.
- Her hand must not obscure her entire face or hollow eye cavities.
- Do not introduce a new attack sequence, violent struggling, choking animation, or camera recoil.
- The gesture must remain secondary to the existing final close-up and dialogue.

Audio and dialogue performance

- SPOKEN LANGUAGE: NATIVE AMERICAN ENGLISH (en-US) ONLY.
- The elderly woman's only spoken line is: “I bet you have pretty eyes... I'll take good care of them.”
- Speak the line word for word exactly as written.
- No Mandarin, Cantonese, Chinese, or any other non-English speech.
- No translation, paraphrasing, gibberish, invented syllables, or additional phrases.
- The entire line must be delivered in a super deep voice from the first word to the last.
- The voice is extremely low, dark, resonant, menacing, supernatural, and almost inhuman, but still clearly intelligible and distinctly American English.
- There is no progressive deepening or gradual pitch shift. The voice begins super deep and remains super deep throughout.
- Give “I'll take good care of them” a more possessive, threatening emphasis without changing the established vocal depth.
- Maintain a broad, disturbing smile throughout the entire dialogue.
- The elderly woman has no visible eyeballs, pupils, or irises. Her empty eye cavities match `image_4`.
- Preserve accurate lip synchronization and intelligible English speech.
- Her vocal delivery must fit inside the existing `video_1` final performance window.
- The elderly woman's laugh is nonverbal.
- When the lights begin to fail, the young woman starts breathing a little heavier, slightly panicked.
- When the elderly woman is suddenly inches from her face, the young woman gives a brief, involuntary gasp.
- No additional speech or improvised dialogue.

Final frame

- Remain on the elderly woman's face after the dialogue.
- Her eyes remain completely absent.
- Her hollow eye cavities remain visible.
- Maintain her sinister smile and intensely awkward stare.
- Her hand remains extended near the viewer's neck.
- Preserve the final camera position and framing from `video_1`.
- No sudden movement, additional attack, or disappearance.
- No cut to black.
- No fade-out.
- No additional final shot.
- End directly on the held smiling stare at the end of the 21-second blockout.

Negative prompts

No third-person views of the young woman, no visible face or full-body shots of the POV character, no recreation of the young woman's turnaround sheet, no white studio background, no opening camera composition derived from `image_1`, no modern subway elements, no smartphones, no contemporary digital screens, no modern advertisements, no visible teleportation, no glowing eyes, no monster transformation, no exaggerated CGI smile, no facial warping, no identity changes, no duplicated objects, no extra limbs or fingers, no detached hands, no incorrect anatomy, no lighting inconsistencies, no changing subway geometry, no camera jumps, no invented angles, no additional character movements, no premature appearance of the elderly woman, no background passengers after the first blackout, no restored eyeballs, no visible pupils or irises, no excessive gore, no subtitles, no captions, no text overlays, no non-English dialogue, no added dialogue, no excessive sound effects, no exaggerated horror stingers, no artificial motion artifacts, no extra shots, no altered event order, and no changes to the established 21-second 3D blockout timing.

Highest-priority instruction: `video_1` is the definitive 21-second motion, camera, and timing blueprint. `image_1` establishes the young woman's identity, clothing, body proportions, accessories, and Walkman only; it must never dictate the opening framing or cause the woman to appear on camera. `image_2` and `image_3` control the subway environment and passengers, while `image_4` controls the eyeless elderly woman's design. Preserve the exact empty-car search, forward-facing pause, laughter, rightward reveal, successive blackouts, and final close-up. During the final confrontation, the elderly woman's hand reaches toward the POV viewer's neck while she delivers the exact line “I bet you have pretty eyes... I'll take good care of them” in clear American English with an extremely deep, menacing voice. The young woman breathes slightly heavier as the lights fail and gasps when the old woman appears inches from her face. End on the elderly woman's prolonged, awkward smile and hollow-eyed stare without cutting to black.
```
