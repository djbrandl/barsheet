// barsheet: a film's home (#/p/<world>/f/<film>). Where the director stood and what came since, the film scene by scene
// with a way to every number, what it is made of, its own words (changed in place), what Claude changed (each with its
// Undo) and what a change left behind. The bar holds what comes next. The rows of flags and learnings, and the section
// heads the world's page and the queue share, are here too.

import { api } from "../api.js";
import { h, add, clear, fmt, button, moreMenu, promptDialog, attempt, toast, errorText, spinner, nextTask } from "../ui.js";
import { titled } from "../icons.js";
import { activityItem } from "../activity.js";
import { itemHref, itemLabel, threadOf, runOp } from "../form.js";
import { factTime, factKind, factCaution, withoutWords } from "../facts.js";
import { arrivalsLine } from "../arrivals.js";
import { askDraft, boardPress } from "../routines.js";
import { outOfDateSec } from "../outofdate.js";
import { loadFilm, lastFilm, plannedOf } from "../filmdata.js";
import { openSceneAdd } from "../forms.js";
import { stepHref, STEP_LABELS } from "../nav.js";
import { lastSeen } from "../place.js";
import { setBar, undoButton } from "../bar.js";
import { onPath } from "../path.js";
import { redraw, control, props, chip, columns } from "../thing.js";
import { titleOf, inWords, known, say } from "../names.js";
import { openFilmSettings } from "./world.js";
import { variantOf } from "../forks.js";

const arr = (x) => (Array.isArray(x) ? x : []);
let live = null; // {el, main, project, fid, ctx, film, changes, song, last (where they stood), busy, seq}

// ----------------------------------------------------------------------------- words
const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);
const KIND_WORDS = {
  prompt: "prompt", plan: "plan", beats: "beats list", stills: "set of stills", previs: "pre-vis", blockout: "blockout",
  refs: "reference set", board: "board", paint: "painted frame",
};
// a film's text in what the jump box found (scene null): its name and the step page it opens on
const TEXT_ROWS = { story: ["Idea", "idea"], script: ["Script", "script"], song: ["Song brief", "idea"] };
const textRow = (w) => !w.scene && !w.take && Object.hasOwn(TEXT_ROWS, w.rung || "");
/** The page of a film's idea, script or the world's song brief (the song opens on the open film's Idea). */
export const textRowHref = (p, w, fid) => stepHref(p, w.film || fid, TEXT_ROWS[w.rung][1]);
/** The name of a waiting item, or of a take or version the jump box found: "Take 2 of j_a", "Plan v1", "Board v1 of sh010". */
export function waitTitle(w) {
  if (w.kind === "unanswered") return `Take ${w.asked} of ${inWords(`job:${w.job}`)}`;
  if (w.take && w.kind !== "failed") return cap(inWords(`take:${w.take.job}/${w.take.n}`));
  if (!w.review) return say(w.what);
  if (textRow(w)) return `${TEXT_ROWS[w.rung][0]} ${w.review.v}`;
  const { scope, kind, v } = w.review;
  return say(`${cap(KIND_WORDS[kind] || kind)} ${v} of ${scope}`);
}
/** What runs now, from the run status: [{kind, job?, key?, scene?}]. */
function runsOf(run) {
  if (!run) return [];
  const out = [];
  const one = (kind, b) => { if (b && typeof b === "object") out.push({ kind, ...b }); else if (b) out.push({ kind }); };
  one("paid", (run.local && run.local.busy) || run.busy); // the render slot names its own kind
  for (const k of ["local", "review", "voice"]) one(k, run[k] && run[k].busy);
  return out;
}

// ----------------------------------------------------------------------------- what waits
/** The press that closes a request without an answer; none while its run still waits or its record is held. */
export const notMadeLabel = (w) => (!w.state ? "It was not made" : w.state === "damaged" ? "It was not made: set the record aside" : null);

/** Take a failed run off the list: its row in the run queue, and the record a refused paid take left (rejected: it made no video). */
export const clearFailed = (project, w) => attempt(async () => {
  if (w.kind === "unanswered") return !!(await api.runNotMade(project, { job: w.job, take: w.asked }));
  if (w.queue) await api.queueRemove(w.queue);
  if (w.take) await api.takeVerdict(project, { job: w.take.job, take: w.take.n, verdict: "reject", note: "The run failed and made no video." });
  return true;
}, w.kind === "unanswered" ? "It was not made: the run can start again." : "The failed run is put aside.");

// ----------------------------------------------------------------------------- shared rows
export function sec(title, count, actions, ...body) {
  return h("section", { class: "section fl-sec" },
    h("div", { class: "section-head" }, h("h2", { class: "section-title" }, titled(title)), count === null ? null : h("span", { class: "count" }, String(count)),
      actions ? h("span", { class: "fl-row-acts" }, actions) : null),
    body);
}

/** A section that is folded until it is opened, its one fact beside its name. L.folds: those open on this page, by title. */
export function foldSec(L, title, fact, actions, ...body) {
  return h("details", { class: "section fl-sec fl-fold", open: L.folds.has(title), on: { toggle: (e) => { if (e.target === e.currentTarget) L.folds[e.currentTarget.open ? "add" : "delete"](title); } } },
    h("summary", { class: "section-head" }, h("h2", { class: "section-title" }, titled(title)), h("span", { class: "count" }, fact)),
    actions ? h("div", { class: "row wrap fl-fold-acts" }, actions) : null, body);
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

/** One flag: Done and Discuss, the rest under More. */
export function flagRow(L, f, asTask) {
  const states = arr(L.film.model && L.film.model.vocab && L.film.model.vocab.flag_states);
  const key = f.item || "project";
  const label = cap(inWords(key)) || itemLabel(key, L.film.model);
  const of = f.report ? arr(L.film.model && L.film.model.reports).find((r) => r.id === f.report) : null; // Gemini's own fact
  return h("div", { class: "fl-row" },
    h("div", { class: "fl-row-text" },
      h("span", {}, h("a", { href: itemHref(L.project, key, L.film.model) }, label), h("span", { class: "small faint" }, `  ${[f.by ? `by ${f.by}` : "", f.date ? fmt.date(f.date) : ""].filter(Boolean).join(" · ")}`)),
      f.kind ? h("span", { class: "small muted" }, [factTime(f), factKind(f), of ? `from the review of ${itemLabel(of.item, L.film.model)}` : ""].filter(Boolean).join(" · ")) : null,
      h("span", {}, say(f.text || "")),
      factCaution(f) ? h("span", { class: "small muted" }, factCaution(f)) : null,
      withoutWords(f.without) ? h("span", { class: "small amber" }, withoutWords(f.without)) : null,
      f.cause ? h("span", { class: "small faint" }, f.cause) : null,
      f.note ? h("span", { class: "small muted" }, `note: ${f.note}`) : null),
    h("div", { class: "fl-row-acts" },
      states.includes("addressed") ? button("Done", { small: true, onClick: () => setState(L, "flag.set", f.id, "addressed") }) : null,
      button("Have Claude fix it", { small: true, onClick: () => L.ctx.discuss(threadOf(key), label, { mode: "do", text: f.text || "" }) }),
      moreMenu("this flag", [
        !asTask && states.includes("task") ? ["Make it a task", () => setState(L, "flag.set", f.id, "task")] : null,
        states.includes("ignored") ? ["Ignore", async () => {
          const note = await promptDialog({ title: "Ignore this flag", label: "Note (optional)", multiline: true, confirmLabel: "Ignore" });
          if (note !== null) setState(L, "flag.set", f.id, "ignored", note);
        }] : null,
      ])));
}

export function learningRow(L, x) {
  const states = arr(L.film.model && L.film.model.vocab && L.film.model.vocab.learning_states);
  return h("div", { class: "fl-row" },
    h("div", { class: "fl-row-text" },
      h("span", {}, h("b", {}, x.state || "open"), h("span", { class: "small faint" }, `  ${[x.by ? `by ${x.by}` : "", x.date ? fmt.date(x.date) : "", x.source ? `from ${x.source}` : ""].filter(Boolean).join(" · ")}`)),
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
  let busy = false;
  const save = button("Note it", {
    kind: "primary small",
    onClick: async () => {
      if (busy) return;
      const text = area.value.trim();
      if (!text) return void (clear(out).appendChild(h("div", { class: "hint red" }, "Write the learning first.")));
      busy = true;
      const res = await runOp(L.project, { op: "learn.add", text, platform: platform.checked }, { host: out, model: L.film.model });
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
    h("div", { class: "row wrap" }, save, h("label", { class: "small" }, platform, " Also send it to the platform's inbox")),
    out);
  return L.learn;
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

// ----------------------------------------------------------------------------- what comes next
/** The page of a next step (`n`, the server's): the scene on the Storyboard, else the step. */
const nextHref = (L, n) => stepHref(L.project, L.fid, String(n.step).split(" ").pop(), n.scene && ["beats", "plan", "stills"].includes(n.rung) ? n.scene : null);

/** What Claude can draft for that step, under the same conditions as its page: [routine, what for, the press], or null. */
function nextDraft(L, n) {
  const d = L.film.d;
  const f = filmOf(L);
  const none = (by) => !Object.values(by || {}).some(Boolean);
  const from = f.has_script ? "script" : f.has_story ? "idea" : "";
  const it = {
    story: () => (f.about || f.background || d.background) && ["story-from-idea", L.fid, "Draft the idea"],
    script: () => f.has_story && ["script-from-story", L.fid, "Draft the script"],
    beats: () => (n.scene ? from && ["beats-from-script", n.scene, "Draft the beats"] : f.has_script && ["script-to-scenes", L.fid, "Draft the scenes"]),
    plan: () => n.scene && ["plan-from-beats", n.scene, "Draft the shots"],
    refs: () => from && none((d.assets || {}).cast) && none((d.assets || {}).places) && ["assets-from-script", L.fid, `List them from the ${from}`],
    prompt: () => n.scene && ["scenes-to-prompt", n.scene, "Draft the prompt"],
  }[n.rung];
  return (it && it()) || null;
}

export const NEXT = { story: "write the idea", script: "write the script", beats: "say what happens", plan: "plan the shots", stills: "see each shot as a picture", refs: "give the cast, the places and the voices their pictures and sounds", prompt: "set up the run and its prompt", draft: "start the run", final: "go again with what was wrong", finish: "put the picked takes together" };

/** What comes next: {say (a sentence), href, main (the bar's press), others}. */
function nextOf(L) {
  const d = L.film.d;
  const waiting = arr(d.waiting);
  const take = waiting.find((w) => w.kind === "take");
  if (take) {
    const key = `take:${take.job}/${take.take.n}`;
    const href = `${stepHref(L.project, L.fid, "pick", take.job)}/${take.take.n}`;
    return { say: `watch ${inWords(key)}, and say if it is the one`, href, main: { label: `Watch ${titleOf(key)}`, icon: "pick", href } };
  }
  if (waiting.length) {
    const w = waiting[0];
    const href = stepHref(L.project, L.fid, "shots", w.job);
    return { say: `${w.kind === "failed" ? "see why it failed" : w.kind === "unfetched" ? "fetch the take that is paid for" : "see what became of the take you asked for"}: ${inWords(`job:${w.job}`)}`, href, main: { label: w.kind === "unfetched" ? "Fetch the take" : "Open the run", href } };
  }
  const n = d.next || {};
  if (!n.step) return { say: "nothing. Every step is done", href: stepHref(L.project, L.fid, "cut"), main: { label: "Open the cut", icon: "cut", href: stepHref(L.project, L.fid, "cut") } };
  const href = nextHref(L, n);
  const draft = nextDraft(L, n);
  const place = STEP_LABELS[String(n.step).split(" ").pop()] || "it";
  const words = `${NEXT[n.rung] || nextTask(n)}${n.scene ? ` for ${titleOf(`scene:${n.scene}`)}` : ""}`;
  const go = { label: `Open ${place}`, href };
  const all = ["story", "script", "beats", "plan"].includes(n.rung) ? boardPress(L.ctx) : null;
  if (all) return { say: words, href, main: all, others: [{ ...go, label: `Write it on ${place}` }], more: draft ? [[draft[2].replace(/^Draft/, "Draft only"), () => askDraft(L.ctx, draft[0], draft[1])]] : [] };
  return draft ? { say: words, href, main: { label: draft[2], icon: "claude", title: "Claude writes a first draft; what it writes is then the one in use", onClick: () => askDraft(L.ctx, draft[0], draft[1]) }, others: [{ ...go, label: `Write it on ${place}` }] } : { say: words, href, main: go };
}

/** Claude writes every text the film still lacks up to its first prompts; null when one draft or none is left. */
function buildPress(L) {
  const b = L.film.d.build;
  if (!b || !b.next || (b.left.length < 2 && !b.more)) return null;
  return { label: "Let Claude build the rest", icon: "claude", title: `Claude writes, one after the other: ${b.left.map((x) => say(x)).join(", ")}${b.more ? ", and each scene's beats, shots and prompt" : ""}. What you wrote stays. No picture or video is started.`,
    onClick: () => L.ctx.buildRest(L.fid, filmOf(L).title || "the film") };
}

/** What runs now, in a sentence, or null. */
function running(L) {
  const r = runsOf(L.film.run)[0];
  if (!r) return null;
  if (r.kind === "review") return `Gemini is reading ${r.key ? inWords(r.key) : "something"}.`;
  if (r.kind === "voice") return `The lines of ${r.scene ? titleOf(`scene:${r.scene}`) : "a scene"} are being spoken.`;
  if (r.kind === "still") return "A picture is being made on this PC.";
  return `${r.job ? cap(inWords(`job:${r.job}`)) : "A run"} is making a take${r.kind === "local" ? " on this PC" : ""}.`;
}

// ----------------------------------------------------------------------------- what Claude changed
const RUNG = { beats: "The beats", plan: "The shot plan", script: "The script", story: "The idea", song: "The song brief", stills: "The shot pictures", previs: "The pre-vis", blockout: "The blockout", refs: "The style pictures" };
/** One change of Claude's as [what it is, why]: "The prompt of Scene 1, Run 1. The whole scene", "for your new picture". */
export function changeWords(events) {
  const first = String(events[0] || "");
  const why = (s) => cap(say(s.replace(/^\(|\)$/g, "").replace(/^from [^,;:(]*(?:[,;:]\s*|$)/, "").trim()));
  let m = /^(\S+) prompt v\d+ registered: \S+ ?(.*)$/s.exec(first);
  if (m) return [`The prompt of ${inWords(`job:${m[1]}`)}`, why(m[2])];
  m = /^(?:film:)?(\S+) (beats|plan|script|story|song|stills|previs|blockout|refs) v\d+ registered: \S+ ?(.*)$/s.exec(first);
  if (m) return [`${RUNG[m[2]]}${known(`scene:${m[1]}`) ? ` of ${titleOf(`scene:${m[1]}`)}` : ""}`, why(m[3])];
  m = /^note on (\S+) take (\d+).* by claude: (.*)$/s.exec(first);
  if (m) return [`A note on ${inWords(`take:${m[1]}/${m[2]}`)}`, say(m[3])];
  m = /^(?:cast|location|place) (.+) (?:updated|set|added)$/.exec(first);
  if (m) return [m[1], "What is written about it"];
  return [cap(say(first)), ""];
}

const short = (s, n = 150) => (s.length > n ? `${s.slice(0, n).replace(/\s+\S*$/, "")}\u2026` : s);

function claudeSec(L) {
  const all = arr(L.changes).filter((c) => c.by === "claude" && !c.reverted_by && !c.reverts);
  const fresh = L.last ? all.filter((c) => c.at > L.last.at) : [];
  const rows = (fresh.length ? fresh : all).slice(0, 4);
  if (!rows.length) return null;
  return [h("h2", {}, fresh.length ? "What Claude changed while you were away" : "What Claude changed last"),
    rows.map((c) => {
      const [what, why] = changeWords(arr(c.events));
      return h("div", { class: "fl-row" }, h("div", { class: "fl-row-text", title: arr(c.events).map((e) => say(e)).join("\n") }, h("b", {}, short(what, 90)), why ? h("span", { class: "muted" }, short(why)) : null),
        h("div", { class: "fl-row-acts" }, undoButton(L.ctx, c.n, () => L.ctx.refreshAll())));
    })];
}

// ----------------------------------------------------------------------------- the page
const filmOf = (L) => arr(L.film.d.films).find((x) => x.id === L.fid) || { id: L.fid };
const plural = (n, one, more = `${one}s`) => `${n} ${n === 1 ? one : more}`;

/** The film by scene: what each has, each number a way there. */
function sceneTable(L) {
  const d = L.film.d;
  const at = (step, item) => stepHref(L.project, L.fid, step, item);
  const cell = (words, href, you) => h("td", {}, words ? h("a", { href, class: you ? "you" : "" }, words) : h("span", { class: "faint" }, "none"));
  const board = new Map(arr(L.film.board && L.film.board.scenes).map((s) => [s.id || s.sid, s]));
  const rows = arr(d.scenes).map((s) => {
    const jobs = arr(s.jobs);
    const takes = jobs.flatMap((j) => arr(j.takes).map((t) => ({ ...t, job: j.id })));
    const waits = takes.filter((t) => t.verdict === "pending").length;
    const beats = arr((board.get(s.id) || {}).beats).length;
    const last = takes.find((t) => t.verdict === "pending") || takes[takes.length - 1];
    const cut = takes.filter((t) => t.verdict === "approved").length; // one for each run, the picked one
    return h("tr", {}, h("td", {}, h("a", { href: at("storyboard", s.id) }, titleOf(`scene:${s.id}`))),
      cell(beats || "", at("storyboard", s.id)), cell(s.shots || "", at("storyboard", s.id)),
      cell(jobs.length || "", jobs[0] && at("shots", jobs[0].id)),
      cell(takes.length ? `${takes.length}${waits ? `, ${waits} ${waits === 1 ? "waits" : "wait"}` : ""}` : "", last && `${at("pick", last.job)}/${last.n}`, waits),
      cell(cut ? plural(cut, "take") : "", at("cut", s.id)));
  });
  return h("table", { class: "fl-table" }, h("thead", {}, h("tr", {}, ["Scene", "Beats", "Shots", "Runs", "Takes", "In the cut"].map((x) => h("th", { attrs: { scope: "col" } }, x)))), h("tbody", {}, rows));
}

/** Where they stood, what came since, and what comes next. */
function story(L, next) {
  const line = (lead, ...rest) => h("p", { class: "fl-line" }, h("span", { class: "muted" }, `${lead} `), rest);
  const { last } = L;
  const since = [];
  if (last) {
    const takes = arr(L.film.takes && L.film.takes.jobs).flatMap((j) => arr(j.takes)).filter((t) => t.date > last.at).length;
    const changes = arr(L.changes).filter((c) => c.by === "claude" && !c.reverted_by && c.at > last.at).length;
    if (takes) since.push(`${plural(takes, "take")} arrived`);
    if (changes) since.push(`Claude changed ${plural(changes, "thing")}`);
  }
  const now = running(L);
  return [last ? line("You were at", h("a", { href: last.href }, last.words), h("span", { class: "muted" }, `, ${fmt.ago(last.at)}.`)) : null,
    since.length ? line("Since then", `${since.join(", and ")}.`) : null,
    now ? line("Now", now) : null,
    line("Next", h("a", { href: next.href }, next.say), ".")];
}

/** What the film is made of, each a way to it. */
function madeOf(L) {
  const m = L.film.model || {};
  const f = filmOf(L);
  const at = (step, item) => stepHref(L.project, L.fid, step, item);
  const used = new Set(arr(m.scenes).flatMap((s) => arr(s.shots)).flatMap((s) => [...arr(s.cast), s.location]));
  const some = arr(m.scenes).some((s) => arr(s.shots).length);
  const mine = (list) => arr(list).filter((x) => !some || used.has(x.name));
  const voices = [...new Set(arr(m.scenes).flatMap((s) => [...arr(s.lines), ...arr(s.script_lines)]).map((ln) => ln.who).filter(Boolean))];
  const has = (who) => { const c = arr(m.cast).find((x) => x.name === who); return c && (c.voice || c.voice_id || c.voice_name); };
  const row = (name, chips, none) => [h("dt", {}, name), h("dd", {}, chips.length ? chips.map(chip) : none ? chip(none) : h("span", { class: "faint" }, "none yet"))];
  return h("dl", { class: "th-links" },
    row("Text", [["Idea", at("idea")], ["Script", at("script")], L.song ? [`Song: ${L.song.label}`, at("idea")] : null].filter((x) => x && (x[0] === "Idea" ? f.has_story : x[0] === "Script" ? f.has_script : true)), ["Write the idea", at("idea")]),
    row("Cast", mine(m.cast).map((x) => [x.name, at("assets", `cast:${x.name}`)])),
    row("Places", mine(m.locations).map((x) => [x.name, at("assets", `place:${x.name}`)])),
    row("Voices", voices.map((v) => [has(v) ? v : `${v}: missing`, at("assets", `voice:${v}`)])),
    row("Style", arr(m.styles).map((k) => [k.title, at("assets", "style")]), ["None", at("assets", "style")]));
}

function filmProps(L) {
  const f = filmOf(L);
  const set = (key) => (v) => ({ op: "film.set", fid: L.fid, [key]: v });
  return props(L.ctx, `film:${L.fid}`, [
    { key: "about", label: "What it is", kind: "area", value: f.about, placeholder: "In a sentence or two", body: set("about") },
    { key: "length", label: "Length, seconds", kind: "num", value: f.target_length_s, placeholder: "How long it should be, in seconds", body: set("length") },
    { key: "background", label: "Background", kind: "area", value: f.background, placeholder: "Anything Claude should know before writing", body: set("background") },
    { key: "budget", label: "Budget, dollars", kind: "num", value: f.budget_usd, placeholder: "In dollars", body: set("budget") },
    { key: "arrivals", label: "Gemini review", node: h("div", { class: "props-say" }, arrivalsLine(L.ctx, L.fid, f.review_arrivals, L.film.model)) },
  ]);
}

function draw(L) {
  const f = filmOf(L);
  const next = nextOf(L);
  const d = L.film.d;
  onPath([]);
  L.seen = [d.rev, L.changes && L.changes.length, L.song, L.film.run, L.film.aff && arr(L.film.aff.flags).length];
  redraw(L.main, L.seen, () => {
    L.stale = outOfDateSec(L, L.fid);
    const flags = L.film.aff && L.film.model ? arr(L.film.aff.flags).filter((x) => itemFilm(x.item, d, L.film.model) === L.fid) : [];
    const name = control(L.ctx, { key: "title", item: `film:${L.fid}`, label: "Title", kind: "text", value: f.title || "", said: "Named.", body: (v) => ({ op: "film.set", fid: L.fid, title: v }) });
    return columns(
      h("div", {}, h("h1", { class: "th-name" }, name), f.forked_from ? h("p", { class: "muted" }, variantOf(L.project, f)) : null, story(L, next),
        arr(d.scenes).length ? [h("h2", {}, "The film, by scene"), sceneTable(L)] : h("p", { class: "muted" }, "It has no scene yet. Scenes come from the script, or add one by hand."),
        arr(d.notices).length ? h("ul", { class: "muted fl-notices" }, arr(d.notices).map((n) => h("li", {}, say(n)))) : null),
      h("div", {}, h("h2", { class: "fl-first" }, "What it is made of"), madeOf(L), filmProps(L), claudeSec(L), L.stale,
        flags.length ? flagsSection(L, flags, "") : null,
        arr(f.notes).length ? [h("h2", {}, "Notes"), f.notes.map((n) => h("p", {}, n.text))] : null));
  });
  const planned = plannedOf(d);
  const over = f.target_length_s && planned ? Math.round((planned - f.target_length_s) * 10) / 10 : 0;
  const add = () => openSceneAdd(L.ctx, (sid) => L.ctx.navigate(stepHref(L.project, L.fid, "storyboard", sid)));
  const build = buildPress(L);
  setBar({
    state: [planned ? `${planned} s${over ? `, ${Math.abs(over)} s ${over > 0 ? "over" : "under"} the length you set` : ""}` : "No length yet", plural(arr(d.scenes).length, "scene")].join(", "),
    main: next.main, others: arr(next.others), what: "this film",
    more: [...arr(next.more), build ? [build.label, build.onClick] : null, ["Add a scene", add], ["All its settings, or remove it", () => openFilmSettings(L.ctx, L.fid)], activityItem(L.ctx, `film:${L.fid}`, "this film")],
  });
}

async function load(L, fresh) {
  const mine = ++L.seq;
  const d = L.ctx.data;
  if (!d) return;
  try {
    const [film, changes, text] = await Promise.all([loadFilm(L.project, d, { fresh, film: L.fid }), api.activity(L.project, `film:${L.fid}`).catch(() => null), api.story(L.project, L.fid).catch(() => null)]);
    if (live !== L || mine !== L.seq) return;
    L.film = film;
    L.changes = arr(changes && changes.changes);
    L.song = text && text.film_song;
    draw(L);
  } catch (e) {
    if (live === L) clear(L.main).appendChild(h("div", { class: "banner red" }, errorText(e)));
  }
}

export default {
  mount(el, ctx) {
    const L = { el, main: h("div", { class: "stage" }), project: ctx.project, fid: ctx.film, ctx, film: lastFilm(ctx.project, ctx.film), last: lastSeen(ctx.project, ctx.film), changes: null, song: null, busy: false, seq: 0 };
    live = L;
    el.classList.add("framed");
    el.appendChild(L.main);
    ctx.setFocus({ view: "film", label: (arr(ctx.data && ctx.data.films).find((f) => f.id === ctx.film) || {}).title || "this film" });
    if (L.film && L.film.d.rev === (ctx.data && ctx.data.rev)) draw(L);
    else L.main.appendChild(h("div", { class: "muted col-p" }, spinner(), " Reading the film..."));
    load(L, true);
  },

  update(ctx) {
    const L = live;
    if (!L) return;
    L.ctx = ctx;
    if (ctx.data && L.film && L.changes && ctx.data.rev === L.film.d.rev && !ctx.runChanged) return;
    load(L, !!ctx.runChanged);
  },

  unmount() {
    if (live) live.el.classList.remove("framed");
    live = null;
  },
};
