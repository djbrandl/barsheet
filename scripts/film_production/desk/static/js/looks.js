// barsheet desk: a recipe (a saved set of Krea settings; the ledger calls it a look): its form, where it is used, and the menus that choose one.

import { api } from "./api.js";
import { h, add, clear, button, errorText, attempt, Told } from "./ui.js";
import { act, icon } from "./icons.js";
import { runOp } from "./form.js";
import { vocab } from "./forms.js";
import { inWords } from "./names.js";
import { props, plainHead, changedUnder } from "./thing.js";
import { fieldOf } from "./kinds.js";
import { afterSave } from "./bar.js";

const arr = (x) => (Array.isArray(x) ? x : []);

/** The builds a look can take: those on this PC, and the look's own when it is not there any more. */
function buildOptions(found, own) {
  const rows = arr(found && found.builds).map((b) => [b.path, `${b.name} (${b.gb} GB)`]);
  return rows.some(([path]) => path === own) ? rows : [[own, `${own || "none"} (not on this PC)`], ...rows];
}

const loraName = (path) => String(path || "").replace(/\\/g, "/").split("/").pop().replace(/\.safetensors$/, "");
/** The part of a LoRA row the form changes; the server keeps the rest. */
const loraRow = (x) => ({ path: x.path, strength: String(x.strength ?? 1), on: !!x.on, trigger: x.trigger || "" });
const unclearWords = (x) => (x.unclear ? h("div", { class: "small warn" }, `Its notes do not say clearly what its trigger words are, so none are put in: ${x.unclear}`) : null);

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
  const inStack = (b, path) => { b.disabled = rows.some((r) => r.path === path); b.title = b.disabled ? "It is in the stack already." : ""; };
  const paint = () => {
    for (const [path, b] of adds) inStack(b, path);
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
        button(act("remove"), { small: true, kind: "small ghost", title: `Remove ${name} from the stack`, onClick: () => { rows = rows.filter((_, n) => n !== i); paint(); onInput(); words.focus(); } }),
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
    if (!got.there) return void add(found, h("p", { class: "small warn" }, "ComfyUI's folder is not set or has no LoRAs in it: Tools and keys has it."));
    if (!got.loras.length) return void add(found, h("p", { class: "small faint" }, `No installed ${video ? "H3" : "Krea"} LoRA has these words in its name.`));
    adds = [];
    add(found, got.loras.map((x) => {
      const put = button(act("add"), { small: true, onClick: () => {
        if (rows.some((r) => r.path === x.path)) return;
        if (x.unclear) unclear.set(x.path, x.unclear);
        rows = [...rows, loraRow(x)];
        paint();
        onInput();
      } });
      inStack(put, x.path);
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

const buildOf = (k) => ((k.recipe || {}).model || {}).unet || "";

const number = (whole, empty = false) => (v) => {
  if (v === "" && empty) return "";
  if (v === "" || !Number.isFinite(Number(v)) || (whole && !/^\d+$/.test(v))) throw new Error(whole ? "Give a whole number." : "Give a number.");
  return Number(v);
};

/** The LoRAs of a recipe as a part of its form. What is changed and not saved is kept on the record x, so it is there again when the page is drawn anew. */
function lorasPart(ctx, k, x) {
  const saved = JSON.stringify(arr((k.recipe || {}).loras).filter((r) => r && r.path).map(loraRow));
  if (!x.loras) {
    const P = x.loras = { saved, rows: null, over: null }; // rows: the changed stack, null for none; over: the saved one it was changed over
    P.dirty = () => P.rows !== null && P.rows !== P.saved;
    const { label } = fieldOf("look", "loras");
    const words = (rows) => JSON.parse(rows).map((r) => `${loraName(r.path)} ${r.strength}${r.on ? "" : " (off)"}`).join(", ");
    x.F.add({ label, dirty: P.dirty, clash: () => P.dirty() && P.over !== P.saved,
      save: async () => {
        const sent = P.rows;
        const got = sendLoras(JSON.parse(sent));
        if (got.error) throw new Told(got.error);
        const res = await api.set(ctx.project, { op: "look.set", id: k.id, loras: got.value });
        P.saved = P.over = sent;
        if (P.rows === sent) P.rows = null;
        P.show();
        return res;
      },
      reset: () => { P.rows = null; P.problem.textContent = ""; P.draw(); },
      refuse: (words_) => { P.problem.textContent = words_; return P.problem.isConnected; },
      fields: () => [{ key: "loras", label, value: words(P.rows || P.saved), saved: words(P.saved), changed: P.dirty() }] });
  }
  const P = x.loras;
  P.saved = saved;
  if (!P.dirty()) P.rows = null;
  P.problem = h("div", { class: "hint red", attrs: { role: "alert" } });
  const line = h("div", { class: "hint", attrs: { role: "status" } });
  const stack = loraStack(() => {
    if (!P.dirty()) P.over = P.saved;
    P.rows = JSON.stringify(stack.get());
    P.problem.textContent = "";
    P.show();
    x.F.changed();
  });
  P.show = () => {
    clear(line);
    if (P.dirty() && P.over !== P.saved) add(line, changedUnder(JSON.parse(P.saved).map((r) => `${loraName(r.path)} ${r.strength}`).join(", "), false, () => { P.rows = null; P.draw(); x.F.changed(); }, () => { P.over = P.saved; P.show(); x.F.changed(); }));
  };
  P.draw = () => { stack.set(JSON.parse(P.rows || P.saved)); P.show(); };
  P.draw();
  return h("div", {}, stack.el, line, P.problem);
}

/** Every property of a recipe, one form. builds: what api.builds() found, null until it is read. */
export function recipeForm(ctx, k, x, { builds, model }) {
  const key = `look:${k.id}`;
  const now = { ...k.settings, title: k.title, build: buildOf(k) };
  const row = (name, kind, more = {}) => ({ key: name, kind, value: now[name] ?? "", body: (v) => ({ op: "look.set", id: k.id, [name]: v }), ...more });
  return h("div", {}, plainHead(k.title || "", key), props(ctx, key, [
    row("title", "text", { parse: (v) => { if (!v) throw new Error("It needs a name."); return v; } }),
    row("build", "select", { options: buildOptions(builds, now.build) }),
    { key: "loras", node: lorasPart(ctx, k, x) },
    row("size", "text"), row("steps", "num", { parse: number(true) }), row("cfg", "num", { parse: number(false) }),
    row("sampler", "select", { options: vocab({ model }, "samplers") }), row("scheduler", "select", { options: vocab({ model }, "schedulers") }),
    row("shift", "num", { parse: number(false, true), placeholder: "The model's own" }), row("negative", "area")], x.F),
  builds && !builds.there ? h("p", { class: "small warn" }, "ComfyUI's folder is not set or has no Krea models in it: Tools and keys has it.") : null,
  h("p", { class: "small muted" }, "Turbo models: 8 steps at CFG 1. Raw models: 20 to 52 steps at CFG 3.5 to 7, with a negative prompt. Each side of the size is a multiple of 32; the Krea guide's own is 1344x768. The trigger words of each LoRA that is on are put first in the prompt, once."));
}

/** Where a style or a recipe is chosen, at the right of its form: for the world, or for one film. Each goes on and off at once, with Undo.
    use: {world, films: [{id, title, [word]}]}; word: "style" or "look", its op and its key there. */
export function useBlock(ctx, k, word, use, above) {
  const row = (name, now, where, off) => {
    const set = (id, said) => async (e) => {
      e.currentTarget.disabled = true;
      const res = await attempt(() => api.set(ctx.project, { op: `${word}.use`, id, ...where }));
      if (res) afterSave(ctx, res, said);
      await ctx.refreshAll().catch(() => {});
    };
    const mine = now === k.id;
    return h("li", { class: "as-used" }, icon(where.film ? "film" : "world"), h("div", { class: "tk-ref" }, h("b", {}, name), mine ? h("span", { class: "small muted" }, "in use there") : null),
      h("div", { class: "row" }, button(act("use"), { small: true, disabled: mine, title: mine ? "It is in use there already." : "", onClick: set(k.id, `${k.title} is in use for ${name.toLowerCase() === "the world" ? "the world" : name}.`) }),
        button(act("detach"), { small: true, kind: "ghost", disabled: !mine, title: mine ? `Then it has ${where.film ? "the world's" : above}. Nothing is deleted.` : "It is not in use there.", onClick: set(off, `${name} has it no more.`) })));
  };
  return [h("h2", {}, "Used for"), h("ul", { class: "tk-refs" }, row("The world", use.world, {}, "none"),
    arr(use.films).map((f) => row(f.title || inWords(`film:${f.id}`), f[word], { film: f.id }, word === "style" ? "same" : "none")))];
}

/** What a style or a look is in use for, by name. */
export const usedFor = (k) => arr(k.used_by).map((x) => (x.startsWith("film ") ? inWords(`film:${x.slice(5)}`) : x.startsWith("library ") ? inWords(`library:${x.slice(8)}`) : x)).join(", ");

/**
 * The menu that chooses a look for the world, a film ({film}) or a wanted picture ({ref}); `blank` is what applies when
 * none is chosen there. A refusal goes to `out` and the menu goes back.
 */
export function lookMenu(ctx, { looks, now, blank, label, body = {}, out, model }) {
  const sel = h("select", { class: "select", attrs: { "aria-label": label } },
    h("option", { value: "none" }, blank), arr(looks).map((k) => h("option", { value: k.id }, k.title)),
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
