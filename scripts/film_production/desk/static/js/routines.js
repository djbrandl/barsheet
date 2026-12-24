// barsheet: the routines (named procedures under pipelines/film/routines/). Choosing one sends exactly
// "Run the routine <name>." as a do turn in the world conversation; Claude puts the routine's "Asks first" question
// to the director before acting.

import { api } from "./api.js";
import { h, button, spinner, errorText, modal, clear } from "./ui.js";

export const routineMessage = (name) => `Run the routine ${name}.`;

/** Send the routine as a do turn in the project's general conversation. */
export function runRoutine(ctx, name) {
  if (ctx && ctx.discuss) ctx.discuss("project", "The world's conversation", { mode: "do", text: routineMessage(name), send: true });
}

/** A button on an empty state that offers one routine by name. */
export function routineButton(ctx, name, words) {
  return button(words, { small: true, title: `Runs the routine ${name} in the world conversation; Claude asks its first question before acting`, onClick: () => runRoutine(ctx, name) });
}

/**
 * The primary button on an empty step: a first draft with one routine, for a film, scene, wanted picture, `cast:Name` or `location:Name`,
 * without its question.
 * A press while a turn runs is held as the world's next message; when one is held already it waits in the box.
 */
export function draftButton(ctx, name, id, words, small = true) {
  return button(words, {
    kind: "primary", small, title: "Claude writes a first draft without asking first; what it writes is then the version in use",
    onClick: () => askDraft(ctx, name, id),
  });
}

/** What that button sends. */
export function askDraft(ctx, name, id, { stay = false } = {}) {
  if (ctx && ctx.discuss) ctx.discuss("project", "The world's conversation", { mode: "do", text: `Draft the routine ${name} for ${id}.`, send: true, stay });
}

/** One press for every text between the idea and a storyboard with its cast, for the open film; null when they are there, or one alone is left. */
export function boardPress(ctx, label = "Take it to the storyboard") {
  const d = ctx.data || {};
  const b = d.board;
  if (!b || !b.next || (b.left.length < 2 && !b.more)) return null;
  if (ctx.builds()) return { label: "Claude is on it", icon: "claude", disabled: true };
  const film = (d.films || []).find((f) => f.id === d.film) || {};
  return { label, icon: "claude", title: `Claude writes, one after the other: ${b.left.join(", ")}${b.more ? ", then each scene's beats and shots" : ""}. Each page fills as it goes, and Stop works at any point. No picture or video is started.`,
    onClick: (e) => { if (e) e.currentTarget.disabled = true; ctx.buildRest(d.film, film.title || "The film", "storyboard"); } };
}

/** The list of routines (title and its "Asks first" line); `choose(name)` is called with the one picked. */
export function openRoutines(choose) {
  const body = h("div", { class: "rt" }, h("div", { class: "muted small" }, spinner(), " Reading the routines..."));
  const m = modal({ title: "Routines", body });
  api.routines().then((d) => {
    const list = Array.isArray(d && d.routines) ? d.routines : [];
    clear(body);
    if (!list.length) return void body.appendChild(h("p", { class: "small muted" }, "No routines are set up."));
    body.appendChild(h("p", { class: "small faint" }, "A routine runs as a Do turn in the world conversation. Claude asks its first question before acting."));
    const rows = list.map((r) => h("button", {
      class: "rt-row", type: "button",
      on: { click: () => { m.close(); choose(r.name); } },
    }, h("span", { class: "rt-title" }, r.title || r.name), r.asks ? h("span", { class: "small muted" }, `Asks first: ${r.asks}`) : null));
    body.appendChild(h("div", { class: "rt-list" }, rows));
    rows[0].focus();
  }, (e) => { clear(body).appendChild(h("div", { class: "hint red" }, errorText(e))); });
  return m;
}
