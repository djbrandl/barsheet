# HappyWan: the prompt

How a prompt for HappyWan (and HappyWan Prime: the same model, faster) is written here. It makes 2 to 45 seconds with picture and sound in one pass, from words alone or with reference pictures, a guide clip and sounds. `scripts/film_production/guide_lint.py` checks what of this a program can check.

Sources, read 2026-12-23, in our own words: Higgsfield's guide (higgsfield.ai/blog/happy-wan-prompt-guide), Pika's guide (pika.art/learn/happywan-prompt-guide), the model's page on Replicate (replicate.com/alibaba/happywan), which is the one that runs it here; and, read 2026-12-31, Alibaba's own guide (alibabacloud.com/help/en/model-studio/happywan-video-generation-prompt-guide). Where they differ, the last section says what we do. Proven on a take of ours: a clip that is followed, and framing pictures (one take the director approved, 2026-12-31). The rest is not.

## The order

Files first, then the film, then its shots in playing order, then what holds for all of them:

```
Image 1 is <who>: keep <face, hair, clothes>. Image 2 is <the place>: keep its layout and light; ignore <what is not wanted>.

Image 3, Image 4 and Image 5 are rough storyboard sketches of this scene, each named at its shot below. Take from each only <the framing, where each figure stands, which way he faces and his pose>. Take nothing of how they look: <not the line art, the perspective grid, the flat background or the clothes drawn in them>. <Who> looks as in Image 1 and the place as in Image 2.

Condition: <who comes in hurt, bloody or torn, in the chart's words; that it holds in every shot; where a picture shows them clean, that this line wins>.

A <length>-second <kind of film>: <one sentence, start to end>. <How many shots, joined by hard cuts | one take, no cuts>.

0-4s: <shot size, where the camera is, one move>, framed and posed as in Image 3. <One main action, and how it ends.>
4-9s: Hard cut to <shot size>. <Action. "The line," she says, dry and quiet.>
9-13s: <...>

Look: <the art style first, then light with its direction, colour, material>.
Sound: <each sound by name>. <The place's own sound>. No music.
Rules: <who and what is the same in every shot>. <Counts: exactly one lantern>. <Who speaks; nobody else does>. No subtitles, no on-screen text.
```

A single short shot needs only the files, one paragraph and the Sound line. The paragraph of framing pictures stands only when the take sends some, the Condition line only when somebody is hurt, bloody or torn: how it is charted and carried is in `pipelines/film/references/craft/performance-direction.md`, "Injuries hold".

## Rules

1. **Files by type and number, in the order the take sends them:** `Image 1`, `Video 1`, `Audio 1`. Every file that is sent is named; none that is not.
2. **One job for each file.** Say what it is and what to take from it, and what to ignore. A face, a place, a prop, a look or a voice; not two of them.
   - Name the few things to keep. Do not describe the picture again: a second description pulls away from the picture.
   - A look: "match the colour and brushwork of Image 4; do not copy what is in it."
   - The guide clip (our blockout: plain moving blocks and a moving camera): "The green block in Video 1 is the Baker. Follow its path, the camera and the timing. Take nothing of how Video 1 looks."
   - A clip the take follows, as it is or as its depth, skeleton or motion track ("Follow a Clip" on the take): what the video is, whose motion it is, what to follow, what not to copy. The brief gives these words; put them in as they stand (`scripts/film_production/core/tracks.py`). The motion is the video's: do not tell the moves again. The picture of who moves ends on "Ignore the pose in it."
   - A framing picture (a frame of the clip a shot came from, or a storyboard panel; the brief lists it as `framing` with its shot): it gives the framing, where each figure stands, which way each faces and the pose, and nothing else.
     - All of them are named once, each by its number, in one paragraph after the other files: what is taken from them, what is not, and which picture each person and the place look like. Their look is never taken: a sketch's line art, the thin lines of its perspective grid, its flat background and the clothes drawn in it would come through. A grid is named for what it is, and the Rules line says what is there instead: "The sky is plain cloud and the ground plain bare earth: no grid and no thin guide lines across them." A line that is wanted there (a beam of light, a smoke trail, speed lines) is named in the same sentence as the exception.
     - Each is named again at its own shot, after the camera: "framed and posed as in Image 4". Two of one shot: "framed as in Image 9 at the start and as in Image 10 at the end", or at the moment of the pose, "At 3.4s ..., posed as in Image 6".
     - The shot's words and its picture say the same pose. Where they differ, the words are changed, and the shot's action with them: the picture is what the director drew.
     - The Look line names the pictures the look comes from by number ("as in Image 1, Image 2 and Image 3"), never "as in the images". The Rules line says once what no shot may look like: "No shot looks like a sketch."
   - A voice: "Audio 1 is the Baker's voice, for every line she says."
   - A recording of one line: "Audio 1 is the Baker saying 'We are closed.' in shot 2: this voice, these words, this timing, once. Her lips follow it." The words stand in the prompt exactly as in the recording, and the shot is long enough for them.
3. **A time range before every shot,** `0-4s:`. The first begins at 0, each begins where the last one ended, and the last ends at the take's length: a shorter last shot is stretched. Over 15 seconds this is a must; with cuts, always.
4. **One main action and one camera move in a shot.** Name the move in plain film words, where it starts and where it ends: "slow push-in from a medium shot to her eyes". Several moves in one shot shake. For one long take: "one continuous take, no cuts", and what the camera passes, in order.
5. **Say how a shot ends,** and open the next one from there: the same pose, the same side of the room.
6. **Say where everyone is.** "The baker on the left, the courier on the right", tied to a thing in the room. Two people without places run into each other.
7. **What a face and a body do, not what they feel:** a dropped gaze, pressed lips, a held breath, each with its moment. "Slightly", "slowly", "a brief pause" hold a performance back.
8. **A blow has weight:** where it lands, what the body does, what it moves (dust, water, cloth). Footwork before arms.
9. **A voice-over is not in the prompt.** The cut plays it. The Rules line says "Nobody speaks", or names the only one who does, and nobody's lips form its words.
   **Spoken words in quotes, with who says them and how.** The language, when it is not plain. Short enough for their shot: about two words a second, three at most. Whoever speaks has their mouth in sight: turn the head first.
10. **Sound on its own line, each sound once.** The model adds its own when nothing is said, so write "No music." unless a score was asked for. A score: its kind, tempo, instruments and where it changes.
11. **A thing that travels has a route:** in her pocket until 4s, then in her hand, on the table from 9s.
12. **Rules once, at the end.** The same person, clothes, props and light in every shot; exact counts; who may speak; what must not appear. Here, "no" and "never" are allowed. The same name for a person or a thing every time, everywhere.
13. **An art style is named early and once,** with one or two things one can see (cel shading, visible brush strokes). For anything drawn, never "photorealistic", "8K", film stock or real skin: they pull it to live action.
14. **25,000 characters at most** on Replicate.

## Strong and weak

- Strong: camera work, wide shots, water, fire, weather, physical action, acting with sound, animation, one long take.
- Weak: hands and small objects in close-up, small lettering, exact details of a product, the same style from one take to the next. Keep small things large in frame or still. For several takes of one film send the same pictures and end on the same Rules line.

## When a version is off

One block changes, the one that caused it.

| What is seen | What to change |
|---|---|
| Sound that was not asked for | Name the sounds; write "No music." |
| The camera shakes or wanders | One slow move in that shot, or a locked camera |
| Two people swap or blend | Where each stands, and what each does |
| Someone changes between shots | The Rules line: same person, clothes, light; the same name throughout |
| A reference is copied wrong | Its one job, and what to ignore; take out the second description |
| A sketch's lines, its grid or flat colours show in the video | The paragraph of the framing pictures: what is not taken; the Look line names its pictures by number |
| A pose is not the picture's | The shot's words say another pose: bring them in step with the picture |
| The end drags | The last range ends at the take's length |
| Hands or small things melt | A sharper picture, less movement, not in close-up |
| Acting is too much | The exact expression and how strong; "slightly", "a brief pause" |
| Lines rushed or words missing | Fewer words or a longer shot; "an unhurried pace" |
| Too real for a drawn style | Remove the words for real; describe the drawing |
| A fight looks stiff | Where it lands, footwork, weight; vary the rhythm |
| People jump around | Tie them to things in the room |

## Where the sources differ

| Question | They say | Here |
|---|---|---|
| How a file is named | Higgsfield `@image1`; Pika `@Image 1`; Replicate `Image 1` | `Image 1`. The runner turns `@Image 1`, `@image_1`, `image_1` and `[Image1]` into it |
| Describe the reference? | Higgsfield: no. Pika and Replicate: name what to keep | Name what to keep, in a few nouns |
| First try | Higgsfield 720p; Pika 480p or 720p; Replicate 480p, short | 480p unless the take says otherwise |
| A clip of a dancer or actor as motion reference | Pika offers it | Followed (one take each of a clip, its depth, skeleton and motion track, 480p, one dancer, a camera that stands, 2026-12-31). Only a clip the director gives |
| A picture for a shot's framing | Alibaba: a loose kind (a storyboard, "match the composition of Image 1") and a strict one (keyframes, a shot grid: followed to the pixel) | The loose kind, as a reference picture with one job. The strict kind would bring the sketch's look with it: not used |
| 4K and HDR | Higgsfield, on Prime | Not on Replicate |

## Not built here

The model also starts or ends on a picture, edits a clip and extends one. The app sends references only.
