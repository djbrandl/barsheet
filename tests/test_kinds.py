"""One data model: every kind, state, act and field is said once (core/kinds.py), the pages have it as it is, and what a page or
the ledger uses of it is in it. And where things stand (core/standing.py), which everything else reads."""
import ast
import json
import re

import pytest

from world_file import read_world  # noqa: E402
from test_film_desk import ok, pdesk, refused, server  # noqa: E402,F401
from test_forks import p, run  # noqa: E402,F401
from test_one_press import last  # noqa: E402
from test_targets import REPO, fp, load, touch  # noqa: E402

from film_production import cut_reel  # noqa: E402
from film_production.core import cut, cuts, kinds, standing  # noqa: E402
from film_production.desk import film_file  # noqa: E402

JS = REPO / "scripts/film_production/desk/static/js"
PAGES = [f for f in [*JS.glob("*.js"), *JS.glob("views/*.js")] if f.name != "schema.js"]


# --------------------------------------------------------------------------- the table and what uses it
def test_the_pages_have_the_table_as_it_is():
    assert (JS / "schema.js").read_text(encoding="utf-8") == kinds.as_js(), "run: python -m film_production.core.kinds"


def test_every_kind_state_act_and_field_is_whole():
    drawn = set(re.findall(r'^  (\w+): "M', (JS / "icons.js").read_text(encoding="utf-8"), re.M))
    assert {i for _, _, i, _ in kinds.KINDS.values()} | {i for _, i in kinds.ACTS.values()} <= drawn
    assert set(kinds.STATES) <= set(kinds.KINDS)
    assert set(kinds.FIELDS) - set(kinds.KINDS) == {"text"}  # what every version of a text has
    assert {m for v in kinds.STATES.values() for _, m in v.values()} == set(kinds.MARKS)  # each is explained, and none is explained for nothing
    assert all(s in kinds.STATES[k] and i in drawn for k, v in kinds.DRAWN.items() for s, i in v.items())
    assert list(kinds.ACTS)[-1] == "remove"  # the last row of every menu


def test_a_page_names_no_act_field_or_state_that_is_not_in_the_table():
    wrong = []
    for f in PAGES:
        src = f.read_text(encoding="utf-8")
        wrong += [(f.name, a) for a in re.findall(r'(?<![\w.])act\("(\w+)"', src) if a not in kinds.ACTS]
        wrong += [(f.name, k, x) for k, x in re.findall(r'fieldOf\("(\w+)", "(\w+)"\)', src) if x not in kinds.FIELDS.get(k, {})]
        states = {s for v in kinds.STATES.values() for s in v}
        wrong += [(f.name, s) for said in re.findall(r'\bisIn\([^,()]*(?:\([^()]*\))?,((?: ?"\w+",?)+)\)', src) for s in re.findall(r'"(\w+)"', said) if s not in states]
    assert not wrong


def test_amber_is_only_what_asks():
    """A notice has its own look (.warn); a page colours nothing amber by hand."""
    assert not [f.name for f in PAGES if re.search(r'["\s`]amber["\s`]', f.read_text(encoding="utf-8"))]


def test_a_code_is_shown_in_no_dialogs_title():
    wrong = [(f.name, m) for f in PAGES for m in re.findall(r'(?:formDialog\(ctx, |title: )(`[^`]*\$\{(?:\w+\.)?(?:id|scene|item|jid|sid)\}[^`]*`)', f.read_text(encoding="utf-8"))]
    assert not wrong


def test_every_state_that_is_worked_out_is_one_of_its_kind(pdesk):
    for world in ("alpha", "beta"):
        names = pdesk.get(f"/api/projects/{world}")[1]["names"]
        for key, x in names.items():
            kind = key.split(":")[0]
            assert kind in kinds.KINDS, key
            assert "state" not in x or x["state"] in kinds.STATES[kind], (key, x)
            assert ("state" in x) is (kind in kinds.STATES), (key, x)


# --------------------------------------------------------------------------- where things stand
def needs(p, live=None):
    L = fp.Ledger(str(p)).load()
    t = standing.Things(fp, L, live)
    return t, t.needs(L.data["films"][0])


def test_a_run_that_is_lined_up_is_still_to_be_started_and_one_being_made_is_not(p):
    run(p, "take", "j1", "1", "remove")
    first = lambda live: next((n for n in needs(p, live)[1] if n.key == "job:j1"), None)
    assert first(None).act == "start"
    up = first({"j1": ("queued", "")})
    assert up.act == "start" and up.words.endswith("is queued and not started")
    assert first({"j1": ("going", "")}) is None
    t = needs(p, {"j1": ("queued", "")})[0]
    assert t.coming(t.data["scenes"]) == [] and t.scene(t.data["scenes"][0]) != "going"


def test_a_scene_whose_run_failed_says_so_also_after_the_desk_was_closed(p):
    run(p, "take", "j1", "1", "remove")
    led = load(p)
    led["scenes"][0]["jobs"][0]["takes"] = [{"n": 3, "path": "jobs/j1/take_3.json", "verdict": "pending"}]
    (p / "production.json").write_text(json.dumps(led), encoding="utf-8")
    t, ns = needs(p)
    assert t.scene(t.data["scenes"][0]) == "failed" and ns[0].act == "look"


def test_a_world_with_no_film_asks_for_one(tmp_path):
    w = tmp_path / "w"
    run(w, "init", "--title", "W")
    L = fp.Ledger(str(w)).load()
    L.data["films"] = []
    assert standing.Things(fp, L).next_of_world().words == "It has no film yet"


def test_fixed_words_are_in_use_where_a_run_shows_whom_they_are_for(p):
    run(p, "cast", "add", "Nobody", "--about", "x")
    run(p, "lock", "add", "--kind", "voice", "--owner", "Nobody", "--text", "low")
    run(p, "lock", "add", "--kind", "lens", "--text", "35 mm")
    book = needs(p)[0].book()
    assert (book["lock:K001"]["state"], book["lock:K002"]["state"]) == ("not_in_use", "in_use")


# --------------------------------------------------------------------------- once more, of what a world and a scene hold
def test_a_line_a_character_and_a_place_are_copied(pdesk):
    d = pdesk
    led = lambda: read_world(d.projects / "beta")
    sid = led()["scenes"][0]["id"]
    ok(d, {"op": "cast.set", "name": "Mara", "about": "tall"})
    ok(d, {"op": "cast.state", "name": "Mara", "state": "locked"})
    assert [ok(d, {"op": "cast.copy", "name": n})["change"]["item"] for n in ("Mara", "Mara", "Mara 2")] == ["cast:Mara 2", "cast:Mara 3", "cast:Mara 4"]
    assert led()["bible"]["cast"]["Mara 2"]["about"] == "tall" and "state" not in led()["bible"]["cast"]["Mara 2"]
    ok(d, {"op": "location.set", "name": "Quay", "about": "wet"})
    assert ok(d, {"op": "location.copy", "name": "Quay"})["change"]["item"] == "location:Quay 2"
    for text in ("One.", "Two."):
        ok(d, {"op": "line.add", "scene": sid, "who": "Mara", "text": text, "at": 1})
    first = led()["scenes"][0]["lines"][-2]["id"]
    item = ok(d, {"op": "line.copy", "scene": sid, "id": first})["change"]["item"]
    lines = led()["scenes"][0]["lines"]
    assert [x["text"] for x in lines[-3:]] == ["One.", "One.", "Two."] and item == f"line:{sid}/{lines[-2]['id']}" and lines[-2]["at_s"] is None
    assert len({x["id"] for x in lines}) == len(lines)
    refused(d, {"op": "cast.copy", "name": "Nemo"})


def test_a_beat_of_a_list_typed_by_hand_can_be_changed(pdesk):
    """No line of it is marked as Claude's: the mark a change is made over is there all the same."""
    d = pdesk
    ok(d, {"op": "scene.add", "sid": "s77", "name": "New", "film": "f01"})
    ok(d, {"op": "beat.first", "scope": "s77", "kind": "beats", "text": "A door."})

    def beats():
        sc = next(s for s in d.get("/api/projects/beta/storyboard?film=f01")[1]["scenes"] if s["id"] == "s77")
        return sc["rungs"]["beats"], [b["text"] for b in sc["beats"]]
    at, _ = beats()
    ok(d, {"op": "beat.add", "scope": "s77", "kind": "beats", "v": at["v"], "base": at["seen"], "after": 1, "text": "A key."})
    at, words = beats()
    assert words == ["A door.", "A key."]
    ok(d, {"op": "beat.move", "scope": "s77", "kind": "beats", "v": at["v"], "base": at["seen"], "n": 2, "step": "earlier"})
    assert beats()[1] == ["A key.", "A door."]


# --------------------------------------------------------------------------- the cut, and the film as a file
def scene(*ranges, takes, **held):
    sc = {"id": "s01", "film": "f01", "shots": [{"id": f"s01_{n}", "range_s": [a, b]} for n, a, b in ranges],
            "jobs": [{"id": j, "shots": [f"s01_{n}" for n, _ in of], "takes": [{"n": 1, "verdict": "approved", "path": f"{j}.mp4",
                      "made_with": {"shots": [{"id": f"s01_{n}", "length_s": s} for n, s in of]}}]} for j, of in takes.items()], **held}
    data = {"films": [{"id": "f01"}], "scenes": [sc]}
    cuts.migrate(data)
    return data, sc


def test_a_shot_plays_no_longer_than_it_was_filmed_and_a_shorter_one_ends_sooner():
    data, sc = scene(("a", 0, 8), ("b", 8, 11), takes={"j1": [("a", 5)], "j2": [("b", 3)]})
    length = lambda: [s["range_s"] for s in cut.arranged(data, sc, sc["shots"])]
    assert length() == [[0, 5], [5, 8]]
    sc["shots"][0]["range_s"], sc["shots"][1]["range_s"] = [0, 2], [2, 5]
    assert length() == [[0, 2], [2, 5]]


def test_an_older_shots_take_stays_on_the_cut_when_a_length_differs_from_the_plan():
    runs = {"j1": [("a", 5)], "old": [("z", 4)]}
    data, sc = scene(("a", 0, 8), takes=runs)
    older = [{"id": "s01_z", "range_s": [10, 14]}]
    jobs = lambda: [x["job"]["id"] for x in cut.lay(data, sc, sc["shots"], older)]
    assert jobs() == ["j1", "old"]
    data, sc = scene(("a", 0, 8), takes=runs, cut_order=["a"])  # arranged by hand: it plays alone
    assert jobs() == ["j1"]


def test_the_films_song_goes_on_from_where_the_scenes_before_have_brought_it(p, monkeypatch):
    L = fp.Ledger(str(p)).load()
    first, second = fp.film_scenes(L.data, L.data["films"][0])[:2]
    L.data["films"][0]["song"] = {"path": "song.mp3", "sha1": "x", "label": "Song", "seconds": 60, "gain_db": -6}
    monkeypatch.setattr(cut, "played_s", lambda data, sc, p, planned: 3.0)
    (song,) = [x for x in fp.scene_sounds(L, second) if x.get("film_song")]
    assert (song["in_s"], song["gain_db"]) == (3 * len(first["shots"]), -6)


@pytest.fixture
def filmed(p, monkeypatch):
    """A film whose encoder writes the words it is given, and no ffmpeg."""
    monkeypatch.setattr(film_file, "tools", lambda: (["ffmpeg"], ["ffprobe"]))
    monkeypatch.setattr(film_file.review_run, "probe", lambda cmd, f: {"duration": 5.0, "sound": True, "size": (854, 480)})
    monkeypatch.setattr(cut_reel, "commands", lambda ff, c, cap, n, out, full=None, captions=False: ([["x", str(out)]], {}))
    monkeypatch.setattr(film_file, "HELD_S", 0.1)
    files = film_file.FilmFiles()
    monkeypatch.setattr(files, "_encode", lambda cmd, folder: (touch(__import__("pathlib").Path(cmd[1]), b"film") and 0, ""))
    monkeypatch.setattr(film_file.threading, "Thread", lambda target, args, daemon: type("T", (), {"start": lambda self: target(*args)})())
    return files


def test_a_film_is_saved_and_says_when_the_cut_has_changed_since(p, filmed):
    see = lambda: (lambda L: filmed.view(L, L.data["films"][0]))(fp.Ledger(str(p)).load())
    make = lambda: (lambda L: filmed.make(L, L.data["films"][0]))(fp.Ledger(str(p)).load())
    with pytest.raises(film_file.NoFilm, match="No version is in the cut yet"):
        make()
    run(p, "take", "j1", "1", "approve")
    assert see()["state"] == "none"
    make()
    now = see()
    assert (now["state"], now["path"], now["changed"]) == ("ready", "cut/f01.mp4", False) and (p / "cut/f01.mp4").read_bytes() == b"film"
    run(p, "project", "set", "--fps", "25")  # what a new film starts with
    assert see()["changed"] is False
    run(p, "film", "set", "f01", "--fps", "25")
    assert see()["changed"] is True


def test_a_film_that_is_open_in_a_player_is_said_and_stays(p, filmed, monkeypatch):
    run(p, "take", "j1", "1", "approve")
    touch(p / "cut/f01.mp4", b"before")
    monkeypatch.setattr(film_file.files_, "place", lambda part, to, real=film_file.files_.place: (_ for _ in ()).throw(PermissionError()) if to.name == "f01.mp4" else real(part, to))
    L = fp.Ledger(str(p)).load()
    filmed.make(L, L.data["films"][0])
    said = filmed.view(L, L.data["films"][0])
    assert said["state"] == "failed" and "is open somewhere" in said["said"]
    assert [f.name for f in (p / "cut").iterdir()] == ["f01.mp4"] and (p / "cut/f01.mp4").read_bytes() == b"before"


def test_every_step_is_said_once_and_everything_made_on_the_way_has_one():
    steps = set(kinds.STEP_NAMES)
    assert set(kinds.RUNG_STEP.values()) | set(kinds.KIND_STEP.values()) <= steps and set(kinds.WAS_STEP.values()) <= steps
    assert not set(kinds.WAS_STEP) & steps and set(kinds.KIND_STEP) - {"timeline", "ref"} <= set(kinds.KINDS)


def test_how_things_stand_to_each_other_is_worded_by_the_model_alone():
    rows = [m for f in PAGES for m in re.findall(r"links\(\[(?!LINKS\.|_)([^\n]{0,40})", f.read_text(encoding="utf-8")) if f.name != "thing.js"]
    assert rows == []
    for of in kinds.LINKS.values():
        assert set(of) <= set(kinds.KINDS) | {"cut"}


def test_no_page_hides_the_words_of_the_acts_behind_a_name_of_its_own():
    """act() words a button and draws its icon: a parameter or a variable of that name in a file that uses it breaks its buttons."""
    ours = [f for f in PAGES if re.search(r'^import \{[^}]*\bact\b[^}]*\} from "[./]+icons\.js"', f.read_text(encoding="utf-8"), re.M)]
    own = re.compile(r"\b(?:const|let|var) act\b|\(act, |, act\) =>|\(act\) =>|, act(?: = \w+)? \}(?: = \{\})?\) (?:\{|=>)")
    assert len(ours) > 20 and [(f.name, m[0]) for f in ours for m in own.finditer(f.read_text(encoding="utf-8"))] == []
