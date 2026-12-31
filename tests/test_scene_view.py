"""The scene view (desk/static/js/sceneview.js) and the place it stands on (place.js): one scene, one clock, kept from
step to step."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parents[1] / "scripts/film_production/desk/static/js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node runs the page's own code; it is not on this machine")

SHOTS = [{"id": f"s01_sh0{n}0", "short": f"sh0{n}0", "beats": b, "range_s": r}
         for n, b, r in ((1, [1, 2], [0, 4]), (2, [3], [4, 6]), (3, [3], [6, 8]), (4, [5], [9, 12]))]
SCENE = {"id": "s01", "name": "One", "planned_s": 14, "beats": [{"n": n, "text": f"beat {n}"} for n in range(1, 6)], "shots": SHOTS}


def job(jid, *shots, on=True, replaces=None, **k):
    return {"id": jid, "scene": "s01", "shots": [f"s01_{s}" for s in shots], "on_ladder": on, "replaces": replaces, "takes": [], **k}


def js(code: str, **data):
    head = "".join(f"const {k} = {json.dumps(v)};\n" for k, v in data.items())
    src = (f"const V = await import({json.dumps((JS / 'sceneview.js').as_uri())});\nconst P = await import({json.dumps((JS / 'place.js').as_uri())});\n"
           f"{head}const out = (x) => console.log(JSON.stringify(x));\n{code}")
    done = subprocess.run(["node", "--input-type=module", "-e", src], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def laid(jobs, scene=SCENE, **opts):
    return js("out(V.layScene(scene, jobs, opts));", scene=scene, jobs=jobs, opts=opts)


def test_beats_stand_where_their_shots_do():
    got = laid([])
    assert [(x["beat"]["n"], x["a"], x["b"]) for x in got["beats"]] == [(1, 0, 2), (2, 2, 4), (3, 4, 8), (5, 9, 12)]
    assert [b["n"] for b in got["loose"]] == [4]
    assert got["gaps"] == [{"a": 8, "b": 9}, {"a": 12, "b": 14}] and got["length"] == 14


def test_a_scene_with_beats_only_and_one_with_nothing():
    got = laid([], {**SCENE, "shots": [], "planned_s": 10})
    assert [(x["a"], x["b"]) for x in got["beats"]] == [(0, 2), (2, 4), (4, 6), (6, 8), (8, 10)] and got["loose"] == []
    assert got["gaps"] == [{"a": 0, "b": 10}]
    bare = laid([], {"id": "s02", "beats": [], "shots": [], "planned_s": None})
    assert bare["length"] == 1 and bare["beats"] == bare["shots"] == bare["holes"] == []


def test_shots_with_no_times_stand_one_after_another():
    shots = [{**s, "range_s": None, "dur_s": d} for s, d in zip(SHOTS, (3, None, None, 5))]
    got = laid([], {**SCENE, "shots": shots, "planned_s": 12})
    assert [(x["a"], x["b"]) for x in got["shots"]] == [(0, 3), (3, 5), (5, 7), (7, 12)]


def test_runs_stand_over_their_shots_and_what_none_makes_is_a_hole():
    got = laid([job("j1", "sh010", "sh020"), job("j2", "sh010")])
    assert [[(x["job"]["id"], x["a"], x["b"]) for x in lane] for lane in got["lanes"]] == [[("j1", 4, 6), ("j2", 0, 4)]]  # the newer one has sh010
    assert [([s["short"] for s in x["shots"]], x["a"], x["b"]) for x in got["holes"]] == [(["sh030", "sh040"], 6, 12)]


def test_a_replacement_stands_under_and_the_earlier_ones_only_when_asked():
    jobs = [job("j1", "sh010", "sh020"), job("old", "sh010", on=False), job("j3", "sh010", replaces="takes over j1")]
    got = laid(jobs)
    assert [[x["job"]["id"] for x in lane] for lane in got["lanes"]] == [["j1"], ["j3"]] and got["earlier"] == 1
    assert [[x["job"]["id"] for x in lane] for lane in laid(jobs, earlier=True)["lanes"]] == [["j1"], ["j3"], ["old"]]


def test_every_run_is_on_the_view_whatever_its_shots():
    jobs = [job("a", "sh010"), job("b", "sh010"), job("none"), job("gone", "sh990", duration_s=3)]
    names = {x["job"]["id"] for lane in laid(jobs)["lanes"] for x in lane}
    assert names == {"a", "b", "none", "gone"}
    split = laid([job("j1", "sh010", "sh030"), job("j2", "sh020")])["lanes"][0]
    assert [(x["job"]["id"], x["first"]) for x in split] == [("j1", True), ("j1", False), ("j2", True)]  # its takes stand once


def test_what_is_chosen_is_lit_through_every_row():
    jobs = [job("j1", "sh010", "sh020")]
    got = js("const l = (at) => { const x = V.litBy(at, scene, jobs); return [[...x.shots], [...x.beats], [...x.jobs]]; };"
             "out([l({ shot: 's01_sh010', job: 'j1' }), l({ job: 'j1' }), l({})]);", scene=SCENE, jobs=jobs)
    assert got == [[["s01_sh010"], [1, 2], ["j1"]], [["s01_sh010", "s01_sh020"], [1, 2, 3], ["j1"]], [[], [], []]]


ROWS = [{"id": "s01", "jobs": [job("j1", "sh010", "sh020")]}, {"id": "s01_b", "jobs": []}, {"id": "s02", "jobs": []}]


def test_the_place_is_kept_from_step_to_step():
    got = js("""
      const none = { scene: null, shot: null, job: null };
      const at = (step, params, was) => P.placeOf(step, params, rows, was || none);
      const chosen = { scene: 's01', shot: 's01_sh020', job: 'j1' };
      out({
        job: at('shoot', ['j1']), kept: at('shoot', ['j1', '2'], chosen), other: at('shoot', ['j1'], { ...chosen, shot: 's02_sh010' }),
        shot: at('shoot', ['shot:s01_sh010']), uncovered: at('shoot', ['shot:s01_b_sh010']), scene: at('shoot', ['scene:s02'], chosen),
        board: at('storyboard', ['s01'], chosen), dialog: at('storyboard', ['s01', 's01_sh010'], chosen), away: at('cut', ['s02'], chosen),
        unknown: [at('shoot', []), at('shoot', ['nope']), at('shoot', ['test:x', '1']), at('script', ['v2'])],
        compare: at('shoot', ['compare:j1']),
        items: [chosen, { scene: 's01', shot: 's01_sh090', job: null }, { scene: 's02', shot: null, job: null }, none].map((x) => ['storyboard', 'shoot', 'cut', 'script'].map((s) => P.itemAt(s, x))),
      });""", rows=ROWS)
    assert got["job"] == got["other"] == got["compare"] == {"scene": "s01", "shot": None, "job": "j1"}
    assert got["kept"] == {"scene": "s01", "shot": "s01_sh020", "job": "j1"}
    assert got["board"] == {"scene": "s01", "shot": None, "job": "j1"}  # the scene alone is named: no shot of it is chosen
    assert got["shot"] == {"scene": "s01", "shot": "s01_sh010", "job": "j1"} and got["dialog"]["shot"] == "s01_sh010"
    assert got["uncovered"] == {"scene": "s01_b", "shot": "s01_b_sh010", "job": None}
    assert got["scene"] == got["away"] == {"scene": "s02", "shot": None, "job": None} and got["unknown"] == [None] * 4
    assert got["items"] == [["s01", "j1", "s01", None], ["s01", "shot:s01_sh090", "s01", None],
                            ["s02", "scene:s02", "s02", None], [None] * 4]


def test_the_shot_that_is_chosen_stays_on_every_page_of_its_scene_and_the_take_goes_with_it():
    rows = [{"id": "s01", "jobs": [job("j1", "sh010", "sh020"), job("j2", "sh030"), job("old", "sh030", on=False)]}, {"id": "s02", "jobs": []}]
    got = js("""
      const go = (...pages) => { let was = { scene: 's01', shot: null, job: 'j1' }; for (const [step, ...params] of pages) was = P.placeOf(step, params, rows, was) || was; return was; };
      const shot = ['storyboard', 's01', 's01_sh030'];
      out({
        take: go(shot), blockout: go(shot, ['blockout', 's01']), beside: go(shot, ['blockout', 's01', 'beside']), cut: go(shot, ['cut', 's01']),
        round: ['storyboard', 'shoot'].map((s) => P.itemAt(s, go(shot, ['blockout', 's01'], ['cut', 's01']))),
        another: go(shot, ['blockout', 's02']), scene: go(shot, ['storyboard', 's01']), own: go(['shoot', 'old'], ['storyboard', 's01', 's01_sh030']),
        there: P.onShot(rows, 's01_sh020', { scene: 's01', shot: 's01_sh030', job: 'j2' }), nowhere: P.onShot(rows, 'x9', {}),
      });""", rows=rows)
    at = {"scene": "s01", "shot": "s01_sh030", "job": "j2"}  # not the take that was open before the shot was chosen
    assert got["take"] == got["blockout"] == got["beside"] == got["cut"] == at and got["round"] == ["s01", "j2"]
    assert got["another"] == {"scene": "s02", "shot": None, "job": None} and got["scene"]["shot"] is None
    assert got["own"]["job"] == "old"  # an earlier take that films the shot, and is the one open, stays open
    assert got["there"] == {"scene": "s01", "shot": "s01_sh020", "job": "j1"} and got["nowhere"] is None


def test_a_place_is_of_one_film():
    assert js("P.stand('w', 'f01', { scene: 's01' }); out([P.placeIn('w', 'f01'), P.placeIn('w', 'f02'), P.placeHref('w', 'f01', 'shoot')]);") == [
        {"scene": "s01", "shot": None, "job": None}, {"scene": None, "shot": None, "job": None}, "#/p/w/f/f01/shoot/scene%3As01"]
