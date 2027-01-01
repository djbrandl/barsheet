// barsheet: what a page reads of the open film, kept until the ledger moves.

import { api } from "./api.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const num = (x) => (typeof x === "number" && Number.isFinite(x) ? x : null);

// ----------------------------------------------------------------------------- data
const revOf = (d) => `${d.rev} ${d.live}`; // the ledger, and what runs that the ledger does not say
const cache = { key: null, rev: null, film: null, reads: null };
const quiet = (p) => p.catch(() => null);

/**
 * One read of a film for the project answer `d` (read with that film), shared by the page and the rows above it, so both
 * say the same: {board, model, takes, run, aff}, each a promise. Read again when the ledger's rev moves; `fresh` reads
 * again anyway (a run may have started without a ledger write). One that fails is not kept.
 */
export function readFilm(project, d, { fresh = false, film = null } = {}) {
  const key = `${project}\n${film || ""}`;
  if (!fresh && cache.reads && cache.key === key && cache.rev === revOf(d)) return cache.reads;
  const reads = { board: api.storyboard(project, film), model: api.model(project, film), takes: api.takes(project, film) };
  const after = Promise.all([reads.takes, reads.board].map(quiet)); // what a page shows first is asked for first: the desk answers one thing at a time
  reads.run = after.then(() => api.run(project));
  reads.aff = after.then(() => api.affected(project));
  Object.assign(cache, { key, rev: revOf(d), film: null, reads });
  for (const p of Object.values(reads)) p.catch(() => { if (cache.reads === reads) cache.reads = null; });
  return reads;
}

/** The whole read at once: {d, film, board, model, takes, run, aff}, null for a part that could not be read. */
export async function loadFilm(project, d, { fresh = false, film = null } = {}) {
  const reads = readFilm(project, d, { fresh, film });
  if (cache.reads === reads && cache.film) return cache.film;
  const [board, model, takes, run, aff] = await Promise.all([reads.board, reads.model, reads.takes, reads.run, reads.aff].map(quiet));
  const F = { d, film, board, model, takes, run, aff };
  if (cache.reads === reads) cache.film = F;
  return F;
}

/** The last read of this film, whatever its rev (for a first paint), or null. */
export function lastFilm(project, film = null) {
  return cache.key === `${project}\n${film || ""}` ? cache.film : null;
}

/** The seconds the film's scenes add up to; null while none has a length. */
export function plannedOf(d) {
  const all = arr(d.scenes).filter((sc) => !sc.parked).map((sc) => num(sc.planned_s)).filter((x) => x !== null);
  return all.length ? Math.round(all.reduce((n, x) => n + x, 0) * 10) / 10 : null;
}
