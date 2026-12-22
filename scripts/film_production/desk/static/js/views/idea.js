// barsheet: the Idea step (#/p/<world>/f/<film>/idea[/<kind>:<version>]). The film's idea (its `story` slot) beside the world's song
// brief: their versions as a dropdown beside the name, the chosen version's text as text, "Edit" (text.new for a new
// version, text.amend for the current one in place), removal of versions and the wipe of a column (text.remove), a
// first draft from the step before on an empty column, the verdict buttons on a version waiting on the director, Activity and Discuss. The columns are shared with the Script step (textPage).

import { api } from "../api.js";
import { h, add, clear, fmt, button, emptyState, errorText, toast, modal, moreMenu, spinner, discussButton, versionSelect } from "../ui.js";
import { activityButton, undoItem } from "../activity.js";
import { compareItem } from "../compare.js";
import { assumedCard } from "../assumed.js";
import { ruleVersion } from "../verdicts.js";
import { ruleItem, ruleKey } from "../keys.js";
import { ramifyToggle, runOp } from "../form.js";
import { routineButton, draftButton } from "../routines.js";

// kind -> [column title, the words for it in a sentence]
const WORDS = { story: ["Idea", "the idea"], script: ["Script", "the script"], song: ["Song brief", "the song brief"] };
const AUDIO_NAME = /\.(wav|mp3|flac|ogg|m4a)$/i;
const arr = (x) => (Array.isArray(x) ? x : []);
const vnum = (v) => Number(String(v).replace(/^v/, ""));
/** The number a new version gets: the server says it when a removed number must not be given again. */
const nextOf = (block) => `v${block.next || Math.max(0, ...arr(block.versions).map((x) => vnum(x.v))) + 1}`;
/** The versions older than the current one. */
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
      ? h("div", { class: "row wrap st-routines" },
          draft ? null : routineButton(L.ctx, "story-from-idea", "Run the routine: story from an idea"),
          routineButton(L.ctx, "story-from-reference", "Run the routine: story from a reference clip"))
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

/** The scope a verdict, a note or a new version names: the song is the world's; an idea or script is the film's
 * (film:<fid>, as the story read gives it). */
const scopeOf = (L, kind) => (kind === "song" ? "project" : L.data.scope);

/** The thread a column is discussed in: film:<fid>/story or film:<fid>/script; the song's is the world's "song". */
const threadOf = (L, kind) => (kind === "song" ? "song" : `${L.data.scope}/${kind}`);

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
  const waits = !!version && version.v === block.current && version.verdict === "pending";
  const asItem = (el) => (waits ? ruleItem(el, `${kind}:${version.v}`, `${label} ${version.v}`) : el);
  clear(col);
  add(col,
    h("div", { class: "row wrap st-head" },
      h("h2", { class: "st-title" }, label),
      versions.length
        ? versionSelect([...versions].reverse(), v, block.current, `${label} versions`, (picked) => { L.chosen[kind] = picked; paintColumn(L, kind); })
        : null,
      h("span", { class: "row st-acts" },
        button(versions.length ? "Edit" : "Write the first version", { small: true, onClick: () => edit(L, kind, version) }),
        activityButton(L.ctx, threadOf(L, kind), words),
        discussButton(L.ctx, threadOf(L, kind), words),
        moreMenu(words, [...(version ? [
          compareItem(L.ctx, { scope: scopeOf(L, kind), kind, what: words, count: versions.length, v }),
          version.v !== block.current
            ? ["Remove this version", () => removeVersions(L, kind, version.v, [version.v])]
            : olderOf(block).length ? [`Remove older versions (${olderOf(block).length})`, () => removeVersions(L, kind, "older", olderOf(block).map((x) => x.v))] : null,
          version.v === block.current ? [`Wipe ${words}`, () => wipe(L, kind, versions.map((x) => x.v))] : null,
        ] : []), undoItem(L.ctx, threadOf(L, kind), words)]))),
    kind === "song"
      ? h("div", { class: "row wrap" },
          h("span", { class: "small faint" }, "The world's brief for the music you make by hand: style, lyrics or instrumental, length, where the hits fall. Every film of the world shares it."),
          button("Drop in the finished track", { small: true, onClick: () => dropTrack(L) }))
      : null,
    versions.length ? null : emptyColumn(L, kind, words),
    kind === "script" && versions.length && L.ctx.data && Array.isArray(L.ctx.data.scenes) && !L.ctx.data.scenes.length
      ? h("div", { class: "row wrap st-routines" }, routineButton(L.ctx, "script-to-scenes", "Run the routine: script to scenes"))
      : null,
    version
      ? asItem(h("div", { class: "row wrap st-meta" },
          h("span", { class: "small muted" }, [version.date ? fmt.date(version.date) : "", version.edited ? `edited ${fmt.date(version.edited)}` : "", version.v === block.current ? "" : "not the current version"].filter(Boolean).join(" · ")),
          version.path ? h("span", { class: "mono faint small truncate", title: version.path }, version.path) : null,
          h("span", { class: "spacer" }),
          waits
            ? [
                ruleKey(button("Approve", { kind: "approve", small: true, onClick: () => decide(L, kind, version, "approve") }), "approve"),
                ruleKey(button("Reject", { kind: "reject", small: true, onClick: () => decide(L, kind, version, "reject") }), "reject"),
              ]
            : null))
      : null,
    version && version.note ? h("div", { class: "small muted" }, version.note) : null,
    version ? arr(version.notes).map((n) => h("div", { class: "small faint" }, [n.date ? fmt.date(n.date) : "", n.text || ""].filter(Boolean).join(" · "))) : null,
    waits ? assumedCard(L.ctx, { scope: scopeOf(L, kind), kind, v: version.v, seen: version.seen, items: block.assumed, what: words, onDone: () => after(L) }) : null,
    version ? textBox : null);
  if (version) {
    textBox.appendChild(h("div", { class: "muted small" }, spinner(), " Reading..."));
    textOf(L, kind, version).then((text) => {
      if (!textBox.isConnected) return;
      clear(textBox).appendChild(text === null || text === undefined
        ? h("p", { class: "small red" }, "The file could not be read.")
        : document.createTextNode(text));
    });
  }
  if (hadFocus) {
    const again = col.querySelector(".ver-select");
    if (again) again.focus({ preventScroll: true });
  }
}

async function decide(L, kind, version, verdict) {
  if (L.busy) return;
  if (!(await ruleVersion(L.project, { scope: scopeOf(L, kind), kind, v: version.v, seen: version.seen }, verdict, `${WORDS[kind][1]} ${version.v}`)) || live !== L) return;
  await after(L);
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
    ? `Save writes the first version of ${words}, waiting on your verdict.`
    : inPlace
      ? `Save changes ${version.v} itself. Save as a new version keeps ${version.v} and writes ${next}.`
      : current
        ? `The file of ${version.v} could not be read, so it is not changed. Save as a new version writes ${next}.`
        : `${version.v} is not the current version, so it is edited as a new one: Save as a new version keeps ${version.v} and writes ${next}.`;
  const area = h("textarea", { class: "textarea st-edit", rows: 22, attrs: { "aria-label": `The text of ${words}` } });
  area.value = typeof start === "string" ? start : "";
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
      toast(amend ? `${version.v} of ${words} is saved.` : `A new version of ${words} is registered, waiting on your verdict.`, "ok");
      L.chosen[kind] = null; // show the current version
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

/** What a removal's dialog says is kept, and where. */
const keptFirst = (L, n) => ` First a copy is kept of ${n === 1 ? "the file" : "the files"} and of the ledger as it is now, in the platform's folder under backups/${L.project}/removed; the world page lists it under Backup. If the copy cannot be made, nothing is removed. Undo puts it back while the copy is kept.`;

/** Confirm, then remove versions and their files. `which` is a version or "older"; `names` what it covers. */
function removeVersions(L, kind, which, names) {
  const words = WORDS[kind][1];
  confirmRemove(L, kind, which, names, {
    title: `Remove from ${words}`,
    text: `This removes ${names.join(", ")} of ${words} and deletes ${names.length > 1 ? "their files" : "its file"}.${keptFirst(L, names.length)}`,
    act: "Remove",
    done: `Removed ${names.join(", ")} of ${words}.`,
  });
}

/** Confirm, then remove every version of a column, the current one included: the column is empty again. */
function wipe(L, kind, names) {
  const count = names.length;
  const words = WORDS[kind][1];
  const name = words.replace(/^the /, "");
  confirmRemove(L, kind, "all", names, {
    title: `Wipe ${words}`,
    text: `${count === 1 ? `This removes the only version of the ${name} and deletes its file.` : `This removes all ${count} versions of the ${name} and deletes their files.`}${keptFirst(L, count)} Scenes, beats and plans already made from it stay as they are.`,
    act: `Wipe ${words}`,
    done: `Wiped ${words}.`,
  });
}

/** What the message adds for the files that were not deleted: " Its file was not deleted: still used elsewhere." */
function keptWords(kept, count) {
  const byReason = new Map();
  for (const x of kept) byReason.set(x.reason, [...(byReason.get(x.reason) || []), x.v]);
  return [...byReason].map(([reason, vs]) => {
    const files = count === 1 ? "Its file was" : vs.length === 1 ? `The file of ${vs[0]} was` : `The files of ${vs.join(", ")} were`;
    return ` ${files} not deleted: ${reason}.`;
  }).join("");
}

/** The confirm dialog; `names` are the versions it lists, and only exactly those are removed. */
function confirmRemove(L, kind, which, names, { title, text, act, done }) {
  const project = L.project;
  const out = h("div", { class: "fm-out" });
  let busy = false;
  const remove = async (close) => {
    if (busy) return;
    busy = true;
    const res = await runOp(project, { op: "text.remove", scope: scopeOf(L, kind), kind, v: which, expect: names }, { host: out });
    busy = false;
    if (!res) return;
    close();
    toast(`${done} The copy is listed on the world page, under Backup.${keptWords(arr(res.kept), names.length)}`, "ok");
    L.chosen[kind] = null; // show the current version
    if (live === L) await after(L);
  };
  modal({
    title,
    body: [h("p", {}, text), out],
    actions: [{ label: "Cancel", kind: "ghost" }, { label: act, kind: "reject", onClick: (close) => remove(close) }],
  });
}

/**
 * "Drop in the finished track": a sound file from the inbox (or uploaded now) placed on a scene's timeline as kind
 * song, through the existing audio add.
 */
async function dropTrack(L) {
  const project = L.project;
  let scenes = [];
  let inbox = [];
  try {
    const [model, refs] = await Promise.all([api.model(project, L.film), api.refs(project, L.film)]);
    scenes = arr(model && model.scenes);
    inbox = arr(refs && refs.inbox).filter((f) => f && f.exists && f.kind === "audio" && f.path);
  } catch (e) {
    toast(errorText(e), "error");
    return;
  }
  if (live !== L) return;
  if (!scenes.length) return toast("This film has no scene to place a track on yet.", "info");
  const sceneSel = h("select", { class: "select", attrs: { "aria-label": "Scene" } }, scenes.map((s) => h("option", { value: s.sid }, s.name ? `${s.sid} ${s.name}` : s.sid)));
  const fileSel = h("select", { class: "select", attrs: { "aria-label": "Sound file" } });
  const fill = (keep) => {
    clear(fileSel).appendChild(h("option", { value: "" }, inbox.length ? "Choose a file from the inbox..." : "No sound in the inbox yet"));
    for (const f of inbox) fileSel.appendChild(h("option", { value: f.path }, f.name));
    if (keep) fileSel.value = keep;
  };
  fill();
  const picker = h("input", { type: "file", accept: ".wav,.mp3,.flac,.ogg,.m4a", class: "lib-hidden", attrs: { tabindex: "-1", "aria-hidden": "true" } });
  const upState = h("span", { class: "small muted" });
  const label = h("input", { class: "input", type: "text", maxLength: 120, attrs: { "aria-label": "Label (empty: the file's name)" } });
  const at = h("input", { class: "input narrow", type: "number", step: "0.01", value: "0", attrs: { "aria-label": "Starts at, seconds" } });
  const problem = h("div", { class: "hint red", attrs: { role: "alert" } });
  let busy = false;
  picker.addEventListener("change", async () => {
    const f = picker.files && picker.files[0];
    picker.value = "";
    if (!f) return;
    if (!AUDIO_NAME.test(f.name)) return void (problem.textContent = "Only sound files (wav, mp3, flac, ogg, m4a).");
    try {
      const r = await api.upload(project, f, (x) => { upState.textContent = `sending ${Math.round(x * 100)}%`; });
      upState.textContent = "in the inbox";
      if (r && r.file && r.file.path) {
        inbox = [...inbox.filter((x) => x.path !== r.file.path), { ...r.file }];
        fill(r.file.path);
      }
    } catch (e) {
      upState.textContent = errorText(e);
    }
  });
  const save = async (close) => {
    if (busy) return;
    problem.textContent = "";
    if (!fileSel.value) return void (problem.textContent = "Choose the track.");
    const sec = at.value.trim() === "" ? 0 : Number(at.value);
    if (!Number.isFinite(sec)) return void (problem.textContent = "Starts at is a number of seconds.");
    const body = { scene: sceneSel.value, file: fileSel.value, kind: "song", at: sec };
    if (label.value.trim()) body.label = label.value.trim();
    busy = true;
    try {
      await api.audioAdd(project, body);
    } catch (e) {
      problem.textContent = errorText(e);
      busy = false;
      return;
    }
    close();
    toast(`The track is on the timeline of ${body.scene}.`, "ok");
    if (live === L) await after(L);
  };
  modal({
    title: "Drop in the finished track",
    body: [
      h("p", { class: "small muted" }, "The file moves from the inbox to the scene's sound and is placed as the song."),
      h("div", { class: "field" }, h("label", {}, "Scene"), sceneSel),
      h("div", { class: "field" }, h("label", {}, "Track"), h("div", { class: "row wrap" }, fileSel, button("Upload a file", { small: true, onClick: () => picker.click() }), upState, picker)),
      h("div", { class: "field" }, h("label", {}, "Label (empty: the file's name)"), label),
      h("div", { class: "field" }, h("label", {}, "Starts at (seconds on the scene's clock)"), at),
      problem,
    ],
    actions: [{ label: "Cancel", kind: "ghost" }, { label: "Place the track", kind: "primary", onClick: (close) => save(close) }],
  });
}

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
      L.extra = extra ? extra(L) : null;
      el.appendChild(h("div", { class: "st-page" }, h("div", { class: "st" }, kinds.map((k) => L.cols[k])), L.extra ? L.extra.el : null));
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
      live = null;
    },
  };
}

export default textPage(["story", "song"], "the idea of the film and the world's song brief");
