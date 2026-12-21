# Purpose and beats

## The ideas underneath (sourced in `director_research_findings.md` §1)
- A scene **turns a value** in a character's situation (safe -> unsafe, welcome -> marked). If the value ends where it
  began, nothing happened — the scene is description (McKee).
- A **beat** is a change of behaviour: a new tactic, emotion or shift of power. Beat by beat the changes turn the scene
  (McKee; Stanislavski-based acting practice).
- Ask what the scene's **objective** is; it ends when the objective is won or lost for good (Mamet).
- End on a **button** placed right after the impact — an image, line or feeling — or not at all (No Film School).
- Tell it in pictures (Hitchcock).

## Purpose card
| Field | How to fill it |
|---|---|
| Purpose | "This scene exists so that the audience ___" — learns, fears, laughs at, sees someone differently, rests. |
| Value line | Opening -> closing, each with a charge: "the room ignores Bronson (-) -> the room hangs on his words (+)". Comedy turns too. |
| Driver | One character who wants something; the opposition can be a person, a crowd, an object or the room. |
| Tone | comedy, menace, wonder, calm, triumph, grief. |
| Intensity target | low, rising, peak, release — where this scene sits on the video's curve. |
| Type | **drama** (a value turns), **comedy** (a value turns through a gag), **breath** (no turn: rest, mood, geography), **performance/concept** (imagery carrying the song). |
| Conceit (optional) | The one idea every action plays on, with a test: "Conceit (dance): every fight is a dance move carried on across the cut \| Test: name the move on both sides of each cut." Action beats then carry `[dance: ...]`; every stage downstream is checked for the tag (SKILL.md stage 1). Without a conceit, nothing after the Purpose card tests an action against the idea, which is how s01 take 1 lost the dance at Fury's beat (2026-11-08). |

## Beat functions
| Function | Count | What it does | Camera tendency |
|---|---|---|---|
| Setup | usually 1 | place, who is here, the opening value | wide or establishing; hold or one reveal move |
| Development | 1-4 | tactics, complications, escalation | medium shots; frames tighten as tension rises |
| Turn | exactly 1 | the value flips | the scene's biggest visual contrast (first move, first close-up, size jump, angle change) |
| Reaction | optional | the turn landing on a face or body | close-up or the comic hold |
| Button | 0-1 | closing image, line or feeling | release: wider, stiller, longer — or a held close-up |

Name each beat with an **active verb** ("boasts", "stalls", "dares", "relents"). Record who dominates the frame in each
beat; when power changes, the blocking should change with it — that change is often the visible turn.

## Beats of information (stage 1, the first approved output)
Source: Scenario Labs' previs skill, from Hjalti Hjalmarsson's Blender Studio method. A **beat of information** is one
fact the audience must learn or see. The list is the scene told as facts, before any camera exists.

| Rule | Why |
|---|---|
| One fact per line; two things to learn = two beats | the shot check counts beats, so a beat must be one countable thing |
| Story order, numbered `1..N`, with a `Count: N beats` line | the shot table groups consecutive beats and nothing else |
| A beat names a fact, never a shot or a camera: "the mug is raised", not "close-up on the mug" | the treatment decides the camera; the facts must survive any treatment |
| Mark `[added]` on every beat the director did not state | the director sees exactly what was invented and keeps or strikes it |
| Size the list from the runtime: about 1.6 to 1.9 s per beat for a cinematic cut | 20 s -> 11 beats; 40 s -> about 23. Fewer beats and shots drag; more and the cut cannot breathe |
| A new treatment re-orders the same facts | write a new list (same facts, new order, renumbered) and re-approve it; the shot table never reorders |
| Design each shot from its beats | shots laid over a finished performance miss the facts they were meant to carry |

A beat that is only atmosphere ("the tavern is warm") is not a fact the audience must learn. Either it is the opening
value (then it is beat 1: "nobody is looking at Bronson") or it belongs in the style block, not the list.

## Three levels: dramatic beats, beats of information, shots
- **Dramatic beats** (3-8) are units of meaning: setup, development, turn, reaction, button. They are the structure.
- **Beats of information** (about one per 1.75 s) are the facts inside them. Each dramatic beat lists the information
  beats it contains in `## Structure` (`... — beats 4-5`), and together the lists cover every fact once, in order.
- **Shots** (2-4 s typical) group consecutive information beats. One dramatic beat can take two shots (action, then
  reaction); one held shot can carry two dramatic beats (a comic hold with the reaction inside it, or a turn and its
  button). Write the dramatic beats, then the facts, get the facts approved, then group them into shots.

## Music-video mapping
The D&D videos are narrative-concept hybrids with a sung narration track: no one performs the song on camera by
default (lip-sync to a Suno vocal is unproven in Seedance). Map beats to song sections, not to individual words:

| Section | Job | Beat functions | Visual tendency |
|---|---|---|---|
| Intro | world and tone | setup | establishing wides, one slow move |
| Verse | story advances | development | mediums; held shots under story lines |
| Pre-chorus | tension rises | escalation | frames tighten, cuts quicken |
| Chorus | emotional statement, recurring motif | peak image | the same visual motif returns every chorus, stronger each time |
| Bridge | the turn | turning point | the biggest contrast in the whole video |
| Final chorus | payoff | strongest motif | the motif at full scale |
| Outro | release, button | button | held wide, pull-back, quiet close-up |

**Bar arithmetic (4/4):** one bar = 240 / BPM seconds — 2.0 s at 120 BPM, 2.4 s at 100, 1.5 s at 160. Shot durations in
the table (`dur`) are whole seconds, usually 2-4 s, and cuts inside a clip are baked in. So:
1. Cuts that must hit a downbeat go at **clip boundaries** — the editor places those freely.
2. Cuts inside a clip go on the whole second nearest a bar line (at 120 BPM every 2 s is a bar).
3. Size shots to 1-2 bars; a phrase (8 or 16 beats) is a natural place for a scene change.
4. Hold a story lyric in one shot; save fast cutting for instrumental hits, fills and the chorus. A hard cut on the
   first downbeat of the chorus is the most reliable lift in the edit.
5. Fast montage (shots under 2 s) is unreliable inside one Seedance clip — build it from several short clips joined in
   the edit.
