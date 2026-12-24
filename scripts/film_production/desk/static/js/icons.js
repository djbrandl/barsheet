// barsheet: the icons. Drawn for the desk on one 24 grid, one stroke, no fill, in the colour of the words beside them.
// An icon never stands alone: its words stay, so it is hidden from screen readers.

const NS = "http://www.w3.org/2000/svg";

const PATHS = {
  // the steps of a film
  film: "M4 5h16v14H4z M8 5v14 M16 5v14 M4 9.5h4 M4 14.5h4 M16 9.5h4 M16 14.5h4",
  idea: "M9 17.5h6 M10 21h4 M12 3a6 6 0 0 0-3.6 10.8c.7.6 1.1 1.4 1.1 2.2v1.5h5V16c0-.8.4-1.6 1.1-2.2A6 6 0 0 0 12 3z",
  script: "M6 3h8.5L19 7.5V21H6z M14 3v5h5 M9 12.5h7 M9 16.5h5",
  storyboard: "M3 5h8v6H3z M13 5h8v6h-8z M3 15h8 M13 15h8 M3 19h5 M13 19h5",
  assets: "M4 4h16v16H4z M4 16.5l4.5-4.5 4 4 2.5-2.5 5 5 M15.5 7.6a1.4 1.4 0 1 0 0 2.8 1.4 1.4 0 0 0 0-2.8z",
  shots: "M3 9.5h18V20H3z M3 9.5l1-4.5 16.5-1 .5 4 M8 5l1.8 4.4 M13.5 4.5l1.8 4.4",
  pick: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M8 12.3l2.8 2.8L16.2 9.5",
  cut: "M6 4a2.7 2.7 0 1 0 0 5.4A2.7 2.7 0 0 0 6 4z M6 14.6A2.7 2.7 0 1 0 6 20a2.7 2.7 0 0 0 0-5.4z M8.2 8.3L20 18 M8.2 15.7L20 6",
  // who does it, and what is done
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
  forward: "M9 5l7 7-7 7",
  queue: "M4 6h11 M4 12h11 M4 18h7 M18 9.5v9 M15 15.5l3 3 3-3",
  send: "M4 12L20 4l-4.5 16-4-6.5z M11.5 13.5L20 4",
  stop: "M6 6h12v12H6z",
  check: "M5 12.5l4.5 4.5L19 7",
  reject: "M6 6l12 12 M18 6L6 18",
  flag: "M5 21V4 M5 4.5h12l-2.5 4 2.5 4H5",
  note: "M4 4h16v11l-5 5H4z M20 15h-5v5 M8 9h8 M8 13h4",
  lock: "M5 11h14v10H5z M8 11V7.5a4 4 0 0 1 8 0V11",
  copy: "M8 8h12v12H8z M16 8V4H4v12h4",
  remove: "M4 7h16 M9 7V4h6v3 M6.5 7l1 13h9l1-13 M10 11v5 M14 11v5",
  read: "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z M12 9.2a2.8 2.8 0 1 0 0 5.6 2.8 2.8 0 0 0 0-5.6z",
  upload: "M12 15V4 M7.5 8.5L12 4l4.5 4.5 M4 15v5h16v-5",
  download: "M12 4v11 M7.5 10.5L12 15l4.5-4.5 M4 15v5h16v-5",
  compare: "M4 5h7v14H4z M13 5h7v14h-7z M6.5 9h2 M6.5 12.5h2 M15.5 9h2 M15.5 12.5h2 M15.5 16h2",
  strike: "M4 12h16 M8 5.500h8 M12 5.500v3.500 M12 15v4",
  revert: "M8.5 5L4 9.5 8.5 14 M4 9.5h10a5.5 5.5 0 0 1 0 11h-4",
  // what a section is about
  waiting: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M12 7v5.5l3.5 2",
  stale: "M20 11.5A8 8 0 0 0 6 6.5L4 8.5 M4 4v4.5h4.5 M4 12.5a8 8 0 0 0 14 5l2-2 M20 20v-4.5h-4.5",
  background: "M4 5c3-1 5.5-.6 8 1.2C14.5 4.4 17 4 20 5v14c-3-1-5.5-.600-8 1.200C9.5 18.4 7 18 4 19z M12 6.200v14",
  person: "M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8z M4.5 20.500c.8-4 3.7-6 7.5-6s6.7 2 7.5 6",
  place: "M12 21s7-6.3 7-11.500a7 7 0 1 0-14 0C5 14.7 12 21 12 21z M12 7a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z",
  sound: "M9 18V6l10-2v12 M6.5 15.500a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z M16.5 13.500a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z",
  lines: "M5 5h14v9h-7l-4 4v-4H5z M8.5 8.500h7 M8.5 11h4",
  package: "M12 3l8 4.500v9L12 21l-8-4.500v-9z M4 7.500l8 4.5 8-4.5 M12 12v9",
  library: "M4 4h4v16H4z M10 4h4v16h-4z M16.5 5l3.8-1 3 15.5",
  style: "M20 4c-5 1.500-9 5-11 9l2 2c4-2 7.500-6 9-11z M8 14c-2.500 0-3 2-3 3.500 0 1.200-.8 2-2 2.500 3.500 1 7.500 0 7.500-3.500",
  look: "M12 3c3.6 4.4 6 7.5 6 11a6 6 0 0 1-12 0c0-3.5 2.4-6.6 6-11z M9.3 14.5a2.8 2.8 0 0 0 2.7 2.7",
  inbox: "M4 13l3-8h10l3 8v7H4z M4 13h5l1.5 3h3L15 13h5",
  money: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M12 6.500v11 M15 9c-.5-1-1.6-1.5-3-1.5-1.7 0-3 .8-3 2.2 0 3.1 6 1.5 6 4.6 0 1.4-1.3 2.2-3 2.2-1.4 0-2.5-.5-3-1.5",
  settings: "M4 7h9 M17 7h3 M15 5v4 M4 17h3 M11 17h9 M9 15v4 M4 12h16",
  list: "M9 6h11 M9 12h11 M9 18h11 M4.5 6h.01 M4.5 12h.01 M4.5 18h.01",
  finish: "M5 21V4h14v9H5 M9.7 4v9 M14.3 4v9 M5 8.500h14",
  health: "M3 12h4l2.5-6 4 12L16 12h5",
  world: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M3 12h18 M12 3c3 2.7 4 5.7 4 9s-1 6.3-4 9c-3-2.7-4-5.7-4-9s1-6.3 4-9z",
  backup: "M4 5h16v4H4z M5.5 9v11h13V9 M10 13h4",
  ready: "M4 6l1.5 1.500L8.5 4.5 M4 13l1.5 1.5 3-3 M4 20l1.5 1.5 3-3 M12 6.500h8 M12 13.500h8 M12 20.500h8",
};

/** The drawn icon, or null when there is none of that name. */
export function icon(name) {
  if (!Object.hasOwn(PATHS, name)) return null;
  const svg = document.createElementNS(NS, "svg");
  for (const [k, v] of Object.entries({ class: "ico", viewBox: "0 0 24 24", "aria-hidden": "true", focusable: "false" })) svg.setAttribute(k, v);
  const path = document.createElementNS(NS, "path");
  path.setAttribute("d", PATHS[name]);
  svg.appendChild(path);
  return svg;
}

// Which icon a section's title has. A title that is not here has none.
const SECTIONS = {
  "Waiting on you": "waiting", "Out of date": "stale", Flags: "flag", Background: "background", Scenes: "storyboard", Films: "film",
  "Money spent": "money", "People, places and pictures": "assets", "Real games and worlds": "world", Backup: "backup", "What was learned": "idea",
  "This film": "settings", "Name, shape and tools": "settings", Lines: "lines", Sounds: "sound", "References, in order": "library",
  Idea: "idea", Script: "script", Song: "sound", "Song brief": "note", "Spoken lines": "lines", Jobs: "shots", Shots: "storyboard",
  "Readiness by shot": "ready", Cast: "person", Places: "place", "Voices and sound": "sound", Guides: "film",
  "What the draft assumed": "claude", Wanted: "inbox", Library: "library", Looks: "look", Style: "style", Inbox: "inbox", "Loose files": "inbox",
  Locks: "lock", Package: "package", Run: "start", Takes: "film", "The take": "read", "What was logged": "list", "Recorded call": "list",
  "Add sound": "sound", "Edit list of this film": "list", "Finish of this film": "finish", Capabilities: "list", "Runs waiting to start": "queue",
  "The whole cut, watched": "read", "Side by side": "storyboard",
  "Who writes each step": "chat", Contradictions: "compare", "Session notes": "note",
};

/** A section's title with its icon before it. */
export function titled(title) {
  if (typeof title !== "string") return title;
  const name = Object.hasOwn(SECTIONS, title) ? SECTIONS[title] : title.startsWith("Spoken lines") ? "lines" : null;
  return name ? [icon(name), title] : title;
}

// Which icon a button has, by the words it begins with; the first line that fits. One that is not here has words only.
const ACTIONS = [
  [/^(Draft|Redraft|Ask Claude|Check (these )?with Claude|Run the routine)\b/, "claude"],
  [/^(Use|Add) my own (picture|file)$/, "upload"], [/^(Discuss|Ask Gemini)\b/, "chat"], [/^Activity$/, "history"],
  [/^(Edit|Write|Rename)\b/, "edit"], [/^Add a flag$/, "flag"], [/^(Add a note|Add note|Note)\b/, "note"],
  [/^Add to the run queue$/, "queue"], [/^(Add|New|Another take|\d+ variations)\b/, "add"],
  [/^Start (again )?from a clip/, "film"], [/^Compare takes$/, "storyboard"], [/^Describe/, "note"],
  [/^(Start the|Go on$|Play$|Get the exact price|Make (it|it on this PC|the picture)$)/, "start"], [/^Pause$/, "pause"], [/^To start$/, "toStart"], [/^Frame back$/, "back"], [/^Frame forward$/, "forward"],
  [/^Send\b/, "send"], [/^Stop$/, "stop"], [/^(Approve|This film is finished)/, "check"], [/^Reject$/, "reject"],
  [/^Copy\b/, "copy"], [/^(Remove|Wipe)\b/, "remove"], [/^(Read|Open$|Watch|Review with Gemini)/, "read"],
  [/^(Choose (a|the) .*file|Choose files|Drop in|Upload)/, "upload"], [/^(Save .*\.edl|Make the edit list)/, "download"],
  [/^(Put (it |the text from before )?back|Undo)\b/, "revert"], [/^(Compare|Check for contradictions)\b/, "compare"], [/^(Accept|Keep|Use this one)$/, "check"], [/^Strike( it)?$/, "strike"], [/^(Lock|Unlock) it$/, "lock"], [/^Set (a )?(cap|budget)/, "money"], [/^(Film s|S)ettings$/, "settings"],
];

function actionName(label) {
  const hit = typeof label === "string" ? ACTIONS.find(([re]) => re.test(label)) : null;
  return hit ? hit[1] : "";
}

/** What stands on a button: its icon, when it has one, and its words. */
export const face = (label) => [icon(actionName(label)), label];

/** New words on a button that is there, with the icon that goes with them (Play, then Pause). */
export function relabel(btn, label) {
  const was = btn.textContent;
  if (was === label) return;
  // the same icon stays: only the words change, so a time that runs on a button draws nothing anew
  if (actionName(was) === actionName(label) && btn.lastChild && btn.lastChild.nodeType === Node.TEXT_NODE) btn.lastChild.data = label;
  else btn.replaceChildren(...face(label).filter(Boolean));
}
