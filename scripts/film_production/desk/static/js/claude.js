// barsheet: the conversation panel in the right dock. Claude answers, or Gemini in Ask and Review (models.js).
// One thread is shown at a time: the general conversation ("project") or one item's discussion ("<kind>:<id>").
// The server keeps every thread in the project and the session to resume; the page reads a thread's turns when it is
// opened and after each turn, and keeps none of it in storage. A turn that is still running for
// another thread or project keeps writing into its own transcript. Claude's text is turned into DOM nodes by a small
// safe renderer: nothing from the stream or the stored turns is ever parsed as HTML.
// While a turn runs, one line says what Claude is doing, for how long, with Stop; a message written meanwhile is held
// as the next one (nextmessage.js).

import { api } from "./api.js";
import { h, clear, button, spinner, errorText, fmt, modal, toast } from "./ui.js";
import { icon, relabel } from "./icons.js";
import { itemLabel, ramifyToggle } from "./form.js";
import { readyButton } from "./runs.js";
import { openRoutines, routineMessage } from "./routines.js";
import { stepHref, modelsHref, STEP_LABELS } from "./nav.js";
import { GEMINI, READS, MODELS, ALLOWANCE, UNPROVEN, stepOf, answering, goesTo, switched, whoOf, modelName } from "./models.js";
import { nextMessages, WHY } from "./nextmessage.js";

const FOLLOW_KEY = "film-desk.follow";
const MODEL_KEY = "film-desk.model."; // + the world: the model the director picked there
const STEP_CHOICE = "step"; // the choice "the step's default" in the model list
const GEMINI_MISSING = "Gemini's tool (agy) was not found on this PC.";
const GENERAL = "project";
const GENERAL_LABEL = "General conversation";
/** The panel's "project" while the Platform tab is open: its one thread is the platform conversation. */
export const PLATFORM_SPACE = ":platform";
const PLATFORM_KEY = "platform";
const PLATFORM_LABEL = "Film platform";
const isPlat = (p) => p === PLATFORM_SPACE;
const generalKey = (p) => (isPlat(p) ? PLATFORM_KEY : GENERAL);
const NOTE_MAX = 300; // a ramify note's limit on the server
const QUICK_PROMPTS = ["Where are we?", "What is the next step?"];
// the one line of standing copy, in an empty conversation only
const HINT_PROJECT = "Claude fills in the world and its films and hands you the button for any run. It never starts one.";
const HINT_PLATFORM = "Ask the platform specialist about the inbox, the capability list or a rule. It never starts a run.";
const STICK_PX = 40;
const MISSING = "Claude Code was not found on this PC.";
const OPINION = "opinion"; // a second opinion on one reply, drawn under it
const CHECK = "check"; // the world consistency read, pressed on the world page
const CHECK_TEXT = "Check every script, the cast list, the places and the locks for contradictions.";
const BUSY_OTHER = "A turn is still running in another conversation of this project.";
const REREAD_MS = 1500;
const STOP_MS = 5000; // a stopped turn's stream that has not ended by then is closed from here
// [mode, chip, what it does]; the order of the chips
const MODES = [
  ["ask", "Ask", "Answers. Changes nothing."],
  ["review", "Review", "Reports facts against the plan and the rules. Changes nothing."],
  ["revise", "Revise", "Makes a new version, or proposes the change for you to accept."],
  ["do", "Do", "May take the free steps."],
];
const MODE_TAG = { ask: "Ask", review: "Review", revise: "Revise", do: "Do", apply: "Apply", decline: "Do not apply", ramify: "Ramifications", check: "Contradictions" };
const LEARN_ACTIONS = [["keep", "Keep for this world"], ["platform", "Send to the platform"], ["drop", "Drop"]];
const APPLY_TEXT = "Apply the proposed change.";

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

// ----------------------------------------------------------------------------- the safe renderer
const INLINE = /(`[^`\n]+`|\*\*[^*\n]+?\*\*)/;
const CODE_SPAN = /^`[^`\n]+`$/;
const BOLD_SPAN = /^\*\*[^*\n]+?\*\*$/;

/** Inline `code` and **bold** to nodes; everything else stays literal text. */
function inline(text, allowBold = true) {
  const out = [];
  for (const part of text.split(INLINE)) {
    if (!part) continue;
    if (CODE_SPAN.test(part)) {
      out.push(h("code", { class: "rev-cl-code" }, part.slice(1, -1)));
    } else if (allowBold && BOLD_SPAN.test(part)) {
      out.push(h("strong", {}, inline(part.slice(2, -2), false)));
    } else {
      out.push(part);
    }
  }
  return out;
}

/** Split `text` into blocks: {type: "p", text} | {type: "list", ordered, start, items} | {type: "code", text}. */
function parseBlocks(text) {
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  const blocks = [];
  let para = [];
  let list = null;
  const flushPara = () => {
    if (para.length) blocks.push({ type: "p", text: para.join("\n") });
    para = [];
  };
  const flushList = () => {
    if (list) blocks.push(list);
    list = null;
  };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (/^\s*```/.test(line)) {
      flushPara();
      flushList();
      // the rest of the opening line is a language label, kept as code when it is anything else
      const info = line.trim().slice(3);
      const code = /^[\w+#.-]*$/.test(info) ? [] : [info];
      i++;
      // only a line that is exactly three backticks closes the block
      while (i < lines.length && lines[i].trim() !== "```") code.push(lines[i++]);
      blocks.push({ type: "code", text: code.join("\n") });
      continue;
    }
    const heading = /^\s{0,3}(#{1,6})\s+(.*)$/.exec(line);
    if (heading) {
      flushPara();
      flushList();
      blocks.push({ type: "h", level: heading[1].length, text: heading[2].replace(/\s+#+\s*$/, "") });
      continue;
    }
    const bullet = /^\s*[-*]\s+(.*)$/.exec(line);
    const numbered = bullet ? null : /^\s*(\d+)[.)]\s+(.*)$/.exec(line);
    if (bullet || numbered) {
      flushPara();
      const ordered = !!numbered;
      if (list && list.ordered !== ordered) flushList();
      if (!list) list = { type: "list", ordered, start: ordered ? Number(numbered[1]) : 1, items: [] };
      list.items.push(bullet ? bullet[1] : numbered[2]);
      continue;
    }
    if (!line.trim()) {
      flushPara();
      flushList();
      continue;
    }
    flushList();
    para.push(line);
  }
  flushPara();
  flushList();
  return blocks;
}

function blockNode(block) {
  if (block.type === "code") return h("pre", { class: "rev-cl-pre" }, h("code", {}, block.text));
  if (block.type === "h") return h(block.level === 1 ? "h3" : block.level === 2 ? "h4" : "h5", { class: "rev-cl-h" }, inline(block.text));
  if (block.type === "list") {
    const items = block.items.map((item) => h("li", {}, inline(item)));
    return block.ordered
      ? h("ol", { class: "rev-cl-list", attrs: block.start > 1 ? { start: String(block.start) } : {} }, items)
      : h("ul", { class: "rev-cl-list" }, items);
  }
  return h("p", { class: "rev-cl-p" }, inline(block.text));
}

/**
 * Show `text` in `container` as paragraphs, bullet and numbered lists and fenced code blocks.
 * `state` ({blocks: []}) is kept by the caller between calls: a block that has not changed keeps its node, so only the
 * block still growing is rebuilt on each delta and a selection in earlier text survives.
 */
function renderRich(container, text, state) {
  const blocks = parseBlocks(text);
  blocks.forEach((block, i) => {
    const key = JSON.stringify(block);
    const old = state.blocks[i];
    if (old && old.key === key) return;
    const node = blockNode(block);
    if (old) old.node.replaceWith(node);
    else container.appendChild(node);
    state.blocks[i] = { key, node };
  });
  while (state.blocks.length > blocks.length) state.blocks.pop().node.remove();
}

/** Markdown-ish `text` (headings, paragraphs, lists, code) into `container` as DOM nodes; never parsed as HTML. */
export function richText(container, text) {
  renderRich(container, String(text || ""), { blocks: [] });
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
  return h("div", { class: "rev-cl-msg user" },
    h("div", { class: "rev-cl-who" }, "You", MODE_TAG[mode] ? h("span", { class: "rev-cl-mode" }, MODE_TAG[mode]) : null),
    h("div", { class: "rev-cl-text" }, text));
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
function whoNode(role, model, opinion) {
  return h("div", { class: "rev-cl-who" }, role === GEMINI || !model ? whoOf(role) : modelName(model), opinion ? h("span", { class: "rev-cl-mode" }, "Second opinion") : null);
}

/** A stored reply: its text, the tools it used and was refused, and how it ended when that was not "done". */
function storedReplyNode(turn, opinion = false) {
  const el = h("div", { class: `rev-cl-msg claude${opinion ? " opinion" : ""}` }, whoNode(turn.role, turn.model, opinion));
  const text = typeof turn.text === "string" ? turn.text : "";
  if (text.trim()) {
    const run = h("div", { class: "rev-cl-run" });
    renderRich(run, text, { blocks: [] });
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
  if (turn.ended === "stopped") el.appendChild(lineNode("quiet", "stopped"));
  else if (turn.ended === "error") el.appendChild(lineNode("red", "The turn ended with an error."));
  else if (turn.ended === "timeout") el.appendChild(lineNode("red", "The turn ran out of time and was stopped."));
  else if (!text.trim() && !tools.length) el.appendChild(lineNode("quiet", "no text"));
  return el;
}

/** "field: 'before' -> 'after'; ..." for a change's fields, as the server words a ramify line. */
function fieldsText(fields) {
  const list = Array.isArray(fields) ? fields.filter((f) => f && typeof f === "object") : [];
  if (!list.length) return "no field differs";
  const q = (v) => `'${String(v ?? "").replace(/['"]/g, "")}'`;
  return list.map((f) => `${f.field}: ${q(f.before)} -> ${q(f.after)}`).join("; ");
}

/** A ramify note for a change (1..300 characters). */
function changeNote(label, fields) {
  const text = `${label || "a change"}: ${fieldsText(fields)}`;
  return text.length > NOTE_MAX ? `${text.slice(0, NOTE_MAX - 3)}...` : text;
}

// ----------------------------------------------------------------------------- the panel
export function mountPanel(el, shell) {
  const transcripts = new Map(); // `${project}\n${key}` -> transcript
  const openKey = new Map(); // project -> the key of the thread shown for it
  let project = null; // a project's name, PLATFORM_SPACE, or null
  let focus = null;
  let destroyed = false;

  const found = (who) => { // read each time: the Health page looks again
    const now = (shell.viewCtx && shell.viewCtx().health) || shell.health;
    return !!(now && now[who] && now[who].found);
  };
  const claudeFound = () => found("claude");
  const geminiFound = () => found(GEMINI);
  const geminiProven = () => !!((shell.viewCtx && shell.viewCtx().health) || shell.health || {}).gemini?.proven;
  /** The one that answers with `model` is on this PC. */
  const canAnswer = (model) => (model === GEMINI ? geminiFound() : claudeFound());
  const tid = (p, key) => `${p}\n${key}`;

  // ---- fixed parts
  // the director's pick of a model, one per world, kept in this browser; null: they picked nothing, the step's default answers
  const picks = new Map();
  function pickOf(p) {
    if (!picks.has(p)) {
      const kept = store("get", MODEL_KEY + p);
      picks.set(p, MODELS.includes(kept) ? kept : null);
    }
    return picks.get(p);
  }
  function setPick(p, model) {
    picks.set(p, model);
    store(model === null ? "remove" : "set", MODEL_KEY + p, model);
  }

  // who answers the shown conversation: the step's default, or the pick
  const modelSel = h("select", { class: "select rev-cl-model", attrs: { "aria-label": "Answered by" } });
  modelSel.addEventListener("change", () => {
    const t = cur();
    if (!t) return;
    setPick(t.project, modelSel.value === STEP_CHOICE ? null : modelSel.value);
    if (modelSel.value === GEMINI && !READS.includes(t.mode)) t.mode = "ask"; // Gemini takes no turn that can change something
    typedNow(t);
    updateControls();
  });
  const modelsLink = h("a", { class: "small", title: "The model each step starts with, on the world's page" }, "Defaults");
  const hideBtn = button("Hide the conversation", { kind: "ghost small", title: "The / key opens it again", onClick: () => { closeMore(); if (shell.setDock) shell.setDock(false); } });

  // Follow: the screen moves to the item of a turn's first change (default on, remembered)
  const followBox = h("input", { type: "checkbox", checked: store("get", FOLLOW_KEY) !== "0" });
  followBox.addEventListener("change", () => store("set", FOLLOW_KEY, followBox.checked ? "1" : "0"));
  const followLabel = h("label", { class: "rev-cl-follow", title: "Open the item a turn changes first, unless you moved during the turn" }, followBox, " Follow");
  // the same "Review ramifications" wish as the forms': after a turn that changed the model, review it
  const ramify = ramifyToggle();

  const threadLabel = h("span", { class: "rev-cl-thread-name truncate" });
  const threadsBtn = button("Threads", { kind: "small ghost", onClick: () => openThreadList() });
  threadsBtn.setAttribute("aria-haspopup", "dialog");
  const newBtn = button("New", { kind: "small ghost", onClick: () => newConversation() });
  newBtn.setAttribute("aria-label", "New conversation");
  const noteBtn = button("Note a learning", { kind: "small ghost", onClick: () => { closeMore(); noteLearning(); } });
  const routinesBtn = button("Routines", { kind: "small ghost", title: "Named procedures; one runs as a Do turn in the world conversation", onClick: () => { closeMore(); openRoutines((name) => runRoutineHere(name)); } });
  routinesBtn.setAttribute("aria-haspopup", "dialog");
  noteBtn.setAttribute("aria-haspopup", "dialog");
  const slot = h("div", { class: "rev-cl-slot" }); // holds the current thread's message list
  const box = h("textarea", { class: "textarea rev-cl-box", rows: 3, attrs: { "aria-label": "Message" } });

  // the overflow menu: Routines, Note a learning, Hide
  const moreSummary = h("summary", { class: "btn small ghost", attrs: { "aria-label": "More: routines, note a learning, hide" } }, "More");
  const more = h("details", { class: "rev-cl-more" }, moreSummary,
    h("div", { class: "rev-cl-menu", attrs: { role: "group", "aria-label": "More" } },
      routinesBtn, noteBtn, hideBtn));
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
  const sendBtn = button("Send", { kind: "primary", onClick: () => send() });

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
  const unsentLine = h("div", { class: "rev-cl-status", hidden: true }, unsentWords, button("Go to it", { kind: "small ghost", onClick: () => { const m = unsentElsewhere(); if (m) goTo(m.t); } }));
  const statusHost = h("div", { class: "rev-cl-statuses", hidden: true }, unsentLine);
  let ticking = 0;
  // the same in the top bar while the panel is not on screen; nothing there otherwise
  let awayTurn = null;
  let awayTo = null;
  const awayGo = button("", { kind: "ghost small top-turn-go", onClick: () => { if (awayTo) goTo(awayTo); } });
  const awayStop = button("Stop", { kind: "small", onClick: () => stop(awayTurn) });
  const away = h("span", { class: "top-turn", hidden: true }, awayGo, awayStop);

  // the held next message of the open project, shown from any of its threads
  const nextHead = h("div", { class: "rev-cl-next-head small" });
  const nextText = h("div", { class: "rev-cl-next-text" });
  const nextWhy = h("div", { class: "small muted", attrs: { role: "status" } });
  const nextSend = button("Send now", { kind: "small", onClick: () => sendHeld() });
  const nextBar = h("div", { class: "rev-cl-next", hidden: true, attrs: { role: "group", "aria-label": "Next message" } },
    nextHead,
    nextText,
    nextWhy,
    h("div", { class: "row wrap" },
      nextSend,
      button("Edit", { kind: "small", title: "Back into the box", onClick: () => editHeld() }),
      button("Remove", { kind: "small ghost", onClick: () => { next.take(project); focusBox(); } })));

  const applyBtn = button("Apply this change", { kind: "small primary", onClick: () => applyProposal() });
  const declineBtn = button("Do not apply", { kind: "small", onClick: () => declineProposal() });
  const proposalBar = h("div", { class: "rev-cl-proposal", hidden: true, attrs: { role: "group", "aria-label": "Proposed change" } },
    h("span", { class: "rev-cl-proposal-text" }, "Claude proposed a change."),
    h("span", { class: "spacer" }),
    applyBtn,
    declineBtn);

  // a PROPOSED LEARNING waiting for the director's answer
  const learnText = h("div", { class: "rev-cl-learn-text" });
  const learnBtns = LEARN_ACTIONS.map(([action, label]) => {
    const b = button(label, { kind: action === "drop" ? "small ghost" : "small", onClick: () => answerLearning(action) });
    b.dataset.action = action;
    return b;
  });
  const learnBar = h("div", { class: "rev-cl-learn", hidden: true, attrs: { role: "group", "aria-label": "Proposed learning" } },
    h("div", { class: "rev-cl-learn-head small" }, "Claude proposes a learning"),
    learnText,
    h("div", { class: "row wrap" }, learnBtns));

  const modeBtns = MODES.map(([id, label]) =>
    h("button", { class: "btn small rev-cl-chip", type: "button", dataset: { mode: id }, attrs: { "aria-pressed": "false" }, on: { click: () => setMode(id) } }, label));
  const modeLine = h("div", { class: "rev-cl-modeline" });
  const unproven = h("div", { class: "rev-cl-modeline amber", hidden: true }, UNPROVEN);
  const switchLine = h("div", { class: "rev-cl-switched amber", hidden: true, attrs: { role: "status" } }); // who answers changed under typed words
  let sendsFor = ""; // what the list under the choice was read for
  const sends = sendsBox(() => { const t = cur(); return t && { t }; });

  const quickBtns = QUICK_PROMPTS.map((q) => button(q, { kind: "small", onClick: () => prefill(q) }));
  const quick = h("div", { class: "rev-cl-quick" }, quickBtns);
  const missing = h("div", { class: "rev-cl-missing banner amber" });
  const root = h("div", { class: "rev-cl", hidden: true },
    h("div", { class: "rev-cl-head" },
      h("h2", { class: "rev-cl-title" }, icon("claude"), "Chat"),
      threadLabel,
      h("span", { class: "spacer" }),
      threadsBtn,
      newBtn,
      more),
    missing,
    slot,
    statusHost,
    proposalBar,
    learnBar,
    quick,
    h("div", { class: "rev-cl-modes" },
      h("div", { class: "rev-cl-modebar" },
        h("div", { class: "rev-cl-chips", attrs: { role: "group", "aria-label": "Mode" } }, modeBtns),
        h("span", { class: "spacer" }),
        h("span", { class: "rev-cl-opts" }, followLabel, ramify.el)),
      h("div", { class: "rev-cl-by" }, h("label", { class: "rev-cl-by-field" }, h("span", { class: "small muted nowrap" }, "Answered by"), modelSel), modelsLink),
      modeLine,
      unproven,
      sends.el),
    nextBar,
    switchLine,
    h("div", { class: "rev-cl-input" }, box, sendBtn));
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
      mode: general && pickOf(p) !== GEMINI ? "do" : "ask",
      typedFor: null, // the model that would have answered when the words in the box were begun; null: none are there
      msgs: h("div", { class: "rev-cl-msgs", attrs: { "aria-live": "polite" } }),
      hint: h("p", { class: "rev-cl-hint" }, isPlat(p) ? HINT_PLATFORM : HINT_PROJECT),
      running: false,
      status: null, // the running turn's line: {el, says, ...}
      ctrl: null,
      stopping: false,
      busy: false, // a reset, a decline or a learning answer is out
      stick: true,
      top: 0,
      draft: "",
      proposal: false,
      learning: null, // the waiting PROPOSED LEARNING's text
      times: null, // what the last turns in each mode took, from the server
      loaded: false,
      loadSeq: 0,
      notice: null, // a refusal of this page's last request, shown under the stored turns until the next one
      readNote: null,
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
    const go = button("Go to it", { kind: "small ghost", onClick: () => goTo(t) });
    const stopBtn = button("Stop", { kind: "small", onClick: () => stop(t) });
    const mark = spinner();
    mark.removeAttribute("role"); // the words beside it are the status
    mark.setAttribute("aria-hidden", "true");
    return { el: h("div", { class: "rev-cl-status" }, mark, h("div", { class: "rev-cl-status-words" }, words, " ", time), go, stopBtn), words, time, go, stopBtn, says: "Starting", who: "Claude", since: Date.now() };
  }

  function worldTitle(p) {
    const all = shell.viewCtx ? shell.viewCtx().projects : null;
    const w = ((all && all.projects) || []).find((x) => x.name === p);
    return (w && w.title) || p;
  }

  /** A conversation in words; a world's general one is stored under the world's name. */
  const threadName = (t) => (t.key === GENERAL ? GENERAL_LABEL : t.label);

  /** Where `t`'s turn runs, seen from the shown conversation; "" when it is this one. */
  function whereabouts(t) {
    if (t === cur()) return "";
    if (isPlat(t.project)) return PLATFORM_LABEL;
    if (t.project === project) return threadName(t);
    return t.key === GENERAL ? worldTitle(t.project) : `${worldTitle(t.project)}, ${t.label}`;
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
    const t = running[0] || null;
    const m = t ? null : next.all().find((x) => x.why);
    awayTurn = t;
    awayTo = t || (m ? m.t : null);
    away.hidden = !awayTo || shell.panelShown();
    if (away.hidden) return;
    const at = whereabouts(awayTo);
    const more = running.length > 1 ? ` (and ${running.length - 1} more)` : "";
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
      s.stopBtn.disabled = t.stopping;
    });
    const unsent = unsentElsewhere();
    unsentLine.hidden = !unsent;
    const words = unsent ? `${whereabouts(unsent.t)}: the next message was not sent` : "";
    if (unsentWords.textContent !== words) unsentWords.textContent = words;
    statusHost.hidden = !running.length && !unsent;
    paintAway(running);
    if (running.length && !ticking) ticking = setInterval(paintStatus, 1000);
    if (!running.length && ticking) {
      clearInterval(ticking);
      ticking = 0;
    }
  }

  function paintNext(t) {
    const m = next.of(t.project);
    nextBar.hidden = !m;
    if (!m) return;
    clear(nextHead).append("Next message", h("span", { class: "rev-cl-mode" }, MODE_TAG[m.mode]), h("span", { class: "rev-cl-mode" }, modelName(m.model)), m.t === t ? "" : `in ${threadName(m.t)}`);
    nextText.textContent = m.text;
    const why = m.why ? WHY[m.why] : m.model === GEMINI ? "Sent to Gemini, at Google, when the turn ends." : "Sent when the turn ends.";
    if (nextWhy.textContent !== why) nextWhy.textContent = why;
    nextSend.hidden = projectRunning(t.project);
    nextSend.disabled = m.t.busy || !canAnswer(m.model);
  }

  /** The step whose default answers `t`; the general conversation takes the step on screen. */
  function stepFor(t) {
    const v = shell.viewCtx ? shell.viewCtx() : null;
    return isPlat(t.project) ? null : stepOf(t.key, v && v.project === t.project && STEP_LABELS[v.step] && v.step !== "film" ? v.step : null);
  }

  function defaultsOf(p) {
    const v = shell.viewCtx ? shell.viewCtx() : null;
    return (v && v.project === p && v.data && v.data.models) || {};
  }

  /** The model that answers `t` in `mode`, as chosen now. */
  const modelFor = (t, mode) => answering({ choice: pickOf(t.project), models: defaultsOf(t.project), step: stepFor(t), mode, gemini: geminiFound() });

  /** What answers now is what the typed words are meant for: they were typed, or the way to ask was chosen, just now. */
  function typedNow(t) {
    t.typedFor = modelFor(t, t.mode);
  }

  /** Put words that were for `model` into the box of `t`. Among others already there, one part meant for Claude keeps it all there. */
  function meant(t, model, put) {
    const empty = !box.value.trim();
    put();
    if (empty || model !== GEMINI) t.typedFor = model;
  }

  /** Who gets what is in the box of the open conversation `t`. */
  const boxGoesTo = (t) => (box.value.trim() ? goesTo(t.typedFor, modelFor(t, t.mode)) : modelFor(t, t.mode));

  /** What Send says when the page changed who answers the typed words, or "". */
  function switchedWords(t) {
    const step = pickOf(t.project) === null ? stepFor(t) : null;
    return box.value.trim() ? switched(t.typedFor, modelFor(t, t.mode), step && STEP_LABELS[step]) : "";
  }

  /** What a Gemini turn asked now would be sent, by name, folded: read as it opens. `of()` -> {t, reply} | null. */
  function sendsBox(of) {
    const sum = h("summary", {}, "What is sent");
    const list = h("ul", {});
    let seq = 0;
    async function read() {
      const q = of();
      if (!q) return;
      const mine = ++seq;
      const page = q.t.project === project && focus ? focus.film : "";
      try {
        const got = await api.geminiSends(isPlat(q.t.project) ? null : q.t.project, { key: q.t.key, film: page || "", of: q.reply || "" });
        if (mine !== seq) return;
        sum.textContent = `What is sent to Google (${got.sent.length + 1})`;
        clear(list).append(h("li", {}, q.reply ? "the desk's question for a second opinion" : "your message"), ...got.sent.map((s) => h("li", {}, s)), ...got.left_out.map((s) => h("li", { class: "amber" }, `not sent: ${s}`)));
      } catch (e) {
        if (mine !== seq) return;
        sum.textContent = "What is sent";
        clear(list).append(h("li", { class: "red" }, `The list could not be read: ${errorText(e)}`));
      }
    }
    const el = h("details", { class: "rev-cl-sends", on: { toggle: () => { if (el.open) read(); } } }, sum, list);
    return { el, read };
  }

  /** The list under the choice, when Gemini would answer: read again when what it is about has changed. */
  function paintSends(t, on) {
    sends.el.hidden = !on;
    unproven.hidden = !on || geminiProven();
    const v = shell.viewCtx ? shell.viewCtx() : null;
    const now = on ? JSON.stringify([t.project, t.key, focus && focus.film, t.loadSeq, v && v.data && v.data.rev]) : "";
    if (now === sendsFor) return;
    sendsFor = now;
    if (on) sends.read();
  }

  /** The choice under the chips: the step's default first, then every model. -> who chose Gemini, in words, or "" */
  function paintModels(t, plat) {
    const step = stepFor(t);
    const preset = (step && defaultsOf(t.project)[step]) || "";
    const rows = [[STEP_CHOICE, step && preset ? `${STEP_LABELS[step]}'s default: ${modelName(preset)}` : modelName("")],
      ...MODELS.filter((m) => m || preset).map((m) => [m, m === GEMINI ? `Gemini, Ask and Review only${geminiFound() ? "" : " (not on this PC)"}` : modelName(m)])];
    const said = JSON.stringify(rows);
    if (modelSel.dataset.rows !== said) { // an open list is left alone while nothing in it differs
      modelSel.dataset.rows = said;
      clear(modelSel).append(...rows.map(([value, words]) => h("option", { value, disabled: value === GEMINI && !geminiFound() }, words)));
    }
    const pick = pickOf(t.project);
    modelSel.value = pick === null || (pick === "" && !preset) ? STEP_CHOICE : pick;
    modelsLink.hidden = plat;
    if (!plat) modelsLink.href = modelsHref(t.project);
    return pick === GEMINI ? "Your pick" : preset === GEMINI && pick === null ? `${STEP_LABELS[step]}'s default` : "";
  }

  function updateControls() {
    const t = cur();
    paintStatus();
    root.hidden = !t;
    if (!t) return;
    paintNext(t);
    const plat = isPlat(t.project);
    const byWhom = paintModels(t, plat);
    const model = boxGoesTo(t);
    paintSends(t, model === GEMINI);
    const changedTo = switchedWords(t);
    switchLine.hidden = !changedTo;
    if (switchLine.textContent !== changedTo) switchLine.textContent = changedTo;
    const who = whoOf(model);
    const found = canAnswer(model);
    const none = !claudeFound() && !geminiFound();
    const missingNow = none || model !== GEMINI ? MISSING : GEMINI_MISSING;
    missing.hidden = claudeFound();
    missing.textContent = none ? "Claude Code was not found on this PC, so this panel cannot answer." : "Claude Code was not found on this PC. Gemini can answer Ask and Review.";
    const general = t.key === generalKey(t.project);
    const busyHere = projectRunning(t.project);
    // the project's own conversation is named by the project's title; its id stays in the title attribute
    const v = shell.viewCtx ? shell.viewCtx() : null;
    const title = general && !plat && v && v.project === t.project && v.data && v.data.title ? v.data.title : null;
    threadLabel.textContent = title || t.label;
    threadLabel.title = title ? `project ${t.project}` : general ? t.label : `${t.label} (${t.key})`;
    threadsBtn.hidden = plat;
    noteBtn.hidden = plat;
    routinesBtn.hidden = plat;
    const going = goingNext(t.project);
    routinesBtn.disabled = !claudeFound() || busyHere || going;
    ramify.el.hidden = plat;
    followLabel.hidden = plat;
    box.disabled = none;
    box.title = none ? MISSING : "";
    box.placeholder = `${plat ? "Ask the platform specialist" : general ? `Ask ${who} about this world` : `Ask ${who} about ${t.label}`}  ( / to write here)`;
    const r = runningT(t.project);
    const full = going || (!!r && !!next.of(t.project));
    relabel(sendBtn, r || going ? "Send next" : "Send");
    sendBtn.disabled = !found || full || !!(r && r.stopping);
    sendBtn.title = !found ? missingNow : full ? "One next message is held already: edit it, or remove it." : r ? "Held until the running turn ends, then sent" : "";
    newBtn.disabled = none || busyHere || t.busy;
    newBtn.title = none ? MISSING : t.running ? `${t.status.who} is answering in this conversation.` : busyHere ? BUSY_OTHER : "The next message starts a fresh session. Earlier turns stay in the world's file.";
    quick.hidden = !general || plat;
    for (const b of quickBtns) {
      b.disabled = none;
      b.title = none ? MISSING : "";
    }
    for (const b of modeBtns) b.setAttribute("aria-pressed", b.dataset.mode === t.mode ? "true" : "false");
    const m = MODES.find(([id]) => id === t.mode);
    const took = (mode) => (t.times && t.times[mode] ? ` Time: ${t.times[mode]}.` : "");
    modeLine.textContent = !m ? "" : model === GEMINI
      ? `${m[2]}${took(`${t.mode}-${GEMINI}`)} Sends the text listed below to Google. ${ALLOWANCE}`
      : `${byWhom && !changedTo ? `${byWhom} is Gemini, which ${geminiFound() ? "takes Ask and Review only" : "is not on this PC"}: Claude answers this. ` : ""}${m[2]}${took(t.mode)} Uses the Claude plan: no charge per turn.`;
    for (const b of t.msgs.querySelectorAll("button.rev-cl-opinion-ask")) {
      const other = b.dataset.who;
      b.hidden = !canAnswer(other);
      b.disabled = busyHere || t.busy;
      b.title = busyHere ? BUSY_OTHER : `A second opinion from ${whoOf(other)}, under this reply. It changes nothing.${took(`${OPINION}-${other}`)} ${other === GEMINI ? `${ALLOWANCE}${geminiProven() ? "" : ` ${UNPROVEN}`}` : "Uses the Claude plan: no charge per turn."}`;
    }
    proposalBar.hidden = !(t.proposal && !t.running);
    applyBtn.disabled = declineBtn.disabled = !claudeFound() || busyHere || t.busy;
    declineBtn.title = !claudeFound() ? MISSING : busyHere ? BUSY_OTHER : "";
    applyBtn.title = declineBtn.title || took("apply").trim();
    learnBar.hidden = !(t.learning && !t.running);
    learnText.textContent = t.learning || "";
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
    let lastMode = null;
    turns.forEach((turn, i) => {
      if (turn.role === "director") {
        lastMode = turn.mode;
        t.msgs.appendChild(directorNode(typeof turn.text === "string" ? turn.text : "", turn.mode));
      } else if (turn.role === "claude" || turn.role === GEMINI) {
        t.msgs.appendChild(withOpinions(t, turn, storedReplyNode(turn)));
        if (!isPlat(t.project) && Array.isArray(turn.changes)) {
          stored.add(i + 1);
          const box = h("div", { class: "rev-cl-changes" });
          for (const c of turn.changes) if (c && typeof c === "object" && c.item) box.appendChild(changeCard(t, c));
          if (!src && Array.isArray(turn.flags) && turn.flags.length) src = flagSource(t);
          doneSummary(t, turn, box, lastMode, src);
          if (box.firstChild) t.msgs.appendChild(box);
        }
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
    const other = turn.role === GEMINI ? "claude" : GEMINI;
    if (other === GEMINI && turn.from_notes) {
      el.appendChild(h("div", { class: "rev-cl-opinion-foot small muted" }, "Claude had your session notes before it here, so this reply does not go to Google."));
      return el;
    }
    const ask = button(`Ask ${whoOf(other)}${had.length ? " again" : ""}${other === GEMINI ? " (sends to Google)" : ""}`, { kind: "small ghost", onClick: () => secondOpinion(t, turn, el) });
    ask.classList.add("rev-cl-opinion-ask");
    ask.dataset.who = other;
    el.appendChild(h("div", { class: "rev-cl-opinion-foot" }, ask, other === GEMINI ? sendsBox(() => ({ t, reply: turn.at })).el : null));
    return el;
  }

  /** One press: the other model's opinion on a reply, written under it. What waits for an answer goes on waiting. */
  function secondOpinion(t, turn, el) {
    const other = turn.role === GEMINI ? "claude" : GEMINI;
    if (t.busy || projectRunning(t.project) || goingNext(t.project) || !canAnswer(other)) return;
    // Claude's: the model chosen for this conversation, never Gemini here
    const how = { ...asked(t, OPINION), model: other === GEMINI ? GEMINI : modelFor(t, "do"), of: turn.at, under: el };
    runTurn(t, "", OPINION, {}, how);
  }

  /** READY lines of a turn: each a button that opens that item's run panel at its Prepare step. */
  function readyRow(t, list) {
    const ready = Array.isArray(list) ? list.filter((r) => r && typeof r === "object") : [];
    if (!ready.length || isPlat(t.project) || !shell.viewCtx) return;
    const vctx = shell.viewCtx();
    const btns = ready.map((r) => readyButton(vctx, r)).filter(Boolean);
    if (btns.length) {
      t.msgs.appendChild(h("div", { class: "rev-cl-ready", attrs: { role: "group", "aria-label": "Runs Claude handed you" } },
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

  // ---- one turn
  async function send(textOverride) {
    const t = cur();
    const typed = textOverride === undefined;
    if (!t || t.busy) return;
    const model = typed ? boxGoesTo(t) : modelFor(t, t.mode);
    if (!canAnswer(model)) return;
    const message = (typed ? box.value : textOverride).trim();
    if (!message) return;
    const r = runningT(t.project);
    if (goingNext(t.project)) return; // it stays in the box: the held one goes first
    // while a turn runs, what he typed is held; a full hold or a turn on its way out leaves it in the box
    if (r && (!typed || r.stopping || !holdNext(t, message, true, model))) return;
    if (typed) box.value = "";
    t.draft = "";
    if (typed) t.typedFor = null;
    if (!r) await runTurn(t, message, t.mode, {}, { typed, ...asked(t), model });
  }

  /** Hold what he typed or pressed behind the running turn; false when a message is held already. */
  const holdNext = (t, text, typed = true, model = modelFor(t, t.mode)) => next.hold(t.project, { t, text, typed, overOffer: !t.running && !!(t.proposal || t.learning), ...asked(t), model });

  /** Whether exactly this message runs in project `p` now, or is held to go next. */
  const withClaude = (p, text) => [runningT(p), next.of(p)].some((x) => x && (x.asked || x.text) === text);

  /** How a message of `t` is asked in `mode`, as chosen now: the mode, the model and the page they look at. */
  const asked = (t, mode = t.mode) => ({ mode, model: modelFor(t, mode), choice: pickOf(t.project), focus: t.project === project && !isPlat(t.project) ? focus : null });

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
    meant(m.t, m.model, () => putText(m.text));
    updateControls();
  }

  /**
   * A typed message whose turn never started goes back into its box with its mode. When he is writing something else
   * there, that is left as it is and the message is held, for his press.
   */
  function giveBack(t, text, mode, { model, choice, focus: page }) {
    const here = t === cur();
    const old = here ? box.value : t.draft;
    if (old.trim()) {
      if (next.hold(t.project, { t, text, typed: true, mode, model, choice, focus: page }, "refused")) return;
      const at = [box.selectionStart, box.selectionEnd];
      if (here) {
        meant(t, model, () => { box.value = `${old}\n${text}`; }); // another is held already: after his words, the cursor where it was
        box.setSelectionRange(...at);
      } else t.draft = `${old}\n${text}`;
      return;
    }
    if (here) box.value = text;
    else t.draft = text;
    t.mode = mode;
    setPick(t.project, choice);
    t.typedFor = model;
    updateControls();
  }

  /** A change as a card: the item (its link), each field before (struck) and after, Discuss, Review ramifications. */
  function changeCard(t, c) {
    const fields = Array.isArray(c.fields) ? c.fields.filter((f) => f && typeof f === "object") : [];
    const label = c.label || itemLabel(c.item);
    const val = (v) => (v === "" || v === null || v === undefined ? "(empty)" : String(v));
    return h("div", { class: "rev-cl-change", dataset: { item: c.item || "" } },
      h("div", { class: "rev-cl-change-head" },
        c.link
          ? h("a", { class: "rev-cl-change-label", href: c.link, title: "Open the item" }, label)
          : h("span", { class: "rev-cl-change-label" }, label),
        h("span", { class: "spacer" }),
        c.item && !isPlat(t.project) ? button("Discuss", { kind: "small ghost", onClick: () => discuss(c.item, label) }) : null),
      fields.length
        ? h("ul", { class: "rev-cl-fields" }, fields.map((f) =>
            h("li", {},
              h("span", { class: "rev-cl-field" }, f.field),
              h("span", { class: "rev-cl-diff" },
                h("del", { class: "rev-cl-before" }, val(f.before)),
                h("span", { class: "rev-cl-arrow", attrs: { "aria-label": "becomes" } }, "\u2192"),
                h("span", { class: "rev-cl-after" }, val(f.after))))))
        : h("div", { class: "small faint" }, "no field differs"),
      c.item && !isPlat(t.project)
        ? h("div", { class: "rev-cl-change-foot" },
            button("Review ramifications", { kind: "small ghost", title: "Claude reviews what this change touches, in the item's discussion", onClick: () => startRamify(c.item, label, { note: changeNote(label, fields), fields }) }))
        : null);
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
        host.appendChild(h("div", { class: "small faint" }, `${id}: no longer open`));
        continue;
      }
      if (f.state !== "open" && f.state !== "task") {
        host.appendChild(h("div", { class: "small faint" }, h("span", { class: "mono" }, f.id), ` on ${itemLabel(f.item || "project")}: ${f.text || ""} (${f.state})`));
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
        h("div", { class: "small" }, h("span", { class: "mono" }, f.id), ` on ${label}: `, f.text || ""),
        f.cause ? h("div", { class: "small faint" }, f.cause) : null,
        h("div", { class: "row wrap" },
          button("Address", { kind: "small", onClick: () => discuss(item, label, { mode: "revise", text: f.text || "" }) }),
          states.includes("task") && f.state !== "task" ? button("Make it a task", { kind: "small", onClick: () => set("task") }) : null,
          states.includes("ignored")
            ? button("Ignore", {
                kind: "small ghost",
                onClick: async () => {
                  const note = await promptNote(`Ignore ${f.id}`);
                  if (note !== null) set("ignored", note);
                },
              })
            : null,
          out));
      host.appendChild(row);
    }
  }

  const flagSource = (t) => Promise.all([api.affected(t.project), api.model(t.project)]);

  /** The closing list of a turn: what changed, the flags filed, how many entries are newly out of date. */
  function doneSummary(t, ev, host, mode, src) {
    const changes = Array.isArray(ev.changes) ? ev.changes.filter((c) => c && typeof c === "object") : [];
    const flags = Array.isArray(ev.flags) ? ev.flags.filter((x) => typeof x === "string") : [];
    const affected = typeof ev.affected === "number" ? ev.affected : null;
    if (!changes.length && !flags.length && !affected) {
      if (ev.affected === null && ev.changed) host.appendChild(lineNode("quiet", "What is out of date could not be measured after this turn."));
      return;
    }
    const sum = h("div", { class: "rev-cl-summary", attrs: { role: "status" } },
      h("div", { class: "rev-cl-summary-head small" }, "What changed"));
    if (changes.length) {
      sum.appendChild(h("ul", { class: "rev-cl-summary-list" }, changes.map((c) =>
        h("li", { class: "small" }, c.link ? h("a", { href: c.link }, c.label || itemLabel(c.item)) : c.label || itemLabel(c.item),
          ` (${plural(Array.isArray(c.fields) ? c.fields.length : 0, "field", "fields")})`))));
    } else if (ev.changed) {
      sum.appendChild(h("div", { class: "small" }, "The model changed."));
    }
    if (affected) {
      sum.appendChild(h("div", { class: "small" }, `${plural(affected, "entry is", "entries are")} newly out of date. `,
        h("a", { href: `#/p/${encodeURIComponent(t.project)}/f` }, "See it on the strip")));
    } else if (affected === null && ev.changed) {
      sum.appendChild(h("div", { class: "small faint" }, "What is out of date could not be measured."));
    }
    if (flags.length) {
      const fhost = h("div", { class: "rev-cl-flags" }, h("div", { class: "small" }, `${plural(flags.length, "flag", "flags")} filed`));
      sum.appendChild(fhost);
      flagRows(t, flags, fhost, src);
    }
    if (ev.changed && changes.length && mode !== "ramify") {
      const note = changeNote(changes.length === 1 ? changes[0].label : `${changes.length} changes`, changes.flatMap((c) => (Array.isArray(c.fields) ? c.fields : [])));
      sum.appendChild(h("div", {}, button("Review ramifications of these changes", { kind: "small ghost", onClick: () => startRamify(t.key, t.label, { note }) })));
    }
    host.appendChild(sum);
  }

  /**
   * One turn. `extra`: for mode "ramify", {change} or {note} (the server writes the director line; `message` is only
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
    if (mode !== "ramify" && who === "Claude" && !opinion) t.learning = null; // a later claude turn replaces a waiting learning
    if (t.readNote) {
      t.readNote.remove();
      t.readNote = null;
    }
    if (!how.auto && !opinion) t.stick = true;
    if (!opinion) addToList(t, directorNode(message, mode));

    const steps = stepsFold();
    let whoEl = whoNode(how.model || "claude", how.model, opinion);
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
    const cards = new Map(); // item -> card
    const navMark = shell.navMark ? shell.navMark() : 0;
    let followed = false;
    let doneEv = null;

    const body = opinion
      ? { ...(isPlat(t.project) ? { thread: PLATFORM_KEY } : { project: t.project, thread: t.key }), mode, of: how.of }
      : isPlat(t.project)
      ? { thread: PLATFORM_KEY, mode, message }
      : mode === "ramify"
        ? { project: t.project, thread: t.key, mode, ...extra }
        : { project: t.project, thread: t.key, mode, message };
    if (how.model) body.model = how.model;
    if (how.focus) body.focus = how.focus;

    t.running = true;
    t.asked = message;
    t.status = statusLine(t);
    t.status.who = who;
    t.stopping = false;
    t.ctrl = new AbortController();
    updateControls();

    const onEvent = (ev) => {
      begun = true;
      switch (ev.type) {
        case "session":
          doing("Thinking"); // the server keeps the session itself
          if (typeof ev.model === "string" && ev.model && who === "Claude") {
            const named = whoNode("claude", ev.model, opinion);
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
            run = { text: "", el: h("div", { class: "rev-cl-run" }), state: { blocks: [] } };
            add(run.el);
          }
          run.text += ev.delta;
          renderRich(run.el, run.text, run.state);
          follow(t);
          break;
        case "tool":
        case "denied":
          // tool activity folds into the turn's one disclosure (a tool line is sent when it starts, so not "ran")
          run = null;
          doing(ev.says);
          if (!steps.el.parentNode) add(steps.el);
          steps.add(ev.type, ev.summary || ev.name || "");
          follow(t); // the fold shows itself with its first step
          break;
        case "change": {
          if (!ev.item) break;
          const card = changeCard(t, ev);
          const old = cards.get(ev.item);
          if (old) old.replaceWith(card);
          else {
            if (!changesBox.parentNode) addToList(t, changesBox);
            changesBox.appendChild(card);
          }
          cards.set(ev.item, card);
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
          if (ev.ok === false) {
            steps.fail();
            line("red", "The turn ended with an error.");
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
      t.running = false;
      t.ctrl = null;
      t.status.el.remove();
      t.status = null;
      if (doneEv && !isPlat(t.project)) {
        doneSummary(t, doneEv, changesBox, mode);
        if (changesBox.firstChild && !changesBox.parentNode) addToList(t, changesBox);
      }
      if (!changesBox.firstChild) t.extras = t.extras.filter((x) => x !== extraRec);
      follow(t);
      let drawn = null;
      if (!destroyed) {
        if (halted) next.halt(t.project, halted);
        if (refused) giveBack(t, message, mode, how);
        updateControls();
        drawn = reread(t);
      }
      try {
        Promise.resolve(shell.onTurnDone()).catch(() => {});
      } catch {
        // the shell is gone; nothing to tell
      }
      // the panel's "Review ramifications" wish: a turn that changed the model is reviewed in the same thread
      const changes = doneEv && Array.isArray(doneEv.changes) ? doneEv.changes : [];
      if (!destroyed && !halted && doneEv.changed && changes.length && ["revise", "apply", "do"].includes(mode) && !isPlat(t.project) && ramify.checked()) {
        const note = changeNote(changes.length === 1 ? changes[0].label : `${changes.length} changes`, changes.flatMap((c) => (Array.isArray(c.fields) ? c.fields : [])));
        // the review belongs to this turn, so the next message goes after it
        setTimeout(() => {
          if (reviewIn(t, { note }) !== "started") next.next(t.project);
        }, 0);
      } else if (drawn && !halted) drawn.then(() => next.next(t.project));
    }
  }

  /** The review he pressed for: opens the item's discussion, then runs there. -> "started", or why it did not start. */
  function startRamify(item, label, what = {}) {
    if (destroyed || !project || isPlat(project)) return "There is no project open.";
    const no = noReview(project);
    if (no) return no;
    if (shell.setDock) shell.setDock(true);
    if (item !== (openKey.get(project) || generalKey(project))) {
      leave();
      show(item, label || undefined);
    }
    return reviewIn(cur(), what, false);
  }

  /** The review a ticked box asks for after a save: in the item's discussion, which is not opened. */
  function ramifySaved(item, what) {
    if (destroyed || !project || isPlat(project)) return "There is no project open.";
    return reviewIn(getT(project, item, item === GENERAL ? undefined : itemLabel(item)), what);
  }

  /** The world consistency read: Gemini, in the world's general conversation, which is not opened. `done(refused)` once it has
   *  ended: why the desk refused it, or null. -> "started", or why it did not start. */
  function checkWorld(done) {
    if (destroyed || !project || isPlat(project)) return "There is no world open.";
    if (!geminiFound()) return GEMINI_MISSING;
    const r = runningT(project);
    if (r) return `${r.status.who} is answering in ${threadName(r)}. Wait until it ends, or press Stop there.`;
    const t = getT(project, GENERAL);
    if (t.busy || goingNext(project)) return "The conversation is busy. Try again in a moment.";
    runTurn(t, CHECK_TEXT, CHECK, {}, { model: GEMINI, choice: pickOf(project), focus: null, auto: true }).finally(() => done(t.notice));
    return "started";
  }

  function noReview(p) {
    if (!claudeFound()) return MISSING;
    const r = runningT(p);
    return r ? `${r.status.who} is answering in ${threadName(r)}; the review was not started.` : null;
  }

  /**
   * A ramifications review in the conversation `t`: {change: id, fields} (a save's change) or {note}. By itself it
   * opens nothing: the status line says where it runs. -> "started", or a sentence saying why it did not start.
   */
  function reviewIn(t, { change, fields, note }, auto = true) {
    const no = destroyed ? "The page is closing." : noReview(t.project);
    if (no) return no;
    if (t.busy) return "The conversation is busy.";
    const words = change ? fieldsText(fields) : `'${String(note || "").replace(/['"]/g, "")}'`;
    runTurn(t, `Review the ramifications of this change: ${words}`, "ramify", change ? { change } : { note }, { ...asked(t, "ramify"), auto });
    return "started";
  }

  /** A routine: the project's general conversation, a Do turn whose message is exactly "Run the routine <name>." */
  function runRoutineHere(name) {
    if (!project || isPlat(project) || !claudeFound() || projectRunning(project) || goingNext(project)) return;
    if ((openKey.get(project) || GENERAL) !== GENERAL) {
      leave();
      show(GENERAL);
    }
    const t = cur();
    if (!t || t.busy) return;
    t.mode = "do";
    updateControls();
    runTurn(t, routineMessage(name), "do");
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
    if (!t || !t.proposal || t.running || t.busy || !claudeFound() || projectRunning(t.project)) return;
    focusBox(); // the bar goes away under the button
    runTurn(t, APPLY_TEXT, "apply");
  }

  async function declineProposal() {
    const t = cur();
    if (!t || !t.proposal || t.running || t.busy || !claudeFound() || projectRunning(t.project)) return;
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
      title: `Note a learning (${t.label})`,
      body: [area, h("label", { class: "small row" }, plat, " Also send it to the platform's inbox"), problem],
      actions: [{ label: "Cancel", kind: "ghost" }, { label: "Note it", kind: "primary", onClick: (close) => save(close) }],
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
        actions: [{ label: "Cancel", kind: "ghost" }, { label: "Ignore", kind: "primary", onClick: (close) => { answer = input.value.trim(); close(); } }],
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
  async function newConversation() {
    const t = cur();
    if (!t || t.busy || !(claudeFound() || geminiFound()) || projectRunning(t.project)) return;
    t.busy = true;
    t.notice = null;
    updateControls();
    try {
      await io.reset(t);
      t.extras = []; // the earlier turns leave the shown list, and what they changed with them
    } catch (e) {
      t.notice = errorText(e);
    }
    t.busy = false;
    if (destroyed) return;
    t.stick = true;
    afterHeadWrite(t, await load(t));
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
        h("span", { class: "rev-cl-thread-label truncate", title: x.key === GENERAL ? "" : x.key }, x.label || (x.key === GENERAL ? GENERAL_LABEL : x.key)),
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
    if (!cur() || !(claudeFound() || geminiFound())) return;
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
  function discuss(key, label, { mode, text, send: sendNow = false } = {}) {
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
    updateControls();
    if (typeof text === "string" && text) {
      if (sendNow && withClaude(t.project, text)) return void toast("That is asked already: it runs now, or goes next.", "info"); // a second press
      if (sendNow && canAnswer(modelFor(t, t.mode)) && !t.busy && !goingNext(t.project)) {
        const r = runningT(t.project);
        if (!r) {
          send(text);
          return true;
        }
        if (!r.stopping && holdNext(t, text, false)) return true;
      }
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
    retitle: () => updateControls(),
    setFocus(f) {
      focus = f || null;
      if (cur()) updateControls(); // the general conversation is answered by the step on screen
    },
    discuss,
    ramify: startRamify,
    ramifySaved,
    checkWorld,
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
