// barsheet: "Who writes each step", a section of the world page (#/p/<world>/models): the model that answers a conversation about each
// of the seven steps first. A choice is saved as it is made.

import { api } from "../api.js";
import { h, errorText, toast } from "../ui.js";
import { STEPS, STEP_LABELS } from "../nav.js";
import { MODELS, GEMINI, ALLOWANCE, UNPROVEN, modelName } from "../models.js";
import { foldSec } from "./film.js";

export function whoAnswersSec(L) {
  const set = (L.data && L.data.models) || {};
  const gemini = (L.ctx.health && L.ctx.health.gemini) || {};
  const found = !!gemini.found;
  const problem = h("p", { class: "small red", attrs: { role: "alert" } });
  const row = (step) => {
    const now = set[step] || "";
    const pick = h("select", { class: "select", attrs: { "aria-label": `Who answers on ${STEP_LABELS[step]}` } },
      MODELS.map((m) => h("option", { value: m, disabled: m === GEMINI && !found && now !== GEMINI }, m === GEMINI ? `Gemini for Ask and Check${found ? "" : " (not on this PC)"}` : modelName(m))));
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
  const others = STEPS.filter((x) => set[x]).length;
  return foldSec(L, "Who writes each step", others ? `${others} of ${STEPS.length} steps chosen` : `${modelName("")} on every step`, null,
    h("p", { class: "small muted wd-note" }, "The model a conversation about each step starts with. A model you choose in a conversation holds for this world in this browser, over these. Gemini takes Ask and Check; Revise and Do stay with Claude."),
    h("p", { class: "small muted wd-note" }, `Each message Gemini answers sends to Google, as text: the house rules and the pipeline's rules, the ledger's facts (every scene of the film, every cast member and place, the locks, the open flags), the backgrounds you wrote, the film's idea and script (every film's when none is open), the scene's beats, plan, prompts and spoken lines, the song brief, the newest review, and the conversation's last turns. The conversation lists them by name before you send. ${ALLOWANCE}`),
    found && !gemini.proven ? h("p", { class: "small amber wd-note" }, UNPROVEN) : null,
    h("div", { class: "wd-models" }, STEPS.map(row)), problem);
}
