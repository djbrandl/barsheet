// barsheet: the job against every video model, from GET job's models (targets.fits), folded to one line in the Package: what
// the job is aimed at, how many problems it has on each model, and what is over its cap or budget. Opened: what every model
// refuses alike, then a card per model. Aiming the job is one press, the job form's own Target field. The server says all of
// it; nothing is judged here.

import { h, fmt, pill, button } from "./ui.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const short = (m) => m.label.replace(/ \(.*$/, "");
const list = (rows, cls) => h("ul", { class: "pk-problems" }, rows.map((x) => h("li", { class: cls }, x)));

function cost(m) {
  if (m.kind === "local") return "On this PC: no charge.";
  return m.usd === null || m.usd === undefined ? "Paid. No price from here for this job; the check prices it." : `Paid: about ${fmt.money(m.usd)} a take${m.note ? "" : ", at the rates on file"}. The check prices it.`;
}

function promptLine(p) {
  if (!p) return null;
  return h("div", { class: "small muted" }, p.broken ? `Prompt ${p.v} breaks ${p.broken} of its prompt rules.` : `Prompt ${p.v} breaks none of its prompt rules.`);
}

function aimPart(m, aim) {
  const mode = m.set.h3_mode;
  const ends = [m.asks_again ? "its prompt's approval" : null, m.lifts_waiver ? "\"final as it stands\"" : null].filter(Boolean);
  return h("div", { class: "md-aim" },
    button("Aim the job at it", { small: true, title: `Make ${m.label} this job's target. Nothing is sent or run.`, onClick: () => aim(m) }),
    m.wait ? h("div", { class: "small amber" }, m.wait) : null,
    mode ? h("div", { class: "small faint" }, `Also sets H3's mode to ${mode}, from the job's references. The job's form changes it.`) : null,
    ends.length ? h("div", { class: "small faint" }, `This final then needs ${ends.join(" and ")} again before it runs.`) : null);
}

function card(m, open, aim) {
  const cannot = arr(m.cannot);
  const leaves = arr(m.leaves);
  return h("div", { class: "md-card", dataset: { model: m.target } },
    h("div", { class: "row wrap" }, h("b", {}, m.label), m.now ? pill("current", "this job's target") : null),
    h("div", { class: "small muted" }, cost(m)),
    m.note ? h("div", { class: "small" }, m.note) : null,
    h("div", { class: m.problems ? "small amber" : "small" }, m.said),
    cannot.length ? list(cannot, "small amber") : null,
    leaves.length ? [h("div", { class: "small" }, "Would not be sent:"), list(leaves, "small")] : null,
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
  const count = (m) => (m.problems ? `${m.problems} ${m.problems === 1 ? "problem" : "problems"}` : "no problem found");
  const shared = arr(all[0].shared);
  return h("details", { class: "md-fold", open: !!open.all, on: { toggle: (e) => { if (e.target === e.currentTarget) open.all = e.currentTarget.open; } } },
    h("summary", {},
      h("span", { class: "fm-sub" }, "Models"),
      h("span", { class: "small" }, ` ${now ? `aimed at ${short(now)}` : "aimed at none"}. ${all.map((m) => `${short(m)}: ${count(m)}`).join(" · ")}`),
      all.flatMap((m) => arr(m.money)).map((x) => h("div", { class: "small amber" }, x))),
    shared.length ? [h("div", { class: "small" }, all.length === 2 ? "Both refuse:" : "Every model refuses:"), list(shared, "small amber")] : null,
    h("div", { class: "md-cards" }, all.map((m) => card(m, open, aim))));
}
