// Film Desk: the film as one strip. Scenes left to right in order, each as wide as its planned length; inside a scene
// its current jobs on their shots' range, and the time no job covers as the scene itself. Each stretch shows the
// furthest picture made for it (a take, the blockout guide, the pre-vis, the stills, a plate, else the words) and one
// state line. Colour only where it needs someone: a filled amber lamp waits on the director, a hollow ring is worth a
// look, cyan is running, red is refused or failed.
// The big strip sits under Film's statement; the slim strip (frames and lamps only) under the top bar elsewhere.

import { api } from "./api.js";
import { h, add, clear, missingText } from "./ui.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const num = (x) => (typeof x === "number" && Number.isFinite(x) ? x : null);

const MIN_SCENE_PX = 168; // a scene with no length yet
const MIN_STRETCH_PX = 72; // narrower than this and the strip scrolls sideways
const NARROW_PX = 96; // below this a stretch shows its frames and its lamp, and its words only as a label on focus
const SCENE_RUNGS = ["beats", "plan", "stills", "previs", "blockout", "refs"];
const RUNG_WORDS = { beats: "beats", plan: "plan", stills: "stills", previs: "pre-vis", blockout: "blockout", refs: "references" };

// ----------------------------------------------------------------------------- data
const cache = { project: null, rev: null, film: null, pending: null };

/**
 * Everything the strip and Film read, for the project answer `d`: {d, editor, model, takes, run, aff}. Read again
 * when the ledger's rev moves; `fresh` reads again anyway (a run may have started without a ledger write).
 */
export async function loadFilm(project, d, { fresh = false } = {}) {
  if (!fresh && cache.project === project && cache.rev === d.rev && cache.film) return cache.film;
  if (!fresh && cache.pending && cache.project === project && cache.rev === d.rev) return cache.pending;
  cache.project = project;
  cache.rev = d.rev;
  const p = Promise.all([
    api.editor(project).catch(() => null),
    api.model(project).catch(() => null),
    api.takes(project).catch(() => null),
    api.run(project).catch(() => null),
    api.affected(project).catch(() => null),
  ]).then(([editor, model, takes, run, aff]) => {
    const film = { d, editor, model, takes, run, aff };
    if (cache.project === project && cache.rev === d.rev) {
      cache.film = film;
      cache.pending = null;
    }
    return film;
  });
  cache.pending = p;
  cache.film = null;
  return p;
}

/** The last film read for this project, whatever its rev (for a first paint), or null. */
export function lastFilm(project) {
  return cache.project === project ? cache.film : null;
}

// ----------------------------------------------------------------------------- words
/** "s00_throw_v006" in scene s00 -> "throw"; an id without the scene prefix stays as it is. */
export function jobName(id, sid) {
  const pre = new RegExp(`^${sid.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}[_-]`);
  if (!pre.test(id)) return id; // an id that does not carry its scene is not words: shown as it is
  const words = id.replace(pre, "").replace(/[_-]v\d+$/i, "").replace(/_/g, " ");
  // sentence case: "gate hall" -> "Gate hall"
  return words ? words[0].toUpperCase() + words.slice(1) : id;
}

/** The format's bar, when it has a tempo and a metre: {bar_s, bpm, meter}, else null (the ruler counts seconds). */
export function barOf(format) {
  const f = format || {};
  const bar = num(f.bar_s);
  return bar && bar > 0 && num(f.bpm) && f.meter ? { bar_s: bar, bpm: f.bpm, meter: f.meter } : null;
}

const round1 = (x) => Math.round(x * 10) / 10;

/** [a, b] seconds as the director reads it: "bars 22 to 32", or "0 to 10 s". */
export function rangeWords(a, b, bar) {
  if (bar) return `bars ${Math.round(a / bar.bar_s)} to ${Math.round(b / bar.bar_s)}`;
  return `${round1(a)} to ${round1(b)} s`;
}

/** The short range for a caption: "22-32" in bars, "0-10 s" in seconds. */
function rangeShort(a, b, bar) {
  if (bar) return `${Math.round(a / bar.bar_s)}\u2013${Math.round(b / bar.bar_s)}`;
  return `${round1(a)}\u2013${round1(b)} s`;
}

// ----------------------------------------------------------------------------- the film as stretches
function waitingFor(d) {
  const byJob = new Map();
  const byScene = new Map();
  for (const w of arr(d.waiting)) {
    if (w.take && w.take.job) byJob.set(w.take.job, [...(byJob.get(w.take.job) || []), w]);
    else if (w.review && w.review.scope && !SCENE_RUNGS.includes(w.review.kind) && d.scenes.some((s) => arr(s.jobs).some((j) => j.id === w.review.scope)))
      byJob.set(w.review.scope, [...(byJob.get(w.review.scope) || []), w]);
    else if (w.scene) byScene.set(w.scene, [...(byScene.get(w.scene) || []), w]);
  }
  return { byJob, byScene };
}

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
    if (r && typeof r === "object" && r.state && !["done", "running", "starting"].includes(r.state)) out.push(r);
  }
  return out;
}

function marksOf(aff, key) {
  const n = aff && aff.by_item ? aff.by_item[key] : null;
  return { stale: n ? n.affected || 0 : 0, flags: n ? n.flags || 0 : 0 };
}

/** The furthest picture made for a job: {kind: video|image|words, file?, text?, what}. */
function jobPicture(job, tj, sceneFallback) {
  const takes = arr(tj && tj.takes).filter((t) => t.file).sort((a, b) => a.n - b.n);
  const approved = takes.filter((t) => t.verdict === "approved").pop();
  const latest = approved || takes.filter((t) => t.verdict !== "rejected").pop() || takes[takes.length - 1];
  if (latest) return { kind: "video", file: latest.file, what: `take ${latest.n}` };
  if (tj && tj.guide) return { kind: "video", file: tj.guide, what: "blockout guide" };
  return sceneFallback;
}

/** The furthest picture made for a scene: blockout, pre-vis, stills, a plate, else its words. */
function scenePicture(sc, edScene, msc, model) {
  const ladder = arr(sc.ladder);
  const cur = (rung) => (ladder.find((r) => r.rung === rung) || {}).current;
  const block = cur("blockout");
  if (block && block.file && block.file.kind === "video") return { kind: "video", file: block.file, what: "blockout" };
  const previs = cur("previs");
  if (previs && previs.file && (previs.file.kind === "video" || previs.file.kind === "image")) return { kind: previs.file.kind, file: previs.file, what: "pre-vis" };
  const stills = edScene && edScene.cells && edScene.cells.stills && edScene.cells.stills.thumb;
  if (stills) return { kind: "image", file: stills, what: "stills" };
  const placeName = arr(msc && msc.shots).map((s) => s.location).find(Boolean);
  const place = placeName ? arr(model && model.locations).find((l) => l.name === placeName) : null;
  if (place && place.plate_file) return { kind: "image", file: place.plate_file, what: "plate" };
  const beat = arr(msc && msc.shots).map((s) => s.beat).find(Boolean);
  return { kind: "words", text: beat || sc.purpose || sc.name || sc.id, what: "words" };
}

/** What a scene is at, in words: its furthest rung with a version ("plan v2"), else "words only". */
function sceneAt(sc) {
  const ladder = arr(sc.ladder);
  for (const rung of ["blockout", "previs", "stills", "plan", "beats"]) {
    const r = ladder.find((x) => x.rung === rung);
    if (r && r.current) return `${RUNG_WORDS[rung]} ${r.current.v}`;
  }
  return "words only";
}

/** What a job is at: "take approved", "blockout, prompt v1", "take rejected"... */
function jobAt(job, tj) {
  const takes = arr(job.takes);
  if (takes.some((t) => t.verdict === "approved")) return "take approved";
  if (takes.length && takes.every((t) => t.verdict === "rejected")) return "take rejected";
  const parts = [tj && tj.guide ? "blockout" : null, job.prompt ? `prompt ${job.prompt.v}` : null].filter(Boolean);
  return parts.length ? parts.join(", ") : "words only";
}

/**
 * The film laid out: {scenes: [{sid, name, start, len (null: no length yet), stretches}], planned, target, bar}.
 * Each stretch: {key, select, kind, sid, job, a, b, name, picture, state, lamp, draft, label}.
 */
export function layFilm(F) {
  const d = F.d;
  const model = F.model || { scenes: [] };
  const edScenes = new Map(arr(F.editor && F.editor.scenes).map((s) => [s.id, s]));
  const mScenes = new Map(arr(model.scenes).map((s) => [s.sid, s]));
  const tJobs = new Map(arr(F.takes && F.takes.jobs).map((j) => [j.id, j]));
  const { byJob, byScene } = waitingFor(d);
  const runs = running(F.run);
  const refused = refusedRuns(F.run);
  const bar = barOf(d.format);
  const target = num(d.format && d.format.target_length_s);
  let t = 0;
  const scenes = [];
  for (const sc of arr(d.scenes)) {
    const ed = edScenes.get(sc.id);
    const msc = mScenes.get(sc.id);
    const shots = new Map(arr(msc && msc.shots).map((s) => [s.id, s]));
    const mJobs = new Map(arr(msc && msc.jobs).map((j) => [j.id, j]));
    // the current jobs: those on the ladder, and a draft (kept off the ladder until it is made final) on shots no
    // ladder job covers
    const ladder = arr(sc.jobs).filter((j) => j.on_ladder);
    const laddered = new Set(ladder.flatMap((j) => arr((mJobs.get(j.id) || {}).shots)));
    const jobs = arr(sc.jobs).filter((j) => j.on_ladder || ((mJobs.get(j.id) || {}).grade === "draft"
      && !arr((mJobs.get(j.id) || {}).shots).some((id) => laddered.has(id)) && !(ladder.length && !arr((mJobs.get(j.id) || {}).shots).length)));
    // the scene's length: the plan's runtime, else the span of its shots, else its current jobs' total
    const shotRanges = [...shots.values()].map((s) => s.range_s).filter((r) => Array.isArray(r) && r.length === 2);
    let len = num(ed && ed.length_s);
    if (len === null && shotRanges.length) len = Math.max(...shotRanges.map((r) => r[1])) - Math.min(0, ...shotRanges.map((r) => r[0]));
    const durOf = (j) => num(j.duration_s) ?? num((mJobs.get(j.id) || {}).duration);
    if (len === null && jobs.length && jobs.every((j) => durOf(j) !== null)) len = jobs.reduce((n, j) => n + durOf(j), 0);
    const fallback = scenePicture(sc, ed, msc, model);
    // what waits on a job off the ladder (history) waits on the scene itself
    const sceneWaits = [...(byScene.get(sc.id) || []), ...arr(sc.jobs).filter((j) => !jobs.includes(j)).flatMap((j) => byJob.get(j.id) || [])];
    const sceneLamp = (() => {
      if (sceneWaits.length) return ["you", "your read"];
      if (runs.some((r) => r.kind === "voice" && r.scene === sc.id)) return ["machine", "speaking"];
      const m = marksOf(F.aff, `scene:${sc.id}`);
      const rungMarks = SCENE_RUNGS.map((k) => marksOf(F.aff, `rung:${sc.id}/${k}`));
      if (m.stale || rungMarks.some((x) => x.stale)) return ["ring", "out of date"];
      if (m.flags || rungMarks.some((x) => x.flags)) return ["ring", "open flag"];
      return null;
    })();
    // the job stretches, on their shots' range (else one after another by duration)
    const stretches = [];
    let cursor = 0;
    for (const j of jobs) {
      const rs = arr((mJobs.get(j.id) || {}).shots || j.shots).map((id) => shots.get(id)).filter((s) => s && Array.isArray(s.range_s));
      let a;
      let b;
      if (rs.length) {
        a = Math.min(...rs.map((s) => s.range_s[0]));
        b = Math.max(...rs.map((s) => s.range_s[1]));
      } else {
        a = cursor;
        b = cursor + (durOf(j) ?? 0);
      }
      cursor = Math.max(cursor, b);
      const tj = tJobs.get(j.id);
      const mj = mJobs.get(j.id) || {};
      const waits = byJob.get(j.id) || [];
      const m = marksOf(F.aff, `job:${j.id}`);
      const takeMarks = arr(j.takes).map((tk) => marksOf(F.aff, `take:${j.id}/${tk.n}`));
      let lamp = null;
      if (waits.length) lamp = ["you", "your read"];
      else if (runs.some((r) => (r.kind === "paid" || r.kind === "local") && r.job === j.id)) lamp = ["machine", "rendering"];
      else if (runs.some((r) => r.kind === "review" && typeof r.key === "string" && r.key.includes(j.id))) lamp = ["machine", "Gemini is reading"];
      else if (refused.some((r) => r.job === j.id)) lamp = ["stop", "refused"];
      else if (m.stale || takeMarks.some((x) => x.stale)) lamp = ["ring", "out of date"];
      else if (m.flags || takeMarks.some((x) => x.flags)) lamp = ["ring", "open flag"];
      const draft = mj.grade === "draft";
      stretches.push({
        key: `job:${j.id}`, select: `job:${j.id}`, kind: "job", sid: sc.id, job: j, mjob: mj, tjob: tj, a, b, waits,
        name: jobName(j.id, sc.id), picture: jobPicture(j, tj, fallback),
        state: `${jobAt(j, tj)}${draft ? ", draft" : ""}`, lamp, draft,
      });
    }
    if (len === null && cursor > 0 && !shotRanges.length) len = cursor;
    if (len !== null) len = Math.max(len, cursor);
    // the time no job covers: the scene itself at its furthest rung
    const covered = stretches.map((s) => [s.a, s.b]).sort((x, y) => x[0] - y[0]);
    const gaps = [];
    if (len !== null) {
      let at = 0;
      for (const [a, b] of covered) {
        if (a - at >= 0.5) gaps.push([at, a]);
        at = Math.max(at, b);
      }
      if (len - at >= 0.5) gaps.push([at, len]);
    } else if (!stretches.length) gaps.push([0, 0]);
    gaps.forEach(([a, b], k) => stretches.push({
      key: `scene:${sc.id}#${k}`, select: `scene:${sc.id}`, kind: "scene", sid: sc.id, a, b, waits: sceneWaits,
      name: sc.name || sc.id, picture: fallback, state: sceneAt(sc), lamp: sceneLamp, draft: false,
    }));
    stretches.sort((x, y) => x.a - y.a);
    // the scene as a whole, for selecting it even where its jobs cover all of its time
    const self = {
      key: `scene:${sc.id}`, select: `scene:${sc.id}`, kind: "scene", sid: sc.id, a: 0, b: len ?? 0, waits: sceneWaits,
      name: sc.name || sc.id, picture: fallback, state: sceneAt(sc), lamp: sceneLamp, draft: false,
    };
    scenes.push({ sid: sc.id, name: sc.name || sc.id, purpose: sc.purpose, start: t, len, lamp: sceneLamp, stretches, scene: sc, self });
    if (len !== null) t += len;
  }
  // absolute times, the label each stretch is read by
  for (const s of scenes) {
    for (const st of [...s.stretches, s.self]) {
      st.at = s.len === null ? null : s.start + st.a;
      st.to = s.len === null ? null : s.start + st.b;
      const lampWords = st.lamp ? { you: "waits for your read", ring: st.lamp[1], machine: st.lamp[1], stop: "refused" }[st.lamp[0]] : "";
      const where = st.at === null ? "no length yet" : rangeWords(st.at, st.to, bar);
      st.label = [st.kind === "job" ? `${s.name}, ${st.name}` : st.name, where, lampWords || st.state].filter(Boolean).join(", ");
    }
  }
  const timed = scenes.filter((s) => s.len !== null);
  return { scenes, planned: timed.length ? round1(t) : null, target, bar, d };
}

// ----------------------------------------------------------------------------- the strip
function frameOf(pic, { t, slim }) {
  if (!pic || pic.kind === "words") return h("div", { class: "fs-words" }, pic ? pic.text : "");
  const f = pic.file;
  if (!f || !f.exists || !f.url) return h("div", { class: "fs-missing" }, missingText(f));
  const fail = (e) => {
    const box = e.currentTarget.parentElement;
    if (box) clear(box).appendChild(h("div", { class: "fs-missing" }, missingText(f, true)));
  };
  if (pic.kind === "image" || f.kind === "image") return h("div", { class: "fs-frame" }, h("img", { src: f.url, alt: "", loading: "lazy", on: { error: fail } }));
  const v = h("video", { src: `${f.url}#t=${t}`, preload: "metadata", muted: true, playsInline: true, tabIndex: -1, attrs: { "aria-hidden": "true" }, on: { error: fail } });
  return h("div", { class: `fs-frame${slim ? "" : ""}` }, v);
}

function framesOf(st, slim) {
  const pic = st.picture;
  if (!pic || pic.kind !== "video" || slim) return [frameOf(pic, { t: 1, slim })];
  // two or three frames across a wide stretch, at times inside the clip
  const dur = Math.max(1, (st.b || 0) - (st.a || 0)) || num(st.job && st.job.duration_s) || 4;
  return [0.2, 0.5, 0.8].map((x) => frameOf(pic, { t: round1(dur * x), slim }));
}

function lampEl(lamp) {
  if (!lamp) return null;
  return h("span", { class: `fs-lamp ${lamp[0]}`, attrs: { "aria-hidden": "true" } });
}

/**
 * The strip for a laid-out film. opts: {slim, selected (a select key), onPick(stretch), onClear(), onAdd()}.
 * `focusKey`: the stretch to hold the tab stop when nothing is selected. Returns {el, focusSelected() (focuses the tab
 * stop), stop()}; the strip lays itself out on every resize of its box.
 */
export function buildStrip(L, { slim = false, selected = null, focusKey = null, onPick, onClear, onAdd } = {}) {
  const lane = h("div", { class: "fs-lane", attrs: { role: "group", "aria-label": "The film, scene by scene. Left and Right move, Enter opens, Escape clears." } });
  const inner = h("div", { class: "fs-inner" });
  const scroller = h("div", { class: "fs-scroll" }, inner);
  const el = h("div", { class: `fs${slim ? " slim" : ""}` }, scroller);
  const buttons = [];
  // a narrow stretch's words, shown above the lane while it has the focus or the pointer
  const tip = h("div", { class: "fs-tip", attrs: { "aria-hidden": "true" } });
  tip.hidden = true;
  const showTip = (b) => {
    if (!b.classList.contains("narrow")) return;
    tip.textContent = b.title;
    tip.style.left = `${b.offsetLeft}px`;
    tip.hidden = false;
  };
  const hideTip = (b) => { if (tip.textContent === b.title) tip.hidden = true; };
  const nFixed = L.scenes.filter((s) => s.len === null).length;
  // the scale runs a little past the longer of the plan and the target, so the target line and its label stay in view
  const T = Math.max(L.planned || 0, L.target && L.planned !== null ? L.target : 0) * 1.04;
  // x(t) as CSS: seconds times --pps, plus one fixed width for each scene with no length before that time
  const xAt = (seconds, fixedBefore) => `calc(${seconds} * var(--pps) + ${fixedBefore} * ${MIN_SCENE_PX}px)`;
  let fixedSoFar = 0;
  const labels = h("div", { class: "fs-scenes" });
  for (const s of L.scenes) {
    const left = xAt(s.start, fixedSoFar);
    const width = s.len === null ? `${MIN_SCENE_PX}px` : `calc(${s.len} * var(--pps))`;
    if (!slim) {
      // a pointer way to the whole scene; from the keyboard it is the piece's own link to its scene
      labels.appendChild(h("div", { class: "fs-scene", style: { left, width }, title: `Open the scene ${s.name}`, on: { click: () => onPick && onPick(s.self) } },
        lampEl(s.lamp && s.lamp[0] === "you" && !s.stretches.some((x) => x.kind === "scene") ? s.lamp : null),
        h("b", {}, s.name), s.len === null ? h("span", {}, " no length yet") : null));
    }
    const n = s.stretches.length;
    s.stretches.forEach((st, k) => {
      const sl = s.len === null ? `calc(${left} + ${(MIN_SCENE_PX / n) * k}px)` : xAt(s.start + st.a, fixedSoFar);
      const sw = s.len === null ? `${MIN_SCENE_PX / n}px` : `calc(${Math.max(0, st.b - st.a)} * var(--pps))`;
      const past = L.target !== null && st.at !== null && st.at >= L.target - 0.01;
      const isSel = selected && selected === st.select;
      const b = h("button", {
        type: "button",
        class: `fs-st${st.lamp ? ` lamp-${st.lamp[0]}` : ""}${st.draft ? " draft" : ""}${past ? " past" : ""}${isSel ? " sel" : ""}`,
        style: { left: sl, width: sw },
        tabIndex: -1,
        attrs: { "aria-label": st.label, "aria-pressed": isSel ? "true" : "false" },
        dataset: { key: st.key },
        on: { click: () => onPick && onPick(st) },
      },
      h("div", { class: "fs-frames" }, framesOf(st, slim)),
      slim
        ? lampEl(st.lamp)
        : [
            h("div", { class: "fs-cap" }, h("b", {}, st.name), h("i", {}, st.at === null ? "" : rangeShort(st.at, st.to, L.bar))),
            h("div", { class: "fs-state" }, st.lamp ? [lampEl(st.lamp), st.lamp[1]] : st.state),
          ]);
      b.title = st.label;
      // its width in px from the scale: below NARROW_PX it shows frames and lamp only (layout() sets the class)
      b._px = (pps) => (s.len === null ? MIN_SCENE_PX / n : Math.max(0, st.b - st.a) * pps);
      b.addEventListener("focus", () => showTip(b));
      b.addEventListener("mouseenter", () => showTip(b));
      b.addEventListener("blur", () => hideTip(b));
      b.addEventListener("mouseleave", () => { if (document.activeElement !== b) hideTip(b); });
      buttons.push(b);
      lane.appendChild(b);
    });
    if (s.len === null) fixedSoFar += 1;
  }
  // one tab stop: the selected stretch, else the first
  // (with nothing selected, the stretch that had the focus keeps it: Escape clears without moving the director)
  const first = buttons.find((b) => b.classList.contains("sel")) || buttons.find((b) => b.dataset.key === focusKey) || buttons[0];
  if (first) first.tabIndex = 0;
  lane.addEventListener("keydown", (e) => {
    const i = buttons.indexOf(document.activeElement);
    let to = null;
    if (e.key === "ArrowRight") to = Math.min(buttons.length - 1, i + 1);
    else if (e.key === "ArrowLeft") to = Math.max(0, i - 1);
    else if (e.key === "Home") to = 0;
    else if (e.key === "End") to = buttons.length - 1;
    else if (e.key === "Escape" && onClear) {
      e.preventDefault();
      onClear();
      return;
    } else return;
    e.preventDefault();
    if (to === null || to < 0) return;
    for (const b of buttons) b.tabIndex = -1;
    buttons[to].tabIndex = 0;
    buttons[to].focus();
    buttons[to].scrollIntoView({ block: "nearest", inline: "nearest" });
  });

  add(inner, slim ? null : labels, lane, tip);
  // the target line, with its label above the lane
  if (L.target !== null && L.planned !== null) {
    const fixedBefore = L.scenes.filter((s) => s.len === null && s.start < L.target).length;
    inner.appendChild(h("div", { class: "fs-target", style: { left: xAt(L.target, fixedBefore) } },
      slim ? null : h("span", {}, `${round1(L.target)} s target`)));
  }
  // the ruler: bars (a number every 4) when the format has a tempo and a metre, else seconds
  if (!slim && L.planned !== null && T > 0) {
    const ruler = h("div", { class: "fs-ruler", attrs: { "aria-hidden": "true" } });
    const fixedAt = (sec) => L.scenes.filter((s) => s.len === null && s.start <= sec && sec > 0).length;
    if (L.bar) {
      const bars = Math.floor(T / 1.04 / L.bar.bar_s + 1e-6);
      for (let k = 0; k <= bars; k++) {
        const sec = k * L.bar.bar_s;
        ruler.appendChild(h("span", { class: `fs-tick${k % 4 === 0 ? " major" : ""}`, style: { left: xAt(sec, fixedAt(sec)) } }, k % 4 === 0 ? String(k) : ""));
      }
    } else {
      const step = T > 120 ? 10 : T > 40 ? 5 : 1;
      for (let sec = 0; sec <= T / 1.04 + 1e-6; sec += step) {
        const major = sec % (step * 5) === 0;
        ruler.appendChild(h("span", { class: `fs-tick${major ? " major" : ""}`, style: { left: xAt(sec, fixedAt(sec)) } }, major ? String(sec) : ""));
      }
    }
    inner.appendChild(ruler);
  }
  const foot = slim ? null : h("div", { class: "fs-foot" },
    h("span", { class: "fs-unit" }, L.planned === null ? "" : L.bar
      ? `bars (1 bar = ${round1(L.bar.bar_s)} s at ${L.bar.bpm} bpm, ${L.bar.meter})`
      : "seconds"),
    onAdd ? h("button", { type: "button", class: "btn small", on: { click: onAdd } }, "Add a scene") : null);
  if (foot) el.appendChild(foot);

  // the layout: the strip fits the width unless a stretch would be narrower than 72 px; then it scrolls sideways
  const shortest = Math.min(...L.scenes.filter((s) => s.len !== null).flatMap((s) => s.stretches.map((st) => Math.max(0.25, st.b - st.a))), Infinity);
  const layout = () => {
    const W = scroller.clientWidth;
    if (!W) return;
    const free = Math.max(0, W - nFixed * MIN_SCENE_PX);
    let pps = T > 0 ? free / T : 0;
    let width = W;
    if (!slim && Number.isFinite(shortest) && pps * shortest < MIN_STRETCH_PX) {
      pps = MIN_STRETCH_PX / shortest;
      width = Math.ceil(T * pps + nFixed * MIN_SCENE_PX);
    }
    inner.style.setProperty("--pps", `${pps}px`);
    inner.style.width = `${width}px`;
    for (const b of buttons) b.classList.toggle("narrow", b._px(pps) < NARROW_PX);
    el.classList.toggle("scrolls", width > W + 1);
  };
  const ro = new ResizeObserver(layout);
  ro.observe(scroller);
  requestAnimationFrame(layout);
  if (!buttons.length) lane.appendChild(h("div", { class: "fs-empty" }, slim ? "" : "No scenes yet."));
  return {
    el,
    focusSelected: () => { if (first) first.focus(); },
    stop: () => ro.disconnect(),
  };
}
