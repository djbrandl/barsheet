// The history of one item: who changed what and when, newest first, and Revert. The desk writes nothing here itself:
// a revert is the field op change.revert, a new change in the same list.

import { api } from "./api.js";
import { h, add, clear, fmt, button, modal, spinner, emptyState, errorText, toast } from "./ui.js";
import { refusalView } from "./form.js";

const WHO = { director: "You", claude: "Claude" };
const val = (v) => (v === "" || v === null || v === undefined ? "(empty)" : String(v));

/** Fields as before (struck) and after, the way a change reads in a conversation. */
function fieldList(fields) {
  return h("ul", { class: "rev-cl-fields" }, fields.map((f) => h("li", {},
    h("span", { class: "rev-cl-field" }, f.field),
    h("span", { class: "rev-cl-diff" },
      h("del", { class: "rev-cl-before" }, val(f.before)),
      h("span", { class: "rev-cl-arrow", attrs: { "aria-label": "becomes" } }, "→"),
      h("span", { class: "rev-cl-after" }, val(f.after))))));
}

/** The news of a save with its Undo, one press: `n` is the change's number, from the answer to the save. A refusal says why. */
export function toastUndo(ctx, words, n) {
  if (!n) return void toast(words, "ok");
  const undo = button("Undo", { small: true, onClick: async () => {
    undo.disabled = true;
    try {
      const p = await api.revertPreview(ctx.project, n);
      if (p.refused) return void toast(p.refused[0], "error");
      await api.set(ctx.project, { op: "change.revert", n: p.n, seen: p.seen });
      toast("Put back", "ok");
    } catch (e) {
      toast(errorText(e), "error");
    } finally {
      const el = undo.closest(".toast");
      if (el) el.remove();
    }
    if (ctx.refreshAll) ctx.refreshAll().catch(() => {});
  } });
  toast([words, " ", undo], "ok", 15000);
}

/** The Activity button of one item (its thread key); it stands beside the item's Discuss. */
export function activityButton(ctx, key, label, { kind = "small ghost" } = {}) {
  return button("Activity", { kind, title: `Who changed ${label}, and when`, onClick: () => openActivity(ctx, key, label) });
}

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
    const offer = () => add(clear(place), button("Revert", { small: true, title: "See what goes back first", onClick: () => preview(c, place, offer) }));
    if (known && !c.reverted_by && !c.stays) offer();
    else if (known && c.stays) add(place, h("span", { class: "small faint" }, c.stays));
    return h("div", { class: "act-row", dataset: { n: known ? String(c.n) : "" } },
      h("div", { class: "row wrap" },
        h("strong", {}, WHO[c.by] || "Not recorded"),
        h("span", { class: "small muted" }, fmt.datetime(c.at)),
        c.reverted_by ? h("span", { class: "pill none" }, "reverted") : null),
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
      add(clear(place), h("div", { class: "fm-refusal", attrs: { role: "alert" } },
        h("div", { class: "hint red" }, p.refused[0]),
        p.refused.slice(1).map((x) => h("div", { class: "small muted" }, x))));
      return;
    }
    const go = button("Put it back", { kind: "primary small", onClick: () => put(c, p, place, go) });
    add(clear(place), h("div", { class: "act-preview" },
      h("div", { class: "small muted" }, "This goes back, as a new change:"),
      p.fields.length ? fieldList(p.fields) : h("div", { class: "small faint" }, "Nothing differs any more."),
      p.notices.map((x) => h("div", { class: "small amber" }, x)),
      h("div", { class: "row" }, go, button("Cancel", { kind: "ghost small", onClick: back }))));
    go.focus();
  }

  async function put(c, p, place, go) {
    go.disabled = true;
    try {
      await api.set(project, { op: "change.revert", n: c.n, seen: p.seen });
    } catch (e) {
      if (!closed) add(clear(place), refusalView(e));
      return;
    }
    toast("Put back", "ok");
    if (!closed) load();
    if (ctx.refreshAll) ctx.refreshAll().catch(() => {});
  }

  load();
}
