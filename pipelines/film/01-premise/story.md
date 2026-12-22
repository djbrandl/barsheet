# Premise, first half: the story, then the script

Before any scene has beats. Two files for the whole project, each approved on its own. Both are the director's text:
I draft from the conversation, the director rules.

Backstory and context that is not the story itself goes in the film's background (the world's when it holds for every film), and is read (`fp background <p> --film F`) before a story or script is drafted.

## Story

Starts as a conversation: a rough idea, in the director's words. Ask only for what is missing, one question a turn.

A story file holds, in this order:

1. **Logline**: one sentence, who wants what and what stands in the way.
2. **The turn**: the one thing that changes between the first image and the last.
3. **Outline**: 5 to 12 lines, each one thing that happens, in order. A line the director did not state is marked `[added]`.
4. **Cast**: who appears, one line each (what they want here). Names as the ledger's cast spells them.
5. **Places**: each place once, one line.
6. **Fixed inputs**: length, song or sound that is already decided, canon the story must not break (`bible.canon`).
7. **Open questions**: what the director has not decided. Never filled in by me. `[left open]` after one: the director saw it on the desk and leaves it open for now.

- **Out:** `story/story_vNNN.md`, registered `fp art <p> project story add <file>` (in a desk turn: `-` for the file and the words as the fp tool's `text`; fp names and writes the file); verdict `fp review <p> project story vN approve|reject --note "<their words>"`.
- A change is a new version file by default. The current idea, script or song brief may be edited in place (`fp art <p> <scope> <kind> amend vN <file> --base SHA1`) when the director asks for it: `fp art ... show vN` first, its first line is the base (a desk turn gets a long text in parts, the base with the last); then the whole new text, in a file of its own or, in a desk turn, `-` with the words as `text`, never written over the version's own file; older versions may be removed, by the director only.

## Script

Written from the approved story (or from the current one, when the director works ahead: the ledger records it).

- One `## <sid> <name>` heading per scene, in story order; ids `s01`, `s02`, ... Under each:
  - `Purpose:` "This scene exists so that the audience ___." (it becomes the scene's purpose card);
  - `Place:` and `Cast:` (names as the ledger spells them);
  - `Length:` a target in seconds;
  - **Action** lines in the present tense: only what a camera could see or a microphone hear. No thoughts, no backstory, no camera directions (those are the plan's);
  - **Dialogue** as `NAME: line`, only lines that will be spoken.
- The outline's lines map onto scenes: none dropped, none reordered; a scene the outline does not hold is marked `[added]`.
- **Out:** `story/script_vNNN.md`, registered `fp art <p> project script add <file>` (a desk turn: `-` and `text`, as above), reviewed like the story.

## From script to scenes

Each `##` heading is one scene: `fp scene <p> add <sid> --name "<name>" --purpose "<the Purpose line>"`. Adding scenes is the director's step (a form on the desk, or their word in a discussion). The scene's beats then start from its script section: `pipelines/film/01-premise/stage.md`.

Along the way, at any point: a picture or clip that should steer the look goes into the library with its tags and a description of what it shows (`fp ref <p> add <path> --tags ... --about "..."`); a guide video (blockout) is a per-scene choice, made with the scene's track.

## Check

The story and the script each have a version with the director's verdict in their words. A draft run may be made before that (the ledger marks it a draft); a final run waits for it.
