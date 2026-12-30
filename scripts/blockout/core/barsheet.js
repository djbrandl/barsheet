// barsheet's own part of the canvas: what a scene may hold, and how it follows the ledger. Pure: no DOM, no Node, no clock.
// The ledger holds the shots (which there are, their order, their lengths), the picture's size and speed, the song and the
// tempo; the canvas holds the set, the figures and the cameras. fit() lays the first over the second, check() keeps them apart.

import { sampleObject, sampleCamera, lensToFov, fovToLens, setGate } from './curves.js';
import { BLOCKS, isModel, modelOf, shotList, sizedModel } from './doc.js';
import { shotBrief, briefText } from './brief.js';

const round = (n) => Math.round(n * 1000) / 1000;
const clone = (v) => JSON.parse(JSON.stringify(v));
const CUT_S = 0.002; // where an object stands elsewhere after a cut, its last key before it lies this far ahead of it and holds
const EYE = { position: [0, 1.6, 6], target: [0, 1.2, 0], fov: 40, roll: 0 };

/** A shot's id as the canvas can hold it (doc.js slugs what it reads). The ledger's own id is in doc.controls.barsheet.ids. */
export const shotKey = (id) => String(id).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'shot';

/** The height in mm that a lens is measured on. Blender's cameras here are 36 mm wide whatever the frame (previs_lib), so one lens frames alike in both. */
export const gateOf = (meta) => 36 * meta.height / meta.width;

// ----------------------------------------------------------------------------- what a scene may hold
export { BLOCKS };
const HELD = 'The shots, their order and lengths, the frame and the song are barsheet\'s. Change them there and they change here.';
const LONGER = 'That runs past the end of the shot. Make the shot longer first, or this shorter.';

const held = (doc) => JSON.stringify([doc.meta.width, doc.meta.height, doc.controls.barsheet ?? null,
  doc.audio ? [doc.audio.file, doc.audio.offset, doc.audio.in ?? null, doc.audio.out ?? null] : null,
  shotList(doc).map((s) => [s.id, s.name, s.timeline.fps, s.timeline.start || 0, s.timeline.duration])]);

/** The figures of a scene are blocks, and nobody is a 3D model: throws where it is not so. */
export function onlyBlocks(doc) {
  if (doc.env.people !== 'low') throw new Error(BLOCKS);
  for (const o of doc.objects) {
    if (o.type === 'person' && ((o.params.pose ?? 'stand') !== 'stand' || Object.keys(o.params.joints || {}).length || o.params.detail === 'high')) throw new Error(BLOCKS);
    if (o.type === 'model' && (o.note?.startsWith('cast:') || !isModel(o.params))) throw new Error(BLOCKS);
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

/** A scene file as it may be opened: a figure that is not a block stands as one again, and what only calls itself a 3D model is left out. */
export function tame(doc) {
  const out = clone(doc);
  out.env.people = 'low';
  out.objects = out.objects.filter((o) => o.type !== 'model' || isModel(o.params));
  for (const o of out.objects) if (o.type === 'person') Object.assign(o.params, { pose: 'stand', joints: null, detail: null });
  return out;
}

// ----------------------------------------------------------------------------- the people of the scene
/** Block colours by name, as a Blender blockout shows them (blender/blockout_lib.py _NAMED). */
const COLOURS = { 'light grey': '#bcbcbc', 'dark grey': '#454545', red: '#e73f3f', maroon: '#7e1d2c', orange: '#f39527', yellow: '#f3dd38', green: '#3fcb61', cyan: '#38e1e7',
  blue: '#3f76ed', navy: '#19277c', purple: '#bc4be5', violet: '#bc4be5', pink: '#f395b3', brown: '#89613f', beige: '#d3c4a6', cream: '#ede1bf', bone: '#ede1bf', white: '#f3f3f3', grey: '#898989', gray: '#898989', black: '#161616' };
const SPARE = ['red', 'blue', 'green', 'yellow', 'purple', 'orange', 'cyan', 'pink']; // for someone with no guide colour, the first that nobody has
const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
/** The colour a name or a #rrggbb says, or null. */
export const colourOf = (words) => {
  const w = String(words || '').toLowerCase(), hex = /#[0-9a-f]{6}\b/.exec(w);
  return hex ? hex[0] : COLOURS[Object.keys(COLOURS).find((k) => new RegExp(`\\b${k}\\b`).test(w))] || null;
};
/** The nearest of the names, for the sheet a prompt is written from. */
export const colourName = (hex) => Object.keys(COLOURS).reduce((best, k) => {
  const far = (n) => rgb(COLOURS[n]).reduce((sum, v, i) => sum + (v - rgb(hex)[i]) ** 2, 0);
  return far(k) < far(best) ? k : best;
}, 'red');

/** Metres, from a height as it is written: 6'3", 6 ft 3, 1.85 m, 185 cm. null where it says none. */
export function metresOf(words) {
  const w = String(words || '').toLowerCase().replace(/[\u2032\u2019]/g, "'").replace(/,(?=\d)/g, '.');
  const feet = /(\d+)\s*(?:'|ft|feet|foot)\s*(\d+)?/.exec(w), cm = /(\d{2,3})\s*cm/.exec(w), m = /(\d+(?:\.\d+)?)\s*m(?![a-z])|(\d+(?:\.\d+)?)\s*met(?:re|er)/.exec(w);
  const h = feet ? feet[1] * 0.3048 + (feet[2] || 0) * 0.0254 : cm ? cm[1] / 100 : m ? +(m[1] || m[2]) : null;
  return h && h >= 0.1 && h <= 50 ? Math.round(h * 100) / 100 : null;
}

const castOf = (cast) => {
  const said = cast.map((c) => colourOf(c.colour)), left = SPARE.map((k) => COLOURS[k]).filter((x) => !said.includes(x));
  return cast.map((c, i) => ({ name: c.name, height: metresOf(c.height), colour: said[i] || left.shift() || COLOURS.beige }));
};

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

/** Keys without those that only say again what the ones beside them say. */
export const lean = (keys) => keys.filter((k, i) => !(i && same(k, keys[i - 1]) && (i === keys.length - 1 || same(k, keys[i + 1]))));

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
 * What an object does in one shot, and no other: as `did` has it there (the object after a change, which ends `till` seconds into the shot), or
 * standing at `stand` for all of it. Where it stood still from there to the end of the shot, it stands where the change leaves it. The shots
 * before it stay as they were. After it the object stays where the shot leaves it, up to the first shot in which it did something else.
 */
export function onlyIn(doc, id, shot, { did = null, till = null, stand = null }) {
  const next = clone(doc), o = next.objects.find((x) => x.id === id), list = shotList(doc), n = list.findIndex((s) => s.id === shot);
  const keysIn = (x, s) => part(x, s.timeline.start || 0, (s.timeline.start || 0) + s.timeline.duration);
  const left = keysIn(o, list[n]).at(-1);
  const changed = (s) => {
    const keys = keysIn(did, s), length = s.timeline.duration, a = s.timeline.start || 0;
    if (till == null || !keysIn(o, s).every((k) => k.t < till + 1e-3 || same(k, poseAt(o, a + till)))) return keys;
    const kept = keys.filter((k) => k.t < till + 1e-3);
    return length - kept.at(-1).t > 1e-3 ? [...kept, keyOf(kept.at(-1), length)] : kept;
  };
  let follows = true;
  const keys = join(o, list.map((s, i) => {
    const length = s.timeline.duration, was = keysIn(o, s);
    if (i > n) follows &&= was.every((k) => same(k, left));
    const keys = i === n ? (did ? changed(s) : [keyOf(stand, 0), keyOf(stand, length)]) : i > n && follows ? null : was;
    return { start: s.timeline.start || 0, length, keys, f: 1 };
  }));
  settle(o, lean(keys));
  return next;
}

/**
 * The scene as the ledger has its shots now. A longer or shorter shot takes its camera and what moves in it along, in
 * proportion; a shot that moved takes them to its new place; one that is gone leaves them in controls.barsheet.parked, so
 * that it has them again when it comes back. facts: {width, height, fps, shots: [{id, name, frames, lens}], song: {file,
 * name, offset, in, volume, muted} or null (offset: where its first second lies, in: the second it is heard from), grid: {bpm, beats} or null, cast: [{name, height, colour}] in the ledger's words,
 * models: [{file, name, v, w, h, d}] (the library's 3D models as they are measured: doc.js modelsOf)}. A model whose file was replaced by one of other
 * proportions takes those, as long as before; one whose file is gone stays as it is.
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
    const { file, name, offset, volume, muted } = facts.song, a = next.audio?.file === file ? next.audio : { file, beats: true };
    const same = kept?.song && kept.song.volume === volume && kept.song.muted === muted; // how loud it was set here stays until barsheet says otherwise
    delete a.in; delete a.out;
    next.audio = { ...a, ...(same && next.audio ? {} : { volume, muted }), name, offset: round(offset), ...(facts.song.in > 0 ? { in: round(facts.song.in) } : {}) };
  } else delete next.audio;
  const song = facts.song ? { volume: facts.song.volume, muted: facts.song.muted } : null;
  next.controls.barsheet = { ids, grid: facts.grid || null, cast: castOf(facts.cast || []), song, parked, models: (facts.models || []).map(({ file, name, v, w, h, d }) => ({ file, name, v, w, h, d })),
    ...(facts.unread?.length ? { unread: facts.unread } : {}) };

  // the 3D models
  for (const o of next.objects) {
    const entry = o.type === 'model' && modelOf(next, o.params.file);
    if (!entry) continue;
    const long = Math.max(o.params.w, o.params.h, o.params.d), size = sizedModel(entry, { w: long, h: long, d: long });
    if (Object.keys(size).some((k) => Math.abs(size[k] - o.params[k]) > 0.002)) Object.assign(o.params, size); // less is what rounding to the millimetre leaves
  }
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

// ----------------------------------------------------------------------------- what goes with the video
/**
 * The cut list and the hand-off sheet of the scene as a video, in the form a Blender blockout has them (blockout_lib.deliver, handoff_sheet), so
 * that what cuts a take's clip from it and what writes its prompt read one as the other. Frames are counted from 1.
 */
export function papers(doc, version) {
  const ids = doc.controls.barsheet.ids, fps = doc.timeline.fps, called = new Map(doc.objects.map((o) => [o.id, o.name]));
  const read = { ...doc, objects: doc.objects.map((o) => ({ ...o, id: called.get(o.id) })) }; // its words name things by their names
  let frame = 0;
  const shots = shotList(doc).map((s) => {
    const n = Math.round(s.timeline.duration * fps), a = frame + 1, lens = s.timeline.keys.map((k) => Math.round(fovToLens(k.fov) * 10) / 10);
    frame += n;
    return { id: ids[s.id], camera: `CAM_${ids[s.id]}`, frames: [a, frame], start_s: round((a - 1) / fps), end_s: round(frame / fps), duration_s: round(n / fps),
      lens_mm: [Math.min(...lens), Math.max(...lens)], brief: shotBrief(read, s.id) };
  });
  const guide = `guide_${version}.mp4`, { width, height } = doc.meta;
  const cutlist = { fps, resolution: [width, height], frames: [1, frame], guide, shots: shots.map(({ brief, ...s }) => s) };
  const people = doc.objects.filter((o) => o.type === 'person'), things = doc.objects.filter((o) => o.type !== 'person');
  const row = (...cells) => `| ${cells.map((c) => String(c).replaceAll('|', '/')).join(' | ')} |`;
  const legend = (list) => [row('Colour', 'Shown as', 'Who or what', 'Size'), row('---', '---', '---', '---'),
    ...list.map((o) => row(colourName(o.color), o.color, o.note && !o.note.startsWith('cast:') ? `${o.name}: ${o.note}` : o.name, o.type === 'person' ? `${o.params.h ?? 'usual'}${o.params.h ? ' m tall' : ' height'}` : o.type === 'model' ? '3D model' : o.type))];
  const sheet = [
    `# Blockout hand-off, ${version}`, '',
    `Format: ${fps} fps, ${width}x${height}, ${frame} frames, ${(frame / fps).toFixed(3)} s. Guide clip: ${guide}, no sound. Made in the 3D Blockout.`, '',
    '## Colour legend', '', ...(people.length ? legend(people) : ['Nobody stands in this scene.']), ...(things.length ? ['', 'The set:', '', ...legend(things)] : []), '',
    '## Cut list', '', row('Shot', 'Camera', 'Frames', 'Start', 'End', 'Duration', 'Lens'), row('---', '---', '---', '---', '---', '---', '---'),
    ...shots.map((s) => row(s.id, s.camera, s.frames.join('-'), s.start_s.toFixed(3), s.end_s.toFixed(3), s.duration_s.toFixed(3), [...new Set(s.lens_mm)].map((x) => `${x} mm`).join(' to '))), '',
    '## Camera and moves', '', 'Times are seconds of the guide clip.', '',
    ...shots.flatMap((s) => [`### ${s.id}`, '', ...briefText({ ...s.brief, audio: null }, null, s.start_s).split('\n').slice(1).map((l) => `- ${l.trim()}`), '']),
    '## Performance', '', 'The blocks stand and move as a whole. What a body does is not in the clip: it is written in the prompt.', '',
  ].join('\n');
  return { cutlist, sheet };
}
