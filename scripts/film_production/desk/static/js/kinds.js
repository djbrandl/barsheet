// barsheet: a thing of the model as every page shows it: its kind's icon, its number and name, and where it stands. The kinds,
// their states and the words for both are schema.js; which state a thing is in comes with its name, in every read of the
// world and in the answer to every save. A page never works a state out for itself.

import { KINDS, STATES, FIELDS, MARKS } from "./schema.js";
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

const SHAPE = { done: "check", failed: "failed" }; // the others are drawn by desk.css
/** A mark: a shape, so it reads without its colour. look: one of MARKS (schema.js); drawn: the icon of what it has, in place of the shape.
    Its words are its tip, and are read aloud when it stands `alone`, with no words beside it that say the same. */
export function flag(look, words = MARKS[look], { drawn = SHAPE[look], alone = true } = {}) {
  return h("span", { class: `mk ${look}${drawn ? " drawn" : ""}`, title: words, attrs: alone ? { role: "img", "aria-label": words } : { "aria-hidden": "true" } }, drawn ? icon(drawn) : null);
}
/** The mark of a state of a kind, where no thing has it: a row about a run that failed. */
export function markOf(kind, state, alone = true) {
  const s = (STATES[kind] || {})[state];
  return s ? flag(s.mark, s.words, { drawn: s.icon || SHAPE[s.mark], alone }) : null;
}
/** The mark of the state a thing is in. */
export const mark = (key, alone = false) => markOf(kindOf(key), stateOf(key), alone);

/** Whether a spoken line can be heard: it is recorded or has a sound, or it or its speaker (their row of the cast or of the voices) has a voice. */
export const lineHeard = (sc, ln, speaker) => Boolean(ln.recording || ln.voice || (sc.audio || []).some((a) => a && a.made_from && a.made_from.line === ln.id && !a.mute)
  || (speaker && (speaker.voice_id || (speaker.voice || speaker.voice_file || {}).exists)));

/** The marks of one version of a text or picture: in use, and what the director said of it. */
const RULED = { kept: ["done", "lock"], "kept earlier": ["off", "lock"], rejected: ["off", "reject"] };
export const versionMarks = (x, inUse, alone = true) => [inUse ? flag("done", "In use", { alone }) : null,
  x.mark && !(inUse && x.mark === "rejected") ? (RULED[x.mark] ? flag(RULED[x.mark][0], x.mark[0].toUpperCase() + x.mark.slice(1), { drawn: RULED[x.mark][1], alone }) : h("span", { class: "small muted" }, x.mark)) : null].filter(Boolean);

/** How much of something is there: a short bar, and the count beside it. */
export const meter = (n, of, words) => h("span", { class: "mt", title: words, attrs: { role: "img", "aria-label": words } },
  h("span", { class: "mt-bar" }, h("i", { style: { width: `${of ? Math.round((n / of) * 100) : 0}%` } })), h("span", {}, `${n}/${of}`));

/** What every mark means, one line each. */
export const marksKey = () => h("dl", { class: "mk-key" }, [...Object.entries(MARKS).map(([look, words]) => [flag(look, words, { alone: false }), words]),
  ...Object.values(STATES).flatMap((v) => Object.values(v)).filter((s) => s.icon && s.icon !== "stale").map((s) => [flag(s.mark, s.words, { drawn: s.icon, alone: false }), `A line: ${s.words}`]),
  [flag("ready", "", { drawn: "stale", alone: false }), "Behind a change"], [flag("off", "", { drawn: "lock", alone: false }), "Kept or locked"]].map(([m, words]) => [h("dt", {}, m), h("dd", {}, words)]));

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
