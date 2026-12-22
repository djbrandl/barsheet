"""The Pictures page and the run panel as they are drawn: the page's own modules run in node on a stand-in page
(page_dom.js), fed with what a real scratch desk answers. No browser, no ComfyUI."""
from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from test_find import NODE, REPO
from test_film_desk import ok, pdesk  # noqa: F401  (pdesk is a fixture)

pytestmark = NODE

HEAD = """
  await import('./page_dom.js');
  const { readFileSync } = await import('node:fs');
  globalThis.location = { origin: 'http://127.0.0.1', hash: '' };
  const DATA = JSON.parse(readFileSync('data.json', 'utf-8'));
  const out = (x) => { console.log(JSON.stringify(x)); process.exit(0); };
  const text = (el) => el.textContent.replace(/\\s+/g, ' ').trim();
  const find = (el, words) => el.all.find((x) => x.tagName === 'BUTTON' && text(x) === words);
"""
PAGE = """
  const page = (await import('./js/views/assets.js')).default;
  const el = document.createElement('div');
  document.body.appendChild(el);
  const ctx = (item) => ({ project: 'beta', film: 'f01', item, arrival: 1, data: DATA.project, refreshAll: async () => {},
    refreshProject: async () => {}, navigate() {}, discuss() {} });
  serve([['/assets', () => DATA.assets], ['/refs', () => DATA.refs], ['/model', () => DATA.model]]);
  const row = (id) => el.querySelectorAll('[data-item]').find((x) => x.dataset.item === `library:${id}`);
"""


@pytest.fixture
def page(tmp_path):
    """page(code, data): what `code`, run beside the desk's own modules, hands to out()."""
    def run(code: str, data=None) -> dict:
        at = tmp_path / "page"
        shutil.copytree(REPO / "scripts/film_production/desk/static/js", at / "js", dirs_exist_ok=True)
        shutil.copy(REPO / "tests/page_dom.js", at)
        (at / "package.json").write_text('{"type": "module"}', encoding="utf-8")
        (at / "data.json").write_text(json.dumps(data), encoding="utf-8")
        got = subprocess.run(["node", "--input-type=module", "-e", HEAD + code], cwd=at, capture_output=True, text=True,
                             encoding="utf-8", timeout=60)
        assert got.returncode == 0 and got.stdout, got.stderr
        return json.loads(got.stdout)
    return run


def answers(d) -> dict:
    get = lambda rest: d.get(f"/api/projects/beta{rest}")[1]  # noqa: E731
    return {"project": get(""), "assets": get("/assets?film=f01"), "refs": get("/refs?film=f01"), "model": get("/model?film=f01")}


def wanted(d, n: int, route="krea2") -> None:
    for i in range(n):
        ok(d, {"op": "ref.want", "kind": "image", "about": f"picture {i + 1}", "route": route, "prompt": "a mill"})


def test_the_two_counts_of_what_is_wanted_are_one_number(pdesk, page):  # noqa: F811
    d = pdesk
    ok(d, {"op": "cast.set", "name": "Mara", "about": "sixty"})          # a cast member, a place and three entries
    ok(d, {"op": "location.set", "name": "Mill", "about": "a stone mill"})
    wanted(d, 3)
    data = answers(d)
    a = data["assets"]
    n = 3 + sum(1 for x in a["cast"] if not (x["sheet"] or {}).get("exists")) + sum(1 for x in a["places"] if not (x["plate"] or {}).get("exists"))
    got = page(PAGE + """
      await page.mount(el, ctx('pictures'));
      const section = el.querySelectorAll('.section').find((x) => x.dataset.item === 'section:wanted');
      const seen = { tab: text(el.querySelector('.as-pages')), section: text(section.querySelector('.count')) };
      await page.update({ ...ctx(null), arrival: 2 });
      out({ ...seen, assets: text(el.querySelector('.as-pages')) });
    """, data)
    assert n >= 5 and got["section"] == str(n)
    assert f"Pictures ({n} wanted)" in got["tab"] and f"Pictures ({n} wanted)" in got["assets"]


def test_what_is_typed_on_one_row_stays_when_a_look_is_chosen_on_another(pdesk, page):  # noqa: F811
    d = pdesk
    wanted(d, 2)
    ok(d, {"op": "look.add", "title": "dusk"})
    before = answers(d)
    ok(d, {"op": "look.use", "id": "LK001", "ref": "r002"})
    after = answers(d)
    got = page(PAGE + """
      const drawn = () => { for (const b of el.querySelectorAll('.as-undrawn')) b.draw(); };
      await page.mount(el, ctx('pictures'));
      drawn();
      const boxes = () => row('r001').querySelectorAll('.as-fill input');
      const [surface, uses] = boxes();
      surface.value = 'Gemini a'; surface.fire('input');
      uses.value = '2'; uses.fire('input');
      const was = text(row('r002'));
      DATA.assets = DATA.after.assets; DATA.model = DATA.after.model;
      await page.update(ctx('pictures'));
      drawn();
      out({ same: boxes()[0] === surface, typed: boxes().slice(0, 2).map((x) => x.value), other: row('r002').querySelectorAll('.as-fill input')[0].value,
            changed: was !== text(row('r002')) });
    """, {**before, "after": after})
    assert got == {"same": False, "typed": ["Gemini a", "2"], "other": "", "changed": True}


def test_with_600_pictures_only_the_rows_near_the_screen_are_drawn(pdesk, page):  # noqa: F811
    d = pdesk
    wanted(d, 1)
    data = answers(d)
    (one,) = data["assets"]["library"]
    data["assets"]["library"] = [{**one, "id": f"r{i:03d}", "about": f"picture {i}"} for i in range(1, 601)]
    got = page(PAGE + """
      const lists = () => el.querySelector('.as-list').children; // a row is 260 high; the box shows 800 from `top` on
      let top = 0;
      globalThis.place = (x) => { const i = lists().indexOf(x); return { top: i * 260 - top, bottom: i * 260 + 260 - top, left: 0, right: 100 }; };
      Object.getPrototypeOf(el).scrollIntoView = function () { const i = lists().indexOf(this); if (i >= 0) top = i * 260 - 270; };
      const count = () => el.querySelectorAll('.as-item').filter((x) => /^library:/.test(x.dataset.item)).length;
      await page.mount(el, ctx('pictures'));
      const undrawn = el.querySelectorAll('.as-undrawn').length;
      await page.update({ ...ctx('library:r500'), arrival: 2 });
      out({ undrawn, near: count(), named: row('r500').className, words: text(row('r500')).includes('picture 500'),
            far: row('r020').className, left: el.querySelectorAll('.as-undrawn').length });
    """, data)
    assert got["undrawn"] == 600 and got["left"] + got["near"] == 600 and 5 <= got["near"] <= 30
    assert got["named"] == "as-item as-marked" and got["words"] and got["far"] == "as-undrawn"


def test_a_going_render_leads_to_where_it_is_seen(page):
    got = page("""
      const { runningHref } = await import('./js/nav.js');
      const films = [{ id: 'f01' }, { id: 'f02' }];
      out([runningHref('beta', 'f02', films, true), runningHref('beta', null, films, true), runningHref('beta', 'f02', films, false),
           runningHref('beta', null, films, false), runningHref('beta', null, [], true), runningHref('beta', null, null, true)]);
    """)
    assert got == ["#/p/beta/f/f02/assets/pictures", "#/p/beta/f/f01/assets/pictures", "#/p/beta/f/f02/shots", "#/p/beta", "#/p/beta", "#/p/beta"]


@pytest.mark.parametrize("busy, said", [
    ({"kind": "still", "key": "library:r002", "project": "beta"}, "A still render is going for this project (library:r002)"),
    ({"kind": "paid", "job": "j_a", "project": "alpha"}, "A paid take is going for the world alpha (j_a)"),
    ({"kind": "local", "job": "j1", "project": "beta"}, "A local render is going for this project (j1)")])
def test_the_busy_line_names_the_kind_of_run_that_is_going(page, busy, said):
    got = page("""
      const { runPanel } = await import('./js/runs.js');
      serve([['/model', {}], ['/run', { still: { run: null, busy: DATA } }]]);
      const p = runPanel({ project: 'beta' }, { kind: 'still', item: 'r001' });
      document.body.appendChild(p.el);
      await settle();
      out(text(p.el));
    """, busy)
    assert said in got and "a start now would be refused" in got


def test_the_by_hand_press_copies_first_and_says_what_happened(pdesk, page):  # noqa: F811
    d = pdesk
    wanted(d, 1, route="nano-banana-3")
    data = answers(d)
    got = page(PAGE + """
      const said = [], sent = [];
      let copies = true;
      Object.defineProperty(globalThis, 'navigator', { configurable: true, value: { clipboard: { writeText: async (t) => { if (!copies) throw new Error('no'); sent.push(t); } } } });
      document.createRange = () => ({ selectNodeContents(x) { sent.push(`selected: ${text(x)}`); } });
      globalThis.getSelection = () => ({ removeAllRanges() {}, addRange() {} });
      let answer = { folder: 'C:/x/by_hand/r001', opened: true, references: ["Mara's sheet"] };
      serve([['/hand/prepare', (body) => { sent.push(body); return answer; }], ['/assets', DATA.assets], ['/refs', DATA.refs], ['/model', DATA.model]]);
      await page.mount(el, ctx('pictures'));
      for (const b of el.querySelectorAll('.as-undrawn')) b.draw();
      const press = async () => { el.all.find((x) => x.tagName === 'BUTTON' && /^(Copy prompt|Copied)/.test(text(x))).click(); await settle(); said.push(text(row('r001'))); };
      await press();
      copies = false;
      answer = { folder: 'C:/x/by_hand/r001', opened: false, references: [] };
      await press();
      out({ sent, said });
    """, data)
    body = {"id": "r001", "prompt": "a mill"}
    assert got["sent"] == ["a mill", body, "selected: a mill", body]
    assert "The prompt is copied. The folder is open, with 1 reference in the prompt's order: C:/x/by_hand/r001" in got["said"][0]
    assert "The browser would not copy" in got["said"][1] and "is copied" not in got["said"][1] and "by_hand" not in got["said"][1]


QUOTE = {"quote": "q1", "entry": "r001", "expires_s": 600, "problems": [], "one_press": True, "time": "the last run like this took 9 s",
         "settings": {"loras": []}, "look": {}, "check": [], "prompt": "a mill"}


@pytest.mark.parametrize("quote, how, calls, said", [
    ({}, "stays", ["prepare", "start"], "The still render is going"),                                # nothing to warn of: one press
    ({"one_press": False}, "stays", ["prepare"], "Time the last run like this took 9 s"),            # else the quote and its own press
    ({"one_press": False, "problems": ["A render replaces what the ComfyUI canvas holds"]}, "stays", ["prepare"], "Problems A render replaces what the ComfyUI canvas holds"),
    ({}, "closed", ["prepare"], None),                                                               # closed while it prepared: nothing starts
    ({}, "refused", ["prepare", "start"], "Prepare again"),
])
def test_the_press_on_a_card_makes_the_picture_or_says_what_stands_first(page, quote, how, calls, said):
    got = page("""
      const { runPanel } = await import('./js/runs.js');
      const calls = [];
      let run = null, p = null;
      serve([['/model', {}],
        ['/still/prepare', () => { calls.push('prepare'); if (DATA.how === 'closed') p.el.remove(); return DATA.quote; }],
        ['/still/start', (b) => { calls.push('start'); if (DATA.how === 'refused') throw new Error('no'); run = { key: 'library:r001', state: 'running' }; return { ok: true, run }; }],
        ['/run', () => ({ still: { run, busy: null } })]]);
      p = runPanel({ project: 'beta' }, { kind: 'still', item: 'r001', press: true });
      document.body.appendChild(p.el);
      await settle(60);
      out({ calls, text: text(p.el).replace(/([a-z])(A render)/, '$1 $2') });
    """, {"quote": {**QUOTE, **quote}, "how": how})
    assert got["calls"] == calls
    if said:
        assert said.replace(" ", "") in got["text"].replace(" ", ""), got["text"]


def test_a_second_press_while_the_picture_is_made_shows_that_run_and_starts_none(page):
    got = page("""
      const { runPanel } = await import('./js/runs.js');
      serve([['/model', {}], ['/run', { still: { run: { key: 'library:r001', state: 'running' }, busy: null } }]]);
      const p = runPanel({ project: 'beta' }, { kind: 'still', item: 'r001', press: true });
      document.body.appendChild(p.el);
      await settle(60);
      out(text(p.el));
    """)
    assert "The still render is going" in got and "Stop" in got


def test_the_run_queue_names_a_picture_that_is_being_made(page):
    got = page("""
      const queue = (await import('./js/views/queue.js')).default;
      serve([['/queue/canvas', { reachable: true, running: 1, pending: 0, holds: false, id: null, lines: [] }],
        ['/queue', { going: [{ kind: 'still', world: 'beta', title: 'Beta', what: 'library:r002', started: null, time: null }],
          rows: [], unread: [], broken: false, total: { usd: 0, priced: 0, unpriced: 0 } }]]);
      const el = document.createElement('div');
      document.body.appendChild(el);
      queue.mount(el, { refreshProjects: async () => {}, navigate() {} });
      await settle();
      out(text(el));
    """)
    assert "A picture on this PC: library r002" in got


@pytest.mark.parametrize("state, opens", [("done", True), ("stopped", False), ("failed", False)])
def test_a_run_that_made_no_picture_offers_none_to_open(page, state, opens):
    got = page("""
      const { runPanel } = await import('./js/runs.js');
      let asked = 0;
      serve([['/model', {}], ['/run', () => ({ still: { run: { key: 'library:r001', state: asked++ ? DATA.state : 'running', outcome: 'It ended.' }, busy: null } })]]);
      const p = runPanel({ project: 'beta', refreshAll: async () => {}, refreshProject: async () => {} }, { kind: 'still', item: 'r001' });
      document.body.appendChild(p.el);
      await new Promise((r) => setTimeout(r, 4500));
      out(text(p.el));
    """, {"state": state})
    assert "It ended." in got and ("Open the picture" in got) is opens
