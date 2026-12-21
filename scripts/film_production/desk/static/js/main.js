// Film Desk: the shell. Routes, the top bar (the project menu, the views, the spend and the tools), the head (the
// slim strip of the film on every project view but Film, which draws its own), the Claude dock and the refresh poll.
// Views live in ./views/ and follow one shape: export default { mount(el, ctx), update?(ctx), unmount?() }.

import { api } from "./api.js";
import { h, add, clear, fmt, toast, errorText, button, closeOverlays, overlayOpen, setThreadLookup, paintDiscussButtons } from "./ui.js";
import { setRamifyStarter } from "./form.js";
import board, { newProject } from "./views/board.js";
import film from "./views/film.js";
import editor from "./views/editor.js";
import platform from "./views/platform.js";
import story from "./views/story.js";
import refs from "./views/refs.js";
import takes from "./views/takes.js";
import storyboard from "./views/storyboard.js";
import timeline from "./views/timeline.js";
import { mountPanel, PLATFORM_SPACE } from "./claude.js";
import { loadFilm, layFilm, buildStrip } from "./filmstrip.js";

const TABS = [
  // #/p/<p>/film/<job:jid | scene:sid>: Film with that stretch selected (params ["film", key])
  { id: "", label: "Film", view: film, focus: "the film" },
  // #/p/<p>/editor/<scene or "project">/<part>: params [scene or "project", part]
  { id: "editor", label: "Editor", view: editor, focus: "the editor" },
  { id: "text", label: "Story", view: story, focus: "the story and script" },
  { id: "refs", label: "References", view: refs, focus: "the references" },
  { id: "story", label: "Storyboard", view: storyboard, focus: "the storyboard" },
  { id: "takes", label: "Takes", view: takes, focus: "the takes" },
  { id: "timeline", label: "Timeline", view: timeline, focus: "the timeline" },
];
const DOCK_KEY = "film-desk.dock";
const POLL_MS = 5000;

const els = {
  top: document.getElementById("topbar"),
  head: document.getElementById("head"),
  view: document.getElementById("view"),
  dock: document.getElementById("dock"),
};
// below 1100 px the conversation is a sheet over the page, opened from the top bar
const narrow = window.matchMedia("(max-width: 1099px)");

const state = {
  health: null,
  projects: null, // the last GET /api/projects answer
  project: null, // the open project's name
  data: null, // the last GET /api/projects/<p> answer
  tab: "",
  params: [],
  view: null, // the mounted view module
  focus: null,
  run: false, // a paid take is going for the open project (from the rev poll)
};
let panel = null;
let routeSeq = 0;
let polling = false;
// The open project's discussions: one GET /threads answer, refreshed on project load and after each turn.
const threads = { project: null, list: [], byKey: new Map(), seq: 0 };

// ----------------------------------------------------------------------------- routes
function parseHash() {
  let parts;
  try {
    parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
  } catch {
    parts = [];
  }
  if (parts[0] === "platform") return { project: null, tab: "platform", params: [] };
  if (parts[0] !== "p" || !parts[1]) return { project: null, tab: "", params: [] };
  if (parts[2] === "film") return { project: parts[1], tab: "", params: parts.slice(2) };
  const tab = TABS.some((t) => t.id && t.id === parts[2]) ? parts[2] : "";
  // an address naming a tab this desk does not have goes to the project's Film address
  return { project: parts[1], tab, params: parts.slice(tab ? 3 : 2), unknownTab: !tab && parts.length > 2 };
}

function navigate(hash) {
  if (location.hash === hash) route();
  else location.hash = hash;
}

function projectHash(name, tab = "") {
  return `#/p/${encodeURIComponent(name)}${tab ? "/" + tab : ""}`;
}

function ctx() {
  return {
    project: state.project,
    params: state.params,
    head: state.tab === "" && state.project ? els.head : null,
    runChanged: state.runChanged,
    data: state.data,
    health: state.health,
    projects: state.projects,
    navigate,
    refreshProject,
    refreshAll,
    refreshProjects,
    setFocus,
    askClaude,
    discuss,
    ramify,
    threads: threadList,
    threadInfo,
  };
}

/** The open project's threads, newest first, as GET /threads lists them ([] before they load). */
function threadList() {
  return threads.project === state.project ? threads.list : [];
}

/** One thread's summary {key, kind, id, label, turns, last_at, last_role, proposal}, or null when it has no file yet. */
function threadInfo(key) {
  return threads.project === state.project ? threads.byKey.get(key) || null : null;
}

async function refreshThreads() {
  const name = state.project;
  const seq = ++threads.seq;
  if (!name) {
    threads.project = null;
    threads.list = [];
    threads.byKey = new Map();
    paintDiscussButtons();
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
  threads.byKey = new Map(list.map((t) => [t.key, t]));
  paintDiscussButtons();
  if (panel) panel.threadsChanged();
}

async function route() {
  const seq = ++routeSeq;
  closeOverlays(); // an open dialog belongs to the page it was opened on: leaving cancels it
  const r = parseHash();
  if (r.unknownTab) {
    location.replace(projectHash(r.project)); // the hashchange routes again
    return;
  }
  const projectChanged = r.project !== state.project;
  const module = r.project ? TABS.find((t) => t.id === r.tab).view : r.tab === "platform" ? platform : board;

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
    state.data = null;
    state.run = false;
    panel.setProject(space);
    refreshThreads().catch(() => {}); // the lookups answer only for the open project, so old counts never show
    if (r.project) {
      try {
        state.data = await api.project(r.project);
        panel.retitle();
      } catch (e) {
        toast(errorText(e), "error");
        if (seq === routeSeq) navigate("#/");
        return;
      }
      if (seq !== routeSeq) return;
    }
  }
  state.tab = r.tab;
  state.params = r.params;
  renderTop();

  if (projectChanged || module !== state.view) {
    if (state.view && state.view.unmount) state.view.unmount();
    state.view = module;
    stopHead();
    clear(els.head);
    renderHead();
    clear(els.view);
    els.view.scrollTop = 0;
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

function defaultFocus() {
  if (!state.project) return null;
  const tab = TABS.find((t) => t.id === state.tab);
  return { view: tab.id || "film", label: `${tab.focus} of ${state.data ? state.data.title : state.project}` };
}

function setFocus(focus) {
  state.focus = focus;
  if (panel) panel.setFocus(focus);
}

/** The general conversation, in Do mode: prefill `text`, or send it at once with {send: true}. */
function askClaude(text, { send = false } = {}) {
  discuss("project", null, { mode: "do", text, send });
}

/**
 * Open the dock on one item's thread. key: "project" or "<kind>:<id>"; label: the item in words (the head shows the
 * server's label once the thread loads); mode: ask | review | revise | do (omitted: the thread keeps its mode);
 * text: prefill the box; send: send `text` at once. A dialog or lightbox the button sat in is closed first, as
 * cancelled, so the dock can take focus.
 */
function discuss(key, label, { mode, text, send = false } = {}) {
  if (!state.space) return;
  closeOverlays();
  setDock(true);
  panel.discuss(key, label, { mode, text, send });
}

// ----------------------------------------------------------------------------- data
async function refreshProjects() {
  state.projects = await api.projects();
  renderTop();
  return state.projects;
}

/** Refetch the open project and redraw the shell around the view. Views call this after any write. */
async function refreshProject() {
  const name = state.project;
  if (!name) return null;
  const data = await api.project(name);
  if (name !== state.project) return data;
  state.data = data;
  if (panel) panel.retitle();
  renderTop();
  renderHead();
  refreshProjects().catch(() => {});
  return data;
}

/**
 * After a write from a form: refetch the project and update the open view. refreshProject alone takes the new rev, so
 * the poll would never see the change and the view would keep its old answer.
 */
async function refreshAll() {
  const data = await refreshProject();
  await updateView();
  return data;
}

async function poll() {
  if (polling || document.hidden || !state.project || !state.data) return;
  polling = true;
  try {
    const name = state.project;
    const { rev, run } = await api.rev(name);
    if (name !== state.project) return;
    if (Boolean(run) !== state.run) {
      state.run = Boolean(run);
      renderTop();
      // a run started or ended without a ledger write: the strip's lamps read the run again
      state.runChanged = true;
      if (state.data && rev === state.data.rev) {
        renderHead(true);
        await updateView();
      }
      state.runChanged = false;
    }
    if (state.data && rev !== state.data.rev) {
      await refreshProject();
      await updateView();
    }
  } catch {
    // the server is away; the next thing the director does will say so
  } finally {
    polling = false;
  }
}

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
}

// ----------------------------------------------------------------------------- the conversation leads
// Follow: the first change of a turn opens its item, unless the director moved during the turn, a dialog is up, or
// they are typing in a field of the page.
const follow = { userNav: 0, hash: null };
let changedTimer = 0;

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
  follow.hash = link;
  location.hash = link;
  return true;
}

/** A turn changed the model: reread the project and update the open view (at most every 800 ms). */
function changed() {
  if (changedTimer) return;
  changedTimer = setTimeout(() => {
    changedTimer = 0;
    if (state.project) refreshAll().catch(() => {});
    else if (state.space === PLATFORM_SPACE) Promise.resolve(updateView()).catch(() => {});
  }, 800);
}

/** A ramifications review in an item's discussion; resolves "started" or why it did not start. */
function ramify(item, label, opts = {}) {
  if (!state.project) return "There is no project open.";
  return panel.ramify(item, label, opts);
}

// ----------------------------------------------------------------------------- shell rendering
// what each tool is wired to, in plain words: live (the real tool), stand-in (a test tool), not set up
const RUN_STATE = { live: "live", test: "stand-in", none: "not set up" };

function toolLines() {
  const H = state.health || {};
  const rows = [["paid takes", H.runner], ["this PC", H.local], ["Gemini", H.reviewer], ["voice", H.voice]];
  const out = rows.filter(([, v]) => typeof v === "string").map(([k, v]) =>
    h("span", { class: `top-tool ${v}` }, k, h("b", {}, RUN_STATE[v] || v)));
  if (H.claude && !H.claude.found) out.unshift(h("span", { class: "top-tool missing" }, "Claude Code", h("b", {}, "not found")));
  return h("div", { class: "top-tools", attrs: { "aria-label": "What each tool is wired to" } }, out);
}

/** The project menu: every project with its step line, then All projects and New project. */
function projectMenu() {
  const list = (state.projects && state.projects.projects) || [];
  const d = state.data;
  const label = state.project ? (d ? d.title || d.name : state.project) : state.tab === "platform" ? "Platform" : "All projects";
  const menu = h("details", { class: "top-menu" });
  const summary = h("summary", { title: d && d.format_line ? d.format_line : "", attrs: { "aria-label": `${label}: choose a project` } }, label);
  const close = (focus) => { menu.open = false; if (focus) summary.focus(); };
  const items = [
    ...list.map((p) => h("a", { class: `top-menu-item${p.name === state.project ? " on" : ""}`, href: projectHash(p.name), title: p.format_line || p.name, on: { click: () => close(false) } },
      h("span", {}, p.title || p.name, p.waiting ? h("span", { class: "wait" }, `  ${p.waiting} ${p.waiting === 1 ? "waits" : "wait"}`) : null),
      h("span", { class: "sub" }, p.error ? "ledger problem" : p.next && p.next.step ? fmt.step(p.next.step) : "every step done"))),
    list.length ? h("div", { class: "top-menu-rule" }) : null,
    h("a", { class: `top-menu-item${!state.project && state.tab !== "platform" ? " on" : ""}`, href: "#/", on: { click: () => close(false) } }, "All projects"),
    h("button", { type: "button", class: "top-menu-item btn ghost", on: { click: () => { close(false); newProject(ctx()); } } }, "New project"),
    h("div", { class: "top-menu-rule" }),
    toolLines(),
  ];
  add(menu, summary, h("div", { class: "top-menu-list", attrs: { role: "menu" } }, items));
  menu.addEventListener("toggle", () => {
    if (menu.open) {
      const first = menu.querySelector(".top-menu-item.on") || menu.querySelector(".top-menu-item");
      if (first) first.focus();
    }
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
  topMenu = menu;
  return menu;
}

let dockToggle = null;
let topMenu = null; // the open project menu closes on a press anywhere outside it (one listener, set in start)

function renderTop() {
  clear(els.top);
  const d = state.project ? state.data : null;
  const spent = d ? d.spend.takes_usd + d.spend.costs_usd : 0;
  const space = state.project || state.tab === "platform";
  const open = narrow.matches ? document.body.classList.contains("sheet-open") : !document.body.classList.contains("dock-closed");
  dockToggle = space ? button(narrow.matches ? "Claude" : open ? "Hide Claude" : "Claude", { kind: "ghost small", onClick: () => setDock(!open) }) : null;
  if (dockToggle) {
    dockToggle.setAttribute("aria-expanded", open ? "true" : "false");
    dockToggle.setAttribute("aria-controls", "dock");
  }
  add(els.top,
    projectMenu(),
    d ? h("nav", { class: "top-nav", attrs: { "aria-label": "Views of the project" } }, TABS.map((t) =>
      h("a", { href: projectHash(d.name, t.id), attrs: t.id === state.tab ? { "aria-current": "page" } : {} }, t.label))) : null,
    h("div", { class: "top-right" },
      d && state.run ? h("a", { class: "top-running", href: projectHash(d.name, "takes") }, "a take is rendering") : null,
      d ? h("span", { class: "top-spend", title: d.spend.unpriced ? `${d.spend.unpriced} ${d.spend.unpriced === 1 ? "take" : "takes"} not priced` : "" }, h("b", {}, fmt.money(spent)), " spent") : null,
      toolLines(),
      h("a", { class: "top-platform", href: "#/platform", attrs: state.tab === "platform" && !state.project ? { "aria-current": "page" } : {} }, "Platform"),
      dockToggle));
}

// ----------------------------------------------------------------------------- the slim strip
let headStrip = null;
let headSeq = 0;

function stopHead() {
  if (headStrip) headStrip.stop();
  headStrip = null;
}

/** The slim strip under the top bar on every project view but Film (Film draws its statement and the big strip). */
async function renderHead(fresh = false) {
  const name = state.project;
  if (!name || state.tab === "" || !state.data) {
    if (!name) {
      stopHead();
      clear(els.head);
    }
    return;
  }
  const mine = ++headSeq;
  let F;
  try {
    F = await loadFilm(name, state.data, { fresh });
  } catch {
    return;
  }
  if (mine !== headSeq || name !== state.project || state.tab === "") return;
  const tab = state.tab;
  const p = state.params;
  const selected = tab === "takes" && p[0] ? `job:${p[0]}` : tab === "story" && p[0] ? `scene:${p[0]}` : null;
  stopHead();
  headStrip = buildStrip(layFilm(F), {
    slim: true,
    selected,
    onPick: (st) => {
      if (state.tab === "story") navigate(`${projectHash(name, "story")}/${encodeURIComponent(st.sid)}`);
      else if (state.tab === "takes" && st.kind === "job") navigate(`${projectHash(name, "takes")}/${encodeURIComponent(st.job.id)}`);
      else navigate(`${projectHash(name)}/film/${encodeURIComponent(st.select)}`);
    },
  });
  clear(els.head).appendChild(headStrip.el);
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
    localStorage.setItem(DOCK_KEY, open ? "open" : "closed");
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
    if (localStorage.getItem(DOCK_KEY) === "closed") document.body.classList.add("dock-closed");
  } catch {
    // no storage: the dock starts open
  }
  try {
    state.health = await api.health();
  } catch (e) {
    clear(els.view).appendChild(h("div", { class: "banner red" }, errorText(e)));
    return;
  }
  setThreadLookup(threadInfo);
  mountDockEdge();
  panel = mountPanel(els.dock, { health: state.health, onTurnDone, refreshThreads, threads: threadList, setDock, navMark, follow: followTo, changed, viewCtx: () => ctx() });
  // a save made with "Review ramifications" ticked starts the review in the changed item's discussion
  setRamifyStarter((change) => (change && change.item ? ramify(change.item, null, { change: change.id, fields: change.fields }) : "no change"));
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
  document.addEventListener("mousedown", (e) => { if (topMenu && topMenu.open && !topMenu.contains(e.target)) topMenu.open = false; });
  try {
    await refreshProjects();
  } catch (e) {
    toast(errorText(e), "error");
  }
  window.addEventListener("hashchange", route);
  await route();
  setInterval(poll, POLL_MS);
}

window.addEventListener("unhandledrejection", (e) => {
  console.error(e.reason);
  toast(errorText(e.reason), "error");
});

start();
