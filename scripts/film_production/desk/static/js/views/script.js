// barsheet: the Script step (#/p/<world>/f/<film>/script). The film's script (idea.js holds the page), and beside it the
// spoken lines of each of the film's scenes, in scene order.

import { h, add, clear } from "../ui.js";
import { titleOf } from "../names.js";
import { textPage } from "./idea.js";
import { linesPart } from "./lines.js";

/** The spoken lines of the film's scenes: one part per scene, rebuilt when the film's scenes change. */
function spokenLines(L) {
  const el = h("div", { class: "st-lines" });
  let sig = "";
  let parts = [];
  return {
    el,
    load() {
      const scenes = Array.isArray(L.ctx.data && L.ctx.data.scenes) ? L.ctx.data.scenes : [];
      const now = JSON.stringify(scenes.map((s) => [s.id, s.name]));
      if (now !== sig) {
        sig = now;
        parts = scenes.map((s) => ({ sid: s.id, part: linesPart(L.ctx, titleOf(`scene:${s.id}`)) }));
        clear(el);
        add(el, h("h2", {}, "What is said"), h("p", { class: "muted" }, "Choose a line to change it. Its sound is attached there, or dropped on the line. The takes that film the line send it, and it plays on the cut at its place unless the take already says it. A line of the narrator is a voice-over: nobody in the picture speaks it, no take sends it, and the cut plays it."), parts.length ? parts.map((p) => p.part.el) : h("p", { class: "muted" }, "Lines belong to a scene, and this film has none yet."));
      }
      for (const p of parts) p.part.load(p.sid);
    },
    fields: () => parts.flatMap((p) => p.part.fields()),
  };
}

export default textPage(["script"], spokenLines);
