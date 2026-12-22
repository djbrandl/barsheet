// barsheet: the world page (#/p/<world>). The world's films as rows, each with its small strip, its step, its seconds,
// its spend and what waits; New film; the world's settings; its cast, places, locks and library counted by state;
// what is out of date or flagged on the world's own things; its learnings. Also the film forms (new film, a film's
// settings and its removal), opened from here, from the film menu and from a film's strip.

import { api } from "../api.js";
import { h, add, clear, fmt, button, modal, confirmDialog, spinner, errorText, discussButton, toast } from "../ui.js";
import { activityButton } from "../activity.js";
import { fieldForm, opAction, ramifyToggle, withDialogRamify, affectedList, itemLabel } from "../form.js";
import { openProjectFacts } from "../forms.js";
import { stepHref } from "../nav.js";
import { layFilm, buildStrip } from "../filmstrip.js";
import { backupBody } from "../backups.js";
import { sec, flagRow, learningRow, learnComposer, itemFilm, reviewAll, textRowHref } from "./film.js";

const arr = (x) => (Array.isArray(x) ? x : []);
let live = null; // {el, ctx, project, data, extra: {model, takes, run, aff}, strips, busy, learn, seq}

// ----------------------------------------------------------------------------- the film forms
const FILM_FIELDS = (adding) => [
  { key: "title", label: "Title", kind: "text", required: adding, says: ["title"] },
  { key: "about", label: "About", kind: "area", rows: 3, hint: "What this film is, in a sentence or two." },
  { key: "length", label: "Target length (seconds)", kind: "num", clearable: !adding, hint: adding ? "Empty: the world's format length." : "Empty clears it.", says: ["length"] },
  { key: "order", label: "Order among the films", kind: "int", says: ["order"] },
];

const filmValues = (f) => ({ title: f.title || "", about: f.about || "", length: f.target_length_s ?? "", order: f.order ?? "" });

/** A dialog holding one film form, with the dialog's one "Review ramifications" box in its footer. */
function filmDialog(title, build) {
  const ramify = ramifyToggle();
  const body = h("div", { class: "fm-dialog" });
  const m = modal({ title, body, wide: true, foot: [ramify.el] });
  withDialogRamify(ramify, () => add(body, build(m)));
  const first = body.querySelector("input:not([type=checkbox]), textarea");
  if (first) first.focus();
  return m;
}

/** New film (film.add): its title, about, target length and order. The new film's strip opens after the save. */
export function openFilmAdd(ctx) {
  return filmDialog("New film", (m) => fieldForm({
    project: ctx.project, op: "film.add", fields: FILM_FIELDS(true), values: { title: "", about: "", length: "", order: "" }, saveLabel: "Add the film",
    onSaved: async (res) => {
      const said = arr(res && res.change && res.change.fields).map((f) => /^film (\S+)\./.exec(f.field || "")).find(Boolean);
      m.close();
      toast(said ? `Film ${said[1]} added.` : "Film added.", "ok");
      await ctx.refreshAll().catch(() => {});
      if (said) ctx.navigate(stepHref(ctx.project, said[1]));
    },
  }).el);
}

/** A film's settings (film.set) and its removal (film.remove; the ledger refuses a film that holds scenes). */
export function openFilmSettings(ctx, fid) {
  const f = arr(ctx.data && ctx.data.films).find((x) => x.id === fid);
  if (!f) return toast(`There is no film ${fid} in this world.`, "error");
  return filmDialog(`Film settings: ${f.title || fid}`, (m) => {
    const form = fieldForm({
      project: ctx.project, op: "film.set", fixed: { fid }, fields: FILM_FIELDS(false), values: filmValues(f),
      onSaved: async () => {
        const d = await ctx.refreshAll().catch(() => null);
        const now = d && arr(d.films).find((x) => x.id === fid);
        if (now) form.refresh(filmValues(now));
      },
    });
    const remove = opAction({
      project: ctx.project, label: "Remove this film", kind: "small danger", body: { op: "film.remove", fid },
      confirm: () => confirmDialog({ title: "Remove this film", text: `Remove ${f.title || fid}? The ledger refuses while the film holds a scene or a version of its idea or script.`, confirmLabel: "Remove", kind: "danger" }),
      onDone: async () => {
        m.close();
        toast(`Film ${fid} removed.`, "ok");
        ctx.navigate(stepHref(ctx.project, null));
        await ctx.refreshAll().catch(() => {});
      },
    });
    return h("div", {}, form.el, h("div", { class: "fm-danger" }, remove.el));
  });
}

// ----------------------------------------------------------------------------- background
/** The free-text background of the world or of a film: the words as written and the dialog that edits them. */
export function backgroundSec(ctx, { title, text, empty, op, fixed = {} }) {
  const edit = () => filmDialog(title, () => fieldForm({
    project: ctx.project, op, fixed, fields: [{ key: "background", label: "Background", kind: "area", rows: 16, hint: "Backstory, context, anything Claude should know before writing. Empty clears it." }],
    values: { background: text || "" }, onSaved: () => ctx.refreshAll().catch(() => {}),
  }).el);
  return sec("Background", null, [button("Edit background", { small: true, onClick: edit })],
    text ? h("p", { class: "fl-background" }, text) : h("p", { class: "muted" }, empty));
}

// ----------------------------------------------------------------------------- the page
const STATE_ORDER = ["locked", "tested", "draft"];

function countsWords(byState) {
  const c = byState || {};
  const n = Object.values(c).reduce((a, b) => a + (Number(b) || 0), 0);
  if (!n) return "none yet";
  const parts = [...STATE_ORDER, ...Object.keys(c).filter((k) => !STATE_ORDER.includes(k))].filter((k) => c[k]).map((k) => `${c[k]} ${k}`);
  return `${n}: ${parts.join(", ")}`;
}

/** One film as a row: its small strip, then its title, step, seconds, spend and what waits. */
function filmRow(L, f) {
  const d = L.data;
  const sids = arr(f.scenes);
  const waiting = arr(d.waiting).filter((w) => w.film === f.id);
  const fd = { ...d, scenes: arr(d.scenes).filter((s) => sids.includes(s.id)), waiting };
  const lay = layFilm({ d: fd, film: f.id, board: null, ...L.extra });
  const strip = buildStrip(lay, { slim: true, onPick: (st) => L.ctx.navigate(stepHref(L.project, f.id, "film", st.select)) });
  L.strips.push(strip);
  const href = stepHref(L.project, f.id);
  const texts = waiting.filter((w) => !w.scene && !w.take && TEXT_NAMES[w.rung]);
  // planned: the sum of the film's scenes' planned_s, as its strip lays them out
  const target = f.target_length_s ? `${f.target_length_s} s target` : "";
  const secs = lay.planned !== null ? [`${lay.planned} s planned`, target].filter(Boolean).join(" of ") : ["no length yet", target].filter(Boolean).join("; ");
  return h("div", { class: "wd-film" },
    h("div", { class: "wd-film-head" },
      h("a", { class: "wd-film-title", href }, f.title || f.id),
      h("span", { class: "small faint mono" }, f.id),
      f.waiting ? h("span", { class: "wd-wait" }, `${f.waiting} ${f.waiting === 1 ? "waits" : "wait"} on you`) : null,
      h("span", { class: "spacer" }),
      button("Settings", { small: true, title: `Settings of ${f.title || f.id}`, onClick: () => openFilmSettings(L.ctx, f.id) }),
      h("a", { class: "btn small", href }, "Open")),
    f.about ? h("p", { class: "small muted wd-about" }, f.about) : null,
    h("div", { class: "wd-facts small" },
      h("span", {}, f.step ? fmt.step(f.step) : "no step"),
      h("span", { class: "muted" }, secs),
      h("span", { class: "muted" }, `${sids.length} ${sids.length === 1 ? "scene" : "scenes"}`),
      h("span", { class: "muted" }, `${fmt.money(f.spend ? f.spend.total : 0)} spent`),
      f.finish && f.finish.state ? h("span", {}, `finish ${f.finish.state}`) : null),
    texts.length ? h("p", { class: "small wd-texts" }, "Waiting on you: ", texts.map((w, i) => [i ? ", " : "", textLink(L, w, f.id)])) : null,
    strip.el);
}

const TEXT_NAMES = { story: "the idea", script: "the script", song: "the song brief" };

/** A waiting idea, script or song brief as a link to its page (the song opens on a film's Idea). */
function textLink(L, w, fid) {
  return h("a", { href: textRowHref(L.project, w, fid) }, `${TEXT_NAMES[w.rung]}${w.review && w.review.v ? ` ${w.review.v}` : ""}`);
}

/** The world's own waiting text (the song brief, film null): one line under the title. */
function worldWaiting(L, films) {
  const song = arr(L.data.waiting).filter((w) => !w.film && !w.scene && !w.take && TEXT_NAMES[w.rung]);
  if (!song.length || !films.length) return null;
  return h("p", { class: "small wd-texts" }, "Waiting on you: ", song.map((w, i) => [i ? ", " : "", textLink(L, w, films[0].id)]));
}

function worldFacts(L) {
  const d = L.data;
  const f = d.format || {};
  const r = d.route || {};
  const spent = d.spend ? d.spend.takes_usd + d.spend.costs_usd : 0;
  const row = (k, v) => [h("dt", {}, k), h("dd", {}, v === null || v === undefined || v === "" ? h("span", { class: "faint" }, "not set") : String(v))];
  return sec("World settings", null, [button("Edit", { small: true, onClick: () => openProjectFacts(L.ctx) }), activityButton(L.ctx, "project", d.title || d.name), discussButton(L.ctx, "project", d.title || d.name)],
    h("dl", { class: "fl-facts" },
      row("Title", d.title), row("Folder", d.name),
      row("Aspect", f.aspect), row("Frames per second", f.fps), row("Default target length", f.target_length_s ? `${f.target_length_s} s` : null),
      row("Tempo", f.bpm ? `${f.bpm} bpm` : null), row("Metre", f.meter), row("Bar", f.bar_s ? `${f.bar_s} s` : null),
      row("Route", [r.video ? `video ${r.video}${r.platform ? ` via ${r.platform}` : ""}` : "", r.stills ? `stills ${r.stills}` : "", r.previs ? `pre-vis ${r.previs}` : ""].filter(Boolean).join(", ")),
      row("Spent in this world", `${fmt.money(spent)}${d.spend && d.spend.unpriced ? `, ${d.spend.unpriced} ${d.spend.unpriced === 1 ? "take" : "takes"} not priced` : ""}`)));
}

function assetCounts(L) {
  const a = L.data.assets || {};
  const films = arr(L.data.films);
  const first = films.length ? [...films].sort((x, y) => (x.order ?? 0) - (y.order ?? 0))[0].id : null;
  return sec("Assets", null, first ? [h("a", { class: "btn small", href: stepHref(L.project, first, "assets") }, "Open Assets")] : null,
    h("p", { class: "small muted wd-note" }, "Every film of this world shares these."),
    h("dl", { class: "fl-facts" },
      [["Cast", a.cast], ["Places", a.places], ["Locks", a.locks], ["Library", a.library]].map(([k, v]) => [h("dt", {}, k), h("dd", {}, countsWords(v))])));
}

function worldAttention(L) {
  const aff = L.extra.aff;
  const model = L.extra.model;
  if (!aff || !model) return h("p", { class: "small faint" }, "Out of date, flags and learnings could not be read.");
  const mine = (x) => itemFilm(x.item, L.data, model) === null;
  const affected = arr(aff.affected).filter(mine);
  const flags = arr(aff.flags).filter(mine);
  const open = flags.filter((f) => f.state === "open");
  const tasks = flags.filter((f) => f.state === "task");
  const learnings = [...arr(model.learnings)].sort((a, b) => (a.state === "open" ? 0 : 1) - (b.state === "open" ? 0 : 1));
  return [
    sec("Out of date", affected.length,
      affected.length ? [button("Review these with Claude", { small: true, onClick: () => reviewAll(L, affected) })] : null,
      affected.length ? affectedList(L.project, affected, model, null, (x) => {
        const said = L.ctx.ramify ? L.ctx.ramify(x.item, itemLabel(x.item, model), { note: `${x.text || x.kind || "out of date"}`.slice(0, 300) }) : "The review could not be started from here.";
        if (said !== "started") toast(said, "info");
      }, { rowLabel: "Review with Claude" }) : h("p", { class: "muted" }, "The world's cast, places, library and locks agree with what they were made from.")),
    sec("Flags", open.length + tasks.length, null,
      open.length || tasks.length ? [...open.map((f) => flagRow(L, f, false)), ...tasks.map((f) => flagRow(L, f, true))] : h("p", { class: "muted" }, "No open flags on the world's own things.")),
    sec("Learnings", learnings.length, null,
      learnings.length ? learnings.map((x) => learningRow(L, x)) : h("p", { class: "muted" }, "No learnings in this world yet."),
      learnComposer(L)),
  ];
}

function draw(L) {
  for (const s of L.strips) s.stop();
  L.strips = [];
  const d = L.data;
  const films = [...arr(d.films)].sort((a, b) => (a.order ?? 0) - (b.order ?? 0));
  const top = L.el.scrollTop;
  clear(L.el).appendChild(h("div", { class: "fl-work wd" },
    h("div", { class: "wd-head" },
      h("h1", { class: "wd-title" }, d.title || d.name),
      d.format_line ? h("p", { class: "small faint" }, d.format_line) : null,
      worldWaiting(L, films)),
    sec("Films", films.length, [button("New film", { kind: "primary small", onClick: () => openFilmAdd(L.ctx) })],
      films.length ? h("div", { class: "wd-films" }, films.map((f) => filmRow(L, f))) : h("p", { class: "muted" }, "No films in this world yet.")),
    backgroundSec(L.ctx, { title: "World background", text: d.background, empty: "Nothing yet. Backstory and context every film in this world should know.", op: "project.set" }),
    assetCounts(L),
    worldAttention(L),
    worldFacts(L),
    sec("Backup", null, null, L.backup.el)));
  L.el.scrollTop = top;
}

async function load(L) {
  const mine = ++L.seq;
  const [model, takes, run, aff] = await Promise.all([
    api.model(L.project).catch(() => null),
    api.takes(L.project).catch(() => null),
    api.run(L.project).catch(() => null),
    api.affected(L.project).catch(() => null),
  ]);
  if (live !== L || mine !== L.seq) return;
  L.extra = { model, takes, run, aff };
  // learningRow and flagRow read L.film.model and L.film.aff
  L.film = { model, aff, d: L.data };
  draw(L);
}

export default {
  async mount(el, ctx) {
    const L = { el, ctx, project: ctx.project, data: ctx.data, extra: { model: null, takes: null, run: null, aff: null }, film: { model: null, aff: null }, strips: [], busy: false, learn: null, seq: 0 };
    L.backup = backupBody(() => L.ctx);
    live = L;
    el.appendChild(h("div", { class: "muted" }, spinner(), " Reading the world..."));
    try {
      await load(L);
    } catch (e) {
      if (live === L) clear(el).appendChild(h("div", { class: "banner red" }, errorText(e)));
    }
  },
  async update(ctx) {
    const L = live;
    if (!L || ctx.project !== L.project) return;
    L.ctx = ctx;
    L.data = ctx.data;
    L.backup.reload(); // the change may have removed something
    try {
      await load(L);
    } catch {
      // the next poll says it again; the page keeps what it shows
    }
  },
  unmount() {
    if (live) for (const s of live.strips) s.stop();
    live = null;
  },
};
