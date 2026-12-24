// barsheet: what the director says of a version and of a take, one way for every page. A version: "Keep this one" (a mark
// nothing waits for) and "Use this version" (going back to an earlier one), one press each, in the version menu or beside
// the version dropdown. A take: Approve and Reject with one note (verdictPresses), the dialog in which a rejection can name
// what went wrong, and what the verdict answers (a repeated failure, where the work goes back to).

import { api } from "./api.js";
import { h, clear, field, pill, button, fmt, toast, attempt, modal, openFile, refusalWords } from "./ui.js";
import { compareItem } from "./compare.js";
import { itemHref } from "./form.js";
import { stepHref, STEP_LABELS } from "./nav.js";
import { ruleKey } from "./keys.js";
import { titleOf } from "./names.js";
import { MODELS } from "./words.js";

// ----------------------------------------------------------------------------- a version
const isKept = (x) => String((x && x.mark) || "").startsWith("kept");
const DONE = { keep: "is kept.", unkeep: "is no longer marked.", use: "is the one in use.", note: "has your note." };

/** send(act, text) -> the press that says it of version `x`, one at a time. */
function sender(project, at, x, done) {
  let busy = false;
  const of = { scope: at.scope, kind: at.kind, v: x.v };
  return (act, text) => async () => {
    if (busy) return;
    busy = true;
    const res = await attempt(() => (act === "note" ? api.note(project, { ...of, text: text() }) : api.review(project, { ...of, act })), `${x.v} of ${at.what} ${DONE[act]}`);
    busy = false;
    if (!res) return;
    for (const line of Array.isArray(res.notices) ? res.notices : []) toast(line, "info");
    await done();
  };
}

/** The mark as a row of a More menu, and going back to an earlier version as a button: a text's page. */
export function keepItem(project, at, x, done) {
  return isKept(x) ? ["Let Claude write over this version again", sender(project, at, x, done)("unkeep")]
    : ["Protect this version from Claude", sender(project, at, x, done)("keep")];
}
export const useButton = (project, at, x, done) => button("Use this version", { small: true, onClick: sender(project, at, x, done)("use") });

/**
 * The presses on version `x` ({v, mark}) of `at` ({scope, kind, what}): keep it or not, a note of one line on it, and, on
 * one that is not in use, use it. done() after each; the desk's notices (a plan that no longer adds up) are said and stop nothing.
 */
export function versionActs(project, at, x, inUse, done) {
  const send = sender(project, at, x, done);
  const keep = button(isKept(x) ? "Take the mark off" : "Keep this one", {
    small: true, kind: "ghost", title: "A mark for a version you like: Claude does not write over it. Nothing waits for it.", onClick: send(isKept(x) ? "unkeep" : "keep"),
  });
  const line = h("input", { class: "input", type: "text", placeholder: "One line, then Enter", attrs: { "aria-label": `Note on ${x.v} of ${at.what}` } });
  const note = button("Note", { small: true, kind: "ghost", onClick: () => { note.replaceWith(line); line.focus(); } });
  line.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && line.value.trim()) send("note", () => line.value.trim())();
  });
  return [inUse ? null : button("Use this version", { small: true, onClick: send("use") }), keep, note];
}

/** "v3" or "v3, kept": the button (with its caret) that opens every version of a thing, to read one, go back to it or
 * keep it, and, of a text (`at.text`), to lay two side by side. */
export function versionMenu(project, at, slot, done) {
  const open = () => {
    let m = null;
    const compare = at.text ? compareItem({ project }, { scope: at.scope, kind: at.kind, what: at.what, count: slot.versions.length }) : null;
    const row = (x) => h("div", { class: "fl-row" },
      h("div", { class: "fl-row-text" },
        h("span", { class: "row wrap" }, h("b", {}, x.v), x.v === slot.v ? pill("met", "in use") : null, x.mark && !(x.v === slot.v && x.mark === "rejected") ? pill("none", x.mark) : null, x.for && slot.versions.some((y) => y.for && y.for !== x.for) ? h("span", { class: "small" }, `for ${MODELS[x.for] || x.for}`) : null, h("span", { class: "small muted" }, fmt.date(x.date))),
        [x.note, ...(x.notes || [])].filter(Boolean).map((t) => h("span", { class: "small muted" }, t))),
      h("div", { class: "fl-row-acts" },
        x.file && x.file.exists ? button(x.file.kind === "text" ? "Read" : "Open", { small: true, onClick: () => openFile(x.file, project) }) : h("span", { class: "small muted" }, "not on disk"),
        versionActs(project, at, x, x.v === slot.v, async () => { m.close(); await done(); })));
    m = modal({ title: `Versions of ${at.what}`, wide: true, body: [
      slot.said ? h("p", { class: "small muted" }, `${slot.said}.`) : null,
      slot.versions.map(row)], actions: [...(compare ? [{ label: compare[0], onClick: (close) => { close(); compare[1](); } }] : []), { label: "Close", kind: "ghost" }] });
  };
  const btn = button(`${[slot.v, slot.mark].filter(Boolean).join(", ") || "Earlier ones"} ▾`, { small: true, kind: "ghost mono", title: "Every version: read one, go back to it, keep it", onClick: open });
  btn.setAttribute("aria-label", `Versions of ${at.what}: ${slot.v || "none"} is in use`);
  return btn;
}

// ----------------------------------------------------------------------------- a take
/**
 * The verdict of one take where it is watched: one note, which may stay empty, and the two presses it goes with. The server
 * puts it on the take and in the take log. rule(verdict, note) resolves the answer, or null: then the note stays in its box.
 */
export function verdictPresses(rule) {
  const note = h("textarea", { class: "textarea", rows: 2, placeholder: "What worked, or what did not", attrs: { "aria-label": "A note, if you like" } });
  let busy = false;
  const press = (verdict) => async () => {
    if (busy) return;
    busy = true;
    const said = note.value;
    try {
      if (await rule(verdict, said.trim()) && note.value === said) note.value = "";
    } finally {
      busy = false;
    }
  };
  return h("div", {}, note,
    h("div", { class: "row wrap rev-verdict" },
      ruleKey(button("Use this take", { small: true, onClick: press("approve") }), "approve"),
      ruleKey(button("Not this one", { small: true, onClick: press("reject") }), "reject")));
}

/** Approve a take: one press, and Undo beside what it answers (undoVerdict). Resolves the server's answer, or null. */
export function approveTake(project, jobId, n, note = "") {
  return attempt(() => api.takeVerdict(project, { job: jobId, take: n, verdict: "approve", ...(note ? { note } : {}) }));
}

/**
 * Reject a take: a note (said: the one typed beside the press) and its symptoms from fp's table, both optional. The server
 * keeps both with the verdict; afterwards the take shows where each symptom sends the work. Resolves the server's answer, or null.
 */
export function rejectTake(project, jobId, n, symptomTable, short = {}, said = "") {
  const note = h("textarea", { class: "textarea", rows: 3, value: said });
  const boxes = symptomTable.map((sy) => h("input", { type: "checkbox", value: sy.key }));
  const list = h("div", { class: "rev-symptoms", attrs: { role: "group", "aria-label": "What is wrong with it" } },
    symptomTable.map((sy, i) => h("label", { class: "rev-symptom", title: sy.label }, boxes[i], h("span", {}, short[sy.key] || sy.label))));
  const problem = h("div", { class: "hint red", attrs: { role: "alert" } });
  let busy = false;
  let closed = false;
  let done = null; // resolves the answer; closing the dialog while the verdict is on its way does not lose it
  const send = async (close) => {
    if (busy) return;
    clear(problem);
    const text = note.value.trim();
    const symptoms = boxes.filter((b) => b.checked).map((b) => b.value);
    busy = true;
    let res;
    try {
      const body = { job: jobId, take: n, verdict: "reject" };
      if (text) body.note = text;
      if (symptoms.length) body.symptoms = symptoms;
      res = await api.takeVerdict(project, body);
    } catch (e) {
      busy = false;
      problem.textContent = refusalWords(e);
      if (closed) {
        toast(problem.textContent, "error");
        done(null);
      }
      return;
    }
    close();
    done(res);
  };
  const asked = new Promise((resolve) => { done = resolve; });
  modal({
    title: `Not ${titleOf(`take:${jobId}/${n}`)}`,
    onClose: () => {
      closed = true;
      if (!busy) done(null);
    },
    body: [
      h("div", { class: "field" }, h("span", { class: "label" }, "What is wrong with it?"), list),
      field("In your words", note),
      problem,
    ],
    actions: [{ label: "Cancel", kind: "ghost" }, { label: "Set it aside", kind: "primary", onClick: send }],
  });
  return asked;
}

// ----------------------------------------------------------------------------- where a verdict sends the work
/** An asset key in words: "rung:s01/blockout" -> "s01's blockout", "cast:Fury" -> "Fury", "lock:K001" -> "lock K001". */
function itemWords(key) {
  const i = key.indexOf(":");
  const kind = key.slice(0, i);
  const id = key.slice(i + 1);
  if (kind === "rung") { const [sid, rung] = id.split("/"); return `${rung === "previs" ? "Pre-vis" : rung[0].toUpperCase() + rung.slice(1)} of ${titleOf(`scene:${sid}`)}`; }
  return kind === "cast" || kind === "location" ? id : titleOf(key);
}

/**
 * The address of one place a symptom points at, else the symptom's step, in the take's own film: the page this is read
 * on may belong to no film. A place is a thread key, or a lock's bare id.
 */
export function routeHref(project, film, r, place) {
  return place ? itemHref(project, keyOf(place), null, film) : stepHref(project, film, r.step);
}
/** The place in words: "Tailor", "The storyboard". */
export const routeWords = (r, place) => (place ? itemWords(keyOf(place)) : STEP_LABELS[r.step] || r.step);
const keyOf = (place) => (place.includes(":") ? place : `lock:${place}`);
