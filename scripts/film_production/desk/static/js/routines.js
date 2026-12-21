// Film Desk: the routines (named procedures under pipelines/film/routines/). Choosing one sends exactly
// "Run the routine <name>." as a do turn in the project conversation; Claude puts the routine's "Asks first" question
// to the director before acting.

import { api } from "./api.js";
import { h, button, spinner, errorText, modal, clear } from "./ui.js";

export const routineMessage = (name) => `Run the routine ${name}.`;

/** Send the routine as a do turn in the project's general conversation. */
export function runRoutine(ctx, name) {
  if (ctx && ctx.discuss) ctx.discuss("project", "General conversation", { mode: "do", text: routineMessage(name), send: true });
}

/** A button on an empty state that offers one routine by name. */
export function routineButton(ctx, name, words) {
  return button(words, { small: true, title: `Runs the routine ${name} in the project conversation; Claude asks its first question before acting`, onClick: () => runRoutine(ctx, name) });
}

/** The list of routines (title and its "Asks first" line); `choose(name)` is called with the one picked. */
export function openRoutines(choose) {
  const body = h("div", { class: "rt" }, h("div", { class: "muted small" }, spinner(), " Reading the routines..."));
  const m = modal({ title: "Routines", body });
  api.routines().then((d) => {
    const list = Array.isArray(d && d.routines) ? d.routines : [];
    clear(body);
    if (!list.length) return void body.appendChild(h("p", { class: "small muted" }, "No routines are set up."));
    body.appendChild(h("p", { class: "small faint" }, "A routine runs as a Do turn in the project conversation. Claude asks its first question before acting."));
    const rows = list.map((r) => h("button", {
      class: "rt-row", type: "button",
      on: { click: () => { m.close(); choose(r.name); } },
    }, h("span", { class: "rt-title" }, r.title || r.name), r.asks ? h("span", { class: "small muted" }, `Asks first: ${r.asks}`) : null));
    body.appendChild(h("div", { class: "rt-list" }, rows));
    rows[0].focus();
  }, (e) => { clear(body).appendChild(h("div", { class: "hint red" }, errorText(e))); });
  return m;
}
