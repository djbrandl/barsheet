// barsheet: the job against every video model, from GET job's models (targets.fits), folded to one line in the Package: what
// the job is aimed at, how many problems it has on each model (the aimed one's are the Problems list), and what is over its
// cap or budget. Opened: what every model
// refuses alike, then a card per model. Aiming the job is one press, the job form's own Target field. The server says all of
// it; nothing is judged here.

import { h, fmt, pill, button } from "./ui.js";

const arr = (x) => (Array.isArray(x) ? x : []);
export const shortName = (m) => m.label.replace(/ \(.*$/, "");
/** How H3 will use the job's pictures, when aiming the job at it is what sets that. */
export const h3Works = (m) => `H3 works ${m.uses}, going by the job's references. The job's form changes that.`;
const list = (rows, cls) => h("ul", { class: "pk-problems" }, rows.map((x) => h("li", { class: cls }, x)));

function cost(m) {
  if (m.kind === "local") return "On this PC: no charge.";
  return m.usd === null || m.usd === undefined ? "Paid. The check before a take gives the price." : `Paid: about ${fmt.money(m.usd)} a take. The check before a take gives the exact price.`;
}

function promptLine(p) {
  if (!p) return null;
  return h("div", { class: "small muted" }, p.broken ? `Prompt ${p.v} breaks ${p.broken} of its prompt rules.` : `Prompt ${p.v} breaks none of its prompt rules.`);
}

function aimPart(m, aim) {
  return h("div", { class: "md-aim" },
    button("Aim the job at it", { small: true, title: `Make ${m.label} this job's target. Nothing is sent or run.`, onClick: () => aim(m) }),
    m.wait ? h("div", { class: "small amber" }, m.wait) : null,
    m.uses ? h("div", { class: "small faint" }, h3Works(m)) : null);
}

function card(m, open, aim) {
  const cannot = arr(m.cannot);
  const leaves = arr(m.leaves);
  return h("div", { class: "md-card", dataset: { model: m.target } },
    h("div", { class: "row wrap" }, h("b", {}, m.label), m.now ? pill("current", "this job's target") : null),
    h("div", { class: "small muted" }, cost(m)),
    m.note ? h("div", { class: "small" }, m.note) : null,
    h("div", { class: arr(m.problems).length ? "small amber" : "small" }, m.said),
    cannot.length ? list(cannot, "small amber") : null,
    leaves.length ? [h("div", { class: "small" }, "Left behind:"), list(leaves, "small")] : null,
    promptLine(m.prompt),
    m.set ? aimPart(m, aim) : null,
    h("details", { open: !!open[m.target], on: { toggle: (e) => { open[m.target] = e.currentTarget.open; } } },
      h("summary", { class: "small" }, "What it takes"),
      h("dl", { class: "kv md-can" }, arr(m.can).map((c) => [h("dt", { class: "small" }, c.what), h("dd", { class: "small", title: `From ${c.from}` }, c.says)]))));
}

/** models: null when they could not be compared. open: {all, [target]: bool}, kept by the caller. aim(m): the press. */
export function modelCards(models, open, aim) {
  const all = arr(models);
  if (!all.length) return [h("div", { class: "fm-sub" }, "Models"), h("p", { class: "small muted" }, "This job could not be held against the models.")];
  const now = all.find((m) => m.now);
  const count = (m) => { const n = arr(m.problems).length; return n ? `${n} ${n === 1 ? "problem" : "problems"}` : "no problem found"; };
  const shared = arr(all[0].shared);
  return h("details", { class: "md-fold", open: !!open.all, on: { toggle: (e) => { if (e.target === e.currentTarget) open.all = e.currentTarget.open; } } },
    h("summary", {},
      h("span", { class: "fm-sub" }, "Models"),
      h("span", { class: "small" }, ` ${now ? `aimed at ${shortName(now)}` : "aimed at none"}. ${all.map((m) => `${shortName(m)}: ${count(m)}`).join(" · ")}`),
      all.flatMap((m) => arr(m.money)).map((x) => h("div", { class: "small amber" }, x))),
    shared.length ? [h("div", { class: "small" }, all.length === 2 ? "On both models:" : "On every model:"), list(shared, "small amber")] : null,
    h("div", { class: "md-cards" }, all.map((m) => card(m, open, aim))));
}
