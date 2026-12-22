// barsheet: Waiting on you (#/waiting), outside any world: every verdict waiting on the director, world by world. A row
// names the thing (a link to its own page), opens its file, says whether Gemini has reviewed a take, and takes Approve or
// Reject through the same dialogs and requests as that page (verdicts.js). After a verdict the row goes and the answer
// stays on top: what was ruled, a notice of a repeated failure, where a rejected take goes back to.

import { api } from "../api.js";
import { h, add, clear, fmt, button, errorText, emptyState, spinner, toast, attempt } from "../ui.js";
import { stepHref } from "../nav.js";
import { ruleVersion, approveTake, rejectTake, verdictNotices, routeView } from "../verdicts.js";
import { ruleItem, ruleKey } from "../keys.js";
import { phoneButton } from "../phonedesk.js";
import { sec, waitTitle, lookButton, textRowHref } from "./film.js";

const arr = (x) => (Array.isArray(x) ? x : []);
let live = null; // {el, ctx, worlds, sig, seq, busy, symptoms, said, list, head}

/** The page the item is ruled on in its own film (a scene in no film: the world's page). */
export function pageOf(world, w) {
  if (w.scene && !w.film) return stepHref(world.name);
  const at = (step, ...items) => stepHref(world.name, w.film, step, items[0]) + items.slice(1).map((x) => `/${encodeURIComponent(x)}`).join("");
  if (w.take) return at("pick", w.take.job, w.take.n);
  if (!w.scene) return textRowHref(world.name, w, arr(world.films)[0] && world.films[0].id);
  if (w.review.kind === "prompt") return at("shots", w.review.scope);
  if (w.review.kind === "refs") return at("assets");
  return w.review.scope === w.scene ? at("storyboard", w.scene) : at("storyboard", w.scene, w.review.scope);
}

/** The film (only in a world of several) and the scene an item belongs to. */
function partsOf(world, w) {
  const films = arr(world.films);
  const film = films.length > 1 ? films.find((f) => f.id === w.film) : null;
  return [film ? film.title || film.id : "", w.scene ? w.scene_name || w.scene : ""].filter(Boolean);
}

/** "The Hall, Later · One · Step 3/7 · storyboard". */
const placeOf = (world, w) => [...partsOf(world, w), w.film || w.scene ? "" : "the whole world's", fmt.step(w.step)].filter(Boolean).join(" · ");

const rowKey = (world, w) => JSON.stringify([world.name, w.take || w.review]);

async function rule(L, world, w, verdict) {
  if (L.busy) {
    toast("The last verdict is still being written. Press again in a moment.", "info");
    return;
  }
  L.busy = true;
  try {
    const title = waitTitle(w);
    const where = `, ${[...new Set([...partsOf(world, w), world.title])].join(", ")}`; // a film can carry its world's title
    let res;
    if (w.take && verdict === "reject") {
      if (!L.symptoms) L.symptoms = await attempt(async () => arr((await api.symptoms()).symptoms));
      if (!L.symptoms || live !== L) return;
      res = await rejectTake(world.name, w.take.job, w.take.n, L.symptoms, where);
    } else if (w.take) res = await approveTake(world.name, w.take.job, w.take.n, where);
    else res = await ruleVersion(world.name, { ...w.review, url: w.file && w.file.text_url }, verdict, `${title[0].toLowerCase()}${title.slice(1)}${where}`);
    if (!res || live !== L) return; // backed out or refused: the row may no longer wait, so the page is read again below
    const at = L.worlds.flatMap((x) => x.items.map((i) => rowKey(x, i))).indexOf(rowKey(world, w));
    L.worlds = L.worlds.map((x) => (x.name === world.name ? { ...x, items: x.items.filter((i) => i !== w && rowKey(x, i) !== rowKey(world, w)) } : x))
      .filter((x) => x.items.length || x.error);
    add(clear(L.said), h("div", { class: "wq-said" },
      h("div", {}, h("a", { href: pageOf(world, w) }, h("b", {}, `${title}${where}`)), verdict === "approve" ? " is approved." : " is rejected."),
      w.take ? [verdictNotices(res), routeView(world.name, w.film, res)] : null));
    draw(L);
    // the keyboard goes on from the row that took this one's place
    const rows = [...L.list.querySelectorAll('[data-fk$=" open"]')];
    (rows[Math.min(Math.max(at, 0), rows.length - 1)] || L.head).focus({ preventScroll: true });
  } finally {
    L.busy = false; // before the page is read again: the next row can be ruled on meanwhile
    if (live === L) {
      L.ctx.refreshProjects().catch(() => {}); // the counts in the top bar
      look(L).catch(() => {}); // the shell's slow beat reads it again
    }
  }
}

/** What Gemini has on a take, with the way to its facts: the clip alone must not pass for a reviewed one. */
function reportWords(world, w) {
  if (!w.take) return null;
  if (!w.gemini) return h("span", { class: "small muted" }, "No Gemini review yet");
  return h("a", { class: "small", href: pageOf(world, w), title: "Its facts are beside the take, on Pick" },
    h("u", {}, w.gemini.stale ? "Gemini's report is of an earlier file" : ["Gemini's report", fmt.date(w.gemini.date)].filter(Boolean).join(", ")));
}

function row(L, world, w) {
  const key = rowKey(world, w);
  const keyed = (el, what) => { if (el) el.dataset.fk = `${key} ${what}`; return el; };
  const name = waitTitle(w);
  const act = (verdict, label, kind) => {
    const b = keyed(ruleKey(button(label, { small: true, kind, onClick: () => rule(L, world, w, verdict) }), verdict), verdict);
    b.setAttribute("aria-label", `${label} ${name}, ${placeOf(world, w)}, ${world.title}`); // two scenes can each have a "Plan v1"
    return b;
  };
  return ruleItem(h("div", { class: "fl-row" },
    h("div", { class: "fl-row-text" },
      keyed(h("a", { href: pageOf(world, w), title: "Open it on its own page" }, h("b", {}, name)), "open"),
      h("span", { class: "small muted" }, placeOf(world, w)),
      keyed(reportWords(world, w), "report")),
    h("div", { class: "fl-row-acts" },
      keyed(lookButton(w.file, world.name), "look"),
      act("approve", "Approve", "approve"),
      act("reject", "Reject", ""))), key, `${name}, ${placeOf(world, w)}`);
}

function draw(L) {
  const n = L.worlds.reduce((sum, x) => sum + x.items.length, 0);
  const of = L.worlds.filter((x) => x.items.length).length;
  L.head.textContent = n ? `${n} ${n === 1 ? "thing waits" : "things wait"} on you${of > 1 ? ` in ${of} worlds` : ""}.` : L.worlds.length ? "Nothing is waiting on you in the worlds that could be read." : "Nothing is waiting on you.";
  const held = document.activeElement && L.list.contains(document.activeElement) ? document.activeElement.dataset.fk : null;
  add(clear(L.list),
    L.worlds.map((x) => sec(x.error ? x.title : h("a", { href: stepHref(x.name, null) }, x.title), x.error ? null : x.items.length, null,
      x.error ? h("p", { class: "red" }, "This world could not be read, so what waits in it is not listed. ", h("a", { href: "#/" }, h("u", {}, "All worlds")), " says why.") : x.items.map((w) => row(L, x, w)))),
    L.worlds.length ? null : emptyState("No version and no take in any world is without your verdict."));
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
  const sig = JSON.stringify(worlds);
  if (L.worlds && sig === JSON.stringify(L.worlds)) return;
  L.worlds = worlds;
  draw(L);
}

export default {
  async mount(el, ctx) {
    const L = { el, ctx, worlds: null, seq: 0, busy: false, symptoms: null };
    live = L;
    L.head = h("h1", { class: "section-title", tabindex: "-1" });
    L.said = h("div", { attrs: { role: "status" } });
    L.list = h("div", {}, spinner());
    add(el, h("div", { class: "fl-work wq" }, L.head, L.said,
      h("p", { class: "small faint" }, "Keys: N and P choose a row, A approves it, R rejects it. Both ask first."),
      h("div", { class: "wq-phone" }, phoneButton(ctx)), L.list));
    ctx.refreshProjects().catch(() => {}); // the count in the top bar and the rows from the same moment
    try {
      await look(L);
    } catch (e) {
      if (live === L) add(clear(L.list), h("div", { class: "banner red" }, errorText(e)));
    }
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
