// barsheet's own part of the canvas: what a scene may hold, and how it follows the ledger. Pure: no DOM, no Node, no clock.
// The ledger holds the shots (which there are, their order, their lengths), the picture's size and speed, the song and the
// tempo; the canvas holds the set, the figures and the cameras. fit() lays the first over the second, check() keeps them apart.

import { sampleObject, sampleCamera, lensToFov, setGate } from './curves.js';
import { shotList } from './doc.js';

const round = (n) => Math.round(n * 1000) / 1000;
const clone = (v) => JSON.parse(JSON.stringify(v));
const CUT_S = 0.002; // where an object stands elsewhere after a cut, its last key before it lies this far ahead of it and holds
const EYE = { position: [0, 1.6, 6], target: [0, 1.2, 0], fov: 40, roll: 0 };

/** A shot's id as the canvas can hold it (doc.js slugs what it reads). The ledger's own id is in doc.controls.barsheet.ids. */
export const shotKey = (id) => String(id).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'shot';

/** The height in mm that a lens is measured on. Blender's cameras here are 36 mm wide whatever the frame (previs_lib), so one lens frames alike in both. */
export const gateOf = (meta) => 36 * meta.height / meta.width;

// ----------------------------------------------------------------------------- what a scene may hold
const BLOCKS = 'Figures are blocks here: they stand, and they move as a whole. What a body does is written in the prompt.';
const HELD = 'The shots, their order and lengths, the frame and the song are barsheet\'s. Change them there and they change here.';
const LONGER = 'That runs past the end of the shot. Make the shot longer first, or this shorter.';

const held = (doc) => JSON.stringify([doc.meta.width, doc.meta.height, doc.controls.barsheet ?? null,
  doc.audio ? [doc.audio.file, doc.audio.offset, doc.audio.in ?? null, doc.audio.out ?? null] : null,
  shotList(doc).map((s) => [s.id, s.name, s.timeline.fps, s.timeline.start || 0, s.timeline.duration])]);

/** The figures of a scene are blocks: throws where one is not. */
export function onlyBlocks(doc) {
  if (doc.env.people !== 'low') throw new Error(BLOCKS);
  for (const o of doc.objects) {
    if (o.type === 'person' && ((o.params.pose ?? 'stand') !== 'stand' || Object.keys(o.params.joints || {}).length || o.params.detail === 'high')) throw new Error(BLOCKS);
    if (o.type === 'model') throw new Error('A 3D model cannot be put in a scene yet.');
  }
}

/** Whether a change made in the canvas may stand: throws the sentence the director reads. */
export function check(prev, next) {
  onlyBlocks(next);
  if (held(prev) === held(next)) return;
  const was = new Map(shotList(prev).map((s) => [s.id, s.timeline.duration]));
  const now = shotList(next);
  const grew = now.length === was.size && now.some((s) => s.timeline.duration > was.get(s.id) + 1e-6);
  throw new Error(grew ? LONGER : HELD);
}

/** A scene file as it may be opened: a figure that is not a block stands as one again. */
export function tame(doc) {
  const out = clone(doc);
  out.env.people = 'low';
  out.objects = out.objects.filter((o) => o.type !== 'model');
  for (const o of out.objects) if (o.type === 'person') Object.assign(o.params, { pose: 'stand', joints: null, detail: null });
  return out;
}

// ----------------------------------------------------------------------------- following the ledger
const POSE = ['position', 'rotation', 'scale'];
const poseAt = (o, t) => sampleObject(o, { duration: Math.max(1, t), speed: 'linear', start: 0 }, t);
const same = (a, b) => POSE.every((k) => a[k].every((v, i) => Math.abs(v - b[k][i]) < 5e-4));
const keyOf = (pose, t, ease = 'easeInOut') => ({ t, position: pose.position.map(round), rotation: pose.rotation.map(round), scale: pose.scale.map(round), ease });
/** The key that stands just ahead of a cut at `end` (see CUT_S), if there is one. */
const beforeCut = (o, end) => (o.anim || []).find((k) => k.ease === 'hold' && end - k.t > 1e-4 && end - k.t < CUT_S + 1e-3) || null;

/** What an object does between a and b of the scene, as keys counted from a, with one at each end. */
function part(o, a, b) {
  if (!o.anim?.length) return [keyOf(o, 0), keyOf(o, b - a)];
  const last = beforeCut(o, b);
  const inside = o.anim.filter((k) => k !== last && k.t > a - 1e-3 && (last ? k.t < last.t : k.t < b + 1e-3)).map((k) => ({ ...clone(k), t: Math.max(0, k.t - a) }));
  if (!inside.length || inside[0].t > 1e-3) {
    const on = [...o.anim].reverse().find((k) => k.t <= a); // the move that is under way when the shot begins
    inside.unshift(keyOf(poseAt(o, a), 0, on && on.ease !== 'hold' ? on.ease : 'easeInOut'));
  }
  if (last) inside.push(keyOf(last, b - a));
  else if (b - a - inside[inside.length - 1].t > 1e-3) inside.push(keyOf(poseAt(o, b), b - a));
  return inside;
}

/** The parts of an object laid one after the other. rows: [{start, f (how much longer each part became), keys or null, for a shot it knows nothing of}] */
function join(o, rows) {
  const out = [];
  let stood = o.anim?.length ? o.anim[0] : o;
  for (const r of rows) {
    const keys = r.keys || [keyOf(stood, 0), keyOf(stood, r.length)];
    const f = r.keys ? r.f : 1;
    for (const [i, k] of keys.entries()) {
      const key = { ...clone(k), t: round(r.start + k.t * f) }, last = out[out.length - 1];
      if (i === 0 && last) {
        if (same(last, key)) out.pop();
        else Object.assign(last, { t: round(r.start - CUT_S), ease: 'hold' });
      }
      out.push(key);
    }
    stood = out[out.length - 1];
  }
  return out;
}

const settle = (o, keys) => {
  if (keys.every((k) => same(k, keys[0]))) delete o.anim;
  else o.anim = keys;
  for (const k of POSE) o[k] = [...keys[0][k]];
};

/**
 * The scene as the ledger has its shots now. A longer or shorter shot takes its camera and what moves in it along, in
 * proportion; a shot that moved takes them to its new place; one that is gone leaves them in controls.barsheet.parked, so
 * that it has them again when it comes back. facts: {width, height, fps, shots: [{id, name, frames, lens}], song: {file,
 * name, offset, volume, muted} or null, grid: {bpm, beats} or null, cast: [{name, height, colour}]}.
 */
export function fit(doc, facts) {
  const next = clone(doc);
  Object.assign(next.meta, { width: facts.width, height: facts.height });
  setGate(gateOf(facts));
  const kept = next.controls.barsheet, parked = { ...(kept?.parked || {}) };
  const old = kept ? shotList(next).map((s) => ({ id: s.id, a: s.timeline.start || 0, d: s.timeline.duration, timeline: s.timeline })) : []; // a new scene's own first shot is nobody's
  const seen = new Set(), ids = {};
  let frame = 0;
  const shots = facts.shots.map((s) => {
    let id = shotKey(s.id);
    while (seen.has(id)) id += '-2';
    seen.add(id); ids[id] = s.id;
    const row = { id, name: s.name, start: round(frame / facts.fps), length: round(s.frames / facts.fps), lens: s.lens };
    frame += s.frames;
    return row;
  });
  const was = new Map(old.map((s) => [s.id, s]));
  const alike = old.length === shots.length && old.every((s, i) => s.id === shots[i].id);

  // what moves
  if (alike) {
    const place = (t, o) => {
      const cut = old.findIndex((s) => { const k = beforeCut(o, s.a + s.d); return k && k.t === t; });
      if (cut >= 0) return shots[cut].start + shots[cut].length - CUT_S;
      const i = old.findIndex((s) => t <= s.a + s.d + 1e-6);
      if (i < 0) { const z = old.length - 1; return t - (old[z].a + old[z].d) + shots[z].start + shots[z].length; }
      return shots[i].start + (t - old[i].a) * (shots[i].length / old[i].d);
    };
    for (const o of next.objects) if (o.anim?.length) { const at = o.anim.map((k) => round(Math.max(0, place(k.t, o)))); o.anim.forEach((k, i) => { k.t = at[i]; }); }
  } else if (old.length) {
    const parts = new Map(next.objects.map((o) => [o.id, new Map(old.map((s) => [s.id, part(o, s.a, s.a + s.d)]))]));
    for (const s of old) {
      if (seen.has(s.id)) continue;
      parked[s.id] = { timeline: clone(s.timeline), length: s.d, objects: Object.fromEntries(next.objects.map((o) => [o.id, parts.get(o.id).get(s.id)])) };
    }
    for (const o of next.objects) {
      settle(o, join(o, shots.map((s) => {
        const own = was.get(s.id), back = own ? null : parked[s.id];
        const keys = own ? parts.get(o.id).get(s.id) : back?.objects[o.id] || null;
        return { start: s.start, length: s.length, keys, f: s.length / (own ? own.d : back?.length || s.length) };
      })));
    }
  }

  // the cameras
  let before = null;
  const lined = shots.map((s) => {
    const own = was.get(s.id)?.timeline || parked[s.id]?.timeline, length = was.get(s.id)?.d || parked[s.id]?.length;
    let tl;
    if (own) {
      tl = clone(own);
      const f = s.length / length;
      for (const k of tl.keys) k.t = Math.min(s.length, round(k.t * f));
    } else {
      const end = before && sampleCamera(before, before.duration);
      const { position, target, fov, roll } = end || EYE;
      tl = { interp: 'smooth', speed: 'linear', keys: [{ id: 'k1', t: 0, position: position.map(round), target: target.map(round), fov: round(s.lens ? lensToFov(s.lens) : fov), roll: round(roll), ease: 'easeInOut' }] };
    }
    tl.fps = facts.fps; tl.duration = s.length;
    if (s.start) tl.start = s.start; else delete tl.start;
    delete parked[s.id];
    before = tl;
    return { id: s.id, name: s.name, timeline: tl };
  });
  let active = lined.findIndex((s) => s.id === next.shot);
  if (active < 0) active = Math.min(Math.max(0, old.findIndex((s) => s.id === next.shot)), lined.length - 1);
  next.shot = lined[active].id;
  next.timeline = lined[active].timeline;
  delete lined[active].timeline;
  next.shots = lined;

  // the song
  if (facts.song) {
    const a = next.audio?.file === facts.song.file ? next.audio : { file: facts.song.file, beats: true, volume: facts.song.volume, muted: facts.song.muted };
    delete a.in; delete a.out;
    next.audio = { ...a, name: facts.song.name, offset: round(facts.song.offset) };
  } else delete next.audio;
  next.controls.barsheet = { ids, grid: facts.grid || null, cast: facts.cast || [], parked };
  return next;
}

/** The film's own beats under a sound of `seconds`, as app/audio.js hands them out: times in the file, bar: the first that starts a bar. */
export function gridOf(doc, seconds) {
  const g = doc?.controls.barsheet?.grid;
  if (!g || !doc.audio) return null;
  const beat = 60 / g.bpm, from = Math.ceil(doc.audio.offset / beat - 1e-6), times = []; // counted from the start of the scene, as barsheet counts its bars
  for (let k = from; k * beat - doc.audio.offset <= seconds; k++) times.push(k * beat - doc.audio.offset);
  return { tempo: g.bpm, beat, times, bar: ((-from % g.beats) + g.beats) % g.beats, beats: g.beats };
}
