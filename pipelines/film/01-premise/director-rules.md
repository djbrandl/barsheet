# Director: restraint, plan format, rhythm, handoff

## Restraint rules
1. **The default follows the beat.** Dialogue, comedy and breath beats hold, or make one slow move (rule 11); a hold
   there needs no reason. Action and chase beats — bodies or creatures running, fighting, falling, flying — move with
   the action: track alongside, follow from behind, or track backward ahead of them, low and close, at their speed;
   or cover the beat with 2-3 framings cut on the action. A fight or engagement is planned as more, shorter shots:
   one exchange per shot (H3-tested at about 2 s; six moves in one 2 s shot lost four of them), the headline move
   first. A move too fast to play can be the state before, a cut, and the state after. The blocks carry the closing
   distance, the knockback and who goes down; the blows belong to the prompt. In those beats a held frame is the exception and needs its
   own "because" (a pass-by past a locked low camera; a character pinned behind cover). Every move names its
   motivation and direction; no random drift or shake.
2. **One move per shot**, with a beginning, middle and end. A follow may travel around the same subject (behind ->
   side -> ahead, low -> rising) as one move; any other compound move becomes separate shots or is dropped.
3. **Save the biggest contrast for the turn** (or the chorus peak): the first move of a calm scene, the first close-up,
   the first low angle, the biggest jump in shot size. In an action scene the contrast comes from size, angle, speed (a
   brief slow-motion beat on the impact) or a sudden wide or overhead — not from withholding camera movement.
4. **Comedy holds.** Action and reaction share the frame; hold a beat past the joke; never cut away from the punchline.
5. **Close-ups are earned.** Don't open on one unless the face is the scene; magnify an object only if it pays off.
6. **Signature moves once per video:** dolly zoom, orbit, crane-up / pull-back ending, group hero walk. Record each in
   the ledger.
7. **Handheld only for chaos** (brawl, ambush) — never calm scenes, never random shake. A short shake on an impact
   (a shot fired, a collision, something huge passing the lens) is allowed in action beats.
8. **Screen sides are fixed per scene** unless a beat moves someone on camera; write them down.
9. **One or two characters in motion per shot**; everyone else holds a pose; crowds are texture, not choreography.
10. **Peaks need valleys.** After the turn, release toward affinity: wider, stiller, longer.
11. **Breath scenes look like breath:** wide or medium, still or one slow move, held longer — purpose still stated.
12. **Hold on story lyrics; cut on instrumental hits.** Cuts that must hit a downbeat go at clip boundaries (the editor
    controls those); cuts inside a clip go on the whole second nearest a bar line.

## Director's Plan (output format)
Full contract, column grammar and the refusals the check makes: `pipelines/film/01-premise/references/plan-format.md`. Skeleton of
`plan_vNNN.md`; `beats_vNNN.md` is its header (no `Track:` line), `## Structure` and `## Beats`:
```
SCENE <n> — <name> | clip <N> s | <song section(s)> @ <BPM> BPM (bar = <x> s) | intensity: <low|rising|peak|release>
Location: <name>[, <name>...]
Track: quick | full | direct
Purpose: This scene exists so that the audience <...>.
Conceit (<key>): <the one idea every action plays on> | Test: <one sentence: what every tagged beat must show>   (optional)
Value: <opening> (<+/->) -> <closing> (<+/->) | Driver: <who> wants <what> | Tone: <...> | Type: <drama|comedy|breath|performance>
Blocking: <screen sides, depth planes, heights, eyelines; "never swap sides">

## Structure
D1. <verb> — <function> — <lyric/section> — frame power: <who> — beats 1-2
...
TURN = D<k>

## Beats
1. <one fact> [added if the director did not state it] [<key>: <the move on both sides of the cut>, on action beats when the header has a Conceit line]
...
Count: <N> beats

## Shots
| id | beats | size | lens | height | move | dur | intent | cut |
|---|---|---|---|---|---|---|---|---|
| sh010 | 1-2 | wide | 35 | eye | HOLD | 4 | neutral | <trigger>: hard cut |

## Floor plan
Action line / Journeys / Cameras (one line per shot id)

## Runtime
Total: <N> s | Beats: <N> | Per beat: <x.xx> s | Budget: 1.6-1.9 s per beat

## Shot notes
[sh010 | NAME] <action, positions, screen sides>. Want: <...>. Changes: <...>. Reaction: <...>. Pause: <where, seconds>. Because: <...>. [KEYFRAME CANDIDATE]

## Ledger and checks
Signature moves used: <none | list> -> ledger
Rhythm check: <pass/fail per item>
```

## Rhythm checklist
- [ ] Intensity rises to the turn and releases after it; no monotone escalation.
- [ ] The biggest contrast sits on the turn or the chorus peak.
- [ ] Every move names its motivation; every action-beat hold names its reason; every shot has a "because"; every
      non-neutral table choice (cu/ecu, non-eye height, a move) has an intent.
- [ ] One move per shot; at most one signature move in the scene, none already in the ledger.
- [ ] Shots are 2-4 whole seconds (1-2 bars); a longer shot is a held or releasing shot and says why; story lyrics held;
      sync-critical cuts at clip boundaries.
- [ ] Every cut has a trigger and a cut type (the `cut` cell).
- [ ] Screen sides stated and stable; heights and eyelines written concretely (off-screen partners placed: "Fynn,
      off-screen at belt height, frame left").
- [ ] Floor plan: every camera on one side of the action line; journeys out left to right, back right to left.
- [ ] 1-2 characters in motion per shot; crowds as texture.
- [ ] No two inserts (shots with no character in them) back to back.
- [ ] Seconds per beat inside 1.6 to 1.9, or the overrun is explained.
- [ ] `beats_check.py` passes.

## Handoff
The plan file is the hand-off. The check's cut list (`id start end dur`) is what the next stages read.
- **`Track: full`** -> the **blender-previs** skill builds the director's pre-vis from the plan: proxies and set at real
  heights, one camera per shot on a marker, a stamped still per shot, a contact sheet, the floor plan, A/B lens sheets on
  key shots, and an animatic with the song in which the blocks move through their beats and the cameras make their
  planned moves (limbs never animated). The director sees the contact sheet and animatic, and the
  **blender-blockout** skill builds the fully animated guide clip. Both tracks first pass through the inspiration
  images (film-production, Storyboard: the stills); pre-vis is built from the stills.
- **`Track: quick`** -> inspiration images, then **blender-blockout**.
- **`Track: direct`** -> no inspiration images, pre-vis or blockout: references, then the prompt, written from this plan
  and the references. The plan needs no floor plan.
- On full and quick the prompt skill does not read this plan: the Seedance prompt is written from the blockout's
  hand-off sheet.
- Register the beats (stage 1) and the plan (stage 2) as versions in the film-production ledger, each with what
  the director said of it as a note; a rhythm miss found in pre-vis comes back here, a geometry miss goes to the blockout.

Worked example (the tavern clip directed in the new format): `pipelines/film/01-premise/references/example-tavern.md`. Format contract:
`pipelines/film/01-premise/references/plan-format.md`.
