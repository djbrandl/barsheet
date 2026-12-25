// barsheet: Pick (#/p/<world>/f/<film>/pick[/<job>[/<take n>] | scene:<id> | shot:<id>], or /pick/compare:<job>: compare.js).
// The scene's rows above choose a take; the page is that take: the player, what it was made from, and the director's
// notes. Use this, Set aside and Note are in the bar. Say what is wrong stands beside the player, and "Have
// Claude fix the prompt" carries it into the run's next prompt. The player is never built again while the take is the same.

import { readFilm } from "../filmdata.js";
import { held, hold, letGo } from "../kept.js";
import { api } from "../api.js";
import { h, add, clear, fmt, button, field, spinner, toast, attempt, modal, errorText, isTyping, lightbox, openFile } from "../ui.js";
import { act, sign, relabel } from "../icons.js";
import { activityItem } from "../activity.js";
import { reportsBlock } from "../panels.js";
import { openRun } from "../runs.js";
import { GOES_ON } from "../arrivals.js";
import { stepHref } from "../nav.js";
import { approveTake, setTakeAside, routeHref, routeWords } from "../verdicts.js";
import { setBar, note, undoButton } from "../bar.js";
import { redraw, props, nameHead, links, refList, plainHead, columns } from "../thing.js";
import { isIn, stateOf, stateSays } from "../kinds.js";
import { titleOf, numberOf, inWords, known, say } from "../names.js";
import { MODELS } from "../words.js";
import { removeItem, spentStays } from "../things.js";
import { openOwnVideo } from "../ownvideo.js";
import { compareView, compareHref, takesOfShots } from "./compare.js";
import { parseItem, jobAt, jobHref, listedJobs, awaitRewrite, pictureName } from "./shots.js";

const SPEEDS = [0.25, 0.5, 1];
const DRIFT_S = 0.25; // while playing, the guide is re-seeked only past this; play, pause, seek and rate change resync exactly
const DEFAULT_FPS = 24;

let S = null; // the state of the mounted view; null while unmounted

const enc = encodeURIComponent;
const arr = (x) => (Array.isArray(x) ? x : []);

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
      model: null, // the world's model: the library, for the pictures a take was given
      noting: null, // {t}: a note being written, at that moment
      turning: null, // {key, why, text}: the take being turned down, and what for
      openLog: false,
      barSig: null,
      compare: null, // {key, view}: the takes side by side, while they are what is shown
      compared: new Map(), // job id -> the takes last chosen there
      reviewKey: null,
      rev: null,
      player: null,
      focusKey: null,
      detail: null,
    };
    S = mine;
    add(el, spinner());
    let data;
    try {
      const reads = readFilm(ctx.project, ctx.data, { film: mine.film });
      [data, mine.model] = await Promise.all([reads.takes, reads.model.catch(() => null)]);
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
      (mine.detail = h("div", { class: "stage" })));
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("keyup", onKeyUp);
    render();
  },

  async update(ctx) {
    if (!S) return;
    const moved = ctx.item !== S.ctx.item;
    S.ctx = ctx;
    S.fps = fpsOf(ctx);
    if (!S.data) return;
    if (moved) render(); // from what is held; the refetch brings it up to date
    await refetch();
    if (S && S.rev) S.rev.reports.reload(); // a review that came in; the comparison reads its own
  },

  /** A and R: the take on the page is used, or turned down. false: the takes side by side have their own. */
  rule(verdict) {
    if (!S || !S.sel || S.sel.kind === "compare") return false;
    const { job, take } = S.sel;
    if (S.sel.kind !== "job" || !take || take.failed) return "There is no take to pick here.";
    if (verdict === "approve") approve(job, take);
    else if (!isTurned(takeKey(job, take))) turnDown(job, take);
    return null;
  },

  /** The next or previous take, on into the next run. */
  step(dir) {
    if (!S || !S.data) return null;
    if (S.compare) return S.compare.view.step(dir);
    const sel = resolveSelection();
    const takes = listedJobs(S.data.jobs, sel.job && sel.job.id).flatMap((job) => job.takes.map((t) => ({ job, n: t.n })));
    if (!takes.length) return "No takes in this film yet.";
    const at = sel.kind === "test" ? takes.length // the tests are listed after the takes, and hold no verdict
      : takes.findIndex((t) => sel.take && t.job.id === sel.job.id && t.n === sel.take.n);
    const to = takes[at + dir];
    if (!to) return `That is the ${dir > 0 ? "last" : "first"} take.`;
    S.ctx.navigate(takeHash(to.job, to.n));
    return null;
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
  const reads = readFilm(mine.project, mine.ctx.data, { film: mine.film });
  const [data, model] = await Promise.all([reads.takes, reads.model.catch(() => mine.model)]);
  if (S !== mine || seq !== mine.seq) return;
  mine.data = data;
  mine.model = model;
  if (Array.isArray(data.symptoms) && data.symptoms.length) mine.symptoms = data.symptoms;
  render();
}

/** After a write: redraw the shell around the view, then refetch the takes and patch. */
async function afterWrite(project) {
  const mine = S;
  if (!mine || mine.project !== project) return;
  try {
    mine.ctx.data = (await mine.ctx.refreshProject()) || mine.ctx.data;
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
  if (raw !== S.itemKey) S.pin = S.noting = S.turning = null; // a fresh address: show its take, or the latest
  S.itemKey = raw;
  if (raw.startsWith("test:")) {
    const [name, n] = raw.slice(5).split("/");
    const log = tests.find((t) => t.job === name && (n === undefined || Number(t.take) === Number(n)));
    if (log) return { kind: "test", log };
  }
  const compare = raw.startsWith("compare:") ? jobs.find((j) => j.id === raw.slice(8)) : null;
  if (compare && takesOfShots(jobs, compare).length > 1) return { kind: "compare", job: compare };
  const want = compare ? { job: compare.id } : parseItem(S.ctx); // fewer than two takes with a video: the job itself
  const withTakes = jobs.filter((j) => j.takes.length);
  let job = jobAt(jobs, want, (j) => j.takes.length > 0);
  if (job === null) return { kind: "none", place: true, scene: want.scene || null };
  if (!job) job = withTakes.find((j) => isIn(`job:${j.id}`, "waits")) || withTakes.find((j) => isIn(`job:${j.id}`, "in_cut", "part")) || withTakes.find((j) => j.on_ladder) || withTakes[0] || null;
  if (!job) return tests.length ? { kind: "test", log: tests[0] } : { kind: "none" };
  let take = null;
  if (job.takes.length) {
    if (want.n !== undefined) take = job.takes.find((t) => t.n === want.n) || null;
    else if (S.pin && S.pin.job === job.id) take = job.takes.find((t) => t.n === S.pin.n) || null;
    if (!take) take = job.takes.findLast((t) => isIn(takeKey(job, t), "waits")) || job.takes.find((t) => isIn(takeKey(job, t), "in_cut")) || job.takes[job.takes.length - 1];
  }
  S.pin = take ? { job: job.id, n: take.n } : null;
  S.cameFrom = S.pin;
  if (take && !S.noting && !S.turning) { // words begun on this take and left there
    const left = held(typedKey("note", job, take));
    if (left) S.noting = { t: left.t };
    const wrong = held(typedKey("wrong", job, take));
    if (wrong) S.turning = { key: takeKey(job, take), why: new Set(arr(wrong.why)), text: wrong.text || "" };
  }
  return { kind: "job", job, take };
}

function announceFocus() {
  const { sel } = S;
  let focus = null;
  if (sel.kind === "job") {
    focus = sel.take
      ? { view: "pick", job: sel.job.id, take: sel.take.n, label: `take ${sel.take.n} of ${sel.job.id}`, thread: takeKey(sel.job, sel.take) }
      : { view: "pick", job: sel.job.id, label: `${sel.job.id}, no takes yet`, thread: `job:${sel.job.id}` };
  } else if (sel.kind === "compare") {
    focus = { view: "pick", job: sel.job.id, label: `the takes of ${sel.job.id}, side by side` };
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
  announceFocus();
  renderDetail();
}

// ----------------------------------------------------------------------------- what is selected
const WRONG = { identity: "Face or costume", place: "Place", look: "Light or colour", voice: "Voice", acting: "Acting", staging: "Position", camera: "Camera", missing: "Something missing", pacing: "Timing", artefact: "Glitch", sound: "Sound", other: "Other" };
const wrongWords = (key) => WRONG[key] || (S.symptoms.find((x) => x.key === key) || {}).label || key;
const takeKey = (job, take) => `take:${job.id}/${take.n}`;
const typedKey = (what, job, take) => `${S.project}|${what}:${job.id}/${take.n}`;
const hrefOf = (step, item) => stepHref(S.project, S.film, step, item);
const modelJob = (job) => arr(S.model && S.model.scenes).flatMap((x) => arr(x.jobs)).find((x) => x.id === job.id) || null;
const entryOf = (id) => arr(S.model && S.model.library).find((x) => x.id === id) || null;
const isTurned = (take) => S.turning && S.turning.key === take;

function renderDetail() {
  const { sel } = S;
  S.root.classList.toggle("framed", sel.kind !== "compare");
  if (sel.kind === "none") {
    resetPane();
    const scene = sel.scene || null;
    redraw(S.detail, ["none", sel.place, scene], () => columns(h("div", {}, plainHead(sel.place ? "No takes of this yet" : "No takes yet"),
      h("p", { class: "muted" }, "A take is what a run gives back. Start a run, and it is watched and picked here."), testsFold())));
    setBar({ main: { label: act("open", "Go to its run"), href: hrefOf("shots", scene ? `scene:${scene}` : null) } });
    return undefined;
  }
  if (sel.kind === "test") {
    resetPane();
    redraw(S.detail, ["test", sel.log, S.data.tests.length], () => columns(h("div", {}, plainHead(`Test ${sel.log.job}, take ${sel.log.take}`),
      h("p", { class: "muted" }, "It was logged outside the film's runs, so there is no video here and nothing to pick."), loggedView(sel.log), recordedView(sel.log), testsFold())));
    setBar(null);
    return undefined;
  }
  if (sel.kind === "compare") return renderCompare(sel.job);
  const { job, take } = sel;
  if (!take) {
    resetPane();
    redraw(S.detail, ["empty", job.id], () => columns(h("div", {}, plainHead("No takes yet"), h("p", { class: "muted" }, `${titleOf(`job:${job.id}`)} has not given one back.`), testsFold())));
    setBar({ main: { label: act("open", "Go to its run"), href: jobHref(S.ctx, "shots", job) }, others: [ownOther(job)] });
    return undefined;
  }
  return renderReview(job, take);
}

function renderCompare(job) {
  setBar({ state: "Space plays them together.", main: { label: act("open", "One take at a time"), href: jobHref(S.ctx, "pick", job) } });
  if (S.compare && S.compare.key === job.id) return S.compare.view.update(S.data.jobs, job);
  resetPane();
  delete S.detail.dataset.sig;
  const view = compareView({
    ctx: S.ctx, jobs: S.data.jobs, job, fps: S.fps,
    chosen: S.compared.get(job.id) || (S.cameFrom && S.cameFrom.job === job.id ? [`${job.id}/${S.cameFrom.n}`] : null),
    onChoose: (ids) => S.compared.set(job.id, ids),
    rule: (verdict, j, take, note) => (verdict === "approve" ? approve(j, take, note) : decide(j, take, (project) => setTakeAside(project, j.id, take.n, note), "is set aside")),
  });
  S.compare = { key: job.id, view };
  S.player = view.player;
  return add(clear(S.detail), view.el);
}

function resetPane() {
  destroyPlayer();
  S.compare = null;
  S.reviewKey = null;
  S.rev = null;
  S.barSig = null;
}

/** The takes of the log that belong to no run of the film, folded. */
function testsFold() {
  const { tests } = S.data;
  return tests.length ? h("details", { class: "fold-p" }, h("summary", {}, `Tests outside the film's runs (${tests.length})`),
    tests.map((t) => h("p", {}, h("a", { class: "chip", href: `${hrefOf("pick", `test:${t.job}`)}/${enc(t.take)}` }, `${t.job}, take ${t.take}`), h("span", { class: "small muted" }, ` ${[t.passed ? "passed" : "", fmt.date(t.date)].filter(Boolean).join(", ")}`)))) : null;
}

// ----------------------------------------------------------------------------- one take
/** What the page shows of the take is patched around the player, which is never built again while the take is the same. */
function renderReview(job, take) {
  const key = [job.id, take.n, take.file && take.file.url, job.guide && job.guide.url, S.fps, take.failed ? `failed:${take.error}` : ""].join("|");
  if (S.reviewKey !== key) {
    resetPane();
    S.reviewKey = key;
    buildReview(job, take);
  }
  const m = modelJob(job);
  const turned = isTurned(takeKey(job, take));
  redraw(S.rev.right, [known(takeKey(job, take)), known(`job:${job.id}`), take, turned, turned && [...S.turning.why], S.noting, m && m.refs, job.prompt && job.prompt.v, arr(job.shots).map((id) => known(`shot:${id}`))], () => rightView(job, take, m));
  S.rev.gemini.hidden = turned;
  renderBar(job, take);
}

function buildReview(job, take) {
  delete S.detail.dataset.sig;
  const R = { right: h("div", {}), gemini: h("div", {}), t: 0 };
  S.rev = R;
  // the times go to that place in the player, when there is one
  const playable = !take.failed && playableVideo(take.file);
  const film = arr(S.ctx.data && S.ctx.data.films).find((f) => f.id === S.film);
  const goes = film && film.review_arrivals && isIn(takeKey(job, take), "waits");
  R.reports = reportsBlock(S.ctx, takeKey(job, take), { title: "What Gemini sees", seek: playable ? (t) => S && S.player && S.player.seek(t) : null, none: goes ? `${GOES_ON}: a take you add or run is uploaded to Google for Gemini's facts by itself.` : "" });
  add(R.gemini, R.reports.el);
  let left;
  if (take.failed) left = h("div", { class: "pic-none" }, h("p", { class: "red" }, take.error || "This take failed.")); // the desk's one sentence, nothing of the provider's reply
  else if (playable) {
    const guide = playableVideo(job.guide) ? job.guide : null;
    S.player = buildPlayer({ takeUrl: take.file.url, guideUrl: guide ? guide.url : null, fps: S.fps, onTick: (t) => {
      if (Math.floor(t) === Math.floor(R.t)) { R.t = t; return; }
      R.t = t;
      if (R.noteBtn) relabel(R.noteBtn, act("note", `Note at ${mmss(t)}`));
    } });
    left = S.player.el;
  } else left = h("div", { class: "pic-none" }, h("p", {}, "This take has no video on disk."), take.file && take.file.name ? h("p", { class: "faint small" }, take.file.name) : null);
  add(clear(S.detail), columns(left, h("div", {}, R.right, R.gemini, testsFold())));
}

const mmss = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;

function rightView(job, take, m) {
  const key = takeKey(job, take);
  const w = take.made_with;
  const now = new Set(arr(m && m.refs).map((r) => r.ref));
  const pictures = arr(w && w.refs).map((r) => {
    const e = entryOf(r.id);
    const f = e && e.file;
    return f && f.exists ? [sign("picture", `${pictureName(e)}${now.has(r.id) ? "" : ", an earlier picture"}`), () => (f.kind === "image" ? lightbox([f], 0) : openFile(f, S.project)), "As this take was given it"] : null;
  });
  const prompt = w && w.prompt && arr(job.prompt ? job.prompt.versions : job.earlier).find((x) => x.v === w.prompt);
  const head = [
    nameHead(S.ctx, key, (name) => ({ op: "take.name", id: job.id, n: take.n, name }), h("a", { href: jobHref(S.ctx, "shots", job), title: titleOf(`job:${job.id}`) }, numberOf(`job:${job.id}`))),
    links(["Shows", refList(arr(w ? w.shots : job.shots).map((id) => `shot:${id}`), (k) => `${hrefOf("storyboard", job.scene)}/${enc(k.slice(5))}`)],
      ["Was sent", [pictures, prompt && prompt.file ? [sign("prompt", w.prompt === (job.prompt || {}).v ? "The run's prompt" : "An earlier prompt"), () => openFile(prompt.file, S.project), !job.prompt ? "The run has none in use now" : w.prompt === job.prompt.v ? "The prompt the run has now" : `The run has ${job.prompt.v} now`]
        : take.own_prompt ? [sign("prompt", "Its own prompt"), () => openFile(take.own_prompt, S.project), "As it was changed in ComfyUI"] : null]],
      ["Plays in", isIn(key, "in_cut") ? [[sign("cut", "The cut"), hrefOf("cut", job.scene)]] : []]),
    takesOfShots(S.data.jobs, job).length > 1 ? h("p", {}, h("a", { class: "btn small", href: compareHref(S.ctx, job) }, "Compare it with the other takes")) : null];
  if (isTurned(key)) return h("div", {}, head, wrongView(job, take));
  const mine = arr(take.notes).filter((n) => n.by !== "claude");
  const theirs = arr(take.notes).filter((n) => n.by === "claude");
  const target = w && w.target ? w.target : job.target;
  const f = take.file;
  return h("div", {}, head,
    props(S.ctx, key, [
      { key: "model", node: h("div", { class: "props-say" }, w && w.own ? ["Your own video", fmt.date(take.date), take.usd ? fmt.money(take.usd) : ""].filter(Boolean).join(", ") : [MODELS[target] || target, w && w.by_hand ? "by hand in ComfyUI" : "", fmt.date(take.date), take.usd ? fmt.money(take.usd) : "free"].filter(Boolean).join(", ")) },
      arr(take.symptoms).length ? { key: "wrong", node: h("div", { class: "props-say" }, take.symptoms.map(wrongWords).join(", ")) } : null,
      routes(job, take).length ? { key: "route", node: h("div", { class: "row wrap" }, routes(job, take)) } : null]),
    h("h2", {}, "Your notes"),
    S.noting ? noteBox(job, take) : null,
    mine.length ? mine.map(noteRow) : S.noting ? null : h("p", { class: "muted" }, S.player ? "None yet. Pause where something happens and press Note: it is pinned to that moment." : "None yet."),
    theirs.length || (take.log && take.log.logged !== false) || (f && f.name) ? h("details", { class: "fold-p", open: S.openLog, on: { toggle: (e) => { if (e.target === e.currentTarget && S) S.openLog = e.currentTarget.open; } } }, h("summary", {}, "Everything logged"),
      f && f.name ? h("p", { class: "small muted" }, `${f.path || f.name}${f.bytes ? `, ${fmt.bytes(f.bytes)}` : ""}${take.request_id ? `, request ${take.request_id}` : ""}`) : null,
      theirs.map(noteRow), take.log ? [loggedView(take.log), recordedView(take.log)] : null) : null);
}

/** Where what was wrong is mended, each place once. */
function routes(job, take) {
  const film = S.film || job.film || null;
  const seen = new Map();
  for (const r of arr(take.route)) {
    for (const place of arr(r.points_at).length ? r.points_at : [null]) {
      const href = routeHref(S.project, film, r, place);
      if (!seen.has(href)) seen.set(href, h("a", { class: "chip", href, title: say(r.where || r.first, job.scene) }, routeWords(r, place)));
    }
  }
  return [...seen.values()];
}

const noteRow = (n) => h("div", { class: "st-note" },
  typeof n.t === "number" ? button(mmss(n.t), { kind: "small", title: "Go to this moment", onClick: () => S.player && S.player.seek(n.t) }) : null,
  h("div", { class: "rev-text" }, say(n.text)),
  h("div", { class: "small faint" }, [n.by === "claude" ? "Claude" : "You", n.date ? fmt.datetime(n.date) : ""].filter(Boolean).join(", ")));

/** The note being written, pinned to the moment the player stood at. */
function noteBox(job, take) {
  const at = S.noting.t;
  const area = h("textarea", { class: "textarea", rows: 3, placeholder: "What you see here", dataset: { key: `note:${job.id}/${take.n}`, kept: "" }, attrs: { "aria-label": "Your note" } });
  const typed = typedKey("note", job, take);
  area.value = (held(typed) || {}).text || "";
  area.addEventListener("input", () => hold(typed, area.value.trim() ? { text: area.value, t: at } : null));
  const drop = () => { letGo(typed); S.noting = null; render(); };
  const send = async () => {
    const text = area.value.trim();
    if (!text) return area.focus();
    const res = await attempt(() => api.takeNote(S.project, { job: job.id, take: take.n, text, ...(at === null ? {} : { t: at }) }));
    if (!res || !S) return undefined;
    letGo(typed);
    S.noting = null;
    note("Your note is on the take.");
    return afterWrite(S.project);
  };
  area.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
    if (e.key === "Escape") { e.stopPropagation(); drop(); }
  });
  return h("div", { class: "note-new" }, at === null ? null : h("div", { class: "small muted" }, `At ${mmss(at)}`), area,
    h("div", { class: "row" }, button(act("note", "Add the note"), { small: true, onClick: send }), button(act("cancel"), { small: true, kind: "ghost", onClick: drop })));
}

function startNote(job, take) {
  const p = S.player;
  if (p) p.pause();
  S.noting = { t: p ? Math.round(p.time() * 100) / 100 : null };
  S.turning = null;
  render();
  const area = S.rev && S.rev.right.querySelector(".note-new textarea");
  if (area) area.focus();
}

/** Why the take is not the one: what is wrong with it, by one press each, and in the director's words. */
function wrongView(job, take) {
  const T = S.turning;
  const area = h("textarea", { class: "textarea", rows: 5, placeholder: "What should be different. It is carried into the next prompt.", dataset: { key: `wrong:${T.key}`, kept: "" }, attrs: { "aria-label": "In your words" } });
  area.value = area.defaultValue = T.text;
  const keep = () => hold(typedKey("wrong", job, take), { text: T.text, why: [...T.why] });
  area.addEventListener("input", () => { T.text = area.value; keep(); });
  return [h("h2", {}, "What is wrong with it?"),
    h("div", { class: "wrong", attrs: { role: "group", "aria-label": "What is wrong with it" } }, S.symptoms.map((x) => h("button", { type: "button", title: x.label, dataset: { key: `w:${x.key}` }, attrs: { "aria-pressed": T.why.has(x.key) ? "true" : "false" },
      on: { click: (e) => { if (T.why.has(x.key)) T.why.delete(x.key); else T.why.add(x.key); e.currentTarget.setAttribute("aria-pressed", String(T.why.has(x.key))); keep(); } } }, wrongWords(x.key)))),
    h("h2", {}, "In your words"), area];
}

function turnDown(job, take) {
  if (S.player) S.player.pause();
  S.noting = null;
  const mine = arr(take.notes).filter((n) => n.by !== "claude").map((n) => `${typeof n.t === "number" ? `${mmss(n.t)} ` : ""}${n.text}`);
  S.turning = { key: takeKey(job, take), why: new Set(arr(take.symptoms)), text: mine.join("\n") };
  render();
}

/** One press sets it aside; what is wrong with it can be said after. */
const asideNow = (job, take) => decide(job, take, (project) => setTakeAside(project, job.id, take.n), "is set aside", [button(act("note", "Say what is wrong"), { small: true, onClick: () => { note(null); if (S) turnDown(job, take); } })]);

/** Set aside with its reasons; `again`: Claude rewrites the prompt with them, shown on the run when it is done. */
async function setAside(job, take, again) {
  const T = S.turning;
  const text = T.text.trim();
  const why = [...T.why];
  if (again && !text && !why.length) return void toast("Say what is wrong first: press what it is, or write it.", "error");
  const had = arr(take.notes).some((n) => n.by !== "claude" && text.includes(n.text)) && text.split("\n").length === arr(take.notes).filter((n) => n.by !== "claude").length;
  const done = await decide(job, take, (project) => setTakeAside(project, job.id, take.n, had ? "" : text, why), "is set aside");
  if (!done || !S) return undefined;
  letGo(typedKey("wrong", job, take));
  S.turning = null;
  if (!again) return render();
  const ctx = S.ctx;
  awaitRewrite(S.project, job);
  ctx.discuss("project", "The world's conversation", { mode: "do", send: true, text: [
    `Write a new version of the prompt of job ${job.id} for its next take. I set take ${take.n} aside${why.length ? `: ${why.map(wrongWords).join(", ").toLowerCase()}` : ""}.`,
    text ? `In my words: "${text}"` : "",
    "Change only what mends that and keep the rest word for word. When the cause is a picture, a shot or a length and not the words, say which one and what to do about it. Start nothing."].filter(Boolean).join("\n") });
  ctx.navigate(jobHref(ctx, "shots", job));
  return undefined;
}

/** The director's own video as the next take of the run that is open here. */
const ownOther = (job) => ({ label: "Use my own video", key: "own", title: "A video made anywhere becomes this run's next take", onClick: () => openOwnVideo(S.ctx, job, () => S && S.ctx.refreshAll()) });

function renderBar(job, take) {
  const key = takeKey(job, take);
  const is = stateOf(key);
  const turned = isTurned(key);
  const rest = S.data.jobs.filter((j) => j.on_ladder || j.id === job.id).flatMap((j) => j.takes.map((t) => ({ job: j, take: t }))).filter((x) => isIn(takeKey(x.job, x.take), "waits") && takeKey(x.job, x.take) !== key);
  const sig = JSON.stringify([known(key), turned, rest.map((x) => takeKey(x.job, x.take)), takesOfShots(S.data.jobs, job).length]);
  if (sig === S.barSig) return;
  S.barSig = sig;
  const run = { label: act("new", "New take"), title: "Opens its run, with the prompt and pictures it has now. You start it there.", href: jobHref(S.ctx, "shots", job) };
  if (turned) {
    setBar({ state: is === "aside" ? "Set aside already." : "", main: { label: act("write_ai", "Have Claude fix the prompt"), title: "Claude rewrites the prompt with what you say here. You start the run.", onClick: () => setAside(job, take, true) },
      others: [{ label: act("cancel", "Back"), kind: "ghost", onClick: () => { letGo(typedKey("wrong", job, take)); S.turning = null; render(); } }, { label: act("save", "Save what is wrong"), onClick: () => setAside(job, take, false) }] });
    return;
  }
  const pin = { label: act("note", S.player ? `Note at ${mmss(S.rev.t)}` : "Write a note"), key: "note", onClick: () => startNote(job, take) };
  const no = { label: act("aside"), title: "Key: R", onClick: () => asideNow(job, take) };
  const use = { label: act("use"), title: "Key: A", onClick: () => approve(job, take) };
  const next = rest[0] ? { label: act("watch", "Next one that waits"), href: takeHash(rest[0].job, rest[0].take.n), title: inWords(takeKey(rest[0].job, rest[0].take)) } : null;
  const state = stateSays(key);
  const spec = is === "failed" ? { state, main: run }
    : is === "in_cut" ? { state, main: next || { label: act("open", "Open the cut"), href: hrefOf("cut", job.scene) }, others: [pin, no] }
      : is === "waits" ? { state, main: use, others: [pin, no] }
        : is === "aside" ? { state, main: next || run, others: [next ? run : pin, use] }
          : { state, main: next || use, others: next ? [use, no] : [pin, no] };
  const f = take.file;
  setBar({ ...spec, what: titleOf(key), more: [
    spec.main === run ? null : [run.label, () => S.ctx.navigate(run.href)],
    arr(spec.others).includes(pin) ? null : [act("note", "Write a note"), pin.onClick],
    f && f.exists ? [act("check_gemini"), () => openRun(S.ctx, { kind: "review", item: key, label: titleOf(key) })] : null,
    [act("upload", "Use my own video"), ownOther(job).onClick],
    is === "aside" ? [act("write_ai", "Have Claude fix the prompt"), () => turnDown(job, take)] : null,
    f && f.exists && f.url ? [act("export", "Save the file"), () => { const a = h("a", { href: f.url, download: f.name }); document.body.appendChild(a); a.click(); a.remove(); }] : null,
    [act("note", "Write what worked in the take log"), () => openCall(job, take)],
    activityItem(S.ctx, key, titleOf(key)),
    removeItem(S.ctx, "take", key, { op: "take.remove", id: job.id, n: take.n }, jobHref(S.ctx, "pick", job), spentStays([take]))] });
  S.rev.noteBtn = [...document.querySelectorAll("#bar [data-key]")].find((x) => x.dataset.key === "bar:note") || null;
}

function loggedView(log) {
  if (!log || log.logged === false) return null;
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
  if (!has) return null;
  const dl = h("dl", { class: "kv" });
  if (log.win) add(dl, h("dt", {}, "Worked"), h("dd", { class: "rev-text" }, log.win));
  if (log.fail) add(dl, h("dt", {}, "Did not"), h("dd", { class: "rev-text" }, log.fail));
  if (log.verdict) add(dl, h("dt", {}, "Verdict"), h("dd", { class: "rev-text" }, log.verdict));
  if (log.passed) add(dl, h("dt", {}, "Test"), h("dd", {}, "Marked passed"));
  if (log.judged) add(dl, h("dt", {}, "Recorded"), h("dd", {}, fmt.date(log.judged)));
  return h("div", { class: "rev-recorded" }, dl);
}

// ----------------------------------------------------------------------------- the director's writes
/** WIN and FAIL apart from a verdict: what worked in a take that is rejected, or the other way round. */
function openCall(job, take) {
  const project = S.project;
  const win = h("textarea", { class: "textarea", rows: 3 });
  const fail = h("textarea", { class: "textarea", rows: 3 });
  let busy = false;
  modal({
    title: `The take log: ${titleOf(takeKey(job, take))}`,
    body: [
      h("p", { class: "muted" }, "Claude reads it before it writes the next prompt. It picks nothing."),
      field("What worked", win), field("What did not", fail)],
    actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("note", "Save to the take log"), kind: "primary", onClick: async (close) => {
      const body = { job: job.id, take: take.n };
      if (win.value.trim()) body.win = win.value.trim();
      if (fail.value.trim()) body.fail = fail.value.trim();
      if (busy) return;
      if (!body.win && !body.fail) return void toast("Both boxes are empty, so nothing was saved.");
      busy = true;
      const ok = await attempt(() => api.takeJudge(project, body), "Saved to the take log.");
      busy = false;
      if (!ok) return;
      close();
      await afterWrite(project);
    } }],
  });
}

/** A verdict: sent, the page redrawn, and said over the bar with its Undo. -> the server's answer, or null. */
async function decide(job, take, ask, words, acts = []) {
  const project = S.project;
  const ctx = S.ctx;
  if (S.deciding) return null;
  S.deciding = true;
  let res = null;
  try {
    res = await ask(project);
  } finally {
    if (S) S.deciding = false;
  }
  if (!res) return null;
  await afterWrite(project);
  const said = arr(res.notices).filter((x) => typeof x === "string" && x.trim()).map((x) => say(x, job.scene));
  note([h("b", {}, `${titleOf(takeKey(job, take))} ${words}.`), said.length ? ` ${said.join(" ")}` : ""], [...acts, undoButton(ctx, res.change, () => afterWrite(project))]);
  return res;
}

const approve = (job, take, words) => decide(job, take, (project) => approveTake(project, job.id, take.n, words), "is in the cut");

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
  const takeCap = guide ? h("div", { class: "rev-vcap" }, "The take") : null;
  const guideCap = guide ? h("div", { class: "rev-vcap" }, "The guide") : null;

  const duration = () => (Number.isFinite(take.duration) ? take.duration : 0);

  // ---- controls
  const playBtn = button(act("play"), { small: true, onClick: () => toggle() });
  const backBtn = button(act("frame_back"), { small: true, onClick: () => step(-1) });
  const fwdBtn = button(act("frame_forward"), { small: true, onClick: () => step(1) });
  const range = h("input", { class: "rev-scrub", type: "range", min: 0, max: 0, step: "any", value: 0, attrs: { "aria-label": "Position in the take" } });
  const timeEl = h("span", { class: "rev-time mono" }, `${fmt.tc(0)} / ${fmt.tc(0)}`);
  const speedBtns = SPEEDS.map((r) => button(`${r}x`, { small: true, onClick: () => setRate(r) }));
  const loopBtn = button(act("loop", "Loop: off"), { small: true, onClick: () => setLoop(!take.loop) });
  const soundOptions = guide ? [["take", "The take"], ["guide", "The guide"], ["none", "None"]] : [["take", "The take"], ["none", "None"]];
  const soundBtns = soundOptions.map(([id, label]) => button(label, { small: true, onClick: () => setSound(id) }));

  const reflect = () => {
    SPEEDS.forEach((r, i) => speedBtns[i].setAttribute("aria-pressed", String(r === rate)));
    soundOptions.forEach(([id], i) => soundBtns[i].setAttribute("aria-pressed", String(id === sound)));
    loopBtn.setAttribute("aria-pressed", String(take.loop));
    loopBtn.textContent = take.loop ? "Loop: on" : "Loop: off";
    relabel(playBtn, act(take.paused ? "play" : "pause"));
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
    if (takeCap) takeCap.textContent = `The take, ${fmt.tc(duration())}${size}`;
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
      h("div", { class: "row rev-scrubrow" }, playBtn, range, timeEl),
      h("div", { class: "row wrap rev-opts", title: "Space plays, left and right step a frame, comma and full stop change speed. A uses the take, R turns it down, N and P go to the next and previous one" },
        h("div", { class: "rev-opt rev-seg" }, backBtn, fwdBtn),
        h("div", { class: "rev-opt" }, h("span", { class: "faint small" }, "Speed"), h("div", { class: "rev-seg", attrs: { role: "group", "aria-label": "Speed" } }, speedBtns)),
        h("div", { class: "rev-opt" }, loopBtn),
        h("div", { class: "rev-opt" }, h("span", { class: "faint small" }, "Sound"), h("div", { class: "rev-seg", attrs: { role: "group", "aria-label": "Sound" } }, soundBtns)))));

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
