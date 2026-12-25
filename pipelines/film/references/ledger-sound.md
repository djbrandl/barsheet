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
- `fp line <p> <sid> add --who N --text T [--voice-id ID] [--at SEC] [--note T] [--pos k]`, `set <lNN> [same]
  [--pos k]` (`""` clears voice, at, note), `remove <lNN> [--keep-audio]` (refused while a placed sound was made from
  the line), `list [--json]` (`--json` prints the `lines` array as stored).
- A cast member named by a line is not removed (`fp cast remove` names the lines).

## A line's own recording
Added 2026-12-25, no schema bump (`recordings.py`). A line may hold `clip`: a sound of the library, the line as somebody said it. It is a
reference for the video model and on no cut.
- `fp line <p> <sid> cut [lNN] --from rNNN|FILE --in SEC --out SEC [the fields of add]` cuts it from a longer recording; without `lNN` a new
  line is made (`--who`, `--text`). 0.2 to 30 s; a piece under 2 s has silence put behind it, since no model takes a shorter sound.
- `fp line <p> <sid> set lNN --clip rNNN|FILE` for a file that holds the line alone; `""` takes it off.
- The recording is a library sound tagged `recording`; the piece one tagged `line`, with `seconds` and `cut_from: {"ref", "in_s", "out_s"}`,
  its file in `audio/lines/`. The recording's file never changes. A piece that no line, run or take uses leaves the library.
- The runs that film the line (its `at_s` lies in one of their shots) send the piece, when their model takes sounds and has room for it. A run
  with a picked take is left as it is, and said. A run from a first or last picture, or a chain, sends none.
- H3 holds the piece at the line's own moment in the run (`casting.pinned`, `h3_sounds.py --pin-audio`), beside its reference pictures: it is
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
