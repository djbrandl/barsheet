// barsheet desk: Pick (#/p/<world>/f/<film>/pick[/<job>[/<take n>]]). The takes of the film's jobs: watch the take beside
// its guide, the Gemini review, the director's call (WIN, FAIL, notes) and the verdict. A rejection names its symptoms
// and then shows where each one sends the work, with a link to that place. The director's call is written only from a
// button. update() patches the lists around the player and never rebuilds the two <video> elements while the take is
// unchanged.

import { api } from "../api.js";
import { h, add, clear, fmt, pill, button, section, field, emptyState, spinner, toast, attempt, confirmDialog, promptDialog, modal, errorText, isTyping, discussButton } from "../ui.js";
import { activityButton } from "../activity.js";
import { reportsBlock } from "../panels.js";
import { itemHref } from "../form.js";
import { reviewButton } from "../runs.js";
import { stepHref, STEP_LABELS } from "../nav.js";
import { verdictClass, verdictWords, patch, parseItem, jobHref, jobsList, noticesView, countLine, refusalWords } from "./shots.js";

const SPEEDS = [0.25, 0.5, 1];
const DRIFT_S = 0.25; // while playing, the guide is re-seeked only past this; play, pause, seek and rate change resync exactly
const DEFAULT_FPS = 24;
const CLAUDE_MISSING = "Claude Code was not found on this PC.";

let S = null; // the state of the mounted view; null while unmounted

const enc = encodeURIComponent;

function fpsOf(ctx) {
  const f = Number(ctx.data && ctx.data.format && ctx.data.format.fps);
  return f > 0 && f <= 240 ? f : DEFAULT_FPS;
}

function asText(x) {
  return typeof x === "string" ? x : JSON.stringify(x);
}

function playableVideo(file) {
  return !!file && file.kind === "video" && file.exists && !!file.url;
}

function bullets(items) {
  return h("ul", { class: "rev-bullets" }, items.map((i) => h("li", {}, asText(i))));
}

/** A take's address on Pick. */
function takeHash(job, n) {
  return jobHref(S.ctx, "pick", job, n);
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
      symptoms: [],
      seq: 0,
      fps: fpsOf(ctx),
      sel: null,
      pin: null, // the take being shown for a job whose address names no take
      itemKey: null,
      openHist: new Set(),
      jobKey: null,
      pane: null,
      reviewKey: null,
      rev: null,
      player: null,
      focusKey: null,
      listEl: null,
      detail: null,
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
    mine.symptoms = Array.isArray(data.symptoms) ? data.symptoms : [];
    if (!mine.symptoms.length) {
      try {
        const s = await api.symptoms();
        mine.symptoms = Array.isArray(s.symptoms) ? s.symptoms : [];
      } catch {
        mine.symptoms = [];
      }
      if (S !== mine) return;
    }
    add(clear(el),
      h("div", { class: "rev-layout" },
        (mine.listEl = h("nav", { class: "rev-list", attrs: { "aria-label": "Jobs with takes" } })),
        (mine.detail = h("div", { class: "rev-detail" }))));
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("keyup", onKeyUp);
    render();
  },

  async update(ctx) {
    if (!S) return;
    S.ctx = ctx;
    S.fps = fpsOf(ctx);
    if (!S.data) return;
    await refetch();
  },

  unmount() {
    document.removeEventListener("keydown", onKeyDown);
    document.removeEventListener("keyup", onKeyUp);
    if (S) destroyPlayer();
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
  if (Array.isArray(data.symptoms) && data.symptoms.length) mine.symptoms = data.symptoms;
  render();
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
  const { jobs, tests } = S.data;
  const raw = S.ctx.item || (S.ctx.params || []).join("/") || "";
  if (raw !== S.itemKey) S.pin = null; // a fresh address: show its take, or the latest
  S.itemKey = raw;
  if (raw.startsWith("test:")) {
    const [name, n] = raw.slice(5).split("/");
    const log = tests.find((t) => t.job === name && (n === undefined || Number(t.take) === Number(n)));
    if (log) return { kind: "test", log };
  }
  const want = parseItem(S.ctx);
  const withTakes = jobs.filter((j) => j.takes.length);
  let job = want.job ? jobs.find((j) => j.id === want.job) : null;
  if (!job) job = withTakes.find((j) => j.on_ladder) || withTakes[0] || null;
  if (!job) return tests.length ? { kind: "test", log: tests[0] } : { kind: "none" };
  let take = null;
  if (job.takes.length) {
    if (want.n !== undefined) take = job.takes.find((t) => t.n === want.n) || null;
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
      ? { view: "pick", job: sel.job.id, take: sel.take.n, label: `take ${sel.take.n} of ${sel.job.id}` }
      : { view: "pick", job: sel.job.id, label: `${sel.job.id}, no takes yet` };
  } else if (sel.kind === "test") {
    focus = { view: "pick", job: sel.log.job, take: sel.log.take, label: `test take ${sel.log.take} of ${sel.log.job}` };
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

// ----------------------------------------------------------------------------- left: the jobs with takes
function renderList() {
  const { jobs, tests } = S.data;
  const sel = S.sel;
  const selKey = sel.kind === "job" ? `job:${sel.job.id}` : sel.kind === "test" ? `test:${sel.log.job}:${sel.log.take}` : "";
  if (sel.kind === "job" && !sel.job.on_ladder && sel.job.grade !== "draft") S.openHist.add(sel.job.scene);
  const withTakes = jobs.filter((j) => j.takes.length || (sel.kind === "job" && sel.job.id === j.id));
  const sig = JSON.stringify([selKey, withTakes.map((j) => [j.id, j.scene, j.scene_name, j.on_ladder, j.history, j.spend && j.spend.usd, j.same_failure, j.takes.map((t) => [t.n, t.verdict])]), tests.map((t) => [t.job, t.take, t.passed])]);
  patch(S.listEl, sig, () => {
    const noTakes = jobs.length - jobs.filter((j) => j.takes.length).length;
    return h("div", {},
      withTakes.length
        ? jobsList(withTakes, {
            selKey,
            openHist: S.openHist,
            hrefOf: (j) => takeHash(j),
            onNav: (hash) => S.ctx.navigate(hash),
            rowExtra: (j) => {
              const waiting = j.takes.some((t) => verdictClass(t.verdict) === "pending");
              return [
                h("span", {}, j.takes.length === 1 ? "1 take" : `${j.takes.length} takes`),
                h("span", { class: "rev-dots" }, j.takes.map((t) => h("span", { class: `dot ${verdictClass(t.verdict)}`, title: `take ${t.n}: ${verdictWords(t.verdict)}` }))),
                h("span", {}, fmt.money(j.spend && j.spend.usd)),
                waiting ? h("span", { class: "rev-wait" }, "waiting on you") : null,
                (j.same_failure || []).length ? h("span", { class: "amber" }, "same failure twice") : null,
              ];
            },
          })
        : h("p", { class: "muted small" }, "No takes in this film yet."),
      noTakes ? h("p", { class: "small faint rev-list-note" }, `${noTakes} ${noTakes === 1 ? "job has" : "jobs have"} no takes yet: `, h("a", { href: stepHref(S.project, S.film, "shots") }, "run them on Shots")) : null,
      tests.length
        ? h("div", { class: "rev-scene" },
            h("div", { class: "rev-scene-name" }, "Tests"),
            tests.map((t) => testRow(t, selKey)))
        : null);
  });
}

function testRow(t, selKey) {
  const key = `test:${t.job}:${t.take}`;
  const hash = `${stepHref(S.project, S.film, "pick", `test:${t.job}`)}/${enc(t.take)}`;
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
    patch(S.detail, "none", () => emptyState("No takes in this film yet. A take appears here once a run on Shots brings one in."));
    return;
  }
  if (sel.kind === "test") {
    resetPane();
    patch(S.detail, `test:${JSON.stringify(sel.log)}`, () => testView(sel.log));
    return;
  }
  const { job, take } = sel;
  if (S.jobKey !== job.id) buildJobPane(job);
  const P = S.pane;
  patch(P.head, JSON.stringify([job.id, job.scene_name, job.on_ladder, job.history, job.grade, job.prompt && [job.prompt.v, job.prompt.verdict]]), () => jobHeadView(job));
  patch(P.notices, JSON.stringify([job.same_failure, job.lock_notices]), () => noticesView(job));
  patch(P.count, JSON.stringify([job.takes.length, S.data.caps]), () => countLine(job, S.data.caps));
  patch(P.strip, JSON.stringify([job.takes.map((t) => [t.n, t.verdict]), take && take.n]), () => stripView(job, take));
  renderReview(job, take);
}

function resetPane() {
  destroyPlayer();
  S.jobKey = null;
  S.pane = null;
  S.reviewKey = null;
  S.rev = null;
}

function buildJobPane(job) {
  resetPane();
  S.jobKey = job.id;
  delete S.detail.dataset.sig;
  const P = { head: h("div", {}), notices: h("div", {}), count: h("div", {}), strip: h("div", {}), review: h("div", {}) };
  S.pane = P;
  add(clear(S.detail),
    h("div", { class: "rev-head" }, P.head, P.notices, P.count),
    section("Takes", {}, P.strip),
    section("Review", {}, P.review));
}

function jobHeadView(job) {
  const p = job.prompt;
  return h("div", { class: "rev-facts" },
    h("div", { class: "row wrap" },
      h("h2", { class: "rev-job-title" }, job.id),
      job.on_ladder || job.grade === "draft" ? null : pill("history", "history"),
      job.scene_name ? h("span", { class: "muted" }, job.scene_name) : null,
      h("span", { class: "muted small" }, job.grade || "final"),
      p ? h("span", { class: "muted small" }, `prompt ${p.v}, ${verdictWords(p.verdict)}`) : h("span", { class: "muted small" }, "no prompt"),
      h("span", { class: "spacer" }),
      h("a", { class: "btn small", href: jobHref(S.ctx, "shots", job) }, "The job on Shots"),
      activityButton(S.ctx, `job:${job.id}`, `the job ${job.id}`),
      discussButton(S.ctx, `job:${job.id}`, `the job ${job.id}`)),
    job.history && job.grade !== "draft" ? h("p", { class: "muted small" }, job.history) : null);
}

function testView(log) {
  return h("div", { class: "rev-test" },
    h("h2", { class: "rev-job-title" }, log.job),
    h("p", { class: "muted" }, `Take ${log.take} from the take log. It is not a job in the ledger, so it has no video here and no verdict to give.`),
    h("div", { class: "two-col" },
      section("What was logged", {}, loggedView(log)),
      section("Recorded call", {}, recordedView(log))));
}

function stripView(job, take) {
  if (!job.takes.length) return emptyState("No takes on this job yet.");
  return h("div", { class: "rev-strip" }, job.takes.map((t) => {
    const active = take && t.n === take.n;
    return h("button", {
      class: `rev-chip${active ? " active" : ""}`,
      type: "button",
      title: `take ${t.n}: ${verdictWords(t.verdict)}${t.date ? `, ${fmt.date(t.date)}` : ""}`,
      attrs: { "aria-pressed": active ? "true" : "false" },
      on: { click: () => S.ctx.navigate(takeHash(job, t.n)) },
    }, h("span", { class: `dot ${verdictClass(t.verdict)}` }), `take ${t.n}`);
  }));
}

// ----------------------------------------------------------------------------- where a rejected take goes back to
/** The address of one place a symptom points at (a thread key), else the symptom's step. */
function routeHref(r, key) {
  if (key) return itemHref(S.project, key, null);
  return stepHref(S.project, S.ctx.film || S.film || null, r.step);
}

/** Each symptom of a rejected take, the step it sends the work back to, the concrete place and a link to it. */
function routeView(take) {
  const route = Array.isArray(take.route) ? take.route : [];
  if (!route.length) return null;
  return h("div", { class: "rev-route" },
    h("div", { class: "rev-sub" }, "Where this goes back to"),
    h("ul", { class: "rev-routelist" }, route.map((r) => {
      const keys = Array.isArray(r.points_at) && r.points_at.length ? r.points_at : [null];
      return h("li", {},
        h("div", { class: "row wrap" },
          h("span", { class: "card-title" }, r.label),
          h("span", { class: "small muted" }, `back to ${STEP_LABELS[r.step] || r.step}`)),
        h("div", { class: "small" }, r.where || r.first),
        h("div", { class: "row wrap" }, keys.map((k) =>
          h("a", { class: "btn small", href: routeHref(r, k) }, `Open ${k ? itemWords(k) : STEP_LABELS[r.step] || r.step}`))));
    })));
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
  patch(R.route, JSON.stringify([take.verdict, take.symptoms, take.route]), () => routeView(take));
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
    route: h("div", {}),
    said: h("div", { attrs: { role: "status" } }),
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
      job.guide && !guide ? h("p", { class: "muted small" }, "The guide clip is not on disk, so the take plays alone.")
        : !job.guide ? h("p", { class: "muted small" }, "This job sends no guide video, so the take plays alone.") : null);
  } else {
    playerNode = h("div", { class: "rev-novideo" },
      h("p", {}, `Take ${n} has no video on disk. A request that failed leaves only a record in the take log.`),
      take.file && take.file.name ? h("p", { class: "faint small" }, `${take.file.name}${take.file.exists ? "" : " (not found)"}`) : null);
  }

  R.noteBtn = button(S.player ? `Note at ${fmt.tc(0)}` : "Add a note", { onClick: () => addNote(job, take) });
  R.saveBtn = button("Save to the take log", { kind: "primary", onClick: () => saveCall(job, take) });

  add(clear(P.review),
    R.head,
    R.said,
    R.route,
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
      button("Ask Claude for notes on the next take", { disabled: !claudeFound, title: claudeFound ? undefined : CLAUDE_MISSING, onClick: () => S.ctx.discuss(takeThread(jobId, n), takeLabel(jobId, n), { mode: "do", text: `Write the notes for the next take of ${jobId} from my WIN and FAIL on take ${n}: one or two fixes, the one variable to change.` }) })));
}

/** An asset key in words: "rung:s01/blockout" -> "s01's blockout", "cast:Fury" -> "Fury", "lock:K001" -> "lock K001". */
function itemWords(key) {
  const i = key.indexOf(":");
  const kind = key.slice(0, i);
  const id = key.slice(i + 1);
  if (kind === "rung") { const [sid, rung] = id.split("/"); return `${sid}'s ${rung === "previs" ? "pre-vis" : rung}`; }
  return kind === "cast" || kind === "place" ? id : `${kind} ${id}`;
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
    activityButton(S.ctx, takeThread(job.id, take.n), takeLabel(job.id, take.n)),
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

/** The verdict's answer, kept above the review until the take changes: its own line, then each notice fp printed. */
function showVerdict(res) {
  if (!S || !S.rev || !res) return;
  const notices = Array.isArray(res.notices) ? res.notices.filter((x) => typeof x === "string" && x.trim()) : [];
  add(clear(S.rev.said),
    res.line ? h("div", { class: "rev-line" }, res.line) : null,
    notices.length ? h("div", { class: "banner amber rev-notices" }, notices.map((l) => h("div", {}, l))) : null);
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
  const res = await attempt(() => api.takeVerdict(project, { job: jobId, take: n, verdict: "approve" }), `Take ${n} approved.`);
  if (!res) return;
  await afterWrite(project);
  showVerdict(res);
}

/**
 * Reject a take: the note (needed) and its symptoms, one or more, from fp's table. The server keeps both with the
 * verdict; afterwards the take shows where each symptom sends the work.
 */
function reject(job, take) {
  const project = S.project;
  const jobId = job.id;
  const n = take.n;
  const note = h("textarea", { class: "textarea", rows: 3 });
  const boxes = S.symptoms.map((sy) => h("input", { type: "checkbox", value: sy.key }));
  const list = h("div", { class: "rev-symptoms", attrs: { role: "group", "aria-label": "Symptoms" } },
    S.symptoms.map((sy, i) => h("label", { class: "rev-symptom" }, boxes[i],
      h("span", {}, h("span", {}, sy.label), h("span", { class: "small faint" }, ` back to ${STEP_LABELS[sy.step] || sy.step}: ${sy.first}`)))));
  const problem = h("div", { class: "hint red", attrs: { role: "alert" } });
  let busy = false;
  const send = async (close) => {
    if (busy) return;
    clear(problem);
    const text = note.value.trim();
    if (!text) {
      problem.textContent = "Say why the take is rejected.";
      note.focus();
      return;
    }
    const symptoms = boxes.filter((b) => b.checked).map((b) => b.value);
    busy = true;
    let res;
    try {
      const body = { job: jobId, take: n, verdict: "reject", note: text };
      if (symptoms.length) body.symptoms = symptoms;
      res = await api.takeVerdict(project, body);
    } catch (e) {
      busy = false;
      problem.textContent = refusalWords(e);
      return;
    }
    close();
    toast(`Take ${n} rejected.`, "ok");
    await afterWrite(project);
    showVerdict(res);
  };
  modal({
    title: `Reject take ${n} of ${jobId}`,
    wide: true,
    body: [
      h("p", { class: "muted" }, "The ledger keeps the verdict, your note and the symptoms. Each symptom names where the work goes back to."),
      field(`Why is take ${n} rejected? (needed)`, note),
      h("div", { class: "field" }, h("span", { class: "label" }, "What went wrong: one or more"), list),
      problem,
    ],
    actions: [{ label: "Cancel", kind: "ghost" }, { label: "Reject", kind: "reject", onClick: send }],
  });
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
  // the file is named once, in the take's head and the guide's caption; the placeholder only says it does not play
  const placeholder = (video) => {
    if (video.hidden) return;
    video.hidden = true;
    video.after(h("div", { class: "thumb placeholder rev-vmissing" }, "does not play"));
  };
  take.addEventListener("error", () => {
    placeholder(take);
    status.textContent = "The take could not be loaded. The file may be missing or in a format this browser cannot play.";
  });
  if (guide) {
    guide.addEventListener("loadedmetadata", () => {
      const size = guide.videoWidth ? `, ${guide.videoWidth} by ${guide.videoHeight}` : "";
      guideCap.textContent = `The guide, ${fmt.tc(guide.duration)}${size}`;
      syncGuide(true);
    });
    guide.addEventListener("error", () => {
      placeholder(guide);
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
