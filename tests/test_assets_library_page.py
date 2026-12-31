"""The pages of Assets for what is a file or words: a picture, fixed words, a style, a recipe, and all pictures. Each is one form with the
same presses in its bar in every state; what it is linked to goes on and off at once.
The page's own modules run in node on a stand-in page (page_dom.js), fed with what a scratch desk answers."""
from __future__ import annotations

import pytest

from test_film_desk import ok, pdesk, refused, touch  # noqa: F401  (pdesk is a fixture)
import fields  # noqa: E402
from test_find import NODE
from test_pictures_page import answers, page, wanted  # noqa: F401  (page is a fixture)

pytestmark = NODE

PNG = b"\x89PNG\r\n\x1a\n"
SET = r"""
  const view = (await import('./js/views/assets.js')).default;
  const { setNames } = await import('./js/names.js');
  setNames(DATA.project.names);
  const el = document.createElement('div');
  for (const id of ['overlays', 'toasts']) document.body.appendChild(Object.assign(document.createElement('div'), { id }));
  document.body.appendChild(el);
  const sent = [], went = [], asked = [];
  let answer = () => ({ ok: true, lines: [], change: { item: 'project', n: 7, fields: [] }, affected: [] });
  serve([['/set', (body) => { sent.push(body); return answer(body); }], ['/assets', () => DATA.assets], ['/refs', () => DATA.refs], ['/model', () => DATA.model],
    ['/looks/builds', () => ({ builds: [], there: false })], ['/reviews', () => ({ reports: [], flags: [] })], ['/', () => ({})]]);
  const at = (item, more = {}) => ({ project: 'beta', film: 'f01', item, arrival: 1, data: DATA.project, refreshAll: async () => {}, refreshProject: async () => {},
    navigate: (to) => went.push(to), discuss() {}, setFocus() {}, builds: () => false, askAi: (key, name, spec) => asked.push([key, spec]), ...more });
  const bar = document.getElementById('bar');
  const inMenu = (x) => { for (let y = x; y; y = y.parentElement) if (y.className === 'more-list') return true; return false; };
  const foot = () => bar.all.filter((x) => x.tagName === 'BUTTON' && !inMenu(x)).map((x) => [text(x), Boolean(x.disabled)]);
  const more = () => bar.all.filter((x) => x.tagName === 'BUTTON' && inMenu(x)).map((x) => [text(x), Boolean(x.disabled)]);
  const inBar = (words) => bar.all.find((x) => x.tagName === 'BUTTON' && text(x) === words);
  const field = (key) => el.all.find((x) => x.dataset.key === key);
  const put = (key, v) => { field(key).value = v; field(key).fire(field(key).tagName === 'SELECT' ? 'change' : 'input'); };
  const dialog = () => document.querySelectorAll('.modal').pop();
"""


def pictures(d, *names) -> None:
    for name in names:
        touch(d.projects / f"beta/refs/{name}.png", PNG + name.encode())
        ok(d, {"op": "ref.add", "file": f"refs/{name}.png", "name": name})


def world(d) -> None:
    """r001 is there, r002 is still to be made; one style, one recipe, one set of fixed words."""
    pictures(d, "ana")
    ok(d, {"op": "ref.want", "kind": "image", "about": "the mill at night", "route": "krea2", "prompt": "a mill"})
    ok(d, {"op": "cast.set", "name": "Ana", "about": "a tall woman"})
    ok(d, {"op": "style.add", "title": "Ink", "words": "black ink on paper"})
    ok(d, {"op": "look.add", "title": "dusk"})
    ok(d, {"op": "lock.add", "kind": "lens", "title": "The lens", "text": "a 35 mm lens"})


def lock_id(d) -> str:
    return d.ledger("beta")["locks"][0]["id"]


THINGS = {  # the address: its Update, its other presses, a field with what is typed in it, and what is sent
    "library:r001": ("Picture", ["Generate Picture", "Add New Picture", "Delete Picture"], ("about", "her face"), {"op": "ref.set", "id": "r001", "about": "her face"}),
    "library:r002": ("Picture", ["Generate Picture", "Add New Picture", "Delete Picture"], ("prompt", "a mill at night"), {"op": "ref.set", "id": "r002", "prompt": "a mill at night"}),
    "lock": ("Fixed Words", ["Add New Fixed Words", "Delete Fixed Words"], ("text", "a 50 mm lens"), {"op": "lock.set", "text": "a 50 mm lens"}),
    "style:ST01": ("Style", ["Add New Style", "Delete Style"], ("words", "wet ink"), {"op": "style.set", "words": "wet ink"}),
    "look:LK001": ("Recipe", ["Add New Recipe", "Delete Recipe"], ("steps", "12"), {"op": "look.set", "id": "LK001", "steps": 12}),
}


def address(d, item: str) -> str:
    led = d.ledger("beta")
    return {"lock": f"lock:{lock_id(d)}", "style:ST01": f"style:{led['styles'][0]['id']}"}.get(item, item)


@pytest.mark.parametrize("item", THINGS)
def test_each_is_one_form_and_its_bar_never_changes_its_words(pdesk, page, item):  # noqa: F811
    d = pdesk
    world(d)
    word, presses, (key, value), body = THINGS[item]
    at = address(d, item)
    got = page(SET + """
      const f = `f:${DATA.at}:${DATA.key}`;
      await view.mount(el, at(DATA.at));
      await settle();
      const clean = foot(), menu = more();
      const was = field(f).value;
      put(f, DATA.value);
      await settle();
      const dirty = foot(), menuDirty = more().map(([w]) => w);
      find(bar, 'Ask AI').click();
      const during = sent.length;
      find(bar, 'Cancel').click();
      await settle();
      const back = [foot(), field(f).value === was, sent.length];
      put(f, DATA.value);
      find(bar, 'Update ' + DATA.word).click();
      await settle();
      const saved = sent.splice(0);
      await view.update(at(DATA.at));
      find(bar, DATA.del).click();
      await settle();
      out({ clean, menu, dirty, menuDirty, during, back, saved, asked: [asked[0][0], asked[0][1].fields.find((x) => x.key === DATA.key)], gone: sent, went });
    """, {**answers(d), "at": at, "key": key, "value": value, "word": word, "del": presses[-1]})
    words = [f"Update {word}", "Cancel", *presses, "Ask AI"]
    assert [w for w, _ in got["clean"]] == words == [w for w, _ in got["dirty"]]
    assert [off for _, off in got["clean"]][:2] == [True, True] and [off for _, off in got["dirty"]][:2] == [False, False]
    assert got["menuDirty"] == [w for w, _ in got["menu"]] and got["during"] == 0  # typing saves nothing by itself
    assert got["back"] == [got["clean"], True, 0]
    ident = at.split(":", 1)[1]
    assert got["saved"] == [{**body, "id": ident}]
    assert got["asked"][0] == ("project" if item == "lock" else at) and got["asked"][1]["value"] == value and got["asked"][1]["changed"] is True
    assert got["gone"] == [{"op": {"library": "ref", "look": "look", "style": "style", "lock": "lock"}[at.split(":")[0]] + ".remove", "id": ident}] and got["went"]


def test_every_property_of_a_picture_is_in_its_form_and_goes_in_one_save(pdesk, page):  # noqa: F811
    d = pdesk
    world(d)
    got = page(SET + """
      await view.mount(el, at('library:r002'));
      await settle();
      const f = (k) => `f:library:r002:${k}`;
      const rows = (box) => box.querySelectorAll('.props-l').map(text);
      const open = rows(el);
      for (const [k, v] of [['name', 'The mill'], ['tags', 'night, look'], ['surface', 'Gemini app'], ['uses', '3'], ['real', 'Stalker'], ['style', 'none'], ['look', 'LK001']]) put(f(k), v);
      find(bar, 'Update Picture').click();
      await settle();
      const saved = sent.splice(0);
      put(f('uses'), 'many');
      find(bar, 'Update Picture').click();
      await settle();
      const refused = [sent.length, el.querySelectorAll('.props-v .hint.red').map(text).filter(Boolean)];
      await view.update({ ...at('library:r001'), arrival: 2 });
      await settle();
      out({ open, made: rows(el), saved, refused });
    """, answers(d))
    assert got["open"] == got["made"] == ["Name", "About", "Tags", "Model", "Size", "Shape", "Recipe", "Style", "Prompt", "Made on", "Tries", "Real source"]
    by = {x["op"]: x for x in got["saved"]}
    assert by["ref.set"] == {"op": "ref.set", "id": "r002", "name": "The mill", "tags": ["night", "look"], "surface": "Gemini app", "uses": 3, "real": "Stalker"}
    assert by["style.use"] == {"op": "style.use", "id": "none", "ref": "r002"} and by["look.use"] == {"op": "look.use", "id": "LK001", "ref": "r002"} and len(got["saved"]) == 3
    assert got["refused"] == [0, ["Give a whole number."]]


def test_the_presses_of_a_picture_say_why_they_are_off(pdesk, page):  # noqa: F811
    d = pdesk
    world(d)
    ok(d, {"op": "ref.want", "kind": "image", "about": "by hand", "route": "nano-banana-3", "prompt": "a door"})
    ok(d, {"op": "ref.want", "kind": "video", "about": "a guide"})
    ok(d, {"op": "ref.state", "id": "r001", "state": "locked"})
    got = page(SET + """
      const seen = {};
      const why = (words) => inBar(words).disabled ? inBar(words).title : '';
      await view.mount(el, at('library:r002'));
      for (const id of ['r002', 'r003', 'r004', 'r001']) {
        await view.update({ ...at(`library:${id}`), arrival: id });
        await settle();
        const attach = find(el, 'Attach Picture');
        seen[id] = { words: [...foot(), ...more()].map(([w]) => w), make: why('Generate Picture'), del: why('Delete Picture'), hand: why('Make by Hand'), lock: why('Lock'), attach: attach.disabled ? attach.title : '' };
      }
      await view.update({ ...at('library:r002'), arrival: 9 });
      put('f:library:r002:about', 'other words');
      const dirty = [why('Generate Picture'), why('Generate 4 Pictures')];
      await view.update({ ...at('library:r001'), arrival: 10 });
      put('f:library:r001:about', 'other words');
      const box = (k) => [field(`f:library:r001:${k}`).disabled, field(`f:library:r001:${k}`).title];
      out({ seen, dirty, locked: why('Update Picture'), held: ['route', 'prompt', 'surface', 'uses'].map(box), free: ['name', 'about', 'tags', 'real'].map((k) => box(k)[0]), waits: [why('Generate Picture'), why('Describe Picture')] });
    """, answers(d))
    seen = got["seen"]
    assert len({tuple(x["words"]) for x in seen.values()}) == 1  # one bar and one menu, whatever is open
    assert seen["r002"]["make"] == "" and seen["r002"]["attach"] == "" and seen["r002"]["lock"] == "It is not made yet."
    assert "by hand" in seen["r003"]["make"] or "Nano Banana 3" in seen["r003"]["make"] or seen["r003"]["make"] == ""
    assert seen["r003"]["hand"] == "" and "use by hand" in seen["r002"]["hand"]
    assert seen["r004"]["make"].startswith("Only pictures are made here.")
    assert "locked" in seen["r001"]["del"] and "It has its file." in seen["r001"]["attach"]
    assert got["dirty"] == ["Update Picture first, or Cancel."] * 2
    # its lock holds its file and how it was made, and nothing else: the page and the server say the same
    assert got["locked"] == "" and all(off and "locked" in why for off, why in got["held"]) and got["free"] == [False] * 4
    assert got["waits"] == ["Update Picture first, or Cancel."] * 2
    for changed in ({"route": "krea2"}, {"prompt": "other"}, {"surface": "x"}, {"uses": 3}):
        assert refused(d, {"op": "ref.set", "id": "r001", **changed}) == "Library r001 is locked. Unlock it first."
    ok(d, {"op": "ref.set", "id": "r001", "name": "Face", "about": "her face", "tags": ["face"], "cast": ["Ana"]})
    ok(d, {"op": "guise.set", "of": "cast:Ana/g01", "picture": "r001"})
    ok(d, {"op": "guise.picture.remove", "of": "cast:Ana", "picture": "r001"})  # whose picture it is, is no part of it


def test_whom_a_picture_shows_goes_on_and_off_at_once(pdesk, page):  # noqa: F811
    d = pdesk
    world(d)
    ok(d, {"op": "location.set", "name": "Mill", "about": "a stone mill"})
    ok(d, {"op": "ref.set", "id": "r001", "cast": ["Ana"]})
    got = page(SET + """
      await view.mount(el, at('library:r001'));
      await settle();
      const block = () => el.all.find((x) => x.dataset.refs === 'shows');
      const before = text(block());
      find(block(), 'Attach').click();
      const offered = dialog().all.filter((x) => x.dataset.pick).map((x) => x.dataset.pick);
      dialog().all.find((x) => x.dataset.pick === 'location:Mill').click();
      await settle();
      find(block(), 'Remove').click();
      await settle();
      const use = find(block(), 'Use As The Picture');
      const off = use.disabled ? use.title : '';
      out({ before, offered, sent, note: text(document.getElementById('note')), undo: !!find(document.getElementById('note'), 'Undo'), off, left: document.querySelectorAll('.modal').length });
    """, answers(d))
    assert "Ana" in got["before"] and "cast:Ana" not in got["offered"] and "location:Mill" in got["offered"] and "scene:s01" in got["offered"]
    assert got["sent"] == [{"op": "ref.link", "id": "r001", "kind": "location", "name": "Mill", "on": True}, {"op": "guise.picture.remove", "of": "cast:Ana", "picture": "r001"}]
    for one in (*got["sent"], {"op": "ref.link", "id": "r001", "kind": "scene", "name": "s01", "on": True}, {"op": "ref.link", "id": "r001", "kind": "location", "name": "Mill", "on": False}):
        ok(d, one)
    now = answers(d)["assets"]["library"]
    assert [(x["cast"], x["locations"], x["scenes"]) for x in now if x["id"] == "r001"] == [([], [], ["s01"])]
    assert "is taken off Ana. It stays in the library." in got["note"] and got["undo"] and got["left"] == 0


def test_a_picture_becomes_somebodys_by_a_press_with_fixed_words(pdesk, page):  # noqa: F811
    d = pdesk
    world(d)
    pictures(d, "side")
    ok(d, {"op": "cast.set", "name": "Ana", "sheet": "refs/ana.png"})
    for one in ("r001", "r003"):
        ok(d, {"op": "ref.set", "id": one, "cast": ["Ana"]})
    got = page(SET + """
      await view.mount(el, at('library:r003'));
      await settle();
      const use = find(el, 'Use As The Picture');
      const free = use.disabled;
      use.click();
      await settle();
      await view.update({ ...at('library:r001'), arrival: 2 });
      const its = find(el, 'Use As The Picture');
      out({ free, sent, its: [its.disabled, its.title] });
    """, answers(d))
    assert got["free"] is False and got["sent"] == [{"op": "guise.set", "of": "cast:Ana/g01", "picture": "r003"}]
    assert got["its"] == [True, "It is Ana's picture now."]


def test_locked_words_stay_until_they_are_unlocked_and_a_recipe_in_use_until_it_is_free(pdesk, page):  # noqa: F811
    d = pdesk
    world(d)
    ok(d, {"op": "lock.state", "id": lock_id(d), "state": "locked"})
    ok(d, {"op": "look.use", "id": "LK001"})
    got = page(SET + """
      await view.mount(el, at(DATA.at));
      await settle();
      const why = (words) => inBar(words).disabled ? inBar(words).title : '';
      const lock = [why('Delete Fixed Words'), why('Lock'), why('Unlock')];
      put(`f:${DATA.at}:text`, 'other');
      const update = why('Update Fixed Words');
      find(bar, 'Cancel').click();
      await view.update({ ...at('look:LK001'), arrival: 2 });
      await settle();
      const recipe = why('Delete Recipe');
      const uses = () => el.querySelectorAll('.as-used').map((x) => [text(x), !find(x, 'Use This').disabled, !find(x, 'Remove').disabled]);
      const used = uses();
      find(el.querySelectorAll('.as-used')[0], 'Remove').click();
      await settle();
      await view.update({ ...at(DATA.style), arrival: 3 });
      await settle();
      const style = [why('Delete Style'), uses()[0].slice(1)];
      find(el.querySelectorAll('.as-used')[1], 'Use This').click();
      await settle();
      out({ lock, update, recipe, used, style, sent });
    """, {**answers(d), "at": f"lock:{lock_id(d)}", "style": address(d, "style:ST01")})
    assert "locked" in got["lock"][0] and got["lock"][1] == "It is locked already." and got["lock"][2] == "" and "locked" in got["update"]
    assert got["recipe"].startswith("It is in use.") and got["used"][0][1:] == [False, True] and got["used"][1][1:] == [True, False]
    assert got["style"] == ["", [False, True]]
    style = address(d, "style:ST01").split(":")[1]
    assert got["sent"] == [{"op": "look.use", "id": "none"}, {"op": "style.use", "id": style, "film": "f01"}]


def test_the_pictures_of_a_style_go_on_and_off_at_once(pdesk, page):  # noqa: F811
    d = pdesk
    world(d)
    pictures(d, "side")
    at = address(d, "style:ST01")
    ok(d, {"op": "style.set", "id": at[6:], "refs": ["r001"]})
    got = page(SET + """
      await view.mount(el, at(DATA.at));
      await settle();
      const block = () => el.all.find((x) => x.dataset.refs === 'Example pictures');
      find(block(), 'Attach').click();
      const offered = dialog().all.filter((x) => x.dataset.pick).map((x) => x.dataset.pick);
      dialog().all.find((x) => x.dataset.pick === 'r003').click();
      await settle();
      find(block(), 'Remove').click();
      await settle();
      await view.update({ ...at('library:r001'), arrival: 2 });
      out({ offered, sent, example: inBar('Delete Picture').title, real: find(el.all.find((x) => x.dataset.refs === 'Source pictures'), 'Attach').title });
    """, {**answers(d), "at": at})
    assert got["offered"] == ["r003"] and [(x["op"], x["picture"], x["on"]) for x in got["sent"]] == [("style.link", "r003", True), ("style.link", "r001", False)]
    ok(d, got["sent"][0])
    assert d.ledger("beta")["styles"][0]["refs"] == ["r001", "r003"]
    ok(d, got["sent"][1])
    assert d.ledger("beta")["styles"][0]["refs"] == ["r003"]
    assert "example picture of the style Ink" in got["example"] and got["real"].startswith("Fill in Real source first")


def test_a_lora_changed_in_a_recipe_is_saved_with_the_rest_of_it(pdesk, page):  # noqa: F811
    d = pdesk
    world(d)
    data = answers(d)
    data["assets"]["looks"][0]["recipe"]["loras"] = [{"path": "krea/fog.safetensors", "strength": 0.5, "on": True, "trigger": "fog"}]
    got = page(SET + """
      await view.mount(el, at('look:LK001'));
      await settle();
      const strength = () => el.querySelector('.lk-row input[type=number]');
      strength().value = '0.8'; strength().fire('input');
      const dirty = foot().slice(0, 2);
      DATA.assets.library[0].about = 'changed'; // the page is drawn anew: what is typed stays
      await view.update(at('look:LK001'));
      await settle();
      const kept = strength().value;
      find(bar, 'Cancel').click();
      const back = [strength().value, foot().slice(0, 2)];
      strength().value = '0.9'; strength().fire('input');
      put('f:look:LK001:title', 'fog');
      find(bar, 'Update Recipe').click();
      await settle();
      out({ dirty, kept, back, sent });
    """, data)
    assert got["dirty"] == [["Update Recipe", False], ["Cancel", False]] and got["kept"] == "0.8"
    assert got["back"] == ["0.5", [["Update Recipe", True], ["Cancel", True]]]
    assert got["sent"] == [{"op": "look.set", "id": "LK001", "title": "fog"},
                           {"op": "look.set", "id": "LK001", "loras": [{"path": "krea/fog.safetensors", "strength": 0.9, "on": True, "trigger": "fog"}]}]


def test_all_pictures_has_one_bar_and_makes_all_that_waits(pdesk, page):  # noqa: F811
    d = pdesk
    empty = answers(d)
    wanted(d, 2)
    got = page(SET + """
      const full = { assets: DATA.assets, model: DATA.model };
      Object.assign(DATA, DATA.empty);
      await view.mount(el, at('pictures'));
      const none = [foot(), inBar('Generate All Pictures').title];
      Object.assign(DATA, full);
      await view.update({ ...at('pictures'), arrival: 2 });
      const some = foot();
      find(bar, 'Ask AI').click();
      find(bar, 'Add New Picture').click();
      const box = dialog();
      const presses = box.querySelectorAll('.modal-foot .btn').map(text);
      find(box, 'Add New Picture').click();
      await settle();
      const refused = [text(box.querySelector('[role=alert]')), sent.length];
      answer = () => ({ ok: true, lines: [], change: { item: 'library:r003', n: 7, fields: [] }, affected: [] });
      box.querySelector('textarea').value = 'a red door';
      find(box, 'Add New Picture').click();
      await settle();
      out({ none, some, asked: asked[0], presses, refused, sent, went });
    """, {**answers(d), "empty": {k: empty[k] for k in ("assets", "model")}})
    words = ["Add New Picture", "Generate All Pictures", "Ask AI"]
    assert got["none"][0] == [["Add New Picture", False], ["Generate All Pictures", True], ["Ask AI", False]] and got["none"][1].startswith("Nothing waits")
    assert got["some"] == [[w, False] for w in words]
    assert got["asked"][0] == "project" and got["asked"][1]["fields"][0]["value"] == "Picture 1, Picture 2"
    assert got["presses"] == ["Cancel", "Add New Picture"] and got["refused"] == ["Say what it shows first.", 0]
    assert got["sent"] == [{"op": "ref.want", "kind": "image", "about": "a red door"}] and got["went"] == ["#/p/beta/f/f01/assets/library%3Ar003"]


def test_styles_and_fixed_words_are_added_from_one_dialog_each(pdesk, page):  # noqa: F811
    d = pdesk
    got = page(SET + """
      const talks = [];
      await view.mount(el, at('style', { discuss: (key, name, spec) => talks.push(spec.text) }));
      const styles = foot();
      find(bar, 'Add New Style').click();
      let box = dialog();
      const [how] = box.querySelectorAll('select');
      const ways = how.children.map((x) => x.value);
      const shut = box.querySelectorAll('.modal-foot .btn').map(text);
      answer = () => ({ ok: true, lines: ['style ST01 added: Ink'], change: { item: 'project', n: 7, fields: [] }, affected: [] });
      box.querySelector('input[type=text]').value = 'Ink';
      find(box, 'Add New Style').click();
      await settle();
      find(bar, 'Add New Style').click();
      box = dialog();
      const own = box.querySelector('select');
      own.value = 'own'; own.fire('change');
      box.querySelector('input[type=text]').value = 'Mine';
      box.querySelector('textarea').value = 'thick oil paint';
      find(box, 'Add New Style').click();
      await settle();
      await view.update({ ...at('locks'), arrival: 2 });
      const locks = foot();
      find(bar, 'Add New Fixed Words').click();
      await settle();
      box = dialog();
      answer = () => ({ ok: true, lines: ['lock K001 added: lens'], change: { item: 'project', n: 8, fields: [] }, affected: [] });
      box.querySelector('select').value = 'lens';
      box.querySelector('textarea').value = 'a 35 mm lens';
      find(box, 'Add New Fixed Words').click();
      await settle();
      out({ styles, ways, shut, locks, sent, talks, went });
    """, answers(d))
    assert got["styles"] == [["Add New Style", False], ["Ask AI", False]] and got["locks"] == [["Add New Fixed Words", False], ["Ask AI", False]]
    assert got["ways"] == ["show", "picture", "own"] and got["shut"] == ["Cancel", "Add New Style"]
    assert got["sent"] == [{"op": "style.add", "title": "Ink"}, {"op": "style.add", "title": "Mine", "words": "thick oil paint"}, {"op": "lock.add", "kind": "lens", "text": "a 35 mm lens"}]
    assert got["talks"] == ["Draft the routine style-words for ST01."] and got["went"][-1].endswith("lock%3AK001")


def test_a_picture_in_use_by_somebody_locked_says_so_on_its_own_page(pdesk, page):  # noqa: F811
    d = pdesk
    world(d)
    pictures(d, "side")
    ok(d, {"op": "cast.set", "name": "Ana", "sheet": "refs/ana.png"})
    for one in ("r001", "r003"):
        ok(d, {"op": "ref.set", "id": one, "cast": ["Ana"]})
    ok(d, {"op": "cast.state", "name": "Ana", "state": "locked"})
    got = page(SET + """
      const seen = {};
      await view.mount(el, at('library:r001'));
      for (const id of ['r001', 'r003']) {
        await view.update({ ...at(`library:${id}`), arrival: id });
        const block = el.all.find((x) => x.dataset.refs === 'shows');
        const why = (b) => (b.disabled ? b.title : '');
        seen[id] = [why(find(block, 'Use As The Picture')), why(find(block, 'Remove')), why(inBar('Delete Picture'))];
      }
      out(seen);
    """, answers(d))
    said = refused(d, {"op": "ref.remove", "id": "r001"})
    assert said == refused(d, {"op": "guise.picture.remove", "of": "cast:Ana", "picture": "r001"}) == refused(d, {"op": "guise.set", "of": "cast:Ana/g01", "picture": "r003"}) == "Ana is locked. Unlock it first."
    assert got == {"r001": ["It is Ana's picture now.", said, said], "r003": [said, "", ""]}


def test_what_a_library_entry_says_of_its_removal_is_what_the_removal_answers(pdesk):  # noqa: F811
    d = pdesk
    world(d)  # r001 is there, r002 is wanted
    pictures(d, "style", "source", "sent", "locked", "free")
    touch(d.projects / "beta/audio/talk.wav", b"RIFFtalk")
    talk = ok(d, {"op": "recording.add", "file": "audio/talk.wav"})["change"]["item"][8:]
    led = d.ledger("beta")
    style, job = led["styles"][0]["id"], next((sc["id"], jb["id"]) for sc in led["scenes"] for jb in sc["jobs"])
    ok(d, {"op": "style.set", "id": style, "refs": ["r003"]})
    ok(d, {"op": "cast.set", "name": "Ana", "real": "Old Game", "real_refs": ["r004"]})
    ok(d, {"op": "job.ref.add", "scene": job[0], "id": job[1], "ref": "r005", "role": "character"})
    ok(d, {"op": "ref.state", "id": "r006", "state": "locked"})
    line = ok(d, {"op": "line.add", "scene": "s01", "who": "Ana", "text": "Hold still."})["change"]["item"].split("/")[1]
    ok(d, {"op": "line.set", "scene": "s01", "id": line, "clip": "audio/talk.wav"})
    rows = {x["id"]: x["kept_by"] for x in answers(d)["assets"]["library"]}
    assert {k for k, v in rows.items() if v} == {"r003", "r004", "r005", "r006", talk}
    for rid, stays in rows.items():
        if stays:
            assert refused(d, {"op": "ref.remove", "id": rid}) == stays
        else:
            ok(d, {"op": "ref.remove", "id": rid})
    assert "Ink" in rows["r003"] and "Ana" in rows["r004"] and "Hold still." in rows[talk]


def test_a_picture_s_page_is_drawn_anew_after_a_change_made_elsewhere(pdesk, page):  # noqa: F811
    d = pdesk
    world(d)
    got = page(SET + """
      await view.mount(el, at('library:r001'));
      const f = () => field('f:library:r001:about');
      put('f:library:r001:name', 'Mine');
      DATA.assets.library.find((x) => x.id === 'r001').about = 'changed';
      await view.update(at('library:r001'));
      out([f().value, field('f:library:r001:name').value, foot()[0]]);
    """, answers(d))
    assert got == ["changed", "Mine", ["Update Picture", False]]  # what was typed and not saved is still there


def test_a_dropped_file_goes_to_the_library_and_what_fails_after_it_is_said(pdesk, page):  # noqa: F811
    d = pdesk
    touch(d.projects / "beta/refs/_inbox/door.png", PNG + b"door")
    got = page(SET + """
      await view.mount(el, at('files'));
      find(el, 'Add to Library').click();
      const buttons = dialog().querySelectorAll('.modal-foot .btn').map(text);
      answer = () => ({ ok: true, lines: [], change: { item: 'library:r001', n: 7, fields: [] }, affected: [] });
      find(dialog(), 'Add to Library').click();
      await settle();
      const added = [sent.splice(0), document.querySelectorAll('.modal').length];
      const { addForm } = await import('./js/forms.js');
      const { Told } = await import('./js/ui.js');
      const say = async (why) => {
        addForm({}, { title: 'x', label: 'Go', body: 'x', send: async () => async () => { throw why; } });
        find(dialog(), 'Go').click();
        await settle();
        return [document.querySelectorAll('.modal').length, text(document.getElementById('toasts').lastChild)];
      };
      console.error = () => {};
      out({ buttons, added, told: await say(new Told('It has no page.')), own: await say(new ReferenceError('IMAGE_EXT is not defined')) });
    """, answers(d))
    assert got["buttons"] == ["Cancel", "Add to Library"] and got["added"] == [[{"op": "ref.add", "file": "refs/_inbox/door.png"}], 0]
    assert got["told"] == [0, "It has no page."] and got["own"] == [0, "Something went wrong on this page. Reload and try again."]


def test_a_wanted_entry_can_be_a_text(pdesk, page):  # noqa: F811
    got = page(SET + """
      await view.mount(el, at('pictures'));
      find(bar, 'Add New Picture').click();
      const kind = dialog().querySelector('select');
      out(kind.children.map((x) => x.value));
    """, answers(pdesk))
    from test_film_desk import server
    assert got == fields.ASSET_VOCAB["ref_kinds"]


def test_the_job_that_ran_with_a_picture_is_another_fact_than_why_it_cannot_be_deleted(pdesk, monkeypatch):  # noqa: F811
    from test_film_desk import server
    d = pdesk
    world(d)
    ok(d, {"op": "ref.state", "id": "r001", "state": "locked"})
    was = server.fp.pictures.view
    monkeypatch.setattr(server.fp.pictures, "view", lambda *a, **k: {**was(*a, **k), "stays": "j_s01"})  # as for one whose take ran with it
    (row,) = [x for x in answers(d)["assets"]["library"] if x["id"] == "r001"]
    assert row["stays"] == "j_s01" and row["kept_by"] == refused(d, {"op": "ref.remove", "id": "r001"})
