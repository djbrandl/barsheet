// barsheet: the routines (named procedures under pipelines/film/routines/). Choosing one sends exactly
// "Run the routine <name>." as a do turn in the world conversation; Claude puts the routine's "Asks first" question
// to the director before acting.

import { withArrow } from "./whopick.js";
import { act, sign, byAi } from "./icons.js";
import { api } from "./api.js";
import { h, button, spinner, errorText, modal, clear } from "./ui.js";
import { ai } from "./models.js";

export const routineMessage = (name) => `Run the routine ${name}.`;

/**
 * The primary button on an empty step: a first draft with one routine, for a film, scene, wanted picture, `cast:Name` or `location:Name`,
 * without its question.
 * A press while a turn runs is held as the world's next message; when one is held already it waits in the box.
 */
export function draftButton(ctx, name, id, words, small = true) {
  return button(byAi(act("write_ai", words)), {
    kind: "primary", small, title: `${ai()} writes a first draft without asking first; what it writes is then the version in use`,
    onClick: () => askDraft(ctx, name, id),
  });
}

/** What that button sends. */
export function askDraft(ctx, name, id, { stay = false } = {}) {
  if (ctx && ctx.discuss) ctx.discuss("project", "The world's conversation", { mode: "do", text: `Draft the routine ${name} for ${id}.`, send: true, stay });
}

/** One press for every text between the idea and a storyboard with its cast, for the open film; null when they are there, or one alone is left. */
export function boardPress(ctx, label = `Have ${ai()} write it all, up to the shots`) {
  const d = ctx.data || {};
  const b = d.board;
  if (!b || !b.next || (b.left.length < 2 && !b.more)) return null;
  if (ctx.builds()) return { label: sign("claude", `${ai()} is on it`), disabled: true };
  const film = (d.films || []).find((f) => f.id === d.film) || {};
  return { label: act("write_ai", label), title: `${ai()} writes, one after the other: ${b.left.join(", ")}${b.more ? ", then each scene's beats and shots" : ""}. Each page fills as it goes, and Stop works at any point. No picture or video is started.`,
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
    body.appendChild(h("p", { class: "small faint" }, `A routine runs as a Do turn in the world conversation. ${ai()} asks its first question before acting.`));
    const rows = list.map((r) => withArrow(h("button", {
      class: "rt-row", type: "button",
      on: { click: () => { m.close(); choose(r.name); } },
    }, h("span", { class: "rt-title" }, r.title || r.name), r.asks ? h("span", { class: "small muted" }, `Asks first: ${r.asks}`) : null), {}, () => { m.close(); choose(r.name); }));
    body.appendChild(h("div", { class: "rt-list" }, rows));
    rows[0].focus();
  }, (e) => { clear(body).appendChild(h("div", { class: "hint red" }, errorText(e))); });
  return m;
}
