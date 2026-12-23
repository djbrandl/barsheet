// What Claude put into a draft that the director did not ask for: the lines it marked [added] and the questions it left
// open. They are in the text already, and stay when nothing is pressed; one press takes a line out, with Undo. It stands
// on the Idea, the Script and a scene's beats, above the version in use.

import { h, button } from "./ui.js";
import { runOp } from "./form.js";
import { toastUndo } from "./activity.js";

const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;

/**
 * The strip, or null when the draft holds nothing of the kind. `items`: [{line, is, text, under}] of version `v`, whose
 * words are named by `seen`: text is all that goes, under how many lines stand under it and stay. `onDone` after a press.
 */
export function assumedCard(ctx, { scope, kind, v, seen, items, what, onDone }) {
  if (!Array.isArray(items) || !items.length) return null;
  const out = h("div", { class: "fm-out" });
  let busy = false;
  const row = (x) => h("li", { class: "asm-row" },
    h("span", { class: "asm-text" }, x.text, x.under ? h("span", { class: "small faint" }, ` (the ${count(x.under, "line", "lines")} under it stay)`) : null),
    button("Take it out", { small: true, onClick: async () => {
      if (busy) return; // the text changes under the other lines: one at a time
      busy = true;
      const res = await runOp(ctx.project, { op: "text.settle", scope, kind, v, base: seen, accept: [], strike: [x.line] }, { host: out });
      busy = false;
      if (!res) return;
      toastUndo(ctx, `Taken out of ${what}.`, { n: res.change && res.change.n, after: onDone });
      await onDone();
    } }));
  const group = (is, title) => {
    const list = items.filter((x) => x.is === is);
    return list.length ? [h("h4", { class: "asm-title" }, title), h("ul", { class: "asm-list" }, list.map(row))] : null;
  };
  return h("section", { class: "asm", attrs: { "aria-label": "What Claude added" } },
    group("added", "Claude added this. It stays unless you take it out."),
    group("question", "Claude left this open. Answer it in the chat, or take it out."),
    out);
}
