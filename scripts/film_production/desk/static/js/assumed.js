// What Claude put into a draft that the director did not ask for: the lines it marked [added], each marked in the text
// itself with the press that takes it out, and the questions it left open, listed beside the text. All of it stays when
// nothing is pressed; Undo brings back what was taken out.

import { h } from "./ui.js";
import { runOp } from "./form.js";
import { toastUndo } from "./activity.js";

const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const added = (items) => (Array.isArray(items) ? items : []).filter((x) => x.is === "added");

/** The text with each added line's marks as one the page fills: `[added@<line>]`, at the end of what goes with it. */
export function markAdded(text, items) {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  for (const x of added(items)) {
    for (let i = x.line - 1; i < x.end; i++) lines[i] = lines[i].replace(/[ \t]*(`?)\[added(?::[^\]\n]*)?\]\1/gi, "");
    lines[x.end - 1] += ` [added@${x.line}]`;
  }
  return lines.join("\n");
}

/** Fill those marks in the drawn text. `of`: what assumedCard takes. */
export function fillAdded(ctx, el, of) {
  const at = new Map(added(of.items).map((x) => [String(x.line), x]));
  for (const mark of el.querySelectorAll(".md-added[data-line]")) mark.replaceWith(takeOut(ctx, of, at.get(mark.dataset.line)));
}

let busy = false; // the text changes under the other lines: one at a time

/** "Claude added this", and the press that takes it out. */
export function takeOut(ctx, { scope, kind, v, seen, what, onDone }, x, words = "Claude added this") {
  const out = h("span", {});
  const stays = x.under ? `. The ${count(x.under, "line", "lines")} under it ${x.under === 1 ? "stays" : "stay"}` : "";
  const press = h("button", { type: "button", class: "linkish", title: `Takes it out of ${what}${stays}`, on: { click: async () => {
    if (busy) return;
    busy = true;
    const res = await runOp(ctx.project, { op: "text.settle", scope, kind, v, base: seen, accept: [], strike: [x.line] }, { host: out });
    busy = false;
    if (!res) return;
    toastUndo(ctx, `Taken out of ${what}.`, { n: res.change && res.change.n, after: onDone });
    await onDone();
  } } }, "Take it out");
  return h("span", { class: "asm-mark" }, words ? `${words}. ` : "", press, out);
}

/** Beside the text: how much Claude added, and the questions it left open. Null when there is neither. */
export function assumedCard(ctx, of) {
  const items = Array.isArray(of.items) ? of.items : [];
  const more = of.marked === undefined ? added(items).length : of.marked;
  const open = items.filter((x) => x.is === "question");
  if (!more && !open.length) return null;
  return h("section", { class: "asm", attrs: { "aria-label": "What Claude added" } },
    more ? h("p", { class: "muted" }, `Claude added ${count(more, "line", "lines")} of its own, marked in the text. They stay unless you take them out.`) : null,
    open.length ? [h("h4", { class: "asm-title" }, "Claude left this open. Answer it in the chat, or take it out."),
      h("ul", { class: "asm-list" }, open.map((x) => h("li", { class: "asm-row" }, h("span", { class: "asm-text" }, x.text, " ", takeOut(ctx, of, x, "")))))] : null);
}
