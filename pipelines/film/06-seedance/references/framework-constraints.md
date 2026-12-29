# Framework: Style, Constraints, length

## 4. `## Style`
Short (the working Style section is 328 words in a 4,198-word prompt). In this order, as plain lines:
1. The treatment or film stock **by name** and the era ("Kodak Vision3 500T 5219 film stock", "gritty late-night New York
   subway photography from 1985").
2. Palette as adjectives, materials, lighting behaviour, grain and halation if photographic.
3. **One match-line per reference image:** "Match the subway environments and passenger appearances in `image_2` and
   `image_3`."
4. "Do not reproduce the white background or sheet composition from `image_1`."
5. Look negatives: no glowing eyes, no exaggerated CGI effects, no unnecessary gore.
6. The overall atmosphere in one sentence.

The look comes from the stills and these lines. Never say "not live-action" or describe the blockout's surface.

## 5. `## Constraints`
Plain-text group labels on their own line, each followed by dash bullets. Groups, in this order (mechanic groups sit
anywhere between Reference fidelity and Final frame):

**Blockout fidelity and timing**
```
- Total video duration: exactly <N> seconds.
- Primary video reference: `video_1`.
- The supplied <N>-second 3D blockout controls the entire temporal structure.
- Follow its exact shot order, camera positions, camera movements, movement speed, lighting changes, reveal timing, character placement, and final framing.
- Do not create a separate action timeline based on this prompt.
- Do not evenly distribute time between narrative phases.
- Do not add or extend pauses, character actions, or transitions beyond the existing blockout.
- Do not accelerate earlier events to create additional time for later ones.
- Treat the blockout as the animation foundation and this prompt as a visual and performance enhancement.
- <The fenced action> is a localized performance enhancement within the existing shot, not an additional scene. If the shot provides insufficient time, minimize it instead of changing the camera animation or duration.
```
**Reference fidelity:** one bullet per reference restating its role in one line ("`image_2`: the 1985 subway interior,
initial passengers, worn surfaces, lighting, and period details."). Every attached label appears here.

**One group per mechanic that must hold,** named for the mechanic, bullets stating the order and what must not happen.
House mechanics:
- *A white tear:* "At the cut, a one-frame white flash then a hard cut, no dissolve, no fade, no crossfade."
- *A strobe glitch:* "At the cut, for a fraction of a second the picture jolts and tears sideways and strobes between
  <state A> and <state B>, then locks hard on <state B>, clean, no artefacts afterward, on the identical framing. A hard
  cut: no dissolve, no fade, no crossfade, no morph." Then "in every frame of the glitch the body is either <A> or <B>,
  whole; never both, never a blend", the fence "after the lock the image is clean and stable for the rest of the video",
  the sting in the audio group (a needle-scratch / tape-screech sound effect, not music) and "no camera shake outside
  the glitch" in the negatives. Built in the blockout by `L.strobe_glitch`.
- *Pairs who must not embrace:* name each pairing as its own sentence ("<A> and <B> dance a body-width apart and do not
  embrace; <C> and <D> ..."). Characters within arm's reach in the blockout render as embracing.
- *A reveal order, a match cut, a mask slip:* the order as a chain, and "the <thing> must not appear before <event>".

**Character and environmental continuity:** exact clothing, accessories, proportions; counting rules from the sheet
("no more than four pedestrians"; "no additional passengers after the disappearance"); same architecture and layout in
every lit moment; lighting direction and shadows coherent; what changes only off-screen or in the dark.

**Audio and dialogue performance:** the language, "the only spoken line is: “<the line>”" quoted identically to the
lock (or "the line in the Spoken language lock"), the
voice and delivery in one line each, lip sync, the nonverbal sounds and the event each fits, no additional speech. The
audio policy (`audio-voice.md`): no music, BGM, score or singing; sound effects and ambience only. Neutral wording for
struggle and death.

**Final frame:** what stays on screen, "no sudden movement", "No cut to black.", "No fade-out.", "No additional final
shot.", "End directly on <the held image> at the end of the <N>-second blockout."

**Negative prompts** (the label on its own line, then one paragraph): a single comma-run of "no ..." items, built from
this piece, ending with
`no subtitles, no captions, no text overlays, no extra shots, no altered event order, and no changes to the established <N>-second 3D blockout timing.`

**Highest-priority instruction:** one paragraph, the whole piece in miniature: `video_1` is the definitive
<N>-second motion, camera, and timing blueprint; what each image controls and never controls; the key order of events;
how it ends. It names every attached label. If it quotes the spoken line, it quotes it identically to the lock.

## 8. Length, and what the lint cannot see
There is no word cap. Length follows the number of event phases: the working prompt is 4,198 words for seven Action subsections, 21 s.
Cut repetition, never a phase. If a version misses, name the miss type before touching the prompt: a geometry miss (camera,
positions, framing, reveal order) goes back to the blockout; a rhythm miss (pace, number of beats, cut timing) goes back
to the pre-vis; an identity, look or performance miss goes to the refs or the prompt, which is this stage; a bad roll with
everything else right is a new version. Trimming is never the first move.

The lint (`scripts/film_production/prompt_lint.py`) checks form: sections, labels, banned words, timestamps, duration.
It cannot check that every Action line is something the blockout shows. Before the prompt goes to the director, read each
subsection against the contact sheet of the guide clip. Anything the clip does not show is either fenced as a
performance enhancement or goes back to the blockout.
