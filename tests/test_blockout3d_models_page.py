"""A 3D model put into a scene by hand, run in node: the canvas's two panels, its dropped files and its talk with the desk, on the
canvas's own modules and a stand-in page (the drawing of the scene and the pick ray are stand-ins), and the desk page that holds it."""
from __future__ import annotations

import json
import shutil
import subprocess

from test_find import NODE, REPO
from test_review_page import played

HOOK = """
export async function resolve(spec, ctx, next) {
  const base = new URL('./', import.meta.url);
  if (spec.startsWith('/core/')) return { url: new URL('.' + spec, base).href, shortCircuit: true };
  if (spec === 'three') return { url: new URL('./three.js', base).href, shortCircuit: true };
  return next(spec, ctx);
}
"""
THREE = """
export class Vector2 { constructor(x, y) { this.x = x; this.y = y; } }
export class Vector3 { constructor(x = 0, y = 0, z = 0) { Object.assign(this, { x, y, z }); } toArray() { return [this.x, this.y, this.z]; }
  distanceTo(o) { return Math.hypot(this.x - o.x, this.y - o.y, this.z - o.z); } clone() { return new Vector3(this.x, this.y, this.z); } transformDirection() { return this; } }
export class Plane { constructor() {} }
export class Raycaster { setFromCamera(p) { globalThis.AIMED = [p.x, p.y]; this.ray = { intersectPlane: () => globalThis.GROUND }; } intersectObjects() { return globalThis.HITS; } }
"""
# main.js's other parts: what draws the scene and plays it
STUBS = {
    "viewport.js": """import { Vector3 } from 'three';
export class Viewport { constructor() { this.canvas = { getBoundingClientRect: () => ({ left: 0, top: 0, width: 200, height: 100 }) }; this.activeCam = { position: new Vector3(0, 2, 10) }; globalThis.CANVAS = this.canvas; }
  layout() {} tick() {} sync() {} getPose() { return {}; } frame() {} _applyView() {} _pickables() { return []; } focusPoint() { return new Vector3(1, 0, 2); } }""",
    "timeline.js": "export const mountTimeline = () => ({ objKeyBtn: document.createElement('button'), seek() {}, shots: {} });",
    "render.js": "export const createRenderer = () => ({});",
    "audio.js": "export const audio = { attach() {} };",
}
PAGE = r"""
  import { register } from 'node:module';
  register('./hook.mjs', import.meta.url);
  await import('./page_dom.js');
  Node.prototype.after = function (x) { this.parentNode.appendChild(x); };
  const out = (x) => { console.log(JSON.stringify(x)); process.exit(0); };
  const heard = {}; globalThis.addEventListener = (n, f) => (heard[n] ||= []).push(f);
  const sent = []; globalThis.parent = { postMessage: (m, to) => sent.push([m, to]) };
  const DESK = 'http://127.0.0.1:8000';
  globalThis.location = { search: WITH_DESK ? `?desk=${DESK}` : '' };
  globalThis.EventSource = class { addEventListener() {} };
  const ops = []; let refuse = null;
  globalThis.fetch = async (url, init) => {
    const body = JSON.parse(init.body);
    if (url === '/api/op') ops.push(body.ops);
    return { json: async () => ({ ok: true, results: [{ id: body.ops && body.ops.id || 'new1' }] }) };
  };
  const lib = [{ file: 'r001.glb', name: 'Tree', v: '1', w: 1, h: 2, d: 1 }, { file: 'r002.glb', name: 'Car', v: '1', w: 4, h: 1, d: 2 }];
  const scene = (models, objects = [], cast = []) => ({ controls: { barsheet: { models, cast } }, objects, shots: [], timeline: { fps: 24, duration: 1 }, meta: {} });
  const { store } = await import('./app/store.js');
  const put = (doc) => { store.doc = doc; store.emit('doc', doc); };
  const ctx = { doc: () => store.doc, op: (o) => store.op(o, 't'), on: (e, f) => store.on(e, f), get state() { return store.state; }, set: (p) => store.set(p),
    selected: () => store.object(store.state.selection), viewport: { focusPoint: () => ({ toArray: () => [1.00049, 0, 2] }) } };
  const all = (el, tag) => el.all.filter((x) => x.tagName === tag);
  const button = (el, words) => all(el, 'BUTTON').find((b) => b.textContent === words);
  const rowOf = (el, label) => all(el, 'DIV').find((d) => d.classList.contains('cc-row') && d.firstChild.textContent === label);
  const toasts = () => all(document.body, 'DIV').filter((d) => d.classList.contains('cc-toast')).map((d) => d.textContent);
  const says = (data, from = {}) => { for (const f of heard.message) f({ origin: DESK, source: parent, data, ...from }); };
  const mount = async (name) => {
    const panel = document.createElement('section'), body = document.createElement('div');
    panel.append(body); document.body.append(panel);
    (await import(`./app/controls/${name}.js`)).default.mount(body, ctx);
    return body;
  };
  const glb = (name) => new File(['x'], name);
"""


def canvas(tmp_path, code: str, desk=True):
    """code calls out(value) once."""
    at = tmp_path / "canvas"
    shutil.copytree(REPO / "scripts/blockout/app", at / "app", ignore=shutil.ignore_patterns("ui"))
    shutil.copytree(REPO / "scripts/blockout/app/ui", at / "app/ui", ignore=shutil.ignore_patterns("fonts"))
    shutil.copytree(REPO / "scripts/blockout/core", at / "core")
    shutil.copy(REPO / "tests/page_dom.js", at / "page_dom.js")
    for name, text in STUBS.items():
        (at / "app" / name).write_text(text, encoding="utf-8")
    (at / "three.js").write_text(THREE, encoding="utf-8")
    (at / "hook.mjs").write_text(HOOK, encoding="utf-8")
    (at / "package.json").write_text('{"type": "module"}', encoding="utf-8")
    (at / "run.mjs").write_text(PAGE.replace("WITH_DESK", json.dumps(desk)) + code, encoding="utf-8")
    got = subprocess.run(["node", "run.mjs"], cwd=at, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert got.returncode == 0, got.stderr
    return json.loads(got.stdout.strip().splitlines()[-1])


@NODE
def test_the_add_panel_offers_the_library_s_models_and_follows_the_library(tmp_path):
    empty, filled, kept, added = canvas(tmp_path, """
  put(scene([]));
  const body = await mount('add');
  const at = () => { const f = rowOf(body, 'Model file'); return [Boolean(rowOf(body, '3D model').hidden), Boolean(f.hidden), button(f, 'From a File').getAttribute('title')]; };
  const empty = at();
  put(scene(lib.slice(0, 1)));
  const [pick] = all(rowOf(body, '3D model'), 'SELECT');
  const filled = [at()[0], pick.all.map((o) => [o.attrs.value, o.textContent]), pick.value];
  put(scene(lib)); pick.value = 'r002.glb';
  put(scene([...lib, { file: 'r003.glb', name: 'Bin', v: '1', w: 1, h: 1, d: 1 }]));
  const kept = [pick.value, pick.all.length];
  button(rowOf(body, '3D model'), 'Add').click();
  await settle();
  out([empty, filled, kept, [ops, store.state.selection]]);""")
    assert empty == [True, False, "A .glb file goes into the library and into this scene"]
    assert filled == [False, [["r001.glb", "Tree"]], "r001.glb"] and kept == ["r002.glb", 3]
    assert added == [[{"op": "add", "position": [1, 0, 2], "type": "model", "file": "r002.glb", "color": "#c9c4b8"}], "new1"]


@NODE
def test_a_file_goes_to_the_desk_one_at_a_time_and_comes_into_the_scene_when_it_holds_it(tmp_path):
    first, deaf, waited, done, second = canvas(tmp_path, """
  put(scene([], [{ id: 'bin', note: '' }]));
  const body = await mount('add');
  const from = button(body, 'From a File'), picker = all(body, 'INPUT').find((i) => i.attrs.type === 'file');
  const { addModel } = await import('./app/desk.js');
  picker.files = [glb('tree.glb')]; picker.fire('change');
  addModel(glb('car.glb'), { instead: 'bin' });
  await settle();
  const first = [picker.attrs.accept, sent.map(([m, to]) => [m.type, m.file.name, m.put, to]), from.disabled, toasts()];
  says({ type: 'blockout3d:model', file: 'r001.glb', put: sent[0][0].put }, { origin: 'http://elsewhere' });
  says({ type: 'blockout3d:model', file: 'r001.glb', put: sent[0][0].put }, { source: {} });
  await settle();
  const deaf = [ops.length, sent.length];
  says({ type: 'blockout3d:model', file: 'r001.glb', put: sent[0][0].put });
  await settle();
  const waited = ops.length;
  put(scene(lib.slice(0, 1), [{ id: 'bin', note: '' }]));
  await settle();
  const done = [ops.slice(), sent.length, sent[1][0].file.name, from.disabled, store.state.selection];
  put(scene(lib, [{ id: 'bin', note: '' }]));
  says({ type: 'blockout3d:model', file: 'r002.glb', put: sent[1][0].put });
  await settle();
  out([first, deaf, waited, done, [ops.slice(1), from.disabled, toasts()]]);""")
    assert first == [".glb", [["blockout3d:model", "tree.glb", {"position": [1, 0, 2]}, "http://127.0.0.1:8000"]], True, ["Adding tree.glb to the library..."]]
    assert deaf == [0, 1] and waited == 0
    assert done == [[{"op": "add", "type": "model", "file": "r001.glb", "color": "#c9c4b8", "position": [1, 0, 2]}], 2, "car.glb", True, "new1"]
    assert second == [[{"op": "update", "id": "bin", "type": "model", "file": "r002.glb"}], False, []]


@NODE
def test_a_file_the_desk_refuses_or_the_scene_never_gets_is_said_and_the_button_comes_back(tmp_path):
    refused, late, odd = canvas(tmp_path, """
  put(scene([]));
  const body = await mount('add');
  const from = button(body, 'From a File');
  const { addModel } = await import('./app/desk.js');
  addModel(glb('tree.glb'), { position: [0, 0, 0] });
  await settle();
  says({ type: 'blockout3d:refused', why: 'A shot is too long.' }); // of a length, saved meanwhile
  await settle();
  const still = from.disabled;
  says({ type: 'blockout3d:refused', model: true, why: 'The disk is full.' });
  await settle();
  const refused = [still, from.disabled, toasts(), ops.length];
  const wait = setTimeout; const waits = []; globalThis.setTimeout = (f, ms) => { waits.push(ms); return wait(f, Math.min(ms, 5)); };
  addModel(glb('car.glb'), { position: [0, 0, 0] });
  await settle();
  says({ type: 'blockout3d:model', file: 'r009.glb', put: { position: [0, 0, 0] } });
  await new Promise((go) => wait(go, 60));
  const late = [from.disabled, ops.length, waits.includes(10000), toasts()];
  globalThis.setTimeout = wait;
  addModel(glb('odd.glb'), { position: [0, 0, 0] });
  await settle();
  says({ type: 'blockout3d:model', file: 'r010.glb', put: { position: [0, 0, 0] } });
  await settle();
  const doc = scene([]); doc.controls.barsheet.unread = ['r010.glb'];
  put(doc); // the scene was told of the library, and cannot measure this one
  await settle();
  out([refused, late, [from.disabled, ops.length, toasts().at(-1)]]);""")
    assert refused == [True, False, ["A shot is too long.", "The disk is full."], 0]
    assert late[:3] == [False, 0, True]
    assert odd[:2] == [False, 0] and "its shape cannot be measured" in odd[2]


@NODE
def test_without_a_desk_a_file_is_not_taken(tmp_path):
    got = canvas(tmp_path, """
  put(scene([]));
  const body = await mount('add');
  const { addModel } = await import('./app/desk.js');
  addModel(glb('tree.glb'), { position: [0, 0, 0] });
  await settle();
  out([sent.length, toasts(), button(body, 'From a File').disabled]);""", desk=False)
    assert got == [0, ["Open this scene from barsheet to add a 3D model file."], False]


@NODE
def test_a_thing_s_shape_is_chosen_and_its_sides_show_what_the_others_became(tmp_path):
    none, block, model, gone, person, chosen, typed = canvas(tmp_path, """
  const thing = (more) => ({ id: 'a', name: 'Bin', type: 'box', params: { w: 1, h: 2, d: 3 }, position: [0, 0, 0], rotation: [0, 0, 0], color: '#ffffff', ...more });
  const asModel = (file, more = {}) => thing({ type: 'model', params: { file, w: 1, h: 2, d: 3, ...more } });
  put(scene([], [thing()]));
  store.set({ selection: 'a' });
  const body = await mount('object');
  const shape = () => { const r = rowOf(body, 'Shape'); if (!r) return null; const [s] = all(r, 'SELECT'); return [s.value, s.all.map((o) => o.textContent)]; };
  const sides = () => ['Width', 'Height', 'Depth'].map((k) => rowOf(body, k) && all(rowOf(body, k), 'INPUT')[0].value);
  const none = shape();
  put(scene(lib, [thing()]));
  const block = [shape(), sides()];
  put(scene(lib, [asModel('r002.glb')]));
  const model = [shape(), sides()];
  put(scene([], [asModel('r007.glb')]));
  const gone = shape();
  put(scene(lib, [thing({ type: 'person', params: { h: 1.8, body: 'male' } })]));
  const person = shape();
  const choose = async (object, value) => { put(scene(lib, [object])); const [s] = all(rowOf(body, 'Shape'), 'SELECT'); ops.length = 0; s.value = value; s.fire('change'); await settle(); return ops.slice(); };
  const chosen = [await choose(thing(), 'r001.glb'), await choose(asModel('r001.glb'), ''), await choose(thing({ type: 'sphere', params: { r: 1 } }), '')];
  put(scene(lib, [asModel('r001.glb')]));
  document.activeElement = all(rowOf(body, 'Height'), 'INPUT')[0];
  put(scene(lib, [asModel('r001.glb', { w: 2, h: 4, d: 6 })]));
  out([none, block, model, gone, person, chosen, [sides(), document.activeElement.isConnected]]);""")
    names = ["A plain block", "Tree", "Car"]
    assert none is None and person is None
    assert block == [["", names], ["1", "2", "3"]] and model == [["r002.glb", names], ["1", "2", "3"]]
    assert gone == ["r007.glb", ["A plain block", "Bin (not in the library)"]]
    assert chosen == [[{"op": "update", "id": "a", "type": "model", "file": "r001.glb"}], [{"op": "update", "id": "a", "type": "box"}], []]
    assert typed == [["2", "4", "6"], True]


@NODE
def test_a_dropped_file_goes_where_it_was_dropped_or_takes_a_thing_s_place(tmp_path):
    ground, top, side, instead, off, others = canvas(tmp_path, """
  for (const id of ['stage', 'timeline', 'hud', 'dock', 'corner', 'offline']) document.body.append(Object.assign(document.createElement('div'), { id }));
  await import('./app/main.js');
  const { Vector3 } = await import('./three.js');
  put(scene([], [{ id: 'bin', type: 'box' }, { id: 'ana', type: 'person' }]));
  const hit = (id, at, up) => ({ point: new Vector3(...at), object: { userData: { id }, matrixWorld: null }, face: { normal: new Vector3(up ? 0 : 1, up ? 1 : 0, 0) } });
  const drop = async (files, more = {}) => {
    sent.length = 0;
    for (const f of heard.drop) f({ preventDefault() {}, dataTransfer: { files }, target: CANVAS, clientX: 150, clientY: 25, altKey: false, ...more });
    await settle();
    const got = sent.map(([m]) => [m.file.name, m.put]);
    says({ type: 'blockout3d:refused', model: true, why: 'stop' });
    await settle();
    return got;
  };
  globalThis.HITS = []; globalThis.GROUND = new Vector3(3.00049, 0, -4);
  const ground = [await drop([glb('a.GLB')]), AIMED];
  globalThis.HITS = [hit('ana', [0, 1.8, 0], true), hit('bin', [2, 1, 3], true)];
  const top = await drop([glb('a.glb')]);
  globalThis.HITS = [hit('bin', [2, 0.5, 3], false)];
  const side = await drop([glb('a.glb')]);
  sent.length = 0;
  for (const f of heard.drop) f({ preventDefault() {}, dataTransfer: { files: [glb('a.glb'), glb('b.glb')] }, target: CANVAS, clientX: 0, clientY: 0, altKey: true });
  await settle(); says({ type: 'blockout3d:refused', model: true, why: 'x' }); await settle(); says({ type: 'blockout3d:refused', model: true, why: 'x' }); await settle();
  const instead = sent.map(([m]) => [m.file.name, m.put]);
  const off = await drop([glb('a.glb')], { target: document.body });
  const before = toasts().length;
  const refused = [await drop([glb('a.png')]), await drop([])];
  out([ground, top, side, instead, off, [refused, toasts().slice(before).filter((t) => t === 'Only a .glb file can be dropped here.').length]]);""")
    assert ground == [[["a.GLB", {"position": [3, 0, -4]}]], [0.5, 0.5]]
    assert top == [["a.glb", {"position": [2, 1, 3]}]] and side == [["a.glb", {"position": [2, 0, 3]}]]
    assert instead == [["a.glb", {"instead": "bin"}], ["b.glb", {"position": [2, 0, 3]}]]
    assert off == [["a.glb", {"position": [1, 0, 2]}]] and others == [[[], []], 2]


# ----------------------------------------------------------------------------- the desk page
DESK = """
  const heard = {}; globalThis.addEventListener = (n, f) => { heard[n] = f; }; globalThis.removeEventListener = () => {};
  const foot = { bar: new Node('div'), note: new Node('div') }; const get = document.getElementById;
  document.getElementById = (id) => foot[id] || get(id); body.appendChild(foot.bar); body.appendChild(foot.note);
  const uploads = []; let full = false, hold = null, taken = '';
  globalThis.XMLHttpRequest = class { constructor() { this.upload = {}; } open(m, url) { this.url = url; }
    send(file) { uploads.push(this.url); const answer = () => { this.status = full ? 507 : taken && file.name === taken ? 409 : 200; this.response = this.status !== 200 ? { error: 'The disk is full.' } : { ok: true, file: { path: `inbox/${file.name}` } }; this.onload(); };
      if (hold) hold.push(answer); else real(answer, 1); } };
  desk = { '/blockout3d/open': { url: 'http://127.0.0.1:5/', shots: 1, left: [] }, '/set': { change: { n: 3, item: 'library:r013' } } };
  const view = (await import('./js/views/blockout.js')).default;
  const el = new Node('div');
  view.mount(el, { ...ctx, params: ['s1'], place: {}, setFocus() {}, navigate() {} });
  await wait(60);
  const frame = el.all().find((x) => x.tag === 'iframe'); const answers = [];
  frame.contentWindow = { postMessage: (m, to) => answers.push([m, to, calls.filter((c) => c[0] === '/blockout3d/open').length]) };
  const says = async (data) => { await heard.message({ source: frame.contentWindow, origin: 'http://127.0.0.1:5', data }); await wait(60); };
  const file = (name) => ({ type: 'blockout3d:model', file: new File(['x'], name), put: { instead: 'bin' } });
  const note = () => foot.note.textContent;
"""


@NODE
def test_the_desk_puts_the_file_into_the_library_and_answers_after_the_canvas_followed(tmp_path):
    saved, uploads, answers, said = played(tmp_path, DESK + """
  calls.length = 0;
  taken = 'tree.glb'; // one of that name waits in the inbox
  await says(file('tree.glb'));
  out([calls.filter((c) => c[0] !== '/blockout3d/open'), uploads, answers, note()]);""")
    assert saved == [["/set", {"op": "ref.add", "file": "inbox/tree_2.glb", "tags": ["reference"], "about": "3D model: tree"}]]
    assert uploads == [f"/api/projects/w/upload?name={x}.glb" for x in ("tree", "tree_2")]
    assert answers == [[{"type": "blockout3d:model", "file": "r013.glb", "put": {"instead": "bin"}}, "http://127.0.0.1:5", 1]]  # read again first
    assert "tree.glb is in the library." in said and "Undo" in said


@NODE
def test_the_desk_refuses_what_it_cannot_save_and_says_nothing_to_a_page_that_was_left(tmp_path):
    wrong, full, left = played(tmp_path, DESK + """
  await says(file('tree.png'));
  const wrong = [answers.splice(0).map((a) => a[0]), uploads.length];
  full = true;
  await says(file('tree.glb'));
  const full_ = answers.splice(0).map((a) => a[0]);
  full = false; hold = [];
  const pending = heard.message({ source: frame.contentWindow, origin: 'http://127.0.0.1:5', data: file('car.glb') });
  view.unmount();
  hold[0](); await pending; await wait(60);
  out([wrong, full_, [answers, calls.filter((c) => c[0] === '/set').length]]);""")
    assert wrong == [[{"type": "blockout3d:refused", "model": True, "why": "Only a .glb file can be a 3D model."}], 0]
    assert full == [{"type": "blockout3d:refused", "model": True, "why": "The disk is full."}]
    assert left == [[], 1]


@NODE
def test_an_export_says_which_models_were_drawn_as_boxes(tmp_path):
    plain, boxed = played(tmp_path, DESK + """
  const bar = () => foot.bar.all().find((x) => x.tag === 'button' && x.textContent.includes('Export'));
  const press_ = async () => { for (const f of bar().on.click) f({ currentTarget: bar() }); await wait(80); return note(); };
  desk['/blockout3d/export'] = { blockout: { v: 'v2' }, boxes: [] };
  const plain = await press_();
  desk['/blockout3d/export'] = { blockout: { v: 'v3' }, boxes: ['Tree', 'Car'] };
  out([plain, await press_()]);""")
    assert "Blockout v2 is made." in plain and "plain box" not in plain
    assert "Blockout v3 is made. Drawn as a plain box, because its file could not be read: Tree, Car." in boxed


@NODE
def test_a_take_with_a_prompt_or_versions_can_be_chosen_and_becomes_a_new_take(tmp_path):
    rows, press_, sent, went, said, kept = played(tmp_path, DESK + """
  const went = [];
  const { setNames } = await import('./js/names.js');
  const names = Object.fromEntries([1, 2, 3, 4].map((n) => [`job:j${n}`, { n, name: '', scene: 's1' }]));
  setNames(names);
  const begun = 'It has a prompt or versions already, and a new guide is a new take.';
  desk['/blockout3d/open'] = { url: 'http://127.0.0.1:5/', shots: 1, left: [], blockout: { v: 'v2', versions: [] }, takes: [
    { id: 'j1', has: 'v1', why: begun, anew: true }, { id: 'j2', has: null, why: null, anew: false }, { id: 'j3', has: null, why: 'Its shots do not follow one another.', anew: false }] };
  view.update({ ...ctx, params: ['s1'], place: {}, setFocus() {}, navigate: (to) => went.push(to), refreshProject: async () => ({}), refreshAll: async () => {} });
  await wait(60);
  const fire = async (el, n) => { for (const f of el.on[n]) f({ currentTarget: el, target: el }); await wait(60); };
  const open = () => fire(foot.bar.all().find((x) => x.tag === 'button' && x.textContent.includes('Attach')), 'click');
  await open();
  const radios = () => overlays.all().filter((x) => x.tag === 'input');
  const main = () => overlays.all().filter((x) => x.tag === 'button').find((x) => ['Attach', 'New Take from This One'].includes(x.textContent));
  const rows = radios().map((x) => [x.disabled, x.checked]);
  const words = [main().textContent];
  await fire(radios()[0], 'change'); words.push(main().textContent);
  await fire(radios()[1], 'change'); words.push(main().textContent);
  await fire(radios()[0], 'change');
  calls.length = 0;
  desk['/set'] = { status: 400, error: 'The clip could not be cut from the blockout.' };
  await fire(main(), 'click');
  const refused = [went.length, main().disabled, told.length];
  calls.length = 0;
  desk['/set'] = { change: { n: 9, item: 'job:j4' }, names, caused: [{ item: 'job:j4', kind: 'older-than', text: 'x' }],
    lines: ['take j4 added as a copy of j1', 'notice: The prompt was written for blockout v1, and the guide clip is of v2: the times and moves it names may be the earlier ones.'] };
  await fire(main(), 'click');
  out([rows, words, calls.filter((c) => c[0] === '/set'), went, note(), refused]);""")
    assert rows == [[False, False], [False, True], [True, False]]  # the other refusals stay
    assert press_ == ["Attach", "New Take from This One", "Attach"]
    assert kept == [0, False, 1]  # refused: said, and the dialog stays
    assert sent == [["/set", {"op": "job.anew", "scene": "s1", "id": "j1"}]] and went == ["#/p/w/f/f01/shoot/j4"]
    assert "This is the new take, with its clip of v2: Take 4." in said and "The prompt was written for blockout v1" in said and "Undo" in said
