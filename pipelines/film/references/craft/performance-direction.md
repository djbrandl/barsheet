# Craft: directing a performance in words

Used for the hand-off sheet's Performance lines (Assets: the blockout) and the prompt (Shots). The guide clip never shows how a body moves; this is how that is written. Where a line is spoken, the Spoken language lock in `pipelines/film/06-seedance/references/framework.md` holds it.

## Work the moment out before writing

Play the moment through first: where do the eyes go, what do the hands do, where does the breath fall. Then write down exactly that. Never paste script dialogue straight into a prompt: a script says how people feel, and the model needs what their faces and bodies do.

## Four answers for each shot

A shot keeps these beside its action (`fp shot <p> <sid> set <shot> --want --turn --reaction --pause`; on the desk, "How it is played"). The prompt is written from them. Fill in the ones the moment has; an insert of a hand on a clasp may have none.

| Field | Answers | Strong | Weak |
|---|---|---|---|
| Want | What is this person trying to get, from whom, right now? | "To be asked to stay, without asking" | "She is sad" |
| What changes | At which instant is it no longer the same, and what shows it? | "When the clasp shuts, her smile goes and her eyes drop to it" | "The mood shifts" |
| Reaction | Who takes it in, and what does their face do, before they answer? | "He hears it before he looks: his hands stop on the tape" | "He reacts" |
| Pause | Where does everything stop, and for how many seconds? | "1.5 s after the clasp shuts; only her breath moves" | "A dramatic pause" |

- A shot where nothing changes is a shot to cut, or to join to its neighbour.
- A reaction needs time to be seen: about a second on a face after the thing it reacts to. With less, give it the shot after.
- **A pause is chosen, and has a length.** It belongs right before or right after what changes, never at the end of a shot because the action ran out. One a scene is strong, three are slow. Its seconds come out of the shot's length: when they do not fit, the shot gets longer or the pause goes.
- In the prompt a pause is written with its seconds, what stops, and the one small thing that still moves: "For 1.5 seconds neither moves; her breath lifts the collar." Stillness with no length, and stillness the shot did not ask for, is still dead time.

## Wind-ups, impacts, what must be seen

Direction that is worked out while a prompt is written is saved on its shot or scene first, and the prompt is then written from there. Kept only in one model's prompt, it is lost when the next model's is written.

| Field | Holds | Example |
|---|---|---|
| Wind-up (`fp shot ... --windup`) | How far the body pulls back before it strikes or launches, how long it holds there, and how it lets go, with the times | "At 2.6 s he sinks on his bent legs, twists away, arm stretched out behind him, and holds; at 3.45 s he whips it over his head in one smear" |
| Impact (`--impact`) | What takes over the frame as a blow lands: when, which colours, until when | "At 3.73 s one drawing in ink black and white with a streak of red, until 3.9 s" |
| Must be seen (`--details`) | What holds in this shot whatever else happens: which hand, what is gripped and what is not, what is there and what is gone. Parts between semicolons | "the fist holds empty cloth; a clear gap to the boots" |

- The scene holds what is true of all its shots: `fp scene <p> set <sid> --light --sound --details` (who stands on which side, who alone speaks). Clothes and injuries go on its continuity, the look of the whole film in its art style.
- **A model's prompt is written from the brief, never from another model's prompt.** A change goes into the scene or the shot first, then into each prompt.

`fp package` says which wind-up, impact or detail a prompt leaves out, and which one stands only in the prompt.

## Notes that land

1. **The body, not the emotion.** "Skeptical" gives a cartoon. "Brow knitted, eyes narrowed, lips slightly parted as if about to speak" gives a person.
2. **Name the feeling under the line.** "Disbelief and confusion, not anger." What the character feels matters more than the words.
3. **"As if to say: ..."** is the fastest way to carry intent. It goes in the performance notes, never in the dialogue block, where it gets spoken aloud.
4. **Name the opposite you do not want.** "Stating the obvious, not smug." The model overshoots, so fence it on both sides.
5. **One notch at a time.** "One degree softer, not soft." A big correction swings to the other extreme.
6. **The character's condition:** tired, sick, injured, drunk, cold. It changes how they move and how loud they are.
7. **Nobody freezes by accident.** Outside a pause that the shot asks for, everyone has business between lines: writing, adjusting a sleeve, turning a page, a blink, a small shift of the head.
8. **Direct the listener.** The reaction is often the moment: eyes lifting before an answer, searching the other face, looking up only after being prodded. Say what the listener does while the other speaks.
9. **Cut repeated tics.** If a character looks into the distance twice in one scene, take it out of the prompt.
10. **State the register of realism** for a creature: restrained, natural, understated; a real animal's behaviour as in wildlife footage; the face stays a wild animal's from first frame to last.

## Injuries hold

A wound, blood, a torn sleeve or a lost limb stays as it is until the story changes it. Nobody is clean again because a shot or a scene begins.

1. **Chart it before the prompts.** Each scene says what each one has on them: `fp continuity <p> set <sid> --cast <Name> --injuries "split lip, blood on the chin" --injuries-why "the third punch"`. Parts between commas, each a thing a camera sees, with its side. A scene that says nothing keeps what came before; "none" is written where it is healed or washed off. Somebody else's blood counts.
2. **Carry it in.** A HappyWan or MAGI-2 prompt has a line `Condition:` after its files; a Seedance prompt says it with the subject, an H3 prompt in its first shot. It names what each one brings into the take, in the chart's words, and the same words in every take. Where a picture shows them clean, or a sketch leaves the blood out, the line says so and that the injury wins.
3. **Say when it changes.** The shot where it happens says the moment and what is there from then on. Before that moment the Condition line says they are unhurt.
4. **Say it again in every shot that shows the part,** in a few words ("his lip split, blood on his chin"). A model forgets across a cut. A shot that does not show it stays silent.
5. **A lost limb has one exact place.** "Halfway down the upper arm, above the elbow", in the same words in every take: on the body (how long the stump is, what is no longer there) and on the piece that came off (what belongs to it, where it ends). A picture that shows another place is taken out of the take.
6. **Words carry it.** A picture of the hurt state is made only when the director asks for one: then it is a look of its own (`fp guise`), given to a scene once its picture is there, because a look without one sends none.

`fp package` says which charted injury a prompt does not speak of.

## Always alive

- Say outright that no part of the subject is ever still (in a pause: name the one part that is not), and list the small motions: breath, nostrils, ears or whiskers, throat, jaw, hair or fur, blinks, hands.
- After the main beat, write what the subject keeps doing until the last frame.
- Repeat it in the closing lock: the model lets a subject go dead once its action is over.

## Gaze

- Every figure has a gaze target in every phase, and a line for what it never looks at ("never into the lens", "never leaves that point").
- An off-frame target is named by where it is: "a spot on the table, below the bottom edge of the frame".
- Eye movement is given by axis and size: "tiny vertical flicks on the same point, never sideways".

## A change of state is one switch

When a reaction is the point of the shot:

- Give it one time, and list everything that changes at that instant (the movement stops, the sound cuts off, the lips, brow and ears change).
- Write "all at once, never in separate steps".
- Say what does not change through it (the gaze, the level of the head).
- Give amounts physically: "by a hair", "a few centimetres", "a few millimetres".

## Timing

- **Phases in sub-second ranges** when the beat needs it. Under the standing rule, time is written as the guide clip's own timestamps (`pipelines/film/06-seedance/prompt.md`, rule 3).
- **Write the pauses in.** "He looks down at the table. A breath. Then he answers." The beats between lines are the acting.
- **Speed-talking is a duration problem.** Too many words for the seconds, and characters rush and flatten. Budget about two words a second plus the pauses; cut lines, or split the scene into two generations.
- **Dead pauses: shorten the clip.** If two people stare at each other for five extra seconds, tighten that to half a beat and cut the clip's length to match.
- Estimate how long each block of a scene really takes to play before deciding the clip's length.

## The dialogue block

- Every line word for word, numbered, in order, each with its speaker and a short delivery note. State that these are the only words spoken, that one speaker finishes before the next starts, and that real pauses sit between them.
- Direction stays out of the block.
- Punctuation changes delivery: an exclamation mark turns a dry line cheerful.
- Name the accent and the accents to avoid ("General American, NOT British").
- One exclusions line: no extra, repeated or made-up words; no overlapping speech; the wrong accents by name; no music, subtitles or on-screen text.
- A finding here that outranks the source's examples: notes attached to single words of a line made the model burn subtitles into the picture (`pipelines/film/06-seedance/references/audio-voice.md`). Put word-level emphasis in the notes around the line, not in the lock.

## Performance beat

```
[CHARACTER] (feeling under the line, not [the opposite]): "[exact line]"
Before the line: [what the body does].
On the line: [brow, eyes, mouth, hands], as if to say: [the subtext].
After the line: [the beat that follows].
```

```
MARA (dry, a little tired, not hostile): "You counted the doors twice."
Before the line: she keeps sorting the coins, eyes down.
On the line: her eyes come up, one eyebrow lifts a hair, her hands stop, as if to say: I noticed, and I want you to know it.
After the line: she holds his look for one beat, then goes back to the coins. Mouth level throughout. No smile.
```

## Sound in a performance generation

- Clean dialogue: nothing loud over a line. A character who fires while talking delivers the line without firing; an effect can be added in the edit and cannot be taken out.
- No music in the audio line, so a score does not bury the voice.

## The behaviour lock

A recurring creature or character gets one block that says how it moves and behaves every time it appears (each head of a many-headed creature has its own temperament). It is pasted word for word into every prompt that shows it (`pipelines/film/references/craft/reference-scoping.md`, Locks).

## Notes on a version

```
Attached: the latest version (clip 1) and an earlier version (clip 2).
Keep exactly as is: [the beats that worked].
Fix: [one or two things]. e.g. the delivery on "[line]" is too angry: one degree softer, not soft; disbelief, not anger.
Bring back: [the moment] from clip 2 at [timestamp], on [the right character].
Remove: [the repeated tic].
Change only these. Touch nothing else.
```

- **Salvage.** When a bad version holds one perfect moment, even on the wrong character, that exact movement is described in words and put on the right character in the next prompt.
- **Lock what works.** A beat the director says landed is not reworded in any later version.
- **What Claude reports on a version:** what it shows against the prompt, beat by beat with timestamps (which lines were spoken, who looked where, when each change fell). The director judges it. The review loop and its caps: `pipelines/film/references/craft/generation-method.md`.
