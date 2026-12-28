"""Takes side by side (views/compare.js) and a review's facts on the page (facts.js), run in node: E12, E38."""
from __future__ import annotations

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
