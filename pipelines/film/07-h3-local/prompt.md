# H3: the prompt

How a prompt for MiniMax H3 is written here. H3 makes picture and sound in one pass, on ComfyUI, 4 to 15 seconds a take (`long-take.md` for more). A take that continues from another is written by `carry-on.md` as well. `fp package <p> <jid>` checks what of this a program can check. Written from the form the model was trained on and from what renders showed, in our own words.

The take's mode decides the form:

| The take has | Mode | Form |
|---|---|---|
| no picture | `t2v` | three fields |
| a first picture | `i2v` | first line, then three fields |
| a first and a last picture | `fl2v` | first line, then three fields |
| reference pictures | `ref2v` | six sections |

A first or last picture is a frame of the film: it is shown as it is. A reference picture lends a face, a place or a thing; it is never shown.

## Three fields: words, first picture, last picture

The first line says which picture stands at which moment, in exactly these words, and an empty line follows it. A take from words alone has no such line.

```
For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.
```

```
How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot N) aligns with the S.SS-second mark of the target video.
```

`N` is the last shot, `S.SS` the take's length. Then:

```
integrated_multimodal_description: [Shot 1] <the look in a few words, the shot size, who and where, what happens>. At 00:02.000, <the next thing>. [Shot 2] At 00:04.500, the camera cuts to <...>

overall_soundscape: <the place's own sound, then each sound with what makes it>

non_diegetic_music: N/A
```

All three fields are always there. Music that somebody in the scene plays belongs to the soundscape; `non_diegetic_music` is the score, and `N/A` unless one was asked for.

## Six sections: reference pictures

In this order, each always there:

1. `subject_definitions:` one line for each label. `<Subject 1>` is the person or thing, and which picture shows it: "<Subject 1> is the woman in <Picture 1>: short grey hair, a green oilskin coat." A place: `<Subject 3>` from `<Picture 3>`. A recording: `<Audio 1>` is the voice of `<Subject 1>`. A blockout: "<Video 1> is a clay blockout of these same seconds that supplies camera movement, the cuts, positions, blocking and motion timing", and which block is whom ("the red block is <Subject 1>").
2. `summary:` starts with the kind of work in square brackets, here `[reference generation]`, with `+ audio reference` when a recording lends a voice. Then one or two sentences on what happens from start to end.
3. `retention_analysis:` one line for each picture and recording, with how much of it stays: `fully_preserved`, `partially_preserved`, `attribute_transfer`, `weak_reference`; for a recording `reference` or `weak_reference`. Name what stays (face, hair, coat) and what does not (its white background, its pose). A blockout: "<Video 1> (camera, cuts, blocking and timing): fully_preserved", with the cuts' times, and that its blocks are placeholders the drawn figures replace.
4. `detailed_description:` a sentence on the look, then `[Shot 1] ...` as above, 350 to 500 words for a full take of 15 s and fewer for a shorter one, in proportion (`fp package` says how many): what is over gets dropped or blurred. A label stands where its subject first appears, and again in every shot it is in.
5. `overall_soundscape:`
6. `non_diegetic_music:`

A subject that speaks is written `<Subject 1> (S1)`.

## Shots, time, camera

- `[Shot 1]` has no time. Every later one begins `[Shot N] At MM:SS.mmm, the camera cuts to ...`. Inside a shot a moment is given the same way: `At 00:03.200, she ...`. The times fill the take and never pass its end.
- Three to five beats in a take, one every 2 to 5 seconds. A beat gets the seconds its action needs; a longer one idles.
- **The camera is one move in a shot:** its kind (push in, pull out, zoom, pan, truck, tilt, pedestal, arc, tracking, static, handheld shake, POV, roll), its size (`with small amplitude`, `with large amplitude`), its speed (`at slow speed`, `at fast speed`), and what it moves to. When the framing must hold, write "static shot": even a small, slow push in goes tighter than asked.
- H3 keeps people in the middle. Somebody who crosses a distance needs the camera to travel with them or the background to slide past.

## Speech and written words

- `The baker (S1) says, dry and quiet, <d>[English] We are closed.</d>` Who, how, then the words alone between the marks with their language. The same number for the same voice all through; two at once `(S1,S2)`. Only those who speak have a number.
- About two words a second, three at most, at the moment the mouth moves. Say that the lips close after it.
- A voice nobody is seen speaking: "says in an off-screen voiceover", and that the lips of whoever is seen stay closed.
- A line that goes on over a cut has `<scenetrans>` where the cut falls; one the end of the take cuts off ends in `<cutoff>`.
- Words that can be read in the picture stand in double quotes, and only when a picture shows them already: H3 letters badly.

## Rules

1. **Only what a camera sees and a microphone hears.** A feeling is posture, a gaze, breath, what the hands do. No praise words (cinematic, stunning, epic, 8K, dynamic).
2. **Describe the pictures as they are.** Look at each before writing. One line fixes a person: hair, clothes, what they carry. A closing sentence says what stays the same to the end.
3. **Say what is there.** H3 has no negative prompt, and "no umbrella" brings an umbrella.
4. **An action gets the seconds it takes.** One that takes half a second and is given two leaves a second and a half the model fills by itself. A pause that is wanted has its length and what ends it: "for half a second, then she ...".
5. **A slow change shows from the first frame.** Give it a start: "unchanged until 00:03.000, then the light ...".
6. **What happens out of sight is given to whoever is in sight.** Write it as sound only.
7. **A first picture wins over the words.** What is wrong in it is mended in the picture.
8. **Open in the middle of a movement**, not on a pose, unless the first picture is one.
9. **Handing things over and close work with fingers fail often.** Show the thing already where it ends up, or cut.
10. **Lean and exact.** A prompt too full for its seconds loses things from its beginning.

## Pictures of a take from references

- One view of each person, cut out of the sheet: a sheet with several views on white turns up in the film as a frame.
- Two or three people a take, and one picture of the place. Everybody else in the frame needs a picture too, or they come out as copies of the cast.
- The pose of a picture is copied. When somebody does something big, give it a short take of its own and say in order what they do.
- The pictures weigh more than the words for size and framing: a wide shot from close pictures needs a wide picture.

## Fights and fast action

- One exchange in a shot of about 2 seconds; the big move first, or alone. More action means more shots.
- Open on the contact. The opponent acts all the time, and the move answers what they do.
- Say what a blow does to whoever takes it and to what is around them.
- One side of the frame for each fighter, the whole scene long.

## When a version is off

One block changes, the one that caused it; the seed and the rest stay.

| What is seen | What to change |
|---|---|
| An action is missing | Fewer in that shot, or a longer shot; the one that matters first |
| Somebody freezes | The shot outlasts its action: write the next movement, or cut sooner |
| A cut nobody asked for | A framing word that does not fit what is on screen, or a pose that cannot be reached in the time |
| Too close | "Static shot", or a wider picture |
| Copies of a person | A picture for the others, or an empty background |
| A sheet or a white background shows | One view, cut out |
| Music nobody asked for | `non_diegetic_music: N/A`, and every sound named in the soundscape |
| The wrong person speaks | The number and the name at every line, and that the others' lips stay closed |

## A rehearsal

A draft here can rehearse a paid take. Keep that take's actions, order, times and wording as closely as this form allows: what is looked at is how those words come out as action.
