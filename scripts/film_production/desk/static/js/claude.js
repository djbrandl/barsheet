// barsheet: the conversation panel in the right dock. Who answers is chosen here (models.js).
// One thread is shown at a time: the general conversation ("project") or one item's discussion ("<kind>:<id>").
// The server keeps every thread in the project and the session to resume; the page reads a thread's turns when it is
// opened and after each turn, and keeps none of it in storage. A turn that is still running for
// another thread or project keeps writing into its own transcript. Claude's text is turned into DOM nodes by
// markdown.js: nothing from the stream or the stored turns is ever parsed as HTML.
// While a turn runs, one line says what Claude is doing, for how long, with Stop; a message written meanwhile is held
// as the next one (nextmessage.js).

import { modelPick } from "./whopick.js";
import { asItStands, setUp } from "./assistants.js";
import { api } from "./api.js";
import { h, add, clear, button, spinner, errorText, fmt, modal, toast } from "./ui.js";
import { act, sign, icon, relabel, byAi } from "./icons.js";
import { itemHref, itemLabel } from "./form.js";
import { readyButton } from "./runs.js";
import { openRoutines, routineMessage } from "./routines.js";
import { stepHref, modelsHref, STEP_LABELS, pageStep } from "./nav.js";
import { notice } from "./notices.js";
import { tipsOf, setTips, dropTips } from "./tips.js";
import { ai, setDoer, isWriter, CLAUDE, READS, assistantOf, whyNot, destination, nobody, assistants, isModel, otherThan, checks, costWords, stepOf, answering, goesTo, switched, whoOf, modelName, chosenNow, thisPc } from "./models.js";
import { nextMessages, WHY } from "./nextmessage.js";
import { lookedUp } from "./lookedup.js";
import { renderRich } from "./markdown.js";
import { inWords, known, named, titleOf, told } from "./names.js";
import { showWork, askedFor, writesPrompt, changesBlock, sceneBlock, doneWords } from "./work.js";

const FOLLOW_KEY = "film-desk.follow";
const MODEL_KEY = "film-desk.model."; // + the world: the model the director picked there
const STEP_CHOICE = "step"; // the choice "the step's default" in the model list
const GENERAL = "project";
/** Why a turn ended with an error, as far as the desk knows, and what mends it. `x`: the turn or its done event. */
const errorWords = (x) => (x.why === "signed_out" ? `Claude is signed out on this PC. Open a terminal, run: claude auth login, then ask again.` : x.problem || "The turn ended with an error.");
const GENERAL_LABEL = "General conversation";
/** The panel's "project" while the Platform tab is open: its one thread is the platform conversation. */
export const PLATFORM_SPACE = ":platform";
const PLATFORM_KEY = "platform";
const PLATFORM_LABEL = "Film platform";
const isPlat = (p) => p === PLATFORM_SPACE;
const generalKey = (p) => (isPlat(p) ? PLATFORM_KEY : GENERAL);
const CARRY_KEY = "film-desk.review-carry"; // "1": what a review suggests is carried out by itself
const REVIEW_MOST = 20; // saves one review takes in, as on the server
const QUICK_PROMPTS = ["Where are we?", "What is the next step?"]; // each is a question, ready to send
// the one line of standing copy, in an empty conversation only
const hintProject = () => `${ai()} fills in the world and its films and hands you the button for anything that makes a video or a picture. It never starts one.`;
const HINT_PLATFORM = "Ask the platform specialist about the inbox, the capability list or a rule. It never starts anything.";
const STICK_PX = 40;
const OPINION = "opinion"; // a second opinion on one reply, drawn under it
const CHECK = "check"; // the world consistency read, pressed on the world page
const AUTO_CHECK = "film-desk.film-check"; // "0": a film is not checked by itself after a change asked for here
const CHECK_TEXT = "Check every script, the cast list, the places and the locks for contradictions.";
const FILM_CHECK_TEXT = "Check the scenes and prompts of this film against each other.";
const BUSY_OTHER = "A turn is still running in another conversation of this project.";
const REREAD_MS = 1500;
const STOP_MS = 5000; // a stopped turn's stream that has not ended by then is closed from here
// [mode, chip, what it does]; the order of the chips
const MODES = [
  ["ask", "Ask", "Answers. Changes nothing."],
  ["review", "Check", "Reports facts against the plan and the rules. Changes nothing."],
  ["revise", "Revise", "Makes a new version, or proposes the change for you to accept."],
  ["do", "Do", "May take the free steps."],
];
const MODE_TAG = { ask: "Ask", review: "Check", revise: "Revise", apply: "Apply", decline: "Do Not Apply", ramify: "Agent Review", polish: "Prompt Review", check: "Contradictions" };
const LEARN_ACTIONS = [["keep", act("accept", "Keep for This World")], ["platform", act("send", "Send to the Platform")], ["drop", act("dismiss", "Drop")]];
const APPLY_TEXT = "Apply the proposed change.";

const BUILD_KEY = "film-desk.builds";
function readBuilds() {
  try {
    const all = JSON.parse(sessionStorage.getItem(BUILD_KEY) || "[]");
    return Array.isArray(all) ? all.filter((x) => Array.isArray(x) && x[1] && typeof x[1].film === "string").map(([p, b]) => [p, { ...b, again: true }]) : [];
  } catch {
    return [];
  }
}

function store(op, key, value) {
  try {
    if (op === "get") return localStorage.getItem(key);
    if (op === "set") localStorage.setItem(key, value);
    else localStorage.removeItem(key);
  } catch {
    // private mode or no storage: the choice just does not persist
  }
  return null;
}

// ----------------------------------------------------------------------------- turns as nodes
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const lineNode = (cls, text) => h("div", { class: `rev-cl-line ${cls}` }, text);
/** Milliseconds as "0:07", "12:40". */
const clock = (ms) => {
  const s = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

function directorNode(text, mode) {
  const plain = askedFor(text, mode);
  return h("div", { class: "rev-cl-msg user" },
    h("div", { class: "rev-cl-who" }, "You", MODE_TAG[mode] ? h("span", { class: "rev-cl-mode" }, MODE_TAG[mode]) : null),
    h("div", { class: "rev-cl-text" }, plain ? plain[0] : told(text)));
}

/**
 * A turn's tool activity, folded: one closed disclosure ("3 steps") holding each step's line. A blocked command reads
 * in the neutral colour; the list turns red only when the turn failed. -> {el, add(kind, text), fail()}
 */
function stepsFold() {
  const list = h("ul", { class: "rev-cl-steplist" });
  const summary = h("summary", {}, "");
  const el = h("details", { class: "rev-cl-steps", hidden: true }, summary, list);
  let n = 0;
  return {
    el,
    add(kind, text) {
      n++;
      list.appendChild(h("li", { class: kind === "denied" ? "denied" : "" }, kind === "denied" ? `blocked: ${text}` : text));
      summary.textContent = plural(n, "step", "steps");
      el.hidden = false;
    },
    fail() {
      el.classList.add("failed");
    },
  };
}

/** Who wrote a reply, by the model that was named when it was written; lines from before models were kept name none. */
function editsRow(project, edits) {
  const n = edits.rows.length;
  return h("div", { class: "rev-cl-actions" }, h("div", { class: "rev-cl-actions-head" }, h("b", {}, plural(n, "suggestion", "suggestions")),
    h("a", { class: "btn small", href: itemHref(project, `job:${edits.job}`), on: { click: () => { if (!tipsOf(project, edits.job)) setTips(project, edits.job, edits.rows); } } }, "See them beside the prompt")));
}

function whoNode(role, model, opinion) {
  return h("div", { class: "rev-cl-who" }, !model || (role !== CLAUDE && assistantOf(model).id !== role) ? whoOf(role) : modelName(model), opinion ? h("span", { class: "rev-cl-mode" }, "Second opinion") : null);
}

/** A stored reply: its text, the tools it used and was refused, and how it ended when that was not "done". */
/** A review's words without the lines its card shows; while it is still written, without any such line. */
const withoutActions = (text, actions = null) => text.split("\n").filter((x) => !/^[-*\s]*ACTION(\s|$)/.test(x) || (actions && !actions.some((a) => a && x.includes(a.text)))).join("\n");

/** The answer without the mark of its question, which stands on the page with a press for each answer. */
const withoutMark = (text) => text.replace(/^[*\s]*QUESTION:?[*\s]*$/gm, "");

/** A prompt review's words without its suggestions, which stand beside the prompt; while it is written, up to the first one. */
const withoutEdits = (text) => text.split(/^[-*\s]*SUGGEST:/m)[0].trimEnd();

function storedReplyNode(turn, opinion = false) {
  const el = h("div", { class: `rev-cl-msg claude${opinion ? " opinion" : ""}` }, whoNode(turn.role, turn.model, opinion));
  let text = typeof turn.text === "string" ? turn.text : "";
  if (Array.isArray(turn.actions) && turn.actions.length) text = withoutActions(text, turn.actions);
  if (turn.edits) text = withoutEdits(text);
  text = withoutMark(text);
  if (text.trim()) {
    const run = h("div", { class: "rev-cl-run" });
    renderRich(run, text, { blocks: [], words: told });
    el.appendChild(run);
  }
  const names = (x) => [...new Set((Array.isArray(x) ? x : []).filter((n) => typeof n === "string" && n))];
  const tools = names(turn.tools);
  const denied = names(turn.denied);
  const failed = turn.ended === "error" || turn.ended === "timeout";
  if (tools.length || denied.length) {
    const steps = stepsFold();
    for (const name of tools) steps.add("tool", name);
    for (const name of denied) steps.add("denied", name);
    if (failed) steps.fail();
    el.appendChild(steps.el);
  }
  const found = lookedUp(turn.looked_up);
  if (found) el.appendChild(found);
  if (turn.ended === "stopped") el.appendChild(lineNode("quiet", "stopped"));
  else if (turn.ended === "error") el.appendChild(lineNode("red", errorWords(turn)));
  else if (turn.ended === "timeout") el.appendChild(lineNode("red", "The turn ran out of time and was stopped."));
  else if (!text.trim() && !tools.length) el.appendChild(lineNode("quiet", "no text"));
  return el;
}

/** "field: 'before' -> 'after'; ..." for a change's fields, as the server words a review's line. */
function fieldsText(fields) {
  const list = Array.isArray(fields) ? fields.filter((f) => f && typeof f === "object") : [];
  if (!list.length) return "no field differs";
  const q = (v) => `'${String(v ?? "").replace(/['"]/g, "")}'`;
  return list.map((f) => `${f.field}: ${q(f.before)} -> ${q(f.after)}`).join("; ");
}

// ----------------------------------------------------------------------------- the panel
export function mountPanel(el, shell) {
  const transcripts = new Map(); // `${project}\n${key}` -> transcript
  const openKey = new Map(); // project -> the key of the thread shown for it
  let project = null; // a project's name, PLATFORM_SPACE, or null
  let focus = null;
  let destroyed = false;

  /** The one who takes a turn that changes something, when nothing is chosen, is set up on this PC. */
  const doerHere = () => !whyNot("");
  /** The one that answers with `model` is on this PC. */
  const canAnswer = (model) => !whyNot(model);
  const tid = (p, key) => `${p}\n${key}`;

  // ---- fixed parts
  // the director's pick of a model, one per world, kept in this browser; null: they picked nothing, the step's default answers
  const picks = new Map();
  function pickOf(p) {
    if (!picks.has(p)) {
      const kept = store("get", MODEL_KEY + p);
      picks.set(p, kept !== null && isModel(kept) ? kept : null);
    }
    return picks.get(p);
  }
  /** What was chosen for the conversation: for its next message alone (a press that filled the box), else for the world. */
  const choiceOf = (t) => (t.once !== null ? t.once : pickOf(t.project));
  function setPick(p, model) {
    picks.set(p, model);
    store(model === null ? "remove" : "set", MODEL_KEY + p, model);
  }

  // who answers the shown conversation: the step's default, or the pick
  const setUpHere = (t) => (a) => {
    if (a.how !== "service") return void (location.hash = "#/health"); // a program is installed outside the desk; the page says how
    setUp(a, async () => {
      await shell.refreshHealth();
      if (cur() === t && !whyNot(a.id)) { t.once = null; setPick(t.project, thisPc().answers === a.id ? null : a.id); typedNow(t); }
      updateControls();
    });
  };
  const modelSel = modelPick("Answered by", () => {
    const t = cur();
    const { step, pick, preset } = chosenFor(t);
    return { now: pick === null ? STEP_CHOICE : pick, model: pick === null ? preset : pick, reads: READS.includes(t.mode), setUp: setUpHere(t),
      extra: [[STEP_CHOICE, preset ? `${STEP_LABELS[step]}'s default` : "Default", modelName(preset)], ...(preset ? [["", "This PC's default", modelName("")]] : [])],
      done: (m) => {
        t.once = null;
        setPick(t.project, m === STEP_CHOICE ? null : m);
        typedNow(t);
        updateControls();
      } };
  });
  modelSel.el.classList.add("rev-cl-model");
  const modelsLink = h("a", { class: "small", title: "The model each step starts with, on the world's page" }, "Who answers each step");
  const hideBtn = button(act("hide_chat", "Hide the Conversation"), { kind: "ghost small", title: "The / key opens it again", onClick: () => { closeMore(); if (shell.setDock) shell.setDock(false); } });

  // Follow: the screen moves to the item of a turn's first change (default on, remembered)
  const followBox = h("input", { type: "checkbox", checked: store("get", FOLLOW_KEY) !== "0" });
  followBox.addEventListener("change", () => store("set", FOLLOW_KEY, followBox.checked ? "1" : "0"));
  const followLabel = h("label", { class: "rev-cl-follow", title: "Open the item a turn changes first, unless you moved during the turn" }, followBox, " Follow");

  const threadLabel = h("span", { class: "rev-cl-thread-name truncate" });
  const threadsBtn = button(act("history", "Other Conversations"), { kind: "small ghost", onClick: () => { closeMore(); openThreadList(); } });
  threadsBtn.setAttribute("aria-haspopup", "dialog");
  const newBtn = button(act("new"), { kind: "small ghost", onClick: () => newConversation() });
  newBtn.setAttribute("aria-label", "New conversation");
  const noteBtn = button(act("new", "Note a Learning"), { kind: "small ghost", onClick: () => { closeMore(); noteLearning(); } });
  const routinesBtn = button(sign("list", "Routines"), { kind: "small ghost", title: "Named procedures; one runs as a Do turn in the world conversation", onClick: () => { closeMore(); openRoutines((name) => runRoutineHere(name)); } });
  routinesBtn.setAttribute("aria-haspopup", "dialog");
  noteBtn.setAttribute("aria-haspopup", "dialog");
  const slot = h("div", { class: "rev-cl-slot" }); // holds the current thread's message list
  const box = h("textarea", { class: "textarea rev-cl-box", rows: 3, attrs: { "aria-label": "Message" } });
  const about = h("div", { class: "rev-cl-about", hidden: true }); // what "this" means in a message: the thing open on the page

  const loadedLine = h("div", { class: "rev-cl-about", hidden: true, attrs: { role: "status" } }); // what Ask AI read, until it is sent

  // the overflow menu: the other conversations, Routines, Note a learning, Hide
  const moreSummary = h("summary", { class: "btn small ghost", attrs: { "aria-label": "More: other conversations, routines, note a learning, hide" } }, [icon("more"), "More"]);
  const more = h("details", { class: "rev-cl-more" }, moreSummary,
    h("div", { class: "rev-cl-menu", attrs: { role: "group", "aria-label": "More" } },
      threadsBtn, routinesBtn, noteBtn, hideBtn));
  function closeMore() {
    more.open = false;
  }
  more.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !more.open) return;
    e.stopPropagation();
    closeMore();
    moreSummary.focus();
  });
  document.addEventListener("mousedown", (e) => { if (more.open && !more.contains(e.target)) closeMore(); });
  // Send, or Send next while a turn of this project runs: the message is held until that turn ends
  const sendBtn = button(act("send"), { kind: "primary", onClick: () => send() });

  // for the next message alone: it is off again once that is sent
  const onlineBtn = button(act("look_up"), { kind: "small ghost", onClick: () => { const t = cur(); if (t) { t.online = !t.online; updateControls(); } } });
  onlineBtn.classList.add("rev-cl-online");
  const onlineSays = h("span", { class: "small muted" });

  box.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      send();
    }
  });

  box.addEventListener("input", () => { // the words are meant for the one that answers as they are begun
    const t = cur();
    if (!t) return;
    if (!box.value.trim()) t.typedFor = null;
    else if (t.typedFor === null) typedNow(t);
    updateControls();
  });

  // one line per running turn: the open project's first, then any other world's
  const unsentWords = h("span", { class: "rev-cl-status-words", attrs: { role: "status" } });
  const unsentLine = h("div", { class: "rev-cl-status", hidden: true }, unsentWords, button(act("open", "Go to It"), { kind: "small ghost", onClick: () => { const m = unsentElsewhere(); if (m) goTo(m.t); } }));
  const statusHost = h("div", { class: "rev-cl-statuses", hidden: true }, unsentLine);
  let ticking = 0;
  // the same in the top bar while the panel is not on screen; nothing there otherwise
  let awayTurn = null;
  let awayTo = null;
  const awayGo = button("", { kind: "ghost small top-turn-go", onClick: () => { if (awayTo) goTo(awayTo); } });
  const awayStop = button(act("stop"), { kind: "small", onClick: () => stop(awayTurn) });
  const away = h("span", { class: "top-turn", hidden: true }, awayGo, awayStop);

  // the held next message of the open project, shown from any of its threads
  const nextHead = h("div", { class: "rev-cl-next-head small" });
  const nextText = h("div", { class: "rev-cl-next-text" });
  const nextWhy = h("div", { class: "small muted", attrs: { role: "status" } });
  const nextSend = button(act("send", "Send Now"), { kind: "small", onClick: () => sendHeld() });
  const nextBar = h("div", { class: "rev-cl-next", hidden: true, attrs: { role: "group", "aria-label": "Next message" } },
    nextHead,
    nextText,
    nextWhy,
    h("div", { class: "row wrap" },
      nextSend,
      button(act("write"), { kind: "small", title: "Back into the box", onClick: () => editHeld() }),
      button(act("remove"), { kind: "small ghost", onClick: () => { next.take(project); focusBox(); } })));

  // a film Claude builds on, one text a turn: world -> {film, title, last (the message sent last), what, left}
  // kept for this tab, so that a page loaded again goes on with it
  const building = new Map(readBuilds());
  let leaving = false;
  const keepBuilds = () => {
    if (leaving) return; // a turn cut off by the page going is not a stop
    try { sessionStorage.setItem(BUILD_KEY, JSON.stringify([...building].map(([p, b]) => [p, { ...b, last: null }]))); } catch { /* no storage: a reload ends it */ }
  };
  const endBuild = (p) => {
    if (!building.delete(p)) return;
    keepBuilds();
    if (!destroyed && p === project) shell.buildEnded(); // the page's main press was waiting for it
  };
  // a question closed without an answer stays closed when its conversation is read again
  const closedKey = (t) => `film-desk.closed.${t.project}/${t.key}`;
  const closeQuestion = (t) => { store("set", closedKey(t), t.question.text); t.question = null; };
  window.addEventListener("pagehide", () => { leaving = true; });
  const ends = new Map(); // world -> what the last turn there did, for its pages: {words, t, bad, read, href, go}; gone when they move on
  const reviews = new Map(); // world -> [{change} or {note}, and who does it when that was chosen]: saves whose review waits for the running turn
  const carrying = new Map(); // world -> {text, who}: the message that carries out what a review suggested, waiting likewise
  // "<world>|<film>" -> {p, film, scenes: [ids] that got new prompts, parts: [[ids]] the readings still to do or null: not asked yet, of: how many
  // in all, model, pressed, done}: a film is read in parts, one turn each, when nothing else goes first
  const rechecks = new Map();
  const applyBtn = button(act("accept", "Apply This Change"), { kind: "small primary", onClick: () => applyProposal() });
  const declineBtn = button(act("dismiss", "Do Not Apply"), { kind: "small", onClick: () => declineProposal() });
  const proposalBar = h("div", { class: "rev-cl-proposal", hidden: true, attrs: { role: "group", "aria-label": "Proposed change" } },
    h("span", { class: "rev-cl-proposal-text" }, "A change is proposed."),
    h("span", { class: "spacer" }),
    applyBtn,
    declineBtn);

  // a PROPOSED LEARNING waiting for the director's answer
  const learnHead = h("div", { class: "rev-cl-learn-head small" });
  const learnText = h("div", { class: "rev-cl-learn-text" });
  const learnBtns = LEARN_ACTIONS.map(([action, label]) => {
    const b = button(label, { kind: action === "drop" ? "small ghost" : "small", onClick: () => answerLearning(action) });
    b.dataset.action = action;
    return b;
  });
  const learnBar = h("div", { class: "rev-cl-learn", hidden: true, attrs: { role: "group", "aria-label": "Proposed learning" } },
    learnHead,
    learnText,
    h("div", { class: "row wrap" }, learnBtns));

  const modeBtns = MODES.map(([id, label]) =>
    h("button", { class: "btn small rev-cl-chip", type: "button", dataset: { mode: id }, attrs: { "aria-pressed": "false" }, on: { click: () => setMode(id) } }, label));
  const modeLine = h("div", { class: "rev-cl-modeline" });
  const setWords = h("summary", {}); // what it may do, in one line; the choices are under it

  const switchLine = h("div", { class: "rev-cl-switched warn", hidden: true, attrs: { role: "status" } }); // who answers changed under typed words


  const quickBtns = QUICK_PROMPTS.map((q) => button(act("ask", q), { kind: "small", onClick: () => prefill(q) }));
  const quick = h("div", { class: "rev-cl-quick" }, quickBtns);
  const missing = h("div", { class: "rev-cl-missing banner warn" });
  const root = h("div", { class: "rev-cl", hidden: true },
    h("div", { class: "rev-cl-head" },
      h("h2", { class: "rev-cl-title" }, icon("claude"), "Chat"),
      threadLabel,
      h("span", { class: "spacer" }),
      newBtn,
      more),
    missing,
    slot,
    statusHost,
    proposalBar,
    learnBar,
    quick,
    nextBar,
    switchLine,
    about,
    loadedLine,
    h("div", { class: "rev-cl-input" }, box, h("div", { class: "rev-cl-look" }, onlineBtn, onlineSays), h("div", { class: "rev-cl-by" }, modelSel.el, sendBtn)),
    h("details", { class: "rev-cl-modes" }, setWords,
      h("div", { class: "rev-cl-chips", attrs: { role: "group", "aria-label": "What it may do" } }, modeBtns),
      modeLine,
      h("span", { class: "rev-cl-opts" }, followLabel, modelsLink)));
  el.appendChild(root);

  // ---- the server, by space: a project's threads, or the platform's one thread
  const io = {
    read: (t) => (isPlat(t.project) ? api.platformThread() : api.thread(t.project, t.key)),
    reset: (t) => (isPlat(t.project) ? api.platformThreadReset() : api.threadReset(t.project, t.key)),
    decline: (t) => (isPlat(t.project) ? api.platformDecline() : api.claudeDecline(t.project, t.key)),
    stop: (t) => (isPlat(t.project) ? api.platformStop() : api.claudeStop(t.project)),
    learning: (t, action) => (isPlat(t.project) ? api.platformLearning(action) : api.threadLearning(t.project, t.key, action)),
  };

  const next = nextMessages({
    read: (m) => io.read(m.t),
    free: (m) => !destroyed && canAnswer(m.model) && !m.t.busy && !projectRunning(m.t.project),
    send: (m) => runTurn(m.t, m.text, m.mode, {}, { ...m, auto: true }),
    changed: () => { if (!destroyed) updateControls(); },
  });

  // ---- transcripts
  function makeTranscript(p, key, label) {
    const general = key === generalKey(p);
    const t = {
      project: p,
      key,
      label: label || (isPlat(p) ? PLATFORM_LABEL : general ? GENERAL_LABEL : key),
      mode: "do",
      by: null, // the assistant that spoke last
      online: false, // the next message may look things up online
      once: null, // the model a press chose for the message it put in the box
      picked: null, // the model a press chose for the last turn: an answer to its question goes to the same
      typedFor: null, // the model that would have answered when the words in the box were begun; null: none are there
      msgs: h("div", { class: "rev-cl-msgs", attrs: { "aria-live": "polite" } }),
      hint: h("p", { class: "rev-cl-hint" }, isPlat(p) ? HINT_PLATFORM : hintProject()),
      running: false,
      status: null, // the running turn's line: {el, says, ...}
      ctrl: null,
      stopping: false,
      busy: false, // a reset, a decline or a learning answer is out
      stick: true,
      top: 0,
      draft: "",
      ask: null, // {fields, title, film}: the page Ask AI was pressed on, which goes with the first message
      proposal: false,
      learning: null, // the waiting PROPOSED LEARNING's text
      times: null, // what the last turns in each mode took, from the server
      loaded: false,
      loadSeq: 0,
      notice: null, // a refusal of this page's last request, shown under the stored turns until the next one
      readNote: null,
      opened: new Map(), // a stored turn's time -> the changes that stand open under it
      extras: [], // what each turn changed, kept across rereads: [{at: stored turns before it | null, node}]
    };
    t.msgs.appendChild(t.hint);
    t.msgs.addEventListener("scroll", () => {
      t.top = t.msgs.scrollTop;
      t.stick = t.msgs.scrollHeight - t.msgs.scrollTop - t.msgs.clientHeight < STICK_PX;
    });
    return t;
  }

  function getT(p, key, label) {
    const id = tid(p, key);
    if (!transcripts.has(id)) transcripts.set(id, makeTranscript(p, key, label));
    return transcripts.get(id);
  }

  const cur = () => (project ? transcripts.get(tid(project, openKey.get(project) || generalKey(project))) || null : null);
  /** The transcript whose turn is running in project `p` (one at a time per project), or null. */
  const runningT = (p) => (p ? [...transcripts.values()].find((t) => t.project === p && t.running) || null : null);
  const projectRunning = (p) => !!runningT(p);
  /** The turn has ended and the held message is about to go: nothing typed now goes before it. */
  const goingNext = (p) => { const m = next.of(p); return !!m && !m.why && !projectRunning(p); };

  function follow(t) {
    if (t.stick) t.msgs.scrollTop = t.msgs.scrollHeight;
  }

  function addToList(t, node) {
    if (t.hint.parentNode) t.hint.remove();
    t.msgs.appendChild(node);
    follow(t);
  }

  function focusBox() {
    if (box.disabled) return;
    box.focus();
    box.setSelectionRange(box.value.length, box.value.length);
  }

  /** After an answer came back: the bar went away under his button, so the box takes the focus, unless he moved on. */
  function focusBack() {
    const a = document.activeElement;
    if (!a || a === document.body || (root.contains(a) && a.tagName === "BUTTON")) focusBox();
  }

  // ---- what Claude is doing
  /** The line of `t`'s running turn. */
  function statusLine(t) {
    const words = h("span", { attrs: { role: "status" } });
    const time = h("span", { class: "rev-cl-status-time", title: "How long this turn has run", attrs: { "aria-hidden": "true" } });
    const go = button(act("open", "Go to It"), { kind: "small ghost", onClick: () => goTo(t) });
    const stopBtn = button(act("stop"), { kind: "small", onClick: () => stop(t) });
    const mark = spinner();
    mark.removeAttribute("role"); // the words beside it are the status
    mark.setAttribute("aria-hidden", "true");
    return { el: h("div", { class: "rev-cl-status" }, mark, h("div", { class: "rev-cl-status-words" }, words, " ", time), go, stopBtn), words, time, go, stopBtn, says: "Starting", who: ai(), since: Date.now() };
  }

  function worldTitle(p) {
    const all = shell.viewCtx ? shell.viewCtx().projects : null;
    const w = ((all && all.projects) || []).find((x) => x.name === p);
    return (w && w.title) || p;
  }

  /** A conversation in words; a world's general one is stored under the world's name. */
  const threadName = (t) => (t.key === GENERAL ? GENERAL_LABEL : labelOf(t));
  /** What a conversation is about, by the name the pages give it now: the server's label and those kept with a thread hold its code. */
  function labelOf(t) {
    if (t.project === project && known(t.key)) t.named = t.key.startsWith("take:") ? inWords(t.key) : titleOf(t.key);
    return t.named || t.label;
  }

  /** Where `t`'s turn runs, seen from the shown conversation; "" when it is this one. */
  function whereabouts(t) {
    if (t === cur()) return "";
    if (isPlat(t.project)) return PLATFORM_LABEL;
    if (t.project === project) return threadName(t);
    return t.key === GENERAL ? worldTitle(t.project) : `${worldTitle(t.project)}, ${labelOf(t)}`;
  }

  /** Open `t`'s conversation, in its world, with the panel on screen. */
  function goTo(t) {
    if (t.project !== project) {
      openKey.set(t.project, t.key);
      shell.viewCtx().navigate(isPlat(t.project) ? "#/platform" : stepHref(t.project));
    } else if (t !== cur()) {
      leave();
      show(t.key, t.label);
    }
    if (!shell.panelShown()) shell.setDock(true);
    focusBox();
  }

  /** A held message of another world that did not go: the open world's own is above the box. */
  const unsentElsewhere = () => next.all().find((m) => m.why && m.t.project !== project) || null;

  function paintAway(running) {
    const t = running.find((x) => x.project !== project) || null; // the open world's is said on its page
    const m = t ? null : next.all().find((x) => x.why);
    awayTurn = t;
    awayTo = t || (m ? m.t : null);
    away.hidden = !awayTo || shell.panelShown();
    if (away.hidden) return;
    const at = whereabouts(awayTo);
    const others = running.filter((x) => x.project !== project).length;
    const more = others > 1 ? ` (and ${others - 1} more)` : "";
    const text = t ? `${t.status.who}${at ? ` in ${at}` : ""}: ${t.stopping ? "Stopping" : t.status.says}${more}` : `Next message not sent${at ? ` in ${at}` : ""}`;
    relabel(awayGo, text);
    awayGo.title = t ? `${text}. Open its conversation` : `${WHY[m.why]} Open its conversation`;
    awayStop.hidden = !t;
    away.classList.toggle("running", !!t);
    awayStop.disabled = !!t && t.stopping;
  }

  function paintStatus() {
    const here = cur();
    const running = [...transcripts.values()].filter((t) => t.running).sort((a, b) => (b.project === project) - (a.project === project));
    running.forEach((t, i) => {
      const s = t.status;
      if (statusHost.children[i] !== s.el) statusHost.insertBefore(s.el, statusHost.children[i] || null);
      const where = whereabouts(t);
      const text = `${where ? `${where}: ` : ""}${t.stopping ? "Stopping" : s.says}`;
      if (s.words.textContent !== text) s.words.textContent = text;
      s.time.textContent = clock(Date.now() - s.since);
      s.go.hidden = t === here;
      s.el.classList.toggle("here", t.project === project); // the page says it too, where there is room for both
      s.stopBtn.disabled = t.stopping;
    });
    const unsent = unsentElsewhere();
    unsentLine.hidden = !unsent;
    const words = unsent ? `${whereabouts(unsent.t)}: the next message was not sent` : "";
    if (unsentWords.textContent !== words) unsentWords.textContent = words;
    statusHost.hidden = !running.length && !unsent;
    statusHost.classList.toggle("here", !unsent && running.every((t) => t.project === project));
    paintWork(running.find((t) => t.project === project));
    paintAway(running);
    if (running.length && !ticking) ticking = setInterval(paintStatus, 1000);
    if (!running.length && ticking) {
      clearInterval(ticking);
      ticking = 0;
    }
  }

  /** What the page itself says of Claude: the running turn, else its question, else what the last one did. */
  function paintWork(t) {
    if (!project) return showWork(null);
    if (t) {
      const b = building.get(project);
      const plain = askedFor(t.asked, t.askedMode);
      const what = t.askedMode === CHECK ? t.asked === FILM_CHECK_TEXT ? `checking the film${t.part || ""}` : "looking for contradictions in the world" : plain ? plain[1] : t.askedMode === OPINION ? "giving a second opinion" : "at work on what you asked";
      return showWork({ is: "going", key: t.key, what: `${t.status.who} is ${what}.`, doing: t.stopping ? "" : t.status.says, then: b && b.left ? `Then ${b.left}.` : "", time: clock(Date.now() - t.status.since), stopping: t.stopping, onStop: () => stop(t) });
    }
    const q = [...transcripts.values()].find((x) => x.project === project && x.question);
    if (q) {
      const drop = () => { closeQuestion(q); endBuild(project); paintStatus(); checkNext(project); };
      return showWork({ is: "asks", who: whoOf(q.picked !== null ? q.picked : q.by || modelFor(q, "do")), key: q.key, text: q.question.text, answers: q.question.answers, onClose: drop,
        onAnswer: (words) => {
          const how = asked(q, "do", chosenNow() !== null ? chosenNow() : q.picked);
          if (q.busy || !canAnswer(how.model)) return;
          q.question = null;
          if (building.has(project)) building.get(project).last = null; // the step that asked is still to be written
          runTurn(q, words, "do", {}, how);
        },
        onOwn: () => goTo(q) });
    }
    const e = ends.get(project);
    if (!e) return showWork(null);
    const acts = [e.href ? h("a", { class: "btn small", href: e.href }, e.go) : null, e.t && (e.read || !shell.panelShown()) ? button(e.read || "Read its answer", { small: true, onClick: () => { ends.delete(project); goTo(e.t); paintStatus(); } }) : null].filter(Boolean);
    return showWork({ is: "ended", words: e.words, bad: e.bad, acts, onClose: () => { ends.delete(project); paintStatus(); } });
  }

  function paintNext(t) {
    const m = next.of(t.project);
    nextBar.hidden = !m;
    if (!m) return;
    clear(nextHead).append("Next message", MODE_TAG[m.mode] ? h("span", { class: "rev-cl-mode" }, MODE_TAG[m.mode]) : "", h("span", { class: "rev-cl-mode" }, modelName(m.model)), m.online ? h("span", { class: "rev-cl-mode" }, "Looks things up online") : "", m.t === t ? "" : `in ${threadName(m.t)}`);
    nextText.textContent = m.text;
    const why = m.why ? WHY[m.why] : destination(m.model) !== destination("") && destination(m.model) ? `Sent to ${whoOf(m.model)}, at ${destination(m.model)}, when the turn ends.` : "Sent when the turn ends.";
    if (nextWhy.textContent !== why) nextWhy.textContent = why;
    nextSend.hidden = projectRunning(t.project);
    nextSend.disabled = m.t.busy || !canAnswer(m.model);
  }

  /** The step whose default answers `t`; the general conversation takes the step on screen. */
  function stepFor(t) {
    const v = shell.viewCtx ? shell.viewCtx() : null;
    return isPlat(t.project) ? null : stepOf(t.key, v && v.project === t.project && STEP_LABELS[v.step] && v.step !== "film" ? pageStep(v.step) : null);
  }

  function defaultsOf(p) {
    const v = shell.viewCtx ? shell.viewCtx() : null;
    return (v && v.project === p && v.data && v.data.models) || {};
  }

  /** The model that answers `t` in `mode`, as chosen now. */
  const modelFor = (t, mode) => answering({ choice: choiceOf(t), models: defaultsOf(t.project), step: stepFor(t) });

  /** What answers now is what the typed words are meant for: they were typed, or the way to ask was chosen, just now. */
  function typedNow(t) {
    t.typedFor = modelFor(t, t.mode);
  }

  /** Put words that were for `model` into the box of `t`. */
  function meant(t, model, put) {
    put();
    t.typedFor = model;
  }

  /** Who gets what is in the box of the open conversation `t`. */
  const boxGoesTo = (t) => (box.value.trim() ? goesTo(t.typedFor, modelFor(t, t.mode)) : modelFor(t, t.mode));

  /** What Send says when the page changed who answers the typed words, or "". */
  function switchedWords(t) {
    const step = choiceOf(t) === null ? stepFor(t) : null;
    return box.value.trim() ? switched(t.typedFor, modelFor(t, t.mode), step && STEP_LABELS[step]) : "";
  }

  /** What is chosen for `t`: {step, preset: the step's own model or "", pick: the director's or null, first: the step's default in words}. */
  function chosenFor(t) {
    const step = stepFor(t);
    const preset = (step && defaultsOf(t.project)[step]) || "";
    const pick = choiceOf(t);
    return { step, preset, pick: pick === "" && !preset ? null : pick, first: step && preset ? `${STEP_LABELS[step]}'s default: ${modelName(preset)}` : modelName("") };
  }

  /** The choice beside Send. -> [whose choice it was, the model] when that cannot answer now, or null */
  function paintModels(t, plat) {
    const { step, preset, pick, first } = chosenFor(t);
    const wanted = pick === null ? preset : pick;
    modelSel.say(`${pick === null ? first : modelName(pick)}${asItStands(wanted)}`);
    modelsLink.hidden = plat;
    if (!plat) modelsLink.href = modelsHref(t.project);
    return wanted && modelFor(t, t.mode) !== wanted ? [pick === null ? `${STEP_LABELS[step]}'s default` : "Your pick", wanted] : null;
  }

  function updateControls() {
    const t = cur();
    paintStatus();
    root.hidden = !t;
    if (!t) return void setDoer(null);
    paintNext(t);
    const plat = isPlat(t.project);
    const passed = paintModels(t, plat);
    if (t.project === project && setDoer(answering({ choice: pickOf(t.project), models: defaultsOf(t.project), step: stepFor(t) })) && shell.renamed) shell.renamed();
    const model = boxGoesTo(t);
    const changedTo = switchedWords(t);
    switchLine.hidden = !changedTo;
    if (switchLine.textContent !== changedTo) switchLine.textContent = changedTo;
    const who = whoOf(model);
    const found = canAnswer(model);
    const none = nobody();
    const missingNow = whyNot(model) || "";
    missing.hidden = doerHere();
    const lacks = doerHere() ? "" : `${whyNot("")} ${none ? "Nobody can answer here until an assistant is set up." : "What is set up here can still answer Ask and Check."}`;
    if (missing.dataset.said !== lacks) {
      missing.dataset.said = lacks;
      add(clear(missing), lacks, " ", h("a", { href: "#/health" }, "Set one up"));
    }
    const general = t.key === generalKey(t.project);
    const busyHere = projectRunning(t.project);
    // the project's own conversation is named by the project's title; its id stays in the title attribute
    const v = shell.viewCtx ? shell.viewCtx() : null;
    const title = general && !plat && v && v.project === t.project && v.data && v.data.title ? v.data.title : null;
    threadLabel.textContent = title || labelOf(t);
    threadLabel.title = title ? `project ${t.project}` : general ? t.label : `${labelOf(t)} (${t.key})`;
    threadsBtn.hidden = plat;
    // a change Claude proposed in another conversation waits there for an answer
    const waits = plat || !shell.threads ? 0 : shell.threads().filter((x) => x.proposal && x.key !== t.key).length;
    relabel(threadsBtn, sign("chat", waits ? `Other Conversations (${waits} ${waits === 1 ? "waits" : "wait"} for you)` : "Other Conversations"));
    moreSummary.classList.toggle("waits", waits > 0);
    noteBtn.hidden = plat;
    routinesBtn.hidden = plat;
    const going = goingNext(t.project);
    routinesBtn.disabled = !doerHere() || busyHere || going;
    followLabel.hidden = plat;
    box.disabled = none;
    box.title = none ? lacks : "";
    const open = general && !plat && focus && focus.thread && known(focus.thread) ? titleOf(focus.thread) : "";
    const with_ = !plat && focus && focus.with ? focus.with : ""; // what goes with the message besides: what they look at in the 3D scene
    about.hidden = !open && !with_;
    if (about.dataset.said !== `${open}|${with_}`) {
      about.dataset.said = `${open}|${with_}`;
      add(clear(about), open ? ["About: ", h("b", {}, open), with_ ? ". " : ""] : null, with_ ? ["You look at: ", h("b", {}, with_)] : null);
    }
    const loaded = t.ask ? loadedWords(t) : "";
    loadedLine.hidden = !loaded;
    if (loadedLine.dataset.said !== loaded) {
      loadedLine.dataset.said = loaded;
      add(clear(loadedLine), loaded, " ", button(act("open", "Read It"), { kind: "small ghost", onClick: () => readLoaded(cur()) }));
    }
    box.placeholder = `${plat ? "Ask the platform specialist" : open ? "Say what to change, or ask" : general ? `Ask ${who} about this world` : `Ask ${who} about ${labelOf(t)}`}  ( / to write here)`;
    const r = runningT(t.project);
    const full = going || (!!r && !!next.of(t.project));
    relabel(sendBtn, act("send", r || going ? "Send Next" : "Send"));
    sendBtn.disabled = !found || full || !!(r && r.stopping);
    sendBtn.title = !found ? missingNow : full ? "One next message is held already: edit it, or remove it." : r ? "Held until the running turn ends, then sent" : "";
    const looks = assistantOf(model).looks_up || "";
    onlineBtn.setAttribute("aria-pressed", String(t.online));
    onlineBtn.disabled = !looks && !t.online;
    onlineBtn.title = looks ? `For this message: ${looks} searches the web with a few short questions, never your notes or script. It takes a minute or two more.` : "This takes Claude Code or Google's tool on this PC.";
    onlineSays.textContent = t.online ? "This message only" : "";
    newBtn.disabled = none || busyHere || t.busy;
    newBtn.title = none ? lacks : t.running ? `${t.status.who} is answering in this conversation.` : busyHere ? BUSY_OTHER : "The next message starts a fresh session. Earlier turns stay in the world's file.";
    quick.hidden = !general || plat || !t.hint.parentNode; // only in a conversation that has not begun
    for (const b of quickBtns) {
      b.disabled = none;
      b.title = none ? lacks : "";
    }
    for (const b of modeBtns) b.setAttribute("aria-pressed", b.dataset.mode === t.mode ? "true" : "false");
    const m = MODES.find(([id]) => id === t.mode);
    setWords.textContent = t.mode === "do" ? "Makes the changes you ask for" : t.mode === "revise" ? "Suggests changes" : "Only answers";
    const took = (mode) => (t.times && t.times[mode] ? ` Time: ${t.times[mode]}.` : "");
    const by = assistantOf(model).id;
    const instead = passed && !changedTo ? `${passed[0]} is ${modelName(passed[1])}, which is not set up on this PC: ${who} answers this. ` : "";
    modeLine.textContent = !m ? "" : `${instead}${m[2]}${took(by === CLAUDE ? t.mode : `${t.mode}-${by}`)} ${costWords(model)}`;
    for (const b of t.msgs.querySelectorAll("button.rev-cl-opinion-ask")) {
      const other = b.dataset.who;
      b.hidden = !canAnswer(other);
      b.disabled = busyHere || t.busy;
      b.title = busyHere ? BUSY_OTHER : `A second opinion from ${whoOf(other)}, under this reply. It changes nothing.${took(`${OPINION}-${other}`)} ${costWords(other)}`;
    }
    proposalBar.hidden = !(t.proposal && !t.running);
    applyBtn.disabled = declineBtn.disabled = !doerHere() || busyHere || t.busy;
    declineBtn.title = !doerHere() ? lacks : busyHere ? BUSY_OTHER : "";
    applyBtn.title = declineBtn.title || took("apply").trim();
    learnBar.hidden = !(t.learning && !t.running);
    learnText.textContent = t.learning || "";
    learnHead.textContent = `${whoOf(t.by || "")} proposes a learning`;
    for (const b of learnBtns) {
      b.hidden = plat && b.dataset.action === "keep"; // the platform thread has no project to keep it in
      b.disabled = t.busy || t.running;
    }
    follow(t); // a line or a bar that came or went resized the list: a reader at its foot stays there
  }

  function setMode(id) {
    const t = cur();
    if (!t || !MODES.some(([m]) => m === id)) return;
    t.mode = id;
    typedNow(t);
    updateControls();
  }

  /** Keep what is typed in the box with the thread being left. */
  function leave() {
    const t = cur();
    if (t) t.draft = box.value;
  }

  /** Show one thread of the open project and read its turns from the server. */
  function show(key, label) {
    if (!project) return;
    openKey.set(project, key);
    const t = getT(project, key, label);
    if (label && !t.loaded) t.label = label;
    clear(slot).appendChild(t.msgs);
    t.msgs.scrollTop = t.stick ? t.msgs.scrollHeight : t.top; // a detached list forgets its place
    box.value = t.draft;
    updateControls();
    load(t);
  }

  // ---- reading a thread
  /** Draw the stored turns, keeping the reader's place (or the foot, when they were at the foot). */
  function paintStored(t, data) {
    const keep = t.msgs.scrollTop;
    t.unnamed = named() ? null : data; // drawn again when the names are there (retitle)
    // a redraw of turns already read is not news: the live region stays quiet while it is rebuilt
    t.msgs.setAttribute("aria-live", "off");
    requestAnimationFrame(() => t.msgs.setAttribute("aria-live", "polite"));
    clear(t.msgs);
    t.readNote = null;
    const earlier = Number(data.earlier) || 0;
    if (earlier > 0) {
      t.msgs.appendChild(lineNode("quiet", `${plural(earlier, "earlier turn", "earlier turns")} before the last New conversation stay in the world's file.`));
    }
    const turns = Array.isArray(data.turns) ? data.turns.filter((x) => x && typeof x === "object") : [];
    // a live turn's own copy (not yet placed) belongs to the claude turn the read ends with: place it before drawing,
    // so a stored copy of the same turn replaces it instead of both showing
    const last = turns[turns.length - 1];
    if (last && last.role !== "director") for (const x of t.extras) if (x.at === null) x.at = turns.length;
    if (!turns.length && !t.extras.length) t.msgs.appendChild(t.hint);
    const extrasAt = (n) => { for (const x of t.extras) if (x.at === n) t.msgs.appendChild(x.node); };
    // a claude turn that stored what its done event carried is drawn from that: its change cards, what changed, its
    // READY buttons; this page's own copy of that turn is then dropped
    const stored = new Set();
    let src = null;
    let anyReady = false;
    turns.forEach((turn, i) => {
      if (turn.role === "director") {
        t.msgs.appendChild(directorNode(typeof turn.text === "string" ? turn.text : "", turn.mode));
      } else if (isWriter(turn.role)) {
        t.msgs.appendChild(withOpinions(t, turn, storedReplyNode(turn)));
        if (!isPlat(t.project) && (Array.isArray(turn.changes) || Array.isArray(turn.said_only) || turn.scene3d)) {
          stored.add(i + 1);
          const box = h("div", { class: "rev-cl-changes" });
          if (!t.opened.has(turn.at)) t.opened.set(turn.at, new Set());
          drawChanges(t, box, turn.changes, { saidOnly: turn.said_only, saidLoose: turn.said_loose, open: t.opened.get(turn.at), scene3d: turn.scene3d });
          if (!src && Array.isArray(turn.flags) && turn.flags.length) src = flagSource(t);
          doneSummary(t, turn, box, src);
          if (box.firstChild) t.msgs.appendChild(box);
        }
        const card = Array.isArray(turn.actions) ? actionsCard(t, turn.actions, turns.slice(i + 1).filter((x) => x.role === "director").map((x) => String(x.text || ""))) : null;
        if (card) t.msgs.appendChild(card);
        if (turn.edits && Array.isArray(turn.edits.rows) && turn.edits.rows.length) t.msgs.appendChild(editsRow(t.project, turn.edits));
        if (Array.isArray(turn.ready)) {
          anyReady = true;
          readyRow(t, turn.ready);
        }
      }
      if (!stored.has(i + 1)) extrasAt(i + 1);
    });
    if (stored.size) t.extras = t.extras.filter((x) => !stored.has(x.at));
    for (const x of t.extras) if (x.at === null || x.at > turns.length) t.msgs.appendChild(x.node);
    // older thread files: the last finished claude turn's READY lines come on the thread itself
    if (!anyReady) readyRow(t, data.ready);
    if (t.notice) t.msgs.appendChild(lineNode("red", t.notice));
    t.msgs.scrollTop = t.stick ? t.msgs.scrollHeight : keep;
  }

  /** A finished reply's foot: the second opinions on it, and the press that asks the other one. */
  function withOpinions(t, turn, el) {
    const had = (Array.isArray(turn.opinions) ? turn.opinions : []).filter((o) => o && typeof o === "object");
    for (const o of had) el.appendChild(storedReplyNode(o, true));
    if (turn.ended !== "done" || !turn.at || typeof turn.text !== "string" || !turn.text.trim()) return el;
    const other = otherThan(turn.role);
    if (!other) return el;
    const ask = button(byAi(act("ask", `${had.length ? "Another" : "Second"} Opinion from ${whoOf(other)}`), { reads: true, not: turn.role }), { kind: "small ghost", onClick: () => secondOpinion(t, turn, el) });
    ask.classList.add("rev-cl-opinion-ask");
    ask.dataset.who = other;
    el.appendChild(h("div", { class: "rev-cl-opinion-foot" }, ask));
    return el;
  }

  /** One press: the other model's opinion on a reply, written under it. What waits for an answer goes on waiting. */
  function secondOpinion(t, turn, el) {
    const other = chosenNow() !== null ? chosenNow() || thisPc().answers : otherThan(turn.role);
    if (!other || t.busy || projectRunning(t.project) || goingNext(t.project) || !canAnswer(other)) return;
    // the model chosen for this conversation, when it is the other one's
    const mine = modelFor(t, "do");
    const how = { ...asked(t, OPINION), model: chosenNow() === null && assistantOf(mine).id === assistantOf(other).id ? mine : other, of: turn.at, under: el };
    runTurn(t, "", OPINION, {}, how);
  }

  /** READY lines of a turn: each a button that opens that item's run panel at its Prepare step. */
  function readyRow(t, list) {
    const ready = Array.isArray(list) ? list.filter((r) => r && typeof r === "object") : [];
    if (!ready.length || isPlat(t.project) || !shell.viewCtx) return;
    const vctx = shell.viewCtx();
    const btns = ready.map((r) => readyButton(vctx, r)).filter(Boolean);
    if (btns.length) {
      t.msgs.appendChild(h("div", { class: "rev-cl-ready", attrs: { role: "group", "aria-label": `What ${ai()} handed you to start` } },
        h("div", { class: "row wrap" }, btns),
        h("div", { class: "small muted" }, "Each opens its check first. Nothing starts until you confirm there.")));
    }
  }

  /** Read the thread from the server and draw it. Resolves with the answer, or null (failed, or a turn began). */
  async function load(t) {
    if (t.running) return null;
    const seq = ++t.loadSeq;
    let data;
    try {
      data = await io.read(t);
    } catch (e) {
      if (seq !== t.loadSeq || t.running || destroyed) return null;
      const text = `This conversation could not be read: ${errorText(e)}`;
      if (!t.msgs.querySelector(".rev-cl-msg")) {
        clear(t.msgs).appendChild(lineNode("red", text));
      } else if (!t.readNote) {
        // what is shown is this page's copy; it stays
        t.readNote = t.msgs.appendChild(lineNode("quiet", text));
        follow(t);
      }
      return null;
    }
    if (seq !== t.loadSeq || t.running || destroyed) return null;
    if (data && typeof data.label === "string" && data.label) t.label = data.label;
    t.proposal = !!(data && data.proposal);
    t.by = ((data && Array.isArray(data.turns) ? data.turns : []).filter((x) => x && isWriter(x.role)).pop() || {}).role || null; // who spoke last
    t.question = data && data.question && typeof data.question.text === "string" && data.question.text !== store("get", closedKey(t)) ? data.question : null;
    t.learning = data && data.learning && typeof data.learning.text === "string" && data.learning.text ? data.learning.text : null;
    t.times = data && data.times;
    t.loaded = true;
    const atEnd = t.stick; // read before the redraw and the bars change the list's height
    paintStored(t, data || {});
    updateControls();
    if (atEnd) {
      // a bar shown or hidden above the box resizes the list: land on its foot again
      t.stick = true;
      t.msgs.scrollTop = t.msgs.scrollHeight;
    }
    const b = building.get(t.project);
    if (b && b.again && t.key === generalKey(t.project)) { // the page was loaded again meanwhile
      b.again = false;
      goOn(t.project);
    }
    return data;
  }

  /** After a turn: read it back. The server writes the claude turn as the run ends, so a read that comes first retries once. */
  async function reread(t) {
    const place = (data) => {
      const n = data && Array.isArray(data.turns) ? data.turns.length : null;
      if (n === null) return;
      for (const x of t.extras) if (x.at === null) x.at = n;
    };
    const data = await load(t);
    const turns = data && Array.isArray(data.turns) ? data.turns : [];
    if (turns.length && turns[turns.length - 1].role === "director") {
      setTimeout(async () => {
        if (destroyed || t.running) return;
        const again = await load(t);
        place(again);
        if (again) paintStored(t, again);
      }, REREAD_MS);
    } else {
      place(data);
    }
  }

  function threadsChanged() {
    if (!destroyed) updateControls();
  }

  // ---- what Ask AI read
  function loadedWords({ ask, mode }) {
    const n = ask.fields.length;
    const open = ask.fields.filter((x) => x.changed).length;
    return `Loaded: ${n} ${n === 1 ? "field" : "fields"} of ${ask.title}${open ? ` (${open} not saved yet)` : ""} and the film as it stands now.${mode === "review" ? " Check does not take it along: choose Ask, Revise or Do." : ""}`;
  }

  /** Exactly what goes with the first message: the fields as they stood, and the film as the desk puts it together. */
  function readLoaded(t) {
    if (!t || !t.ask) return;
    const { fields, title, film } = t.ask;
    const text = h("pre", { class: "rev-cl-loaded" }, "Reading...");
    modal({ title: "What is loaded", wide: true, body: [h("h3", {}, `The fields of ${title}`),
      h("ul", {}, fields.map((x) => h("li", {}, h("b", {}, `${x.label}: `), x.value || "(empty)", x.changed ? ` (not saved yet; saved: ${x.saved || "(empty)"})` : ""))),
      h("h3", {}, "The film as it stands"), text] });
    api.snapshot(t.project, film, t.key).then((x) => { text.textContent = x.text; }, (e) => { text.textContent = errorText(e); });
  }

  // ---- one turn
  async function send(textOverride, who = null) {
    const t = cur();
    const typed = textOverride === undefined;
    if (!t || t.busy) return;
    const how = asked(t, t.mode, typed ? t.once : who);
    if (typed) Object.assign(how, { model: boxGoesTo(t), online: t.online });
    if (!canAnswer(how.model)) return;
    const message = (typed ? box.value : textOverride).trim();
    if (!message) return;
    const ask = t.mode === "review" ? null : t.ask;
    if (ask) Object.assign(how, { ask, focus: { ...how.focus, film: ask.film, snapshot: true, fields: ask.fields } });
    const r = runningT(t.project);
    if (goingNext(t.project)) return; // it stays in the box: the held one goes first
    // while a turn runs, what he typed is held; a full hold or a turn on its way out leaves it in the box
    if (r && (!typed || r.stopping || !holdNext(t, message, true, how))) return;
    if (typed) box.value = "";
    t.draft = "";
    if (ask) t.ask = null;
    if (typed) {
      t.typedFor = t.once = null;
      t.online = false;
    }
    if (!r) await runTurn(t, message, t.mode, {}, { typed, ...how });
  }

  /** Hold what he typed or pressed behind the running turn; false when a message is held already. */
  const holdNext = (t, text, typed, how) => next.hold(t.project, { t, text, typed, overOffer: !t.running && !!(t.proposal || t.learning), ...how });

  /** Whether exactly this message runs in project `p` now, or is held to go next. */
  const withClaude = (p, text, who = null) => [runningT(p), next.of(p)].some((x) => x && (x.asked || x.text) === text && (who === null || (x.askedModel || x.model) === who));

  /** How a message of `t` is asked in `mode`, as chosen now: the mode, the model (`who`: the one chosen for this press alone) and the
   *  page they look at. */
  const asked = (t, mode = t.mode, who = null) => ({ mode, online: false, model: who !== null && !whyNot(who) ? who : answering({ choice: pickOf(t.project), models: defaultsOf(t.project), step: stepFor(t) }), picked: who,
    choice: pickOf(t.project), once: t.once, focus: t.project === project && !isPlat(t.project) ? focus : null });

  /** Send the held message now: his press, whatever it was waiting for. */
  function sendHeld() {
    const m = next.of(project);
    if (!m || m.t.busy || projectRunning(project) || !canAnswer(m.model)) return;
    next.take(project);
    focusBox(); // the bar goes away under the button
    runTurn(m.t, m.text, m.mode, {}, m);
  }

  /** The held message back into the box of its own conversation. */
  function editHeld() {
    const m = next.take(project);
    if (!m) return;
    if (m.t !== cur()) {
      leave();
      show(m.t.key, m.t.label);
    }
    m.t.mode = m.mode;
    setPick(m.t.project, m.choice);
    m.t.once = m.once;
    m.t.online = m.online;
    if (m.ask) m.t.ask = m.ask;
    meant(m.t, m.model, () => putText(m.text));
    updateControls();
  }

  /**
   * A typed message whose turn never started goes back into its box with its mode. When he is writing something else
   * there, that is left as it is and the message is held, for his press.
   */
  function giveBack(t, text, mode, { model, picked = null, choice, once = null, online = false, focus: page, ask = null }) {
    const here = t === cur();
    const old = here ? box.value : t.draft;
    if (old.trim()) {
      if (next.hold(t.project, { t, text, typed: true, mode, model, picked, choice, once, online, focus: page, ask }, "refused")) return;
      if (ask) t.ask = ask;
      const at = [box.selectionStart, box.selectionEnd];
      if (here) {
        meant(t, model, () => { box.value = `${old}\n${text}`; }); // another is held already: after his words, the cursor where it was
        box.setSelectionRange(...at);
      } else t.draft = `${old}\n${text}`;
      return;
    }
    if (ask) t.ask = ask;
    if (here) box.value = text;
    else t.draft = text;
    t.mode = mode;
    setPick(t.project, choice);
    t.once = once;
    t.online = online;
    t.typedFor = model;
    updateControls();
  }

  /** What a turn changed, at the head of `host`, in place of what stood there of it (changesBlock says `how`). */
  function drawChanges(t, host, changes, how) {
    const block = changesBlock({ ...(shell.viewCtx ? shell.viewCtx() : {}), project: t.project }, changes, { ...how, onUndone: () => load(t) });
    const scene = how.scene3d ? sceneBlock(t.project, how.scene3d, { open: how.open, onUndone: () => load(t) }) : null;
    host.replaceChildren(...(block ? [block] : []), ...(scene ? [scene] : []), ...[...host.children].filter((x) => !x.classList.contains("rev-cl-changed")));
  }

  /** The flags a turn filed, each with Address, Make it a task and Ignore. */
  async function flagRows(t, ids, host, src) {
    let flags = [];
    let states = [];
    try {
      const [aff, model] = await (src || flagSource(t));
      flags = Array.isArray(aff && aff.flags) ? aff.flags : [];
      states = (model && model.vocab && model.vocab.flag_states) || [];
    } catch (e) {
      host.appendChild(lineNode("quiet", `The flags could not be read: ${errorText(e)}`));
      return;
    }
    for (const id of ids) {
      const f = flags.find((x) => x.id === id);
      if (!f) {
        host.appendChild(h("div", { class: "small faint" }, "A reminder that is no longer open"));
        continue;
      }
      if (f.state !== "open" && f.state !== "task") {
        host.appendChild(h("div", { class: "small faint" }, `On ${told(itemLabel(f.item || "project"))}: ${told(f.text || "")} (${f.state})`));
        continue;
      }
      const item = f.item || "project";
      const label = itemLabel(item);
      const out = h("span", { class: "small muted" });
      const set = async (state, note) => {
        const body = { op: "flag.set", id: f.id, state };
        if (note) body.note = note;
        try {
          const res = await api.set(t.project, body);
          out.textContent = res && Array.isArray(res.lines) && res.lines.length ? res.lines[res.lines.length - 1] : state;
          for (const b of row.querySelectorAll("button")) b.disabled = true;
          changedOutside();
        } catch (e) {
          out.textContent = errorText(e);
        }
      };
      const row = h("div", { class: "rev-cl-flag" },
        h("div", { class: "small" }, `On ${told(label)}: ${told(f.text || "")}`),
        f.cause ? h("div", { class: "small faint" }, f.cause) : null,
        h("div", { class: "row wrap" },
          button(act("accept", "Address"), { kind: "small", onClick: () => discuss(item, label, { mode: "revise", text: f.text || "" }) }),
          states.includes("task") && f.state !== "task" ? button(act("accept", "Make It a Task"), { kind: "small", onClick: () => set("task") }) : null,
          states.includes("ignored")
            ? button(act("dismiss", "Ignore"), {
                kind: "small ghost",
                onClick: async () => {
                  const note = await promptNote("Ignore this reminder");
                  if (note !== null) set("ignored", note);
                },
              })
            : null,
          out));
      host.appendChild(row);
    }
  }

  const flagSource = (t) => Promise.all([api.affected(t.project), api.model(t.project)]);

  /** What a turn did beside its change cards: the flags filed, how many entries are newly out of date; and that one that was to make
      changes made none, whatever its words say (`mode` and `tools` as the thread keeps them). */
  function doneSummary(t, ev, host, src) {
    const changes = Array.isArray(ev.changes) ? ev.changes.filter((c) => c && typeof c === "object") : [];
    const flags = Array.isArray(ev.flags) ? ev.flags.filter((x) => typeof x === "string") : [];
    const affected = typeof ev.affected === "number" ? ev.affected : null;
    if (!changes.length && !flags.length && !affected) {
      if (ev.mode === "do" && ev.changed === false && !ev.scene3d && !(ev.tools || []).some((x) => x === "Edit" || x === "Write")) host.appendChild(lineNode("quiet", "Nothing was changed."));
      if (ev.affected === null && ev.changed) host.appendChild(lineNode("quiet", "What is out of date could not be measured after this turn."));
      return;
    }
    const sum = h("div", { class: "rev-cl-summary", attrs: { role: "status" } });
    if (!changes.length && ev.changed) {
      sum.appendChild(h("div", { class: "small" }, "The model changed."));
    }
    if (affected) {
      sum.appendChild(h("div", { class: "small" }, `${plural(affected, "entry is", "entries are")} newly out of date. `,
        h("a", { href: `#/p/${encodeURIComponent(t.project)}/out-of-date` }, "See what")));
    } else if (affected === null && ev.changed) {
      sum.appendChild(h("div", { class: "small faint" }, "What is out of date could not be measured."));
    }
    if (flags.length) {
      const fhost = h("div", { class: "rev-cl-flags" }, h("div", { class: "small" }, `${plural(flags.length, "reminder", "reminders")} written for you`));
      sum.appendChild(fhost);
      flagRows(t, flags, fhost, src);
    }
    if (sum.firstChild) host.appendChild(sum);
  }

  /**
   * One turn. `extra`: for mode "ramify" (the review after a save), {changes: ids} or {note} (the server writes the director line; `message` is only
   * what this page shows until the reread). `how`: {model, focus, typed, auto} as they were when it was asked; typed: he wrote
   * the message in the box; auto: the desk sends it by itself, so nothing he reads or writes may move; of, under: for a
   * second opinion, the reply it is about and that reply's node.
   */
  async function runTurn(t, message, mode, extra = {}, how = asked(t, mode)) {
    const who = whoOf(how.model);
    const opinion = mode === OPINION;
    t.notice = null;
    t.loadSeq++; // a read still out would draw over this turn: drop it
    if (!opinion && mode !== CHECK) t.proposal = false; // any director turn closes a waiting proposal
    if (mode !== "ramify" && mode !== "polish" && !opinion) t.learning = null; // a later turn replaces a waiting learning
    if (t.readNote) {
      t.readNote.remove();
      t.readNote = null;
    }
    if (!how.auto && !opinion) t.stick = true;
    if (!opinion) addToList(t, directorNode(message, mode));

    const steps = stepsFold();
    let whoEl = whoNode(how.model, how.model, opinion);
    const msgEl = h("div", { class: `rev-cl-msg claude${opinion ? " opinion" : ""}` }, whoEl);
    if (opinion) {
      how.under.insertBefore(msgEl, how.under.lastElementChild); // above the foot with the press
      follow(t);
    } else addToList(t, msgEl);
    const add = (node) => {
      msgEl.appendChild(node);
      follow(t);
    };
    const doing = (says) => {
      if (typeof says !== "string" || !says || t.status.says === says) return;
      t.status.says = says;
      paintStatus();
    };
    let begun = false; // the server took the message
    let refused = false;
    const line = (cls, text) => add(lineNode(cls, text));
    let run = null; // the current text run: {text, el}
    // what the turn changed: kept after the stored turns once the turn is read back
    const changesBox = h("div", { class: "rev-cl-changes" });
    const extraRec = { at: null, node: changesBox };
    t.extras.push(extraRec);
    const made = new Map(); // item -> its change so far
    const opened = new Set(); // the changes that stand open
    const used = []; // the tools it took, by name
    const navMark = shell.navMark ? shell.navMark() : 0;
    let followed = !!t.stay;
    t.stay = false;
    let doneEv = null;

    const body = opinion
      ? { ...(isPlat(t.project) ? { thread: PLATFORM_KEY } : { project: t.project, thread: t.key }), mode, of: how.of }
      : isPlat(t.project)
      ? { thread: PLATFORM_KEY, mode, message }
      : mode === "ramify" || mode === "polish"
        ? { project: t.project, thread: t.key, mode, ...extra }
        : { project: t.project, thread: t.key, mode, message };
    if (how.model) body.model = how.model;
    if (how.focus) body.focus = how.focus;
    if (how.film) body.film = how.film;
    if (how.scenes) body.scenes = how.scenes;
    if (how.online) body.online = true;

    t.running = true;
    t.asked = message;
    t.askedMode = mode;
    t.askedModel = how.model;
    t.picked = how.picked === undefined ? null : how.picked;
    t.question = null;
    ends.delete(t.project);
    t.status = statusLine(t);
    t.status.who = who;
    t.stopping = false;
    t.ctrl = new AbortController();
    updateControls();
    if (shell.turnBegan && t.project === project) shell.turnBegan(); // a page may wait for what is being written

    const onEvent = (ev) => {
      begun = true;
      switch (ev.type) {
        case "session":
          doing("Thinking"); // the server keeps the session itself
          if (typeof ev.model === "string" && ev.model) {
            const named = whoNode(assistantOf(how.model).id, ev.model, opinion);
            whoEl.replaceWith(named);
            whoEl = named;
          }
          break;
        case "doing":
          doing(ev.says);
          break;
        case "text":
          if (typeof ev.delta !== "string" || !ev.delta) break;
          doing("Writing the answer");
          if (!run) {
            run = { text: "", el: h("div", { class: "rev-cl-run" }), state: { blocks: [], words: told } };
            add(run.el);
          }
          run.text += ev.delta;
          renderRich(run.el, mode === "ramify" ? withoutActions(run.text) : mode === "polish" ? withoutEdits(run.text) : withoutMark(run.text), run.state);
          follow(t);
          break;
        case "tool":
        case "denied":
          // tool activity folds into the turn's one disclosure (a tool line is sent when it starts, so not "ran")
          run = null;
          if (ev.type === "tool") used.push(ev.name);
          doing(ev.says);
          if (!steps.el.parentNode) add(steps.el);
          steps.add(ev.type, ev.summary || ev.name || "");
          follow(t); // the fold shows itself with its first step
          break;
        case "change": {
          if (!ev.item) break;
          for (const k of Array.isArray(ev.replaces) ? ev.replaces : []) made.delete(k);
          made.set(ev.item, ev);
          if (!changesBox.parentNode) addToList(t, changesBox);
          drawChanges(t, changesBox, [...made.values()], { live: true, open: opened });
          follow(t);
          // the screen behind follows: the item's view is refreshed, and the first change opens its item
          if (shell.changed) shell.changed();
          if (!followed && followBox.checked && t.project === project && ev.link && shell.follow) {
            followed = true;
            shell.follow(ev.link, navMark);
          }
          break;
        }
        case "error":
          run = null;
          if (t.stopping) {
            line("quiet", "stopped");
            break;
          }
          t.notice = typeof ev.message === "string" && ev.message ? ev.message : `${who} could not answer.`;
          steps.fail();
          line("red", t.notice);
          break;
        case "done":
          run = null;
          doneEv = ev;
          if (ev.looked_up) add(lookedUp(ev.looked_up));
          if (ev.ok === false) {
            steps.fail();
            line("red", errorWords(ev));
          }
          break;
        default:
          break;
      }
    };

    try {
      await api.claude(body, { onEvent, signal: t.ctrl.signal });
    } catch (e) {
      run = null;
      if (e && e.name === "AbortError") line("quiet", "stopped");
      else {
        steps.fail();
        t.notice = errorText(e);
        line("red", t.notice);
        refused = !begun && !!how.typed;
      }
    } finally {
      const halted = t.stopping ? "stopped" : !doneEv || doneEv.ok === false ? "error" : null;
      const b = building.get(t.project);
      const early = halted === "error" && !begun && !!b && !!how.focus && !!how.focus.build && (b.tries = (b.tries || 0) + 1) < 6; // the turn a reload cut off still ends
      if (begun && b) b.tries = 0;
      t.running = false;
      t.ctrl = null;
      t.status.el.remove();
      t.status = null;
      if (doneEv && !isPlat(t.project)) {
        if (Array.isArray(doneEv.changes) || Array.isArray(doneEv.said_only) || doneEv.scene3d) drawChanges(t, changesBox, doneEv.changes, { saidOnly: doneEv.said_only, saidLoose: doneEv.said_loose, open: opened, scene3d: doneEv.scene3d });
        doneSummary(t, { ...doneEv, mode, tools: used }, changesBox);
        if (changesBox.firstChild && !changesBox.parentNode) addToList(t, changesBox);
      }
      if (!changesBox.firstChild) t.extras = t.extras.filter((x) => x !== extraRec);
      follow(t);
      const q = doneEv && doneEv.question && typeof doneEv.question.text === "string" ? doneEv.question : null;
      t.question = halted || opinion ? null : q;
      if (t.question) store("remove", closedKey(t)); // asked anew, it may be the same words
      if (!opinion && !isPlat(t.project)) {
        const did = doneEv ? [doneWords(doneEv.changes), doneEv.scene3d ? "changed the 3D scene" : ""].filter(Boolean).join(" and ") : "";
        ends.set(t.project, { t, bad: halted === "error", words: halted === "error" ? t.notice || errorWords(doneEv || {}) : `${who} ${halted ? "was stopped" : "is done"}.${did ? ` It ${did}${halted ? " before that" : ""}.` : ""}` });
      }
      if (t.question) notice(`${who} asks`, told(t.question.text), location.hash);
      else if (!opinion && !halted && !building.has(t.project)) notice(`${who} is done`, String((ends.get(t.project) || {}).words || "").replace(`${who} is done. `, ""), location.hash);
      else if (halted === "error") notice(`${who} could not finish`, t.notice || errorWords(doneEv || {}), location.hash);
      let drawn = null;
      if (!destroyed) {
        if (halted) next.halt(t.project, halted);
        if (halted && !early) endBuild(t.project);
        if (early) {
          b.last = null;
          goOn(t.project);
        }
        if (refused) giveBack(t, message, mode, how);
        updateControls();
        drawn = reread(t);
      }
      try {
        Promise.resolve(shell.onTurnDone()).catch(() => {});
      } catch {
        // the shell is gone; nothing to tell
      }
      if (mode === "polish") {
        const rows = !halted && doneEv.edits && Array.isArray(doneEv.edits.rows) ? doneEv.edits.rows : null;
        if (rows) setTips(t.project, extra.job, rows);
        else dropTips(t.project, extra.job);
        if (t.notice) toast(t.notice, "error"); // the conversation may not be on screen
      }
      const actions = doneEv && mode === "ramify" && Array.isArray(doneEv.actions) ? doneEv.actions : [];
      if (halted) carrying.delete(t.project);
      else if (actions.length && store("get", CARRY_KEY) === "1") carrying.set(t.project, { text: carryText(actions, true), who: t.picked });
      if (!halted && mode === "ramify" && ends.has(t.project)) Object.assign(ends.get(t.project), actions.length
        ? { words: `${who} suggests ${plural(actions.length, "thing", "things")} to do about your change.`, read: "See Them" } : { words: "Your change touches nothing else." });
      if (!halted && !building.has(t.project) && store("get", AUTO_CHECK) !== "0") for (const x of (doneEv && doneEv.recheck) || []) recheck(t.project, x);
      if (halted) for (const [k, x] of [...rechecks]) if (x.p === t.project && (x.pressed || x.film === how.film)) rechecks.delete(k); // stopped or refused: the rest of a check is not begun
      if (!destroyed) paintStatus();
      if (drawn) drawn.then(() => onward(t.project, halted));
    }
  }

  /** Start the next text a film being built still lacks; a held message goes first. It ends when nothing is left, or when
   *  the step just asked for is still the next one: Claude did not write it. */
  async function buildOn(p) {
    const b = building.get(p);
    if (!b || destroyed || projectRunning(p) || next.of(p) || [...transcripts.values()].some((x) => x.project === p && x.question)) return;
    let d = null;
    try {
      d = await api.genesis(p, b.film, b.to);
    } catch (e) {
      toast(errorText(e), "error");
    }
    if (building.get(p) !== b || destroyed || projectRunning(p)) return;
    const t = getT(p, GENERAL);
    const how = asked(t, "do", b.who === undefined ? null : b.who);
    const stuck = d && d.next && d.next.message === b.last;
    if (!d || !d.next || stuck || !canAnswer(how.model)) {
      endBuild(p);
      if (stuck) ends.set(p, { t, bad: true, words: `${whoOf(how.model)} did not write ${d.next.what}, so it stopped there.`, read: "See why" });
      else if (d && !d.next) ends.set(p, d.cannot ? { bad: true, words: d.cannot } : b.to === "storyboard" ? { words: "The storyboard is written. Change what you like, then go on to the pictures.", href: stepHref(p, b.film, "storyboard"), go: "Open the storyboard" }
        : { words: `${b.title} is written up to its prompts. Nothing is started.`, href: stepHref(p, b.film, "shoot"), go: "Open the takes" });
      if (d && ends.has(p)) notice(`${whoOf(how.model)} ${stuck || d.cannot ? "stopped" : "is done"}`, ends.get(p).words, ends.get(p).href || location.hash);
      updateControls();
      return;
    }
    const rest = d.left.length - 1;
    Object.assign(b, { last: d.next.message, left: rest ? `${d.left.slice(1, 3).join(", ")}${rest > 2 ? ` and ${rest - 2} more` : ""}` : "" });
    runTurn(t, d.next.message, "do", {}, { ...how, focus: { ...how.focus, build: true }, auto: true });
  }

  /** Go on with a film being built after a moment, and say so meanwhile. */
  function goOn(p) {
    ends.set(p, { words: `${whoOf(building.get(p).who ?? modelFor(getT(p, GENERAL), "do"))} goes on with ${building.get(p).title} in a moment.` });
    paintStatus();
    setTimeout(() => buildOn(p), 4000);
  }

  /** Have Claude write everything the film still lacks, one text a turn: up to its first prompts, or `to` "storyboard": without them. */
  function buildRest(film, title, to = null) {
    if (destroyed || !project || isPlat(project)) return;
    if (building.has(project)) return void toast("It is being built already.", "info");
    for (const x of transcripts.values()) if (x.project === project && x.question) closeQuestion(x); // an old one does not hold this up
    building.set(project, { film, title, to, who: chosenNow(), last: null, left: "" });
    keepBuilds();
    updateControls();
    if (projectRunning(project)) return void toast("It starts when the running turn ends.", "info");
    buildOn(project);
  }

  /** What follows a turn in its world, one thing at a time: the held message, what a review suggested, the reviews saves asked
   *  for meanwhile, the next text of a film being built. After a stop or an error only the reviews go on: they were asked for. */
  async function onward(p, halted) {
    if (!halted) await next.next(p);
    if (destroyed || projectRunning(p)) return;
    const carry = carrying.get(p);
    carrying.delete(p);
    const t = getT(p, GENERAL);
    const how = asked(t, "do", carry ? carry.who : null);
    if (carry && canAnswer(how.model)) return void runTurn(t, carry.text, "do", {}, { ...how, auto: true });
    if (startReviews(p) || halted) return;
    if (building.has(p)) return void buildOn(p);
    checkNext(p);
  }

  /** Scenes of a film that got new prompts wait to be read again; what still waits of a check of it that was pressed goes on with them after it. */
  function recheck(p, { film, scenes }) {
    const was = rechecks.get(`${p}|${film}`);
    const todo = new Set(((was && was.parts) || []).flat()); // what its readings still have to do; one that was done is not done again
    const old = ((was && was.scenes) || []).filter((x) => !was.parts || todo.has(x) !== !!was.pressed);
    const all = [...new Set([...old, ...scenes.filter((x) => !was || !was.pressed || !todo.has(x))])];
    rechecks.set(`${p}|${film}`, was && was.pressed ? { ...was, scenes: all } : { p, film, scenes: all, parts: null });
  }

  /** The next reading of a film of world `p`: one that was pressed, or of scenes that got new prompts, when nothing there asks or runs. */
  async function checkNext(p) {
    for (const [k, x] of [...rechecks]) if (x.p === p && store("get", AUTO_CHECK) === "0") x.pressed ? x.scenes = null : rechecks.delete(k); // turned off since
    const [key, x] = [...rechecks].find(([, it]) => it.p === p) || [];
    const busy = () => destroyed || projectRunning(p) || next.of(p) || building.has(p) || [...transcripts.values()].some((t) => t.project === p && t.question);
    if (!x || busy()) return;
    if (!x.parts) {
      const d = await api.consistency(p, x.film, x.scenes).catch(() => null);
      if (!d || rechecks.get(key) !== x || busy()) return;
      if (assistantOf(d.reader).paid || !d.ready || !d.parts.around.length) return void rechecks.delete(key); // what costs money is only ever pressed
      Object.assign(x, { parts: d.parts.around, of: d.parts.around.length, model: d.reader });
    }
    readPart(key, x);
  }

  /** Start the next reading of `x` in rechecks. -> "started", or why it did not start: then it goes on waiting. */
  function readPart(key, x) {
    const [scenes, ...rest] = x.parts;
    const said = startCheck(x.p, x.film, x.model, x.done, { scenes, part: x.of > 1 ? `, reading ${x.of - rest.length} of ${x.of}` : "" });
    if (said !== "started") return said;
    if (rest.length) x.parts = rest;
    else if (x.pressed && x.scenes && x.scenes.length) rechecks.set(key, { p: x.p, film: x.film, scenes: x.scenes, parts: null });
    else rechecks.delete(key);
    return said;
  }

  /** Start one review of the saves that wait for it in world `p`; false when none waits. */
  function startReviews(p) {
    const list = reviews.get(p) || [];
    if (!list.length || projectRunning(p)) return false;
    const t = getT(p, GENERAL);
    if (t.busy) return false;
    const { who } = list[0];
    const notes = list.findIndex((x, i) => x.note || x.prompt || i > 0 && x.who !== who); // each of these is a turn of its own; so is what another does
    if (!canAnswer(asked(t, "do", who).model)) return false;
    if (notes === 0 && list[0].prompt) {
      const { job, text, label } = list.shift().prompt;
      runTurn(t, `Review my prompt for ${label}.`, "polish", { job, text }, { ...asked(t, "polish", who), auto: true });
      return true;
    }
    const now = notes === 0 ? list.splice(0, 1) : list.splice(0, Math.min(notes < 0 ? list.length : notes, REVIEW_MOST));
    const words = now.map((x) => x.note || `${itemLabel(x.change.item)}: ${fieldsText(x.change.fields)}`).join("\n");
    runTurn(t, `What follows from this change? ${words}`, "ramify", notes === 0 ? { note: now[0].note } : { changes: now.map((x) => x.change.id) }, { ...asked(t, "ramify", who), auto: true });
    return true;
  }

  /** The review of a save ({change}) or of what is out of date ({note}), in the world's conversation, which opens. While a
   *  turn runs it waits, and the saves that wait are reviewed together. -> what became of it, a sentence. */
  function review(what) {
    if (destroyed || !project || isPlat(project)) return "There is no world open.";
    if (!doerHere() && chosenNow() === null) return `There is no review: ${whyNot("")}`;
    reviews.set(project, [...(reviews.get(project) || []), { ...what, who: chosenNow() }]);
    if (projectRunning(project) || goingNext(project)) return `${ai()} reviews it when the running answer ends.`;
    if (cur() !== getT(project, GENERAL)) {
      leave();
      show(GENERAL);
    }
    return startReviews(project) ? `${ai()} is reviewing what follows from it.` : `${ai()} reviews it when the conversation is free.`;
  }

  /** Claude reads a prompt as it stands in its box, {job, text, label}; what it suggests is shown beside the prompt (tips.js).
   *  -> what to say when it does not begin now, or null. */
  function reviewPrompt(what) {
    if (destroyed || !project || isPlat(project)) return "There is no world open.";
    if (!doerHere() && chosenNow() === null) return `There is no review: ${whyNot("")}`;
    const waits = (reviews.get(project) || []).filter((x) => !x.prompt || x.prompt.job !== what.job); // asked twice: the last words
    reviews.set(project, [...waits, { prompt: what, who: chosenNow() }]);
    setTips(project, what.job, null);
    if (projectRunning(project) || goingNext(project)) return `${ai()} reads it when the running answer ends.`;
    return startReviews(project) ? null : `${ai()} reads it when the conversation is free.`;
  }

  /** The Do message that carries out suggestions: on his press they are his word; by itself what he set by hand stays. */
  function carryText(actions, auto) {
    const head = auto ? "Carry out what your review suggested. Where I set a value by hand, leave it and say what you would change:"
      : "Do this, as your review suggested. I ask for it, also where I set the value by hand:";
    return [head, ...actions.map((a) => `- ${a.key}: ${a.text}`)].join("\n");
  }

  function carryOut(t, actions) {
    const how = asked(t, "do", chosenNow());
    if (!canAnswer(how.model)) return false;
    const text = carryText(actions, false);
    if (!t.busy && !projectRunning(t.project) && !goingNext(t.project)) {
      runTurn(t, text, "do", {}, how);
      return true;
    }
    const had = carrying.get(t.project);
    carrying.set(t.project, { text: had ? [had.text, ...text.split("\n").slice(1)].join("\n") : text, who: chosenNow() !== null || !had ? chosenNow() : had.who });
    toast("It starts when the running answer ends.", "info");
    return true;
  }

  /** What a review suggests: each with its press, one press for all that is left, and whether they go by themselves next time.
   *  `later`: what the director said after it; a suggestion in there was asked for already. */
  function actionsCard(t, list, later) {
    const actions = list.filter((a) => a && typeof a === "object" && a.key && a.text);
    if (!actions.length) return null;
    let left = actions.filter((a) => !later.some((x) => x.includes(`${a.key}: ${a.text}`)));
    const asks = new Map(); // a suggestion not asked for yet -> its press
    const press = (some) => {
      if (!carryOut(t, some)) return;
      left = left.filter((a) => !some.includes(a));
      for (const a of some) asks.get(a).replaceWith(h("span", { class: "small muted" }, "Asked for"));
      if (all && left.length < 2) all.remove();
      else if (all) relabel(all, byAi(act("accept", `Do All ${left.length}`)));
    };
    const all = left.length > 1 ? button(byAi(act("accept", `Do All ${left.length}`)), { kind: "primary small", onClick: () => press(left) }) : null;
    for (const a of left) asks.set(a, button(byAi(act("accept", "Do It")), { kind: "small", onClick: () => press([a]) }));
    const by = h("input", { type: "checkbox", checked: store("get", CARRY_KEY) === "1" });
    by.addEventListener("change", () => store("set", CARRY_KEY, by.checked ? "1" : "0"));
    return h("div", { class: "rev-cl-actions", attrs: { role: "group", "aria-label": "What the review suggests" } },
      h("div", { class: "rev-cl-actions-head" }, h("b", {}, "Suggested"), all),
      h("ol", {}, actions.map((a) => h("li", {},
        h("div", {}, h("a", { href: itemHref(t.project, a.key) }, a.label || itemLabel(a.key)), `: ${a.text}`),
        asks.get(a) || h("span", { class: "small muted" }, "Asked for")))),
      h("label", { class: "small", title: "What you set by hand stays, and no run is started" }, by, " Carry suggestions out by themselves after a review"));
  }

  /** The world consistency read, or with a film its check, of the open world: `parts`, the scenes of each reading. `done(refused)` once a
   *  reading has ended: why the desk refused it, or null. -> "started", or why it did not start. */
  function checkWorld(done, film = null, reader = "", parts = null) {
    if (destroyed || !project || isPlat(project)) return "There is no world open.";
    if (!film) return startCheck(project, null, reader, done);
    const key = `${project}|${film}`, was = rechecks.get(key);
    const x = { p: project, film, scenes: null, parts, of: parts.length, model: chosenNow() !== null ? chosenNow() : reader || checks(), pressed: true, done };
    rechecks.set(key, x);
    const said = readPart(key, x);
    if (said !== "started") was ? rechecks.set(key, was) : rechecks.delete(key);
    return said;
  }

  /** Whether a check of this film that was pressed has readings still to do. One that waited for something that is over goes on. */
  function checkGoesOn(film) {
    const x = rechecks.get(`${project}|${film}`);
    if (!x || !x.pressed) return false;
    if (!projectRunning(project)) checkNext(project);
    return true;
  }

  /** The same in world `project`'s general conversation, which is not opened. */
  function startCheck(project, film, reader, done = () => {}, { scenes = null, part = "" } = {}) {
    const model = scenes ? reader : chosenNow() !== null ? chosenNow() : reader || checks();
    if (whyNot(model)) return whyNot(model);
    const r = runningT(project);
    if (r) return `${r.status.who} is answering in ${threadName(r)}. Wait until it ends, or press Stop there.`;
    const t = getT(project, GENERAL);
    if (t.busy || goingNext(project)) return "The conversation is busy. Try again in a moment.";
    t.part = part;
    runTurn(t, film ? FILM_CHECK_TEXT : CHECK_TEXT, CHECK, {}, { model, picked: null, choice: pickOf(project), once: null, focus: null, film, scenes, auto: true }).finally(() => done(t.notice));
    return "started";
  }

  /** A routine: the project's general conversation, a Do turn whose message is exactly "Run the routine <name>." */
  function runRoutineHere(name) {
    if (!project || isPlat(project) || !doerHere() && chosenNow() === null || projectRunning(project) || goingNext(project)) return;
    if ((openKey.get(project) || GENERAL) !== GENERAL) {
      leave();
      show(GENERAL);
    }
    const t = cur();
    if (!t || t.busy) return;
    t.mode = "do";
    updateControls();
    runTurn(t, routineMessage(name), "do", {}, asked(t, "do", chosenNow()));
  }

  /**
   * Stop the running turn `t`, of any thread or world. The server ends its stream once the world is free for the next
   * turn. When it found no turn to stop (one still starting), or does not end the stream in time, the stream is closed
   * from here, which ends the turn too.
   */
  function stop(t) {
    if (!t || !t.running || t.stopping) return;
    const { ctrl } = t;
    t.stopping = true;
    updateControls();
    if (t === cur()) focusBox(); // the button goes away
    setTimeout(() => ctrl.abort(), STOP_MS);
    io.stop(t).then((r) => { if (!r || !r.stopped) ctrl.abort(); }, () => ctrl.abort());
  }

  // ---- a waiting proposal
  function applyProposal() {
    const t = cur();
    if (!t || !t.proposal || t.running || t.busy || !doerHere() || projectRunning(t.project)) return;
    focusBox(); // the bar goes away under the button
    runTurn(t, APPLY_TEXT, "apply");
  }

  async function declineProposal() {
    const t = cur();
    if (!t || !t.proposal || t.running || t.busy || !doerHere() || projectRunning(t.project)) return;
    t.busy = true;
    t.notice = null;
    updateControls();
    try {
      await io.decline(t);
    } catch (e) {
      t.notice = errorText(e);
    }
    t.busy = false;
    if (destroyed) return;
    if (cur() === t) focusBack();
    afterHeadWrite(t, await load(t));
  }

  // ---- a waiting learning
  async function answerLearning(action) {
    const t = cur();
    if (!t || !t.learning || t.running || t.busy) return;
    t.busy = true;
    t.notice = null;
    updateControls();
    try {
      const res = await io.learning(t, action);
      const lines = res && Array.isArray(res.lines) ? res.lines.filter((x) => typeof x === "string" && x) : [];
      toast(lines.length ? lines[lines.length - 1] : action === "drop" ? "Dropped." : "Noted.", "ok");
      if (action !== "drop") changedOutside();
    } catch (e) {
      t.notice = errorText(e);
    }
    t.busy = false;
    if (destroyed) return;
    if (cur() === t) focusBack();
    afterHeadWrite(t, await load(t));
  }

  /** "Note a learning": the director's own words, kept for the project (and sent to the platform when ticked). */
  function noteLearning() {
    const t = cur();
    if (!t || isPlat(t.project)) return;
    const p = t.project;
    const area = h("textarea", { class: "textarea", rows: 4, attrs: { "aria-label": "The learning, in your words" } });
    const plat = h("input", { type: "checkbox" });
    const problem = h("div", { class: "hint red", attrs: { role: "alert" } });
    let busy = false;
    const save = async (close) => {
      if (busy) return;
      const text = area.value.trim();
      if (!text) return void (problem.textContent = "Write the learning first.");
      busy = true;
      try {
        const res = await api.set(p, { op: "learn.add", text, source: t.key, platform: plat.checked });
        const lines = res && Array.isArray(res.lines) ? res.lines : [];
        toast(lines.length ? lines[lines.length - 1] : "Noted.", "ok");
        close();
        changedOutside();
      } catch (e) {
        problem.textContent = errorText(e);
        busy = false;
      }
    };
    modal({
      title: `Note a learning (${labelOf(t)})`,
      body: [area, h("label", { class: "small row" }, plat, " Also send it to the platform's inbox"), problem],
      actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("remind", "Note It"), kind: "primary", onClick: (close) => save(close) }],
    });
  }

  /** A short optional note; resolves the text ("" for none) or null when cancelled. */
  function promptNote(title) {
    return new Promise((resolve) => {
      let answer = null;
      const input = h("input", { class: "input", type: "text", attrs: { "aria-label": "Note (optional)" } });
      const m = modal({
        title,
        body: [h("label", { class: "small" }, "Note (optional)"), input],
        onClose: () => resolve(answer),
        actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("dismiss", "Ignore"), kind: "primary", onClick: (close) => { answer = input.value.trim(); close(); } }],
      });
      input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); answer = input.value.trim(); m.close(); } });
    });
  }

  /** Something this panel wrote outside a turn (a flag's state, a learning): the shell rereads the project. */
  function changedOutside() {
    try {
      Promise.resolve(shell.changed && shell.changed()).catch(() => {});
    } catch {
      // the shell is gone; nothing to tell
    }
  }

  /** After a reset or a decline: a refusal the stored turns do not show is said under them; the counts are reread. */
  function afterHeadWrite(t, data) {
    if (!data && t.notice) t.msgs.appendChild(lineNode("red", t.notice));
    updateControls();
    refreshThreads();
    next.next(t.project);
  }

  // ---- the thread's head
  /** -> whether it began. */
  async function newConversation() {
    const t = cur();
    if (!t || t.busy || nobody() || projectRunning(t.project)) return false;
    t.busy = true;
    t.notice = null;
    t.ask = null;
    updateControls();
    try {
      await io.reset(t);
      t.extras = []; // the earlier turns leave the shown list, and what they changed with them
    } catch (e) {
      t.notice = errorText(e);
    }
    t.busy = false;
    if (destroyed) return false;
    const began = !t.notice;
    t.stick = true;
    afterHeadWrite(t, await load(t));
    return began;
  }

  /** Ask AI: a new conversation about `key` whose first message takes along the page (fields, as they stood at the press) and the film. */
  async function askAi(key, label, { fields, title, film }) {
    if (!project || isPlat(project)) return;
    if (key !== (openKey.get(project) || GENERAL) || !cur()) {
      leave();
      show(key, label || undefined);
    }
    const t = cur();
    focusBox();
    if (projectRunning(t.project)) return void toast(t.running ? `${t.status.who} is answering in this conversation.` : BUSY_OTHER, "info");
    if (!await newConversation()) return;
    t.ask = { fields, title, film };
    if (destroyed || t !== cur()) return;
    updateControls();
    focusBox();
  }

  function refreshThreads() {
    if (isPlat(project)) return;
    try {
      Promise.resolve(shell.refreshThreads && shell.refreshThreads()).catch(() => {});
    } catch {
      // the shell is gone; nothing to tell
    }
  }

  function openThreadList() {
    const here = cur();
    if (!here || isPlat(here.project)) return;
    const p = project;
    const listed = (shell.threads && shell.threads()) || [];
    const general = listed.find((x) => x.key === GENERAL) || { key: GENERAL, label: GENERAL_LABEL, turns: 0 };
    const rest = listed.filter((x) => x.key !== GENERAL);
    // a thread with no file yet (just opened, or its first turn still running) is listed from this page
    for (const t of transcripts.values()) {
      if (t.project === p && t.key !== GENERAL && !rest.some((x) => x.key === t.key) && (t === here || t.running)) {
        rest.unshift({ key: t.key, label: t.label, turns: 0 });
      }
    }
    let m = null;
    const row = (x) => {
      const t = transcripts.get(tid(p, x.key));
      const on = x.key === here.key;
      const turns = Number(x.turns) || 0;
      const facts = [turns ? plural(turns, "turn", "turns") : "no turns yet", x.last_at ? fmt.datetime(x.last_at) : ""].filter(Boolean).join(" · ");
      return h("button", {
        class: `rev-cl-thread${on ? " on" : ""}`, type: "button", attrs: on ? { "aria-current": "true" } : {},
        on: {
          click: () => {
            m.close();
            if (project !== p || destroyed) return;
            leave();
            show(x.key, x.label);
            focusBox();
          },
        },
      },
        h("span", { class: "rev-cl-thread-label truncate", title: x.key === GENERAL ? "" : x.key }, x.key === GENERAL ? x.label || GENERAL_LABEL : labelOf({ project: p, key: x.key, label: x.label || x.key })),
        h("span", { class: "rev-cl-thread-facts" },
          h("span", { class: "small muted nowrap" }, facts),
          x.proposal ? h("span", { class: "pill pending" }, "change proposed") : null,
          x.learning ? h("span", { class: "pill pending" }, "learning proposed") : null,
          t && t.running ? h("span", { class: "small faint" }, "running") : null));
    };
    m = modal({ title: "Threads", body: h("div", { class: "rev-cl-threads" }, row(general), rest.map(row)) });
    const mine = m.el.querySelector(".rev-cl-thread.on");
    if (mine) mine.focus();
  }

  // ---- the handle the shell uses
  /** `name`: a project, PLATFORM_SPACE for the Platform tab, or null. */
  function setProject(name) {
    leave();
    project = name || null;
    focus = null;
    if (project) show(openKey.get(project) || generalKey(project));
    else {
      clear(slot);
      updateControls();
    }
  }

  function prefill(text) {
    if (!cur() || nobody()) return;
    putText(text);
  }

  /** Prefill the box. Typed text is never lost: a prefill goes on its own line before it, the cursor after the prefill. */
  function putText(text) {
    const t = cur();
    if (t && (t.typedFor === null || !box.value.trim())) typedNow(t);
    if (!box.value.trim()) {
      box.value = text;
      focusBox();
      return;
    }
    box.value = `${text}\n${box.value}`;
    if (box.disabled) return;
    box.focus();
    box.setSelectionRange(text.length, text.length);
  }

  /** Open a thread of the open project; select `mode`; prefill `text`, or send it with `send`: while a turn runs it is
   *  held as the next message, and with one held already it goes in the box. */
  function discuss(key, label, { mode, text, send: sendNow = false, stay = false } = {}) {
    if (!project || typeof key !== "string" || !key) return false;
    if (isPlat(project)) key = PLATFORM_KEY; // the platform has one thread
    if (key !== (openKey.get(project) || generalKey(project)) || !cur()) {
      leave();
      show(key, label || undefined);
    } else if (label && !cur().loaded) {
      cur().label = label;
    }
    const t = cur();
    if (mode && MODES.some(([m]) => m === mode)) t.mode = mode;
    const who = chosenNow(); // the one picked on the press itself
    t.once = null;
    t.stay = stay; // the page they are on goes on with it: the screen does not move to what the turn changes
    updateControls();
    if (typeof text === "string" && text) {
      const how = asked(t, t.mode, who);
      if (sendNow && withClaude(t.project, text, who)) return void toast("That is asked already: it runs now, or goes next.", "info"); // a second press
      if (sendNow && canAnswer(how.model) && !t.busy && !goingNext(t.project)) {
        const r = runningT(t.project);
        if (!r) {
          send(text, who);
          return true;
        }
        if (!r.stopping && holdNext(t, text, false, how)) return true;
      }
      if (who !== null && !whyNot(who)) t.once = who;
      putText(text);
      return false;
    }
    focusBox();
    return false;
  }

  // the page asks before it closes or loads again over a held message, which goes with it
  const beforeLeaving = (e) => {
    if (!next.all().length) return;
    e.preventDefault();
    e.returnValue = "";
  };
  window.addEventListener("beforeunload", beforeLeaving);

  updateControls();

  return {
    setProject,
    /** The running turn, or a message that did not go, for the top bar; hidden while the panel is on screen. */
    away,
    repaint: () => paintStatus(),
    /** The project's data arrived or changed: the header names the project by its title. */
    retitle: () => {
      const t = cur();
      if (t && t.unnamed && named()) paintStored(t, t.unnamed);
      updateControls();
    },
    setFocus(f) {
      focus = f || null;
      if (cur()) updateControls(); // the general conversation is answered by the step on screen
    },
    discuss,
    askAi,
    review,
    reviewPrompt,
    checkWorld,
    checkGoesOn,
    buildRest,
    builds: () => building.has(project),
    /** Whether Claude writes the prompt of this run now, or is asked to next. */
    writes: (job) => [runningT(project), next.of(project)].some((x) => x && writesPrompt(x.asked || x.text, job)),
    /** They went to another page: what the last turn did has been said. */
    moved: () => { if (ends.delete(project)) paintStatus(); },
    focusComposer: focusBox,
    threadsChanged,
    destroy() {
      destroyed = true;
      clearInterval(ticking);
      window.removeEventListener("beforeunload", beforeLeaving);
      for (const t of transcripts.values()) if (t.ctrl) t.ctrl.abort();
      root.remove();
    },
  };
}
