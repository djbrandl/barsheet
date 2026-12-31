# Seedance Prompt Writing

One grammar. It is the prompt of the "Haunted Subway" Seedance 2.5 take (4 stills + a 21 s 3D blockout video, result the
director admires), reproduced verbatim in `pipelines/film/06-seedance/references/example-haunted-subway.md`. Director's ruling, 2026-11-01: rewrite
the prompt skill to that grammar, retire the Dyy prompt layout (the old square-1 prompt shape) and the 1,000-word cap, keep our voice and reference-format
rules. The Shoot step of `film-production` (stage 7 of its ladder). This skill writes prompts
and inputs only. It never submits a paid take: the director starts it, seeing the price.

## Who decides what
- **The blockout video** decides camera, framing, motion, timing, positions, cuts, reveal order and the ending.
- **The stills** decide look and identity. Each one is told what it may define and what it must not.
- **The prompt** decides which reference is which, identity reminders, **the whole performance** (how bodies move inside the positions and timing the video gives: steps, a lift, a tumble, a bow; from the sheet's Performance lines), sound, and the fences. It states time only
  as the guide clip's own timestamps and never describes how the blockout looks.

Input is the blockout **hand-off sheet** (Colour legend and Set palette, Cut list, Cast, Entities, Artifacts, Events with
timecodes, Motion states, Tie-breaks) plus the refs and voice clips. The Director's Plan is not the input any more; the sheet is, because
every number in it is read off the built scene. Sheet-to-prompt mapping: below, worked in `pipelines/film/06-seedance/references/framework.md`.

## Hard rules
1. **Labels are the service's slot names:** `image_1`..`image_N`, `video_1`, `audio_1`, in attachment order, in
   backticks. Why: the working take used them. The runners can convert the old `[Image1]` form, but the lint (the stage
   gate) rejects it everywhere except as a second binding inside a definition entry's parentheses. The
   definitions block binds each label in words; see "Verify on the first paid take" below.
2. **Never describe the blockout's appearance.** Banned anywhere in the prompt: grey/gray (except directly before hair, beard,
   suit, cardigan, coat, dress or sky: the lint's whitelist; name any other grey thing by a different word), clay, capsule, placeholder, dummy, mannequin, proxy, untextured, low-poly,
   wireframe, box figure, "nothing grey survives", DUMMY MAPPING. Allowed: "3D blockout" as the video's name. Why: naming
   the stand-ins anchors the model on their shapes, so it renders them; the working prompt has none of these words.
3. **Time is the guide clip's own timestamps**, mm:ss.mmm from the start of the take's clip, read off the hand-off sheet's cut
   list and events and shifted to the slice ("At 00:02.000, a one-frame white flash then a hard cut, no dissolve, to
   ..."). Every Action phase heading opens with its timestamp. No other time figure ("3 s", "two seconds") except the
   total duration. Why: the director, 2026-11-04: "Please just reference the timestamps from the video." This replaces
   the 2026-11-01 ban on timestamps.
4. **Describe; never narrate.** Every sentence states something visible or audible: who is where in frame, what they
   wear, what their body does, what the camera shows, what is heard. No premise, backstory, theme, irony or mood
   paragraphs ("His story is a lie", "the truth cuts in", "the atmosphere is wonder"), no narrator transitions ("the
   piece opens", "on the haul comes a flash"), no flourish. Why: the director, 2026-11-04: "YOU are telling the model what
   to show, not telling it a story ... describe, don't flourish." The model draws pictures; a story is something it has
   to guess how to draw. The lint rejects the common forms.
5. **No word cap.** Length follows the number of event phases; the working prompt is 4,198 words. Print the count for the
   record only. Earlier evidence for a cap (2,496-word 5 s and 6,073-word 30 s prompts dropped beats) was weighed and overruled by the director on 2026-11-01.
6. **Every attached reference is defined exactly once** in the Subject definitions block and **restated once** in
   Constraints "Reference fidelity". A reference not in the prompt is not attached, and the reverse.
7. **Duration:** the figure in the prompt equals the take's length equals the guide clip length. Guide clips are 10 to
   15 s by default (an audit of 28 renders: 10 to 15 s clips held camera and layout, 20 to 30 s drifted; the working take
   ran 21 s). One scene is several takes cut on bar lines.
8. **The ending is a hold:** no cut to black, no fade, "the blockout controls the exact duration".

## The grammar: five sections, in this order
Full rules, wording templates and a fill-in skeleton: `pipelines/film/06-seedance/references/framework.md`.

1. **`## Subject`**
   - Opens "Reference asset definitions — use these exact labels throughout the generation:" then ONE bullet per
     reference in attachment order: the label in backticks, a short name, what it MAY define and what it MUST NOT.
     A character figure: MAY identity, wardrobe, props, proportions; MUST NOT camera framing, opening composition, the
     white sheet background. A location plate: MAY the framing of the one shot it serves (named with its timestamp),
     environment, materials, era, light; MUST NOT who stands where (the video gives that), and it holds no people.
   - The video entry names it "the <N>-second 3D blockout video" and makes it "the definitive reference for all camera
     movement, viewing angles, shot order, action beats, lighting changes, character positions, spatial continuity,
     reveal timing, final framing, and total duration. Match the existing animation and pacing exactly."
   - A voice clip is an entry too: timbre only, no words from it.
   - Then a cast list: one line per figure, its label, its name and where it is in frame. No premise or story.
2. **`## Action`**
   - Opens by naming the video "the absolute authority for all animation, action timing, character placement, camera
     movement, lighting changes, and scene transitions", "Reproduce the exact sequence of events", and states that what
     follows "establishes visual content, identity, audio, and performance only" and "must fit within the
     existing blockout choreography without introducing new action beats or changing the pacing."
   - Then `###` subsections, one per shot or event phase in time order, each heading opening with its timestamp range
     (`### 00:02.000–00:05.000 — Bridge: Bronson hangs, Elias hauls`). Each holds, in plain description: what is in
     frame and where, identity reminders ("matches `image_N`"), the body mechanics of every action, sound cues at their
     timestamps, explicit order sentences ("The order is essential: a → b → c"), and what must NOT happen yet.
   - The blockout shows WHERE each figure is and goes and WHEN; it never shows HOW a body moves (ruling 2026-11-01).
     When the sheet has a `## Conceit (<key>)` table, the phase for each listed shot states that shot's tagged move as
     visible action (the words of the Performance cell), never as theme words; the lint checks it. Name the
     recognisable thing first (breakdancing, a waltz), body detail as flavour (director 2026-11-08).
     Every phase therefore describes the performance in full, with full-body mechanics, taken from the sheet's
     **Performance (text only)** lines, and binds it to the clip's placement: "performed within the positions and
     timing `video_1` gives; if the shot provides insufficient time, minimize it rather than change the camera or
     duration."
   - Spoken lines get a **Spoken language lock** subsection: language, the exact line in quotes, voice character,
     delivery, lip sync, nothing else spoken.
   - The last subsection is the ending: hold, no cut to black, no fade, "the blockout controls the exact duration."
3. **`## Camera`:** one delegation paragraph (exact camera path, timing, viewpoint, height, orientation, framing, pauses,
   final close-up all come from `video_1`); what the camera IS in this piece (whose eyes, eye height); then
   prohibitions: no independent pushes, zooms, handheld shake, extra turns, lens changes, new coverage. Close with "the
   blockout's actual camera animation always takes priority over simulated naturalism."
4. **`## Style`:** short. Treatment or film stock by name, era, palette as adjectives, materials, lighting behaviour, one
   match-line per reference image, "do not reproduce the white background or sheet composition", look negatives (no
   glowing eyes, no CGI exaggeration).
5. **`## Constraints`:** labelled bullet groups in this order: *Blockout fidelity and timing* (exact total duration;
   primary video reference; do not create a separate timeline; do not evenly distribute time; do not add or extend
   pauses; do not accelerate earlier events; the blockout is the animation foundation and the prompt is visual and
   performance enhancement), *Reference fidelity* (one bullet per reference restating its role), one group per mechanic
   that must hold (a reveal order, a match cut, a mask slip), *Character and environmental continuity*, *Audio and
   dialogue performance*, *Final frame*. Then a paragraph headed *Negative prompts* (one comma-run of "no ..." items,
   ending with no subtitles, no captions, no text overlays, no extra shots, no altered event order, no changes to the
   blockout timing). Then one paragraph, *Highest-priority instruction:*, restating the whole piece: video = motion,
   camera and timing blueprint, each image's role, the key order of events, the ending.

## With a clip the take follows

Not tried yet with Seedance (HappyWan and MAGI-2 follow such a video). `video_1` is no blockout then but a clip the director gave, or its depth, skeleton or motion track. The brief gives the words of its entry in the definitions; put them in as they stand. *Action* and *Camera* delegate to `video_1` as above, and the moves are not told again. The first group of *Constraints* is headed *Timing*, *Negative prompts* ends on "no changes to the shot timing", and the prompt has no word of a blockout. The lint asks for this form when the take follows a clip.

## With no guide clip

A take on the direct track, or a draft: no `video_1`, so the pictures give look and identity and the words give all the rest. The five sections and rules 1, 2, 4, 5 and 6 hold; what is said above of the video does not. Never name a blockout or a clip that is not sent. The lint asks for this form when no video goes along. It is taken from a published multi-shot prompt that was made with pictures only (inbox P0001) and from `pipelines/film/references/craft/shot-block-grammar.md`; no take of ours has been made with it yet.

1. **Subject:** the definitions as above. A run starts with at least one picture: with none made yet, write the prompt and name in the report the pictures it needs. Then each character once, in the words of their entry, with the version seen here (dress, age, state) and their size beside each other; then one line of where everyone and everything stands ("the baker left of the counter, the door behind her on the right") that holds for every shot.
2. **Action:** opens with "What follows establishes the shots in order, each at its time." Then one `###` heading a shot, in playing order: its time range from the plan, its size, its name (`### 00:03.000–00:07.000 - Close-up: the baker looks up`). Under it: what is in frame at the first moment, front to back; the action as the body does it, each beat at its timestamp, to how it ends; where the eyes are; how the next shot is joined ("Hard cut."). The first starts at 00:00.000 and the last ends at the take's length. Spoken lines have their **Spoken language lock** as above. The ending is a hold: say what everyone keeps doing.
3. **Camera:** one line a shot: its size and lens, the camera's height and side, and one move with where it starts and ends, or a locked camera. Nothing else moves the camera.
4. **Style:** as above.
5. **Constraints:** the same groups, the first one headed *Timing* ("Total video duration: exactly <N> seconds", the number of shots, the cuts at their times, no other cuts); *Audio and dialogue performance* names each sound with its source, and no music. *Negative prompts* ends on "no changes to the shot timing".
