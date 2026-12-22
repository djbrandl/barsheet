// barsheet desk: the Pictures page inside Assets (#/p/<world>/f/<film>/assets/pictures): what is wanted and the library.
// This file holds what a picture says about how it was made, and the presses that work from it; the lists themselves are
// assets.js's, which shows this page for the addresses isPictures names.

import { h, add, clear, button } from "../ui.js";
import { ROUTE_WORDS, openSameLook } from "../forms.js";
import { runOp } from "../form.js";
import { openRun } from "../runs.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const PAGE = /^(pictures|section:(wanted|library)|wanted:.+)$/;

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
    m.by_run && !m.graph ? ["ComfyUI", "the file holds no graph, so ComfyUI cannot open it as a workflow"] : null,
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
