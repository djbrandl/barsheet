// barsheet: a take, the left half of Shoot (shoot.js): one form of all it is made of (its name, its shots, its model with that
// model's settings, its length, its prompt, its budget), saved by Update Take and taken back by Cancel; what is attached to it,
// put on and taken off at once; and on the right what became of the last press: a video being made, one refused, one paid for
// and not here yet. genBar says whether Generate Video can be pressed, why not, and what it does.

import { api } from "../api.js";
import { toast, attempt } from "../ui.js";
import { act, byAi } from "../icons.js";
import { S, afterWrite, FORMS } from "../shootstate.js";
import { afterSave, briefMessage, fillMessage, rehearseMessage } from "../bar.js";
import { onTips } from "../tips.js";
import { ai } from "../models.js";
import { paintTips } from "../takeform.js";
import { clearTake } from "../takerun.js";

export const RESOLUTIONS = ["480p", "720p", "1080p"];
export const PRICE_DEBOUNCE_MS = 400;

export const typedKey = (job) => `${S.project}\n${job.id}\n${job.target}`;
export const AWAITED = new Map(); // "<project>\n<job>" -> the version Claude was asked to rewrite: the next one is shown with what it changed

export const enc = encodeURIComponent;
export const arr = (x) => (Array.isArray(x) ? x : []);

/** What the job itself has against a video of it: the same failure twice, each locked lock its prompt lacks, each real design with no source picture. */
export const against = (job) => [...(job.same_failure || []), ...(job.lock_notices || []), ...(job.real_notices || [])];

/** The prompt of a take is being rewritten by Claude: when the new version is there, the take shows what it changed. */
export function awaitRewrite(project, job) {
  AWAITED.set(`${project}\n${job.id}`, job.prompt ? job.prompt.v : "");
}

/** Build Prompt: the assistant writes this model's prompt from the take's brief (its scene, beats, shots, pictures, spoken words).
    Why it cannot now is said; nothing is asked of an assistant over words that are not saved. */
export function buildPressed(job) {
  const P = S.pane;
  const why = job.target === "own" ? "Your own video has no prompt: choose a model first."
    : job.archived ? `Archived. ${act("unarchive_take").words}, under More, brings it back.`
    : S.ctx.writesPrompt(job) ? `${ai()} is writing its prompt already.`
    : P && P.F && P.F.dirty() ? `${act("update_take").words} first, or ${act("cancel").words}: the prompt is built for the model that is saved.` : "";
  if (why) return void toast(why, "error");
  rewrite(job);
}

function rewrite(job) {
  awaitRewrite(S.project, job);
  S.ctx.discuss("project", "The world's conversation", { mode: "do", send: true, text: job.rehearses ? rehearseMessage(job.id, job.rehearses, !(job.prompt && job.prompt.v)) : (job.prompt && job.prompt.v ? briefMessage : fillMessage)(job.id, job.target) });
}

/** The press that ties a take to its brief: {label, first, onClick}, when it does not send some of its shots' pictures, or its
    prompt leaves out a picture, a shot or spoken words; null when nothing is missing. `mend`: the prompt breaks its model's guide. */
export function mendOf(job, mend = false) {
  const { unsent = [], unnamed = [], unsaid = [] } = job.pictures || {};
  const has = !!(job.prompt && job.prompt.v);
  if (!has || (!unsent.length && !unnamed.length && !unsaid.length && !mend)) {
    if (has || !unsent.length) return null;
  }
  return {
    label: unsent.length ? (has ? byAi : (x) => x)(act("attach", "Attach What Is Missing")) : act("write_ai", unnamed.length ? `Have ${ai()} Name the Pictures` : `Have ${ai()} Fix the Prompt`),
    onClick: async (e) => {
      const b = e.currentTarget;
      b.disabled = true;
      if (unsent.length) {
        const res = await attempt(() => api.set(S.project, { op: "job.ref.fill", scene: job.scene, id: job.id }));
        if (!res) { b.disabled = false; return; }
        afterSave(S.ctx, res, "Attached. It sends everything its shots have now.");
      }
      if (has) rewrite(job);
      if (S) await afterWrite(S.project);
    },
  };
}

export const runState = () => ({
  openFolds: new Set(), // the folds of the page left open
  queueRows: null, // the run queue, once read
  jobKey: null,
  pane: null,
  priceTimer: 0,
  priceSeq: 0,
  tk: null, // the paid generation of the job on screen; dropped with the job, quote included
  runStatus: null, // the last answer of api.run, shared by every job of this project
  runError: null,
  runSeq: 0,
  runTimer: 0,
  sawRunning: new Set(), // run ids seen going on this page: only those report their new take when they finish
  finished: new Set(),
  dismissed: new Set(),
  startedTake: null,
  resuming: null,
  clearing: false,
  typedIds: {}, // what the director typed as a request's id, by "job/take"
});

/** The page is on: suggestions for the prompt on screen are shown as they come. */
export function openRunPart() {
  const mine = S;
  mine.deaf = onTips((project, job) => { if (S === mine && project === mine.project && mine.jobKey === job) paintTips(); });
}

/** Another take, or none, is shown; `gone`: the page is left. */
export function closeRunPart(gone = false) {
  clearTimeout(S.priceTimer);
  clearTake();
  if (S.pane) {
    if (S.pane.local) S.pane.local.stop();
    const { F, formKey: key } = S.pane;
    const x = FORMS.get(key);
    if (x) x.left = F.dirty();
    if (S.pane.unjoin) S.pane.unjoin();
    if (x && !x.left && !F.drafts.size && !F.busy()) FORMS.delete(key);
  }
  S.jobKey = null;
  S.pane = null;
  if (!gone) return;
  S.deaf();
  clearTimeout(S.runTimer);
}

/**
 * The server's answer to "can this job run, and how" (runs engine, run_view): {kind: paid|local|null, route, why_not}.
 * A why_not means it cannot run, whatever the kind.
 */
export function runOf(job) {
  return job.run || { kind: null, route: null, why_not: null };
}
