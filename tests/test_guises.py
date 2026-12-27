"""The looks of a character, a place and a prop (core/guises.py): a picture in use held by its library id, a ledger from before, and
undoing what was done before."""
from __future__ import annotations

import copy
import json

import pytest

from test_film_production import init, ledger, ok, proj, run, touch  # noqa: F401  (proj is a fixture)
from world_file import picture_of

from film_production import fp  # noqa: E402
from film_production.core import guises  # noqa: E402


def old_shape(world, sha1=True):
    """The ledger as it was written before looks: the picture as a path on the character or the place, its library entry beside it, and
    the same in its history."""
    f = world / fp.LEDGER
    data = json.loads(f.read_text(encoding="utf-8"))
    lib = {x["id"]: x for x in data.get("library") or []}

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
    assert len(guises.migrate(data)) == 1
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
