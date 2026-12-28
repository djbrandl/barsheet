// barsheet: the Idea step (#/p/<world>/f/<film>/idea[/<kind>[:<version>]]) and the Script step, which is the same page over
// another text. One text is open: read at the left, with what it is made from, its version, what Claude added and what
// belongs to it (the film's song beside the idea, the spoken lines beside the script) at the right. Edit opens it where it
// stands and the bar holds the saves; what is typed and not saved is kept while they look elsewhere.

import { lookedUpList } from "../lookedup.js";
import { LINKS } from "../schema.js";
import { act, sign, wordsOf, byAi } from "../icons.js";
import { api } from "../api.js";
import { h, add, clear, fmt, button, errorText, refusalWords, toast, attempt, spinner } from "../ui.js";
import { versionSelect } from "../picker.js";
import { richText } from "../markdown.js";
import { activityItem, toastUndo, undoItem } from "../activity.js";
import { compareItem } from "../compare.js";
import { assumedCard, markAdded, fillAdded } from "../assumed.js";
import { keepItem, useButton } from "../verdicts.js";
import { stepHref, STEP_LABELS } from "../nav.js";
import { runOp } from "../form.js";
import { askDraft, boardPress } from "../routines.js";
import { clipItem, clipLine, openClipIdea } from "../clipidea.js";
import { setBar, afterSave } from "../bar.js";
import { redraw, plainHead, props, links, refList, columns } from "../thing.js";
import { say } from "../names.js";
import { ai } from "../models.js";

// kind -> [its name, the words for it in a sentence]
const WORDS = { story: ["Idea", "the idea"], script: ["Script", "the script"], song: ["Song brief", "the song brief"] };
const AUDIO_NAME = /\.(wav|mp3|flac|ogg|m4a)$/i;
const arr = (x) => (Array.isArray(x) ? x : []);
const vnum = (v) => Number(String(v).replace(/^v/, ""));
const cap = (s) => s[0].toUpperCase() + s.slice(1);
/** The versions older than the one in use. */
const olderOf = (block) => arr(block.versions).filter((x) => block.current && vnum(x.v) < vnum(block.current));

/** Whether the world or the open film says anything an idea could be drafted from. */
function hasBasis(L) {
  const d = L.ctx.data || {};
  const film = arr(d.films).find((f) => f.id === (L.data && L.data.film));
  return !!(film && (film.about || film.background || d.background));
}

let live = null; // {el, main, ctx, project, film, kinds, kind (the open one), data, chosen: {kind: v}, texts: Map path -> text, edit, busy, seq, extra, songBox}
const typed = new Map(); // world|scope|kind -> {v, base, start, text, note}: an edit that is not saved yet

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

function chosenOf(L, kind) {
  const block = blockOf(L, kind);
  const vs = arr(block.versions);
  const picked = L.chosen[kind];
  if (picked && vs.some((x) => x.v === picked)) return picked;
  return block.current || (vs.length ? vs[vs.length - 1].v : null);
}

/** The text of a version: the current one comes with the answer; another is read from its file. */
async function textOf(L, kind, version) {
  const block = L.data[kind];
  if (version.v === block.current && typeof block.text === "string") return block.text;
  if (!version.path) return null;
  if (!L.texts.has(version.path)) {
    L.texts.set(version.path, api.projectText(L.project, version.path).then((d) => d.text, () => null));
  }
  return L.texts.get(version.path);
}

/** The scope a mark, a note or a new version names: the song is the world's; an idea or script is the film's
 * (film:<fid>, as the story read gives it). */
const scopeOf = (L, kind) => (kind === "song" ? "project" : L.data.scope);

/** The thread a text is discussed in: film:<fid>/story or film:<fid>/script; the song's is the world's "song". */
const threadOf = (L, kind) => (kind === "song" ? "song" : `${L.data.scope}/${kind}`);
const editKey = (L, kind) => `${L.project}|${scopeOf(L, kind)}|${kind}`;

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
const addedIn = (L, kind, version) => ({ scope: scopeOf(L, kind), kind, v: version.v, seen: version.seen, items: arr(blockOf(L, kind).assumed), what: WORDS[kind][1], onDone: () => after(L) });

function facts(L, kind, version) {
  const [, words] = WORDS[kind];
  const block = blockOf(L, kind);
  const versions = arr(block.versions);
  const row = (label, node) => ({ key: label, label, node: h("div", { class: "props-say" }, node) });
  return h("div", {}, plainHead(cap(words), `${kind}:`), chainOf(L, kind),
    version ? props(L.ctx, threadOf(L, kind), [
      row("Version", versions.length > 1 ? versionSelect([...versions].reverse(), version.v, block.current, `Versions of ${words}`, (picked) => { L.chosen[kind] = picked; draw(L); }) : "The first one"),
      version.date ? row("Written", fmt.datetime(version.date)) : null,
      version.note && !/^from \w+ v\d+$/.test(version.note) ? row("Why", say(version.note)) : null, // that one is said by Made from
      arr(version.looked_up).length ? row("Looked up online", lookedUpList(version.looked_up)) : null,
      ...arr(version.notes).map((n) => row("Note", say(n.text || "")))]) : null,
    version && block.said ? h("p", { class: "muted" }, say(`${block.said}.`)) : null,
    kind === "story" ? clipLine(L.ctx, versions) : null,
    version && version.v === block.current ? assumedCard(L.ctx, addedIn(L, kind, version)) : null,
    kind === "story" && L.songBox ? [h("h2", {}, "The song"), L.songBox,
      h("p", {}, h("a", { class: "chip", href: stepHref(L.project, L.film, "idea", "song") }, blockOf(L, "song").current ? "Song brief" : "Write the song brief"))] : null,
    kind === "song" ? h("p", { class: "muted" }, "What the music should be, for you to make by hand: style, lyrics or instrumental, length, where the hits fall. Every film of the world shares it.") : null,
    kind === L.kinds[0] && L.extra ? L.extra.el : null);
}

/** Nothing written yet: what can start it. */
function emptyWords(L, kind) {
  if (kind === "script" && !blockOf(L, "story").current) return "The idea comes first. Write it on the Idea page, or write the script here straight away.";
  if (kind === "script") return `${ai()} can draft it from the idea, or write it yourself.`;
  return "Nothing is written yet.";
}

function draw(L) {
  if (!L.data) return;
  const kind = L.kind;
  const [, words] = WORDS[kind];
  const block = blockOf(L, kind);
  const v = chosenOf(L, kind);
  const version = arr(block.versions).find((x) => x.v === v) || null;
  const key = editKey(L, kind);
  if (kind === "story" && !version && !typed.has(key)) typed.set(key, { v: null, base: null, over: false, start: "", text: "", note: "", first: true }); // the first idea: its box is open from the start
  else if (version && typed.has(key) && typed.get(key).first && !typed.get(key).text.trim()) typed.delete(key); // Claude wrote one meanwhile
  else if (version && typed.has(key) && typed.get(key).first) Object.assign(typed.get(key), { first: false, v: version.v, base: version.seen }); // and words are in the box: they would be a version beside it
  L.edit = typed.get(key) || null;
  L.ctx.setFocus({ view: STEP_OF[L.kinds[0]], label: words, thread: arr(block.versions).length ? threadOf(L, kind) : null });
  redraw(L.main, [kind, v, !!L.edit, L.edit ? null : block, L.edit && L.edit.first, hasBasis(L), L.edit ? null : arr(L.ctx.data && L.ctx.data.scenes).map((s) => [s.id, s.name]), !!blockOf(L, "script").current, !!blockOf(L, "song").current], () => {
    const text = h("div", { class: "st-text" });
    const left = L.edit ? editor(L, kind) : h("div", {}, version ? text : h("div", { class: "st-none" }, h("p", {}, `No ${words.replace(/^the /, "")} yet.`), h("p", { class: "muted" }, emptyWords(L, kind))));
    if (version && !L.edit) {
      text.appendChild(h("div", { class: "muted" }, spinner(), " Reading..."));
      textOf(L, kind, version).then((said) => {
        if (!text.isConnected) return;
        if (typeof said === "string") {
          const of = version.v === block.current ? addedIn(L, kind, version) : { items: [] };
          richText(text, markAdded(kind === "script" ? said.replace(/^(#+[ \t]*)s0*(\d+)\b[.:]?/gim, "$1Scene $2.") : said, of.items)); // a heading's code is said as its number
          fillAdded(L.ctx, text, of);
        }
        else clear(text).appendChild(h("p", { class: "red" }, "The file could not be read."));
      });
    }
    return columns(left, facts(L, kind, version));
  });
  if (L.edit) editBar(L, kind);
  else readBar(L, kind, version);
}

const STEP_OF = { story: "idea", script: "script" };

/** What comes after this text: Claude drafts it when it is not there yet, else the way to it. */
function nextStep(L, kind) {
  const film = L.data.film;
  const scenes = arr(L.ctx.data && L.ctx.data.scenes).length; // the open film's
  const [there, routine, draft, step] = kind === "story"
    ? [blockOf(L, "script").current, "script-from-story", "Draft the script", "script"]
    : [scenes, "script-to-scenes", "Draft the scenes", "storyboard"];
  return there ? { label: act("open", `Next: ${STEP_LABELS[step]}`), href: stepHref(L.project, film, step) }
    : { label: act("write_ai", `Next: ${draft[0].toLowerCase()}${draft.slice(1)}`), title: `${ai()} writes a first draft; what it writes is then the one in use`, onClick: () => askDraft(L.ctx, routine, film) };
}

/** The one step after this text by itself, as a row of More. */
function justNext(L, kind) {
  const n = nextStep(L, kind);
  return n.href ? [n.label, () => L.ctx.navigate(n.href)] : [act("write_ai", wordsOf(n.label).replace("Next: draft", "Draft only")), n.onClick];
}

/** Ask AI about a text: the words in its box when it is open, else those of the version shown. */
async function askText(L, kind, version) {
  const [, words] = WORDS[kind];
  const e = L.edit;
  const v = e ? e.v : version && version.v;
  const said = e ? e.text : version ? await textOf(L, kind, version) : "";
  if (live !== L) return;
  const value = typeof said === "string" ? said : "";
  const saved = e ? e.start : value;
  L.ctx.askAi(threadOf(L, kind), words, { title: words, fields: [{ key: kind, label: `${cap(words)}${v ? `, version ${vnum(v)}` : ", not written yet"}`, value, saved, changed: value !== saved }] });
}

function readBar(L, kind, version) {
  const [, words] = WORDS[kind];
  const block = blockOf(L, kind);
  const versions = arr(block.versions);
  const at = { scope: scopeOf(L, kind), kind, what: words };
  const write = { label: act("write", version ? "Edit" : "Write it"), onClick: () => edit(L, kind, version) };
  if (!version) {
    const draft = kind === "script" && blockOf(L, "story").current ? { label: act("write_ai", `Draft ${words}`), onClick: () => askDraft(L.ctx, "script-from-story", L.data.film) } : null;
    const all = draft && boardPress(L.ctx);
    return setBar({ state: `No ${words.replace(/^the /, "")} yet.`, what: words, others: draft ? [all ? draft : null, write] : [],
      main: all || draft || write, ask: () => askText(L, kind, null), more: [undoItem(L.ctx, threadOf(L, kind), words)] });
  }
  const inUse = version.v === block.current;
  const use = inUse ? null : useButton(L.project, at, version, () => after(L));
  if (use) { use.classList.remove("small"); use.classList.add("primary"); }
  setBar({
    state: inUse ? "This is the version in use." : `An earlier version. Version ${vnum(block.current)} is in use.`,
    main: inUse ? (kind === "song" ? null : boardPress(L.ctx) || nextStep(L, kind)) : use, others: [write], what: words, ask: () => askText(L, kind, version),
    more: [inUse && kind !== "song" && boardPress(L.ctx) ? justNext(L, kind) : null, keepItem(L.project, at, version, () => after(L)),
      compareItem(L.ctx, { scope: scopeOf(L, kind), kind, what: words, count: versions.length, v: version.v }),
      kind === "story" ? clipItem(L.ctx, "Start again from a clip") : null,
      undoItem(L.ctx, threadOf(L, kind), words), activityItem(L.ctx, threadOf(L, kind), words),
      !inUse ? [act("remove", "Remove this version"), () => removeVersions(L, kind, version.v, [version.v])]
        : olderOf(block).length ? [act("remove", `Remove the older versions (${olderOf(block).length})`), () => removeVersions(L, kind, "older", olderOf(block).map((x) => x.v))] : null,
      inUse ? [act("clear", `Wipe ${words}`), () => wipe(L, kind, versions.map((x) => x.v))] : null],
  });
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

// ----------------------------------------------------------------------------- changing it where it stands
async function edit(L, kind, version) {
  const start = version ? await textOf(L, kind, version) : "";
  if (live !== L) return;
  const block = blockOf(L, kind);
  const whole = typeof start === "string"; // a file that could not be read is never written over
  typed.set(editKey(L, kind), { v: version ? version.v : null, base: version && version.seen, over: !!version && version.v === block.current && whole, start: whole ? start : "", text: whole ? start : "", note: "" });
  draw(L);
  const box = L.main.querySelector(".st-edit");
  if (box) box.focus();
}

function editor(L, kind) {
  const e = L.edit;
  const [, words] = WORDS[kind];
  const area = h("textarea", { class: "textarea st-edit", placeholder: e.first ? "What is it about? Who, where, and what changes. A few lines will do." : "", attrs: { "aria-label": `The text of ${words}` }, on: { input: () => { e.text = area.value; } } });
  area.value = e.text;
  const why = h("input", { class: "input", type: "text", placeholder: "Why you changed it (optional)", attrs: { "aria-label": "Why you changed it (optional)" }, on: { input: () => { e.note = why.value; } } });
  why.value = e.note;
  return h("div", { class: "st-editor" }, area, e.v ? why : null, L.out = h("div", { class: "fm-out" }));
}

function editBar(L, kind) {
  const e = L.edit;
  const block = blockOf(L, kind);
  const fresh = { label: act("save", "Save as a new version"), onClick: () => save(L, kind, false) };
  const over = { label: act("save"), onClick: () => save(L, kind, true) };
  if (e.first) {
    return setBar({ state: hasBasis(L) ? `Write it here, or let ${ai()} draft it from what you wrote about the film.` : "Write it here, or start from a clip.", main: { ...fresh, label: act("save", "Save the idea") }, what: "the idea",
      others: [{ label: act("new", "Start from a clip"), title: `Gemini reads the clip as a story, then ${ai()} writes an idea from it: shows what is uploaded first`, onClick: () => openClipIdea(L.ctx) },
        hasBasis(L) ? { label: act("write_ai", `Have ${ai()} draft it`), onClick: () => askDraft(L.ctx, "story-from-idea", L.data.film) } : null].filter(Boolean),
      ask: () => askText(L, kind, null), more: [undoItem(L.ctx, threadOf(L, kind), "the idea")] });
  }
  setBar({
    state: !e.v ? "Saving writes the first version." : e.over ? `You are changing version ${vnum(e.v)}.` : `Saving writes a new version; version ${vnum(e.v)} stays.`,
    main: e.over ? over : { ...fresh, label: e.v ? fresh.label : act("save", "Save") }, what: "saving",
    others: [{ label: act("cancel"), onClick: () => { typed.delete(editKey(L, kind)); draw(L); } }, e.over ? fresh : null].filter(Boolean),
    ask: () => askText(L, kind, null),
    more: [[byAi(act("ask", `Save, and have ${ai()} look at what else it touches`)), () => save(L, kind, e.over, true)]],
  });
  if (e.over && block.current !== e.v) e.over = false; // another version came into use meanwhile
}

async function save(L, kind, over, review = false) {
  const e = L.edit;
  const [, words] = WORDS[kind];
  if (L.busy || !e) return;
  if (!e.text.trim()) return void add(clear(L.out), h("div", { class: "hint red" }, "The text is empty."));
  L.busy = true;
  const body = { op: over ? "text.amend" : "text.new", scope: scopeOf(L, kind), kind, text: e.text };
  if (over) Object.assign(body, { v: e.v, base: e.base }); // refused when it changed since it was opened
  else if (e.v) body.parent = e.v;
  if (e.note.trim()) body.note = e.note.trim();
  const res = await runOp(L.project, body, { host: L.out, view: () => null });
  L.busy = false;
  if (res) {
    typed.delete(editKey(L, kind));
    L.chosen[kind] = null; // show the one in use
    if (live !== L) return;
    await after(L);
    afterSave(L.ctx, res, `${cap(words)} is saved.`, { review, after: () => after(L) });
    return;
  }
  if (over && live === L) {
    e.over = false;
    editBar(L, kind);
    add(L.out, h("p", {}, "What you typed is still in the box. Save as a new version keeps it beside what is there now."));
  }
}

/** Remove versions and their files. `which` is a version or "older"; `names` what it covers. */
const removeVersions = (L, kind, which, names) => remove(L, kind, which, names, `Removed ${names.length === 1 ? "that version" : `${names.length} versions`} of ${WORDS[kind][1]}.`);

/** Remove every version of a column, the current one included: the column is empty again. */
const wipe = (L, kind, names) => remove(L, kind, "all", names, `Wiped ${WORDS[kind][1]}. Scenes, beats and plans made from it stay as they are.`);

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
 * One press removes exactly the versions `names`. The server keeps a copy of the files and the ledger first (Backup on the
 * world page) and removes nothing when it cannot; Undo in the notice puts it back.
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

/** The finished song of the film: heard, replaced or taken off; with none, the place to drop it. */
function paintSong(L) {
  const box = L.songBox;
  const song = L.data && L.data.film_song;
  const busy = L.songBusy;
  const picker = h("input", { type: "file", accept: ".wav,.mp3,.flac,.ogg,.m4a", class: "lib-hidden", attrs: { tabindex: "-1", "aria-hidden": "true" },
    on: { change: () => { const files = [...picker.files]; picker.value = ""; takeSong(L, files); } } });
  const choose = (label) => button(act("upload", label), { small: true, onClick: () => picker.click() });
  clear(box);
  L.songState = null;
  if (busy) {
    L.songState = h("span", { class: "muted", attrs: { role: "status" } }, busy);
    add(box, h("div", { class: "tl-drop" }, spinner(), L.songState));
    return;
  }
  if (song) {
    const f = song.file;
    add(box,
      h("div", { class: "row wrap" }, h("span", { class: "st-song-name" }, song.label),
        song.seconds ? h("span", { class: "small muted" }, `${Math.floor(song.seconds / 60)}:${String(Math.floor(song.seconds % 60)).padStart(2, "0")}`) : null),
      f && f.exists && f.url ? h("audio", { src: f.url, controls: true, preload: "metadata" }) : h("p", { class: "small red" }, "Its file is not on this PC."),
      h("p", { class: "small muted" }, "It plays under every scene on Cut."),
      h("div", { class: "row wrap" }, choose("Use another file"),
        button(act("leave_out"), { small: true, kind: "ghost", onClick: () => attempt(() => setSong(L, "")) }), picker));
    return;
  }
  const waiting = h("div", { class: "col" });
  add(box, h("div", { class: "tl-drop" }, h("span", { class: "muted" }, "Drop the finished song here"), choose("Choose a file"), picker), waiting);
  soundsWaiting(L).then((found) => {
    if (live !== L || !waiting.isConnected || !found.length) return;
    add(waiting, h("div", { class: "small muted" }, "Sound already in this world's inbox"),
      found.map((f) => h("div", { class: "row wrap" }, h("span", { class: "truncate" }, f.name),
        button(act("use"), { small: true, onClick: () => attempt(() => setSong(L, f.path)) }))));
  }, () => {}); // the drop still works
}

const carriesFiles = (e) => !!e.dataTransfer && [...(e.dataTransfer.types || [])].includes("Files");

/**
 * A text step: `kinds`, the first of them the page's own, and `extra(L)` -> {el, load()} beside it (Script's spoken lines).
 */
export function textPage(kinds, extra = null) {
  return {
    async mount(el, ctx) {
      const L = { el, main: h("div", { class: "stage" }, h("div", { class: "muted col-p" }, spinner(), " Reading...")), ctx, project: ctx.project, film: ctx.film, kinds, kind: kinds[0], data: null, chosen: {}, texts: new Map(), edit: null, busy: false, seq: 0, extra: null, arrival: null };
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
