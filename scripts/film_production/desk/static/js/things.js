// barsheet: what every thing can do, whatever it is: one more of it, a copy of it, and out it goes. One more stands at the end
// of its row in the scene view; the copy and the removal end its More. None of them asks first: the line over the bar says what
// was done, with its Undo. Nothing here starts a run.

import { api } from "./api.js";
import { h, attempt, modal, toast, button, field } from "./ui.js";
import { afterSave, note, carryNote } from "./bar.js";
import { openTextForm } from "./forms.js";
import { stepHref } from "./nav.js";
import { titleOf, inWords } from "./names.js";

const arr = (x) => (Array.isArray(x) ? x : []);

/** The copy opens; its own name says that it is one. open(id): its address. */
export const copyItem = (ctx, body, open) => ["Make a copy", async () => {
  const res = await attempt(() => api.set(ctx.project, body));
  if (!res) return;
  const key = String((res.change && res.change.item) || "");
  await ctx.refreshProject();
  afterSave(ctx, { ...res, caused: [] }, `This is the copy: ${titleOf(key)}.`);
  carryNote();
  ctx.navigate(open(key.slice(key.indexOf(":") + 1)));
}];

/** word: what it is ("run"). to: where its page goes when it is gone. */
export const removeItem = (ctx, word, key, body, to, more = "") => [`Remove this ${word}`, async () => {
  const name = inWords(key);
  const res = await attempt(() => api.set(ctx.project, body));
  if (!res) return;
  afterSave(ctx, res, `Removed: ${name}.${more}`);
  if (to) {
    carryNote();
    ctx.navigate(to);
  }
  if (ctx.refreshAll) await ctx.refreshAll().catch(() => {});
}];

/** What to say of money when runs or takes go. */
export const spentStays = (takes) => (arr(takes).some((t) => t.usd > 0) ? " What it cost stays counted." : "");

// ----------------------------------------------------------------------------- beats
/** scene: of the storyboard. after: the beat it follows, 0 for the first; nothing: the last. A scene with no list yet gets one. */
export function addBeat(ctx, scene, after = null) {
  const v = scene.rungs && scene.rungs.beats;
  const beats = arr(scene.beats);
  if (!v || !beats.length) return void openTextForm(ctx, scene.id, "beats", { start: (scene.starts || {}).beats, textUrl: v && v.file ? v.file.text_url : null });
  const area = h("textarea", { class: "textarea", rows: 3, attrs: { maxlength: "600" } });
  const last = beats[beats.length - 1].n;
  const where = h("select", { class: "select" }, h("option", { value: "0" }, "First"), beats.map((b) => h("option", { value: String(b.n) }, `After ${b.n}. ${String(b.text || "").slice(0, 70)}`)));
  where.value = String(after === null ? last : after);
  const problem = h("div", { class: "hint red", attrs: { role: "alert" } });
  let busy = false;
  modal({ title: "Add a beat", body: [field("What the audience learns", area), field("Where", where), problem], actions: [{ label: "Add the beat", kind: "primary", onClick: async (close) => {
    if (busy) return;
    if (!area.value.trim()) { problem.textContent = "Say what happens in it."; area.focus(); return; }
    busy = true;
    const res = await attempt(() => api.set(ctx.project, { op: "beat.add", scope: scene.id, kind: "beats", v: v.v, base: v.seen, after: Number(where.value), text: area.value.trim() }));
    busy = false;
    if (!res) return;
    area.value = "";
    close();
    afterSave(ctx, res, `Beat ${Number(where.value) + 1} is added.`);
    if (ctx.refreshAll) await ctx.refreshAll().catch(() => {});
  } }] });
  area.focus();
}

export async function removeBeat(ctx, scene, n) {
  const v = scene.rungs.beats;
  const res = await attempt(() => api.set(ctx.project, { op: "beat.remove", scope: scene.id, kind: "beats", v: v.v, base: v.seen, n }));
  if (!res) return;
  afterSave(ctx, res, `Beat ${n} is removed.`);
  if (ctx.refreshAll) await ctx.refreshAll().catch(() => {});
}

// ----------------------------------------------------------------------------- one more take
/** Opens the run the take is made by, at its Start; several runs: which one. Nothing starts. chosen: the run that is open. */
export function newTake(ctx, jobs, chosen) {
  const open = (j) => {
    note(j.target === "own" ? "A new take of this run is a video of yours: choose it at the bottom right." : "Set up the new take here: it sends the prompt and the pictures you see now. Start it at the bottom right when they are right. Nothing has started.");
    carryNote();
    ctx.navigate(stepHref(ctx.project, ctx.film, "shots", j.id));
  };
  const live = jobs.filter((j) => j.on_ladder);
  const one = jobs.find((j) => j.id === chosen) || (live.length === 1 ? live[0] : null);
  if (one) return void open(one);
  if (!live.length) return void toast("Add a run first: a take is made by a run.", "info");
  const m = modal({ title: "A new take of which run?", body: h("div", { class: "row wrap" }, live.map((j) => button(titleOf(`job:${j.id}`), { onClick: () => { m.close(); open(j); } }))) });
}
