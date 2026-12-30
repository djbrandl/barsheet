// barsheet: the icons, and the two ways to say a thing with one. Drawn for the desk on one 24 grid, one stroke, no fill, in the
// colour of the words beside them. Nothing guesses an icon from words: a press says which act it is, a title which icon it has.

import { ACTS } from "./schema.js";
import { ai } from "./models.js";

const NS = "http://www.w3.org/2000/svg";

const PATHS = {
  // the kinds of things, and the steps of a film
  world: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M3 12h18 M12 3c3 2.7 4 5.7 4 9s-1 6.3-4 9c-3-2.7-4-5.7-4-9s1-6.3 4-9z",
  film: "M4 5h16v14H4z M8 5v14 M16 5v14 M4 9.5h4 M4 14.5h4 M16 9.5h4 M16 14.5h4",
  idea: "M9 17.5h6 M10 21h4 M12 3a6 6 0 0 0-3.6 10.8c.7.6 1.1 1.4 1.1 2.2v1.5h5V16c0-.8.4-1.6 1.1-2.2A6 6 0 0 0 12 3z",
  script: "M6 3h8.5L19 7.5V21H6z M14 3v5h5 M9 12.5h7 M9 16.5h5",
  song: "M9 18V6l10-2v12 M6.5 15.500a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z M16.5 13.500a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z",
  scene: "M3 4h18 M4.5 4v16 M19.5 4v16 M12 4c0 5-2.5 8.5-7.5 10 M12 4c0 5 2.5 8.5 7.5 10 M2.5 20h19",
  beat: "M12 7.5l4.5 4.5-4.5 4.5L7.5 12z M2.5 12h5 M16.5 12h5",
  storyboard: "M3 5h8v6H3z M13 5h8v6h-8z M3 15h8 M13 15h8 M3 19h5 M13 19h5",
  shot: "M3.5 8V4.5H8 M16 4.5h4.5V8 M20.5 16v3.5H16 M8 19.5H3.5V16 M12 9.2a2.8 2.8 0 1 0 0 5.6 2.8 2.8 0 0 0 0-5.6z",
  list: "M9 6h11 M9 12h11 M9 18h11 M4 6h1.2 M4 12h1.2 M4 18h1.2",
  assets: "M7.3 3.5a3.8 3.8 0 1 0 0 7.6 3.8 3.8 0 0 0 0-7.6z M13.8 3.8h6.7v6.7h-6.7z M12 13.5l4.5 7.5h-9z",
  cast: "M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8z M4.5 20.500c.8-4 3.7-6 7.5-6s6.7 2 7.5 6",
  prop: "M4 8h16v11H4z M9 8V5h6v3 M4 13h16",
  place: "M12 21s7-6.3 7-11.500a7 7 0 1 0-14 0C5 14.7 12 21 12 21z M12 7a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z",
  picture: "M4 4h16v16H4z M4 16.5l4.5-4.5 4 4 2.5-2.5 5 5 M15.5 7.6a1.4 1.4 0 1 0 0 2.8 1.4 1.4 0 0 0 0-2.8z",
  library: "M4 4h4v16H4z M10 4h4v16h-4z M16.5 5l3.8-1 3 15.5",
  style: "M20 4c-5 1.500-9 5-11 9l2 2c4-2 7.500-6 9-11z M8 14c-2.500 0-3 2-3 3.500 0 1.200-.8 2-2 2.500 3.500 1 7.500 0 7.500-3.500",
  lock: "M5 11h14v10H5z M8 11V7.5a4 4 0 0 1 8 0V11",
  voice: "M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3z M5.5 11a6.5 6.5 0 0 0 13 0 M12 17.5V21",
  lines: "M5 5h14v9h-7l-4 4v-4H5z M8.5 8.500h7 M8.5 11h4",
  speaker: "M4 9.5h3.5L12 5.5v13l-4.5-4H4z M15.5 9.3a4 4 0 0 1 0 5.4 M18 6.5a8 8 0 0 1 0 11",
  run: "M3 9.5h18V20H3z M3 9.5l1-4.5 16.5-1 .5 4 M8 5l1.8 4.4 M13.5 4.5l1.8 4.4",
  use: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M8 12.3l2.8 2.8L16.2 9.5",
  blockout: "M12 3l7.5 4.2v9.6L12 21l-7.500-4.2V7.2z M4.5 7.2L12 11.500l7.5-4.3 M12 11.500V21",
  shoot: "M3 9.5h18V20H3z M3 9.5l1-4.5 16.5-1 .5 4 M8 5l1.8 4.4 M13.5 4.5l1.8 4.4",
  prompt: "M3 5.5h18v13H3z M7 9v6 M10.5 10h7 M10.5 14h4.5",
  package: "M12 3l8 4.500v9L12 21l-8-4.500v-9z M4 7.500l8 4.5 8-4.5 M12 12v9",
  take: "M3 5h18v14H3z M10 9v6l5-3z",
  cut: "M6 4a2.7 2.7 0 1 0 0 5.4A2.7 2.7 0 0 0 6 4z M6 14.6A2.7 2.7 0 1 0 6 20a2.7 2.7 0 0 0 0-5.4z M8.2 8.3L20 18 M8.2 15.7L20 6",
  finish: "M5 21V4h14v9H5 M9.7 4v9 M14.3 4v9 M5 8.500h14",
  flag: "M5 21V4 M5 4.5h12l-2.5 4 2.5 4H5",
  // what is done
  claude: "M12 3l1.9 6.1L20 11l-6.1 1.9L12 19l-1.9-6.1L4 11l6.1-1.9z M19 17v4 M17 19h4",
  chat: "M4 5h16v11h-9l-4 4v-4H4z",
  history: "M3.5 12a8.5 8.5 0 1 0 2.8-6.3 M3.5 4v4.5H8 M12 7.5V12l3.2 2",
  edit: "M4 20l1-4.5L16.5 4l3.5 3.5L8.5 19z M14 6.5l3.5 3.5",
  add: "M12 5v14 M5 12h14",
  find: "M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13z M15.300 15.300L20 20",
  all: "M4 4h6.500v6.500H4z M13.500 4H20v6.500h-6.500z M4 13.500h6.500V20H4z M13.500 13.500H20V20h-6.500z",
  start: "M7 4.5v15L19.5 12z",
  pause: "M8 5v14 M16 5v14",
  toStart: "M6 5v14 M18 5.5v13L9 12z",
  back: "M15 5l-7 7 7 7",
  startHere: "M9 4H5v16h4 M10 12h10 M16 8l4 4-4 4",
  endHere: "M15 4h4v16h-4 M14 12H4 M8 8l-4 4 4 4",
  forward: "M9 5l7 7-7 7",
  loop: "M4 11.5V10a3.5 3.5 0 0 1 3.5-3.5H20 M16.5 3L20 6.5 16.5 10 M20 12.5V14a3.5 3.5 0 0 1-3.5 3.5H4 M7.5 14L4 17.5 7.5 21",
  mute: "M3 9.5h3.5L11 5.5v13l-4.5-4H3z M15 9l6 6 M21 9l-6 6",
  zoomIn: "M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13z M15.3 15.3L20 20 M7.5 10.5h6 M10.5 7.5v6",
  zoomOut: "M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13z M15.3 15.3L20 20 M7.5 10.5h6",
  fit: "M3.5 5v14 M20.5 5v14 M7 12h10 M9.5 9L6.8 12l2.7 3 M14.5 9l2.7 3-2.7 3",
  queue: "M4 6h11 M4 12h11 M4 18h7 M18 9.5v9 M15 15.5l3 3 3-3",
  send: "M4 12L20 4l-4.5 16-4-6.5z M11.5 13.5L20 4",
  stop: "M6 6h12v12H6z",
  check: "M5 12.5l4.5 4.5L19 7",
  reject: "M6 6l12 12 M18 6L6 18",
  aside: "M4 4h16v16H4z M8 12h8",
  note: "M4 4h16v11l-5 5H4z M20 15h-5v5 M8 9h8 M8 13h4",
  copy: "M8 8h12v12H8z M16 8V4H4v12h4",
  clear: "M9.5 19.5H20 M4 14.5L13.5 5l6 6-8.5 8.5H8.5z M9 9.5l6 6",
  remove: "M4 7h16 M9 7V4h6v3 M6.5 7l1 13h9l1-13 M10 11v5 M14 11v5",
  read: "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z M12 9.2a2.8 2.8 0 1 0 0 5.6 2.8 2.8 0 0 0 0-5.6z",
  upload: "M12 15V4 M7.5 8.5L12 4l4.5 4.5 M4 15v5h16v-5",
  download: "M12 4v11 M7.5 10.5L12 15l4.5-4.5 M4 15v5h16v-5",
  compare: "M3 5h6.75v14H3z M14.25 5H21v14h-6.75z",
  strike: "M4 12h16 M8 5.500h8 M12 5.500v3.500 M12 15v4",
  revert: "M8.5 5L4 9.5 8.5 14 M4 9.5h10a5.5 5.5 0 0 1 0 11h-4",
  earlier: "M20 12H5 M10.5 6L4.5 12l6 6",
  later: "M4 12h15 M13.5 6l6 6-6 6",
  up: "M6 14.5l6-6 6 6",
  down: "M6 9.5l6 6 6-6",
  onward: "M9.5 6l6 6-6 6",
  refresh: "M20 11.5A8 8 0 0 0 6 6.5L4 8.5 M4 4v4.5h4.5 M4 12.5a8 8 0 0 0 14 5l2-2 M20 20v-4.5h-4.5",
  touches: "M6 9.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z M18 3.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z M18 15.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z M8.3 11l7.4-4 M8.3 13l7.4 4",
  look: "M12 3c3.6 4.4 6 7.5 6 11a6 6 0 0 1-12 0c0-3.5 2.4-6.6 6-11z M9.3 14.5a2.8 2.8 0 0 0 2.7 2.7",
  model: "M7 7h10v10H7z M10 3.5V7 M14 3.5V7 M10 17v3.5 M14 17v3.5 M3.5 10H7 M3.5 14H7 M17 10h3.5 M17 14h3.5",
  more: "M5 10.9a1.1 1.1 0 1 0 0 2.2 1.1 1.1 0 0 0 0-2.2z M12 10.9a1.1 1.1 0 1 0 0 2.2 1.1 1.1 0 0 0 0-2.2z M19 10.9a1.1 1.1 0 1 0 0 2.2 1.1 1.1 0 0 0 0-2.2z",
  panel: "M3.5 5h17v14h-17z M15 5v14",
  // states, and what a page is about
  waiting: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M12 7v5.5l3.5 2",
  running: "M12 3.5a8.5 8.5 0 1 0 8.5 8.5",
  failed: "M12 4l9 16H3z M12 10v4.5 M12 17.2v.1",
  missing: "M4 7.5V4h3.5 M10.5 4h3 M16.5 4H20v3.5 M20 10.5v3 M20 16.5V20h-3.5 M13.5 20h-3 M7.5 20H4v-3.5 M4 13.5v-3",
  ready: "M4 6l1.5 1.500L8.5 4.5 M4 13l1.5 1.5 3-3 M4 20l1.5 1.5 3-3 M12 6.500h8 M12 13.500h8 M12 20.500h8",
  stale: "M10 7.5L12.5 5a4.6 4.6 0 0 1 6.5 6.5L16.5 14 M14 16.5L11.5 19A4.6 4.6 0 0 1 5 12.5L7.5 10 M8.5 3.5V6 M3.5 8.5H6 M15.5 18v2.5 M18 15.5h2.5",
  bell: "M6 17V10.5a6 6 0 0 1 12 0V17l1.5 1.5h-15z M10 21h4 M12 4.5V3",
  background: "M4 5c3-1 5.5-.6 8 1.2C14.5 4.4 17 4 20 5v14c-3-1-5.5-.600-8 1.200C9.5 18.4 7 18 4 19z M12 6.200v14",
  inbox: "M4 13l3-8h10l3 8v7H4z M4 13h5l1.5 3h3L15 13h5",
  money: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M12 6.500v11 M15 9c-.5-1-1.6-1.5-3-1.5-1.7 0-3 .8-3 2.2 0 3.1 6 1.5 6 4.6 0 1.4-1.3 2.2-3 2.2-1.4 0-2.5-.5-3-1.5",
  settings: "M3.5 8h7.5 M16 8h4.5 M13.5 5.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z M3.5 16H8 M13 16h7.5 M10.5 13.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z",
  health: "M3 12h4l2.5-6 4 12L16 12h5",
  backup: "M4 5h16v4H4z M5.5 9v11h13V9 M10 13h4",
  person: "M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8z M4.5 20.500c.8-4 3.7-6 7.5-6s6.7 2 7.5 6",
  wave: "M4 10v4 M8 7v10 M12 4v16 M16 8v8 M20 10v4",
  sound: "M9 18V6l10-2v12 M6.5 15.500a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z M16.5 13.500a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z",
};

/** The drawn icon, or null when there is none of that name. It is hidden from screen readers: words or a label say it. */
export function icon(name) {
  if (!Object.hasOwn(PATHS, name)) return null;
  const svg = document.createElementNS(NS, "svg");
  for (const [k, v] of Object.entries({ class: "ico", viewBox: "0 0 24 24", "aria-hidden": "true", focusable: "false" })) svg.setAttribute(k, v);
  const path = document.createElementNS(NS, "path");
  path.setAttribute("d", PATHS[name]);
  svg.appendChild(path);
  return svg;
}

const ORDER = Object.keys(ACTS);

/** What a press does (one of ACTS) and the words on it; without words, the act's own. */
export function act(name, words = ACTS[name].words.replace("{ai}", ai())) {
  return { act: name, icon: ACTS[name].icon, words, ...(name === "write_ai" ? { asks: {} } : {}) };
}

/** Words with an icon that is no act's: a title, a place to go to. */
export const sign = (name, words) => ({ icon: name, words });

/** Words that came with no icon get the one their place gives them (a dialog's yes, a form's save); a label with its own keeps it. */
export const withIcon = (x, name) => (x && typeof x === "object" && "words" in x ? (x.icon ? x : { ...x, icon: name }) : sign(name, x));

/** A label whose press hands work to an AI: it gets the arrow that lists who can do it. asks: {reads: it changes nothing, not: an
 *  assistant that cannot take it}. act("write_ai") is one by itself. */
export const byAi = (label, asks = {}) => ({ ...(label && typeof label === "object" ? label : { words: label }), asks });
/** The same label for a press that only opens a page or a box: no arrow. */
export const plain = (label) => ({ ...label, asks: undefined });

/** Where an act stands in a menu: every menu has the same order. */
export const orderOf = (x) => { const i = x && x.act ? ORDER.indexOf(x.act) : -1; return i < 0 ? ORDER.length - 1.5 : i; };

/** The words alone of what act() or sign() made, or of plain words. */
export const wordsOf = (x) => (x && typeof x === "object" && "words" in x ? x.words : x);

/** What stands on a press or in a title: its icon, when it has one, and its words. */
export const face = (x) => (x && typeof x === "object" && "words" in x ? [x.icon ? icon(x.icon) : null, x.words, ...(x.asks ? [arrow()] : [])] : [x]);
function arrow() {
  const el = document.createElement("span");
  el.className = "who-arrow";
  el.title = "Choose who does this one";
  el.setAttribute("aria-hidden", "true"); // the Down key opens the same list
  return el;
}

/** New words on a button that is there, with the icon that goes with them (Play, then Pause). */
export function relabel(btn, x) {
  const words = wordsOf(x);
  if (btn.textContent === words && btn.dataset.icon === ((x && x.icon) || "")) return;
  // the same icon stays: only the words change, so a time that runs on a button draws nothing anew
  if (btn.dataset.icon === ((x && x.icon) || "") && btn.lastChild && btn.lastChild.nodeType === Node.TEXT_NODE) btn.lastChild.data = words;
  else btn.replaceChildren(...face(x).filter(Boolean));
  btn.dataset.icon = (x && x.icon) || "";
}
