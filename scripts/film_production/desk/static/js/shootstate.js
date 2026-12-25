// barsheet: what the Shoot page (views/shoot.js) shows, shared by its two halves: the run (views/run.js) and the take
// (views/take.js). One world's read, one selection and one bar stand behind both.

import { stepHref } from "./nav.js";
import { errorText, toast } from "./ui.js";

const arr = (x) => (Array.isArray(x) ? x : []);

/** The state of the page on screen; null while it is not. */
export let S = null;
export function hold(state) { S = state; }

export const hrefOf = (step, item) => stepHref(S.project, S.film, step, item);
export const modelJob = (job) => arr(S.model && S.model.scenes).flatMap((x) => arr(x.jobs)).find((x) => x.id === job.id) || null;
export const entryOf = (id) => arr(S.model && S.model.library).find((x) => x.id === id) || null;

/** The page and its bar drawn again from what is held; the bar alone. */
export const redrawPage = () => { if (S) S.render(); };
export const paintBar = () => { if (S) S.paintBar(); };

/** After a write: the shell around the page is drawn again, then the runs and takes are read and patched in. */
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
