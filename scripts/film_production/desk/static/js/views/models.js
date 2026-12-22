// barsheet: "Who answers", a section of the world page (#/p/<world>/models): the model that answers a conversation about each
// of the seven steps first. A choice is saved as it is made.

import { api } from "../api.js";
import { h, errorText, toast } from "../ui.js";
import { STEPS, STEP_LABELS } from "../nav.js";
import { MODELS, GEMINI, modelName } from "../models.js";
import { sec } from "./film.js";

export function whoAnswersSec(L) {
  const set = (L.data && L.data.models) || {};
  const found = !!(L.ctx.health && L.ctx.health.gemini && L.ctx.health.gemini.found);
  const problem = h("p", { class: "small red", attrs: { role: "alert" } });
  const row = (step) => {
    const now = set[step] || "";
    const pick = h("select", { class: "select", attrs: { "aria-label": `Who answers on ${STEP_LABELS[step]}` } },
      MODELS.map((m) => h("option", { value: m, disabled: m === GEMINI && !found && now !== GEMINI }, m === GEMINI ? `Gemini for Ask and Review${found ? "" : " (not on this PC)"}` : modelName(m))));
    pick.value = now;
    pick.addEventListener("change", async () => {
      const model = pick.value;
      problem.textContent = "";
      pick.disabled = true;
      try {
        await api.set(L.project, { op: "project.model", step, model });
        toast(`${STEP_LABELS[step]}: ${modelName(model)}.`, "ok");
        await L.ctx.refreshAll().catch(() => {});
      } catch (e) {
        problem.textContent = `${STEP_LABELS[step]} was not changed: ${errorText(e)}`;
        pick.value = now;
      }
      pick.disabled = false;
    });
    return h("label", { class: "wd-model" }, h("span", {}, STEP_LABELS[step]), pick);
  };
  return sec("Who answers", null, null,
    h("p", { class: "small muted wd-note" }, "The model a conversation about each step starts with. You can choose another in the conversation itself. Gemini takes Ask and Review; Revise and Do stay with Claude. A message Gemini answers sends the text of that part of the world to Google, on your Pro plan."),
    h("div", { class: "wd-models" }, STEPS.map(row)), problem);
}
