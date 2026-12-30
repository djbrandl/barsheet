// The canvas's start: connects to its server, wires the viewport, the timeline, the panels at the right, the keys, and what the
// server asks of this page (a picture, the video).

import * as THREE from 'three';
import { store } from './store.js';
import { Viewport } from './viewport.js';
import { mountTimeline } from './timeline.js';
import { createRenderer } from './render.js';
import { h, button, segmented, panel, toast, kbd } from './ui/kit.js';
import { audio } from './audio.js';
import controls from './controls/index.js';
import { gateOf } from '/core/barsheet.js';
import { setGate } from '/core/curves.js';
import { addModel, takeBack, tellLooking } from './desk.js';

const $ = (id) => document.getElementById(id);
const viewport = new Viewport($('stage'));
tellLooking(() => viewport.getPose());
const renderer = createRenderer(viewport);
const timeline = mountTimeline($('timeline'), { viewport });
viewport.layout();
audio.attach();
window.canvas = { store, viewport, renderer, timeline, audio }; // handy in the devtools console

// ---------- selection chip (top left) ----------
const selName = h('span.cc-mono.sel-name');
const gizmoSeg = segmented({
  options: [
    { value: 'translate', icon: 'move', title: 'Move (1)' },
    { value: 'rotate', icon: 'rotate', title: 'Rotate (2)' },
    { value: 'scale', icon: 'scale', title: 'Scale (3)' },
  ],
  value: store.state.gizmo, onChange: (v) => store.set({ gizmo: v }),
});
const selActions = [
  button({ icon: 'frame', label: 'Frame', kind: 'ghost', title: 'Frame selection (F)', onClick: () => viewport.frame(store.state.selection) }),
  button({ icon: 'copy', label: 'Duplicate', kind: 'ghost', title: 'Duplicate (Shift+D)', onClick: () => duplicate() }),
  button({ icon: 'trash', label: 'Delete', kind: 'ghost', title: 'Delete (Backspace)', onClick: () => removeSelected() }),
];
selActions.forEach((b, i) => b.append(h('span.sel-menu-key', {}, ['F', '⇧D', '⌫'][i])));
// the object's Key button sits in this chip; Frame, Duplicate and Delete go into its ⋯ menu
const selMenu = h('div.cc-panel.sel-menu', { hidden: true });
const selMoreBtn = button({ icon: 'more', kind: 'ghost', title: 'Frame, duplicate, delete', onClick: () => toggleSelMenu() });
selMoreBtn.classList.add('sel-more');
function toggleSelMenu(on = selMenu.hidden) { selMenu.hidden = !on; selMoreBtn.classList.toggle('is-open', on); }
selMenu.addEventListener('click', (e) => { if (e.target.closest('button')) toggleSelMenu(false); });
addEventListener('pointerdown', (e) => { if (!selMenu.hidden && !selMenu.contains(e.target) && !selMoreBtn.contains(e.target)) toggleSelMenu(false); }, true);
const selBox = h('div.cc-panel.sel-box', {}, selName, gizmoSeg);
$('hud').append(selBox, selMenu);
gizmoSeg.after(timeline.objKeyBtn);
selMenu.append(...selActions);
selBox.append(selMoreBtn);
function refreshSel() {
  const o = store.state.selection && store.object(store.state.selection);
  selBox.hidden = !o;
  if (o) selName.textContent = o.name;
  gizmoSeg.value = store.state.gizmo;
}

// ---------- help (top right) ----------
const MAC = /Mac|iPhone|iPad/.test(navigator.platform);
const SHORTCUTS = [
  ['WASD', 'fly · drag to look around the aim point'], ['Q E', 'fly down / up · Shift faster · Alt slower'], ['Z X', 'roll (Dutch tilt)'], ['Right-drag', 'with W A S D or arrows: fly and look with the mouse, scroll sets the speed'],
  ['Click', 'select an object · aim the camera at a point'], ['1 2 3', 'move / rotate / scale'], ['F', 'frame selection (or all)'],
  ['Shift D', 'duplicate'], ['⌫', 'delete object or key'], ['Esc', 'deselect'],
  ['Space', 'play / pause'], ['K', 'key the current view at the playhead'], ['C', 'Free ↔ Shot camera'],
  ['[ ]', 'previous / next shot'],
  ['← →', 'step a frame (Shift: 1 s)'], ['Home', 'go to start'], ['⌘Z ⇧⌘Z', 'undo / redo'],
];
const helpPanel = panel({ title: 'Shortcuts', collapsible: false });
helpPanel.classList.add('help-panel');
helpPanel.hidden = true;
helpPanel.body.append(...SHORTCUTS.map(([k, v]) => [MAC ? k : k.replaceAll('⇧⌘', 'Ctrl+Shift+').replaceAll('⌘', 'Ctrl+'), v]).map(([k, v]) => h('div.help-row', {}, h('span.help-key', {}, ...k.split(' ').map(kbd)), h('span.help-text', {}, v))),
  h('div.cc-label.help-foot', {}, 'Orbit: drag · Pan: right-drag · Zoom: scroll · Lens: Ctrl/⌘ scroll or pinch'));
const helpBtn = button({ icon: 'keyboard', kind: 'ghost', title: 'Shortcuts (?)', onClick: () => { helpPanel.hidden = !helpPanel.hidden; helpBtn.setActive(!helpPanel.hidden); } });
document.body.append(helpPanel);
$('corner').append(helpBtn);

// ---------- controls dock (right) ----------
const ctxFor = (c) => ({
  doc: () => store.doc,
  op: (ops) => store.op(ops, c.id),
  on: (evt, fn) => store.on(evt, fn),
  get state() { return store.state; },
  set: (patch) => store.set(patch),
  selected: () => store.object(store.state.selection),
  value: (key, fallback) => store.doc.controls[`${c.id}.${key}`] ?? fallback,
  setValue: (key, value) => store.op({ op: 'controls.set', key: `${c.id}.${key}`, value }, c.id),
  viewport,
});
let controlsMounted = false;
function mountControls() {
  if (controlsMounted || !controls.length) return;
  controlsMounted = true;
  for (const c of controls) {
    try {
      const p = panel({ title: c.title || c.id, id: c.id });
      $('dock').append(p);
      c.mount(p.body, ctxFor(c));
    } catch (e) { console.error(e); toast(`control "${c.id}" failed: ${e.message}`, { kind: 'error' }); }
  }
}

// ---------- dropped files ----------
/** What lies under the pointer: the thing of the set hit first, and where something dropped there stands: on an upward face, else on
 *  the ground below the point. Off the picture (a panel, the sky) it goes where the camera aims. */
function under(e) {
  let point = null, thing = null;
  if (e.target === viewport.canvas) {
    const rect = viewport.canvas.getBoundingClientRect(), ray = new THREE.Raycaster();
    ray.setFromCamera(new THREE.Vector2(((e.clientX - rect.left) / rect.width) * 2 - 1, -((e.clientY - rect.top) / rect.height) * 2 + 1), viewport.activeCam);
    const hit = ray.intersectObjects(viewport._pickables(), false).find((x) => store.object(x.object.userData.id)?.type !== 'person');
    if (hit) {
      thing = hit.object.userData.id;
      const up = hit.face && hit.face.normal.clone().transformDirection(hit.object.matrixWorld).y > 0.7;
      point = new THREE.Vector3(hit.point.x, up ? Math.max(0, hit.point.y) : 0, hit.point.z);
    } else point = ray.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0, 1, 0), 0), new THREE.Vector3());
    if (point && point.distanceTo(viewport.activeCam.position) > 1500) point = null;
  }
  return { thing, position: (point || viewport.focusPoint()).toArray().map((v) => +v.toFixed(3)) };
}

// a file dropped here must not make the browser navigate away from the canvas
addEventListener('dragover', (e) => e.preventDefault());
addEventListener('drop', (e) => {
  e.preventDefault();
  const files = [...(e.dataTransfer?.files || [])], glb = files.filter((f) => /\.glb$/i.test(f.name));
  if (!files.length || glb.length < files.length) toast('Only a .glb file can be dropped here.', { kind: 'error' });
  if (!glb.length) return;
  const { thing, position } = under(e);
  glb.forEach((file, i) => addModel(file, !i && e.altKey && thing ? { instead: thing } : { position })); // one thing's place is one file's
});

// ---------- actions ----------
async function duplicate() {
  const id = store.state.selection; if (!id) return;
  const [r] = await store.op({ op: 'duplicate', id }, 'duplicate');
  if (store.object(r.id)?.note?.startsWith('cast:')) await store.op({ op: 'update', id: r.id, note: '' }, 'duplicate', { amend: true }); // there is one of each person: this is someone else
  store.set({ selection: r.id });
}
async function removeSelected() {
  const id = store.state.selection; if (!id) return;
  store.set({ selection: null });
  await store.op({ op: 'remove', id }, 'delete');
}
const undo = () => takeBack() || store.post('/api/undo').then((r) => !r.ok && toast(r.error));
const redo = () => store.post('/api/redo').then((r) => !r.ok && toast(r.error));
const step = (dt) => { store.set({ playing: false }); timeline.seek(store.state.time + dt); };

addEventListener('keydown', (e) => {
  if (e.target.closest('input, select, textarea')) return;
  const mod = e.metaKey || e.ctrlKey;
  const k = e.key.toLowerCase();
  if (mod && k === 'z') { e.preventDefault(); return e.shiftKey ? redo() : undo(); }
  if (mod && k === 'y') { e.preventDefault(); return redo(); }
  if (mod && k === 'd') { e.preventDefault(); return duplicate(); }
  if (mod) return;
  const f = store.doc?.timeline.fps || 24;
  const map = {
    ' ': () => store.set({ playing: !store.state.playing }),
    1: () => store.set({ gizmo: 'translate' }), 2: () => store.set({ gizmo: 'rotate' }), 3: () => store.set({ gizmo: 'scale' }),
    f: () => viewport.frame(store.state.selection),
    k: () => timeline.keyFromView(),
    c: () => store.set({ view: store.state.view === 'shot' ? 'free' : 'shot' }),
    escape: () => { store.set({ selection: null, key: null }); helpPanel.hidden = true; helpBtn.setActive(false); },
    backspace: () => (store.state.selection ? removeSelected() : timeline.deleteKey()),
    delete: () => (store.state.selection ? removeSelected() : timeline.deleteKey()),
    arrowleft: () => step(e.shiftKey ? -1 : -1 / f), arrowright: () => step(e.shiftKey ? 1 : 1 / f),
    home: () => timeline.seek(0), end: () => timeline.seek(store.doc.timeline.duration),
    '[': () => timeline.shots.next(-1), ']': () => timeline.shots.next(1),
    '?': () => { helpPanel.hidden = !helpPanel.hidden; helpBtn.setActive(!helpPanel.hidden); },
  };
  if (e.shiftKey && k === 'd') { e.preventDefault(); return duplicate(); }
  const fn = map[k];
  if (fn) { e.preventDefault(); fn(); }
});

// ---------- RPC: methods the agent can call through the server ----------
const RPC = {
  camera: () => viewport.getPose(),
  state: () => ({ ...store.state }),
  seek: ({ t }) => { timeline.seek(t); return { time: store.state.time }; },
  play: () => { store.set({ playing: true }); return { playing: true }; },
  pause: () => { store.set({ playing: false }); return { playing: false, time: store.state.time }; },
  view: ({ mode }) => {
    if (!['free', 'shot'].includes(mode)) throw new Error('view must be "free" or "shot"');
    store.set({ view: mode }); return { view: mode };
  },
  select: ({ id }) => {
    if (id && !store.object(id)) throw new Error(`no object "${id}"`);
    store.set({ selection: id || null }); return { selection: id || null };
  },
  frame: ({ id }) => { viewport.frame(id); return viewport.getPose(); },
  snapshot: (p) => renderer.snapshot(p),
  storyboard: (p) => renderer.storyboard(p),
  inspect: (p) => renderer.inspect(p),
  export: (p) => renderer.exportVideo(p),
  // decode the audio track (recording its length); with beats, also find its tempo and onsets
  audio: async ({ beats } = {}) => {
    if (!store.doc.audio) throw new Error('no audio on the timeline');
    if (beats) return audio.analyze();
    await audio.load();
    if (!audio.buffer) throw new Error(audio.error || 'the audio could not be decoded');
    return { file: audio.file, length: Math.round(audio.buffer.duration * 1000) / 1000 };
  },
};

// ---------- server connection ----------
let firstDoc = true;
function connect() {
  const es = new EventSource(`/api/events?client=${store.clientId}`);
  const on = (name, fn) => es.addEventListener(name, (e) => fn(JSON.parse(e.data)));
  on('doc', ({ doc, rev, source }) => {
    const camera = () => JSON.stringify([store.doc?.shot, store.doc?.timeline.keys]), was = camera();
    store.doc = doc; store.rev = rev;
    setGate(gateOf(doc.meta));
    viewport.sync(doc);
    if (firstDoc) {
      firstDoc = false;
      if (store.state.time > doc.timeline.duration) store.state.time = 0;
      viewport._applyView();
      mountControls();
    }
    if (source === 'reply') store.emit('changed'); // Undo takes this back next, not a length saved before it
    if (source === 'agent' || source === 'file' || (source === 'reply' && camera() !== was)) store.set({ camDirty: false }); // a camera held by hand stays while a reply changes other things
    if (store.state.key && !store.keyById(store.state.key)) store.set({ key: null });
    if (store.state.time > doc.timeline.duration) store.set({ time: doc.timeline.duration });
    store.emit('doc', doc);
  });
  on('reload', () => location.reload());
  on('say', ({ kind, text }) => { if (kind === 'error') toast(text, { kind: 'error', ms: 9000 }); });
  on('rpc', async ({ id, method, params }) => {
    let result, error;
    try {
      const fn = RPC[method];
      if (!fn) throw new Error(`unknown method "${method}" (methods: ${Object.keys(RPC).join(', ')})`);
      result = await fn(params || {});
    } catch (e) { error = e.message || String(e); }
    store.post('/api/rpc/result', { id, result, error });
  });
  es.onerror = () => { $('offline').hidden = false; };
  es.onopen = () => { $('offline').hidden = true; };
}
connect();

const presence = () => store.post('/api/presence', { client: store.clientId, visible: document.visibilityState === 'visible' });
document.addEventListener('visibilitychange', presence);
setInterval(presence, 10000);

store.on('error', (msg) => toast(msg, { kind: 'error', ms: 5000 }));
store.on('state', (c) => { if (c.selection || c.gizmo) refreshSel(); });
store.on('doc', refreshSel); // what was selected before a reload is there again once the scene is
refreshSel();

// ---------- frame loop ----------
// While the audio track plays, time comes from the audio clock so picture and sound stay locked.
let last = performance.now(), lastT = null, switching = false;
function frame(now) {
  const dt = Math.min(0.1, (now - last) / 1000);
  last = now;
  if (store.doc && store.state.playing) {
    const D = store.doc.timeline.duration;
    // seeked while playing. Not during a Play all switch: the next shot's doc can land before the switch
    // resolves and clamp the time to its length, which is no seek (restarting there skipped the shot)
    if (!switching && lastT !== null && Math.abs(store.state.time - lastT) > 1e-6) audio.play(store.state.time);
    let t = audio.now() ?? store.state.time + dt;
    if (t >= D && store.state.playAll && store.doc.shots.length > 1) {
      // Play all: hold the last frame while the next shot comes in, then carry on from its start
      t = D;
      // (the sound was scheduled through the cut, so it carries on: its clock now counts in the next shot)
      if (!switching) {
        switching = true;
        const s = store.doc.shots, i = s.findIndex((x) => x.id === store.doc.shot);
        audio.cut(D, (s[i + 1] ?? (store.state.loop ? s[0] : null))?.id);
        timeline.shots.playOn()
          .then((on) => { if (!on) store.set({ playing: false }); else if (audio.now() != null) store.set({ time: audio.now() }); lastT = store.state.time; })
          .finally(() => { switching = false; });
      }
    } else if (t >= D) { if (store.state.loop) { t %= D; audio.cut(D); } else { t = D; store.set({ playing: false }); } }
    if (!switching) store.set({ time: t, camDirty: false });
    lastT = store.state.time;
  } else lastT = null;
  viewport.tick();
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
