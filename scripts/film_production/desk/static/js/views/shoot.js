// barsheet: Shoot (#/p/<world>/f/<film>/shoot[/<job>[/<take n>] | scene:<id> | shot:<id> | compare:<job> | test:<job>/<n>]).
// The scene's rows above choose a run or a take of it. The page has the run on the left (run.js: its prompt, what it sends, its
// settings) and what it gave on the right (take.js: the take, its notes, Gemini's facts), so a prompt is changed beside
// the take it is changed for. One bar holds both: the verdict while a take waits for one, the next take otherwise.

import { readFilm, loadFilm } from "../filmdata.js";
import { h, add, clear, spinner, errorText, fmt } from "../ui.js";
import { setBar } from "../bar.js";
import { wordsOf } from "../icons.js";
import { S, hold } from "../shootstate.js";
import { columns } from "../thing.js";
import { isIn } from "../kinds.js";
import { numberOf } from "../names.js";
import { sceneOfShot, parseItem, jobAt, jobHref, listedJobs } from "../place.js";
import { runState, openRunPart, closeRunPart, showRun, showNoRun, runBar, runMore, loadRun, loadQueue } from "./run.js";
import { takeState, closeTakePart, showTake, showNoTake, showTest, showCompare, takeBar, takeMore, takeUp, rule, onKeyDown, onKeyUp } from "./take.js";
import { takesOfShots } from "./compare.js";

const DEFAULT_FPS = 24;
const arr = (x) => (Array.isArray(x) ? x : []);
const takeKey = (job, take) => `take:${job.id}/${take.n}`;

function fpsOf(ctx) {
  const d = ctx.data || {};
  const f = Number(((arr(d.films).find((x) => x.id === (ctx.film || d.film)) || d).format || {}).fps);
  return f > 0 && f <= 240 ? f : DEFAULT_FPS;
}

export default {
  async mount(el, ctx) {
    const mine = {
      root: el, ctx, project: ctx.project, film: ctx.film || null, fps: fpsOf(ctx),
      data: null, // the film's runs with their takes
      model: null, // the world's model: the library, and what each run sends
      aff: null, // what is out of date
      seq: 0, sel: null, itemKey: null, frame: null, barSig: null, focusKey: null, detail: null,
      pin: null, // the take shown for a run whose address names none: {job, n, of (how many it had)}
      render, paintBar, refetch,
      ...runState(), ...takeState(),
    };
    hold(mine);
    el.classList.add("framed");
    openRunPart();
    add(el, spinner());
    let data;
    try {
      const reads = readFilm(ctx.project, ctx.data, { film: mine.film });
      [data, mine.model] = await Promise.all([reads.takes, reads.model.catch(() => null)]);
    } catch (e) {
      if (S === mine) add(clear(el), h("div", { class: "banner red" }, errorText(e)));
      return;
    }
    if (S !== mine) return;
    mine.data = data;
    mine.symptoms = arr(data.symptoms);
    add(clear(el), (mine.detail = h("div", { class: "stage" })));
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("keyup", onKeyUp);
    render();
    loadRun();
    loadQueue();
    readBehind();
  },

  async update(ctx) {
    if (!S) return;
    const moved = ctx.item !== S.ctx.item;
    S.ctx = ctx;
    S.fps = fpsOf(ctx);
    if (!S.data) return; // the first read failed or has not finished: nothing is on screen to patch
    if (moved) render(); // from what is held; the read below brings it up to date
    loadRun();
    await refetch();
    if (S && S.rev) S.rev.reports.reload(); // a review that came in; the comparison reads its own
  },

  /** A and R: the take on the page is used, or set aside. false: the takes side by side have their own. */
  rule: (verdict) => rule(verdict),

  /** The next or previous take, on into the next run; a run with no take yet is a stop too. */
  step(dir) {
    if (!S || !S.data) return null;
    if (S.compare) return S.compare.view.step(dir);
    const { job, take } = S.sel;
    const all = listedJobs(S.data.jobs, job && job.id).flatMap((j) => (j.takes.length ? j.takes.map((t) => ({ job: j, n: t.n })) : [{ job: j }]));
    if (!all.length) return "No runs in this film yet.";
    const to = all[all.findIndex((x) => job && x.job.id === job.id && x.n === (take ? take.n : undefined)) + dir];
    if (!to) return `That is the ${dir > 0 ? "last" : "first"} one.`;
    S.ctx.navigate(jobHref(S.ctx, to.job, to.n));
    return null;
  },

  unmount() {
    document.removeEventListener("keydown", onKeyDown);
    document.removeEventListener("keyup", onKeyUp);
    if (S) {
      closeRunPart(true);
      closeTakePart();
    }
    hold(null);
  },
};

async function refetch() {
  const mine = S;
  if (!mine) return;
  const seq = ++mine.seq;
  const reads = readFilm(mine.project, mine.ctx.data, { film: mine.film });
  const [data, model] = await Promise.all([reads.takes, reads.model.catch(() => mine.model)]);
  if (S !== mine || seq !== mine.seq) return;
  mine.data = data;
  mine.model = model;
  if (arr(data.symptoms).length) mine.symptoms = data.symptoms;
  render();
  readBehind();
}

/** What is out of date, for the line that says a prompt is behind its shots; the page does not wait for it. */
async function readBehind() {
  const mine = S;
  if (!mine || !mine.ctx.data) return;
  const F = await loadFilm(mine.project, mine.ctx.data, { film: mine.film }).catch(() => null);
  if (S !== mine || !F) return;
  mine.aff = F.aff;
  paintBar();
}

// ----------------------------------------------------------------------------- what is on the page
const waiting = (j) => arr(j.takes).some((t) => isIn(takeKey(j, t), "waits"));

function select() {
  const { jobs, tests } = S.data;
  const raw = S.ctx.item || (S.ctx.params || []).join("/") || "";
  if (raw !== S.itemKey) S.pin = S.noting = S.turning = null; // a fresh address: its take, or the one that waits
  S.itemKey = raw;
  if (raw.startsWith("test:")) {
    const [name, n] = raw.slice(5).split("/");
    const log = tests.find((t) => t.job === name && (n === undefined || Number(t.take) === Number(n)));
    if (log) return { kind: "test", log };
  }
  const side = raw.startsWith("compare:") ? jobs.find((j) => j.id === raw.slice(8)) : null;
  if (side && takesOfShots(jobs, side).length > 1) return { kind: "compare", job: side };
  const want = side ? { job: side.id } : parseItem(S.ctx); // fewer than two takes with a video: the run itself
  const at = jobAt(jobs, want, waiting);
  if (at === null) return { kind: "none", shot: want.shot || null, scene: want.scene || (sceneOfShot((S.ctx.data || {}).scenes, want.shot) || {}).id || null };
  const live = jobs.filter((j) => j.on_ladder);
  const job = at || live.find(waiting) || live.find((j) => !isIn(`job:${j.id}`, "in_cut")) || live[0] || jobs[0] || null;
  if (!job) return { kind: "none", shot: null, scene: null };
  const { takes } = job;
  if (S.pin && (S.pin.job !== job.id || (S.pin.of !== takes.length && !S.noting && !S.turning))) S.pin = null; // a new take came: it is the one to look at
  const take = (want.n !== undefined && takes.find((t) => t.n === want.n)) || (S.pin && takes.find((t) => t.n === S.pin.n))
    || takes.findLast((t) => isIn(takeKey(job, t), "waits")) || takes.find((t) => isIn(takeKey(job, t), "in_cut")) || takes[takes.length - 1] || null;
  S.pin = take ? { job: job.id, n: take.n, of: takes.length } : null;
  S.cameFrom = S.pin;
  if (take) takeUp(job, take);
  return { kind: "job", job, take, named: want.n !== undefined };
}

/** What a message to Claude is about: the run, or its take when the address names one. The rows light both. */
function announce() {
  const { sel } = S;
  let focus = null;
  if (sel.kind === "job") {
    const run = `job:${sel.job.id}`;
    focus = { view: "shoot", job: sel.job.id, ...(sel.take ? { take: sel.take.n } : {}),
      ...(sel.take && sel.named ? { label: `take ${sel.take.n} of ${sel.job.id}`, thread: takeKey(sel.job, sel.take) } : { label: `the job ${sel.job.id}`, thread: run }) };
  } else if (sel.kind === "compare") focus = { view: "shoot", job: sel.job.id, label: `the takes of ${sel.job.id}, side by side` };
  else if (sel.kind === "test") focus = { view: "shoot", job: sel.log.job, take: sel.log.take, label: `test take ${sel.log.take} of ${sel.log.job}` };
  const key = focus ? JSON.stringify(focus) : "";
  if (key === S.focusKey) return;
  S.focusKey = key;
  if (focus) S.ctx.setFocus(focus);
}

/** The page's two halves are built once and patched; another sort of page takes their place. */
function frame(kind) {
  if (S.frame === kind) return;
  closeRunPart();
  closeTakePart();
  S.frame = kind;
  S.barSig = null;
  delete S.detail.dataset.sig;
  clear(S.detail);
  if (kind !== "job") return;
  S.runHost = h("div", { class: "run-left" });
  S.liveHost = h("div", { class: "run-live" }); // the take being made, and what became of the last press
  S.takeHost = h("div", {});
  const cols = columns(S.runHost, h("div", {}, S.liveHost, S.takeHost));
  cols.classList.add("shoot");
  add(S.detail, cols);
}

function render() {
  if (!S || !S.data) return;
  const sel = S.sel = select();
  announce();
  frame(sel.kind);
  if (sel.kind === "none") return void showNoRun(sel, testsFold());
  if (sel.kind === "test") return void showTest(sel.log, testsFold());
  if (sel.kind === "compare") return void showCompare(sel.job);
  showRun(sel.job);
  if (sel.take) showTake(sel.job, sel.take);
  else showNoTake(sel.job);
  paintBar();
}

/** The takes of the log that belong to no run of the film, folded. */
function testsFold() {
  const { tests } = S.data;
  return arr(tests).length ? h("details", { class: "fold-p" }, h("summary", {}, `Tests outside the film's runs (${tests.length})`),
    tests.map((t) => h("p", {}, h("a", { class: "chip", href: `${jobHref(S.ctx, { id: `test:${t.job}` })}/${encodeURIComponent(t.take)}` }, `${t.job}, take ${t.take}`), h("span", { class: "small muted" }, ` ${[t.passed ? "passed" : "", fmt.date(t.date)].filter(Boolean).join(", ")}`)))) : null;
}

// ----------------------------------------------------------------------------- the bar
/**
 * One bar for a run and the take beside it. A take that waits asks for its verdict first; a prompt being typed, a take being
 * turned down or a take being made is finished first; else the next take, or the way on when nothing is left to do here.
 * R: runBar's {state, main, mends, extra, only (nothing else now), going}; T: takeBar's {state, main, others, next, only}.
 */
export function barFor(R, T) {
  const start = R.main ? [R.main] : [];
  const [mend = null, ...mends] = arr(R.mends);
  const extra = [...mends, R.rehearse, ...arr(R.extra)];
  if (T && T.only) return { state: T.state, main: T.main, others: T.others, over: [] };
  if (R.only) return { state: R.state, main: R.main, others: arr(R.others), over: [] };
  if (!T) return { state: R.state, main: R.main, others: [mend, R.rehearse, R.own].filter(Boolean).slice(0, 2), over: [mend && R.rehearse ? R.own : null, ...extra] };
  if (T.rehearsal) { // it is watched, not chosen: told what to change and made again, until it goes to the run it rehearses
    if (R.going) return { state: R.state, main: null, others: [T.tell, ...arr(R.others)], over: [T.carry, T.pin, ...extra] };
    const [main, second] = R.fresh && R.main ? [R.main, T.carry] : [T.carry, R.main];
    return { state: R.state, main, others: [T.tell, second].filter(Boolean), over: [mend, T.pin, T.use, R.own, ...extra] };
  }
  if (R.going) return { state: R.state, main: T.is === "waits" ? T.use : null, others: [T.pin, ...(T.is === "waits" ? [T.aside] : []), ...arr(R.others)], over: [R.own, ...extra] };
  if (T.is === "waits") return { state: R.state, main: T.use, others: [T.pin, T.aside, ...start], over: [mend, R.own, ...extra] };
  if (R.watch) return { state: R.state, main: R.watch, others: [T.pin, ...start], over: [mend, R.own, ...extra] };
  if (T.is === "in_cut") return { state: R.state, main: T.next || T.cut, others: [T.pin, mend, ...start].filter(Boolean), over: [T.aside, R.own, ...extra] };
  if (T.is === "failed" || T.is === "aside") return { state: R.state, main: R.main, others: [T.is === "aside" ? T.use : null, mend].filter(Boolean), over: [T.next, T.pin, R.own, ...extra] };
  return { state: R.state, main: T.next || T.use, others: [...(T.next ? [T.use] : [T.pin]), ...start], over: [T.next ? T.pin : null, T.aside, mend, R.own, ...extra] };
}

function paintBar() {
  if (!S || !S.sel || S.sel.kind !== "job") return;
  const { job, take } = S.sel;
  const R = runBar(job);
  if (!R) return;
  const T = take ? takeBar(job, take) : null;
  const b = barFor(R, T);
  const others = arr(b.others);
  const onBar = new Set([b.main, ...others].filter(Boolean).map((x) => wordsOf(x.label)));
  const fresh = (rows) => rows.filter((r) => r && !onBar.has(wordsOf(r[0]))); // what stands on the bar is not said again in its menu
  const over = arr(b.over).filter(Boolean);
  const words = (x) => [x.label, x.href, !!x.disabled];
  const sig = JSON.stringify([job.id, R.sig, typeof b.state === "string" ? b.state : "", b.main && words(b.main), others.map((x) => (x.key === "note" ? "note" : words(x))), over.map(words), T && [T.is, T.sig], job.takes.length, job.prompt && job.prompt.v]);
  if (sig === S.barSig) return;
  S.barSig = sig;
  const row = (x) => [x.label, x.onClick || (() => S.ctx.navigate(x.href))];
  setBar({ state: b.state, main: b.main, others, what: "this run and its take", more: [
    ...(take ? [{ head: numberOf(takeKey(job, take)) }, ...over.filter((x) => x.of === "take").map(row), ...fresh(takeMore(job, take))] : []),
    { head: numberOf(`job:${job.id}`) }, ...over.filter((x) => x.of !== "take" && !x.disabled).map(row), ...fresh(runMore(job))] });
  if (S.rev) S.rev.noteBtn = [...document.querySelectorAll("#bar [data-key]")].find((x) => x.dataset.key === "bar:note") || null;
}
