# Cast sheets

Asks first: which of the story's cast need a sheet now (recommend only those in the first scene to be made).

Gives each chosen cast member a written description the prompts can reuse, and the sheet prompts ready to render.

## Inputs

- **Working:** the ledger's cast entries; `projects/<p>/refs/`.
- **Reference:** `pipelines/film/04-character-sheets/CONTEXT.md` (what a sheet is and its gate); skill **cast-design**; the approved or current story.

## Do NOT load

- Location sheets; any video model's folder.

## Process

1. `fp status <p>`; `fp cast <p> list`.
2. Ask the one question.
3. Per member: `fp cast <p> set <Name> --about "<face, hair, build, wardrobe, one fixed mark; what a camera sees>"`. Two ages or two looks of one person are two entries, each naming the other. A member from a real, named game or world: say so with `--real "<name>" --real-refs <library ids of its pictures>` and ask for the pictures that are missing; one already marked keeps its description, and an empty one is filled only with what its pictures show (a desk conversation is refused anything else; in a session nothing stops you, so keep to it).
4. Write each sheet's prompt by the character-sheet stage's rules and show them. A sheet render is a GPU job: it waits for the director's go.
5. After a render the director approves: the sheet goes in with `fp cast <p> set <Name> --sheet <file>` and into the library (`fp ref <p> add <file> --tags sheet --cast <Name>`). For a member marked real, a desk conversation may give the first sheet once a source picture is named; replacing one is the director's, by hand.
6. Report the entries written, the prompts, and `fp affected <p>`.

## Outputs

- Cast entries with `about`; sheet prompts; after the go, sheets in the ledger and the library.

## Check

Every chosen member has an `about`, and no render ran without the go.
