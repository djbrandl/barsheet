"""Takes side by side, also with the pre-vis and the blockout of their scene (views/compare.js, the desk's layouts_of), and a review's facts on the page (facts.js), run in node: E12, E38."""
from __future__ import annotations

import json

import pytest

from test_film_desk import desk, touch  # noqa: F401  (desk is a fixture)
from test_find import NODE, edit_ledger, page_code, run


def job(jid, shots, takes) -> dict:
    video = {"kind": "video", "exists": True, "url": f"/media/{jid}.mp4"}
    return {"id": jid, "shots": shots, "takes": [{"n": i, "verdict": "pending", **t} if t is not None else
            {"n": i, "verdict": "pending", "file": video} for i, t in enumerate(takes, 1)]}


@NODE
def test_the_takes_of_a_shot_are_those_of_every_job_that_covers_it_in_their_order(tmp_path):
    gone = {"file": {"kind": "video", "exists": False, "url": None}}
    failed = {"failed": True, "file": None}
    jobs = [job("j_a", ["s1"], [None, gone, None]), job("j_b", ["s2"], [None]), job("j_c", ["s2", "s1"], [failed, None]),
            job("j_d", [], [None, None])]
    code = """
      const { takesOfShots } = await import('./js/views/compare.js');
      out(DATA.map((j) => takesOfShots(DATA, j).map((x) => x.job.id + '/' + x.take.n)));
    """
    assert page_code(tmp_path, code, jobs) == [["j_a/1", "j_a/3", "j_c/2"], ["j_b/1", "j_c/2"],
                                               ["j_a/1", "j_a/3", "j_b/1", "j_c/2"], ["j_d/1", "j_d/2"]]


@NODE
def test_an_archived_take_is_left_out_unless_it_is_the_one_that_is_open(tmp_path):
    jobs = [job("j_a", ["s1"], [None]), {**job("j_b", ["s1"], [None]), "archived": True}, job("j_c", ["s1"], [None])]
    code = """
      const { takesOfShots } = await import('./js/views/compare.js');
      out(DATA.map((j) => takesOfShots(DATA, j).map((x) => x.job.id)));
    """
    assert page_code(tmp_path, code, jobs) == [["j_a", "j_c"], ["j_a", "j_b", "j_c"], ["j_a", "j_c"]]


@NODE
def test_takes_of_two_jobs_line_up_where_the_shot_they_share_starts(tmp_path):
    a, b = {"shot_at": {"s2": 0}}, {"shot_at": {"s1": 0, "s2": 2, "s3": 10}}
    pairs = [[a, b], [b, a], [a], [a, {"shot_at": {}}], [a, {"shot_at": {"s9": 0}}], [{"n": 1}, a]]
    code = "const { sharedStart } = await import('./js/views/compare.js'); out(DATA.map((x) => sharedStart(x)));"
    assert page_code(tmp_path, code, pairs) == [{"shot": "s2", "at": [0, 2]}, {"shot": "s2", "at": [2, 0]},
                                                {"shot": "s2", "at": [0]}, None, None, None]


@NODE
def test_two_takes_stay_shown_when_the_file_of_one_goes(tmp_path):
    takes = [{"job": {"id": "j"}, "take": {"n": n}} for n in (1, 2, 3)]
    given = [[takes[:2], ["j/2", "j/3"]], [takes[1:], ["j/1", "j/3"]], [takes, ["j/1", "j/3"]], [takes, []],
             [takes[1:], ["j/1"]], [takes[:1], ["j/1", "j/2"]]]
    code = "const { stillShown } = await import('./js/views/compare.js'); out(DATA.map(([l, ids]) => stillShown(l, ids)));"
    assert page_code(tmp_path, code, given) == [["j/1", "j/2"], ["j/2", "j/3"], ["j/1", "j/3"], ["j/2", "j/3"],
                                                ["j/2", "j/3"], ["j/1"]]


@NODE
def test_one_version_stays_shown_beside_a_layout(tmp_path):
    takes, laid = [{"job": {"id": "j"}, "take": {"n": n}} for n in (1, 2)], [{"kind": "previs"}, {"kind": "blockout"}]
    given = [[takes, ["blockout", "j/1"], laid], [takes[1:], ["blockout", "j/1"], laid], [takes, ["previs", "blockout"], laid],
             [takes, ["blockout", "j/1"], []], [takes[:1], ["blockout", "j/1"], laid[:1]]]
    code = "const { stillShown } = await import('./js/views/compare.js'); out(DATA.map((x) => stillShown(...x)));"
    assert page_code(tmp_path, code, given) == [["blockout", "j/1"], ["blockout", "j/2"], ["previs", "blockout", "j/2"], ["j/1", "j/2"], ["previs", "j/1"]]


@NODE
def test_a_page_with_two_videos_opens_when_one_of_them_is_a_version(tmp_path):
    video = {"kind": "video", "exists": True, "url": "/b.mp4"}
    one, two, bare = job("j_a", ["s1"], [None]), job("j_b", ["s2"], [None, None]), job("j_c", ["s3"], [])
    laid = {"s01": [{"kind": "blockout", "v": "v1", "file": video}]}
    given = [[x, {"jobs": [{**x, "scene": "s01"}], "layouts": y}] for x in (one, two, bare) for y in ({}, laid, {"s01": [{"kind": "blockout", "v": "v1", "file": {**video, "exists": False}}]})]
    code = "const { comparable } = await import('./js/views/compare.js'); out(DATA.map(([j, d]) => comparable(d, d.jobs[0])));"
    assert page_code(tmp_path, code, given) == [False, True, False, True, True, True, False, False, False]


@NODE
def test_a_version_opens_beside_the_blockout_and_the_reference_its_take_follows_first(tmp_path):
    lay = lambda kind, url: {"kind": kind, "file": {"kind": "video", "exists": True, "url": url}}  # noqa: E731
    scene, own = [lay("reference", "/scene.webm"), lay("previs", "/p.mp4"), lay("blockout", "/b.mp4")], lay("reference", "/own.mp4")
    given = [[{"scene": "s1"}, scene], [{"scene": "s1", "reference": own}, scene], [{"scene": "s1", "reference": own}, []], [{"scene": "s1"}, scene[:2]], [{"scene": "s1"}, scene[1:]], [{"scene": "s2"}, scene]]
    code = """
      const { layoutsOf, firstBeside } = await import('./js/views/compare.js');
      out(DATA.map(([job, s1]) => { const x = layoutsOf({ layouts: { s1 } }, job); return [x.map((l) => l.file.url), firstBeside(x)]; }));
    """
    assert page_code(tmp_path, code, given) == [
        [["/scene.webm", "/p.mp4", "/b.mp4"], ["reference", "blockout"]], [["/own.mp4", "/p.mp4", "/b.mp4"], ["reference", "blockout"]], [["/own.mp4"], ["reference"]],
        [["/scene.webm", "/p.mp4"], ["reference", "previs"]], [["/p.mp4", "/b.mp4"], ["blockout"]], [[], []]]


@NODE
def test_each_shot_of_a_version_plays_with_its_own_stretch_of_the_blockout(tmp_path):
    laid = [{"id": "a", "from": 0, "to": 2}, {"id": "b", "from": 2, "to": 5}, {"id": "c", "from": 5, "to": 6}]
    code = """
      const { shotsBeside } = await import('./js/views/compare.js');
      const { clipTime, holds } = await import('./js/views/beside.js');
      const rows = shotsBeside({ c: 3, b: 0, x: 4 }, DATA);
      const at = [0, 2.9, 3, 3.5, 4.5];
      out([rows.map((r) => [r.id, r.from, r.clip]), at.map((t) => clipTime(rows, t, 25)), at.map((t) => holds(rows, t, 25)),
        [shotsBeside({}, DATA), shotsBeside(undefined, DATA), shotsBeside({ y: 0 }, DATA), shotsBeside({ a: 0 }, [])],
        [1.9, 2, 7].map((t) => [clipTime(shotsBeside({ a: 0 }, DATA), t, 25), holds(shotsBeside({ a: 0 }, DATA), t, 25)])]);
    """
    rows, at, held, none, longer = page_code(tmp_path, code, laid)
    assert rows == [["b", 0, [2, 5]], ["c", 3, [5, 6]], ["x", 4, None]] and none == [None] * 4
    assert at[:4] == pytest.approx([2.01, 4.91, 5.01, 5.51]) and at[4] is None and held == [False] * 5
    assert [t for t, _ in longer] == pytest.approx([1.91, 1.97, 1.97]) and [x for _, x in longer] == [False, True, True]  # the last frame of the shot, and it stands


@NODE
def test_a_later_answer_kept_as_text_does_not_hide_the_facts_before_it(tmp_path):
    def rep(rid, answer, *states, by="gemini"):
        return {"id": rid, "by": by, "answer": answer, "flags": [{"state": s} for s in states]}
    given = [[rep("R1", "flags", "open"), rep("R2", "text")], [rep("R1", "flags", "addressed"), rep("R2", "none"), rep("R3", None, by="claude")],
             [rep("R1", "flags", "open"), rep("R2", "flags", "open")], [rep("R1", "text")], []]
    code = "const { withFacts } = await import('./js/facts.js'); out(DATA.map((x) => withFacts(x).map((r) => r.id)));"
    assert page_code(tmp_path, code, given) == [["R1"], ["R2"], ["R1", "R2"], [], []]


@NODE
def test_how_an_answer_came_is_said_in_words(tmp_path):
    said = [{"answer": "flags", "left": 1, "verified": True, "flags": [{}, {}]}, {"answer": "flags", "left": 0, "flags": [{}]},
            {"answer": "none", "left": 0, "verified": True}, {"answer": "text", "left": 0, "verified": True},
            {"answer": "text", "left": 2, "verified": True}, {"answer": "text", "left": 0, "verified": False}, {"answer": None}]
    code = """
      const { answerWords, factTime, withoutWords } = await import('./js/facts.js');
      out([DATA.map(answerWords), factTime({ t: 2.1, t_end: 3 }), factTime({ t: 0, t_end: null }), factTime({ t: null }),
           [["the sheet of Ana", "the plate of Hall"], [], undefined, "odd"].map(withoutWords)]);
    """
    words, span, start, none, without = page_code(tmp_path, code, said)
    assert without == ["judged without the sheet of Ana, the plate of Hall", "", "", ""]
    assert words[:3] == ["2 facts, each a flag. 1 line did not fit and stays in the report.", "1 fact, each a flag.",
                         "It lists nothing that departs, differs or is defective."]
    assert all(w.startswith("Kept as text: ") for w in words[3:6]) and "2 lines did not fit" in words[4]
    assert "not verified as having read the file" in words[5] and words[6] == ""
    assert (span, start, none) == ("00:02.10 to 00:03.00", "00:00.00", "")


def test_each_take_says_where_the_shots_in_its_file_start(desk):  # noqa: F811
    p = desk.projects / "alpha"
    for shot, *span in (("sh1", "--range", "2", "4"), ("sh2", "--range", "4", "6"), ("sh3", "--range", "6", "8")):
        run("shot", p, "s01", "add", shot, *span)
    run("job", p, "s01", "add", "j_two", "--shots", "sh2,sh1,sh3", "--duration", "4", "--grade", "draft")
    run("take", p, "j_two", "add", touch(p / "jobs/j_two/take_1.mp4", b"one"))
    starts = lambda: [t["shot_at"] for j in desk.get("/api/projects/alpha/takes")[1]["jobs"] if j["id"] == "j_two" for t in j["takes"]]  # noqa: E731
    assert starts() == [{"sh1": 0, "sh2": 2, "sh3": 4}]
    run("job", p, "s01", "set", "j_two", "--shots", "sh3,sh2")  # the shots change: the first take still holds the three
    run("take", p, "j_two", "add", touch(p / "jobs/j_two/take_2.mp4", b"two"))
    assert starts() == [{"sh1": 0, "sh2": 2, "sh3": 4}, {"sh2": 0, "sh3": 2}]
    edit_ledger(p, lambda d: d["scenes"][0]["shots"][-1].update(range_s=None))  # an older shot
    assert starts() == [{"sh1": 0, "sh2": 2, "sh3": 4}, {}]  # where its shots start is not known: it is not lined up


def test_a_take_has_the_pre_vis_and_the_blockout_of_its_scene_with_their_shots(desk):  # noqa: F811
    p = desk.projects / "alpha"
    laid = lambda: desk.get("/api/projects/alpha/takes")[1]["layouts"].get("s01")  # noqa: E731
    for shot, *span in (("sh1", "--range", "0", "2"), ("sh2", "--range", "2", "4")):
        run("shot", p, "s01", "add", shot, *span)
    ids = [s["id"] for s in json.loads((p / "production.json").read_text(encoding="utf-8"))["scenes"][0]["shots"]][-2:]
    run("job", p, "s01", "add", "j_two", "--shots", "sh1,sh2", "--duration", "4", "--grade", "draft")
    touch(p / "previs/s01/v007/animatic_v001.mp4", b"clay")
    touch(p / "previs/s01/v007/animatic_env_v001.mp4", b"no one in it")
    run("art", p, "s01", "previs", "add", p / "previs/s01/v007")
    run("art", p, "s01", "blockout", "add", touch(p / "blockout/s01/guide_v007.mp4", b"blocks"))
    kinds = [(x["kind"], x["file"]["name"], x["by"], [(s["from"], s["to"]) for s in x["shots"] if s["id"] in ids]) for x in laid()]
    assert kinds == [("previs", "animatic_v001.mp4", "storyboard", [(0, 2), (2, 4)]), ("blockout", "guide_v007.mp4", "storyboard", [(0, 2), (2, 4)])]  # no list of its own: the storyboard's times
    touch(p / "previs/s01/v007/shots.json", json.dumps({"fps": 24, "shots": [{"id": "sh1", "start_s": 0, "end_s": 1.5}, {"id": "gone", "start_s": 1.5, "end_s": 2}]}).encode())
    touch(p / "blockout/s01/cutlist_v007.json", json.dumps({"fps": 25, "shots": [{"id": ids[0], "frames": [1, 50]}, {"id": ids[1], "frames": [51, 125]}]}).encode())
    previs, blockout = laid()
    assert (previs["by"], previs["fps"], previs["shots"]) == ("own", 24, [{"id": ids[0], "from": 0, "to": 1.5}])  # a shot the scene has no longer is left out
    assert (blockout["by"], blockout["fps"], blockout["shots"]) == ("own", 25, [{"id": ids[0], "from": 0, "to": 2}, {"id": ids[1], "from": 2, "to": 5}])
    touch(p / "previs/s01/v007/shots.json", b"[not this")
    assert laid()[0]["by"] == "storyboard"
    (p / "blockout/s01/guide_v007.mp4").unlink()
    assert [x["kind"] for x in laid()] == ["previs"]
