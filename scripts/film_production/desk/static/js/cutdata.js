// barsheet: the Cut step's own words, limits and small helpers, and the server's answer made into what its page shows (views/cut.js).

import { stepHref } from "./nav.js";
import { add, clear } from "./ui.js";
import { isIn } from "./kinds.js";
import { T, build } from "./views/cut.js";

const DEFAULT_FPS = 24;
export const SPEEDS = [0.5, 1];
const SWELL_S = 0.08; // a line in a take comes up to its volume, and goes back, over this long, as in the saved film (cut_reel.py)
export const MOMENT_S = 0.05; // a moment this close to the end of what plays is cut off, as on the server (cut.in_part)
export const DRIFT_S = 0.15; // playing: an element is corrected only past this
export const PARK_S = 0.02; // paused: an element is put back when it is further than this from its place
export const FIX_GAP_MS = 400; // playing: at most one correction per element in this time, so a slow file cannot thrash
export const END_PAD_S = 0.03; // a target this close to a file's end counts as past it
export const LABEL_W = 176; // the lane label column, px (the CSS uses the same figure)
export const ZOOM_MIN = 2; // px per second
export const ZOOM_MAX = 600;
export const ZOOM_STEP = 1.5;
export const WAVE_MAX_BYTES = 60 * 1024 * 1024;
export const AT_MIN = -600;
export const AT_MAX = 36000;
export const AUDIO_EXT = [".wav", ".mp3", ".flac", ".ogg", ".m4a"];
export const KIND_ORDER = { song: 0, voice: 1, sfx: 2 };
export const KINDS = [["song", "Song"], ["voice", "Voice line"], ["sfx", "Sound effect"]];
export const SOURCES = [["cut", "The versions in the cut"], ["newest", "The newest versions"], ["guide", "The guide"], ["animatic", "The animatic"]];
export const NOT_PLAYED = "this file could not be played";
export const NOTHING = "Nothing here yet";
export const SHORT_S = 0.1; // a file that ends this much before its place does leaves a gap that is shown

export const enc = encodeURIComponent;

export function finite(x) {
  if (typeof x === "number") return Number.isFinite(x);
  return typeof x === "string" && x.trim() !== "" && Number.isFinite(Number(x));
}
const num = (x, d = 0) => (finite(x) ? Number(x) : d);
export const str = (x) => (x === null || x === undefined ? "" : String(x));
export const objs = (x) => (Array.isArray(x) ? x.filter((i) => i && typeof i === "object") : []);
export const clamp = (x, lo, hi) => Math.min(Math.max(x, lo), hi);
export const round = (x, places) => Math.round(x * 10 ** places) / 10 ** places;

export function playable(file, kind) {
  return !!file && typeof file === "object" && file.exists === true && !!file.url && file.kind === kind;
}

/** Whether a take stands in for the one that is not picked yet. */
export const unpicked = (job, take) => isIn(`take:${job}/${take.n}`, "waits", "not_picked");

export function versionWord(v) {
  const s = str(v).replace(/^v/i, "");
  return s ? `version ${s}` : "";
}

export function lensWords(lens) {
  if (lens === null || lens === undefined || lens === "") return "";
  return finite(lens) ? `${Number(lens)} mm` : str(lens);
}

/** An address in the open film: hashTo(project, step, item, more) -> #/p/<p>/f/<film>/<step>/<item>/<more>. */
export function hashTo(project, step, item, ...more) {
  return stepHref(project, T ? T.film : null, step, item) + more.map((p) => `/${enc(p)}`).join("");
}

/** Rebuild `box` only when `sig` differs from the last build, so a refresh does not disturb focus or typing. */
export function patch(box, sig, build) {
  if (box.dataset.sig === sig) return;
  box.dataset.sig = sig;
  clear(box);
  const content = build();
  if (content) add(box, content);
}

export function overlayOpen() {
  const o = document.getElementById("overlays");
  return !!o && o.childElementCount > 0;
}

function parseAspect(a) {
  const m = /^\s*(\d+(?:\.\d+)?)\s*[:/x]\s*(\d+(?:\.\d+)?)\s*$/i.exec(str(a));
  if (m && Number(m[1]) > 0 && Number(m[2]) > 0) return Number(m[1]) / Number(m[2]);
  return 16 / 9;
}

export function isAudioName(name) {
  const n = str(name).toLowerCase();
  return AUDIO_EXT.some((e) => n.endsWith(e));
}

function spanOf(o) {
  const start = num(o.start_s, NaN);
  const end = num(o.end_s, NaN);
  return Number.isFinite(start) && Number.isFinite(end) && end > start ? { start, end } : null;
}

function takeOf(t) {
  if (!t || typeof t !== "object") return null;
  return { n: t.n, verdict: str(t.verdict), file: t.file && typeof t.file === "object" ? t.file : null };
}

/** How a sound is heard, as the cut has it (core/mix.py). */
const mixOf = (x) => ({ gainDb: num(x && x.gain_db), mute: Boolean(x) && x.mute === true, trimEnd: Math.max(0, num(x && x.trim_end_s)), fadeIn: Math.max(0, num(x && x.fade_in_s)), fadeOut: Math.max(0, num(x && x.fade_out_s)) });

/** How much of a sound that is heard from a to b comes through at t, 0 to 1: what it comes in and goes out over. */
export function levelAt(x, a, b, t) {
  const long = Math.max(0, b - a);
  const [i, o] = [Math.min(x.fadeIn, long), Math.min(x.fadeOut, long)];
  return (i > 0 ? clamp((t - a) / i, 0, 1) : 1) * (o > 0 ? clamp((b - t) / o, 0, 1) : 1);
}

/** How much louder or quieter a take's own sound is at t, for the line it says there (core/cut.py heard): 1 is as its file is. */
export function swellAt(x, t) {
  return (x.swells || []).reduce((by, s) => by * (1 + (10 ** (s.db / 20) - 1) * clamp(Math.min(t - s.start, s.end - t) / SWELL_S, 0, 1)), 1);
}

function versionOf(v) {
  if (!v || typeof v !== "object") return null;
  return { v: v.v, verdict: str(v.verdict), file: v.file && typeof v.file === "object" ? v.file : null };
}

export function normalize(raw) {
  const d = raw && typeof raw === "object" ? raw : {};
  const fps = num(d.fps, 0);
  const barS = num(d.bar_s, 0);
  const bpm = num(d.bpm, 0);
  const sc = d.scene && typeof d.scene === "object" ? d.scene : {};
  const byStart = (a, b) => a.start - b.start || a.end - b.end;
  const pieces = (list) => objs(list).map((p) => { const sp = spanOf(p); return sp && { job: str(p.job), ...sp, in: num(p.in_s), apart: false, take: takeOf(p.take) }; }).filter(Boolean);
  // the takes' own sound where it starts or ends apart from its picture, or is not heard as its file has it: those pieces are silent themselves
  const heard = objs(d.heard).map((x) => { const sp = spanOf(x); return sp && { ...sp, in: num(x.in_s), take: `${x.job}/${x.n}`, ...mixOf(x), swells: (Array.isArray(x.swells) ? x.swells : []).map(([start, end, db, line]) => ({ start: num(start), end: num(end), db: num(db), line: str(line) })), file: x.file && typeof x.file === "object" ? x.file : null }; }).filter(Boolean);
  const apart = new Set(objs(d.heard).flatMap((x) => (Array.isArray(x.of) ? x.of : [])));
  const cut = objs(d.cut).flatMap((p, i) => pieces([p]).map((x) => ({ ...x, apart: apart.has(i) })));
  return {
    scene: { id: str(sc.id), name: str(sc.name) },
    parked: d.parked === true,
    scenes: objs(d.scenes).map((s) => ({ id: str(s.id), name: str(s.name) })).filter((s) => s.id),
    fps: fps > 0 && fps <= 240 ? fps : DEFAULT_FPS,
    ratio: parseAspect(d.aspect),
    barS: barS > 0 ? barS : null,
    bpm: bpm > 0 ? bpm : null,
    meter: d.meter ? str(d.meter) : null,
    length: Math.max(0, num(d.length_s, 0)),
    planned: typeof d.planned_s === "number" && Number.isFinite(d.planned_s) ? d.planned_s : null,
    structure: objs(d.structure).map((s) => {
      const sp = spanOf(s);
      return sp && { id: str(s.id), title: str(s.title), part: str(s.part), ...sp };
    }).filter(Boolean).sort(byStart),
    shots: objs(d.shots).map((s) => {
      const sp = spanOf(s);
      return sp && { id: str(s.piece) || str(s.id), shot: str(s.id), takes: Array.isArray(s.takes) ? s.takes.map(str) : [], plays: str(s.plays), size: str(s.size), lens: s.lens, move: str(s.move), thumb: s.thumb && typeof s.thumb === "object" ? s.thumb : null, planned: num(s.planned_s, sp.end - sp.start), sound: mixOf(s.sound), ...sp };
    }).filter(Boolean).sort(byStart),
    byHand: { moved: !!(d.by_hand && d.by_hand.moved), off: d.by_hand && Array.isArray(d.by_hand.off) ? d.by_hand.off.map(str) : [], trimmed: d.by_hand && Array.isArray(d.by_hand.trimmed) ? d.by_hand.trimmed.map(str) : [] },
    trims: new Map(Object.entries(d.trims && typeof d.trims === "object" ? d.trims : {}).filter(([, x]) => x && x.file && playable(x.file, "video")).map(([id, x]) => [id, {
      job: str(x.job), n: x.n, in: num(x.in_s), out: num(x.out_s), lead: num(x.lead_s), tail: num(x.tail_s), set: x.set === true, url: x.file.url, bytes: num(x.file.bytes, NaN),
      others: objs(x.others).map((o) => ({ shot: str(o.shot), piece: str(o.piece), in: num(o.in_s), out: num(o.out_s) })),
    }])),
    guide: versionOf(d.guide),
    animatic: versionOf(d.animatic),
    jobs: objs(d.jobs).map((j, i) => {
      const sp = spanOf(j);
      const c = j.counts && typeof j.counts === "object" ? j.counts : {};
      return sp && {
        id: str(j.id), key: `${str(j.id)}:${i}`, ...sp, take: takeOf(j.take), newest: takeOf(j.newest),
        counts: { total: num(c.total), waits: num(c.waits), approved: num(c.approved), rejected: num(c.rejected) },
      };
    }).filter(Boolean),
    cut,
    heard,
    newest: pieces(d.newest),
    cuts: objs(d.cuts).map((c) => ({ id: str(c.id), name: str(c.name), own: c.own === true, note: str(c.note), inUse: c.in_use === true })),
    audio: objs(d.audio).map((a) => ({
      id: str(a.id), kind: str(a.kind), label: str(a.label), at: num(a.at_s), in: Math.max(0, num(a.in_s)),
      ...mixOf(a), run: Array.isArray(a.run_s) ? a.run_s.map((x) => num(x)) : null, ofFilm: a.film_song === true, file: a.file && typeof a.file === "object" ? a.file : null,
      fromLine: a.made_from && typeof a.made_from === "object" ? str(a.made_from.line) : "",
      fromCurrent: a.made_from && typeof a.made_from === "object" ? a.made_from.current !== false : true,
    })).filter((a) => a.id),
    lines: objs(d.lines).map((x) => ({
      id: str(x.id), who: str(x.who), text: str(x.text), at: num(x.at_s), len: Math.max(0, num(x.len_s)), in: Math.max(0, num(x.in_s)), placed: x.placed === true, gainDb: num(x.gain_db),
      file: playable(x.sound, "audio") ? x.sound : null, laid: str(x.laid), saidBy: objs(x.said_by).map((y) => ({ take: str(y.take), at: num(y.at_s) })),
    })).filter((x) => x.id),
    notes: objs(d.notes).map((n) => ({ t: num(n.t, NaN), text: str(n.text), by: str(n.by), date: n.date })).filter((n) => Number.isFinite(n.t)),
  };
}

// ----------------------------------------------------------------------------- segments
/**
 * The picture for the chosen source as a sorted list covering [0, length] with no gaps and no overlaps:
 * {start, end, kind: "video" | "still" | "none", url, mediaAt, label}. The takes come laid by the server, piece by piece
 * in order, each with its place in its file; the guide and the animatic run on scene time.
 */
/** The takes as `mode` plays them, in order and none over another: {start, end, in, job, take, waits, last}. In the cut a take that
    waits to be picked stands where none is picked. lens: Map file url -> seconds, of the files that were read. */
