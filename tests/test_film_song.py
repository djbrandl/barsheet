"""A film's finished song: it needs no scene, plays under every scene in step, and the texts the desk shows are formatted."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_find import NODE, page_code  # noqa: E402
from test_film_desk import desk, server  # noqa: E402,F401
from test_one_press import last, plain, run  # noqa: E402
from test_targets import fp, load, touch  # noqa: E402


@pytest.fixture
def bare(tmp_path):
    p = tmp_path / "w"
    run(p, "init", "--title", "W")
    return p


def scene_with_shot(p, sid, seconds):
    run(p, "scene", "add", sid, "--name", sid, "--film", "f01")
    run(p, "job", sid, "add", f"j_{sid}", "--duration", str(seconds))


def under(p, sid):
    L = fp.Ledger(str(p)).load()
    return fp.scene_sounds(L, next(s for s in L.data["scenes"] if s["id"] == sid))


def test_a_song_goes_on_a_film_with_no_scene_and_undo_takes_it_off(bare, capsys):
    p, was = bare, load(bare)
    run(p, "film", "set", "f01", "--song", str(touch(p / "audio/waltz.wav", b"RIFF")))
    song = load(p)["films"][0]["song"]
    assert (song["path"], song["label"]) == ("audio/waltz.wav", "waltz") and song["sha1"]
    run(p, "status")
    assert 'finished song "waltz"' in capsys.readouterr().out
    assert fp.song_against_plan(47.2, 40) == " (7.2 s longer than the plan)" and fp.song_against_plan(30, 40) == " (10 s shorter than the plan)"
    assert fp.song_against_plan(40.5, 40) == fp.song_against_plan(None, 40) == fp.song_against_plan(47, 0) == ""
    run(p, "revert", last(p))
    assert plain(load(p)) == plain(was) and (p / "audio/waltz.wav").is_file()
    run(p, "film", "set", "f01", "--song", str(touch(p / "audio/words.txt", b"no")), code=1)


def test_it_runs_in_step_under_every_scene_that_has_no_song_of_its_own(bare):
    p = bare
    run(p, "film", "set", "f01", "--song", str(touch(p / "audio/waltz.wav", b"RIFF")))
    for sid, s in (("s01", 12), ("s02", 8), ("s03", 5)):
        scene_with_shot(p, sid, s)
    assert [(x["id"], x["in_s"]) for sid in ("s01", "s02", "s03") for x in under(p, sid)] == [("song", 0), ("song", 12), ("song", 20)]
    run(p, "audio", "s02", "add", str(touch(p / "audio/own.wav", b"RIFF2")), "--kind", "song")
    assert [x["id"] for x in under(p, "s02")] == ["a01"] and under(p, "s03")[0]["in_s"] == 20
    led = load(p)
    led["films"][0]["song"]["seconds"] = 15  # it has ended before the third scene
    (p / "production.json").write_text(json.dumps(led), encoding="utf-8")
    assert under(p, "s03") == [] and [x["id"] for x in under(p, "s01")] == ["song"]


def test_another_song_keeps_the_volume_and_names_what_it_leaves_as_it_was(bare, capsys):
    p = bare
    run(p, "film", "set", "f01", "--song", str(touch(p / "audio/waltz.wav", b"RIFF")))
    run(p, "film", "set", "f01", "--song-gain", "-6")
    for sid, s in (("s01", 12), ("s02", 8)):
        scene_with_shot(p, sid, s)
    run(p, "audio", "s02", "add", str(touch(p / "audio/own.wav", b"RIFF2")), "--kind", "song")
    led = load(p)  # a take that sends the song's file as its music
    led.setdefault("library", []).append({"id": "r001", "path": "audio/waltz.wav", "kind": "audio", "tags": [], "about": "", "sha1": led["films"][0]["song"]["sha1"]})
    led["scenes"][0]["jobs"][0]["refs"] = [{"ref": "r001", "role": "music"}]
    (p / "production.json").write_text(json.dumps(led), encoding="utf-8")
    shots = [sc.get("shots") for sc in load(p)["scenes"]]
    capsys.readouterr()
    run(p, "film", "set", "f01", "--song", str(touch(p / "audio/waltz2.wav", b"RIFFnew")))
    out = capsys.readouterr().out
    song = load(p)["films"][0]["song"]
    assert (song["label"], song["gain_db"]) == ("waltz2", -6) and [sc.get("shots") for sc in load(p)["scenes"]] == shots
    assert "notice: s02 has a song of its own and keeps it" in out and "notice: take j_s01 still sends the song it was" in out
    L = fp.Ledger(str(p)).load()
    assert fp.song_stays(L, L.data["films"][0], song) == ([], [])  # the very same file again leaves nothing to say
    run(p, "film", "set", "f01", "--song", "")
    run(p, "film", "set", "f01", "--song", str(p / "audio/waltz.wav"))
    assert "gain_db" not in load(p)["films"][0]["song"] and "notice" not in capsys.readouterr().out  # one that was taken off left no volume


def test_a_turn_reads_no_song_from_outside_the_world_and_removes_no_film_that_has_one(bare, monkeypatch, capsys):
    p = bare
    run(p, "film", "add", "--title", "Second")
    run(p, "film", "set", "f02", "--song", str(touch(p / "audio/waltz.wav", b"RIFF")))
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    run(p, "film", "remove", "f02", code=3)
    from film_production.desk import fp_mcp
    assert "song" in fp_mcp.FP_PATH_DESTS


def test_the_desk_takes_a_dropped_song_and_the_same_file_again(desk):
    d = desk
    up = lambda: d.post("/api/projects/alpha/upload?name=waltz.wav", raw=b"RIFFsong", ctype="audio/wav")
    films = d.get("/api/projects/alpha")[1]["films"]
    fid = films[0]["id"]
    for _ in range(2):  # put on, taken off, and the very same file dropped again
        status, sent = up()[:2]
        assert status == 201
        status, out = d.post("/api/projects/alpha/song", {"film": fid, "file": sent["file"]["path"]})[:2]
        assert status == 200 and out["n"]
        got = d.get(f"/api/projects/alpha/story?film={fid}")[1]["film_song"]
        assert got["label"] == "waltz" and got["file"]["exists"] and got["file"]["path"].endswith("audio/waltz.wav")
        assert d.post("/api/projects/alpha/song", {"film": fid, "file": ""})[0] == 200
        assert d.get(f"/api/projects/alpha/story?film={fid}")[1]["film_song"] is None
    assert d.post("/api/projects/alpha/song", {"film": fid, "file": "../../x.wav"})[0] in (400, 404)
    first = d.post("/api/projects/alpha/song", {"film": fid, "file": up()[1]["file"]["path"]})[1]
    assert first["replaced"] is False and first["stays"] == {"scenes": [], "takes": []}
    sent = d.post("/api/projects/alpha/upload?name=waltz2.wav", raw=b"RIFFother", ctype="audio/wav")[1]
    second = d.post("/api/projects/alpha/song", {"film": fid, "file": sent["file"]["path"]})[1]
    assert second["replaced"] is True and second["n"] and d.get(f"/api/projects/alpha/story?film={fid}")[1]["film_song"]["label"] == "waltz2"


def test_replace_song_stands_where_the_song_is_seen():
    js = ROOT / "scripts/film_production/desk/static/js"
    read = lambda name: (js / name).read_text(encoding="utf-8")
    assert '"replace_song": {' in read("schema.js") and "Replace Song" in read("schema.js")
    assert 'act(song ? "replace_song" : "attach")' in read("song.js") and "return { el, paint, take, attach };" in read("song.js")
    assert 'beside("replace_song", () => filmSong(mine, a).attach()' in read("views/cut.js")
    assert "onSong: () => L.songBox.attach()" in read("views/film.js") and "host.onSong" in read("rehearse.js")


def test_a_line_pressed_on_the_strip_has_its_form_on_the_films_home():
    js = ROOT / "scripts/film_production/desk/static/js"
    read = lambda name: (js / name).read_text(encoding="utf-8")
    assert "if (ln.id && host.line) { choose(null); host.line(ln); }" in read("rehearse.js") and "seek(ln.at_s); open();" in read("rehearse.js")
    assert "L.lines.part.load(line.scene, key)" in read("views/film.js") and 'act("back_to_film")' in read("views/film.js")
    assert "if (open) P.open = open;" in read("views/lines.js") and "Back to the Film" in read("schema.js")


def test_what_is_said_after_a_tool_is_a_paragraph_of_its_own():
    t = server.Turn(None, "do")
    for ev in ({"type": "tool", "name": "Read"}, {"type": "text", "delta": "First"}, {"type": "text", "delta": " words."}, {"type": "tool", "name": "fp"},
               {"type": "tool", "name": "fp"}, {"type": "text", "delta": "Then"}, {"type": "text", "delta": " more."}):
        t.see(ev)
    assert t.text == "First words.\n\nThen more."


@NODE
def test_the_marks_of_a_text_are_read_and_the_rest_stays_as_typed(tmp_path):
    text = """# Title\n\nPlace: the shop\nCast: A, B\n\n| Scene | Length |\n|---|--:|\n| s01 `a|b` | 12 s |\n| s02 |\n\n- one\n  - under it\n- two\n\n1. first\n\n---\na | b is no table\n```\n# code\n```"""
    got = page_code(tmp_path, "const { parseBlocks } = await import('./js/markdown.js'); out(parseBlocks(DATA));", text)
    assert [b["type"] for b in got] == ["h", "p", "table", "list", "list", "rule", "p", "code"]
    assert got[1]["text"] == "Place: the shop\nCast: A, B"
    assert got[2] == {"type": "table", "head": ["Scene", "Length"], "align": ["", "right"], "rows": [["s01 `a|b`", "12 s"], ["s02", ""]]}
    assert [x["depth"] for x in got[3]["items"]] == [0, 1, 0] and got[7]["text"] == "# code"


@NODE
def test_a_text_that_is_still_being_written_never_breaks_the_page(tmp_path):
    text = "**bold** and *it* 2 * 3 * 4\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n```\nx"
    got = page_code(tmp_path, "const { parseBlocks } = await import('./js/markdown.js'); out([...DATA].map((_, i) => parseBlocks(DATA.slice(0, i)).length));", text)
    assert got[-1] == 3
