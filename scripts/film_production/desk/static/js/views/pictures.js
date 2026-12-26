// barsheet: what a picture of the library says about how it was made, the presses that work from it, and the looks: the
// saved recipes for pictures made on this PC. assets.js shows these on a picture's page and under All pictures.

import { titleOf } from "../names.js";
import { api } from "../api.js";
import { h, add, clear, button, moreMenu, field, emptyState, errorText, modal, spinner } from "../ui.js";
import { act, sign, face } from "../icons.js";
import { activityItem } from "../activity.js";
import { routeWords, makerOf, openSameLook, openKreaPrompt } from "../forms.js";
import { runOp } from "../form.js";
import { cents, lookWords, checkRows } from "../runs.js";
import { draftButton, askDraft } from "../routines.js";
import { openLookForm, lookMenu, usedFor } from "../looks.js";
import { stateSays } from "../kinds.js";
import { removeItem } from "../things.js";
import { handOnly, start } from "../making.js";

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

/** The entry of a library picture's More that keeps its look for others, or null when it has none on record. */
export const lookToSave = (ctx, e, { href, model, out }) => (ownLook(e) ? ["Save its look", () => saveLook(ctx, { of: e.id }, { href, model, out })] : null);

/** What made a library picture, and the two presses that work from it. `ctx` is the page's form ctx. */
export function madeBlock(ctx, e, { href, model }) {
  const m = e.made;
  if (!m) return null;
  const out = h("div", { class: "fm-out" });
  const maker = makerOf(model, m.route);
  const here = (m.by_run || !!maker && maker.how !== "hand") && !!m.prompt && !e.by_hand_only; // a press here can make the next one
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
  const own = ownLook(e);
  const rows = [
    ["prompt", promptView(m.prompt)],
    m.negative ? ["negative", promptView(m.negative)] : null,
    ...(m.by_hand || m.sent ? [] : [
      ["look", m.look ? lookWords(m.look) : none()],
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
  return h("div", { class: "as-made" },
    h("div", { class: "fm-sub" }, "What made it"),
    h("dl", { class: "kv small" }, rows.map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])),
    h("div", { class: "row wrap" },
      button(act("copy", "Another like this"), { small: true, title: m.plan ? "Asks for one more with the same words, on your plan" : m.sent ? "Shows what is sent and what it costs first" : m.by_run ? "Makes one more with the same words and look and a new seed"
        : `Adds a wanted picture with the same description${m.prompt ? " and prompt" : "; its prompt was not recorded"}. It has no look on record, so the look is the one chosen now${here ? "" : ". Nothing is made yet"}`, onClick: () => another() }),
      own ? button(act("new", "Same look, different subject"), { small: true, title: "Adds a wanted picture with this look and your subject", onClick: () => openSameLook(ctx, e, (item) => ctx.navigate(href("assets", item))) }) : null,
      m.by_run || m.sent ? null : h("span", { class: "small faint" }, m.by_hand ? "Made by hand, so it has no look." : "Its look was not recorded.")),
    out);
}

/** The prompt of a wanted Krea 2 picture: what its check against the guide says, and the ways to write it. */
export function promptBlock(ctx, e) {
  if (!e.write) return null;
  const edit = button(act("write", "Write the prompt"), { small: true, title: "Its nine fields, in the order of the Krea guide", onClick: () => openKreaPrompt(ctx, e) });
  if (!e.prompt) return h("div", { class: "row wrap" }, edit, draftButton(ctx, "krea-prompt", e.id, "Draft the prompt"));
  return h("div", { class: "as-made" },
    h("dl", { class: "kv small" }, h("dt", {}, "Krea guide"), h("dd", {}, checkRows(e.write.check))),
    h("div", { class: "row wrap" }, edit, moreMenu(`the prompt of ${e.id}`, [[act("write_ai", "Draft the prompt again"), () => askDraft(ctx, "krea-prompt", e.id)]])));
}

/** Whether a wanted picture is made by the director outside the desk, which only prepares it. */
export const byHand = (e) => e.kind === "image" && e.how === "hand";

/**
 * The press for a picture made by hand: the prompt to the clipboard, the references laid out in a folder that opens.
 * `copy(button)` copies and says so itself when the browser will not; what else happened goes to `out`.
 */
export function handButton(ctx, e, { refs, copy, out }) {
  const b = button(act("copy_text", refs ? "Copy prompt and open references" : "Copy prompt"), { small: true, disabled: !e.prompt, title: refs ? "Copies the prompt and opens a folder with its references, numbered. Nothing is sent." : "Nothing is sent.", onClick: async () => {
    if (b.getAttribute("aria-disabled") === "true") return;
    b.setAttribute("aria-disabled", "true");
    const copied = await copy(b); // first, while the press still counts for the browser
    try {
      const r = await api.handPrepare(ctx.project, { id: e.id, prompt: e.sent || "" });
      const n = r.references.length;
      add(clear(out), h("div", { class: "small muted", attrs: { role: "status" } },
        copied ? "The prompt is copied. " : "", n ? `${r.opened ? "The folder is open" : "The folder could not be opened"}, with ${n === 1 ? "1 reference" : `${n} references`} in the prompt's order: ` : "", n ? h("span", { class: "mono" }, r.folder) : ""));
    } catch (err) {
      add(clear(out), h("div", { class: "hint red", attrs: { role: "alert" } }, errorText(err)));
    }
    b.removeAttribute("aria-disabled");
  } });
  return b;
}

/** The look of a wanted picture that this PC makes; the other models have none. */
export function makeBlock(ctx, e, { href, looks, model }) {
  if (e.kind !== "image") return null;
  const look = e.look_now;
  if (e.how !== "local") return null;
  const host = h("div", { class: "as-made" });
  const out = h("div", { class: "fm-out" });
  if (e.by_hand_only) return add(host, handOnly(ctx, e, { out, model }), out);
  if (look) {
    add(host, h("dl", { class: "kv small" },
      h("dt", {}, "look"), h("dd", {}, look.source === "like" ? [lookWords(look), " (", h("a", { href: href("assets", `library:${look.of}`) }, "open it"), ")"] : [lookWords(look), h("span", { class: "faint" }, look.source === "guide" ? ", no look is chosen" : "")]),
      h("dt", {}, "settings"), h("dd", {}, settingsView(look.settings)),
      look.negative ? [h("dt", {}, "negative"), h("dd", {}, promptView(look.negative))] : null));
    if (arr(looks).length && look.source !== "edit") add(host, field("Look for this picture", lookMenu(ctx, { looks, now: e.look, blank: e.like_look ? `as ${e.like} was made` : "the film's or the world's", label: `Look for ${e.id}`, body: { ref: e.id }, out, model })));
  }
  return add(host, out);
}

// ----------------------------------------------------------------------------- looks
/** Add a look (look.add with `from`) and go to it; a refusal goes to `out`. */
async function saveLook(ctx, from, { href, model, out }) {
  const res = await runOp(ctx.project, { op: "look.add", ...from }, { host: out, model });
  if (!res) return;
  await ctx.refreshAll().catch(() => {});
  const id = (/^look (LK\d+) added/.exec(arr(res.lines)[0]) || [])[1];
  if (id) ctx.navigate(href("assets", `look:${id}`));
}

function lookCard(ctx, k, { href, model }) {
  const out = h("div", { class: "fm-out" });
  const key = `look:${k.id}`;
  return h("div", { class: "as-item", dataset: { item: key } },
    h("div", { class: "row wrap as-item-head" },
      h("span", { class: "card-title" }, titleOf(key)),
      stateSays(key),
      h("span", { class: "spacer" }),
      button(act("write"), { small: true, title: `Edit the look ${titleOf(key)}`, onClick: () => openLookForm(ctx, k.id) }),
      moreMenu(titleOf(key), [[act("copy"), () => saveLook(ctx, { of: k.id }, { href, model, out })], activityItem(ctx, key, titleOf(key)),
        removeItem(ctx, "look", key, { op: "look.remove", id: k.id }, null, " Pictures made with it keep their own copy of its settings.")])),
    h("dl", { class: "kv small" },
      h("dt", {}, "settings"), h("dd", {}, settingsView(k.settings)),
      k.settings.negative ? [h("dt", {}, "negative"), h("dd", {}, promptView(k.settings.negative))] : null,
      h("dt", {}, "from"), h("dd", {}, k.source || ""),
      h("dt", {}, "in use for"), h("dd", {}, usedFor(k) || h("span", { class: "faint" }, "nothing yet"))),
    arr(k.problems).length ? h("ul", { class: "lib-plain small warn" }, k.problems.map((x) => h("li", {}, x))) : null,
    out);
}

/** The world's looks, and the ways to start one. */
export function looksSection(ctx, looks, use, { href, model }) {
  const out = h("div", { class: "fm-out" });
  const menu = (label, now, blank, body) => field(label, lookMenu(ctx, { looks, now, blank, label, body, out, model }));
  return h("div", { class: "section", dataset: { item: "section:looks" } },
    h("div", { class: "section-head" }, h("h2", { class: "section-title" }, face(sign("look", "Looks"))), h("span", { class: "count" }, looks.length),
      h("div", { class: "row right" }, button(act("new", "New look"), { small: true, title: "Starts from the Krea guide's settings", onClick: () => saveLook(ctx, { title: "New look" }, { href, model, out }) }),
        button(act("use", "Open a recipe as a look"), { small: true, onClick: () => openRecipes(ctx, model, href) }))),
    h("p", { class: "small muted as-lede" }, "A look is a saved recipe for pictures made on this PC: the Krea build, the LoRAs with their strengths, the sampler settings, the size. It has no prompt and no seed; those belong to each picture. A film may have its own in place of the world's, and a wanted picture its own in place of both."),
    looks.length || use.world ? h("div", { class: "as-lookuse" },
      menu("The world's pictures", use.world, "the Krea guide's settings", {}),
      arr(use.films).map((f) => menu(`Pictures of ${f.title || f.id}`, f.look, "the world's", { film: f.id }))) : null,
    out,
    looks.length ? h("div", { class: "as-list" }, looks.map((k) => lookCard(ctx, k, { href, model }))) : emptyState("No looks yet. Open one of the recipes kept in ComfyUI, or start a new one from the guide's settings."));
}

/** Find a recipe kept in ComfyUI's folder by name and save it as a look. The recipe itself is only read. */
function openRecipes(ctx, model, href) {
  const words = h("input", { class: "input", type: "search", attrs: { "aria-label": "Words in the recipe's name or folder", placeholder: "words in its name or folder" } });
  const list = h("div", { class: "as-recipes" });
  const out = h("div", { class: "fm-out" });
  let asked = 0;
  let timer = 0;
  let busy = false;
  if (ctx.dialogOpened) ctx.dialogOpened();
  const open = async (r) => {
    if (busy) return;
    busy = true;
    const said = h("div", {}); // a refusal is shown as it came; a save in short, with what was filled in
    const res = await runOp(ctx.project, { op: "look.add", recipe: r.name }, { host: said, model });
    busy = false;
    const id = res && (/^look (LK\d+) added/.exec(arr(res.lines)[0]) || [])[1];
    add(clear(out), id ? h("div", { class: "fm-result", attrs: { role: "status" } },
      h("div", {}, `${r.name} is saved as a look. `, h("a", { href: href("assets", `look:${id}`), on: { click: () => m.close() } }, "Open it")),
      arr(res.lines).slice(1).map((x) => h("div", { class: "small muted" }, x.trim()))) : said);
    if (res) ctx.refreshAll().catch(() => {});
  };
  const find = async () => {
    const mine = ++asked;
    clear(list).appendChild(h("div", { class: "muted small" }, spinner(), " Reading the recipes..."));
    let got;
    try {
      got = await api.recipes(words.value.trim());
    } catch (e) {
      if (mine === asked) clear(list).appendChild(h("div", { class: "hint red" }, errorText(e)));
      return;
    }
    if (mine !== asked) return; // typed on meanwhile: a later search answers
    clear(list);
    if (!got.there) return void add(list, h("p", { class: "small warn" }, "ComfyUI's folder holds no recipes (they would be in user/default/workflows/recipes). Start a new look from the guide's settings instead."));
    if (!got.recipes.length) return void add(list, h("p", { class: "small faint" }, "No Krea recipe has these words in its name."));
    add(list, got.recipes.map((r) => h("div", { class: "as-recipe" },
      h("div", {}, h("div", {}, r.name), h("div", { class: `small ${r.settings ? "muted" : "warn"}` }, r.settings ? settingsView(r.settings) : r.why)),
      r.settings && button(act("use", "Open as a look"), { small: true, onClick: () => open(r) }))),
      got.more ? h("p", { class: "small muted" }, `The first ${got.recipes.length} are shown. More words narrow it down.`) : null);
  };
  words.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(find, 250); });
  const m = modal({
    title: "Open a recipe as a look", wide: true,
    body: [h("p", { class: "small muted" }, "The Krea recipes kept in ComfyUI. Opening one copies its build, LoRAs and settings into this world; the recipe is not changed."), words, out, list],
    onClose: () => { clearTimeout(timer); asked += 1; if (ctx.dialogClosed) ctx.dialogClosed(); },
  });
  words.focus();
  find();
}
