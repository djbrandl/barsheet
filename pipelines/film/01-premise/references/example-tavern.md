# Worked example — directing the tavern clip

Illustrative only (format, not campaign canon). This is a stage 2 plan file (`plan_v001.md`). The header, `## Structure`
and `## Beats` below are copied verbatim from the approved stage 1 file (`beats_v001.md`, which is the same text minus the
`Track:` line); the `Track:` line, `## Shots` table, floor plan, runtime and shot notes are what stage 2 adds.
`python scripts/film_production/beats_check.py` passes on this file; the exact table contract is `plan-format.md`.

**Input:** Bronson stands on a bench, spreads his hands and starts telling the tale to the tavern; Fury and Fynn react;
the whole room turns to him and he raises his mug. Intro of the song, 0:00-0:20, assumed 120 BPM (bar = 2.0 s). One
20 s clip. Tone: warm comedy. Intensity: low, rising to the first lift. Ledger: no signature moves spent yet.

SCENE 1 — Bronson takes the room | clip 20 s | Intro @ 120 BPM (bar = 2.0 s) | intensity: low -> rising

Location: the tavern

Track: full

Purpose: This scene exists so that the audience meets the party and sees who Bronson is — an earnest giant whose
sincerity wins a room.

Value: the room ignores Bronson (-) -> the room hangs on his words (+) | Driver: Bronson wants the tavern's attention |
Tone: warm comedy | Type: comedy

Blocking: Bronson centre on the bench; Fury seated frame left; Fynn frame right on a stool; patrons background. They
never swap sides. Heights: Fury reaches Bronson's chest, Fynn his belt.

## Structure
D1. murmurs — setup — intro bars 1-2 — frame power: the room — beats 1-2
D2. climbs — development — the bench bows under him — frame power: Bronson (comic weight) — beat 3
D3. declares — development — his one spoken line — frame power: Bronson — beats 4-5
D4. doubt / delight — reaction — Fury unimpressed, Fynn thrilled — frame power: the friends — beats 6-7
D5. turns — TURN — every head in the room swings to him — frame power: Bronson — beats 8-9
D6. toasts — button — mug raised overhead, the room still — frame power: Bronson — beats 10-11
TURN = D5

## Beats
1. Nobody in the full, loud tavern is looking at Bronson. [added]
2. Bronson gets to his feet at the centre table, enormous beside the crowd. [added]
3. Bronson steps onto the bench and it bows under his weight.
4. Bronson spreads both hands to the room.
5. He speaks the line that starts the tale.
6. Fury, seated frame left, lifts one eyebrow: unimpressed.
7. Fynn scrambles onto his stool, thrilled.
8. The nearest patrons stop talking mid-sentence. [added]
9. Every head in the room swings toward Bronson.
10. Bronson raises his mug overhead.
11. The room hangs silent on him. [added]

Count: 11 beats

## Shots
| id | beats | size | lens | height | move | dur | intent | cut |
|---|---|---|---|---|---|---|---|---|
| sh010 | 1-2 | wide | 35 | eye 1.5m | HOLD | 4 | neutral | as he plants a boot on the bench: hard cut |
| sh020 | 3 | mws | 35 | eye | tilt up (character movement) | 2 | the move only follows his rise, so his size and the bowing plank land in one gesture | as his weight settles: hard cut |
| sh030 | 4-5 | mcu | 50 | eye 2.3m | HOLD | 4 | neutral | on his last word: hard cut |
| sh040 | 6-7 | wide | 28 | between 1.1m | HOLD | 4 | a mid-height camera keeps Fury's and Fynn's size gap readable in one frame | as Fynn settles on his stool: hard cut |
| sh050 | 8-11 | wide | 24 | eye 1.6m | pull out (reveal) | 6 | the turn gets the scene's biggest change: the pull-out reveals the whole room turning, then settles | held to the end of the clip; the next scene cuts in on the bar line |

## Floor plan
Action line: the front edge of the bench, running left to right between Fury's table (left) and Fynn's stool (right).
Every camera stands on the room side of that line, looking at the bench; no cut crosses it, so Fury stays frame left and
Fynn frame right throughout.

Journeys: nobody crosses the room. Bronson rises at the centre table and steps up onto the bench in place. Fynn's
scramble onto his stool runs left to right (out) into frame right and stays there. Nobody returns, so no right-to-left
journey is needed.

Cameras:
- sh010: at the back of the room, standing eye height, centred on the centre table, patrons in the foreground left and right.
- sh020: moved in to about 3 m in front of the bench, chest height, tilting up with him.
- sh030: in front of the bench at his eye line on the bench, a long step away, square to him.
- sh040: on the room side about 6 m back, 1.1 m high, centred between Fury's table and Fynn's stool.
- sh050: behind the patrons at the back of the room, 1.6 m high, facing the bench; pulls back toward the door as the heads turn.

## Runtime
Total: 20 s | Beats: 11 | Per beat: 1.82 s | Budget: 1.6-1.9 s per beat

## Shot notes
[sh010 | THE ROOM] Bronson rises at the centre table, midground; nobody looks. Because: setup — place and the opening
  value (ignored); the stillness saves the scene's first real move for the turn.
[sh020 | THE BENCH] He plants a boot and steps onto the bench; the plank bows, a mug rattles. Because: comic weight and
  his size in one move that only follows him.
[sh030 | THE LINE] He spreads both hands and delivers the line. Because: the line is the beat; close framing keeps his
  voice faithful; held so the image doesn't fight the words.
[sh040 | THE FRIENDS] Fury, frame left, lifts one eyebrow; Fynn pops up into frame right from the bottom edge as he
  scrambles onto his stool, grinning. Because: reaction beat; comedy holds with both reactions in one frame; the height
  gag enters from the bottom edge instead of being explained. [KEYFRAME CANDIDATE if heights drift]
[sh050 | THE ROOM TURNS] The nearest patrons stop mid-sentence, then every silhouette turns toward Bronson, who raises
  his mug overhead; dust sifts from the beams; the move settles into a held wide. Because: the turn gets the scene's
  biggest change (first real move, widest frame) and the button rides inside the same shot, so the scene releases
  instead of cutting again. Six seconds on purpose: after the turn the plan goes wider, stiller, longer.

## Ledger and checks
Signature moves used: none (this pull-out reveals the room; it is not the video's ending crane)
Rhythm check: rises to the turn and releases in the same shot (pass); biggest contrast on the turn (pass); every move
  motivated, one per shot (pass); cuts at 4/6/10/14 s land on bar lines at 120 BPM (pass); spoken line held (pass);
  1-2 characters in motion per shot (pass); sides stated (pass); 1.82 s per beat sits inside the 1.6-1.9 budget (pass).
