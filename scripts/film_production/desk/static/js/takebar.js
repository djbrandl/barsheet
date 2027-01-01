// barsheet: the bar of a take on Shoot: whether Generate Video can be pressed, why not, what it does and what it costs; the dialog of
// a paid take, the queue's press and the acts of a take (views/run.js).

import { held } from "./kept.js";
import { api, pUrl } from "./api.js";
import { h, add, clear, fmt, button, field, spinner, toast, attempt, modal, errorText, patch } from "./ui.js";
import { act, byAi } from "./icons.js";
import { activityItem, undoItem } from "./activity.js";
import { openFlagAdd } from "./forms.js";
import { quoteFacts, missingView, budgetOver, routeWords } from "./runs.js";
import { stepHref, QUEUE_HREF } from "./nav.js";
import { jobHref } from "./place.js";
import { S, paintBar, hrefOf, unsavedIn, goToField } from "./shootstate.js";
import { continuityLines } from "./continuity.js";
import { afterSave, note, catchUp } from "./bar.js";
import { fieldOf } from "./kinds.js";
import { copyItem, newTakeFrom, removeItem, spentStays, rehearseRun } from "./things.js";
import { openByHand } from "./byhand.js";
import { openOwnVideo } from "./ownvideo.js";
import { titleOf, numberOf, inWords, say } from "./names.js";
import { MODELS } from "./words.js";
import { ai } from "./models.js";
import { RESOLUTIONS, PRICE_DEBOUNCE_MS, enc, arr, against, awaitRewrite, buildPressed, mendOf, runOf } from "./views/run.js";
import { thread, seconds, reviewPrompt, promptMoved } from "./takeform.js";
import { STAGE_WORDS, money, createTake, currentJob, goingOf, phaseOf, loadRun, finishRun, paintGoing, requestsOf, doPrepare, startTake } from "./takerun.js";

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

/** The press that goes to the field of a take's own budget, from its bar, the confirm and the queue. */
const budgetPress = (project, job, before = () => {}) => h("button", { type: "button", class: "linkish", on: { click: () => { before(); goToField(project, job, "budget"); } } }, act("budget").words);
/** What the bar says after everything else of a paid take that has no budget: it stops nothing. */
const noBudget = (job) => (job.cap ? null : ["No budget is set for this take. ", budgetPress(S.project, job)]);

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

export const rehearsalsOf = (job) => arr(S.data && S.data.jobs).filter((j) => j.rehearses === job.id);
/** A take that costs money can be seen first, made here. */
const rehearseRow = (job) => [byAi(act("rehearse", "Rehearse in H3 First")), () => rehearseRun(S.ctx, job),
  job.rehearses ? "This take is a rehearsal." : job.target === "h3" ? "It is made in H3 already, free." : job.target === "own" ? "Nothing is made here: its videos are your own."
    : !job.shots.length ? "It has no shots yet." : !job.duration_s ? "It has no length yet." : ""];

/** A sentence that is a reason, in the bar's state line, with the press that looks again. */
const looks = (words, again) => h("span", {}, h("span", { class: "red" }, words), " ", h("button", { type: "button", class: "linkish", on: { click: again } }, "Check Again"));
const sentence = (x) => cap(String(x)).replace(/([^.!?])$/, "$1.");

/**
 * Generate Video as it stands: {off (why it cannot be pressed now; "" when it can), go (what it does), title, state (the one thing that matters now),
 * look (that is something to look at first), also (what is said after it, whatever it is), going, stop, sig (what of the state changes the bar)}. null until the take is on the page.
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
      : !elsewhere || (f.gate && !f.gate.ok) ? gen.off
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
  if (L.phase === "refused") { const why = sentence(say(String(arr(L.error && L.error.lines)[0] || errorText(L.error)), job.scene)); return { off: why, look: true, state: looks("It cannot be made as it is: the reason is on the right.", () => S.pane.local.prepare()), sig: `refused ${why}` }; }
  if (L.phase !== "ready") return { off: "Reading what it would send.", state: "Reading what it would send." };
  const q = L.quote;
  const moved = arr(q.changed);
  const lines = noticesOf(job, [...(Array.isArray(q.problems) ? q.problems : q.problems ? [q.problems] : []), ...arr(q.notices)]);
  return { off: "", go, title: "Made on this PC, free", sig: JSON.stringify([lines, moved, q.mark, behindOf(job)]),
    ...(moved.length ? { state: "Nothing was started: what it sends has changed since you looked. Look, then press again.", look: true } : readyState(job, lines, sentence(`On this PC, free${q.time ? `. ${q.time}` : ""}`), [], mendOf(job))) };
}

/** What is on the page is not what would be made: said, and nothing starts. Every press that starts a video asks this again when its turn comes. */
export function notSaved(said = "Nothing was started.") {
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
  const refused = (words, more = words, press = again, also = null) => ({ off: words, look: true, state: also ? h("span", {}, looks(words, press), " ", also) : looks(words, press), sig: more });
  const no = (words) => ({ off: words, state: words });
  if (phase === "loading") return no("Reading what it would send.");
  if (phase === "error") return refused(sentence(S.runError), S.runError, () => loadRun());
  if (phase === "none") return no("No runner is set up on this desk.");
  if (phase === "running") return { going: true, state: "Being made. You can leave this page." };
  if (phase === "starting") return { going: true, state: "Starting." };
  if (phase === "preparing") return { going: true, state: tk.upTo === null ? "Asking for the price. Nothing is charged." : `Asking for the exact price. It starts when that is ${money(tk.upTo)} or less.` };
  if (phase === "refused") {
    const r = tk.refused;
    return refused(r.stage === "gate" ? sentence(say(String((r.lines && r.lines[0]) || "It cannot be made as it is."), job.scene)) : STAGE_WORDS[r.stage] || "It was refused.", JSON.stringify(r), again,
      arr(r.lines).some((x) => /^REFUSED: .* cap\. Raising a cap/.test(x)) ? budgetPress(S.project, job) : null);
  }
  const go = () => goPaid();
  if (phase === "ready") {
    const q = tk.quote;
    tk.countEl = tk.countEl || h("span", { class: "mono" }, "");
    const lines = noticesOf(job, [...arr(q.notices), ...arr(q.lock_notices)]);
    return { off: "", go, look: true, sig: `${q.id} ${Boolean(job.cap)}`, state: h("span", {}, noticeState(lines, "", over(q.budget), mendOf(job)), ` The exact price is ${money(q.usd)}. It holds for `, tk.countEl, "."), also: noBudget(job) };
  }
  // idle: what stands before a start, read without a charge
  if (tk.facts && tk.facts.error) return refused(sentence(say(errorText(tk.facts.error), job.scene)));
  if (!f) return no("Reading what it would send.");
  if (f.gate && !f.gate.ok) return refused(say(f.gate.line, job.scene));
  if (requestsOf(st, job.id)[1].length) return no("An earlier request has no answer yet. Say on the right what became of it.");
  if (rs.elsewhere) return no(busyElsewhere(rs));
  const lines = noticesOf(job, [...arr(f.notices), ...arr(f.lock_notices)]);
  const n = f.upload_count || 0;
  return { off: "", go, also: noBudget(job), sig: JSON.stringify([lines, over(f.budget), f.mark, behindOf(job), Boolean(job.cap)]),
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

export const BY_HAND = "This take sends its hand-written job.json; the form's settings do not change it.";
/** The model that makes a take's video. x: the check's facts or the held quote, which name it also where the take has none set. */
const makerOf = (job, x) => { const id = (x && x.target) || job.target; return MODELS[id] || id; };

/** The confirm that stands before every paid video: what it is, about what it costs, and what is left of the budgets. x: the check's
    facts, or the held quote. go(shown): the press goes on. facts: the check's facts, when x is a quote. queued: it is confirmed for its turn in
    the queue, where nobody looks again, so what is missing or changed stands here too, with what it was held for (found); shown is what this said, {confirm_usd,
    mark, notices, over}: the desk holds the take to that. A take without a budget is said, with the way to its field, and goes on all the same. project: its world. */
export function askPaid(job, x, go, { facts = x, queued = false, found = [], onClose = null, project = S && S.project } = {}) {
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
  const dialog = modal({ onClose, title: queued ? "Queue this take?" : "Generate this video?", body: [
    quoteFacts([
      [fieldOf("job", "target").label, `${makerOf(job, x) || "Not set"}, over ${routeWords(x.route)}`],
      [fieldOf("job", "duration").label, seconds(x.seconds || job.duration_s)],
      x.by_hand || said ? [fieldOf("job", "quality").label, x.by_hand ? x.res : said[1]] : null,
      ["Left of the film's budget", b && b.usd !== null && b.usd !== undefined ? left(b.usd - b.spent) : "no budget set"],
      ["Left of this take's budget", job.cap ? left(job.cap.usd - (job.spend ? job.spend.usd : 0)) : "no budget set"]]),
    x.by_hand ? h("p", {}, BY_HAND) : null,
    h("p", { class: "tk-cost" }, `Estimated cost: ${money(x.usd)}`),
    b && b.over ? h("p", { class: "red" }, ahead ? `With ${money(ahead)} queued before it. ` : "", budgetOver(b)) : null,
    job.cap ? null : h("p", { class: "warn" }, `No budget is set for this take. You can ${queued ? "queue" : "generate"} it without one. `, budgetPress(project, job, () => dialog.close())),
    queued ? missingView(notices) : null,
    h("p", { class: "muted small" }, queued ? `This is your go. ${sent}When its turn comes and the queue is on, what it sends goes to ${routeWords(x.route)}, and it is made and charged if the exact price is that or less and the take is still as it is now. Nothing ${sent ? "more is sent, and nothing" : "is sent or"} charged${sent ? "," : ""} before that.`
      : `It starts when the exact price is that or less. ${sent}${sent ? "Nothing is" : "Nothing is sent or"} charged before you confirm.`)],
  actions: [{ label: act("cancel"), kind: "ghost" }, { label: press, kind: "primary", onClick: (close) => { close(); go(shown); } }] });
}

/** Some providers price a take only from its files: that they go there is said first. -> whether the director lets them. */
export const askUpload = (f) => new Promise((done) => {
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
export function paidSection(job, P) {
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
export function locksView(job) {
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

export function capView(job) {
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

export function asText(x) {
  return typeof x === "string" ? x : JSON.stringify(x);
}
