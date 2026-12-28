// barsheet: the prompt check of a job, drawn from GET job's prompt_check: the director's prompt laws and the grammar of
// the job's route as one checklist, folded to a line with the count. A broken law names each line that breaks it, with
// the prompt's own words there.

import { h, pill } from "./ui.js";

const STATE = { ok: ["passed", "kept"], broken: ["failed", "broken"], other: ["none", "not judged"] };

/** The state in words: a law that is only looked up in a word list is not known to be kept when nothing is found. */
function word(r) {
  if (r.state !== "ok") return STATE[r.state] || STATE.other;
  return r.gate ? ["passed", "passed"] : r.listed ? ["none", "none found"] : STATE.ok;
}

function lawRow(r) {
  const [state, said] = word(r);
  return h("li", { class: "pc-row", dataset: { law: r.id, state: r.state } },
    pill(state, said),
    h("div", { class: "pc-law" },
      h("span", { class: "small" }, r.law),
      r.why ? h("div", { class: "small muted" }, r.why) : null,
      r.read && r.state !== "other" ? h("div", { class: "small faint" }, `Yours to read: ${r.read}.`) : null,
      r.hits.length ? h("ul", { class: "pc-hits" }, r.hits.map((x) =>
        h("li", { class: "small" }, h("span", { class: "mono" }, `line ${x.line}`), ` ${x.says}`,
          x.words ? h("div", { class: "pc-words faint" }, x.words) : null))) : null));
}

/** check: null when it could not be run, {} when the job has no prompt to read. open: {[group]: bool}, kept by the caller. */
export function promptCheck(check, open) {
  const plain = (text) => [h("div", { class: "fm-sub" }, "Prompt check"), h("p", { class: "small muted" }, text)];
  if (!check) return plain("The prompt could not be checked.");
  if (check.gone) return plain(`Prompt ${check.v} could not be checked: its file is gone or does not read.`);
  if (!check.rows) return plain("No prompt to check yet.");
  const fold = (key, title, ...inside) => h("details", { class: "pc-fold", open: !!open[key], dataset: { fold: key }, on: { toggle: (e) => { if (e.target === e.currentTarget) open[key] = e.currentTarget.open; } } },
    h("summary", { class: "small" }, title), ...inside);
  const group = (key, title, rows) => {
    if (!rows.length) return null;
    const broken = rows.filter((r) => r.state === "broken");
    const rest = rows.filter((r) => r.state !== "broken");
    return h("div", { class: "pc-group", dataset: { group: key } },
      h("div", { class: "small muted" }, title),
      broken.length ? h("ul", { class: "pc-list" }, broken.map(lawRow)) : null,
      rest.length ? fold(key, broken.length ? `The other ${rest.length}` : `None broken: all ${rest.length}`,
        h("ul", { class: "pc-list" }, rest.map(lawRow))) : null);
  };
  return [fold("all", h("span", { class: "fm-sub" }, `Prompt check (${check.broken || "none"} broken in ${check.v})`),
    group("laws", "Your prompt laws. Notices: nothing is refused for these.", check.rows.filter((r) => !r.gate)),
    group("gate", `${(check.grammar || "").replace(/^./, (c) => c.toUpperCase())}. What is broken is said over Generate Video; it refuses nothing.`, check.rows.filter((r) => r.gate)))];
}
