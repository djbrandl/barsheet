// barsheet: the world page (#/p/<world>). The world's films as rows, each with its small strip, its step, its seconds,
// its spend and what waits; New film; its session notes (#/p/<world>/sessions, sessions.js); the spend, dollar by dollar (#/p/<world>/spend);
// who answers each step (#/p/<world>/models); the contradictions between its texts (#/p/<world>/contradictions); the world's settings; its cast, places, locks and library counted by state;
// what is out of date in every film and in the world's own things (#/p/<world>/out-of-date); its flags; its learnings. The films, what
// is out of date, the flags and the background are open; the rest is folded, each with its one fact, and opens at its address. Also the film forms (new film, a film's
// settings and its removal), opened from here, from the film menu and from a film's strip.

import { api } from "../api.js";
import { h, add, clear, fmt, button, modal, spinner, errorText, discussButton, toast } from "../ui.js";
import { activityButton, toastUndo } from "../activity.js";
import { fieldForm, opAction, ramifyToggle, withDialogRamify, itemLabel, saveNotices } from "../form.js";
import { openProjectFacts } from "../forms.js";
import { stepHref } from "../nav.js";
import { layFilm, buildStrip } from "../filmstrip.js";
import { backupBody } from "../backups.js";
import { sessionsBody, openSessionAdd } from "../sessions.js";
import { whoAnswersSec } from "./models.js";
import { consistencyBody } from "./consistency.js";
import { ARRIVALS_FIELD } from "../arrivals.js";
import { outOfDateSec } from "../outofdate.js";
import { sourcesBody } from "../sources.js";
import { variantOf, variantForm, filmMade } from "../forks.js";
import { sec, foldSec, flagsSection, learningRow, learnComposer, itemFilm } from "./film.js";

const arr = (x) => (Array.isArray(x) ? x : []);
let live = null; // {el, ctx, project, data, extra: {model, takes, run, aff, spend}, strips, busy, learn, seq}

// ----------------------------------------------------------------------------- the film forms
const BUDGET = "Budget (dollars)";
const FILM_FIELDS = (adding) => [
  { key: "title", label: "Title", kind: "text", required: adding, says: ["title"] },
  { key: "about", label: "About", kind: "area", rows: 3, hint: "What this film is, in a sentence or two." },
  { key: "length", label: "Target length (seconds)", kind: "num", clearable: !adding, hint: adding ? "Empty: the world's format length." : "Empty clears it.", says: ["length"] },
  { key: "budget", label: BUDGET, kind: "num", clearable: !adding, hint: `What you mean to spend on this film. The desk says when a take goes over it; only a job's cap refuses one.${adding ? "" : " Empty clears it."}`, says: ["budget"] },
  { key: "order", label: "Order among the films", kind: "int", says: ["order"] },
  ...(adding ? [] : [ARRIVALS_FIELD]),
];

const filmValues = (f) => ({ title: f.title || "", about: f.about || "", length: f.target_length_s ?? "", budget: f.budget_usd ?? "", order: f.order ?? "", review_arrivals: !!f.review_arrivals });

/** A dialog holding one film form, with the dialog's one "What does this touch?" box in its footer; `field`: the label
    of the field to start on. */
function filmDialog(title, build, field = null) {
  const ramify = ramifyToggle();
  const body = h("div", { class: "fm-dialog" });
  const m = modal({ title, body, wide: true, foot: [ramify.el] });
  withDialogRamify(ramify, () => add(body, build(m)));
  const first = (field && body.querySelector(`[aria-label="${field}"]`)) || body.querySelector("input:not([type=checkbox]), textarea");
  if (first) first.focus();
  return m;
}

/** New film (film.add): its title, about, target length and order. The new film's strip opens after the save. */
export function openFilmAdd(ctx) {
  let form = null;
  return filmDialog("New film", (m) => (form = fieldForm({
    project: ctx.project, op: "film.add", fields: FILM_FIELDS(true), values: { title: "", about: "", length: "", budget: "", order: "" }, saveLabel: "Add the film",
    onSaved: async (res) => {
      const said = arr(res && res.change && res.change.fields).map((f) => /^film (\S+)\./.exec(f.field || "")).find(Boolean);
      const here = form.el.isConnected;
      if (here) m.close();
      await filmMade(ctx, said && said[1], here, said ? `Film ${said[1]} is made.` : "The film is made.");
    },
  })).el);
}

/** A film's settings (film.set) and its removal (film.remove: whole, on one press, and Undo brings it back). */
export function openFilmSettings(ctx, fid, field = null) {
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
      project: ctx.project, label: f.forked_from ? "Remove this variant" : "Remove this film", kind: "small danger", body: { op: "film.remove", fid },
      onDone: async (res) => {
        m.close();
        toastUndo(ctx, [`${f.title || fid} is removed, with all it holds. Its files stay, and what was paid stays in the spend.`, ...saveNotices(res)].join(" "), { n: res.change && res.change.n, item: "project", label: "the world" });
        ctx.navigate(stepHref(ctx.project, null));
        await ctx.refreshAll().catch(() => {});
      },
    });
    return h("div", {}, form.el, variantForm(ctx, f, () => m.close(), form), h("div", { class: "fm-danger" }, remove.el));
  }, field);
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
  // planned: the sum of the film's scenes' planned_s, as its strip lays them out
  const target = f.target_length_s ? `${f.target_length_s} s target` : "";
  const secs = lay.planned !== null ? [`${lay.planned} s planned`, target].filter(Boolean).join(" of ") : ["no length yet", target].filter(Boolean).join("; ");
  return h("div", { class: "wd-film" },
    h("div", { class: "wd-film-head" },
      h("a", { class: "wd-film-title", href }, f.title || f.id),
      h("span", { class: "small faint mono" }, f.id),
      f.forked_from ? h("span", { class: "small muted" }, variantOf(L.project, f)) : null,
      f.waiting ? h("span", { class: "wd-wait" }, `${f.waiting} ${f.waiting === 1 ? "waits" : "wait"} on you`) : null,
      h("span", { class: "spacer" }),
      button("Settings", { small: true, title: `Settings of ${f.title || f.id}`, onClick: () => openFilmSettings(L.ctx, f.id) }),
      h("a", { class: "btn small", href }, "Open")),
    f.about ? h("p", { class: "small muted wd-about" }, f.about) : null,
    h("div", { class: "wd-facts small" },
      h("span", {}, f.step ? fmt.step(f.step) : "no step"),
      h("span", { class: "muted" }, secs),
      h("span", { class: "muted" }, `${sids.length} ${sids.length === 1 ? "scene" : "scenes"}`),
      h("span", { class: "muted" }, `${spentWords(f)} spent`),
      f.finish && f.finish.state ? h("span", {}, `finish ${f.finish.state}`) : null),
    strip.el);
}

function worldFacts(L) {
  const d = L.data;
  const f = d.format || {};
  const r = d.route || {};
  const row = (k, v) => [h("dt", {}, k), h("dd", {}, v === null || v === undefined || v === "" ? h("span", { class: "faint" }, "not set") : String(v))];
  return foldSec(L, "World settings", d.format_line || "not set", [button("Edit", { small: true, onClick: () => openProjectFacts(L.ctx) }), activityButton(L.ctx, "project", d.title || d.name), discussButton(L.ctx, "project", d.title || d.name)],
    h("dl", { class: "fl-facts" },
      row("Title", d.title), row("Folder", d.name),
      row("Aspect", f.aspect), row("Frames per second", f.fps), row("Default target length", f.target_length_s ? `${f.target_length_s} s` : null),
      row("Tempo", f.bpm ? `${f.bpm} bpm` : null), row("Metre", f.meter), row("Bar", f.bar_s ? `${f.bar_s} s` : null),
      row("Route", [r.video ? `video ${r.video}${r.platform ? ` via ${r.platform}` : ""}` : "", r.stills ? `stills ${r.stills}` : "", r.previs ? `pre-vis ${r.previs}` : ""].filter(Boolean).join(", ")),
      row("Campaign file", d.campaign_file),
      row("Removed things", d.bin_days ? `kept ${d.bin_days} ${d.bin_days === 1 ? "day" : "days"}` : d.bin_days === 0 ? "kept for good" : "kept: the set time cannot be read")));
}

/** "$3.20", or "$3.20 of $50.00" when the film has a budget. Whether it is over is the server's word (film.over). */
export const spentWords = (f) => `${fmt.money(f && f.spend ? f.spend.total : 0)}${f && f.budget_usd ? ` of ${fmt.money(f.budget_usd)}` : ""}`;
export const overBudget = (f) => !!(f && f.over);
/** Bring the Spend section up: the top bar's link, pressed while the page is already on /spend. */
export const showSpend = () => { if (live && live.spendEl) { live.spendEl.open = true; live.spendEl.scrollIntoView({ block: "start" }); } };

const count = (n, one, more = `${one}s`) => `${n} ${n === 1 ? one : more}`;
const RUN_KINDS = { paid: ["paid take"], check: ["price check"], local: ["local render"], review: ["Gemini review"], voice: ["voice run"], fetch: ["fetched result"], turn: ["conversation turn"] };
const runWords = (runs) => Object.entries(RUN_KINDS).filter(([k]) => runs && runs[k]).map(([k, w]) => `${count(runs[k].n, ...w)}, ${runs[k].took}`).join("; ");
const OUTSIDE = { sent: "sent, not fetched yet", asked: "no answer: it may have been charged", here: "arrived, not in the ledger yet", log: "in the take log only", unread: "cannot be read, so its cost is not known" };
/** Takes paid for that the ledger does not hold, each on its own line. */
const outsideRows = (rows) => arr(rows).map((r) => h("span", { class: "small" },
  `${fmt.money(r.usd)}${r.usd !== null && r.estimated ? " (estimated)" : ""}: ${r.job}${r.take === null ? "" : ` take ${r.take}`}`, h("span", { class: "muted" }, `, ${OUTSIDE[r.state]}`)));

/** Every dollar of the world: each film against its budget with its jobs, the takes the ledger does not hold, the costs
    that belong to no film's job, and what the desk's timed runs took. The parts add up to the total. */
function spendSec(L) {
  const S = L.extra.spend;
  if (!S) return foldSec(L, "Spend", "could not be read", null, h("p", { class: "small faint" }, "The spend could not be read."));
  const jobRows = (jobs, fid) => h("table", { class: "wd-spend" },
    h("thead", {}, h("tr", {}, ["Job", "Takes", "Spent", "Cap"].map((x) => h("th", { attrs: { scope: "col" } }, x)))),
    h("tbody", {}, jobs.map((j) => {
      const cost = arr(j.costs).reduce((n, c) => n + (Number(c.usd) || 0), 0);
      return h("tr", {},
        h("td", {}, fid ? h("a", { href: stepHref(L.project, fid, "shots", j.id) }, j.id) : j.id),
        h("td", {}, String(j.takes), j.unpriced ? `, ${j.unpriced} not priced` : ""),
        h("td", {}, fmt.money(j.usd + cost), cost ? ` (${fmt.money(cost)} in other costs)` : ""),
        h("td", { class: j.cap_over ? "red" : "" }, j.cap_usd === null ? "no cap" : fmt.money(j.cap_usd)));
    })));
  const jobsOf = (jobs, fid) => (jobs.length ? h("details", { class: "small", open: L.openJobs.has(fid), on: { toggle: (e) => L.openJobs[e.currentTarget.open ? "add" : "delete"](fid) } }, h("summary", {}, count(jobs.length, "job")), jobRows(jobs, fid)) : null);
  const filmRowOf = (f) => {
    const pct = f.budget_usd ? (f.spend.total / f.budget_usd) * 100 : 0;
    return h("div", { class: "fl-row" },
      h("div", { class: "fl-row-text" },
        h("b", {}, f.title || f.id),
        h("span", { class: overBudget(f) ? "red" : "" }, `${spentWords(f)}${overBudget(f) ? `: ${fmt.money(f.over)} over the budget` : f.budget_usd ? "" : ", no budget set"}`,
          f.spend.unpriced ? h("span", { class: "muted" }, `, ${count(f.spend.unpriced, "take")} not priced`) : null),
        f.budget_usd ? h("div", { class: `meter${overBudget(f) ? " over" : pct >= 80 ? " near" : ""}`, attrs: { role: "meter", "aria-valuemin": "0", "aria-valuemax": String(f.budget_usd), "aria-valuenow": String(Math.min(f.spend.total, f.budget_usd)), "aria-label": `Spend of ${f.title || f.id} against its budget` } }, h("span", { style: { width: `${Math.min(100, pct)}%` } })) : null,
        outsideRows(f.outside),
        jobsOf(arr(f.jobs), f.id)),
      h("div", { class: "fl-row-acts" }, button(f.budget_usd ? "Change the budget" : "Set a budget", { small: true, title: `Budget of ${f.title || f.id}`, onClick: () => openFilmSettings(L.ctx, f.id, BUDGET) })));
  };
  const [real, standIn] = [runWords(S.runs && S.runs.real), runWords(S.runs && S.runs.stand_in)];
  return foldSec(L, "Spend", fmt.money(S.total), null,
    h("p", {}, h("b", {}, fmt.money(S.total)), ` in this world: ${fmt.money(S.takes)} in takes, ${fmt.money(S.costs)} in other costs${S.outside_usd ? `, ${fmt.money(S.outside_usd)} in takes the ledger does not hold` : ""}${S.unpriced ? `; ${count(S.unpriced, "take")} not priced` : ""}.`),
    arr(S.films).map(filmRowOf),
    arr(S.removed).length ? h("div", { class: "fl-row" }, h("div", { class: "fl-row-text" }, h("b", {}, "Films that were removed"),
      S.removed.map((f) => h("span", {}, `${f.title || f.id}: ${fmt.money(f.usd)} in ${count(f.takes, "take")}${f.unpriced ? `, ${f.unpriced} not priced` : ""}`, h("span", { class: "muted" }, `, removed ${fmt.date(f.date)}`))))) : null,
    arr(S.loose).length ? h("div", { class: "fl-row" }, h("div", { class: "fl-row-text" }, h("b", {}, "Scenes in no film"), jobRows(S.loose, null))) : null,
    arr(S.outside).length ? h("div", { class: "fl-row" }, h("div", { class: "fl-row-text" }, h("b", {}, "Takes of no film, not in the ledger"), outsideRows(S.outside))) : null,
    arr(S.other).length ? h("div", { class: "fl-row" }, h("div", { class: "fl-row-text" }, h("b", {}, "Costs that belong to no film's job"),
      S.other.map((c) => h("span", {}, `${fmt.money(c.usd)}: ${c.what || "no words"}`, h("span", { class: "muted" }, `, ${fmt.date(c.date)}`))))) : null,
    h("p", { class: "small muted wd-note" }, real ? `Time spent by the runs this desk has timed: ${real}.` : "No run has been timed in this world yet."),
    standIn ? h("p", { class: "small muted wd-note" }, `Stand-in tools, not counted there: ${standIn}.`) : null);
}

function assetCounts(L) {
  const a = L.data.assets || {};
  const films = arr(L.data.films);
  const first = films.length ? [...films].sort((x, y) => (x.order ?? 0) - (y.order ?? 0))[0].id : null;
  const n = (by) => Object.values(by || {}).reduce((x, y) => x + (Number(y) || 0), 0);
  return foldSec(L, "Assets", `${n(a.cast)} cast, ${count(n(a.places), "place")}, ${n(a.library)} in the library`, first ? [h("a", { class: "btn small", href: stepHref(L.project, first, "assets") }, "Open Assets")] : null,
    h("p", { class: "small muted wd-note" }, "Every film of this world shares these."),
    h("dl", { class: "fl-facts" },
      [["Cast", a.cast], ["Places", a.places], ["Locks", a.locks], ["Library", a.library]].map(([k, v]) => [h("dt", {}, k), h("dd", {}, countsWords(v))])));
}

/** Every real game or world the designs here belong to (#/p/<world>/sources). */
function sourcesSec(L, films) {
  const { count: n, el } = sourcesBody(L.extra.model, L.project, films.length ? films[0].id : null);
  return foldSec(L, "Real games and worlds", String(n), null, el);
}

/** What is open under the films: out of date and flags. The learnings fold with the rest. */
function worldAttention(L) {
  const aff = L.extra.aff;
  const model = L.extra.model;
  if (!aff || !model) return h("p", { class: "small faint" }, "Out of date, flags and learnings could not be read.");
  const mine = (x) => itemFilm(x.item, L.data, model) === null;
  return [
    L.staleEl = outOfDateSec(L),
    flagsSection(L, arr(aff.flags).filter(mine), "No open flags on the world's own things."),
  ];
}

function learningsSec(L) {
  if (!L.extra.model) return null; // the open part says that they could not be read
  const learnings = [...arr(L.extra.model.learnings)].sort((a, b) => (a.state === "open" ? 0 : 1) - (b.state === "open" ? 0 : 1));
  const open = learnings.filter((x) => (x.state || "open") === "open").length;
  return foldSec(L, "Learnings", `${learnings.length}${open ? `, ${open} open` : ""}`, null,
    learnings.length ? learnings.map((x) => learningRow(L, x)) : h("p", { class: "muted" }, "No learnings in this world yet."),
    learnComposer(L));
}

// #/p/<world>/<address> -> the fold it opens
const AT = { spend: "Spend", sessions: "Session notes", models: "Who answers", contradictions: "Contradictions", sources: "Real games and worlds" };

function draw(L) {
  for (const s of L.strips) s.stop();
  L.strips = [];
  const d = L.data;
  const films = [...arr(d.films)].sort((a, b) => (a.order ?? 0) - (b.order ?? 0));
  const top = L.el.scrollTop;
  const at = arr(L.ctx.params)[0] || "";
  if (L.at !== at && AT[at]) L.folds.add(AT[at]);
  const spend = L.spendEl = spendSec(L);
  const notes = foldSec(L, "Session notes", L.sessions.fact, [button("Add session notes", { small: true, onClick: () => openSessionAdd(L.ctx) })], L.sessions.el);
  const models = whoAnswersSec(L);
  const contradictions = foldSec(L, "Contradictions", L.check.fact, null, L.check.el);
  const sources = sourcesSec(L, films);
  clear(L.el).appendChild(h("div", { class: "fl-work wd" },
    h("div", { class: "wd-head" },
      h("h1", { class: "wd-title" }, d.title || d.name),
      d.format_line ? h("p", { class: "small faint" }, d.format_line) : null),
    sec("Films", films.length, [button("New film", { kind: "primary small", onClick: () => openFilmAdd(L.ctx) })],
      films.length ? h("div", { class: "wd-films" }, films.map((f) => filmRow(L, f))) : h("p", { class: "muted" }, "No films in this world yet.")),
    worldAttention(L),
    backgroundSec(L.ctx, { title: "World background", text: d.background, empty: "Nothing yet. Backstory and context every film in this world should know.", op: "project.set" }),
    notes,
    spend,
    assetCounts(L),
    sources,
    contradictions,
    learningsSec(L),
    models,
    worldFacts(L),
    foldSec(L, "Backup", L.backup.fact, null, L.backup.el)));
  L.el.scrollTop = top;
  if (L.at !== at && at) ({ spend, sessions: notes, models, contradictions, sources, "out-of-date": L.staleEl }[at] || L.el).scrollIntoView({ block: "start" });
  L.at = at;
}

async function load(L) {
  const mine = ++L.seq;
  const [model, takes, run, aff, spend] = await Promise.all([
    api.model(L.project).catch(() => null),
    api.takes(L.project).catch(() => null),
    api.run(L.project).catch(() => null),
    api.affected(L.project).catch(() => null),
    api.spend(L.project).catch(() => null),
  ]);
  if (live !== L || mine !== L.seq) return;
  L.extra = { model, takes, run, aff, spend };
  // learningRow and the flag rows read L.film.model and L.film.aff
  L.film = { model, aff, d: L.data };
  draw(L);
}

export default {
  async mount(el, ctx) {
    const L = { el, ctx, project: ctx.project, data: ctx.data, extra: { model: null, takes: null, run: null, aff: null, spend: null }, at: "", openJobs: new Set(), folds: new Set(), film: { model: null, aff: null }, strips: [], busy: false, learn: null, seq: 0 };
    L.backup = backupBody(() => L.ctx);
    L.sessions = sessionsBody(() => L.ctx);
    L.check = consistencyBody(() => L.ctx);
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
    L.sessions.reload();
    L.check.reload();
    try {
      await load(L);
    } catch {
      // the next poll says it again; the page keeps what it shows
    }
  },
  unmount() {
    if (live) {
      for (const s of live.strips) s.stop();
      live.check.stop();
    }
    live = null;
  },
};
