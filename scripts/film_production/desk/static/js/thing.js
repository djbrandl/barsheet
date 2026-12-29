// barsheet: how one thing of the model stands on a page, the same for a scene, a shot, a run and a take: its number and
// its name, what it is made from and what it is used in, then its properties. Each is changed where it is read and saved
// by itself when the cursor leaves it, or with the others where a page gives a form; what a save causes is said over the bar (bar.js). Beside a property stands who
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

/** Rebuild `box` only when `sig` changed. What is typed and not saved, the cursor, and where the columns are scrolled stay. A property's
    own control (control) finds its words by itself: they are its thing's, and it knows what they were typed over. now(key): the key a
    field has after the rebuild, where a thing took another number. */
export function redraw(box, sig, build, now = (key) => key) {
  const s = JSON.stringify(sig);
  if (box.dataset.sig === s) return false;
  const typed = new Map([...box.querySelectorAll(boxes)].filter((el) => el.dataset.key && !OWN_WORDS.has(el) && el.value !== el.defaultValue).map((el) => [el.dataset.key, el.value]));
  const at = box.contains(document.activeElement) ? document.activeElement : null;
  const held = at && at.dataset.key ? { key: now(at.dataset.key), a: at.selectionStart, b: at.selectionEnd } : null;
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
const OWN_WORDS = new WeakSet(); // the text fields of controls
const SCROLLED = new Map(); // "<address>|<column>" -> how far it was scrolled: each thing is found where it was left
const ADDRESS = () => location.hash;

const fit = (el) => { el.style.height = "auto"; el.style.height = `${el.scrollHeight + 2}px`; };

/** An address that something was pressed on, as the way back to it. */
const wayBack = (from) => [h("a", { class: "btn small", href: from }, face(act("open", "Go back to it")))];

/** What stands at a field whose saved value became another one after the director changed it. saved: that value in words; typed: the change
    was typed, not chosen; take(), keep(): the saved one stands there again, or the director's is to be saved over it. */
export function changedUnder(saved, typed, take, keep) {
  const short = saved.length > 160 ? `${saved.slice(0, 160)}...` : saved;
  const way = (words, fn) => h("button", { type: "button", class: "linkish", on: { click: fn } }, words);
  return [`This was changed ${typed ? "while you were typing" : "after you chose"}: yours is shown, the saved one is ${saved ? `\u201c${short}\u201d` : "empty"}. Yours is not saved until you say so. `,
    way("Take the saved one", take), " ", way("Keep mine", keep)];
}
/** The fields whose words wait for that choice, in a sentence; "" with none. */
export const chooseFirst = (labels) => (labels.length ? `Changed meanwhile: ${labels.join(", ")}. Choose there first: yours, or the saved one.` : "");

const text = (v) => (v === null || v === undefined ? "" : Array.isArray(v) ? v.join(", ") : String(v));

// ----------------------------------------------------------------------------- properties saved together
/** Two requests that go as one: the same op, and nothing named in both says two things (so never two things, nor one field twice). */
const goesWith = (a, b) => a.op === b.op && Object.keys(b).every((k) => !(k in a) || JSON.stringify(a[k]) === JSON.stringify(b[k]));

/** A form: its controls (control's spec.form) are saved together, and so are its parts (add): {label, dirty(), save() -> the answer, or throws,
    reset(), and where it has them fields(), clash() (its saved value became another one: not sent until the director chose), first() (it is
    saved before the controls), refuse(words) (why it was not saved stands at it, "" takes that off; -> whether it is seen there)}. A part saves its own thing, whatever is on the page by then.
    send(body): saves what the bodies of the controls say, where that is no field op of /set. */
export function formOf(ctx, { said = "Saved.", send = (body) => api.set(ctx.project, body) } = {}) {
  const members = new Map(); // control's own key -> the control that stands for it now
  const drafts = new Map(); // the same key -> {value, over, why}: what is changed and not saved, and why it was refused, for the control built next
  const added = new Set(); // parts that are not controls
  const heard = new Set();
  let saving = null;
  let due = false;
  const live = () => [...members.values()].filter((m) => m.el.isConnected && (m.seen = true));
  const changed = () => { live(); for (const fn of heard) fn(); };
  const clashes = (m) => Boolean(m.clash && m.clash());
  /** After what is being built stands on the page. */
  const later = () => {
    if (due) return;
    due = true;
    queueMicrotask(() => { due = false; changed(); });
  };

  const nameOf = (m) => m.spec.label || m.spec.key;
  const refresh = async () => { if (ctx.refreshAll) await ctx.refreshAll().catch((e) => note(errorText(e))); };

  const run = async () => {
    const from = ADDRESS(); // the page may be another one when an answer comes
    const all = live().filter((m) => m.dirty());
    const more = [...added].filter((m) => m.dirty());
    const dirty = all.filter((m) => !clashes(m));
    const parts = more.filter((m) => !clashes(m));
    const left = chooseFirst([...all.map((m) => [m, nameOf(m)]), ...more.map((m) => [m, m.label])].filter(([m]) => clashes(m)).map(([, x]) => x));
    if (!dirty.length && !parts.length) {
      if (left) note(left);
      return !left;
    }
    /** A field's refusal stands at it, also when the field is built again. "" takes it off. -> whether it is seen there. */
    const refuse = (m, words) => {
      drafts.set(m.key, { ...(drafts.get(m.key) || { value: m.value() }), why: words });
      const at = members.get(m.key) || m;
      at.problem.textContent = words;
      return at.problem.isConnected && ADDRESS() === from;
    };
    const notSaved = (label, words) => note([h("b", {}, `${label} was not saved. `), words], ADDRESS() === from ? [] : wayBack(from));
    for (const m of dirty) refuse(m, "");
    for (const part of parts) if (part.refuse) part.refuse("");
    const calls = []; // {body, send, fields: [[member, what it held]]}
    for (const m of dirty) {
      const value = m.value();
      let v = value;
      try {
        if (m.spec.parse) v = m.spec.parse(value);
      } catch (e) {
        if (!refuse(m, e.message)) notSaved(nameOf(m), e.message);
        return false;
      }
      const body = m.spec.send ? null : m.spec.body(v);
      const into = body && calls.find((c) => c.body && goesWith(c.body, body));
      if (into) {
        Object.assign(into.body, body);
        into.fields.push([m, value]);
      } else calls.push({ body, send: body ? null : () => m.spec.send(v), fields: [[m, value]] });
    }
    const early = parts.filter((m) => m.first && m.first());
    const ofPart = (part) => ({ part, names: [part.label], go: () => part.save(), refuse: (words) => Boolean(part.refuse && part.refuse(words)) && ADDRESS() === from });
    const steps = [...early.map(ofPart), ...calls.map((c) => ({
      names: c.fields.map(([m]) => nameOf(m)),
      go: () => (c.send ? c.send() : send(c.body)),
      saved: () => {
        for (const [m, value] of c.fields) {
          const now = members.get(m.key);
          m.commit(value);
          if (now && now !== m) now.commit(value); // built again while the save was on its way
        }
      },
      refuse: (words) => refuse(c.fields[0][0], words),
    })), ...parts.filter((part) => !early.includes(part)).map(ofPart)];

    let last = null;
    const undo = []; // the number of every change this press made; null: one that cannot be taken back
    const saved = [];
    let why = ""; // why one of them cannot, where its answer says it (no_undo)
    const answer = () => ({ ...last, undo: undo.every(Boolean) ? undo : null, no_undo: why }); // all of the press goes back, or nothing is offered
    for (const [i, step] of steps.entries()) {
      let res;
      try {
        res = await step.go();
      } catch (e) {
        const words = errorText(e);
        const seen = step.refuse(words);
        if (!saved.length) {
          if (!seen || step.part) notSaved(step.names[0], words);
          return false;
        }
        const reason = seen ? `the reason is at ${step.names.length > 1 ? step.names[0] : "the field"}` : words;
        const rest = steps.slice(i + 1).flatMap((x) => x.names);
        afterSave(ctx, answer(), [`Saved: ${saved.join(", ")}. Not saved: ${step.names.join(", ")} (${reason})${rest.length ? `, ${rest.join(", ")} (not sent after that)` : ""}.`, left].filter(Boolean).join(" "),
          { acts: ADDRESS() === from ? [] : wayBack(from) });
        await refresh();
        return false;
      }
      last = res || last;
      undo.push((res && res.change && res.change.n) || null);
      why = why || (res && res.no_undo) || "";
      saved.push(...step.names);
      if (step.saved) step.saved();
    }
    afterSave(ctx, last && answer(), left ? `${said} ${left}` : said);
    await refresh();
    return !left;
  };

  return {
    drafts,
    changed,
    /** A control takes its place; one of the same key before it, and those that left the page, are dropped. */
    join(m) {
      for (const [key, was] of members) if (was.seen && !was.el.isConnected) members.delete(key);
      members.set(m.key, m);
      later();
    },
    dirty: () => live().some((m) => m.dirty()) || [...added].some((m) => m.dirty()),
    /** Whether something is changed and not saved, also in a control that is not on the page now. */
    unsaved: () => drafts.size > 0 || [...added].some((m) => m.dirty()),
    /** The labels of what the director has to choose first (changedUnder), and whether something is left that a save would send. */
    clashes: () => [...live().filter((m) => m.dirty() && clashes(m)).map(nameOf), ...[...added].filter((m) => m.dirty() && clashes(m)).map((m) => m.label)],
    ready: () => [...live(), ...added].some((m) => m.dirty() && !clashes(m)),
    /** Every control of the form that is on the page, in words: [{key, label, value (as it stands there), saved, changed}]. A part that is no
        control brings its own with fields(). */
    fields: () => [...live().map((m) => ({ key: m.spec.key, label: nameOf(m), value: m.say(m.value()), saved: m.say(m.saved()), changed: m.dirty() })),
      ...[...added].flatMap((part) => (part.fields ? part.fields() : []))],
    onChange(fn) { heard.add(fn); },
    save() {
      if (saving) return saving;
      saving = run().catch((e) => { note(errorText(e)); return false; }).finally(() => { saving = null; changed(); });
      changed();
      return saving;
    },
    cancel() {
      const all = live();
      drafts.clear();
      for (const m of all) m.reset();
      for (const part of added) part.reset();
      changed();
    },
    add(part) {
      added.add(part);
      later();
      return () => { if (added.delete(part)) later(); };
    },
    busy: () => saving !== null,
  };
}

// ----------------------------------------------------------------------------- one property, changed in place
const OWN = "\u0000own";
const TYPED = new Map(); // what is changed and not saved in the controls that save themselves, as a form's drafts
/**
 * One control that saves itself; with spec.form it never does, and is saved and taken back with that form. spec: {key, label, kind: text|area|num|select|pick|checks, value, options, body(value) -> the op,
 * said, placeholder, off: why it cannot be changed now, parse(text) -> value or throws a sentence}. pick: a list whose last entry takes words of one's own.
 */
export function control(ctx, spec) {
  const el = made(ctx, spec);
  if (spec.off) for (const x of el.querySelectorAll(".f")) { x.disabled = true; x.title = spec.off; }
  return el;
}

function made(ctx, spec) {
  const problem = h("div", { class: "hint red", attrs: { role: "alert" } });
  const was = spec.kind === "checks" ? arr(spec.value).map(String).sort().join("\n") : text(spec.value);
  const typed = `${ctx.project}|${spec.item || ""}|${spec.key}`; // where words that are not saved are kept
  let busy = false;
  let going = null; // [value]: what is on its way
  let next = null; // [value]: what was changed while a save was on its way; it is sent after it
  const F = spec.form;
  const drafts = F ? F.drafts : TYPED;
  let over = was; // the saved value that what stands here was changed over: another one than the saved one, and the director chooses
  let commit = null; // (value): it is the saved one now
  const drop = () => { drafts.delete(typed); letGo(typed); };
  /** What was changed and not saved before this control was built. over null: it was changed while a save was on its way, so over what came of that. */
  const draft = (same) => {
    const kept = held(typed);
    const x = drafts.get(typed) || (kept && { value: kept.text, over: kept.over });
    if (!x) return null;
    if (same(x.value)) return void drop();
    if (x.over !== null && x.over !== undefined) over = x.over;
    drafts.set(typed, { ...x, over });
    if (x.why) problem.textContent = x.why;
    return x;
  };
  const line = h("div", { class: "hint", attrs: { role: "status" } });
  /** The line of a field whose saved value is another one by now. m: {clash(), saved() in words, typed, take(), keep()}. */
  const sayClash = (m) => {
    clear(line);
    if (m.clash()) add(line, changedUnder(m.saved(), m.typed, () => { m.take(); if (F) F.changed(); }, () => { m.keep(); sayClash(m); if (F) F.changed(); }));
  };
  /** In a form: the control joins it, and its error line takes the refusals. */
  const join = (wrap, m) => F.join({ key: typed, el: wrap, spec, problem, say: String, ...m });
  /** It was not saved: said at the field, or over the bar when the field has left the page. */
  const refuse = (words, from) => {
    problem.textContent = words;
    setTimeout(() => { if (!problem.isConnected) note([h("b", {}, `${spec.label} was not saved. `), words], wayBack(from)); }, 500);
  };
  const send = async (value, el) => {
    if (quiet) return;
    if (busy) return void (next = going && text(going[0]) === text(value) ? null : [value]);
    clear(problem);
    const from = ADDRESS();
    let v = value;
    try {
      if (spec.parse) v = spec.parse(value);
    } catch (e) {
      return void refuse(e.message, from);
    }
    busy = true;
    going = [value];
    el.classList.add("saving");
    let done = false;
    try {
      const res = await (spec.send ? spec.send(v) : api.set(ctx.project, spec.body(v)));
      commit(value);
      afterSave(ctx, res, (typeof spec.said === "function" ? spec.said(v) : spec.said) || "Saved.");
      done = true;
    } catch (e) {
      refuse(errorText(e), from);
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
    const unsaved = F ? draft((v) => v === was) : null;
    if (unsaved && !opts.some(([v]) => String(v) === unsaved.value)) opts.push([unsaved.value, unsaved.value]); // own words, not saved
    if (own) opts.push([OWN, "In your own words\u2026"]);
    const el = h("select", { class: "f", dataset: { key }, attrs }, opts.map(([v, words]) => h("option", { value: v, selected: String(v) === was }, words)));
    let saved = was;
    if (F) el.value = unsaved ? unsaved.value : was;
    const say = (v) => { const it = opts.find(([x]) => String(x) === v); return it ? String(it[1]) : v; };
    const m = { typed: false, clash: () => Boolean(F) && el.value !== saved && over !== saved, saved: () => say(saved), take: () => m.reset(),
      keep: () => { over = saved; drafts.set(typed, { value: el.value, over }); }, reset: () => { el.value = saved; over = saved; drop(); clear(problem); clear(line); } };
    commit = (v) => {
      if (!m.clash()) saved = v; // else what is saved stands here already, in the desk's own words
      over = saved;
      if (el.value === v || el.value === saved) { el.value = saved; drop(); } else if (F) drafts.set(typed, { value: el.value, over: null });
      sayClash(m);
    };
    el.addEventListener("change", () => {
      if (el.value !== OWN) {
        if (!F) return void send(el.value, el);
        clear(problem);
        letGo(typed); // words of one's own, before this
        if (el.value === saved) { over = saved; drop(); }
        else drafts.set(typed, { value: el.value, over });
        sayClash(m);
        return void F.changed();
      }
      if (F) drop();
      const box = control(ctx, { ...spec, kind: "text", options: null, ...(F ? { value: saved, picked: spec } : {}) });
      const field = box.querySelector(".f");
      el.parentElement.replaceWith(box);
      field.focus();
      field.select();
      field.addEventListener("blur", () => { if (field.value === field.defaultValue && box.isConnected) box.replaceWith(control(ctx, F ? { ...spec, value: field.defaultValue } : spec)); });
      if (F) F.changed();
    });
    const wrap = h("div", {}, el, line, problem);
    if (F) join(wrap, { value: () => el.value, saved: () => saved, say, dirty: () => el.value !== saved, clash: m.clash, commit, reset: m.reset });
    sayClash(m);
    return wrap;
  }
  if (spec.kind === "checks") {
    const sorted = (vs) => [...vs].map(String).sort().join("\n");
    const unsaved = F ? draft((v) => Array.isArray(v) && sorted(v) === was) : null;
    let saved = new Set(arr(spec.value).map(String));
    const now = new Set(unsaved ? unsaved.value : saved);
    const words = new Map(arr(spec.options).map((o) => (Array.isArray(o) ? [String(o[0]), o[1]] : [String(o), o])));
    const all = [...new Set([...words.keys(), ...saved, ...now])];
    const picked = () => all.filter((x) => now.has(x));
    const differs = () => now.size !== saved.size || [...now].some((v) => !saved.has(v));
    const pressed = () => {
      if (!F) return void send(picked(), el);
      clear(problem);
      if (differs()) drafts.set(typed, { value: picked(), over });
      else { over = sorted(saved); drop(); }
      sayClash(m);
      F.changed();
    };
    const show = () => { for (const b of el.querySelectorAll(".f-check")) { const on = now.has(b.dataset.v); b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); } };
    const el = h("div", { class: "f-checks", attrs: { role: "group", ...attrs } }, all.length ? all.map((v) => h("button", {
      type: "button", class: "f-check", dataset: { key: `${key}:${v}`, v },
      on: { click: () => { if (now.has(v)) now.delete(v); else now.add(v); show(); pressed(); } } }, words.get(v) || v)) : h("span", { class: "faint" }, spec.empty || "None to choose from"));
    show();
    const back = () => { now.clear(); for (const v of saved) now.add(v); show(); };
    const wrap = h("div", {}, el, line, problem);
    const savedNow = () => all.filter((x) => saved.has(x));
    const say = (vs) => vs.map((v) => words.get(v) || v).join(", ");
    const m = { typed: false, clash: () => Boolean(F) && differs() && over !== sorted(saved), saved: () => say(savedNow()), take: () => m.reset(),
      keep: () => { over = sorted(saved); drafts.set(typed, { value: picked(), over }); }, reset: () => { back(); over = sorted(saved); drop(); clear(problem); clear(line); } };
    commit = (v) => {
      if (!m.clash()) saved = new Set(v);
      over = sorted(saved);
      if (!differs()) drop(); else if (F) drafts.set(typed, { value: picked(), over: null });
      sayClash(m);
    };
    if (!F) spec.back = back; // refused: as it was
    else join(wrap, { value: picked, saved: savedNow, say, dirty: differs, clash: m.clash, commit, reset: m.reset });
    sayClash(m);
    return wrap;
  }
  const area = spec.kind === "area";
  const el = area ? h("textarea", { class: "f", rows: 1, placeholder: spec.placeholder || "Not set", dataset: { key, fit: "" }, attrs })
    : h("input", { class: "f", type: "text", placeholder: spec.placeholder || "Not set", dataset: { key }, attrs: { ...attrs, ...(spec.kind === "num" ? { inputmode: "decimal" } : {}) } });
  OWN_WORDS.add(el);
  el.value = el.defaultValue = was;
  const unsaved = draft((v) => String(v).trim() === was.trim());
  if (unsaved) {
    el.value = unsaved.value;
    if (!unsaved.why && over === was && held(typed)) problem.textContent = `Typed and not saved yet. ${F ? "Save keeps it" : "Enter saves it"}, Escape takes it back.`;
  }
  if (area) {
    el.addEventListener("input", () => fit(el));
    requestAnimationFrame(() => el.isConnected && fit(el));
  }
  const changed = () => el.value.trim() !== el.defaultValue.trim();
  const keep = (since) => { drafts.set(typed, { value: el.value, over: since }); hold(typed, { text: el.value.trim(), over: since }); };
  const takeBack = () => { el.value = over = el.defaultValue; drop(); clear(problem); clear(line); if (area) fit(el); };
  const m = { typed: true, clash: () => changed() && over !== el.defaultValue, saved: () => el.defaultValue.trim(), take: () => takeBack(),
    keep: () => { over = el.defaultValue; keep(over); if (!F) send(el.value.trim(), el); } };
  commit = (v) => {
    const mine = el.value.trim() === v;
    if (!m.clash()) el.defaultValue = v; // else what is saved stands here already, in the desk's own words
    over = el.defaultValue;
    if (mine) el.value = el.defaultValue;
    if (changed()) keep(null); else drop();
    sayClash(m);
  };
  el.addEventListener("input", () => {
    if (changed()) keep(over);
    else { over = el.defaultValue; drop(); }
    sayClash(m);
    if (F) F.changed();
  });
  el.addEventListener("blur", () => { if (!F && changed() && !m.clash()) send(el.value.trim(), el); });
  el.addEventListener("keydown", (e) => {
    if (e.isComposing) return;
    if (e.key === "Escape" && changed()) { e.stopPropagation(); takeBack(); if (F) F.changed(); }
    if (!F && e.key === "Enter" && (!area || e.ctrlKey || e.metaKey)) { e.preventDefault(); if (changed() && !m.clash()) send(el.value.trim(), el); }
  });
  const wrap = h("div", {}, el, line, problem);
  sayClash(m);
  if (F) join(wrap, {
    value: () => el.value.trim(),
    saved: () => el.defaultValue.trim(),
    dirty: changed,
    clash: m.clash,
    commit,
    reset: () => {
      takeBack();
      if (spec.picked && wrap.isConnected) wrap.replaceWith(control(ctx, { ...spec.picked, value: el.defaultValue })); // the list again
    },
  });
  return wrap;
}

/** What a value says without the words of its buttons (a chip is a thing it names); its links and lines apart from one another. */
const wordsIn = (el) => [...el.childNodes].filter((n) => n.nodeName !== "BUTTON" || (n.classList.contains("chip") && n.textContent !== act("add"))).map((n) => (n.nodeType === 1 && n.nodeName !== "BUTTON" && n.querySelector("button, a") ? wordsIn(n) : n.textContent.trim())).filter(Boolean).join(", ");

/** What the properties on a page say, read off it, for a page whose controls save themselves: the same list as a form's fields(). */
export function shownFields(el) {
  return [...el.querySelectorAll(".th-name, .props-v")].map((box, i) => {
    const f = box.querySelector("select.f, input.f, textarea.f");
    const label = box.classList.contains("th-name") ? "Name" : box.previousElementSibling ? box.previousElementSibling.textContent : "";
    const checks = [...box.querySelectorAll(".f-check")];
    if (f && f.tagName !== "SELECT") return { key: String(i), label, value: f.value.trim(), saved: f.defaultValue.trim(), changed: f.value.trim() !== f.defaultValue.trim() };
    const value = f ? (f.selectedOptions[0] ? f.selectedOptions[0].textContent : f.value) : checks.length ? checks.filter((b) => b.classList.contains("on")).map((b) => b.textContent).join(", ") : wordsIn(box);
    return { key: String(i), label, value, saved: value, changed: false };
  }).filter((x) => x.label);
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
    its line from schema.js: only a row that is a page's own brings a label. form (formOf): the controls are saved with it. */
export function props(ctx, item, rows, form = null) {
  return h("div", { class: "props" }, rows.filter(Boolean).map((r) => {
    const { label = r.label, help = "" } = fieldOf(r.of || kindOf(item), r.key);
    return [h("div", { class: "props-l", title: help }, label),
      h("div", { class: "props-v" }, r.node || control(ctx, { ...r, item, label, placeholder: r.placeholder || help, ...(form ? { form } : {}) }), madeBy(ctx, item, r.made || r.key, r.by))];
  }));
}

/** What the marks beside the properties mean; only when some are Claude's. */
export const whoKey = (some) => (some ? h("p", { class: "props-key" }, icon("claude"), "AI filled this in. Change it and it is yours.") : null);

// ----------------------------------------------------------------------------- number and name, made from, used in
/** What every thing's page begins with: its kind, "Shot 3." and its name, changed in place, and under it where it stands.
    A version without a name of its own has none: what it films stands under it. body(name) -> the op. name: of a character or a place, which has no other. of: what it belongs to, when its number alone does not say it (the run of a take). */
export function nameHead(ctx, key, body, of = null, name = null) {
  const x = known(key) || { n: null, name: name || "", own: Boolean(name) };
  const field = control(ctx, { key: "name", item: key, label: "Name", kind: "text", value: x.own ? x.name : "", placeholder: (!key.startsWith("take:") && x.name) || "Give it a name", said: "Named.", body });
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
