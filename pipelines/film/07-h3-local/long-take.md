# H3: one take longer than a job

A job with continuity `chain` is one take without a cut, made in 2 to 6 parts. Each later part opens on the last 39 frames (1.625 s) of the part before it, picture and sound, and the two are faded into each other there. `fp package <p> <jid>` builds the plan and checks it; `h3_render.py chain` makes it.

| Parts of 209 frames | Length | Joins at |
|---|---|---|
| 2 | 15.79 s | 8.71 |
| 3 | 22.88 s | 8.71, 15.79 |
| 4 | 29.96 s | and 22.88 |
| 5 | 37.04 s | and 29.96 |
| 6 | 44.13 s | and 37.04 |

## Pictures

One panel for each part, in the shape of the film: the same person, clothes, place and light. The first part opens exactly on its panel. The others are references for face, clothes and place; nobody has to arrive in their pose. Look at every panel and write from what it shows.

## Words

- **One header for all parts, the same to the letter:** who (hair, face, clothes as in the panels), where, the light and the look, "one continuous take with no cuts", how the camera behaves, what stays the same. It names no panel.
- **Each part has its own beats,** in that part's own time from 00:00.000, and names only its own panel (`@panel2` in part 2).
- **Part 1** opens on `@panel1`: its framing in words, and the first movement a few tenths of a second in.
- **In every later part, 00:00.000 to 00:01.625 is already on screen.** Write where the person is and how they are at the end of the part before, as a state. An action written there is played twice.
- New action begins after 00:01.625 and goes on from that state. A pose that cannot be reached in the time turns into a cut: 0.6 s for each change at the least.
- **The framing changes only by a camera move that is described,** 1.5 s or more for a large one. A framing word that does not fit what is on screen makes a cut.
- Describe only what is in the frame: something below its edge pulls the camera out.
- Only the first part starts something and only the last one ends it.
- One line on sound closes every part: the room, the steps, and whether there is speech or music.

## Making one part again

A whole run keeps its parts beside its video (`take_N.parts`). One of them can be made again with a new seed, and nothing else: "Make This Part Again" on the part's row under Every setting, or `fp job <p> <sid> segment <jid> again <k> [--from N] [--seed N]`, `fp package <p> <jid> --write` and `h3_run.py <job folder> --part <k> --go`. The result is a new version of the take, as long as the old one; the version it started from stays.

- **What is held.** The new part opens as it does in a whole run: part 1 on its panel, a later one on the last 39 frames of the part before it, picture and sound. When a part follows, it is also held, picture only, on the first 22 frames of that part.
- **It cannot change how it ends.** The part after it is kept, so the new one has to arrive in the same pose, place and framing. Another ending is a new whole take.
- **Its sound is new up to the cut.** The picture cuts to the kept part 17 frames into the held ones, and the sound fades over into that part's in an eighth of a second. A line or a sound that ran across the join does not go on.
- **Where to look:** just before the cut, which is 0.9 s before that join's time in the table above. The held frames come back near the kept ones and not the same.
- The last part has nothing after it: no held end, and it is faded in as in a whole run.
- **Only the seed may differ.** With another prompt, panel, size, number of steps or another part's seed changed since that version, the take is generated whole. A version from before parts were kept has none: generate the take once more.

## Its limits

The sound of a part takes over at the join. A replayed movement or a hidden cut, when there is one, sits just after a join: that is where to look.
