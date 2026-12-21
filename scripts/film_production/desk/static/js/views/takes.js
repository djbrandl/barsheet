// Film Desk: the Takes view (#/p/<name>/takes[/<job>[/<take n>]]).
// The take and its guide clip play as one; the director's call (WIN, FAIL, a verdict, a note) is written only from a button.
// update() patches the lists around the player and never rebuilds the two <video> elements while the take is unchanged.

import { api, ApiError } from "../api.js";
import { h, add, clear, fmt, pill, button, section, field, emptyState, spinner, toast, attempt, confirmDialog, promptDialog, errorText, isTyping, openFile, discussButton, missingText } from "../ui.js";
import { openJobForm, openJobAdd, openTextForm, openFlagAdd } from "../forms.js";
import { packagePanel, reportsBlock } from "../panels.js";
import { opAction } from "../form.js";
import { askVerdict } from "./film.js";
import { reviewButton, runPanel, quoteFacts, listOr, sendsRows, promptWords } from "../runs.js";

const SPEEDS = [0.25, 0.5, 1];
const RESOLUTIONS = ["480p", "720p", "1080p"];
const DRIFT_S = 0.25; // while playing, the guide is re-seeked only past this; play, pause, seek and rate change resync exactly
const DEFAULT_FPS = 24;
const PRICE_DEBOUNCE_MS = 400;
const CLAUDE_MISSING = "Claude Code was not found on this PC.";

let S = null; // the state of the mounted view; null while unmounted

const enc = encodeURIComponent;

// ----------------------------------------------------------------------------- small helpers
function takesHash(project, job, n) {
  let hash = `#/p/${enc(project)}/takes`;
  if (job !== undefined && job !== null) hash += `/${enc(job)}`;
  if (n !== undefined && n !== null) hash += `/${enc(n)}`;
  return hash;
}

function verdictClass(v) {
  const s = String(v || "").toLowerCase();
  if (s.startsWith("approv")) return "approved";
  if (s.startsWith("reject")) return "rejected";
  if (s === "superseded" || s === "retired") return s;
  if (s === "" || s === "pending") return "pending";
  return "none"; // a word this view does not know: grey, shown as written
}

function verdictWords(v) {
  const c = verdictClass(v);
  if (c === "pending") return "waiting on you";
  return c === "none" ? String(v) : c;
}

function fpsOf(ctx) {
  const f = Number(ctx.data && ctx.data.format && ctx.data.format.fps);
  return f > 0 && f <= 240 ? f : DEFAULT_FPS;
}

function versionWord(v) {
  const s = String(v ?? "");
  return /^v/i.test(s) ? s : `v${s}`;
}

function asText(x) {
  return typeof x === "string" ? x : JSON.stringify(x);
}

function playableVideo(file) {
  return !!file && file.kind === "video" && file.exists && !!file.url;
}

/** Rebuild `box` only when `sig` differs from the last build, so a refresh does not disturb focus. */
function patch(box, sig, build) {
  if (box.dataset.sig === sig) return;
  box.dataset.sig = sig;
  clear(box);
  const content = build();
  if (content) add(box, content);
}

function bullets(items) {
  return h("ul", { class: "rev-bullets" }, items.map((i) => h("li", {}, asText(i))));
}

// ----------------------------------------------------------------------------- mount / update / unmount
export default {
  async mount(el, ctx) {
    const mine = {
      root: el,
      ctx,
      project: ctx.project,
      data: null,
      seq: 0,
      fps: fpsOf(ctx),
      sel: null,
      pin: null, // the take being shown for a job whose route names no take
      paramsKey: null,
      openHist: new Set(),
      jobKey: null,
      pane: null,
      reviewKey: null,
      rev: null,
      player: null,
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
      sawRunning: new Set(), // run ids seen going on this page: only those select their new take when they finish
      finished: new Set(),
      dismissed: new Set(),
      startedTake: null,
      pendingShow: null, // {job, take}: a finished take waiting for the director's "Show take" press
      resuming: null,
    };
    S = mine;
    add(el, spinner());
    let data;
    try {
      [data, mine.targets] = await Promise.all([api.takes(ctx.project), readTargets(ctx.project)]);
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
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("keyup", onKeyUp);
    render();
    loadRun();
  },

  async update(ctx) {
    if (!S) return;
    S.ctx = ctx;
    S.fps = fpsOf(ctx);
    if (!S.data) return; // the first fetch failed or has not finished: nothing is on screen to patch
    loadRun();
    await refetch();
  },

  unmount() {
    document.removeEventListener("keydown", onKeyDown);
    document.removeEventListener("keyup", onKeyUp);
    if (S) {
      clearTimeout(S.priceTimer);
      clearTimeout(S.runTimer);
      clearTake();
      destroyPlayer();
    }
    S = null;
  },
};

async function refetch() {
  const mine = S;
  if (!mine) return;
  const seq = ++mine.seq;
  const [data, targets] = await Promise.all([api.takes(mine.project), readTargets(mine.project)]);
  if (S !== mine || seq !== mine.seq) return;
  mine.data = data;
  mine.targets = targets;
  render();
}

/**
 * Each job's target from the model (the takes list does not carry it): Map job id -> target or "". null when the model
 * could not be read; the job pane then keeps the paid take, as before targets were read here.
 */
async function readTargets(project) {
  try {
    const model = await api.model(project);
    const map = new Map();
    for (const sc of Array.isArray(model && model.scenes) ? model.scenes : []) {
      for (const jb of Array.isArray(sc.jobs) ? sc.jobs : []) map.set(jb.id, jb.target ? String(jb.target) : "");
    }
    return map;
  } catch {
    return null;
  }
}

/** How a job runs: "local" (an h3 job renders on this PC), "paid" (a paid take), or "none" (no target chosen yet). */
function runKind(job) {
  if (!S.targets) return "paid";
  const target = S.targets.get(job.id) || "";
  return target === "h3" ? "local" : target ? "paid" : "none";
}

/** After a write: redraw the shell around the view, then refetch the takes and patch. */
async function afterWrite(project) {
  const mine = S;
  if (!mine || mine.project !== project) return; // the director has moved to another project: nothing here to patch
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
  const { jobs, tests } = S.data;
  const [a, b] = S.ctx.params;
  const paramsKey = S.ctx.params.join("/");
  if (paramsKey !== S.paramsKey) S.pin = null; // a fresh route: show the route's take, or the latest
  S.paramsKey = paramsKey;

  if (a && a.startsWith("test:")) {
    const name = a.slice(5);
    const log = tests.find((t) => t.job === name && (b === undefined || Number(t.take) === Number(b)));
    if (log) return { kind: "test", log };
  }
  let job = a ? jobs.find((j) => j.id === a) : null;
  if (!job) job = jobs.find((j) => j.on_ladder && j.takes.length) || jobs[0] || null;
  if (!job) return tests.length ? { kind: "test", log: tests[0] } : { kind: "none" };

  let take = null;
  if (job.takes.length) {
    if (b !== undefined) take = job.takes.find((t) => t.n === Number(b)) || null;
    else if (S.pin && S.pin.job === job.id) take = job.takes.find((t) => t.n === S.pin.n) || null;
    if (!take) take = job.takes.reduce((latest, t) => (t.n > latest.n ? t : latest));
  }
  S.pin = take ? { job: job.id, n: take.n } : null;
  return { kind: "job", job, take };
}

function announceFocus() {
  const { sel } = S;
  let focus = null;
  if (sel.kind === "job") {
    focus = sel.take
      ? { view: "takes", job: sel.job.id, take: sel.take.n, label: `take ${sel.take.n} of ${sel.job.id}` }
      : { view: "takes", job: sel.job.id, label: `${sel.job.id}, no takes yet` };
  } else if (sel.kind === "test") {
    focus = { view: "takes", job: sel.log.job, take: sel.log.take, label: `test take ${sel.log.take} of ${sel.log.job}` };
  }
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
  const { jobs, tests } = S.data;
  const sel = S.sel;
  const selKey = sel.kind === "job" ? `job:${sel.job.id}` : sel.kind === "test" ? `test:${sel.log.job}:${sel.log.take}` : "";
  if (sel.kind === "job" && !sel.job.on_ladder) S.openHist.add(sel.job.scene);
  const sig = JSON.stringify([
    selKey,
    jobs.map((j) => [j.id, j.scene, j.scene_name, j.on_ladder, j.duration_s, j.history, j.spend && j.spend.usd, j.takes.map((t) => [t.n, t.verdict])]),
    tests.map((t) => [t.job, t.take, t.passed]),
  ]);
  patch(S.listEl, sig, () => listView(jobs, tests, selKey));
}

function listView(jobs, tests, selKey) {
  const addJob = h("div", { class: "row" }, button("Add a job", {
    small: true,
    onClick: () => openJobAdd(S.ctx, S.sel && S.sel.kind === "job" ? S.sel.job.scene : null, (jid) => S && S.ctx.navigate(takesHash(S.project, jid))),
  }));
  if (!jobs.length && !tests.length) return h("div", {}, addJob, h("p", { class: "muted small" }, "No jobs yet."));
  return h("div", {}, addJob, listBody(jobs, tests, selKey));
}

function listBody(jobs, tests, selKey) {
  const scenes = [];
  const byId = new Map();
  for (const j of jobs) {
    let s = byId.get(j.scene);
    if (!s) {
      s = { id: j.scene, name: j.scene_name || j.scene, ladder: [], history: [] };
      byId.set(j.scene, s);
      scenes.push(s);
    }
    (j.on_ladder ? s.ladder : s.history).push(j);
  }
  return h("div", {},
    scenes.map((s) =>
      h("div", { class: "rev-scene" },
        h("div", { class: "rev-scene-name" }, s.name),
        s.ladder.map((j) => jobRow(j, selKey)),
        s.history.length ? historyFold(s, selKey) : null)),
    tests.length
      ? h("div", { class: "rev-scene" },
          h("div", { class: "rev-scene-name" }, "Tests"),
          tests.map((t) => testRow(t, selKey)))
      : null);
}

function historyFold(scene, selKey) {
  const d = h("details", { class: "rev-fold", open: S.openHist.has(scene.id) },
    h("summary", {}, `history (${scene.history.length})`),
    scene.history.map((j) => jobRow(j, selKey)));
  d.addEventListener("toggle", () => {
    if (d.open) S.openHist.add(scene.id);
    else S.openHist.delete(scene.id);
  });
  return d;
}

function jobRow(j, selKey) {
  const active = selKey === `job:${j.id}`;
  const hash = takesHash(S.project, j.id);
  const waiting = j.takes.some((t) => verdictClass(t.verdict) === "pending");
  return h("a", {
    class: `rev-job${active ? " active" : ""}`,
    href: hash,
    attrs: active ? { "aria-current": "true" } : {},
    on: { click: (e) => { e.preventDefault(); S.ctx.navigate(hash); } },
  },
    h("span", { class: "rev-job-id mono truncate", title: j.id }, j.id),
    h("span", { class: "rev-job-meta" },
      j.duration_s ? h("span", {}, `${j.duration_s} s`) : null,
      h("span", {}, j.takes.length === 1 ? "1 take" : `${j.takes.length} takes`),
      h("span", { class: "rev-dots" }, j.takes.map((t) => h("span", { class: `dot ${verdictClass(t.verdict)}`, title: `take ${t.n}: ${verdictWords(t.verdict)}` }))),
      j.takes.length ? h("span", {}, fmt.money(j.spend && j.spend.usd)) : null,
      waiting ? h("span", { class: "rev-wait", title: "a take is waiting on you" }, "waiting on you") : null),
    j.history ? h("span", { class: "rev-job-why" }, j.history) : null);
}

function testRow(t, selKey) {
  const key = `test:${t.job}:${t.take}`;
  const hash = takesHash(S.project, `test:${t.job}`, t.take);
  return h("a", {
    class: `rev-job${selKey === key ? " active" : ""}`,
    href: hash,
    attrs: selKey === key ? { "aria-current": "true" } : {},
    on: { click: (e) => { e.preventDefault(); S.ctx.navigate(hash); } },
  },
    h("span", { class: "rev-job-id mono truncate", title: t.job }, t.job),
    h("span", { class: "rev-job-meta" },
      h("span", {}, `take ${t.take}`),
      t.passed ? pill("passed", "passed") : null,
      t.date ? h("span", {}, fmt.date(t.date)) : null));
}

// ----------------------------------------------------------------------------- right: what is selected
function renderDetail() {
  const { sel } = S;
  if (sel.kind === "none") {
    resetPane();
    patch(S.detail, "none", () => emptyState("No jobs yet. A job appears here once a guide clip is cut and registered."));
    return;
  }
  if (sel.kind === "test") {
    resetPane();
    patch(S.detail, `test:${JSON.stringify(sel.log)}`, () => testView(sel.log));
    return;
  }
  const { job, take } = sel;
  const kind = runKind(job);
  if (S.jobKey !== job.id || S.pane.kind !== kind) buildJobPane(job, kind);
  const P = S.pane;
  const rev = S.ctx.data ? S.ctx.data.rev : null;
  if (rev !== P.pkgRev) {
    P.pkgRev = rev;
    P.pkg.reload();
    if (S.tk) S.tk.facts = null; // the ledger moved: what the take would send is read again
  }
  patch(P.facts, JSON.stringify([job.id, job.scene_name, job.on_ladder, job.history, job.shots, job.route, job.duration_s, job.prompt, job.guide && [job.guide.name, job.guide.exists]]), () => factsView(job));
  if (P.cap) patch(P.cap, JSON.stringify([job.cap, job.spend]), () => capView(job));
  patch(P.count, JSON.stringify([job.takes.length, S.data.caps]), () => countView(job));
  patch(P.strip, JSON.stringify([job.takes.map((t) => [t.n, t.verdict]), take && take.n]), () => stripView(job, take));
  renderReview(job, take);
  renderTake();
}

function resetPane() {
  destroyPlayer();
  clearTimeout(S.priceTimer);
  clearTake();
  if (S.pane && S.pane.local) S.pane.local.stop();
  S.jobKey = null;
  S.pane = null;
  S.reviewKey = null;
  S.rev = null;
}

function testView(log) {
  return h("div", { class: "rev-test" },
    h("h2", { class: "rev-job-title" }, log.job),
    h("p", { class: "muted" }, `Take ${log.take} from the take log. It is not a job in the ledger, so it has no video here and no verdict to give.`),
    h("div", { class: "two-col" },
      section("What was logged", {}, loggedView(log)),
      section("Recorded call", {}, recordedView(log))));
}

// ----------------------------------------------------------------------------- the job header
/** The job pane. `kind` (runKind) says which run the header carries: the local render, the paid take, or neither. */
function buildJobPane(job, kind) {
  resetPane();
  S.jobKey = job.id;
  delete S.detail.dataset.sig;
  const P = {
    kind,
    facts: h("div", {}),
    count: h("div", {}),
    strip: h("div", {}),
    review: h("div", {}),
  };
  P.pkg = packagePanel(S.ctx, job.id);
  P.pkgRev = S.ctx.data ? S.ctx.data.rev : null;
  S.pane = P;

  const run = [];
  if (kind === "none") {
    run.push(h("div", { class: "banner amber row wrap" },
      h("span", {}, "This job has no target yet. Choose one: h3 renders on this PC, any other target is a paid take."),
      h("span", { class: "spacer" }),
      button("Edit the job", { small: true, onClick: () => openJobForm(S.ctx, job.id) })));
  }
  if (kind === "local") {
    P.local = runPanel(S.ctx, { kind: "local", item: job.id, label: `job ${job.id}` });
    run.push(h("div", { class: "rev-new" }, h("h3", { class: "rev-new-title" }, "Local render"), P.local.el));
  } else if (kind === "paid") {
    run.push(...paidSection(job, P));
  }

  add(clear(S.detail),
    h("div", { class: "rev-head" }, P.facts, P.count, run),
    section("Package", {}, P.pkg.el),
    section("Takes", {}, P.strip),
    section("Review", {}, P.review));
  if (P.price) P.price();
}

/** The paid take's header parts: spend and cap, the price of the next take, the check, and A new take. */
function paidSection(job, P) {
  P.cap = h("div", {});
  P.checkOut = h("div", { class: "rev-check-out" });
  P.priceOut = h("div", { class: "rev-price-out muted" });
  S.tk = createTake(job.id);
  const jobId = job.id;
  const seconds = h("input", { class: "input", type: "number", min: "0", step: "any", value: job.duration_s ? String(job.duration_s) : "", attrs: { "aria-label": "Seconds" } });
  const res = h("select", { class: "select", attrs: { "aria-label": "Resolution" } }, RESOLUTIONS.map((r) => h("option", { value: r }, r)));
  const guideSecs = h("input", { class: "input", type: "number", min: "0", step: "any", value: String(job.guide ? job.duration_s || 0 : 0), attrs: { "aria-label": "Guide seconds" } });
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
  for (const c of [seconds, guideSecs]) c.addEventListener("input", schedulePrice);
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
        if (S !== mine || S.pane !== P) return;
        add(clear(P.checkOut), checkLines(r.lines || []));
      } catch (e) {
        if (S === mine && S.pane === P) add(clear(P.checkOut), h("div", { class: "rev-line red" }, errorText(e)));
      } finally {
        checkBtn.disabled = false;
      }
    },
  });

  P.price = runPrice;
  return [
    h("div", { class: "two-col rev-cost" },
      h("div", { class: "col" }, h("h3", { class: "rev-sub" }, "Spend and cap"), P.cap),
      h("div", { class: "col" },
        h("h3", { class: "rev-sub" }, "Price of the next take"),
        h("div", { class: "rev-price-in" },
          field("Seconds", seconds),
          field("Resolution", res),
          field("Guide seconds", guideSecs)),
        P.priceOut)),
    h("div", { class: "row wrap" }, checkBtn),
    P.checkOut,
    S.tk.root,
  ];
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

function factsView(job) {
  const prompt = job.prompt;
  return h("div", { class: "rev-facts" },
    h("div", { class: "row wrap" },
      h("h2", { class: "rev-job-title" }, job.id),
      job.on_ladder ? null : pill("history", "history"),
      job.scene_name ? h("span", { class: "muted" }, job.scene_name) : null,
      h("span", { class: "spacer" }),
      button("Edit the job", { small: true, onClick: () => openJobForm(S.ctx, job.id) }),
      button("Add a flag", { small: true, onClick: () => openFlagAdd(S.ctx, `job:${job.id}`) }),
      discussButton(S.ctx, `job:${job.id}`, `the job ${job.id}`)),
    job.history ? h("p", { class: "muted small" }, job.history) : null,
    h("dl", { class: "kv" },
      h("dt", {}, "Shots"), h("dd", {}, job.shots && job.shots.length ? job.shots.join(", ") : "none"),
      h("dt", {}, "Route"), h("dd", {}, job.route ? String(job.route) : "not set"),
      h("dt", {}, "Duration"), h("dd", {}, job.duration_s ? `${job.duration_s} s` : "not set"),
      h("dt", {}, "Prompt"),
      h("dd", {},
        prompt
          ? h("span", { class: "row wrap" },
              h("span", {}, `version ${String(prompt.v).replace(/^v/i, "")}`),
              pill(verdictClass(prompt.verdict), verdictWords(prompt.verdict)),
              prompt.file ? button("Read the prompt", { kind: "small", onClick: () => openFile(prompt.file, S.project) }) : null,
              newPromptButton(job, "Write a new version"))
          : h("span", { class: "row wrap" }, "none yet", newPromptButton(job, "Write the prompt"))),
      h("dt", {}, "Guide"),
      h("dd", {}, job.guide ? [job.guide.name, job.guide.exists ? null : " (not on disk)"] : "none")));
}

/** A new version of the job's prompt by form (text.new), starting from the current one. */
function newPromptButton(job, label) {
  const p = job.prompt;
  return button(label, { kind: "small", onClick: () => openTextForm(S.ctx, job.id, "prompt", { textUrl: p && p.file ? p.file.text_url : null, version: p ? `prompt ${p.v}` : null }) });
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

function countView(job) {
  const n = job.takes.length;
  const caps = (S.data && S.data.caps) || {};
  if (caps.takes && n >= caps.takes) return h("div", { class: "rev-line red" }, `${n} takes: stop and work with the takes in hand`);
  if (caps.note_at && n >= caps.note_at) return h("div", { class: "rev-line amber" }, `${n} takes on this job; the method's note is at ${caps.note_at}`);
  return h("div", { class: "rev-line muted" }, caps.takes ? `${n} of ${caps.takes} takes` : n === 1 ? "1 take" : `${n} takes`);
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
    const yes = await confirmDialog({
      title: "Set the cap",
      text: `Set the cap for ${job.id} to ${fmt.money(usd)}?`,
      confirmLabel: "Set cap",
    });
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

function stripView(job, take) {
  if (!job.takes.length) return emptyState("No takes on this job yet.");
  return h("div", { class: "rev-strip" }, job.takes.map((t) => {
    const active = take && t.n === take.n;
    const hash = takesHash(S.project, job.id, t.n);
    return h("button", {
      class: `rev-chip${active ? " active" : ""}`,
      type: "button",
      title: `take ${t.n}: ${verdictWords(t.verdict)}${t.date ? `, ${fmt.date(t.date)}` : ""}`,
      attrs: { "aria-pressed": active ? "true" : "false" },
      on: { click: () => S.ctx.navigate(hash) },
    }, h("span", { class: `dot ${verdictClass(t.verdict)}` }), `take ${t.n}`);
  }));
}

// ----------------------------------------------------------------------------- the review
function renderReview(job, take) {
  const P = S.pane;
  if (!take) {
    const key = `none:${job.id}`;
    if (S.reviewKey !== key) {
      destroyPlayer();
      S.reviewKey = key;
      S.rev = null;
      add(clear(P.review), emptyState("No takes on this job yet."));
    }
    return;
  }
  const key = [job.id, take.n, take.file && take.file.url, job.guide && job.guide.url, S.fps, take.failed ? `failed:${take.error}` : ""].join("|");
  if (S.reviewKey !== key) {
    S.reviewKey = key;
    buildReview(job, take);
  }
  const R = S.rev;
  patch(R.head, JSON.stringify([take.n, take.verdict, take.usd, take.date, take.request_id, take.file && [take.file.name, take.file.bytes, take.file.exists]]), () => takeHeadView(job, take));
  patch(R.logged, JSON.stringify(take.log), () => loggedView(take.log));
  patch(R.recorded, JSON.stringify(take.log && [take.log.win, take.log.fail, take.log.verdict, take.log.judged, take.log.passed]), () => recordedView(take.log));
  patch(R.notes, JSON.stringify(take.notes || []), () => notesView(take));
}

function buildReview(job, take) {
  destroyPlayer();
  const P = S.pane;
  const jobId = job.id;
  const n = take.n;

  const claudeFound = !!(S.ctx.health && S.ctx.health.claude && S.ctx.health.claude.found);
  const R = {
    head: h("div", {}),
    logged: h("div", {}),
    recorded: h("div", {}),
    notes: h("div", {}),
    win: h("textarea", { class: "textarea", rows: 3, attrs: { "aria-label": "WIN: what worked in this take" } }),
    fail: h("textarea", { class: "textarea", rows: 3, attrs: { "aria-label": "FAIL: what did not work in this take" } }),
    noteBtn: null,
    saveBtn: null,
  };
  S.rev = R;

  let playerNode;
  if (take.failed) {
    // a failed request: the desk's one sentence, nothing of the provider's reply
    playerNode = h("div", { class: "rev-novideo" }, h("p", { class: "red" }, take.error || "This take failed."));
  } else if (playableVideo(take.file)) {
    const guide = playableVideo(job.guide) ? job.guide : null;
    S.player = buildPlayer({
      takeUrl: take.file.url,
      guideUrl: guide ? guide.url : null,
      fps: S.fps,
      onTick: (t) => {
        const label = `Note at ${fmt.tc(t)}`;
        if (R.noteBtn && R.noteBtn.textContent !== label) R.noteBtn.textContent = label;
      },
    });
    playerNode = h("div", {},
      S.player.el,
      job.guide && !guide ? h("p", { class: "muted small" }, "The guide clip is not on disk, so the take plays alone.") : null);
  } else {
    playerNode = h("div", { class: "rev-novideo" },
      h("p", {}, `Take ${n} has no video on disk. A request that failed leaves only a record in the take log.`),
      take.file && take.file.name ? h("p", { class: "faint small" }, `${take.file.name}${take.file.exists ? "" : " (not found)"}`) : null);
  }

  R.noteBtn = button(S.player ? `Note at ${fmt.tc(0)}` : "Add a note", { onClick: () => addNote(job, take) });
  R.saveBtn = button("Save to the take log", { kind: "primary", onClick: () => saveCall(job, take) });

  add(clear(P.review),
    R.head,
    reportsBlock(S.ctx, takeThread(jobId, n)).el,
    take.file && take.file.exists ? h("div", { class: "row wrap" }, reviewButton(S.ctx, takeThread(jobId, n), `take ${n} of ${jobId}`)) : null,
    playerNode,
    h("div", { class: "two-col rev-under" },
      h("div", { class: "col" }, h("div", { class: "rev-sub" }, "What was logged"), R.logged),
      h("div", { class: "col" },
        h("div", { class: "rev-sub" }, "Your call"),
        R.recorded,
        field("WIN", R.win),
        field("FAIL", R.fail),
        h("div", { class: "row wrap" }, R.saveBtn, R.noteBtn),
        h("div", { class: "rev-sub" }, "Notes on this take"),
        R.notes,
        h("div", { class: "row wrap rev-verdict" },
          button("Approve", { kind: "approve", onClick: () => approve(job, take) }),
          button("Reject", { kind: "reject", onClick: () => reject(job, take) })))),
    h("div", { class: "row wrap rev-ask" },
      button("Ask Claude what this take shows", { disabled: !claudeFound, title: claudeFound ? undefined : CLAUDE_MISSING, onClick: () => S.ctx.discuss(takeThread(jobId, n), takeLabel(jobId, n), { mode: "review", text: `Report what take ${n} of ${jobId} shows against its prompt: facts only, with timestamps, no judgment.` }) }),
      button("Ask Claude for notes on the next take", { disabled: !claudeFound, title: claudeFound ? undefined : CLAUDE_MISSING, onClick: () => S.ctx.discuss(takeThread(jobId, n), takeLabel(jobId, n), { mode: "do", text: `Write the notes for the next take of ${jobId} from my WIN and FAIL on take ${n}: one or two fixes, the one variable to change.` }) })));
}

const takeThread = (jobId, n) => `take:${jobId}/${n}`;
const takeLabel = (jobId, n) => `take ${n} of ${jobId}`;

function takeHeadView(job, take) {
  const f = take.file;
  return h("div", { class: "row wrap rev-takehead" },
    h("h3", { class: "rev-take-title" }, `Take ${take.n}`),
    pill(verdictClass(take.verdict), verdictWords(take.verdict)),
    take.date ? h("span", { class: "muted" }, fmt.date(take.date)) : null,
    h("span", { class: "muted" }, fmt.money(take.usd)),
    f && f.name ? h("span", { class: "faint small truncate", title: f.path || "" }, `${f.name}${f.bytes ? `, ${fmt.bytes(f.bytes)}` : ""}`) : null,
    take.request_id ? h("span", { class: "faint small mono truncate", title: "request id" }, take.request_id) : null,
    h("span", { class: "spacer" }),
    discussButton(S.ctx, takeThread(job.id, take.n), takeLabel(job.id, take.n)));
}

function loggedView(log) {
  if (!log || log.logged === false) return h("p", { class: "muted" }, "not logged");
  const dl = h("dl", { class: "kv" });
  const row = (label, value) => {
    if (value === null || value === undefined || value === "" || (Array.isArray(value) && !value.length)) return;
    add(dl, h("dt", {}, label), h("dd", {}, value));
  };
  const list = (v) => (Array.isArray(v) ? bullets(v) : v === null || v === undefined ? null : String(v));
  row("What changed", list(log.changed));
  row("Facts", Array.isArray(log.facts) ? bullets(log.facts) : null);
  row("Flagged wording", Array.isArray(log.flags) ? bullets(log.flags) : null);
  row("Price", typeof log.usd === "number" ? fmt.money(log.usd) : typeof log.usd_est === "number" ? `${fmt.money(log.usd_est)} (estimate)` : "not priced");
  row("Stamp", [
    log.model,
    log.route,
    log.res,
    log.seconds !== null && log.seconds !== undefined && log.seconds !== "" ? `${log.seconds} s` : null,
    log.guide !== null && log.guide !== undefined && log.guide !== "" ? `guide ${log.guide} s` : null,
    log.date ? fmt.date(log.date) : null,
  ].filter(Boolean).join(" · "));
  row("Files", Array.isArray(log.assets) ? bullets(log.assets) : null);
  return dl.childElementCount ? dl : h("p", { class: "muted" }, "Logged with no details.");
}

function recordedView(log) {
  const has = log && (log.win || log.fail || log.verdict || log.passed);
  if (!has) return h("p", { class: "muted small" }, "Nothing recorded yet for this take.");
  const dl = h("dl", { class: "kv" });
  if (log.win) add(dl, h("dt", {}, "WIN"), h("dd", { class: "rev-text" }, log.win));
  if (log.fail) add(dl, h("dt", {}, "FAIL"), h("dd", { class: "rev-text" }, log.fail));
  if (log.verdict) add(dl, h("dt", {}, "Verdict"), h("dd", { class: "rev-text" }, log.verdict));
  if (log.passed) add(dl, h("dt", {}, "Test"), h("dd", {}, pill("passed", "marked passed")));
  if (log.judged) add(dl, h("dt", {}, "Recorded"), h("dd", {}, fmt.date(log.judged)));
  return h("div", { class: "rev-recorded" }, h("div", { class: "faint small" }, "Already in the take log"), dl);
}

function notesView(take) {
  const notes = take.notes || [];
  if (!notes.length) return h("p", { class: "muted small" }, "No notes on this take yet.");
  return h("div", { class: "col rev-notes" }, notes.map((note) =>
    h("div", { class: "rev-note" },
      h("div", { class: "row wrap small" },
        typeof note.t === "number"
          ? button(fmt.tc(note.t), { kind: "small", title: "Go to this time", onClick: () => S.player && S.player.seek(note.t) })
          : null,
        note.by ? h("span", { class: "muted" }, note.by) : null,
        note.date ? h("span", { class: "faint" }, fmt.date(note.date)) : null),
      h("div", { class: "rev-text" }, note.text))));
}

// ----------------------------------------------------------------------------- the director's writes
async function saveCall(job, take) {
  const project = S.project;
  const R = S.rev;
  const winBox = R.win;
  const failBox = R.fail;
  const win = winBox.value.trim();
  const fail = failBox.value.trim();
  if (!win && !fail) return toast("Both boxes are empty, so nothing was saved.");
  const body = { job: job.id, take: take.n };
  if (win) body.win = win;
  if (fail) body.fail = fail;
  R.saveBtn.disabled = true;
  const ok = await attempt(() => api.takeJudge(project, body), "Saved to the take log.");
  R.saveBtn.disabled = false;
  if (!ok) return;
  if (win && winBox.value.trim() === win) winBox.value = "";
  if (fail && failBox.value.trim() === fail) failBox.value = "";
  await afterWrite(project);
}

async function addNote(job, take) {
  const project = S.project;
  const jobId = job.id;
  const n = take.n;
  const player = S.player;
  let t = null;
  if (player) {
    player.pause();
    t = Math.round(player.time() * 100) / 100;
  }
  const text = await promptDialog({
    title: `Note on take ${take.n}`,
    text: t !== null ? `At ${fmt.tc(t)} in the take.` : "",
    label: "Note",
    multiline: true,
    required: true,
    confirmLabel: "Add note",
    act: (value) => api.takeNote(project, t !== null ? { job: jobId, take: n, text: value, t } : { job: jobId, take: n, text: value }),
  });
  if (typeof text !== "string") return;
  toast("Note added.", "ok");
  await afterWrite(project);
}

async function approve(job, take) {
  const project = S.project;
  const jobId = job.id;
  const n = take.n;
  const yes = await confirmDialog({
    title: `Approve take ${take.n}`,
    text: `Approve take ${take.n} of ${job.id}? The ledger keeps the verdict.`,
    confirmLabel: "Approve",
    kind: "approve",
  });
  if (yes !== true) return;
  const ok = await attempt(() => api.takeVerdict(project, { job: jobId, take: n, verdict: "approve" }), `Take ${n} approved.`);
  if (ok) await afterWrite(project);
}

async function reject(job, take) {
  const project = S.project;
  const jobId = job.id;
  const n = take.n;
  let note = "";
  let refused = "";
  for (;;) {
    // a refusal brings the dialog back with the note as typed and the refusal's sentence
    note = await promptDialog({
      title: `Reject take ${take.n}`,
      text: refused || "The note is kept with the verdict.",
      label: "Why is take " + take.n + " rejected?",
      multiline: true,
      required: true,
      confirmLabel: "Next",
      kind: "reject",
      initial: note,
    });
    if (typeof note !== "string") return;
    const yes = await confirmDialog({
      title: `Reject take ${take.n}`,
      text: `Reject take ${take.n} of ${job.id}? The ledger keeps the verdict and your note.`,
      confirmLabel: "Reject",
      kind: "reject",
    });
    if (yes !== true) return;
    try {
      await api.takeVerdict(project, { job: jobId, take: n, verdict: "reject", note });
      break;
    } catch (e) {
      refused = refusalWords(e);
    }
  }
  toast(`Take ${n} rejected.`, "ok");
  await afterWrite(project);
}

/** A refusal as one sentence and its further lines, for a dialog's text. */
function refusalWords(e) {
  return [errorText(e), ...(e && Array.isArray(e.lines) ? e.lines.map(String) : [])].join(" ");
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
  if (justDone) finishRun(justDone);
}

function schedulePoll() {
  const mine = S;
  if (!mine) return;
  clearTimeout(mine.runTimer);
  const st = mine.runStatus;
  const going = !!st && (!!st.busy || (!!st.run && st.run.state === "running"));
  if (going) mine.runTimer = setTimeout(loadRun, RUN_POLL_MS);
}

/** The run finished while this page watched: reload the takes and show the new one. */
async function finishRun(run) {
  const mine = S;
  if (!mine) return;
  try {
    await afterWrite(mine.project);
    if (S !== mine || run.take === null || run.take === undefined) return;
    if (!S.sel || S.sel.kind !== "job" || S.sel.job.id !== run.job) return;
    if (overlayOpen()) {
      // Navigating closes every open dialog, and the director may be typing in one: show the take only on request.
      mine.pendingShow = { job: run.job, take: run.take };
      renderTake();
      return;
    }
    mine.ctx.navigate(takesHash(mine.project, run.job, run.take));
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
  tk.root.hidden = !job.on_ladder;
  if (!job.on_ladder) {
    clearInterval(tk.clockId);
    tk.clockId = 0;
    return;
  }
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
    ? JSON.stringify([run && [run.id, run.state, run.take, run.usd, run.exit, run.log_refused, run.resume_id, (run.lines || []).length], mine.dismissed.has(run && run.id), mine.pendingShow, unfinished, tk.note, mine.resuming, rs.elsewhere])
    : "off";
  patch(tk.results, resultsSig, () => (showResults ? resultsView(run, unfinished, rs) : null));

  const showForm = phase === "idle" || phase === "preparing" || phase === "ready";
  tk.form.hidden = !showForm;
  tk.changedField.hidden = !(tk.quote ? !tk.quote.first_take : job.takes.length > 0);

  const factsSig = tk.facts && (tk.facts.loading ? "l" : tk.facts.error ? "e" : JSON.stringify(tk.facts.data));
  patch(tk.factsBox, phase === "idle" ? `idle:${factsSig || "-"}` : "off", () => (phase === "idle" ? sendFactsView(job) : null));
  const belowSig = JSON.stringify([phase, tk.quote && tk.quote.id, tk.refused, rs.elsewhere, rs.other, factsSig]);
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
    const wait = S.pendingShow && S.pendingShow.job === tk.jobId && S.pendingShow.take === shown.take ? S.pendingShow : null;
    parts.push(h("div", { class: "rev-result" },
      h("div", { class: "row wrap" },
        h("span", { class: "rev-result-title" }, typeof shown.usd === "number" ? `Take ${shown.take} is in: ${money(shown.usd)}` : `Take ${shown.take} is in`),
        wait ? button(`Show take ${shown.take}`, { small: true, onClick: () => showPending() }) : null,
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
      shown.resume_id ? fetchButton(tk.jobId, shown.resume_id, rs) : null));
  }
  const failedId = shown && shown.state === "failed" ? shown.resume_id : null;
  const rest = unfinished.filter((u) => u.request_id !== failedId);
  if (rest.length) {
    parts.push(h("div", { class: "rev-unfinished" },
      h("div", { class: "rev-sub" }, "Paid for, not yet in the ledger"),
      rest.map((u) => h("div", { class: "row wrap rev-unf-row" },
        h("span", {}, u.take !== null && u.take !== undefined ? `Take ${u.take}` : "A take"),
        h("span", { class: "faint small" }, u.on_disk ? "the file is here" : "sent, not fetched"),
        h("span", { class: "faint small mono truncate", title: "request id" }, u.request_id),
        h("span", { class: "spacer" }),
        fetchButton(tk.jobId, u.request_id, rs, u.on_disk === true)))));
  }
  return parts.length ? h("div", { class: "col" }, parts) : null;
}

function showPending() {
  const mine = S;
  const p = mine && mine.pendingShow;
  if (!p) return;
  mine.pendingShow = null;
  mine.ctx.navigate(takesHash(mine.project, p.job, p.take));
}

function dismissRun(id) {
  if (!S) return;
  S.dismissed.add(id);
  S.pendingShow = null;
  renderTake();
}

function fetchButton(jobId, requestId, rs, onDisk = false) {
  const busy = rs.elsewhere || S.resuming !== null;
  return button(onDisk ? REGISTER_LABEL : FETCH_LABEL, {
    small: true,
    disabled: busy,
    title: busy ? "Wait for the run that is going." : undefined,
    onClick: (e) => fetchResult(jobId, requestId, e.currentTarget),
  });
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

/** The provider a route sends to: the project's platform, else the route's first word ("fal-seedance" -> fal). */
function providerOf(route) {
  const d = S.ctx.data;
  return (d && d.route && d.route.platform) || String(route || "the provider").split("-")[0];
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
    h("p", { class: "small muted" }, "This uploads the files and asks the provider for the price. No charge is made by it."),
    elsewhereLine,
    h("div", { class: "row wrap" }, button(`Upload ${n} ${n === 1 ? "file" : "files"} to ${providerOf(f.route)} and get the price`, { disabled: rs.elsewhere, onClick: () => doPrepare() })));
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
    add(box, h("div", { class: "rev-line red" }, errorText(tk.facts.error)),
      h("div", { class: "row wrap" }, button("Read again", { small: true, onClick: () => { tk.facts = null; renderTake(); } })));
    return box;
  }
  const f = tk.facts.data;
  const n = f.upload_count || 0;
  const ups = Array.isArray(f.uploads) ? f.uploads : [];
  add(box, quoteFacts([
    ["Prompt", promptWords(f.sends && f.sends.prompt)],
    ["Route", f.route || "not set"],
    ["Files the check uploads", ups.length
      ? [listOr(ups.map((u) => `${u.kind} ${u.path}${u.bytes !== null && u.bytes !== undefined ? `, ${fmt.bytes(u.bytes)}` : ""}${u.exists ? "" : " (not on disk)"}`), ""),
          h("div", { class: "small muted" }, `${n} ${n === 1 ? "file" : "files"}, ${fmt.bytes(f.upload_bytes || 0)} in all`)]
      : h("span", { class: "faint" }, "none")],
    ...sendsRows(f.sends, { notices: f.notices }).filter((r) => r && r[0] !== "Prompt"),
  ]));
  return box;
}

/** What fixes a failed gate: approve the new prompt version, or write the package again. */
function gateFixes(job, sends) {
  const out = [];
  const p = sends && sends.prompt;
  if (p && !p.approved && p.matches_registered !== false) {
    // the new version waits for the director: read it, approve it here (the verdict and an optional note)
    if (job.prompt && job.prompt.file) out.push(button(`Read prompt ${p.v}`, { small: true, onClick: () => openFile(job.prompt.file, S.project) }));
    out.push(button(`Approve prompt ${p.v}`, {
      kind: "approve", small: true,
      onClick: async () => {
        const body = { scope: job.id, kind: "prompt", v: p.v, verdict: "approve" };
        const ans = await askVerdict("approve", `prompt ${p.v} of ${job.id}`, (note) => api.review(S.project, note ? { ...body, note } : body));
        if (!ans) return;
        toast(`Prompt ${p.v} approved.`, "ok");
        if (S.tk) { S.tk.refused = null; S.tk.facts = null; }
        await afterWrite(S.project);
      },
    }));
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
  const ups = Array.isArray(q.uploads) ? q.uploads : [];
  const files = Number.isFinite(Number(q.files)) ? Number(q.files) : ups.length;
  const bytes = Number.isFinite(Number(q.bytes)) ? Number(q.bytes) : ups.reduce((n, u) => n + (Number(u.bytes) || 0), 0);
  const prompt = q.prompt ? `prompt ${q.prompt.v}, ${q.prompt.approved ? "approved" : "not the approved version"}` : "no prompt";
  return h("div", { class: "col rev-ready" },
    quoteFacts([
      ["What will run", `take ${q.take} of job ${q.job}, ${prompt}`],
      ["On", `${q.route || "the paid route"}: ${files} ${files === 1 ? "file" : "files"}, ${fmt.bytes(bytes)} uploaded`],
      ["Cost", [h("b", {}, money(q.usd)), ` for ${q.seconds} s at ${q.res}${source ? `, ${source}` : ""}; this price holds for `, tk.countEl]],
      ["What it writes", `take ${q.take}'s video and its ledger entry, waiting for your read`],
      ["Problems", h("span", { class: "muted" }, "none found")],
      ...sendsRows(q.sends, { notices: q.notices }).filter((r) => r && r[0] !== "Prompt"),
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
      text: `This starts take ${q.take} of ${q.job} on ${job && job.route ? job.route : "its route"}. It is charged when it is sent and cannot be undone.`,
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

// ----------------------------------------------------------------------------- keys
function overlayOpen() {
  const o = document.getElementById("overlays");
  return !!o && o.childElementCount > 0;
}

/** True when the key belongs to the player: not typing, nothing open on top, and a player on screen. */
function playerKey(e) {
  if (!S || !S.player) return false;
  if (e.ctrlKey || e.metaKey || e.altKey) return false;
  if (isTyping(e) || overlayOpen()) return false;
  return true;
}

function onKeyDown(e) {
  if (!playerKey(e)) return;
  const p = S.player;
  switch (e.key) {
    case " ":
      // a focused button outside the player keeps its own space key
      if (e.target instanceof HTMLButtonElement && !p.el.contains(e.target)) return;
      if (!e.repeat) p.toggle();
      break;
    case "ArrowLeft":
      p.step(-1);
      break;
    case "ArrowRight":
      p.step(1);
      break;
    case ",":
      p.speedStep(-1);
      break;
    case ".":
      p.speedStep(1);
      break;
    default:
      return;
  }
  e.preventDefault();
}

/** A focused player button would click on the space key's release; the key already played or paused. */
function onKeyUp(e) {
  if (e.key !== " " || !playerKey(e)) return;
  if (e.target instanceof HTMLButtonElement && S.player.el.contains(e.target)) e.preventDefault();
}

// ----------------------------------------------------------------------------- the synced player
function destroyPlayer() {
  if (S && S.player) {
    S.player.destroy();
    S.player = null;
  }
}

/**
 * The take is the master clock; the guide follows. One scrub bar over the take's duration.
 * onTick(seconds) is called as the position moves.
 */
function buildPlayer({ takeUrl, guideUrl, fps, onTick }) {
  const take = h("video", { class: "rev-video", src: takeUrl, preload: "auto", playsInline: true });
  const guide = guideUrl ? h("video", { class: "rev-video", src: guideUrl, preload: "auto", playsInline: true, muted: true }) : null;
  let sound = "take";
  let rate = 1;
  let dragging = false;
  let raf = 0;
  let destroyed = false;

  const status = h("div", { class: "rev-vstatus red small" });
  const takeCap = h("div", { class: "rev-vcap" }, "The take");
  const guideCap = guide ? h("div", { class: "rev-vcap" }, "The guide") : null;

  const duration = () => (Number.isFinite(take.duration) ? take.duration : 0);

  // ---- controls
  const playBtn = button("Play", { kind: "primary small", onClick: () => toggle() });
  const backBtn = button("Frame back", { small: true, onClick: () => step(-1) });
  const fwdBtn = button("Frame forward", { small: true, onClick: () => step(1) });
  const range = h("input", { class: "rev-scrub", type: "range", min: 0, max: 0, step: "any", value: 0, attrs: { "aria-label": "Position in the take" } });
  const timeEl = h("span", { class: "rev-time mono" }, `${fmt.tc(0)} / ${fmt.tc(0)}`);
  const speedBtns = SPEEDS.map((r) => button(`${r}x`, { small: true, onClick: () => setRate(r) }));
  const loopBtn = button("Loop: off", { small: true, onClick: () => setLoop(!take.loop) });
  const soundOptions = guide ? [["take", "The take"], ["guide", "The guide"], ["none", "None"]] : [["take", "The take"], ["none", "None"]];
  const soundBtns = soundOptions.map(([id, label]) => button(label, { small: true, onClick: () => setSound(id) }));

  const reflect = () => {
    SPEEDS.forEach((r, i) => speedBtns[i].setAttribute("aria-pressed", String(r === rate)));
    soundOptions.forEach(([id], i) => soundBtns[i].setAttribute("aria-pressed", String(id === sound)));
    loopBtn.setAttribute("aria-pressed", String(take.loop));
    loopBtn.textContent = take.loop ? "Loop: on" : "Loop: off";
    playBtn.textContent = take.paused ? "Play" : "Pause";
  };

  // ---- sync
  function syncGuide(force) {
    if (!guide) return;
    const t = take.currentTime;
    const gd = Number.isFinite(guide.duration) ? guide.duration : null;
    if (gd !== null && t >= gd) {
      // the guide is shorter than the take: it stops at its own end
      if (!guide.paused) guide.pause();
      if (Math.abs(guide.currentTime - gd) > 0.05) guide.currentTime = gd;
      return;
    }
    if (guide.playbackRate !== take.playbackRate) guide.playbackRate = take.playbackRate;
    if (force || Math.abs(guide.currentTime - t) > DRIFT_S) guide.currentTime = t;
    if (take.paused) {
      if (!guide.paused) guide.pause();
    } else if (guide.paused) {
      guide.play().catch(() => {});
    }
  }

  function tick() {
    const d = duration();
    if (range.max !== String(d)) range.max = String(d);
    if (!dragging) range.value = String(take.currentTime);
    const text = `${fmt.tc(take.currentTime)} / ${fmt.tc(d)}`;
    if (timeEl.textContent !== text) timeEl.textContent = text;
    if (onTick) onTick(take.currentTime);
  }

  const frame = () => {
    raf = 0;
    tick();
    if (!take.paused && !destroyed) raf = requestAnimationFrame(frame);
  };
  const kick = () => {
    if (!raf && !destroyed) raf = requestAnimationFrame(frame);
  };

  // ---- actions
  function toggle() {
    if (take.paused) {
      const p = take.play();
      if (p && p.catch) p.catch((e) => {
        if (e && e.name !== "AbortError") status.textContent = "The take would not play: this browser could not decode it.";
      });
    } else {
      take.pause();
    }
  }
  function step(dir) {
    take.pause();
    const d = duration();
    const next = take.currentTime + dir / fps;
    take.currentTime = Math.min(Math.max(0, next), d || next);
  }
  function setRate(r) {
    rate = r;
    take.playbackRate = r;
    reflect();
  }
  function speedStep(dir) {
    const i = Math.min(Math.max(0, SPEEDS.indexOf(rate) + dir), SPEEDS.length - 1);
    setRate(SPEEDS[i]);
  }
  function setLoop(on) {
    take.loop = on;
    reflect();
  }
  function setSound(id) {
    sound = id;
    take.muted = sound !== "take";
    if (guide) guide.muted = sound !== "guide";
    reflect();
  }
  function seek(t) {
    const d = duration();
    take.currentTime = Math.min(Math.max(0, Number(t) || 0), d || Number(t) || 0);
    tick();
  }

  // ---- events: the take drives the guide
  take.addEventListener("play", () => {
    syncGuide(true);
    reflect();
    kick();
  });
  take.addEventListener("pause", () => {
    syncGuide(true);
    reflect();
    tick();
  });
  take.addEventListener("ended", () => {
    if (guide && !guide.paused) guide.pause();
    reflect();
    tick();
  });
  take.addEventListener("seeked", () => {
    syncGuide(true);
    tick();
  });
  take.addEventListener("timeupdate", () => {
    syncGuide(false);
    if (!raf) tick();
  });
  take.addEventListener("ratechange", () => {
    syncGuide(true);
  });
  take.addEventListener("loadedmetadata", () => {
    const size = take.videoWidth ? `, ${take.videoWidth} by ${take.videoHeight}` : "";
    takeCap.textContent = `The take, ${fmt.tc(duration())}${size}`;
    tick();
  });
  take.addEventListener("durationchange", tick);
  // a clip that cannot be shown: the neutral placeholder takes its box, not a black frame
  const placeholder = (video, url) => {
    if (video.hidden) return;
    video.hidden = true;
    const name = String(url || "").split("?")[0].split("/").pop() || "";
    video.after(h("div", { class: "thumb placeholder rev-vmissing" }, missingText({ name }, true)));
  };
  take.addEventListener("error", () => {
    placeholder(take, takeUrl);
    status.textContent = "The take could not be loaded. The file may be missing or in a format this browser cannot play.";
  });
  if (guide) {
    guide.addEventListener("loadedmetadata", () => {
      const size = guide.videoWidth ? `, ${guide.videoWidth} by ${guide.videoHeight}` : "";
      guideCap.textContent = `The guide, ${fmt.tc(guide.duration)}${size}`;
      syncGuide(true);
    });
    guide.addEventListener("error", () => {
      placeholder(guide, guideUrl);
      guideCap.textContent = "The guide could not be loaded.";
    });
  }

  // ---- scrub bar
  range.addEventListener("pointerdown", () => { dragging = true; });
  range.addEventListener("input", () => {
    take.currentTime = Number(range.value);
    tick();
  });
  const release = () => {
    dragging = false;
    range.blur(); // so the space and arrow keys go back to the player
  };
  range.addEventListener("pointerup", release);
  range.addEventListener("pointercancel", release);

  take.muted = false;
  if (guide) guide.muted = true;
  reflect();

  const el = h("div", { class: "rev-player" },
    h("div", { class: `rev-videos${guide ? " two" : ""}` },
      guide ? h("div", { class: "rev-vwrap" }, guideCap, guide) : null,
      h("div", { class: "rev-vwrap" }, takeCap, take)),
    status,
    h("div", { class: "rev-controls" },
      h("div", { class: "row rev-scrubrow" }, playBtn, backBtn, fwdBtn, range, timeEl),
      h("div", { class: "row wrap rev-opts" },
        h("div", { class: "rev-opt" }, h("span", { class: "faint small" }, "Speed"), h("div", { class: "rev-seg", attrs: { role: "group", "aria-label": "Speed" } }, speedBtns)),
        h("div", { class: "rev-opt" }, loopBtn),
        h("div", { class: "rev-opt" }, h("span", { class: "faint small" }, "Sound"), h("div", { class: "rev-seg", attrs: { role: "group", "aria-label": "Sound" } }, soundBtns)),
        h("span", { class: "faint small" }, "Space plays, left and right step a frame, comma and full stop change speed"))));

  return {
    el,
    toggle,
    step,
    speedStep,
    seek,
    time: () => take.currentTime,
    pause: () => take.pause(),
    destroy() {
      destroyed = true;
      if (raf) cancelAnimationFrame(raf);
      raf = 0;
      for (const v of [take, guide]) {
        if (!v) continue;
        v.pause();
        v.removeAttribute("src");
        v.load();
      }
    },
  };
}
