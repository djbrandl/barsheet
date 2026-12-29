// barsheet desk: the forms for the model's items, each in a wide dialog built from the shared field form (form.js):
// scene, shot, cast member, location, library entry, job. Every Save is one `set` op; vocabularies come from the
// model's `vocab`; after a save the model is re-read and the forms take its values without dropping what was typed.

import { whoSelect } from "./whopick.js";
import { listPick } from "./picker.js";
import { act } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, fmt, button, modal, confirmDialog, spinner, errorText, mediaThumb, field, toast } from "./ui.js";
import { fieldForm, opAction, runOp, reviewButton, withoutReview } from "./form.js";
import { afterSave, note, carryNote, fillMessage } from "./bar.js";
import { fieldOf, flag } from "./kinds.js";
import { KINDS } from "./schema.js";
import { OF } from "./subjects.js";
import { toastUndo } from "./activity.js";
import { sourceFields } from "./sources.js";
import { unsavedIn } from "./shootstate.js";
import { titleOf, shortTitle, nameOf, inWords, say } from "./names.js";
import { pressed } from "./models.js";

const arr = (x) => (Array.isArray(x) ? x : []);

/** Refetch the project and update the open view (the shell's refreshAll), so the page shows the write. */
const refreshAll = (ctx) => (ctx.refreshAll ? ctx.refreshAll() : ctx.refreshProject());
const IMAGE_EXT = /\.(png|jpe?g|webp|gif)$/i;
const AUDIO_EXT = /\.(wav|mp3|flac|ogg|m4a)$/i;

/** {model, inbox} for a form; the inbox only when asked. */
async function loadAll(project, withInbox) {
  const [model, refs, voices] = await Promise.all([api.model(project), withInbox ? api.refs(project) : Promise.resolve(null),
    api.voices().catch(() => null)]);
  if (voices) VOICES = { list: arr(voices.voices).filter((v) => v && v.id), left: voices.left ?? null, fetched: voices.fetched || null, time: voices.time || null };
  return { model, inbox: refs ? arr(refs.inbox).filter((f) => f && f.exists) : [] };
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
  const fetchBtn = button(act("fetch", "Fetch my voices"), {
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
export function formDialog(ctx, title, { inbox = false, review = true, build }) {
  const project = ctx.project;
  const body = h("div", { class: "fm-dialog" }, h("div", { class: "muted" }, spinner(), " Reading the model..."));
  let closed = false;
  let built = null;
  // a view that holds its redraws while a dialog is up passes `dialogOpened` / `dialogClosed` on the ctx
  if (ctx.dialogOpened) ctx.dialogOpened();
  const m = modal({ title, body, wide: true, onClose: () => { closed = true; if (ctx.dialogClosed) ctx.dialogClosed(); } });
  const again = async () => {
    try {
      const data = await loadAll(project, inbox);
      if (closed) return;
      if (built && built.refresh) built.refresh(data);
    } catch (e) {
      if (!closed) add(body, h("div", { class: "hint red" }, errorText(e)));
    }
    refreshAll(ctx).catch(() => {});
  };
  loadAll(project, inbox).then(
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

/** Options for a file field: the inbox files of a kind, as [path, label]. The current value stays listed by the form. */
function inboxOptions(data, test) {
  return [["", "(none)"], ...data.inbox.filter((f) => test.test(f.name || "")).map((f) => [f.path, `inbox: ${f.name}`])];
}

/** Options for a sheet or plate: the inbox pictures, then the library's own pictures that name `name` (under `key`). */
function pictureOptions(data, key, name) {
  const named = arr(data.model.library).filter((e) => name && !e.to_make && e.kind === "image" && e.file && e.file.exists && arr(e[key]).includes(name));
  return [...inboxOptions(data, IMAGE_EXT), ...named.map((e) => [e.path, `${((e.parent && e.parent.change) || e.about || e.file.name).slice(0, 80)} (${e.id})`])];
}

/** A remove button, one press: after the op the notice (`shown(res)`) says what went, with Undo in it. */
export function removeAction(ctx, label, body, shown) {
  return opAction({
    project: ctx.project, label, kind: "small danger", body,
    onDone: async (res) => {
      shown({ ...res, removed: true });
      await refreshAll(ctx).catch(() => {});
    },
  }).el;
}

// ----------------------------------------------------------------------------- scene
/** Add a scene: what it is called, and what it is for. `onAdded(sid)` after the save. */
export function openSceneAdd(ctx, onAdded) {
  const name = h("input", { class: "input", type: "text", attrs: { maxlength: "120" } });
  const purpose = h("textarea", { class: "textarea", rows: 2 });
  smallForm({ title: "New scene", body: [field(fieldOf("scene", "name").label, name), field(fieldOf("scene", "purpose").label, purpose)], first: name, needs: "Say what the scene is called.", label: act("new", "Add the scene"), send: async () => {
    const { next } = await api.model(ctx.project, ctx.film);
    const res = await api.set(ctx.project, { op: "scene.add", sid: next.scene, name: name.value.trim(), ...(purpose.value.trim() ? { purpose: purpose.value.trim() } : {}), ...(ctx.film ? { film: ctx.film } : {}) });
    afterSave(ctx, res, `${name.value.trim()} is added.`);
    await refreshAll(ctx).catch(() => {});
    carryNote();
    if (onAdded) onAdded(next.scene);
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

// ----------------------------------------------------------------------------- cast and locations
const pictureHint = (name) => `${name ? "A picture from the inbox, or one in the library that names it; (none) clears it." : "A picture from the inbox, if there is one."} With none, it is listed under Wanted.`;
const castEntry = (data, name) => arr(data.model.cast).find((c) => c.name === name) || null;
const placeEntry = (data, name) => arr(data.model.locations).find((l) => l.name === name) || null;

function castFields(data, name) {
  return [
    { key: "sheet", kind: "select", options: () => pictureOptions(data, "cast", name), hint: pictureHint(name) },
    { key: "voice", kind: "select", options: () => inboxOptions(data, AUDIO_EXT), hint: "A sound from the inbox; (none) clears it." },
    { key: "height", kind: "text" },
    { key: "colour", kind: "text" },
    { key: "lora", kind: "text" },
    VOICES.list.length
      ? { key: "voice_id", kind: "select", options: voiceOptions, onPick: (id) => (id ? { voice_name: voiceName(id) } : {}), hint: "From the voices on the account. (none) clears it." }
      : { key: "voice_id", kind: "text", hint: "The voice service's id for this character's voice. Empty clears it." },
    { key: "voice_name", kind: "text", hint: "What the voice is called, for you." },
    { key: "about", kind: "area", rows: 3 },
    ...sourceFields(data, "cast", name),
  ];
}

// ----------------------------------------------------------------------------- spoken lines
const NARRATOR = "narrator";

function lineFields(data, adding) {
  const speakers = () => [...arr(data.model && data.model.cast).map((c) => [c.name, c.name]), [NARRATOR, "narrator"]];
  return [
    { key: "who", kind: "select", options: speakers, required: adding, hint: "A cast member, or the narrator." },
    { key: "text", kind: "area", rows: 3, required: adding },
    VOICES.list.length
      ? { key: "voice_id", kind: "select", options: voiceOptions, hint: "(none): the speaker's voice from the cast." }
      : { key: "voice_id", kind: "text", hint: "Empty: the speaker's voice from the cast." },
    { key: "at", kind: "num", clearable: true },
    { key: "note", kind: "text", hint: "How it is said, for the voice." },
    ...(adding ? [{ key: "pos", kind: "int", hint: "Empty: after the last line." }] : []),
  ];
}

const lineEntry = (data, scene, id) => {
  const sc = arr(data.model && data.model.scenes).find((x) => x.sid === scene);
  const i = sc ? arr(sc.lines).findIndex((x) => x.id === id) : -1;
  if (i < 0) return null;
  const ln = sc.lines[i];
  return { who: ln.who, text: ln.text, voice_id: ln.voice_id || "", at: ln.at_s ?? "", note: ln.note || "", pos: i + 1 };
};

/** Add a spoken line to a scene (line.add). */
export function openLineAdd(ctx, scene, onAdded) {
  return formDialog(ctx, `New line in ${inWords(`scene:${scene}`)}`, {
    build: (data, again, close, added) => {
      const form = fieldForm({
        project: ctx.project, op: "line.add", fixed: { scene }, fields: lineFields(data, true), values: { who: "", text: "" }, saveLabel: "Add", model: data.model, extra: voicesBlock(again),
        onSaved: async (res) => { added(res, { after: onAdded }); await refreshAll(ctx).catch(() => {}); },
      });
      return { el: form.el };
    },
  });
}

/** Edit a spoken line (line.set). */
export function openLineForm(ctx, scene, id, onChanged) {
  return formDialog(ctx, titleOf(`line:${scene}/${id}`), {
    build: (data, again, close, added) => {
      const v = lineEntry(data, scene, id);
      if (!v) return { el: h("p", { class: "red" }, "This line is not there any more.") };
      const form = fieldForm({
        project: ctx.project, op: "line.set", fixed: { scene, id }, fields: lineFields(data, false), values: v, model: data.model, extra: voicesBlock(again),
        onSaved: async (res) => { added(res, { after: onChanged }); await refreshAll(ctx).catch(() => {}); },
      });
      return {
        el: form.el,
        refresh: (d) => { const x = lineEntry(d, scene, id); if (x) form.refresh(x); },
      };
    },
  });
}

/** Add a character or a place (kind: cast | location | prop): its name, a picture if there is one, and what it looks like. */
export function openSubjectAdd(ctx, kind, onAdded) {
  const K = KINDS[kind];
  const name = h("input", { class: "input", type: "text", attrs: { maxlength: "80" } });
  const file = h("input", { class: "input", type: "file", accept: "image/*" });
  const about = h("textarea", { class: "textarea", rows: 3 });
  smallForm({ title: `New ${K.word.toLowerCase()}`, body: [field(fieldOf(kind, "name").label, name), field("Its picture, or later", file), field(fieldOf(kind, "about").label, about)], first: name, needs: "It needs a name.", label: act("new", `Add the ${K.word.toLowerCase()}`), send: async () => {
    const called = name.value.trim();
    const picture = file.files[0] || null;
    const up = picture ? await api.uploadBeside(ctx.project, picture) : null; // first, so that a file it cannot take adds nothing
    const res = await api.set(ctx.project, { op: `${kind}.set`, name: called, ...(about.value.trim() ? { about: about.value.trim() } : {}) });
    const got = up ? await api.set(ctx.project, { op: `${kind}.fill`, name: called, file: up.file.path }) : null;
    afterSave(ctx, got || res, `${called} is added${up ? ", with its picture" : ""}.`);
    await refreshAll(ctx).catch(() => {});
    carryNote();
    if (onAdded) onAdded(called);
  } });
}

/** Edit a cast member (cast.set); remove (cast.remove). */
export function openCastForm(ctx, name) {
  return formDialog(ctx, name, {
    inbox: true,
    build: (data, again, close, added) => {
      const c = castEntry(data, name);
      if (!c) return { el: h("p", { class: "red" }, `${name} is not in the cast.`) };
      const form = fieldForm({ project: ctx.project, op: "cast.set", fixed: { name }, fields: castFields(data, name), values: c, model: data.model, onSaved: async (res) => { added(res); await refreshAll(ctx).catch(() => {}); }, extra: voicesBlock(again) });
      return {
        el: h("div", {}, form.el, h("div", { class: "fm-danger" }, removeAction(ctx, "Remove from the cast", { op: "cast.remove", name }, (res) => added(res, { said: `${name} is removed from the cast.` })))),
        refresh: (d) => { const x = castEntry(d, name); if (x) form.refresh(x); },
      };
    },
  });
}

function thingFields(data, kind, name) {
  return [
    { key: "about", kind: "area", rows: 3, hint: `What the ${KINDS[kind].word.toLowerCase()} looks like. Words are enough to add it.` },
    { key: OF[kind].picture, kind: "select", options: () => pictureOptions(data, OF[kind].list, name), hint: pictureHint(name) },
    ...sourceFields(data, OF[kind].list, name),
  ];
}

/** Edit a place (location.set); remove (location.remove). */
export const openLocationForm = (ctx, name) => openThingForm(ctx, "location", name);
/** Edit a prop (prop.set); remove (prop.remove). */
export const openPropForm = (ctx, name) => openThingForm(ctx, "prop", name);

function openThingForm(ctx, kind, name) {
  const entry = (data) => arr(data.model[OF[kind].list]).find((x) => x.name === name) || null;
  const word = KINDS[kind].word.toLowerCase();
  return formDialog(ctx, name, {
    inbox: true,
    build: (data, again, close, added) => {
      const l = entry(data);
      if (!l) return { el: h("p", { class: "red" }, `${name} is not a ${word} of this world.`) };
      const form = fieldForm({ project: ctx.project, op: `${kind}.set`, fixed: { name }, fields: thingFields(data, kind, name), values: l, model: data.model, onSaved: async (res) => { added(res); await refreshAll(ctx).catch(() => {}); } });
      return {
        el: h("div", {}, form.el, h("div", { class: "fm-danger" }, removeAction(ctx, `Remove this ${word}`, { op: `${kind}.remove`, name }, (res) => added(res, { said: `The ${word} ${name} is removed.` })))),
        refresh: (d) => { const x = entry(d); if (x) form.refresh(x); },
      };
    },
  });
}

// ----------------------------------------------------------------------------- library entries
const libEntry = (data, id) => arr(data.model.library).find((x) => x.id === id) || null;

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
const routeOptions = (data) => [["", "(none)"], ...vocab(data, "lib_routes").map((r) => [r, routeWords(data.model, r)])];

function libFields(data, { made = true, id = null } = {}) {
  return [
    { key: "name", kind: "text" },
    { key: "tags", kind: "list", hint: "Lowercase words, comma separated (character, location, look, prop, voice...)." },
    { key: "about", kind: "area", rows: 3 },
    { key: "cast", kind: "checks", options: () => castNames(data), empty: "No cast yet." },
    { key: "locations", kind: "checks", options: () => placeNames(data), empty: "No places yet." },
    { key: "props", kind: "checks", options: () => propNames(data), empty: "No props yet." },
    { key: "scenes", kind: "checks", options: () => arr(data.model.scenes).map((s) => [s.sid, titleOf(`scene:${s.sid}`)]), empty: "No scenes yet." },
    { key: "route", kind: "select", options: () => routeOptions(data) },
    { key: "prompt", kind: "area", rows: 4 },
    ...(made ? [
      { key: "surface", kind: "text", hint: "Where a hand-made picture was made, like Gemini app." },
      { key: "uses", kind: "int", clearable: true, hint: "Empty clears it." },
    ] : []),
    ...sourceFields(data, null, id),
  ];
}

/** Edit a library entry (ref.set) or remove it (ref.remove: the entry goes, the file stays). */
export function openLibraryForm(ctx, id) {
  return formDialog(ctx, titleOf(`library:${id}`), {
    build: (data, again, close, added) => {
      const e = libEntry(data, id);
      if (!e) return { el: h("p", { class: "red" }, "This picture is not there any more.") };
      const form = fieldForm({ project: ctx.project, op: "ref.set", fixed: { id }, fields: libFields(data, { id }), values: e, model: data.model, onSaved: async (res) => { added(res); await refreshAll(ctx).catch(() => {}); } });
      return {
        el: h("div", {},
          h("div", { class: "row wrap fm-libhead" },
            e.to_make ? h("div", { class: "thumb placeholder" }, "not made yet") : mediaThumb({ exists: !!e.url || e.kind === "text", url: e.url, kind: e.kind, name: e.path }),
            h("div", {}, h("div", { class: "mono small" }, e.to_make ? "no file yet" : e.path), h("div", { class: "small muted" }, [e.kind, arr(e.used_by).length ? `used by ${arr(e.used_by).map((x) => titleOf(`job:${x}`)).join(", ")}` : "in no take yet"].join(" · ")))),
          form.el,
          h("div", { class: "fm-danger" }, removeAction(ctx, "Remove this picture", { op: "ref.remove", id }, (res) => added(res, { said: "Removed. Its file stays on disk." })))),
        refresh: (d) => { const x = libEntry(d, id); if (x) form.refresh(x); },
      };
    },
  });
}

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
        project: ctx.project, op: "ref.set", model: data.model, saveLabel: "Save the prompt",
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

/** Add an inbox file to the library (ref.add: the file moves to the references folder). */
export function openLibraryAdd(ctx, file) {
  return formDialog(ctx, `Add ${file.name} to the library`, {
    build: (data, again, close, added) => {
      const form = fieldForm({
        project: ctx.project, op: "ref.add", fixed: { file: file.path }, fields: libFields(data), values: {}, saveLabel: "Add to the library", model: data.model,
        onSaved: async (res) => { added(res); await refreshAll(ctx).catch(() => {}); },
      });
      // an add with nothing typed is still an add: the file alone is enough
      const anyway = opAction({ project: ctx.project, label: "Add with no tags yet", body: { op: "ref.add", file: file.path }, onDone: async (res) => { added(res); await refreshAll(ctx).catch(() => {}); } });
      return { el: h("div", {}, h("p", { class: "small muted" }, "The file moves from the inbox to the references folder and gets a library id."), form.el, anyway.el) };
    },
  });
}

/**
 * Add a wanted picture or file (ref.want): a library entry with no file yet, its prompt and route. `preset` fills
 * the cast, places or scenes it is for.
 */
export function openWantedAdd(ctx, preset = {}) {
  return formDialog(ctx, "Add a wanted asset", {
    build: (data, again, close, added) => {
      const fields = [
        { key: "kind", kind: "select", required: true, options: () => vocab(data, "ref_kinds") },
        ...libFields(data, { made: false }).map((f) => (f.key === "about" ? { ...f, required: true } : f)),
      ];
      const form = fieldForm({
        project: ctx.project, op: "ref.want", fields, saveLabel: "Add the wanted asset", model: data.model,
        values: { kind: "image", cast: arr(preset.cast), locations: arr(preset.locations), scenes: arr(preset.scenes), route: preset.route || "" },
        onSaved: async (res) => { added(res); await refreshAll(ctx).catch(() => {}); },
      });
      return { el: h("div", {}, h("p", { class: "small muted" }, "It is listed as wanted until its file is dropped in. Nothing makes it by itself."), form.el) };
    },
  });
}

/** A wanted picture with the look of picture `e` and the subject written here (ref.samelook). */
export function openSameLook(ctx, e, done) {
  return formDialog(ctx, `The recipe of ${titleOf(`library:${e.id}`)}, a different subject`, {
    review: false, // a new entry, which nothing uses yet
    build: (data, again, close, added) => {
      const fields = libFields(data, { made: false }).filter((f) => f.key !== "route");
      const first = (f) => (f.key === "about" ? { ...f, required: true, ask: "What the new picture shows" } : f);
      const open = ["about", "prompt"];
      const form = fieldForm({
        project: ctx.project, op: "ref.samelook", fixed: { id: e.id }, saveLabel: "Add the wanted picture", model: data.model,
        fields: [...open.map((k) => first(fields.find((f) => f.key === k))), ...fields.filter((f) => !open.includes(f.key)).map((f) => ({ ...f, fold: true }))],
        values: { tags: arr(e.tags), scenes: [] },
        onSaved: async (res) => {
          added({ ...res, affected: [] }, { said: "The wanted picture is added." }); // nothing uses it yet
          await refreshAll(ctx).catch(() => {});
          if (done && res.change) done(res.change.item);
        },
      });
      return { el: h("div", {}, h("p", { class: "small muted" }, "The model build, the LoRAs and the settings go along as this picture was made with. Nothing is made yet."), form.el) };
    },
  });
}

// ----------------------------------------------------------------------------- locks
const lockEntry = (data, id) => arr(data.model.locks).find((k) => k.id === id) || null;
// a lock's kind in words, and who may own it (fp.LOCK_KINDS)
export const LOCK_WORDS = { lens: "lens", light: "light", voice: "voice", behaviour: "behaviour", other: "other" };
const LOCK_OWNER_HINT = "Lens: none. Light: a place. Voice and behaviour: a cast member. Other: anyone, or none.";

function lockFields(data, adding) {
  const owners = () => [["", "(none)"], ...castNames(data).map((n) => [n, `${n} (cast)`]), ...placeNames(data).map((n) => [n, `${n} (place)`]), ...propNames(data).map((n) => [n, `${n} (prop)`])];
  return [
    { key: "kind", kind: "select", required: adding, options: () => vocab(data, "lock_kinds").map((k) => [k, LOCK_WORDS[k] || k]) },
    { key: "owner", kind: "select", options: owners, hint: LOCK_OWNER_HINT, says: ["owner"] },
    { key: "title", kind: "text" },
    { key: "text", kind: "area", rows: 4, required: adding, hint: "Every prompt these words apply to should carry these words as written." },
  ];
}

const lockValues = (k) => ({ kind: k.kind, owner: k.owner || "", title: k.title || "", text: k.text || "" });

/** One lock's earlier words and its state changes, newest first. */
function lockHistory(k) {
  const words = arr(k.history).slice().reverse();
  const states = arr(k.state_log).slice().reverse();
  return h("div", { class: "fm-history" },
    h("div", { class: "fm-sub" }, "Earlier words"),
    words.length
      ? h("ol", { class: "fm-histlist" }, words.map((x) => h("li", {},
          h("div", { class: "small faint" }, [x.by, x.date ? fmt.datetime(x.date) : ""].filter(Boolean).join(" · ")),
          h("div", { class: "small fm-histtext" }, x.text))))
      : h("p", { class: "small faint" }, "The words have not changed since the lock was added."),
    h("div", { class: "fm-sub" }, "State changes"),
    states.length
      ? h("ol", { class: "fm-histlist" }, states.map((x) => h("li", { class: "small" },
          h("b", {}, x.state), ` ${[x.by, x.date ? fmt.datetime(x.date) : ""].filter(Boolean).join(" · ")}`,
          x.evidence ? h("div", { class: "faint" }, `evidence: ${x.evidence}`) : null,
          x.note ? h("div", { class: "faint" }, x.note) : null)))
      : h("p", { class: "small faint" }, "Still a draft; no state change yet."));
}

/** New fixed words (lock.add) when `id` is null; else edit them (lock.set: the old words go to their history) or remove them. */
export function openLockForm(ctx, id, preset = {}) {
  return formDialog(ctx, id ? `Fixed words: ${titleOf(`lock:${id}`)}` : "New fixed words", {
    build: (data, again, close, added) => {
      if (!id) {
        const form = fieldForm({
          project: ctx.project, op: "lock.add", fields: lockFields(data, true), saveLabel: "Add", model: data.model,
          values: { kind: preset.kind || "", owner: preset.owner || "" },
          onSaved: async (res) => { added(res); await refreshAll(ctx).catch(() => {}); },
        });
        return { el: form.el };
      }
      const k = lockEntry(data, id);
      if (!k) return { el: h("p", { class: "red" }, "These fixed words are not there any more.") };
      const form = fieldForm({ project: ctx.project, op: "lock.set", fixed: { id }, fields: lockFields(data, false), values: lockValues(k), model: data.model, onSaved: async (res) => { added(res); await refreshAll(ctx).catch(() => {}); } });
      const hist = h("div", {}, lockHistory(k));
      return {
        el: h("div", {},
          k.state === "locked" ? h("p", { class: "small" }, "Locked: they cannot change until you unlock them.") : null,
          form.el, hist,
          h("div", { class: "fm-danger" }, removeAction(ctx, "Remove these words", { op: "lock.remove", id }, (res) => added(res, { said: "Removed." })))),
        refresh: (d) => { const x = lockEntry(d, id); if (x) { form.refresh(lockValues(x)); clear(hist).appendChild(lockHistory(x)); } },
      };
    },
  });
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
    pick.set(ofLibrary(arr(model.library), "Choose a picture..."), arr(model.library).some((e) => e.id === keep) ? keep : "");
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
    project: ctx.project, label: act("remove", "Remove all"), kind: "small ghost", body: { op: "job.ref.clear", scene: sc.sid, id: jb.id },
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
      button(act("new", "New part"), {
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
    opAction({ project: ctx.project, label: act("clear", "Clear the chain"), kind: "small ghost", body: { op: "job.segment.clear", scene: sc.sid, id: jb.id }, onDone: async (res) => { toastUndo(ctx, `The chain of ${titleOf(`job:${jb.id}`)} is cleared.`, { n: res.change && res.change.n, after: again }); await again(); } }).el);
  return { el: host, refresh: (d, j) => { model = d.model; job = j; paint(); } };
}

/** Edit a job: basics (job.set), references (job.ref.*), H3 (job.set), segments (job.segment.*). local(): the take's render on the page, for the press on one part of a chain. */
export function openJobForm(ctx, jid, local = null) {
  return formDialog(ctx, `Every setting of ${titleOf(`job:${jid}`)}`, {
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
    ...[...new Set(of.map((x) => x.shows.location).filter(Boolean))].flatMap((n) => row("location", n, (placeEntry(data, n) || {}).plate_file)),
    ...[...new Set(of.flatMap((x) => arr(x.shows.props)))].flatMap((n) => row("prop", n, (arr(data.model.props).find((p) => p.name === n) || {}).picture_file)),
  ];
}

/**
 * Add a job to a scene (job.add); `onAdded(jid)` after the save. The shots no job makes yet are ticked, and with each shot the
 * pictures of its cast and places: what is ticked is what the job sends, no more than its model takes.
 */
/** only: the shots it begins with; without it, every shot of the scene no job makes yet, or every shot if all have one. */
export function openJobAdd(ctx, scene, onAdded, only) {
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
          added(res, { said: "The take is added.", ...(jid && onAdded ? { go: () => onAdded(jid) } : {}) });
          await refreshAll(ctx).catch(() => {});
          if (jid && fill.checked && at.target !== "own") {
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
  return formDialog(ctx, item === "project" ? "Remind me" : `Remind me: ${titleOf(item)}`, {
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

// ----------------------------------------------------------------------------- the project's facts
const projectValues = (d) => {
  const f = d.format || {};
  const r = d.route || {};
  return {
    title: d.title || "", aspect: f.aspect || "", fps: f.fps ?? null, length: f.target_length_s ?? null, bpm: f.bpm ?? null,
    meter: f.meter || "", video: r.video || "", platform: r.platform || "", stills: r.stills || "", previs: r.previs || "",
    bin_days: d.bin_days ?? null, campaign_file: d.campaign_file || "",
  };
};

/** The project's own fields (project.set): title, format (what a new film starts with) and route. The bar length follows from the tempo and metre. */
export function openProjectFacts(ctx) {
  return formDialog(ctx, "Name, shape and tools", {
    build: (data, again, close, added) => {
      const d = ctx.data || {};
      const form = fieldForm({
        project: ctx.project, op: "project.set", saveLabel: "Save", model: data.model, values: projectValues(d),
        onSaved: async (res) => { added(res, { said: "Saved." }); await refreshAll(ctx).catch(() => {}); },
        fields: [
          { key: "title", kind: "text", says: ["title"] },
          { key: "aspect", kind: "text", placeholder: "16:9", says: ["aspect"] },
          { key: "fps", kind: "int", says: ["frame rate"] },
          { key: "length", kind: "num", clearable: true, hint: "What a new film starts with, in seconds. Empty clears it.", says: ["target length"] },
          { key: "bpm", kind: "num", clearable: true, hint: "What a new film starts with, in beats per minute. Empty clears it; the length of a bar follows.", says: ["tempo", "bpm"] },
          { key: "meter", kind: "text", placeholder: "3/4", says: ["metre", "meter"] },
          { key: "video", kind: "text", says: ["video route"] },
          { key: "platform", kind: "text", says: ["platform route"] },
          { key: "stills", kind: "select", hint: "What a new picture starts on. Each picture can be made with another.", options: () => [["", "(none)"], ...makersOf(data.model).map((m) => [m.route, m.label])], says: ["stills route"] },
          { key: "previs", kind: "text", says: ["previs route"] },
          { key: "bin_days", kind: "int", hint: "What was removed or edited over can be put back for this long, then it goes for good; 0 keeps it for good. A new time counts from today for what is already kept, so nothing goes at once. Archives are never emptied.", says: ["removed things"] },
          { key: "campaign_file", kind: "text", hint: "The whole path of your own campaign file, a .md or .txt outside this platform. It is read when a change is drafted from session notes and written only when you press Write. Empty clears it.", says: ["campaign file"] },
        ],
      });
      return {
        el: h("div", {}, form.el, h("p", { class: "small muted" }, "What a take may cost is set on the take.")),
        // the project's own read, not the shell's copy, which catches up only after the save
        refresh: () => api.project(ctx.project).then((pd) => form.refresh(projectValues(pd)), () => {}),
      };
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
      const save = button(act("save", "Save as a new version"), { kind: "primary small", onClick: () => store(false) });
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
