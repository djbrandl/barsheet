// barsheet: what a Gemini review lists, as separate facts (GET reviews: each report's answer, left, flags). Each fact has
// its time, its kind, its shot and what was seen or heard; the words are Gemini's. An answer that did not come as separate
// facts says it is kept as text.

import { inWords } from "./names.js";
import { h, fmt, button } from "./ui.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const KIND_WORDS = { departure: "departs from the plan", cast: "cast", place: "place", sound: "sound", defect: "defect" };

/** "00:02.10" or "00:02.10 to 00:03.00"; "" for a fact of a picture. */
export function factTime(f) {
  if (typeof f.t !== "number") return "";
  return typeof f.t_end === "number" ? `${fmt.tc(f.t)} to ${fmt.tc(f.t_end)}` : fmt.tc(f.t);
}

export const factKind = (f) => KIND_WORDS[f.kind] || f.kind || "";

/** What stands with a fact of a kind that Gemini is rough at; "" for the others. */
export const factCaution = (f) => (f.kind === "sound" ? "Gemini hears roughly: the time can be off, and words may not be what was said." : "");

/** "judged without the sheet of Ana": the references the reviewer did not confirm opening; "" when it opened them all. */
export const withoutWords = (names) => (arr(names).length ? `judged without ${arr(names).join(", ")}` : "");

/** The reports whose facts are shown: Gemini's newest that came as separate facts, and any with a flag still open. */
export function withFacts(reports) {
  const newest = arr(reports).findLast((r) => r.by === "gemini" && (r.answer === "flags" || r.answer === "none"));
  return arr(reports).filter((r) => r === newest || arr(r.flags).some((f) => f.state === "open"));
}

/** How a report's answer came: words for its line, or "" for a report with no fields asked of it. */
export function answerWords(r) {
  const left = Number(r.left) || 0;
  const lines = `${left} ${left === 1 ? "line" : "lines"}`;
  if (r.answer === "text") {
    return !r.verified ? "Kept as text: it is not verified as having read the file, so nothing is flagged."
      : left ? `Kept as text: ${lines} did not fit a separate fact with its shot and time.`
        : "Kept as text: the answer did not come as separate facts.";
  }
  const rest = left ? ` ${lines} did not fit and ${left === 1 ? "stays" : "stay"} in the report.` : "";
  if (r.answer === "none") return "It lists nothing that departs, differs or is defective.";
  return r.answer === "flags" ? `${arr(r.flags).length === 1 ? "1 fact" : `${arr(r.flags).length} facts`}, each a flag.${rest}` : "";
}

/**
 * The facts as rows, in time order. seek(t): the time is a button that goes there; without it the time is plain.
 * lead(f): a node put before the words of a row (a link to the take it comes from).
 */
export function factRows(flags, { seek = null, lead = null } = {}) {
  const at = (f) => (typeof f.t === "number" ? f.t : -1);
  const rows = [...arr(flags)].sort((a, b) => at(a) - at(b));
  return h("ul", { class: "fc-list" }, rows.map((f) => {
    const time = factTime(f);
    const item = String(f.item || "");
    return h("li", { class: f.state === "open" || f.state === "task" ? "" : "fc-closed" },
      h("div", { class: "row wrap" },
        time && seek ? button(time, { small: true, title: "Go to this time", onClick: () => seek(f.t) }) : time ? h("span", { class: "mono small" }, time) : null,
        h("span", { class: "small muted" }, factKind(f)),
        item.startsWith("shot:") && !lead ? h("span", { class: "small muted" }, inWords(item)) : null,
        lead ? lead(f) : null,
        f.state && f.state !== "open" ? h("span", { class: "small faint" }, f.state === "task" ? "made a task" : f.note ? `${f.state === "addressed" ? "closed" : f.state}: ${f.note}` : f.state) : null),
      h("div", { class: "fc-text" }, f.text || ""),
      factCaution(f) ? h("div", { class: "small muted" }, factCaution(f)) : null,
      withoutWords(f.without) ? h("div", { class: "small warn" }, withoutWords(f.without)) : null);
  }));
}
