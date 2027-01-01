// barsheet: the world page (#/p/<world>). At the left the world itself: its fields, one form with one Update and one Cancel in the
// bar, its background (what Claude reads before it writes) and what a new film starts with. At the right its films, each by its
// picture, with what waits or comes next; what a change left behind, when something is; and, each folded with its one fact: session
// notes (/sessions), what the films share, real games and worlds (/sources), the contradictions between its texts
// (/contradictions), what was learned, who writes each step (/models), the money (/spend) and its backup. An address opens its
// own. Also the dialog of a new film, opened from here, from the film menu and from a film's page.

import { fieldOf } from "../kinds.js";
import { act, face } from "../icons.js";
import { api } from "../api.js";
import { h, clear, field, fmt, button, spinner, errorText } from "../ui.js";
import { activityItem, undoItem } from "../activity.js";
import { smallForm, makersOf } from "../forms.js";
import { stepHref } from "../nav.js";
import { redraw, props, columns, plainHead } from "../thing.js";
import { facePicture, standsAt } from "./board.js";
import { backupBody } from "../backups.js";
import { sessionsBody, openSessionAdd } from "../sessions.js";
import { whoAnswersSec } from "./models.js";
import { consistencyBody } from "./consistency.js";
import { outOfDateSec } from "../outofdate.js";
import { sourcesBody } from "../sources.js";
import { madeFilm, filmMade } from "../forks.js";
import { pageForm, setFormBar, amount, needed, foldSec, flagsSection, learningRow, learnComposer, itemFilm, showBudget } from "./film.js";
import { inWords } from "../names.js";
import { modelName } from "../models.js";

const arr = (x) => (Array.isArray(x) ? x : []);
let live = null; // {el, box, ctx, project, data, extra: {model, takes, run, aff, spend}, parts: {address: its fold}, busy, learn, seq}

// ----------------------------------------------------------------------------- a new film
/** It asks for its title alone, and opens on its idea; the rest is on its own page. */
export function openFilmAdd(ctx) {
  const title = h("input", { class: "input", type: "text" });
  smallForm({ title: act("add_film").words, body: field(fieldOf("film", "title").label, title), first: title, needs: "Give the film a title.", label: act("add_film"), send: async () => {
    const res = await api.set(ctx.project, { op: "film.add", title: title.value.trim() });
    await filmMade(ctx, madeFilm(res), title.isConnected, "The film is made."); // its bar sheet: the ways to start stand there
  } });
}

// ----------------------------------------------------------------------------- the page
function countsWords(byState) {
  const c = byState || {};
  const n = Object.values(c).reduce((a, b) => a + (Number(b) || 0), 0);
  if (!n) return "none yet";
  return c.locked ? `${n}, ${c.locked === n ? "all" : c.locked} locked` : String(n);
}

/** One film by its picture, with what waits or comes next; its fields are on its own page. */
const filmCard = (L, f) => h("a", { class: "face-card", href: stepHref(L.project, f.id) }, facePicture(f.face),
  h("div", { class: "face-title" }, f.title || f.id),
  standsAt(f.waiting, f.next),
  h("div", { class: "small faint" }, [count(arr(f.scenes).length, "scene"), f.spend && f.spend.total ? `${spentWords(f)} spent` : "", f.forked_from ? `a variant of ${f.forked_from.title}` : ""].filter(Boolean).join(", ")));

const worldForm = (L) => pageForm(L.ctx, "project", "Saved.");

/** Every field of the world, one form: its own, then what a new film starts with. */
function worldProps(L) {
  const d = L.data;
  const f = d.format || {};
  const r = d.route || {};
  const row = (key, kind, value, more = {}) => ({ key, kind, value, of: "world", body: (v) => ({ op: "project.set", [key]: v }), ...more });
  const says = (key, words) => ({ key, of: "world", node: h("div", { class: "props-say" }, words) });
  const { F } = worldForm(L);
  const makers = makersOf(L.extra.model).map((m) => [m.route, m.label]);
  const budgets = arr(d.films).filter((x) => x.budget_usd);
  return [props(L.ctx, "project", [
    row("title", "text", d.title, { parse: needed("Give the world a title.") }),
    says("folder", d.name),
    row("background", "area", d.background),
    row("video", "text", r.video),
    row("platform", "text", r.platform),
    row("stills", "select", r.stills || "", { options: [["", "Not set"], ...makers] }),
    row("previs", "text", r.previs),
    row("campaign_file", "text", d.campaign_file, { placeholder: "The whole path of your own file, .md or .txt" }),
    row("bin_days", "num", d.bin_days, { placeholder: "Days; 0 keeps it for good", parse: (v) => { if (!/^\d+$/.test(v)) throw new Error("A whole number of days; 0 keeps it for good."); return Number(v); } }),
    says("budget", [budgets.length ? `${fmt.money(budgets.reduce((n, x) => n + x.budget_usd, 0))} over ${count(budgets.length, "film")}. ` : "None yet. ", h("span", { class: "muted" }, "Each film has its own, on its page.")]),
  ], F),
  h("p", { class: "small muted" }, "The campaign file is read when a change is drafted from session notes, and written only when you press Write. A new time for removed things counts from today for what is already kept, so nothing goes at once."),
  h("h2", {}, "What a new film starts with"),
  h("p", { class: "small muted" }, "The films here keep their own. Change a film's on its page."),
  props(L.ctx, "project", [
    row("aspect", "text", f.aspect),
    row("fps", "num", f.fps, { parse: amount(false, true) }),
    row("length", "num", f.target_length_s, { parse: amount(true) }),
    row("bpm", "num", f.bpm, { parse: amount(true) }),
    row("meter", "text", f.meter),
    f.bar_s ? { key: "bar", label: "Bar", node: h("div", { class: "props-say" }, `${f.bar_s} s, from tempo and metre`) } : null,
  ], F)];
}

/** "$3.20", or "$3.20 of $50.00" when the film has a budget. Whether it is over is the server's word (film.over). */
export const spentWords = (f) => `${fmt.money(f && f.spend ? f.spend.total : 0)}${f && f.budget_usd ? ` of ${fmt.money(f.budget_usd)}` : ""}`;
export const overBudget = (f) => !!(f && f.over);
/** Bring the Spend section up: the top bar's link, pressed while the page is already on /spend. */
export const showSpend = () => { if (live && live.parts) { live.parts.spend.open = true; live.parts.spend.scrollIntoView({ block: "start" }); } };

const count = (n, one, more = `${one}s`) => `${n} ${n === 1 ? one : more}`;
const RUN_KINDS = { paid: ["paid version"], check: ["price check"], local: ["local render"], review: ["Gemini review"], voice: ["voice recording"], fetch: ["fetched result"], turn: ["conversation turn"] };
const runWords = (runs) => Object.entries(RUN_KINDS).filter(([k]) => runs && runs[k]).map(([k, w]) => `${count(runs[k].n, ...w)}, ${runs[k].took}`).join("; ");
const OUTSIDE = { sent: "sent, not fetched yet", asked: "no answer: it may have been charged", here: "arrived, not in the ledger yet", log: "in the take log only", unread: "cannot be read, so its cost is not known" };
/** Versions paid for that the ledger does not hold, each on its own line. */
const outsideRows = (rows) => arr(rows).map((r) => h("span", { class: "small" },
  `${fmt.money(r.usd)}${r.usd !== null && r.estimated ? " (estimated)" : ""}: ${inWords(r.job.startsWith("library:") ? r.job : `job:${r.job}`)}${r.take === null ? "" : `, ${r.job.startsWith("library:") ? "picture" : "version"} ${r.take}`}`, h("span", { class: "muted" }, `, ${OUTSIDE[r.state]}`)));

/** Every dollar of the world: each film against its budget with its jobs, the versions the ledger does not hold, the costs
    that belong to no film's job, and what the work this desk has timed took. The parts add up to the total. */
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
      h("div", { class: "fl-row-acts" }, h("a", { class: "btn small", href: stepHref(L.project, f.id), title: "A field of the film, on its page", on: { click: () => showBudget(L.project, f.id) } }, face(act("budget")))));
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
    h("p", { class: "small muted wd-note" }, real ? `Time this desk has measured: ${real}.` : "This desk has measured no time in this world yet."),
    standIn ? h("p", { class: "small muted wd-note" }, `Stand-in tools, not counted there: ${standIn}.`) : null);
}

function assetCounts(L) {
  const a = L.data.assets || {};
  const films = arr(L.data.films);
  const first = films.length ? [...films].sort((x, y) => (x.order ?? 0) - (y.order ?? 0))[0].id : null;
  const n = (by) => Object.values(by || {}).reduce((x, y) => x + (Number(y) || 0), 0);
  return foldSec(L, "People, places and pictures", `${count(n(a.cast), "character")}, ${count(n(a.places), "place")}, ${count(n(a.props), "prop")}, ${count(n(a.pictures), "picture")}`, first ? [h("a", { class: "btn small", href: stepHref(L.project, first, "assets") }, face(act("open_assets")))] : null,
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
  return [L.parts["out-of-date"] = outOfDateSec(L), flags.some((f) => ["open", "task"].includes(f.state)) ? flagsSection(L, flags, "") : null];
}

function learningsSec(L) {
  if (!L.extra.model) return null; // the open part says that they could not be read
  const learnings = [...arr(L.extra.model.learnings)].sort((a, b) => (a.state === "open" ? 0 : 1) - (b.state === "open" ? 0 : 1));
  const open = learnings.filter((x) => (x.state || "open") === "open").length;
  return foldSec(L, "What was learned", open ? `${open} to keep or drop${learnings.length > open ? `, ${learnings.length} in all` : ""}` : learnings.length || "nothing yet", null,
    learnings.length ? learnings.map((x) => learningRow(L, x)) : h("p", { class: "muted" }, "No learnings in this world yet."),
    learnComposer(L));
}

// #/p/<world>/<address> opens the fold L.parts has under it.
function draw(L) {
  const d = L.data;
  const { model, spend, aff } = L.extra;
  const films = [...arr(d.films)].sort((a, b) => (a.order ?? 0) - (b.order ?? 0));
  redraw(L.box, [d.rev, d.live, d.title, films, d.models, modelName(""), spend, aff && aff.flags, model && [model.learnings, model.library, model.cast, model.locations]], () => {
    L.parts = {};
    const P = L.parts;
    const attention = worldAttention(L);
    P.sessions = foldSec(L, "Session notes", L.sessions.fact, [button(act("add_session"), { small: true, onClick: () => openSessionAdd(L.ctx) })], L.sessions.el);
    P.sources = sourcesSec(L, films);
    P.contradictions = foldSec(L, "Contradictions", L.check.fact, null, L.check.el);
    P.models = whoAnswersSec(L);
    P.spend = spendSec(L);
    return columns(
      h("div", {}, plainHead(d.title || d.name), worldProps(L)),
      h("div", { class: "wd" }, h("h2", { class: "fl-first" }, "Films"),
        films.length ? h("div", { class: "face-grid" }, films.map((f) => filmCard(L, f))) : h("p", { class: "muted" }, "No films in this world yet."),
        attention,
        h("h2", {}, "What it holds"),
        P.sessions, assetCounts(L), P.sources, P.contradictions, learningsSec(L), P.models, P.spend,
        foldSec(L, "Backup", L.backup.fact, null, L.backup.el)));
  });
  const x = worldForm(L);
  const title = d.title || d.name;
  setFormBar(x, "update_world", { state: count(films.length, "film"), what: "this world", others: [{ label: act("add_film"), onClick: () => openFilmAdd(L.ctx) }],
    ask: () => L.ctx.askAi("project", title, { fields: x.F.fields(), title: "this world" }),
    more: [undoItem(L.ctx, "project", title), activityItem(L.ctx, "project", title)] });
  const at = arr(L.ctx.params)[0] || "";
  if (L.at !== at && L.parts[at]) {
    if (at !== "out-of-date") L.parts[at].open = true;
    L.parts[at].scrollIntoView({ block: "start" });
  }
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
    const L = { el, box: h("div", { class: "stage" }), parts: null, ctx, project: ctx.project, data: ctx.data, extra: { model: null, takes: null, run: null, aff: null, spend: null }, at: "", openJobs: new Set(), folds: new Set(), film: { model: null, aff: null }, busy: false, learn: null, seq: 0 };
    L.backup = backupBody(() => L.ctx);
    L.sessions = sessionsBody(() => L.ctx);
    L.check = consistencyBody(() => L.ctx);
    live = L;
    el.classList.add("framed");
    L.box.appendChild(h("div", { class: "muted col-p" }, spinner(), " Reading the world..."));
    el.appendChild(L.box);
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
      live.el.classList.remove("framed");
    }
    live = null;
  },
};
