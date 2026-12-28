"""The Pictures page and the run panel as they are drawn: the page's own modules run in node on a stand-in page
(page_dom.js), fed with what a real scratch desk answers. No browser, no ComfyUI."""
from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from test_find import NODE, REPO
from film_production import fp  # noqa: E402
from film_production.core import stills  # noqa: E402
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
  const { setNames } = await import('./js/names.js');
  setNames(DATA.project.names);
  const el = document.createElement('div');
  document.body.appendChild(el);
  const ctx = (item) => ({ project: 'beta', film: 'f01', item, arrival: 1, data: DATA.project, refreshAll: async () => {},
    refreshProject: async () => {}, navigate() {}, discuss() {}, setFocus() {} });
  serve([['/assets', () => DATA.assets], ['/refs', () => DATA.refs], ['/model', () => DATA.model]]);
  const bar = () => document.getElementById('bar');
  const presses = () => bar().all.filter((x) => x.tagName === 'BUTTON' || x.tagName === 'A').map(text);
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


def test_what_is_not_made_yet_stands_apart_and_a_person_without_a_picture_says_so(pdesk, page):  # noqa: F811
    d = pdesk
    ok(d, {"op": "cast.set", "name": "Mara", "about": "sixty"})
    ok(d, {"op": "location.set", "name": "Mill", "about": "a stone mill"})
    wanted(d, 3)
    got = page(PAGE + """
      await page.mount(el, ctx('pictures'));
      const [first] = el.querySelectorAll('.as-cells');
      out({ list: el.querySelectorAll('.as-row').map(text), said: text(el.querySelector('.col-p h2') || el), cells: first.children.map(text),
        marks: [...first.querySelectorAll('.mk'), ...el.querySelectorAll('.as-row-none .mk')].map((x) => x.getAttribute('aria-label')) });
    """, answers(d))
    assert got["cells"] == [f"Picture {i}" for i in (1, 2, 3)]
    assert "Mara" in got["list"] and "Mill" in got["list"] and "All pictures (3)" in got["list"]
    assert got["marks"][:3] == ["Not made yet"] * 3 and got["marks"].count("no picture yet") >= 2  # shown as a mark, and read aloud


def test_what_is_typed_beside_a_picture_stays_when_its_look_changes(pdesk, page):  # noqa: F811
    d = pdesk
    wanted(d, 1)
    ok(d, {"op": "look.add", "title": "dusk"})
    before = answers(d)
    ok(d, {"op": "look.use", "id": "LK001", "ref": "r001"})
    after = answers(d)
    got = page(PAGE + """
      await page.mount(el, ctx('library:r001'));
      const boxes = () => el.querySelectorAll('.as-fill input');
      const [surface, uses] = boxes();
      surface.value = 'Gemini a'; surface.fire('input');
      uses.value = '2'; uses.fire('input');
      const was = text(el);
      DATA.assets = DATA.after.assets; DATA.model = DATA.after.model;
      await page.update(ctx('library:r001'));
      out({ same: boxes()[0] === surface, typed: boxes().map((x) => x.value), changed: was !== text(el) });
    """, {**before, "after": after})
    assert got == {"same": False, "typed": ["Gemini a", "2"], "changed": True}


def test_with_600_pictures_each_has_its_address_and_none_is_loaded_before_it_is_near(pdesk, page):  # noqa: F811
    d = pdesk
    wanted(d, 1)
    data = answers(d)
    (one,) = data["assets"]["library"]
    data["assets"]["library"] = [{**one, "id": f"r{i:03d}", "about": f"picture {i}", "to_make": False, "path": f"refs/{i}.png", "file": picture(str(i))} for i in range(1, 601)]
    got = page(PAGE + """
      await page.mount(el, ctx('pictures'));
      const cells = el.querySelectorAll('.as-cell');
      out({ n: cells.length, lazy: cells.every((x) => x.children[0].getAttribute('loading') === 'lazy'), to: cells[499].getAttribute('href') });
    """, data)
    assert got == {"n": 600, "lazy": True, "to": "#/p/beta/f/f01/assets/library%3Ar500"}


def test_a_going_render_leads_to_where_it_is_seen(page):
    got = page("""
      const { runningHref } = await import('./js/nav.js');
      const films = [{ id: 'f01' }, { id: 'f02' }];
      out([runningHref('beta', 'f02', films, true), runningHref('beta', null, films, true), runningHref('beta', 'f02', films, false),
           runningHref('beta', null, films, false), runningHref('beta', null, [], true), runningHref('beta', null, null, true)]);
    """)
    assert got == ["#/p/beta/f/f02/assets/pictures", "#/p/beta/f/f01/assets/pictures", "#/p/beta/f/f02/shoot", "#/p/beta", "#/p/beta", "#/p/beta"]


@pytest.mark.parametrize("busy, said", [
    ({"kind": "still", "key": "library:r002", "project": "beta"}, "A picture is being made now; a start"),
    ({"kind": "paid", "job": "j_a", "project": "alpha"}, "A paid video is going for the world alpha; a start"),
    ({"kind": "local", "job": "j1", "project": "beta"}, "A local render is going now: j1; a start")])
def test_the_busy_line_names_the_kind_of_run_that_is_going(page, busy, said):
    got = page("""
      const { runPanel } = await import('./js/runs.js');
      serve([['/model', {}], ['/run', { still: { run: null, busy: DATA } }]]);
      const p = runPanel({ project: 'beta' }, { kind: 'still', item: 'r001' });
      document.body.appendChild(p.el);
      await settle();
      out(text(p.el));
    """, busy)
    assert said in got and "a start would be refused" in got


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
      await page.mount(el, ctx('library:r001'));
      const press = async () => { el.all.find((x) => x.tagName === 'BUTTON' && /^(Copy prompt|Copied)/.test(text(x))).click(); await settle(); said.push(text(el)); };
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
    ({"one_press": False, "changed": True}, "stays", ["prepare"], "Its words or recipe changed since the page was read"),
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
    cs = [{"n": i, "file": picture(f"c0{i}"), "in_use": i == 2, "removed": False, "like": True, "seed": i} for i in (1, 2, 3)]
    return {**entry, "to_make": False, "path": "refs/c02.png", "file": picture("c02"), "takes": cs, "stays": stays}


@pytest.mark.parametrize("stays, presses, said", [(None, 2, "2 others to choose from"), ("j_s01", 0, "A version of j_s01 was made with this picture")])
def test_the_picture_in_use_stands_first_and_one_a_take_used_has_no_press(pdesk, page, stays, presses, said):  # noqa: F811
    d = pdesk
    wanted(d, 1)
    data = answers(d)
    data["one"] = chosen(data["assets"]["library"][0], stays)
    got = page("""
      const { choices } = await import('./js/making.js');
      const el = choices({ project: 'beta' }, DATA.one, {});
      out({ said: text(el), used: el.querySelectorAll('.as-choice').filter((x) => x.querySelector('.mk')).map((x) => [String(x.dataset.take), x.className, x.querySelector('.mk').getAttribute('aria-label')]), first: String(el.querySelectorAll('.as-choice')[0].dataset.take),
            presses: el.all.filter((x) => x.tagName === 'BUTTON' && text(x) === 'Use this').length });
    """, data)
    assert got["first"] == "2" and got["presses"] == presses and said in got["said"]
    assert got["used"] == [["2", "as-choice used", "In use"]]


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
      find(cells.find((x) => String(x.dataset.take) === '3'), 'Check with Gemini').fire('click');
      await settle(60);
      out({ asked, presses: cells.map((x) => !!find(x, 'Check with Gemini')) });
    """, data)
    assert got["asked"][0]["file"].endswith("c03.png") and got["asked"][0]["key"] == "library:r001"
    assert got["presses"] == [False, True, True]  # the one in use has it in the row's own More


def test_the_new_versions_of_a_picture_are_named_by_their_change(pdesk, page):  # noqa: F811
    d = pdesk
    wanted(d, 1)
    data = answers(d)
    one = {**chosen(data["assets"]["library"][0]), "fills": "cast:Mara"}
    data["library"] = [one, {**one, "id": "r002", "fills": None, "takes": [], "parent": {"of": "library:r001", "sheet_of": "Mara", "change": "a red wool coat"}}]
    got = page("""
      const { newLooks } = await import('./js/making.js');
      out(text(newLooks(DATA.library, (p) => p.sheet_of === 'Mara', { href: (a, b) => `${a}/${b}` })));
    """, data)
    assert got == "New version: a red wool coat"


@pytest.mark.parametrize("parent, press, said", [
    ({}, True, "A new version of Mara's picture"), ({"in_use": True}, False, "It is Mara's picture now."),
    ({"locked": True}, False, "Mara is locked, so the picture stays as it is.")])
def test_a_new_look_can_become_the_sheet_unless_it_is_locked(page, parent, press, said):
    entry = {"id": "r002", "to_make": False, "path": "refs/n.png", "file": picture("n"),
             "parent": {"of": "library:r001", "sheet_of": "Mara", "change": "a red wool coat", "file": picture("m"), **parent}}
    got = page("""
      const { madeFor } = await import('./js/making.js');
      const el = document.createElement('div');
      for (const x of madeFor({ project: 'beta' }, DATA, { href: (a, b) => `${a}/${b}` })) if (x) el.appendChild(x);
      out({ said: text(el), press: !!find(el, "Use as Mara's picture") });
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
      out({ before, said: text(document.getElementById('note')), open: document.body.querySelectorAll('.modal').length, sent, unedited });
    """, data)
    assert got["unedited"] == "Nothing changed." and len(got["sent"]) == 1
    assert got["sent"][0]["of"] == next(x for x in data["assets"]["library"])["write"]["of"] and len(got["sent"][0]["fields"]) == 9
    assert "puts its own words in front when the picture is made: misty style." in got["before"] and "touch" not in got["before"]
    misses = sum(not x.get("note") for x in data["said"]["check"])
    assert misses > 1 and f"The prompt is saved. The Krea guide misses {misses} things in it: they stand on its page." in got["said"]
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
      const el = madeBlock(ctx, { id: 'r001', about: 'a mill', made: { ...DATA.made, mark: 'm9' } }, { href: (_, x) => `#/${x}`, model: { vocab: { picture_makers: DATA.makers } } });
      document.body.appendChild(el);
      find(el, 'Another like this').click();
      await settle(80);
      const during = [...went];
      const shut = find(document.body, 'Close');
      if (shut) shut.click();
      out({ prepared, calls, during, went, block: text(el) });
    """, {"made": made, "makers": stills.rows(), "quote": {**QUOTE, "entry": "r002"}})
    assert (got["prepared"], got["during"]) == (prepared, went)
    assert got["calls"] == (["r002 m9", "start"] if prepared else []) and got["went"] == ["#/library:r002"]  # closed: it goes to the new one
    assert "job" not in got["block"]
    assert ("Same recipe, different subject" in got["block"]) is made["by_run"]
    assert ("Made by hand, so it has no recipe." in got["block"]) is bool(made.get("by_hand"))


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
    assert got["fold"].startswith("More: name, tags, characters, places, props, scenes")
    assert got["sent"] == [{"op": "ref.samelook", "id": "r001", "about": "the cellar"}]
    assert got["went"] == ["library:r002"] and got["left"] == 0


def test_a_picture_of_ones_own_is_one_press_from_every_place_that_lacks_one(pdesk, page):  # noqa: F811
    d = pdesk
    wanted(d, 1)
    wanted(d, 1, route="by-hand")
    ok(d, {"op": "cast.set", "name": "Ana", "about": "a tall woman"})
    got = page(PAGE + """
      const seen = {};
      await page.mount(el, ctx('pictures'));
      for (const at of ['pictures', 'library:r001', 'library:r002', 'cast:Ana']) {
        await page.update({ ...ctx(at), arrival: at });
        seen[at] = presses().filter((w) => /my own/.test(w));
      }
      out(seen);
    """, answers(d))
    assert got == {"pictures": ["Add my own picture"], **{k: ["Use my own picture"] for k in ("library:r001", "library:r002", "cast:Ana")}}


def test_what_is_for_a_picture_made_elsewhere_is_folded_and_stays_open_once_opened(pdesk, page):  # noqa: F811
    d = pdesk
    wanted(d, 1)
    wanted(d, 1, route="by-hand")
    got = page(PAGE + """
      await page.mount(el, ctx('library:r002'));
      const fold = () => el.querySelector('.as-elsewhere');
      const hand = !!fold();
      await page.update({ ...ctx('library:r001'), arrival: 2 });
      const seen = { inside: ['Copy prompt', 'Made on', 'Tries it took'].every((x) => text(fold()).includes(x)), shut: !fold().open, hand };
      fold().open = true; fold().fire('toggle');
      DATA.assets.library[0].about = 'changed';
      await page.update({ ...ctx('library:r001'), arrival: 2 });
      out({ ...seen, still: fold().open, changed: el.all.some((x) => x.value === 'changed' || text(x) === 'changed') });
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


def test_a_sheet_written_by_hand_as_a_path_is_in_the_library_and_in_use_at_once(pdesk, page):  # noqa: F811
    d = pdesk
    touch(d.projects / "beta/refs/ana.png", b"\x89PNG\r\n\x1a\nana")
    ok(d, {"op": "cast.set", "name": "Ana", "sheet": "refs/ana.png"})
    led = d.ledger("beta")  # as a ledger from before 2026-12-27 holds it
    led["library"] = []
    led["bible"]["cast"]["Ana"].pop("guises")
    led["bible"]["cast"]["Ana"]["sheet"] = "refs/ana.png"
    (d.projects / "beta" / fp.LEDGER).write_text(json.dumps(led), encoding="utf-8")
    ana = d.get("/api/projects/beta/assets")[1]["cast"][0]
    assert ana["sheet"]["path"] == "refs/ana.png" and ana["pictures"] == [ana["in_use"]]
    got = page(PAGE + """
      await page.mount(el, ctx('cast:Ana'));
      out(text(el));
    """, answers(d))
    assert "No take sends it yet." in got  # said of the one in use alone


def test_a_character_has_its_pictures_side_by_side_with_the_same_presses_on_each(pdesk, page):  # noqa: F811
    d = pdesk
    for name in ("ana", "side"):
        touch(d.projects / f"beta/refs/{name}.png", b"\x89PNG\r\n\x1a\n" + name.encode())
    ok(d, {"op": "cast.set", "name": "Ana", "about": "a tall woman", "sheet": "refs/ana.png"})
    ok(d, {"op": "ref.add", "file": "refs/side.png", "cast": ["Ana"], "name": "From the side"})
    ok(d, {"op": "cast.picture", "name": "Ana", "about": "Her face, from the front", "route": "nano-banana-3-plan"})
    ok(d, {"op": "ref.want", "kind": "image", "about": "the mill at night", "route": "krea2"})  # nobody's: not on her page
    got = page(PAGE + """
      await page.mount(el, ctx('cast:Ana'));
      const cards = el.querySelectorAll('.pic-card').map((x) => ({ item: x.dataset.item, used: x.classList.contains('used'), name: text(x.querySelector('figcaption')),
        mark: (x.querySelector('figcaption .mk') || { getAttribute: () => null }).getAttribute('aria-label'),
        presses: x.all.filter((y) => y.tagName === 'BUTTON' && !y.classList.contains('pic-open')).map(text) }));
      out({ head: el.all.filter((x) => x.tagName === 'H2').map(text).includes('Pictures') ? 'Pictures' : '', cards, tile: text(el.querySelector('.pic-add')), bar: presses(),
        rows: el.querySelectorAll('.as-row').filter((x) => x.getAttribute('aria-current') === 'true').map(text) });
    """, answers(d))
    assert got["head"] == "Pictures" and got["tile"].startswith("Add picture") and got["bar"][:2] == ["Use my own picture", "Add picture"]
    assert [(c["item"], c["used"], c["mark"]) for c in got["cards"]] == [("library:r001", True, "In use"), ("library:r002", False, None), ("library:r003", False, "not made yet")]
    assert [c["name"] for c in got["cards"]][1:] == ["From the side", "Her face, from the front"]
    assert got["cards"][1]["presses"][0] == "Use this" and "Make a new version" in got["cards"][1]["presses"] and got["cards"][1]["presses"][-1] == "Remove this picture"
    assert got["cards"][2]["presses"][0] == "Make it with Nano Banana 3" or got["cards"][2]["presses"][0].startswith("Make it")
    assert all(c["presses"][-1] == "Remove this picture" for c in got["cards"]) and got["rows"] == ["Ana3"]  # her row counts them


def test_add_picture_asks_what_it_shows_and_what_makes_it(pdesk, page):  # noqa: F811
    d = pdesk
    touch(d.projects / "beta/refs/ana.png", b"\x89PNG\r\n\x1a\nana")
    ok(d, {"op": "cast.set", "name": "Ana", "about": "a tall woman", "sheet": "refs/ana.png"})
    got = page(PAGE + """
      for (const id of ['overlays', 'toasts']) document.body.appendChild(Object.assign(document.createElement('div'), { id }));
      const sent = [], asked = [];
      serve([['/set', (b) => { sent.push(b); return { ok: true, lines: [], change: { item: 'library:r002', n: 9, fields: [] }, affected: [] }; }],
        ['/still/prepare', (b) => { asked.push(b.id); return { quote: 'q', entry: b.id, prompt: 'p', one_press: false, changed: false, blocked: [], notices: [], look: {}, settings: {} }; }],
        ['/run', { still: { run: null, busy: null } }], ['/assets', () => DATA.assets], ['/refs', () => DATA.refs], ['/model', () => DATA.model]]);
      await page.mount(el, ctx('cast:Ana'));
      el.querySelector('.pic-add').fire('click');
      await settle();
      const box = document.body.querySelector('.modal');
      const areas = box.querySelectorAll('textarea');
      const makers = box.querySelectorAll('.made-with').map(text);
      const said = () => text(box.querySelector('[role=status]'));
      const first = said();
      areas[1].value = 'Her face, from the front'; areas[1].fire('input');
      const krea = said();
      const plan = box.querySelectorAll('.made-with input').find((x) => x.value === 'nano-banana-3-plan');
      plan.checked = true; plan.fire('change');
      const google = said();
      const buttons = () => box.querySelectorAll('.modal-foot .btn').filter((x) => !x.hidden).map(text);
      const offered = buttons();
      const hand = box.querySelectorAll('.made-with input').find((x) => x.value === 'nano-banana-3');
      hand.checked = true; hand.fire('change');
      const byHand = buttons();
      plan.checked = true; plan.fire('change');
      areas[0].value = 'a tall woman in a red coat';
      find(box, 'Make it').click();
      await settle(80);
      out({ title: text(box.querySelector('.modal-head')), look: areas[0].defaultValue || 'a tall woman', makers, first, krea, google, offered, byHand, sent, asked });
    """, answers(d))
    assert got["title"].startswith("Add a picture of Ana") and len(got["makers"]) == len(stills.rows())
    assert [m for m in got["makers"] if "No charge" in m][:2] == [f"{x['label']}{x['means']}" for x in stills.rows() if x["how"] in ("local", "plan")]
    assert "not sent along" in got["first"] and "reads words only" in got["krea"] and "is sent along" in got["google"]
    assert got["offered"] == ["Use my own picture", "Make 4 to choose from", "Make it"] and got["byHand"] == ["Use my own picture", "Make it by hand"]
    assert got["sent"] == [{"op": "cast.set", "name": "Ana", "about": "a tall woman in a red coat"},
                           {"op": "cast.picture", "name": "Ana", "route": "nano-banana-3-plan", "about": "Her face, from the front"}]
    assert got["asked"] == ["r002"]  # the same press goes on to make it; what would be sent is shown first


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


def test_a_verdict_takes_the_one_note_and_keeps_it_when_it_did_not_go(page):
    got = page(FORMS + """
      const { verdictPresses } = await import('./js/verdicts.js');
      let ok = true;
      const { note, presses } = verdictPresses((v, words) => { sent.push([v, words]); return ok; });
      const press = async (words) => { find(presses, words).click(); await settle(); };
      note.value = ' the walk ';
      await press('Mark Final');
      const after = note.value;
      note.value = 'wrong coat';
      ok = null;
      await press('Set aside');
      out({ sent, after, kept: note.value });
    """)
    assert got == {"sent": [["approve", "the walk"], ["reject", "wrong coat"]], "after": "", "kept": "wrong coat"}


def test_a_picture_to_make_by_hand_lists_what_the_server_sends_along(pdesk, page):  # noqa: F811
    d = pdesk
    for name in ("ana", "gown"):
        touch(d.projects / f"beta/refs/{name}.png", b"\x89PNG\r\n\x1a\n" + name.encode())
    ok(d, {"op": "cast.set", "name": "Ana", "about": "a tall woman", "sheet": "refs/ana.png"})
    ok(d, {"op": "ref.add", "file": "refs/gown.png", "cast": ["Ana"]})
    ok(d, {"op": "guise.add", "of": "cast:Ana", "name": "Gown", "about": "a long green gown"})
    ok(d, {"op": "ref.want", "kind": "image", "about": "Ana at the door", "cast": ["Ana"], "guise": "cast:Ana/g02", "route": "nano-banana-3", "prompt": "Ana at the door"})
    shows = PAGE + """
      await page.mount(el, ctx('library:r003'));
      out({ said: text(el), links: el.all.filter((x) => x.tagName === 'A' && /refs/.test(x.getAttribute('href') || x.href || '')).map((x) => x.getAttribute('href') || x.href) });
    """
    bare = page(shows, answers(d))
    assert "Ana's picture" not in bare["said"] and not any("ana.png" in x for x in bare["links"])
    ok(d, {"op": "guise.set", "of": "cast:Ana/g02", "picture": "r002"})
    got = page(shows, answers(d))
    assert "Attach: Ana's picture" in got["said"] and any("gown.png" in x for x in got["links"]) and not any("ana.png" in x for x in got["links"])
