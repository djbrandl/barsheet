// barsheet: the run queue (#/runs), outside any world: what is going on this PC, then the runs lined up for a paid take or a
// local render, in the director's order. Nothing here starts a run: Check opens the run's own check, and its press is
// there.

import { act, wordsOf } from "../icons.js";
import { api } from "../api.js";
import { h, add, clear, fmt, button, errorText, emptyState, spinner, attempt } from "../ui.js";
import { stepHref } from "../nav.js";
import { told, titleOf } from "../names.js";
import { openRun, budgetOver, routeWords } from "../runs.js";
import { sec } from "./film.js";
import { ai } from "../models.js";

const POLL_MS = 3000;
const CANVAS_EVERY = 5; // the canvas is asked every fifth look
const arr = (x) => (Array.isArray(x) ? x : []);
const GOING = { paid: "A paid version", local: "A local render", still: "A picture on this PC", fetch: "Fetching a result", review: "A Gemini review", voice: "A voice run", archive: "An archive is being saved" };
const SOURCE = { job: "worked out when the take was written", rates: "the rates on file" };
let live = null; // {ctx, el, d, canvas, seq, timer, looks}

const jobHref = (r) => (r.film ? stepHref(r.world, r.film, "shoot", r.job) : stepHref(r.world, null));

function goingRow(L, g) {
  return h("div", { class: "fl-row" }, h("div", { class: "fl-row-text" },
    h("b", {}, g.kind === "turn" ? `${ai()} is working in a conversation` : GOING[g.kind] || "A run", g.name || g.what ? `: ${g.name || String(g.what).replace(":", " ")}` : ""),
    h("span", { class: "small muted" }, [g.title || "", g.started ? `since ${fmt.datetime(g.started)}` : "", g.time ? `time: ${g.time}` : ""].filter(Boolean).join(" · "))),
    g.kind === "local" && g.what ? button(act("stop"), { small: true, title: "Ends this render and takes it out of ComfyUI; anything else there goes on", onClick: async (e) => {
      const b = e.currentTarget;
      b.disabled = true;
      if (await attempt(() => api.localStop(g.world, { job: g.what }), "Stopping it. It is gone from here in a moment.")) look(L).catch(() => {});
      else b.disabled = false;
    } }) : null);
}

function check(L, r) {
  if (r.kind === "local") return openRun({ ...L.ctx, project: r.world }, { kind: "local", item: r.job, label: r.name });
  return L.ctx.navigate(jobHref(r));
}

/** One change of the queue: the answer is the queue again. */
async function change(L, fn) {
  const d = await attempt(fn);
  if (live !== L) return;
  if (d && d.rows) take(L, d);
  else await look(L).catch(() => {}); // refused: it changed meanwhile
  L.ctx.refreshProjects().catch(() => {}); // the count in the world menu
}

function move(L, rows, i, by) {
  const past = rows[i + by].id;
  return change(L, () => api.queueMove(rows[i].id, by < 0 ? { before: past } : { after: past }));
}

function row(L, rows, r, i, shared) {
  const keyed = (el, what) => { el.dataset.fk = `${r.id} ${what}`; return el; };
  const press = (what, label, opts) => {
    const b = keyed(button(label, { small: true, ...opts }), what);
    b.setAttribute("aria-label", `${wordsOf(label)} ${r.name}, ${r.title}`);
    return b;
  };
  const b = r.budget;
  const stop = r.cannot || r.blocked;
  const checkBtn = press("check", act("check", "Check"), { kind: i === 0 ? "primary" : "", disabled: Boolean(stop), title: stop || "Opens the take's own check. Nothing starts before your press there.", onClick: () => check(L, r) });
  return h("div", { class: "fl-row rq-row" },
    h("span", { class: "rq-n", attrs: { "aria-hidden": "true" } }, String(i + 1)),
    h("div", { class: "fl-row-text" },
      keyed(h("a", { href: jobHref(r), title: "Open it on Shoot" }, h("b", {}, r.name)), "open"),
      h("span", { class: "small muted" }, [...new Set([r.scene, r.film_title, r.title].filter(Boolean))].join(", ")),
      r.kind ? h("span", {}, r.kind === "paid" ? `Paid version on ${routeWords(r.route)}` : "Local render on this PC",
        r.kind === "paid" ? [": ", h("b", {}, r.usd === null ? "no price on file" : fmt.money(r.usd)), r.usd === null ? "; its check asks for it" : `, ${SOURCE[r.usd_source] || "on file"}; its check gives the exact price`] : ": no charge") : null,
      r.time ? h("span", { class: "small muted" }, `Time: ${r.time}`) : null,
      b && b.usd !== null ? h("span", { class: `small ${b.over ? "red" : "muted"}` }, b.over ? budgetOver({ ...b, title: b.title }).replace(/^This (take|version) goes/, "With what is queued before it, this $1 goes") : `${fmt.money(b.after)} of ${fmt.money(b.usd)} for ${b.title || b.film}, with what is queued before it`) : null,
      r.said ? h("span", { class: "warn" }, told(r.said)) : null,
      r.cannot ? h("span", { class: "red" }, `It cannot run: ${told(r.cannot).replace(/\.?$/, ".")}`) : r.blocked && !shared ? h("span", { class: "warn" }, r.blocked) : null),
    h("div", { class: "fl-row-acts" }, checkBtn,
      press("up", act("move_earlier"), { disabled: i === 0, onClick: () => move(L, rows, i, -1) }),
      press("down", act("move_later"), { disabled: i === rows.length - 1, onClick: () => move(L, rows, i, 1) }),
      press("remove", act("remove"), { kind: "ghost", onClick: () => change(L, () => api.queueRemove(r.id)) })));
}

function totals(t) {
  if (!t || !(t.priced + t.unpriced)) return null;
  const n = t.priced + t.unpriced;
  return h("p", { class: "small muted" }, `${n} paid ${n === 1 ? "version" : "versions"}: ${fmt.money(t.usd)} by the prices on file${t.unpriced ? `, ${t.unpriced} without one` : ""}.`);
}

function draw(L) {
  const { going, broken, unread, total } = L.d;
  const rows = arr(L.d.rows).filter((r) => r.state !== "going");
  const shared = rows.length && rows.every((r) => r.blocked === rows[0].blocked) ? rows[0].blocked : null;
  const held = document.activeElement && L.list.contains(document.activeElement) ? document.activeElement.dataset.fk : null;
  const lines = rows.some((r) => r.kind === "local") && L.canvas ? arr(L.canvas.lines) : [];
  add(clear(L.list),
    broken ? h("div", { class: "banner red" }, "The queue's file does not read, so it shows as empty. The next take you add starts a new one; the old file is kept beside it.") : null,
    unread ? h("p", { class: "small warn" }, `${unread} ${unread === 1 ? "line" : "lines"} of the queue could not be read and ${unread === 1 ? "is" : "are"} left out.`) : null,
    sec("Going now", null, null, arr(going).length ? going.map((g) => goingRow(live, g)) : h("p", { class: "muted" }, "Nothing is running on this PC.")),
    sec("Queued", rows.length, null,
      lines.length ? h("div", { class: "banner warn", attrs: { role: "status" } }, lines.map((x) => h("p", {}, x))) : null,
      shared ? h("p", { class: "warn" }, shared) : null,
      rows.length ? rows.map((r, i) => row(L, rows, r, i, shared)) : emptyState("No take is queued. Queue one from its page on Shoot."),
      totals(total)));
  if (held) {
    const [id, what] = held.split(" ");
    const mine = [...L.list.querySelectorAll("[data-fk]")].filter((el) => el.dataset.fk.startsWith(`${id} `));
    const again = mine.find((el) => el.dataset.fk === held && !el.disabled) || mine.find((el) => (what === "up" ? / down$/ : / up$/).test(el.dataset.fk) && !el.disabled) || mine[0];
    if (again) again.focus({ preventScroll: true });
  }
}

/** Show an answer; drawn again only when it says something new. */
function take(L, d) {
  L.seq++; // an older read still on its way gives way
  const sig = JSON.stringify([d, L.canvas]);
  L.d = d;
  if (sig === L.sig) return;
  L.sig = sig;
  draw(L);
}

async function look(L) {
  const mine = ++L.seq;
  const d = await api.queue();
  if (live === L && mine === L.seq) take(L, d);
}

async function lookCanvas(L) {
  let canvas = null;
  try {
    canvas = await api.canvas();
  } catch {
    // the server is away: the queue's own read says so
  }
  if (live !== L) return;
  L.canvas = canvas;
  if (L.d) take(L, L.d);
}

function beat(L) {
  L.timer = setTimeout(async () => {
    if (!document.hidden) {
      await look(L).catch(() => {}); // the server is away; the next beat asks again
      if (live === L && ++L.looks % CANVAS_EVERY === 0 && L.d && L.d.rows.some((r) => r.kind === "local")) lookCanvas(L);
    }
    if (live === L) beat(L);
  }, POLL_MS);
}

export default {
  async mount(el, ctx) {
    const L = { ctx, el, d: null, canvas: null, sig: null, seq: 0, looks: 0, timer: 0 };
    live = L;
    L.list = h("div", {}, spinner());
    add(el, h("div", { class: "fl-work rq" },
      h("h1", {}, "Waiting to generate"),
      h("p", { class: "muted" }, "The versions and renders you mean to make next, from every world, in your order. Nothing here starts by itself: each keeps its own check, its price and your press. One runs at a time."),
      L.list));
    ctx.refreshProjects().catch(() => {});
    lookCanvas(L);
    try {
      await look(L);
    } catch (e) {
      if (live === L) add(clear(L.list), h("div", { class: "banner red" }, errorText(e)));
    }
    if (live === L) beat(L);
  },
  async update(ctx) {
    if (live) live.ctx = ctx; // it reads itself every few seconds
  },
  unmount() {
    if (live) clearTimeout(live.timer);
    live = null;
  },
};

/** The press that queues a take; done(queue) once it is answered. */
export function queueButton(ctx, project, job, done, label) {
  const b = button(label, {
    small: true, title: "It is listed under Waiting to generate then. Nothing starts.",
    onClick: async () => {
      b.disabled = true;
      const d = await attempt(() => api.queueAdd(project, job), `${titleOf(`job:${job}`)} is listed under Waiting to generate.`);
      b.disabled = false;
      ctx.refreshProjects().catch(() => {});
      done(d && d.rows ? d : null);
    },
  });
  return b;
}
