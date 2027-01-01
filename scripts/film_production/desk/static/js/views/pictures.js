// barsheet: what a picture of the library says about how it was made, the presses that work from it, and the recipes for
// pictures made on this PC. assets.js shows these on a picture's page and under All pictures.

import { titleOf } from "../names.js";
import { stayer } from "../nav.js";
import { api } from "../api.js";
import { h, add, clear, button, field, emptyState, errorText, Told } from "../ui.js";
import { act, sign, face } from "../icons.js";
import { routeWords, makerOf, openSameLook, addForm, needed } from "../forms.js";
import { runOp } from "../form.js";
import { cents, lookWords, checkRows } from "../runs.js";
import { lookMenu, usedFor } from "../looks.js";
import { KINDS } from "../schema.js";
import { fieldOf, stateSays } from "../kinds.js";
import { start } from "../making.js";
import { afterSave, carryNote } from "../bar.js";
import { holdPresses } from "../things.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const none = () => h("span", { class: "faint" }, "not recorded");

/** The settings of a recipe on one line, and its LoRAs on the next. */
function settingsView(s) {
  return [h("div", {}, [s.build, s.size, `${s.steps} steps`, `CFG ${s.cfg}`, s.sampler, s.scheduler, ...arr(s.also)].filter(Boolean).join(", ")),
    arr(s.loras).length ? h("div", {}, "LoRAs: ", s.loras.map((x) => `${x.name} ${x.strength}`).join(", ")) : h("div", { class: "faint" }, "no LoRA"),
    arr(s.loras_off).length ? h("div", { class: "faint" }, "off: ", s.loras_off.join(", ")) : null,
    arr(s.triggers).length ? h("div", {}, "trigger words: ", s.triggers.join(", ")) : null];
}

function promptView(text) {
  if (!text) return none();
  return text.length > 160 ? h("details", {}, h("summary", {}, `${text.slice(0, 120).trim()}...`), h("div", { class: "as-madewords" }, text)) : h("div", { class: "as-madewords" }, text);
}

/** Whether a picture has a look of its own on record; an edit has the edit route's settings: no look to carry over. */
const ownLook = (e) => !!e.made && e.made.by_run && !e.made.edit;

/** Why the recipe of a picture cannot be taken from it, "" when it can. */
const noRecipe = (e) => (ownLook(e) ? "" : e.to_make ? "It is not made yet." : e.made && e.made.edit ? "It was made from another picture, so it has no recipe of its own." : e.made && (e.made.by_hand || e.made.sent) ? "It was not made on this PC, so it has no recipe." : "Its recipe was not recorded.");

/** The row of a library picture's More that keeps its recipe for others. */
export const lookToSave = (ctx, e, { href, model, out }) => [act("save_recipe"), () => saveLook(ctx, { of: e.id }, { href, model, out }), noRecipe(e)];

/** What made a library picture, and the two presses that work from it. `ctx` is the page's form ctx. Its hold(wait): see holdPresses. */
export function madeBlock(ctx, e, { href, model }) {
  const m = e.made;
  if (!m) return null;
  const out = h("div", { class: "fm-out" });
  const maker = makerOf(model, m.route);
  const here = (m.by_run || !!maker && maker.how !== "hand") && !!m.prompt; // a press here can make the next one
  let busy = false;
  const another = async () => {
    if (busy) return;
    busy = true;
    const res = await runOp(ctx.project, { op: "ref.another", id: e.id }, { host: out, model, view: () => null });
    busy = false;
    if (!res) return;
    await ctx.refreshAll().catch(() => {});
    const item = res.change && res.change.item;
    const show = () => { if (item) ctx.navigate(href("assets", item)); };
    if (!item || !here) return show();
    const from = location.hash; // the press makes it too; closed, the page goes to it, unless they went elsewhere
    start(ctx, item.replace("library:", ""), e.about || "", m.mark, { closed: () => { if (location.hash === from) show(); } });
  };
  const rows = [
    ["prompt", promptView(m.prompt)],
    m.negative ? ["negative", promptView(m.negative)] : null,
    ...(m.by_hand || m.sent ? [] : [
      ["recipe", m.look ? lookWords(m.look) : none()],
      ["settings", m.settings ? settingsView(m.settings) : none()],
      ["seed", m.seed === null || m.seed === undefined ? none() : h("span", { class: "mono" }, String(m.seed))]]),
    ["made with", m.route ? routeWords(model, m.route) : none()],
    m.sent ? ["size", m.size] : null,
    m.sent ? ["cost", m.plan ? "none, on your plan" : cents(m.usd)] : null,
    ["references", m.references ? (m.references.length ? `${m.references.join(", ")}${m.by_hand ? " (as laid out for it)" : ""}` : m.by_hand ? "none laid out" : "none sent") : none()],
    m.style ? ["style", m.style] : null,
    m.by_run ? ["ComfyUI", m.graph && e.file && e.file.url
      ? [h("a", { href: e.file.url, download: e.file.name }, "The file"), " holds its graph: drop it on ComfyUI's canvas to open it."]
      : "the file holds no graph, so ComfyUI cannot open it as a workflow"] : null,
    m.changed ? ["note", m.by_hand ? "The prompt was changed after it was laid out. This is the one that was laid out." : "The prompt was changed while the picture was made. This is the one it was made with."] : null,
    e.surface ? ["made on", e.surface] : null,
    e.uses === null || e.uses === undefined ? null : ["generations", String(e.uses)],
    e.like ? ["asked for", h("a", { href: href("assets", `library:${e.like}`) }, `after ${titleOf(`library:${e.like}`)}`)] : null,
  ].filter(Boolean);
  const says = m.plan ? "Asks for one more with the same words, on your plan" : m.sent ? "Shows what is sent and what it costs first" : m.by_run ? "Makes one more with the same words and recipe and a new seed"
    : `Adds a wanted picture with the same description${m.prompt ? " and prompt" : "; its prompt was not recorded"}. It has no recipe on record, so the recipe is the one chosen now${here ? "" : ". Nothing is made yet"}`;
  const one = button(act("generate_another"), { small: true, onClick: () => another() });
  const same = button(act("same_recipe"), { small: true, onClick: () => openSameLook(ctx, e, (item) => ctx.navigate(href("assets", item))) });
  const el = h("div", { class: "as-made" },
    h("div", { class: "fm-sub" }, "What made it"),
    h("dl", { class: "kv small" }, rows.map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])),
    h("div", { class: "row wrap" }, one, same),
    out);
  el.hold = holdPresses([[one, "", says], [same, noRecipe(e), "Adds a picture to be made with this recipe and your subject"]]);
  el.hold("");
  return el;
}

/** What the check against the Krea guide says of the prompt of a picture to be made with it. */
export const promptCheck = (e) => (e.write && e.prompt ? h("dl", { class: "kv small" }, h("dt", {}, "Krea guide"), h("dd", {}, checkRows(e.write.check))) : null);

/** Whether a wanted picture is made by the director outside the desk, which only prepares it. */
export const byHand = (e) => e.kind === "image" && e.how === "hand";

/** The recipe of a picture to be made, as a row of its form: its own, or none and then the one it says. Null for one another model makes. */
export const recipeRow = (e, looks) => (e.how !== "local" || !e.look_now || e.look_now.source === "edit" ? null
  : { key: "look", kind: "select", value: e.look || "none", options: [["none", e.like_look ? `As ${titleOf(`library:${e.like}`)} was made` : "The film's or the world's"], ...arr(looks).map((k) => [k.id, k.title])], body: (v) => ({ op: "look.use", id: v, ref: e.id }) });

/** The settings a picture that this PC makes will have. */
export function recipeFacts(e, { href }) {
  const look = e.how === "local" && e.look_now;
  if (!look) return null;
  return h("dl", { class: "kv small" },
    h("dt", {}, "recipe"), h("dd", {}, look.source === "like" ? [lookWords(look), " (", h("a", { href: href("assets", `library:${look.of}`) }, "open it"), ")"] : [lookWords(look), h("span", { class: "faint" }, look.source === "guide" ? ", no recipe is chosen" : "")]),
    h("dt", {}, "settings"), h("dd", {}, settingsView(look.settings)),
    look.negative ? [h("dt", {}, "negative"), h("dd", {}, promptView(look.negative))] : null);
}

// ----------------------------------------------------------------------------- recipes
/** Add a recipe (look.add with `from`) and go to it; a refusal goes to `out`. */
export async function saveLook(ctx, from, { href, model, out }) {
  const stayed = stayer();
  const res = await runOp(ctx.project, { op: "look.add", ...from }, { host: out, model });
  if (!res) return;
  await ctx.refreshAll().catch(() => {});
  const id = (/^look (LK\d+) added/.exec(arr(res.lines)[0]) || [])[1];
  if (id && stayed()) ctx.navigate(href("assets", `look:${id}`));
}

function recipeCard(k, { href }) {
  const key = `look:${k.id}`;
  return h("div", { class: "as-item", dataset: { item: key } },
    h("div", { class: "row wrap as-item-head" }, h("a", { class: "card-title", href: href("assets", key) }, titleOf(key)), stateSays(key),
      usedFor(k) ? h("span", { class: "small muted" }, `for ${usedFor(k)}`) : null),
    h("div", { class: "small muted" }, settingsView(k.settings)));
}

/** What stands beside the form of a recipe: where it is from, what it is wrong about, its settings as they are used. */
export const recipeSays = (k) => [
  arr(k.problems).length ? h("ul", { class: "lib-plain small warn" }, k.problems.map((x) => h("li", {}, x))) : null,
  h("dl", { class: "kv small" }, h("dt", {}, "from"), h("dd", {}, k.source || none()), h("dt", {}, "in use for"), h("dd", {}, usedFor(k) || h("span", { class: "faint" }, "nothing yet")), h("dt", {}, "settings"), h("dd", {}, settingsView(k.settings)))];

/** The world's recipes, each leading to its page, and which one is in use where. */
export function looksSection(ctx, looks, use, { href, model }) {
  const out = h("div", { class: "fm-out" });
  const menu = (label, now, blank, body) => field(label, lookMenu(ctx, { looks, now, blank, label, body, out, model }));
  return h("div", { class: "section", dataset: { item: "section:looks" } },
    h("div", { class: "section-head" }, h("h2", { class: "section-title" }, face(sign("look", KINDS.look.plural))), h("span", { class: "count" }, looks.length),
      h("div", { class: "row right" }, button(act("add_recipe"), { small: true, onClick: () => openAddRecipe(ctx, { href }) }))),
    h("p", { class: "small muted as-lede" }, "A recipe is a saved set of settings for pictures made on this PC: the Krea build, the LoRAs with their strengths, the sampler settings, the size. It has no prompt and no seed; those belong to each picture. A film may have its own in place of the world's, and a picture its own in place of both."),
    looks.length || use.world ? h("div", { class: "as-lookuse" },
      menu("The world's pictures", use.world, "the Krea guide's settings", {}),
      arr(use.films).map((f) => menu(`Pictures of ${f.title || f.id}`, f.look, "the world's", { film: f.id }))) : null,
    out,
    looks.length ? h("div", { class: "as-list" }, looks.map((k) => recipeCard(k, { href }))) : emptyState("No recipes yet."));
}

/** Add a recipe: from the Krea guide's settings, or from one that is kept in ComfyUI's folder, which is only read. Its page opens. */
export function openAddRecipe(ctx, { href }) {
  const label = act("add_recipe");
  const name = h("input", { class: "input", type: "text", attrs: { maxlength: "200" } });
  const words = h("input", { class: "input", type: "search", attrs: { "aria-label": "Words in the recipe's name or folder", placeholder: "Search those in ComfyUI by name or folder" } });
  const list = h("div", { class: "as-recipes" });
  const GUIDE = "";
  let from = GUIDE;
  let asked = 0;
  let timer = 0;
  const option = (value, title, says, off = false) => {
    const pick = h("input", { type: "radio", name: "recipe-from", value, disabled: off });
    pick.checked = from === value;
    pick.addEventListener("change", () => { from = value; });
    return h("label", { class: "made-with" }, pick, h("span", {}, h("b", {}, title), h("span", { class: `small ${off ? "warn" : "muted"}` }, says)));
  };
  const guide = option(GUIDE, "The Krea guide's settings", "Everything can be changed on its page.");
  const find = async () => {
    const mine = ++asked;
    let got;
    try {
      got = await api.recipes(words.value.trim());
    } catch (e) {
      if (mine === asked) add(clear(list), h("div", { class: "hint red" }, errorText(e)));
      return;
    }
    if (mine !== asked) return; // typed on meanwhile: a later search answers
    clear(list);
    if (!got.there) return void add(list, h("p", { class: "small muted" }, "ComfyUI's folder holds no recipes (they would be in user/default/workflows/recipes)."));
    const rows = from && !got.recipes.some((r) => r.name === from) ? [{ name: from, settings: null, kept: true }, ...got.recipes] : got.recipes; // the chosen one stays in sight
    if (!rows.length) return void add(list, h("p", { class: "small faint" }, "No Krea recipe has these words in its name."));
    add(list, rows.map((r) => option(r.name, r.name, r.settings ? settingsView(r.settings) : r.kept ? "Chosen" : r.why, !r.settings && !r.kept)),
      got.more ? h("p", { class: "small muted" }, `The first ${got.recipes.length} are shown. More words narrow it down.`) : null);
  };
  words.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(find, 250); });
  const m = addForm(ctx, { title: label.words, label, wide: true, body: [field(fieldOf("look", "title").label, name), h("fieldset", { class: "made-withs" }, h("legend", {}, "Start from"), guide, words, list)],
    send: async () => {
      const title = needed(name, "Give it a name first.");
      const stayed = stayer();
      const res = await api.set(ctx.project, { op: "look.add", title, ...(from ? { recipe: from } : {}) });
      const id = (/^look (LK\d+) added/.exec(arr(res.lines)[0]) || [])[1];
      if (!id) throw new Told("The recipe was not added.");
      return async () => {
        afterSave(ctx, res, [`${title} is added.`, ...arr(res.lines).slice(1).map((x) => x.trim())].join(" "));
        await ctx.refreshAll().catch(() => {});
        if (!stayed()) return;
        carryNote();
        ctx.navigate(href("assets", `look:${id}`));
      };
    } });
  name.focus();
  find();
  return m;
}
