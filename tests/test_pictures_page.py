"""The Pictures page and the run panel as they are drawn: the page's own modules run in node on a stand-in page
(page_dom.js), fed with what a real scratch desk answers. No browser, no ComfyUI."""
from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from test_find import NODE, REPO
from test_film_desk import ok, pdesk, touch  # noqa: F401  (pdesk is a fixture)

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
    ({"kind": "still", "key": "library:r002", "project": "beta"}, "A picture is being made for this project (library r002)"),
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
    ({}, "stays", ["prepare", "start"], "The picture is being made"),                                # nothing to warn of: one press
    ({"one_press": False}, "stays", ["prepare"], "Time the last run like this took 9 s"),            # else the quote and its own press
    ({"one_press": False, "problems": ["A render replaces what the ComfyUI canvas holds"]}, "stays", ["prepare"], "Problems A render replaces what the ComfyUI canvas holds"),
    ({"one_press": False, "changed": True}, "stays", ["prepare"], "Its words or look changed since the page was read"),
    ({}, "closed", ["prepare"], None),                                                               # closed while it prepared: nothing starts
    ({}, "refused", ["prepare", "start"], "Check again"),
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


@pytest.mark.parametrize("first", [{"one_press": False, "problems": ["A render replaces it"]}, "refused at the start", "refused"])
def test_only_the_press_on_the_card_starts_by_itself(page, first):
    """Check says that nothing starts: it does not, whatever the panel was opened with."""
    got = page("""
      const { runPanel } = await import('./js/runs.js');
      const calls = [];
      serve([['/model', {}], ['/run', { still: { run: null, busy: null } }],
        ['/still/prepare', (b) => { calls.push(`prepare ${b.mark}`); if (DATA.first === 'refused' && calls.length === 1) throw new Error('no'); return calls.length === 1 && DATA.first.problems ? { ...DATA.quote, ...DATA.first } : DATA.quote; }],
        ['/still/start', () => { calls.push('start'); throw new Error('no'); }]]);
      const p = runPanel({ project: 'beta' }, { kind: 'still', item: 'r001', mark: 'm1', press: true });
      document.body.appendChild(p.el);
      const opening = text(p.el);
      await settle(60);
      if (find(p.el, 'Make the picture')) { find(p.el, 'Make the picture').click(); await settle(60); }
      const at = calls.length;
      find(p.el, 'Check again').click();
      await settle(60);
      out({ opening, later: calls.slice(at), mark: calls[0], make: !!find(p.el, 'Make the picture') });
    """, {"quote": QUOTE, "first": first})
    assert got == {"opening": "Checking...", "later": ["prepare m1"], "mark": "prepare m1", "make": True}


def test_a_second_press_while_the_picture_is_made_shows_that_run_and_starts_none(page):
    got = page("""
      const { runPanel } = await import('./js/runs.js');
      serve([['/model', {}], ['/run', { still: { run: { key: 'library:r001', state: 'running' }, busy: null } }]]);
      const p = runPanel({ project: 'beta' }, { kind: 'still', item: 'r001', press: true });
      document.body.appendChild(p.el);
      await settle(60);
      out(text(p.el));
    """)
    assert "The picture is being made" in got and "Stop" in got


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


def picture(name: str, there=True) -> dict:
    return {"path": f"refs/{name}.png", "name": f"{name}.png", "kind": "image", "exists": there, "url": f"/x/{name}.png", "size": 9}


def chosen(entry: dict, stays=None) -> dict:
    """The entry with three pictures made to choose from, the second in use."""
    cs = [{"id": f"c0{i}", "file": picture(f"c0{i}"), "in_use": i == 2, "removed": False, "like": True, "seed": i} for i in (1, 2, 3)]
    return {**entry, "wanted": False, "path": "refs/c02.png", "file": picture("c02"), "candidates": cs, "stays": stays}


def test_more_than_three_wanted_rows_are_one_line_each_until_opened(pdesk, page):  # noqa: F811
    d = pdesk
    wanted(d, 5)
    got = page(PAGE + """
      await page.mount(el, ctx('pictures'));
      const drawn = () => { for (const b of el.querySelectorAll('.as-undrawn')) b.draw(); };
      drawn();
      const shut = row('r002').querySelectorAll('.as-prompt').length + (/a mill/.test(text(row('r002'))) ? 1 : 0);
      const press = !!find(row('r002'), 'Make it on this PC');
      row('r002').querySelector('.as-fold').click();
      drawn();
      out({ shut, press, open: /a mill/.test(text(row('r002'))), other: /a mill/.test(text(row('r003'))) });
    """, answers(d))
    assert got == {"shut": 0, "press": True, "open": True, "other": False}


@pytest.mark.parametrize("stays, presses, said", [(None, 2, "2 others to choose from"), ("j_s01", 0, "A take of j_s01 was made with this picture")])
def test_the_picture_in_use_stands_first_and_one_a_take_used_has_no_press(pdesk, page, stays, presses, said):  # noqa: F811
    d = pdesk
    wanted(d, 1)
    data = answers(d)
    data["one"] = chosen(data["assets"]["library"][0], stays)
    got = page("""
      const { choices } = await import('./js/making.js');
      const el = choices({ project: 'beta' }, DATA.one, {});
      out({ said: text(el), first: el.querySelectorAll('.as-choice')[0].dataset.pick,
            presses: el.all.filter((x) => x.tagName === 'BUTTON' && text(x) === 'Use this one').length });
    """, data)
    assert got["first"] == "c02" and got["presses"] == presses and said in got["said"] and "In use" in got["said"]


def test_review_with_gemini_on_a_picture_to_choose_from_lists_that_very_file(pdesk, page):  # noqa: F811
    d = pdesk
    wanted(d, 1)
    data = answers(d)
    data["one"] = chosen(data["assets"]["library"][0])
    got = page("""
      const { choices } = await import('./js/making.js');
      const asked = [];
      document.body.appendChild(Object.assign(document.createElement('div'), { id: 'overlays' }));
      serve([['/review/prepare', (body) => { asked.push(body); return {}; }], ['/model', () => DATA.model], ['/run', () => ({})]]);
      const el = choices({ project: 'beta', refreshAll: async () => {} }, DATA.one, {});
      const cells = el.querySelectorAll('.as-choice');
      find(cells.find((x) => x.dataset.pick === 'c03'), 'Review with Gemini').fire('click');
      await settle(60);
      out({ asked, presses: cells.map((x) => !!find(x, 'Review with Gemini')) });
    """, data)
    assert got["asked"][0]["file"].endswith("c03.png") and got["asked"][0]["key"] == "library:r001"
    assert got["presses"] == [False, True, True]  # the one in use has it in the row's own More


def test_a_cast_card_names_its_other_pictures_and_new_looks(pdesk, page):  # noqa: F811
    d = pdesk
    wanted(d, 1)
    data = answers(d)
    one = {**chosen(data["assets"]["library"][0]), "fills": "cast:Mara"}
    data["library"] = [one, {**one, "id": "r002", "fills": None, "candidates": [], "parent": {"of": "library:r001", "sheet_of": "Mara", "change": "a red wool coat"}}]
    got = page("""
      const { othersFor, newLooks } = await import('./js/making.js');
      const href = (a, b) => `${a}/${b}`;
      out({ others: text(othersFor(DATA.library, { path: 'refs/c02.png' }, { href })), looks: text(newLooks(DATA.library, (p) => p.sheet_of === 'Mara', { href })),
            none: othersFor(DATA.library, { path: 'refs/zed.png' }, { href }) });
    """, data)
    assert got == {"others": "2 others to choose from", "looks": "New version: a red wool coat", "none": None}


@pytest.mark.parametrize("parent, press, said", [
    ({}, True, "A new version of Mara's sheet"), ({"in_use": True}, False, "It is Mara's sheet now."),
    ({"locked": True}, False, "Mara is locked, so the sheet stays as it is.")])
def test_a_new_look_can_become_the_sheet_unless_it_is_locked(page, parent, press, said):
    entry = {"id": "r002", "wanted": False, "path": "refs/n.png", "file": picture("n"),
             "parent": {"of": "library:r001", "sheet_of": "Mara", "change": "a red wool coat", "file": picture("m"), **parent}}
    got = page("""
      const { madeFor } = await import('./js/making.js');
      const el = document.createElement('div');
      for (const x of madeFor({ project: 'beta' }, DATA, { href: (a, b) => `${a}/${b}` })) if (x) el.appendChild(x);
      out({ said: text(el), press: !!find(el, "Use it as Mara's sheet") });
    """, entry)
    assert got["press"] is press and said in got["said"]


FORMS = """
  const field = (words) => document.body.querySelectorAll('.fm-row').find((x) => text(x).startsWith(words));
  const ctx = { project: 'beta', refreshAll: async () => {}, navigate: (to) => went.push(to) };
  const went = [], sent = [];
  for (const id of ['overlays', 'toasts']) document.body.appendChild(Object.assign(document.createElement('div'), { id }));
"""


def test_a_saved_prompt_closes_and_says_what_the_guide_misses_and_nothing_else(pdesk, page):  # noqa: F811
    d = pdesk
    wanted(d, 1)
    data = answers(d)
    data["said"] = ok(d, {"op": "ref.set", "id": "r001", "fields": {"camera": "Eye level wide shot of a mill", "light": "a lamp above"}})
    data["said"]["affected"] = [{"item": "job:j_a", "text": "job j_a has takes", "kind": "stale-take"}, {"item": "library:r001", "text": "library r001 is older", "kind": "older-than"}]
    data["guide"] = {"there": True, "fields": [{"key": "hair", "words": "Hair."}]}
    got = page(FORMS + """
      const { openKreaPrompt } = await import('./js/forms.js');
      serve([['/set', (body) => { sent.push(body); return DATA.said; }], ['/krea-guide', DATA.guide], ['/voices', {}], ['/model', DATA.model], ['/assets', DATA.assets]]);
      const e = DATA.assets.library.find((x) => x.id === 'r001');
      openKreaPrompt(ctx, { ...e, look_now: { settings: { triggers: ['misty style'] } } });
      await settle();
      const before = text(document.body);
      const boxes = document.body.querySelectorAll('textarea');
      find(document.body, 'Save the prompt').click(); // a split nobody edited
      await settle();
      const unedited = text(document.body.querySelector('.fm-out'));
      boxes[7].value = 'a lamp above'; boxes[7].fire('input');
      find(document.body, 'Save the prompt').click();
      await settle();
      out({ before, said: text(document.getElementById('toasts')), open: document.body.querySelectorAll('.modal').length, sent, unedited });
    """, data)
    assert got["unedited"] == "Nothing changed." and len(got["sent"]) == 1
    assert got["sent"][0]["of"] == next(x for x in data["assets"]["library"])["write"]["of"] and len(got["sent"][0]["fields"]) == 9
    assert "puts its own words in front when the picture is made: misty style." in got["before"] and "touch" not in got["before"]
    misses = sum(not x.get("note") for x in data["said"]["check"])
    assert misses > 1 and f"The prompt of r001 is saved. The Krea guide misses {misses} things in it: they stand on its card." in got["said"]
    assert "1 thing does not agree with the rest now" in got["said"]  # its own row, and no other's
    assert "j_a" not in got["said"] and got["sent"][0]["op"] == "ref.set" and got["open"] == 0


@pytest.mark.parametrize("made, prepared, went", [
    ({"by_run": True, "prompt": "a mill"}, 1, []),                    # the press adds it and makes it
    ({"by_run": False, "route": "krea2", "prompt": "a mill"}, 1, []),
    ({"by_run": False, "route": "krea2", "prompt": None}, 0, ["#/library:r002"]),  # nothing to make it with yet
    ({"by_run": False, "by_hand": True, "route": "by-hand", "prompt": "a mill"}, 0, ["#/library:r002"]),
])
def test_another_like_this_is_one_press(page, made, prepared, went):
    got = page(FORMS + """
      const { madeBlock } = await import('./js/views/pictures.js');
      let prepared = 0;
      const calls = [];
      serve([['/set', { ok: true, lines: ['library r002 wanted'], change: { item: 'library:r002', fields: [] }, affected: [{ item: 'job:j_a', text: 'x' }] }],
        ['/still/prepare', (b) => { prepared += 1; calls.push(`${b.id} ${b.mark}`); return DATA.quote; }], ['/still/start', () => { calls.push('start'); return { ok: true, run: { key: 'library:r002', state: 'running' } }; }],
        ['/model', {}], ['/run', { still: { run: null, busy: null } }]]);
      const el = madeBlock(ctx, { id: 'r001', about: 'a mill', made: { ...DATA.made, mark: 'm9' } }, { href: (_, x) => `#/${x}`, model: {} });
      document.body.appendChild(el);
      find(el, 'Another take of this one').click();
      await settle(80);
      const during = [...went];
      const shut = find(document.body, 'Close');
      if (shut) shut.click();
      out({ prepared, calls, during, went, block: text(el) });
    """, {"made": made, "quote": {**QUOTE, "entry": "r002"}})
    assert (got["prepared"], got["during"]) == (prepared, went)
    assert got["calls"] == (["r002 m9", "start"] if prepared else []) and got["went"] == ["#/library:r002"]  # closed: it goes to the new one
    assert "job" not in got["block"]
    assert ("Same look, different subject" in got["block"]) is made["by_run"]
    assert ("Made by hand, so it has no look." in got["block"]) is bool(made.get("by_hand"))


def test_same_look_asks_for_the_subject_first_and_goes_to_the_new_picture(pdesk, page):  # noqa: F811
    d = pdesk
    wanted(d, 1)
    got = page(FORMS + """
      const { openSameLook } = await import('./js/forms.js');
      serve([['/set', (b) => { sent.push(b); return { ok: true, lines: [], change: { item: 'library:r002', fields: [] }, affected: [] }; }], ['/voices', {}], ['/model', DATA.model], ['/assets', DATA.assets]]);
      openSameLook(ctx, { id: 'r001', tags: ['hall'] }, (item) => went.push(item));
      await settle();
      const rows = document.body.querySelectorAll('.fm-row').map((x) => ({ words: text(x), folded: !!x.closest('details') }));
      const at = document.activeElement;
      const fold = text(document.body.querySelector('.fm-fold summary'));
      at.value = 'the cellar'; at.fire('input');
      find(document.body, 'Add the wanted picture').click();
      await settle();
      out({ rows, fold, label: at.getAttribute('aria-label'), sent, went, left: document.body.querySelectorAll('.modal').length });
    """, answers(d))
    assert got["label"] == "What the new picture shows" and got["rows"][0]["words"].startswith("What the new picture shows")
    assert [x["folded"] for x in got["rows"]][:2] == [False, False] and all(x["folded"] for x in got["rows"][2:])
    assert got["fold"].startswith("More: tags, cast, places, scenes")
    assert got["sent"] == [{"op": "ref.samelook", "id": "r001", "about": "the cellar"}]
    assert got["went"] == ["library:r002"] and got["left"] == 0


def test_a_picture_of_ones_own_is_one_press_from_every_place_that_lacks_one(pdesk, page):  # noqa: F811
    d = pdesk
    wanted(d, 1)
    wanted(d, 1, route="by-hand")
    ok(d, {"op": "cast.set", "name": "Ana", "about": "a tall woman"})
    got = page(PAGE + """
      const own = (x) => [...x.querySelectorAll('button')].map(text).filter((w) => w === 'Use my own picture').length;
      await page.mount(el, ctx('pictures'));
      for (const b of el.querySelectorAll('.as-undrawn')) b.draw();
      const seen = { made: own(row('r001')), hand: own(row('r002')), box: text(row('r002')).includes('Drop the image here'), top: text(el.querySelector('.as-pages')).includes('Add my own picture') };
      await page.mount(el, ctx(''));
      out({ ...seen, card: own([...el.querySelectorAll('[data-item]')].find((x) => x.dataset.item === 'cast:Ana')), top2: text(el.querySelector('.as-pages')).includes('Add my own picture') });
    """, answers(d))
    assert got == {"made": 1, "hand": 0, "box": True, "top": True, "card": 1, "top2": True}


def test_what_is_for_a_picture_made_elsewhere_is_folded_and_stays_open_once_opened(pdesk, page):  # noqa: F811
    d = pdesk
    wanted(d, 1)
    wanted(d, 1, route="by-hand")
    got = page(PAGE + """
      const draw = () => { for (const b of el.querySelectorAll('.as-undrawn')) b.draw(); };
      await page.mount(el, ctx('pictures'));
      draw();
      const fold = () => row('r001').querySelector('.as-elsewhere');
      const seen = { inside: ['Copy prompt', 'Made on', 'Generations it took', 'Drop the image here'].every((x) => text(fold()).includes(x)), shut: !fold().open, hand: !!row('r002').querySelector('.as-elsewhere') };
      fold().open = true; fold().fire('toggle');
      DATA.assets.library[0].about = 'changed';
      await page.update(ctx('pictures'));
      draw();
      out({ ...seen, still: fold().open, changed: text(row('r001')).includes('changed') });
    """, answers(d))
    assert got == {"inside": True, "shut": True, "hand": False, "still": True, "changed": True}


SLOW = """
  let done = null;
  const { api } = await import('./js/api.js');
  serve([['/set', (body) => { sent.push(body); return { ok: true, lines: ['x set'], change: { item: 'x', fields: [] }, affected: [], check: [] }; }],
    ['/krea-guide', { there: true, fields: [] }], ['/voices', {}], ['/model', DATA.model], ['/assets', DATA.assets]]);
  const real = api.set;
  api.set = async (...a) => { const r = await real(...a); await new Promise((go) => { done = go; }); return r; };
"""


def test_words_typed_in_the_nine_fields_while_they_are_saved_are_saved_next(pdesk, page):  # noqa: F811
    d = pdesk
    wanted(d, 1)
    got = page(FORMS + SLOW + """
      const { openKreaPrompt } = await import('./js/forms.js');
      openKreaPrompt(ctx, DATA.assets.library[0]);
      await settle();
      const boxes = document.body.querySelectorAll('textarea');
      const type = (n, words) => { boxes[n].value = words; boxes[n].fire('input'); };
      type(0, 'a mill at eye level');
      find(document.body, 'Save the prompt').click();
      await settle();
      type(2, 'red hair');
      done();
      await settle();
      const status = text(document.body.querySelector('.fm-foot'));
      find(document.body, 'Save the prompt').click();
      await settle();
      const open = document.body.querySelectorAll('.modal').length;
      done();
      await settle();
      out({ hair: boxes[2].value, status, second: sent[1], open, left: document.body.querySelectorAll('.modal').length });
    """, answers(d))
    assert got["hair"] == "red hair" and "1 unsaved change" in got["status"] and (got["open"], got["left"]) == (1, 0)
    assert got["second"] == {"op": "ref.set", "id": "r001", "fields": {"hair": "red hair"}}


def test_add_to_library_on_a_card_and_the_library_are_one_thing(pdesk, page):  # noqa: F811
    d = pdesk
    touch(d.projects / "beta/refs/ana.png", b"\x89PNG\r\n\x1a\nana")
    ok(d, {"op": "cast.set", "name": "Ana", "sheet": "refs/ana.png"})
    ok(d, {"op": "ref.remove", "id": "r001"})  # a sheet set before a save gave it its entry has none
    sheet = d.get("/api/projects/beta/assets")[1]["cast"][0]
    before = answers(d)
    ok(d, {"op": "ref.add", "file": sheet["sheet"]["path"], "tags": ["character"], "cast": [sheet["name"]]})
    after = answers(d)
    rid = next(x["id"] for x in after["assets"]["library"] if x["path"] == sheet["sheet"]["path"])
    got = page(PAGE + """
      const card = () => el.querySelectorAll('.lib-ref').find((x) => x.dataset.item === `cast:${DATA.name}`);
      await page.mount(el, ctx(null));
      const first = text(card());
      DATA.assets = DATA.after.assets;
      await page.update({ ...ctx(null), arrival: 2 });
      out({ first, then: text(card()), to: card().querySelectorAll('a').map((x) => x.getAttribute('href') || x.href) });
    """, {**before, "after": after, "name": sheet["name"]})
    assert "Add to library" in got["first"] and "Add to library" not in got["then"] and f"In the library as {rid}" in got["then"]
    assert f"#/p/beta/f/f01/assets/library%3A{rid}" in got["to"]  # which opens its row on Pictures


def test_words_typed_in_any_form_while_it_is_saved_stay_unsaved(pdesk, page):  # noqa: F811
    got = page(FORMS + SLOW + """
      const { fieldForm } = await import('./js/form.js');
      const make = (required) => {
        const f = fieldForm({ project: 'beta', op: 'x.set', values: { a: '1', b: '2' }, onSaved: (res, had) => { seen.push(had); f.refresh({ a: '9', b: '2' }); },
          fields: [{ key: 'a', label: 'A', kind: 'text', required }, { key: 'b', label: 'B', kind: 'text' }] });
        document.body.appendChild(f.el);
        return f;
      };
      const seen = [];
      const f = make(false);
      const [a, b] = f.el.querySelectorAll('input');
      const type = (box, words) => { box.value = words; box.fire('input'); };
      type(a, '9');
      find(f.el, 'Save').click();
      await settle();
      type(a, '99');
      type(b, '22');
      const open = !f.el.querySelector('.fm-fields').inert;
      done();
      await settle();
      const kept = [a.value, b.value, f.dirty()];
      find(f.el, 'Save').click();
      await settle();
      done();
      const add = make(true); // an add: its form goes away, so it takes no typing meanwhile
      find(add.el, 'Save').click();
      await settle();
      const shut = add.el.querySelector('.fm-fields').inert;
      done();
      await settle();
      out({ seen: seen[0], kept, open, sent, shut, after: add.el.querySelector('.fm-fields').inert });
    """, answers(pdesk))
    assert got["kept"] == ["99", "22", True] and got["seen"] == {"a": "9"} and got["open"] is True
    assert got["sent"][:2] == [{"op": "x.set", "a": "9"}, {"op": "x.set", "a": "99", "b": "22"}]
    assert (got["shut"], got["after"]) == (True, False)


def test_a_verdict_takes_the_one_note_and_a_rejection_carries_it_into_its_form(page):
    got = page(FORMS + """
      const { verdictPresses, approveTake, rejectTake } = await import('./js/verdicts.js');
      serve([['/takes/verdict', (body) => { sent.push(body); return { line: 'ok' }; }]]);
      const table = [{ key: 'identity', label: 'Another face', step: 'assets', first: 'the sheet' }];
      const el = verdictPresses((v, note) => (v === 'approve' ? approveTake('beta', 'j_a', 1, note) : rejectTake('beta', 'j_a', 1, table, '', note)));
      document.body.appendChild(el);
      const box = el.querySelector('textarea');
      box.value = ' the walk ';
      find(el, 'Approve').click();
      await settle();
      const after = box.value;
      box.value = 'wrong coat';
      find(el, 'Reject').click();
      await settle();
      const form = document.querySelector('.modal');
      const carried = form.querySelector('textarea').value;
      find(form, 'Cancel').click();
      await settle();
      const kept = box.value;
      find(el, 'Reject').click();
      await settle();
      find(document.querySelector('.modal'), 'Reject').click();
      await settle();
      out({ sent, after, carried, kept, last: box.value });
    """)
    assert got == {"sent": [{"job": "j_a", "take": 1, "verdict": "approve", "note": "the walk"},
                            {"job": "j_a", "take": 1, "verdict": "reject", "note": "wrong coat"}],
                   "after": "", "carried": "wrong coat", "kept": "wrong coat", "last": ""}
