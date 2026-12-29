# Six designs of one cast member

Asks first: whose design (recommend the cast member whose look is least settled and whom the most planned shots show).

Enters six different designs of one character or creature, each a wanted picture with its prompt, so that the director sees six ideas before one is chosen; then merges what they liked.

## Inputs

- **Working:** the cast entry (`fp cast <p> list`), the film's idea and script in use, `fp background <p> [--film F]`, `fp style <p> list --film F`, `fp ref <p> list --tag design`.
- **Reference:** `pipelines/film/references/craft/design-method.md` (the method, the order of a prompt, the rules). For the prompt's form, by the entry's route: `pipelines/film/references/craft/krea-prompting.md`, or `pipelines/film/references/craft/stills-nano-banana.md`.

## Do NOT load

- Any video model's folder; the scenes' plans.

## Process: six designs

1. Stop, enter nothing and say so when they are a real design (marked `--real`: it stays what it is) or locked, or when nothing says who or what they are.
2. Read what the script and the entry need of them: what they do, their size beside a person, the one register (frightening, funny, endearing, sad). The guide's four questions are answered from there; what is answered nowhere you settle and name in the report.
3. Six designs that differ in kind. Everything the director wrote of them holds in all six. What is left open changes from design to design: another real base, or another wrong thing. Two that would look alike at thumbnail size are one: change it. For a person the base is a specific face, build and age, and the wrong thing is what they wear, carry or have been through. Never more than three wrong things.
4. Read the guide of the prompt's form (Inputs) before the first one. Write each prompt in the design guide's order, on the one backdrop, whole figure, with its scale object. Put no style words in it: the desk adds the style in use.
5. Enter each: `fp ref <p> want --kind image --about "<Name>, design <n>: <the idea in a few words>" --cast <Name> --tags design --route <the world's stills route> --prompt "..."`. On the Krea route write it as nine fields, by `krea-prompt.md`'s steps 2 to 4, and rewrite what its check fails.
6. Report the six in one line each: the base, the wrong thing, and what you settled. Ask which parts of which to keep. No picture is made: that is the director's press.

## Process: merging

The director says what they like ("the ears of 2, the coat of 5").

1. Write one prompt that joins those parts and nothing else, in the guide's order; a part they did not name comes from what they wrote of the cast member, never from a design they passed over.
2. With no picture of them in use: `fp picture <p> want cast:<Name>` (it becomes their picture when it is made), then its prompt with `fp ref <p> set`. With one in use: a wanted picture as in step 5, `--about "<Name>, design merged: ..."`; the one in use stays until the director chooses the other.
3. A later change is one thing per version (`fp picture <p> new library:<rNNN> --change "..."`), and says which.
4. Offer, do not do it: writing the settled look into the entry's words, so that every prompt says the same of them. Those words are the director's.

## Outputs

- Six wanted pictures tagged `design`, or one merged one, each with its prompt.

## Check

`fp ref <p> list --tag design` lists them; each prompt names a real base and no one stands in for "monster", "creature" or "handsome".
