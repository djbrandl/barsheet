// barsheet: what the director says of a version and of a take, one way for every page. A version: "Keep this one" (a mark
// nothing waits for) and "Use this version" (going back to an earlier one), one press each, in the version menu or beside
// the version dropdown. A take: Approve and Reject with one note (verdictPresses), the dialog in which a rejection can name
// what went wrong, and what the verdict answers (a repeated failure, where the work goes back to).

import { api, ApiError } from "./api.js";
import { h, clear, field, pill, button, fmt, toast, attempt, modal, openFile, refusalWords } from "./ui.js";
import { compareItem } from "./compare.js";
import { itemHref } from "./form.js";
import { stepHref, STEP_LABELS } from "./nav.js";
import { ruleKey } from "./keys.js";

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
        h("span", { class: "row wrap" }, h("b", {}, x.v), x.v === slot.v ? pill("met", "in use") : null, x.mark && !(x.v === slot.v && x.mark === "rejected") ? pill("none", x.mark) : null, h("span", { class: "small muted" }, fmt.date(x.date))),
        [x.note, ...(x.notes || [])].filter(Boolean).map((t) => h("span", { class: "small muted" }, t))),
      h("div", { class: "fl-row-acts" },
        x.file && x.file.exists ? button(x.file.kind === "text" ? "Read" : "Open", { small: true, onClick: () => openFile(x.file, project) }) : h("span", { class: "small muted" }, "not on disk"),
        versionActs(project, at, x, x.v === slot.v, async () => { m.close(); await done(); })));
    m = modal({ title: `Versions of ${at.what}`, wide: true, body: [
      slot.said ? h("p", { class: "small muted" }, `${slot.said}.`) : null,
      slot.versions.map(row)], actions: [...(compare ? [{ label: compare[0], onClick: (close) => { close(); compare[1](); } }] : []), { label: "Close", kind: "ghost" }] });
  };
  const btn = button(`${[slot.v, slot.mark].filter(Boolean).join(", ")} ▾`, { small: true, kind: "ghost mono", title: "Every version: read one, go back to it, keep it", onClick: open });
  btn.setAttribute("aria-label", `Versions of ${at.what}: ${slot.v} is in use`);
  return btn;
}

// ----------------------------------------------------------------------------- a take
/**
 * The verdict of one take where it is watched: one note, which may stay empty, and the two presses it goes with. The server
 * puts it on the take and in the take log. rule(verdict, note) resolves the answer, or null: then the note stays in its box.
 */
export function verdictPresses(rule) {
  const note = h("textarea", { class: "textarea", rows: 2, placeholder: "What worked, or what did not" });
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
  return h("div", {}, field("Note (optional)", note),
    h("div", { class: "row wrap rev-verdict" },
      ruleKey(button("Approve", { kind: "approve", onClick: press("approve") }), "approve"),
      ruleKey(button("Reject", { kind: "reject", onClick: press("reject") }), "reject")));
}

/** Approve a take: one press, and Undo beside what it answers (undoVerdict). Resolves the server's answer, or null. */
export function approveTake(project, jobId, n, note = "") {
  return attempt(() => api.takeVerdict(project, { job: jobId, take: n, verdict: "approve", ...(note ? { note } : {}) }), `Take ${n} approved.`);
}

/** The Undo beside a verdict just given (`res`, its answer): the change goes back, and done() is called. */
export function undoVerdict(project, res, done) {
  const btn = button("Undo", {
    small: true,
    onClick: async () => {
      btn.disabled = true;
      const back = await attempt(async () => {
        const p = await api.revertPreview(project, res.change);
        if (p.refused) throw new ApiError(p.refused[0], 409);
        return api.set(project, { op: "change.revert", n: res.change, seen: p.seen });
      }, "The verdict is taken back.");
      btn.disabled = false;
      if (back) await done();
    },
  });
  return btn;
}

/**
 * Reject a take: a note (said: the one typed beside the press) and its symptoms from fp's table, both optional. The server
 * keeps both with the verdict; afterwards the take shows where each symptom sends the work. Resolves the server's answer, or null.
 */
export function rejectTake(project, jobId, n, symptomTable, where = "", said = "") {
  const note = h("textarea", { class: "textarea", rows: 3, value: said });
  const boxes = symptomTable.map((sy) => h("input", { type: "checkbox", value: sy.key }));
  const list = h("div", { class: "rev-symptoms", attrs: { role: "group", "aria-label": "Symptoms" } },
    symptomTable.map((sy, i) => h("label", { class: "rev-symptom" }, boxes[i],
      h("span", {}, h("span", {}, sy.label), h("span", { class: "small faint" }, ` back to ${STEP_LABELS[sy.step] || sy.step}: ${sy.first}`)))));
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
    toast(`Take ${n} rejected.`, "ok");
    done(res);
  };
  const asked = new Promise((resolve) => { done = resolve; });
  modal({
    title: `Reject take ${n} of ${jobId}${where}`,
    wide: true,
    onClose: () => {
      closed = true;
      if (!busy) done(null);
    },
    body: [
      h("p", { class: "muted" }, "All of this is optional. Each symptom names where the work goes back to."),
      field("Note (optional)", note),
      h("div", { class: "field" }, h("span", { class: "label" }, "What went wrong"), list),
      problem,
    ],
    actions: [{ label: "Cancel", kind: "ghost" }, { label: "Reject", kind: "reject", onClick: send }],
  });
  return asked;
}

// ----------------------------------------------------------------------------- what a verdict answers
/** The notices fp printed with a verdict (the same failure twice), or null. */
export function verdictNotices(res) {
  const notices = Array.isArray(res.notices) ? res.notices.filter((x) => typeof x === "string" && x.trim()) : [];
  return notices.length ? h("div", { class: "banner amber rev-notices" }, notices.map((l) => h("div", {}, l))) : null;
}

/** An asset key in words: "rung:s01/blockout" -> "s01's blockout", "cast:Fury" -> "Fury", "lock:K001" -> "lock K001". */
function itemWords(key) {
  const i = key.indexOf(":");
  const kind = key.slice(0, i);
  const id = key.slice(i + 1);
  if (kind === "rung") { const [sid, rung] = id.split("/"); return `${sid}'s ${rung === "previs" ? "pre-vis" : rung}`; }
  return kind === "cast" || kind === "location" ? id : `${kind} ${id}`;
}

/**
 * The address of one place a symptom points at, else the symptom's step, in the take's own film: the page this is read
 * on may belong to no film. A place is a thread key, or a lock's bare id.
 */
export function routeHref(project, film, r, place) {
  return place ? itemHref(project, keyOf(place), null, film) : stepHref(project, film, r.step);
}
const keyOf = (place) => (place.includes(":") ? place : `lock:${place}`);

/** Each symptom of a rejected take, the step it sends the work back to, the concrete place and a link to it. */
export function routeView(project, film, take) {
  const route = Array.isArray(take.route) ? take.route : [];
  if (!route.length) return null;
  return h("div", { class: "rev-route" },
    h("div", { class: "rev-sub" }, "Where this goes back to"),
    h("ul", { class: "rev-routelist" }, route.map((r) => {
      const keys = Array.isArray(r.points_at) && r.points_at.length ? r.points_at : [null];
      return h("li", {},
        h("div", { class: "row wrap" },
          h("span", { class: "card-title" }, r.label),
          h("span", { class: "small muted" }, `back to ${STEP_LABELS[r.step] || r.step}`)),
        h("div", { class: "small" }, r.where || r.first),
        h("div", { class: "row wrap" }, keys.map((k) =>
          h("a", { class: "btn small", href: routeHref(project, film, r, k) }, `Open ${k ? itemWords(keyOf(k)) : STEP_LABELS[r.step] || r.step}`))));
    })));
}
