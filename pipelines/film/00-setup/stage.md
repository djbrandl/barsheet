# Stage: setup

## 0. Setup (once per project)
- **In:** the idea, the deliverable (length, aspect, fps), the song or audio plan (BPM -> bar length; the song can be
  regenerated to a grid, so fix the grid first), the canon (what may and may not be staged).
- **Work (main session):** `fp init` (its frame size, fps, length and tempo go to the first film and are what a later
  film starts with; `fp film <p> set <fid> --aspect|--fps|--length|--bpm|--meter` changes one film's); `fp bible <p> set story|canon|style|lessons`; cast with `fp cast add` (sheet on
  white with a cast shadow, height in words, identity colour, voice clip, character LoRA if any) and the same cast in
  `cast.json`; locations with `fp location add <name> --about <what it looks like>`; a designed object or vehicle with `fp prop add <name> --about <what it looks like>`; the plate comes later (the bible's location "plate" is the golden set image, the place's canon: `fp location fill <name> <golden set image>` once the stills folder that holds it is registered; it is never sent to the video model); the route (video model +
  platform; never mix video models in one video). Break the story into scenes, one purpose line each, and
  `fp scene <p> add <sid> --name ... --purpose ...`; show the director the scene list; beats may follow at once.
- **Method proof** (`fp gate <p> method_proof pass --evidence ...`). Before building on a method, reproduce its
  published result once on the shortest deliverable section. Paid takes go on deliverable shots, never on test beats.
- **Audit:** `fp verify <p>`.
