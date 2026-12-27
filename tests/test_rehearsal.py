"""The scene rehearsed before it is paid for: what the clock says of its timing (core/pace.py), the page's reading of it (GET rehearsal), and
the H3 runs that rehearse a paid one (core/rehearsals.py, fp job rehearse). No network, no GPU."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
from film_production import fp  # noqa: E402
from film_production.core import cut, names, pace, rehearsals, standing  # noqa: E402
from test_film_desk import desk, ok, pdesk, refused  # noqa: E402,F401


def shot(sid, a, b, **k):
    return {"id": sid, "start_s": a, "end_s": b, "action": "", **k}


def line(lid, at, len_s, text="Say it"):
    return {"id": lid, "at_s": at, "len_s": len_s, "text": text}


def said(*a):
    return [x["words"] for x in pace.reading(*a)]


# ---------------------------------------------------------------- what the clock says
def test_a_scene_whose_words_and_pauses_have_their_time_is_told_nothing():
    assert said([shot("a", 0, 3), shot("b", 3, 5, pause="1 s after the bell", reaction="His hands stop.")], [line("l1", 0.5, 1.5)], 5) == []
    assert said([], [], 0) == []


def test_a_line_that_does_not_fit_and_two_at_once_are_said():
    shots = [shot("a", 0, 1.5), shot("b", 1.5, 6)]
    out = pace.reading(shots, [line("l1", 0.2, 2.5), line("l2", 2, 1.5)], 6)
    assert [(x["line"], x["shot"]) for x in out] == [(None, "a"), ("l1", None)]
    assert "goes on over" not in out[0]["words"] and "over the next shot" in out[0]["words"] and "still being said" in out[1]["words"] and "0.7 s" in out[1]["words"]
    late, = said([shot("a", 0, 3)], [line("l1", 2, 2)], 3)
    assert "needs about 2 s, and 1 s of the scene are left" in late


def test_a_pause_a_reaction_and_the_end_need_their_seconds():
    assert "Its pause needs about 2 s" in said([shot("a", 0, 1.5, pause="2 s, nobody moves"), shot("b", 1.5, 6)], [], 6)[0]
    assert "Its reaction has 0.6 s" in said([shot("a", 0, 0.6, reaction="Her eyes drop."), shot("b", 0.6, 4)], [], 4)[0]
    assert "ends 0.5 s after its last word" in said([shot("a", 0, 4)], [line("l1", 2, 1.5)], 4)[0]
    assert "All 4 shots last about as long" in said([shot(str(i), 2 * i, 2 * i + 2) for i in range(4)], [], 8)[0]


@pytest.mark.parametrize("text, s", [
    ("1.5 s after the door shuts", 1.5), ("after 2 s she stops, for one second", 1), ("at 3 s, 1.5 s long", 1.5), ("None.", 0), ("no pause", 0),
    ("after 2 seconds", pace.PAUSE_S), ("no one moves for 2 s", 2), ("she waits", pace.PAUSE_S), ("", 0)])
def test_a_pause_is_as_long_as_it_says_and_not_as_late(text, s):
    assert pace.pause_s(text) == s


def test_the_rehearsal_has_every_shot_at_its_time_and_a_lines_time_follows_the_shot(pdesk):
    d = pdesk
    at = lambda: d.get("/api/projects/beta/rehearsal?scene=s01")[1]  # noqa: E731
    first = at()
    assert [(s["id"], s["start_s"], s["end_s"]) for s in first["shots"]] == [("s01_sh010", 0, 4), ("s01_sh020", 4, 8)] and first["length_s"] == 8
    assert all(s["played"] is None for s in first["shots"])
    ok(d, {"op": "cast.set", "name": "Ada", "about": "x"})
    n = len(first["lines"])
    ok(d, {"op": "line.add", "scene": "s01", "who": "Ada", "text": "One two three four.", "at": 5})
    mine = next(x for x in at()["lines"] if x["text"] == "One two three four.")
    assert len(at()["lines"]) == n + 1 and mine["placed"] and mine["at_s"] == 5 and mine["len_s"] == pace.line_s(mine["text"]) and mine["sound"] is None
    ok(d, {"op": "shot.set", "scene": "s01", "id": "s01_sh010", "length": 2.5})
    assert at()["length_s"] == 6.5 and next(x for x in at()["lines"] if x["id"] == mine["id"])["at_s"] == 3.5
    ok(d, {"op": "shot.set", "scene": "s01", "id": "s01_sh020", "action": 'Ada turns and says "Not today."'})  # words that stand in a shot alone are heard too
    spare = next(x for x in at()["lines"] if x["text"].startswith("Not today"))
    assert spare["id"] is None and not spare["placed"] and spare["at_s"] >= mine["at_s"] - 1.5 + mine["len_s"]
    assert d.get("/api/projects/beta/rehearsal?scene=s09")[0] == 404


def test_the_whole_film_is_its_scenes_on_one_clock_with_the_song_under_them(pdesk):
    d = pdesk
    ok(d, {"op": "cast.set", "name": "Ada", "about": "x"})
    ok(d, {"op": "scene.copy", "sid": "s01"})
    ok(d, {"op": "scene.add", "sid": "s09", "name": "Nothing planned"})
    L = d.app.load("beta")[0]
    film = L.data["films"][0]
    first, second, bare = [sc["id"] for sc in d.app.scenes_of(L, film)]
    ok(d, {"op": "line.add", "scene": second, "who": "Ada", "text": "One two three four.", "at": 1})
    ok(d, {"op": "line.add", "scene": bare, "who": "Ada", "text": "Nobody hears this yet.", "at": 1})
    song = L.dir / "song.wav"
    song.write_bytes(b"\0" * 64)
    data = json.loads(L.path.read_text("utf-8"))
    data["films"][0].update(song={"path": str(song), "sha1": "x", "label": "The song", "seconds": 60}, target_length_s=30)
    data["films"][0]["cuts"][0]["sounds"] = []
    L.path.write_text(json.dumps(data), "utf-8")
    one = d.get(f"/api/projects/beta/rehearsal?scene={second}&film={film['id']}")[1]
    all_ = d.get(f"/api/projects/beta/rehearsal?film={film['id']}")[1]
    assert [(x["id"], x["start_s"], x["length_s"]) for x in all_["scenes"]] == [(first, 0, 8), (second, 8, 8), (bare, 16, 0)]
    assert all_["scene"] is None and all_["length_s"] == 16 and all_["target_s"] == 30 and one["target_s"] is None
    assert [(s["scene"], s["start_s"], s["end_s"]) for s in all_["shots"]] == [(first, 0, 4), (first, 4, 8), (second, 8, 12), (second, 12, 16)]
    assert next(x["at_s"] for x in all_["lines"] if x["text"].startswith("One two")) == 9 and next(x["at_s"] for x in one["lines"] if x["text"].startswith("One two")) == 1
    assert [(x["kind"], x["at_s"], x["end_s"], x["in_s"]) for x in all_["sounds"]] == [("song", 0, 16, 0)]  # one song, not one a scene
    assert {x["scene"] for k in ("reading", "lines") for x in all_[k]} <= {first, second}  # a scene with no place on the clock says nothing there


# ---------------------------------------------------------------- the H3 runs that rehearse one
def test_a_long_run_is_rehearsed_in_whole_shots():
    five = [("a", 6), ("b", 6), ("c", 6), ("d", 2)]
    assert rehearsals.parts(five, 20, 15) == [(["a", "b"], 12), (["c", "d"], 8)]
    assert rehearsals.parts(five[:2], 12, 15) == [(["a", "b"], 12)] and rehearsals.parts([], 20, 15) == [([], 15)]
    assert rehearsals.parts([("a", 20), ("b", 3)], 23, 15) == [(["a"], 15), (["b"], 3)]


def test_it_is_small_in_the_films_shape_and_sends_what_h3_takes():
    assert rehearsals.size("16:9") == rehearsals.size(None) == rehearsals.size("wide") == (832, 480)
    for shape, ratio in (("9:16", 9 / 16), ("1:1", 1), ("21:9", 21 / 9)):
        w, h = rehearsals.size(shape)
        assert w % 32 == h % 32 == 0 and abs(w / h - ratio) < 0.12 and w * h < 1.2 * 832 * 480
    a, b, c, v = ({"ref": x, "role": r} for x, r in (("r1", "character"), ("r2", "first"), ("r3", "look"), ("r4", "voice")))
    assert rehearsals.sent([a, b, c, v]) == [a, c] and rehearsals.sent([b, v]) == [b] and rehearsals.sent([v]) == []


@pytest.fixture
def paid(pdesk):
    """beta's first scene with a paid run j_paid of both its shots, whose first take is picked."""
    d = pdesk
    ok(d, {"op": "job.add", "scene": "s01", "id": "j_paid", "duration": 8, "shots": ["s01_sh010", "s01_sh020"], "target": "happywan"})
    return d


def scene_of(d):
    L = d.app.load("beta")[0]
    return L, next(sc for sc in L.data["scenes"] if sc["id"] == "s01")


def test_a_run_gets_one_rehearsal_and_keeps_everything_it_carries(paid):
    d = paid
    was, before = scene_of(d)
    shows = {s["id"]: cut.shot_job(was.data, before, s["id"])["id"] for s in before["shots"]}
    ok(d, {"op": "job.rehearse", "scene": "s01", "id": "j_paid"})
    L, sc = scene_of(d)
    jb, = rehearsals.of(sc, "j_paid")
    assert (jb["target"], jb["grade"], jb["shots"], jb["duration_s"], jb["h3"]["width"], jb["takes"]) == ("h3", "draft", ["s01_sh010", "s01_sh020"], 8, 832, [])
    assert {s["id"]: cut.shot_job(L.data, sc, s["id"])["id"] for s in sc["shots"]} == shows           # it carries no shot
    assert jb["id"] in {x["id"] for x in cut.standing(L.data, sc)} and jb["id"] not in {x["id"] for x in cut.stands_on(L.data, sc)}
    assert names.book(L.data)[f"job:{jb['id']}"]["name"] == "Rehearsal of shots 1, 3"
    row = next(j for j in d.get("/api/projects/beta/takes")[1]["jobs"] if j["id"] == jb["id"])
    assert row["rehearses"] == "j_paid" and row["on_ladder"] is False and row["history"] is None
    # again: the same run, brought up to the shots; nothing is added
    ok(d, {"op": "shot.set", "scene": "s01", "id": "s01_sh010", "length": 2})
    ok(d, {"op": "job.set", "scene": "s01", "id": "j_paid", "duration": 6})
    ok(d, {"op": "job.rehearse", "scene": "s01", "id": "j_paid"})
    assert [(x["id"], x["duration_s"]) for x in rehearsals.of(scene_of(d)[1], "j_paid")] == [(jb["id"], 6)]
    assert "rehearsal itself" in refused(d, {"op": "job.rehearse", "scene": "s01", "id": jb["id"]})
    ok(d, {"op": "job.set", "scene": "s01", "id": "j_paid", "target": "h3"})
    assert "costs nothing" in refused(d, {"op": "job.rehearse", "scene": "s01", "id": "j_paid"})


def test_a_rehearsals_take_waits_for_nobody_and_plays_in_the_rehearsal_until_it_is_used(paid):
    d = paid
    ok(d, {"op": "job.rehearse", "scene": "s01", "id": "j_paid"})
    L, sc = scene_of(d)
    jb, = rehearsals.of(sc, "j_paid")
    on = {s["id"]: cut.on_the_cut(L.data, sc, s["id"]) and cut.on_the_cut(L.data, sc, s["id"])[0]["id"] for s in sc["shots"]}
    f = L.dir / "jobs" / jb["id"] / "take_1.mp4"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"\0" * 64)
    assert fp.main(["take", str(L.dir), jb["id"], "add", str(f), "--usd", "0"]) in (0, None)
    L, sc = scene_of(d)
    jb, = rehearsals.of(sc, "j_paid")
    assert cut.to_pick(L.data, sc, jb) == [] and cut.replacing(L.data, sc, jb) == []
    assert {s["id"]: cut.on_the_cut(L.data, sc, s["id"]) and cut.on_the_cut(L.data, sc, s["id"])[0]["id"] for s in sc["shots"]} == on
    book = d.get("/api/projects/beta")[1]["names"]
    assert book[f"take:{jb['id']}/1"]["state"] == "rehearsal" and book[f"job:{jb['id']}"]["state"] == "rehearsal"
    seen = d.get("/api/projects/beta/rehearsal?scene=s01")[1]["shots"]
    assert [(s["played"]["job"], s["played"]["n"], s["played"]["in_s"]) for s in seen] == [(jb["id"], 1, 0), (jb["id"], 1, 4)]
    assert fp.main(["take", str(L.dir), jb["id"], "1", "approve"]) in (0, None)               # used in the film after all
    L, sc = scene_of(d)
    assert rehearsals.of(sc, "j_paid") == [] and cut.on_the_cut(L.data, sc, "s01_sh010")[0]["id"] == jb["id"]


def rehearse(d):
    ok(d, {"op": "job.rehearse", "scene": "s01", "id": "j_paid"})
    return rehearsals.of(scene_of(d)[1], "j_paid")


def test_rehearsing_again_keeps_what_was_made(paid):
    d = paid
    jb, = rehearse(d)
    ok(d, {"op": "job.copy", "scene": "s01", "id": jb["id"]})
    both = [x["id"] for x in rehearsals.of(scene_of(d)[1], "j_paid")]
    assert len(both) == 2 and [x["id"] for x in rehearse(d)] == both                       # another try at the same shots stays
    ok(d, {"op": "job.remove", "scene": "s01", "id": both[1]})
    # a run too long for one take of H3: a part each; the one that is there keeps its shots whichever of them is gone
    ok(d, {"op": "shot.set", "scene": "s01", "id": "s01_sh010", "length": 9})
    ok(d, {"op": "shot.set", "scene": "s01", "id": "s01_sh020", "length": 9})
    ok(d, {"op": "job.set", "scene": "s01", "id": "j_paid", "duration": 18})
    one, two = rehearse(d)
    assert [x["shots"] for x in (one, two)] == [["s01_sh010"], ["s01_sh020"]] and one["id"] == jb["id"]
    ok(d, {"op": "job.remove", "scene": "s01", "id": one["id"]})
    again = {x["shots"][0]: x["id"] for x in rehearse(d)}
    assert again["s01_sh020"] == two["id"] and again["s01_sh010"] not in (one["id"], two["id"])


def test_a_rehearsal_goes_with_its_run_and_one_for_a_paid_model_is_none(paid):
    d = paid
    jb, = rehearse(d)
    out = ok(d, {"op": "scene.copy", "sid": "s01"})
    L = d.app.load("beta")[0]
    new = next(sc for sc in L.data["scenes"] if sc["id"] == out["change"]["item"].split(":")[1])
    ids = {x["id"] for x in new["jobs"]}
    assert [x["rehearses"] in ids for x in new["jobs"] if x.get("rehearses")] == [True]
    out = ok(d, {"op": "job.remove", "scene": "s01", "id": "j_paid"})
    assert not {"j_paid", jb["id"]} & {x["id"] for x in scene_of(d)[1]["jobs"]} and "with 1 rehearsal" in " ".join(out["lines"])
    n = out["change"]["n"]
    ok(d, {"op": "change.revert", "n": n, "seen": d.get(f"/api/projects/beta/activity/preview?n={n}")[1]["seen"]})
    assert rehearsals.of(scene_of(d)[1], "j_paid")[0]["id"] == jb["id"]
    ok(d, {"op": "job.set", "scene": "s01", "id": jb["id"], "target": "happywan"})
    assert rehearsals.of(scene_of(d)[1], "j_paid") == []


def test_the_film_does_not_wait_for_a_rehearsal(paid):
    d = paid
    jb, = rehearse(d)
    L, sc = scene_of(d)
    film = L.data["films"][0]
    quiet = [n.words for n in standing.Things(fp, L).needs(film)]
    for state in ("failed", "going"):
        T = standing.Things(fp, L, live={jb["id"]: (state, "")})
        assert [n.words for n in T.needs(film)] == quiet and T.coming([sc]) == [] and T.job(sc, jb) == state


def test_a_copied_films_rehearsal_is_of_the_copied_run(paid):
    from film_production import forks
    jobs = [{"id": "n1"}, {"id": "n2", "rehearses": "j1"}, {"id": "n3", "rehearses": "gone"}]
    forks.carry_on(jobs, {"j1": "n1", "j2": "n2"})
    assert [j.get("rehearses") for j in jobs] == [None, "n1", "gone"]
