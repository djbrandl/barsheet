// barsheet: the Claude panel in the right dock.
// One thread is shown at a time: the general conversation ("project") or one item's discussion ("<kind>:<id>").
// The server keeps every thread in the project and the session to resume; the page reads a thread's turns when it is
// opened and after each turn, and keeps nothing in storage but the model choice. A turn that is still running for
// another thread or project keeps writing into its own transcript. Claude's text is turned into DOM nodes by a small
// safe renderer: nothing from the stream or the stored turns is ever parsed as HTML.

import { api } from "./api.js";
import { h, clear, button, spinner, errorText, fmt, modal, toast } from "./ui.js";
import { itemLabel, ramifyToggle } from "./form.js";
import { readyButton } from "./runs.js";
import { openRoutines, routineMessage } from "./routines.js";

const MODEL_KEY = "film-desk.model";
const FOLLOW_KEY = "film-desk.follow";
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
const BUSY_OTHER = "A turn is still running in another conversation of this project.";
const REREAD_MS = 1500;
// [mode, chip, what it does]; the order of the chips
const MODES = [
  ["ask", "Ask", "Answers. Changes nothing."],
  ["review", "Review", "Reports facts against the plan and the rules. Changes nothing."],
  ["revise", "Revise", "Makes a new version for your verdict, or proposes the change for you to accept."],
  ["do", "Do", "May take the free steps."],
];
const MODE_TAG = { ask: "Ask", review: "Review", revise: "Revise", do: "Do", apply: "Apply", decline: "Do not apply", ramify: "Ramifications" };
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

/** A stored claude turn: its text, the tools it used and was refused, and how it ended when that was not "done". */
function storedClaudeNode(turn) {
  const el = h("div", { class: "rev-cl-msg claude" }, h("div", { class: "rev-cl-who" }, "Claude"));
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

  const claudeFound = () => !!(shell.health && shell.health.claude && shell.health.claude.found);
  const tid = (p, key) => `${p}\n${key}`;

  // ---- fixed parts
  const models = (shell.health && shell.health.models) || [""];
  const modelSel = h("select", { class: "select rev-cl-model" },
    models.map((m) => h("option", { value: m }, m === "" ? "account default" : m)));
  const savedModel = store("get", MODEL_KEY);
  if (savedModel !== null && models.includes(savedModel)) modelSel.value = savedModel;
  modelSel.addEventListener("change", () => store("set", MODEL_KEY, modelSel.value));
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
  const box = h("textarea", { class: "textarea rev-cl-box", rows: 3, attrs: { "aria-label": "Message to Claude" } });

  // the overflow menu: the model choice, Routines, Note a learning, Hide
  const moreSummary = h("summary", { class: "btn small ghost", attrs: { "aria-label": "More: model, routines, note a learning, hide" } }, "More");
  const more = h("details", { class: "rev-cl-more" }, moreSummary,
    h("div", { class: "rev-cl-menu", attrs: { role: "group", "aria-label": "More" } },
      h("label", { class: "rev-cl-menu-field" }, h("span", { class: "small muted" }, "Model"), modelSel),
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
  // Send, or Stop while any turn of this project runs (shown from any of its threads; it stops that turn)
  const sendBtn = button("Send", {
    kind: "primary",
    onClick: () => {
      const r = runningT(project);
      if (r) stop(r);
      else send();
    },
  });

  box.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      if (!runningT(project)) send();
    }
  });

  const busyName = h("span", { class: "truncate" });
  const busyJump = button("Go to it", {
    kind: "small ghost",
    onClick: () => {
      const r = runningT(project);
      if (!r || r === cur()) return;
      leave();
      show(r.key, r.label);
      focusBox();
    },
  });
  const busyLine = h("div", { class: "rev-cl-busy", hidden: true, attrs: { role: "status" } }, busyName, busyJump);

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

  const quickBtns = QUICK_PROMPTS.map((q) => button(q, { kind: "small", onClick: () => prefill(q) }));
  const quick = h("div", { class: "rev-cl-quick" }, quickBtns);
  const root = h("div", { class: "rev-cl", hidden: true },
    h("div", { class: "rev-cl-head" },
      h("h2", { class: "rev-cl-title" }, "Claude"),
      threadLabel,
      h("span", { class: "spacer" }),
      threadsBtn,
      newBtn,
      more),
    h("div", { class: "rev-cl-missing banner amber", hidden: claudeFound() }, "Claude Code was not found on this PC, so this panel cannot answer."),
    slot,
    proposalBar,
    learnBar,
    quick,
    h("div", { class: "rev-cl-modes" },
      h("div", { class: "rev-cl-modebar" },
        h("div", { class: "rev-cl-chips", attrs: { role: "group", "aria-label": "Mode" } }, modeBtns),
        h("span", { class: "spacer" }),
        h("span", { class: "rev-cl-opts" }, followLabel, ramify.el)),
      modeLine),
    busyLine,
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

  // ---- transcripts
  function makeTranscript(p, key, label) {
    const general = key === generalKey(p);
    const t = {
      project: p,
      key,
      label: label || (isPlat(p) ? PLATFORM_LABEL : general ? GENERAL_LABEL : key),
      mode: general ? "do" : "ask",
      msgs: h("div", { class: "rev-cl-msgs", attrs: { "aria-live": "polite" } }),
      hint: h("p", { class: "rev-cl-hint" }, isPlat(p) ? HINT_PLATFORM : HINT_PROJECT),
      running: false,
      ctrl: null,
      stopping: false,
      busy: false, // a reset, a decline or a learning answer is out
      stick: true,
      top: 0,
      draft: "",
      proposal: false,
      learning: null, // the waiting PROPOSED LEARNING's text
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

  function updateControls() {
    const t = cur();
    const found = claudeFound();
    root.hidden = !t;
    if (!t) return;
    const plat = isPlat(t.project);
    const general = t.key === generalKey(t.project);
    const busyHere = projectRunning(t.project);
    const otherRunning = busyHere && !t.running;
    // the project's own conversation is named by the project's title; its id stays in the title attribute
    const v = shell.viewCtx ? shell.viewCtx() : null;
    const title = general && !plat && v && v.project === t.project && v.data && v.data.title ? v.data.title : null;
    threadLabel.textContent = title || t.label;
    threadLabel.title = title ? `project ${t.project}` : general ? t.label : `${t.label} (${t.key})`;
    threadsBtn.hidden = plat;
    noteBtn.hidden = plat;
    routinesBtn.hidden = plat;
    routinesBtn.disabled = !found || busyHere;
    ramify.el.hidden = plat;
    followLabel.hidden = plat;
    box.disabled = !found;
    box.title = found ? "" : MISSING;
    box.placeholder = `${plat ? "Ask the platform specialist" : general ? "Ask Claude about this world" : `Ask Claude about ${t.label}`}  ( / to write here)`;
    const r = runningT(t.project);
    sendBtn.textContent = r ? "Stop" : "Send";
    sendBtn.disabled = !found || !!(r && r.stopping);
    sendBtn.title = !found ? MISSING : otherRunning ? `Stops the turn running in ${r.label}` : "";
    busyLine.hidden = !otherRunning;
    busyName.textContent = otherRunning ? `Claude is answering in ${r.label}.` : "";
    newBtn.disabled = !found || busyHere || t.busy;
    newBtn.title = !found ? MISSING : t.running ? "Claude is answering in this conversation." : busyHere ? BUSY_OTHER : "The next message starts a fresh session. Earlier turns stay in the world's file.";
    quick.hidden = !general || plat;
    for (const b of quickBtns) {
      b.disabled = !found;
      b.title = found ? "" : MISSING;
    }
    for (const b of modeBtns) b.setAttribute("aria-pressed", b.dataset.mode === t.mode ? "true" : "false");
    const m = MODES.find(([id]) => id === t.mode);
    modeLine.textContent = m ? m[2] : "";
    proposalBar.hidden = !(t.proposal && !t.running);
    applyBtn.disabled = declineBtn.disabled = !found || busyHere || t.busy;
    applyBtn.title = declineBtn.title = !found ? MISSING : busyHere ? BUSY_OTHER : "";
    learnBar.hidden = !(t.learning && !t.running);
    learnText.textContent = t.learning || "";
    for (const b of learnBtns) {
      b.hidden = plat && b.dataset.action === "keep"; // the platform thread has no project to keep it in
      b.disabled = t.busy || t.running;
    }
  }

  function setMode(id) {
    const t = cur();
    if (!t || !MODES.some(([m]) => m === id)) return;
    t.mode = id;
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
    if (last && last.role === "claude") for (const x of t.extras) if (x.at === null) x.at = turns.length;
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
      } else if (turn.role === "claude") {
        t.msgs.appendChild(storedClaudeNode(turn));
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
    if (!t || t.running || t.busy || !claudeFound() || projectRunning(t.project)) return;
    const message = (textOverride !== undefined ? textOverride : box.value).trim();
    if (!message) return;
    if (textOverride === undefined) box.value = "";
    t.draft = "";
    await runTurn(t, message, t.mode);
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
   * what this page shows until the reread).
   */
  async function runTurn(t, message, mode, extra = {}) {
    t.notice = null;
    t.loadSeq++; // a read still out would draw over this turn: drop it
    t.proposal = false; // any director turn closes a waiting proposal
    if (mode !== "ramify") t.learning = null; // a later claude turn replaces a waiting learning
    if (t.readNote) {
      t.readNote.remove();
      t.readNote = null;
    }
    t.stick = true;
    addToList(t, directorNode(message, mode));

    const working = h("div", { class: "rev-cl-working muted small" }, spinner(), " working");
    const steps = stepsFold();
    const msgEl = h("div", { class: "rev-cl-msg claude" }, h("div", { class: "rev-cl-who" }, "Claude"), working);
    addToList(t, msgEl);
    const add = (node) => {
      msgEl.insertBefore(node, working);
      follow(t);
    };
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

    const body = isPlat(t.project)
      ? { thread: PLATFORM_KEY, mode, message }
      : mode === "ramify"
        ? { project: t.project, thread: t.key, mode, ...extra }
        : { project: t.project, thread: t.key, mode, message };
    if (modelSel.value !== "") body.model = modelSel.value;
    if (focus && t.project === project && !isPlat(t.project)) body.focus = focus;

    t.running = true;
    t.stopping = false;
    t.ctrl = new AbortController();
    updateControls();

    const onEvent = (ev) => {
      switch (ev.type) {
        case "text":
          if (typeof ev.delta !== "string" || !ev.delta) break;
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
          if (!steps.el.parentNode) add(steps.el);
          steps.add(ev.type, ev.summary || ev.name || "");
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
          t.notice = typeof ev.message === "string" && ev.message ? ev.message : "Claude could not answer.";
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
          break; // "session": the server keeps it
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
      }
    } finally {
      working.remove();
      t.running = false;
      t.ctrl = null;
      if (doneEv && !isPlat(t.project)) {
        doneSummary(t, doneEv, changesBox, mode);
        if (changesBox.firstChild && !changesBox.parentNode) addToList(t, changesBox);
      }
      if (!changesBox.firstChild) t.extras = t.extras.filter((x) => x !== extraRec);
      follow(t);
      if (!destroyed) {
        updateControls();
        reread(t);
      }
      try {
        Promise.resolve(shell.onTurnDone()).catch(() => {});
      } catch {
        // the shell is gone; nothing to tell
      }
      // the panel's "Review ramifications" wish: a turn that changed the model is reviewed in the same thread
      const changes = doneEv && Array.isArray(doneEv.changes) ? doneEv.changes : [];
      if (!destroyed && doneEv && doneEv.changed && changes.length && ["revise", "apply", "do"].includes(mode) && !isPlat(t.project) && ramify.checked()) {
        const note = changeNote(changes.length === 1 ? changes[0].label : `${changes.length} changes`, changes.flatMap((c) => (Array.isArray(c.fields) ? c.fields : [])));
        setTimeout(() => startRamify(t.key, t.label, { note }), 0);
      }
    }
  }

  /**
   * A ramifications review in `item`'s discussion: {change: id, fields} (a save's change) or {note}. Opens that
   * thread without taking focus. Resolves "started", or a sentence saying why it did not start.
   */
  function startRamify(item, label, { change, fields, note } = {}) {
    if (destroyed || !project || isPlat(project)) return "There is no project open.";
    if (!claudeFound()) return MISSING;
    const r = runningT(project);
    if (r) return `Claude is answering in ${r.label}; the review was not started.`;
    if (shell.setDock) shell.setDock(true);
    if (item !== (openKey.get(project) || generalKey(project))) {
      leave();
      show(item, label || undefined);
    }
    const t = cur();
    if (!t || t.busy) return "The conversation is busy.";
    const words = change
      ? `Review the ramifications of this change: ${fieldsText(fields)}`
      : `Review the ramifications of this change: '${String(note || "").replace(/['"]/g, "")}'`;
    runTurn(t, words, "ramify", change ? { change } : { note });
    return "started";
  }

  /** A routine: the project's general conversation, a Do turn whose message is exactly "Run the routine <name>." */
  function runRoutineHere(name) {
    if (!project || isPlat(project) || !claudeFound() || projectRunning(project)) return;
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

  /** Stop the running turn `t` (the shown thread's, or another thread's of the same project). */
  function stop(t) {
    if (!t || !t.running || t.stopping) return;
    t.stopping = true;
    if (t.ctrl) t.ctrl.abort();
    io.stop(t).catch(() => {});
    updateControls();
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
    if (cur() === t) focusBox();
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
    if (cur() === t) focusBox(); // the bar goes away under the button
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
  }

  // ---- the thread's head
  async function newConversation() {
    const t = cur();
    if (!t || t.busy || !claudeFound() || projectRunning(t.project)) return;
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
    if (!cur() || !claudeFound()) return;
    putText(text);
  }

  /** Prefill the box. Typed text is never lost: a prefill goes on its own line before it, the cursor after the prefill. */
  function putText(text) {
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

  /** Open a thread of the open project; select `mode`; prefill `text`, or send it with `send`. */
  function discuss(key, label, { mode, text, send: sendNow = false } = {}) {
    if (!project || typeof key !== "string" || !key) return;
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
      if (sendNow && claudeFound() && !t.running && !t.busy && !projectRunning(t.project)) {
        send(text);
        return;
      }
      putText(text);
      return;
    }
    focusBox();
  }

  updateControls();

  return {
    setProject,
    /** The project's data arrived or changed: the header names the project by its title. */
    retitle: () => updateControls(),
    setFocus(f) {
      focus = f || null;
    },
    discuss,
    ramify: startRamify,
    focusComposer: focusBox,
    threadsChanged,
    destroy() {
      destroyed = true;
      for (const t of transcripts.values()) if (t.ctrl) t.ctrl.abort();
      root.remove();
    },
  };
}
