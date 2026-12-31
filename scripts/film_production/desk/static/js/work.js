// barsheet: Claude at work, said on the page itself. One line under the path says what is being done, for how long and what
// comes after it, with its Stop; a question of Claude's stands there with a press for each answer; when it is done, what it
// did. claude.js holds the turn and says here what there is to show. Also: a message the desk sends, in plain words, and what a
// turn changed: the block "Changes" under its reply.

import { act, byAi, icon } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, button, spinner, fmt, modal, errorText, toast } from "./ui.js";
import { KINDS } from "./schema.js";
import { fieldOf, kindIcon } from "./kinds.js";
import { undoButton } from "./bar.js";
import { textRows } from "./compare.js";
import { activityItem } from "./activity.js";
import { inWords, titleOf, told, known, say, nameOf, numberOf } from "./names.js";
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
      button(byAi(act("accept", "You Decide")), { small: true, title: `${x.who} takes what it thinks fits best, and goes on`, onClick: () => x.onAnswer("You decide: take what you think fits best, and go on.") }), button(act("ask", "Answer in My Own Words"), { small: true, onClick: x.onOwn }), button(act("cancel", "Close"), { kind: "ghost small", onClick: x.onClose }))];
}

const ended = (x) => [h("div", { class: `work-words${x.bad ? " warn" : ""}`, attrs: { role: "status" } }, x.words), arr(x.acts), button(act("cancel", "Close"), { kind: "ghost small", onClick: x.onClose })];

// ----------------------------------------------------------------------------- a message the desk sends, in words
// a routine: what the director asked for, and what Claude is doing; %: what it is for
const ROUTINES = {
  "story-from-idea": ["Write the idea", "writing the idea"],
  "script-from-story": ["Write the script", "writing the script"],
  "script-to-scenes": ["Cut the script into scenes", "cutting the script into scenes"],
  "beats-from-script": ["Write the beats of %", "writing the beats of %"],
  "beats-from-shots": ["Write the beats of % from its shots", "writing the beats of % from its shots"],
  "script-from-scenes": ["Write the script from the scenes", "writing the script from the scenes"],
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
  const key = [`scene:${id}`, `film:${id}`, `job:${id}`, `library:${id}`].find((k) => known(k));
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
  m = [...text.matchAll(/^Write a new version of the prompt of (?:job|take) ([\w-]+)/gm)];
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

/** What the director says of a rehearsal's version (views/take.js, tellRehearsal). Here and above, a conversation kept from before says
    job for the take and take for its version. */
const REHEARSED = /^I watched (?:take|version) (\d+) of (?:job|take) ([\w-]+), the H3 rehearsal of (?:job|take) [\w-]+\. ([^\n]*)/;

/** Whether a message has Claude write the prompt of this take. */
export const writesPrompt = (message, job) => {
  const text = String(message || "");
  return new RegExp(`prompt of (?:job|take) ${job.id.replace(/[^\w-]/g, "")}\\b`).test(text) || text === `Draft the routine scenes-to-prompt for ${job.scene}.`;
};

// ----------------------------------------------------------------------------- what a turn changed
const TEXT = { story: "the idea", script: "the script", song: "the song brief", beats: "the beats", plan: "the shot plan", prompt: "the prompt", stills: "the shot pictures", previs: "the pre-vis", blockout: "the blockout", refs: "the style pictures" };
const COMPARED = ["story", "script", "song", "beats", "plan", "prompt"]; // the texts whose versions stand side by side
const HIDE = /^(package|on_ladder|key|sha1|made_by)$/; // what goes along with a change and tells nobody anything
const NAMED = { generate_audio: "sound", "h3.width": "h3_size", "h3.height": "h3_size", "h3.final": "h3_final" };
const PART = { "h3.width": " (width)", "h3.height": " (height)" };
const INSIDE = /^(film|lock|style|look|learning|flag) ([^\s.]+)[. ]?(.*)$/; // a field that names a thing with no row of its own

const empty = (v) => v === "" || v === null || v === undefined;
const kindOf = (item) => item.split(":")[0];
const idOf = (item) => (item.includes(":") ? item.slice(item.indexOf(":") + 1) : "");
/** Which text a field is, or "". */
const textOf = (field) => (Object.hasOwn(TEXT, field) ? field : "");
/** Which text a thing is: "script" of film:f01/script, "beats" of rung:s01/beats, "song"; or "". */
const textIn = (item) => textOf(item.includes("/") && ["film", "rung"].includes(kindOf(item)) ? idOf(item).split("/")[1] : kindOf(item));

/** A field of a thing as the page beside it calls it: "Camera position". */
function labelOf(kind, field) {
  const text = textOf(field);
  if (text) return KINDS[text] ? KINDS[text].word : cap(TEXT[text].replace(/^the /, ""));
  const of = INSIDE.exec(field);
  if (of) {
    const name = known(`${of[1]}:${of[2]}`) ? titleOf(`${of[1]}:${of[2]}`) : KINDS[of[1]] ? KINDS[of[1]].word : cap(of[1]);
    return of[1] === "flag" || of[1] === "learning" || !of[3] ? name : `${name}, ${low(labelOf(of[1], of[3]))}`;
  }
  const last = field.replace(/^.*\./, "");
  const its = [NAMED[field], NAMED[last], last, `h3_${last}`].map((k) => (k ? fieldOf(kind === "project" ? "world" : kind, k) : {})).find((x) => x.label);
  return its ? `${its.label}${PART[field] || ""}` : cap(last.replace(/_/g, " "));
}

/** A value whole, as the page says it. */
function valueOf(field, v) {
  if (empty(v)) return "(empty)";
  const [s, key] = [String(v), field.replace(/^.*\./, "")];
  if (textOf(field)) return s.replace(/^v(\d+)/, "Version $1").replace(/\b\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ/g, (t) => fmt.datetime(t));
  if (field === "h3.final") return /^(yes|true)$/i.test(s) ? "Final" : "Draft";
  if (key === "size") return sizeWords(v);
  if (key === "target") return MODELS[v] || s;
  if (key === "lens") return `${s} mm`;
  if (key === "move" && /^hold$/i.test(s)) return "None";
  if (key === "duration_s" || key === "duration") return `${s} s`;
  if (key === "range_s") return `${s.replace(", ", " to ")} s`;
  return say(s);
}

/**
 * One change of a turn: {item, link, kind, wrote: the texts it wrote, state, words: what changed in a few words ("Written", "Added",
 * "Action, Length"), fields: [{field, label, before, after}]}. state: "written", "added", "removed", "passed" (added and removed again), "back" (changed and changed back) or "changed".
 */
export function changeSaid(c) {
  const item = String(c.item || "");
  const kind = kindOf(item);
  const all = arr(c.fields).filter((f) => f && typeof f.field === "string" && f.field);
  const seen = all.filter((f) => !HIDE.test(f.field));
  const fields = (seen.length ? seen : all).map((f) => ({ ...f, label: labelOf(kind, f.field) }));
  const wrote = all.filter((f) => textOf(f.field) && /^v\d+/.test(String(f.after)));
  const own = !!textIn(item); // a text with a row of its own
  const state = c.is === "removed" || c.is === "added" || c.is === "passed" || c.is === "back" ? c.is : own && wrote.length ? "written" : "changed";
  const named = fields.length === 1 && /^(name|title)$/.test(fields[0].field) && !empty(fields[0].before) && !empty(fields[0].after);
  const again = wrote.every((f) => empty(f.before)) ? "" : " again";
  const labels = [...new Set(fields.map((f) => f.label.replace(/ \((width|height)\)$/, "")))];
  const words = state === "removed" ? "Removed" : state === "added" ? "Added" : state === "passed" ? "Added, then removed" : state === "back" ? "Changed, then changed back" : state === "written" ? `Written${again}`
    : named ? `${fields[0].label}: ${fields[0].after} instead of ${fields[0].before}`
    : labels.length > 4 ? `${labels.slice(0, 4).join(", ")} and ${labels.length - 4} more` : labels.join(", ") || "Changed";
  return { item, link: c.link, kind, wrote, state, words, fields };
}

/** What a change is about, by its name on the page, with its scene: the conversation stays while the page moves. */
export function changeOf(item, fields = []) {
  const [kind, id] = [kindOf(item), idOf(item)];
  if (kind === "rung") return `${cap(TEXT[id.split("/")[1]] || "a text")} of ${inWords(`scene:${id.split("/")[0]}`)}`;
  const text = textIn(item);
  if (text) return `${cap(TEXT[text])}${kind === "film" && nameOf(`film:${id.split("/")[0]}`) ? ` of ${nameOf(`film:${id.split("/")[0]}`)}` : ""}`;
  if (kind === "project" || kind === "world") return "The world";
  if (known(item)) {
    const at = known(item).scene;
    return at && known(`scene:${at}`) ? `${numberOf(`scene:${at}`)}, ${titleOf(item)}` : titleOf(item);
  }
  if (["cast", "location", "prop"].includes(kind) && id) return id;
  if (kind === "timeline") return changeOf(`scene:${id}`);
  if (kind === "session") return "Session notes";
  // it is gone, or a reply made it up: its kind, and its name where the change holds it
  const name = arr(fields).filter((f) => ["name", "title", "label"].includes(f.field)).map((f) => f.before || f.after)[0];
  return KINDS[kind] ? `${KINDS[kind].word}${name ? `. ${name}` : ` ${told(id)}`}` : told(item);
}

/** A turn's changes in one sentence for the page: "wrote the script and added 3 scenes". "" when there is nothing to say. */
export function doneWords(changes) {
  const noun = { shot: ["shot", "shots"], scene: ["scene", "scenes"], cast: ["character", "characters"], location: ["place", "places"], prop: ["prop", "props"], job: ["take", "takes"], library: ["picture", "pictures"], line: ["spoken line", "spoken lines"] };
  const wrote = new Map(); // "wrote the prompt" -> the takes it is of
  const n = new Map();
  for (const c of arr(changes).filter((x) => x && x.item).map(changeSaid)) {
    if (c.state === "passed" || c.state === "back") continue;
    if (c.wrote.length) {
      const what = c.wrote.map((f) => `wrote ${TEXT[textOf(f.field)]}${c.kind === "rung" ? ` of ${inWords(`scene:${idOf(c.item).split("/")[0]}`)}` : ""}${empty(f.before) ? "" : " again"}`).join(", ");
      wrote.set(what, [...(wrote.get(what) || []), ...(c.kind === "job" ? [known(c.item) ? titleOf(c.item) : told(idOf(c.item))] : [])]);
    } else if (noun[c.kind]) {
      const k = `${c.state === "added" || c.state === "removed" ? c.state : "changed"} ${c.kind}`;
      n.set(k, (n.get(k) || 0) + 1);
    }
  }
  const words = [...wrote].map(([what, of]) => what + (of.length ? ` of ${of.join(", ")}` : ""));
  for (const [k, m] of n) {
    const [verb, kind] = k.split(" ");
    if (verb === "changed" && n.has(`added ${kind}`)) continue;
    words.push(`${verb} ${m} ${noun[kind][m === 1 ? 0 : 1]}`);
  }
  return words.length > 1 ? `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}` : words.join("");
}

// ----------------------------------------------------------------------------- the block "Changes" under a reply
const SHOWN = 6;
const iconOf = (c) => {
  const kind = textIn(c.item) || c.kind;
  return kindIcon(c.item) || icon((KINDS[{ project: "world", refs: "style" }[kind] || kind] || { icon: "note" }).icon);
};
const LONG = 300; // characters of a value drawn at first; the row holds it whole
const LEAD = 80; // of them, those before the first letter that differs

/** The two sides of a field as they are drawn: whole, or from shortly before where they part. */
function shortened(was, now) {
  if (was.length <= LONG && now.length <= LONG) return null;
  let at = 0;
  while (at < was.length && at < now.length && was[at] === now[at]) at += 1;
  const from = at > LEAD ? at - LEAD : 0;
  return [was, now].map((v) => `${from ? "... " : ""}${v.slice(from, from + LONG)}${v.length > from + LONG ? " ..." : ""}`);
}

/** The two versions of a text that a change is between, side by side, whichever is in use by now. */
async function compareOf(project, scope, kind, a, b, name) {
  const body = h("div", {}, h("div", { class: "muted small" }, spinner(), " Reading..."));
  modal({ title: `${name}: version ${a.slice(1)} and version ${b.slice(1)}`, wide: true, body: [body] });
  try {
    const d = await api.compare(project, { scope, kind, a, b });
    const missing = [d.a, d.b].filter((x) => x.error);
    add(clear(body), missing.length ? missing.map((x) => h("p", { class: "small red" }, `${valueOf(kind, x.v)} cannot be shown: ${x.error}.`))
      : d.rows.some((r) => r.is !== "same") ? textRows(d.rows) : h("p", { class: "small muted" }, "The two hold the same words."));
  } catch (e) {
    add(clear(body), h("div", { class: "hint red", attrs: { role: "alert" } }, errorText(e)));
  }
}

/** The way to the whole words of a text: its version before and after this change side by side, the history of an edit in place, or its page. */
function wholeOf(ctx, c, f) {
  const text = textOf(f.field);
  if (!text) return null;
  const [was, now] = [f.before, f.after].map((v) => (/^v\d+/.exec(String(v || "")) || [""])[0]);
  if (was && now && was !== now && COMPARED.includes(text)) {
    const scope = text === "prompt" ? idOf(c.item) : c.item.includes("/") ? (c.kind === "film" ? `film:${idOf(c.item).split("/")[0]}` : idOf(c.item).split("/")[0]) : "project";
    return button(act("compare", "Show All"), { kind: "small ghost", title: "The version before and the version after this change, side by side", onClick: () => compareOf(ctx.project, scope, text, was, now, c.name) });
  }
  if (was && was === now) {
    const open = activityItem(ctx, c.item, c.name);
    if (open) return button(act("history", "Show All"), { kind: "small ghost", title: "The history of it, with the words that were replaced", onClick: open[1] });
  }
  return c.link && now ? h("a", { class: "small", href: c.link, title: "Its page, with the version in use" }, "Open It") : null;
}

function sidesOf(ctx, c, f) {
  const [was, now] = [valueOf(f.field, f.before), valueOf(f.field, f.after)];
  const less = shortened(was, now);
  const [del, ins] = [h("del", {}, less ? less[0] : was), h("span", { class: "rev-cl-now" }, less ? less[1] : now)];
  const all = less ? button("Show All", { kind: "small ghost", title: "The whole words", onClick: () => { del.textContent = was; ins.textContent = now; all.remove(); } }) : null;
  return h("dd", {}, del, h("span", { class: "rev-cl-to", attrs: { role: "img", "aria-label": "becomes" } }, "\u2192"), ins, " ", all || wholeOf(ctx, c, f));
}

/**
 * What a reply changed in a 3D scene (blockout3d.py replied): a row for each thing, closed, and one Undo for all of it. The scene is not in the
 * ledger, so neither is this. null when there is nothing.
 */
export function sceneBlock(project, s, { open = new Set(), onUndone } = {}) {
  const rows = arr(s && s.rows).filter((x) => x && x.thing);
  if (!rows.length) return null;
  const row = (c) => {
    const key = `3d/${c.thing}`;
    const el = h("details", { class: "rev-cl-change", open: open.has(key), on: { toggle: () => (el.open ? open.add(key) : open.delete(key)) } },
      h("summary", {}, icon(c.thing.startsWith("camera:") ? "shot" : c.cast ? "person" : "blockout"), h("span", { class: "rev-cl-change-words" }, h("span", { class: "rev-cl-change-label" }, c.name), " ", h("span", { class: "muted" }, c.is))),
      h("div", { class: "rev-cl-change-more" }, h("dl", {}, arr(c.fields).map((f) => [h("dt", {}, f.field),
        h("dd", {}, f.before ? [h("del", {}, f.before), h("span", { class: "rev-cl-to", attrs: { role: "img", "aria-label": "becomes" } }, "\u2192")] : null, h("span", { class: "rev-cl-now" }, f.after || "(none)"))]))));
    return el;
  };
  const back = button(act("undo"), { small: true, title: "The 3D scene as it was before this reply", onClick: async () => {
    back.disabled = true;
    try {
      const res = await api.blockout3dUndo(project, s.scene, s.reply);
      toast(arr(res.also).length ? `Undone. You had changed ${res.also.join(", ")} since: that went back too. Ctrl+Z in the scene brings it back.` : "Undone", "ok");
      if (onUndone) onUndone();
    } catch (e) {
      back.disabled = false;
      toast(errorText(e), "error");
      if (e.status === 409 && onUndone) onUndone(); // there may be nothing left of it
    }
  } });
  const rest = rows.slice(SHOWN);
  const all = rest.length ? button(`Show All ${rows.length}`, { kind: "small ghost", onClick: () => { open.add("3d/*"); all.replaceWith(...rest.map(row)); } }) : null;
  return h("section", { class: "rev-cl-changed", attrs: { "aria-label": "Changes in 3D" } },
    h("div", { class: "rev-cl-changed-head" }, `Changes in 3D: ${rows.length}`),
    rows.slice(0, SHOWN).map(row), rest.length && open.has("3d/*") ? rest.map(row) : all,
    h("div", { class: "row wrap" }, s.undone ? h("span", { class: "small muted" }, "The scene no longer has these changes.") : back));
}

function undoOf(ctx, c, others, onUndone) {
  if (c.undo_off || !arr(c.undo).length) {
    const why = told(c.undo_off || "It cannot be undone here. See the history of the thing itself.");
    return [button(act("undo"), { small: true, disabled: true, title: why }), h("span", { class: "small muted" }, why)];
  }
  return [undoButton(ctx, c.undo, onUndone), others.length ? h("span", { class: "small muted" }, `Saved together with ${others.join(", ")}: Undo takes that back too.`) : null];
}

/**
 * What a turn changed, from the ledger's own record: one row for each thing, closed, with what it was and is, the reason the reply gave, and
 * Undo. saidOnly: what the reply gave a reason for and the ledger did not change. live: the turn still runs, so there is no Undo yet. open: the
 * keys of the rows that stand open, kept by the caller. saidLoose: what it gave a reason for that changed, but in no single row. null when there is
 * nothing.
 */
export function changesBlock(ctx, changes, { saidOnly = [], saidLoose = [], live = false, open = new Set(), onUndone } = {}) {
  const rows = arr(changes).filter((x) => x && x.item).map((c) => ({ ...c, ...changeSaid(c) })).map((c) => ({ ...c, name: changeOf(c.item, c.fields) }));
  const listed = (words, keys) => {
    const names = [...new Set(arr(keys).filter((x) => typeof x === "string" && x).map((k) => changeOf(k)))];
    if (!names.length) return null;
    if (names.length <= SHOWN) return h("div", { class: "rev-cl-line quiet" }, `${words}: ${names.join("; ")}`);
    return h("details", { class: "rev-cl-line quiet rev-cl-said" }, h("summary", {}, `${words}: ${names.length} things`), h("div", {}, names.join("; ")));
  };
  const claimed = [listed("Said, but nothing in the ledger changed", saidOnly), listed("Said of more than one change, or of one that was not its own", saidLoose)].filter(Boolean);
  if (!rows.length && !claimed.length) return null;
  const row = (c) => {
    const others = rows.filter((x) => x !== c && arr(x.undo).some((n) => arr(c.undo).includes(n))).map((x) => x.name);
    const more = h("details", { class: "rev-cl-change", open: open.has(c.item), dataset: { item: c.item }, on: { toggle: () => (more.open ? open.add(c.item) : open.delete(c.item)) } },
      h("summary", {}, iconOf(c), h("span", { class: "rev-cl-change-words" },
        c.link ? h("a", { class: "rev-cl-change-label", href: c.link, title: "Open it" }, c.name) : h("span", { class: "rev-cl-change-label" }, c.name), " ", h("span", { class: "muted" }, c.words))),
      h("div", { class: "rev-cl-change-more" },
        h("dl", {}, c.fields.map((f) => [h("dt", {}, f.label), sidesOf(ctx, c, f)])),
        c.why ? h("div", { class: "rev-cl-why" }, h("b", {}, "Why"), h("p", {}, told(c.why))) : null,
        c.yours ? h("div", { class: "small muted" }, "You also changed it meanwhile. Your change is not in this row.") : null,
        live ? null : h("div", { class: "row wrap" }, undoOf(ctx, c, others, onUndone))));
    return more;
  };
  const rest = rows.slice(SHOWN);
  const all = rest.length ? button(`Show All ${rows.length}`, { kind: "small ghost", onClick: () => { open.add("*"); const its = rest.map(row); all.replaceWith(h("div", { class: "rev-cl-change-rest" }, its)); its[0].firstChild.focus(); } }) : null;
  return h("section", { class: "rev-cl-changed", attrs: { "aria-label": "Changes" } },
    rows.length ? h("div", { class: "rev-cl-changed-head" }, `Changes: ${rows.length}`) : null,
    rows.slice(0, SHOWN).map(row), rest.length && open.has("*") ? rest.map(row) : all,
    claimed);
}
