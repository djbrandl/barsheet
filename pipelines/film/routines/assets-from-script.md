# What the film needs, from the script

Asks first: which of the cast and places to enter now (recommend every one the script names that the world does not hold yet).

Lists the people, creatures, places and pictures a film needs against what the world already has, and enters the missing ones as draft cast and wanted pictures.

## Inputs

- **Working:** the ledger's cast, locations and library.
- **Reference:** the film's current script (with none, its story); its background (`fp background <p> --film <fid>`); `pipelines/film/04-character-sheets/CONTEXT.md` and `pipelines/film/05-location-sheets/CONTEXT.md` (what a sheet and a plate are).

## Do NOT load

- Any video model's folder; the plan format; another film's script.

## Process

1. `fp status <p> --film <fid>`; `fp cast <p> list`; `fp location <p> list`; `fp ref <p> list`.
2. One table: each person, creature and place the script names, whether the world holds it, whether it has a sheet or a plate. A second look of one person (other wardrobe, another form) is its own row.
3. Ask the one question.
4. Per missing cast member: `fp cast <p> add <Name> --about "<what a camera sees, from the script and the background>"`. Nothing the director did not give is invented: an unknown feature is left out and named in the report.
5. Per cast member with no sheet: `fp ref <p> want --kind image --about "character sheet: <Name>, <the look>" --cast <Name>`.
6. Per place with no plate: a place enters the ledger with its plate, so the plate is wanted first: `fp ref <p> want --kind image --about "plate: <place>, <what it must show>"`.
7. A person, creature, object or place that belongs to a real, named game, product or world keeps its real design: want real reference pictures of it (`--about "real reference: <what>"`) and never describe an original design in its place.
8. Report: what was entered, what is wanted, what only the director can supply (real reference pictures, the route for each wanted picture), and `fp affected <p>`. Nothing is rendered.

## Outputs

- Draft cast entries; wanted pictures in the library.

## Check

Every person and place the script names is in the ledger or wanted.
