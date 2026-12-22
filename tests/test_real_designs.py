"""Designs that belong to a real, named game or world (real_designs.py): the mark, its source pictures, what a
conversation turn is refused, what everyone is refused, the revert, and the desk's reads and field ops."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_film_desk import cpdesk, ok, pdesk, put, refused as op_refused  # noqa: E402,F401
from test_fp_mcp import call, fp, mcp, refused, touch, world  # noqa: E402,F401
from test_targets import png  # noqa: E402

GAME = "Hollow Harbour"


@pytest.fixture
def w(tmp_path, monkeypatch, capsys):
    """A world with a cast member, a place, two library pictures and a sound; run(...) is the director's command."""
    monkeypatch.delenv(fp.PANEL_MARK, raising=False)
    p = tmp_path / "w"

    class World:
        path = p

        def run(self, cmd, *argv, turn=False):
            """(exit code, everything printed)"""
            capsys.readouterr()
            if turn:
                monkeypatch.setenv(fp.PANEL_MARK, "1")
            try:
                code = fp.main([cmd, str(p), *argv])
            finally:
                monkeypatch.delenv(fp.PANEL_MARK, raising=False)
            got = capsys.readouterr()
            return code or 0, got.out + got.err

        def ok(self, *argv, **kw):
            code, said = self.run(*argv, **kw)
            assert code == 0, said
            return said

        def no(self, *argv, **kw):
            before = (p / "production.json").read_bytes()
            code, said = self.run(*argv, **kw)
            assert code == 1 and said.startswith("error: ") and "Traceback" not in said, said
            assert (p / "production.json").read_bytes() == before
            return said

        @property
        def data(self):
            return json.loads((p / "production.json").read_text(encoding="utf-8"))

        def edit(self, change):
            led = self.data
            change(led)
            (p / "production.json").write_text(json.dumps(led), encoding="utf-8")

    x = World()
    p.mkdir()
    x.ok("init", "--title", "W")
    for n, rel in enumerate(("refs/a.png", "refs/b.png", "refs/sheet.png", "refs/other.png")):
        touch(p / rel, png(8 + n, 8))
    touch(p / "refs/s.wav", b"RIFF")
    for rel in ("refs/a.png", "refs/b.png", "refs/s.wav"):
        x.ok("ref", "add", str(p / rel))
    x.ok("cast", "add", "Wren", "--about", "a diver in a brass helmet", "--sheet", str(p / "refs/sheet.png"))
    x.ok("location", "add", "Pier", "--about", "a drowned pier")
    return x


def mark(w):
    w.ok("cast", "set", "Wren", "--real", GAME, "--real-refs", "r001,r002")
    w.ok("location", "set", "Pier", "--real", GAME)


def test_the_mark_and_its_pictures_are_kept_and_shown(w):
    mark(w)
    assert w.data["bible"]["cast"]["Wren"]["real"] == GAME
    assert w.data["bible"]["cast"]["Wren"]["real_refs"] == ["r001", "r002"]
    assert f"real {GAME}, real_refs r001, r002" in w.ok("cast", "list")
    w.ok("ref", "set", "r002", "--real", GAME, "--real-refs", "r001")
    assert f"real, from {GAME} (source pictures r001)" in w.ok("ref", "list")


@pytest.mark.parametrize("argv, says", [
    (("cast", "set", "Wren", "--about", "a knight in glass armour"), "Its description is not changed"),
    (("cast", "add", "Wren", "--about", "a knight in glass armour"), "Its description is not changed"),
    (("cast", "set", "Wren", "--about", ""), "Its description is not changed"),
    (("cast", "set", "Wren", "--height", "2 m", "--sheet", "refs/other.png"), "Its height and its sheet are not changed"),
    (("cast", "set", "Wren", "--real", ""), "Only the director changes where it is from"),
    (("cast", "set", "Wren", "--real", "Another Game"), "Only the director changes where it is from"),
    (("cast", "set", "Wren", "--real-refs", "r002"), "takes a source picture off it (r001)"),
    (("cast", "remove", "Wren"), "Only the director removes it"),
    (("location", "set", "Pier", "--about", "a glass pier"), "Its description is not changed"),
    (("location", "remove", "Pier"), "Only the director removes it"),
])
def test_a_turn_does_not_replace_a_real_design_and_the_director_does(w, argv, says):
    mark(w)
    said = w.no(*argv, turn=True)
    assert f"is a real design, from {GAME}." in said and says in said and "The director can change it by hand" in said
    w.ok(*argv)


def test_what_a_turn_may_do(w):
    w.ok("cast", "set", "Wren", "--about", "a diver in a green helmet", turn=True)  # not marked: as before
    w.ok("cast", "set", "Wren", "--real", GAME, "--real-refs", "r001", turn=True)  # it may mark one
    w.ok("cast", "set", "Wren", "--real-refs", "r001,r002", turn=True)  # and add a source picture
    w.ok("cast", "set", "Wren", "--colour", "teal", "--about", "a diver in a green helmet", turn=True)  # words unchanged
    w.ok("location", "set", "Pier", "--real", GAME, turn=True)
    w.ok("location", "fill", "Pier", str(w.path / "refs/other.png"), turn=True)  # the picture it is missing
    assert w.data["bible"]["locations"]["Pier"]["plate"] == "refs/other.png"
    assert "is not changed" in w.no("location", "set", "Pier", "--plate", "refs/sheet.png", turn=True)


def test_a_library_design(w):
    w.ok("ref", "set", "r002", "--about", "the brass helmet", "--real", GAME, "--real-refs", "r001")
    assert "Library r002 is a real design" in w.no("ref", "set", "r002", "--about", "a glass helmet", turn=True)
    assert "Only the director removes it" in w.no("ref", "remove", "r002", turn=True)
    w.ok("ref", "set", "r002", "--tags", "prop", "--prompt", "the helmet on a table", turn=True)
    w.ok("ref", "remove", "r002")


def test_source_pictures_are_pictures_of_a_named_source(w):
    assert "has source pictures and no source" in w.no("cast", "set", "Wren", "--real-refs", "r001")
    assert "r009 of Wren is not in the library" in w.no("cast", "set", "Wren", "--real", GAME, "--real-refs", "r009")
    assert "r003 is not a picture" in w.no("cast", "set", "Wren", "--real", GAME, "--real-refs", "r003")
    w.ok("ref", "want", "--kind", "image", "--about", "the pier")
    assert "r004 has no file yet" in w.no("cast", "set", "Wren", "--real", GAME, "--real-refs", "r004")
    assert "cannot be its own source picture" in w.no("ref", "set", "r001", "--real", GAME, "--real-refs", "r001")
    assert "keep it under 120" in w.no("cast", "set", "Wren", "--real", "x" * 121)
    assert "a control character" in w.no("cast", "set", "Wren", "--real", "x\x07")
    w.ok("cast", "set", "Wren", "--real", "x" * 120)
    assert "A state change takes only" in w.no("cast", "state", "Wren", "tested", "--evidence", "e", "--real", GAME)


def test_clearing_the_name_clears_the_pictures_and_a_source_picture_stays_while_named(w):
    mark(w)
    assert "Library r001 is a source picture of Wren; take it off there first." in w.no("ref", "remove", "r001")
    w.ok("cast", "set", "Wren", "--real", "")
    assert not {"real", "real_refs"} & set(w.data["bible"]["cast"]["Wren"])
    w.ok("ref", "remove", "r001")


def test_a_revert_is_held_to_the_same_rules(w):
    w.ok("cast", "set", "Wren", "--real", GAME, "--real-refs", "r001")
    n = json.loads(w.ok("history", "--json"))[0]["n"]
    w.ok("cast", "set", "Wren", "--real-refs", "r002")
    last = json.loads(w.ok("history", "--json"))[0]["n"]
    w.ok("ref", "remove", "r001")
    said = w.no("revert", str(last))
    assert "The source picture r001 of Wren is not in the library" in said
    assert n < last


def test_hand_edited_values_and_a_lost_picture_break_nothing(w):
    for real, refs in ((["x"], "r001"), (7, {"a": 1}), (None, [None, 3]), ("  ", ["r001"]), (GAME, ["gone", "gone"])):
        w.edit(lambda d: d["bible"]["cast"]["Wren"].update(real=real, real_refs=refs))
        w.ok("cast", "list")
        w.ok("status")
        w.ok("cast", "set", "Wren", "--colour", "teal")
    w.ok("cast", "set", "Wren", "--real-refs", "gone,r001")  # one named already may stay
    assert w.data["bible"]["cast"]["Wren"]["real_refs"] == ["gone", "r001"]
    w.edit(lambda d: d["bible"]["cast"].update(Empty=None))
    assert w.run("status")[0] == 0


# ---------------------------------------------------------------- a turn's own tool, and the desk
def test_the_turns_tool_passes_the_plain_reason_on(world):
    cfg, _, alpha, _, _ = world
    fp.main(["cast", str(alpha), "add", "Wren", "--about", "a diver", "--real", GAME])
    said = refused(cfg, "fp", ["cast", "alpha", "set", "Wren", "--about", "a knight"])
    assert f"Wren is a real design, from {GAME}." in said and "an invented design would stand in" in said
    text, err = call(cfg, "fp", ["cast", "alpha", "set", "Wren", "--colour", "teal"])
    assert not err, text


def test_the_desk_marks_shows_and_refuses(pdesk):
    d = pdesk
    touch(d.projects / "beta/refs/a.png", png(8, 8))
    ok(d, {"op": "ref.add", "file": "refs/a.png", "about": "the diver, from the game"})
    ok(d, {"op": "cast.set", "name": "Wren", "about": "a diver"})
    assert "has source pictures and no source" in op_refused(d, {"op": "cast.set", "name": "Wren", "real_refs": ["r001"]})
    ok(d, {"op": "cast.set", "name": "Wren", "real": GAME, "real_refs": ["r001"]})
    ok(d, {"op": "location.set", "name": "Pier", "about": "a pier", "real": GAME})
    a, m = (d.get(f"/api/projects/beta/{x}")[1] for x in ("assets", "model"))
    for rows in (a["cast"], m["cast"]):
        assert next((c["real"], c["real_refs"]) for c in rows if c["name"] == "Wren") == (GAME, ["r001"])
    assert next((x["real"], x["real_refs"]) for x in a["places"] if x["name"] == "Pier") == (GAME, [])
    assert next((x["real"], x["real_refs"]) for x in a["library"]) == ("", [])
    assert "is a source picture of Wren" in op_refused(d, {"op": "ref.remove", "id": "r001"})
    ok(d, {"op": "cast.set", "name": "Wren", "about": "a diver in a brass helmet"})  # the director, by hand
    ok(d, {"op": "cast.set", "name": "Wren", "real_refs": []})
    ok(d, {"op": "cast.set", "name": "Wren", "real": ""})


def test_while_a_turn_runs_the_page_does_not_change_a_real_design(pdesk, monkeypatch):
    d = pdesk
    ok(d, {"op": "cast.set", "name": "Wren", "about": "a diver", "real": GAME})
    ok(d, {"op": "cast.set", "name": "Ana", "about": "a sailor"})

    def busy():
        raise type(d.app).__init__.__globals__["HttpError"](409, "A turn is running.")
    monkeypatch.setattr(d.app, "refuse_during_turn", busy)
    for body in ({"op": "cast.set", "name": "Wren", "about": "x"}, {"op": "cast.set", "name": "Wren", "real": ""},
                 {"op": "cast.remove", "name": "Wren"}):
        assert put(d, body)[0] == 409, body
    ok(d, {"op": "cast.set", "name": "Wren", "colour": "teal"})
    ok(d, {"op": "cast.set", "name": "Ana", "about": "a sailor with one glove"})


def test_a_turn_is_told_the_source_and_its_pictures(pdesk):
    d = pdesk
    touch(d.projects / "beta/refs/a.png", png(8, 8))
    ok(d, {"op": "ref.add", "file": "refs/a.png"})
    ok(d, {"op": "cast.set", "name": "Wren", "about": "a diver", "real": GAME, "real_refs": ["r001"]})
    ok(d, {"op": "location.set", "name": "Pier", "about": "a pier", "real": GAME})
    L, base = d.app.load("beta")
    said = "\n".join(d.app.item_cast(L, "beta", base, "Wren")[1])
    assert f'a real design, from "{GAME}"' in said and "never write an invented one" in said and "refs/a.png" in said
    assert "none yet, ask for them" in "\n".join(d.app.item_location(L, "beta", base, "Pier")[1])
    assert "a source picture of" in "\n".join(d.app.item_library(L, "beta", base, "r001")[1])
