"""Spoken lines."""
from __future__ import annotations

import argparse
import json
import re
import sys

from film_production.core import cuts, mix
from film_production.core import said as said_
from film_production.ledger.scenes import find_line, free_text, things
from film_production.ledger.shots import LINE_TEXT_MAX, _said_already, audio_range, check_speaker, line_heard, line_sounds, line_voice, next_line, recordings, voice_id
from film_production.ledger.store import Ledger, find_scene
from film_production.ledger.texts import _script_binds
from film_production.ledger.words import ABOUT_MAX, AUDIO_AT, AUDIO_GAIN, UserError, finite, num, refusal, the_tool


def cmd_line(a):
    """fp line <p> <sid> add --who N --text T [--voice-id ID] [--at SEC] [--note T] [--pos k] | set <lNN> [...] [--clip rNNN|FILE|""] [--gain DB] |
    cut [<lNN>] --from rNNN|FILE [--in SEC] [--out SEC] [the fields of add]: its recording, out of a longer one; with no lNN a new line |
    copy <lNN> | remove <lNN> [--keep-audio] | list [--json]: the scene's spoken lines, in order."""
    L = Ledger(a.project).load()
    data, sc = L.data, find_scene(L.data, a.sid)
    lines = list(sc.get("lines") or [])
    fields = ("who", "text", "voice_id", "at_s", "note")
    if a.op == "list":
        if a.lid or any(getattr(a, k) is not None for k in fields) or a.pos is not None or a.keep_audio:
            raise refusal("Listing lines takes no line or field.", f"fp line {L.cli} {sc['id']} list [--json]")
        if a.json:
            print(json.dumps(lines, indent=2, ensure_ascii=False))
            return 0
        if not lines:
            print(f"no lines on {sc['id']}")
        for ln in lines:
            v = line_voice(data, ln)
            cur, clip = line_heard(data, sc, ln), recordings.of(data, ln)
            sound = f", recording {clip['id']}" if clip else ", sound current" if cur else ""
            print(f"{ln['id']} {ln['who']}" + (f" at {num(ln['at_s'])} s" if ln.get("at_s") is not None else "")
                  + f" [voice {v or 'none'}{sound}]: {ln['text']}"
                  + (f" | note {ln['note']}" if ln.get("note") else ""))
        return 0
    if a.json:
        raise refusal("The JSON form is for the list only.")
    if a.op == "cut" and not a.source or a.op != "cut" and any(x is not None for x in (a.source, a.in_s, a.out_s)):
        raise refusal("Say what recording the line is cut from." if a.op == "cut" else "A recording and its times go with cutting a line.",
                      f"fp line {L.cli} {sc['id']} cut [lNN] --from rNNN --in SEC --out SEC")
    if a.clip is not None and a.op != "set":
        raise refusal("A line gets its own sound file once it is there.", f"fp line {L.cli} {sc['id']} set lNN --clip FILE")
    if a.gain_db is not None and a.op != "set":
        raise refusal("A line gets its volume once it is there.", f"fp line {L.cli} {sc['id']} set lNN --gain DB")
    me, writes = the_tool(), []
    if a.op != "remove" and (a.keep_audio or a.with_audio):
        raise refusal("Keeping the placed sound applies when a line is removed.")

    def who(value):
        name = value.strip()
        check_speaker(data, name, f"fp cast {L.cli} add NAME")
        return name

    def apply(ln):
        if a.who is not None:
            ln["who"] = who(a.who)
        if a.text is not None:
            text = free_text(a.text, "the line", LINE_TEXT_MAX)
            if not text:
                raise refusal("The line is empty: a line is the words spoken.")
            ln["text"] = text
        if a.voice_id is not None:
            ln["voice_id"] = voice_id(a.voice_id) if a.voice_id.strip() else None
        if a.at_s is not None:
            try:
                at = None if a.at_s.strip() == "" else finite(a.at_s)
            except argparse.ArgumentTypeError as e:
                raise refusal(f"The line's time '{a.at_s}' is not a number.")
            ln["at_s"] = None if at is None else num(audio_range("The line's time", at, *AUDIO_AT, "s"))
        if a.note is not None:
            ln["note"] = free_text(a.note, "the note", ABOUT_MAX)

    if a.op == "add" or a.op == "cut" and not a.lid:
        if a.lid:
            raise UserError(f"unexpected argument '{a.lid}': add numbers the line itself")
        if a.who is None or a.text is None:
            raise refusal("A new line needs its speaker and its words.",
                          f"fp line {L.cli} {sc['id']} add --who N --text T [--voice-id ID] [--at SEC] [--pos k]")
        n = next_line(sc)
        ln = {"id": f"l{n:02d}", "who": "", "text": "", "voice_id": None, "at_s": None, "note": ""}
        apply(ln)
        if was := _said_already(L, sc, ln):  # it is the line the script has there, taken in again
            ln, n = was, n - 1
            apply(ln)
        pos = len(lines) + 1 if a.pos is None else a.pos
        if not 1 <= pos <= len(lines) + 1:
            raise refusal(f"The position is 1 to {len(lines) + 1}.")
        lines.insert(pos - 1, ln)
        sc["lines"], sc["lines_seq"] = lines, n
        done = f"line {ln['id']} added to {sc['id']} at {pos} of {len(lines)}: {ln['who']}: {ln['text'][:60]}"
        if a.op == "cut":
            done += recordings.cut_line(me, L, sc, ln, a.source, a.in_s, a.out_s)
        writes = _script_binds(L, sc)
        if a.op != "cut" and not line_voice(data, ln):
            print(f"warning: {ln['who']} has no voice yet (fp cast {L.cli} set {ln['who']} --voice-id ID, or "
                  f"--voice-id on the line)", file=sys.stderr)
    else:
        if not a.lid:
            raise refusal("Name the line.", f"fp line {L.cli} {sc['id']} {a.op} lNN")
        ln = find_line(sc, a.lid)
        if a.op == "copy":
            if any(getattr(a, k) is not None for k in fields) or a.pos is not None:
                raise refusal("A copy takes no field: change it once it is there.", f"fp line {L.cli} {sc['id']} copy {ln['id']}")
            return things.copy_line(the_tool(), L, sc, ln)
        if a.op == "remove":
            if any(getattr(a, k) is not None for k in fields) or a.pos is not None:
                raise refusal("Removing a line takes no field.", f"fp line {L.cli} {sc['id']} remove lNN [--keep-audio]")
            made = line_sounds(data, sc, ln["id"])
            if made and a.with_audio:
                cuts.take_off(data, sc, [x for x in cuts.sounds(data, sc) if cuts.sound_name(x) in [y["id"] for y in made]])
            elif made and not a.keep_audio:
                raise refusal(f"Line {ln['id']} has placed sound made from it ({', '.join(x['id'] for x in made)}); remove "
                                  f"that sound first, or keep it.", f"fp audio {L.cli} {sc['id']} remove aNN | "
                                  f"fp line {L.cli} {sc['id']} remove {ln['id']} --keep-audio")
            said_.let_go(sc, ln)
            recordings.take_off(me, L, sc, ln)
            done = f"line {ln['id']} removed from {sc['id']}" + (
                f" (sound {', '.join(x['id'] for x in made)} {'with it, the files stay' if a.with_audio else 'kept'})" if made else "")
        else:
            if all(getattr(a, k) is None for k in (*fields, "clip", "source", "gain_db")) and a.pos is None:
                raise refusal(f"Nothing to change: give line {ln['id']} at least one new value.",
                          "fields: --who, --text, --voice-id, --at, --note, --pos, --clip, --gain")
            apply(ln)
            also = ""
            if a.gain_db is not None:
                gain = num(audio_range("The volume", a.gain_db, *AUDIO_GAIN, "dB"))
                mix.put(ln, gain_db=gain)
                also = f", at {gain:g} dB"
            if a.source:
                also += recordings.cut_line(me, L, sc, ln, a.source, a.in_s, a.out_s)
            elif a.clip:
                also += recordings.own_file(me, L, sc, ln, a.clip)
            elif a.clip == "" and ln.get("clip"):
                recordings.take_off(me, L, sc, ln)
                also += ", its recording taken off"
            if a.pos is not None:
                if not 1 <= a.pos <= len(lines):
                    raise refusal(f"The position is 1 to {len(lines)}.")
                lines.remove(ln)
                lines.insert(a.pos - 1, ln)
                sc["lines"] = lines
            done = f"line {ln['id']} set on {sc['id']}: {ln['who']}: {ln['text'][:60]}{also}"
            if a.who is not None or a.text is not None:
                writes = _script_binds(L, sc)
    L.save(done, writes=writes)
    print(recordings.shown(done))
    return 0


GUIDE_JOB = re.compile(r"^(.+)_job\d+\.mp4$", re.I)  # slice_jobs names clips <guide stem>_jobNN.mp4
