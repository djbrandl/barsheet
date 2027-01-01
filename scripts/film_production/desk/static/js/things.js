// barsheet: what every thing can do, whatever it is: one more of it, a copy of it, and out it goes. One more stands at the end
// of its row in the scene view; the copy and the removal end its More. None of them asks first: the line over the bar says what
// was done, with its Undo. Nothing here starts a run.

import { fieldOf } from "./kinds.js";
import { act } from "./icons.js";
import { api } from "./api.js";
import { h, attempt, modal, field } from "./ui.js";
import { afterSave, carryNote, rehearseMessage, press, setBar } from "./bar.js";
import { control, formOf, chooseFirst } from "./thing.js";
import { openTextForm } from "./forms.js";
import { jobHref } from "./place.js";
import { stayer } from "./nav.js";
import { titleOf, inWords, say } from "./names.js";

const arr = (x) => (Array.isArray(x) ? x : []);

/** The copy opens; its own name says that it is one. open(id): its address. */
export const copyItem = (ctx, body, open, name = "") => [act("copy"), async () => {
  const res = await attempt(() => api.set(ctx.project, body));
  if (!res) return;
  const key = String((res.change && res.change.item) || "");
  await (open || !ctx.refreshAll ? ctx.refreshProject() : ctx.refreshAll());
  afterSave(ctx, { ...res, caused: [] }, `This is the copy: ${name || titleOf(key)}.`);
  if (!open) return;
  carryNote();
  ctx.navigate(open(key.slice(key.indexOf(":") + 1)));
}];

/** A take once more, with its clip of the blockout in use (v), and it opens. What is said of its prompt comes from the desk. -> whether it was made. */
export async function newTakeFrom(ctx, scene, id, v) {
  if (anew) return false; // cutting its clip takes a moment, and a second press would make a second take
  anew = true;
  const res = await attempt(() => api.set(ctx.project, { op: "job.anew", scene, id })).finally(() => { anew = false; });
  if (!res) return false;
  const key = String((res.change && res.change.item) || "");
  await ctx.refreshProject();
  afterSave(ctx, { ...res, caused: [] }, `This is the new take, with its clip of ${v}: ${titleOf(key)}.`);
  carryNote();
  ctx.navigate(jobHref(ctx, { id: key.slice(key.indexOf(":") + 1) }));
  return true;
}

let anew = false;

/** Locked, a thing keeps its words and its picture until it is unlocked: two rows that always stand there, the one that cannot act now saying why.
    body: the op without the state. none: why it cannot be locked yet. */
export const lockItems = (ctx, x, key, body, none = "") => {
  const locked = x.state === "locked";
  const go = async () => {
    const res = await attempt(() => api.set(ctx.project, { ...body, state: locked ? "draft" : "locked" }));
    if (!res) return;
    afterSave(ctx, res, `${locked ? "Unlocked" : "Locked"}: ${inWords(key)}.`);
    if (ctx.refreshAll) await ctx.refreshAll().catch(() => {});
  };
  return [[act("lock"), go, locked ? "It is locked already." : none], [act("unlock"), go, locked ? "" : "It is not locked."]];
};

/** word: what it is ("run"). to: where its page goes when it is gone. */
export const removeItem = (ctx, word, key, body, to, more = "") => [act("remove", `Remove This ${word.replace(/\b[a-z]/g, (c) => c.toUpperCase())}`), async () => {
  const name = inWords(key);
  const stayed = stayer();
  const res = await attempt(() => api.set(ctx.project, body));
  if (!res) return;
  afterSave(ctx, res, `Removed: ${name}.${more}`);
  if (to && stayed()) {
    carryNote();
    ctx.navigate(to);
  }
  if (ctx.refreshAll) await ctx.refreshAll().catch(() => {});
}];

/** Why a character, a place or a prop cannot be deleted now, "" when it can: x is its row on Assets. */
export function staysWhy(x) {
  if (x.state === "locked") return "It is locked. Unlock it first, under More.";
  const by = arr(x.named_by).map((k) => (k.startsWith("line ") ? inWords(`line:${k.slice(5)}`) : say(k)));
  if (!by.length) return "";
  return `Still named by ${by.slice(0, 3).join(", ")}${by.length > 3 ? ` and ${by.length - 3} more` : ""}. Change ${by.length === 1 ? "that" : "those"} first.`;
}

// ----------------------------------------------------------------------------- the form of one thing, and its bar
/** Presses on a page that work from the thing as it is saved. rows: [button, why it is off or "", what it says else]. -> (wait): they are off
    while `wait` says why, and else as they were. */
export const holdPresses = (rows) => (wait) => { for (const [b, why, says] of rows) { b.disabled = Boolean(why || wait); b.title = why || wait || says || ""; } };

const RECORDS = new Map(); // "<world>|<thing>" -> its record: what is changed and not saved is there again when the thing is opened again

/** The form a thing's properties are saved with, one for as long as the desk is open. key: the thing's own, by its id, so that a new name keeps it.
    touched(): something that no Update saves stands changed, and Cancel takes it back. */
export function recordOf(ctx, key, said) {
  const id = `${ctx.project}|${key}`;
  if (!RECORDS.has(id)) {
    const x = { id, F: formOf(ctx, { said }), touched: () => false, presses: [] };
    x.F.onChange(() => paintRecord(x));
    RECORDS.set(id, x);
  }
  return RECORDS.get(id);
}

/** Update and Cancel as they stand now: those last made, and those in the bar, which draws a newer set only once its open menu closes. */
export function paintRecord(x) {
  const { F } = x;
  const busy = F.busy();
  const none = !F.dirty();
  const wait = none || F.ready() ? "" : chooseFirst(F.clashes()); // all that is left to save waits for a choice at its field
  const inBar = [...document.getElementById("bar").querySelectorAll("[data-record]")].filter((b) => b.dataset.record === x.id);
  for (const b of new Set([...x.presses, ...inBar])) {
    const update = b.dataset.key === "bar:update";
    const idle = none && (update || !x.touched());
    b.disabled = busy || idle || Boolean(update && wait);
    b.title = busy ? "" : idle ? "Nothing is changed" : update ? wait : "";
  }
}

async function saveRecord(F) {
  if (await F.save()) return;
  const said = [...document.querySelectorAll(".props-v .hint.red")].find((el) => el.textContent);
  if (said) said.parentElement.scrollIntoView({ block: "center" });
}

/** The bar of a thing with a form: Update, Cancel, then the presses it always has, then Ask AI and More. name: the act of its Update. */
export function setRecordBar(x, name, { others, ...spec }) {
  x.presses = [press({ label: act(name), key: "update", onClick: () => saveRecord(x.F) }, true), press({ label: act("cancel"), key: "cancel", onClick: () => x.F.cancel() })];
  for (const b of x.presses) b.dataset.record = x.id;
  setBar({ ...spec, others: [...x.presses, ...others] });
  paintRecord(x);
}

/** Rows for props() whose controls are saved with a record. item: the thing by its id, under which its words are kept, so that a new name loses
    none of them. of: the kind whose fields they are. The first row, the name, is saved last: the others are sent under the name it has. */
export function recordRows(ctx, x, item, of, rows) {
  const made = (r) => {
    if (r.node) return { ...r, of };
    const { label, help = "" } = fieldOf(of, r.key);
    return { ...r, of, node: control(ctx, { ...r, item, label, placeholder: r.placeholder || help, form: x.F }) };
  };
  const [first, ...rest] = rows.filter(Boolean);
  const others = rest.map(made);
  return [made(first), ...others];
}

/** The name of a thing as a row of its form. An empty one is refused at the field, but where the desk has a name of its own for it (spare). */
export const nameRow = (value, body, spare = "") => ({ key: "name", kind: "text", value, body, placeholder: spare, parse: (v) => {
  if (!v && !spare) throw new Error("It needs a name.");
  if (v.length > 80) throw new Error("A name has at most 80 characters.");
  return v;
} });

/** What to say of money when runs or takes go. */
export const spentStays = (takes) => (arr(takes).some((t) => t.usd > 0) ? " What it cost stays counted." : "");

// ----------------------------------------------------------------------------- beats
/** scene: of the storyboard. after: the beat it follows, 0 for the first; nothing: the last. A scene with no list yet gets one. */
export function addBeat(ctx, scene, after = null) {
  const v = scene.rungs && scene.rungs.beats;
  const beats = arr(scene.beats);
  const area = h("textarea", { class: "textarea", rows: 3, attrs: { maxlength: "600" } });
  const begun = v && beats.length > 0; // else this one begins the list
  if (v && !begun) return void openTextForm(ctx, scene.id, "beats", { textUrl: v.file ? v.file.text_url : null }); // a list with no beat the desk can read: its text
  const last = begun ? beats[beats.length - 1].n : 0;
  const where = h("select", { class: "select" }, h("option", { value: "0" }, "First"), beats.map((b) => h("option", { value: String(b.n) }, `After ${b.n}. ${String(b.text || "").slice(0, 70)}`)));
  where.value = String(after === null ? last : after);
  const problem = h("div", { class: "hint red", attrs: { role: "alert" } });
  let busy = false;
  modal({ title: act("add_beat").words, body: [field(fieldOf("beat", "text").label, area, fieldOf("beat", "text").help), begun ? field("Where", where) : null, problem], actions: [{ label: act("add_beat"), kind: "primary", onClick: async (close) => {
    if (busy) return;
    if (!area.value.trim()) { problem.textContent = "Say what happens in it."; area.focus(); return; }
    busy = true;
    const res = await attempt(() => api.set(ctx.project, begun ? { op: "beat.add", scope: scene.id, kind: "beats", v: v.v, base: v.seen, after: Number(where.value), text: area.value.trim() } : { op: "beat.first", scope: scene.id, kind: "beats", text: area.value.trim() }));
    busy = false;
    if (!res) return;
    area.value = "";
    close();
    afterSave(ctx, res, `Beat ${Number(where.value) + 1} is added.`);
    if (ctx.refreshAll) await ctx.refreshAll().catch(() => {});
  } }, { label: act("cancel") }] });
  area.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); area.closest(".modal, dialog, [role=dialog]").querySelector(".btn.primary").click(); } });
  area.focus();
}

/** A beat changes places with the one before or after it; its shots stay with it. */
export async function moveBeat(ctx, scene, n, step) {
  const v = scene.rungs.beats;
  const res = await attempt(() => api.set(ctx.project, { op: "beat.move", scope: scene.id, kind: "beats", v: v.v, base: v.seen, n, step }));
  if (!res) return;
  afterSave(ctx, res, `Beat ${n} is beat ${step === "earlier" ? n - 1 : n + 1} now.`);
  if (ctx.refreshAll) await ctx.refreshAll().catch(() => {});
}

export async function removeBeat(ctx, scene, n) {
  const v = scene.rungs.beats;
  const res = await attempt(() => api.set(ctx.project, { op: "beat.remove", scope: scene.id, kind: "beats", v: v.v, base: v.seen, n }));
  if (!res) return;
  afterSave(ctx, res, `Beat ${n} is removed.`);
  if (ctx.refreshAll) await ctx.refreshAll().catch(() => {});
}

/** A run that costs money made here first, small and by H3: its rehearsal is made or brought up to it, Claude writes the prompt it lacks,
    and its page opens. Nothing is started. */
export async function rehearseRun(ctx, job) {
  const stayed = stayer();
  const res = await attempt(() => api.set(ctx.project, { op: "job.rehearse", scene: job.scene, id: job.id }));
  if (!res) return;
  const [all] = await Promise.all([api.takes(ctx.project, ctx.film).catch(() => null), ctx.refreshAll().catch(() => {})]);
  const made = arr(all && all.jobs).filter((j) => j.rehearses === job.id);
  const bare = made.filter((j) => !j.prompt || !j.prompt.v);
  if (!made.length) return;
  if (res.change && res.change.n) {
    afterSave(ctx, { ...res, caused: [] }, `${titleOf(`job:${(bare[0] || made[0]).id}`)} films what ${inWords(`job:${job.id}`)} films, small and free.`, { after: () => ctx.navigate(jobHref(ctx, job)) });
    carryNote();
  }
  if (bare.length) ctx.discuss("project", "The world's conversation", { mode: "do", send: true, text: bare.map((j) => rehearseMessage(j.id, job.id, true)).join("\n\n") });
  if (stayed()) ctx.navigate(jobHref(ctx, bare[0] || made[0]));
}
