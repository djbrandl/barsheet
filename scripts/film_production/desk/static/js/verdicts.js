// barsheet: the director's verdict, one way for every page: the dialog for a version (approve or reject, with a note), the
// dialogs for a take (a rejection can name what went wrong), and what a verdict answers (a repeated failure, where the
// work goes back to). A page opens a dialog here and redraws itself; nothing here rules without his press, and nothing
// is prefilled.

import { api, seenAt } from "./api.js";
import { h, clear, field, toast, attempt, confirmDialog, promptDialog, modal, refusalWords } from "./ui.js";
import { itemHref } from "./form.js";
import { stepHref, STEP_LABELS } from "./nav.js";

// ----------------------------------------------------------------------------- a version
/**
 * Ask the director for the verdict's note. Reject needs one; Approve takes an optional one.
 * Resolves {note} ("" when left empty) or null when the director backs out. `act(note)` sends the verdict from inside
 * the dialog, so a refusal is shown there and what was typed is kept.
 */
async function askVerdict(verdict, what, act = null) {
  const reject = verdict === "reject";
  const note = await promptDialog({
    // with `act`, the dialog sends the verdict itself and stays open, with the note, when it is refused
    act,
    title: `${reject ? "Reject" : "Approve"} ${what}`,
    text: reject ? "Say what is wrong. The note is kept with your verdict." : "",
    label: reject ? "Note (needed)" : "Note (optional)",
    required: reject,
    multiline: true,
    confirmLabel: reject ? "Reject" : "Approve",
    kind: reject ? "reject" : "approve",
  });
  return note === null ? null : { note };
}

/**
 * The director's verdict on a waiting version: {scope, kind, v, seen}, named `what` in the dialog. It is on the words he
 * read: `seen` is the mark the page was given with the version, and `url` its text's address when it is read in a
 * dialog of its own (the mark of that reading then counts); a version rewritten since is refused. Resolves true once it
 * is kept, false when he backed out; a refusal stays in the dialog with what was typed.
 */
export async function ruleVersion(project, { scope, kind, v, seen, url = null }, verdict, what) {
  const body = { scope, kind, v, verdict, seen: seenAt(url) || seen };
  const ans = await askVerdict(verdict, what, (note) => api.review(project, note ? { ...body, note } : body));
  if (!ans) return false;
  toast(verdict === "approve" ? "Approved." : "Rejected.", "ok");
  return true;
}

// ----------------------------------------------------------------------------- a take
/** Approve a take, asked first. `where` names its world on a page that shows several. Resolves the server's answer, or null. */
export async function approveTake(project, jobId, n, where = "") {
  const yes = await confirmDialog({
    title: `Approve take ${n}`,
    text: `Approve take ${n} of ${jobId}${where}? The ledger keeps the verdict.`,
    confirmLabel: "Approve",
    kind: "approve",
  });
  if (yes !== true) return null;
  return attempt(() => api.takeVerdict(project, { job: jobId, take: n, verdict: "approve" }), `Take ${n} approved.`);
}

/**
 * Reject a take: the note (needed) and its symptoms, one or more, from fp's table. The server keeps both with the
 * verdict; afterwards the take shows where each symptom sends the work. Resolves the server's answer, or null.
 */
export function rejectTake(project, jobId, n, symptomTable, where = "") {
  const note = h("textarea", { class: "textarea", rows: 3 });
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
    if (!text) {
      problem.textContent = "Say why the take is rejected.";
      note.focus();
      return;
    }
    const symptoms = boxes.filter((b) => b.checked).map((b) => b.value);
    busy = true;
    let res;
    try {
      const body = { job: jobId, take: n, verdict: "reject", note: text };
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
      h("p", { class: "muted" }, "The ledger keeps the verdict, your note and the symptoms. Each symptom names where the work goes back to."),
      field(`Why is take ${n} rejected? (needed)`, note),
      h("div", { class: "field" }, h("span", { class: "label" }, "What went wrong: one or more"), list),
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
