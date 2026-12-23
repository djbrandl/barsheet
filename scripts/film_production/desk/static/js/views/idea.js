// barsheet: the Idea step (#/p/<world>/f/<film>/idea[/<kind>:<version>]). The film's idea (its `story` slot) beside the world's song
// brief: their versions as a dropdown beside the name, the chosen version's text as text, "Edit" (text.new for a new
// version, text.amend for the current one in place), the press for the next step, and the rest under More. A text is changed
// two ways: by hand with Edit, or by telling Claude in the chat. The columns are shared with the Script step (textPage).

import { api } from "../api.js";
import { h, add, clear, fmt, button, emptyState, errorText, refusalWords, toast, attempt, modal, moreMenu, spinner, versionSelect } from "../ui.js";
import { titled } from "../icons.js";
import { richText } from "../markdown.js";
import { activityItem, toastUndo, undoItem } from "../activity.js";
import { compareItem } from "../compare.js";
import { assumedCard } from "../assumed.js";
import { keepItem, useButton } from "../verdicts.js";
import { stepHref } from "../nav.js";
import { ramifyToggle, runOp } from "../form.js";
import { draftButton } from "../routines.js";
import { clipButton, clipItem, clipLine } from "../clipidea.js";

// kind -> [column title, the words for it in a sentence]
const WORDS = { story: ["Idea", "the idea"], script: ["Script", "the script"], song: ["Song brief", "the song brief"] };
const AUDIO_NAME = /\.(wav|mp3|flac|ogg|m4a)$/i;
const arr = (x) => (Array.isArray(x) ? x : []);
const vnum = (v) => Number(String(v).replace(/^v/, ""));
/** The number a new version gets: the server says it when a removed number must not be given again. */
const nextOf = (block) => `v${block.next || Math.max(0, ...arr(block.versions).map((x) => vnum(x.v))) + 1}`;
/** The versions older than the one in use. */
const olderOf = (block) => arr(block.versions).filter((x) => block.current && vnum(x.v) < vnum(block.current));

/** Whether the world or the open film says anything an idea could be drafted from. */
function hasBasis(L) {
  const d = L.ctx.data || {};
  const film = arr(d.films).find((f) => f.id === (L.data && L.data.film));
  return !!(film && (film.about || film.background || d.background));
}

/** An empty column's sentence, and the first draft it can be given from the step before. */
function emptyColumn(L, kind, words) {
  const idea = !!(L.data.story && L.data.story.current); // a retired idea is nothing to draft from
  const draft = kind === "story" && hasBasis(L)
    ? draftButton(L.ctx, "story-from-idea", L.data.film, "Draft the idea from the background")
    : kind === "script" && idea
      ? draftButton(L.ctx, "script-from-story", L.data.film, "Draft the script from the idea")
      : null;
  return [
    draft ? h("div", { class: "row wrap st-routines" }, draft) : null, // the first draft sits on top of the empty step
    emptyState(kind === "script" && !idea
      ? "No script yet. The idea comes first: write it on the Idea step."
      : `No ${words.replace(/^the /, "")} yet. Write the first version to start.`),
    kind === "story"
      ? h("div", { class: "row wrap st-routines" }, clipButton(L.ctx, "Start from a clip"))
      : null,
  ];
}

let live = null; // {el, ctx, project, film, kinds, data, sig, chosen: {kind: v}, texts: Map path -> text, cols: {}, busy, seq, extra}

async function refresh(L) {
  const mine = ++L.seq;
  const d = await api.story(L.project, L.film);
  if (live !== L || mine !== L.seq) return;
  L.data = d;
  const sig = JSON.stringify([d, hasBasis(L)]);
  if (sig === L.sig) return;
  L.sig = sig;
  L.texts = new Map();
  for (const kind of L.kinds) paintColumn(L, kind);
  const song = JSON.stringify(d.film_song || null);
  if (L.songBox && song !== L.songSig) { // else it stays as it is: it may be playing
    L.songSig = song;
    paintSong(L);
  }
}

/** The address can name a version (story:v2): shown when the director goes there; the dropdown moves on from it. */
function arrive(L) {
  const [kind, v] = String(L.ctx.item || "").split(":");
  if (L.arrival === L.ctx.arrival || !v || !L.kinds.includes(kind)) return;
  L.arrival = L.ctx.arrival;
  L.chosen[kind] = v;
  if (L.data) paintColumn(L, kind);
}

function chosenOf(L, kind) {
  const block = L.data[kind] || { versions: [] };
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

/** The thread a column is discussed in: film:<fid>/story or film:<fid>/script; the song's is the world's "song". */
const threadOf = (L, kind) => (kind === "song" ? "song" : `${L.data.scope}/${kind}`);

/** What comes after this text: Claude drafts it when it is not there yet, else the way to it. */
function nextStep(L, kind) {
  const film = L.data.film;
  const scenes = arr(L.ctx.data && L.ctx.data.scenes).length; // the open film's
  const [there, routine, draft, step, name] = kind === "story"
    ? [L.data.script && L.data.script.current, "script-from-story", "Next: draft the script", "script", "Next: Script"]
    : [scenes, "script-to-scenes", "Next: draft the scenes", "storyboard", "Next: Storyboard"];
  return there ? h("a", { class: "btn small primary", href: stepHref(L.project, film, step) }, name) : draftButton(L.ctx, routine, film, draft);
}

function paintColumn(L, kind) {
  const col = L.cols[kind];
  const [label, words] = WORDS[kind];
  const block = L.data[kind] || { versions: [], current: null, text: null };
  const versions = arr(block.versions);
  const v = chosenOf(L, kind);
  const version = versions.find((x) => x.v === v) || null;
  const active = document.activeElement;
  const hadFocus = !!(active && col.contains(active) && active.classList.contains("ver-select"));
  const textBox = h("div", { class: "st-text" });
  const at = { scope: L.data && scopeOf(L, kind), kind, what: words };
  clear(col);
  add(col,
    h("div", { class: "row wrap st-head" },
      h("h2", { class: "st-title" }, titled(label)),
      versions.length
        ? versionSelect([...versions].reverse(), v, block.current, `${label} versions`, (picked) => { L.chosen[kind] = picked; paintColumn(L, kind); })
        : null,
      h("span", { class: "row st-acts" },
        button(versions.length ? "Edit" : "Write the first version", { small: true, onClick: () => edit(L, kind, version) }),
        version && version.v !== block.current ? useButton(L.project, at, version, () => after(L)) : null,
        moreMenu(words, [...(version ? [
          keepItem(L.project, at, version, () => after(L)),
          compareItem(L.ctx, { scope: scopeOf(L, kind), kind, what: words, count: versions.length, v }),
          version.v !== block.current
            ? ["Remove this version", () => removeVersions(L, kind, version.v, [version.v])]
            : olderOf(block).length ? [`Remove older versions (${olderOf(block).length})`, () => removeVersions(L, kind, "older", olderOf(block).map((x) => x.v))] : null,
          version.v === block.current ? [`Wipe ${words}`, () => wipe(L, kind, versions.map((x) => x.v))] : null,
          kind === "story" ? clipItem(L.ctx, "Start again from a clip") : null,
        ] : []), undoItem(L.ctx, threadOf(L, kind), words), versions.length ? activityItem(L.ctx, threadOf(L, kind), words) : null]),
        version && version.v === block.current && kind !== "song" ? nextStep(L, kind) : null)),
    kind === "story" ? clipLine(L.ctx, versions) : null,
    kind === "song"
      ? h("div", { class: "row wrap" },
          h("span", { class: "small faint" }, "The world's brief for the music you make by hand: style, lyrics or instrumental, length, where the hits fall. Every film of the world shares it."))
      : null,
    versions.length ? null : emptyColumn(L, kind, words),
    version
      ? h("p", { class: "small muted", title: version.path || "" }, version.v === block.current
          ? "To change it, press Edit, or tell Claude in the chat."
          : `You are reading ${version.v}${version.date ? ` of ${fmt.date(version.date)}` : ""}. ${block.current ? `${block.current} is the one in use.` : ""}`)
      : null,
    version && block.said ? h("div", { class: "small muted" }, `${block.said}.`) : null,
    version && version.note ? h("div", { class: "small muted" }, version.note) : null,
    version ? arr(version.notes).map((n) => h("div", { class: "small faint" }, [n.date ? fmt.date(n.date) : "", n.text || ""].filter(Boolean).join(" · "))) : null,
    version && version.v === block.current
      ? assumedCard(L.ctx, { scope: scopeOf(L, kind), kind, v: version.v, seen: version.seen, items: block.assumed, what: words, onDone: () => after(L) })
      : null,
    version ? textBox : null);
  if (version) {
    textBox.appendChild(h("div", { class: "muted small" }, spinner(), " Reading..."));
    textOf(L, kind, version).then((text) => {
      if (!textBox.isConnected) return;
      if (typeof text === "string") richText(textBox, text);
      else clear(textBox).appendChild(h("p", { class: "small red" }, "The file could not be read."));
    });
  }
  if (hadFocus) {
    const again = col.querySelector(".ver-select");
    if (again) again.focus({ preventScroll: true });
  }
}

async function after(L) {
  try {
    await L.ctx.refreshProject();
    if (live === L) await refresh(L);
  } catch (e) {
    toast(errorText(e), "error");
  }
}

/**
 * The text of the chosen version in a box: saved as the next version, or, on the current one, over itself. With no
 * version yet it writes the first.
 */
async function edit(L, kind, version) {
  const project = L.project;
  const block = L.data[kind] || { versions: [], current: null };
  const words = WORDS[kind][1];
  const start = version ? await textOf(L, kind, version) : "";
  if (live !== L) return;
  const current = !!version && version.v === block.current;
  const inPlace = current && typeof start === "string"; // a file that could not be read is never written over
  const next = nextOf(block);
  const about = !version
    ? `Save writes the first version of ${words}.`
    : inPlace
      ? `Save changes ${version.v} itself. Save as a new version keeps ${version.v} and writes ${next}.`
      : current
        ? `The file of ${version.v} could not be read, so it is not changed. Save as a new version writes ${next}.`
        : `${version.v} is not the one in use, so it is edited as a new one: Save as a new version keeps ${version.v} and writes ${next}.`;
  const area = h("textarea", { class: "textarea st-edit", rows: 22, attrs: { "aria-label": `The text of ${words}` } });
  area.value = area.defaultValue = typeof start === "string" ? start : "";
  const note = h("input", { class: "input", type: "text", attrs: { "aria-label": "Note (optional)" } });
  const out = h("div", { class: "fm-out" });
  const ramify = ramifyToggle();
  let busy = false;
  let m = null;
  const save = async (amend) => {
    if (busy) return;
    if (!area.value.trim()) return add(clear(out), h("div", { class: "hint red" }, "The text is empty."));
    busy = true;
    for (const b of m.buttons.slice(1)) b.disabled = true;
    const body = { op: amend ? "text.amend" : "text.new", scope: scopeOf(L, kind), kind, text: area.value };
    if (amend) Object.assign(body, { v: version.v, base: version.seen }); // refused when it changed since it was opened
    else if (version) body.parent = version.v;
    if (note.value.trim()) body.note = note.value.trim();
    const res = await runOp(project, body, { host: out, ramify });
    busy = false;
    for (const b of m.buttons.slice(1)) b.disabled = false;
    if (res) {
      m.close();
      toast(amend ? `${version.v} of ${words} is saved.` : `The new version of ${words} is the one in use.`, "ok");
      L.chosen[kind] = null; // show the one in use
      if (live === L) await after(L);
      return;
    }
    if (!amend || live !== L) return;
    await after(L); // the page behind shows what the version holds now; what they typed stays in the box
    const there = arr((L.data[kind] || {}).versions).find((x) => x.v === version.v);
    if (m.el.isConnected && there && there.seen !== version.seen) {
      add(out, h("p", { class: "small" }, `What you typed is still in the box. Save as a new version keeps it beside what ${version.v} holds now.`));
    }
  };
  const actions = [{ label: "Cancel", kind: "ghost" }];
  if (!version) actions.push({ label: "Save", kind: "primary", onClick: () => save(false) });
  else actions.push({ label: "Save as a new version", kind: inPlace ? "" : "primary", onClick: () => save(false) });
  if (inPlace) actions.push({ label: "Save", kind: "primary", onClick: () => save(true) });
  m = modal({
    title: version ? `Edit ${words}, ${version.v}` : `The first version of ${words}`,
    wide: true,
    body: [
      h("p", { class: "small muted" }, about),
      area,
      h("div", { class: "field" }, h("label", {}, "Note (optional)"), note),
      ramify.el,
      out,
    ],
    actions,
  });
  // Enter in the note never writes over a version: it saves a new one
  note.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); save(false); } });
}

/** Remove versions and their files. `which` is a version or "older"; `names` what it covers. */
const removeVersions = (L, kind, which, names) => remove(L, kind, which, names, `Removed ${names.join(", ")} of ${WORDS[kind][1]}.`);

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
  toastUndo(L.ctx, `${done} The copy is listed on the world page, under Backup.${keptWords(arr(res.kept), names.length)}`, { n: res.change && res.change.n });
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
    let sent = null;
    for (let n = 1; !sent; n++) { // a file of that name waits in the inbox: this one goes beside it under the next
      const name = n === 1 ? f.name : f.name.replace(/(\.[^.]+)$/, `_${n}$1`);
      try {
        sent = await api.upload(L.project, n === 1 ? f : new File([f], name, { type: f.type }), (x) => {
          L.songBusy = `Sending ${Math.round(x * 100)}%`;
          if (L.songState) L.songState.textContent = L.songBusy;
        });
      } catch (e) {
        if (e.status !== 409 || n > 20) throw e;
      }
    }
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
  const choose = (label) => button(label, { small: true, onClick: () => picker.click() });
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
      h("p", { class: "small muted" }, "This film's song. It plays under every scene on Cut, in step from one to the next."),
      h("div", { class: "row wrap" }, choose("Replace the song"),
        button("Remove the song", { small: true, onClick: () => attempt(() => setSong(L, "")) }), picker));
    return;
  }
  const waiting = h("div", { class: "col" });
  add(box, h("div", { class: "tl-drop" }, h("span", { class: "muted" }, "Drop the finished song here"), choose("Choose a file"), picker), waiting);
  soundsWaiting(L).then((found) => {
    if (live !== L || !waiting.isConnected || !found.length) return;
    add(waiting, h("div", { class: "small muted" }, "Sound already in this world's inbox"),
      found.map((f) => h("div", { class: "row wrap" }, h("span", { class: "truncate" }, f.name),
        button("Use this one", { small: true, onClick: () => attempt(() => setSong(L, f.path)) }))));
  }, () => {}); // the drop still works
}

const carriesFiles = (e) => !!e.dataTransfer && [...(e.dataTransfer.types || [])].includes("Files");
/** A file dropped beside the song's column would make the browser open it and leave the desk. */
const dropGuard = (e) => { if (carriesFiles(e)) e.preventDefault(); };

/**
 * A text step: one column per kind (story, script, song), and `extra(L)` -> {el, load()} under them (Script's spoken
 * lines). `focus` names the page for Claude.
 */
export function textPage(kinds, focus, extra = null) {
  return {
    async mount(el, ctx) {
      const L = { el, ctx, project: ctx.project, film: ctx.film, kinds, data: null, sig: "", chosen: {}, texts: new Map(), cols: {}, busy: false, seq: 0, extra: null, arrival: null };
      live = L;
      arrive(L);
      for (const kind of kinds) L.cols[kind] = h("section", { class: "st-col", attrs: { "aria-label": WORDS[kind][0] } });
      let song = null;
      if (kinds.includes("song")) { // the film's song stands over the world's brief; a drop anywhere in its column takes it
        L.songBox = h("div", { class: "st-song" });
        song = h("section", { class: "st-col", attrs: { "aria-label": "Song" }, on: {
          dragover: (e) => { if (carriesFiles(e)) { e.preventDefault(); song.classList.add("over"); } },
          dragleave: (e) => { if (!song.contains(e.relatedTarget)) song.classList.remove("over"); },
          drop: (e) => { if (carriesFiles(e)) { e.preventDefault(); song.classList.remove("over"); takeSong(L, [...e.dataTransfer.files]); } },
        } }, h("div", { class: "row wrap st-head" }, h("h2", { class: "st-title" }, titled("Song"))), L.songBox);
        document.addEventListener("dragover", dropGuard);
        document.addEventListener("drop", dropGuard);
      }
      L.extra = extra ? extra(L) : null;
      el.appendChild(h("div", { class: "st-page" }, h("div", { class: "st" }, kinds.map((k) => (k === "song" ? h("div", { class: "st-stack" }, song, L.cols[k]) : L.cols[k]))), L.extra ? L.extra.el : null));
      add(L.cols[kinds[0]], h("div", { class: "muted" }, spinner(), " Reading..."));
      ctx.setFocus({ view: kinds[0] === "story" ? "idea" : "script", label: focus });
      try {
        await refresh(L);
      } catch (e) {
        if (live === L) clear(L.cols[kinds[0]]).appendChild(h("div", { class: "banner red" }, errorText(e)));
      }
      if (live === L && L.extra) L.extra.load();
    },
    async update(ctx) {
      const L = live;
      if (!L || ctx.project !== L.project) return;
      L.ctx = ctx;
      arrive(L);
      try {
        await refresh(L);
      } catch {
        // the next poll says it again; the page keeps what it shows
      }
      if (live === L && L.extra) L.extra.load();
    },
    unmount() {
      document.removeEventListener("dragover", dropGuard);
      document.removeEventListener("drop", dropGuard);
      live = null;
    },
  };
}

export default textPage(["story", "song"], "the idea of the film and the world's song brief");
