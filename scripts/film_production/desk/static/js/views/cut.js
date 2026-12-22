// barsheet: the Cut step (#/p/<world>/f/<film>/cut[/<scene>]): one scene of the film at a time, and the film's finish.
// The scene's cut as it stands, played in the page from the takes, the guide and the animatic, with the scene's sound
// laid under it, and the film's cut as an edit list to save. Nothing is rendered here, and nothing is written except the
// director's own sound, note and add clicks.
//
// The engine: one clock drives everything. While playing, t = t0 + (performance.now() - p0) / 1000 * rate, read in
// requestAnimationFrame; no media element ever moves the clock. The picture is a list of segments built from the chosen
// source. Two <video> elements take turns: the shown one is nudged to the clock only when it is off by more than
// DRIFT_S, the other loads and parks on the next segment so the cut is a swap. Each sound entry is an <audio> element
// routed through its own GainNode in one AudioContext, made on the first Play (a user gesture).

import { api } from "../api.js";
import { stepHref } from "../nav.js";
import { runOp, refusalView } from "../form.js";
import { h, add, clear, fmt, button, section, field, emptyState, spinner, toast, attempt, modal, confirmDialog, promptDialog, errorText, isTyping, discussButton } from "../ui.js";
import { activityButton } from "../activity.js";
import { cutWatch } from "../cutwatch.js";

const DEFAULT_FPS = 24;
const SPEEDS = [0.5, 1];
const DRIFT_S = 0.15; // playing: an element is corrected only past this
const PARK_S = 0.02; // paused: an element is put back when it is further than this from its place
const FIX_GAP_MS = 400; // playing: at most one correction per element in this time, so a slow file cannot thrash
const END_PAD_S = 0.03; // a target this close to a file's end counts as past it
const LABEL_W = 176; // the lane label column, px (the CSS uses the same figure)
const ZOOM_MIN = 2; // px per second
const ZOOM_MAX = 600;
const ZOOM_STEP = 1.5;
const WAVE_MAX_BYTES = 60 * 1024 * 1024;
const WAVE_PPS = 100; // waveform peaks per second of sound
const WAVE_MAX_PX = 8000;
const AT_MIN = -600;
const AT_MAX = 36000;
const AUDIO_EXT = [".wav", ".mp3", ".flac", ".ogg", ".m4a"];
const KIND_ORDER = { song: 0, voice: 1, sfx: 2 };
const KINDS = [["song", "Song"], ["voice", "Voice line"], ["sfx", "Sound effect"]];
const SOURCES = [["cut", "The cut"], ["newest", "Newest takes"], ["guide", "The guide"], ["animatic", "The animatic"]];
const NOT_PLAYED = "this file could not be played";
const NOTHING = "nothing for this span";

const WAVES = new Map(); // "<url>|<bytes>" -> Promise<{dur, pps, peaks} | null>; decoded once per file, kept across visits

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

function verdictClass(v) {
  const s = str(v).toLowerCase();
  if (s.startsWith("approv")) return "approved";
  if (s.startsWith("reject")) return "rejected";
  if (s === "" || s === "pending") return "pending";
  return "none";
}

function verdictWords(v) {
  const c = verdictClass(v);
  if (c === "pending") return "waiting on you";
  return c === "none" ? str(v) : c;
}

function versionWord(v) {
  const s = str(v);
  if (!s) return "";
  return /^v/i.test(s) ? s : `v${s}`;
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
      return sp && { id: str(s.id), short: str(s.short) || str(s.id), size: str(s.size), lens: s.lens, move: str(s.move), thumb: s.thumb && typeof s.thumb === "object" ? s.thumb : null, ...sp };
    }).filter(Boolean).sort(byStart),
    guide: versionOf(d.guide),
    animatic: versionOf(d.animatic),
    jobs: objs(d.jobs).map((j) => {
      const sp = spanOf(j);
      const c = j.counts && typeof j.counts === "object" ? j.counts : {};
      return sp && {
        id: str(j.id), ...sp, take: takeOf(j.take), newest: takeOf(j.newest),
        counts: { total: num(c.total), pending: num(c.pending), approved: num(c.approved), rejected: num(c.rejected) },
      };
    }).filter(Boolean).sort(byStart),
    audio: objs(d.audio).map((a) => ({
      id: str(a.id), kind: str(a.kind), label: str(a.label), at: num(a.at_s), in: Math.max(0, num(a.in_s)),
      gainDb: num(a.gain_db), mute: a.mute === true, file: a.file && typeof a.file === "object" ? a.file : null,
      fromLine: a.made_from && typeof a.made_from === "object" ? str(a.made_from.line) : "",
      fromCurrent: a.made_from && typeof a.made_from === "object" ? a.made_from.current !== false : true,
    })).filter((a) => a.id),
    notes: objs(d.notes).map((n) => ({ t: num(n.t, NaN), text: str(n.text), by: str(n.by), date: n.date })).filter((n) => Number.isFinite(n.t)),
  };
}

// ----------------------------------------------------------------------------- segments
/**
 * The picture for the chosen source as a sorted list covering [0, length] with no gaps and no overlaps:
 * {start, end, kind: "video" | "still" | "none", url, mediaAt, label}. A take's media time 0 sits at its job's start;
 * the guide and the animatic run on scene time. An earlier job wins an overlap.
 */
function buildSegments(D, mode) {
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
        push({ start: a, end: b, kind: "still", url: sh.thumb.url, mediaAt: 0, label: `a still of ${sh.short}` });
        c = b;
      }
      if (c < e) none(c, e);
    } else {
      none(s, e);
    }
  };

  let c = 0;
  if (fromTakes) {
    for (const j of D.jobs) {
      const take = mode === "cut" ? j.take : j.newest;
      if (!take || !playable(take.file, "video")) continue;
      const s = Math.max(j.start, c);
      const e = Math.min(j.end, L);
      if (e - s <= 1e-3) continue;
      fill(c, s);
      push({ start: s, end: e, kind: "video", url: take.file.url, mediaAt: s - j.start, label: `take ${str(take.n) || "?"} of ${j.id}, ${verdictWords(take.verdict)}` });
      c = e;
    }
  }
  fill(c, L);

  // join neighbours that are one continuous piece of the same file
  const merged = [];
  for (const seg of out) {
    const last = merged[merged.length - 1];
    if (last && last.kind === seg.kind && last.url === seg.url && last.label === seg.label && Math.abs(last.end - seg.start) < 1e-6 &&
        (seg.kind !== "video" || Math.abs((last.mediaAt - last.start) - (seg.mediaAt - seg.start)) < 1e-6)) {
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
  const seg = segmentAt(E.segs, t, L);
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
    if (v.muted !== !E.ownSound) v.muted = !E.ownSound;
    setRateOn(v, E.rate);
    const target = seg.mediaAt + (t - seg.start);
    if (v._failed) {
      if (!v.paused) v.pause();
      msg = NOT_PLAYED;
      red = true;
    } else {
      drive(v, target, playing, force);
      if (Number.isFinite(v.duration) && v.duration > 0 && target >= v.duration - END_PAD_S) nowText += ", past its end";
    }
    shown = v;
    // park the other element on the next piece of video so the cut is a swap
    const next = nextVideoAfter(E.segs, seg);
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
      msg = NOTHING;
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
  E.segs = buildSegments(mine.D, mode);
  E.mediaSig = JSON.stringify(E.segs);
  sync(mine, true);
  paint(mine);
  reflect(mine);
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
  setText(els.noteBtn, `Note at ${fmt.tc(t)}`);
  setText(els.now, E.nowText || NOTHING);
  setText(els.msg, E.msg || "");
  els.msg.classList.toggle("red", !!E.msgRed);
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
  setText(els.playBtn, E.playing ? "Pause" : "Play");
  els.playBtn.disabled = !(D.length > 0);
  SPEEDS.forEach((r, i) => els.speedBtns[i].setAttribute("aria-pressed", String(r === E.rate)));
  SOURCES.forEach(([id], i) => {
    const b = els.sourceBtns[i];
    b.setAttribute("aria-pressed", String(id === mine.source));
    b.disabled = (id === "guide" && !(D.guide && playable(D.guide.file, "video"))) || (id === "animatic" && !(D.animatic && playable(D.animatic.file, "video")));
  });
  els.soundBtn.setAttribute("aria-pressed", String(E.ownSound));
  setText(els.soundBtn, E.ownSound ? "Takes' own sound: on" : "Takes' own sound: off");
}

function announceFocus(mine) {
  if (!mine.D) return;
  const label = `the timeline of ${mine.D.scene.id} at ${fmt.tc(Math.min(clockNow(mine.eng), mine.D.length))}`;
  if (label === mine.focusKey) return;
  mine.focusKey = label;
  mine.ctx.setFocus({ view: "cut", label });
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
    if (E.actx) for (const rec of E.audio.values()) connect(mine, rec);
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
  const value = rec.mute || rec.sessionMute ? 0 : 10 ** (rec.gainDb / 20);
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
    id: a.id, url, bytes, at: a.at, in: a.in, gainDb: a.gainDb, mute: a.mute, sessionMute: false,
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

function waveFor(url, bytes) {
  const key = `${url}|${bytes}`;
  if (!WAVES.has(key)) WAVES.set(key, decodeWave(url).catch(() => null));
  return WAVES.get(key);
}

async function decodeWave(url) {
  const OAC = window.OfflineAudioContext || window.webkitOfflineAudioContext;
  if (!OAC) return null;
  const res = await fetch(url, { credentials: "same-origin" });
  if (!res.ok) return null;
  const data = await res.arrayBuffer();
  const ac = new OAC(1, 1, 44100);
  const buf = await ac.decodeAudioData(data);
  const n = Math.max(1, Math.ceil(buf.duration * WAVE_PPS));
  const peaks = new Float32Array(n);
  const per = buf.sampleRate / WAVE_PPS;
  for (let ch = 0; ch < Math.min(buf.numberOfChannels, 2); ch++) {
    const s = buf.getChannelData(ch);
    for (let i = 0; i < s.length; i++) {
      const k = Math.min(n - 1, Math.floor(i / per));
      const v = s[i] < 0 ? -s[i] : s[i];
      if (v > peaks[k]) peaks[k] = v;
    }
  }
  return { dur: buf.duration, pps: WAVE_PPS, peaks };
}

function waveCanvas(rec, widthPx) {
  const w = rec.wave;
  const cw = Math.max(1, Math.min(Math.round(widthPx), WAVE_MAX_PX));
  const ch = 40;
  const c = h("canvas", { class: "tl-wave", width: cw, height: ch });
  const g = c.getContext("2d");
  const dur = rec.dur > 0 ? rec.dur : w.dur;
  const span = dur - rec.in;
  if (!g || !(span > 0)) return c;
  g.fillStyle = "#8a9099";
  for (let x = 0; x < cw; x++) {
    const a = Math.floor((rec.in + (x / cw) * span) * w.pps);
    const b = Math.max(a + 1, Math.floor((rec.in + ((x + 1) / cw) * span) * w.pps));
    let m = 0;
    for (let i = a; i < b && i < w.peaks.length; i++) if (w.peaks[i] > m) m = w.peaks[i];
    const y = Math.min(1, m) * (ch / 2);
    g.fillRect(x, ch / 2 - y, 1, Math.max(1, y * 2));
  }
  return c;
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
    root: el, ctx, project: ctx.project, film: ctx.film, D: null, seq: 0, built: false, dead: false,
    source: "cut", zoom: null, selected: null, insp: null, holds: new Map(), drag: null, rowsPending: false,
    focusKey: null, uploading: false, report: [], inbox: null, inboxSeq: 0, kindSeq: 0,
    els: {},
    eng: {
      playing: false, t: 0, t0: 0, p0: 0, rate: 1, raf: 0, segs: [], mediaSig: "", cur: 0,
      vids: [mkVideo(), mkVideo()], imgUrl: null, imgFailed: false, ownSound: true, actx: null, audio: new Map(),
      nowText: "", msg: "", msgRed: false,
    },
  };
}

async function load(mine, scene) {
  const seq = ++mine.seq;
  const raw = await api.timeline(mine.project, scene || undefined, mine.film);
  if (T !== mine || seq !== mine.seq) return; // the director has moved on: drop it
  apply(mine, normalize(raw));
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
  mine.selected = null;
  mine.insp = null;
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

  const segs = buildSegments(D, mine.source);
  const sig = JSON.stringify(segs);
  if (sig !== E.mediaSig) {
    // the media changed: a file that failed before gets one more try
    for (const v of E.vids) if (v._failed) v._url = null;
    if (E.imgFailed) E.imgUrl = null;
  }
  E.segs = segs;
  E.mediaSig = sig;
  reconcileAudio(mine);
  if (mine.selected && !D.audio.some((a) => a.id === mine.selected)) mine.selected = null;

  renderHead(mine);
  if (mine.zoom === null) fitZoom(mine);
  renderRows(mine);
  renderInspector(mine);
  renderSound(mine);
  renderFinish(mine);
  // playing: the next frame applies any change without a stop; paused: park everything now
  if (!E.playing) sync(mine, true);
  paint(mine);
  reflect(mine);
  if (sceneChanged) announceFocus(mine);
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

  els.playBtn = button("Play", { kind: "primary small tl-playbtn", onClick: () => toggle(mine) });
  els.tc = h("span", { class: "tl-tc mono" });
  els.barBeat = h("span", { class: "tl-barbeat muted small" });
  els.length = h("span", { class: "faint small" });
  els.speedBtns = SPEEDS.map((r) => button(`${r}x`, { small: true, onClick: () => setRate(mine, r) }));
  els.transport = h("div", { class: "row wrap tl-transport" },
    els.playBtn,
    button("To start", { small: true, onClick: () => seek(mine, 0) }),
    button("Frame back", { small: true, onClick: () => frameStep(mine, -1) }),
    button("Frame forward", { small: true, onClick: () => frameStep(mine, 1) }),
    h("div", { class: "tl-seg", attrs: { role: "group", "aria-label": "Speed" } }, els.speedBtns),
    els.tc, els.length, els.barBeat);

  els.sourceBtns = SOURCES.map(([id, label]) => button(label, { small: true, onClick: () => setSource(mine, id) }));
  els.soundBtn = button("Takes' own sound: on", {
    small: true,
    onClick: () => {
      E.ownSound = !E.ownSound;
      const v = E.vids[E.cur];
      v.muted = !E.ownSound;
      reflect(mine);
    },
  });
  els.noteBtn = button("Note at 00:00.00", { kind: "tl-notebtn", small: true, onClick: () => addNote(mine) });
  const momentBtn = button("Discuss this moment", { small: true, onClick: () => discussMoment(mine) });
  const opts = h("div", { class: "row wrap tl-opts" },
    h("span", { class: "faint small" }, "Picture"),
    h("div", { class: "tl-seg", attrs: { role: "group", "aria-label": "Picture source" } }, els.sourceBtns),
    els.soundBtn,
    els.noteBtn,
    momentBtn,
    h("span", { class: "spacer" }));

  els.head = h("div", { class: "tl-headbox" });
  els.banner = h("div", {});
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
  // the zoom sits on the options row and the key hint under the lanes, so the first lanes fit on one screen
  add(opts,
    h("span", { class: "faint small" }, "Zoom"),
    h("div", { class: "tl-seg", attrs: { role: "group", "aria-label": "Zoom" } },
      button("Out", { small: true, onClick: () => zoomBy(mine, 1 / ZOOM_STEP) }),
      button("In", { small: true, onClick: () => zoomBy(mine, ZOOM_STEP) }),
      button("Whole scene", { small: true, onClick: () => { fitZoom(mine); renderRows(mine); els.lanes.scrollLeft = 0; paint(mine); } })));
  const hint = h("div", { class: "faint small" }, "Space plays, left and right step a frame, shift steps a bar, Home goes to the start. Ctrl and the wheel zoom the lanes.");
  els.insp = h("div", { class: "tl-inspbox" });
  els.sound = h("div", {});
  els.editList = editListSection(mine);
  mine.watch = cutWatch(mine.ctx, mine.film, (sid, t) => goToMoment(mine, sid, t));
  els.finish = h("div", {});

  add(clear(mine.root),
    h("div", { class: "tl-view" },
      els.head,
      els.banner,
      h("div", { class: "tl-stage" }, els.monitor, els.now),
      els.transport,
      opts,
      els.lanes,
      hint,
      els.insp,
      els.sound,
      mine.watch.el,
      els.editList,
      els.finish));
  mine.built = true;
}

/** The film's cut as an edit list: read, said what it holds and leaves out, then saved by the browser as a file. */
function editListSection(mine) {
  const out = h("div", { class: "fm-out" });
  const list = (title, rows) => (rows.length ? [h("div", { class: "small amber" }, title), h("ul", { class: "small" }, rows.map((x) => h("li", {}, x)))] : null);
  const make = button("Make the edit list", {
    small: true,
    onClick: async () => {
      make.disabled = true;
      add(clear(out), spinner());
      let r = null;
      try {
        r = await api.editList(mine.project, mine.film);
      } catch (e) {
        add(clear(out), refusalView(e));
      }
      make.disabled = false;
      if (!r) return;
      const save = button(`Save ${r.name}`, {
        kind: "primary small",
        onClick: () => {
          const url = URL.createObjectURL(new Blob([r.text], { type: "text/plain" }));
          const a = h("a", { href: url, download: r.name });
          document.body.appendChild(a);
          a.click();
          a.remove();
          setTimeout(() => URL.revokeObjectURL(url), 2000);
        },
      });
      add(clear(out),
        h("p", {}, `${r.takes} approved ${r.takes === 1 ? "take" : "takes"} and ${r.sounds} laid ${r.sounds === 1 ? "sound" : "sounds"} over ${fmt.tc(r.length_s)}.`),
        list("Empty in the picture, no approved take:", texts(r.gaps)),
        list("Left out:", texts(r.left_out)),
        h("div", { class: "row" }, save));
    },
  });
  return section("Edit list of this film", { actions: [make] },
    h("p", { class: "small muted" }, "Every scene in order, with its approved takes and its laid sound, as a text file an editing program opens (CMX 3600, .edl). It points at the files where they are now; nothing is rendered or copied."),
    out);
}

const texts = (x) => (Array.isArray(x) ? x.map(String) : []);

/**
 * The film's finish: the per-film gate as the project read gives it (finish {state, date, evidence}, finish_file),
 * and its form (gate.finish). Pass and fail take an evidence file of this project, chosen from the inbox or uploaded
 * now; pending clears the gate. It is the director's act: the server refuses it while a conversation turn runs, and
 * its sentence shows under the form.
 */
function renderFinish(mine) {
  const d = mine.ctx.data || {};
  const f = (Array.isArray(d.films) ? d.films : []).find((x) => x.id === mine.film) || null;
  const g = f && f.finish && typeof f.finish === "object" ? f.finish : null;
  const file = f && f.finish_file && typeof f.finish_file === "object" ? f.finish_file : null;
  patch(mine.els.finish, JSON.stringify([g, file, f && f.title]), () => section("Finish of this film", {},
    g && g.state
      ? h("dl", { class: "kv" },
          h("dt", {}, "State"), h("dd", {}, g.state),
          g.date ? [h("dt", {}, "Date"), h("dd", {}, fmt.date(g.date))] : null,
          g.evidence ? [h("dt", {}, "Evidence"), h("dd", {}, file && file.exists && file.url
            ? h("a", { class: "mono", href: file.url, target: "_blank", rel: "noopener" }, file.name || str(g.evidence))
            : h("span", { class: "mono" }, `${str(g.evidence)}${file && !file.exists ? " (missing)" : ""}`))] : null)
      : h("p", { class: "muted" }, `The finish gate of ${f ? f.title || f.id : "this film"} is not passed yet.`),
    f ? finishForm(mine, g) : null));
}

function finishForm(mine, g) {
  const project = mine.project;
  const fid = mine.film;
  const state = h("select", { class: "select", attrs: { "aria-label": "Finish state" } },
    [["pass", "pass"], ["fail", "fail"], ["pending", "pending (clears it)"]].map(([v, label]) => h("option", { value: v }, label)));
  // the ledger says passed / failed / pending; the op takes pass / fail / pending
  state.value = { passed: "pass", failed: "fail", pending: "pending" }[g && g.state] || "pass";
  const fileSel = h("select", { class: "select", attrs: { "aria-label": "Evidence file" } });
  const picker = h("input", { type: "file", class: "tl-hidden", attrs: { tabindex: "-1", "aria-hidden": "true" } });
  const upState = h("span", { class: "small muted" });
  const upload = button("Upload a file", { small: true, onClick: () => picker.click() });
  const out = h("div", { class: "fm-out" });
  let inbox = [];
  const fill = (keep) => {
    clear(fileSel).appendChild(h("option", { value: "" }, inbox.length ? "Choose a file..." : "No file in the inbox yet"));
    if (g && g.evidence && !inbox.some((x) => x.path === g.evidence)) fileSel.appendChild(h("option", { value: g.evidence }, `${g.evidence} (the evidence now)`));
    for (const x of inbox) fileSel.appendChild(h("option", { value: x.path }, x.name || x.path));
    fileSel.value = keep || (g && g.evidence) || "";
  };
  fill();
  api.refs(project).then((r) => {
    inbox = objs(r && r.inbox).filter((x) => x.exists && x.path && x.kind !== "folder");
    if (T === mine) fill(fileSel.value);
  }, () => {});
  picker.addEventListener("change", async () => {
    const pickedFile = picker.files && picker.files[0];
    picker.value = "";
    if (!pickedFile) return;
    try {
      const r = await api.upload(project, pickedFile, (x) => { upState.textContent = `sending ${Math.round(x * 100)}%`; });
      upState.textContent = "in the inbox";
      if (r && r.file && r.file.path) {
        inbox = [...inbox.filter((x) => x.path !== r.file.path), r.file];
        fill(r.file.path);
      }
    } catch (e) {
      upState.textContent = errorText(e);
    }
  });
  const evidenceRow = h("div", { class: "field" }, h("label", {}, "Evidence (a file of this world)"), h("div", { class: "row wrap" }, fileSel, upload, upState, picker));
  const sync = () => { evidenceRow.hidden = state.value === "pending"; };
  state.addEventListener("change", sync);
  sync();
  let busy = false;
  const save = button("Record the finish", {
    kind: "primary small",
    onClick: async () => {
      if (busy) return;
      const body = { op: "gate.finish", fid, state: state.value };
      if (state.value !== "pending") {
        if (!fileSel.value) return void add(clear(out), h("div", { class: "hint red", attrs: { role: "alert" } }, "Pass and fail need an evidence file."));
        body.evidence = fileSel.value;
      }
      busy = true;
      save.disabled = true;
      const res = await runOp(project, body, { host: out });
      busy = false;
      save.disabled = false;
      if (res && T === mine) {
        toast(`The finish of ${fid} is ${state.value}.`, "ok");
        await mine.ctx.refreshAll().catch(() => {}); // the view's update brings the new ctx and redraws the finish
      }
    },
  });
  return h("div", { class: "col tl-finish-form" },
    h("div", { class: "field" }, h("label", {}, "Finish state"), state),
    evidenceRow,
    h("div", { class: "row" }, save),
    out);
}

function renderHead(mine) {
  const D = mine.D;
  const els = mine.els;
  els.monitor.style.aspectRatio = String(D.ratio);
  els.monitor.style.width = `min(100%, calc(42vh * ${D.ratio.toFixed(4)}))`;
  setText(els.length, `of ${fmt.tc(D.length)}`);
  patch(els.head, JSON.stringify([D.scene, D.scenes, D.planned]), () => {
    const picker = D.scenes.length > 1
      ? h("select", {
          class: "select tl-scenepick", attrs: { "aria-label": "Scene" },
          on: { change: (e) => mine.ctx.navigate(hashTo(mine.project, "cut", e.target.value)) },
        }, D.scenes.map((s) => h("option", { value: s.id, selected: s.id === D.scene.id }, s.name ? `${s.id} · ${s.name}` : s.id)))
      : null;
    return h("div", { class: "row wrap tl-head" },
      h("h2", { class: "tl-title" }, D.scene.name || D.scene.id || "Scene"),
      D.scene.name ? h("span", { class: "faint mono" }, D.scene.id) : null,
      h("span", { class: "muted small" }, D.planned === null ? "no length yet" : `planned ${fmt.tc(D.planned)}`),
      h("span", { class: "spacer" }),
      activityButton(mine.ctx, `timeline:${D.scene.id}`, `the timeline of ${D.scene.id}`),
      discussButton(mine.ctx, `timeline:${D.scene.id}`, `the timeline of ${D.scene.id}`),
      picker);
  });
  patch(els.banner, JSON.stringify([D.shots.length > 0, D.length > 0]), () => {
    if (!D.shots.length) return emptyState("This scene has no plan yet: the timeline starts from the plan's shots.");
    return null;
  });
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
  const recs = [...E.audio.values()].map((r) => [r.id, round(r.at, 3), r.in, r.gainDb, r.mute, r.sessionMute, r.dur > 0 ? round(r.dur, 2) : 0, r.wave ? 1 : r.wave === null ? 0 : -1, r.failed, !!r.url]);
  return JSON.stringify([
    mine.zoom, D.length, D.barS, D.structure, mine.selected, recs,
    D.shots.map((s) => [s.id, s.short, s.start, s.end, s.size, s.lens, s.move, s.thumb && s.thumb.url]),
    D.jobs.map((j) => [j.id, j.start, j.end, j.take && [j.take.n, j.take.verdict], j.newest && [j.newest.n, j.newest.verdict], j.counts]),
    D.audio.map((a) => [a.id, a.kind, a.label, a.file && a.file.name]),
    D.notes,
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
      const text = [[s.id, s.title].filter(Boolean).join(" "), s.part].filter(Boolean).join(" · ");
      return h("div", { class: "tl-block tl-struct", style: place(s.start, s.end), title: `${text}, ${fmt.tc(s.start)} to ${fmt.tc(s.end)}` },
        h("span", { class: "truncate" }, text));
    })), "tl-structure"));
  }

  // shots
  rows.push(laneRow(h("span", {}, "Shots"), D.shots.length
    ? track(D.shots.map((s) => {
        const w = (s.end - s.start) * z;
        const facts = [s.size, lensWords(s.lens)].filter(Boolean).join(" · ");
        const hash = hashTo(mine.project, "storyboard", D.scene.id, s.id);
        return h("button", {
          class: "tl-block tl-shot", type: "button", style: place(s.start, s.end), dataset: { key: `shot:${s.id}` },
          title: [s.short, facts, s.move, `${fmt.tc(s.start)} to ${fmt.tc(s.end)}`].filter(Boolean).join(" · "),
          on: { click: () => mine.ctx.navigate(hash) },
        },
          w >= 110 && playable(s.thumb, "image") ? h("img", { class: "tl-shot-thumb", src: s.thumb.url, alt: "", loading: "lazy", on: { error: (e) => e.currentTarget.remove() } }) : null,
          h("span", { class: "tl-shot-text" },
            h("span", { class: "mono truncate" }, s.short),
            facts ? h("span", { class: "faint truncate" }, facts) : null));
      }))
    : track(h("span", { class: "tl-lane-empty" }, "no plan shots")), "tl-shots"));

  // takes
  rows.push(laneRow(h("span", {}, "Takes"), D.jobs.length
    ? track(D.jobs.map((j) => {
        const state = j.take ? "approved" : j.counts.pending > 0 ? "pending" : "none";
        const shown = j.take || j.newest;
        const counts = [`${j.counts.total} ${j.counts.total === 1 ? "take" : "takes"}`, j.counts.pending ? `${j.counts.pending} waiting` : null].filter(Boolean).join(", ");
        const hash = hashTo(mine.project, "shots", j.id);
        return h("button", {
          class: `tl-block tl-take ${state}`, type: "button", style: place(j.start, j.end), dataset: { key: `job:${j.id}` },
          title: `${j.id}: ${shown ? `take ${str(shown.n) || "?"}, ${verdictWords(shown.verdict)}; ` : ""}${counts}`,
          on: { click: () => mine.ctx.navigate(hash) },
        },
          h("span", { class: "mono truncate" }, j.id),
          h("span", { class: "faint truncate" }, [shown ? `take ${str(shown.n) || "?"}` : "no take", counts].join(" · ")));
      }))
    : track(h("span", { class: "tl-lane-empty" }, "no jobs yet")), "tl-takes"));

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

function audioRow(mine, a, rec, track, z) {
  const span = recSpan(mine, rec);
  const widthPx = Math.max(4, span * z);
  const state = !rec.url ? "file missing" : rec.failed ? NOT_PLAYED : "";
  const block = h("div", {
    class: `tl-block tl-audio${mine.selected === a.id ? " selected" : ""}${a.mute ? " muted" : ""}${rec.dur > 0 ? "" : " unknown"}`,
    style: { left: `${rec.at * z}px`, width: `${widthPx}px` },
    dataset: { key: `audio:${a.id}` },
    attrs: { tabindex: "0", role: "button", "aria-label": `${a.label || a.id}, ${a.kind}, starts at ${fmt.tc(Math.max(0, rec.at))}${rec.at < 0 ? " before the scene" : ""}. Drag sideways to move it.` },
    title: `${a.label || a.id}: starts at ${rec.at < 0 ? "-" : ""}${fmt.tc(Math.abs(rec.at))}`,
  },
    rec.wave && span > 0 ? waveCanvas(rec, widthPx) : null,
    state ? h("span", { class: "tl-audio-state red" }, state) : a.mute ? h("span", { class: "tl-audio-state" }, "muted in the cut") : null);
  block.addEventListener("pointerdown", (e) => dragDown(mine, e, a.id, block));
  block.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      e.stopPropagation();
      select(mine, a.id);
    }
  });
  const muteBtn = button(rec.sessionMute ? "Unmute" : "Mute", {
    small: true,
    kind: "ghost",
    title: "For this session only; the cut is not changed",
    onClick: () => {
      rec.sessionMute = !rec.sessionMute;
      applyGain(rec);
      renderRows(mine);
    },
  });
  muteBtn.setAttribute("aria-pressed", String(rec.sessionMute));
  muteBtn.dataset.key = `mute:${a.id}`;
  const label = h("div", { class: "tl-audio-label" },
    h("span", { class: "truncate", title: a.label }, a.label || a.id),
    h("span", { class: "row tl-audio-sub" }, h("span", { class: "faint small" }, a.kind || "sound"), muteBtn));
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
    select(mine, d.id);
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
  renderInspector(mine);
  if (!mine.eng.playing) sync(mine, true);
  try {
    await api.audioSet(project, { scene, id: d.id, at });
  } catch (e) {
    toast(errorText(e), "error");
    if (T !== mine) return;
    if (mine.holds.get(d.id) === at) mine.holds.delete(d.id);
    if (!mine.holds.has(d.id) && !(mine.drag && mine.drag.id === d.id)) d.rec.at = server(); // a failed save puts it back
    renderRows(mine);
    renderInspector(mine);
    if (!mine.eng.playing) sync(mine, true);
    return;
  }
  await afterWrite(mine, project);
  if (T !== mine) return;
  if (mine.holds.get(d.id) === at) mine.holds.delete(d.id);
  if (mine.D && !(mine.drag && mine.drag.id === d.id)) reconcileAudio(mine);
  renderRows(mine);
}

function cancelDrag(mine) {
  if (mine.drag) endDrag(mine, mine.drag, false);
}

// ----------------------------------------------------------------------------- the inspector
function select(mine, id) {
  mine.selected = mine.selected === id ? null : id;
  renderRows(mine);
  renderInspector(mine);
}

function renderInspector(mine) {
  const box = mine.els.insp;
  const a = mine.selected && mine.D ? mine.D.audio.find((x) => x.id === mine.selected) : null;
  if (!a) {
    mine.insp = null;
    clear(box);
    return;
  }
  const values = { label: a.label, at: round(a.at, 3), in: round(a.in, 3), gain: round(a.gainDb, 2), mute: a.mute };
  const from = `${a.fromLine}:${a.fromCurrent}`;
  if (mine.insp && mine.insp.id === a.id && mine.insp.from === from) {
    // keep what the director is typing; refresh only the inputs they have not touched
    const I = mine.insp;
    for (const k of ["label", "at", "in", "gain"]) {
      if (I.inputs[k].value === String(I.server[k])) I.inputs[k].value = String(values[k]);
      I.inputs[k].defaultValue = String(values[k]);
    }
    if (I.inputs.mute.checked === I.server.mute) I.inputs.mute.checked = values.mute;
    I.server = values;
    setText(I.title, a.label || a.id);
    return;
  }
  const project = mine.project;
  const scene = mine.D.scene.id;
  const id = a.id;
  const inputs = {
    label: h("input", { class: "input", type: "text", maxLength: 120, attrs: { "aria-label": "Label" } }),
    at: h("input", { class: "input narrow", type: "number", step: "0.01", min: String(AT_MIN), attrs: { "aria-label": "Starts at, seconds" } }),
    in: h("input", { class: "input narrow", type: "number", step: "0.01", min: "0", max: "3600", attrs: { "aria-label": "Skip at the head, seconds" } }),
    gain: h("input", { class: "input narrow", type: "number", step: "0.5", min: "-60", max: "12", attrs: { "aria-label": "Gain, dB" } }),
    mute: h("input", { type: "checkbox", attrs: { "aria-label": "Muted in the cut" } }),
  };
  // defaultValue is what is saved: a box that differs from it holds something unsaved (keys.js)
  for (const k of ["label", "at", "in", "gain"]) inputs[k].value = inputs[k].defaultValue = String(values[k]);
  inputs.mute.checked = values.mute;

  const save = async (key, btn) => {
    let value;
    if (key === "label") {
      value = inputs.label.value.trim();
      if (!value) return toast("Give the sound a label.", "error");
      if (value.length > 120) return toast("The label is over 120 characters.", "error");
    } else if (key === "mute") {
      value = inputs.mute.checked;
    } else {
      const raw = inputs[key].value.trim();
      value = Number(raw);
      if (!raw || !Number.isFinite(value)) return toast("Enter a number.", "error");
      if (key === "at" && (value < AT_MIN || value > AT_MAX)) return toast(`Starts at must be between ${AT_MIN} and ${AT_MAX} seconds.`, "error");
      if (key === "in" && (value < 0 || value > 3600)) return toast("Skip at the head must be between 0 and 3600 seconds.", "error");
      if (key === "gain" && (value < -60 || value > 12)) return toast("Gain must be between -60 and 12 dB.", "error");
      value = round(value, 3);
    }
    const sent = inputs[key].value;
    btn.disabled = true;
    const ok = await attempt(() => api.audioSet(project, { scene, id, [key]: value }), "Saved.");
    btn.disabled = false;
    if (ok && key !== "mute") { // as the page shows it saved ("2.50" is 2.5), unless it was typed over meanwhile
      const saved = String(key === "gain" ? round(value, 2) : value);
      inputs[key].defaultValue = saved;
      if (inputs[key].value === sent) inputs[key].value = saved;
    }
    if (ok) await afterWrite(mine, project);
  };
  const saveBtn = (key) => {
    const b = button("Save", { small: true });
    b.addEventListener("click", () => save(key, b));
    return b;
  };
  const line = (label, control, key, hint) => h("div", { class: "tl-insp-line" }, field(label, h("div", { class: "row" }, control, saveBtn(key)), hint));
  const title = h("span", { class: "tl-insp-title truncate" }, a.label || a.id);
  const removeBtn = button("Remove from the timeline", {
    kind: "danger small",
    onClick: async () => {
      const yes = await confirmDialog({
        title: "Remove from the timeline",
        text: `Remove "${a.label || a.id}" from this scene's timeline? The file stays on disk.`,
        confirmLabel: "Remove",
        kind: "danger",
      });
      if (yes !== true) return;
      removeBtn.disabled = true;
      const ok = await attempt(() => api.audioRemove(project, { scene, id }), "Removed from the timeline.");
      removeBtn.disabled = false;
      if (!ok) return;
      if (T === mine && mine.selected === id) mine.selected = null;
      await afterWrite(mine, project);
    },
  });
  const f = a.file;
  mine.insp = { id, inputs, server: values, title, from };
  add(clear(box),
    h("div", { class: "card tl-insp" },
      h("div", { class: "row wrap" },
        title,
        h("span", { class: "faint small" }, a.kind || "sound"),
        a.fromLine ? h("span", { class: "small muted" }, `made from line ${a.fromLine}`) : null,
        a.fromLine && !a.fromCurrent ? h("span", { class: "pill stale", title: "The line's text or voice changed since this sound was made, or the line is gone" }, "out of date") : null,
        f && f.name ? h("span", { class: "faint small truncate", title: f.path || "" }, `${f.name}${f.bytes ? `, ${fmt.bytes(f.bytes)}` : ""}${f.exists === false ? " (not on disk)" : ""}`) : null,
        h("span", { class: "spacer" }),
        activityButton(mine.ctx, `audio:${scene}/${id}`, `the sound ${a.label || id}`),
        discussButton(mine.ctx, `audio:${scene}/${id}`, `the sound ${a.label || id}`),
        button("Close", { kind: "ghost small", onClick: () => select(mine, id) })),
      h("div", { class: "tl-insp-grid" },
        line("Label", inputs.label, "label"),
        line("Starts at (seconds on the scene's clock)", inputs.at, "at", "Negative starts before the scene."),
        line("Skip at the head (seconds)", inputs.in, "in"),
        line("Gain (dB)", inputs.gain, "gain"),
        line("Muted in the cut", h("label", { class: "row tl-check" }, inputs.mute, h("span", { class: "small" }, "muted")), "mute")),
      h("div", { class: "row" }, removeBtn)));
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
  if (T !== mine || seq !== mine.inboxSeq) return;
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
      button("Choose a sound file", { onClick: () => input.click() }),
      input);
    mine.els.report = h("div", { class: "tl-report" });
    mine.els.inboxList = h("div", {});
    add(box, section("Add sound", {}, drop, mine.els.report, mine.els.inboxList));
  }
  const files = mine.inbox;
  patch(mine.els.inboxList, JSON.stringify(files === null ? null : files.map((f) => [f.path, f.bytes])), () => {
    if (files === null) return h("div", { class: "faint small" }, spinner(), " Reading the inbox...");
    if (!files.length) return h("p", { class: "faint small" }, "No sound in the inbox.");
    return h("div", { class: "col tl-inbox" },
      h("div", { class: "faint small" }, "Sound already in the inbox"),
      files.map((f) => h("div", { class: "tl-inbox-item" },
        h("span", { class: "truncate", title: f.path }, f.name),
        h("span", { class: "faint small nowrap" }, fmt.bytes(f.bytes)),
        f.url ? h("audio", { src: f.url, controls: true, preload: "none" }) : h("span", {}),
        button("Add to the timeline", { small: true, onClick: () => addForm(mine, f) }))));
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
      state.textContent = "in the inbox";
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
    try {
      await api.audioAdd(project, body);
    } catch (e) {
      problem.textContent = errorText(e);
      busy = false;
      ready();
      return;
    }
    m.close();
    toast("Added to the timeline.", "ok");
    if (T !== mine) return;
    clear(mine.els.report); // the upload's "in the inbox" line is no longer true: the file moved to the scene's sound
    await afterWrite(mine, project);
    if (T === mine) loadInbox(mine);
  };
  m = modal({
    title: `Add ${file.name}`,
    body: [
      h("div", { class: "small muted" }, [file.kind, fmt.bytes(file.bytes)].filter(Boolean).join(" · ")),
      h("div", { class: "field" }, h("span", { class: "label" }, "What is it?"), h("div", { class: "row wrap", attrs: { role: "radiogroup", "aria-label": "Kind" } }, radios.map((x) => x.node))),
      field("Label", label, "Empty: the file's name."),
      field("Starts at (seconds on the scene's clock)", at, "Set to where the playhead is."),
      problem,
    ],
    actions: [{ label: "Cancel", kind: "ghost" }, { label: "Add to the timeline", kind: "primary", onClick: () => confirm() }],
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
    text: `On ${scene}, at ${fmt.tc(t)} on the scene's clock.`,
    label: "Note",
    multiline: true,
    required: true,
    confirmLabel: "Add note",
  });
  if (typeof text !== "string") return;
  const ok = await attempt(() => api.note(project, { scope: scene, text, t }), "Note added.");
  if (ok) await afterWrite(mine, project);
}

/** The scene's timeline thread, the box prefilled with the playhead's time. */
function discussMoment(mine) {
  if (!mine.D) return;
  pause(mine);
  const t = round(Math.min(clockNow(mine.eng), mine.D.length), 2);
  const scene = mine.D.scene.id;
  mine.ctx.discuss(`timeline:${scene}`, `the timeline of ${scene}`, { text: `At ${fmt.tc(t)}: ` });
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
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("keyup", onKeyUp);
    document.addEventListener("dragover", dragGuard);
    document.addEventListener("drop", dragGuard);
    add(el, h("div", { class: "muted" }, spinner(), " Loading the cut..."));
    try {
      await load(mine, ctx.params[0]);
    } catch (e) {
      if (T === mine && !mine.built) add(clear(el), h("div", { class: "banner red" }, errorText(e)));
      return;
    }
    if (T === mine) loadInbox(mine);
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
    T = null;
    document.removeEventListener("keydown", onKeyDown);
    document.removeEventListener("keyup", onKeyUp);
    document.removeEventListener("dragover", dragGuard);
    document.removeEventListener("drop", dragGuard);
    if (!mine) return;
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
    if (E.actx) {
      E.actx.close().catch(() => {});
      E.actx = null;
    }
    if (mine.els.lanes && mine.onWheel) mine.els.lanes.removeEventListener("wheel", mine.onWheel);
  },
};
