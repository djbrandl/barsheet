// barsheet: the art styles of a world's pictures and films, in words, with example pictures: the form of one, its pictures, and the board of all.
// A style starts from a show or an idea (Claude writes the words), from a picture (Gemini reads them off it) or is typed.
// The words are added to a picture's prompt by the server when it is sent or copied (styles.py); nothing here writes a prompt.

import { act } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, button, emptyState, field, modal, attempt, Told } from "./ui.js";
import { runOp } from "./form.js";
import { addForm, needed } from "./forms.js";
import { afterSave } from "./bar.js";
import { stateSays, fieldOf } from "./kinds.js";
import { props, plainHead } from "./thing.js";
import { titleOf, nameOf } from "./names.js";
import { usedFor } from "./looks.js";
import { askDraft } from "./routines.js";
import { openDescribe } from "./describe.js";
import { ai } from "./models.js";

const arr = (x) => (Array.isArray(x) ? x : []);
export const ROUTINE = "style-words";
const idOf = (res, re) => (re.exec(arr(res && res.lines)[0]) || [])[1];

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

/** The style of a picture that is still to be made, as a row of its form. It counts for this picture alone. */
export function styleRow(e, styles) {
  const s = e.style || {};
  const above = e.parent ? "As the picture it starts from" : s.own ? "The film's or the world's" : `${s.source === "film" ? "The film's" : "The world's"}: ${s.now ? s.now.title : "no style"}`;
  return { key: "style", kind: "select", value: s.own || "same", options: [["same", above], ...arr(styles).map((k) => [k.id, k.title]), ["none", "No style"]], body: (v) => ({ op: "style.use", id: v, ref: e.id }) };
}

/** Whether only the art style of a real design may be meant: it is marked as one and has no source picture. */
export const styleMeant = (e) => Boolean(e.to_make && e.kind === "image" && e.real && !arr(e.real_refs).length);

/** Takes the mark of a real design off a picture and makes that name a style, which the AI then puts into words. */
export async function onlyStyle(ctx, e, { styles, out, model }) {
  const quiet = { host: out, model, view: () => null };
  const there = arr(styles).find((k) => k.title === e.real);
  const res = there ? null : await runOp(ctx.project, { op: "style.add", title: e.real }, quiet);
  const id = there ? there.id : idOf(res, /^style (ST\d+) added/);
  const off = id && await runOp(ctx.project, { op: "ref.set", id: e.id, real: "" }, quiet);
  if (!off) return;
  await ctx.refreshAll().catch(() => {});
  if (!there || !there.words) askDraft(ctx, ROUTINE, id);
}

// ----------------------------------------------------------------------------- pictures that something is made after
/** The pictures a thing is made after, at the right of its form: one goes on or off at once, with Undo; it stays in the library either way.
    ids: those it has; set(id, on): the op that puts one on or takes it off, whatever else is there by then; off: why none can be attached now; lede: what they do. */
export function pictureRefs(ctx, { title, lede, ids, library, href, set, off = "", skip = null }) {
  const put = async (id, on, said) => {
    const res = await attempt(() => api.set(ctx.project, set(id, on)));
    if (res) afterSave(ctx, res, said);
    await ctx.refreshAll().catch(() => {});
  };
  const called = (id) => nameOf(`library:${id}`, id);
  const free = arr(library).filter((x) => x.kind === "image" && !x.to_make && x.file && x.file.exists && x.id !== skip && !ids.includes(x.id));
  const why = off || (free.length ? "" : "There is no other picture in the library.");
  const pick = () => {
    if (ctx.dialogOpened) ctx.dialogOpened();
    const m = modal({ title: `${act("attach").words}: ${title.toLowerCase()}`, wide: true, onClose: () => { if (ctx.dialogClosed) ctx.dialogClosed(); }, actions: [{ label: act("cancel"), kind: "ghost" }],
      body: h("div", { class: "sent choose" }, free.map((x) => h("button", { type: "button", class: "sent-pick", dataset: { pick: x.id }, on: { click: () => { m.close(); put(x.id, true, `Attached: ${called(x.id)}.`); } } }, h("img", { src: x.file.url, alt: "", loading: "lazy" }), h("span", {}, called(x.id))))) });
  };
  return h("div", { dataset: { refs: title } }, h("h2", {}, title), lede ? h("p", { class: "small muted" }, lede) : null,
    ids.length ? h("ul", { class: "tk-refs" }, ids.map((id) => {
      const x = arr(library).find((y) => y.id === id);
      const there = x && x.file && x.file.exists;
      return h("li", {}, there ? h("a", { class: "tk-thumb", href: href("assets", `library:${id}`), title: "Opens its page" }, h("img", { src: x.file.url, alt: "", loading: "lazy" })) : h("span", { class: "faint small" }, "not on disk"),
        h("div", { class: "tk-ref" }, h("a", { href: href("assets", `library:${id}`) }, x ? called(id) : id)),
        button(act("detach"), { small: true, kind: "ghost", title: `Takes ${called(id)} off. It stays in the library.`, onClick: () => put(id, false, `Removed here: ${called(id)}. It stays in the library.`) }));
    })) : h("p", { class: "muted" }, "None attached."),
    h("div", { class: "row wrap" }, button(act("attach"), { small: true, disabled: Boolean(why), title: why, onClick: pick })));
}

// ----------------------------------------------------------------------------- a new style
const WAYS = () => ({
  show: { says: `A show, a film, an artist or an idea: ${ai()} writes the words`, name: "Its name", text: "What you want from it", hint: "You may leave it empty. The name itself stays out of the prompts." },
  picture: { says: "A picture: Gemini reads the words off it", name: "Its name", text: "A note", hint: "You may leave it empty. You see what would go to Google first." },
  own: { says: "My own words", name: "Its name", text: "The style in words", hint: "What an eye sees: medium, line, brushwork, light, colours." },
});

/** Add a style: from a show or an idea, from a picture, or in one's own words. onAdded(id): once it is there. */
export function openAddStyle(ctx, { dropBox, onAdded }) {
  const label = act("add_style");
  const ways = WAYS();
  const how = h("select", { class: "select" }, Object.entries(ways).map(([k, w]) => h("option", { value: k }, w.says)));
  how.value = "show";
  const name = h("input", { class: "input", type: "text", attrs: { maxlength: "120" } });
  const text = h("textarea", { class: "textarea", rows: 4 });
  const picked = h("div", { class: "small", attrs: { role: "status" } });
  let file = null;
  let rid = null; // the picture is in the library already: a second press adds it no second time
  const drop = h("div", {}, dropBox("image", (f) => { if (f) { file = f; rid = null; picked.textContent = f.name; } }), picked);
  const words = h("div", {});
  const sync = () => {
    drop.hidden = how.value !== "picture";
    add(clear(words), field(ways[how.value].text, text, ways[how.value].hint));
  };
  how.addEventListener("change", sync);
  sync();
  const m = addForm(ctx, { title: label.words, label, body: [field("Start from", how), field(fieldOf("style", "title").label, name), drop, words],
    send: async () => {
      const way = how.value;
      const title = needed(name, "Give it a name first.");
      if (way === "picture" && !file) throw new Told("Choose the picture first.");
      const typed = way === "own" ? needed(text, "Write the style in words first.") : text.value.trim();
      if (way === "picture" && !rid) {
        const up = await api.uploadBeside(ctx.project, file);
        rid = idOf(await api.set(ctx.project, { op: "ref.add", file: up.file.path, tags: ["style"], about: `Example of the art style ${title}` }), /^library (r\d+) added/);
      }
      const res = await api.set(ctx.project, { op: "style.add", title, ...(way === "own" ? { words: typed } : typed ? { note: typed } : {}), ...(way === "picture" ? { refs: [rid] } : {}) });
      const id = idOf(res, /^style (ST\d+) added/);
      return async () => {
        await ctx.refreshAll().catch(() => {});
        if (onAdded) onAdded(id, res);
        if (way === "show") askDraft(ctx, ROUTINE, id);
        if (way === "picture") openDescribe(ctx, "style", id);
      };
    } });
  name.focus();
  return m;
}

// ----------------------------------------------------------------------------- one style, and the board of all
/** Every property of a style, one form. */
export function styleForm(ctx, k, x) {
  const row = (key, kind, more = {}) => ({ key, kind, value: k[key] || "", body: (v) => ({ op: "style.set", id: k.id, [key]: v }), ...more });
  return h("div", {}, plainHead(k.title || "", `style:${k.id}`), props(ctx, `style:${k.id}`, [
    row("title", "text", { parse: (v) => { if (!v) throw new Error("It needs a name."); return v; } }), row("words", "area"), row("note", "text")], x.F),
  h("p", { class: "small muted" }, `The words say what an eye sees: medium, line, brushwork, light, colours. No person, place or story: they would be in every picture. The inspiration is for you and ${ai()} and is in no prompt. Pictures already made stay as they are.`),
  k.words ? null : h("p", { class: "small warn" }, "It has no words yet: nothing is added to a prompt until there are."));
}

function styleCard(k, { href, library }) {
  const key = `style:${k.id}`;
  const shown = arr(k.refs).map((id) => library.find((x) => x.id === id)).filter((x) => x && x.file && x.file.exists);
  return h("div", { class: "as-item", dataset: { item: key } },
    h("div", { class: "row wrap as-item-head" }, h("a", { class: "card-title", href: href("assets", key) }, k.title || titleOf(key)), stateSays(key),
      usedFor(k) ? h("span", { class: "small muted" }, `for ${usedFor(k)}`) : null),
    h("div", { class: "row as-parent" }, shown.slice(0, 1).map((x) => h("a", { class: "tk-thumb", href: href("assets", key) }, h("img", { src: x.file.url, alt: "", loading: "lazy" }))),
      h("p", { class: "as-style" }, k.words || h("span", { class: "warn small" }, "No words yet."))));
}

/** The world's styles, each leading to its page, and which one is in use where. */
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
    styles.length ? h("div", { class: "as-list" }, styles.map((k) => styleCard(k, { href, library: arr(assets.library) }))) : emptyState("No styles yet. Without one, pictures are asked for as real photographs."));
}
