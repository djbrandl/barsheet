// barsheet: Shoot (#/p/<world>/f/<film>/shoot[/<job>[/<take n>] | scene:<id> | shot:<id> | compare:<job> | test:<job>/<n>]).
// The scene's rows above choose a take. The page has the take on the left (run.js: one form of all it is made of) and a version of
// it on the right (take.js: its video, the notes, Gemini's facts), so a prompt is changed beside the video it is changed for. The
// bar holds the same five presses whatever the state; one that cannot act now is off, and its title says why.

import { readFilm, loadFilm } from "../filmdata.js";
import { h, add, clear, spinner, errorText, fmt } from "../ui.js";
import { setBar, press } from "../bar.js";
import { act, wordsOf } from "../icons.js";
import { S, hold, saveFirst } from "../shootstate.js";
import { columns, chooseFirst } from "../thing.js";
import { isIn } from "../kinds.js";
import { numberOf, titleOf } from "../names.js";
import { sceneOfShot, parseItem, jobAt, jobHref, listedJobs } from "../place.js";
import { runState, openRunPart, closeRunPart } from "./run.js";
import { showRun, showNoRun, formDirty, formBusy, formStands, updateTake, cancelTake } from "../takeform.js";
import { genBar, queueBar, paintStop, takeActs, loadQueue } from "../takebar.js";
import { loadRun } from "../takerun.js";
import { takeState, closeTakePart, showTake, showNoTake, showTest, showCompare, paintVersions, finalPress, asidePress, asksWords, versionActs, takeUp, rule, onKeyDown, onKeyUp } from "./take.js";
import { comparable } from "./compare.js";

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
      data: null, // the film's takes with their versions
      model: null, // the world's model: the library, and what each take sends
      aff: null, // what is out of date
      seq: 0, sel: null, itemKey: null, frame: null, barSig: null, focusKey: null, detail: null,
      pin: null, // the version shown: {job, n, newest: the take's newest then}; it stays until the director goes elsewhere or a newer one comes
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

  /** A and R: the version on the page is marked final, or set aside. false: versions side by side have their own. */
  rule: (verdict) => rule(verdict),

  /** The next or previous version, on into the next take. */
  step(dir) {
    if (!S || !S.data) return null;
    if (S.compare) return S.compare.view.step(dir);
    const { job, take } = S.sel;
    const all = listedJobs(S.data.jobs, job && job.id).flatMap((j) => arr(j.versions).map((v) => ({ job: j, n: v.n })));
    if (!all.length) return "No takes in this film yet.";
    const to = all[all.findIndex((x) => job && x.job.id === job.id && x.n === (take ? take.n : (nextVersion(job) || {}).n)) + dir];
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

/** The page's takes and model read again. A read that a later one overtakes is done when that one is: whoever waits for it then has what the
    page shows. */
function refetch() {
  const mine = S;
  if (!mine) return Promise.resolve();
  const seq = ++mine.seq;
  const reading = (async () => {
    const reads = readFilm(mine.project, mine.ctx.data, { film: mine.film });
    const [data, model] = await Promise.all([reads.takes, reads.model.catch(() => mine.model)]);
    if (S !== mine) return;
    if (seq !== mine.seq) {
      await mine.reading;
      return;
    }
    mine.data = data;
    mine.model = model;
    if (arr(data.symptoms).length) mine.symptoms = data.symptoms;
    render();
    readBehind();
  })();
  mine.reading = reading;
  return reading;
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
const waitsIn = (j) => arr(j.takes).find((t) => isIn(takeKey(j, t), "waits")) || null;
const waiting = (j) => waitsIn(j) !== null;
/** The version nothing was made of yet, after a change of the take: it has a number and no entry. */
const nextVersion = (j) => arr(j.versions).find((v) => v.take === null) || null;

function select() {
  const { jobs, tests } = S.data;
  const raw = S.ctx.item || (S.ctx.params || []).join("/") || "";
  if (raw !== S.itemKey) S.pin = S.noting = S.turning = null; // a fresh address: its version, or the one that waits, or the current one
  S.itemKey = raw;
  if (raw.startsWith("test:")) {
    const [name, n] = raw.slice(5).split("/");
    const log = tests.find((t) => t.job === name && (n === undefined || Number(t.take) === Number(n)));
    if (log) return { kind: "test", log };
  }
  const side = raw.startsWith("compare:") ? jobs.find((j) => j.id === raw.slice(8)) : null;
  if (side && comparable(S.data, side)) return { kind: "compare", job: side };
  const want = side ? { job: side.id } : parseItem(S.ctx); // no two videos to lay side by side: the take itself
  const held = S.pin && !want.job ? jobs.find((j) => j.id === S.pin.job) : null; // what is said of the take on the page leads to no other one by itself
  const at = held || jobAt(jobs, want, waiting);
  if (at === null) return { kind: "none", shot: want.shot || null, scene: want.scene || (sceneOfShot((S.ctx.data || {}).scenes, want.shot) || {}).id || null };
  const live = jobs.filter((j) => j.on_ladder && !j.archived);
  const job = at || live.find(waiting) || live.find((j) => !isIn(`job:${j.id}`, "in_cut")) || live[0] || jobs[0] || null;
  if (!job) return { kind: "none", shot: null, scene: null };
  const { takes } = job;
  if (S.pin && S.pin.job !== job.id) S.pin = null;
  const now = arr(job.versions).find((v) => v.current);
  const nth = (n) => takes.find((t) => t.n === n) || null;
  const newest = Math.max(0, ...takes.map((t) => t.n));
  const take = (want.n !== undefined && nth(want.n)) || (S.pin && (S.noting || S.turning || S.pin.newest === newest) && nth(S.pin.n)) || (now && now.take === null && want.n === now.n ? null : waitsIn(job) || (now && now.take !== null ? nth(now.take) : null)); // what waits for the director is seen first; the one with no video by its number
  S.pin = take ? { job: job.id, n: take.n, newest } : null;
  S.cameFrom = S.pin || S.cameFrom;
  if (take) takeUp(job, take);
  return { kind: "job", job, take, named: want.n !== undefined };
}

/** What a message to Claude is about: the take, or its version when the address names one. The rows light both. */
function announce() {
  const { sel } = S;
  let focus = null;
  if (sel.kind === "job") {
    const run = `job:${sel.job.id}`;
    focus = { view: "shoot", job: sel.job.id, ...(sel.take ? { take: sel.take.n } : {}),
      ...(sel.take && sel.named ? { label: `${numberOf(takeKey(sel.job, sel.take))} of ${numberOf(run)} (${sel.job.id})`, thread: takeKey(sel.job, sel.take) } : { label: `${numberOf(run)} (${sel.job.id})`, thread: run }) };
  } else if (sel.kind === "compare") focus = { view: "shoot", job: sel.job.id, label: `the versions of ${numberOf(`job:${sel.job.id}`)} (${sel.job.id}), side by side` };
  else if (sel.kind === "test") focus = { view: "shoot", job: sel.log.job, take: sel.log.take, label: `test ${sel.log.take} of ${sel.log.job}` };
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
  S.liveHost = h("div", { class: "run-live" }); // the video being made, and what became of the last press
  S.versionHost = h("div", {});
  S.takeHost = h("div", {});
  const cols = columns(S.runHost, h("div", {}, S.versionHost, S.liveHost, S.takeHost));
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
  paintVersions(sel.job, sel.take);
  if (sel.take) showTake(sel.job, sel.take);
  paintBar(); // a version with no video is said there, with its price as it is known
}

/** The tests of the log that belong to no take of the film, folded. */
function testsFold() {
  const { tests } = S.data;
  return arr(tests).length ? h("details", { class: "fold-p" }, h("summary", {}, `Tests outside the film's takes (${tests.length})`),
    tests.map((t) => h("p", {}, h("a", { class: "chip", href: `${jobHref(S.ctx, { id: `test:${t.job}` })}/${encodeURIComponent(t.take)}` }, `${t.job}, ${t.take}`), h("span", { class: "small muted" }, ` ${[t.passed ? "passed" : "", fmt.date(t.date)].filter(Boolean).join(", ")}`)))) : null;
}

// ----------------------------------------------------------------------------- the bar
/**
 * The bar of a take: the same presses in the same order and words whatever the state, and More in its own order. gen: genBar's
 * {off, go, title, state, going}; queue: queueBar's {off, go, title}; clash: the fields whose saved value changed under what was typed; ready: something is left to save; fin: finalPress's {off, onClick}; asks: what the version shown waits for; own, ver: {what: [words,
 * press, why it is off]} of the take and of its version. -> {state, buttons, more}.
 */
export function barFor({ gen, fin, aside = {}, queue = {}, dirty = false, busy = false, clash = [], ready = dirty, asks = "", own = {}, ver = {} }) {
  const update = act("update_take");
  const cancel = act("cancel");
  const none = "Nothing is changed in the form.";
  const form = busy ? "Saving." : dirty ? "" : none;
  const choose = dirty ? chooseFirst(clash) : "";
  const unsaved = choose || (dirty || busy ? saveFirst() : "");
  const off = gen.going ? gen.off : unsaved || gen.off;
  const x = { ...own, ...ver };
  return {
    state: gen.going ? gen.state : busy ? "Saving." : choose || (dirty ? `Not saved yet: ${update.words} keeps it, ${cancel.words} takes it back.` : gen.look ? gen.state : asks || gen.state),
    buttons: [
      { label: update, key: "update", disabled: Boolean(form) || !ready, title: form || (ready ? "" : choose) || "Saves everything changed on the left", onClick: updateTake },
      { label: cancel, key: "cancel", kind: "ghost", disabled: Boolean(form), title: form || "Takes back everything changed and not saved", onClick: cancelTake },
      { label: act("generate"), key: "generate", main: true, disabled: Boolean(off), title: off || gen.title || "", onClick: gen.go },
      { label: act("queue_take"), key: "queue", disabled: Boolean(unsaved || queue.off), title: unsaved || queue.off || queue.title || "", onClick: queue.go },
      { label: act("mark_final"), key: "final", disabled: Boolean(fin.off), title: fin.off || "This version goes into the cut. Key: A", onClick: fin.onClick },
      { label: act("aside"), key: "aside", disabled: Boolean(aside.off), title: aside.off || "This version is not the one: it leaves the cut and For you. The take and its other versions stay. Key: R", onClick: aside.onClick }],
    more: [x.write, x.length, x.file, x.review, x.rehearse, x.queue, x.own, x.workflow, x.comfy, x.compare, x.wrong, x.back, x.copy, x.anew, x.archive, x.remove, x.history, x.undo, x.remind].filter(Boolean),
  };
}

/** A label without its act: a menu sorts by acts, and this one has its own order. */
const plain = (label) => (label && label.act ? { ...label, act: undefined } : label);

function paintBar() {
  if (!S || !S.sel || S.sel.kind !== "job") return;
  const { job, take } = S.sel;
  if (!take) showNoTake(job);
  const gen = genBar(job);
  if (!gen) return;
  paintStop(gen);
  const b = barFor({ gen, fin: finalPress(job, take), aside: asidePress(job, take), queue: queueBar(job, gen), dirty: formDirty(), busy: formBusy(), ...formStands(), asks: asksWords(job, take), own: takeActs(job), ver: versionActs(job, take) });
  const also = formDirty() || formBusy() ? null : gen.also; // what the bar says of the form comes alone
  const sig = JSON.stringify([job.id, take && take.n, Boolean(also), typeof b.state === "string" ? b.state : [gen.sig || "", gen.off], b.buttons.map((x) => [x.disabled, x.title]), b.more.map((x) => [wordsOf(x[0]), x[2]]), job.prompt && job.prompt.v, job.pictures, job.shots, job.duration_s, job.target, job.takes.length, job.archived]);
  if (sig === S.barSig) return;
  S.barSig = sig;
  const about = `job:${job.id}`;
  const ask = () => S.ctx.askAi(about, titleOf(about), { fields: S.pane && S.pane.F ? S.pane.F.fields() : [], title: "this take" });
  setBar({ of: `${job.id}/${take ? take.n : ""}`, state: also ? h("span", {}, b.state, b.state ? " " : null, also) : b.state, others: b.buttons.map((x) => (x.main ? press(x, true) : x)), ask, what: "this take", more: b.more.map(([words, go, off]) => [plain(words), go, off]) });
}
