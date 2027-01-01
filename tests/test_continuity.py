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
from test_targets import fp, load, save, targets  # noqa: E402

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
    assert "clashes: 2" in w("continuity", "list", "--film", "f01")[1]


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
    ("dawn", "night", True), ("dusk", "dusk", True), ("night", "dawn", True), ("night", "morning", True), ("night", "noon", False),
    ("evening", "dusk", False), ("evening", "morning", False), ("dusk", "evening", True)])
def test_the_day_runs_forward(w, was, now_, agrees):
    say(w, "s01", "--time", was)
    say(w, "s03", "--time", now_)
    assert (clashes(w) == []) is agrees
    say(w, "s03", "--time-why", "the next day")
    assert clashes(w) == []


def test_a_new_day_is_said_by_the_scene_and_no_contradiction(w):
    say(w, "s01", "--time", "dusk", turn=True)
    assert "notice:" in say(w, "s02", "--time", "morning", turn=True)
    assert "notice:" not in say(w, "s02", "--new-day", "on", turn=True)  # what a script says: a turn may fill it in
    say(w, "s03", "--time", "dawn")  # back within the new day
    assert len(clashes(w)) == 1 and "s02 (Hall)" in clashes(w)[0]
    say(w, "s02", "--time", "")  # a day that names no hour is another day all the same
    assert load(w.p)["scenes"][1]["continuity"] == {"new_day": True} and clashes(w) == []
    assert "no time of day, a new day" in w("continuity", "list")[1]
    say(w, "s02", "--new-day", "off")
    assert "continuity" not in load(w.p)["scenes"][1] and len(clashes(w)) == 1


def test_props_nobody_carries_are_the_scenes_and_held_against_the_same_place(w):
    for name in ("Quay", "Loft"):
        w("location", "add", name, "--about", "x")
    for sid, where in (("s01", "Quay"), ("s02", "Loft"), ("s03", "Quay")):
        w("shot", sid, "add", f"{sid}_sh010", "--range", "0", "5", "--location", where)
        say(w, sid, "--scene-props", {"s01": "lamp, rope", "s02": "a bed", "s03": "Rope, lamp"}[sid])
    assert clashes(w) == []  # another place holds other things
    said = say(w, "s03", "--scene-props", "rope", turn=True)
    assert 'The props nobody carries are "rope" in s03 (Roof) and "lamp, rope" in s01 (Pier) before it, in the same place' in said
    assert w("continuity", "set", "s03", "--scene-props-why", "x", turn=True)[0] == 3
    say(w, "s03", "--scene-props-why", "the lamp fell in")
    assert clashes(w) == [] and "props nobody carries: rope (changes here: the lamp fell in)" in w("continuity", "list")[1]


def test_the_same_words_in_another_order_keep_the_reason(w):
    say(w, "s01", "--cast", "Mara", "--wardrobe", "grey dress")
    say(w, "s02", "--cast", "Mara", "--wardrobe", "red coat, boots", "--wardrobe-why", "from the hook")
    say(w, "s02", "--cast", "Mara", "--wardrobe", "Boots, red  coat.", turn=True)
    assert load(w.p)["scenes"][1]["continuity"]["cast"]["Mara"] == {"wardrobe": "Boots, red coat.", "wardrobe_why": "from the hook"}
    say(w, "s02", "--cast", "Mara", "--wardrobe", "red coat", turn=True)
    assert len(clashes(w)) == 1


def test_scene_order_and_films_decide_what_is_before(w):
    say(w, "s01", "--time", "dusk")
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
    (("set", "s01", "--time", "teatime"), "The time of day is one of"), (("set", "s01", "--wardrobe", "x"), "name who"), (("set", "s01", "--props", "x"), "is the scene's"),
    (("set", "s01", "--scene-props-why", "x"), "says nothing of the scene props yet"), (("list", "--new-day", "on"), "takes only a film"),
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
    for odd in (None, "x", [], {"time": 4, "cast": ["Mara"], "new_day": "x", "scene_props": ["a"]}, {"time": "teatime", "cast": {"Mara": "x", "Gone": {"props": ["a"], "wardrobe": "hat"}}}):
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


def test_the_desk_shows_the_contradiction_and_takes_the_reason(pdesk):
    d = pdesk
    ok(d, {"op": "scene.add", "sid": "s91", "name": "Later", "order": 90, "film": "f01"})
    ok(d, {"op": "scene.add", "sid": "s92", "name": "Last", "order": 91, "film": "f01"})
    ok(d, {"op": "cast.set", "name": "Mara", "about": "x"})
    ok(d, {"op": "continuity.set", "sid": "s91", "time": "evening", "cast": "Mara", "wardrobe": "grey dress"})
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
    assert "time of day" in said and "clash: " in said
    ok(d, {"op": "continuity.set", "sid": "s92", "time_why": "the next day"})
    assert {x["key"] for x in view()["clashes"]} == {"Mara/wardrobe"}
    assert "is not in the project" in op_refused(d, {"op": "continuity.set", "sid": "s92", "cast": "Nobody", "props": "x"})

    ok(d, {"op": "continuity.set", "sid": "s92", "cast": "Mara", "props": "lamp"})


def test_the_desk_adds_who_no_shot_names_and_says_it_beside_the_prompt(pdesk):
    d = pdesk
    ok(d, {"op": "cast.set", "name": "Mara", "about": "x"})
    sid = next(s for s in d.app.load("beta")[0].data["scenes"] if s["jobs"])["id"]

    def views():
        sc = next(s for s in d.get("/api/projects/beta/storyboard")[1]["scenes"] if s["id"] == sid)
        return sc["continuity"], [j["continuity"] for j in d.get("/api/projects/beta/takes")[1]["jobs"] if j["scene"] == sid]
    c, jobs = views()
    assert "Mara" in [e["name"] for e in c["others"]] and "Mara" not in [e["name"] for e in c["cast"]]
    assert jobs and not any(jobs)
    ok(d, {"op": "continuity.set", "sid": sid, "cast": "Mara", "wardrobe": "grey dress", "props": "lamp"})
    ok(d, {"op": "continuity.set", "sid": sid, "time": "dawn", "new_day": True, "scene_props": "a rope"})
    c, jobs = views()
    assert "Mara" in [e["name"] for e in c["cast"]] and "Mara" not in [e["name"] for e in c["others"]]
    assert c["new_day"] is True and c["scene_props"] == "a rope"
    assert jobs[0] == [{"who": None, "text": "dawn, a new day", "clash": False},
                       {"who": None, "text": "carried by nobody: a rope", "clash": False},
                       {"who": "Mara", "text": "wardrobe: grey dress; props: lamp", "clash": False}]


def test_injuries_stay_on_until_a_scene_says_others_or_none(w):
    say(w, "s01", "--cast", "Mara", "--injuries", "split lip, blood on the chin")
    say(w, "s03", "--cast", "Mara", "--injuries", "None.", "--injuries-why", "she is healed")
    got = ct.hurt(load(w.p)["scenes"])
    assert {sid: {who: (x["value"], x["scene"]) for who, x in one.items()} for sid, one in got.items()} == {
        "s01": {"Mara": ("split lip, blood on the chin", "s01")}, "s02": {"Mara": ("split lip, blood on the chin", "s01")}, "s03": {}}


@pytest.mark.parametrize("text, left", [
    ("Her lip is split and her chin bloody.", []),
    ("Her lips are pressed shut.", ["split lip", "blood on the chin"]),
    ("Blood runs over her chin.", ["split lip"])])
def test_an_injury_is_spoken_of_when_most_of_its_words_are_there(text, left):
    assert ct.unsaid("split lip, blood on the chin", text) == left


def test_a_prompt_that_drops_an_injury_of_an_earlier_scene_is_told_and_the_brief_has_it(w):
    say(w, "s01", "--cast", "Mara", "--injuries", "split lip")
    data = load(w.p)
    data["scenes"][1]["shots"] = [{"id": "sh010", "range_s": [0, 5], "cast": ["Mara"]}]
    save(w.p, data)
    assert w("job", "s02", "add", "j1", "--shots", "sh010", "--target", "happywan", "--duration", "5")[0] == 0
    assert "Injuries still on them, from Pier: split lip" in w("brief", "j1")[1]

    def told(words):
        L = fp.Ledger(str(w.p)).load()
        check = targets.prompt_check(L, L.data["scenes"][1]["jobs"][0], None, words)
        return [n for n in targets.prompt_notices(check) if "Injuries hold" in n]
    assert len(told("0-5s: Mara walks in.")) == 1 and "split lip (since Pier)" in told("0-5s: Mara walks in.")[0]
    assert told("0-5s: Mara walks in, her lip split.") == []
    say(w, "s02", "--cast", "Mara", "--injuries", "none", "--injuries-why", "a week later")
    assert told("0-5s: Mara walks in.") == []
    brief = w("brief", "j1")[1]  # it says what she came in with, and why it ends
    assert "Injuries they come in with, from Pier: split lip" in brief and "change in this scene: a week later" in brief


def test_the_direction_of_a_scene_is_in_the_brief_and_missed_in_a_prompt_of_any_model(w):
    data = load(w.p)
    data["scenes"][0]["shots"] = [{"id": f"s01_sh0{n}0", "range_s": [a, a + 3], "cast": ["Mara"]} for n, a in ((1, 0), (2, 3))]
    save(w.p, data)
    assert w("scene", "set", "s01", "--light", "grey dawn", "--sound", "gulls", "--details", "Mara is on the left; only Finn speaks")[0] == 0
    assert w("shot", "s01", "set", "s01_sh010", "--windup", "she hauls her fist far behind her and holds", "--impact",
             "one drawing in ink black and red", "--details", "it is her bare left fist")[0] == 0
    for jid, target in (("j1", "happywan"), ("j2", "h3")):
        assert w("job", "s01", "add", jid, "--shots", "s01_sh010,s01_sh020", "--target", target, "--duration", "6")[0] == 0
        brief = w("brief", jid)[1]
        assert all(x in brief for x in ("grey dawn", "gulls", "only Finn speaks", "far behind her", "ink black and red", "bare left fist", "each wind-up and each impact"))

    def told(jid, words):
        L = fp.Ledger(str(w.p)).load()
        check = targets.prompt_check(L, next(j for j in L.data["scenes"][0]["jobs"] if j["id"] == jid), None, words)
        return [h["says"] for r in check["rows"] if r["id"] == "directed" for h in r["hits"]]
    sides = " Mara is on the left. Only Finn speaks."
    hit = "Mara hauls her bare left fist far behind her and holds, then one drawing in ink black and red."
    wan = "0-3s: {}\n3-6s: Hard cut to {}\n\nRules:" + sides
    assert told("j1", wan.format(hit, "the sea.")) == []
    left = told("j1", wan.format("Mara waits.", hit))  # said in another shot is not said in this one
    assert [x.split(" is not in it")[0] for x in left] == ["the wind-up of shot sh010", "the impact of shot sh010", "what must be seen in shot sh010"]
    h3 = "subject_definitions:\n<Subject 1> is Mara, a woman.\n\ndetailed_description: [Shot 1] {} [Shot 2] At 00:03.000, the camera cuts to {}\n"
    assert told("j2", h3.format(hit, "the sea. <Subject 1> is on the left. Only Finn speaks.")) == []
    assert any("only Finn speaks" in x for x in told("j2", h3.format(hit, "the sea.")))
    only = told("j1", wan.format(hit, "Mara at the rail, the wind-up long, then an impact frame."))
    assert len(only) == 2 and all("shot sh020 has" in x and "does not hold" in x for x in only)
