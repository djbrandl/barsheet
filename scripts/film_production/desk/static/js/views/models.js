// barsheet: "Who writes each step", a section of the world page (#/p/<world>/models): the model that answers a conversation about each
// of the steps first. A choice is saved as it is made.

import { api } from "../api.js";
import { h, errorText, toast } from "../ui.js";
import { STEPS, STEP_LABELS } from "../nav.js";
import { modelName } from "../models.js";
import { modelPick } from "../whopick.js";
import { asItStands } from "../assistants.js";
import { foldSec } from "./film.js";

export function whoAnswersSec(L) {
  const set = (L.data && L.data.models) || {};
  const problem = h("p", { class: "small red", attrs: { role: "alert" } });
  const row = (step) => {
    const now = set[step] || "";
    const pick = modelPick(`Who answers on ${STEP_LABELS[step]}`, () => ({ now, model: now, extra: [["", "Default", modelName("")]], done: async (model) => {
      problem.textContent = "";
      pick.el.disabled = true;
      try {
        await api.set(L.project, { op: "project.model", step, model });
        toast(`${STEP_LABELS[step]}: ${modelName(model)}.`, "ok");
        await L.ctx.refreshAll().catch(() => {});
      } catch (e) {
        problem.textContent = `${STEP_LABELS[step]} was not changed: ${errorText(e)}`;
      }
      pick.el.disabled = false;
    } }));
    pick.say(`${modelName(now)}${asItStands(now)}`);
    return h("div", { class: "wd-model" }, h("span", {}, STEP_LABELS[step]), pick.el);
  };
  const others = STEPS.filter((x) => set[x]).length;
  return foldSec(L, "Who writes each step", others ? `${others} of ${STEPS.length} steps chosen` : `${modelName("")} on every step`, null,
    h("p", { class: "small muted wd-note" }, `The model a conversation about each step starts with. A model you choose in a conversation holds for this world in this browser, over these. Where one is not set up here, the one that answers on this PC takes it. `, h("a", { href: "#/health" }, "Set up another")),
    h("div", { class: "wd-models" }, STEPS.map(row)), problem);
}
