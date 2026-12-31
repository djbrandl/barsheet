// barsheet: the foot of every page. The bar holds what can be done with the thing that is open: one main press, at most
// two others, and More; it never scrolls away. Over it one line says what the last save caused, with its Undo and the one
// press that brings the rest up to date; it stays until the next save, until they go to another page, or until it is closed.

import { h, add, clear, button, errorText, toast, moreMenu, pressOn } from "./ui.js";
import { act, sign, face, wordsOf, byAi } from "./icons.js";
import { api } from "./api.js";
import { startReview } from "./form.js";
import { say, inWords, setNames, known } from "./names.js";
import { MODELS } from "./words.js";
import { ai } from "./models.js";

const bar = () => document.getElementById("bar");
const strip = () => document.getElementById("note");
const arr = (x) => (Array.isArray(x) ? x : []);

// ----------------------------------------------------------------------------- the bar
let shownFor = ""; // the thing whose presses stand there
let waits = null; // what the bar is to show once the menu that is being read closes
/** A press for the bar: {label (act() or words), onClick or href, disabled, title, kind, key}. A node is taken as it is. */
export function press(x, main = false) {
  if (!x || x.nodeType) return x || null;
  const inside = face(x.label);
  const cls = `btn${main ? " primary" : ""}${x.kind ? ` ${x.kind}` : ""}`;
  const el = x.href && !x.disabled ? h("a", { class: cls, href: x.href, title: x.title }, inside)
    : h("button", { class: cls, type: "button", title: x.title, disabled: x.disabled, on: pressOn(x.label, x.onClick) }, inside);
  el.dataset.key = `bar:${x.key || wordsOf(x.label)}`;
  if (x.rule) el.dataset.rule = x.rule;
  return el;
}

/** What the bar shows: {state (words or nodes), main, others: [...], ask (Ask AI about what is open: its press), more: [[words, onClick]...], what (More's name)};
    null: no bar. of: which thing it is for, where neither the address nor `what` says it. */
export function setBar(spec) {
  const el = bar();
  const of = spec ? [location.hash, spec.what || "", spec.of || ""].join("\n") : "";
  const held = el.contains(document.activeElement) ? document.activeElement.dataset.key : null;
  const menu = el.querySelector("details.more");
  waits = null;
  if (spec && menu && menu.open && of === shownFor && menu.contains(document.activeElement)) return void (waits = spec); // a menu being read is not pulled away by a refresh of the same thing: it is drawn when the menu closes
  shownFor = of;
  clear(el);
  el.hidden = !spec;
  if (!spec) return;
  const more = moreMenu(spec.what || "this", arr(spec.more));
  if (more) {
    const head = more.querySelector(".btn.small");
    head.classList.remove("small");
    head.dataset.key = "bar:more";
    more.addEventListener("toggle", () => { if (!more.open && waits && more.isConnected) setBar(waits); });
  }
  add(el, h("div", { class: "bar-state", attrs: { role: "status" } }, spec.state || ""), arr(spec.others).map((x) => press(x)), press(spec.main, true),
    spec.ask ? press({ label: act("ask_ai"), title: "A new conversation that has read this page as it stands, and the whole film", onClick: spec.ask }) : null, more);
  const again = held && [...el.querySelectorAll("[data-key]")].find((x) => x.dataset.key === held);
  if (again) again.focus({ preventScroll: true });
}

// ----------------------------------------------------------------------------- what a save caused
const list = (names) => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`);

/** The runs whose prompt a save left behind, and what else it caused, each cause once. Earlier takes and files the desk
    writes again by itself are never in it: a take says on its own page what it was made from. */
function sort(caused) {
  const runs = new Map(); // job id -> {key, seconds}
  const rest = [];
  for (const x of arr(caused)) {
    const kind = String(x.item || "").split(":")[0];
    if (["stale-take", "stale-package"].includes(x.kind)) continue;
    if (kind === "job" && !x.no_prompt && (x.kind === "length" || x.kind === "older-than")) {
      const was = runs.get(x.item) || { key: x.item, seconds: null };
      const span = x.kind === "length" && /shots span ([\d.]+) s/.exec(x.text || "");
      runs.set(x.item, { ...was, seconds: span ? Number(span[1]) : was.seconds });
    } else rest.push(x);
  }
  return { runs: [...runs.values()], rest };
}

/** The runs brought up to what their shots are now: their length by the desk, their prompt by Claude. Starts no take. */
export async function catchUp(ctx, runs) {
  for (const r of runs) {
    const x = known(r.key);
    if (r.seconds && x) await api.set(ctx.project, { op: "job.set", scene: x.scene, id: r.key.slice(4), duration: r.seconds });
  }
  ctx.discuss("project", "The world's conversation", { mode: "do", send: true, text: runs.map((r) => briefMessage(r.key.slice(4), r.target)).join("\n\n") });
  if (ctx.refreshAll) ctx.refreshAll().catch(() => {});
}

export const briefMessage = (id, target) => `Write a new version of the prompt of take ${id}, by the guide of its model (${MODELS[target] || "its own"}) and with nothing left that fp package finds in it, that holds everything in its brief (fp brief): every shot, every picture by its label and what it is for, every spoken word, how each shot is played (what they want, what changes, the reaction, every pause with its seconds), and the art style's words. Keep what already does. Start nothing.`;

/** For a run with no prompt: its prompt from the brief, and the settings the director has not set. */
export const fillMessage = (id, target) => `${briefMessage(id, target)}\nIt has no prompt in use: write it from the brief alone, not from an earlier version. Then choose the ${MODELS[target] || "model"} settings that suit these shots with fp job set (${target === "h3" ? "--h3-size, --h3-final, --steps, --h3-loras" : "--quality, --aspect, --sound"}): leave what I set by hand and what is right already, and say in one line each what you chose and why.`;

/** For a rehearsal: the run's own words and timing, told to H3, so that what is seen here says how they are read. */
export const rehearseMessage = (id, of, bare = false) => `${briefMessage(id, "h3")}${bare ? "\nIt has no prompt in use yet." : ""}\nTake ${id} is a rehearsal of take ${of}: a quick look, on this PC, at how the action, the acting and the timing come out before ${of} is paid for. Where ${of} has a prompt in use, say what happens, when, and how it is played in its words as closely as H3's form allows, so that what is seen here says how those words are read. Leave the settings and take ${of} as they are.`;

/** Take back what one press changed: a change by its number, or every one of them, newest first. Nothing goes back unless each of them can;
    one that is stopped halfway all the same says so, with the Undo of what is left. -> whether all went back. */
export async function undo(ctx, changes) {
  const left = [changes].flat().sort((a, b) => b - a);
  const all = left.length;
  const stopped = (why) => {
    if (left.length === all) return void toast(why, "error");
    note([h("b", {}, `Undone in part: ${all - left.length} of ${all} changes went back. `), why], [undoButton(ctx, [...left])]);
    if (ctx.refreshAll) ctx.refreshAll().catch(() => {});
  };
  try {
    const looks = [];
    for (const n of left) looks.push(await api.revertPreview(ctx.project, n));
    const no = looks.find((p) => p.refused);
    if (no) return void stopped(no.refused[0]);
    while (left.length) {
      const p = left.length === all ? looks[0] : await api.revertPreview(ctx.project, left[0]); // as the world is after the one before
      if (p.refused) return void stopped(p.refused[0]);
      const res = await api.set(ctx.project, { op: "change.revert", n: p.n, seen: p.seen });
      setNames(res.names);
      left.shift();
    }
    note("Undone.");
    const said = strip().firstChild;
    setTimeout(() => { if (said && said.isConnected) note(null); }, 6000); // nothing is left to do with it
    if (ctx.refreshAll) ctx.refreshAll().catch(() => {});
    return true;
  } catch (e) {
    stopped(errorText(e));
    return false;
  }
}

/** The Undo of change `n`, or of the changes of one press; done() once it went back. */
export function undoButton(ctx, n, done) {
  const b = button(act("undo"), { small: true, onClick: async () => {
    b.disabled = true;
    if (await undo(ctx, n) && done) await done();
    b.disabled = false;
  } });
  return b;
}

let carried = false;
/** The line that was just said stays through the next change of page: the press that said it also opens another page. */
export const carryNote = () => { carried = true; };
/** Another page is open: what was said on the one before goes, unless it was carried. */
export function leaveNote() {
  if (!carried) note(null);
  carried = false;
}

/** One line over the bar. acts: buttons at its end. */
export function note(words, acts = []) {
  const el = strip();
  clear(el);
  el.hidden = !words;
  if (!words) return;
  add(el, h("div", { class: "note-words" }, words), acts, button(act("cancel", "Close"), { kind: "ghost small note-close", onClick: () => note(null) }));
}

/** After a save: `said` ("Saved."), what it caused, Undo, and Claude's look at what else follows. `review`: that look begins at once.
    res.undo: the numbers of every change of a press of several saves, null when they cannot all go back; res.no_undo: why not, where that is
    known. acts: further buttons. */
export function afterSave(ctx, res, said = "Saved.", { review = false, after, acts: more = [] } = {}) {
  if (!res) return;
  setNames(res.names);
  const { runs, rest } = sort(res.caused);
  const first = arr(res.lines).map((x) => /^(?:notice|note|warning): (.+)$/.exec(x)).filter(Boolean)[0];
  const words = [h("b", {}, said)];
  if (runs.length) words.push(` The ${runs.length === 1 ? "prompt" : "prompts"} of ${list(runs.map((r) => inWords(r.key)))} ${runs.length === 1 ? "says" : "say"} it the old way.`);
  else if (rest.length) words.push(` ${rest.length === 1 ? cap(say(rest[0].text)) : `${rest.length} other things were made before this change.`}`.replace(/([^.])$/, "$1."));
  else if (first) words.push(` ${cap(say(first[1]))}`.replace(/([^.])$/, "$1."));
  const n = "undo" in res ? res.undo : res.change && res.change.n;
  if (!n && res.no_undo) words.push(` No undo for this: ${res.no_undo}.`);
  const busy = (fn) => async (e) => { const b = e.currentTarget; b.disabled = true; try { await fn(); } catch (err) { toast(errorText(err), "error"); } b.disabled = false; };
  const acts = [...more];
  if (runs.length) acts.push(button(act("write_ai", `Have ${ai()} Rewrite ${runs.length === 1 ? "It" : "Them"}`), { small: true, onClick: busy(async () => { note(null); await catchUp(ctx, runs); }) }));
  else if (rest.length && ctx.project) acts.push(h("a", { class: "btn small", href: `#/p/${encodeURIComponent(ctx.project)}/out-of-date` }, "See Them"));
  if (n) acts.push(button(act("undo"), { small: true, onClick: busy(async () => { if (await undo(ctx, n) && after) after(); }) }));
  if (res.change && review) toast(startReview(res.change));
  else if (res.change && res.change.item) acts.push(button(byAi(sign("touches", "What Else Does It Touch?")), { kind: "ghost small", title: `${ai()} reads what this was made from and what is made from it, and suggests what to do`, onClick: () => toast(startReview(res.change)) }));
  note(words, acts);
}

const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);
