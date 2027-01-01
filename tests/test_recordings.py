"""A spoken line's own recording (recordings.py): cut from a longer one or a file of its own, sent with the runs that film the line,
and on no cut. The sounds are made here with the wave module and cut by the ffmpeg of this PC."""
import json
import math
import shutil
import struct
import wave

import pytest

from test_film_desk import desk, ok, pdesk  # noqa: F401
from film_production.core import model  # noqa: E402
from test_one_press import fp, last, load, p, plain, run, touch  # noqa: F401

pytestmark = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="no ffmpeg on this PC")


def tone(f, seconds, rate=16000):
    f.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(f), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(i / 9))) for i in range(int(seconds * rate))))
    return f


def long(f):
    with wave.open(str(f)) as w:
        return w.getnframes() / w.getframerate()


@pytest.fixture
def world(p, monkeypatch):
    """Scene s09 with two shots, a paid run of each and an H3 run; the Tailor speaks in the first shot, the Client in the second."""
    monkeypatch.delenv("FILM_FFMPEG", raising=False)
    monkeypatch.delenv("FILM_FFPROBE", raising=False)
    for who in ("Tailor", "Client"):
        run(p, "cast", "add", who)
    run(p, "scene", "add", "s09", "--name", "Fitting")
    for sid, a, b in (("sh1", "0", "4"), ("sh2", "4", "8")):
        run(p, "shot", "s09", "add", sid, "--range", a, b, "--action", "They talk")
    ids = [s["id"] for s in scene(p)["shots"]]
    for jid, shots, target in (("a1", ids[0], "happywan"), ("a2", ids[1], "happywan"), ("h1", ids[0], "h3")):
        run(p, "job", "s09", "add", jid, "--shots", shots, "--target", target, "--duration", "4")
    run(p, "line", "s09", "add", "--who", "Tailor", "--text", "Hold still, please.", "--at", "1")
    run(p, "line", "s09", "add", "--who", "Client", "--text", "I never move.", "--at", "5")
    tone(p / "audio/talk.wav", 12)
    return p


def scene(p):
    return next(s for s in load(p)["scenes"] if s["id"] == "s09")


def line(p, lid="l01"):
    return next(x for x in scene(p)["lines"] if x["id"] == lid)


def job(p, jid):
    return next(j for j in scene(p)["jobs"] if j["id"] == jid)


def voices(p, jid):
    return [r["ref"] for r in job(p, jid)["refs"] if r["role"] == "voice"]


def entry(p, rid):
    return next(e for e in load(p)["library"] if e["id"] == rid)


def cut(p, lid, a, b, src=None, **k):
    run(p, "line", "s09", "cut", lid, "--from", src or str(p / "audio/talk.wav"), "--in", str(a), "--out", str(b), **k)


# --------------------------------------------------------------------------- cutting
def test_a_line_is_cut_from_a_recording_and_goes_with_the_runs_that_film_it(world):
    p = world
    cut(p, "l01", 2, 5.5)
    rid = line(p)["clip"]
    e = entry(p, rid)
    src = e["cut_from"]["ref"]
    assert (e["cut_from"]["in_s"], e["cut_from"]["out_s"], e["seconds"], e["cast"], e["tags"]) == (2, 5.5, 3.5, ["Tailor"], ["line"])
    assert long(p / e["path"]) == pytest.approx(3.5, abs=0.02) and entry(p, src)["seconds"] == 12 and entry(p, src)["tags"] == ["recording"]
    assert voices(p, "a1") == [rid] and voices(p, "a2") == [] == voices(p, "h1")
    assert not scene(p).get("audio")  # on no cut
    assert long(p / "audio/talk.wav") == 12


def test_a_new_line_is_made_with_its_recording_in_one_save_and_undone_in_one(world):
    p = world
    was = load(p)
    run(p, "line", "s09", "cut", "--from", str(p / "audio/talk.wav"), "--in", "1", "--out", "3", "--who", "narrator", "--text", "And so it began.", "--at", "2")
    ln = line(p, "l03")
    assert ln["text"] == "And so it began." and entry(p, ln["clip"])["cast"] == []
    run(p, "revert", last(p))
    assert plain(load(p)) == plain(was)


def test_a_line_of_the_narrator_is_a_voice_over_that_no_run_sends_and_nobody_in_the_picture_speaks(world):
    p = world
    run(p, "line", "s09", "cut", "--from", str(p / "audio/talk.wav"), "--in", "1", "--out", "3.5", "--who", "narrator", "--text", "And so it began.", "--at", "2")
    run(p, "job", "s09", "add", "a3", "--shots", job(p, "a1")["shots"][0], "--target", "happywan", "--duration", "4")
    assert [voices(p, j) for j in ("a1", "a3", "h1")] == [[], [], []]
    take = model.World(fp, fp.Ledger(str(p)).load()).job("a1")
    told = take.to_prompt()
    assert 'Voice-over, laid on the cut and spoken by nobody in the picture: "And so it began."' in told and "narrator says" not in told
    assert "for a voice-over: that nobody in the picture speaks it" in told and "that the lips follow them" not in told
    assert 'Tailor says, word for word: "Hold still, please."' in told
    left = take.unsaid("0-4s: the Tailor works.")
    assert any("Hold still" in x for x in left) and not any("began" in x for x in left)
    run(p, "job", "s09", "ref", "a1", "add", line(p, "l03")["clip"], "--role", "voice")  # by the director's own hand it goes, as a voice-over
    told = model.World(fp, fp.Ledger(str(p)).load()).job("a1").to_prompt()
    assert "spoken by nobody in it, and no lips move to it" in told and "that the lips follow them" not in told


def test_a_line_shorter_than_a_model_takes_has_silence_behind_it(world):
    p = world
    cut(p, "l01", 1, 1.8)
    e = entry(p, line(p)["clip"])
    assert e["seconds"] == 0.8 and long(p / e["path"]) == pytest.approx(2.1, abs=0.02) and fp.recordings.sent_s(e) == 2.1


def test_cutting_again_puts_the_new_piece_in_the_place_of_the_old_one(world):
    p = world
    cut(p, "l01", 2, 5)
    first = line(p)["clip"]
    src = entry(p, first)["cut_from"]["ref"]
    cut(p, "l01", 2.5, 5, src)
    now = line(p)["clip"]
    assert now != first and voices(p, "a1") == [now]
    assert first not in {e["id"] for e in load(p)["library"]} and len([e for e in load(p)["library"] if set(e["tags"]) & {"line", "recording"}]) == 2


@pytest.mark.parametrize("a, b, said", [(5, 5.1, "too short"), (4, 3, "too short"), (0, 13, "12 s long")])
def test_a_stretch_that_is_no_line_is_refused(world, capsys, a, b, said):
    cut(world, "l01", a, b, code=1)
    assert said in capsys.readouterr().err and "clip" not in line(world)


def test_a_line_over_thirty_seconds_and_a_file_that_is_no_sound_are_refused(world, capsys):
    p = world
    tone(p / "audio/long.wav", 40, 8000)
    cut(p, "l01", 0, 35, str(p / "audio/long.wav"), code=1)
    assert "at most 30 s" in capsys.readouterr().err
    touch(p / "audio/broken.wav", b"no sound at all")
    cut(p, "l01", 0, 3, str(p / "audio/broken.wav"), code=1)
    assert "could not be cut" in capsys.readouterr().err
    assert not list((p / "audio/lines").glob("*"))


# --------------------------------------------------------------------------- a file of its own
def test_a_file_that_holds_the_line_alone_is_its_recording_as_it_is(world):
    p = world
    f = tone(p / "audio/mine.wav", 3)
    run(p, "line", "s09", "set", "l01", "--clip", str(f))
    e = entry(p, line(p)["clip"])
    assert e["path"] == "audio/mine.wav" and "cut_from" not in e and e["tags"] == ["line"] and voices(p, "a1") == [e["id"]]
    short = tone(p / "audio/short.wav", 1)
    run(p, "line", "s09", "set", "l01", "--clip", str(short))
    e = entry(p, line(p)["clip"])
    assert long(p / e["path"]) == pytest.approx(2.1, abs=0.02) and voices(p, "a1") == [e["id"]]


def test_a_recording_taken_off_goes_from_the_runs_too(world):
    p = world
    cut(p, "l01", 2, 5)
    run(p, "line", "s09", "set", "l01", "--clip", "")
    assert "clip" not in line(p) and voices(p, "a1") == []
    cut(p, "l01", 2, 5)
    run(p, "line", "s09", "remove", "l01")
    assert voices(p, "a1") == [] and all("cut_from" not in e for e in load(p)["library"])


def test_the_recording_of_a_line_is_not_removed_under_it(world, capsys):
    p = world
    cut(p, "l01", 2, 5)
    rid = line(p)["clip"]
    run(p, "ref", "remove", rid, code=1)
    assert "recording of a spoken line" in capsys.readouterr().err


# --------------------------------------------------------------------------- the runs
def test_what_was_left_out_by_hand_stays_out_and_a_new_run_starts_with_it(world):
    p = world
    cut(p, "l01", 2, 5)
    rid = line(p)["clip"]
    run(p, "job", "s09", "ref", "a1", "remove", rid)
    assert voices(p, "a1") == [] and fp.casting.unsent(fp, fp.Ledger(str(p)).load(), scene(p), job(p, "a1")) == []
    run(p, "job", "s09", "add", "a3", "--shots", job(p, "a1")["shots"][0], "--target", "magi", "--duration", "4")
    assert voices(p, "a3") == [rid]


def test_a_run_without_pictures_sends_h3_no_sound_and_gets_it_back(world):
    p = world
    cut(p, "l01", 2, 5)
    rid = line(p)["clip"]
    run(p, "job", "s09", "set", "a1", "--target", "h3")
    assert voices(p, "a1") == []
    run(p, "job", "s09", "set", "a1", "--target", "seedance")
    assert voices(p, "a1") == [rid]


def standing(p):
    return fp.standing.Things(fp, fp.Ledger(str(p)).load())


def test_an_h3_run_and_a_rehearsal_send_the_recordings_of_their_lines(world):
    p = world
    touch(p / "refs/tailor.png", b"\x89PNG tailor")
    run(p, "ref", "add", str(p / "refs/tailor.png"), "--cast", "Tailor")
    pic = load(p)["library"][-1]["id"]
    for jid in ("a1", "h1"):
        if not any(r["ref"] == pic for r in job(p, jid)["refs"]):
            run(p, "job", "s09", "ref", jid, "add", pic, "--role", "character")
    cut(p, "l01", 2, 5)
    rid = line(p)["clip"]
    assert voices(p, "h1") == [rid] == voices(p, "a1")
    text = fp.model.World(fp, fp.Ledger(str(p)).load()).job("h1").to_prompt()
    assert "held at 1 s" in text and 'the recording of the line "Hold still, please.", 3 s' in text and "<Audio 1>" not in text
    assert standing(p).owns(rid) == [] and standing(p).owns(pic) == [("cast", "Tailor")]  # a recording is nobody's picture
    run(p, "job", "s09", "rehearse", "a1")
    trial = next(j for j in scene(p)["jobs"] if j.get("rehearses") == "a1")
    assert [(r["ref"], r["role"]) for r in trial["refs"]] == [(pic, "character"), (rid, "voice")]
    run(p, "art", "h1", "prompt", "add", str(touch(p / "words.txt", b"<Picture 1> speaks.")))
    assert (names := lambda: fp.casting.unnamed(fp, L := fp.Ledger(str(p)).load(), sc := fp.find_scene(L.data, "s09"),
                                               next(j for j in sc["jobs"] if j["id"] == "h1")))() == []
    args = lambda: fp.load_targets().compile(L := fp.Ledger(str(p)).load(), sc := fp.find_scene(L.data, "s09"),  # noqa: E731
                                             next(j for j in sc["jobs"] if j["id"] == "h1"))[0]["h3"]["args"]
    assert args()[args().index("--pin-audio") + 1].endswith("@24+3") and "--ref-audio" not in args()
    run(p, "line", "s09", "set", "l01", "--at", "")                                  # said at no known moment: a reference, which the prompt names
    run(p, "job", "s09", "set", "h1", "--shots", ",".join(s["id"] for s in scene(p)["shots"]))
    assert names() == ["<Audio 1> (Tailor)"] and "--ref-audio" in args() and "--pin-audio" not in args()
    run(p, "job", "s09", "set", "a1", "--target", "h3")
    assert voices(p, "a1") == [rid]


def test_a_line_of_a_later_shot_is_held_at_its_moment_in_the_run(world):
    p = world
    touch(p / "refs/client.png", b"\x89PNG client")
    run(p, "ref", "add", str(p / "refs/client.png"), "--cast", "Client")
    pic = load(p)["library"][-1]["id"]
    cut(p, "l02", 2, 3)                                                              # one second, with silence behind it in its file
    run(p, "job", "s09", "add", "h2", "--shots", scene(p)["shots"][1]["id"], "--target", "h3", "--duration", "4")
    if not any(r["ref"] == pic for r in job(p, "h2")["refs"]):
        run(p, "job", "s09", "ref", "h2", "add", pic, "--role", "character")
        run(p, "job", "s09", "ref", "h2", "fill")
    L = fp.Ledger(str(p)).load()
    sc = fp.find_scene(L.data, "s09")
    jb = next(j for j in sc["jobs"] if j["id"] == "h2")
    assert fp.casting.pinned(fp, L, sc, jb) == {line(p, "l02")["clip"]: [1]}         # said at 5 s, in a shot that starts at 4
    text = fp.model.World(fp, L).job("h2").to_prompt()
    assert "held at 1 s" in text and ", 1 s: this very voice" in text                # its own second, not the silence behind it
    got = fp.load_targets().compile(L, sc, jb)[0]
    assert got["h3"]["args"][got["h3"]["args"].index("--pin-audio") + 1].endswith("@24+1") and got["audio"][0]["label"] == "held at 1 s"


def test_a_recording_that_is_not_held_and_a_shot_shorter_than_its_lines_are_said_before_the_run(world):
    p = world
    touch(p / "refs/tailor.png", b"\x89PNG tailor")
    run(p, "ref", "add", str(p / "refs/tailor.png"), "--cast", "Tailor")
    pic = load(p)["library"][-1]["id"]
    if not any(r["ref"] == pic for r in job(p, "h1")["refs"]):
        run(p, "job", "s09", "ref", "h1", "add", pic, "--role", "character")
    cut(p, "l01", 2, 5)                                                              # three seconds, said at 1 s of a 4 s shot
    said = lambda: " ".join(fp.casting.clock(fp, L := fp.Ledger(str(p)).load(), sc := fp.find_scene(L.data, "s09"),  # noqa: E731
                                             next(j for j in sc["jobs"] if j["id"] == "h1")))
    assert said() == ""
    cut(p, "l01", 2, 7)                                                              # five seconds in a shot of four
    assert f"Shot {scene(p)['shots'][0]['id']} lasts 4 s. Its line needs about 5 s as recorded" in said() and "not held" not in said()
    run(p, "line", "s09", "set", "l01", "--at", "")                                  # no time: the action's words place it, nothing holds it
    run(p, "shot", "s09", "set", scene(p)["shots"][0]["id"], "--action", 'Tailor says "Hold still, please." and waits')
    assert "lasts 4 s" in said() and "The recording of l01, “Hold still, please.”, is not held at its moment" in said()
    assert "set l01 --at S" in said() and "a loose reference for this voice" in fp.model.World(fp, fp.Ledger(str(p)).load()).job("h1").to_prompt()
    assert "loose reference" not in fp.model.World(fp, fp.Ledger(str(p)).load()).job("a1").to_prompt()


def test_a_line_said_in_pieces_is_placed_in_the_shot_that_says_them(world):
    p = world
    run(p, "line", "s09", "add", "--who", "Client", "--text", "He was sitting down, reading a book. Blow it good!")
    run(p, "shot", "s09", "set", scene(p)["shots"][1]["id"], "--action", 'Client adds "He was sitting down, reading a book." Then: "Blow it good!"')
    L = fp.Ledger(str(p)).load()
    sc = fp.find_scene(L.data, "s09")
    assert fp.casting.said_where(fp, L, sc)(sc["lines"][-1]) == sc["shots"][1]["id"]


def test_a_model_is_sent_no_more_sound_than_it_takes(world):
    p = world
    run(p, "job", "s09", "set", "a1", "--shots", ",".join(s["id"] for s in scene(p)["shots"]), "--target", "magi")
    tone(p / "audio/both.wav", 40, 8000)
    cut(p, "l01", 0, 20, str(p / "audio/both.wav"))
    cut(p, "l02", 20, 35, str(p / "audio/both.wav"))
    assert voices(p, "a1") == [line(p)["clip"]] and voices(p, "a2") == [line(p, "l02")["clip"]]
    L = fp.Ledger(str(p)).load()
    said = fp.casting.gaps(fp, L, scene(p), job(p, "a1"))
    assert said["unsent"] == [] and "MAGI-2 takes 30 s of sound together" in " ".join(said["lines"])


def test_the_brief_says_whose_recording_each_sound_is(world):
    p = world
    cut(p, "l01", 2, 5)
    text = fp.model.World(fp, fp.Ledger(str(p)).load()).job("a1").to_prompt()
    assert 'Audio 1' in text and 'the recording of the line "Hold still, please.", 3 s' in text and "lips follow" in text


def test_a_line_with_a_recording_wants_no_voice_and_counts_as_recorded(world):
    p = world
    cut(p, "l01", 2, 5)
    L = fp.Ledger(str(p)).load()
    sc = next(s for s in L.data["scenes"] if s["id"] == "s09")
    t = fp.standing.Things(fp, L)
    assert t.line(sc, sc["lines"][0]) == "recorded" != t.line(sc, sc["lines"][1]) and fp.line_counts(L.data, sc) == (2, 1)
    assert json.dumps([x for x in fp.affected(L) if "s09/l01" in json.dumps(x)]) == "[]"


def test_a_copied_line_has_the_recording_too_and_it_is_sent_once(world):
    p = world
    cut(p, "l01", 2, 5)
    rid = line(p)["clip"]
    run(p, "line", "s09", "copy", "l01")
    run(p, "line", "s09", "set", "l03", "--at", "2")
    run(p, "job", "s09", "ref", "a1", "fill")
    assert voices(p, "a1") == [rid]
    cut(p, "l01", 3, 6)
    assert sorted(voices(p, "a1")) == sorted([rid, line(p)["clip"]]) and line(p, "l03")["clip"] == rid


# ---------------------------------------------------------------- on the desk
def test_on_the_desk_a_recording_is_added_cut_and_shown_on_its_line(pdesk, monkeypatch):
    monkeypatch.delenv("FILM_FFMPEG", raising=False)
    monkeypatch.delenv("FILM_FFPROBE", raising=False)
    d = pdesk
    tone(d.projects / "beta/audio/talk.wav", 9)
    send = lambda **k: ok(d, k)  # noqa: E731
    rid = send(op="recording.add", file="audio/talk.wav")["change"]["item"].split(":")[1]
    key = send(op="line.cut_new", scene="s01", who="narrator", text="Once.", **{"from": rid, "in": 1, "out": 4})["change"]["item"]
    lid = key.split("/")[1]
    of = lambda: next(x for sc in d.get("/api/projects/beta/model")[1]["scenes"] for x in sc["lines"] if x["id"] == lid)  # noqa: E731
    assert of()["recording"]["cut_from"] == {"ref": rid, "in_s": 1, "out_s": 4} and of()["recording"]["seconds"] == pytest.approx(3, abs=0.05)
    send(op="line.cut", scene="s01", id=lid, **{"from": rid, "in": 2, "out": 7})
    assert of()["recording"]["cut_from"]["out_s"] == 7
    said = next(x for x in d.get("/api/projects/beta/rehearsal?scene=s01")[1]["lines"] if x["id"] == lid)
    assert said["timed"] and said["len_s"] == pytest.approx(5, abs=0.05)
    assert not [a for sc in d.get("/api/projects/beta/model")[1]["scenes"] for a in sc.get("audio") or [] if (a.get("made_from") or {}).get("line") == lid]
    send(op="line.set", scene="s01", id=lid, clip="")
    assert not of()["recording"]


def test_the_print_says_take_where_the_log_says_job():
    said = "line l01 set on s01: Ana: sent by job, she says; sent by jobs j1, j2; not sent by job j3"
    assert fp.recordings.shown(said) == "line l01 set on s01: Ana: sent by job, she says; sent by takes j1, j2; not sent by take j3"
    assert fp.recordings.shown("line l01 removed from s01") == "line l01 removed from s01"
