// barsheet: the Idea step (#/p/<world>/f/<film>/idea). The film's idea (its `story` slot) beside the world's song
// brief: their versions, the chosen version's text as text, "Edit as a new version" (text.new), the verdict buttons
// on a version waiting on the director, and Discuss. The columns are shared with the Script step (textPage).

import { api } from "../api.js";
import { h, add, clear, fmt, pill, button, emptyState, errorText, toast, modal, spinner, discussButton } from "../ui.js";
import { askVerdict } from "./film.js";
import { ramifyToggle, runOp } from "../form.js";
import { routineButton } from "../routines.js";

// kind -> [column title, the words for it in a sentence]
const WORDS = { story: ["Idea", "the idea"], script: ["Script", "the script"], song: ["Song brief", "the song brief"] };
const AUDIO_NAME = /\.(wav|mp3|flac|ogg|m4a)$/i;
const arr = (x) => (Array.isArray(x) ? x : []);

let live = null; // {el, ctx, project, film, kinds, data, sig, chosen: {kind: v}, texts: Map path -> text, cols: {}, busy, seq, extra}

const verdictState = (v) => (v === "pending" ? "pending" : v === "approved" || v === "rejected" ? v : "none");
const verdictWords = (v) => (v === "pending" ? "waiting on you" : v || "no verdict");

async function refresh(L) {
  const mine = ++L.seq;
  const d = await api.story(L.project, L.film);
  if (live !== L || mine !== L.seq) return;
  const sig = JSON.stringify(d);
  if (sig === L.sig) return;
  L.sig = sig;
  L.data = d;
  L.texts = new Map();
  for (const kind of L.kinds) paintColumn(L, kind);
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
  const focusV = active && col.contains(active) ? active.dataset.v : null;
  const textBox = h("div", { class: "st-text" });
  clear(col);
  add(col,
    h("div", { class: "row wrap st-head" },
      h("h2", { class: "st-title" }, label),
      h("span", { class: "small muted" }, `${versions.length} ${versions.length === 1 ? "version" : "versions"}`),
      h("span", { class: "spacer" }),
      discussButton(L.ctx, threadOf(L, kind), words),
      button("Edit as a new version", { small: true, onClick: () => editNew(L, kind, version) })),
    kind === "song"
      ? h("div", { class: "row wrap" },
          h("span", { class: "small faint" }, "The world's brief for the music you make by hand: style, lyrics or instrumental, length, where the hits fall. Every film of the world shares it."),
          button("Drop in the finished track", { small: true, onClick: () => dropTrack(L) }))
      : null,
    versions.length
      ? h("div", { class: "lib-chips", attrs: { role: "group", "aria-label": `${label} versions` } },
          [...versions].reverse().map((x) =>
            h("button", {
              class: `lib-vchip${x.v === v ? " on" : ""}`, type: "button", dataset: { v: x.v }, attrs: { "aria-pressed": x.v === v ? "true" : "false" },
              on: { click: () => { L.chosen[kind] = x.v; paintColumn(L, kind); } },
            }, x.v, pill(verdictState(x.verdict), verdictWords(x.verdict)), x.v === block.current ? h("span", { class: "faint small" }, "current") : null)))
      : [emptyState(`No ${words.replace(/^the /, "")} yet. Edit as a new version writes the first one.`),
          kind === "story" ? h("div", { class: "row wrap st-routines" },
            routineButton(L.ctx, "story-from-idea", "Run the routine: story from an idea"),
            routineButton(L.ctx, "story-from-reference", "Run the routine: story from a reference clip")) : null],
    kind === "script" && versions.length && L.ctx.data && Array.isArray(L.ctx.data.scenes) && !L.ctx.data.scenes.length
      ? h("div", { class: "row wrap st-routines" }, routineButton(L.ctx, "script-to-scenes", "Run the routine: script to scenes"))
      : null,
    version
      ? h("div", { class: "row wrap st-meta" },
          h("span", { class: "small muted" }, [version.v, version.date ? fmt.date(version.date) : "", version.v === block.current ? "" : "not the current version"].filter(Boolean).join(" · ")),
          version.path ? h("span", { class: "mono faint small truncate", title: version.path }, version.path) : null,
          h("span", { class: "spacer" }),
          version.v === block.current && version.verdict === "pending"
            ? [
                button("Approve", { kind: "approve", small: true, onClick: () => decide(L, kind, version, "approve") }),
                button("Reject", { kind: "reject", small: true, onClick: () => decide(L, kind, version, "reject") }),
              ]
            : null)
      : null,
    version && version.note ? h("div", { class: "small muted" }, version.note) : null,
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
  if (focusV) {
    const again = [...col.querySelectorAll(".lib-vchip")].find((b) => b.dataset.v === focusV);
    if (again) again.focus({ preventScroll: true });
  }
}

async function decide(L, kind, version, verdict) {
  if (L.busy) return;
  const body = { scope: scopeOf(L, kind), kind, v: version.v, verdict };
  const ans = await askVerdict(verdict, `${WORDS[kind][1]} ${version.v}`, (note) => api.review(L.project, note ? { ...body, note } : body));
  if (!ans || live !== L) return;
  toast(verdict === "approve" ? "Approved." : "Rejected.", "ok");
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

/** Write the next version from the text in the box: the chosen version's text to start from. */
async function editNew(L, kind, version) {
  const project = L.project;
  const start = version ? await textOf(L, kind, version) : "";
  if (live !== L) return;
  const area = h("textarea", { class: "textarea st-edit", rows: 22, attrs: { "aria-label": `The new version of ${WORDS[kind][1]}` } });
  area.value = typeof start === "string" ? start : "";
  const note = h("input", { class: "input", type: "text", attrs: { "aria-label": "Note (optional)" } });
  const out = h("div", { class: "fm-out" });
  const ramify = ramifyToggle();
  let busy = false;
  let m = null;
  const save = async () => {
    if (busy) return;
    if (!area.value.trim()) return add(clear(out), h("div", { class: "hint red" }, "The text is empty."));
    busy = true;
    m.buttons[1].disabled = true;
    const body = { op: "text.new", scope: scopeOf(L, kind), kind, text: area.value };
    if (note.value.trim()) body.note = note.value.trim();
    if (version) body.parent = version.v;
    const res = await runOp(project, body, { host: out, ramify });
    busy = false;
    m.buttons[1].disabled = false;
    if (res) {
      m.close();
      toast(`A new version of ${WORDS[kind][1]} is registered, waiting on your verdict.`, "ok");
      L.chosen[kind] = null; // show the new current version
      if (live === L) await after(L);
    }
  };
  m = modal({
    title: `A new version of ${WORDS[kind][1]}${version ? ` from ${version.v}` : ""}`,
    wide: true,
    body: [
      h("p", { class: "small muted" }, "Saved as the next version file beside the others and registered as waiting on your verdict. No file is written over."),
      area,
      h("div", { class: "field" }, h("label", {}, "Note (optional)"), note),
      ramify.el,
      out,
    ],
    actions: [{ label: "Cancel", kind: "ghost" }, { label: "Save as a new version", kind: "primary", onClick: () => save() }],
  });
  note.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); save(); } });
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
      const L = { el, ctx, project: ctx.project, film: ctx.film, kinds, data: null, sig: "", chosen: {}, texts: new Map(), cols: {}, busy: false, seq: 0, extra: null };
      live = L;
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
