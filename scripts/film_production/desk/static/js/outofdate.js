// barsheet: Out of date, a section of the film page (its film) and of the world page (#/p/<world>/out-of-date: every film,
// then what belongs to none). Per film, from GET out-of-date: the texts a routine redrafts, in order, with one press for
// all of them; what only the director's press makes again; what needs their decision. The press sends one Do turn in the
// world's conversation; the server reads the list again when that turn begins.

import { api } from "./api.js";
import { h, add, clear, fmt, button, toast, spinner } from "./ui.js";
import { affectedList, itemHref, itemLabel } from "./form.js";
import { stepHref, QUEUE_HREF } from "./nav.js";
import { sec, reviewAll } from "./views/film.js";
import { queueButton } from "./views/queue.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);
const known = new Map(); // world|film -> the last answer, shown at once while it is read again

const STANDS = { approved: "approved", pending: "waiting on you", rejected: "rejected" };
const versionWords = (v) => [v.v, fmt.date(v.date), STANDS[v.verdict]].filter(Boolean).join(", ");
const HELD = {
  take: "A take is made on Shots, on your press.",
  package: "Write it again on Shots; it is free.",
  voice: "Spoken again on Cut, on your press.",
  review: "Reviewed again by Gemini, on your press.",
  guide: "Rendered in a Claude session, on your go.",
};

function stepRow(L, f, s) {
  const why = [s.since ? `older than ${s.since.what}${s.since.v ? ` (${versionWords(s.since)})` : ""}` : "",
    s.follows ? `${s.since ? "and " : ""}comes after ${s.follows}` : ""].filter(Boolean).join(", ");
  return h("li", {},
    h("a", { href: itemHref(L.project, s.key, L.film.model, f.id) }, h("b", {}, cap(s.label))), `: ${why}. `,
    h("span", { class: "small muted" }, `It stands at ${versionWords(s.current)}.`),
    s.can ? null : h("div", { class: "small amber" }, s.why_not));
}

function heldRow(L, f, x, again) {
  const done = (d) => { if (d) again(); };
  return h("div", { class: "fl-row" },
    h("div", { class: "fl-row-text" },
      h("a", { href: itemHref(L.project, x.key, L.film.model, f.id) }, h("b", {}, cap(x.label))),
      x.why.map((w) => h("span", { class: "small" }, w)),
      h("span", { class: "small muted" }, HELD[x.act])),
    x.act === "take" ? h("div", { class: "fl-row-acts" }, arr(L.queued).includes(x.job)
      ? h("a", { class: "small", href: QUEUE_HREF }, h("u", {}, "In the run queue")) : queueButton(L.ctx, L.project, x.job, done)) : null);
}

/** One entry's review by Claude, in the item's own conversation. */
function review(L, x) {
  const note = `${x.text || x.kind || "out of date"}${x.cause ? ` (cause: ${x.cause})` : ""}`.slice(0, 300);
  const said = L.ctx.ramify ? L.ctx.ramify(x.item, itemLabel(x.item, L.film.model), { note }) : "The review could not be started from here.";
  if (said !== "started") toast(said, "info");
}
const entries = (L, list) => affectedList(L.project, list, L.film.model, null, (x) => review(L, x), { rowLabel: "Review with Claude" });

const sizeOf = (f) => arr(f.steps).length + arr(f.held).length + arr(f.settle).length;

function filmBody(L, f, again) {
  const claude = !L.ctx.health || !L.ctx.health.claude || L.ctx.health.claude.found;
  const p = f.press;
  const go = p ? button(p.n < p.of ? `Redraft the first ${p.n} of ${p.of}` : p.n === 1 ? "Redraft it" : `Redraft these ${p.n}`, {
    kind: "primary small", disabled: !claude, title: claude ? "Sends one turn in the world's conversation" : "Claude Code was not found on this PC",
    onClick: () => L.ctx.discuss("project", "The world's conversation", { mode: "do", text: p.message, send: true }),
  }) : null;
  return [
    f.steps.length ? h("div", { class: "od-part" }, h("h3", {}, "Texts, in the order they are redrafted"),
      h("ol", { class: "od-steps" }, f.steps.map((s) => stepRow(L, f, s))),
      go ? h("div", { class: "row wrap" }, go, h("span", { class: "small muted" }, `Claude writes each as its next version, waiting on you. The versions that stand stay as they are. It may work up to ${Math.max(1, Math.round(p.limit_s / 60))} minutes; checks and runs wait until it ends.`)) : null,
      p && p.idea_waits ? h("p", { class: "small amber" }, `The idea itself (${p.idea_waits}) still waits for your verdict. These are written from it as it stands.`) : null) : null,
    f.held.length ? h("div", { class: "od-part" }, h("h3", {}, "Held for your press"), f.held.map((x) => heldRow(L, f, x, again))) : null,
    f.settle.length ? h("div", { class: "od-part" }, h("h3", {}, "Yours to settle"), entries(L, f.settle)) : null,
  ];
}

/** The section. L: the page's {project, ctx, film: {model}}; fid: the one film, or null for the whole world. */
export function outOfDateSec(L, fid = null) {
  const key = `${L.project}|${fid || ""}`;
  const host = h("div", {});
  let shown = null;

  const paint = (d) => {
    const sig = JSON.stringify(d);
    if (sig === shown) return;
    shown = sig;
    if (!d.films) return void add(clear(host), sec("Out of date", null, null, h("p", { class: "small faint" }, "What is out of date could not be read.")));
    const films = d.films.filter(sizeOf);
    const mine = [...films.flatMap((f) => arr(f.entries)), ...arr(d.world)];
    const n = films.reduce((sum, f) => sum + sizeOf(f), 0) + arr(d.world).length;
    const page = { ...L, queued: d.queued };
    add(clear(host), sec("Out of date", n,
      mine.length ? [button("Review these with Claude", { small: true, title: "A ramifications review of every entry, in the world conversation", onClick: () => reviewAll(L, mine) })] : null,
      films.map((f) => [fid ? null : h("h3", { class: "od-film" }, h("a", { href: stepHref(L.project, f.id) }, f.title || f.id)), filmBody(page, f, read)]),
      arr(d.world).length ? [fid || !films.length ? null : h("h3", { class: "od-film" }, "The world's own"), entries(L, d.world)] : null,
      n ? null : h("p", { class: "muted" }, fid ? "Everything in this film agrees with what it was made from." : "Everything in this world agrees with what it was made from.")));
  };

  async function read() {
    let d;
    try {
      const [found, queue] = await Promise.all([api.outOfDate(L.project, fid), api.queue().catch(() => null)]);
      d = { ...found, queued: arr(queue && queue.rows).filter((r) => r.world === L.project).map((r) => r.job) };
    } catch {
      d = {}; // said in the section; the next read of the page asks again
    }
    if (d.films) known.set(key, d);
    paint(d);
  }

  if (known.has(key)) paint(known.get(key));
  else add(host, sec("Out of date", null, null, h("p", { class: "muted" }, spinner(), " Reading what is out of date...")));
  read();
  return host;
}
