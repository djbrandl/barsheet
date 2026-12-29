// What Claude put into a draft that the director did not ask for, listed beside the text: the lines it marked [added] and the
// questions it left open, each with the press that takes it out. All of it stays when nothing is pressed; Undo brings back
// what was taken out.

import { h } from "./ui.js";
import { act } from "./icons.js";
import { runOp } from "./form.js";
import { toastUndo } from "./activity.js";

const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;

let busy = false; // the text changes under the other lines: one at a time

/** The press that takes a line out of the text. */
function takeOut(ctx, { scope, kind, v, seen, what, onDone }, x) {
  const out = h("span", {});
  const stays = x.under ? `. The ${count(x.under, "line", "lines")} under it ${x.under === 1 ? "stays" : "stay"}` : "";
  const does = `Takes it out of ${what}${stays}`;
  const press = h("button", { type: "button", class: "linkish", title: does, dataset: { does }, on: { click: async () => {
    if (busy) return;
    busy = true;
    const res = await runOp(ctx.project, { op: "text.settle", scope, kind, v, base: seen, accept: [], strike: [x.line] }, { host: out });
    busy = false;
    if (!res) return;
    toastUndo(ctx, `Taken out of ${what}.`, { n: res.change && res.change.n, after: onDone });
    await onDone();
  } } }, act("take_out").words);
  return h("span", { class: "asm-mark" }, press, out);
}

/** The presses of the card in `el` are off while `why` says so, "" lets them go again. */
export function holdTakeOut(el, why) {
  for (const b of el.querySelectorAll(".asm-mark .linkish")) {
    b.disabled = Boolean(why);
    b.title = why || b.dataset.does;
  }
}

/** Beside the text: what Claude added, and the questions it left open. Null when there is neither. of.marked: how many are
    marked where they stand, on a page that shows each line by itself; without it they are listed here. */
export function assumedCard(ctx, of) {
  const items = Array.isArray(of.items) ? of.items : [];
  const mine = items.filter((x) => x.is === "added");
  const listed = of.marked === undefined;
  const more = listed ? mine.length : of.marked;
  const open = items.filter((x) => x.is === "question");
  if (!more && !open.length) return null;
  const list = (all) => h("ul", { class: "asm-list" }, all.map((x) => h("li", { class: "asm-row" }, h("span", { class: "asm-text" }, x.text, " ", takeOut(ctx, of, x)))));
  return h("section", { class: "asm", attrs: { "aria-label": "What AI added" } },
    more ? h("p", { class: "muted" }, `AI added ${count(more, "line", "lines")} of its own, marked ${listed ? "[added] " : ""}in the text. They stay unless you take them out.`) : null,
    listed && more ? list(mine) : null,
    open.length ? [h("h4", { class: "asm-title" }, "AI left this open. Answer it in the chat, or take it out."), list(open)] : null);
}
