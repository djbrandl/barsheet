"""Tests for the desk's jump box and its keys: what GET /api/find lists (desk/finder.py), and the page's own code for
what a word finds, where it goes (jump.js) and when a key counts (keys.js), run in node."""
from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from test_film_desk import REPO, desk, fp, touch  # noqa: F401  (desk is a fixture)

NODE = pytest.mark.skipif(shutil.which("node") is None, reason="node runs the page's own code; it is not on this machine")


def run(*argv) -> None:
    assert fp.main([str(a) for a in argv]) in (0, None)


def edit_ledger(proj, change) -> None:
    path = proj / "production.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def world(desk, name="alpha") -> dict:  # noqa: F811
    code, got, _ = desk.get("/api/find")
    assert code == 200
    return next(w for w in got["worlds"] if w["name"] == name)


def two_films(p) -> None:
    """alpha with a second film and scene, two scripts, two plans, two sets of references and a board."""
    run("film", p, "add", "--title", "The Hall, Later")
    run("scene", p, "add", "s02", "--name", "Years on", "--film", "f02")
    run("shot", p, "s01", "add", "sh010", "--range", "0", "2")
    for v in ("one", "two"):
        run("art", p, "film:f01", "script", "add", touch(p / f"script_{v}.md", f"# {v}\n"))
        run("art", p, "s01", "refs", "add", touch(p / f"refs/s01/{v}/a.png").parent)
    run("art", p, "s01", "plan", "add", touch(p / "plan_two.md", "two\n"))
    run("art", p, "sh010", "board", "add", touch(p / "boards/sh010.png"))


def test_find_lists_every_kind_of_thing_in_a_world(desk):  # noqa: F811
    two_films(desk.alpha)
    w = world(desk)
    assert (w["title"], w["error"], [f["id"] for f in w["films"]]) == ("Alpha Film", None, ["f01", "f02"])
    got = {}
    for x in w["items"]:
        name = x.get("name") if x["kind"] in ("cast", "place") else x.get("id")
        if x["kind"] == "take":
            name = (x["take"]["job"], x["take"]["n"], x["verdict"], x["film"])
        if x["kind"] == "version":
            name = (x["review"]["scope"], x["rung"], x["review"]["v"], x["current"], x["file"] and x["file"]["name"])
        got.setdefault(x["kind"], []).append(name)
    assert got["film"] == ["f01", "f02"] and got["scene"] == ["s01", "s02"] and got["shot"] == ["sh010"]
    assert got["job"] == ["j_a", "j_old"] and got["cast"] == ["Bronson", "Zed"] and got["place"] == ["Hall"]
    assert got["take"] == [("j_a", 1, "pending", "f01"), ("j_a", 2, "rejected", "f01")]
    assert got["version"] == [                               # the newest first; a file only where the page shows no older one
        ("film:f01", "script", "v2", True, None), ("film:f01", "script", "v1", False, None),
        ("s01", "beats", "v1", True, None), ("s01", "plan", "v2", True, None), ("s01", "plan", "v1", False, "plan.md"),
        ("s01", "stills", "v1", True, None), ("s01", "blockout", "v1", True, None),
        ("s01", "refs", "v2", True, None), ("s01", "refs", "v1", False, None),
        ("sh010", "board", "v1", True, None), ("j_a", "prompt", "v1", True, None)]


def test_find_reads_odd_values_a_missing_file_and_names_a_world_it_cannot_read(desk):  # noqa: F811
    two_films(desk.alpha)
    (desk.alpha / "plan.md").unlink()

    def odd(data):
        data["title"] = 7
        data["bible"]["cast"]["Zed"] = None
        data["bible"]["locations"] = None
        data["scenes"][0]["name"] = None
        data["scenes"][0]["jobs"][0]["takes"].append({"path": None})
        data["scenes"][0]["artifacts"]["stills"]["versions"].insert(0, {"path": 5})

    edit_ledger(desk.alpha, odd)
    broken = desk.projects / "broken"
    broken.mkdir()
    (broken / "production.json").write_text("{ half a ledger", encoding="utf-8")
    w = world(desk)
    assert (w["title"], w["error"]) == ("alpha", None)
    plan = next(x for x in w["items"] if x.get("rung") == "plan" and not x["current"])
    assert plan["file"]["exists"] is False
    b = world(desk, "broken")
    assert b["items"] == [] and b["error"] and "Traceback" not in b["error"]


@NODE
def test_a_word_finds_the_thing_and_its_address_opens_its_page(desk, tmp_path):  # noqa: F811
    two_films(desk.alpha)
    edit_ledger(desk.alpha, lambda d: d["bible"]["cast"].update({"Zoë/Ann #1": {}}))
    run("init", desk.projects / "beta", "--title", "Beta")
    run("scene", desk.projects / "beta", "add", "s01", "--name", "One")
    worlds = desk.get("/api/find")[1]["worlds"]
    out = page_code(tmp_path, """
      const { entriesOf, rank } = await import('./js/jump.js');
      const find = (here, q) => rank(entriesOf(DATA, here), q).map((e) => [e.kind, e.name, e.href, !!e.file]);
      const f1 = { project: 'alpha', film: 'f01' };
      out({
        cast: find(f1, 'zoe'), take: find(f1, 'take 2 j_a')[0], script: find(f1, 'script v1')[0], plan: find(f1, 'plan v1')[0],
        refs: find(f1, 'reference v1')[0], board: find(f1, 'board')[0], prompt: find(f1, 'prompt')[0],
        hall: find(f1, 'hall').map((x) => x[1]), one: [f1, { project: 'beta', film: 'f01' }].map((here) => find(here, 'one')[0][2]),
        castFromF2: find({ project: 'alpha', film: 'f02' }, 'bronson')[0][2], castFromHome: find({}, 'bronson')[0][2],
        kindWord: find(f1, 'scene years').map((x) => x[1]), none: find(f1, 'zzz'), marks: find(f1, '  “zed” ')[0][1],
        all: find(f1, ' ').length, noFilm: entriesOf([{ name: 'w', title: 'w', films: [], items: [
          { kind: 'scene', id: 's9', name: null, film: null }, { kind: 'cast', name: 'Al' },
          { kind: 'take', take: { job: 'j', n: 1 }, scene: 's9', film: null }] }]).map((e) => [e.name, e.href]),
      });
    """, worlds)
    at = "#/p/alpha/f/f01/"
    assert out["cast"] == [["Cast", "Zoë/Ann #1", at + "assets/cast%3AZo%C3%AB%2FAnn%20%231", False]]
    assert out["take"] == ["Take", "Take 2 of j_a", at + "pick/j_a/2", False]
    assert out["script"] == ["Version", "Script v1", at + "script/script%3Av1", False]
    assert out["plan"] == ["Version", "Plan v1", at + "storyboard/s01", True]
    assert out["refs"] == ["Version", "Reference set v1", at + "assets/rung%3As01%2Frefs%40v1", False]
    assert out["board"][2] == at + "storyboard/s01/sh010" and out["prompt"][2] == at + "shots/j_a"
    assert out["hall"][0] == "Hall" and "The Hall, Later" in out["hall"]
    assert out["one"] == [at + "storyboard/s01", "#/p/beta/f/f01/storyboard/s01"]    # the same name: the open world first
    assert out["castFromF2"].startswith("#/p/alpha/f/f02/assets/") and out["castFromHome"].startswith(at)
    assert out["kindWord"] == ["Years on"] and out["none"] == [] and out["marks"] == "Zed"
    assert out["all"] == sum(len(w["items"]) for w in worlds)
    assert out["noFilm"] == [["s9", "#/p/w"], ["Al", "#/p/w"], ["Take 1 of j", "#/p/w"]]


@NODE
def test_a_key_counts_only_outside_a_field_and_without_a_modifier(tmp_path):
    out = page_code(tmp_path, """
      const { actOf, targetOf } = await import('./js/keys.js');
      const el = (tagName) => ({ tagName, isContentEditable: false });
      const press = (key, more = {}) => actOf({ key, target: el('DIV'), ...more });
      out({
        acts: ['a', 'R', 'n', 'p', 'j', 'x', 'Enter', ' '].map((k) => press(k)),
        fields: ['INPUT', 'TEXTAREA', 'SELECT'].map((t) => press('a', { target: el(t) })),
        editable: press('a', { target: { tagName: 'DIV', isContentEditable: true } }),
        held: press('a', { repeat: true }), taken: press('a', { defaultPrevented: true }), composing: press('a', { isComposing: true }),
        mods: ['ctrlKey', 'metaKey', 'altKey'].map((m) => press('r', { [m]: true })),
        target: [targetOf(['x', 'y'], 'y', false), targetOf(['x'], null, false), targetOf(['x', 'y'], null, false), targetOf(['x'], null, true)],
      });
    """)
    assert out["acts"] == ["approve", "reject", "next", "previous", "jump", None, None, None]
    assert out["fields"] == [None] * 3 and out["mods"] == [None] * 3
    assert [out[k] for k in ("editable", "held", "taken", "composing")] == [None] * 4
    assert out["target"] == ["y", "x", None, None]      # the chosen one is gone: the only one left is not ruled in its place


def page_code(tmp_path, code: str, data=None) -> dict:
    """What the page's own modules answer: `code` calls out(value) once; DATA holds `data`."""
    shutil.copytree(REPO / "scripts/film_production/desk/static/js", tmp_path / "page/js")
    (tmp_path / "page/package.json").write_text('{"type": "module"}', encoding="utf-8")
    (tmp_path / "page/data.json").write_text(json.dumps(data), encoding="utf-8")
    head = """
      import { readFileSync } from 'node:fs';
      globalThis.location = { origin: 'http://127.0.0.1', hash: '' };
      const DATA = JSON.parse(readFileSync('data.json', 'utf-8'));
      const out = (x) => console.log(JSON.stringify(x));
    """
    got = subprocess.run(["node", "--input-type=module", "-e", head + code], cwd=tmp_path / "page",
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert got.returncode == 0, got.stderr
    return json.loads(got.stdout)


@NODE
def test_an_idea_is_written_only_from_a_story_read_of_this_clip(tmp_path):
    read = {"by": "gemini", "brief": "arc", "verified": True, "stale": False, "id": "R1"}
    given = [None, [read], [read, {**read, "verified": False, "id": "R2"}], [{**read, "verified": False}], [{**read, "stale": True}],
             [{**read, "brief": "review"}]]
    code = """const { storyRead, readTrouble } = await import('./js/clipidea.js');
out(DATA.map((x) => [(storyRead(x) || {}).id || null, readTrouble(x)]));"""
    got = page_code(tmp_path, code, given)
    assert got[0] == got[5] == [None, ""] and got[1] == ["R1", ""] and got[2][0] == "R1"
    assert got[3][0] is None and "nothing in its answer shows that it opened the clip" in got[3][1]
    assert got[4][0] is None and "file changed since" in got[4][1]


@NODE
def test_the_words_for_a_picture_say_before_the_press_what_becomes_of_the_present_ones(tmp_path):
    code = "const { fits } = await import('./js/describe.js'); out(DATA.map(([a, b]) => fits(a, b)));"
    new, over, long, one, two, blank = page_code(tmp_path, code, [["A hall.", ""], ["A hall.", "old"], ["x" * 700, "old"], ["x" * 601, ""], ["x  " * 300, ""], ["  ", ""]])
    assert not new["hold"] and "become its description" in new["words"] and not over["hold"] and "Undo puts that one back" in over["words"]
    assert long == {"words": "Too long to save: take out 100 characters.", "hold": True} and one["words"].endswith("take out 1 character.")
    assert not two["hold"] and blank["hold"]  # counted as fp keeps it: one space for several


@NODE
def test_the_list_before_a_press_reads_as_a_person_would_put_it(tmp_path):
    q = {"key": "take:j/2", "brief_kind": "review", "total_size": "2.4 MB", "not_sent": ["Bo has no sheet yet"], "time": "no run yet",
         "files": [{"name": "jobs/j/take_2.mp4", "size": "2.0 MB"}, {"name": "cast/ana.png", "size": "400 KB", "shows": "the sheet of Ana", "proxy": True}]}
    code = """const { asks, comesBack } = await import('./js/reviewpanel.js');
out(DATA.map((q) => [asks(q, "Ana's sheet"), comesBack(q)]));"""
    facts, words, story, cut = page_code(tmp_path, code, [q, {**q, "key": "cast:Ana", "brief_kind": "describe"}, {**q, "key": "library:r2", "brief_kind": "arc"},
                                                          {**q, "key": "film:f01", "cut": {"length": "00:20.0"}}])
    assert facts == ["Gemini looks at Ana's sheet and lists facts, no judgment", "A report with the item, and each fact it lists on its shot"]
    assert words[0] == "Gemini puts Ana's sheet into words" and "nothing is saved until" in words[1]
    assert "as a story" in story[0] and "the whole cut" in cut[0] and "Cut page" in cut[1]


@NODE
def test_only_a_description_of_the_picture_as_it_is_now_is_offered(tmp_path):
    ok = {"by": "gemini", "brief": "describe", "verified": True, "stale": False, "id": "R1", "words": "A stone hall."}
    given = [None, [ok], [ok, {**ok, "id": "R2", "verified": False}], [{**ok, "stale": True}], [{**ok, "words": ""}], [{**ok, "brief": "review"}]]
    code = """const { described, standing } = await import('./js/describe.js');
out([...DATA.map((x) => { const d = described(x); return [d.read && d.read.id, d.why]; }), standing('Ana', { real: 'Doom' }), standing('Ana', {})]);"""
    got = page_code(tmp_path, code, given)
    assert got[0] == got[5] == [None, ""] and got[1] == ["R1", ""]
    assert got[2][0] == "R1" and "nothing in its answer shows that it opened" in got[2][1]
    assert got[3][0] is None and "changed since" in got[3][1] and got[4][0] is None and "without a description" in got[4][1]
    assert "from Doom" in got[6] and got[7] == ""
