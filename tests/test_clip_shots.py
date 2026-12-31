"""A video as the start of a film (clip_shots.py, fp from-clip, and the desk's side of it): its shots, what a reader is asked, its answer checked, and the scenes and shots it
becomes as one change. ffmpeg is the real one; the readings are written here."""
from __future__ import annotations

import json
import shutil
from types import SimpleNamespace

import pytest
from test_blockout3d_chat import desk  # noqa: F401
from test_blockout3d_desk import press
from test_clip_layout import film
from test_film_desk import fp, touch
from film_production import clip_shots as cs, review_run

pytestmark = pytest.mark.skipif(not all(map(shutil.which, ("ffmpeg", "ffprobe"))), reason="ffmpeg is not on this PC")
SHOTS, SET, CLIP = "/api/projects/alpha/film-shots", "/api/projects/alpha/set", "/api/projects/alpha/blockout3d/clip"
READ = {"people": [{"id": "a", "name": "Man, in red", "looks": "tall, a red coat"}, {"id": "b", "name": "Guard", "looks": "a grey uniform"}, {"id": "no way", "name": "Nobody"}],
        "places": [{"id": "gate", "name": "City Gate", "looks": "a stone gate at dusk"}],
        "scenes": [{"from": 1, "to": 2, "name": "At the Gate", "place": "gate", "purpose": "{a} is let in"}, {"from": 3, "to": 3, "name": "Inside", "place": "nowhere", "purpose": ""}],
        "shots": [{"n": 1, "what": "{a} walks up to {b}", "beat": "He has no pass", "size": "wide", "move": "push in", "people": ["a", "b", "x"]},
                  {"n": 2, "what": "{b} steps aside", "beat": "", "size": "huge", "move": "wobble", "people": ["b"]},
                  {"n": 3, "what": "{a} stands in a square", "beat": "He is in", "size": "ews", "move": "HOLD", "people": ["a"]}, {"n": 9, "what": "nothing"}]}


@pytest.fixture
def video(desk):  # noqa: F811
    """The desk with a video of three shots in its library, and a film with nothing in it: (desk, the video's id, the film's, a function that files a reading as Gemini's report)."""
    d = desk
    film(d.alpha / "refs/reel.mp4", (2, 1, 2))
    for argv in (["ref", str(d.alpha), "add", "refs/reel.mp4", "--tags", "reference"], ["film", str(d.alpha), "add", "--title", "From a video"]):
        assert fp.main(argv) == 0
    data = d.app.load("alpha")[0].data
    rid, fid, count = next(e["id"] for e in data["library"] if "reel" in json.dumps(e)), data["films"][-1]["id"], iter(range(1, 99))

    def read(said=READ, bounds=(0, 2, 3, 5)):
        n = next(count)
        rows = "".join(cs.SHOT_LINE.format(n=i, a=a, b=b) + "\n" for i, (a, b) in enumerate(zip(bounds, bounds[1:]), 1))
        touch(d.alpha / f"reviews/shots{n}.md", (f"# Gemini review\n\n- brief: shots\n- read check: matches ffprobe for every file\n\n## Brief\n\n{rows}\n## Gemini's report\n\n"
              f"FILE CHECK: reel.mp4: duration 5 s, sound no\n```json\n{json.dumps(said)}\n```\n").encode())
        assert fp.main(["report", str(d.alpha), "add", "--item", f"library:{rid}", "--by", "gemini", "--file", f"reviews/shots{n}.md", "--of", "refs/reel.mp4", "--brief", "shots"]) == 0
    return SimpleNamespace(d=d, rid=rid, fid=fid, read=read)


def look(c, **body):
    return press(c.d, SHOTS, {"clip": c.rid, **body})[:2]


def make(c, plan, fid=None):
    return press(c.d, SET, {"op": "film.from_clip", "fid": fid or c.fid, "plan": plan})[:2]


def ledger(c) -> dict:
    return c.d.app.load("alpha")[0].data


def plan(c, **more) -> dict:
    return {"clip": c.rid, "cast": [{"name": "Rook", "about": "tall, a red coat"}], "places": [{"name": "City Gate", "about": "a stone gate"}],
            "scenes": [{"name": "At the Gate", "purpose": "Rook is let in", "place": "City Gate",
                        "shots": [{"from": 0, "to": 2, "action": "Rook walks up to Zed", "beat": "Rook has no pass", "size": "wide", "move": "push in", "cast": ["Rook", "zed"], "hand": ["action"]},
                                  {"from": 2, "to": 3, "action": "Zed steps aside", "beat": "", "size": "", "move": "", "cast": ["Zed"]}]},
                       {"name": "Inside", "shots": [{"from": 3.5, "to": 5, "action": "", "beat": "He is in", "cast": []}]}], **more}


def test_a_video_is_cut_into_its_shots_with_a_picture_of_each(video):
    status, it = look(video)
    assert status == 200 and it["bounds"] == [0, pytest.approx(2, abs=0.05), pytest.approx(3, abs=0.05), pytest.approx(5, abs=0.05)] and it["read"] is None and it["over"] == 0
    assert [bool(s["scene"]) for s in it["shots"]] == [True, False, False] and all(s["still"]["exists"] and s["still"]["url"] and s["action"] == "" for s in it["shots"])
    folder = cs.folder_of(video.d.alpha, video.rid)
    was = {f.name for f in folder.iterdir()}
    assert look(video)[1]["shots"] == it["shots"] and {f.name for f in folder.iterdir()} == was  # made once
    status, other = look(video, cuts=[0, 1, 3, 5])
    assert status == 200 and other["bounds"][:2] == [0, 1] and len(other["shots"]) == 3
    for bad in ([], [2, 1], [0, 99, 100], "0, 2", [0, True]):
        assert look(video, cuts=bad)[0] == 400
    assert look(video)[1]["bounds"] == other["bounds"]
    assert press(video.d, SHOTS, {"clip": "R999"})[0] == 400


def test_the_request_names_every_shot_and_goes_with_the_sheets(video):
    look(video)
    L = video.d.app.load("alpha")[0]
    item = review_run.resolve(L, f"library:{video.rid}")
    sheets = review_run.sheets_of(L, item)
    assert len(sheets) == 1 and sheets[0][0].is_file()
    words = "\n".join(cs.asks(item.ctx["clip"], "reel.mp4", {sheets[0][0].name: "sheet_1.jpg"}))
    assert len(cs.SHOT_READ.findall(words)) == 3 and "- sheet_1.jpg: shots 1 to 3" in words


def test_only_what_holds_of_a_reading_is_kept():
    got = cs.reading(f"Here it is\n```json\n{json.dumps(READ)}\n```", [0, 2, 3, 5])
    assert list(got["people"]) == ["a", "b"] and got["people"]["a"]["name"] == "Man in red" and list(got["shots"]) == [1, 2, 3]
    assert got["shots"][1]["cast"] == ["a", "b"] and (got["shots"][2]["size"], got["shots"][2]["move"]) == ("", "") and got["scenes"][1]["place"] is None
    for none in ("nothing", "{}", '{"shots": []}', '{"shots": [{"n": 7}]}'):
        with pytest.raises(cs.No):
            cs.reading(none, [0, 2, 3, 5])


def test_a_reading_fills_the_rows_also_of_shots_that_were_cut_otherwise_since(video):
    look(video)
    video.read()
    it = look(video)[1]
    assert it["read"] and [s["scene"] and s["scene"]["name"] for s in it["shots"]] == ["At the Gate", None, "Inside"] and it["shots"][0]["action"] == "{a} walks up to {b}"
    one = look(video, cuts=[0, 3, 5])[1]["shots"]
    assert one[0]["action"] == "{a} walks up to {b}. {b} steps aside" and one[0]["cast"] == ["a", "b"] and one[1]["scene"]["name"] == "Inside"
    split = look(video, cuts=[0, 1, 2, 3, 5])[1]["shots"]
    read = {**READ, "shots": [*READ["shots"][:1], {**READ["shots"][1], "goes_on": True}, READ["shots"][2]]}
    look(video, cuts=[0, 2, 3, 5])
    assert look(video)[1]["joined"] is None
    video.read(read)
    assert look(video)[1]["joined"] == [0, pytest.approx(3, abs=0.05), pytest.approx(5, abs=0.05)]
    assert split[0]["action"] == split[1]["action"] and [bool(s["scene"]) for s in split] == [True, False, False, True]


def test_the_list_becomes_scenes_shots_beats_cast_and_places_with_one_undo(video):
    before = ledger(video)
    status, res = make(video, plan(video))
    assert status == 200 and res["change"]["n"]
    now = ledger(video)
    one, two = [sc for sc in now["scenes"] if sc["film"] == video.fid]
    assert (one["name"], one["purpose"], one["location"], two["name"], two["location"]) == ("At the Gate", "Rook is let in", "City Gate", "Inside", None)
    a, b = one["shots"]
    assert a["range_s"] == [0, 2] and b["range_s"] == [2, 3] and two["shots"][0]["range_s"] == [0, 1.5]
    assert a["cast"] == ["Rook", "Zed"] and a["action"] == "Rook walks up to Zed" and a["move"] == "push in" and a["from_clip"] == {"clip": video.rid, "from": 0, "to": 2}
    assert a["made_by"]["action"] == fp.model.HAND and a["made_by"]["size"] == fp.model.AI and a["made_by"]["range_s"] == fp.model.HAND
    rows = fp.current(fp.slot("scene", one, "beats"))["rows"]
    assert [r["text"] for r in rows] == ["Rook has no pass"] and a["beats"] == b["beats"] == [rows[0]["id"]]  # the second goes on with it
    assert now["bible"]["cast"]["Rook"]["about"] == "tall, a red coat" and "City Gate" in now["bible"]["locations"] and list(now["bible"]["cast"]).count("Zed") == 1
    assert fp.main(["verify", str(video.d.alpha)]) == 0
    assert fp.main(["revert", str(video.d.alpha), str(res["change"]["n"])]) == 0
    then = ledger(video)
    assert then["scenes"] == before["scenes"] and then["bible"]["cast"].keys() == before["bible"]["cast"].keys()
    assert make(video, plan(video))[0] == 200  # and once more


def test_what_cannot_be_made_changes_nothing(video):
    before = (video.d.alpha / "production.json").read_bytes()
    ok = plan(video)
    shot = lambda **k: {**ok, "scenes": [{"name": "One", "shots": [{"from": 0, "to": 2, **k}]}]}  # noqa: E731
    for bad in ({}, {**ok, "scenes": []}, {**ok, "clip": "R999"}, {**ok, "scenes": [{"name": "", "shots": [{"from": 0, "to": 1}]}]}, shot(cast=["Nobody"]), shot(size="huge"), shot(move="wobble"), shot(to=0.1),
                shot(**{"from": -1}), shot(to="x"), shot(to=float("inf")), {**ok, "cast": [{"name": "A, B"}]}, {**ok, "scenes": [{"name": "One", "shots": [{"from": 0, "to": 1}] * 201}]}):
        assert make(video, bad)[0] == 400, bad
    assert make(video, ok, "f99")[0] == 400
    assert (video.d.alpha / "production.json").read_bytes() == before and not list(video.d.alpha.glob(".desk-*"))


def test_a_scene_from_a_video_is_laid_out_from_its_own_stretch_of_it(video):
    assert make(video, plan(video))[0] == 200
    one, two = [sc["id"] for sc in ledger(video)["scenes"] if sc["film"] == video.fid]
    status, it = press(video.d, CLIP, {"scene": two, "clip": video.rid, "fresh": True})[:2]
    assert status == 200 and it["bounds"] == [3.5, 5] and it["onto"] == {"1": f"{two}_sh010"}
    it = press(video.d, CLIP, {"scene": one, "clip": video.rid, "fresh": True})[1]
    assert it["bounds"] == [0, 2, 3] and it["onto"] == {"1": f"{one}_sh010", "2": f"{one}_sh020"}
    press(video.d, CLIP, {"scene": one, "clip": video.rid, "cuts": [0, 1, 3]})
    assert press(video.d, CLIP, {"scene": one, "clip": video.rid})[1]["bounds"] == [0, 1, 3]  # the director's own times stay while the dialog is open
