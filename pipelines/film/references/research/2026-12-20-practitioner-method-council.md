# Council transcript: absorbing a practitioner's AI-film method (2026-12-20)

A dated record. Open it only to reopen the decisions it informed; the live method is in `pipelines/film/references/craft/`. Run with the llm-council skill: five advisors, five anonymous peer reviews, one chairman, all on Fable.

## Original request

The director supplied a practitioner's write-up of a full long-form AI video method and asked for it to be picked apart, made generic (nothing specific to the source's own film), and landed as a framework, skills and a harness for D&D-session shorts on Claude, ComfyUI and fal or Replicate.

## Framed question

DECISION: How should a solo AI-film operator absorb a proven practitioner write-up into an existing, gated production pipeline: what is the generic method worth keeping, what is incidental, how should the conflicts with the operator's standing rulings be handled, how should it be cut into skills, and what harness should be built first?

WHO IS ASKING
One person ("the director") with Claude acting as first assistant director. Local RTX 5090 with ComfyUI (Krea 2 for stills, MiniMax H3 for local video), Blender for pre-vis, and paid Seedance 2.5 through the fal.ai or Replicate API (credits on hand; open to Dreamina if the cost is comparable). House rules: local-first; every paid job needs the director's go with a price; the director alone judges picture quality and Claude reports only measurable facts; one step per turn. Intended use: short videos built from the director's D&D campaign sessions (a recurring party, monsters, locations, dialogue, fights) and other creative shorts. One prior production on this pipeline: a 40 s D&D music video, $27.79 spent; early takes disappointed; the process was reset once after the assistant ran steps out of order and burned budget.

THE SOURCE
A write-up by a small team that makes long-form, widely watched AI video episodes with Seedance 2.5 and image models. It is six skills plus two full worked prompts. Digest of its method, with the specifics of their film removed:

A. Designing creatures and characters (image stage)
1. Never prompt the category noun alone: it returns the average everyone else gets. Start from a real, named base (a real animal, a real kind of person) with real anatomy, then add one to three "wrong things", each described as a physical object: where it attaches, how many, what it is made of, what it ends in. Stop at three. Describe objects, not adjectives.
2. Never hand over one design. Write 6 prompts for 6 takes (vary the base or the wrong thing). The director picks parts from each; merge them into one prompt. Then number every version and change ONE thing per version. A hero design can take dozens of versions (one took 88).
3. Fixed prompt order: opening ("A real photograph of"), base and its size against a familiar object, framing (full body, slight three-quarter, pose, ground), real anatomy in plain words with exact colours, the wrong things, wear (scars, dirt), a scale object beside it, a fixed neutral grey studio backdrop with even light and a lens, settings last. Low stylisation for cute, high for menace.
4. The same neutral backdrop on every design, so the video model takes the subject and nothing else. A group or pack is ONE image with each member described differently. Locations are separate images with no subject in them.
5. Seen once: one full-body image, no sheet. Recurring, or details that must match shot to shot: a sheet.
6. A failure table: generic result (restore the base's name and anatomy), toy or render look ("real photograph" plus wear), parts fighting (cut to one wrong thing), blur (state material and what it ends in), no sense of size (scale object), the video model copies the design's pose ("appearance only, never its pose or framing").

B. Story
7. Flip the audience's expectation inside the first 3 seconds: set up the obvious outcome, deliver the opposite reaction.
8. Write every shot down (one bullet with timing) before generating; letting the model pick shots gives random clips.

C. Look. Core claim: "the video model copies what it SEES in a reference far more than what it READS in a prompt."
9. Bake the look into image plates; feed the video model only the slice of each plate it needs; back the plates with short text locks reused word for word.
10. Character sheets: a likeness seed blended from several references rather than a generic face; generate wide and select narrow; at most one or two chained edits (each edit softens the image and the mush carries into the video; regenerate and mask instead); the face close-up is the anchor; light sheets evenly; run one or two short motion tests before approving, because about half of assets that look fine as stills fall apart in motion.
11. Location plates carry a lens profile written as visible evidence, not adjectives (vertical oval bokeh named on what it sits on, one named focus point 1 to 3 m away, soft edge fall-off, one restrained flare from one named source, film grain, 2.39:1, three-quarter angle looking into depth). Focal length by job: 24 mm establishing, 35 mm depth layers, 40 mm tight interiors; faces 50 or 85 mm, never 24.
12. Lighting plates, to fight the model's pull toward flat even exposure: one hard directional key, a rim or backlight, deep shadow that still holds texture, motivated practicals, warm/cool contrast, shot from the shadow side; plus sky or world plates so interiors and exteriors share one light. Then a "lighting lock": one text block describing what the plates share, including a NEVER line (what the light must never become), tested across 5 to 10 generations, then reused verbatim for that location.
13. Prompt assembly: every reference gets ONE scoped line saying what to take and what NOT to take ("designs only, never poses, expressions or framing"; "a LOOK reference only: materials, colours and light; no shot is framed like it"; "lighting only, not composition"). Sizes are also stated in words. Add the lens lock, the lighting lock and, where the scene calls for it, a shadow-side block that always ends "never crushed to black". Fewer words per shot on busy scenes. Describe the look in prompts, never brand names.

D. Multi-shot prompt grammar (no guide video; a start frame and/or reference images)
SCENE CONTEXT (short) / OUTPUT (duration, fps, shot lengths, hard-cut times, no music) / ACTIVE REFERENCES (scoped lines) / per SHOT: FIRST FRAME, OPTICS (lens, focus distance per layer), CAMERA (height, angle, one move with its distance), ACTION in sub-second timestamp ranges including gaze targets and "always alive" micro-motion, AUDIO / HARD CUT / GLOBAL LOCK (restates every invariant) / LIGHTING per shot. One 16 s output held 4 shots and 8 references. One 5 s single reaction shot took 78 runs over 15 prompt versions.

E. Performance direction
14. Review loop: watch every take before running another; run the same prompt 2 to 3 times before changing it (one bad take can be a fluke); give Claude the clip, not just notes; salvage good moments from bad takes by describing them exactly; lock what works ("this part is perfect, don't change it"); fix one or two things per round; save every working prompt; cap about 5 generations per usable clip, and past 7 stop and splice the best parts.
15. Notes: describe the body, not the emotion; name the feeling under the line; "as if to say: ..."; name the opposite you do not want; adjust one notch ("one degree softer, not soft"); remember the character's condition; nobody freezes (give everyone business between lines); direct the listener; cut repeated tics.
16. Dialogue word for word, numbered, declared "the only words spoken"; direction kept out of the dialogue block (it gets spoken aloud); fewer lines per generation (speed-talking is a duration problem); write the pauses in; shorten the clip to remove dead pauses; punctuation changes delivery.
17. References leak into the shot, so clean them; keep an expression bank; use screenshots as start and end frames so cuts join; make a second angle of a room when its layout keeps breaking; fill one gap in the edit rather than regenerate a scene.

F. Voice lock ladder
18. The model picks a voice partly from the face; text descriptions drift between shots; an audio reference holds. Ladder: a voice brief (kept in every prompt) -> a cheap short text-only test run 2 to 3 times at final resolution -> a recorded human read of 10 to 15 s -> a "voice donor" (generate a different face that sounds like the voice you want reading the lines, pull its audio; one line in six deliveries to find the read fast) -> process once by hand for masks, radios or creatures -> lock: one named 10 s clip attached on every speaking shot with a "voice only, never a shot" line and the accent to avoid. Optional "video character sheet" (a 10 s split-panel look-and-voice clip) only when a likeness keeps drifting, because video references cost 2 to 3 times more.

G. Production economics
19. The first pass is 80% and goes into a rough cut early; never perfect one beat before the scene exists cut together.
20. Draft at 480p for blocking, camera and timing, finish at delivery resolution; test complex motion at 720p; results change between resolutions; to test one moment cheaply, shorten the clip rather than lower the resolution.
21. Test every asset with 1 or 2 generations before building scenes on it; lock assets AND prompts (one shared behaviour prompt per creature or character).
22. Every generation has ONE job and is labelled: PERFORMANCE (clean dialogue, minimal blocking, no loud effects over lines) or BLOCKING/ACTION (no dialogue). Check the inventory of approved takes before planning more.
23. Never paste script dialogue into a prompt; translate the feeling into what faces and bodies do; budget real durations with pauses.
24. Deliver 3 or 4 confident takes per shot to the edit; revisions target exact moments; check continuity with neighbouring shots.
25. Log every take: WIN (which part of the prompt caused it), FAIL (likely cause), FLAG (the exact words that tripped a content filter). Check the log before every new prompt. State a plan's cost before running it.

H. Pre-vis to video
26. "Castless plate": block the scene and camera in Blender with stand-ins, then render it WITHOUT the characters (a flat fast render, 24 fps), opening on a 1 s static wide of the whole location. The prompt says the video is for camera position, camera movement, timing and geography only, contains no characters, the cast comes from the character images, and the look comes from the location image, not the pre-vis. Each character is placed by a measurable position.
27. "ADD SHOT: after [beat], cut to a [size] of [character] [action]. Hold for [n]. Then cut back to the previz camera exactly where it left off." This adds coverage the pre-vis never blocked.

THE EXISTING PIPELINE (the director's rulings, in force)
- Six gated steps: premise (beats, then a shot plan) -> inspiration stills -> pre-vis and blockout in Blender -> character sheets locked -> location sheets locked -> Seedance prompt and take. One ledger records versions, costs and the director's verdicts.
- Guide video: the blockout shows the cast as plain MOVING blocks (no limbs: an early paid take copied box limbs literally) with a fully animated camera. Rulings: "every event the audience must see is a keyed event in the blockout"; a parked block locked the character in place. The prompt names the guide video the absolute authority for camera, timing and positions; the prompt owns identity, performance and sound.
- Prompt grammar: five sections (Subject with reference definitions stating what each may and must not define, Action in timestamped phases read off the guide clip, Camera as delegation plus prohibitions, Style, Constraints), modelled on one job the director admires. "Describe, never narrate": no premise or mood paragraphs. Guide clips run 10 to 15 s.
- "One image, one purpose": no multi-panel sheets or collages; one full-body figure on white per image; one location plate per shot camera, painted from the blockout, because trials here showed the model follows a plate's framing over the guide video's.
- Not present today: lighting plates, a lens profile, reusable text locks, a take log at prompt-fragment level, generation labels, a draft-first policy, an asset motion-test gate, a design-variant method. The character-sheet step is still a draft contract. Voices: a words-only identity card plus an audio reference clip (local Voicebox, or ElevenLabs clones).
- Hard limits: never guide the video model with animated bodies, poses, mocap or filmed reference; the director judges all quality.

COSTS ON HAND
fal Seedance 2.5 per output second: 480p $0.22, 720p $0.47, 1080p $1.16. With a guide video the rate is multiplied by 0.6 but input and output seconds are both billed (30 s at 720p with a same-length guide is about $17; at 1080p about $42). Image and audio references are free. Draft mode is 480p, completed later at 1080p only. The write-up's Dreamina figures: a 30 s draft at 480p about $4.50, full quality about $30, with video references $60 to $90 or more.

WHAT IS AT STAKE
Wasted paid generations and weeks of work if the wrong parts are adopted, or if standing rulings are overturned on reputation alone; equally, proven practice ignored because it conflicts with rulings made from two or three trials. The director wants completeness (no important concept dropped), generic method (nothing specific to the source's film), and a structure of skills plus a harness to run D&D shorts on.

QUESTIONS FOR THE COUNCIL
1. Which practices are generic and load-bearing, and which are incidental to the source's tools, team size, genre or that one film?
2. The conflicts: (a) castless guide video vs moving blocks; (b) text-directed shot-block grammar with a scene context vs guide-video-authority grammar with "never narrate"; (c) multi-panel and pack sheets with scoped tags vs one image, one purpose; (d) look-only location references plus lighting plates vs one framing plate per shot camera; (e) grey backdrop vs white. For each: adopt, reject or trial, and the cheapest trial that would settle it.
3. How should it be cut into skills for a solo operator (one umbrella, or several craft skills), and where does each craft attach to the six steps?
4. What should the harness do first (a generation planner with prices, a take log, a library of locks, take caps, an asset test gate, draft-first runner flags), and what should NOT be automated?
5. What does a solo operator making D&D-session shorts need that this team write-up does not cover?

## Advisor responses

### The Contrarian

**The source contradicts itself, in the director's favour.** Its core claim (C) is that the model copies what it sees over what it reads. Yet 13's scoped lines are text asked to overrule an image, and 6 and 17 admit the leak happens anyway. The rulings behind (c) and (d) are the stricter application of the source's own claim. Keep them; the burden of proof sits with the source.

**The economics do not transfer.** 14 and 24 assume 5 takes per clip and 3 to 4 delivered per shot; one 5 s shot took 78 runs. A 15 s guided take is about $21 at 1080p, so the source's cap is about $104 per clip, against $27.79 for the whole prior film. Caps must be in dollars, not takes.

**"Cheapest trial" is a mirage.** By the source's own rules one take is a fluke (14) and results change between resolutions (20). Settling five conflicts means two arms, three takes each: 30 paid takes, about $40 as 5 s 480p clips, proving nothing about 1080p. Trial only the conflict blocking the next short. For (a), test a fight beat with traversal; a static dialogue shot cannot expose the difference.

**The recorded failure was process, not craft:** steps run out of order. Several new skills plus a harness enlarge that surface, and "completeness" is the trap: one 40 s film is too little evidence to standardise 27 practices. Build one thing first: a priced plan with a dollar cap that the director approves. Never automate reruns or take selection.

**Missing for D&D:** 1 and 2 invent creatures, but canonical monsters arrive with fixed designs. A five-member party in one fight frame is the identity-bleed worst case the write-up does not cover. 18's video character sheet collides with the hard limit on body reference.

### The First Principles Thinker

**You are asking the wrong question.** "Adopt, reject or trial 27 practices" treats the write-up as a rulebook. It reduces to three laws, and your rulings already obey them.

**Law 1: the model copies what it sees (C).** Box limbs copied, a parked block freezing a character, plate framing beating the guide: the same law behind 4, 6, 13, 17 and 26. So a, c, d, e are one question each: which input owns which variable (identity, position, camera, timing, light, lens, performance, voice), and what else leaks from it? Write that ownership table first, one owner per variable.
- **b dissolves.** Your five-section grammar fits jobs where a guide video owns camera and timing; D fits jobs with no guide. Keep both.
- **c:** keep "one image, one purpose". By the source's own claim, a scoped text line (13) is the weaker fix for a visual leak. Adopt the scoped lines as well.
- **e is incidental:** any constant neutral backdrop.
- **Light and lens have no owner.** 11 and 12 fill a gap, no conflict.

**Law 2: output is stochastic (2, 14).** Your rulings rest on two or three takes; theirs on other tools and billing. Argument settles neither. Trial a and d: 5 s at 480p (20: fine for blocking), three runs per arm, about $1.30 a run computed from your rate card, roughly $8 per conflict.

**Law 3: learning must be cheap and early (19, 20, 21).** The defect is the pipeline's shape: the first paid signal arrives at step 6. Put a motion test inside steps 4 and 5.

**Harness first:** the take log (25) as an experiment record: variable changed, runs, cost, your verdict. Never automate the verdict.

**Missing for D&D:** the source optimises one-off novelty. You have a recurring party, so locked cast, voices and locks amortised across episodes are the product.

### The Expansionist

The write-up is being read as a per-film method. Its value is per-series, and a D&D campaign is a series. Party, voices, recurring locations and the monster roster are paid for once and reused in every session short. So the lock library (9, 12, 13, 18, 21) and the take log (25) are the assets; the films are the by-product.

Build those two first, keyed by character, creature and location, not by project. From episode two, steps 4 and 5 become a check-out from the library and the pipeline shrinks toward premise, pre-vis, prompt. After three shorts the log is a prompt-fragment record for your cast on your settings, which no write-up can supply.

Undervalued: the local stack. The team pays for every design version and motion test; you don't. Practice 2's 88 versions are free on Krea, and practice 10's motion-test gate can run on H3 as a screen before any Seedance dollar (one trial: does an H3 failure predict a Seedance one). Practice 1 is how D&D monsters are already built: a real base plus wrong things.

Conflicts (a) and (b) dissolve under practice 22. D&D shorts are two kinds of generation: fights and talk. Route BLOCKING/ACTION through moving blocks and the guide grammar; route PERFORMANCE through grammar D with a start frame and no guide, where 14 to 17 do their work. Two grammars, picked by label. Trial: one 5 s dialogue shot each way at 480p, $1.10 without a guide and $1.32 with one.

Draft-first (20) is the multiplier: 480p is a fifth of the 1080p rate, five times the tries per dollar.

Not in the write-up: a campaign bible, a session-to-beats intake, and a fixed episode format with the 3-second flip (7) as the cold open. Session recordings supply real dialogue timing for 23.

### The Outsider

**The rulings and the source are different grades of evidence, and the write-up hides it.** The rulings read as laws but rest on single takes ("an early paid take", "trials here"), which practice 14 itself calls possible flukes. The whole prior production cost $27.79; the source spent 78 runs on one 5 s shot, about $86 at 480p or $183 at 720p on your price list. "Early takes disappointed" may be under-sampling, not wrong grammar. No budget per finished minute is stated anywhere; without it, "adopt" means nothing.

**Your own findings already confirm core claim C.** It copied box limbs; it followed a plate's framing over the guide. Yet the prompt names the guide "absolute authority". The plate-per-camera rule is a workaround that proves the authority claim false. A block is also something it sees, so (a) leans castless (26). Trial: one 10 s guide, blocks vs castless, 480p, three runs each, about $16. (d): trial, same reason.

**Vocabulary is doing damage.** "Sheet" is multi-panel in the source and banned in a pipeline whose step 4 is named "character sheets". "Plate" names a location still, a lighting still and a video. Part of (c) is a naming collision.

**(e) is not a conflict.** Nobody gives a reason grey and white differ. Pick one.

**Unlisted conflict:** 14 and 25 need the assistant to watch clips and write WIN/FAIL. The house rule limits it to measurable facts. Who writes the log?

**Q5:** the audience is never named. If it is the players, 7 is aimed at strangers; they know the outcome already. What a session arrives as (recording, notes, memory) is never stated either.

**The only failure with a recorded cause was steps run out of order. None of the 27 touches it.**

### The Executor

Most of this costs nothing to adopt, so stop treating it as one decision. Monday morning, in order:

1. **Close the character-sheet contract.** It is still a draft and it gates step 6. Fold in practices 1–6 and 10, plus the motion-test gate (21) at $1.10 per 5 s 480p run.
2. **Build the harness in one sitting.** Take log with WIN/FAIL/FLAG (25), a PERFORMANCE or BLOCKING label (22), 480p draft as the runner default (20), a price line before every plan, and a ledger refusal at take 7 per clip (14). Do not automate take selection, verdicts or the go to spend.
3. **Run one trial shot: 5 s, 480p, two runs per arm.** With a guide that is $1.32 a run (10 billed seconds × $0.22 × 0.6).
   - (a) Trial castless against moving blocks: $5.28.
   - (e) Trial grey against white on the same shot, reusing (a)'s control: $2.64. Both images are free locally.
   - (d) Not a conflict. Keep the framing plate per camera and add a lighting plate scoped "lighting only, not composition" (12, 13): $2.64, then one 720p confirm at $2.82, because look shifts with resolution.
   - (b) Reject as a swap. Keep the five sections and bolt on the locks and per-shot optics. A separate trial is confounded with (a).
   - (c) Reject until a scene runs out of reference slots.
   - Total: about $13.

**Skills:** no new umbrella. Patch the existing step skills and add two crafts only: design variants (1–6, steps 2 and 4) and take review (14–17, 22–25, step 6). The voice ladder (18) is a reference page inside the prompt skill.

**What the write-up does not cover:**
- The six steps end at "take", yet 17, 19 and 24 all presume an edit. Add a rough-cut rung, local and free, or the 80% rule has nowhere to live.
- A cast library locked once and reused across shorts, so the party is not rebuilt per video.
- A session-notes-to-beats intake; step 1 has no input format for a D&D session.

## Peer reviews

Anonymization used in the review round: A = The Outsider, B = The Executor, C = The Contrarian, D = The Expansionist, E = The First Principles Thinker.

### Reviewer 1

**1. Strongest: E.** It reduces 27 practices to one decision tool: an ownership table (one input owns each variable, plus what leaks from it). That settles (b), (c) and (e) without spend, shows light and lens are an unowned gap rather than a conflict, sizes trials at three runs per arm and leaves the verdict with the director. A is the sharpest critic but skips skills and harness.

**2. Biggest blind spot: D.** It settles (a) and (b) with one run per arm, which practice 14 calls a fluke. It assumes D&D scenes split cleanly into fights and talk; dialogue inside a fight, or five party members in a guide-less shot, hands camera and positions back to text, the weakest owner by the source's own claim. Nothing on spend caps or step order.

**3. All five missed:**
- No trial has a pass criterion stated beforehand. Two or three runs judged by eye is the same evidence grade as the rulings under challenge, and a split result settles nothing.
- Locks, log entries and rulings hold for one model version and provider. Nobody stamps them or sets a re-test trigger, so D and E's library goes stale unnoticed.

### Reviewer 2

**1. Strongest: E.** Its ownership table (one input owns each variable; name what leaks from it) resolves (b), (c) and (e) without spending, isolates (a) and (d) as the only trials worth paying for, prices them at three runs per arm, and moves the first paid signal ahead of step 6. A is sharper on evidence quality but skips skills and harness; B is the best execution list.

**2. Biggest blind spot: D.** It makes a cross-episode library the first build on the evidence of one 40 s film, ignores the only recorded failure (steps run out of order), and settles (a)/(b) with one run per arm, which practice 14 calls a fluke. Its fight/talk split also leaves dialogue inside a fight unowned.

**3. Missed by all five:**
- No trial has a decision rule fixed before spending: what the director compares, what result overturns a ruling, arms shown unlabelled. Without one, three runs settle nothing.
- Evidence expires. No ruling, lock or log entry carries a model version, endpoint or resolution; a Seedance update or a move to Dreamina voids the library.
- Cloning players' recorded voices needs their consent.

### Reviewer 3

**1. Strongest: E.** Its ownership table (one input per variable: identity, position, camera, timing, light, lens, performance, voice) reduces five conflicts to one artefact. It shows light and lens are a gap rather than a conflict, and trials only (a) and (d) at three runs per arm. Its log records the director's verdict, which answers A's "who writes the log". It skips the skill cut; B supplies that and the rough-cut rung.

**2. Biggest blind spot: D.** It builds a per-series library and a second, guide-free grammar on one 40 s film's evidence. It settles the split with one run per arm (a fluke by practice 14), and ignores (c), (d), (e) and the out-of-order failure. Its "free" 88 local versions still each need the director's eye.

**3. All five missed:**
- Director review time, not dollars, is the binding cost: every proposal multiplies items only one person may judge.
- No trial states its decision rule before spending: what measurable result makes an arm win.
- Locks, logs and trial results are tied to one model version, provider and resolution. Nothing versions them, so a Seedance update silently voids the library.

### Reviewer 4

**1. Strongest: E.** It collapses the conflicts into one testable question (which input owns which variable, and what leaks from it), shows the director's rulings already obey the source's core claim, sizes trials honestly (three runs per arm, about $8), and names the structural defect: the first paid signal arrives at step 6. A is the sharpest diagnosis but builds nothing.

**2. Biggest blind spot: D.** It treats local generation as free and the library as the product, though the director must judge every variant and no lock has yet survived a finished short. Its trial is one run per arm, which practice 14 calls a fluke, and it ignores the only recorded failure: steps run out of order.

**3. All five missed:**
- **Director attention is the binding cost.** Everything is priced in dollars, nothing in judgments. Variants, three-run arms and take logs multiply the queue for the one person allowed to judge. Each trial needs a measurable pass question fixed before spending.
- **Shelf life.** Locks and log entries hold for one model version, endpoint and resolution. Nobody keyed them that way or budgeted revalidation when Seedance changes.

### Reviewer 5

**1. Strongest: E.** Its ownership table (one input owns each variable) turns conflicts a, c, d and e into one testable question. It uses the director's own failed takes as evidence, dissolves (b) by job type, and moves the first paid signal ahead of step 6. Its gap is the skill cut, which B answers best.

**2. Biggest blind spot: D.** It proposes the largest build (library, second grammar, campaign bible, episode format) and ignores the only failure with a recorded cause: steps run out of order. It builds the library first while the character-sheet contract is still a draft and nothing has passed a motion test. Its settling trial is one run per arm, the fluke practice 14 warns about.

**3. All five missed:**
- **No trial has a decision rule.** Each prescribes one to three runs per arm, but none states beforehand what observed result settles it or what a split means. That produces another ruling from two or three takes.
- **Locks and logs expire.** They are bound to one model version and one provider endpoint. Nobody proposes re-validation when Seedance or the API changes, or checks that fal exposes what the source's Dreamina workflow used.

## Chairman's verdict

## Where the Council Agrees

- **The source's core claim is already proven here.** Box limbs copied, a parked block freezing a character, a plate's framing beating the guide: the model copies what it sees. The rulings confirm the write-up.
- **(c) stays; (e) is not a conflict.** One image, one purpose is the stricter application of the source's own claim.
- **Light and lens have no owner today.** Lighting plates, a lens profile and verbatim locks fill a gap.
- **The take counts do not transfer.** The source's five-take cap is about $104 per guided 15 s clip at 1080p; the whole prior film cost $27.79. Caps are dollars.

## Where the Council Clashes

- **Whose evidence is weaker.** Contrarian: the burden sits with the source. Outsider: the rulings rest on single takes. Both hold, so (a) gets a trial, not a ruling.
- **Whether a cheap trial proves anything.** Contrarian: 480p says nothing about 1080p. The others: it is valid for blocking, camera and timing. So (a), a blocking question, runs at 480p; (d), a look question, gets a 720p confirm.
- **One grammar or two.** Expansionist and First Principles pick by job; Executor keeps five sections and bolts on. A guide-free shot hands camera and position back to text, the weakest owner.
- **What to build first.** Expansionist: the library. Contrarian and Executor: process. All five reviewers rejected library-first; no lock has survived a finished short.

## Blind Spots the Council Caught

- **No trial had a decision rule.** Three runs judged by eye, with nothing fixed beforehand, is the same evidence grade as the rulings under challenge.
- **Director attention, not dollars, is the binding cost.** Every proposal lengthened the queue for the one person allowed to judge.
- **Evidence expires.** Rulings, locks and log entries hold for one model version, provider and resolution. Nothing stamps them.
- **Dialogue inside a fight** belongs to neither side of the fight/talk split.
- **Cloning players' voices needs their consent.**

## The Recommendation

Absorb the write-up as one law and a few additions, not 27 rules. Standing rulings win ties.

**1. Load-bearing:** scoped reference lines; designs from a real base plus one to three physical "wrong things", then one change per version; a constant neutral backdrop; lens profile, lighting plates and verbatim locks; a motion test before any asset locks; one job per generation; 480p drafts; rerunning before rewriting; the take log; an early rough cut; an audio voice lock. **Incidental:** the take counts, Dreamina prices, 2.39:1, the "real photograph" opener, grey specifically, the 3-second flip, the video character sheet.

**2. Conflicts.**
- **(a) Trial.** One 5 s traversal beat under a camera move, 480p, three runs per arm, $1.32 a run. Rule, fixed before spending: the director marks each unlabelled clip yes or no on "reached the keyed position on time", "camera matched the guide" and "no trace of the stand-in". Castless replaces blocks only at 3 of 3 on the first two; a miss, or a tie on every mark, keeps moving blocks.
- **(b) Reject the swap.** Keep five sections and "never narrate"; bolt on the locks and per-shot optics. A guide-free grammar waits until a static dialogue shot needs one.
- **(c) Reject.** Reopen only when a scene runs out of reference slots.
- **(d) Keep the framing plate; trial an added lighting plate** scoped "lighting only, not composition": three runs against (a)'s control. Adopt if framing holds in all three and the light matches the plate in at least two, more than the control does; then one 720p confirm at $2.82. Any framing leak sends lighting to a text lock.
- **(e) Keep white.** No trial.

Both trials: at most $15.

**3. Skills.** No new umbrella. Two new crafts: design variants (steps 2 and 4) and take review (step 6). Patch the rest in: generation labels in step 1's shot plan; (a)'s outcome at step 3; the motion-test gate and voice ladder at step 4; lens and lighting locks at step 5; lock assembly and the take log at step 6. Add a seventh rung: a local rough cut.

**4. Harness.** First: the take log as a priced experiment record (label, variable changed, model, provider, resolution, cost, the director's verdict), with a runner that defaults to 480p and refuses a take past the approved dollar cap. Second: the asset test gate. The lock library waits until one short finishes. Never automated: verdicts, WIN/FAIL (the assistant logs facts and filter wording only), take selection, reruns, raising a cap, the go.

**5. Missing for D&D.** A session-to-beats intake and a named audience (players or strangers); a cast library keyed by character, creature and location, re-tested on any model or provider change; real reference for canonical monsters, the design method for homebrew only; rules for five party members in one frame and for dialogue inside a fight; a cap on judgments per review; a dollar budget per finished minute; players' consent before cloning their voices.

## The One Thing to Do First

Write the ownership table: one page naming the single input that owns each variable (identity, position, camera, timing, light, lens, performance, voice) and what leaks from it, with the (a) and (d) decision rules written on their rows. It is free, and both trials read off it.
