// barsheet: the Script step (#/p/<world>/f/<film>/script). The film's script (its `script` slot: versions, text,
// going back, a new version, Discuss), then the spoken lines of each of the film's scenes, in scene order.

import { h, add, clear, emptyState } from "../ui.js";
import { titled } from "../icons.js";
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
        parts = scenes.map((s) => ({ sid: s.id, part: linesPart(L.ctx, `Spoken lines of ${s.name || s.id}`) }));
        clear(el);
        add(el, parts.length ? parts.map((p) => p.part.el)
          : [h("h2", { class: "st-title" }, titled("Spoken lines")), emptyState("This film has no scenes yet: lines belong to a scene. Add scenes on the Storyboard step.")]);
      }
      for (const p of parts) p.part.load(p.sid);
    },
  };
}

export default textPage(["script"], "the script of the film and its spoken lines", spokenLines);
