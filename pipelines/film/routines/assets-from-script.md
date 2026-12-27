# What the film needs, from the script

Asks first: which of the cast and places to enter now (recommend every one the script names that the world does not hold yet).

Lists the people, creatures, places and pictures a film needs against what the world already has, and enters the missing ones as draft cast and places, in words; their pictures come later.

## Inputs

- **Working:** the ledger's cast, locations and library.
- **Reference:** the film's current script (with none, its story); its background (`fp background <p> --film <fid>`); `pipelines/film/04-character-sheets/CONTEXT.md` and `pipelines/film/05-location-sheets/CONTEXT.md` (what a sheet and a plate are); for a creature or a made-up being `pipelines/film/references/craft/design-method.md`.

## Do NOT load

- Any video model's folder; the plan format; another film's script.

## Process

1. `fp status <p> --film <fid>`; `fp cast <p> list`; `fp location <p> list`; `fp ref <p> list`.
2. One table: each person, creature and place the script names, whether the world holds it, whether it has a sheet or a plate. A second look of one person (other wardrobe, another form) is its own row.
3. Ask the one question.
4. Per missing cast member: `fp cast <p> add <Name> --about "<what a camera sees, from the script and the background>"`. Nothing the director did not give is invented: an unknown feature is left out and named in the report. A creature or made-up being whose look nobody has settled: write the real animal or person it is built on and the wrong things that were given, as objects, and say in the report that its design is open and that `cast-designs` offers six.
5. Per missing place: `fp location <p> add <place> --about "<what it must show, from the script and the background>"`, under the same rule. It needs no plate yet.
6. The missing sheet of a cast member and the missing plate of a place are wanted by themselves: enter no picture for them, or each is listed twice. A second look of someone the world holds is a look of theirs, with its own picture: `fp guise <p> add cast:<Name> --name "<a word or two>" --about "<what differs>"`, then `fp picture <p> want cast:<Name>/<gNN>`; `fp guise <p> wear <sid> cast:<Name>/<gNN>` for each scene the script has them in it.
7. A person, creature, object or place that belongs to a real, named game, product or world keeps its real design: want real reference pictures of it (`--about "real reference: <what>"`), mark its entry `--real "<name>"` with its pictures from the library (`--real-refs`), and never describe an original design in its place. With no such picture in the library, describe it as the source and the director have it, and say in the report what you filled in: a description is enough to make its pictures.
8. Report: what was entered, what is wanted, what only the director can supply (real reference pictures, the route for each wanted picture), and `fp affected <p>`. Nothing is rendered.

## Outputs

- Draft cast and place entries in words; in the library, wanted pictures only for second looks and real references.

## Check

`fp cast <p> list` and `fp location <p> list` hold every person and place the script names.
