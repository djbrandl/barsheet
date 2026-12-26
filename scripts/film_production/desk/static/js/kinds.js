// barsheet: a thing of the model as every page shows it: its kind's icon, its number and name, and where it stands. The kinds,
// their states and the words for both are schema.js; which state a thing is in comes with its name, in every read of the
// world and in the answer to every save. A page never works a state out for itself.

import { KINDS, STATES, FIELDS } from "./schema.js";
import { ai } from "./models.js";
import { icon } from "./icons.js";
import { h } from "./ui.js";
import { known, placed } from "./names.js";

export const kindOf = (key) => String(key).slice(0, String(key).indexOf(":"));

/** {label, help} of a field of a kind, the same on a page, in a form and in a sentence; {} for a field that is a page's own. */
export function fieldOf(kind, field) {
  const f = (FIELDS[kind] || {})[field] || {};
  return f.help && f.help.includes("{ai}") ? { ...f, help: f.help.replace("{ai}", ai()) } : f;
}

/** The state a thing is in, by its key; null when nothing is known of it. */
export const stateOf = (key) => (known(key) || {}).state || null;
export const isIn = (key, ...states) => states.includes(stateOf(key));
const saysOf = (key) => (STATES[kindOf(key)] || {})[stateOf(key)] || null;

/** Where it stands in words, "in the cut"; "" when nothing is known. */
export const stateWords = (key) => (saysOf(key) || { words: "" }).words;
/** What stands behind its state, in a sentence, when there is more to say. */
export const whyOf = (key) => (known(key) || {}).why || "";
/** Whether it asks something of the director. */
export const asks = (key) => (saysOf(key) || {}).mark === "you";

const SHAPE = { done: "check", failed: "failed" }; // the others are drawn by scene.css
/** The mark of a state: a shape, so it reads without its colour. */
export function mark(key) {
  const s = saysOf(key);
  return s ? h("span", { class: `mk ${s.mark}`, title: s.words, attrs: { "aria-hidden": "true" } }, SHAPE[s.mark] ? icon(SHAPE[s.mark]) : null) : null;
}

/** Mark and words: "in the cut". */
export function stateSays(key) {
  const s = saysOf(key);
  return s ? h("span", { class: `st ${s.mark}` }, mark(key), s.words, (known(key) || {}).locked ? [icon("lock"), "locked"] : null) : null;
}

export const kindIcon = (key) => icon((KINDS[(known(key) || {}).as || kindOf(key)] || {}).icon || "");

/** One thing named on a page, always the same: its kind's icon, its number and name, and where it stands when `state` asks for it.
    to: an address, or what a press does. */
export function ref(key, to, { words = placed(key), state = true, title = "" } = {}) {
  const inside = [kindIcon(key), h("span", { class: "ref-words" }, words), state ? mark(key) : null];
  const said = title || [words, state ? stateWords(key) : ""].filter(Boolean).join(", ");
  return typeof to === "function" ? h("button", { type: "button", class: "chip ref", title: said, on: { click: to } }, inside)
    : to ? h("a", { class: "chip ref", href: to, title: said }, inside) : h("span", { class: "chip ref", title: said }, inside);
}
