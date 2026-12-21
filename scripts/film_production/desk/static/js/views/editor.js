// Film Desk: the editor (#/p/<name>/editor[/<scene or "project">/<part>]). The whole build on one screen: one column per scene,
// left to right, one row per part; the project-scope parts sit in a band above. One cell is selected; the inspector below it
// shows that cell's facts and items, with a way into its screen and its discussion. The selection lives in the hash.

import { api } from "../api.js";
import { h, add, clear, pill, button, emptyState, errorText, mediaThumb, openFile, spinner, overlayOpen, discussButton } from "../ui.js";
import { editControl, openTextForm, openSceneForm, openJobAdd, openCastForm, openLocationForm } from "../forms.js";

const enc = encodeURIComponent;
const NAV_KEYS = ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"];
// The existing pill words (storyboard.js): "waiting on you", "approved", "rejected". A cell that is empty reads "not started".
const STATE_WORDS = { none: "not started", draft: "draft", waiting: "waiting on you", approved: "approved", rejected: "rejected" };
const ITEM_WORDS = { ...STATE_WORDS, none: "no verdict" };

let live = null;
// live: {el, project, ctx, data, sig, rev, req, root, band, scroll, empty, insp, paintSig, inspSig, sel, cells: Map, focusLabel}

// ----------------------------------------------------------------------------- small helpers
const arr = (x) => (Array.isArray(x) ? x : []);
const cellKey = (scene, part) => `${scene}\t${part}`;
const hashRoute = (x) => (typeof x === "string" && x.startsWith("#/") ? x : null);
const revOf = (ctx) => (ctx && ctx.data ? ctx.data.rev : undefined);
const count0 = (x) => (Number.isFinite(x) && x > 0 ? x : 0);
const secs = (x) => (Number.isFinite(x) ? `${Number(Number(x).toFixed(2))} s` : "");
const selHash = (project, sel) => `#/p/${enc(project)}/editor/${enc(sel.scene)}/${enc(sel.part)}`;

function keyed(el, key) {
  el.dataset.key = key;
  return el;
}

// ----------------------------------------------------------------------------- data
function normItem(i) {
  return {
    key: typeof i.key === "string" && i.key ? i.key : null,
    label: String(i.label || i.key || ""),
    state: typeof i.state === "string" && i.state ? i.state : null,
    thumb: i.thumb && typeof i.thumb === "object" ? i.thumb : null,
    link: hashRoute(i.link),
    stale: count0(i.stale),
    flags: count0(i.flags),
    // a package item (one job): its target, its grade and the problems its compile finds now (null: not compiled)
    pkg: Object.hasOwn(i, "grade") ? { target: i.target ? String(i.target) : "", grade: i.grade ? String(i.grade) : "", problems: Number.isFinite(i.problems) ? i.problems : null } : null,
  };
}

/** A cell the server did not send reads as an empty one: nothing to open, nothing to discuss. */
function normCell(c) {
  const cell = c && typeof c === "object" ? c : {};
  return {
    state: typeof cell.state === "string" && cell.state ? cell.state : "none",
    summary: typeof cell.summary === "string" ? cell.summary : "",
    version: cell.version === undefined || cell.version === null || cell.version === "" ? null : String(cell.version),
    count: Number.isFinite(cell.count) ? cell.count : null,
    thumb: cell.thumb && typeof cell.thumb === "object" ? cell.thumb : null,
    items: arr(cell.items).filter((i) => i && (i.label || i.key)).map(normItem),
    more: Number.isFinite(cell.more) && cell.more > 0 ? cell.more : 0,
    link: hashRoute(cell.link),
    thread: typeof cell.thread === "string" && cell.thread ? cell.thread : null,
    stale: count0(cell.stale),
    flags: count0(cell.flags),
  };
}

function normalize(raw) {
  const data = raw && typeof raw === "object" ? raw : {};
  const parts = arr(data.parts).filter((p) => p && p.id).map((p) => ({ id: String(p.id), label: String(p.label || p.id), scope: p.scope === "project" ? "project" : "scene" }));
  const pparts = parts.filter((p) => p.scope === "project");
  const sparts = parts.filter((p) => p.scope === "scene");
  const pcells = {};
  for (const p of pparts) pcells[p.id] = normCell(data.project_cells && data.project_cells[p.id]);
  const scenes = arr(data.scenes).filter((s) => s && s.id).map((s, i) => {
    const cells = {};
    for (const p of sparts) cells[p.id] = normCell(s.cells && s.cells[p.id]);
    return { id: String(s.id), name: String(s.name || ""), order: Number.isFinite(s.order) ? s.order : i, length_s: s.length_s, track: s.track ? String(s.track) : "", cells, stale: count0(s.stale), flags: count0(s.flags) };
  });
  scenes.sort((a, b) => a.order - b.order); // stable: ties keep the server's order
  const proj = data.project && typeof data.project === "object" ? data.project : {};
  return { pparts, sparts, pcells, scenes, project: { stale: count0(proj.stale), flags: count0(proj.flags) } };
}

function sceneOf(L, id) {
  return L.data.scenes.find((s) => s.id === id) || null;
}

/** What the selection points at: {part, cell, scene (null for the project), name}, or null. */
function lookup(L, sel) {
  const d = L.data;
  if (!d || !sel) return null;
  if (sel.scene === "project") {
    const part = d.pparts.find((p) => p.id === sel.part);
    return part ? { part, cell: d.pcells[part.id], scene: null, name: `Project ${part.label}` } : null;
  }
  const scene = sceneOf(L, sel.scene);
  const part = d.sparts.find((p) => p.id === sel.part);
  return scene && part ? { part, cell: scene.cells[part.id], scene, name: `${scene.id} ${part.label}` } : null;
}

// ----------------------------------------------------------------------------- selection and the hash
/** The hash's parts when it is an editor route (#/p/<p>/editor/...), else null. */
function editorParts() {
  let parts;
  try {
    parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
  } catch {
    return null;
  }
  return parts[0] === "p" && parts[2] === "editor" ? parts : null;
}

function hashSel() {
  const parts = editorParts();
  return parts && parts[3] ? { scene: parts[3], part: parts[4] || null } : null;
}

/** A wanted selection made real: a scene alone means its first part. Null when it names nothing the data holds. */
function resolve(d, want) {
  if (!want) return null;
  if (want.scene === "project") {
    const p = d.pparts.find((x) => x.id === want.part) || (want.part ? null : d.pparts[0]);
    return p ? { scene: "project", part: p.id } : null;
  }
  if (!d.scenes.some((s) => s.id === want.scene)) return null;
  const p = d.sparts.find((x) => x.id === want.part) || (want.part ? null : d.sparts[0]);
  return p ? { scene: want.scene, part: p.id } : null;
}

/** The first cell in reading order. */
function defaultSel(d) {
  if (d.pparts.length) return { scene: "project", part: d.pparts[0].id };
  if (d.scenes.length && d.sparts.length) return { scene: d.scenes[0].id, part: d.sparts[0].id };
  return null;
}

/** Replace the hash with the selection: moving the selection does not stack history entries. */
function writeHash(L) {
  if (!L.sel) return;
  const want = selHash(L.project, L.sel);
  if (location.hash !== want) history.replaceState(null, "", want);
}

/** Take the selection from the hash (else keep it, else the first cell), and show it. */
function applySelection(L) {
  const want = hashSel();
  let sel = resolve(L.data, want);
  if (!sel) sel = (!want && L.sel && resolve(L.data, L.sel)) || defaultSel(L.data);
  L.sel = sel;
  // the hash always names the selected cell (a reload or a copied link keeps it): a bare route, a scene alone, or a cell
  // that is gone is rewritten. Only on an editor route, so a route change away is never overwritten.
  const named = !!(want && sel && want.scene === sel.scene && want.part === sel.part);
  if (sel && !named && editorParts()) writeHash(L);
  markSelected(L);
  paintInspector(L);
  syncFocus(L);
}

function markSelected(L) {
  const on = L.sel ? cellKey(L.sel.scene, L.sel.part) : null;
  for (const [key, el] of L.cells) {
    const sel = key === on;
    el.classList.toggle("on", sel);
    el.setAttribute("aria-selected", sel ? "true" : "false");
    el.setAttribute("tabindex", sel ? "0" : "-1");
  }
}

function syncFocus(L) {
  const info = lookup(L, L.sel);
  const label = info ? `the editor: ${info.name}` : "the editor";
  if (label === L.focusLabel) return;
  L.focusLabel = label;
  if (typeof L.ctx.setFocus === "function") L.ctx.setFocus({ view: "editor", label });
}

function select(L, sel, { focus = false } = {}) {
  L.sel = sel;
  writeHash(L);
  markSelected(L);
  paintInspector(L);
  syncFocus(L);
  if (focus) {
    const el = L.cells.get(cellKey(sel.scene, sel.part));
    if (el) el.focus();
  }
}

function openCell(L, sel) {
  const info = lookup(L, sel);
  if (info && info.cell.link) L.ctx.navigate(info.cell.link);
}

/** The cell one key press away, null for none, undefined when the key is not a movement. */
function move(L, sel, key) {
  if (!NAV_KEYS.includes(key)) return undefined;
  const d = L.data;
  const inBand = sel.scene === "project";
  let r = inBand ? -1 : d.sparts.findIndex((p) => p.id === sel.part);
  let c = inBand ? d.pparts.findIndex((p) => p.id === sel.part) : d.scenes.findIndex((s) => s.id === sel.scene);
  if (c < 0 || (!inBand && r < 0)) return null;
  const len = inBand ? d.pparts.length : d.scenes.length;
  if (key === "ArrowLeft") c -= 1;
  else if (key === "ArrowRight") c += 1;
  else if (key === "Home") c = 0;
  else if (key === "End") c = len - 1;
  else if (key === "ArrowUp") {
    if (r === -1) return null;
    if (r > 0) r -= 1;
    else if (d.pparts.length) {
      r = -1;
      c = Math.min(c, d.pparts.length - 1);
    } else return null;
  } else if (r === -1) {
    // ArrowDown from the band
    if (!d.sparts.length || !d.scenes.length) return null;
    r = 0;
    c = Math.min(c, d.scenes.length - 1);
  } else r = Math.min(r + 1, d.sparts.length - 1);
  const rowLen = r === -1 ? d.pparts.length : d.scenes.length;
  c = Math.max(0, Math.min(c, rowLen - 1));
  return r === -1 ? { scene: "project", part: d.pparts[c].id } : { scene: d.scenes[c].id, part: d.sparts[r].id };
}

function onKey(L, e) {
  const el = e.target && e.target.closest ? e.target.closest(".ed-cell") : null;
  if (!el || !L.root.contains(el) || e.altKey || e.ctrlKey || e.metaKey) return;
  const sel = { scene: el.dataset.scene, part: el.dataset.part };
  if (e.key === "Enter") {
    e.preventDefault();
    return openCell(L, sel);
  }
  if (e.key === " ") {
    e.preventDefault();
    return select(L, sel, { focus: true });
  }
  const next = move(L, sel, e.key);
  if (next === undefined) return;
  e.preventDefault();
  if (next) select(L, next, { focus: true });
}

function onClick(L, e, open) {
  const el = e.target && e.target.closest ? e.target.closest(".ed-cell") : null;
  if (!el || !L.root.contains(el)) return;
  const sel = { scene: el.dataset.scene, part: el.dataset.part };
  select(L, sel);
  if (open) openCell(L, sel);
}

// ----------------------------------------------------------------------------- the grid
/** Out-of-date and flag counts as words plus a number, with a title that says what the number counts. Null when both are 0. */
function marks(o, cls = "") {
  const out = [];
  if (o.stale) out.push(h("span", { class: "ed-mark", title: `${o.stale} out of date: something this depends on changed after it was made` }, `out of date ${o.stale}`));
  if (o.flags) out.push(h("span", { class: "ed-mark", title: `${o.flags} open ${o.flags === 1 ? "flag" : "flags"} (open, or made into a task)` }, `${o.flags === 1 ? "flag" : "flags"} ${o.flags}`));
  return out.length ? h("div", { class: `ed-marks ${cls}`.trim() }, out) : null;
}

/** The same counts for a screen reader's label. */
function marksText(o) {
  return [o.stale ? `${o.stale} out of date` : "", o.flags ? `${o.flags} ${o.flags === 1 ? "flag" : "flags"}` : ""].filter(Boolean).join(", ");
}

function stateWords(cell) {
  return STATE_WORDS[cell.state] || cell.state;
}

function cellEl(L, sceneId, scopeName, part, cell, withLabel) {
  const empty = cell.state === "none";
  const summary = cell.summary || (empty ? STATE_WORDS.none : "");
  const el = h("div", {
    class: `ed-cell ${cell.state}${empty ? " empty" : ""}`,
    dataset: { scene: sceneId, part: part.id },
    attrs: {
      role: "gridcell", tabindex: "-1", "aria-selected": "false",
      "aria-label": `${scopeName}, ${part.label}: ${empty ? STATE_WORDS.none : stateWords(cell)}${summary && summary !== STATE_WORDS.none ? `. ${summary}` : ""}${marksText(cell) ? `. ${marksText(cell)}` : ""}`,
    },
  },
    withLabel ? h("div", { class: "ed-cell-label" }, part.label) : null,
    empty ? null : h("div", { class: "ed-cell-top" },
      pill(cell.state, stateWords(cell)),
      cell.count !== null ? h("span", { class: "ed-count mono small muted", title: "count" }, cell.count) : null),
    h("div", { class: `ed-sum small${empty ? " faint" : ""}` }, summary),
    marks(cell),
    cell.thumb ? mediaThumb(cell.thumb) : null);
  L.cells.set(cellKey(sceneId, part.id), el);
  return el;
}

function buildBand(L) {
  const d = L.data;
  clear(L.band);
  L.band.hidden = !d.pparts.length;
  if (!d.pparts.length) return;
  L.band.style.setProperty("--ed-bn", String(d.pparts.length));
  add(L.band,
    h("div", { class: "ed-bandlabel", attrs: { role: "rowheader" } }, h("span", {}, "Project"), marks(d.project, "ed-marks-head")),
    d.pparts.map((p) => cellEl(L, "project", "Project", p, d.pcells[p.id], true)));
}

function sceneHead(s) {
  const len = secs(s.length_s);
  return h("div", { class: "ed-colhead", attrs: { role: "columnheader" }, title: [s.id, s.name].filter(Boolean).join(": ") },
    h("div", { class: "row ed-colhead-top" },
      h("span", { class: "mono ed-sid" }, s.id),
      s.track ? h("span", { class: "small muted nowrap" }, `track ${s.track}`) : null),
    s.name ? h("div", { class: "ed-sname truncate" }, s.name) : null,
    len || s.stale || s.flags
      ? h("div", { class: "row ed-colhead-line small" }, len ? h("span", { class: "muted nowrap" }, len) : null, marks(s, "ed-marks-head"))
      : null);
}

function buildGrid(L) {
  const d = L.data;
  clear(L.scroll);
  clear(L.empty);
  L.scroll.hidden = !d.scenes.length;
  L.empty.hidden = !!d.scenes.length;
  if (!d.scenes.length) return add(L.empty, emptyState("No scenes yet."));
  const grid = h("div", { class: "ed-grid", attrs: { role: "presentation" } });
  grid.style.setProperty("--ed-n", String(d.scenes.length));
  add(grid, h("div", { class: "ed-row", attrs: { role: "row" } },
    h("div", { class: "ed-corner", attrs: { role: "columnheader" } }, "Part"),
    d.scenes.map(sceneHead)));
  for (const p of d.sparts) {
    add(grid, h("div", { class: "ed-row", attrs: { role: "row" } },
      h("div", { class: "ed-gutter", attrs: { role: "rowheader" } }, p.label),
      d.scenes.map((s) => cellEl(L, s.id, s.id, p, s.cells[p.id], false))));
  }
  add(L.scroll, grid);
}

// ----------------------------------------------------------------------------- the inspector
function focusEl(el) {
  if (!el) return;
  const target = el.matches("a[href], button") ? el : el.querySelector("a[href], button");
  if (target) target.focus({ preventScroll: true });
}

function fact(k, v) {
  return v === null || v === undefined || v === "" ? null : [h("dt", {}, k), h("dd", {}, String(v))];
}

/** A package item is named by its job (its key is "job:<id>"); its label is the whole line and stays in the title. */
function itemName(item) {
  return item.pkg && item.key && item.key.startsWith("job:") ? item.key.slice(4) : item.label;
}

function pkgLine(p) {
  const n = p.problems;
  const problems = n === null ? "not compiled" : `${n} ${n === 1 ? "problem" : "problems"}`;
  return h("div", { class: "ed-pkg small muted" },
    h("span", { title: "The video target this job is compiled for" }, p.target || "no target"),
    p.grade ? h("span", { title: "The job's grade" }, p.grade) : null,
    h("span", { class: n ? "ed-mark" : "", title: "What the target's compile finds wrong with this job's package now" }, problems));
}

function itemEl(L, item, i) {
  const pic = item.thumb ? mediaThumb(item.thumb) : null;
  return h("li", { class: "ed-item" },
    pic
      ? (item.link
          ? h("a", { class: "ed-item-pic", href: item.link, attrs: { tabindex: "-1", "aria-hidden": "true" } }, pic)
          : h("div", { class: "ed-item-pic" }, pic))
      : null,
    h("div", { class: "ed-item-main" },
      item.link
        ? keyed(h("a", { class: "ed-item-link", href: item.link, title: item.label }, itemName(item)), `item:${i}`)
        : h("span", { class: "ed-item-link", title: item.label }, itemName(item)),
      item.pkg ? pkgLine(item.pkg) : null,
      item.state && !item.pkg ? pill(item.state, ITEM_WORDS[item.state] || item.state) : null,
      marks(item)),
    item.key ? editItem(L, item, i) : null,
    item.key ? keyed(discussButton(L.ctx, item.key, item.label), `discuss:${item.key}`) : null);
}

/** An item's Edit: its form, by its key (a shot needs its scene: the selected cell's). */
function editItem(L, item, i) {
  const info = lookup(L, L.sel);
  const el = editControl(L.ctx, item.key, { scene: info && info.scene ? info.scene.id : null, link: item.link });
  return el ? keyed(el, `edit:${item.key}:${i}`) : null;
}

/** The cell's own Edit and Add: a new version of the beats or plan, the lists' Adds, the scene's form. */
function cellActions(L, info) {
  const { part, scene } = info;
  const ctx = L.ctx;
  const p = encodeURIComponent(L.project);
  const out = [];
  if (scene) out.push(keyed(button("Edit the scene", { small: true, onClick: () => openSceneForm(ctx, scene.id) }), "edit-scene"));
  if (scene && (part.id === "beats" || part.id === "plan")) {
    const d = L.ctx.data;
    const sc = d && arr(d.scenes).find((x) => x.id === scene.id);
    const r = sc && arr(sc.ladder).find((x) => x.rung === part.id);
    const cur = r && r.current;
    out.push(keyed(button("Write a new version", { small: true, onClick: () => openTextForm(ctx, scene.id, part.id, { textUrl: cur && cur.file ? cur.file.text_url : null, version: cur ? cur.v : null }) }), "new-version"));
  }
  if (scene && ["jobs", "package", "takes"].includes(part.id)) out.push(keyed(button("Add a job", { small: true, onClick: () => openJobAdd(ctx, scene.id) }), "add-job"));
  if (!scene && part.id === "cast") out.push(keyed(button("Add a cast member", { small: true, onClick: () => openCastForm(ctx, null) }), "add-cast"));
  if (!scene && part.id === "locations") out.push(keyed(button("Add a location", { small: true, onClick: () => openLocationForm(ctx, null) }), "add-location"));
  if (!scene && (part.id === "story" || part.id === "script")) out.push(keyed(h("a", { class: "btn small", href: `#/p/${p}/text` }, "Write a new version in Story"), "story-link"));
  if (scene && part.id === "sound") out.push(keyed(h("a", { class: "btn small", href: `#/p/${p}/timeline/${encodeURIComponent(scene.id)}` }, "Add a sound in Timeline"), "sound-link"));
  return out.length ? h("div", { class: "row wrap ed-insp-acts" }, out) : null;
}

function holdInspector(L) {
  if (L.hold) return;
  L.hold = setInterval(() => {
    if (live !== L) return clearInterval(L.hold);
    if (overlayOpen()) return;
    clearInterval(L.hold);
    L.hold = null;
    paintInspector(L);
  }, 200);
}

function paintInspector(L) {
  const info = lookup(L, L.sel);
  const sig = JSON.stringify([L.sel, info && info.cell, info && info.scene ? [info.scene.name, info.scene.length_s, info.scene.track] : null]);
  if (sig === L.inspSig) return;
  // a dialog or the lightbox may have been opened from here: redrawing under it would drop the opener it returns focus to.
  // Hold the repaint (inspSig stays stale) and take it up when the overlay is gone.
  if (overlayOpen()) return holdInspector(L);
  L.inspSig = sig;
  const active = document.activeElement;
  const mark = active && L.insp.contains(active) ? active.closest("[data-key]") : null;
  const focusKey = mark ? mark.dataset.key : null;
  clear(L.insp);
  L.insp.hidden = !info;
  if (!info) return;
  const { part, cell, scene, name } = info;
  const sceneFacts = scene ? [fact("Scene", [scene.id, scene.name].filter(Boolean).join(" · ")), fact("Length", secs(scene.length_s)), fact("Track", scene.track)] : [];
  const facts = [
    ...sceneFacts,
    fact("Part", part.label),
    fact("State", stateWords(cell)),
    fact("Version", cell.version),
    fact("Count", cell.count),
    fact("Summary", cell.summary),
    fact("Out of date", cell.stale || null),
    fact("Flags", cell.flags || null),
  ].filter(Boolean);
  const open = keyed(button("Open", { kind: "primary", small: true, disabled: !cell.link, onClick: () => openCell(L, L.sel) }), "open");
  open.setAttribute("aria-label", `Open ${name}`);
  add(L.insp,
    h("div", { class: "row wrap ed-insp-head" },
      h("h2", { class: "ed-insp-title" }, name),
      pill(cell.state, stateWords(cell)),
      h("span", { class: "spacer" }),
      open,
      cell.thread ? keyed(discussButton(L.ctx, cell.thread, name), `discuss:${cell.thread}`) : null),
    cellActions(L, info),
    h("div", { class: "ed-insp-facts" },
      h("dl", { class: "kv ed-kv" }, facts),
      cell.thumb
        ? (cell.thumb.exists
            ? keyed(h("button", { class: "ed-picbtn", type: "button", title: `Open the picture of ${name}`, attrs: { "aria-label": `Open the picture of ${name}` },
                on: { click: () => openFile(cell.thumb, L.project) } }, mediaThumb(cell.thumb)), "pic")
            : h("div", { class: "ed-picbtn" }, mediaThumb(cell.thumb)))
        : null),
    cell.items.length
      ? h("div", { class: "ed-insp-items" },
          h("h3", { class: "ed-h" }, "Items", h("span", { class: "count small faint" }, ` ${cell.items.length}${cell.more ? ` of ${cell.items.length + cell.more}` : ""}`)),
          h("ul", { class: "ed-items" }, cell.items.map((it, i) => itemEl(L, it, i))),
          cell.more ? h("p", { class: "small faint" }, `${cell.more} more. Open the screen to see them all.`) : null)
      : null);
  if (focusKey) focusEl([...L.insp.querySelectorAll("[data-key]")].find((e) => e.dataset.key === focusKey));
}

// ----------------------------------------------------------------------------- painting
function paint(L) {
  if (L.paintSig !== L.sig) {
    L.paintSig = L.sig;
    const viewTop = L.el.scrollTop;
    const { scrollLeft, scrollTop } = L.scroll;
    const bandLeft = L.band.scrollLeft;
    const active = document.activeElement;
    const focused = active && active.classList && active.classList.contains("ed-cell") && L.root.contains(active)
      ? cellKey(active.dataset.scene, active.dataset.part)
      : null;
    L.cells = new Map();
    buildBand(L);
    buildGrid(L);
    L.scroll.scrollLeft = scrollLeft;
    L.scroll.scrollTop = scrollTop;
    L.band.scrollLeft = bandLeft;
    L.el.scrollTop = viewTop;
    L.inspSig = null; // the cells it names are new
    applySelection(L);
    const again = focused ? L.cells.get(focused) : null;
    if (again) again.focus({ preventScroll: true });
    return;
  }
  applySelection(L);
}

function ensureRoot(L) {
  if (L.root.parentNode !== L.el) add(clear(L.el), L.root);
}

async function refresh(L) {
  const mine = ++L.req;
  const rev = revOf(L.ctx);
  const raw = await api.editor(L.project);
  if (live !== L || mine !== L.req) return;
  L.rev = rev;
  L.sig = JSON.stringify(raw);
  if (L.sig !== L.dataSig) {
    L.dataSig = L.sig;
    L.data = normalize(raw);
  }
  ensureRoot(L);
  paint(L);
}

function showError(L, e) {
  clear(L.el).appendChild(h("div", { class: "col" },
    h("div", { class: "banner red", attrs: { role: "alert" } }, errorText(e)),
    h("div", { class: "row" }, button("Try again", { small: true, onClick: () => retry(L) }))));
}

async function retry(L) {
  if (live !== L) return;
  clear(L.el).appendChild(h("div", { class: "muted" }, spinner(), " Loading the editor..."));
  try {
    await refresh(L);
  } catch (e) {
    if (live === L) showError(L, e);
  }
}

// ----------------------------------------------------------------------------- the view
export default {
  async mount(el, ctx) {
    const L = {
      el, project: ctx.project, ctx, data: null, sig: "", dataSig: null, rev: undefined, req: 0, paintSig: null, inspSig: null,
      sel: null, cells: new Map(), focusLabel: null, hold: null,
    };
    L.band = h("div", { class: "ed-band", attrs: { role: "row" } });
    L.scroll = h("div", { class: "ed-scroll", attrs: { role: "rowgroup" } });
    L.empty = h("div", { class: "ed-emptyhost" });
    L.insp = h("section", { class: "ed-insp", attrs: { "aria-label": "Selected cell" } });
    L.root = h("div", {
      class: "ed",
      on: { keydown: (e) => onKey(L, e), click: (e) => onClick(L, e, false), dblclick: (e) => onClick(L, e, true) },
    },
      h("div", { class: "ed-main", attrs: { role: "grid", "aria-label": "Project editor: parts by scene" } }, L.band, L.scroll),
      L.empty, L.insp);
    live = L;
    el.appendChild(h("div", { class: "muted" }, spinner(), " Loading the editor..."));
    try {
      await refresh(L);
    } catch (e) {
      if (live === L) showError(L, e);
    }
  },

  async update(ctx) {
    const L = live;
    if (!L || ctx.project !== L.project) return;
    L.ctx = ctx;
    if (L.data && L.root.parentNode === L.el) applySelection(L); // a route change shows at once from what is held
    const rev = revOf(ctx);
    // a re-read when the project's rev moved, or when nothing is held yet (a failed first read)
    if (!L.data || L.root.parentNode !== L.el || rev === undefined || rev !== L.rev) await refresh(L);
  },

  unmount() {
    if (live && live.hold) clearInterval(live.hold);
    live = null;
  },
};
