// barsheet: Assets (#/p/<world>/f/<film>/assets[/<item>]). What the shots are made from: a list at the left (the cast, the
// places, the voices, the style), and the chosen thing beside it: its picture, what it is made from and used in, its words.
// Making a new picture and using one's own file stand side by side in the bar. "Also" in the list leads to every picture,
// what each shot has, the words kept the same, the guides and the files dropped in; each address names one of them.

import { api } from "../api.js";
import { h, add, clear, fmt, button, emptyState, errorText, toast, modal, mediaThumb, moreMenu, openFile, fileGrid, fileWord, spinner, field, attempt } from "../ui.js";
import { versionSelect } from "../picker.js";
import { act, sign, face, byAi } from "../icons.js";
import { activityItem, toastUndo } from "../activity.js";
import { openSubjectAdd, openVoiceForm, openLibraryAdd, openLockForm, openWantedAdd, openKreaPrompt, lockKinds, lockOwners, lockHistory, makerOf, LOCK_WORDS } from "../forms.js";
import { runOp } from "../form.js";
import { reportsBlock } from "../panels.js";
import { reviewItem } from "../runs.js";
import { clipItem } from "../clipidea.js";
import { describeItem, openDescribe } from "../describe.js";
import { madeBlock, lookToSave, recipeRow, recipeFacts, recipeSays, promptCheck, byHand, looksSection, openAddRecipe } from "./pictures.js";
import { recipeForm, useBlock } from "../looks.js";
import { askDraft } from "../routines.js";
import { stylesSection, openAddStyle, styleRow, styleForm, styleMeant, onlyStyle, pictureRefs, ROUTINE as STYLE_WORDS } from "../styles.js";
import { stepHref, stayer } from "../nav.js";
import { allFacts, makeAll, makeWanted, makerRows, sendingFacts, prepareByHand, copyWords, newLooks, ownWords, madeFor, choices, openNewLook, openAddPicture } from "../making.js";
import { linesPart } from "./lines.js";
import { recordingView, recordingsOf, choosePiece } from "./recordings.js";
import { queueButton } from "./queue.js";
import { setBar, note, undoButton, afterSave, carryNote } from "../bar.js";
import { removeItem, copyItem, lockItems, staysWhy, recordOf, recordRows, setRecordBar, nameRow, holdPresses } from "../things.js";
import { redraw, props, whoKey, plainHead, links, chip, refList, columns } from "../thing.js";
import { ref, isIn, stateWords, stateSays, flag, mark, lineHeard, fieldOf } from "../kinds.js";
import { KINDS, LINKS } from "../schema.js";
import { ofShot, isRough } from "../newshot.js";
import { inLook, isFirst, lookKey, looksBlock, openLookAdd } from "../guises.js";
import { OF, SUBJECTS } from "../subjects.js";
import { titleOf, nameOf, known, setNames, say, told, placed } from "../names.js";
import { ai } from "../models.js";

const ACCEPT = ".png,.jpg,.jpeg,.webp,.gif,.mp4,.webm,.mov,.m4v,.wav,.mp3,.flac,.ogg,.m4a,.glb";
const ACCEPT_BY_KIND = { image: ".png,.jpg,.jpeg,.webp", video: ".mp4,.webm,.mov,.m4v", audio: ".wav,.mp3,.flac,.ogg,.m4a", model: ".glb" };
const NO_TEXT = "A text cannot be uploaded here: put its file in the world's folder and have the AI fill this with it.";
const SHOW_FIRST = 60;
const LOCK_ORDER = ["lens", "light", "voice", "behaviour", "other"];
const ROLES = [
  { id: "sheet", label: "Character's picture", who: "Character", fileKind: "image", pool: () => live.data.refs.cast, has: (c) => !!c.sheet, send: (project, name, path) => api.castAdd(project, { name, sheet: path }) },
  { id: "voice", label: "Character's voice", who: "Character", fileKind: "audio", pool: () => live.data.refs.cast, has: (c) => !!c.voice, send: (project, name, path) => api.castAdd(project, { name, voice: path }) },
  { id: "plate", label: "Place's picture", who: "Place", fileKind: "image", pool: () => live.data.refs.locations, has: (l) => !!l.plate, send: (project, name, path) => api.locationAdd(project, { name, plate: path }) },
  { id: "picture", label: "Prop's picture", who: "Prop", fileKind: "image", pool: () => live.data.assets.props, has: (p) => !!p.picture, send: (project, name, path) => api.set(project, { op: "prop.set", name, picture: path }) },
];
const arr = (x) => (Array.isArray(x) ? x : []);

let live = null;
// live: {el, main, project, film, ctx, now (what is chosen), data: {assets, refs, model}, sig, chosen: Map, cache: Map, resolved: Map, showAll: Set,
//        uploading, modals, deferred, deferForce, refreshing, again, againForce, report: [], reportHost, seq, marked,
//        waiting: [(why) => ...], the presses of the page that are off while the form of what is open is changed (holdPresses)}

const blocked = (L) => L.uploading || L.modals > 0;

// ----------------------------------------------------------------------------- data
/** The files of a version folder, cached per path until the next refresh. Resolves a list or {error}. */
function loadFiles(path) {
  const L = live;
  if (!L.cache.has(path)) {
    const p = api.files(L.project, path)
      .then((d) => d.files || [], (e) => ({ error: errorText(e) }))
      .then((v) => {
        if (L.cache.get(path) === p) L.resolved.set(path, v);
        return v;
      });
    L.cache.set(path, p);
  }
  return L.cache.get(path);
}

function chosenFor(L, sceneId, block) {
  const versions = (block && block.versions) || [];
  const picked = L.chosen.get(sceneId);
  if (picked && versions.some((v) => v.v === picked)) return picked;
  if (block && block.current && versions.some((v) => v.v === block.current)) return block.current;
  return versions.length ? versions[versions.length - 1].v : null;
}

/** The look-reference folders being shown now, so their file lists can be read before a redraw. */
function shownPaths(L, refs) {
  const out = [];
  for (const sc of refs.scenes || []) {
    const block = sc.refs;
    const v = block && chosenFor(L, sc.id, block);
    const version = v && block.versions.find((x) => x.v === v);
    const f = version && version.file;
    if (f && f.exists && f.kind === "folder" && !out.includes(f.path)) out.push(f.path);
  }
  return out;
}

async function refresh(force) {
  const L = live;
  if (!L) return;
  if (blocked(L)) {
    L.deferred = true;
    L.deferForce = L.deferForce || !!force;
    return;
  }
  if (L.refreshing) {
    L.again = true;
    L.againForce = L.againForce || !!force;
    return;
  }
  L.refreshing = true;
  try {
    const [assets, refs, model] = await Promise.all([
      api.assets(L.project, L.film), api.refs(L.project, L.film), api.model(L.project, L.film).catch(() => null)]);
    if (live !== L) return;
    const film = arr(L.ctx.data && L.ctx.data.films).find((f) => f.id === (assets && assets.film));
    const next = { assets, refs, model, draftFrom: film && (film.has_script || film.has_story) ? film.id : null, draftWord: film && film.has_script ? "script" : "idea" };
    const before = new Map(L.resolved);
    L.cache = new Map();
    L.resolved = new Map();
    const paths = shownPaths(L, refs);
    await Promise.all(paths.map((p) => loadFiles(p)));
    if (live !== L) return;
    const sig = JSON.stringify(next);
    let changed = !!force || !L.data || sig !== L.sig;
    if (!changed) changed = paths.some((p) => JSON.stringify(L.resolved.get(p)) !== JSON.stringify(before.get(p)));
    if (blocked(L)) {
      L.deferred = true;
      L.deferForce = L.deferForce || changed;
      return;
    }
    if (!changed) return;
    L.deferred = false;
    L.deferForce = false;
    L.data = next;
    L.sig = sig;
    render(true);
  } finally {
    L.refreshing = false;
    if (L.again && live === L) {
      const f = L.againForce;
      L.again = false;
      L.againForce = false;
      refresh(f).catch((e) => toast(errorText(e), "error"));
    }
  }
}

/** A redraw that was held back while an upload or a dialog was up runs now. */
function release() {
  const L = live;
  if (!L || blocked(L) || !L.deferred) return;
  const force = L.deferForce;
  L.deferred = false;
  L.deferForce = false;
  refresh(force).catch((e) => toast(errorText(e), "error"));
}

/** The version of a scene's look references the address names, chosen in its dropdown. True when it names one. */
function showNamed(L) {
  const named = refsVersion(L.ctx.item);
  if (named) L.chosen.set(named[2], named[3]);
  return !!named;
}

/** The shell's ctx for a form dialog: the page holds its redraws while the dialog is up. */
function formCtx() {
  const L = live;
  return {
    ...L.ctx,
    dialogOpened: () => { L.modals += 1; },
    dialogClosed: () => { L.modals -= 1; if (live === L) release(); },
  };
}

/** A step's address in the film on screen (with All films: the world's first film). */
function href(step, item) {
  const m = live.data && live.data.model;
  const film = live.film || (m && m.films && m.films[0] && m.films[0].id) || null;
  return stepHref(live.project, film, step, item);
}

// ----------------------------------------------------------------------------- readiness
/** How a need reads: missing, none yet (one that a shot can do without), or there. */
function needState(n) {
  if (!n.exists) return n.optional ? { cls: "none", word: "none yet" } : { cls: "missing", word: "missing" };
  return { cls: "ok", word: n.state === "locked" ? "locked" : "there" };
}

/** Where a need is worked on: an asset on this page, the shot's job on Shoot, the storyboard or the script. */
function needHref(n, shot) {
  const k = String(n.key);
  const kind = k.slice(0, k.indexOf(":"));
  const id = k.slice(k.indexOf(":") + 1);
  const lock = /^lock (K\d+)$/.exec(n.note || "");
  switch (kind) {
    case "cast":
    case "place":
    case "look":
      if (lock) return href("assets", `lock:${lock[1]}`);
      if (kind === "look" || id.includes(":")) return href("assets", "section:locks");
      return href("assets", `${kind}:${id}`);
    case "voice":
      return href("assets", `voice:${id}`);
    case "line":
      return href("script");
    case "guide":
      return href("assets", `rung:${id}`);
    case "stills":
      return href("storyboard", id);
    case "wanted":
      return href("assets", `library:${id}`);
    case "motion":
      return href("shoot", id);
    case "prompt":
      return shot && shot.job ? href("shoot", shot.job) : href("storyboard");
    default:
      return null;
  }
}

function needView(n, shot) {
  const st = needState(n);
  const link = needHref(n, shot);
  const words = [h("span", {}, n.label), h("span", { class: "as-need-word" }, st.word)];
  const title = say(n.note || "");
  return h("li", { class: `as-need ${st.cls}`, title },
    link ? h("a", { href: link }, words) : words,
    arr(n.notices).length ? h("div", { class: "small warn" }, arr(n.notices).map((x) => say(x)).join(" ")) : null);
}

/** Whether a shot's job can run, what stops it, and what is missing or changed (it runs all the same). */
function readyWord(r) {
  const list = (lines) => (arr(lines).length ? h("ul", { class: "as-unmet" }, lines.map((x) => h("li", { class: "small" }, say(x)))) : null);
  return h("div", {}, h("div", { class: r.ready ? "" : "faint" }, r.ready ? "can run" : "not yet"),
    list(r.unmet),
    arr(r.notices).length ? h("details", { class: "lib-fold as-changed" }, h("summary", {}, `Missing or changed (${r.notices.length})`), list(r.notices)) : null);
}

function shotRow(shot) {
  const e = shot.earliest;
  const needs = arr(shot.needs);
  // the earliest missing thing first, then the rest in their order
  const ordered = e ? [needs.find((n) => n.key === e.key) || e, ...needs.filter((n) => n.key !== e.key)] : needs;
  const range = Array.isArray(shot.range_s) ? `${shot.range_s[0]} to ${shot.range_s[1]} s` : "";
  return h("div", { class: "as-ready-row", attrs: { role: "row" }, dataset: { item: `shot:${shot.shot}` } },
    h("div", { class: "as-ready-shot", attrs: { role: "cell" } },
      h("a", { href: `${href("storyboard", (known(`shot:${shot.shot}`) || {}).scene)}/${encodeURIComponent(shot.shot)}` }, titleOf(`shot:${shot.shot}`)),
      range ? h("span", { class: "small faint" }, range) : null,
      shot.job ? h("a", { class: "small", href: href("shoot", shot.job) }, titleOf(`job:${shot.job}`)) : h("span", { class: "small faint" }, "no take yet")),
    h("div", { attrs: { role: "cell" } },
      e ? h("a", { href: needHref(e, shot) || undefined }, e.label) : h("span", { class: "faint" }, "nothing missing")),
    h("div", { class: "small", attrs: { role: "cell" } }, readyWord(shot.run || {})),
    h("ul", { class: "as-needs", attrs: { role: "cell" } }, ordered.map((n) => needView(n, shot))));
}

function countsLine(c) {
  if (!c) return "";
  return [`${c.shots} ${c.shots === 1 ? "shot" : "shots"}`, `${c.ready} can run`,
    `${c.missing} missing`].join(", ");
}

function readinessSection(d) {
  const films = arr(d.assets.readiness && d.assets.readiness.films);
  const many = films.length > 1;
  const scenes = films.flatMap((f) => arr(f.scenes).map((sc) => ({ ...sc, filmTitle: f.title })));
  const fc = films.length === 1 ? films[0].counts : null;
  return h("div", { dataset: { item: "section:readiness" } },
    fc ? h("p", { class: "muted" }, `${countsLine(fc)}. A video is generated with whatever is there.`) : null,
    scenes.length
      ? scenes.map((sc) => h("div", { class: "as-ready-scene" },
          h("div", { class: "row wrap as-ready-scenehead" },
            h("h2", {}, titleOf(`scene:${sc.id}`)),
            many ? h("span", { class: "small muted" }, sc.filmTitle) : null,
            h("span", { class: "small faint" }, countsLine(sc.counts))),
          arr(sc.needs).length
            ? h("div", { class: "as-scene-needs" }, h("span", { class: "small muted" }, "The whole scene"), h("ul", { class: "as-needs" }, sc.needs.map((n) => needView(n, null))))
            : null,
          arr(sc.shots).length
            ? h("div", { class: "as-ready", attrs: { role: "table", "aria-label": `Readiness of the shots of ${sc.name || sc.id}` } },
                h("div", { class: "as-ready-row as-ready-headrow", attrs: { role: "row" } },
                  ["Shot", "First missing", "Can it run", "What it needs"].map((t) => h("div", { class: "small muted", attrs: { role: "columnheader" } }, t))),
                sc.shots.map(shotRow))
            : h("p", { class: "small faint" }, "No shots in this scene yet.")))
      : emptyState("No scenes yet."));
}

// ----------------------------------------------------------------------------- cast and places
/** Whether a sheet or plate is a picture that is there: a path whose file is gone is still wanted, as fp counts it. */
const pictureThere = (f) => !!f && f.exists && f.kind !== "folder";

/** Whether the pictures of a cast member or place (kind location) were planned as a set, made or not. */
const planned = (kind, x) => arr(live.data.assets.library).some((e) => arr(e.tags).includes("reference-set") && arr(e[OF[kind].list]).includes(x.name));
const PLAN = "asset-pictures";
/** The rows of More that have an assistant plan its pictures, or its design: six to see side by side, then the parts the director likes made one. Each
    always stands there, off with the reason while it cannot act. wait: its form is changed and not saved. */
const draftItems = (kind, x, wait) => {
  const closed = x.state === "locked" ? LOCKED : wait || (x.about ? "" : "Nothing is written about it yet.");
  const plan = [byAi(act("plan_pictures")), () => askDraft(live.ctx, PLAN, `${kind}:${x.name}`), closed || (planned(kind, x) ? "Its pictures are planned already." : "")];
  if (kind !== "cast") return [plan];
  const drawn = arr(live.data.assets.library).some((e) => arr(e.tags).includes("design") && arr(e.cast).includes(x.name));
  const real = x.real ? "It is a real design, so none is proposed." : "";
  return [plan, [byAi(act("propose_designs")), () => askDraft(live.ctx, "cast-designs", `cast:${x.name}`), closed || real || (drawn ? "Its designs are there already." : "")],
    [byAi(act("merge_designs")), () => live.ctx.discuss(keyOf(kind, x), x.name, { mode: "do", text: `Merge the designs of ${x.name}, by the routine cast-designs. What I like: ` }), closed || real || (drawn ? "" : "There are no designs yet.")]];
};
const LOCKED = "It is locked. Unlock it first, under More.";

// ----------------------------------------------------------------------------- look and locks
/** Fixed words in the list: they open on their own page. */
function lockRow(k) {
  const key = `lock:${k.id}`;
  return h("div", { class: "as-item", dataset: { item: key } },
    h("div", { class: "row wrap as-item-head" }, h("a", { class: "card-title", href: href("assets", key) }, titleOf(key)),
      h("span", { class: "muted" }, [k.owner, LOCK_WORDS[k.kind] || k.kind].filter((x) => x && x !== k.title).join(", ")), stateSays(key)),
    h("blockquote", { class: "as-words" }, k.text || ""));
}

// ----------------------------------------------------------------------------- the bar of a picture, a style, a recipe, fixed words
const AGAIN = new WeakMap(); // a record -> what its bar does each time something in its form is changed
const saveFirst = (word) => `${act(word).words} first, or ${act("cancel").words}.`;

/** setRecordBar, and what else hangs on the form. off: why nothing of it can be saved now (it is locked). again(): draws the bar anew, when what
    is typed makes the thing changed or as it was, for the presses that wait for a save. */
function barOf(x, word, { off = "", again = null, ...spec }) {
  setRecordBar(x, word, spec);
  const was = x.F.dirty();
  const go = () => {
    if (again && x.F.dirty() !== was) return void again();
    if (off && x.F.dirty()) for (const b of x.presses) if (b.dataset.key === "bar:update") { b.disabled = true; b.title = off; }
  };
  if (!AGAIN.has(x)) x.F.onChange(() => AGAIN.get(x)());
  AGAIN.set(x, go);
  go();
}

const goTo = (key) => live && live.ctx.navigate(href("assets", key));
const addLock = () => openLockForm(formCtx(), null, {}, (id) => goTo(`lock:${id}`));
const addStyle = () => openAddStyle(formCtx(), { dropBox, onAdded: (id, res) => { if (!live) return; afterSave(live.ctx, res, "The style is added."); carryNote(); if (id) goTo(`style:${id}`); } });
const addRecipe = () => openAddRecipe(formCtx(), { href });

/** One of the records that have a page of their own beside the pictures: its form, what stands at its right, and its bar. */
const RECORDS = {
  lock: {
    word: "fixed_words", said: "Fixed words updated.", board: "locks",
    form: (k, x) => {
      const row = (key, kind, more = {}) => ({ key, kind, value: k[key] || "", body: (v) => ({ op: "lock.set", id: k.id, [key]: v }), ...more });
      const data = { model: live.data.model || {} };
      return h("div", {}, plainHead(titleOf(`lock:${k.id}`), `lock:${k.id}`), props(live.ctx, `lock:${k.id}`, [row("title", "text"), row("kind", "select", { options: lockKinds(data) }), row("owner", "select", { options: lockOwners(data) }),
        row("text", "area", { parse: (v) => { if (!v) throw new Error("Write the words, or delete them."); return v; } })], x.F),
      h("p", { class: "small muted" }, "Every prompt these words apply to should carry them as written. When a prompt leaves them out, its take says so."));
    },
    side: (k) => lockHistory(k),
    bar: (k, x) => {
      const key = `lock:${k.id}`;
      const off = k.state === "locked" ? LOCKED : "";
      return { off, state: off ? "Locked. They cannot change until you unlock them." : "", add: addLock,
        stays: off, remove: removeItem(live.ctx, "fixed words", key, { op: "lock.remove", id: k.id }, href("assets", "locks")),
        ask: () => live.ctx.askAi("project", "The world's conversation", { title: `the fixed words ${titleOf(key)}`, fields: x.F.fields() }), // fixed words have no conversation of their own
        more: [...lockItems(live.ctx, k, key, { op: "lock.state", id: k.id })] };
    },
  },
  style: {
    word: "style", said: "Style updated.", board: "style",
    form: (k, x) => styleForm(live.ctx, k, x),
    side: (k) => [pictureRefs(formCtx(), { title: fieldOf("style", "refs").label, lede: "They go along, as the style only, with every picture made in Gemini. One or two are enough.", ids: arr(k.refs), library: live.data.assets.library, href,
      set: (picture, on) => ({ op: "style.link", id: k.id, picture, on }) }), useBlock(live.ctx, k, "style", live.data.assets.style_use || {}, "no style")],
    bar: (k, x) => {
      const key = `style:${k.id}`;
      const wait = x.F.dirty() ? saveFirst("update_style") : "";
      const again = `${k.title} (copy)`;
      return { state: k.words ? "" : "It has no words yet.", add: addStyle, remove: removeItem(live.ctx, "style", key, { op: "style.remove", id: k.id }, href("assets", "style"), " Pictures already made stay as they are."),
        ask: () => live.ctx.askAi(key, titleOf(key), { title: "this style", fields: x.F.fields() }),
        more: [[act("write_ai"), () => askDraft(live.ctx, STYLE_WORDS, k.id), wait], [act("describe"), () => openDescribe(formCtx(), "style", k.id), arr(k.refs).length ? wait : "Attach an example picture first."],
          [...copyItem(live.ctx, { op: "style.add", title: again, words: k.words || "", note: k.note || "", refs: arr(k.refs) }, null, again), wait]] };
    },
  },
  look: {
    word: "recipe", said: "Recipe updated.", board: "pictures",
    form: (k, x) => {
      const L = live;
      if (!L.builds) L.builds = api.builds().then((b) => { L.buildsNow = b; if (live === L && L.now && L.now.of === "look") render(true); }, () => { L.buildsNow = { builds: [], there: false }; });
      return recipeForm(L.ctx, k, x, { builds: L.buildsNow, model: L.data.model || {} });
    },
    side: (k) => [useBlock(live.ctx, k, "look", live.data.assets.look_use || {}, "the Krea guide's settings"), h("h2", {}, "How it stands"), recipeSays(k)],
    bar: (k, x) => {
      const key = `look:${k.id}`;
      const again = `${k.title} (copy)`;
      const its = arr(k.used_by).length;
      return { state: arr(k.problems).length ? "Something in it does not work as it stands: it is said at the right." : "", add: addRecipe,
        stays: its ? "It is in use. Take it off there first: the uses stand at the right." : "", remove: removeItem(live.ctx, "recipe", key, { op: "look.remove", id: k.id }, href("assets", "pictures"), " Pictures made with it keep their own copy of its settings."),
        ask: () => live.ctx.askAi(key, titleOf(key), { title: "this recipe", fields: x.F.fields() }),
        more: [[...copyItem(live.ctx, { op: "look.add", of: k.id, title: again }, null, again), x.F.dirty() ? saveFirst("update_recipe") : ""]] };
    },
  },
};
const recordFor = (now) => recordOf(live.ctx, `${now.of}:${now.e.id}`, RECORDS[now.of].said);

function recordView(now) {
  const x = recordFor(now);
  return [RECORDS[now.of].form(now.e, x), h("div", {}, RECORDS[now.of].side(now.e))];
}

function recordBar(now) {
  const L = live;
  const R = RECORDS[now.of];
  const x = recordFor(now);
  const key = `${now.of}:${now.e.id}`;
  const spec = R.bar(now.e, x);
  barOf(x, `update_${R.word}`, { off: spec.off, state: spec.state, what: titleOf(key), ask: spec.ask,
    again: () => { if (live === L && L.now && L.now.of === now.of && L.now.e.id === now.e.id) recordBar(L.now); },
    others: [{ label: act(`add_${R.word}`), onClick: spec.add }, { label: act(`delete_${R.word}`), disabled: Boolean(spec.stays), title: spec.stays || undefined, onClick: spec.remove[1] }],
    more: [...spec.more, activityItem(L.ctx, key, titleOf(key))] });
}

function paintFiles(host, path, list) {
  const L = live;
  clear(host);
  if (!Array.isArray(list)) return host.appendChild(h("p", { class: "red small" }, list && list.error ? list.error : "The files could not be listed."));
  if (!list.length) return host.appendChild(h("div", { class: "small faint" }, "No files in this version."));
  const limit = L.showAll.has(path) ? list.length : SHOW_FIRST;
  host.appendChild(fileGrid(list.slice(0, limit), { project: L.project }));
  if (list.length > limit) host.appendChild(button(sign("all", `Show All ${list.length}`), { small: true, onClick: () => { L.showAll.add(path); paintFiles(host, path, list); } }));
  return null;
}

function fillFiles(host, version) {
  const f = version && version.file;
  clear(host);
  if (!f || !f.exists) return host.appendChild(h("div", { class: "small faint" }, "This version's files are not on disk."));
  if (f.kind !== "folder") return host.appendChild(fileGrid([f], { project: live.project }));
  const have = live.resolved.get(f.path);
  if (have !== undefined) return paintFiles(host, f.path, have);
  host.appendChild(h("div", { class: "muted small" }, spinner(), " Reading the folder..."));
  loadFiles(f.path).then((list) => { if (host.isConnected) paintFiles(host, f.path, list); });
  return null;
}

function lookVersions(sc) {
  const L = live;
  const block = sc.refs || { current: null, versions: [] };
  const versions = block.versions || [];
  const host = h("div", { class: "lib-look", dataset: { item: `rung:${sc.id}/refs` } });
  const draw = (refocus) => {
    clear(host);
    const head = h("div", { class: "row wrap" }, h("span", { class: "lib-look-title" }, titleOf(`scene:${sc.id}`)));
    if (!versions.length) return add(host, head, h("div", { class: "small faint" }, "None yet."));
    const vChosen = chosenFor(L, sc.id, block);
    const version = versions.find((x) => x.v === vChosen);
    const ordered = [...versions.filter((x) => x.v === block.current), ...versions.filter((x) => x.v !== block.current).reverse()];
    const filesHost = h("div", { class: "lib-files" });
    head.appendChild(versionSelect(ordered, vChosen, block.current, `${sc.id} look reference versions`, (picked) => { L.chosen.set(sc.id, picked); draw(true); }));
    add(host,
      head,
      version.note ? h("div", { class: "small muted lib-note" }, version.note) : null,
      filesHost);
    fillFiles(filesHost, version);
    if (refocus) {
      const sel = host.querySelector(".ver-select");
      if (sel) sel.focus({ preventScroll: true });
    }
    return null;
  };
  draw();
  return host;
}

function locksSection(d) {
  const locks = arr(d.assets.locks).slice().sort((a, b) => LOCK_ORDER.indexOf(a.kind) - LOCK_ORDER.indexOf(b.kind) || String(a.id).localeCompare(String(b.id)));
  const scenes = arr(d.refs.scenes);
  return h("div", { dataset: { item: "section:locks" } },
    h("p", { class: "muted as-lede" }, "Exact words that every prompt they apply to should carry: the lens for the whole world, a place's light, how someone speaks or behaves. When a prompt leaves them out, its take says so."),
    locks.length ? h("div", { class: "as-list" }, locks.map(lockRow)) : emptyState("None yet."),
    scenes.length ? h("h2", {}, "Style pictures by scene") : null,
    scenes.length ? h("div", { class: "col" }, scenes.map(lookVersions)) : null);
}

// ----------------------------------------------------------------------------- guides
function rungCell(g, rung) {
  const r = g.rungs && g.rungs[rung];
  const name = rung === "previs" ? "pre-vis" : rung;
  if (!r || (!r.needed && !r.current)) return h("div", { class: "small faint" }, `No ${name}: this scene goes straight to its takes`);
  const c = r.current;
  const file = c && c.file;
  return h("div", { class: "as-rung", dataset: { item: `rung:${g.scene}/${rung}` } },
    h("div", { class: "row wrap" },
      h("span", { class: "card-title" }, r.own_job || name),
      c ? h("span", { class: "small mono" }, [c.v, c.mark].filter(Boolean).join(", ")) : h("span", { class: "red small" }, "no version yet"),
      h("span", { class: "small faint" }, `${r.versions} ${r.versions === 1 ? "version" : "versions"}`)),
    c && c.date ? h("div", { class: "small faint" }, fmt.date(c.date)) : null,
    file && file.exists ? button(act("watch"), { small: true, title: `Plays ${c.v}`, onClick: () => openFile(file, live.project) }) : null);
}

function guidesSection(d) {
  const guides = arr(d.assets.guides);
  return h("div", { dataset: { item: "section:guides" } },
    h("p", { class: "muted as-lede" }, "Moving blocks and a moving camera that show a take where things are. A take can go without one."),
    guides.length
      ? h("div", { class: "as-list" }, guides.map((g) => h("div", { class: "as-item as-guide" },
          h("div", {}, h("div", { class: "card-title" }, titleOf(`scene:${g.scene}`)),
            h("a", { class: "btn small", href: stepHref(live.project, live.film, "blockout", g.scene), title: "Block this scene by hand, over its shots and its song" }, face(act("open_3d")))),
          rungCell(g, "previs"),
          rungCell(g, "blockout"))))
      : emptyState("No scenes yet."));
}

// ----------------------------------------------------------------------------- wanted
/** What goes along with a wanted picture, or is attached to it by hand: what the server says it sends, in its order. */
const attachList = (e) => arr(e.along).filter((x) => x.file && x.file.exists);
const alongLinks = (list) => list.map((a, i) => [i ? ", " : "", a.file.url ? h("a", { href: a.file.url, target: "_blank", rel: "noopener" }, a.what) : a.what]);

/** Why a file was not taken: in its row, or as a notice when it came from a dialog that is closed. */
function notTaken(out, words) {
  if (!out.isConnected) return void toast(words, "error");
  add(clear(out), h("div", { class: "hint red", attrs: { role: "alert" } }, words));
}

/** Upload a wanted file into the inbox, then run the op that puts it in its place: `bodyOf(path)`. */
async function fillWith(file, bodyOf, said, out, done) {
  const L = live;
  if (!L || !file) return;
  if (L.uploading) {
    toast("An upload is still running.", "info");
    return;
  }
  clear(out);
  L.uploading = true;
  add(out, h("div", { class: "small muted" }, spinner(), ` Sending ${file.name}...`));
  let path = null;
  try {
    const r = await api.uploadBeside(L.project, file);
    path = r && r.file && r.file.path;
  } catch (err) {
    L.uploading = false;
    notTaken(out, errorText(err));
    release();
    return;
  }
  clear(out);
  const res = await runOp(L.project, bodyOf(path), { host: out, model: L.data.model });
  L.uploading = false;
  if (live !== L) return;
  if (!res) {
    const why = out.querySelector(".hint");
    await refresh(L.deferForce);
    if (live === L && !out.isConnected && why) toast(why.textContent, "error"); // what it is for changed meanwhile: its row is redrawn or gone
    return;
  }
  if (done && done(res)) return;
  if (res.change && res.change.n) toastUndo(formCtx(), said, { n: res.change.n });
  else toast(said, "ok");
  L.ctx.refreshProject().catch(() => {});
  await refresh(true);
}

/** A card or row a file can be dropped on anywhere. */
function takesDrop(el, take) {
  const files = (ev) => [...((ev.dataTransfer && ev.dataTransfer.types) || [])].includes("Files");
  el.addEventListener("dragover", (ev) => { if (files(ev)) { ev.preventDefault(); el.classList.add("as-over"); } });
  el.addEventListener("dragleave", (ev) => { if (!el.contains(ev.relatedTarget)) el.classList.remove("as-over"); });
  el.addEventListener("drop", (ev) => {
    el.classList.remove("as-over");
    if (ev.defaultPrevented || !files(ev)) return; // the drop box inside it took the file
    ev.preventDefault();
    if (ev.dataTransfer.files[0]) take(ev.dataTransfer.files[0]);
  });
  return el;
}

/** Fill an entry that is still to be made with a file of the director's (ref.fill). */
const ownFill = (e, file, out) => fillWith(file, (path) => ({ op: "ref.fill", id: e.id, file: path }), e.kind === "model" ? "The 3D model is in its place." : "The picture is in its place.", out);

/** One more picture of a cast member or place (kind location), from a file of the director's. The first is the one in use: it fills
 * the wanted entry that stands for it, else goes straight there. A later one joins the others. */
function ownPicture(kind, x, file, out) {
  const what = kindWord(kind);
  if (x.look && !isFirst(x) && !pictureThere(x[what]) && !standsFor(live.data.assets, x)) // the first picture of a further look is the one in use
    return void fillWith(file, (path) => ({ op: "ref.add", file: path, ...belongs(kind, x) }), "", out, (res) => { putPicture(kind, x, String(res.change.item).slice(8)); return true; });
  if (pictureThere(x[what])) return void fillWith(file, (path) => ({ op: "ref.add", file: path, ...belongs(kind, x) }), "", out, (res) => { pictureAdded(kind, x, res); return true; });
  const e = standsFor(live.data.assets, x);
  if (e) return void ownFill(e, file, out);
  fillWith(file, (path) => ({ op: `${kind}.fill`, name: x.name, file: path }), `${x.name} has a picture now.`, out);
}

/** A new character, place or prop, then its own page. */
const addOne = (kind) => openSubjectAdd(formCtx(), kind, (name) => live && live.ctx.navigate(stepHref(live.project, live.film, "assets", `${OF[kind].at}:${name}`)));

/** A picture from this PC, before it is said what it is of: one question, then it is in its place. */
function openOwn(file) {
  const L = live;
  const a = L.data.assets;
  const all = SUBJECTS.flatMap((k) => arr(a[OF[k].assets]).map((x) => [k, x, kindWord(k)])).filter(([, x]) => x.state !== "locked");
  const of = (there) => all.filter(([, x, what]) => pictureThere(x[what]) === there)
    .map(([kind, x]) => ({ words: there ? `Another picture of ${x.name}` : `${x.name}'s picture`, run: (out) => ownPicture(kind, x, file, out) }));
  const jobs = of(false); // what is missing first
  const standing = new Set(missing(a).map(([, x]) => (standsFor(a, x) || {}).id));
  for (const e of arr(a.library)) if (e.to_make && e.kind === "image" && !standing.has(e.id)) jobs.push({ words: `The picture to make: ${e.about || "not described"}`, run: (out) => ownFill(e, file, out) });
  jobs.push({ words: "Something else, for the library", run: async () => {
    try {
      const up = await api.uploadBeside(L.project, file);
      if (live === L) openLibraryAdd(formCtx(), up.file, goTo);
    } catch (err) { toast(errorText(err), "error"); }
  } }, ...of(true));
  const what = h("select", { class: "select" }, jobs.map((j, i) => h("option", { value: String(i) }, j.words)));
  const url = URL.createObjectURL(file);
  L.modals += 1;
  modal({
    title: "What is this picture?",
    body: [h("img", { class: "as-ownpic", src: url, alt: file.name }), field("It is", what)],
    actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("use"), kind: "primary", onClick: (close) => {
      close();
      jobs[Number(what.value)].run(h("div", {}));
    } }],
    onClose: () => { URL.revokeObjectURL(url); L.modals -= 1; if (live === L) release(); },
  });
}

/** Where a wanted file is dropped or chosen; `take(file)` gets it. */
export function dropBox(kind, take) {
  const input = h("input", {
    type: "file", accept: ACCEPT_BY_KIND[kind] || ACCEPT, class: "lib-hidden", attrs: { tabindex: "-1", "aria-hidden": "true" },
    on: { change: () => { const f = input.files[0]; input.value = ""; take(f); } },
  });
  const drop = h("div", {
    class: "lib-drop as-drop",
    on: {
      dragenter: (ev) => { ev.preventDefault(); drop.classList.add("over"); },
      dragover: (ev) => { ev.preventDefault(); drop.classList.add("over"); },
      dragleave: () => drop.classList.remove("over"),
      drop: (ev) => { ev.preventDefault(); drop.classList.remove("over"); if (ev.dataTransfer.files[0]) take(ev.dataTransfer.files[0]); },
    },
  }, h("span", { class: "muted small" }, `Drop the ${kind} here`), button(act("upload"), { small: true, onClick: () => input.click() }), input);
  return drop;
}

/** A picture of one cast member's face alone: what every other picture of them is matched to (pictures.faces). */
const isFace = (e, name) => e.kind === "image" && arr(e.tags).includes("face") && arr(e.cast).length === 1 && e.cast[0] === name;
/** The faces still to be made that this picture is matched to. */
const faceFirst = (e) => (arr(e.tags).includes("face") ? [] : arr(live.data.assets.library).filter((f) => f.to_make && f.id !== e.id && arr(e.cast).some((n) => isFace(f, n))));

/** What a picture that is still to be made will be made from, under its form: its words when none are written, what goes along, what it costs. */
function wantedFacts(e, model) {
  const maker = makerOf(model, e.route);
  const attach = e.kind !== "image" || (maker && !maker.pictures) ? [] : attachList(e); // that one takes words only
  const style = (e.style || {}).now;
  return h("div", { class: "as-made as-gap" },
    ownWords(e),
    e.sent && e.sent !== e.prompt ? h("details", {}, h("summary", { class: "small" }, "The prompt as it is sent"), h("pre", { class: "as-prompt" }, e.sent)) : null,
    promptCheck(e),
    style && !style.words ? h("p", { class: "small warn" }, `The style ${style.title} has no words yet, so none are added.`) : null,
    styleMeant(e) ? h("p", { class: "small muted" }, `Marked as a design out of ${e.real} itself. It is made from its words. For its art style alone, More has ${act("only_style").words}.`) : null,
    attach.length ? h("p", { class: "small" }, h("span", { class: "muted" }, ["sent", "plan"].includes(e.how) ? "Sent along: " : "Attach: "), alongLinks(attach))
      : byHand(e) && !faceFirst(e).length ? h("p", { class: "small faint" }, "Nothing to attach: it names no cast member or place with a picture.") : null,
    faceFirst(e).map((f) => h("p", { class: "small warn" }, "Make ", h("a", { href: href("assets", `library:${f.id}`) }, `${f.cast[0]}'s face`), " first: this picture is matched to it.")),
    sendingFacts(e, model), recipeFacts(e, { href }));
}

/** The wanted entry that stands for a missing sheet or plate: the two are one thing, and one row. */
const standsFor = (a, x) => (x.to_make && arr(a.library).find((e) => e.to_make && e.id === x.to_make)) || null;
const missing = (a) => [...arr(a.cast).filter((c) => !pictureThere(c.sheet)).map((x) => ["cast", x]), ...arr(a.places).filter((l) => !pictureThere(l.plate)).map((x) => ["place", x]), ...arr(a.props).filter((p) => !pictureThere(p.picture)).map((x) => ["prop", x])];
// ----------------------------------------------------------------------------- inbox
function entryNode(e) {
  const label = h("span", { class: "small" });
  const bar = h("span", { style: { width: "0%" } });
  const meter = h("div", { class: "meter lib-upmeter" }, bar);
  const node = h("div", { class: "lib-upline" }, h("span", { class: "mono small truncate", title: e.name }, e.name), label, meter);
  e.paint = () => {
    label.textContent = e.state === "waiting" ? "waiting" : e.state === "sending" ? `sending ${Math.round(e.fraction * 100)}%` : e.state === "done" ? "uploaded" : e.message || "failed";
    label.className = `small ${e.state === "failed" ? "red" : e.state === "done" ? "" : "muted"}`;
    bar.style.width = `${Math.round(e.fraction * 100)}%`;
    meter.className = `meter lib-upmeter${e.state === "failed" ? " over" : ""}`;
  };
  e.paint();
  return node;
}

function paintReport(host) {
  clear(host);
  for (const e of live.report) host.appendChild(entryNode(e));
}

async function uploadAll(files) {
  const L = live;
  if (!L || !files.length) return;
  if (L.uploading) {
    toast("An upload is still running.", "info");
    return;
  }
  L.uploading = true;
  L.report = files.map((f) => ({ name: f.name, state: "waiting", fraction: 0, message: "" }));
  if (L.reportHost) paintReport(L.reportHost);
  for (let i = 0; i < files.length; i++) {
    const e = L.report[i];
    e.state = "sending";
    e.paint();
    try {
      await api.upload(L.project, files[i], (fraction) => { e.fraction = fraction; e.paint(); });
      e.state = "done";
      e.fraction = 1;
    } catch (err) {
      e.state = "failed";
      e.message = errorText(err);
    }
    e.paint();
  }
  L.uploading = false;
  if (live !== L) return;
  try {
    await refresh(true);
  } catch (err) {
    toast(errorText(err), "error");
  }
}

function inboxCard(f, files) {
  const L = live;
  const roles = ROLES.filter((r) => r.fileKind === f.kind);
  return h("div", { class: "card lib-inbox-card" },
    f.kind === "audio" && f.url
      ? h("div", { class: "thumb placeholder lib-audiobox" }, h("audio", { src: f.url, controls: true, preload: "none", attrs: { "aria-label": f.name } }))
      : mediaThumb(f, { onClick: f.exists ? () => openFile(f, L.project, files) : undefined }),
    h("div", { class: "thumb-caption", title: f.path }, f.name),
    h("div", { class: "small faint" }, [fileWord(f.kind), fmt.bytes(f.bytes)].filter(Boolean).join(" · ")),
    h("div", { class: "row wrap" },
      roles.length ? button(act("use_as"), { small: true, onClick: () => useAs(f, roles) }) : f.kind === "model" ? null : h("span", { class: "small faint" }, "view only"),
      f.exists ? button(act("add_to_library"), { small: true, onClick: () => openLibraryAdd(formCtx(), f) }) : null));
}

function useAs(file, roles) {
  const L = live;
  const project = L.project;
  L.modals += 1;
  const listId = `lib-names-${++L.seq}`;
  const role = h("select", { class: "select" }, h("option", { value: "" }, "Choose..."), roles.map((r) => h("option", { value: r.id }, r.label)));
  const list = h("datalist", { attrs: { id: listId } });
  const name = h("input", { class: "input", type: "text", autocomplete: "off", id: `${listId}-name`, attrs: { list: listId } });
  const nameLabel = h("label", { htmlFor: `${listId}-name` }, "Name");
  const info = h("div", { class: "hint" });
  const problem = h("div", { class: "hint red", attrs: { role: "alert" } });
  const chosenRole = () => roles.find((r) => r.id === role.value) || null;
  let m = null;
  const sync = () => {
    const r = chosenRole();
    if (m) m.buttons[1].disabled = !(r && name.value.trim());
    nameLabel.textContent = r ? `${r.who}'s name` : "Name";
    const pool = r ? arr(r.pool()) : [];
    clear(list);
    for (const p of pool) list.appendChild(h("option", { value: p.name }));
    const match = r && pool.find((p) => p.name.toLowerCase() === name.value.trim().toLowerCase());
    info.textContent = !r ? "Pick a name from the list or type a new one."
      : match && r.has(match) ? `${match.name} already has a ${r.label.toLowerCase()}.`
      : match ? `${match.name} is already listed.` : "Pick a name from the list or type a new one.";
  };
  role.addEventListener("change", sync);
  name.addEventListener("input", sync);
  let busy = false;
  const confirm = async () => {
    if (busy) return;
    const r = chosenRole();
    const nm = name.value.trim();
    problem.textContent = "";
    if (!r) {
      problem.textContent = "Choose what this file is for.";
      return;
    }
    if (!nm) {
      problem.textContent = `Give the ${r.who.toLowerCase()}'s name.`;
      return;
    }
    busy = true;
    try {
      await r.send(project, nm, file.path);
    } catch (e) {
      problem.textContent = errorText(e);
      busy = false;
      return;
    }
    m.close();
    toast(`${nm}: ${r.label.toLowerCase()} set.`, "ok");
    if (live !== L) return;
    try {
      await L.ctx.refreshProject();
      await refresh(true);
    } catch (e) {
      toast(errorText(e), "error");
    }
  };
  m = modal({
    title: `${act("use_as").words}: ${file.name}`,
    body: [
      h("div", { class: "small muted" }, [file.kind, fmt.bytes(file.bytes)].filter(Boolean).join(" · ")),
      field("What is it for?", role),
      h("div", { class: "field" }, nameLabel, name, list, info),
      problem,
    ],
    actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("use"), kind: "primary", onClick: () => confirm() }],
    onClose: () => { L.modals -= 1; release(); },
  });
  sync();
  name.addEventListener("keydown", (e) => { if (e.key === "Enter") confirm(); });
}

function inboxSection(refs) {
  const L = live;
  const files = refs.inbox || [];
  const input = h("input", {
    type: "file", multiple: true, accept: ACCEPT, class: "lib-hidden", attrs: { tabindex: "-1", "aria-hidden": "true" },
    on: { change: () => { const picked = [...input.files]; input.value = ""; uploadAll(picked); } },
  });
  const drop = h("div", {
    class: "lib-drop",
    on: {
      dragenter: (e) => { e.preventDefault(); drop.classList.add("over"); },
      dragover: (e) => { e.preventDefault(); drop.classList.add("over"); },
      dragleave: () => drop.classList.remove("over"),
      drop: (e) => { e.preventDefault(); drop.classList.remove("over"); uploadAll([...e.dataTransfer.files]); },
    },
  }, h("span", { class: "muted" }, "Drop pictures, video, audio or 3D models here"), button(act("upload"), { onClick: () => input.click() }), input);
  const reportHost = h("div", { class: "lib-report" });
  L.reportHost = reportHost;
  paintReport(reportHost);
  const dismiss = L.report.length && !L.uploading
    ? button(act("clear_list"), { kind: "ghost", small: true, onClick: () => { L.report = []; paintReport(reportHost); dismiss.remove(); } })
    : null;
  return h("div", { dataset: { item: "section:inbox" } },
    drop, reportHost, dismiss,
    files.length ? h("div", { class: "grid thumbs lib-inbox" }, files.map((f) => inboxCard(f, files))) : null);
}

// ----------------------------------------------------------------------------- what is chosen
const PAGES = [["pictures", "All pictures"], ["ready", "What each shot has"], ["locks", KINDS.lock.word], ["guides", "Guides"], ["files", "Files dropped in"]];
const kindWord = (kind) => OF[kind].picture;
const pictureOf = (kind, x) => x[kindWord(kind)];
const keyOf = (kind, x) => `${kind}:${x.name}`; // the ledger's name of it
const hrefFor = (kind, x) => href("assets", `${OF[kind].at}:${x.name}`);

/** Who speaks in the film: [{name, voice (its row, null for the narrator), lines, bare: lines with neither a voice nor a sound}]. */
function speakers(d) {
  const all = new Map();
  const put = (name) => { if (!all.has(name)) all.set(name, { name, voice: arr(d.assets.voices).find((v) => v.name === name) || null, lines: 0, bare: 0 }); return all.get(name); };
  for (const sc of arr(d.model && d.model.scenes)) {
    if (L_film() && sc.film && sc.film !== L_film()) continue;
    for (const ln of [...arr(sc.lines), ...arr(sc.script_lines)]) {
      if (!ln.who) continue;
      const x = put(ln.who);
      x.lines += 1;
      if (!lineHeard(sc, ln, x.voice)) x.bare += 1;
    }
  }
  for (const v of arr(d.assets.voices)) if (v.voice_id || (v.voice && v.voice.exists)) put(v.name);
  return [...all.values()];
}
const L_film = () => live && live.film;

/** What the address names: {kind: cast | location | voice | style | library | record | none or one of PAGES, x or e, of (a record's kind), item}. */
function choiceOf(L) {
  const a = L.data.assets;
  const named = refsVersion(L.ctx.item);
  const item = String(named ? named[1] : L.ctx.item || "").replace(/^wanted:/, "");
  const cut = item.indexOf(":");
  const [kind, id] = cut < 0 ? [item, ""] : [item.slice(0, cut), item.slice(cut + 1)];
  const called = (list) => arr(list).find((y) => y.name === id) || arr(list).find((y) => y.id && y.id === L.who) || arr(list).find((y) => arr(y.was).includes(id)); // by its name, by who was open here, or by an earlier name
  const asked = /^(.+)\/(g\d{2,})$/.exec(id); // cast:Vera/g02: that look of hers, open; the address is then hers
  const person = (list, k) => {
    const whose = asked && arr(list).find((y) => y.name === asked[1]);
    if (whose) { lookOpen.set(`${live.project}/${keyOf(k, whose)}`, asked[2]); return { kind: k, x: whose, item, moved: true }; }
    const x = called(list); return x ? { kind: k, x, item, moved: x.name !== id } : null;
  };
  const first = () => (arr(a.cast)[0] ? { kind: "cast", x: a.cast[0], item } : arr(a.places)[0] ? { kind: "location", x: a.places[0], item } : arr(a.props)[0] ? { kind: "prop", x: a.props[0], item } : { kind: "none", item });
  switch (kind) {
    case "cast": return person(a.cast, "cast") || first();
    case "place":
    case "location": return person(a.places, "location") || first();
    case "prop": return person(a.props, "prop") || first();
    case "voice": { const x = speakers(L.data).some((s) => s.name === id && !s.voice) ? null : called(a.voices); /* a speaker who is nobody in the cast is not who was open before */ return { kind: "voice", name: x ? x.name : id, item, moved: Boolean(x) && x.name !== id }; }
    case "recording": return { kind: "recording", e: arr(a.library).find((y) => y.id === id) || recordingsOf(a.library)[0] || null, item };
    case "style":
    case "look":
    case "lock": {
      const e = arr(a[{ style: "styles", look: "looks", lock: "locks" }[kind]]).find((y) => y.id === id);
      return e ? { kind: "record", of: kind, e, item } : { kind: RECORDS[kind].board, item };
    }
    case "shot": return { kind: "ready", item };
    case "rung": return { kind: id.endsWith("/refs") ? "locks" : "guides", item };
    case "library": {
      const e = arr(a.library).find((y) => y.id === id);
      if (!e) return { kind: "pictures", item };
      if (e.kind === "audio" && !e.to_make) {
        const from = e.cut_from && arr(a.library).find((y) => y.id === e.cut_from.ref);
        if (from && L.pieced !== item) choosePiece(e);
        L.pieced = item;
        return { kind: "recording", e: from || e, item };
      }
      return { kind: "library", e, item };
    }
    case "section": {
      const to = { style: "style", readiness: "ready", locks: "locks", guides: "guides", wanted: "pictures", library: "pictures", looks: "pictures" }[id];
      if (to) return { kind: to, item };
      if (id === "voices") return { kind: "voice", name: (speakers(L.data)[0] || {}).name || "", item };
      return id === "places" && arr(a.places)[0] ? { kind: "location", x: a.places[0], item } : first();
    }
    default: return PAGES.some(([k]) => k === kind) ? { kind, item } : first();
  }
}

// ----------------------------------------------------------------------------- the list
function listView(d, now) {
  const a = d.assets;
  const at = now.x ? hrefFor(now.kind, now.x) : now.kind === "voice" ? href("assets", `voice:${now.name}`) : now.kind === "library" ? (now.e.kind === "model" ? href("assets", `library:${now.e.id}`) : ownerHref(now.e) || href("assets", "pictures")) : now.kind === "recording" && now.e ? href("assets", `recording:${now.e.id}`) : href("assets", now.kind === "record" ? RECORDS[now.of].board : now.kind);
  const row = (words, to, { file, sub, plain, none, kind, end } = {}) => h("a", { class: `as-row${plain ? " plain" : ""}`, href: to, dataset: { key: `row:${to}` }, attrs: to === at ? { "aria-current": "true" } : {} },
    plain ? null : file && file.exists && file.kind === "image" ? h("img", { src: file.url, alt: "", loading: "lazy" }) : h("span", { class: "as-row-none" }, none ? flag("none", none, { drawn: KINDS[kind].icon }) : null),
    h("span", { class: "as-row-words" }, h("span", {}, words), sub ? h("span", { class: "small muted" }, sub) : null), end || null);
  const person = (kind) => (x) => row(x.name, hrefFor(kind, x), { file: pictureOf(kind, x), ...(isIn(`${kind}:${x.name}`, "no_picture") ? { none: stateWords(`${kind}:${x.name}`), kind } : {}), end: pictureCount(arr(x.pictures).length) });
  const pictureCount = (n) => (n > 1 ? h("span", { class: "st small muted" }, String(n), flag("done", `${n} pictures`, { drawn: "picture" })) : null);
  const spoken = speakers(d);
  const use = a.style_use || {};
  const own = (arr(use.films).find((f) => f.id === L_film()) || {}).style;
  const style = arr(a.styles).find((k) => k.id === (own && own !== "same" ? own : use.world));
  const example = style && arr(style.refs).map((id) => arr(a.library).find((e) => e.id === id)).find((e) => e && e.file && e.file.exists);
  const more = { pictures: arr(a.library).filter((e) => !["audio", "model"].includes(e.kind)).length, files: arr(d.refs.inbox).length };
  const group = (title, rows, plus = null) => (rows.length || plus ? [h("h2", {}, title), rows, plus] : null);
  const cuts = (e) => arr(a.library).filter((x) => x.cut_from && x.cut_from.ref === e.id).length;
  const recording = (e) => { const n = cuts(e); return row(nameOf(`library:${e.id}`), href("assets", `recording:${e.id}`), { plain: true, end: n ? h("span", { class: "st small muted" }, String(n), flag("done", `${n} ${n === 1 ? "line" : "lines"} cut from it`, { drawn: "cut" })) : flag("none", "No line cut from it yet") }); };
  const model3d = (e) => row(nameOf(`library:${e.id}`), href("assets", `library:${e.id}`), { plain: true, end: e.to_make ? flag("none", "No file yet") : pictureThere(e.file) ? null : flag("failed", "Its file is not there any more") });
  const plus = (kind, go) => button(act("add", KINDS[kind].word), { small: true, kind: "ghost", title: `Add a ${kind === "model" ? KINDS[kind].word : KINDS[kind].word.toLowerCase()}`, onClick: go });
  return h("nav", { class: "as-list-p", attrs: { "aria-label": "What this film has" } },
    group(KINDS.cast.plural, arr(a.cast).map(person("cast")), plus("cast", () => addOne("cast"))),
    group(KINDS.location.plural, arr(a.places).map(person("location")), plus("location", () => addOne("location"))),
    group(KINDS.prop.plural, arr(a.props).map(person("prop")), plus("prop", () => addOne("prop"))),
    group(KINDS.voice.plural, spoken.map((v) => row(`${v.name}'s voice`, href("assets", `voice:${v.name}`), { ...(!v.bare && v.voice && v.voice.voice_name ? { sub: v.voice.voice_name } : {}), plain: true, end: v.bare ? flag("none", "No voice yet") : flag("done", "Has a voice or a sound") }))),
    group(KINDS.recording.plural, recordingsOf(a.library).map(recording), plus("recording", () => pickFile("audio", addRecording))),
    group(KINDS.model.plural, arr(a.library).filter((e) => e.kind === "model").map(model3d), plus("model", () => pickFile("model", addModel))),
    group(KINDS.style.plural, style ? [row(style.title, href("assets", "style"), { file: example && example.file, plain: !example })] : [], plus("style", addStyle)),
    group("Also", PAGES.filter(([k]) => k !== "files" || more.files || arr(d.refs.loose).length).map(([k, words]) => row(`${words}${more[k] ? ` (${more[k]})` : ""}`, href("assets", k), { plain: true }))));
}

/** A sound file of somebody speaking, then its own page, where lines are cut from it. */
function addRecording(file) {
  const L = live;
  const stayed = stayer();
  fillWith(file, (path) => ({ op: "recording.add", file: path }), "The recording is here. Choose a line on it.", L.out || h("div", {}), (res) => { setNames(res.names); if (!stayed()) return false; L.ctx.navigate(href("assets", `recording:${res.change.item.slice(8)}`)); return true; });
}

/** A 3D model from this PC, then its own page. */
function addModel(file) {
  const L = live;
  const stayed = stayer();
  fillWith(file, (path) => ({ op: "ref.add", file: path }), "The 3D model is here.", L.out || h("div", {}), (res) => { setNames(res.names); if (!stayed()) return false; L.ctx.navigate(href("assets", res.change.item)); return true; });
}

function recordingPage(e) {
  const L = live;
  const d = L.data;
  const out = h("div", { class: "fm-out" });
  L.out = out;
  L.cutBar = null;
  const view = recordingView(e, { ctx: L.ctx, project: L.project, film: L.film, model: d.model, library: d.assets.library, cast: d.assets.cast, held: d.assets.vocab.picture_lock, out, refresh: () => refresh(true),
    bar: (spec) => { L.cutBar = spec; if (live === L && L.now && L.now.kind === "recording") recordingBar(L.now.e); } });
  takesDrop(view, addRecording);
  return e ? h("div", {}, view, realPictures(`library:${e.id}`, e, "library", "update_recording")) : view;
}

/** The pictures of the real design a thing is from. of: its name in the ledger; x: its row, of the kind whose field it is; update: the act that saves its form. */
const realPictures = (of, x, kind, update) => pictureRefs(formCtx(), { title: fieldOf(kind, "real_refs").label, lede: "Pictures of the real design it is from.", ids: arr(x.real_refs), library: live.data.assets.library, href,
  skip: kind === "library" ? x.id : null, off: x.real ? "" : `Fill in ${fieldOf(kind, "real").label} first, and press ${act(update).words}.`, set: (picture, on) => ({ op: "source.link", of, picture, on }) });

/** The bar of a recording, the same while there is none: every press that needs one is off then. */
function recordingBar(e) {
  const L = live;
  const key = e ? `library:${e.id}` : "library:";
  const x = recordOf(L.ctx, e ? key : "recording:", "Recording updated.");
  const none = e ? "" : "There is no recording yet.";
  const { cut } = (e && L.cutBar) || { cut: { why: none || "Its file is not there any more." } };
  const stays = none || told(e.kept_by || "");
  setRecordBar(x, "update_recording", { state: none, what: "this recording",
    others: [{ label: act("cut_line"), key: "cut", disabled: Boolean(cut.why), title: cut.why || "The line keeps this piece as its recording, and the takes that film it send it. It is not put on the cut.", onClick: cut.go },
      { label: act("add_recording"), onClick: () => pickFile("audio", addRecording) },
      { label: act("delete_recording"), disabled: Boolean(stays), title: stays || undefined,
        onClick: e && removeItem(L.ctx, "recording", key, { op: "ref.remove", id: e.id }, href("assets", "recording"), " The lines cut from it keep their pieces, and its file stays on disk.")[1] }],
    ask: () => (e ? L.ctx.askAi(key, nameOf(key), { title: "this recording", fields: x.F.fields() }) : L.ctx.askAi("project", "The world's conversation", { title: "the recordings", fields: [] })),
    more: [[...activityItem(L.ctx, key, nameOf(key)), none]] });
}

/** One file from this PC. */
function pickFile(kind, take) {
  const input = h("input", { type: "file", accept: ACCEPT_BY_KIND[kind] || ACCEPT, on: { change: () => { if (input.files[0]) take(input.files[0]); } } });
  input.click();
}

// ----------------------------------------------------------------------------- a cast member or a place
/** Where it is used in the film: its shots, the runs that film them and their takes. */
function usedBy(kind, x) {
  const shots = [];
  const jobs = [];
  for (const sc of arr(live.data.model && live.data.model.scenes)) {
    const its = arr(sc.shots).filter((s) => [s.shows[OF[kind].at === "place" ? "location" : OF[kind].list]].flat().includes(x.name));
    shots.push(...its.map((s) => ({ id: s.id, sid: sc.sid })));
    jobs.push(...arr(sc.jobs).filter((j) => arr(j.shots).some((id) => its.some((s) => s.id === id))));
  }
  const e = arr(live.data.assets.library).find((y) => y.path === (pictureOf(kind, x) || {}).path && !y.to_make);
  const old = jobs.filter((j) => { // it sends the picture in use, and its newest version was made with another
    const t = arr(j.takes)[arr(j.takes).length - 1];
    return e && t && arr(t.refs).length && !t.refs.includes(e.id) && arr(j.refs).some((r) => r.ref === e.id);
  });
  return { shots, jobs, old, takes: jobs.flatMap((j) => arr(j.takes).map((t) => ({ job: j.id, n: t.n }))) };
}

const namesOf = (kind) => OF[kind].list; // the library's field for whom a picture shows
/** What a library picture says to be one of theirs. */
const belongs = (kind, x) => ({ tags: [OF[kind].role], [namesOf(kind)]: [x.name], ...(x.look && !isFirst(x) ? { guise: lookKey(kind, x) } : {}) });
const entryOf = (id) => arr(live.data.assets.library).find((e) => e.id === id) || null;
/** The library entry of the picture in use, and all its pictures in the server's order (pictures.of): the one in use first, those still to be made last. */
const entryInUse = (kind, x) => (x.in_use ? entryOf(x.in_use) : null);
const picturesOf = (kind, x) => arr(x.pictures).map(entryOf).filter(Boolean);

/** The page of the one character, place or prop a picture shows. */
function ownerHref(e) {
  const its = SUBJECTS.flatMap((k) => arr(e[OF[k].list]).map((name) => hrefFor(k, { name })));
  return e.kind !== "image" || its.length !== 1 ? null : its[0];
}

const removePicture = (e, to) => removeItem(live.ctx, "picture", `library:${e.id}`, { op: "ref.remove", id: e.id }, to, e.to_make ? "" : " Its file stays on disk.");
const newVersion = (e) => [act("make_version"), () => openNewLook(formCtx(), `library:${e.id}`, nameOf(`library:${e.id}`), e.file, { href })];

/** A look of somebody by its name in the ledger, the first one too: cast:Vera/g01. */
const lookOf = (kind, x) => `${kind}:${x.name}/${(x.look || arr(x.guises)[0]).id}`;
/** What the server says of a look's presses that it would refuse now (guise.facts), "" for one it would take: closed (another picture in use),
    keeps (its picture in use taken off), stays (the look deleted). */
const lookSays = (x, what) => told((x.look || arr(x.guises)[0] || {})[what] || "");

/** One picture among those of a character, a place or a prop: what it is, and the same presses on each. One still to be made is made on its own page. Taken off, it stays in the library. */
function pictureCard(kind, x, e) {
  const key = `library:${e.id}`;
  const file = e.to_make ? null : e.file;
  const there = pictureThere(file);
  const used = e === entryInUse(kind, x);
  const offered = e.to_make ? arr(e.takes).filter((c) => !c.removed && c.file && c.file.exists) : [];
  const shown = there ? file : (offered[0] || {}).file;
  const open = () => live.ctx.navigate(href("assets", key));
  const gone = there ? "" : offered.length ? "Open it and choose one of its pictures first." : e.to_make ? "It is not made yet." : "Its file is not there any more.";
  const no = used ? "It is in use already." : gone || lookSays(x, "closed");
  const off = used ? lookSays(x, "keeps") : "";
  return h("figure", { class: `pic-card${used && there ? " used" : ""}`, dataset: { item: key } },
    h("button", { type: "button", class: "pic-open", title: e.about || "", attrs: { "aria-label": `Open ${nameOf(key)}` }, on: { click: open } },
      shown ? h("img", { src: shown.url, alt: nameOf(key), loading: "lazy" }) : h("span", { class: "pic-blank" }, flag("none", e.to_make ? "Not made yet" : "Its file is not there any more", { drawn: "picture", alone: false }))),
    h("figcaption", {}, used ? flag("done", "In use") : there ? null : mark(key, true), h("span", {}, nameOf(key))),
    used ? h("p", { class: "small muted" }, sentWords(e)) : null,
    h("div", { class: "row wrap" }, button(act("open"), { small: true, onClick: open }),
      button(act("use"), { small: true, disabled: Boolean(no), title: no || undefined, onClick: () => putPicture(kind, x, e.id) }),
      button(act("remove_picture"), { small: true, disabled: Boolean(off), title: off || `Takes it off ${x.name}. It stays in the library.`, onClick: () => takeOff(kind, x, e) }),
      moreMenu(nameOf(key), [[...newVersion(e), gone], [...reviewItem(live.ctx, key, nameOf(key)), gone], [...describeItem(live.ctx, "library", e.id), gone]])));
}

/** A picture is no longer one of theirs. */
async function takeOff(kind, x, e) {
  const L = live;
  const res = await attempt(() => api.set(L.project, { op: "guise.picture.remove", of: lookOf(kind, x), picture: e.id }));
  if (!res) return;
  afterSave(L.ctx, res, `${nameOf(`library:${e.id}`)} is taken off ${x.name}. It stays in the library.`);
  if (L.ctx.refreshAll) await L.ctx.refreshAll().catch(() => {});
}

const lookOpen = new Map(); // which look of somebody the page shows, while the desk is open
const asOpen = (kind, x) => inLook(x, lookOpen.get(`${live.project}/${keyOf(kind, x)}`), kindWord(kind));

/** Show another look of somebody; without an id, the newest, which was just added. */
const showLook = (kind, x) => async (gid) => {
  const L = live;
  if (!gid) await L.ctx.refreshAll();
  if (live !== L) return;
  const now = arr(L.data.assets[OF[kind].assets]).find((y) => y.name === x.name);
  lookOpen.set(`${L.project}/${keyOf(kind, x)}`, gid || (now && now.guises[now.guises.length - 1].id));
  render(true);
};

const wordOf = (kind) => KINDS[kind].word.toLowerCase();
/** What the page of a character, a place or a prop saves: the thing's own words, or those of the further look that is open. {key: whose words they are, by its id}. */
const personKey = (kind, x) => `${kind}#${x.id || x.name}${isFirst(x) ? "" : `/${x.look.id}`}`;
const personRecord = (kind, x) => recordOf(live.ctx, personKey(kind, x), `${KINDS[isFirst(x) ? kind : "guise"].word} updated.`);

function personForm(kind, x) {
  const L = live;
  const item = personKey(kind, x);
  const record = personRecord(kind, x);
  if (!isFirst(x)) {
    const set = (key) => (v) => ({ op: "guise.set", of: lookKey(kind, x), [key]: v });
    return h("div", {}, plainHead(x.look.name, "guise:"),
      props(L.ctx, lookKey(kind, x), recordRows(L.ctx, record, item, "guise", [nameRow(x.look.name, set("name")), { key: "about", kind: "area", value: x.look.about, body: set("about") }])));
  }
  const row = (key, k, more = {}) => ({ key, kind: k, value: x[key], by: (x.made || {})[key], body: (v) => ({ op: `${kind}.set`, name: x.name, [key]: v }), ...more });
  const rows = [nameRow(x.name, (to) => ({ op: `${kind}.rename`, name: x.name, to })), row("about", "area"),
    ...(kind === "cast" ? [row("height", "text"), row("colour", "text", { placeholder: "In a guide, like red" }), row("lora", "text")] : []),
    row("real", "text", { placeholder: "Game, book or film, if any" })];
  return h("div", {}, plainHead(x.name, keyOf(kind, x)), props(L.ctx, keyOf(kind, x), recordRows(L.ctx, record, item, kind, rows)), whoKey(rows.some((r) => r.by === "ai")));
}

const fixedChips = (ids, preset, title) => [...arr(ids).map((id) => { const k = arr(live.data.assets.locks).find((y) => y.id === id); return [k ? k.title || LOCK_WORDS[k.kind] || k.kind : id, () => goTo(`lock:${id}`), k ? k.text : ""]; }),
  [act("add"), () => openLockForm(formCtx(), null, preset), title]].map(chip);

function personView(kind, x) {
  const a = live.data.assets;
  const file = pictureOf(kind, x);
  const entry = entryInUse(kind, x);
  const out = h("div", { class: "fm-out" });
  live.out = out;
  const closed = pictureThere(file) ? "" : lookSays(x, "closed");
  const generate = button(act("generate_picture"), { small: true, onClick: () => addPicture(kind, x, out) });
  live.waiting.push(holdPresses([[generate, "", "Say what it shows and what makes it. The one in use stays until you choose another."]]));
  const its = picturesOf(kind, x);
  const pictures = h("div", {}, h("h2", {}, KINDS.library.plural, its.length > 1 ? h("span", { class: "muted small" }, ` ${its.length}`) : null), out,
    file && !file.exists ? h("p", { class: "small" }, `Its file ${file.name} is not there any more. `) : null,
    h("div", { class: "pic-cards" }, its.map((e) => pictureCard(kind, x, e))),
    h("div", { class: "row wrap" }, generate,
      button(act("attach_picture"), { small: true, disabled: Boolean(closed), title: closed || "Your own file. You can also drop it here.", onClick: () => pickFile("image", (f) => ownPicture(kind, x, f, out)) })));
  if (!closed) takesDrop(pictures, (f) => ownPicture(kind, x, f, out));

  const u = usedBy(kind, x);
  const style = entry && entry.made && entry.made.style;
  const scenes = arr(x.look && x.look.scenes);
  const about = isFirst(x) ? [links([LINKS.cast.shot, refList(u.shots.map((s) => `shot:${s.id}`), (k) => `${href("storyboard", (known(k) || {}).scene)}/${encodeURIComponent(k.slice(5))}`), "no shot yet"],
    [LINKS.cast.job, refList(u.jobs.map((j) => `job:${j.id}`), (k) => href("shoot", k.slice(4)))],
    [LINKS.cast.take, refList(u.takes.map((t) => `take:${t.job}/${t.n}`), (k) => href("shoot", k.slice(5).split("/")[0]) + `/${k.split("/").pop()}`)],
    [LINKS.cast.style, [style ? [sign("style", style), href("assets", "style")] : null]],
    [LINKS.cast.world, [x.real ? [sign("world", x.real), () => live.ctx.navigate(`${stepHref(live.project)}/sources`)] : null]]),
  kind === "cast" ? [h("h2", {}, KINDS.voice.word), h("div", { class: "row wrap" }, chip([voiceWords(x), href("assets", `voice:${x.name}`)]))] : null,
  h("h2", { title: fieldOf(kind, "locks").help }, fieldOf(kind, "locks").label), h("div", { class: "row wrap" }, fixedChips(x.locks, { kind: OF[kind].lock, owner: x.name }, "Exact words that every prompt it is in should carry")),
  realPictures(keyOf(kind, x), x, kind, `update_${wordOf(kind)}`), leftWords(kind, x)]
    : [h("h2", {}, KINDS.scene.plural), scenes.length ? h("div", { class: "row wrap" }, refList(scenes.map((s) => `scene:${s}`), (k) => href("storyboard", k.slice(6)))) : h("p", { class: "muted" }, "No scene has it yet. Choose it on a scene's page.")];
  return [personForm(kind, x), h("div", {}, looksBlock(live.ctx, kind, x, showLook(kind, x)), pictures, about)];
}

/** "Script", "Shot plan, Scene 1. The Fitting": where a mention stands. */
function standsIn(m) {
  const scene = /^rung:([^/]+)/.exec(m.item);
  const at = scene ? titleOf(`scene:${scene[1]}`) : m.item.startsWith("film:") ? "" : placed(m.item);
  return [KINDS[m.what] && KINDS[m.what].word, at].filter(Boolean).join(", ");
}

const sortMessage = (kind, x) => `${x.name} was called ${arr(x.was).join(", then ")}. See where that word still stands as a plain word (fp ${kind} mentions "${x.name}"), decide for each place from what the sentence says whether it is ${x.name} or anyone, and settle those that are ${x.name} (fp ${kind} settle "${x.name}" ID,ID,...). Leave the rest as they are, change no other word, and tell me how many you settled and which you were unsure of.`;

/** Where the word of an earlier name still stands as a plain word, each with the press that says it is this one. */
function leftWords(kind, x) {
  const its = arr(x.mentions);
  if (!its.length) return null;
  const words = [...new Set(its.map((m) => m.word.toLowerCase()))];
  return h("details", { class: "fold-p" }, h("summary", {}, `${words.map((w) => `“${w}”`).join(" and ")} is still written in ${its.length} ${its.length === 1 ? "place" : "places"}`),
    h("p", { class: "small muted" }, `There it may be anyone, so it was left as it is. Press the ones that are ${x.name}.`),
    its.length > 3 ? h("p", {}, button(byAi(act("sort_names")), { small: true, title: `${ai()} reads each place and says ${x.name} where it is ${x.name}`, onClick: () => live.ctx.discuss(keyOf(kind, x), x.name, { mode: "do", send: true, text: sortMessage(kind, x) }) })) : null,
    its.map((m) => h("div", { class: "left-word" }, h("p", {}, m.line, h("br"), h("span", { class: "muted small" }, standsIn(m))),
      button(act("is_this_one"), { small: true, title: `It says ${x.name} there then`, onClick: async () => {
        const res = await attempt(() => api.set(live.project, { op: `${kind}.settle`, name: x.name, at: m.id }));
        if (!res) return;
        afterSave(live.ctx, res, `It says ${x.name} now.`);
        if (live.ctx.refreshAll) await live.ctx.refreshAll();
      } }))));
}

const voiceWords = (x) => { const v = arr(live.data.assets.voices).find((y) => y.name === x.name); return !v ? "None yet" : v.voice_name || (v.voice && v.voice.exists ? "Its own clip" : v.voice_id ? "Chosen" : "None yet"); };

/** Which runs send a picture, as they stand: "2 runs send it." */
function sentWords(entry) {
  const n = arr(live.data.model && live.data.model.scenes).flatMap((sc) => arr(sc.jobs)).filter((j) => arr(j.refs).some((r) => r.ref === entry.id)).length;
  return n ? `${n} ${n === 1 ? "take sends" : "takes send"} it.` : "No take sends it yet.";
}

const addPicture = (kind, x, out) => openAddPicture(formCtx(), kind, x, { model: live.data.model, inUse: pictureThere(pictureOf(kind, x)), href, upload: () => pickFile("image", (f) => ownPicture(kind, x, f, out)) });

/** After a file joined the pictures of somebody who has one in use: it is there, and one press puts it in use. */
async function pictureAdded(kind, x, res) {
  const L = live;
  setNames(res.names);
  await refresh(true);
  if (live !== L) return;
  const e = arr(L.data.assets.library).find((y) => res.change && `library:${y.id}` === res.change.item);
  const card = e && [...document.querySelectorAll(".pic-card")].find((c) => c.dataset.item === `library:${e.id}`);
  if (card) card.scrollIntoView({ block: "nearest" });
  note([h("b", {}, `${x.name} has one more picture. `), "The one in use stays."],
    [e && x.state !== "locked" ? button(act("use"), { small: true, onClick: () => putPicture(kind, x, e.id) }) : null, res.change ? undoButton(L.ctx, res.change.n, () => refresh(true)) : null]);
  L.ctx.refreshProject().catch(() => {});
}

/** Another picture of the library in the place of the one in use. */
async function putPicture(kind, x, id) {
  const res = await attempt(() => api.set(live.project, { op: "guise.set", of: lookOf(kind, x), picture: id }));
  if (res) await pictureSaved(kind, x, res);
}

/** After another picture took the place of the one in use: what shows the old one, and the choice of what to make again. */
async function pictureSaved(kind, x, res) {
  const L = live;
  setNames(res.names);
  await refresh(true);
  if (live !== L) return;
  const u = usedBy(kind, x);
  const n = u.old.length;
  note([h("b", {}, `${x.name}'s new picture is in use. `), n ? `${n === 1 ? "One take sends it now, and its" : `${n} takes send it now, and their`} versions show the earlier one.` : ""],
    [...u.old.slice(0, 3).map((j) => h("a", { class: "btn small", href: href("shoot", j.id), title: "Opens the take. You generate its video there." }, face(act("open", placed(`job:${j.id}`))))),
      res.change ? undoButton(L.ctx, res.change.n, () => refresh(true)) : null]);
  L.ctx.refreshProject().catch(() => {});
}

/** The takes with versions that show the old picture: each can wait in the queue for the director's start. */
function openRedo(x, jobs) {
  const L = live;
  const m = modal({ title: act("choose_redo").words, body: [
    h("p", { class: "muted" }, `These versions show ${x.name} as before. A take you queue sends the new picture when its turn comes, while the queue is on; one that costs money asks you to confirm its price first.`),
    jobs.map((j) => {
      const row = h("div", { class: "fl-row" }, h("div", { class: "fl-row-text" }, h("b", {}, placed(`job:${j.id}`)), h("span", { class: "muted" }, `${arr(j.takes).length} ${arr(j.takes).length === 1 ? "version" : "versions"}`)),
        h("div", { class: "fl-row-acts" }, h("a", { class: "btn small ghost", href: href("shoot", j.id), on: { click: () => m.close() } }, face(act("open_take"))),
          queueButton(L.ctx, L.project, j.id, (d) => { if (d) row.lastChild.replaceChildren(h("span", { class: "muted" }, "In the queue")); }, act("queue_take"))));
      return row;
    })], actions: [{ label: act("done"), kind: "primary" }] });
}

/** A field that Ask AI is given and that is no control of the page. */
const stated = (label, value) => ({ key: label, label, value: String(value || ""), saved: String(value || ""), changed: false });

function personBar(kind, x) {
  const L = live;
  const key = keyOf(kind, x);
  const there = pictureThere(pictureOf(kind, x));
  const locked = x.state === "locked";
  const record = personRecord(kind, x);
  const { old } = usedBy(kind, x);
  const entry = entryInUse(kind, x);
  const again = () => { if (live === L && L.now && L.now.x && keyOf(L.now.kind, L.now.x) === key) personBar(kind, asOpen(kind, L.now.x)); };
  const update = isFirst(x) ? `update_${wordOf(kind)}` : "update_look";
  const wait = record.F.dirty() ? saveFirst(update) : "";
  for (const hold of L.waiting) hold(wait);
  const locks = (own) => lockItems(L.ctx, x, key, { op: `${kind}.state`, name: x.name }, own ? "" : "It has no picture yet.");
  const seen = [stated("Picture in use", !there ? "none yet" : entry ? nameOf(`library:${entry.id}`) : "yes"), stated("Locked", locked ? "yes" : "no")];
  const behind = there && old.length ? ["The newest version of ", old.length === 1 ? h("a", { href: href("shoot", old[0].id) }, placed(`job:${old[0].id}`)) : `${old.length} takes`, " was made with an earlier picture."] : null;
  const redo = [act("choose_redo"), () => openRedo(x, old), behind ? "" : "No version was made with an earlier picture."];
  if (!isFirst(x)) {
    const g = x.look;
    const stays = lookSays(x, "stays");
    return void barOf(record, update, { again,
      state: h("span", {}, `A look of ${x.name}. `, behind || (there ? null : "It has no picture yet: a scene that has it is told in words.")), what: g.name,
      others: [{ label: act("add_look"), onClick: () => openLookAdd(L.ctx, kind, x, () => showLook(kind, x)(null)) },
        { label: act("delete_look"), disabled: Boolean(stays), title: stays || undefined, onClick: removeItem(L.ctx, "look", g.name, { op: "guise.remove", of: lookKey(kind, x) }, null, " A scene that had it has the first one.")[1] }],
      ask: () => L.ctx.askAi(key, x.name, { title: "this look", fields: [stated("Look of", x.name), ...record.F.fields(), ...seen] }),
      more: [redo, ...locks(pictureThere(arr(x.guises)[0].file)), activityItem(L.ctx, key, x.name)],
    });
  }
  const stays = staysWhy(x);
  barOf(record, update, { again,
    state: h("span", {}, locked ? "Locked. Its picture cannot change until you unlock it. " : "", behind || (there ? null : x.about ? "No picture yet." : "Nothing is written about it yet.")), what: x.name,
    others: [{ label: act(`add_${wordOf(kind)}`), onClick: () => addOne(kind) },
      { label: act(`delete_${wordOf(kind)}`), disabled: Boolean(stays), title: stays || undefined, onClick: removeItem(L.ctx, wordOf(kind), key, { op: `${kind}.remove`, name: x.name }, href("assets"))[1] }],
    ask: () => L.ctx.askAi(key, x.name, { title: `this ${wordOf(kind)}`, fields: [...record.F.fields(), ...seen] }),
    more: [...draftItems(kind, x, wait), redo, ...locks(there),
      activityItem(L.ctx, key, x.name), [...copyItem(L.ctx, { op: `${kind}.copy`, name: x.name }, (name) => hrefFor(kind, { name })), wait]],
  });
}

// ----------------------------------------------------------------------------- a voice
function voiceView(name) {
  const d = live.data;
  const v = arr(d.assets.voices).find((x) => x.name === name) || null;
  const clip = v && v.voice && v.voice.exists && v.voice.url ? v.voice : null;
  const parts = arr(d.model && d.model.scenes).filter((sc) => (!live.film || !sc.film || sc.film === live.film) && [...arr(sc.lines), ...arr(sc.script_lines)].some((ln) => ln.who === name)).map((sc) => {
    const p = linesPart(live.ctx, titleOf(`scene:${sc.sid}`), name);
    live.parts.push(() => p.load(sc.sid));
    return p.el;
  });
  const out = h("div", { class: "fm-out" });
  live.out = out;
  const set = (key) => (value) => ({ op: "cast.set", name, [key]: value });
  const none = v ? "" : NOT_CAST;
  const left = h("div", {}, plainHead(`${name}'s voice`, `voice:${name}`),
    v ? props(live.ctx, `cast:${name}`, recordRows(live.ctx, voiceRecord(name), `voice#${v.id || name}`, "voice", [
      { key: "voice_name", kind: "text", value: v.voice_name, placeholder: "The name of its voice there", body: set("voice_name") },
      { key: "voice_id", kind: "text", value: v.voice_id, body: set("voice_id") }])) : h("p", { class: "muted" }, "It is nobody in the cast, so its lines take a sound of their own."), out);
  const closed = none || told(v.closed || ""); // its lock holds the clip
  const noClip = none || (v.voice ? closed : "It has no clip.");
  const right = h("div", {},
    links([LINKS.voice.cast, [v ? ref(`cast:${name}`, href("assets", `cast:${name}`)) : null]], [LINKS.voice.line, parts.length ? [[sign("lines", `${(speakers(d).find((x) => x.name === name) || {}).lines} lines`), () => live.main.querySelector(".ln").scrollIntoView()]] : [], "no line yet"]),
    h("h2", { title: fieldOf("voice", "voice").help }, fieldOf("voice", "voice").label),
    clip ? h("audio", { src: clip.url, controls: true, preload: "none", attrs: { "aria-label": `${name}'s voice clip` } }) : h("p", { class: "muted" }, v && v.voice ? "Its file is not there any more." : "None. A short recording that shows how the voice sounds."),
    h("div", { class: "row wrap" }, button(act("attach"), { small: true, disabled: Boolean(closed), title: closed || "Your own sound file, in the place of the one there", onClick: () => pickFile("audio", (f) => fillWith(f, (path) => ({ op: "cast.set", name, voice: path }), `${name}'s voice clip is attached.`, out)) }),
      button(act("detach"), { small: true, kind: "ghost", disabled: Boolean(noClip), title: noClip || "Takes the clip off this voice. Its file stays on disk.", onClick: () => dropClip(name) })),
    v ? [h("h2", { title: fieldOf("voice", "locks").help }, fieldOf("voice", "locks").label), h("div", { class: "row wrap" }, fixedChips(v.locks, { kind: "voice", owner: name }, "How it speaks, in exact words every prompt should carry"))] : null,
    h("h2", {}, KINDS.line.plural), parts.length ? [h("p", { class: "muted" }, "What it says in this film. Copy the words into ElevenLabs, then drop the file you get on its line."), parts] : h("p", { class: "muted" }, "It says nothing in this film yet."));
  return [left, right];
}

const NOT_CAST = "It is nobody in the cast, so it has no voice of its own.";
const voiceRecord = (name) => recordOf(live.ctx, `voice#${(arr(live.data.assets.voices).find((x) => x.name === name) || {}).id || name}`, "Voice updated.");

async function dropClip(name) {
  const L = live;
  const res = await attempt(() => api.set(L.project, { op: "cast.set", name, voice: "" }));
  if (!res) return;
  afterSave(L.ctx, res, `The clip is taken off ${name}'s voice. Its file stays on disk.`);
  if (L.ctx.refreshAll) await L.ctx.refreshAll().catch(() => {});
}

function voiceBar(name) {
  const L = live;
  const v = arr(L.data.assets.voices).find((x) => x.name === name);
  const s = speakers(L.data).find((x) => x.name === name);
  const record = voiceRecord(name);
  const none = v ? "" : NOT_CAST;
  setRecordBar(record, "update_voice", { state: s && s.bare ? `${s.bare} ${s.bare === 1 ? "line has" : "lines have"} no voice and no sound yet.` : s && s.lines ? "Every line has a voice or a sound." : "",
    others: [{ label: act("choose_voice"), disabled: Boolean(none), title: none || "From the voices on your ElevenLabs account", onClick: () => openVoiceForm(formCtx(), name) }],
    ask: () => (v ? L.ctx.askAi(`cast:${name}`, name, { title: `${name}'s voice`, fields: [...record.F.fields(), stated(fieldOf("voice", "voice").label, v.voice ? "yes" : "none")] }) : L.ctx.askAi("project", "The world's conversation", { title: `${name}'s voice`, fields: [] })),
    what: `${name}'s voice`, more: [[...activityItem(L.ctx, `cast:${name}`, name), none]] });
}

// ----------------------------------------------------------------------------- one picture of the library
/** Every property of a picture or a file, one form. What one that is made cannot have changed stands there in words. */
function libraryForm(e, x) {
  const { model, assets } = live.data;
  const key = `library:${e.id}`;
  const its = known(key) || {};
  const set = (name) => (v) => ({ op: "ref.set", id: e.id, [name]: v });
  const said = (name, words) => ({ key: name, node: h("div", { class: "row wrap props-say muted" }, words) });
  const made = e.made || {};
  const image = e.kind === "image";
  const rows = [nameRow(its.own ? its.name : "", set("name"), its.name || "Give it a name"),
    { key: "about", kind: "area", value: e.about, by: (e.made_by || {}).about, body: set("about") },
    { key: "tags", kind: "text", value: arr(e.tags).filter((t) => !ofShot(t)).join(", "), body: (v) => ({ op: "ref.set", id: e.id, tags: [...v.split(",").map((t) => t.trim()).filter(Boolean), ...arr(e.tags).filter(ofShot)] }) },
    ...makerRows(e, model),
    image ? recipeRow(e, assets.looks) || said("look", e.to_make ? "Only a picture made on this PC from words has one" : made.look ? made.look.title || made.look.id : "None on record") : null,
    image ? (e.to_make && e.style ? styleRow(e, assets.styles) : said("style", made.style || "None on record")) : null,
    { key: "prompt", kind: "area", value: e.prompt, body: set("prompt") },
    { key: "surface", kind: "text", value: e.surface, placeholder: "Where it was made, like the Gemini app", body: set("surface") },
    { key: "uses", kind: "num", value: e.uses, body: set("uses"), parse: (v) => { if (v !== "" && !/^\d+$/.test(v)) throw new Error("Give a whole number."); return v === "" ? "" : Number(v); } },
    { key: "real", kind: "text", value: e.real, body: set("real") }].map((r) => (r && e.state === "locked" && assets.vocab.picture_lock.includes(r.key) ? { ...r, off: LOCKED } : r));
  return h("div", {}, plainHead(titleOf(key), key), props(live.ctx, key, rows, x.F), whoKey((e.made_by || {}).about === "ai"),
    e.to_make ? wantedFacts(e, model) : null);
}

/** Whom, where and what a picture shows, and the scenes it is for: each goes on and off at once, and stays in the world. */
function shownBlock(e) {
  const L = live;
  const a = L.data.assets;
  const scenes = arr(L.data.model && L.data.model.scenes);
  const kinds = [...SUBJECTS.map((k) => ({ k, field: OF[k].list, all: arr(a[OF[k].assets]).map((x) => x.name), to: (n) => hrefFor(k, { name: n }) })),
    { k: "scene", field: "scenes", all: scenes.map((sc) => sc.sid), to: (n) => href("storyboard", n) }];
  const words = (k, n) => (k === "scene" ? titleOf(`scene:${n}`) : n);
  const rowOf = (k, n) => arr(a[OF[k].assets]).find((y) => y.name === n);
  const put = async (body, said) => {
    const res = await attempt(() => api.set(L.project, body));
    if (res) afterSave(L.ctx, res, said);
    await L.ctx.refreshAll().catch(() => {});
  };
  const pick = () => {
    const ctx = formCtx();
    ctx.dialogOpened();
    const m = modal({ title: `${act("attach").words}: what it shows`, onClose: ctx.dialogClosed, actions: [{ label: act("cancel"), kind: "ghost" }],
      body: kinds.map(({ k, field, all }) => {
        const free = all.filter((n) => !arr(e[field]).includes(n));
        return free.length ? [h("h3", {}, KINDS[k].plural), h("div", { class: "row wrap" }, free.map((n) => h("button", { type: "button", class: "chip", dataset: { pick: `${k}:${n}` }, on: { click: () => { m.close(); put({ op: "ref.link", id: e.id, kind: k, name: n, on: true }, `Attached: ${words(k, n)}.`); } } }, words(k, n))))] : null;
      }) });
  };
  /** Why it cannot be the picture of that one now, "" when it can. */
  const notIts = (k, n) => {
    const x = rowOf(k, n);
    return e.kind !== "image" ? "It is not a picture." : e.to_make ? "It is not made yet." : !pictureThere(e.file) ? "Its file is not there any more." : !x ? `${n} is not there any more.` : (pictureOf(k, x) || {}).path === e.path ? `It is ${n}'s picture now.` : lookSays(x, "closed");
  };
  /** Taken off somebody here is what Remove Picture on their page is: it is none of theirs any more, in no look. */
  const off = (k, n) => put(k === "scene" || !rowOf(k, n) ? { op: "ref.link", id: e.id, kind: k, name: n, on: false } : { op: "guise.picture.remove", of: `${k}:${n}`, picture: e.id }, `${nameOf(`library:${e.id}`)} is taken off ${words(k, n)}. It stays in the library.`);
  const keeps = (k, n) => (k === "scene" ? "" : told((arr((rowOf(k, n) || {}).guises).find((g) => g.in_use === e.id && g.keeps) || {}).keeps || ""));
  const rows = kinds.flatMap(({ k, field, to }) => arr(e[field]).map((n) => {
    const no = k === "scene" ? "" : notIts(k, n);
    const its = k === "scene" ? null : pictureOf(k, rowOf(k, n) || {});
    const held = keeps(k, n);
    return h("li", { class: "as-used" }, pictureThere(its) ? h("a", { class: "tk-thumb", href: to(n), title: "Opens its page" }, h("img", { src: its.url, alt: "", loading: "lazy" })) : h("span", {}),
      h("div", { class: "tk-ref" }, ref(`${k}:${n}`, to(n)), no && no === `It is ${n}'s picture now.` ? h("span", { class: "small muted" }, no) : null,
      h("div", { class: "row wrap" }, k === "scene" ? null : button(act("use_as_picture"), { small: true, disabled: Boolean(no), title: no || `${n} then has this picture. The one there now stays.`, onClick: () => putPicture(k, rowOf(k, n), e.id) }),
        button(act("detach"), { small: true, kind: "ghost", disabled: Boolean(held), title: held || `Takes it off ${words(k, n)}. It stays in the library.`, onClick: () => off(k, n) }))));
  }));
  const free = kinds.some(({ field, all }) => all.some((n) => !arr(e[field]).includes(n)));
  const why = free ? "" : "There is nothing else in the world to attach.";
  return h("div", { dataset: { refs: "shows" } }, h("h2", {}, LINKS.library.cast), rows.length ? h("ul", { class: "tk-refs" }, rows) : h("p", { class: "muted" }, "Nobody and nothing of the world is attached."),
    h("div", { class: "row wrap" }, button(act("attach"), { small: true, disabled: Boolean(why), title: why, onClick: pick })));
}

const libraryRecord = (e) => recordOf(live.ctx, `library:${e.id}`, "Picture updated.");

const modelRecord = (e) => recordOf(live.ctx, `library:${e.id}`, "3D model updated.");

/** A 3D model has no picture here, and no picture or video model is given it: its file is named, and where it is used. */
function modelView(e) {
  const L = live;
  const key = `library:${e.id}`;
  const its = known(key) || {};
  const set = (name) => (v) => ({ op: "ref.set", id: e.id, [name]: v });
  const out = h("div", { class: "fm-out" });
  L.out = out;
  const there = !e.to_make && pictureThere(e.file);
  const has = e.to_make ? "" : `It has its file. ${act("add_model").words} takes another one.`;
  const file = h("div", {},
    h("div", { class: "pic-none" }, h("p", {}, KINDS.model.word), h("p", { class: "small" }, there ? `${e.file.name}, ${fmt.bytes(e.file.bytes)}` : e.to_make ? "No file yet. Drop its .glb file here." : "Its file is not there any more.")),
    out, h("div", { class: "row wrap" }, button(act("attach"), { small: true, disabled: Boolean(has), title: has || "Its .glb file, in its place", onClick: () => pickFile("model", (f) => ownFill(e, f, out)) })),
    h("p", { class: "muted" }, "It is used on the 3D Blockout page."));
  if (e.to_make) takesDrop(file, (f) => ownFill(e, f, out));
  return [h("div", {}, plainHead(titleOf(key), key), props(L.ctx, key, [nameRow(its.own ? its.name : "", set("name"), its.name || "Give it a name"),
    { key: "about", kind: "area", value: e.about, by: (e.made_by || {}).about, body: set("about") },
    { key: "tags", kind: "text", value: arr(e.tags).join(", "), body: (v) => ({ op: "ref.set", id: e.id, tags: v.split(",").map((t) => t.trim()).filter(Boolean) }) }], modelRecord(e).F),
  whoKey((e.made_by || {}).about === "ai")), file];
}

function modelBar(e) {
  const L = live;
  const key = `library:${e.id}`;
  const name = nameOf(key);
  const x = modelRecord(e);
  const stays = told(e.kept_by || "");
  setRecordBar(x, "update_model", { state: e.to_make ? "No file yet." : pictureThere(e.file) ? "" : "Its file is not there any more.", what: "this 3D model",
    others: [{ label: act("add_model"), onClick: () => pickFile("model", addModel) },
      { label: act("delete_model"), disabled: Boolean(stays), title: stays || undefined, onClick: removeItem(L.ctx, KINDS.model.word, key, { op: "ref.remove", id: e.id }, href("assets", "pictures"), e.to_make ? "" : " Its file stays on disk.")[1] }],
    ask: () => L.ctx.askAi(key, name, { title: "this 3D model", fields: x.F.fields() }), more: [activityItem(L.ctx, key, name)] });
}

function libraryView(e) {
  const L = live;
  const { model, assets } = L.data;
  const file = e.file || { exists: false, kind: e.kind, name: e.path || "", path: e.path };
  const out = h("div", { class: "fm-out" });
  L.out = out;
  const there = !e.to_make && file.exists;
  const key = `library:${e.id}`;
  const has = e.to_make ? (e.kind === "text" ? NO_TEXT : "") : `It has its file. ${act("add_picture").words} takes another one.`;
  const offered = choices(formCtx(), e, { model });
  const made = e.made ? madeBlock(formCtx(), e, { href, model }) : null;
  L.waiting.push(...[offered, made].filter(Boolean).map((x) => x.hold));
  const picture = h("div", {},
    there && file.kind === "image" ? h("img", { class: "pic-big", src: file.url, alt: nameOf(key), on: { click: () => openFile(file, L.project) } })
      : there && file.kind === "video" ? h("video", { class: "pic-big", src: file.url, controls: true, preload: "metadata" })
        : there && file.kind === "audio" ? h("audio", { src: file.url, controls: true })
          : there ? button(act("open"), { onClick: () => openFile(file, L.project) })
            : h("div", { class: "pic-none" }, h("p", {}, e.to_make ? "Not made yet." : "Its file is not there any more."), e.to_make ? h("p", { class: "small" }, "Generate it, or drop your own file here.") : null),
    out, h("div", { class: "row wrap" }, button(act("attach_picture"), { small: true, disabled: Boolean(has), title: has || "Your own file, in its place", onClick: () => pickFile(e.kind, (f) => ownFill(e, f, out)) })),
    offered);
  if (e.to_make && !has) takesDrop(picture, (f) => ownFill(e, f, out));
  const reports = reportsBlock(L.ctx, key);
  L.parts.push(() => reports.reload());
  const runs = refList(arr(e.used_by).filter((id) => known(`job:${id}`)).map((id) => `job:${id}`), (k) => href("shoot", k.slice(4)));
  return [libraryForm(e, libraryRecord(e)), h("div", {}, picture, madeFor(formCtx(), e, { href }), newLooks(assets.library, (p) => p.of === key, { href }),
    links([LINKS.library.job, runs, "no take yet"]), shownBlock(e),
    realPictures(key, e, "library", "update_picture"),
    made ? h("details", { class: "fold-p" }, h("summary", {}, "How it was made"), made) : null,
    reports.el)];
}

/** The bar of a picture: the same presses for one that is made and one that is not. */
function libraryBar(e) {
  const L = live;
  const { out } = L;
  const { model, assets } = L.data;
  const x = libraryRecord(e);
  const key = `library:${e.id}`;
  const name = nameOf(key);
  const there = !e.to_make && pictureThere(e.file);
  const image = e.kind === "image";
  const wait = x.F.dirty() ? saveFirst("update_picture") : "";
  const gone = e.to_make ? "It is not made yet." : there ? "" : "Its file is not there any more.";
  const make = e.to_make ? makeWanted(formCtx(), e, { out, model }) : null;
  const no = make ? make.off : !image ? "Only pictures are made here." : gone;
  const made = make ? "" : "It is made already.";
  const words = e.to_make ? e.sent || e.prompt || e.own_words : e.prompt;
  const krea = made || (e.write ? wait : "Only the prompt of a picture made on this PC with Krea is written this way.");
  const stays = told(e.kept_by || "");
  for (const hold of L.waiting) hold(wait);
  const recipe = lookToSave(formCtx(), e, { href, model, out });
  const offered = arr(e.takes).some((c) => !c.removed && !c.in_use);
  barOf(x, "update_picture", { what: "this picture",
    again: () => { if (live === L && L.now && L.now.kind === "library" && L.now.e.id === e.id) libraryBar(L.now.e); },
    state: e.state === "locked" ? "Locked. Its file and how it was made cannot change until you unlock it." : e.to_make && offered ? h("span", { class: "you" }, "Choose the one to use.") : make ? (make.off && !make.can ? make.off : "Not made yet.") : arr(e.used_by).length ? "Takes send it: they stand beside it." : "No take sends it yet.",
    others: [{ label: act("generate_picture"), key: "generate", disabled: Boolean(no || wait), title: no || wait || (make ? make.title : "A new version: say what is different. This one stays."),
      onClick: make ? make.press({}) : () => openNewLook(formCtx(), key, name, e.file, { href }) },
    { label: act("add_picture"), onClick: () => openWantedAdd(formCtx(), goTo) },
    { label: act("delete_picture"), disabled: Boolean(stays), title: stays || undefined, onClick: removePicture(e, ownerHref(e) || href("assets", "pictures"))[1] }],
    ask: () => L.ctx.askAi(key, name, { title: "this picture", fields: [...x.F.fields(), stated("Made yet", e.to_make ? "no" : "yes"), stated("Shows", [...arr(e.cast), ...arr(e.locations), ...arr(e.props)].join(", "))] }),
    more: [[act("generate_four"), make ? make.press({ n: 4 }) : () => {}, made || no || wait],
      [act("by_hand"), () => prepareByHand(formCtx(), e, { out, model }), made || (!byHand(e) ? "Choose a model that you use by hand first." : !words ? "Write what it shows first." : wait)],
      [act("copy_text"), () => copyWords(words), words ? wait : "It has no prompt."],
      [act("write_ai"), () => askDraft(L.ctx, "krea-prompt", e.id), krea], [act("nine_fields"), () => openKreaPrompt(formCtx(), e), krea],
      [byAi(act("only_style")), () => onlyStyle(formCtx(), e, { styles: assets.styles, out, model }), styleMeant(e) ? wait : "Only for a picture to be made that names a real source and has no source picture."],
      [recipe[0], recipe[1], recipe[2] || wait],
      [...reviewItem(L.ctx, key, name), !image && e.kind !== "video" ? "Only pictures and videos are checked." : gone || wait],
      [...describeItem(L.ctx, "library", e.id), image ? gone || wait : "Only a picture is described."],
      [act("idea_from_clip"), clipItem(L.ctx, act("idea_from_clip").words, e.id)[1], e.kind !== "video" ? "Only from a video." : gone || wait || (L.film ? "" : "Open a film first.")],
      ...lockItems(L.ctx, e, key, { op: "ref.state", id: e.id }, e.to_make ? "It is not made yet." : ""), activityItem(L.ctx, key, name)] });
}

// ----------------------------------------------------------------------------- the other pages
/** What stands on All pictures: the recordings and the 3D models have a list of their own. */
const inPictures = (a) => arr(a.library).filter((e) => e.kind !== "model" && (e.kind !== "audio" || e.to_make));

/** Every picture and clip of the world: what is still to be made, then what is there. */
function picturesView(d) {
  const a = d.assets;
  const lib = inPictures(a);
  const cell = (e) => h("a", { class: "as-cell", href: href("assets", `library:${e.id}`), title: e.about || "" },
    !e.to_make && e.file && e.file.exists && e.file.kind === "image" ? h("img", { src: e.file.url, alt: "", loading: "lazy" }) : h("span", { class: "as-cell-none" }, e.to_make ? (isIn(`library:${e.id}`, "to_choose") ? mark(`library:${e.id}`, true) : flag("none", "Not made yet", { drawn: "picture" })) : e.kind),
    h("span", {}, nameOf(`library:${e.id}`)), isRough(e) ? h("span", { class: "small muted" }, "Rough still") : null);
  const grid = (list) => h("div", { class: "as-cells" }, list.map(cell));
  const wanted = lib.filter((e) => e.to_make);
  const there = lib.filter((e) => !e.to_make);
  return h("div", {}, plainHead("All pictures", "library:"), wanted.length || arr((a.make_all || {}).make).length ? [h("h2", {}, "Not made yet"), wanted.length ? grid(wanted) : null, allFacts(a.make_all, href)] : null,
    there.length ? [wanted.length ? h("h2", {}, "In the library") : null, grid(there)] : wanted.length ? null : h("p", { class: "muted" }, "None yet."),
    h("details", { class: "fold-p", open: L_open("looks") || live.ctx.item === "section:looks", on: { toggle: (e) => { if (e.target === e.currentTarget && live) live.folds[e.currentTarget.open ? "add" : "delete"]("looks"); } } },
      h("summary", {}, "Recipes for pictures made on this PC"), looksSection(formCtx(), arr(a.looks), a.look_use || {}, { href, model: d.model })));
}
const L_open = (key) => live.folds.has(key);

function noneView(d) {
  return h("div", {}, plainHead("Nothing here yet"), h("p", { class: "muted" }, "The cast, the places and the voices your shots need stand here. Each picture is then sent with the takes by itself."), d.draftFrom ? null : h("p", { class: "muted" }, "Write the idea or the script first, or add one by hand with Add."));
}

const WIDE = {
  pictures: picturesView,
  ready: (d) => h("div", {}, plainHead("What each shot has"), readinessSection(d)),
  locks: (d) => h("div", {}, plainHead(KINDS.lock.word, "lock:"), locksSection(d)),
  guides: (d) => h("div", {}, plainHead("Guides"), guidesSection(d)),
  files: (d) => h("div", {}, plainHead("Files dropped in"), inboxSection(d.refs), arr(d.refs.loose).length ? h("details", { class: "fold-p" }, h("summary", {}, `Files nothing uses (${d.refs.loose.length})`), fileGrid(d.refs.loose, { project: live.project })) : null),
  style: (d) => h("div", {}, plainHead(KINDS.style.plural, "style:"), stylesSection(formCtx(), d.assets, { href, model: d.model })),
  none: noneView,
};
const WIDE_NAME = { ...Object.fromEntries(PAGES), style: "Style", none: "Assets" };

function wideBar(kind, d) {
  const a = d.assets;
  const board = (title, fields) => () => live.ctx.askAi("project", "The world's conversation", { title, fields });
  const all = kind === "pictures" ? makeAll(formCtx(), a.make_all, live.film) : null;
  const lib = inPictures(a);
  const wanted = lib.filter((e) => e.to_make);
  const names = (list) => list.map((e) => nameOf(`library:${e.id}`, e.id)).join(", ");
  const shots = arr((a.readiness || {}).films).flatMap((f) => arr(f.scenes)).flatMap((sc) => arr(sc.shots));
  const styleOf = (id) => (arr(a.styles).find((k) => k.id === id) || {}).title || "none";
  const spec = {
    pictures: all && { state: wanted.length ? `${wanted.length} not made yet.` : "", others: [{ label: act("add_picture"), onClick: () => openWantedAdd(formCtx(), goTo) }, { label: act("generate_all"), disabled: Boolean(all.off), title: all.title, onClick: all.onClick }],
      ask: board("all pictures", [stated("Not made yet", names(wanted)), stated("In the library", names(lib.filter((e) => !e.to_make))), stated("Recipes", arr(a.looks).map((k) => k.title).join(", "))]),
      more: [[act("upload"), () => pickFile("image", openOwn)], [act("add_recipe"), addRecipe]] },
    locks: { others: [{ label: act("add_fixed_words"), onClick: addLock }], ask: board("the fixed words", arr(a.locks).map((k) => stated(titleOf(`lock:${k.id}`), k.text))) },
    style: { state: arr(a.styles).length ? "" : "Without a style, pictures are asked for as real photographs.", others: [{ label: act("add_style"), onClick: addStyle }],
      ask: board("the styles", [stated("In use in this world", styleOf((a.style_use || {}).world)), ...arr(a.styles).map((k) => stated(k.title, k.words))]) },
    ready: { ask: board("what each shot has", shots.map((s) => stated(titleOf(`shot:${s.shot}`), [(s.run || {}).ready ? "can run" : "not yet", s.earliest ? `first missing: ${s.earliest.label}` : "nothing missing", ...arr((s.run || {}).unmet).map((w) => say(w))].join("; ")))) },
    guides: { ask: board("the guides", arr(a.guides).flatMap((g) => ["previs", "blockout"].map((k) => [k, (g.rungs || {})[k]]).filter(([, r]) => r && r.needed).map(([k, r]) => stated(`${titleOf(`scene:${g.scene}`)}, ${r.own_job || k}`, r.current ? r.current.v : "no version yet")))) },
    files: { others: [{ label: act("upload"), onClick: () => live.main.querySelector(".lib-drop input").click() }],
      ask: board("the files dropped in", [stated("Files dropped in", arr(d.refs.inbox).map((f) => f.name).join(", ")), stated("Files nothing uses", arr(d.refs.loose).map((f) => f.name).join(", "))]) },
    none: { state: d.draftFrom ? "" : h("span", {}, "There is no idea or script yet. ", h("a", { href: href("idea") }, "Go to Idea")),
      others: [{ label: byAi(act("list_needs")), disabled: !d.draftFrom, title: d.draftFrom ? `${ai()} reads the ${d.draftWord} and lists who and what the film needs` : "There is no idea or script to read yet.", onClick: () => askDraft(live.ctx, "assets-from-script", d.draftFrom) },
        ...SUBJECTS.map((k) => ({ label: act(`add_${wordOf(k)}`), onClick: () => addOne(k) }))] },
  }[kind];
  setBar(spec ? { ...spec, what: WIDE_NAME[kind] } : null);
}

// ----------------------------------------------------------------------------- the page
function render(force) {
  const L = live;
  const d = L.data;
  const now = choiceOf(L);
  L.now = now;
  const is = now.x || (now.kind === "voice" && arr(d.assets.voices).find((v) => v.name === now.name)) || null;
  L.who = is && is.id;
  if (now.moved) { // it has another name since: the address says it too
    carryNote(); // the Undo of the new name stays
    location.replace(href("assets", `${now.item.slice(0, now.item.indexOf(":"))}:${is.name}`));
  }
  L.seen = (L.seen || 0) + (force ? 1 : 0);
  const key = now.x ? keyOf(now.kind, now.x) : now.kind === "library" ? `library:${now.e.id}` : now.kind === "record" ? `${now.of}:${now.e.id}` : now.kind === "voice" ? `voice:${now.name}` : now.kind === "recording" ? `recording:${now.e ? now.e.id : ""}` : now.kind;
  const words = now.x ? now.x.name : now.kind === "library" ? nameOf(`library:${now.e.id}`) : now.kind === "record" ? titleOf(`${now.of}:${now.e.id}`) : now.kind === "voice" ? `${now.name}'s voice` : now.kind === "recording" ? (now.e ? nameOf(`library:${now.e.id}`) : KINDS.recording.plural) : WIDE_NAME[now.kind];
  L.ctx.setFocus({ view: "assets", label: words, thread: now.x || now.kind === "library" || (now.kind === "record" && now.of !== "lock") ? key : now.kind === "recording" && now.e ? `library:${now.e.id}` : now.kind === "voice" && arr(d.assets.voices).some((v) => v.name === now.name) ? `cast:${now.name}` : null });
  const moved = L.key !== key;
  L.key = key;
  redraw(L.main, [key, L.sig, L.seen], () => {
    L.parts = [];
    L.waiting = [];
    L.out = null;
    const cols = now.x ? personView(now.kind, asOpen(now.kind, now.x)) : now.kind === "library" ? (now.e.kind === "model" ? modelView : libraryView)(now.e) : now.kind === "record" ? recordView(now) : now.kind === "voice" ? voiceView(now.name) : now.kind === "recording" ? [recordingPage(now.e)] : [WIDE[now.kind](d)];
    const box = columns(listView(d, now), ...cols);
    if (cols.length === 1) box.className = "cols cl";
    return box;
  });
  for (const go of L.parts.splice(0)) go();
  if (moved) for (const c of [...L.main.querySelectorAll(".col-p")].slice(1)) c.scrollTop = 0;
  if (now.x) personBar(now.kind, asOpen(now.kind, now.x));
  else if (now.kind === "library") (now.e.kind === "model" ? modelBar : libraryBar)(now.e);
  else if (now.kind === "record") recordBar(now);
  else if (now.kind === "voice") voiceBar(now.name);
  else if (now.kind === "recording") recordingBar(now.e);
  else wideBar(now.kind, d);
  markItem();
}

const refsVersion = (item) => /^(rung:([^/]+)\/refs)@(v\d+)$/.exec(item || ""); // rung:s01/refs@v2

/** On a page of several things, the one the address names is marked and brought into view. */
function markItem() {
  const L = live;
  for (const old of L.main.querySelectorAll(".as-marked")) old.classList.remove("as-marked");
  const { item } = L.now;
  const target = item && !L.now.x && !["library", "record"].includes(L.now.kind) ? [...L.main.querySelectorAll("[data-item]")].find((x) => x.dataset.item === item && !item.startsWith("section:")) : null;
  if (!target) return;
  target.classList.add("as-marked");
  if (L.marked !== item) {
    L.marked = item;
    target.scrollIntoView({ block: "center" });
  }
}

export default {
  async mount(el, ctx) {
    const L = {
      el, project: ctx.project, film: ctx.film || null, ctx, data: null, sig: "", chosen: new Map(), cache: new Map(), resolved: new Map(), showAll: new Set(),
      uploading: false, modals: 0, deferred: false, deferForce: false, refreshing: false, again: false, againForce: false,
      report: [], reportHost: null, seq: 0, marked: null, folds: new Set(), parts: [], waiting: [],
    };
    live = L;
    showNamed(L);
    // a file dropped beside a drop zone would make the browser open it and leave the desk
    const carriesFiles = (e) => !!e.dataTransfer && [...(e.dataTransfer.types || [])].includes("Files");
    L.dragGuard = (e) => { if (carriesFiles(e)) e.preventDefault(); };
    document.addEventListener("dragover", L.dragGuard);
    document.addEventListener("drop", L.dragGuard);
    el.classList.add("framed");
    L.main = h("div", { class: "stage" }, h("div", { class: "muted col-p" }, spinner(), " Reading the assets..."));
    el.appendChild(L.main);
    try {
      await refresh(true);
    } catch (e) {
      if (live === L) clear(el).appendChild(h("div", { class: "banner red" }, errorText(e)));
    }
  },

  async update(ctx) {
    if (!live) return;
    const came = ctx.arrival !== live.ctx.arrival;
    live.ctx = ctx;
    if (came) live.marked = null;
    const L = live;
    if (L.data && came && !blocked(L)) render(showNamed(L)); // the chosen thing stands at once; what changed meanwhile follows
    await refresh(false);
  },

  unmount() {
    if (live && live.dragGuard) {
      document.removeEventListener("dragover", live.dragGuard);
      document.removeEventListener("drop", live.dragGuard);
    }
    if (live) live.el.classList.remove("framed");
    live = null;
  },
};
