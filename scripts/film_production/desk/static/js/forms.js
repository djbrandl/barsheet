// barsheet desk: the forms for the model's items, each in a wide dialog built from the shared field form (form.js):
// scene, shot, cast member, location, library entry, job. Every Save is one `set` op; vocabularies come from the
// model's `vocab`; after a save the model is re-read and the forms take its values without dropping what was typed.

import { api } from "./api.js";
import { h, add, clear, fmt, gradePill, button, modal, confirmDialog, spinner, errorText, mediaThumb, field, toast } from "./ui.js";
import { fieldForm, opAction, runOp, reviewButton, withoutReview, refusalView } from "./form.js";
import { afterSave, note, fillMessage } from "./bar.js";
import { toastUndo } from "./activity.js";
import { sourceFields } from "./sources.js";
import { titleOf, shortTitle } from "./names.js";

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
  const fetchBtn = button("Fetch my voices", {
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
const sceneOf = (data, sid) => arr(data.model.scenes).find((s) => s.sid === sid) || null;

/** Options for a file field: the inbox files of a kind, as [path, label]. The current value stays listed by the form. */
function inboxOptions(data, test) {
  return [["", "(none)"], ...data.inbox.filter((f) => test.test(f.name || "")).map((f) => [f.path, `inbox: ${f.name}`])];
}

/** Options for a sheet or plate: the inbox pictures, then the library's own pictures that name `name` (under `key`). */
function pictureOptions(data, key, name) {
  const named = arr(data.model.library).filter((e) => name && !e.wanted && e.kind === "image" && e.file && e.file.exists && arr(e[key]).includes(name));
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
const sceneValues = (sc) => ({ name: sc.name, purpose: sc.purpose, value: sc.value, driver: sc.driver, tone: sc.tone, blocking: sc.blocking, order: sc.order, track: sc.track, motion: sc.motion && sc.motion.mode, motion_note: sc.motion && sc.motion.note, film: sc.film || "" });
const filmOptions = (data) => arr(data.model.films).map((f) => [f.id, f.title ? `${f.id} ${f.title}` : f.id]);

function sceneFields(data, adding) {
  return [
    ...(adding ? [{ key: "sid", label: "Scene id", kind: "text", required: true, hint: "Letters, digits, _ . or -, like s03." }] : []),
    { key: "name", label: "Name", kind: "text", required: adding },
    { key: "purpose", label: "Purpose", kind: "area", rows: 2 },
    { key: "order", label: "Order", kind: "int" },
    { key: "film", label: "Film", kind: "select", options: () => filmOptions(data), hint: adding ? "Empty: the only film." : "Moving a scene moves its shots, runs and takes with it." },
    ...(adding ? [] : [
      { key: "value", label: "What turns in it", kind: "text", hint: "How it opens, and how it closes." },
      { key: "driver", label: "Who wants what", kind: "text" },
      { key: "tone", label: "Tone", kind: "text" },
      { key: "blocking", label: "Who stands where", kind: "area", rows: 2 },
      { key: "track", label: "Track", kind: "select", options: () => vocab(data, "tracks") },
      { key: "motion", label: "Motion for a local H3 run", kind: "select", options: () => vocab(data, "motion_modes") },
      { key: "motion_note", label: "Motion note", kind: "text" },
    ]),
  ];
}

/** Edit a scene (scene.set) or remove it (scene.remove). */
export function openSceneForm(ctx, sid) {
  return formDialog(ctx, `Scene ${sid}`, {
    build: (data, again, close, added) => {
      const sc = sceneOf(data, sid);
      if (!sc) return { el: h("p", { class: "red" }, `Scene ${sid} is not in the model.`) };
      const form = fieldForm({ project: ctx.project, op: "scene.set", fixed: { sid }, fields: sceneFields(data, false), values: sceneValues(sc), model: data.model, onSaved: async (res) => { added(res); await refreshAll(ctx).catch(() => {}); } });
      return {
        el: h("div", {}, form.el,
          h("div", { class: "fm-danger" }, removeAction(ctx, "Remove this scene", { op: "scene.remove", sid }, (res) => added(res, { said: `The scene ${sid} is removed.` })))),
        refresh: (d) => { const s = sceneOf(d, sid); if (s) form.refresh(sceneValues(s)); },
      };
    },
  });
}

/** Add a scene (scene.add); `onAdded(sid)` after the save. */
export function openSceneAdd(ctx, onAdded) {
  return formDialog(ctx, "Add a scene", {
    build: (data, again, close, added) => {
      const form = fieldForm({
        // the open film goes with the add (fixed) unless the director picks another one in the field
        project: ctx.project, op: "scene.add", fixed: ctx.film ? { film: ctx.film } : {}, fields: sceneFields(data, true), values: { sid: data.model.next.scene, film: ctx.film || "" }, saveLabel: "Add the scene", model: data.model,
        onSaved: async (res) => {
          const sid = res.change && typeof res.change.item === "string" ? res.change.item.replace(/^scene:/, "") : null;
          added(res, sid && onAdded ? { go: () => onAdded(sid) } : {});
          await refreshAll(ctx).catch(() => {});
        },
      });
      return { el: form.el };
    },
  });
}

// ----------------------------------------------------------------------------- shot
const shotValues = (s) => ({ ...s, ...(s.told || {}), range: s.range_s, beats: Array.isArray(s.beats) ? s.beats.join(",") : s.beats });

function shotFields(data, adding) {
  return [
    ...(adding ? [{ key: "id", label: "Shot id", kind: "text", required: true }] : []),
    // the ledger takes a new shot only with its range
    { key: "range", label: "Time range on the scene's clock", kind: "range", required: adding },
    { key: "beats", label: "Beats (numbers)", kind: "text", hint: "Like 3 or 3,4." },
    { key: "beat", label: "Beat", kind: "text" },
    { key: "size", label: "Size", kind: "text" },
    { key: "lens", label: "Lens (mm)", kind: "num" },
    { key: "height", label: "Height", kind: "text" },
    { key: "angle", label: "Angle", kind: "text" },
    { key: "move", label: "Move", kind: "text" },
    { key: "intent", label: "Intent", kind: "area", rows: 2 },
    { key: "location", label: "Place", kind: "select", options: () => [["", "(none)"], ...placeNames(data).map((n) => [n, n])] },
    { key: "cast", label: "Cast", kind: "checks", options: () => castNames(data), empty: "No cast yet." },
    { key: "action", label: "Action", kind: "area", rows: 3, hint: "What happens, and how it is played." },
    { key: "why", label: "Why this shot", kind: "area", rows: 2 },
    { key: "staging", label: "Where the camera stands", kind: "text" },
    { key: "cut_out", label: "Cut out", kind: "text" },
    { key: "keyframe", label: "Keyframe candidate", kind: "bool", boxText: "a keyframe candidate" },
  ];
}

const findShot = (data, scene, id) => {
  const sc = sceneOf(data, scene);
  return sc ? arr(sc.shots).find((s) => s.id === id) || null : null;
};

/** Edit a shot (shot.set) or remove it (shot.remove). */
export function openShotForm(ctx, scene, id, onRemoved) {
  return formDialog(ctx, `Shot ${id}`, {
    build: (data, again, close, added) => {
      const s = findShot(data, scene, id);
      if (!s) {
        // a shot only the plan names: the ledger has no entry to edit, so the form adds one under that id
        const adder = fieldForm({
          project: ctx.project, op: "shot.add", fixed: { scene, id }, fields: shotFields(data, true).filter((f) => f.key !== "id"), values: {}, saveLabel: "Add it to the ledger", model: data.model,
          onSaved: async (res) => { added(res); await refreshAll(ctx).catch(() => {}); },
        });
        return { el: h("div", {}, h("p", { class: "small muted" }, `Shot ${id} is in the plan but not in the ledger. Saving adds it to the ledger with these fields.`), adder.el) };
      }
      const form = fieldForm({ project: ctx.project, op: "shot.set", fixed: { scene, id }, fields: shotFields(data, false), values: shotValues(s), model: data.model, onSaved: async (res) => { added(res); await refreshAll(ctx).catch(() => {}); } });
      return {
        el: h("div", {}, form.el,
          h("div", { class: "fm-danger" }, removeAction(ctx, "Remove this shot", { op: "shot.remove", scene, id }, (res) => added(res, { said: `The shot ${id} is removed.`, after: onRemoved })))),
        refresh: (d) => { const x = findShot(d, scene, id); if (x) form.refresh(shotValues(x)); },
      };
    },
  });
}

/** Add a shot to a scene (shot.add); `beats`: the beat numbers it begins with. */
export function openShotAdd(ctx, scene, beats) {
  return formDialog(ctx, `Add a shot to ${scene}`, {
    build: (data, again, close, added) => {
      const form = fieldForm({
        project: ctx.project, op: "shot.add", fixed: { scene }, model: data.model,
        // beats it begins with are saved untouched too
        fields: shotFields(data, true).map((f) => (beats && f.key === "beats" ? { ...f, always: true } : f)), values: { id: data.model.next.shots[scene], beats }, saveLabel: "Add the shot",
        onSaved: async (res) => { added(res); await refreshAll(ctx).catch(() => {}); },
      });
      return { el: form.el };
    },
  });
}

// ----------------------------------------------------------------------------- cast and locations
const pictureHint = (name) => `${name ? "A picture from the inbox, or one in the library that names it; (none) clears it." : "A picture from the inbox, if there is one."} With none, it is listed under Wanted.`;
const castEntry = (data, name) => arr(data.model.cast).find((c) => c.name === name) || null;
const placeEntry = (data, name) => arr(data.model.locations).find((l) => l.name === name) || null;

function castFields(data, name) {
  return [
    ...(name ? [] : [{ key: "name", label: "Name", kind: "text", required: true }]),
    { key: "sheet", label: "Sheet", kind: "select", options: () => pictureOptions(data, "cast", name), hint: pictureHint(name) },
    { key: "voice", label: "Voice clip", kind: "select", options: () => inboxOptions(data, AUDIO_EXT), hint: "A sound from the inbox; (none) clears it." },
    { key: "height", label: "Height", kind: "text" },
    { key: "colour", label: "Colour", kind: "text" },
    { key: "lora", label: "LoRA", kind: "text" },
    VOICES.list.length
      ? { key: "voice_id", label: "Voice", kind: "select", options: voiceOptions, onPick: (id) => (id ? { voice_name: voiceName(id) } : {}), hint: "From the voices on the account. (none) clears it." }
      : { key: "voice_id", label: "Voice id", kind: "text", hint: "The voice service's id for this character's voice. Empty clears it." },
    { key: "voice_name", label: "Voice name", kind: "text", hint: "What the voice is called, for you." },
    { key: "about", label: "About", kind: "area", rows: 3 },
    ...sourceFields(data, "cast", name),
  ];
}

// ----------------------------------------------------------------------------- spoken lines
const NARRATOR = "narrator";

function lineFields(data, adding) {
  const speakers = () => [...arr(data.model && data.model.cast).map((c) => [c.name, c.name]), [NARRATOR, "narrator"]];
  return [
    { key: "who", label: "Speaker", kind: "select", options: speakers, required: adding, hint: "A cast member, or the narrator." },
    { key: "text", label: "Text", kind: "area", rows: 3, required: adding },
    VOICES.list.length
      ? { key: "voice_id", label: "Voice for this line only", kind: "select", options: voiceOptions, hint: "(none): the speaker's voice from the cast." }
      : { key: "voice_id", label: "Voice id for this line only", kind: "text", hint: "Empty: the speaker's voice from the cast." },
    { key: "at", label: "At (seconds on the scene's clock)", kind: "num", clearable: true },
    { key: "note", label: "Note", kind: "text", hint: "How it is said, for the voice." },
    ...(adding ? [{ key: "pos", label: "Place in the order", kind: "int", hint: "Empty: after the last line." }] : []),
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
  return formDialog(ctx, `Add a line to ${scene}`, {
    build: (data, again, close, added) => {
      const form = fieldForm({
        project: ctx.project, op: "line.add", fixed: { scene }, fields: lineFields(data, true), values: { who: "", text: "" }, saveLabel: "Add", model: data.model, extra: voicesBlock(again),
        onSaved: async (res) => { added(res, { after: onAdded }); await refreshAll(ctx).catch(() => {}); },
      });
      return { el: form.el };
    },
  });
}

/** Edit a spoken line (line.set); remove it (line.remove), with or without its placed sounds. */
export function openLineForm(ctx, scene, id, onChanged) {
  return formDialog(ctx, `${scene} line ${id}`, {
    build: (data, again, close, added) => {
      const v = lineEntry(data, scene, id);
      if (!v) return { el: h("p", { class: "red" }, `${scene} has no line ${id}.`) };
      const form = fieldForm({
        project: ctx.project, op: "line.set", fixed: { scene, id }, fields: lineFields(data, false), values: v, model: data.model, extra: voicesBlock(again),
        onSaved: async (res) => { added(res, { after: onChanged }); await refreshAll(ctx).catch(() => {}); },
      });
      const done = (res) => { added(res, { said: `The line ${id} is removed.`, after: onChanged }); };
      return {
        el: h("div", {}, form.el, h("div", { class: "fm-danger row wrap" },
          removeAction(ctx, "Remove the line and its sounds", { op: "line.remove", scene, id, with_audio: true }, done),
          removeAction(ctx, "Remove the line, keep its sounds", { op: "line.remove", scene, id, keep_audio: true }, done))),
        refresh: (d) => { const x = lineEntry(d, scene, id); if (x) form.refresh(x); },
      };
    },
  });
}

/** Edit a cast member (cast.set), or add one when `name` is null; remove (cast.remove). */
export function openCastForm(ctx, name) {
  return formDialog(ctx, name ? `Cast: ${name}` : "Add a cast member", {
    inbox: true,
    build: (data, again, close, added) => {
      if (!name) {
        const form = fieldForm({ project: ctx.project, op: "cast.set", fields: castFields(data, null), values: {}, saveLabel: "Add", model: data.model, extra: voicesBlock(again), onSaved: async (res) => { added(res); await refreshAll(ctx).catch(() => {}); } });
        return { el: form.el };
      }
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

function placeFields(data, name) {
  return [
    ...(name ? [] : [{ key: "name", label: "Name", kind: "text", required: true }]),
    { key: "about", label: "About", kind: "area", rows: 3, hint: "What the place looks like. Words are enough to add it." },
    { key: "plate", label: "Plate", kind: "select", options: () => pictureOptions(data, "locations", name), hint: pictureHint(name) },
    ...sourceFields(data, "locations", name),
  ];
}

/** Edit a location (location.set), or add one when `name` is null; remove (location.remove). */
export function openLocationForm(ctx, name) {
  return formDialog(ctx, name ? `Place: ${name}` : "Add a place", {
    inbox: true,
    build: (data, again, close, added) => {
      if (!name) {
        const form = fieldForm({ project: ctx.project, op: "location.set", fields: placeFields(data, null), values: {}, saveLabel: "Add", model: data.model, onSaved: async (res) => { added(res); await refreshAll(ctx).catch(() => {}); } });
        return { el: form.el };
      }
      const l = placeEntry(data, name);
      if (!l) return { el: h("p", { class: "red" }, `${name} is not a place of this world.`) };
      const form = fieldForm({ project: ctx.project, op: "location.set", fixed: { name }, fields: placeFields(data, name), values: l, model: data.model, onSaved: async (res) => { added(res); await refreshAll(ctx).catch(() => {}); } });
      return {
        el: h("div", {}, form.el, h("div", { class: "fm-danger" }, removeAction(ctx, "Remove this place", { op: "location.remove", name }, (res) => added(res, { said: `The place ${name} is removed.` })))),
        refresh: (d) => { const x = placeEntry(d, name); if (x) form.refresh(x); },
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
    { key: "tags", label: "Tags", kind: "list", hint: "Lowercase words, comma separated (character, location, look, prop, voice...)." },
    { key: "about", label: "About: what it shows, in words", kind: "area", rows: 3 },
    { key: "cast", label: "Cast", kind: "checks", options: () => castNames(data), empty: "No cast yet." },
    { key: "locations", label: "Places", kind: "checks", options: () => placeNames(data), empty: "No places yet." },
    { key: "scenes", label: "Scenes", kind: "checks", options: () => arr(data.model.scenes).map((s) => [s.sid, s.name ? `${s.sid} ${s.name}` : s.sid]), empty: "No scenes yet." },
    { key: "route", label: "Route: how it is or will be made", kind: "select", options: () => routeOptions(data) },
    { key: "prompt", label: "Prompt: the words to make it with, or that made it", kind: "area", rows: 4 },
    ...(made ? [
      { key: "surface", label: "Made on", kind: "text", hint: "Where a hand-made picture was made, like Gemini app." },
      { key: "uses", label: "Generations it took", kind: "int", clearable: true, hint: "Empty clears it." },
    ] : []),
    ...sourceFields(data, null, id),
  ];
}

/** Edit a library entry (ref.set) or remove it (ref.remove: the entry goes, the file stays). */
export function openLibraryForm(ctx, id) {
  return formDialog(ctx, titleOf(`library:${id}`), {
    build: (data, again, close, added) => {
      const e = libEntry(data, id);
      if (!e) return { el: h("p", { class: "red" }, `${id} is not in the library.`) };
      const form = fieldForm({ project: ctx.project, op: "ref.set", fixed: { id }, fields: libFields(data, { id }), values: e, model: data.model, onSaved: async (res) => { added(res); await refreshAll(ctx).catch(() => {}); } });
      return {
        el: h("div", {},
          h("div", { class: "row wrap fm-libhead" },
            e.wanted ? h("div", { class: "thumb placeholder" }, `wanted ${e.kind}`) : mediaThumb({ exists: !!e.url || e.kind === "text", url: e.url, kind: e.kind, name: e.path }),
            h("div", {}, h("div", { class: "mono small" }, e.wanted ? "no file yet" : e.path), h("div", { class: "small muted" }, [e.kind, arr(e.used_by).length ? `used by ${arr(e.used_by).map((x) => titleOf(`job:${x}`)).join(", ")}` : "in no run yet"].join(" · ")))),
          form.el,
          h("div", { class: "fm-danger" }, removeAction(ctx, "Remove from the library", { op: "ref.remove", id }, (res) => added(res, { said: "It is taken out of the library. Its file stays." })))),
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
  return formDialog(ctx, `The prompt of ${e.id}, ${e.about || "a picture"}`, {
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
          : "The Krea guide was not found in the ComfyUI folder, or its list changed. The check still runs.";
        guide.className = `small ${g.there ? "muted" : "amber"}`;
        for (const x of arr(g.fields)) if (hints.has(x.key)) hints.get(x.key).textContent = x.words;
      }, (err) => { guide.textContent = errorText(err); guide.className = "hint red"; });
      return {
        el: h("div", {},
          h("p", { class: "small muted" }, e.write.kept ? "The fields as they were saved." : e.prompt ? "The prompt was written as one text. It is split here; nothing is changed until you save." : "Filled from what is written about the picture, its cast and its places. Nothing is saved yet."),
          triggers.length ? h("p", { class: "small muted" }, `The look puts its own words in front when the picture is made: ${triggers.join(", ")}.`) : null,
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
        { key: "kind", label: "Kind", kind: "select", required: true, options: () => vocab(data, "ref_kinds") },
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
  return formDialog(ctx, `The look of ${e.id}, a different subject`, {
    review: false, // a new entry, which nothing uses yet
    build: (data, again, close, added) => {
      const fields = libFields(data, { made: false }).filter((f) => f.key !== "route");
      const first = (f) => (f.key === "about" ? { ...f, required: true, label: "What the new picture shows" } : f);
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
  const owners = () => [["", "(none)"], ...castNames(data).map((n) => [n, `${n} (cast)`]), ...placeNames(data).map((n) => [n, `${n} (place)`])];
  return [
    { key: "kind", label: "Kind", kind: "select", required: adding, options: () => vocab(data, "lock_kinds").map((k) => [k, LOCK_WORDS[k] || k]) },
    { key: "owner", label: "Owner", kind: "select", options: owners, hint: LOCK_OWNER_HINT, says: ["owner"] },
    { key: "title", label: "Title", kind: "text" },
    { key: "text", label: "The exact words", kind: "area", rows: 4, required: adding, hint: "Every prompt these words apply to should carry these words as written." },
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

/** Add a lock (lock.add) when `id` is null; else edit its words (lock.set: the old words go to its history) or remove it. */
export function openLockForm(ctx, id, preset = {}) {
  return formDialog(ctx, id ? `Lock ${id}` : "Add a lock", {
    build: (data, again, close, added) => {
      if (!id) {
        const form = fieldForm({
          project: ctx.project, op: "lock.add", fields: lockFields(data, true), saveLabel: "Add the lock", model: data.model,
          values: { kind: preset.kind || "", owner: preset.owner || "" },
          onSaved: async (res) => { added(res); await refreshAll(ctx).catch(() => {}); },
        });
        return { el: form.el };
      }
      const k = lockEntry(data, id);
      if (!k) return { el: h("p", { class: "red" }, `There is no lock ${id}.`) };
      const form = fieldForm({ project: ctx.project, op: "lock.set", fixed: { id }, fields: lockFields(data, false), values: lockValues(k), model: data.model, onSaved: async (res) => { added(res); await refreshAll(ctx).catch(() => {}); } });
      const hist = h("div", {}, lockHistory(k));
      return {
        el: h("div", {},
          k.state === "locked" ? h("p", { class: "small amber" }, `${id} is locked: its words cannot change and it cannot be removed until it is unlocked.`) : null,
          form.el, hist,
          h("div", { class: "fm-danger" }, removeAction(ctx, "Remove this lock", { op: "lock.remove", id }, (res) => added(res, { said: `The lock ${id} is removed.` })))),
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
    continuity: x.continuity, context_from: x.context_from || "", frames_per_segment: x.frames_per_segment,
    video: (jb.inputs && jb.inputs.video) || "", images: jb.inputs ? jb.inputs.images : null, audio: jb.inputs ? jb.inputs.audio : null,
  };
}

function gradeBlock(ctx, data, sc, jb, again) {
  const host = h("div", { class: "fm-block" });
  const facts = h("div", {});
  // the result line lives outside the repaint, so a save's lines stay after the re-read
  const result = h("div", { class: "fm-out" });
  const go = async (body) => {
    const res = await runOp(ctx.project, body, { host: result, model: data.model });
    if (res) await again();
  };
  add(host, h("h3", { class: "fm-title" }, "Meant as"), facts, result);
  const paint = (job) => {
    clear(facts);
    const grades = vocab(data, "grades");
    add(facts,
      h("div", { class: "row wrap" },
        gradePill(job.grade),
        grades.includes("draft") && job.grade !== "draft" ? button("Make it a draft", { small: true, onClick: () => go({ op: "job.grade", scene: sc.sid, id: jb.id, grade: "draft" }) }) : null,
        grades.includes("final") && job.grade !== "final" ? button("Make final", { small: true, onClick: () => go({ op: "job.grade", scene: sc.sid, id: jb.id, grade: "final" }) }) : null));
  };
  paint(jb);
  return { el: host, refresh: (job) => paint(job) };
}

function refsBlock(ctx, data, sc, jb, again) {
  const host = h("div", { class: "fm-block" });
  // the add row is built once so what is being chosen survives a re-read
  const pick = h("select", { class: "select", attrs: { "aria-label": "Library entry" } });
  const role = h("select", { class: "select", attrs: { "aria-label": "Role" } });
  const at = h("input", { class: "input narrow", type: "number", step: "any", attrs: { "aria-label": "At, seconds (an anchor)" } });
  const pos = h("input", { class: "input narrow", type: "number", min: "1", step: "1", attrs: { "aria-label": "Position (empty: last)" } });
  const addOut = h("div", { class: "fm-out" });
  let model = data.model;
  let job = jb;
  const fillPick = () => {
    const keep = pick.value;
    clear(pick).appendChild(h("option", { value: "" }, "Choose an entry..."));
    for (const e of arr(model.library)) pick.appendChild(h("option", { value: e.id }, `${e.id} · ${e.kind} · ${e.path}`));
    pick.value = arr(model.library).some((e) => e.id === keep) ? keep : "";
    const keepRole = role.value;
    const roles = (model.vocab.target_roles && model.vocab.target_roles[job.target]) || model.vocab.roles || [];
    clear(role).appendChild(h("option", { value: "" }, "Role..."));
    for (const r of roles) role.appendChild(h("option", { value: r }, r));
    role.value = roles.includes(keepRole) ? keepRole : "";
  };
  const addRef = async () => {
    clear(addOut);
    if (!pick.value || !role.value) return add(addOut, h("div", { class: "hint red" }, "Choose an entry and a role."));
    const body = { op: "job.ref.add", scene: sc.sid, id: jb.id, ref: pick.value, role: role.value };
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
    if (!refs.length) return add(list, h("p", { class: "small faint" }, "This run sends no pictures or sounds yet."));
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
          button("Up", { small: true, kind: "small ghost", disabled: i === 0, title: "Send it one place earlier", onClick: () => setRef(r, { pos: i }) }),
          button("Down", { small: true, kind: "small ghost", disabled: i === refs.length - 1, title: "Send it one place later", onClick: () => setRef(r, { pos: i + 2 }) }),
          button("Remove", {
            small: true, kind: "small ghost", title: `Stop sending ${r.ref} as ${r.role}`,
            onClick: async () => {
              const res = await runOp(ctx.project, { op: "job.ref.remove", scene: sc.sid, id: jb.id, ref: r.ref, role: r.role }, { host: listOut, model });
              if (res) await again();
            },
          })));
    })));
  };
  const clearAll = opAction({
    project: ctx.project, label: "Remove all", kind: "small ghost", body: { op: "job.ref.clear", scene: sc.sid, id: jb.id },
    onDone: async (res) => {
      toastUndo(ctx, `${titleOf(`job:${jb.id}`)} sends no pictures or sounds any more. They stay in Assets.`, { n: res.change && res.change.n, after: again });
      await again();
    },
  });
  fillPick();
  paint();
  add(host,
    h("h3", { class: "fm-title" }, "Pictures and sounds it sends, in order"),
    h("p", { class: "small faint" }, "Up and Down change the order they are sent in; the menu says what each one is for."),
    list,
    listOut,
    h("div", { class: "row wrap fm-addref" }, pick, role, at, pos, button("Add", { kind: "small primary", onClick: () => addRef() })),
    addOut,
    clearAll.el);
  return { el: host, refresh: (d, j) => { model = d.model; job = j; fillPick(); paint(); } };
}

function segmentsBlock(ctx, data, sc, jb, again) {
  const host = h("div", { class: "fm-block" });
  let model = data.model;
  let job = jb;
  const panelSel = () => {
    const s = h("select", { class: "select", attrs: { "aria-label": "Panel" } }, h("option", { value: "" }, "Panel..."),
      arr(model.library).filter((e) => e.kind === "image").map((e) => h("option", { value: e.id }, `${e.id} · ${e.path}`)));
    return s;
  };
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
    add(list, h("ol", { class: "fm-reflist" }, segs.map((s, i) => {
      const k = i + 1;
      const panel = panelSel();
      panel.value = s.panel || "";
      const seed = h("input", { class: "input narrow", type: "number", min: "0", step: "1", value: s.seed === null || s.seed === undefined ? "" : String(s.seed), attrs: { "aria-label": `Seed of segment ${k}` } });
      const out = segOut;
      return h("li", {},
        h("div", { class: "row wrap" }, h("span", { class: "small muted" }, `segment ${k}`), panel, seed,
          button("Save", {
            small: true,
            onClick: async () => {
              const body = { op: "job.segment.set", scene: sc.sid, id: jb.id, k };
              if (panel.value && panel.value !== s.panel) body.panel = panel.value;
              const n = intOrNull(seed.value);
              if (Number.isNaN(n)) return add(clear(out), h("div", { class: "hint red" }, "The seed is a whole number."));
              if (n !== null && n !== s.seed) body.seed = n;
              if (!body.panel && body.seed === undefined) return add(clear(out), h("div", { class: "small muted" }, "Nothing changed."));
              if (await runOp(ctx.project, body, { host: out, model })) await again();
            },
          }),
          button("Remove", { small: true, kind: "small ghost", onClick: async () => { if (await runOp(ctx.project, { op: "job.segment.remove", scene: sc.sid, id: jb.id, k }, { host: out, model })) await again(); } })));
    })));
  };
  paint();
  add(host,
    h("h3", { class: "fm-title" }, "Segments of the chain"),
    list,
    segOut,
    h("div", { class: "row wrap" }, addPanel, addSeed,
      button("Add a segment", {
        small: true, kind: "small primary",
        onClick: async () => {
          clear(addOut);
          if (!addPanel.value) return add(addOut, h("div", { class: "hint red" }, "Choose a panel."));
          const body = { op: "job.segment.add", scene: sc.sid, id: jb.id, panel: addPanel.value };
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
    opAction({ project: ctx.project, label: "Clear the chain", kind: "small ghost", body: { op: "job.segment.clear", scene: sc.sid, id: jb.id }, onDone: async (res) => { toastUndo(ctx, `The chain of ${titleOf(`job:${jb.id}`)} is cleared.`, { n: res.change && res.change.n, after: again }); await again(); } }).el);
  return { el: host, refresh: (d, j) => { model = d.model; job = j; paint(); } };
}

/** Edit a job: basics (job.set), grade (job.grade), references (job.ref.*), H3 (job.set), segments (job.segment.*). */
export function openJobForm(ctx, jid) {
  return formDialog(ctx, `Every setting of ${titleOf(`job:${jid}`)}`, {
    build: (data, again) => {
      const found = findJob(data, jid);
      if (!found) return { el: h("p", { class: "red" }, "This run is not in the world any more.") };
      const { sc, jb } = found;
      const fixed = { scene: sc.sid, id: jid };
      const shotOpts = () => { const s = findJob(cur, jid); return arr(s && s.sc.shots).map((x) => [x.id, shortTitle(`shot:${x.id}`)]); };
      let cur = data;
      const basics = fieldForm({
        project: ctx.project, op: "job.set", fixed, title: "The run", model: data.model, onSaved: again, values: jobBasics(jb),
        fields: [
          { key: "target", label: "Model", kind: "select", options: () => vocab(cur, "targets").map((t) => [t, (cur.model.vocab.target_labels || {})[t] || t]) },
          { key: "duration", label: "Length (seconds)", kind: "num" },
          { key: "shots", label: "Shots", kind: "checks", options: shotOpts, empty: "The scene has no shots." },
          // the desk picks the route from the target; only a job.json written by hand can hold another
          ...(jb.by_hand ? [{ key: "route", label: "Provider route", kind: "text" }] : []),
        ],
      });
      const h3form = fieldForm({
        project: ctx.project, op: "job.set", fixed, title: "H3", model: data.model, onSaved: again, values: h3Values(jb),
        fields: [
          { key: "video", label: "Guide video (a file of this world)", kind: "text", placeholder: "jobs/j1/clip.mp4", hint: "Empty clears it." },
          { key: "images", label: "Pictures sent besides the ones above", kind: "int" },
          { key: "audio", label: "Sounds sent besides the ones above", kind: "int" },
          { key: "h3_mode", label: "Mode", kind: "select", options: () => [["", "from its pictures"], ...vocab(cur, "h3_modes")] },
          { key: "continuity", label: "Continuity", kind: "select", options: () => vocab(cur, "continuity") },
          { key: "context_from", label: "Goes on from (run/take, or none)", kind: "text", placeholder: "none" },
          { key: "frames_per_segment", label: "Frames per segment (a chain)", kind: "int" },
        ],
      });
      const grade = gradeBlock(ctx, data, sc, jb, again);
      const refs = refsBlock(ctx, data, sc, jb, again);
      const segs = segmentsBlock(ctx, data, sc, jb, again);
      const h3host = h("div", {}, h3form.el, segs.el);
      const showH3 = (job) => { h3host.hidden = job.target !== "h3"; segs.el.hidden = (job.h3 ? job.h3.continuity : sc.motion && sc.motion.mode) !== "chain"; };
      showH3(jb);
      return {
        el: h("div", { class: "fm-job" },
          h("p", { class: "small muted" }, `${titleOf(`scene:${sc.sid}`)}, ${arr(jb.takes).length} ${arr(jb.takes).length === 1 ? "take" : "takes"}`),
          basics.el, grade.el, refs.el, h3host),
        refresh: (d) => {
          cur = d;
          const f = findJob(d, jid);
          if (!f) return;
          basics.refresh(jobBasics(f.jb));
          h3form.refresh(h3Values(f.jb));
          grade.refresh(f.jb);
          refs.refresh(d, f.jb);
          segs.refresh(d, f.jb);
          showH3(f.jb);
        },
      };
    },
  });
}

/** The sheets, then the plates, of the cast and places of `shots`: [{what, name, file}], what a new job sends at first. */
function picturesOf(data, sc, shots) {
  const of = arr(sc && sc.shots).filter((x) => shots.includes(x.id));
  const row = (what, name, file) => (file && file.exists ? [{ what, name, file }] : []);
  return [
    ...[...new Set(of.flatMap((x) => arr(x.shows.cast)))].flatMap((n) => row("cast", n, (castEntry(data, n) || {}).sheet_file)),
    ...[...new Set(of.map((x) => x.shows.location).filter(Boolean))].flatMap((n) => row("location", n, (placeEntry(data, n) || {}).plate_file)),
  ];
}

/**
 * Add a job to a scene (job.add); `onAdded(jid)` after the save. The shots no job makes yet are ticked, and with each shot the
 * pictures of its cast and places: what is ticked is what the job sends, no more than its model takes.
 */
/** only: the shots it begins with; without it, every shot of the scene no job makes yet, or every shot if all have one. */
export function openJobAdd(ctx, scene, onAdded, only) {
  return formDialog(ctx, "Add a run", {
    build: (data, again, close, added) => {
      const at = { scene: scene || (arr(data.model.scenes)[0] || {}).sid || "", target: "", shots: [], out: new Set() };
      const sc = () => sceneOf(data, at.scene);
      const free = () => { const made = arr(sc() && sc().jobs).flatMap((j) => arr(j.shots)); const all = arr(sc() && sc().shots).map((x) => x.id), left = all.filter((x) => !made.includes(x)); return left.length ? left : all; };
      // the model of the last run of this scene, or of the film; a film with no run yet begins with the free one
      at.target = [...arr(data.model.scenes).flatMap((s) => arr(s.jobs)), ...arr(sc() && sc().jobs)].map((j) => j.target).filter((t) => t && t !== "own").pop() || "h3";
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
      const paintPictures = () => {
        const all = picturesOf(data, sc(), at.shots);
        const go = sent().map(key);
        const over = all.filter((p) => !at.out.has(key(p)) && !go.includes(key(p)));
        add(clear(pictureBox),
          all.length ? h("div", { class: "row wrap" }, all.map((p) => h("label", { class: "fm-checkitem small" },
            tick(go.includes(key(p)), (on) => { at.out[on ? "delete" : "add"](key(p)); paintPictures(); }, over.includes(p)), " ", mediaThumb(p.file), " ", p.name)))
            : h("span", { class: "small faint" }, at.shots.length ? "The cast and places of these shots have no picture yet." : "Tick a shot: the pictures of its cast and places come with it."),
          over.length ? h("div", { class: "small amber" }, limit() ? `The model takes ${limit()} ${limit() === 1 ? "picture" : "pictures"}, so these are not sent: ${over.map((p) => p.name).join(", ")}.` : `A chained take sends its own pictures only, so these are not sent: ${over.map((p) => p.name).join(", ")}.`) : null);
      };
      const start = () => { const left = free(); at.shots = only && at.scene === scene && !only.some((id) => left.includes(id)) ? only : left; // every shot without a run yet, unless it was asked for ones that have one
        at.out = new Set(); paintShots(); paintPictures(); };
      start();
      const own = (el, send) => ({ kind: "own", always: true, control: () => ({ el, get: () => null, set: () => {}, focus: () => {} }), send: () => ({ value: send() }) });
      const fill = h("input", { type: "checkbox", checked: true });
      const fillRow = h("label", { class: "fm-checkitem small" }, fill, " Have Claude write its prompt and choose its settings. Nothing is started.");
      const fields = [
        { key: "scene", label: "Scene", kind: "select", required: true, options: () => arr(data.model.scenes).map((s) => [s.sid, titleOf(`scene:${s.sid}`)]), onPick: (v) => { at.scene = v; start(); form.refresh(values()); } },
        { key: "name", label: "Name", kind: "text", hint: "Empty: it is called after its shots." },
        { key: "duration", label: "Length (seconds)", kind: "num", always: true },
        { key: "target", label: "Model", kind: "select", always: true, options: () => vocab(data, "targets").map((t) => [t, (data.model.vocab.target_labels || {})[t] || t]), onPick: (v) => { at.target = v; paintPictures(); for (const x of [fillRow, pictureBox]) x.closest(".fm-row").hidden = v === "own"; } },
        { key: "grade", label: "Meant as", kind: "select", options: () => [["", "Not said"], ...vocab(data, "grades").map((g) => [g, g === "draft" ? "A draft, to try things" : g === "final" ? "The final one" : g])] },
        { key: "shots", label: "Shots", ...own(shotBox, () => at.shots) },
        { key: "pictures", label: "Pictures it sends", ...own(pictureBox, () => sent().map((p) => ({ [p.what]: p.name }))) },
        { key: "fill", label: "Prompt and settings", ...own(fillRow, () => undefined) }, // the page's own: never sent
      ];
      form = fieldForm({
        project: ctx.project, op: "job.add", fixed: { id: data.model.next.job }, fields, values: values(), saveLabel: "Add the run", review: false, model: data.model,
        onSaved: async (res) => {
          const jid = res.change && typeof res.change.item === "string" ? res.change.item.replace(/^job:/, "") : null;
          added(res, jid && onAdded ? { go: () => onAdded(jid) } : {});
          await refreshAll(ctx).catch(() => {});
          if (jid && fill.checked && at.target !== "own") {
            ctx.discuss("project", "The world's conversation", { mode: "do", send: true, text: fillMessage(jid, at.target) });
          }
        },
      });
      return form;
    },
  });
}

// ----------------------------------------------------------------------------- sound on a scene's timeline
const soundEntry = (data, scene, id) => {
  const sc = arr(data.model && data.model.scenes).find((x) => x.sid === scene);
  return sc ? arr(sc.audio).find((a) => a.id === id) || null : null;
};

/** Edit a placed sound (the audio set route: label, start, head trim, gain, mute) or take it off the timeline. */
export function openSoundForm(ctx, scene, id) {
  return formDialog(ctx, `${scene} sound ${id}`, {
    build: (data, again, close, added) => {
      const a = soundEntry(data, scene, id);
      if (!a) return { el: h("p", { class: "red" }, `${scene} has no sound ${id}.`) };
      const label = h("input", { class: "input", type: "text", value: a.label || "", id: `snd-label-${id}` });
      const at = h("input", { class: "input narrow", type: "number", step: "any", value: String(a.at_s ?? 0), id: `snd-at-${id}` });
      const inn = h("input", { class: "input narrow", type: "number", step: "any", min: "0", value: String(a.in_s ?? 0), id: `snd-in-${id}` });
      const gain = h("input", { class: "input narrow", type: "number", step: "0.5", value: String(a.gain_db ?? 0), id: `snd-gain-${id}` });
      const mute = h("input", { type: "checkbox", checked: !!a.mute, id: `snd-mute-${id}` });
      const out = h("div", { class: "fm-out", attrs: { role: "status" } });
      let cur = a;
      let busy = false;
      const save = async () => {
        if (busy) return;
        clear(out);
        const body = { scene, id };
        const said = [];
        const numOf = (el, what) => { const n = Number(el.value); if (el.value.trim() === "" || !Number.isFinite(n)) throw new Error(`${what} is a number.`); return n; };
        try {
          if (label.value.trim() !== (cur.label || "")) { body.label = label.value.trim(); said.push(`label: ${body.label}`); }
          const atN = numOf(at, "The start"); if (atN !== (cur.at_s ?? 0)) { body.at = atN; said.push(`starts at ${atN} s`); }
          const inN = numOf(inn, "The head trim"); if (inN !== (cur.in_s ?? 0)) { body.in = inN; said.push(`skips ${inN} s at its head`); }
          const gN = numOf(gain, "The gain"); if (gN !== (cur.gain_db ?? 0)) { body.gain = gN; said.push(`gain ${gN} dB`); }
          if (mute.checked !== !!cur.mute) { body.mute = mute.checked; said.push(mute.checked ? "muted" : "not muted"); }
        } catch (e) {
          return add(out, h("div", { class: "hint red", attrs: { role: "alert" } }, e.message));
        }
        if (!said.length) return add(out, h("div", { class: "small muted" }, "Nothing changed."));
        busy = true;
        try {
          await api.audioSet(ctx.project, body);
          added({}, { said: `The sound ${id} is saved: ${said.join(", ")}.` });
          await refreshAll(ctx).catch(() => {});
        } catch (e) {
          add(out, refusalView(e));
        }
        busy = false;
      };
      for (const el of [label, at, inn, gain]) el.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); save(); } });
      const removeOut = h("div", { class: "fm-out" });
      const remove = button("Take it off the timeline", {
        kind: "small danger",
        onClick: async () => {
          clear(removeOut);
          try {
            const res = await api.audioRemove(ctx.project, { scene, id });
            added({ removed: true, change: { n: res.n } }, { said: `${id} is off ${scene}'s timeline. The file stays.` });
            await refreshAll(ctx).catch(() => {});
          } catch (e) {
            add(removeOut, refusalView(e));
          }
        },
      });
      return {
        el: h("div", { class: "fm" },
          h("p", { class: "small muted" }, `${a.kind} · ${a.file ? a.file.path : "no file"}${a.made_from ? ` · made from line ${a.made_from.line}${a.made_from.current ? "" : ", out of date"}` : ""}`),
          h("div", { class: "fm-fields" },
            h("div", { class: "field" }, h("label", { htmlFor: label.id }, "Label"), label),
            h("div", { class: "field" }, h("label", { htmlFor: at.id }, "Starts at (seconds on the scene's clock)"), at),
            h("div", { class: "field" }, h("label", { htmlFor: inn.id }, "Skips at its head (seconds)"), inn),
            h("div", { class: "field" }, h("label", { htmlFor: gain.id }, "Gain (dB)"), gain),
            h("label", { class: "row fm-check", htmlFor: mute.id }, mute, h("span", { class: "small" }, "muted"))),
          h("div", { class: "row wrap fm-foot" }, button("Save", { kind: "primary small", onClick: () => save() })),
          out,
          h("div", { class: "fm-danger" }, remove, removeOut)),
        refresh: (d) => { const x = soundEntry(d, scene, id); if (x) cur = x; },
      };
    },
  });
}

// ----------------------------------------------------------------------------- flags
/** File a flag on an item (flag.add, by the director). `item` is its thread key ("project", "job:j1", ...). */
export function openFlagAdd(ctx, item) {
  return formDialog(ctx, `Add a flag on ${item}`, {
    build: (data, again, close, added) => {
      const form = fieldForm({
        project: ctx.project, op: "flag.add", fixed: { item }, saveLabel: "Add the flag", review: false, model: data.model,
        fields: [
          { key: "text", label: "What is wrong or worth a look", kind: "area", rows: 3, required: true },
          { key: "cause", label: "Cause", kind: "text", hint: "What it comes from, when you know." },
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

/** The project's own fields (project.set): title, format and route. The bar length follows from the tempo and metre. */
export function openProjectFacts(ctx) {
  return formDialog(ctx, "Project facts", {
    build: (data, again, close, added) => {
      const d = ctx.data || {};
      const form = fieldForm({
        project: ctx.project, op: "project.set", saveLabel: "Save", model: data.model, values: projectValues(d),
        onSaved: async (res) => { added(res, { said: "The project's facts are saved." }); await refreshAll(ctx).catch(() => {}); },
        fields: [
          { key: "title", label: "Title", kind: "text", says: ["title"] },
          { key: "aspect", label: "Aspect (width:height)", kind: "text", placeholder: "16:9", says: ["aspect"] },
          { key: "fps", label: "Frames per second", kind: "int", says: ["frame rate"] },
          { key: "length", label: "Target length (seconds)", kind: "num", clearable: true, hint: "Empty clears it.", says: ["target length"] },
          { key: "bpm", label: "Tempo (bpm)", kind: "num", clearable: true, hint: "Empty clears it; the bar length follows.", says: ["tempo", "bpm"] },
          { key: "meter", label: "Metre", kind: "text", placeholder: "3/4", says: ["metre", "meter"] },
          { key: "video", label: "Video route", kind: "text", says: ["video route"] },
          { key: "platform", label: "Platform", kind: "text", says: ["platform route"] },
          { key: "stills", label: "Pictures are made with", kind: "select", hint: "What a new picture starts on. Each picture can be made with another.", options: () => [["", "(none)"], ...makersOf(data.model).map((m) => [m.route, m.label])], says: ["stills route"] },
          { key: "previs", label: "Pre-vis route", kind: "text", says: ["previs route"] },
          { key: "bin_days", label: "Keep removed things for (days)", kind: "int", hint: "What was removed or edited over can be put back for this long, then it goes for good; 0 keeps it for good. A new time counts from today for what is already kept, so nothing goes at once. Archives are never emptied.", says: ["removed things"] },
          { key: "campaign_file", label: "Campaign file", kind: "text", hint: "The whole path of your own campaign file, a .md or .txt outside this platform. It is read when a change is drafted from session notes and written only when you press Write. Empty clears it.", says: ["campaign file"] },
        ],
      });
      return {
        el: h("div", {}, form.el, h("p", { class: "small muted" }, "A spend cap is not a field of the project: it is set per run, on Runs.")),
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
        api.text(textUrl).then((r) => { if (!area.value) area.value = area.defaultValue = (r && r.text) || ""; area.placeholder = ""; }, (e) => { area.placeholder = ""; add(out, h("div", { class: "small amber" }, `The current text could not be read: ${errorText(e)}`)); });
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
      const save = button("Save as a new version", { kind: "primary small", onClick: () => store(false) });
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
