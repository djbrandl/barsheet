// barsheet: the worlds (#/). One card per world (a project folder and its ledger), and a way to start a new one.
// Renders from ctx.projects (the shell fetched it); refreshProjects() keeps it current.

import { whyNot } from "../models.js";
import { act } from "../icons.js";
import { api } from "../api.js";
import { openArchive } from "../backups.js";
import { h, add, clear, fmt, field, modal, errorText, toast } from "../ui.js";
import { setBar } from "../bar.js";
import { stepHref, stayer } from "../nav.js";

let live = null; // {el, ctx, others: open state of the "other folders" fold}

/** A world's way in: its only film's strip, else the world page (the shell decides). */
function projectHref(name) {
  return `#/p/${encodeURIComponent(name)}/f`;
}

/** The picture a world or a film is known by, or its place while there is none. `face`: {url, kind}. */
export function facePicture(face, words = "No picture yet") {
  const box = h("div", { class: "face" });
  const none = () => { box.classList.add("none"); clear(box).append(words); };
  if (!face) none();
  else add(box, face.kind === "video" ? h("video", { src: `${face.url}#t=1`, preload: "metadata", muted: true, tabindex: "-1", attrs: { "aria-hidden": "true" }, on: { error: none } }) : h("img", { src: face.url, alt: "", loading: "lazy", on: { error: none } }));
  return box;
}

/** What waits in it for the director, else what comes next. */
export function standsAt(waiting, next) {
  if (waiting) return h("div", { class: "you" }, `${waiting} ${waiting === 1 ? "thing waits" : "things wait"} for you`);
  return h("div", { class: "muted" }, !next ? "Nothing is missing" : next.act === "finish" ? next.words : `Next: ${next.words}`);
}

function projectCard(p) {
  if (p.error) {
    return h("div", { class: "face-card" }, facePicture(null, "It cannot be opened"),
      h("div", { class: "face-title" }, p.title || p.name), h("div", { class: "red small" }, p.error));
  }
  return h("a", { class: "face-card", href: projectHref(p.name) }, facePicture(p.face),
    h("div", { class: "face-title" }, p.title || p.name),
    standsAt(p.waiting, p.next),
    h("div", { class: "small faint" }, [p.films > 1 ? `${p.films} films` : "", p.updated ? `last changed ${fmt.date(p.updated)}` : ""].filter(Boolean).join(", ")));
}

function othersFold(others) {
  if (!others || !others.length) return null;
  const n = others.length;
  const fold = h("details", { class: "lib-fold", open: !!live.othersOpen, on: { toggle: (e) => { if (live) live.othersOpen = e.currentTarget.open; } } },
    h("summary", {}, `${n} other ${n === 1 ? "folder" : "folders"} that ${n === 1 ? "holds" : "hold"} no world`),
    h("ul", { class: "lib-plain" }, others.map((o) =>
      h("li", {},
        h("span", { class: "mono" }, o.name),
        h("span", { class: "faint small" }, o.ledger === "other" ? "  has a ledger of another kind" : "  no ledger")))));
  return fold;
}

function draw() {
  const L = live;
  if (!L) return;
  const top = L.el.scrollTop;
  const data = L.ctx.projects;
  clear(L.el);
  const list = (data && data.projects) || [];
  L.el.appendChild(h("div", { class: "fl-work faces" }, h("h1", {}, "Your worlds"),
    whyNot("") ? h("p", {}, "No AI is set up on this PC yet, so nothing here can write or answer for you. ", h("a", { href: "#/health" }, "Choose who answers")) : null,
    list.length ? h("div", { class: "face-grid" }, list.map(projectCard)) : h("p", { class: "muted" }, "No worlds yet. A world holds the films that share its people and places."),
    othersFold(data && data.others)));
  setBar({ state: list.length ? `${list.length} ${list.length === 1 ? "world" : "worlds"}` : "", main: { label: act("add_world"), onClick: () => newProject(L.ctx) }, what: "the worlds",
    more: [[act("upload", "Open an Archive as a World"), () => openArchive(L.ctx)]] });
  L.el.scrollTop = top;
}

/** A folder's name from a title: letters, digits and _, and none that is taken. */
function folderFor(title, taken) {
  const plain = title.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 60) || "world";
  let name = plain;
  for (let i = 2; taken.has(name); i++) name = `${plain}_${i}`;
  return name;
}

/** A new world asks for its title alone; its first film has the same, and opens on its idea. */
export function newProject(ctx) {
  const title = h("input", { class: "input", type: "text", autocomplete: "off", placeholder: "What the world, or its first film, is called" });
  const problem = h("div", { class: "hint red", attrs: { role: "alert" } });
  let busy = false;
  const submit = async () => {
    const ti = title.value.trim();
    if (busy) return;
    if (!ti) {
      problem.textContent = "Give it a title. You can change it later.";
      return title.focus();
    }
    busy = true;
    problem.textContent = "";
    const stayed = stayer();
    try {
      const all = await api.projects();
      const taken = new Set([...(all.projects || []), ...(all.others || [])].map((p) => String(p.name).toLowerCase()));
      const res = await api.createProject({ name: folderFor(ti, taken), title: ti });
      m.close();
      await ctx.refreshProjects().catch(() => {}); // the world is there; the list catches up
      const film = ((await api.project(res.name)).films || [])[0];
      if (stayed()) ctx.navigate(film ? stepHref(res.name, film.id, "idea") : projectHref(res.name));
    } catch (e) {
      problem.textContent = errorText(e);
    } finally {
      busy = false;
    }
  };
  const m = modal({ title: act("add_world").words, body: [field("Title", title), h("p", { class: "small muted" }, "It is made for widescreen, 24 frames a second. The world's page and the film's change that."), problem],
    actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("add_world"), kind: "primary", onClick: () => submit() }] });
  title.addEventListener("keydown", (e) => { if (e.key === "Enter") submit(); });
  title.focus();
}

export default {
  async mount(el, ctx) {
    const L = { el, ctx, othersOpen: false };
    live = L;
    if (ctx.projects) draw();
    else el.appendChild(h("div", { class: "muted" }, "Reading your worlds..."));
    let fresh;
    try {
      fresh = await ctx.refreshProjects();
    } catch (e) {
      if (live !== L) return;
      if (!ctx.projects) clear(el).appendChild(h("div", { class: "banner red" }, errorText(e)));
      else toast(errorText(e), "error");
      return;
    }
    if (live !== L) return;
    // ctx is a snapshot taken before the fetch: carry the fresh answer forward
    L.ctx = Object.assign({}, ctx, { projects: fresh });
    draw();
  },

  update(ctx) {
    if (!live) return;
    live.ctx = ctx;
    draw();
  },

  unmount() {
    live = null;
  },
};
