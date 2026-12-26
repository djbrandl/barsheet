// barsheet: DOM helpers and the shared components. Nothing here ever turns data into HTML: text goes in as text.

import { hold, plainly } from "./models.js";
import { richText } from "./markdown.js";
import { api, ApiError } from "./api.js";
import { act, sign, face, orderOf } from "./icons.js";
import { told } from "./names.js";

/**
 * Build an element. attrs: {class, dataset: {}, on: {event: fn}, style: {}, attrs: {raw attributes}, ...properties}.
 * children: nodes, strings, numbers, arrays of those; null, undefined and false are skipped.
 */
export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === undefined || value === null) continue;
    if (value === false) {
      // false only means something for a boolean property (spellcheck, draggable); otherwise the key is skipped
      if (key in el && typeof el[key] === "boolean") el[key] = false;
      continue;
    }
    if (key === "class") el.className = value;
    else if (key === "dataset") Object.assign(el.dataset, value);
    else if (key === "style") Object.assign(el.style, value);
    else if (key === "on") for (const [name, fn] of Object.entries(value)) el.addEventListener(name, fn);
    else if (key === "attrs") for (const [name, v] of Object.entries(value)) el.setAttribute(name, v);
    else if (key in el) {
      try {
        el[key] = value;
      } catch {
        el.setAttribute(key, value); // a read-only property such as input.list
      }
    } else el.setAttribute(key, value);
  }
  append(el, children);
  return el;
}

/** Append children the way h() does: null, undefined and false are skipped (the native append() prints "null"). */
export function add(el, ...children) {
  append(el, children);
  return el;
}

function append(el, children) {
  for (const child of children) {
    if (child === null || child === undefined || child === false) continue;
    if (Array.isArray(child)) append(el, child);
    else if (child instanceof Node) el.appendChild(child);
    else el.appendChild(document.createTextNode(String(child)));
  }
}

export function clear(el) {
  while (el.firstChild) el.removeChild(el.firstChild);
  return el;
}

function pad(n, width = 2) {
  return String(n).padStart(width, "0");
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export const fmt = {
  /** 5.678 -> "$5.68"; null -> "not priced". */
  money(x) {
    return x === null || x === undefined || Number.isNaN(Number(x)) ? "not priced" : `$${Number(x).toFixed(2)}`;
  },
  /** ISO text -> "9 Nov 2026" (local). */
  date(iso) {
    const d = iso ? new Date(iso) : null;
    return !d || Number.isNaN(d.getTime()) ? "" : `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`;
  },
  /** How long ago, in the largest unit that says it. */
  ago(iso) {
    const s = (Date.now() - new Date(iso).getTime()) / 1000;
    if (!(s >= 0) || s < 90) return "just now";
    const [n, one] = s < 5400 ? [s / 60, "minute"] : s < 129600 ? [s / 3600, "hour"] : [s / 86400, "day"];
    const r = Math.round(n);
    return `${r} ${one}${r === 1 ? "" : "s"} ago`;
  },
  /** ISO text -> "9 Nov 2026, 16:12" (local). */
  datetime(iso) {
    const d = iso ? new Date(iso) : null;
    return !d || Number.isNaN(d.getTime()) ? "" : `${fmt.date(iso)}, ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  },
  bytes(n) {
    if (n === null || n === undefined) return "";
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
    if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
    return `${(n / 1024 / 1024 / 1024).toFixed(2)} GB`;
  },
  /** Seconds -> "00:03.20" (minutes:seconds.hundredths). */
  tc(seconds) {
    // Whole hundredths first, so 1.2499 (a frame step that lands a hair short) reads 00:01.25 everywhere.
    const hundredths = Math.round(Math.max(0, Number(seconds) || 0) * 100);
    const whole = Math.floor(hundredths / 100);
    return `${pad(Math.floor(whole / 60))}:${pad(whole % 60)}.${pad(hundredths % 100)}`;
  },
  /** "step 6/6 seedance prompt" -> "Step 6/6 · seedance prompt". */
  step(text) {
    const m = /^step\s+(\S+)\s+(.*)$/.exec(text || "");
    return m ? `Step ${m[1]} · ${m[2]}` : text || "";
  },
};

/** A state pill. `state` is also the class: approved, rejected, pending, superseded, retired, met, passed, stale, none... */
export function pill(state, text) {
  return h("span", { class: `pill ${state || "none"}` }, text ?? state ?? "");
}

/**
 * The versions of one thing as a dropdown beside its name, in the order given: "v3 · kept · in use".
 * `chosen` is the version shown, `current` the one in use; onPick(v) on a change.
 */
export function versionSelect(versions, chosen, current, label, onPick) {
  const words = (x) => [String(x.v).replace(/^v(\d+)$/, "Version $1"), x.mark, x.v === current ? "in use" : ""].filter(Boolean).join(", ");
  const sel = h("select", { class: "select ver-select", attrs: { "aria-label": label } }, versions.map((x) => h("option", { value: x.v }, words(x))));
  sel.value = chosen;
  sel.addEventListener("change", () => onPick(sel.value));
  return sel;
}

/**
 * What an item offers beside its named buttons, under one small "More", last in its row. `items`: [words, onClick] each,
 * or null for one that does not apply now; with none there is no More. `what` names the item for a screen reader.
 */
export function moreMenu(what, items) {
  const parts = [{ rows: [] }]; // {head} begins the rows of another thing: a run's under its take's
  for (const x of items.filter(Boolean)) if (x.head) parts.push({ head: x.head, rows: [] }); else parts[parts.length - 1].rows.push(x);
  const filled = parts.filter((p) => p.rows.length);
  if (!filled.length) return null;
  for (const p of filled) p.rows.sort((a, b) => orderOf(a[0]) - orderOf(b[0])); // the same order in every menu, Remove last
  const summary = h("summary", { class: "btn small ghost", attrs: { "aria-label": `More for ${what}` } }, face(sign("more", "More")));
  const list = h("div", { class: "more-list", attrs: { role: "group", "aria-label": `More for ${what}` } });
  const more = h("details", { class: "more" }, summary, list);
  const shut = () => { more.open = false; };
  const outside = (e) => { if (!more.contains(e.target)) shut(); };
  add(list, filled.map((p) => [p.head && filled.length > 1 ? h("div", { class: "more-head" }, p.head) : null, p.rows.map(([words, onClick]) => button(words, { kind: `ghost${words && words.act === "remove" ? " last" : ""}`, small: true, onClick: (e) => { shut(); summary.focus(); return onClick(e); } }))]));
  more.addEventListener("toggle", () => {
    document[more.open ? "addEventListener" : "removeEventListener"]("mousedown", outside);
    list.classList.remove("end");
    const page = more.closest("#view") || document.documentElement; // it cuts off what stands out of it
    if (more.open && list.getBoundingClientRect().right > page.getBoundingClientRect().right) list.classList.add("end");
  });
  more.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !more.open) return;
    e.stopPropagation();
    shut();
    summary.focus();
  });
  return more;
}

/** Rebuild `box` only when `sig` differs from the last build, so a refresh does not disturb focus. */
export function patch(box, sig, build) {
  if (box.dataset.sig === sig) return;
  box.dataset.sig = sig;
  clear(box);
  const content = build();
  if (content) add(box, content);
}

/** A job's grade. No stored grade reads as the model reads it: final, made before drafts existed. */
export function gradePill(grade) {
  const el = pill("none", grade || "final");
  if (!grade) el.title = "made before drafts existed";
  return el;
}

export function button(label, { kind = "", onClick, title, disabled, small } = {}) {
  return h("button", { class: `btn ${kind}${small ? " small" : ""}`.trim(), type: "button", title, disabled, on: pressOn(label, onClick) }, face(label));
}

let openWho = null; // set by whopick.js: (event, button, what its label asks for, its onClick)
export function setWhoPicker(fn) { openWho = fn; }
/** The listeners of a press. One that hands work to an AI (byAi) opens the list of who can do it on its arrow, or with the Down key. */
export function pressOn(label, onClick) {
  if (!onClick) return {};
  const asks = label && label.asks;
  if (!asks) return { click: onClick };
  return {
    click: (e) => {
      const t = e && e.target;
      if (openWho && t && t.classList && t.classList.contains("who-arrow")) return void openWho(e, e.currentTarget, asks, onClick);
      if (!overlayOpen()) plainly(); // in a dialog the one it was opened with goes on
      return onClick(e);
    },
    keydown: (e) => {
      if (e.key !== "ArrowDown" || !openWho) return;
      e.preventDefault();
      openWho(e, e.currentTarget, asks, onClick);
    },
  };
}

export function emptyState(text) {
  return h("div", { class: "empty" }, text);
}

export function spinner() {
  return h("span", { class: "spinner", attrs: { role: "status", "aria-label": "working" } });
}

/** A titled block: section("Cast", {count: 3, actions: [button]}, ...children). */
export function section(title, options, ...children) {
  const { count, actions } = options || {};
  return h("div", { class: "section" },
    h("div", { class: "section-head" },
      h("h2", { class: "section-title" }, face(title)),
      count !== undefined && count !== null ? h("span", { class: "count" }, count) : null,
      actions ? h("div", { class: "row right" }, actions) : null),
    children);
}

let fieldSeq = 0;
/** A labelled field. The label names its control (the control itself, or the first input inside a wrapper). */
export function field(label, control, hint) {
  const target = control && control.matches && control.matches("input, select, textarea") ? control
    : control && control.querySelector ? control.querySelector("input, select, textarea") : null;
  const lab = h("label", {}, label);
  if (target) {
    if (!target.id) target.id = `fld-${++fieldSeq}`;
    lab.htmlFor = target.id;
  }
  return h("div", { class: "field" }, lab, control, hint ? h("div", { class: "hint" }, hint) : null);
}

/** True while the director is typing in a field: keyboard shortcuts must stand down. */
export function isTyping(event) {
  const t = event.target;
  return !!t && (t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName));
}

/** What stands in the way of a press, in words for the director: thrown by the page itself, and shown as it is. */
export class Told extends Error {}

/** The message to show for a failed call. */
export function errorText(e) {
  if (e instanceof Told) return e.message;
  if (e instanceof ApiError) return told(e.message);
  console.error(e); // the page's own fault: what it was is only there
  return "Something went wrong on this page. Reload and try again.";
}

/** A refusal as one sentence and its further lines, for a dialog's text. */
export function refusalWords(e) {
  return [errorText(e), ...(e && Array.isArray(e.lines) ? e.lines.map((x) => told(String(x))) : [])].join(" ");
}

// ----------------------------------------------------------------------------- toasts
export function toast(message, kind = "info", ms = kind === "error" ? 8000 : 4000) {
  const host = document.getElementById("toasts");
  const el = h("div", { class: `toast ${kind}`, attrs: { role: kind === "error" ? "alert" : "status" } }, message);
  host.appendChild(el);
  setTimeout(() => el.remove(), ms);
}

/** Run an async write, toast its failure, return its result or null. */
export async function attempt(fn, okMessage) {
  try {
    const out = await fn();
    if (okMessage) toast(okMessage, "ok");
    return out ?? true;
  } catch (e) {
    toast(errorText(e), "error");
    return null;
  }
}

// ----------------------------------------------------------------------------- modals
const overlays = () => document.getElementById("overlays");
const openOverlays = new Set(); // the close function of every open modal and lightbox

/** Close every open modal and lightbox as if cancelled. The shell calls this on every route change. */
export function closeOverlays() {
  for (const close of [...openOverlays]) close();
}

/** True while any modal or lightbox is open: a view must not navigate away under one. */
export function overlayOpen() {
  return openOverlays.size > 0;
}

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), audio[controls], video[controls]';

/** Keep Tab inside `root` while it is the top overlay. */
function trapTab(e, root) {
  const items = [...root.querySelectorAll(FOCUSABLE)].filter((el) => el.offsetParent !== null);
  if (!items.length) return e.preventDefault();
  const first = items[0];
  const last = items[items.length - 1];
  const inside = root.contains(document.activeElement);
  if (e.shiftKey && (!inside || document.activeElement === first)) {
    e.preventDefault();
    last.focus();
  } else if (!e.shiftKey && (!inside || document.activeElement === last)) {
    e.preventDefault();
    first.focus();
  }
}

/**
 * modal({title, body, actions: [{label, kind, onClick(close)}], foot: [nodes], wide, onClose}) -> {close, el, buttons}
 * (`buttons` are the action buttons, in order; `foot` nodes sit at the footer's start, before them).
 * Escape and a click on the backdrop close it. An action without onClick just closes. With words typed in it that are not
 * saved (a box's defaultValue is what is saved, as in keys.js), Escape, Close and the backdrop ask once first; a box
 * marked data-asks or data-kept loses nothing.
 */
export function modal({ title, body, actions = [], foot: footNodes = [], wide = false, onClose } = {}) {
  let closed = false;
  const previous = document.activeElement;
  const free = hold(); // who was chosen for the press that opens it does what is pressed in it
  const close = () => {
    if (closed) return;
    closed = true;
    free();
    openOverlays.delete(close);
    document.removeEventListener("keydown", onKey, true);
    backdrop.remove();
    if (onClose) onClose();
    if (previous && previous.isConnected && previous.focus) previous.focus();
  };
  const typed = new Set();
  const leave = async () => {
    const words = [...typed].some((el) => el.isConnected && el.value.trim() !== el.defaultValue.trim());
    if (!words || await confirmDialog({ title: "Close without saving?", text: "What you typed here is not saved.", confirmLabel: "Close without saving", kind: "reject" })) close();
  };
  const onKey = (e) => {
    if (overlays().lastElementChild !== backdrop) return; // only the top overlay answers the keyboard
    if (e.key === "Escape") {
      e.stopPropagation();
      leave();
    } else if (e.key === "Tab") trapTab(e, box);
  };
  const buttons = actions.map((a) => button(a.label, { kind: a.kind || "", onClick: () => (a.onClick ? a.onClick(close) : close()) }));
  const extra = footNodes.filter(Boolean);
  const foot = buttons.length || extra.length ? h("div", { class: "modal-foot" }, extra, extra.length ? h("span", { class: "spacer" }) : null, buttons) : null;
  const box = h("div", { class: `modal${wide ? " wide" : ""}`, attrs: { role: "dialog", "aria-modal": "true" } },
    h("div", { class: "modal-head" }, h("span", { class: "truncate" }, title || ""), h("span", { class: "spacer" }),
      button(act("cancel", "Close"), { kind: "ghost small", onClick: leave })),
    h("div", { class: "modal-body" }, body),
    foot);
  const backdrop = h("div", { class: "backdrop", on: { mousedown: (e) => { if (e.target === backdrop) leave(); } } }, box);
  box.addEventListener("input", (e) => { if (e.target.matches("textarea, input[type=text], input[type=number]") && !e.target.matches("[data-asks], [data-kept]")) typed.add(e.target); });
  overlays().appendChild(backdrop);
  openOverlays.add(close);
  document.addEventListener("keydown", onKey, true);
  // The first field that can really take focus (a hidden file input cannot), else the first action, else Close.
  const fields = [...box.querySelectorAll(".modal-body :is(input:not([type=hidden]):not([type=file]):not([disabled]), textarea:not([disabled]), select:not([disabled]))")];
  const first = fields.find((el) => el.offsetParent !== null) || box.querySelector(".modal-foot .btn:not([disabled])") || box.querySelector(".modal-body .btn:not([disabled])") || box.querySelector(".btn");
  if (first) first.focus();
  return { close, el: box, buttons };
}

/** Resolves true when confirmed. */
export function confirmDialog({ title = "Confirm", text = "", confirmLabel = "Confirm", kind = "primary" } = {}) {
  return new Promise((resolve) => {
    let answer = false;
    modal({
      title,
      body: h("p", {}, text),
      onClose: () => resolve(answer),
      actions: [
        { label: act("cancel"), kind: "ghost" },
        { label: confirmLabel, kind, onClick: (close) => { answer = true; close(); } },
      ],
    });
  });
}

/** Ask for one piece of text. Resolves with the text (trimmed), or null when cancelled. */
/**
 * A one-field dialog. Resolves the typed value, or null when backed out. With `save` (async value -> anything), the
 * dialog does the write itself: a refusal shows its sentence (and any further lines) under the field, and the dialog
 * stays open with what was typed.
 */
export function promptDialog({ title = "", text = "", label = "", required = false, multiline = false, confirmLabel = "Save", kind = "primary", initial = "", placeholder = "", type = "text", save = null } = {}) {
  return new Promise((resolve) => {
    let answer = null;
    let busy = false;
    let closed = false;
    const control = multiline
      ? h("textarea", { class: "textarea", rows: 4, placeholder })
      : h("input", { class: "input", type, placeholder });
    control.value = control.defaultValue = initial;
    const problem = h("div", { class: "hint red", attrs: { role: "alert" } });
    const submit = async (close) => {
      if (busy) return;
      const value = control.value.trim();
      clear(problem);
      if (required && !value) {
        problem.textContent = "This is needed.";
        control.focus();
        return;
      }
      if (save) {
        busy = true;
        try {
          await save(value);
        } catch (e) {
          busy = false;
          add(problem, h("div", {}, errorText(e)),
            e && Array.isArray(e.lines) && e.lines.length ? h("div", { class: "fm-lines" }, e.lines.map((l) => h("div", { class: "fm-line mono small" }, String(l)))) : null);
          if (closed) {
            toast(refusalWords(e), "error");
            resolve(null);
          } else control.focus();
          return;
        }
        busy = false;
      }
      answer = value;
      if (closed) resolve(answer);
      else close();
    };
    const m = modal({
      title,
      body: [text ? h("p", { class: "muted" }, text) : null, field(label, control), problem],
      onClose: () => {
        closed = true;
        if (!busy) resolve(answer); // closed while the write is on its way: its answer still comes
      },
      actions: [{ label: act("cancel"), kind: "ghost" }, { label: confirmLabel, kind, onClick: submit }],
    });
    // preventDefault: without it the same key press goes on to press whatever takes focus next (a following dialog's button)
    if (!multiline) control.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.repeat) { e.preventDefault(); submit(m.close); } });
  });
}

/** A text file in a modal. */
export function reader({ title, textUrl }) {
  const body = h("div", { class: "reader" }, spinner());
  modal({ title, body, wide: true });
  api.text(textUrl).then(
    (d) => {
      if (/\.(md|markdown)$/i.test(d.path || "")) {
        body.classList.replace("reader", "md-page");
        richText(body, d.text);
      } else clear(body).appendChild(document.createTextNode(d.text));
      if (d.truncated) body.appendChild(h("p", { class: "muted" }, "\n(The file is longer; this is its first part.)"));
    },
    (e) => clear(body).appendChild(h("p", { class: "red" }, errorText(e))));
}

// ----------------------------------------------------------------------------- media
/** The one placeholder wording for a file that is not on disk, or that is but cannot be shown. */
export function missingText(file, unreadableFile = false) {
  const name = (file && (file.name || file.path)) || "";
  return `${unreadableFile ? "file unreadable" : "file missing"}${name ? `: ${name}` : ""}`;
}

/** A picture or clip that failed to load: its box becomes the neutral placeholder (no broken-image mark, no black box). */
function unreadable(box, file) {
  box.classList.add("placeholder");
  clear(box).appendChild(document.createTextNode(missingText(file, true)));
}

/** A thumbnail for a {file}. Images and video show a frame; audio, text, folders and missing files show a label. */
export function mediaThumb(file, { onClick, shape = "" } = {}) {
  const cls = `thumb ${shape}`.trim();
  if (!file || !file.exists) return h("div", { class: `${cls} placeholder` }, file ? missingText(file) : "none");
  if (file.kind === "image" && file.url) {
    const box = h("div", { class: cls, on: onClick ? { click: onClick } : {} });
    return add(box, h("img", { src: file.url, alt: file.name || "", loading: "lazy", on: { error: () => unreadable(box, file) } }));
  }
  if (file.kind === "video" && file.url) {
    const box = h("div", { class: cls, on: onClick ? { click: onClick } : {} });
    return add(box, h("video", { src: file.url, preload: "metadata", muted: true, playsInline: true, on: { error: () => unreadable(box, file) } }),
      h("span", { class: "badge" }, "video"));
  }
  return h("div", { class: `${cls} placeholder`, style: onClick ? { cursor: "pointer" } : {}, on: onClick ? { click: onClick } : {} }, file.kind);
}

/**
 * Full-screen viewer for image and video {file}s. Left and right arrows move, Escape closes.
 */
export function lightbox(files, index = 0) {
  const items = (files || []).filter((f) => f && f.exists && f.url && (f.kind === "image" || f.kind === "video"));
  if (!items.length) return;
  let i = Math.min(Math.max(0, index), items.length - 1);
  const stage = h("div", { class: "lightbox-stage" });
  const caption = h("span", { class: "truncate" });
  const counter = h("span", { class: "faint nowrap" });
  const show = () => {
    const f = items[i];
    const failed = () => clear(stage).appendChild(h("div", { class: "lightbox-missing" }, missingText(f, true)));
    clear(stage).appendChild(f.kind === "image"
      ? h("img", { src: f.url, alt: f.name, on: { error: failed } })
      : h("video", { src: f.url, controls: true, autoplay: true, loop: true, playsInline: true, on: { error: failed } }));
    caption.textContent = f.name;
    caption.title = f.path || "";
    counter.textContent = items.length > 1 ? `${i + 1} of ${items.length}` : "";
  };
  const step = (d) => {
    i = (i + d + items.length) % items.length;
    show();
  };
  const previous = document.activeElement;
  const close = () => {
    openOverlays.delete(close);
    document.removeEventListener("keydown", onKey, true);
    box.remove();
    if (previous && previous.isConnected && previous.focus) previous.focus();
  };
  const onKey = (e) => {
    if (overlays().lastElementChild !== box) return;
    if (e.key === "Tab") return trapTab(e, box);
    if (e.key === "Escape") close();
    else if (e.key === "ArrowLeft") step(-1);
    else if (e.key === "ArrowRight") step(1);
    else return;
    e.preventDefault();
    e.stopPropagation();
  };
  const closeButton = button(act("cancel", "Close"), { kind: "ghost", onClick: close });
  const box = h("div", { class: "lightbox", attrs: { role: "dialog", "aria-modal": "true" }, on: { mousedown: (e) => { if (e.target === stage) close(); } } },
    stage,
    h("div", { class: "lightbox-bar" }, caption, counter, h("span", { class: "spacer" }), closeButton),
    items.length > 1 ? h("button", { class: "lightbox-nav prev", type: "button", attrs: { "aria-label": "previous" }, on: { click: () => step(-1) } }, "‹") : null,
    items.length > 1 ? h("button", { class: "lightbox-nav next", type: "button", attrs: { "aria-label": "next" }, on: { click: () => step(1) } }, "›") : null);
  overlays().appendChild(box);
  openOverlays.add(close);
  document.addEventListener("keydown", onKey, true);
  show();
  closeButton.focus();
}

/**
 * A grid of thumbs with captions for a list of {file}s; images and video open in the lightbox, text in the reader.
 */
export function fileGrid(files, { project, shape = "" } = {}) {
  const list = files || [];
  if (!list.length) return emptyState("No files.");
  return h("div", { class: "grid thumbs" }, list.map((f) =>
    h("div", {},
      f.kind === "audio" && f.url
        ? h("div", { class: `thumb ${shape} placeholder`.trim(), style: { padding: "8px" } }, h("audio", { src: f.url, controls: true, preload: "none" }))
        : mediaThumb(f, { shape, onClick: () => openFile(f, project, list) }),
      h("div", { class: "thumb-caption", title: f.path }, f.name))));
}

/**
 * Look at a {file}: an image or video in the lightbox (among `siblings` when given), text in the reader,
 * a folder as a grid of its files, audio in a small player.
 */
export function openFile(file, project, siblings) {
  if (!file || !file.exists) return toast("That file is not on disk.", "error");
  if ((file.kind === "image" || file.kind === "video") && file.url) {
    const pool = (siblings || [file]).filter((f) => f && f.exists && f.url && (f.kind === "image" || f.kind === "video"));
    return lightbox(pool, Math.max(0, pool.indexOf(file)));
  }
  if (file.kind === "text" && file.text_url) return reader({ title: file.name, textUrl: file.text_url });
  if (file.kind === "audio" && file.url) {
    return modal({ title: file.name, body: h("audio", { src: file.url, controls: true, autoplay: true }) });
  }
  if (file.kind === "folder" && project) {
    const body = h("div", {}, spinner());
    modal({ title: file.name, body, wide: true });
    return api.files(project, file.path).then(
      (d) => clear(body).appendChild(fileGrid(d.files, { project })),
      (e) => clear(body).appendChild(h("p", { class: "red" }, errorText(e))));
  }
  return toast("This kind of file cannot be shown here.", "error");
}
