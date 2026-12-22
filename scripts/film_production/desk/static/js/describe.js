// barsheet: "Describe this picture" (E25), one dialog for a cast member's sheet, a place's plate and a library picture. Gemini
// puts the picture into words (the ordinary review panel: the upload is the press); the words stand beside the ones the entry
// has now, can be changed, and one press saves them as the entry's description, as its form would. Nothing is saved before.

import { api } from "./api.js";
import { h, add, clear, fmt, button, errorText, modal } from "./ui.js";
import { opAction } from "./form.js";
import { runPanel } from "./runs.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const LOOK_MS = 3000;
const WORDS_MAX = 600; // fp.py ABOUT_MAX

const KINDS = {
  cast: { what: "sheet", list: "cast", id: "name", op: "cast.set", file: "sheet_file" },
  location: { what: "plate", list: "locations", id: "name", op: "location.set", file: "plate_file" },
  library: { what: "picture", list: "library", id: "id", op: "ref.set", file: "file" },
};

/** Gemini's newest description of the picture as it is now, or null; and why the newest one cannot be used ("" when it can). */
export function described(reports) {
  const all = arr(reports).filter((r) => r.by === "gemini" && r.brief === "describe");
  const usable = (r) => r.verified && !r.stale && !!r.words;
  const last = all[all.length - 1];
  const why = !last || usable(last) ? ""
    : last.stale ? "The picture changed since Gemini described it, so that description is of another one. Have it described again."
      : !last.verified ? "Gemini answered, but its answer does not show that it opened the picture, so its words are not offered. Have it described again."
        : "Gemini answered without a description in the form asked for. Its report is with the entry's reports. Have it described again.";
  return { read: all.findLast(usable) || null, why };
}

/** What a saved description leaves alone on a design that is real ("" for one that is not). */
export const standing = (name, entry) => (entry.real ? `${name} is a real design, from ${entry.real}. Its source and its source pictures stay as they are; only the description changes.` : "");

export async function openDescribe(ctx, kind, name) {
  const K = KINDS[kind];
  const key = `${kind}:${name}`;
  const label = kind === "library" ? `Library ${name}` : name;
  const picture = h("div", {});
  const notes = h("p", { class: "small" });
  const now = h("div", { class: "small ds-now" });
  const why = h("div", { class: "small amber", attrs: { role: "status" } });
  const step = h("div", {});
  const S = { shown: "", panel: null, again: null, url: "" };

  function proposal(read) {
    const words = h("textarea", { class: "input", rows: 7, attrs: { "aria-label": "Gemini's description" } });
    words.value = read.words;
    const count = h("div", { class: "small muted" });
    const tell = () => { count.textContent = `${words.value.trim().length} of ${WORDS_MAX} characters`; count.classList.toggle("red", words.value.trim().length > WORDS_MAX); };
    words.addEventListener("input", tell);
    tell();
    const use = opAction({
      project: ctx.project, label: "Use these words", kind: "primary small",
      body: () => ({ op: K.op, [K.id]: name, about: words.value.trim() }),
      onDone: async () => { await ctx.refreshAll().catch(() => {}); await look(); },
    });
    add(step,
      h("div", { class: "small muted" }, `Written by Gemini${read.date ? `, ${fmt.datetime(read.date)}` : ""}. Change what you like; nothing is saved until the press.`),
      words, count, use.el,
      h("div", { class: "row" }, button("Describe it again", { small: true, kind: "small ghost", title: "Shows what would be uploaded first", onClick: () => { S.again = read.id; look(); } })));
  }

  async function look() {
    let entry;
    let found;
    try {
      const [model, d] = await Promise.all([api.model(ctx.project), api.reviews(ctx.project, key)]);
      entry = arr(model && model[K.list]).find((e) => e[K.id] === name);
      found = described(d.reports);
    } catch (e) {
      if (S.shown !== "error") { S.shown = "error"; add(clear(step), h("div", { class: "hint red" }, errorText(e))); }
      return;
    }
    if (m && !m.el.isConnected) return;
    if (!entry) { S.shown = "gone"; add(clear(step), h("div", { class: "hint red" }, `${label} is not there any more.`)); return; }
    const file = entry[K.file] || {};
    if ((file.url || "") !== S.url) {
      S.url = file.url || "";
      clear(picture);
      if (S.url) add(picture, h("img", { class: "ds-pic", src: S.url, alt: `${label}'s ${K.what}` }));
    }
    now.textContent = entry.about || "Nothing written about it yet.";
    now.classList.toggle("faint", !entry.about);
    notes.textContent = standing(label, entry);
    const read = found.read && found.read.id !== S.again ? found.read : null;
    if (why.textContent !== found.why) why.textContent = found.why;
    const shows = read ? read.id : "ask";
    if (shows === S.shown) return;
    S.shown = shows;
    if (S.panel) S.panel.stop();
    S.panel = null;
    clear(step);
    if (read) return void proposal(read);
    S.panel = runPanel(ctx, { kind: "review", item: key, brief: "describe" });
    add(step, h("p", { class: "small muted" }, `This uploads the ${K.what} to Google; Gemini writes what it shows. The words come back here to read first.`), S.panel.el);
  }

  let m = null;
  await look();
  m = modal({
    title: `Describe ${label}'s picture`, wide: true, onClose: () => { if (S.panel) S.panel.stop(); },
    body: [
      notes,
      h("div", { class: "ds" },
        h("div", {}, picture, h("div", { class: "fm-sub" }, "Its description now"), now),
        h("div", {}, h("div", { class: "fm-sub" }, "What Gemini writes of it"), why, step)),
    ],
  });
  const tick = async () => {
    if (!m.el.isConnected) return;
    if (!document.hidden) await look();
    setTimeout(tick, LOOK_MS);
  };
  setTimeout(tick, LOOK_MS);
}

/** The button that opens it. */
export const describeButton = (ctx, kind, name) => button("Describe this picture", { small: true, title: "Gemini puts it into words for the description: shows what is uploaded first", onClick: () => openDescribe(ctx, kind, name) });
