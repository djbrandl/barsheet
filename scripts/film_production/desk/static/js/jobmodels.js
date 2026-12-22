// barsheet: the job against every video model, from GET job's models (targets.fits): what each one refuses in it, what it
// is not sent, what its prompt rules say, a take's price, and what the model can take at all. Aiming the job is one press,
// the job form's own Target field. The server says all of it; nothing is judged here.

import { h, fmt, pill, button } from "./ui.js";

const arr = (x) => (Array.isArray(x) ? x : []);

function cost(m) {
  if (m.kind === "local") return "On this PC: no charge.";
  return m.usd === null || m.usd === undefined ? "Paid. No price from here for this job; the check prices it." : `Paid: about ${fmt.money(m.usd)} a take, at the rates on file. The check prices it.`;
}

function promptLine(p) {
  if (!p) return null;
  if (!p.broken) return h("div", { class: "small muted" }, `Prompt ${p.v} breaks none of its prompt rules.`);
  const rules = `Prompt ${p.v} breaks ${p.broken} of its prompt rules.`;
  return h("div", { class: p.refused ? "small amber" : "small muted" }, p.refused ? `${rules} ${p.refused} of them ${p.refused === 1 ? "refuses" : "refuse"} a paid take.` : rules);
}

function card(m, open, aim) {
  const cannot = arr(m.cannot);
  const leaves = arr(m.leaves);
  const mode = m.set && m.set.h3_mode;
  return h("div", { class: "md-card", dataset: { model: m.target } },
    h("div", { class: "row wrap" }, h("b", {}, m.label), m.now ? pill("current", "this job's target") : null),
    h("div", { class: "small muted" }, cost(m)),
    cannot.length
      ? [h("div", { class: "small" }, "Cannot take this job as it is:"), h("ul", { class: "pk-problems" }, cannot.map((x) => h("li", { class: "small amber" }, x)))]
      : h("div", { class: "small" }, "Nothing it refuses was found in this job."),
    leaves.length ? [h("div", { class: "small" }, "Would not be sent:"), h("ul", { class: "pk-problems" }, leaves.map((x) => h("li", { class: "small" }, x)))] : null,
    promptLine(m.prompt),
    m.set ? h("div", { class: "md-aim" },
      button("Aim the job at it", { small: true, title: `Make ${m.label} this job's target. Nothing is sent or run.`, onClick: () => aim(m) }),
      mode ? h("div", { class: "small faint" }, `Also sets H3's mode to ${mode}, from the job's references. The job's form changes it.`) : null,
      m.asks_again ? h("div", { class: "small faint" }, "The prompt then asks for your approval again: this job is a final.") : null) : null,
    h("details", { open: !!open[m.target], on: { toggle: (e) => { open[m.target] = e.currentTarget.open; } } },
      h("summary", { class: "small" }, "What it takes"),
      h("dl", { class: "kv md-can" }, arr(m.can).map((c) => [h("dt", { class: "small" }, c.what), h("dd", { class: "small", title: `From ${c.from}` }, c.says)]))));
}

/** models: null when they could not be compared. open: {[target]: bool}, kept by the caller. aim(m): the press. */
export function modelCards(models, open, aim) {
  return [h("div", { class: "fm-sub" }, "Models"),
    models ? h("div", { class: "md-cards" }, arr(models).map((m) => card(m, open, aim))) : h("p", { class: "small muted" }, "This job could not be held against the models.")];
}
