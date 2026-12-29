// barsheet: "Describe this picture" (E25), one dialog for a cast member's sheet, a place's plate and a library picture. Gemini
// puts the picture into words, or, for a style, the art style of its example picture (the ordinary review panel: its press is what uploads); the words stand beside the ones the entry
// has now and can be changed; one press saves them in their place, as the entry's form would, closes, and offers Undo.

import { act } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, fmt, button, errorText, modal, toast, Told } from "./ui.js";
import { refusalView } from "./form.js";
import { reviewPanel } from "./reviewpanel.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const LOOK_MS = 3000;
const UNDO_MS = 12000;
const WORDS_MAX = 600; // fp.py ABOUT_MAX

const KINDS = {
  cast: { what: "sheet", list: "cast", id: "name", op: "cast.set", file: "sheet_file", max: 3000 }, // fp.py LOOK_MAX
  location: { what: "plate", list: "locations", id: "name", op: "location.set", file: "plate_file", max: 3000 },
  prop: { what: "picture", list: "props", id: "name", op: "prop.set", file: "picture_file", max: 3000 },
  library: { what: "picture", list: "library", id: "id", op: "ref.set", file: "file" },
  style: { what: "example picture", list: "styles", id: "id", op: "style.set", field: "words", brief: "style", max: 900 }, // styles.py WORDS_MAX
};

/** Gemini's newest description of the picture as it is now, or null; and why the newest one cannot be used ("" when it can). */
export function described(reports, brief = "describe") {
  const all = arr(reports).filter((r) => r.by === "gemini" && r.brief === brief);
  const usable = (r) => r.verified && !r.stale && !!r.words;
  const last = all[all.length - 1];
  const why = !last || usable(last) ? ""
    : last.stale ? "The picture changed since Gemini described it, so that description is of another one."
      : !last.verified ? "Gemini answered, but nothing shows that it opened the picture, so its words are not offered."
        : "Gemini answered, but without a description that can be used here. Its report is with the entry's reports.";
  return { read: all.findLast(usable) || null, why };
}

/** What a saved description leaves alone on a design that is real ("" for one that is not). */
export const standing = (name, entry) => (entry.real ? `${name} is a real design, from ${entry.real}. Its source and its source pictures stay as they are; only the description changes.` : "");

/** What the press will do with these words, and whether it can: {words, hold}. */
export function fits(text, now, most = WORDS_MAX) {
  const n = asKept(text).length;
  if (!n) return { words: "There are no words to save.", hold: true };
  if (n > most) return { words: `Too long to save: take out ${n - most} ${n - most === 1 ? "character" : "characters"}.`, hold: true };
  return { words: now ? "They replace the words it has now. Undo puts those back." : "Nothing is written yet, so they are the first. Undo takes them off again.", hold: false };
}

const asKept = (text) => String(text || "").trim().replace(/\s+/g, " "); // as fp keeps it

/** Put back what the save changed, by the same revert the entry's Activity has; not over words written since. words: the save's. */
async function undo(ctx, { n, words, label, about }) {
  try {
    const p = await api.revertPreview(ctx.project, n);
    if (arr(p.refused).length) return void toast(p.refused.join(" "), "error");
    if (asKept(await about()) !== asKept(words)) { // read after the preview: a save after this read makes the revert refuse
      return void toast(`${label}: the description was changed again since, so it stays as it is now. Its Activity has the earlier words.`, "error");
    }
    await api.set(ctx.project, { op: "change.revert", n, seen: p.seen });
    toast(`${label}: the description is as it was before.`);
    await ctx.refreshAll();
  } catch (e) {
    toast(errorText(e), "error");
  }
}

export async function openDescribe(ctx, kind, name) {
  const K = KINDS[kind];
  const isStyle = kind === "style";
  const at = K.field || "about"; // where its words are kept
  let key = `${kind}:${name}`; // a style's is its example picture's, once it is read
  let label = kind === "library" ? `Library ${name}` : isStyle ? "The style" : name;
  const picture = h("div", {});
  const notes = h("p", { class: "small" });
  const now = h("div", { class: "small ds-now" });
  const why = h("div", { class: "small warn", attrs: { role: "status" } });
  const step = h("div", {});
  const lost = h("div", { class: "small warn", attrs: { role: "status" } });
  const S = { shown: "", panel: null, again: null, url: "", about: "", tell: null, busy: false };

  async function use(words, out) {
    if (S.busy || fits(words.value, S.about, K.max).hold) return;
    S.busy = true;
    try {
      const saved = words.value.trim();
      const done = await api.set(ctx.project, { op: K.op, [K.id]: name, [at]: saved });
      m.close();
      const n = done.change && done.change.n; // the change this save made
      const about = async () => (arr((await api.model(ctx.project))[K.list]).find((e) => e[K.id] === name) || {})[at];
      const host = document.createElement("span");
      add(host, `${label}: ${isStyle ? "its words are" : "the description is"} saved. `);
      if (n) host.appendChild(button(act("undo"), { small: true, onClick: () => { host.closest(".toast")?.remove(); undo(ctx, { n, words: saved, label, about }); } }));
      toast(host, "info", UNDO_MS);
      await ctx.refreshAll().catch(() => {});
    } catch (e) {
      add(clear(out), refusalView(e));
    }
    S.busy = false;
  }

  function proposal(read) {
    const words = h("textarea", { class: "input", rows: 7, attrs: { "aria-label": "Gemini's description" } });
    words.value = read.words;
    const out = h("div", {});
    const said = h("div", { class: "small", attrs: { role: "status" } });
    const go = button(act("accept", "Use These Words"), { kind: "primary small", onClick: () => use(words, out) });
    S.tell = () => {
      const f = fits(words.value, S.about, K.max);
      if (said.textContent !== f.words) said.textContent = f.words;
      said.classList.toggle("warn", f.hold);
      said.classList.toggle("muted", !f.hold);
      go.disabled = f.hold;
    };
    words.addEventListener("input", S.tell);
    S.tell();
    add(step,
      h("div", { class: "small muted" }, `Written by Gemini${read.date ? `, ${fmt.datetime(read.date)}` : ""}. Change what you like.`),
      words, said, h("div", { class: "row wrap" }, go,
        button(act("describe", "Have It Described Again"), { small: true, kind: "small ghost", title: "Lists what would go first", onClick: () => { S.again = read.id; look(); } })), out);
  }

  async function look() {
    let entry;
    let found;
    try {
      const reading = api.model(ctx.project);
      const find = (model, list, id) => arr(model && model[list]).find((e) => e.id === id);
      if (isStyle) {
        const k = find(await reading, "styles", name);
        const shown = k && find(await reading, "library", arr(k.refs)[0]);
        entry = k && { ...k, picture: shown && shown.file };
        if (k) [key, label] = [`library:${arr(k.refs)[0]}`, `The style ${k.title}`];
        if (k && !shown) throw new Told("The style has no example picture. Attach, on the style's page, adds one.");
      }
      const [model, d] = await Promise.all([reading, api.reviews(ctx.project, key)]);
      if (!isStyle) entry = arr(model && model[K.list]).find((e) => e[K.id] === name);
      found = described(d.reports, K.brief);
    } catch (e) {
      lost.textContent = `${errorText(e)} It is tried again every few seconds; what you have written here stays.`;
      return;
    }
    lost.textContent = "";
    if (m && !m.el.isConnected) return;
    if (!entry) { S.shown = "gone"; add(clear(step), h("div", { class: "hint red" }, `${label} is not there any more.`)); return; }
    const file = (isStyle ? entry.picture : entry[K.file]) || {};
    if ((file.url || "") !== S.url) {
      S.url = file.url || "";
      clear(picture);
      if (S.url) add(picture, h("img", { class: "ds-pic", src: S.url, alt: `${label}'s ${K.what}` }));
    }
    S.about = entry[at] || "";
    now.textContent = S.about || "Nothing written about it yet.";
    now.classList.toggle("faint", !S.about);
    notes.textContent = standing(label, entry);
    const read = found.read && found.read.id !== S.again ? found.read : null;
    if (why.textContent !== found.why) why.textContent = found.why;
    const shows = read ? read.id : "ask";
    if (shows === S.shown) return void (read && S.tell && S.tell());
    S.shown = shows;
    if (S.panel) S.panel.stop();
    S.panel = null;
    S.tell = null;
    clear(step);
    if (read) return void proposal(read);
    S.panel = reviewPanel(ctx, { item: key, brief: K.brief || "describe", label: isStyle ? "the picture" : kind === "library" ? `the picture ${name}` : `${name}'s ${K.what}` });
    add(step, S.panel.el);
  }

  let m = null;
  await look();
  m = modal({
    title: isStyle ? label : `Describe ${kind === "library" ? `the picture ${name}` : `${name}'s ${K.what}`}`, wide: true, onClose: () => { if (S.panel) S.panel.stop(); },
    body: [
      notes,
      h("div", { class: "ds" },
        h("div", {}, picture, h("div", { class: "fm-sub" }, isStyle ? "Its words now" : "Its description now"), now),
        h("div", {}, h("div", { class: "fm-sub" }, "In Gemini's words"), why, lost, step)),
    ],
  });
  const tick = async () => {
    if (!m.el.isConnected) return;
    if (!document.hidden) await look();
    setTimeout(tick, LOOK_MS);
  };
  setTimeout(tick, LOOK_MS);
}

/** Its row in the item's More. */
export const describeItem = (ctx, kind, name) => [act("describe"), () => openDescribe(ctx, kind, name)];
