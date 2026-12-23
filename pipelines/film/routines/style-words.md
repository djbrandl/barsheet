# An art style in words

Asks first: which style to write (recommend the one in use that has no words yet).

Writes the words of one style from its name, its note and its example pictures.

## Inputs

- **Working:** `fp style <p> list`: the style's name, note, words and example pictures.
- **Reference:** `pipelines/film/references/craft/style-words.md` (what the words say, in what order, what stays out).

## Do NOT load

- The script, the cast, the plans: a style holds for any subject.

## Process

1. `fp style <p> list`. The name and the note say what the director means; the note decides where the two differ. Open each example picture (`fp ref <p> list` has its path) and read its style, not its subject.
2. Write the paragraph by the guide. Words that are there already were written by the director, by you or by Gemini: keep what they say and what the note asks for, and write the whole paragraph again.
3. `fp style <p> set <STNNN> --words "..."`. Change nothing else: not the name, the note, the pictures, nor where it is used. No picture's prompt changes: the desk adds the words when a picture is sent.
4. Report in three or four lines: what leads the style, what you assumed (which season, which scenes), and one or two things the director could turn up or down. No picture is made.

## Outputs

- The style's words.

## Check

`fp style <p> list` shows the words: one paragraph, under 900 characters, no name of a show or an artist, no person, place or story.
