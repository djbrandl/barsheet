// barsheet: Claude at work, said on the page itself. One line under the path says what is being done, for how long and what
// comes after it, with its Stop; a question of Claude's stands there with a press for each answer; when it is done, what it
// did. claude.js holds the turn and says here what there is to show. Also: a message the desk sends, and a change a turn
// made, in plain words.

import { act, byAi } from "./icons.js";
import { h, add, clear, button, spinner } from "./ui.js";
import { fieldOf } from "./kinds.js";
import { inWords, titleOf, told, known } from "./names.js";
import { MODELS, sizeWords } from "./words.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);
const low = (s) => (s ? s[0].toLowerCase() + s.slice(1) : s);

// ----------------------------------------------------------------------------- the line
/**
 * What there is to show, or null: {is: "going", what, doing, then, time, stopping, onStop} | {is: "asks", text, answers, onAnswer(words),
 * onOwn, onClose} | {is: "ended", words, bad, acts: [node], onClose}. Drawn again only when it differs; the time runs by itself.
 */
export function showWork(x) {
  const el = document.getElementById("work");
  if (!el) return;
  const sig = x ? JSON.stringify([x.is, x.key, x.what, x.doing, x.then, x.text, x.answers, x.words, x.bad, !!x.stopping, arr(x.acts).map((a) => a.textContent)]) : "";
  if (el.dataset.sig !== sig) {
    const held = el.contains(document.activeElement) ? document.activeElement.textContent : null;
    el.dataset.sig = sig;
    clear(el);
    el.hidden = !x;
    el.className = x ? x.is : "";
    if (x) add(el, x.is === "going" ? going(x) : x.is === "asks" ? asks(x) : ended(x));
    const again = held && [...el.querySelectorAll("button")].find((b) => b.textContent === held);
    if (again) again.focus({ preventScroll: true });
  }
  const time = x && el.querySelector(".work-time");
  if (time && time.textContent !== x.time) time.textContent = x.time;
}

function going(x) {
  const mark = spinner();
  mark.removeAttribute("role");
  mark.setAttribute("aria-hidden", "true");
  const stop = button(act("stop", x.stopping ? "Stopping..." : "Stop"), { small: true, onClick: x.onStop });
  stop.disabled = !!x.stopping;
  return [mark, h("div", { class: "work-words", attrs: { role: "status" } }, h("b", {}, x.what), x.doing ? h("span", { class: "muted" }, ` ${x.doing}.`) : null, x.then ? h("span", { class: "muted" }, ` ${x.then}`) : null),
    h("span", { class: "work-time", attrs: { "aria-hidden": "true" } }), stop];
}

function asks(x) {
  return [h("div", { class: "work-words", attrs: { role: "status" } }, h("b", {}, `${x.who} asks: `), told(x.text)),
    h("div", { class: "work-answers" }, arr(x.answers).map((a, i) => button(byAi(told(a)), { small: true, kind: i ? "" : "primary", onClick: () => x.onAnswer(a) })),
      button(byAi(act("accept", "You decide")), { small: true, title: `${x.who} takes what it thinks fits best, and goes on`, onClick: () => x.onAnswer("You decide: take what you think fits best, and go on.") }), button(act("ask", "Answer in my own words"), { small: true, onClick: x.onOwn }), button(act("cancel", "Close"), { kind: "ghost small", onClick: x.onClose }))];
}

const ended = (x) => [h("div", { class: `work-words${x.bad ? " warn" : ""}`, attrs: { role: "status" } }, x.words), arr(x.acts), button(act("cancel", "Close"), { kind: "ghost small", onClick: x.onClose })];

// ----------------------------------------------------------------------------- a message the desk sends, in words
// a routine: what the director asked for, and what Claude is doing; %: what it is for
const ROUTINES = {
  "story-from-idea": ["Write the idea", "writing the idea"],
  "script-from-story": ["Write the script", "writing the script"],
  "script-to-scenes": ["Cut the script into scenes", "cutting the script into scenes"],
  "beats-from-script": ["Write the beats of %", "writing the beats of %"],
  "plan-from-beats": ["Plan the shots of %", "planning the shots of %"],
  "assets-from-script": ["List the cast and the places", "listing the cast and the places"],
  "scenes-to-prompt": ["Set up the take of %, with its prompt", "setting up the take of % and its prompt"],
  "asset-pictures": ["Write what the pictures of % show", "writing what the pictures of % show"],
  "cast-designs": ["Propose six designs of %", "thinking up six designs of %"],
  "krea-prompt": ["Write the prompt of %", "writing the prompt of %"],
  "style-words": ["Put the style % into words", "putting the style % into words"],
  "sound-for-a-scene": ["Set up the sound of %", "setting up the sound of %"],
  "continuity-from-script": ["Write what carries on from scene to scene", "writing what carries on from scene to scene"],
  "story-from-reference": ["Write an idea from the clip", "writing an idea from the clip"],
};
const nameFor = (id) => {
  const key = [`scene:${id}`, `job:${id}`, `library:${id}`].find((k) => known(k));
  return key ? inWords(key) : id.replace(/^(cast|location|prop):/, "");
};

/** [what was asked, what Claude does meanwhile] for a message the desk wrote itself; null for one of the director's own. */
export function askedFor(message, mode = "do") {
  if (mode === "ramify") return ["What else does my change touch?", "looking at what else your change touches"];
  if (mode === "polish") return [told(String(message).split("\n")[0]), "reading your prompt"];
  const text = String(message || "").trim();
  let m = /^(?:Draft|Run) the routine ([\w-]+)(?: for (.+))?\.$/.exec(text);
  if (m && ROUTINES[m[1]]) return ROUTINES[m[1]].map((x) => x.replace("%", m[2] ? nameFor(m[2]) : "it"));
  if (m) return [cap(m[1].replace(/-/g, " ")), `at work on ${m[1].replace(/-/g, " ")}`];
  m = [...text.matchAll(/^Write a new version of the prompt of job ([\w-]+)/gm)];
  if (m.length) {
    const runs = m.map((x) => inWords(`job:${x[1]}`));
    const first = /has no prompt in use/.test(text);
    const settings = /Then choose the .* settings/.test(text);
    const own = /In my words: "([\s\S]*?)"\n/.exec(text);
    return [`${first ? "Write" : "Rewrite"} the prompt of ${runs.join(" and ")}${settings ? ", and choose its settings" : ""}.${own ? ` ${own[1]}` : ""}`.replace(/\.$/, own ? "." : ""), `${first ? "writing" : "rewriting"} the prompt of ${runs.join(" and ")}`];
  }
  m = REHEARSED.exec(text);
  if (m) return [`Change what I saw in ${inWords(`take:${m[2]}/${m[1]}`)}. ${m[3].trim()}`, `changing what you saw in ${inWords(`job:${m[2]}`)}`];
  if (/^Redraft what is out of date in /.test(text)) return ["Bring what is out of date up to date", "bringing what is out of date up to date"];
  return null;
}

/** What the director says of a rehearsal's version (views/take.js, tellRehearsal). */
const REHEARSED = /^I watched take (\d+) of job ([\w-]+), the H3 rehearsal of job [\w-]+\. ([^\n]*)/;

/** Whether a message has Claude write the prompt of this take. */
export const writesPrompt = (message, job) => {
  const text = String(message || "");
  return new RegExp(`prompt of job ${job.id.replace(/[^\w-]/g, "")}\\b`).test(text) || text === `Draft the routine scenes-to-prompt for ${job.scene}.`;
};

// ----------------------------------------------------------------------------- what a turn changed, in words
const TEXT = { story: "the idea", script: "the script", song: "the song brief", beats: "the beats", plan: "the shot plan", prompt: "the prompt", stills: "the shot pictures", previs: "the pre-vis", blockout: "the blockout", refs: "the style pictures" };
const HIDE = /^(grade|package|images|audio|order|film|track|motion\..*|keyframe_candidate|h3\.(continuity|segments.*|stage|seed|mode)|state|tags|sha1|key|kind|route|on_ladder)$/;
/** A field of a thing as the page beside it calls it, inside a sentence: "camera position". */
const labelOf = (kind, key) => {
  const last = key.replace(/^.*\./, "");
  const { label = last.replace(/_/g, " ") } = [last, `h3_${last}`, NAMED[last]].map((k) => (k ? fieldOf(kind, k) : {})).find((x) => x.label) || {};
  return label.replace(/^[A-Z](?=[a-z]*(\s|$))/, (c) => c.toLowerCase());
};
const NAMED = { generate_audio: "sound" };

const short = (v, n = 60) => { const s = String(v).replace(/\s+/g, " ").trim(); return s.length > n ? `${s.slice(0, n).replace(/\s+\S*$/, "")}\u2026` : s; };
const saidAs = (key, v) => (key === "size" ? sizeWords(v) : key === "target" ? MODELS[v] || v : key === "lens" ? `${v} mm` : key === "move" && /^hold$/i.test(v) ? "none" : key === "duration_s" || key === "duration" ? `${v} s` : key === "range_s" ? `${String(v).replace(", ", " to ")} s` : short(v));

/** One change of a turn: {item, link, words}: "Wrote the prompt. Size 960 x 544, draft." */
export function changeSaid(c) {
  const item = String(c.item || "");
  const fields = arr(c.fields).filter((f) => f && typeof f === "object" && f.field);
  const by = new Map(fields.map((f) => [f.field, f]));
  const empty = (v) => v === "" || v === null || v === undefined;
  const had = (k) => by.has(k) && !empty(by.get(k).before);
  const kind = item.split(":")[0];
  const [, id] = [kind, item.slice(kind.length + 1)];
  const wrote = fields.filter((f) => TEXT[f.field] && /^v\d+/.test(String(f.after)));
  const parts = [];
  if (wrote.length) {
    const of = kind === "rung" ? ` of ${inWords(`scene:${id.split("/")[0]}`)}` : "";
    parts.push(wrote.map((f, i) => `${i ? "wrote" : "Wrote"} ${TEXT[f.field]}${of}${empty(f.before) ? "" : " again"}`).join(", "));
  }
  const fresh = !wrote.length && ((kind === "shot" && by.has("range_s") && !had("range_s") && by.has("action")) || (kind === "scene" && by.has("name") && !had("name") && by.has("order"))
    || ((kind === "cast" || kind === "location" || kind === "prop") && by.has("about") && !had("about")) || (kind === "job" && by.has("shots") && !had("shots")));
  if (fresh) parts.push("Added");
  const more = [];
  const [w, t] = [by.get("h3.width"), by.get("h3.height")];
  if (w && t) more.push(`size ${w.after} x ${t.after}`);
  if (by.has("h3.final")) more.push(/^(yes|true)$/i.test(String(by.get("h3.final").after)) ? "final quality" : "draft");
  if (!fresh || kind === "job") {
    for (const f of fields) {
      if (wrote.includes(f) || HIDE.test(f.field) || ["h3.width", "h3.height", "h3.final"].includes(f.field)) continue;
      const key = f.field;
      const label = labelOf(kind, key);
      if (empty(f.after)) more.push(`${label} taken out`);
      else more.push(empty(f.before) ? `${label}: ${saidAs(key, f.after)}` : `${label}: ${saidAs(key, f.after)} instead of ${saidAs(key, f.before)}`);
    }
  }
  if (more.length) parts.push(cap(more.slice(0, 5).join(", ")) + (more.length > 5 ? ` and ${more.length - 5} more` : ""));
  return { item, link: c.link, words: parts.length ? `${parts.join(". ")}.` : "Changed." };
}

/** What a change is about, by its name on the page. */
export function changeOf(item) {
  const [kind, id] = [item.split(":")[0], item.slice(item.indexOf(":") + 1)];
  if (kind === "rung") return `${cap(TEXT[id.split("/")[1]] || "A text")}`;
  if (TEXT[kind] || TEXT[id]) return cap(TEXT[kind] || TEXT[id]);
  if (kind === "cast" || kind === "location" || kind === "prop") return id;
  return known(item) ? titleOf(item) : kind === "project" || kind === "bible" ? "The world" : told(id);
}

/** A turn's changes as rows: things of one kind that changed the same way stand in one. [{names: [[words, link]], words}] */
export function changeRows(changes) {
  const rows = [];
  for (const c of arr(changes).filter((x) => x && x.item)) {
    const said = changeSaid(c);
    const kind = said.item.split(":")[0];
    const same = rows.find((r) => r.kind === kind && r.words === said.words && kind !== "rung");
    const name = [changeOf(said.item), said.link];
    if (same) same.names.push(name);
    else rows.push({ kind, words: said.words, names: [name] });
  }
  return rows;
}

/** A turn's changes in one sentence for the page: "wrote the script and added 3 scenes". "" when there is nothing to say. */
export function doneWords(changes) {
  const rows = changeRows(changes);
  const words = [];
  const noun = { shot: ["shot", "shots"], scene: ["scene", "scenes"], cast: ["character", "characters"], location: ["place", "places"], prop: ["prop", "props"], job: ["take", "takes"], library: ["picture", "pictures"], line: ["spoken line", "spoken lines"] };
  const n = new Map();
  for (const r of rows) {
    if (/^Wrote /.test(r.words)) words.push(low(r.words.split(". ")[0].replace(/\.$/, "")) + (r.kind === "job" ? ` of ${r.names.map((x) => x[0]).join(", ")}` : ""));
    else if (noun[r.kind]) { const k = `${r.words === "Added." || /^Added\./.test(r.words) ? "added" : "changed"} ${r.kind}`; n.set(k, (n.get(k) || 0) + r.names.length); }
  }
  for (const [k, m] of n) {
    const [verb, kind] = k.split(" ");
    if (verb === "changed" && n.has(`added ${kind}`)) continue;
    words.push(`${verb} ${m} ${noun[kind][m === 1 ? 0 : 1]}`);
  }
  return words.length > 1 ? `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}` : words.join("");
}
