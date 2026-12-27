# The pictures of one cast member or place

Asks first: whose pictures (recommend the cast member or place with no picture that the most planned shots show).

Enters the set of reference pictures one cast member or place needs, each a wanted picture with a prompt written to be a reference.

## Inputs

- **Working:** the ledger's cast, places, locks and library; `fp style <p> list --film F` (the art style in use); `fp continuity <p> list`; `fp background <p> [--film F]`.
- **Reference:** `pipelines/film/references/craft/reference-set.md` (which pictures, in what order, how each prompt is written); `pipelines/film/references/craft/stills-nano-banana.md` (what that model needs said), or `pipelines/film/references/craft/stills-seedream.md` when the set goes there; for a creature or a made-up being `pipelines/film/references/craft/design-method.md`; for a place `pipelines/film/references/craft/look-plates.md`; the script in use; the current beats and plan of every scene that shows them.

## Do NOT load

- Any video model's folder; another film's scenes.

## Process

1. `fp status <p>`; `fp cast <p> list` or `fp location <p> list`; `fp ref <p> list`. A picture the library already holds is not wanted again. With nothing written about them (`about`), stop and say so.
2. Read what the shots show of them: which sides, how close, which expressions (by what the brow, eyes and mouth do), which state (injured, wet, another costume), which prop in the hand. That list decides the set, by the guide's table. Nothing goes in that no shot shows, except the face and the whole figure of a cast member.
   A style in use is added by the desk when a picture is sent: write every prompt as the guide has it, the photograph lines included (the desk takes them out while a style is in use, and they hold again without one), and put no style words in it.
3. Write the identity block once: what a camera sees, by the guide. Take every fact the entry gives. What it leaves open and a picture must settle (the age they look, the face, the eyes, the cut of the hair, the cloth) you choose, specific and never a default face, and name in the report as chosen by you. A creature: the real base by its name and size, its anatomy, then one to three wrong things as objects (where each sits, how many, what it is made of, what it ends in), its wear, and a scale object beside it, in the order `design-method.md` gives. Do not change the entry's `about`: it is the director's.
4. A real design (marked `--real`) keeps its design: the prompt says to match its source pictures and adds nothing to them. With no source picture, write from its description, which is enough, and add nothing of your own to it.
5. Every picture of the set has one route, R: the world's stills route when that model takes pictures along (`nano-banana-3-plan`, `nano-banana-3`, `seedream-5.5`), else `nano-banana-3-plan`. That one takes at most three pictures along: a picture that has more goes on `nano-banana-3`, by hand. It takes the first picture along, and the route on this PC sends words only, so each picture there would be another person or another room. Enter the whole figure or the place's plate with `fp picture <p> want cast:<Name>` (or `location:<place>`): it becomes the sheet or plate when it is filled. It prints the entry's id, also when it is wanted already. Then `fp ref <p> set <rNNN> --tags character,reference-set --route R --prompt "..."` (a place: `--tags location,reference-set`). A prompt the director wrote or changed there stays: leave it and say so.
6. Enter each other picture: `fp ref <p> want --kind image --about "<Name>: <the view>" --cast <Name> --tags character,reference-set --route R --prompt "..."`, with `--scene <sid>` for one that belongs to one scene. The face of a cast member has the tag `face` as well: once it is made, the desk sends it along with every other picture of them. A place's other view: `--location <place> --tags location,reference-set --route R`.
7. Report: the pictures in the order to make them and the shot each is for, what you chose that nobody had written, and what the shots ask that is not settled. No picture is made: that is the director's press.

## Outputs

- Wanted pictures with their prompts, one of them the sheet or plate.

## Check

`fp ref <p> list --tag reference-set` lists the set; each has a prompt, and none asks for more than one view.
