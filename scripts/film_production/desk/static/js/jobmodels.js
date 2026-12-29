// barsheet: the job against every video model, from GET job's models (targets.fits), folded to one line in the Package: what
// the job is aimed at, how many problems it has on each model (the aimed one's are the Problems list), and what is over its
// cap or budget. Opened: what every model refuses alike, then a card per model. Aiming the job is one press, the job form's
// own Target field. The server says all of it; nothing is judged here.

import { act } from "./icons.js";
import { h, fmt, button } from "./ui.js";
import { flag } from "./kinds.js";
import { told } from "./names.js";

const arr = (x) => (Array.isArray(x) ? x : []);
export const shortName = (m) => m.label.replace(/ \(.*$/, "");
/** How H3 will use the job's pictures, when the job does not say it itself. */
export const h3Works = (m) => `H3 works ${m.uses}, going by the pictures of the take. More, Every Setting changes that.`;
const list = (rows, cls) => h("ul", { class: "pk-problems" }, rows.map((x) => h("li", { class: cls }, told(x))));

function cost(m) {
  if (m.kind === "local") return "On this PC: no charge.";
  return m.usd === null || m.usd === undefined ? "Paid. The price is asked before a video is made." : `Paid: about ${fmt.money(m.usd)} a video. The exact price is asked before it is made.`;
}

function promptLine(p) {
  if (!p) return null;
  return h("div", { class: "small muted" }, p.broken ? `Prompt ${p.v} breaks ${p.broken} of its prompt rules.` : `Prompt ${p.v} breaks none of its prompt rules.`);
}

function aimPart(m, aim) {
  return h("div", { class: "md-aim" },
    button(act("use", "Use It for This Take"), { small: true, title: `Make ${m.label} the model of this take. Nothing is sent or made.`, onClick: () => aim(m) }),
    m.uses ? h("div", { class: "small faint" }, h3Works(m)) : null);
}

function card(m, open, aim) {
  const cannot = arr(m.cannot);
  const leaves = arr(m.leaves);
  return h("div", { class: "md-card", dataset: { model: m.target } },
    h("div", { class: "row wrap" }, h("b", {}, m.label), m.now ? flag("done", "In use") : null),
    h("div", { class: "small muted" }, cost(m)),
    m.note ? h("div", { class: "small" }, told(m.note)) : null,
    h("div", { class: arr(m.problems).length ? "small warn" : "small" }, told(m.said)),
    cannot.length ? list(cannot, "small warn") : null,
    leaves.length ? [h("div", { class: "small" }, "Left behind:"), list(leaves, "small")] : null,
    promptLine(m.prompt),
    m.set ? aimPart(m, aim) : null,
    h("details", { open: !!open[m.target], on: { toggle: (e) => { open[m.target] = e.currentTarget.open; } } },
      h("summary", { class: "small" }, "What it takes"),
      h("dl", { class: "kv md-can" }, arr(m.can).map((c) => [h("dt", { class: "small" }, c.what), h("dd", { class: "small", title: `From ${c.from}` }, told(c.says))]))));
}

/** models: null when they could not be compared. open: {all, [target]: bool}, kept by the caller. aim(m): the press. */
export function modelCards(models, open, aim) {
  const all = arr(models);
  if (!all.length) return [h("div", { class: "fm-sub" }, "Models"), h("p", { class: "small muted" }, "This take could not be held against the models.")];
  const now = all.find((m) => m.now);
  const count = (m) => { const n = arr(m.problems).length; return n ? `${n} ${n === 1 ? "problem" : "problems"}` : "no problem found"; };
  const shared = arr(all[0].shared);
  return h("details", { class: "md-fold", open: !!open.all, on: { toggle: (e) => { if (e.target === e.currentTarget) open.all = e.currentTarget.open; } } },
    h("summary", {},
      h("span", { class: "fm-sub" }, "Models"),
      h("span", { class: "small" }, ` ${now ? `${shortName(now)} is in use` : "none is set"}. ${all.map((m) => `${shortName(m)}: ${count(m)}`).join(" · ")}`),
      all.flatMap((m) => arr(m.money)).map((x) => h("div", { class: "small warn" }, told(x)))),
    shared.length ? [h("div", { class: "small" }, all.length === 2 ? "On both models:" : "On every model:"), list(shared, "small warn")] : null,
    h("div", { class: "md-cards" }, all.map((m) => card(m, open, aim))));
}
