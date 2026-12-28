"""Tests for the edit list (edit_list.py): CMX 3600 text from the takes and sounds of a film's scenes."""
from __future__ import annotations

import re

from test_film_production import fp  # noqa: F401  (puts scripts/ on the path)

from film_production import edit_list

EVENT = re.compile(r"^(\d{3})  (\S{1,8}) +(V|A|A2|B|NONE) +C {8}((?:\d\d:\d\d:\d\d:\d\d ?){4})$")


def take(job, start, end, dur=20.0, sound=True, n=1, file=None, in_s=0):
    return {"job": job, "n": n, "start_s": start, "end_s": end, "in_s": in_s, "shots": [f"sh_{job}"], "file": file or f"C:/w/{job}.mp4", "dur_s": dur,
            "sound": sound}


def sound(sid, at, dur=2.0, in_s=0, **k):
    return {"id": sid, "label": None, "at_s": at, "in_s": in_s, "gain_db": 0, "mute": False, "file": f"C:/w/{sid}.wav",
            "dur_s": dur, **k}


def scene(sid, length, takes=(), sounds=()):
    return {"id": sid, "length_s": length, "takes": list(takes), "sounds": list(sounds)}


def frames(tc: str, fps: int) -> int:
    h, m, s, f = map(int, tc.split(":"))
    assert f < fps
    return ((h * 60 + m) * 60 + s) * fps + f


def events(out, fps=24) -> list[tuple]:
    """(number, reel, channel, source in, source out, record in, record out), record from the film's start."""
    rows = []
    for line in out["text"].splitlines():
        if re.match(r"\d{3}  ", line):
            n, reel, ch, tcs = EVENT.match(line).groups()
            a, b, c, d = (frames(t, fps) for t in tcs.split())
            assert b - a == d - c > 0
            rows.append((int(n), reel, ch, a, b, c - 3600 * fps, d - 3600 * fps))
    return rows


def test_the_scenes_follow_one_another_and_an_empty_span_is_named():
    out = edit_list.build("Film", 24, [scene("s01", 10, [take("j1", 0, 5), take("j2", 7, 10, sound=False)]),
                                       scene("s02", 4, [take("j3", 0, 4)])])
    assert out["text"].startswith("TITLE: Film\nFCM: NON-DROP FRAME\n")
    assert events(out) == [(1, "T001", "B", 0, 120, 0, 120), (2, "T002", "V", 0, 72, 168, 240),
                           (3, "T003", "B", 0, 96, 240, 336)]
    assert (out["takes"], out["sounds"], out["length_s"]) == (3, 0, 14)
    assert out["gaps"] == ["s01, 5 to 7 s"] and out["left_out"] == []
    assert "* FROM CLIP NAME: j1.mp4\n* SOURCE FILE: C:/w/j1.mp4\n* COMMENT: s01, version 1 of j1" in out["text"]


def test_a_take_in_two_pieces_keeps_its_place_in_its_file_and_counts_once():
    out = edit_list.build("F", 24, [scene("s01", 9, [take("j1", 0, 3), take("j2", 3, 6), take("j1", 6, 9, in_s=6, dur=8)])])
    assert events(out) == [(1, "T001", "B", 0, 72, 0, 72), (2, "T002", "B", 0, 72, 72, 144), (3, "T001", "B", 144, 192, 144, 192)]
    assert out["takes"] == 2 and out["gaps"] == ["s01, 8 to 9 s"]
    gone = edit_list.build("F", 24, [scene("s01", 9, [{**take("j1", a, a + 3), "file": None} for a in (0, 6)])])
    assert gone["left_out"] == ["s01: version 1 of j1: its file is not there."]


def test_an_overlap_goes_to_the_earlier_piece_and_a_short_take_ends_where_it_ends():
    out = edit_list.build("F", 24, [scene("s01", 10, [take("j1", 0, 6, dur=6), take("j2", 4, 10, dur=5)])])
    assert events(out) == [(1, "T001", "B", 0, 144, 0, 144), (2, "T002", "B", 48, 120, 144, 216)]
    assert out["gaps"] == ["s01, 9 to 10 s"]
    out = edit_list.build("F", 24, [scene("s01", 10, [take("j1", 0, 6), take("j2", 1, 5), take("j3", 6, 10, file=None)])])
    out2 = edit_list.build("F", 24, [scene("s01", 5, [{**take("j1", 0, 5), "file": None}])])
    assert out["left_out"] == ["s01, sh_j2: version 1 of j2 has nothing to show there."]
    assert out2["left_out"] == ["s01: version 1 of j1: its file is not there."] and out2["gaps"] == ["s01, 0 to 5 s"]


def test_frames_are_whole_and_never_drift_over_a_long_film():
    thirds = [take(f"j{i}", i * 10 / 3, (i + 1) * 10 / 3) for i in range(30)]
    out = edit_list.build("F", 24, [scene("s01", 100, thirds)] * 3)
    rows = events(out)
    assert all(a[6] == b[5] for a, b in zip(rows, rows[1:])) and rows[-1][6] == 300 * 24 and not out["gaps"]
    assert events(edit_list.build("F", 23.976, [scene("s01", 1, [take("j1", 0, 1)])]))[0][6] == 24


def test_sounds_are_cut_to_the_scene_and_go_on_the_next_free_track():
    out = edit_list.build("F", 24, [scene("s01", 4, [take("j1", 0, 4)], [
        sound("a01", -1, 9, in_s=2, label="The song", gain_db=-6), sound("a02", 1), sound("a03", 1), sound("a04", 1),
        sound("a05", 0, mute=True), sound("a06", 1, dur_s=None), {**sound("a07", 1), "file": None}, sound("a08", 9),
        sound("a09", 3.5)]), scene("s02", 2, [], [sound("a10", 0)])])
    got = events(out)[1:]
    # the song began a second before the scene: it is entered a second further in, and stops at the scene's end
    assert [r[2:] for r in got] == [("A2", 72, 168, 0, 96), ("NONE", 0, 48, 24, 72), ("NONE", 0, 48, 24, 72),
                                    ("NONE", 0, 12, 84, 96), ("A2", 0, 48, 96, 144)]
    aud = re.findall(r"^AUD   (\d)$", out["text"], re.M)
    assert aud == ["3", "4", "3"] and out["sounds"] == 5
    assert "* COMMENT: s01: sound a01 (The song), -6 dB on the desk (set it in the editor)" in out["text"]
    assert out["left_out"] == ["s01: sound a05 is muted.", "s01: sound a04: three other sounds play at that moment, and an "
                               "edit list holds no more.", "s01: sound a06: its length could not be read.",
                               "s01: sound a07: its file is not there.", "s01: sound a08 plays outside the scene."]
    assert out["gaps"] == ["s02, 0 to 2 s"]


def test_a_scene_without_a_length_is_said_and_text_cannot_break_a_line():
    out = edit_list.build("One\n002  X", 24, [scene("s01", 0, [], []), scene("s02", 1, [take("j1", 0, 1, file="C:/w/a b.mp4")],
                                                                           [sound("a01", 0, label="x\n003  Y")])])
    assert out["left_out"] == ["s01: it has no length yet (no shot with times and no take)."]
    assert len(events(out)) == 2 and out["text"].splitlines()[0] == "TITLE: One 002 X"
