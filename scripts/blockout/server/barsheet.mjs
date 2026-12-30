// The canvas as barsheet runs it (desk/blockout3d.py): one process for one scene of a film, on a port of its own, for as long as
// the desk that started it lives. The first line on stdout is {"port"}, or {"unreadable"}: whether the scene's file is why it did not start. stdin stays open; when it closes, this ends.
//   node server/barsheet.mjs <scene.json>     env: BARSHEET_DESK (the desk's addresses, by commas), BARSHEET_KEY (what the desk
//   shows to change what the ledger holds), CANVAS_EXPORTS (where a rendered file lands)
import fs from 'node:fs';
import path from 'node:path';
import { check, fit, gateOf, papers, tame } from '../core/barsheet.js';
import { setGate } from '../core/curves.js';
import { MODEL_FILE, modelOf, shotList } from '../core/doc.js';
import { HOW, carryOut, gone, readText, recorded, sceneText, shotOf, takenBack } from '../core/reply.js';
import { glbInfo, startServer } from './index.mjs';

const [scene] = process.argv.slice(2);
const desks = (process.env.BARSHEET_DESK || '').split(',').filter((x) => /^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(x));
const key = process.env.BARSHEET_KEY;
if (!scene || !key || !desks.length) { console.error('usage: BARSHEET_KEY=... BARSHEET_DESK=http://127.0.0.1:8770 node server/barsheet.mjs <scene.json>'); process.exit(2); }

/** What a picture of the scene is drawn from: which shot is open and what was read of the song change nothing in it. */
const seen = (doc) => JSON.stringify([doc.meta, doc.env, doc.objects, doc.objects.map((o) => modelOf(doc, o.params.file)?.v), shotList(doc).map((s) => [s.id, s.timeline])]);
let facts = null; // what the ledger was last said to hold
const replies = path.join(path.dirname(path.resolve(scene)), 'replies'); // <a reply's id>.json: what it changed (core/reply.js recorded)
const recordAt = (id) => { if (!/^[0-9a-f]{32}$/.test(String(id))) throw new Error('no such reply'); return path.join(replies, `${id}.json`); };
const recordOf = (id) => { try { return JSON.parse(fs.readFileSync(recordAt(id), 'utf8')); } catch (e) { if (e.code === 'ENOENT') return null; throw e; } };
function keep(id, record) {
  const at = recordAt(id);
  if (!record) return void fs.rmSync(at, { force: true });
  fs.mkdirSync(replies, { recursive: true });
  fs.writeFileSync(`${at}.tmp`, JSON.stringify(record));
  fs.renameSync(`${at}.tmp`, at);
}
/** The records of the scene's other replies. One that cannot be read is no reason to refuse. */
function others(id) {
  let names = [];
  try { names = fs.readdirSync(replies); } catch (e) { if (e.code !== 'ENOENT') throw e; }
  return names.map((n) => /^([0-9a-f]{32})\.json$/.exec(n)?.[1]).filter((x) => x && x !== id).flatMap((x) => {
    try { return [{ id: x, ...recordOf(x) }]; } catch (e) { console.error(`the record of a reply could not be read: ${x}`, e); return []; }
  });
}
let song = null; // {file, path}: the sound the ledger names, served from where it lies
let models = new Map(); // the library's 3D models by their file's name: {path, v, size: {w, h, d} or null}, served from where they lie too

/** The 3D models the desk names ([{file, name, v, path}]), each measured once as long as its file is the same: {models, unread}. unread: the files of those that
 *  cannot be measured, which no scene is offered. */
async function measured(list) {
  const now = new Map(), out = [], unread = [];
  for (const { file, name, v, path: given } of list) {
    if (!MODEL_FILE.test(file)) continue;
    const at = path.resolve(given), was = models.get(file);
    let it = was?.path === at && was.v === v ? was : null;
    if (!it) {
      try {
        const box = glbInfo(await fs.promises.readFile(at))?.box;
        it = { path: at, v, size: box && Object.fromEntries(['w', 'h', 'd'].map((k, i) => [k, +(box[1][i] - box[0][i]).toPrecision(6)])) };
        if (it.size && !(Math.max(...Object.values(it.size)) > 0)) it.size = null;
      } catch (e) { console.error(`the 3D model ${file} could not be read: ${e.message}`); unread.push(file); continue; }
    }
    if (!it.size && it !== was) console.error(`the 3D model ${file} has no shape that can be measured`);
    now.set(file, it);
    if (it.size) out.push({ file, name, v, ...it.size });
    else unread.push(file);
  }
  models = now;
  return { models: out, unread };
}

const own = {
  open(doc) { setGate(gateOf(doc.meta)); return tame(doc); },
  check,
  // what the page and the desk use. The rest of the canvas's server (its chat, saves, image mode, keys, uploads) does not answer.
  only: new Set(['GET /api/doc', 'GET /api/status', 'GET /api/events', 'POST /api/op', 'POST /api/undo', 'POST /api/redo', 'POST /api/presence', 'POST /api/rpc', 'POST /api/rpc/result', 'POST /api/upload']),
  file(pathname) {
    if (song && pathname === `/audio/${song.file}`) return song.path;
    const model = pathname.startsWith('/models/') && models.get(pathname.slice('/models/'.length));
    return model?.size ? model.path : null;
  },
  headers: { 'content-security-policy': `frame-ancestors ${desks.join(' ')}`, 'x-content-type-options': 'nosniff' },
  routes: ({ json, readJson, rebase, rpc, now, commit, told }) => ({
    // the scene in a conversation. The desk asks for the reply that is being written: {looking, shots} reads it, {id, ops, looking} changes it.
    // clip: the changes are a clip's whole layout, which the desk worked out (clip_layout.py), and are many
    'POST /api/barsheet/reply': async (req, res) => {
      if (req.headers['x-barsheet-key'] !== key) return json(res, 403, { ok: false });
      try {
        const { id, ops, looking, shots, clip } = await readJson(req), was = now().doc;
        if (!ops) return json(res, 200, { ok: true, how: HOW, text: readText(was, looking, shots) });
        const { doc, results } = carryOut(was, ops, clip ? 5000 : undefined), old = recordOf(id);
        keep(id, recorded(old, was, doc, facts)); // before the change stands: what stands can be taken back
        try { commit(doc, 'reply', 'a reply', { one: id }); } catch (e) { keep(id, old); throw e; }
        const named = [...new Set(ops.map((o) => o.shot).filter(Boolean).map((s) => shotOf(doc, s)))];
        const objects = results.flatMap((r) => r.id || []);
        json(res, 200, { ok: true, text: `Done, ${ops.length === 1 ? 'one change' : `${ops.length} changes`}.\n${sceneText(doc, null, { shots: named.length ? named : [looking?.shot || doc.shot], objects })}` });
      } catch (e) { json(res, e.status || 400, { ok: false, why: told(e) }); }
    },
    'POST /api/barsheet/undo': async (req, res) => {
      if (req.headers['x-barsheet-key'] !== key) return json(res, 403, { ok: false });
      try {
        const { id } = await readJson(req), record = recordOf(id);
        const rest = record ? others(id) : [], back = record && takenBack(now().doc, record, facts, rest);
        if (record && !back) keep(id, gone(now().doc, record));
        if (!back) return json(res, 409, { ok: false, why: 'Nothing of that reply is left in the scene to take back.' });
        commit(back.doc, 'reply', 'a reply taken back');
        const taken = gone(back.doc, record);
        keep(id, taken);
        for (const { id: other, ...r } of rest) { // a reply whose change went with it has nothing left either
          if (r.touched.some((k) => record.touched.includes(k)) && !takenBack(back.doc, r, facts, [taken])) keep(other, gone(back.doc, r));
        }
        json(res, 200, { ok: true, also: back.also });
      } catch (e) { json(res, e.status || 400, { ok: false, why: told(e) }); }
    },
    // the scene as a video, with its cut list and its sheet: drawn by the page that has it open. `why`: a sentence for the director
    'POST /api/barsheet/export': async (req, res) => {
      if (req.headers['x-barsheet-key'] !== key) return json(res, 403, { ok: false });
      const { version } = await readJson(req), was = now().doc;
      const bare = shotList(was).filter((s) => !s.timeline.keys.length).map((s) => s.name || s.id);
      if (bare.length) return json(res, 409, { ok: false, why: `No camera is set in ${bare.join(', ')}. Press Key there, then export again.` });
      try {
        const made = await rpc('export', { name: 'guide', grid: false }, 15 * 60 * 1000);
        if (seen(now().doc) !== seen(was)) return json(res, 409, { ok: false, why: 'The scene was changed while its video was being made. Press again.' });
        json(res, 200, { ok: true, path: made.path, frames: made.frames, fps: made.fps, boxes: made.boxes || [], ...papers(was, version) });
      } catch (e) {
        console.error(e.message);
        json(res, 409, { ok: false, why: { 409: 'The 3D page of this scene is not open, and the video is made there. Open it, then press again.',
          410: 'The 3D page was left before its video was done, so none was made. Open it, then press again.' }[e.status] || null });
      }
    },
    'POST /api/barsheet': async (req, res) => {
      if (req.headers['x-barsheet-key'] !== key) return json(res, 403, { ok: false, error: 'refused' });
      const given = await readJson(req);
      facts = { ...given, ...await measured(given.models || []) };
      song = facts.song ? { file: facts.song.file, path: path.resolve(facts.song.path) } : null;
      json(res, 200, { ok: true, rev: rebase((doc) => fit(doc, facts)) });
    },
  }),
};

process.stdin.on('end', () => process.exit(0)).on('error', () => process.exit(0)).resume();
try {
  const { port } = await startServer({ port: 0, scene, quiet: true, own });
  console.log(JSON.stringify({ port }));
} catch (e) {
  console.error(e.message);
  process.stdout.write(`${JSON.stringify({ unreadable: Boolean(e.unreadable) })}\n`, () => process.exit(1));
}
