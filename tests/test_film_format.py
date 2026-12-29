"""Frame size, speed, length and tempo are each film's own; the world's are what a new film starts with (core/film_format.py)."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_film_desk import desk, ok, pdesk, server  # noqa: E402,F401
from test_one_press import last, run  # noqa: E402
from test_targets import fp, load, touch  # noqa: E402

from film_production import cut_reel, pictures, targets  # noqa: E402
from film_production.core import film_format as ff  # noqa: E402
from film_production.desk import film_file  # noqa: E402

WORLD = {"aspect": "16:9", "fps": 24, "target_length_s": 40, "bpm": 180, "meter": "3/4", "bar_s": 1}


def read(p):
    return fp.Ledger(str(p)).load()


def write(p, data):
    (p / "production.json").write_text(json.dumps(data), encoding="utf-8")


def older(data):
    """The same ledger as a world of before had it: the values on the world alone, no line of the migration."""
    data = copy.deepcopy(data)
    for f in data["films"]:
        f.pop("aspect", None), f.pop("fps", None)
        song = {k: v for k, v in (f.pop("song", None) or {}).items() if k not in ff.TEMPO}
        if song:
            f["song"] = song
        f["target_length_s"] = None
    data["log"] = [e for e in data["log"] if not str(e.get("event")).startswith(ff.MOVED)]
    return data


@pytest.fixture
def two(tmp_path):
    """A world with two films and a scene in each."""
    p = tmp_path / "w"
    run(p, "init", "--title", "W", "--bpm", "180", "--length", "40")
    run(p, "film", "add", "--title", "Short")
    for sid, f in (("s01", "f01"), ("s02", "f02")):
        run(p, "scene", "add", sid, "--name", sid, "--film", f)
    return p


def forms(p):
    L = read(p)
    return [ff.of(L.data, f) for f in L.data["films"]]


def test_a_new_film_starts_with_the_worlds_and_neither_follows_the_other(two):
    assert forms(two) == [WORLD, WORLD]
    run(two, "film", "set", "f02", "--aspect", "9:16", "--fps", "30", "--length", "15", "--bpm", "120", "--meter", "4/4")
    short = {"aspect": "9:16", "fps": 30, "target_length_s": 15, "bpm": 120, "meter": "4/4", "bar_s": 2}
    assert forms(two) == [WORLD, short]
    run(two, "project", "set", "--aspect", "1:1", "--length", "", "--bpm", "90")
    assert forms(two) == [WORLD, short]
    run(two, "film", "add", "--title", "Third")
    run(two, "film", "add", "--title", "Fourth", "--fps", "25", "--length", "")
    third = {**WORLD, "aspect": "1:1", "target_length_s": None, "bpm": 90, "bar_s": 2}
    assert forms(two)[2:] == [third, {**third, "fps": 25}]
    run(two, "film", "fork", "f02", "--title", "Again")
    assert forms(two)[4] == short


def test_everything_asks_the_film_of_the_scene(two):
    run(two, "film", "set", "f02", "--aspect", "9:16", "--fps", "30", "--bpm", "120")
    for sid, jid in (("s01", "j1"), ("s02", "j2")):
        run(two, "job", sid, "add", jid, "--duration", "4", "--target", "happywan")
    L = read(two)
    f1, f2 = L.data["films"]
    jobs = [sc["jobs"][0] for sc in L.data["scenes"]]
    assert [targets.aspect_of(L, jb, targets.PAID["happywan"]) for jb in jobs] == ["16:9", "9:16"]
    assert targets.aspect_of(L, {**jobs[1], "aspect": "1:1"}, targets.PAID["happywan"]) == "1:1"  # a run's own stays
    assert [cut_reel.layout(L, f)["fps"] for f in (f1, f2)] == [24, 30]
    assert film_file.mark(L, f1, cut_reel.layout(L, f1)).endswith(f" 16:9 24 {film_file.JOINED}") and film_file.mark(L, f2, cut_reel.layout(L, f2)).endswith(f" 9:16 30 {film_file.JOINED}")
    says = lambda jid: [f.value for part in fp.model.World(fp, L).job(jid).parts() for f in part.facts if f.key == "format"]
    assert (says("j1"), says("j2")) == (["16:9, 24 fps"], ["9:16, 30 fps"])
    lines = [x for x in fp.status_lines(L) if x.startswith("film f0")]
    assert "format 16:9, 24 fps, 180 bpm, 3/4, bar 1 s" in lines[0] and "format 9:16, 30 fps, 120 bpm, 3/4, bar 1.5 s" in lines[1]
    # a scene that goes to another film has that one's; one in no film the world's
    L.data["scenes"][0]["film"] = "f02"
    assert ff.of_scene(L.data, L.data["scenes"][0])["fps"] == 30
    L.data["scenes"][0]["film"] = None
    assert ff.of_scene(L.data, L.data["scenes"][0]) == WORLD


def test_a_picture_has_the_shape_of_the_film_it_is_for(two):
    run(two, "film", "set", "f02", "--aspect", "9:16")
    L = read(two)
    shape = lambda *sids: pictures.sending(fp, L, {"id": "r1", "route": "seedream-5.5", "prompt": "x", "scenes": list(sids)})["aspect"]
    assert (shape("s01"), shape("s02"), shape("s01", "s02"), shape()) == ("16:9", "9:16", "16:9", "16:9")
    L.data["films"] = L.data["films"][1:]
    assert shape() == "9:16"  # the only film there is


def test_what_cannot_be_is_refused_and_an_odd_value_breaks_no_read(two, capsys):
    was = load(two)
    for args, said in ((("--aspect", "wide"), "The aspect 'wide' is not width:height"), (("--fps", "23.9"), "must be a whole number"),
                       (("--fps", ""), "The frame rate '' is not a number"), (("--meter", "0/4"), "is not beats over a note value"),
                       (("--bpm", "-1"), "The tempo (bpm) must be a number above 0"), (("--length", "x"), "The target length 'x' is not a number"),
                       (("--bpm", "nan"), "must be a number above 0")):
        run(two, "film", "set", "f02", *args, code=1)
        assert said in capsys.readouterr().err
    assert load(two) == was
    was["films"][1].update(aspect="wide", fps="fast", song={"bpm": "quick", "meter": None})
    write(two, was)
    L = read(two)
    assert "format wide, fast fps, quick bpm" in "\n".join(fp.status_lines(L))
    assert ff.of(L.data, L.data["films"][1])["bar_s"] is None and cut_reel.layout(L, L.data["films"][1])["fps"] == 24
    was["films"][1]["song"] = None
    write(two, was)
    assert ff.of(read(two).data, was["films"][1])["bpm"] is None
    run(two, "film", "set", "f02", "--song", str(touch(two / "audio/a.wav", b"RIFF")), code=0)


def test_the_song_file_comes_and_goes_and_the_tempo_stays(two):
    run(two, "film", "set", "f01", "--song", str(touch(two / "audio/a.wav", b"RIFF")), "--bpm", "100")
    assert forms(two)[0]["bpm"] == 100 and ff.song_file(load(two)["films"][0])["label"] == "a"
    run(two, "film", "set", "f01", "--song", "")
    assert load(two)["films"][0]["song"] == {"bpm": 100, "meter": "3/4"}
    run(two, "film", "set", "f01", "--song", "", code=1)
    run(two, "film", "set", "f01", "--song-gain", "-3", code=1)
    run(two, "revert", last(two))
    assert ff.song_file(load(two)["films"][0])["label"] == "a"


# --------------------------------------------------------------------------- a world of before
def test_the_migration_gives_each_film_what_the_world_answers_and_a_read_writes_nothing(two):
    was = older(load(two))
    was["films"][1]["target_length_s"] = 15
    write(two, was)
    raw = (two / "production.json").read_bytes()
    assert forms(two) == [WORLD, {**WORLD, "target_length_s": 15}]
    assert (two / "production.json").read_bytes() == raw
    once = copy.deepcopy(was)
    assert len(ff.migrate(once)) == 1
    twice = copy.deepcopy(once)
    assert ff.migrate(twice) == [] and twice == once
    run(two, "scene", "set", "s01", "--name", "Other")
    led = load(two)
    assert sum(e["event"].startswith(ff.MOVED) for e in led["log"]) == 1
    assert [c["path"] for c in led["log"][-1]["changes"] if c["path"][0] == "films"] == []  # the migration is no change of the save


def test_a_world_with_no_format_or_no_film_opens(two):
    was = older(load(two))
    del was["format"]
    write(two, was)
    assert forms(two)[0] == dict.fromkeys(WORLD)
    fp.status_lines(read(two))
    was["films"] = []
    for sc in was["scenes"]:
        sc["film"] = None
    write(two, was)
    fp.status_lines(read(two))
    assert ff.of_scenes(read(two).data, ["s01"])["aspect"] is None


def entry(n, *changes):
    return {"date": "2026-12-01T10:00:00Z", "event": f"old {n}", "n": n, "by": "director", "changes": list(changes)}


def at_end(data, *changes):
    n = len(data["log"]) + 1
    data["log"].append(entry(n, *changes))
    return n


def test_changes_from_before_are_undone(two, capsys):
    was = older(load(two))
    song = {"path": "audio/a.wav", "label": "a", "sha1": fp.file_sha1(touch(two / "audio/a.wav", b"RIFF")), "bytes": 4, "seconds": None, "date": "x"}
    was["films"][0]["song"] = song
    was["films"][0]["target_length_s"] = 12
    set_song = at_end(was, {"path": ["films", "f01", "song"], "after": song})
    length = at_end(was, {"path": ["films", "f01", "target_length_s"], "before": None, "after": 12})
    third = {**copy.deepcopy(was["films"][1]), "id": "f03", "title": "Third"}
    was["films"].append(third)
    added = at_end(was, {"path": ["films", "f03"], "after": copy.deepcopy(third), "at": 2})
    gone = {**copy.deepcopy(third), "id": "f04", "title": "Fourth"}
    removed = at_end(was, {"path": ["films", "f04"], "before": gone, "at": 3})
    was["format"]["bpm"] = 180
    tempo = at_end(was, {"path": ["format", "bpm"], "before": 90, "after": 180})
    write(two, was)
    run(two, "revert", str(removed))
    assert ff.of(read(two).data, load(two)["films"][3]) == WORLD
    run(two, "revert", str(added))
    assert [f["id"] for f in load(two)["films"]] == ["f01", "f02", "f04"]
    run(two, "revert", str(length))
    assert load(two)["films"][0]["target_length_s"] == 40  # what the world had it be
    run(two, "revert", str(set_song))
    assert load(two)["films"][0]["song"] == {"bpm": 180, "meter": "3/4"}
    capsys.readouterr()
    run(two, "revert", str(tempo))
    assert "The films there are have their own by now and keep it" in capsys.readouterr().out
    assert load(two)["format"]["bpm"] == 90 and forms(two)[0]["bpm"] == 180
    # after it, no length is no length
    run(two, "film", "set", "f02", "--length", "")
    run(two, "film", "set", "f02", "--length", "9")
    run(two, "revert", last(two))
    assert load(two)["films"][1]["target_length_s"] is None


# --------------------------------------------------------------------------- the desk
def test_the_desk_sets_a_films_own_and_shows_it(pdesk):
    d = pdesk
    before = d.get("/api/projects/beta")[1]["films"][0]["format"]
    assert before["bpm"] == 180
    ok(d, {"op": "film.add", "title": "Second"})
    out = ok(d, {"op": "film.set", "fid": "f01", "aspect": "9:16", "fps": 30, "length": 12, "bpm": "120", "meter": "4/4"})
    fields = {f["field"]: (f["before"], f["after"]) for f in out["change"]["fields"]}
    assert fields["film f01.bpm"] == ("180", "120") and fields["film f01.aspect"] == ("16:9", "9:16")
    films = d.get("/api/projects/beta")[1]["films"]
    assert films[0]["format"] == {"aspect": "9:16", "fps": 30, "target_length_s": 12, "bpm": 120, "meter": "4/4", "bar_s": 2}
    assert films[1]["format"] == before
    t = d.get("/api/projects/beta/timeline?film=f01")[1]
    assert (t["fps"], t["aspect"], t["bar_s"], t["bpm"], t["meter"]) == (30, "9:16", 2, 120, "4/4")
    assert d.get("/api/projects/beta/rehearsal?film=f01")[1]["aspect"] == "9:16"
    assert d.get("/api/projects/beta/story?film=f01")[1]["film_song"] is None
    assert d.post("/api/projects/beta/set", {"op": "film.set", "fid": "f01", "aspect": "wide"})[1]["error"] == "The aspect 'wide' is not width:height, such as 16:9."
