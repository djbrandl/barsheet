// barsheet: how one thing of the model stands on a page, the same for a scene, a shot, a run and a take: its number and
// its name, what it is made from and what it is used in, then its properties. Each is changed where it is read and saved
// by itself when the cursor leaves it; what a save causes is said over the bar (bar.js). Beside a property stands who
// wrote it: a star for Claude, a pencil for the director, and one press hands it over.

import { h, add, clear, errorText } from "./ui.js";
import { icon } from "./icons.js";
import { api } from "./api.js";
import { afterSave } from "./bar.js";
import { known, titleOf, numberOf } from "./names.js";

const arr = (x) => (Array.isArray(x) ? x : []);

// ----------------------------------------------------------------------------- a redraw that disturbs nobody
const boxes = "input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=file]), textarea";

/** Rebuild `box` only when `sig` changed. What is typed and not saved, the cursor, and where the columns are scrolled stay. */
export function redraw(box, sig, build) {
  const s = JSON.stringify(sig);
  if (box.dataset.sig === s) return false;
  const typed = new Map([...box.querySelectorAll(boxes)].filter((el) => el.dataset.key && el.value !== el.defaultValue).map((el) => [el.dataset.key, el.value]));
  const at = box.contains(document.activeElement) ? document.activeElement : null;
  const held = at && at.dataset.key ? { key: at.dataset.key, a: at.selectionStart, b: at.selectionEnd } : null;
  const scrolled = [...box.querySelectorAll("[data-scroll]")].map((el) => [el.dataset.scroll, el.scrollTop]);
  quiet = true; // the fields that go away lose the cursor: that is no reason to save them
  clear(box);
  quiet = false;
  box.dataset.sig = s;
  add(box, build());
  for (const el of box.querySelectorAll(boxes)) if (typed.has(el.dataset.key)) el.value = typed.get(el.dataset.key);
  for (const el of box.querySelectorAll("textarea[data-fit]")) fit(el);
  if (held) {
    const el = [...box.querySelectorAll("[data-key]")].find((x) => x.dataset.key === held.key);
    if (el) {
      el.focus({ preventScroll: true });
      if (typeof held.a === "number" && el.setSelectionRange && el.type !== "number") el.setSelectionRange(held.a, held.b);
    }
  }
  for (const [name, top] of scrolled) { const el = box.querySelector(`[data-scroll="${name}"]`); if (el) el.scrollTop = top; }
  return true;
}
let quiet = false;

const fit = (el) => { el.style.height = "auto"; el.style.height = `${el.scrollHeight + 2}px`; };

// ----------------------------------------------------------------------------- one property, changed in place
const text = (v) => (v === null || v === undefined ? "" : Array.isArray(v) ? v.join(", ") : String(v));

const OWN = "\u0000own";
/**
 * One control that saves itself. spec: {key, label, kind: text|area|num|select|pick|checks, value, options, body(value) -> the op,
 * said, placeholder, parse(text) -> value or throws a sentence}. pick: a list whose last entry takes words of one's own.
 */
export function control(ctx, spec) {
  const problem = h("div", { class: "hint red", attrs: { role: "alert" } });
  const was = text(spec.value);
  let busy = false;
  const send = async (value, el) => {
    if (busy || quiet) return;
    clear(problem);
    let v = value;
    try {
      if (spec.parse) v = spec.parse(value);
    } catch (e) {
      problem.textContent = e.message;
      return;
    }
    busy = true;
    el.classList.add("saving");
    try {
      const res = await (spec.send ? spec.send(v) : api.set(ctx.project, spec.body(v)));
      if ("defaultValue" in el) el.defaultValue = value;
      afterSave(ctx, res, spec.said || "Saved.");
      if (ctx.refreshAll) await ctx.refreshAll();
    } catch (e) {
      problem.textContent = errorText(e);
    } finally {
      busy = false;
      el.classList.remove("saving");
    }
  };
  const key = `f:${spec.item || ""}:${spec.key}`;
  const attrs = { "aria-label": spec.label };
  if (spec.kind === "select" || spec.kind === "pick") {
    const own = spec.kind === "pick";
    const opts = arr(spec.options).map((o) => (Array.isArray(o) ? o : [o, o]));
    if (!opts.some(([v]) => String(v) === was)) opts.unshift([was, was ? (spec.show ? spec.show(was) : was) : "Not set"]);
    else if (own && !opts.some(([v]) => v === "")) opts.push(["", "Not set"]);
    if (own) opts.push([OWN, "In your own words\u2026"]);
    const el = h("select", { class: "f", dataset: { key }, attrs }, opts.map(([v, words]) => h("option", { value: v, selected: String(v) === was }, words)));
    el.addEventListener("change", () => {
      if (el.value !== OWN) return void send(el.value, el);
      const box = control(ctx, { ...spec, kind: "text", options: null });
      const field = box.querySelector(".f");
      el.parentElement.replaceWith(box);
      field.focus();
      field.select();
      field.addEventListener("blur", () => { if (field.value === field.defaultValue && box.isConnected) box.replaceWith(control(ctx, spec)); });
    });
    return h("div", {}, el, problem);
  }
  if (spec.kind === "checks") {
    const now = new Set(arr(spec.value).map(String));
    const words = new Map(arr(spec.options).map((o) => (Array.isArray(o) ? [String(o[0]), o[1]] : [String(o), o])));
    const all = [...new Set([...words.keys(), ...now])];
    const el = h("div", { class: "f-checks", attrs: { role: "group", ...attrs } }, all.length ? all.map((v) => h("button", {
      type: "button", class: `f-check${now.has(v) ? " on" : ""}`, dataset: { key: `${key}:${v}` }, attrs: { "aria-pressed": now.has(v) ? "true" : "false" },
      on: { click: () => { if (now.has(v)) now.delete(v); else now.add(v); send(all.filter((x) => now.has(x)), el); } } }, words.get(v) || v)) : h("span", { class: "faint" }, spec.empty || "None to choose from"));
    return h("div", {}, el, problem);
  }
  const area = spec.kind === "area";
  const el = area ? h("textarea", { class: "f", rows: 1, placeholder: spec.placeholder || "Not set", dataset: { key, fit: "" }, attrs })
    : h("input", { class: "f", type: "text", placeholder: spec.placeholder || "Not set", dataset: { key }, attrs: { ...attrs, ...(spec.kind === "num" ? { inputmode: "decimal" } : {}) } });
  el.value = el.defaultValue = was;
  if (area) {
    el.addEventListener("input", () => fit(el));
    requestAnimationFrame(() => el.isConnected && fit(el));
  }
  const changed = () => el.value.trim() !== el.defaultValue.trim();
  el.addEventListener("blur", () => { if (changed()) send(el.value.trim(), el); });
  el.addEventListener("keydown", (e) => {
    if (e.isComposing) return;
    if (e.key === "Escape" && changed()) { e.stopPropagation(); el.value = el.defaultValue; clear(problem); if (area) fit(el); }
    if (e.key === "Enter" && (!area || e.ctrlKey || e.metaKey)) { e.preventDefault(); if (changed()) send(el.value.trim(), el); }
  });
  return h("div", {}, el, problem);
}

const WHO = {
  ai: ["claude", "Written by Claude, who may rework it. Change it and it is yours; press to keep it as it is."],
  hand: ["edit", "Yours: Claude leaves it as it is. Press to let Claude rework it."],
};

/** Who wrote a property, and the press that hands it over. */
export function madeBy(ctx, item, key, by) {
  const said = WHO[by];
  if (!said) return h("span", { class: "by" });
  const b = h("button", { type: "button", class: `by ${by}`, title: said[1], dataset: { key: `by:${item}:${key}` }, attrs: { "aria-label": said[1] } }, icon(said[0]));
  b.addEventListener("click", async () => {
    b.disabled = true;
    try {
      const res = await api.set(ctx.project, { op: "made.set", item, keys: key, by: by === "hand" ? "ai" : "hand" });
      afterSave(ctx, res, by === "hand" ? "Claude may rework it now." : "It is yours now.");
      if (ctx.refreshAll) await ctx.refreshAll();
    } catch (e) {
      b.disabled = false;
      b.after(h("span", { class: "hint red" }, errorText(e)));
    }
  });
  return b;
}

/** Rows of properties: [{...a control's spec, by, node}] ; node stands in place of a control. */
export function props(ctx, item, rows) {
  return h("div", { class: "props" }, rows.filter(Boolean).map((r) => [
    h("div", { class: "props-l" }, r.label),
    h("div", { class: "props-v" }, r.node || control(ctx, { ...r, item }), madeBy(ctx, item, r.made || r.key, r.by)),
  ]));
}

/** What the marks beside the properties mean; only when some are Claude's. */
export const whoKey = (some) => (some ? h("p", { class: "props-key" }, icon("claude"), "Claude filled this in. Change it and it is yours.") : null);

// ----------------------------------------------------------------------------- number and name, made from, used in
/** "Shot 3." and its name, changed in place. body(name) -> the op. */
export function nameHead(ctx, key, body) {
  const x = known(key) || { name: "", own: false };
  const field = control(ctx, { key: "name", item: key, label: "Name", kind: "text", value: x.own ? x.name : "", placeholder: x.name || "Give it a name", said: "Named.", body });
  const el = field.querySelector(".f");
  el.maxLength = 80;
  return h("h1", { class: "th-name" }, h("span", {}, `${numberOf(key)}.`), field);
}

/** A chip that goes to a thing: [words, href], [words, onClick] or a node. */
export function chip(x) {
  if (!x || x.nodeType) return x;
  const [words, to, title] = x;
  return typeof to === "string" ? h("a", { class: "chip", href: to, title }, words) : h("button", { type: "button", class: "chip", title, on: { click: to } }, words);
}

/** A chip that opens a list of things: chipList("5 shots", [[words, href]...]). */
export function chipList(words, items) {
  if (!items.length) return null;
  if (items.length === 1) return chip(items[0]);
  const list = h("div", { class: "chip-list" }, items.map(([w, to]) => h("a", { class: "chip-item", href: to }, w)));
  const el = h("details", { class: "chip-more" }, h("summary", { class: "chip" }, words), list);
  const shut = (e) => { if (!el.contains(e.target)) el.open = false; };
  el.addEventListener("toggle", () => document[el.open ? "addEventListener" : "removeEventListener"]("mousedown", shut));
  el.addEventListener("keydown", (e) => { if (e.key === "Escape" && el.open) { e.stopPropagation(); el.open = false; el.firstChild.focus(); } });
  return el;
}

/** Made from, and what came of it (`word`: Used in, Gave back). */
export function links(from, used, word = "Used in") {
  const row = (name, all) => {
    const there = all.flatMap((x) => (Array.isArray(x) && typeof x[0] !== "string" ? x : [x])).filter(Boolean); // one chip, or a list of them
    return [h("dt", {}, name), h("dd", {}, there.length ? there.map(chip) : h("span", { class: "faint" }, "nothing yet"))];
  };
  return h("dl", { class: "th-links" }, row("Made from", from), row(word, used));
}

/** The title of the page's thing when its name is not changed here. */
export const plainHead = (words) => h("h1", { class: "th-name plain" }, words);
export { titleOf };

/** The two (or three) columns of a page, each scrolled by itself. */
export const columns = (...cols) => h("div", { class: `cols c${cols.length}` }, cols.map((c, i) => h("div", { class: "col-p", dataset: { scroll: `c${i}` } }, c)));
