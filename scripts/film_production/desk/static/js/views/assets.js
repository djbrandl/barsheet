// barsheet desk: Assets (#/p/<world>/f/<film>/assets[/<item>]). One place for what the shots are made from: readiness by
// shot first (what each shot needs, what exists, its state, what is its own job), then the cast, the places, the look
// and its locks, the voices, the guides and the inbox. What is wanted and the library are its second page, Pictures
// (pictures.js names its addresses). Every asset's state is set here
// with a form control, on one press; locking and unlocking are the director's own acts.

import { api } from "../api.js";
import { h, add, clear, fmt, button, section, emptyState, errorText, toast, modal, mediaThumb, openFile, fileGrid, spinner, field, attempt, versionSelect, moreMenu } from "../ui.js";
import { relabel, titled } from "../icons.js";
import { activityItem, toastUndo } from "../activity.js";
import { openCastForm, openLocationForm, openLibraryForm, openLibraryAdd, openLockForm, openWantedAdd, ROUTE_WORDS, LOCK_WORDS } from "../forms.js";
import { runOp } from "../form.js";
import { reportsBlock } from "../panels.js";
import { reviewItem } from "../runs.js";
import { clipItem } from "../clipidea.js";
import { describeItem } from "../describe.js";
import { isPictures, assetPages, madeBlock, lookToSave, makeBlock, promptBlock, byHand, handButton, looksSection } from "./pictures.js";
import { draftButton, askDraft } from "../routines.js";
import { stylesSection, pictureStyle, styleInstead } from "../styles.js";
import { stepHref } from "../nav.js";
import { sourceLine } from "../sources.js";
import { madeSwitch } from "../made.js";
import { makeMissing, makePresses, newLooks, othersFor, missingWords, ownWords, handOwn, handMore, madeFor, choices, openNewLook } from "../making.js";

const ACCEPT = ".png,.jpg,.jpeg,.webp,.gif,.mp4,.webm,.mov,.m4v,.wav,.mp3,.flac,.ogg,.m4a";
const ACCEPT_BY_KIND = { image: ".png,.jpg,.jpeg,.webp", video: ".mp4,.webm,.mov,.m4v", audio: ".wav,.mp3,.flac,.ogg,.m4a" };
const SHOW_FIRST = 60;
const STATES = ["draft", "tested", "locked"];
const LOCK_ORDER = ["lens", "light", "voice", "behaviour", "other"];
const ROLES = [
  { id: "sheet", label: "Cast sheet", who: "Character", fileKind: "image", pool: "cast", has: (c) => !!c.sheet, send: (project, name, path) => api.castAdd(project, { name, sheet: path }) },
  { id: "voice", label: "Cast voice", who: "Character", fileKind: "audio", pool: "cast", has: (c) => !!c.voice, send: (project, name, path) => api.castAdd(project, { name, voice: path }) },
  { id: "plate", label: "Place plate", who: "Place", fileKind: "image", pool: "locations", has: (l) => !!l.plate, send: (project, name, path) => api.locationAdd(project, { name, plate: path }) },
];
const arr = (x) => (Array.isArray(x) ? x : []);

let live = null;
// live: {el, project, film, ctx, data: {assets, refs, model}, sig, chosen: Map, cache: Map, resolved: Map, showAll: Set,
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
    if (!changed) {
      markItem();
      return;
    }
    L.deferred = false;
    L.deferForce = false;
    L.data = next;
    L.sig = sig;
    render();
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

const DRAW_AHEAD = 1200; // pixels
/** Rows drawn only as they come near the screen: `build` makes the row of `item` (its data-item). A row not drawn yet
 * stands as an empty box of the height it had, or about `height`, so an address still finds it. */
function onDemand(item, height, build) {
  const L = live;
  const box = h("div", { class: "as-undrawn", dataset: { item }, style: { minHeight: `${L.heights.get(item) || height}px` } });
  box.draw = () => {
    if (live !== L || !box.isConnected) return;
    const row = build();
    if (box.classList.contains("as-marked")) row.classList.add("as-marked");
    box.replaceWith(row);
    L.rowSizes.observe(row);
  };
  L.drawer.observe(box);
  return box;
}

/** Draw the boxes that are on the screen or near it; how many there were. */
function drawNear(L) {
  const near = [...L.el.querySelectorAll(".as-undrawn")].filter((b) => { const r = b.getBoundingClientRect(); return r.bottom > -DRAW_AHEAD && r.top < window.innerHeight + DRAW_AHEAD; });
  for (const b of near) { L.drawer.unobserve(b); b.draw(); }
  return near.length;
}

/** The two watchers behind onDemand, anew for each redraw: which boxes come near the screen, and how high drawn rows are. */
function watchRows(L) {
  if (L.drawer) L.drawer.disconnect();
  if (L.rowSizes) L.rowSizes.disconnect();
  L.drawer = new IntersectionObserver((seen) => {
    for (const x of seen) if (x.isIntersecting) { L.drawer.unobserve(x.target); x.target.draw(); }
  }, { root: L.el, rootMargin: `${DRAW_AHEAD}px` });
  L.rowSizes = new ResizeObserver((seen) => { for (const x of seen) if (x.target.isConnected) L.heights.set(x.target.dataset.item, x.target.offsetHeight); });
}

function render() {
  const L = live;
  const pictures = isPictures(L.ctx.item, L.data.assets);
  const top = pictures === L.pictures ? L.el.scrollTop : 0; // the other page of Assets starts at its top
  L.pictures = pictures;
  watchRows(L);
  clear(L.el).appendChild(pictures ? picturesPage(L.data) : buildPage(L.data));
  L.el.scrollTop = top;
  markItem();
}

const refsVersion = (item) => /^(rung:([^/]+)\/refs)@(v\d+)$/.exec(item || ""); // rung:s01/refs@v2

/** The address names an item (cast:Fury, place:Hall, lock:K001, library:r003, rung:s01/blockout): scroll to it, mark it. */
function markItem() {
  const L = live;
  if (!L) return;
  for (const old of L.el.querySelectorAll(".as-marked")) old.classList.remove("as-marked");
  const named = refsVersion(L.ctx.item);
  const item = named ? named[1] : L.ctx.item;
  if (!item) return;
  const target = [...L.el.querySelectorAll("[data-item]")].find((x) => x.dataset.item === item);
  if (!target) return;
  target.classList.add("as-marked");
  if (L.marked !== item) {
    L.marked = item;
    target.scrollIntoView({ block: "center" });
    // rows drawn above it now would push it away: draw what is near first, until it stays
    for (let i = 0; i < 5 && drawNear(L); i++) (L.el.querySelector(".as-marked") || target).scrollIntoView({ block: "center" });
  }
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

/** A property of a cast member or place with who made it beside it; empty when there is none. */
const withMaker = (kind, x, key) => (x[key] ? [h("span", {}, x[key]), madeSwitch(live.ctx.project, `${kind}:${x.name}`, key, (x.made || {})[key], () => live.ctx.refreshAll())] : "");

function facts(pairs) {
  const rows = pairs.filter(([, v]) => v !== null && v !== undefined && v !== "");
  return rows.length ? h("dl", { class: "kv small" }, rows.map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])) : null;
}

// ----------------------------------------------------------------------------- state
/** The last state change in words: "tested 21 Dec 2026 by director: j_a/1". */
function lastState(log) {
  const x = arr(log)[arr(log).length - 1];
  if (!x) return "not changed yet";
  return `${x.state} ${fmt.date(x.date)}${x.by ? ` by ${x.by}` : ""}${x.evidence ? `: ${x.evidence}` : ""}`;
}

/**
 * The state of one asset as a form control. `op` and `fixed` name the op (cast.state {name}, location.state {name},
 * ref.state {id}, lock.state {id}). One press sets it, with Undo in the notice; locked and unlocking are the director's acts:
 * the server refuses them while a conversation turn runs. Of a cast member or place that is a draft it stays out of sight
 * until the row stateItem gives its More is pressed.
 */
function stateControl({ op, fixed, state, log, label, quiet = false }) {
  const L = live;
  const now = STATES.includes(state) ? state : "draft";
  const sel = h("select", { class: "select", attrs: { "aria-label": `State of ${label}` } }, STATES.map((s) => h("option", { value: s }, s)));
  sel.value = now;
  sel.addEventListener("change", async () => {
    const to = sel.value;
    if (to === now) return;
    sel.value = now; // it reads the real state until the new one is saved
    const res = await attempt(() => api.set(L.project, { op, ...fixed, state: to }));
    if (!res) return;
    toastUndo(L.ctx, `${label} is ${to}.`, { n: res.change && res.change.n });
    if (live !== L) return;
    L.ctx.refreshProject().catch(() => {});
    await refresh(true);
  });
  return h("div", { class: "as-state", hidden: quiet && now === "draft" }, sel, h("div", { class: "small faint" }, lastState(log)));
}

/** The row of a card's More that brings its state control (`box`) out, or null when it stands there already. */
const stateItem = (box) => (box.hidden ? ["Mark as tested, or lock it", () => {
  box.hidden = false;
  box.querySelector("select").focus();
}] : null);

// ----------------------------------------------------------------------------- readiness
/** How a need reads: missing, none yet (an optional lock that does not exist), not locked (a caution), or there. */
function needState(n) {
  if (!n.exists) return n.optional ? { cls: "none", word: "none yet" } : { cls: "missing", word: "missing" };
  if (n.state === "draft" || n.state === "tested") return { cls: "caution", word: n.state };
  return { cls: "ok", word: n.state || "there" };
}

/** Where a need is worked on: an asset on this page, the shot's job on Shots, the storyboard or the script. */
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
      return href("shots", id);
    case "prompt":
      return shot && shot.job ? href("shots", shot.job) : href("storyboard");
    default:
      return null;
  }
}

function needView(n, shot) {
  const st = needState(n);
  const link = needHref(n, shot);
  const words = [h("span", {}, n.label), h("span", { class: "as-need-word" }, st.word)];
  const title = [n.note, n.own_job ? `its own job: ${n.own_job}` : ""].filter(Boolean).join(" · ");
  return h("li", { class: `as-need ${st.cls}`, title },
    link ? h("a", { href: link }, words) : words,
    arr(n.notices).length ? h("div", { class: "small amber" }, arr(n.notices).join(" ")) : null);
}

/** Whether a shot's job can run, what stops it, and what is missing or changed (it runs all the same). */
function readyWord(r) {
  const list = (lines) => (arr(lines).length ? h("ul", { class: "as-unmet" }, lines.map((x) => h("li", { class: "small" }, x))) : null);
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
      h("span", { class: "mono" }, shot.shot),
      range ? h("span", { class: "small faint" }, range) : null,
      shot.job ? h("a", { class: "small", href: href("shots", shot.job) }, `job ${shot.job}`) : h("span", { class: "small faint" }, "no job")),
    h("div", { attrs: { role: "cell" } },
      e ? h("a", { href: needHref(e, shot) || undefined }, e.label) : h("span", { class: "faint" }, "nothing missing")),
    h("div", { class: "small", attrs: { role: "cell" } }, readyWord(shot.run || {})),
    h("ul", { class: "as-needs", attrs: { role: "cell" } }, ordered.map((n) => needView(n, shot))));
}

function countsLine(c) {
  if (!c) return "";
  return [`${c.shots} ${c.shots === 1 ? "shot" : "shots"}`, `${c.ready} can run`,
    `${c.missing} missing`].join(" · ");
}

function readinessSection(d) {
  const films = arr(d.assets.readiness && d.assets.readiness.films);
  const many = films.length > 1;
  const scenes = films.flatMap((f) => arr(f.scenes).map((sc) => ({ ...sc, filmTitle: f.title })));
  const fc = films.length === 1 ? films[0].counts : null;
  return h("div", { class: "section", dataset: { item: "section:readiness" } },
    h("div", { class: "section-head" }, h("h2", { class: "section-title" }, titled("Readiness by shot")), fc ? h("span", { class: "count" }, countsLine(fc)) : null),
    h("p", { class: "small muted as-lede" }, "What each shot needs, whether it exists and its state, the first missing thing first. A lock that does not exist reads none yet and is never missing. A job runs on whatever exists."),
    scenes.length
      ? scenes.map((sc) => h("div", { class: "as-ready-scene" },
          h("div", { class: "row wrap as-ready-scenehead" },
            h("h3", { class: "as-sub" }, sc.name || sc.id),
            h("span", { class: "mono small faint" }, sc.id),
            many ? h("span", { class: "small muted" }, sc.filmTitle) : null,
            h("span", { class: "small muted" }, `${sc.track} track`),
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
function lockLinks(ids) {
  return arr(ids).length ? arr(ids).map((id, i) => [i ? ", " : "", h("a", { href: href("assets", `lock:${id}`) }, id)]) : null;
}

/** Whether a sheet or plate is a picture that is there: a path whose file is gone is still wanted, as fp counts it. */
const pictureThere = (f) => !!f && f.exists && f.kind !== "folder";

/** What stands in for the picture a cast member or place has none of: a link to its row under Wanted. */
function noPicture(item, what, f) {
  return h("div", { class: "thumb placeholder" }, h("span", {}, f ? `${what} file not there (${f.name}): ` : `no ${what} yet: `, h("a", { href: href("assets", `wanted:${item}`) }, "wanted")));
}

/** Whether the pictures of a cast member or place (kind location) were planned as a set, made or not. */
const planned = (kind, x) => arr(live.data.assets.library).some((e) => arr(e.tags).includes("reference-set") && arr(e[kind === "cast" ? "cast" : "locations"]).includes(x.name));
const PLAN = "asset-pictures";
/** The press that has Claude plan them; null once they are, or with nothing written to plan from. */
const planPress = (kind, x) => (x.about && !planned(kind, x) ? draftButton(live.ctx, PLAN, `${kind}:${x.name}`, "Have Claude plan the pictures") : null);
/** The same under More, for one whose sheet or plate is there. */
const planItem = (kind, x) => (x.about && x.state !== "locked" && !planned(kind, x) ? ["Have Claude plan more pictures", () => askDraft(live.ctx, PLAN, `${kind}:${x.name}`)] : null);

/** The press that makes a missing sheet or plate, on its card. */
function missingPress(kind, x) {
  const out = h("div", { class: "fm-out" });
  const press = makeMissing(formCtx(), kind, x, { model: live.data.model, out, href, plan: planPress(kind, x) });
  if (!x.make || x.state === "locked") return null; // its picture is there, or may not change
  const own = h("div", {}, ownButton(OWN, (f) => ownPicture(kind, x, f, out), { title: `It becomes ${x.name}'s ${kind === "cast" ? "sheet" : "plate"}` }));
  if (!press) return [h("p", { class: "small faint" }, `Nothing is written about ${x.name} yet. Edit adds it; then the picture can be made here.`), own, out];
  return [missingWords(x), press, own, out];
}

/** A job sends library entries only: the entry this card's picture has, or the one press that makes it one. */
function inLibrary(file, fields, what) {
  const L = live;
  const entry = arr(L.data.assets.library).find((e) => e.path === file.path && !e.wanted);
  if (entry) return h("span", { class: "small muted" }, "In the library as ", h("a", { href: href("assets", `library:${entry.id}`) }, entry.id), ": a job can send it.");
  const out = h("div", { class: "fm-out" });
  const btn = button("Add to library", { small: true, title: `So a job can send ${what}`, onClick: async () => {
    btn.disabled = true;
    const res = await runOp(L.project, { op: "ref.add", file: file.path, ...fields }, { host: out, model: L.data.model });
    btn.disabled = false;
    if (!res) return;
    toast(`${what} is in the library. Choose it under Edit the job on Shots.`);
    await refresh(true);
  } });
  return [btn, out];
}

/** A card without its picture takes one that is dropped on it. One that has it does not: a slip would replace it. */
const ownDrop = (kind, x, card) => (x.state === "locked" || pictureThere(x[kind === "cast" ? "sheet" : "plate"]) ? card : takesDrop(card, (f) => ownPicture(kind, x, f, h("div", {}))));

function castCard(c, sheets) {
  const L = live;
  const sheet = c.sheet;
  const state = stateControl({ op: "cast.state", fixed: { name: c.name }, state: c.state, log: c.state_log, label: c.name, quiet: true });
  return ownDrop("cast", c, h("div", { class: "card lib-ref", dataset: { item: `cast:${c.name}` } },
    pictureThere(sheet)
      ? mediaThumb(sheet, { onClick: () => openFile(sheet, L.project, sheets) })
      : noPicture(`cast:${c.name}`, "sheet", sheet),
    h("div", { class: "card-title" }, c.name),
    h("div", { class: "row wrap lib-acts" },
      button("Edit", { small: true, title: `Edit ${c.name}`, onClick: () => openCastForm(formCtx(), c.name) }),
      moreMenu(c.name, [...(sheet && sheet.exists ? [
        sheet.kind === "image" ? ["New version of this sheet", () => openNewLook(formCtx(), `cast:${c.name}`, `${c.name}'s sheet`, sheet, { href })] : null,
        reviewItem(L.ctx, `cast:${c.name}`, `${c.name}'s sheet`),
        sheet.kind === "image" ? describeItem(L.ctx, "cast", c.name) : null, swapItem("cast", c), planItem("cast", c)] : []),
        stateItem(state), activityItem(L.ctx, `cast:${c.name}`, c.name)])),
    state,
    facts([["height", withMaker("cast", c, "height")], ["colour", withMaker("cast", c, "colour")], ["about", withMaker("cast", c, "about")], ["locks", lockLinks(c.locks)]]),
    sourceLine(c, L.data.assets.library, L.project),
    missingPress("cast", c),
    othersFor(L.data.assets.library, sheet, { href }),
    newLooks(L.data.assets.library, (p) => p.sheet_of === c.name, { href }),
    sheet && sheet.exists ? h("div", { class: "row wrap" }, inLibrary(sheet, { tags: ["character"], cast: [c.name], ...(c.about ? { about: c.about } : {}) }, `${c.name}'s sheet`)) : null));
}

function placeCard(l, plates) {
  const L = live;
  const plate = l.plate;
  const state = stateControl({ op: "location.state", fixed: { name: l.name }, state: l.state, log: l.state_log, label: l.name, quiet: true });
  return ownDrop("location", l, h("div", { class: "card lib-ref", dataset: { item: `place:${l.name}` } },
    pictureThere(plate)
      ? mediaThumb(plate, { onClick: () => openFile(plate, L.project, plates) })
      : noPicture(`place:${l.name}`, "plate", plate),
    h("div", { class: "card-title" }, l.name),
    h("div", { class: "row wrap lib-acts" },
      button("Edit", { small: true, title: `Edit ${l.name}`, onClick: () => openLocationForm(formCtx(), l.name) }),
      moreMenu(l.name, [...(plate && plate.exists ? [reviewItem(L.ctx, `location:${l.name}`, `${l.name}'s plate`), plate.kind === "image" ? describeItem(L.ctx, "location", l.name) : null, swapItem("location", l), planItem("location", l)] : []),
        stateItem(state), activityItem(L.ctx, `location:${l.name}`, l.name)])),
    state,
    facts([["about", withMaker("location", l, "about")], ["locks", lockLinks(l.locks)]]),
    sourceLine(l, L.data.assets.library, L.project),
    missingPress("location", l),
    othersFor(L.data.assets.library, plate, { href }),
    plate && plate.exists ? h("div", { class: "row wrap" }, inLibrary(plate, { tags: ["location"], locations: [l.name], ...(l.about ? { about: l.about } : {}) }, `${l.name}'s plate`)) : null));
}

function sectionHead(title, count, actions) {
  return h("div", { class: "section-head" }, h("h2", { class: "section-title" }, titled(title)), h("span", { class: "count" }, count),
    actions ? h("div", { class: "row right" }, actions) : null);
}

// ----------------------------------------------------------------------------- look and locks
function lockRow(k) {
  const L = live;
  return h("div", { class: "as-item", dataset: { item: `lock:${k.id}` } },
    h("div", { class: "row wrap as-item-head" },
      h("span", { class: "mono" }, k.id),
      h("span", { class: "as-kind" }, LOCK_WORDS[k.kind] || k.kind),
      k.owner ? h("span", { class: "muted" }, k.owner) : h("span", { class: "faint" }, "no owner"),
      k.title ? h("span", { class: "card-title" }, k.title) : null,
      h("span", { class: "spacer" }),
      button("Edit", { small: true, title: `Edit lock ${k.id} and see its history`, onClick: () => openLockForm(formCtx(), k.id) }),
      moreMenu(`lock ${k.id}`, [activityItem(L.ctx, `lock:${k.id}`, `lock ${k.id}`)])),
    h("blockquote", { class: "as-words" }, k.text || ""),
    h("div", { class: "row wrap" },
      stateControl({ op: "lock.state", fixed: { id: k.id }, state: k.state, log: k.state_log, label: `lock ${k.id}` }),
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
    const head = h("div", { class: "row wrap" }, h("span", { class: "lib-look-title" }, sc.name || sc.id), h("span", { class: "mono small faint" }, sc.id));
    if (!versions.length) return add(host, head, h("div", { class: "small faint" }, "No look references yet."));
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
  return h("div", { class: "section", dataset: { item: "section:locks" } },
    sectionHead("Locks", locks.length, button("Add a lock", { small: true, onClick: () => openLockForm(formCtx(), null) })),
    h("p", { class: "small muted as-lede" }, "A lock is exact words that every prompt it applies to should carry: the lens for the whole world, a place's light, a cast member's voice and behaviour. A locked lock missing from a job's prompt shows as a notice on that job; it never stops a run."),
    locks.length ? h("div", { class: "as-list" }, locks.map(lockRow)) : emptyState("No locks yet."),
    scenes.length ? h("h3", { class: "as-sub as-gap" }, "Style references by scene") : null,
    scenes.length ? h("div", { class: "col" }, scenes.map(lookVersions)) : null);
}

// ----------------------------------------------------------------------------- voices and sound
function voicesSection(d) {
  const voices = arr(d.assets.voices);
  const sounds = arr(d.assets.library).filter((e) => !e.wanted && e.kind === "audio");
  return h("div", { class: "section", dataset: { item: "section:voices" } },
    sectionHead("Voices and sound", voices.length),
    voices.length
      ? h("div", { class: "as-list" }, voices.map((v) => h("div", { class: "as-item as-voice", dataset: { item: `voice:${v.name}` } },
          h("span", { class: "card-title" }, v.name),
          h("span", {}, v.voice_name || v.voice_id ? [v.voice_name || "", v.voice_id ? h("span", { class: "mono faint" }, ` ${v.voice_id}`) : null] : h("span", { class: "faint" }, "no voice chosen")),
          v.voice && v.voice.exists && v.voice.url
            ? h("audio", { src: v.voice.url, controls: true, preload: "none", attrs: { "aria-label": `${v.name}'s voice clip` } })
            : h("span", { class: "small faint" }, "no voice clip"),
          h("span", { class: "small muted" }, `cast member ${v.state || "draft"}`),
          arr(v.locks).length ? h("span", { class: "small" }, "locks ", lockLinks(v.locks)) : h("span", { class: "small faint" }, "no locks"),
          button("Edit", { small: true, title: `Edit ${v.name}'s voice`, onClick: () => openCastForm(formCtx(), v.name) }))))
      : emptyState("No cast, so no voices yet."),
    sounds.length ? h("h3", { class: "as-sub as-gap" }, "Sound references") : null,
    sounds.length ? h("div", { class: "as-libgrid" }, sounds.map(libraryRow)) : null,
    h("p", { class: "small faint as-gap" }, "Each line's sound and the sound under the film are laid on Cut. ", h("a", { href: href("cut") }, "Open Cut")));
}

// ----------------------------------------------------------------------------- guides
function rungCell(g, rung) {
  const r = g.rungs && g.rungs[rung];
  const name = rung === "previs" ? "pre-vis" : rung;
  if (!r || !r.needed) return h("div", { class: "small faint" }, `no ${name} on a ${g.track} track`);
  const c = r.current;
  const file = c && c.file;
  return h("div", { class: "as-rung", dataset: { item: `rung:${g.scene}/${rung}` } },
    h("div", { class: "row wrap" },
      h("span", { class: "card-title" }, r.own_job || name),
      c ? h("span", { class: "small mono" }, [c.v, c.mark].filter(Boolean).join(", ")) : h("span", { class: "red small" }, "no version yet"),
      h("span", { class: "small faint" }, `${r.versions} ${r.versions === 1 ? "version" : "versions"}`)),
    c && c.date ? h("div", { class: "small faint" }, fmt.date(c.date)) : null,
    file && file.exists ? button(`Watch ${c.v}`, { small: true, onClick: () => openFile(file, live.project) }) : null);
}

function guidesSection(d) {
  const guides = arr(d.assets.guides);
  return h("div", { class: "section", dataset: { item: "section:guides" } },
    sectionHead("Guides", guides.length),
    h("p", { class: "small muted as-lede" }, "Each scene's pre-vis and blockout, by its track: each is its own job with its own versions. A guide is moving blocks and a moving camera. A run can go without one."),
    guides.length
      ? h("div", { class: "as-list" }, guides.map((g) => h("div", { class: "as-item as-guide" },
          h("div", {}, h("div", { class: "card-title" }, g.name || g.scene), h("div", { class: "small faint" }, `${g.scene} · ${g.track} track`)),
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
    if (c && c.sheet_file && c.sheet_file.exists && !out.some((o) => o.file.path === c.sheet_file.path)) out.push({ what: `${n}'s sheet`, of: n, file: c.sheet_file });
    sources(c, n);
  }
  for (const n of arr(e.locations)) {
    const l = arr(model.locations).find((x) => x.name === n);
    if (l && l.plate_file && l.plate_file.exists) out.push({ what: `${n}'s plate`, of: n, file: l.plate_file });
    sources(l, n);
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
      relabel(btn, "Copied");
      setTimeout(() => { if (btn.isConnected) relabel(btn, words); }, 1600);
    }
    return true;
  } catch {
    row.appendChild(h("span", { class: "small amber as-copy-said", attrs: { role: "status" } }, "The browser would not copy. The prompt is selected: copy it by hand."));
    const pre = row.closest(".as-item") && row.closest(".as-item").querySelector(".as-prompt");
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
  if (res.change && res.change.n) toastUndo(formCtx(), said, { n: res.change.n });
  else toast(said, "ok");
  if (done) done();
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
  fillWith(file, (path) => ({ op: "ref.fill", id: e.id, file: path, ...more }), `${e.id} is filled.`, out, () => { live.typed.delete(`surface:${e.id}`); live.typed.delete(`uses:${e.id}`); });
}

const OWN = "Use my own picture";
/** The press that takes a file from this PC: `take(file)` gets it. */
function ownButton(words, take, { kind = "image", title } = {}) {
  const input = h("input", {
    type: "file", accept: ACCEPT_BY_KIND[kind] || ACCEPT, class: "lib-hidden", attrs: { tabindex: "-1", "aria-hidden": "true" },
    on: { change: () => { const f = input.files[0]; input.value = ""; if (f) take(f); } },
  });
  return h("span", { class: "as-own" }, button(words, { small: true, title, onClick: () => input.click() }), input);
}

/** Under More, for one whose sheet or plate is there: another picture in its place. */
const swapItem = (kind, x) => (x.state === "locked" ? null : ["Use another picture", () => {
  const input = h("input", { type: "file", accept: ACCEPT_BY_KIND.image, on: { change: () => { if (input.files[0]) ownPicture(kind, x, input.files[0], h("div", {})); } } });
  input.click();
}]);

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

/** Make a file of the director's the sheet or plate of a cast member or place (kind location): through the wanted entry that
 * stands for it, else straight; in place of the one that is there. The file it had stays. */
function ownPicture(kind, x, file, out) {
  const what = kind === "cast" ? "sheet" : "plate";
  if (pictureThere(x[what])) return void fillWith(file, (path) => ({ op: `${kind}.set`, name: x.name, [what]: path }), `${x.name} has a new ${what}. The old file stays.`, out);
  const e = standsFor(live.data.assets, x);
  if (e) return void ownFill(e, file, out);
  fillWith(file, (path) => ({ op: `${kind}.fill`, name: x.name, file: path }), `${x.name}'s ${what} is set.`, out);
}

/** A picture from this PC, before it is said what it is of: one question, then it is in its place. */
function openOwn(file) {
  const L = live;
  const a = L.data.assets;
  const all = [...arr(a.cast).map((x) => ["cast", x, "sheet"]), ...arr(a.places).map((x) => ["location", x, "plate"])].filter(([, x]) => x.state !== "locked");
  const of = (there) => all.filter(([, x, what]) => pictureThere(x[what]) === there)
    .map(([kind, x, what]) => ({ words: `${x.name}'s ${what}${there ? " (in place of the one it has)" : ""}`, run: (out) => ownPicture(kind, x, file, out) }));
  const jobs = of(false); // what is missing first; what would take the place of a picture last
  const standing = new Set(missing(a).map(([, x]) => (standsFor(a, x) || {}).id));
  for (const e of arr(a.library)) if (e.wanted && e.kind === "image" && !standing.has(e.id)) jobs.push({ words: `The wanted picture ${e.id}, ${e.about || "not described"}`, run: (out) => ownFill(e, file, out) });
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
    actions: [{ label: "Cancel", kind: "ghost" }, { label: "Use it", kind: "primary", onClick: (close) => {
      close();
      jobs[Number(what.value)].run(h("div", {}));
    } }],
    onClose: () => { URL.revokeObjectURL(url); L.modals -= 1; if (live === L) release(); },
  });
}

const addOwn = () => ownButton("Add my own picture", openOwn, { title: "A picture you made or found: choose the file, then say what it is" });

/** Where a wanted file is dropped or chosen; `take(file)` gets it. */
function dropBox(kind, take) {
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
  }, h("span", { class: "muted small" }, `Drop the ${kind} here`), button("Choose the file", { small: true, onClick: () => input.click() }), input);
  return drop;
}

/** A picture of one cast member's face alone: what every other picture of them is matched to (pictures.faces). */
const isFace = (e, name) => e.kind === "image" && arr(e.tags).includes("face") && arr(e.cast).length === 1 && e.cast[0] === name;
/** The faces still to be made that this picture is matched to. */
const faceFirst = (e) => (arr(e.tags).includes("face") ? [] : arr(live.data.assets.library).filter((f) => f.wanted && f.id !== e.id && arr(e.cast).some((n) => isFace(f, n))));

/** A wanted row folded to one line: `line` stands always, `more()` under it once it is open. The one the address names is
 * open, and so are all when there are few. */
function foldRow(key, title, line, more, take) {
  const L = live;
  const open = L.open.get(key) ?? (L.few || L.ctx.item === key);
  const row = h("div", { class: "as-item", dataset: { item: key } });
  if (take) takesDrop(row, take);
  const toggle = h("button", { type: "button", class: "as-fold", attrs: { "aria-expanded": String(open) }, on: { click: () => {
    L.open.set(key, !open);
    const next = foldRow(key, title, line, more, take);
    if (row.classList.contains("as-marked")) next.classList.add("as-marked");
    row.replaceWith(next);
    L.rowSizes.observe(next);
    next.querySelector(".as-fold").focus();
  } } }, title);
  return add(row, h("div", { class: "row wrap as-item-head" }, toggle, line(open)), open ? more() : null);
}

/** Whether this PC can make it: its row then keeps the drop box folded under "Made elsewhere". */
const makesHere = (e) => e.kind === "image" && (!e.route || e.route === "krea2") && !e.by_hand_only;

function wantedRow(e, model) {
  const L = live;
  const n = arr(e.candidates).filter((c) => !c.removed).length;
  const title = [h("span", { class: "mono" }, e.id), " ", h("span", { class: "card-title" }, (e.parent && e.parent.change) || e.about || "")];
  const out = h("div", { class: "fm-out" });
  return foldRow(`library:${e.id}`, title, (open) => [
    h("span", { class: "as-kind" }, `wanted ${e.kind}${byHand(e) ? ", made by hand" : ""}`),
    n ? h("span", { class: "small" }, `${n} to choose from`) : null,
    h("span", { class: "spacer" }),
    open && !makesHere(e) ? null : ownButton(e.kind === "image" ? OWN : "Use my own file", (f) => ownFill(e, f, out), { kind: e.kind, title: "A file you made yourself, in ComfyUI or anywhere else" }),
    ...(open ? [
      button("Edit", { small: true, title: `Edit ${e.id}`, onClick: () => openLibraryForm(formCtx(), e.id) }),
      moreMenu(`wanted ${e.id}`, [activityItem(L.ctx, `library:${e.id}`, `wanted ${e.id}`)])]
      : [e.kind === "image" && !n && !e.by_hand_only && (!e.route || e.route === "krea2") ? makePresses(formCtx(), e, { out, model }) : null]),
    out,
  ], () => wantedBody(e, model), (f) => ownFill(e, f, out));
}

function wantedBody(e, model) {
  const L = live;
  const attach = e.route === "krea2" ? [] : attachList(e, model); // that route sends words only
  const surface = kept(`surface:${e.id}`, h("input", { class: "input", type: "text", placeholder: e.route === "nano-banana-3" ? "Gemini app" : "" }));
  const uses = kept(`uses:${e.id}`, h("input", { class: "input narrow", type: "number", min: "0", step: "1" }));
  const out = h("div", { class: "fm-out" });
  const hand = h("div", { class: "fm-out" });
  const copyBtn = byHand(e) && !e.prompt && e.own_words ? handOwn(formCtx(), e, { out: hand, model }) : byHand(e) ? handButton(formCtx(), e, { refs: attach.length, copy: (b) => copyPrompt(e, b), out: hand })
    : button("Copy prompt", { small: true, disabled: !e.prompt, onClick: (ev) => copyPrompt(e, ev.currentTarget) });
  const drop = dropBox(e.kind, (f) => fillWanted(e, f, surface, uses, out));
  const made = h("div", { class: "as-fill" }, field("Made on", surface), field("Generations it took", uses), drop);
  const here = makesHere(e);
  return [
    choices(formCtx(), e, { model }),
    facts([
      ["route", e.route ? ROUTE_WORDS[e.route] || e.route : h("span", { class: "faint" }, "not chosen")],
      ["for", [arr(e.cast).join(", "), arr(e.locations).join(", "), arr(e.scenes).join(", ")].filter(Boolean).join("; ")],
      ["tags", arr(e.tags).join(", ")],
    ]),
    madeFor(formCtx(), e, { href, model }),
    e.prompt ? h("pre", { class: "as-prompt" }, e.sent || e.prompt) : e.own_words ? ownWords(e) : h("p", { class: "small faint" }, `No prompt written yet.${e.write ? "" : " Edit adds one."}`),
    styleInstead(formCtx(), e, { styles: L.data.assets.styles, out, model }),
    pictureStyle(formCtx(), e, { styles: L.data.assets.styles, out, model }),
    promptBlock(formCtx(), e),
    makeBlock(formCtx(), e, { href, model, looks: L.data.assets.looks }),
    here ? elsewhere(e, copyBtn, made) : h("div", { class: "as-made" }, h("div", { class: "row wrap" }, copyBtn, byHand(e) ? handMore(formCtx(), e, { out: hand, model }) : null,
      attach.length
        ? h("span", { class: "small" }, h("span", { class: "muted" }, "Attach: "), attach.map((a, i) => [i ? ", " : "", h("a", { href: a.file.url, target: "_blank", rel: "noopener" }, a.what)]))
        : e.route === "nano-banana-3" && !faceFirst(e).length ? h("span", { class: "small faint" }, "Nothing to attach: it names no cast member or place with a picture.") : null,
      faceFirst(e).map((f) => h("span", { class: "small amber" }, "Make ", h("a", { href: href("assets", `library:${f.id}`) }, `${f.cast[0]}'s face`), " first: this picture is matched to it."))),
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

/** The picture a cast member (kind cast) or place has none of: its words, and the drop that fills its sheet or plate. */
function pictureRow(kind, x, library) {
  const cast = kind === "cast";
  const [what, names] = cast ? ["sheet", "cast"] : ["plate", "locations"];
  const lost = x[what];
  const item = `${kind}:${x.name}`;
  const key = `${cast ? "cast" : "location"}:${x.name}`; // the ledger's name of it, as on its card
  const out = h("div", { class: "fm-out" });
  const own = x.state === "locked" ? null : (f) => ownPicture(cast ? "cast" : "location", x, f, out);
  const named = library.filter((e) => e.kind === "image" && arr(e[names]).includes(x.name));
  const make = () => makeMissing(formCtx(), cast ? "cast" : "location", x, { model: live.data.model, out, href, plan: planPress(cast ? "cast" : "location", x) });
  return foldRow(`wanted:${item}`, h("span", { class: "card-title" }, `${x.name}'s ${what}`), (open) => [
      h("span", { class: "as-kind" }, "wanted image"),
      h("span", { class: "spacer" }),
      own && !open ? ownButton(OWN, own, { title: `It becomes ${x.name}'s ${what}` }) : null,
      ...(open ? [button("Edit", { small: true, title: `Edit ${x.name}`, onClick: () => (cast ? openCastForm : openLocationForm)(formCtx(), x.name) }),
      moreMenu(`${x.name}'s ${what}`, [activityItem(live.ctx, key, x.name)])] : [x.about ? null : h("span", { class: "small faint" }, "nothing written yet"), make()]), out], () => [
    lost ? h("p", { class: "small amber" }, `Its ${what} ${lost.path} is ${lost.exists ? "a folder, not a picture" : "not there any more"}.`) : null,
    x.about ? h("p", { class: "small" }, x.about) : h("p", { class: "small faint" }, "Nothing written about it yet. Edit adds it."),
    named.length
      ? h("div", { class: "small" }, h("span", { class: "muted" }, "In the library for it: "),
          named.map((e, i) => [i ? ", " : "", h("a", { href: href("assets", `library:${e.id}`) }, e.id), e.wanted ? " (wanted)" : ""]),
          named.some((e) => !e.wanted) ? h("span", { class: "muted" }, `. Edit can make one its ${what}.`) : null)
      : null,
    missingWords(x),
    make(),
    h("p", { class: "small" }, h("a", { href: href("assets", item) }, `${x.name}'s card`)),
    x.state === "locked"
      ? h("p", { class: "small" }, `${x.name} is locked, so its ${what} cannot be set. `, h("a", { href: href("assets", item) }, "Unlock it first."))
      : dropBox("image", own)], own);
}

const FEW = 3; // wanted rows that need no folding
/** The wanted entry that stands for a missing sheet or plate: the two are one thing, and one row. */
const standsFor = (a, x) => arr(a.library).find((e) => e.wanted && x.make && e.id === x.make.entry) || null;
const missing = (a) => [...arr(a.cast).filter((c) => !pictureThere(c.sheet)).map((x) => ["cast", x]), ...arr(a.places).filter((l) => !pictureThere(l.plate)).map((x) => ["place", x])];
const wantedCount = (a) => arr(a.library).filter((e) => e.wanted).length + missing(a).filter(([, x]) => !standsFor(a, x)).length;

function wantedSection(d) {
  const library = arr(d.assets.library);
  const wanted = library.filter((e) => e.wanted);
  live.few = wantedCount(d.assets) <= FEW;
  const row = (e) => onDemand(`library:${e.id}`, live.few ? 260 : 58, () => wantedRow(e, d.model));
  const shown = new Set();
  const pictures = missing(d.assets).map(([kind, x]) => {
    const e = standsFor(d.assets, x);
    if (!e) return pictureRow(kind, x, library);
    shown.add(e.id);
    const first = faceFirst(e).filter((f) => !shown.has(f.id)); // the face stands before the sheet that is matched to it
    for (const f of first) shown.add(f.id);
    return [first.map(row), h("div", { dataset: { item: `wanted:${kind}:${x.name}` } }, row(e))]; // its address stays
  });
  return h("div", { class: "section", dataset: { item: "section:wanted" } },
    sectionHead("Wanted", wantedCount(d.assets), button("Add a wanted asset", { small: true, onClick: () => openWantedAdd(formCtx()) })),
    h("p", { class: "small muted as-lede" }, "A picture or file the shots need that does not exist yet: its prompt and how it will be made. A cast member or place with no picture yet comes first. Nano Banana 3 pictures are made by hand in Google's own app; drop the result back here."),
    pictures.length + wanted.length ? h("div", { class: "as-list" }, pictures, wanted.filter((e) => !shown.has(e.id)).map(row)) : emptyState("Nothing is wanted."));
}

// ----------------------------------------------------------------------------- library
function libraryRow(e) {
  const L = live;
  const file = e.file || { exists: false, kind: e.kind, name: e.path || e.id, path: e.path };
  const reports = reportsBlock(L.ctx, `library:${e.id}`);
  const out = h("div", { class: "fm-out" });
  return h("div", { class: "as-lib", dataset: { item: `library:${e.id}` } },
    e.kind === "audio" && file.url
      ? h("div", { class: "thumb placeholder lib-audiobox" }, h("audio", { src: file.url, controls: true, preload: "none", attrs: { "aria-label": `${e.id}, ${file.name}` } }))
      : mediaThumb(file, { onClick: file.exists ? () => openFile(file, L.project, undefined) : undefined }),
    h("div", { class: "as-lib-body" },
      h("div", { class: "row wrap" },
        h("span", { class: "mono small" }, e.id),
        h("span", { class: "card-title truncate", title: e.path || "" }, file.name),
        h("span", { class: "row right" }, button("Edit", { small: true, title: `Edit ${e.id}`, onClick: () => openLibraryForm(formCtx(), e.id) }),
        moreMenu(`Library ${e.id}`, [...(file.url && (e.kind === "image" || e.kind === "video") ? [
          e.made && file.exists ? ["New version of this picture", () => openNewLook(formCtx(), `library:${e.id}`, `library ${e.id}`, file, { href })] : null,
          lookToSave(formCtx(), e, { href, model: L.data.model, out }),
          reviewItem(L.ctx, `library:${e.id}`, `Library ${e.id}`),
          e.kind === "image" ? describeItem(L.ctx, "library", e.id) : null,
          e.kind === "video" && L.film ? clipItem(L.ctx, "Start an idea from this clip", e.id) : null] : []),
          activityItem(L.ctx, `library:${e.id}`, `Library ${e.id}`)]))),
      out,
      e.about ? h("div", { class: "small" }, e.about) : h("div", { class: "small faint" }, "nothing written about it yet"),
      facts([["tags", arr(e.tags).join(", ")], ["cast", arr(e.cast).join(", ")], ["places", arr(e.locations).join(", ")], ["scenes", arr(e.scenes).join(", ")],
        ["used by", arr(e.used_by).join(", ")],
        ...(e.made ? [] : [["route", e.route ? ROUTE_WORDS[e.route] || e.route : ""], ["made on", e.surface],
          ["generations", e.uses === null || e.uses === undefined ? "" : String(e.uses)]])]),
      sourceLine(e, L.data.assets.library, L.project),
      madeFor(formCtx(), e, { href, model: L.data.model }),
      newLooks(L.data.assets.library, (p) => p.of === `library:${e.id}`, { href }),
      madeBlock(formCtx(), e, { href, model: L.data.model }),
      choices(formCtx(), e, { model: L.data.model }),
      stateControl({ op: "ref.state", fixed: { id: e.id }, state: e.state, log: e.state_log, label: e.id }),
      reports.el));
}

function librarySection(d) {
  const lib = arr(d.assets.library).filter((e) => !e.wanted && e.kind !== "audio");
  return h("div", { class: "section", dataset: { item: "section:library" } },
    sectionHead("Library", lib.length),
    lib.length ? h("div", { class: "as-libgrid" }, lib.map((e) => onDemand(`library:${e.id}`, 420, () => libraryRow(e)))) : emptyState("The library is empty. Add to library on Assets, on a cast member, a place or an inbox file, gives a picture an id, tags and words."));
}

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
      roles.length ? button("Use as...", { small: true, onClick: () => useAs(f, roles, refs) }) : h("span", { class: "small faint" }, "view only"),
      f.exists ? button("Add to library", { small: true, onClick: () => openLibraryAdd(formCtx(), f) }) : null));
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
    actions: [{ label: "Cancel", kind: "ghost" }, { label: "Use it", kind: "primary", onClick: () => confirm() }],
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
  }, h("span", { class: "muted" }, "Drop pictures, video or audio here"), button("Choose files", { onClick: () => input.click() }), input);
  const reportHost = h("div", { class: "lib-report" });
  L.reportHost = reportHost;
  paintReport(reportHost);
  const dismiss = L.report.length && !L.uploading
    ? button("Clear this list", { kind: "ghost", small: true, onClick: () => { L.report = []; paintReport(reportHost); dismiss.remove(); } })
    : null;
  return section("Inbox", { count: files.length },
    drop, reportHost, dismiss,
    files.length ? h("div", { class: "grid thumbs lib-inbox" }, files.map((f) => inboxCard(f, files, refs))) : emptyState("The inbox is empty. Drop files above to add them."));
}

// ----------------------------------------------------------------------------- page
function picturesPage(d) {
  return h("div", { class: "as-page" }, assetPages(href, wantedCount(d.assets), "pictures", addOwn()), wantedSection(d),
    looksSection(formCtx(), arr(d.assets.looks), d.assets.look_use || {}, { href, model: d.model }), librarySection(d));
}

function buildPage(d) {
  const L = live;
  const a = d.assets;
  const cast = arr(a.cast);
  const places = arr(a.places);
  const sheets = cast.map((c) => c.sheet).filter(Boolean);
  const plates = places.map((l) => l.plate).filter(Boolean);
  const loose = d.refs.loose || [];
  return h("div", { class: "as-page" },
    assetPages(href, wantedCount(d.assets), "assets", addOwn()),
    d.draftFrom && !cast.length && !places.length && !arr(a.library).some((e) => e.wanted)
      ? h("div", { class: "row wrap" },
          h("span", { class: "muted" }, "Nothing is listed for this film yet."),
          draftButton(L.ctx, "assets-from-script", d.draftFrom, `Draft the list from the ${d.draftWord}`))
      : null,
    stylesSection(formCtx(), a, { href, model: d.model, dropBox }),
    readinessSection(d),
    h("div", { class: "section", dataset: { item: "section:cast" } },
      sectionHead("Cast", cast.length, button("Add a cast member", { small: true, onClick: () => openCastForm(formCtx(), null) })),
      cast.length ? h("div", { class: "grid lib-refgrid" }, cast.map((c) => castCard(c, sheets))) : emptyState("No cast yet. Add one in words, or put a character sheet in the inbox below and use it as a cast sheet.")),
    h("div", { class: "section", dataset: { item: "section:places" } },
      sectionHead("Places", places.length, button("Add a place", { small: true, onClick: () => openLocationForm(formCtx(), null) })),
      places.length ? h("div", { class: "grid lib-refgrid" }, places.map((l) => placeCard(l, plates))) : emptyState("No places yet. Add one in words, or put a plate in the inbox below and use it as a place plate.")),
    locksSection(d),
    voicesSection(d),
    guidesSection(d),
    inboxSection(d.refs),
    loose.length
      ? section("Loose files", { count: loose.length },
          h("p", { class: "small muted lib-loose-note" }, "In the references folder, not named by any cast member, place or version."),
          fileGrid(loose, { project: L.project }))
      : null);
}

export default {
  async mount(el, ctx) {
    const L = {
      el, project: ctx.project, film: ctx.film || null, ctx, data: null, sig: "", chosen: new Map(), cache: new Map(), resolved: new Map(), showAll: new Set(),
      uploading: false, modals: 0, deferred: false, deferForce: false, refreshing: false, again: false, againForce: false,
      report: [], reportHost: null, seq: 0, marked: null, pictures: null,
      typed: new Map(), open: new Map(), few: true, heights: new Map(), drawer: null,
    };
    live = L;
    showNamed(L);
    // a file dropped beside a drop zone would make the browser open it and leave the desk
    const carriesFiles = (e) => !!e.dataTransfer && [...(e.dataTransfer.types || [])].includes("Files");
    L.dragGuard = (e) => { if (carriesFiles(e)) e.preventDefault(); };
    document.addEventListener("dragover", L.dragGuard);
    document.addEventListener("drop", L.dragGuard);
    el.appendChild(h("div", { class: "muted" }, spinner(), " Reading the assets..."));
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
    const turned = !!live.data && isPictures(ctx.item, live.data.assets) !== live.pictures;
    await refresh((came && showNamed(live)) || turned);
  },

  unmount() {
    if (live && live.dragGuard) {
      document.removeEventListener("dragover", live.dragGuard);
      document.removeEventListener("drop", live.dragGuard);
    }
    if (live && live.drawer) {
      live.drawer.disconnect();
      live.rowSizes.disconnect();
    }
    live = null;
  },
};
