// barsheet: what became of the last press on a take: a video being made, one refused, one paid for and not here yet (views/run.js).

import { api, ApiError } from "./api.js";
import { h, add, clear, fmt, button, spinner, toast, errorText, patch } from "./ui.js";
import { act } from "./icons.js";
import { quoteFacts, sendsRows, timeRow, budgetRow, paidRow, routeWords } from "./runs.js";
import { S, afterWrite, paintBar, unsavedIn } from "./shootstate.js";
import { arr } from "./views/run.js";
import { typed } from "./takeform.js";
import { notSaved, askPaid, askUpload, loadQueue, asText } from "./takebar.js";

// The confirm in askPaid carries the price: the check runs (it spends nothing), and the video starts when its exact
// price is no more than the one that was confirmed; else nothing starts and the next press asks with the new price. Nothing is retried,
// and the quote lives only in this job's state: choosing another job drops it.
const RUN_POLL_MS = 2000;
export const STAGE_WORDS = {
  cap: "It does not fit in the budget of this take.",
  dry: "This take cannot be sent as it is.",
  price: "No price could be found for this take.",
};
const PRICE_SOURCE_WORDS = { runner: "asked just now", job: "worked out when the take was written", rates: "from the rates on file" };
const FETCH_LABEL = "Fetch it (no new charge)";
const REGISTER_LABEL = "Add the version (no new charge)"; // the file is already on disk; the ledger does not hold it

export function money(usd) {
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

export function createTake(jobId) {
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

export function clearTake() {
  if (S && S.tk) {
    clearInterval(S.tk.clockId);
    S.tk = null;
  }
}

export function currentJob() {
  return S && S.data && S.jobKey ? S.data.jobs.find((j) => j.id === S.jobKey) || null : null;
}

/** Where a generation stands for this job: going here, going somewhere else, or not going. */
export function goingOf(jobId) {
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

export function phaseOf(tk, rs) {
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
export async function finishRun() {
  const mine = S;
  if (!mine) return;
  try {
    await afterWrite(mine.project);
  } catch (e) {
    toast(errorText(e), "error");
  }
}

export function paintGoing() {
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
export const requestsOf = (st, jobId) => ["unfinished", "unanswered"].map((k) => ((st && st[k]) || []).filter((u) => u.job === jobId));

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

/** The check and the exact price. `upTo`: the price that was confirmed; it starts at that or less. `told`: the press said what is uploaded for it. */
export async function doPrepare(upTo = null, told = false) {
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

export async function startTake() {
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
