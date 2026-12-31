// The scene in a conversation on the desk: how it reads in words, what a reply may change of it, and what one reply changed, kept
// so that it is taken back as one. Pure: no DOM, no Node, no clock. (server/barsheet.mjs has the routes, desk/fp_mcp.py the tool.)

import { sampleCamera, sampleObject, lensToFov, fovToLens } from './curves.js';
import { MOVES, PRIMITIVES, applyOps, boxOf, centreOf, modelOf, modelSize, modelsOf, objectHeight, shotList, shotTimeline } from './doc.js';
import { briefText, shotBrief } from './brief.js';
import { BLOCKS, check, colourName, colourOf, fit, lean, onlyIn, shotKey } from './barsheet.js';

const clone = (v) => JSON.parse(JSON.stringify(v));
const sorted = (v) => (Array.isArray(v) ? v.map(sorted) : v && typeof v === 'object' ? Object.fromEntries(Object.keys(v).sort().filter((k) => v[k] !== undefined).map((k) => [k, sorted(v[k])])) : v);
/** Whether two things of a scene are the same: in whatever order a file has their fields, and whether or not a key says again what the ones beside it say. */
const eq = (a, b) => { const [x, y] = [a, b].map((v) => JSON.stringify(sorted(v?.anim ? { ...v, anim: lean(v.anim) } : v))); return x === y; };
const n2 = (v) => +(+v).toFixed(2), n3 = (v) => +(+v).toFixed(3);
const at3 = (v) => `[${v.map(n2).join(', ')}]`;
const GREY = '#c9c4b8'; // a thing nobody gave a colour (app/controls/add.js)
const castName = (o) => (o.note?.startsWith('cast:') ? o.note.slice(5) : null);

// ----------------------------------------------------------------------------- what a reply may change
// each change and what it takes; those of TIMED are in the seconds of one shot
const LOOKS = ['id', 'name', 'type', 'position', 'rotation', 'facing', 'scale', 'color', 'note'], VIEW = ['t', 'position', 'target', 'lens', 'fov', 'roll', 'ease', 'fstop'];
const TAKES = { add: ['cast', 'model', ...LOOKS], update: ['model', ...LOOKS, 'move'], remove: ['id', 'ids'], duplicate: ['id', 'name', 'offset'],
  'anim.place': ['id', 'position', 'rotation', 'facing', 'low'], 'anim.move': ['id', 'at', 'over', 'to', 'by', 'rotation', 'turn', 'facing', 'low', 'ease'],
  'anim.key': ['id', 't', 'position', 'rotation', 'facing', 'low', 'ease'], 'anim.remove': ['id', 't'],
  'key.add': VIEW, 'key.update': ['id', ...VIEW], 'key.remove': ['id'], 'key.clear': [], 'key.easeAll': ['ease'],
  'cam.move': ['t', 'over', 'move', 'by', 'angle', 'around', 'rise', 'lens', 'fov', 'ease'] };
const ALLOWED = Object.keys(TAKES), TIMED = ALLOWED.filter((k) => k.includes('.'));
export const MOST_OPS = 200;

export const HOW = `Changes are given as ops, a list carried out in order, all of them or none:
{"op":"add","cast":"Ann","position":[x,y,z]}  someone of the scene, a block of their height in their colour
{"op":"add","type":"box","name":"Table","w":2,"h":0.8,"d":1,"position":[x,y,z],"rotation":[0,90,0],"color":"brown"}
  What is added stands there in every shot. Furniture is made of boxes; name each part.
  types: box, roundbox, plane (w d), ramp, stairs, arch, pyramid (w h d); cylinder, cone, capsule (r h); sphere (r); torus (r tube); person (h) for someone who is not of the cast
{"op":"add","model":"Car","position":[x,y,z]}  a 3D model of the library, by its name or its id: one rigid thing in one colour, in its own size, or as large as one of "w", "h", "d" says; its proportions stay
{"op":"update","id":"table","model":"Old Table"}  a thing of the set becomes that model, in the box it filled. People stay blocks
{"op":"update","id":"table", ...any of the above, or "move":[dx,dy,dz]}  a thing that moves takes its whole path along
{"op":"remove","id":"table"}   {"op":"duplicate","id":"table","name":"Table 2","offset":[dx,dy,dz]}
{"op":"anim.place","id":"ann","shot":"sh010","position":[x,y,z]}  stands there for the whole of that shot. To keep someone out of a shot, place them out of its picture
{"op":"anim.move","id":"ann","shot":"sh010","at":0,"over":2,"to":[x,y,z]}  goes there from where it is, "by" instead of "to" for a distance; one after the other for a way round something
{"op":"anim.key","id":"ann","shot":"sh010","t":1,"position":[x,y,z]}   {"op":"anim.remove","id":"ann","shot":"sh010","t":1}  without t it stands still in that shot
  These three change that shot. The shots before it stay as they are; after it, it stays where the shot leaves it, until a shot in which it does something else.
"facing":"zed" or [x,y,z] in place of "rotation", wherever a thing is put or goes: it ends up turned to that, and turns on the way there. "facing":"ahead" in anim.move: the way it goes. An anim.move with "facing" and no "to" turns it on the spot.
"low" in those three, for a person: how high they are against their own height, 0.3 to 1 (on their feet). About 0.65 crouched or on their knees, 0.55 sitting. The body gets shorter, the head stays as it is. It holds until a change says "low":1.
{"op":"key.add","shot":"sh010","t":0,"position":[x,y,z],"target":"ann" or [x,y,z],"lens":35,"roll":0,"ease":"easeInOut"}  a camera key; what is left out stays as the camera has it then
{"op":"key.update","shot":"sh010","id":"k1", ...}   {"op":"key.remove","shot":"sh010","id":"k2"}   {"op":"key.clear","shot":"sh010"}
{"op":"cam.move","shot":"sh010","t":0,"over":2,"move":"push","by":1.5}  one camera move from the framing at t; its keys take the place of those inside it
{"op":"key.easeAll","shot":"sh010","ease":"linear"}
  moves: ${Object.values(MOVES).map((m) => `${m.name} ${m.params}`).join('; ')}
Eases: linear, easeIn, easeOut, easeInOut, hold (a cut). at, over and t are seconds from the start of that shot, and nothing runs past its end.
A figure is a block: it cannot reach, bend or turn its head. Someone who leans or lies is the whole block turned by "rotation", and one who crouches, kneels or sits is "low". A block turns round the middle of its underside: lying on its back, [-90, y, 0], it needs half its depth, about 0.15 m, as y to lie on the ground. The rest belongs to the take's prompt; do not sink it.`;

const find = (doc, said) => doc.objects.find((o) => o.id === said || o.name === said);
/** A shot's id in the canvas, from its id in the ledger or here, or its name. */
export function shotOf(doc, given) {
  const ids = doc.controls.barsheet?.ids || {}, said = String(given), here = (is) => doc.shots.find(is)?.id;
  return Object.keys(ids).find((k) => ids[k] === said) || here((s) => s.id === shotKey(said)) || here((s) => s.name?.toLowerCase() === said.toLowerCase()) || said;
}
const castHere = (doc, name) => doc.objects.find((o) => castName(o)?.toLowerCase() === String(name).toLowerCase());

const BODY = ['pose', 'joints', 'detail'];

/** A 3D model as a reply and the ledger call it: by its id in the library. */
const modelId = (m) => m.file.replace(/\.glb$/i, '');
const calledModel = (m) => `${String(m.name).replace(/\s+/g, ' ').slice(0, 80)} (${modelId(m)})`;
/** The 3D model that is meant by an id or a name, in any case. */
function modelMeant(doc, said) {
  const all = modelsOf(doc), is = (x) => String(x).trim().toLowerCase() === String(said).trim().toLowerCase();
  const named = all.filter((m) => is(m.name)), it = all.find((m) => is(modelId(m))) || named[0];
  if (!it) throw new Error(`There is no such 3D model in the library. It has: ${all.length ? listed(all.map(calledModel), ', ', MOST_MODELS) : 'none'}`);
  if (named.length > 1 && !is(modelId(it))) throw new Error(`${named.length} 3D models are called "${it.name}". Say which by its id: ${named.map(modelId).join(' or ')}`);
  return it;
}

/** The turn round y that faces something, the short way from how it is turned: at `t` of a shot, from where it stands or will stand. */
function facing(doc, op, its) {
  const tl = op.shot ? shotTimeline(doc, op.shot) : null, t = op.op === 'anim.move' ? (op.at ?? 0) + (op.over ?? 1) : op.t ?? 0;
  const stands = (o) => (tl ? sampleObject(o, { ...tl, speed: 'linear' }, t) : o);
  const now = its ? stands(its) : { position: [0, 0, 0], rotation: [0, 0, 0] }, to = op.facing;
  const from = op.op === 'anim.move' ? sampleObject(its, { ...tl, speed: 'linear' }, op.at ?? 0) : now;
  const here = op.position ?? op.to ?? (op.by ? from.position.map((v, i) => v + op.by[i]) : now.position.map((v, i) => v + (op.move?.[i] ?? 0)));
  if (to === 'ahead' && op.op !== 'anim.move') throw new Error('facing "ahead" is for anim.move: the way it goes');
  const ahead = to === 'ahead' ? here.map((v, i) => 2 * v - from.position[i]) : null, who = typeof to === 'string' && !ahead ? find(doc, to) || castHere(doc, to) : null;
  if (!who && !ahead && !(Array.isArray(to) && to.length === 3 && to.every(Number.isFinite))) throw new Error('facing is the id of a thing in the scene, or [x, y, z]');
  const there = ahead || (who ? stands(who).position : to), yaw = (Math.atan2(there[0] - here[0], there[2] - here[2]) * 180) / Math.PI;
  if (Math.hypot(there[0] - here[0], there[2] - here[2]) < 1e-6) throw new Error('it would stand on the very point that it is to face: give a point further on, or "ahead" for the way it goes');
  return [0, n2(yaw + 360 * Math.round((from.rotation[1] - yaw) / 360)), 0];
}

/** An op as the scene takes it, from one as a reply may write it. */
function meant(doc, given) {
  if (!given || typeof given !== 'object' || typeof given.op !== 'string') throw new Error('each change is an object with "op"');
  const op = clone(given);
  if (!ALLOWED.includes(op.op)) {
    if (/^shot|^(timeline|audio|meta|load)$/.test(op.op)) throw new Error('the shots, their order and lengths, the frame and the song are the ledger\'s: change them with the fp tool, and the scene follows');
    throw new Error(`there is no change "${op.op}". There are: ${ALLOWED.join(', ')}`);
  }
  if (op.at != null && op.op !== 'anim.move') { op.t ??= op.at; delete op.at; }
  if (op.t != null && op.op === 'anim.move') { op.at ??= op.t; delete op.t; }
  const its = op.op === 'add' || op.id == null ? undefined : find(doc, op.id);
  if (its) op.id = its.id;
  if (op.model != null) {
    if (op.cast != null || its?.type === 'person') throw new Error(BLOCKS);
    if (op.type != null && op.type !== 'model') throw new Error('it is either a "type" or a "model"');
  } else if (op.type === 'model' && its?.type !== 'model') throw new Error('say which 3D model, with "model": its name or its id in the library');
  const kind = op.cast != null ? 'person' : op.model != null ? 'model' : op.type || its?.type;
  const takes = [...TAKES[op.op], ...(TIMED.includes(op.op) ? ['shot'] : []), ...(op.op === 'add' || op.op === 'update' ? Object.keys(PRIMITIVES[kind]?.params || {}) : [])].filter((k) => k !== 'file' && !BODY.includes(k));
  const odd = Object.keys(op).find((k) => k !== 'op' && !takes.includes(k));
  if (odd) throw new Error(BODY.includes(odd) ? BLOCKS : `it takes no "${odd}". It takes: ${takes.join(', ')}${odd === 'shot' ? '. This change holds for every shot' : ''}`);
  if (op.model != null) {
    Object.assign(op, { type: 'model', file: modelMeant(doc, op.model).file });
    delete op.model;
  }
  if (op.shot != null) op.shot = shotOf(doc, op.shot);
  else if (TIMED.includes(op.op)) {
    if (doc.shots.length > 1) throw new Error('say which shot, with "shot"');
    op.shot = doc.shot;
  }
  if (op.color != null) {
    const hex = colourOf(op.color);
    if (!hex) throw new Error(`"${op.color}" is no colour it knows: give a plain name, or #rrggbb`);
    op.color = hex;
  }
  if (String(op.note ?? '').startsWith('cast:') || (op.op === 'update' && castName(its || {}))) delete op.note;
  if (op.op === 'add') {
    if (op.cast != null) {
      const who = (doc.controls.barsheet?.cast || []).find((c) => c.name.toLowerCase() === String(op.cast).toLowerCase());
      if (!who) throw new Error(`"${op.cast}" is not of this scene's cast: ${(doc.controls.barsheet?.cast || []).map((c) => c.name).join(', ') || 'it has none'}`);
      const here = castHere(doc, who.name);
      if (here) throw new Error(`${who.name} is in the scene already, with id ${here.id}`);
      Object.assign(op, { type: 'person', name: who.name, h: who.height || null, color: who.colour || GREY, note: `cast:${who.name}` });
      delete op.cast;
    }
    op.color ??= GREY;
  }
  if (op.facing != null) {
    if (op.op !== 'add' && !its) throw new Error(`there is no "${op.id}" in the scene`);
    op.rotation = facing(doc, op, its);
    delete op.facing;
  }
  if (op.low != null) {
    if (its?.type !== 'person') throw new Error('"low" is for a person: it is how high they are against their own height');
    if (!(op.low >= 0.3 && op.low <= 1)) throw new Error('low is 0.3 to 1, and 1 is on their feet');
    op.scale = [its.scale[0], n3(op.low * Math.abs(its.scale[0])), its.scale[2]];
    delete op.low;
  }
  if (op.op === 'key.add' || op.op === 'key.update') {
    if (op.lens != null) {
      if (!(op.lens >= 4 && op.lens <= 800)) throw new Error('lens is in mm, 4 to 800');
      op.fov = lensToFov(+op.lens);
      delete op.lens;
    }
    const tl = shotTimeline(doc, op.shot);
    const was = op.op === 'key.add' ? null : tl.keys.find((k) => k.id === (op.id ?? op.index));
    const t = op.t ?? was?.t ?? 0;
    if (typeof op.target === 'string') op.target = centreOf({ ...doc, timeline: tl }, op.target, t);
    if (op.op === 'key.add') {
      const now = tl.keys.length ? sampleCamera({ ...tl, speed: 'linear' }, t) : null;
      if (!now && (op.position == null || op.target == null)) throw new Error('this shot has no camera yet: give position and target');
      if (now) for (const k of ['position', 'target', 'fov', 'roll']) op[k] ??= now[k];
    }
  }
  return op;
}

/** The scene with a reply's changes in it, all of them or none. Throws the sentence the reply reads. */
export function carryOut(doc, ops, most = MOST_OPS) {
  if (!Array.isArray(ops) || !ops.length || ops.length > most) throw new Error(`ops is a list of 1 to ${most} changes`);
  let now = doc;
  const results = ops.map((op, i) => {
    try {
      const one = meant(now, op), moves = one.op.startsWith('anim.'), its = moves && now.objects.find((o) => o.id === one.id);
      if (moves && !its) throw new Error(`there is no "${one.id}" in the scene`);
      if (moves && !now.shots.some((s) => s.id === one.shot)) throw new Error(`there is no shot "${one.shot}"`);
      let next, did = { id: one.id };
      if (one.op === 'anim.place' || (one.op === 'anim.remove' && one.t == null)) { // it stands for the whole shot
        const at = sampleObject(its, { ...shotTimeline(now, one.shot), speed: 'linear' }, 0), { doc: { objects: [put] } } = applyOps({ ...now, objects: [{ ...its, ...at, anim: undefined }] }, { op: 'update', id: one.id, position: one.position, rotation: one.rotation, scale: one.scale });
        next = onlyIn(now, one.id, one.shot, { stand: put });
      } else ({ doc: next, results: [did] } = applyOps(now, one));
      if (moves) check(now, next);
      if (one.op === 'anim.key' || one.op === 'anim.move' || (one.op === 'anim.remove' && one.t != null)) next = onlyIn(now, one.id, one.shot, { did: next.objects.find((o) => o.id === one.id), till: one.op === 'anim.move' ? (one.at ?? 0) + (one.over ?? 1) : one.op === 'anim.key' ? one.t ?? 0 : null });
      if (op.op === 'duplicate') { const copy = next.objects.find((o) => o.id === did.id); if (castName(copy)) delete copy.note; } // there is one of each person
      check(now, next);
      now = next;
      return did;
    } catch (e) {
      if (e.constructor === Error) e.message = `change ${i + 1} (${String(op?.op).slice(0, 40)}): ${e.message}`;
      throw e;
    }
  });
  return { doc: now, results };
}

// ----------------------------------------------------------------------------- the scene in words
function turned([x, y, z], [a, b, c]) { // degrees, x then y then z, as three.js has them
  const R = Math.PI / 180, r = (u, v, d) => [u * Math.cos(d * R) - v * Math.sin(d * R), u * Math.sin(d * R) + v * Math.cos(d * R)];
  [x, y] = r(x, y, c); [z, x] = r(z, x, b); [y, z] = r(y, z, a);
  return [x, y, z];
}

function unturned([x, y, z], [a, b, c]) {
  const R = Math.PI / 180, r = (u, v, d) => [u * Math.cos(d * R) - v * Math.sin(d * R), u * Math.sin(d * R) + v * Math.cos(d * R)];
  [y, z] = r(y, z, -a); [z, x] = r(z, x, -b); [x, y] = r(x, y, -c);
  return [x, y, z];
}

/** Whether the line from an eye to a point goes through an object's box before it gets there. */
function covers(o, stands, eye, point) {
  const [lo, hi] = boxOf(o), own = (p) => unturned(p.map((v, i) => v - stands.position[i]), stands.rotation).map((v, i) => v / (stands.scale[i] || 1));
  const a = own(eye), b = own(point);
  let [from, to] = [0, 0.999];
  for (let i = 0; i < 3; i++) {
    const d = b[i] - a[i];
    if (Math.abs(d) < 1e-9) { if (a[i] < lo[i] || a[i] > hi[i]) return false; continue; }
    const [p, q] = [(lo[i] - a[i]) / d, (hi[i] - a[i]) / d];
    from = Math.max(from, Math.min(p, q)); to = Math.min(to, Math.max(p, q));
  }
  return from < to;
}

/** What stands between the camera and an object: words, or ''. */
function hiddenBy(o, stands, cam, others) {
  const [lo, hi] = boxOf(o), points = [];
  for (const x of [0.2, 0.5, 0.8]) for (const y of [0.15, 0.5, 0.85]) points.push(turned([lo[0] + (hi[0] - lo[0]) * x, lo[1] + (hi[1] - lo[1]) * y, (lo[2] + hi[2]) / 2].map((v, i) => v * stands.scale[i]), stands.rotation).map((v, i) => v + stands.position[i]));
  const rows = others.map(([x, at]) => [x.id, points.map((p) => covers(x, at, cam.position, p))]).filter(([, hits]) => hits.some(Boolean));
  const n = points.filter((_, i) => rows.some(([, hits]) => hits[i])).length;
  return n < 4 ? '' : `, ${n === 9 ? 'hidden' : 'partly hidden'} behind ${rows.map(([id]) => id).join(' and ')}`;
}

/** Where an object stands in the picture a camera has: words, or null when it is not in it. */
function inFrame(o, stands, cam, aspect) {
  const sub = (a, b) => a.map((v, i) => v - b[i]), dot = (a, b) => a.reduce((s, v, i) => s + v * b[i], 0), len = (a) => Math.hypot(...a) || 1;
  const f = sub(cam.target, cam.position).map((v, _, a) => v / len(a));
  const flat = Math.hypot(f[0], f[2]);
  let right = flat > 1e-4 ? [-f[2] / flat, 0, f[0] / flat] : [1, 0, 0];
  let up = [right[1] * f[2] - right[2] * f[1], right[2] * f[0] - right[0] * f[2], right[0] * f[1] - right[1] * f[0]];
  const roll = ((cam.roll || 0) * Math.PI) / 180;
  [right, up] = [right.map((v, i) => v * Math.cos(roll) + up[i] * Math.sin(roll)), up.map((v, i) => v * Math.cos(roll) - right[i] * Math.sin(roll))] /* app/viewport.js poseCamera */;
  const [lo, hi] = boxOf(o), tan = Math.tan((cam.fov * Math.PI) / 360);
  let [x0, x1, y0, y1, behind] = [Infinity, -Infinity, Infinity, -Infinity, 0];
  for (let i = 0; i < 8; i++) {
    const own = [i & 1 ? hi[0] : lo[0], i & 2 ? hi[1] : lo[1], i & 4 ? hi[2] : lo[2]].map((v, k) => v * stands.scale[k]);
    const d = sub(turned(own, stands.rotation).map((v, k) => v + stands.position[k]), cam.position), deep = dot(d, f);
    if (deep < 0.05) { behind++; continue; }
    const x = dot(d, right) / (deep * tan * aspect), y = dot(d, up) / (deep * tan);
    x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
  }
  if (behind === 8 || x1 < -1 || x0 > 1 || y1 < -1 || y0 > 1) return null;
  if (behind) return 'partly behind the camera';
  const mid = (Math.max(-1, x0) + Math.min(1, x1)) / 2, tall = Math.round(50 * (Math.min(1, y1) - Math.max(-1, y0)));
  const cut = [x0 < -1.02 && 'left', x1 > 1.02 && 'right', y1 > 1.02 && 'top', y0 < -1.02 && 'bottom'].filter(Boolean);
  const front = turned([0, 0, 1], stands.rotation), eye = sub(cam.position, stands.position), seen = (front[0] * eye[0] + front[2] * eye[2]) / (Math.hypot(front[0], front[2]) * Math.hypot(eye[0], eye[2]) || 1);
  const side = o.type !== 'person' ? '' : seen > 0.7 ? ', from the front' : seen < -0.7 ? ', from behind' : ', from the side';
  return `${mid < -0.33 ? 'left' : mid > 0.33 ? 'right' : 'middle'}, ${tall}% of the height${side}${cut.length ? `, cut off at the ${cut.join(' and ')}` : ''}`;
}

const MOST_SEEN = 16, MOST_MODELS = 40; // people first
const listed = (list, sep, most) => (list.length > most ? `${list.slice(0, most).join(sep)}${sep}and ${list.length - most} more` : list.join(sep));
function framed(doc, tl, t) {
  const cam = sampleCamera(tl, t), aspect = doc.meta.width / doc.meta.height, there = [], out = [];
  const all = [...doc.objects.filter((o) => o.type === 'person'), ...doc.objects.filter((o) => o.type !== 'person' && o.type !== 'plane')].map((o) => [o, sampleObject(o, tl, t)]);
  for (const [o, at] of all) {
    const words = inFrame(o, at, cam, aspect);
    if (words) there.push(`${o.id} (${words}${hiddenBy(o, at, cam, all.filter(([x]) => x !== o))})`); else out.push(o.id);
  }
  const some = (list, sep) => listed(list, sep, MOST_SEEN);
  return `  in the picture at ${n2(t)} s${t > tl.duration - 1.5 / tl.fps ? ', its last frame' : ''}: ${some(there, '; ') || 'nothing'}${out.length ? `. Not in it: ${some(out, ', ')}` : ''}`;
}

const SIDES = { person: ['h'], plane: ['w', 'd'], sphere: ['r'], torus: ['r', 'tube'], cylinder: ['r', 'h'], cone: ['r', 'h'], capsule: ['r', 'h'] };
const FREE = ['extrude', 'lathe', 'tube', 'loft'];
const sizeIn = (p, sides) => `${sides.map((k) => `${k} ${n2(p[k])}`).join(' ')} m`;
/** Its shape and size: "box, w 2 h 0.8 d 1 m". */
function shapeOf(doc, o) {
  if (FREE.includes(o.type)) return 'freeform shape';
  const p = { ...o.params, ...(o.type === 'person' ? { h: objectHeight(o) } : {}) };
  const kind = o.type === 'person' ? 'figure' : o.type === 'model' ? `3D model ${modelOf(doc, o.params.file)?.name ?? 'that is gone from the library'}` : o.type;
  return `${kind}, ${sizeIn(p, SIDES[o.type] || ['w', 'h', 'd'])}${o.scale.some((v) => v !== 1) ? `, scaled ${at3(o.scale)}` : ''}`;
}

/** Where a time of the whole scene lies: the shot, and the seconds into it. */
function placeOf(doc, t, holds) {
  const list = shotList(doc), begins = (s) => s.timeline.start || 0;
  const s = [...list].reverse().find((x) => t >= begins(x) - (holds ? -1e-3 : 1e-3)) || list[0];
  return { shot: s.name || s.id, t: n2(t - begins(s)) };
}

function pathOf(doc, o) {
  if (!o.anim?.length) return 'stands still';
  const rows = [];
  for (const k of o.anim) {
    const p = placeOf(doc, k.t, k.ease === 'hold'), at = `${at3(k.position)}${k.rotation.some(Boolean) ? ` turned ${at3(k.rotation)}` : ''}${o.type === 'person' && k.scale[0] && Math.abs(k.scale[1] / k.scale[0] - 1) > 0.005 ? ` low ${n2(k.scale[1] / Math.abs(k.scale[0]))}` : ''}`;
    if (rows.at(-1)?.shot !== p.shot) rows.push({ shot: p.shot, keys: [] });
    rows.at(-1).keys.push([p.t, at]);
  }
  return rows.map(({ shot, keys }) => `${shot} ${keys.length > 1 && keys.every((k) => k[1] === keys[0][1]) ? `stands at ${keys[0][1]}` : keys.map(([t, at]) => `${t} s ${at}`).join(' -> ')}`).join(' -> ');
}

/** The beats that fall in a shot, numbered in it and in its own seconds, a bar's first with its number: the film's tempo, counted from the start of the scene. */
function beatsIn(doc, tl) {
  const g = doc.controls.barsheet?.grid, a = tl.start || 0;
  if (!g) return '';
  const beat = 60 / g.bpm, out = [];
  for (let k = Math.ceil(a / beat - 1e-6); k * beat < a + tl.duration - 1e-6 && out.length < 64; k++) out.push(`${out.length + 1} at ${n2(k * beat - a)} s${k % g.beats ? '' : ` (bar ${k / g.beats + 1})`}`);
  return out.length ? `  beats of this shot: ${out.join(', ')}` : '';
}

/**
 * The scene as a reply reads it. looking: what the director has in front of them ({shot, time, view, selected, camera, dirty}), or null.
 * only: {shots, objects} (ids) for a part of it, after a change. whole: the shots that are told in full (ids); null for all.
 */
export function sceneText(doc, looking = null, only = null, whole = null) {
  const out = [], list = shotList(doc), ids = doc.controls.barsheet?.ids || {};
  if (!only) {
    out.push('Metres and degrees. y is up and the ground is y 0. A position is the middle of a thing\'s underside. A figure at rotation [0, 0, 0] faces +z, and a turn of +90 round y has it face +x.');
    if (looking) {
      const s = list.find((x) => x.id === looking.shot) || list.find((x) => x.active), c = looking.camera, sel = doc.objects.find((o) => o.id === looking.selected);
      out.push(`The director has shot ${s.name || s.id} open at ${n2(looking.time || 0)} s and looks ${looking.view === 'shot' ? 'through its camera' : 'at the set from outside the shot'}`
        + `${c ? `, from ${at3(c.position)} at ${at3(c.target)}, ${Math.round(fovToLens(c.fov))} mm` : ''}.${looking.view === 'shot' && looking.dirty ? ' They moved the camera there by hand and have not set a key: that is the framing they mean, and it is not in the shot yet.' : ''}`
        + ` ${sel ? `Selected: ${sel.id} (${sel.name}).` : 'Nothing is selected.'}`);
    }
  }
  const objects = doc.objects.filter((o) => !only || only.objects.includes(o.id));
  if (objects.length || !only) out.push(only ? 'Changed:' : `In the scene: ${objects.length || 'nothing yet'}`);
  for (const o of objects) {
    out.push(`- ${o.id} "${o.name}"${castName(o) ? ' (cast)' : ''}: ${shapeOf(doc, o)}, ${colourName(o.color)}, at ${at3(o.position)}${o.rotation.some(Boolean) ? `, turned ${at3(o.rotation)}` : ''}`
      + `${o.note && !castName(o) ? `, note: ${o.note}` : ''}${o.anim?.length ? `; moves: ${pathOf(doc, o)}` : ''}`);
  }
  if (!only) {
    const missing = (doc.controls.barsheet?.cast || []).filter((c) => !castHere(doc, c.name));
    if (missing.length) out.push(`Of the scene's cast and not in it yet: ${missing.map((c) => `${c.name}${c.height ? ` (${c.height} m)` : ''}`).join(', ')}`);
    const models = modelsOf(doc);
    if (models.length) out.push(`3D models of the library, each with its id and its size: ${listed(models.map((m) => `${calledModel(m)} ${sizeIn(modelSize(m), ['w', 'h', 'd'])}`), '; ', MOST_MODELS)}`);
  }
  for (const s of list) {
    if (only && !only.shots.includes(s.id)) continue;
    const tl = s.timeline, id = ids[s.id] || s.id;
    if (whole && !whole.includes(s.id)) { out.push('', `shot ${id}: ${n2(tl.start || 0)} to ${n2((tl.start || 0) + tl.duration)} s of the scene, ${tl.keys.length} camera keys${tl.keys.length ? `; ${shotBrief(doc, s.id).start?.text || ''}` : ''}`); continue; }
    out.push('', `${briefText({ ...shotBrief(doc, s.id), audio: null })}${id !== s.id ? `\n  its id: ${id}` : ''}`);
    if (!tl.keys.length) continue;
    const beats = beatsIn(doc, tl);
    if (beats) out.push(beats);
    out.push(`  camera keys: ${tl.keys.map((k) => `${k.id} ${n2(k.t)} s from ${at3(k.position)} at ${at3(k.target)}, ${Math.round(fovToLens(k.fov))} mm${k.roll ? `, roll ${n2(k.roll)}` : ''}`).join('; ')}`);
    const b = shotBrief(doc, s.id), moves = b.objects.length || b.segments.some((g) => g.kind !== 'hold');
    out.push(framed(doc, tl, 0), ...(moves ? [framed(doc, tl, tl.duration / 2)] : []), framed(doc, tl, tl.duration - 1 / tl.fps));
  }
  return out.join('\n');
}

const ROOM = 36000; // characters that a scene may take: a tool's answer holds that and HOW (desk/fp_mcp.py SCENE_OUT)
/** The scene as a reply asks to read it: whole, or, where that is too long, whole only in the shots it names, or in the one that is open. */
export function readText(doc, looking, shots) {
  const asked = Array.isArray(shots) && shots.length ? shots.slice(0, 100).map((s) => shotOf(doc, s)) : null, all = sceneText(doc, looking, null, asked);
  if (asked || all.length <= ROOM) return all;
  return `${sceneText(doc, looking, null, [doc.shots.some((s) => s.id === looking?.shot) ? looking.shot : doc.shot])}\n\nThe other shots are told in short, since the scene is long. Call again with shots, a list of their ids, to read them in full.`;
}

// ----------------------------------------------------------------------------- what one reply changed
// A record: {touched: [key], was, now: the scene before and after it as far as it touched it, hand: [key] what was changed by hand between two changes
// of it, rows, back: those things as they were left when it was taken back}. A key is object:<id> or camera:<shot>.
const cameraOf = (tl) => ({ keys: tl.keys, interp: tl.interp, speed: tl.speed });
function thing(doc, key) {
  const [kind, id] = [key.slice(0, key.indexOf(':')), key.slice(key.indexOf(':') + 1)];
  if (kind === 'object') return doc.objects.find((o) => o.id === id) || null;
  const s = shotList(doc).find((x) => x.id === id);
  return s ? cameraOf(s.timeline) : null;
}

function put(doc, key, value) {
  const id = key.slice(key.indexOf(':') + 1);
  if (key.startsWith('camera:')) { if (value && doc.shots.some((s) => s.id === id)) Object.assign(shotTimeline(doc, id), clone(value)); return; }
  const i = doc.objects.findIndex((o) => o.id === id);
  if (!value) { if (i >= 0) doc.objects.splice(i, 1); } else if (i >= 0) doc.objects[i] = clone(value); else doc.objects.push(clone(value));
}

/** A scene with its shots and cameras, and of its objects those of `keys`. */
function partOf(doc, keys) {
  const out = clone({ ...doc, audio: undefined, objects: doc.objects.filter((o) => keys.includes(`object:${o.id}`)) });
  if (out.controls.barsheet) out.controls = { barsheet: { ...out.controls.barsheet, parked: {} } };
  return out;
}

const keysOf = (doc) => [...doc.objects.map((o) => `object:${o.id}`), ...doc.shots.map((s) => `camera:${s.id}`)];

/** The record of a reply after one more change of it, from the scene right before to right after. facts: what the ledger has now (barsheet.js fit). */
export function recorded(record, before, after, facts) {
  const changed = [...new Set([...keysOf(before), ...keysOf(after)])].filter((k) => !eq(thing(before, k), thing(after, k)));
  const was = record ? fit(record.was, facts) : partOf(before, []);
  const fresh = changed.filter((k) => !record?.touched.includes(k));
  for (const k of fresh) put(was, k, thing(before, k));
  const touched = [...(record?.touched || []), ...fresh], now = record ? fit(record.now, facts) : partOf(after, []);
  const hand = [...new Set([...(record?.hand || []), ...changed.filter((k) => !fresh.includes(k) && !eq(thing(now, k), thing(before, k)))])];
  for (const k of changed) put(now, k, thing(after, k));
  return { touched, was, now, hand, rows: rowsOf(touched, before, after, was) };
}

/** A record that is taken back, or of which nothing is left: with its things as they are now (desk/blockout3d.py replied). */
export const gone = (doc, record) => ({ ...record, back: partOf(doc, record.touched) });

/**
 * The scene with a reply's changes taken back: {doc, also}. also: the names of what was changed since, which goes back too. null: there is nothing
 * to take back. others: the other records; what one of them put back when it was taken back stays, since this reply's change went with it.
 */
export function takenBack(doc, record, facts, others = []) {
  const backs = others.filter((r) => r.back && r.touched.some((k) => record.touched.includes(k))).map((r) => ({ touched: r.touched, doc: fit(r.back, facts) }));
  const was = fit(record.was, facts), now = fit(record.now, facts), next = clone(doc), also = [];
  for (const k of record.touched) {
    const [w, n, is] = [was, now, doc].map((d) => thing(d, k));
    if (eq(is, w) || (is === null && n !== null)) continue; // as it was, or removed by hand since
    if (k.startsWith('camera:') && !w) continue;
    if (!eq(is, n) && backs.some((b) => b.touched.includes(k) && eq(is, thing(b.doc, k)))) continue;
    if (is !== null && n === null) { // the reply took it away, and another stands under its id
      if (castName(w)) continue;
      if (doc.objects.some((o) => eq({ ...o, id: '' }, { ...w, id: '' }))) continue; // it is back already
      let id = w.id;
      while (next.objects.some((o) => o.id === id)) id += '-2';
      next.objects.push({ ...clone(w), id });
      continue;
    }
    if (!eq(is, n) || record.hand?.includes(k)) also.push(nameOf(doc, k));
    put(next, k, w);
  }
  return eq(next, doc) ? null : { doc: next, also };
}

function nameOf(doc, key) {
  if (key.startsWith('object:')) return thing(doc, key)?.name || key.slice(7);
  const s = doc.shots.find((x) => x.id === key.slice(7));
  return `Camera of ${s?.name || key.slice(7)}`;
}

/** What the camera of a shot does, for the director: things by their names. */
function cameraWords(doc, id) {
  const b = shotBrief(doc, id);
  if (!b.start) return 'none';
  const moves = b.segments.filter((g) => g.kind !== 'hold').map((g) => `${g.from} to ${g.to} s: ${g.text}`);
  const text = [b.start.text, ...(moves.length ? moves : ['holds'])].join('; ');
  return doc.objects.reduce((s, o) => s.replaceAll(new RegExp(`\\b(of|at|around|on) ${o.id}(?![\\w-])`, 'g'), (_, w) => `${w} ${o.name}`), text);
}

/** What the page says of each thing: {thing, name, is: added | removed | changed, fields: [{field, before, after}]}. */
function rowsOf(touched, before, after, was) {
  const rows = [];
  for (const k of [...touched].sort((a, b) => b.startsWith('object:') - a.startsWith('object:'))) {
    const [a, b] = [thing(was, k), thing(after, k)];
    if (eq(a, b)) continue;
    const row = { thing: k, name: nameOf(b ? after : was, k), is: !a ? 'added' : !b ? 'removed' : 'changed', cast: Boolean((b || a).note?.startsWith('cast:')), fields: [] };
    const field = (name, x, y) => { if (x !== y) row.fields.push({ field: name, before: x, after: y }); };
    if (k.startsWith('camera:')) {
      const others = before.objects.filter((o) => !was.objects.some((x) => x.id === o.id) && !touched.includes(`object:${o.id}`)); // what it was framed on
      field('Camera', cameraWords({ ...was, objects: [...was.objects, ...others] }, k.slice(7)), cameraWords(after, k.slice(7)));
    } else {
      const say = (doc, o) => (o ? { Name: o.name, Shape: shapeOf(doc, o), Colour: colourName(o.color), Place: at3(o.position), Turned: at3(o.rotation), Path: pathOf(doc, o), Note: castName(o) ? '' : o.note || '' } : {});
      const [x, y] = [say(was, a), say(after, b)];
      for (const f of ['Name', 'Shape', 'Colour', 'Place', 'Turned', 'Path', 'Note']) field(f, x[f] ?? '', y[f] ?? '');
      if (!a) row.fields = row.fields.filter((f) => !(f.field === 'Name' || (f.field === 'Turned' && f.after === '[0, 0, 0]') || (f.field === 'Path' && f.after === 'stands still')));
    }
    rows.push(row);
  }
  return rows;
}
