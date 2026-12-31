"""A video as the start of a film (clip_shots.py, fp from-clip, and the desk's side of it): its shots, what a reader is asked, its answer checked, and the scenes and shots it
becomes as one change. ffmpeg is the real one; the readings are written here."""
from __future__ import annotations

import json
import shutil
from types import SimpleNamespace

import pytest
from test_blockout3d_chat import desk  # noqa: F401
from test_blockout3d_desk import press
from test_clip_layout import film
from test_film_desk import fp, touch
from test_pictures_page import NODE, page  # noqa: F401  (page is a fixture)
from film_production import clip_shots as cs, review_run

pytestmark = pytest.mark.skipif(not all(map(shutil.which, ("ffmpeg", "ffprobe"))), reason="ffmpeg is not on this PC")
SHOTS, SET, CLIP = "/api/projects/alpha/film-shots", "/api/projects/alpha/set", "/api/projects/alpha/blockout3d/clip"
READ = {"people": [{"id": "a", "name": "Man, in red", "looks": "tall, a red coat"}, {"id": "b", "name": "Guard", "looks": "a grey uniform"}, {"id": "no way", "name": "Nobody"}],
        "places": [{"id": "gate", "name": "City Gate", "looks": "a stone gate at dusk"}],
        "scenes": [{"from": 1, "to": 2, "name": "At the Gate", "place": "gate", "purpose": "{a} is let in"}, {"from": 3, "to": 3, "name": "Inside", "place": "nowhere", "purpose": ""}],
        "shots": [{"n": 1, "what": "{a} walks up to {b}", "beat": "He has no pass", "size": "wide", "move": "push in", "people": ["a", "b", "x"]},
                  {"n": 2, "what": "{b} steps aside", "beat": "", "size": "huge", "move": "wobble", "people": ["b"]},
                  {"n": 3, "what": "{a} stands in a square", "beat": "He is in", "size": "ews", "move": "HOLD", "people": ["a"]}, {"n": 9, "what": "nothing"}]}


@pytest.fixture
def video(desk):  # noqa: F811
    """The desk with a video of three shots in its library, and a film with nothing in it: (desk, the video's id, the film's, a function that files a reading as Gemini's report)."""
    d = desk
    film(d.alpha / "refs/reel.mp4", (2, 1, 2))
    for argv in (["ref", str(d.alpha), "add", "refs/reel.mp4", "--tags", "reference"], ["film", str(d.alpha), "add", "--title", "From a video"]):
        assert fp.main(argv) == 0
    data = d.app.load("alpha")[0].data
    rid, fid, count = next(e["id"] for e in data["library"] if "reel" in json.dumps(e)), data["films"][-1]["id"], iter(range(1, 99))

    def read(said=READ, bounds=(0, 2, 3, 5)):
        n = next(count)
        rows = "".join(cs.SHOT_LINE.format(n=i, a=a, b=b) + "\n" for i, (a, b) in enumerate(zip(bounds, bounds[1:]), 1))
        touch(d.alpha / f"reviews/shots{n}.md", (f"# Gemini review\n\n- brief: shots\n- read check: matches ffprobe for every file\n\n## Brief\n\n{rows}\n## Gemini's report\n\n"
              f"FILE CHECK: reel.mp4: duration 5 s, sound no\n```json\n{json.dumps(said)}\n```\n").encode())
        assert fp.main(["report", str(d.alpha), "add", "--item", f"library:{rid}", "--by", "gemini", "--file", f"reviews/shots{n}.md", "--of", "refs/reel.mp4", "--brief", "shots"]) == 0
    return SimpleNamespace(d=d, rid=rid, fid=fid, read=read)


def look(c, **body):
    return press(c.d, SHOTS, {"clip": c.rid, **body})[:2]


def make(c, plan, fid=None):
    return press(c.d, SET, {"op": "film.from_clip", "fid": fid or c.fid, "plan": plan})[:2]


def ledger(c) -> dict:
    return c.d.app.load("alpha")[0].data


def plan(c, **more) -> dict:
    return {"clip": c.rid, "cast": [{"name": "Rook", "about": "tall, a red coat"}], "places": [{"name": "City Gate", "about": "a stone gate"}],
            "scenes": [{"name": "At the Gate", "purpose": "Rook is let in", "place": "City Gate",
                        "shots": [{"from": 0, "to": 2, "action": "Rook walks up to Zed", "beat": "Rook has no pass", "size": "wide", "move": "push in", "cast": ["Rook", "zed"], "hand": ["action"]},
                                  {"from": 2, "to": 3, "action": "Zed steps aside", "beat": "", "size": "", "move": "", "cast": ["Zed"]}]},
                       {"name": "Inside", "shots": [{"from": 3.5, "to": 5, "action": "", "beat": "He is in", "cast": []}]}], **more}


def test_a_video_is_cut_into_its_shots_with_a_picture_of_each(video):
    status, it = look(video)
    assert status == 200 and it["bounds"] == [0, pytest.approx(2, abs=0.05), pytest.approx(3, abs=0.05), pytest.approx(5, abs=0.05)] and it["read"] is None and it["over"] == 0
    assert [bool(s["scene"]) for s in it["shots"]] == [True, False, False] and all(s["still"]["exists"] and s["still"]["url"] and s["action"] == "" for s in it["shots"])
    folder = cs.folder_of(video.d.alpha, video.rid)
    was = {f.name for f in folder.iterdir()}
    assert look(video)[1]["shots"] == it["shots"] and {f.name for f in folder.iterdir()} == was  # made once
    status, other = look(video, cuts=[0, 1, 3, 5])
    assert status == 200 and other["bounds"][:2] == [0, 1] and len(other["shots"]) == 3
    for bad in ([], [2, 1], [0, 99, 100], "0, 2", [0, True]):
        assert look(video, cuts=bad)[0] == 400
    assert look(video)[1]["bounds"] == other["bounds"]
    assert press(video.d, SHOTS, {"clip": "R999"})[0] == 400


def test_the_request_names_every_shot_and_goes_with_the_sheets(video):
    look(video)
    L = video.d.app.load("alpha")[0]
    item = review_run.resolve(L, f"library:{video.rid}")
    sheets = review_run.sheets_of(L, item)
    assert len(sheets) == 1 and sheets[0][0].is_file()
    words = "\n".join(cs.asks(item.ctx["clip"], "reel.mp4", {sheets[0][0].name: "sheet_1.jpg"}))
    assert len(cs.SHOT_READ.findall(words)) == 3 and "- sheet_1.jpg: shots 1 to 3" in words


def test_only_what_holds_of_a_reading_is_kept():
    got = cs.reading(f"Here it is\n```json\n{json.dumps(READ)}\n```", [0, 2, 3, 5])
    assert list(got["people"]) == ["a", "b"] and got["people"]["a"]["name"] == "Man in red" and list(got["shots"]) == [1, 2, 3]
    assert got["shots"][1]["cast"] == ["a", "b"] and (got["shots"][2]["size"], got["shots"][2]["move"]) == ("", "") and got["scenes"][1]["place"] is None
    for none in ("nothing", "{}", '{"shots": []}', '{"shots": [{"n": 7}]}'):
        with pytest.raises(cs.No):
            cs.reading(none, [0, 2, 3, 5])


def test_a_reading_fills_the_rows_also_of_shots_that_were_cut_otherwise_since(video):
    look(video)
    video.read()
    it = look(video)[1]
    assert it["read"] and [s["scene"] and s["scene"]["name"] for s in it["shots"]] == ["At the Gate", None, "Inside"] and it["shots"][0]["action"] == "{a} walks up to {b}"
    one = look(video, cuts=[0, 3, 5])[1]["shots"]
    assert one[0]["action"] == "{a} walks up to {b}. {b} steps aside" and one[0]["cast"] == ["a", "b"] and one[1]["scene"]["name"] == "Inside"
    split = look(video, cuts=[0, 1, 2, 3, 5])[1]["shots"]
    read = {**READ, "shots": [*READ["shots"][:1], {**READ["shots"][1], "goes_on": True}, READ["shots"][2]]}
    look(video, cuts=[0, 2, 3, 5])
    assert look(video)[1]["joined"] is None
    video.read(read)
    assert look(video)[1]["joined"] == [0, pytest.approx(3, abs=0.05), pytest.approx(5, abs=0.05)]
    assert split[0]["action"] == split[1]["action"] and [bool(s["scene"]) for s in split] == [True, False, False, True]


def test_the_list_becomes_scenes_shots_beats_cast_and_places_with_one_undo(video):
    before = ledger(video)
    status, res = make(video, plan(video))
    assert status == 200 and res["change"]["n"]
    now = ledger(video)
    one, two = [sc for sc in now["scenes"] if sc["film"] == video.fid]
    assert (one["name"], one["purpose"], one["location"], two["name"], two["location"]) == ("At the Gate", "Rook is let in", "City Gate", "Inside", None)
    a, b = one["shots"]
    assert a["range_s"] == [0, 2] and b["range_s"] == [2, 3] and two["shots"][0]["range_s"] == [0, 1.5]
    assert a["cast"] == ["Rook", "Zed"] and a["action"] == "Rook walks up to Zed" and a["move"] == "push in" and a["from_clip"] == {"clip": video.rid, "from": 0, "to": 2}
    assert a["made_by"]["action"] == fp.model.HAND and a["made_by"]["size"] == fp.model.AI and a["made_by"]["range_s"] == fp.model.HAND
    rows = fp.current(fp.slot("scene", one, "beats"))["rows"]
    assert [r["text"] for r in rows] == ["Rook has no pass"] and a["beats"] == b["beats"] == [rows[0]["id"]]  # the second goes on with it
    assert now["bible"]["cast"]["Rook"]["about"] == "tall, a red coat" and "City Gate" in now["bible"]["locations"] and list(now["bible"]["cast"]).count("Zed") == 1
    assert fp.main(["verify", str(video.d.alpha)]) == 0
    assert fp.main(["revert", str(video.d.alpha), str(res["change"]["n"])]) == 0
    then = ledger(video)
    assert then["scenes"] == before["scenes"] and then["bible"]["cast"].keys() == before["bible"]["cast"].keys()
    assert make(video, plan(video))[0] == 200  # and once more


def test_what_cannot_be_made_changes_nothing(video):
    before = (video.d.alpha / "production.json").read_bytes()
    ok = plan(video)
    shot = lambda **k: {**ok, "scenes": [{"name": "One", "shots": [{"from": 0, "to": 2, **k}]}]}  # noqa: E731
    for bad in ({}, {**ok, "scenes": []}, {**ok, "clip": "R999"}, {**ok, "scenes": [{"name": "", "shots": [{"from": 0, "to": 1}]}]}, shot(cast=["Nobody"]), shot(size="huge"), shot(move="wobble"), shot(to=0.1),
                shot(**{"from": -1}), shot(to="x"), shot(to=float("inf")), {**ok, "cast": [{"name": "A, B"}]}, {**ok, "scenes": [{"name": "One", "shots": [{"from": 0, "to": 1}] * 201}]}):
        assert make(video, bad)[0] == 400, bad
    assert make(video, ok, "f99")[0] == 400
    assert (video.d.alpha / "production.json").read_bytes() == before and not list(video.d.alpha.glob(".desk-*"))


def test_a_scene_from_a_video_is_laid_out_from_its_own_stretch_of_it(video):
    assert make(video, plan(video))[0] == 200
    one, two = [sc["id"] for sc in ledger(video)["scenes"] if sc["film"] == video.fid]
    status, it = press(video.d, CLIP, {"scene": two, "clip": video.rid, "fresh": True})[:2]
    assert status == 200 and it["bounds"] == [3.5, 5] and it["onto"] == {"1": f"{two}_sh010"}
    it = press(video.d, CLIP, {"scene": one, "clip": video.rid, "fresh": True})[1]
    assert it["bounds"] == [0, 2, 3] and it["onto"] == {"1": f"{one}_sh010", "2": f"{one}_sh020"}
    press(video.d, CLIP, {"scene": one, "clip": video.rid, "cuts": [0, 1, 3]})
    assert press(video.d, CLIP, {"scene": one, "clip": video.rid})[1]["bounds"] == [0, 1, 3]  # the director's own times stay while the dialog is open


@pytest.mark.parametrize("odd", [{"shots": [{"n": 1, "what": 3, "size": ["wide"], "move": {}, "people": [{"id": "a"}, ["a"], 4]}], "scenes": [{"from": 1, "to": 3, "place": ["gate"], "name": {}}]},
                                 {"shots": [{"n": [1]}, {"n": True}, {"n": 2, "people": "a", "beat": None}], "people": {"a": 1}, "places": [[], {"id": ["x"]}], "scenes": "none"}])
def test_an_answer_of_an_odd_shape_leaves_the_video_open(video, odd):
    video.read({**READ, **odd})
    code, it = look(video)
    assert code == 200 and it["read"] and len(it["shots"]) == 3


def test_shots_joined_say_no_more_than_a_shot_can_hold(video):
    long = "{a} " + "walks slowly past the gate " * 14
    look(video)
    video.read({**READ, "shots": [{**x, "what": f"{long}{i}"} for i, x in enumerate(READ["shots"][:3])]})
    said = look(video, cuts=[0, 5])[1]["shots"][0]["action"]
    assert said == f"{long}0"
    code, res = make(video, {"clip": video.rid, "scenes": [{"name": "One", "shots": [{"from": 0, "to": 5, "action": said}]}]})
    assert code == 200, res
    code, res = make(video, {"clip": video.rid, "scenes": [{"name": "One", "shots": [{"from": 0, "to": 2}, {"from": 2, "to": 5, "action": "x" * 601}]}]})
    assert code == 400 and "what happens in shot 2 of scene 1 is too long" in res["error"]


def test_a_scene_a_script_tells_of_keeps_its_id_and_its_lines(video):
    d = video.d
    script = touch(d.alpha / "story/x.md", b"# Script\n\n## s02 Kitchen\n\nDialogue:\n\nZED: Where is the knife?\n\n## s03 Yard\n\nDialogue:\n\nZED: Run!\n")
    assert fp.main(["art", str(d.alpha), f"film:{video.fid}", "script", "add", str(script)]) in (0, None)
    was = script.read_bytes()
    assert make(video, plan(video))[0] == 200
    new = [sc for sc in ledger(video)["scenes"] if sc["film"] == video.fid]
    assert not {"s02", "s03"} & {sc["id"] for sc in new} and not any(sc.get("lines") for sc in new) and script.read_bytes() == was


def test_what_the_director_wrote_is_theirs_and_a_copied_shot_has_no_stretch(video):
    p = plan(video)
    p["scenes"][0]["hand"] = ["purpose"]
    assert make(video, p)[0] == 200
    sc = next(x for x in ledger(video)["scenes"] if x["film"] == video.fid)
    assert sc["made_by"]["purpose"] == "hand" and sc["made_by"]["location"] == "ai"
    first = sc["shots"][0]["id"]
    assert fp.main(["shot", str(video.d.alpha), sc["id"], "copy", first]) in (0, None)
    now = next(x for x in ledger(video)["scenes"] if x["id"] == sc["id"])
    assert first in cs.stretch(now) and len(cs.stretch(now)) == len(sc["shots"]) == len(now["shots"]) - 1
    assert press(video.d, CLIP, {"scene": sc["id"], "clip": video.rid, "fresh": True})[1]["onto"]["1"] == first


# ----------------------------------------------------------------------------- the list on the page
def row(a, b, **said):
    return {"from": a, "to": b, "scene": None, "action": "", "beat": "", "size": "", "move": "", "cast": [], "still": {"url": "/x.jpg"}, **said}


SEEN = {"clip": "r3", "length": 6, "bounds": [0, 2, 4, 6], "most": 200, "over": 0, "why": "", "read": {"id": "R1", "date": "2026-12-31T10:00:00Z"}, "joined": None,
        "people": [{"id": "a", "name": "Woman in red", "looks": "red coat"}], "places": [{"id": "p", "name": "Hall", "looks": "stone"}],
        "shots": [row(0, 2, scene={"name": "One", "purpose": "", "place": "p"}, action="{a} enters", cast=["a"]), row(2, 4, scene={"name": "Two", "purpose": "{a} leaves", "place": None}, action="{a} sits"),
                  row(4, 6, action="x")]}
DIALOG = """
  for (const id of ['toasts','overlays']) document.body.appendChild(Object.assign(document.createElement('div'), {id}));
  globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
  Object.defineProperty(Object.getPrototypeOf(document.createElement('select')), 'options', { configurable: true, get() { return this.children.filter((x) => x.tagName === 'OPTION'); } });
  const { openClipFilm } = await import('./js/clipfilm.js');
  const sent = []; let now = DATA.first;
  serve([['/set', (b) => { sent.push(b); return { change: { n: 1, item: 'project' }, names: {} }; }], ['/film-shots', () => now],
    ['/model', () => ({ library: [{ id: 'r3', kind: 'video', path: 'a.mp4' }], cast: [], locations: [], scenes: [] })], ['/', () => ({})]]);
  await openClipFilm({ project: 'beta', film: 'f01', data: { scenes: [] }, refreshAll: async () => {}, refreshProject: async () => {}, navigate() {}, setFocus() {} }, 'r3');
  const settle = () => new Promise((r) => setTimeout(r, 60)), O = () => document.getElementById('overlays');
  const press = async (w, n = 0) => { O().all.filter((x) => x.tagName === 'BUTTON' && text(x).startsWith(w))[n].fire('click'); await settle(); };
  const box = (l) => O().all.find((x) => x.getAttribute && x.getAttribute('aria-label') === l);
  const put = (l, v) => { const b = box(l); b.value = v; b.fire(b.tagName === 'SELECT' ? 'change' : 'input'); };
"""


@NODE
def test_a_new_reading_brings_its_own_people_and_keeps_what_was_typed(page):  # noqa: F811
    again = {**SEEN, "read": {"id": "R2", "date": "2026-12-31T11:00:00Z"}, "people": [{"id": "a", "name": "Old guard", "looks": "grey uniform"}], "places": [{"id": "p", "name": "Forest", "looks": "trees"}]}
    sent = page(DIALOG + """
      put('What happens, shot 2', 'My own words'); put('What Woman in red is called', 'Ada');
      now = DATA.again; await press('Use These Times'); await press('Create ');
      out(sent.map((x) => x.plan));""", {"first": SEEN, "again": again})[0]
    assert sent["cast"] == [{"name": "Old guard", "about": "grey uniform"}] and sent["places"] == [{"name": "Forest", "about": "trees"}]
    shots = [s for x in sent["scenes"] for s in x["shots"]]
    assert [s["action"] for s in shots] == ["Old guard enters", "My own words", "x"] and [s["hand"] for s in shots] == [[], ["action"], []] and shots[0]["cast"] == ["Old guard"]


@NODE
def test_a_joined_shot_keeps_what_was_typed_in_it(page):  # noqa: F811
    joined = {**SEEN, "bounds": [0, 4, 6], "shots": [{**SEEN["shots"][0], "to": 4, "action": "{a} enters. {a} sits"}, SEEN["shots"][2]]}
    sent = page(DIALOG + """
      put('What happens, shot 2', 'My own words'); put('Its name, scene 2', 'My Scene');
      now = DATA.joined; await press('Join with the Shot Before'); await press('Create ');
      out(sent.map((x) => x.plan));""", {"first": SEEN, "joined": joined})[0]
    assert [(x["name"], x["purpose"], x["hand"], [s["action"] for s in x["shots"]]) for x in sent["scenes"]] == [
        ("One", "", [], ["Woman in red enters. My own words"]), ("My Scene", "Woman in red leaves", ["name"], ["x"])]
    assert sent["scenes"][0]["shots"][0]["hand"] == ["action"]


@NODE
def test_what_was_typed_follows_its_shot_through_other_times(page):  # noqa: F811
    was = [{**row(0, 5, scene={"name": "One", "purpose": "", "place": None}), "out": True, "typed": {"out": True}}, {**row(5, 8, action="Mine"), "typed": {"action": "Mine"}},
           {**row(8, 9, scene={"name": "Two", "purpose": "", "place": None}), "typed": {"begins": True}}]
    got = page("""
      const { carried, scenesIn, called } = await import('./js/clipfilm.js');
      const at = (...t) => t.slice(1).map((b, i) => ({ from: t[i], to: b, scene: i ? null : { name: '' } }));
      const some = scenesIn([{ scene: { name: 'A' }, out: true }, { n: 2 }, { scene: { name: 'B' }, out: true }, { scene: { name: 'C' }, n: 4 }]);
      out({ moved: carried(DATA, at(0, 5.3, 8, 9)), cut: carried(DATA, at(0, 2, 5, 8, 9)), same: carried(DATA, at(0, 5, 8, 9)), one: carried(DATA, at(0, 9)),
        some: some.map((x) => [x.name, x.shots.length]), called: called('{a} and {b}', { a: 'Ada' }) });""", was)
    two = {"begins": True, "head": was[2]["scene"]}
    assert got["moved"] == [{"out": True}, {"action": "Mine"}, two] == got["same"] and got["cut"] == [{"out": True}, {"out": True}, {"action": "Mine"}, two]
    assert got["one"] == [{"action": "Mine"}] and got["some"] == [["A", 1], ["C", 1]] and got["called"] == "Ada and {b}"
