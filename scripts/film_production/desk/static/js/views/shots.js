// barsheet: Runs (#/p/<world>/f/<film>/shots[/<job> | scene:<id> | shot:<id>]). The scene's rows above choose a run; the page
// under them is that run: its prompt, changed where it is read, and beside it what it is made from, its model, its length
// and the pictures it sends. Starting it, and whatever stands before that, is in the bar. The takes it gives are watched on Pick.

import { api, ApiError } from "../api.js";
import { h, add, clear, fmt, button, field, spinner, toast, attempt, modal, promptDialog, errorText, refusalWords, lightbox, openFile } from "../ui.js";
import { icon } from "../icons.js";
import { activityItem, undoItem } from "../activity.js";
import { openJobForm, openJobAdd, openFlagAdd } from "../forms.js";
import { packagePanel } from "../panels.js";
import { versionMenu } from "../verdicts.js";
import { runPanel, quoteFacts, sendsRows, timeRow, budgetRow, budgetOver, paidRow, routeWords } from "../runs.js";
import { stepHref, QUEUE_HREF } from "../nav.js";
import { carrierOf, sceneOfShot } from "../place.js";
import { continuityLines } from "../continuity.js";
import { askDraft } from "../routines.js";
import { setBar, afterSave, note, briefMessage, fillMessage, catchUp } from "../bar.js";
import { onPath } from "../path.js";
import { redraw, props, madeBy, whoKey, nameHead, links, chipList, plainHead, columns } from "../thing.js";
import { copyItem, removeItem, spentStays } from "../things.js";
import { openByHand } from "../byhand.js";
import { ownVideo, openOwnVideo } from "../ownvideo.js";
import { loraStack, sendLoras } from "../looks.js";
import { tipsOf, setTips, dropTips, onTips } from "../tips.js";
import { titleOf, shortTitle, inWords, known, say } from "../names.js";
import { loadFilm } from "../filmdata.js";
import { MODELS } from "../words.js";

const RESOLUTIONS = ["480p", "720p", "1080p"];
const PRICE_DEBOUNCE_MS = 400;

let S = null; // the state of the mounted view; null while unmounted
const TYPED = new Map(); // typedKey -> a prompt typed and not saved: a prompt is written for one model
const typedKey = (job) => `${S.project}\n${job.id}\n${job.target}`;
const AWAITED = new Map(); // "<project>\n<job>" -> the version Claude was asked to rewrite: the next one is shown with what it changed

const enc = encodeURIComponent;
const arr = (x) => (Array.isArray(x) ? x : []);

// ----------------------------------------------------------------------------- shared with Pick
/** The verdict's class for a pill or a dot. */
export function verdictClass(v) {
  const s = String(v || "").toLowerCase();
  if (s.startsWith("approv")) return "approved";
  if (s.startsWith("reject")) return "rejected";
  if (s === "superseded" || s === "retired") return s;
  if (s === "" || s === "pending") return "pending";
  return "none"; // a word this view does not know: grey, shown as written
}

export function verdictWords(v) {
  const c = verdictClass(v);
  if (c === "pending") return "waiting on you";
  return c === "none" ? String(v) : c;
}

/** Rebuild `box` only when `sig` differs from the last build, so a refresh does not disturb focus. */
export function patch(box, sig, build) {
  if (box.dataset.sig === sig) return;
  box.dataset.sig = sig;
  clear(box);
  const content = build();
  if (content) add(box, content);
}

/** What the address names: a job (and take), [jid] or [jid, n], also job:<jid> or take:<jid>/<n>; or scene:<id>, shot:<id>. */
export function parseItem(ctx) {
  const raw = ctx.item || (Array.isArray(ctx.params) ? ctx.params.join("/") : "") || "";
  const it = String(raw).replace(/^(job|take):/, "");
  if (!it) return {};
  const place = /^(scene|shot):(.+)$/.exec(it);
  if (place) return { [place[1]]: place[2] };
  const [job, n] = it.split("/");
  return { job: job || undefined, n: n !== undefined && n !== "" && Number.isFinite(Number(n)) ? Number(n) : undefined };
}

/** A step's address for a job (and a take), in the film on screen, else the job's own film. */
export function jobHref(ctx, step, job, n) {
  const film = ctx.film || (job && job.film) || null;
  const base = stepHref(ctx.project, film, step, job ? job.id : null);
  return n !== undefined && n !== null ? `${base}/${enc(n)}` : base;
}

/** The jobs of the film scene by scene: those that carry its shots and the open replacements, and `on` (the one on
 * screen) even when a newer one took over from it: what N and P go through. */
export function listedJobs(jobs, on) {
  const order = [...new Set(jobs.map((j) => j.scene))];
  return order.flatMap((sid) => jobs.filter((j) => j.scene === sid && (j.on_ladder || j.id === on)));
}

/** The job an address stands for: the one it names, the one that carries its shot, or its scene's first (`first`: which
 * of them comes before the rest). null when that shot or scene has none; undefined when the address names no place. */
export function jobAt(jobs, want, first = () => true) {
  if (want.shot) return carrierOf(jobs, want.shot);
  if (want.scene) {
    const mine = jobs.filter((j) => j.scene === want.scene && j.on_ladder);
    return mine.find((j) => !j.replaces && first(j)) || mine.find(first) || mine[0] || null;
  }
  return want.job ? jobs.find((j) => j.id === want.job) : undefined;
}

/** What the job itself has against a run: the same failure twice, each locked lock its prompt lacks, each real design with no source picture. */
const against = (job) => [...(job.same_failure || []), ...(job.lock_notices || []), ...(job.real_notices || [])];

/** The job's notices: the same failure twice, each locked lock its prompt lacks, and each real design with no source picture. Never a gate. */
export function noticesView(job) {
  const lines = against(job);
  return lines.length ? h("div", { class: "banner amber rev-notices", attrs: { role: "status" } }, lines.map((l) => h("div", {}, l))) : null;
}

/** The prompt of a run is being rewritten by Claude: when the new version is there, Runs shows what it changed. */
export function awaitRewrite(project, job) {
  AWAITED.set(`${project}\n${job.id}`, job.prompt ? job.prompt.v : "");
}

function rewrite(job) {
  awaitRewrite(S.project, job);
  S.ctx.discuss("project", "The world's conversation", { mode: "do", send: true, text: (job.prompt && job.prompt.v ? briefMessage : fillMessage)(job.id, job.target) });
}

/** The press that ties a run to its brief: {label, first, onClick}, when it does not send some of its shots' pictures, or its
    prompt leaves out a picture, a shot or spoken words; null when nothing is missing. `mend`: the prompt breaks its model's guide. */
function mendOf(job, mend = false) {
  const { unsent = [], unnamed = [], unsaid = [] } = job.pictures || {};
  const has = !!(job.prompt && job.prompt.v);
  if (!has || (!unsent.length && !unnamed.length && !unsaid.length && !mend)) {
    if (has || !unsent.length) return null;
  }
  return {
    label: unsent.length ? "Send its pictures" : unnamed.length ? "Have Claude name the pictures" : "Have Claude fix the prompt",
    icon: unsent.length ? "assets" : "claude", first: !!(unsent.length || unnamed.length),
    onClick: async (e) => {
      const b = e.currentTarget;
      b.disabled = true;
      if (unsent.length) {
        const res = await attempt(() => api.set(S.project, { op: "job.ref.fill", scene: job.scene, id: job.id }));
        if (!res) { b.disabled = false; return; }
        afterSave(S.ctx, res, "Saved. It sends the pictures of its shots now.");
      }
      if (has) rewrite(job);
      if (S) await afterWrite(S.project);
    },
  };
}

// ----------------------------------------------------------------------------- mount / update / unmount
export default {
  async mount(el, ctx) {
    const mine = {
      root: el,
      ctx,
      project: ctx.project,
      film: ctx.film || null,
      data: null,
      seq: 0,
      sel: null,
      openFolds: new Set(), // the folds of the page left open
      model: null, // the world's model: the library, and what each run sends
      aff: null, // what is out of date
      queueRows: null, // the run queue, once read
      barSig: null,
      jobKey: null,
      pane: null,
      focusKey: null,
      priceTimer: 0,
      priceSeq: 0,
      detail: null,
      tk: null, // the "A new take" state of the job on screen; dropped with the job, quote included
      runStatus: null, // the last answer of api.run, shared by every job of this project
      runError: null,
      runSeq: 0,
      runTimer: 0,
      sawRunning: new Set(), // run ids seen going on this page: only those report their new take when they finish
      finished: new Set(),
      dismissed: new Set(),
      startedTake: null,
      resuming: null,
      clearing: false,
      typedIds: {}, // what the director typed as a request's id, by "job/take"
    };
    el.classList.add("framed");
    S = mine;
    mine.deaf = onTips((project, job) => { if (S === mine && project === mine.project && mine.jobKey === job) paintTips(); });
    add(el, spinner());
    let data;
    try {
      [data, mine.model] = await Promise.all([api.takes(ctx.project, mine.film), api.model(ctx.project, mine.film).catch(() => null)]);
    } catch (e) {
      if (S !== mine) return;
      add(clear(el), h("div", { class: "banner red" }, errorText(e)));
      return;
    }
    if (S !== mine) return;
    mine.data = data;
    add(clear(el),
      (mine.detail = h("div", { class: "stage" })));
    render();
    loadRun();
    loadQueue();
    readBehind();
  },

  async update(ctx) {
    if (!S) return;
    const moved = ctx.item !== S.ctx.item;
    S.ctx = ctx;
    if (!S.data) return; // the first fetch failed or has not finished: nothing is on screen to patch
    if (moved) render(); // from what is held; the refetch below brings it up to date
    loadRun();
    await refetch();
  },

  /** The next or previous job of the film. */
  step(dir) {
    if (!S || !S.data) return null;
    const { job } = resolveSelection();
    const jobs = listedJobs(S.data.jobs, job && job.id);
    const to = jobs[jobs.findIndex((j) => job && j.id === job.id) + dir];
    if (!to) return jobs.length ? `That is the ${dir > 0 ? "last" : "first"} run.` : "No runs in this film yet.";
    S.ctx.navigate(jobHref(S.ctx, "shots", to));
    return null;
  },

  unmount() {
    if (S) {
      S.deaf();
      clearTimeout(S.priceTimer);
      clearTimeout(S.runTimer);
      clearTake();
      if (S.pane && S.pane.local) S.pane.local.stop();
    }
    S = null;
  },
};

async function refetch() {
  const mine = S;
  if (!mine) return;
  const seq = ++mine.seq;
  const [data, model] = await Promise.all([api.takes(mine.project, mine.film), api.model(mine.project, mine.film).catch(() => mine.model)]);
  if (S !== mine || seq !== mine.seq) return;
  mine.data = data;
  mine.model = model;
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
  renderBar();
}

/**
 * The server's answer to "can this job run, and how" (runs engine, run_view): {kind: paid|local|null, route, why_not}.
 * A why_not means it cannot run, whatever the kind.
 */
function runOf(job) {
  return job.run || { kind: null, route: null, why_not: null };
}

/** After a write: redraw the shell around the view, then refetch the takes and patch. */
async function afterWrite(project) {
  const mine = S;
  if (!mine || mine.project !== project) return;
  try {
    await mine.ctx.refreshProject();
  } catch (e) {
    toast(errorText(e), "error");
  }
  try {
    await refetch();
  } catch (e) {
    toast(errorText(e), "error");
  }
}

// ----------------------------------------------------------------------------- selection
function resolveSelection() {
  const { jobs } = S.data;
  const want = parseItem(S.ctx);
  const at = jobAt(jobs, want);
  if (at === null) return { kind: "none", shot: want.shot || null, scene: want.scene || (sceneOfShot((S.ctx.data || {}).scenes, want.shot) || {}).id || null };
  const job = at || jobs.find((j) => j.on_ladder) || jobs[0] || null;
  return job ? { kind: "job", job } : { kind: "none", shot: null, scene: null };
}

function announceFocus() {
  const { sel } = S;
  const focus = sel.kind === "job" ? { view: "shots", job: sel.job.id, label: `the job ${sel.job.id}`, thread: `job:${sel.job.id}` } : null;
  const key = focus ? JSON.stringify(focus) : "";
  if (key === S.focusKey) return;
  S.focusKey = key;
  if (focus) S.ctx.setFocus(focus);
}

function render() {
  S.sel = resolveSelection();
  renderDetail();
  announceFocus();
}

// ----------------------------------------------------------------------------- the run on the page
const thread = (job) => `job:${job.id}`;
const hrefOf = (step, item) => stepHref(S.project, S.film, step, item);
const modelJob = (job) => arr(S.model && S.model.scenes).flatMap((x) => arr(x.jobs)).find((x) => x.id === job.id) || null;
const entryOf = (id) => arr(S.model && S.model.library).find((x) => x.id === id) || null;
const seconds = (x) => (typeof x === "number" ? `${Number(x.toFixed(2))} s` : "");

/** What a picture is called: whom or where it shows, else the start of its own words. */
export function pictureName(e) {
  if (!e) return "a picture that is gone";
  const of = [...arr(e.cast), ...arr(e.locations)].join(", ");
  const words = String(e.about || e.id);
  return of || (words.length > 46 ? `${words.slice(0, 44).trimEnd()}...` : words);
}

function renderNone(sel) {
  resetPane();
  const scenes = arr(S.ctx.data && S.ctx.data.scenes);
  const scene = sel.scene ? scenes.find((s) => s.id === sel.scene) : scenes.find((s) => s.shots > 0); // in the film's order
  const name = sel.shot ? titleOf(`shot:${sel.shot}`) : scene ? titleOf(`scene:${scene.id}`) : "No scenes yet";
  onPath(scene ? [[titleOf(`scene:${scene.id}`), hrefOf("storyboard", scene.id)], ...(sel.shot ? [[name]] : [])] : [["Runs"]]);
  const shots = scene && scene.shots;
  redraw(S.detail, ["none", name, shots, sel.shot], () => columns(h("div", {}, plainHead(name),
    h("p", { class: "muted" }, sel.shot ? "No run films this shot yet. A run sends one prompt and its pictures to a video model, and gives takes back."
      : shots ? "No runs yet. A run films some or all of the scene's shots in one go: it sends one prompt and its pictures to a video model, and gives takes back."
        : "It has no shots yet, so there is nothing to film. Its shots are made on the Storyboard."))));
  const open = { label: "Add a run", icon: "add", onClick: () => openJobAdd(S.ctx, scene ? scene.id : null, (jid) => S && S.ctx.navigate(jobHref(S.ctx, "shots", { id: jid })), sel.shot ? [sel.shot] : undefined) };
  setBar(!shots ? { main: { label: "Go to the storyboard", href: hrefOf("storyboard", scene ? scene.id : null) } }
    : sel.shot ? { main: open } : { main: { label: "Have Claude write a run", icon: "claude", onClick: () => askDraft(S.ctx, "scenes-to-prompt", scene.id) }, others: [open] });
}

function renderDetail() {
  const { sel } = S;
  if (sel.kind === "none") return renderNone(sel);
  const { job } = sel;
  const runSig = JSON.stringify([runOf(job), runOf(job).kind === "local" ? job.pictures : null]); // a local render that sends other pictures is checked again
  if (S.jobKey !== job.id || S.pane.runSig !== runSig) buildJobPane(job, runSig);
  const P = S.pane;
  onPath([[titleOf(`scene:${job.scene}`), hrefOf("storyboard", job.scene)], [titleOf(thread(job))]]);
  const rev = S.ctx.data ? S.ctx.data.rev : null;
  if (rev !== P.pkgRev) {
    P.pkgRev = rev;
    P.pkg.reload();
    if (S.tk) S.tk.facts = null; // the ledger moved: what the take would send is read again
    if (P.local && ["ready", "refused"].includes(P.local.now().phase)) P.local.prepare();
  }
  // the run's own facts moved (its model, quality or prompt changed here): the server is asked again whether and how it runs
  const jobKey = JSON.stringify([job.grade, job.run, job.prompt, job.pictures, job.settings, job.duration_s, job.guide && job.guide.name, job.takes.length]);
  if (jobKey !== P.jobFacts) {
    if (P.jobFacts !== undefined && S.tk) S.tk.facts = S.tk.quote = S.tk.refused = null;
    P.jobFacts = jobKey;
  }
  const m = modelJob(job);
  redraw(P.right, [titleOf(thread(job)), titleOf(`scene:${job.scene}`), job.shots.map((id) => shortTitle(`shot:${id}`)), job.made, job.target, job.settings, job.duration_s, job.grade, job.history, job.replaces, job.carries_on,
    job.guide && [job.guide.name, job.guide.exists], m && m.refs, arr(m && m.refs).map((r) => pictureName(entryOf(r.ref))), job.takes.map((t) => [t.n, titleOf(`take:${job.id}/${t.n}`)])], () => rightView(job, m));
  if (P.kind === "own") {
    paintOwn(job);
    return void renderBar();
  }
  paintPrompt(job);
  paintTips();
  patch(P.locks, JSON.stringify([job.locks || [], job.continuity]), () => locksView(job));
  if (P.cap) patch(P.cap, JSON.stringify([job.cap, job.spend]), () => capView(job));
  patch(P.count, JSON.stringify([job.takes.length, S.data.caps]), () => countLine(job, S.data.caps));
  renderTake();
}

function resetPane() {
  clearTimeout(S.priceTimer);
  clearTake();
  if (S.pane && S.pane.local) S.pane.local.stop();
  S.jobKey = null;
  S.pane = null;
  S.barSig = null;
}

/** A fold of the page; which are open holds from run to run. */
function fold(title, ...body) {
  const open = S.openFolds;
  return h("details", { class: "fold-p", open: open.has(title), on: { toggle: (e) => { if (e.target === e.currentTarget) open[e.currentTarget.open ? "add" : "delete"](title); } } },
    h("summary", {}, title), body);
}

/** The page of one run. The server's run.kind picks what starts it: the local render, the paid take, or its reason why not. */
function buildJobPane(job, runSig) {
  const run0 = runOf(job);
  const kind = run0.why_not ? null : run0.kind; // the server's reason stands for the press whenever it gives one
  resetPane();
  S.jobKey = job.id;
  delete S.detail.dataset.sig;
  const P = { runSig, kind, live: h("div", {}), right: h("div", {}), locks: h("div", {}), count: h("div", {}), sends: h("div", {}), cap: null, head: h("div", {}), text: h("div", { class: "prompt-room" }) };
  P.out = h("div", { class: "fm-out" });
  P.pkg = packagePanel(S.ctx, job.id, P.out);
  P.pkgRev = S.ctx.data ? S.ctx.data.rev : null;
  S.pane = P;
  if (kind === "own") {
    P.own = ownVideo(S.ctx, job, () => finishRun());
    add(clear(S.detail), columns(h("div", { class: "run-left" }, P.head, P.own.el), h("div", {}, P.right)));
    return;
  }
  buildPrompt(job, P);
  let sends = [P.sends];
  if (kind === "local") {
    P.local = runPanel(S.ctx, { kind: "local", item: job.id, page: { facts: P.sends, changed: () => S && S.pane === P && P.local && renderBar() } });
    add(P.live, P.local.el);
  } else if (kind === "paid") sends = paidSection(job, P);
  if (kind !== "paid") add(P.live, P.earlier = h("div", {})); // paid requests from before the run was changed to this
  add(clear(S.detail), columns(
    h("div", { class: "run-left" }, P.live, P.head, P.text),
    h("div", {}, P.right,
      kind ? fold("Exactly what is sent", sends) : null,
      fold("What must stay the same", P.locks),
      fold("Other models, and the package", P.out, P.pkg.el, P.count))));
  if (P.price) P.price();
}

/** What stands over the drop box of a run whose takes are the director's own files. */
function paintOwn(job) {
  redraw(S.pane.head, [job.earlier && job.earlier.length, job.takes.length], () => h("div", {}, h("h2", {}, "Your own video"),
    h("p", { class: "muted" }, `Nothing is made here: no prompt, no settings, no cost. Drop a video in, and it is this run's next take, to watch and pick like any other.${arr(job.earlier).length ? " The prompts it had are kept: choose their model again and they come back." : ""}`)));
}

// ---- its properties
const H3_SIZES = [["1344x768", "1344 x 768, wide"], ["1280x704", "1280 x 704, wide"], ["960x544", "960 x 544, wide and quicker"], ["768x1344", "768 x 1344, tall"], ["544x960", "544 x 960, tall and quicker"], ["1024x1024", "1024 x 1024, square"]];
const whole = (what) => (v) => { if (String(v).trim() === "") return ""; const n = Number(v); if (!Number.isInteger(n) || n < 0) throw new Error(`${what} is a whole number, or empty.`); return n; };

/** What the run's model can be set to, as rows beside its length. */
function settingRows(job, set, made) {
  const { quality, aspect, sound, h3 } = job.settings || {};
  const row = (key, label, more) => ({ key, label, by: made[key], body: set(key), ...more });
  if (h3) return [
    row("h3_size", "Size", { kind: "pick", value: h3.size, options: H3_SIZES, show: (v) => v.replace("x", " x ") }),
    h3.chain ? null : row("h3_final", "Quality", { kind: "select", value: h3.final ? "1" : "0", options: [["0", "Draft, quicker"], ["1", "Final, slower"]], parse: (v) => v === "1" }),
    row("steps", "Steps", { kind: "num", value: h3.steps_set ? h3.steps : "", placeholder: `${h3.steps}, the usual`, parse: whole("The number of steps") }),
    h3.chain ? null : row("h3_seed", "Seed", { kind: "num", value: h3.seed, placeholder: "Another each time", parse: whole("A seed") }),
    h3.chain ? null : { key: "h3_loras", label: "LoRAs", by: made.h3_loras, node: h("div", { class: "props-say" }, h3.loras.map((x) => h("div", {}, `${loraWords(x.lora)}, ${x.strength}`)),
      h("button", { type: "button", class: "linkish", dataset: { key: "loras" }, on: { click: () => openLoras(job, h3.loras) } }, h3.loras.length ? "Change them" : "None. Add one")) },
  ];
  if (!quality) return [];
  return [
    row("quality", "Quality", { kind: "select", value: quality.now, options: quality.choices }),
    row("aspect", "Shape", { kind: "select", value: aspect.now, options: aspect.choices }),
    row("sound", "Sound", { kind: "select", value: sound ? "1" : "0", options: [["1", "The model makes it"], ["0", "Silent"]], parse: (v) => v === "1" }),
  ];
}

const loraWords = (path) => String(path).split("/").pop().replace(/\.safetensors$/, "");

/** The LoRAs an H3 run is made with, in order, each with its strength. */
function openLoras(job, now) {
  const out = h("div", { class: "hint red", attrs: { role: "alert" } });
  const stack = loraStack(() => { out.textContent = ""; }, true);
  stack.set(now.map((x) => ({ path: x.lora.replaceAll("/", "\\"), strength: String(x.strength), on: true, trigger: "" })));
  modal({ title: `LoRAs of ${titleOf(thread(job))}`, wide: true, body: [h("p", { class: "muted small" }, "They change the look or the motion of this run only. Any trigger words go in the prompt."), stack.el, out],
    actions: [{ label: "Cancel", kind: "ghost" }, { label: "Save", kind: "primary", onClick: async (close) => {
      const got = sendLoras(stack.get());
      if (got.error) return void (out.textContent = got.error);
      try {
        const res = await api.set(S.project, { op: "job.set", scene: job.scene, id: job.id, h3_loras: got.value.map((x) => ({ lora: x.path.replaceAll("\\", "/"), strength: x.strength })) });
        close();
        afterSave(S.ctx, res, "Saved.");
        await afterWrite(S.project);
      } catch (e) { out.textContent = errorText(e); }
    } }] });
  stack.focus();
}

function rightView(job, m) {
  const ctx = S.ctx;
  const key = thread(job);
  const made = job.made || {};
  const set = (k, op = "job.set") => (v) => ({ op, scene: job.scene, id: job.id, [k]: v });
  const refs = arr(m && m.refs);
  const people = [...new Set(refs.flatMap((r) => { const e = entryOf(r.ref); return [...arr(e && e.cast).map((n) => `cast:${n}`), ...arr(e && e.locations).map((n) => `place:${n}`)]; }))];
  const old = job.replaces ? `It ${job.replaces}.` : job.history;
  const all = arr((arr(S.model && S.model.scenes).find((x) => x.sid === job.scene) || {}).shots).map((x) => x.id).sort((a, b) => (known(`shot:${a}`) || {}).n - (known(`shot:${b}`) || {}).n);
  return h("div", {},
    nameHead(ctx, key, set("name")),
    old ? h("p", { class: "muted small" }, say(old, job.scene)) : null,
    links([[titleOf(`scene:${job.scene}`), hrefOf("storyboard", job.scene)],
      chipList(`${job.shots.length} shots`, job.shots.map((id) => [titleOf(`shot:${id}`), `${hrefOf("storyboard", job.scene)}/${enc(id)}`])),
      people.map((k) => [k.slice(k.indexOf(":") + 1), hrefOf("assets", k)])],
    [chipList(`${job.takes.length} takes`, job.takes.map((t) => [titleOf(`take:${job.id}/${t.n}`), jobHref(ctx, "pick", job, t.n)]))], "Gave back"),
    props(ctx, key, [
      { key: "target", label: "Model", kind: "select", value: job.target, options: Object.entries(MODELS), by: made.target, body: set("target"), said: "Saved. Each model keeps its own prompt and settings." },
      { key: "duration", label: "Length", kind: "text", value: seconds(job.duration_s), by: made.duration_s, made: "duration_s", body: set("duration"),
        parse: (v) => { const n = Number(String(v).replace(/\s*s$/i, "").replace(",", ".")); if (!(n > 0)) throw new Error("The length is a number of seconds above 0."); return n; } },
      ...settingRows(job, set, made),
      { key: "shots", label: "Films", kind: "checks", value: job.shots, options: all.map((id) => [id, shortTitle(`shot:${id}`)]), by: made.shots, body: set("shots"), empty: "The scene has no shots" },
      { key: "grade", label: "Meant as", kind: "select", value: job.grade, options: [["draft", "A draft, to try things"], ["final", "The final one"]], body: set("grade", "job.grade") },
      job.guide && job.target !== "own" ? { key: "guide", label: "Guide video", node: h("div", { class: "props-say" }, h("button", { type: "button", class: "linkish", on: { click: () => openFile(job.guide, S.project) } }, job.guide.name), job.guide.exists ? null : " (not on disk)") } : null,
      job.carries_on ? { key: "carries", label: "Goes on from", node: h("div", { class: `props-say${job.carries_on.there ? "" : " amber"}` }, inWords(`take:${job.carries_on.take}`), job.carries_on.there ? null : ": not a take yet") } : null,
    ]),
    job.target === "own" ? null : [h("h2", {}, "Pictures it sends"), picturesView(job, refs)],
    whoKey(Object.values(made).includes("ai")));
}

const ROLE_WORDS = { look: "for the look", prop: "a prop", first: "first picture", last: "last picture", anchor: "at a moment", panel: "a panel", guide: "guide video", voice: "voice", music: "music", sound: "sound" };

/** What the run sends, in its order: each with the press that leaves it out, and one that adds another. */
function picturesView(job, refs) {
  const files = refs.map((r) => (entryOf(r.ref) || {}).file).filter((f) => f && f.exists && f.kind === "image");
  const drop = (r) => async (e) => {
    e.currentTarget.disabled = true;
    const res = await attempt(() => api.set(S.project, { op: "job.ref.remove", scene: job.scene, id: job.id, ref: r.ref, role: r.role }));
    if (res) afterSave(S.ctx, res, "Saved. The run leaves it out now; it stays in Assets.");
    if (S) await afterWrite(S.project);
  };
  return h("div", { class: "sent" }, refs.map((r) => {
    const e = entryOf(r.ref);
    const f = e && e.file;
    const name = pictureName(e);
    return h("figure", {},
      f && f.exists && f.kind === "image" ? h("img", { src: f.url, alt: name, loading: "lazy", on: { click: () => lightbox(files, files.indexOf(f)) } })
        : h("div", { class: "sent-file" }, f && f.exists ? h("button", { type: "button", class: "linkish", on: { click: () => openFile(f, S.project) } }, f.kind) : "not on disk"),
      h("button", { type: "button", class: "x", title: `Do not send ${name}`, attrs: { "aria-label": `Do not send ${name}` }, on: { click: drop(r) } }, icon("reject")),
      h("figcaption", {}, name, ROLE_WORDS[r.role] ? h("span", { class: "faint" }, `, ${ROLE_WORDS[r.role]}`) : null));
  }), h("button", { type: "button", class: "plus", on: { click: () => addPicture(job, refs) } }, icon("add"), " Add"));
}

/** Choose what else the run sends, by its picture. */
function addPicture(job, refs) {
  const there = new Set(refs.map((r) => r.ref));
  const roles = ((S.model && S.model.vocab && S.model.vocab.target_roles) || {})[job.target] || [];
  const roleOf = (e) => arr(e.tags).map((t) => (t === "style" ? "look" : t)).find((t) => roles.includes(t)) || (arr(e.cast).length ? "character" : arr(e.locations).length ? "location" : e.kind === "audio" ? "sound" : e.kind === "video" ? "guide" : "prop");
  const all = arr(S.model && S.model.library).filter((e) => !there.has(e.id) && e.file && e.file.exists && roles.includes(roleOf(e)));
  const out = h("div", { class: "hint red", attrs: { role: "alert" } });
  const m = modal({ title: "Send another picture or file", wide: true, body: [
    all.length ? h("div", { class: "sent choose" }, all.map((e) => h("button", { type: "button", class: "sent-pick", on: { click: async () => {
      try {
        const res = await api.set(S.project, { op: "job.ref.add", scene: job.scene, id: job.id, ref: e.id, role: roleOf(e) });
        m.close();
        afterSave(S.ctx, res, `Saved. The run sends ${pictureName(e)} too.`);
      } catch (err) {
        out.textContent = errorText(err);
        return;
      }
      if (S) await afterWrite(S.project);
    } } }, e.file.kind === "image" ? h("img", { src: e.file.url, alt: "", loading: "lazy" }) : h("div", { class: "sent-file" }, e.file.kind), h("span", {}, pictureName(e)))))
      : h("p", { class: "muted" }, "Every picture this model can take is sent already. New ones are made or added on Assets."), out],
  actions: [{ label: "Go to Assets", onClick: (close) => { close(); S.ctx.navigate(hrefOf("assets")); } }, { label: "Close", kind: "ghost" }] });
}

// ---- its prompt
function buildPrompt(job, P) {
  P.boxKey = typedKey(job); // whose words stand in the box
  P.area = h("textarea", { class: "prompt-box", placeholder: "No prompt yet. Write it here, or have Claude write it from the shots.", dataset: { kept: "", key: `prompt:${job.id}` }, attrs: { "aria-label": "Prompt" } });
  P.area.addEventListener("input", () => {
    if (P.area.value !== P.area.defaultValue) TYPED.set(P.boxKey, P.area.value);
    else TYPED.delete(P.boxKey);
    renderBar();
  });
  P.area.addEventListener("keydown", (e) => { if (e.key === "s" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); if (typed(P)) savePrompt(); } });
  P.changes = h("div", { hidden: true });
  P.tips = h("div", { class: "tips", hidden: true, attrs: { "aria-live": "polite" } });
  add(P.text, P.tips, P.changes, P.area);
}

const typed = (P) => P.area.value !== P.area.defaultValue;

/** The prompt in use, read again when it is another version; words being typed stay in the box. */
async function paintPrompt(job) {
  const P = S.pane;
  const p = job.prompt;
  const key = typedKey(job);
  const sig = JSON.stringify([job.target, p && [p.v, p.mark, p.file && p.file.bytes, arr(p.versions).length], job.made && job.made.prompt]);
  if (P.promptSig === sig) return;
  const before = P.promptV;
  P.promptSig = sig;
  P.promptV = p ? p.v : null;
  const vs = arr(p && p.versions).map((x) => x.v);
  const older = p ? arr(p.versions).slice(vs.indexOf(p.v) + 1) : [];
  const prev = (older.find((x) => !x.for || x.for === job.target) || {}).v || null; // another model's prompt is another text
  const many = vs.length > 1;
  add(clear(P.head), h("div", { class: "row wrap prompt-head" }, h("h2", {}, "Prompt"),
    p ? versionMenu(S.project, { scope: job.id, kind: "prompt", text: true, what: `the prompt of ${titleOf(thread(job))}` }, p, promptMoved)
      : arr(job.earlier).length ? versionMenu(S.project, { scope: job.id, kind: "prompt", text: true, what: `the prompt of ${titleOf(thread(job))}` }, { v: null, versions: job.earlier }, promptMoved) : null,
    prev ? P.look = button("What changed", { small: true, kind: "ghost", title: `Against ${prev}, the version before it`, onClick: () => showChanges(job, prev, P.changes.hidden) }) : null,
    P.look2 = button("Review my prompt", { small: true, kind: "ghost", title: "Claude reads it against the model's guide and your shots, and suggests changes. You apply the ones you want.", onClick: () => reviewPrompt(currentJob()) }),
    h("span", { class: "small faint" }, p ? "Type to change it." : null),
    madeBy(S.ctx, thread(job), "prompt", (job.made || {}).prompt)));
  P.changes.hidden = true;
  P.area.hidden = false;
  let text = "";
  if (p && p.file && p.file.text_url) {
    try {
      text = (await api.text(p.file.text_url)).text || "";
    } catch (e) {
      toast(errorText(e), "error");
    }
  }
  if (!S || S.pane !== P || P.promptSig !== sig) return;
  P.area.defaultValue = text;
  P.boxKey = key;
  P.area.value = TYPED.has(key) ? TYPED.get(key) : text;
  if (P.area.value === text) TYPED.delete(key);
  renderBar();
  const asked = AWAITED.get(key);
  if (p && asked !== undefined && asked !== p.v) {
    AWAITED.delete(key);
    note(many ? "Claude rewrote the prompt. What it changed is marked." : "Claude wrote the prompt.");
    if (asked && vs.includes(asked)) showChanges(job, asked, true);
  } else if (before && p && before !== p.v && !P.saved) note(`The prompt is ${p.v} now.`);
  P.saved = false;
}

/** The words that differ from an earlier version, marked in the text; the same press goes back to the box. */
async function showChanges(job, prev, on) {
  const P = S.pane;
  const label = (x) => { if (P.look) P.look.textContent = x; };
  if (!on || typed(P)) {
    P.changes.hidden = true;
    P.area.hidden = false;
    label("What changed");
    return;
  }
  let d;
  try {
    d = await api.compare(S.project, { scope: job.id, kind: "prompt", a: prev, b: job.prompt.v });
  } catch (e) {
    return void toast(errorText(e), "error");
  }
  if (!S || S.pane !== P) return;
  const words = (side, tag, cls) => side.text.map(([w, marked]) => (marked ? h(tag, { class: cls }, w) : w));
  const n = d.rows.filter((r) => r.is !== "same").length;
  add(clear(P.changes), h("p", { class: "small muted" }, n ? `${n} ${n === 1 ? "line differs" : "lines differ"} from ${prev}. Press Back to the prompt to change it.` : `It says the same as ${prev}.`),
    h("div", { class: "prompt-diff" }, d.rows.map((r) => (r.is === "same" ? h("p", { class: "same" }, r.b.text.map(([w]) => w))
      : [r.a && r.is !== "added" ? h("p", { class: "was" }, r.is === "removed" ? h("del", { class: "old" }, r.a.text.map(([w]) => w)) : words(r.a, "del", "old")) : null,
        r.b && r.is !== "removed" ? h("p", {}, r.is === "added" ? h("ins", { class: "new" }, r.b.text.map(([w]) => w)) : words(r.b, "ins", "new")) : null]))));
  P.changes.hidden = false;
  P.area.hidden = true;
  label("Back to the prompt");
}

async function savePrompt() {
  const P = S.pane;
  const job = currentJob();
  const text = P.area.value;
  if (!text.trim()) return void clearPrompt(job);
  const res = await attempt(() => api.set(S.project, { op: "text.new", scope: job.id, kind: "prompt", text }));
  if (!res || !S) return;
  TYPED.delete(typedKey(job));
  P.area.defaultValue = text;
  P.saved = true;
  afterSave(S.ctx, res, "Saved. The next take uses it.");
  renderBar();
  await promptMoved();
}

/** The prompt taken out of use: the run has none until one is written, and the old one stays among its versions. */
async function clearPrompt(job) {
  if (!job.prompt || !job.prompt.v) return void toast("Write the prompt first.", "error");
  const res = await attempt(() => api.set(S.project, { op: "prompt.clear", id: job.id, v: job.prompt.v }));
  if (!res || !S) return;
  TYPED.delete(typedKey(job));
  dropTips(S.project, job.id);
  S.pane.area.defaultValue = "";
  S.pane.saved = true;
  afterSave(S.ctx, res, "The prompt is cleared.");
  renderBar();
  await promptMoved();
}

// ---- what Claude suggests about it
function reviewPrompt(job) {
  const text = S.pane.area.value;
  if (!text.trim()) return void toast("Write the prompt first.", "error");
  const said = S.ctx.reviewPrompt({ job: job.id, text, label: titleOf(thread(job)) });
  if (said) toast(said, "info");
}

/** Each suggestion beside the prompt: why, the words it changes, and the press that puts them in the box. */
function paintTips() {
  const P = S && S.pane;
  const job = S && currentJob();
  if (!P || !P.tips || !job) return;
  const t = tipsOf(S.project, job.id);
  P.tips.hidden = !t;
  clear(P.tips);
  if (!t) return;
  t.target = t.target || job.target;
  if (t.target !== job.target) return void dropTips(S.project, job.id); // they were for another model's prompt
  for (const x of t.rows) if (x.done && P.area.value.includes(x.old) && !(x.new && P.area.value.includes(x.new))) x.done = false; // taken back
  const shut = button("Close", { small: true, kind: "ghost", onClick: () => dropTips(S.project, job.id) });
  if (t.going) return void add(P.tips, h("div", { class: "tips-head" }, h("span", { class: "muted" }, spinner(), " Claude is reading your prompt. You can go on typing."), shut));
  const open = t.rows.filter((x) => !x.done);
  const apply = (rows) => {
    const at = P.area.value;
    let text = at;
    for (const x of rows) {
      if (!text.includes(x.old)) { x.gone = true; continue; }
      text = text.replace(x.old, () => x.new);
      x.done = true;
    }
    if (text !== at) {
      if (!P.area.hidden) P.area.focus();
      P.area.value = text;
      P.area.dispatchEvent(new Event("input"));
    }
    paintTips();
  };
  add(P.tips, h("div", { class: "tips-head" }, h("b", {}, t.rows.length ? `${t.rows.length} ${t.rows.length === 1 ? "suggestion" : "suggestions"}` : "Nothing to change. The chat says how it stands."),
    open.length > 1 ? button(`Apply all ${open.length}`, { small: true, onClick: () => apply(open) }) : null, shut),
  t.rows.length ? h("ol", {}, t.rows.map((x) => h("li", { class: x.done ? "done" : "" }, h("div", { class: "tip" }, h("div", {}, h("p", {}, x.why),
    x.done ? null : h("p", { class: "tip-words" }, h("del", { class: "old" }, x.old), " ", x.new ? h("ins", { class: "new" }, x.new) : null),
    x.gone && !x.done ? h("p", { class: "small amber" }, "The prompt does not have these words any more.") : null),
  x.done ? h("span", { class: "small muted" }, "In the prompt") : button("Apply", { small: true, onClick: () => apply([x]) }))))) : null);
}

/** After another version of the prompt came into use. */
async function promptMoved() {
  if (!S) return; // the director left Runs while the answer was on its way
  if (S.tk) { S.tk.refused = null; S.tk.facts = null; }
  await afterWrite(S.project);
}

// ----------------------------------------------------------------------------- the bar
/** What to look at before the run starts, each thing once, said by name. */
function noticesOf(job, more) {
  return [...new Set([...more, ...against(job)].map((x) => say(String(x), job.scene)))];
}

/** One thing to look at is said; several are one press away. */
function noticeState(lines, else_, over = []) {
  if (over.length) return h("span", {}, h("span", { class: "red" }, over[0]), lines.length ? [" ", noticeState(lines, "")] : null); // money is said in sight, never behind a press
  if (!lines.length) return else_;
  if (lines.length === 1 && lines[0].length < 150) return lines[0];
  return h("button", { type: "button", class: "linkish", on: { click: () => modal({ title: "Before you start", body: [h("p", { class: "muted small" }, "None of these stops the run."), h("ul", { class: "before" }, lines.map((l) => h("li", {}, l)))], actions: [{ label: "Close", kind: "ghost" }] }) } },
    lines.length === 1 ? "One thing to look at before you start" : `${lines.length} things to look at before you start`);
}

/** Why the run is behind its shots or pictures: {words, seconds (what its shots last, when that is not its length)}, or null. */
function behindOf(job) {
  const all = arr(S.aff && S.aff.affected).filter((a) => a.item === thread(job));
  const span = all.map((a) => a.kind === "length" && /shots span ([\d.]+) s/.exec(a.text || "")).find(Boolean);
  if (span) return { words: `Its shots last ${span[1]} s now, and it makes ${seconds(job.duration_s)}.`, seconds: Number(span[1]) };
  const x = all.find((a) => a.kind === "older-than");
  const since = x && /current prompt was written: (.+)$/.exec(x.text || "");
  if (since) { // each name of what changed; "Job j2" is the run itself: its length, its pictures or its shots
    const names = since[1].split(", ").map((w) => (w.toLowerCase() === `job ${job.id}`.toLowerCase() ? "this run" : say(w, job.scene)));
    return { words: `${cap(names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0])} changed after the prompt was written.`, seconds: null };
  }
  return x ? { words: cap(say(x.text, job.scene)).replace(/([^.])$/, "$1."), seconds: null } : null;
}

/** What the run sends now and its newest take was not made with: ["the prompt", "Tailor's picture"]. */
function newSince(job) {
  const last = job.takes[job.takes.length - 1];
  const w = last && last.made_with;
  if (!w || w.own) return [];
  const had = new Set(arr(w.refs).map((r) => r.id));
  const m = modelJob(job);
  return [w.prompt && job.prompt && job.prompt.v && w.prompt !== job.prompt.v ? "the prompt" : null,
    ...arr(m && m.refs).filter((r) => !had.has(r.ref)).map((r) => `${pictureName(entryOf(r.ref))}'s picture`)].filter(Boolean);
}
const sinceWords = (job) => { const x = newSince(job); return x.length ? `New since Take ${job.takes[job.takes.length - 1].n}: ${x.length > 1 ? `${x.slice(0, -1).join(", ")} and ${x[x.length - 1]}` : x[0]}. ` : ""; };
/** The take that just came is the next thing to look at: until the director decides on it, or the run changes. */
const toWatch = (job, n) => { const t = job.takes.find((x) => x.n === n); return !t || (verdictClass(t.verdict) === "pending" && !newSince(job).length); };

const busyElsewhere = (rs) => (rs.elsewhere && rs.other ? `Another run is going: ${rs.other.project && rs.other.project !== S.project ? "in another world" : inWords(`job:${rs.other.job}`)}.` : "");

/** {state, main, others} for where the run stands. */
function barOf(job) {
  const P = S.pane;
  if (P.kind === "own") {
    const last = job.takes.filter((t) => t.made_with && t.made_with.own).pop();
    const put = { label: "Add your video", icon: "add", onClick: () => P.own.choose() };
    return last ? { state: `${titleOf(`take:${job.id}/${last.n}`)} is here.`, main: { label: `Watch Take ${last.n}`, href: jobHref(S.ctx, "pick", job, last.n) }, others: [{ ...put, label: "Add another" }] }
      : { state: "It waits for your video.", main: put };
  }
  if (typed(P)) return { sig: `typed ${!P.area.value.trim()}`, state: P.area.value.trim() ? "You changed the prompt." : "You emptied the prompt. Claude can write a new one once it is cleared.", main: { label: P.area.value.trim() ? "Save the prompt" : "Clear the prompt", onClick: savePrompt }, others: [{ label: "Drop my changes", onClick: () => { P.area.value = P.area.defaultValue; TYPED.delete(typedKey(job)); renderBar(); paintTips(); } }] };
  if (S.ctx.writesPrompt(job)) return { sig: "writing", state: `Claude is ${job.prompt && job.prompt.v ? "rewriting" : "writing"} its prompt. It can start when that is done.`, main: { label: "Start", icon: "start", disabled: true }, others: [ownOther(job)] };
  if (!job.prompt || !job.prompt.v) return { state: "A run needs a prompt.", main: { label: "Have Claude write the prompt", icon: "claude", onClick: () => rewrite(job) }, others: [ownOther(job)] };
  const why = runOf(job).why_not;
  if (!P.kind) return { state: why ? say(String(why).replace(/\.?$/, "."), job.scene) : "This run cannot start; the desk gave no reason.", main: null, others: [ownOther(job)] };
  return withOwn(job, P.kind === "local" ? withHand(job, localBar(job, P.local.now())) : paidBar(job));
}

const ownOther = (job) => ({ label: "Use my own video", key: "own", title: "A video made anywhere becomes this run's next take", onClick: () => openOwnVideo(S.ctx, job, () => finishRun()) });

/** The director's own video goes into any run that is not being made now, beside Start and at most the one press that mends
    something first; everything else is in More. */
function withOwn(job, b) {
  if (b.going) return b;
  const all = arr(b.others);
  const mends = all.filter((x) => !["queue", "by-hand", "again"].includes(x.key));
  return { ...b, others: [...mends.slice(0, 1), ownOther(job)], over: [...mends.slice(1), ...all.filter((x) => !mends.includes(x))] };
}

const queueOther = (job) => {
  const at = arr(S.queueRows).findIndex((r) => r.world === S.project && r.job === job.id);
  return at >= 0 ? { label: `In the queue, ${at + 1} of ${S.queueRows.length}`, href: QUEUE_HREF, key: "queue" }
    : { label: "Queue it", key: "queue", title: "Puts it in the list of runs to start next. You start each one yourself.", onClick: async () => { const d = await attempt(() => api.queueAdd(S.project, job.id), "It is in the queue. You start each run there yourself."); if (S && d) { S.ctx.refreshProjects().catch(() => {}); loadQueue(); } } };
};

/** A run on this PC can be made by hand in ComfyUI at any moment. */
function withHand(job, b) {
  const hand = { label: "Make it in ComfyUI", key: "by-hand", icon: "settings", title: "Change the workflow and run it there, then bring the video back", onClick: () => openByHand(S.ctx, job, () => finishRun()) };
  return { ...b, others: [...arr(b.others), hand] };
}

/** Start, with what mends a missing thing before it or beside it. */
function startBar(job, state, go, mend, rs) {
  const behind = mend ? null : behindOf(job);
  const others = [];
  let main = go;
  if (mend && mend.first) { main = mend; others.push({ ...go, label: `${go.label} as it is` }); }
  else if (mend) others.push(mend);
  else if (behind) others.push({ label: behind.seconds ? "Bring it up to date" : "Rewrite the prompt", title: behind.seconds ? `Makes it ${behind.seconds} s long, and has Claude rewrite the prompt for that` : undefined, icon: "claude", onClick: () => { awaitRewrite(S.project, job); catchUp(S.ctx, [{ key: thread(job), seconds: behind.seconds, target: job.target }]); } });
  if (others.length < 2) others.push(queueOther(job));
  return { state: rs || (behind ? behind.words : h("span", {}, sinceWords(job), typeof state === "string" ? cap(state).replace(/([^.!?])$/, "$1.") : state)), main, others };
}

function localBar(job, L) {
  const last = job.takes[job.takes.length - 1];
  const goes = (label, more = {}) => ({ label, icon: "start", ...more });
  if (L.phase === "running") return { going: true, state: L.stopping ? "Stopping it..." : "Being made on this PC. You can leave this page.", others: [{ label: L.stopping ? "Stopping..." : "Stop", icon: "stop", key: "stop", disabled: L.stopping, title: "Ends this render and takes it out of ComfyUI; anything else there goes on", onClick: () => S.pane.local.halt() }] };
  if (L.phase === "ended" && !L.earlier && L.run && L.run.state === "stopped") return { state: /may still/.test(L.run.said || "") ? h("span", { class: "red" }, "You stopped it, but ComfyUI may still be working on it: look at its queue.") : "You stopped it. No take was made.", main: { label: "Start again", onClick: () => S.pane.local.prepare() } };
  if (L.phase === "ended" && !L.earlier) {
    const done = L.run && L.run.state === "done";
    if (done && last && !toWatch(job, last.n)) return { state: sinceWords(job) || "On this PC, free.", sig: `new ${sinceWords(job)}`, main: { label: "Start again", icon: "start", title: "Reads what it would send first", onClick: () => S.pane.local.prepare() }, others: [queueOther(job)] };
    return done && last ? { state: `${titleOf(`take:${job.id}/${last.n}`)} is here.`, main: { label: `Watch Take ${last.n}`, href: jobHref(S.ctx, "pick", job, last.n) }, others: [{ label: "Go again", onClick: () => S.pane.local.prepare() }] }
      : { state: h("span", { class: "red" }, "It did not finish."), main: { label: "Try again", onClick: () => S.pane.local.prepare() } };
  }
  if (L.other) return { state: "Another run is using this PC now.", main: { ...goes("Start, free"), disabled: true }, others: [queueOther(job)] };
  if (L.phase === "refused") return { state: h("span", { class: "red" }, "It cannot start as it is: the reason is above."), sig: `refused ${errorText(L.error)}`, main: { label: "Check again", onClick: () => S.pane.local.prepare() } };
  if (L.phase !== "ready") return { state: L.phase === "starting" ? "Starting..." : "Reading what it would send...", main: { ...goes("Start, free"), disabled: true }, others: [queueOther(job)] };
  const q = L.quote;
  const moved = arr(q.changed);
  const lines = noticesOf(job, [...(Array.isArray(q.problems) ? q.problems : q.problems ? [q.problems] : []), ...arr(q.notices)]);
  const free = `On this PC, free${q.time ? `. ${q.time}` : ""}`.replace(/\.?$/, ".");
  return { ...startBar(job, moved.length ? "Nothing was started: what it sends has changed since you looked. Press Start again." : noticeState(lines, free), goes("Start, free", { onClick: () => S.pane.local.start() }), mendOf(job)), sig: JSON.stringify([lines, moved, q.mark, sinceWords(job)]) };
}

function paidBar(job) {
  const tk = S.tk;
  const st = S.runStatus;
  const rs = runState(job.id);
  const phase = phaseOf(tk, rs);
  const f = tk.facts && tk.facts.data;
  const again = { label: "Check again", key: "again", onClick: () => { tk.refused = null; tk.facts = null; renderTake(); } };
  const setIt = { label: "Set a cap", onClick: () => setCap(job) };
  const start = (usd, onClick, off = false) => ({ label: `Start, ${money(usd)}`, icon: "start", kind: "rev-spend", disabled: off, onClick });
  const over = (b) => (b && b.over ? [budgetOver(b)] : []);
  if (phase === "loading") return { state: "Reading what it would send..." };
  if (phase === "error") return { state: h("span", { class: "red" }, S.runError), sig: S.runError, main: { label: "Check again", onClick: () => loadRun() } };
  if (phase === "none") return { state: "No runner is set up on this desk." };
  if (phase === "running") return { going: true, state: "Being made. You can leave this page.", others: [queueOther(job)] };
  if (phase === "starting") return { going: true, state: "Starting..." };
  if (phase === "preparing") return { going: true, state: tk.upTo === null ? "Asking for the price. Nothing is charged." : `Starting. It goes out when the exact price is ${money(tk.upTo)} or less.` };
  const [, open] = requestsOf(st, job.id);
  if (phase === "refused") {
    const r = tk.refused;
    return { state: h("span", { class: "red" }, r.stage === "gate" ? say(String((r.lines && r.lines[0]) || "This take cannot run as it is."), job.scene) : STAGE_WORDS[r.stage] || "This take was refused."), sig: JSON.stringify(r), main: r.stage === "cap" ? setIt : again, others: r.stage === "cap" ? [again] : [] };
  }
  if (phase === "ready") {
    const q = tk.quote;
    tk.countEl = h("span", { class: "mono" }, "");
    const lines = noticesOf(job, [...arr(q.notices), ...arr(q.lock_notices)]);
    return { state: h("span", {}, noticeState(lines, "It is charged when it starts.", over(q.budget)), " This price holds for ", tk.countEl, "."), sig: q.id, main: start(q.usd, () => startTake(), tk.starting), others: [again] };
  }
  // idle: what stands before a start, read without a charge
  const run = st && st.run && st.run.job === job.id && !S.dismissed.has(st.run.id) ? st.run : null;
  if (tk.facts && tk.facts.error) return { state: h("span", { class: "red" }, say(errorText(tk.facts.error).replace(/\.?$/, "."), job.scene)), sig: errorText(tk.facts.error), main: again };
  if (!f) return { state: "Reading what it would send...", main: { label: "Start", icon: "start", disabled: true } };
  if (f.gate && !f.gate.ok) return { state: h("span", { class: "red" }, say(f.gate.line, job.scene)), sig: f.gate.line, main: again };
  if (!job.cap) return { state: "A run that costs money starts only under a cap you set.", main: setIt, others: [queueOther(job)] };
  if (open.length) return { state: "An earlier request has no answer yet. Say above what became of it." };
  const lines = noticesOf(job, [...arr(f.notices), ...arr(f.lock_notices)]);
  const guide = arr(f.notices).some((x) => /^prompt \S+, /.test(x));
  const p = f.sends && f.sends.prompt;
  const mend = p && p.matches_registered === false ? { label: "Save the edited file as a version", onClick: () => saveFile(job) } : mendOf(job, guide);
  const n = f.upload_count || 0;
  const go = f.usd === null ? { label: "Ask for the price", title: n ? `Uploads ${n} ${n === 1 ? "file" : "files"} to ${routeWords(f.route)}. Nothing is charged.` : "Nothing is charged.", disabled: rs.elsewhere, onClick: () => doPrepare() }
    : start(f.usd, () => doPrepare(f.usd), rs.elsewhere);
  if (run && run.state === "done" && typeof run.take === "number" && toWatch(job, run.take)) {
    return { state: `${titleOf(`take:${job.id}/${run.take}`)} is here${typeof run.usd === "number" ? `, ${money(run.usd)}` : ""}.`, main: { label: `Watch Take ${run.take}`, href: jobHref(S.ctx, "pick", job, run.take) }, others: [{ ...go, label: `Go again${f.usd === null ? "" : `, ${money(f.usd)}`}` }] };
  }
  return { ...startBar(job, noticeState(lines, f.usd === null ? "No price is on file. Asking charges nothing." : `On ${routeWords(f.route)}. It starts at ${money(f.usd)} or less.`, over(f.budget)), go, mend, busyElsewhere(rs)), sig: JSON.stringify([lines, over(f.budget), f.mark, sinceWords(job)]) };
}

/** The prompt's file was changed outside the desk: its words become a version. */
async function saveFile(job) {
  const r = await attempt(() => api.text(job.prompt.file.text_url));
  const res = r && await attempt(() => api.set(S.project, { op: "text.new", scope: job.id, kind: "prompt", text: r.text }));
  if (res) afterSave(S.ctx, res, "Saved. The next take uses it.");
  await promptMoved();
}

const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);

function renderBar() {
  const job = currentJob();
  if (!job || !S.pane) return;
  const b = barOf(job);
  const others = arr(b.others);
  const sig = JSON.stringify([job.id, b.sig, typeof b.state === "string" ? b.state : "", b.main && [b.main.label, b.main.href, !!b.main.disabled], others.map((x) => [x.label, x.href, !!x.disabled]), arr(b.over).map((x) => [x.label, x.href]), job.takes.length, job.prompt && job.prompt.v]);
  if (sig === S.barSig) return;
  S.barSig = sig;
  const key = thread(job);
  const said = titleOf(key);
  setBar({ state: b.state, main: b.main, others, what: said, more: [
    job.prompt && job.prompt.v ? ["Have Claude rewrite the prompt", () => rewrite(job)] : null,
    job.prompt && job.prompt.v ? ["Clear the prompt", () => clearPrompt(job)] : null,
    ["Every setting of this run", () => openJobForm(S.ctx, job.id)],
    ["Add another run", () => openJobAdd(S.ctx, job.scene, (jid) => S && S.ctx.navigate(jobHref(S.ctx, "shots", { id: jid })))],
    ...arr(b.over).map((x) => [x.label, x.onClick || (() => S.ctx.navigate(x.href))]),
    S.pane.kind === "paid" ? ["Set a cap on its cost", () => setCap(job)] : null,
    ["Flag something about it", () => openFlagAdd(S.ctx, key)],
    undoItem(S.ctx, key, said),
    activityItem(S.ctx, key, said),
    copyItem(S.ctx, { op: "job.copy", scene: job.scene, id: job.id }, (id) => jobHref(S.ctx, "shots", { id })),
    removeItem(S.ctx, "run", key, { op: "job.remove", scene: job.scene, id: job.id }, stepHref(S.project, S.ctx.film, "shots", `scene:${job.scene}`), spentStays(job.takes))] });
  tickClock();
}

async function loadQueue() {
  const mine = S;
  let d = null;
  try { d = await api.queue(); } catch { /* the queue's own page says why */ }
  if (S !== mine || !d) return;
  const rows = arr(d.rows).filter((r) => r.state !== "going");
  S.queueRows = rows;
  renderBar();
}

/** The paid take: what is going, came or was refused stands over the prompt; what it sends, its cap and the sums are in a fold. */
function paidSection(job, P) {
  P.cap = h("div", {});
  P.checkOut = h("div", { class: "rev-check-out" });
  P.priceOut = h("div", { class: "rev-price-out muted" });
  S.tk = createTake(job.id);
  const jobId = job.id;
  const seconds = h("input", { class: "input", type: "number", min: "0", step: "any", value: job.duration_s ? String(job.duration_s) : "" });
  const res = h("select", { class: "select" }, RESOLUTIONS.map((r) => h("option", { value: r, selected: !!job.settings && !!job.settings.quality && job.settings.quality.res === r }, r)));
  const guideSecs = h("input", { class: "input", type: "number", min: "0", step: "any", value: String(job.guide ? job.duration_s || 0 : 0) });
  P.inputs = { seconds, res, guideSecs };

  const current = () => (S && S.data ? S.data.jobs.find((j) => j.id === jobId) : null);
  const readInputs = () => {
    const secs = Number(seconds.value);
    const guide = Number(guideSecs.value);
    if (!seconds.value.trim() || !(secs > 0)) return { error: "Enter the seconds for the take." };
    if (guideSecs.value.trim() === "" || !(guide >= 0)) return { error: "Enter the guide seconds (0 for none)." };
    return { seconds: secs, guide, res: res.value };
  };

  const runPrice = async () => {
    const mine = S;
    const j = current();
    if (!mine || !j) return;
    const seq = ++mine.priceSeq;
    if (!j.price_route) {
      add(clear(P.priceOut), "no rates on file for this route");
      return;
    }
    const v = readInputs();
    if (v.error) {
      add(clear(P.priceOut), v.error);
      return;
    }
    add(clear(P.priceOut), spinner());
    try {
      const r = await api.price({ seconds: v.seconds, res: v.res, guide: v.guide, runs: 1, route: j.price_route });
      if (S !== mine || seq !== mine.priceSeq) return;
      add(clear(P.priceOut),
        h("span", { class: "rev-fig" }, fmt.money(r.usd_each)),
        " for a take of that length and size",
        r.rates_date ? h("span", { class: "faint small" }, `  (rates of ${r.rates_date})`) : null);
    } catch (e) {
      if (S !== mine || seq !== mine.priceSeq) return;
      add(clear(P.priceOut), h("span", { class: "red" }, errorText(e)));
    }
  };
  const schedulePrice = () => {
    clearTimeout(S.priceTimer);
    S.priceTimer = setTimeout(runPrice, PRICE_DEBOUNCE_MS);
  };
  for (const c of [seconds, guideSecs]) {
    c.dataset.asks = ""; // it asks for a price: nothing in it is saved or lost (keys.js)
    c.addEventListener("input", schedulePrice);
  }
  res.addEventListener("change", schedulePrice);

  const checkBtn = button("Check", {
    small: true, title: "Does it fit under the cap? Nothing is sent or started.",
    onClick: async () => {
      const v = readInputs();
      if (v.error) return toast(v.error, "error");
      const mine = S;
      checkBtn.disabled = true;
      add(clear(P.checkOut), spinner());
      try {
        const r = await api.check(mine.project, { job: jobId, seconds: v.seconds, res: v.res, guide: v.guide });
        if (S !== mine || S.pane !== P) return null;
        add(clear(P.checkOut), checkLines(r.lines || []));
      } catch (e) {
        if (S === mine && S.pane === P) add(clear(P.checkOut), h("div", { class: "rev-line red" }, errorText(e)));
      } finally {
        checkBtn.disabled = false;
      }
      return null;
    },
  });

  P.price = runPrice;
  add(P.live, S.tk.top, S.tk.runBox, S.tk.results, S.tk.below);
  return [S.tk.factsBox, S.tk.detailBox,
    h("h2", {}, "Spent, and its cap"), P.cap,
    h("h2", {}, "What another length or size would cost"),
    h("p", { class: "small muted" }, "A sum by the rates on file. It changes nothing in the run."),
    h("div", { class: "rev-price-in" },
      field("Seconds", seconds),
      field("Resolution", res),
      field("Guide seconds", guideSecs, "0 when the job sends no guide.")),
    P.priceOut,
    h("div", { class: "row wrap" }, checkBtn),
    P.checkOut];
}

function checkLines(lines) {
  if (!lines.length) return h("div", { class: "rev-line muted" }, "The check returned nothing.");
  return h("div", {}, lines.map((line) => {
    // The tool's lines carry command hints in brackets for whoever runs it by hand; the director does not need them.
    const shown = String(line).replace(/\s*\([^()]*--[^()]*\)/g, "");
    const t = shown.trimStart();
    const cls = t.startsWith("REFUSED") ? "red" : /^note:/i.test(t) ? "amber" : "muted";
    return h("div", { class: `rev-line ${cls}` }, shown);
  }));
}

/** The locks that apply to the job (its cast and places' locks, and the lens), and whether its prompt carries their words. */
function locksView(job) {
  const locks = job.locks || [];
  return h("div", { class: "rev-locks" },
    continuityLines(job.continuity, h("a", { href: stepHref(S.project, job.film, "storyboard", job.scene) }, "The scene on the Storyboard")),
    locks.length ? null : h("p", { class: "small faint" }, "Nothing is locked for this run."),
    locks.map((k) => h("div", { class: "row wrap rev-lockrow" },
    h("a", { title: k.id, href: stepHref(S.project, S.ctx.film || job.film, "assets", `lock:${k.id}`) }, k.title || [k.kind, k.owner].filter(Boolean).join(", ")),
    k.title ? h("span", { class: "small muted" }, [k.kind, k.owner].filter(Boolean).join(", ")) : null,
    h("span", { class: "small" }, k.state || "draft"),
    k.present === true ? h("span", { class: "small" }, "its words are in the prompt")
      : k.present === false ? h("span", { class: `small${k.state === "locked" ? " amber" : " faint"}` }, "its words are not in the prompt")
        : h("span", { class: "small faint" }, "no prompt to compare"))));
}

function capView(job) {
  const usd = job.spend ? job.spend.usd : 0;
  const unpriced = job.spend ? job.spend.unpriced : 0;
  const cap = job.cap;
  const pct = cap && cap.usd > 0 ? (usd / cap.usd) * 100 : 0;
  const state = pct > 100 ? " over" : pct >= 80 ? " near" : "";
  return h("div", { class: "col" },
    h("div", { class: "row wrap" },
      h("span", { class: "rev-fig" }, fmt.money(usd)),
      cap ? h("span", { class: "muted" }, `of ${fmt.money(cap.usd)}`) : h("span", { class: "muted" }, "no cap set"),
      h("span", { class: "spacer" }),
      button("Set cap", { kind: "small", onClick: () => setCap(job) })),
    cap
      ? h("div", { class: `meter${state}`, attrs: { role: "meter", "aria-valuemin": "0", "aria-valuemax": String(cap.usd), "aria-valuenow": String(usd), "aria-label": "Spend against the cap" } },
          h("span", { style: { width: `${Math.min(100, pct)}%` } }))
      : null,
    cap && cap.date ? h("div", { class: "faint small" }, `cap set ${fmt.date(cap.date)}`) : null,
    unpriced ? h("div", { class: "faint small" }, unpriced === 1 ? "1 take not priced" : `${unpriced} takes not priced`) : null);
}

export function countLine(job, caps) {
  const n = job.takes.length;
  const c = caps || {};
  if (c.takes && n >= c.takes) return h("div", { class: "rev-line red" }, `${n} takes: stop and work with the takes in hand`);
  if (c.note_at && n >= c.note_at) return h("div", { class: "rev-line amber" }, `${n} takes of this run; the method's note is at ${c.note_at}`);
  return h("div", { class: "rev-line muted" }, c.takes ? `${n} of ${c.takes} takes` : n === 1 ? "1 take" : `${n} takes`);
}

async function setCap(job) {
  const project = S.project;
  const jobId = job.id;
  let text = "";
  let said = "";
  for (;;) {
    // a refusal (or a figure that is not one) brings the dialog back with what was typed and the reason
    text = await promptDialog({
      title: "Set a cap",
      text: said || `The most you are willing to spend on ${titleOf(thread(job))}. Starting a take over it is refused.`,
      label: "Dollars",
      type: "number",
      required: true,
      confirmLabel: "Set cap",
      initial: text,
    });
    if (typeof text !== "string") return;
    const usd = Math.round(Number(text) * 100) / 100;
    if (!Number.isFinite(usd) || !(usd > 0)) {
      said = "Enter a dollar figure above zero.";
      continue;
    }
    try {
      await api.takeCap(project, { job: jobId, usd });
      break;
    } catch (e) {
      said = refusalWords(e);
    }
  }
  toast("Cap set.", "ok");
  if (S && S.tk && S.tk.jobId === jobId) S.tk.refused = null; // a refusal at the cap was about the old one
  await afterWrite(project);
  renderTake();
}

function asText(x) {
  return typeof x === "string" ? x : JSON.stringify(x);
}

// ----------------------------------------------------------------------------- a new take (the one paid path)
// One press on the button that carries the price: the check runs (it spends nothing), and the take starts when its exact
// price is no more than the one on the button; else nothing starts and the new price is on the button. Nothing is retried,
// and the quote lives only in this job's state: choosing another job drops it.
const RUN_POLL_MS = 2000;
const STAGE_WORDS = {
  cap: "This take does not fit under your cap.",
  dry: "This take cannot be sent as it is.",
  price: "No price could be found for this take.",
};
const PRICE_SOURCE_WORDS = { runner: "asked just now", job: "worked out when the job was written", rates: "from the rates on file" };
const FETCH_LABEL = "Fetch it (no new charge)";
const REGISTER_LABEL = "Add the take (no new charge)"; // the file is already on disk; the ledger does not hold it

function money(usd) {
  return fmt.money(usd);
}

function clock(totalSeconds) {
  const s = Math.max(0, Math.floor(totalSeconds));
  const m = Math.floor(s / 60);
  const sec = String(s % 60).padStart(2, "0");
  return m >= 60 ? `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
}

function startedMs(run) {
  const v = run && run.started;
  if (typeof v === "number" && Number.isFinite(v)) return v < 1e12 ? v * 1000 : v;
  const t = typeof v === "string" ? Date.parse(v) : NaN;
  return Number.isNaN(t) ? null : t;
}

function lineBox(lines, { redLast = false, redAll = false } = {}) {
  const list = (lines || []).map(asText);
  return h("div", { class: "rev-out mono" }, list.length
    ? list.map((line, i) => h("div", { class: `rev-out-line${redAll || (redLast && i === list.length - 1) ? " red" : ""}` }, line))
    : h("div", { class: "rev-out-line faint" }, "no output"));
}

function createTake(jobId) {
  const tk = {
    jobId,
    top: h("div", {}),
    factsBox: h("div", {}),
    runBox: h("div", {}),
    results: h("div", {}),
    below: h("div", {}),
    detailBox: h("div", {}),
    quote: null, // {id, job, usd, usd_source, take, seconds, res, expires_s, first_take, check_lines, dry_lines, expiresAt}
    refused: null, // {stage, lines}
    note: null, // one plain line from a refusal, shown above the facts
    preparing: false,
    upTo: null, // the price on the button that was pressed: the take starts at that or less
    starting: false,
    clockId: 0,
    startBtn: null,
    countEl: null,
    runTitle: null,
    elapsedEl: null,
    outEl: null,
    outSig: "",
  };
  return tk;
}

function clearTake() {
  if (S && S.tk) {
    clearInterval(S.tk.clockId);
    S.tk = null;
  }
}

function currentJob() {
  return S && S.data && S.jobKey ? S.data.jobs.find((j) => j.id === S.jobKey) || null : null;
}

/** Where a run stands for this job: going here, going somewhere else, or not going. */
function runState(jobId) {
  const st = S.runStatus;
  const run = st && st.run;
  const busy = st && st.busy;
  const runHere = !!run && run.state === "running" && run.job === jobId;
  const busyHere = !!busy && busy.project === S.project && busy.job === jobId;
  const running = runHere || busyHere;
  const any = !!busy || (!!run && run.state === "running");
  const other = busy || (run && run.state === "running" ? { project: S.project, job: run.job } : null);
  return { running, elsewhere: any && !running, other };
}

function phaseOf(tk, rs) {
  const st = S.runStatus;
  if (!st) return S.runError ? "error" : "loading";
  if (st.runner === "none") return "none";
  if (rs.running) return "running";
  if (tk.starting) return "starting";
  if (tk.preparing) return "preparing";
  if (tk.quote) return "ready";
  if (tk.refused) return "refused";
  return "idle";
}

// ---- the run's state, read from the desk
async function loadRun() {
  const mine = S;
  if (!mine) return;
  clearTimeout(mine.runTimer);
  const seq = ++mine.runSeq;
  let st;
  try {
    st = await api.run(mine.project);
  } catch (e) {
    if (S !== mine || seq !== mine.runSeq) return;
    mine.runError = errorText(e);
    renderTake();
    schedulePoll(); // a read only: keeps asking while a run was going
    return;
  }
  if (S !== mine || seq !== mine.runSeq) return;
  mine.runStatus = st;
  mine.runError = null;
  const run = st && st.run;
  let justDone = null;
  if (run) {
    if (run.state === "running") mine.sawRunning.add(run.id);
    else if (mine.sawRunning.has(run.id) && !mine.finished.has(run.id)) {
      mine.finished.add(run.id);
      if (run.state === "done") justDone = run;
    }
  }
  renderTake();
  schedulePoll();
  if (justDone) finishRun();
}

function schedulePoll() {
  const mine = S;
  if (!mine) return;
  clearTimeout(mine.runTimer);
  const st = mine.runStatus;
  const going = !!st && (!!st.busy || (!!st.run && st.run.state === "running") || (st.unanswered || []).some((u) => u.running));
  if (going) mine.runTimer = setTimeout(loadRun, RUN_POLL_MS);
}

/** The run finished while this page watched: reload the takes; the result line links the new take on Pick. */
async function finishRun() {
  const mine = S;
  if (!mine) return;
  try {
    await afterWrite(mine.project);
  } catch (e) {
    toast(errorText(e), "error");
  }
}

// ---- the section
function renderTake() {
  const mine = S;
  const tk = mine && mine.tk;
  if (mine && !tk && mine.pane && mine.pane.earlier) renderEarlier();
  if (!tk || !mine.pane) return;
  const job = currentJob();
  if (!job || job.id !== tk.jobId) return;
  const st = mine.runStatus;
  const rs = runState(job.id);
  if (tk.quote && (rs.running || rs.elsewhere)) tk.quote = null; // someone else's run began: the quote no longer holds
  const phase = phaseOf(tk, rs);
  const runner = st ? st.runner : "";

  patch(tk.top, JSON.stringify([phase, runner, mine.runError]), () => topView(phase, runner));

  const run = st && st.run && st.run.job === job.id ? st.run : null;
  if (phase === "running") {
    patch(tk.runBox, `run:${run ? run.id : "busy"}`, () => runningView());
    fillRunning(run);
  } else {
    patch(tk.runBox, "", () => null);
  }

  const showResults = phase !== "none" && phase !== "loading" && phase !== "error" && phase !== "running";
  const [unfinished, open] = showResults ? requestsOf(st, job.id) : [[], []];
  const again = phase === "idle" && canStart(job, tk.facts && tk.facts.data) ? { usd: tk.facts.data.usd, budget: tk.facts.data.budget } : null;
  const resultsSig = showResults
    ? JSON.stringify([run && [run.id, run.state, run.take, run.usd, run.exit, run.log_refused, run.resume_id, (run.lines || []).length], mine.dismissed.has(run && run.id), unfinished, open, again, mine.clearing, st && st.fetch_time, tk.note, mine.resuming, rs.elsewhere])
    : "off";
  patch(tk.results, resultsSig, () => (showResults ? resultsView(run, unfinished, open, again, rs) : null));

  const factsSig = tk.facts && (tk.facts.loading ? "l" : tk.facts.error ? "e" : JSON.stringify(tk.facts.data));
  patch(tk.factsBox, phase === "idle" ? `idle:${factsSig || "-"}` : phase === "ready" ? `ready:${tk.quote.id}` : "off", () => (phase === "idle" ? sendFactsView(job)
    : phase === "ready" && tk.quote.sends ? quoteFacts(sendsRows(tk.quote.sends, { plain: true })) : null));
  patch(tk.below, JSON.stringify([phase, tk.refused]), () => (phase === "refused" && arr(tk.refused.lines).length > (tk.refused.stage === "gate" ? 1 : 0) ? lineBox(tk.refused.lines, { redAll: true }) : null));
  const facts = phase === "ready" ? tk.quote : phase === "idle" && tk.facts && tk.facts.data;
  patch(tk.detailBox, JSON.stringify([phase, tk.quote && tk.quote.id, factsSig, rs.elsewhere]), () => (facts && facts.sends ? detailRows(facts, job, rs) : null));

  renderBar();
  ensureClock(tk, phase === "ready" || phase === "running");
  tickClock();
}

function topView(phase, runner) {
  const parts = [];
  if (runner === "test") parts.push(h("div", { class: "rev-testline" }, "Test runner: nothing is sent and nothing is spent."));
  if (S.runError && S.runStatus) parts.push(h("div", { class: "rev-line red small" }, `${S.runError} This is the last state the desk gave.`));
  return h("div", { class: "col" }, parts);
}

function runningView() {
  const tk = S.tk;
  tk.runTitle = h("div", { class: "rev-running-title" }, "A take is being made");
  tk.elapsedEl = h("span", { class: "muted mono" }, "");
  tk.outEl = h("div", { class: "rev-out rev-out-live mono", attrs: { role: "log", "aria-live": "off" } });
  tk.outSig = "";
  return h("div", { class: "rev-running" },
    h("div", { class: "row wrap" }, spinner(), tk.runTitle, tk.elapsedEl),
    h("details", { class: "rn-tool" }, h("summary", {}, "What the provider's runner says"), tk.outEl));
}

function fillRunning(run) {
  const tk = S.tk;
  if (!tk || !tk.outEl) return;
  const n = run && run.take !== null && run.take !== undefined ? run.take : S.startedTake && S.startedTake.job === tk.jobId ? S.startedTake.take : null;
  const resume = !!run && run.phase === "resume";
  tk.runTitle.textContent = resume ? "Fetching a result, no new charge" : n !== null ? `Take ${n} is being made` : "A take is being made";
  const lines = run && Array.isArray(run.lines) ? run.lines : [];
  const sig = `${lines.length}|${lines.length ? lines[lines.length - 1] : ""}`;
  if (sig !== tk.outSig) {
    tk.outSig = sig;
    const box = tk.outEl;
    const follow = !box.firstChild || box.scrollHeight - box.scrollTop - box.clientHeight < 32;
    clear(box);
    if (!lines.length) add(box, h("div", { class: "rev-out-line faint" }, "Waiting for the runner's first line."));
    else add(box, lines.map((line) => h("div", { class: "rev-out-line" }, asText(line))));
    if (follow) box.scrollTop = box.scrollHeight;
  }
}

/** The paid requests of a job that are not settled: [those to fetch, those that got no answer]. */
const requestsOf = (st, jobId) => ["unfinished", "unanswered"].map((k) => ((st && st[k]) || []).filter((u) => u.job === jobId));

/** Whether a press can go on to a paid take of this job as it is now (f: its check-facts). */
const canStart = (job, f) => !!f && !(f.gate && !f.gate.ok) && !!job.cap;

/** The unsettled paid requests. again: {usd, budget} when the press that closes one can go on to a new take at that price or less. */
function openView(jobId, unfinished, open, again, rs) {
  return [open.length ? h("div", { class: "rev-unfinished" }, open.map((u) => openRow(jobId, u, open.length === 1 ? again : null, rs))) : null,
  unfinished.length ? h("div", { class: "rev-unfinished" },
    h("div", { class: "rev-sub" }, "Paid for, and not here yet"),
    unfinished.map((u) => h("div", { class: "row wrap rev-unf-row" },
      h("span", {}, u.take !== null && u.take !== undefined ? `Take ${u.take}` : "A take"),
      h("span", { class: "faint small" }, u.original ? `sent from the world ${u.original}: fetch it there` : u.on_disk ? "the file is here" : "sent, not fetched"),
      h("span", { class: "faint small mono truncate", title: "request id" }, u.request_id),
      h("span", { class: "spacer" }),
      u.original ? null : fetchButton(jobId, u.request_id, rs, u.on_disk === true)))) : null];
}

/** One request without an answer: what is known of it, and the two answers the director can give after a look at the provider's page. */
function openRow(jobId, u, again, rs) {
  const said = h("div", { class: "rev-line amber", attrs: { role: "status" } }, u.said);
  const look = button("Read again", { small: true, onClick: () => loadRun() });
  if (u.running || u.unread === "held") return h("div", { class: "col" }, said, h("div", { class: "row wrap" }, look));
  if (u.unread) return h("div", { class: "col" }, said, h("div", { class: "row wrap" }, look, notMadeButton(jobId, u, null, rs)));
  return h("div", { class: "col" }, said, madeForm(jobId, u, rs), paidRow(again && again.budget, notMadeButton(jobId, u, again, rs)));
}

/** "It was made": the request's id from the provider's page, filled in when the run left it, and the fetch into its own take. */
function madeForm(jobId, u, rs) {
  const key = `${jobId}/${u.take}`;
  const mine = S;
  const typed = Object.hasOwn(mine.typedIds, key) ? mine.typedIds[key] : u.request_id || "";
  const input = h("input", { class: "input mono", type: "text", value: typed, autocomplete: "off", spellcheck: false, maxlength: "120",
    placeholder: "Request id, from the provider's page", attrs: { "aria-label": `Request id of take ${u.take}, from the provider's page` } });
  const fetchIt = button("It was made: fetch it (no new charge)", { disabled: rs.elsewhere || mine.resuming !== null || mine.clearing, onClick: () => {
    const id = input.value.trim();
    if (!id) { input.focus(); toast("Paste the request's id from the provider's page first.", "info"); return; }
    fetchResult(jobId, id, fetchIt, u.take);
  } });
  input.addEventListener("input", () => { mine.typedIds[key] = input.value; });
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); fetchIt.click(); } });
  return h("div", { class: "row wrap" }, input, fetchIt);
}

/** The unsettled paid requests of a job that is no paid run now: its target changed, or its job.json is gone. */
function renderEarlier() {
  const job = currentJob();
  const st = S.runStatus;
  if (!job) return;
  const rs = runState(job.id);
  const [unfinished, open] = rs.running ? [[], []] : requestsOf(st, job.id);
  const fetching = rs.running && !!st.run && st.run.job === job.id && st.run.phase === "resume";
  patch(S.pane.earlier, JSON.stringify([fetching, rs.elsewhere, unfinished, open, S.clearing, S.resuming, st && st.fetch_time]), () => (fetching
    ? h("p", { class: "muted" }, spinner(), " Fetching the result (no new charge).") : h("div", { class: "col" }, openView(job.id, unfinished, open, null, rs))));
}

function notMadeButton(jobId, u, again, rs) {
  if (S.clearing && again && again.usd !== null) return h("span", { class: "muted" }, spinner(), " Starting...");
  const label = u.unread ? "It was not made: set the record aside" : !again ? "It was not made" : again.usd === null ? "It was not made: run again" : `It was not made: run again for ${money(again.usd)}`;
  return button(label, { kind: again && again.usd !== null ? "primary danger rev-spend" : "", disabled: rs.elsewhere || S.clearing, onClick: () => notMade(jobId, u, again) });
}

/** The director looked at the provider's page: the request was not made. It is closed, and the take goes on as from Start. */
async function notMade(jobId, u, again) {
  const mine = S;
  if (!mine || mine.clearing) return;
  mine.clearing = true;
  renderTake();
  let done = false;
  try {
    await api.runNotMade(mine.project, { job: jobId, take: u.take });
    done = true;
    if (mine.runStatus) mine.runStatus = { ...mine.runStatus, unanswered: (mine.runStatus.unanswered || []).filter((x) => x.job !== jobId || x.take !== u.take) };
  } catch (e) {
    if (S === mine && mine.tk && mine.tk.jobId === jobId) mine.tk.note = { line: errorText(e) };
    else toast(errorText(e), "error");
  }
  mine.clearing = false;
  if (S !== mine) return;
  renderTake();
  mine.ctx.refreshProjects().catch(() => {}); // the count in the top bar
  if (done && again && mine.tk && mine.tk.jobId === jobId) await doPrepare(again.usd);
  loadRun();
}

function resultsView(run, unfinished, open, again, rs) {
  const tk = S.tk;
  const parts = [];
  if (tk.note) {
    parts.push(h("div", { class: "rev-line red" }, tk.note.line),
      tk.note.lines && tk.note.lines.length ? lineBox(tk.note.lines, { redAll: true }) : null);
  }
  const shown = run && !S.dismissed.has(run.id) && (run.state === "done" || run.state === "failed") ? run : null;
  if (shown && shown.state === "done" && (shown.take === null || shown.take === undefined)) {
    parts.push(h("div", { class: "rev-result" },
      h("div", { class: "row wrap" },
        h("span", { class: "rev-result-title red" }, "The runner finished but no take arrived. Nothing was retried."),
        h("span", { class: "spacer" }),
        button("Dismiss", { kind: "ghost small", onClick: () => dismissRun(shown.id) })),
      lineBox(shown.lines || [], { redLast: true })));
  } else if (shown && shown.state === "done") {
    if (typeof shown.log_refused === "string" && shown.log_refused) parts.push(h("div", { class: "rev-line amber" }, `The take is kept, but the take log refused its entry: ${shown.log_refused}`)); // the bar says it is here
  } else if (shown) {
    parts.push(h("div", { class: "rev-result" },
      h("div", { class: "row wrap" },
        h("span", { class: "rev-result-title" }, shown.phase === "resume" ? "Fetching the result did not finish" : "The run stopped before the take arrived"),
        shown.exit !== null && shown.exit !== undefined ? h("span", { class: "faint small" }, `exit ${shown.exit}`) : null,
        h("span", { class: "spacer" }),
        button("Dismiss", { kind: "ghost small", onClick: () => dismissRun(shown.id) })),
      lineBox(shown.lines || [], { redLast: true }),
      h("p", { class: "muted" }, "Nothing was retried."),
      shown.resume_id ? h("div", { class: "row wrap" }, fetchButton(tk.jobId, shown.resume_id, rs)) : null));
  }
  const failedId = shown && shown.state === "failed" ? shown.resume_id : null;
  const rest = unfinished.filter((u) => u.request_id !== failedId);
  parts.push(...openView(tk.jobId, rest, open, again, rs).filter(Boolean));
  return parts.length ? h("div", { class: "col" }, parts) : null;
}

function dismissRun(id) {
  if (!S) return;
  S.dismissed.add(id);
  renderTake();
}

function fetchButton(jobId, requestId, rs, onDisk = false) {
  const busy = rs.elsewhere || S.resuming !== null;
  const btn = button(onDisk ? REGISTER_LABEL : FETCH_LABEL, {
    small: true,
    disabled: busy,
    title: busy ? "Wait for the run that is going." : undefined,
    onClick: (e) => fetchResult(jobId, requestId, e.currentTarget),
  });
  const time = S.runStatus && S.runStatus.fetch_time; // a video that is here is only registered: no wait
  return onDisk || !time ? btn : [h("span", { class: "muted small" }, `Time: ${time}.`), btn];
}

/** Fetches a result already paid for. One call per press; the page never repeats it. take: the one without an answer that this id is of. */
async function fetchResult(jobId, requestId, btn, take) {
  const mine = S;
  if (!mine || mine.resuming !== null) return;
  mine.resuming = requestId;
  if (btn) btn.disabled = true;
  const tk = mine.tk;
  if (tk) tk.note = null;
  renderTake();
  try {
    const r = await api.runResume(mine.project, { job: jobId, request_id: requestId, ...(take === undefined ? {} : { take }) });
    if (S !== mine) return;
    if (r && r.run) {
      mine.sawRunning.add(r.run.id);
      mine.runStatus = { ...(mine.runStatus || { runner: "live", unfinished: [] }), run: r.run, busy: { project: mine.project, job: jobId } };
    }
  } catch (e) {
    if (S !== mine) return;
    if (S.tk && S.tk.jobId === jobId) S.tk.note = { line: errorText(e) };
    else toast(errorText(e), "error");
  } finally {
    if (S === mine) mine.resuming = null;
  }
  if (S !== mine) return;
  renderTake();
  loadRun();
}

/** The press that asks for the exact price and starts nothing. */
function askButton(f, rs) {
  const n = f.upload_count || 0;
  return button(n ? `Upload ${n} ${n === 1 ? "file" : "files"} to ${routeWords(f.route)} and get the exact price` : "Get the exact price", { small: f.usd !== null, disabled: rs.elsewhere, onClick: () => doPrepare() });
}

/** What the take sends, read offline before anything is pressed. Generated files that are out of date are written first. */
function sendFactsView(job) {
  const tk = S.tk;
  const box = h("div", { class: "col" });
  if (!tk.facts) {
    tk.facts = { loading: true };
    const mine = S;
    const read = async () => {
      let f = await api.checkFacts(mine.project, job.id);
      if (f.write) {
        await api.set(mine.project, { op: "package.write", job: job.id });
        if (S === mine && mine.pane) mine.pane.pkg.reload();
        f = await api.checkFacts(mine.project, job.id);
      }
      return f;
    };
    read().then(
      (f) => { if (S === mine && S.tk === tk) { tk.facts = { data: f }; renderTake(); } },
      (e) => { if (S === mine && S.tk === tk) { tk.facts = { error: e }; renderTake(); } });
  }
  if (tk.facts.loading) return add(box, h("p", { class: "muted small" }, spinner(), " Reading what this take would send."));
  if (tk.facts.error) return null; // the bar says it
  return tk.facts.data.sends ? add(box, quoteFacts(sendsRows(tk.facts.data.sends, { plain: true }))) : null;
}

/** The rest of a take's facts (`f`: the check-facts, or the live quote). */
function detailRows(f, job, rs) {
  const quoted = f === S.tk.quote;
  return h("div", { class: "col" },
    quoteFacts([
      ["Goes to", routeWords(f.route)],
      ["Meant as", f.grade || job.grade || "final"],
      ["Price", f.usd === null ? "none on file" : `${money(f.usd)}, ${PRICE_SOURCE_WORDS[f.usd_source]}${quoted ? `, for ${f.seconds} s at ${f.res}` : ""}`],
      timeRow(f.time),
      budgetRow(f.budget),
    ]),
    quoted ? null : f.usd === null ? null : h("div", { class: "row wrap" }, askButton(f, rs)),
    quoted ? h("details", { class: "rn-tool" }, h("summary", {}, "The checks' own lines"), lineBox([...f.check_lines, ...f.dry_lines])) : null);
}

// ---- the clock: the quote's countdown and the running time
function ensureClock(tk, needed) {
  if (needed && !tk.clockId) tk.clockId = setInterval(tickClock, 1000);
  else if (!needed && tk.clockId) {
    clearInterval(tk.clockId);
    tk.clockId = 0;
  }
}

function tickClock() {
  const tk = S && S.tk;
  if (!tk) return;
  const q = tk.quote;
  if (q) {
    const left = Math.ceil((q.expiresAt - Date.now()) / 1000);
    if (left <= 0) {
      tk.quote = null;
      tk.note = { line: "The price ran out: ask for it again." };
      renderTake();
      return;
    }
    if (tk.countEl) tk.countEl.textContent = clock(left);
  }
  const run = S.runStatus && S.runStatus.run;
  if (tk.elapsedEl && run && run.state === "running") {
    const t0 = startedMs(run);
    tk.elapsedEl.textContent = t0 === null ? "" : `${clock((Date.now() - t0) / 1000)} so far`;
  }
}

// ---- the director's two writes
/** The check and the exact price. `upTo`: the price on the pressed Start button; the take starts at that or less. */
async function doPrepare(upTo = null) {
  const mine = S;
  const tk = mine && mine.tk;
  const seen = tk && tk.facts && tk.facts.data;
  if (!seen || tk.preparing || tk.starting || tk.quote) return;
  const rs = runState(tk.jobId);
  if (rs.running || rs.elsewhere) return;
  tk.preparing = true;
  tk.upTo = upTo;
  tk.note = null;
  tk.refused = null;
  renderTake();
  let result = null;
  let failed = null;
  try {
    result = await api.runPrepare(mine.project, { job: tk.jobId, mark: seen.mark });
  } catch (e) {
    failed = errorText(e);
  }
  if (S !== mine || S.tk !== tk) return; // the director has moved on: the answer is dropped, not kept
  tk.preparing = false;
  if (failed !== null) {
    tk.note = { line: failed };
    loadRun(); // what stands in the way can be a request this page does not show yet
  } else if (result && result.stage === "changed") { // not what this page shows any more: read again, and shown
    tk.note = { line: `Nothing was uploaded or started, because this is not what was shown: ${result.lines.join("; ")}. Below is what it sends now.` };
    tk.facts = null;
  } else if (result && result.ok === false) tk.refused = { stage: String(result.stage || ""), lines: Array.isArray(result.lines) ? result.lines : [], sends: result.sends || null };
  else if (result && result.ok === true && result.quote && Number.isFinite(Number(result.quote.usd))) {
    const q = result.quote;
    tk.quote = {
      ...q,
      usd: Number(q.usd),
      check_lines: Array.isArray(q.check_lines) ? q.check_lines : [],
      dry_lines: Array.isArray(q.dry_lines) ? q.dry_lines : [],
      expiresAt: Date.now() + Math.max(0, Number(q.expires_s) || 0) * 1000,
    };
    const shown = new Set(seen.notices || []);
    const fresh = (q.notices || []).filter((x) => !shown.has(x)); // found by the check only: read before it is paid for
    if (upTo !== null && tk.quote.usd <= upTo && !fresh.length) return startTake();
    if (upTo !== null && tk.quote.usd <= upTo) tk.note = { line: "Nothing was started: the check found something that was not in the list yet. It is there now." };
    else if (upTo !== null) tk.note = { line: `Nothing was started: the exact price is ${money(tk.quote.usd)}, not ${money(upTo)}.` };
  } else tk.note = { line: "The desk gave an answer this page could not read. Check again." };
  renderTake();
}

async function startTake() {
  const mine = S;
  const tk = mine && mine.tk;
  const q = tk && tk.quote;
  if (!q || tk.starting) return;
  if (Date.now() >= q.expiresAt) return tickClock();
  tk.starting = true;
  tk.quote = null; // the quote is spent from the page's point of view: it can be sent once
  mine.startedTake = { job: q.job, take: q.take };
  renderTake();
  try {
    const r = await api.runStart(mine.project, { quote: q.id, confirm_usd: q.usd });
    if (S !== mine) return;
    if (r && r.run) {
      mine.sawRunning.add(r.run.id);
      mine.runStatus = { ...(mine.runStatus || { runner: "live", unfinished: [] }), run: r.run, busy: { project: mine.project, job: q.job } };
    }
  } catch (e) {
    if (S !== mine) return toast(errorText(e), "error");
    const line = e instanceof ApiError && e.status === 0
      ? `${errorText(e)} The page cannot tell whether the take was sent; the state below is what the desk reports.`
      : errorText(e);
    if (S.tk === tk) {
      tk.note = { line, lines: e && Array.isArray(e.lines) ? e.lines : [] };
      tk.facts = null; // what it would send now
    }
    else toast(line, "error");
  } finally {
    tk.starting = false;
  }
  if (S !== mine) return;
  renderTake();
  loadRun();
}
