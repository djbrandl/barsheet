# MAGI-2: the prompt

How a prompt for MAGI-2 is written here. It makes 4 to 30 seconds with picture and sound in one pass, at 1080p, from words alone or with reference pictures, videos and sounds. `scripts/film_production/guide_lint.py` checks what of this a program can check.

Sources, read 2026-12-24, in our own words: Higgsfield's guide (higgsfield.ai/blog/magi-2-prompt-guide-10-prompts-and-settings-that-work), Sand AI's own guide (sand.ai/resource/magi-2-prompt-guide), and fal's page of the model, which is the one that runs it here. Where they differ, the last section says what we do. None of it is proven on a take of ours yet.

## The order

Files first, then the whole in a sentence, then the shots in playing order, then what holds for all of them. In the present tense.

```
Image 1 is <who>: keep <face, hair, clothes>. Image 2 is <the place>: keep its layout and light; take nothing else from it.

A <length>-second <kind of film>: <who, where, what happens, start to end>. <How many shots, joined by hard cuts | one continuous take, no cuts>.

Shot 1 | 0-4 seconds | <title>
<Framing, where the camera is, one move>. <One movement, from where to where.>
Shot 2 | 4-9 seconds | <title>
Hard cut to <framing>. <Movement. The Baker says, dry and quiet, to the courier: "The line.">

Look: <the art style first, then the light: its source, direction and colour>.
Sound: <each sound, and what makes it>. <The place's own sound>. No music.
Locks: <who and what is the same in every shot>. <Who stays on which side of the frame>. No subtitles, no on-screen text.
```

Inside a shot: who, where, what they do, the light, the camera, then what is heard. What stands still comes before what moves. A single short shot needs only the files, one paragraph of 60 to 120 words and the Sound line; speech and exact timing take several hundred words.

## Rules

1. **Files by type and number, in the order the take sends them:** `Image 1`, `Video 1`, `Audio 1`. Every file that is sent is named; none that is not.
2. **One job for each file, and what not to take from it.** Who it is, or the place, a prop, the look, the camera's path, a voice, the score. Several pictures of one person show the same clothes in a similar light.
   - The guide clip (our blockout: plain moving blocks and a moving camera): "The green block in Video 1 is the Baker. Follow its path, the camera and the timing. Take nothing of how Video 1 looks."
   - A clip the take follows, as it is or as its depth, skeleton or motion track ("Follow a Clip" on the take): what the video is, whose motion it is, what to follow, what not to copy. The brief gives these words; put them in as they stand (`scripts/film_production/core/tracks.py`). The motion is the video's: do not tell the moves again. The picture of who moves ends on "Ignore the pose in it."
   - A recording of one line: "Audio 1 is the Baker saying 'We are closed.' in shot 2: this voice, these words, this timing, once. Her lips follow it. Take no room noise from it."
   - A score that is sent: "Audio 1 is the only music", so that no other is added.
   - A label or lettering that has to be read: its exact words, and that it stays sharp and in its place.
3. **A header with its time before every shot,** `Shot 1 | 0-4 seconds | title`. The first begins at 0, each begins where the last one ended, the last ends at the take's length. Times that do not add up are squeezed. A shot that matters has 3 seconds or more; an insert can have 1. Over 15 seconds: timed shots, or one continuous take that says so.
4. **As much as fits.** About this much, so that nothing is rushed:

   | Length | Happens | Spoken words |
   |---|---|---|
   | 4 to 10 s | one movement | up to 10 |
   | 10 to 15 s | one or two that follow from each other | 8 to 16 |
   | 15 to 30 s | three or four | 15 to 40 |

5. **One main subject with two or three things that never change,** in a named place with something in front of them and something behind.
6. **One framing and one camera move at a time.** The move, how fast, from where to where. A second move is a second shot.
7. **Light by its source, direction and colour:** "one amber lamp from the left, the window behind her blue". Words for a mood (epic, moody, cinematic) say nothing to it.
8. **What a face and a body do, not what they feel,** each with its moment. It works out less of a story by itself than other models: what is not written does not happen.
9. **Spoken words in quotes, with who says them, to whom, how fast and in what tone,** each line in its own time. In the language that is to be heard: it is not a translator. A voice from outside the picture: "off screen; nobody's lips move".
10. **Sound on its own line: each one, with what makes it and on what** ("heels on wet stone"). Left out, the model chooses. "No music." unless a score was asked for. A silent take is the take's sound setting, off, not a sentence.
11. **Locks once, at the end, as what stays:** the same coat, the lamp on the left, she never looks into the lens. "No ..." works too, for what must not appear.
12. **Running and driving:** the step or the wheels touching the ground, and things that pass at their own distances. Never "the background scrolls". Speed and direction carry over a cut. A very fast movement gets its own shot, short, with a plain camera.
13. **An art style is named early and once,** with one or two things one can see. For anything drawn, no words for real film or real skin.
14. **15,000 characters at most** on fal.

## Strong and weak

- Strong: speech with its own voice, several shots in one take, a camera path from a video, a cut on a beat of a sound that is sent ("the cut falls at 4.0 seconds, on the drum of Audio 1").
- Weak: very fast movement (the path breaks, things change); small movements in a wide shot of a drawn style come out too smooth; many sounds at once lie flat on each other. Fewer, larger, closer.

## When a version is off

One block changes, the one that caused it.

| What is seen or heard | What to change |
|---|---|
| Something happens too fast, or is left out | Fewer movements, or a longer take; check that the times add up |
| It cuts where no cut was asked for, or does not cut | "one continuous take, no cuts"; or the header with its time, and "hard cut to" |
| Someone changes between shots | The Locks line; the same name throughout; pictures that match each other |
| A reference is copied wrong | Its one job, and what not to take from it |
| The wrong person speaks | Who, on which side, in whose time; "nobody else speaks" |
| A line sounds flat | The pace, the tone, whom they look at while they say it |
| Music that was not asked for | "No music."; or Audio 1 as the only music |
| A fast part falls apart | A shot of its own, shorter, with a plain camera. Do not speed up the whole take |
| The times are written on the picture | "The times are for you; nothing is written on the picture" |

## Where the sources differ

| Question | They say | Here |
|---|---|---|
| How a file is named | Sand AI's own page `@Image1`; fal's example `Image 1` | `Image 1`. The runner turns `@Image1`, `@image_1`, `image_1` and `[Image1]` into it |
| Let the model rewrite the prompt | On unless one says no; Sand AI: turn it off to keep an exact shot plan | Off, always: the prompt is the version the director sees |
| First try | Higgsfield: a short clip | There is no smaller picture: 4 to 6 seconds of what is unsure |
| A clip of a person as motion reference | Offered | Followed (one take each of a clip, its depth, skeleton and motion track, 1080p, one dancer, a camera that stands, 2026-12-31). The figure came out larger and further to the side than in the clip. Only a clip the director gives |

## Not built here

It also starts and ends on a given picture. The app sends references only.
