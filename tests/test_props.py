"""A prop: a third kind beside a character and a place, with the same id, marks, name, pictures and looks, named by the shots that show it."""
from __future__ import annotations

import json

import pytest

from test_film_production import init, ledger, ok, proj, run, touch  # noqa: F401  (proj is a fixture)

from film_production import fp  # noqa: E402
from film_production.core import guises, sources  # noqa: E402


@pytest.fixture
def world(capsys, proj):  # noqa: F811
    init(capsys, proj)
    ok(capsys, "scene", proj, "add", "s01", "--name", "One")
    ok(capsys, "cast", proj, "add", "Vera", "--about", "a tailor")
    ok(capsys, "prop", proj, "add", "The Brass Lantern", "--about", "a dented brass lantern", "--picture", touch(proj / "refs/lantern.png", "lantern"))
    ok(capsys, "shot", proj, "s01", "add", "s01_sh010", "--range", "0", "4", "--cast", "Vera", "--props", "The Brass Lantern")
    return proj


def refused(capsys, *args):
    code, out, err = run(capsys, *args)
    assert code != 0, out
    return out + err


def job(led, jid="j1"):
    return next(j for sc in led["scenes"] for j in sc["jobs"] if j["id"] == jid)


def test_a_prop_named_in_a_shot_is_sent_and_told(capsys, world):
    ok(capsys, "job", world, "s01", "add", "j1", "--duration", "4", "--shots", "s01_sh010")
    led = ledger(world)
    assert [(r["ref"], r["role"]) for r in job(led)["refs"]] == [("r001", "prop")]
    assert led["library"][0]["props"] == ["The Brass Lantern"] and led["library"][0]["tags"] == ["prop"]
    assert "a dented brass lantern" in ok(capsys, "brief", world, "j1") and "a dented brass lantern" in ok(capsys, "brief", world, "prop:The Brass Lantern")
    assert "The Brass Lantern's picture" in ok(capsys, "ready", world, "--json")


def test_a_scene_says_which_look_a_prop_has(capsys, world):
    ok(capsys, "job", world, "s01", "add", "j1", "--duration", "4", "--shots", "s01_sh010")
    ok(capsys, "guise", world, "add", "prop:The Brass Lantern", "--name", "Broken", "--about", "its glass is gone")
    ok(capsys, "guise", world, "set", "prop:The Brass Lantern/g02", "--picture", touch(world / "refs/broken.png", "broken"))
    ok(capsys, "guise", world, "wear", "s01", "prop:The Brass Lantern/g02")
    assert [r["ref"] for r in job(ledger(world))["refs"]] == ["r002"]
    assert "its glass is gone" in ok(capsys, "brief", world, "j1")


def test_it_is_held_by_its_id_and_another_name_is_said_everywhere(capsys, world):
    ok(capsys, "shot", world, "s01", "set", "s01_sh010", "--action", "Vera lifts the Brass Lantern")
    raw = json.loads((world / fp.LEDGER).read_text(encoding="utf-8"))
    assert raw["names"]["o01"]["name"] == "The Brass Lantern" and list(raw["bible"]["props"]) == ["{{o01}}"]
    shot = raw["scenes"][0]["shots"][0]
    assert shot["props"] == ["{{o01}}"] and "{{o01|bare}}" in shot["action"]
    ok(capsys, "prop", world, "rename", "The Brass Lantern", "The Tin Lamp")
    shot = ledger(world)["scenes"][0]["shots"][0]
    assert shot["props"] == ["The Tin Lamp"] and shot["action"] == "Vera lifts the Tin Lamp"
    ok(capsys, "revert", world, ledger(world)["log"][-1]["n"])
    assert ledger(world)["scenes"][0]["shots"][0]["props"] == ["The Brass Lantern"]


def test_what_a_prop_refuses(capsys, world):
    assert "Umbrella" in refused(capsys, "shot", world, "s01", "set", "s01_sh010", "--props", "Umbrella")
    assert "s01_sh010" in refused(capsys, "prop", world, "remove", "The Brass Lantern")
    assert "already" in refused(capsys, "prop", world, "rename", "The Brass Lantern", "Vera")
    assert "Nothing to change" in refused(capsys, "prop", world, "set", "The Brass Lantern")


def test_a_prop_can_be_removed_and_brought_back(capsys, world):
    ok(capsys, "shot", world, "s01", "set", "s01_sh010", "--props", "")
    ok(capsys, "prop", world, "remove", "The Brass Lantern")
    led = ledger(world)
    assert led["bible"]["props"] == {} and led["library"][0]["props"] == []  # the picture stays in the library
    ok(capsys, "revert", world, led["log"][-1]["n"])
    led = ledger(world)
    assert guises.file(led, led["bible"]["props"]["The Brass Lantern"]) == "refs/lantern.png"
    ok(capsys, "prop", world, "copy", "The Brass Lantern")
    assert "The Brass Lantern 2" in ledger(world)["bible"]["props"]


def test_a_picture_of_a_prop_is_written_from_its_words(capsys, world):
    ok(capsys, "prop", world, "add", "Cart", "--about", "a low two-wheeled cart of grey oak")
    ok(capsys, "picture", world, "want", "prop:Cart")
    e = ledger(world)["library"][-1]
    assert fp.shelf.to_make(e) and e["fills"] == "prop:Cart" and "a low two-wheeled cart of grey oak" in e["prompt"] and "one object" in e["prompt"]
    ok(capsys, "ref", world, "fill", e["id"], touch(world / "refs/cart.png", "cart"))
    led = ledger(world)
    assert guises.pid(led["bible"]["props"]["Cart"]) == e["id"]


def test_fixed_words_of_a_prop_go_with_the_runs_that_show_it(capsys, world):
    ok(capsys, "lock", world, "add", "--kind", "other", "--owner", "The Brass Lantern", "--text", "dented on the left side")
    ok(capsys, "job", world, "s01", "add", "j1", "--duration", "4", "--shots", "s01_sh010")
    led = ledger(world)
    assert fp.lock_goes(led, led["locks"][0], job(led))


def test_a_prop_without_a_picture_is_said_and_stops_nothing(capsys, world):
    ok(capsys, "prop", world, "add", "Cart", "--about", "grey oak")
    ok(capsys, "shot", world, "s01", "set", "s01_sh010", "--props", "Cart")
    assert "Cart's picture" in ok(capsys, "ready", world)
    ok(capsys, "job", world, "s01", "add", "j1", "--duration", "4", "--shots", "s01_sh010")
    assert not job(ledger(world)).get("refs") and "grey oak" in ok(capsys, "brief", world, "j1")


def test_what_somebody_carries_reads_as_it_was_typed_also_when_a_prop_has_that_name(capsys, world):
    ok(capsys, "continuity", world, "set", "s01", "--cast", "Vera", "--props", "The Brass Lantern")
    assert ledger(world)["scenes"][0]["continuity"]["cast"]["Vera"]["props"] == "The Brass Lantern"
    ok(capsys, "continuity", world, "set", "s01", "--cast", "Vera", "--props", "scissors")
    assert ledger(world)["scenes"][0]["continuity"]["cast"]["Vera"]["props"] == "scissors"


def test_a_shot_without_props_is_marked_as_before_there_were_any():
    data, sc = {"bible": {}, "names": {}}, {"location": None}
    shot = {"id": "x", "size": "wide", "cast": ["Vera"]}
    was = sources.of_shot(data, sc, shot)
    assert sources.of_shot(data, sc, {**shot, "props": []}) == was != sources.of_shot(data, sc, {**shot, "props": ["Cart"]})
