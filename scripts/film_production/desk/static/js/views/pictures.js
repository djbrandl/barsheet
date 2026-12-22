// barsheet desk: the Pictures page inside Assets (#/p/<world>/f/<film>/assets/pictures): what is wanted, the looks and the
// library. This file holds what a picture says about how it was made, the presses that work from it, and the looks; the
// other lists are assets.js's, which shows this page for the addresses isPictures names.

import { api } from "../api.js";
import { h, add, clear, button, confirmDialog, discussButton, emptyState, errorText, modal, spinner } from "../ui.js";
import { activityButton } from "../activity.js";
import { ROUTE_WORDS, openSameLook } from "../forms.js";
import { runOp } from "../form.js";
import { openRun } from "../runs.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const PAGE = /^(pictures|section:(wanted|looks|library)|(wanted|look):.+)$/;

/** Whether an item's address is on the Pictures page. A sound that is there stays with the voices on Assets. */
export function isPictures(item, assets) {
  const key = String(item || "");
  if (PAGE.test(key)) return true;
  if (!key.startsWith("library:")) return false;
  const e = arr(assets && assets.library).find((x) => `library:${x.id}` === key);
  return !!e && (e.wanted || e.kind !== "audio");
}

/** The two pages of Assets, as links. */
export function assetPages(href, wanted, here) {
  const link = (id, words, to) => h("a", { href: to, class: here === id ? "on" : "", attrs: here === id ? { "aria-current": "page" } : {} }, words);
  return h("nav", { class: "as-pages", attrs: { "aria-label": "Pages of Assets" } },
    link("assets", "Assets", href("assets")),
    link("pictures", `Pictures${wanted ? ` (${wanted} wanted)` : ""}`, href("assets", "pictures")));
}

const none = () => h("span", { class: "faint" }, "not recorded");

/** A look in words: its name, and where it comes from. */
function lookWords(look) {
  if (look.source === "like") return look.title ? `${look.title}, as ${look.of} was made` : `as ${look.of} was made`;
  return look.id ? `${look.id} ${look.title}` : look.title;
}

/** The settings of a recipe on one line, and its LoRAs on the next. */
function settingsView(s) {
  return [h("div", {}, [s.build, s.size, `${s.steps} steps`, `CFG ${s.cfg}`, s.sampler, s.scheduler].filter(Boolean).join(", ")),
    arr(s.loras).length ? h("div", {}, "LoRAs: ", s.loras.map((x) => `${x.name} ${x.strength}`).join(", ")) : h("div", { class: "faint" }, "no LoRA")];
}

function promptView(text) {
  if (!text) return none();
  return text.length > 160 ? h("details", {}, h("summary", {}, `${text.slice(0, 120).trim()}...`), h("div", { class: "as-madewords" }, text)) : h("div", { class: "as-madewords" }, text);
}

/** What made a library picture, and the two presses that work from it. `ctx` is the page's form ctx. */
export function madeBlock(ctx, e, { href, model }) {
  const m = e.made;
  if (!m) return null;
  const out = h("div", { class: "fm-out" });
  let busy = false;
  const another = async () => {
    if (busy) return;
    busy = true;
    const res = await runOp(ctx.project, { op: "ref.another", id: e.id }, { host: out, model });
    busy = false;
    if (!res) return;
    await ctx.refreshAll().catch(() => {});
    if (res.change && res.change.item) ctx.navigate(href("assets", res.change.item));
  };
  const rows = [
    ["prompt", promptView(m.prompt)],
    ["look", m.look ? lookWords(m.look) : none()],
    ["settings", m.settings ? settingsView(m.settings) : none()],
    ["seed", m.seed === null || m.seed === undefined ? none() : h("span", { class: "mono" }, String(m.seed))],
    ["route", m.route ? ROUTE_WORDS[m.route] || m.route : none()],
    ["references", m.references ? (m.references.length ? m.references.join(", ") : "none sent") : none()],
    m.by_run ? ["ComfyUI", m.graph && e.file && e.file.url
      ? [h("a", { href: e.file.url, download: e.file.name }, "The file"), " holds its graph: drop it on ComfyUI's canvas to open it."]
      : "the file holds no graph, so ComfyUI cannot open it as a workflow"] : null,
    e.surface ? ["made on", e.surface] : null,
    e.uses === null || e.uses === undefined ? null : ["generations", String(e.uses)],
    e.like ? ["asked for", h("a", { href: href("assets", `library:${e.like}`) }, `after ${e.like}`)] : null,
  ].filter(Boolean);
  return h("div", { class: "as-made" },
    h("div", { class: "fm-sub" }, "What made it"),
    h("dl", { class: "kv small" }, rows.map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])),
    h("div", { class: "row wrap" },
      button("Another like this", { small: true, title: "Adds a wanted picture with the same words and look; nothing is made yet", onClick: () => another() }),
      button("Same look, different subject", { small: true, disabled: !m.by_run, title: m.by_run ? "Adds a wanted picture with this look and your subject" : "Its look was not recorded", onClick: () => openSameLook(ctx, e) }),
      m.by_run ? null : h("span", { class: "small faint" }, "Its look was not recorded.")),
    out);
}

/** A wanted picture's look and the press that makes it on this PC; other routes keep their own way. */
export function makeBlock(ctx, e, { href }) {
  if (e.kind !== "image") return null;
  const look = e.look_now;
  if (e.route !== "krea2") return e.route ? null : h("p", { class: "small faint" }, "Set its route to Krea 2 to make it on this PC.");
  const host = h("div", { class: "as-made" });
  if (look) {
    add(host, h("dl", { class: "kv small" },
      h("dt", {}, "look"), h("dd", {}, look.source === "like" ? [lookWords(look), " (", h("a", { href: href("assets", `library:${look.of}`) }, "open it"), ")"] : [lookWords(look), h("span", { class: "faint" }, look.source === "guide" ? ", no look is chosen" : "")]),
      h("dt", {}, "settings"), h("dd", {}, settingsView(look.settings))));
  }
  return add(host, h("div", { class: "row wrap" }, button("Make it on this PC", {
    small: true, kind: "small primary", disabled: !e.prompt, title: e.prompt ? "Shows what would run first; nothing starts yet" : "It has no prompt yet",
    onClick: () => openRun(ctx, { kind: "still", item: e.id, label: e.about || e.id }),
  })));
}

// ----------------------------------------------------------------------------- looks
/** Run one op from the page and show what it said; true when it was saved. */
async function press(ctx, body, host, model) {
  const res = await runOp(ctx.project, body, { host, model });
  if (res) await ctx.refreshAll().catch(() => {});
  return !!res;
}

function lookCard(ctx, k, { model }) {
  const out = h("div", { class: "fm-out" });
  const remove = async () => {
    const yes = await confirmDialog({ title: `Remove ${k.title}`, text: `Remove the look ${k.id}? Pictures made with it keep their own copy of its settings.`, confirmLabel: "Remove", kind: "danger" });
    if (yes === true) await press(ctx, { op: "look.remove", id: k.id }, out, model);
  };
  return h("div", { class: "as-item", dataset: { item: `look:${k.id}` } },
    h("div", { class: "row wrap as-item-head" },
      h("span", { class: "mono" }, k.id),
      h("span", { class: "card-title" }, k.title || ""),
      h("span", { class: "spacer" }),
      activityButton(ctx, `look:${k.id}`, `look ${k.id}`),
      discussButton(ctx, `look:${k.id}`, `look ${k.id}`)),
    h("dl", { class: "kv small" },
      h("dt", {}, "settings"), h("dd", {}, settingsView(k.settings)),
      k.negative ? [h("dt", {}, "negative"), h("dd", {}, promptView(k.negative))] : null,
      h("dt", {}, "from"), h("dd", {}, k.source || "")),
    arr(k.problems).length ? h("ul", { class: "lib-plain small amber" }, k.problems.map((x) => h("li", {}, x))) : null,
    h("div", { class: "row wrap" }, button("Remove", { small: true, kind: "small ghost", onClick: () => remove() })),
    out);
}

/** The world's looks, and the ways to start one. */
export function looksSection(ctx, looks, { href, model }) {
  return h("div", { class: "section", dataset: { item: "section:looks" } },
    h("div", { class: "section-head" }, h("h2", { class: "section-title" }, "Looks"), h("span", { class: "count" }, looks.length),
      h("div", { class: "row right" }, button("Open a recipe as a look", { small: true, onClick: () => openRecipes(ctx, model, href) }))),
    h("p", { class: "small muted as-lede" }, "A look is a saved recipe for pictures made on this PC: the Krea build, the LoRAs with their strengths, the sampler settings, the size. It has no prompt and no seed; those belong to each picture."),
    looks.length ? h("div", { class: "as-list" }, looks.map((k) => lookCard(ctx, k, { model }))) : emptyState("No looks yet. Open one of the recipes kept in ComfyUI to start one."));
}

/** Find a recipe of the ComfyUI workspace by name and save it as a look. The recipe itself is only read. */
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
      h("div", {}, `${r.name} is saved as look ${id}. `, h("a", { href: href("assets", `look:${id}`), on: { click: () => m.close() } }, "Open it")),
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
    if (!got.there) return void add(list, h("p", { class: "small amber" }, "The ComfyUI workspace's recipe folder was not found."));
    if (!got.recipes.length) return void add(list, h("p", { class: "small faint" }, "No Krea recipe has these words in its name."));
    add(list, got.recipes.map((r) => h("div", { class: "as-recipe" },
      h("div", {}, h("div", {}, r.name), h("div", { class: "small muted" }, settingsView(r.settings))),
      button("Open as a look", { small: true, onClick: () => open(r) }))),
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
