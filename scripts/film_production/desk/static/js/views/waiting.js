// barsheet: For you (#/waiting), outside any world: what waits for the director, world by world: a take to watch, a run
// that failed, a take that is paid for and not here. Under it, one line for each thing a change left behind, with the
// press that brings it up to date (outofdate.js). The count in the top bar is the first part alone.

import { act, face } from "../icons.js";
import { api } from "../api.js";
import { h, add, clear, button, errorText, spinner } from "../ui.js";
import { stepHref } from "../nav.js";
import { ruleItem, ruleThere } from "../keys.js";
import { setBar } from "../bar.js";
import { clearFailed, notMadeLabel, textRowHref } from "./film.js";
import { behindRows } from "../outofdate.js";
import { markOf } from "../kinds.js";

const arr = (x) => (Array.isArray(x) ? x : []);
let live = null; // {el, ctx, worlds, behind: Map, seq, list, head, less}

/** The page of a waiting item, or of a take or version the jump box found, in its own film (a scene in no film: the world's page). */
export function pageOf(world, w) {
  if (w.scene && !w.film) return stepHref(world.name);
  const at = (step, ...items) => stepHref(world.name, w.film, step, items[0]) + items.slice(1).map((x) => `/${encodeURIComponent(x)}`).join("");
  if (["failed", "unfetched", "unanswered"].includes(w.kind)) return at("shoot", w.job);
  if (w.take) return at("shoot", w.take.job, w.take.n);
  if (!w.scene) return textRowHref(world.name, w, arr(world.films)[0] && world.films[0].id);
  if (w.review.kind === "prompt") return at("shoot", w.review.scope);
  if (w.review.kind === "refs") return at("assets");
  return w.review.scope === w.scene ? at("storyboard", w.scene) : at("storyboard", w.scene, w.review.scope);
}

const rowKey = (world, w) => JSON.stringify([world.name, w.kind, w.job, w.asked || (w.take && w.take.n)]);
const WAITS = { // {kind: [its mark, what is said of it when nothing else is, the press]}
  take: [["take", "waits"], "", act("watch", "Watch it")], failed: [["job", "failed"], "failed", act("open", "Open the take")], unfetched: [["job", "unfetched"], "paid, not here yet", act("fetch", "Fetch it")], unanswered: [["job", "no_answer"], "it got no answer", act("open", "Open the take")] };

function row(L, world, w) {
  const [is, what, go] = WAITS[w.kind];
  const key = rowKey(world, w);
  const film = arr(world.films).length > 1 ? (arr(world.films).find((f) => f.id === w.film) || {}).title : "";
  const none = w.kind === "failed" ? act("aside") : w.kind === "unanswered" ? notMadeLabel(w) : null;
  const clearIt = none ? button(none, { small: true, kind: "ghost", onClick: async () => {
    clearIt.disabled = true;
    if (await clearFailed(world.name, w) && live === L) {
      L.ctx.refreshProjects().catch(() => {});
      await look(L);
    }
    clearIt.disabled = false;
  } }) : null;
  const open = ruleThere(h("a", { class: "btn small", href: pageOf(world, w), dataset: { fk: key } }, face(go)));
  return ruleItem(h("div", { class: "fl-row" }, markOf(...is),
    h("div", { class: "fl-row-text" }, h("b", {}, w.title),
      h("span", { class: "muted" }, [film === world.title ? "" : film, w.place, w.said || what].filter(Boolean).map((s) => s[0].toUpperCase() + s.slice(1)).join(". "))),
    h("div", { class: "fl-row-acts" }, clearIt, open)), key, `${w.title}, ${w.place}`);
}

function draw(L) {
  if (!L.worlds) return;
  const held = document.activeElement && L.list.contains(document.activeElement) ? document.activeElement.dataset.fk : null;
  const all = new Map(L.worlds.map((x) => [x.name, x]));
  for (const [name, x] of L.behind) if (!all.has(name) && x.rows().length) all.set(name, { name, title: x.title, films: [], items: [] });
  const worlds = [...all.values()];
  add(clear(L.list), worlds.map((x) => {
    const late = L.behind.has(x.name) ? L.behind.get(x.name).rows() : [];
    return h("section", { class: "for-you" },
      h("h2", {}, x.error ? x.title : h("a", { href: stepHref(x.name, null) }, x.title)),
      x.error ? h("p", { class: "red" }, "This world could not be read. ", h("a", { href: "#/" }, h("u", {}, "All worlds")), " says why.") : null,
      arr(x.items).map((w) => row(L, x, w)),
      late.length ? [h("h3", {}, "Behind a change"), late] : null);
  }), worlds.length ? null : h("p", { class: "muted" }, "Nothing waits for you."));
  L.less.textContent = L.reading ? "Reading what your changes left behind" : "Older versions are not listed: each says on itself what it was made from.";
  if (held) {
    const again = [...L.list.querySelectorAll("[data-fk]")].find((el) => el.dataset.fk === held);
    if (again) again.focus({ preventScroll: true });
  }
}

/** Read what waits again; the page is redrawn only when it changed. */
async function look(L) {
  const mine = ++L.seq;
  const d = await api.waiting();
  if (live !== L || mine !== L.seq) return;
  const worlds = arr(d.worlds);
  if (L.worlds && JSON.stringify(worlds) === JSON.stringify(L.worlds)) return;
  L.worlds = worlds;
  draw(L);
}

/** What is behind a change in one world, read once and again after a press here. */
async function lookBehind(L, name, title) {
  try {
    const [d, model] = await Promise.all([api.outOfDate(name), api.model(name)]);
    if (live !== L) return;
    L.behind.set(name, { title, rows: () => behindRows({ project: name, ctx: { ...L.ctx, project: name }, film: { model } }, d, () => lookBehind(L, name, title)) });
    draw(L);
  } catch {
    // the world's own page says what cannot be read
  }
}

export default {
  async mount(el, ctx) {
    const L = { el, ctx, worlds: null, behind: new Map(), seq: 0, reading: true };
    live = L;
    setBar(null);
    L.less = h("p", { class: "small faint" });
    L.list = h("div", {}, spinner());
    add(el, h("div", { class: "fl-work wq" }, h("h1", {}, "For you"), L.list, L.less));
    const known = ctx.refreshProjects().catch(() => {}); // the count in the top bar and the rows from the same moment
    try {
      await look(L);
    } catch (e) {
      if (live === L) add(clear(L.list), h("div", { class: "banner red" }, errorText(e)));
      return;
    }
    await known;
    for (const p of arr(L.ctx.projects && L.ctx.projects.projects)) {
      if (live !== L) return;
      if (!p.error) await lookBehind(L, p.name, p.title || p.name);
    }
    L.reading = false;
    if (live === L) draw(L);
  },

  /** The shell calls this on its slow beat. */
  async update(ctx) {
    const L = live;
    if (!L) return;
    L.ctx = ctx;
    await look(L);
  },

  unmount() {
    live = null;
  },
};
