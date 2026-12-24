// barsheet: who made a property, shown beside it: Yours (kept as it is) or AI (a model may rework it). One press switches it.

import { h, button } from "./ui.js";
import { runOp } from "./form.js";

const SAID = {
  hand: ["Yours", "You set this, so no model changes it. Press to let the AI rework it."],
  ai: ["AI", "A model wrote this and may rework it. Press to keep it as it is."],
};

/** The switch of one property. item: its thread key; by: hand | ai, none for a blank one; after: called once it is saved. */
export function madeSwitch(project, item, key, by, after) {
  const said = SAID[by];
  if (!said) return null;
  const b = button(said[0], {
    kind: "ghost", small: true, title: said[1],
    onClick: async () => {
      b.disabled = true;
      const out = h("div", {});
      if (await runOp(project, { op: "made.set", item, keys: key, by: by === "hand" ? "ai" : "hand" }, { host: out })) await after();
      else { b.disabled = false; b.after(out); }
    },
  });
  b.classList.add("made", by);
  b.dataset.key = `made:${item}:${key}`;
  return b;
}
