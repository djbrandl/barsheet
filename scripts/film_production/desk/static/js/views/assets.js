// barsheet: Assets (#/p/<world>/f/<film>/assets[/<item>]). What the shots are made from: a list at the left (the cast, the
// places, the voices, the style), and the chosen thing beside it: its picture, what it is made from and used in, its words.
// Making a new picture and using one's own file stand side by side in the bar. "Also" in the list leads to every picture,
// what each shot has, the words kept the same, the guides and the files dropped in; each address names one of them.

import { api } from "../api.js";
import { h, add, clear, fmt, button, emptyState, errorText, toast, modal, mediaThumb, moreMenu, openFile, fileGrid, spinner, field, attempt } from "../ui.js";
import { versionSelect } from "../picker.js";
import { act, sign, face, relabel, byAi, plain } from "../icons.js";
import { activityItem, toastUndo } from "../activity.js";
import { openSubjectAdd, openCastForm, openLocationForm, openPropForm, openLibraryForm, openLibraryAdd, openLockForm, openWantedAdd, makerOf, routeWords, LOCK_WORDS } from "../forms.js";
import { runOp } from "../form.js";
import { reportsBlock } from "../panels.js";
import { reviewItem } from "../runs.js";
import { clipItem } from "../clipidea.js";
import { describeItem } from "../describe.js";
import { madeBlock, lookToSave, makeBlock, promptBlock, byHand, handButton, looksSection } from "./pictures.js";
import { askDraft } from "../routines.js";
import { stylesSection, openNewStyle, pictureStyle, styleInstead } from "../styles.js";
import { stepHref } from "../nav.js";
import { sourceLine } from "../sources.js";
import { allFacts, makeAll, makeWanted, newLooks, ownWords, handOwn, madeWith, madeFor, choices, openNewLook, openAddPicture } from "../making.js";
import { linesPart } from "./lines.js";
import { recordingView, recordingsOf, choosePiece } from "./recordings.js";
import { queueButton } from "./queue.js";
import { setBar, note, undoButton, afterSave, carryNote } from "../bar.js";
import { removeItem, copyItem, lockItem } from "../things.js";
import { redraw, props, whoKey, nameHead, plainHead, links, chip, refList, columns } from "../thing.js";
import { ref, isIn, stateWords, stateSays, flag, mark, lineHeard, fieldOf } from "../kinds.js";
import { KINDS, LINKS } from "../schema.js";
import { ofShot } from "../newshot.js";
import { inLook, isFirst, lookKey, looksBlock } from "../guises.js";
import { OF, SUBJECTS } from "../subjects.js";
import { titleOf, nameOf, numberOf, known, setNames, say, placed } from "../names.js";
import { ai } from "../models.js";

const ACCEPT = ".png,.jpg,.jpeg,.webp,.gif,.mp4,.webm,.mov,.m4v,.wav,.mp3,.flac,.ogg,.m4a";
const ACCEPT_BY_KIND = { image: ".png,.jpg,.jpeg,.webp", video: ".mp4,.webm,.mov,.m4v", audio: ".wav,.mp3,.flac,.ogg,.m4a" };
const SHOW_FIRST = 60;
const LOCK_ORDER = ["lens", "light", "voice", "behaviour", "other"];
const ROLES = [
  { id: "sheet", label: "Character's picture", who: "Character", fileKind: "image", pool: "cast", has: (c) => !!c.sheet, send: (project, name, path) => api.castAdd(project, { name, sheet: path }) },
  { id: "voice", label: "Character's voice", who: "Character", fileKind: "audio", pool: "cast", has: (c) => !!c.voice, send: (project, name, path) => api.castAdd(project, { name, voice: path }) },
  { id: "plate", label: "Place's picture", who: "Place", fileKind: "image", pool: "locations", has: (l) => !!l.plate, send: (project, name, path) => api.locationAdd(project, { name, plate: path }) },
];
const arr = (x) => (Array.isArray(x) ? x : []);

let live = null;
// live: {el, main, project, film, ctx, now (what is chosen), data: {assets, refs, model}, sig, chosen: Map, cache: Map, resolved: Map, showAll: Set,
//        uploading, modals, deferred, deferForce, refreshing, again, againForce, report: [], reportHost, seq, marked}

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

/** A field whose text outlives a redraw of the page, under `key`, until its row is done with. */
function kept(key, input) {
  const L = live;
  input.value = L.typed.get(key) || "";
  input.addEventListener("input", () => { if (input.value) L.typed.set(key, input.value); else L.typed.delete(key); });
  return input;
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

function facts(pairs) {
  const rows = pairs.filter(([, v]) => v !== null && v !== undefined && v !== "");
  return rows.length ? h("dl", { class: "kv small" }, rows.map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])) : null;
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
      shot.job ? h("a", { class: "small", href: href("shoot", shot.job) }, titleOf(`job:${shot.job}`)) : h("span", { class: "small faint" }, "no run yet")),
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
    fc ? h("p", { class: "muted" }, `${countsLine(fc)}. A run starts with whatever is there.`) : null,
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
/** The row of More that has Claude plan them; none once they are, or with nothing written to plan from. */
const planItem = (kind, x) => (x.about && x.state !== "locked" && !planned(kind, x) ? [act("write_ai", `Have ${ai()} plan its pictures`), () => askDraft(live.ctx, PLAN, `${kind}:${x.name}`)] : null);
/** The row of More for a look that is not settled: six designs to see side by side, then the parts the director likes made one. */
const designItem = (kind, x) => {
  if (kind !== "cast" || !x.about || x.state === "locked" || x.real) return null;
  const drawn = arr(live.data.assets.library).some((e) => arr(e.tags).includes("design") && arr(e.cast).includes(x.name));
  return drawn ? [act("write_ai", "Merge the designs I like"), () => live.ctx.discuss(keyOf(kind, x), x.name, { mode: "do", text: `Merge the designs of ${x.name}, by the routine cast-designs. What I like: ` })]
    : [act("write_ai", `Have ${ai()} propose six designs`), () => askDraft(live.ctx, "cast-designs", `cast:${x.name}`)];
};

// ----------------------------------------------------------------------------- look and locks
function lockRow(k) {
  const L = live;
  return h("div", { class: "as-item", dataset: { item: `lock:${k.id}` } },
    h("div", { class: "row wrap as-item-head" },
      h("span", { class: "card-title" }, titleOf(`lock:${k.id}`)),
      h("span", { class: "muted" }, [k.owner, LOCK_WORDS[k.kind] || k.kind].filter((x) => x && x !== k.title).join(", ")),
      h("span", { class: "spacer" }),
      button(act("write"), { small: true, title: "Change them, and see the earlier ones", onClick: () => openLockForm(formCtx(), k.id) }),
      moreMenu(titleOf(`lock:${k.id}`), [lockItem(L.ctx, k, `lock:${k.id}`, { op: "lock.state", id: k.id }), activityItem(L.ctx, `lock:${k.id}`, titleOf(`lock:${k.id}`)),
        k.state === "locked" ? null : removeItem(L.ctx, KINDS.lock.word.toLowerCase(), `lock:${k.id}`, { op: "lock.remove", id: k.id })])),
    h("blockquote", { class: "as-words" }, k.text || ""),
    h("div", { class: "row wrap" },
      stateSays(`lock:${k.id}`), 
      arr(k.history).length ? h("span", { class: "small faint" }, `${k.history.length} earlier ${k.history.length === 1 ? "wording" : "wordings"}`) : null));
}

function paintFiles(host, path, list) {
  const L = live;
  clear(host);
  if (!Array.isArray(list)) return host.appendChild(h("p", { class: "red small" }, list && list.error ? list.error : "The files could not be listed."));
  if (!list.length) return host.appendChild(h("div", { class: "small faint" }, "No files in this version."));
  const limit = L.showAll.has(path) ? list.length : SHOW_FIRST;
  host.appendChild(fileGrid(list.slice(0, limit), { project: L.project }));
  if (list.length > limit) host.appendChild(button(`Show all ${list.length}`, { small: true, onClick: () => { L.showAll.add(path); paintFiles(host, path, list); } }));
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
    h("p", { class: "muted as-lede" }, "Exact words that every prompt they apply to should carry: the lens for the whole world, a place's light, how someone speaks or behaves. When a prompt leaves them out, its run says so."),
    locks.length ? h("div", { class: "as-list" }, locks.map(lockRow)) : emptyState("None yet."),
    scenes.length ? h("h2", {}, "Style pictures by scene") : null,
    scenes.length ? h("div", { class: "col" }, scenes.map(lookVersions)) : null);
}

// ----------------------------------------------------------------------------- guides
function rungCell(g, rung) {
  const r = g.rungs && g.rungs[rung];
  const name = rung === "previs" ? "pre-vis" : rung;
  if (!r || !r.needed) return h("div", { class: "small faint" }, `No ${name}: this scene goes straight to its runs`);
  const c = r.current;
  const file = c && c.file;
  return h("div", { class: "as-rung", dataset: { item: `rung:${g.scene}/${rung}` } },
    h("div", { class: "row wrap" },
      h("span", { class: "card-title" }, r.own_job || name),
      c ? h("span", { class: "small mono" }, [c.v, c.mark].filter(Boolean).join(", ")) : h("span", { class: "red small" }, "no version yet"),
      h("span", { class: "small faint" }, `${r.versions} ${r.versions === 1 ? "version" : "versions"}`)),
    c && c.date ? h("div", { class: "small faint" }, fmt.date(c.date)) : null,
    file && file.exists ? button(act("watch", `Watch ${c.v}`), { small: true, onClick: () => openFile(file, live.project) }) : null);
}

function guidesSection(d) {
  const guides = arr(d.assets.guides);
  return h("div", { dataset: { item: "section:guides" } },
    h("p", { class: "muted as-lede" }, "Moving blocks and a moving camera that show a run where things are. A run can go without one."),
    guides.length
      ? h("div", { class: "as-list" }, guides.map((g) => h("div", { class: "as-item as-guide" },
          h("div", {}, h("div", { class: "card-title" }, titleOf(`scene:${g.scene}`))),
          rungCell(g, "previs"),
          rungCell(g, "blockout"))))
      : emptyState("No scenes yet."));
}

// ----------------------------------------------------------------------------- wanted
/** What to attach when making a wanted picture by hand, from the model: cast sheets, place plates, and the source
    pictures of each that is a real design, and of the entry itself. */
function attachList(e, model) {
  if (!model) return [];
  const out = [];
  if (e.parent && e.parent.file && e.parent.file.exists) out.push({ what: "the picture to change", first: true, file: e.parent.file });
  const sources = (x, of) => {
    for (const id of arr(x && x.real_refs)) {
      const pic = arr(model.library).find((y) => y.id === id);
      if (pic && pic.file && pic.file.exists && !out.some((o) => o.file.path === pic.file.path)) out.push({ what: `source picture ${id}`, of, file: pic.file });
    }
  };
  for (const n of arr(e.cast)) {
    const c = arr(model.cast).find((x) => x.name === n);
    for (const f of arr(model.library)) if (isFace(f, n) && !f.wanted && f.file && f.file.exists && !out.some((o) => o.file.path === f.file.path)) out.push({ what: `${n}'s face`, of: n, file: f.file });
    if (c && c.sheet_file && c.sheet_file.exists && !out.some((o) => o.file.path === c.sheet_file.path)) out.push({ what: `${n}'s picture`, of: n, file: c.sheet_file });
    sources(c, n);
  }
  for (const n of arr(e.locations)) {
    const l = arr(model.locations).find((x) => x.name === n);
    if (l && l.plate_file && l.plate_file.exists) out.push({ what: `${n}'s picture`, of: n, file: l.plate_file });
    sources(l, n);
  }
  for (const n of arr(e.props)) {
    const p = arr(model.props).find((x) => x.name === n);
    if (p && p.picture_file && p.picture_file.exists) out.push({ what: `${n}'s picture`, of: n, file: p.picture_file });
    sources(p, n);
  }
  sources(e);
  for (const id of arr(e.style && e.style.now && e.style.now.refs)) { // last: the prompt says so
    const pic = arr(model.library).find((y) => y.id === id);
    if (pic && pic.file && pic.file.exists && !out.some((o) => o.file.path === pic.file.path)) out.push({ what: "the style's example", file: pic.file });
  }
  // in the order the prompt names them, then the others, then its own source pictures: as fp lays them out
  const words = (e.prompt || "").toLowerCase();
  const at = (x) => { if (x.first) return -1; if (!x.of) return words.length + 1; const i = words.indexOf(x.of.toLowerCase()); return i < 0 ? words.length : i; };
  return out.sort((a, b) => at(a) - at(b));
}

/**
 * Copy the wanted entry's prompt. A refusal (no clipboard, permission denied) is said in a plain line beside the
 * button, and the prompt is selected so it can be copied by hand. Resolves to whether it was copied.
 */
async function copyPrompt(e, btn) {
  const row = btn.parentElement;
  const said = row.querySelector(".as-copy-said");
  if (said) said.remove();
  try {
    await navigator.clipboard.writeText(e.sent || e.prompt || "");
    const words = btn.textContent;
    if (words !== "Copied") {
      relabel(btn, act("copy_text", "Copied"));
      setTimeout(() => { if (btn.isConnected) relabel(btn, words); }, 1600);
    }
    return true;
  } catch {
    row.appendChild(h("span", { class: "small warn as-copy-said", attrs: { role: "status" } }, "The browser would not copy. The prompt is selected: copy it by hand."));
    const pre = live && live.main.querySelector(".as-prompt");
    if (pre) {
      const range = document.createRange();
      range.selectNodeContents(pre);
      const sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
    }
    return false;
  }
}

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

/** Fill a wanted entry (ref.fill) with the file, where it was made and the generations it took. */
function fillWanted(e, file, surface, uses, out) {
  const usesText = uses.value.trim();
  if (usesText && !/^\d+$/.test(usesText)) {
    notTaken(out, "Generations is a whole number.");
    return;
  }
  const more = { ...(surface.value.trim() ? { surface: surface.value.trim() } : {}), ...(usesText ? { uses: Number(usesText) } : {}) };
  fillWith(file, (path) => ({ op: "ref.fill", id: e.id, file: path, ...more }), "The picture is in its place.", out, () => { live.typed.delete(`surface:${e.id}`); live.typed.delete(`uses:${e.id}`); });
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

/** Fill a wanted entry with a file of the director's, with what is typed about it in its row. */
const ownFill = (e, file, out) => fillWanted(e, file, { value: live.typed.get(`surface:${e.id}`) || "" }, { value: live.typed.get(`uses:${e.id}`) || "" }, out);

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
  for (const e of arr(a.library)) if (e.wanted && e.kind === "image" && !standing.has(e.id)) jobs.push({ words: `The picture to make: ${e.about || "not described"}`, run: (out) => ownFill(e, file, out) });
  jobs.push({ words: "Something else, for the library", run: async () => {
    try {
      const up = await api.uploadBeside(L.project, file);
      if (live === L) openLibraryAdd(formCtx(), up.file);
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
  }, h("span", { class: "muted small" }, `Drop the ${kind} here`), button(act("upload", "Choose the file"), { small: true, onClick: () => input.click() }), input);
  return drop;
}

/** A picture of one cast member's face alone: what every other picture of them is matched to (pictures.faces). */
const isFace = (e, name) => e.kind === "image" && arr(e.tags).includes("face") && arr(e.cast).length === 1 && e.cast[0] === name;
/** The faces still to be made that this picture is matched to. */
const faceFirst = (e) => (arr(e.tags).includes("face") ? [] : arr(live.data.assets.library).filter((f) => f.wanted && f.id !== e.id && arr(e.cast).some((n) => isFace(f, n))));

/** Whether a press here makes it, on this PC, on a plan or with a paid model: its row then keeps the drop box folded under "Made elsewhere". */
const makesHere = (e) => e.kind === "image" && ["local", "sent", "plan"].includes(e.how);

function wantedBody(e, model) {
  const L = live;
  const maker = makerOf(model, e.route);
  const attach = maker && !maker.pictures ? [] : attachList(e, model); // that one takes words only
  const surface = kept(`surface:${e.id}`, h("input", { class: "input", type: "text", placeholder: maker && maker.how === "hand" ? maker.name : "" }));
  const uses = kept(`uses:${e.id}`, h("input", { class: "input narrow", type: "number", min: "0", step: "1" }));
  const out = h("div", { class: "fm-out" });
  const hand = h("div", { class: "fm-out" });
  const copyBtn = byHand(e) && !e.prompt && e.own_words ? handOwn(formCtx(), e, { out: hand, model }) : byHand(e) ? handButton(formCtx(), e, { refs: attach.length, copy: (b) => copyPrompt(e, b), out: hand })
    : button(act("copy_text", "Copy prompt"), { small: true, disabled: !e.prompt, onClick: (ev) => copyPrompt(e, ev.currentTarget) });
  const made = h("div", { class: "as-fill" }, field("Made on", surface), field("Tries it took", uses), h("p", { class: "small muted" }, "Then drop the file on the picture's place, or press Use my own file."));
  const here = makesHere(e);
  return [
    facts([
      ["made with", e.kind === "image" ? madeWith(formCtx(), e, { out, model }) : e.route ? routeWords(model, e.route) : h("span", { class: "faint" }, "not chosen")],
      ["sent along", !["sent", "plan"].includes(e.how) || !attach.length ? null : attach.map((a, i) => [i ? ", " : "", h("a", { href: a.file.url, target: "_blank", rel: "noopener" }, a.what)])],
      ["for", [arr(e.cast).join(", "), arr(e.locations).join(", "), arr(e.props).join(", "), arr(e.scenes).join(", ")].filter(Boolean).join("; ")],
      ["tags", arr(e.tags).join(", ")],
    ]),
    e.prompt ? h("pre", { class: "as-prompt" }, e.sent || e.prompt) : e.own_words ? ownWords(e) : h("p", { class: "small faint" }, `No prompt written yet.${e.write ? "" : " Edit adds one."}`),
    styleInstead(formCtx(), e, { styles: L.data.assets.styles, out, model }),
    pictureStyle(formCtx(), e, { styles: L.data.assets.styles, out, model }),
    promptBlock(formCtx(), e),
    makeBlock(formCtx(), e, { href, model, looks: L.data.assets.looks }),
    here ? elsewhere(e, copyBtn, made) : h("div", { class: "as-made" }, h("div", { class: "row wrap" }, copyBtn,
      attach.length
        ? h("span", { class: "small" }, h("span", { class: "muted" }, "Attach: "), attach.map((a, i) => [i ? ", " : "", h("a", { href: a.file.url, target: "_blank", rel: "noopener" }, a.what)]))
        : maker && maker.how === "hand" && !faceFirst(e).length ? h("span", { class: "small faint" }, "Nothing to attach: it names no cast member or place with a picture.") : null,
      faceFirst(e).map((f) => h("span", { class: "small warn" }, "Make ", h("a", { href: href("assets", `library:${f.id}`) }, `${f.cast[0]}'s face`), " first: this picture is matched to it."))),
      hand, made),
    out];
}

/** A picture this PC can make: what is only for one made somewhere else, closed until it is opened. */
function elsewhere(e, copy, made) {
  const L = live;
  const box = h("details", { class: "as-elsewhere", open: L.typed.has(`open:${e.id}`) || L.typed.has(`surface:${e.id}`) || L.typed.has(`uses:${e.id}`) },
    h("summary", { class: "small" }, "Made elsewhere"),
    h("div", { class: "as-made" }, h("div", { class: "row wrap" }, copy), made));
  box.addEventListener("toggle", () => { if (box.open) L.typed.set(`open:${e.id}`, "1"); else L.typed.delete(`open:${e.id}`); });
  return box;
}

/** The wanted entry that stands for a missing sheet or plate: the two are one thing, and one row. */
const standsFor = (a, x) => (x.wanted && arr(a.library).find((e) => e.wanted && e.id === x.wanted)) || null;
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

function inboxCard(f, files, refs) {
  const L = live;
  const roles = ROLES.filter((r) => r.fileKind === f.kind);
  return h("div", { class: "card lib-inbox-card" },
    f.kind === "audio" && f.url
      ? h("div", { class: "thumb placeholder lib-audiobox" }, h("audio", { src: f.url, controls: true, preload: "none", attrs: { "aria-label": f.name } }))
      : mediaThumb(f, { onClick: f.exists ? () => openFile(f, L.project, files) : undefined }),
    h("div", { class: "thumb-caption", title: f.path }, f.name),
    h("div", { class: "small faint" }, [f.kind, fmt.bytes(f.bytes)].filter(Boolean).join(" · ")),
    h("div", { class: "row wrap" },
      roles.length ? button(act("add", "Use as..."), { small: true, onClick: () => useAs(f, roles, refs) }) : h("span", { class: "small faint" }, "view only"),
      f.exists ? button(act("add", "Add to library"), { small: true, onClick: () => openLibraryAdd(formCtx(), f) }) : null));
}

function useAs(file, roles, refs) {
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
    const pool = r ? arr(r.pool === "cast" ? refs.cast : refs.locations) : [];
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
    title: `Use ${file.name}`,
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
  }, h("span", { class: "muted" }, "Drop pictures, video or audio here"), button(act("upload", "Choose files"), { onClick: () => input.click() }), input);
  const reportHost = h("div", { class: "lib-report" });
  L.reportHost = reportHost;
  paintReport(reportHost);
  const dismiss = L.report.length && !L.uploading
    ? button(act("remove", "Clear this list"), { kind: "ghost", small: true, onClick: () => { L.report = []; paintReport(reportHost); dismiss.remove(); } })
    : null;
  return h("div", { dataset: { item: "section:inbox" } },
    drop, reportHost, dismiss,
    files.length ? h("div", { class: "grid thumbs lib-inbox" }, files.map((f) => inboxCard(f, files, refs))) : null);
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

/** What the address names: {kind: cast | location | voice | style | library | none or one of PAGES, x or e, item}. */
function choiceOf(L) {
  const a = L.data.assets;
  const named = refsVersion(L.ctx.item);
  const item = String(named ? named[1] : L.ctx.item || "").replace(/^wanted:/, "");
  const cut = item.indexOf(":");
  const [kind, id] = cut < 0 ? [item, ""] : [item.slice(0, cut), item.slice(cut + 1)];
  const called = (list) => arr(list).find((y) => y.name === id) || arr(list).find((y) => y.id && y.id === L.who) || arr(list).find((y) => arr(y.was).includes(id)); // by its name, by who was open here, or by an earlier name
  const person = (list, k) => { const x = called(list); return x ? { kind: k, x, item, moved: x.name !== id } : null; };
  const first = () => (arr(a.cast)[0] ? { kind: "cast", x: a.cast[0], item } : arr(a.places)[0] ? { kind: "location", x: a.places[0], item } : arr(a.props)[0] ? { kind: "prop", x: a.props[0], item } : { kind: "none", item });
  switch (kind) {
    case "cast": return person(a.cast, "cast") || first();
    case "place":
    case "location": return person(a.places, "location") || first();
    case "prop": return person(a.props, "prop") || first();
    case "voice": { const x = called(a.voices); return { kind: "voice", name: x ? x.name : id, item, moved: Boolean(x) && x.name !== id }; }
    case "recording": return { kind: "recording", e: arr(a.library).find((y) => y.id === id) || recordingsOf(a.library)[0] || null, item };
    case "style": return { kind: "style", item };
    case "look": return { kind: "pictures", item };
    case "lock": return { kind: "locks", item };
    case "shot": return { kind: "ready", item };
    case "rung": return { kind: id.endsWith("/refs") ? "locks" : "guides", item };
    case "library": {
      const e = arr(a.library).find((y) => y.id === id);
      if (!e) return { kind: "pictures", item };
      if (e.kind === "audio" && !e.wanted) {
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
  const at = now.x ? hrefFor(now.kind, now.x) : now.kind === "voice" ? href("assets", `voice:${now.name}`) : now.kind === "library" ? ownerHref(now.e) || href("assets", "pictures") : now.kind === "recording" && now.e ? href("assets", `recording:${now.e.id}`) : href("assets", now.kind);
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
  const more = { pictures: arr(a.library).filter((e) => e.kind !== "audio").length, files: arr(d.refs.inbox).length };
  const group = (title, rows, plus = null) => (rows.length || plus ? [h("h2", {}, title), rows, plus] : null);
  const cuts = (e) => arr(a.library).filter((x) => x.cut_from && x.cut_from.ref === e.id).length;
  const recording = (e) => { const n = cuts(e); return row(nameOf(`library:${e.id}`), href("assets", `recording:${e.id}`), { plain: true, end: n ? h("span", { class: "st small muted" }, String(n), flag("done", `${n} ${n === 1 ? "line" : "lines"} cut from it`, { drawn: "cut" })) : flag("none", "No line cut from it yet") }); };
  const plus = (kind, go) => button(act("add", KINDS[kind].word), { small: true, kind: "ghost", title: `Add a ${KINDS[kind].word.toLowerCase()}`, onClick: go });
  return h("nav", { class: "as-list-p", attrs: { "aria-label": "What this film has" } },
    group(KINDS.cast.plural, arr(a.cast).map(person("cast")), plus("cast", () => addOne("cast"))),
    group(KINDS.location.plural, arr(a.places).map(person("location")), plus("location", () => addOne("location"))),
    group(KINDS.prop.plural, arr(a.props).map(person("prop")), plus("prop", () => addOne("prop"))),
    group(KINDS.voice.plural, spoken.map((v) => row(`${v.name}'s voice`, href("assets", `voice:${v.name}`), { ...(!v.bare && v.voice && v.voice.voice_name ? { sub: v.voice.voice_name } : {}), plain: true, end: v.bare ? flag("none", "No voice yet") : flag("done", "Has a voice or a sound") }))),
    group(KINDS.recording.plural, recordingsOf(a.library).map(recording), plus("recording", () => pickFile("audio", addRecording))),
    group(KINDS.style.plural, style ? [row(style.title, href("assets", "style"), { file: example && example.file, plain: !example })] : [], plus("style", () => live.ctx.navigate(href("assets", "style")))),
    group("Also", PAGES.filter(([k]) => k !== "files" || more.files || arr(d.refs.loose).length).map(([k, words]) => row(`${words}${more[k] ? ` (${more[k]})` : ""}`, href("assets", k), { plain: true }))));
}

/** A sound file of somebody speaking, then its own page, where lines are cut from it. */
function addRecording(file) {
  const L = live;
  fillWith(file, (path) => ({ op: "recording.add", file: path }), "The recording is here. Choose a line on it.", L.out || h("div", {}), (res) => { setNames(res.names); L.ctx.navigate(href("assets", `recording:${res.change.item.slice(8)}`)); return true; });
}

function recordingPage(e) {
  const L = live;
  const d = L.data;
  const out = h("div", { class: "fm-out" });
  L.out = out;
  const view = recordingView(e, { ctx: L.ctx, project: L.project, film: L.film, model: d.model, library: d.assets.library, cast: d.assets.cast, out, refresh: () => refresh(true),
    bar: (spec) => { L.cutBar = spec; if (live === L && L.now && L.now.kind === "recording") recordingBar(L.now.e); } });
  return takesDrop(view, addRecording);
}

function recordingBar(e) {
  if (!e) return void setBar({ what: "recordings", main: { label: act("upload", "Add a recording"), onClick: () => pickFile("audio", addRecording) } });
  setBar({ ...live.cutBar, what: "this recording", more: [[act("upload", "Add another recording"), () => pickFile("audio", addRecording)], [act("settings", "All its details"), () => openLibraryForm(formCtx(), e.id)],
    activityItem(live.ctx, `library:${e.id}`, nameOf(`library:${e.id}`)),
    removeItem(live.ctx, "recording", `library:${e.id}`, { op: "ref.remove", id: e.id }, href("assets", "recording"), " The lines cut from it keep their pieces, and its file stays on disk.")] });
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
  const e = arr(live.data.assets.library).find((y) => y.path === (pictureOf(kind, x) || {}).path && !y.wanted);
  const old = jobs.filter((j) => { // it sends the picture in use, and its newest take was made with another
    const t = arr(j.takes)[arr(j.takes).length - 1];
    return e && t && arr(t.refs).length && !t.refs.includes(e.id) && arr(j.refs).some((r) => r.ref === e.id);
  });
  return { shots, jobs, old, takes: jobs.flatMap((j) => arr(j.takes).map((t) => ({ job: j.id, n: t.n }))) };
}

const sceneOf = (key) => { const s = known(key); return s && s.scene ? numberOf(`scene:${s.scene}`) : titleOf(key); };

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

const removePicture = (e, to) => removeItem(live.ctx, "picture", `library:${e.id}`, { op: "ref.remove", id: e.id }, to, e.wanted ? "" : " Its file stays on disk.");
const newVersion = (e) => [act("new", "Make a new version"), () => openNewLook(formCtx(), `library:${e.id}`, nameOf(`library:${e.id}`), e.file, { href })];

/** One picture among those of a character or a place: what it is, the one press that comes next for it, and the rest under More. */
function pictureCard(kind, x, e, out) {
  const key = `library:${e.id}`;
  const file = e.wanted ? null : e.file;
  const there = pictureThere(file);
  const used = there && e === entryInUse(kind, x);
  const offered = e.wanted ? arr(e.candidates).filter((c) => !c.removed && c.file && c.file.exists) : [];
  const shown = there ? file : (offered[0] || {}).file;
  const open = () => live.ctx.navigate(href("assets", key));
  const make = e.wanted && !offered.length ? makeWanted(formCtx(), e, { out, model: live.data.model }) : null;
  const press = used ? null : there ? (x.state === "locked" ? null : button(act("use"), { small: true, onClick: () => putPicture(kind, x, e.id) }))
    : offered.length ? button(act("open", `Choose from ${offered.length}`), { small: true, onClick: open })
      : make && make.can ? button(act("start", make.label), { small: true, title: make.title, onClick: make.press({}) }) : button(act("open"), { small: true, onClick: open });
  return h("figure", { class: `pic-card${used ? " used" : ""}`, dataset: { item: key } },
    h("button", { type: "button", class: "pic-open", title: e.about || "", attrs: { "aria-label": `Open ${nameOf(key)}` }, on: { click: open } },
      shown ? h("img", { src: shown.url, alt: nameOf(key), loading: "lazy" }) : h("span", { class: "pic-blank" }, flag("none", "Not made yet", { drawn: "picture", alone: false }))),
    h("figcaption", {}, used ? flag("done", "In use") : there ? null : mark(key, true), h("span", {}, nameOf(key))),
    used ? h("p", { class: "small muted" }, sentWords(e)) : null,
    h("div", { class: "row wrap" }, press, moreMenu(nameOf(key), [press && !there && !(make && make.can) ? null : [act("open"), open], there ? newVersion(e) : null,
      there ? reviewItem(live.ctx, key, nameOf(key)) : null, there ? describeItem(live.ctx, "library", e.id) : null, removePicture(e, null)])));
}

const lookOpen = new Map(); // which look of somebody the page shows, while the desk is open
const asOpen = (kind, x) => inLook(x, lookOpen.get(`${live.project}/${keyOf(kind, x)}`), kindWord(kind));

function personView(kind, x) {
  const a = live.data.assets;
  const file = pictureOf(kind, x);
  const entry = entryInUse(kind, x);
  const its = picturesOf(kind, x);
  const out = h("div", { class: "fm-out" });
  live.out = out;
  const looks = looksBlock(live.ctx, kind, x, { to: (sid) => href("storyboard", sid), open: (gid) => {
    const now = arr(live.data.assets[OF[kind].assets]).find((y) => y.name === x.name);
    lookOpen.set(`${live.project}/${keyOf(kind, x)}`, gid || (now && now.guises[now.guises.length - 1].id));
    render(true);
  } });
  const left = h("div", {}, looks, h("h2", {}, KINDS.library.plural), out,
    file && !file.exists ? h("p", { class: "small" }, `Its file ${file.name} is not there any more. `) : null,
    h("div", { class: "pic-cards" },
      its.map((e) => pictureCard(kind, x, e, out)),
      h("button", { type: "button", class: "pic-add", on: { click: () => addPicture(kind, x, out) } }, face(act("add", "Add picture")), h("span", { class: "small muted" }, "Describe it, or drop a file here"))));
  takesDrop(left, (f) => ownPicture(kind, x, f, out));

  const u = usedBy(kind, x);
  const style = entry && entry.made && entry.made.style;
  const set = (key) => (v) => ({ op: `${kind}.set`, name: x.name, [key]: v });
  const row = (key, k, more = {}) => ({ key, kind: k, value: x[key], by: (x.made || {})[key], body: set(key), ...more });
  const props_ = [row("about", "area", { placeholder: fieldOf(kind, "about").help }),
    ...(kind === "cast" ? [row("height", "text"), row("colour", "text", { placeholder: "In a guide, like red" })] : []),
    row("real", "text", { placeholder: "Game, book or film, if any" })];
  const fixed = [...arr(x.locks).map((id) => { const k = arr(a.locks).find((y) => y.id === id); return [k ? k.title || LOCK_WORDS[k.kind] || k.kind : id, () => openLockForm(formCtx(), id), k ? k.text : ""]; }),
    [act("add"), () => openLockForm(formCtx(), null, { kind: OF[kind].lock, owner: x.name }), "Exact words that every prompt it is in should carry"]];
  return [left, h("div", {}, nameHead(live.ctx, keyOf(kind, x), (to) => ({ op: `${kind}.rename`, name: x.name, to }), null, x.name),
    links([LINKS.cast.shot, refList(u.shots.map((s) => `shot:${s.id}`), (k) => `${href("storyboard", (known(k) || {}).scene)}/${encodeURIComponent(k.slice(5))}`), "no shot yet"],
      [LINKS.cast.job, refList(u.jobs.map((j) => `job:${j.id}`), (k) => href("shoot", k.slice(4)))],
      [LINKS.cast.take, refList(u.takes.map((t) => `take:${t.job}/${t.n}`), (k) => href("shoot", k.slice(5).split("/")[0]) + `/${k.split("/").pop()}`)],
      [LINKS.cast.style, [style ? [sign("style", style), href("assets", "style")] : null]],
      [LINKS.cast.world, [x.real ? [sign("world", x.real), () => live.ctx.navigate(`${stepHref(live.project)}/sources`)] : null]]),
    props(live.ctx, keyOf(kind, x), [...props_, { key: "locks", label: "Fixed words", node: h("div", { class: "row wrap props-say" }, fixed.map(chip)) },
      kind === "cast" ? { key: "voice", label: "Voice", node: h("div", { class: "row wrap props-say" }, chip([voiceWords(x), href("assets", `voice:${x.name}`)])) } : null]),
    whoKey(props_.some((r) => r.by === "ai")),
    leftWords(kind, x),
    arr(x.real_refs).length ? sourceLine(x, a.library, live.project) : null)];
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
    its.length > 3 ? h("p", {}, button(byAi(act("ask", `Have ${ai()} sort them`)), { small: true, title: `${ai()} reads each place and says ${x.name} where it is ${x.name}`, onClick: () => live.ctx.discuss(keyOf(kind, x), x.name, { mode: "do", send: true, text: sortMessage(kind, x) }) })) : null,
    its.map((m) => h("div", { class: "left-word" }, h("p", {}, m.line, h("br"), h("span", { class: "muted small" }, standsIn(m))),
      button(act("use", `This is ${x.name}`), { small: true, onClick: async () => {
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
  return n ? `${n} ${n === 1 ? "run sends" : "runs send"} it.` : "No run sends it yet.";
}

const addPicture = (kind, x, out) => openAddPicture(formCtx(), kind, x, { model: live.data.model, inUse: pictureThere(pictureOf(kind, x)), href, upload: () => pickFile("image", (f) => ownPicture(kind, x, f, out)) });

/** After a file joined the pictures of somebody who has one in use: it is there, and one press puts it in use. */
async function pictureAdded(kind, x, res) {
  const L = live;
  setNames(res.names);
  await refresh(true);
  if (live !== L) return;
  const e = arr(L.data.assets.library).find((y) => res.change && `library:${y.id}` === res.change.item);
  note([h("b", {}, `${x.name} has one more picture. `), "The one in use stays."],
    [e && x.state !== "locked" ? button(act("use"), { small: true, onClick: () => putPicture(kind, x, e.id) }) : null, res.change ? undoButton(L.ctx, res.change.n, () => refresh(true)) : null]);
  L.ctx.refreshProject().catch(() => {});
}

/** Another picture of the library in the place of the one in use. */
async function putPicture(kind, x, id) {
  const res = await attempt(() => api.set(live.project, { op: "guise.set", of: `${kind}:${x.name}/${(x.look || arr(x.guises)[0]).id}`, picture: id }));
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
  note([h("b", {}, `${x.name}'s new picture is in use. `), n ? `${n === 1 ? "One run sends it now, and its" : `${n} runs send it now, and their`} takes show the earlier one.` : ""],
    [...u.old.slice(0, 3).map((j) => h("a", { class: "btn small", href: href("shoot", j.id), title: "Opens the run. You start it there." }, face(act("new", n === 1 ? "New take" : `New take of ${sceneOf(`job:${j.id}`)}`)))),
      res.change ? undoButton(L.ctx, res.change.n, () => refresh(true)) : null]);
  L.ctx.refreshProject().catch(() => {});
}

/** The runs with takes that show the old picture: each can wait in the queue for the director's start. */
function openRedo(x, jobs) {
  const L = live;
  const m = modal({ title: "Choose what to redo", body: [
    h("p", { class: "muted" }, `These takes show ${x.name} as before. A run you queue sends the new picture; nothing starts until you start it.`),
    jobs.map((j) => {
      const row = h("div", { class: "fl-row" }, h("div", { class: "fl-row-text" }, h("b", {}, placed(`job:${j.id}`)), h("span", { class: "muted" }, `${arr(j.takes).length} ${arr(j.takes).length === 1 ? "take" : "takes"}`)),
        h("div", { class: "fl-row-acts" }, h("a", { class: "btn small ghost", href: href("shoot", j.id), on: { click: () => m.close() } }, "Open the run"),
          queueButton(L.ctx, L.project, j.id, (d) => { if (d) row.lastChild.replaceChildren(h("span", { class: "muted" }, "In the queue")); }, "Queue it")));
      return row;
    })], actions: [{ label: act("accept", "Done"), kind: "primary" }] });
}

function personBar(kind, x) {
  const there = pictureThere(pictureOf(kind, x));
  const out = live.out;
  const locked = x.state === "locked";
  const main = { label: act("add", "Add picture"), title: "Describe it and have it made, or use your own. The one in use stays until you choose another.", onClick: () => addPicture(kind, x, out) };
  const { old } = usedBy(kind, x);
  const redo = !there || !old.length ? null : old.length === 1 ? { label: act("new", "New take"), title: `Opens ${placed(`job:${old[0].id}`)}. You start it there.`, href: href("shoot", old[0].id) }
    : { label: act("new", "New takes"), title: "Lists the runs. You start each one yourself.", onClick: () => openRedo(x, old) };
  const form = () => ({ cast: openCastForm, location: openLocationForm, prop: openPropForm })[kind](formCtx(), x.name);
  setBar({
    state: locked ? "Locked. It cannot change until you unlock it." : redo ? `The newest take of ${old.length === 1 ? sceneOf(`job:${old[0].id}`) : `${old.length} runs`} was made with an earlier picture.` : there ? "" : x.look && !isFirst(x) ? "This look has no picture yet. A scene that has it is told in words." : x.about ? "No picture yet." : "Nothing is written about it yet.",
    others: [redo ? main : { label: act("upload", "Use my own picture"), onClick: () => pickFile("image", (f) => ownPicture(kind, x, f, out)) }], main: redo || main, what: x.name,
    more: [planItem(kind, x), designItem(kind, x),
      [act("ask"), () => live.ctx.discuss(keyOf(kind, x), x.name, { mode: "do", text: `Change ${x.name}: ` })],
      there || locked ? lockItem(live.ctx, x, keyOf(kind, x), { op: `${kind}.state`, name: x.name }) : null, [act("settings", "All its details"), form], activityItem(live.ctx, keyOf(kind, x), x.name),
      copyItem(live.ctx, { op: `${kind}.copy`, name: x.name }, (name) => hrefFor(kind, { name })),
      removeItem(live.ctx, KINDS[kind].word.toLowerCase(), keyOf(kind, x), { op: `${kind}.remove`, name: x.name }, href("assets"))],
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
  const right = h("div", {}, plainHead(`${name}'s voice`, `voice:${name}`),
    links([LINKS.voice.cast, [v ? ref(`cast:${name}`, href("assets", `cast:${name}`)) : null]], [LINKS.voice.line, parts.length ? [[sign("lines", `${(speakers(d).find((x) => x.name === name) || {}).lines} lines`), () => live.main.querySelector(".ln").scrollIntoView()]] : [], "no line yet"]),
    v ? props(live.ctx, `cast:${name}`, [
      { key: "voice_name", kind: "text", value: v.voice_name, placeholder: "The name of its voice there", body: set("voice_name") },
      { key: "voice", node: h("div", { class: "props-say" }, clip ? h("audio", { src: clip.url, controls: true, preload: "none", attrs: { "aria-label": `${name}'s voice clip` } }) : h("span", { class: "muted" }, "None. A short recording that shows how the voice sounds.")) },
      { key: "locks", node: h("div", { class: "row wrap props-say" }, [...arr(v.locks).map((id) => { const k = arr(d.assets.locks).find((y) => y.id === id); return [k ? k.title || LOCK_WORDS[k.kind] || k.kind : id, () => openLockForm(formCtx(), id), k ? k.text : ""]; }), [act("add"), () => openLockForm(formCtx(), null, { kind: "voice", owner: name }), "How it speaks, in exact words every prompt should carry"]].map(chip)) },
    ]) : h("p", { class: "muted" }, "It is nobody in the cast, so its lines take a sound of their own."), out);
  return [h("div", {}, parts.length ? [h("p", { class: "muted" }, "What it says in this film. Copy the words into ElevenLabs, then drop the file you get on its line."), parts] : h("p", { class: "muted" }, "It says nothing in this film yet.")), right];
}

function voiceBar(name) {
  const v = arr(live.data.assets.voices).find((x) => x.name === name);
  const s = speakers(live.data).find((x) => x.name === name);
  const take = (f) => fillWith(f, (path) => ({ op: "cast.set", name, voice: path }), `${name}'s voice clip is set.`, live.out);
  setBar({ state: s && s.bare ? `${s.bare} ${s.bare === 1 ? "line has" : "lines have"} no voice and no sound yet.` : "Every line has a voice or a sound.",
    main: v ? { label: act("settings", "Choose its voice"), onClick: () => openCastForm(formCtx(), name) } : null,
    others: v ? [{ label: act("upload", "Use my own clip"), onClick: () => pickFile("audio", take) }] : [],
    what: `${name}'s voice`, more: v ? [activityItem(live.ctx, `cast:${name}`, name)] : [] });
}

// ----------------------------------------------------------------------------- one picture of the library
function libraryView(e) {
  const L = live;
  const { model } = L.data;
  const file = e.file || { exists: false, kind: e.kind, name: e.path || "", path: e.path };
  const out = h("div", { class: "fm-out" });
  L.out = out;
  const there = !e.wanted && file.exists;
  const left = h("div", {},
    there && file.kind === "image" ? h("img", { class: "pic-big", src: file.url, alt: nameOf(`library:${e.id}`), on: { click: () => openFile(file, L.project) } })
      : there && file.kind === "video" ? h("video", { class: "pic-big", src: file.url, controls: true, preload: "metadata" })
        : there && file.kind === "audio" ? h("audio", { src: file.url, controls: true })
          : there ? button(act("open", "Open the file"), { onClick: () => openFile(file, L.project) })
            : h("div", { class: "pic-none" }, h("p", {}, e.wanted ? "Not made yet." : "Its file is not there any more."), e.wanted ? h("p", { class: "small" }, "Make it here, or drop your own file.") : null),
    out, choices(formCtx(), e, { model }));
  if (e.wanted) takesDrop(left, (f) => ownFill(e, f, out));
  const chips = [...arr(e.cast).map((n) => ref(`cast:${n}`, href("assets", `cast:${n}`))), ...arr(e.locations).map((n) => ref(`location:${n}`, href("assets", `place:${n}`))), ...arr(e.props).map((n) => ref(`prop:${n}`, href("assets", `prop:${n}`)))];
  const reports = reportsBlock(L.ctx, `library:${e.id}`);
  L.parts.push(() => reports.reload());
  const runs = refList(arr(e.used_by).filter((id) => known(`job:${id}`)).map((id) => `job:${id}`), (k) => href("shoot", k.slice(4)));
  const head = nameHead(L.ctx, `library:${e.id}`, (name) => ({ op: "ref.set", id: e.id, name }));
  return [left, h("div", {}, head, links([LINKS.library.cast, chips], [LINKS.library.job, runs, "no run yet"]),
    props(L.ctx, `library:${e.id}`, [
      { key: "about", kind: "area", value: e.about, by: (e.made_by || {}).about, body: (v) => ({ op: "ref.set", id: e.id, about: v }) },
      { key: "tags", kind: "text", value: arr(e.tags).filter((t) => !ofShot(t)).join(", "), body: (v) => ({ op: "ref.set", id: e.id, tags: [...v.split(",").map((s) => s.trim()).filter(Boolean), ...arr(e.tags).filter(ofShot)] }) }]),
    sourceLine(e, L.data.assets.library, L.project),
    madeFor(formCtx(), e, { href, model }), newLooks(L.data.assets.library, (p) => p.of === `library:${e.id}`, { href }),
    e.wanted ? h("div", { class: "as-made as-gap" }, wantedBody(e, model)) : e.made ? h("details", { class: "fold-p" }, h("summary", {}, "How it was made"), madeBlock(formCtx(), e, { href, model })) : null,
    reports.el)];
}

function libraryBar(e) {
  const L = live;
  const out = L.out;
  const { model } = L.data;
  const file = e.file;
  const more = [[act("settings", "All its details"), () => openLibraryForm(formCtx(), e.id)], e.wanted ? null : lockItem(L.ctx, e, `library:${e.id}`, { op: "ref.state", id: e.id }), activityItem(L.ctx, `library:${e.id}`, nameOf(`library:${e.id}`)),
    e.kind === "image" ? removePicture(e, ownerHref(e) || href("assets", "pictures")) : removeItem(L.ctx, "file", `library:${e.id}`, { op: "ref.remove", id: e.id }, href("assets", "pictures"), e.wanted ? "" : " Its file stays on disk.")];
  if (e.wanted) {
    const own = { label: act("upload", e.kind === "audio" ? "Use my own sound" : e.kind === "video" ? "Use my own video" : "Use my own picture"), onClick: () => pickFile(e.kind, (f) => ownFill(e, f, out)) };
    const make = e.kind === "image" ? makeWanted(formCtx(), e, { out, model }) : null;
    setBar({ state: arr(e.candidates).some((c) => !c.removed) ? h("span", { class: "you" }, "Choose the one to use.") : make && !make.can ? "Write what it shows first." : "", what: "this picture",
      main: make ? { label: act("start", make.label), disabled: !make.can, title: make.title, onClick: make.press({}) } : own, others: make ? [own] : [],
      more: [make && make.can ? [act("start", "Make 4 to choose from"), make.press({ n: 4 })] : null, ...more] });
    return;
  }
  const a = L.data.assets;
  const is = (kind) => { const names = arr(e[OF[kind].list]); const x = names.length === 1 ? arr(a[OF[kind].assets]).find((y) => y.name === names[0]) : null; return x && e.kind === "image" && x.state !== "locked" && (pictureOf(kind, x) || {}).path !== e.path ? { kind, x } : null; };
  const to = is("cast") || is("location") || is("prop");
  const there = !!file && file.exists;
  const next = e.made && there && e.kind === "image" ? { label: act("new", "Make a new version"), title: "Say what is different. This one stays.", onClick: () => openNewLook(formCtx(), `library:${e.id}`, nameOf(`library:${e.id}`), file, { href }) } : null;
  setBar({ state: arr(e.used_by).length ? "The runs above send it." : "No run sends it yet.", what: "this picture",
    main: to ? { label: act("use", `Use as ${to.x.name}'s picture`), onClick: () => putPicture(to.kind, to.x, e.id) } : next, others: to ? [next] : [],
    more: [lookToSave(formCtx(), e, { href, model, out }),
      there && (e.kind === "image" || e.kind === "video") ? reviewItem(L.ctx, `library:${e.id}`, nameOf(`library:${e.id}`)) : null,
      there && e.kind === "image" ? describeItem(L.ctx, "library", e.id) : null,
      there && e.kind === "video" && L.film ? clipItem(L.ctx, "Start an idea from this clip", e.id) : null, ...more] });
}

// ----------------------------------------------------------------------------- the other pages
/** Every picture and clip of the world: what is still to be made, then what is there. */
function picturesView(d) {
  const a = d.assets;
  const lib = arr(a.library).filter((e) => e.kind !== "audio" || e.wanted);
  const cell = (e) => h("a", { class: "as-cell", href: href("assets", `library:${e.id}`), title: e.about || "" },
    !e.wanted && e.file && e.file.exists && e.file.kind === "image" ? h("img", { src: e.file.url, alt: "", loading: "lazy" }) : h("span", { class: "as-cell-none" }, e.wanted ? (isIn(`library:${e.id}`, "to_choose") ? mark(`library:${e.id}`, true) : flag("none", "Not made yet", { drawn: "picture" })) : e.kind),
    h("span", {}, nameOf(`library:${e.id}`)));
  const grid = (list) => h("div", { class: "as-cells" }, list.map(cell));
  const wanted = lib.filter((e) => e.wanted);
  const there = lib.filter((e) => !e.wanted);
  return h("div", {}, plainHead("All pictures", "library:"), wanted.length || arr((a.make_all || {}).make).length > 1 ? [h("h2", {}, "Not made yet"), wanted.length ? grid(wanted) : null, allFacts(a.make_all, href)] : null,
    there.length ? [wanted.length ? h("h2", {}, "In the library") : null, grid(there)] : wanted.length ? null : h("p", { class: "muted" }, "None yet."),
    h("details", { class: "fold-p", open: L_open("looks") || String(live.ctx.item).startsWith("look:") || live.ctx.item === "section:looks", on: { toggle: (e) => { if (e.target === e.currentTarget && live) live.folds[e.currentTarget.open ? "add" : "delete"]("looks"); } } },
      h("summary", {}, "Recipes for pictures made on this PC"), looksSection(formCtx(), arr(a.looks), a.look_use || {}, { href, model: d.model })));
}
const L_open = (key) => live.folds.has(key);

function noneView(d) {
  return h("div", {}, plainHead("Nothing here yet"), h("p", { class: "muted" }, "The cast, the places and the voices your shots need stand here. Each picture is then sent with the runs by itself."), d.draftFrom ? null : h("p", { class: "muted" }, "Write the idea or the script first, or add one by hand with Add."));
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
  const style = (how) => () => openNewStyle(formCtx(), how, { model: d.model, dropBox });
  const all = kind === "pictures" ? makeAll(formCtx(), d.assets.make_all, live.film) : null;
  const mine = { label: act("upload", "Add my own picture"), onClick: () => pickFile("image", openOwn) };
  const add = [act("new", "A picture to make"), () => openWantedAdd(formCtx())];
  const spec = {
    pictures: all ? { main: { ...all, label: act("start", all.label) }, others: [mine], more: [add] } : { main: mine, others: [{ label: add[0], onClick: add[1] }] },
    locks: { main: { label: act("new", "New fixed words"), onClick: () => openLockForm(formCtx(), null) } },
    files: { main: { label: act("upload", "Choose files"), onClick: () => live.main.querySelector(".lib-drop input").click() } },
    style: { state: arr(d.assets.styles).length ? "" : "Without a style, pictures are asked for as real photographs.", main: { label: plain(act("write_ai", "From a show or an idea")), title: `${ai()} writes it`, onClick: style("show") },
      others: [{ label: act("new", "From a picture"), title: "Gemini reads it off the picture", onClick: style("picture") }, { label: act("write", "Write it myself"), onClick: style("own") }] },
    none: { main: d.draftFrom ? { label: act("write_ai", `List them from the ${d.draftWord}`), title: `${ai()} reads it and lists who and what the film needs`, onClick: () => askDraft(live.ctx, "assets-from-script", d.draftFrom) } : { label: act("open", "Go to Idea"), href: href("idea") },
      others: [{ label: act("new", "New character"), onClick: () => addOne("cast") }, { label: act("new", "New place"), onClick: () => addOne("location") }, { label: act("new", "New prop"), onClick: () => addOne("prop") }] },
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
  const key = now.x ? keyOf(now.kind, now.x) : now.kind === "library" ? `library:${now.e.id}` : now.kind === "voice" ? `voice:${now.name}` : now.kind === "recording" ? `recording:${now.e ? now.e.id : ""}` : now.kind;
  const words = now.x ? now.x.name : now.kind === "library" ? nameOf(`library:${now.e.id}`) : now.kind === "voice" ? `${now.name}'s voice` : now.kind === "recording" ? (now.e ? nameOf(`library:${now.e.id}`) : KINDS.recording.plural) : WIDE_NAME[now.kind];
  L.ctx.setFocus({ view: "assets", label: words, thread: now.x || now.kind === "library" ? key : now.kind === "recording" && now.e ? `library:${now.e.id}` : now.kind === "voice" && arr(d.assets.voices).some((v) => v.name === now.name) ? `cast:${now.name}` : null });
  const moved = L.key !== key;
  L.key = key;
  redraw(L.main, [key, L.sig, L.seen], () => {
    L.parts = [];
    L.out = null;
    const cols = now.x ? personView(now.kind, asOpen(now.kind, now.x)) : now.kind === "library" ? libraryView(now.e) : now.kind === "voice" ? voiceView(now.name) : now.kind === "recording" ? [recordingPage(now.e)] : [WIDE[now.kind](d)];
    const box = columns(listView(d, now), ...cols);
    if (cols.length === 1) box.className = "cols cl";
    return box;
  });
  for (const go of L.parts.splice(0)) go();
  if (moved) for (const c of [...L.main.querySelectorAll(".col-p")].slice(1)) c.scrollTop = 0;
  if (now.x) personBar(now.kind, asOpen(now.kind, now.x));
  else if (now.kind === "library") libraryBar(now.e);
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
  const target = item && !L.now.x && L.now.kind !== "library" ? [...L.main.querySelectorAll("[data-item]")].find((x) => x.dataset.item === item && !item.startsWith("section:")) : null;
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
      report: [], reportHost: null, seq: 0, marked: null, typed: new Map(), folds: new Set(), parts: [],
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
