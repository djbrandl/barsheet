// barsheet: the Idea step (#/p/<world>/f/<film>/idea[/<kind>[:<version>]]) and the Script step, which is the same page over
// another text. At the left the text stands in its box and is changed there; the box and the note on why are one form, saved by
// the one Update in the bar and taken back by Cancel. An earlier version is only read. At the right: what it is made from, what
// Claude added, and what belongs to it (the film's song beside the idea, the spoken lines beside the script). The presses are
// the same ones, in the same words, whatever state the text is in.

import { lookedUpList } from "../lookedup.js";
import { held, hold, letGo } from "../kept.js";
import { LINKS } from "../schema.js";
import { act, sign, byAi } from "../icons.js";
import { api } from "../api.js";
import { h, add, clear, fmt, button, errorText, refusalWords, toast, attempt, spinner, modal, Told } from "../ui.js";
import { versionSelect } from "../picker.js";
import { activityItem, toastUndo, undoItem } from "../activity.js";
import { compareItem } from "../compare.js";
import { assumedCard, holdTakeOut } from "../assumed.js";
import { isKept, keepPress, useVersion } from "../verdicts.js";
import { stepHref, STEP_LABELS } from "../nav.js";
import { askDraft, boardPress } from "../routines.js";
import { clipLine, openClipIdea } from "../clipidea.js";
import { setBar } from "../bar.js";
import { redraw, plainHead, props, links, refList, columns, formOf, changedUnder, chooseFirst } from "../thing.js";
import { fieldOf } from "../kinds.js";
import { say } from "../names.js";
import { ai } from "../models.js";

// name: the text's; words: the same in a sentence; draft: the press that has it drafted (no routine writes a song brief), and what it runs;
// next: the page after it; wrote: what is written from it, when something was and when nothing was
const WORDS = {
  story: { name: "Idea", words: "the idea", update: "update_idea", draft: "draft_idea", routine: "story-from-idea", next: "script", wrote: ["The script was written from it: it will show as out of date.", "No script was written from it yet."], empty: "What is it about? Who, where, and what changes. A few lines will do." },
  script: { name: "Script", words: "the script", update: "update_script", draft: "draft_script", routine: "script-from-story", next: "storyboard", wrote: ["Beats were written from it: they will show as out of date.", "No beats were written from it yet."], empty: "Write the script here, or have it drafted from the idea." },
  song: { name: "Song brief", words: "the song brief", update: "update_song", empty: "Style, lyrics or instrumental, length, where the hits fall." },
};
const STEP_OF = { story: "idea", script: "script" };
const AUDIO_NAME = /\.(wav|mp3|flac|ogg|m4a)$/i;
const arr = (x) => (Array.isArray(x) ? x : []);
const vnum = (v) => Number(String(v).replace(/^v/, ""));
const norm = (text) => text.replace(/\r\n?/g, "\n"); // as a box holds it
const none = () => {};
const nums = (versions) => { const n = versions.map((v) => vnum(v.v)); return n.length === 1 ? `Version ${n[0]}` : `Versions ${n.slice(0, -1).join(", ")} and ${n[n.length - 1]}`; };
/** The versions older than the one in use. */
const olderOf = (block) => arr(block.versions).filter((x) => block.current && vnum(x.v) < vnum(block.current));

/** Whether the world or the open film says anything an idea could be drafted from. */
function hasBasis(L) {
  const d = L.ctx.data || {};
  const film = arr(d.films).find((f) => f.id === (L.data && L.data.film));
  return !!(film && (film.about || film.background || d.background));
}

let live = null; // {el, main, head, room, side, ctx, project, film, kinds, kind (the open one), data, chosen: {kind: v}, texts: Map path -> text, seq, extra, songBox}

const blockOf = (L, kind = L.kind) => (L.data && L.data[kind]) || { versions: [], current: null, text: null };

async function refresh(L) {
  const mine = ++L.seq;
  const d = await api.story(L.project, L.film);
  if (live !== L || mine !== L.seq) return;
  const song = JSON.stringify(d.film_song || null);
  if (JSON.stringify(d) !== JSON.stringify(L.data)) L.texts = new Map();
  L.data = d;
  if (L.songBox && song !== L.songSig) { // else it stays as it is: it may be playing
    L.songSig = song;
    paintSong(L);
  }
  draw(L);
}

/** The address names the text (idea, song) and can name a version of it (story:v2). */
function arrive(L) {
  const [kind, v] = String(L.ctx.item || "").split(":");
  L.kind = L.kinds.includes(kind) ? kind : L.kinds[0];
  if (L.arrival === L.ctx.arrival || !v) return;
  L.arrival = L.ctx.arrival;
  L.chosen[L.kind] = v;
}

/** The version on the page: the one in use, unless an earlier one was chosen. */
function shownOf(L, kind) {
  const block = blockOf(L, kind);
  const find = (v) => arr(block.versions).find((x) => x.v === v) || null;
  if (L.chosen[kind] === block.current) L.chosen[kind] = null; // the page goes along when another one comes into use
  return find(L.chosen[kind]) || find(block.current);
}

/** The text of a version that is not in use, read from its file; null when it cannot be read. */
function textOf(L, version) {
  if (!version.path) return Promise.resolve(null);
  if (!L.texts.has(version.path)) L.texts.set(version.path, api.projectText(L.project, version.path).then((d) => norm(d.text), () => null));
  return L.texts.get(version.path);
}

/** The scope a mark, a note or a new version names: the song is the world's; an idea or script is the film's
 * (film:<fid>, as the story read gives it). */
const scopeOf = (L, kind) => (kind === "song" ? "project" : L.data.scope);

/** The thread a text is discussed in: film:<fid>/story or film:<fid>/script; the song's is the world's "song". */
const threadOf = (L, kind) => (kind === "song" ? "song" : `${L.data.scope}/${kind}`);

// ----------------------------------------------------------------------------- the form: the text in use, and why it was changed
const FORMS = new Map(); // "<world>|<scope>|<kind>" -> its form: what is typed and not saved is there again when the text is opened again

/** The form of a text, brought up to what is saved now. x: {F, key, project, scope, kind, area, note, clash, block (what was read last), version (the one in use),
    over (the saved words that those in the box were typed over), from (the version those are, "" for none: its file alone may take what is typed), asNew (this save makes a version whatever it could change)}. */
function formFor(L, kind) {
  const key = `${L.project}|${scopeOf(L, kind)}|${kind}`;
  if (!FORMS.has(key)) FORMS.set(key, makeForm(L, kind, key));
  const x = FORMS.get(key);
  if (x.block !== blockOf(L, kind)) readIn(x, blockOf(L, kind));
  return x;
}

function makeForm(L, kind, key) {
  const W = WORDS[kind];
  const x = { F: formOf(L.ctx, { said: `${W.name} updated.` }), key, project: L.project, scope: scopeOf(L, kind), kind, block: null, version: null, over: "", from: "", why: "", asNew: false, paint: null, clash: h("div", {}) };
  const why = fieldOf("text", "why").label;
  const moved = () => { keepWords(x); paintClash(x); x.F.changed(); };
  const keys = (e) => { if (e.key === "s" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); if (!whyNot(x)) x.F.save(); } };
  x.area = h("textarea", { class: "textarea st-edit", placeholder: W.empty, dataset: { key: `text:${kind}`, kept: "" }, attrs: { "aria-label": W.name }, on: { keydown: keys, input: () => { if (!typed(x)) typedOver(x); moved(); } } });
  x.note = h("input", { class: "input", type: "text", placeholder: `Why you changed it (optional)`, dataset: { key: `why:${kind}`, kept: "" }, attrs: { "aria-label": why }, on: { keydown: keys, input: moved } });
  x.area.defaultValue = x.area.value = x.note.defaultValue = x.note.value = "";
  x.F.add({ label: W.name, dirty: () => typed(x) || Boolean(x.note.value.trim()), clash: () => clashes(x), save: () => save(x),
    reset: () => { takeSaved(x); x.note.value = ""; keepWords(x); },
    refuse: (words) => { x.why = words; paintClash(x); return x.clash.isConnected; },
    fields: () => [{ key: kind, label: `${W.name}${x.version ? `, version ${vnum(x.version.v)}` : ", not written yet"}`, value: x.area.value, saved: x.area.defaultValue, changed: typed(x) },
      { key: "why", label: why, value: x.note.value, saved: "", changed: Boolean(x.note.value.trim()) }] });
  x.F.onChange(() => x.paint && x.paint());
  return x;
}

const typed = (x) => x.area.value !== x.area.defaultValue && Boolean(x.area.value.trim() || x.area.defaultValue.trim());
const typedOver = (x) => { x.over = x.area.defaultValue; x.from = x.version ? x.version.v : ""; };
/** Whether the text in use became another one after the director typed in the box. */
const clashes = (x) => typed(x) && x.over !== x.area.defaultValue;
const unread = (x) => Boolean(x.version && typeof x.block.text !== "string"); // its words are never written over

/** What is saved now goes under the words in the box; words being typed stay. */
function readIn(x, block) {
  const text = typeof block.text === "string" ? norm(block.text) : "";
  const kept = x.block ? null : held(x.key); // typed before this page was loaded
  const mine = kept ? kept.text : typed(x) ? x.area.value : text;
  if (kept) { x.over = kept.over; x.from = kept.from || ""; x.note.value = kept.note || ""; }
  x.block = block;
  x.version = arr(block.versions).find((v) => v.v === block.current) || null;
  x.area.defaultValue = text;
  if (x.area.value !== mine) x.area.value = mine; // the same words set again would move the cursor
  if (!typed(x)) typedOver(x);
  else if (x.over === null) x.over = text; // typed while a save was on its way, so over what came of it
  keepWords(x);
  paintClash(x);
}

const keepWords = (x) => (typed(x) || x.note.value.trim() ? hold(x.key, { text: x.area.value, over: x.over, from: x.from, note: x.note.value }) : letGo(x.key));

function takeSaved(x) {
  x.area.value = x.area.defaultValue;
  typedOver(x);
  x.why = "";
  keepWords(x);
  paintClash(x);
}

function paintClash(x) {
  clear(x.clash);
  if (x.why) add(x.clash, h("p", { class: "hint red", attrs: { role: "alert" } }, x.why));
  if (unread(x)) add(x.clash, h("p", { class: "red" }, `The file of version ${vnum(x.version.v)} could not be read. What you write here becomes a version of its own.`));
  if (clashes(x)) add(x.clash, h("p", { class: "small", attrs: { role: "status" } }, changedUnder(x.area.defaultValue.trim(), true, () => { takeSaved(x); x.F.changed(); },
    () => { x.over = x.area.defaultValue; keepWords(x); paintClash(x); x.F.changed(); })));
}

/** Whether what is typed was typed over the version in use, and not over one that was in use before it, or over none. */
const overIt = (x) => !typed(x) || x.from === (x.version ? x.version.v : "");
/** Whether Update changes the version in use itself: its words can be read, and what is typed was typed over them. */
const amends = (x) => Boolean(x.version) && !unread(x) && overIt(x);
/** The number the next version gets. */
const nextOf = (x) => x.block.next || Math.max(0, ...arr(x.block.versions).map((v) => vnum(v.v))) + 1;
/** The version the words in the box come from: the one they were typed over while it is there. */
const parentOf = (x) => (arr(x.block.versions).some((v) => v.v === x.from) ? x.from : x.version && x.from ? x.version.v : null);

/** What the form saves goes to its own text, whatever the page shows by then; a refusal is thrown to the form. -> the server's answer. */
async function save(x) {
  const text = x.area.value;
  const why = x.note.value;
  if (!typed(x)) throw new Told("Change the text first: the reason goes with it.");
  if (!text.trim()) throw new Told(`The text is empty. To take every version away, use ${act("wipe_versions").words} under More.`);
  const body = { op: "text.new", scope: x.scope, kind: x.kind, text };
  const inPlace = amends(x) && !x.asNew;
  const made = inPlace ? x.version.v : `v${nextOf(x)}`;
  if (inPlace) Object.assign(body, { op: "text.amend", v: x.version.v, base: x.version.seen }); // refused when it changed since it was read
  else if (parentOf(x)) body.parent = parentOf(x);
  if (why.trim()) body.note = why.trim();
  const res = await api.set(x.project, body);
  if (live) live.seq += 1; // a read that began before the save is of the words before it
  x.area.defaultValue = text;
  x.over = x.area.value === text ? text : null;
  x.from = made;
  if (x.note.value === why) x.note.value = "";
  x.why = "";
  keepWords(x);
  paintClash(x);
  return res;
}

/** Why the form cannot be saved now; "" when it can. */
const whyNot = (x) => (!typed(x) ? (x.note.value.trim() ? "Change the text first: the reason goes with it." : "Nothing is changed") : clashes(x) ? chooseFirst([WORDS[x.kind].name]) : "");

async function saveNew(x) {
  x.asNew = true;
  await x.F.save();
  x.asNew = false;
}

// ----------------------------------------------------------------------------- the page
/** What the text comes from and what is written from it, each a way there. */
function chainOf(L, kind) {
  const at = (step, item) => stepHref(L.project, L.film, step, item);
  const scenes = arr(L.ctx.data && L.ctx.data.scenes); // the open film's
  if (kind === "story") return links([LINKS.story.film, [hasBasis(L) ? [sign("film", "The film's background"), at("")] : null]], [LINKS.story.script, [blockOf(L, "script").current ? [sign("script", "The script"), at("script")] : null]]);
  if (kind === "script") return links([LINKS.script.story, [blockOf(L, "story").current ? [sign("idea", "The idea"), at("idea")] : null]], [LINKS.script.scene, refList(scenes.map((s) => `scene:${s.id}`), (k) => at("storyboard", k.slice(6)))]);
  return links([LINKS.song.film, [[sign("world", "Every film of this world"), stepHref(L.project, null)]]]);
}

/** What Claude added to the version in use, for assumed.js. */
const addedIn = (L, kind, version) => ({ scope: scopeOf(L, kind), kind, v: version.v, seen: version.seen, items: arr(blockOf(L, kind).assumed), what: WORDS[kind].words, onDone: () => after(L) });

function facts(L, kind, version) {
  const block = blockOf(L, kind);
  const row = (key, node) => ({ key, of: "text", node: h("div", { class: "props-say" }, node) });
  const own = (label, node) => ({ key: label, label, node: h("div", { class: "props-say" }, node) });
  return h("div", {}, chainOf(L, kind),
    version ? props(L.ctx, threadOf(L, kind), [
      version.date ? row("written", fmt.datetime(version.date)) : null,
      version.note && !/^from \w+ v\d+$/.test(version.note) ? row("why", say(version.note)) : null, // that one is said by Made from
      arr(version.looked_up).length ? own("Looked up online", lookedUpList(version.looked_up)) : null,
      ...arr(version.notes).map((n) => own("Note", say(n.text || "")))]) : null,
    version && block.said ? h("p", { class: "muted" }, say(`${block.said}.`)) : null,
    kind === "story" ? clipLine(L.ctx, arr(block.versions)) : null,
    version && version.v === block.current ? assumedCard(L.ctx, addedIn(L, kind, version)) : null,
    kind === "story" && L.songBox ? [h("h2", {}, "The song"), L.songBox, h("p", {}, h("a", { class: "chip", href: stepHref(L.project, L.film, "idea", "song") }, WORDS.song.name))] : null,
    kind === "song" ? h("p", { class: "muted" }, "What the music should be, for you to make by hand. Every film of the world shares it.") : null,
    kind === L.kinds[0] && L.extra ? L.extra.el : null);
}

/** Beside the name: which version stands here, and the two presses of an earlier one. */
function versionRow(L, kind, version) {
  const block = blockOf(L, kind);
  const W = WORDS[kind];
  const inUse = version && version.v === block.current;
  const off = !version ? "There is no version yet." : inUse ? "This version is the one in use." : "";
  const kept = version && isKept(version) ? `This version is protected. Take that off with ${act("unprotect_version").words} under More first.` : "";
  const press = (name, why, title, onClick) => button(act(name), { small: true, disabled: Boolean(why), title: why || title, onClick });
  return h("div", { class: "row wrap st-versions" },
    version ? versionSelect([...arr(block.versions)].reverse(), version.v, block.current, `Versions of ${W.words}`, (v) => { L.chosen[kind] = v; draw(L); }) : h("span", { class: "muted" }, "No version yet"),
    press("use_version", off, "It is the one in use after it. The others stay.", async () => {
      if (!await useVersion(L.project, { scope: scopeOf(L, kind), kind, what: W.words }, version.v)) return;
      L.chosen[kind] = null;
      if (live === L) await after(L);
    }),
    press("delete_version", off || kept, "Its file goes too. A copy is kept on the world page, under Backup.", () => remove(L, kind, version.v, [version.v], `Deleted version ${vnum(version.v)} of ${W.words}.`)));
}

/** An earlier version: its words, only to be read. */
function readOnly(L, kind, version) {
  const area = h("textarea", { class: "textarea st-edit", readOnly: true, placeholder: "Reading...", attrs: { "aria-label": `${WORDS[kind].name}, version ${vnum(version.v)}, only to be read` } });
  const out = h("div", {});
  textOf(L, version).then((text) => {
    area.placeholder = "";
    if (text === null) add(out, h("p", { class: "red" }, "The file could not be read."));
    else area.value = area.defaultValue = text;
  });
  return h("div", { class: "st-editor" }, out, area);
}

function draw(L) {
  if (!L.data) return;
  const kind = L.kind;
  const W = WORDS[kind];
  const block = blockOf(L, kind);
  const version = shownOf(L, kind);
  const earlier = version && version.v !== block.current;
  const x = formFor(L, kind);
  L.ctx.setFocus({ view: STEP_OF[L.kinds[0]], label: W.words, thread: arr(block.versions).length ? threadOf(L, kind) : null });
  redraw(L.main, [kind], () => columns([L.head = h("div", {}), L.room = h("div", { class: "st-room" })], L.side = h("div", {})));
  redraw(L.head, [arr(block.versions), block.current, version && version.v], () => [plainHead(W.name, `${kind}:`), versionRow(L, kind, version)]);
  redraw(L.room, [earlier ? version : "in use"], () => (earlier ? readOnly(L, kind, version) : h("div", { class: "st-editor" }, x.clash, x.area, x.note)));
  redraw(L.side, [version, block.current, block.said, block.assumed, hasBasis(L), arr(L.ctx.data && L.ctx.data.scenes).map((s) => [s.id, s.name]), !!blockOf(L, "story").current, !!blockOf(L, "script").current], () => facts(L, kind, version));
  let was = "";
  x.paint = () => {
    if (live !== L || L.kind !== kind || FORMS.get(x.key) !== x) return;
    const now = JSON.stringify([typed(x), overIt(x), x.note.value.trim() !== "", clashes(x), x.F.busy()]);
    if (now === was) return; // what is typed changes no press
    was = now;
    paintBar(L, x, version, earlier);
    holdTakeOut(L.side, typed(x) ? "Update or cancel what you changed in the text first." : "");
  };
  x.paint();
}

/** The other text of this page (the song brief beside the idea) that holds something typed and not saved, in a sentence; "" with none. */
function otherWaits(L) {
  const names = L.kinds.filter((k) => k !== L.kind && held(`${L.project}|${scopeOf(L, k)}|${k}`)).map((k) => WORDS[k].name);
  return names.length ? ` ${names.join(" and ")}: changed, not saved.` : "";
}

/** What Update will do, said before it is pressed. */
function updateSays(x) {
  const v = x.version && vnum(x.version.v);
  if (!typed(x) && x.note.value.trim()) return "The reason is saved with a change of the text: change the text too, then Update saves both.";
  const next = `Update makes version ${nextOf(x)}`;
  const wrote = WORDS[x.kind].wrote;
  if (!v) return `${next}.`;
  if (unread(x)) return `${next}: the file of version ${v} could not be read.`;
  if (!overIt(x)) return `${next}: you typed ${x.from ? `over version ${vnum(x.from)}` : "before there was a version"}, and version ${v} stays as it is.`;
  return `Update changes version ${v}.${wrote ? ` ${wrote[x.block.used ? 0 : 1]}` : ""}`;
}

function paintBar(L, x, version, earlier) {
  const { kind } = x;
  const W = WORDS[kind];
  const block = blockOf(L, kind);
  const versions = arr(block.versions);
  const at = { scope: scopeOf(L, kind), kind, what: W.words };
  const thread = threadOf(L, kind);
  const busy = x.F.busy();
  const onlyRead = earlier ? `Version ${vnum(version.v)} is only read here. Choose the version in use to change it.` : "";
  const off = onlyRead || (busy ? "It is being saved." : whyNot(x));
  const noCancel = onlyRead || (busy ? "It is being saved." : x.F.dirty() ? "" : "Nothing is changed");
  const noDraft = versions.length ? `${W.name} is written already. Ask AI changes it.`
    : kind === "story" && !hasBasis(L) ? "Nothing is written about the film yet. Its background, on the Bar Sheet page, is what the idea is drafted from."
      : kind === "script" && !blockOf(L, "story").current ? "There is no idea yet. The script is drafted from it." : "";
  const all = boardPress(L.ctx);
  const row = (label, onClick, why) => [label, why ? none : onClick, why];
  const protect = version && keepPress(L.project, at, version, () => after(L));
  const guarded = isKept(version);
  const noVersion = version ? "" : "There is no version yet.";
  const stay = olderOf(block).filter(isKept);
  const older = olderOf(block).filter((v) => !isKept(v)).map((v) => v.v);
  const names = versions.map((v) => v.v);
  const kept = versions.filter(isKept);
  setBar({
    what: W.words,
    state: [earlier ? `Version ${vnum(version.v)}, an earlier one, only to be read.${x.F.dirty() ? " What you typed waits at the version in use." : ""}` : `${version ? `Version ${vnum(version.v)} is in use.` : `No ${W.words.replace("the ", "")} yet.`} ${updateSays(x)}`, otherWaits(L),
      W.next ? [" ", h("a", { href: stepHref(L.project, L.data.film, W.next) }, `Next: ${STEP_LABELS[W.next]}`)] : null],
    others: [{ label: act(W.update), key: "update", kind: "primary", disabled: Boolean(off), title: off, onClick: () => x.F.save() },
      { label: act("cancel"), key: "cancel", disabled: Boolean(noCancel), title: noCancel, onClick: () => x.F.cancel() },
      W.draft ? { label: byAi(act(W.draft)), key: "draft", disabled: Boolean(noDraft), title: noDraft || `${ai()} writes a first draft; what it writes is then the one in use`, onClick: () => askDraft(L.ctx, W.routine, L.data.film) } : null].filter(Boolean),
    ask: () => askText(L, x, version, earlier),
    more: [
      kind === "song" ? null : row(byAi(act("write_up_to_shots")), (e) => all.onClick(e), !all ? "No more than one text is left to write." : all.disabled ? "AI is writing it now." : ""),
      kind === "story" ? row(act("start_from_clip"), () => openClipIdea(L.ctx)) : null,
      row(act("save_version"), () => saveNew(x), off),
      row(act("protect_version"), protect, noVersion || (guarded ? "This version is protected already." : "")),
      row(act("unprotect_version"), protect, noVersion || (guarded ? "" : "This version is not protected.")),
      compareItem(L.ctx, { ...at, count: versions.length, v: version && version.v }) || row(act("compare", "Compare Versions"), none, "There are no two versions to compare."),
      undoItem(L.ctx, thread, W.words), activityItem(L.ctx, thread, W.words),
      row(act("delete_older"), () => remove(L, kind, "older", older, `Deleted ${older.length} older ${older.length === 1 ? "version" : "versions"} of ${W.words}.${stay.length ? ` ${nums(stay)} ${stay.length === 1 ? "stays: it is" : "stay: they are"} protected.` : ""}`),
        older.length ? "" : stay.length ? "Every older version is protected." : "There is no older version."),
      row(act("wipe_versions"), () => remove(L, kind, "all", names, `Wiped ${W.words}. ${kept.length ? `${nums(kept)} went too, though protected. ` : ""}Scenes, beats and plans made from it stay as they are.`), names.length ? "" : "There is no version yet."),
    ],
  });
}

/** Ask AI about the text: the words in its box and why, or those of the earlier version on the page. */
async function askText(L, x, version, earlier) {
  const W = WORDS[x.kind];
  const text = earlier ? await textOf(L, version) || "" : "";
  if (live !== L) return;
  const fields = earlier ? [{ key: x.kind, label: `${W.name}, version ${vnum(version.v)}`, value: text, saved: text, changed: false }] : x.F.fields();
  L.ctx.askAi(threadOf(L, x.kind), W.words, { title: W.words, fields: [...fields, ...(L.extra && x.kind === L.kinds[0] ? L.extra.fields() : [])] });
}

async function after(L) {
  try {
    await L.ctx.refreshProject();
    if (live === L) await refresh(L);
    if (live === L && L.extra) L.extra.load(); // the lines beside a script are its words too
  } catch (e) {
    toast(errorText(e), "error");
  }
}

// ----------------------------------------------------------------------------- versions deleted
/** What the message adds for the files that were not deleted: " Its file was not deleted: still used elsewhere." */
function keptWords(kept, count) {
  const byReason = new Map();
  for (const x of kept) byReason.set(x.reason, [...(byReason.get(x.reason) || []), x.v]);
  return [...byReason].map(([reason, vs]) => {
    const files = count === 1 ? "Its file was" : vs.length === 1 ? `The file of ${vs[0]} was` : `The files of ${vs.join(", ")} were`;
    return ` ${files} not deleted: ${reason}.`;
  }).join("");
}

/**
 * One press removes exactly the versions `names`; which: one of them, "older" or "all". The server keeps a copy of the files and the ledger
 * first (Backup on the world page) and removes nothing when it cannot; Undo in the notice puts it back.
 */
async function remove(L, kind, which, names, done) {
  if (L.removing) return;
  L.removing = true;
  let res = null;
  try {
    res = await api.set(L.project, { op: "text.remove", scope: scopeOf(L, kind), kind, v: which, expect: names });
  } catch (e) {
    toast(refusalWords(e), "error");
  }
  L.removing = false;
  if (!res) return;
  toastUndo(L.ctx, `${done} A copy is kept on the world page, under Backup.${keptWords(arr(res.kept), names.length)}`, { n: res.change && res.change.n });
  L.chosen[kind] = null; // show the one in use
  if (live === L) await after(L);
}

// ----------------------------------------------------------------------------- the film's song file
/** The sound files that wait in the world's inbox, to be used without sending them again. */
async function soundsWaiting(L) {
  const refs = await api.refs(L.project, L.film);
  return arr(refs && refs.inbox).filter((f) => f && f.exists && f.kind === "audio" && f.path);
}

/** The film's song from a file on this PC: sent to the world, then set on the film. Nothing else has to be there yet. */
async function takeSong(L, files) {
  const f = files[0];
  if (!f || L.songBusy) return;
  if (!AUDIO_NAME.test(f.name)) return void toast("That is not a sound file. A song is a wav, mp3, flac, ogg or m4a.", "error");
  L.songBusy = "Sending 0%";
  paintSong(L);
  try {
    const sent = await api.uploadBeside(L.project, f, (x) => {
      L.songBusy = `Sending ${Math.round(x * 100)}%`;
      if (L.songState) L.songState.textContent = L.songBusy;
    });
    await setSong(L, sent.file.path);
  } catch (e) {
    toast(refusalWords(e), "error");
  }
  L.songBusy = "";
  if (live === L) paintSong(L);
}

async function setSong(L, file) {
  const res = await api.filmSong(L.project, { film: L.data.film, file });
  toastUndo(L.ctx, file ? "The song is on the film. It plays under every scene on Cut." : "The song is off the film. Its file stays.", { n: res.n });
  if (live === L) await after(L);
}

/** Attach: a file of this PC, or a sound that waits in the world's inbox. */
function attachSong(L) {
  const waiting = h("div", { class: "col" });
  const picker = h("input", { type: "file", accept: ".wav,.mp3,.flac,.ogg,.m4a", class: "lib-hidden", attrs: { tabindex: "-1", "aria-hidden": "true" },
    on: { change: () => { const files = [...picker.files]; m.close(); takeSong(L, files); } } });
  const m = modal({ title: "Attach the film's song", body: [
    h("div", { class: "row wrap" }, button(act("upload", "Choose a File"), { onClick: () => picker.click() }), h("span", { class: "muted" }, "or drop one anywhere on the page"), picker), waiting],
  actions: [{ label: act("cancel"), kind: "ghost" }] });
  soundsWaiting(L).then((found) => {
    if (found.length) add(waiting, h("div", { class: "small muted" }, "Sound already in this world's inbox"),
      found.map((f) => h("div", { class: "row wrap" }, h("span", { class: "truncate" }, f.name), button(act("attach"), { small: true, onClick: () => { m.close(); attempt(() => setSong(L, f.path)); } }))));
  }, none); // choosing a file still works
}

/** The finished song of the film, and the two presses on it. */
function paintSong(L) {
  const song = L.data && L.data.film_song;
  const busy = L.songBusy;
  const f = song && song.file;
  L.songState = busy ? h("span", { class: "muted", attrs: { role: "status" } }, busy) : null;
  add(clear(L.songBox),
    busy ? h("div", { class: "row" }, spinner(), L.songState)
      : !song ? h("p", { class: "muted" }, "No song file is attached. You can drop one anywhere on this page.")
        : [h("div", { class: "row wrap" }, h("span", { class: "st-song-name" }, song.label),
          song.seconds ? h("span", { class: "small muted" }, `${Math.floor(song.seconds / 60)}:${String(Math.floor(song.seconds % 60)).padStart(2, "0")}`) : null),
        f && f.exists && f.url ? h("audio", { src: f.url, controls: true, preload: "metadata" }) : h("p", { class: "small red" }, "Its file is not on this PC."),
        h("p", { class: "small muted" }, "It plays under every scene on Cut.")],
    h("div", { class: "row wrap" },
      button(act("attach"), { small: true, disabled: Boolean(busy), title: busy ? "A file is being sent." : "A sound file of yours. It takes the place of the one there is.", onClick: () => attachSong(L) }),
      button(act("detach"), { small: true, disabled: Boolean(busy) || !song, title: busy ? "A file is being sent." : song ? "Takes it off the film. Its file stays." : "No song file is attached.", onClick: () => attempt(() => setSong(L, "")) })));
}

const carriesFiles = (e) => !!e.dataTransfer && [...(e.dataTransfer.types || [])].includes("Files");

/**
 * A text step: `kinds`, the first of them the page's own, and `extra(L)` -> {el, load(), fields()} beside it (Script's spoken lines).
 */
export function textPage(kinds, extra = null) {
  return {
    async mount(el, ctx) {
      const L = { el, main: h("div", { class: "stage" }, h("div", { class: "muted col-p" }, spinner(), " Reading...")), ctx, project: ctx.project, film: ctx.film, kinds, kind: kinds[0], data: null, chosen: {}, texts: new Map(), seq: 0, extra: null, arrival: null };
      live = L;
      arrive(L);
      if (kinds.includes("song")) { // a file dropped anywhere on the page is the film's song
        L.songBox = h("div", { class: "st-song" });
        L.drop = (e) => { if (carriesFiles(e)) { e.preventDefault(); if (e.type === "drop") takeSong(L, [...e.dataTransfer.files]); } };
        document.addEventListener("dragover", L.drop);
        document.addEventListener("drop", L.drop);
      }
      L.extra = extra ? extra(L) : null;
      el.classList.add("framed");
      el.appendChild(L.main);
      try {
        await refresh(L);
      } catch (e) {
        if (live === L) clear(L.main).appendChild(h("div", { class: "banner red" }, errorText(e)));
      }
      if (live === L && L.extra) L.extra.load();
    },
    async update(ctx) {
      const L = live;
      if (!L || ctx.project !== L.project) return;
      L.ctx = ctx;
      arrive(L);
      draw(L);
      try {
        await refresh(L);
      } catch {
        // the next poll says it again; the page keeps what it shows
      }
      if (live === L && L.extra) L.extra.load();
    },
    unmount() {
      if (live && live.drop) {
        document.removeEventListener("dragover", live.drop);
        document.removeEventListener("drop", live.drop);
      }
      if (live) live.el.classList.remove("framed");
      live = null;
    },
  };
}

export default textPage(["story", "song"]);
