"""How the 3D canvas draws a 3D model (scripts/blockout/app geometry.js, viewport.js, render.js): the page's own modules, run in Node.
Nothing is painted here: the scene the renderer would be given is looked at. What the page itself does (its toasts, its sound, the video encoder) is stood in for."""
from __future__ import annotations

import base64
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from made_glb import glb

CANVAS = Path(__file__).resolve().parents[1] / "scripts/blockout"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="Node is not on this PC")

HEAD = """
import { register } from 'node:module';
const js = (s) => 'data:text/javascript,' + encodeURIComponent(s);
const own = { './ui/kit.js': js("export const toast = (text) => { globalThis.said.push(text); return { remove() {} }; }; export const h = () => ({});"),
  './audio.js': js('export const audio = { mixdown: async () => null };'),
  '/vendor/mediabunny.mjs': js("export const getFirstEncodableVideoCodec = async () => 'avc'; export class BufferTarget { buffer = new ArrayBuffer(4); } export class Mp4OutputFormat {}"
    + "export class Output { addVideoTrack() {} async start() {} async finalize() {} } export class CanvasSource { async add() {} }") };
register(js(`const own = ${JSON.stringify(own)}, at = '%s';
  export const resolve = (name, from, next) => next(own[name] || (name === 'three' ? at + '/vendor/three/build/three.module.js' : name.startsWith('three/addons/') ? at + '/vendor/three/examples/jsm/' + name.slice(13)
    : name.startsWith('/core/') ? at + name : name), from);`));
globalThis.said = []; globalThis.logged = [];
console.error = (...a) => logged.push(a.map(String).join(' '));
globalThis.addEventListener = () => {};
globalThis.document = { documentElement: { style: { setProperty() {} } } };
const THREE = await import('three');
const { buildGeometry, solidOf, fitSolid, modelLoader } = await import('%s/app/geometry.js');
const { Viewport } = await import('%s/app/viewport.js');
const { store } = await import('%s/app/store.js');
const { createDoc } = await import('%s/core/doc.js');

// the library, as the server answers it: an address -> the file's bytes
const files = {}, asked = [];
const bytes = (b64) => Uint8Array.from(Buffer.from(b64, 'base64')).buffer;
THREE.DefaultLoadingManager.setURLModifier((url) => (url.startsWith('/') ? `http://desk${url}` : url));
globalThis.fetch = async (req) => {
  const { pathname, search } = new URL(req.url ?? req, 'http://desk'), at = pathname + search;
  if (pathname === '/api/upload') return { json: async () => ({ ok: true, path: 'guide.mp4', url: '/guide.mp4' }) };
  asked.push(at);
  return files[at] ? { status: 200, headers: new Headers(), arrayBuffer: async () => bytes(files[at]) } : { status: 404, statusText: 'SECRET REASON', headers: new Headers(), url: at };
};

const round = (v) => v.map((n) => +n.toFixed(3) + 0);
const span = (it) => { const b = new THREE.Box3().setFromObject(it, true); return [round(b.min.toArray()), round(b.max.toArray())]; };
const freed = (g) => { g.gone = 0; g.addEventListener('dispose', () => { g.gone += 1; }); return g; };
const model = (id, file, size, more = {}) => ({ id, name: id, type: 'model', params: { file, w: size[0], h: size[1], d: size[2] }, position: [0, 0, 0], rotation: [0, 0, 0], scale: [1, 1, 1], color: '#3366cc', ...more });

// the page's viewport without its renderer, its controls and its lines
const view = Object.assign(Object.create(Viewport.prototype), { meshes: new Map(), files: new Map(), told: new Set(), scene: new THREE.Scene(), objects: new THREE.Group(), groundMat: new THREE.MeshStandardMaterial(),
  ground: {}, grid: {}, sun: { position: new THREE.Vector3() }, gizmo: { attach(m) { this.object = m; }, detach() { this.object = null; } }, layout() {}, _rebuildPath() {}, _rebuildObjPath() {} });
view.scene.add(view.objects);
const library = {};
function show(...objects) {
  const doc = createDoc();
  doc.objects = objects;
  (doc.controls.barsheet ??= {}).models = Object.entries(library).map(([file, v]) => ({ file, name: `The ${file.slice(0, 4)}`, v, w: 1, h: 1, d: 1 }));
  store.doc = doc;
  view.sync(doc);
  view.scene.updateMatrixWorld(true);
}
const put = (file, v, b64) => { library[file] = v; files[`/models/${file}?v=${v}`] = b64; };
const of = (id) => view.meshes.get(id);
const parts = (id) => { const out = []; of(id).model?.traverse((c) => c.isMesh && out.push(c)); return out; };
const down = (x, y = 50, z = 0) => new THREE.Raycaster(new THREE.Vector3(x, y, z), new THREE.Vector3(0, -1, 0)).intersectObjects(view._pickables(), false);
// what a renderer goes through: seen by a camera, on its layers
const drawn = () => { const out = [], camera = new THREE.PerspectiveCamera(); view.scene.traverseVisible((c) => { if (c.isMesh && c.layers.test(camera.layers) && c.geometry.attributes.position) out.push(c); }); return out; };
""".replace("%s", CANVAS.as_uri())


def b64(**how) -> str:
    return json.dumps(base64.b64encode(glb(**how)).decode())


def run(body: str):
    done = subprocess.run([NODE, "--input-type=module", "-"], input=HEAD + body, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def say(expr: str, before: str = ""):
    return run(f"{before}\nconsole.log(JSON.stringify({expr}));")


def test_the_plain_box_stands_on_the_ground_and_a_side_may_be_nothing():
    got = say("out", "const out = [[2, 1, 4], [2, 0, 4], [0, 1, 4], [2, 1, 0], [0, 0, 3]].map(([w, h, d]) => { const g = buildGeometry('model', { w, h, d }), e = new THREE.EdgesGeometry(g, 28);"
              "return { box: [round(g.boundingBox.min.toArray()), round(g.boundingBox.max.toArray())], whole: [g.attributes.position, g.attributes.normal, e.attributes.position].every((a) => [...a.array].every(Number.isFinite)) }; });")
    assert all(x["whole"] for x in got)
    assert got[0]["box"] == [[-1, 0, -2], [1, 1, 2]]
    assert got[1]["box"] == [[-1, 0.003, -2], [1, 0.003, 2]]  # as flat as a sheet: just clear of the ground it lies on, as the plane is


def test_a_figures_head_and_shoulders_are_as_large_as_real_ones():
    got = run("""
  const { FACELESS } = await import('CANVAS/app/blockman.js');
  console.log(JSON.stringify(['male', 'female', 'child'].map((body) => {
    const p = buildGeometry("person", { h: 1.9, body, detail: "low" }).toNonIndexed().attributes.position, ys = [], xs = [];
    for (let i = 0; i < FACELESS; i++) ys.push(p.getY(i)), xs.push(p.getX(i));
    const levels = [...new Set(ys.map((y) => y.toFixed(3)))].map(Number).sort((a, b) => a - b);
    return [levels[0], levels.at(-1), +(levels.at(-1) - levels.at(-2)).toFixed(3), +(Math.max(...xs) - Math.min(...xs)).toFixed(3)];
  })));""".replace("CANVAS", CANVAS.as_uri()))
    assert [x[:2] for x in got] == [[0, 1.9]] * 3  # as tall as they are said to be
    assert got[0][2] == got[1][2] == pytest.approx(0.247, abs=0.005) and got[2][2] > got[0][2]  # the crown to the chin; a child's is larger for its height
    assert all(0.45 < x[3] < 0.52 for x in got)  # the shoulders


def test_who_crouches_gets_a_shorter_body_and_keeps_their_head():
    got = say("[stood, low, up, other]", """
const { FACELESS } = await import('CANVAS/app/blockman.js');
const person = (id, y, more = {}) => ({ id, name: id, type: 'person', params: { h: 2, body: 'male' }, position: [0, 0, 0], rotation: [0, 0, 0], scale: [1, y, 1], color: '#3366cc', ...more });
const key = (t, y) => ({ t, position: [0, 0, 0], rotation: [0, 0, 0], scale: [1, y, 1], ease: 'linear' });
const levels = (id) => { const { mesh } = view.meshes.get(id); mesh.updateMatrixWorld(true); const g = mesh.geometry.toNonIndexed().attributes.position, ys = new Set();
  for (let i = 0; i < FACELESS; i++) ys.add((g.getY(i) * mesh.scale.y).toFixed(3)); return [...ys].map(Number).sort((a, b) => a - b); };
show(person('ann', 1, { anim: [key(0, 1), key(2, 0.6)] }), person('bo', 1));
const at = (t) => { view.poseObjects(t, { ...store.doc.timeline, speed: 'linear', start: 0 }); return levels('ann'); };
const stood = at(0), low = at(2), up = at(0), other = levels('bo');""".replace("CANVAS", CANVAS.as_uri()))
    assert got[0] == got[2] == got[3] == [0, 1.74, 2]  # feet, chin and crown of one who stands; the one beside them stays as they are
    assert got[1] == [0, 0.94, 1.2]  # six tenths as high, with the same head


def test_only_the_shapes_of_a_file_are_kept_and_stand_where_they_stood():
    got = say("{ kinds, at: span(s.scene), light: spot.children.length }", """
const root = new THREE.Group(), spot = new THREE.SpotLight(), cam = new THREE.PerspectiveCamera(), stand = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshBasicMaterial());
spot.position.set(0, 5, 0); spot.scale.setScalar(2); spot.add(stand); cam.position.y = 90;
const dots = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 0, 0), new THREE.Vector3(50, 50, 50)]);
root.add(spot, cam, new THREE.Points(dots), new THREE.LineSegments(dots), new THREE.PointLight());
const s = solidOf(root), kinds = [];
s.scene.traverse((c) => kinds.push(c.type));""")
    assert "Mesh" in got["kinds"] and set(got["kinds"]) <= {"Group", "Object3D", "Mesh"}
    assert got["at"] == [[-1, 4, -1], [1, 6, 1]]  # what hung on a light keeps its place and size


def test_a_point_that_no_face_uses_does_not_count():
    got = say("[span(new THREE.Mesh(g)), solidOf(new THREE.Group().add(new THREE.Mesh(g))).box.max.toArray(), solidOf(new THREE.Group().add(new THREE.Mesh(whole))).scene.children[0].geometry === whole]", """
const whole = new THREE.BoxGeometry(1, 1, 1), g = whole.clone(), p = g.attributes.position, n = g.attributes.normal;
g.setAttribute('position', new THREE.Float32BufferAttribute([...p.array, 50, 0, 0], 3)); g.setAttribute('normal', new THREE.Float32BufferAttribute([...n.array, 0, 1, 0], 3));""")
    assert got == [[[-0.5, -0.5, -0.5], [50, 0.5, 0.5]], [0.5, 0.5, 0.5], True]


def test_a_shape_without_normals_gets_flat_ones_and_no_colours_or_pictures():
    got = say("{ names: Object.keys(g.attributes).sort(), straight: normals.every((n) => n.filter((x) => Math.abs(x) > 0.99).length === 1), out: normals.every((n, i) => dot(n, i) > 0) }",
              f"const {{ scene }} = await modelLoader.parseAsync(bytes({b64(least=(-0.5, -0.5, -0.5))}), '');" """
scene.traverse((c) => { if (c.isMesh) for (const name of ['color', 'uv']) c.geometry.setAttribute(name, new THREE.BufferAttribute(new Float32Array(24), 3)); });
let g; solidOf(scene).scene.traverse((c) => { if (c.isMesh) g = c.geometry; });
const three = (a, i) => [a.getX(i), a.getY(i), a.getZ(i)], normals = Array.from({ length: g.attributes.normal.count }, (_, i) => three(g.attributes.normal, i));
const dot = (n, i) => three(g.attributes.position, i).reduce((sum, p, k) => sum + p * n[k], 0);""")
    assert got == {"names": ["normal", "position"], "straight": True, "out": True}


def test_a_file_with_no_shape_or_a_broken_one_is_refused():
    got = say("[new THREE.Group(), new THREE.Group().add(new THREE.PointLight()), new THREE.Group().add(new THREE.Mesh(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(NaN, 0, 0), new THREE.Vector3(1, 1, 1)])))]"
              ".map((s) => { try { solidOf(s); return false; } catch { return true; } })")
    assert got == [True, True, True]


SKINNED = """
const skinned = () => { // a post whose bone, at rest, holds it 3 m up and twice as large
  const g = new THREE.BoxGeometry(1, 1, 1), n = g.attributes.position.count, bone = new THREE.Bone(), root = new THREE.Group();
  g.setAttribute('skinIndex', new THREE.Uint16BufferAttribute(new Array(n * 4).fill(0), 4));
  g.setAttribute('skinWeight', new THREE.Float32BufferAttribute(Array.from({ length: n * 4 }, (_, i) => (i % 4 ? 0 : 1)), 4));
  const m = new THREE.SkinnedMesh(g, new THREE.MeshBasicMaterial());
  bone.position.y = 3; bone.scale.setScalar(2);
  m.bind(new THREE.Skeleton([bone], [new THREE.Matrix4()]), new THREE.Matrix4());
  root.add(bone, m);
  return root;
};
"""


def test_a_model_fills_its_box_by_its_longest_side_whatever_its_place_in_the_file():
    got = say("{ measured: [solid.box.min.toArray(), solid.box.max.toArray()], same: span(fit(scene, 2, 1, 4)), half: span(fit(scene, 1, 0.5, 2)), skin: span(fit(skinned(), 1, 1, 1)), flat: span(fit(sheet(), 4, 0, 4)) }", SKINNED + f"""
const {{ scene }} = await modelLoader.parseAsync(bytes({b64(size=(2, 1, 4), least=(100, -7, 3), scale=10)}), '');
const solid = solidOf(scene);""" """
const fit = (it, w, h, d) => { it.scale.setScalar(1); it.position.set(0, 0, 0); it.updateMatrixWorld(true); const s = solidOf(it); fitSolid(s.scene, s.box, { w, h, d }); s.scene.updateMatrixWorld(true); return s.scene; };
const sheet = () => new THREE.Group().add(new THREE.Mesh(new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial()));""")
    assert got["measured"] == [[1000, -70, 30], [1020, -60, 70]]
    assert got["same"] == [[-1, 0, -2], [1, 1, 2]] and got["half"] == [[-0.5, 0, -1], [0.5, 0.5, 1]]
    assert got["skin"] == [[-0.5, 0, -0.5], [0.5, 1, 0.5]]  # measured as its bone holds it
    assert got["flat"] == [[-2, 0.003, -2], [2, 0.003, 2]]


def test_a_file_is_read_once_and_every_copy_is_drawn_in_its_objects_own_material():
    got = say("{ before, asked, kinds: drawn().map((c) => c.userData.id), own: ['a', 'b'].map((id) => parts(id).every((c) => c.material === of(id).mesh.material && c.castShadow && c.receiveShadow && c.customDepthMaterial.isMeshDepthMaterial)),"
              "shared: parts('a')[0].geometry === parts('b')[0].geometry, sides: of('a').mesh.material.side === THREE.DoubleSide, colour: of('a').mesh.material.vertexColors, lights, at: span(of('b').model) }",
              f"put('r001.glb', 'v1', {b64(light=True, moves=True)});" """
show(model('a', 'r001.glb', [1, 1, 1]), model('b', 'r001.glb', [2, 2, 2], { position: [10, 1, 0] }));
const before = drawn().map((c) => c === of(c.userData.id).mesh);
await view.loaded();
view.scene.updateMatrixWorld(true);
let lights = 0; view.scene.traverse((c) => { if (c.isLight) lights += 1; });""")
    assert got["before"] == [True, True] and got["asked"] == ["/models/r001.glb?v=v1"]  # the plain boxes, until the file is there
    assert got["kinds"] == ["a", "b"] and got["own"] == [True, True] and got["shared"] and got["sides"] and got["colour"] is False and got["lights"] == 0
    assert got["at"] == [[9, 1, -1], [11, 3, 1]]


def test_a_new_size_reads_nothing_again_a_new_file_or_version_does():
    got = say("{ sized, swapped: [asked.slice(1), span(of('a').model)] }", f"put('r001.glb', 'v1', {b64()}); put('r002.glb', 'v1', {b64(size=(1, 2, 1))});" """
show(model('a', 'r001.glb', [1, 1, 1])); await view.loaded();
const was = of('a').model;
show(model('a', 'r001.glb', [3, 3, 3]));
const sized = [asked.length, of('a').model === was, span(of('a').model)];
show(model('a', 'r002.glb', [1, 2, 1])); await view.loaded();
""" f"put('r002.glb', 'v2', {b64(size=(2, 1, 1))});" "show(model('a', 'r002.glb', [2, 1, 1])); await view.loaded(); view.scene.updateMatrixWorld(true);")
    assert got["sized"] == [1, True, [[-1.5, 0, -1.5], [1.5, 3, 1.5]]]
    assert got["swapped"] == [["/models/r002.glb?v=v1", "/models/r002.glb?v=v2"], [[-1, 0, -0.5], [1, 1, 0.5]]]


def test_a_click_and_a_drop_land_on_the_model_not_on_its_box():
    # a post 2 m high on a foot 2 m long: most of the box it fills is air
    got = say("{ corner: [before, down(0.9).length], hit: [...new Set(down(0).map((x) => x.object.userData.id + (x.object === of('a').mesh ? ' box' : '')))], top: down(0)[0].point.y, rest: view.focusPoint().toArray() }", """
show(model('a', 'none.glb', [2, 2, 2]));
await view.loaded();
const before = down(0.9).length, post = new THREE.Group();
post.add(new THREE.Mesh(new THREE.BoxGeometry(0.2, 2, 0.2), new THREE.MeshBasicMaterial()), new THREE.Mesh(new THREE.BoxGeometry(0.2, 0.2, 2).translate(0, -0.9, 0), new THREE.MeshBasicMaterial()));
view._standModel(of('a'), solidOf(post)); view.scene.updateMatrixWorld(true);
store.state.view = 'free'; view.freeOrbit = { target: new THREE.Vector3(0, 5, 0) };""")
    assert got["corner"][0] > 0 and got["corner"][1] == 0
    assert got["hit"] == ["a"] and round(got["top"], 3) == 2 and [round(x, 3) for x in got["rest"]] == [0, 2, 0]


def test_a_click_finds_a_model_held_by_bones_where_it_is_drawn():
    got = say("[down(20).map((x) => +x.point.y.toFixed(3))[0], down(0).length]", SKINNED + """
show(model('a', 'none.glb', [1, 1, 1], { position: [20, 4, 0] })); await view.loaded();
view._standModel(of('a'), solidOf(skinned())); view.scene.updateMatrixWorld(true);""")
    assert got == [5, 0]


def test_the_selected_model_is_tinted_and_a_box_has_its_edges_again():
    got = say("{ model: m1, box: m2 }", f"put('r001.glb', 'v1', {b64()});" """
show(model('a', 'r001.glb', [1, 1, 1])); store.state.selection = 'a'; await view.loaded();
const look = () => { const { mesh, edges } = of('a'); return [mesh.material.emissive.getHex() !== 0, edges.visible, mesh.material.side === THREE.DoubleSide, drawn().includes(mesh)]; };
const m1 = look();
show({ ...model('a', '', [1, 1, 1]), type: 'box', params: { w: 1, h: 1, d: 1 } });
const m2 = [...look(), of('a').model, view.files.size];""")
    assert got == {"model": [True, False, True, False], "box": [False, True, False, True, None, 0]}


def test_a_model_that_cannot_be_read_is_a_plain_box_said_once_and_stops_no_other():
    got = say("{ names, again, told: said, reason: logged.length > 0, boxes: ['a', 'b', 'c'].map((id) => drawn().includes(of(id).mesh)), before, now, last }",
              f"put('r001.glb', 'v1', {b64()}); library['r002.glb'] = 'v1'; put('r003.glb', 'v1', {json.dumps(base64.b64encode(b'no model at all').decode())});" """
const all = [model('a', 'r001.glb', [1, 1, 1]), model('b', 'r002.glb', [1, 1, 1]), model('c', 'r003.glb', [1, 1, 1]), model('d', 'r002.glb', [1, 1, 1])];
show(...all); const names = await view.loaded();
show(...all); const again = await view.loaded(), before = asked.length;
const kept = [...said];
""" f"files['/models/r002.glb?v=v1'] = {b64()};" """
const now = await view.loaded({ again: true });
const last = [asked.length - before, said.length - kept.length, parts('b').length, parts('d').length];""")
    assert got["names"] == got["again"] == ["The r002", "The r003"]
    assert sorted(got["told"]) == ["The r002 is shown as a plain box: its file could not be read.", "The r003 is shown as a plain box: its file could not be read."]
    assert got["reason"] and got["boxes"] == [False, False, True] and got["before"] == 3
    assert got["now"] == ["The r003"] and got["last"] == [2, 0, 1, 1]  # tried once more when asked, and not said again


def test_fifty_swaps_leave_nothing_behind():
    got = say("{ files: view.files.size, kids: of('a').mesh.children.length, gone: shapes.map((g) => g.gone), kept: keep.gone, bones }", SKINNED + f"""
for (const i of [1, 2, 3]) put(`r00${{i}}.glb`, 'v1', {b64()});""" """
show(model('b', 'r003.glb', [1, 1, 1])); await view.loaded();
const keep = freed(parts('b')[0].geometry), shapes = [];
for (let i = 0; i < 50; i += 1) {
  show(model('a', `r00${i % 2 + 1}.glb`, [1, 1, 1]), model('b', 'r003.glb', [1, 1, 1]), model('c', 'r003.glb', [1, 1, 1])); await view.loaded();
  shapes.push(freed(parts('a')[0].geometry));
}
let bones = 0;
const post = solidOf(skinned());
view._dropModel(of('c')); view.files.set('x', { users: new Set([of('c')]), solid: post }); of('c').src = 'x'; of('c').fills = { w: 1, h: 1, d: 1 };
view._standModel(of('c'), post); parts('c')[0].skeleton.dispose = () => { bones += 1; };
show(model('a', 'r002.glb', [1, 1, 1]), model('b', 'r003.glb', [1, 1, 1]));""")
    assert got["files"] == 2 and got["kids"] == 2 and got["gone"] == [1] * 49 + [0] and got["kept"] == 0 and got["bones"] == 1


def test_a_removed_model_is_freed_even_while_it_is_read():
    got = say("[view.files.size, view.objects.children.length, g.gone, said]", f"put('r001.glb', 'v1', {b64()}); library['r002.glb'] = 'v1';" """
show(model('a', 'r001.glb', [1, 1, 1])); await view.loaded(); const g = freed(parts('a')[0].geometry);
show(model('b', 'r002.glb', [1, 1, 1])); const job = [...view.files.values()][0].job; show(); await job;""")
    assert got == [0, 0, 1, []]


def test_the_video_waits_for_the_models_and_names_those_it_draws_as_a_box():
    got = say("{ boxes: made.boxes, ready: [...new Set(ready)], frames: ready.length - 1 }",
              f"put('r001.glb', 'v1', {b64()}); library['r002.glb'] = 'v1';" """
const { createRenderer } = await import('%s/app/render.js');
globalThis.VideoEncoder = class {};
show(model('a', 'r001.glb', [1, 1, 1]), model('b', 'r002.glb', [1, 1, 1]), model('c', 'r002.glb', [1, 1, 1]));
Object.assign(store.doc.timeline, { duration: 0.5, fps: 24, keys: [{ id: 'k', t: 0, position: [0, 1, 5], target: [0, 0, 0], fov: 40 }] });
const ready = [];
view.renderShot = () => { ready.push([parts('a').length, parts('b').length].join()); return {}; };
const made = await createRenderer(view).exportVideo({ name: 'guide' });""".replace("%s", CANVAS.as_uri()))
    assert got == {"boxes": ["The r002"], "ready": ["1,0"], "frames": 12}


def test_the_video_tries_a_file_again_and_names_one_that_breaks_while_it_is_made():
    got = say("[first.boxes, second.boxes]", f"library['r001.glb'] = 'v1'; const good = {b64()};" """
const { createRenderer } = await import('%s/app/render.js');
globalThis.VideoEncoder = class {};
const it = model('a', 'r001.glb', [1, 1, 1]), keys = [{ id: 'k', t: 0, position: [0, 1, 5], target: [0, 0, 0], fov: 40 }], begin = () => { show(it); Object.assign(store.doc.timeline, { duration: 0.5, fps: 24, keys }); };
begin(); await view.loaded(); // its file was not there
files['/models/r001.glb?v=v1'] = good;
view.renderShot = () => ({});
const first = await createRenderer(view).exportVideo({ name: 'guide' });
let frame = 0;
view.renderShot = () => { if (++frame === 3) { library['r002.glb'] = 'v1'; begin(); show(it, model('b', 'r002.glb', [1, 1, 1])); } if (frame === 6) show(it); return {}; };
const second = await createRenderer(view).exportVideo({ name: 'guide' });""".replace("%s", CANVAS.as_uri()))
    assert got == [[], ["The r002"]]


def test_a_frame_has_the_model_in_the_same_place_whichever_way_the_scene_was_scrubbed():
    got = say("[one, two, first]", f"put('r001.glb', 'v1', {b64(moves=True)});" """
show(model('a', 'r001.glb', [1, 1, 1], { anim: [{ t: 0, position: [0, 0, 0], rotation: [0, 0, 0], scale: [1, 1, 1], ease: 'linear' }, { t: 4, position: [8, 0, 0], rotation: [0, 90, 0], scale: [1, 1, 1], ease: 'linear' }] }));
await view.loaded();
store.doc.timeline.duration = 4;
const at = (t) => { view.poseObjects(t); view.scene.updateMatrixWorld(true); return parts('a')[0].matrixWorld.toArray(); };
const first = at(0)[13], one = at(1.5); at(4); at(0.2); at(3); const two = at(1.5);""")
    assert got[0] == got[1] and got[2] == 0  # the file's own movement, 5 m up, is not played


def test_a_models_shadow_is_pushed_back_by_its_slope():
    got = say("s.fragmentShader !== was && s.fragmentShader.includes('gl_FragDepth = gl_FragCoord.z +')",
              "const { modelShadow } = await import('%s/app/geometry.js'), was = THREE.ShaderLib.depth.fragmentShader, s = { fragmentShader: was }; modelShadow.onBeforeCompile(s);".replace("%s", CANVAS.as_uri()))
    assert got is True  # three's own shader has the line that is replaced


def test_the_dots_of_the_cameras_path_are_freed_with_every_change():
    got = say("[dots.map((d) => d.geometry.gone), view.keyDots.children.length]", """
Object.assign(view, { path: new THREE.LineSegments(), targetPath: new THREE.LineSegments(), keyDots: new THREE.Group() });
show();
store.doc.timeline.keys = [{ id: 'k', t: 0, position: [0, 1, 5], target: [0, 0, 0], fov: 40 }, { id: 'l', t: 1, position: [0, 1, 5], target: [0, 0, 0], fov: 40 }];
Viewport.prototype._rebuildPath.call(view);
const dots = [...view.keyDots.children]; dots.forEach((d) => freed(d.geometry));
Viewport.prototype._rebuildPath.call(view);""")
    assert got == [[1, 1], 2]
