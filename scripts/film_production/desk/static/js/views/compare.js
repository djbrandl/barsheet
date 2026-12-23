// barsheet desk: takes of a shot side by side (Pick, #/p/<world>/f/<film>/pick/compare:<job>). The takes of the job and of
// the other jobs that cover one of its shots, up to four at once, on one clock: play, pause, a frame, the speed and the bar
// move all of them. Under each: what Gemini lists and the director's verdict, given here as on
// the take's own page. Takes stand in the jobs' and takes' order: nothing here ranks them.

import { h, add, clear, fmt, pill, button, section } from "../ui.js";
import { relabel } from "../icons.js";
import { reportsBlock } from "../panels.js";
import { reviewButton } from "../runs.js";
import { stepHref } from "../nav.js";
import { ruleItem, ruleKey } from "../keys.js";
import { verdictClass, verdictWords, patch, jobHref } from "./shots.js";

const SPEEDS = [0.25, 0.5, 1];
const DRIFT_S = 0.2; // while playing, a take is put back in place only past this
const MOST = 4;

const playable = (t) => !t.failed && !!t.file && t.file.kind === "video" && t.file.exists && !!t.file.url;
const idOf = (x) => `${x.job.id}/${x.take.n}`;
const nameOf = (x) => `take ${x.take.n} of ${x.job.id}`;

/** Every take of the job and of the jobs that share a shot with it: [{job, take}] in their order. */
function everyTake(jobs, job) {
  const mine = new Set(job.shots || []);
  return jobs.filter((j) => j.id === job.id || (j.shots || []).some((s) => mine.has(s)))
    .flatMap((j) => j.takes.map((take) => ({ job: j, take })));
}

/** Those of them that have a video here. */
export const takesOfShots = (jobs, job) => everyTake(jobs, job).filter((x) => playable(x.take));

export const compareHref = (ctx, job) => stepHref(ctx.project, ctx.film || job.film || null, "pick", `compare:${job.id}`);

/** The ids shown now that the list has changed: those still in it, then the newest of the others until there are two. */
export function stillShown(list, ids) {
  const all = list.map(idOf);
  const still = all.filter((id) => ids.includes(id));
  const more = still.length < 2 ? all.filter((id) => !still.includes(id)).slice(still.length - 2) : [];
  return all.filter((id) => still.includes(id) || more.includes(id));
}

/** Seconds into each take where the first shot they all show starts; null when they share none or a shot has no time. */
export function sharedStart(takes) {
  const at = takes.map((t) => t.shot_at || {});
  const shot = Object.keys(at[0] || {}).sort((a, b) => at[0][a] - at[0][b]).find((s) => at.every((x) => s in x));
  return shot === undefined ? null : { shot, at: at.map((x) => x[shot]) };
}

/**
 * -> {el, player, update(jobs, job), step(dir), destroy()}. `player` answers Pick's keys as the single take's player does.
 * chosen: the ids shown last time (kept by the caller), or null; onChoose(ids); rule(verdict, job, take).
 */
export function compareView({ ctx, jobs, job, fps, chosen = null, onChoose, rule }) {
  let list = takesOfShots(jobs, job);
  let without = everyTake(jobs, job).length - list.length; // takes with no video here: said, not shown
  // the two newest of the job itself, else of what covers its shots
  const own = list.filter((x) => x.job.id === job.id);
  const known = new Set(list.map(idOf));
  let ids = (chosen || []).filter((id) => known.has(id));
  if (ids.length < 2) ids = (own.length > 1 ? own : list).slice(-2).map(idOf);
  const columns = new Map(); // id -> column

  let at = 0; // the shared clock, in seconds
  let playing = false;
  let rate = 1;
  let sound = ids[0];
  let raf = 0;
  let last = 0;
  let dragging = false;
  let destroyed = false;

  const cols = () => ids.map((id) => columns.get(id)).filter(Boolean);
  const live = () => cols().filter((c) => !c.broken);
  const lengthOf = (c) => (Number.isFinite(c.video.duration) ? c.video.duration : 0);
  const end = () => Math.max(0, ...live().map((c) => lengthOf(c) + c.wait));

  // ---- the controls
  const playBtn = button("Play", { kind: "primary small", onClick: () => toggle() });
  const range = h("input", { class: "rev-scrub", type: "range", min: 0, max: 0, step: "any", value: 0, attrs: { "aria-label": "Position in the takes" } });
  const timeEl = h("span", { class: "rev-time mono" });
  const speedBtns = SPEEDS.map((r) => button(`${r}x`, { small: true, onClick: () => setRate(r) }));
  const soundSeg = h("div", { class: "rev-seg", attrs: { role: "group", "aria-label": "Sound" } });
  const chips = h("div", { attrs: { role: "group", "aria-label": "Takes shown" } });
  const note = h("p", { class: "small muted" });
  const missing = h("p", { class: "small muted" });
  const grid = h("div", { class: "cmp-grid" });

  function reflect() {
    relabel(playBtn, playing ? "Pause" : "Play");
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
    tick();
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
    c.video.after(h("div", { class: "thumb placeholder rev-vmissing" }, "does not play"));
    tick();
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
    c.verdict = h("div", {});
    c.reports = reportsBlock(ctx, key, { title: "What Gemini lists", seek: (t) => { pause(); seek(t + c.wait); }, none: "No Gemini review of this take yet." });
    c.el = ruleItem(h("div", { class: "cmp-col" },
      c.head, h("div", {}, c.video), c.verdict,
      h("div", {}, c.reports.el, h("div", { class: "row wrap" }, reviewButton(ctx, key, nameOf(x))))), id, `Take ${x.take.n} of ${x.job.id}`);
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
      const x = list.find((y) => idOf(y) === c.id);
      if (!ids.includes(c.id) || !x || x.take.file.url !== c.url) drop(c);
    }
    if (!ids.includes(sound)) sound = ids[0];
    for (const id of ids) if (!columns.has(id)) columns.set(id, column(list.find((x) => idOf(x) === id)));
    const shown = cols();
    // in place already? a node that is moved loses its focus and stops playing
    if ([...grid.children].some((el, i) => !shown[i] || shown[i].el !== el) || grid.children.length !== shown.length) add(clear(grid), shown.map((c) => c.el));
    grid.style.setProperty("--cols", String(Math.max(1, shown.length)));

    const together = [...new Set(shown.map((c) => c.x.job))];
    const same = sharedStart(shown.map((c) => c.x.take));
    const latest = same ? Math.max(...same.at) : 0;
    shown.forEach((c, i) => { c.wait = same ? latest - same.at[i] : 0; });
    note.textContent = same && (together.length > 1 || shown.some((c) => c.wait)) ? `Lined up where ${same.shot} starts in each.` : together.length > 1 ? "Not lined up: each plays from its own start. They share no shot, or one of their shots has no time." : "";
    note.hidden = !note.textContent;

    clear(soundSeg);
    add(soundSeg, [...shown.map((c) => [c.id, together.length > 1 ? nameOf(c.x) : `Take ${c.x.take.n}`]), ["none", "None"]].map(([id, label]) => {
      const b = button(label, { small: true, onClick: () => setSound(id) });
      b.dataset.id = id;
      return b;
    }));
    paint();
    setSound(sound);
    seek(at);
  }

  function choose(id) {
    if (ids.includes(id)) {
      if (ids.length <= 2) return;
      ids = ids.filter((x) => x !== id);
    } else {
      if (ids.length >= MOST) return;
      ids = list.map(idOf).filter((x) => ids.includes(x) || x === id);
    }
    onChoose(ids);
    layout();
  }

  /** The words that change with the ledger: the chips, each take's name and its verdict. */
  function paint() {
    const several = new Set(list.map((x) => x.job.id)).size > 1;
    missing.textContent = without ? `${without === 1 ? "1 take has" : `${without} takes have`} no video here and cannot be shown.` : "";
    missing.hidden = !without;
    patch(chips, JSON.stringify([ids, list.map((x) => [idOf(x), x.take.verdict])]), () => h("div", { class: "rev-strip" }, list.map((x) => {
      const id = idOf(x);
      const on = ids.includes(id);
      return h("button", {
        class: `rev-chip${on ? " active" : ""}`, type: "button",
        title: on && ids.length <= 2 ? "Two takes stay shown: add another before taking this one away" : !on && ids.length >= MOST ? `At most ${MOST} at once: take one away first` : `${nameOf(x)}: ${verdictWords(x.take.verdict)}`,
        attrs: { "aria-pressed": String(on), "aria-disabled": String(on ? ids.length <= 2 : ids.length >= MOST) },
        on: { click: () => { choose(id); const again = chips.querySelector(`[data-id="${CSS.escape(id)}"]`); if (again) again.focus(); } },
        dataset: { id },
      }, h("span", { class: `dot ${verdictClass(x.take.verdict)}` }), several ? nameOf(x) : `take ${x.take.n}`);
    })));
    for (const c of cols()) {
      const { job: j, take } = c.x;
      patch(c.head, JSON.stringify([take.verdict, take.date, take.usd]), () => h("div", { class: "row wrap cmp-head" },
        h("a", { href: jobHref(ctx, "pick", j, take.n), title: "The take on its own, with its guide, notes and log" }, h("b", {}, `Take ${take.n}`), j.id === job.id ? "" : ` of ${j.id}`),
        pill(verdictClass(take.verdict), verdictWords(take.verdict)),
        h("span", { class: "small muted" }, [fmt.date(take.date), fmt.money(take.usd)].filter(Boolean).join(" · ")),
        c.size));
      if (!c.verdict.childElementCount) {
        add(c.verdict, h("div", { class: "row wrap" },
          ruleKey(button("Approve", { kind: "approve", onClick: () => rule("approve", c.x.job, c.x.take) }), "approve"),
          ruleKey(button("Reject", { kind: "reject", onClick: () => rule("reject", c.x.job, c.x.take) }), "reject")));
      }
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
    h("div", { class: "row rev-scrubrow" }, playBtn, button("Frame back", { small: true, onClick: () => step(-1) }), button("Frame forward", { small: true, onClick: () => step(1) }), range, timeEl),
    h("div", { class: "row wrap rev-opts" },
      h("div", { class: "rev-opt" }, h("span", { class: "faint small" }, "Speed"), h("div", { class: "rev-seg", attrs: { role: "group", "aria-label": "Speed" } }, speedBtns)),
      h("div", { class: "rev-opt" }, h("span", { class: "faint small" }, "Sound"), soundSeg),
      h("span", { class: "faint small" }, "Space plays, left and right step a frame, comma and full stop change speed. N and P choose a take, A approves it, R rejects it")));

  const el = h("div", { class: "cmp" },
    h("div", { class: "rev-head" }, h("div", { class: "row wrap" },
      h("h2", { class: "rev-job-title" }, `Takes of ${(job.shots || []).join(", ") || job.id}`),
      h("span", { class: "spacer" }),
      h("a", { class: "btn small", href: jobHref(ctx, "pick", job) }, "One take at a time"))),
    section("Side by side", {}, chips, missing, note, player.el, grid));
  layout();

  return {
    el, player,
    /** From the refetched takes: a verdict given, a take that came in or went, a review that landed. */
    update(nextJobs, nextJob) {
      job = nextJob;
      list = takesOfShots(nextJobs, job);
      without = everyTake(nextJobs, job).length - list.length;
      const next = stillShown(list, ids);
      const changed = next.join() !== ids.join() || cols().some((c) => (list.find((x) => idOf(x) === c.id) || c.x).take.file.url !== c.url);
      ids = next;
      for (const c of cols()) c.x = list.find((x) => idOf(x) === c.id) || c.x;
      if (changed) layout();
      else paint();
      for (const c of cols()) c.reports.reload();
    },
    /** N and P: the next or previous take shown becomes the one A and R act on. */
    step(dir) {
      const shown = cols();
      const i = shown.findIndex((c) => c.el.contains(document.activeElement));
      const to = i < 0 ? (dir > 0 ? 0 : shown.length - 1) : i + dir;
      if (!shown[to]) return dir > 0 ? "That is the last take shown." : "That is the first take shown.";
      shown[to].el.focus({ preventScroll: true });
      shown[to].el.scrollIntoView({ block: "nearest", inline: "nearest" });
      return null;
    },
  };
}
