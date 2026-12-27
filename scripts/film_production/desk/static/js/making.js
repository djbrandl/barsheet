// barsheet desk: making the pictures a world still wants. One more picture of a character or a place,
// the pictures made to choose from, and a new version of a picture that is there. What each press does is the server's
// (scripts/film_production/pictures.py); assets.js and views/pictures.js show these blocks in their rows.

import { inWords } from "./names.js";
import { act, relabel } from "./icons.js";
import { flag, fieldOf } from "./kinds.js";
import { KINDS } from "./schema.js";
import { api } from "./api.js";
import { h, add, clear, button, moreMenu, toast, mediaThumb, openFile, errorText, modal, field } from "./ui.js";
import { runOp, fieldForm } from "./form.js";
import { formDialog, makersOf, makerOf, firstMaker, worldMaker, routeWords } from "./forms.js";
import { cents, openRun, reviewItem, leftWords } from "./runs.js";
import { toastUndo } from "./activity.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const MANY = 4;
const ONE = "Makes it now, on this PC. You can stop it while it runs.";
const PLAN = "Sends the words and the reference pictures to Google and brings the picture back, on your Google plan. No charge.";
const PAID = "Shows what is sent and what it costs. Nothing goes out until you press the price.";
const SAYS = { sent: PAID, plan: PLAN };
/** The press that makes a by-hand picture on the plan can go: nothing stands against it. */
const goes = (x) => !!x && !arr(x.blocked).length;
const routeOf = (model, how) => (firstMaker(model, how) || {}).route;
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

/** Lay out a by-hand picture's references, open their folder, and say what happened. */
async function openByHand(ctx, id, prompt) {
  const there = await copied(prompt); // first, while the press still counts for the browser
  try {
    const r = await api.handPrepare(ctx.project, { id, prompt });
    const n = arr(r.references).length;
    toast([there ? "The prompt is copied." : "The browser would not copy the prompt: copy it from the picture's page.",
      n ? `${r.opened ? "The folder is open" : `The folder ${r.folder} could not be opened`}, with ${n === 1 ? "1 reference" : `${n} references`}.` : ""].filter(Boolean).join(" "), there ? "ok" : "info");
  } catch (e) {
    toast(errorText(e), "error");
  }
}

/** Every press that makes pictures here: on this PC, on a plan, or with a paid model, which shows its price first. `mark`: the server's mark of what the page showed of it; when it would make
    something else by now, what that is is shown first. The dialog closes by itself when all is made, and a line says so. */
export const start = (ctx, id, label, mark, more = {}) => openRun(ctx, { kind: "still", item: id, press: true, label, mark, ...more,
  told: (run) => {
    if (run.n || run.paid) toast(run.outcome, "ok"); // one of several is undone by not using it; what was paid for stays
    else toastUndo(ctx, run.outcome, { item: `library:${id}`, label });
    ctx.refreshAll().catch(() => {});
  } });

/**
 * All that is wanted, as one press: the bar's entry for what costs nothing, or null with fewer than two of them. `all`: the assets
 * read's make_all.
 */
export function makeAll(ctx, all, film) {
  const n = arr(all && all.make).length;
  if (n < 2) return null;
  return { label: `Make all ${n}`, title: "One after another: this PC's first, then those on your Google plan. No charge. A stop keeps what is made.",
    onClick: () => openRun(ctx, { kind: "still", item: "all", press: true, mark: all.mark, film, title: `Make ${n} pictures`,
      told: (run) => { toast(run.outcome, "ok"); ctx.refreshAll().catch(() => {}); }, closed: () => ctx.refreshAll().catch(() => {}) }) };
}

/** What that press makes and what it leaves out, each with why, under the pictures that are not made yet. */
export function allFacts(all, href) {
  const [make, left] = [arr(all && all.make), arr(all && all.left)];
  const at = (x) => href("assets", x.item.replace(/^location:/, "place:"));
  const list = (rows, words) => h("ul", { class: "lib-plain small" }, rows.map((x) => h("li", {}, h("a", { href: at(x) }, x.label), words(x))));
  const near = left.filter((x) => x.kind !== "film");
  const fold = (words, ...inner) => h("details", {}, h("summary", { class: "small" }, words), inner);
  return [make.length > 1 ? fold(`${make.length} can be made in one press${/^at most/.test(all.time) ? `, ${all.time}` : ""}`, list(make, (x) => `, ${x.maker}`)) : null,
    left.length && make.length > 1 ? fold(`${left.length} ${left.length === 1 ? "is" : "are"} not part of it`, near.length ? list(near, (x) => `: ${x.why}`) : null,
      left.length > near.length ? h("p", { class: "small muted" }, leftWords(left).pop()) : null) : null];
}

/** What a run's panel does when it is closed: go to the entry it was for, unless the director went elsewhere meanwhile. */
function thenTo(ctx, to) {
  const from = location.hash;
  return () => { if (location.hash === from) ctx.navigate(to); };
}

/**
 * One more picture of a character or a place (kind location): what they look like, what this picture shows, and what makes it, in one
 * dialog; or a file from this PC. inUse: they have a picture. upload(): asks for the file.
 */
export function openAddPicture(ctx, kind, x, { model, inUse, href, upload }) {
  const known = makersOf(model).filter((m) => !x.real || m.pictures); // words alone would make up another design
  const usual = worldMaker(model);
  let maker = known.find((m) => usual && m.route === usual.route) || known[0];
  const word = KINDS[kind].word.toLowerCase();
  const look = h("textarea", { class: "textarea", rows: 4, attrs: { maxlength: "600" } }, x.about || "");
  look.value = x.about || "";
  look.disabled = x.state === "locked";
  const shows = h("textarea", { class: "textarea", rows: 2, attrs: { maxlength: "600" }, placeholder: kind === "cast" ? "A close-up of the face, from the front" : "From the doorway, at night" });
  const says = h("p", { class: "small muted", attrs: { role: "status" } });
  const problem = h("div", { class: "fm-out" });
  const rows = known.map((m) => {
    const pick = h("input", { type: "radio", name: "made-with", value: m.route });
    pick.checked = m === maker;
    pick.addEventListener("change", () => { maker = m; sync(); });
    return h("label", { class: "made-with" }, pick, h("span", {}, h("b", {}, m.label), h("span", { class: "small muted" }, m.means)));
  });
  let dialog = null;
  const sync = () => {
    const byHand = maker.how === "hand";
    relabel(dialog.buttons[2], act(byHand ? "by_hand" : "start", byHand ? "Make it by hand" : "Make it"));
    dialog.buttons[1].hidden = byHand;
    says.textContent = !inUse ? "" : !shows.value.trim() ? "Made from the words above. The picture in use is not sent along."
      : maker.pictures ? `The picture in use is sent along, so the ${word} stays the same.` : `${maker.name} reads words only, so the ${word} may look different.`;
  };
  let busy = false;
  const go = (more) => async (close) => {
    if (busy) return;
    clear(problem);
    const about = look.value.trim();
    if (!about) { add(problem, h("div", { class: "hint red", attrs: { role: "alert" } }, "Say what it looks like first.")); look.focus(); return; }
    busy = true;
    const said = { host: problem, model };
    let id = null;
    if (about === (x.about || "").trim() || await runOp(ctx.project, { op: `${kind}.set`, name: x.name, about }, said)) {
      x = { ...x, about };
      const res = await runOp(ctx.project, { op: `${kind}.picture`, name: x.name, route: maker.route, ...(shows.value.trim() ? { about: shows.value.trim() } : {}) }, said);
      id = res && itemOf(res);
    }
    busy = false;
    if (!id) return;
    close();
    await ctx.refreshAll().catch(() => {});
    const now = await api.model(ctx.project).catch(() => null);
    const e = arr(now && now.library).find((y) => y.id === id) || {};
    if (maker.how === "hand") return void openByHand(ctx, id, e.sent || "");
    start(ctx, id, `${x.name}'s picture`, e.mark || "", more.n ? { ...more, closed: thenTo(ctx, href("assets", `library:${id}`)) } : more);
  };
  dialog = modal({ title: `Add a picture of ${x.name}`, wide: true, body: [
    field(`What ${x.name} looks like`, look, x.state === "locked" ? "Locked." : fieldOf(kind, "about").help),
    field("What this picture shows", shows, kind === "cast" ? "Leave it empty for the whole figure on a white ground." : "Leave it empty for a wide view with nobody in it."),
    h("fieldset", { class: "made-withs" }, h("legend", {}, fieldOf("library", "route").label), rows), says, problem],
  actions: [{ label: act("upload", "Use my own picture"), onClick: (close) => { close(); upload(); } },
    { label: act("start", `Make ${MANY} to choose from`), onClick: go({ n: MANY }) },
    { label: act("start", "Make it"), kind: "primary", onClick: go({}) }] });
  shows.addEventListener("input", sync);
  sync();
}

/** Give a wanted entry the route or the prompt it lacks (picture.make); whether it is ready to be made. */
async function ready(ctx, e, route, { out, model }) {
  if (e.prompt && e.route === route) return true;
  const res = await runOp(ctx.project, { op: "picture.make", id: e.id, ...(e.route === route ? {} : { route }) }, { host: out, model });
  if (res) clear(out);
  return !!res;
}

/** What makes a wanted picture on this PC, on a plan or with a paid model: {can, title, label, press(more)}, for the bar; null for one that
    can only be made by hand. */
export function makeWanted(ctx, e, { out, model }) {
  const words = e.prompt || e.own_words;
  const plan = e.on_plan;
  if (plan ? !goes(plan) : !(e.how in SAYS || e.how === "local")) return null;
  const route = plan ? plan.route : e.how === "local" ? routeOf(model, "local") : e.route;
  let busy = false;
  const press = (more) => async () => {
    if (busy) return;
    busy = true;
    const ok = await ready(ctx, e, route, { out, model });
    busy = false;
    if (ok) start(ctx, e.id, e.about || e.id, plan ? plan.mark : e.mark, more);
    if (ok && !(e.prompt && e.route === route)) ctx.refreshAll().catch(() => {});
  };
  return { can: !!words, label: plan ? `Make it with ${plan.name}` : "Make it", title: words ? (plan ? PLAN : SAYS[e.how] || ONE) : "Nothing is written about it yet", press };
}

/** The by-hand press for an entry without a prompt: the words it copies are written on it first. */
export function handOwn(ctx, e, { out, model }) {
  let busy = false;
  return button(act("copy_text", "Copy prompt and open references"), { small: true, title: "Copies the prompt above and opens a folder with its references. Nothing is sent.", onClick: async () => {
    if (busy) return;
    busy = true;
    await copied(e.own_words);
    if (await ready(ctx, e, e.route, { out, model })) {
      await openByHand(ctx, e.id, e.own_words);
      ctx.refreshAll().catch(() => {});
    }
    busy = false;
  } });
}

/** Why a picture that is made by hand cannot be made on the plan as it stands. */
const whyNot = (e) => (e.on_plan && !goes(e.on_plan) && (e.prompt || e.own_words) ? h("div", { class: "small muted" }, `Not ${e.on_plan.where} as it stands: ${e.on_plan.blocked[0]}`) : null);

/** What a wanted picture is made with, to choose; for a paid model its size and shape too, and what one costs. */
export function madeWith(ctx, e, { out, model }) {
  const now = makerOf(model, e.route);
  const menu = (key, label, value, options) => {
    const sel = h("select", { class: "select", attrs: { "aria-label": `${label} of ${e.id}` } }, options.map(([v, words]) => h("option", { value: v }, words)));
    sel.value = value;
    sel.addEventListener("change", async () => {
      sel.disabled = true;
      const said = h("div", {});
      const res = await runOp(ctx.project, { op: "ref.set", id: e.id, [key]: sel.value }, { host: said, model });
      sel.disabled = false;
      clear(out);
      if (res) return void ctx.refreshAll().catch(() => {});
      sel.value = value;
      add(out, said);
    });
    return sel;
  };
  const known = makersOf(model).map((m) => [m.route, m.label]);
  const rows = [menu("route", "Made with", e.route || "", [...(e.route ? [] : [["", "not chosen"]]), ...known, ...(e.route && !now ? [[e.route, routeWords(model, e.route)]] : [])])];
  const s = e.sending;
  if (!s || !now || !(now.how in SAYS)) return h("div", { class: "row wrap" }, [...rows, whyNot(e)]);
  const own = s.own || {};
  return h("div", {}, h("div", { class: "row wrap" }, rows,
    now.sizes.length > 1 ? menu("size", "Size", s.size, now.sizes) : null,
    menu("aspect", "Shape", own.aspect || "", [["", own.aspect ? "the usual shape" : `${s.aspect} (the usual)`], ...now.aspects.map((x) => [x, x])])),
  h("div", { class: "small muted" }, `${s.about ? "about " : ""}${s.width} x ${s.height}, ${now.how === "plan" ? "no charge" : `${cents(s.usd)} for one`}${s.references.length ? `, with ${s.references.length === 1 ? "1 picture" : `${s.references.length} pictures`} sent along` : ""}`),
  s.blocked.map((x) => h("div", { class: "small warn" }, x)));
}

/** What a wanted picture without a prompt would be sent with. */
export const ownWords = (e) => (e.prompt || !e.own_words ? null
  : h("div", {}, h("p", { class: "small muted" }, "No prompt written yet. The press writes this one, from what the world says:"), h("pre", { class: "as-prompt" }, e.own_words)));

/** A picture this PC would have to make up: why, and the press that puts it with the pictures made by hand. */
export function handOnly(ctx, e, { out, model }) {
  let busy = false;
  return h("div", { class: "as-made" }, h("p", { class: "small" }, e.by_hand_only),
    h("div", { class: "row wrap" }, button(act("by_hand", "Make it by hand"), { small: true, kind: "small primary", title: "Copies the prompt and opens a folder with its source pictures. Nothing is sent.", onClick: async () => {
      if (busy) return;
      busy = true;
      await copied(e.sent || e.own_words || "");
      if (await ready(ctx, e, routeOf(model, "hand"), { out, model })) {
        await openByHand(ctx, e.id, e.sent || e.own_words);
        ctx.refreshAll().catch(() => {});
      }
      busy = false;
    } })));
}

/** The new versions made from a picture, by their change; `from(parent)`: whether one comes from it. */
export function newLooks(library, from, { href }) {
  const rows = arr(library).filter((e) => e.parent && from(e.parent));
  return rows.length ? h("p", { class: "small" }, h("span", { class: "muted" }, rows.length === 1 ? "New version: " : "New versions: "),
    rows.map((e, i) => [i ? "; " : "", h("a", { href: href("assets", `library:${e.id}`) }, e.parent.change || e.id), e.wanted ? h("span", { class: "muted" }, " (not made yet)") : null])) : null;
}

/** For the picture of a new version: the press that makes it the sheet of the cast member whose sheet it came from. */
function useAsSheet(ctx, e, { out, model }) {
  const p = e.parent;
  const name = p.sheet_of;
  if (!name || e.wanted || p.gone || !e.file || !e.file.exists) return null;
  if (p.in_use) return h("div", { class: "small muted" }, `It is ${name}'s picture now.`);
  if (p.locked) return h("div", { class: "small muted" }, `${name} is locked, so the picture stays as it is.`);
  let busy = false;
  return button(act("use", `Use as ${name}'s picture`), { small: true, kind: "small primary", onClick: async () => {
    if (busy) return;
    busy = true;
    const res = await runOp(ctx.project, { op: "cast.set", name, sheet: e.path }, { host: out, model });
    busy = false;
    if (!res) return;
    toastUndo(ctx, `${name}'s picture is this one now.`, { n: res.change.n });
    await ctx.refreshAll().catch(() => {});
  } });
}

/** What an entry's picture becomes, and whose change it is. */
export function madeFor(ctx, e, { href, model }) {
  const out = h("div", { class: "fm-out" });
  const name = e.fills ? e.fills.slice(e.fills.indexOf(":") + 1) : "";
  const p = e.parent;
  return [
    e.wanted && name ? h("p", { class: "small muted" }, e.taken ? `${name} has a picture in use. This one joins the others until you choose it.` : `It becomes ${name}'s picture in use.`) : null,
    p ? h("div", { class: "row as-parent" },
      p.file && p.file.exists ? mediaThumb(p.file, { onClick: () => openFile(p.file) }) : null,
      h("div", { class: "small" }, h("div", {}, h("span", { class: "muted" }, "A new version of "), h("a", { href: href("assets", p.of) }, p.sheet_of ? `${p.sheet_of}'s picture` : "another picture")), h("div", {}, p.change || ""), useAsSheet(ctx, e, { out, model }), out)) : null];
}

/** The pictures made to choose from: side by side on a wanted entry, folded on one that has its picture. */
export function choices(ctx, e, { model }) {
  const all = arr(e.candidates);
  if (!all.length) return null;
  const out = h("div", { class: "fm-out" });
  const files = (rows) => rows.map((c) => c.file).filter((f) => f && f.exists);
  let busy = false;
  const pick = (op, c) => async () => {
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
    const presses = c.in_use ? [flag("done", "In use")]
      : e.stays ? []
      : c.removed ? [button(act("put_back"), { small: true, onClick: pick("restore", c) })]
      : [button(act("use"), { small: true, disabled: !there, onClick: pick("keep", c) }),
        moreMenu(num(c.id), [
          e.wanted && c.like && there ? [act("start", `${MANY} variations of this one`), () => start(ctx, e.id, `variations of ${num(c.id)}`, c.mark, { n: MANY, like: c.id })] : null,
          there ? reviewItem(ctx, `library:${e.id}`, `${num(c.id)} for ${e.id}`, c.file.path) : null,
          [act("remove"), pick("remove", c)]])];
    return h("div", { class: `as-choice${c.in_use ? " used" : ""}`, dataset: { pick: c.id } },
      mediaThumb(c.file || { exists: false, kind: "image", name: c.id }, { shape: "as-choice-thumb", onClick: there ? () => openFile(c.file, ctx.project, files(rows)) : undefined }),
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
      : [e.stays ? h("p", { class: "small muted" }, `A take of ${inWords(`job:${e.stays}`)} was made with this picture, so it stays. "Another like this" makes a new one.`) : null,
        others || off.length ? h("details", {}, h("summary", { class: "small" }, others ? `${others} ${others === 1 ? "other" : "others"} ${e.stays ? "made with it" : "to choose from"}` : `Removed (${off.length})`), grid([...open, ...off])) : null],
    out);
}

/** Ask for a new version of a cast member's sheet (`of` cast:Ada) or a library picture (library:r005): it is wanted, linked to
 * the picture it comes from, and the same press makes it. */
export function openNewLook(ctx, of, label, file, { href }) {
  const cast = of.startsWith("cast:");
  return formDialog(ctx, `New version of ${label}`, {
    review: false, // a new entry, which nothing uses yet
    build: (data, again, close, added) => {
      const form = fieldForm({
        project: ctx.project, op: cast ? "cast.newlook" : "ref.newlook", saveLabel: "Make it", model: data.model,
        fixed: { [cast ? "name" : "id"]: of.slice(of.indexOf(":") + 1), ...(file && file.path ? { seen: file.path } : {}) },
        fields: [
          { key: "change", label: "What is different", kind: "area", rows: 3, required: true, hint: "Only what changes, as \"a grey wool coat, hood up\". The rest is to stay the same." },
          { key: "route", label: "Made with", kind: "select", options: makersOf(data.model).map((m) => [m.route, m.label]), hint: "On your Google plan: the picture and the words go to Google. By hand: the prompt is copied and a folder opens with the picture. Paid: its price is shown before anything is sent." }],
        values: { change: "", route: (worldMaker(data.model) || {}).route },
        onSaved: async (res, sent) => {
          added({ ...res, affected: [] }, { said: "The new version stands with the other pictures." });
          const id = madeOf(res.lines) || itemOf(res);
          const to = href("assets", `library:${id}`);
          await ctx.refreshAll().catch(() => {});
          const now = await api.model(ctx.project).catch(() => null);
          const e = arr(now && now.library).find((x) => x.id === id);
          const mine = !!e && !!e.parent && e.parent.change === sent.change.trim(); // still the change that was typed here
          if ((makerOf(data.model, sent.route) || {}).how !== "hand") return void start(ctx, id, `a new version of ${label}`, mine ? e.mark : "", { closed: thenTo(ctx, to) });
          ctx.navigate(to);
          if (mine) await openByHand(ctx, id, e.sent || "");
        },
      });
      return { el: h("div", {}, h("div", { class: "row as-parent" }, file && file.exists ? mediaThumb(file) : null,
        h("p", { class: "small muted" }, "This picture stays as it is. The new version is a picture of its own.")), form.el) };
    },
  });
}
