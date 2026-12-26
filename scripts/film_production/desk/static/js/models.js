// Who can answer a conversation, and who answers this one. No DOM here: claude.js and views/models.js draw it.

import { KIND_STEP, RUNG_STEP } from "./schema.js";

export const GEMINI = "gemini"; // Google's own program, on the plan it is signed in with
export const CLAUDE = "claude";
/** The modes that change nothing: all that a model without tools takes (the server refuses it in any other). */
export const READS = ["ask", "review"];

// ---- the assistants of this PC, as the server lists them (GET /api/health and /api/assistants)
const FIRST = { assistants: [{ id: CLAUDE, name: "Claude", how: "program", why: null, why_named: null, model: "", goes_to: "Anthropic", cost: "" },
  { id: GEMINI, name: "Gemini", how: "program", why: null, why_named: null, model: "", goes_to: "Google", cost: "" }],
default: "", answers: CLAUDE, checks: GEMINI, claude_models: ["fable", "opus", "sonnet", "haiku"], lists: {} };
let here = FIRST;
export function setAssistants(d) {
  here = d && Array.isArray(d.assistants) && d.assistants.length ? d : FIRST;
}
export const thisPc = () => here;
/** The models of each assistant, as it lists them itself (GET /api/assistants/models): {id: {at, why, old, models}}. */
export function setLists(lists) { here = { ...here, lists }; }
const listOf = (who) => (here.lists || {})[who] || { at: null, why: null, old: true, models: [] };
/** Whether its models can be chosen here: it is set up, or it was reached and listed some though none is chosen as its own yet. */
const offered = (a) => !a.why || (!a.why_named && listOf(a.id).models.length > 0);
/** Whether a list is missing or old (a day; a minute for a server of one's own), so that opening one asks again. */
export const listsOld = () => here.assistants.some((a) => {
  const { at, old } = listOf(a.id);
  return offered(a) && (!at || old || Date.now() / 1000 - at > (a.moves ? 60 : 86400));
});
export const assistants = () => here.assistants;
export const checks = () => here.checks;

/** The id in a model as a world, a page or a reply has it: "openai:gpt-6#high" -> "openai", "opus" and "claude-opus-5-6" -> "claude". */
function idOf(model) {
  const id = String(model || here.answers).split(/[:#]/)[0];
  return here.assistants.some((a) => a.id === id) ? id : CLAUDE;
}
/** The assistant that answers with `model`; "" is this PC's own. */
export const assistantOf = (model) => here.assistants.find((a) => a.id === idOf(model)) || FIRST.assistants[0];
/** Why `model` cannot answer on this PC, in a sentence, or null. */
export const whyNot = (model) => { const a = assistantOf(model); return String(model || "").includes(":") ? a.why_named : a.why; };

// ---- a model's parts, as core/assistants.py writes them: "openai:gpt-6#high"; "opus" and "gemini:~gemini-neon" are the newest of a kind
export const EFFORTS = [["minimal", "Minimal", "Min"], ["low", "Low"], ["medium", "Medium"], ["high", "High"], ["xhigh", "Extra high", "Extra"], ["max", "Max"]];
/** {who, name, effort}: name "" is the one its setting or its program has. */
export function parts(model) {
  const [words, effort = ""] = String(model || here.answers).split("#");
  const who = idOf(words);
  const name = who === CLAUDE ? (words === CLAUDE ? "" : words) : words.split(/:(.*)/s)[1] || "";
  const old = who === GEMINI && !effort && /^(.+)-(minimal|low|medium|high|xhigh|max)$/.exec(name); // as it was written before the two were kept apart
  return old ? { who, name: old[1], effort: old[2] } : { who, name, effort };
}
/** The way back. */
const written = (who, name, effort = "") => `${!name ? who : who === CLAUDE ? name : `${who}:${name}`}${effort ? `#${effort}` : ""}`;
/** The effort `model` works with: its own words', or this PC's setting of its assistant. */
export function effortIn(model) {
  const p = parts(model);
  return p.effort || (p.name || p.who === CLAUDE ? "" : assistantOf(p.who).effort || "");
}
/** `model` with another effort; "" is this PC's own by its name. */
export const withEffort = (model, effort) => { const p = parts(model); return written(p.who, p.name || (p.who === CLAUDE ? "" : assistantOf(p.who).model), effort); };
/** What its assistant's list says of `model`, or null. */
export function listed(model) {
  const p = parts(model);
  const name = p.name || (p.who === CLAUDE ? "" : assistantOf(p.who).model);
  return (name && listOf(p.who).models.find((m) => m.id === name || m.newest_as === name)) || null;
}
/** The efforts `model` takes. Of Claude's account default: what any of Claude's takes. */
export function effortsOf(model) {
  const m = listed(model);
  const p = parts(model);
  if (m) return m.efforts || [];
  return p.who === CLAUDE && !p.name ? (listOf(CLAUDE).models.find((x) => x.efforts) || { efforts: [] }).efforts : [];
}
/** Whether `model` was chosen by name and its assistant, which listed its models, has it no longer. Claude Code takes more than it lists. */
export function notListed(model) {
  const p = parts(model);
  return !!(p.name && p.who !== CLAUDE && listOf(p.who).models.length && !listed(model));
}

/** The number in a model's id: "gemini-4-neon" -> "4". */
const numberOf = (id) => (/(?:^|-)(\d+(?:[.-]\d{1,2})*)(?=-|$)/.exec(id) || ["", ""])[1].replace(/-/g, ".");
/** A listed model by its own name, with its number when the name leaves it out. */
const exactName = (m) => (!m.name ? m.id : /\d/.test(m.name) || !numberOf(m.id) ? m.name : `${m.name} ${numberOf(m.id)}`);
/** Its kind: the name without the number. */
const kindName = (m) => (m.name ? m.name.replace(/\s*\d+(\.\d+)*/, "").trim() : m.newest_as.replace(/^~/, "")) || m.id;

const MAIN = 6; // models an assistant shows before "All models"
/**
 * What can be chosen, one group per assistant that is set up: {id, name, title, service, why: what it said instead of its list, at, main,
 * all}, both lists of {value, name, note, tip, id, efforts, tools}, named without the assistant's own name. main: as set up, the newest of
 * each kind, which goes on being the newest, the last two chosen here from further down, and `keep`, the one in use; all: every model by
 * its own name. only: one assistant, set up or not; not: one that is left out; reads: main has those too
 * that cannot use tools.
 */
export function groups({ only = null, not = null, keep = null, reads = true } = {}) {
  const these = here.assistants.filter((a) => (only ? a.id === only : a.id !== not && offered(a)));
  return these.map((a) => {
    const list = listOf(a.id);
    const short = (words) => (words.startsWith(`${a.name} `) ? words.slice(a.name.length + 1).replace(/^\((.*)\)$/, "$1") : bare(a, words));
    const row = (m, value, name, note, tip) => ({ value: written(a.id, value), name: short(name), note, tip, id: m.id, efforts: m.efforts || [], tools: m.tools });
    const exact = (m) => row(m, m.id, exactName(m), m.newest_as ? "newest" : "", m.newest_as ? `Always ${exactName(m)}, also when a newer one comes out` : exactName(m));
    const newest = (m) => (!m.newest_as ? row(m, m.id, exactName(m), "", exactName(m)) : m.name && numberOf(m.id)
      ? row(m, m.newest_as, kindName(m), `now ${numberOf(m.id)}`, `The newest, now ${exactName(m)}. It moves up by itself`) : row(m, m.newest_as, m.id, "newest", `The newest, now ${m.id}. It moves up by itself`));
    const named = (value, note) => ({ value, name: short(plainName(parts(value), a)), note, tip: modelName(value), id: parts(value).name, efforts: effortsOf(value), tools: (listed(value) || {}).tools });
    const main = [];
    if (a.id === CLAUDE) main.push({ value: CLAUDE, name: "Account default", note: "", tip: "The one your Claude account is set to", id: "", efforts: effortsOf(CLAUDE) });
    else if (!only && a.model && !a.why) main.push({ ...named(withEffort(a.id, ""), "as set up"), value: a.id });
    const own = main.length && a.id !== CLAUDE ? listed(a.id) : null;
    main.push(...list.models.filter((m) => !m.older && m !== own && (reads || m.tools !== false)).slice(0, MAIN).map(newest));
    if (a.id === CLAUDE && !list.models.length) main.push(...here.claude_models.map((m) => ({ value: m, name: short(modelName(m)), note: "newest", tip: "", id: m, efforts: [] })));
    const there = (value) => main.some((x) => withEffort(x.value, "") === value);
    for (const value of remembered().map((m) => withEffort(m, "")).filter((m, i, all) => parts(m).who === a.id && all.indexOf(m) === i && !there(m) && !notListed(m)).slice(0, 2)) main.push(named(value, ""));
    if (keep !== null && parts(keep).who === a.id && parts(keep).name && !there(withEffort(keep, ""))) main.push(named(withEffort(keep, ""), notListed(keep) ? "no longer offered" : ""));
    const twice = these.some((x) => x !== a && x.name === a.name);
    return { id: a.id, name: twice && a.needs_key ? `${a.name}, key` : a.name, title: a.title, service: a.how === "service", why: list.why, at: list.at, main, all: list.models.map(exact) };
  });
}
/** Who gets the words, null when they stay on this PC. A model of Ollama's cloud leaves it, as the server has it. */
export function destination(model) {
  const a = assistantOf(model);
  const own = parts(model).name || a.model || "";
  return a.goes_to || (a.id === "ollama" && /[:-]cloud$/i.test(own) ? "Ollama's own machines" : null);
}
/** Nobody can answer here: no assistant is set up. */
export const nobody = () => here.assistants.every((a) => a.why);

// models chosen from further down a list, or named by hand: kept in this browser so that every list has them at hand
const NAMED = "film-desk.models";
function remembered() {
  try {
    const x = JSON.parse(localStorage.getItem(NAMED));
    return Array.isArray(x) ? x.filter((m) => m && isModel(m) && parts(m).name) : [];
  } catch {
    return [];
  }
}
export function remember(model) {
  try { localStorage.setItem(NAMED, JSON.stringify([model, ...remembered().filter((m) => m !== model)].slice(0, 8))); } catch { /* no storage: it is used this once */ }
}
/** Whether `model` is one the server would take. */
export const isModel = (model) => model === "" || (typeof model === "string" && (/^claude-[a-z0-9]/.test(model) || [...here.claude_models, ...here.assistants.map((a) => a.id)].includes(model.split(/[:#]/)[0])));
/** Another assistant that is set up here, to judge what `who` wrote; null when there is none. */
export function otherThan(who) {
  const id = idOf(who);
  if (idOf("") !== id && !whyNot("")) return here.answers;
  const other = here.assistants.find((a) => a.id !== id && !a.why);
  return other ? other.id : null;
}

/** The step whose default answers the conversation `key`; `page`: the step on screen, for a conversation about no one step. */
export function stepOf(key, page) {
  const [kind, id = ""] = String(key || "").split(/:(.*)/s);
  const part = id.includes("/") ? id.slice(id.lastIndexOf("/") + 1) : "";
  if (kind === "rung" || kind === "film") return RUNG_STEP[part] || (kind === "rung" ? "storyboard" : page || null);
  return KIND_STEP[kind] || page || null;
}

/**
 * The model that answers. `choice`: the director's own for this world, null for the step's default; `models`: the
 * world's defaults by step. What cannot answer here leaves it to this PC's own ("").
 */
export function answering({ choice, models, step }) {
  const wanted = choice !== null && choice !== undefined ? choice : (models && step && models[step]) || "";
  return !wanted || whyNot(wanted) ? "" : wanted;
}

/** Whether Google's own program answers for it, on the Google plan. */
const onGoogle = (a) => a.how === "program" && a.id !== CLAUDE;
/** What a message to `model` costs and where it goes. */
export const costWords = (model) => {
  const a = assistantOf(model);
  if (onGoogle(a)) return "Uses the Google plan, the same allowance as picture and video reviews: no charge per turn.";
  if (a.id === CLAUDE) return "Uses the Claude plan: no charge per turn.";
  const to = destination(model);
  return to && !a.goes_to ? `Your words go to ${to}.` : a.cost; // a model of Ollama's cloud beside one of this PC
};

/** The same in a few words, for the foot of the menu. */
export function costShort(who) {
  const a = assistantOf(who);
  if (a.id === CLAUDE || onGoogle(a)) return `On your ${a.id === CLAUDE ? "Claude" : "Google"} plan`;
  return a.paid ? `Charged per message by ${a.goes_to}` : a.goes_to ? `Goes to ${a.goes_to}` : "Stays on this PC, free";
}

/** Who gets the words in the box: what answers now (`now`), but words begun for one (`was`) never go to another company because the
 *  page under them changed. */
export const goesTo = (was, now) => (was !== null && was !== undefined && destination(now) && destination(now) !== destination(was) ? was : now);

/** Said beside Send when what answers here is no longer what the typed words were begun for; "" when it is. */
export function switched(was, now, step) {
  if (was === null || was === undefined || was === now) return "";
  const why = `${step ? `${step}'s default answers on this page: ` : ""}${modelName(now)}, not ${modelName(was)}.`;
  return goesTo(was, now) === was ? `${why} This message still goes to ${modelName(was)}; choose ${whoOf(now)} in the list to send it to ${destination(now)}.` : why;
}

/** The name of who wrote or answers: an assistant's id, or a model. */
export const whoOf = (model) => assistantOf(model).name;

/** Whether a line of a conversation was written by an assistant. */
export const isWriter = (role) => here.assistants.some((a) => a.id === role);
/** Who wrote a note, a flag or a version, as a page says it; "" when nobody knows. */
export const writerOf = (by) => (by === "director" ? "You" : (here.assistants.find((a) => a.id === by) || {}).name || "");

/** A model in words: "" -> "Claude, account default", "opus" -> "Claude Opus", "claude-opus-5-6" -> "Claude Opus 5.6", "openai:gpt-6#high"
 *  -> "GPT (gpt-6), high". */
export function modelName(model) {
  const p = parts(model);
  const a = assistantOf(p.who);
  const effort = effortIn(model);
  return `${plainName(p, a)}${effort ? `, ${(EFFORTS.find(([e]) => e === effort) || ["", effort])[1].toLowerCase()}` : ""}`;
}
/** A model's name without its maker's word where the assistant's says it already: "Claude on Google", "Claude Opus 5.5" -> "Opus 5.5". */
function bare(a, words) {
  const maker = `${a.name.split(" ")[0]} `;
  return a.how === "program" && a.name.startsWith(maker) && words.startsWith(maker) ? words.slice(maker.length) : words;
}
function plainName(p, a) {
  if (p.who !== CLAUDE) {
    const own = p.name || a.model;
    if (!own) return a.name;
    const m = listed(p.who === GEMINI ? `${GEMINI}:${own}` : written(p.who, own));
    const words = !m ? own.replace(/^~/, "") : own.startsWith("~") ? kindName(m) : exactName(m);
    return words.startsWith(a.name) ? words : `${a.name} (${bare(a, words)})`;
  }
  if (!p.name) return "Claude, account default";
  const said = p.name;
  const m = /^(?:claude-)?([a-z]+)((?:-\d{1,2})*)(?:-\d{6,})?(\[.*\])?$/.exec(said);
  if (!m) return `Claude (${said})`;
  const version = m[2].split("-").filter(Boolean).join(".");
  return `Claude ${m[1][0].toUpperCase()}${m[1].slice(1)}${version ? ` ${version}` : ""}`;
}

// ---- who does what a press on the page asks for, by name: "Have Claude write it"
let doer = null;
/** The model that takes a Do turn on the open page (claude.js says it). -> whether the name changed, so the page is drawn again. */
export function setDoer(model) {
  const was = whoOf(doer || "");
  doer = model || null;
  return whoOf(doer || "") !== was;
}
/** The model a plain press goes to. */
export const doing = () => (one !== null ? one : doer || "");
export const ai = () => whoOf(doing());

// ---- the one chosen for a single press (whopick.js), held while that press is under way: until its work is done and the dialogs it
// opened are closed. What it hands over in that time goes to this one, and what a page says meanwhile names it.
let one = null;
let holds = 0;
let gone = () => {};
export const chosenNow = () => one;
/** fn(): the choice for one press is over, and a page drawn meanwhile may still name it. */
export function onChosenGone(fn) { gone = fn; }
export function hold() {
  if (one === null) return () => {};
  let held = true;
  holds++;
  return () => {
    if (!held) return;
    held = false;
    holds--;
    setTimeout(() => { if (!holds && one !== null) { one = null; gone(); } }, 0); // a dialog closes just before its press hands the work over
  };
}
/** Carry out run() with `model`; null or undefined: with the one that has it anyway. -> what run gives */
export function pressed(model, run) {
  if (model === null || model === undefined) return run();
  one = model;
  const free = hold();
  let out;
  try {
    out = run();
  } finally {
    if (!out || !out.then) free();
  }
  if (out && out.then) out.then(free, free);
  return out;
}
/** A press on the page itself, with no choice of its own: one chosen for an earlier press is not for this one. */
export function plainly() { if (one !== null) { one = null; gone(); } }
