// barsheet: a version of a take, the right half of Shoot (shoot.js): which one is shown (the select at its head), the player, the
// director's notes and Gemini's facts, and as it was sent; for the version nothing was made of yet, what would make it and what
// changed since the last video. Also versions side by side (compare.js) and a logged test. "Say what is wrong" stands under the
// player, and "Have Claude fix the prompt" carries it into the prompt beside it. The player is never built again while the
// version is the same.

import { LINKS, KINDS, STATES } from "../schema.js";
import { held, hold, letGo } from "../kept.js";
import { api } from "../api.js";
import { h, add, clear, fmt, button, field, toast, attempt, modal, promptDialog, isTyping, lightbox, moreMenu, openFile, errorText } from "../ui.js";
import { act, sign, relabel, byAi } from "../icons.js";
import { activityItem } from "../activity.js";
import { reportsBlock } from "../panels.js";
import { openRun } from "../runs.js";
import { GOES_ON } from "../arrivals.js";
import { jobHref } from "../place.js";
import { S, afterWrite, redrawPage, hrefOf, modelJob, entryOf } from "../shootstate.js";
import { approveTake, setTakeAside, useVersion, routeHref, routeWords } from "../verdicts.js";
import { setBar, note, undoButton, briefMessage } from "../bar.js";
import { redraw, props, nameHead, links, refList, plainHead, columns } from "../thing.js";
import { isIn, stateWords } from "../kinds.js";
import { titleOf, inWords, numberOf, nameOf, known, say } from "../names.js";
import { MODELS } from "../words.js";
import { removeItem, spentStays } from "../things.js";
import { compareView, compareHref, firstBeside, layoutsOf, takesOfShots } from "./compare.js";
import { awaitRewrite } from "./run.js";
import { costWords } from "../takebar.js";
import { formDirty, promptMoved, loraWords, ROLE_WORDS } from "../takeform.js";
import { ai, isWriter, writerOf } from "../models.js";

const SPEEDS = [0.25, 0.5, 1];
const DRIFT_S = 0.25; // while playing, the guide is re-seeked only past this; play, pause, seek and rate change resync exactly

const enc = encodeURIComponent;
const arr = (x) => (Array.isArray(x) ? x : []);

function asText(x) {
  return typeof x === "string" ? x : JSON.stringify(x);
}

function playableVideo(file) {
  return !!file && file.kind === "video" && file.exists && !!file.url;
}

function bullets(items) {
  return h("ul", { class: "rev-bullets" }, items.map((i) => h("li", {}, asText(i))));
}

// ----------------------------------------------------------------------------- the version's part of the page's state
export const takeState = () => ({
  symptoms: [],
  noting: null, // {t}: a note being written, at that moment
  turning: null, // {key, why, text}: the version being set aside, and what for
  openLog: false,
  openSent: false,
  compare: null, // {key, view}: the versions side by side, while they are what is shown
  compared: new Map(), // job id -> the versions last chosen there
  cameFrom: null, // the version last looked at: the one the comparison begins with
  reviewKey: null,
  rev: null,
  player: null,
});

/** Another version, or none, is shown. */
export function closeTakePart() {
  destroyPlayer();
  S.compare = null;
  S.reviewKey = null;
  S.rev = null;
}

/** Words begun on this version and left there are open again. */
export function takeUp(job, take) {
  if (S.noting || S.turning) return;
  const left = held(typedKey("note", job, take));
  if (left) S.noting = { t: left.t };
  const wrong = held(typedKey("wrong", job, take));
  if (wrong) S.turning = { key: takeKey(job, take), why: new Set(arr(wrong.why)), text: wrong.text || "" };
}

/** A and R: the version on the page is marked final, or set aside. false: versions side by side have their own. */
export function rule(verdict) {
  if (!S || !S.sel || S.sel.kind === "compare") return false;
  const { job, take } = S.sel;
  if (S.sel.kind !== "job" || !take || take.failed) return "There is no video here to choose.";
  if (verdict === "approve") { const { off } = finalPress(job, take); if (off) return off; approve(job, take); }
  else if (!isTurned(takeKey(job, take))) asideNow(job, take);
  return null;
}

// ----------------------------------------------------------------------------- what is selected
const WRONG = { identity: "Face or costume", place: "Place", look: "Light or colour", voice: "Voice", acting: "Acting", staging: "Position", camera: "Camera", missing: "Something missing", pacing: "Timing", artefact: "Glitch", sound: "Sound", other: "Other" };
const wrongWords = (key) => WRONG[key] || (S.symptoms.find((x) => x.key === key) || {}).label || key;
const takeKey = (job, take) => `take:${job.id}/${take.n}`;
const typedKey = (what, job, take) => `${S.project}|${what}:${job.id}/${take.n}`;
const isTurned = (take) => S.turning && S.turning.key === take;

/** A test of the log that belongs to no take of the film. */
export function showTest(log, tests) {
  redraw(S.detail, ["test", log, S.data.tests.length], () => columns(h("div", {}, plainHead(`Test ${log.job}, ${log.take}`),
    h("p", { class: "muted" }, "It was logged outside the film's takes, so there is no video here and nothing to choose."), loggedView(log), recordedView(log), tests)));
  setBar(null);
}

// ----------------------------------------------------------------------------- which version
/** Where a version stands: "current, no video yet", "video, previous". */
function versionWords(job, v) {
  const key = `take:${job.id}/${v.take}`;
  const state = v.take === null ? "" : stateWords(key);
  return [v.current ? "current" : "", v.video ? "video" : isIn(key, "failed") ? "" : "no video yet", state].filter(Boolean).join(", ");
}

/** The select that chooses the version, and what can be done with that one alone. */
export function paintVersions(job, take) {
  const rows = [...arr(job.versions)].reverse();
  const now = take ? take.n : null;
  redraw(S.versionHost, [job.id, now, rows, take && known(takeKey(job, take)), take && take.file && take.file.exists, layoutsOf(S.data, job).map((x) => x.file.url)], () => {
    const sel = h("select", { class: "select", dataset: { key: "version" }, attrs: { "aria-label": KINDS.take.word } },
      rows.map((v) => h("option", { value: v.take === null ? "" : String(v.take) }, `${KINDS.take.word} ${v.n}, ${versionWords(job, v)}`)));
    sel.value = now === null ? "" : String(now);
    sel.addEventListener("change", () => S.ctx.navigate(jobHref(S.ctx, job, sel.value === "" ? rows.find((v) => v.take === null).n : Number(sel.value))));
    return h("div", { class: "tk-version" }, h("label", {}, KINDS.take.word, sel), sideBySide(job, take), moreMenu("this version", versionMore(job, take)));
  });
}

/** The version nothing was made of yet: what would make it, and what changed since the last video. */
export function showNoTake(job) {
  if (S.reviewKey !== null) closeTakePart();
  const own = job.target === "own";
  const made = arr(job.versions).findLast((v) => v.video);
  const since = arr(job.changed_since);
  redraw(S.takeHost, ["none", job.id, job.target, costWords(job), since, made && made.n], () => h("div", {},
    h("div", { class: "pic-none" }, h("p", {}, "This version has no video yet"), h("p", { class: "muted small" }, own ? "Your video is watched here." : `${costWords(job)}.`)),
    made && since.length ? h("div", { class: "tk-since" }, h("h2", {}, `Changed since ${KINDS.take.word} ${made.n}:`), h("ul", {}, since.map((x) => h("li", {}, x)))) : null));
}

/** The version shown beside its scene's blockout, or its pre-vis when there is no blockout, and the reference video; the page there has all of them. */
function sideBySide(job, take) {
  const laid = layoutsOf(S.data, job);
  const off = !take || take.failed || !playableVideo(take.file) ? "This version has no video on this PC." : laid.length ? "" : "It has no reference video, no pre-vis and no blockout on this PC.";
  return button(act("beside_clip"), { small: true, disabled: Boolean(off), title: off || "This version beside the reference video and the blockout or the pre-vis of its scene, shot by shot",
    onClick: () => { S.compared.set(job.id, [...firstBeside(laid), `${job.id}/${take.n}`]); S.ctx.navigate(compareHref(S.ctx, job)); } });
}

/** The page of the versions side by side, opened on versions: what was last shown there may have been one of them and the blockout. */
function compareVersions(job) {
  if (arr(S.compared.get(job.id)).filter((id) => id.includes("/")).length < 2) S.compared.delete(job.id);
  S.ctx.navigate(compareHref(S.ctx, job));
}

/** The versions of these shots side by side, over the whole page. */
export function showCompare(job) {
  setBar({ state: "Space plays them together.", main: { label: act("open", "One Version at a Time"), href: jobHref(S.ctx, job) } });
  if (S.compare && S.compare.key === job.id) return S.compare.view.update(S.data, job);
  closeTakePart();
  const view = compareView({
    ctx: S.ctx, data: S.data, job, fps: S.fps,
    chosen: S.compared.get(job.id) || (S.cameFrom && S.cameFrom.job === job.id ? [`${job.id}/${S.cameFrom.n}`] : null),
    onChoose: (ids) => S.compared.set(job.id, ids),
    rule: (verdict, j, take, note) => (verdict === "approve" ? approve(j, take, note) : decide(j, take, (project) => setTakeAside(project, j.id, take.n, note), `is ${ASIDE()}`)),
  });
  S.compare = { key: job.id, view };
  S.player = view.player;
  return add(clear(S.detail), view.el);
}

// ----------------------------------------------------------------------------- one version
/** What the page shows of the version is patched around the player, which is never built again while the version is the same. */
export function showTake(job, take) {
  const key = [job.id, take.n, take.file && take.file.url, job.guide && job.guide.url, S.fps, take.failed ? `failed:${take.error}` : ""].join("|");
  if (S.reviewKey !== key) {
    closeTakePart();
    S.reviewKey = key;
    buildReview(job, take);
  }
  const m = modelJob(job);
  const turned = isTurned(takeKey(job, take));
  redraw(S.rev.right, [known(takeKey(job, take)), known(`job:${job.id}`), take, newsOf(job, take), turned, turned && [...S.turning.why], S.noting, m && m.refs, job.target, job.prompt && [job.prompt.v, job.prompt.versions.length], arr(job.shots).map((id) => known(`shot:${id}`))], () => factsView(job, take, m));
  redraw(S.rev.name, [known(takeKey(job, take))], () => h("div", {}, nameHead(S.ctx, takeKey(job, take), (name) => ({ op: "take.name", id: job.id, n: take.n, name }))));
  S.rev.gemini.hidden = turned;
}

function buildReview(job, take) {
  delete S.takeHost.dataset.sig;
  const R = { name: h("div", {}), right: h("div", {}), gemini: h("div", {}), t: 0 };
  S.rev = R;
  // the times go to that place in the player, when there is one
  const playable = !take.failed && playableVideo(take.file);
  const film = arr(S.ctx.data && S.ctx.data.films).find((f) => f.id === S.film);
  const goes = film && film.review_arrivals && isIn(takeKey(job, take), "waits");
  R.reports = reportsBlock(S.ctx, takeKey(job, take), { title: "What Gemini sees", seek: playable ? (t) => S && S.player && S.player.seek(t) : null, none: goes ? `${GOES_ON}: a version you add or make is uploaded to Google for Gemini's facts by itself.` : "" });
  add(R.gemini, R.reports.el);
  let watch;
  if (take.failed) watch = h("div", { class: "pic-none" }, h("p", { class: "red" }, take.error || "Nothing was made: it failed.")); // the desk's one sentence, nothing of the provider's reply
  else if (playable) {
    const guide = playableVideo(job.guide) ? job.guide : null;
    S.player = buildPlayer({ takeUrl: take.file.url, guideUrl: guide ? guide.url : null, fps: S.fps, onTick: (t) => {
      if (Math.floor(t) === Math.floor(R.t)) { R.t = t; return; }
      R.t = t;
      if (R.noteBtn) relabel(R.noteBtn, act("note", `Note at ${mmss(t)}`));
    } });
    watch = S.player.el;
  } else watch = h("div", { class: "pic-none" }, h("p", {}, "This version has no video on disk."), take.file && take.file.name ? h("p", { class: "faint small" }, take.file.name) : null);
  add(clear(S.takeHost), R.name, watch, R.right, R.gemini);
}

const mmss = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;

/** What was changed on the take since its newest video was made; "" at any other version. */
function newsOf(job, take) {
  const made = arr(job.versions).findLast((v) => v.video);
  const since = arr(job.changed_since);
  return made && made.take === take.n && since.length ? `Changed since this was made: ${since.join(", ")}.` : "";
}

/** What was said about the version, and what it was made from. */
function factsView(job, take, m) {
  const key = takeKey(job, take);
  const w = take.made_with;
  const run = job.rehearses && S.data.jobs.find((j) => j.id === job.rehearses);
  const news = newsOf(job, take);
  const head = [
    news ? h("p", { class: "tk-news" }, news) : null,
    links([LINKS.take.shot, refList(arr(w ? w.shots : job.shots).map((id) => `shot:${id}`), (k) => `${hrefOf("storyboard", job.scene)}/${enc(k.slice(5))}`)],
      [LINKS.take.cut, isIn(key, "in_cut") ? [[sign("cut", "The cut"), hrefOf("cut", job.scene)]] : []]),
    run && !take.failed ? h("div", { class: "row wrap" },
      button(byAi(act("ask", "Say What to Change")), { small: true, title: `${ai()} changes the shots, their acting or the wording. You start the next one.`, onClick: () => tellRehearsal(job, take, run) }),
      button(byAi(act("open", `Take It to ${numberOf(`job:${run.id}`)}`)), { small: true, title: `${ai()} brings that take's prompt up to what the rehearsal settled. You start it there.`, onClick: () => carryOver(job, take, run) })) : null];
  if (isTurned(key)) return h("div", {}, head, wrongView(job, take));
  const mine = arr(take.notes).filter((n) => !isWriter(n.by));
  const theirs = arr(take.notes).filter((n) => isWriter(n.by));
  const f = take.file;
  S.rev.noteBtn = S.noting || take.failed ? null : button(act("note", S.player ? `Note at ${mmss(S.rev.t)}` : "Write a Note"), { small: true, onClick: () => startNote(job, take) });
  return h("div", {}, head,
    arr(take.symptoms).length || routes(job, take).length ? props(S.ctx, key, [
      arr(take.symptoms).length ? { key: "wrong", node: h("div", { class: "props-say" }, take.symptoms.map(wrongWords).join(", ")) } : null,
      routes(job, take).length ? { key: "route", node: h("div", { class: "row wrap" }, routes(job, take)) } : null]) : null,
    h("div", { class: "row" }, h("h2", {}, "Your notes"), h("span", { class: "spacer" }), S.rev.noteBtn),
    S.noting ? noteBox(job, take) : null,
    mine.length ? mine.map(noteRow) : S.noting ? null : h("p", { class: "muted" }, S.player ? "None yet. Pause where something happens and press Note: it is pinned to that moment." : "None yet."),
    sentView(job, take, m),
    theirs.length || (take.log && take.log.logged !== false) || (f && f.name) ? h("details", { class: "fold-p", open: S.openLog, on: { toggle: (e) => { if (e.target === e.currentTarget && S) S.openLog = e.currentTarget.open; } } }, h("summary", {}, "Everything logged"),
      f && f.name ? h("p", { class: "small muted" }, `${f.path || f.name}${f.bytes ? `, ${fmt.bytes(f.bytes)}` : ""}${take.request_id ? `, request ${take.request_id}` : ""}`) : null,
      theirs.map(noteRow), take.log ? [loggedView(take.log), recordedView(take.log)] : null) : null);
}

/** The prompt a version was made with, among those the take has; null when it is not one of them. */
const promptOf = (job, take) => { const w = take.made_with; return (w && w.prompt && arr(job.prompt ? job.prompt.versions : job.earlier).find((x) => x.v === w.prompt)) || null; };

/** Why a version's prompt cannot be put back in use; "" when it can. */
function restoreOff(job, take) {
  const w = take.made_with;
  if (w && w.own) return "It is your own video: no prompt made it.";
  if (take.own_prompt) return "Its prompt was changed in ComfyUI. Read it here, and copy what you want into the prompt.";
  if (!w || !w.prompt) return "It does not say which prompt it was made with.";
  if (job.prompt && job.prompt.v === w.prompt) return "Its prompt is in use already.";
  if (w.target && job.target && w.target !== job.target) return `It was made with ${MODELS[w.target] || w.target}. Choose that model first.`;
  return promptOf(job, take) ? "" : "Its prompt is not among the versions any more.";
}

async function restore(job, take) {
  if (formDirty()) return void note(`${act("update_take").words} first, or ${act("cancel").words}.`);
  const res = await useVersion(S.project, { scope: job.id, kind: "prompt", what: `the prompt of ${titleOf(`job:${job.id}`)}` }, take.made_with.prompt);
  if (res && S) await promptMoved();
}

/** The settings a version recorded, in the order the take's form shows them: [field of the take, its value in words]. */
const SETTING_WORDS = {
  h3_mode: (v) => v,
  h3_size: (v) => v.replace("x", " x "),
  h3_final: (v) => (v ? "Final, slower" : "Draft, quicker"),
  steps: (v) => String(v),
  h3_seed: (v) => String(v),
  h3_loras: (v) => v.map((x) => `${loraWords(x.lora)}, ${x.strength}`).join("; "),
  frames_per_segment: (v) => String(v),
  quality: (v) => v,
  aspect: (v) => v,
  sound: (v) => (v ? "The model makes it" : "Silent"),
};
export const sentSettings = (settings) => Object.entries(SETTING_WORDS).flatMap(([key, words]) => {
  const v = settings ? settings[key] : null;
  return v === null || v === undefined || (Array.isArray(v) && !v.length) ? [] : [[key, words(v)]];
});

/** The version as it was sent: its model, settings, files and prompt, folded, and the press that puts its prompt back in use. */
function sentView(job, take, m) {
  const w = take.made_with;
  const now = new Set(arr(m && m.refs).map((r) => r.ref));
  const files = arr(w && w.refs).map((r) => {
    const e = entryOf(r.id);
    const f = e && e.file;
    const words = [nameOf(`library:${r.id}`), ROLE_WORDS[r.role], now.has(r.id) ? "" : "not attached now"].filter(Boolean).join(", ");
    return h("li", {}, f && f.exists ? h("button", { type: "button", class: "linkish", on: { click: () => (f.kind === "image" ? lightbox([f], 0) : openFile(f, S.project)) } }, words) : words);
  });
  const target = w && w.target;
  const set = sentSettings(w && w.settings);
  const v = promptOf(job, take);
  const file = take.own_prompt || (v && v.file ? (w.then ? { ...v.file, text_url: `${v.file.text_url}&take=${enc(`${job.id}/${take.n}`)}` } : v.file) : null);
  const words = h("div", { class: "tk-sent-prompt" }, file ? "" : h("p", { class: "muted small" }, w && w.own ? "No prompt: it is your own video." : "It does not say which prompt it was made with."));
  let read = false;
  const load = async () => {
    if (read || !file || !file.text_url) return;
    read = true;
    try {
      const got = await api.text(file.text_url);
      add(clear(words), h("p", { class: "rev-text" }, got.text));
    } catch (e) { read = false; add(clear(words), h("p", { class: "red small" }, errorText(e))); }
  };
  if (S.openSent) load();
  const off = restoreOff(job, take);
  const said = (x) => h("div", { class: "props-say" }, x);
  return h("div", { class: "tk-sent" },
    h("details", { class: "fold-p", open: S.openSent, on: { toggle: (e) => { if (e.target !== e.currentTarget || !S) return; S.openSent = e.currentTarget.open; if (S.openSent) load(); } } }, h("summary", {}, "As it was sent"),
      props(S.ctx, takeKey(job, take), [
        { key: "model", node: said([w && w.own ? "Your own video" : MODELS[target] || target, w && w.by_hand ? "by hand in ComfyUI" : "", fmt.date(take.date), take.usd ? fmt.money(take.usd) : w && w.own ? "" : "free"].filter(Boolean).join(", ")) },
        w && w.duration_s ? { key: "duration", of: "job", node: said(`${w.duration_s} s`) } : null,
        w && w.carries ? { key: "context_from", of: "job", node: said(inWords(`take:${w.carries}`)) } : null,
        w && w.again ? { key: "again", label: "Made again", node: said(`Part ${w.again.part} alone${w.again.from ? `; the other parts are those of ${inWords(`take:${job.id}/${w.again.from}`)}` : ""}`) } : null,
        ...set.map(([k, x]) => ({ key: k, of: "job", node: said(x) })),
        set.length || (w && w.own) ? null : { key: "settings", label: "Settings", node: said("Its settings were not recorded.") },
        { key: "refs", of: "job", node: files.length ? h("ol", { class: "tk-files" }, files) : said("No files") },
        { key: "prompt", of: "job", node: words }])),
    h("div", { class: "row" }, button(act("restore_version"), { small: true, disabled: Boolean(off), title: off || "Puts the prompt of this version back in use. The prompt in use now stays among its versions.", onClick: () => restore(job, take) })));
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
  h("div", { class: "small faint" }, [writerOf(n.by) || "You", n.date ? fmt.datetime(n.date) : ""].filter(Boolean).join(", ")));

/** The note being written, pinned to the moment the player stood at. */
function noteBox(job, take) {
  const at = S.noting.t;
  const area = h("textarea", { class: "textarea", rows: 3, placeholder: "What you see here", dataset: { key: `note:${job.id}/${take.n}`, kept: "" }, attrs: { "aria-label": "Your note" } });
  const typed = typedKey("note", job, take);
  area.value = (held(typed) || {}).text || "";
  area.addEventListener("input", () => hold(typed, area.value.trim() ? { text: area.value, t: at } : null));
  const drop = () => { letGo(typed); S.noting = null; redrawPage(); };
  const send = async () => {
    const text = area.value.trim();
    if (!text) return area.focus();
    const res = await attempt(() => api.takeNote(S.project, { job: job.id, take: take.n, text, ...(at === null ? {} : { t: at }) }));
    if (!res || !S) return undefined;
    letGo(typed);
    S.noting = null;
    note("Your note is saved.");
    return afterWrite(S.project);
  };
  area.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
    if (e.key === "Escape") { e.stopPropagation(); drop(); }
  });
  return h("div", { class: "note-new" }, at === null ? null : h("div", { class: "small muted" }, `At ${mmss(at)}`), area,
    h("div", { class: "row" }, button(act("note", "Add the Note"), { small: true, onClick: send }), button(act("cancel"), { small: true, kind: "ghost", onClick: drop })));
}

function startNote(job, take) {
  const p = S.player;
  if (p) p.pause();
  S.noting = { t: p ? Math.round(p.time() * 100) / 100 : null };
  S.turning = null;
  redrawPage();
  const area = S.rev && S.rev.right.querySelector(".note-new textarea");
  if (area) area.focus();
}

/** Why the version is not the one: what is wrong with it, by one press each, and in the director's words. */
function wrongView(job, take) {
  const T = S.turning;
  const area = h("textarea", { class: "textarea", rows: 5, placeholder: "What should be different. It is carried into the next prompt.", dataset: { key: `wrong:${T.key}`, kept: "" }, attrs: { "aria-label": "In your words" } });
  area.value = area.defaultValue = T.text;
  const keep = () => hold(typedKey("wrong", job, take), { text: T.text, why: [...T.why] });
  area.addEventListener("input", () => { T.text = area.value; keep(); });
  return [h("h2", {}, "What is wrong with it?"),
    h("div", { class: "wrong", attrs: { role: "group", "aria-label": "What is wrong with it" } }, S.symptoms.map((x) => h("button", { type: "button", title: x.label, dataset: { key: `w:${x.key}` }, attrs: { "aria-pressed": T.why.has(x.key) ? "true" : "false" },
      on: { click: (e) => { if (T.why.has(x.key)) T.why.delete(x.key); else T.why.add(x.key); e.currentTarget.setAttribute("aria-pressed", String(T.why.has(x.key))); keep(); } } }, wrongWords(x.key)))),
    h("h2", {}, "In your words"), area,
    h("div", { class: "row wrap" }, button(act("save", "Save What Is Wrong"), { small: true, onClick: () => setAside(job, take, false) }),
      button(act("write_ai", `Have ${ai()} Fix the Prompt`), { small: true, title: `Saves it, and ${ai()} rewrites the prompt with what you say here. You start the next video.`, onClick: () => setAside(job, take, true) }),
      button(act("cancel"), { small: true, kind: "ghost", onClick: () => { letGo(typedKey("wrong", job, take)); S.turning = null; redrawPage(); } }))];
}

export function turnDown(job, take) {
  if (S.player) S.player.pause();
  S.noting = null;
  const mine = arr(take.notes).filter((n) => !isWriter(n.by)).map((n) => `${typeof n.t === "number" ? `${mmss(n.t)} ` : ""}${n.text}`);
  S.turning = { key: takeKey(job, take), why: new Set(arr(take.symptoms)), text: mine.join("\n") };
  redrawPage();
}

const ASIDE = () => STATES.take.aside.words;
/** One press sets it aside; what is wrong with it can be said after. */
const asideNow = (job, take) => decide(job, take, (project) => setTakeAside(project, job.id, take.n), `is ${ASIDE()}`, [button(act("note", "Say What Is Wrong"), { small: true, onClick: () => { note(null); if (S) turnDown(job, take); } })]);

/** Set aside with its reasons; `again`: Claude rewrites the prompt with them, shown on the take when it is done. */
async function setAside(job, take, again) {
  const T = S.turning;
  const text = T.text.trim();
  const why = [...T.why];
  if (again && !text && !why.length) return void toast("Say what is wrong first: press what it is, or write it.", "error");
  const had = arr(take.notes).some((n) => !isWriter(n.by) && text.includes(n.text)) && text.split("\n").length === arr(take.notes).filter((n) => !isWriter(n.by)).length;
  const done = await decide(job, take, (project) => setTakeAside(project, job.id, take.n, had ? "" : text, why), `is ${ASIDE()}`);
  if (!done || !S) return undefined;
  letGo(typedKey("wrong", job, take));
  S.turning = null;
  if (!again) return redrawPage();
  const ctx = S.ctx;
  awaitRewrite(S.project, job);
  ctx.discuss("project", "The world's conversation", { mode: "do", send: true, text: [
    `Write a new version of the prompt of take ${job.id} for its next version. I set version ${take.n} aside${why.length ? `: ${why.map(wrongWords).join(", ").toLowerCase()}` : ""}.`,
    text ? `In my words: "${text}"` : "",
    "Change only what mends that and keep the rest word for word. When the cause is a picture, a shot or a length and not the words, say which one and what to do about it. Start nothing."].filter(Boolean).join("\n") });
  return redrawPage(); // the prompt is beside it, and says that Claude is writing
}

const NO_VIDEO = "This version has no video yet.";
/** Why nothing can be said of the version's video; "" when something can. */
const notMade = (take) => (!take ? NO_VIDEO : take.failed ? "Nothing was made: this version failed." : "");

/** Mark Final, on the version shown: why it cannot be pressed now ("" when it can), and the press. */
export function finalPress(job, take) {
  const f = take && take.file;
  const off = notMade(take) || (!f || !f.exists || f.kind !== "video" ? "This version has no video on disk."
    : job.archived ? `This take is archived: ${act("unarchive_take").words} first.` : isIn(takeKey(job, take), "in_cut") ? "It is final already." : "");
  return { off, onClick: () => approve(job, take) };
}

/** Set Aside, on the version shown: this version is not the one. It leaves the cut and For you; the take and its other versions stay. */
export function asidePress(job, take) {
  const off = notMade(take) || (job.archived ? `This take is archived: ${act("unarchive_take").words} first.`
    : isIn(takeKey(job, take), "aside") ? `It is set aside already. ${act("back_to_draft").words}, under More, takes that back.` : "");
  return { off, onClick: () => asideNow(job, take) };
}

/** What a video already made still asks of the director, for the bar's state line; "" when nothing. */
export const asksWords = (job, take) => (take && isIn(takeKey(job, take), "waits") ? `${numberOf(takeKey(job, take))}: ${stateWords(takeKey(job, take))}.` : "");

/** What can be done with the version shown, for More: {what: [words, press, why it is off]}. */
export function versionActs(job, take) {
  const off = notMade(take);
  return {
    compare: [act("compare", "Compare Versions"), () => compareVersions(job), takesOfShots(S.data.jobs, job).length > 1 ? "" : "There are no two videos of these shots to compare yet."],
    wrong: [act("write_ai", "Say What Is Wrong"), () => turnDown(S.sel.job, S.sel.take), off],
    back: [act("back_to_draft"), () => decide(job, take, (project) => attempt(() => api.set(project, { op: "take.draft", job: job.id, n: take.n })), "is back to draft"), off || (isIn(takeKey(job, take), "in_cut", "not_shown", "was_in_cut", "aside") ? "" : "Nothing was said of this version yet: it is a draft.")],
  };
}

/** What the director saw in a rehearsal goes where it belongs: the shots first, when it is they that do not play, else the words. */
async function tellRehearsal(job, take, run) {
  const ctx = S.ctx;
  const said = await promptDialog({ title: "What should change?", label: "What you saw, and what you want instead", multiline: true, required: true, confirmLabel: byAi(act("send", `Send to ${ai()}`)) });
  if (typeof said !== "string") return;
  const notes = arr(take.notes).filter((n) => n.by === "director").map((n) => `- ${typeof n.t === "number" ? `at ${n.t} s: ` : ""}${n.text}`);
  awaitRewrite(S.project, job);
  ctx.discuss("project", "The world's conversation", { mode: "do", send: true, text: `I watched version ${take.n} of take ${job.id}, the H3 rehearsal of take ${run.id}. ${said.trim()}${notes.length ? `\nMy notes on it:\n${notes.join("\n")}` : ""}\n\nDecide which it is: the scene itself (a beat, a shot's action, length, want, change, reaction or pause), or only how the prompt says it. Change the shots first where it is the scene (fp shot set, fp beat), then write a new version of the prompt of take ${job.id} from its brief. Leave take ${run.id} and its own prompt as they are for now. Say in one line each what you changed and why. Start nothing.` });
}

/** The take that is paid for gets what the rehearsal settled. */
function carryOver(job, take, run) {
  const ctx = S.ctx;
  awaitRewrite(S.project, run);
  ctx.discuss("project", "The world's conversation", { mode: "do", send: true, text: `${briefMessage(run.id, run.target)}\nIt was rehearsed: version ${take.n} of take ${job.id}, on this PC. Read the prompt that version was made with${take.made_with && take.made_with.prompt && take.made_with.prompt.v ? ` (${take.made_with.prompt.v})` : ""}: what happens, when and how it is played there is what I settled on. Say the same in this model's own form, and say in one line each what you changed. When its prompt says all of it already, write nothing and say so.` });
  ctx.navigate(jobHref(ctx, run));
}

/** The rest that can be done with one version, beside the select that chooses it. */
function versionMore(job, take) {
  const key = take ? takeKey(job, take) : "";
  const f = take && take.file;
  const none = take ? "" : NO_VIDEO;
  const noFile = none || (f && f.exists && f.url ? "" : "This version has no file on disk.");
  return [
    [act("check_gemini"), () => openRun(S.ctx, { kind: "review", item: key, label: titleOf(key) }), noFile],
    [act("export", "Save the File"), () => { const a = h("a", { href: f.url, download: f.name }); document.body.appendChild(a); a.click(); a.remove(); }, noFile],
    [act("note", "Write What Worked in the Take Log"), () => openCall(job, take), none],
    [...activityItem(S.ctx, key, titleOf(key)), none],
    [...removeItem(S.ctx, KINDS.take.word.toLowerCase(), key, { op: "take.remove", id: job.id, n: take && take.n }, jobHref(S.ctx, job), spentStays(take ? [take] : [])), none]];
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
/** WIN and FAIL apart from a verdict: what worked in a video that is set aside, or the other way round. */
function openCall(job, take) {
  const project = S.project;
  const win = h("textarea", { class: "textarea", rows: 3 });
  const fail = h("textarea", { class: "textarea", rows: 3 });
  let busy = false;
  modal({
    title: `What worked: ${titleOf(takeKey(job, take))}`,
    body: [
      h("p", { class: "muted" }, `${ai()} reads it before it writes the next prompt. It picks nothing.`),
      field("What worked", win), field("What did not", fail)],
    actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("note", "Save to the Take Log"), kind: "primary", onClick: async (close) => {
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
  note("Saving...");
  try {
    res = await ask(project);
  } finally {
    if (S) S.deciding = false;
    if (!res) note(null);
  }
  if (!res) return null;
  const n = res.change && typeof res.change === "object" ? res.change.n : res.change; // a verdict answers with the number, a save with the change
  const said = arr(res.notices).filter((x) => typeof x === "string" && x.trim()).map((x) => say(x, job.scene));
  note([h("b", {}, `${inWords(takeKey(job, take))} ${words}.`), said.length ? ` ${said.join(" ")}` : ""], [...acts, n ? undoButton(ctx, n, () => afterWrite(project)) : null]); // said as soon as it is saved: the page is read again after
  await afterWrite(project);
  return res;
}

const approve = (job, take, words) => decide(job, take, (project) => approveTake(project, job.id, take.n, words), `is ${STATES.take.in_cut.words.toLowerCase()} and in the cut`);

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

export function onKeyDown(e) {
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
export function onKeyUp(e) {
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
 * The video is the master clock; the guide follows. One scrub bar over its duration.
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
  const takeCap = guide ? h("div", { class: "rev-vcap" }, "The video") : null;
  const guideCap = guide ? h("div", { class: "rev-vcap" }, "The guide") : null;

  const duration = () => (Number.isFinite(take.duration) ? take.duration : 0);

  // ---- controls
  const playBtn = button(act("play"), { small: true, onClick: () => toggle() });
  const backBtn = button(act("frame_back"), { small: true, onClick: () => step(-1) });
  const fwdBtn = button(act("frame_forward"), { small: true, onClick: () => step(1) });
  const range = h("input", { class: "rev-scrub", type: "range", min: 0, max: 0, step: "any", value: 0, attrs: { "aria-label": "Position in the video" } });
  const timeEl = h("span", { class: "rev-time mono" }, `${fmt.tc(0)} / ${fmt.tc(0)}`);
  const speedBtns = SPEEDS.map((r) => button(`${r}x`, { small: true, onClick: () => setRate(r) }));
  const loopBtn = button(act("loop", "Loop: Off"), { small: true, onClick: () => setLoop(!take.loop) });
  const soundOptions = guide ? [["take", "The video"], ["guide", "The guide"], ["none", "None"]] : [["take", "The video"], ["none", "None"]];
  const soundBtns = soundOptions.map(([id, label]) => button(label, { small: true, onClick: () => setSound(id) }));

  const reflect = () => {
    SPEEDS.forEach((r, i) => speedBtns[i].setAttribute("aria-pressed", String(r === rate)));
    soundOptions.forEach(([id], i) => soundBtns[i].setAttribute("aria-pressed", String(id === sound)));
    loopBtn.setAttribute("aria-pressed", String(take.loop));
    relabel(loopBtn, act("loop", take.loop ? "Loop: On" : "Loop: Off"));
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
        if (e && e.name !== "AbortError") status.textContent = "The video would not play: this browser could not decode it.";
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
    if (takeCap) takeCap.textContent = `The video, ${fmt.tc(duration())}${size}`;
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
    status.textContent = "The video could not be loaded. The file may be missing or in a format this browser cannot play.";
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
      h("div", { class: "row wrap rev-opts", title: "Space plays, left and right step a frame, comma and full stop change speed. A marks it final, R sets it aside, N and P go to the next and previous one" },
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
