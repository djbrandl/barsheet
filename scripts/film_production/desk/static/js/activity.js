// The history of one item: who changed what and when, newest first, and Undo: of any change in the list, of the last
// one from a menu, and of a removal from Backup. The desk writes nothing here itself: an undo is the field op
// change.revert, a new change in the same list.

import { api } from "./api.js";
import { h, add, clear, fmt, button, modal, spinner, emptyState, errorText, toast } from "./ui.js";
import { refusalView } from "./form.js";
import { textRows } from "./compare.js";

const WHO = { director: "You", claude: "Claude", gemini: "Gemini" };
/** A value in words; a time the ledger holds (UTC) in the desk's own way. */
const val = (v) => (v === "" || v === null || v === undefined ? "(empty)" : String(v).replace(/\b\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ/g, (t) => fmt.datetime(t)));

/** Fields as before (struck) and after, the way a change reads in a conversation. */
function fieldList(fields) {
  return h("ul", { class: "rev-cl-fields" }, fields.map((f) => h("li", {},
    h("span", { class: "rev-cl-field" }, f.field),
    h("span", { class: "rev-cl-diff" },
      h("del", { class: "rev-cl-before" }, val(f.before)),
      h("span", { class: "rev-cl-arrow", attrs: { "aria-label": "becomes" } }, "→"),
      h("span", { class: "rev-cl-after" }, val(f.after))))));
}

const refusal = (rows) => h("div", { class: "fm-refusal", attrs: { role: "alert" } },
  h("div", { class: "hint red" }, rows[0]),
  rows.slice(1).map((x) => h("div", { class: "small muted" }, x)));

/** What an undo brings back (a preview from the server) and the press that does it. `onDone` after it is done,
    `onFail` with the refusal's element; `cancel` closes; `removed`: it is a removed thing, which is put back. */
function undoPreview(ctx, p, { onDone, onFail, cancel, removed = false }) {
  const go = button(removed ? "Put it back" : "Undo it", { kind: "primary small", onClick: async () => {
    go.disabled = true;
    try {
      await api.set(ctx.project, { op: "change.revert", n: p.n, seen: p.seen });
    } catch (e) {
      onFail(refusalView(e));
      return;
    }
    toast(removed ? "Put back" : "Undone", "ok");
    onDone();
    if (ctx.refreshAll) ctx.refreshAll().catch(() => {});
  } });
  const texts = p.texts.filter((t) => t.rows.some((r) => r.is !== "same"));
  const el = h("div", { class: "act-preview" },
    h("div", { class: "small muted" }, "This goes back, as a new change:"),
    p.fields.length ? fieldList(p.fields) : texts.length ? null : h("div", { class: "small faint" }, "Nothing differs any more."),
    texts.map((t) => h("div", {}, h("p", { class: "small muted" }, "The words now, and as they were:"), textRows(t.rows))),
    p.notices.map((x) => h("div", { class: "small amber" }, x)),
    h("div", { class: "row" }, go, button("Cancel", { kind: "ghost small", onClick: cancel })));
  return { el, focus: () => go.focus() };
}

/** The More entry that undoes the last change of one item (its thread key). */
export const undoItem = (ctx, key, label) => ["Undo the last change", () => openUndo(ctx, { item: key, label })];

/** Undo one change in a dialog that first shows what goes back: change `n` (a removal, from Backup), or the last of `item`. When the last one stays
    on record (a spend, a run), it is the newest one that can be undone, and the one passed over is named. */
export async function openUndo(ctx, { n = "last", item, label }) {
  const body = h("div", { class: "act-list" }, spinner());
  let closed = false;
  const m = modal({ title: n === "last" ? `Undo the last change: ${label}` : `Put back: ${label}`, wide: true, body, onClose: () => { closed = true; } });
  let p;
  try {
    p = await api.revertPreview(ctx.project, n, item);
  } catch (e) {
    if (!closed) add(clear(body), refusalView(e));
    return;
  }
  if (closed) return;
  if (p.n === null) return void add(clear(body), emptyState("There is no change to undo here."));
  const list = button("Open Activity", { small: true, onClick: () => { m.close(); openActivity(ctx, item, label); } });
  const place = h("div", {});
  add(clear(body),
    p.passed ? h("p", { class: "small muted" }, `Passed over, change ${p.passed.n} (${p.passed.events.join("; ")}): ${p.passed.why}`) : null,
    p.at ? h("div", { class: "row wrap" }, h("strong", {}, WHO[p.by] || "Not recorded"), h("span", { class: "small muted" }, fmt.datetime(p.at))) : null,
    (p.events || []).map((e) => h("div", { class: "act-said" }, e)),
    place);
  if (p.refused) {
    add(place, refusal(p.refused), h("p", { class: "small muted" }, "The changes before it are in Activity."), h("div", { class: "row" }, list));
    return;
  }
  const view = undoPreview(ctx, p, { removed: n !== "last", onDone: () => m.close(), cancel: () => m.close(), onFail: (el) => { if (!closed) add(clear(place), el); } });
  add(place, view.el);
  view.focus();
}

/** The news of a save or a run with its Undo. `n`: the change's number, from the answer to the save: one press undoes it,
 * and a refusal says why. Without it, `item` (its thread key) and `label`: what goes back is shown first. */
export function toastUndo(ctx, words, { n, item, label, after } = {}) {
  if (!n) return void toast(item ? [words, " ", button("Undo", { small: true, onClick: () => openUndo(ctx, { item, label }) })] : words, "ok", item ? 15000 : undefined);
  const undo = button("Undo", { small: true, onClick: async () => {
    undo.disabled = true;
    try {
      const p = await api.revertPreview(ctx.project, n);
      if (p.refused) return void toast(p.refused[0], "error");
      await api.set(ctx.project, { op: "change.revert", n: p.n, seen: p.seen });
      toast("Undone", "ok");
    } catch (e) {
      toast(errorText(e), "error");
    } finally {
      const el = undo.closest(".toast");
      if (el) el.remove();
    }
    if (after) after(); // a form that is still open reads itself again
    if (ctx.refreshAll) ctx.refreshAll().catch(() => {});
  } });
  toast([words, " ", undo], "ok", 15000);
}

/** The Activity button of one item (its thread key); it stands beside the item's Discuss. */
export function activityButton(ctx, key, label, { kind = "small ghost" } = {}) {
  return button("Activity", { kind, title: `Who changed ${label}, and when`, onClick: () => openActivity(ctx, key, label) });
}

/** The same, as a row of the item's More. */
export const activityItem = (ctx, key, label) => ["What happened to it", () => openActivity(ctx, key, label)];

function openActivity(ctx, key, label) {
  const project = ctx.project;
  const list = h("div", { class: "act-list" });
  let closed = false;
  let shown = 0; // a slower answer than the last one asked for is dropped
  modal({ title: `Activity: ${label}`, wide: true, body: list, onClose: () => { closed = true; } });

  async function load(before) {
    const mine = ++shown;
    const more = before ? list.querySelector(".act-more") : null;
    if (!before) add(clear(list), spinner());
    let out;
    try {
      out = await api.activity(project, key, before);
    } catch (e) {
      if (!closed && mine === shown) add(clear(list), h("div", { class: "hint red", attrs: { role: "alert" } }, errorText(e)));
      return;
    }
    if (closed || mine !== shown) return;
    if (more) more.remove();
    else clear(list);
    if (!before && !out.changes.length) {
      add(list, emptyState("No change of this has been recorded. Not in this list: changes made before the desk kept a history (the world's Activity shows those), and text a turn edited in place in its file."));
      return;
    }
    add(list, out.changes.map(row));
    const old = out.changes.filter((c) => c.n === null).length;
    if (!out.next && out.older > old) add(list, h("div", { class: "small faint" }, `${out.older - old} more from before changes were kept.`));
    if (out.next) add(list, h("div", { class: "act-more" }, button("Show earlier changes", { small: true, onClick: () => load(out.next) })));
  }

  function row(c) {
    const place = h("div", { class: "act-revert" });
    const known = c.n !== null;
    const offer = () => add(clear(place), button("Undo", { small: true, title: "See what goes back first", onClick: () => preview(c, place, offer) }));
    if (known && !c.reverted_by && !c.stays) offer();
    else if (known && c.stays) add(place, h("span", { class: "small faint" }, c.stays));
    return h("div", { class: "act-row", dataset: { n: known ? String(c.n) : "" } },
      h("div", { class: "row wrap" },
        h("strong", {}, WHO[c.by] || "Not recorded"),
        h("span", { class: "small muted" }, fmt.datetime(c.at)),
        known ? h("span", { class: "small faint" }, `change ${c.n}`) : null, // a refusal names what is in the way by it
        c.reverted_by ? h("span", { class: "pill none" }, "undone") : null),
      c.events.map((e) => h("div", { class: "act-said" }, e)),
      c.fields.length ? fieldList(c.fields) : null,
      c.elsewhere ? h("div", { class: "small faint" }, `The same change also touched ${c.elsewhere} ${c.elsewhere === 1 ? "thing" : "things"} outside this.`) : null,
      place);
  }

  async function preview(c, place, back) {
    add(clear(place), spinner());
    let p;
    try {
      p = await api.revertPreview(project, c.n);
    } catch (e) {
      if (!closed) add(clear(place), refusalView(e));
      return;
    }
    if (closed) return;
    if (p.refused) {
      add(clear(place), refusal(p.refused));
      return;
    }
    const view = undoPreview(ctx, p, { onDone: () => { if (!closed) load(); }, cancel: back, onFail: (el) => { if (!closed) add(clear(place), el); } });
    add(clear(place), view.el);
    view.focus();
  }

  load();
}
