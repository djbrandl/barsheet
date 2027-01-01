// barsheet: the Cut step's player: the segments of the picture, the one clock, the two videos that take turns, the transport and
// the sounds (views/cut.js says how it works).

import { ai } from "./models.js";
import { h, fmt } from "./ui.js";
import { act, sign, relabel } from "./icons.js";
import { titleOf } from "./names.js";
import { waveFor } from "./wave.js";
import { voicesHere, readLine, stopReading } from "./speech.js";
import { SPEEDS, MOMENT_S, DRIFT_S, PARK_S, FIX_GAP_MS, END_PAD_S, LABEL_W, WAVE_MAX_BYTES, SOURCES, NOT_PLAYED, NOTHING, SHORT_S, finite, clamp, round, playable, unpicked, versionWord, levelAt, swellAt } from "./cutdata.js";
import { T } from "./views/cut.js";
import { inTake, renderTrim, renderFacts } from "./cutfacts.js";
import { renderRows } from "./cutlanes.js";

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
export const gapsOf = (D, mode, lens) => (mode === "cut" || mode === "newest" ? takesLaid(D, mode, lens).filter((p) => p.end - p.last > SHORT_S).map((p) => ({ job: p.job, n: p.take.n, start: p.last, end: p.end })) : []);

export function buildSegments(D, mode, lens) {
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

export function clockNow(E) {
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
  v.volume = 1; // a slider may have turned down the version before it
  v.src = url;
  try {
    v.currentTime = Math.max(0, at); // before metadata this is the start position; loadedmetadata re-parks it anyway
  } catch {
    // some engines refuse a seek before metadata; the next sync places it
  }
}

export function unload(v) {
  if (!v.paused) v.pause();
  v._url = null;
  v._failed = false;
  v.removeAttribute("src");
  v.load();
}

/** Put the picture and every sound where the clock says. `force` corrects past the playing threshold at once. */
export function sync(mine, force) {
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
    const [a, b] = recHeard(mine, rec);
    const started = t >= rec.at;
    const target = started ? t - rec.at + rec.in : rec.in;
    setLevel(rec, levelAt(rec, a, b, t));
    drive(rec.el, target, playing && started && t < b, force);
  }
  for (const own of E.own.values()) {
    const end = own.el.duration > 0 ? Math.min(own.end, own.start + own.el.duration - own.in) : own.end;
    const on = mine.source === "cut" && t >= own.start && t < end;
    setLevel(own, E.ownSound ? levelAt(own, own.start, end, t) * swellAt(own, t) : 0);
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

/** What says a line already where the picture is taken from now: "take", "muted" (a take whose own sound is muted on the cut: the line is silent with it), "sound",
    or "" when the lane of lines says it. */
export function lineHeard(mine, x) {
  // the parts of the versions that are heard, a version's own sound set apart from its picture too: one says the line when its part holds that moment
  const parts = mine.eng.segs.filter((s) => s.take && !s.apart).map((s) => [s.take, s.mediaAt, s.end - s.start, false]);
  if (mine.source === "cut") for (const y of mine.D.heard) parts.push([y.take, y.in, y.end - y.start, y.mute]);
  const by = parts.filter(([take, from, s]) => x.saidBy.some((y) => take === y.take && y.at >= from - MOMENT_S && y.at < from + s - MOMENT_S));
  if (by.length) return by.every(([, , , mute]) => mute) ? "muted" : "take";
  return x.laid ? "sound" : "";
}

/** No voice of this PC reads now, and every line that begins from here on is still to be read. */
function hushLines(E) {
  if (E.read.size) stopReading();
  E.read.clear();
}

const AS_IT_IS = { gainDb: 0, mute: false, trimEnd: 0, fadeIn: 0, fadeOut: 0 };

/** An element for each line that has a recording, on the same clock as the laid sounds. */
export function reconcileLines(mine) {
  const E = mine.eng;
  const want = new Map(mine.D.lines.map((x) => [x.id, x]));
  for (const [id, { rec }] of E.lines) if (!want.has(id)) { destroyRec(rec); E.lines.delete(id); }
  for (const [id, x] of want) {
    const was = E.lines.get(id);
    const same = was && was.rec.url === (x.file ? x.file.url : null);
    if (was && !same) destroyRec(was.rec);
    const rec = same ? was.rec : makeRec(mine, { id, file: x.file && { ...x.file, bytes: null }, at: x.at, in: x.in, ...AS_IT_IS, gainDb: x.gainDb });
    if (rec.gainDb !== x.gainDb) { rec.gainDb = x.gainDb; applyGain(rec); }
    E.lines.set(id, { x, rec });
  }
}

export function dropLines(E) {
  hushLines(E);
  for (const { rec } of E.lines.values()) destroyRec(rec);
  E.lines.clear();
}

/** One sound element for each stretch of a take's own sound that does not simply go with its picture. */
export function reconcileOwn(mine) {
  const E = mine.eng;
  const want = new Map(mine.D.heard.filter((x) => !x.mute && playable(x.file, "video")).map((x) => [JSON.stringify([x.file.url, x.start, x.end, x.in]), x]));
  for (const [key, own] of E.own) if (!want.has(key)) { destroyRec(own); E.own.delete(key); }
  for (const [key, x] of want) {
    if (!E.own.has(key)) {
      const el = h("audio", { preload: "auto" });
      el.src = x.file.url;
      E.own.set(key, { el, node: null, gain: null });
    }
    const own = Object.assign(E.own.get(key), x);
    connect(mine, own);
    applyGain(own);
  }
}

export function silence(el) {
  el.pause();
  el.removeAttribute("src");
  el.load();
}

export function play(mine) {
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
export function halt(mine, at) {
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

export const pause = (mine) => { if (mine.eng.playing) halt(mine); };
/** Move the playhead. Playing: the clock re-anchors there and plays on. Paused: everything parks there. */
export function seek(mine, x) {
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
export const toggle = (mine) => (mine.eng.playing ? pause(mine) : play(mine));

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

export function frameStep(mine, dir) {
  const fps = mine.D.fps;
  const t = clockNow(mine.eng);
  seek(mine, (Math.round(t * fps) + dir) / fps);
}

export function barStep(mine, dir) {
  const t = clockNow(mine.eng);
  const b = mine.D.barS;
  if (!b) return seek(mine, t + dir);
  const k = dir > 0 ? Math.floor(t / b + 1e-6) + 1 : Math.ceil(t / b - 1e-6) - 1;
  return seek(mine, k * b);
}

export function setRate(mine, r) {
  const E = mine.eng;
  if (E.playing) {
    E.t0 = clockNow(E);
    E.p0 = performance.now();
  }
  E.rate = r;
  sync(mine, true);
  reflect(mine);
}

export function setSource(mine, mode) {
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
  renderFacts(mine); // what says a line, and so which volume it has, goes with the source
  paint(mine);
  reflect(mine);
}

/** How long each take's file is, read once from the file: where one ends early, the gap is laid. */
export function readLengths(mine) {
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

export const setText = (el, text) => { if (el.textContent !== text) el.textContent = text; };

/** Everything that moves with the clock. Cheap: text is written only when it changes. */
export function paint(mine) {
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
export function reflect(mine) {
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

export function announceFocus(mine) {
  if (!mine.D) return;
  const label = `${titleOf(`scene:${mine.D.scene.id}`)} at ${fmt.tc(Math.min(clockNow(mine.eng), mine.D.length))}`;
  if (label === mine.focusKey) return;
  mine.focusKey = label;
  mine.ctx.setFocus({ view: "cut", label, thread: `scene:${mine.D.scene.id}` });
}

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
    if (E.actx) for (const rec of [...E.audio.values(), ...E.own.values(), ...[...E.lines.values()].map((x) => x.rec)]) connect(mine, rec);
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

/** As loud as it is set, times how much of it comes through now (levelAt). */
function setLevel(rec, level) {
  if (rec.level === level) return;
  rec.level = level;
  applyGain(rec, true);
}

/** softly: on the way there within a few ms, so that a fade that is moved on with each picture makes no steps. */
function applyGain(rec, softly = false) {
  if (!rec.el) return;
  const value = rec.mute ? 0 : 10 ** (rec.gainDb / 20) * (rec.level ?? 1);
  if (rec.gain) {
    if (rec.el.volume !== 1) rec.el.volume = 1;
    if (softly) rec.gain.gain.setTargetAtTime(value, rec.gain.context.currentTime, 0.008);
    else rec.gain.gain.value = value;
  } else {
    rec.el.volume = clamp(value, 0, 1);
  }
}

/** While its slider is dragged: a sound of the cut (audio: its id), a line (line: its id) or a take's own (take: "job/n") at so many dB, before that is saved. A take that is heard
    with its picture is an element of the page, which goes no louder than its file until it is saved. */
export function hearAt(mine, { audio = null, take = null, line = null }, db) {
  const E = mine.eng;
  const rec = (audio && E.audio.get(audio)) || (line && (E.lines.get(line) || {}).rec);
  if (line) for (const own of E.own.values()) for (const s of own.swells || []) if (s.line === line) s.db = db;
  if (rec) { rec.gainDb = db; applyGain(rec, true); }
  if (!take) return;
  for (const own of E.own.values()) if (own.take === take) { own.gainDb = db; applyGain(own, true); }
  const urls = new Set(mine.D.cut.filter((p) => p.take && `${p.job}/${p.take.n}` === take && p.take.file).map((p) => p.take.file.url));
  for (const v of E.vids) if (urls.has(v._url)) v.volume = clamp(10 ** (db / 20), 0, 1);
}
/** Once it is saved, or was not: the picture's elements are as their files are again, for their sound now comes as it was set. */
export const heardAgain = (mine) => { for (const v of mine.eng.vids) v.volume = 1; };

const soundOf = (a) => ({ gainDb: a.gainDb, mute: a.mute, trimEnd: a.trimEnd, fadeIn: a.fadeIn, fadeOut: a.fadeOut, run: a.run || null });

function makeRec(mine, a) {
  const url = playable(a.file, "audio") ? a.file.url : null;
  const bytes = a.file && finite(a.file.bytes) ? Number(a.file.bytes) : null;
  const rec = {
    id: a.id, url, bytes, at: a.at, in: a.in, ...soundOf(a),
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

export function destroyRec(rec) {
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
export function reconcileAudio(mine) {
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
    if (mine.drag && mine.drag.id === a.id) {
      // the director is holding this block: what is under their hand stands
      applyGain(rec);
      continue;
    }
    rec.in = a.in;
    Object.assign(rec, soundOf(a));
    if (mine.holds.has(a.id)) {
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
export function recSpan(mine, rec) {
  if (rec.dur > 0) return Math.max(0, rec.dur - rec.in - rec.trimEnd);
  return Math.max(2, mine.D.length - rec.at);
}

/** [from, to] on the scene's clock: where an entry is heard, as the saved film has it. The film's song runs on over the scenes beside this one. */
export function recHeard(mine, rec) {
  const ends = rec.dur > 0 ? rec.at + rec.dur - rec.in - rec.trimEnd : Infinity;
  return rec.run ? [rec.run[0], Math.min(rec.run[1], ends)] : [Math.max(0, rec.at), Math.min(mine.D.length, ends)];
}
