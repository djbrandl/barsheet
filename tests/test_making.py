"""Tests for making the pictures a world still wants (scripts/film_production/pictures.py, krea_edit.py, still_run.py --n and
--like) and the desk's presses for it: the entry for a missing sheet or plate, pictures to choose from, a new look.

A stand-in ComfyUI on an ephemeral port and a stand-in workspace folder (tests/standin_comfy.py). No GPU, port 8000 is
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
    return json.loads((p / fp.LEDGER).read_text(encoding="utf-8"))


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
    assert ledger(env.p)["library"] == []


def test_a_sheet_that_came_meanwhile_and_a_locked_member_are_not_touched(env):
    assert fp_run(env.p, "picture", "want", "cast:Ada") == 0
    assert fp_run(env.p, "picture", "want", "location:Hall") == 0
    png(env.p / "refs" / "a.png")
    assert fp_run(env.p, "cast", "set", "Ada", "--sheet", "refs/a.png") == 0
    edit(env.p, lambda d: d["bible"]["locations"]["Hall"].update(state="locked"))
    assert env.run("r001", "--go")[0] == 0 and env.run("r002", "--go")[0] == 0
    led = ledger(env.p)
    assert led["bible"]["cast"]["Ada"]["sheet"] == "refs/a.png" and not led["bible"]["locations"]["Hall"].get("plate")
    assert not any(x.get("wanted") for x in led["library"])
    assert "another sheet, which stays" in led["log"][-2]["event"] and "is locked" in led["log"][-1]["event"]


def test_a_real_design_goes_by_hand(env):
    assert fp_run(env.p, "cast", "set", "Ada", "--real", "A Known Game") == 0
    assert fp_run(env.p, "picture", "want", "cast:Ada") == 0
    assert entry(env.p)["route"] == "nano-banana-3"


def test_a_wanted_picture_gets_its_route_and_its_words_on_the_press(env, capsys):
    assert fp_run(env.p, "ref", "want", "--kind", "image", "--about", "Ada in the hall", "--cast", "Ada", "--location", "Hall") == 0
    assert fp_run(env.p, "picture", "make", "r001") == 0
    e = entry(env.p)
    assert e["route"] == "krea2" and "Ada in the hall" in e["prompt"] and "pale stone" in e["prompt"] and e["prompt_fields"]
    was = ledger(env.p)
    assert fp_run(env.p, "picture", "make", "r001") == 0 and ledger(env.p) == was  # nothing left to set: nothing written
    edit(env.p, lambda d: d["library"].append({"id": "r002", "kind": "image", "wanted": True}))
    assert "Nothing is written about r002 yet" in no(capsys, env.p, "picture", "make", "r002")


def test_the_page_says_what_the_press_would_do(env):
    assert fp_run(env.p, "cast", "add", "Bo") == 0
    app = server.App(env.projects)
    a = app.assets("alpha")
    ada, bo = a["cast"]
    assert ada["make"]["entry"] is None and "green wool coat" in ada["make"]["prompt"] and not ada["make"]["by_hand"]
    assert bo["make"] == {"entry": None, "prompt": None, "by_hand": False}
    assert ledger(env.p)["library"] == []  # reading makes nothing
    assert fp_run(env.p, "picture", "want", "cast:Ada") == 0
    assert app.assets("alpha")["cast"][0]["make"]["entry"] == "r001"


QUOTE = """
  document.body.appendChild(Object.assign(document.createElement('div'), { id: 'overlays' }));
  const sent = [];
  let prompt = 'a mill';
  serve([['/still/prepare', (body) => { sent.push(body); return { quote: 'q', entry: body.id, prompt, look: row0().look_now, settings: row0().look_now.settings,
      check: [], problems: [], one_press: true, n: body.n || 1, choose: !!body.n }; }],
    ['/still/start', (body) => { sent.push(body); return { run: { key: 'library:r001', state: 'running', n: 4, made: 1 } }; }],
    ['/run', { still: { run: null, busy: null } }], ['/assets', () => DATA.assets], ['/refs', () => DATA.refs], ['/model', () => DATA.model]]);
  const row0 = () => DATA.assets.library[0];
  const press = async (words) => { find(el, words).click(); await settle(); };
  await page.mount(el, ctx('pictures'));
  for (const b of el.querySelectorAll('.as-undrawn')) b.draw();
"""


@NODE
def test_a_press_starts_only_what_the_card_showed(pdesk, page):  # noqa: F811
    ok(pdesk, {"op": "ref.want", "kind": "image", "about": "a mill", "route": "krea2", "prompt": "a mill"})
    data = answers(pdesk)
    got = page(PAGE + QUOTE + """
      await press('Make 4 to choose from');
      const first = sent.splice(0);
      prompt = 'a barn'; // written meanwhile, and this page has not read it yet
      await press('Make 4 to choose from');
      const modal = document.querySelectorAll('.modal').pop();
      out({ first, then: sent, says: text(modal) });
    """, data)
    assert got["first"] == [{"id": "r001", "n": 4}, {"quote": "q", "confirm": "r001"}]
    assert got["then"] == [{"id": "r001", "n": 4}]  # asked, not started
    assert "changed since the page showed it" in got["says"] and "a barn" in got["says"]


@NODE
def test_one_row_and_one_count_for_a_sheet_that_is_wanted_twice_over(pdesk, page):  # noqa: F811
    d = pdesk
    ok(d, {"op": "cast.set", "name": "Mara", "about": "sixty, grey plait"})
    was = answers(d)
    ok(d, {"op": "cast.want", "name": "Mara"})
    code = PAGE + """
      await page.mount(el, ctx('pictures'));
      for (const b of el.querySelectorAll('.as-undrawn')) b.draw();
      const at = el.querySelectorAll('[data-item]').find((x) => x.dataset.item === 'wanted:cast:Mara');
      out({ tab: text(el.querySelector('.as-pages')), row: text(at), rows: el.querySelectorAll('.as-item').filter((x) => text(x).includes("Mara's sheet")).length });
    """
    a, b = page(code, was), page(code, answers(d))
    assert a["tab"] == b["tab"] and a["rows"] == b["rows"] == 1
    assert "Make it" in a["row"] and "Make 4 to choose from" in b["row"] and "It becomes Mara's sheet." in b["row"]
