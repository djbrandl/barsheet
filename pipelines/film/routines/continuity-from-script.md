# Continuity from the script

Asks first: which film (recommend the one that is open).

Fills in, scene by scene, the time of day and each cast member's wardrobe, props and injuries, so that two scenes that contradict each other are flagged.

## Inputs

- **Working:** the ledger's continuity (`fp continuity <p> list --film <fid>`).
- **Reference:** the film's current script; each scene's current beats and plan; the cast entries (`about`); the background (`fp background <p> --film <fid>`).

## Do NOT load

- Any video model's folder; another film's script.

## Process

1. `fp status <p> --film <fid>`; `fp continuity <p> list --film <fid>`.
2. Ask the one question.
3. Per scene in order: `fp continuity <p> set <sid> --time <dawn|morning|noon|afternoon|dusk|evening|night>` when the script or the plan says it; `--new-day on` when it says that another day starts there, never to silence a contradiction. Props that stand in the scene and nobody carries: `--scene-props "<what is there>"`.
4. Per cast member in the scene: `fp continuity <p> set <sid> --cast <Name> --wardrobe "<what they wear>" --props "<what they carry>" --injuries "<what a camera sees>"`. A few words each, parts separated by commas, the same words for the same thing in every scene. Leave out what no text says; write `none` only where a text says there is none. A cast member from a real game or world is dressed only as its source pictures show; with none, leave its wardrobe out and say so in the report.
5. A contradiction the ledger names is not yours to settle: that a change is meant is the director's to say, on the scene's Continuity on the Storyboard. Never make two values equal to silence one.
6. Report: the scenes filled, what no text says, and each contradiction with both scenes and the script's own words on it.

## Outputs

- The continuity of the film's scenes in the ledger.

## Check

`fp continuity <p> list --film <fid>` shows a line for every scene, and every contradiction it names is in the report.
