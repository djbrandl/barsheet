// barsheet desk: making the pictures a world still wants. The one press for a cast member or place without its picture,
// the pictures made to choose from, and a new look from a picture that is there. What each press does is the server's
// (scripts/film_production/pictures.py); assets.js and views/pictures.js show these blocks in their rows.

import { api } from "./api.js";
import { h, clear, button, moreMenu, toast, mediaThumb, openFile, errorText } from "./ui.js";
import { runOp, fieldForm } from "./form.js";
import { formDialog } from "./forms.js";
import { openRun, reviewItem } from "./runs.js";
import { toastUndo } from "./activity.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const MANY = 4;
const ONE = "Makes it now, on this PC. You can stop it while it runs.";
const SEVERAL = `Make ${MANY} to choose from`; // one after another; they keep the one they like
const HAND = "nano-banana-3"; // the route of a picture made by hand in Google's app
const num = (id) => `no. ${parseInt(String(id).slice(1), 10)}`; // c02 as the page says it
const itemOf = (res) => ((res && res.change && res.change.item) || "").replace(/^library:/, "");
const madeOf = (lines) => (/^library (r\d+) /.exec(arr(lines)[0] || "") || [])[1];

/** Copy words to the clipboard; whether the browser did. */
async function copied(words) {
  try {
    await navigator.clipboard.writeText(words);
    return true;
  } catch {
    return false;
  }
}

/** What stands beside a by-hand press: that words of the session notes are left out, or that it stays here. `copy`: the
 * server's {words, said} of what may go to Google's app. */
export const copySaid = (copy) => arr(copy && copy.said).map((x) => h("p", { class: "small muted" }, x));

/** Lay out a by-hand picture's references, open their folder, and say what happened. prompt: the one on record; `copy`: what
 * is copied of it. */
async function openByHand(ctx, id, prompt, copy) {
  if (!copy || !copy.words) return void toast(arr(copy && copy.said)[0] || "There is nothing to copy yet.", "info");
  const there = await copied(copy.words); // first, while the press still counts for the browser
  try {
    const r = await api.handPrepare(ctx.project, { id, prompt });
    const n = arr(r.references).length;
    toast([there ? `The prompt of ${id} is copied.` : `The browser would not copy the prompt of ${id}: it stands in by_hand/${id}/prompt.txt.`,
      n ? `${r.opened ? "The folder is open" : `The folder ${r.folder} could not be opened`}, with ${n === 1 ? "1 reference" : `${n} references`}.` : ""].filter(Boolean).join(" "), there ? "ok" : "info");
  } catch (e) {
    toast(errorText(e), "error");
  }
}

/** Every press that makes pictures on this PC. `mark`: the server's mark of what the page showed of it; when it would make
    something else by now, what that is is shown first. The dialog closes by itself when all is made, and a line says so. */
export const start = (ctx, id, label, mark, more = {}) => openRun(ctx, { kind: "still", item: id, press: true, label, mark, ...more,
  told: (run) => {
    if (run.n) toast(run.outcome, "ok"); // one of several is undone by not keeping it
    else toastUndo(ctx, run.outcome, { item: `library:${id}`, label });
    ctx.refreshAll().catch(() => {});
  } });

/** What a run's panel does when it is closed: go to the entry it was for, unless the director went elsewhere meanwhile. */
function thenTo(ctx, to) {
  const from = location.hash;
  return () => { if (location.hash === from) ctx.navigate(to); };
}

/**
 * The press for a cast member (kind cast) or place (location) that has no picture: it makes the wanted entry with the prompt
 * its own words give, and then the picture; a real design goes to the by-hand press. Null when nothing is written about it.
 */
export function makeMissing(ctx, kind, x, { model, out, href }) {
  const m = x.make;
  if (!m || !m.prompt || x.state === "locked") return null;
  const what = kind === "cast" ? "sheet" : "plate";
  let busy = false;
  const press = (more) => async () => {
    if (busy) return;
    busy = true;
    if (m.by_hand) await copied(m.copy.words); // while the press still counts for the browser
    if (m.move && !(await runOp(ctx.project, { op: "picture.make", id: m.entry, route: HAND }, { host: out, model }))) return void (busy = false);
    let id = m.entry;
    if (!id) {
      const res = await runOp(ctx.project, { op: `${kind}.want`, name: x.name }, { host: out, model });
      id = res && madeOf(res.lines);
      if (id) clear(out);
    }
    busy = false;
    if (!id) return;
    if (m.by_hand) await openByHand(ctx, id, m.prompt, m.copy);
    else start(ctx, id, `${x.name}'s ${what}`, m.mark, more.n ? { ...more, closed: thenTo(ctx, href("assets", `library:${id}`)) } : more);
    ctx.refreshAll().catch(() => {});
  };
  if (m.by_hand) return h("div", { class: "row wrap" }, button("Make it by hand", { small: true, kind: "small primary", disabled: !m.copy.words, title: `${x.name} is a real design: the prompt is copied and a folder opens with its source pictures. Nothing is sent`, onClick: press() }), copySaid(m.copy));
  return h("div", { class: "row wrap" },
    button("Make it", { small: true, kind: "small primary", title: `${ONE} It becomes ${x.name}'s ${what}.`, onClick: press({}) }),
    moreMenu(`${x.name}'s ${what}`, [[SEVERAL, press({ n: MANY })]]));
}

/** The words a missing sheet or plate would be made from, folded. */
export const missingWords = (x) => (x.make && x.make.prompt
  ? h("details", { class: "small" }, h("summary", {}, "The prompt it is made with"), h("div", { class: "as-madewords" }, x.make.prompt)) : null);

/** Give a wanted entry the route or the prompt it lacks (picture.make); whether it is ready to be made. */
async function ready(ctx, e, route, { out, model }) {
  if (e.prompt && e.route === route) return true;
  const res = await runOp(ctx.project, { op: "picture.make", id: e.id, ...(e.route === route ? {} : { route }) }, { host: out, model });
  if (res) clear(out);
  return !!res;
}

/** The presses that make a wanted picture on this PC. */
export function makePresses(ctx, e, { out, model }) {
  const words = e.prompt || e.own_words;
  let busy = false;
  const press = (more) => async () => {
    if (busy) return;
    busy = true;
    const ok = await ready(ctx, e, "krea2", { out, model });
    busy = false;
    if (ok) start(ctx, e.id, e.about || e.id, e.mark, more);
    if (ok && !(e.prompt && e.route === "krea2")) ctx.refreshAll().catch(() => {});
  };
  const some = arr(e.candidates).some((c) => !c.removed); // then the next press is to keep one of them
  return h("div", { class: "row wrap" },
    button("Make it on this PC", { small: true, kind: some ? "small" : "small primary", disabled: !words, title: words ? ONE : "Nothing is written about it yet", onClick: press() }),
    words ? moreMenu(e.id, [[some ? `Make ${MANY} more to choose from` : SEVERAL, press({ n: MANY })]]) : null);
}

/** The by-hand press for an entry without a prompt: the words it copies are written on it first. */
export function handOwn(ctx, e, { out, model }) {
  let busy = false;
  return button("Copy prompt and open references", { small: true, disabled: !e.copy.words, title: "Copies the prompt above and opens a folder with its references. Nothing is sent.", onClick: async () => {
    if (busy) return;
    busy = true;
    await copied(e.copy.words);
    if (await ready(ctx, e, e.route, { out, model })) {
      await openByHand(ctx, e.id, e.own_words, e.copy);
      ctx.refreshAll().catch(() => {});
    }
    busy = false;
  } });
}

/** For a picture made by hand: the other route, which sends words only (or its parent picture, for a new look). */
export function handMore(ctx, e, { out, model }) {
  if (!(e.prompt || e.own_words) || e.by_hand_only) return null;
  return moreMenu(e.id, [["Make it on this PC instead", async () => {
    if (!(await ready(ctx, e, "krea2", { out, model }))) return;
    start(ctx, e.id, e.about || e.id, e.mark);
    ctx.refreshAll().catch(() => {});
  }]]);
}

/** What a wanted picture without a prompt would be sent with. */
export const ownWords = (e) => (e.prompt || !e.own_words ? null
  : h("div", {}, h("p", { class: "small muted" }, "No prompt written yet. The press writes this one, from what the world says:"), h("pre", { class: "as-prompt" }, e.own_words)));

/** A picture this PC would have to make up: why, and the press that puts it with the pictures made by hand. */
export function handOnly(ctx, e, { out, model }) {
  let busy = false;
  return h("div", { class: "as-made" }, h("p", { class: "small" }, e.by_hand_only),
    h("div", { class: "row wrap" }, button("Make it by hand", { small: true, kind: "small primary", disabled: !e.copy.words, title: "Copies the prompt and opens a folder with its source pictures. Nothing is sent.", onClick: async () => {
      if (busy) return;
      busy = true;
      await copied(e.copy.words);
      if (await ready(ctx, e, HAND, { out, model })) {
        await openByHand(ctx, e.id, e.prompt || e.own_words, e.copy);
        ctx.refreshAll().catch(() => {});
      }
      busy = false;
    } })), copySaid(e.copy));
}

/** The new looks made from a picture, by their change; `from(parent)`: whether one comes from it. */
export function newLooks(library, from, { href }) {
  const rows = arr(library).filter((e) => e.parent && from(e.parent));
  return rows.length ? h("p", { class: "small" }, h("span", { class: "muted" }, rows.length === 1 ? "New look: " : "New looks: "),
    rows.map((e, i) => [i ? "; " : "", h("a", { href: href("assets", `library:${e.id}`) }, e.parent.change || e.id), e.wanted ? h("span", { class: "muted" }, " (not made yet)") : null])) : null;
}

/** On a cast member's or place's card: the other pictures that were made for its sheet or plate, when there are. */
export function othersFor(library, file, { href }) {
  const e = arr(library).find((x) => !x.wanted && file && x.path === file.path);
  const n = e ? arr(e.candidates).filter((c) => !c.removed && !c.in_use).length : 0;
  return n && !e.stays ? h("p", { class: "small" }, h("a", { href: href("assets", `library:${e.id}`) }, `${n} ${n === 1 ? "other" : "others"} to choose from`)) : null;
}

/** For the picture of a new look: the press that makes it the sheet of the cast member whose sheet it came from. */
function useAsSheet(ctx, e, { out, model }) {
  const p = e.parent;
  const name = p.sheet_of;
  if (!name || e.wanted || p.gone || !e.file || !e.file.exists) return null;
  if (p.in_use) return h("div", { class: "small muted" }, `It is ${name}'s sheet now.`);
  if (p.locked) return h("div", { class: "small muted" }, `${name} is locked, so the sheet stays as it is.`);
  let busy = false;
  return button(`Use it as ${name}'s sheet`, { small: true, kind: "small primary", onClick: async () => {
    if (busy) return;
    busy = true;
    const res = await runOp(ctx.project, { op: "cast.set", name, sheet: e.path }, { host: out, model });
    busy = false;
    if (!res) return;
    toastUndo(ctx, `${name}'s sheet is this picture now.`, { n: res.change.n });
    await ctx.refreshAll().catch(() => {});
  } });
}

/** What an entry's picture becomes, and whose change it is. */
export function madeFor(ctx, e, { href, model }) {
  const out = h("div", { class: "fm-out" });
  const [kind, name] = e.fills ? [e.fills.slice(0, e.fills.indexOf(":")), e.fills.slice(e.fills.indexOf(":") + 1)] : [];
  const what = kind === "cast" ? "sheet" : "plate";
  const p = e.parent;
  return [
    e.wanted && name ? h("p", { class: "small muted" }, e.taken ? `${name} has a ${what} already, so this one goes to the library only.` : `It becomes ${name}'s ${what}.`) : null,
    p ? h("div", { class: "row as-parent" },
      p.file && p.file.exists ? mediaThumb(p.file, { onClick: () => openFile(p.file) }) : null,
      h("div", { class: "small" }, h("div", {}, h("span", { class: "muted" }, "A new look from "), h("a", { href: href("assets", p.of) }, p.sheet_of ? `${p.sheet_of}'s sheet` : String(p.of).replace("library:", ""))), h("div", {}, p.change || ""), useAsSheet(ctx, e, { out, model }), out)) : null];
}

/** The pictures made to choose from: side by side on a wanted entry, folded on one that has its picture. */
export function choices(ctx, e, { model, discuss }) {
  const all = arr(e.candidates);
  if (!all.length) return null;
  const out = h("div", { class: "fm-out" });
  const files = (rows) => rows.map((c) => c.file).filter((f) => f && f.exists);
  let busy = false;
  const act = (op, c) => async () => {
    if (busy) return;
    busy = true;
    const res = await runOp(ctx.project, { op: `picture.${op}`, id: e.id, pick: c.id }, { host: out, model });
    busy = false;
    if (!res) return;
    toastUndo(ctx, `${num(c.id).replace("no", "No")} is ${{ keep: "in use now", remove: "removed; its file stays", restore: "back" }[op]}.`, { n: res.change.n });
    await ctx.refreshAll().catch(() => {});
  };
  const cell = (c, rows) => {
    const there = !!c.file && c.file.exists;
    const presses = c.in_use ? [h("span", { class: "pill" }, "In use")]
      : e.stays ? []
      : c.removed ? [button("Put back", { small: true, onClick: act("restore", c) })]
      : [button(e.wanted ? "Keep" : "Use this one instead", { small: true, disabled: !there, onClick: act("keep", c) }),
        moreMenu(num(c.id), [
          e.wanted && c.like && there ? ["More like this", () => start(ctx, e.id, `more like ${num(c.id)}`, c.mark, { n: MANY, like: c.id })] : null,
          there ? reviewItem(ctx, `library:${e.id}`, `${num(c.id)} for ${e.id}`, c.file.path) : null,
          ["Remove", act("remove", c)]])];
    return h("div", { class: "as-choice", dataset: { pick: c.id } },
      mediaThumb(c.file || { exists: false, kind: "image", name: c.id }, { shape: "as-choice-thumb", onClick: there ? () => openFile(c.file, ctx.project, files(rows), { discuss }) : undefined }),
      h("div", { class: "small", title: c.seed === null || c.seed === undefined ? "" : `seed ${c.seed}` }, num(c.id).replace("no", "No"), c.label ? `: ${c.label}` : "", c.from ? h("span", { class: "muted" }, `, made from ${num(c.from)}`) : null),
      h("div", { class: "row wrap" }, presses));
  };
  const grid = (rows) => h("div", { class: "as-choices" }, rows.map((c) => cell(c, rows)));
  const open = all.filter((c) => !c.removed || c.in_use).sort((a, b) => !!b.in_use - !!a.in_use); // the one in use first
  const others = open.filter((c) => !c.in_use).length;
  const off = all.filter((c) => c.removed && !c.in_use);
  const folded = (words, rows) => (rows.length ? h("details", {}, h("summary", { class: "small" }, `${words} (${rows.length})`), grid(rows)) : null);
  return h("div", { class: "as-made" },
    e.wanted ? [h("div", { class: "fm-sub" }, `To choose from (${open.length})`), open.length ? grid(open) : h("p", { class: "small faint" }, "All are removed."), folded("Removed", off)]
      : [e.stays ? h("p", { class: "small muted" }, `A take of ${e.stays} was made with this picture, so it stays. "Another like this" makes a new one.`) : null,
        others || off.length ? h("details", {}, h("summary", { class: "small" }, others ? `${others} ${others === 1 ? "other" : "others"} ${e.stays ? "made with it" : "to choose from"}` : `Removed (${off.length})`), grid([...open, ...off])) : null],
    out);
}

/** Ask for a new look of a cast member's sheet (`of` cast:Ada) or a library picture (library:r005): it is wanted, linked to
 * the picture it comes from, and the same press makes it. */
export function openNewLook(ctx, of, label, file, { href }) {
  const cast = of.startsWith("cast:");
  return formDialog(ctx, `New look from ${label}`, {
    ramify: false, // a new entry, which nothing uses yet
    build: (data, again, close, added) => {
      const form = fieldForm({
        project: ctx.project, op: cast ? "cast.newlook" : "ref.newlook", saveLabel: "Make it", model: data.model,
        fixed: { [cast ? "name" : "id"]: of.slice(of.indexOf(":") + 1), ...(file && file.path ? { seen: file.path } : {}) },
        fields: [
          { key: "change", label: "What is different", kind: "area", rows: 3, required: true, hint: "Only what changes, as \"a grey wool coat, hood up\". The rest is to stay the same." },
          { key: "route", label: "Made", kind: "select", options: [["krea2", "On this PC"], [HAND, "By hand, in Google's app (Nano Banana 3)"]], hint: "By hand: the prompt is copied and a folder opens with the picture. Nothing is sent." }],
        values: { change: "", route: "krea2" },
        onSaved: async (res, sent) => {
          added({ ...res, affected: [] }, { said: "The new look is in Wanted." });
          const id = madeOf(res.lines) || itemOf(res);
          const to = href("assets", `library:${id}`);
          await ctx.refreshAll().catch(() => {});
          const now = await api.model(ctx.project).catch(() => null);
          const e = arr(now && now.library).find((x) => x.id === id);
          const mine = !!e && !!e.parent && e.parent.change === sent.change.trim(); // still the change that was typed here
          if (!sent.route || sent.route === "krea2") return void start(ctx, id, `a new look from ${label}`, mine ? e.mark : "", { closed: thenTo(ctx, to) });
          ctx.navigate(to);
          if (mine) await openByHand(ctx, id, e.prompt || "", e.copy);
        },
      });
      return { el: h("div", {}, h("div", { class: "row as-parent" }, file && file.exists ? mediaThumb(file) : null,
        h("p", { class: "small muted" }, "This picture stays as it is. The new look is a picture of its own.")), form.el) };
    },
  });
}
