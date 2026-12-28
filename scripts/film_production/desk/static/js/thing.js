// barsheet: how one thing of the model stands on a page, the same for a scene, a shot, a run and a take: its number and
// its name, what it is made from and what it is used in, then its properties. Each is changed where it is read and saved
// by itself when the cursor leaves it; what a save causes is said over the bar (bar.js). Beside a property stands who
// wrote it: a star for Claude, a pencil for the director, and one press hands it over.

import { h, add, clear, errorText } from "./ui.js";
import { icon, face, act } from "./icons.js";
import { api } from "./api.js";
import { afterSave, note } from "./bar.js";
import { held, hold, letGo } from "./kept.js";
import { known, titleOf, placed, numberOf } from "./names.js";
import { fieldOf, kindIcon, kindOf, stateSays, whyOf, ref, mark } from "./kinds.js";
import { KINDS } from "./schema.js";
import { ai } from "./models.js";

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
  const at_ = ADDRESS();
  if (box.dataset.at) for (const el of box.querySelectorAll("[data-scroll]")) SCROLLED.set(`${box.dataset.at}|${el.dataset.scroll}`, el.scrollTop);
  box.dataset.at = at_;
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
  for (const el of box.querySelectorAll("[data-scroll]")) el.scrollTop = SCROLLED.get(`${at_}|${el.dataset.scroll}`) || 0;
  return true;
}
let quiet = false;
const SCROLLED = new Map(); // "<address>|<column>" -> how far it was scrolled: each thing is found where it was left
const ADDRESS = () => location.hash;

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
  const typed = `${ctx.project}|${spec.item || ""}|${spec.key}`; // where words that are not saved are kept
  let busy = false;
  let going = null; // [value]: what is on its way
  let next = null; // [value]: what was changed while a save was on its way; it is sent after it
  /** It was not saved: said at the field, or over the bar when the field has left the page. */
  const refuse = (words) => {
    problem.textContent = words;
    const from = location.hash;
    setTimeout(() => { if (!problem.isConnected) note([h("b", {}, `${spec.label} was not saved. `), words], [h("a", { class: "btn small", href: from }, face(act("open", "Go back to it")))]); }, 500);
  };
  const send = async (value, el) => {
    if (quiet) return;
    if (busy) return void (next = going && text(going[0]) === text(value) ? null : [value]);
    clear(problem);
    let v = value;
    try {
      if (spec.parse) v = spec.parse(value);
    } catch (e) {
      return void refuse(e.message);
    }
    busy = true;
    going = [value];
    el.classList.add("saving");
    let done = false;
    try {
      const res = await (spec.send ? spec.send(v) : api.set(ctx.project, spec.body(v)));
      if ("defaultValue" in el) el.defaultValue = value;
      if ((held(typed) || {}).text === value) letGo(typed);
      afterSave(ctx, res, (typeof spec.said === "function" ? spec.said(v) : spec.said) || "Saved.");
      done = true;
    } catch (e) {
      refuse(errorText(e));
      if (spec.back) spec.back();
    } finally {
      busy = false;
      el.classList.remove("saving");
    }
    const more = next;
    next = null;
    if (more && done) return void send(more[0], el);
    if (done && ctx.refreshAll) await ctx.refreshAll().catch((e) => note(errorText(e)));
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
    const show = () => { for (const b of el.querySelectorAll(".f-check")) { const on = now.has(b.dataset.v); b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); } };
    const el = h("div", { class: "f-checks", attrs: { role: "group", ...attrs } }, all.length ? all.map((v) => h("button", {
      type: "button", class: "f-check", dataset: { key: `${key}:${v}`, v },
      on: { click: () => { if (now.has(v)) now.delete(v); else now.add(v); show(); send(all.filter((x) => now.has(x)), el); } } }, words.get(v) || v)) : h("span", { class: "faint" }, spec.empty || "None to choose from"));
    show();
    spec.back = () => { now.clear(); for (const v of arr(spec.value)) now.add(String(v)); show(); }; // refused: as it was
    return h("div", {}, el, problem);
  }
  const area = spec.kind === "area";
  const el = area ? h("textarea", { class: "f", rows: 1, placeholder: spec.placeholder || "Not set", dataset: { key, fit: "" }, attrs })
    : h("input", { class: "f", type: "text", placeholder: spec.placeholder || "Not set", dataset: { key }, attrs: { ...attrs, ...(spec.kind === "num" ? { inputmode: "decimal" } : {}) } });
  el.value = el.defaultValue = was;
  const kept = held(typed);
  if (kept && kept.over !== was) letGo(typed); // the value it was typed over is another one by now, or another thing's
  else if (kept && kept.text !== was) {
    el.value = kept.text;
    problem.textContent = "Typed and not saved yet. Enter saves it, Escape takes it back.";
  }
  el.addEventListener("input", () => hold(typed, el.value.trim() === el.defaultValue.trim() ? null : { text: el.value.trim(), over: el.defaultValue }));
  if (area) {
    el.addEventListener("input", () => fit(el));
    requestAnimationFrame(() => el.isConnected && fit(el));
  }
  const changed = () => el.value.trim() !== el.defaultValue.trim();
  el.addEventListener("blur", () => { if (changed()) send(el.value.trim(), el); });
  el.addEventListener("keydown", (e) => {
    if (e.isComposing) return;
    if (e.key === "Escape" && changed()) { e.stopPropagation(); el.value = el.defaultValue; letGo(typed); clear(problem); if (area) fit(el); }
    if (e.key === "Enter" && (!area || e.ctrlKey || e.metaKey)) { e.preventDefault(); if (changed()) send(el.value.trim(), el); }
  });
  return h("div", {}, el, problem);
}

const saidOf = () => ({
  ai: ["claude", `Written by AI, which may rework it. Change it and it is yours; press to keep it as it is.`],
  hand: ["edit", `Yours: ${ai()} leaves it as it is. Press to let ${ai()} rework it.`],
});

/** Who wrote a property, and the press that hands it over. */
export function madeBy(ctx, item, key, by) {
  const said = saidOf()[by];
  if (!said) return h("span", { class: "by" });
  const b = h("button", { type: "button", class: `by ${by}`, title: said[1], dataset: { key: `by:${item}:${key}` }, attrs: { "aria-label": said[1] } }, icon(said[0]));
  b.addEventListener("click", async () => {
    b.disabled = true;
    try {
      const res = await api.set(ctx.project, { op: "made.set", item, keys: key, by: by === "hand" ? "ai" : "hand" });
      afterSave(ctx, res, by === "hand" ? `${ai()} may rework it now.` : "It is yours now.");
      if (ctx.refreshAll) await ctx.refreshAll();
    } catch (e) {
      b.disabled = false;
      b.after(h("span", { class: "hint red" }, errorText(e)));
    }
  });
  return b;
}

/** Rows of properties: [{...a control's spec, by, node}] ; node stands in place of a control. A field of the model has its label and
    its line from schema.js: only a row that is a page's own brings a label. */
export function props(ctx, item, rows) {
  return h("div", { class: "props" }, rows.filter(Boolean).map((r) => {
    const { label = r.label, help = "" } = fieldOf(r.of || kindOf(item), r.key);
    return [h("div", { class: "props-l", title: help }, label),
      h("div", { class: "props-v" }, r.node || control(ctx, { ...r, item, label, placeholder: r.placeholder || help }), madeBy(ctx, item, r.made || r.key, r.by))];
  }));
}

/** What the marks beside the properties mean; only when some are Claude's. */
export const whoKey = (some) => (some ? h("p", { class: "props-key" }, icon("claude"), "AI filled this in. Change it and it is yours.") : null);

// ----------------------------------------------------------------------------- number and name, made from, used in
/** What every thing's page begins with: its kind, "Shot 3." and its name, changed in place, and under it where it stands.
    body(name) -> the op. name: of a character or a place, which has no other. of: what it belongs to, when its number alone does not say it (the run of a take). */
export function nameHead(ctx, key, body, of = null, name = null) {
  const x = known(key) || { n: null, name: name || "", own: Boolean(name) };
  const field = control(ctx, { key: "name", item: key, label: "Name", kind: "text", value: x.own ? x.name : "", placeholder: x.name || "Give it a name", said: "Named.", body });
  const el = field.querySelector(".f");
  el.maxLength = 80;
  const state = stateSays(key);
  const why = whyOf(key);
  return [h("h1", { class: "th-name" }, kindIcon(key), x.n === null ? null : h("span", {}, numberOf(key), of ? [" of ", of] : null, "."), field),
    state ? h("p", { class: "th-state" }, state, why && why !== state.textContent ? h("span", { class: "muted" }, why.replace(/([^.!?])$/, "$1.")) : null) : null];
}

/** A chip that goes somewhere: [words, act() or sign(), href], [words, onClick] or a node. A thing of the model is a ref (kinds.js). */
export function chip(x) {
  if (!x || x.nodeType) return x;
  const [words, to, title] = x;
  return typeof to === "string" ? h("a", { class: "chip", href: to, title }, face(words)) : h("button", { type: "button", class: "chip", title, on: { click: to } }, face(words));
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

/** Things of one kind: each by itself while they are few, else one chip that opens their list. to(key): the address of one. */
export function refList(keys, to, words = placed) {
  if (keys.length < 4) return keys.map((k) => ref(k, to(k), { words: words(k) }));
  const all = KINDS[kindOf(keys[0])];
  return [chipList([kindIcon(keys[0]), `${keys.length} ${all.plural.toLowerCase()}`], keys.map((k) => [[kindIcon(k), h("span", { class: "ref-words" }, words(k)), mark(k)], to(k)]))];
}

/** What it belongs to and what belongs to it, in the words of the model (LINKS, schema.js): links([LINKS.take.shot, chips...], [LINKS.take.job, ...]). A line with nothing in it
    is left out, but one that says what is missing: [LINKS.shot.beat, [], "no beat yet"]. */
export function links(...rows) {
  return h("dl", { class: "th-links" }, rows.filter(Boolean).map(([verb, all, none]) => {
    const there = arr(all).flatMap((x) => (Array.isArray(x) && typeof x[0] !== "string" && !(x[0] && x[0].words) ? x : [x])).filter(Boolean); // one chip, or a list of them
    return there.length || none ? [h("dt", {}, verb), h("dd", {}, there.length ? there.map(chip) : h("span", { class: "faint" }, none))] : null;
  }));
}

/** The same head where the name is not changed: of a page (words alone), or of a thing (key), with its kind and where it stands. */
export const plainHead = (words, key = null) => [h("h1", { class: "th-name plain" }, key ? kindIcon(key) : null, words), key && stateSays(key) ? h("p", { class: "th-state" }, stateSays(key)) : null];
export { titleOf };

/** The two (or three) columns of a page, each scrolled by itself. */
export const columns = (...cols) => h("div", { class: `cols c${cols.length}` }, cols.map((c, i) => h("div", { class: "col-p", dataset: { scroll: `c${i}` } }, c)));
