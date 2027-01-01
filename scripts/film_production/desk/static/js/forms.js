// barsheet desk: the forms for the model's items, each in a wide dialog built from the shared field form (form.js):
// scene, shot, cast member, location, library entry, job. Every Save is one `set` op; vocabularies come from the
// model's `vocab`; after a save the model is re-read and the forms take its values without dropping what was typed.

import { whoSelect } from "./whopick.js";
import { listPick } from "./picker.js";
import { act } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, fmt, button, modal, confirmDialog, spinner, errorText, mediaThumb, field, toast, Told } from "./ui.js";
import { fieldForm, opAction, runOp, reviewButton, withoutReview } from "./form.js";
import { afterSave, note, carryNote, fillMessage } from "./bar.js";
import { fieldOf, flag } from "./kinds.js";
import { KINDS } from "./schema.js";
import { toastUndo } from "./activity.js";
import { unsavedIn } from "./shootstate.js";
import { titleOf, shortTitle, nameOf, inWords, say } from "./names.js";
import { pressed } from "./models.js";
import { stepHref, stayer } from "./nav.js";

const arr = (x) => (Array.isArray(x) ? x : []);

/** Refetch the project and update the open view (the shell's refreshAll), so the page shows the write. */
const refreshAll = (ctx) => (ctx.refreshAll ? ctx.refreshAll() : ctx.refreshProject());

/** {model} for a form; the voices list is read along. */
async function loadAll(project) {
  const [model, voices] = await Promise.all([api.model(project), api.voices().catch(() => null)]);
  if (voices) VOICES = { list: arr(voices.voices).filter((v) => v && v.id), left: voices.left ?? null, fetched: voices.fetched || null, time: voices.time || null };
  return { model };
}

// ----------------------------------------------------------------------------- voices
// GET /api/voices, kept from the last read: the picker's options. An empty list leaves the plain fields.
let VOICES = { list: [], left: null, fetched: null, time: null };
const voiceOptions = () => [["", "(none)"], ...VOICES.list.map((v) => [v.id, `${v.name || v.id} (${v.id})`])];
const voiceName = (id) => (VOICES.list.find((v) => v.id === id) || {}).name || "";

/** The voices list's facts and "Fetch my voices" (it contacts ElevenLabs with the owner's key), for a form's foot. */
function voicesBlock(again) {
  const facts = h("span", { class: "small muted" });
  const out = h("span", { class: "small", attrs: { role: "status" } });
  const paint = () => {
    facts.textContent = [
      VOICES.list.length ? `${VOICES.list.length} voices on file${VOICES.fetched ? `, fetched ${fmt.date(VOICES.fetched)}` : ""}` : "No voices fetched yet",
      typeof VOICES.left === "number" ? `${VOICES.left} characters left` : "",
    ].filter(Boolean).join("; ");
  };
  paint();
  let busy = false;
  const fetchBtn = button(act("fetch", "Fetch My Voices"), {
    small: true,
    onClick: async () => {
      if (busy) return;
      const yes = await confirmDialog({ title: "Fetch my voices", text: `This contacts ElevenLabs with the owner's key to read the voices on the account and the characters left. Nothing is spoken and nothing is spent.${VOICES.time ? ` Time: ${VOICES.time}.` : ""}`, confirmLabel: "Fetch" });
      if (yes !== true) return;
      busy = true;
      out.textContent = "fetching...";
      try {
        const r = await api.voicesRefresh();
        out.textContent = `${r.voices} voices read.${VOICES.list.length ? "" : " Close and reopen this form to pick from them."}`;
        await again();
      } catch (e) {
        out.textContent = errorText(e);
      }
      busy = false;
      paint();
    },
  });
  return h("div", { class: "row wrap fm-voices" }, facts, fetchBtn, out);
}

/**
 * Open a dialog that loads the model, builds its forms with `build(data, again)` -> {el, refresh?(data)} and re-reads
 * after every save that leaves it open (`again()`), telling the shell; `added(res)` closes it with a notice (saved). `review` false: no "with agent review" beside its saves. Returns nothing; the dialog returns focus to what opened it.
 */
export function formDialog(ctx, title, { review = true, build }) {
  const project = ctx.project;
  const body = h("div", { class: "fm-dialog" }, h("div", { class: "muted" }, spinner(), " Reading the model..."));
  let closed = false;
  let built = null;
  // a view that holds its redraws while a dialog is up passes `dialogOpened` / `dialogClosed` on the ctx
  if (ctx.dialogOpened) ctx.dialogOpened();
  const m = modal({ title, body, wide: true, onClose: () => { closed = true; if (ctx.dialogClosed) ctx.dialogClosed(); } });
  const again = async () => {
    try {
      const data = await loadAll(project);
      if (closed) return;
      if (built && built.refresh) built.refresh(data);
    } catch (e) {
      if (!closed) add(body, h("div", { class: "hint red" }, errorText(e)));
    }
    refreshAll(ctx).catch(() => {});
  };
  loadAll(project).then(
    (data) => {
      if (closed) return;
      const make = () => build(data, again, () => m.close(), (res, more) => saved(ctx, title, res, () => m.close(), more));
      built = review ? make() : withoutReview(make);
      if (!built) return;
      clear(body).appendChild(built.el);
      const first = body.querySelector("input:not([type=checkbox]), textarea, select");
      if (first) first.focus();
    },
    (e) => { if (!closed) clear(body).appendChild(h("div", { class: "hint red" }, errorText(e))); });
  return m;
}

/** What a dialog's save is called in the notice, from the dialog's title. */
function savedWords(title) {
  const add = /^Add an? (.+?)(?: (?:to|on) .+)?$/.exec(title);
  return add ? `The ${add[1]} is added.` : `${title.replace(/^(?:Cast|Place): /, "")} is saved.`;
}

/**
 * After a save: the dialog closes and the line over the bar says what was saved, what that caused, and Undo. With
 * words typed while it was saved it stays open: the form says that they are not saved.
 */
function saved(ctx, title, res, close, { said, go, after } = {}) {
  if (res && res.unsaved) return void (after && after());
  close();
  if (res) afterSave(ctx, res, said || savedWords(title));
  else note(said || savedWords(title));
  if (res && res.review) toast(res.review);
  if (after) after();
  if (go) go();
}

export const vocab = (data, key) => arr(data.model.vocab && data.model.vocab[key]);
const castNames = (data) => arr(data.model.cast).map((c) => c.name);
const placeNames = (data) => arr(data.model.locations).map((l) => l.name);
const propNames = (data) => arr(data.model.props).map((p) => p.name);
const sceneOf = (data, sid) => arr(data.model.scenes).find((s) => s.sid === sid) || null;

// ----------------------------------------------------------------------------- scene
/** Add a scene: what it is called, and what it is for. `onAdded(sid)` after the save. */
export function openSceneAdd(ctx, onAdded) {
  const stayed = stayer();
  const name = h("input", { class: "input", type: "text", attrs: { maxlength: "120" } });
  const purpose = h("textarea", { class: "textarea", rows: 2 });
  smallForm({ title: "New scene", body: [field(fieldOf("scene", "name").label, name), field(fieldOf("scene", "purpose").label, purpose)], first: name, needs: "Say what the scene is called.", label: act("new", "Add the Scene"), send: async () => {
    const { next } = await api.model(ctx.project, ctx.film);
    const res = await api.set(ctx.project, { op: "scene.add", sid: next.scene, name: name.value.trim(), ...(purpose.value.trim() ? { purpose: purpose.value.trim() } : {}), ...(ctx.film ? { film: ctx.film } : {}) });
    afterSave(ctx, res, `${name.value.trim()} is added.`);
    await refreshAll(ctx).catch(() => {});
    carryNote();
    if (onAdded && stayed()) onAdded(next.scene);
  } });
}

/** A form of one or two fields: Enter in the first sends it; a refusal is said in it and keeps what was typed. */
export function smallForm({ title, body, first, needs, label, send }) {
  const problem = h("div", { class: "hint red", attrs: { role: "alert" } });
  let busy = false;
  const go = async (close) => {
    if (busy) return;
    clear(problem);
    if (!first.value.trim()) { problem.textContent = needs; return void first.focus(); }
    busy = true;
    try {
      await send();
      close();
    } catch (e) {
      problem.textContent = errorText(e);
    } finally {
      busy = false;
    }
  };
  const m = modal({ title, body: [body, problem], actions: [{ label: act("cancel"), kind: "ghost" }, { label, kind: "primary", onClick: go }] });
  first.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); go(() => m.close()); } });
  first.focus();
}

/** The dialog that adds a thing: its fields, Cancel, and the press that adds it. send(): adds it, or throws the sentence that is shown (Told);
    what was typed then stays. It resolves what follows once the thing is there: the dialog is closed by then, and a failure there is said on the
    page. A page that holds its redraws while a dialog is up is told of it. */
export function addForm(ctx, { title, body, label, wide = false, send }) {
  const problem = h("div", { class: "hint red", attrs: { role: "alert" } });
  let busy = false;
  if (ctx.dialogOpened) ctx.dialogOpened();
  const m = modal({ title, wide, body: [body, problem], onClose: () => { if (ctx.dialogClosed) ctx.dialogClosed(); }, actions: [{ label: act("cancel"), kind: "ghost" }, { label, kind: "primary", onClick: async (close) => {
    if (busy) return;
    busy = true;
    clear(problem);
    let then;
    try {
      then = await send();
    } catch (e) {
      problem.textContent = errorText(e);
      return;
    } finally {
      busy = false;
    }
    close(); // it is there: a second press would add it once more
    try {
      if (then) await then();
    } catch (e) {
      toast(errorText(e), "error");
    }
  } }] });
  return m;
}

/** What was typed into a field of such a dialog; without it, the sentence that asks for it. */
export function needed(el, words) {
  const v = el.value.trim();
  if (v) return v;
  el.focus();
  throw new Told(words);
}

// ----------------------------------------------------------------------------- cast and locations
const castEntry = (data, name) => arr(data.model.cast).find((c) => c.name === name) || null;
function voiceFields() {
  return [
    VOICES.list.length
      ? { key: "voice_id", kind: "select", options: voiceOptions, onPick: (id) => (id ? { voice_name: voiceName(id) } : {}), hint: "From the voices on the account. (none) clears it." }
      : { key: "voice_id", kind: "text", hint: "The voice service's id for this character's voice. Empty clears it." },
    { key: "voice_name", kind: "text", hint: "What the voice is called, for you." },
  ];
}

// ----------------------------------------------------------------------------- spoken lines
export const NARRATOR = "narrator";

/** Add a spoken line to a scene (line.add). who: the speaker it opens with. onAdded(its id) after the save. */
export async function openLineAdd(ctx, scene, onAdded, who = "") {
  let data;
  try {
    data = await loadAll(ctx.project);
  } catch (e) {
    return void toast(errorText(e), "error");
  }
  const options = (all, value = "") => all.map(([v, words]) => h("option", { value: v, selected: v === value }, words));
  const labelled = (key, control) => { const f = fieldOf("line", key); return field(f.label, control, f.help); };
  const speaker = h("select", { class: "select" }, options([["", "Choose who speaks"], ...castNames(data).map((n) => [n, n]), [NARRATOR, NARRATOR]], who));
  speaker.value = who;
  const text = h("textarea", { class: "textarea", rows: 3 });
  const chosen = VOICES.list.length > 0; // from the list; without one its id is typed
  const voices = () => options([["", "The speaker's own"], ...VOICES.list.map((v) => [v.id, v.name || v.id])]);
  const voice = chosen ? h("select", { class: "select" }, voices()) : h("input", { class: "input", type: "text" });
  const start = h("input", { class: "input", type: "text", attrs: { inputmode: "decimal" } });
  const note = h("input", { class: "input", type: "text" });
  const lines = arr((sceneOf(data, scene) || {}).lines);
  const order = h("select", { class: "select" }, options([["", "After the last line"], ...lines.map((ln, i) => [String(i + 1), `Before ${i + 1}. ${String(ln.text || "").slice(0, 70)}`])]));
  const again = async () => {
    await loadAll(ctx.project);
    if (chosen) { const was = voice.value; add(clear(voice), voices()); voice.value = was; }
  };
  smallForm({ title: `${act("add_line").words}: ${inWords(`scene:${scene}`)}`, first: text, needs: "Say what is said.", label: act("add_line"),
    body: [labelled("who", speaker), labelled("text", text), labelled("voice_id", voice), labelled("at", start), labelled("note", note), labelled("pos", order), voicesBlock(again)],
    send: async () => {
      if (!speaker.value) throw new Told("Choose who speaks it.");
      const at = start.value.trim().replace(",", ".");
      if (at && !(Number(at) >= 0)) throw new Told("The start is a number of seconds, or empty.");
      const body = { op: "line.add", scene, who: speaker.value, text: text.value.trim() };
      if (voice.value.trim()) body.voice_id = voice.value.trim();
      if (at) body.at = Number(at);
      if (note.value.trim()) body.note = note.value.trim();
      if (order.value) body.pos = Number(order.value);
      const res = await api.set(ctx.project, body);
      afterSave(ctx, res, "The line is added.");
      await refreshAll(ctx).catch(() => {});
      if (onAdded) onAdded(String((res.change && res.change.item) || "").split("/").pop());
    } });
}

/** Add a character or a place (kind: cast | location | prop): its name, a picture if there is one, and what it looks like. */
export function openSubjectAdd(ctx, kind, onAdded) {
  const stayed = stayer();
  const K = KINDS[kind];
  const name = h("input", { class: "input", type: "text", attrs: { maxlength: "80" } });
  const file = h("input", { class: "input", type: "file", accept: "image/*" });
  const about = h("textarea", { class: "textarea", rows: 3 });
  const add_ = act(`add_${K.word.toLowerCase()}`);
  smallForm({ title: add_.words, body: [field(fieldOf(kind, "name").label, name), field("Its picture, or later", file), field(fieldOf(kind, "about").label, about)], first: name, needs: "It needs a name.", label: add_, send: async () => {
    const called = name.value.trim();
    const picture = file.files[0] || null;
    const up = picture ? await api.uploadBeside(ctx.project, picture) : null; // first, so that a file it cannot take adds nothing
    const res = await api.set(ctx.project, { op: `${kind}.set`, name: called, ...(about.value.trim() ? { about: about.value.trim() } : {}) });
    const got = up ? await api.set(ctx.project, { op: `${kind}.fill`, name: called, file: up.file.path }) : null;
    afterSave(ctx, got || res, `${called} is added${up ? ", with its picture" : ""}.`);
    await refreshAll(ctx).catch(() => {});
    carryNote();
    if (onAdded && stayed()) onAdded(called);
  } });
}

/** Choose the voice of a cast member from those on the account (cast.set), and fetch them. */
export function openVoiceForm(ctx, name) {
  return formDialog(ctx, `${name}'s voice`, {
    build: (data, again, close, added) => {
      const c = castEntry(data, name);
      if (!c) return { el: h("p", { class: "red" }, `${name} is not in the cast.`) };
      const form = fieldForm({ project: ctx.project, op: "cast.set", fixed: { name }, fields: voiceFields(), values: c, model: data.model, onSaved: async (res) => { added(res); await refreshAll(ctx).catch(() => {}); }, extra: voicesBlock(again) });
      return {
        el: form.el,
        refresh: (d) => { const x = castEntry(d, name); if (x) form.refresh(x); },
      };
    },
  });
}

// ----------------------------------------------------------------------------- library entries

// How a library entry is or will be made, in words (the model's lib_routes).
const OTHER_ROUTES = { blender: "Blender", elevenlabs: "ElevenLabs", "by-hand": "by hand", other: "other" };
/** The picture models, each as the server says it: {route, name, label, how: local | hand | sent, pictures, sizes, size, aspects}. */
export const makersOf = (model) => arr(model && model.vocab && model.vocab.picture_makers);
export const makerOf = (model, route) => makersOf(model).find((m) => m.route === route) || null;
/** The first model that works that way: on this PC (local), or by hand. */
export const firstMaker = (model, how) => makersOf(model).find((m) => m.how === how) || null;
/** The model this world's pictures are made with. */
export const worldMaker = (model) => makerOf(model, model && model.route && model.route.stills) || firstMaker(model, "local");
export const routeWords = (model, route) => (makerOf(model, route) || {}).label || OTHER_ROUTES[route] || route;

/**
 * A Krea 2 prompt as its nine fields (ref.set with `fields`); `e.write` is the assets read's {fields, kept, check}. Fields
 * not on record yet (split from one text, or taken from what the world has written) count as a change until saved.
 */
export function openKreaPrompt(ctx, e) {
  const triggers = arr(e.look_now && e.look_now.settings && e.look_now.settings.triggers);
  return formDialog(ctx, `The prompt of ${titleOf(`library:${e.id}`)}`, {
    review: false, // it touches this one picture, which is not made yet
    build: (data, again, close, added) => {
      const guide = h("p", { class: "small muted" }, spinner(), " Reading the Krea guide...");
      const boxes = new Map();
      const hints = new Map();
      let base = {};
      let kept = !!e.write.kept;
      const control = (onInput) => {
        const el = h("div", { class: "fm-nine" });
        const now = () => ({ words: Object.fromEntries([...boxes].map(([k, b]) => [k, b.value])), kept: true });
        for (const [k, label] of vocab(data, "krea_fields")) {
          const box = h("textarea", { class: "textarea", rows: 2, attrs: { "aria-label": label } });
          box.addEventListener("input", onInput);
          boxes.set(k, box);
          hints.set(k, h("span", {}));
          el.appendChild(field(label, box, hints.get(k)));
        }
        return { el, get: now, set: (v) => { base = v.words; for (const [k, b] of boxes) b.value = b.defaultValue = v.words[k] || ""; }, focus: () => boxes.values().next().value.focus() };
      };
      const send = (v) => {
        const said = Object.fromEntries(Object.entries(v.words).filter(([k, x]) => !kept || x !== (base[k] || ""))); // only what changed: another's edit of the rest stays
        return Object.keys(said).length ? { value: said } : { value: v.words };
      };
      const form = fieldForm({
        project: ctx.project, op: "ref.set", model: data.model, saveLabel: act("update_picture").words,
        fixed: { id: e.id, get of() { return kept ? undefined : e.write.of; } }, // the prompt they were split from: refused when it is another one by now
        fields: [{ key: "fields", label: "Nine fields, sent as one prompt in this order", kind: "own", control, send }],
        values: { fields: { words: Object.fromEntries(vocab(data, "krea_fields").map(([k]) => [k, e.write.fields[k] || ""])), kept: !!(e.write.kept || e.prompt) } }, // a prefill can be saved as it is; a split alone changes nothing
        onSaved: async (res, sent) => {
          base = sent.fields.words;
          kept = true;
          const n = arr(res.check).filter((x) => !x.note).length;
          const empty = Object.values(sent.fields.words).every((x) => !x.trim());
          added({ ...res, affected: arr(res.affected).filter((x) => x && x.item === `library:${e.id}`) }, {
            said: `The prompt is saved.${n && !empty ? ` The Krea guide misses ${n === 1 ? "one thing" : `${n} things`} in it: ${n === 1 ? "it stands" : "they stand"} on its page.` : ""}` });
          await refreshAll(ctx).catch(() => {});
        },
      });
      api.kreaGuide().then((g) => {
        guide.textContent = g.there ? "Under each field: what the Krea guide says goes in it."
          : "The Krea guide was not found, or its list changed. The check still runs.";
        guide.className = `small ${g.there ? "muted" : "warn"}`;
        for (const x of arr(g.fields)) if (hints.has(x.key)) hints.get(x.key).textContent = x.words;
      }, (err) => { guide.textContent = errorText(err); guide.className = "hint red"; });
      return {
        el: h("div", {},
          h("p", { class: "small muted" }, e.write.kept ? "The fields as they were saved." : e.prompt ? "The prompt was written as one text. It is split here; nothing is changed until you save." : "Filled from what is written about the picture, its cast and its places. Nothing is saved yet."),
          triggers.length ? h("p", { class: "small muted" }, `The recipe puts its own words in front when the picture is made: ${triggers.join(", ")}.`) : null,
          guide, form.el),
      };
    },
  });
}

/** Add a file that was dropped in to the library (ref.add: it moves to the references folder). onAdded(item): once it is there. */
export function openLibraryAdd(ctx, file, onAdded) {
  const name = h("input", { class: "input", type: "text", attrs: { maxlength: "80" } });
  const about = h("textarea", { class: "textarea", rows: 3 });
  const label = act("add_to_library");
  return addForm(ctx, { title: `${label.words}: ${file.name}`, label, body: [field(fieldOf("library", "name").label, name), field(fieldOf("library", "about").label, about), h("p", { class: "small muted" }, file.kind === "model" ? "It is then used on the 3D Blockout page." : "Whom and what it shows, and everything else about it, stands on its own page.")],
    send: async () => {
      const res = await api.set(ctx.project, { op: "ref.add", file: file.path, ...(name.value.trim() ? { name: name.value.trim() } : {}), ...(about.value.trim() ? { about: about.value.trim() } : {}) });
      return () => landed(ctx, res, `${file.name} is in the library.`, onAdded);
    } });
}

/** A new thing is there: said over the bar, then its page where the caller opens it. */
async function landed(ctx, res, said, onAdded) {
  const stayed = stayer();
  afterSave(ctx, { ...res, affected: [] }, said);
  await refreshAll(ctx).catch(() => {});
  if (!onAdded || !res.change || !stayed()) return;
  carryNote();
  onAdded(res.change.item);
}

/** A new picture or file that is still to be made (ref.want): what it is and what it shows. Everything else is on its page. */
export function openWantedAdd(ctx, onAdded) {
  const label = act("add_picture");
  const kind = h("select", { class: "select" }, [["image", "A picture"], ["video", "A video"], ["audio", "A sound"], ["model", "A 3D model"], ["text", "A text"]].map(([v, words]) => h("option", { value: v }, words)));
  kind.value = "image";
  const about = h("textarea", { class: "textarea", rows: 3 });
  const name = h("input", { class: "input", type: "text", attrs: { maxlength: "80" } });
  const m = addForm(ctx, { title: label.words, label, body: [field(fieldOf("library", "about").label, about), field(fieldOf("library", "name").label, name), field(fieldOf("library", "kind").label, kind), h("p", { class: "small muted" }, "Nothing is made yet. Its page has what it needs, and the press for your own file.")],
    send: async () => {
      const says = needed(about, "Say what it shows first.");
      const res = await api.set(ctx.project, { op: "ref.want", kind: kind.value, about: says, ...(name.value.trim() ? { name: name.value.trim() } : {}) });
      return () => landed(ctx, res, "It is added. It is not made yet.", onAdded);
    } });
  about.focus();
  return m;
}

/** A new picture to be made with the recipe of picture `e` and the subject written here (ref.samelook). done(item): once it is there. */
export function openSameLook(ctx, e, done) {
  const label = act("add_picture");
  const about = h("textarea", { class: "textarea", rows: 3 });
  const prompt = h("textarea", { class: "textarea", rows: 4 });
  const m = addForm(ctx, { title: `${act("same_recipe").words}: ${titleOf(`library:${e.id}`)}`, label, body: [
    h("p", { class: "small muted" }, "The model build, the LoRAs and the settings go along as this picture was made with. Nothing is made yet."),
    field("What the new picture shows", about), field(fieldOf("library", "prompt").label, prompt, "It can be written later, on its page.")],
  send: async () => {
    const says = needed(about, "Say what the new picture shows first.");
    const res = await api.set(ctx.project, { op: "ref.samelook", id: e.id, about: says, ...(prompt.value.trim() ? { prompt: prompt.value.trim() } : {}), ...(arr(e.tags).length ? { tags: arr(e.tags) } : {}) });
    return () => landed(ctx, res, "It is added. It is not made yet.", done);
  } });
  about.focus();
  return m;
}

// ----------------------------------------------------------------------------- locks
// a lock's kind in words, and who may own it (fp.LOCK_KINDS)
export const LOCK_WORDS = { lens: "lens", light: "light", voice: "voice", behaviour: "behaviour", other: "other" };
/** [value, words] for the menus of fixed words: their kinds, and whom they can belong to. */
export const lockKinds = (data) => vocab(data, "lock_kinds").map((k) => [k, LOCK_WORDS[k] || k]);
export const lockOwners = (data) => [["", "Nobody"], ...castNames(data).map((n) => [n, `${n} (${KINDS.cast.word.toLowerCase()})`]), ...placeNames(data).map((n) => [n, `${n} (${KINDS.location.word.toLowerCase()})`]), ...propNames(data).map((n) => [n, `${n} (${KINDS.prop.word.toLowerCase()})`])];

/** The earlier wordings of fixed words and their state changes, newest first. */
export function lockHistory(k) {
  const words = arr(k.history).slice().reverse();
  const states = arr(k.state_log).slice().reverse();
  const when = (x) => [x.by, x.date ? fmt.datetime(x.date) : ""].filter(Boolean).join(", ");
  return h("div", { class: "fm-history" },
    h("h2", {}, "Earlier words"),
    words.length
      ? h("ol", { class: "fm-histlist" }, words.map((x) => h("li", {},
          h("div", { class: "small faint" }, when(x)),
          h("div", { class: "small fm-histtext" }, x.text))))
      : h("p", { class: "small faint" }, "The words have not changed since they were added."),
    states.length ? [h("h2", {}, "State changes"),
      h("ol", { class: "fm-histlist" }, states.map((x) => h("li", { class: "small" },
        h("b", {}, x.state), ` ${when(x)}`,
        x.evidence ? h("div", { class: "faint" }, `evidence: ${x.evidence}`) : null,
        x.note ? h("div", { class: "faint" }, x.note) : null)))] : null);
}

/** Fixed words: with an id their own page opens; without one the dialog that adds them (lock.add). preset: {kind, owner}. onAdded(id): once they are there. */
export async function openLockForm(ctx, id, preset = {}, onAdded = null) {
  if (id) return void ctx.navigate(stepHref(ctx.project, ctx.film, "assets", `lock:${id}`));
  let model;
  try {
    model = await api.model(ctx.project);
  } catch (e) {
    return void toast(errorText(e), "error");
  }
  const label = act("add_fixed_words");
  const menu = (options, value) => { const el = h("select", { class: "select" }, options.map(([v, words]) => h("option", { value: v }, words))); el.value = value; return el; };
  const f = (key) => fieldOf("lock", key);
  const kind = menu([["", "Choose"], ...lockKinds({ model })], preset.kind || "");
  const owner = menu(lockOwners({ model }), preset.owner || "");
  const title = h("input", { class: "input", type: "text", attrs: { maxlength: "120" } });
  const text = h("textarea", { class: "textarea", rows: 4 });
  addForm(ctx, { title: label.words, label, body: [field(f("kind").label, kind), field(f("owner").label, owner, f("owner").help), field(f("title").label, title), field(f("text").label, text, "Every prompt these words apply to should carry them as written.")],
    send: async () => {
      const body = { op: "lock.add", kind: needed(kind, "Choose what kind of words they are first."), text: needed(text, "Write the words first."), ...(owner.value ? { owner: owner.value } : {}), ...(title.value.trim() ? { title: title.value.trim() } : {}) };
      const res = await api.set(ctx.project, body);
      const made = (/^lock (\w+) added/.exec(arr(res.lines)[0]) || [])[1];
      return async () => {
        afterSave(ctx, res, "The fixed words are added.");
        await refreshAll(ctx).catch(() => {});
        if (onAdded && made) { carryNote(); onAdded(made); }
      };
    } });
  (preset.kind ? text : kind).focus();
}

// ----------------------------------------------------------------------------- job
const findJob = (data, jid) => {
  for (const sc of arr(data.model.scenes)) {
    const jb = arr(sc.jobs).find((j) => j.id === jid);
    if (jb) return { sc, jb };
  }
  return null;
};

function jobBasics(jb) {
  return { shots: jb.shots, duration: jb.duration, target: jb.target, route: jb.route };
}

function h3Values(jb) {
  const x = jb.h3 || {};
  return {
    h3_mode: x.mode,
    continuity: x.continuity, frames_per_segment: x.frames_per_segment,
    video: (jb.inputs && jb.inputs.video) || "", images: jb.inputs ? jb.inputs.images : null, audio: jb.inputs ? jb.inputs.audio : null,
  };
}

/** The entries of the library as lines to choose from: each with its picture, or the mark of what it is. */
const ofLibrary = (entries, blank) => [{ value: "", words: blank }, ...entries.map((e) => ({ value: e.id, words: nameOf(`library:${e.id}`, e.path || e.id), ...(e.kind === "image" && e.url && !e.to_make ? { pic: e.url }
  : e.to_make ? { said: "not made yet", mark: () => flag("none", "Not made yet", { alone: false }) } : { said: e.kind, mark: () => flag("ready", e.kind, { drawn: { audio: "wave", video: "take" }[e.kind] || "script", alone: false }) }) }))];

function refsBlock(ctx, data, sc, jb, again) {
  const host = h("div", { class: "fm-block" });
  // the add row is built once so what is being chosen survives a re-read
  const pick = listPick("Picture or sound", [], "", () => {});
  const role = h("select", { class: "select", attrs: { "aria-label": "Role" } });
  const at = h("input", { class: "input narrow", type: "number", step: "any", attrs: { "aria-label": "At, seconds (an anchor)" } });
  const pos = h("input", { class: "input narrow", type: "number", min: "1", step: "1", attrs: { "aria-label": "Position (empty: last)" } });
  const addOut = h("div", { class: "fm-out" });
  let model = data.model;
  let job = jb;
  const fillPick = () => {
    const keep = pick.value();
    const sent = arr(model.library).filter((e) => e.kind !== "model"); // no take is sent a 3D model
    pick.set(ofLibrary(sent, "Choose a picture..."), sent.some((e) => e.id === keep) ? keep : "");
    const keepRole = role.value;
    const roles = (model.vocab.target_roles && model.vocab.target_roles[job.target]) || model.vocab.roles || [];
    clear(role).appendChild(h("option", { value: "" }, "Role..."));
    for (const r of roles) role.appendChild(h("option", { value: r }, r));
    role.value = roles.includes(keepRole) ? keepRole : "";
  };
  const addRef = async () => {
    clear(addOut);
    if (!pick.value() || !role.value) return add(addOut, h("div", { class: "hint red" }, "Choose an entry and a role."));
    const body = { op: "job.ref.add", scene: sc.sid, id: jb.id, ref: pick.value(), role: role.value };
    if (at.value.trim() !== "") body.at = Number(at.value);
    if (pos.value.trim() !== "") {
      if (!/^\d+$/.test(pos.value.trim())) return add(addOut, h("div", { class: "hint red" }, "Position is a whole number."));
      body.pos = Number(pos.value);
    }
    const res = await runOp(ctx.project, body, { host: addOut, model });
    if (res) {
      at.value = "";
      pos.value = "";
      await again();
    }
  };
  const list = h("div", {});
  const listOut = h("div", { class: "fm-out" }); // outside the repaint: a remove's lines stay after the re-read
  const paint = () => {
    clear(list);
    const refs = arr(job.refs);
    if (!refs.length) return add(list, h("p", { class: "small faint" }, "This take sends no pictures or sounds yet."));
    const roles = (model.vocab.target_roles && model.vocab.target_roles[job.target]) || model.vocab.roles || [];
    // job.ref.set and job.ref.remove name the role, so one entry sent in two roles is changed one role at a time
    const setRef = async (r, extra) => {
      const res = await runOp(ctx.project, { op: "job.ref.set", scene: sc.sid, id: jb.id, ref: r.ref, role: r.role, ...extra }, { host: listOut, model });
      if (res) await again();
    };
    add(list, h("ol", { class: "fm-reflist" }, refs.map((r, i) => {
      const e = arr(model.library).find((x) => x.id === r.ref);
      const roleSel = h("select", { class: "select", attrs: { "aria-label": `Role of ${r.ref}` } },
        [...new Set([r.role, ...roles])].map((x) => h("option", { value: x }, x)));
      roleSel.value = r.role;
      roleSel.addEventListener("change", () => { if (roleSel.value !== r.role) setRef(r, { new_role: roleSel.value }); });
      return h("li", {},
        h("div", { class: "row wrap" },
          h("span", { class: "small", title: r.ref }, titleOf(`library:${r.ref}`)),
          roleSel,
          r.at_s !== null && r.at_s !== undefined ? h("span", { class: "small muted" }, `at ${r.at_s} s`) : null,
          h("span", { class: "small muted truncate" }, e ? "" : "not in the library"),
          h("span", { class: "spacer" }),
          button(act("move_earlier"), { small: true, kind: "small ghost", disabled: i === 0, title: "Send it one place earlier", onClick: () => setRef(r, { pos: i }) }),
          button(act("move_later"), { small: true, kind: "small ghost", disabled: i === refs.length - 1, title: "Send it one place later", onClick: () => setRef(r, { pos: i + 2 }) }),
          button(act("remove"), {
            small: true, kind: "small ghost", title: `Stop sending ${r.ref} as ${r.role}`,
            onClick: async () => {
              const res = await runOp(ctx.project, { op: "job.ref.remove", scene: sc.sid, id: jb.id, ref: r.ref, role: r.role }, { host: listOut, model });
              if (res) await again();
            },
          })));
    })));
  };
  const clearAll = opAction({
    project: ctx.project, label: act("remove", "Remove All"), kind: "small ghost", body: { op: "job.ref.clear", scene: sc.sid, id: jb.id },
    onDone: async (res) => {
      toastUndo(ctx, `${titleOf(`job:${jb.id}`)} sends no pictures or sounds any more. They stay in Assets.`, { n: res.change && res.change.n, after: again });
      await again();
    },
  });
  fillPick();
  paint();
  add(host,
    h("h3", { class: "fm-title" }, fieldOf("job", "refs").label),
    h("p", { class: "small faint" }, "Up and Down change the order they are sent in; the menu says what each one is for."),
    list,
    listOut,
    h("div", { class: "row wrap fm-addref" }, pick.el, role, at, pos, button(act("add"), { kind: "small primary", onClick: () => addRef() })),
    addOut,
    clearAll.el);
  return { el: host, refresh: (d, j) => { model = d.model; job = j; fillPick(); paint(); } };
}

/** The press that makes one part of a chained take again, with a new seed: the one typed in its row, or a random one. Every other part stays.
 * local(): the take's render on the page behind (runs.js), whose reason against a run holds here too. */
function partAgain(ctx, job, s, k, { local, seed, panel, out, close }) {
  const can = arr((job.again || {}).parts).find((x) => x.k === k) || { why_not: "" };
  const now = local && local() ? local().now() : null;
  const held = !now ? "" : now.phase === "running" || now.phase === "starting" ? "A render of this take is going." : now.other || (now.phase === "refused" && now.error ? [errorText(now.error), ...arr(now.error.lines)].join(" ") : "");
  const why = say(can.why_not || "") || held || unsavedIn(ctx.project, job.id);
  const press = async (e) => {
    const b = e.currentTarget;
    const typed = seed.value.trim();
    if (typed && !/^\d+$/.test(typed)) return void add(clear(out), h("div", { class: "hint red" }, "The seed is a whole number."));
    if (panel.value() !== (s.panel || "")) return void add(clear(out), h("div", { class: "hint red" }, `The panel of part ${k} is not saved. Save it first.`));
    b.disabled = true;
    add(clear(out), h("div", { class: "small muted" }, spinner(), " Checking..."));
    try {
      const q = await api.localPrepare(ctx.project, { job: job.id, part: k, ...(typed && Number(typed) !== s.seed ? { seed: Number(typed) } : {}) });
      const res = await api.localStart(ctx.project, { quote: q.quote, confirm: q.job });
      close();
      afterSave(ctx, { change: res.change }, `Part ${k} of ${titleOf(`job:${job.id}`)} is being made again, with a new seed.`);
      if (local && local()) local().look();
      refreshAll(ctx).catch(() => {});
    } catch (err) {
      b.disabled = false;
      add(clear(out), h("div", { class: "hint red", attrs: { role: "alert" } }, say([errorText(err), ...arr(err.lines)].join(" "))));
    }
  };
  return h("div", { class: "row wrap" }, button(act("part_again"), { small: true, disabled: Boolean(why), title: why || "With the seed typed here, or a random one when it is as it was", onClick: press }),
    h("span", { class: "small muted" }, why || `The other parts stay as they are in ${inWords(`take:${job.id}/${can.from}`)}. Time for one part: ${job.again.time}.`));
}

function segmentsBlock(ctx, data, sc, jb, again, local, close) {
  const host = h("div", { class: "fm-block" });
  let model = data.model;
  let job = jb;
  const panelSel = (now = "") => listPick("Panel", ofLibrary(arr(model.library).filter((e) => e.kind === "image"), "Panel..."), now, () => {});
  const addPanel = panelSel();
  const addSeed = h("input", { class: "input narrow", type: "number", min: "0", step: "1", attrs: { "aria-label": "Seed" } });
  const addOut = h("div", { class: "fm-out" });
  const list = h("div", {});
  const segOut = h("div", { class: "fm-out" }); // outside the repaint
  const intOrNull = (v) => (v.trim() === "" ? null : /^\d+$/.test(v.trim()) ? Number(v) : NaN);
  const paint = () => {
    clear(list);
    const segs = arr(job.h3 && job.h3.segments);
    if (!segs.length) return add(list, h("p", { class: "small faint" }, "No segments yet. A chain takes 2 to 6."));
    const quote = local && local() ? local().now().quote : null;
    if (quote) add(list, arr(quote.problems).map((x) => h("p", { class: "small warn" }, String(x)))); // what a render of this take has against it
    add(list, h("ol", { class: "fm-reflist" }, segs.map((s, i) => {
      const k = i + 1;
      const panel = panelSel(s.panel || "");
      const seed = h("input", { class: "input narrow", type: "number", min: "0", step: "1", value: s.seed === null || s.seed === undefined ? "" : String(s.seed), attrs: { "aria-label": `Seed of segment ${k}` } });
      const out = segOut;
      return h("li", {},
        h("div", { class: "row wrap" }, h("span", { class: "small muted" }, `segment ${k}`), panel.el, seed,
          button(act("save"), {
            small: true,
            onClick: async () => {
              const body = { op: "job.segment.set", scene: sc.sid, id: jb.id, k };
              if (panel.value() && panel.value() !== s.panel) body.panel = panel.value();
              const n = intOrNull(seed.value);
              if (Number.isNaN(n)) return add(clear(out), h("div", { class: "hint red" }, "The seed is a whole number."));
              if (n !== null && n !== s.seed) body.seed = n;
              if (!body.panel && body.seed === undefined) return add(clear(out), h("div", { class: "small muted" }, "Nothing changed."));
              if (await runOp(ctx.project, body, { host: out, model })) await again();
            },
          }),
          button(act("remove"), { small: true, kind: "small ghost", onClick: async () => { if (await runOp(ctx.project, { op: "job.segment.remove", scene: sc.sid, id: jb.id, k }, { host: out, model })) await again(); } })),
        partAgain(ctx, job, s, k, { local, seed, panel, out, close }));
    })));
  };
  paint();
  add(host,
    h("h3", { class: "fm-title" }, "Segments of the chain"),
    list,
    segOut,
    h("div", { class: "row wrap" }, addPanel.el, addSeed,
      button(act("new", "New Part"), {
        small: true, kind: "small primary",
        onClick: async () => {
          clear(addOut);
          if (!addPanel.value()) return add(addOut, h("div", { class: "hint red" }, "Choose a panel."));
          const body = { op: "job.segment.add", scene: sc.sid, id: jb.id, panel: addPanel.value() };
          const n = intOrNull(addSeed.value);
          if (Number.isNaN(n)) return add(addOut, h("div", { class: "hint red" }, "The seed is a whole number."));
          if (n !== null) body.seed = n;
          if (await runOp(ctx.project, body, { host: addOut, model })) {
            addSeed.value = "";
            await again();
          }
        },
      })),
    addOut,
    opAction({ project: ctx.project, label: act("clear", "Clear the Chain"), kind: "small ghost", body: { op: "job.segment.clear", scene: sc.sid, id: jb.id }, onDone: async (res) => { toastUndo(ctx, `The chain of ${titleOf(`job:${jb.id}`)} is cleared.`, { n: res.change && res.change.n, after: again }); await again(); } }).el);
  return { el: host, refresh: (d, j) => { model = d.model; job = j; paint(); } };
}

/** Edit a job: basics (job.set), references (job.ref.*), H3 (job.set), segments (job.segment.*). local(): the take's render on the page, for the press on one part of a chain. */
export function openJobForm(ctx, jid, local = null) {
  return formDialog(ctx, `Every Setting of ${titleOf(`job:${jid}`)}`, {
    build: (data, again, close) => {
      const found = findJob(data, jid);
      if (!found) return { el: h("p", { class: "red" }, "This take is not in the world any more.") };
      const { sc, jb } = found;
      const fixed = { scene: sc.sid, id: jid };
      const shotOpts = () => { const s = findJob(cur, jid); return arr(s && s.sc.shots).map((x) => [x.id, shortTitle(`shot:${x.id}`)]); };
      let cur = data;
      const basics = fieldForm({
        project: ctx.project, op: "job.set", fixed, title: "The take", model: data.model, onSaved: again, values: jobBasics(jb),
        fields: [
          { key: "target", kind: "select", options: () => vocab(cur, "targets").map((t) => [t, (cur.model.vocab.target_labels || {})[t] || t]) },
          { key: "duration", kind: "num" },
          { key: "shots", kind: "checks", options: shotOpts, empty: "The scene has no shots." },
          // the desk picks the route from the target; only a job.json written by hand can hold another
          ...(jb.by_hand ? [{ key: "route", kind: "text" }] : []),
        ],
      });
      const h3form = fieldForm({
        project: ctx.project, op: "job.set", fixed, title: "H3", model: data.model, onSaved: again, values: h3Values(jb),
        fields: [
          { key: "video", kind: "text", placeholder: "jobs/j1/clip.mp4", hint: "Empty clears it." },
          { key: "images", kind: "int" },
          { key: "audio", kind: "int" },
          { key: "h3_mode", kind: "select", options: () => [["", "from its pictures"], ...vocab(cur, "h3_modes")] },
          { key: "continuity", kind: "select", options: () => vocab(cur, "continuity") },
          { key: "frames_per_segment", kind: "int" },
        ],
      });
      const refs = refsBlock(ctx, data, sc, jb, again);
      const segs = segmentsBlock(ctx, data, sc, jb, again, local, close);
      const h3host = h("div", {}, h3form.el, segs.el);
      const showH3 = (job) => { h3host.hidden = job.target !== "h3"; segs.el.hidden = (job.h3 ? job.h3.continuity : sc.motion && sc.motion.mode) !== "chain"; };
      showH3(jb);
      return {
        el: h("div", { class: "fm-job" },
          h("p", { class: "small muted" }, `${titleOf(`scene:${sc.sid}`)}, ${arr(jb.takes).length} ${arr(jb.takes).length === 1 ? "version" : "versions"}`),
          basics.el, refs.el, h3host),
        refresh: (d) => {
          cur = d;
          const f = findJob(d, jid);
          if (!f) return;
          basics.refresh(jobBasics(f.jb));
          h3form.refresh(h3Values(f.jb));
          refs.refresh(d, f.jb);
          segs.refresh(d, f.jb);
          showH3(f.jb);
        },
      };
    },
  });
}

/** The pictures of the cast, then the places, then the props of `shots`: [{what, name, file}], what a new job sends at first. */
function picturesOf(data, sc, shots) {
  const of = arr(sc && sc.shots).filter((x) => shots.includes(x.id));
  const row = (what, name, all) => { const own = (sc.wears || {})[`${what}:${name}`]; const file = own === undefined ? all : own; return file && file.exists ? [{ what, name, file }] : []; };
  return [
    ...[...new Set(of.flatMap((x) => arr(x.shows.cast)))].flatMap((n) => row("cast", n, (castEntry(data, n) || {}).sheet_file)),
    ...[...new Set(of.map((x) => x.shows.location).filter(Boolean))].flatMap((n) => row("location", n, (arr(data.model.locations).find((l) => l.name === n) || {}).plate_file)),
    ...[...new Set(of.flatMap((x) => arr(x.shows.props)))].flatMap((n) => row("prop", n, (arr(data.model.props).find((p) => p.name === n) || {}).picture_file)),
  ];
}

/**
 * Add a job to a scene (job.add); `onAdded(jid)` after the save. The shots no job makes yet are ticked, and with each shot the
 * pictures of its cast and places: what is ticked is what the job sends, no more than its model takes. `first(jid)`: what is saved
 * on it before its prompt is written, as the desk answers it; null when that failed, and then no prompt is written.
 */
/** only: the shots it begins with; without it, every shot of the scene no job makes yet, or every shot if all have one. */
export function openJobAdd(ctx, scene, onAdded, only, first) {
  const stayed = stayer();
  return formDialog(ctx, act("add_take").words, {
    build: (data, again, close, added) => {
      const at = { scene: scene || (arr(data.model.scenes)[0] || {}).sid || "", target: "", shots: [], out: new Set() };
      const sc = () => sceneOf(data, at.scene);
      const free = () => { const made = arr(sc() && sc().jobs).filter((j) => !j.rehearses).flatMap((j) => arr(j.shots)); const all = arr(sc() && sc().shots).map((x) => x.id), left = all.filter((x) => !made.includes(x)); return left.length ? left : all; };
      // the model of the last take of this scene, or of the film; a film with no take yet begins with the free one
      at.target = [...arr(data.model.scenes).flatMap((s) => arr(s.jobs)), ...arr(sc() && sc().jobs)].filter((j) => !j.rehearses).map((j) => j.target).filter((t) => t && t !== "own").pop() || "h3";
      const shotBox = h("div", { class: "fm-checks", attrs: { role: "group", "aria-label": "Shots" } });
      const pictureBox = h("div", { attrs: { role: "group", "aria-label": "Pictures it sends" } });
      const key = (p) => `${p.what}:${p.name}`;
      const tick = (checked, onChange, disabled = false) => h("input", { type: "checkbox", checked, disabled, on: { change: (e) => onChange(e.target.checked) } });
      let form = null;
      /** As long as its shots are, until another length is typed. */
      const span = () => {
        const s = arr(sc() && sc().shots).filter((x) => at.shots.includes(x.id)).map((x) => arr(x.range_s)).reduce((n, [a, b]) => n + (b > a ? b - a : 0), 0);
        return s > 0 ? Math.round(s * 100) / 100 : "";
      };
      const values = () => ({ scene: at.scene, target: at.target, duration: span() });
      const paintShots = () => {
        const all = arr(sc() && sc().shots);
        add(clear(shotBox), all.length ? all.map((x) => h("label", { class: "fm-checkitem small" }, tick(at.shots.includes(x.id), (on) => {
          at.shots = all.map((y) => y.id).filter((y) => (y === x.id ? on : at.shots.includes(y)));
          paintPictures();
          form.refresh(values());
        }), " ", shortTitle(`shot:${x.id}`))) : h("span", { class: "small faint" }, "The scene has no shots."));
      };
      const limit = () => { const n = ((sc() || {}).pictures || {})[at.target]; return n === null || n === undefined ? Infinity : n; };
      const sent = () => picturesOf(data, sc(), at.shots).filter((p) => !at.out.has(key(p))).slice(0, limit());
      const inShots = () => [...new Set(arr(sc() && sc().shots).filter((x) => at.shots.includes(x.id)).flatMap((x) => [...arr(x.cast), x.shows.location, ...arr(x.shows.props)].filter(Boolean)))];
      const paintPictures = () => {
        const all = picturesOf(data, sc(), at.shots);
        const go = sent().map(key);
        const over = all.filter((p) => !at.out.has(key(p)) && !go.includes(key(p)));
        add(clear(pictureBox),
          all.length ? h("div", { class: "row wrap" }, all.map((p) => h("label", { class: "fm-checkitem small" },
            tick(go.includes(key(p)), (on) => { at.out[on ? "delete" : "add"](key(p)); paintPictures(); }, over.includes(p)), " ", mediaThumb(p.file), " ", p.name)))
            : h("span", { class: "small faint" }, !at.shots.length ? "Tick a shot: the pictures of its cast and places come with it." : inShots().length ? `${inShots().join(", ")}: no picture yet.` : "Nobody is set in these shots, and no place: say who is in each on its own page. Then their pictures come with it."),
          over.length ? h("div", { class: "small warn" }, limit() ? `The model takes ${limit()} ${limit() === 1 ? "picture" : "pictures"}, so these are not sent: ${over.map((p) => p.name).join(", ")}.` : `A chained take sends its own pictures only, so these are not sent: ${over.map((p) => p.name).join(", ")}.`) : null);
      };
      const start = () => { const left = free(); at.shots = only && at.scene === scene && !only.some((id) => left.includes(id)) ? only : left; // every shot without a take yet, unless it was asked for ones that have one
        at.out = new Set(); paintShots(); paintPictures(); };
      start();
      const own = (el, send) => ({ kind: "own", always: true, control: () => ({ el, get: () => null, set: () => {}, focus: () => {} }), send: () => ({ value: send() }) });
      const fill = h("input", { type: "checkbox", checked: true, attrs: { "aria-label": "Have its prompt written and its settings chosen" } });
      const by = whoSelect();
      const fillRow = h("div", { class: "fm-checkitem small" }, h("label", {}, fill, " Have"), by.el, " write its prompt and choose its settings. Nothing is started.");
      const fields = [
        { key: "scene", label: "Scene", kind: "select", required: true, options: () => arr(data.model.scenes).map((s) => [s.sid, titleOf(`scene:${s.sid}`)]), onPick: (v) => { at.scene = v; start(); form.refresh(values()); } },
        { key: "name", kind: "text", hint: "Empty: it is called after its shots." },
        { key: "duration", kind: "num", always: true },
        { key: "target", kind: "select", always: true, options: () => vocab(data, "targets").map((t) => [t, (data.model.vocab.target_labels || {})[t] || t]), onPick: (v) => { at.target = v; paintPictures(); for (const x of [fillRow, pictureBox]) x.closest(".fm-row").hidden = v === "own"; } },
        { key: "shots", ...own(shotBox, () => at.shots) },
        { key: "pictures", ...own(pictureBox, () => sent().map((p) => ({ [p.what]: p.name }))) },
        { key: "fill", label: "Prompt and settings", ...own(fillRow, () => undefined) }, // the page's own: never sent
      ];
      form = fieldForm({
        project: ctx.project, op: "job.add", fixed: { id: data.model.next.job }, fields, values: values(), saveLabel: act("add_take"), review: false, model: data.model,
        onSaved: async (res) => {
          const jid = res.change && typeof res.change.item === "string" ? res.change.item.replace(/^job:/, "") : null;
          const then = jid && first ? await first(jid) : null;
          added(then ? { ...res, undo: [res.change.n, then.change.n] } : res, { said: "The take is added.", ...(jid && onAdded && stayed() ? { go: () => onAdded(jid) } : {}) });
          await refreshAll(ctx).catch(() => {});
          if (jid && (then || !first) && fill.checked && at.target !== "own") {
            pressed(by.value(), () => ctx.discuss("project", "The world's conversation", { mode: "do", send: true, text: fillMessage(jid, at.target) }));
          }
        },
      });
      form.el.querySelector(".fm-foot .btn").after(button(act("cancel"), { small: true, kind: "ghost", onClick: () => close() }));
      return form;
    },
  });
}

// ----------------------------------------------------------------------------- flags
/** File a flag on an item (flag.add, by the director). `item` is its thread key ("project", "job:j1", ...). */
export function openFlagAdd(ctx, item) {
  return formDialog(ctx, item === "project" ? "Remind Me" : `Remind Me: ${titleOf(item)}`, {
    build: (data, again, close, added) => {
      const form = fieldForm({
        project: ctx.project, op: "flag.add", fixed: { item }, saveLabel: "Add", review: false, model: data.model,
        fields: [
          { key: "text", kind: "area", rows: 3, required: true },
          { key: "cause", kind: "text", hint: "What it comes from, when you know." },
        ],
        values: {},
        onSaved: async (res) => { added(res); await refreshAll(ctx).catch(() => {}); },
      });
      return { el: form.el };
    },
  });
}

// ----------------------------------------------------------------------------- written versions: beats, plan, prompt
const TEXT_WORDS = { beats: "beats", plan: "plan", prompt: "prompt", story: "story", script: "script", song: "song brief" };

/**
 * Write a new version of a scene's beats or plan, or of a job's prompt (text.new): the current text to start from,
 * the director's note. `textUrl` is the current version's text (none: `start`, the outline a first one opens with).
 */
export function openTextForm(ctx, scope, kind, { textUrl = null, version = null, start = "" } = {}) {
  const what = `${TEXT_WORDS[kind] || kind} of ${scope}`;
  return formDialog(ctx, `A new version of the ${what}`, {
    build: (data, again, close, added) => {
      const area = h("textarea", { class: "textarea", rows: 16, id: `txt-${scope}-${kind}`, attrs: { spellcheck: "true" } });
      const note = h("input", { class: "input", type: "text", id: `txtnote-${scope}-${kind}` });
      const out = h("div", { class: "fm-out" });
      let busy = false;
      if (!textUrl) area.value = area.defaultValue = start;
      if (textUrl) {
        area.placeholder = "Reading the current version...";
        api.text(textUrl).then((r) => { if (!area.value) area.value = area.defaultValue = (r && r.text) || ""; area.placeholder = ""; }, (e) => { area.placeholder = ""; add(out, h("div", { class: "small warn" }, `The current text could not be read: ${errorText(e)}`)); });
      }
      const store = async (review) => {
        if (busy) return;
        clear(out);
        if (!area.value.trim()) return add(out, h("div", { class: "hint red", attrs: { role: "alert" } }, "Write the text first."));
        if (kind === "beats" && start && area.value === start) return add(out, h("div", { class: "hint red", attrs: { role: "alert" } }, "Write your own words over the outline first."));
        busy = true;
        const body = { op: "text.new", scope, kind, text: area.value };
        if (note.value.trim()) body.note = note.value.trim();
        const res = await runOp(ctx.project, body, { host: out, review, model: data.model });
        busy = false;
        if (res) {
          added(res, { said: `The ${what} ${kind === "beats" ? "are" : "is"} saved. This version is the one in use.` });
          await refreshAll(ctx).catch(() => {});
        }
      };
      const save = button(act("save", "Save as a New Version"), { kind: "primary small", onClick: () => store(false) });
      return {
        el: h("div", { class: "fm" },
          h("p", { class: "small muted" }, version ? `${textUrl ? `Starts from ${version}. ` : ""}Saving adds a version, which is then the one in use; the earlier ones stay.` : start ? "Write over the outline, or draft it another way: the headings are what the desk reads. Saving adds the first version." : "Saving adds the first version."),
          h("div", { class: "field" }, h("label", { htmlFor: area.id }, "Text"), area),
          h("div", { class: "field" }, h("label", { htmlFor: note.id }, "Note on this version"), note),
          h("div", { class: "row wrap fm-foot" }, save, reviewButton("Save", () => store(true))),
          out),
      };
    },
  });
}
