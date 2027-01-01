// barsheet: the run queue (#/runs), outside any world: what is going on this PC, then the takes lined up, paid or made here, in
// the director's order. Start Queue has the desk make them, as many at once as the director sets; Check opens a take's own check.

import { act, wordsOf } from "../icons.js";
import { api } from "../api.js";
import { h, add, clear, fmt, button, errorText, emptyState, spinner, attempt, modal, toast } from "../ui.js";
import { stepHref } from "../nav.js";
import { told, titleOf } from "../names.js";
import { openRun, budgetOver, routeWords } from "../runs.js";
import { sec } from "./film.js";
import { ai } from "../models.js";
import { askPaid } from "../takebar.js";

const POLL_MS = 3000;
const arr = (x) => (Array.isArray(x) ? x : []);
const GOING = { paid: "A paid version", local: "A local render", still: "A picture on this PC", fetch: "Fetching a result", review: "A Gemini review", voice: "A voice run", archive: "An archive is being saved" };
const SOURCE = { job: "worked out when the take was written", rates: "the rates on file" };
const STATE = { waits: "Waiting", going: "Going", held: "Held", failed: "Failed" };
let live = null; // {ctx, el, d, seq, timer}

const jobHref = (r) => (r.film ? stepHref(r.world, r.film, "shoot", r.job) : stepHref(r.world, null));

function goingRow(L, g) {
  return h("div", { class: "fl-row" }, h("div", { class: "fl-row-text" },
    h("b", {}, g.kind === "turn" ? `${ai()} is working in a conversation` : GOING[g.kind] || "Something of this desk", g.name || g.what ? `: ${g.name || String(g.what).replace(":", " ")}` : ""),
    h("span", { class: "small muted" }, [g.title || "", g.started ? `since ${fmt.datetime(g.started)}` : "", g.time ? `time: ${g.time}` : ""].filter(Boolean).join(" · "))),
    g.kind === "local" && g.what ? button(act("stop"), { small: true, title: "Ends this render, takes it out of ComfyUI and pauses the queue; anything else there goes on", onClick: async (e) => {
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

/** What keeps the renders of the queue waiting, in one line, with the press that lets them replace what the ComfyUI canvas holds. */
function localWait(L) {
  const w = L.d.queue && L.d.queue.local;
  if (!w) return null;
  const go = () => modal({ title: "Replace what ComfyUI holds?", body: arr(w.ask.lines).map((x) => h("p", {}, x)),
    actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("replace_results"), kind: "primary", onClick: (close) => { close(); change(L, () => api.queueReplace({ id: w.ask.id, unread: w.ask.unread })); } }] });
  const b = w.ask ? button(act("replace_results"), { small: true, title: "Shows what is lost, and asks", onClick: go }) : null;
  if (b) b.dataset.fk = "queue replace";
  return h("div", { class: "row wrap", attrs: { role: "status" } }, h("span", { class: "warn" }, w.said), b);
}

/** How many go at once, in every world: for what is pressed on a take's page too. */
function atOnce(L) {
  const { width, widest } = L.d.queue;
  const pick = h("select", { class: "select", title: "How many takes are made at the same time. On this PC it is always one at a time. Fewer: those that are going finish first.", on: { change: async () => { pick.disabled = true; await change(L, () => api.queueWidth(Number(pick.value))); pick.disabled = false; } } },
    Array.from({ length: widest }, (_, i) => h("option", { value: String(i + 1) }, String(i + 1))));
  pick.value = String(width);
  pick.dataset.fk = "queue width";
  return h("label", { class: "row rq-width" }, h("span", {}, "At once"), pick);
}

/** The one toggle, and where the queue stands. */
function standing(L) {
  const { queue, count } = L.d;
  const on = Boolean(queue && queue.on);
  const n = { ...count };
  const b = button(act(on ? "pause_queue" : "start_queue"), { kind: "primary", title: on ? "What is going finishes; nothing more starts" : "The takes that wait are made in their order, paid ones for what you confirmed",
    onClick: async () => { b.disabled = true; await change(L, () => (on ? api.queuePause() : api.queueStart())); b.disabled = false; } });
  b.dataset.fk = "queue toggle";
  return h("div", { class: "row wrap" }, b, atOnce(L), h("span", { attrs: { role: "status" } },
    `${on ? "Running" : "Paused"}: ${n.waits || 0} waiting${n.held ? `, ${n.held} held` : ""}${n.failed ? `, ${n.failed} failed` : ""}. `,
    queue && queue.why ? h("span", { class: "warn" }, `${told(queue.why)} `) : null, "Finished videos are under For you."));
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
  const going = r.state === "going" ? "It is going now." : "";
  const fixed = (by) => going || !rows[i + by] || rows[i + by].state === "going";
  const checkBtn = press("check", act("check", "Check"), { disabled: Boolean(going || stop), title: going || stop || "Opens the take's own check. Nothing starts before your press there.", onClick: () => check(L, r) });
  return h("div", { class: "fl-row rq-row" },
    h("span", { class: "rq-n", attrs: { "aria-hidden": "true" } }, String(i + 1)),
    h("div", { class: "fl-row-text" },
      keyed(h("a", { href: jobHref(r), title: "Open it on Shoot" }, h("b", {}, r.name)), "open"),
      h("span", { class: "small" }, STATE[r.state] || ""),
      h("span", { class: "small muted" }, [...new Set([r.scene, r.film_title, r.title].filter(Boolean))].join(", ")),
      r.kind ? h("span", {}, r.kind === "paid" ? `Paid version on ${routeWords(r.route)}` : "Local render on this PC",
        r.kind === "paid" ? [": ", h("b", {}, r.usd === null ? "no price on file" : fmt.money(r.usd)), r.usd === null ? "; its check asks for it" : `, ${SOURCE[r.usd_source] || "on file"}; its check gives the exact price`] : ": no charge") : null,
      r.kind === "paid" && r.confirmed !== null && r.confirmed !== undefined ? h("span", {}, `You confirmed ${fmt.money(r.confirmed)} at most`) : null,
      r.time ? h("span", { class: "small muted" }, `Time: ${r.time}`) : null,
      b && b.usd !== null ? h("span", { class: `small ${b.over ? "red" : "muted"}` }, b.over ? budgetOver({ ...b, title: b.title }).replace(/^This (take|version) goes/, "With what is queued before it, this $1 goes") : `${fmt.money(b.after)} of ${fmt.money(b.usd)} for ${b.title || b.film}, with what is queued before it`) : null,
      r.said ? h("span", { class: "warn" }, told(r.said)) : null,
      r.cannot ? h("span", { class: "red" }, `It cannot run: ${told(r.cannot).replace(/\.?$/, ".")}`) : r.blocked && !shared ? h("span", { class: "warn" }, r.blocked) : null),
    h("div", { class: "fl-row-acts" }, checkBtn,
      keyed(queueButton(L.ctx, r.world, r.job, (d) => { if (live !== L) return; if (d) take(L, d); else look(L).catch(() => {}); }, act("queue_take"),
        { off: going || (r.state === "waits" ? "It is in the queue already." : r.cannot || ""), found: r.found }), "queue"),
      press("up", act("move_earlier"), { disabled: Boolean(fixed(-1)), title: going, onClick: () => move(L, rows, i, -1) }),
      press("down", act("move_later"), { disabled: Boolean(fixed(1)), title: going, onClick: () => move(L, rows, i, 1) }),
      press("remove", act("remove_from_queue"), { kind: "ghost", disabled: Boolean(going), title: going, onClick: () => change(L, () => api.queueRemove(r.id)) })));
}

/** What the paid takes that wait may cost, against the budget of each film. */
function totals(films) {
  return arr(films).map((f) => h("p", { class: `small ${f.budget && f.budget.over ? "red" : "muted"}` },
    `${f.film_title || f.title}: ${fmt.money(f.confirmed)} confirmed for ${f.waiting} paid ${f.waiting === 1 ? "take" : "takes"} that ${f.waiting === 1 ? "waits" : "wait"}; `,
    f.budget && f.budget.usd !== null ? `${fmt.money(f.budget.after)} of its ${fmt.money(f.budget.usd)} budget with that.` : "it has no budget set."));
}

function draw(L) {
  const { going, broken, unread, films } = L.d;
  const rows = arr(L.d.rows);
  const shared = rows.length && rows.every((r) => r.blocked === rows[0].blocked) ? rows[0].blocked : null;
  const held = document.activeElement && L.list.contains(document.activeElement) ? document.activeElement.dataset.fk : null;
  add(clear(L.list),
    broken ? h("div", { class: "banner red" }, "The queue's file does not read, so it shows as empty. The next take you add starts a new one; the old file is kept beside it.") : null,
    unread ? h("p", { class: "small warn" }, `${unread} ${unread === 1 ? "line" : "lines"} of the queue could not be read and ${unread === 1 ? "is" : "are"} left out.`) : null,
    sec("Going now", null, null, arr(going).length ? going.map((g) => goingRow(live, g)) : h("p", { class: "muted" }, "Nothing is running on this PC.")),
    sec("Queued", rows.length, null,
      standing(L),
      localWait(L),
      shared ? h("p", { class: "warn" }, shared) : null,
      rows.length ? rows.map((r, i) => row(L, rows, r, i, shared)) : emptyState("No take is queued. Queue one from its page on Shoot."),
      totals(films)));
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
  const sig = JSON.stringify(d);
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

function beat(L) {
  L.timer = setTimeout(async () => {
    if (!document.hidden) {
      await look(L).catch(() => {}); // the server is away; the next beat asks again
    }
    if (live === L) beat(L);
  }, POLL_MS);
}

export default {
  async mount(el, ctx) {
    const L = { ctx, el, d: null, sig: null, seq: 0, timer: 0 };
    live = L;
    L.list = h("div", {}, spinner());
    add(el, h("div", { class: "fl-work rq" },
      h("h1", {}, "Queue"),
      h("p", { class: "muted" }, "The takes you mean to make next, from every world, in your order. Start Queue makes them one after the other, or several at once, each only as it was when you queued it, a paid one for what you confirmed. A take that is held or failed waits for you to queue it again."),
      L.list));
    ctx.refreshProjects().catch(() => {});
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

/** What the director confirms of a paid take that is queued away from its page (askPaid's shown); {} for one made here; null: nothing is queued.
    found: the notices it was held for. */
async function goFor(project, id, found) {
  const job = arr((await api.takes(project)).jobs).find((j) => j.id === id);
  if (!job || !job.run || job.run.kind !== "paid") return {}; // the desk says why, where it cannot
  let f = await api.checkFacts(project, id);
  if (f.write) { // its generated files are out of date: written first, as on its own page
    await api.set(project, { op: "package.write", job: id });
    f = await api.checkFacts(project, id);
  }
  if (f.usd === null) {
    toast("No price is on file for it. Open the take: it is asked for there.", "error");
    return null;
  }
  return new Promise((done) => {
    askPaid(job, f, done, { queued: true, found, project, onClose: () => setTimeout(() => done(null)) });  // closed first, then confirmed
  });
}

/** The press that queues a take; done(queue) once it is answered. off: why it cannot be pressed; found: goFor's. */
export function queueButton(ctx, project, job, done, label, { off = "", found = [] } = {}) {
  const b = button(label, {
    small: true, disabled: Boolean(off), title: off || "It is in the queue then, and made in its turn while the queue is on.",
    onClick: async () => {
      b.disabled = true;
      const d = await attempt(async () => {
        const paid = await goFor(project, job, found);
        return paid ? api.queueAdd(project, job, paid) : { left: true };
      });
      if (d && d.rows) toast(`${titleOf(`job:${job}`)} is in the queue.`, "ok");
      b.disabled = false;
      ctx.refreshProjects().catch(() => {});
      done(d && d.rows ? d : null);
    },
  });
  return b;
}
