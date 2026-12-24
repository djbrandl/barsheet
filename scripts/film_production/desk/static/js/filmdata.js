// barsheet: what a page reads of the open film, kept until the ledger moves, and the lamps: one mark on a scene or a run
// where it needs someone. A filled amber lamp is a take to pick, a hollow ring is worth a look, cyan is running, red is
// refused or failed.

import { api } from "./api.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const num = (x) => (typeof x === "number" && Number.isFinite(x) ? x : null);

const SCENE_RUNGS = ["beats", "plan", "stills", "previs", "blockout", "refs"];

// ----------------------------------------------------------------------------- data
const cache = { key: null, rev: null, film: null, pending: null };

/**
 * Everything the strip and Film read for one film of a world, for the project answer `d` (read with that film):
 * {d, board, model, takes, run, aff}. Read again when the ledger's rev moves; `fresh` reads again anyway (a run may
 * have started without a ledger write).
 */
export async function loadFilm(project, d, { fresh = false, film = null } = {}) {
  const key = `${project}\n${film || ""}`;
  if (!fresh && cache.key === key && cache.rev === d.rev && cache.film) return cache.film;
  if (!fresh && cache.pending && cache.key === key && cache.rev === d.rev) return cache.pending;
  cache.key = key;
  cache.rev = d.rev;
  const p = Promise.all([
    api.storyboard(project, film).catch(() => null),
    api.model(project, film).catch(() => null),
    api.takes(project, film).catch(() => null),
    api.run(project).catch(() => null),
    api.affected(project).catch(() => null),
  ]).then(([board, model, takes, run, aff]) => {
    const F = { d, film, board, model, takes, run, aff };
    if (cache.key === key && cache.rev === d.rev) {
      cache.film = F;
      cache.pending = null;
    }
    return F;
  });
  cache.pending = p;
  cache.film = null;
  return p;
}

/** The last read of this film, whatever its rev (for a first paint), or null. */
export function lastFilm(project, film = null) {
  return cache.key === `${project}\n${film || ""}` ? cache.film : null;
}

// ----------------------------------------------------------------------------- the lamps
/** The waiting rows (takes to pick, failed and unfetched runs, requests without an answer) by their job. */
function waitingFor(d) {
  const byJob = new Map();
  for (const w of arr(d.waiting)) byJob.set(w.job, [...(byJob.get(w.job) || []), w]);
  return byJob;
}

/** The lamp of what waits on a job: a take to pick comes before a run that failed. */
const waitLamp = (waits) => (waits.some((w) => w.kind === "take") ? ["you", "your pick"]
  : waits.some((w) => w.kind === "unanswered" && w.state !== "running") ? ["you", "no answer: it may have been charged"]
  : waits.some((w) => w.kind === "unanswered") ? ["you", "its run waits for the provider"]
  : waits.some((w) => w.kind === "unfetched") ? ["you", "paid for, not here yet"] : ["stop", "the last run failed"]);

/** What runs now: [{kind, job?, key?, scene?}] from the run status, the machine's lamp. */
function running(run) {
  if (!run) return [];
  const out = [];
  const one = (kind, b) => { if (b && typeof b === "object") out.push({ kind, ...b }); else if (b) out.push({ kind }); };
  one("paid", run.busy);
  for (const k of ["local", "review", "voice"]) one(k, run[k] && run[k].busy);
  return out;
}

/** The last run of each kind that ended refused or failed: the red lamp on its job or scene. */
function refusedRuns(run) {
  if (!run) return [];
  const out = [];
  for (const r of [run.run, run.local && run.local.run, run.review && run.review.run, run.voice && run.voice.run]) {
    if (r && typeof r === "object" && r.state && !["done", "running", "starting", "stopped"].includes(r.state)) out.push(r);
  }
  return out;
}

function marksOf(aff, key) {
  const n = aff && aff.by_item ? aff.by_item[key] : null;
  return { stale: n ? n.affected || 0 : 0, flags: n ? n.flags || 0 : 0 };
}

/** The lamps of a film: {scenes: Map(scene id -> lamp or null), jobs: Map(run id -> lamp)}; a lamp is [kind, words]. */
export function lampsOf(F) {
  const byJob = waitingFor(F.d);
  const runs = running(F.run);
  const refused = refusedRuns(F.run);
  const out = { scenes: new Map(), jobs: new Map() };
  for (const sc of arr(F.d.scenes)) {
    const jobs = arr(sc.jobs).filter((j) => j.on_ladder && !j.replaces); // the runs that carry its shots
    for (const j of jobs) {
      const waits = byJob.get(j.id) || [];
      const m = marksOf(F.aff, `job:${j.id}`);
      const takes = arr(j.takes).map((tk) => marksOf(F.aff, `take:${j.id}/${tk.n}`));
      const lamp = waits.length ? waitLamp(waits)
        : runs.some((r) => (r.kind === "paid" || r.kind === "local") && r.job === j.id) ? ["machine", "rendering"]
        : runs.some((r) => r.kind === "review" && typeof r.key === "string" && r.key.includes(j.id)) ? ["machine", "Gemini is reading"]
        : refused.some((r) => r.job === j.id) ? ["stop", "refused"]
        : m.stale || takes.some((x) => x.stale) ? ["ring", "out of date"]
        : m.flags || takes.some((x) => x.flags) ? ["ring", "open flag"] : null;
      if (lamp) out.jobs.set(j.id, lamp);
    }
    const others = arr(sc.jobs).filter((j) => !jobs.includes(j)).flatMap((j) => byJob.get(j.id) || []); // what waits on an earlier run waits on the scene
    const marks = [`scene:${sc.id}`, ...SCENE_RUNGS.map((k) => `rung:${sc.id}/${k}`)].map((k) => marksOf(F.aff, k));
    const own = others.length ? waitLamp(others) : runs.some((r) => r.kind === "voice" && r.scene === sc.id) ? ["machine", "speaking"]
      : marks.some((x) => x.stale) ? ["ring", "out of date"] : marks.some((x) => x.flags) ? ["ring", "open flag"] : null;
    const all = [own, ...jobs.map((j) => out.jobs.get(j.id))].filter(Boolean);
    out.scenes.set(sc.id, all.find((l) => l[0] === "you") || all.find((l) => l[0] === "stop") || all.find((l) => l[0] === "machine") || null);
  }
  return out;
}

/** The seconds the film's scenes add up to; null while none has a length. */
export function plannedOf(d) {
  const all = arr(d.scenes).map((sc) => num(sc.planned_s)).filter((x) => x !== null);
  return all.length ? Math.round(all.reduce((n, x) => n + x, 0) * 10) / 10 : null;
}
