# Craft: locking a character's voice

Used in Assets (the voice clip is part of a character's refs) and in Shots. Clip limits, the slot rules and the house voice sources (Voicebox locally, or the project's chosen source) are in `pipelines/film/06-seedance/references/audio-voice.md`. Every test below is a paid generation and needs the director's go.

## How the model picks a voice

- Partly from the face. A friendly face gets a friendly voice, and writing "deeper" or "more brutal" rarely overrides it.
- A voice described only in words drifts from shot to shot. An audio reference holds.
- So when the voice wanted does not match the face (a masked villain, a creature, a sweet face with a rough voice), the voice has to come from somewhere else: rungs 3 to 5.

## Ask first

- The character's figure, or a description. Note anything that covers the face: helmet, mask, fur, beak.
- Who the character is and what they want in the story.
- Three to five lines they will say.
- How they should sound: age, accent, pitch, pace, attitude.
- Any effect the final voice needs: a mask, a helmet, a radio, a creature.
- If the director loves an existing voice, a short clip of it. Describe its qualities, change at least two, and build an original. Never copy a real, identifiable person's voice. A real person's own voice (a player reading their character) is used only with that person's consent.

## The ladder

Climb one rung at a time. After every test ask what the director heard. Stop at the first rung where the voice holds.

1. **The voice brief.** Two short paragraphs: age, pitch, timbre, accent, pace, breath, texture, how it changes under stress. It goes into every prompt for this character, even after the lock (here it is the voice identity card).
2. **The cheap test.** Text only: the figure, the brief, one line. Run the same prompt 2 to 3 times, short (5 to 8 s), at the resolution the piece will finish at. Results change between resolutions, so test short, not low-res. The same every time: the brief is enough, go to 6. Generic, robotic or different each time: go to 3.
3. **A human read.** A 10 to 15 s recording of a person reading the lines in character: quiet room, phone close to the mouth, no music, no echo. Several lines with different energy beat one line repeated. It may sound silly; human timing is what makes the result alive. Attach it with the lock block and run 2 to 3 tests. Right: go to 5 if it needs an effect, otherwise 6. Better, but still the wrong character (too nice, too young, too clean): go to 4.
4. **A voice donor.** Generate a different character whose face sounds like the voice wanted, reading the lines. Design the donor's face for the voice (age, build, scars, expression); close-up, mouth clearly visible, a simple dark background. A microphone in front of the donor tends to give cleaner audio. To find the delivery quickly, have the donor say one line five or six different ways in a single 30 s generation, then cut the best 10 to 15 s. Pull the audio out of the donor clip: it becomes the reference for the real character.
5. **Process once.** A sound no prompt gives (behind a mask, through a radio, a giant creature) is made by hand in an audio editor: pitch, EQ, filter. Do it once, export a clean 10 to 15 s file, and use that as the reference; the model keeps the effect in every shot after. Keep it subtle enough that every word stays clear.
6. **Lock and store.** Cut the final 10 s clip and name it plainly (`NAME_voice_v1`). Keep it beside the character's figure so every take pulls the same file. Attach it on every shot where the character speaks, with the lock block, and keep the brief in the prompt too.
7. **Direct the delivery.** A locked voice still sounds fake when rushed: fewer lines per generation, lines word for word, real pauses, one intention per line (what the character wants from the other person in that moment), the accent named, no music (`pipelines/film/references/craft/performance-direction.md`).

## Blocks

Labels are the service's slot names (`pipelines/film/06-seedance/prompt.md`, rule 1).

**Voice test (rung 2)**

```
[CHARACTER] VOICE TEST, 6 s, single shot
`image_1`: [CHARACTER]'s figure. Look only, never a shot.
VOICE: [the voice brief]. Speaks English with a [accent] accent, NOT [accent to avoid].
Medium close-up on [CHARACTER] in [a simple location], [lighting]. A natural breath, then [he/she] says, word for word: "[line]". Precise lip sync.
AUDIO: dialogue and quiet room tone only. No music, no subtitles, no on-screen text.
```

**Voice lock (rungs 3 and 6)**

```
`audio_1`: [CHARACTER]'S VOICE ONLY. The exact voice, timbre, pitch and accent of this clip. Never its picture, framing, wardrobe, performance or words. Never a shot.
VOICES: [CHARACTER] speaks with EXACTLY the voice in `audio_1`: same timbre, pitch and [accent] accent, NOT [accent to avoid]; [two or three delivery words: low, dry, controlled]. Natural breaths before lines.
```

A processed voice names its effect in both lines ("filtered as if from behind a metal mask"). Two speakers get one `audio_N` line each and one VOICES sentence each, with the accent each must not have and what the voice never does ("never shouts").

**Voice donor (rung 4)**

```
VOICE DONOR, 15 s, single shot
[The donor: age, build, face, clothes], in [a dark room, one light]. Tight close-up, mouth clearly visible, a microphone in front of them.
They read these lines word for word, in order, with a two-second pause between each. [Pitch, texture, restraint, accent]:
1. "[line]"  2. "[line]"  3. "[line]"
AUDIO: the voice and quiet room tone only. No music, no echo, no subtitles.
```

**Delivery range (rung 4, optional):** the same donor says one line six times, each with a named delivery (a quiet threat, a barked order, tired contempt, amused, slow and deliberate, full force), two seconds of silence between, "same voice every time; only the delivery changes".

## Video character sheet (source practice, not in use here)

Recorded so the method is complete. The source makes one 10 s split-screen clip per character that shows the look and the voice together, and attaches it only when a likeness or costume keeps drifting and nothing else fixes it, because a video reference costs two to three times more there (on fal its seconds are billed as input).

- A two-panel image first (full-length figure left, detailed half-body right), attached as the only image and marked "not the first or last frame".
- Locked-off camera: no push-in, no drift, no zoom. Studio light, matte skin with no shine, only the character and a plain backdrop in frame. The prompt names what must not appear: no cameras, tripods, lights, stands, softboxes, cables, crew, props or floor marks; no cloning, no extra people.
- Right panel: one unbroken half-body take; still until 2.5 s, then one fixed line at a normal pace. The same short line for every character, so only the voice differs; about 15 words fill the remaining seconds.
- Left panel: a full-body turn on the character's own feet, then static close-ups of outfit, hands and one detail.
- From 2.5 s the voice is the only sound: nothing plays over the words, and the line runs unbroken through the left panel's cut.

It hands the video model a moving body and a multi-panel image. Both touch standing rules (`_shared/house-rules/creative-limits.md`; `pipelines/film/rules.md`, rule 4), so it stays out of use unless the director rules it in.

## When the director hears

| The note | Change |
|---|---|
| The voice changes between shots | Run the same prompt three times before changing anything. If it still drifts, check the clip and the lock block are both attached |
| They talk too fast | Too many lines for the duration: cut lines or add seconds |
| An echo or a synthetic wash | Often the figure: a darker or meaner-looking one changes the voice. Retest with a cleaner figure before touching the audio |
| "Deeper" or "rougher" does nothing | The face is deciding the voice: rung 4 |
| The accent slips | Name the accent in the voice block and list the accents to avoid in the exclusions |
| The reference shows up as a shot | "Voice only, never a shot" on every reference line |
