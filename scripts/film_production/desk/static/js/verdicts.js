// barsheet: what the director says of a version of a text or picture, and of a video. A version: "Keep this one" (a mark
// nothing waits for) and "Use this version" (going back to an earlier one), one press each, in the version menu or beside
// the version dropdown. A video: Mark Final and Set aside with one note (verdictPresses), and what the verdict answers (a
// repeated failure, where the work goes back to).

import { act } from "./icons.js";
import { api } from "./api.js";
import { versionMarks } from "./kinds.js";
import { h, button, fmt, toast, attempt, modal, openFile } from "./ui.js";
import { compareItem } from "./compare.js";
import { itemHref } from "./form.js";
import { stepHref, STEP_LABELS } from "./nav.js";
import { ruleKey } from "./keys.js";
import { titleOf } from "./names.js";
import { MODELS } from "./words.js";
import { ai } from "./models.js";

// ----------------------------------------------------------------------------- a version
const isKept = (x) => String((x && x.mark) || "").startsWith("kept");
const DONE = { keep: "is kept.", unkeep: "is no longer marked.", use: "is the one in use.", note: "has your note." };

/** send(verdict, text) -> the press that says it of version `x`, one at a time. */
function sender(project, at, x, done) {
  let busy = false;
  const of = { scope: at.scope, kind: at.kind, v: x.v };
  return (verdict, text) => async () => {
    if (busy) return;
    busy = true;
    const res = await attempt(() => (verdict === "note" ? api.note(project, { ...of, text: text() }) : api.review(project, { ...of, act: verdict })), `${x.v} of ${at.what} ${DONE[verdict]}`);
    busy = false;
    if (!res) return;
    for (const line of Array.isArray(res.notices) ? res.notices : []) toast(line, "info");
    await done();
  };
}

/** The mark as a row of a More menu, and going back to an earlier version as a button: a text's page. */
export function keepItem(project, at, x, done) {
  return isKept(x) ? [act("unlock", `Let ${ai()} write over this version again`), sender(project, at, x, done)("unkeep")]
    : [act("lock", `Protect this version from ${ai()}`), sender(project, at, x, done)("keep")];
}
export const useButton = (project, at, x, done) => button(act("use"), { small: true, onClick: sender(project, at, x, done)("use") });

/** An earlier version of a text back in use. -> whether it is. */
export const useVersion = (project, at, v) => attempt(() => api.review(project, { scope: at.scope, kind: at.kind, v, act: "use" }), `${v} of ${at.what} ${DONE.use}`);

/**
 * The presses on version `x` ({v, mark}) of `at` ({scope, kind, what}): keep it or not, a note of one line on it, and, on
 * one that is not in use, use it. done() after each; the desk's notices (a plan that no longer adds up) are said and stop nothing.
 */
export function versionActs(project, at, x, inUse, done) {
  const send = sender(project, at, x, done);
  const keep = button(act(isKept(x) ? "unlock" : "lock"), {
    small: true, kind: "ghost", title: `A mark for a version you like: ${ai()} does not write over it. Nothing waits for it.`, onClick: send(isKept(x) ? "unkeep" : "keep"),
  });
  const line = h("input", { class: "input", type: "text", placeholder: "One line, then Enter", attrs: { "aria-label": `Note on ${x.v} of ${at.what}` } });
  const note = button(act("note", "Note"), { small: true, kind: "ghost", onClick: () => { note.replaceWith(line); line.focus(); } });
  line.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && line.value.trim()) send("note", () => line.value.trim())();
  });
  return [inUse ? null : button(act("use"), { small: true, onClick: send("use") }), keep, note];
}

/** "v3" or "v3, kept": the button (with its caret) that opens every version of a thing, to read one, go back to it or
 * keep it, and, of a text (`at.text`), to lay two side by side. */
export function versionMenu(project, at, slot, done) {
  const open = () => {
    let m = null;
    const compare = at.text ? compareItem({ project }, { scope: at.scope, kind: at.kind, what: at.what, count: slot.versions.length }) : null;
    const row = (x) => h("div", { class: "fl-row" },
      h("div", { class: "fl-row-text" },
        h("span", { class: "row wrap" }, h("b", {}, x.v), versionMarks(x, x.v === slot.v), x.for && slot.versions.some((y) => y.for && y.for !== x.for) ? h("span", { class: "small" }, `for ${MODELS[x.for] || x.for}`) : null, h("span", { class: "small muted" }, fmt.date(x.date))),
        [x.note, ...(x.notes || [])].filter(Boolean).map((t) => h("span", { class: "small muted" }, t))),
      h("div", { class: "fl-row-acts" },
        x.file && x.file.exists ? button(act("open", x.file.kind === "text" ? "Read" : "Open"), { small: true, onClick: () => openFile(x.file, project) }) : h("span", { class: "small muted" }, "not on disk"),
        versionActs(project, at, x, x.v === slot.v, async () => { m.close(); await done(); })));
    m = modal({ title: `Versions of ${at.what}`, wide: true, body: [
      slot.said ? h("p", { class: "small muted" }, `${slot.said}.`) : null,
      slot.versions.map(row)], actions: [...(compare ? [{ label: compare[0], onClick: (close) => { close(); compare[1](); } }] : []), { label: act("cancel", "Close"), kind: "ghost" }] });
  };
  const btn = button([slot.v || "Earlier ones", versionMarks({ mark: slot.mark }, false, false), "▾"], { small: true, kind: "ghost mono", title: "Every version: read one, go back to it, keep it", onClick: open });
  btn.setAttribute("aria-label", `Versions of ${at.what}: ${slot.v || "none"} is in use${slot.mark ? `, ${slot.mark}` : ""}`);
  return btn;
}

// ----------------------------------------------------------------------------- a video
/**
 * The verdict of one video where it is watched: {note, presses}: one note, which may stay empty, and the two presses it goes
 * with. The server puts it on the video and in the take log. rule(verdict, note) resolves the answer, or null: then the note
 * stays in its box.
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
  return { note, presses: h("div", { class: "row rev-verdict" },
    ruleKey(button(act("mark_final"), { small: true, onClick: press("approve") }), "approve"),
    ruleKey(button(act("aside"), { small: true, onClick: press("reject") }), "reject")) };
}

/** Mark a video final: one press, and Undo beside what it answers (undoVerdict). Resolves the server's answer, or null. */
export function approveTake(project, jobId, n, note = "") {
  return attempt(() => api.takeVerdict(project, { job: jobId, take: n, verdict: "approve", ...(note ? { note } : {}) }));
}

/** Set a video aside: one press, with the note typed beside it and what is wrong, both optional. Resolves the server's answer, or null. */
export function setTakeAside(project, jobId, n, note = "", symptoms = []) {
  return attempt(() => api.takeVerdict(project, { job: jobId, take: n, verdict: "reject", ...(note ? { note } : {}), ...(symptoms.length ? { symptoms } : {}) }));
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
 * The address of one place a symptom points at, else the symptom's step, in the video's own film: the page this is read
 * on may belong to no film. A place is a thread key, or a lock's bare id.
 */
export function routeHref(project, film, r, place) {
  return place ? itemHref(project, keyOf(place), null, film) : stepHref(project, film, r.step);
}
/** The place in words: "Tailor", "The storyboard". */
export const routeWords = (r, place) => (place ? itemWords(keyOf(place)) : STEP_LABELS[r.step] || r.step);
const keyOf = (place) => (place.includes(":") ? place : `lock:${place}`);
