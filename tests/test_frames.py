"""The frames of the clip a scene's shots came from (frames.py, core/clip_origin.py): pulled into the library, sent as `framing` by a take whose model takes one, numbered
with its other pictures, and told in its brief. ffmpeg is the real one; nothing is sent."""
from __future__ import annotations

import json
import shutil
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_clip_layout import film  # noqa: E402
from test_targets import add_job, build, comp, fp, has, load, png, save, targets, touch  # noqa: E402
from film_production import clip_layout  # noqa: E402
from film_production.core import clip_origin, model, rehearsals  # noqa: E402
from film_production.core.paid import PAID  # noqa: E402

pytestmark = pytest.mark.skipif(not all(map(shutil.which, ("ffmpeg", "ffprobe"))), reason="ffmpeg is not on this PC")
A, B, C, D = (f"s01_sh0{n}0" for n in (1, 2, 3, 4))
HW, SD = dict(target="happywan", route="happywan", h3=None, clip=False), dict(target="seedance", route="fal-seedance", h3=None, clip=False)


@pytest.fixture(scope="module")
def reel(tmp_path_factory):
    """Three pictures: 0 to 2, 2 to 3 and 3 to 5 s."""
    return film(tmp_path_factory.mktemp("reel") / "reel.mp4", (2, 1, 2), "320x180").read_bytes()


@pytest.fixture
def p(tmp_path, monkeypatch, reel):
    """A scene of four shots: two that say which stretch of the reel they came from (the second plays it at half speed), one that was laid out from it in 3D, one from nowhere."""
    monkeypatch.delenv(fp.PANEL_MARK, raising=False)
    p = build(tmp_path)
    touch(p / "refs/reel.mp4", reel)
    run(p, "ref", "add", str(p / "refs/reel.mp4"))
    rid = load(p)["library"][-1]["id"]
    for sid, a, b in ((A, 0, 2), (B, 2, 4), (C, 4, 6), (D, 6, 7)):
        run(p, "shot", "s01", "add", sid, "--range", str(a), str(b))
    led = load(p)
    shots = led["scenes"][0]["shots"]
    shots[0]["from_clip"], shots[1]["from_clip"] = {"clip": rid, "from": 0, "to": 2}, {"clip": rid, "from": 2, "to": 3}
    save(p, led)
    lay(p, rid, {C: [3, 5]})
    return p


def run(p, *argv, code=0):
    assert (fp.main([argv[0], str(p), *argv[1:]]) or 0) == code, argv


def lay(p, rid, at):
    row = {"from": 0, "to": 5, "shots": [], "set": [], "cast": [], "at": at}
    touch(p / "blockout3d/s01/clip.json", json.dumps({"clip": rid, "reply": "a1", "date": "2026-12-31", "added": {rid: [row]}, "before": {}}))


def reel_id(p):
    return next(e["id"] for e in load(p)["library"] if e["path"] == "refs/reel.mp4")


def frames(p):
    return [e for e in load(p)["library"] if e.get("frame")]


def job(p, jid):
    return next(j for j in load(p)["scenes"][0]["jobs"] if j["id"] == jid)


def sends(p, jid):
    by = {e["id"]: (e.get("frame") or {}).get("shot") or e["path"] for e in load(p)["library"]}
    return [(by[r["ref"]], r["role"]) for r in job(p, jid)["refs"]]


def brief(p, jid):
    L = fp.Ledger(str(p)).load()
    return model.World(fp, L).job(jid)


# ----------------------------------------------------------------------------- which clip a shot came from
def test_a_shots_stretch_is_read_from_the_shot_and_from_the_layout(p):
    rid, sc = reel_id(p), load(p)["scenes"][0]
    assert clip_origin.of_scene(p, sc) == (rid, {A: [rid, 0, 2], B: [rid, 2, 3], C: [rid, 3, 5]})
    lay(p, rid, {A: [1, 2]})
    assert clip_origin.of_scene(p, sc)[1] == {A: [rid, 1, 2], B: [rid, 2, 3]}  # what was laid out last goes first
    lay(p, "r900", {A: [7, 8]})
    assert clip_origin.of_scene(p, sc) == ("r900", {A: ["r900", 7, 8], B: [rid, 2, 3]})
    (p / "blockout3d/s01/clip.json").unlink()
    assert clip_origin.of_scene(p, sc) == (rid, {A: [rid, 0, 2], B: [rid, 2, 3]})
    for sh in sc["shots"]:
        sh.pop("from_clip", None)
    assert clip_origin.of_scene(p, sc) == (None, {})


# ----------------------------------------------------------------------------- one frame
def test_a_frame_is_the_middle_of_the_shot_or_the_moment_asked_for(p, capsys):
    rid = reel_id(p)
    run(p, "ref", "set", rid, "--name", "The sketch reel")
    run(p, "shot", "s01", "frame", B)
    (one,) = frames(p)
    assert one["frame"] == {"clip": rid, "t": 2.5, "shot": B} and one["path"] == f"refs/frames/{B}_002500.png" and one["kind"] == "image"
    assert (one["name"], one["tags"], one["scenes"]) == ("Frame of sh020 at 2.5 s", ["shot-s01-sh020"], ["s01"])
    assert one["about"] == "A frame of The sketch reel at 2.5 s: the framing and poses of shot sh020."
    assert struct.unpack(">II", (p / one["path"]).read_bytes()[16:24]) == (320, 180)  # the clip's own size
    run(p, "shot", "s01", "frame", B, "--at", "3")  # the scene's clock: half of it, so the same second of the clip
    assert frames(p) == [one] and f"library {one['id']} is the frame of {B} at 2.5 s already" in capsys.readouterr().out
    run(p, "shot", "s01", "frame", B, "--at", "2.5")
    run(p, "shot", "s01", "frame", C)
    assert [e["frame"]["t"] for e in frames(p)] == [2.5, 2.25, 4]


def test_the_end_of_a_shot_is_its_own_last_picture_and_not_the_next_ones(p):
    run(p, "shot", "s01", "frame", A, "--at", "2")
    run(p, "shot", "s01", "frame", B, "--at", "2")
    run(p, "shot", "s01", "frame", C, "--at", "6")  # where the clip is over
    first, second, last = frames(p)
    assert first["frame"]["t"] == pytest.approx(2 - 1 / 24, abs=0.001) and second["frame"]["t"] == 2 and last["frame"]["t"] == pytest.approx(5 - 1 / 24, abs=0.001)
    run(p, "shot", "s01", "frame", A)
    look = lambda e: clip_layout._run([shutil.which("ffmpeg"), "-v", "error", "-i", p / e["path"], "-vf", "scale=16:9:flags=area,format=gray", "-f", "rawvideo", "-"], raw=True)  # noqa: E731
    middle = frames(p)[-1]
    assert clip_layout._apart(look(first), look(middle)) < clip_layout._apart(look(first), look(second))


def test_a_frame_that_cannot_be_pulled_is_refused_plainly(p, capsys, monkeypatch):
    was = (p / "production.json").read_bytes()
    for argv, says in (((A, "--at", "2.5"), f"2.5 s is outside shot {A}, which is from 0 to 2 s"), ((D,), f"Shot {D} came from no clip"), (("s01_sh999",), "has no shot")):
        run(p, "shot", "s01", "frame", *argv, code=1)
        assert says in capsys.readouterr().err
    run(p, "shot", "s01", "set", A, "--at", "1", code=1)
    with monkeypatch.context() as m:
        m.setattr(shutil, "which", lambda name, *a, **k: None)
        run(p, "shot", "s01", "frame", A, code=1)
    assert "ffmpeg is not on this PC" in capsys.readouterr().err
    (p / "refs/reel.mp4").unlink()
    run(p, "shot", "s01", "frame", A, code=1)
    assert "is not a video of the library that is on this PC" in capsys.readouterr().err
    assert (p / "production.json").read_bytes() == was and not (p / "refs/frames").exists()


def test_a_frame_whose_file_is_gone_is_pulled_again_into_its_entry(p):
    run(p, "shot", "s01", "frame", A)
    (one,) = frames(p)
    (p / one["path"]).unlink()
    run(p, "shots", "s01", "frames")
    assert next(e for e in frames(p) if e["frame"]["shot"] == A) == one and (p / one["path"]).is_file()


def test_every_shot_that_has_none_gets_its_middle_in_one_save(p, capsys):
    run(p, "shot", "s01", "frame", B, "--at", "2")
    n = load(p)["log"][-1]["n"]
    capsys.readouterr()
    run(p, "shots", "s01", "frames")
    a, c = frames(p)[1:]
    assert [(e["frame"]["shot"], e["frame"]["t"]) for e in (a, c)] == [(A, 1), (C, 4)] and load(p)["log"][-1]["n"] == n + 1
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"{A}: pulled, library {a['id']}, at 1 s of {reel_id(p)}" and out[1] == f"{B}: not pulled: library {frames(p)[0]['id']} is a frame of it already"
    assert out[2].startswith(f"{C}: pulled") and out[3].startswith(f"{D}: not pulled: Shot {D} came from no clip") and len(out) == 4
    run(p, "shots", "s01", "frames")
    assert load(p)["log"][-1]["n"] == n + 1
    run(p, "shots", "s01", "import", code=1)


# ----------------------------------------------------------------------------- the role
def test_only_a_model_that_takes_framing_is_offered_it():
    assert [t for t, x in targets.TARGETS.items() if "framing" in x["roles"]] == ["happywan"] == [t for t, m in PAID.items() if m.takes_framing]
    assert "framing" in fp.REF_ROLES and "framing and poses" in next(x["says"] for x in targets.TARGETS["happywan"]["can"] if x["what"] == "Pictures")


def test_a_framing_picture_is_numbered_with_the_others_or_refused(p):
    sent = [("r002", "character"), ("r001", "framing"), ("r007", "location")]
    add_job(p, "hw", refs=sent, **HW)
    add_job(p, "sd", refs=sent, **SD)
    add_job(p, "h3", refs=sent, h3="ref2v", clip=False)
    pkg, problems = comp(p, "hw")
    assert problems == [] and [(r["id"], r["label"]) for r in pkg["refs"]] == [("r002", "Image 1"), ("r001", "Image 2"), ("r007", "Image 3")]
    assert len(pkg["job_json"]["spec"]["inputs"]["reference_images"]) == 3
    for jid, name, labels in (("sd", "Seedance", ["image_1", None, "image_2"]), ("h3", "H3", None)):
        pkg, problems = comp(p, jid)
        assert has(problems, f"{name} does not take a framing picture: remove it (fp job ") and has(problems, f"ref {jid} remove r001)")
        assert labels is None or [r["label"] for r in pkg["refs"]] == labels
    add_job(p, "bare", refs=[sent[0], sent[2]], h3="ref2v", clip=False)
    plain, with_ = (comp(p, x)[0] for x in ("bare", "h3"))
    args = lambda pkg, jid: [str(x).replace(str(p / "jobs" / jid), "JOB") for x in pkg["h3"]["args"]]  # noqa: E731
    assert [r["label"] for r in plain["refs"]] == [r["label"] for r in with_["refs"] if r["id"] != "r001"] and args(plain, "bare") == args(with_, "h3")
    assert rehearsals.sent(job(p, "hw")["refs"]) == [r for r in job(p, "hw")["refs"] if r["role"] != "framing"]


def test_framing_pictures_count_against_the_models_most(p, monkeypatch):
    run(p, "shots", "s01", "frames")
    monkeypatch.setitem(fp.load_targets().PICTURES_MAX, "happywan", 2)
    L = fp.Ledger(str(p)).load()
    refs = [{"ref": "r001", "role": "framing", "at_s": None}]
    done, left = fp.casting.add(fp, L, L.data["scenes"][0], "happywan", refs, [("frame", e["id"]) for e in frames(p)])
    assert len(refs) == 2 and done == ["the frame of shot sh010 at 1 s"] and len(left) == 2


def test_any_picture_is_attached_as_framing_by_hand_and_with_no_time(p, capsys):
    add_job(p, "hw", **HW)
    run(p, "job", "s01", "ref", "hw", "add", "r010", "--role", "framing", "--at", "1", code=1)
    run(p, "job", "s01", "ref", "hw", "add", "r010", "--role", "framing")
    assert job(p, "hw")["refs"] == [{"ref": "r010", "role": "framing", "at_s": None}]
    (fact,) = brief(p, "hw").pictures().facts
    assert (fact.label, fact.value) == ("Image 1", "framing | entry r010")


# ----------------------------------------------------------------------------- a take sends the frames of its shots
@pytest.fixture
def drawn(p):
    """A frame of each shot that has a clip, and a second of the first; Ann, who is in the first shot, has a sheet."""
    run(p, "cast", "add", "Ann", "--sheet", str(touch(p / "refs/ann.png", png(8, 8))))
    run(p, "shot", "s01", "set", A, "--cast", "Ann")
    run(p, "shots", "s01", "frames")
    run(p, "shot", "s01", "frame", A, "--at", "0.5")
    return p


ALL = [("refs/ann.png", "character"), (A, "framing"), (A, "framing"), (B, "framing")]


def test_a_new_take_starts_with_the_frames_of_its_shots_after_its_other_pictures(drawn):
    p, add = drawn, ("job", "s01", "add")
    run(p, *add, "j1", "--duration", "4", "--shots", f"{A},{B}", "--target", "happywan")
    by = {e["id"]: e for e in load(p)["library"]}
    assert sends(p, "j1") == ALL and [by[r["ref"]]["frame"]["t"] for r in job(p, "j1")["refs"][1:]] == [0.5, 1, 2.5]
    for jid, target in (("j2", "seedance"), ("j3", "h3")):
        run(p, *add, jid, "--duration", "4", "--shots", f"{A},{B}", "--target", target)
        assert sends(p, jid) == ALL[:1]
    run(p, *add, "j4", "--duration", "4", "--shots", f"{A},{B}", "--target", "happywan", "--pictures", "[]")  # which of the cast and places: the frames are none of them
    assert sends(p, "j4") == ALL[1:] and job(p, "j4")["without"] == ["cast:Ann"]


def test_fill_attaches_them_and_one_removed_by_hand_stays_out(drawn, capsys):
    p = drawn
    add_job(p, "hw", shots=[B, A], **HW)
    add_job(p, "sd", shots=[B, A], **SD)
    run(p, "job", "s01", "ref", "sd", "fill")
    assert sends(p, "sd") == ALL[:1]
    L = fp.Ledger(str(p)).load()
    gaps = fp.casting.gaps(fp, L, L.data["scenes"][0], next(j for j in L.data["scenes"][0]["jobs"] if j["id"] == "hw"))
    assert gaps["unsent"] == ["Ann's sheet", "the frame of shot sh020 at 2.5 s", "the frame of shot sh010 at 0.5 s", "the frame of shot sh010 at 1 s"]
    run(p, "job", "s01", "ref", "hw", "fill")
    assert sends(p, "hw") == [ALL[0], ALL[3], ALL[1], ALL[2]]  # in the order the take holds its shots
    out = job(p, "hw")["refs"][1]["ref"]
    run(p, "job", "s01", "ref", "hw", "remove", out)
    run(p, "job", "s01", "ref", "hw", "fill")
    assert job(p, "hw")["without"] == [f"frame:{out}"] and sends(p, "hw") == ALL[:3]
    run(p, "job", "s01", "ref", "hw", "add", out, "--role", "framing")
    assert "without" not in job(p, "hw")


def test_a_frame_pulled_later_joins_no_take_by_itself(drawn, capsys):
    p = drawn
    run(p, "job", "s01", "add", "j1", "--duration", "4", "--shots", f"{A},{B}", "--target", "happywan")
    was = job(p, "j1")["refs"]
    capsys.readouterr()
    run(p, "shot", "s01", "frame", B, "--at", "3.5")
    out = capsys.readouterr().out
    assert job(p, "j1")["refs"] == was and f"take j1 can send it: fp job {fp.Ledger(str(p)).cli} s01 ref j1 fill" in out
    run(p, "job", "s01", "set", "j1", "--target", "seedance")
    assert job(p, "j1")["refs"] == was and has(comp(p, "j1")[1], "Seedance does not take a framing picture")


def test_the_brief_says_which_shot_a_picture_frames(drawn):
    p = drawn
    run(p, "job", "s01", "add", "j1", "--duration", "4", "--shots", f"{A},{B}", "--target", "happywan")
    facts = brief(p, "j1").pictures().facts
    assert [f.label for f in facts] == ["Image 1", "Image 2", "Image 3", "Image 4"]
    assert facts[3].value == f"framing | shot sh020, the clip at 2.5 s | A frame of {reel_id(p)} at 2.5 s: the framing and poses of shot sh020."
    was = brief(p, "j1").to_brief().marks()
    run(p, "job", "s01", "ref", "j1", "remove", job(p, "j1")["refs"][3]["ref"])
    now = brief(p, "j1").to_brief().marks()
    assert {k for k in was if was[k] != now[k]} == {"pictures"}


# ----------------------------------------------------------------------------- which frames a shot has
def test_a_shot_laid_out_again_onto_another_stretch_has_its_old_frame_no_more(p):
    rid, add = reel_id(p), ("job", "s01", "add")
    run(p, "shots", "s01", "frames")
    old = next(e for e in frames(p) if e["frame"]["shot"] == A)
    run(p, *add, "j1", "--duration", "2", "--shots", A, "--target", "happywan")
    assert "shot sh010, the clip at 1 s" in brief(p, "j1").pictures().facts[0].value
    lay(p, rid, {A: [3, 5], C: [3, 5]})
    assert brief(p, "j1").pictures().facts[0].value == f"framing | {old['about']}" and sends(p, "j1") == [(A, "framing")]  # the take keeps it, as a picture like any other
    run(p, *add, "j2", "--duration", "2", "--shots", A, "--target", "happywan")
    assert sends(p, "j2") == []
    run(p, "shots", "s01", "frames")
    new = frames(p)[-1]
    assert new["frame"] == {"clip": rid, "t": 4, "shot": A} and len(frames(p)) == 4  # the other shots have theirs still
    run(p, *add, "j3", "--duration", "2", "--shots", A, "--target", "happywan")
    assert [r["ref"] for r in job(p, "j3")["refs"]] == [new["id"]]
    touch(p / "blockout3d/s01/clip.json", json.dumps({**json.loads((p / "blockout3d/s01/clip.json").read_text()), "clip": "r001", "added": {"r001": [
        {"from": 0, "to": 5, "shots": [], "set": [], "cast": [], "at": {A: [3, 5]}}]}}))  # the same seconds, of another clip
    run(p, *add, "j4", "--duration", "2", "--shots", A, "--target", "happywan")
    assert sends(p, "j4") == []


def test_the_id_of_a_removed_shot_brings_none_of_its_frames(p):
    run(p, "shot", "s01", "frame", A)
    run(p, "shot", "s01", "remove", A)
    run(p, "shot", "s01", "add", A, "--range", "20", "22")
    run(p, "job", "s01", "add", "j1", "--duration", "2", "--shots", A, "--target", "happywan")
    assert len(frames(p)) == 1 and sends(p, "j1") == []
    add_job(p, "hw", shots=[A], refs=[(frames(p)[0]["id"], "framing")], **HW)
    assert brief(p, "hw").pictures().facts[0].value == f"framing | {frames(p)[0]['about']}"


def test_the_last_frame_of_a_stretch_is_the_shots_own(p):
    for sid, at in ((A, "2"), (A, "0"), (C, "6")):
        run(p, "shot", "s01", "frame", sid, "--at", at)
    L = fp.Ledger(str(p)).load()
    assert len(fp.casting.frames.of_shots(L, L.data["scenes"][0], [A, C])) == 3


def test_the_same_second_of_two_clips_is_two_files(p, reel):
    touch(p / "refs/other.mp4", reel + b"\0" * 8)
    run(p, "ref", "add", str(p / "refs/other.mp4"))
    other = load(p)["library"][-1]["id"]
    run(p, "shot", "s01", "frame", C)
    lay(p, other, {C: [3, 5]})
    run(p, "shots", "s01", "frames")
    one, two = [e for e in frames(p) if e["frame"]["shot"] == C]
    assert (one["path"], two["path"]) == (f"refs/frames/{C}_004000.png", f"refs/frames/{C}_004000_{other}.png") and (p / one["path"]).is_file() and (p / two["path"]).is_file()
    assert (one["frame"]["clip"], two["frame"]["clip"]) == (reel_id(p), other)


def test_the_blockout_page_leaves_out_a_shot_of_another_clip(p):
    import test_film_desk  # noqa: F401  (it puts the desk's folder on the path)
    from app_blockout import Blockouts
    sc = load(p)["scenes"][0]
    lay(p, "r900", {C: [7, 8]})
    assert Blockouts.clip_of_scene(p, sc) == ("r900", {C: [7, 8]})
    lay(p, reel_id(p), {C: [3, 5]})
    assert Blockouts.clip_of_scene(p, sc) == (reel_id(p), {A: [0, 2], B: [2, 3], C: [3, 5]})


# ----------------------------------------------------------------------------- what a picture shows in the role it is sent in
def unsent(p, jid):
    L = fp.Ledger(str(p)).load()
    sc = L.data["scenes"][0]
    return fp.casting.gaps(fp, L, sc, next(j for j in sc["jobs"] if j["id"] == jid))["unsent"]


def test_whoever_is_in_a_framing_picture_still_has_a_sheet_to_send(drawn):
    p = drawn
    run(p, "ref", "set", "r010", "--cast", "Ann")
    add_job(p, "hw", shots=[A], refs=[("r010", "framing")], **HW)
    sheet = next(e["id"] for e in load(p)["library"] if e["path"] == "refs/ann.png")
    assert "Ann's sheet" in unsent(p, "hw")
    run(p, "job", "s01", "ref", "hw", "fill")
    assert (sheet, "character") in [(r["ref"], r["role"]) for r in job(p, "hw")["refs"]] and unsent(p, "hw") == []
    run(p, "job", "s01", "ref", "hw", "remove", sheet)
    assert job(p, "hw")["without"] == ["cast:Ann"] and ("r010", "framing") in [(r["ref"], r["role"]) for r in job(p, "hw")["refs"]]
    run(p, "job", "s01", "ref", "hw", "set", "r010", "--new-role", "character")  # now it shows her
    assert "without" not in job(p, "hw")


def test_a_sheet_that_is_sent_for_its_framing_is_still_sent_as_the_sheet(drawn):
    p = drawn
    sheet = next(e["id"] for e in load(p)["library"] if e["path"] == "refs/ann.png")
    add_job(p, "hw", shots=[A], refs=[(sheet, "framing")], **HW)
    run(p, "job", "s01", "ref", "hw", "fill")
    assert [r["role"] for r in job(p, "hw")["refs"] if r["ref"] == sheet] == ["framing", "character"]
    run(p, "job", "s01", "ref", "hw", "remove", sheet, "--role", "framing")
    assert "without" not in job(p, "hw")
    run(p, "job", "s01", "ref", "hw", "remove", sheet)
    assert job(p, "hw")["without"] == ["cast:Ann"]


def test_frames_over_the_models_most_are_named_by_their_shot(drawn, capsys, monkeypatch):
    monkeypatch.setitem(fp.load_targets().PICTURES_MAX, "happywan", 2)
    run(drawn, "job", "s01", "add", "j1", "--duration", "4", "--shots", f"{A},{B}", "--target", "happywan")
    assert sends(drawn, "j1") == ALL[:2] and "not sent: the frame of shot sh010 at 1 s, the frame of shot sh020 at 2.5 s." in capsys.readouterr().out


# ----------------------------------------------------------------------------- undo
def test_a_pull_is_undone_until_a_take_sends_the_frame(p, capsys):
    run(p, "shot", "s01", "frame", A)
    run(p, "revert", str(load(p)["log"][-1]["n"]))
    assert frames(p) == []
    run(p, "shot", "s01", "frame", A)
    n = load(p)["log"][-1]["n"]
    add_job(p, "hw", shots=[A], **HW)
    run(p, "job", "s01", "ref", "hw", "fill")
    was = (p / "production.json").read_bytes()
    capsys.readouterr()
    run(p, "revert", str(n), code=1)
    err = capsys.readouterr().err
    assert "changed" in err and (p / "production.json").read_bytes() == was and sends(p, "hw") == [(A, "framing")]


# ----------------------------------------------------------------------------- one picture in two roles, and what a version was made with
def test_one_picture_in_two_roles_is_two_references_of_a_version(drawn):
    from film_production.core import versions
    from film_production.ledger import drift
    p, sheet = drawn, "r010"
    run(p, "ref", "set", sheet, "--cast", "Ann")
    was = [{"id": sheet, "role": "framing"}, {"id": sheet, "role": "character"}]
    L = fp.Ledger(str(p)).load()
    new = lambda refs, had=was: versions._refs(fp, L, {"refs": [{"ref": i, "role": r} for i, r in refs]}, {"refs": had})  # noqa: E731
    own = versions.whose(fp, L, sheet, "framing")
    assert new([(sheet, "framing"), (sheet, "character")]) == [] == new([(sheet, "character"), (sheet, "framing")])
    assert versions.whose(fp, L, sheet, "character") == "Ann's picture" != own and new([(sheet, "character")]) == [f"{own} taken off"]
    assert new([(sheet, "framing")]) == ["Ann's picture taken off"] and new([]) == [f"{own} taken off", "Ann's picture taken off"]
    assert new([(sheet, "character")], was[:1]) == ["Ann's picture"] and new([(sheet, "framing")], was[1:]) == [own]  # another role: changed, and nothing taken off
    said = lambda a, b: [x for x, _ in drift.facts_drift(a, b, "THE")]  # noqa: E731
    assert said({"refs": was}, {"refs": was[::-1]}) == []
    assert said({"refs": was}, {"refs": was[1:]}) == [f"THE was made with {sheet} as framing, which the take no longer sends"]
    assert said({"refs": was[:1]}, {"refs": was[1:]}) == [f"THE was made with {sheet} as framing; it is character now"]


# ----------------------------------------------------------------------------- H3's most
@pytest.fixture
def crowd(p):
    """Eleven people in the first shot, each with a sheet."""
    who = [f"P{i:02d}" for i in range(1, 12)]
    for n, x in enumerate(who):
        run(p, "cast", "add", x, "--sheet", str(touch(p / f"refs/{x}.png", png(8, 9 + n))))
    run(p, "shot", "s01", "set", A, "--cast", ",".join(who))
    return p, who


def test_h3_gets_no_more_pictures_than_its_model_takes(crowd, capsys):
    p, who = crowd
    run(p, "job", "s01", "add", "j1", "--duration", "2", "--shots", A, "--target", "h3")
    assert sends(p, "j1") == [(f"refs/{x}.png", "character") for x in who[:9]]
    assert "notice: The model takes 9 reference pictures for this take, so these are not sent: P10, P11." in capsys.readouterr().out
    L = fp.Ledger(str(p)).load()
    g = fp.casting.gaps(fp, L, sc := L.data["scenes"][0], next(j for j in sc["jobs"] if j["id"] == "j1"))
    assert g["unsent"] == [] and "it sends 9 pictures already, as many as its model takes." in g["lines"][0]
    add_job(p, "h3", shots=[A], h3="ref2v", clip=False, refs=[("r010", "first")])
    led = load(p)
    jb = next(j for j in led["scenes"][0]["jobs"] if j["id"] == "h3")
    fp.casting.add(fp, L, sc, "h3", refs := jb["refs"], [("cast", x) for x in who])
    assert [r["role"] for r in refs] == ["first", *["character"] * 9]  # a first picture is none of them
    jb["refs"] = []
    save(p, led)
    run(p, "job", "s01", "ref", "h3", "fill")
    assert len(job(p, "h3")["refs"]) == 9


def trial(p):
    return next(j for j in load(p)["scenes"][0]["jobs"] if j.get("rehearses") == "paid")


def test_a_rehearsal_sends_as_many_as_h3_takes_and_what_was_taken_off_it_stays_off(crowd, capsys):
    p, who = crowd
    run(p, "job", "s01", "add", "paid", "--duration", "2", "--shots", A, "--target", "happywan")
    run(p, "job", "s01", "ref", "paid", "add", "r010", "--role", "look", "--pos", "1")  # a picture of nobody
    run(p, "job", "s01", "ref", "paid", "remove", next(r["ref"] for r in job(p, "paid")["refs"] if "P05" in next(e["path"] for e in load(p)["library"] if e["id"] == r["ref"])))
    capsys.readouterr()
    rehearse = lambda: run(p, "job", "s01", "rehearse", "paid")  # noqa: E731
    rehearse()
    first = [r["ref"] for r in trial(p)["refs"]]
    assert first == [r["ref"] for r in job(p, "paid")["refs"]][:9] and first[0] == "r010"
    assert "notice: H3 takes 9 reference pictures, so the rehearsal does not send: P10's picture, P11's picture." in capsys.readouterr().out
    for rid in first[:2]:
        run(p, "job", "s01", "ref", trial(p)["id"], "remove", rid)
    assert trial(p)["without"] == ["cast:P01", "cast:P05", "style:r010"]
    rehearse()
    now = [r["ref"] for r in trial(p)["refs"]]
    assert now == [r["ref"] for r in job(p, "paid")["refs"]][2:11] and trial(p)["without"] == ["cast:P01", "cast:P05", "style:r010"]
    sheet = next(e["id"] for e in load(p)["library"] if e["path"] == "refs/P05.png")
    run(p, "job", "s01", "ref", "paid", "add", sheet, "--role", "character", "--pos", "1")  # the take sends it again, and so does its rehearsal
    rehearse()
    assert trial(p)["refs"][0]["ref"] == sheet and trial(p)["without"] == ["cast:P01", "style:r010"]


# ----------------------------------------------------------------------------- what is read
def test_the_files_of_a_3d_scene_are_read_once_for_a_load_and_only_where_a_frame_may_be(drawn, monkeypatch):
    p, read = drawn, []
    was = clip_origin.stretches
    monkeypatch.setattr(clip_origin, "stretches", lambda base, sid: read.append(sid) or was(base, sid))
    for i in range(3):
        add_job(p, f"hw{i}", shots=[A, B], **HW)
    add_job(p, "sd", shots=[A, B], **SD)
    L = fp.Ledger(str(p)).load()
    sc = L.data["scenes"][0]
    fp.casting.gaps(fp, L, sc, next(j for j in sc["jobs"] if j["id"] == "sd"))
    assert read == []
    for jb in sc["jobs"]:
        fp.casting.gaps(fp, L, sc, jb)
    assert read == ["s01"]
    L.load()
    fp.casting.gaps(fp, L, L.data["scenes"][0], next(j for j in L.data["scenes"][0]["jobs"] if j["id"] == "hw0"))
    assert read == ["s01", "s01"]


def test_a_shot_that_could_not_be_pulled_is_a_notice(p, capsys, monkeypatch):
    was = clip_layout.still_of
    monkeypatch.setattr(clip_layout, "still_of", lambda clip, t, to, look: None if t == 2.5 else was(clip, t, to, look))
    add_job(p, "hw", shots=[A, B, C, D], **HW)
    run(p, "shots", "s01", "frames", "--take", "hw")
    out = capsys.readouterr().out.splitlines()
    assert f"notice: No frame of shot {B} was pulled: The clip {reel_id(p)} has no picture at 2.5 s." in out and sends(p, "hw") == [(A, "framing"), (C, "framing")]
    monkeypatch.setattr(clip_layout, "still_of", lambda *a: None)
    led = load(p)
    led["scenes"][0]["jobs"][-1].update(shots=[B], refs=[])
    save(p, led)
    run(p, "shots", "s01", "frames", "--take", "hw", code=1)
    assert f"No frame of shot {B} was pulled" in capsys.readouterr().err


def test_a_frame_that_goes_in_another_role_gets_this_one_on_the_press(drawn, capsys):
    p = drawn
    fid = next(e["id"] for e in frames(p) if e["frame"]["shot"] == B)
    add_job(p, "hw", shots=[B], refs=[(fid, "look")], **HW)
    n = load(p)["log"][-1]["n"]
    run(p, "shot", "s01", "frame", B, "--take", "hw")
    assert [(r["ref"], r["role"]) for r in job(p, "hw")["refs"]] == [(fid, "framing")] and load(p)["log"][-1]["n"] == n + 1
    assert f"{fid} set: framing (was look)" in capsys.readouterr().out
    run(p, "shot", "s01", "frame", B, "--take", "hw")
    assert load(p)["log"][-1]["n"] == n + 1
