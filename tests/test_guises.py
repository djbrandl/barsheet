"""The looks of a character, a place and a prop (core/guises.py): a picture in use held by its library id, a ledger from before, and
undoing what was done before."""
from __future__ import annotations

import copy
import json

import pytest

from test_film_production import init, ledger, ok, proj, run, touch  # noqa: F401  (proj is a fixture)
from world_file import picture_of

from film_production import fp, wanted_list  # noqa: E402
from film_production.core import guises  # noqa: E402


def old_shape(world, sha1=True):
    """The ledger as it was written before looks: the picture as a path on the character or the place, its library entry beside it, and
    the same in its history."""
    f = world / fp.LEDGER
    data = json.loads(f.read_text(encoding="utf-8"))
    lib = {x["id"]: x for x in data.get("library") or []}
    data.pop("guises_from", None)
    for sc in data["scenes"]:
        sc.pop("location", None)

    def back(book, one):
        word = guises.WORD[book]
        for g in one.pop("guises", None) or []:
            e = lib[g["picture"]]
            one[word] = e["path"]
            if sha1:
                one[f"{word}_sha1"] = e["sha1"]
            if g.get("drawn_from"):
                one["drawn_from"] = g["drawn_from"]
        return one
    for book in guises.WORD:
        for one in (data["bible"].get(book) or {}).values():
            back(book, one)
    for e in data["log"]:
        out = []
        for c in e.get("changes") or []:
            p = c["path"]
            if p[0] != "bible" or len(p) < 3 or p[1] not in guises.WORD:
                out.append(c)
            elif len(p) == 3:
                out.append({**c, **{k: back(p[1], copy.deepcopy(c[k])) for k in ("before", "after") if k in c}})
            elif p[3] == "guises":
                sides = {k: back(p[1], {"guises": [c[k]] if isinstance(c[k], dict) else [{"id": "g01", "picture": c[k]}]}) for k in ("before", "after") if k in c}
                for word in dict.fromkeys(w for s in sides.values() for w in s):
                    out.append({"path": [*p[:3], word], **{k: s[word] for k, s in sides.items() if word in s}})
            else:
                out.append(c)
        if "changes" in e:
            e["changes"] = out
    f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


@pytest.fixture
def world(capsys, proj):  # noqa: F811
    init(capsys, proj)
    ok(capsys, "scene", proj, "add", "s01", "--name", "One")
    ok(capsys, "cast", proj, "add", "Vera", "--about", "a tailor", "--sheet", touch(proj / "refs/vera.png", "vera"))
    ok(capsys, "location", proj, "add", "Shop", "--about", "a narrow shop", "--plate", touch(proj / "refs/shop.png", "shop"))
    ok(capsys, "shot", proj, "s01", "add", "s01_sh010", "--range", "0", "4", "--cast", "Vera", "--location", "Shop")
    return proj


def test_a_picture_is_held_by_its_library_id_and_no_path_stands_beside_it(world):
    led = ledger(world)
    vera = led["bible"]["cast"]["Vera"]
    assert vera["guises"][0]["picture"] == "r001" and picture_of(led, "Vera") == "refs/vera.png"
    assert not {"sheet", "sheet_sha1", "drawn_from"} & set(vera) and vera["guises"][0]["drawn_from"]
    assert guises.holders(led, "r001") == [("cast", "Vera", "g01")]


def test_a_ledger_from_before_reads_the_same_writes_nothing_on_a_read_and_the_first_save_stores_it(capsys, world):
    now_ = ledger(world)
    before = {k: ok(capsys, k, world) for k in ("status", "next", "ready")}
    old = old_shape(world)
    vera = old["bible"]["cast"]["{{c01}}"]
    assert vera["sheet"] == "refs/vera.png" and "guises" not in vera
    raw = (world / fp.LEDGER).read_bytes()
    for k, said in before.items():
        assert ok(capsys, k, world) == said
    assert (world / fp.LEDGER).read_bytes() == raw  # a read writes nothing
    ok(capsys, "learn", world, "add", "--text", "a note")
    led = ledger(world)
    assert led["bible"] == now_["bible"] and led["library"] == now_["library"]
    assert any("held by their library id" in e["event"] for e in led["log"]) and led["schema"] == now_["schema"]


def test_a_file_the_library_does_not_have_gets_its_entry_once(world):
    old_shape(world, sha1=False)
    data = ledger(world)
    data["library"] = [{"id": "r007", "path": "refs/other.png", "kind": "image"}, {"id": "r008", "wanted": True, "kind": "image"}]
    data["library_seq"] = 11
    data["bible"]["cast"]["Bo"] = {"sheet": "./refs/OTHER.png"}  # the same file, written another way
    data["bible"]["cast"]["Cy"] = {"sheet": ""}
    data["bible"]["cast"]["Di"] = {"sheet": None, "plate": 3}
    data["bible"]["cast"]["Ed"] = {"sheet": "memory:somewhere"}
    data["bible"]["cast"]["Flo"] = None  # by hand
    assert len(guises.migrate(data)) == 2  # the pictures, and the place of the scene
    cast = data["bible"]["cast"]
    assert guises.pid(cast["Vera"]) == "r012" and guises.pid(cast["Bo"]) == "r007" and cast["Cy"] == {} and guises.pid(cast["Ed"]) == "r013"
    assert guises.pid(data["bible"]["locations"]["Shop"]) == "r014" and data["library_seq"] == 14
    e = next(x for x in data["library"] if x["id"] == "r012")
    assert (e["path"], e["cast"], e["tags"], e["about"]) == ("refs/vera.png", ["Vera"], ["character"], "a tailor")
    again = copy.deepcopy(data)
    assert guises.migrate(data) == [] and data == again


@pytest.mark.parametrize("sha1", [True, False])
def test_what_was_done_before_can_still_be_undone(capsys, world, sha1):
    ok(capsys, "cast", world, "set", "Vera", "--sheet", touch(world / "refs/two.png", "two"))
    n = ledger(world)["log"][-1]["n"]
    old_shape(world, sha1)
    ok(capsys, "revert", world, n)
    led = ledger(world)
    assert picture_of(led, "Vera") == "refs/vera.png" and "sheet" not in led["bible"]["cast"]["Vera"]
    ok(capsys, "revert", world, led["log"][-1]["n"])  # and the undo undone
    assert picture_of(ledger(world), "Vera") == "refs/two.png"


def test_undoing_that_somebody_was_added_before_takes_them_out(capsys, world):
    ok(capsys, "cast", world, "add", "Nell", "--about", "a guest", "--sheet", touch(world / "refs/nell.png", "nell"))
    n = ledger(world)["log"][-1]["n"]
    old_shape(world)
    ok(capsys, "revert", world, n)
    assert "Nell" not in ledger(world)["bible"]["cast"]
    ok(capsys, "revert", world, ledger(world)["log"][-1]["n"])
    assert picture_of(ledger(world), "Nell") == "refs/nell.png"


def test_undoing_a_first_picture_from_before_leaves_none(capsys, world):
    ok(capsys, "cast", world, "add", "Nell", "--about", "a guest")
    ok(capsys, "cast", world, "set", "Nell", "--sheet", touch(world / "refs/nell.png", "nell"))
    n = ledger(world)["log"][-1]["n"]
    old_shape(world)
    ok(capsys, "revert", world, n)
    assert ledger(world)["bible"]["cast"]["Nell"].keys() == {"about", "made_by"}


def test_a_pointer_to_nothing_reads_as_no_picture(capsys, world):
    f = world / fp.LEDGER
    data = json.loads(f.read_text(encoding="utf-8"))
    data["bible"]["cast"]["{{c01}}"]["guises"] = [{"id": "g01", "picture": "r099"}, "odd", {"id": 4}]
    f.write_text(json.dumps(data), encoding="utf-8")
    assert "no sheet" in ok(capsys, "ready", world)
    assert picture_of(ledger(world), "Vera") is None
    ok(capsys, "cast", world, "set", "Vera", "--sheet", "r001")
    assert picture_of(ledger(world), "Vera") == "refs/vera.png"


def test_the_picture_of_a_locked_one_is_not_changed_through_its_library_entry(capsys, world):
    ok(capsys, "cast", world, "state", "Vera", "locked")
    code, _, err = run(capsys, "ref", world, "remove", "r001")
    assert code == 1 and "Vera is locked" in err
    code, _, err = run(capsys, "cast", world, "set", "Vera", "--sheet", "")
    assert code == 1 and "Vera is locked" in err


def test_a_picture_that_is_not_made_or_is_a_sound_is_nobodys_picture(capsys, world):
    ok(capsys, "ref", world, "want", "--kind", "image", "--about", "x")
    ok(capsys, "ref", world, "add", touch(world / "a.mp3", "s"))
    for rid in ("r003", "r004"):
        code, _, err = run(capsys, "cast", world, "set", "Vera", "--sheet", rid)
        assert code == 1 and "is not a picture that is there" in err


def test_every_file_a_look_shows_goes_into_the_worlds_archive_with_or_without_its_checksum(world):
    old_shape(world, sha1=False)
    data = json.loads((world / fp.LEDGER).read_text(encoding="utf-8"))
    data["library"] = []
    (world / fp.LEDGER).write_text(json.dumps(data), encoding="utf-8")
    assert {"refs/vera.png", "refs/shop.png"} <= set(fp._registered(fp.Ledger(str(world)).load()))


# ----------------------------------------------------------------------------- a scene's place and looks
@pytest.fixture
def shot_world(capsys, world):
    """Vera in the shop, over two shots of one run, and a second picture of her."""
    ok(capsys, "scene", world, "add", "s05", "--name", "Fitting")
    ok(capsys, "shot", world, "s05", "add", "s05_sh010", "--range", "0", "2", "--cast", "Vera", "--location", "Shop")
    ok(capsys, "shot", world, "s05", "add", "s05_sh020", "--range", "2", "4", "--cast", "Vera", "--location", "Shop")
    ok(capsys, "job", world, "s05", "add", "j50", "--shots", "s05_sh010,s05_sh020", "--duration", "5")
    ok(capsys, "ref", world, "add", touch(world / "refs/gown.png", "gown"), "--cast", "Vera")
    return world


def of(world, sid="s05"):
    return next(x for x in ledger(world)["scenes"] if x["id"] == sid)


def sent(world):
    by = {x["id"]: x.get("path") for x in ledger(world)["library"]}
    return [by[r["ref"]] for r in of(world)["jobs"][0]["refs"]]


def brief(world):
    L = fp.Ledger(str(world)).load()
    return json.dumps(fp.model.World(fp, L).job("j50").to_brief().as_json())


def gap_lines(world):
    L = fp.Ledger(str(world)).load()
    sc = next(x for x in L.data["scenes"] if x["id"] == "s05")
    return [x for x in fp.casting.gaps(fp, L, sc, sc["jobs"][0])["lines"] if "not send" in x]


def last(world):
    return ledger(world)["log"][-1]["n"]


def pick(world):
    """Every take of the run is picked, as the director leaves it."""
    f = world / fp.LEDGER
    data = json.loads(f.read_text(encoding="utf-8"))
    jb = next(x for x in data["scenes"] if x["id"] == "s05")["jobs"][0]
    jb["takes"] = [{"n": 1, "path": "takes/j50_t1.mp4", "sha1": None, "verdict": "approved", "usd": 0, "date": fp.now()}]
    f.write_text(json.dumps(data), encoding="utf-8")
    L = fp.Ledger(str(world)).load()
    sc = next(x for x in L.data["scenes"] if x["id"] == "s05")
    assert fp.cut.all_picked(L.data, sc, sc["jobs"][0])


def test_a_scene_with_another_look_sends_its_picture_and_says_its_words(capsys, shot_world):
    w = shot_world
    gown = next(x["id"] for x in ledger(w)["library"] if x["path"] == "refs/gown.png")
    before = sent(w)
    assert before == ["refs/vera.png", "refs/shop.png"]
    ok(capsys, "guise", w, "add", "cast:Vera", "--name", "Evening gown", "--about", "A long green gown")
    ok(capsys, "guise", w, "set", "cast:Vera/g02", "--picture", gown)
    assert sent(w) == before and "Evening gown" not in brief(w)
    ok(capsys, "guise", w, "wear", "s05", "cast:Vera/g02")
    assert sent(w) == ["refs/gown.png", "refs/shop.png"] and of(w)["guises"] == {"cast": {"Vera": "g02"}}
    assert "Evening gown" in brief(w) and "A long green gown" in brief(w)
    assert next(x for x in ledger(w)["library"] if x["id"] == gown)["guises"] == {"cast": {"Vera": "g02"}}
    ok(capsys, "revert", w, ledger(w)["log"][-1]["n"])
    assert sent(w) == before and "guises" not in of(w)


def test_a_look_without_a_picture_sends_none_and_stops_nothing(capsys, shot_world):
    w = shot_world
    ok(capsys, "guise", w, "add", "cast:Vera", "--name", "Disguise", "--about", "A false beard")
    ok(capsys, "guise", w, "wear", "s05", "cast:Vera/g02")
    assert sent(w) == ["refs/shop.png"] and "A false beard" in brief(w)
    assert any('Vera in the look "Disguise"' in x and "makes up" in x for x in gap_lines(w))
    ok(capsys, "guise", w, "wear", "s05", "cast:Vera")
    assert sent(w) == ["refs/vera.png", "refs/shop.png"] and not gap_lines(w)


def test_a_removed_look_leaves_its_scenes_the_first_one_and_its_id_is_not_given_again(capsys, shot_world):
    w = shot_world
    ok(capsys, "guise", w, "add", "cast:Vera", "--name", "Gown")
    ok(capsys, "guise", w, "set", "cast:Vera/g02", "--picture", "refs/gown.png")
    ok(capsys, "guise", w, "wear", "s05", "cast:Vera/g02")
    ok(capsys, "guise", w, "remove", "cast:Vera/g02")
    assert sent(w) == ["refs/vera.png", "refs/shop.png"] and "guises" not in of(w)
    ok(capsys, "revert", w, ledger(w)["log"][-1]["n"])
    assert sent(w) == ["refs/gown.png", "refs/shop.png"]
    ok(capsys, "guise", w, "remove", "cast:Vera/g02")
    ok(capsys, "guise", w, "add", "cast:Vera", "--name", "Coat")
    assert [g["id"] for g in ledger(w)["bible"]["cast"]["Vera"]["guises"]] == ["g01", "g03"]


def test_what_a_look_refuses(capsys, shot_world):
    w = shot_world
    for args, said in ((("remove", "cast:Vera/g01"), "always has this look"), (("add", "cast:Vera"), "what the look is called"), (("add", "cast:Zoe", "--name", "x"), "no Zoe"),
                       (("set", "cast:Vera/g01", "--about", "tall"), "as described"), (("set", "cast:Vera/g09", "--name", "x"), "no look g09"),
                       (("wear", "s05", "cast:Vera/g09"), "no look g09"), (("add", "film:f01", "--name", "x"), "Name who")):
        code, _, err = run(capsys, "guise", w, *args)
        assert code == 1 and said in err, (args, err)


def test_a_model_does_not_change_a_look_the_director_wrote(capsys, shot_world, monkeypatch):
    w = shot_world
    ok(capsys, "guise", w, "add", "cast:Vera", "--name", "Gown", "--about", "Green")
    monkeypatch.setenv(fp.PANEL_MARK, "1")
    code, _, err = run(capsys, "guise", w, "set", "cast:Vera/g02", "--about", "Red")
    assert code == 1 and "set by the director" in err
    ok(capsys, "guise", w, "set", "cast:Vera/g02", "--about", "Red", "--asked")
    ok(capsys, "guise", w, "add", "cast:Vera", "--name", "Coat")


def test_a_look_goes_with_its_name_when_somebody_is_renamed(capsys, shot_world):
    w = shot_world
    ok(capsys, "guise", w, "add", "cast:Vera", "--name", "Gown")
    ok(capsys, "guise", w, "set", "cast:Vera/g02", "--picture", "refs/gown.png")
    ok(capsys, "guise", w, "wear", "s05", "cast:Vera/g02")
    ok(capsys, "names", w, "--convert")
    ok(capsys, "cast", w, "rename", "Vera", "Vera Lane")
    L = fp.Ledger(str(w)).load()
    sc = next(x for x in L.data["scenes"] if x["id"] == "s05")
    assert guises.worn(L.data, sc, "cast", "Vera Lane") == "g02" and sent_by_name(L, sc) == ["refs/gown.png", "refs/shop.png"]


def sent_by_name(L, sc):
    by = {x["id"]: x.get("path") for x in L.data["library"]}
    return [by[r["ref"]] for r in sc["jobs"][0]["refs"]]


def test_a_place_is_the_scenes_and_a_shot_says_only_another_one(capsys, shot_world):
    w = shot_world
    ok(capsys, "location", w, "add", "Yard", "--about", "a muddy yard", "--plate", touch(w / "refs/yard.png", "yard"))
    ok(capsys, "scene", w, "set", "s05", "--location", "Shop")
    assert of(w)["location"] == "Shop" and [x["location"] for x in of(w)["shots"]] == [None, None]
    assert sent(w) == ["refs/vera.png", "refs/shop.png"]
    ok(capsys, "scene", w, "set", "s05", "--location", "Yard")
    assert sent(w) == ["refs/vera.png", "refs/yard.png"] and "muddy yard" in brief(w)
    ok(capsys, "shot", w, "s05", "set", "s05_sh020", "--location", "Shop")
    assert [x["location"] for x in of(w)["shots"]] == [None, "Shop"] and "muddy yard" in brief(w)
    code, _, err = run(capsys, "location", w, "remove", "Yard")
    assert code == 1 and "scene s05" in err
    code, _, err = run(capsys, "scene", w, "set", "s05", "--location", "Nowhere")
    assert code == 1


def test_an_old_scene_gets_the_place_its_shots_share_and_the_look_of_its_own_picture(capsys, shot_world):
    w, f = shot_world, shot_world / fp.LEDGER
    before = sent(w)
    data = old_shape(w)
    gown = next(x["id"] for x in data["library"] if x.get("path") == "refs/gown.png")
    sc = next(x for x in data["scenes"] if x["id"] == "s05")
    sc["continuity"] = {"cast": {"Vera": {"picture": gown, "wardrobe": "green"}}}
    f.write_text(json.dumps(data), encoding="utf-8")
    raw = f.read_bytes()
    L = fp.Ledger(str(w)).load()
    sc = next(x for x in L.data["scenes"] if x["id"] == "s05")
    assert sc["location"] == "Shop" and all(not x["location"] for x in sc["shots"]) and sc["continuity"] == {"cast": {"Vera": {"wardrobe": "green"}}}
    assert fp.casting.pictured(fp, L, sc, "cast", "Vera")["path"] == "refs/gown.png" and before[1:] == ["refs/shop.png"]
    assert guises.migrate(L.data) == [] and f.read_bytes() == raw


def test_a_change_from_before_is_undone_where_the_place_was_on_the_shot(capsys, shot_world):
    w = shot_world
    ok(capsys, "location", w, "add", "Yard", "--about", "a muddy yard")
    data = old_shape(w)
    sc = next(x for x in data["scenes"] if x["id"] == "s05")
    n = max(e.get("n") or 0 for e in data["log"]) + 1
    for sh in sc["shots"]:
        sh["location"] = "Shop"
    sc["shots"][1]["location"] = "Yard"
    data["log"].append({"n": n, "date": fp.now(), "by": "director", "event": "shot s05_sh020 set: location",
                        "changes": [{"path": ["scenes", "s05", "shots", "s05_sh020", "location"], "before": "Shop", "after": "Yard"}]})
    data["log"].append({"n": n + 1, "date": fp.now(), "by": "director", "event": "shot s05_sh010 set: location",
                        "changes": [{"path": ["scenes", "s05", "shots", "s05_sh010", "location"], "before": "Shop", "after": "Yard"}]})
    sc["shots"][0]["location"] = "Yard"
    (w / fp.LEDGER).write_text(json.dumps(data), encoding="utf-8")
    ok(capsys, "revert", w, n + 1)
    assert [guises.place_of(of(w), x) for x in of(w)["shots"]] == ["Shop", "Yard"]


# ----------------------------------------------------------------------------- which picture of a run is whose
@pytest.mark.parametrize("picked", [False, True])
def test_a_picture_that_comes_back_stands_where_it_stood(capsys, shot_world, picked):
    w = shot_world
    ok(capsys, "guise", w, "add", "cast:Vera", "--name", "Disguise")
    if picked:
        pick(w)
    before = sent(w)
    assert before == ["refs/vera.png", "refs/shop.png"]
    ok(capsys, "guise", w, "wear", "s05", "cast:Vera/g02")
    assert sent(w) == ["refs/shop.png"]
    ok(capsys, "guise", w, "wear", "s05", "cast:Vera")
    assert sent(w) == before and "seats" not in of(w)["jobs"][0]
    ok(capsys, "guise", w, "wear", "s05", "cast:Vera/g02")
    ok(capsys, "revert", w, last(w))
    assert sent(w) == before and "seats" not in of(w)["jobs"][0]


@pytest.mark.parametrize("picked", [False, True])
def test_the_first_picture_of_a_look_that_is_worn_stands_where_the_one_before_stood(capsys, shot_world, picked):
    w = shot_world
    if picked:
        pick(w)
    ok(capsys, "guise", w, "add", "cast:Vera", "--name", "Gown")
    ok(capsys, "guise", w, "wear", "s05", "cast:Vera/g02")
    ok(capsys, "picture", w, "want", "cast:Vera/g02", "--route", "nano-banana-3")
    ok(capsys, "ref", w, "fill", "r004", touch(w / "refs/new.png", "new"))
    assert sent(w) == ["refs/new.png", "refs/shop.png"]


def test_a_seat_keeps_its_place_when_the_others_are_changed_by_hand(capsys, shot_world):
    w = shot_world
    ok(capsys, "job", w, "s05", "ref", "j50", "add", "r003", "--role", "look", "--pos", "1")
    ok(capsys, "guise", w, "add", "cast:Vera", "--name", "Gown")
    ok(capsys, "guise", w, "wear", "s05", "cast:Vera/g02")
    assert sent(w) == ["refs/gown.png", "refs/shop.png"]
    ok(capsys, "job", w, "s05", "ref", "j50", "remove", "r003")
    ok(capsys, "guise", w, "wear", "s05", "cast:Vera")
    assert sent(w) == ["refs/vera.png", "refs/shop.png"]
    ok(capsys, "guise", w, "wear", "s05", "cast:Vera/g02")
    ok(capsys, "job", w, "s05", "ref", "j50", "clear")
    assert "seats" not in of(w)["jobs"][0]


def test_a_place_without_a_picture_gives_its_place_in_the_row_to_the_next(capsys, shot_world):
    w = shot_world
    ok(capsys, "location", w, "add", "Yard", "--about", "a muddy yard")
    ok(capsys, "scene", w, "set", "s05", "--location", "Shop")
    ok(capsys, "job", w, "s05", "ref", "j50", "set", "r002", "--pos", "1")
    pick(w)
    ok(capsys, "scene", w, "set", "s05", "--location", "Yard")
    assert sent(w) == ["refs/vera.png"]
    ok(capsys, "location", w, "fill", "Yard", touch(w / "refs/yard.png", "yard"))
    assert sent(w) == ["refs/yard.png", "refs/vera.png"]
    ok(capsys, "scene", w, "set", "s05", "--location", "Shop")
    assert sent(w) == ["refs/shop.png", "refs/vera.png"]


@pytest.mark.parametrize("picked", [False, True])
def test_two_who_share_a_picture_are_told_apart_when_one_gets_another(capsys, shot_world, picked):
    w = shot_world
    ok(capsys, "cast", w, "add", "Nora", "--about", "her sister", "--sheet", "r001")
    for sh in ("s05_sh010", "s05_sh020"):
        ok(capsys, "shot", w, "s05", "set", sh, "--cast", "Vera,Nora")
    if picked:
        pick(w)
    assert sent(w) == ["refs/vera.png", "refs/shop.png"] and not gap_lines(w)
    ok(capsys, "guise", w, "add", "cast:Nora", "--name", "Gown")
    ok(capsys, "guise", w, "set", "cast:Nora/g02", "--picture", "r003")
    ok(capsys, "guise", w, "wear", "s05", "cast:Nora/g02")
    assert sent(w) == ["refs/vera.png", "refs/shop.png", "refs/gown.png"] and not gap_lines(w)
    ok(capsys, "guise", w, "wear", "s05", "cast:Nora")
    assert sent(w) == ["refs/vera.png", "refs/shop.png"] and not gap_lines(w)
    ok(capsys, "guise", w, "add", "cast:Vera", "--name", "Bare")
    ok(capsys, "guise", w, "wear", "s05", "cast:Vera/g02")
    assert "refs/vera.png" in sent(w)  # Nora's still
    assert "Vera" in " ".join(gap_lines(w)) and "Nora" not in " ".join(gap_lines(w))


def test_the_wanted_picture_of_a_look_that_goes_is_not_the_first_looks(capsys, shot_world):
    w = shot_world
    ok(capsys, "cast", w, "add", "Mia", "--about", "a baker")
    for sh in ("s05_sh010", "s05_sh020"):
        ok(capsys, "shot", w, "s05", "set", sh, "--cast", "Mia")
    ok(capsys, "guise", w, "add", "cast:Mia", "--name", "Burnt", "--about", "her sleeves are burnt")
    added = last(w)
    ok(capsys, "picture", w, "want", "cast:Mia/g02", "--route", "nano-banana-3")
    ok(capsys, "guise", w, "remove", "cast:Mia/g02")
    gone = last(w)
    assert "is wanted for it already" not in ok(capsys, "picture", w, "want", "cast:Mia", "--route", "nano-banana-3")
    ok(capsys, "ref", w, "fill", "r004", touch(w / "refs/burnt.png", "burnt"))
    assert picture_of(ledger(w), "Mia") is None and "refs/burnt.png" not in sent(w)
    ok(capsys, "revert", w, last(w))
    ok(capsys, "revert", w, gone)
    assert next(x for x in ledger(w)["library"] if x["id"] == "r004")["fills"] == "cast:Mia"
    ok(capsys, "revert", w, added)  # the same when the look goes with an Undo
    assert not next(x for x in ledger(w)["library"] if x["id"] == "r004").get("fills")


# ----------------------------------------------------------------------------- what an Undo and another place leave alone
def test_undoing_something_else_from_before_leaves_the_scenes_place(capsys, shot_world):
    w, f = shot_world, shot_world / fp.LEDGER
    ok(capsys, "location", w, "add", "Hall", "--about", "a hall")
    ok(capsys, "shot", w, "s05", "set", "s05_sh020", "--location", "Hall")
    ok(capsys, "shot", w, "s05", "set", "s05_sh010", "--action", "She waits.")
    action = last(w)
    ok(capsys, "shot", w, "s05", "set", "s05_sh010", "--location", "Hall")
    ok(capsys, "shot", w, "s05", "set", "s05_sh010", "--location", "Shop")
    place = last(w)
    old_shape(w)
    ok(capsys, "scene", w, "set", "s05", "--location", "Shop")
    ok(capsys, "revert", w, action)
    assert of(w)["location"] == "Shop" and not of(w)["shots"][0].get("action")
    assert [guises.place_of(of(w), x) for x in of(w)["shots"]] == ["Shop", "Hall"]
    ok(capsys, "revert", w, place)  # one that is about a place moves its shot only
    assert of(w)["location"] == "Shop" and [guises.place_of(of(w), x) for x in of(w)["shots"]] == ["Hall", "Hall"]
    assert f.is_file()


def test_a_shots_own_place_stays_its_own_wherever_the_scene_goes(capsys, shot_world):
    w = shot_world
    ok(capsys, "location", w, "add", "Barn", "--about", "a barn", "--plate", touch(w / "refs/barn.png", "barn"))
    ok(capsys, "scene", w, "set", "s05", "--location", "Shop")
    ok(capsys, "shot", w, "s05", "set", "s05_sh020", "--location", "Barn")
    ok(capsys, "scene", w, "set", "s05", "--location", "Barn")
    ok(capsys, "scene", w, "set", "s05", "--location", "Shop")
    assert [guises.place_of(of(w), x) for x in of(w)["shots"]] == ["Shop", "Barn"]
    assert "refs/barn.png" in sent(w) and "refs/shop.png" in sent(w)


# ----------------------------------------------------------------------------- what goes along
def test_a_chosen_picture_whose_file_is_gone_leaves_the_sheet_as_before(capsys, shot_world):
    w, f = shot_world, shot_world / fp.LEDGER
    data = old_shape(w)
    next(x for x in data["scenes"] if x["id"] == "s05")["continuity"] = {"cast": {"Vera": {"picture": "r003"}}}
    f.write_text(json.dumps(data), encoding="utf-8")
    (w / "refs/gown.png").unlink()
    ok(capsys, "job", w, "s05", "add", "j51", "--shots", "s05_sh010", "--duration", "5")
    assert [r["ref"] for r in of(w)["jobs"][1]["refs"]] == ["r001", "r002"]


def test_a_picture_asked_for_sends_what_a_run_of_its_scene_sends(capsys, shot_world):
    w = shot_world
    ok(capsys, "guise", w, "add", "cast:Vera", "--name", "Gown", "--about", "a gown")
    ok(capsys, "guise", w, "wear", "s05", "cast:Vera/g02")
    ok(capsys, "ref", w, "want", "--kind", "image", "--about", "Vera at the counter", "--cast", "Vera", "--location", "Shop", "--guise", "cast:Vera/g02")

    def along(rid):
        L = fp.Ledger(str(w)).load()
        return {x: f.name for x, f in fp.hand_references(L, fp.find_ref(L.data, rid))}
    assert along("r004") == {"Shop's plate": "shop.png"}
    ok(capsys, "picture", w, "want", "cast:Vera/g02")
    assert along("r005") == {"Vera's sheet": "vera.png"}  # her look's own picture is made from how she is
    ok(capsys, "guise", w, "set", "cast:Vera/g02", "--picture", "r003")
    assert along("r004") == {"Shop's plate": "shop.png", "Vera's sheet": "gown.png"}


@pytest.mark.parametrize("props, said", [(["Cup"], "'props' is not a dict"), ("Cup", "'props' is not a dict"), ({"Cup": "a cup"}, "'props' entry Cup is not a dict")])
def test_props_written_wrong_by_hand_are_refused_in_one_sentence(capsys, world, props, said):
    f = world / fp.LEDGER
    data = json.loads(f.read_text(encoding="utf-8"))
    data["bible"]["props"] = props
    f.write_text(json.dumps(data), encoding="utf-8")
    code, _, err = run(capsys, "status", world)
    assert code and said in err and len(err.strip().splitlines()) == 1


@pytest.mark.parametrize("props", [None, []])
def test_props_that_are_empty_open(capsys, world, props):
    f = world / fp.LEDGER
    data = json.loads(f.read_text(encoding="utf-8"))
    data["bible"]["props"] = props
    f.write_text(json.dumps(data), encoding="utf-8")
    assert "no props" in ok(capsys, "prop", world, "list")
    ok(capsys, "prop", world, "add", "Cup", "--about", "a cup")


def test_a_world_that_begins_today_has_its_marker_from_the_start(capsys, proj):  # noqa: F811
    init(capsys, proj)
    was = ledger(proj)
    assert was["guises_from"] == 0
    ok(capsys, "scene", proj, "add", "s01", "--name", "One")
    ok(capsys, "revert", proj, last(proj))
    assert {k: v for k, v in ledger(proj).items() if k not in ("log", "updated")} == {k: v for k, v in was.items() if k not in ("log", "updated")}


# ----------------------------------------------------------------------------- wanted, and locked
def wanted_rows(world):
    L = fp.Ledger(str(world)).load()
    listed = wanted_list.rows(fp, L)
    return {x["item"]: x for x in [*listed["make"], *listed["left"]]}


def test_a_look_that_a_scene_wears_is_wanted_by_that_alone(capsys, shot_world):
    w = shot_world
    ok(capsys, "guise", w, "add", "cast:Vera", "--name", "Gown", "--about", "a gown")
    assert "cast:Vera/g02" not in wanted_rows(w)
    ok(capsys, "guise", w, "wear", "s05", "cast:Vera/g02")
    assert "cast:Vera/g02" in wanted_rows(w) and "cast:Vera" not in wanted_rows(w)
    ok(capsys, "guise", w, "wear", "s05", "cast:Vera")
    assert "cast:Vera/g02" not in wanted_rows(w)
    ok(capsys, "guise", w, "wear", "s05", "cast:Vera/g02")
    ok(capsys, "picture", w, "want", "cast:Vera/g02")
    assert "library:r004" in wanted_rows(w) and "cast:Vera/g02" not in wanted_rows(w)


def test_what_a_lock_holds_is_the_picture_in_use(capsys, shot_world):
    w, f = shot_world, shot_world / fp.LEDGER
    data = json.loads(f.read_text(encoding="utf-8"))
    e = next(x for x in data["library"] if x["id"] == "r001")
    e["candidates"], e["candidates_seq"] = [{"id": "c01", "path": "refs/gown.png", "sha1": None}], 1
    f.write_text(json.dumps(data), encoding="utf-8")
    ok(capsys, "cast", w, "state", "Vera", "locked")
    raw = f.read_bytes()
    out = ok(capsys, "picture", w, "keep", "r001", "c01")
    assert "Vera is locked: c01 is kept with the others, and the picture in use stays until you unlock it" in out and f.read_bytes() == raw
    ok(capsys, "picture", w, "add", "cast:Vera", "--about", "from behind")
    ok(capsys, "guise", w, "add", "cast:Vera", "--name", "Gown")
    ok(capsys, "guise", w, "set", "cast:Vera/g02", "--picture", "r003")  # its first: nothing in use changes
    code, _, err = run(capsys, "guise", w, "set", "cast:Vera/g02", "--picture", "r001")
    assert code == 1 and "Vera is locked" in err
    assert picture_of(ledger(w), "Vera") == "refs/vera.png"


# ----------------------------------------------------------------------------- after an Undo a run's pictures are as the Undo put them back
def test_undoing_the_adding_of_a_look_that_is_worn_keeps_her_seat_for_her_picture(capsys, shot_world):
    w = shot_world
    before = sent(w)
    ok(capsys, "guise", w, "add", "cast:Vera", "--name", "Gown")
    added = last(w)
    ok(capsys, "guise", w, "wear", "s05", "cast:Vera/g02")
    ok(capsys, "revert", w, added)
    assert sent(w) == ["refs/shop.png"] and "guises" not in of(w) and any("Vera" in x for x in gap_lines(w))  # an Undo adds none
    ok(capsys, "job", w, "s05", "ref", "j50", "fill")
    assert sent(w) == before and "seats" not in of(w)["jobs"][0]


@pytest.mark.parametrize("how", [("fill",), ("add", "r001", "--role", "character")])
def test_every_way_a_picture_comes_onto_a_run_puts_it_in_its_seat(capsys, shot_world, how):
    w, f = shot_world, shot_world / fp.LEDGER
    before = sent(w)
    ok(capsys, "guise", w, "add", "cast:Vera", "--name", "Gown")
    ok(capsys, "guise", w, "wear", "s05", "cast:Vera/g02")
    if how[0] == "fill":  # a world saved with the seat left behind
        data = json.loads(f.read_text(encoding="utf-8"))
        del next(x for x in data["scenes"] if x["id"] == "s05")["guises"]
        f.write_text(json.dumps(data), encoding="utf-8")
    ok(capsys, "job", w, "s05", "ref", "j50", *how)
    assert sent(w) == before and "seats" not in of(w)["jobs"][0]


@pytest.mark.parametrize("picked", [False, True])
def test_undoing_a_place_puts_the_runs_pictures_back_as_they_were(capsys, shot_world, picked):
    w = shot_world
    ok(capsys, "location", w, "add", "Barn", "--about", "a barn", "--plate", touch(w / "refs/barn.png", "barn"))
    ok(capsys, "scene", w, "set", "s05", "--location", "Shop")
    if picked:
        pick(w)
    ok(capsys, "scene", w, "set", "s05", "--location", "Barn")
    moved = last(w)
    ok(capsys, "location", w, "set", "Shop", "--plate", touch(w / "refs/shop2.png", "shop2"))
    out = ok(capsys, "revert", w, moved)
    assert sent(w) == ["refs/vera.png", "refs/shop.png"] and "pictures in use now" not in out
    assert fp.plain_event(ledger(w)["log"][-1]["event"]).startswith(f"Undid change {moved}: ")
    ok(capsys, "revert", w, last(w))
    assert sent(w) == ["refs/vera.png", "refs/barn.png"]


def test_undoing_a_look_puts_the_runs_pictures_back_as_they_were(capsys, shot_world):
    w = shot_world
    ok(capsys, "guise", w, "add", "cast:Vera", "--name", "Gown")
    ok(capsys, "guise", w, "set", "cast:Vera/g02", "--picture", "r003")
    ok(capsys, "guise", w, "wear", "s05", "cast:Vera/g02")
    wore = last(w)
    ok(capsys, "cast", w, "set", "Vera", "--sheet", touch(w / "refs/vera2.png", "vera2"))
    ok(capsys, "revert", w, wore)
    assert sent(w) == ["refs/vera.png", "refs/shop.png"]


@pytest.mark.parametrize("what", ["job", "scene"])
def test_what_was_removed_comes_back_with_the_pictures_it_had(capsys, shot_world, what):
    w = shot_world
    ok(capsys, "scene", w, "set", "s05", "--location", "Shop")
    ok(capsys, "location", w, "add", "Barn", "--about", "a barn", "--plate", touch(w / "refs/barn.png", "barn"))
    ok(capsys, "guise", w, "add", "cast:Vera", "--name", "Gown")
    ok(capsys, "guise", w, "set", "cast:Vera/g02", "--picture", "r003")
    if what == "job":
        ok(capsys, "job", w, "s05", "remove", "j50")
    else:
        ok(capsys, "scene", w, "remove", "s05")
    gone = last(w)
    if what == "scene":
        ok(capsys, "cast", w, "set", "Vera", "--sheet", touch(w / "refs/vera2.png", "vera2"))
    else:
        ok(capsys, "guise", w, "wear", "s05", "cast:Vera/g02")
        ok(capsys, "scene", w, "set", "s05", "--location", "Barn")
    ok(capsys, "revert", w, gone)
    assert sent(w) == ["refs/vera.png", "refs/shop.png"]  # who wears what, and where the scene is now, is not asked


def test_what_the_director_put_on_a_run_or_left_out_stays_after_an_undo(capsys, shot_world):
    w = shot_world
    ok(capsys, "location", w, "add", "Barn", "--about", "a barn", "--plate", touch(w / "refs/barn.png", "barn"))
    ok(capsys, "scene", w, "set", "s05", "--location", "Shop")
    ok(capsys, "job", w, "s05", "ref", "j50", "remove", "r001")
    ok(capsys, "job", w, "s05", "ref", "j50", "add", "r003", "--role", "character")
    ok(capsys, "scene", w, "set", "s05", "--location", "Barn")
    moved = last(w)
    ok(capsys, "cast", w, "set", "Vera", "--sheet", touch(w / "refs/vera2.png", "vera2"))
    ok(capsys, "revert", w, moved)
    assert sent(w) == ["refs/shop.png", "refs/gown.png"]
    ok(capsys, "job", w, "s05", "ref", "j50", "remove", "r003")
    ok(capsys, "job", w, "s05", "remove", "j50")
    gone = last(w)
    ok(capsys, "cast", w, "set", "Vera", "--sheet", "r001")
    ok(capsys, "revert", w, gone)
    assert sent(w) == ["refs/shop.png"] and of(w)["jobs"][0]["without"] == ["cast:Vera"]


def test_undoing_a_shot_does_not_take_a_picture_put_on_the_run_by_hand_since(capsys, shot_world):
    w = shot_world
    ok(capsys, "shot", w, "s05", "remove", "s05_sh020")
    gone = last(w)
    ok(capsys, "cast", w, "set", "Vera", "--sheet", touch(w / "refs/vera2.png", "vera2"))
    ok(capsys, "job", w, "s05", "ref", "j50", "add", "r001", "--role", "character")
    was = sent(w)
    assert was == ["refs/vera2.png", "refs/shop.png", "refs/vera.png"]
    ok(capsys, "revert", w, gone)
    assert sent(w) == was


@pytest.mark.parametrize("old", [False, True])
def test_a_removed_run_comes_back_right_in_a_world_from_before_and_under_a_new_name(capsys, shot_world, old):
    w = shot_world
    ok(capsys, "job", w, "s05", "remove", "j50")
    gone = last(w)
    ok(capsys, "cast", w, "set", "Vera", "--sheet", touch(w / "refs/vera2.png", "vera2"))
    if old:
        old_shape(w)
    ok(capsys, "cast", w, "rename", "Vera", "Nora")
    ok(capsys, "revert", w, gone)
    assert sent(w) == ["refs/vera.png", "refs/shop.png"]


# ----------------------------------------------------------------------------- an Undo leaves a run's pictures as they were put back
@pytest.fixture
def pair(capsys, shot_world):
    """Vera and Nora in the first shot, Vera alone in the second, and one run of both, with three pictures."""
    w = shot_world
    ok(capsys, "cast", w, "add", "Nora", "--about", "a client", "--sheet", touch(w / "refs/nora.png", "nora"))
    ok(capsys, "shot", w, "s05", "set", "s05_sh010", "--cast", "Vera,Nora")
    ok(capsys, "job", w, "s05", "ref", "j50", "clear")
    for rid, role in (("r001", "character"), ("r004", "character"), ("r002", "location")):
        ok(capsys, "job", w, "s05", "ref", "j50", "add", rid, "--role", role)
    assert sent(w) == ["refs/vera.png", "refs/nora.png", "refs/shop.png"]
    return w


def undo(capsys, w):
    """Undo the last change: what the run sends is as before it."""
    ok(capsys, "revert", w, last(w))
    return of(w)["jobs"][0]


@pytest.mark.parametrize("picked", [False, True])
def test_undoing_which_shots_a_run_has_leaves_its_pictures(capsys, pair, picked):
    w = pair
    if picked:
        pick(w)
    ok(capsys, "job", w, "s05", "set", "j50", "--shots", "s05_sh020")
    ok(capsys, "job", w, "s05", "set", "j50", "--shots", "s05_sh010,s05_sh020")
    was = of(w)["jobs"][0]["refs"]
    assert len(was) == 3
    for _ in range(3):  # the Undo, its own Undo, and that one's
        assert undo(capsys, w)["refs"] == was and "seats" not in of(w)["jobs"][0]


@pytest.mark.parametrize("picked", [False, True])
def test_undoing_who_is_in_a_shot_leaves_the_runs_pictures(capsys, pair, picked):
    w = pair
    if picked:
        pick(w)
    was = of(w)["jobs"][0]["refs"]
    ok(capsys, "shot", w, "s05", "set", "s05_sh010", "--cast", "Vera")
    ok(capsys, "shot", w, "s05", "set", "s05_sh020", "--cast", "Vera,Nora")
    assert undo(capsys, w)["refs"] == was
    assert undo(capsys, w)["refs"] == was


@pytest.mark.parametrize("picked", [False, True])
def test_undoing_a_sheet_that_was_cleared_and_set_again_leaves_the_runs_pictures(capsys, pair, picked):
    w = pair
    if picked:
        pick(w)
    was = of(w)["jobs"][0]["refs"]
    ok(capsys, "cast", w, "set", "Nora", "--sheet", "")
    ok(capsys, "cast", w, "set", "Nora", "--sheet", "r004")
    assert undo(capsys, w)["refs"] == was
    assert undo(capsys, w)["refs"] == was


@pytest.mark.parametrize("picked", [False, True])
@pytest.mark.parametrize("what", ["cast", "prop"])
def test_a_picture_put_on_by_hand_stays_when_the_shot_change_after_it_is_undone(capsys, shot_world, what, picked):
    w = shot_world
    ok(capsys, what, w, "add", "Nora", "--about", "x", "--sheet" if what == "cast" else "--picture", touch(w / "refs/nora.png", "nora"))
    if picked:
        pick(w)
    ok(capsys, "job", w, "s05", "ref", "j50", "add", "r004", "--role", "character" if what == "cast" else "prop", "--pos", "1")
    ok(capsys, "shot", w, "s05", "set", "s05_sh010", *(("--cast", "Vera,Nora") if what == "cast" else ("--props", "Nora")))
    undo(capsys, w)
    assert sent(w) == ["refs/nora.png", "refs/vera.png", "refs/shop.png"]


@pytest.mark.parametrize("how", ["shot", "sheet"])
def test_a_picture_taken_off_by_hand_does_not_come_back_with_an_undo(capsys, pair, how):
    w = pair
    ok(capsys, *(("shot", w, "s05", "set", "s05_sh010", "--cast", "Vera") if how == "shot" else ("cast", w, "set", "Nora", "--sheet", "")))
    n = last(w)
    ok(capsys, "job", w, "s05", "ref", "j50", "remove", "r004")
    ok(capsys, "revert", w, n)
    assert sent(w) == ["refs/vera.png", "refs/shop.png"]


def test_a_place_that_comes_back_puts_its_plate_on_no_run(capsys, shot_world):
    w = shot_world
    for sh in ("s05_sh010", "s05_sh020"):
        ok(capsys, "shot", w, "s05", "set", sh, "--location", "")
    ok(capsys, "job", w, "s05", "ref", "j50", "clear")
    ok(capsys, "shot", w, "s01", "set", "s01_sh010", "--location", "")
    ok(capsys, "location", w, "remove", "Shop")
    undo(capsys, w)
    assert sent(w) == []


def test_a_restored_picture_stays_when_its_subject_has_none_now_or_another_has_it(capsys, shot_world):
    w = shot_world
    ok(capsys, "job", w, "s05", "remove", "j50")
    gone = last(w)
    ok(capsys, "cast", w, "set", "Vera", "--sheet", "")
    ok(capsys, "revert", w, gone)
    assert sent(w) == ["refs/vera.png", "refs/shop.png"]
    ok(capsys, "job", w, "s05", "remove", "j50")
    gone = last(w)
    ok(capsys, "cast", w, "add", "Nora", "--about", "x", "--sheet", "r001")
    ok(capsys, "revert", w, gone)
    assert sent(w) == ["refs/vera.png", "refs/shop.png"]


# ----------------------------------------------------------------------------- what a plan gave goes back with its Undo
@pytest.mark.parametrize("old", [False, True])
def test_the_place_that_shots_gave_a_scene_goes_with_them(capsys, world, old):
    w = world
    ok(capsys, "location", w, "add", "Yard", "--about", "a yard")
    placed = last(w)
    ok(capsys, "scene", w, "add", "s07", "--name", "Seven")
    ok(capsys, "shot", w, "s07", "add", "s07_sh010", "--range", "0", "2")
    ok(capsys, "shot", w, "s07", "set", "s07_sh010", "--location", "Yard")
    given = last(w)
    if old:
        old_shape(w)
        ok(capsys, "note", w, "s07", "--text", "the first save of today")
        assert of(w, "s07")["location"] == "Yard"
    ok(capsys, "revert", w, given)
    assert of(w, "s07")["location"] is None and guises.place_of(of(w, "s07"), of(w, "s07")["shots"][0]) is None
    ok(capsys, "revert", w, placed)
    assert "Yard" not in ledger(w)["bible"]["locations"]


def test_an_old_undo_of_one_shots_place_leaves_the_others_where_they_are(capsys, shot_world):
    w = shot_world
    ok(capsys, "shot", w, "s05", "set", "s05_sh010", "--location", "")
    ok(capsys, "shot", w, "s05", "set", "s05_sh010", "--location", "Shop")
    given = last(w)
    old_shape(w)
    ok(capsys, "note", w, "s05", "--text", "the first save of today")
    assert of(w)["location"] == "Shop"
    ok(capsys, "revert", w, given)
    assert [guises.place_of(of(w), x) for x in of(w)["shots"]] == [None, "Shop"]


@pytest.mark.parametrize("old", [False, True])
def test_what_a_plans_reading_gave_a_scene_goes_back_with_the_plan(capsys, world, old):
    from test_casting import PLAN
    w = world
    ok(capsys, "cast", w, "add", "Tailor", "--about", "a tailor")
    ok(capsys, "cast", w, "add", "Client", "--about", "a client")
    ok(capsys, "location", w, "add", "the shop", "--about", "a small shop")
    placed = last(w)
    ok(capsys, "scene", w, "add", "s09", "--name", "Fitting")
    f = touch(w / "plan_in.md", PLAN)
    ok(capsys, "plan", w, "s09", "add", f)
    given = last(w)
    if old:  # there the plan gave each shot its place, and the scene none
        old_shape(w)
        data = ledger(w)
        save = next(e for e in data["log"] if e.get("n") == given)
        save["changes"] = [c for c in save["changes"] if c["path"][-1] != "location"]
        for sh in [*next(s for s in data["scenes"] if s["id"] == "s09")["shots"], *(c["after"] for c in save["changes"] if c["path"][2] == "shots" and c["path"][3] != "(order)")]:
            sh["location"] = "the shop"
        (w / fp.LEDGER).write_text(json.dumps(data), encoding="utf-8")
        ok(capsys, "note", w, "s09", "--text", "the first save of today")
    assert {guises.place_of(of(w, "s09"), x) for x in of(w, "s09")["shots"]} == {"the shop"}
    assert of(w, "s09")["location"] == "the shop"
    ok(capsys, "revert", w, given)
    assert of(w, "s09")["shots"] == [] and of(w, "s09")["location"] is None
    ok(capsys, "revert", w, placed)
    assert "the shop" not in ledger(w)["bible"]["locations"]


def test_a_run_that_comes_back_sends_what_it_sent_whatever_changed_since_and_undoing_that_leaves_it(capsys, shot_world):
    w = shot_world  # the removal of a run, then a new sheet, each undone: the run and the sheet are both as at the start
    ok(capsys, "job", w, "s05", "remove", "j50")
    gone = last(w)
    ok(capsys, "cast", w, "set", "Vera", "--sheet", touch(w / "refs/vera2.png", "vera2"))
    sheet = last(w)
    ok(capsys, "revert", w, gone)
    assert sent(w) == ["refs/vera.png", "refs/shop.png"]
    ok(capsys, "revert", w, sheet)
    assert sent(w) == ["refs/vera.png", "refs/shop.png"] and picture_of(ledger(w), "Vera") == "refs/vera.png"
    ok(capsys, "revert", w, last(w))  # the Undo of the sheet, undone: her sheet is the new one, the run's pictures are not touched
    assert picture_of(ledger(w), "Vera") == "refs/vera2.png"


def test_a_run_that_comes_back_never_takes_the_picture_of_one_who_shared_it(capsys, shot_world):
    w = shot_world  # Nora has Vera's picture; only Nora is in the run's shots
    rid = of(w)["jobs"][0]["refs"][0]["ref"]
    ok(capsys, "cast", w, "add", "Nora", "--about", "a client")
    ok(capsys, "guise", w, "set", "cast:Nora/g01", "--picture", rid)
    for sh in ("s05_sh010", "s05_sh020"):
        ok(capsys, "shot", w, "s05", "set", sh, "--cast", "Nora")
    before = sent(w)
    ok(capsys, "job", w, "s05", "remove", "j50")
    gone = last(w)
    ok(capsys, "cast", w, "set", "Vera", "--sheet", touch(w / "refs/vera2.png", "vera2"))
    ok(capsys, "cast", w, "set", "Nora", "--sheet", touch(w / "refs/nora2.png", "nora2"))
    ok(capsys, "revert", w, gone)
    assert sent(w) == before
