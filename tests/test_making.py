"""Tests for making the pictures a world still wants (scripts/film_production/pictures.py, krea_edit.py, still_run.py --n and
--like) and the desk's presses for it: the entry for a missing sheet or plate, pictures to choose from, a new version.

A stand-in ComfyUI on an ephemeral port and a stand-in ComfyUI folder (tests/standin_comfy.py). No GPU, port 8000 is
never touched, nothing is sent anywhere.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "tests"))

from world_file import read_world  # noqa: E402
from film_production import fp  # noqa: E402
from film_production.desk import server  # noqa: E402
from standin_comfy import EDIT, INK, StillComfy, recipe, workspace  # noqa: E402
from test_film_desk import ok, pdesk  # noqa: E402,F401  (pdesk is a fixture)
from test_film_desk_runs import FAKE, TOOLS, refused, runs, tool_done, until  # noqa: E402
from test_find import NODE  # noqa: E402
from test_pictures_page import PAGE, answers, page  # noqa: E402,F401  (page is a fixture)

TOOL = TOOLS / "still_run.py"
pictures = fp.pictures


def ledger(p: Path) -> dict:
    return read_world(p)


def entry(p: Path, rid="r001") -> dict:
    return next(e for e in ledger(p)["library"] if e["id"] == rid)


def edit(p: Path, change) -> None:
    led = ledger(p)
    change(led)
    (p / fp.LEDGER).write_text(json.dumps(led), encoding="utf-8")


def fp_run(p: Path, *argv) -> int:
    return fp.main([argv[0], str(p), *argv[1:]]) or 0


def no(capsys, p, *argv) -> str:
    """What a refused command says."""
    capsys.readouterr()
    assert fp_run(p, *argv) != 0
    got = capsys.readouterr()
    return got.err + got.out


def png(f: Path, size=(640, 960), ink=(90, 120, 90)) -> Path:
    f.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, ink).save(f)
    return f


@pytest.fixture
def env(tmp_path, monkeypatch):
    p = tmp_path / "projects" / "alpha"
    assert fp.main(["init", str(p), "--title", "Alpha", "--bpm", "120", "--length", "30"]) in (0, None)
    assert fp_run(p, "cast", "add", "Ada", "--about", "A woman of forty. Short grey hair. A green wool coat.") == 0
    assert fp_run(p, "location", "add", "Hall", "--about", "A long hall of pale stone") == 0
    assert fp_run(p, "lock", "add", "--kind", "light", "--owner", "Hall", "--text", "One warm lamp from the left") == 0
    home, comfy = workspace(tmp_path / "comfy"), StillComfy()
    lora = home / "models/loras" / EDIT.replace("\\", "/")
    lora.parent.mkdir(parents=True)
    lora.touch()
    for k in ("FILM_DESK_PANEL", "COMFY_URL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("BARSHEET_COMFY_HOME", str(home))

    def run(rid, *extra):
        r = subprocess.run([sys.executable, str(TOOL), str(p), rid, f"--comfy={comfy.url}", *extra], text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", timeout=60, env=dict(os.environ))
        return r.returncode, r.stdout
    yield SimpleNamespace(p=p, home=home, comfy=comfy, run=run, projects=p.parent)
    comfy.close()


@pytest.fixture
def desk(env):
    mgr = runs.RunManager(env.projects, [sys.executable, str(FAKE)], TOOLS, comfy=env.comfy.url)
    yield SimpleNamespace(mgr=mgr, **vars(env))
    until(lambda: not mgr.busy(), timeout=30)
    mgr.shutdown()


# --------------------------------------------------------------------------- a missing sheet or plate
def test_a_missing_sheet_is_wanted_with_its_own_words_and_becomes_the_sheet(env):
    assert fp_run(env.p, "picture", "want", "cast:Ada") == 0
    e = entry(env.p)
    assert (e["fills"], e["cast"], e["route"], e["wanted"]) == ("cast:Ada", ["Ada"], "krea2", True)
    assert e["prompt"].startswith("A full-body shot at eye level") and "green wool coat" in e["prompt"]
    assert "Ada" not in e["prompt"]  # a name is nothing a camera sees
    assert "white background" in e["prompt_fields"]["background"]
    code, out = env.run("r001", "--go")
    led = ledger(env.p)
    assert code == 0 and led["bible"]["cast"]["Ada"]["sheet"] == led["library"][0]["path"]
    assert "it is Ada's sheet" in led["log"][-1]["event"]
    assert fp_run(env.p, "revert", str(led["log"][-1]["n"])) == 0
    led = ledger(env.p)
    assert not led["bible"]["cast"]["Ada"].get("sheet") and led["library"][0]["wanted"]


def test_a_missing_plate_takes_its_light(env):
    assert fp_run(env.p, "picture", "want", "location:Hall") == 0
    e = entry(env.p)
    assert "nobody in it" in e["prompt"] and "pale stone" in e["prompt"] and "One warm lamp from the left" in e["prompt"]
    f = png(env.p / "refs" / "x.png")
    assert fp_run(env.p, "ref", "fill", "r001", str(f)) == 0
    assert ledger(env.p)["bible"]["locations"]["Hall"]["plate"] == "refs/x.png"


def test_the_same_wish_is_not_added_twice(env):
    assert fp_run(env.p, "picture", "want", "cast:Ada") == 0
    assert fp_run(env.p, "picture", "want", "cast:Ada") == 0
    assert len(ledger(env.p)["library"]) == 1


def test_what_stops_the_wish(env, capsys):
    assert fp_run(env.p, "cast", "add", "Bo") == 0
    assert "Nothing is written about Bo yet" in no(capsys, env.p, "picture", "want", "cast:Bo")
    assert "no cast member Cy" in no(capsys, env.p, "picture", "want", "cast:Cy")
    assert "Name the cast member or place" in no(capsys, env.p, "picture", "want", "Ada")
    png(env.p / "refs" / "a.png")
    assert fp_run(env.p, "cast", "set", "Ada", "--sheet", "refs/a.png") == 0
    assert "is there already" in no(capsys, env.p, "picture", "want", "cast:Ada")
    assert [(x["path"], x.get("wanted")) for x in ledger(env.p)["library"]] == [("refs/a.png", None)]  # the sheet's own entry, no wish


def test_a_sheet_that_came_meanwhile_and_a_locked_member_are_not_touched(env):
    assert fp_run(env.p, "picture", "want", "cast:Ada") == 0
    assert fp_run(env.p, "picture", "want", "location:Hall") == 0
    png(env.p / "refs" / "a.png")
    assert fp_run(env.p, "cast", "set", "Ada", "--sheet", "refs/a.png") == 0
    edit(env.p, lambda d: d["bible"]["locations"]["Hall"].update(state="locked"))
    said = [env.run(rid, "--go") for rid in ("r001", "r002")]
    assert [code for code, _ in said] == [0, 0]
    ends = [next(x for x in out.splitlines() if x.startswith("end: ")) for _, out in said]
    assert "stays" in ends[0] and "Hall is locked, so the plate is not changed" in ends[1] and not any("'s sheet is made" in x or "'s plate is made" in x for x in ends)
    led = ledger(env.p)
    assert led["bible"]["cast"]["Ada"]["sheet"] == "refs/a.png" and not led["bible"]["locations"]["Hall"].get("plate")
    assert not any(x.get("wanted") for x in led["library"])
    assert "another sheet, which stays" in led["log"][-2]["event"] and "is locked" in led["log"][-1]["event"]


def test_a_real_design_goes_by_hand(env):
    assert fp_run(env.p, "cast", "set", "Ada", "--real", "A Known Game") == 0
    assert fp_run(env.p, "picture", "want", "cast:Ada") == 0
    assert entry(env.p)["route"] == "nano-banana-3"


def test_a_world_whose_stills_are_made_by_hand_asks_for_its_sheets_that_way(env):
    edit(env.p, lambda led: led["route"].update(stills="nano-banana-3"))
    assert fp_run(env.p, "picture", "want", "cast:Ada") == 0
    assert entry(env.p)["route"] == "nano-banana-3"


def test_a_real_design_is_never_made_from_words_alone(env, capsys):
    """On no path: the card's press, the route of an entry, one asked for after it, one that was there before the mark."""
    assert fp_run(env.p, "picture", "want", "cast:Ada") == 0
    assert env.run("r001", "--n", "1", "--go")[0] == 0
    assert fp_run(env.p, "cast", "set", "Ada", "--real", "A Known Game") == 0  # marked after its picture was asked for
    for more in ((), ("--n", "4"), ("--n", "4", "--like", "c01")):
        code, out = env.run("r001", *more, "--go")
        assert code == 3 and "It has no source picture yet" in out, out
    a = server.App(env.projects).assets("alpha")
    assert "words only" in a["library"][0]["by_hand_only"] and a["cast"][0]["wanted"] == "r001"
    assert fp_run(env.p, "picture", "make", "r001", "--route", "nano-banana-3") == 0
    for argv in (("picture", "make", "r001", "--route", "krea2"), ("ref", "set", "r001", "--route", "krea2"),
                 ("ref", "want", "--kind", "image", "--about", "Ada's sheet", "--cast", "Ada", "--route", "krea2")):
        assert "words only" in no(capsys, env.p, *argv)
    # with a source picture its sheet still goes by hand; a scene it stands in may be made here
    png(env.p / "refs" / "real.png")
    assert fp_run(env.p, "ref", "add", "refs/real.png", "--about", "the real Ada") == 0
    assert fp_run(env.p, "cast", "set", "Ada", "--real-refs", "r002") == 0
    assert "with its source pictures" in no(capsys, env.p, "picture", "make", "r001", "--route", "krea2")
    assert fp_run(env.p, "ref", "want", "--kind", "image", "--about", "a street", "--cast", "Ada", "--route", "krea2") == 0
    # one asked for after a picture of a real design goes by hand too
    assert fp_run(env.p, "ref", "set", "r002", "--real", "A Known Game") == 0
    assert fp_run(env.p, "ref", "another", "r002") == 0
    assert entry(env.p, "r004")["route"] != "krea2"


def test_a_wanted_picture_gets_its_route_and_its_words_on_the_press(env, capsys):
    assert fp_run(env.p, "ref", "want", "--kind", "image", "--about", "Ada in the hall", "--cast", "Ada", "--location", "Hall") == 0
    assert fp_run(env.p, "picture", "make", "r001") == 0
    e = entry(env.p)
    assert e["route"] == "krea2" and "Ada in the hall" in e["prompt"] and "pale stone" in e["prompt"] and e["prompt_fields"]
    was = ledger(env.p)
    assert fp_run(env.p, "picture", "make", "r001") == 0 and ledger(env.p) == was  # nothing left to set: nothing written
    edit(env.p, lambda d: d["library"].append({"id": "r002", "kind": "image", "wanted": True}))
    assert "Nothing is written about r002 yet" in no(capsys, env.p, "picture", "make", "r002")


def test_the_page_knows_which_picture_becomes_the_one_in_use(env):
    app = server.App(env.projects)
    assert (app.assets("alpha")["cast"][0]["wanted"], app.assets("alpha")["cast"][0]["pictures"]) == (None, []) and ledger(env.p)["library"] == []  # reading makes nothing
    assert fp_run(env.p, "picture", "want", "cast:Ada") == 0
    assert app.assets("alpha")["cast"][0]["wanted"] == "r001"


# --------------------------------------------------------------------------- the pictures of a character or a place
def test_the_first_picture_added_is_the_one_in_use_and_a_later_one_joins_it(env):
    assert fp_run(env.p, "picture", "add", "cast:Ada", "--route", "nano-banana-3-plan") == 0
    first = entry(env.p)
    assert (first["fills"], first["cast"], first["route"]) == ("cast:Ada", ["Ada"], "nano-banana-3-plan")
    assert first["prompt"].startswith("A full-body shot at eye level") and "green wool coat" in first["prompt"]
    f = png(env.p / "refs" / "ada.png")
    assert fp_run(env.p, "ref", "fill", "r001", str(f)) == 0
    assert ledger(env.p)["bible"]["cast"]["Ada"]["sheet"] == "refs/ada.png"
    assert fp_run(env.p, "picture", "add", "cast:Ada", "--about", "A close-up of the face, from the front", "--route", "nano-banana-3-plan") == 0
    e = entry(env.p, "r002")
    assert "fills" not in e and e["cast"] == ["Ada"] and e["name"] == e["about"] == "A close-up of the face, from the front"
    assert e["prompt"].startswith("A close-up of the face") and "green wool coat" in e["prompt"] and "full-body" not in e["prompt"]
    L = fp.Ledger(str(env.p)).load()
    assert [what for what, _ in fp.hand_references(L, e)] == ["Ada's sheet"]  # the one in use goes along, so she stays the same
    assert fp_run(env.p, "ref", "fill", "r002", str(png(env.p / "refs" / "face.png"))) == 0
    assert ledger(env.p)["bible"]["cast"]["Ada"]["sheet"] == "refs/ada.png"  # the one in use stays until another is chosen
    assert fp_run(env.p, "picture", "add", "cast:Ada") == 0  # the whole figure again, from her words alone
    L = fp.Ledger(str(env.p)).load()
    assert entry(env.p, "r003")["fills"] == "cast:Ada" and fp.hand_references(L, entry(env.p, "r003")) == []
    a = server.App(env.projects).assets("alpha")
    assert next(x for x in a["library"] if x["id"] == "r003")["taken"]
    assert (a["cast"][0]["pictures"], a["cast"][0]["in_use"], a["cast"][0]["wanted"]) == (["r001", "r002", "r003"], "r001", None)  # the one in use first, what is not made last


def test_a_picture_asked_for_before_any_is_there_is_the_one_in_use_only_once(env):
    assert fp_run(env.p, "picture", "add", "location:Hall", "--about", "From the doorway, at night") == 0
    assert fp_run(env.p, "picture", "add", "location:Hall", "--about", "The far wall") == 0
    a, b = ledger(env.p)["library"]
    assert a["fills"] == "location:Hall" and "fills" not in b and "pale stone" in a["prompt"] and a["prompt"].startswith("From the doorway")


def test_what_stops_one_more_picture(env, capsys):
    assert fp_run(env.p, "cast", "add", "Bo") == 0
    assert "Nothing is written about Bo yet" in no(capsys, env.p, "picture", "add", "cast:Bo", "--about", "his face")
    assert "no cast member Cy" in no(capsys, env.p, "picture", "add", "cast:Cy")
    assert "said when it is added" in no(capsys, env.p, "picture", "want", "cast:Ada", "--about", "her face")
    assert fp_run(env.p, "cast", "set", "Ada", "--real", "A Known Game") == 0
    assert "words only" in no(capsys, env.p, "picture", "add", "cast:Ada", "--route", "krea2")
    assert ledger(env.p)["library"] == []


def test_removing_the_picture_in_use_leaves_none_in_use_and_undo_brings_it_back(env, capsys):
    png(env.p / "refs" / "ada.png")
    assert fp_run(env.p, "cast", "set", "Ada", "--sheet", "refs/ada.png") == 0
    assert fp_run(env.p, "ref", "remove", "r001") == 0
    led = ledger(env.p)
    assert "sheet" not in led["bible"]["cast"]["Ada"] and led["library"] == [] and "Ada has no sheet now" in led["log"][-1]["event"]
    assert (env.p / "refs" / "ada.png").is_file()
    assert fp_run(env.p, "revert", str(led["log"][-1]["n"])) == 0
    assert ledger(env.p)["bible"]["cast"]["Ada"]["sheet"] == "refs/ada.png"
    assert fp_run(env.p, "cast", "state", "Ada", "locked") == 0
    assert "locked" in no(capsys, env.p, "ref", "remove", "r001")


def test_a_picture_with_some_to_choose_from_waits_for_the_choice(env):
    assert fp_run(env.p, "picture", "add", "cast:Ada") == 0
    state = lambda: server.App(env.projects).project("alpha")["names"]["library:r001"]["state"]  # noqa: E731
    assert state() == "not_made"
    assert env.run("r001", "--n", "2", "--go")[0] == 0
    assert state() == "to_choose"


QUOTE = """
  document.body.appendChild(Object.assign(document.createElement('div'), { id: 'overlays' }));
  const sent = [];
  let changed = false;
  serve([['/still/prepare', (body) => { sent.push(body); return { quote: 'q', entry: body.id, prompt: changed ? 'a barn' : 'a mill', mark: body.mark, changed, look: row0().look_now, settings: row0().look_now.settings,
      check: [], problems: [], one_press: !changed, n: body.n || 1, choose: !!body.n }; }],
    ['/still/start', (body) => { sent.push(body); return { run: { key: 'library:r001', state: 'running', n: 4, made: 1 } }; }],
    ['/run', { still: { run: null, busy: null } }], ['/assets', () => DATA.assets], ['/refs', () => DATA.refs], ['/model', () => DATA.model]]);
  const row0 = () => DATA.assets.library[0];
  const press = async (words) => { find(bar(), words).click(); await settle(); };
  await page.mount(el, ctx('library:r001'));
"""


@NODE
def test_a_press_starts_only_what_the_card_showed(pdesk, page):  # noqa: F811
    ok(pdesk, {"op": "ref.want", "kind": "image", "about": "a mill", "route": "krea2", "prompt": "a mill"})
    data = answers(pdesk)
    got = page(PAGE + QUOTE + """
      await press('Make 4 to choose from');
      const first = sent.splice(0);
      changed = true; // written meanwhile, and this page has not read it yet
      await press('Make 4 to choose from');
      const modal = document.querySelectorAll('.modal').pop();
      out({ first, then: sent, says: text(modal) });
    """, data)
    mark = data["assets"]["library"][0]["mark"]
    assert len(mark) == 16 and got["first"] == [{"id": "r001", "mark": mark, "n": 4}, {"quote": "q", "confirm": "r001"}]
    assert got["then"] == [{"id": "r001", "mark": mark, "n": 4}]  # asked, not started
    assert "changed since the page was read" in got["says"] and "a barn" in got["says"]


@NODE
def test_a_press_after_the_picture_was_undone_makes_it_again_and_says_so_when_it_is_done(page):
    """The run on record ended before the press, and its picture went back since."""
    got = page("""
      const { openRun } = await import('./js/runs.js');
      document.body.appendChild(Object.assign(document.createElement('div'), { id: 'overlays' }));
      const sent = [], told = [];
      let run = { key: 'library:r001', state: 'done', started: 'a', outcome: 'It is made.' };
      serve([['/model', {}], ['/still/prepare', (b) => { sent.push('prepare'); return { quote: 'q', entry: b.id, one_press: true, problems: [], check: [], settings: {}, look: {} }; }],
        ['/still/start', () => { sent.push('start'); run = { ...run, started: 'b', state: 'running' }; return { run }; }],
        ['/run', () => ({ still: { run, busy: null } })]]);
      openRun({ project: 'beta', refreshAll: async () => {}, refreshProject: async () => {} }, { kind: 'still', item: 'r001', press: true, told: (r) => told.push(r.outcome) });
      await settle(80);
      const before = [document.querySelectorAll('.modal').length, told.length];
      run = { ...run, state: 'done' };
      await new Promise((r) => setTimeout(r, 4500));
      out({ sent, before, told, left: document.querySelectorAll('.modal').length });
    """)
    assert got == {"sent": ["prepare", "start"], "before": [1, 0], "told": ["It is made."], "left": 0}


@NODE
@pytest.mark.parametrize("route, runs_here", [("krea2", True), ("nano-banana-3", False)])
def test_new_look_asks_what_is_different_and_goes_on_by_the_route(sheet, page, route, runs_here):
    app = server.App(sheet.projects)
    assert fp_run(sheet.p, "picture", "new", "cast:Ada", "--change", "a red raincoat", "--route", route) == 0
    model = app.model("alpha")
    mark = next(x for x in model["library"] if x["id"] == "r002").get("mark")
    got = page("""
      const { openNewLook } = await import('./js/making.js');
      document.body.appendChild(Object.assign(document.createElement('div'), { id: 'overlays' }));
      document.body.appendChild(Object.assign(document.createElement('div'), { id: 'toasts' }));
      const sent = [], went = [];
      const note = (k) => (b) => { sent.push([k, b]); return k === 'set' ? { ok: true, lines: ['library r002 wanted: a new look'], change: { item: 'library:r002', fields: [] }, affected: [], check: [] }
        : k === 'hand' ? { opened: true, references: ['x'] } : { quote: 'q', entry: b.id, one_press: true, problems: [], check: [], settings: {}, look: {} }; };
      serve([['/set', note('set')], ['/still/prepare', note('prepare')], ['/still/start', (b) => { sent.push(['start', b]); return { run: { key: 'library:r002', state: 'running' } }; }],
        ['/hand/prepare', note('hand')], ['/run', { still: { run: null, busy: null } }], ['/model', DATA.model], ['/refs', {}], ['/assets', {}]]);
      const ctx = { project: 'alpha', navigate: (x) => went.push(x), refreshAll: async () => {}, refreshProject: async () => {} };
      openNewLook(ctx, 'cast:Ada', "Ada's sheet", { path: 'refs/ada.png', exists: false }, { href: (a, b) => b });
      await settle(80);
      const box = document.querySelector('.modal');
      const [change, how] = [box.querySelector('textarea'), box.querySelector('select')];
      change.value = 'a red raincoat'; change.fire('input');
      how.value = DATA.route; how.fire('input'); how.fire('change');
      find(box, 'Make it').click();
      await settle(150);
      out({ sent, went });
    """, {"model": model, "route": route})
    assert got["sent"][0] == ["set", {"op": "cast.newlook", "name": "Ada", "seen": "refs/ada.png", "change": "a red raincoat", **({} if runs_here else {"route": route})}]
    if runs_here:
        assert got["sent"][1:] == [["prepare", {"id": "r002", "mark": mark}], ["start", {"quote": "q", "confirm": "r002"}]] and got["went"] == []
    else:
        assert [k for k, _ in got["sent"][1:]] == ["hand"] and got["went"] == ["library:r002"]


@NODE
def test_a_sheet_that_is_missing_and_wanted_is_one_page(pdesk, page):  # noqa: F811
    d = pdesk
    ok(d, {"op": "cast.set", "name": "Mara", "about": "sixty, grey plait"})
    was = answers(d)
    ok(d, {"op": "cast.picture", "name": "Mara"})
    code = PAGE + """
      await page.mount(el, ctx('cast:Mara'));
      const mine = presses();
      const cards = el.querySelectorAll('.pic-card').map((x) => [x.dataset.item, x.all.filter((y) => y.tagName === 'BUTTON' && !y.classList.contains('pic-open')).map(text)[0]]);
      const now = () => el.querySelectorAll('.as-row').filter((x) => x.getAttribute('aria-current') === 'true').map(text);
      const tile = !!el.querySelector('.pic-add');
      await page.update({ ...ctx('library:r001'), arrival: 2 });
      out({ mine, cards, tile, entry: presses(), now: now(), marks: el.querySelectorAll('.as-row-none .mk').map((x) => x.getAttribute('aria-label')) });
    """
    a, b = page(code, was), page(code, answers(d))
    assert a["mine"] == b["mine"] and a["mine"][:2] == ["Use my own picture", "Add picture"] and a["tile"]
    assert a["cards"] == [] and b["cards"] == [["library:r001", "Make it"]]  # the picture still to be made is one of hers
    assert b["now"] == ["Mara"] and b["marks"] == ["no picture yet"] and "Make it" in b["entry"]  # its own page, with her row still marked


# --------------------------------------------------------------------------- pictures to choose from
@pytest.fixture
def four(env):
    assert fp_run(env.p, "picture", "want", "cast:Ada") == 0
    code, out = env.run("r001", "--seed", "10", "--n", "4", "--go")
    assert code == 0, out
    env.out = out
    return env


def test_four_are_made_to_choose_from_and_none_fills_the_entry(four):
    e = entry(four.p)
    assert [c["id"] for c in e["candidates"]] == ["c01", "c02", "c03", "c04"] and e["wanted"]
    assert [c["made_with"]["recipe"]["sampler"]["seed"] for c in e["candidates"]] == [10, 11, 12, 13]
    assert all((four.p / c["path"]).is_file() and c["path"].startswith("refs/candidates/") for c in e["candidates"])
    assert not ledger(four.p)["bible"]["cast"]["Ada"].get("sheet") and len(ledger(four.p)["library"]) == 1
    assert "end: 4 pictures to choose from are made for Ada's sheet" in four.out and four.out.count("took: ") == 4
    app = server.App(four.projects)
    assert app.refs("alpha")["loose"] == []  # kept with the entry, not in the way elsewhere
    assert len(app.assets("alpha")["library"][0]["candidates"]) == 4


def test_the_one_kept_fills_the_entry_and_the_sheet_and_another_can_take_its_place(four, capsys):
    assert fp_run(four.p, "picture", "keep", "r001", "c02") == 0
    led = ledger(four.p)
    e, ada = led["library"][0], led["bible"]["cast"]["Ada"]
    assert e["path"] == e["candidates"][1]["path"] == ada["sheet"] and not e.get("wanted") and fp.pictures.in_use(e) == "c02"
    assert e["made_with"]["recipe"]["sampler"]["seed"] == 11
    assert "is c02 already" in no(capsys, four.p, "picture", "keep", "r001", "c02")
    assert "Use another one instead first" in no(capsys, four.p, "picture", "remove", "r001", "c02")
    assert fp_run(four.p, "picture", "keep", "r001", "c03") == 0
    led = ledger(four.p)
    assert led["library"][0]["path"] == led["bible"]["cast"]["Ada"]["sheet"] == led["library"][0]["candidates"][2]["path"]
    for _ in range(2):  # both keeps go back
        assert fp_run(four.p, "revert", str(next(x["n"] for x in reversed(ledger(four.p)["log"]) if " is c0" in x["event"]
                                                  and not x.get("reverts") and not any(y.get("reverts") == x["n"] for y in ledger(four.p)["log"])))) == 0
    led = ledger(four.p)
    assert led["library"][0]["wanted"] and not led["bible"]["cast"]["Ada"].get("sheet") and len(led["library"][0]["candidates"]) == 4


def test_a_sheet_chosen_elsewhere_stays_when_another_is_used(four):
    assert fp_run(four.p, "picture", "keep", "r001", "c02") == 0
    png(four.p / "refs" / "a.png")
    assert fp_run(four.p, "cast", "set", "Ada", "--sheet", "refs/a.png") == 0
    assert fp_run(four.p, "picture", "keep", "r001", "c03") == 0
    assert ledger(four.p)["bible"]["cast"]["Ada"]["sheet"] == "refs/a.png"


def test_a_removed_one_is_put_back_and_its_file_never_goes(four):
    assert fp_run(four.p, "picture", "remove", "r001", "c01") == 0
    e = entry(four.p)
    assert e["candidates"][0]["removed"] and (four.p / e["candidates"][0]["path"]).is_file()
    assert fp_run(four.p, "picture", "restore", "r001", "c01") == 0
    assert "removed" not in entry(four.p)["candidates"][0]


def test_a_picture_that_was_no_candidate_is_kept_when_one_takes_its_place(four):
    png(four.p / "refs" / "mine.png")
    assert fp_run(four.p, "ref", "fill", "r001", "refs/mine.png") == 0
    assert fp_run(four.p, "picture", "keep", "r001", "c01") == 0
    e = entry(four.p)
    assert e["candidates"][-1]["path"] == "refs/mine.png" and e["candidates"][-1]["id"] == "c05" and fp.pictures.in_use(e) == "c01"


def test_more_like_one_starts_from_its_picture(four):
    code, out = four.run("r001", "--like", "c02", "--n", "2", "--go")
    assert code == 0, out
    new = entry(four.p)["candidates"][-1]
    m = new["made_with"]
    assert m["start"] == {"of": "c02", "path": entry(four.p)["candidates"][1]["path"], "denoise": 0.6, "steps": 8}
    assert m["recipe"]["sampler"]["steps"] == 13 and m["prompt"] == entry(four.p)["prompt"]
    graph = four.comfy.graphs[-1]
    by = {n["class_type"]: n["inputs"] for n in graph.values()}
    assert by["KSampler"]["denoise"] == 0.6 and graph[by["KSampler"]["latent_image"][0]]["class_type"] == "VAEEncode"
    assert four.comfy.uploads[by["LoadImage"]["image"]] == (four.p / m["start"]["path"]).read_bytes()
    # its look, taken over, has the steps of a whole picture again
    assert fp_run(four.p, "picture", "keep", "r001", new["id"]) == 0 and fp_run(four.p, "ref", "another", "r001") == 0
    assert entry(four.p, "r002")["like"]["recipe"]["sampler"]["steps"] == 8


def test_more_like_one_that_cannot_be(four, capsys):
    code, out = four.run("r001", "--like", "c09", "--go")
    assert code != 0 and "has no picture c09" in out
    (four.p / entry(four.p)["candidates"][0]["path"]).unlink()
    assert "is not there any more" in four.run("r001", "--like", "c01")[1]
    assert "no" in no(capsys, four.p, "picture", "keep", "r001", "c01") and entry(four.p)["wanted"]
    server.App(four.projects).assets("alpha")


def test_the_canvas_goes_first(env):
    """A job the director ran on the canvas between two pictures ends the run: its results are left alone."""
    assert fp_run(env.p, "picture", "want", "cast:Ada") == 0
    asked = env.comfy.newest
    env.comfy.newest = lambda: env.comfy.canvas_ran() or asked() if env.comfy.graphs and not env.comfy.others else asked()
    code, out = env.run("r001", "--n", "4", "--go")
    assert code == 0 and len(env.comfy.graphs) == 1 and len(entry(env.p)["candidates"]) == 1
    assert "end: 1 of 4 pictures" in out and "canvas" in out


def test_a_failure_part_way_keeps_what_is_made(env):
    assert fp_run(env.p, "picture", "want", "cast:Ada") == 0
    env.comfy.on_specs = lambda: setattr(env.comfy, "mode", "error") if len(env.comfy.graphs) == 2 else None
    code, out = env.run("r001", "--n", "4", "--go")
    assert code == 0 and len(entry(env.p)["candidates"]) == 2 and "end: 2 of 4" in out and "failed" in out


def test_a_turn_does_not_choose(four, monkeypatch, capsys):
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    for op in ("keep", "remove", "restore"):
        assert "choosing between the pictures" in no(capsys, four.p, "picture", op, "r001", "c01")


@pytest.mark.parametrize("odd", ["text", [1, None, {"id": 3}, {"id": "c01"}], {"id": "c01"}, [{"id": "c01", "path": "", "made_with": 4}]])
def test_hand_edited_records_read_without_a_crash(env, odd):
    assert fp_run(env.p, "picture", "want", "cast:Ada") == 0
    edit(env.p, lambda d: d["library"][0].update(candidates=odd, candidates_seq="x", fills=7, parent="p"))
    server.App(env.projects).assets("alpha")
    code, out = env.run("r001", "--n", "1", "--go")
    assert code == 0 and pictures.listed(entry(env.p))[-1]["id"].startswith("c"), out


def test_the_desk_makes_several_and_says_how_many(desk):
    assert fp_run(desk.p, "picture", "want", "cast:Ada") == 0
    for bad in (0, 13, "4", True):
        refused(400, desk.mgr.still_prepare, "alpha", "r001", None, bad)
    refused(400, desk.mgr.still_prepare, "alpha", "r001", None, 2, "../c01")
    q = desk.mgr.still_prepare("alpha", "r001", None, 3)
    assert (q["n"], q["choose"], q["one_press"]) == (3, True, False)  # not what a card showed: shown first
    desk.comfy.seconds = 1
    desk.mgr.still_start("alpha", q["quote"], "r001")
    until(lambda: (desk.mgr.status("alpha")["still"]["run"] or {}).get("made") in (1, 2), timeout=30)
    assert desk.mgr.status("alpha")["still"]["run"]["n"] == 3
    r = tool_done(desk.mgr, "alpha", "still")
    assert r["state"] == "done" and r["outcome"] == "3 pictures to choose from are made for Ada's sheet." and (r["n"], r["made"]) == (3, 3)
    q = desk.mgr.still_prepare("alpha", "r001", q["mark"], 3)  # at once: a run that has ended has left its place; three times are kept, so the next press is enough
    assert q["one_press"] and "3 past runs like this" in q["time"] and "3 of them at most" in q["time"]


def test_the_desk_stops_between_two_and_keeps_the_first(desk):
    assert fp_run(desk.p, "picture", "want", "cast:Ada") == 0
    desk.comfy.seconds = 1.5
    q = desk.mgr.still_prepare("alpha", "r001", None, 4)
    desk.mgr.still_start("alpha", q["quote"], "r001")
    until(lambda: (desk.mgr.status("alpha")["still"]["run"] or {}).get("made"), timeout=30)
    desk.mgr.still_stop("alpha", "r001")
    r = tool_done(desk.mgr, "alpha", "still")
    n = len(entry(desk.p)["candidates"])
    assert r["state"] == "stopped" and 1 <= n < 4 and r["outcome"].startswith(f"{n} of 4 pictures")


def shown(d, at=0) -> dict:
    """What the page gets for a library entry."""
    return server.App(d.projects).assets("alpha")["library"][at]


def test_every_press_starts_only_what_the_card_showed(desk):
    """The mark the page gets is the one the check works out, for each kind of press; any change of it starts nothing."""
    ask = lambda rid, mark, **kw: desk.mgr.still_prepare("alpha", rid, mark, **kw)  # noqa: E731
    assert fp_run(desk.p, "picture", "add", "cast:Ada") == 0
    card = shown(desk)["mark"]
    q = ask("r001", card)
    assert q["one_press"] and not q["changed"]  # none was ever timed: no reason to stop
    assert ask("r001", card, n=4)["one_press"] and not ask("r001", None)["one_press"]
    desk.mgr.still_start("alpha", ask("r001", card, n=2)["quote"], "r001")
    assert tool_done(desk.mgr, "alpha", "still")["state"] == "done"
    c = shown(desk)["candidates"][0]
    q = ask("r001", c["mark"], n=4, like="c01")
    assert q["one_press"] and c["mark"] != card and ask("r001", card, n=4, like="c01")["changed"]
    assert fp_run(desk.p, "ref", "set", "r001", "--prompt", "a barn") == 0
    q = ask("r001", card)
    assert q["changed"] and not q["one_press"] and "a barn" in q["prompt"] and shown(desk)["mark"] == q["mark"]
    # by hand until now, and without words or a route: the press puts it on this PC's route with its own words
    assert fp_run(desk.p, "ref", "want", "--kind", "image", "--about", "a mill", "--route", "by-hand", "--prompt", "a mill at dusk") == 0
    assert fp_run(desk.p, "ref", "want", "--kind", "image", "--about", "a low mill") == 0
    for rid, at in (("r002", 1), ("r003", 2)):
        mark = shown(desk, at=at)["mark"]
        assert fp_run(desk.p, "picture", "make", rid, "--route", "krea2") == 0
        assert ask(rid, mark)["one_press"]


def test_a_film_look_that_changed_starts_nothing(desk):
    assert fp_run(desk.p, "picture", "want", "cast:Ada") == 0
    was = shown(desk)["mark"]
    assert fp_run(desk.p, "look", "add", "--title", "Wide", "--size", "1536x640") == 0
    assert fp_run(desk.p, "look", "use", "LK001") == 0
    assert desk.mgr.still_prepare("alpha", "r001", was)["changed"]
    now = shown(desk)["mark"]
    assert fp_run(desk.p, "look", "set", "LK001", "--steps", "12") == 0  # the look itself changed
    assert desk.mgr.still_prepare("alpha", "r001", now)["changed"]


def test_only_a_time_on_record_over_five_minutes_shows_first(desk):
    assert fp_run(desk.p, "picture", "want", "cast:Ada") == 0
    q = desk.mgr.still_prepare("alpha", "r001")
    desk.mgr.still_start("alpha", q["quote"], "r001")
    r = tool_done(desk.mgr, "alpha", "still")
    assert r["outcome"] == "Ada's sheet is made."
    assert fp_run(desk.p, "ref", "another", "r001") == 0
    mark, times = shown(desk)["mark"], desk.p / "takes/runs/times.jsonl"
    (row,) = [json.loads(x) for x in times.read_text(encoding="utf-8").splitlines()]
    for s, one, four_ in ((75, True, True), (76, True, False), (301, False, False)):
        times.write_text(json.dumps({**row, "seconds": s}) + "\n", encoding="utf-8")
        assert desk.mgr.still_prepare("alpha", "r002", mark)["one_press"] is one
        assert desk.mgr.still_prepare("alpha", "r002", mark, n=4)["one_press"] is four_


def test_a_run_reads_as_ended_only_when_its_place_is_free(desk, monkeypatch):
    """The place is asked for at the very moment the run stops reading as going."""
    assert fp_run(desk.p, "picture", "want", "cast:Ada") == 0
    seen, real = [], runs.remove_marker

    def watched(path):
        seen.append(desk.mgr._tool_runs["still"]["alpha"]["state"])
        return real(path)
    monkeypatch.setattr(runs, "remove_marker", watched)
    ended = []
    desk.mgr.on_end = lambda run: ended.append((run["state"], len(desk.mgr.times())))
    q = desk.mgr.still_prepare("alpha", "r001")
    desk.mgr.still_start("alpha", q["quote"], "r001")
    assert tool_done(desk.mgr, "alpha", "still")["state"] == "done"
    assert seen == ["running"] and ended == [("done", 1)] and not desk.mgr.busy()


# --------------------------------------------------------------------------- a new version of a picture that is there
@pytest.fixture
def sheet(env):
    png(env.p / "refs" / "ada.png")
    assert fp_run(env.p, "cast", "set", "Ada", "--sheet", "refs/ada.png") == 0
    assert fp_run(env.p, "cast", "state", "Ada", "locked") == 0
    return env


def test_a_new_look_is_an_entry_that_names_its_parent_and_the_locked_sheet_stays(sheet):
    was = ledger(sheet.p)["bible"]["cast"]["Ada"]
    assert fp_run(sheet.p, "picture", "new", "cast:Ada", "--change", "a red raincoat") == 0
    own, e = ledger(sheet.p)["library"]  # the sheet was not in the library: it is now, as "Add to library" puts it there
    assert (own["path"], own["tags"], own["cast"], own["about"]) == ("refs/ada.png", ["character"], ["Ada"], was["about"])
    assert e["parent"] == {"of": "library:r001", "path": "refs/ada.png", "change": "a red raincoat", "sheet_of": "Ada"}
    assert e["prompt"].startswith("a red raincoat. Keep everything") and e["cast"] == ["Ada"] and "fills" not in e
    row = next(x for x in server.App(sheet.projects).assets("alpha")["library"] if x["id"] == "r002")
    assert row["parent"]["file"]["exists"] and row["look_now"]["source"] == "edit" and row["write"] is None
    code, out = sheet.run("r002", "--go")
    assert code == 0, out
    m = entry(sheet.p, "r002")["made_with"]
    assert m["edit"] == {"of": "library:r001", "path": "refs/ada.png"} and m["references"] == ["refs/ada.png"]
    assert [x["path"] for x in m["recipe"]["loras"]] == [EDIT] and m["recipe"]["size"] == {"width": 640, "height": 960}
    by = {n["class_type"]: n["inputs"] for n in sheet.comfy.graphs[0].values()}
    assert "CLIPTextEncode" not in by and by["Krea2EditGroundedEncode"]["grounding_px"] == 768
    assert sheet.comfy.uploads[by["LoadImage"]["image"]] == (sheet.p / "refs" / "ada.png").read_bytes() and "ada" not in by["LoadImage"]["image"]
    assert by["Krea2EditModelPatch"]["ref_boost"] == 4 and by["KSampler"]["model"][0] in sheet.comfy.graphs[0]
    assert ledger(sheet.p)["bible"]["cast"]["Ada"] == was
    row = next(x for x in server.App(sheet.projects).assets("alpha")["library"] if x["id"] == "r002")
    assert row["parent"]["sheet_of"] == "Ada" and row["made"]["edit"]


def test_the_edits_lora_is_found_in_comfyuis_own_list_when_its_folder_is_not_known(sheet, monkeypatch):
    monkeypatch.delenv("BARSHEET_COMFY_HOME")
    assert fp_run(sheet.p, "picture", "new", "cast:Ada", "--change", "a red raincoat") == 0
    code, out = sheet.run("r002", "--go")
    assert code == 0, out
    assert [x["path"] for x in entry(sheet.p, "r002")["made_with"]["recipe"]["loras"]] == [EDIT]


def test_new_looks_of_one_sheet_share_its_library_entry(sheet):
    assert fp_run(sheet.p, "ref", "set", "r001", "--cast", "", "--tags", "sheet") == 0  # an entry that does not name her
    assert fp_run(sheet.p, "picture", "new", "cast:Ada", "--change", "a red raincoat") == 0
    assert fp_run(sheet.p, "picture", "new", "library:r001", "--change", "hood up") == 0
    lib = ledger(sheet.p)["library"]
    assert [x["id"] for x in lib] == ["r001", "r002", "r003"] and lib[1]["cast"] == lib[2]["cast"] == ["Ada"]
    assert [(x["parent"]["of"], x["parent"]["sheet_of"]) for x in lib[1:]] == [("library:r001", "Ada")] * 2


def test_what_a_new_look_needs(sheet, capsys):
    assert "Say what is different" in no(capsys, sheet.p, "picture", "new", "cast:Ada", "--change", " ")
    assert "starts from a cast member's sheet or a library picture" in no(capsys, sheet.p, "picture", "new", "location:Hall", "--change", "x")
    assert fp_run(sheet.p, "cast", "add", "Bo") == 0
    assert "There is no picture of Bo" in no(capsys, sheet.p, "picture", "new", "cast:Bo", "--change", "x")
    assert "A new version is made with one of: krea2" in no(capsys, sheet.p, "picture", "new", "cast:Ada", "--change", "x", "--route", "blender")
    png(sheet.p / "refs" / "ada2.png")
    assert "has another picture now" in no(capsys, sheet.p, "picture", "new", "cast:Ada", "--change", "x", "--seen", "refs/ada2.png")
    assert [x["path"] for x in ledger(sheet.p)["library"]] == ["refs/ada.png"]  # the sheet's own entry, and no wish


def test_an_edit_that_cannot_run_here_says_so_and_names_the_other_way(sheet):
    assert fp_run(sheet.p, "picture", "new", "cast:Ada", "--change", "a red raincoat") == 0
    sheet.comfy.picture_nodes = ("LoadImage", "VAEEncode")
    code, out = sheet.run("r002", "--go")
    assert code == 3 and "github.com/lbouaraba/comfyui-krea2edit" in out and "Making it by hand works without it" in out and entry(sheet.p, "r002")["wanted"] and not sheet.comfy.graphs
    (sheet.p / "refs" / "ada.png").unlink()
    code, out = sheet.run("r002")
    assert "is not there any more" in out
    server.App(sheet.projects).assets("alpha")


def test_by_hand_the_parent_picture_goes_first(sheet):
    assert fp_run(sheet.p, "picture", "new", "cast:Ada", "--change", "a red raincoat", "--route", "nano-banana-3") == 0
    assert entry(sheet.p, "r002")["prompt"].startswith("The first attached picture is the one to change.")
    assert fp_run(sheet.p, "ref", "prepare", "r002") == 0
    got = json.loads((sheet.p / fp.HAND_DIR / "r002" / fp.HAND_LIST).read_text(encoding="utf-8"))
    assert [x["path"] for x in got["references"]] == ["refs/ada.png"]


def test_another_of_an_edit_starts_from_the_same_picture_and_has_no_look_to_give(sheet, capsys):
    assert fp_run(sheet.p, "picture", "new", "cast:Ada", "--change", "a red raincoat") == 0
    assert sheet.run("r002", "--go")[0] == 0
    assert fp_run(sheet.p, "ref", "another", "r002") == 0
    e = entry(sheet.p, "r003")
    assert e["parent"]["path"] == "refs/ada.png" and e["wanted"]
    lib = {x["id"]: x for x in server.App(sheet.projects).assets("alpha")["library"]}
    assert lib["r002"]["made"]["mark"] == lib["r003"]["mark"]  # what the press on the first one shows is what is made
    assert sheet.run("r003", "--n", "2", "--go")[0] == 0 and entry(sheet.p, "r003")["candidates"][0]["made_with"]["edit"]
    assert "no look of its own" in no(capsys, sheet.p, "ref", "same-look", "r002", "--about", "a mill")
    assert "no look" in no(capsys, sheet.p, "look", "add", "--of", "r002")


def test_a_new_look_of_a_library_picture_of_a_real_design_keeps_its_source(sheet):
    png(sheet.p / "refs" / "b.png")
    assert fp_run(sheet.p, "ref", "add", "refs/b.png", "--about", "a mill", "--real", "A Known Game") == 0
    assert fp_run(sheet.p, "picture", "new", "library:r002", "--change", "in snow") == 0
    e = entry(sheet.p, "r003")
    assert e["parent"]["of"] == "library:r002" and e["real"] == "A Known Game"


def test_the_presses_of_the_page(sheet):
    """Each op as the page sends it: its answer names the entry, and the change says what it is on."""
    app = server.App(sheet.projects)
    res = app.field_set("alpha", {"op": "location.picture", "name": "Hall", "about": "From the doorway", "route": "nano-banana-3-plan"})
    assert res["lines"][0].startswith("library r002 wanted: ") and res["change"]["item"] == "library:r002"
    res = app.field_set("alpha", {"op": "cast.newlook", "name": "Ada", "change": "a red raincoat", "route": "krea2"})
    assert res["change"]["item"] == "library:r003"
    assert sheet.run("r003", "--go")[0] == 0
    res = app.field_set("alpha", {"op": "ref.newlook", "id": "r003", "change": "hood up", "route": "nano-banana-3"})
    assert res["change"]["item"] == "library:r004" and entry(sheet.p, "r004")["parent"]["of"] == "library:r003"
    app.field_set("alpha", {"op": "picture.make", "id": "r004", "route": "krea2"})
    assert sheet.run("r004", "--n", "2", "--go")[0] == 0
    for op in ("remove", "restore", "keep"):
        assert app.field_set("alpha", {"op": f"picture.{op}", "id": "r004", "pick": "c02"})["change"]["item"] == "library:r004"
    assert fp.pictures.in_use(entry(sheet.p, "r004")) == "c02"
