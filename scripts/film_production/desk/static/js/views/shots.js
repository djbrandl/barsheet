// barsheet desk: Shots (#/p/<world>/f/<film>/shots[/<job>]). Per job of the film: its prompt and verdict, the package with
// its references, the locks and their notices, the grade, the spend and cap, and the run section up to and including
// starting a run. The takes are watched and judged on Pick.

import { api, ApiError } from "../api.js";
import { h, add, clear, fmt, pill, gradePill, button, section, field, emptyState, spinner, toast, confirmDialog, promptDialog, errorText, refusalWords, openFile, moreMenu, discussButton } from "../ui.js";
import { activityButton } from "../activity.js";
import { compareItem } from "../compare.js";
import { openJobForm, openJobAdd, openTextForm, openFlagAdd } from "../forms.js";
import { packagePanel } from "../panels.js";
import { opAction, runOp } from "../form.js";
import { ruleVersion } from "../verdicts.js";
import { ruleItem, ruleKey } from "../keys.js";
import { runPanel, quoteFacts, listOr, sendsRows, promptWords, timeRow, budgetRow, budgetOver } from "../runs.js";
import { queueLine } from "./queue.js";
import { stepHref } from "../nav.js";
import { continuityLines } from "../continuity.js";
import { draftButton } from "../routines.js";

const RESOLUTIONS = ["480p", "720p", "1080p"];
const PRICE_DEBOUNCE_MS = 400;

let S = null; // the state of the mounted view; null while unmounted

const enc = encodeURIComponent;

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

/** The job (and take) the address names: params [jid] or [jid, n]; an item may also read job:<jid> or take:<jid>/<n>. */
export function parseItem(ctx) {
  const raw = ctx.item || (Array.isArray(ctx.params) ? ctx.params.join("/") : "") || "";
  const it = String(raw).replace(/^(job|take):/, "");
  if (!it) return {};
  const [job, n] = it.split("/");
  return { job: job || undefined, n: n !== undefined && n !== "" && Number.isFinite(Number(n)) ? Number(n) : undefined };
}

/** A step's address for a job (and a take), in the film on screen, else the job's own film. */
export function jobHref(ctx, step, job, n) {
  const film = ctx.film || (job && job.film) || null;
  const base = stepHref(ctx.project, film, step, job ? job.id : null);
  return n !== undefined && n !== null ? `${base}/${enc(n)}` : base;
}

/** The jobs by scene: those on the ladder and the drafts, then the scene's history. */
function byScene(jobs) {
  const scenes = new Map();
  for (const j of jobs) {
    if (!scenes.has(j.scene)) scenes.set(j.scene, { id: j.scene, name: j.scene_name || j.scene, ladder: [], history: [] });
    const s = scenes.get(j.scene);
    (j.on_ladder || j.grade === "draft" ? s.ladder : s.history).push(j);
  }
  return [...scenes.values()];
}

/** The jobs in the order the list shows them, those of a folded history left out: what N and P go through. */
export const listedJobs = (jobs, openHist) => byScene(jobs).flatMap((s) => [...s.ladder, ...(openHist.has(s.id) ? s.history : [])]);

/**
 * The jobs of the film as a list, grouped by scene: the jobs on the ladder and the drafts, then the scene's history
 * (finals no longer on the ladder) folded. A draft is current work, never history.
 * opts: {selKey ("job:<id>"), openHist (Set of scene ids), hrefOf(job), rowExtra(job) -> nodes, onNav(hash)}.
 */
export function jobsList(jobs, { selKey, openHist, hrefOf, rowExtra, onNav }) {
  const row = (j) => {
    const active = selKey === `job:${j.id}`;
    const hash = hrefOf(j);
    return h("a", {
      class: `rev-job${active ? " active" : ""}`,
      href: hash,
      attrs: active ? { "aria-current": "true" } : {},
      on: { click: (e) => { e.preventDefault(); onNav(hash); } },
    },
      h("span", { class: "rev-job-id mono truncate", title: j.id }, j.id),
      h("span", { class: "rev-job-meta" }, rowExtra(j)),
      j.history && j.grade !== "draft" ? h("span", { class: "rev-job-why" }, j.history) : null);
  };
  return h("div", {}, byScene(jobs).map((s) => {
    const fold = s.history.length ? h("details", { class: "rev-fold", open: openHist.has(s.id) },
      h("summary", {}, `history (${s.history.length})`),
      s.history.map(row)) : null;
    if (fold) fold.addEventListener("toggle", () => { if (fold.open) openHist.add(s.id); else openHist.delete(s.id); });
    return h("div", { class: "rev-scene" }, h("div", { class: "rev-scene-name" }, s.name), s.ladder.map(row), fold);
  }));
}

/** The job's notices: the same failure twice, each locked lock its prompt lacks, and each real design with no source picture. Never a gate. */
export function noticesView(job) {
  const lines = [...(job.same_failure || []), ...(job.lock_notices || []), ...(job.real_notices || [])];
  return lines.length ? h("div", { class: "banner amber rev-notices", attrs: { role: "status" } }, lines.map((l) => h("div", {}, l))) : null;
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
      openHist: new Set(),
      jobKey: null,
      pane: null,
      focusKey: null,
      priceTimer: 0,
      priceSeq: 0,
      listEl: null,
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
    };
    S = mine;
    add(el, spinner());
    let data;
    try {
      data = await api.takes(ctx.project, mine.film);
    } catch (e) {
      if (S !== mine) return;
      add(clear(el), h("div", { class: "banner red" }, errorText(e)));
      return;
    }
    if (S !== mine) return;
    mine.data = data;
    add(clear(el),
      h("div", { class: "rev-layout" },
        (mine.listEl = h("nav", { class: "rev-list", attrs: { "aria-label": "Jobs" } })),
        (mine.detail = h("div", { class: "rev-detail" }))));
    render();
    loadRun();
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

  /** The next or previous job of the list. */
  step(dir) {
    if (!S || !S.data) return null;
    const jobs = listedJobs(S.data.jobs, S.openHist);
    const { job } = resolveSelection();
    const to = jobs[jobs.findIndex((j) => job && j.id === job.id) + dir];
    if (!to) return jobs.length ? `That is the ${dir > 0 ? "last" : "first"} job.` : "No jobs in this film yet.";
    S.ctx.navigate(jobHref(S.ctx, "shots", to));
    return null;
  },

  unmount() {
    if (S) {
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
  const data = await api.takes(mine.project, mine.film);
  if (S !== mine || seq !== mine.seq) return;
  mine.data = data;
  render();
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
  let job = want.job ? jobs.find((j) => j.id === want.job) : null;
  if (!job) job = jobs.find((j) => j.on_ladder) || jobs[0] || null;
  return job ? { kind: "job", job } : { kind: "none" };
}

function announceFocus() {
  const { sel } = S;
  const focus = sel.kind === "job" ? { view: "shots", job: sel.job.id, label: `the job ${sel.job.id}` } : null;
  const key = focus ? JSON.stringify(focus) : "";
  if (key === S.focusKey) return;
  S.focusKey = key;
  if (focus) S.ctx.setFocus(focus);
}

function render() {
  S.sel = resolveSelection();
  renderList();
  renderDetail();
  announceFocus();
}

// ----------------------------------------------------------------------------- left: the jobs
function renderList() {
  const { jobs } = S.data;
  const sel = S.sel;
  const selKey = sel.kind === "job" ? `job:${sel.job.id}` : "";
  if (sel.kind === "job" && !sel.job.on_ladder && sel.job.grade !== "draft") S.openHist.add(sel.job.scene);
  const sig = JSON.stringify([selKey, jobs.map((j) => [j.id, j.scene, j.scene_name, j.on_ladder, j.duration_s, j.history, j.grade, j.prompt && [j.prompt.v, j.prompt.verdict], j.takes.length])]);
  patch(S.listEl, sig, () => {
    const addJob = h("div", { class: "row" }, button("Add a job", {
      small: true,
      onClick: () => openJobAdd(S.ctx, S.sel && S.sel.kind === "job" ? S.sel.job.scene : null, (jid) => S && S.ctx.navigate(jobHref(S.ctx, "shots", { id: jid }))),
    }));
    if (!jobs.length) return h("div", {}, addJob, h("p", { class: "muted small" }, "No jobs yet."));
    return h("div", {}, addJob, jobsList(jobs, {
      selKey,
      openHist: S.openHist,
      hrefOf: (j) => jobHref(S.ctx, "shots", j),
      onNav: (hash) => S.ctx.navigate(hash),
      rowExtra: (j) => [
        j.duration_s ? h("span", {}, `${j.duration_s} s`) : null,
        h("span", {}, j.grade || "final"),
        j.prompt ? h("span", {}, `prompt ${String(j.prompt.v).replace(/^v/i, "v")}${verdictClass(j.prompt.verdict) === "pending" ? ", waiting on you" : ""}`) : h("span", {}, "no prompt"),
        j.takes.length ? h("span", {}, j.takes.length === 1 ? "1 take" : `${j.takes.length} takes`) : null,
      ],
    }));
  });
}

// ----------------------------------------------------------------------------- right: the job
function renderDetail() {
  const { sel } = S;
  if (sel.kind === "none") {
    resetPane();
    const scene = ((S.ctx.data && S.ctx.data.scenes) || []).find((s) => s.shots > 0); // in the film's order
    patch(S.detail, `none ${scene ? scene.id : ""}`, () => h("div", { class: "col" },
      scene ? h("div", { class: "row wrap st-routines" }, draftButton(S.ctx, "scenes-to-prompt", scene.id, "Draft a prompt from the storyboard")) : null,
      emptyState("No jobs in this film yet. Add a job to give a shot its prompt and its run.")));
    return;
  }
  const { job } = sel;
  const runSig = JSON.stringify(runOf(job));
  if (S.jobKey !== job.id || S.pane.runSig !== runSig) buildJobPane(job, runSig);
  const P = S.pane;
  const rev = S.ctx.data ? S.ctx.data.rev : null;
  if (rev !== P.pkgRev) {
    P.pkgRev = rev;
    P.pkg.reload();
    if (S.tk) S.tk.facts = null; // the ledger moved: what the take would send is read again
  }
  // the job's own facts moved (a grade or prompt written here): the server is asked again whether and how it runs
  const jobKey = JSON.stringify([job.grade, job.run, job.prompt, job.guide && job.guide.name, job.takes.length]);
  if (jobKey !== P.jobFacts) {
    if (P.jobFacts !== undefined && S.tk) S.tk.facts = null;
    P.jobFacts = jobKey;
  }
  patch(P.facts, JSON.stringify([job.id, job.scene_name, job.on_ladder, job.history, job.shots, job.run, job.duration_s, job.prompt, job.continuity, job.carries_on, job.grade, job.guide && [job.guide.name, job.guide.exists], job.takes.length]), () => factsView(job));
  patch(P.notices, JSON.stringify([job.same_failure, job.lock_notices, job.real_notices]), () => noticesView(job));
  patch(P.locks, JSON.stringify(job.locks || []), () => locksView(job));
  const capKey = JSON.stringify(job.cap || null); // the cap is the take log's: a new one does not move the ledger
  if (P.capKey !== undefined && capKey !== P.capKey) P.pkg.reload();
  P.capKey = capKey;
  if (P.cap) patch(P.cap, JSON.stringify([job.cap, job.spend]), () => capView(job));
  patch(P.count, JSON.stringify([job.takes.length, S.data.caps]), () => countView(job));
  renderTake();
}

function resetPane() {
  clearTimeout(S.priceTimer);
  clearTake();
  if (S.pane && S.pane.local) S.pane.local.stop();
  S.jobKey = null;
  S.pane = null;
}

/** The job pane. The server's run.kind picks the run it carries: the local render, the paid take, or its reason why not. */
function buildJobPane(job, runSig) {
  const run0 = runOf(job);
  const whyNot = run0.why_not;
  const kind = whyNot ? null : run0.kind; // the server's reason stands for the panel whenever it gives one
  resetPane();
  S.jobKey = job.id;
  delete S.detail.dataset.sig;
  // the answer to a new grade or target outlives a rebuild of the same job's pane (it can change whether and how it runs)
  if (!S.gradeOut || S.gradeOut.job !== job.id) S.gradeOut = { job: job.id, el: h("div", { class: "fm-out" }) };
  const P = { runSig, facts: h("div", {}), gradeOut: S.gradeOut.el, notices: h("div", {}), locks: h("div", {}), count: h("div", {}) };
  P.pkg = packagePanel(S.ctx, job.id, S.gradeOut.el);
  P.pkgRev = S.ctx.data ? S.ctx.data.rev : null;
  S.pane = P;

  const run = [];
  if (kind === "local") {
    P.local = runPanel(S.ctx, { kind: "local", item: job.id, label: `job ${job.id}` });
    run.push(h("div", { class: "rev-new" }, h("h3", { class: "rev-new-title" }, "Local render"), P.local.el));
  } else if (kind === "paid") {
    run.push(...paidSection(job, P));
  } else {
    run.push(h("div", { class: "rev-line amber", attrs: { role: "status" } },
      whyNot ? `This job cannot run: ${String(whyNot).replace(/\.?$/, ".")}` : "This job cannot run; the desk gave no reason."));
  }
  if (kind) run.push(queueLine(S.ctx, job.id));

  add(clear(S.detail),
    h("div", { class: "rev-head" }, P.facts, P.gradeOut, P.notices, P.count),
    section("Locks", {}, P.locks),
    section("Package", {}, P.pkg.el),
    section("Run", {}, run));
  if (P.price) P.price();
}

/** The paid take's parts: spend and cap, the price of the next take, the check, and A new take. */
function paidSection(job, P) {
  P.cap = h("div", {});
  P.checkOut = h("div", { class: "rev-check-out" });
  P.priceOut = h("div", { class: "rev-price-out muted" });
  S.tk = createTake(job.id);
  const jobId = job.id;
  const seconds = h("input", { class: "input", type: "number", min: "0", step: "any", value: job.duration_s ? String(job.duration_s) : "" });
  const res = h("select", { class: "select" }, RESOLUTIONS.map((r) => h("option", { value: r }, r)));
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
        " for one take",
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

  const checkBtn = button("Check before a take", {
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
  // the cost and the check stand down while the server says this job cannot run (renderTake)
  P.paidTools = h("div", { class: "col" },
    h("div", { class: "two-col rev-cost" },
      h("div", { class: "col" }, h("h3", { class: "rev-sub" }, "Spend and cap"), P.cap),
      h("div", { class: "col" },
        h("h3", { class: "rev-sub" }, "Price of the next take"),
        h("div", { class: "rev-price-in" },
          field("Seconds", seconds),
          field("Resolution", res),
          field("Guide seconds", guideSecs, "0 when the job sends no guide.")),
        P.priceOut)),
    h("div", { class: "row wrap" }, checkBtn),
    P.checkOut);
  return [P.paidTools, S.tk.root];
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

/** Make the job a draft or final (job.grade). Final as it stands, with the director's words, is in the job's form. */
/**
 * Make the job a draft or final (job.grade). The answer is shown in the pane's grade box, outside the facts, so it
 * survives the redraw the new grade causes: the grade's own line, then any "take N stays a draft: why" lines, or the
 * server's refusal (a turn running, final with earlier steps unmet).
 */
function gradeButtons(job) {
  const to = job.grade === "draft" ? "final" : "draft";
  const project = S.project;
  let busy = false;
  const btn = button(to === "draft" ? "Make it a draft" : "Make final", {
    small: true,
    onClick: async () => {
      if (busy || !S || !S.pane) return;
      busy = true;
      const res = await runOp(project, { op: "job.grade", scene: job.scene, id: job.id, grade: to }, { host: S.pane.gradeOut });
      busy = false;
      if (res) await afterWrite(project);
    },
  });
  return btn;
}

function factsView(job) {
  const prompt = job.prompt;
  const n = job.takes.length;
  return h("div", { class: "rev-facts" },
    h("div", { class: "row wrap" },
      h("h2", { class: "rev-job-title" }, job.id),
      job.on_ladder || job.grade === "draft" ? null : pill("history", "history"),
      job.scene_name ? h("span", { class: "muted" }, job.scene_name) : null,
      h("span", { class: "spacer" }),
      button("Edit the job", { small: true, onClick: () => openJobForm(S.ctx, job.id) }),
      button("Add a flag", { small: true, onClick: () => openFlagAdd(S.ctx, `job:${job.id}`) }),
      activityButton(S.ctx, `job:${job.id}`, `the job ${job.id}`),
      discussButton(S.ctx, `job:${job.id}`, `the job ${job.id}`)),
    job.history && job.grade !== "draft" ? h("p", { class: "muted small" }, job.history) : null,
    h("dl", { class: "kv" },
      h("dt", {}, "Shots"), h("dd", {}, job.shots && job.shots.length ? job.shots.join(", ") : "none"),
      h("dt", {}, "Route"), h("dd", {}, runOf(job).route || h("span", { class: "faint" }, "none: this job cannot run")),
      h("dt", {}, "Duration"), h("dd", {}, job.duration_s ? `${job.duration_s} s` : "not set"),
      h("dt", {}, "Grade"), h("dd", {}, h("span", { class: "row wrap" }, gradePill(job.grade), gradeButtons(job))),
      h("dt", {}, "Prompt"),
      h("dd", {},
        prompt
          ? h("span", { class: "row wrap" },
              h("span", {}, `version ${String(prompt.v).replace(/^v/i, "")}`),
              pill(verdictClass(prompt.verdict), verdictWords(prompt.verdict)),
              prompt.file ? button("Read the prompt", { kind: "small", onClick: () => openFile(prompt.file, S.project) }) : null,
              verdictClass(prompt.verdict) === "pending"
                ? ruleItem(h("span", { class: "row wrap" }, promptButton(job, prompt.v, "approve"), promptButton(job, prompt.v, "reject")), `${job.id}:${prompt.v}`, `Prompt ${prompt.v} of ${job.id}`)
                : null,
              newPromptButton(job, "Write a new version"),
              moreMenu(`the prompt of ${job.id}`, [
                compareItem(S.ctx, { scope: job.id, kind: "prompt", what: `the prompt of ${job.id}`, count: prompt.count }),
              ]))
          : h("span", { class: "row wrap" }, "none yet", newPromptButton(job, "Write the prompt"))),
      h("dt", {}, "Continuity"),
      h("dd", {}, continuityLines(job.continuity, h("a", { href: stepHref(S.project, job.film, "storyboard", job.scene) }, "The scene on the Storyboard"))),
      job.carries_on ? [h("dt", {}, "Carries on from"), h("dd", { class: job.carries_on.there ? "" : "amber" }, job.carries_on.take, job.carries_on.there ? null : ": not a take yet")] : null,
      h("dt", {}, "Guide"),
      h("dd", {}, job.guide
        ? [job.guide.name, job.guide.exists ? null : " (not on disk)"]
        : h("span", {}, "none: this job sends no guide video", job.grade === "draft" ? h("span", { class: "muted" }, ". A draft runs without one.") : null)),
      h("dt", {}, "Takes"),
      h("dd", {}, n ? h("a", { href: jobHref(S.ctx, "pick", job) }, `${n === 1 ? "1 take" : `${n} takes`}: watch and judge on Pick`) : "none yet")));
}

/** The verdict on the job's waiting prompt version, given here. */
function promptButton(job, v, verdict) {
  return ruleKey(button(`${verdict === "approve" ? "Approve" : "Reject"} prompt ${v}`, {
    kind: verdict, small: true,
    onClick: async () => {
      if (!(await ruleVersion(S.project, { scope: job.id, kind: "prompt", v, seen: job.prompt.seen, url: job.prompt.file && job.prompt.file.text_url }, verdict, `prompt ${v} of ${job.id}`))) return;
      if (!S) return; // the director left Shots while the answer was on its way
      if (S.tk) { S.tk.refused = null; S.tk.facts = null; }
      await afterWrite(S.project);
    },
  }), verdict);
}

/** A new version of the job's prompt by form (text.new), starting from the current one. */
function newPromptButton(job, label) {
  const p = job.prompt;
  return button(label, { kind: "small", onClick: () => openTextForm(S.ctx, job.id, "prompt", { textUrl: p && p.file ? p.file.text_url : null, version: p ? `prompt ${p.v}` : null }) });
}

/** The locks that apply to the job (its cast and places' locks, and the lens), and whether its prompt carries their words. */
function locksView(job) {
  const locks = job.locks || [];
  if (!locks.length) return h("p", { class: "small faint" }, "No lock applies to this job.");
  return h("div", { class: "rev-locks" }, locks.map((k) => h("div", { class: "row wrap rev-lockrow" },
    h("a", { class: "mono", href: stepHref(S.project, S.ctx.film || job.film, "assets", `lock:${k.id}`) }, k.id),
    h("span", { class: "small muted" }, [k.kind, k.owner].filter(Boolean).join(", ")),
    k.title ? h("span", {}, k.title) : null,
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
  if (c.note_at && n >= c.note_at) return h("div", { class: "rev-line amber" }, `${n} takes on this job; the method's note is at ${c.note_at}`);
  return h("div", { class: "rev-line muted" }, c.takes ? `${n} of ${c.takes} takes` : n === 1 ? "1 take" : `${n} takes`);
}

function countView(job) {
  return countLine(job, S.data && S.data.caps);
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
      text: said || `The cap is the most you are willing to spend on ${job.id}. The take log keeps it.`,
      label: "Dollar cap for this job",
      type: "number",
      required: true,
      confirmLabel: "Next",
      initial: text,
    });
    if (typeof text !== "string") return;
    const usd = Math.round(Number(text) * 100) / 100;
    if (!Number.isFinite(usd) || !(usd > 0)) {
      said = "Enter a dollar figure above zero.";
      continue;
    }
    const yes = await confirmDialog({ title: "Set the cap", text: `Set the cap for ${job.id} to ${fmt.money(usd)}?`, confirmLabel: "Set cap" });
    if (yes !== true) return;
    try {
      await api.takeCap(project, { job: jobId, usd });
      break;
    } catch (e) {
      said = refusalWords(e);
    }
  }
  toast("Cap set.", "ok");
  await afterWrite(project);
}

function asText(x) {
  return typeof x === "string" ? x : JSON.stringify(x);
}

// ----------------------------------------------------------------------------- a new take (the one paid path)
// prepare (spends nothing) -> read the price -> press the priced button -> confirm in the dialog. Nothing is prefilled,
// nothing is retried, and the quote lives only in this job's state: choosing another job drops it.
const TAKE_LABELS = ["performance", "action", "test"];
const RUN_POLL_MS = 2000;
const STAGE_WORDS = {
  cap: "The cap check refused this take.",
  dry: "The runner's check refused this take.",
  price: "No price could be found for this take.",
};
const PRICE_SOURCE_WORDS = { runner: "the runner's figure", job: "the job file's figure", rates: "from the rates on file" };
const FETCH_LABEL = "Fetch the result (no new charge)";
const REGISTER_LABEL = "Register the take (no new charge)"; // the file is already on disk; the ledger does not hold it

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
  const name = `rev-label-${jobId}`;
  const radios = TAKE_LABELS.map((l) => h("input", { type: "radio", name, value: l, on: { change: () => syncStart() } }));
  const changedEl = h("input", { class: "input", type: "text", maxLength: 300, attrs: { "aria-label": "The one thing changed since the last take" }, on: { input: () => syncStart() } });
  const changedField = field("The one thing changed since the last take", changedEl, "Type none for a rerun.");
  const group = h("div", { class: "rev-radios", attrs: { role: "radiogroup", "aria-label": "Label for this take" } },
    TAKE_LABELS.map((l, i) => h("label", { class: "rev-radio" }, radios[i], l)));
  const form = h("div", { class: "rev-new-form" }, field("Label", group), changedField);
  const tk = {
    jobId,
    radios,
    changedEl,
    changedField,
    form,
    top: h("div", {}),
    factsBox: h("div", {}),
    runBox: h("div", {}),
    results: h("div", {}),
    below: h("div", {}),
    root: null,
    quote: null, // {id, job, usd, usd_source, take, seconds, res, expires_s, first_take, check_lines, dry_lines, expiresAt}
    refused: null, // {stage, lines}
    note: null, // one plain line from a refusal, shown above the form
    preparing: false,
    confirming: false,
    starting: false,
    clockId: 0,
    startBtn: null,
    startHint: null,
    countEl: null,
    runTitle: null,
    elapsedEl: null,
    outEl: null,
    outSig: "",
  };
  tk.root = h("div", { class: "rev-new" },
    h("h3", { class: "rev-new-title" }, "A new take"),
    tk.top, tk.runBox, tk.results, tk.factsBox, form, tk.below);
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
  const going = !!st && (!!st.busy || (!!st.run && st.run.state === "running"));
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
  const unfinished = showResults && st ? (st.unfinished || []).filter((u) => u.job === job.id) : [];
  const resultsSig = showResults
    ? JSON.stringify([run && [run.id, run.state, run.take, run.usd, run.exit, run.log_refused, run.resume_id, (run.lines || []).length], mine.dismissed.has(run && run.id), unfinished, st && st.fetch_time, tk.note, mine.resuming, rs.elsewhere])
    : "off";
  patch(tk.results, resultsSig, () => (showResults ? resultsView(run, unfinished, rs) : null));

  const showForm = phase === "idle" || phase === "preparing" || phase === "ready";
  // the server's check-facts refusal (a final off the ladder, no route it runs, no job.json...) is the answer to
  // "can this job run": its sentence stands alone, with nothing to press
  const refused = phase === "idle" && !!(tk.facts && tk.facts.error);
  tk.form.hidden = !showForm || refused;
  if (mine.pane.paidTools) mine.pane.paidTools.hidden = refused;
  tk.changedField.hidden = !(tk.quote ? !tk.quote.first_take : job.takes.length > 0);

  const factsSig = tk.facts && (tk.facts.loading ? "l" : tk.facts.error ? "e" : JSON.stringify(tk.facts.data));
  patch(tk.factsBox, phase === "idle" ? `idle:${factsSig || "-"}` : "off", () => (phase === "idle" ? sendFactsView(job) : null));
  const belowSig = JSON.stringify([phase, tk.quote && tk.quote.id, tk.refused, rs.elsewhere, rs.other, factsSig, job.prompt && job.prompt.verdict]);
  patch(tk.below, belowSig, () => belowView(phase, job, rs));

  ensureClock(tk, phase === "ready" || phase === "running");
  tickClock();
  syncStart();
}

function topView(phase, runner) {
  const parts = [];
  if (phase === "loading") parts.push(h("p", { class: "muted small" }, spinner(), " Reading the runner's state."));
  else if (phase === "error") {
    parts.push(h("div", { class: "rev-line red" }, S.runError),
      h("div", { class: "row wrap" }, button("Check again", { small: true, onClick: () => loadRun() })));
  } else if (phase === "none") parts.push(h("p", { class: "muted" }, "No runner is set up on this desk."));
  if (runner === "test") parts.push(h("div", { class: "rev-testline" }, "Test runner: nothing is sent and nothing is spent."));
  if (S.runError && S.runStatus) parts.push(h("div", { class: "rev-line red small" }, `${S.runError} This is the last state the desk gave.`));
  return h("div", { class: "col" }, parts);
}

function runningView() {
  const tk = S.tk;
  tk.runTitle = h("div", { class: "rev-running-title" }, "A take is running");
  tk.elapsedEl = h("span", { class: "muted mono" }, "");
  tk.outEl = h("div", { class: "rev-out rev-out-live mono", attrs: { role: "log", "aria-live": "off" } });
  tk.outSig = "";
  return h("div", { class: "rev-running" },
    h("div", { class: "row wrap" }, tk.runTitle, tk.elapsedEl),
    tk.outEl,
    h("p", { class: "muted small" }, "Leaving this page or closing the desk does not stop it."));
}

function fillRunning(run) {
  const tk = S.tk;
  if (!tk || !tk.outEl) return;
  const n = run && run.take !== null && run.take !== undefined ? run.take : S.startedTake && S.startedTake.job === tk.jobId ? S.startedTake.take : null;
  const resume = !!run && run.phase === "resume";
  tk.runTitle.textContent = resume ? "Fetching the result (no new charge)" : n !== null ? `Take ${n} is running` : "A take is running";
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

function resultsView(run, unfinished, rs) {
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
    const job = currentJob();
    parts.push(h("div", { class: "rev-result" },
      h("div", { class: "row wrap" },
        h("span", { class: "rev-result-title" }, typeof shown.usd === "number" ? `Take ${shown.take} is in: ${money(shown.usd)}` : `Take ${shown.take} is in`),
        job ? h("a", { class: "btn small", href: jobHref(S.ctx, "pick", job, shown.take) }, `Watch take ${shown.take} on Pick`) : null,
        h("span", { class: "spacer" }),
        button("Dismiss", { kind: "ghost small", onClick: () => dismissRun(shown.id) })),
      typeof shown.log_refused === "string" && shown.log_refused
        ? h("div", { class: "rev-line amber" }, `The take is in the ledger; the take log entry was refused: ${shown.log_refused}`)
        : null));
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
  if (rest.length) {
    parts.push(h("div", { class: "rev-unfinished" },
      h("div", { class: "rev-sub" }, "Paid for, not yet in the ledger"),
      rest.map((u) => h("div", { class: "row wrap rev-unf-row" },
        h("span", {}, u.take !== null && u.take !== undefined ? `Take ${u.take}` : "A take"),
        h("span", { class: "faint small" }, u.original ? `sent from the world ${u.original}: fetch it there` : u.on_disk ? "the file is here" : "sent, not fetched"),
        h("span", { class: "faint small mono truncate", title: "request id" }, u.request_id),
        h("span", { class: "spacer" }),
        u.original ? null : fetchButton(tk.jobId, u.request_id, rs, u.on_disk === true)))));
  }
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

/** Fetches a result already paid for. One call per press; the page never repeats it. */
async function fetchResult(jobId, requestId, btn) {
  const mine = S;
  if (!mine || mine.resuming !== null) return;
  mine.resuming = requestId;
  if (btn) btn.disabled = true;
  const tk = mine.tk;
  if (tk) tk.note = null;
  renderTake();
  try {
    const r = await api.runResume(mine.project, { job: jobId, request_id: requestId });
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

function belowView(phase, job, rs) {
  const tk = S.tk;
  const elsewhereLine = rs.elsewhere && rs.other
    ? h("div", { class: "rev-line amber" }, `A run is going for ${rs.other.job}.${rs.other.project && rs.other.project !== S.project ? ` (project ${rs.other.project})` : ""}`)
    : null;
  if (phase === "preparing") {
    return h("div", { class: "row wrap" }, spinner(), h("span", { class: "muted" }, "Running the cap check and the dry run. Nothing is charged."));
  }
  if (phase === "starting") {
    return h("div", { class: "row wrap" }, spinner(), h("span", { class: "muted" }, "Sending the take."));
  }
  if (phase === "refused") {
    const r = tk.refused;
    if (r.stage === "gate") {
      // the gate refused before anything was uploaded: its sentence, and the action that fixes it
      return h("div", { class: "col rev-refused" },
        h("div", { class: "rev-line red", attrs: { role: "alert" } }, (r.lines && r.lines[0]) || "The gate refused this take."),
        gateFixes(job, r.sends),
        elsewhereLine,
        h("div", { class: "row wrap" }, button("Read the facts again", { small: true, onClick: () => { tk.refused = null; tk.facts = null; renderTake(); } })));
    }
    return h("div", { class: "col rev-refused" },
      h("div", { class: "rev-line red" }, STAGE_WORDS[r.stage] || "This take was refused."),
      lineBox(r.lines, { redAll: true }),
      elsewhereLine,
      h("div", { class: "row wrap" }, button("Prepare again", { disabled: rs.elsewhere, onClick: () => doPrepare() })));
  }
  if (phase === "ready") return readyView(job);
  if (phase === "idle") return idleView(job, rs, elsewhereLine);
  return null;
}


/**
 * Before the director presses anything: what the check will send, read offline (check-facts), and the one button
 * that uploads the files and asks the price. A failed gate shows its sentence and its fix in place of the button.
 */
function idleView(job, rs, elsewhereLine) {
  const tk = S.tk;
  const box = h("div", { class: "col" });
  const f = tk.facts && tk.facts.data;
  if (!f) return null; // the facts above are still being read, or could not be
  const n = f.upload_count || 0;
  if (f.gate && !f.gate.ok) {
    add(box, h("div", { class: "rev-line red", attrs: { role: "alert" } }, f.gate.line), gateFixes(job, f.sends), elsewhereLine);
    return box;
  }
  add(box,
    h("p", { class: "small muted" }, n ? "This uploads the files and asks the provider for the price. No charge is made by it." : "This asks the provider for the price; nothing is uploaded. No charge is made by it.", ` Time: ${f.check_time}.`),
    elsewhereLine,
    h("div", { class: "row wrap" }, button(n ? `Upload ${n} ${n === 1 ? "file" : "files"} to ${f.route} and get the price` : `Get the price on ${f.route}`, { disabled: rs.elsewhere, onClick: () => doPrepare() })));
  return box;
}

/** What the take would send, read offline before anything is pressed (shown above the label and the button). */
function sendFactsView(job) {
  const tk = S.tk;
  const box = h("div", { class: "col" });
  if (!tk.facts) {
    tk.facts = { loading: true };
    const mine = S;
    api.checkFacts(mine.project, job.id).then(
      (f) => { if (S === mine && S.tk === tk) { tk.facts = { data: f }; tk.belowKey = null; renderTake(); } },
      (e) => { if (S === mine && S.tk === tk) { tk.facts = { error: e }; renderTake(); } });
  }
  if (tk.facts.loading) return add(box, h("p", { class: "muted small" }, spinner(), " Reading what this take would send."));
  if (tk.facts.error) {
    add(box, h("div", { class: "rev-line amber", attrs: { role: "status" } }, `This job cannot run: ${errorText(tk.facts.error).replace(/\.?$/, ".")}`),
      h("div", { class: "row wrap" }, button("Read again", { small: true, onClick: () => { tk.facts = null; renderTake(); } })));
    return box;
  }
  const f = tk.facts.data;
  add(box, quoteFacts([
    ["Prompt", promptWords(f.sends && f.sends.prompt)],
    ["Route", f.route || "not set"],
    ["Grade", f.grade || job.grade || "final"],
    ["Cost", f.usd === null ? "no price on file: the check below asks the provider for it" : `${fmt.money(f.usd)}, ${PRICE_SOURCE_WORDS[f.usd_source]}; the check below gives the exact price`],
    timeRow(f.time),
    budgetRow(f.budget),
    ["Guide", guideWords(f.sends, job)],
    ...sendsRows(f.sends, { notices: f.notices }).filter((r) => r && r[0] !== "Prompt"),
    lockRow(f.lock_notices),
  ]));
  return box;
}

/** Whether the run sends a guide video, in words. */
function guideWords(sends, job) {
  const g = sends && Array.isArray(sends.files) ? sends.files.find((x) => x.role === "guide") : null;
  if (g) return g.path || "the job's clip";
  return job.grade === "draft" ? "none: this draft sends no guide video" : "none: this job sends no guide video";
}

/** The locked locks whose words the prompt lacks, as a fact row; null when there are none. */
function lockRow(notices) {
  return Array.isArray(notices) && notices.length ? ["Lock notices", h("div", { class: "amber" }, listOr(notices.map(String), ""))] : null;
}

/** What fixes a failed gate: approve the new prompt version, or write the package again. */
function gateFixes(job, sends) {
  const out = [];
  const p = sends && sends.prompt;
  if (p && !p.approved && p.matches_registered !== false) {
    // the new version waits for the director: read it, approve it here (the verdict and an optional note)
    if (job.prompt && job.prompt.file) out.push(button(`Read prompt ${p.v}`, { small: true, onClick: () => openFile(job.prompt.file, S.project) }));
    const approve = promptButton(job, p.v, "approve");
    // a waiting prompt is already the keys' item, in the job's facts above; a rejected one is offered only here
    out.push(job.prompt && verdictClass(job.prompt.verdict) === "pending" ? approve
      : ruleItem(h("span", { class: "row wrap" }, approve), `${job.id}:${p.v}:again`, `Prompt ${p.v} of ${job.id}`));
  }
  if (p && p.matches_registered === false) out.push(newPromptButton(job, "Save the file as a new prompt version"));
  if (sends && Array.isArray(sends.package_drift) && sends.package_drift.length) {
    const w = opAction({ project: S.project, label: "Write the package again", body: { op: "package.write", job: job.id }, onDone: async () => { S.tk.refused = null; S.tk.facts = null; await afterWrite(S.project); } });
    out.push(w.el);
  }
  if (sends && Array.isArray(sends.files) && sends.files.some((f) => f.after_approval === true) && !out.length) {
    out.push(h("span", { class: "small muted" }, "A reference changed after the approval: read the job again and approve its prompt, or put the reference back."));
  }
  return out.length ? h("div", { class: "row wrap" }, out) : null;
}

function readyView(job) {
  const tk = S.tk;
  const q = tk.quote;
  const source = PRICE_SOURCE_WORDS[q.usd_source];
  tk.countEl = h("span", { class: "muted mono" }, "");
  tk.startBtn = button(`Start the paid take: ${money(q.usd)}`, { kind: "primary danger rev-spend", onClick: () => onStartClick() });
  tk.startHint = h("span", { class: "muted small", attrs: { "aria-live": "polite" } }, "");
  // the same facts, in the same order, as the local render, the Gemini review and the voice run
  const files = Number.isFinite(Number(q.files)) ? Number(q.files) : (Array.isArray(q.uploads) ? q.uploads.length : 0);
  const prompt = q.prompt ? `prompt ${q.prompt.v}, ${q.prompt.approved ? "approved" : "not the approved version"}` : "no prompt";
  return h("div", { class: "col rev-ready" },
    quoteFacts([
      ["What will run", `take ${q.take} of job ${q.job}, ${prompt}`],
      ["On", files ? `${q.route || "the paid route"}: ${files} ${files === 1 ? "file" : "files"}, ${q.size} uploaded` : `${q.route || "the paid route"}. Nothing is uploaded: this job sends no files`],
      ["Cost", [h("b", {}, money(q.usd)), ` for ${q.seconds} s at ${q.res}${source ? `, ${source}` : ""}; this price holds for `, tk.countEl]],
      timeRow(q.time),
      budgetRow(q.budget),
      ["What it writes", `take ${q.take}'s video and its ledger entry, waiting for your read`],
      ["Problems", h("span", { class: "muted" }, "none found")],
      ["Guide", guideWords(q.sends, job)],
      ...sendsRows(q.sends, { notices: q.notices }).filter((r) => r && r[0] !== "Prompt"),
      lockRow(q.lock_notices),
    ]),
    q.gate_line ? h("p", { class: "small muted" }, q.gate_line) : null,
    h("details", { class: "rn-tool" }, h("summary", {}, "The cap check's own lines"), lineBox(q.check_lines)),
    h("details", { class: "rn-tool" }, h("summary", {}, "The runner's dry run, its own lines"), lineBox(q.dry_lines)),
    h("div", { class: "row wrap" }, tk.startBtn, tk.startHint));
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
      tk.note = { line: "The quote ran out. Prepare again to see the price." };
      renderTake();
      return;
    }
    if (tk.countEl) tk.countEl.textContent = clock(left);
  }
  const run = S.runStatus && S.runStatus.run;
  if (tk.elapsedEl && run && run.state === "running") {
    const t0 = startedMs(run);
    tk.elapsedEl.textContent = t0 === null ? "" : `${clock((Date.now() - t0) / 1000)} elapsed`;
  }
}

function chosenLabel(tk) {
  const r = tk.radios.find((x) => x.checked);
  return r ? r.value : "";
}

/** The priced button is enabled only for a live quote, a chosen label, and (after a first take) a typed change. */
function syncStart() {
  const tk = S && S.tk;
  if (!tk || !tk.startBtn || !tk.quote) return;
  const needChanged = !tk.quote.first_take;
  const missing = [];
  if (!chosenLabel(tk)) missing.push("Choose a label.");
  if (needChanged && !tk.changedEl.value.trim()) missing.push("Type the one thing changed.");
  tk.startBtn.disabled = missing.length > 0 || tk.starting || tk.confirming;
  tk.startHint.textContent = missing.join(" ");
}

// ---- the director's two writes
async function doPrepare() {
  const mine = S;
  const tk = mine && mine.tk;
  if (!tk || tk.preparing || tk.starting || tk.quote) return;
  const rs = runState(tk.jobId);
  if (rs.running || rs.elsewhere) return;
  tk.preparing = true;
  tk.note = null;
  tk.refused = null;
  renderTake();
  let result = null;
  let failed = null;
  try {
    result = await api.runPrepare(mine.project, { job: tk.jobId });
  } catch (e) {
    failed = errorText(e);
  }
  if (S !== mine || S.tk !== tk) return; // the director has moved on: the answer is dropped, not kept
  tk.preparing = false;
  if (failed !== null) tk.note = { line: failed };
  else if (result && result.ok === false) tk.refused = { stage: String(result.stage || ""), lines: Array.isArray(result.lines) ? result.lines : [], sends: result.sends || null };
  else if (result && result.ok === true && result.quote && Number.isFinite(Number(result.quote.usd))) {
    const q = result.quote;
    tk.quote = {
      ...q,
      usd: Number(q.usd),
      check_lines: Array.isArray(q.check_lines) ? q.check_lines : [],
      dry_lines: Array.isArray(q.dry_lines) ? q.dry_lines : [],
      expiresAt: Date.now() + Math.max(0, Number(q.expires_s) || 0) * 1000,
    };
  } else tk.note = { line: "The desk gave an answer this page could not read. Prepare again." };
  renderTake();
}

async function onStartClick() {
  const mine = S;
  const tk = mine && mine.tk;
  const q = tk && tk.quote;
  if (!q || tk.starting || tk.confirming) return;
  const label = chosenLabel(tk);
  const changed = tk.changedEl.value.trim();
  const needChanged = !q.first_take;
  if (!label || (needChanged && !changed)) return syncStart();
  if (Date.now() >= q.expiresAt) return tickClock();
  const job = currentJob();
  const total = money(q.usd);
  tk.confirming = true;
  syncStart();
  let yes = false;
  try {
    yes = await confirmDialog({
      title: `Spend ${total}?`,
      text: `This starts take ${q.take} of ${q.job} on ${q.route || (job && runOf(job).route) || "its route"}. It is charged when it is sent and cannot be undone. Time: ${q.time}.${q.budget && q.budget.over ? ` ${budgetOver(q.budget)}` : ""}`,
      confirmLabel: `Spend ${total}`,
      kind: "primary danger",
    });
  } finally {
    tk.confirming = false;
  }
  // Every condition is read again: the dialog may have stayed open past the quote, the job, or the typed words.
  if (yes !== true || S !== mine || S.tk !== tk || tk.quote !== q || tk.starting) return syncStart();
  if (Date.now() >= q.expiresAt || chosenLabel(tk) !== label || (needChanged && !tk.changedEl.value.trim())) return tickClock();
  tk.starting = true;
  tk.quote = null; // the quote is spent from the page's point of view: it can be sent once
  mine.startedTake = { job: q.job, take: q.take };
  renderTake();
  const body = { quote: q.id, confirm_usd: q.usd, label };
  if (needChanged) body.changed = changed;
  try {
    const r = await api.runStart(mine.project, body);
    if (S !== mine) return;
    if (r && r.run) {
      // The next take needs a fresh choice: nothing of this one is carried over.
      for (const radio of tk.radios) radio.checked = false;
      tk.changedEl.value = "";
      mine.sawRunning.add(r.run.id);
      mine.runStatus = { ...(mine.runStatus || { runner: "live", unfinished: [] }), run: r.run, busy: { project: mine.project, job: q.job } };
    }
  } catch (e) {
    if (S !== mine) return toast(errorText(e), "error");
    const line = e instanceof ApiError && e.status === 0
      ? `${errorText(e)} The page cannot tell whether the take was sent; the state below is what the desk reports.`
      : errorText(e);
    if (S.tk === tk) tk.note = { line, lines: e && Array.isArray(e.lines) ? e.lines : [] };
    else toast(line, "error");
  } finally {
    tk.starting = false;
  }
  if (S !== mine) return;
  renderTake();
  loadRun();
}
