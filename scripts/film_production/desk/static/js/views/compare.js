// barsheet desk: the videos of a shot side by side (Shoot, #/p/<world>/f/<film>/shoot/compare:<job>). The versions of the take
// and of the other takes that cover one of its shots, up to four at once, on one clock: play, pause, a frame, the speed and the bar
// move all of them. Under each: what Gemini lists and the director's verdict, given here as on
// its own page. They stand in the takes' and versions' order: nothing here ranks them. The reference video, the pre-vis and the blockout stand
// there too, before them: each shot of those plays while the takes play the same shot.

import { h, add, clear, fmt, button, patch, errorText } from "../ui.js";
import { api } from "../api.js";
import { act, relabel } from "../icons.js";
import { reportsBlock } from "../panels.js";
import { reviewButton } from "../runs.js";
import { stepHref } from "../nav.js";
import { titleOf, numberOf, known, inWords } from "../names.js";
import { ruleItem } from "../keys.js";
import { verdictPresses } from "../verdicts.js";
import { isIn, mark, stateSays, stateWords } from "../kinds.js";
import { jobHref } from "../place.js";
import { clipTime, follow, holds, shotAt } from "./beside.js";

const SPEEDS = [0.25, 0.5, 1];
const DRIFT_S = 0.2; // while playing, a take is put back in place only past this
const MOST = 4;

const playable = (t) => !t.failed && !!t.file && t.file.kind === "video" && t.file.exists && !!t.file.url;
const idOf = (x) => `${x.job.id}/${x.take.n}`;
const nameOf = (x) => titleOf(`take:${idOf(x)}`);

const LAID = { reference: "Reference", previs: "Pre-vis", blockout: "Blockout" };
const laidName = (lay) => [LAID[lay.kind], lay.v].filter(Boolean).join(" ");
const isLaid = (id) => id in LAID;

/** What a take is watched beside that has a video here: the clip it follows, else its scene's reference video; the pre-vis; the blockout. [{kind, v, file, fps, shots, by}] */
export const layoutsOf = (data, job) => [job.reference, ...((data.layouts || {})[job.scene] || []).filter((x) => !job.reference || x.kind !== "reference")].filter((x) => x && playable(x));
/** The videos a version is opened beside: the blockout, or the pre-vis when there is none, and the reference. */
export const firstBeside = (laid) => { const own = laid.filter((x) => x.kind !== "reference").slice(-1); return laid.filter((x) => x.kind === "reference" || own.includes(x)).map((x) => x.kind); };
/** Whether there are two videos to lay side by side, one of them a version. */
export const comparable = (data, job) => { const n = takesOfShots(data.jobs, job).length; return n > 0 && n + layoutsOf(data, job).length > 1; };

/** Each shot of a take's file, {id, from, to, clip: its stretch of the layout or null}; null when one of the two does not say where its shots are, or they share none. */
export function shotsBeside(shotStarts, laid) {
  const at = shotStarts || {};
  const ids = Object.keys(at).sort((a, b) => at[a] - at[b]);
  const rows = ids.map((id, i) => {
    const s = laid.find((x) => x.id === id);
    return { id, from: at[id], to: i + 1 < ids.length ? at[ids[i + 1]] : Infinity, clip: s ? [s.from, s.to] : null };
  });
  return rows.some((r) => r.clip) ? rows : null;
}

/** Every version of the take and of the takes that share a shot with it: [{job, take}] in their order. An archived one only when it is the one that is open. */
function everyTake(jobs, job) {
  const mine = new Set(job.shots || []);
  return jobs.filter((j) => j.id === job.id || (!j.archived && (j.shots || []).some((s) => mine.has(s))))
    .flatMap((j) => j.takes.map((take) => ({ job: j, take })));
}

/** Those of them that have a video here. */
export const takesOfShots = (jobs, job) => everyTake(jobs, job).filter((x) => playable(x.take));

export const compareHref = (ctx, job) => stepHref(ctx.project, ctx.film || job.film || null, "shoot", `compare:${job.id}`);

/** The ids shown now that the list has changed: those still in it, then the newest of the others until there are two, one of them a version. laid: the layouts, before the versions. */
export function stillShown(list, ids, laid = []) {
  const all = [...laid.map((x) => x.kind), ...list.map(idOf)];
  const still = all.filter((id) => ids.includes(id));
  const lack = Math.max(2 - still.length, still.some((id) => !isLaid(id)) ? 0 : 1);
  const more = lack ? all.filter((id) => !still.includes(id)).slice(-lack) : [];
  return all.filter((id) => still.includes(id) || more.includes(id));
}

/** Seconds into each take where the first shot they all show starts; null when they share none or a shot has no time. */
export function sharedStart(takes) {
  const at = takes.map((t) => t.shot_at || {});
  const shot = Object.keys(at[0] || {}).sort((a, b) => at[0][a] - at[0][b]).find((s) => at.every((x) => s in x));
  return shot === undefined ? null : { shot, at: at.map((x) => x[shot]) };
}

/**
 * -> {el, player, update(data, job), step(dir), destroy()}. data: the film's takes, {jobs, layouts}. `player` answers Shoot's keys as the single take's player does.
 * chosen: the ids shown last time (kept by the caller), or null; onChoose(ids); rule(verdict, job, take, note).
 */
export function compareView({ ctx, data, job, fps, chosen = null, onChoose, rule }) {
  let list = takesOfShots(data.jobs, job);
  let laid = layoutsOf(data, job);
  let without = everyTake(data.jobs, job).length - list.length; // takes with no video here: said, not shown
  const everyId = () => [...laid.map((x) => x.kind), ...list.map(idOf)];
  const laidOf = (id) => laid.find((x) => x.kind === id);
  /** What a column shows: another file, or another stretch of the clip, is another column. */
  const urlOf = (id) => { const x = laidOf(id); return x && x.scene ? `${fileOf(id)} ${JSON.stringify(x.shots)}` : fileOf(id); };
  const fileOf = (id) => { const x = isLaid(id) ? laidOf(id) : (list.find((y) => idOf(y) === id) || {}).take; return x ? x.file.url : null; };
  const own = list.filter((x) => x.job.id === job.id);
  const there = new Set(everyId());
  let ids = (chosen || []).filter((id) => there.has(id));
  const lack = Math.max(2 - ids.length, ids.some((id) => !isLaid(id)) ? 0 : 1);
  if (lack) { // the one they came from, the one in the cut, one that waits, then the newest, then the blockout
    const newest = [...(own.length > 1 ? own : list)].reverse();
    const wanted = [...ids, ...newest.filter((x) => isIn(`take:${idOf(x)}`, "in_cut")).map(idOf), ...newest.filter((x) => isIn(`take:${idOf(x)}`, "waits")).map(idOf), ...newest.map(idOf), ...laid.map((x) => x.kind).reverse()];
    const now = [...new Set(wanted)].slice(0, ids.length + lack);
    ids = everyId().filter((id) => now.includes(id));
  }
  const columns = new Map(); // id -> column

  let at = 0; // the shared clock, in seconds
  let playing = false;
  let rate = 1;
  const firstTake = () => ids.find((id) => !isLaid(id));
  let sound = firstTake();
  let raf = 0;
  let last = 0;
  let dragging = false;
  let destroyed = false;

  const cols = () => ids.map((id) => columns.get(id)).filter(Boolean);
  const live = () => cols().filter((c) => !c.broken);
  const takeCols = () => cols().filter((c) => c.x);
  const lengthOf = (c) => (Number.isFinite(c.video.duration) ? c.video.duration : 0);
  const end = () => Math.max(0, ...live().filter((c) => c.x).map((c) => lengthOf(c) + c.wait));

  // ---- the controls
  const playBtn = button(act("play"), { small: true, onClick: () => toggle() });
  const range = h("input", { class: "rev-scrub", type: "range", min: 0, max: 0, step: "any", value: 0, attrs: { "aria-label": "Position in the videos" } });
  const timeEl = h("span", { class: "rev-time mono" });
  const speedBtns = SPEEDS.map((r) => button(`${r}x`, { small: true, onClick: () => setRate(r) }));
  const soundSeg = h("div", { class: "rev-seg", attrs: { role: "group", "aria-label": "Sound" } });
  const chips = h("div", { attrs: { role: "group", "aria-label": "Versions shown" } });
  const note = h("p", { class: "small muted" });
  const missing = h("p", { class: "small muted" });
  const grid = h("div", { class: "tc-grid" });

  function reflect() {
    relabel(playBtn, act(playing ? "pause" : "play"));
    SPEEDS.forEach((r, i) => speedBtns[i].setAttribute("aria-pressed", String(r === rate)));
    for (const b of soundSeg.children) b.setAttribute("aria-pressed", String(b.dataset.id === sound));
  }

  function tick() {
    const d = end();
    if (range.max !== String(d)) range.max = String(d);
    if (!dragging) range.value = String(at);
    const text = `${fmt.tc(at)} / ${fmt.tc(d)}`;
    if (timeEl.textContent !== text) timeEl.textContent = text;
  }

  /** Put every take where the clock is: exactly (force), or only when it has drifted. */
  function place(force) {
    for (const c of live()) {
      if (c.lay) continue; // it goes by the versions, once they are in place
      const v = c.video;
      const t = at - c.wait;
      const inside = t >= 0 && t < lengthOf(c);
      const want = Math.min(Math.max(0, t), lengthOf(c));
      if (v.playbackRate !== rate) v.playbackRate = rate;
      if (Math.abs(v.currentTime - want) > (force || !inside ? 0.005 : DRIFT_S)) v.currentTime = want;
      if (playing && inside) {
        if (v.paused) v.play().catch((e) => { if (e && e.name !== "AbortError" && !destroyed) lost(c); });
      } else if (!v.paused) v.pause();
    }
    for (const c of live()) if (c.lay) placeLaid(c, force);
    tick();
  }

  /** A layout: as far into the shot as the version that plays now is, by that video's own time: it may be a few frames off the clock. */
  function placeLaid(c, force) {
    const shown = takeCols();
    const by = shown.find((x) => at >= x.wait && at < x.wait + lengthOf(x)) || shown[0];
    const inside = at >= by.wait && at < by.wait + lengthOf(by);
    const t = inside && !by.broken ? by.video.currentTime : Math.max(0, at - by.wait);
    const rows = c.rows.get(by.id);
    const shot = rows && shotAt(rows, t);
    const last = Math.max(0, lengthOf(c) - 1 / c.lay.fps);
    const goes = rows ? clipTime(rows, t, c.lay.fps) : t;
    const want = goes === null || !c.ready ? null : Math.min(goes - c.from, last || Infinity);
    const run = playing && at >= by.wait && want !== null && want < last && !(rows && holds(rows, t, c.lay.fps));
    const cut = Boolean(shot) && c.shot !== shot.id && want !== null && Math.abs(want - c.video.currentTime) > 2 / c.lay.fps; // a new shot begins on its first frame
    c.shot = shot ? shot.id : null;
    follow(c.video, want, { rate, run, force: force || cut });
    c.video.hidden = want === null;
    c.none.hidden = want !== null;
    if (c.ready) c.none.textContent = "This shot is not in it.";
    const words = shot && shot.id ? `${titleOf(`shot:${shot.id}`)}, ${(t - shot.from).toFixed(2)} s into it` : "";
    if (c.where.textContent !== words) c.where.textContent = words;
  }

  const frame = (now) => {
    raf = 0;
    if (destroyed || !playing) return;
    at = Math.min(end(), at + ((now - last) / 1000) * rate);
    last = now;
    if (at >= end()) playing = false;
    place(false);
    if (playing) raf = requestAnimationFrame(frame);
    else reflect();
  };

  function toggle() {
    playing = !playing && live().length > 0 && end() > 0;
    if (playing && at >= end()) at = 0;
    last = performance.now();
    place(true);
    reflect();
    if (playing && !raf) raf = requestAnimationFrame(frame);
  }
  function seek(t) {
    at = Math.min(Math.max(0, Number(t) || 0), end());
    place(true);
  }
  function pause() {
    playing = false;
    place(true);
    reflect();
  }
  function step(dir) {
    playing = false;
    seek(at + dir / fps);
    reflect();
  }
  function setRate(r) {
    rate = r;
    place(false);
    reflect();
  }
  const speedStep = (dir) => setRate(SPEEDS[Math.min(Math.max(0, SPEEDS.indexOf(rate) + dir), SPEEDS.length - 1)]);
  function setSound(id) {
    sound = id;
    for (const c of columns.values()) c.video.muted = c.id !== sound;
    reflect();
  }

  range.addEventListener("pointerdown", () => { dragging = true; });
  range.addEventListener("input", () => seek(range.value));
  for (const kind of ["pointerup", "pointercancel"]) {
    range.addEventListener(kind, () => {
      dragging = false;
      range.blur(); // so the space and arrow keys go back to the takes
    });
  }

  // ---- one take
  /** A take that cannot be shown says so in its own place; the others play on. */
  function lost(c) {
    if (c.broken) return;
    c.broken = true;
    c.video.hidden = true;
    if (c.none) c.none.hidden = true;
    c.video.after(h("div", { class: "thumb placeholder rev-vmissing" }, "does not play"));
    tick();
  }

  /** A reference is played from a copy of its scene's stretch: a page cannot go to a moment of every clip at once. The first time, that is made. */
  async function fetchCopy(c) {
    let got;
    try { got = await api.blockout3dReference(ctx.project, c.lay.scene); } catch (e) { got = { why: errorText(e) }; }
    if (destroyed || columns.get(c.id) !== c) return;
    if (!got.clip) { c.none.textContent = got.why; return; }
    Object.assign(c, { ready: true, from: got.clip.from });
    c.video.src = got.clip.file.url;
    place(true);
  }

  /** The reference, the pre-vis or the blockout: its video and the shot it is in. Nothing is judged here. from: where its file begins in the clip it is of. */
  function laidColumn(lay) {
    const c = { id: lay.kind, lay, wait: 0, broken: false, url: urlOf(lay.kind), rows: new Map(), shot: null, from: 0, ready: !lay.scene };
    c.video = h("video", { class: "rev-video", ...(c.ready ? { src: lay.file.url } : {}), preload: "auto", playsInline: true, muted: lay.kind !== sound, attrs: { "aria-label": laidName(lay) } });
    c.video.addEventListener("loadedmetadata", () => {
      c.size.textContent = [fmt.tc(lengthOf(c)), c.video.videoWidth ? `${c.video.videoWidth} by ${c.video.videoHeight}` : ""].filter(Boolean).join(", ");
      place(true);
    });
    c.video.addEventListener("error", () => { if (!destroyed && columns.get(c.id) === c) lost(c); });
    c.size = h("span", { class: "small faint" });
    c.where = h("div", { class: "small muted" });
    c.none = h("div", { class: "thumb placeholder rev-vmissing", hidden: true }, "Getting the clip ready.");
    if (!c.ready) fetchCopy(c);
    c.el = h("div", { class: "tc-col" }, h("div", { class: "tc-top" }, h("div", { class: "tc-head" }, h("b", {}, laidName(lay)), lay.clip ? h("span", { class: "small" }, titleOf(`library:${lay.clip}`)) : null, c.size)), h("div", {}, c.video, c.none), c.where);
    return c;
  }

  function column(x) {
    const id = idOf(x);
    const key = `take:${id}`;
    const c = { id, x, wait: 0, broken: false, url: x.take.file.url };
    c.video = h("video", { class: "rev-video", src: c.url, preload: "auto", playsInline: true, muted: id !== sound });
    c.video.addEventListener("loadedmetadata", () => {
      c.size.textContent = [fmt.tc(lengthOf(c)), c.video.videoWidth ? `${c.video.videoWidth} by ${c.video.videoHeight}` : ""].filter(Boolean).join(", ");
      place(true);
    });
    c.video.addEventListener("error", () => { if (!destroyed && columns.get(id) === c) lost(c); });
    c.size = h("span", { class: "small faint" });
    c.head = h("div", {});
    const said = verdictPresses((verdict, words) => rule(verdict, c.x.job, c.x.take, words));
    c.presses = said.presses;
    c.verdict = h("div", {}, said.note);
    c.reports = reportsBlock(ctx, key, { title: "What Gemini lists", seek: (t) => { pause(); seek(t + c.wait); }, none: "No Gemini review of this version yet." });
    c.el = ruleItem(h("div", { class: "tc-col" },
      h("div", { class: "tc-top" }, c.head, c.presses), h("div", {}, c.video), c.verdict,
      h("div", {}, c.reports.el, h("div", { class: "row wrap" }, reviewButton(ctx, key, nameOf(x))))), id, nameOf(x));
    return c;
  }

  function drop(c) {
    columns.delete(c.id);
    c.video.pause();
    c.video.removeAttribute("src");
    c.video.load();
    c.el.remove();
  }

  // ---- what is shown
  function layout() {
    for (const c of [...columns.values()]) {
      if (!ids.includes(c.id) || urlOf(c.id) !== c.url) drop(c);
    }
    if (!ids.includes(sound)) sound = firstTake();
    for (const id of ids) if (!columns.has(id)) columns.set(id, isLaid(id) ? laidColumn(laidOf(id)) : column(list.find((x) => idOf(x) === id)));
    const shown = cols();
    // in place already? a node that is moved loses its focus and stops playing
    if ([...grid.children].some((el, i) => !shown[i] || shown[i].el !== el) || grid.children.length !== shown.length) add(clear(grid), shown.map((c) => c.el));
    grid.style.setProperty("--cols", String(Math.max(1, shown.length)));

    const takes = takeCols();
    const together = [...new Set(takes.map((c) => c.x.job))];
    const same = sharedStart(takes.map((c) => c.x.take));
    const latest = same ? Math.max(...same.at) : 0;
    takes.forEach((c, i) => { c.wait = same ? latest - same.at[i] : 0; });
    const lined = same && (together.length > 1 || takes.some((c) => c.wait)) ? `Lined up where ${inWords(`shot:${same.shot}`)} starts in each.` : together.length > 1 ? "Not lined up: each plays from its own start. They share no shot, or one of their shots has no time." : "";
    lineUp();
    note.textContent = [lined, ...shown.filter((c) => c.lay).map((c) => (![...c.rows.values()].some(Boolean) ? `${laidName(c.lay)} is not lined up: it plays from its own start, because it shares no shot with the version, or a shot has no time.`
      : c.lay.by === "storyboard" ? `${laidName(c.lay)} does not say where its shots start, so the storyboard's times are used for it.` : ""))].filter(Boolean).join(" ");
    note.hidden = !note.textContent;

    clear(soundSeg);
    add(soundSeg, [...shown.map((c) => [c.id, c.lay ? laidName(c.lay) : together.length > 1 ? nameOf(c.x) : numberOf(`take:${idOf(c.x)}`)]), ["none", "None"]].map(([id, label]) => {
      const b = button(label, { small: true, onClick: () => setSound(id) });
      b.dataset.id = id;
      return b;
    }));
    paint();
    setSound(sound);
    seek(at);
  }

  /** Which stretch of each layout goes with each shot of the versions shown. */
  function lineUp() {
    for (const c of cols()) if (c.lay) c.rows = new Map(takeCols().map((x) => [x.id,
      c.lay.whole ? (x.x.job.id === job.id ? [{ id: null, from: 0, to: Infinity, clip: [0, Infinity] }] : null) : shotsBeside(x.x.take.shot_at, c.lay.shots)]));
  }

  /** Why a chip does nothing now; "" when it does. */
  const stuck = (id) => (!ids.includes(id) ? (ids.length >= MOST ? `At most ${MOST} at once: put one away first` : "")
    : ids.length <= 2 ? "Two videos stay shown: add another before taking this one away" : !isLaid(id) && takeCols().length < 2 ? "One version stays shown: add another before taking this one away" : "");

  function choose(id) {
    if (stuck(id)) return;
    ids = ids.includes(id) ? ids.filter((x) => x !== id) : everyId().filter((x) => ids.includes(x) || x === id);
    onChoose(ids);
    layout();
  }

  /** The words that change with the ledger: the chips, each take's name and its verdict. */
  function paint() {
    const several = new Set(list.map((x) => x.job.id)).size > 1;
    missing.textContent = without ? `${without === 1 ? "1 version has" : `${without} versions have`} no video here and cannot be shown.` : "";
    missing.hidden = !without;
    patch(chips, JSON.stringify([ids, laid.map(laidName), list.map((x) => known(`take:${idOf(x)}`))]), () => h("div", { class: "rev-strip" }, everyId().map((id) => {
      const x = list.find((y) => idOf(y) === id);
      const on = ids.includes(id);
      return h("button", {
        class: `rev-chip${on ? " active" : ""}`, type: "button",
        title: stuck(id) || (x ? `${nameOf(x)}, ${stateWords(`take:${id}`)}` : `${laidName(laidOf(id))}, shot by shot beside the versions`),
        attrs: { "aria-pressed": String(on), "aria-disabled": String(Boolean(stuck(id))) },
        on: { click: () => { choose(id); const again = chips.querySelector(`[data-id="${CSS.escape(id)}"]`); if (again) again.focus(); } },
        dataset: { id },
      }, x ? [mark(`take:${id}`), several ? nameOf(x) : numberOf(`take:${id}`)] : laidName(laidOf(id)));
    })));
    for (const c of takeCols()) {
      const { job: j, take } = c.x;
      c.presses.firstElementChild.hidden = j.archived || isIn(`take:${idOf(c.x)}`, "in_cut"); // it cannot be final, or is already
      patch(c.head, JSON.stringify([known(`take:${idOf(c.x)}`), take.date, take.usd]), () => h("div", { class: "tc-head" },
        h("a", { href: jobHref(ctx, j, take.n), title: `${nameOf(c.x)}, on its own with its guide, notes and log` }, h("b", {}, several ? nameOf(c.x) : numberOf(`take:${idOf(c.x)}`))),
        stateSays(`take:${idOf(c.x)}`),
        c.size));
    }
  }

  const player = {
    toggle, step, speedStep, seek, pause,
    time: () => at,
    destroy() {
      destroyed = true;
      if (raf) cancelAnimationFrame(raf);
      for (const c of [...columns.values()]) drop(c);
    },
  };
  player.el = h("div", { class: "rev-controls" },
    h("div", { class: "row rev-scrubrow" }, playBtn, button(act("frame_back"), { small: true, onClick: () => step(-1) }), button(act("frame_forward"), { small: true, onClick: () => step(1) }), range, timeEl),
    h("div", { class: "row wrap rev-opts" },
      h("div", { class: "rev-opt" }, h("span", { class: "faint small" }, "Speed"), h("div", { class: "rev-seg", attrs: { role: "group", "aria-label": "Speed" } }, speedBtns)),
      h("div", { class: "rev-opt" }, h("span", { class: "faint small" }, "Sound"), soundSeg)));
  player.el.title = "Space plays, left and right step a frame, comma and full stop change the speed. N and P choose a version, A marks it final, R sets it aside.";

  const el = h("div", { class: "col-p tc" }, chips, player.el, missing, note, grid);
  layout();

  return {
    el, player,
    /** From the refetched takes: a verdict given, a take that came in or went, a review that landed, a new blockout. */
    update(next, nextJob) {
      job = nextJob;
      list = takesOfShots(next.jobs, job);
      const before = JSON.stringify(laid);
      laid = layoutsOf(next, job);
      without = everyTake(next.jobs, job).length - list.length;
      const now = stillShown(list, ids, laid);
      const changed = now.join() !== ids.join() || cols().some((c) => urlOf(c.id) !== c.url) || JSON.stringify(laid) !== before;
      ids = now;
      for (const c of cols()) if (c.x) c.x = list.find((x) => idOf(x) === c.id) || c.x; else c.lay = laidOf(c.id) || c.lay;
      if (changed) layout();
      else paint();
      for (const c of takeCols()) c.reports.reload();
    },
    /** N and P: the next or previous take shown becomes the one A and R act on. */
    step(dir) {
      const shown = takeCols();
      const i = shown.findIndex((c) => c.el.contains(document.activeElement));
      const to = i < 0 ? (dir > 0 ? 0 : shown.length - 1) : i + dir;
      if (!shown[to]) return dir > 0 ? "That is the last version shown." : "That is the first version shown.";
      shown[to].el.focus({ preventScroll: true });
      shown[to].el.scrollIntoView({ block: "nearest", inline: "nearest" });
      return null;
    },
  };
}
