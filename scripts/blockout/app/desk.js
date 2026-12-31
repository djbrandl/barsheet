// The desk page this canvas stands in. What the ledger holds is changed there: the canvas asks, the desk saves it with its own Undo,
// and the scene follows (core/barsheet.js fit).

import { store } from './store.js';
import { toast } from './ui/kit.js';
import { modelsOf, unreadModel } from '/core/doc.js';

const from = new URLSearchParams(location.search).get('desk') || '';
const desk = /^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(from) && parent !== window ? from : null;
const tell = (type, more = {}) => parent.postMessage({ type: `blockout3d:${type}`, ...more }, desk);
export const REST = '#c9c4b8'; // what a thing that is put in is coloured
let last = null; // the length saved last, while nothing else was changed after it: what Undo takes back next

/** A shot's new length, in seconds: the desk saves it. */
export function setLength(shot, seconds) {
  if (!desk) return void toast('Open this scene from barsheet to change a shot\'s length.', { kind: 'error' });
  tell('length', { shot: store.doc.controls.barsheet.ids[shot], seconds });
}

let answer = null; // hears what the desk says of the file that is on its way
let turn = Promise.resolve(), waiting = 0;

/** A 3D model file for the world's library and this scene, one at a time. put: {position} where it is to stand, or {instead} whose place it takes. */
export function addModel(file, put) {
  if (!desk) return void toast('Open this scene from barsheet to add a 3D model file.', { kind: 'error' });
  if (!waiting++) store.emit('adding', true);
  turn = turn.then(() => send(file, put)).catch(() => {}).finally(() => { if (!--waiting) store.emit('adding', false); });
}

async function send(file, put) {
  const said = toast(`Adding ${file.name} to the library...`, { ms: 600000 });
  const got = await new Promise((resolve) => { answer = resolve; tell('model', { file, put }); });
  said.remove();
  if (got) await putIn(got.file, got.put);
}

/** Into the scene once it holds the file: the scene follows the library by its own events. */
async function putIn(file, put) {
  const held = () => modelsOf(store.doc).some((m) => m.file === file), known = () => held() || unreadModel(store.doc, file);
  if (!known()) await new Promise((resolve) => {
    const done = () => { clearTimeout(timer); off(); resolve(); };
    const off = store.on('doc', () => known() && done()), timer = setTimeout(done, 10000);
  });
  if (unreadModel(store.doc, file)) return void toast('The 3D model is in the library, but its shape cannot be measured, so no scene can use it. Export it again, as one .glb.', { kind: 'error', ms: 9000 });
  if (!held()) return void toast('The 3D model is in the library, but it has not reached this scene yet. Add it from the list in a moment.', { kind: 'error', ms: 9000 });
  const op = put.instead ? { op: 'update', id: put.instead, type: 'model', file } : { op: 'add', type: 'model', file, color: REST, position: put.position };
  const [r] = await store.op(op, put.instead ? 'change' : 'add');
  store.set({ selection: r.id });
}

/** Undo where the last change was a length: the desk takes it back. false: the change to undo is the canvas's own. */
export function takeBack() {
  if (!last) return false;
  tell('undo', { n: last });
  last = null;
  return true;
}

store.on('changed', () => { last = null; });

/** Tells the desk what is looked at here, for the conversation beside it: the open shot, the time, what is selected and the view's camera. */
export function tellLooking(pose) {
  if (!desk) return;
  let told = '';
  setInterval(() => {
    const { doc, state } = store;
    if (!doc || state.playing) return;
    const shot = doc.shots.find((s) => s.id === doc.shot), it = store.object(state.selection), { position, target, fov } = pose();
    const looking = { shot: doc.shot, ledger_shot: doc.controls.barsheet?.ids[doc.shot] || '', shot_name: shot.name || shot.id, time: +state.time.toFixed(3), view: state.view, selected: it?.id || '', selected_name: it?.name || '', dirty: state.camDirty, camera: { position, target, fov } };
    const now = JSON.stringify(looking);
    if (now !== told) { told = now; tell('looking', { looking }); }
  }, 300);
}

/** Opens a shot, by the ledger's id, and looks through its camera: after a clip was laid out, its set may stand far from what was in view. */
let due = null; // a shot that is on its way into the scene
async function show(shot) {
  due = shot;
  const id = Object.entries(store.doc?.controls.barsheet?.ids || {}).find(([, its]) => its === shot)?.[0];
  if (!id) return;
  due = null;
  if (id !== store.doc.shot) await store.op({ op: 'shot.use', id }, 'switch shot', { amend: true }).catch(() => null);
  store.set({ playing: false, time: 0, view: 'shot' });
}

store.on('doc', () => { if (due) show(due); });

addEventListener('message', (e) => {
  if (!desk || e.origin !== desk || e.source !== parent) return;
  if (e.data?.type === 'blockout3d:saved') last = e.data.n || null;
  if (e.data?.type === 'blockout3d:show') show(String(e.data.shot));
  if (e.data?.type === 'blockout3d:model') answer?.({ file: String(e.data.file), put: e.data.put });
  if (e.data?.type === 'blockout3d:refused') { toast(String(e.data.why), { kind: 'error', ms: 6000 }); if (e.data.model) answer?.(null); }
});
