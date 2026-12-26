// Who can answer a conversation, and who answers this one. No DOM here: claude.js and views/models.js draw it.

import { KIND_STEP, RUNG_STEP } from "./schema.js";

export const GEMINI = "gemini"; // Google's own program: it is given text, and only answers
export const CLAUDE = "claude";
/** The modes that change nothing: all that one without tools takes (the server refuses it in any other). */
export const READS = ["ask", "review"];

// ---- the assistants of this PC, as the server lists them (GET /api/health and /api/assistants)
const FIRST = { assistants: [{ id: CLAUDE, name: "Claude", how: "program", acts: true, why: null, why_named: null, model: "", goes_to: "Anthropic", cost: "" },
  { id: GEMINI, name: "Gemini", how: "program", acts: false, why: null, why_named: null, model: "", goes_to: "Google", cost: "" }],
default: "", answers: CLAUDE, checks: GEMINI, claude_models: ["fable", "opus", "sonnet", "haiku"] };
let here = FIRST;
export function setAssistants(d) {
  here = d && Array.isArray(d.assistants) && d.assistants.length ? d : FIRST;
}
export const thisPc = () => here;
export const assistants = () => here.assistants;
export const checks = () => here.checks;

/** The id in a model as a world, a page or a reply has it: "openai:gpt-6" -> "openai", "opus" and "claude-opus-5-6" -> "claude". */
function idOf(model) {
  const id = String(model || here.answers).split(":")[0];
  return here.assistants.some((a) => a.id === id) ? id : CLAUDE;
}
/** The assistant that answers with `model`; "" is this PC's own. */
export const assistantOf = (model) => here.assistants.find((a) => a.id === idOf(model)) || FIRST.assistants[0];
/** Why `model` cannot answer on this PC, in a sentence, or null. */
export const whyNot = (model) => { const a = assistantOf(model); return String(model || "").includes(":") ? a.why_named : a.why; };
/** Who gets the words, null when they stay on this PC. A model of Ollama's cloud leaves it, as the server has it. */
export function destination(model) {
  const a = assistantOf(model);
  const own = String(model || here.answers).split(/:(.*)/s)[1] || a.model || "";
  return a.goes_to || (a.id === "ollama" && /[:-]cloud$/i.test(own) ? "Ollama's own machines" : null);
}
/** What can be chosen here: this PC's own (""), Claude's models, and each other assistant that is set up; `now`, the one chosen, always. */
export function choices(now = "") {
  const out = [""];
  for (const a of here.assistants) {
    if (a.why) continue;
    if (a.id === CLAUDE) out.push(...(idOf("") === CLAUDE ? [] : [CLAUDE]), ...here.claude_models);
    else if (a.id !== here.answers) out.push(a.id);
  }
  out.push(...remembered().filter((m) => !out.includes(m) && isModel(m) && !whyNot(m)));
  return !now || out.includes(now) ? out : [...out, now];
}

// models named by hand ("Another model..."), kept in this browser so that every list has them
const NAMED = "film-desk.models";
function remembered() {
  try {
    const x = JSON.parse(localStorage.getItem(NAMED));
    return Array.isArray(x) ? x.filter((m) => typeof m === "string" && m.includes(":")) : [];
  } catch {
    return [];
  }
}
export function remember(model) {
  try { localStorage.setItem(NAMED, JSON.stringify([model, ...remembered().filter((m) => m !== model)].slice(0, 8))); } catch { /* no storage: it is used this once */ }
}
/** Whether `model` is one the server would take. */
export const isModel = (model) => model === "" || (typeof model === "string" && (here.claude_models.includes(model) || here.assistants.some((a) => a.id === model.split(":")[0])));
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
 * world's defaults by step. What cannot answer here, or not in this mode, leaves it to this PC's own ("").
 */
export function answering({ choice, models, step, mode }) {
  const wanted = choice !== null && choice !== undefined ? choice : (models && step && models[step]) || "";
  return !wanted || whyNot(wanted) || (!assistantOf(wanted).acts && !READS.includes(mode)) ? "" : wanted;
}

/** Said wherever Gemini's own program can be chosen. */
export const ALLOWANCE = "It uses the same Pro plan allowance as picture and video reviews: no charge per turn.";
export const UNPROVEN = "Read only is not yet proven on this PC: the check with the real tool has not passed here.";
/** What a message to `model` costs and where it goes. */
export const costWords = (model) => {
  const a = assistantOf(model);
  if (a.id === GEMINI) return ALLOWANCE;
  if (a.id === CLAUDE) return "Uses the Claude plan: no charge per turn.";
  const to = destination(model);
  return to && !a.goes_to ? `Your words go to ${to}.` : a.cost; // a model of Ollama's cloud beside one of this PC
};

/** Who gets the words in the box: what answers now (`now`), but words begun for one (`was`) never go to another company because the
 *  page under them changed. Google's program is the one exception: it takes no turn that changes something, so those go on to this PC's own. */
export const goesTo = (was, now) => (was !== null && was !== undefined && destination(now) && destination(now) !== destination(was) && !(was === GEMINI && now === "") ? was : now);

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

/** A model in words: "" -> "Claude, account default", "opus" -> "Claude Opus", "claude-opus-5-6" -> "Claude Opus 5.6", "openai:gpt-6" ->
 *  "GPT (gpt-6)". */
export function modelName(model) {
  const said = String(model || here.answers);
  if (said === CLAUDE) return "Claude, account default";
  const a = assistantOf(said);
  if (a.id !== CLAUDE) {
    const own = said.split(/:(.*)/s)[1] || a.model;
    return own ? `${a.name} (${own})` : a.name;
  }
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
