# Ledger: spoken lines, cast voices, the song brief

Added 2026-12-20 (contract 4, Part 11.1) without a schema bump: every field here is optional, and a v4 ledger without
it reads as empty (no lines, no voice, an empty song slot). Written only by `fp`; the voice runner (contract
Part 11.2, being built) calls the same commands.

## Cast voices
`bible.cast.<Name>` may hold `voice_id` (the ElevenLabs voice this character speaks with) and `voice_name` (its name,
for people). `fp cast <p> set <Name> --voice-id ID --voice-name N`; `""` clears. A voice id is letters, digits, `-`
and `_`, at most 64. The older `voice` field (a reference clip path) is unchanged and unrelated.

## Lines
A scene may hold `lines`, in speaking order, and `lines_seq` (the highest id issued; an id is never reused):
```json
"lines": [{"id": "l01", "who": "Fury", "text": "We dance, or we burn.", "voice_id": null, "at_s": 2.5, "note": ""}]
```
- `who` is a cast name or `narrator`; text 1 to 2,000 characters (whitespace collapsed); `voice_id` overrides the
  speaker's voice; `at_s` is where it is spoken on the scene's clock (optional).
- The **effective voice** is the line's `voice_id`, else the speaker's cast `voice_id`. The narrator has no cast voice:
  a narrator line needs its own.
- A `narrator` line is a voice-over: nobody in the picture speaks it. Its recording plays on the cut at its place, no take sends it on its own (a model
  that is sent a voice moves somebody's lips to it), and a take's brief says so. What a character says in the picture is a line of that character,
  also when it is heard with their face out of sight.
- `fp line <p> <sid> add --who N --text T [--voice-id ID] [--at SEC] [--note T] [--pos k]`, `set <lNN> [same]
  [--pos k]` (`""` clears voice, at, note), `remove <lNN> [--keep-audio]` (refused while a placed sound was made from
  the line), `list [--json]` (`--json` prints the `lines` array as stored).
- A cast member named by a line is not removed (`fp cast remove` names the lines).

## A line is a row, and the script holds its mark
Added 2026-12-27, no schema bump. Pure functions: `core/said.py`. The row in `lines` is the only home of who says a line and of its words.
- **The script's file has a mark where the line is said:** `{{f01/v3/s01/l01}}` for the words, `{{f01/v3/s01/l01|who|upper}}` for the speaker as typed. A
  prompt has `{{s01/l01}}`. `idents.read` and `fp art ... show` give the words; never read these files raw. An edit of the words in the script
  (`fp art ... amend`, the desk) or on the line (`fp line ... set`) changes the one row.
- **A script text is read into rows once,** when it is registered, adopted, edited in place or gone back to, or when a scene is added that it has
  already. A line keeps its id by its place and the likeness of its words. `said: true` on the version: this was done.
- **`lines_gone`** on a scene: the whole rows (voice, time, note, recording) that left it, by hand or because the script has them no more. Nothing
  speaks them. A version or a text that has the line brings the same row back, with its id.
- A line removed by hand stays in the script as typed and is offered there as before; adding it again brings the same row back.
- A speaker who is not in the cast, and a scene that is not in the ledger: the line stays typed in the text until it can be a row.
- **A script version that is not in use keeps its words:** `versions[].lines {"s01/l01": {"who", "text", "out"}}` (`out`: it was not among the scene's
  lines). The one in use has these only for a scene that is not in the ledger.
- A world from before gets its marks with its first save, in the script in use only, and only where the typed line is exactly the row; any other
  stays typed. The text reads the same. `typed {"sha1", "bytes"}` is that file as it was; `said_from` the last change made before.
- **Undo** is refused, naming the later change, when what it puts back was changed since, or a script came into use or a scene or line came or went that
  stands on it.

## A line's own recording
Added 2026-12-25, no schema bump (`recordings.py`). A line may hold `clip`: a sound of the library, the line as somebody said it. It is a
reference for the video model and on no cut.
- `fp line <p> <sid> cut [lNN] --from rNNN|FILE --in SEC --out SEC [the fields of add]` cuts it from a longer recording; without `lNN` a new
  line is made (`--who`, `--text`). 0.2 to 30 s; a piece under 2 s has silence put behind it, since no model takes a shorter sound.
- `fp line <p> <sid> set lNN --clip rNNN|FILE` for a file that holds the line alone; `""` takes it off.
- The recording is a library sound tagged `recording`; the piece one tagged `line`, with `seconds` and `cut_from: {"ref", "in_s", "out_s"}`,
  its file in `audio/lines/`. The recording's file never changes. A piece that no line, take or version uses leaves the library.
- The takes that film the line (its `at_s` lies in one of their shots) send the piece, when their model takes sounds and has room for it. A take
  with a picked version is left as it is, and said. A take from a first or last picture, or a chain, sends none.
- H3 holds the piece at the line's own moment in the run (`casting.pinned`, `h3_render.py --pin-audio`), beside its reference pictures: it is
  said there, in that voice. A line with no time in the run's shots goes as a loose reference (`<Audio N>`; up to 3, 2 to 15 s each, 15 s
  together), which H3 hardly follows: give the line a time.
- A line with a recording wants no voice and counts as recorded.

## A voice sound and what it was made from
`fp audio <p> <sid> add <file> --kind voice --line lNN [--voice-id ID] [--model M] [--at SEC] [--label T]` stores on
the audio entry `made_from: {"line": "l01", "text_sha1": "<sha1 of the line's text at that moment, UTF-8>",
"voice_id": "<--voice-id, else the line's effective voice then>", "model": "<--model> or null"}`. `--line` goes with
`--kind voice` only; `--voice-id` and `--model` go with `--line`; none of them change on `set`.

A line has a **current sound** when a placed sound's `made_from` matches the line's text sha1 and effective voice now.
`fp status` prints `lines N (M with a current sound)` under a scene that has lines.

## What `fp affected` reports
- `stale-voice` on `line:<sid>/<lNN>`: a sound made from an earlier text of the line (cause `text`), or spoken with
  another voice than the line's effective voice now (cause `voice`); one entry per cause.
- `missing` on `line:<sid>/<lNN>`: the line's speaker has no voice (cause `voice <who>`) and no placed sound speaks the line as it is; on `audio:<sid>/<aNN>`: the
  sound was made from a line the scene no longer has (cause `line lNN`).

## The song brief
Project kind `song` (one markdown file a version, like story and script): the brief for the music the director makes
by hand: a style line, the lyrics or `instrumental`, the target length, where the hits must fall.
`fp art <p> project song add song_v001.md`; `fp review <p> project song vN use|keep`. It is never asked for
by `fp next` and sets no film's step. The finished track is placed as before:
`fp audio <p> <sid> add <file> --kind song`.

Thread keys for flags and reports: `line:<sid>/<lNN>` (the line must exist) and `song`.
