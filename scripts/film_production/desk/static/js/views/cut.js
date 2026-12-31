// barsheet: the Cut step (#/p/<world>/f/<film>/cut[/<scene>]): one scene of the film at a time. The picture as the takes,
// the guide and the animatic give it plays at the left; beside it stands the cut of the film that is in use, with its form, and
// under that what is chosen: the scene, or the take, the shot or the sound pressed on the lanes under both, each with its own
// form and its own presses. The bar is the cut's: its presses are the same ones whatever is chosen. Nothing is rendered here.
//
// The engine: one clock drives everything. While playing, t = t0 + (performance.now() - p0) / 1000 * rate, read in
// requestAnimationFrame; no media element ever moves the clock. The picture is a list of segments built from the chosen
// source. Two <video> elements take turns: the shown one is nudged to the clock only when it is off by more than
// DRIFT_S, the other loads and parks on the next segment so the cut is a swap. Each sound entry is an <audio> element
// routed through its own GainNode in one AudioContext, made on the first Play (a user gesture).

import { ai } from "../models.js";
import { LINKS } from "../schema.js";
import { api } from "../api.js";
import { stepHref, needHref } from "../nav.js";
import { refusalView } from "../form.js";
import { h, add, clear, fmt, button, field, emptyState, spinner, toast, attempt, modal, promptDialog, errorText, isTyping, Told } from "../ui.js";
import { act, sign, face, relabel } from "../icons.js";
import { activityItem } from "../activity.js";
import { setBar, press, afterSave, note } from "../bar.js";
import { pageForm, formPresses, unsavedOf, watchForms } from "./film.js";
import { smallForm } from "../forms.js";
import { redraw, props, links, refList, plainHead, shownFields } from "../thing.js";
import { ref, isIn, mark, fieldOf } from "../kinds.js";
import { titleOf, shortTitle, known, say } from "../names.js";
import { sizeWords } from "../words.js";
import { heldKeys } from "../kept.js";
import { cutWatch } from "../cutwatch.js";
import { songBox } from "../song.js";
import { trimmer } from "../trimmer.js";
import { waveFor, drawWave } from "../wave.js";
import { voicesHere, readLine, stopReading } from "../speech.js";

const DEFAULT_FPS = 24;
const SPEEDS = [0.5, 1];
const MOMENT_S = 0.05; // a moment this close to the end of what plays is cut off, as on the server (cut.in_part)
const DRIFT_S = 0.15; // playing: an element is corrected only past this
const PARK_S = 0.02; // paused: an element is put back when it is further than this from its place
const FIX_GAP_MS = 400; // playing: at most one correction per element in this time, so a slow file cannot thrash
const END_PAD_S = 0.03; // a target this close to a file's end counts as past it
const LABEL_W = 176; // the lane label column, px (the CSS uses the same figure)
const ZOOM_MIN = 2; // px per second
const ZOOM_MAX = 600;
const ZOOM_STEP = 1.5;
const WAVE_MAX_BYTES = 60 * 1024 * 1024;
const AT_MIN = -600;
const AT_MAX = 36000;
const AUDIO_EXT = [".wav", ".mp3", ".flac", ".ogg", ".m4a"];
const KIND_ORDER = { song: 0, voice: 1, sfx: 2 };
const KINDS = [["song", "Song"], ["voice", "Voice line"], ["sfx", "Sound effect"]];
const SOURCES = [["cut", "The versions in the cut"], ["newest", "The newest versions"], ["guide", "The guide"], ["animatic", "The animatic"]];
const NOT_PLAYED = "this file could not be played";
const NOTHING = "Nothing here yet";
const SHORT_S = 0.1; // a file that ends this much before its place does leaves a gap that is shown


let T = null; // the mounted view's state; null while unmounted

const enc = encodeURIComponent;

// ----------------------------------------------------------------------------- small helpers
function finite(x) {
  if (typeof x === "number") return Number.isFinite(x);
  return typeof x === "string" && x.trim() !== "" && Number.isFinite(Number(x));
}
const num = (x, d = 0) => (finite(x) ? Number(x) : d);
const str = (x) => (x === null || x === undefined ? "" : String(x));
const objs = (x) => (Array.isArray(x) ? x.filter((i) => i && typeof i === "object") : []);
const clamp = (x, lo, hi) => Math.min(Math.max(x, lo), hi);
const round = (x, places) => Math.round(x * 10 ** places) / 10 ** places;

function playable(file, kind) {
  return !!file && typeof file === "object" && file.exists === true && !!file.url && file.kind === kind;
}

/** Whether a take stands in for the one that is not picked yet. */
const unpicked = (job, take) => isIn(`take:${job}/${take.n}`, "waits", "not_picked");

function versionWord(v) {
  const s = str(v).replace(/^v/i, "");
  return s ? `version ${s}` : "";
}

function lensWords(lens) {
  if (lens === null || lens === undefined || lens === "") return "";
  return finite(lens) ? `${Number(lens)} mm` : str(lens);
}

/** An address in the open film: hashTo(project, step, item, more) -> #/p/<p>/f/<film>/<step>/<item>/<more>. */
function hashTo(project, step, item, ...more) {
  return stepHref(project, T ? T.film : null, step, item) + more.map((p) => `/${enc(p)}`).join("");
}

/** Rebuild `box` only when `sig` differs from the last build, so a refresh does not disturb focus or typing. */
function patch(box, sig, build) {
  if (box.dataset.sig === sig) return;
  box.dataset.sig = sig;
  clear(box);
  const content = build();
  if (content) add(box, content);
}

function overlayOpen() {
  const o = document.getElementById("overlays");
  return !!o && o.childElementCount > 0;
}

function parseAspect(a) {
  const m = /^\s*(\d+(?:\.\d+)?)\s*[:/x]\s*(\d+(?:\.\d+)?)\s*$/i.exec(str(a));
  if (m && Number(m[1]) > 0 && Number(m[2]) > 0) return Number(m[1]) / Number(m[2]);
  return 16 / 9;
}

function isAudioName(name) {
  const n = str(name).toLowerCase();
  return AUDIO_EXT.some((e) => n.endsWith(e));
}

// ----------------------------------------------------------------------------- the answer, made safe to read
function spanOf(o) {
  const start = num(o.start_s, NaN);
  const end = num(o.end_s, NaN);
  return Number.isFinite(start) && Number.isFinite(end) && end > start ? { start, end } : null;
}

function takeOf(t) {
  if (!t || typeof t !== "object") return null;
  return { n: t.n, verdict: str(t.verdict), file: t.file && typeof t.file === "object" ? t.file : null };
}

function versionOf(v) {
  if (!v || typeof v !== "object") return null;
  return { v: v.v, verdict: str(v.verdict), file: v.file && typeof v.file === "object" ? v.file : null };
}

function normalize(raw) {
  const d = raw && typeof raw === "object" ? raw : {};
  const fps = num(d.fps, 0);
  const barS = num(d.bar_s, 0);
  const bpm = num(d.bpm, 0);
  const sc = d.scene && typeof d.scene === "object" ? d.scene : {};
  const byStart = (a, b) => a.start - b.start || a.end - b.end;
  const pieces = (list) => objs(list).map((p) => { const sp = spanOf(p); return sp && { job: str(p.job), ...sp, in: num(p.in_s), apart: false, take: takeOf(p.take) }; }).filter(Boolean);
  // the takes' own sound where it starts or ends apart from its picture: those pieces are silent themselves
  const heard = objs(d.heard).map((x) => { const sp = spanOf(x); return sp && { ...sp, in: num(x.in_s), take: `${x.job}/${x.n}`, file: x.file && typeof x.file === "object" ? x.file : null }; }).filter(Boolean);
  const apart = new Set(objs(d.heard).flatMap((x) => (Array.isArray(x.of) ? x.of : [])));
  const cut = objs(d.cut).flatMap((p, i) => pieces([p]).map((x) => ({ ...x, apart: apart.has(i) })));
  return {
    scene: { id: str(sc.id), name: str(sc.name) },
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
      return sp && { id: str(s.piece) || str(s.id), shot: str(s.id), takes: Array.isArray(s.takes) ? s.takes.map(str) : [], plays: str(s.plays), size: str(s.size), lens: s.lens, move: str(s.move), thumb: s.thumb && typeof s.thumb === "object" ? s.thumb : null, planned: num(s.planned_s, sp.end - sp.start), ...sp };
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
      gainDb: num(a.gain_db), mute: a.mute === true, ofFilm: a.film_song === true, file: a.file && typeof a.file === "object" ? a.file : null,
      fromLine: a.made_from && typeof a.made_from === "object" ? str(a.made_from.line) : "",
      fromCurrent: a.made_from && typeof a.made_from === "object" ? a.made_from.current !== false : true,
    })).filter((a) => a.id),
    lines: objs(d.lines).map((x) => ({
      id: str(x.id), who: str(x.who), text: str(x.text), at: num(x.at_s), len: Math.max(0, num(x.len_s)), in: Math.max(0, num(x.in_s)), placed: x.placed === true,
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
function takesLaid(D, mode, lens) {
  const has = (p) => p.take && playable(p.take.file, "video");
  const laid = (mode === "cut" ? D.cut : D.newest).filter(has).map((p) => ({ ...p, waits: unpicked(p.job, p.take) }));
  if (mode === "cut") {
    for (const p of D.newest.filter(has)) {
      if (!unpicked(p.job, p.take)) continue;
      let free = [[p.start, p.end]];
      for (const x of laid) free = free.flatMap(([a, b]) => [[a, Math.min(b, x.start)], [Math.max(a, x.end), b]]).filter(([a, b]) => b - a > 1e-3);
      for (const [a, b] of free) laid.push({ ...p, start: a, end: b, in: p.in + (a - p.start), waits: true });
    }
  }
  return laid.sort((a, b) => a.start - b.start).map((p) => {
    const long = lens.get(p.take.file.url);
    return { ...p, last: long > 0 ? Math.max(p.start, Math.min(p.end, p.start + long - p.in)) : p.end };
  });
}

/** Where a take's file ends before its place on the scene does: [{job, n, start, end}]. */
const gapsOf = (D, mode, lens) => (mode === "cut" || mode === "newest" ? takesLaid(D, mode, lens).filter((p) => p.end - p.last > SHORT_S).map((p) => ({ job: p.job, n: p.take.n, start: p.last, end: p.end })) : []);

function buildSegments(D, mode, lens) {
  const L = D.length;
  if (!(L > 0)) return [];
  const guide = D.guide && playable(D.guide.file, "video") ? D.guide : null;
  const anim = D.animatic && playable(D.animatic.file, "video") ? D.animatic : null;
  const fromTakes = mode === "cut" || mode === "newest";
  const out = [];
  const push = (seg) => { if (seg.end - seg.start > 1e-6) out.push(seg); };
  const none = (s, e) => push({ start: s, end: e, kind: "none", url: null, mediaAt: 0, label: NOTHING });

  const fill = (s, e) => {
    if (e - s <= 1e-6) return;
    if ((fromTakes || mode === "guide") && guide) {
      push({ start: s, end: e, kind: "video", url: guide.file.url, mediaAt: s, label: ["the guide", versionWord(guide.v)].filter(Boolean).join(", ") });
    } else if ((fromTakes || mode === "animatic") && anim) {
      push({ start: s, end: e, kind: "video", url: anim.file.url, mediaAt: s, label: ["the animatic", versionWord(anim.v)].filter(Boolean).join(", ") });
    } else if (fromTakes) {
      let c = s;
      for (const sh of D.shots) {
        if (sh.end <= c || sh.start >= e || !playable(sh.thumb, "image")) continue;
        const a = Math.max(c, sh.start);
        const b = Math.min(e, sh.end);
        if (b - a <= 1e-6) continue;
        if (a > c) none(c, a);
        push({ start: a, end: b, kind: "still", url: sh.thumb.url, mediaAt: 0, label: `the picture of ${titleOf(`shot:${sh.shot}`)}${sh.thumb.rough ? ", a rough still" : ""}` });
        c = b;
      }
      if (c < e) none(c, e);
    } else {
      none(s, e);
    }
  };

  let c = 0;
  if (fromTakes) {
    for (const p of takesLaid(D, mode, lens)) {
      const s = Math.max(p.start, c);
      const e = Math.min(p.end, L);
      if (e - s <= 1e-3) continue;
      fill(c, s);
      const over = e - p.last > SHORT_S ? clamp(p.last, s, e) : e;
      push({ start: s, end: over, kind: "video", url: p.take.file.url, mediaAt: p.in + (s - p.start), take: `${p.job}/${p.take.n}`, apart: mode === "cut" && p.apart, label: `${titleOf(`take:${p.job}/${p.take.n}`)}${p.waits ? ", not in the cut yet" : ""}` });
      if (over < e) push({ start: over, end: e, kind: "none", url: null, mediaAt: 0, label: `${titleOf(`take:${p.job}/${p.take.n}`)} is over: it is ${round(e - over, 1)} s shorter than its shots` });
      c = e;
    }
  }
  fill(c, L);

  // join neighbours that are one continuous piece of the same file
  const merged = [];
  for (const seg of out) {
    const last = merged[merged.length - 1];
    if (last && last.kind === seg.kind && last.url === seg.url && last.label === seg.label && Math.abs(last.end - seg.start) < 1e-6 &&
        !last.apart === !seg.apart && (seg.kind !== "video" || Math.abs((last.mediaAt - last.start) - (seg.mediaAt - seg.start)) < 1e-6)) {
      last.end = seg.end;
    } else {
      merged.push({ ...seg });
    }
  }
  return merged;
}

function segmentAt(segs, t, L) {
  if (!segs.length) return null;
  if (t >= L) return segs[segs.length - 1];
  for (const s of segs) if (t < s.end) return s;
  return segs[segs.length - 1];
}

function nextVideoAfter(segs, seg) {
  const i = segs.indexOf(seg);
  for (let k = i + 1; k < segs.length; k++) if (segs[k].kind === "video") return segs[k];
  return null;
}

// ----------------------------------------------------------------------------- the clock
function clockNow(E) {
  return E.playing ? Math.max(0, E.t0 + ((performance.now() - E.p0) / 1000) * E.rate) : E.t;
}

/**
 * Keep one element on the clock. `target` is where it should be; `run` is whether it should be playing now.
 * A target at or past the file's end parks it on its last frame. Paused: put exactly in place.
 */
function drive(el, target, run, force) {
  const dur = Number.isFinite(el.duration) && el.duration > 0 ? el.duration : Infinity;
  const past = target >= dur - END_PAD_S;
  if (!run || past) {
    // held still: set at once, no rate limit, even while an earlier seek is in flight (currentTime already reads the
    // pending target, so this never repeats); before metadata it becomes the start position
    if (!el.paused) el.pause();
    const want = Math.max(0, Math.min(target, dur));
    if (Math.abs(el.currentTime - want) > (run ? DRIFT_S : PARK_S)) {
      try {
        el.currentTime = want;
      } catch {
        // an engine that refuses a seek before metadata: loadedmetadata parks it
      }
    }
    return;
  }
  // playing: a forced sync (play, a seek, a rate or source change) corrects at once, even mid-seek
  if (el.readyState >= 1 && (force || !el.seeking)) {
    const off = Math.abs(el.currentTime - target);
    const nowMs = performance.now();
    // a paused or ended element is always put in place before play(): play() on an ended element restarts at 0
    if (off > DRIFT_S && (force || el.paused || el.ended || nowMs - (el._fixAt || 0) > FIX_GAP_MS)) {
      el.currentTime = target;
      el._fixAt = nowMs;
    }
  }
  if (el.paused) {
    const p = el.play();
    if (p && p.catch) p.catch(() => {});
  }
}

function setRateOn(el, rate) {
  if (el.defaultPlaybackRate !== rate) el.defaultPlaybackRate = rate;
  if (el.playbackRate !== rate) el.playbackRate = rate;
}

function loadInto(v, url, at) {
  v._url = url;
  v._failed = false;
  v._fixAt = 0;
  v.src = url;
  try {
    v.currentTime = Math.max(0, at); // before metadata this is the start position; loadedmetadata re-parks it anyway
  } catch {
    // some engines refuse a seek before metadata; the next sync places it
  }
}

function unload(v) {
  if (!v.paused) v.pause();
  v._url = null;
  v._failed = false;
  v.removeAttribute("src");
  v.load();
}

/** Put the picture and every sound where the clock says. `force` corrects past the playing threshold at once. */
function sync(mine, force) {
  const E = mine.eng;
  const D = mine.D;
  if (!D) return;
  const L = D.length;
  const t = Math.min(clockNow(E), L);
  const playing = E.playing;
  const look = !playing && E.look; // a frame of a version looked at while it is trimmed, wherever the playhead is
  const seg = look ? { start: t, end: t, kind: "video", url: look.url, mediaAt: look.at, label: look.label } : segmentAt(E.segs, t, L);
  const [va, vb] = E.vids;
  let shown = null;
  let showImg = false;
  let nowText = seg ? seg.label : NOTHING;
  let msg = "";
  let red = false;

  if (seg && seg.kind === "video") {
    let v = E.vids[E.cur];
    if (v._url !== seg.url) {
      const o = E.vids[1 - E.cur];
      if (o._url === seg.url) {
        E.cur = 1 - E.cur; // the cut: the parked element takes over
        if (!v.paused) v.pause(); // the outgoing element stops at once
        v = o;
      } else {
        loadInto(v, seg.url, seg.mediaAt + (t - seg.start));
      }
    }
    const other = E.vids[1 - E.cur];
    if (!other.paused) other.pause();
    if (!other.muted) other.muted = true;
    if (v.muted !== (!E.ownSound || !!seg.apart)) v.muted = !E.ownSound || !!seg.apart;
    setRateOn(v, E.rate);
    const target = seg.mediaAt + (t - seg.start);
    if (v._failed) {
      if (!v.paused) v.pause();
      msg = NOT_PLAYED;
      red = true;
    } else {
      drive(v, target, playing, force);
    }
    shown = v;
    // park the other element on the next piece of video so the cut is a swap
    const next = look ? null : nextVideoAfter(E.segs, seg);
    if (next) {
      if (other._url !== next.url) loadInto(other, next.url, next.mediaAt);
      else if (!other._failed && other.readyState >= 1 && !other.seeking && Math.abs(other.currentTime - next.mediaAt) > DRIFT_S) other.currentTime = next.mediaAt;
    }
    // only the shown element ever plays: a parked or outgoing one is held still, whatever happened above
    if (!other.paused) other.pause();
  } else {
    for (const v of E.vids) if (!v.paused) v.pause();
    if (seg && seg.kind === "still") {
      if (E.imgUrl !== seg.url) {
        E.imgUrl = seg.url;
        E.imgFailed = false;
        mine.els.img.src = seg.url;
      }
      showImg = true;
      if (E.imgFailed) {
        msg = NOT_PLAYED;
        red = true;
      }
    } else {
      msg = seg ? seg.label : NOTHING;
      nowText = "";
    }
    // park an element on the next piece of video, unless one already holds it
    const next = seg ? nextVideoAfter(E.segs, seg) : null;
    if (next && va._url !== next.url && vb._url !== next.url) loadInto(E.vids[E.cur], next.url, next.mediaAt);
  }
  va.classList.toggle("on", shown === va);
  vb.classList.toggle("on", shown === vb);
  mine.els.img.classList.toggle("on", showImg);
  E.nowText = nowText;
  E.msg = msg;
  E.msgRed = red;

  // the sound
  for (const rec of E.audio.values()) {
    if (!rec.el || rec.failed) {
      if (rec.el && !rec.el.paused) rec.el.pause();
      continue;
    }
    setRateOn(rec.el, E.rate);
    const started = t >= rec.at;
    const target = started ? t - rec.at + rec.in : rec.in;
    drive(rec.el, target, playing && started, force);
  }
  for (const own of E.own.values()) {
    const on = mine.source === "cut" && t >= own.start && t < own.end;
    if (own.el.muted !== !E.ownSound) own.el.muted = !E.ownSound;
    setRateOn(own.el, E.rate);
    drive(own.el, own.in + (on ? t - own.start : 0), playing && on, force);
  }
  if (force || !playing) hushLines(E);
  for (const { x, rec } of E.lines.values()) {
    const on = E.readLines && t >= x.at && !lineHeard(mine, x);
    if (rec.el && !rec.failed) {
      setRateOn(rec.el, E.rate);
      drive(rec.el, x.in + (on ? t - x.at : 0), playing && on, force);
    } else if (playing && on && t < x.at + x.len && !E.read.has(x.id)) {
      E.read.add(x.id);
      readLine(x, D.lines.map((y) => y.who), t - x.at, E.rate);
    }
  }
}

/** What says a line already where the picture is taken from now: "take", "sound", or "" when the lane of lines says it. */
function lineHeard(mine, x) {
  // the parts of the versions that are heard, a version's own sound set apart from its picture too: one says the line when its part holds that moment
  const parts = mine.eng.segs.filter((s) => s.take && !s.apart).map((s) => [s.take, s.mediaAt, s.end - s.start]);
  if (mine.source === "cut") for (const y of mine.D.heard) parts.push([y.take, y.in, y.end - y.start]);
  if (x.saidBy.some((y) => parts.some(([take, from, s]) => take === y.take && y.at >= from - MOMENT_S && y.at < from + s - MOMENT_S))) return "take";
  return x.laid ? "sound" : "";
}

/** No voice of this PC reads now, and every line that begins from here on is still to be read. */
function hushLines(E) {
  if (E.read.size) stopReading();
  E.read.clear();
}

/** An element for each line that has a recording, on the same clock as the laid sounds. */
function reconcileLines(mine) {
  const E = mine.eng;
  const want = new Map(mine.D.lines.map((x) => [x.id, x]));
  for (const [id, { rec }] of E.lines) if (!want.has(id)) { destroyRec(rec); E.lines.delete(id); }
  for (const [id, x] of want) {
    const was = E.lines.get(id);
    const same = was && was.rec.url === (x.file ? x.file.url : null);
    if (was && !same) destroyRec(was.rec);
    E.lines.set(id, { x, rec: same ? was.rec : makeRec(mine, { id, file: x.file && { ...x.file, bytes: null }, at: x.at, in: x.in, gainDb: 0, mute: false }) });
  }
}

function dropLines(E) {
  hushLines(E);
  for (const { rec } of E.lines.values()) destroyRec(rec);
  E.lines.clear();
}

/** One sound element for each stretch of a take's own sound that does not simply go with its picture. */
function reconcileOwn(mine) {
  const E = mine.eng;
  const want = new Map(mine.D.heard.filter((x) => playable(x.file, "video")).map((x) => [JSON.stringify([x.file.url, x.start, x.end, x.in]), x]));
  for (const [key, own] of E.own) if (!want.has(key)) { silence(own.el); E.own.delete(key); }
  for (const [key, x] of want) {
    if (E.own.has(key)) continue;
    const el = h("audio", { preload: "auto" });
    el.src = x.file.url;
    E.own.set(key, { ...x, el });
  }
}

function silence(el) {
  el.pause();
  el.removeAttribute("src");
  el.load();
}

// ----------------------------------------------------------------------------- transport
function play(mine) {
  const E = mine.eng;
  const D = mine.D;
  if (!D || E.playing || !(D.length > 0)) return;
  ensureAudio(mine); // inside the click or key: the AudioContext may start
  let t = E.t;
  if (t >= D.length - 1e-3) t = 0;
  E.t = t;
  E.t0 = t;
  E.p0 = performance.now();
  E.playing = true;
  E.look = null;
  sync(mine, true);
  paint(mine);
  reflect(mine);
  if (!E.raf) E.raf = requestAnimationFrame(() => frame(mine));
}

/** Stop the clock where it is (or at `at`), every element paused and parked in place. */
function halt(mine, at) {
  const E = mine.eng;
  const D = mine.D;
  const wasPlaying = E.playing;
  const L = D ? D.length : 0;
  const t = at === undefined ? clockNow(E) : at;
  E.t = clamp(Number.isFinite(t) ? t : 0, 0, L);
  E.playing = false;
  if (E.raf) cancelAnimationFrame(E.raf);
  E.raf = 0;
  sync(mine, true);
  paint(mine);
  reflect(mine);
  if (wasPlaying || at !== undefined) announceFocus(mine);
}

const pause = (mine) => { if (mine.eng.playing) halt(mine); };
/** Move the playhead. Playing: the clock re-anchors there and plays on. Paused: everything parks there. */
function seek(mine, x) {
  const E = mine.eng;
  const L = mine.D ? mine.D.length : 0;
  const t = clamp(Number(x) || 0, 0, L);
  E.look = null;
  if (!E.playing) return halt(mine, t);
  if (t >= L) return halt(mine, L); // a seek to the end is the end of the scene
  E.t0 = t;
  E.p0 = performance.now();
  sync(mine, true);
  paint(mine);
}
const toggle = (mine) => (mine.eng.playing ? pause(mine) : play(mine));

function frame(mine) {
  const E = mine.eng;
  E.raf = 0;
  if (T !== mine || !E.playing) return;
  const t = clockNow(E);
  if (t >= mine.D.length) {
    halt(mine, mine.D.length); // the end of the scene
    return;
  }
  sync(mine, false);
  paint(mine);
  E.raf = requestAnimationFrame(() => frame(mine));
}

function frameStep(mine, dir) {
  const fps = mine.D.fps;
  const t = clockNow(mine.eng);
  seek(mine, (Math.round(t * fps) + dir) / fps);
}

function barStep(mine, dir) {
  const t = clockNow(mine.eng);
  const b = mine.D.barS;
  if (!b) return seek(mine, t + dir);
  const k = dir > 0 ? Math.floor(t / b + 1e-6) + 1 : Math.ceil(t / b - 1e-6) - 1;
  return seek(mine, k * b);
}

function setRate(mine, r) {
  const E = mine.eng;
  if (E.playing) {
    E.t0 = clockNow(E);
    E.p0 = performance.now();
  }
  E.rate = r;
  sync(mine, true);
  reflect(mine);
}

function setSource(mine, mode) {
  if (mine.source === mode) return;
  const E = mine.eng;
  if (E.playing) {
    // keep playing from the same time: re-anchor the clock where it is now
    E.t0 = Math.min(clockNow(E), mine.D.length);
    E.p0 = performance.now();
  }
  mine.source = mode;
  E.segs = buildSegments(mine.D, mode, mine.lens);
  E.mediaSig = JSON.stringify(E.segs);
  sync(mine, true);
  renderRows(mine);
  paint(mine);
  reflect(mine);
}

/** How long each take's file is, read once from the file: where one ends early, the gap is laid. */
function readLengths(mine) {
  for (const p of [...mine.D.cut, ...mine.D.newest]) {
    const url = p.take && playable(p.take.file, "video") ? p.take.file.url : null;
    if (!url || mine.lens.has(url)) continue;
    mine.lens.set(url, 0);
    const v = h("video", { preload: "metadata", muted: true });
    v.addEventListener("loadedmetadata", () => {
      const s = v.duration;
      v.removeAttribute("src");
      v.load();
      if (T !== mine || !mine.D || !Number.isFinite(s)) return;
      mine.lens.set(url, s);
      mine.eng.segs = buildSegments(mine.D, mine.source, mine.lens);
      mine.eng.mediaSig = JSON.stringify(mine.eng.segs);
      renderRows(mine);
      renderFacts(mine);
      renderTrim(mine);
      if (!mine.eng.playing) sync(mine, true);
      paint(mine);
    }, { once: true });
    v.src = url;
  }
}

function barBeat(D, t) {
  if (!D.barS) return "";
  const bar = Math.floor(t / D.barS + 1e-9) + 1;
  let perBar = 0;
  const m = /^(\d+)\s*\/\s*\d+$/.exec(D.meter || "");
  if (m) perBar = Number(m[1]);
  else if (D.bpm) perBar = Math.round((D.barS * D.bpm) / 60);
  if (!(perBar > 0)) return `bar ${bar}`;
  const inBar = t - (bar - 1) * D.barS;
  const beat = clamp(Math.floor(inBar / (D.barS / perBar) + 1e-9) + 1, 1, perBar);
  return `bar ${bar}, beat ${beat}`;
}

const setText = (el, text) => { if (el.textContent !== text) el.textContent = text; };

/** Everything that moves with the clock. Cheap: text is written only when it changes. */
function paint(mine) {
  const E = mine.eng;
  const D = mine.D;
  const els = mine.els;
  if (!D || !els.tc) return;
  const t = Math.min(clockNow(E), D.length);
  setText(els.tc, fmt.tc(t));
  setText(els.barBeat, barBeat(D, t));
  relabel(els.momentBtn, act("ask", `Tell ${ai()} About ${fmt.tc(t)}`));
  setText(els.now, E.nowText);
  setText(els.msg, E.msg || "");
  els.msg.classList.toggle("red", !!E.msgRed);
  if (!E.look) mine.trim.cursor(inTake(mine, t));
  const x = LABEL_W + t * mine.zoom;
  const left = `${x}px`;
  if (els.playhead.style.left !== left) els.playhead.style.left = left;
  if (E.playing && !mine.drag) {
    // keep the playhead in view while playing
    const lanes = els.lanes;
    const visible = lanes.clientWidth;
    if (visible > LABEL_W + 40 && (x > lanes.scrollLeft + visible - 24 || x < lanes.scrollLeft + LABEL_W)) {
      lanes.scrollLeft = Math.max(0, x - LABEL_W - 24);
    }
  }
}

/** Button states: play or pause, speed, source, takes' own sound. */
function reflect(mine) {
  const els = mine.els;
  const E = mine.eng;
  const D = mine.D;
  if (!els.playBtn || !D) return;
  relabel(els.playBtn, act(E.playing ? "pause" : "play"));
  els.playBtn.disabled = !(D.length > 0);
  SPEEDS.forEach((r, i) => els.speedBtns[i].setAttribute("aria-pressed", String(r === E.rate)));
  els.source.value = mine.source;
  SOURCES.forEach(([id], i) => {
    els.source.options[i].disabled = (id === "guide" && !(D.guide && playable(D.guide.file, "video"))) || (id === "animatic" && !(D.animatic && playable(D.animatic.file, "video")));
  });
  els.soundBtn.setAttribute("aria-pressed", String(E.ownSound));
  els.linesBtn.setAttribute("aria-pressed", String(E.readLines));
  els.linesBtn.title = voicesHere().length ? "A recorded line is played; the others are read by a voice of this PC" : "This PC has no voice to read with: only recorded lines are heard";
  relabel(els.soundBtn, sign(E.ownSound ? "speaker" : "mute", E.ownSound ? "The versions' own sound is on" : "The versions' own sound is off"));
}

function announceFocus(mine) {
  if (!mine.D) return;
  const label = `${titleOf(`scene:${mine.D.scene.id}`)} at ${fmt.tc(Math.min(clockNow(mine.eng), mine.D.length))}`;
  if (label === mine.focusKey) return;
  mine.focusKey = label;
  mine.ctx.setFocus({ view: "cut", label, thread: `scene:${mine.D.scene.id}` });
}

// ----------------------------------------------------------------------------- sound entries
function ensureAudio(mine) {
  const E = mine.eng;
  if (!E.actx) {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (AC) {
      try {
        E.actx = new AC();
      } catch {
        E.actx = null;
      }
    }
    if (E.actx) for (const rec of [...E.audio.values(), ...[...E.lines.values()].map((x) => x.rec)]) connect(mine, rec);
  }
  if (E.actx && E.actx.state === "suspended") E.actx.resume().catch(() => {});
}

/** element -> GainNode -> speakers. A MediaElementAudioSourceNode can be made once per element: never again. */
function connect(mine, rec) {
  const E = mine.eng;
  if (!E.actx || !rec.el || rec.node) return;
  try {
    rec.node = E.actx.createMediaElementSource(rec.el);
    rec.gain = E.actx.createGain();
    rec.node.connect(rec.gain);
    rec.gain.connect(E.actx.destination);
  } catch {
    rec.gain = null; // the element still plays straight out, capped at full volume
  }
  applyGain(rec);
}

function applyGain(rec) {
  if (!rec.el) return;
  const value = rec.mute ? 0 : 10 ** (rec.gainDb / 20);
  if (rec.gain) {
    if (rec.el.volume !== 1) rec.el.volume = 1;
    rec.gain.gain.value = value;
  } else {
    rec.el.volume = clamp(value, 0, 1);
  }
}

function makeRec(mine, a) {
  const url = playable(a.file, "audio") ? a.file.url : null;
  const bytes = a.file && finite(a.file.bytes) ? Number(a.file.bytes) : null;
  const rec = {
    id: a.id, url, bytes, at: a.at, in: a.in, gainDb: a.gainDb, mute: a.mute,
    el: null, node: null, gain: null, failed: false, dur: NaN, wave: undefined, dead: false,
  };
  if (!url) return rec;
  const el = h("audio", { preload: "auto" });
  el.loop = false;
  el.addEventListener("loadedmetadata", () => {
    if (rec.dead || T !== mine) return;
    rec.dur = el.duration;
    renderRows(mine);
    if (!mine.eng.playing) sync(mine, false);
  });
  el.addEventListener("error", () => {
    if (rec.dead || T !== mine || !el.getAttribute("src")) return;
    rec.failed = true;
    renderRows(mine);
  });
  el.src = url;
  rec.el = el;
  connect(mine, rec);
  applyGain(rec);
  if (bytes !== null && bytes <= WAVE_MAX_BYTES) {
    waveFor(url, bytes).then((w) => {
      if (rec.dead || T !== mine) return;
      rec.wave = w;
      if (w && !(rec.dur > 0)) rec.dur = w.dur;
      renderRows(mine);
    });
  } else {
    rec.wave = null; // over the size limit or of unknown size: a plain block
  }
  return rec;
}

function destroyRec(rec) {
  rec.dead = true;
  if (rec.el) {
    rec.el.pause();
    rec.el.removeAttribute("src");
    rec.el.load();
  }
  try {
    if (rec.node) rec.node.disconnect();
    if (rec.gain) rec.gain.disconnect();
  } catch {
    // already gone with its context
  }
  rec.node = null;
  rec.gain = null;
}

/** Bring the sound elements in line with the answer: new entries get an element, removed ones lose theirs. */
function reconcileAudio(mine) {
  const E = mine.eng;
  const seen = new Set();
  for (const a of mine.D.audio) {
    if (seen.has(a.id)) continue;
    seen.add(a.id);
    let rec = E.audio.get(a.id);
    const url = playable(a.file, "audio") ? a.file.url : null;
    if (rec && rec.url !== url) {
      destroyRec(rec);
      rec = null;
    }
    if (!rec) {
      rec = makeRec(mine, a);
      E.audio.set(a.id, rec);
    }
    rec.in = a.in;
    rec.gainDb = a.gainDb;
    rec.mute = a.mute;
    if (mine.drag && mine.drag.id === a.id) {
      // the director is holding this block: their place stands
    } else if (mine.holds.has(a.id)) {
      rec.at = mine.holds.get(a.id);
    } else {
      rec.at = a.at;
    }
    applyGain(rec);
  }
  for (const [id, rec] of E.audio) {
    if (!seen.has(id)) {
      destroyRec(rec);
      E.audio.delete(id);
    }
  }
}

/** How long an entry runs on the scene's clock; unknown until its file's length is read. */
function recSpan(mine, rec) {
  if (rec.dur > 0) return Math.max(0, rec.dur - rec.in);
  return Math.max(2, mine.D.length - rec.at);
}

// ----------------------------------------------------------------------------- loading and applying the answer
function newState(el, ctx) {
  const mkVideo = () => {
    const v = h("video", { class: "tl-video", preload: "auto", playsInline: true, muted: true });
    v._url = null;
    v._failed = false;
    v._fixAt = 0;
    return v;
  };
  return {
    trim: { draw() {}, cursor() {}, here() {}, flush() {}, busy: () => false }, trimSig: "null", // the trimmer, once the page is built
    root: el, ctx, project: ctx.project, film: ctx.film, D: null, seq: 0, built: false, dead: false,
    lens: new Map(), source: "cut", zoom: null, selected: null, holds: new Map(), drag: null, rowsPending: false,
    focusKey: null, uploading: false, report: [], inbox: null, inboxSeq: 0, kindSeq: 0,
    els: {},
    eng: {
      playing: false, t: 0, t0: 0, p0: 0, rate: 1, raf: 0, segs: [], mediaSig: "", cur: 0,
      vids: [mkVideo(), mkVideo()], imgUrl: null, imgFailed: false, ownSound: true, actx: null, audio: new Map(),
      own: new Map(), look: null, lines: new Map(), read: new Set(), readLines: true,
      nowText: "", msg: "", msgRed: false,
    },
  };
}

async function load(mine, scene) {
  const seq = ++mine.seq;
  const raw = await api.timeline(mine.project, scene || undefined, mine.film);
  if (T !== mine || seq !== mine.seq) return; // the director has moved on: drop it
  if (raw && raw.scene === null) noScene(mine);
  else apply(mine, normalize(raw));
}

/** A film with no scene, one whose last scene was just removed included: there is nothing to cut, and the way on. */
function noScene(mine) {
  if (mine.D) resetForScene(mine);
  mine.D = null;
  mine.built = false; // the first scene builds the page
  add(clear(mine.root),
    h("div", { class: "col-p" }, emptyState("This film has no scenes yet, so there is nothing to cut."), h("p", {}, h("a", { class: "btn", href: stepHref(mine.project, mine.film, "storyboard") }, face(act("open_storyboard"))))));
  renderBar(mine);
}

function resetForScene(mine) {
  const E = mine.eng;
  E.playing = false;
  if (E.raf) cancelAnimationFrame(E.raf);
  E.raf = 0;
  E.t = 0;
  for (const v of E.vids) unload(v);
  E.cur = 0;
  E.imgUrl = null;
  E.imgFailed = false;
  for (const rec of E.audio.values()) destroyRec(rec);
  E.audio.clear();
  for (const own of E.own.values()) silence(own.el);
  E.own.clear();
  dropLines(E);
  E.look = null;
  mine.trim.draw(null);
  mine.selected = null;
  mine.holds.clear();
  if (mine.drag) mine.drag.cleanup();
  mine.drag = null;
  mine.zoom = null;
  mine.focusKey = null;
  if (mine.els.lanes) mine.els.lanes.scrollLeft = 0;
}

function apply(mine, D) {
  const sceneChanged = !mine.D || mine.D.scene.id !== D.scene.id;
  if (mine.D && sceneChanged) resetForScene(mine);
  mine.D = D;
  if (!mine.built) build(mine);
  else mine.watch.reload();
  const E = mine.eng;
  E.t = Math.min(E.t, D.length);
  if (E.playing && !(D.length > 0)) halt(mine, 0);

  const segs = buildSegments(D, mine.source, mine.lens);
  readLengths(mine);
  const sig = JSON.stringify(segs);
  if (sig !== E.mediaSig) {
    // the media changed: a file that failed before gets one more try
    for (const v of E.vids) if (v._failed) v._url = null;
    if (E.imgFailed) E.imgUrl = null;
  }
  E.segs = segs;
  E.mediaSig = sig;
  reconcileAudio(mine);
  reconcileOwn(mine);
  reconcileLines(mine);
  if (!chosen(mine)) mine.selected = null;

  renderHead(mine);
  renderCuts(mine);
  if (mine.zoom === null) fitZoom(mine);
  renderRows(mine);
  renderSound(mine);
  renderFacts(mine);
  renderBar(mine);
  renderTrim(mine);
  // playing: the next frame applies any change without a stop; paused: park everything now
  if (!E.playing) sync(mine, true);
  paint(mine);
  reflect(mine);
  if (sceneChanged) {
    announceFocus(mine);
    const open = !mine.goTo && D.shots.find((s) => s.shot === mine.ctx.place.shot); // the shot that was chosen on another page of the scene
    if (open) { select(mine, `shot:${open.id}`); seek(mine, open.start); }
  }
  if (mine.goTo && mine.goTo.sid === D.scene.id) goToMoment(mine, D.scene.id, mine.goTo.t);
}

/** Put the player at a moment of a scene of this film; another scene is opened first (apply comes back here). */
function goToMoment(mine, sid, t) {
  if (T !== mine || !mine.D) return;
  if (mine.D.scene.id !== sid) {
    mine.goTo = { sid, t };
    location.hash = hashTo(mine.project, "cut", sid);
    return;
  }
  mine.goTo = null;
  seek(mine, t);
  mine.els.monitor.scrollIntoView({ block: "nearest" });
}

async function afterWrite(mine, project) {
  if (T !== mine || mine.project !== project) return;
  try {
    await mine.ctx.refreshProject();
  } catch (e) {
    toast(errorText(e), "error");
  }
  if (T !== mine) return;
  try {
    await load(mine, mine.D ? mine.D.scene.id : undefined);
  } catch (e) {
    toast(errorText(e), "error");
  }
}

// ----------------------------------------------------------------------------- the page
function build(mine) {
  const els = mine.els;
  const E = mine.eng;
  const [va, vb] = E.vids;
  for (const v of E.vids) {
    // paused, nothing ticks: when a file's metadata or a seek lands, check the picture is still where the clock is
    const recheck = () => {
      if (T !== mine || mine.dead) return;
      if (!E.playing) {
        sync(mine, false);
        paint(mine);
      }
    };
    v.addEventListener("loadedmetadata", recheck);
    v.addEventListener("seeked", recheck);
    v.addEventListener("error", () => {
      if (T !== mine || mine.dead || !v.getAttribute("src") || !v._url) return;
      v._failed = true;
      if (!v.paused) v.pause();
      if (!E.playing) sync(mine, false);
      paint(mine); // the clock keeps running; the monitor says the file could not be played
    });
  }
  els.img = h("img", { class: "tl-still", alt: "" });
  els.img.addEventListener("error", () => {
    if (T !== mine || !els.img.getAttribute("src")) return;
    E.imgFailed = true;
    if (!E.playing) sync(mine, false);
    paint(mine);
  });
  els.img.addEventListener("load", () => { E.imgFailed = false; });
  els.msg = h("div", { class: "tl-msg", attrs: { "aria-live": "polite" } });
  els.monitor = h("div", { class: "tl-monitor" }, va, vb, els.img, els.msg);
  els.now = h("div", { class: "tl-now" });

  els.playBtn = button(act("play"), { kind: "small tl-playbtn", onClick: () => toggle(mine) });
  els.tc = h("span", { class: "tl-tc mono" });
  els.barBeat = h("span", { class: "tl-barbeat muted small" });
  els.length = h("span", { class: "faint small" });
  els.speedBtns = SPEEDS.map((r) => button(`${r}x`, { small: true, onClick: () => setRate(mine, r) }));
  els.transport = h("div", { class: "row wrap tl-transport" },
    els.playBtn,
    button(act("to_start", "To Start"), { small: true, onClick: () => seek(mine, 0) }),
    button(act("frame_back"), { small: true, onClick: () => frameStep(mine, -1) }),
    button(act("frame_forward"), { small: true, onClick: () => frameStep(mine, 1) }),
    els.tc, els.length, els.barBeat);

  els.source = h("select", { class: "select", attrs: { "aria-label": "What the picture shows" }, on: { change: () => setSource(mine, els.source.value) } }, SOURCES.map(([id, label]) => h("option", { value: id }, label)));
  els.soundBtn = button(act("mute", "Versions' Own Sound: On"), {
    small: true,
    onClick: () => {
      E.ownSound = !E.ownSound;
      sync(mine, false);
      reflect(mine);
    },
  });
  els.linesBtn = button(act("unmute", "Read the Lines"), {
    small: true,
    onClick: () => {
      E.readLines = !E.readLines;
      if (!E.readLines) stopReading();
      sync(mine, false);
      reflect(mine);
    },
  });
  els.momentBtn = button(act("ask", `Tell ${ai()} About 00:00.00`), { kind: "tl-momentbtn", small: true, onClick: () => tellMoment(mine) });
  const opts = h("div", { class: "row wrap tl-opts" },
    els.source, els.soundBtn, els.linesBtn, h("div", { class: "tl-seg", attrs: { role: "group", "aria-label": "Speed" } }, els.speedBtns), els.momentBtn);

  els.playhead = h("div", { class: "tl-playhead", attrs: { "aria-hidden": "true" } });
  els.body = h("div", { class: "tl-body" });
  els.rows = h("div", { class: "tl-rows" }, els.body, els.playhead);
  els.lanes = h("div", { class: "tl-lanes" }, els.rows);
  mine.onWheel = (e) => {
    if (!e.ctrlKey) return;
    e.preventDefault();
    zoomBy(mine, e.deltaY < 0 ? 1.25 : 0.8, e.clientX);
  };
  els.lanes.addEventListener("wheel", mine.onWheel, { passive: false });
  const zoom = h("div", { class: "row tl-zoom", title: "Space plays, left and right step a frame, shift steps a bar, Home goes to the start. With a shot chosen, I starts it and O ends it at the frame you see. Ctrl and the wheel zoom." },
    h("span", { class: "faint small" }, "Zoom"),
    h("div", { class: "tl-seg", attrs: { role: "group", "aria-label": "Zoom" } },
      button(act("zoom_out", "Out"), { small: true, onClick: () => zoomBy(mine, 1 / ZOOM_STEP) }),
      button(act("zoom_in", "In"), { small: true, onClick: () => zoomBy(mine, ZOOM_STEP) }),
      button(act("zoom_fit", "Whole Scene"), { small: true, onClick: () => { fitZoom(mine); renderRows(mine); els.lanes.scrollLeft = 0; paint(mine); } })));
  mine.trim = trimmer({
    show: (at) => {
      const s = chosen(mine);
      const x = s && mine.D.trims.get(s.id);
      pause(mine);
      E.look = at === null || !x ? null : { url: x.url, at, label: `${titleOf(`shot:${s.x.shot}`)}, ${round(at, 2)} s into its version` };
      sync(mine, true);
      paint(mine);
    },
    save: (v, k, shot) => saveTrim(mine, v, k, shot),
    whole: () => arrange(mine, { step: "whole", ...pieceOf(chosen(mine).x) }, "It plays the part that was planned."),
    playIt: () => {
      const s = chosen(mine);
      if (!s) return;
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur(); // space then pauses it
      seek(mine, s.x.start - 1.5);
      play(mine);
    },
    wave: async (x) => {
      const w = Number.isFinite(x.bytes) && x.bytes <= WAVE_MAX_BYTES ? await waveFor(x.url, x.bytes) : null;
      return w && drawWave(w, 0, w.dur, 1200);
    },
  });
  els.cuts = h("div", {});
  els.facts = h("div", { class: "tl-facts" });
  els.sound = h("div", {});
  els.editList = h("div", { class: "fm-out" }, h("p", { class: "muted" }, filmWords()));
  els.side = h("div", { class: "col-p tl-side" }, els.cuts, els.facts);
  mine.watch = cutWatch(mine.ctx, mine.film, (sid, t) => goToMoment(mine, sid, t));

  add(clear(mine.root),
    h("div", { class: "tl-view" },
      h("div", { class: "tl-top" },
        h("div", { class: "col-p tl-watch" }, h("div", { class: "tl-stage" }, els.monitor, els.now), opts),
        els.side),
      h("div", { class: "tl-low" }, h("div", { class: "row wrap tl-run" }, els.transport, zoom), mine.trim.el, els.lanes)));
  mine.built = true;
}

// ----------------------------------------------------------------------------- the facts beside the picture
/** A press beside the thing that is chosen: always there, off with the reason while it cannot act. go: where it leads, or what it does. */
function beside(name, go, off = "", title = "") {
  const b = press({ label: act(name), kind: "small", disabled: Boolean(off), title: off || title, ...(typeof go === "string" ? { href: go } : { onClick: go }) });
  b.dataset.key = `beside:${name}`;
  return b;
}
const presses = (...all) => h("div", { class: "row wrap" }, all);
const historyOf = (mine, key, name) => { const [, open] = activityItem(mine.ctx, key, name); return beside("history", open); };

/** What is chosen on the lanes: `<kind>:<id>` (audio; job: one stretch of a run; shot: the piece of the cut that shows it), or null for the scene. */
function select(mine, key) {
  mine.trim.flush();
  mine.selected = mine.selected === key ? null : key;
  const now = chosen(mine);
  if (now && now.kind === "shot") mine.ctx.chose(now.x.shot);
  mine.eng.look = null;
  renderRows(mine);
  renderFacts(mine);
  renderTrim(mine);
  const { side, facts } = mine.els; // what was pressed comes into view, also where the cut's own form fills the column
  side.scrollTop = mine.selected ? side.scrollTop + facts.getBoundingClientRect().top - side.getBoundingClientRect().top - 8 : 0;
  if (!mine.eng.playing) sync(mine, true);
  paint(mine);
}

// ----------------------------------------------------------------------------- trimming the chosen shot
/** Where in its take's file the chosen shot is at a time of the scene; null when the playhead is not on it. */
function inTake(mine, t) {
  const s = chosen(mine);
  const x = s && s.kind === "shot" && mine.D.trims.get(s.id);
  return x && t >= s.x.start - 1e-6 && t <= s.x.end + 1e-6 ? x.in + (t - s.x.start) : null;
}

function renderTrim(mine) {
  const s = chosen(mine);
  const x = s && s.kind === "shot" && mine.D.trims.get(s.id);
  const len = x ? mine.lens.get(x.url) : 0; // read once from the file (readLengths)
  const p = x && { shot: s.id, trim: x, len, fps: mine.D.fps, planned: s.x.planned };
  const sig = JSON.stringify(len > 0 ? p : null);
  if (mine.trimSig === sig) return;
  mine.trimSig = sig;
  mine.trim.draw(len > 0 ? p : null);
}

/** One save of a trim, and the picture where the hand left it. */
async function saveTrim(mine, v, k, shot) {
  const at = k === "out" ? (s) => s.end - 1 / mine.D.fps : (s) => s.start;
  const how = k === "lead" ? { lead: v.lead } : k === "tail" ? { tail: v.tail } : { from: v.in, to: v.out, lead: v.lead, tail: v.tail };
  const sound = k === "lead" || k === "tail";
  const of = mine.D.shots.find((y) => y.id === shot);
  if (!of || !await arrange(mine, { step: "trim", ...pieceOf(of), ...how }, sound ? "Its sound is trimmed." : "It is trimmed.", sound)) return false;
  if (T !== mine || mine.trim.busy()) return true;
  const s = mine.D.shots.find((y) => y.id === shot);
  if (s && !mine.eng.playing) seek(mine, at(s));
  return true;
}

/** The chosen thing as the cut has it: {kind, id, x}, or null. */
function chosen(mine) {
  if (!mine.selected || !mine.D) return null;
  const cut = mine.selected.indexOf(":");
  const [kind, id] = [mine.selected.slice(0, cut), mine.selected.slice(cut + 1)];
  const x = mine.D[{ audio: "audio", job: "jobs", shot: "shots" }[kind]].find((y) => (y.key || y.id) === id);
  return x ? { kind, id: x.id, x } : null;
}

/** A piece of the cut as the server is asked about it. One the plan's text alone has is named by its shot. */
const pieceOf = (s) => ({ shot: s.shot, ...(s.id !== s.shot ? { piece: s.id } : {}) });

/** The shot a piece shows; when the cut has it more than once, which time this is. */
function shotName(D, s) {
  const all = D.shots.filter((x) => x.shot === s.shot);
  return `${titleOf(`shot:${s.shot}`)}${all.length > 1 ? `, ${all.indexOf(s) + 1} of ${all.length} times` : ""}`;
}

const span = (x) => `${fmt.tc(x.start)} to ${fmt.tc(x.end)}`;
const sayRow = (label, words) => ({ key: label, label, node: h("div", { class: "props-say" }, words) });

function renderFacts(mine) {
  if (!mine.built || !mine.D) return;
  const D = mine.D;
  const now = chosen(mine);
  const scene = titleOf(`scene:${D.scene.id}`);
  const name = !now ? null : now.kind === "audio" ? now.x.label || "Sound" : now.kind === "shot" ? shotName(D, now.x) : now.x.take ? titleOf(`take:${now.id}/${now.x.take.n}`) : titleOf(`job:${now.id}`);
  redraw(mine.els.facts, [mine.selected, now ? [now.x, D.shots.length, D.shots.findIndex((s) => s.id === now.id), now.kind === "shot" && shotName(D, now.x)] : [D.scene, D.jobs, D.shots.length, D.byHand, D.notes, gapsOf(D, mine.source, mine.lens), D.audio.map((a) => [a.id, a.label, a.kind, a.at, a.mute])]], () => {
    const back = now ? button(act("back_to_scene"), { small: true, kind: "ghost", onClick: () => select(mine, mine.selected) }) : null;
    return [h("div", { class: "tl-facts-head" }, h("div", {}, plainHead(name || scene, !now ? `scene:${D.scene.id}` : now.kind === "audio" ? `audio:${D.scene.id}/${now.id}` : now.kind === "shot" ? `shot:${now.x.shot}` : now.x.take ? `take:${now.id}/${now.x.take.n}` : `job:${now.id}`)), back),
      !now ? sceneFacts(mine) : now.kind === "audio" ? soundFacts(mine, now.x) : now.kind === "shot" ? shotFacts(mine, now.x) : takeFacts(mine, now.x)];
  });
}

/** The scene: the versions that make its picture, the sounds under it, what is noted on it, and the film's cut. */
function sceneFacts(mine) {
  const D = mine.D;
  const takes = [...new Map(D.cut.filter((p) => p.take).map((p) => [`take:${p.job}/${p.take.n}`, `${hashTo(mine.project, "shoot", p.job)}/${enc(p.take.n)}`]))];
  const without = D.jobs.filter((j) => !j.take);
  const sounds = D.audio.map((a) => ref(`audio:${D.scene.id}/${a.id}`, () => select(mine, `audio:${a.id}`), a.ofFilm ? { words: "The film's song" } : {}));
  return [
    links([LINKS.scene.take, takes.map(([key, to]) => ref(key, to)), "no version yet"], [LINKS.scene.audio, sounds, "none yet"]),
    D.shots.length ? null : h("p", { class: "muted" }, "This scene has no shots yet. The cut starts from them."),
    without.length ? h("p", {}, `${without.length === 1 ? `${titleOf(`job:${without[0].id}`)} has` : `${without.length} takes have`} no version in the cut yet. `, without.some((j) => j.counts.waits) ? h("a", { class: "chip", href: hashTo(mine.project, "shoot", without.find((j) => j.counts.waits).id) }, "Choose one") : null) : null,
    gapsOf(D, mine.source, mine.lens).map((g) => h("p", {}, `${titleOf(`take:${g.job}/${g.n}`)} ends ${round(g.end - g.start, 1)} s before its shots do. The picture is empty from ${fmt.tc(g.start)}.`)),
    !D.byHand.moved && !D.byHand.trimmed.length ? null : h("p", {}, D.byHand.trimmed.length ? `You trimmed ${D.byHand.trimmed.length === 1 ? titleOf(`shot:${(D.shots.find((x) => x.id === D.byHand.trimmed[0]) || {}).shot}`) : `${D.byHand.trimmed.length} shots`}${D.byHand.moved ? ", and changed which shots play or their order" : ""}. ` : "You changed which shots play here, or their order. "),
    presses(beside("back_to_plan", () => arrange(mine, { step: "planned" }, "It plays as planned."), !D.shots.length ? "This scene has no shots yet." : D.byHand.moved || D.byHand.trimmed.length || D.byHand.off.length ? "" : "It plays as planned already.")),
    D.byHand.off.map((id) => h("p", {}, `${titleOf(`shot:${id}`)} is left out. `, button(act("put_back"), { small: true, onClick: () => arrange(mine, { step: "on", shot: id }, "It is back in the cut.") }))),
    h("h2", {}, "Add a sound"), mine.els.sound,
    D.notes.length ? [h("h2", {}, "Notes"), D.notes.map((n) => h("div", { class: "st-note" }, button(fmt.tc(n.t), { small: true, kind: "ghost", title: "Go to this moment", onClick: () => seek(mine, n.t) }), " ", say(n.text)))] : null,
    h("h2", {}, "The whole film"), mine.els.editList, mine.watch.el];
}

function takeFacts(mine, j) {
  const D = mine.D;
  const p = D.cut.find((x) => x.job === j.id && x.take && j.take && x.take.n === j.take.n && x.start < j.end && x.end > j.start);
  const c = j.counts;
  const to = (t) => `${hashTo(mine.project, "shoot", j.id)}/${enc(t.n)}`;
  const shown = j.take || j.newest;
  return [
    presses(beside("open_take", hashTo(mine.project, "shoot", j.id)), beside("open_version", shown ? to(shown) : null, shown ? "" : "This take has no version yet.")),
    links([LINKS.take.shot, D.shots.filter((s) => s.start < j.end && s.end > j.start).map((s) => ref(`shot:${s.shot}`, () => select(mine, `shot:${s.id}`), { words: shotName(D, s) }))], [LINKS.take.job, [ref(`job:${j.id}`, hashTo(mine.project, "shoot", j.id))]]),
    props(mine.ctx, `job:${j.id}`, [
      sayRow("In the cut", p ? span(p) : "Not yet."),
      p && p.in ? sayRow(fieldOf("audio", "in").label, `${round(p.in, 2)} s`) : null,
      sayRow("Versions", [`${c.total}${c.waits ? `, ${c.waits} ${c.waits === 1 ? "waits" : "wait"} for you` : ""} `, j.newest && !(j.take && j.take.n === j.newest.n) ? ref(`take:${j.id}/${j.newest.n}`, to(j.newest)) : null]),
    ])];
}

function shotFacts(mine, s) {
  const { shots } = mine.D;
  const i = shots.findIndex((x) => x.id === s.id);
  const move = (step, said) => () => arrange(mine, { step, ...pieceOf(s) }, said);
  const alone = "On the cut alone: the storyboard and the takes keep their order";
  const on = mine.D.jobs.filter((j) => (s.plays ? s.plays.startsWith(`${j.id}/`) : s.start < j.end && s.end > j.start));
  return [presses(
    beside("move_earlier", move("earlier", "It plays earlier."), i > 0 ? "" : "It is the first shot already.", alone),
    beside("move_later", move("later", "It plays later."), i < shots.length - 1 ? "" : "It is the last shot already.", alone),
    beside("leave_out", move("off", "It is left out of the cut. Its versions stay."), shots.length > 1 ? "" : "It is the only shot in the cut.", "Out of the cut. Its versions stay."),
    beside("again", move("again", "It plays a second time, right after."), "", "It plays a second time, right after"),
    beside("choose_take", () => chooseTake(mine, s), s.takes.some((key) => key !== s.plays) ? "" : s.takes.length ? "The only version that shows this shot plays here." : "No version shows this shot yet."),
    beside("open_storyboard", hashTo(mine.project, "storyboard", mine.D.scene.id, s.shot))),
  mine.D.trims.has(s.id) ? h("p", { class: "muted" }, "Trim it above the timeline: drag its ends, or play and press Start It Here and End It Here.") : h("p", { class: "muted" }, "Once a version of it is in use, it can be trimmed here."),
    links([LINKS.shot.scene, [ref(`scene:${mine.D.scene.id}`, hashTo(mine.project, "storyboard", mine.D.scene.id))]], [LINKS.shot.job, refList([...new Set(on.map((j) => `job:${j.id}`))], (k) => hashTo(mine.project, "shoot", k.slice(4))), "no take yet"]),
    props(mine.ctx, `shot:${s.shot}`, [sayRow("Plays", s.plays ? ref(`take:${s.plays}`, takeHref(mine, s.plays)) : "No version yet."), sayRow(fieldOf("shot", "range_s").label, span(s)), s.size ? sayRow(fieldOf("shot", "size").label, sizeWords(s.size)) : null, s.lens ? sayRow("Lens", lensWords(s.lens)) : null, s.move ? sayRow(fieldOf("shot", "move").label, s.move === "HOLD" ? "Holds still" : s.move) : null])];
}

/** "j1/2": its page on Shoot. */
const takeHref = (mine, key) => `${hashTo(mine.project, "shoot", key.slice(0, key.lastIndexOf("/")))}/${enc(key.slice(key.lastIndexOf("/") + 1))}`;

/** Any take whose file shows the shot, for this place in the cut alone. The one that plays is marked. */
function chooseTake(mine, s) {
  const m = modal({ title: `Which version plays for ${shotName(mine.D, s)}?`, body: h("div", { class: "col" }, s.takes.map((key) => h("div", { class: "row wrap tl-choice" },
    h("span", {}, ref(`take:${key}`, takeHref(mine, key))),
    key === s.plays ? h("span", { class: "muted" }, "Plays here now.") : button(act("use", "Use This Version"), { small: true, onClick: async () => { m.close(); await arrange(mine, { step: "take", ...pieceOf(s), take: key }, `${titleOf(`take:${key}`)} plays here now.`, true); } })))) });
}

/** What a sound's number takes, from low to high. */
const between = (low, high, places) => (v) => {
  const n = Number(v);
  if (!String(v).trim() || !Number.isFinite(n) || n < low || n > high) throw new Error(`A number from ${low} to ${high}.`);
  return round(n, places);
};
const gainRow = (a, more) => ({ key: "gain", of: "audio", kind: "num", value: round(a.gainDb, 2), parse: between(-60, 12, 2), ...more });

/** The form of the sound that is chosen. The film's song has one field here, and it is the film's. */
function soundForm(mine, a) {
  if (a.ofFilm) return pageForm(mine.ctx, `song:${mine.film}`, "Saved. It holds for every scene.");
  const { project } = mine;
  return pageForm(mine.ctx, `audio:${mine.D.scene.id}/${a.id}`, "Saved.", { send: ({ scene, id, ...values }) => saveSound(project, scene, id, values) });
}

/** Whether a sound of this scene has something changed and not saved in its form. */
const soundUnsaved = (mine, a) => (a.ofFilm ? songUnsaved(mine) : unsavedOf(mine.project, `audio:${mine.D.scene.id}/${a.id}`).includes(`audio:${mine.D.scene.id}/${a.id}`));
const songUnsaved = (mine) => unsavedOf(mine.project, `song:${mine.film}`).includes(`song:${mine.film}`) || heldKeys(`${mine.project}|film:${mine.film}|gain`).length > 0;

/** Why nothing is made of the film now: what plays in it is changed and not saved, each by its name, those of its other scenes too. "" with nothing. */
function unsavedWhy(mine) {
  const { D } = mine;
  const c = inUse(mine);
  if (!D || !c) return "";
  const scenes = new Set(D.scenes.map((s) => s.id));
  const sounds = unsavedOf(mine.project, "audio:").map((key) => {
    const [scene, id] = key.slice(6).split("/");
    const here = scene === D.scene.id && D.audio.find((a) => a.id === id);
    return here ? here.label || "a sound" : scene !== D.scene.id && scenes.has(scene) && known(key) ? `${titleOf(key)} in ${titleOf(`scene:${scene}`)}` : null; // one that was deleted waits for nothing
  });
  const left = [unsavedOf(mine.project, cutKey(mine, c)).includes(cutKey(mine, c)) ? c.name : null, ...sounds, D.audio.some((a) => a.ofFilm) && songUnsaved(mine) ? "the film's song" : null].filter(Boolean);
  return left.length ? `Changed and not saved: ${left.join(", ")}. Update or Cancel there first.` : "";
}

/** A form changed: what waits for it in the bar and the mark on the lanes go along. */
function formsChanged(mine) {
  if (T !== mine || !mine.built || !mine.D || mine.unsaved === unsavedWhy(mine)) return;
  renderBar(mine);
  renderRows(mine);
  renderCuts(mine);
}

/** One sound: its values are one form with its own Update and Cancel; its start is changed also by dragging it. */
function soundFacts(mine, a) {
  const scene = mine.D.scene.id;
  const x = soundForm(mine, a);
  const update = formPresses(x, "update_sound", "sound");
  if (a.ofFilm) {
    return [presses(update, beside("replace_song", () => filmSong(mine, a).attach(), "", "Another sound file takes its place under every scene. Every shot keeps its length."),
      beside("delete_sound", null, "It is the film's song, heard under every scene. Take it off on the film's Idea page."),
      beside("place_by_hand", () => ownSong(mine, a), a.file && a.file.exists ? "" : "Its file is not on this PC.", "The song is laid on this scene alone, to move or change. The other scenes keep the film's"), beside("open_idea", hashTo(mine.project, "idea"))),
    links([LINKS.audio.song, [[sign("song", "The film's song"), hashTo(mine.project, "idea")]]]),
    props(mine.ctx, `film:${mine.film}`, [gainRow(a, { body: (v) => ({ op: "film.set", fid: mine.film, song_gain: v }) })], x.F),
    h("p", { class: "muted" }, `It runs under every scene in step. This scene starts ${fmt.tc(a.in)} into it. 0 dB is as loud as the file is, minus is quieter.`)];
  }
  const line = a.fromLine && known(`line:${scene}/${a.fromLine}`) ? titleOf(`line:${scene}/${a.fromLine}`) : a.fromLine ? "A spoken line" : null;
  const key = `audio:${scene}/${a.id}`;
  const own = (r) => ({ ...r, body: (v) => ({ scene, id: a.id, [r.key]: v }) });
  return [presses(update, beside("delete_sound", () => dropSound(mine, a), "", "It is taken off the cut. The file stays."), historyOf(mine, key, a.label || "this sound")),
    links([LINKS.audio.line, [line ? ref(`line:${scene}/${a.fromLine}`, hashTo(mine.project, "script"), { words: line }) : null, a.file && a.file.url ? [sign("speaker", a.file.name || "Its file"), a.file.url] : null]]),
    a.fromLine && !a.fromCurrent ? h("p", {}, "The line's words or its voice changed since this sound was made.") : null,
    a.file && a.file.exists === false ? h("p", { class: "red" }, "Its file is not on this PC.") : null,
    props(mine.ctx, key, [
      { key: "label", kind: "text", value: a.label, parse: (v) => { if (!v) throw new Error("Give the sound a name."); return v; } },
      { key: "at", kind: "num", value: round(a.at, 3), parse: between(AT_MIN, AT_MAX, 3) },
      { key: "in", kind: "num", value: round(a.in, 3), parse: between(0, 3600, 3) },
      gainRow(a),
      { key: "mute", kind: "select", value: a.mute ? "yes" : "no", options: [["no", "No"], ["yes", "Yes"]], parse: (v) => v === "yes" },
    ].map(own), x.F),
    h("p", { class: "muted" }, "Seconds, and dB for the loudness: 0 is as the file is, minus is quieter. Drag it on the timeline to move it.")];
}

const saveSound = async (project, scene, id, values) => {
  const r = await api.audioSet(project, { scene, id, ...values });
  return { change: { n: r.n } };
};

/** One save of a sound from a press: said over the bar, with its Undo. */
async function pressSound(mine, id, values, said) {
  const res = await attempt(() => saveSound(mine.project, mine.D.scene.id, id, values));
  if (!res) return;
  afterSave(mine.ctx, res, said, { after: () => afterWrite(mine, mine.project) });
  await afterWrite(mine, mine.project);
}

async function dropSound(mine, a) {
  const ok = await attempt(() => api.audioRemove(mine.project, { scene: mine.D.scene.id, id: a.id }));
  if (!ok) return;
  if (T === mine) mine.selected = null;
  afterSave(mine.ctx, { change: { n: ok.n } }, `${a.label || "The sound"} is off the cut. The file stays.`, { after: () => afterWrite(mine, mine.project) });
  await afterWrite(mine, mine.project);
}

/** One change of what the cut plays of its shots, with its Undo. Voices and sounds keep their moment in the picture; the song stays. */
async function arrange(mine, how, said, still = false) {
  const res = await attempt(() => api.set(mine.project, { op: "scene.cut", sid: mine.D.scene.id, ...how }));
  if (!res) return false;
  if (T === mine && how.step === "off") mine.selected = null;
  afterSave(mine.ctx, res, `${said}${still || !mine.D.audio.some((a) => a.kind !== "song") ? "" : how.step === "off" ? " Sounds laid under it stay." : " The sounds under the picture keep their moment."}`, { after: () => afterWrite(mine, mine.project) });
  await afterWrite(mine, mine.project);
  return true;
}

/** The film's song laid by hand on this scene alone: the other scenes keep the film's. */
/** The film's song as Idea and the film's home hold it, for the one press on it here. */
const filmSong = (mine, a) => songBox({ ctx: () => mine.ctx, film: () => mine.film, song: () => ({ label: a.label }), on: () => T === mine, after: () => afterWrite(mine, mine.project) });

async function ownSong(mine, a) {
  const ok = await attempt(() => api.audioAdd(mine.project, { scene: mine.D.scene.id, file: a.file.path, kind: "song", label: a.label, at: a.at, in: a.in }));
  if (!ok) return;
  if (T === mine) mine.selected = null;
  note("The song is this scene's own now: move it, or change it. The other scenes keep the film's.");
  await afterWrite(mine, mine.project);
}

// ----------------------------------------------------------------------------- the cuts of the film
const inUse = (mine) => (mine.D ? mine.D.cuts.find((c) => c.inUse) : null) || null;
const cutKey = (mine, c) => `cut:${mine.film}/${c.id}`;
const cutForm = (mine, c) => pageForm(mine.ctx, cutKey(mine, c), "Saved.");
const upTo = (most, what) => (v) => { if (v.length > most) throw new Error(`${what} has at most ${most} characters.`); return v; };

/** The cut in use, which this page shows and Save Film saves. Another one is chosen from the film's and used at once; its name and its
    note are its form. */
function renderCuts(mine) {
  const { cuts } = mine.D;
  const now = inUse(mine);
  const waits = cuts.filter((c) => c !== now && unsavedOf(mine.project, cutKey(mine, c)).includes(cutKey(mine, c))).map((c) => c.id);
  redraw(mine.els.cuts, [mine.D.scene.id, cuts, waits], () => {
    if (!now) return h("p", { class: "muted" }, "This scene is in no film, so no cut of a film holds it.");
    const list = h("select", { class: "f", dataset: { key: "cut-in-use" }, attrs: { "aria-label": fieldOf("cut", "in_use").label }, on: { change: () => useCut(mine, list.value) } }, cuts.map((c) => h("option", { value: c.id }, waits.includes(c.id) ? `${c.name} (changed, not saved)` : c.name)));
    list.value = now.id;
    const row = (key, kind, value, more) => ({ key, kind, value, body: (v) => ({ op: "cut.set", fid: mine.film, id: now.id, [key]: v }), ...more });
    return [h("h2", {}, "The film's cut"), props(mine.ctx, cutKey(mine, now), [{ key: "in_use", node: list },
      row("name", "text", now.own ? now.name : "", { placeholder: now.name, parse: upTo(80, "A name") }), row("note", "area", now.note, { parse: upTo(500, "A note") })], cutForm(mine, now).F)];
  });
}

/** A new cut is a copy of the one in use, and the one in use from then on. */
function addCut(mine, now) {
  const { project } = mine;
  const name = h("input", { class: "input", type: "text", maxLength: 80, value: `${now.name.slice(0, 74)}, copy` });
  smallForm({ title: act("add_cut").words, first: name, needs: "Give the cut a name.", label: act("add_cut"), body: [
    h("p", { class: "small muted" }, `A copy of ${now.name}. It is the one in use from then on; this one stays as it is.`), field(fieldOf("cut", "name").label, name)], send: async () => {
    mine.trim.flush();
    const res = await api.set(project, { op: "cut.new", fid: mine.film, name: name.value.trim() });
    afterSave(mine.ctx, { ...res, caused: [] }, "A copy of the cut is in use now. The one before stays as it is.", { after: () => afterWrite(mine, project) });
    if (T === mine) mine.selected = null;
    await afterWrite(mine, project);
  } });
}

async function cutOp(mine, body, said) {
  mine.trim.flush();
  const res = await attempt(() => api.set(mine.project, { fid: mine.film, ...body }));
  if (!res) return void (T === mine && mine.D && (mine.els.cuts.dataset.sig = "", renderCuts(mine))); // the list says again which one is in use
  afterSave(mine.ctx, { ...res, caused: [] }, said, { after: () => afterWrite(mine, mine.project) });
  if (T === mine) mine.selected = null;
  await afterWrite(mine, mine.project);
}

const useCut = (mine, id) => cutOp(mine, { op: "cut.use", id }, `${mine.D.cuts.find((c) => c.id === id).name} is in use now.`);

// ----------------------------------------------------------------------------- the bar
/** Ask AI about the scene's cut: the form of the cut in use, what is pressed on the lanes, and what the page says of it. */
function askCut(mine) {
  const { D } = mine;
  if (!D) return mine.ctx.askAi(`film:${mine.film}`, "The cut of the film", { title: "this film's cut" });
  const now = chosen(mine);
  const c = inUse(mine);
  const stated = (label, value) => ({ key: label, label, value, saved: value, changed: false });
  const name = !now ? "Nothing" : now.kind === "audio" ? now.x.label || "A sound" : now.kind === "shot" ? shotName(D, now.x) : titleOf(now.x.take ? `take:${now.id}/${now.x.take.n}` : `job:${now.id}`);
  return mine.ctx.askAi(`timeline:${D.scene.id}`, `The cut of ${titleOf(`scene:${D.scene.id}`)}`, { title: "this scene's cut", fields: [
    ...(c ? [stated(fieldOf("cut", "in_use").label, c.name), ...cutForm(mine, c).F.fields()] : []), stated("Pressed on the lanes", name),
    ...(!now ? [] : now.kind === "audio" ? soundForm(mine, now.x).F.fields() : shownFields(mine.els.facts))] });
}

/** The bar is the cut's, whatever is chosen on the lanes: the same presses, each off with the reason while it cannot act. */
function renderBar(mine) {
  if (T !== mine) return;
  const { D } = mine;
  const c = inUse(mine);
  const f = objs((mine.ctx.data || {}).films).find((x) => x.id === mine.film) || {};
  const done = !!f.finish && f.finish.state === "passed";
  const picked = !!D && D.scenes.length > 0 && D.cut.some((p) => p.take);
  const no = !D ? "This film has no scene yet." : !c ? "This scene is in no film." : "";
  const x = c && cutForm(mine, c);
  const waits = mine.unsaved = unsavedWhy(mine);
  const off = (why, title = "") => ({ disabled: Boolean(why), title: why || title });
  const finish = async () => {
    const res = await attempt(() => api.set(mine.project, { op: "gate.finish", fid: mine.film, state: done ? "pending" : "pass" }));
    if (!res) return;
    afterSave(mine.ctx, res, done ? "The film is open again." : "The film is finished.", { after: () => mine.ctx.refreshAll() });
    await mine.ctx.refreshAll().catch(() => {});
  };
  const next = (mine.ctx.data || {}).next;
  const at = D ? D.scenes.findIndex((s) => s.id === D.scene.id) + 1 : 0;
  const state = done ? `The film is finished${f.finish.date ? `, ${fmt.date(f.finish.date)}` : ""}.` : !D ? no
    : `Scene ${at} of ${D.scenes.length}, ${round(D.length, 1)} s${picked ? "" : D.newest.some((p) => p.take) ? ". Its newest version plays; none is marked final yet" : ", no version yet"}.`;
  const making = { film: "The film is being made.", preview: "The quick preview is being made." }[mine.making] || "";
  const preview = press({ label: act("start", "Render Quick Preview"), ...off(making || no || waits, "One small video of the whole cut, 480 lines, made on this PC: a shot with no video shows its picture, and each recorded line is heard. The saved film stays as it is"), onClick: () => renderPreview(mine) });
  if (mine.making === "preview") add(preview, spinner());
  setBar({
    ask: () => askCut(mine), what: "the cut",
    state: [making ? [spinner(), ` ${making} `, button(act("stop"), { small: true, disabled: mine.stopping, title: "Ends it and leaves nothing of it. One made before stays.", onClick: () => stopFilm(mine) }), " "] : null, state, !done && next && next.act !== "finish" ? [" Next: ", h("a", { href: needHref(mine.project, mine.film, next) }, `${next.words}.`)] : null],
    others: [...(x ? formPresses(x, "update_cut") : [press({ label: act("update_cut"), key: "update", ...off(no) }, true), { label: act("cancel"), key: "cancel", ...off(no) }]),
      { label: act("add_cut"), ...off(no, "A copy of this one. This one stays as it is."), onClick: () => addCut(mine, c) },
      { label: act("add_sound"), ...off(D ? "" : no, "A song, a voice line or a sound from a file of yours"), onClick: () => { if (mine.selected) select(mine, mine.selected); mine.els.pickSound.click(); } },
      { label: act("save_film"), ...off(making || no || (picked ? "" : "No version is in the cut of this scene yet.") || waits, "Every scene with its sound as one video, made on this PC"), onClick: () => saveFilm(mine) },
      preview,
      { label: act("watch", "Play Quick Preview"), ...off(mine.preview ? "" : "No quick preview is made yet.", "The one made last"), onClick: () => playPreview(mine) },
      { label: act(done ? "reopen" : "finish"), key: "finish", ...off(done ? "" : no || waits), onClick: finish },
      { label: act("delete_cut"), ...off(no || (D.cuts.length > 1 ? "" : "It is the film's only cut."), "Its versions stay."), onClick: () => cutOp(mine, { op: "cut.remove", id: c.id }, `${c.name} is deleted. Its versions stay.`) }],
    more: [[act("note_moment"), () => addNote(mine), D ? "" : no], [act("save_edit_list"), () => saveEditList(mine), D ? waits : no], mine.watch && D ? mine.watch.item : null,
      ...(c ? [{ head: c.name }, activityItem(mine.ctx, cutKey(mine, c), c.name)] : []),
      ...(D ? [{ head: titleOf(`scene:${D.scene.id}`) }, activityItem(mine.ctx, `timeline:${D.scene.id}`, `the cut of ${titleOf(`scene:${D.scene.id}`)}`)] : [])],
  });
}

/** What is said of a file that is made, under The whole film. */
function sayMade(mine, ...x) {
  const out = mine.els.editList;
  add(clear(out), x);
  out.scrollIntoView({ block: "nearest" });
}

/** Starts the film or its quick preview (or follows one that is being made: r, how it stands) to its end: how it then stands, or null when it
    was stopped or failed, which is said. */
async function madeFile(mine, preview, r = null) {
  mine.making = preview ? "preview" : "film";
  renderBar(mine);
  try {
    r = r || await api.makeFilmFile(mine.project, mine.film, preview);
    const before = r.state === "making" ? r.made : undefined; // the one made last, which a Stop leaves
    while (r.state === "making") {
      await new Promise((go) => { setTimeout(go, 1000); });
      r = await api.filmFile(mine.project, mine.film, preview);
    }
    if (r.state === "failed") throw new Told(r.said);
    if (r.state !== "ready" || r.made === before) {
      sayMade(mine, h("p", {}, "Stopped. Nothing of it is left."));
      r = null;
    }
  } catch (e) {
    sayMade(mine, h("p", { class: "red", attrs: { role: "alert" } }, errorText(e)));
    r = null;
  }
  mine.making = "";
  if (T === mine) renderBar(mine);
  return r;
}

async function stopFilm(mine) {
  const preview = mine.making === "preview";
  mine.stopping = true;
  renderBar(mine);
  await attempt(() => api.stopFilmFile(mine.project, mine.film, preview));
  mine.stopping = false;
  renderBar(mine);
}

/** How the quick preview stands when the page opens; what is being made of this film since before is followed. */
async function findPreview(mine) {
  const r = await api.filmFile(mine.project, mine.film, true).catch(() => null);
  if (T !== mine || !r || mine.making) return;
  mine.preview = Boolean(r.file);
  if (!r.making) return void renderBar(mine);
  const small = r.making === "preview";
  const made = await madeFile(mine, small, small ? r : await api.filmFile(mine.project, mine.film).catch(() => null) || r);
  if (made && T === mine) madeAlready(mine, small, made);
}

function madeAlready(mine, preview, r) {
  if (preview) {
    mine.preview = true;
    renderBar(mine);
    return void sayMade(mine, h("p", {}, h("b", {}, "The quick preview is ready. "), `${fmt.tc(r.length_s)}. `, button(act("watch", "Play Quick Preview"), { small: true, onClick: () => playPreview(mine) })), leftOut(r));
  }
  sayMade(mine, h("p", {}, h("b", {}, "The film is made. "), `${fmt.tc(r.length_s)}. It is in the world's folder. `, h("a", { class: "btn small", href: r.file.url, target: "_blank" }, face(act("watch", "Watch It")))), leftOut(r));
}

const leftOut = (r) => (texts(r.left_out).length ? h("ul", { class: "muted" }, texts(r.left_out).map((x) => h("li", {}, say(x)))) : null);

/** The whole cut as one small video, to judge its timing by: made on this PC, and played over the page. */
async function renderPreview(mine) {
  if (mine.selected) select(mine, mine.selected);
  sayMade(mine, h("p", {}, spinner(), " Making the quick preview. You can go on working."));
  const r = await madeFile(mine, true);
  if (!r) return;
  if (T === mine) madeAlready(mine, true, r);
  else note("The quick preview is ready. Play it on the Cut page.");
}

async function playPreview(mine) {
  pause(mine);
  const r = await attempt(() => api.filmFile(mine.project, mine.film, true));
  if (T !== mine || !r) return;
  if (!r.file) return void toast("The quick preview is not there any more. Render it again.", "error");
  const film = h("video", { class: "tl-preview", controls: true, autoplay: true, src: `${r.file.url}?made=${enc(str(r.made))}` });
  modal({ title: "Quick Preview", wide: true, onClose: () => silence(film), body: h("div", { class: "col" }, film,
    h("p", { class: "muted" }, `Made ${fmt.datetime(r.made)}, ${fmt.tc(r.length_s)}.`), r.changed ? h("p", { class: "warn" }, "The cut changed since this was made.") : null, leftOut(r)) });
}

/** The whole film as one video: made on this PC, then the browser saves it, and it can be watched here. */
async function saveFilm(mine) {
  const said = (...x) => sayMade(mine, ...x);
  if (mine.selected) select(mine, mine.selected);
  said(h("p", {}, spinner(), " Making the film. You can go on working; it is saved when it is done."));
  const r = await madeFile(mine, false);
  if (r) {
    const a = h("a", { href: r.file.url, download: r.name });
    document.body.appendChild(a);
    a.click();
    a.remove();
    if (T !== mine) return void note(`${r.name} is saved.`);
    said(h("p", {}, h("b", {}, `${r.name} is saved. `), `${fmt.tc(r.length_s)}, with its sound. It is in your downloads, and in the world's folder. `, h("a", { class: "btn small", href: r.file.url, target: "_blank" }, face(act("watch", "Watch It")))),
      leftOut(r));
  }
}

/** The film's cut as an edit list: saved by the browser as a file, and what it holds and leaves out said beside the picture. */
async function saveEditList(mine) {
  const out = mine.els.editList;
  if (mine.selected) select(mine, mine.selected);
  add(clear(out), spinner());
  let r = null;
  try {
    r = await api.editList(mine.project, mine.film);
  } catch (e) {
    add(clear(out), refusalView(e));
  }
  if (!r) return void out.scrollIntoView({ block: "nearest" });
  const url = URL.createObjectURL(new Blob([r.text], { type: "text/plain" }));
  const a = h("a", { href: url, download: r.name });
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
  const list = (title, rows) => (rows.length ? [h("p", {}, title), h("ul", { class: "muted" }, rows.map((x) => h("li", {}, say(x))))] : null);
  add(clear(out),
    h("p", {}, h("b", {}, `${r.name} is saved. `), `${r.takes} ${r.takes === 1 ? "version" : "versions"} and ${r.sounds} ${r.sounds === 1 ? "sound" : "sounds"} over ${fmt.tc(r.length_s)}.`),
    list("Empty in the picture, no version in the cut:", texts(r.gaps)), list("Left out:", texts(r.left_out)));
  out.scrollIntoView({ block: "nearest" });
}

const filmWords = () => `${act("save_film").words} makes one video of every scene in order, with its versions and its sound. Render Quick Preview makes a small one to judge the timing by, with pictures where no version is yet. To go on in an editing program, use ${act("save_edit_list").words} under More instead.`;
const texts = (x) => (Array.isArray(x) ? x.map(String) : []);

function renderHead(mine) {
  const D = mine.D;
  const els = mine.els;
  els.monitor.style.aspectRatio = String(D.ratio);
  setText(els.length, `of ${fmt.tc(D.length)}`);
}

// ----------------------------------------------------------------------------- lanes
function fitZoom(mine) {
  const L = Math.max(mine.D ? mine.D.length : 0, 1);
  const w = mine.els.lanes && mine.els.lanes.clientWidth > LABEL_W + 100 ? mine.els.lanes.clientWidth - LABEL_W - 16 : 900;
  mine.zoom = clamp(w / L, ZOOM_MIN, ZOOM_MAX);
}

function zoomBy(mine, factor, clientX) {
  if (!mine.D || mine.zoom === null) return;
  const lanes = mine.els.lanes;
  const rect = lanes.getBoundingClientRect();
  let mx;
  if (clientX !== undefined) mx = clientX - rect.left;
  else {
    // the buttons zoom around the playhead when it is in view, else around the middle
    const px = LABEL_W + clockNow(mine.eng) * mine.zoom - lanes.scrollLeft;
    mx = px >= LABEL_W && px <= lanes.clientWidth ? px : (LABEL_W + lanes.clientWidth) / 2;
  }
  mx = Math.max(LABEL_W, mx);
  const at = (lanes.scrollLeft + mx - LABEL_W) / mine.zoom;
  const z = clamp(mine.zoom * factor, ZOOM_MIN, ZOOM_MAX);
  if (z === mine.zoom) return;
  mine.zoom = z;
  renderRows(mine);
  lanes.scrollLeft = Math.max(0, at * z - (mx - LABEL_W));
  paint(mine);
}

function rowsSig(mine) {
  const D = mine.D;
  const E = mine.eng;
  const recs = [...E.audio.values()].map((r) => [r.id, round(r.at, 3), r.in, r.gainDb, r.mute, r.dur > 0 ? round(r.dur, 2) : 0, r.wave ? 1 : r.wave === null ? 0 : -1, r.failed, !!r.url]);
  return JSON.stringify([
    mine.zoom, D.length, D.barS, D.structure, mine.selected, recs,
    D.shots.map((s) => [s.id, s.shot, s.start, s.end, s.size, s.lens, s.move, s.thumb && s.thumb.url, s.thumb && s.thumb.rough]),
    D.jobs.map((j) => [j.id, j.start, j.end, j.take && [j.take.n, j.take.verdict], j.newest && [j.newest.n, j.newest.verdict], j.counts]),
    D.audio.map((a) => [a.id, a.kind, a.label, a.file && a.file.name, soundUnsaved(mine, a)]),
    D.notes, gapsOf(D, mine.source, mine.lens),
    D.lines.map((x) => [x, lineHeard(mine, x), lineSpan(mine, x)]),
  ]);
}

/** Redraw the lanes when what they show changed. Never while a block is held: that would drop the drag. */
function renderRows(mine) {
  if (!mine.built || !mine.D) return;
  if (mine.drag) {
    mine.rowsPending = true;
    return;
  }
  mine.rowsPending = false;
  const sig = rowsSig(mine);
  if (mine.els.body.dataset.sig === sig) return;
  const active = document.activeElement;
  const key = active && mine.els.body.contains(active) ? active.dataset.key : null;
  mine.els.body.style.width = `${LABEL_W + Math.max(mine.D.length, 1) * mine.zoom}px`;
  patch(mine.els.body, sig, () => rowsView(mine));
  if (key) {
    const again = [...mine.els.body.querySelectorAll("[data-key]")].find((n) => n.dataset.key === key);
    if (again) again.focus({ preventScroll: true });
  }
  paint(mine);
}

function laneRow(label, track, cls) {
  return h("div", { class: `tl-row ${cls}` }, h("div", { class: "tl-label" }, label), track);
}

function rowsView(mine) {
  const D = mine.D;
  const z = mine.zoom;
  const width = Math.max(D.length, 1) * z;
  const track = (...kids) => h("div", { class: "tl-track", style: { width: `${width}px` } }, kids);
  const place = (start, end) => ({ left: `${start * z}px`, width: `${Math.max(2, (end - start) * z)}px` });
  const rows = [];

  // ruler
  const ruler = track(rulerMarks(D, z, width));
  ruler.classList.add("tl-ruler-track");
  ruler.addEventListener("pointerdown", (e) => rulerDown(mine, e, ruler));
  rows.push(laneRow(h("span", { class: "faint small" }, D.barS ? "Seconds, bars" : "Seconds"), ruler, "tl-ruler"));

  // notes
  if (D.notes.length) {
    rows.push(laneRow(h("span", {}, "Notes"), track(D.notes.map((n, i) =>
      h("button", {
        class: "tl-note", type: "button", style: { left: `${n.t * z}px` }, dataset: { key: `note:${i}` },
        attrs: { "aria-label": `Note at ${fmt.tc(n.t)}: ${n.text}` },
        on: { click: () => seek(mine, n.t) },
      }, h("span", { class: "tl-tip" },
        h("span", { class: "mono faint" }, fmt.tc(n.t)),
        n.by ? h("span", { class: "faint" }, ` · ${n.by}`) : null,
        n.date ? h("span", { class: "faint" }, ` · ${fmt.date(n.date)}`) : null,
        h("span", { class: "tl-tip-text" }, n.text))))), "tl-notes"));
  }

  // structure
  if (D.structure.length) {
    rows.push(laneRow(h("span", {}, "Structure"), track(D.structure.map((s) => {
      const text = [s.title || s.id, s.part].filter(Boolean).join(", ");
      return h("div", { class: "tl-block tl-struct", style: place(s.start, s.end), title: `${text}, ${fmt.tc(s.start)} to ${fmt.tc(s.end)}` },
        h("span", { class: "truncate" }, text));
    })), "tl-structure"));
  }

  // shots
  rows.push(laneRow(h("span", {}, "Shots"), D.shots.length
    ? track(D.shots.map((s) => {
        const w = (s.end - s.start) * z;
        const facts = [sizeWords(s.size), lensWords(s.lens)].filter(Boolean).join(", ");
        const key = `shot:${s.id}`;
        return h("button", {
          class: `tl-block tl-shot${mine.selected === key ? " selected" : ""}`, type: "button", style: place(s.start, s.end), dataset: { key: `shot:${s.id}` },
          title: `${shotName(D, s)}, ${span(s)}${s.thumb && s.thumb.rough ? ", its picture is a rough still" : ""}`,
          on: { click: () => select(mine, key) },
        },
          w >= 110 && playable(s.thumb, "image") ? h("img", { class: "tl-shot-thumb", src: s.thumb.url, alt: "", loading: "lazy", on: { error: (e) => e.currentTarget.remove() } }) : null,
          w >= 110 && playable(s.thumb, "image") && s.thumb.rough ? h("span", { class: "bs-rough" }, "rough") : null,
          h("span", { class: "tl-shot-text" },
            h("span", { class: "truncate" }, shortTitle(`shot:${s.shot}`)),
            facts ? h("span", { class: "faint truncate" }, facts) : null));
      }))
    : track(h("span", { class: "tl-lane-empty" }, "No shots yet")), "tl-shots"));

  // takes
  rows.push(laneRow(h("span", {}, "Takes"), D.jobs.length
    ? track(D.jobs.map((j) => {
        const shown = j.take || j.newest;
        const counts = [`${j.counts.total} ${j.counts.total === 1 ? "version" : "versions"}`, j.counts.waits ? `${j.counts.waits} ${j.counts.waits === 1 ? "waits" : "wait"}` : null].filter(Boolean).join(", ");
        const key = `job:${j.key}`;
        const at = shown ? `take:${j.id}/${shown.n}` : `job:${j.id}`;
        const name = shown ? titleOf(at) : "No version yet";
        return h("button", {
          class: `tl-block tl-take ${j.take ? "picked" : "none"}${mine.selected === key ? " selected" : ""}`, type: "button", style: place(j.start, j.end), dataset: { key },
          title: name,
          on: { click: () => select(mine, key) },
        },
          h("span", { class: "truncate" }, mark(at), " ", name),
          h("span", { class: "faint truncate" }, shown ? counts : titleOf(at)));
      }), gapsOf(D, mine.source, mine.lens).map((g) => h("div", { class: "tl-block tl-gap", style: place(g.start, g.end), title: `${titleOf(`take:${g.job}/${g.n}`)} ends here, ${round(g.end - g.start, 1)} s before its shots do` }, h("span", { class: "truncate" }, `${round(g.end - g.start, 1)} s short`))))
    : track(h("span", { class: "tl-lane-empty" }, "No takes yet")), "tl-takes"));

  // what is said: read only here
  rows.push(laneRow(h("span", { title: "A line is moved on the film's Bar Sheet page" }, "Lines"), D.lines.length
    ? track(D.lines.map((x) => lineChip(mine, x, place)))
    : track(h("span", { class: "tl-lane-empty" }, "Nobody speaks in what plays here")), "tl-lines"));

  // sound, song first, then voice, then sfx
  const entries = [...D.audio]
    .filter((a, i, all) => all.findIndex((b) => b.id === a.id) === i)
    .sort((a, b) => (KIND_ORDER[a.kind] ?? 3) - (KIND_ORDER[b.kind] ?? 3) || a.at - b.at || a.id.localeCompare(b.id));
  if (!entries.length) {
    rows.push(laneRow(h("span", {}, "Sound"), track(h("span", { class: "tl-lane-empty" }, "No sound on this scene yet.")), "tl-audio-row"));
  }
  for (const a of entries) {
    const rec = mine.eng.audio.get(a.id);
    if (rec) rows.push(audioRow(mine, a, rec, track, z));
  }
  return rows;
}

function rulerMarks(D, z, width) {
  const L = Math.max(D.length, 1);
  const marks = [];
  const step = [0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600].find((s) => s * z >= 64) || 600;
  const label = (s) => (step < 1 ? fmt.tc(s) : `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`);
  for (let i = 0; i * step <= L + 1e-9; i++) {
    const s = i * step;
    marks.push(h("span", { class: "tl-tick", style: { left: `${s * z}px` } }, h("span", { class: "tl-tick-label" }, label(s))));
  }
  if (D.barS) {
    const every = [1, 2, 4, 8, 16, 32, 64, 128].find((k) => k * D.barS * z >= 30) || 128;
    for (let b = 0; b * D.barS <= L + 1e-9; b += every) {
      marks.push(h("span", { class: "tl-tick bar", style: { left: `${b * D.barS * z}px` } }, h("span", { class: "tl-tick-label" }, String(b + 1))));
    }
  }
  return h("div", { class: "tl-ruler-marks", style: { width: `${width}px` } }, marks);
}

function rulerDown(mine, e, ruler) {
  if (e.button !== 0) return;
  e.preventDefault();
  const at = (ev) => (ev.clientX - ruler.getBoundingClientRect().left) / mine.zoom;
  try {
    ruler.setPointerCapture(e.pointerId);
  } catch {
    // capture is a nicety: without it the drag ends when the pointer leaves the ruler
  }
  // While the button is down the clock is held and every element parked with it (a scrub); on release playback
  // resumes from where the pointer left the playhead, the clock re-anchored at that instant.
  const resume = mine.eng.playing;
  if (resume) halt(mine, at(e));
  else seek(mine, at(e));
  let ended = false;
  const move = (ev) => { if (ev.pointerId === e.pointerId && T === mine && !ended) seek(mine, at(ev)); };
  const up = (ev) => {
    if (ev.pointerId !== e.pointerId || ended) return;
    ended = true;
    if (resume && T === mine && !mine.eng.playing && mine.D && mine.eng.t < mine.D.length - 1e-3) play(mine);
    ruler.removeEventListener("pointermove", move);
    ruler.removeEventListener("pointerup", up);
    ruler.removeEventListener("pointercancel", up);
    ruler.removeEventListener("lostpointercapture", up);
  };
  ruler.addEventListener("pointermove", move);
  ruler.addEventListener("pointerup", up);
  ruler.addEventListener("pointercancel", up);
  ruler.addEventListener("lostpointercapture", up);
}

/** How long a line lasts: its recording, once it is read, else about as long as its words take. */
function lineSpan(mine, x) {
  const at = mine.eng.lines.get(x.id);
  return x.file && at && at.rec.dur > x.in ? at.rec.dur - x.in : x.len;
}

function lineChip(mine, x, place) {
  const heard = lineHeard(mine, x);
  const why = heard === "take" ? "Said in the take" : heard === "sound" ? `Laid as a sound below${x.laid === "muted" ? ", muted" : ""}`
    : !x.file ? "Not recorded yet: a voice of this PC reads it" : mine.eng.lines.get(x.id)?.rec.failed ? "Its recording could not be played" : "Its recording plays here";
  const who = x.who || "Somebody";
  return h("button", { type: "button", class: `tl-block tl-line${x.file ? "" : " bare"}${heard ? " heard" : ""}`, style: place(x.at, x.at + lineSpan(mine, x)), dataset: { key: `line:${x.id}` },
    title: `${who}: ${x.text}\n${why}. ${x.placed ? `At ${fmt.tc(x.at)}` : "Its time is not set: this is a guess"}. A line is moved on the film's Bar Sheet page.`,
    on: { click: () => seek(mine, x.at) } }, h("span", { class: "truncate" }, h("b", {}, who), ` ${x.text}`));
}

function audioRow(mine, a, rec, track, z) {
  const span = recSpan(mine, rec);
  const widthPx = Math.max(4, span * z);
  const state = !rec.url ? "file missing" : rec.failed ? NOT_PLAYED : "";
  const block = h("div", {
    class: `tl-block tl-audio${mine.selected === `audio:${a.id}` ? " selected" : ""}${a.mute ? " muted" : ""}${rec.dur > 0 ? "" : " unknown"}`,
    style: { left: `${rec.at * z}px`, width: `${widthPx}px` },
    dataset: { key: `audio:${a.id}` },
    attrs: { tabindex: "0", role: "button", "aria-label": `${a.label || a.id}, ${a.kind}, starts at ${fmt.tc(Math.max(0, rec.at))}${rec.at < 0 ? " before the scene" : ""}. ${a.ofFilm ? "The film's song." : "Drag sideways to move it."}` },
    title: `${a.label || a.id}: starts at ${rec.at < 0 ? "-" : ""}${fmt.tc(Math.abs(rec.at))}`,
  },
    rec.wave && span > 0 ? drawWave(rec.wave, rec.in, rec.dur > 0 ? rec.dur : rec.wave.dur, widthPx) : null,
    state ? h("span", { class: "tl-audio-state red" }, state) : a.mute ? h("span", { class: "tl-audio-state" }, "muted in the cut") : null);
  if (a.ofFilm) block.addEventListener("click", () => select(mine, `audio:${a.id}`)); // it keeps step with the film: not dragged
  else block.addEventListener("pointerdown", (e) => dragDown(mine, e, a.id, block));
  block.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      e.stopPropagation();
      select(mine, `audio:${a.id}`);
    }
  });
  const muteBtn = a.ofFilm ? null : button(act(a.mute ? "unmute" : "mute"), { small: true, kind: "ghost", title: a.mute ? "It is heard in the cut again" : "It is silent in the cut", onClick: () => pressSound(mine, a.id, { mute: !a.mute }, a.mute ? "It is heard again." : "It is muted in the cut.") });
  if (muteBtn) muteBtn.dataset.key = `mute:${a.id}`;
  const label = h("div", { class: "tl-audio-label" },
    h("span", { class: "truncate", title: a.label }, a.label || a.id),
    h("span", { class: "row tl-audio-sub" }, h("span", { class: "faint small" }, a.ofFilm ? "the film's song" : { song: "song", voice: "voice", sfx: "sound" }[a.kind] || "sound"), muteBtn),
    mine.selected !== `audio:${a.id}` && soundUnsaved(mine, a) ? h("span", { class: "small muted" }, "Changed, not saved") : null);
  return laneRow(label, track(block), "tl-audio-row");
}

// ----------------------------------------------------------------------------- dragging a sound block
function snapAt(mine, at, free) {
  const b = mine.D.barS;
  const v = b && !free ? Math.round(at / b) * b : at;
  return clamp(v, AT_MIN, AT_MAX);
}

function dragDown(mine, e, id, block) {
  if (e.button !== 0 || mine.drag) return;
  const rec = mine.eng.audio.get(id);
  if (!rec) return;
  e.preventDefault();
  block.focus({ preventScroll: true });
  try {
    block.setPointerCapture(e.pointerId);
  } catch {
    // without capture a release outside the block still arrives through lostpointercapture or the document
  }
  const d = { id, pointerId: e.pointerId, x0: e.clientX, at0: rec.at, at: rec.at, moved: false, block, rec };
  mine.drag = d;
  const move = (ev) => {
    if (ev.pointerId !== d.pointerId || mine.drag !== d) return;
    const dx = ev.clientX - d.x0;
    if (!d.moved && Math.abs(dx) < 4) return;
    d.moved = true;
    d.at = snapAt(mine, d.at0 + dx / mine.zoom, ev.altKey);
    rec.at = d.at; // the sound follows the block at once
    block.style.left = `${d.at * mine.zoom}px`;
    block.title = `starts at ${d.at < 0 ? "-" : ""}${fmt.tc(Math.abs(d.at))}`;
  };
  const done = (commit) => (ev) => {
    if (ev && ev.pointerId !== undefined && ev.pointerId !== d.pointerId) return;
    endDrag(mine, d, commit);
  };
  d.cleanup = () => {
    block.removeEventListener("pointermove", move);
    block.removeEventListener("pointerup", d.onUp);
    block.removeEventListener("pointercancel", d.onCancel);
    block.removeEventListener("lostpointercapture", d.onUp);
  };
  d.onUp = done(true);
  d.onCancel = done(false);
  block.addEventListener("pointermove", move);
  block.addEventListener("pointerup", d.onUp); // with capture this arrives wherever the button is released
  block.addEventListener("pointercancel", d.onCancel);
  block.addEventListener("lostpointercapture", d.onUp);
}

async function endDrag(mine, d, commit) {
  if (mine.drag !== d) return;
  mine.drag = null;
  d.cleanup();
  try {
    if (d.block.hasPointerCapture && d.block.hasPointerCapture(d.pointerId)) d.block.releasePointerCapture(d.pointerId);
  } catch {
    // already released
  }
  const server = () => {
    const a = mine.D && mine.D.audio.find((x) => x.id === d.id);
    return a ? a.at : d.at0;
  };
  if (!d.moved) {
    select(mine, `audio:${d.id}`);
    if (mine.rowsPending) renderRows(mine);
    return;
  }
  if (!commit || Math.abs(d.at - d.at0) < 1e-6) {
    d.rec.at = mine.holds.has(d.id) ? mine.holds.get(d.id) : server();
    renderRows(mine);
    if (!mine.eng.playing) sync(mine, true);
    return;
  }
  const project = mine.project;
  const scene = mine.D.scene.id;
  const at = round(d.at, 3);
  mine.holds.set(d.id, at);
  d.rec.at = at;
  renderRows(mine);
  if (!mine.eng.playing) sync(mine, true);
  let res;
  try {
    res = await api.audioSet(project, { scene, id: d.id, at });
  } catch (e) {
    toast(errorText(e), "error");
    if (T !== mine) return;
    if (mine.holds.get(d.id) === at) mine.holds.delete(d.id);
    if (!mine.holds.has(d.id) && !(mine.drag && mine.drag.id === d.id)) d.rec.at = server(); // a failed save puts it back
    renderRows(mine);
    if (!mine.eng.playing) sync(mine, true);
    return;
  }
  afterSave(mine.ctx, { change: { n: res.n } }, `It starts at ${fmt.tc(Math.max(0, at))} now.`, { after: () => afterWrite(mine, project) });
  await afterWrite(mine, project);
  if (T !== mine) return;
  if (mine.holds.get(d.id) === at) mine.holds.delete(d.id);
  if (mine.D && !(mine.drag && mine.drag.id === d.id)) reconcileAudio(mine);
  renderRows(mine);
}

function cancelDrag(mine) {
  if (mine.drag) endDrag(mine, mine.drag, false);
}

// ----------------------------------------------------------------------------- adding sound
async function loadInbox(mine) {
  const seq = ++mine.inboxSeq;
  let d;
  try {
    d = await api.refs(mine.project);
  } catch {
    return; // the inbox list is a convenience; the drop zone still works
  }
  if (T !== mine || seq !== mine.inboxSeq || !mine.built) return;
  mine.inbox = objs(d && d.inbox).filter((f) => f.kind === "audio" && f.exists && f.path);
  renderSound(mine);
}

function renderSound(mine) {
  const box = mine.els.sound;
  if (!box.firstChild) {
    const input = h("input", {
      type: "file", multiple: true, accept: AUDIO_EXT.join(","), class: "tl-hidden", attrs: { tabindex: "-1", "aria-hidden": "true" },
      on: { change: () => { const picked = [...input.files]; input.value = ""; uploadAudio(mine, picked); } },
    });
    const drop = h("div", {
      class: "tl-drop",
      on: {
        dragenter: (e) => { e.preventDefault(); drop.classList.add("over"); },
        dragover: (e) => { e.preventDefault(); drop.classList.add("over"); },
        dragleave: () => drop.classList.remove("over"),
        drop: (e) => { e.preventDefault(); drop.classList.remove("over"); uploadAudio(mine, [...e.dataTransfer.files]); },
      },
    },
      h("span", { class: "muted" }, "Drop a song, a voice line or a sound here"),
      button(act("upload", "Choose a File"), { small: true, onClick: () => input.click() }),
      input);
    mine.els.pickSound = input;
    mine.els.report = h("div", { class: "tl-report" });
    mine.els.inboxList = h("div", {});
    add(box, drop, mine.els.report, mine.els.inboxList);
  }
  const files = mine.inbox;
  patch(mine.els.inboxList, JSON.stringify(files === null ? null : files.map((f) => [f.path, f.bytes])), () => {
    if (!files || !files.length) return null;
    return h("div", { class: "col tl-inbox" },
      h("div", { class: "faint small" }, "Already dropped in, on no scene yet"),
      files.map((f) => h("div", { class: "tl-inbox-item" },
        h("span", { class: "truncate", title: f.path }, f.name),
        f.url ? h("audio", { src: f.url, controls: true, preload: "none" }) : h("span", {}),
        button(act("add_sound"), { small: true, onClick: () => addForm(mine, f) }))));
  });
}

async function uploadAudio(mine, files) {
  if (T !== mine || !files.length) return;
  const sound = files.filter((f) => isAudioName(f.name));
  if (sound.length < files.length) toast("Only sound files (wav, mp3, flac, ogg, m4a) can be added here.", "error");
  if (!sound.length) return;
  if (mine.uploading) return toast("An upload is still running.", "info");
  const project = mine.project;
  mine.uploading = true;
  const report = mine.els.report;
  clear(report);
  const uploaded = [];
  for (const f of sound) {
    const state = h("span", { class: "small muted" }, "sending 0%");
    add(report, h("div", { class: "tl-upline" }, h("span", { class: "mono small truncate", title: f.name }, f.name), state));
    try {
      const r = await api.upload(project, f, (fraction) => { state.textContent = `sending ${Math.round(fraction * 100)}%`; });
      state.textContent = "here";
      state.className = "small green";
      if (r && r.file && r.file.path) uploaded.push(r.file);
    } catch (e) {
      state.textContent = errorText(e);
      state.className = "small red";
    }
  }
  mine.uploading = false;
  if (T !== mine) return;
  await loadInbox(mine);
  if (T !== mine) return;
  if (uploaded.length === 1) addForm(mine, uploaded[0]);
}

function addForm(mine, file) {
  if (T !== mine || !mine.D) return;
  const project = mine.project;
  const scene = mine.D.scene.id;
  const group = `tl-kind-${++mine.kindSeq}`;
  const radios = KINDS.map(([id, label]) => {
    const r = h("input", { type: "radio", name: group, value: id });
    return { id, r, node: h("label", { class: "row tl-check" }, r, h("span", {}, label)) };
  });
  const label = h("input", { class: "input", type: "text", maxLength: 120 });
  const at = h("input", { class: "input narrow", type: "number", step: "0.01", min: String(AT_MIN) });
  at.value = String(round(Math.min(clockNow(mine.eng), mine.D.length), 2));
  const problem = h("div", { class: "hint red", attrs: { role: "alert" } });
  const kind = () => (radios.find((x) => x.r.checked) || {}).id || null;
  let m = null;
  let busy = false;
  const ready = () => { if (m) m.buttons[1].disabled = !kind() || busy; };
  for (const x of radios) x.r.addEventListener("change", ready);
  const confirm = async () => {
    if (busy) return;
    problem.textContent = "";
    const k = kind();
    if (!k) return void (problem.textContent = "Choose what this sound is.");
    const rawAt = at.value.trim();
    const sec = rawAt === "" ? 0 : Number(rawAt);
    if (!Number.isFinite(sec) || sec < AT_MIN || sec > AT_MAX) return void (problem.textContent = `Starts at must be a number of seconds from ${AT_MIN}.`);
    const lab = label.value.trim();
    if (lab.length > 120) return void (problem.textContent = "The label is over 120 characters.");
    const body = { scene, file: file.path, kind: k, at: round(sec, 3) };
    if (lab) body.label = lab;
    busy = true;
    ready();
    let res;
    try {
      res = await api.audioAdd(project, body);
    } catch (e) {
      problem.textContent = errorText(e);
      busy = false;
      ready();
      return;
    }
    m.close();
    afterSave(mine.ctx, { change: { n: res.n } }, "The sound is on the cut.", { after: () => afterWrite(mine, project) });
    if (T !== mine) return;
    clear(mine.els.report); // the upload's "in the inbox" line is no longer true: the file moved to the scene's sound
    await afterWrite(mine, project);
    if (T === mine) loadInbox(mine);
  };
  m = modal({
    title: `Add ${file.name}`,
    body: [
            h("div", { class: "field" }, h("span", { class: "label" }, "What is it?"), h("div", { class: "row wrap", attrs: { role: "radiogroup", "aria-label": "Kind" } }, radios.map((x) => x.node))),
      field("Name", label, "Empty: the file's name."),
      field("Starts at (seconds into the scene)", at, "Set to where you stopped."),
      problem,
    ],
    actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("add_sound"), kind: "primary", onClick: () => confirm() }],
  });
  ready();
}

// ----------------------------------------------------------------------------- notes
async function addNote(mine) {
  if (!mine.D) return;
  const project = mine.project;
  const scene = mine.D.scene.id;
  pause(mine);
  const t = round(Math.min(clockNow(mine.eng), mine.D.length), 2);
  const text = await promptDialog({
    title: `Note at ${fmt.tc(t)}`,
    text: `On ${titleOf(`scene:${scene}`)}.`,
    label: "Note",
    multiline: true,
    required: true,
    confirmLabel: act("note_moment"),
  });
  if (typeof text !== "string") return;
  const ok = await attempt(() => api.note(project, { scope: scene, text, t }), "Note added.");
  if (ok) await afterWrite(mine, project);
}

/** The chat, its box begun with the scene and the playhead's time. */
function tellMoment(mine) {
  if (!mine.D) return;
  pause(mine);
  const t = round(Math.min(clockNow(mine.eng), mine.D.length), 2);
  const scene = mine.D.scene.id;
  mine.ctx.discuss("project", null, { mode: "do", text: `In ${titleOf(`scene:${scene}`)}, at ${fmt.tc(t)}: ` });
}

// ----------------------------------------------------------------------------- keys
function onKeyDown(e) {
  const mine = T;
  if (!mine || !mine.built || !mine.D) return;
  if (e.key === "Escape" && mine.drag) {
    e.preventDefault();
    cancelDrag(mine);
    return;
  }
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  if (isTyping(e) || overlayOpen()) return;
  switch (e.key) {
    case " ": {
      // a focused control outside the transport keeps its own space key
      const ctl = e.target && e.target.closest ? e.target.closest("button, a, [role=button], summary") : null;
      if (ctl && !mine.els.transport.contains(ctl)) return;
      if (!e.repeat) toggle(mine);
      break;
    }
    case "ArrowLeft":
      if (e.shiftKey) barStep(mine, -1);
      else frameStep(mine, -1);
      break;
    case "ArrowRight":
      if (e.shiftKey) barStep(mine, 1);
      else frameStep(mine, 1);
      break;
    case "Home":
      seek(mine, 0);
      break;
    case "i":
    case "o":
      mine.trim.here(e.key === "i" ? "in" : "out");
      break;
    default:
      return;
  }
  e.preventDefault();
}

/** A focused transport button would click on the space key's release; the key already played or paused. */
function onKeyUp(e) {
  const mine = T;
  if (!mine || !mine.built || e.key !== " " || isTyping(e) || overlayOpen()) return;
  if (e.target instanceof HTMLButtonElement && mine.els.transport.contains(e.target)) e.preventDefault();
}

/** A file dropped beside the drop zone would make the browser open it and leave the desk. */
function dragGuard(e) {
  if (e.dataTransfer && [...(e.dataTransfer.types || [])].includes("Files")) e.preventDefault();
}

// ----------------------------------------------------------------------------- mount / update / unmount
export default {
  async mount(el, ctx) {
    const mine = newState(el, ctx);
    T = mine;
    mine.unwatch = watchForms(() => formsChanged(mine));
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("keyup", onKeyUp);
    document.addEventListener("dragover", dragGuard);
    document.addEventListener("drop", dragGuard);
    el.classList.add("framed");
    add(el, h("div", { class: "muted col-p" }, spinner(), " Loading the cut..."));
    try {
      await load(mine, ctx.params[0]);
    } catch (e) {
      if (T === mine && !mine.built) add(clear(el), h("div", { class: "banner red" }, errorText(e)));
      return;
    }
    if (T === mine) loadInbox(mine);
    if (T === mine && mine.film) findPreview(mine);
  },

  async update(ctx) {
    const mine = T;
    if (!mine) return;
    mine.ctx = ctx;
    if (ctx.project !== mine.project) return; // a project change remounts the view
    const want = ctx.params[0] || (mine.D ? mine.D.scene.id : undefined);
    try {
      await load(mine, want);
    } catch (e) {
      if (T !== mine) return;
      if (!mine.built) add(clear(mine.root), h("div", { class: "banner red" }, errorText(e)));
      else throw e;
      return;
    }
    if (T === mine) loadInbox(mine);
  },

  unmount() {
    const mine = T;
    if (mine && mine.trim) mine.trim.flush(); // key presses not saved yet
    T = null;
    document.removeEventListener("keydown", onKeyDown);
    document.removeEventListener("keyup", onKeyUp);
    document.removeEventListener("dragover", dragGuard);
    document.removeEventListener("drop", dragGuard);
    if (!mine) return;
    mine.unwatch();
    mine.root.classList.remove("framed");
    mine.dead = true;
    if (mine.drag) {
      mine.drag.cleanup();
      mine.drag = null;
    }
    const E = mine.eng;
    E.playing = false;
    if (E.raf) cancelAnimationFrame(E.raf);
    E.raf = 0;
    for (const v of E.vids) unload(v);
    for (const rec of E.audio.values()) destroyRec(rec);
    E.audio.clear();
    for (const own of E.own.values()) silence(own.el);
    E.own.clear();
    dropLines(E);
    if (E.actx) {
      E.actx.close().catch(() => {});
      E.actx = null;
    }
    if (mine.els.lanes && mine.onWheel) mine.els.lanes.removeEventListener("wheel", mine.onWheel);
  },
};
