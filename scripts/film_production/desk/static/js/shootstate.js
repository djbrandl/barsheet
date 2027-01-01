// barsheet: what the Shoot page (views/shoot.js) shows, shared by its two halves: the take (views/run.js) and the
// version of it that is shown (views/take.js). One world's read, one selection and one bar stand behind both.

import { stepHref } from "./nav.js";
import { errorText, toast } from "./ui.js";
import { act } from "./icons.js";

const arr = (x) => (Array.isArray(x) ? x : []);

/** The state of the page on screen; null while it is not. */
export let S = null;
export function hold(state) { S = state; }

export const hrefOf = (step, item) => stepHref(S.project, S.film, step, item);
export const modelJob = (job) => arr(S.model && S.model.scenes).flatMap((x) => arr(x.jobs)).find((x) => x.id === job.id) || null;
export const entryOf = (id) => arr(S.model && S.model.library).find((x) => x.id === id) || null;

/** The form of each take worked on here, by project and take: {F, left}. What is changed and not saved is there again after another
    page; left: something was, when its page was left. */
export const FORMS = new Map();
export const formKey = (project, id) => `${project}\n${id}`;
export const saveFirst = () => `${act("update_take").words} first, or ${act("cancel").words}.`;
/** Why no video of a take can be started, from wherever it is pressed, while its form holds what is not saved; "" when it can. */
export function unsavedIn(project, id) {
  const x = FORMS.get(formKey(project, id));
  return x && (x.left || x.F.busy() || x.F.dirty()) ? saveFirst() : "";
}

/** A field of a take's form, gone to from wherever it is named: now when the take is on screen, else once its page is (showWanted). */
let wanted = null;
export function goToField(project, job, key) {
  wanted = { project, id: job.id, key };
  if (!showWanted(true)) location.hash = stepHref(project, job.film, "shoot", job.id);
}
export function showWanted(keep = false) {
  const w = wanted;
  const here = w && S && S.project === w.project && S.jobKey === w.id;
  const el = here && [...document.querySelectorAll("[data-key]")].find((x) => x.dataset.key === `f:job:${w.id}:${w.key}`);
  if (el || !keep) wanted = null; // the page that was opened has it, or nothing does
  if (!el) return false;
  el.scrollIntoView({ block: "center" });
  el.focus({ preventScroll: true });
  return true;
}

/** The page and its bar drawn again from what is held; the bar alone. */
export const redrawPage = () => { if (S) S.render(); };
export const paintBar = () => { if (S) S.paintBar(); };

/** After a write: the shell around the page is drawn again, then the takes and their versions are read and patched in. */
export async function afterWrite(project) {
  const mine = S;
  if (!mine || mine.project !== project) return;
  try {
    mine.ctx.data = (await mine.ctx.refreshProject()) || mine.ctx.data;
  } catch (e) {
    toast(errorText(e), "error");
  }
  if (S !== mine) return;
  try {
    await mine.refetch();
  } catch (e) {
    toast(errorText(e), "error");
  }
}
