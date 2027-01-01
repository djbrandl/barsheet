// barsheet desk: making the pictures a world still wants. One more picture of a character or a place,
// the pictures made to choose from, and a new version of a picture that is there. What each press does is the server's
// (scripts/film_production/pictures.py); assets.js and views/pictures.js show these blocks in their rows.

import { inWords, told } from "./names.js";
import { stayer } from "./nav.js";
import { act } from "./icons.js";
import { flag, fieldOf } from "./kinds.js";
import { KINDS } from "./schema.js";
import { api } from "./api.js";
import { h, add, clear, button, moreMenu, toast, mediaThumb, openFile, errorText, modal, field } from "./ui.js";
import { runOp } from "./form.js";
import { addForm, needed, makersOf, makerOf, firstMaker, worldMaker, routeWords, vocab } from "./forms.js";
import { cents, openRun, reviewItem, leftWords } from "./runs.js";
import { toastUndo } from "./activity.js";
import { holdPresses } from "./things.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const MANY = 4;
const ONE = "Makes it now, on this PC. You can stop it while it runs.";
const PLAN = "Sends the words and the reference pictures to Google and brings the picture back, on your Google plan. No charge.";
const PAID = "Shows what is sent and what it costs. Nothing goes out until you press the price.";
const SAYS = { sent: PAID, plan: PLAN };
/** The press that makes a by-hand picture on the plan can go: nothing stands against it. */
const goes = (x) => !!x && !arr(x.blocked).length;
const routeOf = (model, how) => (firstMaker(model, how) || {}).route;
const num = (n) => `no. ${n}`; // a take of it, as the page says it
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

/** Everything that is still to be made and costs nothing, as one press: {title, off (why there is nothing to press for), onClick}. `all`: the assets read's make_all. */
export function makeAll(ctx, all, film) {
  const n = arr(all && all.make).length;
  const off = n ? "" : "Nothing waits that this PC or your Google plan can make as it stands.";
  return { off, title: off || `Makes ${n === 1 ? "the 1 picture" : `the ${n} pictures`} that can be made as they stand, one after another: this PC's first, then those on your Google plan. No charge. A stop keeps what is made.`,
    onClick: () => openRun(ctx, { kind: "still", item: "all", press: true, mark: all.mark, film, title: `${act("generate_all").words} (${n})`,
      told: (run) => { toast(run.outcome, "ok"); ctx.refreshAll().catch(() => {}); }, closed: () => ctx.refreshAll().catch(() => {}) }) };
}

/** What that press makes and what it leaves out, each with why, under the pictures that are not made yet. */
export function allFacts(all, href) {
  const [make, left] = [arr(all && all.make), arr(all && all.left)];
  const at = (x) => href("assets", x.item.replace(/^location:/, "place:"));
  const list = (rows, words) => h("ul", { class: "lib-plain small" }, rows.map((x) => h("li", {}, h("a", { href: at(x) }, x.label), words(x))));
  const near = left.filter((x) => x.kind !== "film");
  const fold = (words, ...inner) => h("details", {}, h("summary", { class: "small" }, words), inner);
  return [make.length ? fold(`${make.length} can be made in one press${/^at most/.test(all.time) ? `, ${all.time}` : ""}`, list(make, (x) => `, ${x.maker}`)) : null,
    left.length ? fold(`${left.length} ${left.length === 1 ? "is" : "are"} not part of it`, near.length ? list(near, (x) => `: ${x.why}`) : null,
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
  const known = makersOf(model);
  const usual = worldMaker(model);
  let maker = known.find((m) => usual && m.route === usual.route) || known[0];
  const word = KINDS[kind].word.toLowerCase();
  const other = x.look && x.look.id !== arr(x.guises)[0].id ? x.look : null; // a further look: its own words say what differs
  const was = String((other || x).about || "").trim();
  const look = h("textarea", { class: "textarea", rows: 6 }, was); // no maxlength: the browser would cut a pasted text without a word
  look.value = was;
  look.disabled = x.state === "locked" && !other;
  const shows = h("textarea", { class: "textarea", rows: 2, placeholder: { cast: "A close-up of the face, from the front", location: "From the doorway, at night", prop: "From the back, open" }[kind] });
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
    const [, , hand, four, one] = dialog.buttons;
    hand.disabled = !byHand;
    hand.title = byHand ? "Copies the prompt and opens a folder with its references. Nothing is sent." : `${maker.name} makes it itself: press ${act("generate_picture").words}.`;
    for (const b of [four, one]) { b.disabled = byHand; b.title = byHand ? `${maker.name} is used by hand: press ${act("by_hand").words}.` : ""; }
    const sources = arr(x.real_refs).length;
    says.textContent = !inUse ? (!sources ? "" : maker.pictures ? "Its source pictures are sent along." : `${maker.name} reads words only, so its source pictures are not sent.`) : !shows.value.trim() && !other ? "Made from the words above. The picture in use is not sent along."
      : maker.pictures ? `The picture in use is sent along, so the ${word} stays the same.` : `${maker.name} reads words only, so the ${word} may look different.`;
  };
  let busy = false;
  const go = (more) => async (close) => {
    if (busy) return;
    clear(problem);
    const about = look.value.trim();
    if (!about && !other) { add(problem, h("div", { class: "hint red", attrs: { role: "alert" } }, "Say what it looks like first.")); look.focus(); return; }
    busy = true;
    const said = { host: problem, model };
    let id = null;
    if (about === was || await runOp(ctx.project, other ? { op: "guise.set", of: `${kind}:${x.name}/${other.id}`, about } : { op: `${kind}.set`, name: x.name, about }, said)) {
      const res = await runOp(ctx.project, { op: `${kind}.picture`, name: x.name, ...(other ? { guise: other.id } : {}), route: maker.route, ...(shows.value.trim() ? { about: shows.value.trim() } : {}) }, said);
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
  dialog = modal({ title: `${act("add_picture").words}: ${x.name}${other ? `, ${other.name}` : ""}`, wide: true, body: [
    other ? field(fieldOf("guise", "about").label, look, fieldOf("guise", "about").help) : field(`What ${x.name} looks like`, look, x.state === "locked" ? "Locked." : fieldOf(kind, "about").help),
    field("What this picture shows", shows, { cast: "Leave it empty for the whole figure on a white ground.", location: "Leave it empty for a wide view with nobody in it.", prop: "Leave it empty for the whole object on a white ground." }[kind]),
    h("fieldset", { class: "made-withs" }, h("legend", {}, fieldOf("library", "route").label), rows), says, problem],
  actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("attach_picture"), onClick: (close) => { close(); upload(); } },
    { label: act("by_hand"), onClick: go({}) }, { label: act("generate_four"), onClick: go({ n: MANY }) }, { label: act("generate_picture"), kind: "primary", onClick: go({}) }] });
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

/** What makes a picture that is still to be made, on this PC, on a plan or with a paid model: {off (why it cannot be pressed now), title, press(more)}. */
export function makeWanted(ctx, e, { out, model }) {
  const words = e.prompt || e.own_words;
  const plan = e.on_plan;
  const can = plan ? goes(plan) : e.how in SAYS || e.how === "local";
  const route = plan ? plan.route : e.how === "local" ? routeOf(model, "local") : e.route;
  const off = e.kind !== "image" ? "Only pictures are made here. Attach the file you have." : !words ? "Write what it shows first."
    : can ? "" : plan ? `${plan.name} cannot make it as it stands: ${arr(plan.blocked)[0]}` : `It is made by hand: press ${act("by_hand").words} under More, or choose another model.`;
  let busy = false;
  const press = (more) => async () => {
    if (busy) return;
    busy = true;
    const ok = await ready(ctx, e, route, { out, model });
    busy = false;
    if (ok) start(ctx, e.id, e.about || e.id, plan ? plan.mark : e.mark, more);
    if (ok && !(e.prompt && e.route === route)) ctx.refreshAll().catch(() => {});
  };
  return { off, can: !off, title: off || (plan ? `With ${plan.name}. ${PLAN}` : SAYS[e.how] || ONE), press };
}

/** The press for a picture made outside the desk: its prompt to the clipboard (one that is not written yet is written on it first), its references laid
    out in a folder that opens. What happened is said in `out`. */
export async function prepareByHand(ctx, e, { out, model }) {
  const words = e.prompt ? e.sent || e.prompt : e.own_words;
  const there = await copied(words); // first, while the press still counts for the browser
  if (!(await ready(ctx, e, e.route, { out, model }))) return;
  const say = there ? "The prompt is copied." : "The browser would not copy the prompt: copy it from this page.";
  try {
    const r = await api.handPrepare(ctx.project, { id: e.id, prompt: words });
    const n = arr(r.references).length;
    add(clear(out), h("div", { class: `small ${there ? "muted" : "warn"}`, attrs: { role: "status" } }, say,
      n ? [` ${r.opened ? "The folder is open" : "The folder could not be opened"}, with ${n === 1 ? "1 reference" : `${n} references`} in the prompt's order: `, h("span", { class: "mono" }, r.folder)] : ""));
  } catch (err) {
    add(clear(out), h("div", { class: "hint red", attrs: { role: "alert" } }, errorText(err)));
  }
  if (!e.prompt) ctx.refreshAll().catch(() => {});
}

/** The prompt of a picture to the clipboard, and whether that went. */
export async function copyWords(words) {
  const there = await copied(words);
  toast(there ? "The prompt is copied." : "The browser would not copy the prompt: copy it from this page.", there ? "ok" : "info");
}

/** What a picture is made with, as rows of its form: the model, and for one that a paid model or a plan makes its size and its shape. */
export function makerRows(e, model) {
  const now = makerOf(model, e.route);
  const s = e.sending;
  const set = (key) => (v) => ({ op: "ref.set", id: e.id, [key]: v });
  const makers = e.kind === "image" ? makersOf(model).map((m) => m.route) : [];
  const all = [...new Set([...makers, ...vocab({ model }, "lib_routes")])].map((r) => [r, routeWords(model, r)]);
  const rows = [{ key: "route", kind: "select", value: e.route || "", options: [["", "Not chosen"], ...all], body: set("route") }];
  if (e.kind !== "image") return rows;
  const plain = (key, words) => ({ key, node: h("div", { class: "row wrap props-say muted" }, words) });
  if (!s || !now || !(now.how in SAYS)) {
    const m = e.made || {};
    const words = e.to_make ? (e.how === "local" ? "Its recipe says it" : "You choose it where you make it") : m.size || (m.settings && m.settings.size) || "Not recorded";
    return [...rows, plain("size", words), plain("aspect", words)];
  }
  return [...rows, now.sizes.length > 1 ? { key: "size", kind: "select", value: s.size, options: now.sizes, body: set("size") } : plain("size", "This model has one size"),
    { key: "aspect", kind: "select", value: (s.own || {}).aspect || "", options: [["", (s.own || {}).aspect ? "The usual shape" : `${s.aspect} (the usual)`], ...now.aspects.map((x) => [x, x])], body: set("aspect") }];
}

/** What will be sent for it and what that costs, and why it cannot be sent as it stands. */
export function sendingFacts(e, model) {
  const s = e.sending;
  const now = makerOf(model, e.route);
  const plan = e.on_plan && !goes(e.on_plan) && (e.prompt || e.own_words) ? h("div", { class: "small muted" }, `Not ${e.on_plan.where} as it stands: ${e.on_plan.blocked[0]}`) : null;
  if (!s || !now || !(now.how in SAYS)) return plan;
  return [h("div", { class: "small muted" }, `${s.about ? "about " : ""}${s.width} x ${s.height}, ${now.how === "plan" ? "no charge" : `${cents(s.usd)} for one`}${s.references.length ? `, with ${s.references.length === 1 ? "1 picture" : `${s.references.length} pictures`} sent along` : ""}`),
    s.blocked.map((x) => h("div", { class: "small warn" }, x))];
}

/** What a wanted picture without a prompt would be sent with. */
export const ownWords = (e) => (e.prompt || !e.own_words ? null
  : h("div", {}, h("p", { class: "small muted" }, "No prompt written yet. Without one, this goes as its prompt, from what the world says:"), h("pre", { class: "as-prompt" }, e.own_words)));

/** The new versions made from a picture, by their change; `from(parent)`: whether one comes from it. */
export function newLooks(library, from, { href }) {
  const rows = arr(library).filter((e) => e.parent && from(e.parent));
  return rows.length ? h("p", { class: "small" }, h("span", { class: "muted" }, rows.length === 1 ? "New version: " : "New versions: "),
    rows.map((e, i) => [i ? "; " : "", h("a", { href: href("assets", `library:${e.id}`) }, e.parent.change || e.id), e.to_make ? h("span", { class: "muted" }, " (not made yet)") : null])) : null;
}

/** What an entry's picture becomes, and whose change it is. */
export function madeFor(ctx, e, { href }) {
  const name = e.fills ? e.fills.slice(e.fills.indexOf(":") + 1) : "";
  const p = e.parent;
  return [
    e.to_make && name ? h("p", { class: "small muted" }, e.taken ? `${name} has a picture in use. This one joins the others until you choose it.` : `It becomes ${name}'s picture in use.`) : null,
    p ? h("div", { class: "row as-parent" },
      p.file && p.file.exists ? mediaThumb(p.file, { onClick: () => openFile(p.file) }) : null,
      h("div", { class: "small" }, h("div", {}, h("span", { class: "muted" }, "A new version of "), h("a", { href: href("assets", p.of) }, p.sheet_of ? `${p.sheet_of}'s picture` : "another picture")), h("div", {}, p.change || ""))) : null];
}

/** The pictures made to choose from: side by side on a wanted entry, folded on one that has its picture. Its hold(wait): see holdPresses. */
export function choices(ctx, e, { model }) {
  const all = arr(e.takes);
  if (!all.length) return null;
  const out = h("div", { class: "fm-out" });
  const files = (rows) => rows.map((c) => c.file).filter((f) => f && f.exists);
  const waits = [];
  let busy = false;
  const pick = (op, c) => async () => {
    if (busy) return;
    busy = true;
    const res = await runOp(ctx.project, { op: `picture.${op}`, id: e.id, n: c.n }, { host: out, model });
    busy = false;
    if (!res) return;
    toastUndo(ctx, `${num(c.n).replace("no", "No")} is ${{ keep: "in use now", remove: "removed; its file stays", restore: "back" }[op]}.`, { n: res.change.n });
    await ctx.refreshAll().catch(() => {});
  };
  const cell = (c, rows) => {
    const there = !!c.file && c.file.exists;
    const gone = there ? "" : "Its file is not there any more.";
    const fixed = c.in_use ? "It is the one in use." : e.stays ? "A take was sent the one in use, so it stays." : "";
    const four = !e.to_make ? "One is in use already: a new version starts from Generate Picture." : !c.like ? "How it was made is not recorded." : gone;
    const more = moreMenu(num(c.n), [
      [act("generate_four"), () => start(ctx, e.id, `variations of ${num(c.n)}`, c.mark, { n: MANY, like: c.n }), four],
      [...reviewItem(ctx, `library:${e.id}`, `${num(c.n)} for ${e.id}`, (c.file || {}).path), gone],
      [act("delete_version"), pick("remove", c), fixed]]);
    const row = (name) => [...more.querySelectorAll(".more-list .btn")].find((b) => b.textContent === act(name).words);
    waits.push([row("generate_four"), four], [row("check_gemini"), gone]);
    const use = fixed || gone || told(e.closed || "");
    const presses = c.removed && !c.in_use ? [button(act("put_back"), { small: true, disabled: Boolean(fixed), title: fixed, onClick: pick("restore", c) })]
      : [c.in_use ? flag("done", "In use") : null, button(act("use_version"), { small: true, disabled: Boolean(use), title: use, onClick: pick("keep", c) }), more];
    return h("div", { class: `as-choice${c.in_use ? " used" : ""}`, dataset: { take: c.n } },
      mediaThumb(c.file || { exists: false, kind: "image", name: num(c.n) }, { shape: "as-choice-thumb", onClick: there ? () => openFile(c.file, ctx.project, files(rows)) : undefined }),
      h("div", { class: "small", title: c.seed === null || c.seed === undefined ? "" : `seed ${c.seed}` }, num(c.n).replace("no", "No"), c.label ? `: ${c.label}` : "", c.from ? h("span", { class: "muted" }, `, made from ${num(c.from)}`) : null),
      h("div", { class: "row wrap" }, presses));
  };
  const grid = (rows) => h("div", { class: "as-choices" }, rows.map((c) => cell(c, rows)));
  const open = all.filter((c) => !c.removed || c.in_use).sort((a, b) => !!b.in_use - !!a.in_use); // the one in use first
  const others = open.filter((c) => !c.in_use).length;
  const off = all.filter((c) => c.removed && !c.in_use);
  const folded = (words, rows) => (rows.length ? h("details", {}, h("summary", { class: "small" }, `${words} (${rows.length})`), grid(rows)) : null);
  const el = h("div", { class: "as-made" },
    e.to_make ? [h("div", { class: "fm-sub" }, `To choose from (${open.length})`), open.length ? grid(open) : h("p", { class: "small faint" }, "All are removed."), folded("Removed", off)]
      : [e.stays ? h("p", { class: "small muted" }, `A version of ${inWords(`job:${e.stays}`)} was made with this picture, so it stays. ${act("generate_another").words} makes a new one.`) : null,
        others || off.length ? h("details", {}, h("summary", { class: "small" }, others ? `${others} ${others === 1 ? "other" : "others"} ${e.stays ? "made with it" : "to choose from"}` : `Removed (${off.length})`), grid([...open, ...off])) : null],
    out);
  el.hold = holdPresses(waits);
  return el;
}

/** Ask for a new version of a cast member's sheet (`of` cast:Ada) or a library picture (library:r005): a picture of its own, linked to
 * the one it comes from, and the same press makes it. */
export async function openNewLook(ctx, of, label, file, { href }) {
  let model;
  try {
    model = await api.model(ctx.project);
  } catch (e) {
    return void toast(errorText(e), "error");
  }
  const cast = of.startsWith("cast:");
  const change = h("textarea", { class: "textarea", rows: 3 });
  const route = h("select", { class: "select" }, makersOf(model).map((m) => h("option", { value: m.route }, m.label)));
  route.value = (worldMaker(model) || {}).route || "";
  const m = addForm(ctx, { title: `New version of ${label}`, label: act("generate_picture"), wide: true, body: [
    h("div", { class: "row as-parent" }, file && file.exists ? mediaThumb(file) : null, h("p", { class: "small muted" }, "This picture stays as it is. The new version is a picture of its own.")),
    field(fieldOf("library", "change").label, change, "Only what changes, as \"a grey wool coat, hood up\". The rest is to stay the same."),
    field(fieldOf("library", "route").label, route, "On your Google plan: the picture and the words go to Google. By hand: the prompt is copied and a folder opens with the picture. Paid: its price is shown before anything is sent.")],
  send: async () => {
    const said = needed(change, "Say what is different first.");
    const by = route.value;
    const res = await api.set(ctx.project, { op: cast ? "cast.newlook" : "ref.newlook", [cast ? "name" : "id"]: of.slice(of.indexOf(":") + 1), ...(file && file.path ? { seen: file.path } : {}), change: said, route: by });
    return async () => {
      const id = madeOf(res.lines) || itemOf(res);
      const to = href("assets", `library:${id}`);
      const stayed = stayer();
      await ctx.refreshAll().catch(() => {});
      const now = await api.model(ctx.project).catch(() => null);
      const e = arr(now && now.library).find((x) => x.id === id);
      const mine = !!e && !!e.parent && e.parent.change === said; // still the change that was typed here
      if ((makerOf(model, by) || {}).how !== "hand") return void start(ctx, id, `a new version of ${label}`, mine ? e.mark : "", { closed: thenTo(ctx, to) });
      if (!stayed()) return;
      ctx.navigate(to);
      if (mine) await openByHand(ctx, id, e.sent || "");
    };
  } });
  change.focus();
  return m;
}
