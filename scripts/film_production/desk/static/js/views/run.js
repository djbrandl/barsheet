// barsheet: a take, the left half of Shoot (shoot.js): one form of all it is made of (its name, its shots, its model with that
// model's settings, its length, its prompt, its budget), saved by Update Take and taken back by Cancel; what is attached to it,
// put on and taken off at once; and on the right what became of the last press: a video being made, one refused, one paid for
// and not here yet. genBar says whether Generate Video can be pressed, why not, and what it does.

import { LINKS } from "../schema.js";
import { held, hold, letGo } from "../kept.js";
import { api, ApiError, pUrl } from "../api.js";
import { h, add, clear, fmt, button, field, spinner, toast, attempt, modal, errorText, openFile, patch } from "../ui.js";
import { act, byAi } from "../icons.js";
import { activityItem, undoItem } from "../activity.js";
import { openJobForm, openJobAdd, openFlagAdd } from "../forms.js";
import { packagePanel } from "../panels.js";
import { versionMenu } from "../verdicts.js";
import { runPanel, quoteFacts, sendsRows, missingView, timeRow, budgetRow, budgetOver, paidRow, routeWords } from "../runs.js";
import { stepHref, QUEUE_HREF } from "../nav.js";
import { jobHref } from "../place.js";
import { S, afterWrite, paintBar, hrefOf, modelJob, entryOf, FORMS, formKey, saveFirst, unsavedIn } from "../shootstate.js";
import { continuityLines } from "../continuity.js";
import { askDraft } from "../routines.js";
import { setBar, afterSave, note, briefMessage, fillMessage, rehearseMessage, catchUp } from "../bar.js";
import { redraw, props, formOf, madeBy, whoKey, links, plainHead, columns, changedUnder } from "../thing.js";
import { ref, fieldOf } from "../kinds.js";
import { copyItem, newTakeFrom, removeItem, spentStays, rehearseRun } from "../things.js";
import { openByHand } from "../byhand.js";
import { ownVideo, openOwnVideo } from "../ownvideo.js";
import { loraStack, sendLoras } from "../looks.js";
import { tipsOf, dropTips, onTips } from "../tips.js";
import { lookedUp } from "../lookedup.js";
import { titleOf, numberOf, shortTitle, inWords, known, say, nameOf } from "../names.js";
import { MODELS } from "../words.js";
import { ai } from "../models.js";
import { follows, followsWords, openFollowClip } from "../followclip.js";

const RESOLUTIONS = ["480p", "720p", "1080p"];
const PRICE_DEBOUNCE_MS = 400;

const typedKey = (job) => `${S.project}\n${job.id}\n${job.target}`;
const AWAITED = new Map(); // "<project>\n<job>" -> the version Claude was asked to rewrite: the next one is shown with what it changed

const enc = encodeURIComponent;
const arr = (x) => (Array.isArray(x) ? x : []);

/** What the job itself has against a video of it: the same failure twice, each locked lock its prompt lacks, each real design with no source picture. */
const against = (job) => [...(job.same_failure || []), ...(job.lock_notices || []), ...(job.real_notices || [])];

/** The prompt of a take is being rewritten by Claude: when the new version is there, the take shows what it changed. */
export function awaitRewrite(project, job) {
  AWAITED.set(`${project}\n${job.id}`, job.prompt ? job.prompt.v : "");
}

/** Build Prompt: the assistant writes this model's prompt from the take's brief (its scene, beats, shots, pictures, spoken words).
    Why it cannot now is said; nothing is asked of an assistant over words that are not saved. */
function buildPressed(job) {
  const P = S.pane;
  const why = job.target === "own" ? "Your own video has no prompt: choose a model first."
    : job.archived ? `Archived. ${act("unarchive_take").words}, under More, brings it back.`
    : S.ctx.writesPrompt(job) ? `${ai()} is writing its prompt already.`
    : P && P.F && P.F.dirty() ? `${act("update_take").words} first, or ${act("cancel").words}: the prompt is built for the model that is saved.` : "";
  if (why) return void toast(why, "error");
  rewrite(job);
}

function rewrite(job) {
  awaitRewrite(S.project, job);
  S.ctx.discuss("project", "The world's conversation", { mode: "do", send: true, text: job.rehearses ? rehearseMessage(job.id, job.rehearses, !(job.prompt && job.prompt.v)) : (job.prompt && job.prompt.v ? briefMessage : fillMessage)(job.id, job.target) });
}

/** The press that ties a take to its brief: {label, first, onClick}, when it does not send some of its shots' pictures, or its
    prompt leaves out a picture, a shot or spoken words; null when nothing is missing. `mend`: the prompt breaks its model's guide. */
function mendOf(job, mend = false) {
  const { unsent = [], unnamed = [], unsaid = [] } = job.pictures || {};
  const has = !!(job.prompt && job.prompt.v);
  if (!has || (!unsent.length && !unnamed.length && !unsaid.length && !mend)) {
    if (has || !unsent.length) return null;
  }
  return {
    label: unsent.length ? (has ? byAi : (x) => x)(act("attach", "Attach What Is Missing")) : act("write_ai", unnamed.length ? `Have ${ai()} Name the Pictures` : `Have ${ai()} Fix the Prompt`),
    onClick: async (e) => {
      const b = e.currentTarget;
      b.disabled = true;
      if (unsent.length) {
        const res = await attempt(() => api.set(S.project, { op: "job.ref.fill", scene: job.scene, id: job.id }));
        if (!res) { b.disabled = false; return; }
        afterSave(S.ctx, res, "Attached. It sends everything its shots have now.");
      }
      if (has) rewrite(job);
      if (S) await afterWrite(S.project);
    },
  };
}

// ----------------------------------------------------------------------------- the take's part of the page's state
export const runState = () => ({
  openFolds: new Set(), // the folds of the page left open
  queueRows: null, // the run queue, once read
  jobKey: null,
  pane: null,
  priceTimer: 0,
  priceSeq: 0,
  tk: null, // the paid generation of the job on screen; dropped with the job, quote included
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
});

/** The page is on: suggestions for the prompt on screen are shown as they come. */
export function openRunPart() {
  const mine = S;
  mine.deaf = onTips((project, job) => { if (S === mine && project === mine.project && mine.jobKey === job) paintTips(); });
}

/** Another take, or none, is shown; `gone`: the page is left. */
export function closeRunPart(gone = false) {
  clearTimeout(S.priceTimer);
  clearTake();
  if (S.pane) {
    if (S.pane.local) S.pane.local.stop();
    const { F, formKey: key } = S.pane;
    const x = FORMS.get(key);
    if (x) x.left = F.dirty();
    if (S.pane.unjoin) S.pane.unjoin();
    if (x && !x.left && !F.drafts.size && !F.busy()) FORMS.delete(key);
  }
  S.jobKey = null;
  S.pane = null;
  if (!gone) return;
  S.deaf();
  clearTimeout(S.runTimer);
}

/**
 * The server's answer to "can this job run, and how" (runs engine, run_view): {kind: paid|local|null, route, why_not}.
 * A why_not means it cannot run, whatever the kind.
 */
function runOf(job) {
  return job.run || { kind: null, route: null, why_not: null };
}

// ----------------------------------------------------------------------------- the take on the page
const thread = (job) => `job:${job.id}`;
const seconds = (x) => (typeof x === "number" ? `${Number(x.toFixed(2))} s` : "");

/** What a picture or file of the library is called. */
const pictureName = (id) => nameOf(`library:${id}`, "a picture that is gone");

/** A scene, or a shot, that no take films yet. */
export function showNoRun(sel, tests) {
  const scenes = arr(S.ctx.data && S.ctx.data.scenes);
  const scene = sel.scene ? scenes.find((s) => s.id === sel.scene) : scenes.find((s) => s.shots > 0); // in the film's order
  const name = sel.shot ? titleOf(`shot:${sel.shot}`) : scene ? titleOf(`scene:${scene.id}`) : "No scenes yet";
  const shots = scene && scene.shots;
  redraw(S.detail, ["none", name, shots, sel.shot, S.data.tests.length], () => columns(h("div", {}, plainHead(name),
    h("p", { class: "muted" }, sel.shot ? "No take films this shot yet. A take sends one prompt and its pictures to a video model, and keeps each video that comes back as a version."
      : shots ? "No takes yet. A take films some or all of the scene's shots in one go: it sends one prompt and its pictures to a video model, and keeps each video that comes back as a version."
        : "It has no shots yet, so there is nothing to film. Its shots are made on the Storyboard."), tests)));
  const open = { label: act("add_take"), onClick: () => openJobAdd(S.ctx, scene ? scene.id : null, (jid) => S && S.ctx.navigate(jobHref(S.ctx, { id: jid })), sel.shot ? [sel.shot] : undefined) };
  setBar(!shots ? { main: { label: act("open", "Go to the Storyboard"), href: hrefOf("storyboard", scene ? scene.id : null) } }
    : sel.shot ? { main: open } : { main: { label: act("write_ai", `Have ${ai()} Write a Take`), onClick: () => askDraft(S.ctx, "scenes-to-prompt", scene.id) }, others: [open] });
}

function formFor(job) {
  const key = formKey(S.project, job.id);
  if (!FORMS.has(key)) {
    const F = formOf(S.ctx, { said: "Take updated." });
    F.onChange(() => { if (S && S.pane && S.pane.F === F) formMoved(); });
    FORMS.set(key, { F, left: false });
  }
  const x = FORMS.get(key);
  x.left = false; // it is on the page again: what it holds is seen there
  return { F: x.F, key };
}

/** The model chosen in the form and not saved yet; null while it is the one the take has. */
function chosenModel(job, P) {
  const el = P.model.querySelector("select");
  return el && el.value !== String(job.target || "") ? el.value : null;
}

/** Something in the form was typed, chosen, saved or taken back. */
function formMoved() {
  const job = currentJob();
  if (!job) return;
  paintSettings(job);
  if (S.tk) paintGoing(); // its presses that start a video wait for the form too
  else paintBar();
}

/** The take in its half of the page, patched where it changed. */
export function showRun(job) {
  const runSig = JSON.stringify([runOf(job), runOf(job).kind === "local" ? job.pictures : null]); // a local render that sends other pictures is checked again
  if (S.jobKey !== job.id || S.pane.runSig !== runSig) buildJobPane(job, runSig);
  const P = S.pane;
  const rev = S.ctx.data ? S.ctx.data.rev : null;
  if (rev !== P.pkgRev) {
    P.pkgRev = rev;
    P.pkg.reload();
    if (S.tk) S.tk.facts = null; // the ledger moved: what would be sent is read again
    if (P.local && ["ready", "refused"].includes(P.local.now().phase)) P.local.prepare();
  }
  // the take's own facts moved (its model, quality or prompt changed here): the server is asked again whether and how it runs
  const jobKey = JSON.stringify([job.grade, job.run, job.prompt, job.pictures, job.settings, job.duration_s, job.guide && job.guide.name, job.takes.length]);
  if (jobKey !== P.jobFacts) {
    if (P.jobFacts !== undefined && S.tk) S.tk.facts = S.tk.quote = S.tk.refused = null;
    P.jobFacts = jobKey;
  }
  const m = modelJob(job);
  const key = thread(job);
  redraw(P.name, [known(key), job.rehearses, rehearsalsOf(job).map((j) => [j.id, j.takes.length]), job.replaces, job.history, known(`scene:${job.scene}`)], () => headView(job));
  redraw(P.basics, [known(key), job.shots, shotsOf(job).map((id) => known(`shot:${id}`)), job.made], () => props(S.ctx, key, [
    { key: "name", kind: "text", value: (known(key) || {}).own ? known(key).name : "", placeholder: (known(key) || {}).name, by: (job.made || {}).name, body: setter(job)("name") },
    { key: "shots", kind: "checks", value: job.shots, options: shotsOf(job).map((id) => [id, shortTitle(`shot:${id}`)]), by: (job.made || {}).shots, body: setter(job)("shots"), empty: "The scene has no shots" }], P.F));
  redraw(P.model, [job.target, (job.made || {}).target], () => props(S.ctx, key, [
    { key: "target", kind: "select", value: job.target, options: Object.entries(MODELS), by: (job.made || {}).target, body: setter(job)("target") }], P.F));
  paintSettings(job);
  if (P.kind === "own") {
    paintOwn(job);
    return void paintGoing();
  }
  paintPrompt(job);
  paintTips();
  redraw(P.money, [P.kind, job.cap, job.spend], () => (P.kind === "paid" ? moneyView(job, P) : null));
  redraw(P.attached, [job.target, job.pictures, m && m.refs, m && m.held, job.follows, job.guide && job.guide.name, arr(m && m.refs).map((r) => [entryOf(r.ref), pictureName(r.ref)])], () => attachedView(job, m));
  patch(P.locks, JSON.stringify([job.locks || [], job.continuity]), () => locksView(job));
  if (P.cap) patch(P.cap, JSON.stringify([job.cap, job.spend]), () => capView(job));
  patch(P.count, JSON.stringify([job.takes.length, S.data.caps]), () => countLine(job, S.data.caps));
  paintGoing();
}

/** A fold of the page; which are open holds from take to take. */
function fold(title, ...body) {
  const open = S.openFolds;
  return h("details", { class: "fold-p", open: open.has(title), on: { toggle: (e) => { if (e.target === e.currentTarget) open[e.currentTarget.open ? "add" : "delete"](title); } } },
    h("summary", {}, title), body);
}

/** The page of one take. The server's run.kind picks what makes its video: the local render, the paid one, or its reason why not. */
function buildJobPane(job, runSig) {
  const run0 = runOf(job);
  const kind = run0.why_not ? null : run0.kind; // the server's reason stands for the press whenever it gives one
  closeRunPart();
  S.jobKey = job.id;
  const { F, key } = formFor(job);
  const box = () => h("div", {});
  const P = { runSig, kind, F, formKey: key, project: S.project, jobId: job.id, clash: box(), live: box(), name: box(), basics: box(), model: box(), settings: box(), money: box(), attached: box(), locks: box(), count: box(), sends: box(), cap: null, head: box(), text: h("div", { class: "prompt-room" }) };
  P.out = h("div", { class: "fm-out" });
  P.pkg = packagePanel(S.ctx, job.id, P.out);
  P.pkgRev = S.ctx.data ? S.ctx.data.rev : null;
  S.pane = P;
  if (kind === "own") {
    P.own = ownVideo(S.ctx, job, () => finishRun());
    add(clear(S.runHost), P.name, P.basics, P.model, P.settings, P.head, P.own.el);
    add(P.live, P.earlier = box()); // paid requests from before the take was changed to this
    add(clear(S.liveHost), P.live);
    return;
  }
  buildPrompt(job, P);
  let sends = [P.sends];
  if (kind === "local") {
    P.local = runPanel(S.ctx, { kind: "local", item: job.id, page: { facts: P.sends, changed: () => S && S.pane === P && P.local && paintBar() } });
    add(P.live, P.local.el, P.stop = box());
  } else if (kind === "paid") sends = paidSection(job, P);
  if (kind !== "paid") add(P.live, P.earlier = h("div", {})); // paid requests from before the take was changed to this
  add(clear(S.liveHost), P.live);
  add(clear(S.runHost), P.name, P.basics, P.model, P.settings, P.head, P.clash, P.text, P.money, P.attached,
    kind ? fold("Exactly what is sent", sends) : null,
    fold("What must stay the same", P.locks),
    fold("Other models, and the package", P.out, P.pkg.el, P.count, h("div", { class: "row" }, button(act("settings", "Every Setting"), { small: true, onClick: () => openJobForm(S.ctx, job.id, () => (S && S.pane && S.pane.jobId === job.id ? S.pane.local : null)) }))));
  if (P.price) P.price();
}

/** What stands over the drop box of a take whose videos are the director's own files. */
function paintOwn(job) {
  redraw(S.pane.head, [job.earlier && job.earlier.length], () => h("div", {}, h("h2", {}, MODELS.own),
    h("p", { class: "muted" }, `Nothing is made here: no prompt, no settings, no cost. Drop a video in, and it is this take's next version, to watch and use like any other.${arr(job.earlier).length ? " The prompts it had are kept: choose their model again and they come back." : ""}`)));
}

// ---- its properties
const H3_SIZES = [["1344x768", "1344 x 768, wide"], ["1280x704", "1280 x 704, wide"], ["960x544", "960 x 544, wide and quicker"], ["768x1344", "768 x 1344, tall"], ["544x960", "544 x 960, tall and quicker"], ["1024x1024", "1024 x 1024, square"]];
const whole = (what) => (v) => { if (String(v).trim() === "") return ""; const n = Number(v); if (!Number.isInteger(n) || n < 0) throw new Error(`${what} is a whole number, or empty.`); return n; };

/** The version an H3 take in one part continues from; null for a chain. Its choices: nothing, the version in use of the shot just before, the rest. */
function continuesRow(job, row) {
  const c = job.continues;
  if (!c) return null;
  const named = (v) => (v === "" ? "No version chosen yet" : `${inWords(`take:${v}`)}${job.carries_on && job.carries_on.there ? "" : ", not there any more"}`);
  return row("context_from", { kind: "select", value: c.now || (c.open ? "" : "none"), show: named,
    options: [...(c.open ? [["", named("")]] : []), ["none", "Nothing"], ...arr(c.choices).map((x) => [x.take, `${inWords(`take:${x.take}`)}${x.before ? ", in use for the shot just before" : ""}`])] });
}

/** What the take's model can be set to, as rows beside its length. */
function settingRows(job, set, made) {
  const { quality, aspect, sound, h3 } = job.settings || {};
  const row = (key, more) => ({ key, by: made[key], body: set(key), ...more });
  if (h3) return [
    continuesRow(job, row),
    row("h3_size", { kind: "pick", value: h3.size, options: H3_SIZES, show: (v) => v.replace("x", " x ") }),
    h3.chain ? null : row("h3_final", { kind: "select", value: h3.final ? "1" : "0", options: [["0", "Draft, quicker"], ["1", "Final, slower"]], parse: (v) => v === "1" }),
    row("steps", { kind: "num", value: h3.steps_set ? h3.steps : "", placeholder: `${h3.steps}, the usual`, parse: whole("The number of steps") }),
    h3.chain ? null : row("h3_seed", { kind: "num", value: h3.seed, placeholder: "Another each time", parse: whole("A seed") }),
    h3.chain ? null : { key: "h3_loras", by: made.h3_loras, node: h("div", { class: "props-say" }, h3.loras.map((x) => h("div", {}, `${loraWords(x.lora)}, ${x.strength}`)),
      h("button", { type: "button", class: "linkish", dataset: { key: "loras" }, on: { click: () => openLoras(job, h3.loras) } }, h3.loras.length ? "Change Them" : "None. Add One")) },
  ];
  if (!quality) return [];
  return [
    row("quality", { kind: "select", value: quality.now, options: quality.choices }),
    row("aspect", { kind: "select", value: aspect.now, options: aspect.choices }),
    row("sound", { kind: "select", value: sound ? "1" : "0", options: [["1", "The model makes it"], ["0", "Silent"]], parse: (v) => v === "1" }),
  ];
}

export const loraWords = (path) => String(path).split("/").pop().replace(/\.safetensors$/, "");

/** The LoRAs an H3 take is made with, in order, each with its strength. They have a form of their own. */
function openLoras(job, now) {
  const out = h("div", { class: "hint red", attrs: { role: "alert" } });
  const stack = loraStack(() => { out.textContent = ""; }, true);
  stack.set(now.map((x) => ({ path: x.lora.replaceAll("/", "\\"), strength: String(x.strength), on: true, trigger: "" })));
  modal({ title: `LoRAs of ${titleOf(thread(job))}`, wide: true, body: [h("p", { class: "muted small" }, "They change the look or the motion of this take only. Any trigger words go in the prompt."), stack.el, out],
    actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("save"), kind: "primary", onClick: async (close) => {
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

/** Its number and where it stands, what it took over from, and its rehearsals. */
function headView(job) {
  const key = thread(job);
  const old = job.replaces ? `It ${job.replaces}.` : job.history;
  const played = rehearsalsOf(job).flatMap((j) => (j.takes.length ? [j.takes[j.takes.length - 1]].map((t) => ({ key: `take:${j.id}/${t.n}`, href: jobHref(S.ctx, j, t.n) })) : [{ key: `job:${j.id}`, href: jobHref(S.ctx, j) }]));
  const rehearsed = job.rehearses && known(`job:${job.rehearses}`);
  return h("div", {}, plainHead(numberOf(key), key),
    old ? h("p", { class: "muted small" }, say(old, job.scene)) : null,
    rehearsed || played.length ? links(rehearsed ? [LINKS.job.job, [ref(`job:${job.rehearses}`, jobHref(S.ctx, { id: job.rehearses }))]] : null,
      played.length ? [LINKS.job.take, played.map((x) => ref(x.key, x.href))] : null) : null);
}

/** The op that sets one property of the take. */
const setter = (job) => (k) => (v) => ({ op: "job.set", scene: job.scene, id: job.id, [k]: v });
/** The shots of its scene, in their order. */
const shotsOf = (job) => arr((arr(S.model && S.model.scenes).find((x) => x.sid === job.scene) || {}).shots).map((x) => x.id).sort((a, b) => (known(`shot:${a}`) || {}).n - (known(`shot:${b}`) || {}).n);

/** What belongs to the model it has: its settings and the length. Another one chosen and not saved has its own, so these go. */
function paintSettings(job) {
  const P = S.pane;
  const next = chosenModel(job, P);
  const byHand = Boolean((modelJob(job) || {}).sends_hand);
  redraw(P.settings, [next !== null, byHand, job.target, job.settings, job.duration_s, job.made, job.guide && [job.guide.name, job.guide.exists], job.follows, job.carries_on, job.continues, arr(job.continues && job.continues.choices).map((x) => inWords(`take:${x.take}`))], () => {
    if (next !== null) return h("p", { class: "muted small tk-next", attrs: { role: "status" } }, `Its own prompt and settings show after ${act("update_take").words}.`);
    const made = job.made || {};
    const set = setter(job);
    return h("div", { class: "tk-settings" }, byHand ? h("p", { class: "small" }, BY_HAND) : null, props(S.ctx, thread(job), [
      { key: "duration", kind: "text", value: seconds(job.duration_s), by: made.duration_s, made: "duration_s", body: set("duration"),
        parse: (v) => { const n = Number(String(v).replace(/\s*s$/i, "").replace(",", ".")); if (!(n > 0)) throw new Error("The length is a number of seconds above 0."); return n; } },
      ...settingRows(job, set, made),
      job.guide && job.target !== "own" ? { key: "guide", node: h("div", { class: "props-say" }, h("button", { type: "button", class: "linkish", on: { click: () => openFile(job.guide, S.project) } }, followsWords(job.follows) || job.guide.name), job.guide.exists ? null : " (not on disk)") } : null,
    ], P.F), whoKey(Object.values(made).includes("ai")));
  });
}

/** What a paid take may cost, and what it has cost. */
function moneyView(job, P) {
  const { project } = P;
  const spent = job.spend ? job.spend.usd : 0;
  return props(S.ctx, thread(job), [
    { key: "budget", kind: "num", value: job.cap ? job.cap.usd : "",
      parse: (v) => { const n = Math.round(Number(String(v).replace(/^\$/, "").replace(",", ".")) * 100) / 100; if (!(n > 0)) throw new Error("The budget is a number of dollars above 0."); return n; },
      send: async (usd) => {
        const res = await api.takeCap(project, { job: job.id, usd });
        if (S && S.tk && S.tk.jobId === job.id) S.tk.refused = null; // a refusal at the budget was about the old one
        return res;
      } },
    { key: "spent", label: "Spent", node: h("div", { class: "props-say" }, `${money(spent)}${job.spend && job.spend.unpriced ? `, ${job.spend.unpriced} not priced` : ""}`) }], P.F);
}

export const ROLE_WORDS = { look: "for the look", prop: "a prop", first: "first picture", last: "last picture", anchor: "at a moment", panel: "a panel", guide: "guide video", voice: "voice", music: "music", sound: "sound" };

/** What the take sends, in its order, each with the number its prompt calls it by, the press that puts another in its place, the
    one that takes it off, and under them the one that attaches one more. Both act at once. heldAt: the seconds at which H3 is given
    a line's recording to say. */
function attachedView(job, m) {
  const refs = arr(m && m.refs);
  const heldAt = (m && m.held) || {};
  const people = [...new Set(refs.flatMap((r) => { const e = entryOf(r.ref); return [...arr(e && e.cast).map((n) => `cast:${n}`), ...arr(e && e.locations).map((n) => `place:${n}`), ...arr(e && e.props).map((n) => `prop:${n}`)]; }))];
  const drop = (r) => async (e) => {
    e.currentTarget.disabled = true;
    const res = await attempt(() => api.set(S.project, { op: "job.ref.remove", scene: job.scene, id: job.id, ref: r.ref, role: r.role }));
    if (res) afterSave(S.ctx, res, "Removed from this take. It stays in Assets.");
    if (S) await afterWrite(S.project);
  };
  const count = { video: job.guide && !job.follows ? 1 : 0 }; // its blockout goes before them
  const unsent = arr(job.pictures && job.pictures.unsent).length;
  const mend = unsent ? mendOf(job) : null;
  return h("div", {}, h("h2", { title: fieldOf("job", "refs").help }, "Attached"),
    refs.length ? h("ol", { class: "tk-refs" }, refs.map((r) => {
      const e = entryOf(r.ref);
      const f = e && e.file;
      const name = pictureName(r.ref);
      const held = arr(heldAt[r.ref]);
      const sort = f && KIND_WORDS[f.kind] && !held.length ? f.kind : null;
      count[sort] = (count[sort] || 0) + 1;
      const called = held.length ? `Heard at ${held.map((x) => seconds(x)).join(" and ")}:` : sort ? `${sort === "image" && job.target === "h3" ? "Picture" : KIND_WORDS[sort]} ${count[sort]}` : "";
      return h("li", {},
        f && f.exists && f.kind === "image" ? h("button", { type: "button", class: "tk-thumb", title: `${name}: look at it, or send another in its place`, on: { click: () => openSent(job, r, called) } }, h("img", { src: f.url, alt: name, loading: "lazy" }))
          : f && f.exists && f.kind === "audio" ? h("audio", { src: f.url, controls: true, preload: "none", attrs: { "aria-label": name } })
            : f && f.exists ? h("button", { type: "button", class: "linkish", on: { click: () => openFile(f, S.project) } }, act("open").words) : h("span", { class: "faint small" }, "not on disk"),
        h("div", { class: "tk-ref" }, called ? h("b", {}, called) : null, h("span", {}, name, ROLE_WORDS[r.role] ? h("span", { class: "faint" }, `, ${ROLE_WORDS[r.role]}`) : null)),
        button(act("detach"), { small: true, kind: "ghost", title: `Do not send ${name}. It stays in Assets.`, onClick: drop(r) }));
    })) : h("p", { class: "muted" }, "Nothing is attached: only the words are sent."),
    unsent ? h("p", { class: "small muted" }, `${unsent === 1 ? "One thing its shots have is" : `${unsent} things its shots have are`} not attached.`) : null,
    h("div", { class: "row wrap" }, button(act("attach"), { small: true, onClick: () => addPicture(job, refs) }),
      follows(S.model, job.target) ? button(act("follow_clip"), { small: true, title: "The take moves as a clip does: its depth, its skeleton, its motion or the clip itself", onClick: () => openFollowClip(S.ctx, { job: { ...job, refs }, model: S.model, onDone: () => S && afterWrite(S.project) }) }) : null,
      mend ? button(mend.label, { small: true, kind: "ghost", onClick: mend.onClick }) : null),
    people.length ? links([LINKS.job.cast, people.map((k) => ref(k.replace(/^place:/, "location:"), hrefOf("assets", k)))]) : null);
}
const KIND_WORDS = { image: "Image", video: "Video", audio: "Audio" };

/** One picture the take sends, large, and the others there are of the same person or place: one press puts another in its place, so
    the prompt's number for it stays. */
function openSent(job, r, called) {
  const e = entryOf(r.ref);
  const lib = arr(S.model && S.model.library);
  const same = (x) => x.id !== e.id && x.kind === "image" && !x.to_make && x.file && x.file.exists && (arr(x.cast).some((n) => arr(e.cast).includes(n)) || arr(x.locations).some((n) => arr(e.locations).includes(n)) || arr(x.props).some((n) => arr(e.props).includes(n)));
  const inUse = new Set([...arr(S.model.cast).map((c) => c.sheet), ...arr(S.model.locations).map((l) => l.plate), ...arr(S.model.props).map((p) => p.picture)].map((f) => (f && f.path) || f).filter(Boolean));
  const others = lib.filter(same).sort((a, b) => inUse.has(b.path) - inUse.has(a.path));
  const out = h("div", { class: "hint red", attrs: { role: "alert" } });
  const m = modal({ title: `${called}: ${pictureName(e.id)}`, wide: true, body: [h("img", { class: "pic-big", src: e.file.url, alt: pictureName(e.id) }),
    others.length ? [h("h3", {}, "Send another in its place"), h("div", { class: "sent choose" }, others.map((x) => h("button", { type: "button", class: "sent-pick", on: { click: async () => {
      try {
        const res = await api.set(S.project, { op: "job.ref.set", scene: job.scene, id: job.id, ref: e.id, role: r.role, by: x.id });
        m.close();
        afterSave(S.ctx, res, `Saved. ${called} is another picture now.`);
      } catch (err) {
        out.textContent = errorText(err);
        return;
      }
      if (S) await afterWrite(S.project);
    } } }, h("img", { src: x.file.url, alt: "", loading: "lazy" }), h("span", {}, pictureName(x.id), inUse.has(x.path) ? h("span", { class: "faint" }, ", in use now") : null))))] : h("p", { class: "muted" }, "There is no other picture of it."), out],
  actions: [{ label: act("open", "Open It on Assets"), onClick: (close) => { close(); S.ctx.navigate(hrefOf("assets", `library:${e.id}`)); } }, { label: act("cancel", "Close"), kind: "ghost" }] });
}

/** Choose what else the take sends, by its picture. */
function addPicture(job, refs) {
  const there = new Set(refs.map((r) => r.ref));
  const roles = ((S.model && S.model.vocab && S.model.vocab.target_roles) || {})[job.target] || [];
  const roleOf = (e) => arr(e.tags).map((t) => (t === "style" ? "look" : t)).find((t) => roles.includes(t)) || (arr(e.cast).length ? "character" : arr(e.locations).length ? "location" : e.kind === "audio" ? "sound" : e.kind === "video" ? "guide" : "prop");
  const all = arr(S.model && S.model.library).filter((e) => e.kind !== "model" && !there.has(e.id) && e.file && e.file.exists && roles.includes(roleOf(e)));
  const out = h("div", { class: "hint red", attrs: { role: "alert" } });
  const m = modal({ title: `${act("attach").words} a picture or a file`, wide: true, body: [
    all.length ? h("div", { class: "sent choose" }, all.map((e) => h("button", { type: "button", class: "sent-pick", on: { click: async () => {
      try {
        const res = await api.set(S.project, { op: "job.ref.add", scene: job.scene, id: job.id, ref: e.id, role: roleOf(e) });
        m.close();
        afterSave(S.ctx, res, `Attached: ${pictureName(e.id)}.`);
      } catch (err) {
        out.textContent = errorText(err);
        return;
      }
      if (S) await afterWrite(S.project);
    } } }, e.file.kind === "image" ? h("img", { src: e.file.url, alt: "", loading: "lazy" }) : h("div", { class: "sent-file" }, e.file.kind), h("span", {}, pictureName(e.id)))))
      : h("p", { class: "muted" }, "Every picture this model can take is sent already. New ones are made or added on Assets."), out],
  actions: [{ label: act("open", "Go to Assets"), onClick: (close) => { close(); S.ctx.navigate(hrefOf("assets")); } }, { label: act("cancel", "Close"), kind: "ghost" }] });
}

// ---- its prompt
function buildPrompt(job, P) {
  P.boxKey = typedKey(job); // whose words stand in the box
  P.area = h("textarea", { class: "prompt-box", placeholder: `No prompt yet for this model. Write it here, or press ${act("build_prompt").words}: ${ai()} writes it from the scene, its beats and its shots.`, dataset: { kept: "", key: `prompt:${job.id}` }, attrs: { "aria-label": "Prompt" } });
  P.area.readOnly = Boolean(job.prompt && job.prompt.v); // until the one in use is read: nothing is typed over words that were not seen
  P.over = P.area.defaultValue = ""; // the saved prompt that the words in the box were typed over
  P.area.addEventListener("input", () => {
    if (typed(P)) keepWords(P, P.over);
    else { P.over = P.area.defaultValue; dropWords(P); }
    paintClash(P);
    P.F.changed();
  });
  P.area.addEventListener("keydown", (e) => { if (e.key === "s" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); updateTake(); } });
  P.changes = h("div", { hidden: true });
  P.tips = h("div", { class: "tips", hidden: true, attrs: { "aria-live": "polite" } });
  add(P.text, P.tips, P.changes, P.area);
  const { label } = fieldOf("job", "prompt");
  P.unjoin = P.F.add({ label, dirty: () => typed(P), clash: () => clashes(P), save: () => savePrompt(P), reset: () => { takeSaved(P); if (S && S.pane === P) paintTips(); },
    refuse: (why) => { if (typed(P)) keepWords(P, P.over, why); paintClash(P); return P.clash.isConnected; },
    first: () => { const now = arr(S && S.data && S.data.jobs).find((j) => j.id === P.jobId); return Boolean(now && S.pane === P && chosenModel(now, P) !== null); }, // the words are of the model it still has
    fields: () => (P.area.readOnly ? [] : [{ key: "prompt", label, value: P.area.value, saved: P.area.defaultValue, changed: typed(P) }]) });
}

const typed = (P) => P.area.value !== P.area.defaultValue && Boolean(P.area.value.trim() || P.area.defaultValue.trim());
/** Whether the prompt in use became another one after the director typed in the box. */
const clashes = (P) => typed(P) && P.over !== P.area.defaultValue;
/** The words of the box are kept, with the saved prompt they were typed over; null: over what comes of the save that is on its way. why: they
    were refused. */
function keepWords(P, over, why = "") {
  P.F.drafts.set(P.boxKey, { value: P.area.value, over, why });
  hold(P.boxKey, { text: P.area.value, over });
}
function dropWords(P, key = P.boxKey) {
  P.F.drafts.delete(key);
  letGo(key);
}
function takeSaved(P) {
  P.area.value = P.over = P.area.defaultValue;
  dropWords(P);
  paintClash(P);
}
function paintClash(P) {
  clear(P.clash);
  const { why } = P.F.drafts.get(P.boxKey) || {};
  if (why) add(P.clash, h("p", { class: "hint red", attrs: { role: "alert" } }, why));
  if (clashes(P)) add(P.clash, h("p", { class: "small", attrs: { role: "status" } }, changedUnder(P.area.defaultValue.trim(), true, () => { takeSaved(P); paintTips(); P.F.changed(); },
    () => { P.over = P.area.defaultValue; keepWords(P, P.over); paintClash(P); P.F.changed(); })));
}

/** The prompt in use, read again when it is another version; words being typed stay in the box. P.reading: until it is there. */
function paintPrompt(job) {
  const P = S.pane;
  const mine = readPrompt(job, P);
  if (!mine) return;
  P.reading = mine;
  mine.finally(() => { if (P.reading === mine) P.reading = null; });
}
function readPrompt(job, P) {
  const p = job.prompt;
  const key = typedKey(job);
  const sig = JSON.stringify([job.target, p && [p.v, p.mark, p.file && p.file.bytes, arr(p.versions).length], job.made && job.made.prompt]);
  return P.promptSig === sig ? null : showPrompt(job, P, sig, key);
}
async function showPrompt(job, P, sig, key) {
  const p = job.prompt;
  const before = P.promptV;
  P.promptSig = sig;
  P.promptV = p ? p.v : null;
  const vs = arr(p && p.versions).map((x) => x.v);
  const older = p ? arr(p.versions).slice(vs.indexOf(p.v) + 1) : [];
  const prev = (older.find((x) => !x.for || x.for === job.target) || {}).v || null; // another model's prompt is another text
  const many = vs.length > 1;
  add(clear(P.head), h("div", { class: "row wrap prompt-head" }, h("h2", {}, fieldOf("job", "prompt").label),
    p ? versionMenu(S.project, { scope: job.id, kind: "prompt", text: true, what: `the prompt of ${titleOf(thread(job))}` }, p, promptMoved)
      : arr(job.earlier).length ? versionMenu(S.project, { scope: job.id, kind: "prompt", text: true, what: `the prompt of ${titleOf(thread(job))}` }, { v: null, versions: job.earlier }, promptMoved) : null,
    prev ? P.look = button(act("compare", "What Changed"), { small: true, kind: "ghost", title: `Against ${prev}, the version before it`, onClick: () => showChanges(job, prev, P.changes.hidden) }) : null,
    P.build = button(byAi(act("build_prompt")), { small: true, kind: "ghost", title: `${ai()} writes this model's prompt from the scene, its beats, its shots and what is attached, as a new version. The one before it is kept.`, onClick: () => buildPressed(currentJob()) }),
    P.look2 = button(byAi(act("check", "Review My Prompt")), { small: true, kind: "ghost", title: `${ai()} reads it against the model's guide and your shots, and suggests changes. You apply the ones you want.`, onClick: () => reviewPrompt(currentJob()) }),
    madeBy(S.ctx, thread(job), "prompt", (job.made || {}).prompt)), p ? lookedUp(p.looked_up) : null);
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
  if (P.boxKey !== key) P.F.drafts.delete(P.boxKey); // another model's words wait in this browser for that model
  P.boxKey = key;
  P.area.defaultValue = text;
  P.area.readOnly = false;
  const kept = held(key);
  const left = P.F.drafts.get(key) || (kept && (typeof kept === "string" ? { value: kept, over: null } : { value: kept.text, over: kept.over }));
  const words = left ? left.value : text;
  if (P.area.value !== words) P.area.value = words; // the same words set again would move the cursor
  P.over = left && typeof left.over === "string" ? left.over : text;
  if (typed(P)) keepWords(P, P.over, left && left.why); else { P.over = text; dropWords(P); }
  paintClash(P);
  P.F.changed();
  const mine = `${S.project}\n${job.id}`; // as awaitRewrite keeps it: whatever model it is for
  const asked = AWAITED.get(mine);
  if (p && asked !== undefined && asked !== p.v) {
    AWAITED.delete(mine);
    note(typed(P) ? `${ai()} wrote the prompt again. Yours still stands in the box: choose there.` : many ? `${ai()} rewrote the prompt. What it changed is marked.` : `${ai()} wrote the prompt.`);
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

/** The words in the box become the prompt in use; an emptied box takes the prompt out of use, and the old one stays among its
    versions. Part of the form of `P`, the page of one take: it is that take's prompt whatever the page shows by then, and a refusal is
    thrown to the form. -> the server's answer. */
async function savePrompt(P) {
  if (P.reading) {
    await P.reading;
    if (clashes(P)) throw new Error("It was changed while you were typing. Choose at the prompt: yours, or the saved one.");
  }
  const key = P.boxKey;
  const text = P.area.value;
  const none = !text.trim();
  const res = await api.set(P.project, none ? { op: "prompt.clear", id: P.jobId, v: P.promptV } : { op: "text.new", scope: P.jobId, kind: "prompt", text });
  const left = P.F.drafts.get(key); // typed on in the meantime, here or on the same take opened again
  if (left && left.value !== text) {
    P.F.drafts.set(key, { value: left.value, over: null });
    hold(key, { text: left.value, over: null });
  } else dropWords(P, key);
  P.area.defaultValue = P.over = none ? "" : text;
  if (none && P.area.value === text) P.area.value = "";
  P.saved = true;
  if (none) dropTips(P.project, P.jobId);
  if (S && S.tk && S.pane === P) S.tk.refused = S.tk.facts = null;
  return res.change && !res.change.n && await staysOnRecord(P) ? { ...res, no_undo: "a video of this take may already have used the prompt" } : res;
}

/** Whether the last change of the take stays because of a run: a save with no number may also be one that another save came in between. */
async function staysOnRecord(P) {
  const { changes } = await api.activity(P.project, `job:${P.jobId}`).catch(() => ({}));
  return Boolean(arr(changes)[0] && changes[0].stays);
}

/** Update Take: everything changed in the form, saved. */
export async function updateTake() {
  const { F, formKey: key } = S.pane;
  if (F.busy() || !F.dirty()) return;
  const done = await F.save();
  const x = FORMS.get(key);
  if (done && x && x.F === F) x.left = false; // its page may have been left meanwhile
}

/** Cancel: everything in the form as it is saved. */
export function cancelTake() {
  const { F } = S.pane;
  F.cancel();
  if (F.dirty()) F.cancel(); // the settings of its own model came back with what was typed in them
}
export const formDirty = () => !!S.pane && S.pane.F.dirty();
/** What of the form waits for a choice between two values, and whether something else is left to save. */
export const formStands = () => (S.pane ? { clash: S.pane.F.clashes(), ready: S.pane.F.ready() } : {});
export const formBusy = () => !!S.pane && S.pane.F.busy();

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
  const shut = button(act("cancel", "Close"), { small: true, kind: "ghost", onClick: () => dropTips(S.project, job.id) });
  if (t.going) return void add(P.tips, h("div", { class: "tips-head" }, h("span", { class: "muted" }, spinner(), ` ${ai()} is reading your prompt. You can go on typing.`), shut));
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
    open.length > 1 ? button(act("accept", `Apply All ${open.length}`), { small: true, onClick: () => apply(open) }) : null, shut),
  t.rows.length ? h("ol", {}, t.rows.map((x) => h("li", { class: x.done ? "done" : "" }, h("div", { class: "tip" }, h("div", {}, h("p", {}, x.why),
    x.done ? null : h("p", { class: "tip-words" }, h("del", { class: "old" }, x.old), " ", x.new ? h("ins", { class: "new" }, x.new) : null),
    x.gone && !x.done ? h("p", { class: "small warn" }, "The prompt does not have these words any more.") : null),
  x.done ? h("span", { class: "small muted" }, "In the prompt") : button(act("accept", "Apply"), { small: true, onClick: () => apply([x]) }))))) : null);
}

/** After another version of the prompt came into use. */
export async function promptMoved() {
  if (!S) return; // the director left the page while the answer was on its way
  if (S.tk) { S.tk.refused = null; S.tk.facts = null; }
  await afterWrite(S.project);
}

// ----------------------------------------------------------------------------- the bar
/** What to look at before a video is made, each thing once, said by name. */
function noticesOf(job, more) {
  return [...new Set([...more, ...against(job)].map((x) => say(String(x), job.scene)))];
}

/** One thing to look at is said; several are one press away. */
function noticeState(lines, else_, over = [], mend = null) {
  if (over.length) return h("span", {}, h("span", { class: "red" }, over[0]), lines.length ? [" ", noticeState(lines, "", [], mend)] : null); // money is said in sight, never behind a press
  if (!lines.length) return else_;
  if (lines.length === 1 && lines[0].length < 150) return lines[0];
  return h("button", { type: "button", class: "linkish", on: { click: () => modal({ title: "Before you generate", body: [h("p", { class: "muted small" }, "None of these stops it."), h("ul", { class: "before" }, lines.map((l) => h("li", {}, l)))], actions: [{ label: act("cancel", "Close"), kind: "ghost" }, ...(mend ? [{ label: mend.label, kind: "primary", onClick: (close) => { close(); mend.onClick({ currentTarget: {} }); } }] : [])] }) } },
    lines.length === 1 ? "One thing to look at first" : `${lines.length} things to look at first`);
}

/** Why the take is behind its shots or pictures: {words, seconds (what its shots last, when that is not its length)}, or null. */
function behindOf(job) {
  const all = arr(S.aff && S.aff.affected).filter((a) => a.item === thread(job));
  const span = all.map((a) => a.kind === "length" && /shots span ([\d.]+) s/.exec(a.text || "")).find(Boolean);
  if (span) return { words: `Its shots last ${span[1]} s now, and it makes ${seconds(job.duration_s)}.`, seconds: Number(span[1]) };
  const x = all.find((a) => a.kind === "older-than");
  const since = x && /current prompt was written: (.+)$/.exec(x.text || "");
  if (since) { // each name of what changed; "Take j2", in an older answer "Job j2", is the take itself: its length, its pictures or its shots
    const names = since[1].split(", ").map((w) => ([`take ${job.id}`, `job ${job.id}`].some((x) => x.toLowerCase() === w.toLowerCase()) ? "this take" : say(w, job.scene)));
    return { words: `${cap(names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0])} changed after the prompt was written.`, seconds: null };
  }
  return x ? { words: cap(say(x.text, job.scene)).replace(/([^.])$/, "$1."), seconds: null } : null;
}

const busyElsewhere = (rs) => (rs.elsewhere && rs.other ? `Another video is being made: ${rs.other.project && rs.other.project !== S.project ? "in another world" : inWords(`job:${rs.other.job}`)}.` : "");

const rehearsalsOf = (job) => arr(S.data && S.data.jobs).filter((j) => j.rehearses === job.id);
/** A take that costs money can be seen first, made here. */
const rehearseRow = (job) => [byAi(act("rehearse", "Rehearse in H3 First")), () => rehearseRun(S.ctx, job),
  job.rehearses ? "This take is a rehearsal." : job.target === "h3" ? "It is made in H3 already, free." : job.target === "own" ? "Nothing is made here: its videos are your own."
    : !job.shots.length ? "It has no shots yet." : !job.duration_s ? "It has no length yet." : ""];

/** A sentence that is a reason, in the bar's state line, with the press that looks again. */
const looks = (words, again) => h("span", {}, h("span", { class: "red" }, words), " ", h("button", { type: "button", class: "linkish", on: { click: again } }, "Check Again"));
const sentence = (x) => cap(String(x)).replace(/([^.!?])$/, "$1.");

/**
 * Generate Video as it stands: {off (why it cannot be pressed now; "" when it can), go (what it does), title, state (the one thing that matters now),
 * look (that is something to look at first), going, stop, sig (what of the state changes the bar)}. null until the take is on the page.
 */
export function genBar(job) {
  const P = S.pane;
  if (!P || S.jobKey !== job.id) return null;
  const b = P.kind === "local" ? localGen(job, P.local.now()) : P.kind === "paid" ? paidGen(job) : null;
  if (b && b.going) return { ...b, off: "One is being made now." };
  return neverMade(job, b) || b;
}

/** Why no video can be made of a take whatever else goes on, {off, state}; null when one can. */
function neverMade(job, b) {
  const P = S.pane;
  const no = (state, off = typeof state === "string" ? state : "") => ({ off, state });
  if (job.archived) return no(`Archived. ${act("unarchive_take").words}, under More, brings it back.`);
  if (P.kind === "own") return no(job.takes.length ? "" : "It waits for your video.", "Nothing is made here: drop your own video in on the left.");
  if (S.ctx.writesPrompt(job)) return no(`${ai()} is ${job.prompt && job.prompt.v ? "rewriting" : "writing"} its prompt.`);
  if (!job.prompt || !job.prompt.v) return no(`It has no prompt yet. Write one here, or press ${act("build_prompt").words} beside it.`);
  if (!b) return no(runOf(job).why_not ? sentence(say(String(runOf(job).why_not), job.scene)) : "No video can be made of it; the desk gave no reason.");
  return null;
}

/** Queue Take as it stands beside Generate Video: {off, title, go}. That something else is being made is no reason here. */
export function queueBar(job, gen) {
  const row = arr(S.queueRows).find((r) => r.world === S.project && r.job === job.id);
  const held = row && row.said ? `${row.state === "held" ? "It was held" : "Its last start failed"}: ${row.said} ` : "";
  const f = S.tk && S.tk.facts && S.tk.facts.data;
  const paid = S.pane.kind === "paid";
  const no = neverMade(job, gen);
  const elsewhere = paid && !gen.going && f && goingOf(job.id).elsewhere;
  const off = gen.going ? gen.off : no ? no.off : row && row.state === "waits" ? "It is in the queue already."
    : !paid ? (!S.pane.local || S.pane.local.now().phase === "refused" ? gen.off : "")
      : !elsewhere || (f.gate && !f.gate.ok) || !job.cap ? gen.off
        : f.usd === null && !S.tk.quote ? "No price is on file. It can be asked for when nothing else is being made." : "";
  return { off, go: goQueue, title: `${held}${paid ? "Asks you to confirm the price first. Nothing is charged until its turn comes." : "It is made on this PC when its turn comes, free."}` };
}

/** {state, look} of a take that can go: what to look at, else what it is behind on, else `rest`. */
function readyState(job, lines, rest, over = [], mend = null) {
  const first = lines.length || over.length;
  const behind = first ? null : behindOf(job);
  return { state: behind ? behind.words : noticeState(lines, rest, over, mend), look: Boolean(first || behind) };
}

function localGen(job, L) {
  const go = goLocal;
  if (L.phase === "running") return { going: true, stop: L.stopping ? "Stopping..." : "Stop", state: L.stopping ? "Stopping it." : "Being made on this PC. You can leave this page." };
  if (L.phase === "starting") return { going: true, state: "Starting." };
  if (L.phase === "ended" && !L.earlier && L.run && L.run.state === "stopped") return { off: "", go, state: /may still/.test(L.run.said || "") ? h("span", { class: "red" }, "You stopped it, but ComfyUI may still be working on it: look at its queue.") : "You stopped it. No video was made.", sig: "stopped" };
  if (L.phase === "ended" && !L.earlier) return { off: "", go, title: "Made on this PC, free", state: L.run && L.run.state === "done" ? "On this PC, free." : h("span", { class: "red" }, "Nothing was made. The reason is on the right."), sig: `ended ${L.run && L.run.state}` };
  if (L.other) return { off: "Something else is being made on this PC now.", state: "Something else is being made on this PC now." };
  if (L.phase === "refused") { const why = sentence(say(String(arr(L.error && L.error.lines)[0] || errorText(L.error)), job.scene)); return { off: why, state: looks("It cannot be made as it is: the reason is on the right.", () => S.pane.local.prepare()), sig: `refused ${why}` }; }
  if (L.phase !== "ready") return { off: "Reading what it would send.", state: "Reading what it would send." };
  const q = L.quote;
  const moved = arr(q.changed);
  const lines = noticesOf(job, [...(Array.isArray(q.problems) ? q.problems : q.problems ? [q.problems] : []), ...arr(q.notices)]);
  return { off: "", go, title: "Made on this PC, free", sig: JSON.stringify([lines, moved, q.mark, behindOf(job)]),
    ...(moved.length ? { state: "Nothing was started: what it sends has changed since you looked. Look, then press again.", look: true } : readyState(job, lines, sentence(`On this PC, free${q.time ? `. ${q.time}` : ""}`), [], mendOf(job))) };
}

/** What is on the page is not what would be made: said, and nothing starts. Every press that starts a video asks this again when its turn comes. */
function notSaved(said = "Nothing was started.") {
  const words = S && S.jobKey ? unsavedIn(S.project, S.jobKey) : "";
  if (words) note(`${said} ${words}`);
  return Boolean(words);
}

/** The free check when the last one is spent, then the start. */
async function goLocal() {
  const P = S.pane;
  if (notSaved()) return;
  if (P.local.now().phase !== "ready") await P.local.prepare();
  if (!S || S.pane !== P || P.local.now().phase !== "ready" || notSaved()) return;
  await P.local.start(); // it looks at the form once more, after its own check
  if (S && S.pane === P && P.local.now().phase === "ready") notSaved();
}

function paidGen(job) {
  const tk = S.tk;
  const st = S.runStatus;
  const rs = goingOf(job.id);
  const phase = phaseOf(tk, rs);
  const f = tk.facts && tk.facts.data;
  const again = () => { tk.refused = null; tk.facts = null; paintGoing(); };
  const over = (b) => (b && b.over ? [budgetOver(b)] : []);
  const refused = (words, more = words, press = again) => ({ off: words, state: looks(words, press), sig: more });
  const no = (words) => ({ off: words, state: words });
  if (phase === "loading") return no("Reading what it would send.");
  if (phase === "error") return refused(sentence(S.runError), S.runError, () => loadRun());
  if (phase === "none") return no("No runner is set up on this desk.");
  if (phase === "running") return { going: true, state: "Being made. You can leave this page." };
  if (phase === "starting") return { going: true, state: "Starting." };
  if (phase === "preparing") return { going: true, state: tk.upTo === null ? "Asking for the price. Nothing is charged." : `Asking for the exact price. It starts when that is ${money(tk.upTo)} or less.` };
  if (phase === "refused") {
    const r = tk.refused;
    return refused(r.stage === "gate" ? sentence(say(String((r.lines && r.lines[0]) || "It cannot be made as it is."), job.scene)) : STAGE_WORDS[r.stage] || "It was refused.", JSON.stringify(r));
  }
  const go = () => goPaid();
  if (phase === "ready") {
    const q = tk.quote;
    tk.countEl = tk.countEl || h("span", { class: "mono" }, "");
    const lines = noticesOf(job, [...arr(q.notices), ...arr(q.lock_notices)]);
    return { off: "", go, look: true, sig: q.id, state: h("span", {}, noticeState(lines, "", over(q.budget), mendOf(job)), ` The exact price is ${money(q.usd)}. It holds for `, tk.countEl, ".") };
  }
  // idle: what stands before a start, read without a charge
  if (tk.facts && tk.facts.error) return refused(sentence(say(errorText(tk.facts.error), job.scene)));
  if (!f) return no("Reading what it would send.");
  if (f.gate && !f.gate.ok) return refused(say(f.gate.line, job.scene));
  if (!job.cap) return no("Set its budget first.");
  if (requestsOf(st, job.id)[1].length) return no("An earlier request has no answer yet. Say on the right what became of it.");
  if (rs.elsewhere) return no(busyElsewhere(rs));
  const lines = noticesOf(job, [...arr(f.notices), ...arr(f.lock_notices)]);
  const n = f.upload_count || 0;
  return { off: "", go, sig: JSON.stringify([lines, over(f.budget), f.mark, behindOf(job)]),
    title: f.usd === null ? `Asks ${routeWords(f.route)} for the price first${n ? `, which uploads ${n} ${n === 1 ? "file" : "files"} there` : ""}. Nothing is charged before you confirm.` : "Asks you to confirm the price first",
    ...readyState(job, lines, f.usd === null ? "No price is on file. The press asks for it first, and charges nothing." : `On ${routeWords(f.route)}, about ${money(f.usd)}.`, over(f.budget), mendOf(job, guideBroken(f))) };
}
const guideBroken = (f) => arr(f && f.notices).some((x) => /^prompt \S+, /.test(x));

/** Generate Video on a paid model: the price is asked when none is known, then the director confirms it, then it goes on as confirmed. */
async function goPaid() {
  if (notSaved()) return;
  const mine = S;
  const { tk } = mine;
  const job = currentJob();
  const f = tk.facts && tk.facts.data;
  const moved = () => note(`Nothing was started: what it sends, or its price, changed meanwhile. Press ${act("generate").words} again.`);
  if (tk.quote) {
    const q = tk.quote;
    return void askPaid(job, q, () => (S === mine && S.tk === tk && tk.quote === q ? startTake() : moved()), { facts: f });
  }
  if (!f) return;
  if (f.usd === null) {
    await doPrepare();
    if (S === mine && S.tk === tk && tk.quote) goPaid();
    return;
  }
  askPaid(job, f, () => (S === mine && S.tk === tk && tk.facts && tk.facts.data === f ? doPrepare(f.usd) : moved()));
}

/** Queue Take: a paid one is confirmed here, with its price, and runs when its turn comes. */
async function goQueue() {
  if (notSaved("Nothing was queued.")) return;
  const mine = S;
  const { tk } = mine;
  const job = currentJob();
  const put = async (shown) => {
    const d = await attempt(() => api.queueAdd(mine.project, job.id, shown), "It is in the queue.");
    if (d) mine.ctx.refreshProjects().catch(() => {});
    if (S !== mine) return;
    loadQueue(); // refused too: it may be there already
    if (!d && S.tk === tk && tk) { tk.facts = null; paintGoing(); } // not what was shown any more: read again
  };
  if (mine.pane.kind !== "paid") {
    const { quote } = mine.pane.local.now();
    return void put(quote && quote.mark ? { mark: quote.mark } : {});
  }
  const f = tk.facts && tk.facts.data;
  if (!f) return;
  const x = tk.quote || f;
  if (x.usd === null) {
    await doPrepare();
    if (S === mine && S.tk === tk && tk.quote) goQueue();
    return;
  }
  const row = arr(S.queueRows).find((r) => r.world === S.project && r.job === job.id);
  askPaid(job, x, (shown) => {
    if (S !== mine || S.tk !== tk || !tk.facts || tk.facts.data !== f || x !== (tk.quote || f)) return void note(`Nothing was queued: what it sends, or its price, changed meanwhile. Press ${act("queue_take").words} again.`);
    if (!notSaved("Nothing was queued.")) put(shown);
  }, { facts: f, queued: true, found: row && row.found });
}

const BY_HAND = "This take sends its hand-written job.json; the form's settings do not change it.";
/** The model that makes a take's video. x: the check's facts or the held quote, which name it also where the take has none set. */
const makerOf = (job, x) => { const id = (x && x.target) || job.target; return MODELS[id] || id; };

/** The confirm that stands before every paid video: what it is, about what it costs, and what is left of the budgets. x: the check's
    facts, or the held quote. go(shown): the press goes on. facts: the check's facts, when x is a quote. queued: it is confirmed for its turn in
    the queue, where nobody looks again, so what is missing or changed stands here too, with what it was held for (found); shown is what this said, {confirm_usd,
    mark, notices, over}: the desk holds the take to that. */
export function askPaid(job, x, go, { facts = x, queued = false, found = [], onClose = null } = {}) {
  const { quality } = job.settings || {};
  const said = !x.by_hand && quality && arr(quality.choices).map((c) => (Array.isArray(c) ? c : [c, c])).find(([v]) => v === quality.now);
  const left = (usd) => (usd < 0 ? `none: ${money(-usd)} over` : money(usd));
  const ahead = queued ? (facts && facts.queue_ahead) || 0 : 0;
  const b = x.budget && ahead && x.budget.usd !== null ? { ...x.budget, over: Math.max(0, Math.round((x.budget.after + ahead - x.budget.usd) * 100) / 100) } : x.budget;
  const notices = [...new Set([...arr(x.notices), ...arr(x.lock_notices), ...arr(found)].map(String))];
  const shown = queued ? { confirm_usd: x.usd, mark: facts.mark, notices, over: (b && b.over) || 0 } : null;
  const n = (facts && facts.upload_count) || 0;
  const there = `${n} ${n === 1 ? "file" : "files"}`;
  const sent = x !== facts && n ? `Its ${there} went to ${routeWords(x.route)} for this price. ` : "";
  const press = act(queued ? "queue_take" : "generate");
  modal({ onClose, title: queued ? "Queue this take?" : "Generate this video?", body: [
    quoteFacts([
      [fieldOf("job", "target").label, `${makerOf(job, x) || "Not set"}, over ${routeWords(x.route)}`],
      [fieldOf("job", "duration").label, seconds(x.seconds || job.duration_s)],
      x.by_hand || said ? [fieldOf("job", "quality").label, x.by_hand ? x.res : said[1]] : null,
      ["Left of the film's budget", b && b.usd !== null && b.usd !== undefined ? left(b.usd - b.spent) : "no budget set"],
      ["Left of this take's budget", job.cap ? left(job.cap.usd - (job.spend ? job.spend.usd : 0)) : "no budget set"]]),
    x.by_hand ? h("p", {}, BY_HAND) : null,
    h("p", { class: "tk-cost" }, `Estimated cost: ${money(x.usd)}`),
    b && b.over ? h("p", { class: "red" }, ahead ? `With ${money(ahead)} queued before it. ` : "", budgetOver(b)) : null,
    queued ? missingView(notices) : null,
    h("p", { class: "muted small" }, queued ? `This is your go. ${sent}When its turn comes and the queue is on, what it sends goes to ${routeWords(x.route)}, and it is made and charged if the exact price is that or less and the take is still as it is now. Nothing ${sent ? "more is sent, and nothing" : "is sent or"} charged${sent ? "," : ""} before that.`
      : `It starts when the exact price is that or less. ${sent}${sent ? "Nothing is" : "Nothing is sent or"} charged before you confirm.`)],
  actions: [{ label: act("cancel"), kind: "ghost" }, { label: press, kind: "primary", onClick: (close) => { close(); go(shown); } }] });
}

/** Some providers price a take only from its files: that they go there is said first. -> whether the director lets them. */
const askUpload = (f) => new Promise((done) => {
  const n = f.upload_count;
  modal({ title: "Get the exact price?", onClose: () => setTimeout(() => done(false)),
    body: h("p", {}, `To get its price, its ${n === 1 ? "file is" : `${n} files are`} uploaded to ${routeWords(f.route)}. Nothing is charged.`),
    actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("price", "Upload and Get the Price"), kind: "primary", onClick: (close) => { close(); done(true); } }] });
});

/** The model of a take and what its next video costs, in words: "H3 on this PC, free". */
export function costWords(job) {
  const kind = runOf(job).kind;
  const f = S.tk && S.tk.jobId === job.id ? S.tk.quote || (S.tk.facts && S.tk.facts.data) : null;
  const name = makerOf(job, f) || "No model is set";
  return kind === "local" ? `${name}, free` : kind === "paid" ? `${name}, ${f && f.usd !== null && f.usd !== undefined ? `about ${money(f.usd)}` : "no price on file yet"}` : name;
}

/** Stop, beside what is going on this PC. */
export function paintStop(b) {
  const P = S.pane;
  if (P && P.stop) patch(P.stop, String(b.stop || ""), () => (b.stop ? button(act("stop", b.stop), { small: true, disabled: b.stop !== "Stop", title: "Ends this render, takes it out of ComfyUI and pauses the queue; anything else there goes on", onClick: () => P.local.halt() }) : null));
}

/** What else can be done with a take, for More: {what: [words, press, why it is off]}; null: an offer that
    answers something found (a length, a changed file), and nothing was. shoot.js puts them in their order. */
export function takeActs(job) {
  const key = thread(job);
  const own = job.target === "own";
  const has = !!(job.prompt && job.prompt.v);
  const f = S.tk && S.tk.facts && S.tk.facts.data;
  const p = f && f.sends && f.sends.prompt;
  const { unnamed = [], unsaid = [] } = job.pictures || {};
  const behind = behindOf(job);
  const noPrompt = "Your own video has no prompt: choose a model first.";
  const notH3 = job.target === "h3" ? "" : "Only a take on H3 has a ComfyUI workflow.";
  const waits = arr(S.queueRows).filter((r) => r.state === "waits");
  const at = waits.findIndex((r) => r.world === S.project && r.job === job.id);
  return {
    write: [byAi(act("build_prompt")), () => buildPressed(job), own ? noPrompt : ""],
    length: behind && behind.seconds ? [byAi(act("update", `Make It ${behind.seconds} s, as Its Shots Are`)), () => { awaitRewrite(S.project, job); return catchUp(S.ctx, [{ key, seconds: behind.seconds, target: job.target }]); }] : null,
    file: p && p.matches_registered === false ? [act("save", "Save the Edited File as a Version"), () => saveFile(job)] : null,
    review: [byAi(act("check", "Review My Prompt")), () => reviewPrompt(currentJob()), own ? noPrompt : has ? "" : "It has no prompt yet."],
    rehearse: rehearseRow(job),
    queue: at >= 0 ? [act("queue", `In the Queue, ${at + 1} of ${waits.length}`), () => S.ctx.navigate(QUEUE_HREF)] : null,
    own: [act("upload", "Use My Own Video"), () => openOwnVideo(S.ctx, job, () => finishRun()), own ? "Drop it in on the left: this take's videos are your own." : ""],
    workflow: [act("download_workflow"), () => downloadWorkflow(job), notH3],
    comfy: [act("by_hand", "Open in ComfyUI"), () => openByHand(S.ctx, job, () => finishRun()), notH3],
    copy: copyItem(S.ctx, { op: "job.copy", scene: job.scene, id: job.id }, (id) => jobHref(S.ctx, { id })),
    anew: job.anew ? [act("new_take_from"), () => newTakeFrom(S.ctx, job.scene, job.id, job.anew.v), job.anew.why] : null,
    archive: [act(job.archived ? "unarchive_take" : "archive_take"), () => archive(job, !job.archived)],
    remove: [act("delete_take"), removeItem(S.ctx, "take", key, { op: "job.remove", scene: job.scene, id: job.id }, hrefOf("shoot", `scene:${job.scene}`), spentStays(job.takes))[1]],
    history: activityItem(S.ctx, key, titleOf(key)),
    undo: undoItem(S.ctx, key, titleOf(key)),
    remind: [act("remind"), () => openFlagAdd(S.ctx, key)],
  };
}

async function archive(job, on) {
  const res = await attempt(() => api.set(S.project, { op: "job.archive", scene: job.scene, id: job.id, on }));
  if (!res) return;
  afterSave(S.ctx, res, `${on ? "Archived" : "Out of the archive"}: ${numberOf(thread(job))}.`);
  await S.ctx.refreshAll().catch(() => {});
}

/** The workflow ComfyUI would be given, saved as a file; a refusal is said over the bar. */
async function downloadWorkflow(job) {
  const res = await fetch(pUrl(S.project, `/jobs/${enc(job.id)}/workflow`)).catch(() => null);
  if (!res || !res.ok) {
    const said = res && await res.json().catch(() => null);
    return void note((said && said.error) || "The workflow could not be read. Is the desk still running?");
  }
  const name = /filename="?([^";]+)"?/.exec(res.headers.get("Content-Disposition") || "");
  const url = URL.createObjectURL(await res.blob());
  const a = h("a", { href: url, download: name ? name[1] : `${job.id}_workflow.json` });
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

/** The prompt's file was changed outside the desk: its words become a version. */
async function saveFile(job) {
  const r = await attempt(() => api.text(job.prompt.file.text_url));
  const res = r && await attempt(() => api.set(S.project, { op: "text.new", scope: job.id, kind: "prompt", text: r.text }));
  if (res) afterSave(S.ctx, res, "Saved. It is the prompt in use.");
  await promptMoved();
}

const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);

/** The list of what to generate next: whether this one is in it. */
export async function loadQueue() {
  const mine = S;
  let d = null;
  try { d = await api.queue(); } catch { /* the queue's own page says why */ }
  if (S !== mine || !d) return;
  const rows = arr(d.rows).filter((r) => r.state !== "going");
  S.queueRows = rows;
  paintBar();
}

/** The paid video: what is going, came or was refused stands on the right; what it sends, its cap and the sums are in a fold. */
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
    if (!seconds.value.trim() || !(secs > 0)) return { error: "Enter the seconds for the video." };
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
        " for a video of that length and size",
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

  const checkBtn = button(act("refresh", "Check"), {
    small: true, title: "Does it fit in the budget? Nothing is sent or started.",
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
    h("h2", {}, "Spent, and its budget"), P.cap,
    h("h2", {}, "What another length or size would cost"),
    h("p", { class: "small muted" }, "A sum by the rates on file. It changes nothing in the take."),
    h("div", { class: "rev-price-in" },
      field("Seconds", seconds),
      field("Resolution", res),
      field("Guide seconds", guideSecs, "0 when the take sends no guide.")),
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
    const cls = t.startsWith("REFUSED") ? "red" : /^note:/i.test(t) ? "warn" : "muted";
    return h("div", { class: `rev-line ${cls}` }, shown);
  }));
}

/** The locks that apply to the job (its cast and places' locks, and the lens), and whether its prompt carries their words. */
function locksView(job) {
  const locks = job.locks || [];
  return h("div", { class: "rev-locks" },
    continuityLines(job.continuity, h("a", { href: stepHref(S.project, job.film, "storyboard", job.scene) }, "The scene on the Storyboard")),
    locks.length ? null : h("p", { class: "small faint" }, "No fixed words go into this take."),
    locks.map((k) => h("div", { class: "row wrap rev-lockrow" },
    h("a", { title: k.id, href: stepHref(S.project, S.ctx.film || job.film, "assets", `lock:${k.id}`) }, k.title || [k.kind, k.owner].filter(Boolean).join(", ")),
    k.title ? h("span", { class: "small muted" }, [k.kind, k.owner].filter(Boolean).join(", ")) : null,
    k.present === true ? h("span", { class: "small" }, "its words are in the prompt")
      : k.present === false ? h("span", { class: "small faint" }, "its words are not in the prompt")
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
      cap ? h("span", { class: "muted" }, `of ${fmt.money(cap.usd)}`) : h("span", { class: "muted" }, "no budget set"),
    ),
    cap
      ? h("div", { class: `meter${state}`, attrs: { role: "meter", "aria-valuemin": "0", "aria-valuemax": String(cap.usd), "aria-valuenow": String(usd), "aria-label": "Spent, of its budget" } },
          h("span", { style: { width: `${Math.min(100, pct)}%` } }))
      : null,
    cap && cap.date ? h("div", { class: "faint small" }, `set ${fmt.date(cap.date)}`) : null,
    unpriced ? h("div", { class: "faint small" }, unpriced === 1 ? "1 version not priced" : `${unpriced} versions not priced`) : null);
}

export function countLine(job, caps) {
  const n = job.takes.length;
  const c = caps || {};
  if (c.takes && n >= c.takes) return h("div", { class: "rev-line red" }, `${n} versions: stop and work with the ones in hand`);
  if (c.note_at && n >= c.note_at) return h("div", { class: "rev-line warn" }, `${n} versions of this take; the method's note is at ${c.note_at}`);
  return h("div", { class: "rev-line muted" }, c.takes ? `${n} of ${c.takes} versions` : n === 1 ? "1 version" : `${n} versions`);
}

function asText(x) {
  return typeof x === "string" ? x : JSON.stringify(x);
}

// ----------------------------------------------------------------------------- a paid video (the one paid path)
// The confirm in askPaid carries the price: the check runs (it spends nothing), and the video starts when its exact
// price is no more than the one that was confirmed; else nothing starts and the next press asks with the new price. Nothing is retried,
// and the quote lives only in this job's state: choosing another job drops it.
const RUN_POLL_MS = 2000;
const STAGE_WORDS = {
  cap: "It does not fit in the budget of this take.",
  dry: "This take cannot be sent as it is.",
  price: "No price could be found for this take.",
};
const PRICE_SOURCE_WORDS = { runner: "asked just now", job: "worked out when the take was written", rates: "from the rates on file" };
const FETCH_LABEL = "Fetch it (no new charge)";
const REGISTER_LABEL = "Add the version (no new charge)"; // the file is already on disk; the ledger does not hold it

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

/** Where a generation stands for this job: going here, going somewhere else, or not going. */
function goingOf(jobId) {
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
export async function loadRun() {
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
    paintGoing();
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
  paintGoing();
  schedulePoll();
  const goes = JSON.stringify([run && [run.id, run.state], st && st.busy]);
  if (mine.queueSeen !== undefined && mine.queueSeen !== goes) loadQueue(); // a start or an end moves the queue
  mine.queueSeen = goes;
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

/** It finished while this page watched: the takes are read again, and the new version is beside its take. */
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
function paintGoing() {
  const mine = S;
  const tk = mine && mine.tk;
  if (mine && !tk && mine.pane && mine.pane.earlier) renderEarlier();
  if (!tk || !mine.pane) return;
  const job = currentJob();
  if (!job || job.id !== tk.jobId) return;
  const st = mine.runStatus;
  const rs = goingOf(job.id);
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
  const unsaved = unsavedIn(mine.project, job.id);
  const again = phase === "idle" && canStart(job, tk.facts && tk.facts.data) ? { usd: tk.facts.data.usd, budget: tk.facts.data.budget } : null;
  const resultsSig = showResults
    ? JSON.stringify([run && [run.id, run.state, run.take, run.usd, run.exit, run.log_refused, run.resume_id, (run.lines || []).length], mine.dismissed.has(run && run.id), unfinished, open, again, unsaved, mine.clearing, st && st.fetch_time, tk.note, mine.resuming, rs.elsewhere])
    : "off";
  patch(tk.results, resultsSig, () => (showResults ? resultsView(run, unfinished, open, again, rs) : null));

  const factsSig = tk.facts && (tk.facts.loading ? "l" : tk.facts.error ? "e" : JSON.stringify(tk.facts.data));
  patch(tk.factsBox, phase === "idle" ? `idle:${factsSig || "-"}` : phase === "ready" ? `ready:${tk.quote.id}` : "off", () => (phase === "idle" ? sendFactsView(job)
    : phase === "ready" && tk.quote.sends ? quoteFacts(sendsRows(tk.quote.sends, { plain: true })) : null));
  patch(tk.below, JSON.stringify([phase, tk.refused]), () => (phase === "refused" && arr(tk.refused.lines).length > (tk.refused.stage === "gate" ? 1 : 0) ? lineBox(tk.refused.lines, { redAll: true }) : null));
  const facts = phase === "ready" ? tk.quote : phase === "idle" && tk.facts && tk.facts.data;
  patch(tk.detailBox, JSON.stringify([phase, tk.quote && tk.quote.id, factsSig, rs.elsewhere, unsaved]), () => (facts && facts.sends ? detailRows(facts, job, rs) : null));

  paintBar();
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
  tk.runTitle = h("div", { class: "rev-running-title" }, "A video is being made");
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
  tk.runTitle.textContent = resume ? "Fetching a result, no new charge" : n !== null ? `Version ${n} is being made` : "A video is being made";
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

/** Whether a press can go on to a paid video of this job as it is now (f: its check-facts). */
const canStart = (job, f) => !!f && !(f.gate && !f.gate.ok) && !!job.cap;

/** The unsettled paid requests. again: {usd, budget} when the press that closes one can go on to a new one at that price or less. */
function openView(jobId, unfinished, open, again, rs) {
  return [open.length ? h("div", { class: "rev-unfinished" }, open.map((u) => openRow(jobId, u, open.length === 1 ? again : null, rs))) : null,
  unfinished.length ? h("div", { class: "rev-unfinished" },
    h("div", { class: "rev-sub" }, "Paid for, and not here yet"),
    unfinished.map((u) => h("div", { class: "row wrap rev-unf-row" },
      h("span", {}, u.take !== null && u.take !== undefined ? `Version ${u.take}` : "A video"),
      h("span", { class: "faint small" }, u.original ? `sent from the world ${u.original}: fetch it there` : u.on_disk ? "the file is here" : "sent, not fetched"),
      h("span", { class: "faint small mono truncate", title: "request id" }, u.request_id),
      h("span", { class: "spacer" }),
      u.original ? null : fetchButton(jobId, u.request_id, rs, u.on_disk === true)))) : null];
}

/** One request without an answer: what is known of it, and the two answers the director can give after a look at the provider's page. */
function openRow(jobId, u, again, rs) {
  const said = h("div", { class: "rev-line warn", attrs: { role: "status" } }, u.said);
  const look = button(act("refresh", "Read Again"), { small: true, onClick: () => loadRun() });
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
    placeholder: "Request id, from the provider's page", attrs: { "aria-label": `Request id of version ${u.take}, from the provider's page` } });
  const fetchIt = button(act("fetch", "It Was Made: Fetch It (No New Charge)"), { disabled: rs.elsewhere || mine.resuming !== null || mine.clearing, onClick: () => {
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
  const rs = goingOf(job.id);
  const [unfinished, open] = rs.running ? [[], []] : requestsOf(st, job.id);
  const fetching = rs.running && !!st.run && st.run.job === job.id && st.run.phase === "resume";
  patch(S.pane.earlier, JSON.stringify([fetching, rs.elsewhere, unfinished, open, S.clearing, S.resuming, st && st.fetch_time]), () => (fetching
    ? h("p", { class: "muted" }, spinner(), " Fetching the result (no new charge).") : h("div", { class: "col" }, openView(job.id, unfinished, open, null, rs))));
}

function notMadeButton(jobId, u, again, rs) {
  if (S.clearing && again && again.usd !== null) return h("span", { class: "muted" }, spinner(), " Starting...");
  const label = u.unread ? "It Was Not Made: Set the Record Aside" : !again ? "It Was Not Made" : again.usd === null ? "It Was Not Made: Ask the Price Again" : `It Was Not Made: Generate Again for ${money(again.usd)}`;
  const first = again ? unsavedIn(S.project, jobId) : ""; // to settle the record alone needs nothing saved
  return button(act("accept", label), { kind: again && again.usd !== null ? "pays rev-spend" : "", disabled: rs.elsewhere || S.clearing || Boolean(first), title: first,
    onClick: () => (again && again.usd !== null ? askPaid(currentJob(), S.tk.facts.data, () => notMade(jobId, u, again)) : notMade(jobId, u, again)) });
}

/** The director looked at the provider's page: the request was not made. It is closed, and the next one goes on as from the confirm. */
async function notMade(jobId, u, again) {
  const mine = S;
  if (!mine || mine.clearing || (again && notSaved())) return;
  mine.clearing = true;
  paintGoing();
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
  paintGoing();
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
        h("span", { class: "rev-result-title red" }, "The runner finished but no video arrived. Nothing was retried."),
        h("span", { class: "spacer" }),
        button(act("dismiss"), { kind: "ghost small", onClick: () => dismissRun(shown.id) })),
      lineBox(shown.lines || [], { redLast: true })));
  } else if (shown && shown.state === "done") {
    if (typeof shown.log_refused === "string" && shown.log_refused) parts.push(h("div", { class: "rev-line warn" }, `The video is kept, but the take log refused its entry: ${shown.log_refused}`)); // it stands under this
  } else if (shown) {
    parts.push(h("div", { class: "rev-result" },
      h("div", { class: "row wrap" },
        h("span", { class: "rev-result-title" }, shown.phase === "resume" ? "Fetching the result did not finish" : "It stopped before the video arrived"),
        shown.exit !== null && shown.exit !== undefined ? h("span", { class: "faint small" }, `exit ${shown.exit}`) : null,
        h("span", { class: "spacer" }),
        button(act("dismiss"), { kind: "ghost small", onClick: () => dismissRun(shown.id) })),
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
  paintGoing();
}

function fetchButton(jobId, requestId, rs, onDisk = false) {
  const busy = rs.elsewhere || S.resuming !== null;
  const btn = button(onDisk ? REGISTER_LABEL : FETCH_LABEL, {
    small: true,
    disabled: busy,
    title: busy ? "Wait for the one that is going." : undefined,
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
  paintGoing();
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
  paintGoing();
  loadRun();
}

/** The press that asks for the exact price and starts nothing. */
function askButton(f, rs) {
  const first = unsavedIn(S.project, S.tk.jobId);
  const n = f.upload_count || 0;
  return button(act("price", n ? `Upload ${n} ${n === 1 ? "File" : "Files"} to ${routeWords(f.route)} and Get the Exact Price` : "Get the Exact Price"), { small: f.usd !== null, disabled: rs.elsewhere || Boolean(first), title: first, onClick: () => doPrepare(null, true) });
}

/** What the video sends, read offline before anything is pressed. Generated files that are out of date are written first. */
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
      (f) => { if (S === mine && S.tk === tk) { tk.facts = { data: f }; paintGoing(); } },
      (e) => { if (S === mine && S.tk === tk) { tk.facts = { error: e }; paintGoing(); } });
  }
  if (tk.facts.loading) return add(box, h("p", { class: "muted small" }, spinner(), " Reading what it would send."));
  if (tk.facts.error) return null; // the bar says it
  return tk.facts.data.sends ? add(box, quoteFacts(sendsRows(tk.facts.data.sends, { plain: true }))) : null;
}

/** The rest of a paid video's facts (`f`: the check-facts, or the live quote). */
function detailRows(f, job, rs) {
  const quoted = f === S.tk.quote;
  return h("div", { class: "col" },
    quoteFacts([
      ["Goes to", routeWords(f.route)],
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
      paintGoing();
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
/** The check and the exact price. `upTo`: the price that was confirmed; it starts at that or less. `told`: the press said what is uploaded for it. */
async function doPrepare(upTo = null, told = false) {
  const mine = S;
  const tk = mine && mine.tk;
  const seen = tk && tk.facts && tk.facts.data;
  if (!seen || tk.preparing || tk.starting || tk.quote) return;
  const rs = goingOf(tk.jobId);
  if (rs.running || rs.elsewhere || notSaved()) return;
  if (upTo === null && !told && seen.upload_count) {
    if (!(await askUpload(seen))) return;
    if (S === mine && S.tk === tk && tk.facts && tk.facts.data === seen) return doPrepare(null, true); // everything above once more
    return;
  }
  tk.preparing = true;
  tk.upTo = upTo;
  tk.note = null;
  tk.refused = null;
  paintGoing();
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
    const unsaved = unsavedIn(mine.project, tk.jobId); // changed while the price was asked for
    if (upTo !== null && tk.quote.usd <= upTo && !fresh.length && !unsaved) return startTake();
    if (upTo !== null && unsaved) tk.note = { line: `Nothing was started. ${unsaved}` };
    else if (upTo !== null && tk.quote.usd <= upTo) tk.note = { line: "Nothing was started: the check found something that was not in the list yet. It is there now." };
    else if (upTo !== null) tk.note = { line: `Nothing was started: the exact price is ${money(tk.quote.usd)}, not ${money(upTo)}.` };
  } else tk.note = { line: "The desk gave an answer this page could not read. Check again." };
  paintGoing();
}

async function startTake() {
  const mine = S;
  const tk = mine && mine.tk;
  const q = tk && tk.quote;
  if (!q || tk.starting || notSaved()) return;
  if (Date.now() >= q.expiresAt) return tickClock();
  tk.starting = true;
  tk.quote = null; // the quote is spent from the page's point of view: it can be sent once
  mine.startedTake = { job: q.job, take: q.take };
  paintGoing();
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
      ? `${errorText(e)} The page cannot tell whether it was sent; the state below is what the desk reports.`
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
  paintGoing();
  loadRun();
}
