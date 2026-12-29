// barsheet: a film's home (#/p/<world>/f/<film>). At the left the film itself: its fields, one form with one Update and one Cancel in
// the bar, and what an AI can write of it. At the right the film scene by scene, what it is made of, what Claude changed (each with its
// Undo) and what a change left behind. The bar's presses are the same in every state; the line before them says what comes next. A
// page's form and its presses (pageForm), the rows of flags and learnings, and the section heads other pages share, are here too.

import { api } from "../api.js";
import { h, add, clear, fmt, button, moreMenu, promptDialog, attempt, toast, errorText, spinner } from "../ui.js";
import { act, sign, face, icon, byAi } from "../icons.js";
import { activityItem, undoItem } from "../activity.js";
import { itemHref, itemLabel, threadOf, runOp } from "../form.js";
import { factTime, factKind, factCaution, withoutWords } from "../facts.js";
import { arrivalsLine, ARRIVALS_HINT } from "../arrivals.js";
import { askDraft, boardPress } from "../routines.js";
import { outOfDateSec } from "../outofdate.js";
import { loadFilm, lastFilm, plannedOf } from "../filmdata.js";
import { openSceneAdd } from "../forms.js";
import { stepHref, needHref } from "../nav.js";
import { lastSeen } from "../place.js";
import { heldKeys } from "../kept.js";
import { setBar, press, undoButton } from "../bar.js";
import { redraw, formOf, props, chip, columns, plainHead, chooseFirst } from "../thing.js";
import { titleOf, nameOf, inWords, known, say, told } from "../names.js";
import { fieldOf, ref, isIn, stateWords, whyOf, flag, meter, lineHeard } from "../kinds.js";
import { KINDS } from "../schema.js";
import { openFilmAdd } from "./world.js";
import { variantOf, openVariantAdd } from "../forks.js";
import { removeItem } from "../things.js";
import { ai, isWriter, whyNot } from "../models.js";

const arr = (x) => (Array.isArray(x) ? x : []);
let live = null; // {el, main, project, fid, ctx, film, changes, song, last (where they stood), busy, seq}

// ----------------------------------------------------------------------------- the form of the thing a page is of
const FORMS = new Map(); // "<world>|<thing>" -> {id, F, all}: what is changed and not saved is there again when its thing is opened again

/** The form a thing's fields are saved with, the same one as long as the desk is open. said: what stands over the bar after a save. more: formOf's own. */
export function pageForm(ctx, key, said, more = {}) {
  const id = `${ctx.project}|${key}`;
  if (!FORMS.has(id)) {
    const x = { id, F: formOf(ctx, { said, ...more }), all: [] };
    x.F.onChange(() => { syncForm(x); for (const fn of WATCHING) fn(x); });
    FORMS.set(id, x);
  }
  return FORMS.get(id);
}

/** The things whose form holds something changed and not saved, on the page or not, typed before a reload too: their keys, of those that
    begin with `of`. */
export function unsavedOf(project, of) {
  const at = `${project}|${of}`;
  const ids = [...[...FORMS.values()].filter((x) => x.id.startsWith(at) && x.F.unsaved()).map((x) => x.id), ...heldKeys(at).map((k) => k.slice(0, k.lastIndexOf("|")))];
  return [...new Set(ids)].map((id) => id.slice(project.length + 1));
}
const WATCHING = new Set();
/** fn() after every change of a form, until what this answers is called. */
export const watchForms = (fn) => { WATCHING.add(fn); return () => WATCHING.delete(fn); };

/** Its Update and Cancel, off while there is nothing to save; those of a bar that is drawn later (a menu is being read) too. */
function syncForm(x) {
  const { F } = x;
  const busy = F.busy();
  const none = !F.dirty();
  const wait = none || F.ready() ? "" : chooseFirst(F.clashes()); // all that is left to save waits for a choice at its field
  const standing = [...document.getElementById("bar").querySelectorAll("[data-form]")].filter((b) => b.dataset.form === x.id);
  for (const b of new Set([...x.all, ...standing])) {
    const update = b.dataset.does === "update";
    b.disabled = busy || none || Boolean(update && wait);
    b.title = busy ? "" : none ? "Nothing is changed" : update ? wait : "";
  }
}

/** Save it; where a value was refused, that field comes into view. */
async function saveForm(F) {
  if (await F.save()) return;
  const said = [...document.querySelectorAll(".props-v .hint.red")].find((x) => x.textContent);
  if (said) said.parentElement.scrollIntoView({ block: "center" });
}

/** The two presses of a form: [Update <thing>, Cancel]. name: the act; at: "bar", or what their keys begin with beside the thing. */
export function formPresses(x, name, at = "bar") {
  const small = at !== "bar";
  const one = (does, label, onClick, main) => {
    const b = press({ label, key: does, kind: small ? "small" : "", onClick }, main);
    Object.assign(b.dataset, { key: `${at}:${does}`, form: x.id, does });
    return b;
  };
  x.all = [one("update", act(name), () => saveForm(x.F), !small), one("cancel", act("cancel"), () => x.F.cancel(), false)];
  syncForm(x);
  return x.all;
}

/** The bar of a page that is one thing's form: Update, Cancel, then the presses it always has. */
export function setFormBar(x, name, { others = [], ...spec }) {
  setBar({ ...spec, others: [...formPresses(x, name), ...others] });
  syncForm(x);
}

/** What a number's field takes: nothing, which clears it, or a number above 0; whole: no part of one. */
export const amount = (clears, whole = false) => (v) => {
  if (!v && clears) return "";
  const n = Number(v);
  if (!v || !Number.isFinite(n) || n <= 0 || (whole && !Number.isInteger(n))) throw new Error(`${whole ? "A whole number" : "A number"} above 0${clears ? ", or nothing" : ""}.`);
  return n;
};
export const needed = (words) => (v) => { if (!v) throw new Error(words); return v; };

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
/** The name of a waiting item, or of a version the jump box found: "Version 2 of j_a", "Plan v1", "Board v1 of sh010". */
export function waitTitle(w) {
  if (w.kind === "unanswered") return `Version ${w.asked} of ${inWords(`job:${w.job}`)}`;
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
/** Why a waiting row cannot be set aside; "" when it can: a generation that failed, and a request that got no answer. */
export const keepsWaiting = (w) => (w.kind === "failed" || (w.kind === "unanswered" && (!w.state || w.state === "damaged")) ? ""
  : w.kind === "unanswered" ? "Its record is still held: the version may arrive." : w.kind === "unfetched" ? "It is paid for: fetch it on its page." : "It waits to be watched: mark it final or a draft on its page.");

/** Take a failed generation off the list: its row in the run queue, and the record a refused paid take left (rejected: it made no video). */
export const clearFailed = (project, w) => attempt(async () => {
  if (w.kind === "unanswered") return !!(await api.runNotMade(project, { job: w.job, take: w.asked }));
  if (w.queue) await api.queueRemove(w.queue);
  if (w.take) await api.takeVerdict(project, { job: w.take.job, take: w.take.n, verdict: "reject", note: "The generation failed and made no video." });
  return true;
}, w.kind === "unanswered" ? "It was not made: the video can be generated again." : "The failed generation is put aside.");

// ----------------------------------------------------------------------------- shared rows
export function sec(title, count, actions, ...body) {
  return h("section", { class: "section fl-sec" },
    h("div", { class: "section-head" }, h("h2", { class: "section-title" }, face(title)), count === null ? null : h("span", { class: "count" }, String(count)),
      actions ? h("span", { class: "fl-row-acts" }, actions) : null),
    body);
}

/** A section that is folded until it is opened, its one fact beside its name. L.folds: those open on this page, by title. */
export function foldSec(L, title, fact, actions, ...body) {
  return h("details", { class: "section fl-sec fl-fold", open: L.folds.has(title), on: { toggle: (e) => { if (e.target === e.currentTarget) L.folds[e.currentTarget.open ? "add" : "delete"](title); } } },
    h("summary", { class: "section-head" }, h("h2", { class: "section-title" }, face(title)), h("span", { class: "count" }, fact)),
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
  return sec(sign("flag", "Reminders"), open.length + tasks.length, null,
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
      withoutWords(f.without) ? h("span", { class: "small warn" }, withoutWords(f.without)) : null,
      f.cause ? h("span", { class: "small faint" }, f.cause) : null,
      f.note ? h("span", { class: "small muted" }, `note: ${f.note}`) : null),
    h("div", { class: "fl-row-acts" },
      states.includes("addressed") ? button(act("accept", "Done"), { small: true, onClick: () => setState(L, "flag.set", f.id, "addressed") }) : null,
      button(act("write_ai", `Have ${ai()} fix it`), { small: true, onClick: () => L.ctx.discuss(threadOf(key), label, { mode: "do", text: f.text || "" }) }),
      moreMenu("this reminder", [
        states.includes("task") ? [act("accept", "Make it a task"), () => setState(L, "flag.set", f.id, "task"), asTask ? "It is a task already." : ""] : null,
        states.includes("ignored") ? [act("dismiss", "Ignore"), async () => {
          const note = await promptDialog({ title: "Ignore this reminder", label: "Note (optional)", multiline: true, confirmLabel: "Ignore" });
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
      states.includes("kept") ? button(act("accept", "Keep"), { small: true, disabled: x.state === "kept", title: x.state === "kept" ? "It is kept already." : "", onClick: () => setState(L, "learn.set", x.id, "kept") }) : null,
      states.includes("dropped") ? button(act("dismiss", "Drop"), { kind: "small ghost", disabled: x.state === "dropped", title: x.state === "dropped" ? "It is dropped already." : "", onClick: () => setState(L, "learn.set", x.id, "dropped") }) : null));
}

/** "Note a learning": built once per mount, so what is typed survives every redraw. */
export function learnComposer(L) {
  if (L.learn) return L.learn;
  const area = h("textarea", { class: "textarea", rows: 2, dataset: { key: "learning" }, attrs: { "aria-label": "A learning, in your words" } });
  const platform = h("input", { type: "checkbox" });
  const out = h("div", { class: "fm-out" });
  let busy = false;
  const save = button(act("remind", "Note it"), {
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
    refs: () => n.act === "picture" && from && none((d.assets || {}).cast) && none((d.assets || {}).places) && ["assets-from-script", L.fid, `List them from the ${from}`],
    prompt: () => n.scene && ["scenes-to-prompt", n.scene, "Draft the prompt"],
  }[n.rung];
  return (it && it()) || null;
}

/** What comes next, from the server's need: {say (a sentence), href (where it is done)}. */
function nextOf(L) {
  const n = L.film.d.next;
  if (!n) return { say: stateWords(`film:${L.fid}`) === "finished" ? "The film is finished." : "Nothing. What is left is being made.", href: stepHref(L.project, L.fid, "cut") };
  return { say: `${n.words}.${n.why ? ` ${n.why.replace(/([^.!?])$/, "$1.")}` : ""}`, href: needHref(L.project, L.fid, n) };
}

/** Claude writes every text the film still lacks up to its first prompts; null when one draft or none is left. */
function buildPress(L) {
  const b = L.film.d.build;
  if (!b || !b.next || (b.left.length < 2 && !b.more)) return null;
  return { title: `${ai()} writes, one after the other: ${b.left.map((x) => say(x)).join(", ")}${b.more ? ", and each scene's beats, shots and prompt" : ""}. What you wrote stays. No picture or video is started.`,
    onClick: () => L.ctx.buildRest(L.fid, filmOf(L).title || "the film") };
}

/** What an AI can write of the film: the same three presses in every state, each off with the reason while it has nothing to do. */
function aiPresses(L) {
  const n = L.film.d.next;
  const draft = n && nextDraft(L, n);
  const [all, rest] = [boardPress(L.ctx), buildPress(L)];
  const no = whyNot("") || (L.ctx.builds() ? `${ai()} is writing now. Wait until it is done.` : "");
  const one = (name, can, off) => button(byAi(act(name)), { small: true, disabled: Boolean(no || !can), title: no || (can ? can.title : off), onClick: can && can.onClick });
  return h("div", { class: "row wrap" },
    one("draft_next", draft && { title: `${draft[2]}. ${ai()} writes a first draft; what it writes is then the one in use`, onClick: () => askDraft(L.ctx, draft[0], draft[1]) }, "What comes next is not a text."),
    one("write_up_to_shots", all, "At most one text up to the shots is missing: Draft Next Step writes that one."),
    one("build_rest", rest, "At most one text is missing: Draft Next Step writes that one."));
}

/** What runs now, in a sentence, or null. */
function running(L) {
  const r = runsOf(L.film.run)[0];
  if (!r) return null;
  if (r.kind === "review") return `Gemini is reading ${r.key ? inWords(r.key) : "something"}.`;
  if (r.kind === "voice") return `The lines of ${r.scene ? titleOf(`scene:${r.scene}`) : "a scene"} are being spoken.`;
  if (r.kind === "still") return "A picture is being made.";
  return `${r.job ? cap(inWords(`job:${r.job}`)) : "A take"} is making a version${r.kind === "local" ? " on this PC" : ""}.`;
}

// ----------------------------------------------------------------------------- what Claude changed
const RUNG = { beats: "The beats", plan: "The shot plan", script: "The script", story: "The idea", song: "The song brief", stills: "The shot pictures", previs: "The pre-vis", blockout: "The blockout", refs: "The style pictures" };
/** Fields as a change names them ("target happywan; route x"), by their labels: "Model, Provider". */
const fieldsOf = (kind, s) => [...new Set(s.replace(/\([^)]*\)/g, "").split(/; |, (?=[a-z_]+(?: |$|,))/).map((x) => fieldOf(kind, x.trim().split(/[ :]/)[0]).label).filter(Boolean))].join(", ");
/** The ledger's kind for a word of a history row: the desk's rows say take where the ledger says job. */
const kindOf = (word) => (word === "take" ? "job" : word);
/** The other changes the ledger writes, each as [what it is, what was done]. */
const TOLD = [
  [/^(?:job|take) (\S+) ref (\S+) \((\w+)\) added/, (m) => [cap(inWords(`job:${m[1]}`)), `It sends ${nameOf(`library:${m[2]}`, "one more file")} now`]],
  [/^(?:job|take) (\S+) ref \S+ replaced by (\S+?)(?:,|:|$)/, (m) => [cap(inWords(`job:${m[1]}`)), `It sends ${nameOf(`library:${m[2]}`, "another file")} now, in the same place`]],
  [/^(?:job|take) (\S+) ref (\S+) removed/, (m) => [cap(inWords(`job:${m[1]}`)), `It no longer sends ${nameOf(`library:${m[2]}`, "one file")}`]],
  [/^(\S+) sends (.+)'s (?:plate|sheet) too/, (m) => [cap(inWords(`job:${m[1]}`)), `It sends the picture of ${m[2]} now`]],
  [/^(job|take|shot|scene|line) (\S+) set(?: on (\S+))?: (.+)$/s, (m) => [cap(inWords(m[1] === "line" ? `line:${m[3]}/${m[2]}` : `${kindOf(m[1])}:${m[2]}`)), fieldsOf(kindOf(m[1]), m[4])]],
  [/^(job|take|shot) (\S+) (added|removed)/, (m) => [known(`${kindOf(m[1])}:${m[2]}`) ? cap(inWords(`${kindOf(m[1])}:${m[2]}`)) : KINDS[kindOf(m[1])].word, cap(m[3])]],
  [/^scene (\S+) (added|removed)/, (m) => [known(`scene:${m[1]}`) ? titleOf(`scene:${m[1]}`) : KINDS.scene.word, cap(m[2])]],
  [/^line \S+ (added to|removed from) (\S+)(?: at [^:]*: (.*))?$/s, (m) => [`${KINDS.line.word} in ${titleOf(`scene:${m[2]}`)}`, m[3] || (m[1].startsWith("added") ? "Added" : "Removed")]],
  [/^(?:shots import (\S+):|(\S+): its \d+ shots? )/, (m) => [`The shots of ${titleOf(`scene:${m[1] || m[2]}`)}`, "From the shot plan"]],
  [/^library (\S+) (wanted|filled|set|removed|added)/, (m) => [nameOf(`library:${m[1]}`, KINDS.library.word), { wanted: "A picture to make", filled: "Its file is in", set: "What is written about it", removed: "Removed", added: "Added" }[m[2]]]],
  [/^(cast|location|prop) (.+?) (?:sheet|plate|picture) filled/, (m) => [m[2], "Its picture is in"]],
  [/^(?:cast|location|place|prop) (.+?) (updated|set|added|removed)(?:;.*)?$/, (m) => [m[1], { added: "Added", removed: "Removed" }[m[2]] || "What is written about it"]],
];
/** One change of Claude's as [what it is, why]: "The prompt of Scene 1, Run 1. The whole scene", "for your new picture". */
export function changeWords(events) {
  const first = String(events[0] || "");
  const why = (s) => cap(say(s.replace(/^\(|\)$/g, "").replace(/^from [^,;:(]*(?:[,;:]\s*|$)/, "").trim()));
  let m = /^(\S+) prompt v\d+ registered: \S+ ?(.*)$/s.exec(first);
  if (m) return [`The prompt of ${inWords(`job:${m[1]}`)}`, why(m[2])];
  m = /^(?:film:)?(\S+) (beats|plan|script|story|song|stills|previs|blockout|refs) v\d+ registered: \S+ ?(.*)$/s.exec(first);
  if (m) return [`${RUNG[m[2]]}${known(`scene:${m[1]}`) ? ` of ${titleOf(`scene:${m[1]}`)}` : ""}`, why(m[3])];
  m = /^note on (?:version (\d+) of (\S+)|(\S+) take (\d+)).* by claude: (.*)$/s.exec(first);
  if (m) return [`A note on ${inWords(`take:${m[2] || m[3]}/${m[1] || m[4]}`)}`, say(m[5])];
  for (const [re, tell] of TOLD) if ((m = re.exec(first))) return tell(m);
  return [cap(told(first)), ""];
}

const short = (s, n = 150) => (s.length > n ? `${s.slice(0, n).replace(/\s+\S*$/, "")}\u2026` : s);

function claudeSec(L) {
  const all = arr(L.changes).filter((c) => isWriter(c.by) && !c.reverted_by && !c.reverts);
  const fresh = L.last ? all.filter((c) => c.at > L.last.at) : [];
  const rows = (fresh.length ? fresh : all).slice(0, 4);
  if (!rows.length) return null;
  return [h("h2", {}, fresh.length ? "What AI changed while you were away" : "What AI changed last"),
    rows.map((c) => {
      const [what, why] = changeWords(arr(c.events));
      return h("div", { class: "fl-row" }, h("div", { class: "fl-row-text", title: arr(c.events).map((e) => say(e)).join("\n") }, h("b", {}, short(what, 90)), why ? h("span", { class: "muted" }, short(why)) : null),
        c.stays ? null : h("div", { class: "fl-row-acts" }, undoButton(L.ctx, c.n, () => L.ctx.refreshAll())));
    })];
}

// ----------------------------------------------------------------------------- the page
const filmOf = (L) => arr(L.film.d.films).find((x) => x.id === L.fid) || { id: L.fid };
const plural = (n, one, more = `${one}s`) => `${n} ${n === 1 ? one : more}`;

/** The film by scene: what each has, each number a way there. */
function sceneTable(L) {
  const d = L.film.d;
  const at = (step, item) => stepHref(L.project, L.fid, step, item);
  const cell = (words, href) => h("td", {}, words ? h("a", { href }, words) : flag("none", "None yet"));
  const board = new Map(arr(L.film.board && L.film.board.scenes).map((s) => [s.id || s.sid, s]));
  const rows = arr(d.scenes).map((s) => {
    const jobs = arr(s.jobs).filter((j) => !j.rehearses && !j.archived);
    const takes = jobs.flatMap((j) => arr(j.takes).map((t) => `take:${j.id}/${t.n}`));
    const here = board.get(s.id) || {};
    const last = takes.findLast((k) => isIn(k, "waits")) || takes.find((k) => isIn(k, "in_cut")) || takes[takes.length - 1];
    const cut = arr(here.shots).filter((x) => isIn(`shot:${x.id}`, "in_cut")).length;
    return h("tr", {}, h("td", {}, ref(`scene:${s.id}`, at("storyboard", s.id), { title: whyOf(`scene:${s.id}`) })),
      cell(arr(here.beats).length || "", at("storyboard", s.id)), cell(s.shots || "", at("storyboard", s.id)),
      cell(jobs.length || "", jobs[0] && at("shoot", jobs[0].id)),
      cell(takes.length || "", last && `${at("shoot", last.slice(5).split("/")[0])}/${last.split("/").pop()}`),
      cell(s.shots ? meter(cut, s.shots, `${cut} of ${plural(s.shots, "shot")} in the cut`) : "", at("cut", s.id)));
  });
  return h("table", { class: "fl-table" }, h("thead", {}, h("tr", {}, [KINDS.scene.word, KINDS.beat.plural, KINDS.shot.plural, KINDS.job.plural, KINDS.take.plural, "In the cut"].map((x) => h("th", { attrs: { scope: "col" } }, x)))), h("tbody", {}, rows));
}

/** Where they stood, what came since, and what comes next. */
function story(L, next) {
  const line = (lead, ...rest) => h("p", { class: "fl-line" }, h("span", { class: "muted" }, `${lead} `), rest);
  const { last } = L;
  const since = [];
  if (last) {
    const takes = arr(L.film.takes && L.film.takes.jobs).filter((j) => !j.archived).flatMap((j) => arr(j.takes)).filter((t) => t.date > last.at).length;
    const changes = arr(L.changes).filter((c) => isWriter(c.by) && !c.reverted_by && c.at > last.at).length;
    if (takes) since.push(`${plural(takes, "version")} arrived`);
    if (changes) since.push(`AI changed ${plural(changes, "thing")}`);
  }
  const now = running(L);
  return [last ? line("You were at", h("a", { href: last.href }, last.words), h("span", { class: "muted" }, `, ${fmt.ago(last.at)}.`)) : null,
    since.length ? line("Since then", `${since.join(", and ")}.`) : null,
    now ? line("Now", now) : null,
    line("Next", h("a", { href: next.href }, next.say))];
}

/** What the film is made of, each a way to it. */
function madeOf(L) {
  const m = L.film.model || {};
  const f = filmOf(L);
  const at = (step, item) => stepHref(L.project, L.fid, step, item);
  const used = new Set(arr(m.scenes).flatMap((s) => arr(s.shots)).flatMap((s) => [...arr(s.cast), s.shows.location, ...arr(s.props)]));
  const some = arr(m.scenes).some((s) => arr(s.shots).length);
  const mine = (list) => arr(list).filter((x) => !some || used.has(x.name));
  const voices = [...new Set(arr(m.scenes).flatMap((s) => [...arr(s.lines), ...arr(s.script_lines)]).map((ln) => ln.who).filter(Boolean))];
  const has = (who) => arr(m.scenes).every((s) => [...arr(s.lines), ...arr(s.script_lines)].every((ln) => ln.who !== who || lineHeard(s, ln, arr(m.cast).find((x) => x.name === who))));
  const row = (name, chips, none) => [h("dt", {}, name), h("dd", {}, chips.length ? chips.map(chip) : none ? chip(none) : h("span", { class: "faint" }, "none yet"))];
  return h("dl", { class: "th-links" },
    row("Text", [f.has_story ? [sign("idea", "Idea"), at("idea")] : null, f.has_script ? [sign("script", "Script"), at("script")] : null, L.song ? [sign("song", L.song.label), at("idea")] : null].filter(Boolean), [act("write", "Write the idea"), at("idea")]),
    row(KINDS.cast.plural, mine(m.cast).map((x) => ref(`cast:${x.name}`, at("assets", `cast:${x.name}`)))),
    row(KINDS.location.plural, mine(m.locations).map((x) => ref(`location:${x.name}`, at("assets", `place:${x.name}`)))),
    arr(m.props).length ? row(KINDS.prop.plural, mine(m.props).map((x) => ref(`prop:${x.name}`, at("assets", `prop:${x.name}`)))) : null,
    row(KINDS.voice.plural, voices.map((v) => { const is = has(v) ? "has a voice or a sound" : "no voice yet"; return [[icon("voice"), h("span", { class: "ref-words" }, v), flag(has(v) ? "done" : "none", is, { alone: false })], at("assets", `voice:${v}`), `${v}, ${is}`]; })),
    row(KINDS.style.word, arr(m.styles).map((k) => ref(`style:${k.id}`, at("assets", `style:${k.id}`), { words: k.title })), [act("add"), at("assets", "style")]));
}

const filmForm = (L) => pageForm(L.ctx, `film:${L.fid}`, "Saved.");

/** Every field of the film, one form. */
function filmProps(L) {
  const f = filmOf(L);
  const form = f.format || {};
  const row = (key, kind, value, more = {}) => ({ key, kind, value, body: (v) => ({ op: "film.set", fid: L.fid, [key]: v }), ...more });
  return props(L.ctx, `film:${L.fid}`, [
    row("title", "text", f.title, { parse: needed("Give the film a title.") }),
    row("about", "area", f.about),
    row("aspect", "text", form.aspect),
    row("fps", "num", form.fps, { parse: amount(false, true) }),
    row("length", "num", f.target_length_s, { parse: amount(true) }),
    row("bpm", "num", form.bpm, { parse: amount(true) }),
    row("meter", "text", form.meter),
    row("background", "area", f.background),
    row("budget", "num", f.budget_usd, { parse: amount(true) }),
    row("order", "num", f.order, { placeholder: "Its place among the films of this world", parse: (v) => { if (!/^-?\d+$/.test(v)) throw new Error("A whole number: the lowest comes first."); return Number(v); } }),
    row("review_arrivals", "select", f.review_arrivals ? "on" : "off", { options: [["off", "Off"], ["on", "On"]], body: (v) => ({ op: "film.set", fid: L.fid, review_arrivals: v === "on" }) }),
    { key: "checks_now", label: "Checks now", node: h("div", { class: "props-say" }, arrivalsLine(L.ctx, L.fid, f.review_arrivals, L.film.model), h("p", { class: "small muted" }, ARRIVALS_HINT)) },
  ], filmForm(L).F);
}

function draw(L) {
  const f = filmOf(L);
  const next = nextOf(L);
  const d = L.film.d;
  const key = `film:${L.fid}`;
  redraw(L.main, [d.rev, d.live, L.changes && L.changes.length, L.song, L.film.run, L.film.aff && arr(L.film.aff.flags).length, L.ctx.builds(), whyNot(""), next], () => {
    L.stale = outOfDateSec(L, L.fid);
    const flags = L.film.aff && L.film.model ? arr(L.film.aff.flags).filter((x) => itemFilm(x.item, d, L.film.model) === L.fid) : [];
    return columns(
      h("div", {}, plainHead(f.title || "This film", key), h("h2", { class: "fl-first" }, "Write with AI"), aiPresses(L), filmProps(L)),
      h("div", {}, story(L, next),
        arr(d.scenes).length ? [h("h2", {}, "The film, by scene"), sceneTable(L)] : h("p", { class: "muted" }, "It has no scene yet. Scenes come from the script, or add one by hand."),
        h("p", {}, rehearseAll(L)),
        arr(d.notices).length ? h("ul", { class: "muted fl-notices" }, arr(d.notices).map((n) => h("li", {}, say(n)))) : null,
        h("h2", {}, "What it is made of"), madeOf(L), claudeSec(L), L.stale,
        flags.length ? flagsSection(L, flags, "") : null,
        arr(f.notes).length ? [h("h2", {}, "Notes"), f.notes.map((n) => h("p", {}, n.text))] : null));
  });
  const planned = plannedOf(d);
  const over = f.target_length_s && planned ? Math.round((planned - f.target_length_s) * 10) / 10 : 0;
  const x = filmForm(L);
  setFormBar(x, "update_film", {
    state: [h("span", {}, [planned ? `${planned} s${over ? `, ${Math.abs(over)} s ${over > 0 ? "over" : "under"} the length you set` : ""}` : "No length yet", plural(arr(d.scenes).length, "scene")].join(", ")),
      f.forked_from ? [", ", variantOf(L.project, f)] : null, ". ", d.next ? "Next: " : null, h("a", { href: next.href }, d.next ? `${d.next.words}.` : next.say)],
    others: [{ label: act("add_film"), onClick: () => openFilmAdd(L.ctx) },
      { label: act("delete_film"), disabled: Boolean(f.going), title: f.going ? "Something of this film is being made or read now. Delete it when that has ended." : "The film goes with all it holds. Its files stay, and Undo brings it back.",
        onClick: removeItem(L.ctx, "film", key, { op: "film.remove", fid: L.fid }, stepHref(L.project, null), " Its files stay, and what was paid stays in the spend.")[1] }],
    ask: () => L.ctx.askAi(key, f.title || "This film", { fields: x.F.fields(), title: "this film" }), what: "this film",
    more: [[act("add_scene"), () => openSceneAdd(L.ctx, (sid) => L.ctx.navigate(stepHref(L.project, L.fid, "storyboard", sid)))], [act("make_variant"), () => openVariantAdd(L.ctx, f)],
      undoItem(L.ctx, key, "this film"), activityItem(L.ctx, key, "this film")],
  });
}

/** The way to the whole film played from its pictures; off until there is something to play one after the other. */
function rehearseAll(L) {
  const off = arr(L.film.d.scenes).filter((s) => s.shots).length < 2;
  const x = { class: "btn small", title: off ? "Once two scenes have shots, they can be watched one after the other." : "Watch the scenes one after the other, each picture at its length, with the lines read out. Nothing is rendered." };
  return off ? h("button", { ...x, type: "button", disabled: true }, face(act("rehearse"))) : h("a", { ...x, href: stepHref(L.project, L.fid, "storyboard", "reel") }, face(act("rehearse")));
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
    if (ctx.data && L.film && L.changes && ctx.data.rev === L.film.d.rev && ctx.data.live === L.film.d.live && !ctx.runChanged) return void draw(L); // an AI may have begun or ended
    load(L, !!ctx.runChanged);
  },

  unmount() {
    if (live) live.el.classList.remove("framed");
    live = null;
  },
};
