// The desk page this canvas stands in. What the ledger holds is changed there: the canvas asks, the desk saves it with its own Undo,
// and the scene follows (core/barsheet.js fit).

import { store } from './store.js';
import { toast } from './ui/kit.js';

const from = new URLSearchParams(location.search).get('desk') || '';
const desk = /^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(from) && parent !== window ? from : null;
const tell = (type, more = {}) => parent.postMessage({ type: `blockout3d:${type}`, ...more }, desk);
let last = null; // the length saved last, while nothing else was changed after it: what Undo takes back next

/** A shot's new length, in seconds: the desk saves it. */
export function setLength(shot, seconds) {
  if (!desk) return void toast('Open this scene from barsheet to change a shot\'s length.', { kind: 'error' });
  tell('length', { shot: store.doc.controls.barsheet.ids[shot], seconds });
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
    const looking = { shot: doc.shot, shot_name: shot.name || shot.id, time: +state.time.toFixed(3), view: state.view, selected: it?.id || '', selected_name: it?.name || '', dirty: state.camDirty, camera: { position, target, fov } };
    const now = JSON.stringify(looking);
    if (now !== told) { told = now; tell('looking', { looking }); }
  }, 300);
}

/** Opens a shot, by the ledger's id, and looks through its camera: after a clip was laid out, its set may stand far from what was in view. */
async function show(shot) {
  const id = Object.entries(store.doc?.controls.barsheet?.ids || {}).find(([, its]) => its === shot)?.[0];
  if (!id) return;
  if (id !== store.doc.shot) await store.op({ op: 'shot.use', id }, 'switch shot', { amend: true }).catch(() => null);
  store.set({ playing: false, time: 0, view: 'shot' });
}

addEventListener('message', (e) => {
  if (!desk || e.origin !== desk || e.source !== parent) return;
  if (e.data?.type === 'blockout3d:saved') last = e.data.n || null;
  if (e.data?.type === 'blockout3d:show') show(String(e.data.shot));
  if (e.data?.type === 'blockout3d:refused') toast(String(e.data.why), { kind: 'error', ms: 6000 });
});
