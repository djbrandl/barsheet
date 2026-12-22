// barsheet desk: the form of a look (a saved Krea recipe) and the menus that say where a look is used.

import { api } from "./api.js";
import { h, add, clear } from "./ui.js";
import { fieldForm, runOp } from "./form.js";
import { formDialog, removeAction, vocab } from "./forms.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const lookEntry = (data, id) => arr(data.model.looks).find((k) => k.id === id) || null;

/** The builds a look can take: those on this PC, and the look's own when it is not there any more. */
function buildOptions(found, own) {
  const rows = arr(found && found.builds).map((b) => [b.path, `${b.name} (${b.gb} GB)`]);
  return rows.some(([path]) => path === own) ? rows : [[own, `${own || "none"} (not on this PC)`], ...rows];
}

function lookFields(data, found, own) {
  return [
    { key: "title", label: "Name", kind: "text", says: ["name"] },
    { key: "build", label: "Model build", kind: "select", options: () => buildOptions(found, own()), hint: found && found.there ? "The Krea builds on this PC." : "ComfyUI's Krea folder was not found, so there is nothing to choose from.", says: ["model build"] },
    { key: "size", label: "Size (WxH)", kind: "text", hint: "Each side a multiple of 32. The guide's own is 1344x768.", says: ["size"] },
    { key: "steps", label: "Steps", kind: "int", hint: "Turbo builds: 8. Raw builds: 20 to 52.", says: ["steps"] },
    { key: "cfg", label: "CFG", kind: "num", hint: "Turbo builds: 1. Raw builds: 3.5 to 7, with a negative prompt.", says: ["cfg"] },
    { key: "sampler", label: "Sampler", kind: "select", options: () => vocab(data, "samplers") },
    { key: "scheduler", label: "Scheduler", kind: "select", options: () => vocab(data, "schedulers") },
    { key: "shift", label: "Shift", kind: "num", clearable: true, hint: "Empty: the build's own.", says: ["shift"] },
    { key: "negative", label: "Negative prompt", kind: "area", rows: 2 },
  ];
}

const lookValues = (k) => ({ ...k.settings, title: k.title, build: buildOf(k) });
const buildOf = (k) => ((k.recipe || {}).model || {}).unet || "";

/** Edit a look (look.set) or remove it (look.remove). */
export async function openLookForm(ctx, id) {
  const found = await api.builds().catch(() => null);
  return formDialog(ctx, `Look ${id}`, {
    build: (data, again, close, added) => {
      const k = lookEntry(data, id);
      let build = k && buildOf(k);
      if (!k) return { el: h("p", { class: "red" }, `There is no look ${id}.`) };
      const used = h("p", { class: "small muted as-lede" });
      const sayUsed = (x) => { used.textContent = arr(x.used_by).length ? `Chosen for ${x.used_by.join(", ")}: what is changed here holds for every picture made there from now on. Pictures already made keep what they were made with.` : "Not chosen anywhere yet."; };
      sayUsed(k);
      const form = fieldForm({ project: ctx.project, op: "look.set", fixed: { id }, fields: lookFields(data, found, () => build), values: lookValues(k), model: data.model, onSaved: again });
      return {
        el: h("div", {}, used, form.el,
          h("div", { class: "fm-danger" }, removeAction(ctx, "Remove this look", { op: "look.remove", id }, `Remove the look ${id}? Pictures made with it keep their own copy of its settings.`, (res) => added(res)))),
        refresh: (d) => { const x = lookEntry(d, id); if (x) { build = buildOf(x); sayUsed(x); form.refresh(lookValues(x)); } },
      };
    },
  });
}

/**
 * The menu that chooses a look for the world, a film ({film}) or a wanted picture ({ref}); `blank` is what applies when
 * none is chosen there. A refusal goes to `out` and the menu goes back.
 */
export function lookMenu(ctx, { looks, now, blank, label, body = {}, out, model }) {
  const sel = h("select", { class: "select", attrs: { "aria-label": label } },
    h("option", { value: "none" }, blank), arr(looks).map((k) => h("option", { value: k.id }, `${k.id} ${k.title}`)),
    now && !arr(looks).some((k) => k.id === now) ? h("option", { value: now }, `${now} (gone)`) : null);
  sel.value = now || "none";
  sel.addEventListener("change", async () => {
    sel.disabled = true;
    const said = h("div", {});
    const res = await runOp(ctx.project, { op: "look.use", id: sel.value, ...body }, { host: said, model });
    sel.disabled = false;
    clear(out);
    if (!res) {
      sel.value = now || "none";
      return void add(out, said);
    }
    return ctx.refreshAll().catch(() => {});
  });
  return sel;
}
