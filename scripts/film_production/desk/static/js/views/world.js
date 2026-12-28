// barsheet: the world page (#/p/<world>): its films, each by its picture, with what waits or comes next; under them what a
// change left behind, when something is; and Settings, each folded with its one fact: the background (what Claude reads
// before it writes), session notes (/sessions), what the films share, real games and worlds (/sources), the contradictions
// between its texts (/contradictions), what was learned, who writes each step (/models), the money (/spend), the world's
// name, shape and tools, and its backup. An address opens its own. Also the film forms (new film, a film's settings and
// its removal), opened from here, from the film menu and from a film's page.

import { fieldOf } from "../kinds.js";
import { act, face } from "../icons.js";
import { api } from "../api.js";
import { h, add, clear, fmt, button, modal, spinner, errorText, moreMenu, toast } from "../ui.js";
import { activityItem, toastUndo, openUndo } from "../activity.js";
import { fieldForm, opAction, saveNotices } from "../form.js";
import { openProjectFacts } from "../forms.js";
import { stepHref } from "../nav.js";
import { setBar } from "../bar.js";
import { facePicture, standsAt } from "./board.js";
import { backupBody } from "../backups.js";
import { sessionsBody, openSessionAdd } from "../sessions.js";
import { whoAnswersSec } from "./models.js";
import { consistencyBody } from "./consistency.js";
import { ARRIVALS_FIELD } from "../arrivals.js";
import { outOfDateSec } from "../outofdate.js";
import { sourcesBody } from "../sources.js";
import { variantForm, filmMade } from "../forks.js";
import { foldSec, flagsSection, learningRow, learnComposer, itemFilm } from "./film.js";
import { inWords } from "../names.js";
import { ai } from "../models.js";

const arr = (x) => (Array.isArray(x) ? x : []);
let live = null; // {el, ctx, project, data, extra: {model, takes, run, aff, spend}, busy, learn, seq}

// ----------------------------------------------------------------------------- the film forms
const BUDGET = fieldOf("film", "budget").label;
const FILM_FIELDS = (adding) => [
  { key: "title", kind: "text", required: adding, says: ["title"] },
  { key: "about", kind: "area", rows: 3, hint: "What this film is, in a sentence or two." },
  { key: "aspect", kind: "text", placeholder: "16:9", says: ["aspect"] },
  { key: "fps", kind: "int", says: ["frame rate"] },
  { key: "length", kind: "num", clearable: !adding, hint: adding ? "Empty: what the world gives a new film." : "Empty clears it.", says: ["length"] },
  { key: "bpm", kind: "num", clearable: !adding, hint: `Of its song, in beats per minute; the length of a bar follows. ${adding ? "Empty: what the world gives a new film." : "Empty clears it."}`, says: ["tempo"] },
  { key: "meter", kind: "text", placeholder: "3/4", says: ["metre"] },
  { key: "budget", kind: "num", clearable: !adding, hint: `What you mean to spend on this film. The desk says when a version goes over it; only a take's own budget refuses one.${adding ? "" : " Empty clears it."}`, says: ["budget"] },
  { key: "order", kind: "int", says: ["order"] },
  ...(adding ? [] : [ARRIVALS_FIELD]),
];

const filmValues = (f) => ({ title: f.title || "", about: f.about || "", aspect: (f.format || {}).aspect || "", fps: (f.format || {}).fps ?? "", length: f.target_length_s ?? "", bpm: (f.format || {}).bpm ?? "", meter: (f.format || {}).meter || "", budget: f.budget_usd ?? "", order: f.order ?? "", review_arrivals: !!f.review_arrivals });

/** A dialog holding one film form, with the dialog's one "What does this touch?" box in its footer; `field`: the label
    of the field to start on. */
function filmDialog(title, build, field = null) {
  const body = h("div", { class: "fm-dialog" });
  const m = modal({ title, body, wide: true });
  add(body, build(m));
  const first = (field && body.querySelector(`[aria-label="${field}"]`)) || body.querySelector("input:not([type=checkbox]), textarea");
  if (first) first.focus();
  return m;
}

/** A new film asks for its title alone, and opens on its idea; the rest is on its own page. */
export function openFilmAdd(ctx) {
  let form = null;
  return filmDialog("New film", (m) => (form = fieldForm({
    project: ctx.project, op: "film.add", fields: FILM_FIELDS(true).filter((f) => f.key === "title"), values: { title: "" }, saveLabel: "Add the film", review: false,
    onSaved: async (res) => {
      const said = arr(res && res.change && res.change.fields).map((f) => /^film (\S+)\./.exec(f.field || "")).find(Boolean);
      const here = form.el.isConnected;
      if (here) m.close();
      await filmMade(ctx, said && said[1], here, "The film is made.", "idea");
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
      project: ctx.project, label: act("remove", f.forked_from ? "Remove this variant" : "Remove this film"), kind: "small danger", body: { op: "film.remove", fid },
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
/** What Claude should know before it writes for any film here; changed in a dialog. */
function backgroundFold(L) {
  const text = L.data.background || "";
  const edit = () => filmDialog("Background of the world", () => fieldForm({
    project: L.project, op: "project.set", fields: [{ key: "background", kind: "area", rows: 16, hint: `Backstory, context, anything ${ai()} should know before writing. Empty clears it.` }],
    values: { background: text }, onSaved: () => L.ctx.refreshAll().catch(() => {}),
  }).el);
  return foldSec(L, "Background", text ? `${ai()} reads it before it writes` : "nothing yet", [button(act("write", text ? "Edit" : "Write it"), { small: true, onClick: edit })],
    text ? h("p", { class: "fl-background" }, text) : h("p", { class: "muted" }, "Backstory and context every film in this world should know."));
}

// ----------------------------------------------------------------------------- the page
function countsWords(byState) {
  const c = byState || {};
  const n = Object.values(c).reduce((a, b) => a + (Number(b) || 0), 0);
  if (!n) return "none yet";
  return c.locked ? `${n}, ${c.locked === n ? "all" : c.locked} locked` : String(n);
}

/** One film by its picture, with what waits or comes next; its settings are on its own page. */
const filmCard = (L, f) => h("a", { class: "face-card", href: stepHref(L.project, f.id) }, facePicture(f.face),
  h("div", { class: "face-title" }, f.title || f.id),
  standsAt(f.waiting, f.next),
  h("div", { class: "small faint" }, [count(arr(f.scenes).length, "scene"), f.spend && f.spend.total ? `${spentWords(f)} spent` : "", f.forked_from ? `a variant of ${f.forked_from.title}` : ""].filter(Boolean).join(", ")));

function worldFacts(L) {
  const d = L.data;
  const f = d.format || {};
  const r = d.route || {};
  const row = (k, v) => [h("dt", {}, k), h("dd", {}, v === null || v === undefined || v === "" ? h("span", { class: "faint" }, "not set") : String(v))];
  return foldSec(L, "Name, shape and tools", String(d.format_line || "").split(" | ")[0] || "not set", [button(act("write"), { small: true, onClick: () => openProjectFacts(L.ctx) }), moreMenu("this world", [activityItem(L.ctx, "project", d.title || d.name)])],
    h("dl", { class: "fl-facts" },
      row("Title", d.title), row("Folder", d.name),
      row("Video model", [r.video, r.platform ? `over ${r.platform}` : ""].filter(Boolean).join(" ")), row("Picture model", r.stills), row("Pre-vis tool", r.previs),
      row("Campaign file", d.campaign_file),
      row("Keep removed for", d.bin_days ? `${d.bin_days} ${d.bin_days === 1 ? "day" : "days"}` : d.bin_days === 0 ? "for good" : "the set time cannot be read")),
    h("h3", { class: "wd-sub" }, "What a new film starts with"),
    h("p", { class: "small muted wd-note" }, "The films here keep their own. Change a film's on its page."),
    h("dl", { class: "fl-facts" },
      row("Aspect ratio", f.aspect), row("Frames per second", f.fps), row(fieldOf("film", "length").label, f.target_length_s ? `${f.target_length_s} s` : null),
      row("Tempo", f.bpm ? `${f.bpm} bpm` : null), row("Metre", f.meter), row("Bar", f.bar_s ? `${f.bar_s} s` : null)));
}

/** "$3.20", or "$3.20 of $50.00" when the film has a budget. Whether it is over is the server's word (film.over). */
export const spentWords = (f) => `${fmt.money(f && f.spend ? f.spend.total : 0)}${f && f.budget_usd ? ` of ${fmt.money(f.budget_usd)}` : ""}`;
export const overBudget = (f) => !!(f && f.over);
/** Bring the Spend section up: the top bar's link, pressed while the page is already on /spend. */
export const showSpend = () => { if (live && live.spendEl) { live.spendEl.open = true; live.spendEl.scrollIntoView({ block: "start" }); } };

const count = (n, one, more = `${one}s`) => `${n} ${n === 1 ? one : more}`;
const RUN_KINDS = { paid: ["paid version"], check: ["price check"], local: ["local render"], review: ["Gemini review"], voice: ["voice run"], fetch: ["fetched result"], turn: ["conversation turn"] };
const runWords = (runs) => Object.entries(RUN_KINDS).filter(([k]) => runs && runs[k]).map(([k, w]) => `${count(runs[k].n, ...w)}, ${runs[k].took}`).join("; ");
const OUTSIDE = { sent: "sent, not fetched yet", asked: "no answer: it may have been charged", here: "arrived, not in the ledger yet", log: "in the take log only", unread: "cannot be read, so its cost is not known" };
/** Versions paid for that the ledger does not hold, each on its own line. */
const outsideRows = (rows) => arr(rows).map((r) => h("span", { class: "small" },
  `${fmt.money(r.usd)}${r.usd !== null && r.estimated ? " (estimated)" : ""}: ${inWords(r.job.startsWith("library:") ? r.job : `job:${r.job}`)}${r.take === null ? "" : `, ${r.job.startsWith("library:") ? "picture" : "version"} ${r.take}`}`, h("span", { class: "muted" }, `, ${OUTSIDE[r.state]}`)));

/** Every dollar of the world: each film against its budget with its jobs, the versions the ledger does not hold, the costs
    that belong to no film's job, and what the desk's timed runs took. The parts add up to the total. */
function spendSec(L) {
  const S = L.extra.spend;
  if (!S) return foldSec(L, "Money spent", "could not be read", null, h("p", { class: "small faint" }, "The spend could not be read."));
  const jobRows = (jobs, fid) => h("table", { class: "wd-spend" },
    h("thead", {}, h("tr", {}, ["Take", "Versions", "Spent", "Budget"].map((x) => h("th", { attrs: { scope: "col" } }, x)))),
    h("tbody", {}, jobs.map((j) => {
      const cost = arr(j.costs).reduce((n, c) => n + (Number(c.usd) || 0), 0);
      return h("tr", {},
        h("td", {}, fid ? h("a", { href: stepHref(L.project, fid, "shoot", j.id) }, inWords(`job:${j.id}`)) : inWords(`job:${j.id}`)),
        h("td", {}, String(j.takes), j.unpriced ? `, ${j.unpriced} not priced` : ""),
        h("td", {}, fmt.money(j.usd + cost), cost ? ` (${fmt.money(cost)} in other costs)` : ""),
        h("td", { class: j.cap_over ? "red" : "" }, j.cap_usd === null ? "none" : fmt.money(j.cap_usd)));
    })));
  const jobsOf = (jobs, fid) => (jobs.length ? h("details", { class: "small", open: L.openJobs.has(fid), on: { toggle: (e) => L.openJobs[e.currentTarget.open ? "add" : "delete"](fid) } }, h("summary", {}, count(jobs.length, "take")), jobRows(jobs, fid)) : null);
  const filmRowOf = (f) => {
    const pct = f.budget_usd ? (f.spend.total / f.budget_usd) * 100 : 0;
    return h("div", { class: "fl-row" },
      h("div", { class: "fl-row-text" },
        h("b", {}, f.title || f.id),
        h("span", { class: overBudget(f) ? "red" : "" }, `${spentWords(f)}${overBudget(f) ? `: ${fmt.money(f.over)} over the budget` : f.budget_usd ? "" : ", no budget set"}`,
          f.spend.unpriced ? h("span", { class: "muted" }, `, ${count(f.spend.unpriced, "version")} not priced`) : null),
        f.budget_usd ? h("div", { class: `meter${overBudget(f) ? " over" : pct >= 80 ? " near" : ""}`, attrs: { role: "meter", "aria-valuemin": "0", "aria-valuemax": String(f.budget_usd), "aria-valuenow": String(Math.min(f.spend.total, f.budget_usd)), "aria-label": `Spend of ${f.title || f.id} against its budget` } }, h("span", { style: { width: `${Math.min(100, pct)}%` } })) : null,
        outsideRows(f.outside),
        f.removed && f.removed.takes ? h("span", { class: "small" }, `${fmt.money(f.removed.usd)} of it in ${count(f.removed.takes, "version")} you removed`) : null,
        jobsOf(arr(f.jobs), f.id)),
      h("div", { class: "fl-row-acts" }, button(act("budget", f.budget_usd ? "Change the budget" : "Set a budget"), { small: true, title: `Budget of ${f.title || f.id}`, onClick: () => openFilmSettings(L.ctx, f.id, BUDGET) })));
  };
  const [real, standIn] = [runWords(S.runs && S.runs.real), runWords(S.runs && S.runs.stand_in)];
  return foldSec(L, "Money spent", fmt.money(S.total), null,
    h("p", {}, h("b", {}, fmt.money(S.total)), ` in this world: ${fmt.money(S.takes)} in versions, ${fmt.money(S.costs)} in other costs${S.outside_usd ? `, ${fmt.money(S.outside_usd)} in versions the ledger does not hold` : ""}${S.unpriced ? `; ${count(S.unpriced, "version")} not priced` : ""}.`),
    arr(S.films).map(filmRowOf),
    arr(S.removed).length ? h("div", { class: "fl-row" }, h("div", { class: "fl-row-text" }, h("b", {}, "What was removed"),
      S.removed.map((f) => h("span", {}, `${f.title || f.id}: ${fmt.money(f.usd)} in ${count(f.takes, "version")}${f.unpriced ? `, ${f.unpriced} not priced` : ""}`, h("span", { class: "muted" }, `, removed ${fmt.date(f.date)}`))))) : null,
    arr(S.loose).length ? h("div", { class: "fl-row" }, h("div", { class: "fl-row-text" }, h("b", {}, "Scenes in no film"), jobRows(S.loose, null))) : null,
    arr(S.outside).length ? h("div", { class: "fl-row" }, h("div", { class: "fl-row-text" }, h("b", {}, "Of no film, paid for and not in the ledger"), outsideRows(S.outside))) : null,
    arr(S.other).length ? h("div", { class: "fl-row" }, h("div", { class: "fl-row-text" }, h("b", {}, "Costs that belong to no film's take"),
      S.other.map((c) => h("span", {}, `${fmt.money(c.usd)}: ${c.what || "no words"}`, h("span", { class: "muted" }, `, ${fmt.date(c.date)}`))))) : null,
    h("p", { class: "small muted wd-note" }, real ? `Time spent by the runs this desk has timed: ${real}.` : "No run has been timed in this world yet."),
    standIn ? h("p", { class: "small muted wd-note" }, `Stand-in tools, not counted there: ${standIn}.`) : null);
}

function assetCounts(L) {
  const a = L.data.assets || {};
  const films = arr(L.data.films);
  const first = films.length ? [...films].sort((x, y) => (x.order ?? 0) - (y.order ?? 0))[0].id : null;
  const n = (by) => Object.values(by || {}).reduce((x, y) => x + (Number(y) || 0), 0);
  return foldSec(L, "People, places and pictures", `${count(n(a.cast), "character")}, ${count(n(a.places), "place")}, ${count(n(a.props), "prop")}, ${count(n(a.library), "picture")}`, first ? [h("a", { class: "btn small", href: stepHref(L.project, first, "assets") }, face(act("open", "Open Assets")))] : null,
    h("p", { class: "small muted wd-note" }, "Every film of this world shares these."),
    h("dl", { class: "fl-facts" },
      [["Characters", a.cast], ["Places", a.places], ["Props", a.props], ["Fixed words", a.locks], ["Pictures and files", a.library]].map(([k, v]) => [h("dt", {}, k), h("dd", {}, countsWords(v))])));
}

/** Every real game or world the designs here belong to (#/p/<world>/sources). */
function sourcesSec(L, films) {
  const { count: n, el } = sourcesBody(L.extra.model, L.project, films.length ? films[0].id : null);
  return foldSec(L, "Real games and worlds", String(n), null, el);
}

/** Under the films, only when there is some: what a change left behind, and the flags on the world's own things. */
function worldAttention(L) {
  const aff = L.extra.aff;
  const model = L.extra.model;
  if (!aff || !model) return h("p", { class: "small faint" }, "What is out of date and what is flagged could not be read.");
  const flags = arr(aff.flags).filter((x) => itemFilm(x.item, L.data, model) === null);
  return [L.staleEl = outOfDateSec(L), flags.some((f) => ["open", "task"].includes(f.state)) ? flagsSection(L, flags, "") : null];
}

function learningsSec(L) {
  if (!L.extra.model) return null; // the open part says that they could not be read
  const learnings = [...arr(L.extra.model.learnings)].sort((a, b) => (a.state === "open" ? 0 : 1) - (b.state === "open" ? 0 : 1));
  const open = learnings.filter((x) => (x.state || "open") === "open").length;
  return foldSec(L, "What was learned", open ? `${open} to keep or drop${learnings.length > open ? `, ${learnings.length} in all` : ""}` : learnings.length || "nothing yet", null,
    learnings.length ? learnings.map((x) => learningRow(L, x)) : h("p", { class: "muted" }, "No learnings in this world yet."),
    learnComposer(L));
}

// #/p/<world>/<address> -> the fold it opens
const AT = { spend: "Money spent", sessions: "Session notes", models: "Who writes each step", contradictions: "Contradictions", sources: "Real games and worlds" };

function draw(L) {
  const d = L.data;
  const films = [...arr(d.films)].sort((a, b) => (a.order ?? 0) - (b.order ?? 0));
  const top = L.el.scrollTop;
  const at = arr(L.ctx.params)[0] || "";
  if (L.at !== at && AT[at]) L.folds.add(AT[at]);
  const spend = L.spendEl = spendSec(L);
  const notes = foldSec(L, "Session notes", L.sessions.fact, [button(act("new", "Add session notes"), { small: true, onClick: () => openSessionAdd(L.ctx) })], L.sessions.el);
  const models = whoAnswersSec(L);
  const contradictions = foldSec(L, "Contradictions", L.check.fact, null, L.check.el);
  const sources = sourcesSec(L, films);
  clear(L.el).appendChild(h("div", { class: "fl-work wd" },
    h("h1", {}, d.title || d.name),
    films.length ? h("div", { class: "face-grid" }, films.map((f) => filmCard(L, f))) : h("p", { class: "muted" }, "No films in this world yet."),
    worldAttention(L),
    h("h2", {}, "Settings"),
    backgroundFold(L),
    notes,
    assetCounts(L),
    sources,
    contradictions,
    learningsSec(L),
    models,
    spend,
    worldFacts(L),
    foldSec(L, "Backup", L.backup.fact, null, L.backup.el)));
  setBar({ state: count(films.length, "film"), what: "this world", main: { label: act("new", "New film"), onClick: () => openFilmAdd(L.ctx) },
    more: [[act("undo"), () => openUndo(L.ctx, { item: "project", label: d.title || d.name })], activityItem(L.ctx, "project", d.title || d.name)] });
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
    const L = { el, ctx, project: ctx.project, data: ctx.data, extra: { model: null, takes: null, run: null, aff: null, spend: null }, at: "", openJobs: new Set(), folds: new Set(), film: { model: null, aff: null }, busy: false, learn: null, seq: 0 };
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
        live.check.stop();
    }
    live = null;
  },
};
