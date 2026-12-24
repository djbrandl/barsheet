// barsheet desk: the form of a look (a saved Krea recipe) and the menus that say where a look is used.

import { api } from "./api.js";
import { h, add, clear, button, errorText } from "./ui.js";
import { relabel } from "./icons.js";
import { fieldForm, runOp } from "./form.js";
import { formDialog, removeAction, vocab } from "./forms.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const lookEntry = (data, id) => arr(data.model.looks).find((k) => k.id === id) || null;

/** The builds a look can take: those on this PC, and the look's own when it is not there any more. */
function buildOptions(found, own) {
  const rows = arr(found && found.builds).map((b) => [b.path, `${b.name} (${b.gb} GB)`]);
  return rows.some(([path]) => path === own) ? rows : [[own, `${own || "none"} (not on this PC)`], ...rows];
}

const loraName = (path) => String(path || "").replace(/\\/g, "/").split("/").pop().replace(/\.safetensors$/, "");
/** The part of a LoRA row the form changes; the server keeps the rest. */
const loraRow = (x) => ({ path: x.path, strength: String(x.strength ?? 1), on: !!x.on, trigger: x.trigger || "" });
const unclearWords = (x) => (x.unclear ? h("div", { class: "small amber" }, `Its notes do not say clearly what its trigger words are, so none are put in: ${x.unclear}`) : null);

/** What the stack sends: rows with their strength as a number, or the first row that has none. */
export function sendLoras(rows) {
  for (const x of rows) if (x.strength.trim() === "" || !Number.isFinite(Number(x.strength))) return { error: `Enter a strength for ${loraName(x.path)}.` };
  return { value: rows.map((x) => ({ ...x, strength: Number(x.strength) })) };
}

/** The LoRA stack: a row each with on or off, strength and trigger words, and a search of the installed ones to add.
    video: H3's own LoRAs, each with its strength only. */
export function loraStack(onInput, video = false) {
  let rows = [];
  let adds = []; // [path, its Add button] of what the search shows
  const unclear = new Map(); // path -> what its notes say, for the ones added here without trigger words
  const list = h("div", { class: "lk-rows" });
  const words = h("input", { class: "input", type: "search", attrs: { "aria-label": "Search the installed LoRAs", placeholder: "search the installed LoRAs by name or folder" } });
  const found = h("div", { class: "as-recipes" });
  let asked = 0;
  let timer = 0;
  const change = (i, part) => { rows = rows.map((x, n) => (n === i ? { ...x, ...part } : x)); onInput(); };
  const paint = () => {
    for (const [path, b] of adds) relabel(b, rows.some((r) => r.path === path) ? "In the stack" : "Add");
    clear(list);
    if (!rows.length) list.appendChild(h("div", { class: "small faint" }, "no LoRA"));
    rows.forEach((x, i) => {
      const name = loraName(x.path);
      const on = h("input", { type: "checkbox", checked: x.on, attrs: { "aria-label": `${name} on` } });
      on.addEventListener("change", () => change(i, { on: on.checked }));
      const strength = h("input", { class: "input narrow", type: "number", step: "0.05", value: x.strength, attrs: { "aria-label": `Strength of ${name}` } });
      strength.addEventListener("input", () => change(i, { strength: strength.value }));
      const trigger = h("input", { class: "input", type: "text", value: x.trigger, attrs: { "aria-label": `Trigger words of ${name}`, placeholder: "no trigger words" } });
      trigger.addEventListener("input", () => change(i, { trigger: trigger.value }));
      list.appendChild(h("div", { class: `lk-row${video ? " plain" : ""}`, title: x.path }, video ? h("span", { class: "lk-name" }, name) : h("label", { class: "row small lk-name" }, on, h("span", {}, name)), strength, video ? null : trigger,
        button("Remove", { small: true, kind: "small ghost", title: `Remove ${name} from the stack`, onClick: () => { rows = rows.filter((_, n) => n !== i); paint(); onInput(); words.focus(); } }),
        unclear.has(x.path) ? h("div", { class: "lk-note" }, unclearWords({ unclear: unclear.get(x.path) })) : null));
    });
  };
  const find = async () => {
    const mine = ++asked;
    const text = words.value.trim();
    if (!text) return void clear(found);
    let got;
    try {
      got = await (video ? api.h3Loras : api.loras)(text);
    } catch (e) {
      if (mine === asked) add(clear(found), h("div", { class: "hint red" }, errorText(e)));
      return;
    }
    if (mine !== asked) return; // typed on meanwhile: a later search answers
    clear(found);
    if (!got.there) return void add(found, h("p", { class: "small amber" }, `The ${video ? "H3" : "Krea"} LoRA folder of ComfyUI was not found.`));
    if (!got.loras.length) return void add(found, h("p", { class: "small faint" }, `No installed ${video ? "H3" : "Krea"} LoRA has these words in its name.`));
    adds = [];
    add(found, got.loras.map((x) => {
      const put = button(rows.some((r) => r.path === x.path) ? "In the stack" : "Add", { small: true, title: `Add ${x.name}`, onClick: () => {
        if (rows.some((r) => r.path === x.path)) return;
        if (x.unclear) unclear.set(x.path, x.unclear);
        rows = [...rows, loraRow(x)];
        paint();
        onInput();
      } });
      adds.push([x.path, put]);
      return h("div", { class: "as-recipe" },
        h("div", {}, h("div", {}, x.name), h("div", { class: "small muted" }, [x.folder, `strength ${x.strength}`, x.trigger ? `trigger words: ${x.trigger}` : x.unclear ? "" : "no trigger words", x.on || video ? "" : "starts off"].filter(Boolean).join("; ")),
          x.about ? h("div", { class: "small faint" }, x.about) : null, unclearWords(x)), put);
    }), got.more ? h("p", { class: "small muted" }, `The first ${got.loras.length} are shown. More words narrow it down.`) : null);
  };
  words.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(find, 250); });
  return {
    el: h("div", { class: "lk-stack" }, list, words, found),
    get: () => rows,
    set: (v) => { rows = arr(v); paint(); },
    focus: () => words.focus(),
  };
}

function lookFields(data, found, own) {
  return [
    { key: "title", label: "Name", kind: "text", says: ["name"] },
    { key: "build", label: "Model build", kind: "select", options: () => buildOptions(found, own()), hint: found && found.there ? "The Krea builds on this PC." : "ComfyUI's Krea folder was not found, so there is nothing to choose from.", says: ["model build"] },
    { key: "loras", label: "LoRAs", kind: "own", control: loraStack, send: sendLoras, hint: "The trigger words of each one that is on are put first in the prompt, once. A style LoRA starts on, the others start off.", says: ["lora", "trigger words"] },
    { key: "size", label: "Size (WxH)", kind: "text", hint: "Each side a multiple of 32. The guide's own is 1344x768.", says: ["size"] },
    { key: "steps", label: "Steps", kind: "int", hint: "Turbo builds: 8. Raw builds: 20 to 52.", says: ["steps"] },
    { key: "cfg", label: "CFG", kind: "num", hint: "Turbo builds: 1. Raw builds: 3.5 to 7, with a negative prompt.", says: ["cfg"] },
    { key: "sampler", label: "Sampler", kind: "select", options: () => vocab(data, "samplers") },
    { key: "scheduler", label: "Scheduler", kind: "select", options: () => vocab(data, "schedulers") },
    { key: "shift", label: "Shift", kind: "num", clearable: true, hint: "Empty: the build's own.", says: ["shift"] },
    { key: "negative", label: "Negative prompt", kind: "area", rows: 2 },
  ];
}

const lookValues = (k) => ({ ...k.settings, title: k.title, build: buildOf(k), loras: arr((k.recipe || {}).loras).filter((x) => x && x.path).map(loraRow) });
const buildOf = (k) => ((k.recipe || {}).model || {}).unet || "";

const own = (res) => ({ ...res, affected: [] }); // nothing that is made or written depends on a look: the notice names none

let opening = false;

/** Edit a look (look.set) or remove it (look.remove). */
export async function openLookForm(ctx, id) {
  if (opening) return; // a second press while the builds are read
  opening = true;
  const found = await api.builds().catch(() => null);
  opening = false;
  return formDialog(ctx, `Look ${id}`, {
    build: (data, again, close, added) => {
      const k = lookEntry(data, id);
      if (!k) return { el: h("p", { class: "red" }, `There is no look ${id}.`) };
      const used = h("p", { class: "small muted as-lede" }, arr(k.used_by).length ? `Chosen for ${k.used_by.join(", ")}: what is changed here holds for every picture made there from now on. Pictures already made keep what they were made with.` : "Not chosen anywhere yet.");
      const form = fieldForm({ project: ctx.project, op: "look.set", fixed: { id }, fields: lookFields(data, found, () => buildOf(k)), values: lookValues(k), model: data.model, onSaved: async (res) => { added(own(res)); await ctx.refreshAll().catch(() => {}); } });
      return {
        el: h("div", {}, used, form.el,
          h("div", { class: "fm-danger" }, removeAction(ctx, "Remove this look", { op: "look.remove", id }, (res) => added(own(res), { said: `The look ${id} is removed. Pictures made with it keep their own copy of its settings.` })))),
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
