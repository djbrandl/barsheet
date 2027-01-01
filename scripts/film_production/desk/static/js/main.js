// barsheet: the shell. Routes, the top bar (the world menu, the film menu, the pages of the film and of a scene, the spend and
// the tools), the head (the slim strip of the film on every step but Film, which draws its own), the Claude dock and the
// refresh poll. Views live in ./views/ and follow one shape: export default { mount(el, ctx), update?(ctx), unmount?(),
// step?(dir), byClick?: for the keys (keys.js) }.
//
// Addresses: #/ the worlds; #/waiting; #/runs; #/platform; #/health; #/p/<world> the world page; #/p/<world>/f enters the world (its only
// film's strip, else the world page); #/p/<world>/f/<film>[/<step>[/<item>...]] a film's step (no step: its strip; a strip
// selection is film/<job:jid | scene:sid>). The older addresses (text, refs, story, takes, timeline, editor, film)
// are sent on to their new homes.

import { STEP_STATES, WAS_STEP } from "./schema.js";
import { namePaid } from "./words.js";
import { api } from "./api.js";
import { h, add, clear, fmt, toast, errorText, button, modal, closeOverlays, overlayOpen, openFile } from "./ui.js";
import { flag, marksKey } from "./kinds.js";
import { act, icon } from "./icons.js";
import { setReviewStarter } from "./form.js";
import { FILM_PAGES, STEP_LABELS, PAGE_LABELS, modesFor, stepHref, pieceHref, spendHref, runningHref, QUEUE_HREF } from "./nav.js";
import { bindKeys } from "./keys.js";
import { openJump } from "./jump.js";
import { openUndo } from "./activity.js";
import { notice, noticesOn, setNotices } from "./notices.js";
import { setNames, setScene, say } from "./names.js";
import { setBar, leaveNote } from "./bar.js";
import board, { newProject } from "./views/board.js";
import film, { showBudget } from "./views/film.js";
import world, { openFilmAdd, spentWords, overBudget, showSpend } from "./views/world.js";
import platform from "./views/platform.js";
import health from "./views/health.js";
import waiting from "./views/waiting.js";
import queue from "./views/queue.js";
import idea from "./views/idea.js";
import script from "./views/script.js";
import storyboard from "./views/storyboard.js";
import assets from "./views/assets.js";
import blockout from "./views/blockout.js";
import { besideHref } from "./views/beside.js";
import shoot from "./views/shoot.js";
import cut from "./views/cut.js";
import { mountPanel, PLATFORM_SPACE } from "./claude.js";
import { readFilm } from "./filmdata.js";
import { sceneView } from "./sceneview.js";
import { placeIn, stand, see, placeOf, placeHref, itemAt, carrierOf, onShot } from "./place.js";
import { openJobAdd, openSceneAdd } from "./forms.js";
import { addShot } from "./newshot.js";
import { addBeat } from "./things.js";
import { ai, setAssistants, whyNot, modelName, onChosenGone } from "./models.js";
import { startTooltips } from "./tooltip.js";

// a film's pages: "" is its strip (Film); the rest are the steps in order
const PAGES = {
  "": { view: film, focus: "the film" },
  idea: { view: idea, focus: "the idea" },
  script: { view: script, focus: "the script and its spoken lines" },
  storyboard: { view: storyboard, focus: "the storyboard" },
  assets: { view: assets, focus: "the assets" },
  blockout: { view: blockout, focus: "the 3D blockout" },
  shoot: { view: shoot, focus: "the takes and their versions" },
  cut: { view: cut, focus: "the cut" },
};
const DOCK_KEY = "film-desk.dock";
const POLL_MS = 5000;
const WORLDS_MS = 15000;

const els = {
  top: document.getElementById("topbar"),
  head: document.getElementById("head"),
  view: document.getElementById("view"),
  main: document.getElementById("main"),
  dock: document.getElementById("dock"),
};
// below 1100 px the conversation is a sheet over the page, opened from the top bar
const narrow = window.matchMedia("(max-width: 1099px)");

const state = {
  health: null,
  projects: null, // the last GET /api/projects answer (the worlds)
  project: null, // the open world's folder name
  film: null, // the open film's id; null on the world page
  data: null, // the last GET /api/projects/<p>[?film=] answer
  tab: "", // a key of PAGES, "world", "waiting", "runs", "platform", "health" or "board"
  params: [],
  view: null, // the mounted view module
  focus: null,
  run: false, // a render is going for the open world (from the rev poll)
  still: false, // and what it makes is a picture for the library, not a take
  take: null, // the take Shoot shows: {job, n}
  earlier: false, // the scene view shows the runs that newer ones took over from
};
let panel = null;
let routeSeq = 0;
let polling = false;
// The open world's discussions: one GET /threads answer, refreshed on load and after each turn.
const threads = { project: null, list: [], seq: 0 };

// ----------------------------------------------------------------------------- routes
function hashParts() {
  try {
    return location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
  } catch {
    return [];
  }
}

const WORLD_PARTS = ["spend", "sessions", "models", "contradictions", "sources", "out-of-date"]; // of the world's own page

/** The address as {project, film, tab, params}; an older or partial address comes back as {project, legacy}. */
function parseHash() {
  const parts = hashParts();
  if (parts[0] === "platform") return { project: null, film: null, tab: "platform", params: [] };
  if (parts[0] === "waiting") return { project: null, film: null, tab: "waiting", params: [] };
  if (parts[0] === "runs") return { project: null, film: null, tab: "runs", params: [] };
  if (parts[0] === "health") return { project: null, film: null, tab: "health", params: [] };
  if (parts[0] !== "p" || !parts[1]) return { project: null, film: null, tab: "board", params: [] };
  const project = parts[1];
  if (parts.length === 2 || (parts.length === 3 && WORLD_PARTS.includes(parts[2]))) return { project, film: null, tab: "world", params: parts.slice(2) };
  if (parts[2] !== "f") return { project, legacy: { tab: parts[2], params: parts.slice(3) } };
  if (!parts[3]) return { project, legacy: { tab: "enter", params: [] } };
  const step = parts[4] || "";
  if (step === "film") return { project, legacy: { tab: "film", params: parts.slice(5), film: parts[3] } }; // one piece of the film, as older links name it
  if (step === "storyboard" && parts[5] === "reel") return { project, legacy: { tab: "reel", params: [], film: parts[3] } }; // the whole film played: its home does that now
  if (WAS_STEP[step]) return { project, legacy: { tab: WAS_STEP[step], params: parts.slice(5), film: parts[3] } }; // a step by the name it had
  if (step && !FILM_PAGES.includes(step)) return { project, legacy: { tab: "unknown", params: [], film: parts[3] } };
  return { project, film: parts[3], tab: step, params: parts.slice(5) };
}

function navigate(hash) {
  if (location.hash === hash) route();
  else location.hash = hash;
}

/** Go where the jump box was sent; `file`: a version that page does not show, opened over it once the page is up. */
let landing = null; // {hash, file, project}
function jumpTo(hash, file, project) {
  if (hash === location.hash && overlayOpen()) { // the shot whose dialog is open: going there again would close it
    if (file) openFile(file, project);
    return;
  }
  landing = file ? { hash, file, project } : null;
  navigate(hash);
}

function jump() {
  for (const m of topMenus) m.open = false;
  openJump({ project: state.project, film: state.film }, jumpTo);
}

/** Where an older address lands now, read against the world's films. */
async function legacyTarget(project, { tab, params, film: named }) {
  const W = await api.project(project);
  const films = Array.isArray(W.films) ? W.films : [];
  const known = (fid) => films.some((f) => f.id === fid);
  const ofScene = (sid) => (films.find((f) => [f.scenes, f.parked].some((x) => Array.isArray(x) && x.includes(sid))) || {}).id || null;
  const ofJob = (jid) => {
    const sc = (W.scenes || []).find((s) => Array.isArray(s.jobs) && s.jobs.some((j) => j.id === jid));
    return sc ? sc.film || ofScene(sc.id) : null;
  };
  // no film in the item: the film open now in this world, else its only film, else the world page
  const here = state.project === project && known(state.film) ? state.film : named && known(named) ? named : films.length === 1 ? films[0].id : null;
  const fallback = (step) => stepHref(project, here, step);
  const enc = encodeURIComponent;
  switch (tab) {
    case "enter":
      return films.length === 1 ? stepHref(project, films[0].id) : stepHref(project, null);
    case "film": {
      const key = params[0] || "";
      const [kind, id] = [key.slice(0, key.indexOf(":")), key.slice(key.indexOf(":") + 1)];
      const fid = kind === "scene" ? ofScene(id) : kind === "job" ? ofJob(id) : null;
      return fid ? pieceHref(project, fid, key) : fallback("");
    }
    case "reel": // of the film it names, whichever is open
      return known(named) ? stepHref(project, named) : fallback("");
    case "text":
      return fallback("idea");
    case "refs":
      return fallback("assets");
    case "story": {
      const fid = params[0] ? ofScene(params[0]) : null;
      return fid ? stepHref(project, fid, "storyboard", params[0]) + (params[1] ? `/${enc(params[1])}` : "") : fallback("storyboard");
    }
    case "shoot": // a run, a take of it, or a place: as it was said
      return fallback("shoot") + params.map((x) => `/${enc(x)}`).join("");
    case "takes": {
      const fid = params[0] ? ofJob(params[0]) : null;
      if (!fid) return fallback("shoot");
      return params[1] ? `${stepHref(project, fid, "shoot", params[0])}/${enc(params[1])}` : stepHref(project, fid, "shoot", params[0]);
    }
    case "timeline": {
      const fid = params[0] ? ofScene(params[0]) : null;
      return fid ? stepHref(project, fid, "cut", params[0]) : fallback("cut");
    }
    default: // editor, an unknown step or page: the film's strip
      return fallback("");
  }
}

/** The open film's facts from the project read (film_facts), or null. */
function filmFacts(d = state.data, fid = state.film) {
  return d && Array.isArray(d.films) && fid ? d.films.find((f) => f.id === fid) || null : null;
}

function ctx() {
  const p = state.params;
  const onFilmPage = state.project && state.film;
  return {
    project: state.project,
    film: onFilmPage ? state.film : null,
    step: onFilmPage ? state.tab || "film" : null,
    item: onFilmPage && state.tab && p.length ? p.join("/") : null,
    params: p,
    arrival: routeSeq, // moves on when the director goes somewhere, also to the address already open; not on a refresh
    runChanged: state.runChanged,
    data: state.data,
    health: state.health,
    projects: state.projects,
    get place() { return here(); }, // {scene, shot, job}: as it is when it is asked for
    chose,
    navigate,
    refreshProject,
    refreshAll,
    refreshProjects,
    refreshHealth,
    setFocus,
    askClaude,
    discuss,
    askAi,
    review: (what) => panel.review(what),
    reviewPrompt: (what) => panel.reviewPrompt(what),
    checkGoesOn: (film) => panel.checkGoesOn(film),
    checkWorld: (done, film, reader, parts) => panel.checkWorld(done, film, reader, parts),
    buildRest: (film, title, to) => panel.buildRest(film, title, to),
    builds: () => panel.builds(),
    writesPrompt: (job) => panel.writes(job),
    afterTurn: (fn) => { whenDone.push(fn); },
    threads: threadList,
  };
}

/** The open world's threads, newest first, as GET /threads lists them ([] before they load). */
function threadList() {
  return threads.project === state.project ? threads.list : [];
}

async function refreshThreads() {
  const name = state.project;
  const seq = ++threads.seq;
  if (!name) {
    threads.project = null;
    threads.list = [];
    return;
  }
  let list;
  try {
    const d = await api.threads(name);
    list = d && Array.isArray(d.threads) ? d.threads.filter((t) => t && typeof t.key === "string") : [];
  } catch {
    return; // the counts stay as they were; the panel says so when the director opens a thread
  }
  if (seq !== threads.seq || name !== state.project) return;
  threads.project = name;
  threads.list = list;
  if (panel) panel.threadsChanged();
}

function moduleOf(r) {
  if (r.tab === "platform") return platform;
  if (r.tab === "waiting") return waiting;
  if (r.tab === "runs") return queue;
  if (r.tab === "health") return health;
  if (r.tab === "board") return board;
  if (r.tab === "world") return world;
  return PAGES[r.tab].view;
}

async function route() {
  const seq = ++routeSeq;
  if (landing && landing.hash !== location.hash) landing = null; // they went elsewhere meanwhile
  closeOverlays(); // an open dialog belongs to the page it was opened on: leaving cancels it
  const r = parseHash();
  if (r.legacy) {
    let to;
    try {
      to = await legacyTarget(r.project, r.legacy);
    } catch (e) {
      toast(errorText(e), "error");
      to = "#/";
    }
    if (seq === routeSeq) location.replace(to); // the hashchange routes again
    return;
  }
  const projectChanged = r.project !== state.project;
  const filmChanged = r.film !== state.film;
  const module = moduleOf(r);

  const stood = location.hash === follow.hash; // a turn opened this page, not the director
  // the director moved: a turn's Follow stands down for the rest of that turn
  if (location.hash !== follow.hash) follow.userNav++;
  follow.hash = null;
  const space = r.project || (r.tab === "platform" ? PLATFORM_SPACE : null);
  if (space !== state.space) {
    state.space = space;
    document.body.classList.toggle("no-project", !space);
    if (!projectChanged) panel.setProject(space);
  }
  if (projectChanged) {
    state.project = r.project;
    state.film = null;
    state.data = null;
    state.run = state.still = false;
    panel.setProject(space);
    refreshThreads().catch(() => {}); // the lookups answer only for the open world, so old counts never show
  }
  if (r.project && (projectChanged || filmChanged || !state.data)) {
    let data;
    try {
      data = await api.project(r.project, r.film);
    } catch (e) {
      if (seq !== routeSeq) return;
      toast(errorText(e), "error");
      // an unknown film: its world's page (which goes on to the worlds if the world is unknown too)
      navigate(r.film ? stepHref(r.project, null) : "#/");
      return;
    }
    if (seq !== routeSeq) return;
    state.film = r.film;
    state.data = data;
    setNames(data.names);
    panel.retitle();
  }
  const sort = looking();
  for (const m of topMenus) m.open = false; // another page: a menu left open is of the one before
  state.tab = r.tab;
  if (sort !== looking() || landed === null) foldDock();
  state.params = r.params;
  if (r.film && IN_SCENE.includes(r.tab)) {
    const at = placeOf(r.tab, r.params, sceneRows(), placeIn(r.project, r.film));
    if (at) {
      stand(r.project, r.film, at);
      if (at.shot && r.tab === "storyboard") state.params = [at.scene, at.shot];
    }
    else if (!here().scene && r.tab !== "shoot" && sceneRows().length) stand(r.project, r.film, { scene: sceneRows()[0].id }); // the first scene is the one a page opens on
    else if (!r.params.length) state.params = [itemAt(r.tab, placeIn(r.project, r.film))].filter(Boolean); // no place named: where they stood
  }
  state.take = null;
  setScene(r.film && IN_SCENE.includes(r.tab) ? here().scene : null);
  if (landed !== location.hash) { // what the last press did was said on the page it was pressed on
    if (landed !== null) leaveNote();
    if (!stood) panel.moved();
    landed = location.hash;
  }
  renderTop();

  if (projectChanged || filmChanged || module !== state.view) {
    if (state.view && state.view.unmount) state.view.unmount();
    state.view = module;
    clear(els.head);
    renderHead();
    clear(els.view);
    els.view.classList.remove("framed");
    els.view.scrollTop = 0;
    setBar(null);
    setFocus(defaultFocus());
    try {
      await module.mount(els.view, ctx());
    } catch (e) {
      console.error(e);
      clear(els.view).appendChild(h("div", { class: "banner red" }, errorText(e)));
    }
  } else {
    renderHead();
    await updateView();
  }
  if (landing && seq === routeSeq) {
    const { file, project } = landing;
    landing = null;
    openFile(file, project);
  }
}

async function updateView() {
  const view = state.view;
  if (!view) return;
  try {
    if (view.update) await view.update(ctx());
    else {
      if (view.unmount) view.unmount();
      clear(els.view);
      await view.mount(els.view, ctx());
    }
  } catch (e) {
    console.error(e);
    toast(errorText(e), "error");
  }
}

function worldTitle() {
  const d = state.data;
  return d ? d.title || d.name : state.project;
}

function defaultFocus() {
  if (!state.project) return null;
  if (!state.film) return { view: "world", label: `the world ${worldTitle()}: its films, settings and assets` };
  const page = PAGES[state.tab];
  return { view: state.tab || "film", label: page.focus };
}

/** What Claude is told the director is looking at; the film is named in every label on a film's page. */
function setFocus(focus) {
  let f = focus;
  if (f && f.label && state.film && state.tab && state.project) see(state.project, state.film, location.hash, `${STEP_LABELS[state.tab]}: ${say(f.label).replace(/^the (?=Take|Version|Scene|Shot)/, "")}`);
  if (f && f.job && state.tab === "shoot") shown(f);
  const ff = filmFacts();
  if (f && ff && typeof f.label === "string") {
    const at = state.tab ? `${STEP_LABELS[state.tab]} step` : `${STEP_LABELS.film} page`;
    f = { ...f, film: ff.id, label: `${f.label}, on the ${at} of the film ${ff.title || ff.id} (${ff.id}) in ${worldTitle()}` };
  }
  state.focus = f;
  if (panel) panel.setFocus(f);
}

/** The general conversation, in Do mode: prefill `text`, or send it at once with {send: true}. */
function askClaude(text, { send = false } = {}) {
  discuss("project", null, { mode: "do", text, send });
}

/**
 * Open the dock on one item's thread. key: "project" or "<kind>:<id>"; label: the item in words (the head shows the
 * server's label once the thread loads); mode: ask | review | revise | do (omitted: the thread keeps its mode);
 * text: prefill the box; send: send `text` at once; stay: the screen does not follow what that turn changes. -> whether it goes to Claude, now or behind a running turn. A dialog or lightbox the button sat in is closed first, as
 * cancelled, so the dock can take focus.
 */
function discuss(key, label, { mode, text, send = false, stay = false } = {}) {
  if (!state.space) return false;
  closeOverlays();
  if (!send) setDock(true); // what is sent is said on the page: a hidden chat stays hidden
  const went = panel.discuss(key, label, { mode, text, send, stay });
  if (send && went === false) { setDock(true); panel.focusComposer(); } // it waits in the box
  return went;
}

/** Ask AI, on the form of a thing: a new conversation about it that has read `fields` (thing.js, as they stand at the press) and the open film.
 *  title: the thing as the line over the box says it. Nothing is sent. */
function askAi(key, label, { fields = [], title = label } = {}) {
  if (!state.space) return;
  closeOverlays();
  setDock(true);
  panel.askAi(key, label, { fields, title, film: state.film });
}

// ----------------------------------------------------------------------------- data
async function refreshProjects() {
  worldsSeq++;
  state.projects = await api.projects();
  renderTop();
  return state.projects;
}

/** The worlds read again on a slow beat, so what comes to wait in any world is counted on every page. */
let worldsSeq = 0; // a slow read gives way to one a page asked for meanwhile
async function pollWorlds() {
  if (document.hidden) return;
  const seq = worldsSeq;
  let fresh;
  try {
    fresh = await api.projects();
  } catch {
    return; // the server is away; the next thing the director does will say so
  }
  if (state.tab === "waiting") await updateView(); // it redraws only when its rows changed
  const sig = (d) => JSON.stringify([d && d.queued, ((d && d.projects) || []).map((p) => [p.name, p.title, p.waiting, p.updated, p.error])]);
  if (seq !== worldsSeq || sig(fresh) === sig(state.projects) || topMenus.some((m) => m.open)) return;
  state.projects = fresh;
  renderTop();
  if (state.tab === "board") await updateView();
}

/** Read again what each tool is wired to, so the top bar says what the Health page says. */
async function refreshHealth() {
  state.health = await api.health();
  setAssistants(state.health);
  if (panel) panel.retitle();
  renderTop();
}

/** Refetch the open world (or film) and redraw the shell around the view. Views call this after any write. */
async function refreshProject() {
  const name = state.project;
  const fid = state.film;
  if (!name) return null;
  const data = await api.project(name, fid);
  if (name !== state.project || fid !== state.film) return data;
  state.data = data;
  setNames(data.names);
  if (panel) panel.retitle();
  renderTop();
  renderHead();
  refreshProjects().catch(() => {});
  return data;
}

/**
 * After a write from a form: refetch and update the open view. refreshProject alone takes the new rev, so the poll
 * would never see the change and the view would keep its old answer.
 */
async function refreshAll() {
  const data = await refreshProject();
  await updateView();
  return data;
}

async function poll() {
  if (polling || (document.hidden && !(noticesOn() && state.run)) || !state.project || !state.data) return; // out of sight it only waits for a run to end
  polling = true;
  try {
    const name = state.project;
    const { rev, run, still, live } = await api.rev(name);
    if (name !== state.project) return;
    if (Boolean(run) !== state.run || Boolean(still) !== state.still) {
      if (state.run && !run) notice(state.still ? "The pictures are made" : "What was running has ended", worldTitle(), "#/waiting");
      state.run = Boolean(run);
      state.still = Boolean(still);
      renderTop();
      // a run started or ended without a ledger write: the strip's lamps read the run again
      state.runChanged = true;
      if (state.data && rev === state.data.rev) {
        await refreshProject(); // a request that was sent is money spent, before any ledger write
        renderHead(true);
        await updateView();
      }
      state.runChanged = false;
    }
    if (state.data && (rev !== state.data.rev || live !== state.data.live)) { // live: what runs, failed or came, which the ledger does not say
      await refreshProject();
      renderHead(true);
      await updateView();
    }
  } catch {
    // the server is away; the next thing the director does will say so
  } finally {
    polling = false;
  }
}

let whenDone = []; // what a page does once Claude is done: it asked for something it goes on with

async function onTurnDone() {
  refreshThreads().catch(() => {});
  try {
    if (state.project) {
      await refreshProject();
      await updateView();
    } else {
      await refreshProjects();
      if (state.space === PLATFORM_SPACE) await updateView();
    }
  } catch (e) {
    toast(errorText(e), "error");
  }
  const now = whenDone;
  whenDone = [];
  for (const fn of now) fn();
}

// ----------------------------------------------------------------------------- the conversation leads
// Follow: the first change of a turn opens its item, unless the director moved during the turn, a dialog is up, or
// they are typing in a field of the page.
const follow = { userNav: 0, hash: null };
let changedTimer = 0;
let landed = null; // the address shown last

function navMark() {
  return follow.userNav;
}

function typingInPage() {
  const a = document.activeElement;
  return !!a && !els.dock.contains(a) && (a.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(a.tagName));
}

function followTo(link, mark) {
  if (typeof link !== "string" || !link.startsWith("#/") || mark !== follow.userNav) return false;
  if (overlayOpen() || typingInPage() || location.hash === link) return false;
  const [, , , part] = link.split("/");
  if (state.film && (!part || WORLD_PARTS.includes(part))) return false; // from a film to the world's page shows less of what is written, not more
  follow.hash = link;
  location.hash = link;
  return true;
}

/** A turn changed the model: reread the world and update the open view (at most every 800 ms). */
function changed() {
  if (changedTimer) return;
  changedTimer = setTimeout(() => {
    changedTimer = 0;
    if (state.project) refreshAll().catch(() => {});
    else if (state.space === PLATFORM_SPACE) Promise.resolve(updateView()).catch(() => {});
  }, 800);
}

// ----------------------------------------------------------------------------- shell rendering
// what each tool is wired to, in plain words: live (the real tool), stand-in (a test tool), not set up
const RUN_STATE = { live: "live", test: "stand-in", none: "not set up" };

function toolLines() {
  const H = state.health || {};
  const rows = [["Paid versions", H.runner], ["This PC", H.local], ["Gemini", H.reviewer], ["Voice", H.voice]];
  const out = rows.filter(([, v]) => typeof v === "string").map(([k, v]) =>
    h("li", { class: "top-tool" }, flag(v === "live" ? "done" : v === "none" ? "none" : "ready", RUN_STATE[v] || v, { alone: v !== "test" }), k, v === "test" ? h("b", {}, RUN_STATE.test) : null));
  const lacks = whyNot("");
  out.unshift(h("li", { class: "top-tool" }, flag(lacks ? "none" : "done", lacks || "ready"), "Answers", lacks ? null : h("b", {}, modelName(""))));
  return out.length ? h("ul", { class: "top-tools", attrs: { "aria-label": "What each tool is wired to" } }, out) : null;
}

const topMenus = []; // the open menus close on a press anywhere outside them (one listener, set in start)

/** A menu in the top bar: a summary that names what is open, then its items (links and buttons). */
function topMenu(label, ariaLabel, items, { title = "" } = {}) {
  const menu = h("details", { class: "top-menu" });
  const summary = h("summary", { title, attrs: { "aria-label": ariaLabel } }, label);
  const close = (focus) => { menu.open = false; if (focus) summary.focus(); };
  const list = h("div", { class: "top-menu-list", attrs: { role: "menu" } }, items(() => close(false)));
  add(menu, summary, list);
  menu.addEventListener("toggle", () => {
    if (menu.open) {
      for (const other of topMenus) if (other !== menu) other.open = false;
      const first = menu.querySelector(".top-menu-item.on") || menu.querySelector(".top-menu-item");
      if (first) first.focus();
    } else if (topWaits) setTimeout(renderTop, 0);
  });
  menu.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && menu.open) {
      e.preventDefault();
      e.stopPropagation();
      close(true);
      return;
    }
    if (!menu.open || (e.key !== "ArrowDown" && e.key !== "ArrowUp")) return;
    const all = [...menu.querySelectorAll(".top-menu-item")];
    const i = all.indexOf(document.activeElement);
    const to = e.key === "ArrowDown" ? Math.min(all.length - 1, i + 1) : Math.max(0, i - 1);
    e.preventDefault();
    all[to].focus();
  });
  topMenus.push(menu);
  return menu;
}

/** One line of a menu: what it is (an icon or a picture), its words with a quiet line under them, and what stands at its
    right end (a count, a key, a tick on the one that is open). A link with href, else a button. */
function menuItem(label, { lead, sub = "", end = null, waiting = 0, on = false, href = "", title = "", act: press }) {
  const tail = [waiting ? h("span", { class: "wait" }, `${waiting} ${waiting === 1 ? "waits" : "wait"}`) : null, end,
    on ? h("span", { class: "here" }, icon("check")) : null].filter(Boolean);
  return h(href ? "a" : "button", {
    ...(href ? { href } : { type: "button" }), class: `top-menu-item${on ? " on" : ""}`, title, on: { click: press },
    attrs: on ? { "aria-current": "true" } : {},
  },
  typeof lead === "string" ? h("span", { class: "lead" }, icon(lead)) : lead,
  h("span", { class: "words" }, h("span", { class: "name" }, label), sub ? h("span", { class: "sub" }, sub) : null),
  tail.length ? h("span", { class: "end" }, tail) : null);
}

/** Lines of a menu that belong together; nothing when there are none. */
const menuGroup = (label, items) => {
  const there = items.filter(Boolean);
  return there.length ? h("div", { class: "top-menu-group", attrs: { role: "group", "aria-label": label } }, there) : null;
};

/** A world's own picture, small; the drawn globe where it has none or its file cannot be shown. */
function worldPicture(p) {
  const box = h("span", { class: "lead pic" });
  const none = () => box.replaceChildren(icon("world"));
  if (p.face && p.face.kind === "video") box.appendChild(h("video", { src: `${p.face.url}#t=1`, preload: "metadata", muted: true, tabindex: "-1", on: { error: none } }));
  else if (p.face) box.appendChild(h("img", { src: p.face.url, alt: "", loading: "lazy", on: { error: none } }));
  else none();
  return box;
}

/** The world menu: the worlds, then where to go, then what to do, then what each tool is wired to. */
function worldMenu() {
  const list = (state.projects && state.projects.projects) || [];
  const d = state.project ? state.data : null;
  const label = state.project ? worldTitle() : "All worlds";
  return topMenu(label, `${label}: choose a world`, (close) => [
    menuGroup("Worlds", list.map((p) => menuItem(p.title || p.name, {
      lead: worldPicture(p), waiting: p.waiting, on: p.name === state.project, title: p.format_line || p.name, act: close,
      href: `#/p/${encodeURIComponent(p.name)}/f`,
      sub: p.error ? "ledger problem" : `${p.scenes ?? 0} ${p.scenes === 1 ? "scene" : "scenes"}, ${fmt.money(p.spend_usd)} spent`,
    }))),
    menuGroup("Go to", [
      menuItem("All worlds", { lead: "all", on: state.tab === "board", href: "#/", act: close }),
      menuItem("Find and Go To", { lead: "find", act: jump, end: h("kbd", {}, "J") }),
    ]),
    menuGroup("Do", [
      menuItem(act("add_world").words, { lead: "add", act: () => { close(); newProject(ctx()); } }),
    ]),
  ], { title: d && d.format_line ? d.format_line : "" });
}

/** The film menu: the world's films in order, with their step and what waits, then All films and Add New Film. */
function filmMenu() {
  const d = state.data;
  const films = (d && Array.isArray(d.films) ? [...d.films] : []).sort((a, b) => (a.order ?? 0) - (b.order ?? 0));
  const ff = filmFacts();
  const label = ff ? ff.title || ff.id : "All films";
  return topMenu(label, `${label}: choose a film`, (close) => [
    menuGroup("Films", films.map((f) => menuItem(f.title || f.id, {
      lead: "film", waiting: f.waiting, on: f.id === state.film, href: stepHref(state.project, f.id), act: close,
      sub: [f.step ? fmt.step(f.step) : "", f.planned_s ? `${f.planned_s} s planned` : ""].filter(Boolean).join(", "),
    }))),
    menuGroup("More", [
      menuItem("All films", { lead: "all", on: !state.film, href: stepHref(state.project, null), act: close }),
      menuItem(act("add_film").words, { lead: "add", act: () => { close(); openFilmAdd(ctx()); } }),
    ]),
  ]);
}

// skipped: the film went past this step without a version of it; it blocks nothing
const lastPages = new Map(); // "<world>/<film>" -> {mode: the page of it last open}; for this session only

/** The open film's menu, {modes, pages}: Film and Scene, and the row of the pages of the open one. A page shows its
 *  step's state from the project read (done, current, skipped) and what waits; a group the sum of what waits. */
function stepNav() {
  const d = state.data;
  const fid = state.film;
  const byKey = new Map((d && Array.isArray(d.steps) ? d.steps : []).map((s) => [s.key, s]));
  const stepOf = (key) => (key === "film" ? null : ((byKey.get(key) || {}).films || {})[fid]) || null;
  const waits = (key) => (stepOf(key) || {}).waiting || 0; // counted once, on the step where it is settled
  const open = state.tab || "film";
  const at = `${state.project}/${fid}`;
  if (!lastPages.has(at)) lastPages.set(at, {});
  const last = lastPages.get(at);
  const now = modesFor(state.tab).find((m) => m.current);
  if (now) last[now.key] = open;
  const modes = modesFor(state.tab, last);
  const link = (key, label, waiting, { s = null, current = null, cls, lead = null }) => {
    const words = [label, (STEP_STATES[s] || {}).words, waiting ? `${waiting} waiting on you` : ""].filter(Boolean);
    return h("a", {
      class: `${cls}${s ? ` ${s}` : ""}`,
      href: IN_SCENE.includes(key) ? placeHref(state.project, fid, key) : stepHref(state.project, fid, key),
      title: words.join(", "),
      attrs: { "aria-label": words.join(", "), ...(current ? { "aria-current": current } : {}) },
    },
    lead,
    label,
    STEP_STATES[s] && s !== "ahead" ? h("span", { class: `top-step-mark ${s}`, attrs: { "aria-hidden": "true" } }, STEP_STATES[s].icon ? icon(STEP_STATES[s].icon) : null) : null,
    waiting ? h("span", { class: "top-step-wait", attrs: { "aria-hidden": "true" } }, String(waiting)) : null);
  };
  const row = modes.find((m) => m.current);
  return {
    modes: h("nav", { class: "top-modes", attrs: { "aria-label": "The film and its scenes" } }, modes.map((m) => link(m.go, m.label, m.pages.reduce((n, k) => n + waits(k), 0), { cls: "top-mode", current: m.current ? "true" : null }))),
    pages: row ? h("nav", { class: "top-nav", attrs: { "aria-label": `Pages of ${row.label}` } }, row.pages.map((key) => link(key, PAGE_LABELS[key], waits(key),
      { cls: "top-step", s: (stepOf(key) || {}).state, current: key === open ? "page" : null, lead: icon(key) }))) : null,
  };
}

/** What is not a step of the film: the world's settings, the tools and what each is wired to. */
function settingsMenu() {
  const d = state.project ? state.data : null;
  const menu = topMenu("Settings", "Settings and tools", (close) => [
    menuGroup("Go to", [
      d ? menuItem("This world and its settings", { lead: "world", href: stepHref(d.name, null), act: close }) : null,
      menuItem("Tools and keys", { lead: "health", on: state.tab === "health", href: "#/health", act: close }),
    ]),
    menuGroup("Do", [
      d ? menuItem("Undo the Last Change", { lead: "revert", act: () => { close(); openUndo(ctx(), { item: "project", label: worldTitle() }); } }) : null,
      menuItem("What the Marks Mean", { lead: "ready", act: () => { close(); modal({ title: "What the Marks Mean", body: marksKey(), actions: [{ label: act("cancel", "Close"), kind: "ghost" }] }); } }),
      menuItem(noticesOn() ? "Turn notices off" : "Notify me when I am away", { lead: "waiting", sub: noticesOn() ? "" : `When ${ai()} asks or is done, or a take, a review or a recording ends`, act: async () => { close(); toast(await setNotices(!noticesOn())); renderTop(); } }),
    ]),
    toolLines(),
  ]);
  menu.classList.add("right");
  return menu;
}

/** The way to what needs the director, on every page, with how much there is in every world. */
function waitingLink() {
  const n = ((state.projects && state.projects.projects) || []).reduce((sum, p) => sum + (p.waiting || 0), 0);
  return h("a", { class: "top-platform top-waiting", href: "#/waiting", title: "Versions that wait for you, takes that failed, and what fell behind a change", attrs: { "aria-label": n ? `For you: ${n}` : "For you", ...(state.tab === "waiting" ? { "aria-current": "page" } : {}) } },
    icon("bell"), h("span", { class: "top-words" }, "For you"), n ? h("b", { attrs: { "aria-hidden": "true" } }, String(n)) : null);
}

/** The way to the queue, on every page, with how many takes are lined up in every world. */
function queueLink() {
  const n = (state.projects && state.projects.queued) || 0;
  return h("a", { class: "top-platform top-waiting top-queue", href: QUEUE_HREF, title: "Queue: the takes lined up to generate, in their order. Start or pause it, move a take earlier or later, or remove it",
    attrs: { "aria-label": n ? `Queue: ${n}` : "Queue", ...(state.tab === "runs" ? { "aria-current": "page" } : {}) } },
    icon("queue"), n ? h("b", { attrs: { "aria-hidden": "true" } }, String(n)) : null);
}

let dockToggle = null;

let topWaits = false; // it was to be drawn again while one of its menus was open: that is done when the menu shuts

function renderTop() {
  if (topMenus.some((m) => m.open)) return void (topWaits = true);
  topWaits = false;
  const at = document.activeElement;
  // a mode and a page of its row can lead to one address: the nav it stood in tells them apart
  const mark = (x) => `${(x.closest("nav") || {}).className || ""} ${x.getAttribute("href") || x.textContent}`;
  const held = els.top.contains(at) ? mark(at) : null;
  topMenus.length = 0;
  clear(els.top);
  const d = state.project ? state.data : null;
  const ff = filmFacts();
  const spent = ff ? spentWords(ff) : fmt.money(d && d.spend ? d.spend.total_usd : 0);
  const budget = ff && ff.budget_usd; // with one, the figure says it all and the words are on hover
  const spentOn = ff ? "spent on this film" : "spent in this world";
  const unpriced = ff && ff.spend ? ff.spend.unpriced : d && d.spend ? d.spend.unpriced : 0;
  const space = state.project || state.tab === "platform";
  const open = narrow.matches ? document.body.classList.contains("sheet-open") : !document.body.classList.contains("dock-closed");
  dockToggle = space ? button(act(narrow.matches || !open ? "show_chat" : "hide_chat"), { kind: "ghost small", onClick: () => setDock(!open) }) : null;
  if (dockToggle) {
    dockToggle.setAttribute("aria-expanded", open ? "true" : "false");
    dockToggle.setAttribute("aria-controls", "dock");
  }
  const menu = d && state.film ? stepNav() : null;
  add(els.top,
    h("span", { class: "top-brand" }, "barsheet"),
    h("div", { class: "top-where" },
      worldMenu(),
      d ? [h("span", { class: "top-sep", attrs: { "aria-hidden": "true" } }, "/"), filmMenu()] : null),
    menu && menu.modes,
    h("div", { class: "top-right" },
      panel ? panel.away : null,
      d && state.run ? h("a", { class: "top-running", href: runningHref(d.name, state.film, d.films, state.still) }, "a render is going") : null,
      d ? h("a", { class: "top-spend", href: ff ? stepHref(d.name, ff.id) : spendHref(d.name), title: `${budget ? `${spent} ${spentOn}. ` : ""}${overBudget(ff) ? "Over this film's budget. " : ""}${unpriced ? `${unpriced} ${unpriced === 1 ? "version" : "versions"} not priced. ` : ""}${ff ? budget ? "Change the film's budget" : "Set a budget for the film" : "Open the world's spend"}`,
        attrs: budget ? { "aria-label": `${spent} ${spentOn}${overBudget(ff) ? ", over its budget" : ""}. Change it` } : {}, on: { click: () => (ff ? showBudget(d.name, ff.id) : showSpend()) } }, // no address changes when it is open already
        h("b", { class: overBudget(ff) ? "red" : "" }, spent), budget ? null : ` ${spentOn}`) : null,
      queueLink(),
      waitingLink(),
      settingsMenu(),
      dockToggle),
    menu && menu.pages); // last, so Tab reaches the row after the bar it stands under
  const again = held && [...els.top.querySelectorAll("a, button, summary")].find((x) => mark(x) === held);
  if (again) again.focus({ preventScroll: true });
  if (panel) panel.repaint(); // the panel may have come or gone
}

// ----------------------------------------------------------------------------- the place in the film
const IN_SCENE = ["storyboard", "blockout", "shoot", "cut"]; // the pages that look at one scene
const OWN_CLOCK = ["blockout", "cut"]; // of them, those that draw its rows themselves
const sceneRows = () => (state.data && Array.isArray(state.data.scenes) ? state.data.scenes : []);
const here = () => placeIn(state.project, state.film);

/** Stand somewhere else without leaving the page: the links to the other steps and the scene view follow. */
function moveTo(at) {
  stand(state.project, state.film, at);
  setScene(at.scene);
  renderTop();
  renderHead();
}

/** Shoot says which job, and which take, it shows: the place follows when the address left it open. */
function shown({ job, take }) {
  const was = here();
  const n = take === undefined ? null : take;
  if (was.job === job && (state.take ? state.take.job === job && state.take.n === n : n === null)) return;
  state.take = n === null ? null : { job, n };
  const at = was.job === job ? was : placeOf("shoot", [job], sceneRows(), was);
  if (at) moveTo(at);
}

/** A page with a clock of its own (3D Blockout, Cut) says which shot is open on it: the other pages of the scene open on that one. The Bar Sheet, which stands
    in no scene, says it of the shot it sends them to. */
function chose(shot) {
  const was = here();
  if (!shot || was.shot === shot) return;
  const at = onShot(sceneRows(), shot, was);
  if (at && !IN_SCENE.includes(state.tab)) stand(state.project, state.film, at);
  else if (at && at.scene === was.scene) moveTo(at);
}

/** The scene view on top of the steps that look at one scene; null when the film has no scene. */
function buildScene(F) {
  const [name, fid, tab] = [state.project, state.film, state.tab];
  const board = (F.board && F.board.scenes) || [];
  const at0 = here();
  const scene = board.find((s) => s.id === at0.scene) || board[0];
  if (!scene) return null;
  if (at0.scene !== scene.id) stand(name, fid, { scene: scene.id });
  const at = here();
  const jobs = ((F.takes && F.takes.jobs) || []).filter((j) => j.scene === scene.id);
  const go = (step, item) => navigate(stepHref(name, fid, step, item));
  const addJob = (shotIds) => openJobAdd(ctx(), scene.id, (jid) => go("shoot", jid), shotIds);
  // the runs a newer one took over from are out of sight, but not the one that is open, nor while the newer one has no take
  const keep = jobs.some((j) => (j.on_ladder ? !(j.takes || []).length : !j.rehearses && j.id === at.job));
  return sceneView({
    scenes: board, scene: scene, jobs, at, take: state.take, rows: !OWN_CLOCK.includes(tab), earlier: state.earlier || keep, keep,
    // a scene opens on the page that is open, also the one that is open already: a second press never leads to another page
    onScene: (sid) => (tab === "blockout" && state.params[1] === "beside" ? navigate(besideHref(ctx(), sid)) : OWN_CLOCK.includes(tab) || tab === "storyboard" ? go(tab, sid) : go(tab, `scene:${sid}`)),
    onShot: (s) => {
      const jb = carrierOf(jobs, s.id);
      stand(name, fid, { scene: scene.id, shot: s.id, job: jb && jb.id });
      navigate(`${stepHref(name, fid, "storyboard", scene.id)}/${encodeURIComponent(s.id)}`);
    },
    onJob: (j) => {
      stand(name, fid, { scene: scene.id, job: j.id });
      go("shoot", j.id);
    },
    onAddScene: () => openSceneAdd(ctx(), (sid) => go("storyboard", sid)),
    onNoShot: (g) => addShot(ctx(), scene, g),
    onBeatShot: (n) => addShot(ctx(), scene, {}, n),
    // one more at the end of each row: after what is chosen in it, else the last
    more: {
      beat: ["Beat", "Add a beat to this scene", () => addBeat(ctx(), scene)],
      shot: ["Shot", at.shot ? "Add a shot after the one that is chosen" : "Add a shot at the end", () => addShot(ctx(), scene, at.shot && scene.shots.some((s) => s.id === at.shot) ? { after: at.shot } : {})],
      job: ["Take", "Add a take for this scene's shots", () => addJob()],
    },
    onNoRun: (some) => addJob(some.map((s) => s.id)),
    onLoose: () => go("storyboard", scene.id),
    onEarlier: () => { state.earlier = !state.earlier; renderHead(); },
  });
}

// ----------------------------------------------------------------------------- the scene's rows under the top bar
let headSeq = 0;
let headRead = null; // {name, fid, F}: what the rows were last drawn from

/** Storyboard and Shoot stand under the open scene's rows. Cut and the 3D Blockout draw those
    themselves, on their own clock, and have the scenes to choose from when there are more than one. The steps that look at the whole film have nothing here. */
async function renderHead(fresh = false) {
  const name = state.project;
  const fid = state.film;
  const mine = ++headSeq;
  if (!name || !fid || !state.data || !IN_SCENE.includes(state.tab)) return void clear(els.head);
  if (headRead && headRead.name === name && headRead.fid === fid && ((headRead.F.board || {}).scenes || []).some((s) => s.id === here().scene)) paintHead(headRead.F); // the scene that was pressed stands out at once; what changed meanwhile follows
  let F;
  try {
    const reads = readFilm(name, state.data, { fresh, film: fid });
    F = { board: await reads.board, takes: await reads.takes };
  } catch {
    return;
  }
  if (mine !== headSeq || name !== state.project || fid !== state.film) return;
  headRead = { name, fid, F };
  paintHead(F);
}

function paintHead(F) {
  const el = OWN_CLOCK.includes(state.tab) && sceneRows().length < 2 ? null : buildScene(F);
  const old = els.head.querySelector(".sv");
  if (el && old && el.outerHTML === old.outerHTML) return; // nothing in it changed: its pictures stay as they are
  const was = old && old.querySelector(".sv-scroll");
  const [key, left] = [old && old.contains(document.activeElement) ? document.activeElement.dataset.key : null, was ? was.scrollLeft : 0];
  clear(els.head);
  if (!el) return;
  els.head.appendChild(el);
  const now = el.querySelector(".sv-scroll");
  if (now) now.scrollLeft = left;
  const again = key && [...el.querySelectorAll("[data-key]")].find((x) => x.dataset.key === key);
  if (again) again.focus({ preventScroll: true });
}

/** Whether the conversation is on screen: not on a page of no world, not while it is hidden or its sheet is closed. */
function panelShown() {
  const on = document.body.classList;
  return !!state.space && (narrow.matches ? on.contains("sheet-open") : !on.contains("dock-closed"));
}

// Shoot, Cut and the 3D Blockout are for looking: the picture has the room there, and the conversation is a press away. Each sort of page keeps
// its own choice.
const looking = () => ["blockout", "shoot", "cut"].includes(state.tab);
const dockKey = () => (looking() ? `${DOCK_KEY}.look` : DOCK_KEY);
function foldDock() {
  if (els.dock.contains(document.activeElement)) return; // they are writing in it
  let kept = null;
  try { kept = localStorage.getItem(dockKey()); } catch { /* no storage: as it starts */ }
  document.body.classList.toggle("dock-closed", kept ? kept === "closed" : looking());
}

function setDock(open) {
  if (narrow.matches) {
    document.body.classList.toggle("sheet-open", open);
    renderTop();
    if (open) panel.focusComposer();
    else if (dockToggle) dockToggle.focus();
    return;
  }
  document.body.classList.toggle("dock-closed", !open);
  try {
    localStorage.setItem(dockKey(), open ? "open" : "closed");
  } catch {
    // private mode: the choice just does not persist
  }
  renderTop();
}

// ----------------------------------------------------------------------------- the dock's width
// Dragged by its left edge (or the arrow keys on the edge), 320 to 640 px, remembered. With nothing remembered the
// stylesheet's default holds: 400 px when the window is 1400 px or wider, 340 below. The page keeps at least 420 px.
const DOCK_W_KEY = "film-desk.dock-w";
const DOCK_MIN = 320;
const DOCK_MAX = 640;
const PAGE_MIN = 420;

function dockLimit() {
  return Math.max(DOCK_MIN, Math.min(DOCK_MAX, window.innerWidth - PAGE_MIN));
}

function setDockWidth(px, remember) {
  const app = document.getElementById("app");
  if (px === null) {
    app.style.removeProperty("--dock-w");
    return;
  }
  const w = Math.round(Math.max(DOCK_MIN, Math.min(dockLimit(), px)));
  app.style.setProperty("--dock-w", `${w}px`);
  edge.setAttribute("aria-valuenow", String(w));
  if (remember) {
    try {
      localStorage.setItem(DOCK_W_KEY, String(w));
    } catch {
      // private mode: the width just does not persist
    }
  }
}

const edge = h("div", {
  class: "dock-edge", tabindex: "0",
  attrs: { role: "separator", "aria-orientation": "vertical", "aria-label": "Conversation width", "aria-valuemin": String(DOCK_MIN), "aria-valuemax": String(DOCK_MAX), title: "Drag to resize the conversation" },
});

function mountDockEdge() {
  els.dock.appendChild(edge);
  let stored = null;
  try {
    stored = Number(localStorage.getItem(DOCK_W_KEY)) || null;
  } catch {
    stored = null;
  }
  if (stored) setDockWidth(stored, false);
  const current = () => els.dock.getBoundingClientRect().width;
  edge.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    edge.setPointerCapture(e.pointerId);
    edge.classList.add("drag");
    document.body.classList.add("resizing");
    const move = (ev) => setDockWidth(window.innerWidth - ev.clientX, false);
    const up = () => {
      edge.classList.remove("drag");
      document.body.classList.remove("resizing");
      edge.removeEventListener("pointermove", move);
      edge.removeEventListener("pointerup", up);
      edge.removeEventListener("pointercancel", up);
      setDockWidth(current(), true);
    };
    edge.addEventListener("pointermove", move);
    edge.addEventListener("pointerup", up);
    edge.addEventListener("pointercancel", up);
  });
  edge.addEventListener("keydown", (e) => {
    const step = e.shiftKey ? 64 : 16;
    if (e.key === "ArrowLeft") setDockWidth(current() + step, true);
    else if (e.key === "ArrowRight") setDockWidth(current() - step, true);
    else return;
    e.preventDefault();
  });
  edge.addEventListener("dblclick", () => {
    try {
      localStorage.removeItem(DOCK_W_KEY);
    } catch {
      // nothing stored to forget
    }
    setDockWidth(null);
  });
  // a narrower window keeps the page's share: a remembered width gives way, and comes back when there is room
  window.addEventListener("resize", () => {
    let want = null;
    try {
      want = Number(localStorage.getItem(DOCK_W_KEY)) || null;
    } catch {
      want = null;
    }
    if (want) setDockWidth(want, false);
  });
}

// ----------------------------------------------------------------------------- start
async function start() {
  try {
    state.health = await api.health();
    setAssistants(state.health);
    namePaid(state.health);
  } catch (e) {
    clear(els.view).appendChild(h("div", { class: "banner red" }, errorText(e)));
    return;
  }
  mountDockEdge();
  panel = mountPanel(els.dock, { health: state.health, refreshHealth, onTurnDone, refreshThreads, threads: threadList, setDock, panelShown, navMark, follow: followTo, changed, turnBegan: () => { if (state.tab === "shoot") updateView(); }, viewCtx: () => ctx(), renamed: () => { renderTop(); renderHead(); updateView(); }, buildEnded: () => { updateView(); } });
  onChosenGone(() => { renderTop(); renderHead(); updateView(); });
  setReviewStarter((change) => panel.review({ change })); // a save pressed with "agent review"
  bindKeys({ root: els.main, dock: els.dock, view: () => state.view, jump });
  // one key to the composer: "/" outside a field, or Ctrl+/ anywhere
  document.addEventListener("keydown", (e) => {
    if (e.key !== "/" || e.altKey || e.metaKey || overlayOpen() || !state.space) return;
    const t = e.target;
    const field = !!t && (t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName));
    if (field && !e.ctrlKey) return;
    if (!field && e.ctrlKey) return;
    e.preventDefault();
    setDock(true);
    panel.focusComposer();
  });
  // the sheet (below 1100 px): Escape closes it and the focus goes back to the top bar's Claude button
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || e.defaultPrevented || !narrow.matches || !document.body.classList.contains("sheet-open") || overlayOpen()) return;
    if (!els.dock.contains(document.activeElement) && document.activeElement !== document.body) return;
    e.preventDefault();
    setDock(false);
  });
  narrow.addEventListener("change", () => renderTop());
  document.addEventListener("mousedown", (e) => {
    for (const m of topMenus) if (m.open && !m.contains(e.target)) m.open = false;
  });
  try {
    await refreshProjects();
  } catch (e) {
    toast(errorText(e), "error");
  }
  window.addEventListener("hashchange", route);
  await route();
  setInterval(poll, POLL_MS);
  setInterval(pollWorlds, WORLDS_MS);
}

window.addEventListener("unhandledrejection", (e) => {
  console.error(e.reason);
  toast(errorText(e.reason), "error");
});

startTooltips();
start();
