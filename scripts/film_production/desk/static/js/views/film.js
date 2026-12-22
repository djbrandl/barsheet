// barsheet: a film's strip, its home (#/p/<world>/f/<film>, a stretch selected: .../film/<job:jid | scene:sid>).
// The page is the film: a statement of what needs the director, the planned length against the film's target, and
// the strip across the full width (in the shell's head, over both columns). Under it, the whole film as flat
// sections (waiting on you, out of date, flags, the film's facts), or the piece of the film that is selected: its
// picture, what it has and lacks, what is to be read, and its parts, each with its own Edit. The world's learnings
// and settings are on the world page.

import { api } from "../api.js";
import { h, add, clear, fmt, button, promptDialog, attempt, toast, errorText, discussButton, missingText, openFile, spinner, markdownNodes, nextTask } from "../ui.js";
import { activityButton } from "../activity.js";
import { affectedList, itemHref, itemLabel, threadOf, ramifyToggle, runOp } from "../form.js";
import { factTime, factKind, withoutWords } from "../facts.js";
import { arrivalsLine } from "../arrivals.js";
import { runRoutine } from "../routines.js";
import { loadFilm, lastFilm, layFilm, buildStrip, rangeWords } from "../filmstrip.js";
import { openSceneForm, openSceneAdd, openShotForm, openShotAdd, openJobForm, openJobAdd, openLineForm, openLineAdd, openSoundForm, openFlagAdd } from "../forms.js";
import { stepHref } from "../nav.js";
import { ruleVersion } from "../verdicts.js";
import { ruleItem, ruleKey, ruleThere } from "../keys.js";
import { openFilmSettings, backgroundSec, spentWords } from "./world.js";

const arr = (x) => (Array.isArray(x) ? x : []);
let live = null; // {el, head, project, fid, ctx, film, lay, busy, learn, sel, seq, strip, readSeq}

// ----------------------------------------------------------------------------- words
const NUMBERS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
  "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"];
const countWord = (n) => (n < NUMBERS.length ? NUMBERS[n] : String(n));
const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);
const KIND_WORDS = {
  take: ["take", "takes"], prompt: ["prompt", "prompts"], plan: ["plan", "plans"], beats: ["beats list", "beats lists"],
  stills: ["set of stills", "sets of stills"], previs: ["pre-vis", "pre-vis versions"], blockout: ["blockout", "blockouts"],
  refs: ["reference set", "reference sets"], board: ["board", "boards"], paint: ["painted frame", "painted frames"],
  story: ["idea", "ideas"], script: ["script", "scripts"], song: ["song brief", "song briefs"],
};
// a waiting row of a film's text (scene null): its name and the step page it opens on
const TEXT_ROWS = { story: ["Idea", "idea"], script: ["Script", "script"], song: ["Song brief", "idea"] };
const textRow = (w) => !w.scene && !w.take && Object.hasOwn(TEXT_ROWS, w.rung || "");
/** The page of a film's idea, script or the world's song brief (the song opens on the open film's Idea). */
export const textRowHref = (p, w, fid) => stepHref(p, w.film || fid, TEXT_ROWS[w.rung][1]);
/** A waiting item's own name: "Idea v2", "Plan v1", "Board v1 of sh010", "Take 2 of j_a". */
export function waitTitle(w) {
  if (w.take) return `Take ${w.take.n} of ${w.take.job}`;
  if (!w.review) return w.what;
  if (textRow(w)) return `${TEXT_ROWS[w.rung][0]} ${w.review.v}`;
  const { scope, kind, v } = w.review;
  return `${cap((KIND_WORDS[kind] || [kind])[0])} ${v}${scope === w.scene ? "" : ` of ${scope}`}`;
}
const kindOf = (w) => (w.take ? "take" : w.review ? w.review.kind : w.rung || "thing");
// every link of this page stays in the open film (live.fid)
const fidOf = () => (live ? live.fid : null);
const shotsHref = (p, jid) => stepHref(p, fidOf(), "shots", jid);
const pickHref = (p, jid, n) => `${stepHref(p, fidOf(), "pick", jid)}${n ? `/${encodeURIComponent(n)}` : ""}`;
const filmHref = (p, key) => stepHref(p, fidOf(), key ? "film" : "", key || null);
const storyHref = (p, sid) => stepHref(p, fidOf(), "storyboard", sid);
const cutHref = (p, sid) => stepHref(p, fidOf(), "cut", sid);

/** The next step's words without the tool commands fp appends ("..., then fp art p project story ..."). */
function plainStep(what) {
  return String(what).split(/,?\s*(?:then\s+)?\bfp\s/)[0].replace(/\s*\([^)]*\)/g, "").replace(/[\s,.;:]+$/, "").trim();
}

/** What runs now, from the run status: [{kind, job?, key?, scene?}]. */
function runsOf(run) {
  if (!run) return [];
  const out = [];
  const one = (kind, b) => { if (b && typeof b === "object") out.push({ kind, ...b }); else if (b) out.push({ kind }); };
  one("paid", run.busy);
  for (const k of ["local", "review", "voice"]) one(k, run[k] && run[k].busy);
  return out;
}

/** Where a waiting item sits in the film: its stretch, or null. */
function stretchOf(L, w) {
  const all = L.lay ? L.lay.scenes.flatMap((s) => s.stretches) : [];
  return all.find((st) => st.waits && st.waits.includes(w)) || null;
}

/** "Renamed, j a, bars 0 to 3": a waiting item named by where it is in the film. */
function placeWords(L, w) {
  if (textRow(w)) return `${TEXT_ROWS[w.rung][0]}${w.review && w.review.v ? ` ${w.review.v}` : ""}`;
  const st = stretchOf(L, w);
  const sc = L.lay ? L.lay.scenes.find((s) => s.sid === (st ? st.sid : w.scene)) : null;
  const parts = [sc ? sc.name : w.scene];
  if (st && st.kind === "job") parts.push(st.name);
  if (st && st.at !== null) parts.push(rangeWords(st.at, st.to, L.lay.bar));
  return parts.filter(Boolean).join(", ");
}

// ----------------------------------------------------------------------------- the statement and the length
function statement(L) {
  const d = L.film.d;
  const waiting = arr(d.waiting).filter((w) => w.film); // the world's song (no film) is listed below, not said here
  const n = d.next || {};
  const runs = runsOf(L.film.run);
  const second = (extra) => h("p", { class: "fl-second" }, [n.step ? `${fmt.step(n.step)}.` : "", extra].filter(Boolean).join(" "));
  if (waiting.length) {
    const kinds = new Set(waiting.map(kindOf));
    const one = kinds.size === 1 ? KIND_WORDS[[...kinds][0]] : null;
    const noun = one ? one[waiting.length === 1 ? 0 : 1] : waiting.length === 1 ? "thing" : "things";
    const what = waiting.length === 1 && waiting[0].what ? `Waiting: ${waiting[0].what}.` : n.waiting_on_director && n.what ? `First: ${plainStep(n.what).replace(/^director review of /, "your read of ")}.` : "";
    return [h("h1", { class: "fl-statement" }, h("em", {}, `${cap(countWord(waiting.length))} ${noun}`), ` ${waiting.length === 1 ? "waits" : "wait"} for your read.`), second(what)];
  }
  if (runs.length) {
    const r = runs[0];
    const name = (jid) => {
      const st = L.lay && L.lay.scenes.flatMap((s) => s.stretches).find((x) => x.kind === "job" && x.job.id === jid);
      return st ? st.name : jid;
    };
    const sentence = r.kind === "review"
      ? ["Gemini is reading ", h("span", { class: "run" }, itemLabel(r.key || "", L.film.model) || "an item"), "."]
      : r.kind === "voice"
        ? ["The lines of ", h("span", { class: "run" }, r.scene || "a scene"), " are being spoken."]
        : ["A take of ", h("span", { class: "run" }, r.job ? name(r.job) : "a job"), ` is rendering${r.kind === "local" ? " on this PC" : ""}.`];
    return [h("h1", { class: "fl-statement" }, sentence), second("")];
  }
  if (!d.scenes.length) {
    const ctx = L.ctx;
    const text = ["idea", "script"].find((k) => String(n.step || "").endsWith(` ${k}`)); // the text that comes next
    return [
      h("h1", { class: "fl-statement" }, text === "idea" ? "Start with the idea." : `${cap(nextTask(n))}.`),
      second(""),
      h("div", { class: "fl-start" },
        text ? h("a", { class: "btn primary", href: stepHref(L.project, L.fid, text) }, `Write the ${text}`) : null,
        button("Add a scene", { onClick: () => openSceneAdd(ctx, (sid) => ctx.navigate(filmHref(L.project, `scene:${sid}`))) }),
        arr(L.routines).map((r) => button(r.title || r.name, { title: r.asks ? `Asks first: ${r.asks}` : "Runs the routine in the conversation", onClick: () => runRoutine(ctx, r.name) }))),
    ];
  }
  const task = n.what ? `${cap(plainStep(n.what))}.` : "Every step is done.";
  return [h("h1", { class: "fl-statement" }, task), second(n.where ? `Where: ${n.where}.` : "")];
}

function lengthFigure(L) {
  const lay = L.lay;
  if (!lay || lay.planned === null) return null;
  const p = lay.planned;
  if (lay.target === null) return h("div", { class: "fl-len" }, h("div", { class: "fl-len-big" }, `${p} s`), h("p", {}, "planned; no target length set"));
  const diff = Math.round((p - lay.target) * 10) / 10;
  return h("div", { class: "fl-len" },
    h("div", { class: "fl-len-big" }, `${p} `, h("span", { class: "of" }, `/ ${lay.target} s`)),
    h("p", {}, "planned against the target: ",
      diff > 0 ? h("span", { class: "over" }, `${diff} s over`) : diff < 0 ? h("span", { class: "under" }, `${-diff} s under`) : "on target"));
}

// ----------------------------------------------------------------------------- verdicts (as the old Overview did them)
async function decide(L, item, verdict) {
  if (!L || L.busy || !item.review) return;
  const r = item.review;
  const what = textRow(item) ? `the ${TEXT_ROWS[item.rung][0].toLowerCase()} ${r.v}` : `${item.rung || r.kind} ${r.v}`;
  if (!(await ruleVersion(L.project, r, verdict, what))) return;
  await L.ctx.refreshAll().catch((e) => toast(errorText(e), "error"));
}

const SCENE_RUNGS = ["beats", "plan", "stills", "previs", "blockout", "refs"];

function waitingThread(item, d) {
  if (item.take) return `take:${item.take.job}/${item.take.n}`;
  if (textRow(item)) return item.rung === "song" ? "song" : item.film ? `film:${item.film}/${item.rung}` : null;
  const r = item.review;
  if (!r || !r.scope) return null;
  if (d.scenes.some((s) => s.id === r.scope)) return SCENE_RUNGS.includes(r.kind) ? `rung:${r.scope}/${r.kind}` : null;
  if (d.scenes.some((s) => arr(s.jobs).some((j) => j.id === r.scope))) return `job:${r.scope}`;
  return r.kind === "board" || r.kind === "paint" ? `shot:${r.scope}` : null;
}

/** Look at a waiting item's file; missing: said so. */
export function lookButton(file, project) {
  if (!file) return null;
  if (!file.exists) return h("span", { class: "small muted" }, missingText(file));
  return button(file.kind === "text" ? "Read" : file.kind === "folder" ? "Open files" : "Look", { small: true, onClick: () => openFile(file, project) });
}

/** Read, Discuss, Approve and Reject for one waiting item (a take goes to Takes, where its verdict is given). */
function waitActions(L, item) {
  const thread = waitingThread(item, L.film.d);
  const title = textRow(item) ? placeWords(L, item) : item.review ? `${item.rung || item.review.kind} ${item.review.v}` : item.take ? `take ${item.take.n} of ${item.take.job}` : item.what;
  return [
    lookButton(item.file, L.project),
    thread ? discussButton(L.ctx, thread, title) : null,
    item.review ? ruleKey(button("Approve", { kind: "approve", small: true, disabled: L.busy, onClick: () => decide(L, item, "approve") }), "approve") : null,
    item.review ? ruleKey(button("Reject", { small: true, disabled: L.busy, onClick: () => decide(L, item, "reject") }), "reject") : null,
    item.take ? ruleThere(h("a", { class: "btn small approve", href: pickHref(L.project, item.take.job, item.take.n) }, `Watch take ${item.take.n} in Pick`)) : null,
  ];
}

/** The element that holds a waiting item's actions, as the keys act on it. */
const waitItem = (L, el, w) => ruleItem(el, JSON.stringify(w.take || w.review || w.what), textRow(w) ? waitTitle(w) : `${waitTitle(w)}, ${placeWords(L, w)}`);

// ----------------------------------------------------------------------------- the whole film
export function sec(title, count, actions, ...body) {
  return h("section", { class: "fl-sec" },
    h("div", { class: "fl-sec-head" }, h("h2", {}, title), count === null ? null : h("span", { class: "count" }, String(count)),
      actions ? h("span", { class: "fl-row-acts" }, actions) : null),
    body);
}

function waitingSection(L) {
  const waiting = arr(L.film.d.waiting);
  return sec("Waiting on you", waiting.length, null,
    waiting.length
      ? waiting.map((w) => waitItem(L, h("div", { class: "fl-row" },
          h("div", { class: "fl-row-text" },
            textRow(w) ? h("a", { href: textRowHref(L.project, w, L.fid) }, h("b", {}, placeWords(L, w))) : h("b", {}, placeWords(L, w)),
            h("span", { class: "small muted" }, [w.what, w.step ? fmt.step(w.step) : ""].filter(Boolean).join(" · "))),
          h("div", { class: "fl-row-acts" }, waitActions(L, w))), w))
      : h("p", { class: "muted" }, "Nothing is waiting on you."));
}

async function setState(L, op, id, state, note) {
  if (L.busy) return;
  L.busy = true;
  const body = { op, id, state };
  if (note) body.note = note;
  const res = await attempt(() => api.set(L.project, body));
  if (res && Array.isArray(res.lines) && res.lines.length) toast(res.lines[res.lines.length - 1], "ok");
  L.busy = false;
  await L.ctx.refreshAll().catch(() => {});
}

/** The flags of a page: what someone flagged, and folded under it what Gemini's reviews list, which waits on nobody. */
export function flagsSection(L, flags, none) {
  const facts = flags.filter((f) => f.state === "open" && f.report);
  const open = flags.filter((f) => f.state === "open" && !f.report);
  const tasks = flags.filter((f) => f.state === "task");
  return sec("Flags", open.length + tasks.length, null,
    open.length || tasks.length ? [...open.map((f) => flagRow(L, f, false)), ...tasks.map((f) => flagRow(L, f, true))] : h("p", { class: "muted" }, none),
    facts.length ? h("details", { class: "rn-tool", open: L.factsOpen || undefined, on: { toggle: (e) => { L.factsOpen = e.target.open; } } },
      h("summary", {}, `${facts.length} ${facts.length === 1 ? "fact" : "facts"} from Gemini's reviews, to read: nothing waits on ${facts.length === 1 ? "it" : "them"}`), facts.map((f) => flagRow(L, f, false))) : null);
}

export function flagRow(L, f, asTask) {
  const states = arr(L.film.model && L.film.model.vocab && L.film.model.vocab.flag_states);
  const key = f.item || "project";
  const label = itemLabel(key, L.film.model);
  const of = f.report ? arr(L.film.model && L.film.model.reports).find((r) => r.id === f.report) : null; // Gemini's own fact
  return h("div", { class: "fl-row" },
    h("div", { class: "fl-row-text" },
      h("span", {}, h("a", { class: "mono small", href: itemHref(L.project, key, L.film.model) }, label), h("span", { class: "small faint" }, `  ${[f.id, f.by ? `by ${f.by}` : "", f.date ? fmt.date(f.date) : ""].filter(Boolean).join(" · ")}`)),
      f.kind ? h("span", { class: "small muted" }, [factTime(f), factKind(f), of ? `from the review of ${itemLabel(of.item, L.film.model)}` : ""].filter(Boolean).join(" · ")) : null,
      h("span", {}, f.text || ""),
      withoutWords(f.without) ? h("span", { class: "small amber" }, withoutWords(f.without)) : null,
      f.cause ? h("span", { class: "small faint" }, f.cause) : null,
      f.note ? h("span", { class: "small muted" }, `note: ${f.note}`) : null),
    h("div", { class: "fl-row-acts" },
      asTask
        ? button("Start", { kind: "primary small", onClick: () => L.ctx.discuss(threadOf(key), label, { mode: "do", text: f.text || "" }) })
        : button("Address", { small: true, onClick: () => L.ctx.discuss(threadOf(key), label, { mode: "revise", text: f.text || "" }) }),
      !asTask && states.includes("task") ? button("Make it a task", { small: true, onClick: () => setState(L, "flag.set", f.id, "task") }) : null,
      states.includes("ignored") ? button("Ignore", { kind: "small ghost", onClick: async () => {
        const note = await promptDialog({ title: `Ignore ${f.id}`, label: "Note (optional)", multiline: true, confirmLabel: "Ignore" });
        if (note !== null) setState(L, "flag.set", f.id, "ignored", note);
      } }) : null,
      states.includes("addressed") ? button("Done", { kind: "small ghost", onClick: () => setState(L, "flag.set", f.id, "addressed") }) : null));
}

export function learningRow(L, x) {
  const states = arr(L.film.model && L.film.model.vocab && L.film.model.vocab.learning_states);
  return h("div", { class: "fl-row" },
    h("div", { class: "fl-row-text" },
      h("span", {}, h("b", {}, x.state || "open"), h("span", { class: "small faint" }, `  ${[x.id, x.by ? `by ${x.by}` : "", x.date ? fmt.date(x.date) : "", x.source ? `from ${x.source}` : ""].filter(Boolean).join(" · ")}`)),
      h("span", { class: x.state === "dropped" ? "fl-struck" : "" }, x.text || ""),
      x.note ? h("span", { class: "small faint" }, `note: ${x.note}`) : null),
    h("div", { class: "fl-row-acts" },
      states.includes("kept") && x.state !== "kept" ? button("Keep", { small: true, onClick: () => setState(L, "learn.set", x.id, "kept") }) : null,
      states.includes("dropped") && x.state !== "dropped" ? button("Drop", { kind: "small ghost", onClick: () => setState(L, "learn.set", x.id, "dropped") }) : null));
}

/** "Note a learning": built once per mount, so what is typed survives every redraw. */
export function learnComposer(L) {
  if (L.learn) return L.learn;
  const area = h("textarea", { class: "textarea", rows: 2, attrs: { "aria-label": "A learning, in your words" } });
  const platform = h("input", { type: "checkbox" });
  const out = h("div", { class: "fm-out" });
  const ramify = ramifyToggle();
  let busy = false;
  const save = button("Note it", {
    kind: "primary small",
    onClick: async () => {
      if (busy) return;
      const text = area.value.trim();
      if (!text) return void (clear(out).appendChild(h("div", { class: "hint red" }, "Write the learning first.")));
      busy = true;
      const res = await runOp(L.project, { op: "learn.add", text, platform: platform.checked }, { host: out, ramify, model: L.film.model });
      busy = false;
      if (res) {
        if (area.value.trim() === text) area.value = "";
        platform.checked = false;
        await L.ctx.refreshAll().catch(() => {});
      }
    },
  });
  L.learn = h("div", { class: "field ov-learnform" },
    h("label", {}, "Note a learning"),
    area,
    h("div", { class: "row wrap" }, save, h("label", { class: "small" }, platform, " Also send it to the platform's inbox"), ramify.el),
    out);
  return L.learn;
}

export function reviewAll(L, affected) {
  const items = affected.map((x) => `${itemLabel(x.item, L.film.model)} ${x.kind || ""}`.trim());
  let note = `${affected.length} out of date: ${items.join("; ")}`;
  if (note.length > 300) note = `${note.slice(0, 297)}...`;
  const said = L.ctx.ramify ? L.ctx.ramify("project", null, { note }) : "The review could not be started from here.";
  if (said !== "started") toast(said, "info");
}

/**
 * Which film an item key belongs to, read from a project answer `d` (its scenes and their jobs) and a model answer
 * (the shots); null for what the world holds (the world itself, cast, places, the library, locks).
 */
export function itemFilm(key, d, model) {
  const k = String(key || "");
  const kind = k.slice(0, k.indexOf(":"));
  const id = k.slice(k.indexOf(":") + 1);
  const scenes = arr(d && d.scenes);
  const filmOfScene = (sid) => {
    const sc = scenes.find((s) => s.id === sid);
    return sc ? sc.film || null : null;
  };
  switch (kind) {
    case "film":
      return id.split("/")[0];
    case "scene":
    case "timeline":
      return filmOfScene(id);
    case "rung":
    case "audio":
    case "line":
      return filmOfScene(id.split("/")[0]);
    case "shot": {
      const sc = arr(model && model.scenes).find((s) => arr(s.shots).some((x) => x.id === id));
      return sc ? sc.film || filmOfScene(sc.sid) : null;
    }
    case "job":
    case "take": {
      const jid = id.split("/")[0];
      const sc = scenes.find((s) => arr(s.jobs).some((j) => j.id === jid));
      return sc ? sc.film || null : null;
    }
    default:
      return null;
  }
}

function attention(L) {
  const aff = L.film.aff;
  const model = L.film.model;
  if (!aff || !model) return h("p", { class: "small faint" }, "Out of date and flags could not be read.");
  // this film's own items; the world's (cast, places, library, locks) are on the world page
  const mine = (x) => itemFilm(x.item, L.film.d, model) === L.fid;
  const affected = arr(aff.affected).filter(mine);
  return [
    sec("Out of date", affected.length,
      affected.length ? [button("Review these with Claude", { small: true, title: "A ramifications review of every entry, in the world conversation", onClick: () => reviewAll(L, affected) })] : null,
      affected.length ? affectedList(L.project, affected, model, null, (x) => {
        const note = `${x.text || x.kind || "out of date"}${x.cause ? ` (cause: ${x.cause})` : ""}`.slice(0, 300);
        const said = L.ctx.ramify ? L.ctx.ramify(x.item, itemLabel(x.item, model), { note }) : "The review could not be started from here.";
        if (said !== "started") toast(said, "info");
      }, { rowLabel: "Review with Claude" }) : h("p", { class: "muted" }, "Everything in this film agrees with what it was made from.")),
    flagsSection(L, arr(aff.flags).filter(mine), "No open flags on this film's scenes, shots or jobs."),
  ];
}

/** The film's own facts (title, about, target length, order, spend, finish) with its settings form. */
function filmFactsSec(L) {
  const d = L.film.d;
  const f = arr(d.films).find((x) => x.id === L.fid) || { id: L.fid };
  const row = (k, v) => [h("dt", {}, k), h("dd", {}, v === null || v === undefined || v === "" ? h("span", { class: "faint" }, "not set") : String(v))];
  const sp = f.spend || {};
  return sec("This film", null, [button("Film settings", { small: true, onClick: () => openFilmSettings(L.ctx, L.fid) }), activityButton(L.ctx, `film:${L.fid}`, "this film")],
    h("dl", { class: "fl-facts" },
      row("Title", f.title), row("About", f.about), row("Film id", f.id),
      row("Target length", f.target_length_s ? `${f.target_length_s} s` : null),
      row("Planned", L.lay && L.lay.planned !== null ? `${L.lay.planned} s` : "no length yet"),
      row("Budget", f.budget_usd ? fmt.money(f.budget_usd) : null),
      h("dt", {}, "Review on arrival"), h("dd", {}, arrivalsLine(L.ctx, L.fid, f.review_arrivals, L.film.model)),
      row("Order among the films", f.order),
      row("Scenes", arr(f.scenes).length),
      row("Spent", `${spentWords(f)}${sp.unpriced ? `, ${sp.unpriced} ${sp.unpriced === 1 ? "take" : "takes"} not priced` : ""}`),
      row("Finish", f.finish && f.finish.state ? `${f.finish.state}${f.finish.date ? `, ${fmt.date(f.finish.date)}` : ""}` : "not passed yet (Cut)")));
}

function filmBackgroundSec(L) {
  const f = arr(L.film.d.films).find((x) => x.id === L.fid) || {};
  return backgroundSec(L.ctx, { title: `Background: ${f.title || L.fid}`, text: f.background, empty: "Nothing yet. Backstory and context for this film.", op: "film.set", fixed: { fid: L.fid } });
}

function wholeFilm(L) {
  const notices = arr(L.film.d.notices);
  return h("div", { class: "fl-work" },
    notices.length ? h("div", { class: "banner amber fl-notices" }, notices.map((n) => h("p", {}, n))) : null,
    waitingSection(L), attention(L), filmBackgroundSec(L), filmFactsSec(L));
}

// ----------------------------------------------------------------------------- one piece
function bigPicture(L, st) {
  const pic = st.picture;
  if (!pic || pic.kind === "words") return h("div", { class: "fl-pic" }, h("div", { class: "fs-words" }, pic ? pic.text : ""));
  const f = pic.file;
  if (!f || !f.exists || !f.url) return h("div", { class: "fl-pic" }, h("div", { class: "fs-missing" }, missingText(f)));
  const box = h("div", { class: "fl-pic" });
  const fail = () => clear(box).appendChild(h("div", { class: "fs-missing" }, missingText(f, true)));
  if (f.kind === "image") return add(box, h("img", { src: f.url, alt: pic.what, on: { error: fail } }));
  return add(box, h("video", { src: f.url, controls: true, preload: "metadata", playsInline: true, on: { error: fail } }));
}

/** The text to be read for a piece: the waiting one if one waits, else the latest of prompt, plan or beats. */
function readSource(L, st) {
  const sc = L.film.d.scenes.find((s) => s.id === st.sid);
  const ladder = arr(sc && sc.ladder);
  const rungFile = (rung) => { const r = ladder.find((x) => x.rung === rung); return r && r.current && r.current.file && r.current.file.text_url ? { title: `${rung} ${r.current.v}`, url: r.current.file.text_url, link: storyHref(L.project, st.sid) } : null; };
  const w = arr(st.waits).find((x) => x.file && x.file.text_url);
  if (w) return { title: `${w.review ? `${w.review.kind} ${w.review.v}` : w.what}, waiting for your read`, url: w.file.text_url, link: st.kind === "job" ? shotsHref(L.project, st.job.id) : storyHref(L.project, st.sid) };
  if (st.kind === "job" && st.tjob && st.tjob.prompt && st.tjob.prompt.file && st.tjob.prompt.file.text_url) {
    return { title: `prompt ${st.tjob.prompt.v}`, url: st.tjob.prompt.file.text_url, link: shotsHref(L.project, st.job.id) };
  }
  return rungFile("plan") || rungFile("beats");
}

function readPane(L, st) {
  const src = readSource(L, st);
  const host = h("div", { class: "fl-read" });
  if (!src) return add(host, h("p", { class: "muted" }, "Nothing written for this yet."));
  const text = h("div", { class: "fl-read-text", tabIndex: 0, attrs: { role: "region", "aria-label": cap(src.title) } }, spinner());
  add(host, h("div", { class: "fl-read-head" }, h("b", {}, cap(src.title)), h("a", { class: "small", href: src.link }, "Open its full view")), text);
  const mine = ++L.readSeq;
  api.text(src.url).then((r) => { if (live === L && mine === L.readSeq) add(clear(text), markdownNodes((r && r.text) || "")); },
    (e) => { if (live === L && mine === L.readSeq) clear(text).appendChild(h("span", { class: "red" }, errorText(e))); });
  return host;
}

function partRow(what, id, edit) {
  return h("div", { class: "fl-part" }, id ? h("span", { class: "id" }, id) : null, h("span", { class: "what" }, what), edit);
}

/** The parts of a piece: shots, references, jobs, lines, sounds and flags, each with its Edit, and the lists' Adds. */
function parts(L, st) {
  const ctx = L.ctx;
  const model = L.film.model || { scenes: [] };
  const msc = arr(model.scenes).find((s) => s.sid === st.sid) || { shots: [], jobs: [], lines: [], audio: [] };
  const shotIds = st.kind === "job" ? new Set(arr(st.mjob && st.mjob.shots)) : null;
  const shots = arr(msc.shots).filter((s) => !shotIds || shotIds.has(s.id));
  const jobs = arr(msc.jobs);
  const dsc = L.film.d.scenes.find((s) => s.id === st.sid);
  const current = currentJobs(L);
  const history = new Set(arr(dsc && dsc.jobs).filter((j) => !current.has(j.id)).map((j) => j.id));
  const lines = arr(msc.lines);
  const sounds = arr(msc.audio);
  const keys = st.kind === "job" ? [`job:${st.job.id}`, ...arr(st.job.takes).map((t) => `take:${st.job.id}/${t.n}`)] : [`scene:${st.sid}`, ...SCENE_RUNGS.map((k) => `rung:${st.sid}/${k}`), ...shots.map((s) => `shot:${s.id}`)];
  const flags = arr(L.film.aff && L.film.aff.flags).filter((f) => keys.includes(f.item));
  const edit = (onClick, what) => {
    const b = button("Edit", { kind: "small", title: `Edit ${what}`, onClick });
    b.setAttribute("aria-label", `Edit ${what}`);
    return b;
  };
  const shotWords = (s) => [Array.isArray(s.range_s) ? `${s.range_s[0]} to ${s.range_s[1]} s` : "no range", s.size, s.lens ? `${s.lens} mm` : "", s.move, s.beat].filter(Boolean).join(", ");
  return h("div", { class: "fl-parts" },
    sec("Shots", shots.length, [button("Add a shot", { small: true, onClick: () => openShotAdd(ctx, st.sid) })],
      shots.length ? shots.map((s) => partRow(shotWords(s), s.id, edit(() => openShotForm(ctx, st.sid, s.id), s.id))) : h("p", { class: "muted" }, st.kind === "job" ? "This job names no shot the ledger has." : "No shots yet.")),
    st.kind === "job"
      ? sec("References, in order", arr(st.mjob && st.mjob.refs).length, [button("Edit the references", { small: true, onClick: () => openJobForm(ctx, st.job.id) })],
          arr(st.mjob && st.mjob.refs).length
            ? arr(st.mjob.refs).map((r) => {
                const e = arr(model.library).find((x) => x.id === r.ref);
                return partRow(`${r.role}${r.at_s !== null && r.at_s !== undefined ? ` at ${r.at_s} s` : ""}: ${e ? e.about || e.path : "not in the library"}`, r.ref, edit(() => openJobForm(ctx, st.job.id), r.ref));
              })
            : h("p", { class: "muted" }, "This job sends no references yet."))
      : sec("Jobs", jobs.length, [button("Add a job", { small: true, onClick: () => openJobAdd(ctx, st.sid, (jid) => ctx.navigate(filmHref(L.project, `job:${jid}`))) })],
          jobs.length
            ? jobs.map((j) => partRow(`${j.target || "no target"}, ${j.grade || "final"}, ${j.duration ?? "?"} s, ${j.takes} ${j.takes === 1 ? "take" : "takes"}${history.has(j.id) ? ", history" : ""}`, j.id, edit(() => openJobForm(ctx, j.id), j.id)))
            : h("p", { class: "muted" }, "No jobs yet.")),
    sec("Lines", lines.length, [button("Add a line", { small: true, onClick: () => openLineAdd(ctx, st.sid) })],
      lines.length ? lines.map((ln) => partRow(`${ln.who}: ${ln.text}${ln.at_s !== null && ln.at_s !== undefined ? ` (at ${ln.at_s} s)` : ""}`, ln.id, edit(() => openLineForm(ctx, st.sid, ln.id), ln.id))) : h("p", { class: "muted" }, "No spoken lines.")),
    sec("Sounds", sounds.length, [h("a", { class: "btn small", href: cutHref(L.project, st.sid) }, "Add a sound in Cut")],
      sounds.length ? sounds.map((a) => partRow(`${a.kind} ${a.label || ""} at ${a.at_s ?? 0} s${a.mute ? ", muted" : ""}`, a.id, edit(() => openSoundForm(ctx, st.sid, a.id), a.id))) : h("p", { class: "muted" }, "No sound placed.")),
    sec("Flags", flags.length, [button("Add a flag", { small: true, onClick: () => openFlagAdd(ctx, st.kind === "job" ? `job:${st.job.id}` : `scene:${st.sid}`) })],
      flags.length ? flags.map((f) => flagRow(L, f, f.state === "task")) : h("p", { class: "muted" }, "No open flags on this.")));
}

/** The ids of the jobs the strip draws (the current ones); the rest of a scene's jobs are earlier tries. */
const currentJobs = (L) => new Set(L.lay.scenes.flatMap((s) => s.stretches).filter((x) => x.kind === "job").map((x) => x.job.id));

function factsOf(L, st) {
  const d = L.film.d;
  const labels = (L.film.model && L.film.model.vocab && L.film.model.vocab.target_labels) || {};
  const sc = d.scenes.find((s) => s.id === st.sid);
  const model = L.film.model || {};
  const aff = arr(L.film.aff && L.film.aff.affected);
  const out = [];
  const row = (k, v) => out.push(h("dt", {}, k), h("dd", {}, v));
  if (st.kind === "job") {
    const j = st.job;
    const tj = st.tjob || {};
    const takes = arr(j.takes);
    const has = [tj.guide ? "blockout guide" : "", j.prompt ? `prompt ${j.prompt.v} (${j.prompt.verdict || "no verdict"})` : "",
      takes.length ? `${takes.length} ${takes.length === 1 ? "take" : "takes"}` : ""].filter(Boolean);
    const lacks = [!j.prompt ? "a prompt" : "", !takes.length ? "a take" : takes.some((t) => t.verdict === "approved") ? "" : "an approved take"].filter(Boolean);
    row("Has", has.join(", ") || "nothing yet");
    row("Lacks", lacks.join(", ") || "nothing");
    row("Runs as", runWords(tj.run));
    const mine = aff.filter((x) => x.item === `job:${j.id}` || String(x.item).startsWith(`take:${j.id}/`));
    row("Out of date", mine.length ? mine.map((x, i) => [i ? ", " : "", h("a", { href: itemHref(L.project, x.item, model) }, `${itemLabel(x.item, model)}: ${x.text || x.kind}`)]) : "nothing");
    const current = currentJobs(L);
    const earlier = arr(sc && sc.jobs).filter((x) => !current.has(x.id));
    const tJobs = new Map(arr(L.film.takes && L.film.takes.jobs).map((x) => [x.id, x]));
    // one try per row: the job, its takes, what they cost, what it ran on
    const mJobs = new Map(arr((arr(model.scenes).find((m) => m.sid === st.sid) || {}).jobs).map((m) => [m.id, m]));
    row("Earlier tries", earlier.length ? h("ul", { class: "fl-tries" }, earlier.map((x) => {
      const t = tJobs.get(x.id);
      const m = mJobs.get(x.id) || {};
      const n = arr(x.takes).length;
      const on = m.target ? (labels[m.target] || m.target) : x.route || "no target";
      return h("li", {},
        h("a", { href: shotsHref(L.project, x.id) }, x.id),
        h("span", { class: "muted" }, ` · ${n} ${n === 1 ? "take" : "takes"} · ${t && t.spend ? fmt.money(t.spend.usd) : fmt.money(0)} · ${on}`),
        x.history ? h("div", { class: "small faint" }, x.history) : null);
    })) : "none");
    L.priceEl = h("span", {}, L.price || "");
    row("Next take", L.priceEl);
  } else {
    const ladder = arr(sc && sc.ladder).filter((r) => SCENE_RUNGS.includes(r.rung));
    const VERDICT = { pending: "waiting for your read", rejected: "rejected", superseded: "superseded" };
    row("Has", ladder.filter((r) => r.current).map((r) => `${r.rung} ${r.current.v}${r.current.verdict && r.current.verdict !== "approved" ? ` (${VERDICT[r.current.verdict] || r.current.verdict})` : ""}`).join(", ") || "words only");
    row("Lacks", ladder.filter((r) => !r.current && r.rung !== "refs").map((r) => r.rung).join(", ") || "nothing on the ladder");
    const mine = aff.filter((x) => x.item === `scene:${st.sid}` || String(x.item).startsWith(`rung:${st.sid}/`));
    row("Out of date", mine.length ? mine.map((x, i) => [i ? ", " : "", h("a", { href: itemHref(L.project, x.item, model) }, `${itemLabel(x.item, model)}: ${x.text || x.kind}`)]) : "nothing");
  }
  return h("dl", { class: "fl-facts" }, out);
}

/**
 * How a job runs, as the takes read says it (run: {kind, route, why_not}): a sentence in why_not means it cannot run
 * now; otherwise kind names the run and route is shown as given.
 */
function runWords(run) {
  if (!run) return "not read";
  if (run.why_not) return run.why_not;
  const route = run.route ? ` (${run.route})` : "";
  return run.kind === "paid" ? `a paid take${route}` : run.kind === "local" ? `a local render on this PC${route}` : "not read";
}

/** The price sentence for a job's next take, from the price list; null when it has none. */
function priceFor(L, st) {
  const mj = st.mjob || {};
  const tj = st.tjob || {};
  const run = tj.run;
  if (run && !run.why_not && run.kind === "local") return "a local render: GPU time on this PC, no charge";
  if (!run || run.why_not || run.kind !== "paid") return runWords(run);
  if (!tj.price_route) return "no rates on file for this route";
  const seconds = Number(st.job.duration_s) || Number(mj.duration) || 0;
  if (!seconds) return "the job has no duration yet";
  const guide = tj.guide ? seconds : 0;
  const mine = ++L.priceSeq;
  api.price({ seconds, res: "480p", guide, runs: 1, route: tj.price_route }).then((r) => {
    if (live !== L || mine !== L.priceSeq) return;
    L.price = `${fmt.money(r.usd_each)} for one ${seconds} s take at 480p (rates of ${r.rates_date}); the check in Takes gives the exact price`;
    if (L.priceEl) L.priceEl.textContent = L.price;
  }, () => {});
  return "reading the price list...";
}

function piece(L, st) {
  const ctx = L.ctx;
  const sc = L.lay.scenes.find((s) => s.sid === st.sid);
  const waits = arr(st.waits);
  const mj = st.mjob || {};
  const length = st.at === null ? "no length yet" : `${Math.round((st.to - st.at) * 10) / 10} s`;
  const labels = (L.film.model && L.film.model.vocab && L.film.model.vocab.target_labels) || {};
  const headFacts = st.kind === "job"
    ? [st.at === null ? "" : rangeWords(st.at, st.to, L.lay.bar), length, mj.target ? labels[mj.target] || mj.target : "no target", mj.grade || "final"]
    : [st.at === null ? "" : rangeWords(sc.start, sc.start + (sc.len || 0), L.lay.bar), sc.len === null ? "no length yet" : `${sc.len} s`, st.state];
  const thread = st.kind === "job" ? `job:${st.job.id}` : `scene:${st.sid}`;
  const title = st.kind === "job" ? `${sc.name}, ${st.name}` : sc.name;
  const head = h("div", { class: "fl-piece-head" },
    st.kind === "job"
      ? h("h2", {}, h("a", { href: filmHref(L.project, `scene:${st.sid}`), title: "The whole scene" }, sc.name), `, ${st.name}`)
      : h("h2", {}, title),
    h("div", { class: "fl-piece-sub" },
    h("span", { class: "facts" }, headFacts.filter(Boolean).join(" · ")),
    st.lamp ? h("span", { class: st.lamp[0] === "you" || st.lamp[0] === "ring" ? "fl-lamp-line" : "" }, st.lamp[1]) : null,
    h("span", { class: "acts" },
      button("Edit", { onClick: () => (st.kind === "job" ? openJobForm(ctx, st.job.id) : openSceneForm(ctx, st.sid)) }),
      activityButton(ctx, thread, title, { kind: "ghost" }),
      // one waiting item: its actions in the row; several (two takes, say): one labelled group each, so no two
      // buttons read alike
      waits.length === 1 ? waitActions(L, waits[0])
        : waits.length ? waits.map((w) => waitItem(L, h("span", { class: "fl-wait-group" }, h("span", { class: "small muted" }, w.take ? `take ${w.take.n}` : w.what), waitActions(L, w)), w))
        : discussButton(ctx, thread, title, { kind: "" }),
      button("Close", { kind: "ghost", title: "Back to the whole film (Escape on the strip)", onClick: () => ctx.navigate(filmHref(L.project)) }))));
  return h("div", { class: "fl-work" },
    waits.length === 1 ? waitItem(L, head, waits[0]) : head,
    h("div", { class: "fl-piece" },
      h("div", {},
        bigPicture(L, st),
        h("p", { class: "fl-pic-cap" }, st.picture ? st.picture.what : ""),
        factsOf(L, st)),
      readPane(L, st)),
    parts(L, st),
    h("nav", { class: "fl-links", attrs: { "aria-label": "The same piece elsewhere" } },
      h("a", { href: storyHref(L.project, st.sid) }, "Storyboard"),
      h("a", { href: stepHref(L.project, L.fid, "assets") }, "Assets"),
      st.kind === "job" ? h("a", { href: shotsHref(L.project, st.job.id) }, "Shots") : h("a", { href: stepHref(L.project, L.fid, "shots") }, "Shots"),
      st.kind === "job" ? h("a", { href: stepHref(L.project, L.fid, "pick", st.job.id) }, "Pick") : null,
      h("a", { href: cutHref(L.project, st.sid) }, "Cut")));
}

// ----------------------------------------------------------------------------- drawing
function selected(L) {
  const key = L.sel;
  if (!key || !L.lay) return null;
  return L.lay.scenes.flatMap((s) => s.stretches).find((st) => st.select === key)
    || (L.lay.scenes.find((s) => s.self.select === key) || {}).self || null;
}

function drawHead(L, { keepFocus = false } = {}) {
  if (!L.head) return;
  const onStrip = document.activeElement && L.head.contains(document.activeElement) && document.activeElement.classList.contains("fs-st");
  const hadFocus = keepFocus || onStrip;
  if (L.strip) L.strip.stop();
  L.strip = buildStrip(L.lay, {
    selected: L.sel,
    focusKey: onStrip ? document.activeElement.dataset.key : null,
    onPick: (st) => {
      L.pickedFromStrip = true;
      L.ctx.navigate(filmHref(L.project, st.select));
    },
    onClear: () => L.ctx.navigate(filmHref(L.project)),
    onAdd: () => openSceneAdd(L.ctx, (sid) => L.ctx.navigate(filmHref(L.project, `scene:${sid}`))),
  });
  clear(L.head).appendChild(h("div", { class: "fl-head" },
    h("div", { class: "fl-say" }, h("div", {}, statement(L)), lengthFigure(L)),
    L.strip.el));
  if (hadFocus) L.strip.focusSelected();
}

function drawWork(L) {
  const top = L.el.scrollTop;
  const st = selected(L);
  clear(L.el).appendChild(st ? piece(L, st) : wholeFilm(L));
  L.el.scrollTop = top;
}

function draw(L, opts) {
  if (!L.film) return;
  L.lay = layFilm(L.film);
  const st = selected(L);
  L.price = st && st.kind === "job" ? priceFor(L, st) : null;
  drawHead(L, opts);
  drawWork(L);
}

async function load(L, fresh) {
  const mine = ++L.seq;
  const d = L.ctx.data;
  if (!d) return;
  try {
    const film = await loadFilm(L.project, d, { fresh, film: L.fid });
    if (live !== L || mine !== L.seq) return;
    L.film = film;
    draw(L, { keepFocus: L.pickedFromStrip });
    L.pickedFromStrip = false;
  } catch (e) {
    if (live === L) clear(L.el).appendChild(h("div", { class: "banner red" }, errorText(e)));
  }
}

const selOf = (params) => (params && params[0] === "film" && params[1] ? params[1] : null);

export default {
  mount(el, ctx) {
    const L = { el, head: ctx.head, project: ctx.project, fid: ctx.film, ctx, film: lastFilm(ctx.project, ctx.film), lay: null, busy: false, learn: null, sel: selOf(ctx.params), seq: 0, strip: null, readSeq: 0, priceSeq: 0, routines: [] };
    live = L;
    if (L.film && L.film.d.rev === (ctx.data && ctx.data.rev)) draw(L);
    else el.appendChild(h("div", { class: "muted" }, spinner(), " Reading the film..."));
    load(L, true);
    api.routines().then((r) => { if (live === L) { L.routines = arr(r && r.routines); if (L.film && !L.film.d.scenes.length) drawHead(L); } }, () => {});
  },

  update(ctx) {
    const L = live;
    if (!L) return;
    L.ctx = ctx;
    const sel = selOf(ctx.params);
    const selChanged = sel !== L.sel;
    L.sel = sel;
    if (ctx.data && L.film && ctx.data.rev === L.film.d.rev && !ctx.runChanged) {
      if (selChanged) {
        draw(L, { keepFocus: L.pickedFromStrip });
        L.pickedFromStrip = false;
        L.el.scrollTop = 0;
      }
      return;
    }
    load(L, !!ctx.runChanged);
  },

  unmount() {
    if (live && live.strip) live.strip.stop();
    live = null;
  },
};
