// barsheet: the Style section of Assets: the art style of the world's pictures and films, in words, with example pictures.
// A style starts from a show or an idea (Claude writes the words), from a picture (Gemini reads them off it) or is typed.
// The words are added to a picture's prompt by the server when it is sent or copied (styles.py); nothing here writes a prompt.

import { act, byAi, withIcon } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, button, moreMenu, field, errorText, modal, mediaThumb } from "./ui.js";
import { activityItem } from "./activity.js";
import { fieldForm, runOp } from "./form.js";
import { formDialog } from "./forms.js";
import { stateSays } from "./kinds.js";
import { titleOf } from "./names.js";
import { copyItem, removeItem } from "./things.js";
import { usedFor } from "./looks.js";
import { askDraft } from "./routines.js";
import { openDescribe } from "./describe.js";
import { ai } from "./models.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const ROUTINE = "style-words";
const idOf = (res, re) => (re.exec(arr(res && res.lines)[0]) || [])[1];
const own = (res) => ({ ...res, affected: [] });

// ----------------------------------------------------------------------------- which style is in use where
/** The menu that chooses the style of the world, a film ({film}) or a wanted picture ({ref}). `above`: what applies there
 * without a choice of its own; none for the world. A refusal goes to `out` and the menu goes back. */
function styleMenu(ctx, { styles, now, above, label, body = {}, out, model }) {
  const start = now || (above ? "same" : "none");
  const sel = h("select", { class: "select", attrs: { "aria-label": label } },
    above ? h("option", { value: "same" }, above) : null,
    arr(styles).map((k) => h("option", { value: k.id }, k.title)),
    h("option", { value: "none" }, "No style"));
  sel.value = start;
  sel.addEventListener("change", async () => {
    sel.disabled = true;
    const said = h("div", {});
    const res = await runOp(ctx.project, { op: "style.use", id: sel.value, ...body }, { host: said, model, view: () => null });
    sel.disabled = false;
    clear(out);
    if (!res) {
      sel.value = start;
      return void add(out, said);
    }
    return ctx.refreshAll().catch(() => {});
  });
  return sel;
}

/** The style of one wanted picture, or null in a world without styles. */
export function pictureStyle(ctx, e, { styles, out, model }) {
  if (e.kind !== "image" || !e.style || !arr(styles).length) return null;
  const s = e.style;
  const from = s.source === "film" ? "the film's" : "the world's";
  const above = e.parent ? "as the picture it starts from" : s.own ? "the film's or the world's" : s.now ? `${from}: ${s.now.title}` : `${from}: no style`;
  return h("div", { class: "as-made" }, field("Style", styleMenu(ctx, { styles, now: s.own, above, label: `Style of ${e.id}`, body: { ref: e.id }, out, model })),
    s.now && !s.now.words ? h("p", { class: "small warn" }, `The style ${s.now.title} has no words yet, so none are added.`) : null);
}

/** A wanted picture marked as a real design with no source picture: it is made from its words, or perhaps only the art style was meant. One press takes the
 * mark off and makes that name a style, which Claude puts into words. Null for any other picture. */
export function styleInstead(ctx, e, { styles, out, model }) {
  if (!e.to_make || e.kind !== "image" || !e.real || arr(e.real_refs).length) return null;
  let busy = false;
  const press = async () => {
    if (busy) return;
    busy = true;
    const quiet = { host: out, model, view: () => null };
    const there = arr(styles).find((k) => k.title === e.real);
    const res = there ? null : await runOp(ctx.project, { op: "style.add", title: e.real }, quiet);
    const id = there ? there.id : idOf(res, /^style (ST\d+) added/);
    const off = id && await runOp(ctx.project, { op: "ref.set", id: e.id, real: "" }, quiet);
    busy = false;
    if (!off) return;
    await ctx.refreshAll().catch(() => {});
    if (!there || !there.words) askDraft(ctx, ROUTINE, id);
  };
  return h("div", { class: "as-made" },
    h("p", { class: "small muted" }, `Marked as a design out of ${e.real} itself. It is made from its words.`),
    h("div", { class: "row wrap" }, button(act("write_ai", "I meant only the art style"), { small: true, kind: "small primary", title: `Takes the mark off and adds it as a style, which ${ai()} then writes`, onClick: press })));
}

// ----------------------------------------------------------------------------- a new style
const kinds = () => ({
  show: { title: "A style from a show or an idea", save: byAi(act("write_ai", `Have ${ai()} write it`)),
    lede: `Name a show, a film or an artist, or say what you have in mind. ${ai()} writes what the look consists of; the name itself stays out of the prompts.` },
  picture: { title: "A style from a picture", save: "Add it and read its style",
    lede: "Gemini puts the picture's art style into words and leaves out what it shows. You see what would go to Google first. The picture then goes along with every picture made in Gemini, as the style only." },
  own: { title: "A style in your own words", save: "Add the style", lede: "Say what an eye sees: medium, line, brushwork, light, colours." },
});

export function openNewStyle(ctx, how, { model, dropBox }) {
  const K = kinds()[how];
  const name = h("input", { class: "input", type: "text", maxlength: "120" });
  const text = h("textarea", { class: "input", rows: how === "own" ? 6 : 3 });
  const picked = h("div", { class: "small", attrs: { role: "status" } });
  const out = h("div", { class: "fm-out" });
  let file = null;
  let rid = null; // the picture is in the library already: a second press adds it no second time
  let busy = false;
  const problem = (words) => add(clear(out), h("div", { class: "hint red", attrs: { role: "alert" } }, words));
  const drop = how === "picture" ? dropBox("image", (f) => { if (f) { file = f; rid = null; picked.textContent = f.name; } }) : null;

  async function save() {
    if (busy) return;
    const title = name.value.trim();
    if (!title) return void problem("Give it a name.");
    if (how === "picture" && !file) return void problem("Choose the picture first.");
    if (how === "own" && !text.value.trim()) return void problem("Write the style in words.");
    busy = true;
    go.setAttribute("aria-disabled", "true");
    clear(out);
    try {
      if (file && !rid) {
        const up = await api.uploadBeside(ctx.project, file);
        const res = await runOp(ctx.project, { op: "ref.add", file: up.file.path, tags: ["style"], about: `Example of the art style ${title}` }, { host: out, model, view: () => null });
        rid = idOf(res, /^library (r\d+) added/);
      }
      if (!file || rid) {
        const typed = text.value.trim();
        const res = await runOp(ctx.project, { op: "style.add", title, ...(how === "own" ? { words: typed } : typed ? { note: typed } : {}), ...(rid ? { refs: [rid] } : {}) }, { host: out, model, view: () => null });
        const id = idOf(res, /^style (ST\d+) added/);
        if (id) {
          m.close();
          await ctx.refreshAll().catch(() => {});
          if (how === "show") askDraft(ctx, ROUTINE, id);
          if (how === "picture") openDescribe(ctx, "style", id);
        }
      }
    } catch (e) {
      problem(errorText(e));
    }
    busy = false;
    go.removeAttribute("aria-disabled");
  }

  const go = button(withIcon(K.save, "add"), { kind: "primary", onClick: save });
  if (ctx.dialogOpened) ctx.dialogOpened();
  const m = modal({
    title: K.title, onClose: () => { if (ctx.dialogClosed) ctx.dialogClosed(); },
    body: h("div", { class: "fm-dialog as-newstyle" }, h("p", { class: "small muted" }, K.lede), field("Name", name), drop, picked,
      field(how === "own" ? "The style in words" : how === "show" ? "What you want from it (optional)" : "A note (optional)", text), out, h("div", { class: "row" }, go)),
  });
  name.focus();
}

// ----------------------------------------------------------------------------- a style that is there
function openStyleForm(ctx, id) {
  return formDialog(ctx, "Edit the style", {
    review: false,
    build: (data, again, close, added) => {
      const k = arr(data.model.styles).find((x) => x.id === id);
      if (!k) return { el: h("p", { class: "red" }, "This style is not there any more.") };
      const pictures = () => arr(data.model.library).filter((x) => x.kind === "image" && !x.to_make).map((x) => [x.id, `${x.id} ${x.about || (x.path || "").split("/").pop()}`]);
      const form = fieldForm({
        project: ctx.project, op: "style.set", fixed: { id }, model: data.model,
        fields: [
          { key: "title", kind: "text", says: ["name"] },
          { key: "words", kind: "area", rows: 7, hint: "What an eye sees: medium, line, brushwork, light, colours. No person, place or story: they would be in every picture. Pictures already made stay as they are.", says: ["words"] },
          { key: "note", kind: "text", hint: `For you and ${ai()}; it is in no prompt.` },
          { key: "refs", kind: "checks", options: pictures, empty: "No pictures in the library yet.", hint: "They go along, as the style only, with every picture made in Gemini. One or two are enough." }],
        values: { title: k.title, words: k.words || "", note: k.note || "", refs: arr(k.refs) },
        onSaved: async (res) => { added(own(res), { said: "The style is saved." }); await ctx.refreshAll().catch(() => {}); },
      });
      return { el: form.el };
    },
  });
}

function styleCard(ctx, k, { href, library }) {
  const shown = arr(k.refs).map((id) => library.find((x) => x.id === id)).filter((x) => x && x.file && x.file.exists);
  const claude = [k.words ? `Have ${ai()} write it again` : `Have ${ai()} write it`, () => askDraft(ctx, ROUTINE, k.id)];
  const gemini = shown.length ? [k.words ? "Have Gemini read it off the picture again" : "Have Gemini read it off the picture", () => openDescribe(ctx, "style", k.id)] : null;
  const lead = k.words ? null : gemini || claude;
  const key = `style:${k.id}`;
  const again = `${k.title} (copy)`;
  return h("div", { class: "as-item", dataset: { item: key } },
    h("div", { class: "row wrap as-item-head" },
      h("span", { class: "card-title" }, k.title || ""),
      stateSays(key),
      usedFor(k) ? h("span", { class: "small muted" }, `for ${usedFor(k)}`) : null,
      h("span", { class: "spacer" }),
      button(act("write"), { small: true, title: `Edit the style ${k.title}`, onClick: () => openStyleForm(ctx, k.id) }),
      moreMenu(`the style ${k.title}`, [lead === claude ? null : claude, lead === gemini ? null : gemini, activityItem(ctx, key, `the style ${k.title}`),
        copyItem(ctx, { op: "style.add", title: again, words: k.words || "", note: k.note || "", refs: arr(k.refs) }, null, again),
        removeItem(ctx, "style", key, { op: "style.remove", id: k.id }, null, " Pictures already made stay as they are.")].filter(Boolean))),
    h("div", { class: "row as-parent" }, shown.map((x) => h("a", { href: href("assets", `library:${x.id}`), title: `${titleOf(`library:${x.id}`)}, an example picture` }, mediaThumb(x.file))),
      h("div", {}, k.words ? h("p", { class: "as-style" }, k.words) : h("p", { class: "small warn" }, "No words yet: nothing is added to a prompt until there are."),
        k.note ? h("p", { class: "small faint" }, `From: ${k.note}`) : null,
        lead ? button(lead[0], { small: true, kind: "small primary", onClick: lead[1] }) : null)));
}

/** The world's styles, which one is in use, and the ways to start one. */
export function stylesSection(ctx, assets, { href, model }) {
  const out = h("div", { class: "fm-out" });
  const styles = arr(assets.styles);
  const use = assets.style_use || {};
  const films = arr(use.films);
  return h("div", { dataset: { item: "section:style" } },
    h("p", { class: "muted as-lede" }, "The art style of your pictures and films. It is added to every picture's prompt, and it takes the place of \"a real photograph\". Any one picture can have another style, or none."),
    styles.length ? h("div", { class: "as-lookuse" },
      field(films.length > 1 ? "In use in this world" : "In use", styleMenu(ctx, { styles, now: use.world, label: "The style in use", out, model })),
      films.length > 1 ? films.map((f) => field(f.title || f.id, styleMenu(ctx, { styles, now: f.style, above: "the world's", label: `Style of ${f.title || f.id}`, body: { film: f.id }, out, model }))) : null) : null,
    out,
    styles.length ? h("div", { class: "as-list" }, styles.map((k) => styleCard(ctx, k, { href, library: arr(assets.library) }))) : null);
}
