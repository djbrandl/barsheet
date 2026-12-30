// The canvas as barsheet runs it (desk/blockout3d.py): one process for one scene of a film, on a port of its own, for as long as
// the desk that started it lives. The first line on stdout is {"port"}. stdin stays open; when it closes, this ends.
//   node server/barsheet.mjs <scene.json>     env: BARSHEET_DESK (the desk's addresses, by commas), BARSHEET_KEY (what the desk
//   shows to change what the ledger holds), CANVAS_EXPORTS (where a rendered file lands)
import path from 'node:path';
import { check, fit, gateOf, tame } from '../core/barsheet.js';
import { setGate } from '../core/curves.js';
import { startServer } from './index.mjs';

const [scene] = process.argv.slice(2);
const desks = (process.env.BARSHEET_DESK || '').split(',').filter((x) => /^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(x));
const key = process.env.BARSHEET_KEY;
if (!scene || !key || !desks.length) { console.error('usage: BARSHEET_KEY=... BARSHEET_DESK=http://127.0.0.1:8770 node server/barsheet.mjs <scene.json>'); process.exit(2); }

let song = null; // {file, path}: the sound the ledger names, served from where it lies

const own = {
  open(doc) { setGate(gateOf(doc.meta)); return tame(doc); },
  check,
  // what the page and the desk use. The rest of the canvas's server (its chat, saves, image mode, keys, uploads) does not answer.
  only: new Set(['GET /api/doc', 'GET /api/status', 'GET /api/events', 'POST /api/op', 'POST /api/undo', 'POST /api/redo', 'POST /api/presence', 'POST /api/rpc', 'POST /api/rpc/result', 'POST /api/upload']),
  file: (pathname) => (song && pathname === `/audio/${song.file}` ? song.path : null),
  headers: { 'content-security-policy': `frame-ancestors ${desks.join(' ')}`, 'x-content-type-options': 'nosniff' },
  routes: ({ json, readJson, rebase }) => ({
    'POST /api/barsheet': async (req, res) => {
      if (req.headers['x-barsheet-key'] !== key) return json(res, 403, { ok: false, error: 'refused' });
      const facts = await readJson(req);
      song = facts.song ? { file: facts.song.file, path: path.resolve(facts.song.path) } : null;
      json(res, 200, { ok: true, rev: rebase((doc) => fit(doc, facts)) });
    },
  }),
};

process.stdin.on('end', () => process.exit(0)).on('error', () => process.exit(0)).resume();
startServer({ port: 0, scene, quiet: true, own }).then(({ port }) => console.log(JSON.stringify({ port })), (e) => { console.error(e.message); process.exit(1); });
