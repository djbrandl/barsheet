// barsheet desk: Runs (#/p/<world>/f/<film>/shots[/<job> | scene:<id> | shot:<id>]). Per job of the film: its prompt and its versions, the package with
// its references, the locks and their notices, the grade, the spend and cap, and the run section up to and including
// starting a run. The takes are watched and judged on Pick.

import { api, ApiError } from "../api.js";
import { h, add, clear, fmt, pill, gradePill, button, section, field, emptyState, spinner, toast, promptDialog, errorText, refusalWords, openFile, moreMenu } from "../ui.js";
import { face, titled } from "../icons.js";
import { activityItem } from "../activity.js";
import { openJobForm, openJobAdd, openTextForm, openFlagAdd } from "../forms.js";
import { packagePanel } from "../panels.js";
import { runOp } from "../form.js";
import { versionMenu } from "../verdicts.js";
import { runPanel, quoteFacts, sendsRows, missingView, timeRow, budgetRow, paidRow, routeWords } from "../runs.js";
import { queueLine } from "./queue.js";
import { stepHref } from "../nav.js";
import { carrierOf, sceneOfShot } from "../place.js";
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

/** The press that ties a job to its brief, when it does not send some of its shots' pictures, or its prompt leaves out a
    picture, a shot or spoken words; null when nothing is missing. It adds the pictures, then Claude writes the prompt again. */
function picturesFix(job, mend = false) { // mend: the prompt breaks its model's guide
  const { unsent = [], unnamed = [], unsaid = [] } = job.pictures || {};
  if (!unsent.length && !unnamed.length && !unsaid.length && !mend) return null;
  const go = async () => {
    b.disabled = true;
    if (unsent.length && !(await runOp(S.project, { op: "job.ref.fill", scene: job.scene, id: job.id }, { host: out }))) { b.disabled = false; return; }
    if (job.prompt && job.prompt.v) S.ctx.discuss("project", "The world's conversation", { mode: "do", send: true, text: briefMessage(job) });
    if (S) await afterWrite(S.project);
  };
  const b = button(job.prompt && job.prompt.v ? (mend ? "Have Claude mend the prompt" : unsaid.length ? "Have Claude put all of it in the prompt" : unsent.length ? "Send the pictures and have Claude name them in the prompt" : "Have Claude name the pictures in the prompt") : "Send the pictures", { kind: "primary", onClick: go });
  const out = h("div", { class: "fm-out" });
  return h("div", { class: "col rev-pictures" }, h("div", { class: "row wrap" }, b), out);
}
const briefMessage = ({ id, target }) => `Write a new version of the prompt of job ${id}${target === "happywan" ? " by HappyWan's guide (pipelines/film/08-happywan/prompt.md), with nothing left that fp package finds in it," : ""} that holds everything in its brief (fp brief): every shot, every picture by its label and what it is for, every spoken word, and the art style's words. Keep what already does. Start nothing.`;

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
      openFolds: new Set(), // Locks, Package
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
      (mine.detail = h("div", { class: "rev-detail" })));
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

  /** The next or previous job of the film. */
  step(dir) {
    if (!S || !S.data) return null;
    const { job } = resolveSelection();
    const jobs = listedJobs(S.data.jobs, job && job.id);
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
  const at = jobAt(jobs, want);
  if (at === null) return { kind: "none", shot: want.shot || null, scene: want.scene || (sceneOfShot((S.ctx.data || {}).scenes, want.shot) || {}).id || null };
  const job = at || jobs.find((j) => j.on_ladder) || jobs[0] || null;
  return job ? { kind: "job", job } : { kind: "none", shot: null, scene: null };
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
  renderDetail();
  announceFocus();
}

// ----------------------------------------------------------------------------- the job
function renderDetail() {
  const { sel } = S;
  if (sel.kind === "none") {
    resetPane();
    const scenes = (S.ctx.data && S.ctx.data.scenes) || [];
    const scene = sel.scene ? scenes.find((s) => s.id === sel.scene) : scenes.find((s) => s.shots > 0); // in the film's order
    patch(S.detail, JSON.stringify(["none", sel.shot, scene && [scene.id, scene.name, scene.shots]]), () => h("div", { class: "col" },
      emptyState(sel.shot ? `No run makes shot ${sel.shot.replace(/^[^_]*_/, "")} yet. Add a job to give it its prompt and its run.`
        : scene && !scene.shots ? `${scene.name || scene.id} has no shots yet: they come from its plan, on the Storyboard.`
          : `No runs ${sel.scene ? `in ${scene ? scene.name || scene.id : sel.scene}` : "in this film"} yet. Add a job to give a shot its prompt and its run.`),
      h("div", { class: "row wrap st-routines" },
        scene && scene.shots && !sel.shot ? draftButton(S.ctx, "scenes-to-prompt", scene.id, "Draft a prompt from the storyboard") : null,
        scene && !scene.shots ? h("a", { class: "btn small", href: stepHref(S.project, S.film, "storyboard", scene.id) }, face("Open the Storyboard")) : null,
        sel.shot ? button("Add a job for it", { onClick: () => openJobAdd(S.ctx, scene ? scene.id : null, (jid) => S && S.ctx.navigate(jobHref(S.ctx, "shots", { id: jid })), [sel.shot]) }) : null)));
    return;
  }
  const { job } = sel;
  const runSig = JSON.stringify([runOf(job), runOf(job).kind === "local" ? job.pictures : null]); // a local render that sends other pictures is checked again
  if (S.jobKey !== job.id || S.pane.runSig !== runSig) buildJobPane(job, runSig);
  const P = S.pane;
  const rev = S.ctx.data ? S.ctx.data.rev : null;
  if (rev !== P.pkgRev) {
    P.pkgRev = rev;
    P.pkg.reload();
    if (S.tk) S.tk.facts = null; // the ledger moved: what the take would send is read again
  }
  // the job's own facts moved (a grade or prompt written here): the server is asked again whether and how it runs
  const jobKey = JSON.stringify([job.grade, job.run, job.prompt, job.pictures, job.guide && job.guide.name, job.takes.length]);
  if (jobKey !== P.jobFacts) {
    if (P.jobFacts !== undefined && S.tk) S.tk.facts = null;
    P.jobFacts = jobKey;
  }
  patch(P.facts, JSON.stringify([job.id, job.scene_name, job.on_ladder, job.history, job.replaces, job.shots, job.run, job.duration_s, job.prompt, job.continuity, job.carries_on, job.grade, job.guide && [job.guide.name, job.guide.exists], job.takes.length]), () => factsView(job));
  if (P.notices) patch(P.notices, JSON.stringify([job.same_failure, job.lock_notices, job.real_notices]), () => noticesView(job));
  patch(P.locks, JSON.stringify(job.locks || []), () => locksView(job));
  P.lockCount.textContent = foldCount((job.lock_notices || []).length, (job.locks || []).length ? "none missing from the prompt" : "none");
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

const foldCount = (n, none) => (n ? `${n} ${n === 1 ? "problem" : "problems"}` : none);

/** A section under the run, folded; which are open holds from job to job on this page. */
function foldedSection(title, count, body) {
  const open = S.openFolds;
  return h("details", { class: "section fold", open: open.has(title), on: { toggle: (e) => { if (e.target === e.currentTarget) open[e.currentTarget.open ? "add" : "delete"](title); } } },
    h("summary", { class: "section-head" }, h("h2", { class: "section-title" }, titled(title)), count), body);
}

/** The job pane. The server's run.kind picks the run it carries: the local render, the paid take, or its reason why not. */
function buildJobPane(job, runSig) {
  const run0 = runOf(job);
  const whyNot = run0.why_not;
  const kind = whyNot ? null : run0.kind; // the server's reason stands for the panel whenever it gives one
  resetPane();
  S.jobKey = job.id;
  delete S.detail.dataset.sig;
  // the answer to a new grade or target outlives a rebuild of the same job's pane (either can change whether and how it runs)
  if (!S.gradeOut || S.gradeOut.job !== job.id) S.gradeOut = { job: job.id, el: h("div", { class: "fm-out" }) };
  const P = { runSig, facts: h("div", {}), gradeOut: S.gradeOut.el, lockCount: h("span", { class: "count" }), pkgCount: h("span", { class: "count" }, ""), locks: h("div", {}), count: h("div", {}) };
  P.pkg = packagePanel(S.ctx, job.id, S.gradeOut.el, (n) => { P.pkgCount.textContent = foldCount(n, "no problem found"); });
  P.pkgRev = S.ctx.data ? S.ctx.data.rev : null;
  S.pane = P;

  const run = [];
  if (kind === "local") {
    P.local = runPanel(S.ctx, { kind: "local", item: job.id, label: `job ${job.id}`, fix: () => picturesFix(job), against: () => against((S && S.data.jobs.find((j) => j.id === job.id)) || job) });
    run.push(h("div", { class: "rev-new" }, h("h3", { class: "rev-new-title" }, "Local render"), P.local.el));
  } else if (kind === "paid") {
    run.push(...paidSection(job, P));
  } else {
    P.notices = h("div", {}); // no Start to stand beside
    run.push(P.notices, h("div", { class: "rev-line amber", attrs: { role: "status" } },
      whyNot ? `This job cannot run: ${String(whyNot).replace(/\.?$/, ".")}` : "This job cannot run; the desk gave no reason."));
  }
  if (kind !== "paid") run.unshift(P.earlier = h("div", {})); // paid requests from before the job was changed to this
  if (kind) run.push(queueLine(S.ctx, job.id));

  add(clear(S.detail),
    h("div", { class: "rev-head" }, P.facts, P.gradeOut, P.count),
    section("Run", {}, run),
    foldedSection("Locks", P.lockCount, P.locks),
    foldedSection("Package", P.pkgCount, P.pkg.el));
  if (P.price) P.price();
}

/** The paid take: what it sends, what is missing and the press in sight; the facts, the cap and the sums under Details. */
function paidSection(job, P) {
  P.cap = h("div", {});
  P.checkOut = h("div", { class: "rev-check-out" });
  P.priceOut = h("div", { class: "rev-price-out muted" });
  S.tk = createTake(job.id);
  const jobId = job.id;
  const seconds = h("input", { class: "input", type: "number", min: "0", step: "any", value: job.duration_s ? String(job.duration_s) : "" });
  const res = h("select", { class: "select" }, RESOLUTIONS.map((r) => h("option", { value: r, selected: !!job.quality && job.quality.res === r }, r)));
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
  add(S.tk.details, h("summary", {}, "Details"), S.tk.detailBox,
    h("h3", { class: "rev-sub" }, "Spend and cap"), P.cap,
    h("h3", { class: "rev-sub" }, "Try another length or size"),
    h("p", { class: "small muted" }, "A sum by the rates on file. It changes nothing in the job: the price on the button is for what the job sends."),
    h("div", { class: "rev-price-in" },
      field("Seconds", seconds),
      field("Resolution", res),
      field("Guide seconds", guideSecs, "0 when the job sends no guide.")),
    P.priceOut,
    h("div", { class: "row wrap" }, checkBtn),
    P.checkOut);
  return [S.tk.root];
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

/**
 * The row of the job's More that makes it a draft or final (job.grade). The answer is shown in the pane's grade box, outside the facts, so it
 * survives the redraw the new grade causes: the grade's own line, or the server's refusal (a turn running).
 */
function gradeItem(job) {
  const to = job.grade === "draft" ? "final" : "draft";
  const project = S.project;
  let busy = false;
  return [to === "draft" ? "Make it a draft" : "Make it final", async () => {
    if (busy || !S || !S.pane) return;
    busy = true;
    const res = await runOp(project, { op: "job.grade", scene: job.scene, id: job.id, grade: to }, { host: S.pane.gradeOut });
    busy = false;
    if (res) await afterWrite(project);
  }];
}

function factsView(job) {
  const prompt = job.prompt;
  const n = job.takes.length;
  return h("div", { class: "rev-facts" },
    h("div", { class: "row wrap" },
      h("h2", { class: "rev-job-title" }, job.id),
      job.on_ladder ? null : pill("history", "history"),
      job.scene_name ? h("span", { class: "muted" }, job.scene_name) : null,
      h("span", { class: "spacer" }),
      button("Edit", { small: true, title: `Edit the job ${job.id}`, onClick: () => openJobForm(S.ctx, job.id) }),
      moreMenu(`the job ${job.id}`, [gradeItem(job),
        ["Add a flag", () => openFlagAdd(S.ctx, `job:${job.id}`)],
        activityItem(S.ctx, `job:${job.id}`, `the job ${job.id}`)])),
    job.replaces || job.history ? h("p", { class: "muted small" }, job.replaces ? `It ${job.replaces}.` : job.history) : null,
    h("dl", { class: "kv" },
      h("dt", {}, "Shots"), h("dd", {}, job.shots && job.shots.length ? job.shots.join(", ") : "none"),
      h("dt", {}, "Route"), h("dd", {}, runOf(job).route || h("span", { class: "faint" }, "none: this job cannot run")),
      h("dt", {}, "Duration"), h("dd", {}, job.duration_s ? `${job.duration_s} s` : "not set"),
      h("dt", {}, "Meant as"), h("dd", {}, gradePill(job.grade)),
      h("dt", {}, "Prompt"),
      h("dd", {},
        prompt
          ? h("span", { class: "row wrap" },
              versionMenu(S.project, { scope: job.id, kind: "prompt", text: true, what: `the prompt of ${job.id}` }, prompt, promptMoved),
              prompt.file ? button("Read", { kind: "small", onClick: () => openFile(prompt.file, S.project) }) : null,
              newPromptButton(job, "Edit"))
          : h("span", { class: "row wrap" }, "none yet", newPromptButton(job, "Write the prompt"))),
      h("dt", {}, "Continuity"),
      h("dd", {}, continuityLines(job.continuity, h("a", { href: stepHref(S.project, job.film, "storyboard", job.scene) }, "The scene on the Storyboard"))),
      job.carries_on ? [h("dt", {}, "Carries on from"), h("dd", { class: job.carries_on.there ? "" : "amber" }, job.carries_on.take, job.carries_on.there ? null : ": not a take yet")] : null,
      h("dt", {}, "Guide"),
      h("dd", {}, job.guide
        ? [job.guide.name, job.guide.exists ? null : " (not on disk)"]
        : "none: this job sends no guide video"),
      h("dt", {}, "Takes"),
      h("dd", {}, n ? h("a", { href: jobHref(S.ctx, "pick", job) }, `${n === 1 ? "1 take" : `${n} takes`}: watch and judge on Pick`) : "none yet")));
}

/** After a press in the prompt's version menu. */
async function promptMoved() {
  if (!S) return; // the director left Runs while the answer was on its way
  if (S.tk) { S.tk.refused = null; S.tk.facts = null; }
  await afterWrite(S.project);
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
  const tk = {
    jobId,
    top: h("div", {}),
    factsBox: h("div", {}),
    qualityBox: h("div", {}),
    runBox: h("div", {}),
    results: h("div", {}),
    below: h("div", {}),
    detailBox: h("div", {}),
    details: h("details", { class: "rn-tool" }),
    root: null,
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
  tk.root = h("div", { class: "rev-new" },
    h("h3", { class: "rev-new-title" }, "A new take"),
    tk.top, tk.runBox, tk.results, tk.factsBox, tk.qualityBox, tk.below, tk.details);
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

  // the server's check-facts refusal (no route it runs, no job.json...) is the answer to
  // "can this job run": its sentence stands alone, with nothing to press
  const refused = phase === "idle" && !!(tk.facts && tk.facts.error);
  tk.details.hidden = refused;

  const factsSig = tk.facts && (tk.facts.loading ? "l" : tk.facts.error ? "e" : JSON.stringify(tk.facts.data));
  patch(tk.factsBox, phase === "idle" ? `idle:${factsSig || "-"}` : "off", () => (phase === "idle" ? sendFactsView(job) : null));
  const choose = job.quality && ["idle", "ready", "refused"].includes(phase);
  patch(tk.qualityBox, choose ? JSON.stringify([job.quality.now, rs.elsewhere]) : "off", () => (choose ? qualityView(job, tk) : null));
  const belowSig = JSON.stringify([phase, tk.quote && tk.quote.id, tk.refused, rs.elsewhere, rs.other, factsSig, job.prompt && job.prompt.v, job.cap && job.cap.usd, open.length]);
  patch(tk.below, belowSig, () => belowView(phase, job, rs, open.length > 0));
  const facts = phase === "ready" ? tk.quote : phase === "idle" && tk.facts && tk.facts.data;
  patch(tk.detailBox, JSON.stringify([phase, tk.quote && tk.quote.id, factsSig, rs.elsewhere]), () => (facts && facts.sends ? detailRows(facts, job, rs) : null));

  ensureClock(tk, phase === "ready" || phase === "running");
  tickClock();
}

/** The one choice a HappyWan take has besides its length: how large, and by which version. The price on Start follows it. */
function qualityView(job, tk) {
  const out = h("div", { class: "fm-out" });
  const pick = h("select", { class: "select" }, job.quality.choices.map(([v, words]) => h("option", { value: v, selected: v === job.quality.now }, words)));
  pick.addEventListener("change", async () => {
    pick.disabled = true;
    if (!(await runOp(S.project, { op: "job.set", scene: job.scene, id: job.id, quality: pick.value }, { host: out }))) {
      pick.value = job.quality.now;
      pick.disabled = false;
      return;
    }
    tk.quote = tk.refused = tk.facts = null; // all of it was for the quality before
    if (S) await afterWrite(S.project);
    if (S && S.tk === tk) renderTake();
  });
  return h("div", { class: "col" }, field("Quality", pick), out);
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
    const job = currentJob();
    parts.push(h("div", { class: "rev-result" },
      h("div", { class: "row wrap" },
        h("span", { class: "rev-result-title" }, typeof shown.usd === "number" ? `Take ${shown.take} is in: ${money(shown.usd)}` : `Take ${shown.take} is in`),
        job ? h("a", { class: "btn small", href: jobHref(S.ctx, "pick", job, shown.take) }, face(`Watch take ${shown.take} on Pick`)) : null,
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

function belowView(phase, job, rs, open) {
  const tk = S.tk;
  const elsewhereLine = rs.elsewhere && rs.other
    ? h("div", { class: "rev-line amber" }, `A run is going for ${rs.other.job}.${rs.other.project && rs.other.project !== S.project ? ` (project ${rs.other.project})` : ""}`)
    : null;
  if (phase === "preparing") {
    return h("div", { class: "row wrap" }, spinner(), h("span", { class: "muted" }, tk.upTo === null ? "Asking for the price. Nothing is charged." : `Starting... It goes out when the exact price is ${money(tk.upTo)} or less.`));
  }
  if (phase === "starting") {
    return h("div", { class: "row wrap" }, spinner(), h("span", { class: "muted" }, "Starting... The take is being sent."));
  }
  if (phase === "refused") {
    const r = tk.refused;
    if (r.stage === "gate") {
      // the run cannot be what it says, and nothing was uploaded: the sentence, and the press that fixes it
      return h("div", { class: "col rev-refused" },
        h("div", { class: "rev-line red", attrs: { role: "alert" } }, (r.lines && r.lines[0]) || "This take cannot run as it is."),
        elsewhereLine,
        h("div", { class: "row wrap" }, button("Check again", { small: true, onClick: () => { tk.refused = null; tk.facts = null; renderTake(); } })));
    }
    return h("div", { class: "col rev-refused" },
      h("div", { class: "rev-line red" }, STAGE_WORDS[r.stage] || "This take was refused."),
      lineBox(r.lines, { redAll: true }),
      elsewhereLine,
      h("div", { class: "row wrap" }, r.stage === "cap" ? button("Set cap", { kind: "primary", onClick: () => setCap(job) }) : null,
        button("Check again", { disabled: rs.elsewhere, onClick: () => doPrepare() })));
  }
  if (phase === "ready") return readyView(job);
  if (phase === "idle") return idleView(job, rs, elsewhereLine, open);
  return null;
}


/**
 * Before the director presses anything: what is missing or changed, read offline (check-facts), and the one button that
 * starts the take at the price it carries. With no price on file it asks for one first. A run that cannot be made shows
 * the sentence in place of the button. open: an earlier request got no answer, and the press that goes on is beside it.
 */
function idleView(job, rs, elsewhereLine, open) {
  const tk = S.tk;
  const f = tk.facts && tk.facts.data;
  if (!f) return null; // the facts above are still being read, or could not be
  if (f.gate && !f.gate.ok) return h("div", { class: "col" }, h("div", { class: "rev-line red", attrs: { role: "alert" } }, f.gate.line), elsewhereLine);
  if (open && job.cap) return h("div", { class: "col" }, missingBeside(f, job), elsewhereLine);
  if (!job.cap) {
    return h("div", { class: "col" }, missingBeside(f, job), elsewhereLine,
      h("p", { class: "small muted" }, "A paid take starts only under a cap of yours, and this job has none yet."),
      h("div", { class: "row wrap" }, button("Set cap", { kind: "primary", onClick: () => setCap(job) })));
  }
  const mend = job.pictures && (job.pictures.unsent.length || job.pictures.unnamed.length); // its press comes first
  return h("div", { class: "col" }, missingBeside(f, job), elsewhereLine,
    paidRow(f.budget, f.usd === null
      ? askButton(f, rs)
      : button(`Start the paid take: ${money(f.usd)}`, { kind: `${mend ? "" : "primary "}danger rev-spend`, disabled: rs.elsewhere, onClick: () => doPrepare(f.usd) })),
    h("p", { class: "small muted" }, f.usd === null
      ? "There is no price on file. Asking for it charges nothing."
      : job.quality ? `Worked out from ${routeWords(f.route)}'s price list, and charged when it starts.`
      : `It starts at ${money(f.usd)} or less, and is charged then. If ${routeWords(f.route)} asks more, nothing starts and you see the price.`));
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
  if (tk.facts.error) {
    add(box, h("div", { class: "rev-line amber", attrs: { role: "status" } }, `This job cannot run: ${errorText(tk.facts.error).replace(/\.?$/, ".")}`),
      h("div", { class: "row wrap" }, button("Check again", { small: true, onClick: () => { tk.facts = null; renderTake(); } })));
    return box;
  }
  return tk.facts.data.sends ? add(box, quoteFacts(sendsRows(tk.facts.data.sends, { plain: true }))) : null;
}

/** What is missing or changed, each thing once, and the press that saves an edited prompt file as a version. */
function missingBeside(f, job) {
  const p = f.sends && f.sends.prompt;
  return [missingView([...new Set([...(f.notices || []), ...(f.lock_notices || []), ...against(job)].map(String))]),
    p && p.matches_registered === false ? h("div", { class: "row wrap" }, newPromptButton(job, "Save the file as a new prompt version")) : null,
    picturesFix(job, job.target === "happywan" && (f.notices || []).some((x) => /^prompt \S+, /.test(x)))];
}

/** The rest of a take's facts (`f`: the check-facts, or the live quote), under Details. */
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

function readyView(job) {
  const tk = S.tk;
  const q = tk.quote;
  tk.countEl = h("span", { class: "muted mono" }, "");
  tk.startBtn = button(`Start the paid take: ${money(q.usd)}`, { kind: "primary danger rev-spend", disabled: tk.starting, onClick: () => startTake() });
  return h("div", { class: "col rev-ready" },
    q.sends ? quoteFacts(sendsRows(q.sends, { plain: true })) : null,
    missingBeside(q, job),
    paidRow(q.budget, tk.startBtn, h("span", { class: "muted small" }, "It is charged when it is sent. This price holds for ", tk.countEl)));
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
    tk.elapsedEl.textContent = t0 === null ? "" : `${clock((Date.now() - t0) / 1000)} elapsed`;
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
