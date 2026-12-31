"""A scene's blockout beside the clip it was laid out from (views/beside.js, the desk's blockout3d/beside), and the notes at a moment of a shot that say what
they are for: written and changed from the page and by fp, and read by a take's brief."""
from __future__ import annotations

import json

import pytest
from test_blockout3d_desk import EXPORT, desk, draws, press  # noqa: F401
from test_clip_layout import answer, clip, lay, look, pytestmark  # noqa: F401
from test_film_desk import fp
from test_find import NODE, page_code
import blockout3d

BESIDE = "/api/projects/alpha/blockout3d/beside"
REFERENCE = "/api/projects/alpha/blockout3d/reference"


def beside(d) -> dict:
    status, body, _ = press(d, BESIDE, {"scene": "s01"})
    assert status == 200, body
    return body


def put(d, op: str, **body) -> tuple[int, dict]:
    return d.post("/api/projects/alpha/set", {"op": f"note.{op}", "shot": "sh010", **body})[:2]


def shot(d, sid="sh010") -> dict:
    return next(s for s in d.ledger()["scenes"][0]["shots"] if s["id"] == sid)


def test_each_shot_plays_with_its_own_stretch_of_the_clip(clip, monkeypatch):  # noqa: F811
    draws(monkeypatch)
    clip.read(answer((0.5, 2, 3.5)), bounds=(0.5, 2, 3.5))
    assert lay(clip, onto={"2": "sh005", "1": "sh010"})[0] == 200  # the other way round
    assert press(clip.d, EXPORT, {"scene": "s01"})[0] == 200
    got = beside(clip.d)
    assert [(s["id"], s["from"], s["to"], s["clip"]) for s in got["shots"]] == [("sh005", 0, 2, [2, 3.5]), ("sh010", 2, 5, [0.5, 2])]
    assert got["clip"]["id"] == clip.rid and got["clip"]["from"] == 0.5 and got["video"]["name"].startswith("guide_labeled_") and got["why"] is None
    folder = clip.d.alpha / "blockout3d/s01"
    (copy,) = folder.glob("clip_*.mp4")
    assert got["clip"]["file"]["name"] == copy.name and got["clip"]["file"]["url"] and blockout3d.slicer().ffprobe(copy)["nb_read_frames"] == 3 * 24
    made = copy.stat().st_mtime_ns
    assert beside(clip.d) == got and copy.stat().st_mtime_ns == made  # made once
    # one shot laid out again from elsewhere: the copy holds both stretches, and the one before it goes
    clip.read(answer((0, 1, 2)), bounds=(0, 1, 2))
    lay(clip, onto={"1": "sh010"})
    got = beside(clip.d)
    assert got["shots"][1]["clip"] == [0, 1] and [f.name for f in folder.glob("clip_*.mp4")] == [got["clip"]["file"]["name"]]


def test_a_shot_made_from_the_video_plays_beside_its_stretch_until_it_is_laid_out(clip, monkeypatch):  # noqa: F811
    draws(monkeypatch)
    f = clip.d.alpha / "production.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    for sh in data["scenes"][0]["shots"]:
        sh["from_clip"] = {"clip": clip.rid, "from": 0 if sh["id"] == "sh005" else 2, "to": 2 if sh["id"] == "sh005" else 3.5}
    f.write_text(json.dumps(data), encoding="utf-8")
    assert press(clip.d, EXPORT, {"scene": "s01"})[0] == 200
    assert [s["clip"] for s in beside(clip.d)["shots"]] == [[0, 2], [2, 3.5]]
    clip.read(answer((0.5, 2, 3.5)), bounds=(0.5, 2, 3.5))
    seen = look(clip, cuts=[0.5, 2, 3.5])[1]["read"]["id"]
    assert lay(clip, onto={"1": "sh010"}, report=seen)[0] == 200  # one of them, from elsewhere in it
    assert [s["clip"] for s in beside(clip.d)["shots"]] == [[0, 2], [0.5, 2]]


def test_a_take_has_the_clip_its_scene_was_laid_out_from_with_or_without_a_blockout(clip, monkeypatch):  # noqa: F811
    draws(monkeypatch)
    laid = lambda: {x["kind"]: x for x in clip.d.get("/api/projects/alpha/takes")[1]["layouts"].get("s01", [])}  # noqa: E731
    ready = lambda: press(clip.d, REFERENCE, {"scene": "s01"})[:2]  # noqa: E731
    assert "reference" not in laid() and ready() == (200, {"clip": None, "why": "No clip was laid out in this scene."})
    clip.read(answer((0.5, 2, 3.5)), bounds=(0.5, 2, 3.5))
    assert lay(clip, onto={"2": "sh005", "1": "sh010"})[0] == 200
    ref = laid()["reference"]
    assert (ref["clip"], ref["scene"], ref["file"]["name"]) == (clip.rid, "s01", "ref clip.mp4") and not list((clip.d.alpha / "blockout3d/s01").glob("clip_*.mp4"))  # a read makes nothing
    assert ref["shots"] == [{"id": "sh005", "from": 2, "to": 3.5}, {"id": "sh010", "from": 0.5, "to": 2}]
    status, got = ready()
    assert status == 200 and got["why"] is None and got["clip"]["from"] == 0.5 and got["clip"]["file"]["name"].startswith("clip_") and got["clip"]["file"]["url"]
    assert press(clip.d, EXPORT, {"scene": "s01"})[0] == 200
    assert beside(clip.d)["clip"] == ready()[1]["clip"]  # one copy for both pages
    (clip.d.alpha / "refs/ref clip.mp4").unlink()
    assert "reference" not in laid() and "is not a video of the library that is on this PC" in ready()[1]["why"]
    assert press(clip.d, REFERENCE, {"scene": "s99"})[0] == 404


def test_with_no_clip_or_no_blockout_the_page_says_so(clip, monkeypatch):  # noqa: F811
    draws(monkeypatch)
    old = beside(clip.d)  # a blockout made elsewhere, with no cut list
    assert old["shots"] == [] and "no cut list" in old["why"]
    assert press(clip.d, EXPORT, {"scene": "s01"})[0] == 200
    got = beside(clip.d)
    assert got["clip"] is None and got["no_clip"] is None and [s["clip"] for s in got["shots"]] == [None, None]
    clip.read(answer())
    lay(clip)
    (clip.d.alpha / "refs/ref clip.mp4").unlink()
    got = beside(clip.d)
    assert got["clip"] is None and "is not a video of the library that is on this PC" in got["no_clip"] and [s["id"] for s in got["shots"]] == ["sh005", "sh010"]
    assert press(clip.d, BESIDE, {"scene": "s99"})[0] == 404


def test_a_note_at_a_moment_is_written_changed_ticked_off_and_deleted_each_with_undo(desk):  # noqa: F811
    status, res = put(desk, "add", **{"for": "blockout", "t": 1.25, "text": "He stands further left", "on": "v1"})
    assert status == 200 and res["change"]["item"] == "shot:sh010", res
    (n,) = shot(desk)["notes"]
    assert (n["id"], n["for"], n["t"], n["on"], n["by"]) == ("n1", "blockout", 1.25, "v1", "director")
    assert put(desk, "set", id="n1", **{"for": "story", "text": "He waits"})[0] == 200 and put(desk, "set", id="n1", done=True)[0] == 200
    (n,) = shot(desk)["notes"]
    assert (n["for"], n["text"], n["t"], n["done"]) == ("story", "He waits", 1.25, True)
    assert put(desk, "set", id="n1", open=True)[0] == 200 and "done" not in shot(desk)["notes"][0]
    status, res = put(desk, "remove", id="n1")
    assert status == 200 and not shot(desk).get("notes")
    assert fp.main(["revert", str(desk.alpha), str(res["change"]["n"])]) in (0, None) and shot(desk)["notes"][0]["id"] == "n1"
    put(desk, "remove", id="n1")
    put(desk, "add", **{"for": "prompt", "t": 0, "text": "Cold breath"})
    assert [n["id"] for n in shot(desk)["notes"]] == ["n2"]  # no number is given twice


@pytest.mark.parametrize("op,body", [("add", {"for": "music", "t": 1, "text": "x"}), ("add", {"for": "story", "t": 1, "text": "  "}), ("add", {"for": "story", "t": -1, "text": "x"}),
                                     ("add", {"for": "story", "t": "soon", "text": "x"}), ("set", {"id": "n7", "text": "x"}), ("remove", {"id": "n7"}), ("remove", {"id": "--text"})])
def test_what_is_no_note_is_refused_and_changes_nothing(desk, op, body):  # noqa: F811
    before = desk.ledger()["scenes"]
    status, res = put(desk, op, **body)
    assert 400 <= status < 500 and res["error"] and "Traceback" not in res["error"] and desk.ledger()["scenes"] == before


def test_the_brief_of_a_take_has_the_open_notes_for_its_prompt(desk, capsys):  # noqa: F811
    p = str(desk.alpha)
    for what, t, text in (("prompt", "2", "The door bangs"), ("prompt", "0.5", "Blood on the teeth"), ("story", "1", "He knows her"), ("prompt", "1", "Rain")):
        assert fp.main(["note", p, "sh010", "--for", what, "--t", t, "--text", text]) in (0, None)
    assert fp.main(["note", p, "sh010", "change", "n4", "--done"]) in (0, None)
    assert desk.post("/api/projects/alpha/set", {"op": "job.add", "scene": "s01", "id": "j9", "target": "h3", "shots": ["sh010"], "duration": 3})[0] == 200
    capsys.readouterr()
    assert fp.main(["brief", p, "j9"]) in (0, None)
    said = capsys.readouterr().out
    assert said.index("0.5 s into it: Blood on the teeth") < said.index("2 s into it: The door bangs") and "what the director noted for this prompt" in said
    assert "He knows her" not in said and "Rain" not in said
    assert fp.main(["note", p, "s01", "list", "--for", "story"]) in (0, None)
    assert capsys.readouterr().out.strip() == "sh010 n3 at 1 s into it [story]: He knows her"


@NODE
def test_the_clip_goes_as_far_into_a_shots_stretch_as_the_blockout_into_the_shot(tmp_path):
    shots = [{"id": "a", "from": 0, "to": 2, "clip": [10, 11]}, {"id": "b", "from": 2, "to": 5, "clip": [4, 9]}, {"id": "c", "from": 5, "to": 6, "clip": None}]
    at, names, words = page_code(tmp_path, f"""
      const {{ clipTime, shotAt, asked }} = await import('./js/views/beside.js');
      const S = {json.dumps(shots)};
      out([[0, 0.5, 1.9, 2, 4.5, 5.5].map((t) => clipTime(S, t, 25)), [0, 2, 4.999, 6].map((t) => shotAt(S, t).id), asked('blockout', [{{ shot: 'b', t: 1.5, text: 'further left' }}])]);""")
    # a quarter of a frame in: a cut shows its own first frame. The first shot is longer than its stretch: that holds its last frame
    assert at[:5] == pytest.approx([10.01, 10.51, 10.97, 4.01, 6.51]) and at[5] is None and names == ["a", "b", "b", "c"]
    assert "- b, 1.50 s into it: further left" in words
