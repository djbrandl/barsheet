"""Continuity (continuity.py, fp continuity): what a scene says of its time of day, wardrobe, props and injuries, which two
scenes contradict each other, who may say that a change is meant, and the desk's view and op."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_film_desk import ok, pdesk, put, refused as op_refused  # noqa: E402,F401
from test_fp_mcp import call, refused, world  # noqa: E402,F401
from test_targets import fp, load, save  # noqa: E402

ct = fp.continuity


@pytest.fixture
def w(tmp_path, monkeypatch, capsys):
    """Three scenes of one film with Mara and Finn in the cast; w(cmd, ...) runs a command: (exit code, what it said)."""
    monkeypatch.delenv(fp.PANEL_MARK, raising=False)
    p = tmp_path / "w"

    def run(cmd, *argv, turn=False):
        capsys.readouterr()
        with monkeypatch.context() as m:
            if turn:
                m.setenv(fp.PANEL_MARK, "1")
            code = fp.main([cmd, str(p), *argv]) or 0
        got = capsys.readouterr()
        return code, got.out + got.err
    run.p = p
    run("init", "--title", "W")
    for sid, name in (("s01", "Pier"), ("s02", "Hall"), ("s03", "Roof")):
        run("scene", "add", sid, "--name", name)
    for who in ("Mara", "Finn"):
        run("cast", "add", who, "--about", "x")
    return run


def say(w, sid, *argv, **kw):
    code, said = w("continuity", "set", sid, *argv, **kw)
    assert code == 0, said
    return said


def clashes(w):
    return [x["text"] for x in fp.affected(fp.Ledger(str(w.p)).load()) if x["kind"] == "continuity"]


def test_each_scene_holds_them_and_a_contradiction_names_both_scenes(w):
    say(w, "s01", "--time", "dusk", "--cast", "Mara", "--wardrobe", "grey dress", "--props", "lamp, key", "--injuries", "cut left hand")
    assert "notice:" not in say(w, "s02", "--cast", "Mara", "--wardrobe", "Grey  dress.", "--props", "Key, lamp")
    said = say(w, "s03", "--cast", "Mara", "--wardrobe", "red coat", "--injuries", "cut right hand")
    assert said.count("notice:") == 2
    got = clashes(w)
    assert len(got) == 2 and all("s03 (Roof)" in x for x in got)
    assert '"red coat"' in got[0] and '"Grey dress." in s02 (Hall)' in got[0]  # against the last scene that says it
    assert '"cut left hand" in s01 (Pier)' in got[1]  # s02 says nothing of it
    items = {x["item"] for x in fp.affected(fp.Ledger(str(w.p)).load()) if x["kind"] == "continuity"}
    assert items == {"scene:s03"}
    listed = json.loads(w("continuity", "list", "--json")[1])
    assert [len(x["contradictions"]) for x in listed] == [0, 0, 2] and listed[0]["time"] == "dusk"
    assert "contradictions: 2" in w("continuity", "list", "--film", "f01")[1]


def test_a_reason_settles_it_and_goes_with_the_value_it_was_for(w):
    say(w, "s01", "--cast", "Mara", "--wardrobe", "grey dress")
    say(w, "s02", "--cast", "Mara", "--wardrobe", "red coat", "--wardrobe-why", "she takes the coat from the hook")
    assert clashes(w) == []
    say(w, "s03", "--cast", "Mara", "--wardrobe", "grey dress")  # the coat is what it is held against now
    assert len(clashes(w)) == 1
    say(w, "s02", "--cast", "Mara", "--wardrobe", "blue coat")  # another value: the old reason is gone
    assert any("blue coat" in x and "s01" in x for x in clashes(w))
    say(w, "s02", "--cast", "Mara", "--wardrobe", "")
    assert "cast" not in load(w.p)["scenes"][1].get("continuity", {}) and clashes(w) == []


@pytest.mark.parametrize("was, now_, agrees", [
    ("dawn", "night", True), ("dusk", "dusk", True), ("night", "dawn", False), ("evening", "dusk", False), ("dusk", "evening", True)])
def test_the_day_runs_forward(w, was, now_, agrees):
    say(w, "s01", "--time", was)
    say(w, "s03", "--time", now_)
    assert (clashes(w) == []) is agrees
    say(w, "s03", "--time-why", "the next day")
    assert clashes(w) == []


def test_scene_order_and_films_decide_what_is_before(w):
    say(w, "s01", "--time", "night")
    say(w, "s02", "--time", "dawn")
    w("scene", "set", "s02", "--order", "0")
    assert clashes(w) == []
    w("scene", "set", "s02", "--order", "5")
    assert len(clashes(w)) == 1
    w("film", "add", "--title", "Two")
    w("scene", "set", "s02", "--film", "f02")
    assert clashes(w) == []  # scenes of two films are not held against each other


@pytest.mark.parametrize("argv, says", [
    (("set",), "Name the scene"), (("set", "s01"), "Nothing to change"), (("set", "s09", "--time", "dusk"), "unknown scene"),
    (("set", "s01", "--time", "teatime"), "The time of day is one of"), (("set", "s01", "--wardrobe", "x"), "name who"),
    (("set", "s01", "--cast", "Mara"), "Say what Mara wears"), (("set", "s01", "--cast", "Zed", "--props", "x"), "Zed is not in the project"),
    (("set", "s01", "--cast", "Mara", "--props", "x" * 201), "keep it under 200"),
    (("set", "s01", "--cast", "Mara", "--props-why", "x"), "says nothing of the props yet"),
    (("set", "s01", "--time-why", "x"), "says nothing of the time yet"), (("list", "s01"), "takes only a film"), (("list", "--film", "f9"), "no film f9")])
def test_refusals_change_nothing(w, argv, says):
    before = (w.p / "production.json").read_bytes()
    code, said = w("continuity", *argv)
    assert code == 1 and says in said and "Traceback" not in said, said
    assert (w.p / "production.json").read_bytes() == before


def test_a_turn_fills_in_and_does_not_settle(w, world):
    say(w, "s01", "--cast", "Mara", "--wardrobe", "grey dress", turn=True)
    say(w, "s02", "--cast", "Mara", "--wardrobe", "red coat", turn=True)
    code, said = w("continuity", "set", "s02", "--cast", "Mara", "--wardrobe-why", "a coat", turn=True)
    assert code == 3 and "the director's to do on the desk" in said and len(clashes(w)) == 1
    cfg, _, alpha, _, _ = world
    fp.main(["cast", str(alpha), "add", "Mara", "--about", "x"])
    sid = load(alpha)["scenes"][0]["id"]
    text, err = call(cfg, "fp", ["continuity", "alpha", "set", sid, "--cast", "Mara", "--props", "lamp"])
    assert not err, text
    assert "ruling that a change" in refused(cfg, "fp", ["continuity", "alpha", "set", sid, "--cast", "Mara", "--props-why", "x"])


def test_the_cast_member_it_names_stays_and_a_revert_is_held_to_it(w):
    say(w, "s01", "--cast", "Mara", "--props", "lamp")
    code, said = w("cast", "remove", "Mara")
    assert code == 1 and "the continuity of s01" in said
    say(w, "s01", "--cast", "Mara", "--props", "")
    n = load(w.p)["log"][-1]["n"]
    assert w("cast", "remove", "Mara")[0] == 0
    code, said = w("revert", str(n))
    assert code == 1 and "Mara" in said
    say(w, "s01", "--cast", "Finn", "--props", "oar")
    assert w("revert", str(load(w.p)["log"][-1]["n"]))[0] == 0
    assert "continuity" not in load(w.p)["scenes"][0]


def test_hand_edited_values_break_nothing(w):
    for odd in (None, "x", [], {"time": 4, "cast": ["Mara"]}, {"time": "teatime", "cast": {"Mara": "x", "Gone": {"props": ["a"], "wardrobe": "hat"}}}):
        led = load(w.p)
        led["scenes"][0]["continuity"] = odd
        led["scenes"][1]["continuity"] = {"time": "noon"}
        save(w.p, led)
        for cmd in (("continuity", "list"), ("status",), ("affected",), ("continuity", "set", "s01", "--cast", "Finn", "--props", "oar")):
            code, said = w(*cmd)
            assert code == 0, (odd, said)


def test_a_variant_takes_it_along(w):
    say(w, "s01", "--time", "dusk")
    w("film", "fork", "f01")
    assert [s.get("continuity") for s in load(w.p)["scenes"]] == [{"time": "dusk"}, None, None] * 2


def test_the_desk_shows_the_contradiction_and_takes_the_reason(pdesk, monkeypatch):
    d = pdesk
    ok(d, {"op": "scene.add", "sid": "s91", "name": "Later", "order": 90, "film": "f01"})
    ok(d, {"op": "scene.add", "sid": "s92", "name": "Last", "order": 91, "film": "f01"})
    ok(d, {"op": "cast.set", "name": "Mara", "about": "x"})
    ok(d, {"op": "continuity.set", "sid": "s91", "time": "night", "cast": "Mara", "wardrobe": "grey dress"})
    res = ok(d, {"op": "continuity.set", "sid": "s92", "time": "dawn", "cast": "Mara", "wardrobe": "red coat"})
    assert res["change"]["item"] == "scene:s92" and [x["kind"] for x in res["affected"]].count("continuity") == 2

    def view():
        scenes = d.get("/api/projects/beta/storyboard?film=f01")[1]["scenes"]
        return next(s for s in scenes if s["id"] == "s92")["continuity"]
    c = view()
    assert {x["key"] for x in c["clashes"]} == {"time", "Mara/wardrobe"}
    assert c["before"]["scene"] == "s91" and c["cast"][0]["before"]["wardrobe"]["value"] == "grey dress"
    L, base = d.app.load("beta")
    said = "\n".join(d.app.item_scene(L, "beta", base, "s92")[1])
    assert "time of day" in said and "contradiction: " in said
    ok(d, {"op": "continuity.set", "sid": "s92", "time_why": "the next day"})
    assert {x["key"] for x in view()["clashes"]} == {"Mara/wardrobe"}
    assert "is not in the project" in op_refused(d, {"op": "continuity.set", "sid": "s92", "cast": "Nobody", "props": "x"})

    def busy():
        raise type(d.app).__init__.__globals__["HttpError"](409, "A turn is running.")
    monkeypatch.setattr(d.app, "refuse_during_turn", busy)
    assert put(d, {"op": "continuity.set", "sid": "s92", "cast": "Mara", "wardrobe_why": "x"})[0] == 409
    ok(d, {"op": "continuity.set", "sid": "s92", "cast": "Mara", "props": "lamp"})
